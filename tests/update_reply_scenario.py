"""Scenario test for what an update's reply carries (web/tools/get.py `fmt_change`, web/page_debts.py `_nag`): fixture data, no live store, no network, no server socket.

  1  an update that adds one line to the history of a long item: the reply carries the lines a session goes on from (the mover, the state, the model line, what the item waits for and asks, every open step in full with its number) and the new
     line, and none of the description, the earlier history, the finished steps or the anchors; it ends by saying where the rest is
  2  what the write changed is in it: a step marked done, a new step, a new day, a new description or brief by its size, a field taken away by its name
  3  a fact the item still gets wrong, and one a server pass changes between two writes, is said on every update, changed or not; the page rule's hook finds the item's project in the reply
  4  a write that closes or reopens the item, get and the brief print the whole item as before; a comparison that fails prints it whole too, and the write stands
  5  the page debt: how it is settled is said the first time, for a page newly owed and once an hour, and is one line in between; the pages others owe are not on it
  6  the update tool gives this reply, and the short form of the page debt

    tests/run-suite update_reply    -> exit 0 / 1"""
import copy, json, logging, os, pathlib, sys, time
SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _env, _instance, _scratch
tmp = _scratch.mkdtemp(prefix="update-reply-"); T = pathlib.Path(tmp)
_env.write(tmp, _instance.apply(_instance.base_toml(), keywords=True), prefixes=True, person=True, require_marks=False, home=True)
for d in ("store/a", "fleet/a", "state", "brain/projects", "home"): (T / d).mkdir(parents=True, exist_ok=True)
sys.path.insert(0, STACK); logging.disable(logging.INFO)
fails = []; ran = []
def check(name, cond, got=None):
    ran.append(name)
    if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:1500]}" if got is not None else ""))

(T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "testbox", "claude": "1.0.0"}))
(T / "fleet/a/sessions.json").write_text(json.dumps({f"00000000-0000-4000-8000-00000000000{i}": {"name": n, "machine": "a", "seen": time.time()} for i, n in enumerate(("home-front", "team-back"), 1)}))
(T / "store/projects.json").write_text(json.dumps({"pages": {"projects/alpha": {"title": "Alpha", "name": "Alpha", "org": "home", "tags": [], "type": "project", "session": "home-front", "status": "active", "board": [], "board_open": 0}}}))
(T / "store/next-id").write_text("900"); (T / "store/anchors.json").write_text("{}")
(T / "brain/projects/alpha.md").write_text("---\ntitle: Alpha\n---\n\n# Alpha\n")
from stackshot.projects import pages
from stackshot.web import page_debts, server  # noqa: F401  (the server installs the hooks the item readers use)
from stackshot.web.tools import get as _get_tool

now = time.time(); HOUR = 3600.0
STEPS = [{"text": f"home-front: finished step {i} of the import", "status": "done", "by": "home-front", "at": now - 50 * HOUR + i} for i in range(1, 9)]
OPEN = ["home-front: read the second export against the first and write down each row that differs, " + "with the column and both values, " * 4 + "then send the list",
        "team-back: load the corrected file"]
def item(**meta):
    """A long open item: a description, twelve lines of history, eight finished steps, two open ones, a brief and two project-wide anchors on its page."""
    steps = copy.deepcopy(STEPS) + [{"text": t, "status": "open"} for t in OPEN]
    return {"id": "1", "gid": "a1", "subject": "[home] import the second export", "description": "- Goal: both exports agree\n- The first export is in the archive\n- The second one came on Friday", "status": "open",
            "created": now - 99 * HOUR, "updated": now, "state_updated": now, "confirmed": now,
            "metadata": {"owner": "home-front", "mover": "home-front", "project": "projects/alpha", "goal": "both exports agree", "next": "\n".join(OPEN), "steps": steps, "brief": "- what there is to decide\n- what it costs",
                         "timeline": [{"at": now - 40 * HOUR + i, "by": "home-front", "text": f"earlier event {i}"} for i in range(12)], **meta}}
def after(was, **meta):
    it = copy.deepcopy(was); it["metadata"].update(meta); return it
def grown(was, text):
    return [*was["metadata"]["timeline"], {"at": now, "by": "home-front", "text": text}]
def block(reply, label):
    """The lines under `label:` in a reply, up to the next line that is no step."""
    rest = reply.split(f"\n{label}:\n", 1)[1].split("\n") if f"\n{label}:\n" in reply else []
    return rest

