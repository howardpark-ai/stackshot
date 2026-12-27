#!/usr/bin/env python3
"""tools/deploy_unit.py: the fixed deploy step, run by units/stackshot-deploy.service from the server's own checkout (docs/deploy-unit.md).

    python3 tools/deploy_unit.py                                  the unit: no arguments. Reads the deploy request from GitHub, deploys it, writes the records.
    python3 tools/deploy_unit.py write <target> <rollback|-> [<checkout>]  release.sh: write the request ref from <checkout> (default: the one this file is in). Prints the request id.
    python3 tools/deploy_unit.py result <id>                      release.sh: what the unit did with that request. Prints its output, exits with its status.

The request is a commit (empty tree, no parent) at the ref REF on origin. Its message is exactly

    stackshot deploy request 1

    target <full commit id>        the commit to deploy
    rollback <full commit id | ->  where to go back to when that deploy fails; equal to target, the checkout elsewhere: go back to it now
    nonce <32 hex>

Whoever can push the ref can write a request, so the unit trusts it for nothing but a choice: the target and the rollback must be on origin/main's own line (its first parents, not a commit inside a merged branch), and before anything
moves each of them is either a commit this server knows as good (its HEAD, or its last-good record) or one on which the unit asks GitHub itself whether main's run passed. Anything else, an answer it cannot get included, is refused
and recorded. Standard library only."""
from __future__ import annotations

import fcntl
import http.client
import json
import os
import re
import secrets
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
ME = "tools/deploy_unit.py"      # a commit without it would leave the unit nothing to run, so it is never deployed or rolled back to
REF = "refs/stackshot/deploy-request"
NEVER_ROLLBACK = ("648e390298321c8edc2b5a1bf762be32ed80288c",)   # release.sh's NEVER_ROLLBACK: commits known to hang a board
API = "https://api.github.com"   # read with no token: the repository is public
API_STANDIN = "STACKSHOT_DEPLOY_API"   # the suite's stand-in; only a loopback address is taken
WORKFLOW = "tests.yml"
MAIN_STEP = "run every suite, measured"   # the step of main's run that holds the tests (release.sh reads the same one)
CHECKER = "tools/board_health.py"
LOCK_WAIT = 900
MESSAGE_MAX = 400
KEEP_RESULTS = 20
ID = r"(?:[0-9a-f]{40}|[0-9a-f]{64})"
MESSAGE = re.compile(rf"stackshot deploy request 1\n\ntarget ({ID})\nrollback ({ID}|-)\nnonce [0-9a-f]{{32}}\n")
BOARD = re.compile(r"^(ok|FAIL) (stackshot-board-[A-Za-z0-9_.@-]+\.service)(?::.*)?$", re.M)


class Refused(Exception):
    pass


def git(*args: str, check: bool = True, stdin: str | None = None, cwd: str | Path | None = None) -> subprocess.CompletedProcess[str]:
    r = subprocess.run(["git", *args], cwd=cwd or HERE, input=stdin, capture_output=True, text=True, errors="replace")
    if check and r.returncode:
        raise OSError(f"git {args[0]} failed: {r.stderr.strip() or r.returncode}")
    return r


def is_ancestor(a: str, b: str) -> bool:
    return git("merge-base", "--is-ancestor", a, b, check=False).returncode == 0


def head() -> str:
    return git("rev-parse", "HEAD").stdout.strip()


# ---------------------------------------------------------------- the release's side

def write(target: str, rollback: str, checkout: str | None = None) -> str:   # checkout: release.sh runs this file from a private copy, which is no git repository
    message = f"stackshot deploy request 1\n\ntarget {target}\nrollback {rollback}\nnonce {secrets.token_hex(16)}\n"
    if not MESSAGE.fullmatch(message):
        raise OSError("not a full commit id or rollback")
    tree = git("mktree", stdin="", cwd=checkout).stdout.strip()
    commit = git("commit-tree", tree, "-F", "-", stdin=message, cwd=checkout).stdout.strip()
    held = f"refs/stackshot/request-push/{commit}"
    git("update-ref", held, commit, cwd=checkout)      # a pre-push check may read a `git bundle --all` copy, which holds only what a ref reaches
    try:
        git("push", "--quiet", "origin", f"+{commit}:{REF}", cwd=checkout)
    finally:
        git("update-ref", "-d", held, check=False, cwd=checkout)
    return commit


# ---------------------------------------------------------------- the unit

