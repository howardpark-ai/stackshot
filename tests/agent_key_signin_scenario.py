"""Scenario test for sign-in by agent key (`Authorization: Bearer ssk_...`; service/agent_keys.py `sign_in`, web/auth/oauth.py, web/routes/door_verify.py, frontdoor/signin.py, frontdoor/provider.py,
core/frontdoor_identity.py): on the board's own `/mcp` (direct) and through the front door. Fixture store in a scratch folder, no network, no live board.

  1  identity   `frontdoor_identity.agent` / `agent_of`: one shape with the key's stamp, no address and no member's key can be one, a bad name makes none; `KEY_PREFIX` is the store's prefix
  2  modes      observe and enforce sign a key in; off refuses it without reading the store (`mode-off`), a word that is no mode is off; an unknown or malformed key is refused
  3  revoke     a revoked key is refused at the next request with no restart, and `still_signed_in` turns false at once
  4  reissue    a key issued again for the same agent: the old key is refused, and an agent signed in with it (its identity or its claims) is refused at the next call, whatever window a signed identity has
  5  board      a key whose entry belongs to another board is refused (`wrong-board`); a board whose name cannot be written in an agent identity refuses with `board-name` (logged, never a silent 503)
  6  provider   the board's own sign-in takes a key only through `sign_in` (a key never reaches Google, never the machine token), an unkeyed bearer still goes to Google, claims carry agent, board, stamp and no address
  7  verify     `GET /frontdoor/verify` answers 200 with the agent for a good key and 401 for a refused one; the sign-in service turns that into the agent identity, never caches it, refuses it with no token, and
                refuses an answer of a board that is not the board of the key (or that it knows no name for), each with a log line
  8  door       the front door: an agent is on its one board, no brain, no members file, a call that names another board is refused and logged
  9  nomember   a key is no member and no owner: `_who` answers `agent:<name>` on both paths, the invite tool refuses it, a member's sign-in is as before
  10 sender     a write by a key that names another sender is refused and logged; its own name and a read pass; a write with no sender is stamped with the agent (`VERIFIED`) by the middleware
  10b roster    the board-boundary check refuses a signed-in agent the roster lists on another board or not at all, in observe too; an unkeyed call is logged in observe and refused in enforce, as it was
  12 writes     every registered tool that can write, with no sender or an empty one, is judged by the boundary rule as the agent and goes on as the agent; a step status never lands under the mover's name
  11 logs       every sign-in and refusal is one access-log line with event, agent, board, reason, none held back, and no line, anywhere, holds a key, a prefix of it or its hash

Sections 3 to 10b run twice, with `[agent_keys] mode` observe and then enforce: every restriction on a signed-in agent holds in both.

    tests/run-suite agent_key_signin         -> exit 0 / 1"""
import asyncio, dataclasses, hashlib, json, logging, os, pathlib, re, sys, time, types

SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
sys.path.insert(0, SCR); sys.path.insert(0, STACK)
import _scratch, _instance

tmp = _scratch.mkdtemp(prefix="agentkeysignin-"); T = pathlib.Path(tmp)
for k in ("STACKSHOT_FLEET_DIR", "STACKSHOT_URL", "STACKSHOT_AUTH", "BOARD_MCP_AUTH"): os.environ.pop(k, None)
toml = _instance.set_emails(_instance.apply(_instance.base_toml()), ["pat@example.org"])
for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"), ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"),
                 ("session_links", f"{tmp}/sala"), ("project_touch", f"{tmp}/touch"), ("timezone", "Asia/Dubai")):
    toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
(T / "stackshot.toml").write_text(toml, encoding="utf-8")
os.environ["STACKSHOT_CONFIG"] = str(T / "stackshot.toml")
os.environ["STACKSHOT_FLEET_DIR"] = f"{tmp}/fleet"
for d in ("store/a", "fleet/a", "state/anchor-hub", "brain/projects", "secrets"): (T / d).mkdir(parents=True, exist_ok=True)
(T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "testbox", "claude": "1.0.0"}))
(T / "fleet/a/sessions.json").write_text(json.dumps({"00000000-0000-4000-8000-000000000001": {"name": "home-agent", "machine": "a", "seen": 4102444800}}))
(T / "store/projects.json").write_text(json.dumps({"pages": {"projects/alpha": {"title": "Alpha", "name": "Alpha", "org": "home", "tags": [], "type": "project", "session": "home-agent", "status": "active"}}}))
(T / "store/next-id").write_text("40"); (T / "store/anchors.json").write_text("{}")
os.environ.update(STACKSHOT_AUTH="google", STACKSHOT_GOOGLE_CLIENT_ID="client.example.test", STACKSHOT_GOOGLE_CLIENT_SECRET="not-a-real-secret-for-the-test", FASTMCP_HOME=str(T / "fastmcp"))
from fastmcp.exceptions import ToolError
import fastmcp.server.dependencies as _dep
from stackshot.core import config as _cfg, access_log as _access, frontdoor_identity as ident, behind_door as _bd
from stackshot.service import agent_keys as ak, agent_key_store as ks
from stackshot.web.auth import oauth as _oauth
from stackshot.web.routes import door_verify as dv
from stackshot.web.tools import invite as _invite
from stackshot.web import middleware as _mw
from stackshot.frontdoor import provider as fp, signin as fsi

