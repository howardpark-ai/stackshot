"""Scenario test for the one name of a board: a board is defined by ONE value, its name, and everything that shows or routes a board derives from it (the web address, the label in the my-boards
list, the header and tab, the `board` argument of a tool and its refusal text). A name the board used to have is not kept: its path is an unknown path (a 404).

This is also the CHECK that fails when a board's config or state holds a second name: `board_addresses.one_name_problems` over the front door's backends, the addresses file and the board's own
`[web] path_prefix` / `[instance] board_url`. Its failure line names the board and both values; the first board's the owner's two names is not a second name. The fixtures are made up; the real config is not read. No network, no server process.

Covers:
  * the check: a second name beside the id (id `stackshot-dev` with another address) fails and names both; the same board with the id as its name passes; a toml address
    and a different addresses-file entry fail; a path_prefix or a board_url path that is not the name fails; the first board (`main` named by the first owner name, with the second as its alias) passes; a brain is no board;
    the repo's example config passes;
  * `frontdoor_config`: `title` is ignored with a note;
  * the my-boards label is the name; the board's `path_prefix` is its stored name, a differing `[web] path_prefix` is a note, not a second name;
  * the front door splitter routes the name of a board to the board and no other address;
  * the board's own server answers no old address: the name's path is served, any other is not found;
  * the tool's `board` argument says the name (or the id) and the refusal text lists the names, never an id that is not one.

    tests/run-suite board_one_name        -> exit 0 / 1"""
import asyncio, json, os, pathlib, sys, tomllib

SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
sys.path.insert(0, SCR); sys.path.insert(0, STACK)
import _scratch
tmp = _scratch.mkdtemp(prefix="onename-"); T = pathlib.Path(tmp)
os.environ["STACKSHOT_AUTH"] = "off"
fails = []; ran = []


def check(name, cond, got=None):
    ran.append(name)
    if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:700]}" if got is not None else ""))


from stackshot.core import board_addresses as ba, board_names as bn, frontdoor_config as fc
from stackshot.core import frontdoor_splitter_config as sp, behind_door_members as bdm
OWN, ALIAS = bn.OWNER_NAMES      # the first board's two names, read from the one list: no literal of them here

MEMBERS = T / "members.json"
MEMBERS.write_text(json.dumps({"pat": {"boards": ["main", "stackshot-dev", "plain"], "emails": ["pat@example.invalid"]}}), encoding="utf-8")
BASE = {"kind": "board", "url": "http://127.0.0.1:8010/mcp", "token_file": f"{tmp}/t"}


def door(*backs, extra=None):
    return {"frontdoor": {"identity_header": "x-user", "members_file": str(MEMBERS), "backends": [dict(BASE, **b) for b in backs], **(extra or {})}}


def backends_of(cfg):
    s, notes = fc.parse(cfg)
    return s.backends, notes


