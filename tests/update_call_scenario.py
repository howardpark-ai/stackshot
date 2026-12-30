"""Scenario test for what an update write is handed, and by whom — a scratch store, the real server and tools, no live store, no port, no network.

Every parameter of the update tool reaches the service's write under its own name with the value the tool settled on, and no other; the flat call the server's own writers make does the same; a call that may not be made never reaches the
write; the write sees who started it (the update tool's session flag, the complete tool's close flag, neither for the server's own call) and no flag outlasts it; a refusal stores nothing; and the call log keeps one line per call, with the
caller and the refusal and no other argument.

    tests/run-suite update_call        -> exit 0 / 1"""
import asyncio, dataclasses, inspect, json, logging, os, pathlib, sys
SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _scratch, _instance, _stored_roles, _env
tmp = _scratch.mkdtemp(prefix="updcall-"); T = pathlib.Path(tmp)
toml = _instance.set_person(_instance.apply(_instance.base_toml()))      # a named person: the placeholder "the owner" opens no step of anyone's
_env.write(tmp, toml, prefixes=True, timezone=None, home=True)
for d in ("home", "store/a", "fleet/a", "state/anchor-hub", "brain/projects", "brain/infra"): (T / d).mkdir(parents=True)
NAMES = ("falcon-main", "home-other")
U = {n: f"00000000-0000-4000-8000-00000000000{i}" for i, n in enumerate(NAMES, 1)}
(T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "testbox", "claude": "1.0.0"}))
(T / "fleet/a/sessions.json").write_text(json.dumps({u: {"name": n, "machine": "a"} for n, u in U.items()}))
(T / "store/next-id").write_text("100"); (T / "store/anchors.json").write_text("{}")
def page(rel, front):
    q = T / "brain" / rel; q.parent.mkdir(parents=True, exist_ok=True); q.write_text("---\n" + front + "\n---\n\n# x\n", encoding="utf-8")
page("projects/example.md", "type: project\ntitle: Stackshot\ndisplay-name: falcon\nagents:\n  falcon-main: builds it\nstatus: active")
page("projects/other.md", "type: project\ntitle: Other\ndisplay-name: home-other\nstatus: active")
sys.path.insert(0, STACK); logging.disable(logging.INFO)
fails = []; ran = []
def check(name, cond, got=None):
    ran.append(name)
    if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:900]}" if got is not None else ""))

from stackshot.projects import pages as p
_stored_roles.follow(p, T / "store", T / "brain")
p.cmd_registry(quiet=True)
from fastmcp.exceptions import ToolError
from stackshot.web import server, publish as _web_publish
from stackshot.web.tools import anchors as _wt_anchors, complete as _wt_complete, route as _wt_route, update as _wt_update
from stackshot.service import update as _update_svc, writes
from stackshot.waits import park_step as _park_step
from stackshot.core import call_log as _calls, config as _cfg, members as _members
from stackshot.model import steps as _steps
_cfg.CFG.setdefault("model", {})["guards"] = False      # fixture owners the fleet does not know; the write guards have their own suite
_env.no_publish()

MAIN = "falcon-main"
OWNER_NAME = _members.first_name()
def put(n, status="open", **meta):
    it = {"id": str(n), "subject": "[home] an item", "description": "- Goal: Done when it is done\n- A second bullet", "status": status, "created": 1.0e9, "updated": 1.0e9, "state_updated": 1.0e9, "confirmed": 1.0e9,
          "metadata": {"owner": MAIN, "project": "projects/example", "next": f"{MAIN}: begin", "mover": MAIN, "goal": "Done when it is done", **meta}, "history": []}
    (T / "store/a" / f"{n}.json").write_text(json.dumps(it), encoding="utf-8")
    return f"a{n}"
def rd(gid): return json.loads((T / "store" / gid[0] / f"{gid[1:]}.json").read_text(encoding="utf-8"))
def refusal(fn):
    try: fn(); return ""
    except ToolError as e: return str(e)

