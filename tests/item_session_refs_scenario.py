"""Scenario test: an item may refer to a session by its permanent id, and every place that shows or compares that reference reads it through the registry; fixture data, no live store, no network.

A session has one permanent id and a name that changes (a rename keeps the old name as an alias). An item's mover, then, hand-off from and to, open step writers and next-line actors may hold the
id, the current name or an old name of a session. What the item stores is not the question here (the writes are unchanged): the question is that a stored id reads as the session's current name
wherever a person sees it, and that two references to one session are one session wherever the code compares them. Covered, each on an item that holds the id (`PL`), one that holds the
session's old name (`OLD`) and one that holds a name two sessions carry (`TWIN`, never guessed):

  1  the item page (History, Mover, Then, Next, steps), the client item and `get` show the current name, never the id
  2  the hand-off notice and `get`'s hand-off lines name the sender and the recipient by their current names
  3  the audit's name compare, the hand-off match, the server's own `same_ref` and the writer check treat the id, the current name and the old name as one session
  4  a name two sessions carry stays the bare string it was stored as: shown as written, never equal to either session
  5  the server's own compares (the hand-off gate, the create's admission, the owner-state mover step, the ladder entry) read two spellings of one session as one
  6  a name the registry does not hold at all is shown as stored and is never equal to a session

    tests/run-suite item_session_refs       → exit 0 / 1"""
import html, json, os, re, sys, pathlib, time, logging
SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _scratch, _instance, _env
tmp = _scratch.mkdtemp(prefix="itemsessrefs-"); T = pathlib.Path(tmp)
toml = _instance.apply(_instance.base_toml())
_env.write(tmp, toml, prefixes=True, person=True, rulebook=False, sessions="links")   # the fixture registry, never the host's store
for d in ("store/a", "fleet/a", "links/a", "state/anchor-hub", "brain/projects", "touch", "secrets"): (T / d).mkdir(parents=True)
now = time.time(); H = 3600.0
def uid(n): return f"00000000-0000-4000-8000-{n:012d}"
PL, BD, X1, X2 = uid(101), uid(102), uid(103), uid(104)         # the lead (renamed), the builder, two sessions that both carry the name `proj-twin`
TL, TB, T1, T2 = uid(201), uid(202), uid(203), uid(204)         # their transcripts
LEAD, LEAD_OLD, BUILD, TWIN, GHOST = "proj-lead", "proj-lead-old", "proj-build", "proj-twin", "proj-ghost"
(T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "testbox", "claude": "1.0.0"}))
(T / "fleet/a/sessions.json").write_text(json.dumps({TL: {"name": LEAD, "machine": "a", "seen": now}, TB: {"name": BUILD, "machine": "a", "seen": now}}))
(T / "store/projects.json").write_text(json.dumps({"pages": {"projects/alpha": {"title": "Alpha", "name": "Alpha", "org": "home", "tags": [], "type": "project", "session": LEAD, "status": "active", "board": [], "board_open": 0,
                                                                                 "agents": {LEAD: "the lead", BUILD: "the builder"}}}}))
(T / "brain/projects/alpha.md").write_text(f"---\ntitle: Alpha\nagents:\n  {LEAD}: the lead\n  {BUILD}: the builder\n---\n\n# Alpha\n")
def row(sid, name, aliases=(), tr=()):
    return {"id": sid, "name": name, "aliases": list(aliases), "project": None, "project_key": None, "role": None, "lane": "max", "model": "opus", "effort": "medium", "pane": name, "cwd": "/work/example",
            "state": "live", "created": "2026-10-21T21:00:00Z", "retired_at": None, "transcripts": [{"id": t, "machine": "a", "at": "2026-10-21T21:00:00Z"} for t in tr]}
REGF = T / "links/a/session-registry.json"
REGF.write_text(json.dumps({"schema": 1, "machine": "a", "written": "2026-10-22T07:00:00Z", "sessions": {r["id"]: r for r in (
    row(PL, LEAD, [LEAD_OLD], [TL]), row(BD, BUILD, [], [TB]), row(X1, "proj-x1", [TWIN], [T1]), row(X2, "proj-x2", [TWIN], [T2]))}}))

