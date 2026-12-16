"""Scenario test for the kind of a board: `[board] kind = "personal" | "shared"`. A board with no kind, or any other word, is shared. A capability that reads a person's own accounts
(a mailbox, Drive, a Slack direct message, a repo's notifications) is allowed only on a personal board and only for its owner and the owner's agents (the machine token stands for the owner).
Fixture data in a temp folder, no network, no server socket.

Covered:
  * the reader (core/config.py kind_of, board_kind, personal_owner_ok): missing, a bad word, `personal`, `shared` (any case); the caller check (the owner, another address, an empty caller).
  * the sent-mail watch (service/sent_match.py mode): off on a shared board and with no kind whatever the setting says, as set on a personal board.
  * the anchors tool: the add of `gmail:` and `drive:` (also a Slack direct message and a repo's notifications) is refused on a shared board, for a caller who is not the owner and for no caller,
    each with the rule in one sentence and the key to set; allowed on a personal board for the owner; a GitHub issue anchor and a removal are never refused.
  * the anchor hub (anchorhub/core.py load_board_routes): a route of a Gmail anchor to a shared board (or one with no kind) is dropped and said once with the board's name, a route to a personal
    board is kept, and a GitHub issue route to a shared board is kept; the main board is judged by its own kind.
  * boards.listing carries each board's kind; board-create writes `[board] kind` (shared by default, personal on request, refused for a personal board with two addresses).
  * the tool text: the instructions text, the sessions answer and the brief answer carry the kind.
  * the config notes: a bad kind, a board with [anchor_hub] settings and no kind, a personal board with two members; none for a board that says its kind.

    tests/run-suite board_kind        -> exit 0 / 1"""
import json, logging, os, pathlib, re, sys, tomllib, types
SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _scratch, _instance
tmp = _scratch.mkdtemp(prefix="board-kind-"); T = pathlib.Path(tmp)
os.environ["HOME"] = str(T / "home"); (T / "home").mkdir()
OWNER = "you@example.com"
BASE = _instance.apply(_instance.base_toml())
BASE = BASE.replace('session_links = "~/.local/state/salamander/fleet"', 'session_links = ""', 1); assert 'session_links = ""' in BASE


def toml_of(root: pathlib.Path, kind: str | None, extra: str = "") -> str:
    t = BASE
    for key, val in (("repo", root), ("store", root / "store"), ("markdown", root / "board.md"), ("brain", root / "brain"), ("state", root / "state"), ("secrets", root / "secrets"), ("project_touch", root / "touch")):
        t, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', t); assert n == 1, key
    t, n = re.subn(r'(?m)^prefixes = .*$', 'prefixes = ["[work] ", "[home] "]', t); assert n == 1
    t, n = re.subn(r'(?m)^kind = "shared"[^\n]*\n', f'kind = "{kind}"\n' if kind else "", t, count=1); assert n == 1      # the example's own line, replaced or taken away
    return t + extra


page = lambda name, sess: {"title": name, "name": name, "org": "home", "tags": [], "type": "project", "name_line": sess, "agents": {sess + "-main": "talks"}, "status": "active", "board": [], "board_row": False, "updated": 1, "mirror": f"https://example.invalid/{name}"}
GM, GH = "gmail:q:from:pat", "github:acme/widgets#7"


def make_board(root: pathlib.Path, kind: str | None, urls: list[str], extra: str = "") -> pathlib.Path:
    for d in ("store/a", "state/anchor-hub", "secrets", "touch", "repo", "brain/projects", "fleet/a"): (root / d).mkdir(parents=True, exist_ok=True)
    (root / "stackshot.toml").write_text(toml_of(root, kind, extra), encoding="utf-8")
    (root / "store/projects.json").write_text(json.dumps({"pages": {"projects/alpha": page("Alpha", "home-beta")}}))
    (root / "brain/projects/alpha.md").write_text("---\ntitle: Alpha\n---\n\n# Alpha\n")
    (root / "store/next-id").write_text("10")
    (root / "store/anchors.json").write_text(json.dumps({"projects/alpha": [{"url": u, "items": None, "added": 1, "by": "t"} for u in urls]}))
    return root


