"""Scenario test for the front agent's door on the project pages and the board's own agents - fixture data, no live store, no network, no server.

While `[front] back` is set, the board's front agent (`[front] agent`) takes no background place: not a background entry of a project's agents map, not its `lead` or `builder` role, not the board's builder or audit
agent. Its own front entry and the board's `front` field stand (that is what makes it the front). Each refusal is a 400 that names the back session, with the same text the item fields give.

Covers (the settings are read from a file with a `[front]` table; the record and the pages are the fixture's own):
  1. agent_add: the front agent as a background agent is refused, as a front agent it is listed, another name is listed as a background agent, and the back session too.
  2. agent_background: turning the listed front agent into a background agent is refused.
  3. agent_role: a background entry that already names the front agent (listed before `back` was set) is refused a `lead` or `builder` role; another agent takes one.
  4. board_set: the front agent as the board's builder or audit agent is refused, as its `front` it is stored, the back session is stored as builder.
  5. No `back`: none of it is refused.
  6. The command line installs the hook; every importer of the page verbs that names a guarded verb installs it too (agent_rename included), and roles_migrate installs it for a writer it is handed as well as for its own.
  7. agent_rename: a background entry renamed to the front agent's name is refused, and so is a rename that carries the board's builder or audit agent field onto it; any other rename, and a front entry, go through.
  8. A hand edit of a page's `agents:` block (a write through the brain tools, not through the verbs) that lists the front agent as a background agent is not read: the registry row, the entry derived from the page and the project's listing carry none of it.

    tests/run-suite front_door_pages   -> exit 0 / 1"""
import json, logging, os, pathlib, re, sys
SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _scratch, _instance
tmp = _scratch.mkdtemp(prefix="frontdoorpages-"); T = pathlib.Path(tmp)
FRONT, BACK, BUILD, OTHER = "other-front-agent", "dev-back-session", "dev-builder", "dev-helper"
toml = _instance.apply(_instance.base_toml())
toml = toml.replace('session_links = "~/.local/state/salamander/fleet"', 'session_links = ""', 1); assert 'session_links = ""' in toml   # never the host's fleet store
for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"),
                 ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"), ("project_touch", f"{tmp}/touch"), ("rules", f"{tmp}/RULES.md"), ("timezone", "UTC")):
    toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
toml, n = re.subn(r'(?m)^prefixes = .*$', 'prefixes = ["[work] ", "[home] "]', toml); assert n == 1
toml, n = re.subn(r'(?m)^transcripts = .*$', f'transcripts = ["{tmp}/transcripts"]', toml); assert n == 1   # never the host's transcripts
for key, val in (("agent", FRONT), ("back", BACK)):
    toml, n = re.subn(rf'(?m)^{key} = ""', f'{key} = "{val}"', toml, count=1); assert n == 1, key
(T / "stackshot.toml").write_text(toml, encoding="utf-8")
(T / "RULES.md").write_text("# rules\n\n" + "- a rule the connector serves, long enough to count as a rulebook.\n" * 20, encoding="utf-8")
os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off", STACKSHOT_FLEET_DIR=f"{tmp}/fleet"); os.environ.pop("STACKSHOT_URL", None)
os.environ.pop("CLAUDE_CODE_SESSION_ID", None)
for d in ("store/a", "fleet/a", "state/cache", "brain/projects", "secrets"): (T / d).mkdir(parents=True)
(T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "testbox", "claude": "1.0.0"}))
NAMES = (FRONT, BACK, BUILD, OTHER, "dev-main")
(T / "fleet/a/sessions.json").write_text(json.dumps({f"00000000-0000-4000-8000-0000000000{i:02d}": {"name": n, "machine": "a", "url": "", "seen": "x"} for i, n in enumerate(NAMES, 1)}))
(T / "store/next-id").write_text("40"); (T / "store/anchors.json").write_text("{}")
def page(key, agents=""):
    (T / f"brain/{key}.md").parent.mkdir(parents=True, exist_ok=True)
    (T / f"brain/{key}.md").write_text(f"---\ntype: project\ntitle: {key[9:].title()}\n" + (f"agents:\n{agents}\n" if agents else "") + "status: active\n---\n\n# x\n", encoding="utf-8")
