"""Scenario test: the roles.json the fleet reads lists the agents of every board kept on the machine, so an agent that sits only on another board keeps its role entry.

The boards are real folders in a temp dir (this board's stackshot.toml, and a second board in its `[board_create] boards_dir` with its own store and state); the second board's server is stood in
for by the `<state>/roles-own.json` it would write. No sala is run (none is reachable, so no entry carries `live`), no network.

  1  alone      with no other board the file is what file_roles gives, as before (no `ids` key when the registry resolves none), and no read of another folder changes it
  2  merged     a name only the second board holds gets its entry (role, project, keeper, live as that board wrote it) and its id; a name both boards hold keeps this board's entry and id;
                a name this board holds is never touched; the file is rewritten when the second board's file changed (the 60-s pass), and not when nothing changed
  3  gone       a name that leaves the second board's file leaves this board's; a missing file, a file that is not JSON, one with no `sessions`, an entry that is no object or has no string
                role, and a board whose store is unreadable add nothing and break nothing
  4  keeps      the merge reads the second board's roles-own.json only (a record, an item or a page of that board is never read: planted with a name that must not appear)
  5  overlap    board-check's one-board check still reports an agent on the record of both boards
  6  three      with three boards each publishes its own entries apart (roles-own.json, nothing merged in) and reads only the others' own files: an agent a board dropped from its merged
                roles.json is not brought back, and the own file of a board that is not rewritten for over an hour (a retired board) adds nothing
  7  main_state  a board with no folder for main reads main's roles-own.json by the path `[board_create] main_state` names: unset, a missing folder, its own state folder, a stale, missing or non-JSON
                file add nothing; a name both hold keeps this board's entry

    tests/run-suite roles_all_boards       → exit 0 / 1"""
import json, os, re, sys, pathlib, logging, time
SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _scratch, _instance
tmp = _scratch.mkdtemp(prefix="rolesboards-"); T = pathlib.Path(tmp)       # removed, and locked while this runs, by _scratch (on a pass, a failing check or an exception)
os.environ["HOME"] = str(T / "home"); (T / "home").mkdir()                  # nothing of the host's boards folder
base = _instance.apply(_instance.base_toml(), owner=True)
base = base.replace('session_links = "~/.local/state/salamander/fleet"', 'session_links = ""', 1); assert 'session_links = ""' in base


def toml_of(root, extra=""):
    t = base
    for key, val in (("repo", root), ("store", f"{root}/store"), ("markdown", f"{root}/board.md"), ("brain", f"{root}/brain"),
                     ("state", f"{root}/state"), ("secrets", f"{root}/secrets"), ("project_touch", f"{root}/touch"), ("rules", f"{root}/RULES.md"), ("timezone", "Asia/Dubai")):
        t, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', t); assert n == 1, key
    t, n = re.subn(r'(?m)^prefixes = .*$', 'prefixes = ["[work] ", "[home] "]', t); assert n == 1
    return t + extra


main = T / "main"; dev = T / "boards/dev"
for root in (main, dev):
    for d in ("store/a", "state", "brain/projects", "secrets", "touch"): (root / d).mkdir(parents=True)
    (root / "store/next-id").write_text("10"); (root / "store/anchors.json").write_text("{}")
(main / "stackshot.toml").write_text(toml_of(main, f'\n[board_create]\nboards_dir = "{T / "boards"}"\n'), encoding="utf-8")
(dev / "stackshot.toml").write_text(toml_of(dev), encoding="utf-8")
(main / "RULES.md").write_text("# rules\n\n" + "- a rule the connector serves, long enough to count as a rulebook.\n" * 20, encoding="utf-8")
(T / "fleet/a").mkdir(parents=True); (T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "testbox", "claude": "1.0.0"})); (T / "fleet/a/sessions.json").write_text("{}")
os.environ.update(STACKSHOT_CONFIG=str(main / "stackshot.toml"), STACKSHOT_AUTH="off", STACKSHOT_FLEET_DIR=str(T / "fleet"), STACKSHOT_SALA=str(T / "no-such-sala")); os.environ.pop("STACKSHOT_URL", None)
(main / "brain/projects/mine.md").write_text("---\ntype: project\ntitle: Mine\ndisplay-name: home-mine\nagents:\n  home-mine: talks\n  home-shared: also here\n  background:\n    home-mine-bg: builds\nstatus: active\n---\n\n# x\n", encoding="utf-8")

