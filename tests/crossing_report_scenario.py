"""Scenario test: a refusal of the board rule leaves one access-log line, and the daily crossings report (stackshot/tools/crossing_report.py) sends one line on a day with a crossing or a refusal, and none on a quiet day.

A temporary main board and a second board (`beta`, a folder of `[board_create] boards_dir`), each with its own state. The log's clock is pinned to midday of fixed days, so no run depends on the day it is run.
Nothing real is read or written, and nothing is sent: the delivery is a fake.

    tests/run-suite crossing_report   -> exit 0 / 1"""
import contextlib, datetime as dt, io, json, os, pathlib, re, sys

SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
sys.path.insert(0, SCR); sys.path.insert(0, STACK)
import _env, _instance, _scratch

T = pathlib.Path(_scratch.mkdtemp(prefix="crossings-"))       # locked while it runs, removed when the run ends (pass or fail)
fails: list = []; ran: list = []


def check(name, cond, got=None):
    ran.append(name)
    if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:900]}" if got is not None else ""))


def config(root, extra=""):
    t = _instance.apply(_instance.base_toml(), owner=True)
    t = t.replace('session_links = "~/.local/state/salamander/fleet"', 'session_links = ""', 1)
    for key, val in (("repo", root), ("store", f"{root}/store"), ("markdown", f"{root}/board.md"), ("brain", f"{root}/brain"), ("state", f"{root}/state"),
                     ("secrets", f"{root}/secrets"), ("project_touch", f"{root}/touch"), ("rules", f"{root}/RULES.md"), ("timezone", "Asia/Seoul")):
        t, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', t); assert n == 1, key
    t, n = re.subn(r'(?m)^# mode = "off"(?=\s+# "off" \(the default\): nothing\. "observe": a write)', 'mode = "enforce"', t); assert n == 1, "agent_keys mode"
    for d in ("store/a", "state", "brain/projects", "secrets", "touch"): (root / d).mkdir(parents=True)
    (root / "store/next-id").write_text("10")
    (root / "stackshot.toml").write_text(t + extra, encoding="utf-8")


main_root, beta_root = T / "main", T / "boards/beta"
config(main_root, f'\n[board_create]\nboards_dir = "{T / "boards"}"\n')
config(beta_root)
os.environ.update(STACKSHOT_CONFIG=str(main_root / "stackshot.toml"), STACKSHOT_AUTH="off", STACKSHOT_FLEET_DIR=str(T / "fleet"), HOME=str(T / "home")); (T / "home").mkdir()

from fastmcp.exceptions import ToolError
from stackshot.core import access_log, config as _cfg
from stackshot.service import agent_keys, gates

SEOUL = _cfg.tz()
DAY, QUIET = dt.date(2026, 3, 1), dt.date(2026, 3, 3)      # DAY is the first of a month: in UTC its first nine hours are in February's file


def at(day, hour=12):
    _env.clock(lambda: dt.datetime.combine(day, dt.time(hour), SEOUL).timestamp(), "access_log")


def lines():
    d = main_root / "state/access"
    return [json.loads(l) for f in sorted(d.glob("*.jsonl")) for l in f.read_text().splitlines()] if d.is_dir() else []


world = agent_keys.World(board="main", board_of={"mine": "main", "visitor": "beta"}.get, is_person=lambda _: False)


def refused_call(sender):
    try:
        with contextlib.redirect_stderr(io.StringIO()):
            agent_keys.check("update", {"sender": sender, "item_id": "1", "description": "- SECRET-TEXT of the call"}, world=lambda: world)
    except ToolError:
        return True
    return False


# ---------------------------------------------------------------- 1. every refusal of the board rule leaves one line, with no content
at(DAY, 3)                                   # 03:00 in Seoul: still the last day of February in UTC
before = len(lines())
check("enforce refuses another board's write", refused_call("visitor"))
got = lines()[before:]
check("a refusal writes exactly one access-log line", len(got) == 1, got)
check("the line names the sender, the board, the rule and the tool", got and (got[0]["event"], got[0]["outcome"], got[0]["actor"], got[0]["board"], got[0]["reason"], got[0].get("tool")) ==
      ("agent_key_refused", "refused", "visitor", "main", "other-board", "update"), got)
check("the line holds none of the call's text", "SECRET-TEXT" not in json.dumps(got), got)

at(DAY, 10)
before = len(lines())
real = gates.other_board_refusal
gates.other_board_refusal = lambda value: "Refused: project projects/theirs is on board beta"
try:
    with contextlib.redirect_stderr(io.StringIO()):
        gates.gate_metadata({"owner": "visitor", "project": "theirs"}, creating=True, sender="visitor")
    refused = False
except ToolError:
    refused = True
finally:
    gates.other_board_refusal = real
got = lines()[before:]
check("a create that names another board's project is refused and writes exactly one line", refused and len(got) == 1 and (got[0]["event"], got[0]["actor"], got[0]["reason"], got[0].get("tool")) == ("board_refused", "visitor", "other-board-project", "create"), got)

# ---------------------------------------------------------------- 2. the report
try:
    from stackshot.tools import crossing_report as cr
except ImportError as e:
    check("the crossings report exists", False, e)
    print(f"FAILED: crossing report scenario, {len(ran)} checks, {len(fails)} failed"); sys.exit(1)

