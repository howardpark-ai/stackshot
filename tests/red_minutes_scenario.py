"""Scenario test for the red-minutes number (audit/red_minutes.py, service/audit_ticks._red_minutes_tick, audit.status()["red_minutes"], the Red minutes table of the Audits page): per board and per day, the minutes the
board's open items sat red, the band the activity line paints for an age over an hour (model/last_activity.py). Fixture items in memory and in a temporary store, a fake clock (every call is given its `now`), two boards
(the main one and one more folder of the boards folder), no live store, no network, no message.

  1  the predicate: items idle 30 minutes, 45 minutes, exactly 60 minutes, 61 minutes and 3 hours: only the last two are red, and the very same answer as the band the home row draws (band_of / is_red)
  2  what is not red: a held item, one that waits on an open item, one waiting on a date, a closed one, one on the owner's move, one with no activity record, one queued behind another; a red item is red the moment it is
  3  one sample adds red items x minutes since the last one to today; the first sample counts one step (10 minutes); the file keeps the count of red items now and the time of the sample
  4  a day rollover: the minutes of a sample go to the day the sample is taken on, the days stay apart
  5  a restart (the module read again, the file kept): the total goes on from the file; a gap over the cap counts one step, never the whole gap; a clock that stepped back adds nothing
  6  two boards: each board's file is its own, the reader names both with their own numbers; a board with no file reads zero
  7  the reader: today and the three days before it per board, the count of items red now, the time of the last sample; a board that was never sampled has none of these
  8  the file is kept 30 days and no more; a torn file reads as empty and the next sample writes it whole; the file is written through a rename, no stray temp file stays
  9  the sampler writes no item and sends no message (the store's files are byte for byte what they were, nothing was sent)
 10  the tick: `_red_minutes_tick` samples the board's own store into its own state file, stands still in a read-only copy, and `_silence_tick` runs it while the audit is off
 11  the machine-readable read: GET /audit/status carries `red_minutes`, and `audit.py red-minutes` prints the same
 12  the page: the Audits page shows the table, a board per row, today and the days before it, and the count red now
 13  a failing measure: the status route and the Audits page still answer, the route with an empty `red_minutes` and the error's class name, the page with the no-red-minutes text
 14  a state file holding infinity (1e999) in red, days and at reads as a finite, well-formed record

    tests/run-suite red_minutes       -> exit 0 / 1"""
import datetime, hashlib, importlib, json, logging, os, pathlib, re, sys, time
SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _scratch, _instance
tmp = _scratch.mkdtemp(prefix="redmin-"); T = pathlib.Path(tmp)
toml = _instance.set_person(_instance.apply(_instance.base_toml()))
toml = toml.replace('session_links = "~/.local/state/salamander/fleet"', 'session_links = ""', 1); assert 'session_links = ""' in toml
for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"),
                 ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"), ("project_touch", f"{tmp}/touch"), ("rules", f"{tmp}/RULES.md"), ("timezone", "Asia/Dubai")):
    toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
toml, n = re.subn(r'(?m)^(\[audit\][^\n]*\n)enabled = false', r'\g<1>enabled = true', toml); assert n == 1
toml += f'\n[board_create]\nboards_dir = "{tmp}/boards"\n'      # the second board's folder, for this process and for the command below (the example's table is commented out)
(T / "stackshot.toml").write_text(toml, encoding="utf-8")
os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off", STACKSHOT_FLEET_DIR=f"{tmp}/fleet", HOME=str(T / "home")); os.environ.pop("STACKSHOT_URL", None)
for d in ("store/a", "fleet/a", "brain/projects", "state", "home", "boards/second/store", "boards/second/state"): (T / d).mkdir(parents=True)
(T / "fleet/a/sessions.json").write_text("{}"); (T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "testbox", "claude": "1.0.0"}))
(T / "store/projects.json").write_text(json.dumps({"pages": {}})); (T / "store/anchors.json").write_text("{}"); (T / "store/next-id").write_text("1")
(T / "boards/second/stackshot.toml").write_text(f'[paths]\nstore = "{tmp}/boards/second/store"\nstate = "{tmp}/boards/second/state"\n', encoding="utf-8")
sys.path.insert(0, STACK); logging.disable(logging.INFO)
fails = []; ran = []
def check(name, cond, got=None):
    ran.append(name)
    if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:500]}" if got is not None else ""))

from stackshot.core import config as _cfg, boards as _boards, readonly as _ro
from stackshot.model import last_activity as LA
try:
    from stackshot.audit import red_minutes as RM