class NoTools:
    """the middleware's server in the sections that drive it with a bare context: no tool, so no argument is filled (section 12 runs the real server)"""
    async def list_tools(self, run_middleware=True): return []
NO_TOOLS = NoTools()
ran, fails = [], []
MODE = ""      # the mode sections 3 to 10b run under ("" outside them): part of each check's name
def check(name, cond, got=None):
    name = f"[{MODE}] {name}" if MODE else name
    ran.append(name)
    if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:1200]}" if got is not None else ""))

def set_mode(m):
    if m is None: _cfg.CFG.pop("agent_keys", None)
    else: _cfg.CFG["agent_keys"] = {"mode": m}

def reset_log():
    for d in (_access._seen, _access._bucket, _access._hourly): d.clear()

def raw_lines():
    out = []
    for f in sorted((T / "state/access").glob("*.jsonl")) if (T / "state/access").exists() else []:
        out += [json.loads(x) for x in f.read_text(encoding="utf-8").splitlines() if x.strip()]
    return out

def item(i, **meta):
    (T / f"store/a/{i}.json").write_text(json.dumps({"id": str(i), "subject": f"[home] item a{i}", "description": "- A thing, finished when it works", "status": "open", "updated": time.time() - 3600,
                                                     "metadata": {"owner": "00000000-0000-4000-8000-000000000001", "project": "projects/alpha", "next": "home-agent: build the thing", **meta}}), encoding="utf-8")

def lines(event): return [r for r in raw_lines() if r["event"] == event]
def reasons(event, since=0): return [r["reason"] for r in lines(event)[since:]]
def n_of(event): return len(lines(event))

BOARD = "main"; ks.board_name = lambda: BOARD      # the folder of a scratch state is no board name: the name a board is given is the thing under test where it matters (section 5)
KEY = ks.issue("home-front"); OTHER = ks.issue("other-bot", board="elsewhere"); BAD = "ssk_" + "x" * 43
SID = lambda: ks.stamp(ks.entry_for_key(KEY))
set_mode("enforce")

# ---- 1 identity
check("the key prefix is the store's", ident.KEY_PREFIX == ks.PREFIX)
AG = ident.agent("main", "home-front", "1700000000123")
check("an agent identity names board, agent and stamp", AG == "!agent:main:home-front:1700000000123" and ident.agent_of(AG) == ("main", "home-front", "1700000000123"))
check("no address and no member's key is an agent", all(ident.agent_of(x) is None for x in ("a@b.co", "pat", "", None, "!refused:x:a@b.co", "agent:main:x:1", "!agent:main:x", "!agent::x:1", "!agent:main:x:")))
check("a bad name makes no identity", "" == ident.agent("main", "a b", "1") == ident.agent("", "x", "1") == ident.agent("main:x", "y", "1") == ident.agent("main", "x@y", "1") == ident.agent("main", "x", "") == ident.agent("Main Board", "x", "1"))
check("the stamp is the key's issue time and none of its text", SID().isdigit() and KEY[4:] not in SID() and ks.stamp({}) == "" and ks.stamp({"created": "x"}) == "" and ks.stamp({"created": True}) == "")

# ---- 2 modes
for m in ("observe", "enforce"):
    set_mode(m); n = n_of(ident.AGENT_SIGNIN_EVENT); got = ak.sign_in(KEY)
    check(f"{m}: a key of the store signs in its own agent on this board", got is not None and (got.agent, got.board, got.sid) == ("home-front", BOARD, SID()), got)
    check(f"{m}: one sign-in line", n_of(ident.AGENT_SIGNIN_EVENT) == n + 1)
    check(f"{m}: it stays signed in", ak.still_signed_in("home-front", SID()))
check("is_key knows the prefix and nothing else", ak.is_key(KEY) and ak.is_key(BAD) and not ak.is_key("ya29.token") and not ak.is_key(None) and not ak.is_key(5))
check("an unknown key of the right shape is refused", ak.sign_in(BAD) is None)
check("a malformed key is refused", all(ak.sign_in(x) is None for x in ("ssk_", "ssk_short", KEY + "x", KEY[:-1], "ssk_" + "é" * 43, None, 7)))
read = []; sid0 = SID()
real_load = ks._load_cached
ks._load_cached = lambda: read.append(1) or real_load()
try:
    reset_log(); n = n_of(ident.AGENT_REFUSED_EVENT)
    for m in ("off", None, "bogus", 5):
        set_mode(m); read.clear()
        check(f"mode {m!r}: the key is refused as any unknown bearer, the store is not read", ak.sign_in(KEY) is None and not ak.still_signed_in("home-front", sid0) and not read, read)
    check("mode off: one refusal line each, reason mode-off", set(reasons(ident.AGENT_REFUSED_EVENT, n)) == {"mode-off"} and len(reasons(ident.AGENT_REFUSED_EVENT, n)) == 8, reasons(ident.AGENT_REFUSED_EVENT, n))
