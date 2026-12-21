"""Scenario test for the GitHub-hosted section of the CI runners page (web/hosted.py, web/ui/hosted.py) — a fake GitHub, a fixed clock; no network, no ssh, no live store.

Covers: the hosted jobs running (the pull request linked, the job's own name with its shard, how long it has run) and queued (how long each has waited) per repo, a self-hosted job left out;
"N of limit" from the account's plan (the count over every listed repo of the owner), the limit "not readable" when the plan cannot be read, [runners] hosted_plan naming it; the month's
minutes, free for a public repository and against the plan's included minutes for a private one, "not readable" quietly when the billing read is refused; one dropped call asked once more (a
refusal is not); a part that fails keeps its last good answer with when it is from, and the page stays up when every call fails; the jobs of an unchanged run are not read again and a refresh reads
at most READS_MAX of them; only GET paths of the page's own reader are used; the "?" is click-only (no hover, no focus open) and says the plan, the limit and what happens past the included minutes;
the page and /runners.json over HTTP in-process, on the standby copy (read-only) too, with no button and no write call; nothing is read while hosted.LIVE is off or [runners] hosted is false.

    tests/run-suite runners_hosted         → exit 0 / 1"""
import datetime as dt, json, os, re, sys, pathlib, logging, time
SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _scratch, _instance
tmp = _scratch.mkdtemp(prefix="runnershosted-"); T = pathlib.Path(tmp)
toml = _instance.apply(pathlib.Path(STACK, "stackshot.example.toml").read_text(encoding="utf-8"))
toml = toml.replace('session_links = "~/.local/state/salamander/fleet"', 'session_links = ""', 1); assert 'session_links = ""' in toml
for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"),
                 ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"), ("project_touch", f"{tmp}/touch"), ("rules", f"{tmp}/RULES.md"), ("timezone", "Asia/Dubai"),
                 ("fleet_names", f"{tmp}/session-names.tsv"), ("mode_file", f"{tmp}/ci/mode"), ("hold_file", f"{tmp}/ci/hold"), ("gate_file", f"{tmp}/ci/halted")):
    toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
toml, n = re.subn(r'(?m)^repos = \[\]', 'repos = ["salamander", "stackshot"]', toml); assert n == 1
(T / "stackshot.toml").write_text(toml, encoding="utf-8")
os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off", STACKSHOT_FLEET_DIR=f"{tmp}/fleet"); os.environ.pop("STACKSHOT_URL", None)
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

T0 = float(int(time.time())); CLOCK = [T0]
R._now = lambda: CLOCK[0]; R2._now = R._now; H2._now = R._now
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
def html_of(view, now=None): return H2.hosted_html({"hosted": view}, T0 if now is None else now)
def block(html, repo):                           # one repo's block: from its heading to the next heading
    m = re.search(rf'<h2>GitHub-hosted: {repo}</h2>.*?(?=<div class="xp-head|$)', html, re.S); return m.group(0) if m else ""
def text(s): return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", s)).strip()

# ---- 1. running, queued, the limit, the minutes
fresh(); v = H.refresh(); h = html_of(v); s, p = block(h, "stackshot"), block(h, "salamander")
check("the running hosted jobs: the PR linked, the job's own name with its shard, the minutes running",
      'href="https://github.com/example-owner/stackshot/pull/1455"' in s and "stackshot · PR 1455" in s and "web-shard 7 of 8 · 4m" in s and "web-shard 8 of 8 · 1m" in s, s)
check("…the longest-running first; a completed job and a self-hosted job are left out", s.index("web-shard 7 of 8") < s.index("web-shard 8 of 8") and "local-only" not in s and "lint" not in s and "heavy-local" not in s, s)
check("a queued hosted job: the merge queue's PR and how long it has waited", "Queued" in s and "merge queue" in text(s).lower() and "unit · waiting 2m" in text(s), text(s))
check("N of limit: the free plan's 20, over the running jobs of the owner's listed repos (2 of 20)", "2 of 20 hosted jobs running" in text(s) and "2 of 20 hosted jobs running" in text(p), (text(s), text(p)))
check("a repo with no hosted job says so in one quiet line", "No hosted job is running or queued." in p, p)
check("public repo: the month's minutes, free", "98,813 minutes this month, free (public repository)" in text(s), text(s))
check("private repo: the minutes against the plan's included minutes", "1,234 of 2,000 included minutes used this month" in text(p), text(p))
tip = re.search(r'id="xp-runners-hosted-stackshot"[^>]*>(.*?)</span>', h, re.S).group(1)
check("the \"?\" says the plan, the limit and what happens past the included minutes (blocked without a payment method, else billed)", "Plan free: 20 hosted jobs at once and 2,000 included minutes" in tip
      and "blocked, unless the account has a payment method" in tip and "billed per minute" in tip, tip)
check("the \"?\" is click-only: marked so, and the script opens a marked one neither on hover nor on focus", 'data-xp="runners-hosted-stackshot" data-xp-click' in h
      and XP.JS.count("hasAttribute('data-xp-click')") == 2 and "data-xp-click'))&&e.pointerType==='mouse'" in XP.JS and "hasAttribute('data-xp-click'))&&!is(wrap(b)))show(wrap(b),'focus')" in XP.JS
      and "data-xp-click" not in XP.explain("k", "t", "w"), h[:400])
check("no text of the section is inline apart from the lines: the explanation is only in the \"?\" popup", "(ubuntu-latest)" not in re.sub(r'<span class="xp-pop".*?</span>', "", h, flags=re.S), h[:200])

