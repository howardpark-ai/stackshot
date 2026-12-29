"""Scenario test for release.sh's live check after a release (THE LIVE CHECK in its header).

No network beyond a local stub server, no real gh, deploy or board: the block of release.sh between its `live check after a release` markers (and q_log, q_locked, read_good) is read out and run in a bash
beside stubs of say, tell, the config reader and the fleet client; tools/live_check.py is a stub that prints a set answer and exits a set code, except in the last section, which runs the real one against a
local server that reports the wrong commit.

The exit codes: 0 PASS is one log line (no report, no item, no pause); 1 HARD pauses the release queue (queue.paused, words kept when one stood), files one item with the failing lines, and the report names the
by-hand rollback; 2 SOFT files the item and reports, no pause; 64, 124 (timeout), 127, any other code, an exit code that does not match the last line, and an item the board refuses: a warning in the log and the
report, no pause, no item. A host with no public address, and a live checkout that no longer holds the deployed commit, skip the check with a warning in the report. The arguments the check gets.

    tests/run-suite release_livecheck        → exit 0 / 1"""
import http.server, json, os, pathlib, re, shutil, subprocess, sys, threading
import _scratch

STACK = pathlib.Path(__file__).resolve().parent.parent
fails, ran = [], []


def check(name, cond, got=None):
    ran.append(name)
    if not cond:
        fails.append(name)
        print(f"FAIL {name}" + (f": {str(got)[:900]}" if got is not None else ""))


ROOT = pathlib.Path(_scratch.mkdtemp(prefix="releasetest-livecheck-"))
SRC = (STACK / "release.sh").read_text()
BLOCK = re.search(r"^# --- the live check after a release \(begin.*?^# --- the live check after a release \(end\) ---$", SRC, re.S | re.M).group(0)
FUNCS = "\n".join(re.search(pat, SRC, re.S | re.M).group(0) for pat in (r"^q_log\(\) \{[^\n]*$", r"^q_locked\(\) \{.*?^\}$", r"^read_good\(\) \{.*?^\}$",
                                                                     r"^NEVER_ROLLBACK=[^\n]*$", r"^never_rollback\(\) \{.*?^\}$", r"^no_rollback_words\(\) \{[^\n]*$", r"^deploy_host_ok\(\) \{[^\n]*$", r"^request_by_hand\(\) \{.*?^\}$", r"^rollback_by_hand\(\) \{.*?^\}$", r"^stage_event\(\) \{.*?^\}$"))
GIT = {"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t", "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t", "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_SYSTEM": os.devnull}
ENV = {k: v for k, v in os.environ.items() if not k.startswith(("COVERAGE_", "RELEASE_", "STACKSHOT_"))}

CONFIG_STUB = '''import json, os, sys
v = json.loads(os.environ.get("RT_CFG", "{}")).get(sys.argv[2] if len(sys.argv) > 2 else "", "")
print(v)
'''
CLIENT_STUB = '''import os, sys
with open(os.environ["RT_DIR"] + "/client.log", "a") as f: f.write("\\0".join(sys.argv[1:]) + "\\n")
if os.environ.get("RT_ITEM_FAIL"): print("stackshot: 400 mover 'release' is not a background agent listed on the page", file=sys.stderr); sys.exit(1)
print("stackshot: item opened, number 41")
'''
LIVE_STUB = '''import os, sys, time
with open(os.environ["RT_DIR"] + "/live_args.log", "a") as f: f.write("\\0".join(sys.argv[1:]) + "\\n")
if os.environ.get("RT_LC_SLEEP"): time.sleep(float(os.environ["RT_LC_SLEEP"]))
print(os.environ.get("RT_LC_OUT", ""))
sys.exit(int(os.environ.get("RT_LC_RC", "0")))
'''
DRIVER = '''set -uo pipefail
D="$RT_DIR"; HERE="$RT_DIR/co"; cd "$HERE"
LOCK_FILE="$D/deploy.lock"; LOCK_WAIT=900; LAST_GOOD="$D/last-good"; LOGDIR="$D/releases"; QUEUE="$LOGDIR/queue"; REPORT_TO=projects/example
trace() { :; }
DEPLOY_REQUEST="${RT_REQUEST:-}"; DEPLOY_SSH="${RT_SSH:-}"; REQUEST_FLAG=--no-ask-password; REQUEST_UNIT=example-deploy.service; ROLLBACK_CMD=""; DEPLOY_ENV=()
OTHER="${RT_OTHER:-}"; ENGINE="${RT_ENGINE:-$D/co}"; LIVE_ENGINE="$D/engine"; REPO=example-owner/other; lc_passed="${RT_LC_PASSED:-0}"; lc_sha="${RT_LC_SHA:-}"
say() { echo "SAY $*"; }
tell() { printf '%s\\n' "$1" >> "$D/tell.log"; }
@FUNCS@
@BLOCK@
[ -z "${RT_QLOCK_BUSY:-}" ] || q_locked() { say "the queue lock $QUEUE.lock was not free for 30 s"; return 3; }   # the lock held by someone else: q_locked's own 30 s wait is not waited for
"$@"
'''


