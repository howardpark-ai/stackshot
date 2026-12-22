"""Scenario test for the rule a board's name must pass (stackshot/core/board_names.py): the name is the first part of the board's web address, so it must be a safe
path segment and must not be one the server or the edge already answers. Fixture data, no network, no server process (the real app is built, never started).

Covers: valid() on its own (a reason for a refused name, None for an accepted one); every reserved word refused in lower, capitalized and upper case with the reserved reason;
the slug edges (empty, one letter, 33 characters, a leading digit or hyphen, a dot, a slash, a percent-encoded slash, a backslash, a space inside and trailing, a newline,
non-ASCII look-alikes of ASCII letters, a non-text value) and the 2 and 32 character limits; the names in use and the two new boards accepted; the route table of the real
app, every first path segment of which must be reserved (so a later route cannot silently take a board's name); the front door's config load refusing a backend with a
refused name and saying why; and a board's `[behind_frontdoor] board_name` named in the config notes and leaving the board with no members.

    tests/run-suite board_names        → exit 0 / 1"""
import json, logging, os, pathlib, re, sys

SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _scratch, _instance
tmp = _scratch.mkdtemp(prefix="boardnames-"); T = pathlib.Path(tmp)
toml = _instance.apply(_instance.base_toml())
toml = toml.replace('session_links = "~/.local/state/salamander/fleet"', 'session_links = ""', 1); assert 'session_links = ""' in toml   # never the host's sala store
for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"),
                 ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"), ("project_touch", f"{tmp}/touch"), ("rules", f"{tmp}/RULES.md"), ("timezone", "Asia/Dubai")):
    toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
toml, n = re.subn(r'(?m)^prefixes = .*$', 'prefixes = ["[work] ", "[home] "]', toml); assert n == 1
(T / "stackshot.toml").write_text(toml, encoding="utf-8")
(T / "RULES.md").write_text("# rules\n\n" + "- a rule the connector serves, long enough to count as a rulebook.\n" * 20, encoding="utf-8")
os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off", STACKSHOT_FLEET_DIR=f"{tmp}/fleet"); os.environ.pop("STACKSHOT_URL", None)
os.environ.pop("CLAUDE_CODE_SESSION_ID", None)
for d in ("store/a", "fleet/a", "state", "brain/projects", "brain/infra", "secrets"): (T / d).mkdir(parents=True)
(T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "testbox", "claude": "1.0.0"}))
(T / "fleet/a/sessions.json").write_text("{}")
(T / "store/next-id").write_text("10"); (T / "store/anchors.json").write_text("{}")
sys.path.insert(0, STACK); logging.disable(logging.INFO)
fails = []; ran = []
def check(name, cond, got=None):
    ran.append(name)
    if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:700]}" if got is not None else ""))

from stackshot.core import board_names as bn, behind_door_settings
from stackshot.core import frontdoor_config as fc
from stackshot.frontdoor import config as fdconf

# ---- 1. the names in use and the two new boards pass
for ok in ("main", "brain", "barn", "team-high", "lab-dev", "ab", "a1", "a" + "b" * 31, "team-forge2", "box-b"):
    check(f"accepted: {ok!r}", bn.valid(ok) is None, bn.valid(ok))

# ---- 2. every reserved word is refused in three cases, with the reserved reason
MUST = ("items canvas mockup login api client files search closed projects runners audits boards static fonts favicon.svg manifest.webmanifest apple-touch-icon.png "
        "for-you landed prefs routing audit frontdoor admin new infra verify hook well-known authorize token register consent auth join mcp healthz ui "
        "overview machines usage lane jobs find side harness board chat s").split()
check("the reserved set holds every word the plan names", [w for w in MUST if w not in bn.RESERVED] == [], [w for w in MUST if w not in bn.RESERVED])
check("every reserved word is lower case", [w for w in bn.RESERVED if w != w.lower()] == [])
for w in sorted(bn.RESERVED):
    for form in (w, w.capitalize(), w.upper()):
        why = bn.valid(form)
        check(f"reserved {form!r} is refused as reserved", bool(why) and "reserved" in why, why)

