"""Scenario test for the update, complete and confirm writes (stackshot/service/update.py: `update_item`, `update_unlocked`, `complete_item`, `confirm_item` with their `Hooks`) — a scratch store, fake hooks, no server, no port, no network.

The update runs the write gates (service/gates.py: this suite replaces each there with a recorder) and the checks and notices in web/ through `Hooks` (the helpers in service/ and below are replaced on their modules), saves through the write path (`service/writes.py`) and tells the sessions the write concerns, in an order that is part of what an
update means. This suite installs hooks that record each call and return what a gate that lets the write through returns, wraps the save in a recorder (which calls the real one) and holds:

  1  order          the whole sequence of a plain update, from the pre-lock read of an event wait to the publish; the save comes before the publish, the gates before the save
  2  flags          the thread-local flags are read through the hooks, on writes that reach each gate: a session's write meets the front-step and clock-renewal gates (with the flag on, never off; a script's write, a write with the model's guards off and a re-bullet do not), the owner-step gate follows a write of next (the terminal prompt's row is exempt), a re-bullet owes the page nothing
  3  context        the write context the save gets: a bookkeeping write and a re-bullet are quiet, a write that names the mover is named, any other is plain; the writer is the sender or the item's mover
  4  lock           the item lock is held across the save and released after, also when the update refuses; the event wait's facts are read before the lock
  5  close flag      a close sets the close flag with the item as it stood, and the entry clears it afterwards, also when the update refuses
  6  refusals        a gate that refuses stops the update before anything is written; an unknown item is refused
  7  complete        the complete write makes the update with status=completed through the hook the server fills, then appends the anchors prompt (a failing prompt is told, not raised)
  8  confirm         a confirm moves the `confirmed` clock only, saves quietly under the confirm activity, publishes and appends the nag; its writer is the sender or the item's mover; its reply tells the time in the zone the server holds
  9  the helpers     the private helpers that moved with the write, called directly: the retired-input note, the hand-off line test, the stale-next mark, the hand-off list, the contact after a move, the doing note, the loose wait reason, the time-wait reading, each on a non-default input and an edge, expected values taken from main's own functions
  10 the table       the table the server builds holds every hook and looks each up when it is called (a patch of the server's name, or of the nag's owner, after the install reaches the update); the field and decision rules are model/'s, called on their modules, so a patch of the owner reaches the update; every `_late("<name>")` target of its two tables is a name of the server, and every `_late_in(<owner>, "<name>")` target a name of its owner module (the publish and the page rule's refusal are looked up there); the zone is the server's own;
                     a write with no hooks installed is refused
 11  the layers      service/update.py imports nothing from web/, and web/server.py defines none of the moved bodies (the three tools, in web/tools/, are thin wrappers)

    tests/run-suite update_write        -> exit 0 / 1"""
import ast, dataclasses, datetime, json, os, pathlib, re, sys, threading, time
from unittest.mock import patch
SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _scratch, _instance
sys.path.insert(0, STACK); sys.path.insert(0, os.path.join(STACK, "tools"))
tmp = _scratch.mkdtemp(prefix="upd3-update-write-"); T = pathlib.Path(tmp)
toml = _instance.apply(pathlib.Path(STACK, "stackshot.example.toml").read_text(encoding="utf-8"))
toml = toml.replace('session_links = "~/.local/state/salamander/fleet"', 'session_links = ""', 1); assert 'session_links = ""' in toml
for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"),
                 ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"), ("project_touch", f"{tmp}/touch"), ("rules", f"{tmp}/RULES.md")):
    toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
(T / "stackshot.toml").write_text(toml, encoding="utf-8")
(T / "home").mkdir(); (T / "store/a").mkdir(parents=True); (T / "store/g").mkdir(parents=True); (T / "store/s").mkdir(parents=True); (T / "fleet").mkdir(); (T / "state").mkdir()
os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off", HOME=str(T / "home"), STACKSHOT_FLEET_DIR=f"{tmp}/fleet"); os.environ.pop("STACKSHOT_URL", None)
fails = []; ran = []
def check(name, cond, got=None):
    ran.append(name)
    if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:1200]}" if got is not None else ""))

from fastmcp.exceptions import ToolError
from stackshot.core import store as cstore
from stackshot.service import answer as answer_svc, asks, gates, handoff as handoff_svc, mover_steps, stamp, telling, update, writes
from stackshot.service import update_hooks as update_hooks_mod
from stackshot.service import update_notes as update_notes_mod, update_waits as update_waits_mod
from stackshot.service import foryou_events as fyev
cstore.STORE = T / "store"

LOG = []                                                     # every hook and the save, in the order they were called: (name, args, kwargs)
class _Flags(dict):
    """The per-write marks the update reads (service/writes.py's `Marks`): `FLAGS.update(session_next=True)` turns one on there."""
    def update(self, **kw):
        writes.MARKS.now = dataclasses.replace(writes.marks(), **kw)
        super().update(**kw)
FLAGS = _Flags(session_next=False, reformat=False, terminal_row=False, question=False)
RET = {}                                                     # a hook's return value by name, where the default below is not what a case needs
RAISE = {}                                                   # a hook that refuses (ToolError) by name
SEEN = {}                                                    # what a hook saw when it ran (the lock, a thread's view)
BORED = {"ask_owed": "", "gate_options": None, "gate_needs": [], "gate_observers": [], "gate_after": [], "gate_said": [], "gate_state_args": ("", {}, False), "gate_brief_args": ("", False), "gate_draft_args": ("", False),
         "gate_model_args": ({}, {}), "gate_close": "", "contact_alive": True, "date_parked": False, "is_held": False, "marks_given": False, "name_on_write": None,
         "fmt": "<item>", "fmt_change": "<item>", "nag": "", "holder": "wr3-mover", "session_id": None, "model_guards_on": True, "form_notes": "", "machine_note": "", "pr_anchor_note": "", "watch_on_write": "", "release_after": "",
         "quiet": "", "main_agent": "", "page_keeper": "", "pilot_charge": ("", ""), "writer_owes": False, "pilot_relay": "", "tell_needed": "", "handoff_notify": "", "tell_owner": "",
         "tell_owner_change": "", "tell_owner_close": "", "tell_observers": "", "tell_decided": "", "tell_handback": "", "mentions_reply": "", "owner_then_default": "", "options_note": "",
         "actor_note": "", "wake_window_note": "", "wake_step_note": "", "wake_park_line": "", "render_when_words": "", "render_hold_at": "", "render_option_lines": "", "render_same_ref": False,
         "owner_want": "", "owner_state_mover": "", "owner_reached": False, "owner_quote_on": ("", "", ""), "state_apply": "", "state_end": None, "model_apply": None, "model_of": {},
         "switchover_on": False, "eff_state": "", "ho_derive": "", "ho_same": False, "hold_held_by": "", "hold_set": None, "handoffs_in": [], "session_roster": [], "scoped_anchors": [],
         "said_note": "", "parse_check": "", "parse_wake": None, "wake_at": None, "wake_event_set": None, "wait_end_sent_back": None, "store_ref": "", "step_proof_set": "",
         "step_proof_prune": "", "record_fixes": None, "front_sender": False, "contact_fronts": [], "contact_same": False, "fallback_wait_date": ("", "", ""), "date_only_wait": False,
         "basis_put": None, "basis_words": "", "cap_ok_put": None, "cap_ok_drop": None, "check_how": "", "nl_text_without": "", "finishes_own_line": False, "require_marks": None,
         "owed_mark": None, "owing_note": "", "push_noted": None, "writer_charge": "", "owner_state_mover_": "", "evwait_preread": None, "close_was_set": None, "lift_ask": "",
         "gate_repark": None, "gate_clock_renewal": None, "gate_ask_on_wait": None, "handover": "", "handoffs_in_": [], "anchor_wait_gate": None, "after_open": False, "gate_work_writer": None}
LISTY = ("gate_subject", "gate_description", "gate_goal", "gate_next", "gate_bare_urls")   # the form gates the update collects (field_gates' `*_faults`): each lists its faults
def hook(name):
    def run(*a, **k):
        LOG.append((name, a, k))
        if name in LISTY:      # a form gate the update collects (field_gates' `*_faults`): it returns its faults as a list (a goal's as one text) instead of raising
            if name in RAISE: return [RAISE[name]] if name != "gate_goal" else RAISE[name]
            return RET.get(name, [] if name != "gate_goal" else "")
        if name in RAISE: raise ToolError(RAISE[name])
        if name in RET: return RET[name]
        if name == "session_id": return a[0] if a else ""
        if name == "gate_ask": return a[0]
        if name == "gate_model_args": return ({}, {})
        if name == "name_on_write": return lambda: ""
        if name == "nl_text_without": return str(a[0].get("next") or "")           # the lines of next the write leaves, as the server reads them out of the stored next
        if name == "marks_given": return bool(a[0]) if a else False
        return BORED.get(name, "")
    return run
