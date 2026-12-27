"""release_stage_scenario.py: a Queued for release row says the stage its release is in and the time in that stage (stackshot/core/release_stage.py, web/ui/releasing.py queued_stages, render_home's home_row).
Scratch store and state, a stubbed systemctl, fixture release logs in release.sh's words: no network, no systemd call, no live state.

  1  log      the stage at the end of a log and when it was entered; a log that does not say gives none; release.sh still says the lines the table reads
  1b events   the events are preferred to the log; the log stands in without them, or when it has moved on without them
  2  board    the items' stages (several releases of one item), and the rows of home, the Open items page and the all-boards read

    tests/run-suite release_stage        -> exit 0 / 1"""
import calendar, json, logging, os, pathlib, re, subprocess, sys, time

SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
sys.path.insert(0, SCR); sys.path.insert(0, STACK)
import _scratch, _instance

T = pathlib.Path(_scratch.mkdtemp(prefix="relstage-"))
toml = _instance.apply(pathlib.Path(STACK, "stackshot.example.toml").read_text(encoding="utf-8"))
toml, _n = re.subn(r'(?m)^session_links = "[^"]*"', 'session_links = ""', toml); assert _n == 1
for key, val in (("repo", str(T)), ("store", f"{T}/store"), ("markdown", f"{T}/board.md"), ("brain", f"{T}/brain"), ("state", f"{T}/state"), ("secrets", f"{T}/secrets"),
                 ("project_touch", f"{T}/touch"), ("rules", f"{T}/RULES.md")):
    toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
toml, _n = re.subn(r'(?m)^prefixes = .*$', 'prefixes = ["[work] "]', toml); assert _n == 1
(T / "stackshot.toml").write_text(toml, encoding="utf-8")
(T / "RULES.md").write_text("# rules\n", encoding="utf-8")
os.environ.update(STACKSHOT_CONFIG=f"{T}/stackshot.toml", STACKSHOT_AUTH="off", STACKSHOT_FLEET_DIR=f"{T}/fleet"); os.environ.pop("STACKSHOT_URL", None)
for d in ("store/a", "fleet/a", "state/site", "state/releases", "secrets", "touch", "brain/projects"): (T / d).mkdir(parents=True)
logging.disable(logging.INFO)

from stackshot.core import release_stage as rs

fails, ran = [], []


def check(name, cond, got=None):
    ran.append(name)
    if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:900]}" if got is not None else ""), flush=True)


NOW = float(int(time.time()))


def line(ago_min, words):
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(NOW - ago_min * 60)) + " " + words


def log(*lines):
    return "".join(f"{x}\n" for x in lines)


HEAD = "abc1234"
START = line(90, "release of PR #7 starts in /x/repo (acme/widget)")
TITLE = line(89, f"PR #7: fix the thing (head {HEAD})")
ENQ = line(60, f"enqueued: the merge queue accepted the head {HEAD}")
MERGED = line(40, "merged by the merge queue as def5678, 20 min after the enqueue")
NOTYET = line(40, "not deployed at the merge: the deploy waits for main's tests and goes out only on a commit whose run on main passed")
PASS = line(15, "main's tests pass at def5678 (run 1)")
LOCK = line(12, "deploy lock taken")
DONE = line(8, "done: def5678, restarted web")
LIVE = line(7, "live_check: https://x.test/healthz expects def5678")