# ---------------------------------------------------------------- 1. every parameter of the tool reaches the write under its own name
REAL = _update_svc._update
SERVICE = inspect.signature(REAL).parameters                 # the write's parameters, as anything that reads `_update` sees them
TOOL = inspect.signature(_wt_update.stackshot_update).parameters
DEFAULTS = {n: q.default for n, q in SERVICE.items() if n != "item_id"}
TOOL_ONLY = {"rank", "clear_rank", "until"}                  # retired (two) and turned into wake, ask_by or until_wait before the write (one)
SERVER_ONLY = {"fixes", "until_wait", "busy_note", "route_record"}
check("1 the write takes what the tool takes, without the tool's own three and with the server's own four", set(SERVICE) == (set(TOOL) - TOOL_ONLY) | SERVER_ONLY, (sorted(set(SERVICE) ^ set(TOOL))))
differ = {n: (SERVICE[n].default, TOOL[n].default) for n in TOOL if n in SERVICE and SERVICE[n].default != TOOL[n].default}
check("1 …with the tool's defaults, but tell_him's", differ == {"tell_him": (None, "")}, differ)

ALWAYS = {"tell_him": "", "fixes": []}                      # what the tool hands the write whatever the call says: its own tell_him default ("" where the write's is None) and the list of corrections it made
SEEN = []                                                    # what each call handed the write: {"args": name→value, "session": …, "close": …}
def named(a, k):
    """The arguments of one call of `_update`, by name, defaults filled in: the call is the flat one, or one object that carries them."""
    if len(a) == 1 and not k and dataclasses.is_dataclass(a[0]):
        return {f.name: getattr(a[0], f.name) for f in dataclasses.fields(a[0])}
    b = inspect.signature(REAL).bind(*a, **k); b.apply_defaults()
    return dict(b.arguments)
def record(*a, **k):
    SEEN.append({"args": named(a, k), "session": writes.session_next(), "close": writes.close_tool()})
    return "updated."
def handed(call):
    """The arguments the write was handed that are not at their default, or the refusal."""
    SEEN.clear(); _update_svc._update = record
    try: why = refusal(call)
    finally: _update_svc._update = REAL
    if why or len(SEEN) != 1: return {"refused": why, "calls": len(SEEN)}
    return {n: v for n, v in SEEN[0]["args"].items() if n != "item_id" and (v != DEFAULTS[n] or type(v) is not type(DEFAULTS[n]))}

SENT = {      # a value for each parameter that passes the tool's own checks; the write is not run, so none is judged by its gates
    "subject": "[home] a pinned subject", "description": "- Goal: pinned\n- two", "status": "open", "next": f"{MAIN}: carry on", "needs": ["external"], "priority": "p2", "due": "2027-03-01", "anchors": ["https://example.org/a"],
    "owner": "home-other", "owner_name": "Pin", "clear_needs": True, "project": "projects/other", "clear_due": True, "clear_wake": True, "clear_hold": True, "ask": "Which of the two?", "recycle": True, "clear_recycle": True,
    "outcome": "done", "reason": "because", "superseded_by": "a3", "options": [{"label": "one"}], "agent": "home-other", "observers": ["home-other"], "tell_him": "falcon-main", "after": ["a3"], "work": {"text": "w"},
    "said": [{"tag": "Acked-by", "quote": "go"}], "check": "item_closed a3", "clear_options": True, "clear_ask": True, "clear_after": True, "wait_basis": "a basis", "clear_wait_basis": True, "expected_by": "2027-01-01",
    "expected_reason": "a reason", "step": "look at it", "supplies": "the numbers", "goal": "a goal", "mover": "falcon-main", "then": "falcon-main", "wait_kind": "anchor", "wait_anchor": "a3", "wait_event": "pr 1 merged",
    "clear_goal": True, "clear_mover": True, "clear_then": True, "clear_wait": True, "draft": "a draft", "clear_draft": True, "links": ["https://example.org/l"], "canvas": 1, "clear_canvas": True, "draft_head": {"to": "x"},
    "brief": "a brief", "clear_brief": True, "happened": "it happened", "clear_next": True, "clear_check": True, "done": [1], "dropped": [1], "step_proof": [{"step": 1}], "watch_reason": "watching", "wait_reason": "a plain reason",
    "outcome_text": "- out", "contact": "home-other", "reword": {"1": "x"}, "wait_mode": "any",
}
ALSO = {"said", "item_id", "sender", "wake", "ask_by", "hold", "until", "waits", "rank", "clear_rank"}      # pinned by their own calls below
check("1 the table below names every parameter of the tool", set(SENT) | ALSO == set(TOOL), sorted(set(TOOL) ^ (set(SENT) | ALSO)))
gid = put(1)
for name, value in SENT.items():
    got = handed(lambda: _wt_update.stackshot_update(gid, sender=MAIN, **{name: value}))
    check(f"1 {name} reaches the write as sent, and nothing else does", got == {**ALWAYS, name: value, "sender": MAIN}, got)

