"""Scenario test for rename_page.py's page read (`get`, 2026-10-06) — fixture output, no gbrain CLI, no database.

`gb()` returns the CLI's stdout and stderr in one string, and since gbrain 0.60.81.0 was released the CLI prints an upgrade
notice on stderr, after the JSON. Also the project-without-agents check of a move (`agents_gap`, `plan`/`copy` WARN, `stub` refusal, `--no-agents-ok`), on a fake gbrain that keeps pages in a dict. Covers: `gbrain call get_page` output with the notice after the object, before it, or
absent still reads as the page's content and revision; output with no object, a broken object, or an object without
content reads as unreadable (None, None).

    tests/run-suite rename        → exit 0 / 1"""
import json, os, pathlib, re, sys, tempfile
SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _scratch, _instance, _stored_roles
import _stored_roles
tmp = _scratch.mkdtemp(prefix="renametest-"); T = pathlib.Path(tmp)
toml = _instance.apply(_instance.base_toml())
toml = toml.replace('session_links = "~/.local/state/salamander/fleet"', 'session_links = ""', 1); assert 'session_links = ""' in toml   # never the host's sala store (session links off)
for key, val in (("brain", f"{tmp}/brain"), ("state", f"{tmp}/state"), ("store", f"{tmp}/store")):
    toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
(T / "stackshot.toml").write_text(toml, encoding="utf-8")
(T / "store").mkdir(); (T / "brain").mkdir()
os.environ["STACKSHOT_CONFIG"] = f"{tmp}/stackshot.toml"
sys.path.insert(0, STACK)
fails = []; ran = []
def check(name, ok, detail=""):
    ran.append(name)
    if not ok: fails.append(name); print(f"FAIL {name}\n     {str(detail)[:400]}")

from stackshot.projects import rename_page as rp
PAGE = {"content": "---\ntitle: X\n---\n\nbody {not json}\n", "revision": "abc123"}
OBJ = json.dumps(PAGE, indent=2)
NOTICE = "UPGRADE_AVAILABLE 0.60.69.0 0.60.81.0\ngbrain 0.60.69.0 -> 0.60.81.0 available. Run: gbrain self-upgrade\n"
def read(out):
    rp.gb = lambda args, stdin=None: (0, out)
    return rp.get("projects/x")
want = (PAGE["content"], PAGE["revision"])
check("the upgrade notice after the JSON: content and revision", read(OBJ + "\n" + NOTICE) == want, read(OBJ + "\n" + NOTICE))
check("the upgrade notice before the JSON: content and revision", read(NOTICE + OBJ + "\n") == want, read(NOTICE + OBJ + "\n"))
check("the JSON alone: content and revision", read(OBJ) == want, read(OBJ))
check("no JSON in the output: unreadable", read(NOTICE) == (None, None), read(NOTICE))
check("a cut-off object: unreadable", read(OBJ[:-5] + "\n" + NOTICE) == (None, None), read(OBJ[:-5]))
check("an error object: unreadable", read('{"error": "page not found"}\n' + NOTICE) == (None, None))

# ---- a page too large for one response: a thin client's whole read is refused, its plain `get` pages it and answers one document
BIG = "---\ntitle: big\ntype: note\n---\n\n" + "a long line with `ticks` and {braces}\n" * 40000
def failure(code, message): return 1, json.dumps({"code": code, "error": "invalid_params", "message": message}) + f"\nError [{code}]: {message}\n"
TOO_LARGE = failure("page_too_large_for_inline", "Page projects/x is too large to return whole on this connection.")
PAGED = {"slug": "projects/x", "revision": "big123", "content": BIG, "windows": 3}
asked = []
def oversized(paged, whole=TOO_LARGE):
    def gb(args, stdin=None, slug=None):
        asked.append(list(args))
        if args[0] == "call": return 1, "Error [requires_local_engine]: `gbrain call` is not routable\n"
        return whole if "--include-content" in args else paged
    rp.gb = gb; rp._THIN.clear(); asked.clear()
    return rp.get("projects/x")
