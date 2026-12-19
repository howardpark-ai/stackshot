"""Scenario test: an agent's name may start with its board's name (`<board>-<role>`), besides the project's own name; the board's name alone is refused, every configured board's, except a name on
`[behind_frontdoor] legacy_board_named`; fixture data (invented boards), no server process, no network.

  1  prefix_refusal        a name is accepted when it starts with the project's name, or with `<board>-` and has a character more; the board's name alone is a 400 that names the board and the forms to use; a name that fits neither is a 400 that names both forms
  5  the board's name alone  refused for each configured board (a board added later through the config alone), case-folded; a name that merely contains the board's name is unchanged; the legacy list lets exactly its names through
  2  name_clash            the board's name is no other project's prefix; a project's longer prefix still claims its names; the board's own name belongs to one project (page map, record list, pending list)
  3  name_verdict          `get agent-name`'s checks (the register's own, and the rename's) give ok for the board forms and `prefix` for a name that fits neither
  6  name_exempt          a name on `[board] name_exempt` passes the prefix rule (case-folded; none for a missing or malformed list); the board's name alone keeps the legacy list rule
  4  board_name            the name is the roster's name of this board (project_registry.own_board_name), "" when it cannot be told: then only the project's names pass

    tests/run-suite board_name_rule          → exit 0 / 1"""
import logging, os, pathlib, re, sys
SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _scratch, _instance
tmp = _scratch.mkdtemp(prefix="boardname-"); T = pathlib.Path(tmp)            # removed, and locked while this runs, by _scratch
toml = _instance.apply(_instance.base_toml())
toml = toml.replace('session_links = "~/.local/state/salamander/fleet"', 'session_links = ""', 1)
for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"),
                 ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"), ("project_touch", f"{tmp}/touch"), ("rules", f"{tmp}/RULES.md")):
    toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
(T / "stackshot.toml").write_text(toml, encoding="utf-8")
os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off"); os.environ.pop("STACKSHOT_URL", None)
for d in ("store", "state", "brain", "secrets"): (T / d).mkdir(parents=True, exist_ok=True)
sys.path.insert(0, STACK); logging.disable(logging.INFO)
fails = []
def check(name, cond, got=None):
    if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:900]}" if got is not None else ""))

from stackshot.projects import project_registry as pr
from stackshot.projects import project_verbs as v

BOARD = "atlas"
reg = {"projects/ops": {"agent_prefix": "team", "agents": {"team-ops": {}}},
       "projects/docs": {"agent_prefix": "team-docs", "agents": {}},
       "projects/other": {"agent_prefix": "atlas-other", "agents": {}}}
PRE = ["team"]
HERE = "projects/ops"
def clash(name, key=HERE, pid="prj_a", pre=PRE, entries=None, pending=None, board=BOARD):
    return v.name_clash(name, key, pid, pre, reg, entries or {}, pending or {}, lambda p: {"prj_b": "projects/docs"}.get(p, ""), board)

# 1 ---------------------------------------------------------------------------------------------
for name in ("team-ops", "atlas-ops", "atlas-ops-slack", "atlas-2"):
    check(f"1: {name} is accepted for a project named team on board {BOARD}", v.prefix_refusal(name, PRE, HERE, BOARD) is None)
for name in ("atlas-", "atlasx", "atlas2", "other-name", "docsx", "team", "xatlas", "my-atlas"):
    bad = v.prefix_refusal(name, PRE, HERE, BOARD)
    check(f"1: {name} is refused", bad is not None and bad[0] == 400, bad)
bad = v.prefix_refusal("other-name", PRE, HERE, BOARD)
bad = v.prefix_refusal(BOARD, PRE, HERE, BOARD)
check("1: the board's name alone is a 400 that names the board and both forms to use", bad and bad[0] == 400 and f"board {BOARD}" in bad[1]["error"] and f"{BOARD}-<project>" in bad[1]["error"] and f"{BOARD}-<role>" in bad[1]["error"], bad)
bad = v.prefix_refusal("other-name", PRE, HERE, BOARD)
check("1: the refusal names both forms", bad and "project's name or with its board's name" in bad[1]["error"] and "team-<role>" in bad[1]["error"] and f"{BOARD}-<role>" in bad[1]["error"], bad)
check("1: with no board known, the old rule alone", v.prefix_refusal("atlas-ops", PRE, HERE, "") is not None and v.prefix_refusal("team-x", PRE, HERE, "") is None)
check("1: the board's own name is no project prefix: `<board>-` + nothing is refused", v.prefix_refusal(BOARD + "-", PRE, HERE, BOARD) is not None)