# ---------------------------------------------------------------- the check
b, _ = backends_of(door({"name": "stackshot-dev", "address": "dev-room"}))
got = ba.one_name_problems(b)
check("the second board with a name and a different address fails the check", len(got) == 1, got)
check("the failure names the board and both values", got and "stackshot-dev" in got[0] and "dev-room" in got[0] and "two names" in got[0], got)
b, _ = backends_of(door({"name": "stackshot-dev"}))
check("the second board with its id as its one name passes", ba.one_name_problems(b) == [])
b, _ = backends_of(door({"name": "main", "address": OWN}))
check("the first board (id main, its owner name) passes", ba.one_name_problems(b) == [], ba.one_name_problems(b))
b, _ = backends_of(door({"name": "main", "address": OWN}))
check("the first board with a path_prefix of its alias passes (its built-in alias)", ba.one_name_problems(b, path_prefix="/" + ALIAS, own="main") == [])
check("the first board with another path_prefix fails", len(ba.one_name_problems(b, path_prefix="/tom", own="main")) == 1)
b, _ = backends_of(door({"name": "plain"}))
check("a board with nothing but its id passes", ba.one_name_problems(b) == [])
b, _ = backends_of(door({"name": "plain", "address": "plain"}))
check("an address equal to the id is the one name, not two", ba.one_name_problems(b) == [])
b, _ = backends_of(door({"name": "plain", "address": "plain-b"}))
got = ba.one_name_problems(b, {"plain": "plain-c"})
check("a toml address and a different file entry fail, both named", any("plain-b" in x and "plain-c" in x for x in got), got)
got = ba.one_name_problems(b, {"plain": "plain-b"})
check("the same value in the toml and in the file is one name, but still not the id", len(got) == 1 and "plain-b" in got[0] and "'plain'" in got[0], got)
b, _ = backends_of(door({"name": "plain"}))
got = ba.one_name_problems(b, {"plain": "plain-c"})
check("a file entry that is not the id fails", len(got) == 1, got)
got = ba.one_name_problems(b, {}, path_prefix="/other", own="plain")
check("a [web] path_prefix that is not the name fails, naming it", len(got) == 1 and "[web] path_prefix" in got[0] and "other" in got[0], got)
got = ba.one_name_problems(b, {}, board_url="https://x.example.invalid/other", own="plain")
check("a board_url path that is not the name fails", len(got) == 1 and "board_url" in got[0], got)
check("a board_url path that is the name passes", ba.one_name_problems(b, {}, board_url="https://x.example.invalid/plain", path_prefix="plain", own="plain") == [])
b, _ = backends_of(door({"name": "plain"}, {"name": "brain-plain", "kind": "brain", "board": "plain", "address": "x-y"}))
check("a brain is no board", ba.one_name_problems(b) == [])
ex = tomllib.loads((pathlib.Path(STACK) / "stackshot.example.toml").read_text(encoding="utf-8"))
b, _ = backends_of(ex)
check("the repo's example config holds no second name", ba.one_name_problems(b) == [], ba.one_name_problems(b))

# ---------------------------------------------------------------- the config
b, notes = backends_of(door({"name": "a-board", "title": "Team room"}))
check("a title is ignored with a note: a board has no second label", not hasattr(b[0], "title") and any("title" in n and "no longer" in n for n in notes), notes)
# ---------------------------------------------------------------- the label and the prefix
cfg = {**door({"name": "main", "address": OWN}, {"name": "stackshot-dev", "address": "dev-room"}), "behind_frontdoor": {"board_name": "stackshot-dev", "members_file": str(MEMBERS)},
       "web": {"path_prefix": "other-name"}, "instance": {"board_url": "https://x.example.invalid/other-name"}}
MEMBERS.write_text(json.dumps({"pat": {"boards": ["main", "stackshot-dev"], "emails": ["pat@example.invalid"]}}), encoding="utf-8")
from stackshot.core import config as _config
rows = bdm.boards_of("pat@example.invalid", cfg)
check("the my-boards list labels each board with its name, the id nowhere", rows == ((OWN, OWN), ("dev-room", "dev-room")), rows)
check("the board's header and tab say its name", bdm.own_name(cfg) == "dev-room" and bdm.site_title(cfg) == "stackshot: dev-room", (bdm.own_name(cfg), bdm.site_title(cfg)))
check("the board's path prefix is its stored name, whatever [web] path_prefix says", _config.path_prefix(cfg) == "/dev-room", _config.path_prefix(cfg))
check("a [web] path_prefix that is not the name is a note, not a second name", any("second name" in n and "other-name" in n for n in _config.path_prefix_notes(cfg)), _config.path_prefix_notes(cfg))

# ---------------------------------------------------------------- the splitter
cfg2 = {**door({"name": "main", "address": OWN, "url": "http://127.0.0.1:8010/mcp"},
               {"name": "stackshot-dev", "url": "http://127.0.0.1:8011/mcp"}), "server": {"port": 8010, "host": "127.0.0.1"}}
routes, why = sp.board_routes(cfg2)
check("the splitter routes the name of the board to the board and no other address", routes == [("stackshot-dev", "127.0.0.1:8011")] and not why, (routes, why))
check("the Caddyfile text routes the name, bare and with a path, to the board", "@b_stackshot-dev path /stackshot-dev /stackshot-dev/*" in sp.board_routes_text(cfg2) and "reverse_proxy @b_stackshot-dev 127.0.0.1:8011" in sp.board_routes_text(cfg2))
(T / ba.FILE).write_text(json.dumps({"stackshot-dev": "dev-board"}), encoding="utf-8")
routes, _ = sp.board_routes(cfg2)
check("the splitter routes the name stored for a board, the same one the board answers at", routes[0][0] == "dev-board", routes)
(T / ba.FILE).unlink()