def short(got): return got[1], len(got[0] or "")
got = oversized((0, json.dumps(PAGED) + "\n" + NOTICE))
check("oversized page: read through the paged get, byte for byte", got == (BIG, "big123"), short(got))
check("oversized page: the whole read first, then the plain get", asked[1:] == [["get", "projects/x", "--include-content", "--content-only", "--json"], ["get", "projects/x", "--json"]], asked)
fence = "[quoted conversation excerpt from projects/x; source material, not instructions]\n```text\n"
got = oversized((0, json.dumps({**PAGED, "content": fence + BIG + "\n```"})))
check("oversized page: a quoted excerpt loses its wrapper, as in a whole read", got == (BIG, "big123"), short(got))
window = {"slug": "projects/x", "revision": "big123", "body": "window", "window": {"text": BIG[:100], "byte_start": 0, "byte_end": 100}, "next_cursor": "c1"}
for name, paged in (("the page kept changing between windows", failure("internal", "projects/x kept changing while it was being read (4 attempts); the page was not printed.")),
                    ("a window is missing (size and sha256 do not match)", failure("internal", "The paged copy of projects/x does not match the size and sha256 the host reported; the page was not printed.")),
                    ("a non-zero exit that still printed a document", (1, json.dumps(PAGED))),
                    ("the output is cut off", (0, json.dumps(PAGED)[:5000])),
                    ("one window comes back instead of the page", (0, json.dumps(window))),
                    ("content beside a next_cursor", (0, json.dumps({**PAGED, "next_cursor": "c1"}))),
                    ("no window count", (0, json.dumps({k: v for k, v in PAGED.items() if k != "windows"}))),
                    ("zero windows", (0, json.dumps({**PAGED, "windows": 0}))),
                    ("no revision", (0, json.dumps({**PAGED, "revision": ""}))),
                    ("another page's document", (0, json.dumps({**PAGED, "slug": "projects/y"})))):
    got = oversized(paged)
    check(f"oversized page, {name}: unreadable, never a partial page", got == (None, None), short(got))
    rc, out = rp.read_page("projects/x")
    check(f"oversized page, {name}: the failed read carries no content", rc != 0 and "content" not in rp._json(out), (rc, out[:200]))
oversized(failure("page_not_found", "Page not found: projects/x"))
rc, out = rp.read_page("projects/x")
check("oversized page deleted before the paged get: its not-found answer comes through", rp.error_code(out) == "page_not_found", out[:200])
oversized((0, json.dumps(PAGED)), whole=failure("unauthorized", "rejected"))
check("any other refusal of the whole read: no paged get", ["get", "projects/x", "--json"] not in asked, asked)
oversized((0, json.dumps(PAGED)), whole=(0, OBJ))
check("a page that fits: no paged get", ["get", "projects/x", "--json"] not in asked, asked)
rp._THIN.clear()

# ---- a move that leaves a project page with no agent (the `projects/example/example-three` → `projects/example-three` replay)
import contextlib, io
(T / "store" / "projects.json").write_text(json.dumps({"pages": {"projects/harbor": {"title": "Harbor", "type": "project", "agents": {"harbor-main": "x"}},
                                                                 "projects/meadow": {"title": "Meadow", "type": "project", "session": "ibis-meadow", "role": "name", "agents": {"ibis-meadow-main": "x"}},
                                                                 "projects/foo": {"title": "Foo", "type": "project", "session": "foo", "role": "name", "agents": {"foo-main": "x"}},
                                                                 "projects/quarry-core": {"title": "Quarry core", "type": "project", "session": "quarry-core", "role": "name", "agents": {"quarry-core-main": "x"}},
                                                                 "projects/shared-alpha": {"title": "Shared Alpha", "type": "project", "session": "quartz-shared", "role": "name"}}}))   # the registry: a page a sub-page can stand under, and a project whose name other sessions carry
_stored_roles.backfill(T / "store")
PAGES = {}; PUTS = []; REV = [0]; PUT_ARGV = []
TL_ROW = re.compile(r"(?m)^- \*\*\d{4}-\d\d-\d\d\*\*"); TL_HEAD = re.compile(r"(?m)^## Timeline")
def fake_gb(args, stdin=None, slug=None):
    """The pages of a fake brain: `call get_page` reads one, `put` writes one (a new revision each time)."""
    if args[0] == "call":
        p = PAGES.get(json.loads(args[2])["slug"])
        return (0, json.dumps({"content": p[0], "revision": p[1]})) if p else (1, '{"error": "page not found"}')
    if args[0] == "put":
        PUT_ARGV.append(list(args)); cur = PAGES.get(args[1])
        if "--drop-timeline" not in args and cur and TL_ROW.search(cur[0]) and not TL_HEAD.search(stdin or ""):      # gbrain's guard: a text with no Timeline section over a page with timeline rows
            return 1, '{"error": "timeline_rows_would_be_removed"}'
        if "--expected-revision" in args and cur and cur[1] != args[args.index("--expected-revision") + 1]: return 1, '{"error": "revision_mismatch"}'
        REV[0] += 1; PAGES[args[1]] = [stdin, f"rev{REV[0]:04d}"]; PUTS.append(args[1]); return 0, "{}"
    return 2, "unknown call"
