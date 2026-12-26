"""Scenario test for the settings that config.py declares once: [runner], [wait_guard] and [freshness].

Pins what each accessor answers for the value a file holds (unset, well formed and malformed), over a config file in a scratch folder. No server, no network.

    tests/run-suite typed_settings  -> exit 0 / 1"""
import os, sys, pathlib
SCR = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, os.path.dirname(SCR)); sys.path.insert(0, SCR)
import _scratch

T = pathlib.Path(_scratch.mkdtemp(prefix="typedsettings-"))
(T / "stackshot.toml").write_text("", encoding="utf-8")
os.environ["STACKSHOT_CONFIG"] = str(T / "stackshot.toml")
from stackshot.core import config as C  # noqa: E402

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

print(f"{n[0] - len(fails)}/{n[0]} checks passed")
sys.exit(1 if fails else 0)
