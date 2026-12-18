"""Scenario test for the fallback taker (service/fleet_events.fallback_taker, used by fleet_builder and pane_recovery._recovery_target) and the audit's no-operator finding
(audit_checks.operator_findings). A stall must never end at nobody while a running session exists. Fixture registry and heartbeats, lookups of keeper and lead replaced, no network.

  1  the chain: a healthy operator is taken as before; an empty operator: the project's keeper, else its lead; an operator renamed (an alias, or a session id) is followed to its new name;
     a retired operator or one whose pane is gone: the keeper, else the lead, else the operator all the same; nothing at all: ""
  2  the stall watch's recovery target agrees with it
  3  an unreadable registry never costs the operator
  4  the audit: an empty operator, an unknown operator and an unreadable registry are flagged once per board, a healthy board is not; a mover that is no session on the roster is flagged
     (mover-no-session), the person and an outside party are not

    tests/run-suite fallback_chain         -> exit 0 / 1"""
import json, os, pathlib, re, sys, time

SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _scratch, _instance
tmp = _scratch.mkdtemp(prefix="fallbackchain-"); T = pathlib.Path(tmp)
sys.path.insert(0, STACK)

toml = pathlib.Path(STACK, "stackshot.example.toml").read_text(encoding="utf-8")
toml, n = re.subn(r'(?m)^session_links = "[^"]*"', f'session_links = "{tmp}/links"', toml); assert n == 1
for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"), ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"),
                 ("project_touch", f"{tmp}/touch"), ("rules", f"{tmp}/RULES.md"), ("timezone", "Asia/Dubai")):
    toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
toml = _instance.set_person(toml)
(T / "stackshot.toml").write_text(toml, encoding="utf-8")
(T / "home/.claude/sessions").mkdir(parents=True)
os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off", HOME=str(T / "home"), STACKSHOT_FLEET_DIR=f"{tmp}/fleet"); os.environ.pop("STACKSHOT_URL", None)
for d in ("store/a", "brain/projects", "fleet/a", "links/a", "state"): (T / d).mkdir(parents=True)
(T / "store/anchors.json").write_text("{}"); (T / "store/projects.json").write_text(json.dumps({"pages": {}})); (T / "store/next-id").write_text("1")
(T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "testbox", "claude": "1.0.0"}))

from stackshot.core import config as _cfg
from stackshot.core import members as _members
from stackshot.fleet import sessions_registry as _sr
from stackshot.service import fleet_events as FE
from stackshot.service import pane_recovery as PR
from stackshot.service import telling as _telling
from stackshot.anchors import anchors as _anc
from stackshot.audit import audit_checks as AC
fails = []; ran = []
def check(name, cond, got=None):
    ran.append(name)
    if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:700]}" if got is not None else ""))

ID = {n: f"00000000-0000-4000-8000-00000000000{i}" for i, n in enumerate(("ops", "keeper", "lead", "mover"), 1)}
def registry(rows):
    """rows: {name: (state, aliases)}; also the heartbeat of each live one (a pane that runs)."""
    (T / "links/a/session-registry.json").write_text(json.dumps({"schema": 1, "sessions": {ID[n]: {"id": ID[n], "name": n, "state": st, "aliases": al, "transcripts": []} for n, (st, al) in rows.items()}}))
    (T / "fleet/a/sessions.json").write_text(json.dumps({ID[n]: {"name": n, "machine": "a"} for n, (st, _a) in rows.items() if st == "live"}))
    _sr.reset()
def operator(v): _cfg.CFG.setdefault("fleet", {})["operator_session"] = v
KEEPER = {"projects/x": "keeper"}; LEAD = {}
_telling.page_keeper = lambda p, reg=None: KEEPER.get(p, "")
_anc.chore_main = lambda p, *a, **k: LEAD.get(p, "")
_anc.front_only = lambda p, reg=None: False
LIVE = {"ops": ("live", []), "keeper": ("live", []), "lead": ("live", []), "mover": ("retired", [])}

# ---- 1. the chain
registry(LIVE); operator("ops")
check("1 a healthy operator is the taker, as before", FE.fallback_taker("projects/x") == "ops" and FE.fleet_builder() == "ops", FE.fallback_taker("projects/x"))
operator("")
check("1 an empty operator and a project with a keeper: the keeper, not nobody", FE.fallback_taker("projects/x") == "keeper", FE.fallback_taker("projects/x"))
KEEPER.clear(); LEAD["projects/x"] = "lead"
check("1 an empty operator, no keeper but a lead: the lead", FE.fallback_taker("projects/x") == "lead", FE.fallback_taker("projects/x"))
LEAD.clear(); KEEPER["projects/x"] = "keeper"
registry({**LIVE, "ops": ("live", ["old-ops"])}); operator("old-ops")
check("1 an operator named by an old name (alias) is followed to its present name", FE.fallback_taker("projects/x") == "ops", FE.fallback_taker("projects/x"))
operator(ID["ops"])
check("1 an operator written as a session id is that session by name", FE.fallback_taker("projects/x") == "ops", FE.fallback_taker("projects/x"))
registry({**LIVE, "ops": ("retired", [])}); operator("ops")
check("1 a retired operator: the project's keeper", FE.fallback_taker("projects/x") == "keeper", FE.fallback_taker("projects/x"))
registry({**LIVE, "ops": ("live", [])}); (T / "fleet/a/sessions.json").write_text(json.dumps({ID["ops"]: {"name": "ops", "machine": "a", "gone": "2026-01-01T00:00:00Z"}, ID["keeper"]: {"name": "keeper", "machine": "a"}})); _sr.reset()
check("1 an operator whose pane is gone: the project's keeper", FE.fallback_taker("projects/x") == "keeper", FE.fallback_taker("projects/x"))
registry({**LIVE, "ops": ("retired", []), "keeper": ("retired", [])}); LEAD["projects/x"] = "lead"
check("1 a retired operator and a retired keeper: the lead", FE.fallback_taker("projects/x") == "lead", FE.fallback_taker("projects/x"))
LEAD.clear(); KEEPER.clear()
check("1 nobody else resolves: the operator all the same, so the call names someone", FE.fallback_taker("projects/x") == "ops", FE.fallback_taker("projects/x"))
operator(""); registry(LIVE)
check("1 no operator and nothing resolvable: nobody", FE.fallback_taker("projects/x") == "" and FE.fleet_builder() == "", FE.fallback_taker("projects/x"))
KEEPER["projects/x"] = "keeper"

