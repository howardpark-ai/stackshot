"""Scenario test: a board draw reads what no row changes once, and the next draw sees what another process wrote. Fixture data in a temporary directory, no server, no network.

    tests/run-suite one_read        → exit 0 / 1"""
import builtins, io, json, os, re, subprocess, sys, pathlib, logging, time
SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _scratch, _instance
tmp = _scratch.mkdtemp(prefix="oneread-"); T = pathlib.Path(tmp)
toml = _instance.apply(_instance.base_toml())
toml = toml.replace('session_links = "~/.local/state/salamander/fleet"', 'session_links = ""', 1)
for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"),
                 ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"), ("project_touch", f"{tmp}/touch"), ("rules", f"{tmp}/RULES.md")):
    toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
(T / "stackshot.toml").write_text(toml, encoding="utf-8")
os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off", STACKSHOT_FLEET_DIR=f"{tmp}/fleet"); os.environ.pop("STACKSHOT_URL", None)
for d in ("store/a", "fleet/a", "state", "brain/projects"): (T / d).mkdir(parents=True)
SID = "00000000-0000-4000-8000-000000000101"
SESSIONS = T / "fleet/a/sessions.json"
SESSIONS.write_text(json.dumps({SID: {"name": "site-builder", "machine": "a", "seen": time.time()}}))
(T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "testbox"}))
(T / "store/projects.json").write_text(json.dumps({"pages": {}})); (T / "store/anchors.json").write_text("{}")
(T / "brain/projects/alpha.md").write_text("---\ntype: project\ntitle: Alpha\nstatus: active\n---\n\n# x\n", encoding="utf-8")


def item(n, subject):
    now = time.time()
    (T / f"store/a/{n}.json").write_text(json.dumps({"id": str(n), "subject": subject, "description": "- a fact", "status": "open", "updated": now, "created": now,
                                                     "metadata": {"project": "projects/alpha", "next": "site-builder: ship it", "owner": SID}}))


sys.path.insert(0, STACK); logging.disable(logging.INFO)
from stackshot.web.ui import render as ui_render
from stackshot.model import actor_names as _actors
from stackshot.core import behind_door_members as _own
from stackshot.web.ui.render_state import one_read

fails = []; ran = []


def check(name, cond, got=None):
    ran.append(name)
    if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:700]}" if got is not None else ""))


def draw():
    """(the home page, the times sessions.json was opened for it)."""
    board, opened, real = ui_render.Board(str(T / "store")), [], io.open

    def spy(file, *a, **k):
        if str(file) == str(SESSIONS): opened.append(file)
        return real(file, *a, **k)

    builtins.open = io.open = spy
    try: page = board.html()
    finally: builtins.open = io.open = real
    return page, len(opened)


for n in range(1, 4): item(n, f"goal number {n}")
_page, few = draw()
for n in range(4, 41): item(n, f"goal number {n}")
page, many = draw()
check("a draw of 40 rows opens sessions.json no more often than a draw of 3", many <= few, (few, many))
check("the rows are drawn", "goal number 40" in page)
check("the session named in the fleet view is an agent", _actors.is_agent("site-builder"))
check("a name nobody has is not", not _actors.is_agent("late-joiner"))

# another process renames the session and files an item
subprocess.run([sys.executable, "-c", """
import json, pathlib, sys, time
t = pathlib.Path(sys.argv[1]); now = time.time()
p = t / "fleet/a/sessions.json"; d = json.loads(p.read_text())
for v in d.values(): v["name"] = "late-joiner"
p.write_text(json.dumps(d))
(t / "store/a/41.json").write_text(json.dumps({"id": "41", "subject": "goal filed elsewhere", "status": "open", "updated": now, "created": now, "metadata": {"project": "projects/alpha"}}))
""", tmp], check=True)
page, _n = draw()
check("the next draw shows an item another process wrote", "goal filed elsewhere" in page)
check("the next read knows the new session name", _actors.is_agent("late-joiner"))

# this board's own address is asked for every row: a draw works it out once
asked, real_own = [], _own._own_address
_own._own_address = lambda cfg: (asked.append(cfg), real_own(cfg))[1]
try:
    with one_read():
        for _ in range(5): _own.own_address()
    once_in_a_draw = len(asked)
    _own.own_address(); _own.own_address()
    outside = len(asked) - once_in_a_draw
    with one_read():
        _own.own_address()
    next_draw = len(asked) - once_in_a_draw - outside
