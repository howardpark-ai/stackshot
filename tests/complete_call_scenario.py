"""Scenario test for what a close is handed, and by whom — a scratch store, the real server and tools, no live store, no port, no network.

Every parameter of the complete tool reaches the update write under its own name, as a close of that item and no other value; the flat call the server's own writers make hands the write the same, by position or by name; a call that may not
be made never reaches the write, and when two gates refuse it the earlier one answers; an item that does not exist is refused before the write; and the write sees the close mark, which does not outlast it.

    tests/run-suite complete_call        -> exit 0 / 1"""
import inspect, json, logging, os, pathlib, sys
SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _scratch, _instance, _stored_roles, _env
tmp = _scratch.mkdtemp(prefix="cplcall-"); T = pathlib.Path(tmp)
toml = _instance.set_person(_instance.apply(_instance.base_toml()))      # a named person, so a sender can name them
_env.write(tmp, toml, prefixes=True, timezone=None, home=True)
for d in ("home", "store/a", "fleet/a", "state/anchor-hub", "brain/projects", "brain/infra"): (T / d).mkdir(parents=True)
MAIN = "falcon-main"
(T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "testbox", "claude": "1.0.0"}))
(T / "fleet/a/sessions.json").write_text(json.dumps({"00000000-0000-4000-8000-000000000001": {"name": MAIN, "machine": "a"}}))
(T / "store/next-id").write_text("100"); (T / "store/anchors.json").write_text("{}")
(T / "brain/projects/example.md").write_text("---\ntype: project\ntitle: Stackshot\ndisplay-name: falcon\nagents:\n  falcon-main: builds it\nstatus: active\n---\n\n# x\n", encoding="utf-8")
sys.path.insert(0, STACK); logging.disable(logging.INFO)
fails = []; ran = []
def check(name, cond, got=None):
    ran.append(name)
    if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:900]}" if got is not None else ""))

from stackshot.projects import pages as p
_stored_roles.follow(p, T / "store", T / "brain")
p.cmd_registry(quiet=True)
from fastmcp.exceptions import ToolError
from stackshot.web import server  # noqa: F401  (building the app registers the tools and fills their hooks)
from stackshot.web.tools import complete as _wt_complete, notes as _notes
from stackshot.service import create as _create_svc, update as _update_svc, writes
from stackshot.core import config as _cfg, members as _members
_cfg.CFG.setdefault("model", {})["guards"] = False      # fixture owners the fleet does not know; the write guards have their own suite
_env.no_publish()

gid, _ = _create_svc.create_item("[home] Pin the close call", "- Goal: Done when it is done", "projects/example", MAIN, f"{MAIN}: begin")
def refusal(fn):
    try: fn(); return ""
    except ToolError as e: return str(e)

# ---------------------------------------------------------------- 1. every parameter of the tool reaches the update write under its own name
REAL = _update_svc._update
SEEN = []
def record(*a, **k):
    SEEN.append({"args": a, "kw": k, "close": writes.close_tool()})
    return "closed."
def handed(call):
    """The item and the arguments the write was handed that are not empty, or the refusal."""
    SEEN.clear(); _update_svc._update = record
    try: why = refusal(call)
    finally: _update_svc._update = REAL
    if why or len(SEEN) != 1: return {"refused": why, "calls": len(SEEN)}
    return {"item_id": SEEN[0]["args"][0], **{n: v for n, v in SEEN[0]["kw"].items() if v not in ("", None)}}

SENT = {"outcome": "done", "reason": "it works", "description": "- Goal: Done when it is done", "superseded_by": "a99", "said": [{"tag": "Acked-by", "quote": "go"}], "outcome_text": "- It works", "happened": "it happened"}
TOOL = inspect.signature(_wt_complete.stackshot_complete).parameters
check("1 the table below names every parameter of the tool", set(SENT) | {"item_id", "sender"} == set(TOOL), sorted(set(TOOL) ^ set(SENT)))
ALWAYS = {"item_id": gid, "status": "completed", "sender": MAIN}
got = handed(lambda: _wt_complete.stackshot_complete(gid, sender=MAIN))
check("1 a bare call hands the write the item, the close and the sender", got == ALWAYS, got)
for name, value in SENT.items():
    got = handed(lambda name=name, value=value: _wt_complete.stackshot_complete(gid, sender=MAIN, **{name: value}))
    check(f"1 {name} reaches the write as sent, and nothing else does", got == {**ALWAYS, name: value}, got)
handed(lambda: _wt_complete.stackshot_complete(gid, sender=MAIN))
check("1 the write sees the close mark, and it does not outlast the call", [s["close"] for s in SEEN] == [True] and not writes.close_tool(), SEEN)

# ---------------------------------------------------------------- 2. the flat call of the server's writers, by position or by name
FULL = {**SENT, "sender": MAIN, "dropped": [2]}
WANT = {"item_id": gid, "status": "completed", **FULL}
got = handed(lambda: _update_svc.complete_item(gid, **FULL))
check("2 the flat call by name", got == WANT, got)
got = handed(lambda: _update_svc.complete_item(gid, "done", "it works", SENT["description"], "a99", MAIN, SENT["said"], "- It works", "it happened", [2]))
check("2 the flat call by position, in the declared order", got == WANT, got)

# ---------------------------------------------------------------- 3. refusals: none reaches the write, and the earlier gate answers
OWNER = _members.first_name()
def refuse_who(*a, **k): raise ToolError("WHO")
got = handed(lambda: _wt_complete.stackshot_complete(gid, sender=OWNER))
check("3 a sender that names the owner is refused", got.get("calls") == 0 and got.get("refused", "").startswith(f"Refused: sender names {OWNER}."), got)
got = handed(lambda: _wt_complete.stackshot_complete("a99", sender=OWNER))
check("3 the sender check is before the item is looked up", got.get("refused", "").startswith("Refused: sender names"), got)
got = handed(lambda: _wt_complete.stackshot_complete("a99", sender=MAIN))
check("3 an item that does not exist is refused before the write", got.get("calls") == 0 and "a99" in got.get("refused", ""), got)
ENABLED = _notes._gh.enabled
_notes._gh.enabled = lambda: True
try:
    missing = refusal(lambda: _wt_complete._sender_required(""))
    got = handed(lambda: _wt_complete.stackshot_complete("a99"))
finally: _notes._gh.enabled = ENABLED
check("3 with the mirror on, a missing sender is refused before the item is looked up", missing != "" and got.get("calls") == 0 and got.get("refused") == missing, got)
WHO = _wt_complete._oauth._who
_wt_complete._oauth._who = refuse_who
try: got = handed(lambda: _wt_complete.stackshot_complete(gid, sender=OWNER))
finally: _wt_complete._oauth._who = WHO
check("3 the identity check is before the sender check", got.get("refused") == "WHO" and got.get("calls") == 0, got)

if fails:
    print(f"complete_call: {len(fails)} of {len(ran)} failed"); sys.exit(1)
print(f"complete_call: all {len(ran)} passed")