WAIT = handed(lambda: _wt_update.stackshot_update(gid, sender=MAIN, wake="2027-02-01", wait_reason="a plain reason", wait_basis="a basis"))
check("1 wake reaches the write as the tool's date reading leaves it", WAIT == {**ALWAYS, "sender": MAIN, "wake": "2027-02-01", "wait_reason": "a plain reason", "wait_basis": "a basis"}, WAIT)
ASKBY = handed(lambda: _wt_update.stackshot_update(gid, sender=MAIN, ask_by="2027-02-01"))
check("1 ask_by reaches the write", ASKBY == {**ALWAYS, "sender": MAIN, "ask_by": "2027-02-01"}, ASKBY)
UNTIL = handed(lambda: _wt_update.stackshot_update(gid, sender=MAIN, until="2027-02-01", wait_reason="a plain and longer reason"))
check("1 until never reaches the write: its date does, as the working field", "until" not in SERVICE and UNTIL.get("sender") == MAIN and "2027-02-01" in UNTIL.values(), UNTIL)
HOLD = handed(lambda: _wt_update.stackshot_update(gid, sender=MAIN, hold=True, wait_reason="a plain reason"))
check("1 hold reaches the write", HOLD == {**ALWAYS, "sender": MAIN, "hold": True, "wait_reason": "a plain reason"}, HOLD)
LINES = [{"kind": "item", "after": "a3"}, {"kind": "time", "until": "2027-02-01"}]
LIST = handed(lambda: _wt_update.stackshot_update(gid, sender=MAIN, waits=LINES, until="2027-02-01"))
check("1 waits reaches the write as sent, with the backstop day", LIST.get("waits") == LINES and "2027-02-01" in LIST.values() and set(LIST) <= {*ALWAYS, "sender", "waits", "wake", "ask_by", "until_wait"}, LIST)

# ---------------------------------------------------------------- 2. who may write, and what the write is told about who started it
for label, call, word in (("rank", lambda: _wt_update.stackshot_update(gid, sender=MAIN, rank=1), "ranks are retired"),
                          ("the owner's name as sender", lambda: _wt_update.stackshot_update(gid, sender=OWNER_NAME, priority="p2"), "Refused")):
    got = handed(call)
    check(f"2 {label}: refused before the write is reached", got.get("calls") == 0 and word in got.get("refused", ""), got)
handed(lambda: _wt_update.stackshot_update(gid, sender=MAIN, priority="p2"))
check("2 the update tool's write is a session's, not a close", [(s["session"], s["close"]) for s in SEEN] == [(True, False)], SEEN)
handed(lambda: _wt_complete.stackshot_complete(gid, sender=MAIN, outcome="done", reason="r", outcome_text="- o"))
check("2 the complete tool's write is a close, not an update tool's", [(s["session"], s["close"]) for s in SEEN] == [(False, True)], SEEN)
got = handed(lambda: _update_svc._update(gid, sender="a script on testbox", priority="p2"))
check("2 the server's own call is neither, and hands the write what it passes", [(s["session"], s["close"]) for s in SEEN] == [(False, False)] and got == {"sender": "a script on testbox", "priority": "p2"}, (got, SEEN))
def boom(*a, **k):
    _park_step.take_pending(); raise ToolError("Refused: a pretend refusal")
_update_svc._update = boom
try: why = refusal(lambda: _wt_update.stackshot_update(gid, sender=MAIN, priority="p2"))
finally: _update_svc._update = REAL
check("2 a refusal of the write is the tool's, word for word, and no flag outlasts it", why == "Refused: a pretend refusal" and not writes.session_next() and not writes.close_tool() and not _park_step.take_pending(), why)

