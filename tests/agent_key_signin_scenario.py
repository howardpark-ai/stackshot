"""Scenario test for sign-in by agent key (`Authorization: Bearer ssk_...`; service/agent_keys.py `sign_in`, web/auth/oauth.py, web/routes/door_verify.py, frontdoor/signin.py, frontdoor/provider.py,
core/frontdoor_identity.py): on the board's own `/mcp` (direct) and through the front door. Fixture store in a scratch folder, no network, no live board.

  1  identity   `frontdoor_identity.agent` / `agent_of`: one shape with the key's stamp, no address and no member's key can be one, a bad name makes none; `KEY_PREFIX` is the store's prefix
  2  modes      observe and enforce sign a key in; off refuses it without reading the store (`mode-off`), a word that is no mode is off; an unknown or malformed key is refused
  3  revoke     a revoked key is refused at the next request with no restart, and `still_signed_in` turns false at once
  4  reissue    a key issued again for the same agent: the old key is refused, and an agent signed in with it (its identity or its claims) is refused at the next call, whatever window a signed identity has
  5  board      a key whose entry belongs to another board is refused (`wrong-board`); a board whose name cannot be written in an agent identity refuses with `board-name` (logged, never a silent 503)
  6  provider   the board's own sign-in takes a key only through `sign_in` (a key never reaches Google, never the machine token), an unkeyed bearer still goes to Google, claims carry agent, board, stamp and no address
  7  verify     `GET /frontdoor/verify` answers 200 with the agent for a good key and 401 for a refused one; the sign-in service turns that into the agent identity, never caches it, refuses it with no token, and
                takes no answer of a board that is not the board of the key (or that it knows no name for), each with an event, and its own log line says that the board accepted the key
  8  door       the front door: an agent with an unmarked key is on its one board, no brain, no members file, a call that names another board is refused and logged
  9  nomember   a key is no member and no owner: `_who` answers `agent:<name>` on both paths, the invite tool refuses it, a member's sign-in is as before
  10 sender     a write by a key that names another sender is refused and logged; its own name and a read pass; a write with no sender is stamped with the agent (`VERIFIED`) by the middleware
  10b roster    the board-boundary check refuses a signed-in agent the roster lists on another board or not at all, in observe too; an unkeyed call is logged in observe and refused in enforce, as it was
  12 writes     every registered tool that can write, with no sender or an empty one, is judged by the boundary rule as the agent and goes on as the agent; a step status never lands under the mover's name
  13 writer     every argument that names a writer (`tool_access.ARGS`: sender, owner, owner_name, the `agent` of `work` in each of its forms) and names another is refused before the tool body runs, the agent's own
                name in any case is written as the agent's, an argument that names a target goes on as given, and a call with no key is as before; the real update leaves another agent's step untouched
  14 renamed    a key signs in the session it was issued to: once another session has the name, it is refused, at the sign-in and at the next call, and stays refused whatever later happens to the name; a key with no session of its own goes by the name
  16 anchors    a signed-in agent of a personal board adds the account anchors (Gmail, Drive, Slack, GitHub notifications), with one access-log line; refused on a shared board, for an agent of another board or none, and for a stale, revoked or unsigned identity
  15 table      every parameter of every registered tool that can write, and every key of a structured one, is in one class of `tool_access.ARGS`; one that nobody classified fails here
  17 member     a key marked as a member's own agent (`issue --member`), through the real tool, verify route, sign-in service and front door over stand-in brains: it writes and reads that member's personal brain of
                its board and no other brain; an unmarked key, another member's mark, a removed or second member and a shared brain are refused; what the tool refuses to mark; a page it writes is noted as the agent
  11 logs       every sign-in and refusal is one access-log line with event, agent, board, reason, none held back, and no line, anywhere, holds a key, a prefix of it or its hash

Sections 3 to 10b run twice, with `[agent_keys] mode` observe and then enforce: every restriction on a signed-in agent holds in both.

    tests/run-suite agent_key_signin         -> exit 0 / 1"""
import asyncio, contextlib, dataclasses, hashlib, io, itertools, json, logging, os, pathlib, re, sys, time, types, unittest.mock

SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
sys.path.insert(0, SCR); sys.path.insert(0, STACK)
import _scratch, _instance, _env

