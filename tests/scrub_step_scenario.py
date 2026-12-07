"""Scenario test for tools/scrub_step.py: the text of a dropped or done checklist line replaced, with who wrote it, its state, its times and its place kept (docs/front-door.md, *Scrubbing a checklist line*).
One throwaway board (its own config, store, state and counter) in one scratch folder, the real store writer and the real `get` tool; nothing outside the folder is read or written, no network, no server
socket. The "secret" in every item is an obviously fake literal.

  1  a dry run (the default) says per line its number, state, length before and after and the match count, never the text, and writes nothing (the store byte for byte)
  2  a dropped line scrubbed by its line number (as `get` lists it): only its text changes (state, writer, time, order and the other lines stay), the item's `updated` stays, one History line
     names the line number and who ran it and holds no old text; the read-back says OK; the old text is nowhere in the stored file; nothing printed holds it
  3  `--match`: only the literal is replaced inside the line, every occurrence, the rest of the line stays; the match count is printed; the literal is nowhere in the stored file
  4  a done line can be scrubbed too; an open line is refused, and one open line among valid ones stops the run with nothing written
  5  a second run says nothing to do and writes nothing (the store byte for byte)
  6  a line the checklist does not have, a missing item, a missing board, a --replace that holds the --match text, no line named: refused, nothing written
  7  the item lock held by another process: nothing written, exit 2 and how to retry
  8  `--match` with the literal still in another field of the item: the read-back fails (exit 1) and names the field path, never the text
  9+ the literal from stdin or a file (a literal that starts with a dash too; a file readable by group or others is refused); the exact message for a stored-open line that left next; the whole-line scrub
     whose old text is still elsewhere (a note, exit 0); two scrubs of one line each leave a History line; a literal that is too short; a store that cannot be read (exit 2); a dry-run refusal's exit
     code; the literal in no refusal line

    tests/run-suite scrub_step         -> exit 0 / 1"""
import contextlib, fcntl, io, json, os, pathlib, re, sys, time

SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
sys.path.insert(0, SCR); sys.path.insert(0, STACK); sys.path.insert(0, os.path.join(STACK, "tools"))
import _scratch, _instance

tmp = _scratch.mkdtemp(prefix="scrubstep-"); T = pathlib.Path(tmp)
BOARDS = T / "boards"
now0 = time.time(); DAY = 86400.0
fails = []; ran = []
def check(name, cond, got=None):
    ran.append(name)
    if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:900]}" if got is not None else ""))

SECRET = "FAKE-SECRET-0000-not-real"
SECRET2 = "FAKE-TOKEN-1111-not-real"

def board_toml(name):
    toml = _instance.apply(_instance.base_toml())
    toml = toml.replace('session_links = "~/.local/state/salamander/fleet"', 'session_links = ""', 1)
    b = f"{BOARDS}/{name}"
    for key, val in (("repo", b), ("store", f"{b}/store"), ("markdown", f"{b}/board.md"), ("brain", f"{b}/brain"), ("state", f"{b}/state"), ("secrets", f"{b}/secrets"),
                     ("project_touch", f"{b}/touch"), ("rules", f"{b}/RULES.md"), ("timezone", "Asia/Dubai")):
        toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
    toml, n = re.subn(r'(?m)^transcripts = .*$', f'transcripts = ["{b}/no-such-root"]', toml); assert n == 1
    toml += f'\n[behind_frontdoor]\nboard_name = "{name}"\n' if "[behind_frontdoor]" not in toml else ""
    return toml

A = BOARDS / "alpha"
for d in ("store/s", "state", "brain/projects", "secrets"): (A / d).mkdir(parents=True)
(A / "stackshot.toml").write_text(board_toml("alpha"), encoding="utf-8")
(A / "store/anchors.json").write_text("{}"); (A / "store/next-id").write_text("1")
(A / "store/projects.json").write_text(json.dumps({"pages": {"projects/alpha": {"title": "x", "name": "x", "org": "home", "tags": [], "type": "project", "status": "active", "board": [], "board_open": 0}}}))
os.environ.update(STACKSHOT_CONFIG=str(A / "stackshot.toml"), STACKSHOT_AUTH="off"); os.environ.pop("STACKSHOT_URL", None)

import logging; logging.disable(logging.INFO)
import scrub_step as S
from stackshot.web import server  # noqa: F401  (installs the item readers the `get` tool needs)
from stackshot.web.tools import get as _wt_get