finally:
    ks._load_cached = real_load
set_mode("enforce")

for MODE in ("observe", "enforce"):
    set_mode(MODE)
    # ---- 3 revoke
    check("signed in before the revoke", ak.sign_in(KEY) is not None and ak.still_signed_in("home-front", SID()))
    sid_before = SID()
    ks.revoke("home-front")
    check("a revoked key is refused at the next request, no restart", ak.sign_in(KEY) is None and not ak.still_signed_in("home-front", sid_before))

    # ---- 4 reissue
    OLD = ks.issue("home-front"); old_sid = ks.stamp(ks.entry_for_key(OLD))
    time.sleep(0.01)
    KEY = ks.issue("home-front")
    check("a key issued again: the old key is refused, the new one signs in", ak.sign_in(OLD) is None and ak.sign_in(KEY) is not None)
    check("the new key has another stamp", SID() != old_sid and ks.holds("home-front", BOARD, SID()) and not ks.holds("home-front", BOARD, old_sid))
    check("an agent signed in with the old key is no longer signed in", not ak.still_signed_in("home-front", old_sid) and ak.still_signed_in("home-front", SID()))

    # ---- 5 board
    check("a key of an entry of another board is refused", ak.sign_in(OTHER) is None)
    check("the store holds an agent for its own board only", ks.holds("home-front", BOARD, SID()) and not ks.holds("home-front", "elsewhere", SID()) and not ks.holds("nobody", BOARD, SID()) and not ks.holds("home-front", BOARD, ""))
    n = n_of(ident.AGENT_REFUSED_EVENT)
    for odd in ("My Board", "Main:x", "x", "a" * 40, "main.v2"):
        BOARD = odd; ks.board_name = lambda odd=odd: odd
        k = ks.issue("shape-bot", board=odd)
        check(f"a board named {odd!r} refuses a valid key, logged", ak.sign_in(k) is None and reasons(ident.AGENT_REFUSED_EVENT, n)[-1:] == ["board-name"], reasons(ident.AGENT_REFUSED_EVENT, n))
        n = n_of(ident.AGENT_REFUSED_EVENT)
    BOARD = "Main"; ks.board_name = lambda: BOARD
    k = ks.issue("shape-bot", board="main")
    check("a board's name in another case signs in on the lower-case name", (ak.sign_in(k) or types.SimpleNamespace(board="")).board == "main")
    ks.revoke("shape-bot"); BOARD = "main"; ks.board_name = lambda: BOARD

    # ---- 6 provider
    provider = _oauth._auth()
    async def tok(t): return await provider.verify_token(t)
    def claims_of(t): return getattr(asyncio.run(tok(t)), "claims", None) or {}      # {} for a refused token, so a failing check is reported and the run goes on
    at = asyncio.run(tok(KEY))
    check("the board's sign-in takes a key through the store", at is not None and at.claims == {"via": "agent-key", "agent": "home-front", "board": BOARD, "sid": SID()}, getattr(at, "claims", None))
    check("the claims carry no address", at is not None and "email" not in at.claims)
    import fastmcp.server.auth.providers.google as _g
    called = []
    orig = _g.GoogleProvider.verify_token
    async def spy(self, token): called.append(token); return None
    _g.GoogleProvider.verify_token = spy
    try:
        r1 = asyncio.run(tok(BAD)); r4 = asyncio.run(tok(OTHER)); set_mode("off"); r2 = asyncio.run(tok(KEY)); set_mode(MODE)
        r6 = asyncio.run(tok("ssk_short")); ks.revoke("home-front"); r3 = asyncio.run(tok(KEY)); nokey = asyncio.run(tok("ya29.google-token"))
    finally:
        _g.GoogleProvider.verify_token = orig
    check("an unknown, other-board, off, malformed or revoked key is refused and never reaches Google", all(r is None for r in (r1, r2, r3, r4, r6)) and called == ["ya29.google-token"], called)
    KEY = ks.issue("home-front")

    # ---- 7 verify route and the sign-in service
    def req(auth):
        return types.SimpleNamespace(headers={"authorization": auth} if auth else {}, scope={}, url=types.SimpleNamespace(path="/frontdoor/verify"), method="GET")
    dv._door.check_verify = lambda h: types.SimpleNamespace(who="sign-in", refusal="")
    async def _no_challenge(request): return ""
    dv._challenge = _no_challenge
    route = dv.make(types.SimpleNamespace(auth=provider))
    ans = asyncio.run(route(req("Bearer " + KEY)))
    check("verify: a good key is 200 with the agent, the board and the stamp", ans.status_code == 200 and json.loads(ans.body) == {"agent": "home-front", "board": BOARD, "sid": SID(), "via": "agent-key"}, ans.body)
    ans = asyncio.run(route(req("Bearer " + BAD)))
    check("verify: an unknown key is 401 invalid_token", ans.status_code == 401 and json.loads(ans.body) == {"error": "invalid_token"}, ans.body)
    set_mode("off"); ans = asyncio.run(route(req("Bearer " + KEY))); set_mode(MODE)
    check("verify: a key under mode off is 401", ans.status_code == 401, ans.body)

    class FakeSvc(fsi.Service):
        def __init__(self, status, body, name=""):
            self._ans = (status, "", json.dumps(body).encode()); self.s = types.SimpleNamespace(timeout_seconds=5.0, accept_portal_token=False, board_name=name)
        async def _get(self, url, headers): return self._ans
    good = {"agent": "home-front", "board": "main", "sid": SID(), "via": "agent-key"}
    who = asyncio.run(FakeSvc(200, good).ask_board("http://b/", "s", KEY, "main"))
    check("signin: the board's agent answer is the agent identity", who == ("agent", ident.agent("main", "home-front", SID())), who)
    check("signin: an agent answer for a bearer that is no key is no sign-in", asyncio.run(FakeSvc(200, good).ask_board("http://b/", "s", "ya29.x", "main"))[0] == "down")
    check("signin: an agent answer with no valid name or stamp is no sign-in", all(asyncio.run(FakeSvc(200, {**good, **bad}).ask_board("http://b/", "s", KEY, "main"))[0] == "down" for bad in ({"agent": "a b"}, {"sid": ""}, {"sid": "x"})))
    n = n_of(ident.AGENT_REFUSED_EVENT)
    w1 = asyncio.run(FakeSvc(200, {**good, "board": "second"}).ask_board("http://b/", "s", KEY, "main"))
    check("signin: a key for board B answered by board A is refused and logged", w1[0] == "refused" and reasons(ident.AGENT_REFUSED_EVENT, n) == ["wrong-board"] and lines(ident.AGENT_REFUSED_EVENT)[-1]["board"] == "second", (w1, reasons(ident.AGENT_REFUSED_EVENT, n)))
    w2 = asyncio.run(FakeSvc(200, good).ask_board("http://b/", "s", KEY, ""))
    check("signin: a board with no name here signs no agent in, logged", w2[0] == "refused" and reasons(ident.AGENT_REFUSED_EVENT, n)[-1] == "board-unnamed", (w2, reasons(ident.AGENT_REFUSED_EVENT, n)))
    check("signin: the name is compared without case", asyncio.run(FakeSvc(200, good).ask_board("http://b/", "s", KEY, "Main"))[0] == "agent")

    class Svc(fsi.Service):
        """the whole of `_verify`, with a board that answers as told; counts the questions asked"""
        def __init__(self, answers): self.answers, self.asked = list(answers), 0; self.cache = __import__("collections").OrderedDict(); self.s = types.SimpleNamespace(cache_seconds=5.0, verify_secret_file="", members_file="", more_boards=(), board_name="main")
        async def ask(self, secret, token): self.asked += 1; return self.answers.pop(0) if len(self.answers) > 1 else self.answers[0]
    fsi._files.read_secret = lambda *a, **k: "s" * 40
    r = types.SimpleNamespace(headers={"authorization": "Bearer " + KEY})
    svc = Svc([("agent", AG), ("refused", "")])
    a1 = asyncio.run(svc._verify(r)); a2 = asyncio.run(svc._verify(r))
    check("signin: an agent identity is granted, and not kept: the next request asks the board again and a refusal is a 401", a1.status_code == 200 and a1.headers.get(fsi.IDENTITY_HEADER.lower()) == AG and a2.status_code == 401 and svc.asked == 2 and not svc.cache, (a1.status_code, a2.status_code, svc.asked))
    check("signin: an agent answer for a request with no token is not trusted", asyncio.run(Svc([("agent", AG)])._verify(types.SimpleNamespace(headers={}))).status_code == 503)

    # ---- 8 door
    B = lambda n, kind="board": types.SimpleNamespace(name=n, kind=kind, address="", label=n, personal=False)
    door = fp.Door.__new__(fp.Door)
    door.settings = types.SimpleNamespace(backends=[B("main"), B("second"), B("brain1", "brain")], members_file="", identity_header="x-id")
    door.backends = types.SimpleNamespace(by_name={b.name: b for b in door.settings.backends})
    door.members = lambda: (_ for _ in ()).throw(AssertionError("the members file is read for an agent"))
    door.aliases_of = lambda n: ()
    check("an agent is on its one board, no brain, no other board", door.backends_of(AG) == ["main"] and door.boards_of(AG) == ["main"] and door.brains_of(AG) == [])
    check("the board is resolved by name or by omission", door.resolve(AG, None) == "main" and door.resolve(AG, "main") == "main")
    try: door.resolve(AG, "second"); msg = ""
    except ToolError as e: msg = str(e)
    check("a call that names another board is refused in plain words", "second" in msg and "not one of your boards" in msg, msg)
    check("an agent of a board this door does not serve is on nothing", door.backends_of(ident.agent("gone", "x", "1")) == [] and "agent key" in fp.not_a_member(ident.agent("gone", "x", "1")))
    n = n_of(ident.AGENT_REFUSED_EVENT)
    door.refused_call(AG, "update", "second", False); door.refused_call(AG, "update", "second", False)
    got = lines(ident.AGENT_REFUSED_EVENT)[n:]
    check("each wrong-board call is logged with agent, board and reason, none held back", len(got) == 2 and all((g["actor"], g["board"], g["reason"]) == ("home-front", "main", "wrong-board") for g in got), got)
    door.refused_call(ident.agent("gone", "x", "1"), "update", None, False)
    check("an agent of a board the door does not serve is logged too", reasons(ident.AGENT_REFUSED_EVENT, n)[-1] == "wrong-board" and len(lines(ident.AGENT_REFUSED_EVENT)) == n + 3)
    door.refused_call(AG, "update", "SECRET board text with spaces", False)
    check("typed board text that is no name is never written", "SECRET" not in json.dumps(raw_lines()))
    check("the actor an access-log line gets is agent:<name>, never the raw identity", fp.actor_of(AG) == "agent:home-front" and fp.actor_of("pat") == "pat" and fp.actor_of("a@b.co") == "" and fp.actor_of(None) == "")

    # ---- 9 no member, no owner (_who on both paths) and the invite tool
    real_set = _oauth._door_settings.settings
    def refused(fn):
        try: fn(); return ""
        except ToolError as e: return str(e)
    def who():      # the identity `_who` answers, or the text it refuses with
        try: return _oauth._who()
        except ToolError as e: return str(e)
    def put_door(identity):
        _dep.get_http_request = lambda: types.SimpleNamespace(scope={_bd.SCOPE_KEY: identity}, headers=types.SimpleNamespace(items=lambda: []))
    def put_claims(claims):
        _dep.get_access_token = lambda: types.SimpleNamespace(claims=claims, client_id="test", scopes=[])
    KEY = ks.issue("home-front"); AG = ident.agent(BOARD, "home-front", SID()); PERSON = _oauth._members.members()[0].name
    # direct path: the board's own sign-in
    claims = claims_of(KEY)
    put_claims(claims)
    check("direct: a key's identity is agent:<name>, not a member", who() == "agent:home-front")
    check("direct: the agent is what `_agent` answers", _oauth._agent() == "home-front")
    check("direct: the invite tool refuses it, as for any non-admin", refused(lambda: _invite._admin(types.SimpleNamespace(admins=("home-front", "agent:home-front"), board=BOARD))) == _invite.NOT_ADMIN)
    check("direct: no member list holds the agent label", not any(p.name.startswith("agent:") or any("agent:" in e for e in p.emails) for p in _oauth._members.members()) and not _oauth._members.person_of_email("agent:home-front"))
    put_claims({"email": "pat@example.org", "via": "google", "sub": "1"})
    check("direct: a member's sign-in is as before", who() == "pat@example.org" and _oauth._agent() == "")
    put_claims({"email": "nobody@example.org", "via": "google"})
    check("direct: an address that is no member is refused as before", "not allowed" in refused(_oauth._who))
    put_claims({**claims, "sid": "1"})
    check("direct: claims with a stale stamp (a key issued again) are refused at the call", "not accepted" in refused(_oauth._who) and _oauth._agent() == "")
    put_claims({**claims, "email": "pat@example.org", "via": "google", "agent": "home-front"})
    check("direct: an agent field on a google claim is nothing", who() == "pat@example.org")
    put_claims({**claims}); ks.revoke("home-front")
    check("direct: a key revoked after the sign-in is refused at the call", "not accepted" in refused(_oauth._who))
    put_claims(claims_of(ks.issue("home-front"))); set_mode("off")
    check("direct: mode off ends the sign-in at the call", "not accepted" in refused(_oauth._who)); set_mode(MODE)
    # front door path: the identity the door signed
    KEY = ks.issue("home-front"); AG = ident.agent(BOARD, "home-front", SID())
    _oauth._door_settings.settings = lambda *a: dataclasses.replace(real_set(*a), identity=True)
    try:
        put_door(AG)
        check("door: a key's identity is agent:<name>, not a member", who() == "agent:home-front")
        check("door: the invite tool refuses it", refused(lambda: _invite._admin(types.SimpleNamespace(admins=("home-front", "agent:home-front"), board=BOARD))) == _invite.NOT_ADMIN)
        n = n_of(ident.AGENT_REFUSED_EVENT)
        put_door(ident.agent("elsewhere", "home-front", SID()))
        check("door: an identity of another board is refused on this one, logged", "not accepted" in refused(_oauth._who) and reasons(ident.AGENT_REFUSED_EVENT, n)[:1] == ["wrong-board"], reasons(ident.AGENT_REFUSED_EVENT, n))
        put_door(ident.agent(BOARD, "home-front", "1"))
        check("door: an identity with a stale stamp (a key issued again) is refused at the call", "not accepted" in refused(_oauth._who))
        put_door(AG); set_mode("off")
        check("door: mode off ends the sign-in at the call", "not accepted" in refused(_oauth._who)); set_mode(MODE)
        put_door(AG); ks.revoke("home-front")
        check("door: a key revoked after the door signed is refused at the call, logged", "not accepted" in refused(_oauth._who) and "key-unknown" in reasons(ident.AGENT_REFUSED_EVENT, n))
        put_door(PERSON)
        check("door: a member's key is as before", who() == "pat@example.org" and _oauth._agent() == "")
        put_door("stranger")
        check("door: a name no member holds is refused as before", "not allowed" in refused(_oauth._who))
        put_door("!agent:main:home-front")
        check("door: a text that only looks like an agent identity is no one", "not allowed" in refused(_oauth._who))
        put_door(""); check("door: no identity is refused as before", refused(_oauth._who) == _bd.NO_IDENTITY)
    finally:
        _oauth._door_settings.settings = real_set

    # ---- 10 sender
    KEY = ks.issue("home-front"); set_mode(MODE); n_ref = n_of(ident.AGENT_REFUSED_EVENT)
    def sender_check(tool, **a): return refused(lambda: ak.check_sender(tool, a, "home-front"))
    check("a write by its own name passes", sender_check("update", sender="Home-Front") == "" and sender_check("message", text="x") == "")
    check("a read passes whatever it claims", sender_check("get", sender="sam") == "")
    e = sender_check("update", sender="sam")
    check("a write that claims another sender is refused", "home-front" in e and "sam" in e, e)
    check("it is logged as sender-differs", reasons(ident.AGENT_REFUSED_EVENT, n_ref) == ["sender-differs"], reasons(ident.AGENT_REFUSED_EVENT, n_ref))
    ak.load_world = lambda: ak.World(board="main", board_of={"home-front": "main"}.get, is_person=lambda w: w.casefold() == "sam")
    put_claims(claims_of(KEY)); seen = []
    class Ctx: message = types.SimpleNamespace(name="update", arguments={"item_id": "1"})
    async def nxt(context): seen.append(ak.VERIFIED.get()); return "done"
    res = asyncio.run(_mw._AgentKeys(NO_TOOLS).on_call_tool(Ctx(), nxt))
    check("a write with no sender is stamped with the agent for the call, and the stamp is reset after", res == "done" and seen == ["home-front"] and ak.VERIFIED.get() == "", seen)
    class Ctx2: message = types.SimpleNamespace(name="update", arguments={"item_id": "1", "sender": "sam"})
    check("the middleware refuses a write that names another sender", "signed in as the agent" in refused(lambda: asyncio.run(_mw._AgentKeys(NO_TOOLS).on_call_tool(Ctx2(), nxt))))
    put_claims({"email": "pat@example.org", "via": "google"}); seen.clear(); _dep.get_http_request = lambda: types.SimpleNamespace(scope={}, headers=types.SimpleNamespace(items=lambda: []))
    asyncio.run(_mw._AgentKeys(NO_TOOLS).on_call_tool(Ctx2(), nxt))
    check("a member's write is not touched by the agent check", seen == [""], seen)

    class Ctx3: message = types.SimpleNamespace(name="create", arguments={"subject": "s", "owner": "sam"})
    put_claims(claims_of(KEY))
    check("create: the old owner input naming another is refused as a sender is", "signed in as the agent" in refused(lambda: asyncio.run(_mw._AgentKeys(NO_TOOLS).on_call_tool(Ctx3(), nxt))))
    check("create: its own name in owner passes", sender_check("create", owner="home-front", subject="s") == "")
    check("owner is no writer on update", sender_check("update", owner="sam") == "")
    # the same refusal for a call that came through the front door
    _oauth._door_settings.settings = lambda *a: dataclasses.replace(real_set(*a), identity=True)
    try:
        put_door(ident.agent(BOARD, "home-front", SID())); seen.clear(); n = n_of(ident.AGENT_REFUSED_EVENT)
        check("door: the middleware refuses a write that names another sender", "signed in as the agent" in refused(lambda: asyncio.run(_mw._AgentKeys(NO_TOOLS).on_call_tool(Ctx2(), nxt))) and reasons(ident.AGENT_REFUSED_EVENT, n) == ["sender-differs"] and not seen, reasons(ident.AGENT_REFUSED_EVENT, n))
        check("door: a write with no sender is stamped with the agent", asyncio.run(_mw._AgentKeys(NO_TOOLS).on_call_tool(Ctx(), nxt)) == "done" and seen == ["home-front"], seen)
        check("door: the old owner input naming another is refused", "signed in as the agent" in refused(lambda: asyncio.run(_mw._AgentKeys(NO_TOOLS).on_call_tool(Ctx3(), nxt))))
    finally:
        _oauth._door_settings.settings = real_set

    # ---- 10b roster: the board-boundary check on a signed-in agent, and on a call with no key
    def world(**homes):
        return lambda: ak.World(board="main", board_of=homes.get, is_person=lambda w: w.casefold() == "sam")
    def call(sender, tool="update"):
        ctx = types.SimpleNamespace(message=types.SimpleNamespace(name=tool, arguments={"item_id": "1", "sender": sender}))
        seen.clear()
        return refused(lambda: asyncio.run(_mw._AgentKeys(NO_TOOLS).on_call_tool(ctx, nxt)))
    signed_claims = claims_of(KEY)
    signed_door = ident.agent(BOARD, "home-front", SID())
    real_same = ak._sr.same
    ak._sr.same = lambda a, b: True if (a, b) == ("cse_1", "home-front") else real_same(a, b)
    try:
        for path in ("direct", "door"):
            if path == "door":
                _oauth._door_settings.settings = lambda *a: dataclasses.replace(real_set(*a), identity=True)
                put_door(signed_door)
            else:
                put_claims(signed_claims)
            ak.load_world = world(**{"home-front": "second"})
            e = call("home-front")
            check(f"{path}: an agent the roster lists on another board is refused its own write", "belongs to another board" in e and not seen, (e, seen))
            ak.load_world = world()
            e = call("home-front")
            check(f"{path}: an agent the roster does not list is refused its own write", "not a registered agent" in e and not seen, (e, seen))
            ak.load_world = world(**{"home-front": "main"})
            check(f"{path}: an agent on its board writes under its own name", call("home-front") == "" and seen == ["home-front"], seen)
            e = call("cse_1")
            check(f"{path}: a sender written as the agent's id is judged as the agent", e == "" and seen == ["home-front"], (e, seen))
            # a call with no key (a member's sign-in): logged in observe, refused in enforce, as before
            if path == "door":
                put_door(PERSON)
            else:
                put_claims({"email": "pat@example.org", "via": "google"})
            ak.load_world = world(**{"other-bot": "second"})
            for who, rule in (("other-bot", ak.OTHER_BOARD), ("nobody-here", ak.UNKNOWN_SENDER)):
                reset_log(); n = n_of(ak.EVENT); e = call(who)
                if MODE == "observe":
                    check(f"{path}: an unkeyed {rule} write goes through with one shadow line", e == "" and seen == [""] and reasons(ak.EVENT, n) == [rule], (e, seen, reasons(ak.EVENT, n)))
                else:
                    check(f"{path}: an unkeyed {rule} write is refused, no shadow line", e.startswith("Refused: ") and not seen and n_of(ak.EVENT) == n, (e, seen))
            _oauth._door_settings.settings = real_set
    finally:
        ak._sr.same = real_same
        _oauth._door_settings.settings = real_set
        ak.load_world = world(**{"home-front": "main"})