UV_STUB = """#!/bin/bash
printf '%s\\n' "$*" >> "$RT_DIR/uv.log"
[ -z "${RT_UV_FAIL:-}" ] || { echo "stackshot: 400 Refused: no" >&2; exit 1; }
echo "stackshot: PR #7: wrote the live line"
"""


def world(name, cfg=None, live="stub"):
    """a folder: a git checkout with one commit (and a second), the stubs, and the config the stubs read"""
    d = ROOT / name
    co = d / "co"
    (co / "stackshot/core").mkdir(parents=True)
    (co / "stackshot/fleet").mkdir(parents=True)
    (co / "tools").mkdir()
    (d / "releases").mkdir()
    (co / "stackshot/core/config.py").write_text(CONFIG_STUB)
    (co / "stackshot/fleet/client.py").write_text(CLIENT_STUB)
    (co / "tools/live_check.py").write_text(LIVE_STUB if live == "stub" else (STACK / "tools/live_check.py").read_text())
    if live != "stub":      # the real check reads its rule from its own checkout (stackshot/tools/unit_freshness.py) and asks deploy.sh what restarts
        (co / "stackshot/tools").mkdir(); (co / "units").mkdir(exist_ok=True)
        for rel in ("stackshot/__init__.py", "stackshot/tools/__init__.py", "stackshot/tools/unit_freshness.py", "deploy.sh", "units/restart-map.toml"):
            (co / rel).write_text((STACK / rel).read_text())
    (d / "bin").mkdir()
    (d / "bin/uv").write_text(UV_STUB)
    (d / "bin/uv").chmod(0o755)
    (d / "driver.sh").write_text(DRIVER.replace("@FUNCS@", FUNCS).replace("@BLOCK@", BLOCK))
    for a in (["init", "-q", "-b", "main"], ["commit", "-q", "--allow-empty", "-m", "one"], ["commit", "-q", "--allow-empty", "-m", "two"]):
        subprocess.run(["git", *a], cwd=co, env={**ENV, **GIT}, check=True, capture_output=True)
    d_cfg = {"instance.board_url": "https://board.stub.test", "auth.base_url": "https://auth.stub.test", "auth.ui_open": "false"}
    (d / "cfg.json").write_text(json.dumps({**d_cfg, **(cfg or {})}))
    return d


def git(d, *a):
    return subprocess.run(["git", *a], cwd=d / "co", env={**ENV, **GIT}, check=True, capture_output=True, text=True).stdout.strip()


def run(d, *call, **env):
    e = {**ENV, **GIT, "PATH": f"{d}/bin:{ENV.get('PATH', '')}", "RT_DIR": str(d), "RT_CFG": (d / "cfg.json").read_text(), "PYTHONDONTWRITEBYTECODE": "1", **{k: str(v) for k, v in env.items()}}
    r = subprocess.run(["bash", str(d / "driver.sh"), *call], env=e, capture_output=True, text=True, timeout=120)
    return r


def rd(d, rel):
    p = d / rel
    return p.read_text() if p.exists() else ""


def lines(text):
    return [l for l in text.splitlines() if l]


def act(d, rc, out, **env):
    head = git(d, "rev-parse", "HEAD")
    return run(d, "live_check_act", str(rc), out, "PR #7", head, "https://board.stub.test", "/log/pr-7.log", head, env.pop("back", ""), **env)


HARD_OUT = "FAIL HARD 1 health: /healthz?format=json reports running_commit aaaaaaa, not the release's bbbbbbb\nok   SOFT 2 home signed out: 302 to /ui/login?next=\nlive_check: HARD"
SOFT_OUT = "ok   HARD 1 health: ok\nFAIL SOFT 3 sign-in start: Location does not start with https://auth.stub.test/authorize\nlive_check: SOFT"
PAUSE = "releases/queue.paused"
ITEM = "client.log"

# ---------------------------------------------------------------- the exit codes
d = world("pass")
r = act(d, 0, "ok   HARD 1 health: ok\nlive_check: PASS")
check("exit 0: one log line with the result", lines(r.stdout) == [f"SAY live_check: PASS (https://board.stub.test at {git(d, 'rev-parse', '--short=7', 'HEAD')})"] and r.returncode == 0, (r.stdout, r.stderr))
check("exit 0: no report, no item, no pause", rd(d, "tell.log") == "" and rd(d, ITEM) == "" and not (d / PAUSE).exists(), (rd(d, "tell.log"), rd(d, ITEM)))

