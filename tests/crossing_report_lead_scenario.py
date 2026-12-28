"""Scenario test: the daily crossings line reaches the lead agent of the project it is addressed to, never a front agent or a member, and names the first board as readers know it.

A temporary board with a stored lead, a builder-only project and a front-only project. Nothing real is read or written, and nothing is sent: `client.message` is a stand-in.

    tests/run-suite crossing_report_lead   -> exit 0 / 1"""
import datetime as dt, json, os, pathlib, re, sys

SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
sys.path.insert(0, SCR); sys.path.insert(0, STACK)
import _instance, _scratch, _stored_roles

T = pathlib.Path(_scratch.mkdtemp(prefix="crossing-lead-"))       # locked while it runs, removed when the run ends (pass or fail)
fails: list = []; ran: list = []


def check(name, cond, got=None):
    ran.append(name)
    if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:900]}" if got is not None else ""))


toml = _instance.apply(_instance.base_toml(), owner=True)
toml = toml.replace('session_links = "~/.local/state/salamander/fleet"', 'session_links = ""', 1)
for key, val in (("repo", T), ("store", T / "store"), ("markdown", T / "board.md"), ("brain", T / "brain"), ("state", T / "state"),
                 ("secrets", T / "secrets"), ("project_touch", T / "touch"), ("rules", T / "RULES.md"), ("timezone", "Asia/Seoul")):
    toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
for d in ("store", "state", "brain/projects", "secrets", "touch", "home"): (T / d).mkdir(parents=True)
(T / "stackshot.toml").write_text(toml + f'\n[behind_frontdoor]\nboard_name = "acme-dev"\n[board_create]\nboards_dir = "{T / "boards"}"\n', encoding="utf-8")
(T / "store/next-id").write_text("10")
(T / "store/projects.json").write_text(json.dumps({"pages": {
    "projects/alpha": {"agents": {"alpha-front": "talks with the owner"}, "back_agents": {"alpha-lead": "leads", "alpha-builder": "builds"}},
    "projects/beta": {"back_agents": {"beta-builder": "builds"}},
    "projects/gamma": {"agents": {"gamma-front": "talks with the owner"}}}}), encoding="utf-8")
_stored_roles.write(T / "store", {"projects/alpha": {"alpha-lead": "lead", "alpha-builder": "builder"}, "projects/beta": {"beta-builder": "builder"}, "projects/gamma": {}})
os.environ.update(STACKSHOT_CONFIG=str(T / "stackshot.toml"), STACKSHOT_AUTH="off", STACKSHOT_FLEET_DIR=str(T / "fleet"), HOME=str(T / "home"))

from stackshot.core import access_log, config as _cfg
from stackshot.fleet import client
from stackshot.tools import crossing_report as cr

sent: list = []
client.message = lambda to, text, sender, **kw: (sent.append((to, text, kw)), (200, "ok"))[1]

SEOUL = _cfg.tz()
DAY, QUIET = dt.date(2026, 3, 2), dt.date(2026, 3, 4)
access_log._now = lambda: dt.datetime.combine(DAY, dt.time(12), SEOUL).timestamp()
access_log.event("cross_board_request", "ok", actor="visitor", board="main", tool="message", detail={"to": "mine", "from_board": "main"})
access_log.event("agent_key_refused", "refused", actor="visitor", board="main", reason="other-board")


def report(to, day=DAY, state="sent"):
    sent.clear()
    return cr.run(day=day, cfg={"enabled": True, "to": to, "sender": "stackshot crossing report"}, state=T / f"{state}.json")


res = report("projects/alpha", state="a")
check("a project's line goes to its stored lead", res["sent"] and [s[0] for s in sent] == ["alpha-lead"], (res, sent))
check("it still asks nothing", sent and sent[0][2].get("fyi") is True, sent)
line = sent[0][1] if sent else ""
check("the line names the first board as readers know it", "visitor of acme-dev to mine on acme-dev" in line and "visitor on acme-dev (other-board)" in line and not re.search(r"\bmain\b", line), line)

res = report("projects/beta", state="b")
check("a project with no stored lead: its builder", res["sent"] and [s[0] for s in sent] == ["beta-builder"], (res, sent))

pid = next(p for p, e in json.loads((T / "store/project-record.json").read_text())["projects"].items() if e["page"] == "projects/beta")
res = report(pid, state="i")
check("a project named by its id: its lead", res["sent"] and [s[0] for s in sent] == ["beta-builder"], (res, sent))

for name, to in (("a front-only project", "projects/gamma"), ("a front agent the settings name", "alpha-front"), ("a member", "Oliver")):
    res = report(to, state="n")
    check(f"{name}: nothing is sent and the day stays unsent", not res["sent"] and not sent and res["why"].startswith("not sent:") and not (T / "n.json").exists(), (res, sent))

res = report("projects/alpha", day=QUIET, state="q")
check("a quiet day sends nothing", not res["sent"] and res["why"] == "nothing crossed" and not sent, (res, sent))

sent.clear()
cr.report_failure(DAY, RuntimeError("x"), cfg={"enabled": True, "to": "projects/alpha", "sender": "s"}, state=T / "f.json")
check("a failed run's line goes to the lead too", [s[0] for s in sent] == ["alpha-lead"], sent)

check("an unreadable first board is named as readers know it", "log of acme-dev" in cr.build(DAY, [], ["main"]), cr.build(DAY, [], ["main"]))

print(("ok" if not fails else "FAILED") + f": crossing report lead scenario, {len(ran)} checks" + (f", {len(fails)} failed" if fails else ""))
sys.exit(1 if fails else 0)