MODE = ""
set_mode("enforce")

# ---- 12 every write: each registered tool that can write, by a signed-in agent, through the real server's middleware; a probe stands where the tool body would run
from stackshot.web import server as _server
from stackshot.web import middleware as _mw2
from stackshot.service import tool_access as _acc
mcp = _server.mcp
WRITE_ARGS = {"anchors": {"project": "projects/alpha", "add": ["https://github.com/o/r/pull/1"]}, "canvas": {"action": "add"}}      # a by-args tool needs the arguments that make its call a write
tools = {t.name: t for t in asyncio.run(mcp.list_tools(run_middleware=False))}
WRITERS = sorted(n for n in tools if _acc.TOOL_CLASS.get(n, _acc.WRITE) != _acc.READ)
check("every by-args tool has write arguments here", {n for n in WRITERS if _acc.TOOL_CLASS.get(n) == _acc.BY_ARGS} <= set(WRITE_ARGS))
TAKES = {n for n in WRITERS if "sender" in (tools[n].parameters.get("properties") or {})}
check("the walk sees writers with and without a sender", {"update", "create", "complete", "confirm", "message", "canvas", "route"} <= TAKES and {"anchors", "bump_versions"} <= set(WRITERS) - TAKES, (sorted(TAKES), WRITERS))
got = []
class Probe(_mw2._MW):
    async def on_call_tool(self, context, call_next):
        got.append((dict(context.message.arguments or {}), ak.VERIFIED.get()))
        raise ToolError("probe")
