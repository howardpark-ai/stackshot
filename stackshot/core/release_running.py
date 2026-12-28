"""release_running.py: a release that runs on one box, told to the box the server runs on ([release] deploy_ssh).

The server reads a running release in two places: audit/busy_hold.py (a hold on an item is refused while a release tied to it runs) and web/ui/releasing.py (the board's Queued for release label). release.sh's own signs of
one, its user unit and its log, are on the box release.sh runs on. With [release] deploy_ssh set that is not the server's box, so the release says it runs, over the same ssh:

    release.sh --run    `beat`, in the background: one entry now and one every --every s, `ssh <host> '... release_running.py put <n>'` with the entry on standard input
    release.sh's exit   `end`: the same call once, the entry marked ended

An entry (JSON) is {"stamp": nanoseconds on the sending box, "ended": bool, "age": seconds since the release's log was written, or null when it cannot be read, "tail": the end of that log, "events": the end of the events file beside it (pr-<n>.events.jsonl, "" with none)}. On the server box it is the file
<state>/releases/running/pr-<n>, with one more key the server box adds as it stores it, "first": when this box first saw the release (epoch seconds, its clock; started() lists them):
  - one file a release, so no release writes over another's;
  - it counts for EXPIRE_S after it was written there, by that box's clock, so a release that died without a word holds nothing for long;
  - it replaces an entry that still counts only with a newer stamp: a beat that arrives after the release said it ended (a connection given up and finished late) changes nothing;
  - the log's age travels instead of its time, so the two boxes' clocks are never compared: the log was written `age` before the file was;
  - "first" is kept from entry to entry while the release runs (a file is replaced by each beat, so its own times say only the last one), and starts again for an entry that follows an ended one or an expired one.
A box whose config leaves deploy_ssh unset is sent nothing and has no such folder: its readers see its own units and logs only.

Run by path from release.sh (standard library only):
    release_running.py beat <pr> <log> <host> --parent PID --every S --limit S    send for as long as the process PID is this one's parent
    release_running.py end <pr> <log> <host> --limit S                            send the ended entry once; exit 1 and one line when it was not stored
    release_running.py put <pr>                                                   on the server box: store the entry on standard input

An entry also carries release.sh's queue (the numbers running or waiting for a slot), so the server box reads a pull request queued there by hand or by the feeder as queued (`queue_told`).

The release feeder (the job that runs `release.sh queue` for the pull requests that are ready) uses the same channel to say which ones it will queue by itself, so the green pull request pass
(service/green_tick.py) and the hourly audit do not ask a person to. After each run of a repository it pipes {"<pr number>": "<head sha>"} into

    release_running.py waiting <owner/repo> --limit S                             replace that repository's list (over ssh when [release] deploy_ssh is set, else here)

The list holds every pull request the feeder will queue with nobody's help (eligible, or waiting for a scan or a slot) and no other: one it holds, or any while the queue is paused, is left out. It is the
file <state>/releases/feeder/<owner>__<repo> on the server box, {"stamp": nanoseconds, "waiting": {...}}, and it counts for FEEDER_EXPIRE_S after it was written there, so a feeder that stopped silences nothing for long.
"""
from __future__ import annotations
import os as _os, sys as _sys
if not __package__:   # started as a script (python3 stackshot/<area>/<name>.py): the checkout must be importable
    _here = _os.path.dirname(_os.path.abspath(__file__))
    _sys.path[:] = [_os.path.dirname(_os.path.dirname(_here))] + [p for p in _sys.path if _os.path.abspath(p or ".") != _here]

import argparse
import fcntl
import json
import math
import os
import re
import signal
import stat
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path
from typing import IO

from stackshot.core import config as _cfg

