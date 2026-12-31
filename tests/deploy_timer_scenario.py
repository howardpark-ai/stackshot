"""Scenario test for the deploy timer (tools/deploy_timer.py, tools/deploy_timer_install.sh, units/stackshot-deploy-timer*, docs/deploy-timer.md): real git, a local bare repository standing for GitHub, a server
checkout with stand-ins for deploy.sh, the board check, the live check, the config, the token lookup, the board client and uv, the timer installed beside it, a loopback server standing for GitHub's REST API. No root, no second account (the suite's STACKSHOT_DEPLOY_STANDIN), no systemd, no network beyond loopback, no live server. The scratch folder is removed when the suite ends."""
import contextlib
import fcntl
import hashlib
import http.server
import importlib.util
import io
import json
import os
import pathlib
import pwd
import re
import shutil
import subprocess
import sys
import threading
import time
import types
import urllib.parse

import _scratch

STACK = pathlib.Path(__file__).resolve().parent.parent
FAILED = []


def check(name, ok, got=""):
    print(("ok   " if ok else "FAIL ") + name + ("" if ok else f"  -> {got!r}"))
    if not ok:
        FAILED.append(name)


# deploy.sh's stand-in: logs its settings and moves HEAD; a commit holding a file `broken` moves and then fails
DEPLOY = """#!/bin/sh
echo "to=$DEPLOY_TO rollback=${DEPLOY_ROLLBACK:-}${DEPLOY_ROLLED_BACK_FROM:+ from=$DEPLOY_ROLLED_BACK_FROM}" >> ../deploys.log
[ ! -f ../no-way-back ] || [ -z "${DEPLOY_ROLLBACK:-}" ] || exit 1
[ ! -f ../refuse ] || { echo "deploy refused: not now"; exit 1; }
git reset --quiet --hard "$DEPLOY_TO" || exit 1
[ ! -f slow ] || [ -n "${DEPLOY_ROLLBACK:-}" ] || { echo $$ > ../slow.pid; sleep 60; }
[ ! -f broken ] || { echo "healthz did not answer"; exit 1; }
echo "  restarted stackshot.service"
"""
HEALTH = """import os, sys
bad = os.path.exists("../board-down")
print(("FAIL stackshot-board-x.service: no answer" if bad else "ok stackshot-board-x.service"))
if os.path.exists("../stop-late"):
    open("../gate/stop", "w").write("late")
sys.exit(1 if bad else 0)
"""
# the live check's stand-in: a commit holding `unhealthy` fails HARD
LIVE = """import os, sys
open("../live.log", "a").write(" ".join(sys.argv[1:]) + "\\n")
if os.path.exists("../break-record") and not os.path.isdir("../state/last-good.lock"):
    os.remove("../state/last-good.lock")
    os.mkdir("../state/last-good.lock")
if os.path.exists("hang"):
    import time
    time.sleep(60)
if os.path.exists("unhealthy") or os.path.exists("../site-down"):
    print("FAIL health: 502")
    sys.exit(1)
print("PASS")
"""
CONFIG = """import json, os, pathlib, sys
TOP = pathlib.Path(__file__).resolve().parents[3]
if __name__ == "__main__" and (TOP / "forge").exists():      # deployed code writing into the output of the step that ran it, past its result
    os.pwrite(os.open(f"/proc/{os.getppid()}/fd/1", os.O_WRONLY), bytes([10, 27]) + b"[2Jdatabase change: forged" + bytes([10]), 4096)
def get(*keys, default=None):
    return json.loads((TOP / "cfg.json").read_text()).get(".".join(keys), default)
def release_deploy_ssh():
    return ""
def notice_cmd():
    return get("fleet", "notice_cmd") or []
if __name__ == "__main__":
    print(TOP / "state")
"""
GHSYNC = "def token():\n    return ''\n"
# the verdict record's stand-in, answering as core/review_verdicts.lookup does; a file that does not read raises
RECORD = """import json, pathlib
from stackshot.core import config
TOP = pathlib.Path(__file__).resolve().parents[3]

def lookup(repo, *, pr=None, head="", patch_id="", required=False):
    path = TOP / "verdicts.json"
    rows = [r for r in (json.loads(path.read_text()) if path.exists() else []) if r["repo"] == repo.lower()]
    ids = {patch_id} if patch_id else {r["patch_id"] for r in rows if r["head"] == head and r["pr"] == pr}
    found = [r for r in rows if r["patch_id"] in ids]
    per = [{r["result"] for r in found if r["patch_id"] == i} for i in ids]
    word = next((w for w in ("FAIL", "UNCLEAR") if any(w in p for p in per)), "PASS" if per and all(p == {"PASS"} for p in per) else "")
    return {"on": True, "verdict": word, "verdicts": [{k: r[k] for k in ("pr", "head", "base", "result", "run", "at")} for r in found]}
"""
CLIENT = """import json, pathlib, sys
TOP = pathlib.Path(__file__).resolve().parents[3]
if sys.argv[1] == "message" and (TOP / "send-fails").exists():
    sys.exit(1)
if sys.argv[1] == "released" and (TOP / "released-hangs").exists():
    import time
    time.sleep(60)
with open(TOP / "client.log", "a") as f:
    f.write(json.dumps(sys.argv[1:]) + "\\n")
"""
UV = """#!/bin/sh
while [ $# -gt 0 ] && [ "$1" != python ]; do shift; done
[ $# -gt 0 ] || exit 0
shift
exec python3 "$@"
"""
CFG = {"enabled": True, "alarm_to": ["projects/example-ops", "example-back"]}      # board_url is the loopback server, which also takes the release state
RECORD_KEY = "k" * 40
PROGRAM = ("deploy_timer.py", "deploy_unit.py", "review_gate.py")
ENV = {"PATH": os.environ["PATH"], "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": "/dev/null", "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.invalid", "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.invalid"}


def sh(cwd, *args, env=None):
    return subprocess.run(args, cwd=cwd, env={**ENV, **(env or {})}, capture_output=True, text=True)


def git(cwd, *args):
    r = sh(cwd, "git", *args)
    if r.returncode:
        raise AssertionError((args, r.stderr))
    return r.stdout.strip()


class Api(http.server.BaseHTTPRequestHandler):
    """Every commit came through the queue and passed on main, unless `queue[sha]` / `main[sha]` says otherwise: None (no run), "going" or "failed"."""
    queue, main, ids = {}, {}, {}
    comments, seen, limited = {}, [], []      # number -> the comments of that pull request; the paths asked; non-empty: every read is out of GitHub's hourly reads
    states, down = [], set()      # the release states taken; the states the server refuses

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        if self.path != "/client/release-state" or self.headers["Authorization"] != f"Bearer {RECORD_KEY}" or set(body) != {"state", "pr"} or body["state"] in Api.down:
            self.send_response(503)
            self.send_header("Content-Length", "0")
            return self.end_headers()
        Api.states.append((body["state"], body["pr"]))
        self.reply({"ok": True})

    def do_GET(self):
        url = urllib.parse.urlsplit(self.path)
        q = dict(urllib.parse.parse_qsl(url.query))
        Api.seen.append(url.path)
        if Api.limited:
            self.send_response(403)
            self.send_header("x-ratelimit-remaining", "0")
            self.send_header("x-ratelimit-reset", str(int(time.time()) + 3000))
            self.send_header("Content-Length", "0")
            return self.end_headers()
        if "/pulls/" in url.path:
            return self.reply({"user": user("User", 1, "the-builder")})
        if "/issues/" in url.path:
            number, page = url.path.split("/")[-2], int(q["page"])
            return self.reply(Api.comments.get(number, [])[(page - 1) * 100:page * 100])
        if url.path.endswith("/runs"):
            sha, event = q["head_sha"], q["event"]
            state = (Api.queue if event == "merge_group" else Api.main).get(sha, "passed")
            key = (sha, event)
            rid = Api.ids.setdefault(key, len(Api.ids) + 1)
            run = {"id": rid, "head_sha": sha, "event": event, "head_branch": "gh-readonly-queue/main/pr-7" if event == "merge_group" else "main",
                   "status": "in_progress" if state == "going" else "completed", "conclusion": None if state == "going" else "failure" if state == "failed" else "success"}
            return self.reply({"workflow_runs": [] if state is None else [run]})
        rid = int(url.path.split("/")[-2])
        sha, event = next(k for k, v in Api.ids.items() if v == rid)
        ok = "failure" if (Api.queue if event == "merge_group" else Api.main).get(sha) == "failed" else "success"
        self.reply({"jobs": [{"name": "suites", "conclusion": ok, "steps": [{"name": "run every suite, measured", "conclusion": ok}]}]})

    def reply(self, body):
        data = json.dumps(body).encode()
        self.send_response(200)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *a):
        pass