# ---------------------------------------------------------------- 1. a small update of a long item
was = item(until="2031-01-02", wait_reason={"text": "the second export is made on that day", "wake": "2031-01-02"})
reply = _get_tool.fmt_change(after(was, timeline=grown(was, "the file arrived")), was)
whole = _get_tool.fmt_reply(after(was, timeline=grown(was, "the file arrived")))
lines = reply.split("\n")
check("1 the first line names the item with its status and subject", lines[0] == whole.split("\n")[0], lines[0])
check("1 the mover, the model line and the day it waits for are there although the write left them", all(any(ln.startswith(k) for ln in lines) for k in ("mover:", "model:", "until: 2031-01-02")), reply)
check("1 every open step is there in full, under the number done=[…] takes", f"9. [open] {OPEN[0]}" in lines and f"10. [open] {OPEN[1]}" in lines, reply)
check("1 the new line of the history is there and no earlier one", "the file arrived" in reply and "earlier event" not in reply, reply)
check("1 nothing the write left as it was: no description, goal, brief, wait reason, finished step, anchor or pr ref", not any(x in reply for x in ("The first export", "goal:", "brief:", "wait reason:", "finished step", "anchors (", "pr ref:", "confirmed:")), reply)
check("1 an open step is written once: there is no next: beside the checklist", "\nnext:" not in reply and reply.count(OPEN[1]) == 1, reply)
check("1 the last line says what is left out and where it is", lines[-1] == _get_tool.CHANGE_END and "get shows the whole item" in lines[-1], lines[-1])
check("1 the reply is under half of the whole item", len(reply) * 2 < len(whole), (len(reply), len(whole)))
ask = item(needs=["decision"], ask="Decide: load the file now? · Recommend: yes", mover="Oliver")
r_ask = _get_tool.fmt_change(after(ask, priority="p1"), ask)
check("1 what the item needs and asks is there although the write left it", "\nneeds: " in r_ask and ("\nask: Decide: load the file now?" in r_ask) == ("\nask: " in _get_tool.fmt_reply(ask)), r_ask)

# ---------------------------------------------------------------- 2. what the write changed
was = item()
steps = copy.deepcopy(was["metadata"]["steps"]); steps[8].update(status="done", by="home-front", at=now); steps.append({"text": "home-front: compare the totals", "status": "open"})
r2 = _get_tool.fmt_change(after(was, steps=steps, next=OPEN[1] + "\nhome-front: compare the totals"), was)
check("2 a step this write finished is there, clipped, and a new one in full", any(ln.startswith("9. [done] home-front: read the second export") and len(ln) < 130 for ln in r2.split("\n")) and "11. [open] home-front: compare the totals" in r2, r2)
check("2 …and the steps finished before it are not", "finished step" not in r2, r2)
check("2 a field the write set is there", "\npriority: p1" in _get_tool.fmt_change(after(was, priority="p1"), was))
redone = copy.deepcopy(was); redone["description"] = "- Goal: both exports agree\n- Only the second one is left"
r3 = _get_tool.fmt_change(redone, was)
check("2 a new description is named by its size, not sent back", "\ndescription: 2 lines, " in r3 and "Only the second one is left" not in r3, r3)
r4 = _get_tool.fmt_change(after(was, brief="- one line to decide on"), was)
check("2 …and so is a new brief", "\nbrief: 1 lines, 23 characters (get shows it)" in r4 and "one line to decide on" not in r4, r4)
waited = item(until="2031-01-02", wait_reason={"text": "the second export is made on that day", "wake": "2031-01-02"}, priority="p1")
freed = copy.deepcopy(waited)
for k in ("until", "wait_reason", "priority"): freed["metadata"].pop(k)
r5 = _get_tool.fmt_change(freed, waited)
gone = next((ln for ln in r5.split("\n") if ln.startswith("no longer shown: ")), "")
check("2 a field the write took away is named", all(k in gone for k in ("until", "wait reason", "priority")) and "2031-01-02" not in r5, r5)
check("2 …and a write that takes nothing away has no such line", "no longer shown" not in r2 + r3 + r4 + reply)
check("2 the comparison changes neither copy of the item", was == item() | {k: was[k] for k in was}, None)

