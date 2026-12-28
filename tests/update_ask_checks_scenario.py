"""Snapshot of what an update answers where its ask and decision checks run (stackshot/service/update_ask_checks.py) — made-up items in a scratch store, the real update tool's write, no live store, no network, no server socket.

Each case makes one update and keeps the whole reply or refusal text, with the refusals of a write that hits several checks in the order they are listed, and the ask, options, needs and next the item holds after it.
A changed answer fails. After a change that is meant, record again and read the diff:  tests/run-suite update_ask_checks --write

    tests/run-suite update_ask_checks        → exit 0 / 1"""
import json, logging, os, pathlib, re, sys, time

SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _scratch, _instance, _env

tmp = _scratch.mkdtemp(prefix="askchecks-"); T = pathlib.Path(tmp)
toml = _instance.apply(_instance.base_toml(), owner=True)
toml = toml.replace('session_links = "~/.local/state/salamander/fleet"', 'session_links = ""', 1); assert 'session_links = ""' in toml
for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"),
                 ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"), ("project_touch", f"{tmp}/touch"), ("rules", f"{tmp}/RULES.md"), ("timezone", "Asia/Dubai")):
    toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
toml, n = re.subn(r'(?m)^transcripts = .*$', f'transcripts = ["{tmp}/transcripts"]', toml); assert n == 1   # never the host's transcripts
(T / "stackshot.toml").write_text(toml, encoding="utf-8")
(T / "RULES.md").write_text("# rules\n\n" + "- a rule the connector serves, long enough to count as a rulebook.\n" * 20, encoding="utf-8")
os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off", STACKSHOT_FLEET_DIR=f"{tmp}/fleet"); os.environ.pop("STACKSHOT_URL", None)
for d in ("store/a", "store/g", "fleet/a", "state/anchor-hub", "brain/projects", "transcripts/-srv-demo"): (T / d).mkdir(parents=True)

NAMES = ("home-front", "team-back")
U = {n: f"00000000-0000-4000-8000-00000000000{i}" for i, n in enumerate(NAMES, 1)}
(T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "testbox", "claude": "1.0.0"}))
(T / "fleet/a/sessions.json").write_text(json.dumps({u: {"name": n, "machine": "a"} for n, u in U.items()}))
(T / "store/projects.json").write_text(json.dumps({"pages": {"projects/alpha": {"title": "x", "name": "x", "org": "home", "tags": [], "type": "project", "session": "home-front", "status": "active",
                                                            "board": [], "board_open": 0, "agents": {"home-front": "the front", "team-back": "the back"}, "back_agents": {"team-back": "the back"}}}}))
(T / "brain/projects/alpha.md").write_text("---\ntitle: Alpha\ndisplay-name: home-front\nagents:\n  home-front: the front\n  background:\n    team-back: the back\n---\n\n# Alpha\n")
(T / "store/next-id").write_text("900"); (T / "store/anchors.json").write_text("{}")

sys.path.insert(0, STACK); logging.disable(logging.INFO)
from stackshot.web import server  # noqa: E402,F401  — fills every hook table, as the running server does
from stackshot.web import page_debts as _web_page_debts  # noqa: E402
from stackshot.core import config as _cfg  # noqa: E402
from stackshot.model import model  # noqa: E402
from stackshot.service import update  # noqa: E402
import _refusal_record  # noqa: E402
_env.no_publish()
_web_page_debts._owing_note = lambda debtor: ""

DESC = "- Goal: a thing that works\n- It lives here\n- Done when done"
OWNER = model.item_person().name
FRONT = "home-front"


def ask(decide="ship the export now", recommend="yes"):
    return f"Decide: {decide} · Recommend: {recommend} · Stakes: a week of delay · By: no date"


ASK = ask()
TWO = [{"label": "Now", "line": "Ship it today.", "recommended": True}, {"label": "Later", "line": "Ship it next week.", "recommended": False}]
LONG = "[the plan](https://example.com/notes/a)"
_cfg.CFG["ask"] = {**(_cfg.CFG.get("ask") or {}), "refuse_link_prefixes": ["https://example.com/notes/"]}
rec = _refusal_record.Recorder(tmp, 4 * 3600.0)


