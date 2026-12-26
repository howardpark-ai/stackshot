"""Scenario test for the GitHub reads of the CI runners page: a page view makes none (the server's own schedule reads), the ETags are on disk so a restart's reads are
conditional, a hold of the hourly cap leaves the last figures at full strength with one plain line, and each call is in the ledger under who made it. A fake GitHub
behind runners._open, a fixed clock; no network, no ssh, no live store.

    tests/run-suite runners_reads         -> exit 0 / 1"""
import datetime as dt, json, os, re, sys, pathlib, logging, time
SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _scratch, _instance
tmp = _scratch.mkdtemp(prefix="runnersreads-"); T = pathlib.Path(tmp)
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


import copy, io, urllib.error
from stackshot.core import ghbudget as GB
from stackshot.github import ghsync
ghsync.token = lambda *a, **k: "fake-token"
def runner(name, busy=False): return {"id": sum(map(ord, name)), "name": name, "status": "online", "busy": busy, "labels": [{"name": "self-hosted"}]}
NET = []                                   # (path, If-None-Match) of every request that went out
def answer(path):
    if path.endswith("/runners?per_page=100&page=1"): return {"total_count": 1, "runners": [runner("box-a-" + path.split("/")[3])]}
    if "/actions/variables/" in path: return {"value": '["self-hosted","heavy"]', "updated_at": iso(T0 - 900)}
    if "/actions/runs?" in path: return {"workflow_runs": []}
    if re.fullmatch(r"/repos/example-owner/\w+", path): return {"name": path.split("/")[3], "private": False, "owner": {"login": "example-owner", "type": "User"}}
    return {"usageItems": []}
class Resp(io.BytesIO):
    def __init__(self, body, tag): super().__init__(body); self.headers = {"ETag": tag}; self.status = 200
def fake_open(req, timeout):
    path = req.full_url.split("api.github.com", 1)[1]; seen = dict(req.header_items()).get("If-none-match"); body = json.dumps(answer(path)); tag = '"%d"' % sum(map(ord, path + body))
    NET.append((path, seen))
    if seen == tag: raise urllib.error.HTTPError(req.full_url, 304, "Not Modified", {}, io.BytesIO(b""))
    return Resp(body.encode(), tag)
R._open = fake_open
R._cfg.CFG["runners"].update(route_var="HEAVY_RUNNER", owner="example-owner")
R.PERSIST = True; H.LIVE = True; R.AUTOSTART = True

def quiet(limit=10):                       # every background read a call started has ended
    t0 = time.monotonic()
    while time.monotonic() - t0 < limit:
        if not any(t.name.startswith("runners-") for t in threading.enumerate()): return True
        time.sleep(0.01)
    return False
import threading

# ---- 0. the runners page carries the GitHub-hosted section, and the schedule ticks it, only while it reads GitHub (hosted.LIVE)
real = R.serve, R.refresh_if_due, R._vars_if_due, H.view, H.tick
R.serve, R.refresh_if_due, R._vars_if_due = (lambda: {}), (lambda: None), (lambda: None)
ticks = []; H.view, H.tick = (lambda: {"salamander": {"owner": "example-owner"}}), (lambda: ticks.append(1))
try:
    for live, want, n in ((True, {"salamander": {"owner": "example-owner"}}, 1), (False, None, 0)):
        H.LIVE = live; ticks.clear(); R.tick()
        check(f"the hosted section with LIVE {live}: on the page, and ticked by the schedule", R.serve_live().get("hosted") == want and len(ticks) == n, (R.serve_live(), ticks))
finally:
    R.serve, R.refresh_if_due, R._vars_if_due, H.view, H.tick = real; H.LIVE = True

# ---- 1. page views and the side panel start no GitHub read, however old what is stored is
R._serve_run(); quiet()
for age in (5, 60, 200, 4000):
    CLOCK[0] = T0 + age; n = len(NET)
    for _ in range(20):
        R.serve_live(); R.peek(); H.view(); R.vars_view(); R2.table_html(R.serve_live(), CLOCK[0]); quiet()
    check(f"20 page loads and panel renders, the stored data {age} s old: no GitHub call", len(NET) == n, [p for p, _ in NET[n:]][:8])

