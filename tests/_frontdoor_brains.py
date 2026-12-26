"""tests/_frontdoor_brains.py: stand-in brains and a front door over them, for the several-brains scenario and the perf probe (not a suite).

A stand-in brain is a FastMCP server on 127.0.0.1 with a bearer token of its own, a page store (a dict the test reads directly), the tools `get_page`, `put_page`
and `search` as a brain has them, and `tag` (a tool with a `board` property of its own, which the front door cannot route by). Every call's arguments are
recorded, so a test can see what reached the brain. `Door` runs the real front door (stackshot/frontdoor) over brains and plays the reverse proxy.
"""
import json, os, pathlib, socket, threading, time

import uvicorn
from fastmcp import Client, FastMCP
from fastmcp.client.transports import StreamableHttpTransport
from fastmcp.server.middleware import Middleware
from starlette.responses import JSONResponse

from stackshot.core import frontdoor_config as fc
from stackshot.frontdoor import app as fdapp, provider as fdprov

IDENT_HEADER = "X-Forwarded-User"


class Server:
    """An ASGI app on 127.0.0.1:<ephemeral port> in its own thread; stop() ends it and frees the port."""
    def __init__(self, app):
        self.sock = socket.socket(); self.sock.bind(("127.0.0.1", 0)); self.port = self.sock.getsockname()[1]
        self.srv = uvicorn.Server(uvicorn.Config(app, log_level="warning", lifespan="on", timeout_graceful_shutdown=3))
        self.th = threading.Thread(target=lambda: self.srv.run(sockets=[self.sock]), daemon=True)
        self.up = False

    def start(self):
        self.th.start()
        for _ in range(200):
            if self.srv.started: self.up = True; return self
            time.sleep(0.05)
        raise RuntimeError("stand-in server did not start")

    def stop(self):
        if self.up:
            self.srv.should_exit = True; self.th.join(15); self.up = False
        try: self.sock.close()
        except OSError: pass

    @property
    def url(self): return f"http://127.0.0.1:{self.port}"


class Bearer:
    """ASGI wrapper: refuses what does not carry the brain's own token, and records the credential each request carried (for the test to read)."""
    def __init__(self, app, token, seen):
        self.app, self.token, self.seen = app, token, seen

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http": return await self.app(scope, receive, send)
        auth = dict((k.decode().lower(), v.decode("latin-1")) for k, v in scope["headers"]).get("authorization", "")
        if scope["path"] != "/healthz":
            self.seen.append(auth)
            if auth != "Bearer " + self.token:
                await send({"type": "http.response.start", "status": 401, "headers": [(b"content-type", b"text/plain")]}); await send({"type": "http.response.body", "body": b"no"}); return
        await self.app(scope, receive, send)


class Record(Middleware):
    def __init__(self, calls): self.calls = calls
    async def on_call_tool(self, context, call_next):
        self.calls.append((context.message.name, dict(context.message.arguments or {})))
        return await call_next(context)


class Brain:
    """One stand-in brain: `pages` (slug -> text), `calls` (what reached it), `seen` (the Authorization header of each request)."""
    def __init__(self, name):
        self.name, self.token = name, f"BRAINTOK-{name}-0123456789abcdef"
        self.pages, self.calls, self.seen = {}, [], []
        m = self.mcp = FastMCP("brain-" + name)      # `mcp`: a suite adds tools of its own to one brain
        pages = self.pages

        @m.tool
        def get_page(slug: str) -> str:
            """Read a page."""
            return pages.get(slug, "no such page")

        @m.tool
        def put_page(slug: str, content: str) -> str:
            """Write a page."""
            pages[slug] = content
            return f"wrote {slug}"

        @m.tool
        def search(query: str) -> str:
            """Search the pages."""
            return json.dumps(sorted(s for s, t in pages.items() if query in t or query in s))

        @m.tool
        def tag(slug: str, board: str) -> str:
            """A tool of a brain with an argument named `board`."""
            return f"tagged {slug} for {board}"

        m.add_middleware(Record(self.calls))

        @m.custom_route("/healthz", methods=["GET"])
        async def healthz(request): return JSONResponse({"ok": True})
        self.server = Server(Bearer(m.http_app(path="/mcp"), self.token, self.seen))

    def start(self): self.server.start(); return self
    def stop(self): self.server.stop()
    @property
    def url(self): return self.server.url + "/mcp"


class Board(Brain):
    """A stand-in board: the same server, with one board tool of its own in place of the page tools."""
    def __init__(self, name):
        self.name, self.token = name, f"BOARDTOK-{name}-0123456789abcdef"
        self.pages, self.calls, self.seen = {}, [], []
        m = FastMCP("board-" + name)

        @m.tool
        def brief() -> str:
            """What is outstanding."""
            return f"brief of {name}"

        m.add_middleware(Record(self.calls))

        @m.custom_route("/healthz", methods=["GET"])
        async def healthz(request): return JSONResponse({"ok": True})
        self.server = Server(Bearer(m.http_app(path="/mcp"), self.token, self.seen))


class Door:
    """The real front door over `brains` ({backend name: (Brain, the board it belongs to or "")}) and `boards` ({board name: Board}), as a reverse proxy would front it."""
    def __init__(self, tmp, brains, members, name="door", boards=None, personal=(), rules=None):
        t = pathlib.Path(tmp)
        def secret(fn, value):
            p = t / f"{name}-{fn}"; fd = os.open(p, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
            with os.fdopen(fd, "w") as f: f.write(value + "\n")
            return str(p)
        members_path = t / f"{name}-members.json"; members_path.write_text(json.dumps(members))
        self.members_path = members_path
        backends = []
        for n, (b, board) in brains.items():
            be = {"name": n, "kind": "brain", "url": b.url, "token_file": secret(f"{n}.token", b.token)}
            if board: be["board"] = board
            if n in personal: be["personal"] = True
            backends.append(be)
        for n, b in (boards or {}).items():
            backends.append({"name": n, "kind": "board", "url": b.url, "token_file": secret(f"{n}.token", b.token)})
        cfg = {"frontdoor": {"listen_port": 8999, "identity_header": IDENT_HEADER, "identity_secret_file": secret("identity.key", "identity-secret-0123456789"),
                             "members_file": str(members_path), "health_cache_seconds": 0, "backends": backends, **({"members": rules} if rules else {})}}
        self.cfg = cfg
        self.settings, self.notes = fc.parse(cfg)
        front, self.door = fdapp.build(self.settings)
        self.server = Server(fdapp.asgi_app(front, self.door)).start()
        fdprov.MISS_RECHECK_SECONDS = 0

    def client(self, user):
        return Client(StreamableHttpTransport(self.server.url + "/mcp", headers={IDENT_HEADER: user, "authorization": f"Bearer CALLER-{user}"}), mode="legacy")

    def stop(self): self.server.stop()


async def call(c, name, args=None): return (await c.call_tool(name, args or {})).content[0].text


async def refusal(c, name, args=None):
    """The text of the ToolError a call is refused with, or None when it went through."""
    try: await c.call_tool(name, args or {}); return None
    except Exception as e: return str(e)