EXPIRE_S = 300.0       # an entry counts this long after it was written. release.sh sends one every 60 s and a send is cut at 20 s, so a running release drops out only after three or more in a row were lost
TAIL_BYTES = 8192      # of the release log's end an entry carries (audit/busy_hold.py reads the stage from its last lines)
ENTRY_MAX = 128 * 1024 # characters `put` reads at most: more than any entry (the tail, every byte of it escaped, fits)
STORED_MAX = 2 * 1024 * 1024      # bytes of a stored entry read at most: more than `put` stores (ENTRY_MAX characters, each escaped as twelve at most)
CONNECT_S = 10         # ssh's connect timeout
FEEDER_EXPIRE_S = 1800.0   # a feeder's list counts this long after it was written: it runs every few minutes, and a run that scans several pull requests takes longer
_REPO = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*/[A-Za-z0-9._-]+")      # it goes into a command line on the other box
_NAME = re.compile(r"pr-(\d+)")


def tail_of(path: "str | Path", limit: int = TAIL_BYTES) -> "tuple[float, str] | None":
    """(when it was last written, its last `limit` bytes) of a regular file, None when there is none or it cannot be read. It never holds its caller, a release that ends or a web request: the open does not wait (a FIFO nobody writes to),
    only a regular file is read (a device has no end) and no more than `limit` bytes of it."""
    try:
        with open(path, "rb", opener=lambda p, flags: os.open(p, flags | os.O_NONBLOCK)) as f:
            st = os.fstat(f.fileno())
            if not stat.S_ISREG(st.st_mode):
                return None
            f.seek(max(0, st.st_size - limit))
            return st.st_mtime, (f.read(limit) or b"").decode("utf-8", errors="replace")
    except OSError:
        return None


# ---------------------------------------------------------------- the sending box

def entry(log: str, ended: bool = False) -> str:
    """The entry for the release whose log is `log`, as it stands now."""
    said = tail_of(log)       # None: the release still runs, the server learns nothing of its log
    events = tail_of(log.removesuffix(".log") + ".events.jsonl")
    out = {"stamp": time.time_ns(), "ended": ended, "age": max(0.0, time.time() - said[0]) if said else None, "tail": said[1] if said else "", "events": events[1] if events else ""}
    queue = tail_of(Path(log).with_name("queue"))      # release.sh's queue, beside the log: the server box cannot see that file, and a pull request waiting in it for a slot is queued
    if queue is not None:      # none: no queue, or another repository's release (its list is release-queue), and nothing is said of one
        out["queued"] = [int(x) for x in queue[1].split() if x.isdecimal()][:1000]
    return json.dumps(out)


def _there(limit: float, verb: str) -> str:
    """A command of this file run on the server box, bounded there too: what is left of `limit` after the connect, so a command whose ssh was given up does not stay."""
    return f"cd ~/stackshot && exec timeout -k 2 {max(1, int(limit) - CONNECT_S - 2)} python3 stackshot/core/release_running.py {verb}"


def command(n: int, limit: float) -> str:
    return _there(limit, f"put {int(n)}")


def send(host: str, n: int, log: str, *, ended: bool, limit: float) -> str:
    """One entry to the server box. "" when that box stored it, else why not. Never longer than `limit` seconds, the making of the entry included."""
    end = time.monotonic() + limit
    made: "list[str]" = []
    maker = threading.Thread(target=lambda: made.append(entry(log, ended)), daemon=True)      # a thread, so that a read the disk holds is left behind and not waited for
    maker.start()
    maker.join(limit)
    if not made:
        return f"its log and events could not be read within {limit:g} s"
    return _ssh(host, command(n, limit), made[0], limit, max(0.0, end - time.monotonic()))


def send_waiting(repo: str, raw: str, *, limit: float) -> str:
    """The feeder's list `raw` ({"<number>": "<head sha>"}) to the server box, this one when [release] deploy_ssh is unset. "" when it is stored, else why not."""
    try:
        waiting = json.loads(raw)
    except ValueError:
        waiting = None
    if not (_REPO.fullmatch(repo) and isinstance(waiting, dict)):
        return "what came in is not a repository and its waiting list"
    record = json.dumps({"stamp": time.time_ns(), "waiting": waiting})
    host = _cfg.release_deploy_ssh()
    return _ssh(host, _there(limit, f"put-waiting {repo}"), record, limit, limit) if host else put_waiting(repo, record)