tmp = _scratch.mkdtemp(prefix="agentkeysignin-"); T = pathlib.Path(tmp)
for k in ("STACKSHOT_FLEET_DIR", "STACKSHOT_URL", "STACKSHOT_AUTH", "BOARD_MCP_AUTH"): os.environ.pop(k, None)
os.environ["STACKSHOT_KEY_MARK"] = "ordinary"      # what a launcher says for a session on a host
toml = _instance.set_emails(_instance.apply(_instance.base_toml()), ["pat@example.org"])
# no publish pass during the test: a real write starts one, and it would rebuild the seeded project list from the empty scratch brain
toml, n = re.subn(r"(?m)^debounce_seconds = \d+", "debounce_seconds = 3600", toml); assert n == 1, "debounce_seconds"
_env.write(tmp, toml, rulebook=False, rules=False, sessions="sala")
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
from stackshot.tools import agent_keys as agent_keys_tool
from stackshot.web.auth import oauth as _oauth
from stackshot.web.routes import door_verify as dv
from stackshot.web.tools import invite as _invite
from stackshot.web.tools import slack_post as _slack_post
from stackshot.web import middleware as _mw
from stackshot.frontdoor import provider as fp, signin as fsi, backend as fbackend
from stackshot.web import page_notes as _page_notes
import _frontdoor_brains as FD
REAL = (_dep.get_http_request, _dep.get_access_token, fsi._files.read_secret)      # sections 7 to 16 put stand-ins here; section 17 runs a real front door and needs the real ones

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
KEY = ks.issue("home-front", mark=ks.ORDINARY); OTHER = ks.issue("other-bot", board="elsewhere", mark=ks.ORDINARY); BAD = "ssk_" + "x" * 43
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
AROUND = {"a space before": " " + BAD, "two spaces before": "  " + BAD, "a tab before": "\t" + BAD, "a space after": BAD + " ", "a tab after": BAD + "\t", "quotes": f'"{BAD}"', "the scheme twice": "Bearer " + BAD}
check("is_key sees a key with something around it", all(ak.is_key(t) for t in AROUND.values()), [k for k, t in AROUND.items() if not ak.is_key(t)])
check("a prefix in the middle of another token is no key", not any(ak.is_key(x) for x in ("ya29.assk_b", "ya29.-ssk_b", "ya29._ssk_b", "ya29/ssk_b")))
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
    OLD = ks.issue("home-front", mark=ks.ORDINARY); old_sid = ks.stamp(ks.entry_for_key(OLD))
    time.sleep(0.01)
    KEY = ks.issue("home-front", mark=ks.ORDINARY)
    check("a key issued again: the old key is refused, the new one signs in", ak.sign_in(OLD) is None and ak.sign_in(KEY) is not None)
    check("the new key has another stamp", SID() != old_sid and ks.holds("home-front", BOARD, SID()) and not ks.holds("home-front", BOARD, old_sid))
    check("an agent signed in with the old key is no longer signed in", not ak.still_signed_in("home-front", old_sid) and ak.still_signed_in("home-front", SID()))

    # ---- 5 board
    check("a key of an entry of another board is refused", ak.sign_in(OTHER) is None)
    check("the store holds an agent for its own board only", ks.holds("home-front", BOARD, SID()) and not ks.holds("home-front", "elsewhere", SID()) and not ks.holds("nobody", BOARD, SID()) and not ks.holds("home-front", BOARD, ""))
    n = n_of(ident.AGENT_REFUSED_EVENT)
    for odd in ("My Board", "Main:x", "x", "a" * 40, "main.v2"):
        BOARD = odd; ks.board_name = lambda odd=odd: odd
        k = ks.issue("shape-bot", board=odd, mark=ks.ORDINARY)
        check(f"a board named {odd!r} refuses a valid key, logged", ak.sign_in(k) is None and reasons(ident.AGENT_REFUSED_EVENT, n)[-1:] == ["board-name"], reasons(ident.AGENT_REFUSED_EVENT, n))
        n = n_of(ident.AGENT_REFUSED_EVENT)
    BOARD = "Main"; ks.board_name = lambda: BOARD
    k = ks.issue("shape-bot", board="main", mark=ks.ORDINARY)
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
        plain = list(called); called.clear(); KEY = ks.issue("home-front", mark=ks.ORDINARY); n = n_of(ident.AGENT_REFUSED_EVENT)
        from mcp.server.auth.middleware.bearer_auth import BearerAuthBackend      # the parser the server runs: what follows `Bearer ` is the token, untrimmed
        heads = {k: "Bearer " + t.replace(BAD, KEY) for k, t in AROUND.items()}
        took = {k: asyncio.run(BearerAuthBackend(provider).authenticate(types.SimpleNamespace(headers={"Authorization": h}))) for k, h in heads.items()}
        check("a good key with a space, a tab or a quote around it is refused as malformed and never reaches Google", not called and not any(took.values()) and reasons(ident.AGENT_REFUSED_EVENT, n) == ["malformed"] * len(heads),
              ([k for k, h in heads.items() if h[7:] in called], reasons(ident.AGENT_REFUSED_EVENT, n)))
        check("the same header with one space signs in", bool(asyncio.run(BearerAuthBackend(provider).authenticate(types.SimpleNamespace(headers={"Authorization": "Bearer " + KEY})))))
        called = plain
    finally:
        _g.GoogleProvider.verify_token = orig
    check("an unknown, other-board, off, malformed or revoked key is refused and never reaches Google", all(r is None for r in (r1, r2, r3, r4, r6)) and called == ["ya29.google-token"], called)
    KEY = ks.issue("home-front", mark=ks.ORDINARY)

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
    check("signin: a key for board B answered by board A is not taken, and logged", w1 == ("not-taken", "wrong-board") and reasons(ident.AGENT_REFUSED_EVENT, n) == ["wrong-board"] and lines(ident.AGENT_REFUSED_EVENT)[-1]["board"] == "second", (w1, reasons(ident.AGENT_REFUSED_EVENT, n)))
    w2 = asyncio.run(FakeSvc(200, good).ask_board("http://b/", "s", KEY, ""))
    check("signin: a board with no name here signs no agent in, logged", w2 == ("not-taken", "board-unnamed") and reasons(ident.AGENT_REFUSED_EVENT, n)[-1] == "board-unnamed", (w2, reasons(ident.AGENT_REFUSED_EVENT, n)))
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
    door.settings = types.SimpleNamespace(backends=[B("main"), B("second"), B("brain1", "brain")], members_file="", members={}, identity_header="x-id")
    door.backends = types.SimpleNamespace(by_name={b.name: b for b in door.settings.backends})
    door.members = lambda: (_ for _ in ()).throw(AssertionError("the members file is read for an agent"))
    door.aliases_of = lambda n: ()
    check("an agent is on its one board, no brain, no other board (an unmarked key)", door.backends_of(AG) == ["main"] and door.boards_of(AG) == ["main"] and door.brains_of(AG) == [])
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
    KEY = ks.issue("home-front", mark=ks.ORDINARY); AG = ident.agent(BOARD, "home-front", SID()); PERSON = _oauth._members.members()[0].name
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
    put_claims(claims_of(ks.issue("home-front", mark=ks.ORDINARY))); set_mode("off")
    check("direct: mode off ends the sign-in at the call", "not accepted" in refused(_oauth._who)); set_mode(MODE)
    # front door path: the identity the door signed
    KEY = ks.issue("home-front", mark=ks.ORDINARY); AG = ident.agent(BOARD, "home-front", SID())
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
    KEY = ks.issue("home-front", mark=ks.ORDINARY); set_mode(MODE); n_ref = n_of(ident.AGENT_REFUSED_EVENT)
    ak.load_world = lambda: ak.World(board="main", board_of={"home-front": "main"}.get, is_person=lambda w: w.casefold() == "sam")
    async def body(context): return None
    def sender_check(tool, **a):
        put_claims(claims_of(KEY))
        return refused(lambda: asyncio.run(_mw._AgentKeys().on_call_tool(types.SimpleNamespace(message=types.SimpleNamespace(name=tool, arguments=a)), body)))
    check("a write by its own name passes", sender_check("update", sender="Home-Front") == "" and sender_check("message", text="x") == "")
    check("a read passes whatever it claims", sender_check("get", sender="sam") == "")
    e = sender_check("update", sender="sam")
    check("a write that claims another sender is refused", "home-front" in e and "sam" in e, e)
    check("it is logged as sender-differs", reasons(ident.AGENT_REFUSED_EVENT, n_ref) == ["sender-differs"], reasons(ident.AGENT_REFUSED_EVENT, n_ref))
    put_claims(claims_of(KEY)); seen = []
    class Ctx: message = types.SimpleNamespace(name="update", arguments={"item_id": "1"})
    async def nxt(context): seen.append(ak.VERIFIED.get()); return "done"
    res = asyncio.run(_mw._AgentKeys().on_call_tool(Ctx(), nxt))
    check("a write with no sender is stamped with the agent for the call, and the stamp is reset after", res == "done" and seen == ["home-front"] and ak.VERIFIED.get() == "", seen)
    class Ctx2: message = types.SimpleNamespace(name="update", arguments={"item_id": "1", "sender": "sam"})
    check("the middleware refuses a write that names another sender", "signed in as the agent" in refused(lambda: asyncio.run(_mw._AgentKeys().on_call_tool(Ctx2(), nxt))))
    put_claims({"email": "pat@example.org", "via": "google"}); seen.clear(); _dep.get_http_request = lambda: types.SimpleNamespace(scope={}, headers=types.SimpleNamespace(items=lambda: []))
    asyncio.run(_mw._AgentKeys().on_call_tool(Ctx2(), nxt))
    check("a member's write is not touched by the agent check", seen == [""], seen)

    class Ctx3: message = types.SimpleNamespace(name="create", arguments={"subject": "s", "owner": "sam"})
    put_claims(claims_of(KEY))
    check("create: the old owner input naming another is refused as a sender is", "signed in as the agent" in refused(lambda: asyncio.run(_mw._AgentKeys().on_call_tool(Ctx3(), nxt))))
    check("create: its own name in owner passes", sender_check("create", owner="home-front", subject="s") == "")
    check("update: owner and owner_name are what the item says of its creator, so another name is refused there too", all("signed in as the agent" in sender_check("update", **{k: "sam"}) for k in ("owner", "owner_name")))
    # the same refusal for a call that came through the front door
    _oauth._door_settings.settings = lambda *a: dataclasses.replace(real_set(*a), identity=True)
    try:
        put_door(ident.agent(BOARD, "home-front", SID())); seen.clear(); n = n_of(ident.AGENT_REFUSED_EVENT)
        check("door: the middleware refuses a write that names another sender", "signed in as the agent" in refused(lambda: asyncio.run(_mw._AgentKeys().on_call_tool(Ctx2(), nxt))) and reasons(ident.AGENT_REFUSED_EVENT, n) == ["sender-differs"] and not seen, reasons(ident.AGENT_REFUSED_EVENT, n))
        check("door: a write with no sender is stamped with the agent", asyncio.run(_mw._AgentKeys().on_call_tool(Ctx(), nxt)) == "done" and seen == ["home-front"], seen)
        check("door: the old owner input naming another is refused", "signed in as the agent" in refused(lambda: asyncio.run(_mw._AgentKeys().on_call_tool(Ctx3(), nxt))))
    finally:
        _oauth._door_settings.settings = real_set

    # ---- 10b roster: the board-boundary check on a signed-in agent, and on a call with no key
    def world(**homes):
        return lambda: ak.World(board="main", board_of=homes.get, is_person=lambda w: w.casefold() == "sam")
    def call(sender, tool="update"):
        ctx = types.SimpleNamespace(message=types.SimpleNamespace(name=tool, arguments={"item_id": "1", "sender": sender}))
        seen.clear()
        return refused(lambda: asyncio.run(_mw._AgentKeys().on_call_tool(ctx, nxt)))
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
KEY = ks.issue("home-front", mark=ks.ORDINARY)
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
                    if name == "message":
                        check(f"{path}: {name}, {label}: an agent of another board sends it, as the agent", e == "probe" and got == [({**args, "sender": "home-front"}, "home-front")], (e, got))
                    else:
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

# ---- 13 writer: each argument that can name who a write is by, listed here by hand so that this section does not lean on the table it is there to hold (section 15 compares the two)
NAMING = {"create": ("sender", "owner", "owner_name"), "update": ("sender", "owner", "owner_name"), **{n: ("sender",) for n in ("canvas", "complete", "confirm", "message", "route")}}
FORMS = {"an object": lambda d: d, "JSON text": json.dumps, "JSON text after a space": lambda d: " " + json.dumps(d)}
def naming(who):
    """(tool, the argument, a label, the call's arguments) for each way a call can name `who` as its writer"""
    for tool, keys in NAMING.items():
        for k in keys: yield tool, k, k, {**WRITE_ARGS.get(tool, {}), k: who}
    for form, put in FORMS.items(): yield "update", "work.agent", f"work.agent, {form}", {"item_id": "a2", "work": put({"text": "looking", "state": "doing", "agent": who})}
TARGETS = {"create": {"agent": "home-agent", "contact": "home-agent", "mover": "home-agent", "needs": ["home-agent"], "next": "home-agent: build it", "observers": ["home-agent"], "then": "home-agent",
                      "said": [{"tag": "Acked-by", "quote": "yes", "msg": "u", "session": "home-agent"}]},
           "update": {"agent": "home-agent", "contact": "home-agent", "mover": "home-agent", "needs": ["home-agent"], "next": "home-agent: build it", "observers": ["home-agent"], "then": "home-agent",
                      "reword": {"1": "home-agent: build it"}, "tell_him": "home-agent", "said": [{"tag": "Acked-by", "quote": "yes", "msg": "u", "session": "home-agent"}]},
           "complete": {"said": [{"tag": "Acked-by", "quote": "yes", "msg": "u", "session": "home-agent"}]}, "message": {"to": "home-agent"}, "route": {"to": "home-agent"}}
from stackshot.fleet import sessions_registry as _sr
REG = T / "sala/a/session-registry.json"; REG.parent.mkdir(parents=True, exist_ok=True)
FIRST, SECOND = "00000000-0000-4000-8000-00000000000a", "00000000-0000-4000-8000-00000000000b"
def fleet(first=(), second=()):
    """the fleet tool's registry: for each of two sessions its current name and then its old ones; none for a session it does not hold"""
    rows = {i: {"id": i, "name": v[0], "aliases": list(v[1:]), "state": "live"} for i, v in ((FIRST, first), (SECOND, second)) if v}
    REG.write_text(json.dumps({"schema": 1, "machine": "a", "sessions": rows}), encoding="utf-8"); _sr.reset()
