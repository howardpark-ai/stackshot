"""Scenario test for `stackshot projects fields` where a project is held by another board than the one that answers — fixture data, no live store, no network.

Two boards in one scratch folder: this one (the process's own config), which keeps an archived leftover of projects that moved away, and `side-board` (a folder of boards_dir with its own projects-own.json),
which holds them live. Covers: `fields` by key, by bare slug and by id, and `fields --all`, answer each project from the live entry (every field from it); this board's live entry wins over another's; a
project only the other board holds is found; with two archived entries this board's answers; a bare slug that names two keys gives the live one; this board's project with no page wins over another board's page of the same slug; a board with an empty page list has no pages; a board whose published file cannot be read, is missing or is stale is never read as "no such project" (exit 2).

    tests/run-suite fields_boards      -> exit 0 / 1"""
import json, os, pathlib, re, subprocess, sys, time

SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _scratch, _instance

tmp = _scratch.mkdtemp(prefix="fieldsboards-"); T = pathlib.Path(tmp)
toml = _instance.apply(_instance.base_toml())
toml = toml.replace('session_links = "~/.local/state/salamander/fleet"', 'session_links = ""', 1); assert 'session_links = ""' in toml
for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"),
                 ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"), ("project_touch", f"{tmp}/touch"), ("rules", f"{tmp}/RULES.md"), ("timezone", "Asia/Dubai")):
    toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
toml += f'\n[board_create]\nboards_dir = "{tmp}/boards"\n'
(T / "stackshot.toml").write_text(toml, encoding="utf-8")
SIDE = T / "boards" / "side-board"
for d in (T / "store", T / "state", SIDE / "store", SIDE / "state"): d.mkdir(parents=True)
(SIDE / "stackshot.toml").write_text(f'[paths]\nstore = "{SIDE}/store"\nstate = "{SIDE}/state"\n', encoding="utf-8")
(SIDE / "store/projects.json").write_text('{"pages": {"projects/moved": {}}}', encoding="utf-8")


def page(title, status="", name="", agents=()):
    row = {"title": title, "name": "", "type": "project", "session": "", "status": status, "board": [], "agents": {a: {"front": True, "role": "front", "mandate_line": "the front"} for a in agents}}
    if name: row["name_line"] = name
    return row


# this board: two projects that moved away left an archived page, one project is live here, one is retired on both boards
(T / "store/projects.json").write_text(json.dumps({"pages": {
    "projects/moved": page("Moved", "archived", "moved-old"),
    "projects/named": page("Named", "archived", "named-page"),
    "projects/here": page("Here", "active", "here", ("here-main",)),
    "projects/done": page("Done", "done", "done-here"),
    "ops/twin": page("Twin", "active", "twin-ops"),
    "projects/swap": page("Swap", "archived", "swap-old"),
    "ops/both": page("Both", "done", "both-here")}}), encoding="utf-8")

OWN = SIDE / "state" / "projects-own.json"
AGENTS = {"moved-main": {"front": True, "role": "front", "mandate_line": "runs it"}, "moved-eng": {"front": False, "role": "eng", "mandate_line": "builds"}}


def entry(pid, key, status="active", agents=None, **more):
    return {"id": pid, "key": key, "status": status, "retired": status in ("archived", "done"), "hub": "", "sub_page": False, "agents": AGENTS if agents is None else agents, **more}


def side(*entries):
    OWN.write_text(json.dumps({"projects": {e["id"]: e for e in entries}, "by_key": {e["key"]: e["id"] for e in entries}}), encoding="utf-8")


IDS = ["prj_%08x" % (0x5c0000a0 + i) for i in range(9)]
MOVED = entry(IDS[0], "projects/moved", legacy_session="moved-new")
NAMED = entry(IDS[1], "projects/named")
HERE = entry(IDS[2], "projects/here", legacy_session="here-there")
DONE = entry(IDS[3], "projects/done", "done", {}, legacy_session="done-there")
AWAY = entry(IDS[4], "projects/away", legacy_session="away")
BARE = entry(IDS[5], "projects/bare", agents={})
TWIN = entry(IDS[6], "projects/twin", "archived", {}, legacy_session="twin-old")
SWAP = entry(IDS[7], "ops/swap", legacy_session="swap-new")
BOTH = entry(IDS[8], "projects/both", "done", {}, legacy_session="both-there")
side(MOVED, NAMED, HERE, DONE, AWAY, BARE, TWIN, SWAP, BOTH)

fails, ran = [], []


