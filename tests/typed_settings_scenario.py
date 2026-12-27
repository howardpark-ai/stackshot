"""Scenario test for the settings that config.py declares once: [runner], [wait_guard], [freshness], [steps], [registry_audit], [board_check], [items_api], [ladder], [answer_timeline], [presence], [locks], [ask], [background_agent], [green_pr] and [waiting].

Pins what each accessor answers for the value a file holds (unset, well formed and malformed), over a config file in a scratch folder. No server, no network.
Also: notes() names a key of one of those tables that no declaration holds.

    tests/run-suite typed_settings  -> exit 0 / 1"""
import os, sys, pathlib, tomllib
SCR = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, os.path.dirname(SCR)); sys.path.insert(0, SCR)
import _scratch, _env, _instance

T = pathlib.Path(_scratch.mkdtemp(prefix="typedsettings-"))
_env.write(T, _instance.apply(_instance.base_toml()))
from stackshot.core import config as C  # noqa: E402
from stackshot.core import config_notes  # noqa: E402,F401
from stackshot.model import step_commands as SC  # noqa: E402
from stackshot.core import xlock  # noqa: E402
from stackshot.service import answer_timeline as AT, ladder as LD, telling as TL  # noqa: E402
from stackshot.service import background_want as BW, green_tick as GT  # noqa: E402
from stackshot.waits import waiting as WT  # noqa: E402

fails = []; n = [0]
def check(name, cond, got=None):
    n[0] += 1
    if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:900]}" if got is not None else ""))

UNSET = object()
def reads(table, key, accessor, cases):
    for written, want in cases:
        C.CFG.pop(table, None)
        if written is not UNSET: C.CFG[table] = {key: written}
        got = accessor()
        check(f"[{table}] {key} = {'unset' if written is UNSET else repr(written)} reads {want!r}", got == want and type(got) is type(want), got)
    C.CFG.pop(table, None)

reads("runner", "process", C.runner_process, [(UNSET, "unit"), ("", "unit"), ("  ", "unit"), (False, "unit"), (" UNIT ", "unit"), ("inline", "inline"), ("daemon", "inline"), (5, "inline")])
reads("runner", "process", C.runner_process_is_default, [(UNSET, True), ("", True), ("  ", True), ("unit", False), ("daemon", False)])
reads("wait_guard", "enabled", C.wait_guard_on, [(UNSET, True), (True, True), (1, True), ("yes", True), ("", True), (False, False), (0, False), ("false", False), (" No ", False), ("off", False), ("0", False)])
reads("wait_guard", "max_calls", C.wait_guard_max_calls, [(UNSET, 30), (0, 0), (5, 5), ("7", 7), (-1, 30), (True, 30), (2.9, 30), ("x", 30), ([1], 30)])
reads("wait_guard", "timeout_seconds", C.wait_guard_timeout, [(UNSET, 30.0), (1, 1.0), (45, 45.0), ("12", 12.0), (True, 1.0), (0.5, 30.0), ("x", 30.0), (float("nan"), 30.0)])
reads("wait_guard", "model", C.wait_guard_model, [(UNSET, ""), ("", ""), ("  m1 ", "m1"), (0, ""), (5, "5")])
for key in ("call_days", "agent_days", "external_days"):
    default = 3.0 if key == "external_days" else 1.0
    reads("freshness", key, lambda key=key: C.freshness_days()[key], [(UNSET, default), (5, 5.0), (0.5, 0.5), ("2", 2.0), (0, default), (-1, default), ("x", default), ([2], default), (float("nan"), default)])
check("[freshness] answers the three lanes and nothing else", C.freshness_days() == {"call_days": 1.0, "agent_days": 1.0, "external_days": 3.0}, C.freshness_days())

reads("steps", "owner_shell", C.owner_shell_mode, [(UNSET, ""), ("", ""), ("powershell", "powershell"), (" PWSH ", "powershell"), ("sala-shell", "sala-shell"), ("sala_shell", "sala-shell"), ("salashell", "sala-shell"), ("bash", ""), (5, "")])
for key, accessor in (("bash_host", SC.bash_host), ("shell_name", SC.shell_name)):
    reads("steps", key, accessor, [(UNSET, ""), ("", ""), ("  box-a ", "box-a"), (0, ""), (False, ""), (5, "5")])