# ---- 3. the slug edges
def u(*codes): return "".join(chr(c) for c in codes)
EDGES = {
    "empty": "", "one letter": "a", "33 characters": "a" * 33, "leading digit": "1abc", "leading hyphen": "-abc", "only digits": "12", "dot": "a.b", "slash": "a/b",
    "leading slash": "/ab", "percent-encoded slash": "a%2fb", "percent-encoded slash in upper case": "a%2Fb", "percent sign": "a%b", "backslash": "a" + chr(92) + "b",
    "underscore": "a_b", "inner space": "a b", "trailing space": "ab ", "leading space": " ab", "trailing newline": "ab" + chr(10), "tab": "a" + chr(9) + "b",
    "upper case": "Alpha", "mixed case": "aLpha", "cyrillic a": u(0x430) + "bc", "cyrillic o inside": "d" + u(0x43e) + "me", "fullwidth letters": u(0xff41, 0xff42),
    "dotless i": "m" + u(0x131) + "n", "kelvin sign": "bran" + u(0x212a), "long s": u(0x17f) + "ide", "accented e": "caf" + u(0xe9), "zero width space": "ab" + u(0x200b) + "c",
    "right-to-left mark": "ab" + u(0x200f), "null byte": "ab" + chr(0), "query": "ab?x", "fragment": "ab#x", "colon": "a:b", "at": "a@b", "dot dot": "..",
}
for label, name in EDGES.items():
    why = bn.valid(name)
    check(f"refused: {label}", isinstance(why, str) and bool(why), why)
check("a reason names the rule for a slug fault", "lower-case letters, digits and hyphens" in (bn.valid("1abc") or ""), bn.valid("1abc"))
check("a refused name's reason is one line", all("\n" not in (bn.valid(n) or "") for n in EDGES.values()))
check("a very long name's reason stays short", len(bn.valid("a" * 5000) or "") < 400, len(bn.valid("a" * 5000) or ""))
check("32 characters is accepted, 33 refused", bn.valid("a" * 32) is None and bn.valid("a" * 33) is not None)
check("a name that is not text is refused", all(bn.valid(v) for v in (None, 5, b"main", ["main"], True)), [bn.valid(v) for v in (None, 5, b"main")])
check("a reserved look-alike through case folding is refused (kelvin sign in token)", bn.valid("to" + u(0x212a) + "en") is not None)

# ---- 3b. a configured page directory is a name the page route answers
from stackshot.core import config as _cfg
check("a page directory of [pages] dirs is refused by name", all(bn.valid(d) for d in _cfg.page_dirs()), _cfg.page_dirs())
_cfg.CFG["pages"]["dirs"] = ["projects", "infra", "labs", "deep/er"]
try:
    for d in ("labs", "Labs", "deep", "projects", "infra"):
        why = bn.valid(d)
        check(f"configured page dir {d!r} is refused", bool(why) and "reserved" in why, why)
    check("main and brain still pass beside configured page dirs", bn.valid("main") is None and bn.valid("brain") is None)
finally:
    _cfg.CFG["pages"]["dirs"] = ["projects"]
check("a name that is no longer a page dir passes", bn.valid("labs") is None, bn.valid("labs"))

# ---- 4. the route table of the real app: every first path segment is reserved
from stackshot.web import server
app = server.mcp.http_app()
def first_segment(path):
    seg = path.strip("/").split("/", 1)[0]
    return None if not seg or seg.startswith("{") else seg      # the root, and a path whose first part is a parameter, name no word
def walk(routes, prefix=""):
    for r in routes:
        path = prefix + (getattr(r, "path", "") or "")
        sub = getattr(r, "routes", None)
        if sub is not None: yield from walk(sub, path)
        else: yield path
paths = sorted(set(walk(app.routes)))
segments = {first_segment(p) for p in paths} - {None}
check("the real app's route table was read (it has routes and some first segments)", len(paths) > 20 and len(segments) > 10, (len(paths), len(segments)))
check("the table has the items, canvas and client routes", {"items", "canvas", "client"} <= segments, sorted(segments))
missing = sorted(s for s in segments if s.lower() not in bn.RESERVED)
check("every first path segment of every route is reserved (add it to RESERVED in core/board_names.py)", missing == [], missing)
check("no route's first segment is a valid board name", [s for s in segments if bn.valid(s) is None] == [], [s for s in segments if bn.valid(s) is None])