# the write gates are service/gates.py's, not hooks: the update calls them on that module, so this suite replaces each there (the recorder above) and puts the real ones back before it imports the server
REAL_GATES = {n: getattr(gates, n) for n in dir(gates) if n.startswith("gate_") and callable(getattr(gates, n))}
for _n in REAL_GATES: setattr(gates, _n, hook(_n))
# the field and decision rules are model/'s, not hooks either: the update calls each on its module, so this suite replaces each there with the same recorder, under the name the order lists it by
# (the owner's name without its leading underscore)
from stackshot.model import decision_gates as _dg, field_gates as _fg
MOVED = {"gate_subject": (_fg, "subject_faults"), "gate_description": (_fg, "description_faults"), "gate_goal": (_fg, "goal_fault"), "gate_next": (_fg, "next_faults"),
         "gate_bare_urls": (_fg, "bare_url_faults"), "marks_given": (_fg, "_marks_given"), "nl_text_without": (_fg, "_nl_text_without"), "require_marks": (_fg, "_require_marks"),
         "gate_one_decision": (_dg, "_gate_one_decision"), "gate_alternatives": (_dg, "_gate_alternatives"), "gate_open_question": (_dg, "_gate_open_question"),
         "gate_recommend_stance": (_dg, "_gate_recommend_stance"), "gate_mockup": (_dg, "_gate_mockup"), "gate_own_action": (_dg, "_gate_own_action"),
         "options_note": (_dg, "_options_note"), "actor_note": (_dg, "_actor_note")}
REAL_MOVED = {n: getattr(m, a) for n, (m, a) in MOVED.items()}
for _n, (_m, _a) in MOVED.items(): setattr(_m, _a, hook(_n))
# the telling is service/telling.py's, not a hook either: the update calls each notice on that module, so this suite replaces the ones it calls there with the same recorder (logged under the name the hook had)
REAL_TELLING = {n: getattr(telling, n) for n in ("front_sender", "handoff_notify", "holder", "mentions_reply", "owner_reached", "page_keeper", "pilot_charge", "pilot_relay", "push_noted", "quiet_line",
                                                 "tell_decided", "tell_handback", "tell_needed", "tell_observers", "tell_owner", "tell_owner_change", "tell_owner_close", "writer_charge")}
for _n in REAL_TELLING: setattr(telling, _n, hook("quiet" if _n == "quiet_line" else _n))
_rec_owner = telling.tell_owner
def _tell_owner_seen(*a, **k):
    SEEN["close_was_in_tell"] = getattr(telling.CLOSE_WAS, "item", None)      # what the close flag held when the mover was told
    return _rec_owner(*a, **k)
telling.tell_owner = _tell_owner_seen
# the helpers in service/ and below are no hooks either: the update calls each on its module, so `make_hooks` puts the same recorder (or a case's own stand-in) there, under the name the hook had
from stackshot.fleet import sessions_registry as _sr
from stackshot.model import holders
from stackshot.service import agent_names, agents, contacts, item_read, owner_words, wait_fixes, wait_gates, wake_event, wakes
from stackshot.waits import wait_end
BELOW = {m: (mod, "_" + m) for mod, names_ in (
    (agents, ("contact_main", "handoffs_in", "session_roster")), (asks, ("ask_owed", "gate_ask", "lift_ask", "next_put")), (contacts, ("contact_alive", "contact_fronts", "contact_same")),
    (holders, ("finishes_own_line", "is_held", "model_apply", "owner_want", "state_end")), (item_read, ("after_open", "date_parked", "model_guards_on", "model_of", "scoped_anchors", "switchover_on")),
    (mover_steps, ("eff_state", "owner_state_mover", "owner_then_default", "state_apply", "then_stands")), (owner_words, ("basis_put", "cap_ok_drop", "cap_ok_put", "owner_quote_on", "said_note")),
    (wait_fixes, ("date_only_wait", "fallback_wait_date", "hold_held_by", "hold_set", "record_fixes", "wake_park_line", "wake_step_note", "wake_window_note")),
    (wait_gates, ("anchor_wait_gate", "evwait_gate", "evwait_preread", "gate_options", "machine_note", "watch_on_write")), (agent_names, ("name_on_write",)), (_sr, ("store_ref",))) for m in names_}
BELOW.update(parse_wake=(wakes, "parse_wake"), wake_at=(wakes, "wake_at"), release_after=(wakes, "release_after"), wait_end_sent_back=(wait_end, "sent_back"), wake_event_set=(wake_event, "wake"), update=(update, "_update"))
REAL_BELOW = {n: getattr(*at) for n, at in BELOW.items()}
def make_hooks(**over):
    for n, (mod, attr) in BELOW.items():
        setattr(mod, attr, over.pop(n, REAL_BELOW[n] if n == "update" else hook(n)))
    kw = {}
    for f in dataclasses.fields(update.Hooks):
        if f.name == "zone": kw[f.name] = lambda: datetime.timezone.utc
        else: kw[f.name] = hook(f.name)
    kw.update(over)
    return update.Hooks(**kw)

STEPS = ((mover_steps, "_settle_mover_on_save"), (mover_steps, "_owner_steps_on_save"), (asks, "_ask_stamp"), (handoff_svc, "handoff_on_save"), (handoff_svc, "handoff_his_over"),
         (handoff_svc, "handoff_follow"), (stamp, "_phase_stamp"), (telling, "handback_drop"), (answer_svc, "_answer_ack"))
REAL_STEPS = [(_m, _n, getattr(_m, _n)) for _m, _n in STEPS]
for _m, _n in STEPS: setattr(_m, _n, lambda *a, **k: None)
writes.install(writes.Steps(search_touch=lambda gid: None))
fyev._foryou_on_save = fyev._landed_on_save = lambda *a, **k: None      # the For you and Landed lists are service/foryou_events.py's: a save calls them there, so the stubs are set there
real_save = writes.save
def save(gid, item, **kw):
    LOG.append(("save", (gid,), dict(kw, subject=item.get("subject"), description=item.get("description"))))
    SEEN["lock_in_save"] = writes.ITEM_LOCK._is_owned()
    return real_save(gid, item, **kw)
writes.save = save

OWNER = "wr3-session"
MOVER = "wr3-mover"
def put(n, status="open", letter="a", **meta):
    """An item file as a write leaves it: open, with a goal, the creator and one step of the mover's."""
    now = time.time() - 3600
    it = {"id": str(n), "subject": "[home] an item", "description": "- Goal: Done when it is done\n- A second bullet", "status": status, "created": now, "updated": now, "state_updated": now, "confirmed": now,
          "metadata": {"owner": OWNER, "project": "projects/alpha", "next": f"{MOVER}: begin", "mover": MOVER, "goal": "Done when it is done", **meta}, "history": []}
    (T / "store" / letter / f"{n}.json").write_text(json.dumps(it), encoding="utf-8")
    return f"{letter}{n}"
def rd(gid): return json.loads((T / "store" / gid[0] / f"{gid[1:]}.json").read_text(encoding="utf-8"))
def names(skip=()):
    return [n for n, _a, _k in LOG if n not in skip]
def called(name): return [(a, k) for n, a, k in LOG if n == name]
FLAG_READS = tuple(FLAGS)
def upd(gid, **kw):
    LOG.clear()
    return update.update_item(gid, **kw)

update.install(make_hooks())