for MODE in ("observe", "enforce"):
    set_mode(MODE)
    for path in ("direct", "door"):
        ak.load_world = world(**{"home-front": "main", "home-agent": "main", "other-bot": "second"})
        as_path(path, True); mcp.add_middleware(probe)
        try:
            for who in ("home-agent", "other-bot", "sam"):
                for tool, arg, label, args in naming(who):
                    n = n_of(ident.AGENT_REFUSED_EVENT); e = run_tool(tool, args)
                    check(f"{path}: {tool}, {label} naming {who}: refused before the tool runs, one sender-differs line", "signed in as the agent home-front" in e and f"({arg}={who})" in e and not got
                          and reasons(ident.AGENT_REFUSED_EVENT, n) == ["sender-differs"], (e, got, reasons(ident.AGENT_REFUSED_EVENT, n)))
            e = run_tool("update", {"item_id": "a2", "work": {"text": "x", "agent": "ssk_ typed here"}})
            check(f"{path}: a text that is no name is not repeated in the refusal", "(work.agent=another name)" in e and "ssk_" not in e and not got, e)
            for tool, arg, label, args in naming("Home-Front"):
                e = run_tool(tool, args)
                a = got[0][0] if got else {}
                name = a["work"].get("agent") if arg == "work.agent" and isinstance(a.get("work"), dict) else a.get(arg)
                check(f"{path}: {tool}, {label}: its own name in another case is written as its own", e == "probe" and name == "home-front" and a.get("sender") == "home-front" and got[0][1] == "home-front", (e, got))
            fleet(("home-front", "front-before"), ("home-agent", "agent-before"))      # the registry knows both: a permanent id and an old name are read as the session they are
            for who, own in ((FIRST, True), ("front-before", True), (SECOND, False), ("agent-before", False)):
                for tool, arg, label, args in naming(who):
                    e = run_tool(tool, args); a = got[0][0] if got else {}
                    name = a["work"].get("agent") if arg == "work.agent" and isinstance(a.get("work"), dict) else a.get(arg)
                    if own: check(f"{path}: {tool}, {label} naming the agent as {who}: written under its name", e == "probe" and name == a.get("sender") == "home-front", (e, got))
                    else: check(f"{path}: {tool}, {label} naming another agent as {who}: refused", "signed in as the agent home-front" in e and not got, (e, got))
            fleet()
            for tool, named in TARGETS.items():
                for arg, v in named.items():
                    e = run_tool(tool, {arg: v})
                    check(f"{path}: {tool}, {arg} naming another agent as a target goes on as given", e == "probe" and got == [({arg: v, "sender": "home-front"}, "home-front")], (e, got))
            as_path(path, False)
            for tool, arg, label, args in naming("home-agent"):
                e = run_tool(tool, args)
                check(f"{path}: {tool}, {label}: a call with no key names whom it likes, as before", e == "probe" and got == [(args, "")], (e, got))
        finally:
            mcp.middleware.remove(probe)
        # the real update, on an item another agent moves and both are named on: its steps stay as they were
        as_path(path, True); item(3, needs=["home-agent", "home-front"], mover="home-agent"); before = (T / "store/a/3.json").read_bytes()
        for form, put in FORMS.items():
            for work in ({"text": "looking", "state": "doing"}, {"text": "build the thing", "state": "done"}, {"text": "one more step", "state": "open"}):
                for who in ("home-agent", "other-bot", "sam"):
                    e = run_tool("update", {"item_id": "a3", "work": put({**work, "agent": who})})
                    now = (T / "store/a/3.json").read_bytes()
                    check(f"{path}: the real update, work {work['state']} for {who} as {form}: refused, the stored item is the same", "signed in as the agent home-front" in e and now == before, (e, json.loads(now)["metadata"].get("next")))
                    (T / "store/a/3.json").write_bytes(before)
        for k in ("owner", "owner_name"):
            e = run_tool("update", {"item_id": "a3", k: "home-agent", "due": "2100-01-01"})
            check(f"{path}: the real update, {k} naming another: refused, the stored item is the same", "signed in as the agent home-front" in e and (T / "store/a/3.json").read_bytes() == before, e)
            (T / "store/a/3.json").write_bytes(before)
        e = run_tool("update", {"item_id": "a3", "work": json.dumps({"text": "looking", "state": "doing", "agent": "HOME-FRONT"})})
        check(f"{path}: the real update, its own name in work as JSON text is its own step", e == "" and "home-front: looking" in json.loads((T / "store/a/3.json").read_text(encoding="utf-8"))["metadata"].get("next", ""), e)
_oauth._door_settings.settings = real_set

# ---- 14 renamed: the key is the session's it was issued to, not the name's
def sent(agent, session):
    """A key issued by the operator tool with the session id the launcher puts in the environment."""
    out = io.StringIO()
    with unittest.mock.patch.dict(os.environ, {"STACKSHOT_KEY_SESSION": session}), contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
        agent_keys_tool.main(["issue", agent])
    return out.getvalue().strip()