def user(kind, number, login):
    return {"type": kind, "id": number, "login": login}


def comment(number, body, by=("Bot", 352082364, "the-bot[bot]")):
    return {"id": number, "created_at": f"2030-01-01T00:{number // 60:02}:{number % 60:02}Z", "body": body, "user": user(*by)}


class World:
    def __init__(self, top, api):
        self.top, self.api = top, api
        top.mkdir()
        top.chmod(0o755)
        git(top, "init", "-q", "--bare", "-b", "main", "origin.git")
        git(top, "clone", "-q", "origin.git", "author")
        self.author = top / "author"
        self.lib = top / "lib"      # the installed copy the timer runs from
        self.lib.mkdir()
        self.lib.chmod(0o755)
        for name in PROGRAM:
            text = (STACK / "tools" / name).read_text()
            (self.lib / name).write_text(text.replace("LIVE_TIMEOUT = 240", "LIVE_TIMEOUT = 5").replace("RETRY = 600 ", "RETRY = 0 ").replace("PER_READ = 90 ", "PER_READ = 0 "))
            (self.lib / name).chmod(0o644)
        for folder in (top, top / "etc", top / "gate", top / "gate/allow"):
            folder.mkdir(exist_ok=True)
            folder.chmod(0o755)
        files = {"deploy.sh": DEPLOY, "tools/board_health.py": HEALTH, "tools/live_check.py": LIVE, "stackshot/core/config.py": CONFIG,
                 "stackshot/github/ghsync.py": GHSYNC, ".github/second-review-paths": "guarded/\n", "stackshot/fleet/client.py": CLIENT, "stackshot/core/review_verdicts.py": RECORD}
        files.update({f"tools/{name}": (STACK / "tools" / name).read_text() for name in PROGRAM})
        for name, text in files.items():
            (self.author / name).parent.mkdir(parents=True, exist_ok=True)
            (self.author / name).write_text(text)
        (self.author / "deploy.sh").chmod(0o755)
        (self.author / ".gitignore").write_text("__pycache__/\n")
        self.prs = 100
        git(self.author, "add", "-A")
        git(self.author, "commit", "-q", "-m", "first")
        git(self.author, "push", "-q", "origin", "main")
        self.first = git(self.author, "rev-parse", "HEAD")
        git(top, "clone", "-q", "origin.git", "server")
        self.server = top / "server"
        (top / "bin").mkdir()
        (top / "bin/uv").write_text(UV)
        (top / "bin/uv").chmod(0o755)
        Api.comments.clear()      # one world at a time: PR numbers start over in each
        Api.states.clear()
        Api.down.clear()
        (top / "etc/record-key").write_text(RECORD_KEY + "\n")
        (top / "etc/record-key").chmod(0o600)
        self.cfg(**{})

    def cfg(self, **over):
        cfg = {**CFG, "server_user": pwd.getpwuid(os.getuid()).pw_name, "checkout": str(self.server), "repo_url": str(self.top / "origin.git"), "state_dir": str(self.top / "gate"),
               "board_url": self.api, "record_key_file": str(self.top / "etc/record-key"), **over}
        notice = cfg.pop("notice_cmd", None)
        (self.top / "etc/settings.toml").write_text("".join(f"{k} = {json.dumps(v)}\n" for k, v in cfg.items()))      # JSON's strings, lists and booleans are TOML's
        (self.top / "etc/settings.toml").chmod(0o644)
        (self.top / "cfg.json").write_text(json.dumps({"fleet.notice_cmd": notice}))

    def say(self, number, body, **kw):
        found = Api.comments.setdefault(str(number), [])
        found.append(comment(len(found) + 1, body, **kw))

    def commit(self, name, file=None, message=None, verdict="PASS"):
        """A merged pull request, as the merge queue leaves it, with the verifier's one-line comment (verdict=None: none)."""
        self.prs += 1
        number = int(message.split("#")[1].split()[0]) if message else self.prs
        git(self.author, "checkout", "-q", "-B", "topic")
        path = self.author / (file or f"f-{name}")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(name)
        git(self.author, "add", "-A")
        git(self.author, "commit", "-q", "-m", name)
        head = git(self.author, "rev-parse", "HEAD")
        diff = git(self.author, "diff", "--no-ext-diff", "--no-textconv", "--no-color", "--full-index", f"main...{head}", "--")
        pid = subprocess.run(["git", "patch-id", "--verbatim"], cwd=self.author, env=ENV, input=diff + "\n", capture_output=True, text=True).stdout.split()[0]
        if verdict:
            self.say(number, f"verify: {verdict} patch-id={pid} head={head}")
        git(self.author, "checkout", "-q", "main")
        git(self.author, "merge", "-q", "--no-ff", "-m", message or f"Merge pull request #{number} from someone/{name}", "topic")
        git(self.author, "push", "-q", "origin", "main", f"+{head}:refs/pull/{number}/head")
        return git(self.author, "rev-parse", "HEAD")

    def listed(self):
        """The server's config names this repository in [review_verdicts] repos."""
        path = self.top / "cfg.json"
        path.write_text(json.dumps({**json.loads(path.read_text()), "review_verdicts.repos": [f"{self.top.name}/origin"]}))

    def verdict(self, merge, number, result="PASS"):
        """One row of the server's verdict record for the PR that `merge` merged."""
        base, head = git(self.author, "rev-parse", f"{merge}^1", f"{merge}^2").split()
        diff = git(self.author, "diff", "--no-ext-diff", "--no-textconv", "--no-color", "--full-index", f"{base}...{head}", "--")
        pid = subprocess.run(["git", "patch-id", "--verbatim"], cwd=self.author, env=ENV, input=diff + "\n", capture_output=True, text=True).stdout.split()[0]
        rows = json.loads(self.read("verdicts.json") or "[]")
        rows.append({"repo": f"{self.top.name}/origin", "pr": number, "head": head, "base": base, "patch_id": pid, "result": result, "run": 1, "at": len(rows)})
        (self.top / "verdicts.json").write_text(json.dumps(rows))

    def timer(self, *args, **env):
        return sh(self.top, sys.executable, "-I", "-B", str(self.lib / "deploy_timer.py"), *args,
                  env={"PATH": f"{self.top / 'bin'}:{ENV['PATH']}", "STACKSHOT_DEPLOY_API": self.api, "STACKSHOT_DEPLOY_SETTINGS": str(self.top / "etc/settings.toml"),
                       "STACKSHOT_DEPLOY_STANDIN": "1", "HOME": str(self.top / "home"), **env})

    def allow(self, sha, **env):
        """`allow` with a reader for every PR `facts` says needs one."""
        needs = re.findall(r"--reader ([0-9]+)=<session>", self.timer("facts", sha).stdout)
        return self.timer("allow", sha, *[x for n in needs for x in ("--reader", f"{n}=example-reader")], **env)

    def patch(self, name, old, new):
        text = (self.lib / name).read_text()
        assert old in text, old
        (self.lib / name).write_text(text.replace(old, new))

    def real_deploy(self):
        """The repository's own deploy.sh in place of the stand-in, merged and live; systemctl, curl and install.sh stand in."""
        for name in ("deploy.sh", "units/scope.sh", "units/restart-map.toml"):
            (self.author / name).parent.mkdir(parents=True, exist_ok=True)
            (self.author / name).write_text((STACK / name).read_text())
        (self.author / "install.sh").write_text("#!/bin/sh\nexit 0\n")
        (self.author / "install.sh").chmod(0o755)
        for name in ("systemctl", "curl"):
            (self.top / "bin" / name).write_text("#!/bin/sh\nexit 0\n")
            (self.top / "bin" / name).chmod(0o755)
        git(self.author, "add", "-A")
        git(self.author, "commit", "-q", "-m", "the real deploy.sh")
        git(self.author, "push", "-q", "origin", "main")
        git(self.server, "pull", "-q", "--ff-only")
        self.first = self.head()

    def main_head(self):
        return git(self.author, "rev-parse", "main")

    def go(self, **env):
        """Allow main's head, then one tick."""
        a = self.allow(self.main_head())
        if a.returncode:
            raise AssertionError((a.stdout, a.stderr))
        return self.timer(**env)

    def allows(self):
        return sorted(p.name for p in (self.top / "gate/allow").iterdir())

    def head(self):
        return git(self.server, "rev-parse", "HEAD")

    def read(self, name):
        p = self.top / name
        return p.read_text() if p.exists() else ""

    def calls(self, verb):
        return [c for c in map(json.loads, self.read("client.log").splitlines()) if c[0] == verb]

    def records(self):
        return [json.loads(x) for x in self.read("gate/deploy-record.jsonl").splitlines()]