sys.path.insert(0, STACK); logging.disable(logging.INFO)
fails = []; ran = []
def check(name, cond, got=None):
    ran.append(name)
    if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:900]}" if got is not None else ""))
from stackshot.fleet import sessions_registry as sr; sr.TTL = 0; sr.reset()
check("setup: the registry resolves the id, the current name and the old name to one session, and the twin name to none",
      all(sr.resolve(x) == PL for x in (PL, LEAD, LEAD_OLD, TL)) and sr.resolve(TWIN) is None and sr.display_name(LEAD_OLD) == LEAD)

def item(i, subject, status="open", **meta):
    d = {"id": str(i), "subject": subject, "description": "A thing. It lives here.", "status": status, "updated": now - 3 * H, "state_updated": now - 3 * H, "confirmed": now - 3 * H,
         "metadata": {"owner": PL, "project": "projects/alpha", **meta}}
    (T / f"store/a/{i}.json").write_text(json.dumps(d))
def hand(to, frm): return {"to": to, "from": frm, "at": now - 600, "delivered_at": now - 590, "taken_at": None}
# 1: ids. 2: the old name (an alias). 3: the twin name
for i, (who, then, frm) in {1: (PL, BD, BD), 2: (LEAD_OLD, BUILD, BUILD), 3: (TWIN, TWIN, TWIN)}.items():
    item(i, f"[home] ref item {i}", mover=who, then=then, next=f"{who}: first thing\n{then}: second thing", handoff=hand(who, frm),
         steps=[{"text": "an earlier step", "status": "done", "by": who, "at": now - 2 * H}])
item(4, "[home] ref item 4", mover=GHOST, then=GHOST, next=f"{GHOST}: first thing", handoff=hand(GHOST, GHOST), steps=[{"text": "an earlier step", "status": "done", "by": GHOST, "at": now - 2 * H}])   # a name the registry does not hold at all, not a twin
(T / "store/next-id").write_text("10"); (T / "store/anchors.json").write_text("{}")

from stackshot.web import server  # noqa: F401  installs the server hooks the readers use
from stackshot.web.ui import render as ui_render
from stackshot.web import client_item
from stackshot.web.tools import get as get_tool
from stackshot.service import handoff as ho_svc
from stackshot.service.store import _load
bd = ui_render.Board(f"{tmp}/store")
plain = lambda h: html.unescape(re.sub(r"<[^>]+>", " ", h))
def text_of(i): return plain(bd.item_html(f"a{i}"))
def get_of(i):
    it = _load(f"a{i}"); it["gid"] = f"a{i}"
    return get_tool._fmt(it)

# ---- 1. what a person reads
for i, label in ((1, "id"), (2, "old name")):
    pg, gt = text_of(i), get_of(i)
    check(f"1 {label}: the item page never shows the id", PL not in pg and BD not in pg, [m for m in (PL, BD) if m in pg])
    check(f"1 {label}: the item page names no session, not the current name of the mover and not the old one", LEAD not in pg and LEAD_OLD not in pg, [m for m in (LEAD, LEAD_OLD) if m in pg])
    check(f"1 {label}: get never shows the id or the old name", PL not in gt and BD not in gt and LEAD_OLD not in gt, gt[:600])
    st, body = client_item.payload(f"a{i}")
    check(f"1 {label}: the client item names the current mover", st == 200 and body.get("mover") == LEAD, body)
check("1 twin: a name two sessions carry is not on the item page; get shows it as stored, never as either of them", TWIN not in text_of(3) and TWIN in get_of(3) and "proj-x1" not in text_of(3) and "proj-x2" not in get_of(3))

# ---- 2. the hand-off
for i, label in ((1, "id"), (2, "old name")):
    it = _load(f"a{i}"); it["gid"] = f"a{i}"
    note = ho_svc.handoff_text(f"a{i}", it, it["metadata"]["handoff"])
    lines = "\n".join(ho_svc.handoff_lines(it))
    check(f"2 {label}: the hand-off notice names the sender by its current name", BD not in note and BUILD in note, note[:300])
    check(f"2 {label}: get's hand-off line names the recipient by its current name", PL not in lines and LEAD_OLD not in lines and LEAD in lines, lines)

