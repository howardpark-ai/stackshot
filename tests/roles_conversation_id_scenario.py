"""Scenario test: roles.json carries each session's conversation id beside its name.

sala's session list gives every session an `id`; a reader that has a conversation id (not a name) can then look the session up in roles.json. The id is an additive field of the
entry (`"id"`), left out whenever sala is not read, and never invented. Covered:

  1  ids_of: every name and alias of a row maps to the row's id; a row with no id, or no name, adds nothing; a name two rows hold keeps the row that is not retired; no rows (sala
     unreadable) give None, and junk rows never raise
  2  file_roles with ids: a listed name carries its id, an alias of a live session too, a name with no id carries none; no ids (None) is exactly the output without the argument
  3  a session renamed by hand: the new name's copy of the old entry carries the new name's own id, never the old name's
  4  one roles build writes the ids into roles.json from the one `sala sessions` read, and with sala unreadable no entry carries an id

A fake `sala` script stands in for the real one (STACKSHOT_SALA); fixture pages, no network.    tests/run-suite roles_conversation_id        → exit 0 / 1"""
import importlib.util, json, os, re, sys, pathlib, logging, stat
SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _scratch, _instance
tmp = _scratch.mkdtemp(prefix="rolesconvid-"); T = pathlib.Path(tmp)       # removed, and locked while this runs, by _scratch
toml = _instance.apply(_instance.base_toml(), owner=True)
toml = toml.replace('session_links = "~/.local/state/salamander/fleet"', 'session_links = ""', 1); assert 'session_links = ""' in toml
for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"),
                 ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"), ("project_touch", f"{tmp}/touch"), ("rules", f"{tmp}/RULES.md"), ("timezone", "Asia/Dubai")):
    toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
toml, n = re.subn(r'(?m)^prefixes = .*$', 'prefixes = ["[work] ", "[home] "]', toml); assert n == 1
(T / "stackshot.toml").write_text(toml, encoding="utf-8")
(T / "RULES.md").write_text("# rules\n\n" + "- a rule the connector serves, long enough to count as a rulebook.\n" * 20, encoding="utf-8")
os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off", STACKSHOT_FLEET_DIR=f"{tmp}/fleet"); os.environ.pop("STACKSHOT_URL", None)
os.environ.pop("CLAUDE_CODE_SESSION_ID", None)
for d in ("store/a", "fleet/a", "state/anchor-hub", "brain/projects", "brain/infra", "secrets", "bin", "links"): (T / d).mkdir(parents=True)
(T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "testbox", "claude": "1.0.0"}))
(T / "fleet/a/sessions.json").write_text("{}")
(T / "store/next-id").write_text("10"); (T / "store/anchors.json").write_text("{}")

# the fake sala: mode and the rows come from files beside it; every call is counted
FAKE = T / "bin/sala"
FAKE.write_text(f"""#!/usr/bin/env python3
import json, sys
d = {str(T / "bin")!r}
open(d + "/calls", "a").write("x")
if open(d + "/mode").read().strip() == "fail": sys.exit(3)
print(json.dumps({{"schema": 1, "sessions": json.load(open(d + "/rows.json"))}}))
""", encoding="utf-8")
FAKE.chmod(FAKE.stat().st_mode | stat.S_IXUSR)
def sala(rows, mode="ok"):
    (T / "bin/mode").write_text(mode); (T / "bin/rows.json").write_text(json.dumps(rows)); (T / "bin/calls").write_text("")
calls = lambda: len((T / "bin/calls").read_text())
os.environ["STACKSHOT_SALA"] = str(FAKE)
def page(rel, front):
    q = T / "brain" / rel; q.parent.mkdir(parents=True, exist_ok=True); q.write_text("---\n" + front + "\n---\n\n# x\n", encoding="utf-8")
page("projects/one.md", "type: project\ntitle: One\ndisplay-name: home-one\nagents:\n  home-one-main: talks to the owner\n  home-one-old: the line nobody edited\nstatus: active")
page("projects/two.md", "type: project\ntitle: Two\ndisplay-name: home-two\nagents:\n  home-two-main: talks to the owner\n  home-two-noid: has no id\nstatus: active")
page("projects/hand.md", "type: project\ntitle: Hand\ndisplay-name: home-hand-page\nagents:\n  home-hand-main: talks to the owner\nstatus: active")
sys.path.insert(0, STACK); logging.disable(logging.INFO)
fails = []; ran = []
def check(name, cond, got=None):
    ran.append(name)
    if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:700]}" if got is not None else ""))
from stackshot.projects import pages as p; from stackshot.anchors import anchors as A; from stackshot.fleet import renamed_agents as RA
from stackshot.fleet import clients as C
C._links_dir = lambda: T / "links"
from stackshot.projects import project_registry as PR
p.cmd_registry(quiet=True)

ROWS = [{"name": "home-one-main", "id": "id-one", "state": "live", "aliases": ["home-one-old"]},
        {"name": "home-two-main", "id": "id-two", "state": "live", "aliases": []},
        {"name": "home-two-noid", "state": "live", "aliases": []},
        {"name": "home-dup", "id": "id-dup-gone", "state": "retired", "aliases": []},
        {"name": "home-dup", "id": "id-dup-live", "state": "live", "aliases": []},
        {"name": "home-hand", "id": "id-hand", "state": "live", "aliases": []},
        {"name": "home-hand-main", "id": "id-hand-main", "state": "live", "aliases": []}]