_sending = False                         # a send is under way: _stop raises nothing, as a raise between the spawn of ssh and the `with` that owns it would leave that ssh running
_child: "subprocess.Popen | None" = None  # the ssh of that send, once it is owned
_stopped = False                         # SIGTERM came during that send: it ends the process once the ssh is gone


def _stop(signum: int, frame: object) -> None:
    global _stopped
    if not _sending:
        raise SystemExit(0)
    _stopped = True
    if _child is not None:
        _child.kill()


def _run(argv: "list[str]", data: bytes, said: "IO[bytes]", left: float) -> int:
    """The exit status of `argv`, given `data`, its output in `said`. It is killed after `left` seconds, and on SIGTERM where _stop handles it: then SystemExit."""
    global _sending, _child, _stopped
    _sending, _child, _stopped = True, None, False
    try:
        with subprocess.Popen(argv, stdin=subprocess.PIPE, stdout=said, stderr=said) as child:
            _child = child
            try:
                if not _stopped:       # a SIGTERM during the spawn found no ssh to kill
                    child.communicate(data, timeout=left)
            finally:
                child.kill()           # nothing to do once it has ended and been waited for
        return child.returncode
    finally:
        _sending, _child = False, None
        if _stopped:
            raise SystemExit(0)


def _ssh(host: str, run: str, data: str, limit: float, left: float) -> str:
    """`run` on `host` with `data` on standard input, given up after `left` seconds of the caller's `limit`."""
    argv = ["ssh", "-o", "BatchMode=yes", "-o", f"ConnectTimeout={CONNECT_S}", host, run]
    with tempfile.TemporaryFile() as said:      # a file, not a pipe: a process ssh leaves behind that holds the output open (a connection master) never makes a send that was answered look unanswered
        try:
            rc = _run(argv, data.encode("utf-8"), said, left)
        except subprocess.TimeoutExpired:
            return f"no answer within {limit:g} s"
        except OSError as e:
            return f"ssh did not start ({e.strerror or e})"
        if rc == 0:
            return ""
        said.seek(0)
        lines = said.read()[-2000:].decode("utf-8", errors="replace").strip().splitlines()
    return f"exit status {rc}" + (f": {lines[-1]}" if lines else "")


def beat(host: str, n: int, log: str, *, parent: int, every: float, limit: float) -> None:
    """Send the release's entry now and every `every` seconds while the process `parent` is this one's parent: a release whose process is gone says nothing more, and its last entry expires."""
    signal.signal(signal.SIGTERM, _stop)
    last = ""
    while os.getppid() == parent:
        why = send(host, n, log, ended=False, limit=limit)
        if why != last:       # a failure and the recovery are said once each
            print(f"{time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())} PR #{n}: " + (f"{host} was not told that the release runs: {why}" if why else f"{host} is told again that the release runs"), flush=True)
        last = why
        time.sleep(every)


# ---------------------------------------------------------------- the server box

def folder() -> Path:
    return Path(_cfg.state("releases", "running"))


def read_folder() -> Path:
    """Where running() reads: [release] running_from when set (a board that runs beside the one release.sh tells reads that one's folder), else folder(). put and end write to folder() only."""
    return Path(_cfg.release_running_from() or folder())


def parse(raw: str) -> "dict | None":
    """The entry `raw` holds, None when it is not one (a send that was cut off, another version's shape)."""
    try:
        e = json.loads(raw)
    except (ValueError, RecursionError):
        return None
    if not (isinstance(e, dict) and type(e.get("stamp")) is int and isinstance(e.get("ended"), bool) and isinstance(e.get("tail"), str)):
        return None
    age = e.get("age")
    if age is not None and not (type(age) in (int, float) and math.isfinite(age) and age >= 0):
        return None
    return e