# ---- 3. what the code compares
from stackshot.anchors import anchors as A
from stackshot.audit import audit_checks as AC
from stackshot.audit import silence as SIL
from stackshot.service import cue_note
from stackshot.waits import ladder
from stackshot.web.ui import render_state as RS
check("3 the id, the current name and the old name are one session to the anchors compare and to the page's compare",
      all(A.same_session(a, b) and RS.same_ref(a, b) for a in (PL, LEAD, LEAD_OLD) for b in (PL, LEAD, LEAD_OLD)))
check("3 the audit's name compare reads the id, the current name and the old name alike, and tells the builder from the lead", len({AC._norm(x) for x in (PL, LEAD, LEAD_OLD)}) == 1 and AC._norm(BD) != AC._norm(PL))
def working(agent): return {"metadata": {"work": [{"text": "migrating", "agent": agent, "state": "in progress", "ts": now - 60.0}]}}
for label, ref in (("id", PL), ("old name", LEAD_OLD)):
    check(f"3 {label}: a status line the id or old name left in progress is the lead's own running subagent", SIL.subagent_running(working(ref), now, LEAD) is True)
check("3 a status line of another session is not the lead's", SIL.subagent_running(working(BD), now, LEAD) is False and SIL.subagent_running(working(BD), now, LEAD_OLD) is False)
item(11, "[home] waits on a relay", mover=PL, wait_kind="relay", wait_event="the contract", next=f"{PL}: read it")
item(10, "[home] lifts a wait", mover=LEAD_OLD, wait_kind="relay", wait_event="the contract", next=f"{LEAD_OLD}: go on")
was = _load("a10"); now_ = json.loads(json.dumps(was)); now_["metadata"].pop("wait_kind"); now_["metadata"].pop("wait_event")
note = cue_note.note("a10", was, now_)
check("3 the cue note finds the other item of the same session whichever way each item names it", "a11" in note, note)
import builtins
from stackshot.service import stamp
def item_opens(fn):
    """(what `fn` answers, the item files it opened)"""
    seen, real_open = [], builtins.open
    def spy(f, *a, **k):
        seen.append(str(f)); return real_open(f, *a, **k)
    builtins.open = spy
    try: out = fn()
    finally: builtins.open = real_open
    return out, [p for p in seen if re.search(r"/[a-z]/\d+\.json$", p)]
stamp._phase_sweep()
time.sleep(0.3)      # a file just written is not kept by the shared reader
stamp._phase_sweep()
idle, reread = item_opens(stamp._phase_sweep)
check("3 a phase sweep reads through the store's cache: no unchanged item file is opened again", idle == [] and not reread, (idle, reread[:5]))
again, reread = item_opens(lambda: cue_note.note("a10", was, now_))
check("3 the cue note reads through the store's cache too", "a11" in again and not reread, (again, reread[:5]))
old = {"mover": PL, "ver": [1.0, 2.0], "restarts": 2}
check("3 an episode of the hand-off audit is the same for the id and the current name (its count of the mover's confirms is kept)", ladder.enter(old, LEAD, [1.0, 2.0], 0.0).get("restarts") == 2)
check("3 …and not for the builder", not ladder.enter(old, BUILD, [1.0, 2.0], 0.0).get("restarts"))

# ---- 4. a name two sessions carry is never guessed
check("4 the twin name is one session to nobody but itself", A.same_session(TWIN, TWIN) and not A.same_session(TWIN, "proj-x1") and not A.same_session(TWIN, "proj-x2") and not A.same_session(TWIN, LEAD) and not RS.same_ref(TWIN, X1))
check("4 the audit's compare keeps it apart from both", AC._norm(TWIN) == TWIN and AC._norm(TWIN) not in (AC._norm("proj-x1"), AC._norm("proj-x2")))
check("4 a status line under the twin name is not the lead's, nor the first twin's", SIL.subagent_running(working(TWIN), now, LEAD) is False and SIL.subagent_running(working(TWIN), now, "proj-x1") is False)
check("4 the display never turns it into one of them", RS.shown_ref(TWIN) == TWIN and sr.display_name(TWIN) is None)