d = world("hard")
head = git(d, "rev-parse", "HEAD")
back = git(d, "rev-parse", "HEAD~1")
r = act(d, 1, HARD_OUT, back=back)
pause = rd(d, PAUSE)
check("exit 1: the release queue is paused with the words of the live check and how to resume", len(pause.splitlines()) == 1 and "live check HARD on https://board.stub.test after PR #7" in pause
      and "running_commit aaaaaaa" in pause and "nothing was rolled back" in pause and "./release.sh queue --resume" in pause, pause)
check("exit 1: only the queue pause is written (never the deploy lane's)", sorted(p.name for p in (d / "releases").iterdir()) == ["queue.lock", "queue.log", "queue.paused"], sorted(p.name for p in (d / "releases").iterdir()))
calls = [c.split("\0") for c in lines(rd(d, ITEM))]
check("exit 1: exactly one board item is asked for, through post item-open, with a marker, the failing line and the pause", len(calls) == 1 and calls[0][:2] == ["post", "item-open"] and calls[0][2].startswith("live_check:hard-")
      and "--project" in calls[0] and "projects/example" in calls[0] and "--sender" in calls[0] and any("running_commit aaaaaaa" in a for a in calls[0]) and any("queue --resume" in a for a in calls[0]), calls)
tells = lines(rd(d, "tell.log"))
check("exit 1: one report line: the failure, the pause, the by-hand rollback to the earlier commit, nothing rolled back",
      len(tells) == 1 and tells[0].startswith("[release] PR #7:") and "FAILED HARD" in tells[0] and "queue is paused" in tells[0] and "Nothing was rolled back" in tells[0]
      and f"DEPLOY_ROLLBACK=1 DEPLOY_TO={back} ./deploy.sh" in tells[0] and f"flock {d}/deploy.lock" in tells[0] and tells[0].endswith("· log /log/pr-7.log"), tells)
check("exit 1: no rollback is run (no deploy.sh anywhere, the checkout stays on its commit)", git(d, "rev-parse", "HEAD") == head and "deploy.sh" not in r.stdout.replace("./deploy.sh", ""), r.stdout)
step = calls[0][calls[0].index("--step") + 1] if calls and "--step" in calls[0] else ""
check("release.item_mover unset: no --mover is sent (the board takes it from the page) and the step is the words alone", "--mover" not in calls[0] and step == "look at the failing checks, fix the site or roll back by hand", calls)
dm = world("hard-mover", cfg={"release.item_mover": "example-builder"})
act(dm, 1, HARD_OUT)
c = rd(dm, ITEM).rstrip("\n").split("\0")
check("release.item_mover set: it is sent as --mover and starts the step", c[c.index("--mover") + 1] == "example-builder" and c[c.index("--step") + 1] == "example-builder: look at the failing checks, fix the site or roll back by hand", c)
first = pause
r2 = act(d, 1, HARD_OUT, back=back)
calls2 = [c.split("\0") for c in lines(rd(d, ITEM))]
check("exit 1 again while paused: the pause keeps its first words", rd(d, PAUSE) == first and "its pause stands" in rd(d, "releases/queue.log"), rd(d, PAUSE))
check("exit 1 again: the same failure carries the same marker, so the item route files no second item", len(calls2) == 2 and calls2[0][2] == calls2[1][2], calls2)
act(d, 1, HARD_OUT.replace("aaaaaaa", "ccccccc"), back=back)
check("a different failure has another marker", [c.split("\0")[2] for c in lines(rd(d, ITEM))][-1] != calls2[0][2])

d = world("hard-norecord")
r = act(d, 1, HARD_OUT)
t = lines(rd(d, "tell.log"))
check("exit 1 with no commit to go back to named and no record: the report says so instead of naming a commit", len(t) == 1 and "DEPLOY_TO=<the commit before" in t[0], t)
(d / "last-good").write_text(git(d, "rev-parse", "HEAD") + "\n")
d2 = d
act(d2, 1, HARD_OUT)
check("a record that is the deployed commit is not named as the way back", "DEPLOY_TO=<the commit before" in lines(rd(d2, "tell.log"))[-1], rd(d2, "tell.log"))
(d / "last-good").write_text(git(d, "rev-parse", "HEAD~1") + "\n")
act(d, 1, HARD_OUT)
check("a record that is an earlier commit is named", f"DEPLOY_TO={git(d, 'rev-parse', 'HEAD~1')} " in lines(rd(d, "tell.log"))[-1], rd(d, "tell.log"))
hangs = git(d, "rev-parse", "HEAD~1")
act(d, 1, HARD_OUT, RELEASE_NEVER_ROLLBACK=hangs)
t = lines(rd(d, "tell.log"))[-1]
check("a commit never to roll back to gets no by-hand command: the report says so and why", "DEPLOY_ROLLBACK=1" not in t and f"no rollback command for {hangs[:7]}: it is known to hang a board" in t, t)