# ---- 5. the front door's config load refuses a backend with a refused name
def door_cfg(*names):
    secret = T / "ident.key"; secret.write_text("x" * 40 + "\n"); secret.chmod(0o600)
    members = T / "members.json"; members.write_text("{}")
    tok = T / "b.token"; tok.write_text("t" * 40 + "\n"); tok.chmod(0o600)
    return {"frontdoor": {"identity_header": "x-forwarded-user", "identity_secret_file": str(secret), "members_file": str(members),
                          "backends": [{"name": n, "kind": "board", "url": f"http://127.0.0.1:{8010 + i}/mcp", "token_file": str(tok)} for i, n in enumerate(names)]}}
def load_error(*names):
    try: fdconf.load(door_cfg(*names)); return None
    except fdconf.ConfigError as e: return str(e)
check("a front door with the names in use loads", load_error("main", "brain", "team-high", "lab-dev") is None, load_error("main", "brain", "team-high", "lab-dev"))
for bad in ("items", "Canvas", "LOGIN", "1abc", "a", "Main", "a" * 33, "team.one"):
    why = load_error("main", bad)
    check(f"front door load refuses a backend named {bad!r} and says why", bool(why) and repr(bad) in why and bn.valid(bad)[:30] in why, why)

# ---- 6. a board's board_name: the config note names the reason, and the board has no members until it is fixed
def door_settings(name):
    cfg = {"behind_frontdoor": {"identity_secret_file": str(T / "ident.key"), "members_file": str(T / "members.json"), "board_name": name}}
    return behind_door_settings.parse(cfg)
for bad in ("items", "Canvas", "LOGIN"):
    s, notes = door_settings(bad)
    check(f"board_name {bad!r}: a note carries the reason and the board name is unset", any(bn.valid(bad)[:40] in n for n in notes) and s.board == "", (s.board, notes))
for ok in ("main", "team-high", "lab-dev"):
    s, notes = door_settings(ok)
    check(f"board_name {ok!r}: no note, name kept", s.board == ok and not any("board_name" in n for n in notes), (s.board, notes))

# ---- 7. the owner's names: refused for every board but the first, and the first board's address opens under both
check("the owner's names are howard and howardpark, nothing else", bn.OWNER_NAMES == ("howard", "howardpark") and bn.OWNER_BOARD == "main", (bn.OWNER_NAMES, bn.OWNER_BOARD))
check("the owner's names are not in the route table's reserved set (they stay a board's address)", not set(bn.OWNER_NAMES) & bn.RESERVED)
for nm in ("howard", "howardpark"):
    why = bn.owner_refusal(nm, "barn")
    check(f"{nm!r} is refused for another board with the reserved-for-the-first-board text", bool(why) and "reserved for the first board" in why, why)
    check(f"{nm!r} is refused for a board named like it", bn.owner_refusal(nm, nm.lower()) is not None)
    check(f"{nm!r} stays a usable address in form (the first board keeps it)", bn.valid(nm) is None and bn.owner_refusal(nm, "main") is None, bn.valid(nm))
for nm in ("howard-2", "howardpar", "howards", "barn", "main"):
    check(f"{nm!r} is not an owner's name", bn.owner_refusal(nm, "barn") is None, bn.owner_refusal(nm, "barn"))
check("the first board at howard also opens under howardpark", bn.aliases("howard", "main") == ("howardpark",), bn.aliases("howard", "main"))
check("the first board at howardpark also opens under howard", bn.aliases("howardpark", "main") == ("howard",))
check("another board at howard has no alias", bn.aliases("howard", "barn") == ())
check("the first board at another address has no alias", bn.aliases("pat", "main") == ())

import asyncio
from stackshot.web import app as webapp
seen: list[str] = []
async def inner(scope, receive, send):
    seen.append(scope["path"])
    await send({"type": "http.response.start", "status": 200, "headers": [(b"content-type", b"text/plain")]})
    await send({"type": "http.response.body", "body": b"ok"})