finally:
    _own._own_address = real_own
check("one draw works out the board's address once", once_in_a_draw == 1, once_in_a_draw)
check("outside a draw it is worked out each time, and the next draw again", (outside, next_draw) == (2, 1), (outside, next_draw))

# the scoped agents are read out of every page of the registry: once a draw, however many projects ask for their builder
from stackshot.anchors import anchors as _anc
read, real_scoped = [], _anc.scoped_agents
_anc.scoped_agents = lambda reg: (read.append(1), real_scoped(reg))[1]


def builders():
    """(how often the registry's scoped agents were read) for three projects' builder."""
    was = len(read)
    for key in ("projects/alpha", "projects/beta", "projects/gamma"):
        _anc.stored_builder(key, lambda: [], "test")
    return len(read) - was


try:
    with one_read():
        first = builders()
        again = builders()
        (T / "store/projects.json").write_text(json.dumps({"pages": {}, "written": "again"}))
        written = builders()
    with one_read():
        next_draw = builders()
finally:
    _anc.scoped_agents = real_scoped
check("one draw reads the scoped agents once", (first, again) == (1, 0), (first, again))
check("a registry written in the middle of a pass is read again, and the next draw reads it too", (written, next_draw) == (1, 1), (written, next_draw))


# what a pass keeps of the registry is read after the files' stamps are taken, and a read that failed is not kept
def scoped_page(name):
    (T / "store/projects.json").write_text(json.dumps({"pages": {"projects/zed": {"agents": {name: "Fixes one thing (scoped to one item)."}}}}))


def scoped_seen(stand_in):
    """The scoped agents a pass holds after three projects' builder were asked for twice, anchors.registry replaced by `stand_in(the real one)` for the first time."""
    found, real_scoped, real = [], _anc.scoped_agents, _anc.registry
    _anc.scoped_agents = lambda reg: found.append(real_scoped(reg)) or found[-1]
    try:
        with one_read():
            _anc.registry = stand_in(real)
            try: builders()
            finally: _anc.registry = real
            builders()
    finally:
        _anc.scoped_agents = real_scoped
    return found[-1]


def written_after_first_read(real):
    done = []

    def read():
        got = real()
        if not done: done.append(scoped_page("late-scoped"))
        return got
    return read


def failing(_real):
    return lambda: {}          # what registry() gives for a read that failed


scoped_page("early-scoped")
kept = scoped_seen(written_after_first_read)
check("a registry written between a pass's read and its stamp is read again", kept == {"late-scoped"}, kept)
scoped_page("read-scoped")
kept = scoped_seen(failing)
check("a failed registry read is not kept for the pass", kept == {"read-scoped"}, kept)


# what a draw looks up in the project record, in the rows and in the fleet view is built once, not once a row
from stackshot.core import board_fields as _bfields
from stackshot.projects import project_registry as _pr


def project_record(name):
    (T / "store/project-record.json").write_text(json.dumps({"projects": {f"prj_{i:08x}": {"name": f"{name}{i}", "page": f"projects/{name}{i}", "status": "active"} for i in range(5)}}))


def counted(module, attr, f):
    """(f's result, the arguments of each call of module.attr while it ran)."""
    calls, real = [], getattr(module, attr)
    setattr(module, attr, lambda *a, **k: (calls.append(a), real(*a, **k))[1])
    try: return f(), calls
    finally: setattr(module, attr, real)


project_record("alpha")
_b, built = counted(_pr, "by_page", draw)
check("a draw builds the record's page pointers once, not once a row", len(built) == 1, len(built))
_b, built = counted(_pr, "by_page", draw)
check("a later draw of an unchanged record builds them no more", not built, len(built))
project_record("beta")
check("a record written again is read and indexed again", (_pr.resolve("projects/beta0") or {}).get("via") == "page", _pr.resolve("projects/beta0"))
_b, asked_front = counted(_bfields, "pair", lambda: _pr.apply({f"projects/beta{i}": {"title": "x"} for i in range(5)}, _pr.entries()))
check("laying the record over the pages reads the board's front and back agents once", len(asked_front) == 1, len(asked_front))
_board = ui_render.Board(str(T / "store"))