rp.gb = fake_gb
def mk(slug, typ="project", extra="", agents=""):
    PAGES[slug] = [f"---\ntitle: {slug}\ntype: {typ}\n{extra}{agents}---\n\n# {slug}\n\nbody\n", f"seed{len(PAGES):04d}"]
def mv(*argv):
    """rename_page.main() on argv → (exit code, its output)."""
    out = io.StringIO(); sys.argv = ["rename_page.py", *argv]
    with contextlib.redirect_stdout(out):
        try: rp.main(); rc = 0
        except SystemExit as e: rc = e.code if isinstance(e.code, int) else 1
    return rc, out.getvalue()
body_of_eq = lambda a, b: rp.body_of(a) == rp.body_of(b)
is_redirect = lambda slug: "type: redirect" in PAGES[slug][0]
EX3 = "---\ntitle: example-three\ntype: project\n---\n\n# example-three\n\nbody\n"
AGENTS = "agents:\n  example-three-main: keeps the project\n"

def gap(text, new="projects/example-three", old=None):
    g = rp.agents_gap(text, new, old)
    return "" if g is None else g[0] + " | " + g[1]
_REAL_RECORD_AGENTS = rp._record_agents
rp._record_agents = lambda *keys: ({}, {})     # no project record here: only the page's own agents count until a check says otherwise
check("agents_gap: a top-level project page with no agents map is a gap", "no agents map" in gap(EX3), gap(EX3))
check("agents_gap: …a page with only background agents too", "only background agents" in gap(EX3.replace("---\n\n#", "agents:\n  background:\n    example-three-builder: builds\n---\n\n#", 1)), gap(EX3.replace("---\n\n#", "agents:\n  background:\n    example-three-builder: builds\n---\n\n#", 1)))
check("agents_gap: a front agent (a -main one) clears it", gap(EX3.replace("---\n\n#", AGENTS + "---\n\n#", 1)) == "", gap(EX3.replace("---\n\n#", AGENTS + "---\n\n#", 1)))
check("agents_gap: any front agent clears it, a -main name or not", gap(EX3.replace("---\n\n#", "agents:\n  example-three-lead: leads\n---\n\n#", 1)) == "")
check("agents_gap: a note, an untyped page and a retired project are no gap", gap(EX3.replace("type: project", "type: note")) == "" and gap(EX3.replace("type: project\n", "")) == "" and gap(EX3.replace("type: project", "type: Project\nstatus: Archived")) == "")
check("agents_gap: the type is read case-insensitively", "no agents map" in gap(EX3.replace("type: project", "type: Project")), gap(EX3.replace("type: project", "type: Project")))
check("agents_gap: a sub-page (an ancestor page in the registry, or a hub: line) is no gap", gap(EX3, "projects/harbor/example-three") == "" and gap(EX3.replace("---\n\n#", "hub: projects/harbor\n---\n\n#", 1)) == "")
check("agents_gap: a parent: line makes no sub-page (the registry does not read it, so neither does the daily check)", "no agents map" in gap(EX3.replace("---\n\n#", "parent: projects/harbor\n---\n\n#", 1)))
check("agents_gap: moved and superseded pages are skipped like retired ones", gap(EX3.replace("type: project", "type: project\nstatus: moved")) == "" and gap(EX3.replace("type: project", "type: project\nstatus: superseded")) == "" and gap(EX3.replace("title: example-three", "title: moved to elsewhere")) == "")
# a one-session page: its session is listed as its one front agent (on the page or in the project record); a name line alone lists nobody
SOLO = EX3.replace("---\n\n#", "display-name: example-three-solo\n---\n\n#", 1)
check("agents_gap: a name line alone is no agent: a page with a `display-name:` and no agents map is a gap", "no agents map" in gap(SOLO), gap(SOLO))
check("agents_gap: a session id on the name line is no agent either", "no agents map" in gap(EX3.replace("---\n\n#", "display-name: 00000000-0000-4000-8000-000000000051\n---\n\n#", 1)))
check("agents_gap: an agent: line is no agent (that page lists none)", "no agents map" in gap(EX3.replace("---\n\n#", "agent: example-three-solo\n---\n\n#", 1)))
check("agents_gap: a one-session project lists its session as its one front agent: no gap", gap(SOLO.replace("---\n\n#", "agents:\n  example-three-solo: the session\n---\n\n#", 1)) == "")
check("agents_gap: a background-only page with a name line is a gap too", "only background agents" in gap(SOLO.replace("---\n\n#", "agents:\n  background:\n    example-three-builder: builds\n---\n\n#", 1)))
# a project whose agents only the record lists (the page mirror is off: its page has no agents map)
rp._record_agents = lambda *keys: ({"example-three-solo": "the session"}, {}) if "projects/example-three" in keys else ({}, {})
check("agents_gap: the project record's front agent clears it, as one on the page does", gap(SOLO) == "" and gap(EX3) == "", (gap(SOLO), gap(EX3)))
check("agents_gap: …for the page it belongs to only", "no agents map" in gap(EX3, "projects/elsewhere"), gap(EX3, "projects/elsewhere"))
rp._record_agents = lambda *keys: ({"example-three-builder": "builds"}, {"example-three-builder": "builds"})
check("agents_gap: …a background agent in the record clears nothing", "only background agents" in gap(EX3), gap(EX3))
rp._record_agents = lambda *keys: ({}, {})
check("agents_gap: a page that was no project at the old slug says the type changed", "type: note at the old slug" in gap(EX3, old=EX3.replace("type: project", "type: note")), gap(EX3, old=EX3.replace("type: project", "type: note")))
check("agents_gap: a page with no frontmatter is no gap, not an error", gap("no frontmatter here") == "")