def check(name, cond, got=None):
    ran.append(name)
    if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:600]}" if got is not None else ""))


def cli(*a):
    r = subprocess.run([sys.executable, f"{STACK}/stackshot/projects/projects.py", "fields", *a], capture_output=True, text=True, cwd=str(T),
                       env={**os.environ, "STACKSHOT_CONFIG": str(T / "stackshot.toml")})
    return r.returncode, (json.loads(r.stdout) if r.returncode == 0 else None), r.stderr


def is_moved(d):
    return bool(d) and (d["id"], d["status"], d["retired"], d["display_name"], d["owner_key"], d["main"], sorted(d["agents"])) == (
        IDS[0], "active", False, "moved-new", "projects/moved", "moved-main", ["moved-eng", "moved-main"])


for x in ("projects/moved", "moved", IDS[0]):
    rc, d, err = cli(x)
    check(f"one project by {x}: the live entry of the other board answers, every field from it", rc == 0 and is_moved(d), (rc, d, err[:300]))
rc, d, err = cli("projects/moved")
old = cli(subprocess.run([sys.executable, "-c", "from stackshot.projects import projects as p; print(p.ref('projects/moved')['id'])"], capture_output=True, text=True, cwd=str(T),
                         env={**os.environ, "STACKSHOT_CONFIG": str(T / "stackshot.toml"), "PYTHONPATH": STACK}).stdout.strip())
check("by the leftover's own id: the same live entry", old[0] == 0 and is_moved(old[1]), old)
rc, d, err = cli("projects/named")
check("an entry that publishes no name: this board's page line names it", rc == 0 and (d["id"], d["retired"], d["display_name"]) == (IDS[1], False, "named-page"), (rc, d, err[:300]))
rc, d, err = cli("projects/here")
check("live on both boards: this board's entry answers", rc == 0 and (d["display_name"], d["main"]) == ("here", "here-main") and d["id"] != IDS[2], (rc, d, err[:300]))
rc, d, err = cli("projects/done")
check("retired on both boards: this board's entry answers", rc == 0 and d["retired"] and d["display_name"] == "done-here", (rc, d, err[:300]))
rc, d, err = cli("away")
check("a project only the other board holds is found", rc == 0 and (d["id"], d["display_name"], d["main"]) == (IDS[4], "away", "moved-main"), (rc, d, err[:300]))
rc, d, err = cli("projects/nowhere")
check("a project no board holds exits 1", rc == 1 and "no project" in err, (rc, err[:300]))

rc, d, err = cli("twin")
check("a bare slug: this board's live ops/ entry wins over another board's retired projects/ one", rc == 0 and (d["key"], d["retired"], d["display_name"]) == ("ops/twin", False, "twin-ops"), (rc, d, err[:300]))
rc, d, err = cli("swap")
check("a bare slug: another board's live ops/ entry wins over this board's retired projects/ one", rc == 0 and (d["key"], d["retired"], d["display_name"]) == ("ops/swap", False, "swap-new"), (rc, d, err[:300]))
rc, d, err = cli("both")
check("a bare slug retired under both keys: this board's answers", rc == 0 and (d["key"], d["display_name"]) == ("ops/both", "both-here"), (rc, d, err[:300]))
rc, d, err = cli("projects/twin")
check("a full key still names that page, retired or not", rc == 0 and d["key"] == "projects/twin" and d["retired"], (rc, d, err[:300]))
rc, d, err = cli("bare")
check("another board's bare page: a single read finds it", rc == 0 and d["key"] == "projects/bare", (rc, d, err[:300]))

rc, rows, err = cli("--all")
by = {r["key"]: r for r in rows or []}
check("--all: exit 0, one row per project, sorted", rc == 0 and [r["key"] for r in rows] == ["ops/both", "ops/swap", "ops/twin", "projects/away", "projects/both", "projects/done", "projects/here", "projects/moved", "projects/named", "projects/swap", "projects/twin"], (rc, sorted(by), err[:300]))
check("--all: the moved project is the live entry", is_moved(by.get("projects/moved")), by.get("projects/moved"))
check("--all: this board's live entry stays", by.get("projects/here", {}).get("display_name") == "here", by.get("projects/here"))

RECORD = T / "store/project-record.json"
LOOSE, THERE = ("prj_%08x" % (0x5c0000b0 + i) for i in range(2))
RECORD.write_text(json.dumps({"projects_schema": 1, "projects": {LOOSE: {"name": "loose-now", "former_names": ["loose"]}}}), encoding="utf-8")
side(entry(THERE, "projects/loose", legacy_session="loose-there"))
rc, d, err = cli("loose")
check("a bare slug: this board's live project with no page wins over another board's page", rc == 0 and (d["id"], d["key"]) == (LOOSE, ""), (rc, d, err[:300]))

