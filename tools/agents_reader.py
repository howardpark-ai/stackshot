#!/usr/bin/env python3
"""tools/agents_reader.py: the one program a key limited to reading may run on the agents' box (docs/agents-box.md, "The reader"). Standard library only, one file: it is copied to the box and installed there.

    command="/usr/bin/python3 -I <path>/agents_reader.py <path>/agents-reader.json",restrict <public key>

sshd runs it whatever the client asked for and hands it the asked command in SSH_ORIGINAL_COMMAND, which is only ever parsed, never given to a shell. A command that is one of the reads the server
sends is answered by this program's own code (or by `sala` or `git` started from an argument list); everything else, a session with no command included, ends with status 127 and runs nothing.
The one argument is the settings file, which says which folders and checkouts may be read; a file that is named and cannot be read refuses every command."""
from __future__ import annotations

import glob
import json
import os
import re
import shlex
import signal
import subprocess
import sys
import syslog
import time

REFUSED = 127               # not 255 (ssh's own "no answer"), not 0 or 1 (answers git gives); the runners page reads it as "try the other form"
TIMED_OUT = 124
MAX_SECONDS = 120           # the longest one command may run here, whatever it asks for
GIT_SECONDS = 10            # the released-live check asks for this much, for one command or for its whole script
GIT_COMMANDS = 4            # the most the released-live script holds: HEAD, the asked commit, the log, the ancestor test
MAX_LINE_BYTES = 64 << 20
MAX_REQUEST = 1 << 20
PING = "stackshot-reader-ping"          # the question "is this key the reader's?", asked before a key is relied on
PONG = "stackshot-agents-reader 1"      # its whole answer; the number is that of this contract
TRANSCRIPT = re.compile(r"[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}\.jsonl", re.I)
FETCH = "import sys, json; spec = json.loads(sys.stdin.readline()); exec(sys.stdin.read())"      # core/agentbox.py's file reader; the program that comes with it is never run

DEFAULTS = {
    "sala": "~/.local/bin/sala",
    "sessions_dir": "~/.claude/sessions",                        # the CLI's registry of live panes
    "prompts_dir": "~/.local/state/stackshot/prompts",
    "lane_names": "~/.local/state/salamander/lane-names.json",
    "lanes_file": "",                                            # [client] lanes_file of the server's config; "" = not readable
    "session_links": "",                                         # [client] session_links of the server's config; "" = not readable
    "transcripts": ["~/.claude/projects"],
    "checkouts": [],                                             # the [released.repos] checkouts on this box
    "runners_state_dir": "~/.config/build-pool",
}


class Refused(Exception):
    pass


def settings(path: str) -> dict:
    out = dict(DEFAULTS)
    if not path:
        return out
    try:
        with open(path, encoding="utf-8") as f:
            given = json.load(f)
        for key, value in given.items():
            if key not in DEFAULTS or type(value) is not type(DEFAULTS[key]) or (isinstance(value, list) and not all(isinstance(v, str) for v in value)):
                raise ValueError(key)
            out[key] = value
    except (OSError, ValueError, AttributeError, RecursionError) as e:      # RecursionError: JSON nested too deep
        raise Refused(f"the settings file is not usable ({e.__class__.__name__})") from e
    return out


def same(a: str, b: str) -> bool:
    return bool(a) and bool(b) and os.path.normpath(os.path.expanduser(a)) == os.path.normpath(os.path.expanduser(b))


def inside(path: str, root: str) -> bool:
    return os.path.realpath(path).startswith(os.path.realpath(os.path.expanduser(root)).rstrip("/") + "/")


def session_transcript(conf: dict, path: str) -> "str | None":
    """`path` with its links followed, when that is <transcript folder>/<one folder>/<session id>.jsonl: the one file the server looks a transcript up as. None for a subagent's transcript, a deeper
    file, another .jsonl and a link that leads to any of them. The caller reads the answer, not `path`."""
    real = os.path.realpath(path)
    for root in conf["transcripts"]:
        parts = os.path.relpath(real, os.path.realpath(os.path.expanduser(root))).split(os.sep)
        if len(parts) == 2 and parts[0] != ".." and TRANSCRIPT.fullmatch(parts[1]):
            return real
    return None


def environment() -> dict:
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_") and k != "SSH_ORIGINAL_COMMAND"}
    env["PATH"] = os.path.expanduser("~/.local/bin") + ":" + env.get("PATH", "/usr/bin:/bin")
    return env


