"""Scenario test: no view a member reads names a session or an agent as an actor. Fixture data, no live store, no network, no server process (the code is called in-process on a temporary config; the
fleet tool's registry is a fixture file in a temporary directory).

Stand-in board: items whose STORED next lines, steps, timeline sentences and marks use a session actor in each form the store holds: a registered permanent id, an id the registry does not list (a deleted
session), a session's name, and a line of a person (the owner). The same items are then read as a member reads them (the item page's next and checklist and its History, the home page's cards, the brief and its
timeline, the search rows, in every language the board serves) and as a session reads them (get).

Fails when any member-facing field matches a uuid or names a known session; also fails when the owner's own lines lose their label, when the stored data changes, or when get stops showing the actor.

    tests/run-suite member_views_no_actor_names        → exit 0 / 1"""
import json, os, re, sys, pathlib, logging
SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _scratch, _instance
tmp = _scratch.mkdtemp(prefix="mvnan-"); T = pathlib.Path(tmp)
toml = _instance.apply(_instance.base_toml())
toml = toml.replace('session_links = ""', f'session_links = "{tmp}/sala"', 1); assert f'session_links = "{tmp}/sala"' in toml
for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"),
                 ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"), ("project_touch", f"{tmp}/touch"), ("rules", f"{tmp}/RULES.md"), ("timezone", "Asia/Dubai")):
    toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
toml, n = re.subn(r'(?m)^prefixes = .*$', 'prefixes = ["[work] ", "[home] "]', toml); assert n == 1
toml, n = re.subn(r"(?m)^require_marks = true", "require_marks = false", toml); assert n == 1
(T / "stackshot.toml").write_text(toml, encoding="utf-8")
(T / "RULES.md").write_text("# rules\n\n" + "- a rule the connector serves, long enough to count as a rulebook.\n" * 20, encoding="utf-8")
os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off", STACKSHOT_FLEET_DIR=f"{tmp}/fleet", PUSH_INBOX_WAIT="0.05"); os.environ.pop("STACKSHOT_URL", None)
os.environ.pop("CLAUDE_CODE_SESSION_ID", None)
for d in ("store/a", "fleet/a", "state/anchor-hub", "brain/projects", "brain/infra", "sala/a"): (T / d).mkdir(parents=True)
SALA = T / "sala/a/session-registry.json"

def uid(n): return f"00000000-0000-4000-8000-{n:012d}"
SESS = {"main": (uid(101), "home-sparrow-main"), "eng": (uid(102), "site-builder")}
GONE = uid(777)           # a session the registry does not list (deleted)
rows = {sid: {"id": sid, "name": nm, "aliases": [], "project": None, "project_key": None, "role": None, "lane": "max", "model": "opus", "effort": "medium", "pane": nm, "cwd": "/srv/work",
              "state": "live", "created": "2026-10-21T21:00:00Z", "retired_at": None, "transcripts": []} for sid, nm in SESS.values()}
SALA.write_text(json.dumps({"schema": 1, "machine": "a", "written": "2026-10-22T07:00:00Z", "sessions": rows}), encoding="utf-8")
(T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "testbox", "claude": "1.0.0", "online": {"ok": True}}))
(T / "fleet/a/sessions.json").write_text("{}")
(T / "store/next-id").write_text("10"); (T / "store/anchors.json").write_text("{}")
(T / "brain/projects/alpha.md").write_text("---\ntype: project\ntitle: Alpha\nstatus: active\n---\n\n# x\n", encoding="utf-8")
sys.path.insert(0, STACK); logging.disable(logging.INFO)
fails = []; ran = []
def check(name, cond, got=None):
    ran.append(name)
    if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:700]}" if got is not None else ""))

from stackshot.projects import pages as p
p.cmd_registry(quiet=True)
from stackshot.fleet import sessions_registry as sr
sr.TTL = 0
from stackshot.web import server
from stackshot.web import publish as _web_publish
from stackshot.web.tools import anchors as _wt_anchors, route as _wt_route, create as _wt_create, get as _wt_get
from stackshot.service import store as _service_store
from stackshot.core import store as _core_store, members as _members
from stackshot.web.ui import render as ui_render, brief as _brief
from stackshot.web import i18n as _i18n, home as _home, itempage as _ip
from stackshot.model import steps as _steps
from stackshot.web.ui import search as _search
try: from stackshot.model import actor_names as _actors
except ImportError: _actors = None      # main's code: the rule has no home yet, the checks that name it fail
_web_publish._publish = _wt_anchors._publish = _wt_route._publish = lambda: None
OWNER = _members.first_name()
UUID_RX = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}", re.I)
NAMES = [nm for _sid, nm in SESS.values()]