# projects of this board that HAVE a page: one renamed (old key and old name kept), one whose page the page list lacks, one whose page is a link elsewhere
RENAMED, GONE, LINKED, *OTHERS = ("prj_%08x" % (0x5c0000c0 + i) for i in range(7))
RECORD.write_text(json.dumps({"projects_schema": 1, "projects": {
    RENAMED: {"name": "renamed-now", "page": "projects/renamed", "former_keys": ["projects/oldslug"], "former_names": ["oldname"]},
    GONE: {"name": "gone-now", "page": "projects/gonepage"},
    LINKED: {"name": "linked-now", "page": "https://example.com/wiki", "former_names": ["linkedname"]}}}), encoding="utf-8")
LOCAL = (T / "store/projects.json").read_text(encoding="utf-8")
local = json.loads(LOCAL); local["pages"]["projects/renamed"] = page("Renamed", "active", "renamed-page")
(T / "store/projects.json").write_text(json.dumps(local), encoding="utf-8")
FORMER = ("projects/oldslug", "oldslug", "oldname")
side()
for x in FORMER:
    rc, d, err = cli(x)
    check(f"by {x}, no other board's page of it: this board's renamed project answers", rc == 0 and (d["id"], d["display_name"]) == (RENAMED, "renamed-now"), (rc, d, err[:300]))
side(*(entry(pid, f"projects/{s}", legacy_session=f"{s}-there") for pid, s in zip(OTHERS, ("oldslug", "oldname", "gonepage", "linkedname"))))
for x in (*FORMER, "projects/gonepage", "gonepage", "linkedname"):
    rc, d, err = cli(x)
    s = x.split("/")[-1]
    check(f"by {x}: another board's page answers, not this board's project that has a page", rc == 0 and (d["key"], d["display_name"], d["source"]) == (f"projects/{s}", f"{s}-there", "published"), (rc, d, err[:300]))
RECORD.unlink()
(T / "store/projects.json").write_text(LOCAL, encoding="utf-8")


def unread(label):
    for x in ("projects/nowhere", "projects/moved", "--all"):
        rc, _, err = cli(x)
        check(f"a board whose published file is {label}: {x} exits 2, neither 'no such project' nor the archived leftover", rc == 2 and "board" in err and "no project" not in err, (rc, err[:300]))
    rc, d, err = cli("projects/here")
    check(f"a board whose published file is {label}: a project live here still answers", rc == 0 and d["display_name"] == "here", (rc, err[:300]))


OWN.write_text("{ not json", encoding="utf-8"); unread("malformed")
OWN.unlink(); unread("missing")
side(MOVED); past = time.time() - 7200; os.utime(OWN, (past, past)); unread("stale")
side(MOVED); (SIDE / "stackshot.toml").write_text("[paths\n", encoding="utf-8"); unread("behind a config that does not parse")
(SIDE / "stackshot.toml").write_text(f'[paths]\nstore = "{SIDE}/store"\nstate = "{SIDE}/state"\n', encoding="utf-8")
REG = SIDE / "store/projects.json"
REG.write_text('{"pages": {}}', encoding="utf-8")
for label, stale in (("no published file", False), ("a published file left stale", True)):
    if stale: side(MOVED); os.utime(OWN, (past, past))
    else: OWN.unlink(missing_ok=True)
    rc, _, err = cli("projects/nowhere")
    check(f"a board with an empty page list and {label}: it has no pages, not unread", rc == 1 and "no project" in err, (rc, err[:300]))
    rc, rows, err = cli("--all")
    check(f"a board with an empty page list and {label}: --all answers", rc == 0, (rc, err[:300]))
OWN.unlink()
for bad in ("{ not json", "{}", '{"pages": null}', '{"pages": []}', "[]"):
    REG.write_text(bad, encoding="utf-8")
    rc, _, err = cli("projects/nowhere")
    check(f"a board whose page list is {bad!r} and which publishes nothing is unread", rc == 2 and "board" in err, (rc, err[:300]))
REG.unlink()
rc, _, err = cli("projects/nowhere")
check("a board with no page registry publishes nothing: it is not unread", rc == 1, (rc, err[:300]))

print(f"{len(ran) - len(fails)}/{len(ran)} checks passed")
sys.exit(1 if fails else 0)
