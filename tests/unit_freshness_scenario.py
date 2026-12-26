"""Scenario test for the unit freshness check (stackshot/tools/unit_freshness.py, units/stackshot-unit-freshness.{service,timer}.in, `running_commit` in /healthz?format=json):
fake units and commits, a local HTTP server for the real healthz read; no systemd, no live server, no network beyond loopback.

  1  fresh        every unit runs the last-good commit: nothing alarming; `unit_fresh n=<count>` once a day and not again the same day
  2  stale        a unit one commit behind, past the window: exactly one `unit_stale unit=<name> running=<sha> live=<sha> since=<time>` line and one notice; the next run says the line again and
                  sends no second notice; a unit that runs a commit ahead of last-good is fresh
  3  window       a unit younger than 10 minutes, behind or silent: no line, no notice
  4  unreachable  a unit that does not answer: `unit_unreachable`, never fresh; one that answers with no running_commit (older code): `unit_unchecked`, no alarm, no message; a flap is told once a day
  7  restart rule a unit behind last-good is stale only when a file that differs between the two is one deploy.sh restarts it for (`deploy.sh --restarts-for`): a test-only diff is fresh, a code diff is stale, a
                  board unit follows the same rule, and git or deploy.sh that cannot answer leaves the unit stale
  5  real read    the healthz read against a local server (running_commit read; a closed port or a redirect raises); 6 main() with a missing, empty or malformed last-good; the server module, the timer files and the installer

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
check("a unit that answers with no running_commit (older code) is unit_unchecked, never an alarm", "unit_unchecked unit=stackshot-board-b.service why=no_running_commit" in said and not any("unreachable unit=stackshot-board-b" in l for l in said), said)
check("one alarm (the refused one), one notice, exit 1, and never unit_fresh", sum(l.startswith("unit_unreachable") for l in said) == 1 and len(sent) == 1 and rc == 1 and not any("unit_fresh" in l for l in said), (said, sent, rc))
# the first deploy: every unit is days old and still on code from before the field
old = [U("stackshot.service", 5 * 86400.0), U("stackshot-board-a.service", 5 * 86400.0), U("stackshot-board-b.service", 5 * 86400.0)]
said, sent, rc = go(old, {u.name: "" for u in old}, T / "s4c.json")
check("the first run after install, every server old and answering with no running_commit: one unit_unchecked line each, no alarm, no message, exit 0",
      said == [f"unit_unchecked unit={u.name} why=no_running_commit" for u in old] and not sent and rc == 0, (said, sent, rc))
said, sent, rc = go(old, {u.name: "" for u in old}, T / "s4c.json", day_shift=600)
check("…the same day again: silent", said == [] and not sent and rc == 0, said)
said, sent, rc = go(old, {"stackshot.service": OSError("connection refused"), "stackshot-board-a.service": "", "stackshot-board-b.service": ""}, T / "s4d.json")
check("a refused connection past the window still raises exactly one unit_unreachable and one message",
      sum(l.startswith("unit_unreachable unit=stackshot.service why=connection_refused") for l in said) == 1 and len(sent) == 1 and rc == 1, (said, sent))
# a flap: unreachable, ok, unreachable again inside 24 hours
fl = [U("x.service")]
stf = T / "flap.json"
_, sent1, _ = go(fl, {"x.service": OSError("refused")}, stf)
_, sent2, _ = go(fl, {"x.service": LIVE[:12]}, stf, day_shift=600)
_, sent3, _ = go(fl, {"x.service": OSError("refused")}, stf, day_shift=1200)
_, sent4, _ = go(fl, {"x.service": OSError("refused")}, stf, day_shift=86400 + 100)
check("a unit that flaps between unreachable and fresh is told once in 24 hours, and again after them", (len(sent1), len(sent2), len(sent3), len(sent4)) == (1, 0, 0, 1), (sent1, sent2, sent3, sent4))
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

class R(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path.startswith("/healthz"):
            self.send_response(302); self.send_header("Location", "/elsewhere"); self.send_header("Content-Length", "0"); self.end_headers()
        else:
            b = json.dumps({"running_commit": LIVE[:12]}).encode()
            self.send_response(200); self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)

    def log_message(self, *a): pass


srv = http.server.HTTPServer(("127.0.0.1", 0), R)
threading.Thread(target=srv.serve_forever, daemon=True).start()
try:
    got = UF.real_fetch(UF.Unit("u", OLD, srv.server_address[1])); raised = False
except (OSError, ValueError):
    raised = True
srv.shutdown(); srv.server_close()
check("a redirect is not followed: a 3xx raises (unreachable)", raised)


class Old(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        b = json.dumps({"ok": True, "commit": "f" * 12}).encode()
        self.send_response(200); self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)

    def log_message(self, *a): pass


srv = http.server.HTTPServer(("127.0.0.1", 0), Old)
threading.Thread(target=srv.serve_forever, daemon=True).start()
check("an older server's answer (no running_commit) reads as an empty commit, not an error", UF.real_fetch(UF.Unit("u", OLD, srv.server_address[1])) == "")
srv.shutdown(); srv.server_close()

# ---- 6. main() and the last-good record
import io, contextlib
good = T / "good"
for label, body, ok in (("missing", None, False), ("empty", "", False), ("blank lines", "\n\n", False), ("malformed", "not-a-sha\n", False), ("two words", LIVE + " " + BEHIND + "\n", False), ("40 hex with a trailing newline", LIVE + "\n", True), ("short sha", "abc1234\n", True)):
    p = T / ("rec-" + label.replace(" ", "_"))
    if body is not None:
        p.write_text(body)
    check(f"read_live: {label}", (UF.read_live(p) is not None) == ok and (not ok or UF.read_live(p) == body.strip()), UF.read_live(p))
    if not ok:
        msgs = []; buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = UF.main([], record=p, notify=msgs.append)
        check(f"main with a {label} last-good record: exit 1, says unit_unchecked, sends nothing", rc == 1 and buf.getvalue().startswith("unit_unchecked why=no_readable_last-good_record") and not msgs, (rc, buf.getvalue(), msgs))
check("main refuses an argument it does not know (exit 2)", UF.main(["--nope"]) == 2)

pages = (pathlib.Path(STACK) / "stackshot/web/routes/board_pages.py").read_text(encoding="utf-8")
check("the server reads its running commit once at load, never per request", re.search(r"(?m)^_RUNNING_COMMIT = _version\.head_short\(_HERE\)", pages) and '"running_commit": _RUNNING_COMMIT' in pages)
tm = (pathlib.Path(STACK) / "units/stackshot-unit-freshness.timer.in").read_text(encoding="utf-8")
sv = (pathlib.Path(STACK) / "units/stackshot-unit-freshness.service.in").read_text(encoding="utf-8")
check("the timer is every 10 minutes and starts the service; the service runs the module as a oneshot with the labels of the other timers' services",
      "\nOnUnitActiveSec=10min\n" in tm and "\nOnActiveSec=15min\n" in tm and "OnBootSec" not in tm and "\nUnit=stackshot-unit-freshness.service\n" in tm and "\nType=oneshot\n" in sv and "X-Runs-With=servers" in sv and "X-Model-Lane=none" in sv
      and re.search(r"(?m)^ExecStart=@UV@ run --project @CHECKOUT@ --locked python -m stackshot.tools.unit_freshness$", sv))
ins = (pathlib.Path(STACK) / "install.sh").read_text(encoding="utf-8")
check("install.sh lists both files and arms the timer", "stackshot-unit-freshness.service stackshot-unit-freshness.timer" in ins and "enable --now --quiet stackshot-unit-freshness.timer" in ins)

# ---- 7. behind, but the release restarted nothing for the unit (deploy.sh's file rules, `deploy.sh --restarts-for`)
import subprocess
def go_r(units, reports, restarts, state):
    said, sent = [], []
    rc = UF.run(live=LIVE, units=units, fetch=lambda u: reports[u.name], ancestor=ancestor, state=state, notify=sent.append, say=said.append, now=NOW, tz=dt.timezone.utc, restarts=restarts)
    return said, sent, rc


calls = []
def no_restart(unit, running, live): calls.append(unit); return False
def needs_restart(unit, running, live): return True
def cannot_say(unit, running, live): return None
rep = {u.name: BEHIND[:12] for u in us}
said, sent, rc = go_r(us, rep, no_restart, T / "s7a.json")
check("behind with a diff that restarts nothing: every unit, a board unit too, is fresh; no alarm, no message", said == ["unit_fresh n=3"] and not sent and rc == 0 and sorted(calls) == sorted(u.name for u in us), (said, sent, rc, calls))
said, sent, rc = go_r(us, rep, needs_restart, T / "s7b.json")
check("behind with a diff that needs the restart: stale, one line per unit, unchanged text", len(said) == 3 and all(re.fullmatch(r"unit_stale unit=\S+ running=b{12} live=a{12} since=\S+", l) for l in said) and len(sent) == 3 and rc == 1, (said, sent))
said, sent, rc = go_r(us, rep, cannot_say, T / "s7c.json")
check("behind and the rule cannot say (None): stale, as before", len(said) == 3 and rc == 1, said)
said, sent, rc = go_r(us, rep, None, T / "s7d.json")
check("no restart rule given: stale, as before", len(said) == 3 and rc == 1, said)
said, sent, rc = go_r([U("stackshot-board-a.service", YOUNG)], {"stackshot-board-a.service": BEHIND[:12]}, needs_restart, T / "s7e.json")
check("inside the window the restart rule changes nothing", said == [] and rc == 0, said)
# the real rule: a throwaway repo holding this tree's deploy.sh
rt = T / "repo"; rt.mkdir()
def g(*a):
    return subprocess.run(["git", "-C", str(rt), "-c", "user.name=t", "-c", "user.email=t@example.invalid", "-c", "commit.gpgsign=false", *a], capture_output=True, text=True, timeout=60)
g("init", "-q")
(rt / "deploy.sh").write_bytes((pathlib.Path(STACK) / "deploy.sh").read_bytes())
(rt / "units").mkdir(); (rt / "units/restart-map.toml").write_bytes((pathlib.Path(STACK) / "units/restart-map.toml").read_bytes())
for rel in ("tests/x.json", "docs/a.md", "stackshot/web/m.py", "stackshot/fleet/puller.py"):
    (rt / rel).parent.mkdir(parents=True, exist_ok=True); (rt / rel).write_text("0\n")
g("add", "-A"); g("commit", "-q", "-m", "base")
base = g("rev-parse", "HEAD").stdout.strip()
def commit_touching(*rels):
    for rel in rels:
        (rt / rel).write_text(((rt / rel).read_text() if (rt / rel).exists() else "") + "1\n")
    g("add", "-A"); g("commit", "-q", "-m", "next")
    return g("rev-parse", "HEAD").stdout.strip()
c_test = commit_touching("tests/x.json", "docs/a.md")
c_code = commit_touching("stackshot/web/m.py")
c_pull = commit_touching("stackshot/fleet/puller.py")
R = UF.real_restarts(rt)
check("real rule: a test-and-docs diff restarts no server unit", R("stackshot.service", base, c_test) is False and R("stackshot-board-a.service", base, c_test) is False)
check("real rule: a diff with a server module restarts the main unit and a board unit", R("stackshot.service", c_test, c_code) is True and R("stackshot-board-a.service", c_test, c_code) is True)
check("real rule: a diff that spans a test file and a code file restarts", R("stackshot.service", base, c_code) is True)
check("real rule: a puller-only diff restarts no server unit (the puller is not one)", R("stackshot.service", c_code, c_pull) is False)
check("real rule: an unknown commit is None (git cannot diff it)", R("stackshot.service", "d" * 12, c_code) is None)
check("real rule: a root without deploy.sh is None", UF.real_restarts(T / "nowhere")("stackshot.service", base, c_test) is None)
(rt / "deploy.sh").write_text("#!/bin/bash\nexit 3\n")
check("real rule: a deploy.sh that fails is None, never 'restarts nothing'", UF.real_restarts(rt)("stackshot.service", base, c_test) is None)
dsh = pathlib.Path(STACK) / "deploy.sh"
out = subprocess.run(["bash", str(dsh), "--restarts-for"], input=b"stackshot/web/m.py\nunits/stackshot-puller.service.in\n", capture_output=True, timeout=60)
check("deploy.sh --restarts-for lists the units' flags, one per line, and exits 0", out.returncode == 0 and out.stdout.decode().split() == ["server", "minute", "puller", "door", "signin"], out)
out = subprocess.run(["bash", str(dsh), "--restarts-for"], input=b"", capture_output=True, timeout=60)
check("deploy.sh --restarts-for with no files prints nothing", out.returncode == 0 and out.stdout == b"", out)
out = subprocess.run(["bash", str(dsh), "--restarts-for"], input=b"stackshot/web/i18n_catalog.json\n", capture_output=True, timeout=60)
check("deploy.sh --restarts-for: the i18n catalog alone restarts the server, its minute runner and the units that follow the server (the loader reads it once at import)", out.returncode == 0 and out.stdout.decode().split() == ["server", "minute", "door", "signin"], out)
out = subprocess.run(["bash", str(dsh), "--restarts-for"], input=b"stackshot/core/theme.css\n", capture_output=True, timeout=60)
check("deploy.sh --restarts-for: the colors file alone restarts the server, its minute runner and the units that follow the server (core/theme.py reads it once at import)", out.returncode == 0 and out.stdout.decode().split() == ["server", "minute", "door", "signin"], out)
out = subprocess.run(["bash", str(dsh), "--restarts-for"], input=b"stackshot/core/frontdoor_splitter_config.py\n", capture_output=True, timeout=60)
check("deploy.sh --restarts-for: the splitter's config module restarts the splitter (it renders the Caddyfile and the splitter has no reload), with the server rules of any other module", out.returncode == 0 and out.stdout.decode().split() == ["server", "minute", "door", "signin", "splitter"], out)

# a commit is read from the site (running_commit): it is hex of 4 to 64 characters or it never reaches git, and it is never taken for an option
(rt / "deploy.sh").write_bytes((pathlib.Path(STACK) / "deploy.sh").read_bytes())
PWN = T / "pwn-uf"
for bad in ("-x", f"--output={PWN}", "unknown", "abc", "a" * 65, "", "abc def", "abc\n"):
    check(f"real rule: running {bad[:20]!r} is not a commit, restarts says None (git cannot say), not False", UF.real_restarts(rt)("stackshot.service", bad, c_test) is None)
    check(f"real rule: {bad[:20]!r} as the live commit gives None", UF.real_restarts(rt)("stackshot.service", base, bad) is None)
    check(f"real ancestor: {bad[:20]!r} on either side is None", UF.real_ancestor(rt)(bad, c_test) is None and UF.real_ancestor(rt)(base, bad) is None)
check("a hostile commit never reaches git: the --output file was not written", not PWN.exists())
check("real rule: valid short and full hex still answer", UF.real_restarts(rt)("stackshot.service", base[:7], c_code[:7]) is True and UF.real_ancestor(rt)(base, c_code) is True and UF.real_ancestor(rt)(c_code, base) is False)

print(("ok" if not fails else "FAILED") + f": unit freshness scenario, {len(ran)} checks" + (f", {len(fails)} failed" if fails else "")); sys.stdout.flush(); os._exit(1 if fails else 0)