# the lines the request path writes (event `cross_board_request`), a write observe mode let through on the second board, and lines that count for nothing
at(DAY, 11)
access_log.event("cross_board_request", "ok", actor="visitor", board="main", tool="message", detail={"to": "mine", "mover": "mine", "from_board": "beta", "item": "main#10"})
access_log.event("cross_board_request", "refused", actor="visitor", board="main", reason="skipped-front", tool="message", detail={"to": "other", "front": "mine", "from_board": "beta"})
access_log.event("cross_board_request", "observed", actor="early", board="main", reason="skipped-front", tool="message", detail={"to": "other", "front": "mine", "from_board": "beta", "refused_from": "2026-12-30"})
at(DAY, 12)
access_log.event("cross_board_request", "error", actor="visitor", board="main", reason="not-filed", tool="message", detail={"to": "mine", "from_board": "beta"})
for quiet_day in (DAY, QUIET):
    at(quiet_day, 13)
    access_log.event("agent_key_shadow", "observed", actor="visitor", board="main", reason="cross-board-message", tool="message")      # a note
    access_log.event("agent_key_refused", "refused", actor="?", board="main", reason="key-unknown")                                  # a sign-in, no board rule
    access_log.event("signin", "ok", actor="a@example.com", board="main")
at(DAY, 23)
(beta_root / "state/access").mkdir(parents=True)
(beta_root / "state/access/2026-03.jsonl").write_text('not json\n{"ts":"2026-03-01T01:00:00Z","event":"agent_key_shadow","outcome":"refused","actor":"mine","board":"beta","reason":"other-board"}\n'
                                                     '{"ts":"2026-03-02T01:00:00Z","event":"agent_key_refused","outcome":"refused","actor":"nextday","board":"beta","reason":"other-board"}\n')

sent: list = []


def deliver(to, text, sender):
    sent.append((to, text, sender))
    return True, "[200] ok"


def report(day, **kw):
    return cr.run(now=dt.datetime.combine(day + dt.timedelta(days=1), dt.time(12), SEOUL).timestamp(), deliver=kw.pop("deliver", deliver), **kw)


res = report(DAY)
check("a day with crossings sends exactly one message of one line", res["sent"] and len(sent) == 1 and "\n" not in sent[0][1], (res, sent))
line = sent[0][1] if sent else ""
want = ["Cross-board, 2026-03-01 (KST): 2 requests, 1 request not filed, 3 refusals, 1 write let through", "not filed: visitor of beta to mine on main", "request: visitor of beta to mine on main", "request: early of beta to other on main, not through the front", "refused: visitor on main (other-board)",
        "refused: visitor on main (other-board-project)", "refused: visitor of beta on main (skipped-front)", "let through: mine on beta"]
check("the line matches the day's crossings exactly", sorted(line.split("; ")) == sorted(want), line)
check("the line goes to [audit] summary_to", sent and sent[0][0] == _cfg.audit_summary_to() and sent[0][2] == "stackshot crossing report", sent)
check("a day is sent once", report(DAY)["why"] == "already sent" and len(sent) == 1, sent)

sent.clear()
res = report(QUIET)
check("a quiet day sends nothing", not res["sent"] and res["why"] == "nothing crossed" and not sent and not res["text"], (res, sent))

FAILED_ONLY = dt.date(2026, 3, 5)
at(FAILED_ONLY)
for _ in range(2):
    access_log.event("cross_board_request", "error", actor="visitor", board="main", reason="not-filed", tool="message", detail={"to": "mine", "from_board": "beta"})
sent.clear()
res = report(FAILED_ONLY)
check("a day with only requests not filed still sends its line", res["sent"] and sent and sent[0][1] == "Cross-board, 2026-03-05 (KST): 2 requests not filed; not filed: visitor of beta to mine on main x2", (res, sent))

res = report(DAY, force=True, deliver=lambda *a: (False, "[503] down"))
check("a delivery that fails is not a success", not res["sent"] and res["why"] == "[503] down", res)

(beta_root / "state/access/2026-03.jsonl").unlink(); (beta_root / "state/access/2026-03.jsonl").mkdir()      # a log that cannot be read
sent.clear()
res = report(QUIET, force=True)
check("a log that cannot be read is said, not passed off as quiet", len(sent) == 1 and "could not read the log of beta" in sent[0][1], (res, sent))

sent.clear()
for _ in range(2):
    cr.report_failure(QUIET, RuntimeError("x"), deliver=deliver)
check("a failed run says so once", len(sent) == 1 and "failed (RuntimeError)" in sent[0][1], sent)

real_run = cr.run
cr.run = lambda **kw: (_ for _ in ()).throw(RuntimeError("boom"))
real_report, seen = cr.report_failure, []
cr.report_failure = lambda day, e: seen.append((day, e.__class__.__name__))
with contextlib.redirect_stderr(io.StringIO()):
    rc = cr.main(["run", "--day", "2026-03-01"])
cr.run, cr.report_failure = real_run, real_report
check("a run that raises exits 1 and reports its failure", rc == 1 and seen == [(DAY, "RuntimeError")], (rc, seen))

print(("ok" if not fails else "FAILED") + f": crossing report scenario, {len(ran)} checks" + (f", {len(fails)} failed" if fails else ""))
sys.exit(1 if fails else 0)