# ---- 2. the ETags are on disk: after a restart the first reads are conditional
R.reset(); H.reset(); R._ETAGS.clear(); NET.clear(); R.restore(); R._serve_run(); quiet()
bare = [p for p, seen in NET if seen is None]
check("after a restart every read of the runners rebuild sends the ETag it had", NET != [] and bare == [], bare[:8])

# ---- 3. a hold of the hourly cap: the last figures stay at full strength, one plain line, no error class in a cell
CLOCK[0] = T0 + 10; R.reset(); H.reset(); R._ETAGS.clear(); R._serve_run(); quiet()
if hasattr(R, "tick"): R.tick(); quiet()
R.serve_live(); quiet()
R._cfg.CFG.setdefault("github", {})["read_budget"] = 1; GB.note(GB.READ)
CLOCK[0] = T0 + 300; R._serve_run(); quiet()
if hasattr(R, "tick"): R.tick(); quiet()
CLOCK[0] = T0 + 310; snap = R.serve_live(); quiet(); html = R2.table_html(snap, CLOCK[0])
check("held: the runners read 5 minutes ago are all still shown", len(snap["runners"]) == 2, snap["runners"])
check("held: data a few minutes old is not stale (the page does not gray out)", snap["stale"] is False, snap)
check("held: no long English error, one plain line", "hourly cap (" not in html and "GitHub error" not in html and html.count('role="alert"') + html.count('class="rhold ') == 1, re.findall(r'<p class="r(?:err|hold)".*?</p>', html))
check("held: the router variables keep their values", "read failed" not in html and "self-hosted, heavy" in html, html[-900:])

# ---- 4. every call is in the ledger under who made it
R._cfg.CFG["github"]["read_budget"] = 100000; (T / "state/github/budget.json").unlink()
R.reset(); H.reset(); R._ETAGS.clear(); R._serve_run(); quiet()
H.refresh(); quiet()
by = GB.by_caller()["reads"]
check("the ledger tags the runners page's and the hosted section's reads; none is 'other'", by.get("runners", 0) > 0 and by.get("hosted", 0) > 0 and "other" not in by, by)

# ---- 5. a held read is not kept: the next pass, cache_s after the refusal, reads it again
def settle():
    R.tick(); quiet()
def spend():
    R._cfg.CFG["github"]["read_budget"] = 1; GB.note(GB.READ)
def free():
    R._cfg.CFG["github"]["read_budget"] = 100000
def held_now():
    snap = R.serve_live()
    return snap, "held" in snap["errors"]
CLOCK[0] = T0 + 1000; free(); R.reset(); H.reset(); R._ETAGS.clear(); settle()
CLOCK[0] += 700; spend(); R.mark_dirty(); settle()
snap, held = held_now()
check("a spent cap: the page says the reads are held", held, snap["errors"])
router = answer
def answer(path):
    return {"value": '["ubuntu-latest"]', "updated_at": iso(CLOCK[0])} if "/actions/variables/" in path else router(path)
free(); n = len(NET); CLOCK[0] += 5; settle()
check("5 s after a refusal nothing is read again: runners, router variables and hosted row all wait", len(NET) == n, [q for q, _ in NET[n:]][:8])
CLOCK[0] += R.conf("cache_s") - 5; settle()
snap, held = held_now()
check("reads allowed again: the next pass draws a fresh build, not the held one", not held and snap["ts"] == CLOCK[0] and all(a["ok"] for a in snap["route"].values()), (snap["errors"], snap["ts"], CLOCK[0]))
check("reads allowed again: the next pass reads the router variables the hold refused", snap["vars"]["stackshot"]["HEAVY_RUNNER"]["value"] == "ubuntu-latest", snap.get("vars"))
check("reads allowed again: the GitHub-hosted row is read again, nothing late or missing",
      all(r["jobs"] and not r["jobs"]["late"] for r in snap["hosted"].values()), snap.get("hosted"))