sys.path.insert(0, STACK); logging.disable(logging.INFO)
fails = []; ran = []
def check(name, cond, got=None):
    ran.append(name)
    if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:700]}" if got is not None else ""))

from stackshot.projects import pages as p
from stackshot.anchors import anchors as A
from stackshot.projects import project_registry as PR
from stackshot.core import boards as B
p.cmd_registry(quiet=True)
RJ = main / "state/roles.json"; DJ = dev / "state/roles-own.json"
def mine(): return json.loads(RJ.read_text())
def theirs(sessions, ids=None): DJ.write_text(json.dumps({"generated": "2026-12-03T00:00:00Z", "sessions": sessions, **({"ids": ids} if ids else {})}))
t = time.time()

# ---- 1. alone
own = A.file_roles()
check("1: (setup) this board's own roles hold its agents", {"home-mine", "home-shared", "home-mine-bg"} <= set(own), own)
check("1: no other board's file → the file is written and `sessions` is file_roles, nothing added", PR._roles_sync(now=t) is True and mine()["sessions"] == own, mine())
check("1: …unchanged → not rewritten", PR._roles_sync(now=t + 60) is False)

# ---- 2. merged
theirs({"infra-eng": {"role": "front", "project": "projects/dev", "live": True}, "infra-eng-bg": {"role": "back", "project": "projects/dev", "keeper": True},
        "home-shared": {"role": "back", "project": "projects/dev"}},
       {"infra-eng": "id-eng", "home-shared": "id-theirs"})
check("2: the second board's file changes the roles → rewritten at the next pass", PR._roles_sync(now=t + 120) is True)
S = mine()["sessions"]
check("2: a name only the second board holds has its entry as that board wrote it", S.get("infra-eng") == {"role": "front", "project": "projects/dev", "live": True} and S.get("infra-eng-bg") == {"role": "back", "project": "projects/dev", "keeper": True}, S)
check("2: a name both boards hold keeps this board's entry", S["home-shared"] == own["home-shared"] and S["home-shared"] != {"role": "back", "project": "projects/dev"}, S.get("home-shared"))
check("2: …and this board's other entries are as they were", all(S[n] == own[n] for n in own), S)
check("2: the id of a name only the second board holds is kept; a shared name takes none from the second board", mine().get("ids", {}).get("infra-eng") == "id-eng" and "home-shared" not in mine().get("ids", {}), mine().get("ids"))
check("2: …unchanged → not rewritten", PR._roles_sync(now=t + 180) is False)
theirs({"infra-eng": {"role": "front", "project": "projects/dev2"}})
check("2: the second board's entry changes → rewritten with the new one", PR._roles_sync(now=t + 240) is True and mine()["sessions"]["infra-eng"]["project"] == "projects/dev2")

# ---- 3. gone and broken
check("3: a name that leaves the second board's file leaves this file", "infra-eng-bg" not in mine()["sessions"] and "infra-eng" in mine()["sessions"], list(mine()["sessions"]))
DJ.write_text("{ not json"); PR._roles_sync(now=t + 300)
check("3: a file that is not JSON adds nothing and breaks nothing", mine()["sessions"] == own, mine()["sessions"])
for bad in ('{"generated": "x"}', '{"sessions": []}', '{"sessions": {"a": 1, "b": {"role": 3}, "c": {"project": "p"}, "d": null}}', "[]", ""):
    DJ.write_text(bad); PR._roles_sync(now=t + 310)
    check(f"3: a file {bad[:40]!r} adds nothing", mine()["sessions"] == own, mine()["sessions"])
