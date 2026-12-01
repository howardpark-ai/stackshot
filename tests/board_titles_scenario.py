"""Scenario test for the board's display name in the header and the browser tab (stackshot/core/board_titles.py, core/behind_door_members.py own_name and site_title, the Board of
web/ui/render.py and of web/render.py) — made-up members and two boards, a temp folder, no network.

Covers:
  * the order a board's name is read in: its display name in `board-titles.json` beside the members file, else the `title` of its `[[frontdoor.backends]]` table, else its address, else its id;
    a board with no front door (no members file) keeps `[instance] title`, so the header never changes there;
  * two boards on one members file each show their own name, on every page that draws the header (home, Closed, Projects, the link probe, Audits, Search, CI runners) and in each
    page's tab title, and in the heading of the text board (`# <title>`);
  * a rename shows at the next draw with no restart (the file is read by stamp), the home page's kept draw goes stale at once (`_home_sig`), and a name is escaped where it is drawn;
  * an unset record, a file that cannot be read, a file with a bad value, and a members file that is not there never break a page: the board shows the next name in the order, never a guess;
  * set_title: a name is one line of at most 80 characters, an empty one clears, a board that is not one of the boards is refused, the file is written whole, and the stored name is what the boards list shows;
  * the installed app's name (the web manifest) stays `stackshot`.

    tests/run-suite board_titles        → exit 0 / 1"""
import json, logging, os, pathlib, re, sys, time
SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
sys.path.insert(0, SCR)
import _scratch, _instance

tmp = _scratch.mkdtemp(prefix="board-titles-"); T = pathlib.Path(tmp)
MEMBERS = T / "members.json"
ADA = "ada@example.invalid"
MEMBERS.write_text(json.dumps({"ada": {"boards": ["main", "side-room"], "emails": [ADA]}}), encoding="utf-8")
ADDRESSES, TITLES = T / "board-addresses.json", T / "board-titles.json"
CONFIG_TITLE = "stackshot: from-the-config"
SIDE_TITLE = "stackshot: side-config"


def config(name, board, members_file=str(MEMBERS), declared_title=""):
    toml = _instance.apply(_instance.base_toml())
    toml = toml.replace('session_links = "~/.local/state/salamander/fleet"', 'session_links = ""', 1); assert 'session_links = ""' in toml
    for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"),
                     ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"), ("project_touch", f"{tmp}/touch"), ("rules", f"{tmp}/RULES.md"), ("timezone", "Asia/Dubai")):
        toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
    toml, n = re.subn(r'(?m)^prefixes = .*$', 'prefixes = ["[work] "]', toml); assert n == 1
    toml, n = re.subn(r'(?m)^title = "[^"]*"', f'title = "{CONFIG_TITLE if name == "first" else SIDE_TITLE}"', toml, count=1); assert n == 1, "the example config has an [instance] title"
    toml = _instance.set_person(toml)
    if board:
        toml += f'\n[behind_frontdoor]\nmembers_file = "{members_file}"\nboard_name = "{board}"\n'
        toml += f'\n[frontdoor]\nmembers_file = "{members_file}"\n'
        for b in ("main", "side-room"):
            toml += f'\n[[frontdoor.backends]]\nname = "{b}"\nurl = "http://127.0.0.1:8010/mcp"\ntoken_file = "{tmp}/secrets/{b}-token"\n'
            if b == board and declared_title:
                toml += f'title = {json.dumps(declared_title)}\n'
    p = T / f"{name}.toml"
    p.write_text(toml, encoding="utf-8")
    return str(p)


os.environ.update(STACKSHOT_CONFIG=config("first", "main"), STACKSHOT_AUTH="off", STACKSHOT_FLEET_DIR=f"{tmp}/fleet"); os.environ.pop("STACKSHOT_URL", None)
for d in ("store/a", "fleet/a", "state/anchor-hub", "brain/projects", "secrets", "touch"): (T / d).mkdir(parents=True)
HERE = "00000000-0000-4000-8000-000000000001"
now = time.time()
(T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "testbox", "claude": "1.0.0"}))
(T / "fleet/a/sessions.json").write_text(json.dumps({HERE: {"name": "work-here", "machine": "a", "seen": now}}))
(T / "store/projects.json").write_text(json.dumps({"pages": {"projects/alpha": {"title": "Alpha", "name": "Alpha", "org": "work", "tags": [], "type": "project",
                                                                                "session": "work-here", "status": "active", "board": [], "board_open": 0}}}))