reads("steps", "shell_url", C.shell_url, [(UNSET, ""), ("", ""), (" /shell ", "/shell"), ("https://shell.example.com/terminal", "https://shell.example.com/terminal"), ("//other", ""), ("shell", ""), (5, "")])
reads("registry_audit", "send", C.registry_audit_send, [(UNSET, False), (True, True), (False, False), (1, False), ("true", False)])
reads("registry_audit", "keeper_debts", C.registry_keeper_debts, [(UNSET, False), (True, True), (False, False), (1, False), ("true", False)])
reads("board_check", "mode", C.board_check_mode, [(UNSET, "off"), ("", "off"), ("  ", "off"), (" Block ", "block"), ("note", "note"), ("warn", "off"), (True, "off")])
instance, members = C.CFG.get("instance"), C.CFG.pop("members", None)
C.CFG["instance"] = {"owner": "Sam Example"}
reads("items_api", "owner_mover_kind", C.owner_mover_kind, [(UNSET, "sam"), ("", "sam"), ("legacy", "sam"), (" Owner ", "owner"), ("other", "sam"), (5, "sam")])
C.CFG["instance"], C.CFG["members"] = instance, members
for key, accessor in (("enabled", LD.ladder_on),):
    reads("ladder", key, accessor, [(UNSET, False), (True, True), (False, False), (1, False), ("true", False)])
reads("ladder", "look_minutes", LD.ladder_look, [(UNSET, 30.0), (20, 20.0), (0.5, 0.5), ("7", 7.0), (True, 1.0), (0, 30.0), (-1, 30.0), ("x", 30.0), ([2], 30.0), (float("nan"), 30.0)])
for key, accessor in (("enabled", AT.enabled), ("second_brain", AT.second_brain)):
    reads("answer_timeline", key, accessor, [(UNSET, False), (True, True), (False, False), (1, False), ("true", False)])
reads("presence", "minutes", TL.presence_minutes, [(UNSET, 30.0), (20, 20.0), (0.5, 0.5), ("7", 7.0), (True, 30.0), (0, 30.0), (-1, 30.0), ("x", 30.0), ([2], 30.0), (float("nan"), 30.0)])
reads("locks", "cross_process", xlock.enabled, [(UNSET, True), (True, True), (False, False), (0, True), ("false", True)])
reads("ask", "leaves", C.ask_leaves_on, [(UNSET, True), (True, True), (False, False), (0, True), ("false", True)])
reads("ask", "refuse_after", C.ask_refuse_after, [(UNSET, ""), ("", ""), (" 2030-01-02 ", "2030-01-02"), (tomllib.loads("d = 2030-01-02")["d"], "2030-01-02"), ("soon", ""), (5, "")])
link = "https://notes.example.invalid/projects/"
reads("ask", "refuse_link_prefixes", C.ask_refuse_link_prefixes, [(UNSET, ()), ([], ()), (link, (link,)), ([" " + link, "ftp://x.example.invalid/", "https://a b/c", 7], (link,)), (7, ()), ({"a": 1}, ())])
reads("background_agent", "enabled", C.background_agent_enabled, [(UNSET, False), (True, True), (" Yes ", True), ("on", True), (1, True), (False, False), ("off", False), ("", False), (2, False)])
reads("background_agent", "max_open", BW.max_open, [(UNSET, 3), (0, 0), (5, 5), ("7", 7), (2.9, 2), (True, 1), (-1, 3), ("x", 3), ([1], 3), (float("nan"), 3)])
reads("background_agent", "cooldown_minutes", BW.cooldown_seconds, [(UNSET, 3600.0), (0, 0.0), (2, 120.0), ("3", 180.0), (-1, 3600.0), ("x", 3600.0)])
reads("green_pr", "repos", GT.green_repos, [(UNSET, []), ([], []), (["Sam/One", " sam/two/ ", "sam/one", "bare", 5], ["sam/one", "sam/two"]), ("sam/one", []), (5, [])])
reads("green_pr", "minutes", GT.green_minutes, [(UNSET, 30.0), (20, 20.0), (0.5, 0.5), ("7", 7.0), (True, 1.0), (0, 30.0), (-1, 30.0), ("x", 30.0), ([2], 30.0), (float("nan"), 30.0)])
for key, accessor, default in (("cap_days", WT.cap_days, 7.0), ("dated_wait_min_hours", WT.dated_wait_min_hours, 1.0)):
    reads("waiting", key, accessor, [(UNSET, default), (20, 20.0), (0.5, 0.5), ("2", 2.0), (True, 1.0), (0, default), (-1, default), ("x", default), ([2], default), (float("nan"), default)])