except Exception as e:      # on a tree without the module every check below fails, and says so once
    RM = None; print(f"FAIL red_minutes cannot be imported: {e!r}")
class _Missing:
    def __getattr__(self, n): raise AttributeError(n)
if RM is None: RM = _Missing()

MIN = 60.0; H = 3600.0
ZONE = datetime.timezone(datetime.timedelta(hours=4))      # the instance zone, Asia/Dubai
def at(day, hh, mm): return datetime.datetime(2026, 3, day, hh, mm, tzinfo=ZONE).timestamp()
NOW = at(10, 12, 0)
def item(act, mover="home-peer", status="open", **meta):
    """An open doing item on `mover` whose last activity was `act` minutes before NOW (None: no record)."""
    base = {"state": "doing", "needs": [mover], "mover": mover, "next": f"{mover}: do the thing"}
    if act is not None: base["last_activity"] = {"at": NOW - act * MIN, "kind": "update", "what": "x"}
    base.update(meta)
    return {"id": "1", "subject": "[work] an item", "status": status, "updated": NOW, "metadata": base}
def red(items, now=NOW, **kw): return RM.red_ids(items, now, **kw)
def write(p, st): p.write_text(json.dumps(st))

# ---- 1. the predicate
ages = {"b1": 30, "b2": 45, "b3": 60, "b4": 61, "b5": 180}
items = {gid: item(a) for gid, a in ages.items()}
check("1 idle 30, 45, 60, 61 and 180 minutes: only the last two are red", red(items) == ["b4", "b5"], red(items))
check("1 exactly an hour is amber, a second more is red, in the band the row draws",
      not LA.is_red(item(60), NOW) and LA.is_red(item(60 + 1 / 60), NOW) and LA.band_of({"at": NOW - 3600}, NOW) == "warn" and LA.band_of({"at": NOW - 3601}, NOW) == "bad")
check("1 a time with a fraction is read in whole seconds, as the page's data-at is", LA.band_of({"at": NOW - 3600.9}, NOW) == LA.band_of({"at": float(int(NOW - 3600.9))}, NOW))

# ---- 2. what is not red
many = {"c1": item(180, hold=True), "c2": item(180, after=["c9"]), "c3": item(180, until="2026-03-12"), "c4": item(180, status="closed"), "c5": item(180, mover="Oliver"),
        "c6": item(None), "c7": item(180), "c8": item(180), "c9": item(10)}
got = red(many)
check("2 hold, an open item it waits on, a date wait, closed, the owner's move and no record are not red", got == ["c7", "c8"], got)
check("2 an item queued behind another is not red", red(many, queue={"c7": "c9"}) == ["c8"], red(many, queue={"c7": "c9"}))
check("2 a record dated ahead of the clock is no record", red({"d1": item(-500)}) == [])

# ---- 3. a sample
P = T / "state" / "red-minutes.json"
two = {"r1": item(90), "r2": item(200)}
s = RM.sample(P, two, NOW)
check("3 the first sample counts one step (10 minutes) for each red item", s["days"].get("2026-03-10") == 20.0 and s["red"] == 2 and s["at"] == NOW, s)
s = RM.sample(P, two, NOW + 10 * MIN)
check("3 the next sample adds the minutes since the last", s["days"]["2026-03-10"] == 40.0, s)
s = RM.sample(P, two, NOW + 15 * MIN)
check("3 a shorter gap adds that gap", s["days"]["2026-03-10"] == 50.0, s)
check("3 the file holds the same", json.loads(P.read_text())["days"]["2026-03-10"] == 50.0 and json.loads(P.read_text())["red"] == 2)

# ---- 4. a day rollover
P.unlink()
late = at(10, 23, 55)
RM.sample(P, two, late)
s = RM.sample(P, two, at(11, 0, 5))
check("4 a sample after midnight goes to the new day, the old day keeps its own minutes", s["days"] == {"2026-03-10": 20.0, "2026-03-11": 20.0}, s)

# ---- 5. a restart
P.unlink()
RM.sample(P, two, NOW); RM.sample(P, two, NOW + 10 * MIN)
RM = importlib.reload(RM) if not isinstance(RM, _Missing) else RM
s = RM.sample(P, two, NOW + 20 * MIN)
check("5 after a restart the total goes on from the file", s["days"]["2026-03-10"] == 60.0, s)
s = RM.sample(P, two, NOW + 20 * MIN + 3 * H)
check("5 a gap over the cap (a stopped server) counts one step, not the gap", s["days"]["2026-03-10"] == 80.0, s)
s = RM.sample(P, two, NOW + 20 * MIN + 3 * H - 5 * MIN)
check("5 a clock that stepped back adds nothing", s["days"]["2026-03-10"] == 80.0, s)

