"""Scenario test for the shared helpers of core/: atomic.py (a file replaced whole), statefile.py (a state file read), proc.py (a child process), flock.py (a file lock), text.py and nums.py.
A scratch folder and this Python as the one child process; no live store, no network, no server.

    tests/run-suite shared_helpers        → exit 0 / 1"""
import contextlib, io, json, os, pathlib, stat, subprocess, sys

SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
sys.path.insert(0, SCR); sys.path.insert(0, STACK)
import _scratch

from stackshot.core import atomic, flock, nums, proc, statefile, text

fails = []; ran = []
def check(name, ok, detail=""):
    ran.append(name)
    if not ok: fails.append(name); print(f"FAIL {name}\n     {str(detail)[:900]}")

def raised(f):
    """the exception `f()` raised, None when it returned"""
    try: f()
    except BaseException as e: return e
    return None

T = pathlib.Path(_scratch.mkdtemp(prefix="shared-helpers-"))
def names(d=T): return sorted(p.name for p in d.iterdir())

real_replace = os.replace
def broken(*a, **k): raise OSError("no move")

@contextlib.contextmanager
def move_fails():
    os.replace = broken
    try: yield
    finally: os.replace = real_replace

# ---- atomic.write_text
w = T / "w"; w.mkdir()
p = w / "state.json"; tmp = w / ".state.json.tmp"
moves = []
os.replace = lambda a, b: (moves.append((a, b)), real_replace(a, b))[1]
try: atomic.write_text(p, "é\n", tmp=tmp)
finally: os.replace = real_replace
check("write_text: utf-8, and the caller's temporary name is the one moved over the file", p.read_bytes() == "é\n".encode() and moves == [(tmp, p)] and names(w) == ["state.json"], (moves, names(w)))
mask = os.umask(0o027)
try: atomic.write_text(w / "moded", "x", tmp=w / "moded.tmp")
finally: os.umask(mask)
check("write_text: the mode is the umask's", stat.S_IMODE((w / "moded").stat().st_mode) == 0o640, oct((w / "moded").stat().st_mode))
(w / "moded").unlink()
with move_fails():
    e = raised(lambda: atomic.write_text(p, "new", tmp=tmp))
check("write_text: a failed move raises and leaves the old file and the temporary one", isinstance(e, OSError) and p.read_text(encoding="utf-8") == "é\n" and names(w) == [".state.json.tmp", "state.json"], (e, names(w)))
tmp.unlink()
with move_fails():
    e = raised(lambda: atomic.write_text(p, "new", tmp=tmp, unlink_on_error=True))
check("write_text, unlink_on_error: a failed move raises, the old file stays and no temporary file does", isinstance(e, OSError) and p.read_text(encoding="utf-8") == "é\n" and names(w) == ["state.json"], (e, names(w)))
e = raised(lambda: atomic.write_text(w / "gone/x", "x", tmp=w / "gone/x.tmp", unlink_on_error=True))
check("write_text: no folder is made", isinstance(e, FileNotFoundError) and not (w / "gone").exists(), e)

# ---- atomic.write_fresh
f = T / "f"; f.mkdir(); q = f / "list.json"
moves = []
os.replace = lambda a, b: (moves.append(pathlib.Path(a)), real_replace(a, b))[1]
mask = os.umask(0o022)
try: atomic.write_fresh(q, "é\n", prefix=".list.json.", suffix=".tmp")
finally: os.replace = real_replace; os.umask(mask)
check("write_fresh: utf-8 at mode 0600, through a new temporary file beside the file", q.read_bytes() == "é\n".encode() and stat.S_IMODE(q.stat().st_mode) == 0o600
      and moves[0].parent == f and moves[0].name.startswith(".list.json.") and moves[0].name.endswith(".tmp") and names(f) == ["list.json"], (moves, names(f)))
with move_fails():
    e = raised(lambda: atomic.write_fresh(q, "new", prefix=".list."))