page("projects/one", "  dev-main: talks to the owner about one\n  background:\n    dev-helper: helps")
page("projects/two", "  dev-main: talks to the owner about two\n  background:\n    dev-helper: helps")
page("projects/three", "  dev-main: talks to the owner about three")
page("projects/four", "  dev-main: talks to the owner about four")
sys.path.insert(0, STACK); logging.disable(logging.INFO)
fails = []; ran = []
def check(name, cond, got=None):
    ran.append(name)
    if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:900]}" if got is not None else ""))

from stackshot.web import server, wiring  # noqa: F401  (installs the hooks)
from stackshot.projects import pages, project_verbs as pv
from stackshot.core import board_fields as BF, config as C
from stackshot.service import front_turn as _front_turn
pages.cmd_registry(quiet=True)
_front_turn.door_alive = lambda b: True
def refused(fn):
    try:
        fn(); return None
    except pv.VerbError as e:
        return e
def door_text(e): return e is not None and e.status == 400 and FRONT in str(e.message) and BACK in str(e.message) and "front agent" in str(e.message)
def listed(project):
    return pv.one(project)["agents"]

# ---- 1. agent_add
e = refused(lambda: pv.agent_add("projects/one", FRONT, False, "helps", by="cli"))
check("1: the front agent as a background agent is refused, naming the back session", door_text(e), e and e.message)
check("1: nothing was listed", FRONT not in listed("projects/one"))
r = pv.agent_add("projects/one", OTHER + "-2", False, "helps too", by="cli")
check("1: another background agent is listed", r["changed"] and OTHER + "-2" in listed("projects/one"), r)
r = pv.agent_add("projects/one", BACK, False, "stands at the door", by="cli")
check("1: the back session is listed as a background agent", r["changed"] and BACK in listed("projects/one"), r)
r = pv.agent_add("projects/three", FRONT, True, "talks to the owner", by="cli")
check("1: the front agent is listed as a front agent", r["changed"] and listed("projects/three")[FRONT]["front"] is True, r)

# ---- 2. agent_background
e = refused(lambda: pv.agent_background("projects/three", FRONT, by="cli"))
check("2: turning the listed front agent into a background agent is refused", door_text(e), e and e.message)
check("2: it stays a front agent", listed("projects/three")[FRONT]["front"] is True)
r = pv.agent_background("projects/three", "dev-main", by="cli")
check("2: another front agent may still turn into a background agent", r["changed"] and listed("projects/three")["dev-main"]["front"] is False, r)

# ---- 3. agent_role: an entry listed before `back` was set
real = C.get
C.get = lambda *k, **kw: "" if k == ("front", "back") else real(*k, **kw)
try:
    pv.agent_add("projects/two", FRONT, False, "listed before the door", by="cli")
finally:
    C.get = real
check("3: the entry was listed while no back session was set", FRONT in listed("projects/two") and listed("projects/two")[FRONT]["front"] is False)
for role in ("lead", "builder"):
    e = refused(lambda: pv.agent_role("projects/two", FRONT, role, by="cli"))
    check(f"3: the front agent as {role} is refused, naming the back session", door_text(e), e and e.message)
r = pv.agent_role("projects/two", "dev-helper", "builder", by="cli")
check("3: another background agent takes the builder role", r["changed"] and listed("projects/two")["dev-helper"]["role"] == "builder", r)

# ---- 4. board_set
for field in ("builder", "audit_agent"):
    e = refused(lambda: pv.board_set(field, FRONT, by="cli"))
    check(f"4: the front agent as the board's {field} is refused, naming the back session", door_text(e), e and e.message)
check("4: the record stored nothing", BF.fields() == {}, BF.fields())
r = pv.board_set("front", FRONT, by="cli")
check("4: the front agent is stored as the board's front", r["changed"] and BF.get("front") == FRONT, r)
r = pv.board_set("builder", BACK, by="cli")
check("4: the back session is stored as the board's builder", r["changed"] and BF.get("builder") == BACK, r)
r = pv.board_set("builder", "", by="cli")
check("4: a field is taken off as before", r["changed"] and BF.get("builder") == "", r)

