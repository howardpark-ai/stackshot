"""Scenario test for one request, one answer (web/one_answer.py) — the real server's HTTP app on a local uvicorn, a throwaway state directory; no live store, no network.

A client ends its session (DELETE) after the 202 to a notification of that session has started and before it is finished (the write waits, as uvicorn's does for a slow reader). The MCP transport answers the
notification 202, then finds the session's stream closed and answers a second time, which uvicorn refuses with a RuntimeError. Covers: the client gets the one 202, the server logs no error from the
application, the dropped answer is one line on stderr, and the request log's line for the request says 202.

    tests/run-suite one_answer        → exit 0 / 1"""
import asyncio, contextlib, io, json, logging, os, sys, pathlib
SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
sys.path.insert(0, SCR)
import _scratch, _instance, _env
tmp = _scratch.mkdtemp(prefix="oneanswer-"); T = pathlib.Path(tmp)
_env.write(tmp, _instance.apply(_instance.base_toml()), prefixes=True, transcripts=("no-such-root", "transcripts"), require_marks=False)
os.environ.update(STACKSHOT_FLEET_DIR=f"{tmp}/fleet"); os.environ.pop("STACKSHOT_URL", None); os.environ.pop("STACKSHOT_READ_ONLY", None)
for d in ("store/a", "store/g", "fleet/a", "state/hub", "wiki/projects", "transcripts/-home-x", "secrets"): (T / d).mkdir(parents=True)
fails = []; ran = []
def check(name, cond, got=None):
    ran.append(name)
    if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:900]}" if got is not None else ""))
sys.path.insert(0, STACK)
import httpx, uvicorn
from stackshot.web import server

errors = []
class Keep(logging.Handler):
    def emit(self, record):
        errors.append(f"{record.getMessage()} {record.exc_info[1]!r}" if record.exc_info else record.getMessage())
logged = []

async def main():
    app = server.mcp.http_app(path="/mcp")
    going, ended = asyncio.Event(), asyncio.Event()

    async def slow_write(scope, receive, send):
        """The app, its write of the 202's body held until the session is ended."""
        accepted = False
        async def held(message):
            nonlocal accepted
            if message["type"] == "http.response.start":
                accepted = message["status"] == 202
            elif accepted and message["type"] == "http.response.body":
                accepted = False
                going.set()
                await asyncio.wait_for(ended.wait(), 20)
            await send(message)
        await app(scope, receive, held if scope["type"] == "http" else send)

    srv = uvicorn.Server(uvicorn.Config(slow_write, host="127.0.0.1", port=0, lifespan="on", log_level="critical", access_log=False))
    serving = asyncio.ensure_future(srv.serve())
    log = logging.getLogger("uvicorn.error"); keep = Keep(logging.ERROR)
    try:
        while not srv.started:
            if serving.done(): serving.result(); raise RuntimeError("the server did not start")
            await asyncio.sleep(0.02)
        log.setLevel(logging.ERROR); log.addHandler(keep)
        url = f"http://127.0.0.1:{srv.servers[0].sockets[0].getsockname()[1]}/mcp"
        accept = {"Accept": "application/json, text/event-stream"}
        async with httpx.AsyncClient(timeout=30) as c:
            r = await c.post(url, headers=accept, json={"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "t", "version": "1"}}})
            sid = r.headers.get("mcp-session-id")
            check("a session is opened", r.status_code == 200 and sid, (r.status_code, r.text))
            note = asyncio.ensure_future(c.post(url, headers={**accept, "mcp-session-id": sid}, json={"jsonrpc": "2.0", "method": "notifications/initialized"}))
            await asyncio.wait_for(going.wait(), 20)
            d = await c.delete(url, headers={"mcp-session-id": sid})
            check("the session is ended meanwhile", d.status_code == 200, (d.status_code, d.text))
            ended.set()
            n = await note
            check("the notification is answered 202", n.status_code == 202, (n.status_code, n.text))
            await asyncio.sleep(0.5)      # what the server does after its answer
    finally:
        log.removeHandler(keep)
        srv.should_exit = True
        await serving

said = io.StringIO()
with contextlib.redirect_stderr(said):
    asyncio.run(main())
dropped = [x for x in said.getvalue().splitlines() if x.startswith("one_answer:")]
check("the dropped answer is logged once", dropped == ["one_answer: a second answer (500) to a POST answered 202 was dropped"], dropped or said.getvalue()[-900:])
check("no error from the application", not errors, errors)
lines = [json.loads(x) for p in sorted(T.rglob("requests-*.jsonl")) for x in p.read_text().splitlines()]
posts = [(x["status"], x.get("err")) for x in lines if x.get("method") == "POST"]
check("the request log says what the client got", posts[-1:] == [(202, None)], posts)
print(f"{len(ran) - len(fails)}/{len(ran)} checks passed")
sys.exit(1 if fails else 0)
