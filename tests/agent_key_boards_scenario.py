"""Scenario test for an agent key behind a sign-in service that asks several boards (frontdoor/signin.py `ask`, web/auth/oauth.py, service/agent_keys.py `sign_in`): the access log's refused lines.
Three real board apps (FastMCP's bearer middleware and `GET /frontdoor/verify`), each with its own key store, one access log; fixture files in a scratch folder, no network.

  1  held     a key that any one of the boards holds signs in, and no board writes an `agent_key_refused` line
  2  unknown  a key no board holds (never issued, or revoked) and a malformed one are refused, each with a line
  3  others   only the sign-in service's signed check can hold a line back: the header on any other request changes nothing
  4  outage   a board that does not answer: a held key of another board still signs in with no line, a key nobody reached holds is 503

    tests/run-suite agent_key_boards         -> exit 0 / 1"""
import asyncio, json, os, pathlib, sys, types

SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
sys.path.insert(0, SCR); sys.path.insert(0, STACK)
import _scratch, _instance, _env

tmp = _scratch.mkdtemp(prefix="agentkeyboards-"); T = pathlib.Path(tmp)
for k in ("STACKSHOT_FLEET_DIR", "STACKSHOT_URL", "STACKSHOT_AUTH", "BOARD_MCP_AUTH"): os.environ.pop(k, None)
toml = _instance.set_emails(_instance.apply(_instance.base_toml()), ["pat@example.org"])
_env.write(tmp, toml, rulebook=False, timezone=None, rules=False, sessions="sala")
os.environ["STACKSHOT_FLEET_DIR"] = f"{tmp}/fleet"
for d in ("store/a", "fleet", "state", "brain/projects", "secrets"): (T / d).mkdir(parents=True, exist_ok=True)
os.environ.update(STACKSHOT_AUTH="google", STACKSHOT_GOOGLE_CLIENT_ID="client.example.test", STACKSHOT_GOOGLE_CLIENT_SECRET="not-a-real-secret-for-the-test", FASTMCP_HOME=str(T / "fastmcp"))
import httpx2 as httpx
from fastmcp import FastMCP
from stackshot.core import config as _cfg, access_log as _access, frontdoor_identity as ident, frontdoor_signin_config as _sc
from stackshot.projects import project_registry as _registry
from stackshot.service import agent_key_store as ks
from stackshot.web.auth import oauth as _oauth
from stackshot.web.routes import door_verify as dv
from stackshot.frontdoor import signin as fsi

ran, fails = [], []
def check(name, cond, got=None):
    ran.append(name)
    if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:1200]}" if got is not None else ""))

SECRET = "v" * 48
(T / "secrets/verify").write_text(SECRET); (T / "secrets/verify").chmod(0o600)
(T / "members.json").write_text(json.dumps({"pat@example.org": ["main"]}))
_cfg.CFG["behind_frontdoor"] = {"verify_secret_file": str(T / "secrets/verify")}
_cfg.CFG["agent_keys"] = {"mode": "enforce"}
_cfg.CFG["board_create"] = {"boards_dir": str(T / "boards")}      # no board of this machine

NAMES = ("main", "second", "third")
current = ["main"]
ks.path = lambda: T / "state" / current[0] / ks.FILE      # each board its own store
ks.board_name = lambda: current[0]
KEYS = {}
for b in NAMES:
    (T / "state" / b).mkdir(); current[0] = b; KEYS[b] = ks.issue(f"{b}-front", mark=ks.ORDINARY)
current[0] = "second"; REVOKED = ks.issue("gone-bot", mark=ks.ORDINARY); ks.revoke("gone-bot")
UNKNOWN = "ssk_" + "x" * 43

def app_of():
    mcp = FastMCP("board", auth=_oauth._auth())
    dv.register(mcp)
    return mcp.http_app()

class Boards(httpx.AsyncBaseTransport):
    """each board by its host name; one in `down` does not answer"""
    def __init__(self): self.apps, self.down = {b: httpx.ASGITransport(app=app_of()) for b in NAMES}, set()
    async def handle_async_request(self, request):
        b = request.url.host.split(".")[0]
        if b in self.down: raise httpx.ConnectError("down", request=request)
        current[0] = b
        return await self.apps[b].handle_async_request(request)

def url(b): return f"http://{b}.invalid/frontdoor/verify"
def settings(more): return _sc.Settings(present=True, board_verify_url=url("main"), board_name="main", more_boards=tuple((b, url(b)) for b in more), verify_secret_file=str(T / "secrets/verify"), members_file=str(T / "members.json"))