def state_dir() -> Path:
    r = subprocess.run([sys.executable, "stackshot/core/config.py", "state", "releases"], cwd=HERE, capture_output=True, text=True, check=True)
    d = Path(r.stdout.strip())
    d.mkdir(parents=True, exist_ok=True)
    return d


def lock(path: Path, wait: float):
    f = open(path, "a")
    end = time.monotonic() + wait
    while True:
        try:
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
            return f
        except BlockingIOError:
            if time.monotonic() >= end:
                raise OSError(f"{path} stayed locked for {wait:g} s")
            time.sleep(1)


def fetch_request() -> str:
    """The request's id, with it and main fetched from origin; "" when there is none."""
    git("fetch", "--quiet", "--no-tags", "origin", "+refs/heads/main:refs/remotes/origin/main")
    listed = git("ls-remote", "origin", REF).stdout.split()
    if not listed:
        return ""
    git("fetch", "--quiet", "--no-tags", "origin", REF)
    return listed[0]


def on_main(sha: str, name: str, line: set[str]) -> None:
    """`line` is origin/main's first parents: a commit inside a merged branch is an ancestor of main that no run of main ever tested."""
    if git("cat-file", "-t", sha, check=False).stdout.strip() != "commit":
        raise Refused(f"the {name} {sha[:12]} is not a commit on origin/main")
    if sha not in line:
        raise Refused(f"the {name} {sha[:12]} is not on origin/main's own line")
    if git("cat-file", "-e", f"{sha}:{ME}", check=False).returncode:
        raise Refused(f"the {name} {sha[:12]} has no {ME}: the unit would have nothing to run after it")


def read_request(rid: str) -> tuple[str, str]:
    """(target, rollback or "-") of the request at `rid`, checked; Refused otherwise."""
    if git("cat-file", "-t", rid, check=False).stdout.strip() != "commit":
        raise Refused("the request is not a commit")
    raw = git("cat-file", "commit", rid).stdout
    fields, _, message = raw.partition("\n\n")
    found = MESSAGE.fullmatch(message) if len(message) <= MESSAGE_MAX else None
    if not found or any(line.startswith("parent ") for line in fields.splitlines()):
        raise Refused("the request is malformed")
    target, rollback = found.groups()
    line = set(git("rev-list", "--first-parent", "refs/remotes/origin/main").stdout.split())
    on_main(target, "target", line)
    if rollback != "-":
        on_main(rollback, "rollback", line)
        if not is_ancestor(rollback, target):
            raise Refused(f"the rollback {rollback[:12]} is not an older commit than the target")
    return target, rollback


def github(path: str) -> dict:
    base = os.environ.get(API_STANDIN, "")
    base = base if base.startswith("http://127.0.0.1:") else API
    request = urllib.request.Request(base + path, headers={"Accept": "application/vnd.github+json", "User-Agent": "stackshot-deploy-unit"})
    try:
        with urllib.request.urlopen(request, timeout=30) as answer:
            return json.load(answer)
    except urllib.error.HTTPError as e:
        if e.code in (403, 429) and e.headers.get("x-ratelimit-remaining") == "0":
            left = max(0, int(e.headers.get("x-ratelimit-reset") or 0) - int(time.time()))
            raise Refused(f"main's run cannot be read: this address has used up GitHub's hourly reads without a token (resets in {left // 60 + 1} min)")
        raise Refused(f"main's run cannot be read: GitHub answered {e.code}")
    except (OSError, ValueError, http.client.HTTPException) as e:
        raise Refused(f"main's run cannot be read: {type(e).__name__}: {e}")


def main_passed(sha: str) -> None:
    """Refused unless GitHub shows a push run of main on `sha` itself whose tests step passed. Two reads for each run looked at."""
    url = git("remote", "get-url", "origin").stdout.strip()
    repo = re.search(r"([^/:]+)/([^/]+?)(?:\.git)?/?$", url)
    if not repo:
        raise Refused("main's run cannot be read: the origin URL names no repository")
    repo = "/".join(repo.groups())
    try:
        for run in github(f"/repos/{repo}/actions/workflows/{WORKFLOW}/runs?branch=main&event=push&head_sha={sha}&per_page=5")["workflow_runs"]:
            if run["head_sha"] != sha or run["status"] != "completed":
                continue
            jobs = github(f"/repos/{repo}/actions/runs/{int(run['id'])}/jobs?per_page=100")["jobs"]
            found = {step.get("conclusion") for job in jobs for step in job.get("steps") or [] if step.get("name") == MAIN_STEP}
            # GitHub fills in step results some time after a run reports success (release.sh's "steps" gap): the run's own success then stands
            if found == {"success"} or (run["conclusion"] == "success" and found <= {None, ""}):
                return
    except (KeyError, TypeError, AttributeError):
        raise Refused("main's run cannot be read: GitHub's answer is not a list of runs and jobs")
    raise Refused(f"main's run has not passed on {sha[:12]}")