main_root = make_board(T / "main", None, [], f'\n[board_create]\nboards_dir = "{T / "boards"}"\n')
for name, kind in (("pers", "personal"), ("shar", "shared"), ("nokind", None), ("bad", "family")):
    make_board(T / "boards" / name, kind, [GM, GH])
(T / "fleet/a").mkdir(parents=True)
(T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "testbox", "claude": "1.0.0"}))
(T / "fleet/a/sessions.json").write_text(json.dumps({}))
os.environ.update(STACKSHOT_CONFIG=str(main_root / "stackshot.toml"), STACKSHOT_AUTH="off", STACKSHOT_FLEET_DIR=str(T / "fleet")); os.environ.pop("STACKSHOT_URL", None)
os.environ.pop("ANCHOR_HUB_ALLOW_SELF", None)
fails = []; ran = []
def check(name, cond, got=None):
    ran.append(name)
    if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:900]}" if got is not None else ""))
sys.path.insert(0, STACK); logging.disable(logging.CRITICAL)

from stackshot.core import config as cfg, boards as _boards, config_notes, members as _members

# ---- the reader
check("reader: no key is shared", cfg.kind_of(None) == "shared")
check("reader: a bad word is shared", cfg.kind_of("family") == "shared" and cfg.kind_of(True) == "shared" and cfg.kind_of("") == "shared" and cfg.kind_of(["personal"]) == "shared")
check("reader: personal and shared, any case and spaces", cfg.kind_of("personal") == "personal" and cfg.kind_of(" Personal ") == "personal" and cfg.kind_of("SHARED") == "shared")
check("reader: board_kind of a config dict", cfg.board_kind({"board": {"kind": "personal"}}) == "personal" and cfg.board_kind({"board": {}}) == "shared" and cfg.board_kind({}) == "shared")
check("reader: the main config of this run has no kind and so is shared", cfg.board_kind() == "shared", cfg.get("board"))


def set_kind(kind: str | None) -> None:
    b = cfg.CFG.setdefault("board", {})
    if kind is None: b.pop("kind", None)
    else: b["kind"] = kind


set_kind("personal")
check("caller: the owner is let in on a personal board", cfg.personal_owner_ok(OWNER))
check("caller: another address is not", not cfg.personal_owner_ok("other@example.com"))
check("caller: an empty caller is not", not cfg.personal_owner_ok(""))
set_kind("shared")
check("caller: nobody is let in on a shared board, the owner included", not cfg.personal_owner_ok(OWNER))
set_kind(None)
check("caller: nobody is let in on a board with no kind", not cfg.personal_owner_ok(OWNER))

# ---- the sent-mail watch
from stackshot.service import sent_match
cfg.CFG.setdefault("anchor_hub", {})["sent_mail_watch"] = "on"
for kind, want in (("personal", "on"), ("shared", "off"), (None, "off"), ("family", "off")):
    set_kind(kind)
    check(f"sent mail: kind {kind!r} with the watch on reads {want}", sent_match.mode() == want, sent_match.mode())
cfg.CFG["anchor_hub"]["sent_mail_watch"] = "count"; set_kind("personal")
check("sent mail: count on a personal board stays count", sent_match.mode() == "count")
set_kind("shared")
check("sent mail: count on a shared board is off", sent_match.mode() == "off")
cfg.CFG["anchor_hub"]["sent_mail_watch"] = "off"; set_kind("personal")
check("sent mail: off stays off on a personal board", sent_match.mode() == "off")

# ---- the anchors tool
(main_root / "store/projects.json").write_text(json.dumps({"pages": {"projects/alpha": page("Alpha", "home-beta")}}))
from stackshot.web import server
from stackshot.web import publish as _web_publish
from stackshot.web.tools import route as _wt_route
from stackshot.web.tools import anchors as _wt_anchors
_web_publish._publish = _wt_anchors._publish = _wt_route._publish = lambda: None
stored = lambda: [e["url"] for e in json.loads((main_root / "store/anchors.json").read_text()).get("projects/alpha", [])]