class Rows(list):
    passes = 0

    def __iter__(self):
        Rows.passes += 1
        return super().__iter__()

    def __reversed__(self):
        Rows.passes += 1
        return super().__reversed__()


_board.rows = Rows(_board.rows)
ids = [r["gid"] for r in list.__iter__(_board.rows)]
found = [_board.item(g)["gid"] for g in ids]
check("many lookups by id pass over the rows once", (found == ids, Rows.passes) == (True, 1), Rows.passes)


class Sessions(dict):
    listed = 0

    def values(self):
        Sessions.listed += 1
        return super().values()


_board.sess = Sessions(_board.sess)
rows = [r for r in list.__iter__(_board.rows) if r["status"] != "completed"][:10]
names = [(_board.known_movers(r, _board.mod_of(r)), _board.fleet_movers()) for r in rows]
check("the fleet's session names are listed once for every row", Sessions.listed == 1 and all("late-joiner" in f for _own, f in names), Sessions.listed)

# a row asks for its item's page and project: the page registry and the project record are looked at a bounded number of times in a draw, however many rows it has
from stackshot.model import item_project as _iproj

FILES = (str(T / "store/projects.json"), str(T / "store/project-record.json"))


def looks():
    """(how often a draw of the home stats the page registry or the project record)."""
    board, seen, real = ui_render.Board(str(T / "store")), [], os.stat

    def spy(path, *a, **k):
        if str(path) in FILES: seen.append(path)
        return real(path, *a, **k)

    os.stat = spy
    try: board.html()
    finally: os.stat = real
    return len(seen)


for n in range(4, 42): (T / f"store/a/{n}.json").unlink()
looks()      # the first draw after the files changed builds what is kept between draws
few = looks()
for n in range(4, 41): item(n, f"goal number {n}")
many = looks()
check("a draw of 40 rows looks at the page registry and the project record no more often than a draw of 3", many <= few, (few, many))


PID = f"prj_{170:08x}"


def filed_under(page):
    (T / "store/project-record.json").write_text(json.dumps({"projects": {PID: {"name": "Moved", "page": page, "status": "active"}}, "ids": {PID: page}}))
    with one_read():
        return _iproj.key_of({"project": "projects/old", "project_id": PID})


check("the next draw reads where a project's page moved", (filed_under("projects/first"), filed_under("projects/second")) == ("projects/first", "projects/second"))

# what a lookup made for each project (or row) reads is not as large as the fleet: the roster's memberships are indexed once, the roles are read once, a project's line is made once
from stackshot.core import roster as _roster
from stackshot.web.ui import kit as _kit


class Agents(dict):
    scans = 0

    def items(self):
        Agents.scans += 1
        return super().items()


KEYS = [f"projects/q{i}" for i in range(20)]
fleet = _roster.Roster("b", Agents({f"m{i}": _roster.Entry(f"m{i}", "b", "project", False, (_roster.Membership(key, f"prj_{i:08x}", True, ("builder",)),)) for i, key in enumerate(KEYS)}),
                      {**{key: ("b", f"prj_{i:08x}") for i, key in enumerate(KEYS)}, **{f"prj_{i:08x}": ("b", f"prj_{i:08x}") for i in range(20)}})
got = [(fleet.front_of_project(key), fleet.front_of_project(f"prj_{i:08x}"), fleet.builder_of(key)) for i, key in enumerate(KEYS)]
check("the roster answers each project by its page key and its id", got == [((f"m{i}",), (f"m{i}",), f"m{i}") for i in range(20)], got[:3])
check("twenty projects' agents are looked up with one pass over the fleet", Agents.scans == 1, Agents.scans)

real_roster, _anc._roster = _anc._roster, lambda: fleet
try:
    with one_read():
        built, asked = counted(_anc, "session_roles", lambda: [_anc.stored_builder(key, lambda: [], "test") for key in KEYS])
finally:
    _anc._roster = real_roster
check("each project's builder is named", built == [[f"m{i}"] for i in range(20)], built[:3])
check("twenty projects' builders copy the roles no more than once", len(asked) <= 1, len(asked))

page, lines = counted(_kit, "project_line", lambda: ui_render.Board(str(T / "store")).html())
check("forty rows of one project make its line once", len(lines) == 1 and "goal number 40" in page, len(lines))

print(f"{len(ran) - len(fails)}/{len(ran)} checks passed")
sys.exit(1 if fails else 0)