# ---- 5. no back session
C.get = lambda *k, **kw: "" if k == ("front", "back") else real(*k, **kw)
try:
    r = pv.board_set("builder", FRONT, by="cli")
    check("5: no back session: the front agent may be the board's builder", r["changed"] and BF.get("builder") == FRONT, r)
    r = pv.agent_add("projects/one", FRONT, False, "listed with no door", by="cli")
    check("5: no back session: the front agent may be listed as a background agent", r["changed"], r)
finally:
    C.get = real

check("0 the page verbs reach the door text through the hook the server installs", pv.DOOR_REFUSAL == _front_turn.door_refusal)

# ---- 6. the command line reaches the same refusal: an entry point that starts bare must install the hook itself
import argparse
from stackshot.tools import project as _cli
def cli_ns(**kw):
    base = dict(cmd="agent-add", by="cli", dry_run=True, project="projects/four", name=FRONT, front=False, mandate="helps", surface="", role="", field="builder", mandate_line="", keeper="", moving_from=None)
    base.update(kw); return argparse.Namespace(**base)
def bare():
    pv.DOOR_REFUSAL = lambda field, names: ""        # a process that never imported service/projects
bare()
e = refused(lambda: _cli.run(cli_ns()))
check("6 tools/project.py agent-add of the front agent as a background agent is refused with the back session named, from a bare process", door_text(e), e and e.message)
check("6 …and the CLI installed the hook it reached", pv.DOOR_REFUSAL == _front_turn.door_refusal)
bare()
e = refused(lambda: _cli.run(cli_ns(cmd="board-set", name=FRONT)))
check("6 tools/project.py board-set builder = the front agent is refused from a bare process", door_text(e), e and e.message)
bare()
from stackshot.tools import roles_migrate as _rm
_rm.apply([])                                   # no rows: it takes the default writer
check("6 roles_migrate installs the hook when it takes its default writer", pv.DOOR_REFUSAL == _front_turn.door_refusal)
bare()
_rm.apply([], write=lambda *a, **k: None)       # a writer handed in: the verbs it calls (or a later default) still need the hook
check("6 roles_migrate installs the hook when it is handed a writer", pv.DOOR_REFUSAL == _front_turn.door_refusal)

# ---- 7. every module that imports project_verbs and names one of the four guarded verbs installs the hook (or is the server's service/projects.py, which does)
PKG = pathlib.Path(STACK) / "stackshot"
GUARDED = re.compile(r"\b(agent_add|agent_background|agent_role|agent_rename|board_set)\b")
IMPORTS = re.compile(r"^\s*(from stackshot\.projects import [^\n]*\bproject_verbs\b|from stackshot\.projects\.project_verbs import|import stackshot\.projects\.project_verbs)", re.M)
bare_ones = []; importers = []
for f in sorted(PKG.rglob("*.py")):
    src = f.read_text(encoding="utf-8")
    if f.name == "project_verbs.py" or not IMPORTS.search(src): continue
    importers.append(f.relative_to(PKG).as_posix())
    if GUARDED.search(src) and "install_door()" not in src and f.name != "front_turn.py": bare_ones.append(f.relative_to(PKG).as_posix())
check("7 every importer of project_verbs that names a guarded verb installs the door hook", not bare_ones, bare_ones)
check("7 the scan found the command line and the server importers", {"tools/project.py", "tools/roles_migrate.py", "service/projects.py"} <= set(importers), importers)

# ---- 8. agent_rename, on two board shapes: `[front] agent` set, and the front named only by the board's record
def tried(fn):
    try: return fn()
    except pv.VerbError as e: return {"changed": False, "error": str(e.message)}      # a step that sets the next one up: the checks after it say what failed
def shape(kind):
    """The settings of a board: `agent` set (the board's own settings file), or empty with the front stored in the record (the owner's main board)."""
    C.get = real if kind == "agent set" else (lambda *k, **kw: "" if k == ("front", "agent") else real(*k, **kw))