# ---- 5. the server's own compares: the hand-off gate, the create's admission, the mover step and the ladder entry read two spellings of one session as one
import contextlib, types
from fastmcp.exceptions import ToolError
from stackshot.model import holders as HOLD
from stackshot.service import create as CR, gates as G, mover_steps as MS
from stackshot.waits import handoff as WH
@contextlib.contextmanager
def patched(obj, **kw):
    was = {k: getattr(obj, k) for k in kw}
    for k, v in kw.items(): setattr(obj, k, v)
    try: yield
    finally:
        for k, v in was.items(): setattr(obj, k, v)
def gate(mover, then, needs=(), dflt=LEAD, to=LEAD):
    """gate_handoff for a write that hands the item to `to` while the project's default mover is `dflt` → "refused" | "ok" """
    meta = {"project": "projects/alpha", "mover": mover, "then": then, **({"needs": list(needs)} if needs else {})}
    with patched(ho_svc, handoff_on=lambda: True, handoff_pane=lambda who: "the pane is closed", handoff_background=lambda p: []), patched(WH, detect=lambda *a, **k: to), patched(G._telling, fallback_mover=lambda p: dflt):
        try: G.gate_handoff("a1", {}, {"status": "open", "metadata": meta}, "proj-writer"); return "ok"
        except ToolError: return "refused"
check("5 gate: a `then` the server defaulted to the builder is no hand-off the writer made, in plain names", gate(BUILD, LEAD, needs=[LEAD]) == "ok")
check("5 gate: …the same when `then` holds the id and a need the current name, the current name and the id, or the old name",
      [gate(BUILD, PL, needs=[LEAD]), gate(BUILD, LEAD, needs=[PL]), gate(BUILD, PL, needs=[LEAD_OLD]), gate(BUILD, LEAD_OLD, needs=[LEAD])] == ["ok"] * 4)
check("5 gate: a mover that holds another session's current name stays named whichever way `then` spells the default", gate(BUILD, PL, needs=[LEAD], to=BUILD) == "refused" and gate(BUILD, LEAD, needs=[LEAD], to=BUILD) == "refused")
check("5 gate: a hand-off to the mover is refused whichever way the mover and `then` spell the session", [gate(m, t) for m in (LEAD, PL, LEAD_OLD) for t in (LEAD, PL)] == ["refused"] * 6)
check("5 gate: a need that is another session than the default `then` is a hand-off the writer made", gate(BUILD, LEAD, needs=[BD], to=BUILD) == "refused" and gate(BD, LEAD, needs=[LEAD_OLD], dflt=BUILD) == "refused")
check("5 gate: a name the registry does not hold is never the default session (and is itself when it is the one named)", gate(BUILD, LEAD, needs=[GHOST], to=GHOST) == "refused" and gate(BUILD, GHOST, needs=[GHOST], dflt=GHOST, to=GHOST) == "ok")

def admitted(mover, dflt):
    """does a create that names no mover ask admission, when the derived mover is `mover` and the project's builder is `dflt`"""
    asked = []
    with patched(CR._item_read, _model_of=lambda it: types.SimpleNamespace(state=CR._model.ALIVE, mover=mover)), patched(CR._telling, fallback_mover=lambda p: dflt), \
         patched(CR._admission, place_new=lambda meta, now=None: asked.append(meta.get("project")) or ""):
        CR.create_item(subject="[home] admitted", description="- Goal: Done when the thing is done\n- A second bullet", project="projects/alpha", owner="proj-writer", next="proj-writer: begin")
    return bool(asked)
check("5 create: the derived mover is the project's builder when it is the same session, whichever way each is named, so admission is asked",
      [admitted(m, d) for m, d in ((LEAD, LEAD), (PL, LEAD), (LEAD_OLD, LEAD), (LEAD, PL), (LEAD, LEAD_OLD), (GHOST, GHOST), (TWIN, TWIN))] == [True] * 7)
check("5 create: …and not when it is another session, a name the registry does not hold, or a twin name read as one of its two sessions",
      [admitted(m, d) for m, d in ((BUILD, LEAD), (BD, LEAD), (GHOST, LEAD), (LEAD, GHOST), (TWIN, "proj-x1"), ("proj-x1", TWIN))] == [False] * 6)