# ---- 6 and 7. two boards, the reader
P.unlink()
P2 = T / "boards/second/state/red-minutes.json"
RM.sample(P, two, NOW); RM.sample(P, two, NOW + 10 * MIN)                                    # main: two red items, 40 minutes today
RM.sample(P2, {"s1": item(70)}, NOW); RM.sample(P2, {"s1": item(80)}, NOW + 10 * MIN)       # second: one red item, 20 minutes
v = RM.view(NOW + 10 * MIN)
b = v["boards"]
check("6 both boards are named, each with its own numbers", len(b) == 2 and sorted(x["today"] for x in b.values()) == [20.0, 40.0], v)
check("7 per board: red now, today and the three days before it, the time of the last sample",
      all(set(x) >= {"red_now", "today", "days", "sampled_at"} and len(x["days"]) == 4 for x in b.values()) and sorted(x["red_now"] for x in b.values()) == [1, 2], v)
mainb = [x for x in b.values() if x["today"] == 40.0][0]
check("7 the days run from today back: today's date first, then the three before", list(mainb["days"]) == ["2026-03-10", "2026-03-09", "2026-03-08", "2026-03-07"] and mainb["days"]["2026-03-10"] == 40.0
      and mainb["days"]["2026-03-09"] == 0.0 and mainb["sampled_at"] == NOW + 10 * MIN, mainb)
P2.unlink()
v = RM.view(NOW + 10 * MIN)
check("7 a board that was never sampled reads zero and says so", sorted(x["today"] for x in v["boards"].values()) == [0.0, 40.0] and [x["sampled_at"] for x in v["boards"].values() if x["today"] == 0.0] == [None], v)

# ---- 8. the file
P.unlink()
old = {(datetime.date(2026, 3, 10) - datetime.timedelta(days=d)).isoformat(): 5.0 for d in range(45)}
write(P, {"v": 1, "at": NOW - 10 * MIN, "red": 1, "days": old})
s = RM.sample(P, two, NOW)
check("8 the file keeps 30 days", len(s["days"]) == 30 and "2026-03-10" in s["days"] and "2026-02-09" in s["days"] and "2026-02-08" not in s["days"], sorted(s["days"])[:3])
for torn in ("{not json", "[]", json.dumps({"days": "x", "at": "y"}), json.dumps({"days": {"2026-03-10": "many", "bad": 3}, "at": NOW - 10 * MIN})):
    P.write_text(torn)
    try: s = RM.sample(P, two, NOW); ok = s["days"].get("2026-03-10") in (20.0, 20) and json.loads(P.read_text())["red"] == 2
    except Exception as e: ok = False; s = repr(e)
    check(f"8 a torn file ({torn[:20]}) reads as empty and is written whole", ok, s)
check("8 no temp file stays beside the file", sorted(p.name for p in P.parent.iterdir() if "red-minutes" in p.name) == ["red-minutes.json"], [p.name for p in P.parent.iterdir()])

# ---- 9. nothing written to an item, nobody told
for i, a in (("1", 90), ("2", 200), ("3", 10)):
    it = item(a); it["id"] = i; (T / f"store/a/{i}.json").write_text(json.dumps(it))
def tree(p): return {f.name: hashlib.sha256(f.read_bytes()).hexdigest() for f in sorted(p.glob("*/*.json"))}
before = tree(T / "store")
from stackshot.service import messaging as _messaging, audit_ticks as AT
from stackshot.web import server, wiring
sent = []
_messaging._message = lambda to, text, sender, auth="", origin="", fyi=False: (sent.append((to, text)), "delivered to " + to)[1]
P.unlink(missing_ok=True)
out = AT._red_minutes_tick(now=NOW)
out2 = AT._red_minutes_tick(now=NOW + 10 * MIN)
check("10 the tick samples the board's store into its own state file", out2 is not None and json.loads(P.read_text())["days"].get("2026-03-10") == 40.0 and json.loads(P.read_text())["red"] == 2, P.read_text() if P.exists() else "no file")
check("9 the store's files are byte for byte what they were and nothing was sent", tree(T / "store") == before and sent == [], (sent, tree(T / "store") == before))
_ro._RO = True
try:
    P.unlink(missing_ok=True); r = AT._red_minutes_tick(now=NOW)
    check("10 a read-only copy samples nothing and writes no file", r is None and not P.exists(), r)