probe = Probe()
def run_tool(name, args):
    got.clear()
    return refused(lambda: asyncio.run(mcp.call_tool(name, dict(args))))
def as_path(path, signed):
    """the caller of the next calls: the signed-in agent, or the member, on the board's own sign-in or through the door"""
    if path == "door":
        _oauth._door_settings.settings = lambda *a: dataclasses.replace(real_set(*a), identity=True)
        put_door(ident.agent(BOARD, "home-front", SID()) if signed else PERSON)
    else:
        _oauth._door_settings.settings = real_set
        put_claims(claims_of(KEY) if signed else {"email": "pat@example.org", "via": "google"})
def world(**homes):
    return lambda: ak.World(board="main", board_of=homes.get, is_person=lambda w: w.casefold() in ("sam", "home-front"))      # a member of the agent's own name does not lift the rule
KEY = ks.issue("home-front")
for MODE in ("observe", "enforce"):
    set_mode(MODE)
    for path in ("direct", "door"):
        mcp.add_middleware(probe)
        try:
            for name in WRITERS:
                base = WRITE_ARGS.get(name, {})
                variants = {"no sender": base, **({"empty sender": {**base, "sender": ""}} if name in TAKES else {})}
                for label, args in variants.items():
                    as_path(path, True)
                    ak.load_world = world(**{"home-front": "second"})
                    e = run_tool(name, args)
                    check(f"{path}: {name}, {label}: refused for an agent of another board", "belongs to another board" in e and not got, (e, got))
                    ak.load_world = world(**{"home-front": "main"})
                    e = run_tool(name, args)
                    want = {**args, "sender": "home-front"} if name in TAKES else args
                    check(f"{path}: {name}, {label}: goes on as the agent", e == "probe" and got == [(want, "home-front")], (e, got, want))
                    as_path(path, False)
                    e = run_tool(name, args)
                    check(f"{path}: {name}, {label}: a call with no key is as before", e == "probe" and got == [(args, "")], (e, got))
            as_path(path, True)
            e = run_tool("get", {"item_id": "a1"})
            check(f"{path}: a read is given no sender", e == "probe" and got == [({"item_id": "a1"}, "home-front")], (e, got))
        finally:
            mcp.middleware.remove(probe)
        # the real update: a step status written with no sender is the agent's, never the mover's
        as_path(path, True)
        ak.load_world = world(**{"home-front": "main"})
        item(1, needs=["home-agent"]); item(2, needs=["home-agent", "home-front"])
        for label, extra in (("no sender", {}), ("empty sender", {"sender": ""})):
            e = run_tool("update", {"item_id": "a1", "work": {"text": "looking", "state": "doing"}, **extra})
            check(f"{path}: work= with {label} by an agent that is neither mover nor in needs is refused", "home-front is neither" in e, e)
        e = run_tool("update", {"item_id": "a2", "work": {"text": "looking", "state": "doing"}})
        stored = json.loads((T / "store/a/2.json").read_text(encoding="utf-8"))
        check(f"{path}: work= by an agent named in needs is its own step", e == "" and "home-front: looking" in stored["metadata"].get("next", "") and stored.get("written_by") == "home-front", (e, stored["metadata"].get("next"), stored.get("written_by")))