def item_path(gid): return _service_store._path(gid)
def item(gid): return json.loads(item_path(gid).read_text(encoding="utf-8"))
def create(mover, **kw): return _wt_create.stackshot_create(subject="[home] a thing", description="- Goal: A thing\n- It lives here\n- Done when done", project="projects/alpha", owner=mover, **{"mover": mover, "next": f"{mover}: carry on", **kw}).split()[1]
def store_meta(gid, **fields):
    """Write fields into the stored metadata as the session-id migration and the old writers left them: nothing goes through a tool."""
    it = item(gid); it["metadata"].update(fields); item_path(gid).write_text(json.dumps(it, ensure_ascii=False, indent=1), encoding="utf-8")

SECRET = "carry the release on"
CASES = {}
# 1. a registered id opens every line; 2. an id the registry does not list; 3. a session's name; 4. the owner's line stays labelled
CASES["id"] = create("home-sparrow-main")
store_meta(CASES["id"], next=f"{SESS['main'][0]}: {SECRET} one\n{OWNER}: look at the page", mover=SESS["main"][1],
           steps=[{"text": f"{SESS['main'][0]}: {SECRET} one", "status": "open"}, {"text": f"{SESS['eng'][0]}: ship it two", "status": "done", "by": SESS["eng"][0], "at": 1760000000.0},
                  {"text": f"{OWNER}: look at the page", "status": "open"}],
           timeline=[{"at": 1760000100.0, "by": SESS["main"][0], "text": f"{SESS['main'][0]}: built the thing"}])
CASES["gone"] = create("site-builder")
store_meta(CASES["gone"], next=f"{GONE}: {SECRET} two", mover="site-builder",
           steps=[{"text": f"{GONE}: {SECRET} two", "status": "open"}, {"text": f"{GONE}: older step", "status": "dropped", "by": GONE, "at": 1760000000.0}])
CASES["name"] = create("home-sparrow-main")
store_meta(CASES["name"], next=f"home-sparrow-main: {SECRET} three\nsite-builder: and then this", mover="home-sparrow-main",
           steps=[{"text": f"home-sparrow-main: {SECRET} three", "status": "open"}, {"text": "site-builder: and then this", "status": "done", "by": "site-builder", "at": 1760000000.0}])
# 5. the people around the lines: a session as the item's mover, its creator and owner (the sidebar rows), the one who takes it after the owner (`then`), and the one who wrote the last revision (search row)
CASES["people"] = create("home-sparrow-main")
store_meta(CASES["people"], mover="home-sparrow-main", written_by=SESS["eng"][0], next=f"home-sparrow-main: {SECRET} four")
CASES["then"] = create("home-sparrow-main")
store_meta(CASES["then"], mover=OWNER, then="site-builder", written_by="site-builder", next=f"site-builder: {SECRET} five")
# 6. the More details fold: an open step a session opened, with a status tag (On agent), a legacy work line (the Work list), a session observer, and a said entry the owner spoke in a session
CASES["tagged"] = create("home-sparrow-main")
store_meta(CASES["tagged"], mover="home-sparrow-main", next=f"home-sparrow-main: {SECRET} six", observers=["home-sparrow-main", "site-builder"],
           steps=[{"text": f"home-sparrow-main: {SECRET} six", "status": "open", _steps.TAG: {"text": "on it", "state": "in progress", "ts": 1760000200.0}}],
           work=[{"text": "a legacy line", "agent": "site-builder", "state": "in progress", "ts": 1760000300.0}],
           said=[{"tag": "Acked-by", "quote": "go ahead", "session": SESS["main"][0], "msg": "x1", "ts": 1760000400.0, "checked": True}])
before = {k: item(g)["metadata"] for k, g in CASES.items()}

def plain(h): return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", re.sub(r"<(script|style)\b.*?</\1>", " ", str(h), flags=re.S))).strip()
def bad(text):
    """What a member must not read in `text`: a uuid or the name of a known session."""
    t = plain(text); low = t.lower()
    return sorted(set(UUID_RX.findall(t)) | {n for n in NAMES if re.search(rf"(?<![\w-]){re.escape(n.lower())}(?![\w-])", low)})