# ---------------------------------------------------------------- 1. order
g1 = put(1)
out = upd(g1, subject="[home] a renamed item", sender=OWNER)
n1 = names(skip=FLAG_READS)
check("1 a plain update returns the item as the formatter showed it, under the reply's first line", out.startswith("updated ") and "<item>" in out, out)
check("1 the event wait's facts are read first, before anything else is called", n1[0] == "evwait_preread", n1[:3])
check("1 the save comes before the publish and the publish before the end of the write", "save" in n1 and "publish" in n1 and n1.index("save") < n1.index("publish"), n1)
check("1 the model's arguments are gated before the item is written", n1.index("gate_model_args") < n1.index("save") and n1.index("gate_state_args") < n1.index("save"), n1)
check("1 the item is on disk with the new subject, and the save names the sender as the writer", rd(g1)["subject"] == "[home] a renamed item" and called("save")[0][1]["writer"] == OWNER, (rd(g1)["subject"], called("save")))
check("1 the nag is asked for, for the writer, once the item is saved", "nag" in n1 and n1.index("save") < n1.index("nag"), n1)
RET["nag"] = "\n[nag] owed"
out_n = upd(g1, subject="[home] a renamed item again", sender=OWNER)
check("1 …and the nag the hook gives is the end of the reply", out_n.endswith("\n[nag] owed"), out_n[-80:])
RET.pop("nag")
# a write while its writer has a page owed is never refused or held: the hook's line is read for a state change and ends the reply, before the nag
RET["owing_note"] = "\nThis write went through. Still owed by you: projects/gamma (since s9, 4 h ago); it stays owed until the page's Current state is edited."; RET["nag"] = "\n[nag] owed"
STEP_1 = f"{MOVER}: a step for the owing check"
g1o = put(150)
out_o = upd(g1o, next=STEP_1, sender=OWNER); n_o = names()
check("1 a state change while a page is owed goes through: nothing is raised, the item is saved and published", "save" in n_o and "publish" in n_o and out_o.startswith("updated "), n_o)
check("1 …and its reply carries the line that the page is still owed, before the nag, asked for the writer", out_o.endswith(RET["owing_note"] + "\n[nag] owed") and called("owing_note")[-1][0] == (OWNER,), (out_o[-200:], called("owing_note")))
g1p = put(151)
out_p = upd(g1p, subject="[home] a filing change only", sender=OWNER)
check("1 …a filing change (no state change) gets no such line", "This write went through" not in out_p and not called("owing_note"), (out_p[-200:], called("owing_note")))
RET["owing_note"] = ""; RET.pop("nag")
g1b = put(2)
LOG.clear()
try: update.update_item(g1b, description="- Goal: Done when it is done\n- Another bullet", sender=OWNER); desc_ok = True
except Exception as e: desc_ok = repr(e)
check("1 a description write goes through the description path, with the state change counted", desc_ok is True and rd(g1b)["description"].endswith("Another bullet"), desc_ok)

# ---------------------------------------------------------------- 2. flags
g2 = put(3)
def judged(session, n, *, put_kw=None, **kw):
    """The gates a write meets, with the session flag at `session`: the names called and the item written."""
    FLAGS.update(session_next=session); g = put(n, **(put_kw or {}))
    try: upd(g, **kw)
    finally: FLAGS.update(session_next=False)
    return names(), g
STEP = f"{MOVER}: a new second step"
on, g2n = judged(True, 31, next=STEP, sender=OWNER)
fs = called("gate_front_step")
check("2 a session's write of next reaches the front-step gate once, with the item, the steps it leaves and the sender", len(fs) == 1 and fs[0][0][0] == g2n and isinstance(fs[0][0][3], list) and fs[0][0][3] and fs[0][0][4] == OWNER, fs)
check("2 …and the clock-renewal gate and the owner-step gate", "gate_clock_renewal" in on and "gate_owner_step" in on, [n for n in on if n.startswith("gate")])
off, _g = judged(False, 32, next=STEP, sender=OWNER)
check("2 the same write that is no session's runs neither the front-step gate nor the clock-renewal gate (both are a session's checks)", "gate_front_step" not in off and "gate_clock_renewal" not in off, [n for n in off if n.startswith("gate")])
check("2 …but the owner-step gate follows the write of next, a session's or not", "gate_owner_step" in off, [n for n in off if n.startswith("gate")])
desc_on, _g = judged(True, 33, description="- Goal: Done when it is done\n- Changed by a session", sender=OWNER)
check("2 a session's write that leaves next alone reaches no front-step gate (no checklist is written) and no owner-step gate (nothing it reads changed)", "gate_front_step" not in desc_on and "gate_owner_step" not in desc_on, [n for n in desc_on if n.startswith("gate")])
check("2 …and the flag (service/writes.py's) is off again after the write", writes.session_next() is False, writes.marks())
scr_on, _g = judged(True, 34, next=STEP, sender="a script on a box")
check("2 a script's write is no write of a session even with the flag on: no front-step gate", "gate_front_step" not in scr_on, [n for n in scr_on if n.startswith("gate")])
RET["model_guards_on"] = False
nog, _g = judged(True, 35, next=STEP, sender=OWNER)
RET.pop("model_guards_on")
check("2 with the model's guards off a session's write meets neither the front-step gate nor the clock-renewal gate", "gate_front_step" not in nog and "gate_clock_renewal" not in nog, [n for n in nog if n.startswith("gate")])
FLAGS.update(terminal_row=True)
trm, _g = judged(False, 36, next=STEP, sender=OWNER)
FLAGS.update(terminal_row=False)
check("2 the terminal prompt's repair write is exempt from the owner-step gate", "gate_owner_step" not in trm, [n for n in trm if n.startswith("gate")])
FLAGS.update(reformat=True)
ref_on, _g = judged(True, 37, next=STEP, sender=OWNER)
FLAGS.update(reformat=False)
check("2 a re-bullet is exempt from the front-step gate and the clock-renewal gate", "gate_front_step" not in ref_on and "gate_clock_renewal" not in ref_on, [n for n in ref_on if n.startswith("gate")])
FLAGS.update(session_next=False)
upd(g2, description="- Goal: Done when it is done\n- Changed by a script", sender=OWNER)
check("2 a description write that is no session's runs none of the session-only gates", "gate_front_step" not in names() and "gate_clock_renewal" not in names(), [n for n in names() if n.startswith("gate")])
FLAGS.update(reformat=True)
upd(g2, description="- Goal: Done when it is done\n- Changed by a script", sender=OWNER)
check("2 a re-bullet of the description is saved as a filing edit when the flag (service/writes.py's) is on", called("save")[0][1].get("ctx") is writes.QUIET, called("save")[0][1])
FLAGS.update(reformat=False)
g2r = put(13)
RET["pilot_charge"] = ("stew-session", "name")
upd(g2r, description="- Goal: Done when it is done\n- A real change of the description", sender=OWNER)
check("2 a real change of the description owes the page: the keeper is asked who is charged", called("pilot_charge") and rd(g2r)["state_updated"] > time.time() - 60, names())
FLAGS.update(reformat=True)
g2s = put(14); was_su = rd(g2s)["state_updated"]
upd(g2s, description="- Goal: Done when it is done\n- Only re-bulleted", sender=OWNER)
check("2 …and a re-bullet owes none and leaves the state clock where it was (a re-bullet changes the form of the text, never what it says)", not called("pilot_charge") and rd(g2s)["state_updated"] == was_su, (names(), rd(g2s)["state_updated"], was_su))
RET.pop("pilot_charge")
FLAGS.update(reformat=False)
FLAGS.update(terminal_row=True)
FLAGS.update(session_next=False)
g2b = put(4)
upd(g2b, description="- Goal: Done when it is done\n- A terminal prompt's row", sender=OWNER)
n2b = names()
check("2 the terminal prompt's row owes the page nothing: no debt is marked and no keeper is told", "owed_mark" not in n2b and "pilot_relay" not in n2b, n2b)
FLAGS.update(terminal_row=False)
g2c = put(5)
RET["pilot_charge"] = ("stew-session", "name")
upd(g2c, description="- Goal: Done when it is done\n- A write of a session", sender=OWNER)
check("2 …and without the flag the same write charges the page", "owed_mark" in names() or "writer_charge" in names() or "pilot_relay" in names(), names())
RET.pop("pilot_charge")

def marked():
    """The script and re-bullet flags that are on."""
    return [n for n in ("question", "terminal_row", "reformat") if getattr(writes, n)()]
for manager, want in (("script_write", ["question", "terminal_row"]), ("question_write", ["question"]), ("row_write", ["terminal_row"]), ("reformat_write", ["reformat"])):
    seen = []
    try:
        with getattr(writes, manager)():
            seen.append(marked())
            with getattr(writes, manager)(): pass
            seen.append(marked())      # a write inside a write leaves the outer one's flags on
            raise ToolError("Refused: x")
    except ToolError: pass
    check(f"2 {manager} turns on its flags alone, keeps them through a nested block and puts them back on a refusal", seen == [want, want] and marked() == [], (seen, marked()))

def all_marked():
    """Every mark a route can set, as the readers see it: the six readers and the key guard, which lets only the key enrollment's write through."""
    on = [n for n in ("session_next", "terminal_row", "question", "cold_ask", "close_tool", "reformat") if getattr(writes, n)()]
    with patch.object(writes._key_card, "asks_about", lambda item: True):
        try: writes.key_item_guard("a1", {})
        except ToolError: return on
    return on + ["key_item"]