check("write_fresh: a failed move raises, the old file stays and no temporary file does", isinstance(e, OSError) and q.read_text(encoding="utf-8") == "é\n" and names(f) == ["list.json"], (e, names(f)))
e = raised(lambda: atomic.write_fresh(q, "\udcff", prefix=".list."))
check("write_fresh: a text utf-8 cannot hold raises and leaves no temporary file", isinstance(e, UnicodeEncodeError) and names(f) == ["list.json"], (e, names(f)))

# ---- atomic: bytes, fsync, mode, quiet_unlink
b = T / "b"; b.mkdir(); r = b / "r"
synced = []
real_fsync = os.fsync
os.fsync = lambda fd: (synced.append(os.fstat(fd).st_size), real_fsync(fd))[1]
try:
    atomic.write_text(r, b"a\r\n\xff", tmp=b / "r.tmp")
    plain = (r.read_bytes(), list(synced))
    atomic.write_text(r, "é", tmp=b / "r.tmp", fsync=True)
    named = (r.read_bytes(), list(synced))
    del synced[:]
    atomic.write_fresh(r, b"\x00\xff", prefix=".r.", fsync=True)
    fresh = (r.read_bytes(), list(synced))
finally: os.fsync = real_fsync
check("write_text and write_fresh: bytes are written as they are, text as utf-8", (plain[0], named[0], fresh[0]) == (b"a\r\n\xff", "é".encode(), b"\x00\xff"), (plain, named, fresh))
check("fsync: the whole file is flushed to disk before the move, and only when asked", (plain[1], named[1], fresh[1]) == ([], [2], [2]), (plain, named, fresh))
mask = os.umask(0o277)
try: atomic.write_fresh(r, "x", prefix=".r.", mode=0o600)
finally: os.umask(mask)
check("write_fresh, mode: set whatever the umask says", stat.S_IMODE(r.stat().st_mode) == 0o600, oct(r.stat().st_mode))
(b / "d.tmp").mkdir()      # a temporary name that can be neither written nor unlinked
loud = raised(lambda: atomic.write_text(r, "x", tmp=b / "d.tmp", unlink_on_error=True))
quiet = raised(lambda: atomic.write_text(r, "x", tmp=b / "d.tmp", unlink_on_error=True, quiet_unlink=True))
check("write_text, quiet_unlink: a removal that fails too leaves the first error the one raised", loud is not None and loud.__context__ is not None and isinstance(quiet, IsADirectoryError) and quiet.__context__ is None
      and r.read_text(encoding="utf-8") == "x", (loud, quiet, getattr(loud, "__context__", None)))

# ---- statefile.read_json
s = T / "s"; s.mkdir(); j = s / "queue.json"
def read():
    err = io.StringIO()
    with contextlib.redirect_stderr(err):
        got = statefile.read_json(j, said="the-queue")
    return got, err.getvalue()
def aside(): return sorted(n for n in names(s) if ".corrupt-" in n)
check("read_json: no file reads as None and says nothing", read() == (None, ""), read())
j.write_text(json.dumps({"a": 1}), encoding="utf-8")
check("read_json: an object is returned", read() == ({"a": 1}, ""))
(s / "queue.json.corrupt-1").write_text("older", encoding="utf-8")
j.write_text("[1]", encoding="utf-8")
got, said = read()
check("read_json: a file that holds no object is set aside and said", got is None and not j.exists() and len(aside()) == 1 and (s / aside()[0]).read_text(encoding="utf-8") == "[1]"
      and said.startswith("the-queue: ") and said.count("\n") == 1, (got, said, names(s)))
j.write_text("{", encoding="utf-8")
read()
check("read_json: only the newest set-aside copy is kept", len(aside()) == 1 and (s / aside()[0]).read_text(encoding="utf-8") == "{", names(s))
j.write_bytes(b"\xff")
e = raised(read)
check("read_json: a file that is not utf-8 raises and stays", isinstance(e, UnicodeDecodeError) and j.read_bytes() == b"\xff", (e, names(s)))
j.unlink(); j.mkdir()
e = raised(read)
check("read_json: a file that cannot be read raises", isinstance(e, OSError) and not isinstance(e, FileNotFoundError), e)

