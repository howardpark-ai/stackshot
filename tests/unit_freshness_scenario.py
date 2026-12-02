"""Scenario test for the unit freshness check (stackshot/tools/unit_freshness.py, units/stackshot-unit-freshness.{service,timer}.in, `running_commit` in /healthz?format=json):
fake units and commits, a local HTTP server for the real healthz read; no systemd, no live server, no network beyond loopback.

  1  fresh        every unit runs the last-good commit: nothing alarming; `unit_fresh n=<count>` once a day and not again the same day
  2  stale        a unit one commit behind, past the window: exactly one `unit_stale unit=<name> running=<sha> live=<sha> since=<time>` line and one notice; the next run says the line again and
                  sends no second notice; a unit that runs a commit ahead of last-good is fresh
  3  window       a unit younger than 10 minutes, behind or silent: no line, no notice
  4  unreachable  a unit that does not answer, or answers with no running_commit: `unit_unreachable`, never counted fresh, never `unit_fresh`
  5  real read    the healthz read against a local server (running_commit read; a closed port is unreachable); the server module reads running_commit once, the timer and service files exist, the installer lists them

    tests/run-suite unit_freshness        -> exit 0 / 1"""
import datetime as dt, http.server, json, os, pathlib, re, socket, sys, threading

SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _scratch
sys.path.insert(0, STACK)
from stackshot.tools import unit_freshness as UF

T = pathlib.Path(_scratch.mkdtemp(prefix="unitfreshtest-"))
ran, fails = [], []


def check(name, cond, got=None):
    ran.append(name)
    if not cond:
        fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:900]}" if got is not None else ""), flush=True)


LIVE = "a" * 40
BEHIND = "b" * 40
AHEAD = "c" * 40
NOW = dt.datetime(2026, 12, 2, 12, 0, tzinfo=dt.timezone.utc).timestamp()
OLD, YOUNG = 3 * 3600.0, 120.0
HIST = {(BEHIND, LIVE): True, (LIVE, AHEAD): True}      # (a, b): a is an ancestor of b


def ancestor(a, b): return any(b.startswith(y[:12]) and a.startswith(x[:12]) for (x, y), ok in HIST.items() if ok)      # git takes a short commit as it takes a long one


def go(units, reports, state, day_shift=0):
    """One run with fake units; reports: unit name -> commit (a str), or an exception to raise. -> (lines said, notices sent, exit code)."""
    said, sent = [], []

    def fetch(u):
        r = reports[u.name]
        if isinstance(r, Exception):
            raise r
        return r
    rc = UF.run(live=LIVE, units=units, fetch=fetch, ancestor=ancestor, state=state, notify=sent.append, say=said.append, now=NOW + day_shift, tz=dt.timezone.utc)
    return said, sent, rc


def U(name, age=OLD): return UF.Unit(name, age, 1000)


# ---- 1. fresh
st = T / "s1.json"
us = [U("stackshot.service"), U("stackshot-board-a.service"), U("stackshot-board-b.service")]
rep = {u.name: LIVE[:12] for u in us}
said, sent, rc = go(us, rep, st)
check("all fresh: one unit_fresh line with the count, no notice, exit 0", said == ["unit_fresh n=3"] and not sent and rc == 0, (said, sent, rc))
said, sent, rc = go(us, rep, st, day_shift=3600)
check("the same day again: nothing at all", said == [] and not sent and rc == 0, said)
said, sent, rc = go(us, rep, st, day_shift=86400)
check("the next day: unit_fresh again", said == ["unit_fresh n=3"], said)
check("nothing alarming in a fresh run", not any(w in l for l in said for w in ("stale", "unreachable")), said)

# ---- 2. stale
st = T / "s2.json"
rep = {"stackshot.service": LIVE[:12], "stackshot-board-a.service": BEHIND[:12], "stackshot-board-b.service": AHEAD[:12]}
said, sent, rc = go(us, rep, st)
want = f"unit_stale unit=stackshot-board-a.service running={BEHIND[:12]} live={LIVE[:12]} since=2026-12-02T09:00:00+00:00"
check("a unit one commit behind, past the window: exactly one unit_stale line, in the shape the docs give", said == [want] and rc == 1, said)
check("…and exactly one notice, the same line", sent == [want], sent)
check("…a unit ahead of last-good is not stale, and no unit_fresh is said beside an alarm", "unit_fresh" not in " ".join(said) and "board-b" not in " ".join(said), said)
said, sent, rc = go(us, rep, st, day_shift=600)
check("ten minutes later, still behind: the line is said again, no second notice", said == [want.replace("since=2026-12-02T09:00:00", "since=2026-12-02T09:10:00")] and sent == [], (said, sent))
said, sent, rc = go(us, rep, st, day_shift=86400 + 600)
check("a day later, still behind: the notice is sent again", len(sent) == 1, sent)
rep2 = dict(rep, **{"stackshot-board-a.service": "d" * 12})
said, sent, rc = go(us, rep2, T / "s2b.json")
check("a commit git does not place in the history counts as stale", len(said) == 1 and said[0].startswith("unit_stale unit=stackshot-board-a.service running=" + "d" * 12), said)