# 2 ---------------------------------------------------------------------------------------------
check("2: a board-form name is free (the board's name is no other project's prefix)", clash("atlas-ops") == "")
check("2: the board's name as a project's own prefix does not claim the board's names", v.name_clash("atlas-x", "projects/a", "prj_a", ["a"], {"projects/b": {"agent_prefix": BOARD, "agents": {}}}, {}, {}, lambda p: "", BOARD) == "")
check("2: without the board (old rule) that same prefix still claims them", "projects/b" in v.name_clash("atlas-x", "projects/a", "prj_a", ["a"], {"projects/b": {"agent_prefix": BOARD, "agents": {}}}, {}, {}, lambda p: "", ""))
check("2: another project's longer prefix still claims its names", "projects/other" in clash("atlas-other-x"), clash("atlas-other-x"))
check("2: a name another project's page lists is refused", "already an agent of projects/ops" in clash("team-ops", key="projects/docs", pid="prj_b"), clash("team-ops", key="projects/docs", pid="prj_b"))
check("2: the same name, case-folded", "already an agent" in clash("TEAM-ops", key="projects/docs", pid="prj_b"))
check("2: the board's own name is free for the first project", clash(BOARD) == "")
check("2: the board's own name is held by one project (the record's list)", "already an agent of projects/docs" in clash(BOARD, entries={"prj_b": {"agents": {BOARD: {}}}}), clash(BOARD, entries={"prj_b": {"agents": {BOARD: {}}}}))
check("2: ... case-folded", "already an agent" in clash("Atlas", entries={"prj_b": {"agents": {BOARD: {}}}}))
check("2: ... the pending list", "already registered for projects/docs" in clash(BOARD, pending={"prj_b": {BOARD: {}}}))
check("2: ... a page's map", "already an agent of projects/x" in v.name_clash(BOARD, HERE, "prj_a", PRE, {**reg, "projects/x": {"agents": {BOARD: {}}}}, {}, {}, lambda p: "", BOARD))
check("2: a name a project holds is free for that project itself", clash(BOARD, entries={"prj_a": {"agents": {BOARD: {}}}}) == "")

# 3 ---------------------------------------------------------------------------------------------
pr.own_board_name = lambda: BOARD                                  # the board of this record, as the roster names it
check("4: board_name is the roster's name of this board", v.board_name() == BOARD)
rec = {"id": "prj_a", "key": HERE, "keeper": "team-ops", "retired": False, "listed": True, "agents": {}, "agent_prefix": "team"}
def verdict(name, **kw): return v.name_verdict(name, rec, reg[HERE], reg, kw.get("entries", {}), kw.get("pending", {}), lambda p: "")
for name in ("atlas-ops", "atlas-ops-slack", "atlas-2", "team-new"):
    check(f"3: get agent-name says ok for {name}", verdict(name) == ("ok", ""), verdict(name))
code, reason = verdict(BOARD)
check("3: get agent-name says `prefix` for the board's name alone, naming the board", code == "prefix" and f"board {BOARD}" in reason, (code, reason))
code, reason = verdict("other-x")
check("3: a name that fits neither is `prefix`, naming both forms", code == "prefix" and "board's name" in reason, (code, reason))
check("3: a board-form name held by another project is `clash`", verdict("atlas-ops", entries={"prj_b": {"agents": {"atlas-ops": {}}}})[0] == "clash")
pr.own_board_name = lambda: (_ for _ in ()).throw(RuntimeError("no config"))
check("4: a board name that cannot be told is \"\", and only the project's names pass", v.board_name() == "" and verdict("atlas-ops")[0] == "prefix" and verdict("team-new")[0] == "ok")

# 5 ---------------------------------------------------------------------------------------------
from stackshot.core import config as _cfg
def legacy_config(names):
    return {"behind_frontdoor": {"legacy_board_named": names}} if names is not None else {}
