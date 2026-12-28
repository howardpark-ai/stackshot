"""Scenario test for the places that flatten a text to one line or take a trimmed string (core/text.py): what each answers on rough input (tabs, line ends of every
kind, Unicode spaces, a value that is no string). No live store, no network.

    tests/run-suite flat_text        → exit 0 / 1"""
import os, sys

SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
sys.path.insert(0, SCR); sys.path.insert(0, STACK)

from stackshot.audit import audit_checks, audit_run, busy_hold
from stackshot.core import boards
from stackshot.fleet import liveness
from stackshot.model import cold_call, last_activity, states
from stackshot.service import request_item
from stackshot.tools import next_report, restore_close_descriptions
from stackshot.waits import wait_list
from stackshot.web import publish
from stackshot.web.ui import state_shared

fails = []; ran = []
def check(name, got, want):
    ran.append(name)
    if got != want: fails.append(name); print(f"FAIL {name}\n     got  {got!r}\n     want {want!r}")

# every kind of white space str.split() cuts at, at both ends and between the words
ROUGH = " \t\r\n one\u00a0\u2028\u3000two\x0b\x0c\x1c\x85three\n\n"
FLAT = "one two three"
NOT_TEXT = (None, "", 0, False)

check("busy_hold.stage_of", busy_hold.stage_of("\tdeploying\r\n now\n"), "deploying")
check("busy_hold.stage_of none", [busy_hold.stage_of(v) for v in NOT_TEXT], [""] * 4)
check("cold_call._clip", cold_call._clip(ROUGH, 99), FLAT)
check("cold_call._clip other values", [cold_call._clip(v, 99) for v in (*NOT_TEXT, 7, ["a"])], ["", "", "", "", "7", "['a']"])
check("restore_close.short", restore_close_descriptions.short(ROUGH), FLAT)
check("restore_close.short other values", [restore_close_descriptions.short(v) for v in (*NOT_TEXT, 7)], ["", "", "", "", "7"])
check("next_report._clip", [next_report._clip("\n  one \t two \nthree"), next_report._clip(None)], ["one two", ""])
check("audit_checks._line_key", [audit_checks._line_key("x-agent:  one \t two\nthree"), audit_checks._line_key(None)], ["one two", ""])
check("last_activity._words", [last_activity._words(ROUGH), last_activity._words(None)], [FLAT, ""])
check("states.step_text: a structured step keeps its lead and folds the rest", states.step_text("1.  a \t b\n  2)  c\u00a0 d "), "1. a b\n  2) c d")
check("request_item._line_title", request_item._line_title(ROUGH, 0), FLAT)
check("audit_run.page_news", audit_run.page_news("x\n the  step\tthat is\u00a0open here \ny", "b#1", ["me: the step that   is open here"]), ["the step that is open here"])
check("wait_list._one", [wait_list._one(ROUGH), wait_list._one(ROUGH, 6), wait_list._one(None), wait_list._one(7)], [FLAT, FLAT[:6], "", "7"])
check("publish._clean_name", [publish._clean_name(" A\t<b>\r\n c "), publish._clean_name(None), publish._clean_name(7)], ["A b c", "", ""])
check("state_shared.hold_by", [state_shared.hold_by({"metadata": {"hold_set": {"by": v}}}) for v in (ROUGH, "", None, 7)], [FLAT, "", "", ""])
check("liveness.sleeping", [liveness.sleeping({"sleeping": v}) for v in (" 2099-01-01 \n", "", None, 7, ["x"])] + [liveness.sleeping(None)], ["2099-01-01", "", "", "", "", ""])

real_get, real_address = boards._cfg.get, boards.address_of
boards.address_of = lambda _id: "fallback"
try:
    for own, want in ((" mine \n", "mine"), ("  ", "fallback"), (None, "fallback"), (7, "fallback")):
        boards._cfg.get = lambda *a, value=own, **k: value
        check(f"boards.main_name {own!r}", boards.main_name(), want)
finally:
    boards._cfg.get, boards.address_of = real_get, real_address

print(f"{len(ran) - len(fails)}/{len(ran)} checks passed")
sys.exit(1 if fails else 0)