def _counting(p: Path, now: float) -> "tuple[float, dict] | None":
    """(when it was written, the entry) of a stored entry that still counts, None when there is none, it has expired or it cannot be read."""
    got = tail_of(p, STORED_MAX)
    if got is None or now - got[0] >= EXPIRE_S:
        return None
    e = parse(got[1])
    return None if e is None else (got[0], e)


def _first(old: "tuple[float, dict] | None") -> float:
    """When the release was first seen: the counting entry it follows (not an ended one) says so, or when that one was written when it has no "first" (stored before there was one); else now."""
    if old is None or old[1]["ended"]:
        return time.time()
    f = old[1].get("first")
    return float(f) if _is_time(f) else old[0]


def _is_time(f: object) -> bool:
    return type(f) in (int, float) and math.isfinite(f) and f > 0


def put(n: int, raw: str) -> str:
    """Store the entry `raw` of the release of PR `n`. "" when it stands, or a newer one that still counts does; else why it was refused."""
    new = parse(raw)
    if new is None:
        return "what came in is not a release entry"
    d = folder()
    d.mkdir(parents=True, exist_ok=True)
    p = d / f"pr-{int(n)}"
    with open(d / ".lock", "a", encoding="utf-8") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)      # bounded by the time limit of the command that runs this
        old = _counting(p, time.time())
        if old is not None and old[1]["stamp"] >= new["stamp"]:
            return ""
        part = d / f".pr-{int(n)}.part"       # one writer at a time (the lock), so one name; a reader never sees half an entry
        part.write_text(json.dumps({**new, "first": _first(old)}), encoding="utf-8")
        os.replace(part, p)
        for other in d.glob("pr-*"):          # what has expired is read by nobody
            try:
                if time.time() - other.stat().st_mtime >= EXPIRE_S:
                    other.unlink()
            except OSError:
                continue
    return ""


def running() -> "dict[int, tuple[float, str] | None]":
    """The releases another box says are running: {PR number: (when its log was written, by this box's clock, and the end of that log), or None when the entry carries no log}. Empty when none is, or nothing can be read."""
    try:
        d = read_folder()
        names = os.listdir(d)
    except Exception:  # noqa: BLE001  — no folder (a one-box install), or no state folder to read: nothing is told
        return {}
    now = time.time()
    out: "dict[int, tuple[float, str] | None]" = {}
    for name in names:
        m = _NAME.fullmatch(name)
        got = _counting(d / name, now) if m else None
        if got is None or got[1]["ended"]:
            continue
        written, e = got
        out[int(m.group(1))] = None if e["age"] is None else (written - e["age"], e["tail"])
    return out


def events(n: int) -> "str | None":
    """The end of the events of the release of PR `n` another box says is running: None when no such release is told, "" when its entry carries none (a release engine without events)."""
    try:
        got = _counting(read_folder() / f"pr-{int(n)}", time.time())
    except Exception:  # noqa: BLE001  — as running(): no folder, nothing is told
        return None
    if got is None or got[1]["ended"] or got[1]["age"] is None:
        return None
    said = got[1].get("events")
    return said if isinstance(said, str) else ""


def started() -> "dict[int, float]":
    """{PR number: when this box first saw its release running (epoch seconds, this box's clock)} for the releases running() lists whose entry holds one. Empty when none is, or nothing can be read."""
    try:
        d = read_folder()
        names = os.listdir(d)
    except Exception:  # noqa: BLE001  — as running(): no folder, nothing is told
        return {}
    now = time.time()
    out: "dict[int, float]" = {}
    for name in names:
        m = _NAME.fullmatch(name)
        got = _counting(d / name, now) if m else None
        if got is not None and not got[1]["ended"] and _is_time(got[1].get("first")):
            out[int(m.group(1))] = float(got[1]["first"])
    return out


def queue_told() -> "set[int]":
    """The numbers in release.sh's queue on the box that runs it, running or waiting for a slot, as the newest entry that counts carries them (an ended one too: the queue outlives the release). Empty when none does, or nothing can be read."""
    try:
        d = read_folder()
        names = os.listdir(d)
    except Exception:  # noqa: BLE001  — as running(): no folder, nothing is told
        return set()
    now = time.time()
    got = [c[1] for c in (_counting(d / name, now) for name in names if _NAME.fullmatch(name)) if c is not None and isinstance(c[1].get("queued"), list)]
    return {x for x in max(got, key=lambda e: e["stamp"])["queued"] if type(x) is int} if got else set()


