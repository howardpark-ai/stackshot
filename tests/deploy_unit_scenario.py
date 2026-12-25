"""Scenario test for the deploy unit (tools/deploy_unit.py, units/stackshot-deploy.service.in, docs/deploy-unit.md): real git, a local bare repository standing for GitHub, a server checkout and a release checkout of it,
and stand-ins for deploy.sh, tools/board_health.py and stackshot/core/config.py. No systemd, no network, no live server. The scratch folder is removed when the suite ends."""
import fcntl
import json
import os
import pathlib
import re
import shutil
import subprocess
import sys
import tempfile

STACK = pathlib.Path(__file__).resolve().parent.parent
UNIT = STACK / "tools/deploy_unit.py"

FAILED = []


def check(name, ok, got=""):
    print(("ok   " if ok else "FAIL ") + name + ("" if ok else f"  -> {got!r}"))
    if not ok:
        FAILED.append(name)


# deploy.sh's stand-in: logs its settings, moves HEAD to DEPLOY_TO; a commit holding a file `broken` moves and then fails
DEPLOY = """#!/bin/sh
echo "to=$DEPLOY_TO rollback=${DEPLOY_ROLLBACK:-} down=$DEPLOY_BOARDS_DOWN_BEFORE" >> ../deploys.log
git reset --quiet --hard "$DEPLOY_TO" || exit 1
[ ! -f broken ] || { echo "healthz did not answer"; exit 1; }
echo "  restarted stackshot.service"
"""
# the board check's stand-in: one board, down while ../board-down exists, or once the checkout holds `kills-board`
HEALTH = """import os, sys
bad = os.path.exists("../board-down") or os.path.exists("kills-board")
print(("FAIL stackshot-board-x.service: no answer" if bad else "ok stackshot-board-x.service"))
sys.exit(1 if bad else 0)
"""
CONFIG = """import pathlib, sys
print(pathlib.Path(__file__).resolve().parents[3] / "state")
"""

ENV = {"PATH": os.environ["PATH"], "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": "/dev/null", "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.invalid", "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.invalid"}


def sh(cwd, *args, **kw):
    return subprocess.run(args, cwd=cwd, env=ENV, capture_output=True, text=True, **kw)


def git(cwd, *args, **kw):
    r = sh(cwd, "git", *args, **kw)
    if r.returncode:
        raise AssertionError((args, r.stderr))
    return r.stdout.strip()


class World:
    """origin (bare), release (where requests are written and commits made) and server (where the unit runs), with main at `good`."""

    def __init__(self, root):
        self.d = root
        self.origin, self.release, self.server = root / "origin.git", root / "release", root / "server"
        git(root, "init", "--quiet", "--bare", "-b", "main", str(self.origin))
        git(root, "clone", "--quiet", str(self.origin), str(self.release))
        for rel, text in (("deploy.sh", DEPLOY), ("tools/board_health.py", HEALTH), ("stackshot/core/config.py", CONFIG), ("tools/deploy_unit.py", UNIT.read_text())):
            (self.release / rel).parent.mkdir(parents=True, exist_ok=True)
            (self.release / rel).write_text(text)
        (self.release / "deploy.sh").chmod(0o755)
        self.first = self.commit("first")
        self.good = self.commit("good")
        git(root, "clone", "--quiet", str(self.origin), str(self.server))

    def commit(self, name, *files, push=True, drop=()):
        for f in (name, *files):
            (self.release / f).write_text(name)
        for f in drop:
            (self.release / f).unlink()
        git(self.release, "add", "-A")
        git(self.release, "commit", "--quiet", "-m", name)
        if push:
            git(self.release, "push", "--quiet", "origin", "HEAD:main")
        return git(self.release, "rev-parse", "HEAD")

    def write(self, target, rollback="-", passed="1"):
        r = sh(self.release, sys.executable, "tools/deploy_unit.py", "write", target, rollback, passed)
        assert r.returncode == 0, r.stderr
        return r.stdout.strip()

    def forge(self, message, parents=()):
        """Put a commit (or, with message None, a blob) at the request ref, past `write`."""
        if message is None:
            sha = git(self.release, "hash-object", "-w", "--stdin", input="stackshot deploy request 1\n")
        else:
            tree = git(self.release, "mktree", input="")
            sha = git(self.release, "commit-tree", tree, *(a for p in parents for a in ("-p", p)), "-F", "-", input=message)
        git(self.release, "push", "--quiet", "origin", f"+{sha}:refs/stackshot/deploy-request")
        return sha

    def run(self):
        return sh(self.server, sys.executable, "-I", "tools/deploy_unit.py")

    def result(self, rid):
        return sh(self.server, sys.executable, "tools/deploy_unit.py", "result", rid)

    def head(self):
        return git(self.server, "rev-parse", "HEAD")

    def state(self, name):
        p = self.d / "state" / name
        return p.read_text() if p.exists() else ""

    def records(self):
        return [json.loads(line) for line in self.state("deploy-record.jsonl").splitlines()]

    def deploys(self):
        p = self.d / "deploys.log"
        return p.read_text().splitlines() if p.exists() else []