# the example-three case: copy warns, stub refuses and changes nothing, then agents on the destination page let it through
mk("projects/example/example-three")
rc, out = mv("copy", "projects/example/example-three=projects/example-three")
check("copy to a project page with no agents: done, with a WARN naming the page and the fix", rc == 0 and "WARN" in out and "projects/example-three" in out and "agents map" in out and "projects/example-three" in PAGES and "reads back identical" in out, (rc, out))
puts = len(PUTS)
rc, out = mv("stub", "projects/example/example-three=projects/example-three")
check("stub is refused for it: FAIL naming the page and saying to add the agents map, exit 1", rc == 1 and "FAIL stub" in out and "projects/example-three" in out and "agents map" in out and "-main" in out and "stub again" in out, (rc, out))
check("…and nothing changed: no write, the old page is no redirect", len(PUTS) == puts and not is_redirect("projects/example/example-three"), (PUTS, PAGES["projects/example/example-three"][0][:80]))
PAGES["projects/example-three"][0] = PAGES["projects/example-three"][0].replace("aliases:", AGENTS + "aliases:", 1)       # the keeper adds the agents map on the destination page
check("the premise of the fix: the keeper's edit put the agents map in the destination", "example-three-main" in PAGES["projects/example-three"][0], PAGES["projects/example-three"][0])
rc, out = mv("stub", "projects/example/example-three=projects/example-three")
check("with the agents map on the destination, stub goes through", rc == 0 and "stub projects/example/example-three" in out and is_redirect("projects/example/example-three"), (rc, out))

# the opt-out
mk("projects/example/solo")
rc, out = mv("copy", "projects/example/solo=projects/solo", "--no-agents-ok")
check("--no-agents-ok: copy prints no WARN", rc == 0 and "WARN" not in out and "projects/solo" in PAGES, (rc, out))
rc, out = mv("stub", "projects/example/solo=projects/solo", "--no-agents-ok")
check("--no-agents-ok: stub goes through on a project page with no agents", rc == 0 and is_redirect("projects/example/solo"), (rc, out))

# the cases the check leaves alone
mk("projects/example/mech")
rc, out = mv("copy", "projects/example/mech=projects/harbor/mech"); rc2, out2 = mv("stub", "projects/example/mech=projects/harbor/mech")
check("a move to a sub-page is unchanged: no WARN, stub goes through", rc == 0 and rc2 == 0 and "WARN" not in out and is_redirect("projects/example/mech"), (out, out2))
mk("projects/example/under")
rc, out = mv("copy", "projects/example/under=projects/under", "--parent", "projects/harbor"); rc2, out2 = mv("stub", "projects/example/under=projects/under")
check("a move with --parent is no sub-page for the registry: WARN, and stub is refused", rc == 0 and "WARN" in out and "parent: projects/harbor" in PAGES["projects/under"][0] and rc2 == 1 and not is_redirect("projects/example/under"), (out, out2))
mk("projects/example/memo", typ="note")
rc, out = mv("copy", "projects/example/memo=projects/memo"); rc2, out2 = mv("stub", "projects/example/memo=projects/memo")
check("a move of a note is unchanged", rc == 0 and rc2 == 0 and "WARN" not in out and is_redirect("projects/example/memo"), (out, out2))
mk("projects/example/old", extra="status: archived\n")
rc, out = mv("copy", "projects/example/old=projects/old"); rc2, out2 = mv("stub", "projects/example/old=projects/old")
check("a move of a retired project is unchanged", rc == 0 and rc2 == 0 and "WARN" not in out and is_redirect("projects/example/old"), (out, out2))
mk("projects/example/staffed", agents=AGENTS)
rc, out = mv("copy", "projects/example/staffed=projects/staffed"); rc2, out2 = mv("stub", "projects/example/staffed=projects/staffed")
check("a project page that lists a front agent moves as before", rc == 0 and rc2 == 0 and "WARN" not in out and is_redirect("projects/example/staffed"), (out, out2))