# ---------------------------------------------------------------- 3. the real write: what a refusal and a second try leave
g2 = put(2, caller_key="0123abcd")
before = rd(g2)
why = refusal(lambda: _wt_update.stackshot_update(g2, sender=MAIN, priority="p1"))
check("3 an item about a caller's key takes no session's write, and nothing is stored", why.startswith("Refused") and rd(g2) == before, why)
why = refusal(lambda: _update_svc._update(g2, sender="a script on testbox", priority="p1"))
check("3 …nor a script's", why.startswith("Refused") and rd(g2) == before, why)
HIS = f"{OWNER_NAME}: paste it into the form"
g3 = put(3, next=f"{HIS}\n{MAIN}: build it", needs=["home-other"])
tok = _calls.begin()
try: _wt_update.stackshot_update(g3, sender=MAIN, next=f"{MAIN}: go on with the build", needs="none", mover=MAIN, priority="p1", subject="[home] a settled step")
finally: fixes = _calls.end(tok)
now_ = rd(g3); meta = now_["metadata"]
his = [x["status"] for x in _steps.view(meta, keeper=MAIN) if x["text"] == HIS]
check("3 a write that hands the item on settles his step in a second try, which keeps every other argument", now_["subject"] == "[home] a settled step" and meta.get("priority") == "p1"
      and meta.get("mover") == MAIN and f"{MAIN}: go on with the build" in str(meta.get("next")) and str(meta.get("next")).splitlines()[0] != HIS and his == ["dropped"]
      and any(k == "his-step-settled" and "so it is dropped" in line for k, line in fixes), (fixes, his, meta))

# ---------------------------------------------------------------- 4. the call log: one line per call, the caller and the refusal, no other argument
def lines():
    return [json.loads(x) for f in sorted((T / "state/calls").glob("*.jsonl")) for x in f.read_text(encoding="utf-8").splitlines()]
g4 = put(4)
async def calls():
    await server.mcp.call_tool("update", {"item_id": g4, "priority": "p3", "sender": MAIN, "happened": "a private line"})
    try: await server.mcp.call_tool("update", {"item_id": g2, "priority": "p3", "sender": MAIN, "happened": "another private line"})
    except ToolError: pass
n0 = len(lines()) if (T / "state/calls").exists() else 0
asyncio.run(calls())
new = [x for x in lines()[n0:] if x.get("tool") == "update"]
check("4 an update that goes through and one that is refused each leave one line", [x["ok"] for x in new] == [True, False], new)
check("4 …naming the caller, and on a refusal the item and why; no other argument is kept", len(new) == 2 and all(x.get("sender") == MAIN for x in new) and new[1].get("why", "").startswith("Refused") and new[1].get("item")
      and "private line" not in json.dumps(new), new)

# ---------------------------------------------------------------- 5. what the three checks before the item lock are handed about the call: each name its own value
from stackshot.web.tools import create as _wt_create
from stackshot.service.create_args import CreateArgs
from stackshot.service.update_args import UpdateArgs
G = _wt_update._gates
NOT_SENT = {"next_text": "", "wake": "", "mover": "", "needs": "", "after": "", "wait_kind": "", "hold": False, "status": "", "clear_next": False, "clear_wake": False, "clear_needs": False, "clear_after": False,
            "clear_wait": False, "clear_hold": False}
READS = {"gate_self_wait": {**NOT_SENT, "wait_basis": "", "state": "", "wait_reason": ""},                      # what each check reads of a call, and what it reads when the call sends nothing
         "gate_busy_hold": {**NOT_SENT, "ask_by": "", "done": None},
         "park_to_step": {**NOT_SENT, "ask_by": "", "done": None, "waits": None, "wait_basis": "", "wait_event": "", "said": None, "reason": ""}}
