#!/usr/bin/env python3
"""Scenario test for a kill of vm/create.py while a command of its own runs: SIGTERM or SIGHUP ends the command and its child, wherever in
the wait for the child it lands. No VM, unit or disk: every command is a stand-in in a scratch folder, started by create.py's `act` and
`ask` in a probe process of its own, under a time limit.

    tests/run-suite vm_kill   → exit 0 / 1"""
import os, pathlib, signal, subprocess, sys, time

SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
sys.path.insert(0, SCR)
import _scratch

fails = []; ran = []
def check(name, cond, got=None):
    ran.append(name)
    if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[-900:]}" if got is not None else ""))

tmp = pathlib.Path(_scratch.mkdtemp(prefix="vmk-")).resolve()


def stand_in(name, body):
    p = tmp / name
    p.write_text("#!/bin/sh\n" + body); p.chmod(0o755)
    return str(p)


# what waits long is a copy of `sleep` under a name of this test's, so that what a failing run leaves can be told from any other and ended
(tmp / "own").mkdir()
HOLDER = str(tmp / "own" / "sleep")      # under its own name: a `sleep` that is one program with other tools goes by the name it is started as
pathlib.Path(HOLDER).write_bytes(pathlib.Path("/bin/sleep").resolve().read_bytes()); os.chmod(HOLDER, 0o755)
# `$1` is the signal to send to what started it, `$2` where it writes its process id; `exec` keeps that id for the wait
KILLS_PARENT = stand_in("kills-parent", f'echo $$ >"$2"\nkill -"$1" $PPID\nexec "{HOLDER}" 40\n')
SLEEPS = stand_in("sleeps", "exec sleep 1\n")
SAYS = stand_in("says", 'kill -HUP $$\nkill -TERM $$\necho cleaned\n')      # signals that reach a command of the cleanup
# a command whose own child keeps its output open after it is gone
LEAVES_HOLDER = stand_in("leaves-holder", f'"{HOLDER}" 40 &\necho $! >"$2"\nkill -"$1" $PPID\nwait\n')

PROBE = r'''
import os, signal, subprocess, sys
sys.path.insert(0, os.path.join(sys.argv[1], "vm"))
import create
verb, argv = sys.argv[2], sys.argv[3:]

if verb.startswith("lock-"):
    # the one instant that matters, hit on purpose: the signal lands just after Popen has taken its wait lock and before the `try` that gives
    # it back
    number = signal.Signals[verb.split("-")[1]]

    class Lock:
        sent = False
        def __init__(self, real): self.real = real
        def acquire(self, *a):
            got = self.real.acquire(*a)
            if got and not Lock.sent:
                Lock.sent = True
                os.kill(os.getpid(), number)
            return got
        def release(self): self.real.release()
        def __enter__(self): self.acquire()
        def __exit__(self, *a): self.release()

    init = subprocess.Popen.__init__
    def hooked(self, *a, **k):
        init(self, *a, **k)
        self._waitpid_lock = Lock(self._waitpid_lock)
    subprocess.Popen.__init__ = hooked

create.catch_kills()
try:
    create.ask(argv) if verb.endswith("ask") else create.act(argv)
    print("returned")
except create.Killed as e:
    print(e, flush=True)
    os.kill(os.getpid(), signal.SIGTERM); os.kill(os.getpid(), signal.SIGHUP)      # a second one, during the cleanup
    print(create.ask([os.environ["SAYS"]]).strip())
'''


def probe(verb, *argv):
    """(exit code, what it printed); ("hung", ...) where it did not end in time"""
    try:
        r = subprocess.run([sys.executable, "-c", PROBE, STACK, verb, *argv], env={**os.environ, "SAYS": SAYS}, capture_output=True, text=True, timeout=20)
    except subprocess.TimeoutExpired:
        return "hung", "still running after 20 s"
    return r.returncode, r.stdout + r.stderr


def alive(pid):
    """a process that has not ended: a zombie has"""
    try:
        return pathlib.Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()[0] != "Z"
    except OSError:
        return False


def end_holder(pid_file):
    """the stand-in of this test's that a run left behind, and no other process"""
    if not pid_file.is_file():
        return
    pid = int(pid_file.read_text())
    try:
        if os.readlink(f"/proc/{pid}/exe") == HOLDER: os.kill(pid, signal.SIGKILL)
    except OSError:
        pass


for name in ("SIGTERM", "SIGHUP"):
    ended = (0, f"killed by {name}\ncleaned\n")
    for how in ("act", "ask"):
        got = probe(f"lock-{name}-{how}", SLEEPS)
        check(f"{name} just after the wait lock is taken ends `{how}`", got == ended, got)

        pid_file = tmp / f"{name}-{how}.pid"
        start = time.monotonic()
        try:
            got = probe(how, KILLS_PARENT, name[3:], str(pid_file))
            check(f"{name} while `{how}`'s command runs ends the run, a second signal is not heard and the cleanup's command goes through",
                  got == ended and time.monotonic() - start < 15, got)
            check(f"... and the command of `{how}` is gone ({name})", pid_file.is_file() and not alive(int(pid_file.read_text())))
        finally:
            end_holder(pid_file)

# the output of a killed command may stay open: the kill does not wait for it to close
pid_file = tmp / "holder.pid"
try:
    got = probe("ask", LEAVES_HOLDER, "TERM", str(pid_file))
    check("a kill does not wait for a grandchild that holds the output", got == (0, "killed by SIGTERM\ncleaned\n"), got)
finally:
    end_holder(pid_file)

print(f"{len(ran) - len(fails)}/{len(ran)} passed")
_scratch.cleanup()
sys.exit(1 if fails else 0)
