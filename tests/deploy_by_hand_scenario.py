"""tools/deploy_by_hand.sh: one commit deployed on the server box by hand.

Fake `ssh` (runs the script here, with the server's HOME), `gh` and `curl` on PATH; the server's checkout is a clone of a
throwaway origin with a fake deploy.sh and config reader. Checks: what is refused before the server is reached (arguments, CI
not green, CI not checkable), what is refused there (not on origin/main, the lock held), a good deploy, the rollback after a
failed deploy.sh and after a silent /healthz (with the exact environment), no rollback when HEAD did not move, a failed
rollback, and a lost connection (the deploy runs to its end).
"""
import fcntl
import os
import subprocess
import sys

import _scratch

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPT = os.path.join(ROOT, "tools", "deploy_by_hand.sh")
tmp = _scratch.mkdtemp(prefix="dbh-")
server, work, fakes = (os.path.join(tmp, n) for n in ("server", "work", "bin"))
state, prod = os.path.join(server, "state"), os.path.join(server, "stackshot")
failures = []


def check(name, ok, detail=""):
    print(("  ok   " if ok else "  FAIL ") + name + ("" if ok else f": {detail}"))
    if not ok:
        failures.append(name)


def write(path, text, mode=0o755):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as f:
        f.write(text)
    os.chmod(path, mode)


def read(path):
    try:
        with open(path) as f:
            return f.read()
    except FileNotFoundError:
        return ""


env = dict(os.environ, HOME=os.path.join(tmp, "home"), PATH=fakes + os.pathsep + os.environ["PATH"], FAKE_SERVER=server,
           DEPLOY_BY_HAND_HEALTH_TRIES="1", GIT_CONFIG_GLOBAL="/dev/null", GIT_CONFIG_SYSTEM="/dev/null",
           GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@t", GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@t")
for key in ("DEPLOY_BY_HAND_CHECKOUT", "DEPLOY_LOCK_FILE"):
    env.pop(key, None)


def git(cwd, *args):
    return subprocess.run(["git", *args], cwd=cwd, env=env, check=True, capture_output=True, text=True).stdout.strip()


write(os.path.join(fakes, "ssh"), """#!/bin/bash
while [ "$1" = -o ]; do shift 2; done
shift
echo reached >> "$FAKE_SERVER/reached"
cd "$FAKE_SERVER" || exit 1
if [ -e "$FAKE_SERVER/drop" ]; then HOME="$FAKE_SERVER" "$@" > >(true) 2>&1; exit 255; fi
HOME="$FAKE_SERVER" exec "$@"
""")
write(os.path.join(fakes, "gh"), """#!/bin/bash
[ -z "${FAKE_GH_FAIL:-}" ] || exit 1
echo "${FAKE_CI-completed success}"
""")
write(os.path.join(fakes, "curl"), """#!/bin/bash
echo "$*" >> "$FAKE_SERVER/curls"
[ ! -e BAD_HEALTH ]
""")

os.makedirs(work)
git(work, "init", "-q", "-b", "main")
write(os.path.join(work, "stackshot", "core", "config.py"), """import os, sys
print({"releases": os.path.join(os.environ["HOME"], "state"), "server.port": "8123", "server.socket": "~/s.sock"}[sys.argv[-1]])
""")
write(os.path.join(work, "deploy.sh"), """#!/bin/bash
if [ "${DEPLOY_ROLLBACK:-}" = 1 ]; then
    held=held; flock -n "$DEPLOY_LOCK_FILE" true && held=free
    echo "rollback to=$DEPLOY_TO down=$DEPLOY_BOARDS_DOWN_BEFORE lock=$DEPLOY_LOCK_FILE $held" >> "$HOME/calls"
    [ ! -e "$HOME/norollback" ] || exit 1
    git reset -q --hard "$DEPLOY_TO"; exit
fi
echo "deploy to=$DEPLOY_TO" >> "$HOME/calls"
[ ! -e "$HOME/refuses" ] || { echo "deploy refused: not today"; exit 1; }
sleep 0.3
echo "deploying"
git reset -q --hard "$DEPLOY_TO"
[ ! -e "$HOME/fails" ] || { echo "a step failed"; exit 1; }
""")
git(work, "add", "-A")
git(work, "commit", "-qm", "base")
old = git(work, "rev-parse", "HEAD")
write(os.path.join(work, "new"), "new\n")
git(work, "add", "-A")
git(work, "commit", "-qm", "new")
new = git(work, "rev-parse", "HEAD")
write(os.path.join(work, "BAD_HEALTH"), "x\n")
git(work, "add", "-A")
git(work, "commit", "-qm", "unhealthy")
unhealthy = git(work, "rev-parse", "HEAD")
git(work, "checkout", "-q", "-b", "side", old)
git(work, "commit", "-q", "--allow-empty", "-m", "side")
side = git(work, "rev-parse", "HEAD")
git(work, "checkout", "-q", "main")