MANAGERS = {"session_write": ["session_next"], "script_write": ["terminal_row", "question"], "question_write": ["question"], "row_write": ["terminal_row"],
            "cold_write": ["cold_ask"], "close_write": ["close_tool"], "reformat_write": ["reformat"], "key_write": ["key_item"]}
wrong = []
for outer, a in MANAGERS.items():
    for inner, b in MANAGERS.items():
        with getattr(writes, outer)():
            try:
                with getattr(writes, inner)():
                    both = all_marked()
                    other = []
                    t = threading.Thread(target=lambda out=other: out.append(all_marked())); t.start(); t.join()
                    raise ToolError("Refused: x")
            except ToolError: pass
            after = all_marked()
        if sorted(both) != sorted({*a, *b}) or other != [[]] or sorted(after) != sorted(a) or all_marked() != []: wrong.append((outer, inner, both, other, after, all_marked()))
check("2 every manager inside every other adds its marks, keeps the outer ones after a refusal, leaves nothing on and shows another thread nothing", not wrong, wrong[:3])

# ---------------------------------------------------------------- 2b. the notes about a saved write
# Which notes a saved write's reply carries and in what order. Each name is patched where either layout reads it (update's own name and the module that defines it).
from stackshot.service import anchor_offers as offers_mod, cue_note as cue_mod
from stackshot.model import field_gates as fg_mod
def both(mod, name, fn):
    return [(m, name, getattr(m, name), setattr(m, name, fn)) for m in (update, mod) if hasattr(m, name)]
kept = both(update_waits_mod, "_stale_wait_notes", lambda *a: "<stale>") + both(update_notes_mod, "_dropped_lines_note", lambda *a: "<dropped>") + both(update_notes_mod, "_goal_moved_note", lambda *a: "<goal>")
for mod, name, mark in ((cue_mod, "note", "<cue>"), (offers_mod, "item_line", "<offer>"), (fg_mod, "subject_form_note", "<title>"), (fg_mod, "language_note", "<language>")):
    kept.append((mod, name, getattr(mod, name), setattr(mod, name, lambda *a, _m=mark, **k: _m)))
RET.update(machine_note="<machine>", pr_anchor_note="<pr>")
g12 = put(160)
def marks_of(session):
    FLAGS.update(session_next=session)
    try: return re.findall(r"<(?!item>)\w+>", upd(g12, description=f"- Goal: Done when it is done\n- Written {session}", sender=OWNER))
    finally: FLAGS.update(session_next=False)
try:
    seen12 = marks_of(True)
    check("2b a session's description write is told every note about what it saved, in this order", seen12 == ["<stale>", "<cue>", "<dropped>", "<goal>", "<title>", "<language>", "<machine>", "<pr>", "<offer>"], seen12)
    check("2b …and the pull-request anchor is looked for before the machine note and the offer", [n for n in names() if n in ("pr_anchor_note", "machine_note")] == ["pr_anchor_note", "machine_note"], names())
    seen12 = marks_of(False)
    check("2b a write that is no session's gets no goal, title or language note", seen12 == ["<stale>", "<cue>", "<dropped>", "<machine>", "<pr>", "<offer>"], seen12)
finally:
    for mod, name, was, _ in kept: setattr(mod, name, was)
    RET.pop("machine_note"); RET.pop("pr_anchor_note")

# ---------------------------------------------------------------- 3. context
g3 = put(6)
upd(g3, description="- Goal: Done when it is done\n- Plain", sender=OWNER)
check("3 a write of the description is a plain write (the mover is flipped by the server's rules)", called("save")[0][1]["ctx"] is writes.PLAIN, called("save"))
upd(g3, subject="[home] a bookkeeping rename", sender=OWNER)
check("3 a write that only files (a rename) is quiet: no mover is settled for it", called("save")[0][1]["ctx"] is writes.QUIET, called("save"))
upd(g3, priority="p2", sender=OWNER)
check("3 …so is a priority alone", called("save")[0][1]["ctx"] is writes.QUIET, called("save"))
FLAGS.update(reformat=True)
upd(g3, description="- Goal: Done when it is done\n- Plain", sender=OWNER)
check("3 a re-bullet is quiet as well", called("save")[0][1]["ctx"] is writes.QUIET, called("save"))
FLAGS.update(reformat=False)
RET["gate_model_args"] = ({"mover": MOVER}, {})
upd(g3, mover=MOVER, description="- Goal: Done when it is done\n- Named", sender=OWNER)
check("3 a write that names the mover and does other work leaves the mover alone: the named context", called("save")[0][1]["ctx"] is writes.NAMED, called("save"))
RET.pop("gate_model_args")
upd(g3, description="- Goal: Done when it is done\n- Plain again")
check("3 a write with no sender is written by the item's mover (the holder hook), by rule", called("save")[0][1]["writer"] == MOVER and called("holder"), called("save"))

# ---------------------------------------------------------------- 4. lock
g4 = put(7)
SEEN.clear()
upd(g4, subject="[home] under the lock", sender=OWNER)
check("4 the save runs under the item lock", SEEN.get("lock_in_save") is True, SEEN)
free = []
t = threading.Thread(target=lambda: free.append(writes.ITEM_LOCK.acquire(blocking=False) and (writes.ITEM_LOCK.release() or True))); t.start(); t.join()
check("4 …and the lock is released when the write returns", free == [True], free)
def pre(kind, event):
    LOG.append(("evwait_preread", (kind, event), {}))
    SEEN["lock_in_preread"] = writes.ITEM_LOCK._is_owned()
update.install(make_hooks(evwait_preread=pre))
SEEN.clear()
upd(g4, subject="[home] an event wait", sender=OWNER, wait_kind="event", wait_event="pr_merged o/r#12")
check("4 an event wait's facts are read before the lock is taken, with the kind and the event the call passes", SEEN.get("lock_in_preread") is False and called("evwait_preread")[0][0] == ("event", "pr_merged o/r#12"), (SEEN, called("evwait_preread")))
update.install(make_hooks())
RAISE["gate_subject"] = "Refused: gate_subject"; RAISE["gate_model_args"] = "Refused: gate_model_args"
try: upd(g4, subject="[home] refused", sender=OWNER); refused = None
except ToolError as e: refused = str(e)
RAISE.pop("gate_subject"); RAISE.pop("gate_model_args")
free2 = []
t = threading.Thread(target=lambda: free2.append(writes.ITEM_LOCK.acquire(blocking=False) and (writes.ITEM_LOCK.release() or True))); t.start(); t.join()
check("4 an update that refuses leaves the lock free", refused is not None and free2 == [True], (refused, free2))

# ---------------------------------------------------------------- 5. close flag
g5 = put(8)
RET["gate_close"] = ""
SETS = []
update.install(make_hooks())
telling.CLOSE_WAS.item = None
try: upd(g5, status="completed", outcome="done", reason="it is done", outcome_text="- done", sender=OWNER); closed = True
except ToolError as e: closed = str(e)
sets = [SEEN.get("close_was_in_tell"), getattr(telling.CLOSE_WAS, "item", 1)]
check("5 a close hands the item as it stood to the close flag (service/telling.py's) while the mover is told, and the entry clears it after the write", closed is True and isinstance(sets[0], dict) and sets[0].get("status") == "open" and sets[1] is None, (closed, sets))
check("5 the item is closed on disk", rd(g5)["status"] == "completed", rd(g5).get("status"))
g5b = put(9)
SETS.clear(); LOG.clear()
RAISE["gate_subject"] = "Refused: x"
try: update.update_item(g5b, subject="[home] x", sender=OWNER)
except ToolError: pass
RAISE.pop("gate_subject")
check("5 an update that refuses clears the flag too", getattr(telling.CLOSE_WAS, "item", 1) is None, getattr(telling.CLOSE_WAS, "item", 1))
update.install(make_hooks())

# ---------------------------------------------------------------- 6. refusals
g6 = put(10)
before = rd(g6)
for hook_name in ("gate_subject", "gate_description", "gate_next", "gate_model_args", "gate_state_args", "gate_ask"):
    RAISE[hook_name] = f"Refused: {hook_name}"
    LOG.clear()
    try:
        update.update_item(g6, subject="[home] a refusal", description="- Goal: Done when it is done\n- other", next=f"{MOVER}: other", ask="why", sender=OWNER); out = None
    except ToolError as e: out = str(e)
    RAISE.pop(hook_name)
    check(f"6 a refusal by {hook_name} reaches the caller as it is", out == f"Refused: {hook_name}", out)
    check(f"6 …and writes nothing", rd(g6) == before and "save" not in names(), names())