def call(wrapper, path):
    status: list[int] = []
    async def send(m):
        if m["type"] == "http.response.start": status.append(m["status"])
    async def receive(): return {"type": "http.request", "body": b"", "more_body": False}
    scope = {"type": "http", "method": "GET", "path": path, "raw_path": path.encode(), "query_string": b"", "headers": [], "scheme": "http", "server": ("x", 80)}
    seen.clear(); asyncio.run(wrapper(scope, receive, send))
    return status[0], list(seen)
first = webapp.BoardAddress(inner, "/howard", bn.aliases("howard", "main"))
other = webapp.BoardAddress(inner, "/howard", bn.aliases("howard", "barn"))
check("the first board answers /howard/ items", call(first, "/howard/items/1") == (200, ["/items/1"]), call(first, "/howard/items/1"))
check("the first board answers the same page at /howardpark/", call(first, "/howardpark/items/1") == (200, ["/items/1"]), call(first, "/howardpark/items/1"))
check("the first board answers its home at /howardpark/", call(first, "/howardpark/") == (200, ["/"]), call(first, "/howardpark/"))
check("an unknown name is still not found", call(first, "/nobody/items/1") == (404, []), call(first, "/nobody/items/1"))
check("a tricked alias is not found", call(first, "/howardpark/../items/1")[0] == 404 and call(first, "/Howardpark/items/1")[0] == 404 and call(first, "//howardpark/items/1")[0] == 404)
check("a machine route under the alias is not found", call(first, "/howardpark/mcp")[0] == 404, call(first, "/howardpark/mcp"))
check("any other board does not open at howardpark", call(other, "/howardpark/items/1") == (404, []), call(other, "/howardpark/items/1"))
check("a board with no alias does not open at a name that is not its own", call(webapp.BoardAddress(inner, "/barn"), "/howardpark/items/1") == (404, []))

# ---- 8. a board's aliases (`[board] aliases`): read where the name is read, redirected as an address, accepted as a call's `board`, never written
from stackshot.github import ghsync as gh
from stackshot.model import model_guards as mg
from stackshot.web.tools import get as get_tool
from stackshot.core import board_addresses as ba
held = {"barn": "the board 'barn'"}
ok, why = bn.alias_problems(["ac", "a2"], "acme", held)
check("aliases: two good aliases stand with no line", ok == ("ac", "a2") and why == [], (ok, why))
for bad, word in (("items", "reserved"), ("acme", "own name"), ("barn", "barn"), ("A", "not allowed"), ("a", "not allowed"), ("1ab", "not allowed"), ("x" * 33, "not allowed"), (7, "text")):
    ok, why = bn.alias_problems([bad], "acme", held)
    check(f"aliases: {bad!r} is refused with its reason", ok == () and len(why) == 1 and word in why[0], (ok, why))
ok, why = bn.alias_problems(["ac", "ac"], "acme", held)
check("aliases: a name listed twice stands once and the second is told", ok == ("ac",) and len(why) == 1 and "twice" in why[0], (ok, why))
check("aliases: a value that is no list gives no alias and a line", bn.alias_problems("ac", "acme", held)[0] == () and bn.alias_problems("ac", "acme", held)[1])
check("aliases: a board with no name has none", bn.alias_problems(["ac"], "", held)[0] == ())

_cfg.CFG.setdefault("web", {}); _cfg.CFG.setdefault("board", {})
_was = (_cfg.CFG["web"].get("path_prefix"), _cfg.CFG["board"].get("aliases"))
def with_aliases(prefix, aliases):
    _cfg.CFG["web"]["path_prefix"] = prefix
    if aliases is None: _cfg.CFG["board"].pop("aliases", None)
    else: _cfg.CFG["board"]["aliases"] = aliases