# ---- 1. the log
B = [START, TITLE, line(80, "checks pass")]
Q = B + [ENQ, line(55, "in the merge queue (AWAITING_CHECKS position 1): 5 min since the enqueue, up to 90 min; reading it every 30 s")]
M = Q + [line(40, "deploy lock taken"), MERGED, NOTYET, line(30, "main's run 1 is running, on def5678 (10 min so far); waiting for it to finish")]
for name, lines, want in (
        ("the PR's tests, from the line that names the PR", B, ("pr_tests", 89)),
        ("the merge queue, from the enqueue, not from the queue's later lines", Q, ("queue", 60)),
        ("main's tests after the merge, from the merge; the lock taken to look at the live checkout is no deploy", M, ("main_tests", 40)),
        ("waiting to deploy, once main passed", M + [PASS], ("deploy_wait", 15)),
        ("deploying, from the lock that follows that wait", M + [PASS, LOCK], ("deploying", 12)),
        ("deployed", M + [PASS, LOCK, "  restarted web", DONE], ("deployed", 8)),
        ("the live check", M + [PASS, LOCK, DONE, LIVE], ("live_check", 7)),
        ("deployed again once the live check answered", M + [PASS, LOCK, DONE, LIVE, line(6, "live_check: PASS (https://x.test/healthz at def5678)")], ("deployed", 6)),
        ("the lock taken after the deploy to record the commit moves nothing back", M + [PASS, LOCK, DONE, line(5, "another release holds the deploy lock; waiting up to 30 min (1800 s)"), line(4, "deploy lock taken")], ("deployed", 8)),
        ("a release that resumes a merged PR is at main's tests", [START, line(89, "PR #7: fix the thing is merged already, as def5678: carrying on from the merge (the deploy gate, the deploy, main's run, the report)")], ("main_tests", 89)),
        ("an enqueue call that errored but went through is the merge queue", B + [line(61, "the enqueue call errored (timeout) but the PR is OPEN, in the merge queue (QUEUED position 1); carrying on")], ("queue", 61)),
        ("a regenerated head is back at the PR's tests", Q + [line(50, "removed from the merge queue: a conflict"), line(49, "merge queue: the PR conflicts with main; looking for a conflict in generated files alone"), line(45, "mergeable: after the regeneration GitHub says MERGEABLE (head 1111111)")], ("pr_tests", 45)),
        ("a group's merge queue", [line(30, "release of PRs #7 #8 starts in /x/repo (acme/widget): the merge queue (mode on) tests them as one group and merges it once"), line(29, "merge queue: PRs 7 8 handed over in one call (ok); waiting for each")], ("queue", 29)),
        ("a group's merge", [line(29, "merge queue: PRs 7 8 handed over in one call (ok); waiting for each"), line(9, "merged by the merge queue: #7 #8 at def5678 (main's tip def5678); deploying them once")], ("merged", 9)),
):
    got = rs.stage_of_log(log(*lines), NOW)
    check(f"log: {name}", got == rs.Stage(want[0], NOW - want[1] * 60), got)
for name, lines in (
        ("an empty log", []),
        ("a log whose entering line was cut off above the tail", Q[-1:]),
        ("a release that has said nothing of a stage yet", [START]),
        ("a new release of the PR forgets the last one's stage", M + [PASS, LOCK, DONE, START]),
        ("a removal from the merge queue", Q + [line(50, "removed from the merge queue: the merge group failed its required checks")]),
        ("a failure", Q + [line(50, "FAILED at merge queue: no")]),
        ("a failed run on main", M + [line(20, "main's run failed on def5678, which is live through a later release's deploy: rolling it back")]),
        ("a rollback that took this release out", M + [PASS, LOCK, DONE, line(3, "rolled back with #9's failure; it is merged but not live")]),
        ("a title that quotes release.sh", [START, line(89, "PR #7: done: now deploy lock taken")]),
):
    got = rs.stage_of_log(log(*lines), NOW)
    check(f"log: no stage for {name}", got is None, got)
check("log: a stamp ahead of this box's clock counts from now", rs.stage_of_log(log(line(-3, f"enqueued: the merge queue accepted the head {HEAD}")), NOW) == rs.Stage("queue", NOW))