try: upd("a99999", subject="[home] nothing", sender=OWNER); unknown = None
except ToolError as e: unknown = str(e)
check("6 an item that does not exist is refused, and nothing is saved", unknown is not None and "save" not in names(), (unknown, names()))
RAISE["gate_close"] = "Refused: gate_close"
try: upd(g6, status="completed", outcome="done", reason="r", outcome_text="- x", sender=OWNER); noclose = None
except ToolError as e: noclose = str(e)
RAISE.pop("gate_close")
check("6 a close the close gate refuses leaves the item open and unsaved", noclose == "Refused: gate_close" and rd(g6) == before and "save" not in names(), (noclose, names()))

# ---------------------------------------------------------------- 7. complete
g7 = put(11)
ANCH = []
UPDATES = []
def fake_update(item_id, **kw):
    UPDATES.append((item_id, kw)); LOG.append(("update", (item_id,), kw))
    stored = rd(item_id); stored["status"] = "completed"          # what the real update does to the item: the close is on disk when the hook returns
    (T / "store" / item_id[0] / f"{item_id[1:]}.json").write_text(json.dumps(stored), encoding="utf-8")
    return "updated by the hook.\n"
update.install(make_hooks(update=fake_update))
LOG.clear()
out_c = update.complete_item(g7, outcome="done", reason="it is done", description="", superseded_by="", sender=OWNER, said=None, outcome_text="- done")
check("7 the complete makes the update through the hook, with status=completed and the fields it was given, the description empty", UPDATES and UPDATES[0][0] == g7 and UPDATES[0][1].get("status") == "completed" and UPDATES[0][1].get("outcome") == "done" and UPDATES[0][1].get("reason") == "it is done"
      and UPDATES[0][1].get("outcome_text") == "- done" and UPDATES[0][1].get("sender") == OWNER and UPDATES[0][1].get("description") == "", UPDATES)
check("7 …the close is on disk when the hook returns, and the reply is the update's own (the anchors a close ends are told by the update itself, anchor_sweep.on_close)", rd(g7)["status"] == "completed" and out_c == "updated by the hook.\n", (rd(g7).get("status"), out_c))
UPDATES.clear()
update.complete_item(g7, sender=OWNER)
check("7 a complete from a pane with an older tool list (no fields) still makes the update, so its refusal says what is missing", UPDATES and UPDATES[0][1].get("outcome") == "" and UPDATES[0][1].get("status") == "completed", UPDATES)
try: update.complete_item("a99999", sender=OWNER); nf = None
except ToolError as e: nf = str(e)
check("7 a complete of an item that does not exist is refused before the update is made", nf is not None and not UPDATES[1:], (nf, UPDATES))
update.install(make_hooks())

# ---------------------------------------------------------------- 8. confirm
g8 = put(12)
was = rd(g8)
t_c = time.time()
LOG.clear()
out_f = update.confirm_item(g8, OWNER)
it8 = rd(g8)
sv8 = called("save")
check("8 a confirm moves the confirmed clock and no other clock", it8["confirmed"] >= t_c - 1 and it8["updated"] == was["updated"] and it8["state_updated"] == was["state_updated"], (it8, was))
check("8 it saves quietly under the confirm activity, written by the sender", len(sv8) == 1 and sv8[0][1]["ctx"] is writes.QUIET and sv8[0][1]["activity"] == update._activity.CONFIRM and sv8[0][1]["writer"] == OWNER, sv8)
check("8 it publishes after the save, and the reply says the item is confirmed, with the formatter's text and the nag", "publish" in names() and "save" in names() and names().index("save") < names().index("publish") and out_f.startswith("confirmed ") and "<item>" in out_f, (names(), out_f))
LOG.clear()
update.confirm_item(g8)
check("8 a confirm with no sender is written by the item's mover (the holder hook)", called("save")[0][1]["writer"] == MOVER and called("holder"), called("save"))
RET["nag"] = "\n[nag] x"
check("8 the nag is asked for the sender", update.confirm_item(g8, OWNER).endswith("\n[nag] x") and called("nag")[-1][0] == (OWNER,), called("nag"))
RET.pop("nag")
try: update.confirm_item("a99999", OWNER); nf2 = None
except ToolError as e: nf2 = str(e)
check("8 a confirm of an item that does not exist is refused", nf2 is not None, nf2)
KST = datetime.timezone(datetime.timedelta(hours=9))
update.install(make_hooks(zone=lambda: KST, render_when_words=lambda d: d.isoformat(timespec="minutes")))
out_z = update.confirm_item(g8, OWNER)
want_z = datetime.datetime.fromtimestamp(rd(g8)["confirmed"], KST).isoformat(timespec="minutes")
check("8 the reply says when it was confirmed in the zone the zone hook gives (the board's zone as the server holds it, never the config's zone read again)", want_z.endswith("+09:00") and out_z.startswith(f"confirmed {update._gh.shown(g8)} at {want_z}.\n"), out_z[:120])
update.install(make_hooks())
g8g = put(12, letter="g")
check("8 a bare number is read as the item's number (board#N)", update.confirm_item("12", OWNER).startswith("confirmed ") and rd(g8g)["confirmed"] > was["confirmed"], None)

# ---------------------------------------------------------------- 9. the helpers that moved with the write
check("9 the retired-input note is said for expected_by or expected_reason and for nothing else", update._retired_note("", None) == "" and update._retired_note("2030-01-01") == update_notes_mod.RETIRED_NOTE and update._retired_note("", "why") == update_notes_mod.RETIRED_NOTE, None)
check("9 …and teaches the park form with the condition: until with wait_kind time and wait_basis, a park of the cap's days or less needing his recorded words (a bare until with wait_reason there)", 'update(until="YYYY-MM-DD", wait_kind="time", wait_basis=' in update_notes_mod.RETIRED_NOTE and "needs his recorded words: there set a bare until with wait_reason" in update_notes_mod.RETIRED_NOTE, update_notes_mod.RETIRED_NOTE)
check("9 a write is bookkeeping when every argument it passes files the item", {"project", "subject", "priority"} <= update._FILING_ONLY and "description" not in update._FILING_ONLY and "next" not in update._FILING_ONLY, sorted(update._FILING_ONLY))
update.install(make_hooks(handoffs_in=lambda text, roster: [l.split(":", 1)[0] for l in text.splitlines() if ":" in l], session_roster=lambda: []))
check("9 a line of next that starts with the session's name is a hand-off line, any other is not", update_notes_mod._next_names_session(f"{MOVER}: begin", MOVER) and not update_notes_mod._next_names_session(f"{MOVER}: begin", "other") and not update_notes_mod._next_names_session("", MOVER), None)
update.install(make_hooks())
check("9 an item waiting on nothing has no wait notes", update_waits_mod._stale_wait_notes({"metadata": {}}, {"metadata": {}}) == "", update_waits_mod._stale_wait_notes({"metadata": {}}, {"metadata": {}}))

# ---------------------------------------------------------------- 10. the table the server builds
update.install(None)
try: update.update_item(g1, subject="[home] x"); bare = None
except RuntimeError as e: bare = str(e)
except Exception as e: bare = f"not the install's refusal: {e!r}"
check("10 an update with no hooks installed is refused, naming the install", bare is not None and "no hooks installed" in bare, bare)
try: update.confirm_item(g1, OWNER); bare2 = None
except RuntimeError as e: bare2 = str(e)
check("10 …a confirm too", bare2 is not None and "no hooks installed" in bare2, bare2)
try: update.Hooks(**{f.name: None for f in dataclasses.fields(update.Hooks)[:-1]}); short = None
except TypeError as e: short = str(e)
check("10 a hook table with a hook missing cannot be built", short is not None, short)
for _n, _f in REAL_GATES.items(): setattr(gates, _n, _f)      # the real write gates back, as the server imports them
for _n, _f in REAL_MOVED.items(): setattr(MOVED[_n][0], MOVED[_n][1], _f)      # and the real field and decision rules
for _m, _n, _f in REAL_STEPS: setattr(_m, _n, _f)      # and the real steps of a save
for _n, _f in REAL_TELLING.items(): setattr(telling, _n, _f)      # and the real notices
for _n, _f in REAL_BELOW.items(): setattr(*BELOW[_n], _f)      # and the real helpers below web/
from stackshot.web import server, page_debts
from stackshot.model import model as _model
from stackshot.web.tools import text as _wt_text
tbl = update._hooks()
check("10 no write gate is a hook of the update: the update calls each on service/gates.py, where a suite patches it", not ({f.name for f in dataclasses.fields(update.Hooks)} & set(REAL_GATES)) and len(REAL_GATES) >= 25, sorted(REAL_GATES))
srv_tree = ast.parse(pathlib.Path(STACK, "stackshot/web/wiring.py").read_text(encoding="utf-8"))      # the tables are web/wiring.py's; their late lookups are made on the server module
LATE = {}                                                    # the names the server's two tables look up late: table -> [name, ...]
for node in ast.walk(srv_tree):
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == "Hooks" and isinstance(node.func.value, ast.Name) and node.func.value.id in ("_create_svc", "_update_svc"):
        LATE[node.func.value.id] = [(None, c.args[0].value) for c in ast.walk(node) if isinstance(c, ast.Call) and isinstance(c.func, ast.Name) and c.func.id == "_late" and c.args and isinstance(c.args[0], ast.Constant)] \
            + [(c.args[0].id, c.args[1].value) for c in ast.walk(node) if isinstance(c, ast.Call) and isinstance(c.func, ast.Name) and c.func.id == "_late_in" and len(c.args) == 2 and isinstance(c.args[0], ast.Name) and isinstance(c.args[1], ast.Constant)]