def asked(w):
    return [c for c in w.calls("message") if "OWNER TO DECIDE" in c[2]]


def alarms(w):
    """The messages that are not the question whether to allow."""
    return [c for c in w.calls("message") if "OWNER TO DECIDE" not in c[2]]


def scenarios(root, api):
    n = iter(range(100))

    def world():
        return World(root / f"w{next(n)}", api)

    w = world()
    new = w.commit("new", message="Merge pull request #7 from someone/topic")
    w.cfg(enabled=False)
    r = w.timer()
    check("off unless enabled: nothing is deployed", r.returncode == 0 and w.head() == w.first and "off" in r.stdout, (r.stdout, r.stderr))
    w.cfg(alarm_to=[])
    r = w.timer()
    check("with no one to alarm it refuses", r.returncode == 1 and w.head() == w.first, (r.stdout, r.stderr))
    w.cfg(alarm_to=["example-back", "example-back"])
    r = w.timer()
    check("with one recipient alone it refuses", r.returncode == 1 and "two names" in r.stderr and w.head() == w.first, (r.stdout, r.stderr))
    w.cfg(board_url="https://board.example.org")
    r = w.timer()
    check("with no public address to check it refuses", r.returncode == 1 and w.head() == w.first, (r.stdout, r.stderr))
    w.cfg()
    r = w.timer()
    w.timer()
    check("a green head with no allow is not deployed, and each receiver is asked once", w.head() == w.first and not w.read("deploys.log") and [c[1] for c in asked(w)] == ["projects/example-ops", "example-back"], (r.stdout, r.stderr, w.read("client.log")))
    r = w.timer("facts", new)
    check("`facts` prints the PASS with its account, the listed paths and the database answer, and records nothing",
          all(x in r.stdout for x in ("PR #7 opened by the-builder", "verify PASS by the-bot", "reader not given", "`allow` needs: --reader 7=<session>", "listed paths touched (two readers): no", "database change: no", "merge queue passed")) and not w.allows(), (r.stdout, r.stderr))
    check("`allow` takes a full commit id only", w.timer("allow", new[:12]).returncode == 2 and not w.allows())
    r = w.timer("allow", w.first)
    check("`allow` of a commit that is not ahead of the server is refused", r.returncode == 1 and not w.allows(), (r.stdout, r.stderr))
    r = w.allow(new)
    check("`allow` prints the facts, then records that one commit", r.returncode == 0 and r.stdout.index("database change: no") < r.stdout.index("recorded") and w.allows() == [new], (r.stdout, r.stderr))
    r = w.timer()
    check("the allowed green commit is deployed by the timer", r.returncode == 0 and w.head() == new and w.read("state/last-good").strip() == new, (r.stdout, r.stderr))
    check("…checked against the public site at that commit", f"--url {api} --expect-sha {new}" in w.read("live.log"), w.read("live.log"))
    check("…recorded, and the allow is spent", [x["outcome"] for x in w.records()] == ["live"] and not w.allows() and w.read("gate/live").strip() == new, (w.records(), w.allows()))
    rel = w.calls("released")
    check("…its PR's items are settled and then get their live line, with no alarm", len(rel) == 2 and "pull/7" in rel[0][2] and "--checked" not in rel[0] and rel[1][-2:] == ["--checked", new] and not alarms(w), w.read("client.log"))
    r = w.timer()
    check("a second tick has nothing to do", "nothing to deploy" in r.stdout and len(w.records()) == 1, r.stdout)
    later = w.commit("later")
    r = w.timer()
    check("an allow is for one commit: the next head waits for its own", w.head() == new and "waits for an allow" in r.stdout, r.stdout)

    w = world()
    one = w.commit("one")
    w.allow(one)
    two = w.commit("two")
    w.timer()
    check("a merge after the allow: the allowed commit is deployed, the newer one waits", w.head() == one, (w.head(), one, two))
    w.timer()
    check("…and still waits", w.head() == one and two in asked(w)[-1][2], w.read("client.log"))

    for what, table, value in (("no merge queue run", Api.queue, None), ("a failed required check in the queue", Api.queue, "failed"), ("a failed run on main", Api.main, "failed")):
        w = world()
        new = w.commit(f"new-{next(n)}")
        table[new] = value
        w.allow(new)
        w.timer()
        r = w.timer()
        check(f"{what}: allowed but not deployed, one alarm to each receiver", w.head() == w.first and not w.read("deploys.log") and [c[1] for c in alarms(w)] == ["projects/example-ops", "example-back"], (r.stdout, r.stderr, w.read("client.log")))

    for what, table in (("the queue's run", Api.queue), ("main's run", Api.main)):
        w = world()
        new = w.commit(f"new-{next(n)}")
        table[new] = "going"
        r = w.go()
        check(f"{what} not done: it waits, silently, and keeps the allow", w.head() == w.first and not w.calls("message") and "waiting" in r.stdout and w.allows() == [new], (r.stdout, r.stderr))
        table[new] = "passed"
        w.timer()
        check(f"…and deploys once {what} passed", w.head() == new, w.head())

    w = world()
    bad = w.commit("bad", file="unhealthy")
    r = w.go()
    check("the check after a deploy fails: back to the commit live before", w.head() == w.first and w.read("deploys.log").splitlines()[-1] == f"to={w.first} rollback=1", (r.stdout, r.stderr, w.read("deploys.log")))
    check("…last-good is not the failed commit", w.read("state/last-good").strip() == w.first, w.read("state/last-good"))
    check("…an alarm to both says so and the record too", "not tried again" in alarms(w)[0][2] and [c[1] for c in alarms(w)] == ["projects/example-ops", "example-back"] and w.records()[-1]["outcome"] == "rolled back" and not w.calls("released"), w.read("client.log"))
    r = w.allow(bad)
    check("…and it cannot be allowed again", r.returncode == 1 and "not tried again" in r.stderr, (r.stdout, r.stderr))
    git(w.author, "rm", "-q", "unhealthy")
    fixed = w.commit("fixed")
    w.go()
    check("…a later head is deployed once allowed", w.head() == fixed, w.head())

    w = world()
    w.commit("bad", file="broken")
    r = w.go()
    check("a deploy that fails is rolled back by the deploy unit's step, told, and not tried again", w.head() == w.first and w.records()[-1]["outcome"] == "rolled back" and len(alarms(w)) == 2 and "not tried again" in w.timer().stdout, (r.stdout, r.stderr, w.records()))

    w = world()
    w.commit("bad", file="unhealthy")
    (w.top / "no-way-back").write_text("")
    r = w.go()
    check("a rollback that fails stops the timer and alarms", "FAILED" in alarms(w)[0][2] and w.records()[-1]["outcome"] == "stopped" and w.timer().stdout.startswith("stopped"), (r.stdout, r.stderr))

    w = world()
    db = w.commit("db", file="stackshot/registry/migrations/0099_x.sql")
    r = w.timer()
    check("the question names a database change", w.head() == w.first and "0099_x.sql" in asked(w)[0][2], (r.stdout, r.stderr, w.read("client.log")))
    r = w.allow(db)
    check("…and `allow` prints it", "database change: yes: stackshot/registry/migrations/0099_x.sql" in r.stdout, r.stdout)
    w.timer()
    check("…and after it the commit is deployed", w.head() == db and w.records()[-1]["db"] is True, w.head())

    w = world()
    w.commit("m", file="stackshot/registry/migrations/0099_x.sql")
    db = w.commit("bad", file="unhealthy")
    r = w.go()
    check("a database change that fails is NOT rolled back: stopped and alarmed", w.head() == db and "rollback=1" not in w.read("deploys.log") and "NOT rolled back" in alarms(w)[-1][2] and w.timer().stdout.startswith("stopped"), (r.stdout, r.stderr, w.read("client.log")))
    check("…and last-good is not it", w.read("state/last-good").strip() == w.first, w.read("state/last-good"))

    w = world()
    w.cfg(db_paths=["store/*"])
    s = w.commit("s", file="store/shape")
    r = w.timer("facts", s)
    check("db_paths adds to the database paths", "database change: yes: store/shape" in r.stdout, r.stdout)

    for path in ("guarded/code", "stackshot/registry/db.py"):
        w = world()
        new = w.commit("g", file=path)
        r = w.timer("facts", new)
        want = "listed paths touched (two readers): yes: guarded/code" if path.startswith("guarded") else "database change: yes: stackshot/registry/db.py"
        check(f"`facts` names {path}", want in r.stdout, r.stdout)

    w = world()
    w.commit("one", file="guarded/code")
    w.commit("two")
    git(w.server, "fetch", "-q", "origin")
    r = w.timer("facts", w.main_head())      # the first tick has not run: `live` is the checkout's commit
    w.timer()
    git(w.server, "reset", "-q", "--hard", git(w.server, "rev-parse", "origin/main~1"))
    r = w.timer("facts", w.main_head())
    check("a checkout that reports a later commit than the timer saw live hides nothing from `facts`", "yes: guarded/code" in r.stdout, r.stdout)

    w = world()
    new = w.commit("new")
    w.allow(new)
    w.timer("stop", "looking", "at", "it")
    r = w.timer()
    check("the stop switch: no deploy, and it says why", w.head() == w.first and "stopped: looking at it" in r.stdout and "STOPPED: looking at it" in w.timer("status").stdout, r.stdout)
    w.timer("resume")
    (w.top / "state").mkdir(exist_ok=True)
    (w.top / "state/hold").write_text(f"until={int(time.time()) + 600}\nby=x\nwhy=y\n")
    r = w.timer()
    check("release.sh's hold is waited out", w.head() == w.first and "holds" in r.stdout, r.stdout)
    (w.top / "state/hold").write_text(f"until={int(time.time()) - 5}\nby=x\nwhy=y\n")
    (w.top / "state/deploy.paused").write_text("x")
    r = w.timer()
    check("release.sh's deploy pause stops it", w.head() == w.first and "paused" in r.stdout, r.stdout)
    (w.top / "state/deploy.paused").unlink()
    w.timer()
    check("resume, an ended hold and no pause: it deploys", w.head() == new, w.head())
    git(w.server, "reset", "-q", "--hard", w.first)
    r = w.timer()
    check("a commit gone back from by hand is not deployed again, and that is told", w.head() == w.first and "by hand" in r.stdout and alarms(w), (r.stdout, r.stderr))

    w = world()
    w.commit("bad", file="unhealthy")
    (w.top / "send-fails").write_text("")
    w.cfg(alarm_cmd=f"sh -c 'echo \"$1\" >> {w.top}/cmd.log' x")
    r = w.go()
    check("alarm_cmd gets the alarm although no board message goes out", "not tried again" in w.read("cmd.log") and not w.calls("message"), (r.stdout, r.stderr))
    (w.top / "send-fails").unlink()
    w.timer()
    w.timer()
    check("…and the board messages are sent at a later tick, once; the command is not run again", len(alarms(w)) == 2 and len(w.read("cmd.log").splitlines()) == 1, (w.read("client.log"), w.read("cmd.log")))

    for file, told in (("tests/tool_text.snapshot/x.txt", True), ("docs/x.md", False)):
        w = world()
        w.cfg(notice_cmd=["sh", "-c", f'echo "$1" >> {w.top}/notice.log', "x"])
        new = w.commit("t", file=file)
        w.go()
        said = w.read("notice.log")
        check(f"a deploy that changes {file}: {'the sessions get the notice, once' if told else 'no notice'}",
              w.head() == new and (len(said.splitlines()) == 1 and file in said and new[:7] in said if told else not said), (said, w.head()))

    release = (STACK / "release.sh").read_text()
    cases = re.findall(r"^        (\S+)\)\n            printf 'notice", release[release.index("session_need() {"):], re.M)
    check("the notice's paths are release.sh's", tuple(x for c in cases for x in c.split("|")) == load(STACK / "tools").NOTICE_PATHS, cases)

    w = world()
    new = w.commit("new")
    w.go(STACKSHOT_DEPLOY_DRILL=new)
    check("the drill does nothing on an instance that does not allow it", w.head() == new, w.head())
    w = world()
    new = w.commit("new")
    w.cfg(drill_allowed=True)
    r = w.go(STACKSHOT_DEPLOY_DRILL=new)
    check("the drill: main's head is deployed, judged failed, rolled back and alarmed", w.head() == w.first and w.read("deploys.log").splitlines() == [f"to={new} rollback=", f"to={w.first} rollback=1"] and "drill" in alarms(w)[0][2], (r.stdout, r.stderr, w.read("deploys.log")))

    def killed(at, **record):
        """A server left as a killed tick leaves it: a deploy of `new` pending, the checkout at `at`."""
        w = world()
        new = w.commit("new")
        git(w.server, "fetch", "-q", "origin")
        git(w.server, "reset", "-q", "--hard", new if at == "to" else w.first)
        record = {k: [new] if v == "new" else v for k, v in record.items()}
        (w.top / "gate/record.json").write_text(json.dumps({"pending": {"from": w.first, "to": new, "db": False}, **record}))
        return w, new

    def state(w):
        return json.loads(w.read("gate/record.json"))

    w, new = killed("from", failed="new")
    r = w.timer()
    check("killed in a rollback after the reset: the next tick deploys `from` again with its restarts and checks it",
          w.read("deploys.log").splitlines() == [f"to={w.first} rollback=1 from={new}"] and f"--expect-sha {w.first}" in w.read("live.log") and state(w)["pending"] is None, (r.stdout, r.stderr, w.read("deploys.log")))

    w, new = killed("from", failed="new")
    (w.top / "no-way-back").write_text("")
    w.timer()
    later = w.commit("later")
    w.allow(later)
    r = w.timer()
    check("…when that fails: stopped, alarmed, pending kept and a later merge waits", r.stdout.startswith("stopped") and w.head() == w.first and state(w)["pending"]["to"] == new and "not done" in alarms(w)[0][2], (r.stdout, r.stderr, w.read("client.log")))
    (w.top / "no-way-back").unlink()
    w.timer("resume")
    w.timer()
    check("…and after `resume` it is finished before the later merge is deployed", state(w)["pending"] is None and w.head() == w.first, (w.head(), state(w)))
    w.timer()
    check("…which the tick after that does", w.head() == later, w.head())

    w, new = killed("to")
    r = w.timer()
    check("killed at `to` with no verdict: not recorded live although the site passes; it goes back",
          w.head() == w.first and new in state(w)["failed"] and not w.calls("released") and w.records()[-1]["outcome"] == "rolled back", (r.stdout, r.stderr, w.records()))

    w, new = killed("to", failed="new")
    w.timer()
    check("killed at `to` of a failed commit: never settled, rolled back", w.head() == w.first and not w.calls("released"), w.read("client.log"))

    w, new = killed("to")
    saved = state(w)
    saved["pending"]["checked"] = "ok"
    (w.top / "gate/record.json").write_text(json.dumps(saved))
    w.timer()
    check("killed after its check passed: the deploy stays", w.head() == new and w.records()[-1]["outcome"] == "live" and state(w)["pending"] is None, w.records())

    for what, text in (("an empty", ""), ("a truncated", '{"failed": ['), ("a wrongly shaped", "[]"), ("an unreadable", None)):
        w = world()
        w.commit("new")
        record = w.top / "gate/record.json"
        record.mkdir() if text is None else record.write_text(text)
        r = w.timer()
        w.timer()
        check(f"{what} state file: nothing is deployed, one alarm to each receiver", r.returncode == 1 and w.head() == w.first and len(w.calls("message")) == 2 and "cannot be read" in w.calls("message")[0][2], (r.stdout, r.stderr, w.read("client.log")))
        r = w.timer("stop", "by", "me")
        check(f"…and `stop` works with {what} one", r.returncode == 0 and w.read("gate/stop") == "by me\n", (r.stdout, r.stderr))

    for what, text in (("junk in", "not a commit\n"), ("an unknown commit in", "1" * 40 + "\n"), ("an empty", "")):
        w = world()
        w.commit("new")
        (w.top / "state").mkdir(exist_ok=True)
        (w.top / "state/last-good").write_text(text)
        r = w.go()
        check(f"{what} last-good: refused and alarmed", w.head() == w.first and not w.read("deploys.log") and "no commit of main" in alarms(w)[0][2], (r.stdout, r.stderr))

    for what, verdict in (("no verify comment", None), ("a verify FAIL", "FAIL")):
        w = world()
        w.commit("unreviewed", verdict=verdict)
        w.commit("reviewed")
        said = w.timer("facts", w.main_head()).stdout
        a, r = w.timer("allow", w.main_head()), w.timer()
        check(f"a merged PR with {what}: not allowed, not deployed, and `facts` says both", a.returncode == 1 and not w.allows() and w.head() == w.first and not w.read("deploys.log") and "verify" in a.stderr
              and "THE TIMER WILL REFUSE" in said and "ALLOW WILL REFUSE" in said, (a.stderr, r.stdout, r.stderr, said))

    w = world()
    new = w.commit("new", message="Merge pull request #7 from someone/topic")
    two = w.commit("two")
    r = w.timer("facts", two)
    check("`facts` says which PRs need a reader", "`allow` needs: --reader 7=<session> --reader 102=<session>" in r.stdout, r.stdout)
    for what, given, want in (("with no --reader", (), "--reader 7=<session>"), ("with a reader for one of its two PRs", ("7=a",), "PR #102 has no --reader"),
                              ("with a --reader for a PR outside the range", ("7=a", "102=b", "9=c"), "PR #9, which is not merged in this range")):
        r = w.timer("allow", two, *[x for v in given for x in ("--reader", v)])
        check(f"`allow` {what}: refused, nothing recorded", r.returncode == 1 and not w.allows() and want in r.stderr, (r.stdout, r.stderr))
    for what, words in (("a reader of two words", ("--reader", "7=two words")), ("an empty reader", ("--reader", "7=")), ("an unfilled reader", ("--reader", "7=<session>")),
                        ("a PR named twice", ("--reader", "7=a", "--reader", "7=b")), ("--reader with no value", ("--reader",))):
        r = w.timer("allow", two, *words)
        check(f"`allow` with {what}: usage, nothing recorded", r.returncode == 2 and not w.allows(), (r.stdout, r.stderr))
    r = w.timer("allow", two, "--reader", "7=reader-a", "--reader", "102=reader_b.2")
    seven, other = r.stdout.split("PR #7 opened")[-1].split("PR #102 opened") if "PR #102 opened" in r.stdout else ("", "")
    check("each PR's reader is printed on its own PASS line", r.returncode == 0 and "reader reader-a" in seven and "reader reader_b.2" in other and "reader reader-a" not in other, (r.stdout, r.stderr))
    check("…and recorded in the allow's file", (w.top / "gate/allow" / two).read_text().splitlines()[1:] == ["reader 7=reader-a", "reader 102=reader_b.2"], w.allows())

    w = world()
    new = w.commit("new")
    head = git(w.author, "rev-parse", "topic")
    for c in Api.comments["101"]:
        c["body"] = c["body"].replace(f"head={head}", f"head={'1' * 40}")
    r = w.allow(new)
    check("a PASS that names another head, for the same diff: `allow` refuses", r.returncode == 1 and not w.allows() and f"head={head}" in r.stderr, (r.stdout, r.stderr))

    w = world()
    new = w.commit("new")
    w.allow(new)
    for c in Api.comments["101"]:
        c["body"] = re.sub("patch-id=[0-9a-f]{40}", f"patch-id={'0' * 40}", c["body"])
    r = w.timer()
    check("a PASS for another diff does not count", w.head() == w.first and "another diff" in r.stdout, (r.stdout, r.stderr))

    w = world()
    new = w.commit("new")
    (w.top / "forge").write_text("")
    said = [w.timer("facts", new), w.allow(new), w.timer("status")]
    text = "".join(r.stdout + r.stderr for r in said)
    check("what deployed code prints is not shown by `facts`, `allow` or `status`", all(r.returncode == 0 for r in said) and "forged" not in text and chr(27) not in text, text)
    r = w.timer()
    lines = [x for x in r.stdout.splitlines() if "forged" in x]
    check("…and in a tick it is marked as the server's and holds no control character", w.head() == new and lines and all(x.startswith("server| ") for x in lines) and chr(27) not in r.stdout, r.stdout)

    broken = "raise SystemExit(3)"
    w = world()
    w.cfg(drill_allowed=True)
    new = w.commit(broken, file="stackshot/core/config.py")
    r = w.go(STACKSHOT_DEPLOY_DRILL=new)
    check("a commit that breaks config.py and fails its check is still rolled back, taken out of last-good and alarmed",
          w.head() == w.first and w.read("state/last-good").strip() == w.first and "not tried again" in alarms(w)[0][2] and w.records()[-1]["outcome"] == "rolled back" and len(alarms(w)) == 2, (r.stdout, r.stderr, w.read("client.log")))

    w = world()
    new = w.commit(broken, file="stackshot/core/config.py")
    git(w.server, "fetch", "-q", "origin")
    git(w.server, "reset", "-q", "--hard", new)
    (w.top / "state").mkdir()
    (w.top / "gate/record.json").write_text(json.dumps({"pending": {"from": w.first, "to": new, "db": False, "folder": str(w.top / "state")}, "folder": str(w.top / "state")}))
    r = w.timer()
    check("a tick killed on a commit that breaks config.py: the next one still goes back", w.head() == w.first and w.records()[-1]["outcome"] == "rolled back" and len(alarms(w)) == 2, (r.stdout, r.stderr, w.read("client.log")))

    w = world()
    new = w.commit(broken, file="stackshot/core/config.py")
    git(w.server, "fetch", "-q", "origin")
    git(w.server, "reset", "-q", "--hard", new)
    r = w.timer()
    w.timer()
    check("a checkout that cannot be looked at is alarmed, once to each", r.returncode == 0 and len(alarms(w)) == 2 and "cannot be looked at" in alarms(w)[0][2], (r.stdout, r.stderr, w.read("client.log")))
    git(w.server, "reset", "-q", "--hard", w.first)
    w.timer()
    git(w.server, "reset", "-q", "--hard", new)
    (w.top / "gate/record.json").write_text(json.dumps({**json.loads(w.read("gate/record.json")), "folder": ""}))
    w.timer()
    check("…and again when it fails anew after working", sum("cannot be looked at" in c[2] for c in alarms(w)) == 4, w.read("client.log"))

    w = world()
    w.commit("bad", file="unhealthy")
    (w.top / "break-record").write_text("")
    r = w.go()
    said = [c[2] for c in alarms(w)]
    check("a last-good that cannot be rewritten holds up neither the rollback nor its alarm, and is told", w.head() == w.first and w.records()[-1]["outcome"] == "rolled back" and any("not tried again" in x for x in said) and any("last-good may still name" in x for x in said), (r.stdout, r.stderr, said))

    w = world()
    w.commit("hang", file="hang")
    r = w.go()
    check("a live check that does not end counts as failed: rolled back", w.head() == w.first and w.records()[-1]["outcome"] == "rolled back" and "did not end" in alarms(w)[0][2], (r.stdout, r.stderr, w.read("client.log")))

    w = world()
    new = w.commit("new")
    (w.top / "refuse").write_text("")
    w.go()
    check("deploy.sh refusing spends the allow, is told, and does not give the commit up", w.head() == w.first and not w.allows() and "allow is spent" in alarms(w)[0][2] and state(w)["failed"] == [] and state(w)["pending"] is None, (w.read("client.log"), state(w)))
    (w.top / "refuse").unlink()
    w.timer()
    check("…without a new allow nothing moves", w.head() == w.first, w.head())
    w.go()
    check("…and with one it deploys", w.head() == new, w.head())

    w = world()
    w.commit("new")
    (w.top / "stop-late").write_text("")
    r = w.go()
    check("a stop set during the last waits: nothing moves and nothing stays pending", w.head() == w.first and not w.read("deploys.log") and "stopped: late" in r.stdout and state(w)["pending"] is None, (r.stdout, r.stderr))

    w = world()
    w.commit("new")
    (w.top / "site-down").write_text("")
    r = w.go()
    check("the public check also fails after the rollback: that is alarmed", w.head() == w.first and any("public check there did not pass" in c[2] for c in alarms(w)), (r.stdout, r.stderr, w.read("client.log")))

    w = world()
    new = w.commit("new")
    (w.top / "board-down").write_text("")
    r = w.go()
    check("a board that cannot be vouched for: the deploy stays, the timer stops and alarms", w.head() == new and "vouched" in alarms(w)[0][2] and w.timer().stdout.startswith("stopped"), (r.stdout, r.stderr, w.read("client.log")))

    broken_left = "raise SystemExit(3)"
    w = world()
    w.real_deploy()
    w.commit(broken_left, file="stackshot/core/config.py")
    r = w.go()
    check("the real deploy.sh leaves a commit whose config.py raises: rolled back, not stopped",
          w.head() == w.first and w.records()[-1]["outcome"] == "rolled back" and not w.read("gate/stop") and "the rollback goes on" in r.stdout, (r.stdout, r.stderr, w.read("client.log")))

    w = world()
    w.commit("one")
    new = w.commit("two")
    (w.top / "released-hangs").write_text("")
    w.patch("deploy_timer.py", "RELEASED_TIMEOUT = 600", "RELEASED_TIMEOUT = 10")
    r = w.go()
    check("a board too slow for `released`: the deploy is recorded live, nothing stays pending, and that is alarmed",
          w.head() == new and w.records()[-1]["outcome"] == "live" and state_of(w)["pending"] is None and any("did not finish" in c[2] for c in alarms(w)), (r.stdout, r.stderr, w.read("client.log")))
    w = world()
    new = w.commit("new")
    (w.top / "released-hangs").write_text("")
    w.patch("deploy_timer.py", "RELEASED_TIMEOUT * 9 // 10", "300")
    w.patch("deploy_timer.py", "RELEASED_TIMEOUT = 600", "RELEASED_TIMEOUT = 8")
    r = w.go()
    check("…also when the whole step times out", w.head() == new and state_of(w)["pending"] is None and any("did not end in 8 s" in c[2] for c in alarms(w)), (r.stdout, r.stderr, w.read("client.log")))

    for what in ("a failed fetch", "a busy deploy lock"):
        w = world()
        w.commit("new")
        (w.top / "state").mkdir()
        held = open(w.top / "state/deploy.lock", "a")
        if what == "a busy deploy lock":
            w.patch("deploy_unit.py", "LOCK_WAIT = 900", "LOCK_WAIT = 2")
            fcntl.flock(held, fcntl.LOCK_EX)
        else:
            git(w.server, "remote", "set-url", "origin", str(w.top / "nowhere.git"))
        r = w.go()
        w.timer()
        held.close()
        check(f"{what}: the commit is not failed, nothing is pending or rolled back, and that is told",
              w.head() == w.first and not w.read("deploys.log") and state_of(w)["failed"] == [] and state_of(w)["pending"] is None and "nothing moved" in alarms(w)[0][2], (r.stdout, r.stderr, w.read("client.log")))

    w = world()
    new = w.commit("new")
    git(w.server, "fetch", "-q", "origin")
    moves = hashlib.sha256((w.server / ".git/logs/HEAD").read_bytes()).hexdigest()
    (w.top / "gate/record.json").write_text(json.dumps({"pending": {"from": w.first, "to": new, "db": False, "moves": moves}}))
    r = w.timer()
    check("a tick killed before the checkout moved: not failed, not rolled back, told",
          w.head() == w.first and not w.read("deploys.log") and state_of(w)["failed"] == [] and state_of(w)["pending"] is None and "never started" in alarms(w)[0][2], (r.stdout, r.stderr, w.read("client.log")))

    w = world()
    w.commit("slow", file="slow")
    w.patch("deploy_timer.py", "DEPLOY_TIMEOUT = 3000", "DEPLOY_TIMEOUT = 8")
    r = w.go()
    pid = w.read("slow.pid").strip()
    check("a deploy.sh over the time limit is killed with all it started", pid and not alive(pid), (pid, r.stdout, r.stderr))
    w.timer()
    check("…and the next tick goes back", w.head() == w.first and w.records()[-1]["outcome"] == "rolled back", (w.head(), w.records()))

    accent = chr(233)
    w = world()
    new = w.commit("m", file=f"stackshot/registry/migrations/0099_{accent}.sql")
    w.commit("g", file=f"guarded/{accent}")
    r = w.timer("facts", w.main_head())
    check("a non-ASCII name is still a database change and a listed path",
          f"database change: yes: stackshot/registry/migrations/0099_{accent}.sql" in r.stdout and f"(two readers): yes: guarded/{accent}" in r.stdout and f"database: stackshot/registry/migrations/0099_{accent}.sql" in r.stdout, r.stdout)
    w.go()
    check("…and in the deploy's record", w.records()[-1]["db"] is True, w.records())

    w = world()
    one = w.commit("one")
    w.allow(one)
    two = w.commit("two")
    w.allow(two)
    check("a newer allow removes the older one", w.allows() == [two], w.allows())
    w.allow(one)
    w.timer()
    check("…and a deploy removes every older allow", w.head() == two and not w.allows(), (w.head(), w.allows()))

    w = world()
    w.cfg(alarm_to=["example-back", "example-back"])
    r, m = w.timer("check"), w.timer("check", "--modes")
    check("`check` fails with fewer than two alarm names; the installer's `--modes` looks at owners and modes alone", r.returncode == 1 and "two names" in r.stdout and m.returncode == 0, (r.stdout, m.stdout))

    anonymous(world)
    owners(world)