def blocks(html, cls):
    """The text of each `<li class="cl-...">` / `<span class="hnext">` .. until its closing tag, as a reader sees it (the fields a member reads lines of next in)."""
    return [m.group(0) for m in re.finditer(rf'<(li|span) class="{cls}[^"]*".*?</\1>', html, flags=re.S)]

def member_fields(g, board):
    """{field: rendered text} of every member-facing field of one item, in every language the board serves."""
    out = {}
    for lang in _i18n.LANGS:
        with _i18n.use(lang):
            panel = board.item_html(g)
            out[f"panel next+checklist [{lang}]"] = " ".join(blocks(panel, "cl-"))
            out[f"panel History [{lang}]"] = " ".join(m.group(0) for m in re.finditer(r'<li class="ev .*?</li>', panel, flags=re.S))
            home = board.html()
            out[f"home cards [{lang}]"] = " ".join(blocks(home, "hnext"))
            out[f"brief [{lang}]"] = _brief.article(board, g, None)[0]
            out[f"item page whole [{lang}]"] = board.item_html(g)      # the sidebar (Mover, Owner, Creator, Then), the History's who labels and the notice after a send
            out[f"item page sent [{lang}]"] = board.item_html(g, answer={"action": "/none", "token": "t", "sent": "done", "member": OWNER})
            out[f"search rows [{lang}]"] = _search.results_html(board, "carry")
            out[f"home whole [{lang}]"] = home
    return out

board = ui_render.Board(str(_core_store.STORE))
seen = 0
for case, g in CASES.items():
    for field, html in member_fields(g, board).items():
        seen += 1
        if field.startswith("search rows"):      # the rows of the item the case is about
            html = " ".join(m.group(0) for m in re.finditer(r"<li\b.*?</li>", html, flags=re.S) if f"#{g}" in plain(m.group(0)) or f'/{g}' in m.group(0))
        check(f"{case}: {field} names no session actor", not bad(html), (bad(html), plain(html)[:300]))

# the owner's line keeps its label; the step text itself stays
panel = plain(" ".join(blocks(board.item_html(CASES["id"]), "cl-")))
check("the owner's step keeps its label", f"{OWNER}: look at the page" in panel, panel)
check("a session's step still shows its words", SECRET + " one" in panel, panel)

# the card of an item moved by a session: the step reads without its actor
for case, g in CASES.items():
    name, step = _home.first_next(item(g)["metadata"]["next"])
    check(f"{case}: the card's step has no actor", not bad(step) and SECRET in step and name == "", (name, step))
    check(f"{case}: the card's step is the words alone", not re.match(r"^\S+: ", step), step)

# the brief's timeline rows
from stackshot.web.ui import panel_timeline as _ptl
rows_ = _ptl.rows([{"status": "done", "text": f"{SESS['eng'][0]}: ship it two", "at": 1760000000.0}, {"status": "done", "text": f"{GONE}: a deleted one", "at": 1760000001.0}], store_meta.__globals__["item"](CASES["id"])["metadata"])
check("the timeline rows read without an actor", not bad(" ".join(w for w, _a in rows_)) and any("built the thing" in w for w, _a in rows_), rows_)

# a session reads what it always read: get keeps the actor, and the store is untouched
got = _wt_get.stackshot_get(CASES["name"])
check("get keeps the actor for a session", "home-sparrow-main: " in got and "site-builder: and then this" in got, got[:500])
check("the stored data did not change", {k: item(g)["metadata"] for k, g in CASES.items()} == before)

# the rule's own words
check("is_agent: a uuid, a registered id, a session's name; never the owner, never an ordinary word",
      _actors is not None and _actors.is_agent(GONE) and _actors.is_agent(SESS["main"][0]) and _actors.is_agent("home-sparrow-main") and not _actors.is_agent(OWNER) and not _actors.is_agent("Check the result") and not _actors.is_agent(""))
check("drop_opener: keeps the bullet, drops the actor, leaves a person's line", _actors is not None and _actors.drop_opener("- site-builder: do it") == "- do it" and _actors.drop_opener(f"{OWNER}: do it") == f"{OWNER}: do it"
      and _actors.drop_opener(f"1. {GONE}: do it") == "1. do it" and _actors.drop_opener("no opener here") == "no opener here")
check("the suite looked at every field", seen >= len(CASES) * 4 * len(_i18n.LANGS) // 2, seen)

if fails:
    print(f"{len(fails)} of {len(ran)} checks FAILED"); sys.exit(1)
print(f"all {len(ran)} checks passed")