try:
    for MODE in ("observe", "enforce"):
        set_mode(MODE)
        fleet(("team-bot",)); old = ks.issue("team-bot", mark=ks.ORDINARY); sid = ks.stamp(ks.entry_for_key(old))
        check("a key names the session it was issued to", ks.entry_for_key(old).get("session") == FIRST and ak.sign_in(old) is not None and ak.still_signed_in("team-bot", sid))
        fleet(("team-bot-2", "team-bot"))
        check("its session renamed, the name free: the key signs in as before", ak.sign_in(old) is not None and ak.still_signed_in("team-bot", sid))
        fleet(("team-bot-2", "team-bot"), ("team-bot",)); n = n_of(ident.AGENT_REFUSED_EVENT)
        check("another session has the name: the old key signs nobody in", ak.sign_in(old) is None and ks.agent_for_key(old) in (None, ""), ks.agent_for_key(old))
        check("and an agent signed in with it before is out at the next call", not ak.still_signed_in("team-bot", sid))
        check("each logged as key-unknown", reasons(ident.AGENT_REFUSED_EVENT, n) == ["key-unknown", "key-unknown"], reasons(ident.AGENT_REFUSED_EVENT, n))
        new = ks.issue("team-bot", mark=ks.ORDINARY)
        check("a key issued to the session that has the name now signs it in", ks.entry_for_key(new).get("session") == SECOND and ak.sign_in(new) is not None and ak.sign_in(old) is None)
        fleet(); early = ks.issue("team-bot", mark=ks.ORDINARY)
        check("a key issued before the registry knows the session goes by the name", "session" not in ks.entry_for_key(early) and ak.sign_in(early) is not None)
        fleet(second=("team-bot",)); check("and still does once it is known", ak.sign_in(early) is not None)
        fleet(("team-bot-2", "team-bot")); by_alias = ks.issue("team-bot", mark=ks.ORDINARY)
        check("a key issued for an old name of a session is not tied to that session", "session" not in ks.entry_for_key(by_alias))
        fleet(("team-bot",)); ahead = sent("team-bot", SECOND)      # the launcher's new session is not published yet: the registry still shows the earlier one
        check("the key notes the session the launcher sends", ks.entry_for_key(ahead) is not None and ks.entry_for_key(ahead).get("session") == SECOND, (ks._load().get("team-bot") or {}).get("session"))
        check("and signs in before the registry shows that session", ak.sign_in(ahead) is not None)
        fleet(("team-bot-2", "team-bot"), ("team-bot",))
        check("and after it does", ak.sign_in(ahead) is not None)
        fleet(); first = sent("team-bot", FIRST.upper())
        fleet(("team-bot-2", "team-bot"), ("team-bot",))
        check("a key issued with a session id while the registry held none is dead once another session has the name", ak.sign_in(first) is None)
        fleet(("team-bot",)); junk = sent("team-bot", "not-a-session-id")
        check("a sent text that is no session id is ignored", ks.entry_for_key(junk).get("session") == FIRST)
        ks.revoke("team-bot")
    # a key that stopped stays stopped, whatever later happens to the name
    THIRD = "00000000-0000-4000-8000-00000000000c"
    def rows(*spec, retired=(), at=None):      # (permanent id, current name, *old names), in the order the sessions were made; `at`: when the retired ones were
        out = {i: {"id": i, "name": n, "aliases": list(old), "state": "retired" if i in retired else "live", "created": f"2026-01-0{k}T00:00:00Z", **({"retired_at": at} if at and i in retired else {})}
               for k, (i, n, *old) in enumerate(spec, 1)}
        REG.write_text(json.dumps({"schema": 1, "machine": "a", "sessions": out}), encoding="utf-8"); _sr.reset()
    def fresh():
        ks.revoke("team-bot"); rows((FIRST, "team-bot")); k = ks.issue("team-bot", mark=ks.ORDINARY); return k, ks.stamp(ks.entry_for_key(k))
    def dead(k, stamp): return ak.sign_in(k) is None and not ak.still_signed_in("team-bot", stamp) and ks.agent_for_key(k) is None
    def live(k, stamp): return ak.sign_in(k) is not None and ak.still_signed_in("team-bot", stamp)
    for MODE in ("observe", "enforce"):
        set_mode(MODE)
        key, sid = fresh(); rows((FIRST, "front-2", "team-bot"), (SECOND, "team-bot")); n = n_of(ident.AGENT_REFUSED_EVENT)
        check("taken: refused at sign-in", ak.sign_in(key) is None)
        check("taken: the refusal line names the agent", [(r["actor"], r["reason"]) for r in lines(ident.AGENT_REFUSED_EVENT)[n:]] == [("team-bot", "key-unknown")], lines(ident.AGENT_REFUSED_EVENT)[n:])
        rows((FIRST, "front-2", "team-bot"), (SECOND, "other-2", "team-bot"))
        check("taken then freed: still refused", dead(key, sid))
        rows((FIRST, "team-bot"), (SECOND, "other-2"))
        check("taken then given back, the registry's old names dropped: still refused", dead(key, sid))
        key, sid = fresh(); rows((FIRST, "front-2", "team-bot"), (SECOND, "other-2", "team-bot"))
        check("taken and freed with no use of the key in between: refused", dead(key, sid))
        key, sid = fresh(); rows((FIRST, "team-bot"), (SECOND, "team-bot"))
        check("a second live session takes the same name: the key issued before it is refused", dead(key, sid))
        new = ks.issue("team-bot", mark=ks.ORDINARY); new_sid = ks.stamp(ks.entry_for_key(new))
        check("a key issued while two sessions share the name is the newer session's, and the only one", (ks.entry_for_key(new) or {}).get("session") == SECOND and live(new, new_sid) and dead(key, sid), ks.entry_for_key(new))
        rows((FIRST, "front-2", "team-bot"), (SECOND, "other-2", "team-bot"))
        check("and it follows that session through a rename", live(new, new_sid))
        rows((FIRST, "front-2", "team-bot"), (SECOND, "other-2", "team-bot"), (THIRD, "team-bot"))
        check("until a later session takes the name", dead(new, new_sid))
        key, sid = fresh(); rows((FIRST, "team-bot-9", "team-bot"))
        check("the session renamed, no one else on the name: the key works", live(key, sid))
        rows((FIRST, "team-bot", "team-bot-9"))
        check("renamed back: the key works", live(key, sid))
        rows((SECOND, "other-2", "team-bot"), (FIRST, "team-bot")); ks.revoke("team-bot"); key = ks.issue("team-bot", mark=ks.ORDINARY); sid = ks.stamp(ks.entry_for_key(key))
        rows((SECOND, "other-2", "team-bot"), (FIRST, "team-bot-9", "team-bot"))
        check("a session that had the name before the key was issued stops nothing", live(key, sid))
        rows((SECOND, "team-bot", "other-2"), (FIRST, "team-bot-9", "team-bot"))
        check("until it takes the name again", dead(key, sid))
        # a retired session that still shows the name (the usual state once a name is used again) comes back
        def reused():
            ks.revoke("team-bot"); rows((FIRST, "team-bot"), (SECOND, "team-bot"), retired=(FIRST,)); k = ks.issue("team-bot", mark=ks.ORDINARY); return k, ks.stamp(ks.entry_for_key(k))
        key, sid = reused()
        check("a retired session still showing the name stops nothing", live(key, sid))
        rows((FIRST, "team-bot"), (SECOND, "other-2", "team-bot"))
        check("it is revived under the name after the key's session left it: refused", dead(key, sid))
        key, sid = reused(); rows((FIRST, "team-bot"), (SECOND, "team-bot"))
        check("it is revived beside the key's session: refused", dead(key, sid))
        # a second live session there at issue: once the key's own session leaves the name, the name is the other's
        ks.revoke("team-bot"); rows((FIRST, "team-bot"), (SECOND, "team-bot")); key = ks.issue("team-bot", mark=ks.ORDINARY); sid = ks.stamp(ks.entry_for_key(key))
        rows((FIRST, "team-bot"), (SECOND, "other-2", "team-bot"))
        check("the key's session leaves the name to the one that shared it: refused", dead(key, sid))
        # an entry written before `others` was kept (a key already issued): it goes on as it did
        def old_entry(spec, **kw):
            ks.revoke("team-bot"); rows(*spec, **kw); k = ks.issue("team-bot", mark=ks.ORDINARY); doc = json.loads((T / "state" / ks.FILE).read_text(encoding="utf-8"))
            doc["keys"]["team-bot"].pop("others", None); (T / "state" / ks.FILE).write_text(json.dumps(doc), encoding="utf-8")
            return k, ks.stamp(ks.entry_for_key(k))
        key, sid = old_entry(((FIRST, "team-bot"), (SECOND, "team-bot"), (THIRD, "third-2", "team-bot")), retired=(FIRST,))
        check("an entry with no list of others, on a name others had before: the key works", live(key, sid))
        rows((SECOND, "other-2", "team-bot"), (THIRD, "team-bot"))
        check("and once another session has the name it is refused", dead(key, sid))
        rows((SECOND, "team-bot"))
        check("and stays refused", dead(key, sid))
        # a key issued ahead of the registry: not judged until the registry holds its session, then by the same rule
        def ahead_of():
            ks.revoke("team-bot"); rows((FIRST, "team-bot")); k = ks.issue("team-bot", session=SECOND, mark=ks.ORDINARY); return k, ks.stamp(ks.entry_for_key(k))
        key, sid = ahead_of()
        check("ahead of the registry, beside the earlier holder: the key works", live(key, sid))
        rows((FIRST, "team-bot"), (SECOND, "team-bot"), retired=(FIRST,))
        check("and once its session is published: the key works", live(key, sid))
        key, sid = ahead_of(); rows((FIRST, "team-bot"), (THIRD, "team-bot"))
        check("another session takes the name before the key's session is published: the key still works", live(key, sid))
        rows((FIRST, "team-bot"), (THIRD, "other-2", "team-bot"), (SECOND, "team-bot"), retired=(FIRST,))
        check("once published, the takeover is seen: refused", dead(key, sid))
        rows((SECOND, "team-bot"))
        check("and stays refused", dead(key, sid))
        rows((FIRST, "team-bot"))
        check("and stays refused when the registry no longer holds its session", dead(key, sid))
        ks.revoke("team-bot"); rows(); key = ks.issue("team-bot", session=SECOND, mark=ks.ORDINARY); sid = ks.stamp(ks.entry_for_key(key))
        rows((FIRST, "team-bot"), (SECOND, "team-bot"), retired=(FIRST,), at="2026-01-01T00:00:00Z")
        check("an earlier holder, retired before the issue and published late, stops nothing", live(key, sid))
        ks.revoke("team-bot"); rows(); key = ks.issue("team-bot", session=SECOND, mark=ks.ORDINARY); sid = ks.stamp(ks.entry_for_key(key))
        rows((THIRD, "team-bot"), (SECOND, "team-bot"), retired=(THIRD,), at="2099-01-01T00:00:00Z")
        check("a session that had the name and was retired after the issue: refused", dead(key, sid))
        # the earlier session was still shown live at issue, so it counts as sharing the name
        here, gone = ((FIRST, "team-bot"), (SECOND, "team-bot")), ((FIRST, "other-2", "team-bot"), (SECOND, "team-bot"))
        key, sid = ahead_of(); rows(*gone)
        live(key, sid); rows(*here)
        check("it comes back beside the key's session: the key works", live(key, sid))
        key, sid = ahead_of(); rows((FIRST, "team-bot"), (SECOND, "other-2", "team-bot"))
        check("it has the name alone and the key is used: refused", dead(key, sid))
        rows(*gone)
        check("and stays refused", dead(key, sid))
        key, sid = ahead_of(); rows((FIRST, "team-bot"), (SECOND, "other-2", "team-bot")); rows(*gone)
        check("it takes and frees the name with no use in between: the key works", live(key, sid))
        rows(*here, (THIRD, "team-bot"))
        check("a third session takes the name: refused", dead(key, sid))
        rows(*gone)
        check("for good", dead(key, sid))
        # the key's session is published, but the registry is behind on its name or state: refused until it catches up, never for good
        def behind(of, *spec, **kw):
            ks.revoke("team-bot"); rows(*spec, **kw); k = ks.issue("team-bot", session=of, mark=ks.ORDINARY); return k, ks.stamp(ks.entry_for_key(k) or ks._load()["team-bot"])
        def stored(): return ks._load()["team-bot"]
        key, sid = behind(SECOND, (FIRST, "team-bot"), (SECOND, "other-2"))      # FIRST retired and SECOND renamed to the name, neither published
        check("renamed to the name, registry behind: refused meanwhile", dead(key, sid))
        check("and nothing permanent is written", "stopped" not in stored(), sorted(stored()))
        rows((FIRST, "team-bot"), (SECOND, "other-2"), retired=(FIRST,))
        check("only the retirement published: refused meanwhile", dead(key, sid) and "stopped" not in stored())
        rows((FIRST, "team-bot"), (SECOND, "team-bot", "other-2"), retired=(FIRST,))
        check("renamed to the name, registry caught up: the key works", live(key, sid))
        key, sid = behind(FIRST, (FIRST, "team-bot"), (SECOND, "team-bot"), retired=(FIRST,))      # SECOND retired and FIRST revived, not published
        check("revived under the name, registry behind: refused meanwhile", dead(key, sid) and "stopped" not in stored())
        rows((FIRST, "team-bot"), (SECOND, "team-bot"), retired=(SECOND,))
        check("revived under the name, registry caught up: the key works", live(key, sid))
        rows((FIRST, "other-2", "team-bot"), (SECOND, "team-bot"))
        check("once its session was seen under the name, a takeover is for good", dead(key, sid) and "stopped" in stored())
        rows((FIRST, "team-bot"), (SECOND, "other-2", "team-bot"))
        check("and stays refused when its session has the name again", dead(key, sid))
        # a session that really left: its row never shows the name, so the key never comes back
        key, sid = behind(SECOND, (FIRST, "team-bot"), (SECOND, "other-2"))
        check("never shown under the name, another session has it: refused", dead(key, sid))
        for what, gone in (("renamed away", ()), ("retired", (SECOND,))):
            rows((FIRST, "front-2", "team-bot"), (SECOND, "other-2"), retired=gone)
            check(f"the name freed, the key's session {what}: still refused", dead(key, sid))
        rows((SECOND, "other-2"))
        check("the other session gone from the registry: still refused", dead(key, sid))
        rows((FIRST, "front-2", "team-bot"), (THIRD, "third-2", "team-bot"), (SECOND, "team-bot", "other-2"))
        check("its session shown under the name after a later one had it: refused for good", dead(key, sid) and "stopped" in stored())
        ks.revoke("team-bot")
    # no state of three sessions is let through that the name lookup alone would refuse, and an entry with no list of others is judged by that lookup alone
    looks = [None] + [(n, al, state) for n, al in (("team-bot", []), ("x", ["team-bot"]), ("x", [])) for state in ("live", "retired")]
    ids, weaker, differs = (FIRST, SECOND, THIRD), [], []
    for combo in itertools.product(looks, repeat=3):
        out = {i: {"id": i, "name": c[0], "aliases": c[1], "state": c[2]} for i, c in zip(ids, combo) if c}
        REG.write_text(json.dumps({"schema": 1, "machine": "a", "sessions": out}), encoding="utf-8"); _sr.reset()
        lookup = _sr.is_perm_id(SECOND) and _sr.resolve("team-bot") not in (None, SECOND)      # judged once the registry holds the key's session
        old = {"agent": "team-bot", "session": SECOND, "sha256": ""}
        if ks._taken(old) != lookup: differs.append(combo)
        if lookup and not all(ks._taken({**old, "others": {i: v for i in (FIRST, THIRD)}}) for v in (True, False)): weaker.append(combo)
    check("every state the name lookup refuses is refused", not weaker, weaker[:2])
    check("an entry with no list of others is judged as the name lookup judges it", not differs, differs[:2])
