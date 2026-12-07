"""Scenario test: an agent belongs to exactly one board, refused at write time by agent_add.

Same two real boards as roles_all_boards (this board and a second one in its boards_dir); the second board's project record stands for the agents it lists.

  1  same board   adding an agent to a project of this board, and the same agent again, works
  2  other board  adding an agent that is listed on a project of another board is refused (409) with a message that names the agent, that board, and the fix (agent-retire there, or another name);
                  the name is matched without case, and nothing is written to this board's record
  3  not a clash  an agent retired on the other board (gone from its map), one on an archived project there, and one whose roles entry there carries renamed_to, are each added
  4  padded name   a name with spaces round it is the same agent: refused when the other board lists it, and the same entry (not a second one) when this board does
  5  roles file    the other board's roles-own.json missing, not JSON, or with `sessions` not an object says nothing of a rename, so the project record's listing stands: refused (409)
  6  record file   the other board's project record missing or not JSON lists nobody (a board that cannot be read lists nobody): the agent is added

    tests/run-suite agent_one_board        -> exit 0 / 1"""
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


sys.path.insert(0, STACK); logging.disable(logging.INFO)
fails = []; ran = []
def check(name, cond, got=None):
    ran.append(name)
    if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:700]}" if got is not None else ""))

from stackshot.core import boards
from stackshot.projects import pages as p
from stackshot.projects import project_verbs as pv
p.cmd_registry(quiet=True)
RECORD = main / "store/project-record.json"; DREC = dev / "store/project-record.json"
def err(fn):
    try: fn(); return None, ""
    except pv.VerbError as e: return e.status, str(e)
def put_dev(agents, status="active"): DREC.write_text(json.dumps({"projects": {"x": {"page": "projects/dev", "name": "dev", "status": status, "agents": agents}}}))

pv.create("home-mine", "home", io=None)
pv.agent_add("home-mine", "home-mine-main", True, "talks")
put_dev({"infra-eng": {"front": True, "mandate_line": "builds"}})

# ---- 1. same board
check("1: an agent of no other board is added", pv.agent_add("home-mine", "home-mine-doc", False, "writes")["changed"] is True)
check("1: the same agent again changes nothing", pv.agent_add("home-mine", "home-mine-doc", False, "writes")["changed"] is False)

# ---- 2. other board
before = RECORD.read_bytes()
for nm in ("infra-eng", "INFRA-ENG"):
    st, msg = err(lambda: pv.agent_add("home-mine", nm, True, "builds too"))
    check(f"2: {nm} (listed on the other board) is refused with 409", st == 409, (st, msg))
    check(f"2: …the message names the agent, the board, the project and the fix", nm.lower() in msg.lower() and "dev" in msg and "projects/dev" in msg and "agent-retire" in msg and "another name" in msg, msg)
check("2: …and nothing was written", RECORD.read_bytes() == before)

# ---- 3. not a clash
put_dev({})
check("3: an agent retired on the other board is added", pv.agent_add("home-mine", "infra-eng", True, "builds")["changed"] is True)
pv.agent_retire("home-mine", "infra-eng")
put_dev({"old-eng": {"front": True, "mandate_line": "x"}}, status="archived")
check("3: an agent on an archived project of the other board is added", pv.agent_add("home-mine", "old-eng", True, "x")["changed"] is True)
pv.agent_retire("home-mine", "old-eng")
put_dev({"was-eng": {"front": True, "mandate_line": "x"}})
(dev / "state" / boards.ROLES_FILE).write_text(json.dumps({"sessions": {"was-eng": {"role": "front", "renamed_to": "now-eng"}}}))
check("3: an agent the other board renamed (renamed_to) is added", pv.agent_add("home-mine", "was-eng", True, "x")["changed"] is True)

# ---- 4. a padded name
put_dev({"pad-eng": {"front": True, "mandate_line": "builds"}})
before = RECORD.read_bytes()
st, msg = err(lambda: pv.agent_add("home-mine", " pad-eng ", True, "builds too"))
check("4: a padded name listed on the other board is refused with 409", st == 409, (st, msg))
check("4: …and nothing was written", RECORD.read_bytes() == before)
r1 = pv.agent_add("home-mine", " home-mine-pad ", False, "pads")
check("4: a padded name is listed stripped", r1["name"] == "home-mine-pad" and r1["changed"] is True, r1)
check("4: the same name unpadded is the same entry", pv.agent_add("home-mine", "home-mine-pad", False, "pads")["changed"] is False)
check("4: …and so is another padding", pv.agent_add("home-mine", "  home-mine-pad", False, "pads")["changed"] is False)
pv.agent_retire("home-mine", "home-mine-pad")
# the other verbs that take an agent name, given it padded
pv.agent_add("home-mine", "home-mine-pad", False, "pads")
check("4: agent_mandate finds a padded name", err(lambda: pv.agent_mandate("home-mine", " home-mine-pad ", "pads more"))[0] is None)
check("4: agent_rename finds a padded old name", err(lambda: pv.agent_rename("home-mine", " home-mine-pad ", "home-mine-pad2"))[0] is None)
check("4: agent_retire finds a padded name", pv.agent_retire("home-mine", " home-mine-pad2 ")["result"] == "line removed")


def err_any(fn):
    try: fn(); return None, ""
    except pv.VerbError as e: return e.status, str(e)
    except Exception as e: return type(e).__name__, str(e)       # a swallow that no longer swallows shows as a failing check, not a crash of the suite


# ---- 5. the other board's roles-own.json cannot be read: its record still lists the agent, so the agent is refused
put_dev({"keep-eng": {"front": True, "mandate_line": "builds"}})
RO = dev / "state" / boards.ROLES_FILE
for label, setup in (("missing", lambda: RO.unlink(missing_ok=True)),
                     ("not JSON", lambda: RO.write_text("{not json")),
                     ("empty", lambda: RO.write_text("")),
                     ("no sessions key", lambda: RO.write_text("{}")),
                     ("sessions a list", lambda: RO.write_text('{"sessions": ["keep-eng"]}')),
                     ("sessions null", lambda: RO.write_text('{"sessions": null}')),
                     ("document a list", lambda: RO.write_text("[]")),
                     ("entry not an object", lambda: RO.write_text('{"sessions": {"keep-eng": "renamed"}}'))):
    setup(); before = RECORD.read_bytes()
    st, msg = err_any(lambda: pv.agent_add("home-mine", "keep-eng", True, "builds too"))
    check(f"5: roles file {label}: the agent is refused with 409", st == 409 and "dev" in msg, (st, msg))
    check(f"5: roles file {label}: …and nothing was written", RECORD.read_bytes() == before)

# ---- 6. the other board's project record cannot be read: it lists nobody
for label, setup in (("missing", lambda: DREC.unlink(missing_ok=True)), ("not JSON", lambda: DREC.write_text("{not json")), ("not an object", lambda: DREC.write_text("[]"))):
    setup()
    st, msg = err_any(lambda: pv.agent_add("home-mine", "rec-eng", True, "builds"))
    check(f"6: record {label}: the agent is added", st is None, (st, msg))
    pv.agent_retire("home-mine", "rec-eng")

print(f"{len(ran) - len(fails)}/{len(ran)} checks passed")
sys.exit(1 if fails else 0)
