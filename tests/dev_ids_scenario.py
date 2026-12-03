"""Scenario test for a board whose items are stored under the [ids] letter and have no GitHub issue: with `[github] issues_letter` set to that letter the board writes them as
<board name>#<n> and links /items/<n>, and every older form still names the same item. Fixture data, no live store, no network, no server process (the modules are
called in-process, the pages through a TestClient, on a temporary config).

Covers: the id as shown and its page address; every way a session writes the item (<n>, #<n>, <board name>#<n>, board#<n>, <board name>#<letter><n>, #<letter><n>, <letter><n>) reads as the one
stored id through the tool's own id reader (`_norm_id`); a letter that is not the board's or another board's name is no id of this board; a write's bare <letter><n> is rewritten as shown, a
qualified one is left to be read; the new page serves and the old /items/<letter><n> is a 301 to it; a board that keeps the default issues letter g is as it was.

    tests/run-suite dev_ids        → exit 0 / 1"""
import json, os, re, sys, pathlib, logging
SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _scratch, _instance
tmp = _scratch.mkdtemp(prefix="devids-"); T = pathlib.Path(tmp)
toml = _instance.apply(_instance.base_toml())
for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"),
                 ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"), ("project_touch", f"{tmp}/touch"), ("rules", f"{tmp}/RULES.md"), ("timezone", "Asia/Dubai")):
    toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
toml, n = re.subn(r'(?m)^prefixes = .*$', 'prefixes = ["[work] ", "[home] "]', toml); assert n == 1
toml, n = re.subn(r"(?m)^require_marks = true", "require_marks = false", toml); assert n == 1
(T / "stackshot.toml").write_text(toml, encoding="utf-8")
(T / "RULES.md").write_text("# rules\n\n" + "- a rule the connector serves, long enough to count as a rulebook.\n" * 20, encoding="utf-8")
os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off", STACKSHOT_FLEET_DIR=f"{tmp}/fleet"); os.environ.pop("STACKSHOT_URL", None)
os.environ.pop("CLAUDE_CODE_SESSION_ID", None)
for d in ("store/s", "store/g", "fleet/a", "state/anchor-hub", "brain/projects", "brain/infra"): (T / d).mkdir(parents=True)
N = 41; (T / "store/next-id").write_text(str(N - 1)); (T / "store/anchors.json").write_text("{}")
sys.path.insert(0, STACK); logging.disable(logging.INFO)
fails = []; ran = []
def check(name, cond, got=None):
    ran.append(name)
    if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:700]}" if got is not None else ""))

from fastmcp.exceptions import ToolError
from starlette.testclient import TestClient
from stackshot.core import config as _cfg
from stackshot.github import ghsync as G
from stackshot.model import ids as _ids
from stackshot.service import store as _store
from stackshot.web import server
from stackshot.web.tools import create as _wt_create
from stackshot.projects import pages as _pages
from stackshot.web import publish as _web_publish
from stackshot.web.tools import anchors as _wt_anchors
_web_publish._publish = _wt_anchors._publish = lambda: None
_pages.cmd_registry(quiet=True)
def made(subject):
    return re.search(r"created (\S+)", _wt_create._create(subject=subject, description="- A thing\n- It lives here\n- Finished when it works", project="projects/alpha", owner="home-here", next="home-here: do the thing")).group(1)

(T / "brain/projects/alpha.md").write_text("---\ntype: project\ntitle: Alpha\ndisplay-name: home\nagents:\n  home-here: talks to Oliver\nstatus: active\n---\n\n# x\n", encoding="utf-8")

_cfg.CFG.setdefault("web", {}); _cfg.CFG.setdefault("github", {})
def board(name, letter):
    _cfg.CFG["web"]["path_prefix"] = name; _cfg.CFG["github"]["issues_letter"] = letter
def reads(text, bare=True):
    try: return _ids._norm_id(text, bare=bare)
    except ToolError as e: return f"refused: {str(e)[:60]}"

D, S, H = "pier-dev", "s", "#"          # the board's name, its [ids] letter, the hash of a qualified id
def q(name, n, letter=""): return f"{name}{H}{letter}{n}"
sid = f"{S}{N}"; sid2 = f"{S}{N + 1}"
page_new, page_old = f"/items/{N}", f"/items/{sid}"
# the items are made as the board makes them: [ids] letter s, no GitHub issue
board(D, S)
first, second = made("[home] first item"), made("[home] second item")
check("the fixture items are stored as s<n> at s/<n>.json", first in (sid, q(D, N)) and second in (sid2, q(D, N + 1)) and (T / f"store/{S}/{N}.json").exists(), (first, second))
(T / "store/g/7.json").write_text(json.dumps({"id": "g7"}))