finally:
    REG.unlink(); _sr.reset()
MODE = ""
set_mode("enforce")

# a check that raises refuses with a line, not silently
def boom(*a): raise RuntimeError("x")
real_match, real_holds, n = ks.match_key, ks.holds, n_of(ident.AGENT_REFUSED_EVENT)
ks.match_key = ks.holds = boom
try:
    check("a check that raises signs nobody in", ak.sign_in(KEY) is None and not ak.still_signed_in("home-front", "1"))
finally:
    ks.match_key, ks.holds = real_match, real_holds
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

class Whole(fsi.Service):
    """the whole of `_verify` and `ask`: each board answers by its address"""
    def __init__(self, name, answers, more=()):
        self.answers, self.cache = answers, __import__("collections").OrderedDict()
        self.s = types.SimpleNamespace(timeout_seconds=5.0, accept_portal_token=False, cache_seconds=5.0, verify_secret_file="", members_file="", board_name=name, board_verify_url="http://one/", more_boards=more)
    async def _get(self, url, headers): status, body = self.answers[url]; return status, "", json.dumps(body).encode()
YES, NO = (200, {"agent": "home-front", "board": "main", "sid": "1700000000123", "via": "agent-key"}), (401, {"error": "invalid_token"})
def words(svc):
    """(the status, the service's log lines) of one question"""
    said.clear(); fsi.log.addHandler(keep); fsi.log.setLevel(logging.DEBUG)
    try: return asyncio.run(svc._verify(r)).status_code, " / ".join(said)
    finally: fsi.log.removeHandler(keep); fsi.log.setLevel(level)
st, m = words(Whole("", {"http://one/": YES}))
check("signin: with no board name here, its log says the board accepted the key and why it was not taken", st == 401 and "the board accepted it" in m and "board-unnamed" in m and "refused by the board" not in m, (st, m))
st, m = words(Whole("second", {"http://one/": YES}))
check("signin: the same for an answer of another board", st == 401 and "the board accepted it" in m and "wrong-board" in m and "refused by the board" not in m, (st, m))
st, m = words(Whole("main", {"http://one/": NO}))
check("signin: a key the board refused is logged as refused by the board", st == 401 and "refused by the board" in m and "accepted" not in m, (st, m))
st, m = words(Whole("main", {"http://one/": NO, "http://two/": YES}, (("second", "http://two/"),)))
check("signin: a later board's answer that was not taken is what the log says", st == 401 and "wrong-board" in m and "refused by the board" not in m, (st, m))
st, m = words(Whole("", {"http://one/": YES, "http://two/": YES}, (("main", "http://two/"),)))
check("signin: an answer not taken does not end the search", st == 200, (st, m))

# ---- 16 account anchors: a signed-in agent of a personal board adds its person's own-account anchors, as that person's agents do on the machine token
from stackshot.web.tools import anchors as _wt_anchors
_env.no_publish()
ACCOUNT = ("gmail:q:from:pat", "drive:1AbCdEfGhIjKlMn", "slack:D0123ABCD", "github:acme/widgets@notifications")
ANCHOR_EVENT, USERS = "agent_key_account_anchor", frozenset()
real_set, real_req, real_tok, real_kind = _oauth._door_settings.settings, _dep.get_http_request, _dep.get_access_token, _cfg.CFG.get("board", {}).get("kind")

def set_kind(kind):
    board = _cfg.CFG.setdefault("board", {})
    if kind is None: board.pop("kind", None)
    else: board["kind"] = kind

def roster(home, users=frozenset()):
    ak.load_world = lambda: ak.World(board="main", board_of={"home-front": home}.get if home else {}.get, is_person=lambda w: False, user_agents=users)

def add_as(*urls):
    """The anchors tool through `_AgentKeys`, as the current request is signed in: ("" or the refusal, what got stored)"""
    (T / "store/anchors.json").write_text("{}")
    ctx = types.SimpleNamespace(message=types.SimpleNamespace(name="anchors", arguments={"project": "projects/alpha", "add": list(urls)}))
    async def run(context): return _wt_anchors.stackshot_anchors(**context.message.arguments)
    try: said, _ = "", asyncio.run(_mw._AgentKeys().on_call_tool(ctx, run))
    except ToolError as e: said = str(e)
    return said, [e["url"] for e in json.loads((T / "store/anchors.json").read_text()).get("projects/alpha", [])]

try:
    for MODE in ("observe", "enforce"):
        set_mode(MODE); KEY = ks.issue("home-front", mark=ks.ORDINARY); claims = claims_of(KEY); signed_door = ident.agent(BOARD, "home-front", SID())
        for path in ("direct", "door"):
            if path == "door":
                _oauth._door_settings.settings = lambda *a: dataclasses.replace(real_set(*a), identity=True)
                put_door(signed_door)
            else:
                _oauth._door_settings.settings = real_set
                put_claims(claims)
            set_kind("personal"); roster("main"); reset_log(); n = n_of(ANCHOR_EVENT)
            said, stored = add_as(*ACCOUNT)
            check(f"{path}: a signed-in agent of a personal board adds Gmail, Drive, Slack and GitHub notifications anchors", not said and stored == list(ACCOUNT), (said, stored))
            got = lines(ANCHOR_EVENT)[n:]
            check(f"{path}: one access-log line names the agent, the board and the count, and no anchor", [(g["outcome"], g["actor"], g["board"], g["tool"], g.get("detail")) for g in got] == [("ok", "home-front", "main", "anchors", {"project": "projects/alpha", "count": 4})] and "gmail" not in json.dumps(got), got)
            for kind in ("shared", None):
                set_kind(kind); n = n_of(ANCHOR_EVENT)
                said, stored = add_as(ACCOUNT[0])
                check(f"{path}: the same agent is refused on a board of kind {kind!r}", "shared board: never" in said and not stored and reasons(ANCHOR_EVENT, n) == ["board-shared"], (said, stored, reasons(ANCHOR_EVENT, n)))
            set_kind("personal")
            for why, home, users in (("the roster lists on another board", "second", USERS), ("is another board's user agent", "second", frozenset({"home-front"})), ("the roster does not list", None, USERS)):
                roster(home, users)
                said, stored = add_as(ACCOUNT[0])
                check(f"{path}: an agent that {why} is refused", said.startswith("Refused") and not stored, (said, stored))
            def broken(): raise OSError("no roster")
            ak.load_world = broken; n = n_of(ANCHOR_EVENT)
            with contextlib.redirect_stderr(io.StringIO()):
                said, stored = add_as(ACCOUNT[0])
            check(f"{path}: a roster that cannot be read grants nothing", said.startswith("Refused") and not stored and reasons(ANCHOR_EVENT, n) == ["not-this-board"], (said, stored))
        _oauth._door_settings.settings = real_set; set_kind("personal"); roster("main")
        for why, bad in (("a stale stamp", {**claims, "sid": "1"}), ("a key of another board", {**claims, "agent": "other-bot"}), ("an identity that is no member and no agent", {"email": "agent:home-front", "via": "google"})):
            put_claims(bad)
            said, stored = add_as(ACCOUNT[0])
            check(f"claims with {why} are refused", said.startswith("Refused") and not stored, (said, stored))
        put_claims(claims); ks.revoke("home-front")
        said, stored = add_as(ACCOUNT[0])
        check("a revoked key adds nothing", "not accepted" in said and not stored, (said, stored))
        n = n_of(ANCHOR_EVENT); put_claims({"email": "pat@example.org", "via": "google", "sub": "1"})
        said, stored = add_as(*ACCOUNT)
        check("the person's own sign-in (the Portal and the machine token) adds them as before, with no agent line", not said and stored == list(ACCOUNT) and n_of(ANCHOR_EVENT) == n, (said, stored))
        for typed in ("agent:home-front", "home-front"):
            (T / "store/anchors.json").write_text("{}")
            try: _wt_anchors._anchors("projects/alpha", add=[ACCOUNT[0]], who=typed); said = ""
            except ToolError as e: said = str(e)
            check(f"a caller that only writes the name {typed!r}, with no signed-in agent, is refused", said.startswith("Refused"), said)
finally:
    MODE = ""; set_mode("enforce"); set_kind(real_kind)
    _oauth._door_settings.settings, _dep.get_http_request, _dep.get_access_token = real_set, real_req, real_tok

# ---- 17 member: a key marked as a member's own agent reaches that member's personal brain of its board, and nothing else
def tool(argv):
    """(exit status, what is on stdout, what is on stderr) of the operator tool"""
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        rc = agent_keys_tool.main(argv)
    return rc, out.getvalue().strip(), err.getvalue()