OWNERS = {"_pubmod": "stackshot.web.publish", "_pdebts": "stackshot.web.page_debts", "_rmod": "stackshot.web.render", "_update_svc": "stackshot.service.update", "_item_read": "stackshot.service.item_read", "_agents": "stackshot.service.agents", "_contacts": "stackshot.service.contacts", "_pane_recovery": "stackshot.service.pane_recovery", "_holders": "stackshot.model.holders", "_sr": "stackshot.fleet.sessions_registry", "_mover_steps": "stackshot.service.mover_steps", "_owner_words": "stackshot.service.owner_words", "_agent_names": "stackshot.service.agent_names", "_asks": "stackshot.service.asks", "_wait_gates": "stackshot.service.wait_gates", "_handover": "stackshot.service.answer_handover", "_wait_end": "stackshot.waits.wait_end", "_wait_fixes": "stackshot.service.wait_fixes", "_tool_notes": "stackshot.web.tools.notes", "_tool_get": "stackshot.web.tools.get", "_tool_anchors": "stackshot.web.tools.anchors", "_client_reads": "stackshot.service.client_reads"}      # the owner modules the server's `_late_in` lookups name, as the server imports them
missing = {t: [(a, n) for a, n in names_ if not hasattr(server if a is None else sys.modules[OWNERS[a]], n)] for t, names_ in LATE.items()}
check("10 every name the server's create table and update table look up late (`_late(\"<name>\")`, or `_late_in(<owner>, \"<name>\")` on the owner module) is an attribute of the server module or of its owner (a renamed gate would otherwise fail only when a write reaches it)",
      set(LATE) == {"_create_svc", "_update_svc"} and len(LATE.get("_create_svc", ())) >= 8 and len(LATE.get("_update_svc", ())) >= 8 and not any(missing.values()) and all(a is None or a in OWNERS for v in LATE.values() for a, _n in v),
      ({t: len(v) for t, v in LATE.items()}, missing))
# the helpers that moved with the write, called directly on inputs where each differs from its default and on an edge, through the table the server builds. The expected values are what main's own version of each
# function returned for the same input (server.py before the move, run on a scratch config); a roster, the contact lookups and the wait-basis gate are the server's names replaced for a case, the way a suite does.
H = update
from fastmcp.exceptions import ToolError
import contextlib
Q = "?"
ROSTER = {"alpha-main", "beta-builder", "gamma-engineer"}

from stackshot.service import agents as _agents, contacts as _contacts
_ROSTER_OWNERS = {"_session_roster": _agents, "_contact_main": _agents, "_contact_fronts": _contacts, "_contact_alive": _contacts, "_contact_same": _contacts}      # the names that left the server: their owner modules
@contextlib.contextmanager
def patched(**kv):
    """The server's own names (and the owner modules' of the roster and contact readers) replaced for a case (the service looks each one up when it is called), put back after."""
    owner = lambda k: _ROSTER_OWNERS[k]
    old = {k: getattr(owner(k), k) for k in kv}
    for k, v in kv.items(): setattr(owner(k), k, v)
    try: yield
    finally:
        for k, v in old.items(): setattr(owner(k), k, v)

def stale(was, new, writer, naming=(), passed=False, old_mark=None):
    meta = dict(new)
    if old_mark is not None: meta["next_stale"] = old_mark
    with patched(_session_roster=lambda: ROSTER):
        H._mark_next_stale({"status": "open", "metadata": was}, {"status": "open", "metadata": new}, meta, writer, list(naming), passed)
    mark = meta.get("next_stale")
    return None if mark is None else {**mark, "at": type(mark["at"]).__name__}

BASE = {"mover": "alpha-main", "next": "alpha-main: begin"}
def handoff(was, meta, next_, writer):
    with patched(_session_roster=lambda: ROSTER):
        return H._handoff_to(was, meta, next_, writer)

def contact(meta, project, fronts=(), main="", alive=True):
    with patched(_contact_fronts=lambda p: list(fronts) if p == project else [], _contact_main=lambda p: main if p == project else "", _contact_alive=lambda c: alive,
                 _contact_same=lambda a, b: bool(a) and a == b):
        return H._contact_after_move(meta, project)

LOGS = "alpha-main: collect the logs until 2099-03-02, then review"
LIVE = {"mover": "alpha-main", "next": "alpha-main: begin", "state": "doing"}
GATED = []                                                   # what the basis gate was asked: (basis, wake)
def _pass(item, basis, wake, held=False): GATED.append((basis, wake))
def _refuse(item, basis, wake, held=False): raise ToolError("Refused: the basis gate says no")
def loose(base, new, next_after="", description="", wake_in="", gate=_pass):
    """The item as it stood (`base`) and the metadata the write leaves (`base` + `new`); the basis gate (its own 365-day reach moves with the clock) is a stub that passes or refuses."""
    GATED.clear()
    real_basis = gates.gate_wait_basis
    gates.gate_wait_basis = gate                           # a gate is replaced on its owner, service/gates.py
    try:
        got = H._fix_loose_reason({"status": "open", "metadata": dict(base)}, {**base, **new}, next_after, description, wake_in)
    finally:
        gates.gate_wait_basis = real_basis
    return got, list(GATED)