def put(i, steps, nxt, **top):
    d = {"id": str(i), "subject": f"[home] item {i}", "description": "- A thing\n- Done when done", "status": "open", "updated": now0 - DAY, "state_updated": now0 - DAY - 60, "confirmed": now0 - DAY,
         "metadata": {"project": "projects/alpha", "next": nxt, "mover": "home-peer", "steps": steps, "next_by": {nxt: "home-peer"}}, **top}
    (A / f"store/s/{i}.json").write_text(json.dumps(d, indent=1))
def rd(i): return json.loads((A / f"store/s/{i}.json").read_text())
def raw(i): return (A / f"store/s/{i}.json").read_text()
def snap(): return {str(p.relative_to(A)): p.read_bytes() for d in ("store", "state") for p in sorted((A / d).rglob("*")) if p.is_file()}      # the store and the state folder (lock file, ledger, any log)
(A / "state/item.lock").write_bytes(b"")      # the lock file exists before the first snapshot: taking the lock then changes nothing under state
def run(*argv, stdin=None):
    buf = io.StringIO(); err = io.StringIO(); old = sys.stdin
    if stdin is not None: sys.stdin = io.StringIO(stdin)
    try:
        with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(err):
            rc = S.main(["--boards-dir", str(BOARDS), "--board", "alpha", *argv])
    finally:
        sys.stdin = old
    return rc, buf.getvalue() + err.getvalue()

OPEN_TEXT = "home-peer: review the thing"
def steps_a():
    return [{"text": "home-peer: write the thing", "status": "done", "by": "home-peer", "at": now0 - 5 * DAY},
            {"text": OPEN_TEXT, "status": "open"},
            {"text": f"home-peer: log in with password {SECRET} and then {SECRET} again, see the db", "status": "dropped", "by": "home-peer-2", "at": now0 - 4 * DAY},
            {"text": f"home-peer: the old plan with {SECRET2}", "status": "done", "by": "home-peer", "at": now0 - 3 * DAY}]
put(1, steps_a(), OPEN_TEXT)
put(2, steps_a(), OPEN_TEXT)
put(3, steps_a(), OPEN_TEXT)
put(4, steps_a(), OPEN_TEXT)
put(5, steps_a(), OPEN_TEXT)
d5 = rd(5); d5["description"] = f"- the value is {SECRET} somewhere else"; (A / "store/s/5.json").write_text(json.dumps(d5, indent=1))

# `get` lists the checklist: line 3 is the dropped one that holds the secret
txt = _wt_get.stackshot_get("s1")
check("get: line 3 of the checklist is the dropped line", re.search(r"(?m)^3\. \[dropped", txt) is not None, txt)

# ---- 1 dry run
before = snap()
rc, out = run("--item", "1", "--line", "3")
check("dry: exit 0, says dry run, nothing written", rc == 0 and "DRY RUN" in out and "nothing was written" in out and snap() == before, (rc, out))
check("dry: line number, state and lengths are printed", "line 3 (dropped)" in out and re.search(r"length \d+ -> 9\b", out) is not None, out)
check("dry: never the text", SECRET not in out and "password" not in out and "log in" not in out, out)
rc, out = run("--item", "1", "--line", "3", "--match", SECRET)
check("dry --match: the match count (2) and no text", rc == 0 and "matches 2" in out and SECRET not in out and snap() == before, (rc, out))

# ---- 2 a dropped line by line number
rc, out = run("--item", "1", "--line", "3", "--apply")
d = rd(1); st = d["metadata"]["steps"]; was = steps_a()
check("apply: exit 0 and read-back OK", rc == 0 and "read-back: OK" in out, (rc, out))
check("apply: the line holds [removed]", st[2]["text"] == "[removed]", st)
check("apply: state, writer, time and order of every line stay; the other lines' text too",
      [(s["status"], s.get("by"), s.get("at")) for s in st] == [(s["status"], s.get("by"), s.get("at")) for s in was] and [s["text"] for i, s in enumerate(st) if i != 2] == [s["text"] for i, s in enumerate(was) if i != 2], st)
check("apply: the item's times and next are as they were", d["updated"] == now0 - DAY and d["metadata"]["next"] == OPEN_TEXT and d["state_updated"] == now0 - DAY - 60 and d["confirmed"] == now0 - DAY, d)
log = d["metadata"]["front_quiet"]["log"]
check("apply: one History line, with the line number and who ran it", len(log) == 1 and "line 3" in log[0]["text"] and "(by " in log[0]["text"] and "scrubbed" in log[0]["text"], log)
check("apply: neither the History nor the file nor the output holds the old text", SECRET not in raw(1) and "log in with password" not in raw(1) and SECRET not in out and "log in with password" not in out, out)
check("apply: the other secret (in the done line) is untouched", SECRET2 in raw(1))