# ---- proc
calls = []
real_run = subprocess.run
subprocess.run = lambda cmd, **kw: (calls.append((cmd, kw)), "answer")[1]
try: got = proc.git(T / "repo", "log", "-1", timeout=3, text=True)
finally: subprocess.run = real_run
check("git: `git -C <repo>`, the output captured, the time limit and the caller's options passed on", got == "answer"
      and calls == [(["git", "-C", str(T / "repo"), "log", "-1"], {"capture_output": True, "timeout": 3, "text": True})], calls)
r = proc.run([sys.executable, "-c", "import sys; sys.stdout.write('out'); sys.stderr.write('err'); sys.exit(3)"], timeout=60)
check("run: stdout and stderr come back as bytes, and a nonzero exit does not raise", (r.returncode, r.stdout, r.stderr) == (3, b"out", b"err"), r)
e = raised(lambda: proc.run([sys.executable, "-c", "import time; time.sleep(30)"], timeout=0.2))
check("run: the time limit raises TimeoutExpired", isinstance(e, subprocess.TimeoutExpired), e)
check("run: a call with no time limit is refused", isinstance(raised(lambda: proc.run([sys.executable, "-V"])), TypeError) and isinstance(raised(lambda: proc.git(T, "status")), TypeError))

# ---- flock.held
import fcntl

def is_free(path):
    """whether another open of `path` can take the lock now"""
    with open(path, "a") as g:
        try: fcntl.flock(g, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError: return False
        fcntl.flock(g, fcntl.LOCK_UN)
        return True

lk = T / "locks" / "deeper" / "a.lock"
with flock.held(lk):
    check("flock.held: makes the folder, and the lock is taken inside the block", lk.is_file() and not is_free(lk))
check("flock.held: free after the block, the file stays", lk.is_file() and is_free(lk))

def body():
    with flock.held(str(lk)): raise KeyError("body")
check("flock.held: a failing block raises its own error and frees the lock", isinstance(raised(body), KeyError) and is_free(lk))
lk.write_text("kept")
with flock.held(lk, mode="a"): pass
kept = lk.read_text()
with flock.held(lk): pass
check("flock.held: mode a leaves the file's text, the default w empties it", (kept, lk.read_text()) == ("kept", ""), (kept, lk.read_text()))
real_fcntl, flock.fcntl = flock.fcntl, None
try:
    with flock.held(lk): unlocked = is_free(lk)
finally:
    flock.fcntl = real_fcntl
check("flock.held: without fcntl the file is opened and no lock is taken", unlocked)

# ---- text and numbers
check("one_line: runs of white space become one space, the ends are trimmed", text.one_line("  a \n\t b\r\n c ") == "a b c")
check("one_line: a false value reads as empty, another is written as str() does", [text.one_line(v) for v in (None, "", 0, False, 7, ["x"])] == ["", "", "", "", "7", "['x']"])
odd = (None, "", 0, 3, 2.5, True, "4", " 5 ", "no", [], [1], {}, object())
check("float_or_zero: what float() takes", [nums.float_or_zero(v) for v in odd] == [0.0, 0.0, 0.0, 3.0, 2.5, 1.0, 4.0, 5.0, 0.0, 0.0, 0.0, 0.0, 0.0])
check("number_or_zero: an int or a float only", [nums.number_or_zero(v) for v in odd] == [0.0, 0.0, 0.0, 3.0, 2.5, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0])
check("text_or_empty: a string is trimmed, anything else reads as empty", [text.text_or_empty(v) for v in ("  a  b \n", "", None, 7, ["x"])] == ["a  b", "", "", "", ""])
check("finite_or_none: an int or a float within the limit, else None", [nums.finite_or_none(v, 100.0) for v in (0, -100, 2.5, 101, 10 ** 400, float("inf"), float("nan"), True, "4", None)] == [0.0, -100.0, 2.5, None, None, None, None, None, None, None])

print(f"{len(ran) - len(fails)}/{len(ran)} checks passed")
sys.exit(1 if fails else 0)