CASES = [
    ("stale: a wake moved by a session that is neither the mover nor named by next marks next", lambda: stale(BASE, {**BASE, "wake": "2099-03-02"}, "beta-builder"), {'by': 'beta-builder', 'fields': ['wake'], 'at': 'float'}),
    ("stale: the fields add to the mark already there", lambda: stale(BASE, {**BASE, "wake": "2099-03-02"}, "beta-builder", old_mark={"by": "x", "fields": ["needs"], "at": 1.0}), {'by': 'beta-builder', 'fields': ['needs', 'wake'], 'at': 'float'}),
    ("stale: the mover's own write marks nothing", lambda: stale(BASE, {**BASE, "wake": "2099-03-02"}, "alpha-main"), None),
    ("stale: a writer the stored next names marks nothing", lambda: stale({**BASE, "next": "beta-builder: review"}, {**BASE, "next": "beta-builder: review", "wake": "2099-03-02"}, "beta-builder"), None),
    ("stale: a write that passes next clears the mark", lambda: stale(BASE, {**BASE, "wake": "2099-03-02"}, "beta-builder", passed=True, old_mark={"by": "x", "fields": ["wake"], "at": 1.0}), None),
    ("stale: nothing it watches changed", lambda: stale(BASE, {**BASE}, "beta-builder"), None),
    ("stale: needs added by the writer", lambda: stale(BASE, {**BASE, "needs": ["decision"]}, "beta-builder"), {'by': 'beta-builder', 'fields': ['needs'], 'at': 'float'}),
    ("stale: needs the server itself named are no change", lambda: stale(BASE, {**BASE, "needs": ["gamma-engineer"]}, "beta-builder", naming=["gamma-engineer"]), None),
    ("stale: a hold set", lambda: stale(BASE, {**BASE, "hold": True}, "beta-builder"), {'by': 'beta-builder', 'fields': ['hold'], 'at': 'float'}),
    ("handoff: the sessions the new next names, sorted, never the mover or the writer", lambda: handoff(BASE, BASE, "alpha-main: begin\ngamma-engineer: review it\nbeta-builder: build it", "delta"), ['beta-builder', 'gamma-engineer']),
    ("handoff: the writer is left out", lambda: handoff(BASE, BASE, "gamma-engineer: review it\nbeta-builder: build it", "beta-builder"), ['gamma-engineer']),
    ("handoff: a session the stored next already named is left out", lambda: handoff({**BASE, "next": "beta-builder: earlier"}, BASE, "beta-builder: again\ngamma-engineer: review", "delta"), ['gamma-engineer']),
    ("handoff: a session already in needs is left out", lambda: handoff({**BASE, "needs": ["gamma-engineer"]}, {**BASE, "needs": ["gamma-engineer"]}, "gamma-engineer: review\nbeta-builder: build", "delta"), ['beta-builder']),
    ("handoff: an empty next hands nothing", lambda: handoff(BASE, BASE, "  ", "delta"), []),
    ("handoff: a name that is no session on the roster is no hand-off", lambda: handoff(BASE, BASE, "stranger: do it", "delta"), []),
    ("contact: a stored contact that is a front agent of the new project stays", lambda: contact({"contact": "alpha-main", "owner": "o"}, "projects/new", fronts=["alpha-main"], main="new-main"), 'alpha-main'),
    ("contact: the creator, while it is a front agent, stays the contact", lambda: contact({"contact": "ops-creator", "owner": "ops-creator"}, "projects/new", main="new-main"), 'ops-creator'),
    ("contact: the creator that is no longer alive gives way to the new project's -main", lambda: contact({"contact": "ops-creator", "owner": "ops-creator"}, "projects/new", main="new-main", alive=False), 'new-main'),
    ("contact: neither -> the new project's -main agent", lambda: contact({"contact": "stale-one", "owner": "o"}, "projects/new", main="new-main"), 'new-main'),
    ("contact: no -main either -> empty", lambda: contact({}, "projects/new"), ''),
    ("doing note: a doing item whose next reads as a wait", lambda: H._doing_wait_note({"state": "doing"}, "alpha-main: wait until 2099-03-02 for the vendor's reply"), '\n(note: this item is doing, but its next reads as a wait (until a time or day), not work in hand; a doing item that waits shows as on an agent while nobody works it. Park it this turn with update(until="<the time it waits for>", wait_kind="time", wait_basis="<what it waits on, with its date YYYY-MM-DD>"); a park of the wait cap\'s days or less needs his recorded words, so for a date within them set a bare until with wait_reason)'),
    ("doing note: a held item gets none", lambda: H._doing_wait_note({"state": "doing", "hold": True}, "alpha-main: wait until 2099-03-02 for the vendor's reply"), ''),
    ("doing note: work in hand gets none", lambda: H._doing_wait_note({"state": "doing"}, "alpha-main: write the parser"), ''),
    ("doing note: no next, none", lambda: H._doing_wait_note({"state": "doing"}), ''),
    ("loose: a hold with a wake and no reason takes its next's window line", lambda: loose(LIVE, {"hold": True, "wake": "2099-03-02"}, LOGS, "", "2099-03-02"), (('collect the logs until 2099-03-02, then review', ('\n(fixed: this park had a wake and no wait reason, and your next says what it waits for ("collect the logs until 2099-03-02, then review"), so that line is the wait_basis. Send wait_basis="<what it waits on, with its date YYYY-MM-DD>" to use other words: the server then leaves the field alone)', '2099-03-02', 'wait reason: the park had a wake and no reason; the next line "collect the logs until 2099-03-02, then review" is its wait_basis. A wait_basis sent in a later write replaces it')), [('collect the logs until 2099-03-02, then review', '2099-03-02')])),
    ("loose: the description is read when next says nothing of the wait", lambda: loose(LIVE, {"hold": True}, "alpha-main: begin", "- Goal: collect the logs until 2099-03-02, then review", "2099-03-02"), (('collect the logs until 2099-03-02, then review', ('\n(fixed: this park had a wake and no wait reason, and your description says what it waits for ("collect the logs until 2099-03-02, then review"), so that line is the wait_basis. Send wait_basis="<what it waits on, with its date YYYY-MM-DD>" to use other words: the server then leaves the field alone)', '2099-03-02', 'wait reason: the park had a wake and no reason; the description line "collect the logs until 2099-03-02, then review" is its wait_basis. A wait_basis sent in a later write replaces it')), [('collect the logs until 2099-03-02, then review', '2099-03-02')])),
    ("loose: next's line wins over the description's", lambda: loose(LIVE, {"hold": True}, LOGS, "- Goal: wait until 2099-03-02 for the vendor", "2099-03-02"), (('collect the logs until 2099-03-02, then review', ('\n(fixed: this park had a wake and no wait reason, and your next says what it waits for ("collect the logs until 2099-03-02, then review"), so that line is the wait_basis. Send wait_basis="<what it waits on, with its date YYYY-MM-DD>" to use other words: the server then leaves the field alone)', '2099-03-02', 'wait reason: the park had a wake and no reason; the next line "collect the logs until 2099-03-02, then review" is its wait_basis. A wait_basis sent in a later write replaces it')), [('collect the logs until 2099-03-02, then review', '2099-03-02')])),
    ("loose: an item the owner moves is left to the refusal", lambda: loose({**LIVE, "mover": _model.item_person().name}, {"hold": True}, LOGS, "", "2099-03-02"), (('', ('', '', '')), [])),
    ("loose: a reason already stored for the wake is left alone", lambda: loose({**LIVE, "wake": "2099-03-02", "wait_basis": {"text": "vendor", "wake": "2099-03-02"}}, {"hold": True}, LOGS, "", ""), (('', ('', '', '')), [])),
    ("loose: a wait that is the owner's decision is left alone", lambda: loose({**LIVE, "needs": ["decision"]}, {"hold": True}, LOGS, "", "2099-03-02"), (('', ('', '', '')), [])),
    ("loose: a basis the gate refuses is no fix (the refusal stays)", lambda: loose(LIVE, {"hold": True}, LOGS, "", "2099-03-02", gate=_refuse), (('', ('', '', '')), [])),
    ("loose: no wake at all",lambda: loose(LIVE, {"hold": True}, LOGS, "", ""), (('', ('', '', '')), [])),
    ("loose: no line that reads as the wake's own day", lambda: loose(LIVE, {"hold": True}, "alpha-main: begin", "- Goal: finish", "2099-03-02"), (('', ('', '', '')), [])),
    ("time wait: an open item the model reads as a wait on a time", lambda: update_waits_mod._reads_time_wait({"status": "open", "metadata": {"mover": "alpha-main", "wait_kind": "time", "until": "2099-03-02", "phase": "waiting"}}), True),
    ("time wait: a closed item is none", lambda: update_waits_mod._reads_time_wait({"status": "completed", "metadata": {"mover": "alpha-main", "wait_kind": "time", "until": "2099-03-02", "phase": "waiting"}}), False),
    ("time wait: an item in work is none", lambda: update_waits_mod._reads_time_wait({"status": "open", "metadata": {"mover": "alpha-main"}}), False),
    ("time wait: a wait on an event is none", lambda: update_waits_mod._reads_time_wait({"status": "open", "metadata": {"mover": "alpha-main", "wait_kind": "event", "phase": "waiting"}}), False),
]
for label, thunk, want in CASES:
    try: got = thunk()
    except Exception as e: got = f"RAISED {e!r}"
    check(f"9 {label}", got == want, got)
