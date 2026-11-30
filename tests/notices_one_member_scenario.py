"""Scenario test for the lines telling and the tool notes write on a board of ONE member (service/telling.py, web/tools/notes.py): every sentence that names the item's member
reads exactly as it did when it named the first member, whoever the front agent is. The old strings are pinned here; tests/notices_members_scenario.py covers a board of several.

    tests/run-suite notices_one_member  → exit 0 / 1"""
import json, logging, os, pathlib, re, sys, time
SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _scratch, _instance
tmp = _scratch.mkdtemp(prefix="noticesone-"); T = pathlib.Path(tmp)
toml = _instance.set_person(_instance.apply(_instance.base_toml()), "Oliver")
toml = toml.replace('session_links = "~/.local/state/salamander/fleet"', 'session_links = ""', 1)
for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"),
                 ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"), ("project_touch", f"{tmp}/touch"), ("rules", f"{tmp}/RULES.md"), ("timezone", "UTC")):
    toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
(T / "stackshot.toml").write_text(toml, encoding="utf-8")
os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off", STACKSHOT_FLEET_DIR=f"{tmp}/fleet"); os.environ.pop("STACKSHOT_URL", None)
for d in ("store/a", "fleet/a", "state", "secrets", "touch", "repo", "brain/projects"): (T / d).mkdir(parents=True)
(T / "store/next-id").write_text("100"); (T / "store/anchors.json").write_text("{}")
(T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "testbox", "claude": "1.0.0"})); (T / "fleet/a/sessions.json").write_text("{}")
sys.path.insert(0, STACK); logging.disable(logging.INFO)
fails = []
def check(name, cond, got=None):
    if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:700]}" if got is not None else ""))
now0 = time.time()
(T / "store/a/8.json").write_text(json.dumps({"id": "8", "subject": "[home] item 8", "description": "- A\n- B\n- C", "status": "open", "updated": now0 - 3600, "state_updated": now0 - 3600,
                                              "confirmed": now0 - 3600, "metadata": {"owner": "Oliver", "mover": "oliver-front"}}))

from stackshot.web import server    # noqa: F401
from stackshot.core import members as M
from stackshot.service import telling
from stackshot.service.store import _load
from stackshot.web.tools import notes as wtnotes

check("one member", [p.name for p in M.members()] == ["Oliver"])

# telling: a front agent's hold, the held line's reason and the For you row line
_ask, _pres, _tu, _hk, _fs = telling._front_turn.asked, telling.presence_here, telling._sessions_index, telling._hooks, telling.front_sender
class _Hooks:      # the hooks, with a pane that is on this box (the hooks object is frozen)
    def __init__(self, real): self._real = real
    def __getattr__(self, name): return getattr(self._real, name)
    def handoff_pane_row(self, who, idx=None): return ("p", {"sessionId": "sid", "startedAt": 1})
telling._front_turn.asked = lambda *a, **k: False; telling.presence_here = lambda *a, **k: False
telling._sessions_index = lambda *a, **k: {}; telling._hooks = lambda: _Hooks(_hk())
try:
    verdict = telling.front_verdict("a8", "oliver-front", "progress")
finally:
    telling._front_turn.asked, telling.presence_here, telling._sessions_index, telling._hooks = _ask, _pres, _tu, _hk
check("the hold for a front agent whose person is away reads as it always did", verdict == ("hold", f"Oliver is not there for its pane ({telling.presence_minutes():g} min)"), verdict)
logged: list[str] = []
_vf, _fh, _hc, _ha, _fl = telling.front_verdict, telling._front_held_log, telling._held.can_fetch, telling._held.add, telling._front_board_line
telling.front_sender = lambda who: True
telling.front_verdict = lambda gid, owner, kind: ("fyi", ""); telling._front_held_log = lambda gid, owner, kind, reason, note, filed=False: logged.append(reason)
telling._held.can_fetch = lambda *a, **k: True; telling._held.add = lambda *a, **k: True; telling._front_board_line = lambda *a, **k: None
try:
    telling.front_gate("a8", "oliver-front", "n", "progress", "progress")
finally:
    telling.front_verdict, telling._front_held_log, telling._held.can_fetch, telling._held.add, telling._front_board_line, telling.front_sender = _vf, _fh, _hc, _ha, _fl, _fs
check("the held line's reason reads as it always did", logged == ["held: front agent, rides Oliver's next turn (fyi, progress)"], logged)
_kt, _fk, _tco, _gr, _pr = telling.tell_kind, telling.front_keeper, telling.tell_close_owner, telling.gate_result, telling._anc.pilot_root
telling._anc.pilot_root = lambda project: "root"
telling.tell_kind = lambda *a, **k: None; telling.front_keeper = lambda who, project="": (True, "")
telling.tell_close_owner = lambda *a, **k: "go ahead"; telling.gate_result = lambda: ("", "")
try:
    line = telling.tell_owner("a8", _load("a8"), "closed", "writer-w", close=True)
finally:
    telling.tell_kind, telling.front_keeper, telling.tell_close_owner, telling.gate_result, telling._anc.pilot_root = _kt, _fk, _tco, _gr, _pr
check("the For you line of a close reads as it always did", "(its mover oliver-front is a front agent: Oliver's words are on it (go ahead), so it is a row on his For you list)" in line, line)
check("the first member's mark is still `_FOR_OWNER`", telling._FOR_OWNER == "[for Oliver]" == telling._mark_of(_load("a8")), telling._FOR_OWNER)

# the tool's notes
CMD = {"mover": "Oliver", "needs": ["decision"], "ask": "run this command", "next": "Oliver: run it"}
check("the command note", wtnotes._command_note(CMD) == "this item waits on Oliver running a command or a paste, but next carries neither the command (a `code span`) nor a link to it: "
      "the item carries it, in next when it is short, otherwise on the project page with next linking to it; a chat reply alone scrolls past", wtnotes._command_note(CMD))
check("the linkless-step note", wtnotes._linkless_open_note("open the link above") == "this step asks Oliver to open or check something but holds no link, and it points back at a link elsewhere "
      "(above, an earlier message): a step is read alone, so put the link in the step itself, as [words](url)", wtnotes._linkless_open_note("open the link above"))
check("a line that opens with the member's name (any letter case) is read by neither note's matcher",
      wtnotes._report_note("oliver: merged in abc1234, 12 tests pass") == "" and wtnotes._report_note("Merged in abc1234, 12 tests pass") != ""
      and wtnotes._linkless_open_note("", "OLIVER: open the link above").startswith("this step asks Oliver"))
check("the owner-parameter note", wtnotes._owner_param("update", "x").endswith(
      "Say who moves the item with mover=, and who takes it after Oliver's answer or step with then=. To name the front agent the item page leads with, use contact=<a front agent of the project>. "
      f"The item model: {wtnotes._MODEL_PAGE}.)"), wtnotes._owner_param("update", "x"))

print(("FAIL " + ", ".join(fails)) if fails else "ok notices_one_member"); sys.exit(1 if fails else 0)
