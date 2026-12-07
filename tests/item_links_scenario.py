"""Scenario test for the one builder of item links (github/ghsync.py `item_page` / `item_path`) — fixture data, no live store, no network.

Every link the board writes to one of its item pages is the board's address ([instance] board_url) followed by the builder's path, so a board with an address of its own
(`https://<host>/<address>`) writes `https://<host>/<address>/items/N` and a board without one writes `https://<host>/items/N`, byte for byte as before. Covers:
- a grep (the syntax tree of every module under stackshot/): no string spells a page address "/items/..." outside the builder, except the listed readers, route tables and page scripts;
- the same checks with and without a path in board_url: `_item_url`, `telling.notice_link` (and its no-board fallback), the mirrored issue's footer link, the reverse a write stores
  (`_unlink_ids`, which takes the new form and the old bare-origin form), the canvas page's item link check, and the claim audiences (the board's address and the origin, so a
  claim signed with the old string still holds after the switch).

    tests/run-suite item_links        → exit 0 / 1"""
import ast, json, logging, os, pathlib, re, sys
SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _scratch, _instance
tmp = _scratch.mkdtemp(prefix="itemlinks-"); T = pathlib.Path(tmp)
toml = _instance.apply(_instance.base_toml())
toml = toml.replace('session_links = "~/.local/state/salamander/fleet"', 'session_links = ""', 1); assert 'session_links = ""' in toml
for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"),
                 ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"), ("project_touch", f"{tmp}/touch"), ("timezone", "Asia/Dubai")):
    toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
toml, n = re.subn(r'(?m)^board_url = "[^"]*"', 'board_url = "https://board.example.org"', toml); assert n == 1
(T / "stackshot.toml").write_text(toml, encoding="utf-8")
os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off", STACKSHOT_FLEET_DIR=f"{tmp}/fleet"); os.environ.pop("STACKSHOT_URL", None)
for d in ("store/a", "fleet/a", "state", "secrets", "touch", "brain/projects"): (T / d).mkdir(parents=True)
(T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "testbox", "claude": "1.0.0"}))
(T / "store/next-id").write_text("10"); (T / "store/anchors.json").write_text("{}")
sys.path.insert(0, STACK); logging.disable(logging.CRITICAL)
fails = []
def check(name, cond, got=None):
    if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:400]}" if got is not None else ""))