(T / "store/a/1.json").write_text(json.dumps({"id": "1", "subject": "[work] an item", "description": "A thing. It lives here.", "status": "open", "updated": now - 3600, "state_updated": now - 3600,
                                              "confirmed": now - 3600, "metadata": {"owner": HERE, "project": "projects/alpha", "mover": "work-here", "next": "work-here: x"}}))
(T / "store/next-id").write_text("40"); (T / "brain/projects/alpha.md").write_text("---\ntitle: Alpha\n---\n\n# Alpha\n")

sys.path.insert(0, STACK); logging.disable(logging.INFO)
from stackshot.core import config as _cfg, behind_door_members as _bdm, board_titles as _bt, board_addresses as _ba
from stackshot.web.ui import render, search as ui_search, runners as ui_runners
from stackshot.web.routes import board_pages as _bp
from stackshot.web import render as text_render

fails, ran = [], []


def check(name, cond, got=None):
    ran.append(name)
    if not cond:
        fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:700]}" if got is not None else ""), flush=True)


def switch(path):
    """Run this process as the board that `path` configures."""
    _cfg.CFG = _cfg.load(path)
    assert _cfg.CFG is not None


SNAP = {"ts": now, "errors": {}, "failed": [], "runners": [], "switch": {}, "stale": False, "refreshing": False, "age_s": 0}
ui_runners.enabled = lambda: True
Bd = lambda: render.Board(f"{tmp}/store", now=None)
PAGES = {"home": lambda b: b.html(), "Closed": lambda b: b.landed_html(), "Projects": lambda b: b.projects_html(), "link probe": lambda b: b.probe_html(),
         "Audits": lambda b: b.audits_html(), "Search": lambda b: ui_search.results_html(b, ""), "Search results": lambda b: ui_search.results_html(b, "item"),
         "CI runners": lambda b: ui_runners.page_html(b, SNAP)}


def header_and_tab(page):
    """(the site title the header draws, the words of the tab after the page's own words)."""
    import html as _h
    h = re.search(r'<(?:p|h1) class="site"><a href="[^"]*">(?:<img[^>]*>)?(.*?)</a></(?:p|h1)>', page)
    t = re.search(r"<title>(.*?)</title>", page, flags=re.S)
    return (_h.unescape(h.group(1)) if h else None), (_h.unescape(t.group(1)) if t else None)


def all_pages(name, want):
    """Every page drawn for the board now configured shows `want` in its header and ends its tab title with it (the home's tab is `want` itself)."""
    for label, draw in PAGES.items():
        try:
            page = draw(Bd())
        except Exception as e:      # a page that cannot be drawn is a failure with its name, not a stop of the suite
            check(f"{name}: {label} draws", False, repr(e)); continue
        head, tab = header_and_tab(page)
        check(f"{name}: the {label} page's header is {want!r}", head == want, head)
        check(f"{name}: the {label} page's tab title is {want!r}" + ("" if label == "home" else " after the page's words"),
              tab is not None and (tab == want if label == "home" else tab.endswith(want)), tab)
    for mod_name, mod in (("web/ui/render.py", render), ("web/render.py", text_render)):
        try:
            md = mod.Board(f"{tmp}/store").render({"full"})["full"]
        except Exception as e:
            check(f"{name}: the text board draws ({mod_name})", False, repr(e)); continue
        check(f"{name}: the text board's heading is {want!r} ({mod_name})", f"# {want}" in md.splitlines()[:3], md[:120])


def reads(label, want):
    """The name the boards of this process read, as the header takes it."""
    got = _bdm.site_title()
    check(label, got == want, got)


# ================================================================ the first board: id main, address acme, no display name yet
switch(os.environ["STACKSHOT_CONFIG"])
ADDRESSES.write_text(json.dumps({"main": "acme"}), encoding="utf-8")
reads("a board with an address and no display name shows `stackshot: <address>`", "stackshot: acme")
all_pages("first board, address", "stackshot: acme")
_bt.set_title(str(MEMBERS), "main", "acme-host", boards=("main", "side-room"))
check("set_title writes the file beside the members file, whole", json.loads(TITLES.read_text()) == {"main": "acme-host"} and _bt.path_for(str(MEMBERS)) == str(TITLES), TITLES.read_text())
reads("the display name wins over the address", "stackshot: acme-host")
all_pages("first board, display name", "stackshot: acme-host")

