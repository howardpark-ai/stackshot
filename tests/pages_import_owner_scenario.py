"""Scenario test: every hook run imports pages.py, so the import must not ask who the board's person is (`config.owner` reads the member list, which on a board behind a front door
is a database read). Only the role words that name the person ask, when a row needs them.

Fixture data, no live store, no network, no server socket.    tests/run-suite pages_import_owner        → exit 0 / 1"""
import os, sys, pathlib

SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
sys.path.insert(0, SCR); sys.path.insert(0, STACK)
import _scratch, _instance, _env

tmp = _scratch.mkdtemp(prefix="pagesimport-")
_env.write(tmp, _instance.set_person(_instance.base_toml()))

from stackshot.core import config as cfgmod

calls = []
real_owner = cfgmod.owner
def spy():
    calls.append(1)
    return real_owner()
cfgmod.owner = spy

assert "stackshot.projects.pages" not in sys.modules      # else the import below runs nothing and the count says nothing
from stackshot.projects import pages as pg

fails = []
def check(name, cond, got=None):
    if not cond:
        fails.append(name); print(f"FAIL {name}" + (f": {got!r}" if got is not None else ""))

check("importing pages does not call owner()", not calls, len(calls))
words = pg.role_note({"roles": ["mover", "needs"]})
check("words that name nobody ask for nobody", words == "you are still its mover; named in its needs" and not calls, (words, len(calls)))
words = pg.role_note({"roles": ["mover", "then", "needs"]})
check("the then words carry the person's name", words == "you are still its mover; it comes to you after Oliver (you are its then); named in its needs", words)
check("a row with no role reads as nothing", pg.role_note({}) == "")

print(("FAILED" if fails else "ok") + ": pages import owner scenario")
sys.exit(1 if fails else 0)