def add(who: str, *urls: str) -> str:
    try:
        return "OK " + _wt_anchors._anchors("projects/alpha", add=list(urls), who=who)
    except Exception as e:  # noqa: BLE001
        return f"REFUSED {e}"


for kind in ("shared", None):
    set_kind(kind)
    for u in ("gmail:q:from:pat", "drive:1AbCdEfGhIjKlMn", "slack:D0123ABCD", "github:acme/widgets@notifications"):
        out = add(OWNER, u)
        check(f"tool: {u} is refused on a board of kind {kind!r}, for the owner too, naming the rule and the key",
              out.startswith("REFUSED") and "shared board: never" in out and 'kind = "personal"' in out and "[board]" in out and u not in stored(), out)
check("tool: nothing was stored by the refusals", stored() == [], stored())
out = add(OWNER, "https://github.com/acme/widgets/pull/12")
check("tool: a GitHub pull request anchor is not an account read and is added on a shared board", out.startswith("OK") and "https://github.com/acme/widgets/pull/12" in stored(), out)
set_kind("personal")
for who, why in (("other@example.com", "not this board's person"), ("", "No signed-in caller")):
    out = add(who, GM)
    check(f"tool: on a personal board the caller {who!r} is refused ({why})", out.startswith("REFUSED") and why in out and "personal board: that person" in out.lower() and GM not in stored(), out)
out = add(OWNER, GM, "drive:1AbCdEfGhIjKlMn", "slack:D0123ABCD")
check("tool: the owner of a personal board adds Gmail, Drive and a Slack direct message", out.startswith("OK") and all(u in stored() for u in (GM, "drive:1AbCdEfGhIjKlMn", "slack:D0123ABCD")), (out[:300], stored()))
set_kind("shared")
try:
    _wt_anchors._anchors("projects/alpha", remove=[GM], who=OWNER); removed = GM not in stored()
except Exception as e:  # noqa: BLE001
    removed = False; print("remove:", e)
check("tool: a removal is never refused on a shared board (what it holds can be taken off)", removed, stored())
check("anchors: reads_own_account tells the shapes", all(cfg_ for cfg_ in (
    __import__("stackshot.anchors.anchors", fromlist=["x"]).reads_own_account(a) for a in (GM, "gmail:abcdef0123456789", "drive:xyz", "slack:D01", "github:o/r@notifications")))
    and not any(__import__("stackshot.anchors.anchors", fromlist=["x"]).reads_own_account(a) for a in (GH, "slack:C01", "notion:" + "a" * 32, "github:o/r@releases", "")))

# ---- the boards' kinds and the hub's route filter
set_kind(None)
found, _skipped = _boards.listing()
kinds = {b.name: b.kind for b in found}
check("boards: each board carries its kind; none and a bad word are shared", kinds == {"main": "shared", "pers": "personal", "shar": "shared", "nokind": "shared", "bad": "shared"}, kinds)
from stackshot.anchors.anchorhub import core
logs: list[str] = []
class Grab(logging.Handler):
    def emit(self, r): logs.append(r.getMessage())
core.log.addHandler(Grab()); core.log.setLevel(logging.INFO); logging.disable(logging.NOTSET)
routes = core.load_board_routes()
check("hub: every board is read", set(routes) == {"pers", "shar", "nokind", "bad"}, sorted(routes))
check("hub: the Gmail route to the personal board is kept", GM in routes["pers"] and GH in routes["pers"], sorted(routes["pers"]))
for n in ("shar", "nokind", "bad"):
    check(f"hub: the Gmail route to {n} is dropped and its GitHub route kept", GM not in routes[n] and GH in routes[n], sorted(routes[n]))
