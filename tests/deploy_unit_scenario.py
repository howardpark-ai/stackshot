"""Scenario test for the deploy unit (tools/deploy_unit.py, units/stackshot-deploy.service.in, docs/deploy-unit.md): real git, a local bare repository standing for GitHub, a server checkout and a release checkout of it,
a loopback server standing for GitHub's REST API, and stand-ins for deploy.sh, tools/board_health.py, stackshot/core/config.py and stackshot/github/ghsync.py. No systemd, no network beyond loopback, no live server. The scratch folder is removed when the suite ends."""
import fcntl
import http.server
import json
import os
import pathlib
import re
import shutil
import subprocess
import sys
import threading
import time
import urllib.parse

import _scratch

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
[ ! -f ../refuse ] || { echo "deploy refused: the tree is dirty"; exit 1; }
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
"""# the server's token lookup: what ../token holds, "" with no such file
GHSYNC = """import pathlib
def token():
    p = pathlib.Path(__file__).resolve().parents[3] / "token"
    return p.read_text() if p.exists() else ""
"""

ENV = {"PATH": os.environ["PATH"], "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": "/dev/null", "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.invalid", "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.invalid"}


def sh(cwd, *args, **kw):
    return subprocess.run(args, cwd=cwd, env=ENV, capture_output=True, text=True, **kw)


def git(cwd, *args, **kw):
    r = sh(cwd, "git", *args, **kw)
    if r.returncode:
        raise AssertionError((args, r.stderr))
    return r.stdout.strip()


class Api(http.server.BaseHTTPRequestHandler):
    """main's push runs as GitHub lists them. Every commit's run passed unless `runs` says otherwise: sha -> None (no run), or (status, run conclusion, tests step's conclusion). `answer` = (code, headers, body) replaces every reply."""
    runs, ids, asked, answer, once = {}, {}, [], None, []
    signed, refuses = [], None   # each request's Authorization header; a code that answers every request that carries one

    def do_GET(self):
        url = urllib.parse.urlsplit(self.path)
        Api.asked.append(url.path + ("?" + url.query if url.query else ""))
        Api.signed.append(self.headers.get("Authorization"))
        if Api.refuses and self.headers.get("Authorization"):
            return self.reply(Api.refuses, {}, "{}")
        if Api.once:
            return self.reply(*Api.once.pop(0))
        if Api.answer:
            return self.reply(*Api.answer)
        if url.path.endswith("/actions/workflows/tests.yml/runs"):
            q = urllib.parse.parse_qs(url.query)
            sha = q["head_sha"][0]
            run = Api.runs.get(sha, ("completed", "success", "success"))
            found = [] if run is None or q["branch"] != ["main"] or q["event"] != ["push"] else [{"id": len(Api.ids) + 1, "head_sha": sha, "status": run[0], "conclusion": run[1]}]
            for r in found:
                Api.ids[r["id"]] = run
            return self.reply(200, {}, json.dumps({"workflow_runs": found}))
        run = Api.ids[int(url.path.split("/actions/runs/")[1].split("/")[0])]
        self.reply(200, {}, json.dumps({"jobs": [{"steps": [{"name": "run every suite, measured", "conclusion": run[2]}]}]}))

    def reply(self, code, headers, body):
        self.send_response(code)
        for k, v in headers.items():
            self.send_header(k, v)
        self.send_header("Content-Length", str(len(body.encode())))
        self.end_headers()
        self.wfile.write(body.encode())

    def log_message(self, *args):
        pass


class World:
    """origin (bare), release (where requests are written and commits made) and server (where the unit runs), with main at `good`."""

    def __init__(self, root):
        self.d = root
        self.origin, self.release, self.server = root / "origin.git", root / "release", root / "server"
        git(root, "init", "--quiet", "--bare", "-b", "main", str(self.origin))
        git(root, "clone", "--quiet", str(self.origin), str(self.release))
        for rel, text in (("deploy.sh", DEPLOY), ("tools/board_health.py", HEALTH), ("stackshot/core/config.py", CONFIG), ("stackshot/github/ghsync.py", GHSYNC), ("tools/deploy_unit.py", UNIT.read_text())):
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

    def write(self, target, rollback="-"):
        r = sh(self.release, sys.executable, "tools/deploy_unit.py", "write", target, rollback)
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


# a pre-push content check that reads the pushed commits from a `git bundle --all` copy, so it sees only what a ref holds; refuses in several lines while ../refuse-push exists
PRE_PUSH = """#!{python}
import pathlib, subprocess, sys, tempfile
if pathlib.Path("../refuse-push").exists():
    sys.exit("check: REFUSED this push\\ncheck: the reason\\ncheck: what to do")
for line in sys.stdin:
    sha = line.split()[1]
    with tempfile.TemporaryDirectory() as d:
        subprocess.run(["git", "bundle", "create", "--quiet", d + "/all.bundle", "--all"], check=True)
        subprocess.run(["git", "clone", "--quiet", "--mirror", d + "/all.bundle", d + "/copy"], check=True)
        if subprocess.run(["git", "-C", d + "/copy", "rev-list", "--objects", sha], capture_output=True).returncode:
            sys.exit("check: the pushed commit " + sha + " cannot be read")
"""


def checked_push(world):
    """A release checkout whose pushes pass a pre-push check."""
    w = world("checked-push")
    hook = w.release / ".git/hooks/pre-push"
    hook.parent.mkdir(exist_ok=True)
    hook.write_text(PRE_PUSH.format(python=sys.executable))
    hook.chmod(0o755)
    new = w.commit("new")
    refs = git(w.release, "for-each-ref")
    for name, args in (("a deploy request", (new, w.good)), ("a rollback request", (w.good, w.good))):
        r = sh(w.release, sys.executable, "tools/deploy_unit.py", "write", *args)
        check(f"{name} passes a pre-push check that reads only what refs hold", r.returncode == 0 and git(w.origin, "rev-parse", "refs/stackshot/deploy-request") == r.stdout.strip(), r.stderr)
    copy = w.d / "copy/tools/deploy_unit.py"   # release.sh runs this file from a private copy of the engine, which is no git repository
    copy.parent.mkdir(parents=True)
    copy.write_text(UNIT.read_text())
    r = sh(w.d, sys.executable, str(copy), "write", new, "-", str(w.release))
    check("a request is written from the checkout named, by a script outside any repository", r.returncode == 0 and git(w.origin, "rev-parse", "refs/stackshot/deploy-request") == r.stdout.strip(), r.stderr)
    (w.d / "refuse-push").touch()
    r = sh(w.release, sys.executable, "tools/deploy_unit.py", "write", new, "-")
    check("a refused push: status 1, and everything the check said is shown", r.returncode == 1 and all(x in r.stderr for x in ("check: REFUSED this push", "check: the reason", "check: what to do")), r.stderr)
    check("writing a request leaves no local ref behind, refused or not", git(w.release, "for-each-ref") == refs, git(w.release, "for-each-ref"))


def judged(world):
    """main's history and main's runs, as the unit judges them."""
    w = world("branch")
    base = w.head()
    git(w.release, "checkout", "--quiet", "-b", "feature")
    bad = w.commit("bad", push=False)
    git(w.release, "revert", "--no-edit", "HEAD")
    git(w.release, "checkout", "--quiet", "main")
    git(w.release, "merge", "--quiet", "--no-ff", "-m", "merge feature", "feature")
    git(w.release, "push", "--quiet", "origin", "HEAD:main")
    merged = git(w.release, "rev-parse", "HEAD")
    check("…(the reverted commit is an ancestor of main)", sh(w.release, "git", "merge-base", "--is-ancestor", bad, "origin/main").returncode == 0)
    for name, args in (("a target", (bad, base)), ("a rollback", (merged, bad)), ("going back at once", (bad, bad))):
        rid = w.write(*args)
        r = w.run()
        check(f"refused: {name} inside a merged branch, never tested by a run of main", r.returncode == 1 and "is not on origin/main's own line" in r.stdout and w.head() == base and w.deploys() == [] and w.records()[-1]["request"] == rid, (r.stdout, w.deploys()))
    w.write(merged, base)
    r = w.run()
    check("…the merge commit itself deploys", r.returncode == 0 and w.head() == merged, (r.stdout, r.stderr))

    w = world("runs")
    base = w.head()
    new = w.commit("new")
    ours = f"/actions/workflows/tests.yml/runs?branch=main&event=push&head_sha={new}&per_page=5"
    for name, run, words in (("its run failed", ("completed", "failure", "failure"), "has not passed"), ("its run is still going", ("in_progress", None, None), "has not passed"), ("it has no run", None, "has not passed"),
                             ("the run succeeded with the tests step skipped", ("completed", "success", "skipped"), "has not passed"), ("the run failed and shows no tests step", ("completed", "failure", None), "has not passed")):
        Api.runs[new] = run
        for how, args in (("", (new, base)), (", going to it at once", (new, new))):
            w.write(*args)
            r = w.run()
            check(f"refused: {name}{how}", r.returncode == 1 and words in r.stdout and w.head() == base and w.deploys() == [] and w.state("last-good") == "", (r.stdout, w.deploys()))
    spent = (403, {"x-ratelimit-remaining": "0", "x-ratelimit-reset": str(int(time.time()) + 3000)}, "{}")
    for name, answer, words in (("the hourly reads are used up", spent, "hourly reads without a token (resets in "), ("GitHub answers 500", (500, {}, "{}"), "GitHub answered 500"),
                                ("an answer that is not JSON", (200, {}, "<html>"), "cannot be read"), ("an answer with no run list", (200, {}, "{}"), "is not a list of runs and jobs")):
        Api.answer = answer
        w.write(new, base)
        r = w.run()
        check(f"refused: {name}", r.returncode == 1 and words in r.stdout and w.head() == base and w.deploys() == [], (r.stdout, r.stderr, w.deploys()))
    Api.answer = None
    Api.once, Api.asked[:] = [(403, {"x-ratelimit-remaining": "0", "x-ratelimit-reset": str(int(time.time()) + 1)}, "{}")], []
    Api.runs.pop(new)      # its run passed again
    w.write(new, base)
    began = time.monotonic()
    r = w.run()
    check("the hourly reads come back soon: the unit waits for the reset, reads again and deploys", r.returncode == 0 and w.head() == new and len(Api.asked) == 3 and Api.asked[0] == Api.asked[1] and time.monotonic() - began >= 5 and "reading again in" in r.stdout, (r.stdout, Api.asked))
    git(w.server, "reset", "--quiet", "--hard", base)
    (w.d / "state/last-good").unlink(missing_ok=True)
    for name, run in (("a later step failed, the tests step passed", ("completed", "failure", "success")), ("a green run with its step results not filled in", ("completed", "success", None))):
        git(w.server, "reset", "--quiet", "--hard", base)
        (w.d / "state/last-good").unlink(missing_ok=True)      # or `new` is known and not asked about
        Api.runs[new], Api.asked[:] = run, []
        w.write(new, base)
        r = w.run()
        check(f"deployed: {name}; two reads, of this commit's run", r.returncode == 0 and w.head() == new and len(Api.asked) == 2 and Api.asked[0].endswith(ours) and Api.asked[1].split("?")[0].endswith("/jobs"), (r.stdout, Api.asked))

    w = world("rollback")
    base = w.head()                       # the server's HEAD
    failed, unrun = w.commit("failed"), w.commit("unrun")
    new = w.commit("broken")
    Api.runs[failed], Api.runs[unrun] = ("completed", "failure", "failure"), None
    for name, back in (("its run failed", failed), ("it has no run", unrun)):
        w.write(new, back)
        r = w.run()
        check(f"refused: a rollback {name}, though the target passed; nothing moves", r.returncode == 1 and f"deploy unit refused: main's run has not passed on {back[:12]}" in r.stdout and w.head() == base and w.deploys() == [], (r.stdout, w.deploys()))

    w = world("known")
    old = w.head()
    new = w.commit("new")
    w.write(new, old)
    w.run()
    newest = w.commit("broken")
    git(w.server, "pull", "--quiet", "--ff-only")      # a broken commit is live; last-good is `new`
    spent = (403, {"x-ratelimit-remaining": "0", "x-ratelimit-reset": str(int(time.time()) + 3000)}, "{}")
    Api.answer, Api.asked[:] = spent, []
    w.write(new, new)
    r = w.run()
    check("GitHub rate limited: going back to the last-good commit needs no read", r.returncode == 0 and w.head() == new and Api.asked == [] and w.deploys()[-1] == f"to={new} rollback=1 down=", (r.stdout, Api.asked))
    w.write(old, old)
    r = w.run()
    check("…a commit that is neither the server's HEAD nor last-good is still asked about, and refused", r.returncode == 1 and w.head() == new and "hourly reads" in r.stdout, r.stdout)
    Api.answer = None
    git(w.server, "reset", "--quiet", "--hard", old)
    Api.asked[:] = []
    w.write(newest, old)
    r = w.run()
    check("…a rollback to the server's HEAD is not asked about: two reads, the target's", r.returncode == 1 and w.head() == old and len(Api.asked) == 2 and all(old not in a for a in Api.asked), (r.stdout, Api.asked))

    (w.d / "refuse").touch()
    w.write(newest, old)
    r = w.run()
    check("deploy.sh refuses before it moves: the last line says the checkout did not move", r.returncode == 1 and w.head() == old and r.stdout.rstrip().splitlines()[-1] == f"deploy failed: deploy refused: the tree is dirty; the checkout did not move (still {old[:12]})", r.stdout)

    w = world("checker")
    old = w.commit("old")
    (w.release / "tools/board_health.py").write_text("open('../old-checker-ran', 'w')\n" + HEALTH)
    older_checker = w.commit("older-checker")
    (w.release / "tools/board_health.py").write_text(HEALTH)
    new = w.commit("new")
    git(w.server, "pull", "--quiet", "--ff-only")
    w.write(older_checker, older_checker)
    r = w.run()
    check("going back to an older commit: the boards are asked with the check read before the move, not the older commit's", r.returncode == 0 and w.head() == older_checker and not (w.d / "old-checker-ran").exists(), (r.stdout, r.stderr, old != new))


def signed_reads(world):
    """main's run is read with the server's token where it has one."""
    w = world("signed")
    base = w.head()
    value = "stand-in-token-value"

    def asked(token, refuses=None):
        git(w.server, "reset", "--quiet", "--hard", base)
        (w.d / "state/last-good").unlink(missing_ok=True)
        if token is None:
            (w.d / "token").unlink(missing_ok=True)
        else:
            (w.d / "token").write_text(token)
        new = w.commit(f"new{len(w.records())}")
        rid = w.write(new, base)
        Api.signed[:], Api.refuses = [], refuses
        r = w.run()
        Api.refuses = None
        said = r.stdout + r.stderr + w.result(rid).stdout + w.state("deploy-record.jsonl")
        return r.returncode == 0 and w.head() == new, said

    ok, said = asked(value + "\n")
    check("the server has a token: both reads of main's run carry it, and it is nowhere in what the unit says or records", ok and Api.signed == [f"Bearer {value}"] * 2 and value not in said, (Api.signed, said))
    ok, said = asked(None)
    check("the server has none: main's run is read without one", ok and Api.signed == [None, None], (Api.signed, said))
    for code in (401, 403):
        ok, said = asked(value, code)
        check(f"GitHub answers {code} to the token: each read is made again without it", ok and Api.signed == [f"Bearer {value}", None] * 2 and value not in said, (Api.signed, said))
    ok, said = asked("two words " + value)
    check("a token that cannot go in a header is not sent, and not quoted", ok and Api.signed == [None, None] and value not in said, (Api.signed, said))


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
    check("…the record names the request, the move and the status", len(rec) == 1 and (rec[0]["request"], rec[0]["from"], rec[0]["to"], rec[0]["status"]) == (rid, w.good, new, 0), rec)
    got = w.result(rid)
    check("…`result <id>` prints deploy.sh's output and ends with its status", got.returncode == 0 and "  restarted stackshot.service" in got.stdout, (got.returncode, got.stdout))
    r = w.run()
    check("the same request again is not run", r.returncode == 0 and "was run already" in r.stdout and len(w.deploys()) == 1 and len(w.records()) == 1, (r.stdout, w.deploys()))
    check("`result` of a request never run, and of a path: refused", w.result("0" * 40).returncode == 1 and w.result("../last-good").returncode == 2)
    newer = w.commit("newer")
    w.write(newer, new)
    r = w.run()
    check("the next deploy moves last-good on", r.returncode == 0 and w.head() == newer and w.state("last-good").strip() == newer, (r.stdout, w.state("last-good")))
    (w.d / "state/last-good").write_text(new + "\n")
    rid = w.write(new, new)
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
    refused("the same when the server already holds that commit", w.write(side), "is not on origin/main's own line")
    refused("a rollback that is not on origin/main", w.write(new, side), "rollback " + side[:12] + " is not on origin/main's own line")
    refused("a target origin does not have at all", w.write("1" * 40), "is not a commit on origin/main")
    refused("a rollback newer than the target", w.write(new, newer), "is not an older commit than the target")
    ok = f"stackshot deploy request 1\n\ntarget {new}\nrollback -\nnonce {'0' * 32}\n"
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

    judged(world)
    checked_push(world)
    signed_reads(world)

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
never = re.search(r'^NEVER_ROLLBACK="([0-9a-f]{40}) ', (STACK / "release.sh").read_text(), re.M)
check("the commits never rolled back to are release.sh's", never and never.group(1) in UNIT.read_text() and f'("{never.group(1)}",)' in UNIT.read_text(), never)

flat = (STACK / "tools/deploy_unit.py").read_text()
step = re.search(r'^MAIN_STEP = "([^"]+)"', flat, re.M).group(1)
check("the run and the step read are the ones main has and release.sh reads", f"- name: {step}\n" in (STACK / ".github/workflows/tests.yml").read_text() and f'MAIN_STEP="{step}"' in (STACK / "release.sh").read_text(), step)

api = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Api)
threading.Thread(target=api.serve_forever, daemon=True).start()
ENV["STACKSHOT_DEPLOY_API"] = f"http://127.0.0.1:{api.server_address[1]}"
try:
    scenarios(pathlib.Path(_scratch.mkdtemp(prefix="deploy-unit-")))
finally:
    api.shutdown()
    api.server_close()

print(f"\n{len(FAILED)} failed")
sys.exit(1 if FAILED else 0)
