"""Scenario test: roles.json takes front, back and the project from the board's roster, and the page lists answer only for an agent the roster does not list. Fixture data, no sala, no network, no server process.

The roster and the page lists differ in two ways here: the roster leaves an archived project out, and it lists the agents of a project that has a record entry and no page.

  1  roster answers   an agent front on an archived page and background on an active one is background on the active one; an agent background on a page and front on a pageless project is front there;
                      a Slack agent the roster alone lists is front with its `surface`; no entry has a field the file did not have before
  2  not listed       an agent only an archived page lists keeps the page's answer, with one `roster fallback: roles <agent>: not-listed` line over two passes
  3  gates            session_roles(), which the server's gates read, still answers from the pages
  4  renamed          the new name of a renamed agent gets what the roster says of the old one
  5  no roster        a roster that cannot be built, or lists nobody, leaves the whole file as the pages give it, with one line over two passes

    tests/run-suite roles_file_roster      → exit 0 / 1"""
import contextlib, io, json, logging, os, pathlib, re, sys, time
SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _scratch, _instance
tmp = _scratch.mkdtemp(prefix="rolesfileroster-"); T = pathlib.Path(tmp)       # removed, and locked while this runs, by _scratch
os.environ["HOME"] = str(T / "home"); (T / "home").mkdir()
toml = _instance.apply(_instance.base_toml())
toml = toml.replace('session_links = "~/.local/state/salamander/fleet"', 'session_links = ""', 1); assert 'session_links = ""' in toml
for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"),
                 ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"), ("project_touch", f"{tmp}/touch"), ("rules", f"{tmp}/RULES.md"), ("timezone", "Asia/Dubai")):
    toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
(T / "stackshot.toml").write_text(toml, encoding="utf-8")
(T / "RULES.md").write_text("# rules\n\n" + "- a rule the connector serves, long enough to count as a rulebook.\n" * 20, encoding="utf-8")
os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off", STACKSHOT_FLEET_DIR=f"{tmp}/fleet", STACKSHOT_SALA=f"{tmp}/no-such-sala"); os.environ.pop("STACKSHOT_URL", None)
for d in ("store/a", "fleet/a", "state", "brain/projects", "secrets", "touch"): (T / d).mkdir(parents=True)
(T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "testbox", "claude": "1.0.0"}))
(T / "fleet/a/sessions.json").write_text("{}")
(T / "store/next-id").write_text("10"); (T / "store/anchors.json").write_text("{}")
MAIN, CLERK, MOVER, ATTIC, CHAT = "demo-shop-main", "demo-shop-clerk", "demo-shop-mover", "demo-attic-only", "demo-desk-chat"
DESK = "prj_%08x" % 0x2b000009
def page(key, status, agents):
    (T / f"brain/{key}.md").write_text(f"---\ntype: project\ntitle: {key[9:].title()}\nagents:\n{agents}\nstatus: {status}\n---\n\n# x\n", encoding="utf-8")
page("projects/shop", "active", f"  {MAIN}: talks to the member\n  background:\n    {CLERK}: keeps the books\n    {MOVER}: moves things")
page("projects/attic", "archived", f"  {MOVER}: talked about the attic\n  {ATTIC}: sorted the attic")

sys.path.insert(0, STACK); logging.disable(logging.INFO)
fails = []; ran = []
def check(name, cond, got=None):
    ran.append(name)
    if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:700]}" if got is not None else ""))

from stackshot.projects import pages as p
from stackshot.anchors import anchors as A
from stackshot.projects import project_registry as PR
from stackshot.projects import roster_read as RD
p.cmd_registry(quiet=True)
(T / "store/project-record.json").write_text(json.dumps({"projects": {DESK: {"name": "demo-desk", "agents": {
    CLERK: {"front": True, "mandate_line": "answers at the desk"},
    CHAT: {"front": True, "mandate_line": "answers in chat", "surface": "slack"}}}}}), encoding="utf-8")
RJ = T / "state/roles.json"
t = time.time()
def passes(*at):
    """Run the writer once for each time in `at` → (the file's sessions after the last, the `roster fallback: roles` lines printed)."""
    err = io.StringIO()
    with contextlib.redirect_stderr(err):
        for x in at:
            PR._roles_sync(now=x)
    return json.loads(RJ.read_text())["sessions"], [l for l in err.getvalue().splitlines() if l.startswith("roster fallback: roles ")]

pages_say = A.file_roles()
check("0: (setup) the pages call the mover front on the archived page, the clerk background, and do not know the chat agent",
      pages_say.get(MOVER) == {"role": "front", "project": "projects/attic"} and pages_say.get(CLERK) == {"role": "back", "project": "projects/shop"} and CHAT not in pages_say, pages_say)

S, lines = passes(t, t + 20)
check("1: front on an archived page, background on a live one → background on the live one", S.get(MOVER) == {"role": "back", "project": "projects/shop"}, S.get(MOVER))
check("1: front on a pageless project the roster lists → front there", S.get(CLERK) == {"role": "front", "project": DESK}, S.get(CLERK))
check("1: a Slack agent only the roster lists is front, with its surface", S.get(CHAT) == {"role": "front", "project": DESK, "surface": "slack"}, S.get(CHAT))
check("1: an agent both agree on is as it was", S.get(MAIN) == {"role": "front", "project": "projects/shop"}, S.get(MAIN))
check("1: no entry has a new field", all(set(e) <= {"role", "project", "surface", "keeper", "page_owed", "live", "renamed_to"} for e in S.values()), S)
check("2: an agent the roster does not list keeps the page's answer", S.get(ATTIC) == {"role": "front", "project": "projects/attic"}, S.get(ATTIC))
check("2: …with one line over two passes", lines == [f"roster fallback: roles {ATTIC}: not-listed"], lines)
gates = A.session_roles()
check("3: session_roles() is the pages' answer still", gates.get(MOVER) == pages_say[MOVER] and gates.get(CLERK) == pages_say[CLERK] and CHAT not in gates, gates)

try:
    ren = {MOVER: "demo-shop-porter"}
    got = A.file_roles(None, None, ren, PR.roster_build(others={}, renames=ren))
except TypeError as e:
    got = {"error": str(e)}
check("4: the new name of a renamed agent gets the roster's answer for the old one", got.get("demo-shop-porter") == {"role": "back", "project": "projects/shop"} and got.get(MOVER, {}).get("renamed_to") == "demo-shop-porter", got)

real = PR.roster_build
def broken(*a, **k): raise RuntimeError("no roster today")
try:
    PR.roster_build = broken
    RD._printed.clear()
    S, lines = passes(t + 40, t + 60)
    check("5: a roster that cannot be built leaves the file as the pages give it", S == pages_say, S)
    check("5: …with one line over two passes", lines == ["roster fallback: roles *: RuntimeError"], lines)
    PR.roster_build = lambda *a, **k: real({}, {}, {}, {})
    RD._printed.clear()
    S, lines = passes(t + 80, t + 100)
    check("5: a roster that lists nobody leaves the file as the pages give it, with one line", S == pages_say and lines == ["roster fallback: roles *: no-roster"], (S, lines))
finally:
    PR.roster_build = real

print(f"{len(ran) - len(fails)}/{len(ran)} checks passed")
sys.exit(1 if fails else 0)