check("9 …and the cases are not a few (each helper has a non-default case and an edge)", len(CASES) >= 36, len(CASES))
real_nag = page_debts._nag
page_debts._nag = lambda owner="": f"<nag for {owner!r}>"
try: via_table = tbl.nag("wr3-owner")
finally: page_debts._nag = real_nag
check("10 the nag is page_debts' own function looked up at each call (a patch of its owner after the install reaches the update)", via_table == "<nag for 'wr3-owner'>", via_table)
real_gate = _fg.subject_faults
def _patched_gate(*a, **k): raise ToolError("<patched gate>")
_fg.subject_faults = _patched_gate
try: update.update_item(put(990001), subject="[home] changed by the patched gate", sender=OWNER); via_gate = None
except ToolError as e: via_gate = str(e)
finally: _fg.subject_faults = real_gate
check("10 the field and decision rules are model/'s, called on their modules at each call (a suite's patch of the owner reaches the update), and none is a hook", via_gate == "<patched gate>" and not ({f.name for f in dataclasses.fields(update.Hooks)} & set(MOVED)) and len(MOVED) >= 16, (via_gate, sorted(MOVED)))
check("10 no helper that sits in service/ or below is a hook of the update: the update calls each on its module", not ({f.name for f in dataclasses.fields(update.Hooks)} & set(BELOW)) and len(BELOW) >= 50, sorted({f.name for f in dataclasses.fields(update.Hooks)} & set(BELOW)))
check("10 no flag and no notice is a hook of the update: the flags are service/writes.py's and the notices service/telling.py's, each read on its module", not ({"session_next", "reformat", "terminal_row", "question", "close_was_set"} | set(REAL_TELLING) | {"quiet"}) & {f.name for f in dataclasses.fields(update.Hooks)}, sorted({f.name for f in dataclasses.fields(update.Hooks)} & ({"session_next", "reformat", "terminal_row", "question", "close_was_set", "quiet"} | set(REAL_TELLING))))
check("10 the zone the confirm reply is told in is the server's own ZONE, looked up when the reply is made", tbl.zone() is _wt_text.ZONE, tbl.zone())
real_zone = _wt_text.ZONE
_wt_text.ZONE = datetime.timezone(datetime.timedelta(hours=-5))
try: seen_zone = tbl.zone()
finally: _wt_text.ZONE = real_zone
check("10 …so a later change of it reaches the update", seen_zone == datetime.timezone(datetime.timedelta(hours=-5)), seen_zone)

# ---------------------------------------------------------------- 11. the layers
src = pathlib.Path(STACK, "stackshot/service/update.py").read_text(encoding="utf-8")
tree = ast.parse(src)
check("11 the hooks are installed through update.py, and their holder is update_hooks' alone", all(hasattr(update, n) for n in ("Hooks", "install", "_hooks"))
      and update._hooks_ is update_hooks_mod._hooks_ and "_hooks_" not in vars(update), None)
WAITS_MOVED = ("_wait_is_bare", "_parked", "_wait_as_stored", "_parked_with_end", "_old_holder_goes", "_wait_refs", "_list_end_words", "_list_plan", "_list_note", "_STALE_WAIT_NOTE_MAX",
               "_doing_wait_note", "_wait_tells", "_fix_loose_reason", "_reads_time_wait", "_basis_frame", "_basis_end_day")
NOTES_MOVED = ("RETIRED_NOTE", "_retired_note", "_dropped_line_shown", "_DROPPED_NOTE_MAX", "_DROPPED_NOTE_LINE_MAX", "_DROPPED_NOTE_LINK_MAX", "_answered_since_note", "_draft_note",
               "_handover_by_hand", "_contact_after_move", "_next_names_session", "_mark_next_stale", "_server_step_reworded", "_left_out", "_with_lines", "_handoff_to")
_read = {n.id for n in ast.walk(tree) if isinstance(n, ast.Name)}
for _mod, _mod_names in ((update_waits_mod, WAITS_MOVED), (update_notes_mod, NOTES_MOVED)):
    _short = _mod.__name__.rsplit('.', 1)[1]
    check(f"11 each name update.py takes from {_short} is the very object defined there", all(getattr(update, n) is getattr(_mod, n) for n in _mod_names if hasattr(update, n)), [n for n in _mod_names if hasattr(update, n) and getattr(update, n) is not getattr(_mod, n)])
    check(f"11 update.py takes no name from {_short} that it does not use itself", not [n for n in _mod_names if hasattr(update, n) and n not in _read], [n for n in _mod_names if hasattr(update, n) and n not in _read])
srv = ast.parse(pathlib.Path(STACK, "stackshot/web/server.py").read_text(encoding="utf-8"))
defs = {n.name for n in srv.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))}
MOVED = ("_update_unlocked", "_update_locked", "_handover_by_hand", "_wait_is_bare", "_hands_on", "_retired_note", "_next_names_session", "_wait_refs",
         "_stale_wait_notes", "_mark_next_stale", "_handoff_to", "_contact_after_move", "_doing_wait_note", "_fix_loose_reason", "_reads_time_wait")
check("11 web/server.py defines none of the moved bodies and keeps no copy under their old names", not (defs & set(MOVED)), sorted(defs & set(MOVED)))
here = {n.name for _rel in ("update", "update_waits", "update_notes") for n in ast.parse(pathlib.Path(STACK, f"stackshot/service/{_rel}.py").read_text(encoding="utf-8")).body if isinstance(n, ast.FunctionDef)}
check("11 each of them is defined once, in service/update.py or the two modules it moved wait helpers and note builders to (with the public names for the three writes)", {"update_unlocked", "_handover_by_hand", "_wait_is_bare", "_hands_on", "_retired_note", "_next_names_session", "_wait_refs", "_stale_wait_notes",
      "_mark_next_stale", "_handoff_to", "_contact_after_move", "_doing_wait_note", "_fix_loose_reason", "_reads_time_wait", "update_item", "complete_item", "confirm_item"} <= here, sorted(here))
_tool_src = {rel: pathlib.Path(STACK, rel).read_text(encoding="utf-8") for rel in ("stackshot/web/server.py", "stackshot/web/tools/complete.py", "stackshot/web/tools/update.py")}
_tool_src_of = {}
tools = {}
for _rel, _src in _tool_src.items():
    for n in ast.parse(_src).body:
        if isinstance(n, ast.FunctionDef) and n.name in ("stackshot_complete", "stackshot_confirm", "stackshot_update"):
            tools[n.name] = n; _tool_src_of[n.name] = _src
def calls(fn): return {f"{c.func.value.id}.{c.func.attr}" for c in ast.walk(fn) if isinstance(c, ast.Call) and isinstance(c.func, ast.Attribute) and isinstance(c.func.value, ast.Name)}
check("11 the complete tool is a thin wrapper: its identity checks, then the service's complete", "_update_svc.complete_item" in calls(tools["stackshot_complete"]), calls(tools["stackshot_complete"]))
check("11 the confirm tool is a thin wrapper: its identity checks, then the service's confirm", "_update_svc.confirm_item" in calls(tools["stackshot_confirm"]), calls(tools["stackshot_confirm"]))
_upd_fn = next((n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "_update"), None)
check("11 `_update` is a thin wrapper over the service's entry, and lives in service/update.py (the server keeps none)", _upd_fn is not None and "update_item" in {c.func.id for c in ast.walk(_upd_fn) if isinstance(c, ast.Call) and isinstance(c.func, ast.Name)} and "_update" not in defs, None)
check("11 the update tool still goes through `_update` (its own checks stay on the server)", any(isinstance(c, ast.Name) and c.id == "_update" for c in ast.walk(tools["stackshot_update"])), None)
check("11 the tools' bodies stay short", all(len(ast.get_source_segment(_tool_src_of[n], tools[n]).splitlines()) < 400 for n in ("stackshot_complete", "stackshot_confirm")) and len(ast.get_source_segment(src, _upd_fn).splitlines()) < 12, None)

# ---- stage 5: the write gate for several members (a list of two put where members() reads it); with one member it is no gate at all
from stackshot.core import members as _mem5
from stackshot.model import member_gates as _mg5
_DEC = {"needs": ["decision"], "ask": "Decide: x · Recommend: y · Stakes: z · By: no date"}
def _refused5(meta):
    try:
        _mg5.gate_members(meta); return ""
    except ToolError as e:
        return str(e)
check("stage 5 gate: with one member nothing is refused (a decision, a step and a `you:` line name no one)", all(_refused5(m) == "" for m in (_DEC, {"state": "your-step", "step": "do it"}, {"next": "you: look"})), None)
_mem5._seen = (_mem5._inputs(None), [_mem5.Person("Oliver"), _mem5.Person("Sam", ("SM",))])
try:
    check("stage 5 gate: with two members a decision or step that names none, and a `you:` line, are refused naming the members",
          all("Oliver, Sam" in _refused5(m) for m in (_DEC, {"state": "your-step", "step": "do it"}, {"next": "you: look"})), [_refused5(m) for m in (_DEC, {"next": "you: look"})])
    check("stage 5 gate: a decision whose mover is a member (an alias too), or a step that opens with one, is taken; an ask beside another member's step is refused",
          _refused5({**_DEC, "mover": "SM"}) == "" and _refused5({"state": "your-step", "step": "Sam: do it"}) == "" and "different members" in _refused5({**_DEC, "mover": "Sam", "step": "Oliver: do it"}), None)
finally:
    _mem5._seen = None

writes.save = real_save
print(f"update write scenario:{len(ran) - len(fails)}/{len(ran)} checks")
if fails: print(f"FAILED {len(fails)}"); sys.exit(1)
print(f"ok: update write scenario, {len(ran)} checks")
