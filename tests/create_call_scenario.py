"""Scenario test for what a create write is handed, and what it does with it — a scratch store, the real server and tools, no live store, no port, no network.

Every parameter of the create tool reaches the service's write under its own name with the value the tool settled on, and no other; the flat call the server's own writers make stores the same record; a call that may not be made never reaches
the write; the write sees who started it (the create tool's session flag, neither of the script routes' flags) and no flag outlasts it; the faults of a form are refused together in one order with their texts, and nothing is stored; and the
call log keeps one line per call, with the caller and the refusal and no other argument.

    tests/run-suite create_call        -> exit 0 / 1"""
import asyncio, dataclasses, inspect, json, logging, os, pathlib, sys
SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _scratch, _instance, _stored_roles, _env
tmp = _scratch.mkdtemp(prefix="crtcall-"); T = pathlib.Path(tmp)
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
sys.path.insert(0, STACK); logging.disable(logging.INFO)
fails = []; ran = []
def check(name, cond, got=None):
    ran.append(name)
    if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:900]}" if got is not None else ""))

from stackshot.projects import pages as p
_stored_roles.follow(p, T / "store", T / "brain")
p.cmd_registry(quiet=True)
from fastmcp.exceptions import ToolError
from stackshot.web import server
from stackshot.web.tools import create as _wt_create
from stackshot.service import create as _create_svc, writes
from stackshot.core import call_log as _calls, config as _cfg, members as _members
_cfg.CFG.setdefault("model", {})["guards"] = False      # fixture owners the fleet does not know; the write guards have their own suite
_env.no_publish()

MAIN = "falcon-main"
DESC = "- Goal: Done when it is done\n- A second bullet"
BASE = {"subject": "[home] Pin the create call", "description": DESC, "project": "projects/example"}
def stored(): return sorted(f.stem for f in (T / "store").glob("*/[0-9]*.json"))
def rd(gid): return json.loads((T / "store" / gid[0] / f"{gid[1:]}.json").read_text(encoding="utf-8"))
def refusal(fn):
    try: fn(); return ""
    except ToolError as e: return str(e)

# ---------------------------------------------------------------- 1. every parameter of the tool reaches the write under its own name
REAL = _create_svc.create_item
SERVICE = inspect.signature(REAL).parameters
TOOL = inspect.signature(_wt_create.stackshot_create).parameters
DEFAULTS = {n: q.default for n, q in SERVICE.items()}
TOOL_ONLY = {"sender"}                                          # turned into owner before the write
SERVER_ONLY = {"by", "extra", "fixes", "told_by_caller", "line_writer"}
check("1 the write takes what the tool takes, without the tool's sender and with the server's own five", set(SERVICE) == (set(TOOL) - TOOL_ONLY) | SERVER_ONLY, sorted(set(SERVICE) ^ set(TOOL)))

SEEN = []
def named(a, k):
    """The arguments of one call of `create_item`, by name, defaults filled in: the call is the flat one, or one object that carries them."""
    if len(a) == 1 and not k and dataclasses.is_dataclass(a[0]):
        return {f.name: getattr(a[0], f.name) for f in dataclasses.fields(a[0])}
    b = inspect.signature(REAL).bind(*a, **k); b.apply_defaults()
    return dict(b.arguments)
def record(*a, **k):
    SEEN.append({"args": named(a, k), "session": writes.session_next(), "question": writes.question(), "row": writes.terminal_row()})
    return "", "created."
def handed(call):
    """The arguments the write was handed that are not at their default, or the refusal."""
    SEEN.clear(); _create_svc.create_item = record
    try: why = refusal(call)
    finally: _create_svc.create_item = REAL
    if why or len(SEEN) != 1: return {"refused": why, "calls": len(SEEN)}
    return {n: v for n, v in SEEN[0]["args"].items() if v != DEFAULTS[n] or type(v) is not type(DEFAULTS[n])}