def scenarios(root):
    def world(name):
        (root / name).mkdir()
        return World(root / name)

    w = world("good")
    r = w.run()
    check("no request ref: nothing to do, status 0, nothing recorded", r.returncode == 0 and "no deploy request" in r.stdout and w.records() == [] and w.deploys() == [], (r.returncode, r.stdout, r.stderr))
    new = w.commit("new")
    rid = w.write(new, w.good)
    r = w.run()
    check("a request for a commit on main: the server fetches it, deploys the target, records last-good", r.returncode == 0 and w.head() == new and w.state("last-good").strip() == new and w.deploys() == [f"to={new} rollback= down="], (r.returncode, r.stdout, r.stderr, w.deploys()))
    rec = w.records()
    check("…the record names the request, the move and the status", len(rec) == 1 and (rec[0]["request"], rec[0]["from"], rec[0]["to"], rec[0]["status"], rec[0]["passed"]) == (rid, w.good, new, 0, True), rec)
    got = w.result(rid)
    check("…`result <id>` prints deploy.sh's output and ends with its status", got.returncode == 0 and "  restarted stackshot.service" in got.stdout, (got.returncode, got.stdout))
    r = w.run()
    check("the same request again is not run", r.returncode == 0 and "was run already" in r.stdout and len(w.deploys()) == 1 and len(w.records()) == 1, (r.stdout, w.deploys()))
    check("`result` of a request never run, and of a path: refused", w.result("0" * 40).returncode == 1 and w.result("../last-good").returncode == 2)
    newer = w.commit("newer")
    w.write(newer, new, "0")
    r = w.run()
    check("passed 0: deployed, last-good stays", r.returncode == 0 and w.head() == newer and w.state("last-good").strip() == new, (r.stdout, w.state("last-good")))
    rid = w.write(new, new, "0")
    r = w.run()
    check("target = rollback, older than the checkout: deploy.sh's rollback", r.returncode == 0 and w.head() == new and w.deploys()[-1] == f"to={new} rollback=1 down=" and w.state("last-good").strip() == new, (r.stdout, w.deploys()))

    w = world("refused")
    base = w.head()
    side = w.commit("side", push=False)
    git(w.release, "push", "--quiet", "origin", "HEAD:refs/heads/side")
    git(w.release, "reset", "--quiet", "--hard", w.good)
    new = w.commit("new")
    newer = w.commit("newer")

    def refused(name, rid, words):
        r = w.run()
        got = w.result(rid)
        rec = w.records()[-1]
        check(f"refused: {name}", r.returncode == 1 and words in r.stdout and w.head() == base and w.deploys() == [] and w.state("last-good") == "" and (rec["request"], rec["status"]) == (rid, 1) and got.returncode == 1 and words in got.stdout,
              (r.returncode, r.stdout, r.stderr, w.deploys()))

    refused("a target that is not on origin/main (it is on origin, on another branch)", w.write(side), "on origin/main")
    git(w.server, "fetch", "--quiet", "origin", "side")
    refused("the same when the server already holds that commit", w.write(side), "is not on origin/main")
    refused("a rollback that is not on origin/main", w.write(new, side), "rollback " + side[:12] + " is not on origin/main")
    refused("a target origin does not have at all", w.write("1" * 40), "is not a commit on origin/main")
    refused("a rollback newer than the target", w.write(new, newer), "is not an older commit than the target")
    ok = f"stackshot deploy request 1\n\ntarget {new}\nrollback -\npassed 1\nnonce {'0' * 32}\n"
    for name, message in (("free text", "deploy main please\n"), ("a short commit id", ok.replace(new, new[:12])), ("a ref name for a commit id", ok.replace(new, "origin/main")), ("a shell word in a field", ok.replace(new, f"{new};id")),
                          ("an extra line", ok + "target " + new + "\n"), ("an unknown version", ok.replace("request 1", "request 2")), ("a huge message", ok + "x" * 100000 + "\n")):
        refused(f"malformed: {name}", w.forge(message), "the request is malformed")
    refused("forged: a commit with a parent (a main commit's tree of history)", w.forge(ok, parents=[side]), "the request is malformed")
    refused("forged: a blob at the ref", w.forge(None), "the request is not a commit")
    tag_message = ok.replace(f"target {new}", "target " + git(w.release, "rev-parse", new + "^{tree}"))
    refused("forged: a tree for a commit", w.forge(tag_message), "is not a commit on origin/main")
    bare = w.commit("bare", drop=["tools/deploy_unit.py"])
    shutil.copy(UNIT, w.release / "tools/deploy_unit.py")   # the release checkout still has it, to write the request with
    refused("a commit without the unit's script", w.write(bare), "has no tools/deploy_unit.py")

    w = world("fails")
    broken = w.commit("broken")
    rid = w.write(broken, w.good)
    r = w.run()
    check("a deploy that fails after moving the checkout goes back to the request's rollback; status 1, the last line says both; no last-good", r.returncode == 1 and w.head() == w.good and w.state("last-good") == ""
          and w.result(rid).stdout.rstrip().splitlines()[-1] == f"deploy failed: healthz did not answer; rolled back to {w.good[:12]}" and w.deploys()[-1] == f"to={w.good} rollback=1 down=", (r.stdout, w.deploys()))
    git(w.release, "rm", "--quiet", "broken")
    kills = w.commit("kills-board", "kills-board")
    w.write(kills, w.good)
    r = w.run()
    check("a board that answered before and does not after fails the deploy and rolls back", r.returncode == 1 and w.head() == w.good and "a board does not answer after the deploy: stackshot-board-x.service" in r.stdout and w.state("last-good") == "", (r.stdout, w.head()))
    (w.d / "board-down").touch()
    git(w.release, "rm", "--quiet", "kills-board")
    fine = w.commit("fine")
    w.write(fine, w.good)
    r = w.run()
    check("a board down before the deploy does not fail it; deploy.sh hears of it, the result says so and no last-good is written", r.returncode == 0 and w.head() == fine and "boards not vouched: not answering: stackshot-board-x.service" in r.stdout
          and w.deploys()[-1] == f"to={fine} rollback= down=stackshot-board-x.service" and w.state("last-good") == "", (r.stdout, w.deploys()))

    w = world("locked")
    (w.d / "state").mkdir()
    (w.d / "state/last-good").write_text("not a commit\n")
    new = w.commit("new")
    w.write(new)
    r = w.run()
    check("a last-good record that is not a commit is left alone, and said", r.returncode == 0 and w.state("last-good") == "not a commit\n" and "left alone" in r.stdout, r.stdout)


unit = (STACK / "units/stackshot-deploy.service.in").read_text()
exec_lines = [line for line in unit.splitlines() if line.startswith("ExecStart=")]
check("the unit runs the script once, with no arguments", exec_lines == ["ExecStart=/usr/bin/python3 -I @CHECKOUT@/tools/deploy_unit.py"] and "Type=oneshot" in unit, exec_lines)
check("install.sh does not install it", "stackshot-deploy" not in (STACK / "install.sh").read_text())
never = re.search(r'^NEVER_ROLLBACK="([0-9a-f]{40}) ', (STACK / "release.sh").read_text(), re.M)
check("the commits never rolled back to are release.sh's", never and never.group(1) in UNIT.read_text() and f'("{never.group(1)}",)' in UNIT.read_text(), never)

root = pathlib.Path(tempfile.mkdtemp(prefix="deploy-unit-"))
held = os.open(root, os.O_RDONLY)
try:
    fcntl.flock(held, fcntl.LOCK_SH)
    scenarios(root)
finally:
    os.close(held)
    shutil.rmtree(root, ignore_errors=True)

print(f"\n{len(FAILED)} failed")
sys.exit(1 if FAILED else 0)