def fresh(*faults):
    """A server box on the old commit, with the named fault files."""
    subprocess.run(["rm", "-rf", "--", server], check=True)
    os.makedirs(server)
    git(tmp, "clone", "-q", work, prod)
    git(prod, "reset", "-q", "--hard", old)
    for name in faults:
        write(os.path.join(server, name), "", 0o644)


def run(sha, host="box", **extra):
    return subprocess.run(["bash", SCRIPT, host, sha], env=dict(env, **extra), capture_output=True, text=True, timeout=120)


def head():
    return git(prod, "rev-parse", "HEAD")


def calls():
    return read(os.path.join(server, "calls")).splitlines()


def log():
    return read(os.path.join(state, "deploy-by-hand.log")).splitlines()


rollback = f"rollback to={old} down=unknown lock={state}/deploy.lock held"

print("== refused before the server is reached")
fresh()
for name, sha, host, extra, words in (
        ("a short commit", new[:12], "box", {}, "not a full 40-hex commit"),
        ("a host that reads as an option", new, "-oProxyCommand=x", {}, "is not a host name"),
        ("CI failed", new, "box", {"FAKE_CI": "completed failure"}, "CI on main is not green"),
        ("CI running", new, "box", {"FAKE_CI": "in_progress "}, "CI on main is not green"),
        ("no CI run", new, "box", {"FAKE_CI": ""}, "could not check CI"),
        ("gh fails", new, "box", {"FAKE_GH_FAIL": "1"}, "could not check CI")):
    r = run(sha, host, **extra)
    check(name, r.returncode == 1 and words in r.stderr, r.stderr)
check("the server was not reached", not os.path.exists(os.path.join(server, "reached")))

print("== refused on the server")
r = run(side)
check("a commit not on origin/main", r.returncode == 1 and "is not on origin/main" in r.stderr and not calls(), r.stderr)
os.makedirs(state, exist_ok=True)
with open(os.path.join(state, "deploy.lock"), "w") as held:
    fcntl.flock(held, fcntl.LOCK_EX)
    r = run(new)
check("the deploy lock is held", r.returncode == 1 and "holds the deploy lock" in r.stderr and not calls(), r.stderr)

print("== a good deploy")
fresh()
r = run(new)
check("deployed, one line, logged", r.returncode == 0 and head() == new and len(r.stdout.splitlines()) == 1
      and r.stdout.strip().endswith(f"deploy-by-hand {new}: deployed; live {new}") and log() == r.stdout.splitlines(),
      r.stdout + r.stderr)
check("/healthz asked on the socket", f"--unix-socket {server}/s.sock http://127.0.0.1:8123/healthz" in read(
    os.path.join(server, "curls")), read(os.path.join(server, "curls")))

print("== failures")
fresh("fails")
r = run(new)
check("deploy.sh fails after it moved: rolled back under the lock",
      r.returncode == 1 and head() == old and calls() == [f"deploy to={new}", rollback]
      and f"failed (deploy.sh exit 1), rolled back; live {old}" in r.stdout and "a step failed" in r.stdout, r.stdout)
fresh()
r = run(unhealthy)
check("/healthz silent: rolled back", r.returncode == 1 and head() == old and calls()[-1:] == [rollback]
      and f"failed (/healthz did not answer), rolled back; live {old}" in r.stdout, r.stdout)
fresh("refuses")
r = run(new)
check("HEAD did not move: no rollback", r.returncode == 1 and calls() == [f"deploy to={new}"]
      and f"checkout not moved; live {old}" in r.stdout, r.stdout)
fresh("fails", "norollback")
r = run(new)
check("a failed rollback is said", r.returncode == 1 and f"rollback failed; live {new}" in r.stdout, r.stdout)

print("== the connection drops")
fresh("drop")
r = run(new)
check("the deploy runs to its end and is logged", r.returncode == 1 and "connection was lost" in r.stderr and head() == new
      and len(log()) == 1 and log()[0].endswith(f"deployed; live {new}"), f"{log()} {r.stderr}")

sys.exit(1 if failures else 0)