# ================================================================ a second board of the same members file shows its own name, not the first board's
second = config("side", "side-room")
switch(second)
reads("the second board has no display name and no address: its id", "stackshot: side-room")
all_pages("second board, id", "stackshot: side-room")
_ba.rename(str(MEMBERS), "side-room", "side", boards=("main", "side-room"))
reads("the second board's address is its name once it has one", "stackshot: side")
_bt.set_title(str(MEMBERS), "side-room", "Side Room", boards=("main", "side-room"))
reads("the second board's display name is its own", "stackshot: Side Room")
all_pages("second board, display name", "stackshot: Side Room")
switch(os.environ["STACKSHOT_CONFIG"])
reads("the first board still shows its own name beside the second's", "stackshot: acme-host")

# ================================================================ the order: display name, backends title, address, id
declared = config("declared", "side-room", declared_title="Declared Room")
switch(declared)
_bt.set_title(str(MEMBERS), "side-room", "", boards=("main", "side-room"))
check("an empty name clears the entry and leaves the other board's", json.loads(TITLES.read_text()) == {"main": "acme-host"}, TITLES.read_text())
reads("no display name: the `title` of the board's [[frontdoor.backends]] table comes before its address", "stackshot: Declared Room")
_bt.set_title(str(MEMBERS), "side-room", "Side Room", boards=("main", "side-room"))
reads("the display name comes before the backends title", "stackshot: Side Room")
_bt.set_title(str(MEMBERS), "side-room", "", boards=("main", "side-room"))
switch(second)
reads("with no display name and no backends title the address is next", "stackshot: side")
_ba.rename(str(MEMBERS), "side-room", "side-room", boards=("main", "side-room"))
ADDRESSES.write_text(json.dumps({"main": "acme"}), encoding="utf-8")
reads("with no address either, the id", "stackshot: side-room")

# ================================================================ a board with no front door keeps its config title exactly
plain = config("plain", "")
switch(plain)
reads("a board with no [behind_frontdoor] has no record: the name is empty, the config decides", "")
all_pages("no front door", SIDE_TITLE)
check("a board with no front door draws the config's title in its header and tab", Bd().title == SIDE_TITLE, Bd().title)
nofile = config("nofile", "main", members_file=str(T / "nowhere" / "members.json"))
switch(nofile)
check("a members file that is not there is no break: the board shows its id", _bdm.site_title() == "stackshot: main", _bdm.site_title())
check("... and its pages draw", all(header_and_tab(draw(Bd()))[0] == "stackshot: main" for draw in PAGES.values()))

# ================================================================ a rename shows at the next draw, with no restart; the home's kept draw goes stale at once
switch(os.environ["STACKSHOT_CONFIG"])
before = _bp._home_sig()
page_before = header_and_tab(Bd().html())[0]
_bt.set_title(str(MEMBERS), "main", "Renamed Host", boards=("main", "side-room"))
check("a rename shows on the next draw: header and tab", header_and_tab(Bd().html()) == ("stackshot: Renamed Host", "stackshot: Renamed Host") and page_before == "stackshot: acme-host", header_and_tab(Bd().html()))
check("the home page's kept draw is stale at once: the signature changes with the name", _bp._home_sig() != before and _bp._home_sig() == _bp._home_sig(), (before, _bp._home_sig()))
TITLES.write_text(json.dumps({"main": "acmepark"}), encoding="utf-8")
reads("the file edited by hand is read at the next call (the first board's data step)", "stackshot: acmepark")
check("the first board's header is exactly `stackshot: acmepark` once its display name is set", header_and_tab(Bd().html()) == ("stackshot: acmepark", "stackshot: acmepark"))

# ================================================================ the name is text: it is escaped where it is drawn
_bt.set_title(str(MEMBERS), "main", 'a <b>"x"</b> & y', boards=("main", "side-room"))
page = Bd().html()
check("markup in a display name is text on the page", "&lt;b&gt;" in page.split("<title>", 1)[1].split("</title>", 1)[0] and "a <b>" not in page.split("<body", 1)[1].split("</header>", 1)[0], page.split("<title>", 1)[1][:120])
check("... and reads back as the text it is", header_and_tab(page) == ('stackshot: a <b>"x"</b> & y', 'stackshot: a <b>"x"</b> & y'), header_and_tab(page))