said = [m for m in logs if "not personal" in m]
check("hub: each dropped board is named in one line", all(any(f"board {n} is " in m and GM in m for m in said) for n in ("shar", "nokind", "bad")) and not any("board pers " in m for m in said), said)
before = len(said); core.load_board_routes(); core.load_board_routes()
check("hub: the same drop is not said again at every pass", len([m for m in logs if "not personal" in m]) == before, logs[-3:])
bind = core.load_bindings()
check("hub: the union the receivers watch holds the personal board's Gmail anchor (and the shared boards' GitHub one)", GM in bind and GH in bind, sorted(bind))
check("hub: a shared board's own binding set never holds the Gmail anchor", all(GM not in core._BOARD_BINDINGS[n] for n in ("shar", "nokind", "bad")) and GM in core._BOARD_BINDINGS["pers"], {k: sorted(v) for k, v in core._BOARD_BINDINGS.items()})
check("hub: _personal_only judges by the kind it is given", core._personal_only("x", "personal", {GM: []}) == {GM: []} and core._personal_only("x", "shared", {GM: [], GH: []}) == {GH: []})
core._cfg.CFG["board"]["kind"] = "shared"
(main_root / "store/anchors.json").write_text(json.dumps({"projects/alpha": [{"url": GM, "items": None, "added": 1, "by": "t"}]}))
core.load_bindings()
check("hub: the main board is judged by its own kind (shared drops its Gmail binding)", GM not in core._MAIN_BINDINGS, sorted(core._MAIN_BINDINGS))

# ---- board-create
from stackshot import cli
from stackshot.core import board_create as bc
owner_cfg = tomllib.loads(BASE)
for kind, members, want in (("shared", ("a@example.com", "b@example.com"), "shared"), ("personal", ("a@example.com",), "personal")):
    req = bc.Request("lab", members, 8051, "", 0, bc.check_kind(kind, members))
    plan = types.SimpleNamespace(name="lab", home=T / "labhome", admin="", address="postgresql://lab@127.0.0.1/lab")
    text, _rules = cli.board_files(plan, req, owner_cfg, str(T / "members.json"))
    check(f"board-create: a {kind} board's config says kind = {want!r}", tomllib.loads(text)["board"]["kind"] == want and cfg.board_kind(tomllib.loads(text)) == want, tomllib.loads(text).get("board"))
check("board-create: the default kind of a request is shared", bc.Request("lab", ("a@example.com",), 8051).kind == "shared")
for bad, members in (("family", ("a@example.com",)), ("personal", ("a@example.com", "b@example.com")), ("personal", ())):
    try: bc.check_kind(bad, members); got = None
    except bc.CreateError as e: got = str(e)
    check(f"board-create: kind {bad!r} with {len(members)} address(es) is refused with a reason", got is not None, got)

# ---- the tool text
from stackshot.web.tools import sessions as _wt_sessions
check("text: the instructions say the board's kind (read when the server starts)", "Board kind: personal (one person)" in server.mcp.instructions, server.mcp.instructions[:300])      # the server was imported while this run held kind personal
check("text: the kind line of a personal board names its owner's agents", "personal (one person)" in cfg.kind_line({"board": {"kind": "personal"}}) and "shared" in cfg.kind_line({}))
for kind, want in (("shared", "Board kind: shared"), ("personal", "Board kind: personal")):
    set_kind(kind)
    check(f"text: the sessions answer starts its list with the kind ({kind})", want in _wt_sessions._sessions_listing(""), _wt_sessions._sessions_listing("")[:300])