def signed_identity(key):
    """the identity the sign-in service makes of `key`, from the board's own verify answer; "" when nobody is signed in"""
    ans = asyncio.run(route(req("Bearer " + key)))
    who = asyncio.run(FakeSvc(ans.status_code, json.loads(ans.body)).ask_board("http://b/", "s", key, "main"))
    return who[1] if who[0] == "agent" else ""

def key_marked(member):
    """a key of home-front marked as `member`, put in the store past the tool's check (the members file may have changed since an issue)"""
    try: return ks.issue("home-front", member=member, mark=ks.ORDINARY)
    except TypeError: return ks.issue("home-front", mark=ks.ORDINARY)

async def tried(c, name, args):
    """the tool's text, or the refusal it got, marked so a failing check shows it"""
    try: return await FD.call(c, name, args)
    except Exception as e: return "REFUSED " + str(e)

_dep.get_http_request, _dep.get_access_token, fsi._files.read_secret = REAL
set_mode("enforce")
PAT, SECOND_B, SAM, SHARED = FD.Brain("pat-brain"), FD.Brain("pat-second"), FD.Brain("sam-brain"), FD.Brain("main-shared")
BOARDS = {"main": FD.Board("main"), "second": FD.Board("second")}
MEMBERS = {"pat": ["main", "second", "pat-brain", "pat-second"], "sam": ["sam-brain"]}
WITHOUT_PAT = {"sam": ["sam-brain"]}
TWO = {**MEMBERS, "sam": ["sam-brain", "pat-brain"]}
JOINED = {"by": "sam", "at": "2000-01-01T00:00:00+09:00", "google_sub": "made-up-account"}      # `invited` of an entry the board wrote and an account has joined
def pat_as(invited=JOINED, boards=MEMBERS["pat"]): return {**MEMBERS, "pat": {"boards": boards, "invited": invited}}
CLASSES = {"a delete": ("delete_page", "remove_link"), "a secret read": ("reveal_secret", "storage_get"), "a setting": ("set_memory_settings",),
           "an admin tool": ("sources_add", "purge_deleted_pages"), "a tool nobody has classified": ("brand_new_tool",)}      # what a brain offers beyond reading and editing pages
OTHERS_OF_PAT = [t for tools in CLASSES.values() for t in tools]
def stand_in(name):
    def f(slug: str = "") -> str: return f"{name} ran"
    f.__name__ = name
    return f