reads("waiting", "cap_needs_owner", WT.cap_needs_owner, [(UNSET, True), (True, True), (1, True), ("yes", True), ("", True), (False, False), (0, False), ([], False), (" No ", False), ("off", False), ("0", False), ("false", False)])
reads("waiting", "basis_weekday", WT.basis_weekday, [(UNSET, 0), (3, 3), (-1, -1), (6, 6), (2.9, 2), ("4", 4), ("2.5", 2), (True, 1), (7, 0), (-2, 0), ("x", 0), ([1], 0), (float("nan"), 0)])
def presence_notes(value):
    return [line for line in C.notes({"presence": {"minutes": value}}) if line.startswith("[presence] minutes")]
check("notes: [presence] minutes is judged from the config passed in, not the loaded one",
      [len(presence_notes(v)) for v in ("x", 0, True, 5, "7")] == [1, 1, 1, 0, 0], [presence_notes(v) for v in ("x", 0, True, 5, "7")])

def shell_notes(steps):
    return [line for line in C.notes({"steps": steps}) if line.startswith("[steps] shell_url")]
check("notes: [steps] shell_url is judged from the config passed in, not the loaded one",
      len(shell_notes({"shell_url": "shell"})) == 1 and len(shell_notes({"shell_url": "/shell"})) == 1 and shell_notes({"shell_url": "/shell", "owner_shell": "sala-shell"}) == [] and shell_notes({"shell_url": " "}) == [],
      shell_notes({"shell_url": "shell"}))

def unused(cfg):
    return [line for line in C.notes(cfg) if " is not read by this version, so it is unused" in line]

example = tomllib.loads(pathlib.Path(os.path.dirname(SCR), "stackshot.example.toml").read_text(encoding="utf-8"))
check("notes: the example config holds no unknown key", unused(example) == [], unused(example))
COMMENTED = {("green_pr", "repos")}   # commented in the example: the scenarios patch [runners] repos by its `repos = []` line, which must stay the only one
for s in C.SETTINGS:
    if (s.table, s.key) not in COMMENTED:
        check(f"notes: the example config documents [{s.table}] {s.key} at its declared default", s.key in example.get(s.table, {}) and s.read(example[s.table][s.key], s.default) == s.default, example.get(s.table))
got = unused({"runner": {"proces": "inline"}, "wait_guard": {"max_call": 1, "enabled": True}, "freshness": {"call_day": 2}})
check("notes: a key no declaration holds is named with its table and the keys that are read", got == [
    "[runner] proces is not read by this version, so it is unused: the keys are process",
    "[wait_guard] max_call is not read by this version, so it is unused: the keys are enabled, max_calls, model, timeout_seconds",
    "[freshness] call_day is not read by this version, so it is unused: the keys are agent_days, call_days, external_days"], got)
got = unused({"ladder": {"look_minute": 1}, "answer_timeline": {"secondbrain": True}, "presence": {"minute": 1}, "locks": {"cross_proces": False}})
check("notes: a misspelt ladder, answer timeline, presence or locks key is named", [line.split(" is not read")[0] for line in got] == ["[ladder] look_minute", "[answer_timeline] secondbrain", "[presence] minute", "[locks] cross_proces"], got)
check("notes: the retired [ladder] keys stay unsaid", unused({"ladder": {"main_hours": 4, "silence": True}}) == [], unused({"ladder": {"main_hours": 4, "silence": True}}))
got = unused({"ask": {"leave": 1}, "background_agent": {"max_opened": 1}, "green_pr": {"minute": 1}, "waiting": {"cap_day": 1}})
check("notes: a misspelt ask, background agent, green pull request or waiting key is named", [line.split(" is not read")[0] for line in got] == ["[ask] leave", "[background_agent] max_opened", "[green_pr] minute", "[waiting] cap_day"], got)
check("notes: the retired [waiting] keys stay unsaid", unused({"waiting": {"default_days": 3, "agent_hours": 3}}) == [], unused({"waiting": {"default_days": 3, "agent_hours": 3}}))
got = C.notes({"runner": {"enabled": True}})
check("notes: the retired [runner] enabled keeps its own line and gets no second one", sum("[runner] enabled" in line for line in got) == 1 and unused({"runner": {"enabled": True}}) == [], got)
check("notes: a table with no typed settings yet is not judged", unused({"router": {"no_such_key": 1}, "freshness": "soon"}) == [], unused({"router": {"no_such_key": 1}}))

print(f"{n[0] - len(fails)}/{n[0]} checks passed")
sys.exit(1 if fails else 0)