sh = pathlib.Path(STACK, "release.sh").read_text(encoding="utf-8")
SAID = ('release of PR #$pr starts in ', 'release of PRs $names starts in ', 'removed from the merge queue: ', 'left the merge queue, ', 'the PR conflicts with main', 'FAILED at $1: ', "main's run failed on ",
        'the run on main for ', 'rolled back with #', 'rolled back to ', 'the deploy failed', 'is merged already, as ', 'shows merged now, as ', "carrying on from the merge (the deploy gate, the deploy, main's run, the report)",
        'PR #$pr: $title (head ${headsha:0:7})', 'mergeable: after the regeneration ', 'enqueued: the merge queue accepted ', 'merge queue: PRs ${addprs[*]} handed over ', 'errored ($err) but the PR is ',
        'merged by the merge queue: $(mn)', 'merged by the merge queue as ', 'by the plain merge call', 'not deployed at the merge: ', "main's tests pass at ", 'no workflow run on ', 'another release holds the deploy lock',
        'Waiting before the deploy', 'deploy lock taken', 'already live: ', 'done: $sha, ', 'live_check: PASS', 'live_check: HARD', 'live_check: SOFT', 'WARNING: live_check: ', 'live_check: $url expects ')
check("release.sh still says every line the stage table reads", all(s in sh for s in SAID), [s for s in SAID if s not in sh])

# ---- 1b. the events: preferred to the log, which stands in for a release that wrote none
def ev(ago_min, stage, event="x", sha="", detail=""):
    return json.dumps({"ts": line(ago_min, "").strip(), "stage": stage, "event": event, "sha": sha, "detail": detail}) + "\n"


E = ev(90, None, "start") + ev(60, "queue", "enqueued") + ev(40, "main_tests", "merged") + ev(30, None, "main_note")
for name, events, lines, want in (
        ("the events say it, whatever the log's words are", E, [START, line(40, "words no table knows")], ("main_tests", 40)),
        ("no event: the log, as before", "", M, ("main_tests", 40)),
        ("a line that does not read and a stage no table knows are passed over", "{half\n[1]\n" + ev(50, "flying") + E + '{"ts": "2026', [START], ("main_tests", 40)),
        ("nothing but unreadable lines: the log", "{half\n", M, ("main_tests", 40)),
        ("a log line far newer than every event (an engine without events took the PR): the log", ev(60, "queue", "enqueued"), M, ("main_tests", 40)),
        ("a log line written beside the last event leaves the events in charge", E, [START, line(30, "deploy lock taken"), PASS.replace(line(15, "")[:20], line(30, "")[:20])], ("main_tests", 40)),
        ("deploying only after deploy_wait, as in the log", E + ev(25, "deploying"), [START], ("main_tests", 40)),
        ("deploy_wait, then deploying, then deployed", E + ev(15, "deploy_wait") + ev(12, "deploying") + ev(8, "deployed") + ev(7, "deploy_wait"), [START], ("deployed", 8)),
):
    got = rs.stage_of(events, log(*lines), NOW)
    check(f"events: {name}", got is not None and (got.key, round((NOW - got.since) / 60)) == want, got)
try: got = rs.stage_of("[" * 100000 + "\n", log(*M), NOW)
except RecursionError as e: got = f"raised {type(e).__name__}"
check("events: a line nested too deep to read is passed over like any other that does not read", got is not None and got[0] == "main_tests", got)
got = rs.stage_of(ev(60, "queue", "enqueued"), log(ENQ, line(59.5, "FAILED at merge queue: no")), NOW)
check("events: a failure the log says and no event does clears the stage, however soon after the last event", got is None, got)
got = rs.stage_of(E + ev(20, "", "failed"), log(*M), NOW)
check("events: an event that clears the stage is not undone by the log", got is None, got)

# ---- 2. the board
(T / "store/next-id").write_text("100"); (T / "store/anchors.json").write_text("{}")
(T / "store/projects.json").write_text(json.dumps({"pages": {}}))