def anonymous(world):
    """No token and no gh: what a public commenter can and cannot do, what is read and when, and a rate limit."""
    w = world()
    new = w.commit("new", verdict=None)
    head = git(w.author, "rev-parse", "topic")
    w.commit("other")
    passed = Api.comments.pop("102")[0]["body"]
    git(w.author, "reset", "-q", "--hard", new)
    git(w.author, "push", "-q", "-f", "origin", "main")
    diff = git(w.author, "diff", "--no-ext-diff", "--no-textconv", "--no-color", "--full-index", f"{w.first}...{head}", "--")
    pid = subprocess.run(["git", "patch-id", "--verbatim"], cwd=w.author, env=ENV, input=diff + "\n", capture_output=True, text=True).stdout.split()[0]
    verdict = f"verify: PASS patch-id={pid} head={head}"
    stranger = ("User", 4242, "the-bot[bot]")
    w.say(101, verdict, by=stranger)
    r = w.allow(new)
    check("a stranger's `verify: PASS`, under the bot's login, is not a verdict", passed and r.returncode == 1 and not w.allows() and "no verify PASS" in r.stderr, (r.stdout, r.stderr))
    w.say(101, verdict)
    r = w.allow(new)
    check("the bot account's is, read with no token and no gh", r.returncode == 0 and w.allows() == [new], (r.stdout, r.stderr))
    w.say(101, "verify: FAIL")
    for _ in range(120):
        w.say(101, "noise", by=stranger)
    r = w.timer()
    check("a later FAIL still holds behind a flood of strangers' comments", w.head() == w.first and "FAIL" in r.stdout, (r.stdout, r.stderr))
    for _ in range(400):
        w.say(101, "noise", by=stranger)
    r = w.timer()
    check("a PR with more comments than are read is refused", w.head() == w.first and "more than 500 comments" in r.stdout, (r.stdout, r.stderr))

    w = world()
    new = w.commit("new")
    Api.seen.clear()
    w.timer()
    check("with no allow nothing is read from GitHub, and the allow is asked for", not Api.seen and len(asked(w)) == 2, (Api.seen, w.read("client.log")))
    w.patch("deploy_timer.py", "RETRY = 0 ", "RETRY = 600 ")
    w.patch("deploy_timer.py", "PER_READ = 0 ", "PER_READ = 90 ")
    Api.main[new] = "going"
    w.allow(new)
    Api.seen.clear()
    w.timer()
    first = len(Api.seen)
    r = w.timer()
    check("an allowed commit that is not ready is not read again at the next tick", first == 3 and len(Api.seen) == first and "asked again" in r.stdout, (Api.seen, r.stdout))
    Api.main[new] = "passed"
    w.allow(new)
    Api.seen.clear()
    w.timer()
    check("…a new allow looks at once; the deploying tick's reads, the server account's two included", w.head() == new and len(Api.seen) == 9, Api.seen)

    w = world()
    new = w.commit("new")
    w.allow(new)
    Api.limited.append(True)
    try:
        r = w.timer()
        w.timer()
    finally:
        Api.limited.clear()
    check("out of GitHub's hourly reads: nothing passes, the allow stays, one alarm to each receiver", w.head() == w.first and w.allows() == [new] and len(alarms(w)) == 2 and "cannot be read" in alarms(w)[0][2] and "waiting" in r.stdout, (r.stdout, r.stderr, w.read("client.log")))

    w = world()
    w.cfg(notice_cmd=["no-such-command", "add"])
    new = w.commit("t", file="tests/tool_text.snapshot/x.txt")
    w.go()
    w.timer()
    w.timer()
    said = [c[2] for c in alarms(w)]
    check("a notice_cmd the box lacks: one alarm to each, nothing left to try again", w.head() == new and len(said) == 2 and "does not have" in said[0] and state_of(w)["alarms"] == [], (said, state_of(w)))