# ---------------------------------------------------------------- the feeder's list, on the server box

def _feeder_file(base: Path, repo: str) -> Path:
    return base.parent / "feeder" / _cfg.canon_repo(repo).lower().replace("/", "__")


def put_waiting(repo: str, raw: str) -> str:
    """Store the feeder's record `raw` for `repo`. "" when it stands, or a newer one does; else why it was refused."""
    try:
        new = json.loads(raw)
    except ValueError:
        new = None
    if not (_REPO.fullmatch(repo) and isinstance(new, dict) and type(new.get("stamp")) is int and isinstance(new.get("waiting"), dict)):
        return "what came in is not a feeder record"
    p = _feeder_file(folder(), repo)
    p.parent.mkdir(parents=True, exist_ok=True)
    with open(p.parent / ".lock", "a", encoding="utf-8") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        try:
            old = tail_of(p, STORED_MAX)
            if old is not None and time.time() - old[0] < FEEDER_EXPIRE_S and json.loads(old[1])["stamp"] >= new["stamp"]:
                return ""      # a send that was given up and finished late
        except (ValueError, KeyError, TypeError):
            pass
        part = p.with_name(f".{p.name}.part")
        part.write_text(json.dumps(new), encoding="utf-8")
        os.replace(part, p)
    return ""


def waiting(repo: str, now: "float | None" = None) -> "dict[int, str]":
    """{PR number: head sha} of `repo` that the release feeder says it will queue by itself. Empty when it said nothing within FEEDER_EXPIRE_S, or nothing can be read."""
    try:
        said = tail_of(_feeder_file(read_folder(), repo), STORED_MAX)
        if said is None or (time.time() if now is None else now) - said[0] >= FEEDER_EXPIRE_S:
            return {}
        got = json.loads(said[1])["waiting"]
        return {int(n): sha for n, sha in got.items() if n.isdigit() and isinstance(sha, str) and sha}
    except Exception:  # noqa: BLE001  — no record, a torn one, no state folder: the feeder said nothing
        return {}


# ---------------------------------------------------------------- the command line

def main(argv: "list[str] | None" = None) -> int:
    ap = argparse.ArgumentParser(prog="release_running.py", description="tell the server box that a release runs on this one (release.sh does; [release] deploy_ssh)")
    sub = ap.add_subparsers(dest="verb", required=True)
    for verb in ("beat", "end"):
        s = sub.add_parser(verb)
        s.add_argument("pr", type=int)
        s.add_argument("log")
        s.add_argument("host")
        s.add_argument("--limit", type=float, required=True)
        if verb == "beat":
            s.add_argument("--parent", type=int, required=True)
            s.add_argument("--every", type=float, required=True)
    sub.add_parser("put").add_argument("pr", type=int)
    s = sub.add_parser("waiting")
    s.add_argument("repo")
    s.add_argument("--limit", type=float, required=True)
    sub.add_parser("put-waiting").add_argument("repo")
    a = ap.parse_args(argv)
    if a.verb == "beat":
        beat(a.host, a.pr, a.log, parent=a.parent, every=a.every, limit=a.limit)
        return 0
    if a.verb == "waiting":
        why = send_waiting(a.repo, sys.stdin.read(ENTRY_MAX), limit=a.limit)
    elif a.verb == "put-waiting":
        why = put_waiting(a.repo, sys.stdin.read(ENTRY_MAX))
    else:
        why = put(a.pr, sys.stdin.read(ENTRY_MAX)) if a.verb == "put" else send(a.host, a.pr, a.log, ended=True, limit=a.limit)
    if why:
        print(why)
    return 1 if why else 0


if __name__ == "__main__":
    sys.exit(main())