# ---- 1. ids_of
got = A.ids_of(ROWS)
check("1: a name and every alias of a row map to the row's id", got.get("home-one-main") == "id-one" and got.get("home-one-old") == "id-one" and got.get("home-two-main") == "id-two", got)
check("1: a row with no id adds nothing", "home-two-noid" not in got, got)
check("1: a name two rows hold keeps the row that is not retired, whichever comes first", got.get("home-dup") == "id-dup-live" and A.ids_of(ROWS[3:5][::-1]).get("home-dup") == "id-dup-live", got)
check("1: no rows (sala unreadable) give None, no rows at all give {}", A.ids_of(None) is None and A.ids_of([]) == {})
check("1: junk rows never raise and add nothing", A.ids_of(["junk", None, {"name": ""}, {"name": "x", "id": 5}, {"name": "y", "id": "id-y", "aliases": "z"}]) == {"y": "id-y"})

A_ROW = {"name": "home-a", "id": "id-a", "state": "live", "aliases": ["home-reused"]}
B_ROW = {"name": "home-reused", "id": "id-b", "state": "live", "aliases": []}
check("1: a name keeps its own row's id when another row lists it as an alias (alias row first)", A.ids_of([A_ROW, B_ROW]).get("home-reused") == "id-b", A.ids_of([A_ROW, B_ROW]))
check("1: …and with the name's row first", A.ids_of([B_ROW, A_ROW]).get("home-reused") == "id-b", A.ids_of([B_ROW, A_ROW]))
check("1: …the alias holder keeps its own name", A.ids_of([A_ROW, B_ROW]).get("home-a") == "id-a" and A.ids_of([B_ROW, A_ROW]).get("home-a") == "id-a")
check("1: an alias no row holds as a name still maps to its row", A.ids_of([A_ROW]).get("home-reused") == "id-a", A.ids_of([A_ROW]))
check("1: a retired name holder still beats a live alias holder", A.ids_of([A_ROW, {**B_ROW, "state": "retired"}]).get("home-reused") == "id-b")
AL_GONE = {"name": "home-p", "id": "id-p-gone", "state": "retired", "aliases": ["home-old"]}
AL_LIVE = {"name": "home-q", "id": "id-q-live", "state": "live", "aliases": ["home-old"]}
check("1: two rows aliasing one old name: the row not retired wins, whichever comes first", A.ids_of([AL_GONE, AL_LIVE]).get("home-old") == "id-q-live" and A.ids_of([AL_LIVE, AL_GONE]).get("home-old") == "id-q-live")
check("1: two live rows aliasing one old name: the first wins", A.ids_of([AL_LIVE, {**AL_LIVE, "name": "home-r", "id": "id-r"}]).get("home-old") == "id-q-live")

# ---- 2. file_roles with ids
reg = A.registry(); live = {n for r in ROWS for n in [r["name"], *r["aliases"]]}
plain = A.file_roles(reg, live, {})
withid = A.file_roles(reg, live, {}, None, got)
check("2: a listed name carries its id", withid["home-one-main"].get("id") == "id-one" and withid["home-two-main"].get("id") == "id-two", withid.get("home-one-main"))
check("2: an alias of a live session carries the session's id", withid["home-one-old"].get("id") == "id-one", withid.get("home-one-old"))
check("2: a name with no id carries none", "id" not in withid["home-two-noid"], withid["home-two-noid"])
check("2: nothing else changes: with the id taken out every entry is the entry without ids", {n: {k: v for k, v in e.items() if k != "id"} for n, e in withid.items()} == plain)
check("2: no ids (None) is exactly the output without the argument, with and without the roster path", A.file_roles(reg, live, {}, None, None) == plain and not any("id" in e for e in plain.values()))
check("2: ids {} adds nothing", A.file_roles(reg, live, {}, None, {}) == plain)
sr = A.session_roles(reg, live, {}, got)
check("2: session_roles takes the ids too", sr["home-one-main"].get("id") == "id-one" and "id" not in sr["home-two-noid"], sr.get("home-one-main"))

# ---- 3. a session renamed by hand
ren = A.file_roles(reg, live | {"home-hand"}, {"home-hand-main": "home-hand"}, None, got)
check("3: with the rename given, the copy under the new name carries the new name's id", ren["home-hand"].get("id") == "id-hand" and ren["home-hand-main"].get("renamed_to") == "home-hand" and ren["home-hand-main"].get("id") == "id-hand-main", (ren.get("home-hand"), ren.get("home-hand-main")))
only_old = A.file_roles(reg, live | {"home-hand"}, {"home-hand-main": "home-hand"}, None, {"home-hand-main": "id-hand-main"})
check("3: a new name with no id of its own gets none (the old name's id is never copied over)", "id" not in only_old["home-hand"] and only_old["home-hand-main"].get("id") == "id-hand-main", only_old.get("home-hand"))

# ---- 4. a roles build
RJ = T / "state/roles.json"
sala(ROWS)
check("4: a roles build writes the file", PR._roles_sync(now=1_800_000_000.0) is True and RJ.exists())
S = json.loads(RJ.read_text())["sessions"]
check("4: the entries carry the ids of the rows the build read", S["home-one-main"].get("id") == "id-one" and S["home-one-old"].get("id") == "id-one" and S["home-two-main"].get("id") == "id-two", S.get("home-one-main"))
check("4: a name with no id carries none", "id" not in S["home-two-noid"], S.get("home-two-noid"))
check("4: sala is read once per build", calls() == 1, calls())
sala(ROWS, mode="fail")
check("4: sala unreadable: the file is rewritten with no id and no live flag on any entry", PR._roles_sync(now=1_800_000_100.0) is True, None)
S = json.loads(RJ.read_text())["sessions"]
check("4: …no entry carries an id", S and not any("id" in e for e in S.values()), [n for n, e in S.items() if "id" in e])

print(("ok" if not fails else "FAILED") + f": roles conversation id scenario, {len(ran)} checks" + (f", {len(fails)} failed" if fails else "")); sys.stdout.flush(); os._exit(1 if fails else 0)