# ---- 2. the stall watch
operator("")
check("2 the recovery target of a quiet mover names the keeper when no operator is set", PR._recovery_target("projects/x", "mover")[:2] == ("keeper", "fleet"), PR._recovery_target("projects/x", "mover"))
registry({**LIVE, "ops": ("live", ["old-ops"])}); operator("old-ops")
check("2 …and the renamed operator, by its new name", PR._recovery_target("projects/x", "mover")[:2] == ("ops", "fleet"), PR._recovery_target("projects/x", "mover"))

# ---- 3. an unreadable registry
(T / "links/a/session-registry.json").unlink(); _sr.reset(); operator("ops")
check("3 with no readable registry the operator is still the taker", FE.fallback_taker("projects/x") == "ops" and FE.fleet_builder() == "ops", FE.fallback_taker("projects/x"))

# ---- 4. the audit
now = time.time()
def item(i, mover):
    return f"a{i}", {"id": str(i), "subject": f"[work] item a{i}", "description": "- A thing, finished when it works", "status": "open", "updated": now, "state_updated": now, "confirmed": now,
                     "written_at": now, "written_by": mover, "metadata": {"project": "projects/x", "state": "doing", "needs": [mover], "mover": mover, "next": f"{mover}: build it"}}
class Env:
    def main_named(self, p): return "lead"
    def main_of(self, p): return "lead"
items = dict([item(1, "mover")])
registry(LIVE); operator("ops")
check("4 a healthy board is not flagged", AC.operator_findings(items, Env()) == [], AC.operator_findings(items, Env()))
operator("")
f = AC.operator_findings(items, Env())
check("4 an empty operator is flagged once, in plain words, on the board's oldest open item", len(f) == 1 and f[0]["category"] == "no-operator" and "operator_session is empty" in f[0]["detail"], f)
operator("nobody-by-this-name")
f = AC.operator_findings(items, Env())
check("4 an operator no known session goes by is flagged", len(f) == 1 and "nobody-by-this-name" in f[0]["detail"], f)
operator("ops"); (T / "links/a/session-registry.json").unlink(); _sr.reset()
f = AC.operator_findings(items, Env())
check("4 a board whose session list cannot be read is flagged", len(f) == 1 and "session_links" in f[0]["detail"], f)
check("4 a board with no open item a session moves gets no finding", AC.operator_findings({}, Env()) == [])
registry(LIVE)
names = AC.session_names(); person = _members.first().name
check("4 a mover no session on the roster carries is flagged", AC.check_mover_no_session("ghost-session", names) is True, names)
check("4 a known session, a renamed one's old name, the person and an outside party are not", not any(AC.check_mover_no_session(m, names) for m in ("keeper", "mover", person, "an outside vendor")))

# the pass: asked for, it sends the finding once, to the project's lead; bare, it makes no board check
from stackshot.audit import audit_run as AR
sent = []
def env(): return AR.Env(roles={"lead": {"role": "background"}, "mover": {"role": "background"}}, fallback=lambda p: "lead", builder=lambda p: "lead", page_of=lambda p: ("", None),
                         deliver=lambda to, text, fyi=False: (sent.append((to, text)) or (True, "[200] ok")), push=lambda to, text: (True, "ok"), sessions=lambda: None,
                         pages=lambda run, deadline: {"enabled": False, "mode": "", "counts": {}})
operator("")
r = AR.dates_pass(now=now, items=items, anchors={}, env=env())
check("5 the dates pass makes no board check unless the server's tick asks", r["findings"] == 0 and sent == [], r)
r = AR.dates_pass(now=now, items=items, anchors={}, env=env(), board_checks=True)
check("5 asked for, it sends the no-operator finding to the project's lead", r["findings"] == 1 and len(sent) == 1 and sent[0][0] == "lead" and "no-operator" in sent[0][1], (r, sent))
r = AR.dates_pass(now=now + 600, items=items, anchors={}, env=env(), board_checks=True); n = len(sent)
check("5 and once: the next pass sends nothing", n == 1 and r["fresh"] == 0, (r, sent))

print(f"{len(ran) - len(fails)}/{len(ran)} checks passed"); sys.exit(1 if fails else 0)