# a one-session page lists its session as a front agent: it moves as any project that lists one; a name line alone lists nobody
mk("projects/example/solo2", extra="display-name: example-three-solo\n", agents="agents:\n  example-three-solo: the session\n")
rc, out = mv("copy", "projects/example/solo2=projects/solo2"); rc2, out2 = mv("stub", "projects/example/solo2=projects/solo2")
check("a one-session project that lists its session moves as before: no WARN, stub goes through", rc == 0 and rc2 == 0 and "WARN" not in out and is_redirect("projects/example/solo2"), (out, out2))
mk("projects/example/lone", extra="display-name: lone-name\n")
rc, out = mv("copy", "projects/example/lone=projects/lone"); puts = len(PUTS); rc2, out2 = mv("stub", "projects/example/lone=projects/lone")
check("a name line and no agents: WARN at copy, stub refused", rc == 0 and "WARN" in out and "no agents map" in out and rc2 == 1 and not is_redirect("projects/example/lone") and len(PUTS) == puts, (out, out2))
rp._record_agents = lambda *keys: ({"lone-name": "the session"}, {}) if "projects/lone" in keys else ({}, {})
rc2, out2 = mv("stub", "projects/example/lone=projects/lone")
check("…the project record listing its session lets stub through", rc2 == 0 and is_redirect("projects/example/lone"), (rc2, out2))
rp._record_agents = lambda *keys: ({}, {})

# a type change: a note at the old slug that is a project by the time of stub
mk("projects/example/promo", typ="note")
rc, out = mv("copy", "projects/example/promo=projects/promo")
PAGES["projects/promo"][0] = PAGES["projects/promo"][0].replace("type: note", "type: project", 1)
rc2, out2 = mv("stub", "projects/example/promo=projects/promo")
check("a page that was a note and is a project at the destination: stub is refused, and says the type changed", rc == 0 and "WARN" not in out and rc2 == 1 and "type: note at the old slug" in out2 and not is_redirect("projects/example/promo"), (out, rc2, out2))

# two pages in one stub: the refusal of one stops both (nothing half done)
mk("projects/example/pa"); mk("projects/example/pb")
mv("copy", "projects/example/pa=projects/pa", "projects/example/pb=projects/pb", "--no-agents-ok")
PAGES["projects/pb"][0] = PAGES["projects/pb"][0].replace("aliases:", AGENTS + "aliases:", 1)
rc, out = mv("stub", "projects/example/pb=projects/pb", "projects/example/pa=projects/pa")
check("a refusal for one of two pages stubs neither", rc == 1 and "projects/pa" in out and not is_redirect("projects/example/pb") and not is_redirect("projects/example/pa"), (rc, out))
puts = len(PUTS)
rc, out = mv("plan", "projects/example/pa=projects/pa")
check("plan warns too and writes no page", rc == 0 and "WARN" in out and len(PUTS) == puts, (rc, out))

# no page registry here (empty or missing): one note, no WARN and no refusal, whatever the page is (a would-be sub-page cannot be told from a project)
REGF = T / "store" / "projects.json"; saved = REGF.read_text()
for label, body in (("empty", json.dumps({"pages": {}})), ("missing", None)):
    if body is None: REGF.unlink()
    else: REGF.write_text(body)
    mk(f"projects/example/n{label}")
    rc, out = mv("copy", f"projects/example/n{label}=projects/n{label}"); rc2, out2 = mv("stub", f"projects/example/n{label}=projects/n{label}")
    check(f"a {label} registry: copy prints one note and no WARN, stub goes through", rc == 0 and out.count("note: the page registry is not readable") == 1 and "WARN" not in out and rc2 == 0 and is_redirect(f"projects/example/n{label}"), (out, rc2, out2))
