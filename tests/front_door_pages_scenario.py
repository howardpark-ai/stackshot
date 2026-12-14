"""Scenario test for the front agent's door on the project pages and the board's own agents - fixture data, no live store, no network, no server.

While `[front] back` is set, the board's front agent (`[front] agent`) takes no background place: not a background entry of a project's agents map, not its `lead` or `builder` role, not the board's builder or audit
agent. Its own front entry and the board's `front` field stand (that is what makes it the front). Each refusal is a 400 that names the back session, with the same text the item fields give.

Covers (the settings are read from a file with a `[front]` table; the record and the pages are the fixture's own):
  1. agent_add: the front agent as a background agent is refused, as a front agent it is listed, another name is listed as a background agent, and the back session too.
  2. agent_background: turning the listed front agent into a background agent is refused.
  3. agent_role: a background entry that already names the front agent (listed before `back` was set) is refused a `lead` or `builder` role; another agent takes one.
  4. board_set: the front agent as the board's builder or audit agent is refused, as its `front` it is stored, the back session is stored as builder.
  5. No `back`: none of it is refused.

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

check("0 the page verbs reach the door text through the hook service/projects.py installs", pv.DOOR_REFUSAL == _front_turn.door_refusal)

print(f"front_door_pages: {len(ran) - len(fails)} of {len(ran)} checks passed")
sys.exit(1 if fails else 0)