REQ = {"RT_SSH": "deploy.stub.test", "RT_REQUEST": "on"}
d = world("hard-request")
back = git(d, "rev-parse", "HEAD~1")
act(d, 1, HARD_OUT, back=back, **REQ)
t = lines(rd(d, "tell.log"))[-1]
check("a deploy request configured: the by-hand rollback writes the request and starts the configured unit on the deploy host, with no deploy.sh here",
      f"python3 tools/deploy_unit.py write {back} {back}) && {{ ssh deploy.stub.test 'systemctl --no-ask-password start example-deploy.service'; " in t
      and "deploy.sh" not in t and "DEPLOY_ROLLBACK" not in t and t.endswith("· log /log/pr-7.log"), t)
act(d, 1, HARD_OUT, **REQ)
t = lines(rd(d, "tell.log"))[-1]
check("a deploy request configured and no commit to go back to: the same route, the commit left to be filled in",
      "python3 tools/deploy_unit.py write <the commit before" in t and "ssh deploy.stub.test " in t and "DEPLOY_ROLLBACK" not in t, t)
act(d, 1, HARD_OUT, back=back, RT_SSH="deploy.stub.test")
t = lines(rd(d, "tell.log"))[-1]
check("a deploy host without a deploy request: the by-hand command runs deploy.sh on that host", "by hand: ssh deploy.stub.test 'cd ~/stackshot" in t and f"DEPLOY_ROLLBACK=1 DEPLOY_TO={back} ./deploy.sh'" in t and "deploy_unit.py" not in t, t)

d = world("hard-held")
(d / PAUSE).write_text("PR #3 failed at main's tests after its merge, 2026-12-05T00:00:00Z\n")
act(d, 1, HARD_OUT)
check("exit 1 when main's failure paused the queue already: that pause stands, the item and the report still go", rd(d, PAUSE).startswith("PR #3 failed at main's tests") and len(lines(rd(d, ITEM))) == 1 and len(lines(rd(d, "tell.log"))) == 1)

d = world("hard-lockbusy")
r = act(d, 1, HARD_OUT, RT_QLOCK_BUSY=1)
t = lines(rd(d, "tell.log"))
calls = [c.split("\0") for c in lines(rd(d, ITEM))]
check("exit 1 with the queue lock busy: the log and the report say the pause could NOT be written, never that the queue is paused, and the release is not failed",
      r.returncode == 0 and not (d / PAUSE).exists() and "could NOT be written" in r.stdout and "paused by the live check" not in r.stdout and len(t) == 1 and "NOT paused" in t[0]
      and "queue is paused" not in t[0] and f"{d}/releases/queue.paused" in t[0] and "queue --pause" not in t[0], (r.stdout, t))
check("exit 1 with the queue lock busy: the item is still filed and does not say the queue is paused", len(calls) == 1 and any("NOT paused" in a for a in calls[0]) and not any("The release queue is paused" in a for a in calls[0]), calls)

d = world("hard-noitem")
r = act(d, 1, HARD_OUT, RT_ITEM_FAIL=1)
t = lines(rd(d, "tell.log"))
check("exit 1 with the item refused: still paused and reported, and the report and log say no item was filed", (d / PAUSE).exists() and len(t) == 1 and "board item was NOT filed" in t[0] and "WARNING: live check: the board item was not filed" in r.stdout, (t, r.stdout))

d = world("soft")
r = act(d, 2, SOFT_OUT)
calls = [c.split("\0") for c in lines(rd(d, ITEM))]
t = lines(rd(d, "tell.log"))
check("exit 2: one item and one report line, no pause", len(calls) == 1 and calls[0][2].startswith("live_check:soft-") and len(t) == 1 and "soft failure" in t[0] and "not paused" in t[0] and not (d / PAUSE).exists(), (calls, t))
check("exit 2: the report names no rollback and the item does not say the queue is paused", "roll back" not in t[0] and not any("queue --resume" in a for a in calls[0]), (t, calls))

for rc, out, word in ((64, "live_check: the following arguments are required: --url", "usage error"), (3, "Traceback (most recent call last):\nboom", "exit 3"), (124, "", "timed out"), (127, "python3: can't open file", "cannot be run"),
                      (0, "something else", "exit 0, last line"), (1, "live_check: SOFT", "exit 1, last line"), (2, "", "exit 2, last line")):
    d = world(f"warn-{rc}-{len(ran)}")
    r = act(d, rc, out)
    t = lines(rd(d, "tell.log"))
    check(f"exit {rc} ({word}): a warning in the log and the report, no pause, no item", len(t) == 1 and "WARNING" in t[0] and word in t[0] and "WARNING: live_check: not done" in r.stdout and not (d / PAUSE).exists() and rd(d, ITEM) == "", (t, r.stdout))