# ---- 3 --match
rc, out = run("--item", "2", "--line", "3", "--match", SECRET, "--apply")
t = rd(2)["metadata"]["steps"][2]["text"]
check("match: exit 0, read-back OK, literal left 0", rc == 0 and "read-back: OK" in out and "literal left: 0" in out, (rc, out))
check("match: only the literal changed, every occurrence", t == "home-peer: log in with password [removed] and then [removed] again, see the db", t)
check("match: the literal is nowhere in the stored file and not in the output", SECRET not in raw(2) and SECRET not in out and "matches 2" in out, out)
rc, out = run("--item", "2", "--line", "3", "--match", "again", "--replace", "x", "--apply")
check("match --replace: the replacement text is used", rc == 0 and rd(2)["metadata"]["steps"][2]["text"].endswith("then [removed] x, see the db"), (rc, out))

# ---- 4 a done line, an open line
rc, out = run("--item", "3", "--line", "4", "--replace", "[scrubbed]", "--apply")
check("done: a done line is scrubbed with --replace", rc == 0 and rd(3)["metadata"]["steps"][3]["text"] == "[scrubbed]" and rd(3)["metadata"]["steps"][3]["status"] == "done" and SECRET2 not in raw(3), (rc, out))
b4 = snap()
rc, out = run("--item", "4", "--line", "2", "--apply")
check("open: an open line is refused (exit 1) and says to use update", rc == 1 and "REFUSED" in out and "update" in out and snap() == b4, (rc, out))
rc, out = run("--item", "4", "--line", "3", "--line", "2", "--apply")
check("open among valid: nothing is written", rc == 1 and snap() == b4 and SECRET in raw(4), (rc, out))

# ---- 5 a second run
b5 = snap()
rc, out = run("--item", "1", "--line", "3", "--apply")
check("again: nothing to do, exit 0, nothing written", rc == 0 and "nothing to do" in out and snap() == b5, (rc, out))
rc, out = run("--item", "2", "--line", "3", "--match", SECRET, "--apply")
check("again --match: nothing to do, nothing written", rc == 0 and "nothing to do" in out and snap() == b5, (rc, out))

# ---- 6 refusals
b6 = snap()
for name, argv, want in (("a line the checklist lacks", ["--item", "4", "--line", "9", "--apply"], 1),
                         ("a missing item", ["--item", "77", "--line", "1", "--apply"], 2),
                         ("no line named", ["--item", "4", "--apply"], 2),
                         ("--replace holds the --match text", ["--item", "4", "--line", "3", "--match", SECRET, "--replace", f"a{SECRET}b", "--apply"], 2),
                         ("line 0", ["--item", "4", "--line", "0", "--apply"], 2)):
    rc, out = run(*argv)
    check(f"refused: {name}: exit {want}", rc == want and snap() == b6 and SECRET not in out, (rc, out))
buf = io.StringIO()
with contextlib.redirect_stderr(buf):
    rc = S.main(["--boards-dir", str(BOARDS), "--board", "nope", "--item", "1", "--line", "3"])
check("refused: a board that does not exist: exit 2", rc == 2 and "scrub_step:" in buf.getvalue(), (rc, buf.getvalue()))

# ---- 7 the item lock is held
fd = os.open(A / "state/item.lock", os.O_RDONLY | os.O_CREAT, 0o644)
try:
    fcntl.flock(fd, fcntl.LOCK_EX)
    out = io.StringIO()
    try: S.run(S.M.resolve_board("alpha", str(BOARDS)), "4", [3], "[removed]", "", True, out=lambda x="": out.write(x + "\n"), wait_s=0.3); rc = 0; msg = ""
    except S.ScrubError as e: rc = 2; msg = str(e)
finally:
    fcntl.flock(fd, fcntl.LOCK_UN); os.close(fd)
check("lock: held by another process: refused with how to retry, nothing written", rc == 2 and "item lock" in msg and "again" in msg and "--apply" in msg and snap() == b6 and SECRET not in msg, (rc, msg))
rc, out = run("--item", "4", "--line", "3", "--apply")
check("lock: free again, the same command works", rc == 0 and SECRET not in raw(4), (rc, out))