# ---- 6. a standby copy follows the saved variables, and reads that file only when it changed
from stackshot.core import readonly as RO
saved = T / "state" / R.ETAG_FILE
def publish(value):
    d = json.loads(saved.read_text()); d["vars"]["stackshot"][1]["HEAVY_RUNNER"]["value"] = value
    saved.with_suffix(".new").write_text(json.dumps(d)); os.replace(saved.with_suffix(".new"), saved)
READS = []; read_text = pathlib.Path.read_text
def counting(self, *a, **k):
    if self.name == R.ETAG_FILE: READS.append(1)
    return read_text(self, *a, **k)
RO._reload_for_test(True)
try:
    R.reset(); publish("first"); a = R.serve_live()["vars"]["stackshot"]["HEAVY_RUNNER"]["value"]
    publish("second, longer"); b = R.serve_live()["vars"]["stackshot"]["HEAVY_RUNNER"]["value"]
    check("a standby copy takes the newly saved variables", (a, b) == ("first", "second, longer"), (a, b))
    pathlib.Path.read_text = counting
    for _ in range(10): R.serve_live()
    check("a standby copy does not read the unchanged file again", READS == [], len(READS))
finally:
    pathlib.Path.read_text = read_text; RO._reload_for_test(False)

# ---- 7. a spent cap with a busy fleet: the schedule leaves the freed reads to other readers, and the page still recovers
import types
CAP, STEP = 1500, 5.0
def busy(path):                            # two repositories with two runs each, the lists different every 15 s
    beat = int(CLOCK[0] // 15); repo = path.split("/")[3]
    if path.endswith("/runners?per_page=100&page=1"):
        return {"total_count": 2, "runners": [runner(f"box-{n}-{repo}", bool(beat % 2) or n == "a") for n in "ab"]}
    if "/actions/runs?status=" in path:
        return {"workflow_runs": [{"id": n, "name": "ci", "updated_at": iso(beat * 15), "head_branch": "b", "event": "push"} for n in ((1, 2) if "in_progress" in path else (3, 4))]}
    if "/jobs?" in path:
        return {"jobs": [{"id": int(path.split("/")[6]) * 10, "name": "t", "status": "in_progress", "labels": ["self-hosted"], "runner_name": "elsewhere", "started_at": iso(beat * 15)}]}
    return router(path)
answer = busy
CLOCK[0] = T0 + 100000; start = CLOCK[0]; R.reset(); H.reset(); H._PARTS.clear(); H._TH.pop("view", None); R._ETAGS.clear()
real_time, GB.time = GB.time, types.SimpleNamespace(time=lambda: CLOCK[0], monotonic=time.monotonic, sleep=time.sleep)
try:
    free(); (T / "state/github/budget.json").unlink(missing_ok=True); settle()          # a good page first
    start = CLOCK[0] = start + 700                                                    # everything is due again, and ...
    (T / "state/github/budget.json").write_text(json.dumps({"w": [], "r": [start - 3600 + (i + 1) * 3600 / CAP for i in range(CAP)]}))       # ... the hour is spent: a read frees every 2.4 s
    R._cfg.CFG["github"]["read_budget"] = CAP
    got = asked = 0
    for i in range(360):                                                              # 30 minutes of the schedule
        CLOCK[0] = start + i * STEP; settle()
        if i % 6 == 3:                                                                # another reader, every 30 s, right after the schedule ran
            asked += 1
            if GB.wait(GB.READ, CAP) <= 0: GB.note(GB.READ); got += 1
    snap = R.serve_live(); by = GB.by_caller()['reads']
finally:
    GB.time = real_time; free()
print(f"     others {got} of {asked}; the page's last figures {snap['age_s']} s old; reads by caller {by}")
check("a spent cap, 30 busy minutes: other readers keep getting reads", got >= asked * 0.8, f"{got} of {asked}")
check("a spent cap, 30 busy minutes: the page has recovered (current, not dimmed, not held)",
      snap["age_s"] <= 300 and not snap["stale"] and "held" not in snap["errors"], (snap["age_s"], snap["stale"], snap["errors"]))

print(f"\n{len(ran) - len(fails)}/{len(ran)} checks passed")
sys.exit(1 if fails else 0)