def known_good(state: Path) -> set[str]:
    """What needs no answer from GitHub: the commit the server is at and its last-good record. Whoever writes a request writes neither."""
    good = {head()}
    try:
        current = (state / "last-good").read_text().strip()
    except FileNotFoundError:
        current = ""
    if re.fullmatch(r"[0-9a-f]{7,64}", current):
        good.add(git("rev-parse", "--verify", "--quiet", f"{current}^{{commit}}", check=False).stdout.strip())
    return good


def reflog() -> bytes:
    """HEAD's reflog: every move of HEAD adds a line, a move and the way back included. Empty when it cannot be read."""
    p = HERE / git("rev-parse", "--git-path", "logs/HEAD").stdout.strip()
    return p.read_bytes() if p.is_file() else b""


def checker() -> str:
    """the board check's source as the checkout holds it now, "" when it has none."""
    p = HERE / CHECKER
    return p.read_text() if p.is_file() else ""


def boards(source: str, wait: int, *units: str) -> tuple[str, set[str], set[str]]:
    """(why the check could not run or "", the boards listed, the boards that do not answer)."""
    if not source:
        return "", set(), set()
    try:
        r = subprocess.run([sys.executable, "-I", "-", "--retry-seconds", str(wait), *units], cwd=HERE, input=source, capture_output=True, text=True, timeout=wait + 60)
    except subprocess.TimeoutExpired:
        return "the board check did not end", set(), set()
    seen = {u for _, u in BOARD.findall(r.stdout)}
    bad = {u for word, u in BOARD.findall(r.stdout) if word == "FAIL"}
    if r.returncode not in (0, 1) or (r.returncode == 1 and not bad):
        return f"the board check ended with status {r.returncode}", seen, bad
    return "", seen, bad


def deploy_sh(to: str, state: Path, *, rollback: bool, down: str) -> tuple[int, str]:
    env = {k: v for k, v in os.environ.items() if not k.startswith("DEPLOY_")}
    env.update(DEPLOY_TO=to, DEPLOY_LOCK_FILE=str(state / "deploy.lock"))
    if rollback:
        env["DEPLOY_ROLLBACK"] = "1"
    if down:
        env["DEPLOY_BOARDS_DOWN_BEFORE"] = down
    with tempfile.TemporaryFile() as out:      # a file, not a pipe: a process a restart leaves behind never holds the unit
        rc = subprocess.run(["./deploy.sh"], cwd=HERE, env=env, stdin=subprocess.DEVNULL, stdout=out, stderr=subprocess.STDOUT).returncode
        out.seek(0)
        said = out.read().decode("utf-8", "replace")
    return rc, said.rstrip("\n")


def record_good(state: Path, sha: str) -> str:
    """release.sh's record_good: <state>/last-good only moves forward, and a record that cannot be read is left alone. "" or why it was not written."""
    record = state / "last-good"
    with lock(state / "last-good.lock", 30):
        try:
            current = record.read_text().strip()
        except FileNotFoundError:
            current = ""
        if current:
            if not re.fullmatch(r"[0-9a-f]{7,64}", current) or git("cat-file", "-e", f"{current}^{{commit}}", check=False).returncode:
                return f"{record} holds something that is not a commit here; left alone"
            if is_ancestor(sha, current):
                return ""
        tmp = state / f"last-good.{os.getpid()}"
        tmp.write_text(sha + "\n")
        os.replace(tmp, record)
    return ""