# ---- 8 the literal stays elsewhere
rc, out = run("--item", "5", "--line", "3", "--match", SECRET, "--apply")
check("elsewhere: exit 1, read-back FAILED, names the field path, never the text", rc == 1 and "FAILED" in out and "literal left: 1" in out and "description" in out and SECRET not in out, (rc, out))
check("elsewhere: a failed read-back says the write happened and does not say scrubbed", "the write happened" in out and "scrubbed 1 line" not in out and "reminder" not in out, out)

# ---- 9 the secret is also a key (answers, next_by): the failure names no key from the data
d = steps_a(); put(6, d, OPEN_TEXT)
d6 = rd(6); d6["answers"] = {SECRET: "x"}; d6["metadata"]["next_by"][SECRET] = "home-peer"; d6["metadata"]["said"] = {SECRET: ["y"]}; (A / "store/s/6.json").write_text(json.dumps(d6, indent=1))
rc, out = run("--item", "6", "--line", "3", "--match", SECRET, "--apply")
check("key: read-back FAILED, exit 1, the places counted", rc == 1 and "FAILED" in out and "literal left: 3" in out, (rc, out))
check("key: the secret appears nowhere in the output, a data key shows as <key>", SECRET not in out and "<key>" in out and ".answers.<key>(key)" in out, out)
rc, out = run("--item", "6", "--line", "3", "--match", SECRET, "--replace", "[x]")      # a dry run on the same item
check("key: the dry run names no key either", SECRET not in out, out)

# ---- 10 a status tag on a done or dropped line
TAGGED = steps_a()
TAGGED[2]["tag"] = {"text": f"typed {SECRET} in", "state": "in progress", "ts": now0 - 2 * DAY}
TAGGED[3]["tag"] = {"text": f"also {SECRET2} here", "state": "done", "ts": now0 - 1 * DAY}
put(7, TAGGED, OPEN_TEXT); put(8, TAGGED, OPEN_TEXT)
rc, out = run("--item", "7", "--line", "3", "--line", "4", "--apply")
st = rd(7)["metadata"]["steps"]
check("tag: whole-line scrub also replaces the tag text, keeps its state and time", rc == 0 and "read-back: OK" in out and st[2]["tag"] == {"text": "[removed]", "state": "in progress", "ts": now0 - 2 * DAY} and st[3]["tag"] == {"text": "[removed]", "state": "done", "ts": now0 - 1 * DAY}, (rc, out, st))
check("tag: neither secret is left anywhere in the file or the output", SECRET not in raw(7) and SECRET2 not in raw(7) and SECRET not in out and SECRET2 not in out, out)
rc, out = run("--item", "8", "--line", "3", "--match", SECRET, "--apply")
st = rd(8)["metadata"]["steps"]
check("tag: --match replaces the literal in the tag too, the rest of the tag stays", rc == 0 and "literal left: 0" in out and st[2]["tag"]["text"] == "typed [removed] in" and SECRET not in raw(8) and SECRET2 in raw(8), (rc, out, st[2]))
b10 = snap()
rc, out = run("--item", "7", "--line", "3", "--line", "4", "--apply")
check("tag: a second run is nothing to do", rc == 0 and "nothing to do" in out and snap() == b10, (rc, out))

# ---- 11 a stored-open step whose line has left next is shown as dropped by `get` and is refused (its stored state is open)
GONE = steps_a() + [{"text": f"home-peer: gone step with {SECRET}", "status": "open"}]
put(9, GONE, OPEN_TEXT)
txt = _wt_get.stackshot_get("s9")
check("gone: get lists the step as dropped (line 5)", re.search(r"(?m)^5\. \[dropped", txt) is not None, txt)
b11 = snap()
rc, out = run("--item", "9", "--line", "5", "--apply")
check("gone: refused, nothing written, the text stays", rc == 1 and "REFUSED" in out and snap() == b11 and SECRET in raw(9), (rc, out))

# ---- 12 an empty --match is a usage error, not a whole-line scrub
b12 = snap()
rc, out = run("--item", "9", "--line", "3", "--match", "", "--apply")
check("empty match: exit 2, nothing written", rc == 2 and "--match" in out and snap() == b12 and SECRET in raw(9), (rc, out))