# ---- 2. the plan and the minutes that cannot be read
fresh(); globals()["PLAN"] = None; n0 = len(CALLS); v = H.refresh(); h = html_of(v); s = text(block(h, "stackshot"))
check("the plan cannot be read (403): the limit is not readable, quietly; the jobs are still there", "2 hosted jobs running · limit not readable" in s and "web-shard 7 of 8" in s and "role=\"alert\"" not in h, s)
check("…its \"?\" says the plan is not readable and still names the way past the free minutes", "The plan is not readable" in h and "payment method" in h, h[:300])
check("a 403 is not asked twice", sum(1 for c in CALLS if c == "/orgs/example-owner") == 1, CALLS)
R._cfg.CFG["runners"]["hosted_plan"] = "team"; H.reset(); CALLS.clear(); v = H.refresh(); s = text(block(html_of(v), "stackshot"))
check("[runners] hosted_plan names the plan when the token cannot read it: 2 of 60", "2 of 60 hosted jobs running" in s, s)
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
check("…the other parts (plan, minutes) are untouched by it", "2 of 20 hosted jobs running" in s and "98,813 minutes" in s, s)
fresh(); FAIL["/repos/example-owner"] = [RunnersError("GitHub answered 502", 502)] * 40; FAIL["actions"] = FAIL["/repos/example-owner"]
v = H.refresh(); h = html_of(v)
check("every call fails from the start: the page still draws, one quiet line per repo, no alert", h.count("Hosted jobs could not be read yet") == 2 and "role=\"alert\"" not in h, h[:300])
fresh(); v = H.refresh()
CLOCK[0] += H.CACHE_S + 1
for k in list(H._PARTS):
    if k[0] == "jobs": H._PARTS[k]["tried"] = 0
CALLS.clear(); H.refresh()
check("a refresh with no run changed reads no run's jobs again (the run lists only)", not [c for c in CALLS if "/jobs" in c] and [c for c in CALLS if "status=" in c], CALLS)
fresh(); many = [{"id": 100 + i, "updated_at": f"x{i}", "head_branch": "b", "event": "push", "name": "ci", "pull_requests": [], "html_url": ""} for i in range(10)]
for r in many: JOBS[r["id"]] = [{"id": 1000 + r["id"], "name": f"j{r['id']}", "status": "in_progress", "labels": ["ubuntu-latest"], "runner_name": "GitHub Actions 1", "started_at": iso(T0 - 60), "created_at": iso(T0 - 70)}]
RUNNING["salamander"] = many
v = H.refresh(); reads = [c for c in CALLS if "salamander/actions/runs/" in c]
check("at most READS_MAX job reads per repo per refresh; the rest is said, quietly", len(reads) == H.READS_MAX and "2 runs not looked at yet" in text(html_of(v)), (len(reads), text(block(html_of(v), "salamander"))[-120:]))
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
_web_publish._publish = _wt_anchors._publish = _wt_route._publish = lambda: None
from starlette.testclient import TestClient
H.LIVE = True
def settle(limit=10):
    t0 = time.monotonic()
    while time.monotonic() - t0 < limit:
        with R._LOCK:
            if R._SERVE["thread"] is None and R._CACHE.get("snap") is not None: return True
        time.sleep(0.01)
    return False
def paths_ok(): return all(re.match(r"/(repos|orgs|organizations)/", c) for c in CALLS)
for ro in (False, True):
    fresh(); R.reset(); _ro._reload_for_test(ro)
    try:
        with TestClient(server.mcp.http_app()) as c:
            if ro:
                r = c.get("/runners"); j = c.get("/runners.json")
                check("the page (standby copy, read-only): refused (503), and not one GitHub call made", r.status_code == 503 and j.status_code == 503 and not CALLS, (r.status_code, j.status_code, CALLS))
                continue
            c.get("/runners"); settle(); r = c.get("/runners"); live_page = r.text
            check(f"the page ({'standby copy, read-only' if ro else 'live'}): 200 with the GitHub-hosted section of both repos", r.status_code == 200 and "GitHub-hosted: stackshot" in r.text and "GitHub-hosted: salamander" in r.text and "web-shard 7 of 8" in r.text, (r.status_code, r.text[-300:]))
            j = c.get("/runners.json").json()
            check(f"/runners.json ({'read-only' if ro else 'live'}): carries `hosted` per repo and the same section in `html`", set(j["hosted"]) == {"stackshot", "salamander"} and j["hosted"]["stackshot"]["limit"]["n"] == 20
                  and "2 of 20 hosted jobs running" in j["html"], list(j))
            check("…no Disable / Enable button" if ro else "…the section sits beside the runners table", ("mact" not in r.text) if ro else ('class="rtab"' in j["html"]), None)
            check("…every GitHub call it made was a read (the reader has no other verb) of the paths above", paths_ok(), CALLS)
    finally:
        _ro._reload_for_test(False)
check("the section's CSS is in the page", ".rhline" in live_page and ".rhj.r" in live_page, None)

# ---- 6. the catalog
keys = [k for k in json.load(open(os.path.join(STACK, "stackshot/web/i18n_catalog.json"), encoding="utf-8")) if k.startswith("runners.hosted.")]
check("the new words are in the catalog (17 keys)", len(keys) == 17, keys)

print(("ok" if not fails else "FAILED") + f": runners_hosted scenario, {len(ran)} checks" + (f", {len(fails)} failed" if fails else ""))
sys.exit(1 if fails else 0)