# ---------------------------------------------------------------- live_check_after: the call and its skips
d = world("after", cfg={"auth.ui_open": "true"})
head = git(d, "rev-parse", "HEAD")
r = run(d, "live_check_after", "PR #7", head, "/log/pr-7.log", "", RT_LC_OUT="live_check: PASS", RT_LC_RC=0)
args = rd(d, "live_args.log").rstrip("\n").split("\0")
check("the check is run once with the public address, the live commit, the checkout, the sign-in host, --ui-open and the retry window",
      args[:4] == ["--url", "https://board.stub.test", "--expect-sha", head] and args[4] == "--repo" and pathlib.Path(args[5]).samefile(d / "co") and args[6:8] == ["--retry-seconds", "90"], args)
check("the check's arguments carry --auth-base and --ui-open from the config", args[8:] == ["--auth-base", "https://auth.stub.test", "--ui-open"], args)
check("a pass through live_check_after is one log line saying what is expected and one saying PASS", [l.split(" (")[0] for l in lines(r.stdout)] == [f"SAY live_check: https://board.stub.test expects {head[:7]}", "SAY live_check: PASS"] and rd(d, "tell.log") == "", r.stdout)

d = world("after-closed", cfg={"auth.ui_open": "false", "auth.base_url": ""})
head = git(d, "rev-parse", "HEAD")
run(d, "live_check_after", "PR #7", head, "/log/pr-7.log", "", RT_LC_OUT="live_check: PASS", RT_LC_RC=0)
args = rd(d, "live_args.log").rstrip("\n").split("\0")
check("with no [auth] base_url and ui_open off, neither option is passed", args[:4] == ["--url", "https://board.stub.test", "--expect-sha", head] and args[6:] == ["--retry-seconds", "90"], args)

d = world("after-prefix", cfg={"instance.board_url": "https://board.stub.test:8443/prefix/"})
head = git(d, "rev-parse", "HEAD")
r = run(d, "live_check_after", "PR #7", head, "/log/pr-7.log", "", RT_LC_OUT="live_check: PASS", RT_LC_RC=0)
args = rd(d, "live_args.log").rstrip("\n").split("\0")
check("a board_url with a path prefix, a trailing slash and a port: --url is scheme://host:port only, and the log line names that address", args[:2] == ["--url", "https://board.stub.test:8443"] and f"SAY live_check: https://board.stub.test:8443 expects {head[:7]}" in r.stdout, (args, r.stdout))

d_origin = world("origin")
for url, want in (("https://board.stub.test/prefix", "https://board.stub.test"), ("https://h.test/", "https://h.test"), ("https://h.test", "https://h.test"), ("http://127.0.0.1:8080/prefix/", "http://127.0.0.1:8080"),
                  ("https://h.test:8443/a/b?x=1#f", "https://h.test:8443"), ("https://user:pw@h.test/prefix", "https://h.test"), ("http://[::1]:9000/prefix", "http://[::1]:9000"), ("http://[::1]/", "http://[::1]"),
                  ("", ""), ("h.test/prefix", ""), ("ftp://h.test/", ""), ("https://h.test:notaport/", "")):
    r = run(d_origin, "lc_origin", url)
    check(f"the check's address is the host root: {url!r} -> {want!r}", r.stdout.strip() == want and r.returncode == 0, (r.stdout, r.stderr))

for nm, url in (("empty", ""), ("placeholder", "https://stackshot.example.com"), ("placeholder-prefix", "https://example.org/board"), ("placeholder-port-prefix", "http://user@example.net:8080/board")):
    d = world(f"nourl-{nm}", cfg={"instance.board_url": url})
    head = git(d, "rev-parse", "HEAD")
    r = run(d, "live_check_after", "PR #7", head, "/log/pr-7.log", "")
    t = lines(rd(d, "tell.log"))
    check(f"no public address ({nm}): the check is skipped, with a log line and a warning in the report, no failure, no pause", r.returncode == 0 and "WARNING: live_check: skipped" in r.stdout and len(t) == 1 and "WARNING the live check was skipped" in t[0]
          and rd(d, "live_args.log") == "" and not (d / PAUSE).exists() and rd(d, ITEM) == "", (r.stdout, t))

d = world("moved")
head = git(d, "rev-parse", "HEAD")
git(d, "reset", "-q", "--hard", "HEAD~1")
r = run(d, "live_check_after", "PR #7", head, "/log/pr-7.log", "")
check("a live checkout that no longer holds the deployed commit: skipped with a warning, nothing run", rd(d, "live_args.log") == "" and "no longer contains" in r.stdout and len(lines(rd(d, "tell.log"))) == 1 and not (d / PAUSE).exists(), r.stdout)

d = world("ahead")
old = git(d, "rev-parse", "HEAD~1")
head = git(d, "rev-parse", "HEAD")
run(d, "live_check_after", "PR #7", old, "/log/pr-7.log", "", RT_LC_OUT="live_check: PASS")
check("a later release deployed past this one: what must answer is the checkout's tip", rd(d, "live_args.log").split("\0")[3] == head, rd(d, "live_args.log"))