for name in (*OTHERS_OF_PAT, "edit_page", "append_page"): PAT.mcp.add_tool(stand_in(name))
doors, real_boards_dir = [], agent_keys_tool.__dict__.get("_boards") and agent_keys_tool._boards.boards_dir
keep_said = Keep(); was = fbackend.log.level
registry = _cfg.CFG["members"]      # the board's own `[[members]]`: a key records a member only for an agent that is that member's here
def lists(**agents): _cfg.CFG["members"] = [*registry, *({"name": name, "agents": held} for name, held in agents.items())]
try:
    for x in (PAT, SECOND_B, SAM, SHARED, *BOARDS.values()): x.start()
    door = FD.Door(tmp, {"pat-brain": (PAT, "main"), "pat-second": (SECOND_B, "second"), "sam-brain": (SAM, "samboard")}, MEMBERS, name="own", boards=BOARDS,
                   personal=("pat-brain", "pat-second", "sam-brain")); doors.append(door)
    shared = FD.Door(tmp, {"main-shared": (SHARED, "main")}, {"pat": ["main", "main-shared"]}, name="shared", boards={"main": BOARDS["main"]}); doors.append(shared)
    fbackend.log.addHandler(keep_said); fbackend.log.setLevel(logging.INFO); said = []
    def put_members(who, d=door): d.members_path.write_text(json.dumps(who))

    # the tool: what it marks and what it refuses. Its look for a home instance's config stays inside the scratch folder
    HOME = T / "hosted"; (HOME / "boards").mkdir(parents=True)
    if real_boards_dir:
        agent_keys_tool._boards.boards_dir = lambda: HOME / "boards"
    _cfg.CFG["frontdoor"] = door.cfg["frontdoor"]
    lists(pat=["home-front"])
    rc, KEY, err = tool(["issue", "home-front", "--member", "pat"])
    check("member: the tool marks a key for the one member of the board's personal brain", rc == 0 and ak.is_key(KEY) and (ks.entry_for_key(KEY) or {}).get("member") == "pat" and "pat's own agent" in err, (rc, err))
    MARKED = KEY if rc == 0 else ks.issue("home-front", mark=ks.ORDINARY)
    def refused_issue(what, member, *words):
        before = ks._load().get("home-front")
        rc, out, err = tool(["issue", "home-front", "--member", member])
        check(f"member: the tool refuses to mark {what}, issues no key and leaves the old one", rc == 2 and not out and "no key issued" in err and all(w in err for w in words) and ks._load().get("home-front") == before, (rc, err))
        return err
    e = refused_issue("a member the brain does not list", "sam", "only member")
    check("member: the refusal names no other member", "pat" not in e.replace("pat-", ""), e)
    put_members(TWO); refused_issue("a member of a brain that lists two", "pat", "only member")
    put_members(WITHOUT_PAT); refused_issue("a member the file no longer lists", "pat", "only member"); put_members(MEMBERS)
    for what, bad in (("a name with a colon", "pat:x"), ("a name outside printable ASCII", chr(0x00e9) + "ve"), ("an empty name", "")):
        refused_issue(what, bad, "printable ASCII")
    lists(pat=[], lee=["home-front"]); refused_issue("a member whose agent it is not", "pat", "not an agent of pat's"); lists(pat=["home-front"])
    _cfg.CFG["frontdoor"] = shared.cfg["frontdoor"]
    refused_issue("a member when the board's brain is a shared one", "pat", "personal")
    _cfg.CFG.pop("frontdoor")
    refused_issue("a member where no front door is configured", "pat", "no front door")
    # a hosted board: its own config has no [frontdoor], the home instance's beside the boards folder has
    fd = door.cfg["frontdoor"]
    text = "[frontdoor]\nmembers_file = " + json.dumps(fd["members_file"]) + "\n" + "".join(
        "[[frontdoor.backends]]\n" + "".join(f"{k} = {json.dumps(v)}\n" for k, v in b.items()) for b in fd["backends"])
    (HOME / "stackshot.toml").write_text(text, encoding="utf-8")
    rc, k2, err = tool(["issue", "home-front", "--member", "pat"])
    check("member: a hosted board's tool reads the home instance's [frontdoor]", rc == 0 and ak.is_key(k2) and (ks.entry_for_key(k2) or {}).get("member") == "pat", (rc, err))
    MARKED = k2 if rc == 0 else MARKED

    # sign-in: the member travels from the key to the identity, and the agent is still no member on its board
    AGM = signed_identity(MARKED)
    check("member: the sign-in service's identity of a marked key names the member", AGM.startswith("!agent:main:home-front:") and AGM.endswith(":pat"), AGM)
    claims = claims_of(MARKED)
    check("member: the board's own claims of a marked key name the member and no address", claims.get("member") == "pat" and "email" not in claims, claims)
    put_claims(claims); check("member: on its board a marked key is still the agent, never the member", _oauth._who() == "agent:home-front" and _oauth._agent() == "home-front")
    _dep.get_access_token = REAL[1]

    # through the front door
    async def marked():
        put_members(MEMBERS)
        async with door.client(AGM) as c:
            names = {t.name for t in await c.list_tools()}
            check("member: a marked key is offered the brain tools beside its board's", {"brief", "get_page", "put_page", "search"} <= names, sorted(names))
            text = c.initialize_result.instructions
            check("member: its instructions name its member's brain and no other", "brain pat-brain" in text and "pat-second" not in text and "sam-brain" not in text, text)
            w = await tried(c, "put_page", {"slug": "notes/made-up", "content": "a made-up page"})
            r = await tried(c, "get_page", {"slug": "notes/made-up"})
            check("member: it writes and reads a page in its member's brain", w == "wrote notes/made-up" and r == "a made-up page" and PAT.pages == {"notes/made-up": "a made-up page"}, (w, r, PAT.pages))
            for board in ("second", "samboard", "pat-second", "sam-brain"):
                e = await FD.refusal(c, "put_page", {"slug": "notes/other", "content": "x", "board": board})
                check(f"member: the same key is refused the brain of `{board}`, and nothing is written there", e is not None and not SECOND_B.pages and not SAM.pages and not SECOND_B.calls and not SAM.calls, (e, SECOND_B.calls, SAM.calls))
            check("member: no other board is added", await FD.refusal(c, "brief", {"board": "second"}) is not None and not BOARDS["second"].calls, BOARDS["second"].calls)
            n = len(PAT.calls)
            for what, members in (("its member removed", WITHOUT_PAT), ("a second member listed", TWO)):
                put_members(members)
                e = await FD.refusal(c, "get_page", {"slug": "notes/made-up"})
                check(f"member: with {what}, the next call of the connected agent is refused", e is not None and len(PAT.calls) == n, (e, PAT.calls[n:]))
            put_members(MEMBERS)
            check("member: with the file right again it reads again", await tried(c, "get_page", {"slug": "notes/made-up"}) == "a made-up page")

    async def classes():
        put_members(MEMBERS)
        async with door.client(AGM) as c:
            names = {t.name for t in await c.list_tools()}
            check("member: an agent is offered the page tools of the brain and no other of its tools", {"get_page", "put_page", "search", "edit_page", "append_page"} <= names and not names & {*OTHERS_OF_PAT, "tag"}, sorted(names))
            n = len(PAT.calls)
            for what, tools in CLASSES.items():
                for t in tools:
                    e = await FD.refusal(c, t, {"slug": "notes/made-up"})
                    check(f"member: {what} (`{t}`) is refused to the agent and never reaches the brain", e is not None and "not offered" in e and len(PAT.calls) == n, (e, PAT.calls[n:]))
            for name, switch in (("put_page", "force"), ("put_page", "allow_empty"), ("put_page", "allow_shrink"), ("put_page", "drop_timeline"), ("put_page", "rename_from"),
                                 ("get_page", "include_deleted"), ("get_page", "include_quarantined")):
                e = await FD.refusal(c, name, {"slug": "notes/made-up", **({"content": ""} if name == "put_page" else {}), switch: True})
                check(f"member: `{name}` with `{switch}` set is refused to the agent and never reaches the brain", e is not None and "agent key" in e and switch in e and len(PAT.calls) == n and PAT.pages["notes/made-up"] == "a made-up page", (e, PAT.calls[n:]))
            check("member: a page tool still runs with no switch set", await tried(c, "edit_page", {"slug": "notes/made-up"}) == "edit_page ran")
        async with door.client("pat") as c:
            names = {t.name for t in await c.list_tools()}
            check("member: the member's own connection keeps every tool the brain lists", set(OTHERS_OF_PAT) <= names, sorted(names))

    async def membership():
        put_members(MEMBERS)
        async with door.client(AGM) as c:
            await c.list_tools()
            for what, members, served in (
                    ("a joined invitation", pat_as(), True),
                    ("an invitation nobody has joined", pat_as({**JOINED, "google_sub": ""}), False),
                    ("an invitation that cannot be read", pat_as("yes"), False),
                    ("a cut-off from before the key was issued", pat_as({**JOINED, "cut_off": "2000-01-01T00:00:00+09:00"}), True),
                    ("a removal after the key was issued, though joined again", pat_as({**JOINED, "cut_off": "2099-01-01T00:00:00+09:00"}), False),
                    ("a cut-off that cannot be read", pat_as({**JOINED, "cut_off": "soon"}), False),
                    ("a member removed from their last board", pat_as({**JOINED, "google_sub": "", "cut_off": "2099-01-01T00:00:00+09:00"}, []), False),
                    ("a member taken off the board while their brain is still listed", {**MEMBERS, "pat": ["second", "pat-brain"]}, False)):
                put_members(members)
                n = len(PAT.calls)
                if served:
                    got = await tried(c, "get_page", {"slug": "notes/made-up"})
                    check(f"member: with {what}, the agent reads its member's brain", got == "a made-up page", got)
                else:
                    e = await FD.refusal(c, "get_page", {"slug": "notes/made-up"})
                    check(f"member: with {what}, the next call of the connected agent is refused", e is not None and len(PAT.calls) == n, (e, PAT.calls[n:]))

    async def nothing(who, identity, d, brain):
        async with d.client(identity) as c:
            names = {t.name for t in await c.list_tools()}
            n = len(brain.calls)
            e = [await FD.refusal(c, "get_page", {"slug": "notes/made-up"}), await FD.refusal(c, "put_page", {"slug": "notes/never", "content": "x"})]
            check(f"member: {who} is offered its board and no brain, and a brain call is refused", "brief" in names and not names & {"get_page", "put_page", "search"} and all(e) and len(brain.calls) == n and "notes/never" not in brain.pages, (sorted(names), e))

    asyncio.run(marked())
    asyncio.run(classes())
    rows = [r for r in raw_lines() if r.get("reason") == "agent_argument"]
    check("member: a refused switch is a line of the access log, the agent its actor", rows and (rows[0]["actor"], rows[0]["outcome"], rows[0].get("tool")) == ("agent:home-front", "refused", "put_page"), rows[:1])
    asyncio.run(membership())

    put_members(MEMBERS)
    who = signed_identity(ks.issue("home-front", member="pat", mark=ks.VM_HELD))
    async def vm_held_agent():
        check("member: a VM-held key's identity names the member and says it is held", ident.agent_member(who) == "pat" and ident.agent_vm_held(who), who)
        async with door.client(who) as c:
            names = {t.name for t in await c.list_tools()}
            check("member: a VM-held key is offered its board and no brain", "brief" in names and not names & {"get_page", "put_page", "search"}, sorted(names))
    asyncio.run(vm_held_agent())
    MARKED = ks.issue("home-front", member="pat", mark=ks.ORDINARY); AGM = signed_identity(MARKED)

    # what the member is held to (`[frontdoor.members]`) holds their marked agent too, on top of the agent's own limits
    def held(name, **rule):
        d = FD.Door(tmp, {"pat-brain": (PAT, "main")}, MEMBERS, name=name, boards={"main": BOARDS["main"]}, personal=("pat-brain",), rules={"pat": rule}); doors.append(d)
        return d
    async def ruled(d, what, gone, kept):
        """`gone` is neither listed nor run for the marked agent and reaches no backend; `kept` still runs"""
        async with d.client(AGM) as c:
            names = {t.name for t in await c.list_tools()}
            check(f"member: {what}: the agent's list holds {sorted(kept)} and none of {sorted(gone)}", set(kept) <= names and not names & set(gone), sorted(names))
            for name, args in ({**gone}).items():
                n = (len(PAT.calls), len(BOARDS["main"].calls))
                e = await FD.refusal(c, name, args)
                check(f"member: {what}: a call of `{name}` is refused and reaches nothing", e is not None and "not offered" in e and (len(PAT.calls), len(BOARDS["main"].calls)) == n, e)
            for name, args in kept.items():
                got = await tried(c, name, args)
                check(f"member: {what}: `{name}` still runs", not got.startswith("REFUSED"), got)
    page = {"slug": "notes/made-up"}
    put_members(MEMBERS)
    d = held("withheld", withheld_tools=["put_page", "brief"])
    asyncio.run(ruled(d, "a tool withheld from the member", {"put_page": {**page, "content": "x"}, "brief": {}}, {"get_page": page}))
    d = held("boardonly", only_backends=["main"])
    asyncio.run(ruled(d, "a member held to their board", {"get_page": page, "put_page": {**page, "content": "x"}}, {"brief": {}}))
    d = held("brainonly", only_backends=["pat-brain"])
    asyncio.run(ruled(d, "a member held to their brain", {"brief": {}}, {"get_page": page}))
    d = held("both", only_backends=["main", "pat-brain"])
    asyncio.run(ruled(d, "a member held to both", {"delete_page": page}, {"brief": {}, "get_page": page}))
    check("member: a held agent is signed to a board as the agent it is", d.door.signed_as(AGM) == AGM, d.door.signed_as(AGM))
    check("member: the page is as it was", PAT.pages == {"notes/made-up": "a made-up page"}, PAT.pages)

    put_members(pat_as({**JOINED, "google_sub": ""}))
    asyncio.run(nothing("a key whose member is invited and has not joined", AGM, door, PAT))
    put_members(MEMBERS)
    got =[m for m in said if m.startswith("personal brain call:") and "tool=put_page" in m]
    check("member: the agent's brain calls are logged as a person's are, with the agent as the caller", "personal brain call: caller=agent:home-front brain=pat-brain tool=put_page" in got and not any("!agent" in m for m in said), got)
    rows = [r for r in raw_lines() if r.get("tool") == "put_page" and r.get("outcome") == "ok"]
    check("member: the access log names the agent as the actor, never its identity", rows and rows[-1]["actor"] == "agent:home-front" and "!agent" not in json.dumps(raw_lines()), rows[-1:])

    # an agent that stops being the member's: its old key signs in as an unmarked one, at the next sign-in
    for what, listed in (("moved to another member", {"pat": [], "lee": ["home-front"]}), ("listed as nobody's", {"pat": []})):
        lists(**listed)
        gone = signed_identity(MARKED)
        check(f"member: an agent {what} signs in by its old key with no member", gone == ident.agent("main", "home-front", ks.stamp(ks.entry_for_key(MARKED))) and "member" not in claims_of(MARKED), (gone, claims_of(MARKED)))
        asyncio.run(nothing(f"an agent {what}", gone, door, PAT))
    lists(pat=["home-front"])
    check("member: listed as the member's again, the key names them again", signed_identity(MARKED).endswith(":pat"), signed_identity(MARKED))

    lists(pat=[], lee=["home-front"]); before = ks._load().get("home-front")
    rc, out, err = tool(["issue", "home-front"])
    check("member: a marked agent that is no longer that member's gets no new key, and the old one stays", rc == 1 and not out and "records the member pat" in err and "revoke" in err and ks._load().get("home-front") == before, (rc, err))
    lists(pat=["home-front"])
    rc, KEPT, err = tool(["issue", "home-front"])
    check("member: a key issued again with no --member keeps the mark, and the tool says so", rc == 0 and (ks.entry_for_key(KEPT) or {}).get("member") == "pat" and "keeps" in err and "revoke" in err, (rc, err))
    check("member: the key issued again is the member's agent still", signed_identity(KEPT).endswith(":pat"))
    asked = []
    marks = [(ak.sign_in(KEPT, **kw) or types.SimpleNamespace(member=None)).member for kw in
             ({}, {"owns": lambda m, a: not asked.append((m, a))}, {"owns": lambda m, a: False})]
    check("member: a sign-in is marked only when the caller's `owns` says the agent is that member's", marks == ["", "pat", ""] and asked == [("pat", "home-front")], (marks, asked))
    odd = ks.issue("home-front", member="p" + chr(0x00e9) + "t", mark=ks.ORDINARY)      # vm/keys.py records a member as the members file writes it, whatever the letters
    signed = ak.sign_in(odd)
    check("member: a member no identity can carry is kept on the key and marks no identity", bool((ks.entry_for_key(odd) or {}).get("member")) and signed is not None and signed.member == "", (ks.entry_for_key(odd), signed))
    tool(["revoke", "home-front"])
    rc, PLAIN, err = tool(["issue", "home-front"])
    check("member: after `revoke` a new key is unmarked", rc == 0 and "member" not in (ks.entry_for_key(PLAIN) or {"member": 1}) and "keeps" not in err, (rc, err))
    AGU = signed_identity(PLAIN)
    check("member: an unmarked key's identity is as before", AGU == ident.agent("main", "home-front", ks.stamp(ks.entry_for_key(PLAIN))) and "member" not in claims_of(PLAIN), AGU)
    asyncio.run(nothing("an unmarked key", AGU, door, PAT))
    lists(pat=[], sam=["home-front"])      # sam's agent now, so the door itself has to turn the mark away
    check("member: an agent of another member signs in marked as theirs", signed_identity(key_marked("sam")).endswith(":sam"))
    asyncio.run(nothing("a key marked for another member", signed_identity(key_marked("sam")), door, PAT))
    check("member: a key marked for another member is not served that member's brain of another board", not SAM.calls, SAM.calls)
    put_members({**MEMBERS, "sam": ["main", "sam-brain"]})
    asyncio.run(nothing("a key marked for another member of the same board", signed_identity(key_marked("sam")), door, PAT))
    put_members(MEMBERS); lists(pat=["home-front"])
    asyncio.run(nothing("a marked key on a board whose brain is shared", signed_identity(key_marked("pat")), shared, SHARED))

    # the page it wrote is noted to the board under the agent's name, never as the member or the whole identity
    noted = []
    with unittest.mock.patch.object(_page_notes._pub, "_pages_on", lambda: True), unittest.mock.patch.object(_page_notes, "_run", lambda slug, person, email, *a: noted.append((person, email)) or {"committed": True}):
        _page_notes.note_page_write("notes/made-up", AGM)
    check("member: a page the agent wrote is committed as the agent", noted == [("agent:home-front", "")], noted)