theirs({"infra-eng": {"role": "front", "project": "projects/dev"}}); PR._roles_sync(now=t + 320)
DJ.unlink(); PR._roles_sync(now=t + 330)
check("3: no file → nothing added, the earlier names are gone", mine()["sessions"] == own, mine()["sessions"])
(T / "boards/broken").mkdir(); (T / "boards/broken/stackshot.toml").write_text("[paths\nstore = ")
(T / "boards/nostore").mkdir(); (T / "boards/nostore/stackshot.toml").write_text(toml_of(T / "boards/nostore").replace(f"{T}/boards/nostore/store", f"{T}/boards/nostore/missing"))
theirs({"infra-eng": {"role": "front", "project": "projects/dev"}}); PR._roles_sync(now=t + 340)
check("3: a broken board and a board with no store beside it stop nothing: the readable one is still merged", mine()["sessions"].get("infra-eng") == {"role": "front", "project": "projects/dev"} and set(mine()["sessions"]) - set(own) == {"infra-eng"}, list(mine()["sessions"]))

# ---- 4. only roles.json is read
(dev / "brain/projects").mkdir(parents=True, exist_ok=True)
(dev / "store/project-record.json").write_text(json.dumps({"projects": {"x": {"page": "projects/dev", "agents": {"only-in-record": "talks"}}}}))
(dev / "store/a/1.json").write_text(json.dumps({"id": "1", "subject": "[home] only-in-item", "status": "open", "metadata": {"owner": "only-in-item"}}))
PR._roles_sync(now=t + 350)
check("4: a name only in the second board's record or an item of it is not merged (its roles-own.json is the one thing read)", not ({"only-in-record", "only-in-item"} & set(mine()["sessions"])), list(mine()["sessions"]))

# ---- 5. the one-board check still sees the overlap
(main / "store/project-record.json").write_text(json.dumps({"projects": {"m": {"page": "projects/mine", "agents": {"home-shared": "talks"}}}}))
(dev / "store/project-record.json").write_text(json.dumps({"projects": {"x": {"page": "projects/dev", "agents": {"home-shared": "talks"}}}}))
got = B.agent_boards(B.listing()[0])
check("5: an agent on the record of both boards is still listed under both (board-check reports it)", {b for b, _ in got.get("home-shared", [])} == {"main", "dev"}, got)

# ---- 6. three boards: the own-entries file, and the age cutoff
dev2 = T / "boards/dev2"
for d in ("store/a", "state", "brain/projects", "secrets", "touch"): (dev2 / d).mkdir(parents=True)
(dev2 / "store/next-id").write_text("10"); (dev2 / "store/anchors.json").write_text("{}"); (dev2 / "stackshot.toml").write_text(toml_of(dev2), encoding="utf-8")
def put(root, name, sessions, age=0.0):
    f = root / "state" / name; f.write_text(json.dumps({"generated": "2026-12-03T00:00:00Z", "sessions": sessions})); os.utime(f, (time.time() - age,) * 2); return f
for root in (dev, dev2):
    for gone in ("roles.json", "roles-own.json"): (root / "state" / gone).unlink(missing_ok=True)