# ---- 1. the board: its s<n> items are <board name>#<n>
check("shown: the item is <board name>#<n>, its page /items/<n>, an item of another letter is as stored", G.shown(sid) == q(D, N) and G.href_id(sid) == str(N) and G.item_path(sid) == page_new
      and G.shown("a12") == "a12" and G.shown("l3").endswith(H + "3") and G.shown("g7") == "g7", (G.shown(sid), G.href_id(sid), G.shown("a12")))
forms = [sid, sid.upper(), str(N), H + str(N), q(D, N), q(D.title(), N), q("board", N), q(D, N, S), H + S + str(N), q(D, N, S.upper())]
got = {f: reads(f) for f in forms}
check("every form of the item reads as the one stored id", all(v == sid for v in got.values()), got)
odd = (q(D, N, "x"), q("other", N), q(D, "0" + str(N)))
check("a letter that is not the board's, a name that is not the board's and a padded number read as no id here", all(reads(f) != sid for f in odd), {f: reads(f) for f in odd})
check("a store read through each form is the same item", {_store._load(reads(f))["subject"] for f in forms} == {"[home] first item"}, {f: _store._load(reads(f)).get("subject") for f in forms})
check("without bare=True a bare number is no id (a pass reading stored data), the qualified forms still are", str(reads(str(N), bare=False)).startswith("refused") and reads(q(D, N), bare=False) == sid and reads(q(D, N, S), bare=False) == sid)
link = f"[{sid}](https://x.example/items/{sid})"
check("a write's bare s<n> shows as <board name>#<n>; a qualified id, a link and code are left alone",
      _store._shown_ids(f"take {sid} now") == f"take {q(D, N)} now" and _store._shown_ids(f"take {q(D, N, S)} now") == f"take {q(D, N, S)} now"
      and _store._shown_ids(f"`{sid}`") == f"`{sid}`" and _store._shown_ids(link) == link and _store._shown_ids(f"{S}999 is none") == f"{S}999 is none",
      (_store._shown_ids(f"take {sid} now"), _store._shown_ids(f"take {q(D, N, S)} now")))
from stackshot.service import agent_names as _agent_names
refs = _agent_names._item_refs(f"see {q(D, N, S)} and {sid2}, then {page_old} and {page_new} and {q(D, N)}")
check("a text that names the item in any form names it, each once (the receiver's reader)", refs == [sid, sid2], refs)

with TestClient(server.mcp.http_app()) as c:
    same = lambda r: re.sub(r'data-ts="\d+"', "", r.text)      # the page's "rendered <time>" stamp is the second it was drawn: two draws of one page differ in it by design
    new = c.get(page_new, follow_redirects=False); old = c.get(page_old, follow_redirects=False); old_follow = c.get(page_old); none = c.get("/items/999", follow_redirects=False)
    check("the page is /items/<n>; the old /items/<letter><n> is a 301 to it and opens the same page; an unknown number is 404",
          new.status_code == 200 and old.status_code == 301 and old.headers["location"] == page_new and old_follow.status_code == 200 and same(old_follow) == same(new) and none.status_code == 404,
          (new.status_code, new.text[:200], old.status_code, old.headers.get("location"), old_follow.status_code, none.status_code))
    check("the page writes the item as <board name>#<n> and no <letter><n> label", q(D, N) in new.text and not re.search(f">{sid}<", new.text), re.findall(f"[^>]{{0,30}}{sid}[^<]{{0,30}}", new.text)[:3])

# ---- 2. a board that keeps the default issues letter: nothing changes
A = "acme"
board(A, "g")
check("issues letter g: g7 is <name>#7 at /items/7, s7 stays s7, an older letter is as stored", G.shown("g7") == q(A, 7) and G.href_id("g7") == "7" and G.shown("s7") == "s7" and G.href_id("s7") == "s7", (G.shown("g7"), G.shown("s7")))
fs = ("7", H + "7", q(A, 7), q("board", 7), "g7", q(A, 7, "g"), "s7")
got = {f: reads(f) for f in fs}
check("issues letter g: 7, #7, <name>#7, the board word and g7 read as g7 as before; s7 is s7; <name>#g7 reads as g7 too", got == dict(zip(fs, ("g7",) * 6 + ("s7",))), got)
check("issues letter g: <name>#s7 is no item of this board (s is not its issues letter)", reads(q(A, 7, "s")) != "s7", reads(q(A, 7, "s")))

print(f"{len(ran) - len(fails)}/{len(ran)} checks passed")
sys.exit(1 if fails else 0)