SENT = {      # a value for each optional parameter that passes the tool's own checks; the write is not run, so none is judged by its gates
    "next": f"{MAIN}: carry on", "needs": ["external"], "priority": "p2", "due": "2027-03-01", "anchors": ["https://example.org/a"], "request_id": "r-1", "owner_name": "Pin", "ask": "Which of the two?",
    "options": [{"label": "one"}], "agent": "home-other", "observers": ["home-other"], "after": ["a3"], "said": [{"tag": "Acked-by", "quote": "go"}], "check": "item_closed a3", "goal": "a goal",
    "wait_kind": "anchor", "wait_anchor": "a3", "wait_event": "pr 1 merged", "ask_by": "2027-02-01", "until": "2027-02-01", "draft": "a draft", "links": ["https://example.org/l"], "canvas": 1,
    "draft_head": {"to": "x"}, "brief": "a brief", "happened": "it happened", "step_proof": [{"step": 1}], "wait_reason": "a plain reason", "contact": "home-other", "waits": [{"kind": "item", "after": "a3"}],
    "wait_mode": "any", "test": True, "mover": MAIN, "then": MAIN,
}
ALSO = {"subject", "description", "project", "owner", "sender"}
check("1 the table below names every parameter of the tool", set(SENT) | ALSO == set(TOOL), sorted(set(TOOL) ^ (set(SENT) | ALSO)))
ALWAYS = {**BASE, "owner": MAIN, "fixes": []}      # what every call of the tool hands the write: the three required ones, the sender as owner and the list of corrections it made
got = handed(lambda: _wt_create.stackshot_create(**BASE, sender=MAIN))
check("1 a bare call hands the write the required values alone", got == ALWAYS, got)
got = handed(lambda: _wt_create.stackshot_create(**BASE, sender=MAIN, owner="home-other"))
check("1 the sender is the owner the write gets, over an owner passed", got == ALWAYS, got)
for name, value in SENT.items():
    got = handed(lambda: _wt_create.stackshot_create(**BASE, sender=MAIN, **{name: value}))
    check(f"1 {name} reaches the write as sent, and nothing else does", got == {**ALWAYS, name: value}, got)
handed(lambda: _wt_create.stackshot_create(**BASE, sender=MAIN))
check("1 the create tool's write is a session's, and no script route's", [(s["session"], s["question"], s["row"]) for s in SEEN] == [(True, False, False)], SEEN)

# ---------------------------------------------------------------- 2. who may write; a refusal of the write is the tool's and no flag outlasts it
got = handed(lambda: _wt_create.stackshot_create(**BASE))
check("2 no sender: refused before the write is reached", got.get("calls") == 0 and got.get("refused", "").startswith("Refused: pass sender="), got)
def boom(*a, **k): raise ToolError("Refused: a pretend refusal")
_create_svc.create_item = boom
try: why = refusal(lambda: _wt_create.stackshot_create(**BASE, sender=MAIN))
finally: _create_svc.create_item = REAL
check("2 a refusal of the write is the tool's, word for word, and no flag outlasts it", why == "Refused: a pretend refusal" and not writes.session_next(), why)

# ---------------------------------------------------------------- 2b. what the tool settles before the write: the order of its refusals, what it rewrites and the order of the reply's notes
why = refusal(lambda: _wt_create.stackshot_create(**BASE, request_id=chr(1)))
check("2b a request id with a control character is refused before the sender is asked for", why == "request_id = a random string of yours, without control characters", why)
got = handed(lambda: _wt_create.stackshot_create(**BASE, sender=MAIN, wait_reason="waiting for chrome to be connected", until="2027-02-01"))
check("2b a wait on a browser is refused before the write is reached", got.get("calls") == 0 and "browser" in got.get("refused", "").lower(), got)
APPLY, UNTIL = _wt_create._glossary.apply, _cfg.CFG["model"].get("owner_param_until")
_wt_create._glossary.apply = lambda s, d: (s + " (said right)", d + "\n- Said right", "\nGLOSS-NOTE")
_cfg.CFG["model"]["owner_param_until"] = "2099-01-01"
_create_svc.create_item = record
try:
    SEEN.clear()
    out = _wt_create.stackshot_create(**BASE, sender=MAIN, owner="home-other")
