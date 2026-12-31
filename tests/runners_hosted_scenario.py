"""Scenario test for the GitHub-hosted row of the CI runners page (web/hosted.py, web/ui/hosted.py) — a fake GitHub, a fixed clock; no network, no ssh, no live store.

Covers: the hosted jobs running (the pull request linked, the job's own name with its shard, how long it has run) and queued (how long each has waited) in one machines-table row per account, a self-hosted job left out;
"N of limit" from the account's plan (the count over every listed repo of the owner), the limit "not readable" when the plan cannot be read, [runners] hosted_plan naming it; the month's
minutes, free for a public repository and against the plan's included minutes for a private one, "not readable" quietly when the billing read is refused; one dropped call asked once more (a
refusal is not); a part that fails keeps its last good answer with when it is from, and the page stays up when every call fails; a job that finished leaves the list although its run's updated_at did
not move; two accounts get a row each; a restarting runner's time offline is said from the catalog; only GET paths of the page's own reader are used; the "?" is click-only (no hover, no focus open) and says the plan, the limit and what happens past the included minutes;
the page and /runners.json over HTTP in-process, on the standby copy (read-only) too, with no button and no write call; nothing is read while hosted.LIVE is off or [runners] hosted is false.

    tests/run-suite runners_hosted         → exit 0 / 1"""
import datetime as dt, json, os, re, sys, pathlib, logging, time
SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _page_files, _scratch, _instance, _env
tmp = _scratch.mkdtemp(prefix="runnershosted-"); T = pathlib.Path(tmp)
toml = _instance.apply(pathlib.Path(STACK, "stackshot.example.toml").read_text(encoding="utf-8"))
for key, val in (("fleet_names", f"{tmp}/session-names.tsv"), ("mode_file", f"{tmp}/ci/mode"), ("hold_file", f"{tmp}/ci/hold"), ("gate_file", f"{tmp}/ci/halted")):
    toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
toml, n = re.subn(r'(?m)^repos = \[\]', 'repos = ["salamander", "stackshot"]', toml); assert n == 1
_env.write(tmp, toml, rulebook=False)
for d in ("store/a", "fleet/a", "brain/projects", "ci"): (T / d).mkdir(parents=True)
(T / "fleet/a/sessions.json").write_text("{}"); (T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "testbox", "claude": "1.0.0"}))
(T / "store/projects.json").write_text(json.dumps({"pages": {}})); (T / "store/anchors.json").write_text("{}"); (T / "store/next-id").write_text("1")
sys.path.insert(0, STACK); logging.disable(logging.INFO)
fails = []; ran = []
def check(name, cond, got=None):
    ran.append(name); print(("ok   " if cond else "FAIL ") + name + ("" if cond or got is None else f": {str(got)[:900]}"))
    if not cond: fails.append(name)

from stackshot.web import runners as R, hosted as H
from stackshot.web.ui import runners as R2, hosted as H2, explain as XP
from stackshot.web.runners import RunnersError
from stackshot.web import i18n as _i18n