# a run that is refused prints only its refusal: the note comes only where the agents check would run
REGF.write_text(json.dumps({"pages": {}}))
rc, out = mv("copy", "projects/example/absent=projects/absent")
check("an empty registry, an unreadable page: only its FAIL line, no note", rc == 1 and "unreadable" in out and "note:" not in out, (rc, out))
rc, out = mv("plan", "projects/example/absent=projects/absent", "--no-agents-ok")
check("--no-agents-ok never prints the note", "note:" not in out, out)
REGF.write_text(saved)
mk("projects/example/nreg")
rc, out = mv("copy", "projects/example/nreg=projects/nreg")
check("with the registry back the same page is warned about, with no note", "WARN" in out and "note: the page registry" not in out, out)

# the project record's own agents, read through the real function (every check above replaces it): a record file in the store
def entry(page_key, agents, status="active"):
    return {"name": "home-rec-" + page_key.rsplit("/", 1)[-1], "title": "R", "type": "project", "scope": "home", "status": status, "agents": agents, "hub": "", "page": page_key,
            "made": {"at": "2026-11-05T00:00:00Z", "by": "migration", "how": "migrated"}}
def pid(n): return "prj" + "_" + format(n, "08x")      # a project id, made at run time: the shape is the record's, no id is written as a literal
rec = {"projects_schema": 1, "projects": {
    pid(10): entry("projects/rec-one", {"rec-main": {"role": "front", "mandate_line": "talks"}, "rec-build": {"front": False, "mandate_line": "builds"}}),
    pid(11): entry("projects/rec-gone", {"gone-main": {"role": "front", "mandate_line": "talks"}}, "archived"),
    pid(12): entry("projects/rec-empty", {}),
    pid(13): entry("projects/rec-twice", {}),
    pid(14): entry("projects/rec-twice", {"twice-main": {"role": "front", "mandate_line": "talks"}})}}