finally:
    _create_svc.create_item, _wt_create._glossary.apply = REAL, APPLY
    _cfg.CFG["model"].pop("owner_param_until")
    if UNTIL is not None: _cfg.CFG["model"]["owner_param_until"] = UNTIL
check("2b the write gets the rewritten subject and description", bool(SEEN) and (SEEN[0]["args"]["subject"], SEEN[0]["args"]["description"]) == (BASE["subject"] + " (said right)", DESC + "\n- Said right"), SEEN)
check("2b the reply is the write's, then the glossary's note, then the old owner parameter's", out.startswith("created.\nGLOSS-NOTE\n(note: owner is going away"), out[:300])

# ---------------------------------------------------------------- 2c. the tool's own sender check, and which refusal wins when two apply
OWNER = _members.first_name()
for who_ in (OWNER, f"{OWNER} board"):
    got = handed(lambda who_=who_: _wt_create.stackshot_create(**BASE, sender=who_))
    check(f"2c a sender that names {who_!r} is refused before the write is reached", got.get("calls") == 0 and got.get("refused", "").startswith(f"Refused: sender names {OWNER}."), got)
BROWSER = {"wait_reason": "waiting for chrome to be connected", "until": "2027-02-01"}
CTRL = {"request_id": chr(1)}
OWNER_PAST = "Refused: owner is not a parameter of create"

def refuse_as(text):
    def raiser(*a, **k): raise ToolError(text)
    return raiser

def first(starts, label, who=None, self_wait=None, **kw):
    """One call that two gates refuse: the reply is the earlier gate's, and the write is not reached."""
    until_was = _cfg.CFG["model"].get("owner_param_until")
    real_who, real_wait = _wt_create._oauth._who, _wt_create._gates.gate_self_wait
    _cfg.CFG["model"]["owner_param_until"] = "2000-01-01"
    if who: _wt_create._oauth._who = refuse_as(who)
    if self_wait: _wt_create._gates.gate_self_wait = refuse_as(self_wait)
    try:
        got = handed(lambda: _wt_create.stackshot_create(**BASE, **kw))
    finally:
        _wt_create._oauth._who, _wt_create._gates.gate_self_wait = real_who, real_wait
        _cfg.CFG["model"].pop("owner_param_until")
        if until_was is not None: _cfg.CFG["model"]["owner_param_until"] = until_was
    check(f"2c {label}", got.get("calls") == 0 and got.get("refused", "").startswith(starts), got)

first("WHO", "the identity check is before the request id's", who="WHO", sender=MAIN, **CTRL)
first("request_id = ", "the request id is before the old owner parameter", sender=MAIN, owner="home-other", **CTRL)
first(OWNER_PAST, "the old owner parameter is before the sender check", sender=OWNER, owner="home-other")
first("Refused: sender names", "the sender check is before the browser wait", sender=OWNER, **BROWSER)
first("Refused: pass sender=", "the missing sender is before the browser wait", **BROWSER)
first(_wt_create._browser_wait.REFUSAL, "the browser wait is before the self-wait gate", self_wait="SELF-WAIT", sender=MAIN, **BROWSER)
first("SELF-WAIT", "the self-wait gate is before the write", self_wait="SELF-WAIT", sender=MAIN)