_oauth._door_settings.settings = real_set
MODE = ""
set_mode("enforce")

# a check that raises refuses with a line, not silently
def boom(*a): raise RuntimeError("x")
real_entry, real_holds, n = ks.entry_for_key, ks.holds, n_of(ident.AGENT_REFUSED_EVENT)
ks.entry_for_key = ks.holds = boom
try:
    check("a check that raises signs nobody in", ak.sign_in(KEY) is None and not ak.still_signed_in("home-front", "1"))
finally:
    ks.entry_for_key, ks.holds = real_entry, real_holds
check("and each is logged as check-failed", reasons(ident.AGENT_REFUSED_EVENT, n) == ["check-failed", "check-failed"], reasons(ident.AGENT_REFUSED_EVENT, n))

# the sign-in service's own log: nothing made from a key
said = []
class Keep(logging.Handler):
    def emit(self, record): said.append(record.getMessage())
keep = Keep(); fsi.log.addHandler(keep); level = fsi.log.level; fsi.log.setLevel(logging.DEBUG)
try:
    for answer in (("agent", AG), ("refused", ""), ("down", "why")):
        asyncio.run(Svc([answer])._verify(r))
finally:
    fsi.log.removeHandler(keep); fsi.log.setLevel(level)
sent = r.headers["authorization"].split()[1]
check("signin: its log lines say agent-key, never the key's hash", len(said) == 3 and all("agent-key" in m or "agent key" in m for m in said) and not any(fsi.tag(sent) in m or sent[4:12] in m for m in said), said)