try:
    with_aliases("acme", None)
    check("no alias set: the item id words are board and the name, as before", bn.id_names() == ("board", "acme") and bn.aliases_of("acme") == () and bn.canonical("ac") == "ac")
    with_aliases("acme", ["ac"])
    check("alias: id_names reads board, the own name, the alias; the own name is what is written", bn.id_names() == ("board", "acme", "ac") and bn.id_prefix() == "acme" == gh.id_prefix(), (bn.id_names(), bn.id_prefix()))
    check("alias: canonical maps the alias (any case) to the name, and leaves any other text as it came", bn.canonical("ac") == "acme" and bn.canonical("Ac") == "acme" and bn.canonical("acme") == "acme" and bn.canonical("zed") == "zed" and bn.canonical("Zed") == "Zed")
    check("alias: aliases_of is the board's own only", bn.aliases_of("acme") == ("ac",) and bn.aliases_of("ACME") == ("ac",) and bn.aliases_of("zed") == ())
    for text in ("ac#7", "Ac#7", "acme#7", "ACME#7", bn.id_names()[0] + "#7", "#7"):
        check(f"alias: {text!r} reads as item 7 of the board", gh.norm(text) == gh.norm("acme#7") != "" or text == "#7" and gh.norm(text) == gh.norm("acme#7"), (gh.norm(text), gh.norm("acme#7")))
    check("alias: a name that is neither the name nor an alias is no item of this board (as before)", gh.norm("zed#7") == "" and gh.norm("ac2#7") == "")
    check("alias: the shown id carries the name, never the alias", gh.shown(gh.norm("ac#7")) == "acme#7", gh.shown(gh.norm("ac#7")))
    check("alias: as_shown writes a stored alias id with the name", gh.as_shown("ac#7") == "acme#7", gh.as_shown("ac#7"))
    check("alias: id_forms gives every form of an id", set(gh.id_forms("acme#7")) == {"acme#7", bn.id_names()[0] + "#7", "ac#7"}, gh.id_forms("acme#7"))
    check("alias: the model guards read ac#7 and Ac#7 as item 7", [m.group(1) for m in mg._BOARD_REF_RX.finditer("see ac#7 and Ac#7, zed#7")] == ["7", "7"], [m.group(1) for m in mg._BOARD_REF_RX.finditer("see ac#7 and Ac#7, zed#7")])
    check("alias: get's board-reference pattern reads ac#7", [m.group(1) for m in get_tool._BOARD_REF_RX.finditer("see ac#7")] == ["7"])
    check("alias: the address check refuses a new board's name and address equal to the alias", ba.Roster(("main",)).refusal("ac") is not None and "alias" in ba.Roster(("main",)).refusal("ac")[0] and ba.Roster(("main",)).refusal("zed") is None, ba.Roster(("main",)).refusal("ac"))
    from stackshot.core import board_create
    try: board_create.check_name("ac"); refused_create = False
    except board_create.CreateError as e: refused_create = "alias" in str(e)
    check("alias: board-create refuses a new board named like the alias", refused_create)

    # the web address: /ac/... redirects (308, path and query kept) to /acme/..., for a caller that passes the board check; any other name keeps its answer
    def redirect(wrapper, path, query=b"", method="GET"):
        out: dict = {}
        async def send(m):
            if m["type"] == "http.response.start": out["status"] = m["status"]; out["headers"] = {k.decode().lower(): v.decode() for k, v in m["headers"]}
        async def receive(): return {"type": "http.request", "body": b"", "more_body": False}
        scope = {"type": "http", "method": method, "path": path, "raw_path": path.encode(), "query_string": query, "headers": [], "scheme": "http", "server": ("x", 80)}
        seen.clear(); asyncio.run(wrapper(scope, receive, send))
        return out.get("status"), out.get("headers", {}).get("location"), list(seen)
    acme = webapp.BoardAddress(inner, "/acme")
    check("alias: /ac/items/7?x=1 is a permanent redirect to /acme/items/7?x=1 and reaches no page", redirect(acme, "/ac/items/7", b"x=1") == (308, "/acme/items/7?x=1", []), redirect(acme, "/ac/items/7", b"x=1"))
    check("alias: /ac/ and /ac redirect to the board's home", redirect(acme, "/ac/")[:2] == (308, "/acme/") and redirect(acme, "/ac")[:2] == (308, "/acme/") or redirect(acme, "/ac")[:2] == (308, "/acme"), (redirect(acme, "/ac/"), redirect(acme, "/ac")))
    check("alias: a POST to the alias redirects too, keeping the method (308)", redirect(acme, "/ac/items/7", method="POST")[:2] == (308, "/acme/items/7"))
    check("alias: the own address is served as ever", redirect(acme, "/acme/items/7") == (200, None, ["/items/7"]), redirect(acme, "/acme/items/7"))
    check("alias: a machine route and a tricked path under the alias are not found", redirect(acme, "/ac/mcp")[0] == 404 and redirect(acme, "/ac/../items/7")[0] == 404 and redirect(acme, "//ac/items/7")[0] == 404 and redirect(acme, "/AC/items/7")[0] == 404)
    check("alias: a name that is neither the name nor an alias keeps its answer (not found)", redirect(acme, "/zed/items/7")[0] == 404 and redirect(acme, "/ac2/items/7")[0] == 404)
    with_aliases("acme", ["items", "barn-b", "ac"]); _cfg.CFG["board"]["aliases"] = ["items", "ac"]
    check("alias: a reserved word in the list is no alias, the others stand, and the notes say why", bn.aliases_of("acme") == ("ac",) and any("reserved" in n for n in bn.alias_notes()), bn.alias_notes())
    check("alias: the config notes (start, reload) carry the same line, and the front door's own_boards is the core one", any("reserved" in n for n in _cfg.notes()) and fdconf.own_boards is fc.own_boards)
    with_aliases("acme", ["acme", "ac"])
    check("alias: the board's own name in the list is no alias", bn.aliases_of("acme") == ("ac",) and any("own name" in n for n in bn.alias_notes()))
    with_aliases("acme", None)
    check("alias: with the key gone the alias is a name like any other (not found)", redirect(acme, "/ac/items/7")[0] == 404 and gh.norm("ac#7") == "")
    with_aliases("", ["ac"])
    check("alias: a board with no name has no alias, so no id reads it", bn.id_names() == ("board",) and bn.canonical("ac") == "ac" and gh.norm("ac#7") == "")

    # another board's name in the list: held names are the config's backends and their addresses
    with_aliases("acme", ["barn", "ac"])
    _cfg.CFG["frontdoor"] = door_cfg("main", "barn")["frontdoor"]
    check("alias: another board's name (a front door backend of the config) is no alias", bn.aliases_of("acme") == ("ac",) and any("barn" in n for n in bn.alias_notes()), bn.alias_notes())
    del _cfg.CFG["frontdoor"]

    # the front door's `board` argument: an alias of this machine's own board names it
    from stackshot.frontdoor import provider as fdprov
    port = int(_cfg.get("server", "port"))
    dcfg = door_cfg("main", "barn"); be = dcfg["frontdoor"]["backends"]; be[0]["url"] = f"http://127.0.0.1:{port}/mcp"; be[0]["address"] = "acme"; be[1]["url"] = "http://127.0.0.1:1/mcp"
    with_aliases("", ["ac"])      # the front door's own config carries no path prefix: the alias belongs to the one board of this machine
    door = fdprov.Door(fc.parse(dcfg)[0])
    ids = ["main", "barn"]
    check("alias: the front door's board argument takes the name, the id and the alias", door.pick(ids, "acme") == "main" and door.pick(ids, "main") == "main" and door.pick(ids, "ac") == "main" and door.pick(ids, "AC") == "main", [door.pick(ids, x) for x in ("acme", "main", "ac", "AC")])
    check("alias: the front door's board argument keeps today's answer for any other name", door.pick(ids, "barn") == "barn" and door.pick(ids, "zed") is None and door.pick(ids, "ac2") is None)
    with_aliases("", None)
    check("alias: with no alias set the argument 'ac' names no board", door.pick(ids, "ac") is None)
finally:
    for k, v in (("path_prefix", _was[0]), ("aliases", _was[1])):
        sec = _cfg.CFG["web" if k == "path_prefix" else "board"]
        if v is None: sec.pop(k, None)
        else: sec[k] = v
    _cfg.CFG.pop("frontdoor", None)

print(f"{len(ran) - len(fails)}/{len(ran)} checks passed")
sys.exit(1 if fails else 0)