# the fleet's sessions: a shared board lists its own agents only, the personal board the whole fleet
_idx = {"s1": {"name": "home-beta-main", "machine": "a", "url": "https://link.test/n/own", "seen": "x"}, "s2": {"name": "other-board-agent", "machine": "a", "url": "https://link.test/n/other", "seen": "x"}}
_saved = (_wt_sessions._sessions_index, _wt_sessions._lv.running, _wt_sessions._machine_states, _wt_sessions._fleet_names)
_wt_sessions._sessions_index, _wt_sessions._lv.running, _wt_sessions._machine_states, _wt_sessions._fleet_names = (lambda: _idx), (lambda v: True), (lambda: {"a": "live"}), (lambda: {"a": "box-a"})
try:
    for kind in ("shared", "personal"):
        set_kind(kind); ls = _wt_sessions._sessions_listing("")
        check(f"sessions ({kind}): the board's own agent is listed", "- home-beta-main — " in ls, ls)
        check(f"sessions ({kind}): another board's agent is {'left out' if kind == 'shared' else 'listed, the whole fleet'}", ("- other-board-agent — " in ls) == (kind == "personal"), ls)
        check(f"sessions ({kind}): the list's own line says whose sessions these are", ("this board's agents only" in ls) == (kind == "shared") and ("the whole fleet" in ls) == (kind == "personal"), ls)
        check(f"sessions ({kind}): the count follows the rows", f"Sessions ({2 if kind == 'personal' else 1}):" in ls, ls)
    set_kind("shared"); ls = _wt_sessions._sessions_listing("other")
    check("sessions (shared): the name filter does not bring another board's agent back", "other-board-agent" not in ls and "Sessions (0):" in ls, ls)
finally:
    _wt_sessions._sessions_index, _wt_sessions._lv.running, _wt_sessions._machine_states, _wt_sessions._fleet_names = _saved
from stackshot.web.tools import brief as _wt_brief
set_kind("personal")
try: bt = _wt_brief._stackshot_brief_body()
except Exception as e: bt = f"EXC {type(e).__name__}: {e}"
check("text: the brief answer starts with the kind", bt.startswith("Board kind: personal"), bt[:300])

# ---- the config notes
def notes_of(extra: str, kind: str | None, members_extra: str = "") -> list[str]:
    t = toml_of(main_root, kind, extra)
    d = tomllib.loads(t)
    return [n for n in config_notes.notes(d) if "kind" in n]
check("notes: a bad kind is told", any("neither" in n and "'family'" in n for n in notes_of("", "family")), notes_of("", "family"))
miss = notes_of("", None)
check("notes: [anchor_hub] settings and no kind say what is lost and which key to set", len(miss) == 1 and "[board] kind is not set" in miss[0] and 'kind = "personal"' in miss[0] and "sent_mail_watch" in miss[0], miss)
check("notes: no [anchor_hub] settings and no kind say nothing", not [n for n in config_notes.notes({k: v for k, v in tomllib.loads(toml_of(main_root, None)).items() if k != "anchor_hub"}) if "kind" in n])
check("notes: a board that says personal or shared is quiet", notes_of("", "personal") == [] and notes_of("", "shared") == [], (notes_of("", "personal"), notes_of("", "shared")))
two = notes_of('\n[[members]]\nname = "Second"\nemails = ["second@example.com"]\n', "personal")
check("notes: a personal board with two members is told", len(two) == 1 and "more than one member" in two[0], two)

# ---- a Slack group direct message, either case of the id letter
from stackshot.anchors import anchors as _ancmod
check("anchors: a Slack direct message or group direct message (D or G, any case of the letter) reads an account; a channel (C) does not",
      all(_ancmod.reads_own_account(a) for a in ("slack:D01", "slack:G01", "slack:g01", "slack:d01")) and not any(_ancmod.reads_own_account(a) for a in ("slack:C01", "slack:c01")))
set_kind("personal")
out = add(OWNER, "slack:G0123ABCD")
check("tool: the owner of a personal board adds a Slack group direct message", out.startswith("OK") and "slack:G0123ABCD" in stored(), out)
set_kind("shared")
(main_root / "store/anchors.json").write_text("{}")
out = add(OWNER, "slack:G0123ABCD")
check("tool: a shared board refuses a Slack group direct message", out.startswith("REFUSED") and stored() == [], out)