def stored(i):
    meta = json.loads((T / f"store/a/{i}.json").read_text())["metadata"]
    return "stored: " + json.dumps({k: meta[k] for k in ("ask", "options", "needs", "next", "links") if k in meta}, sort_keys=True, ensure_ascii=False).replace(U["home-front"], "<front>").replace(U["team-back"], "<back>")


def case(name, kwargs, desc=DESC, status="open", **meta):
    """One made-up item, one update of it: the reply or refusal, and what the item holds after."""
    i = rec.new_id()
    base = {"owner": U["home-front"], "project": "projects/alpha", "next": f"{FRONT}: do the thing"}
    base.update(meta)
    past = time.time() - 10 * 86400
    (T / f"store/a/{i}.json").write_text(json.dumps({"id": str(i), "subject": f"item {i}", "description": desc, "status": status,
                                                     "updated": past, "state_updated": past, "confirmed": past, "metadata": base}))
    before = len(rec.failed)
    out = rec._run(name, lambda: update.update_item(f"a{i}", sender=FRONT, **kwargs))
    if out is not _refusal_record.BROKEN and len(rec.failed) == before:
        lines = str(out).split("\n")
        if lines[0].startswith("updated "):      # a write that went through: the server's notes alone, not the item as drawn after it (its renderer's, and dated)
            lines = [lines[0], *(ln for ln in lines if ln.startswith(("(", "[ask]")))]
        rec.cases[name] = rec._lines("\n".join([*lines, stored(i)]), True)