# ================================================================ an unset or bad record never breaks a page
TITLES.unlink()
reads("no titles file: the address", "stackshot: acme")
TITLES.write_text("{not json", encoding="utf-8")
reads("a titles file that is not JSON: no display names, the address is shown", "stackshot: acme")
check("... and the page draws", header_and_tab(Bd().html())[0] == "stackshot: acme")
TITLES.write_text(json.dumps({"main": 5, "side-room": "x\ny"}), encoding="utf-8")
reads("a titles file with a value that is not a usable name: none of it is used", "stackshot: acme")
TITLES.write_text(json.dumps(["main"]), encoding="utf-8")
reads("a titles file that is not an object: the address", "stackshot: acme")
TITLES.unlink()
try:
    _bt.read_strict(str(MEMBERS))
    fine = True
except _bt.TitleError:
    fine = False
check("an absent file reads as {} for a write too", fine)
TITLES.write_text("{not json", encoding="utf-8")
try:
    _bt.set_title(str(MEMBERS), "main", "x", boards=("main",)); wrote = True
except _bt.TitleError as e:
    wrote = False; why = str(e)
check("a write never goes over a file it cannot read", not wrote and TITLES.read_text() == "{not json" and "not valid JSON" in why, why)
TITLES.unlink()

# ================================================================ set_title's rules
BOARDS = ("main", "side-room")
bad = {}
for label, board, text in (("a name that is too long", "main", "x" * 81), ("a board that is none of the boards", "ghost", "ok"), ("text with a control character kept in one line", "main", "a\x00b")):
    try:
        _bt.set_title(str(MEMBERS), board, text, boards=BOARDS); bad[label] = None
    except _bt.TitleError as e:
        bad[label] = str(e)
check("a name over 80 characters is refused", bad["a name that is too long"] and "80" in bad["a name that is too long"], bad)
check("a board that is no board of the list is refused", bad["a board that is none of the boards"] == "no board 'ghost'", bad)
check("a control character is refused", bad["text with a control character kept in one line"], bad)
check("a refused name leaves no file", not TITLES.exists())
check("white space is collapsed to one line", _bt.set_title(str(MEMBERS), "main", "  Acme \n  Team\t ", boards=BOARDS) == "Acme Team" and json.loads(TITLES.read_text()) == {"main": "Acme Team"}, TITLES.read_text())
check("a non-ASCII name is kept as written", _bt.set_title(str(MEMBERS), "main", "Café desk", boards=BOARDS) == "Café desk" and "Café desk" in TITLES.read_text(encoding="utf-8"))
check("no part of a write is left beside the file", sorted(p.name for p in T.glob(".board-titles-*")) == [])

# ================================================================ the boards list shows the same name; the manifest keeps the app's name
os.environ["STACKSHOT_CONFIG"] = config("first", "main", declared_title="Declared Main")
switch(os.environ["STACKSHOT_CONFIG"])
rows = _bdm.boards_of(ADA)
check("the list at / shows a board's display name first, then its backends title, then its id", dict(rows).get("acme") == "Café desk" and dict(rows).get("side-room") == "side-room", rows)
TITLES.unlink()
check("... and the backends title when there is no display name", dict(_bdm.boards_of(ADA)).get("acme") == "Declared Main", _bdm.boards_of(ADA))
# ================================================================ the owner's command
import argparse, contextlib, io
from stackshot import cli


def run(**ns):
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
        rc = cli.cmd_board_title(argparse.Namespace(**ns))
    return rc, buf.getvalue()


rc, out = run(board="main", title=None)
check("board-title with no name says the board has none and writes nothing", rc == 0 and "no display name" in out and not TITLES.exists(), (rc, out))
rc, out = run(board="main", title="Acme Team")
check("board-title sets the name (shown as `stackshot: Acme Team`)", rc == 0 and "'stackshot: Acme Team'" in out and json.loads(TITLES.read_text()) == {"main": "Acme Team"}, (rc, out))
rc, out = run(board="ghost", title="x")
check("board-title refuses a board that is none of the front door's boards", rc == 1 and "no board 'ghost'" in out, (rc, out))
rc, out = run(board="main", title="")
check("board-title with '' clears the name", rc == 0 and "no display name now" in out and json.loads(TITLES.read_text()) == {}, (rc, out))

check("the installed app keeps its own name", _bp._MANIFEST["name"] == "stackshot" and _bp._MANIFEST["short_name"] == "stackshot", _bp._MANIFEST["name"])

print(f"{len(ran) - len(fails)}/{len(ran)} checks passed")
sys.exit(1 if fails else 0)