# ---------------------------------------------------------------- 3. the real write: the faults of a form, their order and texts, and nothing stored
BAD = dict(BASE, owner=MAIN, next="no actor here", needs=["nobody-such"], anchors=["https://example.org/a"], until="not a date")
why = refusal(lambda: _wt_create._create(**BAD))
WANT = ("Refused: 3 problems in this call; fix all of them and send the call once more.\n"
        "(1) nobody-such is not a background agent of any project, nor this project's keeper; needs names one of those (for projects/example: none named), decision, or external\n"
        "(2) until is YYYY-MM-DD or YYYY-MM-DDTHH:MM (UTC), a real date (got 'not a date')\n"
        "(3) anchors belong to the project, not the item " + chr(0x2014) + " create the item, then anchors(project=<its project>, add=[url" + chr(0x2026) + "], items=[<its id>]) for a thread about this item, or without items for a project-wide one\n"
        "Not checked yet (they read what the faults above leave out; they run on the next send, once these are fixed):\n"
        "- the checks of the item as this create would store it (its mover, the wait's reason and end, the decision, the open step, the hand-off) (they read what the faults above leave open)")
check("3 a form with several faults is refused once, with these texts in the order the gates run", why == WANT, why)
check("3 …and nothing is stored", stored() == [], stored())

# ---------------------------------------------------------------- 4. the flat call of the server's writers: positional or by name, the record and the reply
def clean(gid):
    it = rd(gid)
    return it
g1, out1 = _create_svc.create_item(BASE["subject"], DESC, "projects/example", MAIN, f"{MAIN}: begin", priority="p2", by="a-label (a script on testbox)", extra={"job_gap": "x"})
it = clean(g1)
META_KEYS = ["contact", "job_gap", "last_activity", "next", "next_by", "owner", "phase", "priority", "project", "project_id"]
ITEM_KEYS = {"activity", "description", "filed_by", "metadata", "status", "subject", "written_at", "written_by"}
check("4 the flat call stores what it passes: the script as filed_by, its marks beside the owner, the lines and the priority", it.get("filed_by") == "a-label (a script on testbox)"
      and (it["metadata"].get("job_gap"), it["metadata"].get("owner"), it["metadata"].get("priority"), it["metadata"].get("next")) == ("x", U[MAIN], "p2", f"{MAIN}: begin") and it["description"] == DESC and it["status"] == "open", it)
check("4 …and the record has these fields and no other", sorted(it["metadata"]) == META_KEYS and ITEM_KEYS <= set(it), (sorted(it["metadata"]), sorted(it)))
check("4 …and its reply names the item it made", out1.startswith("created ") and stored() == [g1[1:]], (out1[:200], stored()))
reply = _wt_create.stackshot_create(**BASE, sender=MAIN, next=f"{MAIN}: begin", priority="p2", request_id="pin-1")
again = _wt_create.stackshot_create(**BASE, sender=MAIN, next=f"{MAIN}: begin", priority="p2", request_id="pin-1")
check("4 a retry with the same request id returns the item the first call made", "already created as " in again and len(stored()) == 2, again[:200])

# ---------------------------------------------------------------- 5. the call log: one line per call, the caller and the refusal, no other argument
def lines():
    return [json.loads(x) for f in sorted((T / "state/calls").glob("*.jsonl")) for x in f.read_text(encoding="utf-8").splitlines()]
async def calls():
    await server.mcp.call_tool("create", {**BASE, "subject": "[home] Pin the call log", "next": f"{MAIN}: begin", "sender": MAIN, "happened": "a private line"})
    try: await server.mcp.call_tool("create", {**BASE, "anchors": ["https://example.org/a"], "sender": MAIN, "happened": "another private line"})
    except ToolError: pass
n0 = len(lines()) if (T / "state/calls").exists() else 0
asyncio.run(calls())
new = [x for x in lines()[n0:] if x.get("tool") == "create"]
check("5 a create that goes through and one that is refused each leave one line", [x["ok"] for x in new] == [True, False], new)
check("5 …naming the caller and on a refusal why; no other argument is kept", len(new) == 2 and all(x.get("sender") == MAIN for x in new) and new[1].get("why", "").startswith("Refused") and "private line" not in json.dumps(new), new)

if fails:
    print(f"create_call: {len(fails)} of {len(ran)} failed"); sys.exit(1)
print(f"create_call: all {len(ran)} passed")