def lines():
    out = []
    for f in sorted(T.rglob("access/*.jsonl")):
        out += [json.loads(x) for x in f.read_text(encoding="utf-8").splitlines() if x.strip()]
    return [r for r in out if r["event"] == ident.AGENT_REFUSED_EVENT]

async def main():
    boards = Boards()
    async with httpx.AsyncClient(transport=boards) as client:
        svc = fsi.Service(settings(("second", "third")), client)
        async def ask(key, service=svc):
            """(the status, the identity, the reasons of the refused lines this one question wrote)"""
            for d in (_access._seen, _access._bucket, _access._hourly): d.clear()
            n = len(lines())
            r = await service._verify(types.SimpleNamespace(headers={"authorization": "Bearer " + key}))
            return r.status_code, r.headers.get(fsi.IDENTITY_HEADER.lower(), ""), [x["reason"] for x in lines()[n:]]

        for b in NAMES:
            st, who, why = await ask(KEYS[b])
            got = ident.agent_of(who)
            check(f"a key of {b} signs in as its agent", st == 200 and got is not None and got[:2] == (b, f"{b}-front"), (st, who))
            check(f"a key of {b} leaves no refused line", why == [], why)
        for label, key, reason in (("never issued", UNKNOWN, "key-unknown"), ("revoked", REVOKED, "key-unknown"), ("malformed", "ssk_short", "malformed")):
            st, who, why = await ask(key)
            check(f"a {label} key is refused, with a line", st == 401 and not who and reason in why and set(why) == {reason}, (st, who, why))
        alone = fsi.Service(settings(()), client)
        st, _, why = await ask(UNKNOWN, alone)
        check("with one board, an unknown key is refused with a line", st == 401 and "key-unknown" in why, (st, why))

        forged = {"authorization": "Bearer " + UNKNOWN, "x-stackshot-verify-others": "1"}
        signed = ident.sign(SECRET.encode(), "token-check")
        for label, address, extra in (("no signed header", url("main"), {}), ("a wrong signature", url("main"), {"x-stackshot-verify": ident.sign(b"w" * 48, "token-check")}),
                                      ("another path", "http://main.invalid/mcp", {"x-stackshot-verify": signed})):
            n = len(lines())
            r = await client.get(address, headers={**forged, **extra})
            check(f"the header with {label} holds no line back", r.status_code in (401, 403) and "key-unknown" in [x["reason"] for x in lines()[n:]], (r.status_code, lines()[n:]))

        # a key that stopped working (another session took its name) is held by one board: that board's line names the agent, wherever it stands in the order
        for b in ("main", "second"):
            current[0] = b; store = ks.path(); doc = json.loads(store.read_text(encoding="utf-8"))      # `ask` moves `current`
            doc["keys"][f"{b}-front"]["stopped"] = 1; store.write_text(json.dumps(doc), encoding="utf-8")
            n = len(lines()); st, who, why = await ask(KEYS[b])
            check(f"a stopped key of {b} is refused, with a line that names the agent", st == 401 and not who and set(why) == {"key-unknown"} and f"{b}-front" in [x["actor"] for x in lines()[n:]], (st, why, lines()[n:]))
            doc["keys"][f"{b}-front"].pop("stopped"); store.write_text(json.dumps(doc), encoding="utf-8")

        # revoked while the process holds a built roster: the key store is read at each request, so nothing held lets the key through
        current[0] = "main"; key = ks.issue("leaving-bot", mark=ks.ORDINARY)
        st, who, _ = await ask(key)
        check("a key just issued signs in", st == 200 and bool(who), (st, who))
        _registry.roster_held()
        check("...and the roster is held", _registry._HELD is not None)
        current[0] = "main"; ks.revoke("leaving-bot")
        st, who, why = await ask(key)
        check("a revoked key is refused at the very next request, the roster still held", st == 401 and not who and set(why) == {"key-unknown"} and _registry._HELD is not None, (st, who, why))

        boards.down = {"second"}
        st, _, why = await ask(KEYS["third"])
        check("with another board down, a held key signs in with no line", st == 200 and why == [], (st, why))
        st, _, why = await ask(KEYS["second"])
        check("a key whose board is down is 503, not refused", st == 503 and why == [], (st, why))
        boards.down = set()

asyncio.run(main())
print(("ok" if not fails else "FAILED") + f": agent key boards scenario, {len(ran)} checks" + (f", {len(fails)} failed" if fails else "")); sys.stdout.flush()
os._exit(1 if fails else 0)