def start(argv: list, seconds: int, **kw) -> subprocess.CompletedProcess:
    sys.stdout.flush()
    return subprocess.run(argv, stdin=subprocess.DEVNULL, timeout=max(1, min(seconds, MAX_SECONDS)), env=environment(), cwd=os.path.expanduser("~"), **kw)


# ---------------------------------------------------------------- the files (core/agentbox.py's three modes)
def mirrored(conf: dict, root: str) -> "tuple[set, str]":
    """(the patterns that may be asked of `root`, the pid key that goes with it)."""
    allowed: set = set()
    if same(root, conf["sessions_dir"]):
        return {"*.json"}, "pid"
    if same(root, conf["prompts_dir"]):
        allowed.add("*")
    if same(root, conf["session_links"]):
        allowed.update(("*/sessions.json", "*/session-registry.json"))
    if conf["lane_names"] and same(root, os.path.dirname(conf["lane_names"])):
        allowed.add(os.path.basename(conf["lane_names"]))
    if conf["lanes_file"] and same(root, os.path.dirname(conf["lanes_file"])):
        allowed.update((os.path.basename(conf["lanes_file"]), "lane-default"))
    return allowed, ""


def mirror(conf: dict, spec: dict) -> None:
    allowed, pid_key = mirrored(conf, spec["root"])
    patterns, pk = spec["patterns"], spec.get("pid_key")
    if not allowed or not set(patterns) <= allowed or pk not in ("", pid_key):
        raise Refused(f"these files are not read here: {ascii(spec['root'])[:120]} {ascii(patterns)[:120]}")
    root, cap = os.path.normpath(os.path.expanduser(spec["root"])), int(spec["cap"])
    files, skipped = {}, []
    for pat in patterns:
        for f in sorted(glob.glob(os.path.join(glob.escape(root), pat))):
            rel = os.path.relpath(f, root)
            if not inside(f, root):      # a link, or a folder that is one, that leads out of the listed folder
                continue
            try:
                st = os.stat(f)
                if not os.path.isfile(f):
                    continue
                if st.st_size > cap:
                    skipped.append(rel)
                    continue
                with open(f, "rb") as fh:
                    text = fh.read().decode("utf-8", "replace")
                if pk:
                    try:
                        os.kill(int(json.loads(text)[pk]), 0)
                    except PermissionError:
                        pass
                    except Exception:  # noqa: BLE001  (as the server's own program does: a row that names no live process is left out)
                        continue
                files[rel] = [text, st.st_mtime_ns]
            except OSError:
                continue
    json.dump({"files": files, "skipped": skipped}, sys.stdout)


def find(conf: dict, spec: dict) -> None:
    pattern = spec["pattern"]
    name = r"(?:[A-Za-z0-9_-]|\[[*?\[]\])+\.jsonl"      # a session id as glob.escape writes it: no wildcard of its own, no folder
    if not any(re.fullmatch(re.escape(os.path.expanduser(r).rstrip("/") + "/*/") + name, os.path.expanduser(pattern)) for r in conf["transcripts"]):
        raise Refused(f"this is not a transcript lookup: {ascii(pattern)[:160]}")
    out = []
    for f in sorted(glob.glob(os.path.expanduser(pattern))):
        real = session_transcript(conf, f)
        if real is None:
            continue
        try:
            out.append([f, os.stat(real).st_mtime])
        except OSError:
            continue
    json.dump(out, sys.stdout)


def lines(conf: dict, spec: dict) -> int:
    path, all_of, any_of, ci = spec["path"], spec["all"], spec["any"], spec["ci"]
    real = session_transcript(conf, path)
    if real is None:
        raise Refused(f"this file is no session's transcript: {ascii(path)[:160]}")
    cap, total = min(int(spec["cap"]), MAX_LINE_BYTES), 0
    try:
        fh = open(real, "rb")
    except OSError as e:
        sys.stderr.write("cannot open the file: %s\n" % e.__class__.__name__)
        return 3
    with fh:
        for raw in fh:
            line = raw.decode("utf-8", "replace").rstrip("\n")
            hay = line.lower() if ci else line
            if all(x in hay for x in all_of) and (not any_of or any(x in hay for x in any_of)):
                total += len(line) + 1
                if total > cap:
                    sys.stderr.write("more than the limit of matching text\n")
                    return 4
                sys.stdout.write(line + "\n")
    return 0