T0 = dt.datetime(2026, 6, 15, 8, 0, tzinfo=dt.timezone.utc).timestamp(); CLOCK = [T0]   # noon in Asia/Dubai: the page adds the date to "as of HH:MM" once the clock has crossed midnight
_env.clock(lambda: CLOCK[0], "runners")
def iso(t): return dt.datetime.fromtimestamp(t, dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
R._cfg.CFG.setdefault("runners", {})["switch"] = False       # no CI switch in this setup: no ssh, no files

# ---- a fake GitHub: stackshot is public, salamander private, both owned by one organization on the free plan
PRIVATE = {"stackshot": False, "salamander": True}
PLAN = {"name": "free"}                      # what GET /orgs/<owner> says; None = 403
USED = {"stackshot": 98813.0, "salamander": 1234.0}
BILLING = [True]                             # False: the billing read is refused (403)
RUNNING = {"stackshot": [{"id": 1, "updated_at": "u1", "head_branch": "feat", "event": "pull_request", "name": "ci", "html_url": "https://github.com/example-owner/stackshot/actions/runs/1",
                           "pull_requests": [{"number": 1455}], "run_started_at": iso(T0 - 600)}], "salamander": []}
QUEUED = {"stackshot": [{"id": 2, "updated_at": "u2", "head_branch": "gh-readonly-queue/main/pr-1460-" + "a" * 40, "event": "merge_group", "name": "ci", "pull_requests": [],
                          "html_url": "https://github.com/example-owner/stackshot/actions/runs/2"}], "salamander": []}
JOBS = {1: [{"id": 11, "name": "web-shard 7 of 8", "status": "in_progress", "labels": ["ubuntu-latest"], "runner_name": "GitHub Actions 5", "started_at": iso(T0 - 240), "created_at": iso(T0 - 300)},
            {"id": 12, "name": "web-shard 8 of 8", "status": "in_progress", "labels": ["ubuntu-latest"], "runner_name": "GitHub Actions 6", "started_at": iso(T0 - 90), "created_at": iso(T0 - 300)},
            {"id": 13, "name": "local-only", "status": "in_progress", "labels": ["self-hosted", "heavy"], "runner_name": "box-a-stackshot", "started_at": iso(T0 - 100), "created_at": iso(T0 - 300)},
            {"id": 14, "name": "lint", "status": "completed", "labels": ["ubuntu-latest"], "runner_name": "GitHub Actions 7", "started_at": iso(T0 - 500), "created_at": iso(T0 - 520)}],
        2: [{"id": 21, "name": "unit", "status": "queued", "labels": ["ubuntu-latest"], "runner_name": "", "started_at": iso(T0 - 125), "created_at": iso(T0 - 125)},
            {"id": 22, "name": "heavy-local", "status": "queued", "labels": ["self-hosted", "heavy"], "runner_name": "", "created_at": iso(T0 - 125)}]}
CALLS = []; FAIL = {}                         # FAIL: a path fragment → the exception to raise once (a list of them: one per call)
def fake_get(path, timeout=8):
    CALLS.append(path)
    for frag, errs in list(FAIL.items()):
        if frag in path and errs:
            raise errs.pop(0)
    m = re.fullmatch(r"/repos/example-owner/(\w+)", path)
    if m: return {"name": m[1], "private": PRIVATE[m[1]], "owner": {"login": "example-owner", "type": "Organization"}}
    if path == "/orgs/example-owner":
        if PLAN is None: raise RunnersError("GitHub answered 403 for /orgs/example-owner", 403)
        return {"plan": dict(PLAN)}
    m = re.fullmatch(r"/organizations/example-owner/settings/billing/usage/summary\?repository=example-owner/(\w+)", path)
    if m:
        if not BILLING[0]: raise RunnersError("GitHub answered 403 for /organizations/example-owner/settings/billing/usage/summary", 403)
        return {"usageItems": [{"product": "Actions", "sku": "actions_linux", "grossQuantity": USED[m[1]], "unitType": "minutes"}, {"product": "Actions", "sku": "actions_storage", "grossQuantity": 3.0, "unitType": "gigabyte-hours"}]}
    m = re.fullmatch(r"/repos/example-owner/(\w+)/actions/runs\?status=(in_progress|queued)&per_page=\d+", path)
    if m: return {"workflow_runs": (RUNNING if m[2] == "in_progress" else QUEUED)[m[1]]}
    m = re.fullmatch(r"/repos/example-owner/(\w+)/actions/runs/(\d+)/jobs\?filter=latest&per_page=100", path)
    if m: return {"jobs": JOBS[int(m[2])]}
    m = re.fullmatch(r"/repos/example-owner/(\w+)/actions/runners\?per_page=100&page=1", path)
    if m: return {"total_count": 1, "runners": [{"id": 5, "name": "box-a-" + m[1], "status": "online", "busy": False, "labels": [{"name": x} for x in ("self-hosted", "Linux", "box-a", "pool")]}]}
    raise AssertionError("unexpected GitHub path " + path)
R._get = fake_get

def fresh():
    H.reset(); CALLS.clear(); FAIL.clear(); CLOCK[0] = T0; BILLING[0] = True
    globals()["PLAN"] = {"name": "free"}
    R._cfg.CFG["runners"].pop("hosted_plan", None); R._cfg.CFG["runners"].pop("hosted", None)
def html_of(view, now=None):                     # the drawn text without the wrappers the page counts ages in
    return re.sub(r'<span class="since" data-since="\d+">([^<]*)</span>', r"\1", H2.hosted_rows({"hosted": view}, T0 if now is None else now))
def block(html, repo):                           # what the row says of one repo: its minutes line, its jobs and its quiet lines
    return "".join(re.findall(rf'<div>{repo}: .*?</div>|<li class="rn rhj [^>]*>(?:(?!</li>).)*?>{repo} · .*?</li>|<p class="sub rhnote" role="status">{repo}: .*?</p>', html, re.S))
def text(s): return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", s)).strip()

# ---- 1. running, queued, the limit, the minutes
fresh(); v = H.refresh(); h = html_of(v); s, p = block(h, "stackshot"), block(h, "salamander")
check("the running hosted jobs: the PR linked, the job's own name with its shard, the minutes running",
      'href="https://github.com/example-owner/stackshot/pull/1455"' in s and "stackshot · PR 1455" in s and all(w in text(s) for w in ("web-shard 7 of 8 Running stackshot · PR 1455 · 4m", "web-shard 8 of 8 Running stackshot · PR 1455 · 1m")), s)
check("…the longest-running first; a completed job and a self-hosted job are left out", s.index("web-shard 7 of 8") < s.index("web-shard 8 of 8") and "local-only" not in s and "lint" not in s and "heavy-local" not in s, s)
check("queued hosted jobs are a count with the longest wait, not rows", "1 waiting · longest 2m" in text(h) and "1460" not in h and "Queued" not in h, text(h))
check("N of limit: the free plan's 20, over the running jobs of the owner's listed repos (2 of 20)", h.count("2 of 20 hosted jobs running") == 1 and h.count('<tr class="rhrow">') == 1, text(h))
check("a repo with no hosted job says so in one quiet line", "No hosted job is running or queued." in p, p)
check("public repo: the month's minutes, free", "98,813 minutes this month, free (public repository)" in text(s), text(s))
check("private repo: the minutes against the plan's included minutes", "1,234 of 2,000 included minutes used this month" in text(p), text(p))
tip = re.search(r'id="xp-rh"[^>]*>(.*?)</th>', h, re.S).group(1)      # what a tap on the row's name opens
check("the row's popup says the plan, the limit and what happens past the included minutes (blocked without a payment method, else billed)", "Plan free: 20 hosted jobs at once and 2,000 included minutes" in tip
      and "blocked, unless the account has a payment method" in tip and "billed per minute" in tip, tip)
check("no \"?\" beside the row: its words are in the popup, which is click-only (the script opens a marked one neither on hover nor on focus)", 'class="xp-b"' not in h and 'data-xp="rh" data-xp-click' in h
      and XP.JS.count("hasAttribute('data-xp-click')") == 2 and "data-xp-click'))&&e.pointerType==='mouse'" in XP.JS and "hasAttribute('data-xp-click'))&&!is(wrap(b)))show(wrap(b),'focus')" in XP.JS
      and "data-xp-click" not in XP.explain("k", "t", "w"), h[:400])
check("one row under the name GitHub-hosted, no heading of its own", '<span class="mname hosted">GitHub-hosted</span>' in h and "<h2" not in h, h[:300])
check("the explanation is drawn once, inside the popup, never as words of the table", h.count("(ubuntu-latest)") == 1 and "(ubuntu-latest)" in tip, h[:200])

cells = re.findall(r"<td>(.*?)</td>", h)
check("the row's three columns: running of the limit, the jobs running and waiting, no test runs", cells == ["2 / 20", "2 · 1 waiting", "–"], cells)

# the row's figures count running jobs, whatever the last repo of the account came to
many = {"owner": "example-owner", "limit": {"running": 26, "n": 60}, "jobs": {"at": T0, "late": False, "queued": [], "running": [{"job": f"shard {i}", "started": T0 - 60} for i in range(26)]}}
for said, last in (("read", {"owner": "example-owner", "jobs": {"at": T0, "running": [], "queued": []}}), ("not read yet", {"owner": "example-owner"}),
                   ("refused", {"owner": "example-owner", "jobs_code": 404, "jobs_error": "not found"})):
    try:
        got = re.findall(r"<td>(.*?)</td>", H2.hosted_rows({"hosted": {"a-repo": many, "z-repo": last}}, T0))
    except TypeError as e:
        got = repr(e)
    want = ["26 / 60", "26", "–"] if said == "read" else ["at least 26 / 60", "at least 26", "–"]
    check(f"26 running and the last repo {said}: the row counts 26 of 60, as at least when that repo is not read", got == want, got)

# the row's two counts: whole, late (the last read failed), a repo not read yet, runs skipped
def cells(view, now=None): return re.findall(r"<td>(.*?)</td>", html_of(view, now))
def after(frag, earlier=True):                      # a refresh in which every call whose path holds `frag` fails, after a whole one or from the start
    fresh()
    if earlier:
        H.refresh(); CLOCK[0] += H.CACHE_S + 1
    FAIL[frag] = [RunnersError("GitHub answered 502", 502)] * 40
    return cells(H.refresh(), CLOCK[0])
fresh(); got = cells(H.refresh())
check("whole and fresh: plain numbers", got == ["2 / 20", "2 · 1 waiting", "–"], got)
got = after("actions/runs")
check("every repo late: no old count, running or waiting", got == ["? / 20", "?", "–"], got)
got = after("salamander/actions/runs")
check("one repo late: the others' count, as at least", got == ["at least 2 / 20", "at least 2 · 1 waiting", "–"], got)
got = after("stackshot/actions/runs")
check("the repo with the jobs late: its old jobs are not counted", got == ["? / 20", "?", "–"], got)
got = after("salamander/actions/runs", earlier=False)
check("one repo not read yet: at least what the others run", got == ["at least 2 / 20", "at least 2 · 1 waiting", "–"], got)
got = after("stackshot/actions/runs", earlier=False)
check("…and with nothing counted a ?, never 0", got == ["? / 20", "?", "–"], got)
got = after("actions/runs", earlier=False)
check("no repo read yet: a ?", got == ["? / 20", "?", "–"], got)
got = after("actions/runs/2/jobs", earlier=False)
check("a run skipped: at least", got == ["at least 2 / 20", "at least 2", "–"], got)
got = after("actions/runs/1/jobs", earlier=False)
check("…and with nothing counted a ?", got == ["? / 20", "? · 1 waiting", "–"], got)

# ---- 1b. a listed repo GitHub refuses is marked, one that is only slow is not
fresh(); FAIL["salamander/actions/runs?"] = [RunnersError("GitHub answered 404 for /repos/example-owner/salamander/actions/runs", 404)] * 8
refused = H.refresh(); mark = R2.blind_html({"hosted": refused})
check("a repo whose workflow runs GitHub refuses is named by the mark, the readable one is not", "Cannot read salamander:" in mark and "stackshot" not in mark, (mark, refused["salamander"]))
h = html_of(refused)
check("with one repo refused the GitHub-hosted row still draws, with the other repo's jobs and its count as at least", h.count('<tr class="rhrow">') == 1 and "web-shard 7 of 8" in h
      and cells(refused) == ["at least 2 / 20", "at least 2 · 1 waiting", "–"], (cells(refused), text(h)[:300]))
check("a repo whose runner list could not be read is marked too", "Cannot read stackshot:" in R2.blind_html({"failed": ["stackshot"]}), R2.blind_html({"failed": ["stackshot"]}))
fresh(); FAIL["salamander/actions/runs?"] = [RunnersError("GitHub not reachable (TimeoutError)")] * 8
check("a slow GitHub is not a repo the page cannot read", R2.blind_html({"hosted": H.refresh()}) == "", None)

# ---- 2. the plan and the minutes that cannot be read
fresh(); globals()["PLAN"] = None; n0 = len(CALLS); v = H.refresh(); h = html_of(v); s = text(block(h, "stackshot"))
check("the plan cannot be read (403): the limit is not readable, quietly; the jobs are still there", "2 hosted jobs running · limit not readable" in text(h) and "web-shard 7 of 8" in s and "role=\"alert\"" not in h, s)
check("…its \"?\" says the plan is not readable and still names the way past the free minutes", "The plan is not readable" in h and "payment method" in h, h[:300])
check("a 403 is not asked twice", sum(1 for c in CALLS if c == "/orgs/example-owner") == 1, CALLS)
R._cfg.CFG["runners"]["hosted_plan"] = "team"; H.reset(); CALLS.clear(); v = H.refresh(); s = text(block(html_of(v), "stackshot"))
check("[runners] hosted_plan names the plan when the token cannot read it: 2 of 60", "2 of 60 hosted jobs running" in text(html_of(v)), s)
fresh(); BILLING[0] = False; v = H.refresh(); h = html_of(v); s, p = text(block(h, "stackshot")), text(block(h, "salamander"))
check("billing refused (403): the minutes say \"not readable\" quietly, in both repos, and the jobs are untouched", "minutes not readable" in s and "minutes not readable" in p and "web-shard 7 of 8" in s and "role=\"alert\"" not in h, (s, p))
check("…asked once each (a refusal is not retried)", sum(1 for c in CALLS if "billing" in c) == 2, CALLS)

# ---- 3. a dropped call, a part that fails, the page stays up
fresh(); FAIL["status=in_progress"] = [RunnersError("GitHub not reachable for /repos/x/actions/runs (TimeoutError)")]
v = H.refresh(); s = text(block(html_of(v), "stackshot"))
check("one dropped call is asked once more, and the section is whole", "web-shard 7 of 8" in s and "as of" not in s and sum(1 for c in CALLS if "actions/runs?status=in_progress" in c) == 3, ("web-shard 7 of 8" in s, "as of" in s, [c for c in CALLS if "runs?" in c]))
fresh(); v = H.refresh(); CLOCK[0] += H.CACHE_S + 1
FAIL["actions/runs"] = [RunnersError("GitHub answered 502 for /repos/x/actions/runs", 502)] * 8
v2 = H.refresh(); h2 = html_of(v2, CLOCK[0]); s = text(block(h2, "stackshot"))
check("a part that fails twice keeps the last good jobs, with a quiet age note", "web-shard 7 of 8" in s and re.search(r"as of \d\d:\d\d [^ ]+, GitHub did not answer in time", s) and "role=\"alert\"" not in h2, s)
check("…the other parts (plan, minutes) are untouched by it", "2 of 20 hosted jobs running" in text(h2) and "98,813 minutes" in s, s)
fresh(); FAIL["/repos/example-owner"] = [RunnersError("GitHub answered 502", 502)] * 40; FAIL["actions"] = FAIL["/repos/example-owner"]
v = H.refresh(); h = html_of(v)
check("every call fails from the start: the page still draws, one quiet line per repo, no alert", h.count("Hosted jobs could not be read yet") == 2 and "role=\"alert\"" not in h, h[:300])
fresh(); v = H.refresh(); was = JOBS[1][1]["status"]
JOBS[1][1]["status"] = "completed"; CLOCK[0] += H.CACHE_S + 1        # the run's updated_at stays "u1", as GitHub leaves it when one job ends
h = html_of(H.refresh(), CLOCK[0]); JOBS[1][1]["status"] = was
check("a job that finished is gone from the next refresh and from the count, though its run's updated_at did not move", "web-shard 8 of 8" not in h and "1 of 20 hosted jobs running" in text(h), text(h))
fresh(); many = [{"id": 100 + i, "updated_at": f"x{i}", "head_branch": "b", "event": "push", "name": "ci", "pull_requests": [], "html_url": ""} for i in range(10)]
for r in many: JOBS[r["id"]] = [{"id": 1000 + r["id"], "name": f"j{r['id']}", "status": "in_progress", "labels": ["ubuntu-latest"], "runner_name": "GitHub Actions 1", "started_at": iso(T0 - 60), "created_at": iso(T0 - 70)}]
RUNNING["salamander"] = many
v = H.refresh(); reads = [c for c in CALLS if "salamander/actions/runs/" in c]
check("every listed run's jobs are read, none left for later", len(reads) == 10 and "not looked at" not in html_of(v), (len(reads), text(html_of(v))[-200:]))
two = {r: dict(v[r], owner=o) for r, o in (("salamander", "other-owner"), ("stackshot", "example-owner"))}
h = html_of(two)
check("repos of two accounts get a row each, named by the account", h.count('<tr class="rhrow">') == 2 and "GitHub-hosted (other-owner)" in h and "GitHub-hosted (example-owner)" in h, text(h)[:300])
check("only the page's own reader is used, and only these paths: repo, org, billing summary, runs, jobs", all(re.match(r"/(repos/example-owner|orgs/example-owner|organizations/example-owner/settings/billing/usage/summary)", c) for c in CALLS), CALLS[:5])
RUNNING["salamander"] = []

# ---- 4. off unless on: LIVE, [runners] hosted
fresh()
check("serve_live() carries no hosted section while LIVE is off (a test that renders the page makes no call)", "hosted" not in R.serve_live() and not [c for c in CALLS if "billing" in c], CALLS)
R._cfg.CFG["runners"]["hosted"] = False; H.LIVE = True
check("[runners] hosted = false: not read", not H.enabled(), None)
R._cfg.CFG["runners"].pop("hosted", None)

# ---- 5. the page and the JSON over HTTP, on the live copy and on the standby copy (read-only)
from stackshot.web import server
from stackshot.web.tools import anchors as _wt_anchors
from stackshot.web.tools import route as _wt_route
from stackshot.web import publish as _web_publish
from stackshot.core import readonly as _ro
_env.no_publish()
from starlette.testclient import TestClient
H.LIVE = True
def settle(limit=10):
    t0 = time.monotonic()
    while time.monotonic() - t0 < limit:
        with R._LOCK:
            if R._SERVE["thread"] is None and R._CACHE.get("snap") is not None: return True
        time.sleep(0.01)
    return False
import threading
def hosted_settle(limit=10):
    t0 = time.monotonic()
    while time.monotonic() - t0 < limit and any(t.name == "runners-hosted" and t.is_alive() for t in threading.enumerate()): time.sleep(0.01)
def paths_ok(): return all(re.match(r"/(repos|orgs|organizations)/", c) for c in CALLS)
for ro in (False, True):
    fresh(); R.reset(); _ro._reload_for_test(ro)
    try:
        with _page_files.whole(TestClient(server.mcp.http_app())) as c:
            if ro:
                r = c.get("/runners"); j = c.get("/runners.json")
                check("the page (standby copy, read-only): refused (503), and not one GitHub call made", r.status_code == 503 and j.status_code == 503 and not CALLS, (r.status_code, j.status_code, CALLS))
                continue
            c.get("/runners"); c.get("/runners.json")
            check("…a view reads nothing from GitHub", not CALLS, CALLS)
            R.tick(); settle(); hosted_settle(); r = c.get("/runners"); live_page = r.text
            check(f"the page ({'standby copy, read-only' if ro else 'live'}): 200 with the GitHub-hosted row and both repos", r.status_code == 200 and '<tr class="rhrow">' in r.text and "stackshot: " in r.text and "salamander: " in r.text and "web-shard 7 of 8" in r.text, (r.status_code, r.text[-300:]))
            j = c.get("/runners.json").json()
            check(f"/runners.json ({'read-only' if ro else 'live'}): carries `hosted` per repo and the same row in `html`", set(j["hosted"]) == {"stackshot", "salamander"} and j["hosted"]["stackshot"]["limit"]["n"] == 20
                  and "2 of 20 hosted jobs running" in j["html"], list(j))
            check("…no Disable / Enable button" if ro else "…the row sits in the runners table", ("mact" not in r.text) if ro else ('class="rtab"' in j["html"] and 'class="rhrow"' in j["html"]), None)
            check("…every GitHub call it made was a read (the reader has no other verb) of the paths above", paths_ok(), CALLS)
    finally:
        _ro._reload_for_test(False)
check("the row's CSS is in the page", ".rhj a" in live_page, None)

# ---- a restarting runner's time offline, in the request's language (the snapshot's stored reason stays English)
real_t = _i18n.t
_i18n.t = lambda key, lang=None, **f: f"[x:{f.get('dur')}]" if key == "runners.offline_for" else real_t(key, lang, **f)
try:
    li = R2._li({"name": "box-a-1", "repo": "o", "box": "box-a", "state": "offline", "kind": "restarting", "reason": "offline for 0s", "off_since": T0 - 7, "job": None}, T0)
finally:
    _i18n.t = real_t
check("a restarting runner says its time offline from the catalog, not the stored English reason", "[x:" in li and "offline for 0s" not in li, li)

# ---- 6. the catalog
keys = [k for k in json.load(open(os.path.join(STACK, "stackshot/web/i18n_catalog.json"), encoding="utf-8")) if k.startswith("runners.hosted.")]
check("the new words are in the catalog (16 keys)", len(keys) == 16, keys)

print(("ok" if not fails else "FAILED") + f": runners_hosted scenario, {len(ran)} checks" + (f", {len(fails)} failed" if fails else ""))
sys.exit(1 if fails else 0)