# ---- a personal board with more than one member is shared, whatever else reads the kind
members0 = cfg.CFG.get("members")
two_members = [{"name": "Oliver", "emails": [OWNER]}, {"name": "Second", "emails": ["second@example.com"]}]
set_kind("personal")
check("kind: a personal board with one member is personal", cfg.board_kind() == "personal" and cfg.personal_owner_ok(OWNER))
cfg.CFG["members"] = two_members
check("kind: the same board is shared once a second member is there (a members change at run time counts)", cfg.board_kind() == "shared" and not cfg.personal_owner_ok(OWNER), cfg.board_kind())
check("kind: board_kind of a config dict reads its own members", cfg.board_kind({"board": {"kind": "personal"}, "members": two_members}) == "shared" and cfg.board_kind({"board": {"kind": "personal"}, "members": two_members[:1]}) == "personal")
cfg.CFG["anchor_hub"]["sent_mail_watch"] = "on"
check("sent mail: a personal board with two members reads the watch as off", sent_match.mode() == "off", sent_match.mode())
out = add(OWNER, GM)
check("tool: a personal board with two members refuses the owner's Gmail anchor", out.startswith("REFUSED") and GM not in stored(), out)
check("hub: a personal board with two members has its Gmail route dropped", core._personal_only("x", cfg.board_kind({"board": {"kind": "personal"}, "members": two_members}), {GM: [], GH: []}) == {GH: []})
t2 = tomllib.loads(toml_of(main_root, "personal", '\n[[members]]\nname = "Second"\nemails = ["second@example.com"]\n'))
check("notes: the two-member note says the board is treated as shared", any("treated as shared" in n for n in config_notes.notes(t2) if "more than one member" in n), config_notes.notes(t2))
if members0 is None: cfg.CFG.pop("members", None)
else: cfg.CFG["members"] = members0
check("kind: with the members back to one the board is personal again", cfg.board_kind() == "personal")

# ---- no account-read anchor is stored off a personal board in any path: the one add function, and the wait-end filing pass
import time
(T / "fleet/a/sessions.json").write_text(json.dumps({"00000000-0000-4000-8000-000000000001": {"name": "team-back", "machine": "a"}}))
(main_root / "store/g").mkdir(parents=True, exist_ok=True)
from stackshot.service import wait_fixes as _wf
from stackshot.waits import wait_end as _we
from stackshot.service import wait_gates as _wg
from stackshot.service import event_waits as _evw
_wg._evwait_preread = lambda kind, phrase: None
_evw.evw_boxes = lambda: {}
set_kind("shared")
store_add: dict = {}
_ancmod.add(store_add, "projects/alpha", [GM, "drive:1AbCdEfGh", "slack:G0123ABCD", "slack:D0123ABCD", "github:acme/widgets@notifications", GH], None, by="x")
check("add: on a shared board the add itself stores no account-read anchor and keeps the GitHub one", [e["url"] for e in store_add["projects/alpha"]] == [GH], store_add)
store_add = {}
set_kind("personal")
_ancmod.add(store_add, "projects/alpha", [GM], None, by="x")
check("add: with no owner check done (no account_ok) a personal board stores none either", store_add.get("projects/alpha") == [], store_add)
_ancmod.add(store_add, "projects/alpha", [GM], None, by="x", account_ok=True)
check("add: with the owner check done a personal board stores it", [e["url"] for e in store_add["projects/alpha"]] == [GM], store_add)
set_kind("shared")
_ancmod.add(store_add, "projects/alpha", ["drive:1AbCdEfGh"], None, by="x", account_ok=True)
check("add: account_ok never lets a shared board store one", [e["url"] for e in store_add["projects/alpha"]] == [GM], store_add)

NOW = time.time(); OLD = NOW - 3 * 3600
def wait_item(i: int, nxt: str) -> str:
    d = {"id": str(i), "subject": f"[home] item {i}", "description": "- A thing, finished when it works", "status": "open", "updated": OLD, "written_at": OLD, "written_by": "team-back",
         "state_updated": OLD, "confirmed": OLD, "metadata": {"owner": "00000000-0000-4000-8000-000000000001", "project": "projects/alpha", "state": "doing", "needs": ["team-back"], "next": nxt}}
    (main_root / f"store/g/{i}.json").write_text(json.dumps(d)); return f"g{i}"