# ---- 13 the dry run writes nothing under state either, a stale read is not written back
b13 = snap()
rc, out = run("--item", "9", "--line", "3", "--dry-run")
check("dry-run flag: exit 0, the store and the state folder are as they were", rc == 0 and "DRY RUN" in out and snap() == b13, (rc, out))
real_lock = S.item_lock
@contextlib.contextmanager
def racing_lock(board, wait_s=0, retry=""):
    d = rd(9); d["description"] = "changed by another writer before the lock"; (A / "store/s/9.json").write_text(json.dumps(d, indent=1))      # a write between the tool's first read and its lock
    with real_lock(board, wait_s, retry): yield
S.item_lock = racing_lock
try: rc, out = run("--item", "9", "--line", "3", "--apply")
finally: S.item_lock = real_lock
d = rd(9)
check("stale: the item is read under the lock, so a write made before it is kept", rc == 0 and d["description"] == "changed by another writer before the lock" and d["metadata"]["steps"][2]["text"] == "[removed]", (rc, out, d["description"]))

# ---- 14 the literal found only in the raw file (an escaped form) fails the read-back
ESC = "tok\\nen-FAKE"                         # backslash and n, two characters: in a stored file a real line break reads the same
L = steps_a(); L[2]["text"] = f"home-peer: has {ESC} in it"
put(10, L, OPEN_TEXT)
d10 = rd(10); d10["description"] = "tok\nen-FAKE"; (A / "store/s/10.json").write_text(json.dumps(d10, indent=1))
rc, out = run("--item", "10", "--line", "3", "--match", ESC, "--apply")
check("raw: the literal left only as an escaped form in the stored file fails the read-back", rc == 1 and "FAILED" in out and "raw file" in out and "literal left: 1" in out, (rc, out))

outs = []      # every refusal's output, to look for the literal in all of them at the end
def refuse(name, want, *argv, stdin=None):
    b = snap(); rc, out = run(*argv, stdin=stdin); outs.append(out)
    check(f"refusal {name}: exit {want}, nothing written", rc == want and snap() == b, (rc, out))
    return out

# ---- 15 the literal from stdin or a file, never argv; a literal that starts with a dash
DASH = "-FAKE-DASH-2222-not-real"
D = steps_a(); D[2]["text"] = f"home-peer: key {DASH} and {DASH} twice"
put(11, D, OPEN_TEXT); put(12, D, OPEN_TEXT); put(13, D, OPEN_TEXT)
rc, out = run("--item", "11", "--line", "3", "--match-stdin", "--apply", stdin=DASH + "\n")
check("stdin: a dash-first literal works, the trailing newline is dropped, read-back OK, no text printed", rc == 0 and "literal left: 0" in out and "matches 2" in out and DASH not in raw(11) and DASH not in out, (rc, out))
check("stdin: only the literal changed", rd(11)["metadata"]["steps"][2]["text"] == "home-peer: key [removed] and [removed] twice", rd(11)["metadata"]["steps"][2])
kf = T / "match.txt"; kf.write_text(DASH + "\n", encoding="utf-8"); os.chmod(kf, 0o600)
rc, out = run("--item", "12", "--line", "3", "--match-file", str(kf), "--apply")
check("file: a mode 600 file works, a dash-first literal too, read-back OK", rc == 0 and "literal left: 0" in out and DASH not in raw(12) and DASH not in out, (rc, out))
os.chmod(kf, 0o644)
out = refuse("a group-readable --match-file", 2, "--item", "13", "--line", "3", "--match-file", str(kf), "--apply")
check("file: a group-readable file is refused with its mode and nothing read", "group or others" in out and "644" in out and DASH not in out, out)
os.chmod(kf, 0o600)
check("refusal: no such file", "cannot be opened" in refuse("a missing --match-file", 2, "--item", "13", "--line", "3", "--match-file", str(T / "none.txt"), "--apply"))
refuse("an empty stdin", 2, "--item", "13", "--line", "3", "--match-stdin", "--apply", stdin="\n")
refuse("--match and --match-stdin together", 2, "--item", "13", "--line", "3", "--match=" + DASH, "--match-stdin", "--apply", stdin=DASH + "\n")
check("--match still works for plain text", run("--item", "13", "--line", "3", "--match", "twice", "--replace", "[x]", "--apply")[0] == 0 and rd(13)["metadata"]["steps"][2]["text"].endswith("and " + DASH + " [x]"))
buf = io.StringIO()
with contextlib.redirect_stdout(buf):
    try: S.main(["--help"])
    except SystemExit: pass