put(dev, "roles-own.json", {"infra-eng": {"role": "front", "project": "projects/dev"}})
put(dev2, "roles-own.json", {"ops-eng": {"role": "front", "project": "projects/dev2"}})
put(dev, "roles.json", {"infra-eng": {"role": "front", "project": "projects/dev"}, "ops-eng": {"role": "front", "project": "projects/dev2"}, "ghost-eng": {"role": "front", "project": "projects/gone"}})
put(dev2, "roles.json", {"ops-eng": {"role": "front", "project": "projects/dev2"}, "ghost-eng": {"role": "front", "project": "projects/gone"}})
PR._roles_sync(now=t + 400)
S = mine()["sessions"]
check("6: the own files of both other boards are merged", S.get("infra-eng") == {"role": "front", "project": "projects/dev"} and S.get("ops-eng") == {"role": "front", "project": "projects/dev2"}, list(S))
check("6: an agent that is only in another board's merged roles.json (it dropped the agent) is not brought back", "ghost-eng" not in S, list(S))
OWN = main / "state/roles-own.json"
check("6: this board publishes its own entries apart, with none of the others' names", OWN.exists() and json.loads(OWN.read_text())["sessions"] == own, OWN.read_text() if OWN.exists() else "no file")
put(dev2, "roles-own.json", {"ops-eng": {"role": "front", "project": "projects/dev2"}}, age=30 * 60)
PR._roles_sync(now=t + 410)
check("6: an own file 30 minutes old still counts", "ops-eng" in mine()["sessions"], list(mine()["sessions"]))
put(dev2, "roles-own.json", {"ops-eng": {"role": "front", "project": "projects/dev2"}}, age=2 * 3600)
PR._roles_sync(now=t + 420)
check("6: an own file over an hour old (a board that retired) adds nothing", "ops-eng" not in mine()["sessions"] and "infra-eng" in mine()["sessions"], list(mine()["sessions"]))

# ---- 7. a board with no folder for main: [board_create] main_state names the folder that holds main's roles-own.json
from stackshot.core import config as _cfg
nofolders = T / "empty-boards"; nofolders.mkdir()
other_main = T / "other-main/state"; other_main.mkdir(parents=True)           # the state folder of a board this board has no folder for (its roles-own.json by path)
BC = _cfg.CFG.setdefault("board_create", {}); BC["boards_dir"] = str(nofolders)  # nothing in boards_dir: the board of 2 to 6 is not listed any more
MF = other_main / "roles-own.json"
def main_file(sessions, age=0.0):
    MF.write_text(json.dumps({"generated": "2026-12-03T00:00:00Z", "sessions": sessions, "ids": {"far-eng": "id-far"}})); os.utime(MF, (time.time() - age,) * 2)
FAR = {"far-eng": {"role": "front", "project": "projects/far"}, "home-shared": {"role": "back", "project": "projects/far"}}
main_file(FAR)
BC.pop("main_state", None); PR._roles_sync(now=t + 500)
check("7: main_state unset → nothing of that folder is read", mine()["sessions"] == own, list(mine()["sessions"]))
BC["main_state"] = str(other_main); PR._roles_sync(now=t + 510)
S = mine()["sessions"]
check("7: main_state set → a name only that file holds is added, as written, with its id", S.get("far-eng") == FAR["far-eng"] and mine().get("ids", {}).get("far-eng") == "id-far", mine())
check("7: …a name both hold keeps this board's entry, and this board's other entries are as they were", S["home-shared"] == own["home-shared"] and all(S[n] == own[n] for n in own) and set(S) - set(own) == {"far-eng"}, S)
BC["main_state"] = str(T / "no-such-folder"); PR._roles_sync(now=t + 520)
check("7: main_state naming a folder that does not exist adds nothing and breaks nothing", mine()["sessions"] == own, list(mine()["sessions"]))
BC["main_state"] = str(main / "state"); PR._roles_sync(now=t + 530)
check("7: main_state naming this board's own state folder adds nothing", mine()["sessions"] == own, list(mine()["sessions"]))
BC["main_state"] = str(other_main); main_file(FAR, age=2 * 3600); PR._roles_sync(now=t + 540)
check("7: a file over an hour old is skipped", mine()["sessions"] == own, list(mine()["sessions"]))
MF.unlink(); PR._roles_sync(now=t + 550)
check("7: a missing file is skipped without a crash", mine()["sessions"] == own, list(mine()["sessions"]))
MF.write_text("{ not json"); PR._roles_sync(now=t + 560)
check("7: a file that is not JSON is skipped", mine()["sessions"] == own, list(mine()["sessions"]))

print(f"{len(ran) - len(fails)}/{len(ran)} checks passed")
sys.exit(1 if fails else 0)