def deploy(target: str, rollback: str, state: Path) -> tuple[int, str]:
    before = head()
    back_now = rollback == target and before != target      # deploy.sh refuses one that is not older than the checkout: never a forward deploy
    if back_now and target in NEVER_ROLLBACK:
        raise Refused(f"{target[:12]} is known to hang a board, never a rollback target")
    good = known_good(state)
    for sha in dict.fromkeys((target, rollback)):      # both, before anything moves: the rollback goes live too
        if sha != "-" and sha not in good:
            main_passed(sha)
    asks, moves = checker(), reflog()      # read before anything moves
    unknown, seen, down = boards(asks, 15)
    rc, said = deploy_sh(target, state, rollback=back_now, down="unknown" if unknown else " ".join(sorted(down)))
    unvouched = unknown
    if rc == 0:
        restarted = re.findall(r"^  restarted (stackshot-board-\S+\.service)$", said, re.M)
        # after a forward deploy, the new commit's check; after going back, still the one read above, never the older commit's
        why, _, bad = boards(asks if back_now else checker(), 90, *sorted(seen | set(restarted)))
        fresh = set() if unknown else bad - down
        unvouched = unknown or why or (f"not answering: {' '.join(sorted(bad))}" if bad else "")
        if fresh:
            rc, said = 1, f"{said}\na board does not answer after the deploy: {' '.join(sorted(fresh))}"
    if rc:
        why = (said.splitlines() or [f"deploy.sh ended with status {rc}"])[-1].strip()
        if not back_now and head() != before and rollback not in ("-", target, *NEVER_ROLLBACK):
            back_rc, back_said = deploy_sh(rollback, state, rollback=True, down="unknown" if unknown else " ".join(sorted(down)))
            ok = back_rc == 0 and head() == rollback
            said = f"{said}\n{back_said}\ndeploy failed: {why}; " + (f"rolled back to {rollback[:12]}" if ok else f"the rollback to {rollback[:12]} FAILED too")
        elif target != before and head() == before and moves and reflog() == moves:      # release.sh reads this line: it asks for no rollback
            said = f"{said}\ndeploy failed: {why}; the checkout did not move (still {before[:12]})"
        return rc, said
    if unvouched:
        return 0, f"{said}\nboards not vouched: {unvouched}"      # release.sh reads this line: no last-good record, no green report
    if not back_now:
        not_written = record_good(state, target)
        if not_written:
            said = f"{said}\nWARNING: {not_written}"
    return 0, said


def handled(state: Path, rid: str) -> bool:
    try:
        lines = (state / "deploy-record.jsonl").read_text().splitlines()
    except FileNotFoundError:
        return False
    return any(f'"request": "{rid}"' in line for line in lines)


def record(state: Path, rid: str, rc: int, said: str, entry: dict) -> None:
    results = state / "deploy-result"
    results.mkdir(exist_ok=True)
    tmp = results / f".{rid}"
    tmp.write_text(json.dumps({"rc": rc, "output": said}))
    os.replace(tmp, results / rid)
    for old in sorted(results.iterdir(), key=lambda p: p.stat().st_mtime, reverse=True)[KEEP_RESULTS:]:
        old.unlink()
    with open(state / "deploy-record.jsonl", "a") as f:
        f.write(json.dumps({"time": int(time.time()), "request": rid, "status": rc, **entry}) + "\n")


def run() -> int:
    state = state_dir()
    with lock(state / "deploy.lock", LOCK_WAIT):
        rid = fetch_request()
        if not rid:
            print("no deploy request")
            return 0
        if handled(state, rid):
            print(f"deploy request {rid[:12]} was run already")
            return 0
        entry = {"from": head()}
        try:
            target, rollback = read_request(rid)
            entry.update(target=target, rollback=rollback)
            rc, said = deploy(target, rollback, state)
        except Refused as e:
            rc, said = 1, f"deploy unit refused: {e}"      # release.sh reads this line: nothing moved
        print(said, flush=True)     # the unit's journal holds what the result file does
        entry["to"] = head()
        entry["last_line"] = (said.splitlines() or [""])[-1][:300]
        record(state, rid, rc, said, entry)
    return 1 if rc else 0


def result(rid: str) -> int:
    if not re.fullmatch(ID, rid):
        print("not a request id")
        return 2
    try:
        found = json.loads((state_dir() / "deploy-result" / rid).read_text())
    except FileNotFoundError:
        print(f"no result for deploy request {rid[:12]}: the deploy unit did not run it to its end")
        return 1
    print(found["output"])
    return found["rc"]


def main(argv: list[str]) -> int:
    try:
        if not argv:
            return run()
        if argv[0] == "write" and len(argv) in (3, 4):
            print(write(*argv[1:]))
            return 0
        if argv[0] == "result" and len(argv) == 2:
            return result(argv[1])
    except (OSError, subprocess.CalledProcessError) as e:
        print(f"deploy unit: {e}", file=sys.stderr)
        return 1
    print("usage: deploy_unit.py [write <target> <rollback|-> [<checkout>] | result <id>]", file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