RENAMED = {"next_text": "next", "reason": "wait_reason"}      # a check's own name for a field of the call
def handed_checks(fn):
    """gate name → the item it was handed, the sender and every value it reads about the call, however the call is passed; `park_to_step`, `gate_self_wait` and `gate_busy_hold` themselves do not run."""
    got = {}
    def noting(name):
        def seen(gid, sent, **kw):
            if dataclasses.is_dataclass(sent):
                own = {f.name: getattr(sent, f.name) for f in dataclasses.fields(sent)}
                sender, said_ = own["sender"], {n: own[RENAMED[n] if n in RENAMED and RENAMED[n] in own else n] for n in READS[name]}
            else:
                sender, said_ = sent, {**READS[name], **{n: kw.pop(n) for n in list(kw) if n in READS[name]}}
            got[name] = {"gid": gid, "sender": sender, **said_, **{n: kw[n] for n in ("creating",) if n in kw}}
        return seen
    stubs = {n: noting(n) for n in READS}
    stubs.update(until_in=lambda item_id, status, until, wake, ask_by, hold, kind: (wake, ask_by, "", "", ""), fix_front_mover=lambda f, v, *a, **k: (v, "", []), busy_note_answer=lambda *a, **k: "")
    real = {n: getattr(G, n) for n in stubs}
    web_browser = (_wt_update._browser_wait.refusal, _wt_update._wait_fixes._wait_alias_gate)
    for n, f in stubs.items(): setattr(G, n, f)
    _wt_update._browser_wait.refusal = lambda *a, **k: ""; _wt_update._wait_fixes._wait_alias_gate = lambda used: ""
    try: fn()
    finally:
        for n, f in real.items(): setattr(G, n, f)
        _wt_update._browser_wait.refusal, _wt_update._wait_fixes._wait_alias_gate = web_browser
    return got

g5 = put(5)
SENT = {"next": f"{MAIN}: carry on", "needs": ["external"], "after": ["a1"], "wait_kind": "time", "hold": True, "wake": "2027-03-01", "ask_by": "2027-03-02", "wait_basis": "the basis", "wait_event": "the event",
        "wait_reason": "the reason", "status": "in_progress", "done": [1], "said": [{"quote": "q"}], "mover": "home-other", "clear_next": True, "clear_wake": True, "clear_needs": True, "clear_after": True,
        "clear_wait": True, "clear_hold": True}
def want(name, sent, gid=g5, sender=MAIN, **over):
    return {"gid": gid, "sender": sender, **{n: sent.get(RENAMED.get(n, n), d) for n, d in READS[name].items()}, **over}
for label, more, state in (("a step of his", {"step": "Paste it", "supplies": "a key"}, "your-step"), ("something to supply", {"supplies": "a key"}, "blocked"), ("neither", {}, "")):
    got = handed_checks(lambda more=more: _wt_update._prepare(UpdateArgs(g5, sender=MAIN, fixes=[], **SENT, **more), ""))
    exp = {"gate_self_wait": want("gate_self_wait", SENT, state=state), "gate_busy_hold": want("gate_busy_hold", SENT), "park_to_step": want("park_to_step", SENT)}
    check(f"5 an update with {label}: the three checks are handed the item, the sender and each value under its own name", got == exp and list(got) == list(exp), {n: (got.get(n), exp[n]) for n in exp if got.get(n) != exp[n]})
LINES = [{"kind": "item", "on": "a1"}, {"kind": "time", "on": "2027-03-01"}]
listed = {**{n: v for n, v in SENT.items() if n not in ("hold", "wake", "ask_by")}, "waits": LINES, "after": ""}
got = handed_checks(lambda: _wt_update._prepare(UpdateArgs(g5, sender=MAIN, fixes=[], **listed), ""))
check("5 a list of waits: the self-wait check reads it as the list's blockers, the other two as a list", [got.get(n, {}).get("wait_kind") for n in READS] == [_wt_update._wlw.judged_as(LINES), "list", "list"]
      and got.get("park_to_step", {}).get("waits") == LINES, got)
got = handed_checks(lambda: _wt_update._prepare(UpdateArgs(g5, sender=MAIN, fixes=[]), ""))
check("5 a call that sends nothing: each check reads nothing", got == {n: want(n, {}) for n in READS}, got)
made = {"next": f"{MAIN}: carry on", "mover": MAIN, "needs": ["external"], "after": ["a1"], "wait_kind": "time", "wait_reason": "the reason", "subject": "Pin the checks"}
got = handed_checks(lambda: _wt_create._prepare(CreateArgs(description="- Goal: it is done", project="projects/example", owner="", **made), MAIN))
exp = {"gate_self_wait": want("gate_self_wait", made, gid="", creating={"subject": made["subject"], "project": "projects/example"})}
check("5 a create: the self-wait check is handed the sender and what the create says of the wait", got == exp, (got, exp))

if fails:
    print(f"update_call: {len(fails)} of {len(ran)} failed"); sys.exit(1)
print(f"update_call: all {len(ran)} passed")