hid = item(needs=["decision"], ask="Decide: load the file now? · Recommend: yes", mover="Oliver")
freed2 = after(hid, goal="Oliver reads the answers on the board", needs=["home-front"], mover="home-front")
r8 = _get_tool.fmt_change(freed2, hid)
check("2 a changed field that speaks of the answers on the board is there", "\ngoal: Oliver reads the answers on the board\n" in r8 and "\n\n" not in r8, r8)
labelled = copy.deepcopy(was); labelled["description"] = "needs: a hand from someone\nbackground: the export"
r9 = _get_tool.fmt_change(after(labelled, priority="p1"), labelled); r10 = _get_tool.fmt_change(redone, labelled)
check("2 a description that opens like a field is no field: not sent back when it was left, by its size when it changed", "a hand from someone" not in r9 + r10 and "description:" not in r9 and "\ndescription: 2 lines, " in r10 and "no longer shown" not in r10, (r9, r10))
drafted = after(hid, draft="- first line of the text\n- second line of the text")
r11 = _get_tool.fmt_change(drafted, hid)
check("2 a new draft is named by its size", "\ndraft: " in r11 and "lines, " in r11 and "second line of the text" not in r11, r11)
said_ = lambda n: [{"ts": now - 90 + i, "kind": "comment", "text": f"answer number {i}"} for i in range(1, n + 1)]
told2, told3 = after(was, answers=said_(2)), after(was, answers=said_(3))
if "answer number 2" in _get_tool._fmt(told2):
    r12 = _get_tool.fmt_change(told3, told2)
    check("2 of the owner's answers only the new one is there", "answer number 3" in r12 and "answer number 2" not in r12 and "answers on the board:" in r12, r12)
else: check("2 the answers fixture is read", False, _get_tool._fmt(told2))
many = copy.deepcopy(was); many["metadata"]["steps"][9]["text"] = many["metadata"]["next"] = OPEN[1] + "\n  - the first half\n  - the second half"
many["metadata"]["steps"][8]["status"] = "done"
check("2 an open step of several lines is there with all of them", "10. [open] team-back: load the corrected file\n  - the first half\n  - the second half" in _get_tool.fmt_change(after(many, priority="p1"), many), _get_tool.fmt_change(after(many, priority="p1"), many))

# ---------------------------------------------------------------- 3. what is still wrong is said again
stale = item(next_stale={"fields": ["needs"], "by": "team-back", "at": now - HOUR})
r6 = _get_tool.fmt_change(after(stale, priority="p1"), stale)
check("3 a note on what the item still gets wrong is on every update's reply", "next may be stale: team-back changed needs" in r6, r6)

EVER = {"recycle": dict(recycle=True, recycle_at=now - HOUR), "check": dict(check="pr:example/repo#7"), "wait failed": dict(wait_failed={"what": "the wait", "why": "the pull request was closed", "at": now - HOUR}),
        "undelivered notices": dict(undelivered=[{"at": now - HOUR, "tag": "stall", "to": "team-back", "why": "no pane"}]), "after": dict(after=["a77"]), "wake": dict(wake="2031-01-02"), "then": dict(then="team-back", needs=["decision"], ask="Decide: load it now? · Recommend: yes", mover="Oliver"), "state": dict(state="doing")}
for label, fields in EVER.items():
    it = item(**fields); rep = _get_tool.fmt_change(after(it, priority="p1"), it)
    here = [ln for ln in _get_tool._fmt(it).split("\n") if ln.startswith(f"{label}:")]
    check(f"3 {label}: is on the reply of an update that left it", bool(here) and all(ln in rep.split("\n") for ln in here), (here, rep))
trap = item(next="team-back: file it on the other page (project: projects/beta)", steps=[])
check("3 the page rule's hook reads the item's own project from the reply, before any text a session wrote", pages.reply_project("updated a1.\n" + _get_tool.fmt_change(after(trap, goal="see project: projects/beta"), trap)) == "projects/alpha",
      _get_tool.fmt_change(after(trap, goal="see project: projects/beta"), trap))