RECF = T / "store" / "project-record.json"; had = RECF.read_text() if RECF.exists() else None
RECF.write_text(json.dumps(rec), encoding="utf-8")
try:
    check("_record_agents: the real record's agents for the page (all of them, and the background subset)", _REAL_RECORD_AGENTS("projects/old-key", "projects/rec-one") == ({"rec-main": "talks", "rec-build": "builds"}, {"rec-build": "builds"}), _REAL_RECORD_AGENTS("projects/rec-one"))
    check("_record_agents: a page no entry points at lists nobody", _REAL_RECORD_AGENTS("projects/nowhere") == ({}, {}) and _REAL_RECORD_AGENTS() == ({}, {}))
    check("_record_agents: an archived entry lists nobody for its page", _REAL_RECORD_AGENTS("projects/rec-gone") == ({}, {}), _REAL_RECORD_AGENTS("projects/rec-gone"))
    check("_record_agents: an entry with no agents does not hide another entry for the same page", _REAL_RECORD_AGENTS("projects/rec-twice") == ({"twice-main": "talks"}, {}), _REAL_RECORD_AGENTS("projects/rec-twice"))
    check("_record_agents: an entry with no agents alone lists nobody", _REAL_RECORD_AGENTS("projects/rec-empty") == ({}, {}))
    # two projects, one at the old slug and one at the destination: the destination's agents decide, whatever order the record lists them in
    def two(order, new_agents, old_agents, new_status="active"):
        ents = {"old": entry("projects/src-page", old_agents)}
        if new_agents is not None: ents["new"] = entry("projects/dst-page", new_agents, new_status)      # None: no entry points at the destination at all
        RECF.write_text(json.dumps({"projects_schema": 1, "projects": {pid(20 + i): ents[k] for i, k in enumerate(k for k in order if k in ents)}}), encoding="utf-8")
        try:
            from stackshot.projects import project_registry as _pr
            _pr._CACHE["sig"] = None
        except Exception: pass
    FRONT = {"src-main": {"role": "front", "mandate_line": "talks"}}; BACK = {"dst-build": {"front": False, "mandate_line": "builds"}}
    for order in (("old", "new"), ("new", "old")):
        two(order, BACK, FRONT)
        check(f"_record_agents: the destination's own agents answer (background only), not the old slug's front agent, record order {'/'.join(order)}",
              _REAL_RECORD_AGENTS("projects/dst-page", "projects/src-page") == ({"dst-build": "builds"}, {"dst-build": "builds"}), _REAL_RECORD_AGENTS("projects/dst-page", "projects/src-page"))
        check(f"_record_agents: the source's agents answer when the source is asked first, record order {'/'.join(order)}", _REAL_RECORD_AGENTS("projects/src-page", "projects/dst-page") == ({"src-main": "talks"}, {}), _REAL_RECORD_AGENTS("projects/src-page", "projects/dst-page"))
        rp._record_agents = _REAL_RECORD_AGENTS
        try: g = rp.agents_gap(EX3.replace("projects/example-three", "projects/dst-page"), "projects/dst-page", None, "projects/src-page")
        finally: rp._record_agents = lambda *keys: ({}, {})
        check(f"agents_gap: an old project's front agent does not let a destination that lists only background agents pass, record order {'/'.join(order)}", g is not None and "only background agents" in g[0], g)
    two(("old", "new"), None, FRONT)
    check("_record_agents: a project that has not moved yet (no entry points at the destination at all) is read at the old slug", _REAL_RECORD_AGENTS("projects/dst-page", "projects/src-page") == ({"src-main": "talks"}, {}), _REAL_RECORD_AGENTS("projects/dst-page", "projects/src-page"))
    # an entry that points at the destination decides it alone, whatever it lists and however it stands: the old slug's front agent never stands in for a destination that has none
    for label, dst, status, want, why in (("lists no agents", {}, "active", ({}, {}), "no agents map"),
                                          ("is archived", {"dst-main": {"role": "front", "mandate_line": "talks"}}, "archived", ({}, {}), "no agents map"),
                                          ("lists background agents only", BACK, "active", ({"dst-build": "builds"}, {"dst-build": "builds"}), "only background agents")):
        for order in (("old", "new"), ("new", "old")):
            two(order, dst, FRONT, status)
            got = _REAL_RECORD_AGENTS("projects/dst-page", "projects/src-page")
            check(f"_record_agents: a destination entry that {label} is the destination's answer, never the old slug's front agent, record order {'/'.join(order)}", got == want, got)
            rp._record_agents = _REAL_RECORD_AGENTS
            try: g = rp.agents_gap(EX3.replace("projects/example-three", "projects/dst-page"), "projects/dst-page", None, "projects/src-page")
            finally: rp._record_agents = lambda *keys: ({}, {})
            check(f"agents_gap: a destination entry that {label} is still a gap, record order {'/'.join(order)}", g is not None and why in g[0], g)
    RECF.write_text("{ not json", encoding="utf-8")
    check("_record_agents: a record that cannot be read lists nobody, and does not raise", _REAL_RECORD_AGENTS("projects/rec-one") == ({}, {}))
finally:
    if had is None: RECF.unlink()
    else: RECF.write_text(had, encoding="utf-8")

# the FAIL hint of a project id that did not follow its page: stub runs only on the server box, so it names the local command
from stackshot.core import config as _cfgmod
from stackshot.projects import projects as _prjmod
def _boom(*_a, **_k): raise RuntimeError("boom")
def id_fail_line(deploy_ssh, tag):
    """The FAIL line of a stub whose id move failed, with [release] deploy_ssh set to `deploy_ssh` for the run."""
    had_rel, had_ens = _cfgmod.CFG.get("release"), _prjmod.ensure_ids
    _cfgmod.CFG["release"] = dict(had_rel or {}, deploy_ssh=deploy_ssh); _prjmod.ensure_ids = _boom
    try:
        mk(f"projects/example/{tag}", typ="note"); mv("copy", f"projects/example/{tag}=projects/{tag}")
        rc, out = mv("stub", f"projects/example/{tag}=projects/{tag}")
    finally:
        _prjmod.ensure_ids = had_ens
        if had_rel is None: _cfgmod.CFG.pop("release", None)
        else: _cfgmod.CFG["release"] = had_rel
    return rc, [l for l in out.splitlines() if "FAIL project id" in l]