def wait_pass(kind: str | None, url: str, i: int) -> tuple[dict, list[str]]:
    set_kind(kind); (main_root / "store/anchors.json").write_text("{}")
    gid = wait_item(i, f"team-back: wait for the reply in {url}")
    item = json.loads((main_root / f"store/g/{i}.json").read_text())
    gaps = _we.item_gaps(gid, item["metadata"], "team-back", "alive", _wf._wait_end_facts(), lambda ref: "", lambda a, b: a == b, NOW)
    plans = [g for g in gaps if g.plan.get("op") == "anchor"]
    if not plans: return {"nogap": True}, []
    g = plans[0]
    try: res = _wf._wait_end_fix(gid, {**g.plan, "token": g.token, "line": g.line, "pos": g.pos, "kind": g.kind}, NOW)
    except Exception as e: res = {"raised": f"{type(e).__name__}: {e}"}
    return res, stored()
ACCOUNT = ("https://mail.google.com/mail/u/0/#all/18c3a1b2c3d4e5f6", "https://docs.google.com/document/d/1AbCdEfGhIjKlMnOpQrStUv/edit", "https://acme.slack.com/archives/D0123ABCD/p1700000000", "https://acme.slack.com/archives/G0123ABCD")
n = 9100
for kind in ("shared", "personal"):
    for u in ACCOUNT:
        n += 1
        res, got = wait_pass(kind, u, n)
        check(f"wait end: on a {kind} board the pass stores no anchor for {u.split('/')[2]} and does not raise", "raised" not in res and "nogap" not in res and not res.get("fixed") and got == [], (res, got))
    n += 1
    res, got = wait_pass(kind, "https://github.com/acme/widgets/issues/5", n)
    check(f"wait end: on a {kind} board the pass still files an ordinary GitHub link as an anchor", res.get("fixed") is True and got == ["https://github.com/acme/widgets/issues/5"], (res, got))

# ---- a child board's kind is judged like the main board's: a personal board with two members is shared
child = make_board(T / "boards2" / "twin", "personal", [GM], '\n[[members]]\nname = "Oliver"\nemails = ["you@example.com"]\n\n[[members]]\nname = "Second"\nemails = ["second@example.com"]\n')
one = make_board(T / "boards2" / "solo", "personal", [GM])
check("boards: a child board that says personal with two members reads as shared", _boards._read(child).kind == "shared", _boards._read(child).kind)
check("boards: a child board that says personal with one member stays personal", _boards._read(one).kind == "personal", _boards._read(one).kind)

# ---- migrate: a legacy item's account anchor moves on a personal board and stays on the item (not deleted) off one
def legacy(i: int, anchors: list[str], status: str = "open") -> pathlib.Path:
    p = main_root / f"store/g/{i}.json"
    p.write_text(json.dumps({"id": str(i), "status": status, "metadata": {"project": "projects/alpha", "anchors": anchors}})); return p
for kind, want_stored, want_left in (("personal", [GM, GH], []), ("shared", [GH], [GM])):
    set_kind(kind); (main_root / "store/anchors.json").write_text("{}")
    p = legacy(9301, [GM, GH])
    _ancmod.migrate()
    left = json.loads(p.read_text())["metadata"].get("anchors", [])
    check(f"migrate: on a {kind} board the account anchor is {'stored' if kind == 'personal' else 'kept on the item, not stored'} and the other moves", sorted(stored()) == sorted(want_stored) and left == want_left, (stored(), left))
set_kind("shared"); (main_root / "store/anchors.json").write_text("{}")
p = legacy(9302, [GM], "completed"); _ancmod.migrate()
check("migrate: a completed item's anchors are stripped as before", "anchors" not in json.loads(p.read_text())["metadata"] and stored() == [])

print(f"{len(ran) - len(fails)}/{len(ran)} checks passed")
sys.exit(1 if fails else 0)