# ---------------------------------------------------------------- 4. the whole item where it is wanted
closed = copy.deepcopy(was); closed.update(status="completed"); closed["metadata"].update(outcome="done")
check("4 a write that closes the item prints it whole", _get_tool.fmt_change(closed, was) == _get_tool.fmt_reply(closed))
check("4 …and one that reopens it", _get_tool.fmt_change(was, closed) == _get_tool.fmt_reply(was))
check("4 get prints every line, with no line of the short reply", all(x in _get_tool._fmt(was) for x in ("The first export", "goal:", "earlier event 0", "finished step 1", "\nnext:\n", "\nchecklist:\n")) and _get_tool.CHANGE_END not in _get_tool._fmt(was))
real = _get_tool._change_steps
def broken(*_a): raise ValueError("a fault in the comparison")
_get_tool._change_steps = broken
try: r7 = _get_tool.fmt_change(after(was, priority="p1"), was)
finally: _get_tool._change_steps = real
check("4 a comparison that fails prints the item whole and raises nothing", r7 == _get_tool.fmt_reply(after(was, priority="p1")), r7[:300])

# ---------------------------------------------------------------- 5. the page debt
DEBTS = {"projects/alpha": {"home-front": {"ts": now - HOUR, "item": "a1"}}, "projects/beta": {"team-back": {"ts": now - HOUR, "item": "a2"}}}
keep = {n: getattr(page_debts, n) for n in ("_owed_settle", "_owed_readable", "_session_id", "_same_sess", "_debt_strict", "time")}
class _Clock:
    """The module's clock, moved by hand."""
    at = now
    def __getattr__(self, name): return getattr(time, name)
    def time(self): return self.at
clock = _Clock()
page_debts._owed_settle = lambda *_a, **_k: DEBTS; page_debts._owed_readable = lambda d: d
page_debts._session_id = lambda o: o; page_debts._same_sess = lambda a, b: a == b; page_debts._debt_strict = lambda *_a: False; page_debts.time = clock
try:
    full = page_debts._nag("home-front")
    one = page_debts._nag("home-front", short=True); two = page_debts._nag("home-front", short=True)
    check("5 the first update's reply says how the debt is settled", "owed by you: projects/alpha" in one and "is followed by a page update" in one, one)
    check("5 …the next one names the page alone", "owed by you: projects/alpha (a1, " in two and "is followed by a page update" not in two and len(two) < 120, two)
    check("5 the pages others owe are on neither, and on the full form still", "projects/beta" not in one + two and "pages owed by others: projects/beta" in full, (one, two, full))
    DEBTS["projects/gamma"] = {"home-front": {"ts": now, "item": "a3"}}
    three = page_debts._nag("home-front", short=True)
    check("5 a page newly owed is told with how it is settled", "projects/gamma" in three and "is followed by a page update" in three, three)
    check("5 …once", "is followed by a page update" not in page_debts._nag("home-front", short=True))
    clock.at = now + HOUR + 1
    check("5 an hour later it is said again", "is followed by a page update" in page_debts._nag("home-front", short=True))
    strict = [False]; page_debts._debt_strict = lambda *_a: strict[0]
    page_debts._nag("home-front", short=True); strict[0] = True
    check("5 a debt now settled another way is told again", "is followed by a page update" in page_debts._nag("home-front", short=True)); strict[0] = False
    page_debts._nag("home-front", short=True); DEBTS.pop("projects/gamma")
    check("5 a page that is paid is no reason to say it again", "is followed by a page update" not in page_debts._nag("home-front", short=True))
    check("5 a session that owes nothing gets no line", page_debts._nag("home-other", short=True) == "" and page_debts._nag("", short=True) == "")
finally:
    for n, v in keep.items(): setattr(page_debts, n, v)

# ---------------------------------------------------------------- 6. the update tool itself
from stackshot.web.tools import update as _update_tool
_env.no_publish(); _env.no_owing_note(); _env.notices()
it = item(); it.pop("gid"); it["id"] = "1"
(T / "store/a/1.json").write_text(json.dumps(it), encoding="utf-8")
asked = []; page_debts_nag = page_debts._nag
page_debts._nag = lambda *a, **k: asked.append((a, k)) or ""
try: said = _update_tool.stackshot_update("a1", sender="home-front", priority="p1", happened="the file arrived")
finally: page_debts._nag = page_debts_nag
check("6 the tool's reply is the short one, with what this call changed", said.startswith("updated ") and _get_tool.CHANGE_END in said and "\npriority: p1" in said and "the file arrived" in said and "earlier event" not in said and "The first export" not in said, said)
check("6 …and asks for the short form of the page debt", bool(asked) and asked[-1][1].get("short") is True, asked)

print(json.dumps({"checks": len(ran), "fails": fails}))
sys.stdout.flush()
os._exit(1 if fails else 0)
