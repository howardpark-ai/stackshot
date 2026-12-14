"""Scenario test: the roster lists every non-retired page key with exactly one board (core/roster.py page-key rule; boards.other_records_by_board), fixture data, no sala, no network.

  1  other      a sub-page of a project another board holds live is listed with that board, the key of the project itself too (with the other board's permanent id)
  2  both       a top-level key both boards have a record for goes to the board with the live record, whichever board it is; two live records go to this board, never both
  3  own        a sub-page of this board's own project is listed with this board
  4  agentless  a top-level page with no record and no agent is listed with this board
  5  retired    a retired project's sub-pages are left out (a retired record on either board with no live one, or a retired page status); a retired sub-page is left out
  6  shape      the agents and drift are unchanged by the other boards' records, and the document keeps its keys
  7  reader     boards.other_records_by_board reads page and status of each other board's project-record.json; a broken or missing file adds nothing

    tests/run-suite roster_pages   -> exit 0 / 1"""
import json, os, pathlib, re, sys, logging
SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _scratch, _instance
tmp = _scratch.mkdtemp(prefix="rosterpages-"); T = pathlib.Path(tmp)            # removed, and locked while this runs, by _scratch
os.environ["HOME"] = str(T / "home"); (T / "home").mkdir()
toml = _instance.apply(_instance.base_toml(), owner=True)
toml = toml.replace('session_links = "~/.local/state/salamander/fleet"', 'session_links = ""', 1)
for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"),
                 ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"), ("project_touch", f"{tmp}/touch"), ("rules", f"{tmp}/RULES.md"), ("timezone", "Asia/Dubai")):
    toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
toml += f'\n[board_create]\nboards_dir = "{T / "boards"}"\n'
for d in ("store", "state", "brain/projects", "secrets", "touch", "boards"): (T / d).mkdir(parents=True)
(T / "store/next-id").write_text("10"); (T / "store/anchors.json").write_text("{}")
(T / "stackshot.toml").write_text(toml, encoding="utf-8")
(T / "RULES.md").write_text("# rules\n\n" + "- a rule the connector serves, long enough to count as a rulebook.\n" * 20, encoding="utf-8")
(T / "fleet/a").mkdir(parents=True); (T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "testbox", "claude": "1.0.0"})); (T / "fleet/a/sessions.json").write_text("{}")
os.environ.update(STACKSHOT_CONFIG=str(T / "stackshot.toml"), STACKSHOT_AUTH="off", STACKSHOT_FLEET_DIR=str(T / "fleet"), STACKSHOT_SALA=str(T / "no-such-sala")); os.environ.pop("STACKSHOT_URL", None)

sys.path.insert(0, STACK); logging.disable(logging.INFO)
fails = []; ran = []
def check(name, cond, got=None):
    ran.append(name)
    if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:900]}" if got is not None else ""))

from stackshot.core import roster as R
from stackshot.core import boards as B

def ag(front=True): return {"front": front, "role": "front" if front else "builder", "mandate_line": "x"}
ID_A, ID_B, ID_C, ID_D = ("prj_%08x" % n for n in (0x3ab00001, 0x3ab00002, 0x3ab00003, 0x3ab00004))      # fixture ids of the real shape, made up
OWN = {ID_A: {"name": "own-a", "page": "projects/own-a", "agents": {"own-a-main": ag()}}}
OTHER = {"dev": {ID_B: {"page": "projects/dev-b", "status": "active"}}}
PAGES = {"projects/own-a": {"agents": {"own-a-main": "main"}, "back_agents": {}},
         "projects/own-a/design": {"agents": {}, "back_agents": {}},
         "projects/dev-b": {"agents": {}, "back_agents": {}},
         "projects/dev-b/board-boundaries": {"agents": {}, "back_agents": {}},
         "projects/dev-b/board-boundaries/notes": {"agents": {}, "back_agents": {}},
         "projects/loose": {"agents": {}, "back_agents": {}}}