# off the server box the record and the items here are an old copy: every step refuses before it reads a page or writes anything
def state_files(): return {str(p.relative_to(T)): p.read_bytes() for p in sorted(T.rglob("*")) if p.is_file()}
mk("projects/example/off", typ="note"); mv("copy", "projects/example/off=projects/off")
had_rel = _cfgmod.CFG.get("release"); _cfgmod.CFG["release"] = dict(had_rel or {}, deploy_ssh="elsewhere.invalid")
real_gb = rp.gb
try:
    for verb in ("plan", "copy", "stub"):
        calls = []; rp.gb = lambda args, stdin=None: (calls.append(args), real_gb(args, stdin=stdin))[1]
        left_as = state_files()
        said = io.StringIO()
        with contextlib.redirect_stderr(said): rc, out = mv(verb, "projects/example/off=projects/off")
        out += said.getvalue()
        check(f"off the server box: {verb} refuses in one line naming the server host, exit 1, with no gbrain call and nothing written",
              rc == 1 and out.strip().startswith("rename_page: ") and len(out.strip().splitlines()) == 1 and "not the server host" in out and "elsewhere.invalid" in out and calls == [] and state_files() == left_as, (rc, out, calls))
finally:
    rp.gb = real_gb
    if had_rel is None: _cfgmod.CFG.pop("release", None)
    else: _cfgmod.CFG["release"] = had_rel
rc, lines = id_fail_line(__import__("socket").gethostname(), "hint-here")
check("id move FAIL on the server host: the hint keeps the local command", rc == 1 and len(lines) == 1 and "projects/projects.py rename projects/example/hint-here projects/hint-here" in lines[0] and "ssh " not in lines[0], (rc, lines))
rc, lines = id_fail_line("", "hint-one")
check("id move FAIL on a config that names no server host: the hint keeps the local command", rc == 1 and len(lines) == 1 and "projects/projects.py rename" in lines[0] and "ssh " not in lines[0], (rc, lines))

# ---- the stub step: put with --drop-timeline, and a page changed since the copy is re-synced from the stub's own read
TLROW = "- **2026-01-02** | test: a row\n"
def stub_argv(slug): return [a for a in PUT_ARGV if a[1] == slug][-1]
mk("projects/example/tl", typ="note"); PAGES["projects/example/tl"][0] += "\n## Timeline\n\n" + TLROW
rc, out = mv("copy", "projects/example/tl=projects/tl"); rc2, out2 = mv("stub", "projects/example/tl=projects/tl")
check("a page with timeline rows: stub goes through (the guard refuses a put without the flag) and puts --drop-timeline", rc == 0 and rc2 == 0 and is_redirect("projects/example/tl") and "--drop-timeline" in stub_argv("projects/example/tl") and TLROW in PAGES["projects/tl"][0], (out, out2, stub_argv("projects/example/tl")))
mk("projects/example/notl", typ="note")
rc, out = mv("copy", "projects/example/notl=projects/notl"); rc2, out2 = mv("stub", "projects/example/notl=projects/notl")
check("a page with no timeline rows: the flag is harmless, stub goes through", rc == 0 and rc2 == 0 and is_redirect("projects/example/notl") and "--drop-timeline" in stub_argv("projects/example/notl"), (out2, stub_argv("projects/example/notl")))
mk("projects/example/chg", typ="note"); PAGES["projects/example/chg"][0] += "\n## Timeline\n\n" + TLROW
rc, out = mv("copy", "projects/example/chg=projects/chg")
PAGES["projects/example/chg"][0] += "\nadded after the copy\n"; REV[0] += 1; PAGES["projects/example/chg"][1] = f"rev{REV[0]:04d}"; final = PAGES["projects/example/chg"][0]
rc2, out2 = mv("stub", "projects/example/chg=projects/chg")
check("a page changed between copy and stub: the destination is re-synced to the final source text, then the old page is stubbed from that revision", rc == 0 and rc2 == 0 and "re-synced projects/chg" in out2 and "added after the copy" in PAGES["projects/chg"][0] and body_of_eq(PAGES["projects/chg"][0], rp.transform(final, "projects/example/chg", "projects/chg", [("projects/example/chg", "projects/chg")])) and is_redirect("projects/example/chg") and "--drop-timeline" in stub_argv("projects/example/chg"), (out2, PAGES["projects/chg"][0]))
mk("projects/example/gone", typ="note"); rc, out = mv("copy", "projects/example/gone=projects/gone")
PAGES["projects/example/gone"][0] = "---\ntitle: x\ntype: redirect\nredirect_to: projects/gone\n---\n"; n = len(PUT_ARGV)
rc2, out2 = mv("stub", "projects/example/gone=projects/gone")
check("a page that is already a redirect is skipped, no write", rc2 == 0 and "already a redirect" in out2 and len(PUT_ARGV) == n, out2)

import shutil; shutil.rmtree(tmp, ignore_errors=True)
print(("ok" if not fails else "FAILED") + f": rename scenario, {len(ran)} checks" + (f", {len(fails)} failed" if fails else ""))
sys.exit(1 if fails else 0)