def fetch(conf: dict) -> int:
    request = sys.stdin.buffer.readline(MAX_REQUEST)
    while sys.stdin.buffer.read(1 << 16):      # the program that follows the request is read and dropped, so the sender's write does not break
        pass
    try:
        spec = json.loads(request)
        mode = spec["mode"]
        syslog.syslog(f"read request {ascii(request[:400])}")
        if mode == "mirror":
            mirror(conf, spec)
            return 0
        if mode == "glob":
            find(conf, spec)
            return 0
        if mode == "lines":
            return lines(conf, spec)
    except (ValueError, KeyError, TypeError, AttributeError, RecursionError) as e:
        raise Refused(f"the request is not readable ({e.__class__.__name__})") from e
    raise Refused("the request has no known mode")


# ---------------------------------------------------------------- the released-live check (service/released_live.py)
HEAD = '"$h"'      # in the batch form: the HEAD the first command read


def git_command(conf: dict, words: list, head: "str | None" = None) -> list:
    """The argument list to start for `git -C <checkout> <one of three reads>`; Refused for any other. `head` stands for "$h" in the batch form."""
    if len(words) < 4 or words[:2] != ["git", "-C"]:
        raise Refused("only git reads of a listed checkout")
    there = os.path.join(os.path.expanduser("~"), os.path.expanduser(words[2]))
    if not any(os.path.realpath(there) == os.path.realpath(os.path.expanduser(c)) for c in conf["checkouts"]):
        raise Refused(f"this checkout is not listed: {ascii(words[2])[:160]}")
    args = words[3:]
    if head is not None:
        args = [head if a == "$h" else a for a in args]
    commit = r"[0-9a-f]{7,64}|HEAD"
    held = head is not None and head == ""      # the batch form with no HEAD: git is run on the empty word and says so itself
    ok = lambda ref: bool(re.fullmatch(commit, ref)) or (held and ref == "")      # noqa: E731
    if not (
        (len(args) == 4 and args[:3] == ["rev-parse", "--verify", "--quiet"] and re.fullmatch(rf"(?:{commit})\^\{{commit\}}", args[3]))
        or (len(args) == 6 and args[:3] == ["log", "--first-parent", "--merges"] and re.fullmatch(r"-n\d{1,6}", args[3]) and args[4] == "--format=%H%x09%ct%x09%s" and ok(args[5]))
        or (len(args) == 4 and args[:2] == ["merge-base", "--is-ancestor"] and ok(args[2]) and ok(args[3]))
    ):
        raise Refused(f"this git command is not one of the reads: {ascii(args[:2])[:160]}")
    return ["git", "-c", "log.showSignature=false", "-C", there, *args]


def git_batch(conf: dict, script: str) -> int:
    """released_live.foreign_ahead's one-session script, run here command by command: `h=$(git ...); printf ... "$h" "$?"; git ...; printf ... "$?"; ...`."""
    parts = script.split("; ")
    first = re.fullmatch(r"h=\$\((.*)\)", parts[0])
    if not first or len(parts) < 2 or len(parts) % 2 or len(parts) > 2 * GIT_COMMANDS:
        raise Refused("this is not the released-live script")
    marks = [shlex.split(p) for p in parts[1::2]]
    end = re.fullmatch(r"%s\\n(end-[0-9a-f]{24}) %d\\n", marks[0][1] if len(marks[0]) == 4 else "")
    if not end or marks[0] != ["printf", marks[0][1], "$h", "$?"] or any(m != ["printf", rf"\n{end[1]} %d\n", "$?"] for m in marks[1:]):
        raise Refused("this is not the released-live script")
    head_command = git_command(conf, shlex.split(first[1]))
    rest = [shlex.split(p) for p in parts[2::2]]
    for words in rest:
        git_command(conf, words, "")      # all of them are judged before any of them runs
    until = time.monotonic() + GIT_SECONDS

    def run(argv: list, **kw) -> subprocess.CompletedProcess:
        left = until - time.monotonic()
        if left <= 0:
            raise subprocess.TimeoutExpired(argv, GIT_SECONDS)
        return start(argv, left, **kw)

    r = run(head_command, stdout=subprocess.PIPE)
    head = r.stdout.decode("utf-8", "replace").rstrip("\n")
    sys.stdout.write(f"{head}\n{end[1]} {r.returncode}\n")
    for words in rest:
        code = run(git_command(conf, words, head)).returncode
        sys.stdout.write(f"\n{end[1]} {code}\n")
    return 0