def item(i, nxt):
    (T / f"store/a/{i}.json").write_text(json.dumps({"id": str(i), "subject": f"[work] item {i}", "description": "- A thing", "status": "open", "updated": NOW - 5 * 3600, "state_updated": NOW - 5 * 3600,
                                                     "confirmed": NOW - 5 * 3600, "metadata": {"owner": "alpha-build", "next": nxt, "needs": []}}))


item(1, "alpha-build: release PR #11")
item(2, "alpha-build: release PR #12")
item(3, "alpha-build: release PR #11, then PR #12")
item(4, "alpha-build: release PR #13")
item(5, "alpha-build: release PR #11, then PR #13")
git = lambda *a: subprocess.run(["git", "-C", f"{T}/store", "-c", "user.name=t", "-c", "user.email=t@example.invalid", *a], check=True, capture_output=True)
git("init", "-q"); git("add", "-A"); git("commit", "-q", "-m", "fixture")
(T / "state/releases/pr-11.log").write_text(log(*M))                                                   # merged, main's tests, 40 min
(T / "state/releases/pr-12.log").write_text(log(*B))                                                   # not merged, the PR's tests, 89 min
(T / "state/releases/pr-13.log").write_text(log(line(1, "words no table knows")))                      # unknown

from stackshot.web.ui import releasing as rel
from stackshot.web.ui import render as r2

units = {11: 95, 12: 92, 13: 25}      # minutes since each release started


def systemctl(argv):
    if "show" in argv:
        return "\n".join(f"Id=stackshot-release-{n}.service\nActiveEnterTimestamp=@{int(NOW - m * 60)}\n" for n, m in units.items())
    return "".join(f"stackshot-release-{n}.service loaded active running x\n" for n in units)


rel._run = systemctl
rel._OWN[:] = ["acme/widget"]
board = r2.Board(str(T / "store"))
got = rel.queued_stages(board.scoped_urls(), board.rows)
got = {g: (s.key, round((NOW - s.since) / 60)) for g, s in got.items()}
check("board: each item's stage and minutes in it; of two releases the one least far along; unknown, or one unknown of two, keeps the release's start",
      got == {"a1": ("main_tests", 40), "a2": ("pr_tests", 89), "a3": ("pr_tests", 89), "a4": ("", 25), "a5": ("", 95)}, got)
WANT = {"a1": "merged, main tests 40m", "a2": "not merged, PR tests 1h", "a3": "not merged, PR tests 1h", "a4": "in the release queue for 25m", "a5": "in the release queue for 1h"}


def labels(h):
    return dict(re.findall(r'<span class="ir-id">(a\d+)</span>(?:(?!<li ).)*?<span class="tip ir-age"[^>]*data-l="age\.label\.release\w*"[^>]*>([^<]*)</span>', h, flags=re.S))


from stackshot.web import home_rows

check("board: home's rows say it", labels(board.html()) == WANT, labels(board.html()))
check("board: the Open items page's release tab says it", labels(board.open_html("release")) == WANT, labels(board.open_html("release")))
rows = json.dumps(home_rows.read("")).replace('\\"', '"')
check("board: the rows the all-boards page is drawn from say it", labels(rows) == WANT, labels(rows))

(T / "state/releases/pr-13.events.jsonl").write_text(ev(20, "queue", "enqueued", HEAD))       # its log says nothing a table knows; its events do
from stackshot.audit import busy_hold as bh
got = rel.queued_stages(board.scoped_urls(), board.rows)
check("board: an item's stage comes from the release's events", (got["a4"].key, round((NOW - got["a4"].since) / 60)) == ("queue", 20), got["a4"])
check("events: the file on this box is read; none for a PR that wrote none", '"queue"' in bh.release_events(13) and bh.release_events(12) == "", (bh.release_events(13), bh.release_events(12)))
said = bh._said(bh.release_events(13), "", NOW)
check("busy hold: the words of the stage, from the events alone", said != "" and said == bh._said(ev(20, "queue"), "", NOW), said)

print(f"{len(ran) - len(fails)}/{len(ran)} checks passed")
sys.exit(1 if fails else 0)