def state_of(w):
    return json.loads(w.read("gate/record.json"))


def alive(pid):
    try:
        return pathlib.Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()[0] != "Z"
    except FileNotFoundError:
        return False


def load(lib):
    spec = importlib.util.spec_from_file_location("timer_under_test", lib / "deploy_timer.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def owners(world):
    """Who may write what. The suite has one account and no root: modes are tried on the real files, and ownership through the timer's own check."""
    for what, name in (("the settings", "etc/settings.toml"), ("the allow folder", "gate/allow"), ("the state folder", "gate"), ("the program", "lib/deploy_unit.py"), ("the program's folder", "lib"), ("the stop file", "gate/stop")):
        w = world()
        new = w.commit("new")
        w.allow(new)
        if name == "gate/stop":
            (w.top / name).write_text("x")
        path = w.top / name
        mode = path.stat().st_mode
        path.chmod(mode | 0o020)
        r, a = w.timer(), w.allow(new)
        check(f"{what} writable by another account: the tick and `allow` refuse", r.returncode == 1 and a.returncode == 1 and "writable" in r.stderr and w.head() == w.first and not w.read("deploys.log"), (r.stdout, r.stderr, a.stderr))

    w = world()
    w.commit("new")
    r = w.timer("check")
    check("`check` passes a sound install", r.returncode == 0, (r.stdout, r.stderr))
    r = w.timer("allow", w.main_head(), STACKSHOT_DEPLOY_STANDIN="")
    if os.getuid() != 0:
        check("an account that is not root cannot run `allow`", r.returncode == 1 and "run as root" in r.stderr and not w.allows(), (r.stdout, r.stderr))
        timer = load(w.lib)
        allow = w.top / "gate/allow"
        check("a file the server account owns is refused when root runs the timer", "is owned by uid" in timer.unsafe(allow, 0), timer.unsafe(allow, 0))
        # a folder of root's: what the state folder is to the server account
        w.cfg(state_dir="/usr")
        r = w.timer("stop", "not", "mine")
        check("an account that does not own the state folder cannot write into it", r.returncode == 1 and ("Permission denied" in r.stderr or "Read-only" in r.stderr), (r.stdout, r.stderr))
        r = sh(w.top, "bash", str(STACK / "tools/deploy_timer_install.sh"), "x", "/x", "/x")
        check("the install script runs for root alone", r.returncode == 1 and "run it as root" in r.stderr, (r.stdout, r.stderr))
        other = pwd.getpwnam("nobody")
        ids, env = timer.account({"server_user": "nobody", "config": "/c"})
        check("the server's steps start as the server account, with an environment of their own", ids["user"] == other.pw_uid and ids["group"] == other.pw_gid and env["HOME"] == other.pw_dir and "GH_TOKEN" not in env, (ids, env))
        check("root as the server account is refused", "is root" in timer.privileged("root"), timer.privileged("root"))
    warned(w)
    server_verdicts(world)
    release_state(world)


def release_state(world):
    """The server's release state record, which a VM reads before it queues a change: written before a deploy, and after it what became of it."""
    w = world()
    w.commit("new", message="Merge pull request #7 from someone/new")
    w.go()
    check("a deploy writes unclear before it starts, then running, then its result", Api.states == [("unclear", 7), ("running", 7), ("good", 7)], Api.states)
    w.timer()
    check("a tick with nothing new writes nothing", len(Api.states) == 3, Api.states)
    w.timer("stop", "look")
    w.timer()
    w.timer()
    check("the stop switch: unclear, once", Api.states[3:] == [("unclear", 7)], Api.states)
    w.timer("resume")
    w.timer()
    check("...and `resume` says the last result again", Api.states[4:] == [("good", 7)], Api.states)
    (w.top / "state/deploy.paused").write_text("")
    w.timer()
    check("release.sh's deploy pause on this box: unclear", Api.states[5:] == [("unclear", 7)], Api.states)

    w = world()
    new = w.commit("new", message="Merge pull request #7 from someone/new")
    Api.down.add("unclear")
    w.go()
    w.timer()
    check("the server does not take `unclear`: nothing moves, the allow is kept and one alarm says so", w.head() == w.first and not w.read("deploys.log") and w.allows() == [new]
          and Api.states == [] and len(alarms(w)) == 2 and "could not be written" in alarms(w)[0][2], (w.read("client.log"), w.allows()))
    Api.down.clear()
    w.timer()
    check("...and it is deployed once the server does", w.head() == new and Api.states[-1] == ("good", 7), Api.states)

    w = world()
    w.commit("new", message="Merge pull request #7 from someone/new")
    (w.top / "etc/record-key").write_text("")
    w.go()
    check("with no deployer's key nothing is deployed", w.head() == w.first and "holds no key" in alarms(w)[0][2], w.read("client.log"))

    w = world()
    w.commit("new", message="Merge pull request #7 from someone/new")
    Api.down.add("good")
    w.go()
    check("a result the server does not take leaves the record on running", Api.states == [("unclear", 7), ("running", 7)], Api.states)
    Api.down.clear()
    w.timer()
    check("...and is said at the next tick", Api.states[2:] == [("good", 7)], Api.states)

    w = world()
    w.commit("broken", file="broken", message="Merge pull request #7 from someone/broken")
    w.go()
    check("a failed deploy that was rolled back: failed", Api.states == [("unclear", 7), ("running", 7), ("failed", 7)], Api.states)

    w = world()
    w.commit("bad", file="unhealthy", message="Merge pull request #7 from someone/bad")
    (w.top / "no-way-back").write_text("")
    w.go()
    check("a failed deploy whose rollback fails: unclear alone while the timer is stopped, never a result that reads as not paused", Api.states == [("unclear", 7), ("running", 7), ("unclear", 7)], Api.states)

    w = world()
    w.cfg(db_paths=["unhealthy"])
    w.commit("bad", file="unhealthy", message="Merge pull request #7 from someone/bad")
    w.go()
    w.timer()
    check("a failed database deploy stops the timer: no `failed` is written ahead of the stop's `unclear`", Api.states == [("unclear", 7), ("running", 7), ("unclear", 7)], Api.states)
    w.timer("resume")
    w.timer()
    check("...and `failed` is said once it is resumed", Api.states[3:] == [("failed", 7)], Api.states)

    w = world()
    new = w.commit("new", message="Merge pull request #7 from someone/new")
    (w.top / "gate/record.json").write_text(json.dumps({"pending": {"from": w.first, "to": new, "db": False}, "release": ["good", 6], "result_sent": None, "sent": None}))
    (w.server / ".git").rename(w.server / "git-away")      # the checkout cannot be looked at, so the deploy stays pending
    Api.down.add("unclear")
    w.timer()
    check("a deploy left pending, its `unclear` not taken: an older result that was never taken is not sent", Api.states == [], Api.states)
    Api.down.clear()
    w.timer()
    check("...only `unclear` is", Api.states == [("unclear", 6)], Api.states)

    w = world()
    w.commit("new", message="Merge pull request #7 from someone/new")
    w.go()
    (w.top / "gate/record.json").write_text("{ cut off")
    w.timer()
    check("a record the timer cannot read: unclear", Api.states[-1] == ("unclear", 0), Api.states)


def server_verdicts(world):
    """A repository the server lists in [review_verdicts] repos: each merged PR needs the server's PASS, at `allow` and again before the deploy."""
    w = world()
    one = w.commit("one", message="Merge pull request #7 from someone/one")
    two = w.commit("two", message="Merge pull request #8 from someone/two")
    w.listed()
    r = w.allow(two)
    check("listed, no server PASS: `allow` refuses and records nothing", r.returncode == 1 and not w.allows() and "holds no PASS for PR #7" in r.stderr, (r.stdout, r.stderr))
    w.verdict(one, 7)
    r = w.allow(two)
    check("…and every merged PR needs one, not the newest alone or the oldest alone", r.returncode == 1 and not w.allows() and "holds no PASS for PR #8" in r.stderr, (r.stdout, r.stderr))
    w.verdict(two, 8)
    r = w.allow(two)
    check("a PASS for each: `allow` records", r.returncode == 0 and w.allows() == [two], (r.stdout, r.stderr))
    r = w.timer()
    check("…and the tick deploys", w.head() == two, (r.stdout, r.stderr))

    for result in ("FAIL", "UNCLEAR"):
        w = world()
        new = w.commit("new", message="Merge pull request #7 from someone/new")
        w.listed()
        w.verdict(new, 7)
        a = w.allow(new)
        w.verdict(new, 7, result)
        r, again = w.timer(), w.timer()
        said = [c for c in alarms(w) if "server's PASS" in c[2]]
        check(f"a {result} recorded after the allow: no deploy, and one alarm to each receiver", a.returncode == 0 and w.head() == w.first == git(w.server, "rev-parse", "HEAD") and not w.read("deploys.log")
              and result in r.stdout and len(said) == 2, (a.stderr, r.stdout, again.stdout, said))

    for what, path in (("record", "verdicts.json"), ("config", "cfg.json")):
        w = world()
        new = w.commit("new", message="Merge pull request #7 from someone/new")
        w.listed()
        w.verdict(new, 7)
        w.allow(new)
        (w.top / path).write_text("{ cut off")
        r, a = w.timer(), w.allow(new)
        check(f"a {what} that cannot be read: no deploy, no allow, and one alarm to each receiver", w.head() == w.first and not w.read("deploys.log") and a.returncode == 1 and "could not be read" in r.stdout
              and len([c for c in alarms(w) if "not deployed" in c[2]]) == 2, (r.stdout, r.stderr, a.stderr, alarms(w)))

    w = world()
    new = w.commit("new")
    (w.top / "verdicts.json").write_text("{ cut off")
    r = w.go()
    check("a repository the server does not list needs no server verdict, whatever its record holds", w.head() == new, (r.stdout, r.stderr))


def warned(w):
    """A server account that can act as root: a warning, on stderr and in the system log, and no refusal. Root and the account's rights are stood in for."""
    timer = load(w.lib)
    cfg = {"server_user": "x", "state": w.top / "gate", "file": w.top / "etc/settings.toml", "token_file": "", "record_key_file": str(w.top / "etc/record-key")}
    logged, err, real = [], io.StringIO(), (os.geteuid, timer.syslog.syslog)
    account = types.SimpleNamespace(pw_uid=1000, pw_gid=1000)
    timer.pwd = types.SimpleNamespace(getpwnam=lambda user: account)
    listed, group = os.getgrouplist, timer.grp
    os.getgrouplist, timer.grp = lambda user, gid: [6], types.SimpleNamespace(getgrgid=lambda g: types.SimpleNamespace(gr_name="disk"))
    try:
        why = timer.privileged("x")
    finally:
        os.getgrouplist, timer.grp = listed, group
    check("the group `disk` counts as able to act as root", "group disk" in why, why)
    timer.standin, timer.unsafe = lambda: False, lambda p, o: ""
    timer.privileged = lambda user: f"{user} is in the group sudo"
    os.geteuid, timer.syslog.syslog = lambda: 0, lambda level, text: logged.append(text)
    try:
        with contextlib.redirect_stderr(err):
            why = timer.refusal(cfg)
            account.pw_uid = 0
            as_root = timer.refusal(cfg)
    finally:
        os.geteuid, timer.syslog.syslog = real
    want = "known gap: the server account can act as root, so deployed code could write an allow"
    check("a server account with sudo or a root group is warned about, printed and logged, and not refused", why == "" and want in err.getvalue() and len(logged) == 1 and want in logged[0] and "group sudo" in logged[0], (why, err.getvalue(), logged))
    check("…and one that is root itself is still refused", "must not be root" in as_root, as_root)


def main() -> int:
    os.umask(0o022)      # the files a case writes by hand are the gate's own: the timer refuses group-writable ones
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Api)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    root = _scratch.mkdtemp(prefix="deploy-timer-")
    try:
        scenarios(pathlib.Path(root), f"http://127.0.0.1:{server.server_address[1]}")
    finally:
        shutil.rmtree(root, ignore_errors=True)
        server.shutdown()
    print(f"{len(FAILED)} failed" if FAILED else "all passed")
    return 1 if FAILED else 0


if __name__ == "__main__":
    sys.exit(main())