page("projects/six", "  dev-main: talks to the owner about six\n  background:\n    dev-helper: helps")
page("projects/seven", "  dev-solo: talks to the owner about seven")
pages.cmd_registry(quiet=True)
pv.board_set("front", FRONT, by="cli")
for kind in ("agent set", "record only"):
    shape(kind)
    try:
        e = refused(lambda: pv.agent_rename("projects/six", "dev-helper", FRONT, by="cli"))
        check(f"8 [{kind}] a background agent renamed to the front agent's name is refused, naming the back session", door_text(e), e and e.message)
        check(f"8 [{kind}] …and the entry keeps its old name", "dev-helper" in listed("projects/six") and FRONT not in listed("projects/six"), list(listed("projects/six")))
        r = tried(lambda: pv.agent_rename("projects/six", "dev-helper", "dev-helper-2", by="cli"))
        check(f"8 [{kind}] a background agent renamed to another name goes through", r["changed"] and "dev-helper-2" in listed("projects/six"), r)
        r = tried(lambda: pv.agent_rename("projects/six", "dev-helper-2", "dev-helper", by="cli"))
        check(f"8 [{kind}] …and back", r["changed"] and "dev-helper" in listed("projects/six"), r)
        r = tried(lambda: pv.agent_rename("projects/seven", "dev-solo", "dev-solo-2", by="cli"))
        check(f"8 [{kind}] a front entry renamed to another name goes through", r["changed"] and "dev-solo-2" in listed("projects/seven"), r)
        tried(lambda: pv.agent_rename("projects/seven", "dev-solo-2", "dev-solo", by="cli"))
        pv.board_set("builder", "dev-solo", by="cli")
        e = refused(lambda: pv.agent_rename("projects/seven", "dev-solo", FRONT, by="cli"))
        check(f"8 [{kind}] a rename that would carry the board's builder field onto the front agent is refused, naming the back session", door_text(e), e and e.message)
        check(f"8 [{kind}] …and the entry and the builder field stay", "dev-solo" in listed("projects/seven") and BF.get("builder") == "dev-solo", BF.fields())
        tried(lambda: pv.board_set("builder", "", by="cli"))
    finally:
        C.get = real

# ---- 9. a hand edit of a page's `agents:` block (the brain tools write the page file, not the verbs): the front agent listed there as a background agent is not read
for kind in ("agent set", "record only"):
    shape(kind)
    try:
        key = "projects/eight-" + kind.split()[0]
        page(key, "  dev-main: talks to the owner\n  background:\n    " + FRONT + ": helps\n    dev-helper: helps")
        page(key + "-f", "  " + FRONT + ": talks to the owner")
        pages.cmd_registry(quiet=True)
        fms = pages.read_pages()[0]
        row = pages.page_row(key, fms[key], fms)
        check(f"9 [{kind}] the registry row of the edited page does not list the front agent as a background agent", FRONT not in (row.get("agents") or {}) and FRONT not in (row.get("back_agents") or {}), row.get("agents"))
        check(f"9 [{kind}] …the other agents stay", "dev-main" in row.get("agents", {}) and "dev-helper" in row.get("back_agents", {}), row.get("agents"))
        ent = pv.derive_entry("", key, row, fms, None, "2026-01-01T00:00:00Z")
        check(f"9 [{kind}] the entry derived from it does not list the front agent", FRONT not in (ent.get("agents") or {}), ent.get("agents"))
        check(f"9 [{kind}] the project's listing does not show it", FRONT not in listed(key), list(listed(key)))
        fms = pages.read_pages()[0]
        row = pages.page_row(key + "-f", fms[key + "-f"], fms)
        check(f"9 [{kind}] a page that lists the front agent as a front agent is read as before", FRONT in (row.get("agents") or {}), row.get("agents"))
    finally:
        C.get = real
C.get = lambda *k, **kw: "" if k == ("front", "back") else real(*k, **kw)
try:
    fms = pages.read_pages()[0]; key = "projects/eight-agent"
    check("9 no back session: the page is read as before", FRONT in (pages.page_row(key, fms[key], fms).get("agents") or {}))
finally:
    C.get = real

print(f"front_door_pages: {len(ran) - len(fails)} of {len(ran)} checks passed")
sys.exit(1 if fails else 0)