# ---- 3. window
st = T / "s3.json"
young = [U("stackshot.service", YOUNG), U("stackshot-board-a.service", YOUNG), U("stackshot-board-b.service", 599)]
said, sent, rc = go(young, {"stackshot.service": BEHIND[:12], "stackshot-board-a.service": OSError("refused"), "stackshot-board-b.service": ""}, st)
check("units inside the 10 minute window, behind or silent: no line, no notice, exit 0", said == [] and not sent and rc == 0, (said, sent))
said, sent, rc = go([U("x.service", 601)], {"x.service": BEHIND[:12]}, T / "s3b.json")
check("just past the window: the alarm", len(said) == 1 and said[0].startswith("unit_stale unit=x.service"), said)

# ---- 4. unreachable
st = T / "s4.json"
rep = {"stackshot.service": LIVE[:12], "stackshot-board-a.service": OSError("connection refused"), "stackshot-board-b.service": ""}
said, sent, rc = go(us, rep, st)
check("a unit that does not answer: one unit_unreachable line with the reason",
      any(re.fullmatch(r"unit_unreachable unit=stackshot-board-a.service why=connection_refused since=2026-12-02T09:00:00\+00:00", l) for l in said), said)
check("a unit that answers with no running_commit: unit_unreachable too", any(l.startswith("unit_unreachable unit=stackshot-board-b.service why=") for l in said), said)
check("two alarms, two notices, exit 1, and never unit_fresh", len(said) == 2 and len(sent) == 2 and rc == 1 and not any("unit_fresh" in l for l in said), (said, sent, rc))
said, sent, rc = go([U("stackshot.service", None)], {"stackshot.service": OSError("down")}, T / "s4b.json")
check("a unit with no known start time is outside the window: reported", len(said) == 1 and "since=unknown" in said[0], said)

# ---- 5. the real read
class H(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        assert self.path == "/healthz?format=json", self.path
        b = json.dumps({"ok": True, "commit": "f" * 12, "running_commit": BEHIND[:12]}).encode()
        self.send_response(200); self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)

    def log_message(self, *a): pass


srv = http.server.HTTPServer(("127.0.0.1", 0), H)
threading.Thread(target=srv.serve_forever, daemon=True).start()
check("the real read returns running_commit (not commit)", UF.real_fetch(UF.Unit("u", OLD, srv.server_address[1])) == BEHIND[:12])
srv.shutdown(); srv.server_close()
s = socket.socket(); s.bind(("127.0.0.1", 0)); closed = s.getsockname()[1]; s.close()
try:
    UF.real_fetch(UF.Unit("u", OLD, closed)); raised = False
except (OSError, ValueError):
    raised = True
check("a closed port raises, which judge reports as unreachable", raised)
try:
    UF.real_fetch(UF.Unit("u", OLD, None)); raised = False
except ValueError:
    raised = True
check("an unreadable port is unreachable too", raised)

pages = (pathlib.Path(STACK) / "stackshot/web/routes/board_pages.py").read_text(encoding="utf-8")
check("the server reads its running commit once at load, never per request", re.search(r"(?m)^_RUNNING_COMMIT = _version\.head_short\(_HERE\)", pages) and '"running_commit": _RUNNING_COMMIT' in pages)
tm = (pathlib.Path(STACK) / "units/stackshot-unit-freshness.timer.in").read_text(encoding="utf-8")
sv = (pathlib.Path(STACK) / "units/stackshot-unit-freshness.service.in").read_text(encoding="utf-8")
check("the timer is every 10 minutes and starts the service; the service runs the module as a oneshot with the labels of the other timers' services",
      "\nOnUnitActiveSec=10min\n" in tm and "\nUnit=stackshot-unit-freshness.service\n" in tm and "\nType=oneshot\n" in sv and "X-Runs-With=servers" in sv and "X-Model-Lane=none" in sv
      and re.search(r"(?m)^ExecStart=@UV@ run --project @CHECKOUT@ --locked python -m stackshot.tools.unit_freshness$", sv))
ins = (pathlib.Path(STACK) / "install.sh").read_text(encoding="utf-8")
check("install.sh lists both files and arms the timer", "stackshot-unit-freshness.service stackshot-unit-freshness.timer" in ins and "enable --now --quiet stackshot-unit-freshness.timer" in ins)

print(("ok" if not fails else "FAILED") + f": unit freshness scenario, {len(ran)} checks" + (f", {len(fails)} failed" if fails else "")); sys.stdout.flush(); os._exit(1 if fails else 0)