r = R.build_roster("main", OWN, PAGES, {}, other_records=OTHER)
P = {k: v[0] for k, v in r.projects.items()}
check("1: a sub-page of another board's project is listed with that board", P.get("projects/dev-b/board-boundaries") == "dev", P)
check("1: a page two levels down is listed with that board too", P.get("projects/dev-b/board-boundaries/notes") == "dev", P)
check("1: the other board's project key carries its permanent id, a sub-page none", r.projects.get("projects/dev-b") == ("dev", ID_B) and r.projects["projects/dev-b/board-boundaries"] == ("dev", ""), r.projects)
check("1: board_of_project answers the sub-page exactly", r.board_of_project("projects/dev-b/board-boundaries") == "dev")
check("3: a sub-page of this board's project is listed with this board", P.get("projects/own-a/design") == "main" and r.projects["projects/own-a"] == ("main", ID_A), r.projects)
check("4: an agentless top-level page with no record is listed with this board", P.get("projects/loose") == "main", P)

# 2: a key both boards have records for
two = {"dev": {ID_B: {"page": "projects/own-a", "status": "active"}}}
r2 = R.build_roster("main", OWN, PAGES, {}, other_records=two)
check("2: both live: the key goes to this board, once", r2.projects["projects/own-a"] == ("main", ID_A) and r2.projects["projects/own-a/design"][0] == "main", r2.projects)
own_gone = {ID_A: {**OWN[ID_A], "status": "archived"}}
r3 = R.build_roster("main", own_gone, PAGES, {}, other_records=two)
check("2: this board's record archived, the other's live: the key and its sub-page go to the other board", r3.projects["projects/own-a"] == ("dev", ID_B) and r3.projects["projects/own-a/design"] == ("dev", ""), r3.projects)
gone_there = {"dev": {ID_B: {"page": "projects/own-a", "status": "archived"}}}
r4 = R.build_roster("main", OWN, PAGES, {}, other_records=gone_there)
check("2: the other board's record archived, this board's live: this board", r4.projects["projects/own-a"] == ("main", ID_A) and r4.projects["projects/own-a/design"][0] == "main", r4.projects)
three = {"zed": {ID_C: {"page": "projects/dev-b", "status": "active"}}, **OTHER}
r5 = R.build_roster("main", OWN, PAGES, {}, other_records=three)
check("2: two other boards live: the first by name, one board", r5.projects["projects/dev-b"][0] == "dev" and r5.projects["projects/dev-b/board-boundaries"][0] == "dev", r5.projects)

# 5: retired projects
r6 = R.build_roster("main", own_gone, PAGES, {}, other_records=OTHER)
check("5: a project archived on this board with no live record anywhere: key and sub-pages left out", not any(k.startswith("projects/own-a") for k in r6.projects), r6.projects)
dead_there = {"dev": {ID_B: {"page": "projects/dev-b", "status": "archived"}}}
r7 = R.build_roster("main", OWN, PAGES, {}, other_records=dead_there)
check("5: a project archived on the other board, none live: its sub-pages are left out, this board's project stays", not any(k.startswith("projects/dev-b") for k in r7.projects) and "projects/own-a/design" in r7.projects, r7.projects)
pg_gone = {**PAGES, "projects/loose": {"status": "archived", "agents": {}}, "projects/loose/sub": {"agents": {}}, "projects/own-a/design": {"status": "closed", "agents": {}}}
r8 = R.build_roster("main", OWN, pg_gone, {}, retired=("archived", "closed"), other_records=OTHER)
check("5: a retired page status leaves the page and its sub-pages out, and a retired sub-page alone", not any(k.startswith("projects/loose") for k in r8.projects) and "projects/own-a/design" not in r8.projects and "projects/own-a" in r8.projects, r8.projects)