finally: _ro._RO = False
_cfg.CFG["audit"]["enabled"] = False
try:
    AT._silence_tick()
    check("10 the audit tick samples even while the audit is off", P.exists())
finally: _cfg.CFG["audit"]["enabled"] = True
try: AT._red_minutes_tick(now=NOW, items={"x": "not an item"}); ok = True
except Exception as e: ok = False
check("10 the tick raises nothing on a store it cannot read", ok)

# ---- 14. a state file holding infinity (1e999) reads as a finite, well-formed record
inf_p = T / "inf-state.json"
inf_p.write_text('{"v": 1, "at": 1e999, "red": 1e999, "days": {"2026-03-10": 1e999, "2026-03-09": 5, "2026-03-08": -1e999}}')
try: rec = RM.load(inf_p); err = None
except Exception as e: rec = {}; err = repr(e)
check("14 load() of a file with 1e999 in red, days and at raises nothing and reads them as zero, the finite day kept", err is None and rec == {"v": 1, "at": 0.0, "red": 0, "days": {"2026-03-09": 5.0}}, (err, rec))
try: json.dumps(rec, allow_nan=False); ok = True
except ValueError: ok = False
check("14 the record loaded from such a file is JSON-clean (no infinity)", ok, rec)

# ---- 11. the machine-readable read
import subprocess
cli = subprocess.run([sys.executable, "-m", "stackshot.audit.audit", "red-minutes"], capture_output=True, text=True, cwd=STACK, env=dict(os.environ), timeout=120)
try: cj = json.loads(cli.stdout)
except ValueError: cj = {}
check("11 `audit.py red-minutes` prints the numbers as JSON, one entry per board", cli.returncode == 0 and len(cj.get("boards", {})) == 2 and "today" in list(cj["boards"].values())[0], (cli.returncode, cli.stdout[:200], cli.stderr[-200:]))
from starlette.testclient import TestClient
from stackshot.web import publish as _web_publish
from stackshot.web.tools import anchors as _wt_anchors, route as _wt_route
_web_publish._publish = _wt_anchors._publish = _wt_route._publish = lambda: None
with TestClient(server.mcp.http_app()) as c:
    r = c.get("/audit/status")
    check("11 GET /audit/status carries red_minutes, one entry per board", r.status_code == 200 and len(r.json().get("red_minutes", {}).get("boards", {})) == 2, r.text[:300])
    # ---- 12. the page
    now = time.time(); P.unlink(missing_ok=True)
    RM.sample(P, two, now)
    h = c.get("/audits").text
    w = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", re.sub(r"(?s)<(style|script)[^>]*>.*?</\1>", "", h)))
    check("12 the Audits page has the Red minutes table with a row for each board", "Red minutes" in w and h.count('class="rmrow"') == 2, w[:300])
    check("12 the table says the count red now and today's minutes for the board that was sampled", re.search(r'class="rmrow">.*?<td class="rmnow">2</td><td>20 min</td>', h) is not None, re.findall(r'class="rmrow">.*?</tr>', h))
    check("12 no error text on the page", not re.search(r"Traceback|undefined|\bNone\b|\bNaN\b", w), w)
    # ---- 13. a failing measure never takes the status or the page down
    real_view = RM.view
    def boom(*a_, **k_): raise RuntimeError("measure failed")
    RM.view = boom
    try:
        class _R:  # what a request that raised answers: a 500, so the checks below fail instead of the run
            status_code = 500; text = ""
            def json(self): return {}
        try: r = c.get("/audit/status")
        except Exception as e: r = _R(); r.text = repr(e)
        try: h = c.get("/audits")
        except Exception as e: h = _R(); h.text = repr(e)
    finally: RM.view = real_view
    check("13 with the measure failing, GET /audit/status still answers 200 and says so in red_minutes", r.status_code == 200 and r.json().get("red_minutes") == {"boards": {}, "error": "RuntimeError"} and "enabled" in r.json(), (r.status_code, r.text[:300]))
    check("13 with the measure failing, the Audits page still answers 200 and shows the no-red-minutes text", h.status_code == 200 and "No red minutes have been recorded yet." in h.text and 'class="rmrow"' not in h.text, (h.status_code, h.text[-300:]))

print(f"{len(ran) - len(fails)}/{len(ran)} checks passed")
sys.exit(1 if fails else 0)