def stepped(then, mover=LEAD):
    """does the owner-state mover step look for a better `then` (the front agent that relayed the ask is the `then`), when the settle's `then` is `then` and the item's mover is `mover` → asked"""
    me = MS._members.first().name
    asked = []
    item_ = {"id": "1", "status": "open", "metadata": {"project": "projects/alpha", "mover": mover, "needs": ["decision"]}}
    meta = dict(item_["metadata"])
    with patched(MS._model, settle=lambda *a, **k: {"mover": me, "then": then}), patched(MS, _owner_then=lambda *a, **k: asked.append(1) or BUILD), patched(HOLD, _is_background=lambda *a, **k: False):
        MS._owner_state_mover(item_, meta, False, item_)
    return bool(asked)
check("5 mover step: the settle's `then` is the item's mover whichever way each is named, so a better `then` is looked for",
      [stepped(t, m) for t, m in ((LEAD, LEAD), (PL, LEAD), (LEAD_OLD, LEAD), (LEAD, PL), (LEAD, LEAD_OLD), (GHOST, GHOST))] == [True] * 6)
check("5 mover step: …and not when it is another session, a name the registry does not hold, or a twin name read as one of its two sessions",
      [stepped(t, m) for t, m in ((BUILD, LEAD), (BD, LEAD), (GHOST, LEAD), (LEAD, GHOST), (TWIN, "proj-x1"), ("proj-x1", TWIN))] == [False] * 6)

kept = lambda old, mover: ladder.enter(old, mover, [1.0, 2.0], 0.0).get("restarts") == 2
check("5 ladder: the entry keeps the count of confirms for the mover whichever way it is named (id, current name, old name)",
      [kept({"mover": a, "ver": [1.0, 2.0], "restarts": 2}, b) for a in (PL, LEAD, LEAD_OLD) for b in (PL, LEAD, LEAD_OLD)] == [True] * 9)
check("5 ladder: …not for another session, a changed version, a twin name read as one of its sessions, or a name the registry does not hold",
      not any((kept({"mover": BD, "ver": [1.0, 2.0], "restarts": 2}, LEAD), kept({"mover": LEAD, "ver": [9.0], "restarts": 2}, LEAD), kept({"mover": TWIN, "ver": [1.0, 2.0], "restarts": 2}, "proj-x1"),
               kept({"mover": GHOST, "ver": [1.0, 2.0], "restarts": 2}, LEAD), kept({"mover": LEAD, "ver": [1.0, 2.0], "restarts": 2}, GHOST))) and kept({"mover": GHOST, "ver": [1.0, 2.0], "restarts": 2}, GHOST))
check("5 ladder: a missing old entry or an old entry with no mover keeps nothing", not kept(None, LEAD) and not kept({"ver": [1.0, 2.0], "restarts": 2}, LEAD) and not kept({"ver": [1.0, 2.0], "restarts": 2}, ""))

# ---- 6. a name the registry does not hold: shown as stored, never one of the sessions
check("6 a name not in the registry is shown unchanged on the page and by get", GHOST in text_of(4) and GHOST in get_of(4) and all(n not in text_of(4) + get_of(4) for n in (PL, BD, LEAD_OLD, "proj-x1", "proj-x2")), (GHOST in text_of(4), GHOST in get_of(4)))
check("6 …and is no session to any compare: never the lead, the builder or either twin, only itself", sr.resolve(GHOST) is None and sr.display_name(GHOST) is None and RS.shown_ref(GHOST) == GHOST
      and A.same_session(GHOST, GHOST) and RS.same_ref(GHOST, GHOST) and not any(A.same_session(GHOST, o) or RS.same_ref(GHOST, o) or A.same_session(o, GHOST) for o in (PL, LEAD, LEAD_OLD, BD, BUILD, TWIN, X1, "proj-x1")))
check("6 …the audit's compare keeps it as it is", AC._norm(GHOST) == GHOST and AC._norm(GHOST) not in (AC._norm(LEAD), AC._norm(BUILD)))

print(f"{len(ran) - len(fails)}/{len(ran)} checks passed")
sys.exit(1 if fails else 0)