# ---- 11 logs
reset_log(); n_ok, n_no = n_of(ident.AGENT_SIGNIN_EVENT), n_of(ident.AGENT_REFUSED_EVENT)
KEY = ks.issue("home-front")
ak.sign_in(KEY); ak.sign_in(KEY); ak.sign_in(BAD); ak.sign_in("ssk_short"); ak.sign_in(OTHER)
set_mode("off"); ak.sign_in(KEY); set_mode("observe"); ak.sign_in(KEY); set_mode("enforce")
ks.revoke("home-front"); ak.sign_in(KEY)
ok = lines(ident.AGENT_SIGNIN_EVENT)[n_ok:]; no = lines(ident.AGENT_REFUSED_EVENT)[n_no:]
check("each sign-in is a line with agent and board, none held back", len(ok) == 3 and all((o["actor"], o["board"], o["outcome"]) == ("home-front", BOARD, "ok") for o in ok), ok)
check("each refusal has its reason", [r["reason"] for r in no] == ["key-unknown", "malformed", "wrong-board", "mode-off", "key-unknown"], [r["reason"] for r in no])
check("each refusal names the board where it knows it", all(r["event"] == ident.AGENT_REFUSED_EVENT and r["outcome"] == "refused" for r in no) and no[2]["actor"] == "other-bot" and no[2]["board"] == "elsewhere")
blob = json.dumps(raw_lines()) + "".join(p.read_text(encoding="utf-8", errors="replace") for p in (T / "state").rglob("*") if p.is_file() and not p.name.startswith("agent-keys.json"))
bad = [k for k in (KEY, OTHER, BAD, OLD) if k in blob or k[:8] in blob.replace("ssk_x", "") or k[4:12] in blob or hashlib.sha256(k.encode()).hexdigest() in blob]
check("no line holds a key, a prefix of it or its hash", not bad and "ssk_" not in blob, bad)

print(("ok" if not fails else "FAILED") + f": agent key sign-in scenario, {len(ran)} checks" + (f", {len(fails)} failed" if fails else "")); sys.stdout.flush()
os._exit(1 if fails else 0)