d = world("timeout")
head = git(d, "rev-parse", "HEAD")
r = run(d, "live_check_after", "PR #7", head, "/log/pr-7.log", "", RT_LC_SLEEP=20, RT_LC_RC=0, RT_LC_OUT="live_check: PASS", RELEASE_LIVE_CHECK_TIMEOUT=1)
t = lines(rd(d, "tell.log"))
check("a check past its time limit is stopped: a warning in the log and the report, no pause, no item", len(t) == 1 and "timed out after 1s" in t[0] and "WARNING" in t[0] and not (d / PAUSE).exists() and rd(d, ITEM) == "", (t, r.stdout, r.stderr))

d = world("nocheck")
(d / "co/tools/live_check.py").unlink()
head = git(d, "rev-parse", "HEAD")
r = run(d, "live_check_after", "PR #7", head, "/log/pr-7.log", "")
t = lines(rd(d, "tell.log"))
check("a checkout without tools/live_check.py: the check cannot run, a warning, no pause", r.returncode == 0 and len(t) == 1 and "WARNING" in t[0] and not (d / PAUSE).exists() and rd(d, ITEM) == "", (r.stdout, t))

# ---------------------------------------------------------------- a staged hard failure: the real check against a local server on the wrong commit
class Site(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a): pass

    def do_GET(self):
        if self.path.split("?")[0] == "/healthz":
            body = json.dumps({"status": "ok", "running_commit": "0" * 40}).encode() if "format=json" in self.path else b"ok"
            self.send_response(200); self.send_header("Content-Type", "application/json" if "format=json" in self.path else "text/plain")
        else:
            body = b"gone"; self.send_response(404); self.send_header("Content-Type", "text/plain")
        self.send_header("Content-Length", str(len(body))); self.end_headers(); self.wfile.write(body)


srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Site)
threading.Thread(target=srv.serve_forever, daemon=True).start()
try:
    d = world("staged", cfg={"instance.board_url": f"http://127.0.0.1:{srv.server_address[1]}", "auth.base_url": "", "auth.ui_open": "true"}, live="real")
    head = git(d, "rev-parse", "HEAD")
    r = run(d, "live_check_after", "PR #7", head, "/log/pr-7.log", git(d, "rev-parse", "HEAD~1"), RELEASE_LIVE_CHECK_RETRY=0)
    t = lines(rd(d, "tell.log"))
    calls = [c.split("\0") for c in lines(rd(d, ITEM))]
    check("staged: the real check on a wrong commit is HARD: paused, one item, one report line with the rollback", "live_check: HARD" in r.stdout and (d / PAUSE).exists() and len(calls) == 1 and len(t) == 1
          and "DEPLOY_ROLLBACK=1" in t[0] and "running_commit" in rd(d, PAUSE), (r.stdout, t, calls))
    if "--show" in sys.argv:
        print("--- log\n" + r.stdout + "--- queue.paused\n" + rd(d, PAUSE) + "--- item call (client.py args)\n" + "\n".join(" | ".join(c) for c in calls) + "\n--- report line\n" + "\n".join(t) + "\n---")
finally:
    srv.shutdown(); srv.server_close()

# ---------------------------------------------------------------- a board_url with a path prefix: the real check against a site that is healthy at its root and answers a sign-in redirect under /prefix
SEEN, SHA = [], [""]
TYPES = {".svg": "image/svg+xml", ".webmanifest": "application/manifest+json", ".png": "image/png", ".woff2": "font/woff2", ".txt": "text/plain"}


class PrefixedSite(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a): pass

    def do_GET(self):
        path = self.path.split("?")[0]
        SEEN.append(self.path)
        loc = None
        if path == "/prefix" or path.startswith("/prefix/"):
            status, ctype, body, loc = 302, "text/plain", b"", "/ui/login?next=" + path
        elif path == "/healthz":
            status, ctype = 200, "text/plain"
            body = b"ok"
            if "format=json" in self.path: ctype, body = "application/json", json.dumps({"status": "ok", "running_commit": SHA[0]}).encode()
        elif path == "/":
            status, ctype, body = 200, "text/html", b"<html></html>"
        elif path == "/ui/login":
            status, ctype, body, loc = 302, "text/plain", b"", "/"
        elif path == "/boards":
            status, ctype, body = 404, "text/plain", b"none"
        elif os.path.splitext(path)[1] in TYPES:
            status, ctype, body = 200, TYPES[os.path.splitext(path)[1]], b"x"
        else:
            status, ctype, body = 404, "text/plain", b"gone"
        self.send_response(status); self.send_header("Content-Type", ctype)
        if loc: self.send_header("Location", loc)
        self.send_header("Content-Length", str(len(body))); self.end_headers(); self.wfile.write(body)


srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), PrefixedSite)
threading.Thread(target=srv.serve_forever, daemon=True).start()
try:
    port = srv.server_address[1]
    d = world("prefixed", cfg={"instance.board_url": f"http://127.0.0.1:{port}/prefix/", "auth.base_url": "", "auth.ui_open": "true"}, live="real")
    SHA[0] = head = git(d, "rev-parse", "HEAD")
    r = run(d, "live_check_after", "PR #7", head, "/log/pr-7.log", "", RELEASE_LIVE_CHECK_RETRY=0)
    check("a board_url with a path prefix: the check passes against the host root", "live_check: PASS" in r.stdout and "HARD" not in r.stdout and not (d / PAUSE).exists() and rd(d, "tell.log") == "" and rd(d, ITEM) == "", (r.stdout, r.stderr))
    check("a board_url with a path prefix: the check asked the host root only, nothing under /prefix", len(SEEN) > 5 and not any(p.startswith("/prefix") for p in SEEN) and "/healthz" in SEEN, SEEN)
finally:
    srv.shutdown(); srv.server_close()

# ---------------------------------------------------------------- a release that restarts nothing: the server still runs an older commit, and the real check judges it by what deploy.sh restarts
def add_commit(d, files):
    for rel, text in files.items():
        f = d / "co" / rel; f.parent.mkdir(parents=True, exist_ok=True); f.write_text(text)
    git(d, "add", *files); git(d, "commit", "-q", "-m", "c " + ",".join(files))
    return git(d, "rev-parse", "HEAD")


srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), PrefixedSite)
threading.Thread(target=srv.serve_forever, daemon=True).start()
try:
    cfg = {"instance.board_url": f"http://127.0.0.1:{srv.server_address[1]}", "auth.base_url": "", "auth.ui_open": "true"}
    for name, files, running_is_old, hard in (("docs", {"docs/a.md": "x", "tests/t.py": "y"}, True, False), ("unit", {"units/stackshot.service.in": "[Service]"}, True, True), ("equal", {"docs/a.md": "x"}, False, False)):
        d = world(f"restartfree-{name}", cfg=cfg, live="real")
        old = git(d, "rev-parse", "HEAD")
        head = add_commit(d, files)
        SHA[0] = old if running_is_old else head
        r = run(d, "live_check_after", "PR #7", head, "/log/pr-7.log", old, RELEASE_LIVE_CHECK_RETRY=0)
        if hard:
            check(f"restart-free scenario {name}: the server is on an older commit and a restarting file differs: HARD, queue paused", "live_check: HARD" in r.stdout and (d / PAUSE).exists(), (r.stdout, r.stderr))
        else:
            check(f"restart-free scenario {name}: no pause, no item, no report line, one PASS line", "live_check: PASS" in r.stdout and "HARD" not in r.stdout and not (d / PAUSE).exists() and rd(d, ITEM) == "" and rd(d, "tell.log") == "", (r.stdout, r.stderr))
    d = world("restartfree-ahead", cfg=cfg, live="real")
    old = git(d, "rev-parse", "HEAD")
    SHA[0] = add_commit(d, {"units/stackshot.service.in": "[Service]"})      # the server runs a newer commit than the checkout's tip (the tip is then reset back to the older one)
    git(d, "reset", "-q", "--hard", old)
    r = run(d, "live_check_after", "PR #7", old, "/log/pr-7.log", "", RELEASE_LIVE_CHECK_RETRY=0)
    check("restart-free scenario ahead: the server runs a commit after the checkout's tip, no pause", "live_check: PASS" in r.stdout and not (d / PAUSE).exists(), (r.stdout, r.stderr))
    d = world("restartfree-nogit", cfg=cfg, live="real")
    old = git(d, "rev-parse", "HEAD"); head = add_commit(d, {"docs/a.md": "x"}); SHA[0] = old
    (d / "co/deploy.sh").write_text("#!/usr/bin/env bash\nexit 3\n")
    r = run(d, "live_check_after", "PR #7", head, "/log/pr-7.log", old, RELEASE_LIVE_CHECK_RETRY=0)
    check("restart-free scenario, deploy.sh cannot answer: HARD, queue paused, the line says why", "live_check: HARD" in r.stdout and (d / PAUSE).exists() and "deploy.sh" in rd(d, PAUSE) and "restarts-for" in rd(d, PAUSE), (r.stdout, rd(d, PAUSE)))
finally:
    srv.shutdown(); srv.server_close()

# ---------------------------------------------------------------- the call sites: each release route calls live_check_after once after its `released` step and once after `main_green post`; rollback() and the not-live path call none
# (tests/_release_harness.py sets RELEASE_LIVE_CHECK=off, so no release scenario runs these four lines)
def body(name):
    return re.search(rf"^{name}\(\) \{{.*?^\}}$", SRC, re.S | re.M).group(0).splitlines()