# ---------------------------------------------------------------- the runners page (web/runners.py)
def status_command(state_dir: str) -> str:
    """The shell form of the runners page's status read, exactly as web/runners.py sends it (the suite holds the two equal)."""
    if not re.fullmatch(r"~/[\w.-]+(?:/[\w.-]+)*", state_dir) or ".." in state_dir.split("/"):
        return ""
    d = "$HOME/" + state_dir[2:]
    return ("f=\"" + d + "/mode\"; if [ -f \"$f\" ]; then echo \"mode file: $(tr -d '\\r\\n' < \"$f\")\"; else echo \"mode file: missing (= on)\"; fi; "
            "h=\"" + d + "/hold\"; if [ -f \"$h\" ]; then t=$(tr -d '\\r' < \"$h\" | tr '\\n' ' '); echo \"hold file: ${t:-none}\"; else echo \"hold file: none\"; fi")


def status(state_dir: str) -> int:
    def text(name: str) -> "str | None":
        path = os.path.join(os.path.expanduser(state_dir), name)
        if not os.path.isfile(path):
            return None
        with open(path, "rb") as f:
            return f.read(4096).decode("utf-8", "replace")

    mode, hold = text("mode"), text("hold")
    sys.stdout.write("mode file: " + ("missing (= on)" if mode is None else mode.replace("\r", "").replace("\n", "")) + "\n")
    sys.stdout.write("hold file: " + ((hold or "").replace("\r", "").replace("\n", " ") or "none") + "\n")
    return 0


# ---------------------------------------------------------------- the dispatch
def wrapped(conf: dict, script: str) -> int:
    """core/agentbox.py's `sh -c` script: PATH, then `exec [timeout -k 5 <s>] <command>`. The PATH it sets is not used."""
    m = re.fullmatch(r'(?:PATH="[^"`(]*:\$PATH"; export PATH; )?exec (?:timeout -k 5 (\d+) )?(.+)', script, re.S)
    if not m:
        raise Refused("not a command this box answers")
    seconds, words = int(m[1] or MAX_SECONDS), shlex.split(m[2])
    if words == ["python3", "-c", FETCH]:
        signal.alarm(max(1, min(seconds, MAX_SECONDS)))
        return fetch(conf)
    if words and (words[0] == "sala" or same(words[0], conf["sala"])):
        args = words[1:]
        delivered = (len(args) >= 6 and args[:3] == ["chat", "delivered", "--session"] and args[4] == "--json"
                     and all(a.isprintable() and a and not a.startswith("-") for a in (args[3], *args[5:])))
        if args == ["sessions", "--json"] or delivered:
            return start([os.path.expanduser(conf["sala"]), *args], seconds).returncode
    raise Refused(f"not a read: {ascii(words[:3])[:160]}")


def answer(conf: dict, command: str) -> int:
    if not command:
        raise Refused("this key gives no shell: it runs a fixed list of reads")
    if command == PING:
        sys.stdout.write(PONG + "\n")
        return 0
    if command == status_command(conf["runners_state_dir"]):
        return status(conf["runners_state_dir"])
    words = shlex.split(command)
    if len(words) == 3 and words[:2] == ["sh", "-c"]:
        return wrapped(conf, words[2])
    if words[:2] == ["timeout", str(GIT_SECONDS)]:
        if len(words) == 5 and words[2:4] == ["sh", "-c"]:
            return git_batch(conf, words[4])
        return start(git_command(conf, words[2:]), GIT_SECONDS).returncode
    raise Refused(f"not a command this box answers: {ascii(words[:2])[:160]}")


def main(argv: "list[str]") -> int:
    command = os.environ.get("SSH_ORIGINAL_COMMAND", "")
    syslog.openlog("stackshot-agents-reader")
    who = os.environ.get("SSH_CONNECTION", "").split(" ")[0]
    try:
        code = answer(settings(argv[0] if argv else ""), command)
        syslog.syslog(f"from {ascii(who)}: answered {ascii(command[:200])} status {code}")
        return code
    except Refused as e:
        why, code = str(e), REFUSED
    except subprocess.TimeoutExpired:
        why, code = "it did not end in time", TIMED_OUT
    except (OSError, ValueError) as e:      # ValueError: a command whose quoting does not close
        why, code = f"it could not be run ({e.__class__.__name__})", REFUSED
    syslog.syslog(syslog.LOG_WARNING, f"from {ascii(who)}: refused {ascii(command[:200])}: {why}")
    sys.stderr.write(f"agents reader: refused: {why}\n")
    return code


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