real_cfg = _cfg.CFG
try:
    for board in ("atlas", "beta-dev", "gamma", "delta-2"):                      # every board the config can name, a later one with no code change
        check(f"5: {board} alone is refused on board {board}", (v.prefix_refusal(board, PRE, HERE, board) or (0, {}))[0] == 400)
        check(f"5: {board.upper()} alone is refused (case-folded)", v.prefix_refusal(board.upper(), PRE, HERE, board) is not None)
        check(f"5: {board}-ops and {board}-x-y pass", v.prefix_refusal(f"{board}-ops", PRE, HERE, board) is None and v.prefix_refusal(f"{board}-x-y", PRE, HERE, board) is None)
        check(f"5: a name that merely contains {board} is the old rule's answer", v.prefix_refusal(f"my-{board}", PRE, HERE, board) is not None and v.prefix_refusal(f"team-{board}", PRE, HERE, board) is None)
    check("5: another board's name on this board is refused as before", v.prefix_refusal("gamma", PRE, HERE, "atlas") is not None)
    _cfg.CFG = legacy_config(["atlas", "beta-dev"])
    check("5: a name on the legacy list passes on its own board", v.prefix_refusal("atlas", PRE, HERE, "atlas") is None and v.prefix_refusal("beta-dev", PRE, HERE, "beta-dev") is None)
    check("5: the list is case-folded", v.prefix_refusal("Atlas", PRE, HERE, "atlas") is None)
    check("5: a board not on the list is still refused", v.prefix_refusal("gamma", PRE, HERE, "gamma") is not None)
    check("5: a legacy name passes on its own board only", v.prefix_refusal("atlas", PRE, HERE, "gamma") is not None)
    check("5: the legacy names are read", v.legacy_board_named() == {"atlas", "beta-dev"})
    for bad_val in (None, "atlas", {"a": 1}, [1, None, ""]):
        _cfg.CFG = legacy_config(bad_val)
        check(f"5: a legacy value {bad_val!r} is no exemption", v.legacy_board_named() == set() and v.prefix_refusal("atlas", PRE, HERE, "atlas") is not None)
    _cfg.CFG = real_cfg
    check("5: with no list in the config, the board's name alone is refused", v.legacy_board_named() == set() and v.prefix_refusal("atlas", PRE, HERE, "atlas") is not None)
finally:
    _cfg.CFG = real_cfg

# 6 ---------------------------------------------------------------------------------------------
def exempt_config(val, legacy=None):
    return {"board": {"name_exempt": val}, **({"behind_frontdoor": {"legacy_board_named": legacy}} if legacy is not None else {})}
try:
    _cfg.CFG = exempt_config(["ops-chief", "Front-Main"])
    check("6: an exempt name passes the prefix rule", v.prefix_refusal("ops-chief", PRE, HERE, BOARD) is None)
    check("6: an exempt name passes case-insensitively, in the list and in the name", v.prefix_refusal("OPS-Chief", PRE, HERE, BOARD) is None and v.prefix_refusal("front-main", PRE, HERE, BOARD) is None)
    check("6: an exempt name passes with no board known", v.prefix_refusal("ops-chief", PRE, HERE, "") is None)
    check("6: a name not on the list that breaks the prefix rule is still refused", v.prefix_refusal("ops-chief2", PRE, HERE, BOARD) is not None and v.prefix_refusal("other-name", PRE, HERE, BOARD) is not None)
    pr.own_board_name = lambda: BOARD
    check("6: get agent-name says ok for an exempt name", verdict("ops-chief") == ("ok", ""), verdict("ops-chief"))
    check("6: get agent-name says prefix for a name that is not exempt", verdict("ops-chief2")[0] == "prefix")
    _cfg.CFG = exempt_config([BOARD])
    check("6: the board's name alone on the exempt list is still refused (legacy list rule unchanged)", v.prefix_refusal(BOARD, PRE, HERE, BOARD) is not None and verdict(BOARD)[0] == "prefix")
    _cfg.CFG = exempt_config([BOARD], legacy=[BOARD])
    check("6: ... and passes through the legacy list as before", v.prefix_refusal(BOARD, PRE, HERE, BOARD) is None)
    for bad_val in (None, "ops-chief", {"a": 1}, [1, None, ""], []):
        _cfg.CFG = exempt_config(bad_val)
        check(f"6: a name_exempt value {bad_val!r} is none", v.prefix_refusal("ops-chief", PRE, HERE, BOARD) is not None)
    _cfg.CFG = {}
    check("6: with no key, nothing is exempt", v.prefix_refusal("ops-chief", PRE, HERE, BOARD) is not None)
finally:
    _cfg.CFG = real_cfg

if fails:
    print(f"{len(fails)} failed"); sys.exit(1)
print("board_name_rule: ok")