def calls_in(ls):
    return [i for i, l in enumerate(ls) if re.search(r"(^\s*|[;{]\s*)live_check_after ", l.split("   #")[0])]


def line_no(ls, pat, start=0):
    return next((i for i in range(start, len(ls)) if re.search(pat, ls[i])), -1)


for fn, rel, lab in (("run_group", r'released "\$m" "\$M"', "group"), ("run", r'released "\$pr" "\$\{mergeoid:-\$verified\}"', "single")):
    ls = body(fn)
    c = calls_in(ls)
    mg = line_no(ls, r"if main_green post ")
    check(f"{lab} route: exactly two live_check_after calls", len(c) == 2, [ls[i][:90] for i in c])
    if len(c) == 2:
        check(f"{lab} route: the first (a release deployed after main's tests) is on the line that runs `released`, after it", re.search(rel + r".*live_check_after ", ls[c[0]]) is not None and "fast" in ls[c[0]], ls[c[0]][:200])
        rel2 = line_no(ls, r'released "\$(m|pr)" "\$(M|verified)"', mg)
        check(f"{lab} route: the second is after `main_green post` and its `released` step, in the passing branch and not in the not-live branch",
              0 < mg < rel2 < c[1] and ls[c[1]].strip().startswith("live_check_after ") and line_no(ls, r'if \[ -n "\$mg_notlive" \]', mg) < c[1], (mg, rel2, c))
        nl = line_no(ls, r'if \[ -n "\$mg_notlive" \]', mg)
        end = line_no(ls, r"^\s{8}fi\s*$", nl)
        check(f"{lab} route: the not-live branch calls none", nl > 0 and end > nl and not [i for i in c if nl <= i <= end], (nl, end, c))
check("rollback() calls none", not calls_in(body("rollback")))
check("only the two routes call live_check_after (four calls outside its own block)", len([l for l in SRC.splitlines() if re.search(r"(^\s*|[;{]\s*)live_check_after ", l.split("   #")[0]) and not l.startswith("live_check_after")]) == 4)

# ---------------------------------------------------------------- live_line: the call that writes a pull request's live line
MERGE = "a" * 40


def uv_calls(d):
    return lines(rd(d, "uv.log"))


d = world("live-line-own-pass")
head = git(d, "rev-parse", "HEAD")
r = run(d, "live_line", "7", MERGE, RT_LC_PASSED=1, RT_LC_SHA=head)
check("live_line, this repository, live check passed: one `released --checked <the checked commit>` call", r.returncode == 0 and len(uv_calls(d)) == 1 and uv_calls(d)[0].endswith(f"released --pr https://github.com/example-owner/other/pull/7 --sha {MERGE} --checked {head}") and "live line of PR #7" in r.stdout, (r.stdout, uv_calls(d)))
d = world("live-line-own-nopass")
r = run(d, "live_line", "7", MERGE)
check("live_line, this repository, no live check that passed: no call", r.returncode == 0 and not uv_calls(d) and "live line" not in r.stdout, (r.stdout, uv_calls(d)))
d = world("live-line-other")
head = git(d, "rev-parse", "HEAD")
r = run(d, "live_line", "7", MERGE, RT_OTHER=1, RT_ENGINE=f"{d}/engine")
check("live_line, another repository (--repo, no live check), after its deploy: one `released --checked <the checkout's HEAD>` call through the engine's client",
      r.returncode == 0 and len(uv_calls(d)) == 1 and uv_calls(d)[0].endswith(f"{d}/engine/stackshot/fleet/client.py released --pr https://github.com/example-owner/other/pull/7 --sha {MERGE} --checked {head}") and "live line of PR #7" in r.stdout, (r.stdout, uv_calls(d)))
d = world("live-line-other-fail")
r = run(d, "live_line", "7", MERGE, RT_OTHER=1, RT_UV_FAIL=1)
check("live_line, another repository, the server refuses: a log line, the release is not failed", r.returncode == 0 and "the live line of PR #7 was not written" in r.stdout, (r.returncode, r.stdout))
d = world("live-line-other-nohead")
shutil.rmtree(d / "co/.git")
r = run(d, "live_line", "7", MERGE, RT_OTHER=1)
check("live_line, another repository, a checkout with no readable HEAD: no call", r.returncode == 0 and not uv_calls(d), (r.stdout, uv_calls(d)))
live_calls = [l for l in SRC.splitlines() if re.search(r'\blive_line "', l.split("   #")[0]) and not l.startswith("live_line")]
check("every live_line call follows a live_check_after call on its line, in the group and the single route (four calls: each after the deploy went through)", len(live_calls) == 4 and all(l.index("live_check_after ") < l.index("live_line ") for l in live_calls), live_calls)

print(f"{len(ran) - len(fails)}/{len(ran)} passed" + (f" — FAILED: {', '.join(fails)}" if fails else ""))
sys.exit(1 if fails else 0)