check("usage: --match-stdin and --match-file are named, and --match is said not to be for a secret", "--match-stdin" in buf.getvalue() and "--match-file" in buf.getvalue() and "NOT for a secret" in buf.getvalue(), buf.getvalue())

# ---- 16 a stored-open step that left next: the exact message
G = steps_a() + [{"text": f"home-peer: gone step with {SECRET}", "status": "open"}]
put(14, G, OPEN_TEXT)
out = refuse("a stored-open line that left next", 1, "--item", "14", "--line", "5", "--apply")
want = "REFUSED, this line is open on the item (stored as open, though get lists it as dropped because its text has left next); scrub is for dropped or done lines; use update's reword on an open line"
check("gone: the exact message", want in out and "edited through update" not in out, out)
out = refuse("an open line", 1, "--item", "14", "--line", "2", "--apply")
check("open: the exact message", "REFUSED, this line is open on the item; scrub is for dropped or done lines; use update's reword on an open line" in out, out)

# ---- 17 a whole-line scrub whose old text is still elsewhere: a note, exit 0 (the docs say so)
W = steps_a(); put(15, W, OPEN_TEXT)
d15 = rd(15); d15["description"] = W[2]["text"]; (A / "store/s/15.json").write_text(json.dumps(d15, indent=1))
rc, out = run("--item", "15", "--line", "3", "--apply")
check("leftover: exit 0, a note names the field path and rerun with --match, no text", rc == 0 and "note:" in out and "description" in out and "--match" in out and SECRET not in out, (rc, out))

# ---- 18 each scrub that changed something leaves its own History line
H = steps_a(); put(16, H, OPEN_TEXT)
run("--item", "16", "--line", "3", "--match", SECRET, "--replace", "[one]", "--apply")
rc, out = run("--item", "16", "--line", "3", "--match", "password", "--replace", "[two]", "--apply")
log = rd(16)["metadata"]["front_quiet"]["log"]
check("history: two scrubs of line 3 in a row leave two History lines, with their own times", rc == 0 and len(log) == 2 and log[0]["text"] == log[1]["text"] and log[0]["at"] < log[1]["at"], (rc, out, log))
check("history: a run that changed nothing adds none", run("--item", "16", "--line", "3", "--match", "password", "--apply")[0] == 0 and len(rd(16)["metadata"]["front_quiet"]["log"]) == 2)

# ---- 19 a literal that is too short
out = refuse("a short literal", 2, "--item", "4", "--line", "3", "--match", "zq9", "--apply")
check("short: a plain message, no literal", "shorter than 4 characters" in out and "zq9" not in out, out)
out = refuse("a short literal in a dry run", 2, "--item", "4", "--line", "3", "--match", "zq9")
check("short: a dry run refuses too", "shorter than 4 characters" in out, out)

# ---- 20 a store that cannot be read: one plain line, exit 2, no path, no literal
real_read = S.M.read_item
def boom(exc):
    def f(path): raise exc
    return f
for exc in (OSError(13, "Permission denied", f"/x/{SECRET}/s/4.json"), UnicodeDecodeError("utf-8", b"\xff", 0, 1, f"bad {SECRET}")):
    S.M.read_item = boom(exc)
    try: rc, out = run("--item", "4", "--line", "3", "--apply")
    finally: S.M.read_item = real_read
    outs.append(out)
    check(f"unreadable store ({type(exc).__name__}): exit 2, one plain line, no path, no literal, no traceback", rc == 2 and len(out.strip().splitlines()) == 1 and "could not be read" in out and SECRET not in out and "/x/" not in out and "Traceback" not in out, (rc, out))

# ---- 21 dry-run refusals: exit 1, and the literal in no refusal line
rc, out = run("--item", "4", "--line", "2"); outs.append(out)
check("dry-run refusal: an open line exits 1 and writes nothing", rc == 1 and "REFUSED" in out, (rc, out))
rc, out = run("--item", "4", "--line", "9", "--dry-run"); outs.append(out)
check("dry-run refusal: a line the checklist lacks exits 1", rc == 1 and "REFUSED" in out, (rc, out))
rc, out = run("--item", "14", "--line", "5", "--match", SECRET); outs.append(out)
check("dry-run refusal: a stored-open line that left next exits 1", rc == 1 and "REFUSED" in out, (rc, out))
check("no refusal line holds the literal", all(SECRET not in o and DASH not in o for o in outs), [o for o in outs if SECRET in o or DASH in o])

print(f"\n{len(ran)} checks, {len(fails)} failed")
sys.exit(1 if fails else 0)