# 6: shape
base = R.build_roster("main", OWN, PAGES, {})
check("6: the other boards' records change no agent and no drift", r.entries == base.entries and r.drift == base.drift)
js = r.to_json()
check("6: the document keeps its keys", set(js) == {"schema", "board", "agents", "projects", "fields", "drift"} and js["schema"] == 1 and set(js["projects"]["projects/dev-b"]) == {"board", "id"}, sorted(js))
check("6: with no other records every page key is this board's", all(v[0] == "main" for v in base.projects.values()) and "projects/loose" in base.projects, base.projects)
oth = R.build_roster("main", OWN, PAGES, {"dev": {"dev-b-main": {"role": "front", "project": "projects/dev-b/elsewhere"}}}, other_records=OTHER)
check("6: a key another board's agent names stays on that board", oth.projects["projects/dev-b/elsewhere"][0] == "dev", oth.projects)

cl = R.build_roster("main", OWN, PAGES, {"dev": {"dev-l-main": {"role": "front", "project": "projects/loose"}}}, other_records=OTHER)
check("6: no record anywhere, another board's agent names the project: its pages go to that board, a page of this board's agents stays", cl.projects["projects/loose"][0] == "dev" and cl.projects["projects/own-a/design"][0] == "main", cl.projects)

# 8: a page that lists this board's own agents stays on this board, first
XP = {**PAGES, "projects/x": {"agents": {}, "back_agents": {}}, "projects/x/sub": {"agents": {"me": "main"}, "back_agents": {}}, "projects/x/other": {"agents": {}, "back_agents": {}}}
x_live = {"dev": {ID_B: {"page": "projects/x", "status": "active"}}}
r9 = R.build_roster("main", OWN, XP, {}, other_records=x_live)
check("8a: an own-agent page under another board's live project stays on this board, id empty", r9.projects.get("projects/x/sub") == ("main", ""), r9.projects)
check("8c: a page with no own agents under the same live project still goes to the other board", r9.projects.get("projects/x/other") == ("dev", ""), r9.projects)
x_dead = {"dev": {ID_B: {"page": "projects/x", "status": "archived"}}}
r10 = R.build_roster("main", OWN, XP, {}, other_records=x_dead)
check("8b: an own-agent page whose project is retired only in another board's record is still listed, on this board", r10.projects.get("projects/x/sub") == ("main", ""), r10.projects)
check("8b: its sibling with no own agents is left out", "projects/x/other" not in r10.projects, r10.projects)
x_self = {"dev": {ID_B: {"page": "projects/x/sub", "status": "archived"}}}
r11 = R.build_roster("main", OWN, XP, {}, other_records=x_self)
check("8b: an own-agent page that another board's record retires itself is kept on this board", r11.projects.get("projects/x/sub") == ("main", ""), r11.projects)

# 7: the reader
def put(name, rec):
    d = T / "boards" / name; (d / "store").mkdir(parents=True); (d / "state").mkdir()
    (d / "stackshot.toml").write_text(f'[paths]\nstore = "{d / "store"}"\nstate = "{d / "state"}"\n', encoding="utf-8")
    if rec is not None: (d / "store/project-record.json").write_text(rec if isinstance(rec, str) else json.dumps(rec), encoding="utf-8")
put("dev", {"projects": {ID_B: {"page": "projects/dev-b", "status": "active", "agents": {"x": {}}}, ID_D: {"page": "projects/old", "status": "archived"}}})
put("broken", "{ not json")
put("none", None)
bad = []
got = B.other_records_by_board(bad)
check("7: the reader gives page and status of each project of another board, nothing else", got.get("dev") == {ID_B: {"page": "projects/dev-b", "status": "active"}, ID_D: {"page": "projects/old", "status": "archived"}}, got)
check("7: a broken file adds nothing and is named; a board with no record file adds nothing", set(got) == {"dev"} and [b for b, _ in bad] == ["broken"], (got, bad))

print(f"{len(ran) - len(fails)}/{len(ran)} checks passed")
sys.exit(1 if fails else 0)