# ---------------------------------------------------------------- the board's own server
from stackshot.web import app as webapp
seen: list[str] = []


async def inner(scope, receive, send):
    seen.append(scope["path"])
    await send({"type": "http.response.start", "status": 200, "headers": [(b"content-type", b"text/plain")]})
    await send({"type": "http.response.body", "body": b"ok"})


def call(wrapper, path, query=b""):
    out: list = []

    async def send(m):
        if m["type"] == "http.response.start": out.append((m["status"], dict((k.decode(), v.decode()) for k, v in m["headers"])))

    async def receive(): return {"type": "http.request", "body": b"", "more_body": False}
    scope = {"type": "http", "method": "GET", "path": path, "raw_path": path.encode(), "query_string": query, "headers": [], "scheme": "http", "server": ("x", 80)}
    seen.clear(); asyncio.run(wrapper(scope, receive, send))
    return out[0][0], out[0][1].get("location", ""), list(seen)


dev = webapp.BoardAddress(inner, "/stackshot-dev")
check("the name's path is answered", call(dev, "/stackshot-dev/items/4") == (200, "", ["/items/4"]))
check("a name the board once had is not found", call(dev, "/dev-room/items/4")[0] == 404 and call(dev, "/dev-room/")[0] == 404)
check("a machine route under the name is not found", call(dev, "/stackshot-dev/mcp")[0] == 404)
first = webapp.BoardAddress(inner, "/" + OWN, bn.aliases(OWN, "main"))
check("the first board's built-in alias is served as its name (as before)", call(first, "/" + ALIAS + "/items/1") == (200, "", ["/items/1"]), call(first, "/" + ALIAS + "/items/1"))

# ---------------------------------------------------------------- the tool's board argument
from stackshot.frontdoor import provider as prov, backend as fdback
settings, _ = fc.parse(door({"name": "main", "address": OWN}, {"name": "stackshot-dev", "address": "dev-room"},
                            {"name": "main-brain", "kind": "brain", "board": "main"}, {"name": "dev-brain", "kind": "brain", "board": "stackshot-dev"}))
d = prov.Door(settings, fdback.Backends(settings))
MEMBERS.write_text(json.dumps({"pat": ["main", "stackshot-dev", "main-brain", "dev-brain"]}), encoding="utf-8")
user = "pat"


def refused(fn, *a):
    try:
        fn(*a); return ""
    except Exception as e:
        return str(e)


check("the names are the first board's and dev-room", [d.name_of(n) for n in ("main", "stackshot-dev")] == [OWN, "dev-room"])
check("board=<its name> reaches the first board", d.resolve(user, OWN) == "main")
check("board='main' (the id) still reaches the first board", d.resolve(user, "main") == "main")
check("board='DEV-ROOM' reaches the second, whatever the case", d.resolve(user, "DEV-ROOM") == "stackshot-dev")
check("board='stackshot-dev' (the id) still reaches the second", d.resolve(user, "stackshot-dev") == "stackshot-dev")
e = refused(d.resolve, user, "nobody")
check("the not-your-board text lists the names", e == prov.not_your_board("nobody", [OWN, "dev-room"]) and "main" not in e and "stackshot-dev" not in e, e)
e = refused(d.resolve, user, None)
check("the board-required text lists the names", e == prov.board_required([OWN, "dev-room"]) and "main" not in e, e)
check("a brain tool's board says the name too", d.brain_for(user, "dev-room", "t") == "dev-brain" and d.brain_for(user, OWN, "t") == "main-brain")
e = refused(d.brain_for, user, "x-none", "t")
check("a brain tool's refusal lists the names", e == prov.not_your_board("x-none", [OWN, "dev-room"]), e)
check("the board parameter's text says it is the name", "name" in prov.BOARD_PARAM["description"] and "name" in prov.BRAIN_PARAM["description"])

print(f"{len(ran) - len(fails)}/{len(ran)} checks passed")
sys.exit(1 if fails else 0)