finally:
    fbackend.log.removeHandler(keep_said); fbackend.log.setLevel(was)
    _cfg.CFG.pop("frontdoor", None)
    _cfg.CFG["members"] = registry
    if real_boards_dir:
        agent_keys_tool._boards.boards_dir = real_boards_dir
    for d in doors: d.stop()
    for x in (PAT, SECOND_B, SAM, SHARED, *BOARDS.values()): x.stop()

# ---- 11 logs
reset_log(); n_ok, n_no = n_of(ident.AGENT_SIGNIN_EVENT), n_of(ident.AGENT_REFUSED_EVENT)
KEY = ks.issue("home-front", mark=ks.ORDINARY)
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

# ---- 15 table: every argument of every tool that can write is in one class, so a new one is decided on before it ships
from stackshot.model import draft_head as _dh, ref_links as _rl, said as _said, step_proof as _sp, work as _work
from stackshot.service import wait_gates as _wg
from stackshot.waits import wait_list_write as _wl
def forms(schema):
    """a parameter's schema and each alternative in it"""
    yield schema
    for k in ("anyOf", "oneOf", "allOf"):
        for x in schema.get(k) or (): yield from forms(x)
def is_object(schema): return schema.get("type") == "object" or "properties" in schema or "$ref" in schema
def inside(name, schema):
    """what the keys of a structured parameter are listed under (`work.`, `said[].`); empty for a plain one"""
    out = {name + "." for s in forms(schema) if is_object(s)}
    return out | {name + "[]." for s in forms(schema) if s.get("type") == "array" and any(is_object(x) for x in forms(s.get("items") or {}))}
def gaps(tool, params, table):
    """what is wrong between a tool's parameters and its row of the table"""
    rows = table.get(tool)
    if rows is None: return [f"{tool} is not in tool_access.ARGS"]
    paths = [p for names in rows.values() for p in names.split()]
    out = [f"{tool}: {c!r} is no class" for c in rows if c not in (_acc.WRITER, _acc.TARGET, _acc.CONTENT)] + [f"{tool}.{p} is in two places" for p in sorted({p for p in paths if paths.count(p) > 1})]
    known = set()
    for name, schema in params.items():
        under = inside(name, schema)
        mine = {p for p in paths if (any(p.startswith(u) for u in under) if under else p == name)}
        known |= mine
        if not mine or any(not any(p.startswith(u) for p in mine) for u in under): out.append(f"{tool}.{name} is in no class of tool_access.ARGS: say whether it names the writer, a target or content")
    return out + [f"{tool}.{p} is no parameter of the tool" for p in paths if p not in known]
params = {n: tools[n].parameters.get("properties") or {} for n in WRITERS}
bad = [g for n in WRITERS for g in gaps(n, params[n], _acc.ARGS)]
check("every parameter of every tool that can write is in one class of the table", not bad, bad)
check("the table holds no tool that is gone (invite and slack_post are there only on a board that sets them up)", set(_acc.ARGS) - set(WRITERS) <= {"invite", "slack_post"}, set(_acc.ARGS) - set(WRITERS))
import inspect
check("invite's parameters are in the table too", not gaps("invite", {k: {} for k in inspect.signature(_invite.stackshot_invite).parameters}, _acc.ARGS), gaps("invite", {k: {} for k in inspect.signature(_invite.stackshot_invite).parameters}, _acc.ARGS))
check("slack_post's parameters are in the table too", not gaps("slack_post", {k: {} for k in inspect.signature(_slack_post.stackshot_slack_post).parameters}, _acc.ARGS), sorted(inspect.signature(_slack_post.stackshot_slack_post).parameters))
new = {**params["update"], "written_for": {"type": "string"}, "credit": {"anyOf": [{"type": "array", "items": {"type": "object"}}, {"type": "string"}]}}
check("the walk finds a parameter nobody classified, a structured one too, and a tool that is not listed", [g.split(" ")[0] for g in gaps("update", new, _acc.ARGS)] == ["update.written_for", "update.credit"] and len(gaps("new_tool", {}, _acc.ARGS)) == 1, gaps("update", new, _acc.ARGS))
check("the walk finds a listed argument the tool no longer has", gaps("confirm", {"sender": {}}, _acc.ARGS) == ["confirm.item_id is no parameter of the tool"], gaps("confirm", {"sender": {}}, _acc.ARGS))
class Spy(dict):
    """an entry that notes each key its parser asks for"""
    def __init__(self, d): super().__init__(d); self.asked = set()
    def get(self, k, *d): self.asked.add(k); return super().get(k, *d)
    def __getitem__(self, k): self.asked.add(k); return super().__getitem__(k)
def asked(parse, entry, wrap=lambda e: [e]):
    e = Spy(entry); parse(wrap(e)); return e.asked
KEYS = {"work.": set(_work.KEYS), "said[].": set(_said.KEYS), "waits[].": set(_wl.KEYS), "reword.": {"*"},
        "draft_head.": asked(_dh.parse, {"from": "a@example.org", "to": "b@example.org", "cc": "c@example.org", "subject": "s", "attachments": ["f.pdf"], "in_gmail_draft": False}, lambda e: e),
        "links[].": asked(_rl.parse, {"label": "The page", "url": "https://example.org/a"}), "step_proof[].": asked(_sp.parse_spec, {"step": 1, "proof": "pr_merged x"}),
        "options[].": asked(lambda v: refused(lambda: _wg._gate_options(v)), {"label": "Yes", "line": "It ships on Monday.", "recommended": True}, lambda e: [e, {"label": "No", "line": "It waits a week.", "recommended": False}])}
for n in WRITERS:
    paths = [p for names in _acc.ARGS.get(n, {}).values() for p in names.split()]
    for u in sorted(set().union(*(inside(k, v) for k, v in params[n].items()), set())):
        listed = {p[len(u):] for p in paths if p.startswith(u)}
        check(f"{n}: the keys listed under {u} are the ones its parser reads", listed == KEYS.get(u), (sorted(listed), sorted(KEYS.get(u) or ())))
check("section 13 names a writer in every way the table knows", {(t, a) for t, a, _, _ in naming("x")} == {(t, a) for t in _acc.ARGS for a in _acc.writer_args(t)}, {(t, a) for t in _acc.ARGS for a in _acc.writer_args(t)} ^ {(t, a) for t, a, _, _ in naming("x")})
check("a tool that is not listed is held to its sender", _acc.writer_args("new_tool") == ("sender",))

# member_scope imports agent_keys, so agent_keys imports it in no form, at the top or at a call
import ast
def imported(source):
    out = set()
    for n in ast.walk(ast.parse(source)):
        if isinstance(n, ast.Import): out |= {a.name for a in n.names}
        elif isinstance(n, ast.ImportFrom):
            base = ".".join(["stackshot", "service"][:3 - n.level] + ([n.module] if n.module else [])) if n.level else n.module
            out |= {base} | {f"{base}.{a.name}" for a in n.names}
    return out
import_forms = ("from stackshot.service import member_scope", "import stackshot.service.member_scope", "def f():\n    from . import member_scope", "from .member_scope import owns_agent", "from ..service import member_scope")
check("the walk finds every form of the import", all("stackshot.service.member_scope" in imported(f) for f in import_forms), [sorted(imported(f)) for f in import_forms])
check("agent_keys does not import member_scope", "stackshot.service.member_scope" not in imported(pathlib.Path(ak.__file__).read_text(encoding="utf-8")))

print(("ok" if not fails else "FAILED") + f": agent key sign-in scenario, {len(ran)} checks" + (f", {len(fails)} failed" if fails else "")); sys.stdout.flush()
os._exit(1 if fails else 0)