# ---- the grep: where a string may spell an item page's address
ALLOWED = {      # path -> why a string there may hold "/items/"
    "stackshot/github/ghsync.py": "the builder",
    "stackshot/model/ids.py": "reads an address (the matchers of an id in a path or a text)",
    "stackshot/projects/pages.py": "reads an address (a matcher)",
    "stackshot/router/router_live.py": "reads an address (a matcher)",
    "stackshot/web/routes/answers.py": "reads an address (the back path matcher) and registers the write routes",
    "stackshot/web/routes/answer_frame.py": "registers its route and reads the route's name",
    "stackshot/web/routes/brief.py": "registers its route",
    "stackshot/web/auth/render_cookie.py": "reads an address (the page-view matcher of the read-only cookie)",
    "stackshot/web/routes/memo_files.py": "registers its routes",
    "stackshot/web/routes/client_api.py": "registers the client routes",
    "stackshot/web/app.py": "the write-route guard's path prefixes",
    "stackshot/web/tools/get.py": "the client files route (a machine address, not a page)",
    "stackshot/fleet/client.py": "a request path to the board's own API",
    "stackshot/web/ui/brief_assets.py": "a page script: its root is replaced by the prefix when the page is drawn",
    "stackshot/web/ui/render.py": "a page script: its root is replaced by the prefix when the page is drawn",
    "stackshot/web/ui/render_js.py": "a page script: its root is replaced by the prefix when the page is drawn",
}
def strings(path):
    t = ast.parse(path.read_text(encoding="utf-8"))
    docs = set()
    for n in ast.walk(t):
        if isinstance(n, (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) and n.body and isinstance(n.body[0], ast.Expr) and isinstance(n.body[0].value, ast.Constant):
            docs.add(id(n.body[0].value))
    for n in ast.walk(t):
        if isinstance(n, ast.Constant) and isinstance(n.value, str) and id(n) not in docs:
            yield n.lineno, n.value
bad = []
for p in sorted((pathlib.Path(STACK) / "stackshot").rglob("*.py")):
    rel = str(p.relative_to(STACK))
    if rel in ALLOWED: continue
    for line, s in strings(p):
        if "/items/" in s or s.startswith("items/"): bad.append(f"{rel}:{line}: {s[:60]!r}")
check("no string outside the builder (and the listed readers) spells an item page address: use ghsync.item_page / item_path", not bad, bad)
b = pathlib.Path(STACK, "stackshot/github/ghsync.py"); check("the builder itself spells /items/ once", sum(s.count("/items/") for _l, s in strings(b)) == 1)

# ---- the same output, with and without a path in board_url
from stackshot.github import ghsync as _gh
from stackshot.core import instance as _inst
from stackshot.core import config as _cfg
from stackshot.model import ids as _ids
from stackshot.service import telling, canvas_page
from stackshot.web import middleware as _mw
from stackshot.service import caller_pass
ORIGIN = "https://board.example.org"; BW = "bo" + "ard"
n7 = _gh.href_id("g7")
check("item_page / item_path", _gh.item_page("s5") == "/items/s5" and _gh.item_page("7", "/brief") == "/items/7/brief" and _gh.item_path("g7", "/answer") == f"/items/{n7}/answer")
for prefix in ("", "/zebra"):
    base = ORIGIN + prefix; tag = prefix or "no prefix"
    _inst.BOARD_URL = base + "/"
    _gh.board_url = lambda base=base: base
    check(f"{tag}: _item_url", _ids._item_url("g7") == f"{base}/items/{n7}", _ids._item_url("g7"))
    check(f"{tag}: _item_url of a letter id", _ids._item_url("s5") == f"{base}/items/s5", _ids._item_url("s5"))
    check(f"{tag}: notice_link", telling.notice_link("g7") == f"{base}/items/{n7}")
    _inst.BOARD_URL = ""
    check(f"{tag}: notice_link with no board address is the bare path", telling.notice_link("g7") == f"/items/{n7}", telling.notice_link("g7"))
    _inst.BOARD_URL = base
    body = _gh.body_of("g7", {"subject": "x"})
    check(f"{tag}: the mirrored issue's footer link", f"]({base}/items/{n7})" in body, body)
    # the reverse a write stores: the link as the board writes it now, and the old form from before the board had a name
    for form, start in (("new", base), ("old", ORIGIN)):
        got = _mw._unlink_ids(f"see [board#{n7}]({start}/items/{n7}) now")
        check(f"{tag}: unlink a board#N link ({form} form)", got == f"see board#{n7} now", got)
        check(f"{tag}: unlink a letter id link ({form} form)", _mw._unlink_ids(f"[s5]({start}/items/s5)") == "s5")
        check(f"{tag}: unlink a temporary id link ({form} form)", _mw._unlink_ids(f"[{BW}-tmp-m#3]({start}/items/{BW}-tmp-m-3)") == f"{BW}-tmp-m#3")
        got = canvas_page.item_link(f'<a href="{start}/items/{n7}">board#{n7}</a>', base)
        check(f"{tag}: the canvas page's item link ({form} form)", got == int(n7), got)
    other = "[s5](https://other.example.org/items/s5)"
    check(f"{tag}: another host's link stays", _mw._unlink_ids(other) == other)
    under_other = f"[s5]({ORIGIN}/other/items/s5)"
    check(f"{tag}: a link on this host under another address stays", prefix == "" or _mw._unlink_ids(under_other) == under_other)
    # a claim's audience: the board's address and its origin (the string a claim carried before the board had a name)
    _real = _cfg.get
    _cfg.get = lambda sec, key=None, *a, **k: base + "/" if (sec, key) == ("instance", "board_url") else _real(sec, key, *a, **k)
    try: auds = caller_pass._audiences()
    finally: _cfg.get = _real
    check(f"{tag}: claim audiences", auds == {base, ORIGIN}, auds)

# no prefix: exactly the strings the board wrote before the builder
_inst.BOARD_URL = ORIGIN
check("no prefix: the link is byte for byte the old one", _ids._item_url("g7") == f"{ORIGIN}/items/{n7}" and telling.notice_link("g7") == f"{ORIGIN}/items/{n7}")

# the canvas tool and the links: a read answers the page's source untouched, a save stores a page plain, another tool's reply is still linked
import asyncio, types
(T / "store/g").mkdir(exist_ok=True); (T / f"store/g/{n7}.json").write_text(json.dumps({"id": n7, "subject": "x"}))
_inst.BOARD_URL = ORIGIN; _gh.board_url = lambda: ORIGIN
PLAIN = f'<p><a href="{ORIGIN}/items/{n7}">board#{n7}</a> and g{n7}</p>'
LINKED = f'<p><a href="{ORIGIN}/items/{n7}">[board#{n7}]({ORIGIN}/items/{n7})</a></p>'
def call(name, args, text):
    seen = []
    async def nxt(ctx):
        seen.append(dict(ctx.message.arguments))
        return types.SimpleNamespace(content=[types.SimpleNamespace(type="text", text=text)], structured_content={"result": text})
    ctx = types.SimpleNamespace(message=types.SimpleNamespace(name=name, arguments=args))
    r = asyncio.run(_mw._LinkIds().on_call_tool(ctx, nxt))
    return r, seen[0]
r, _a = call("canvas", {"action": "read", "number": 7}, PLAIN)
check("canvas read: the reply is byte-identical, in content and structured_content", r.content[0].text == PLAIN and r.structured_content["result"] == PLAIN, (r.content[0].text, r.structured_content))
r, _a = call("canvas", {"action": "list"}, f"7 12 bytes now {ORIGIN}/canvas/7 board#{n7}")
check("canvas list: the reply stays linked", f"[board#{n7}]({ORIGIN}/items/{n7})" in r.content[0].text, r.content[0].text)
for act in ("add", "update"):
    r, a = call("canvas", {"action": act, "number": 7, "page": LINKED, "title": f"board#{n7}"}, "ok")
    check(f"canvas {act}: a linked board id in the page is stored plain", a["page"] == f'<p><a href="{ORIGIN}/items/{n7}">board#{n7}</a></p>', a["page"])
    check(f"canvas {act}: the other arguments are untouched", a["title"] == f"board#{n7}" and a["action"] == act and a["number"] == 7, a)
r, _a = call("get", {"id": "g" + n7}, f"see board#{n7}")
check("another tool's reply (get) is still linked", r.content[0].text == f"see [board#{n7}]({ORIGIN}/items/{n7})" and r.structured_content["result"] == r.content[0].text, r.content[0].text)

print("ok" if not fails else f"{len(fails)} failed")
sys.exit(1 if fails else 0)