# ---- a question written with no state of its own
case("alone/ask adds the decision need", {"ask": ASK})
case("alone/options add the decision need to a stored ask", {"options": TWO}, ask=ASK)
case("alone/status open still counts as alone", {"ask": ASK, "status": "open"})
case("alone/with a state of its own adds nothing", {"ask": ASK, "status": "open", "hold": False, "needs": "external"})
case("alone/parked item keeps the ask without the need", {"ask": ASK}, hold=True, wake="2031-01-01")
case("alone/closed item adds nothing", {"ask": ASK}, status="completed")
# ---- the ask lifted from the first line of next
case("lift/first line of next is taken as the ask", {"next": f"{ASK}\n{FRONT}: do the thing"}, needs=["decision"])
case("lift/a lifted ask with a long link is refused", {"next": f"{ask(f'ship {LONG}')}\n{FRONT}: do the thing"}, needs=["decision"])
# ---- the ask that is owed
case("owed/needs decision without an ask", {"needs": "decision"})
case("owed/a completion owes none", {"status": "completed", "outcome": "done", "reason": "it shipped", "outcome_text": "- It shipped"}, needs=["decision"])
# ---- one check at a time
case("one/second question", {"ask": ask("ship the export, and say whether to tell the team")}, needs=["decision"])
case("one/lifted second question", {"next": f"{ask('ship it? and also who reviews it?')}\n{FRONT}: do the thing"}, needs=["decision"])
case("one/alternatives not listed", {"ask": ask("choose between shipping the export now and next week")}, needs=["decision"])
case("one/open question", {"ask": ask("which vendor do we use")}, needs=["decision"])
case("one/recommend is no stance", {"ask": ask("ship the export now", "the second vendor")}, needs=["decision"])
case("one/design with no link", {"ask": ask("approve the design of the export")}, needs=["decision"])
case("one/mockup off the ask", {"ask": ASK}, desc="- Goal: see https://claude.ai/artifact/abc123\n- Done when done", needs=["decision"])
case("one/mockup in the text, description written", {"description": "- Goal: see canvas 12\n- Done when done"}, needs=["decision"], ask=ASK)
case("one/own action asked as a decision", {"ask": ask(f"did {OWNER} already sign the form at the bank")}, needs=["decision"])
case("one/own action in next only", {"next": f"{OWNER}: decide whether to sign the form"}, needs=["decision"], ask=ASK)
OWN = ask(f"did {OWNER} already sign the form at the bank")
case("one/own action stored, next alone written", {"next": f"{FRONT}: do the next thing"}, needs=["decision"], ask=OWN)
case("one/own action stored, needs written", {"needs": "decision"}, ask=OWN)
case("one/own action stored, options written", {"options": [{"label": "Yes", "line": "It is signed.", "recommended": True}, {"label": "No", "line": "It is not signed.", "recommended": False}]}, needs=["decision"], ask=OWN)
case("one/a write that reads none of it", {"priority": "p1"}, needs=["decision"], ask=ask("which vendor do we use"))
case("one/needs put on a stored open question", {"needs": "decision"}, ask=ask("which vendor do we use"))
# ---- the notes of an ask that stands
case("notes/options", {"ask": ask("which export do we ship"), "options": TWO}, needs=["decision"])
case("notes/ask alone on a decision", {"ask": ASK}, needs=["decision"])
# ---- what is held back, and the order of the faults
case("order/ask not in the form", {"ask": "choose between shipping now or later, see the design"}, needs=["decision"], desc="- Goal: see https://claude.ai/artifact/abc123\n- Done when done")
case("order/refused options", {"ask": ask("choose between shipping now and next week"), "options": [{"label": "Now"}]}, needs=["decision"])
case("order/one decision before alternatives and open question", {"ask": ask("which way, ship now or hold, and say whether to tell the team", "the second vendor")}, needs=["decision"])
case("order/alternatives before open question", {"ask": ask("which is better, ship now or hold", "the second vendor")}, needs=["decision"])
case("order/open question before recommend", {"ask": ask("which vendor do we use", "the second vendor")}, needs=["decision"])
case("order/family, design link, mockup, own action", {"ask": ask(f"did {OWNER} already sign the design", "the second vendor")}, needs=["decision"], desc="- Goal: see https://claude.ai/artifact/abc123\n- Done when done")
case("order/beside faults outside the ask checks", {"ask": ask("which vendor do we use"), "status": "on_hold", "clear_hold": True, "hold": True}, needs=["decision"])
case("order/a lifted link refusal before the checks of the ask", {"next": f"{ask(f'which {LONG}')}\n{FRONT}: do the thing"}, needs=["decision"])

# ---- the ask owed, from the date the config refuses it
_cfg_refuse_after = _cfg.ask_refuse_after
_cfg.ask_refuse_after = lambda: "2020-01-01"
try:
    case("owed/refused from the date", {"needs": "decision"})
    case("owed/refused beside the other checks", {"needs": "decision", "description": "- Goal: see canvas 12\n- Done when done"})
finally:
    _cfg.ask_refuse_after = _cfg_refuse_after

GOLDEN = pathlib.Path(SCR) / "update_ask_checks.snapshot.json"
if rec.failed:
    print(f"update_ask_checks: {len(rec.failed)} broken cases"); sys.exit(1)
if "--write" in sys.argv[1:]:
    GOLDEN.write_text(json.dumps(rec.cases, indent=1, sort_keys=True, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"update_ask_checks: written — {len(rec.cases)} answers"); sys.exit(0)
gold = json.loads(GOLDEN.read_text(encoding="utf-8"))
fails = [f"a golden answer with no case: {n}" for n in sorted(gold.keys() - rec.cases.keys())] + [f"a case with no golden answer: {n}" for n in sorted(rec.cases.keys() - gold.keys())]
for n in sorted(rec.cases.keys() & gold.keys()):
    if gold[n] != rec.cases[n]:
        fails.append(f"the answer changed, case {n}\n    golden: {gold[n]}\n    now:    {rec.cases[n]}")
for f in fails:
    print(f"FAIL {f}")
if fails:
    sys.exit(1)
print(f"update_ask_checks: ok — {len(rec.cases)} answers")
