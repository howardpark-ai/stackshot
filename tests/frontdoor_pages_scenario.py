"""tests/frontdoor_pages_scenario.py: the front door tells the board of a brain that a page was written (stackshot/frontdoor/page_notice.py), offline and hermetic.

A stand-in brain (the tools of a brain that change a page's file, and the reads), a stand-in board (one route, `POST /frontdoor/page-written`, that records what reaches it
and answers as the test says) and the real front door over both run in this process on 127.0.0.1 ephemeral ports; the test plays the reverse proxy and the client.

    tests/run-suite frontdoor_pages         -> exit 0 / 1

Checked: put, edit, append, delete and a write that names `rename_from` each call the board once with the slug, the signed-in person (the signed identity, the door's
credential) and `deleted` / `rename_from` as the route expects; a batch put calls once a page; reads, a search and a refused write call nothing; a board that answers 503,
one that does not answer in time, one that is down and a brain with no board of the config each leave the brain's reply intact and the next call served; a reply
is not held back by a slow board.
"""
import asyncio, json, os, pathlib, sys, time

SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
sys.path.insert(0, SCR); sys.path.insert(0, STACK)
import _scratch
import _frontdoor_brains as fb
from fastmcp import FastMCP
from starlette.applications import Starlette
from starlette.responses import JSONResponse
from starlette.routing import Route
from stackshot.core import frontdoor_config as fc, frontdoor_identity as ident
from stackshot.frontdoor import app as fdapp, provider as fdprov

tmp = _scratch.mkdtemp(prefix="frontdoor-pages-")
fails, ran = [], []
def check(name, cond, got=None):
    ran.append(name)
    if not cond:
        fails.append(name); print(f"FAIL {name}: {str(got)[:600]}")

SECRET = "identity-secret-0123456789"
BOARD_TOKEN = "BOARDTOK-0123456789abcdef"


class PagesBrain:
    """A stand-in brain with the page tools of gbrain that matter here; `calls` is what reached it."""
    def __init__(self):
        self.token, self.pages, self.calls, self.seen = "BRAINTOK-pages-0123456789abcdef", {}, [], []
        m = FastMCP("brain-pages")
        pages = self.pages
        @m.tool
        def get_page(slug: str) -> str:
            """Read a page."""
            return pages.get(slug, "no such page")
        @m.tool
        def search(query: str) -> str:
            """Search the pages."""
            return json.dumps(sorted(s for s in pages if query in s))
        @m.tool
        def put_page(slug: str, content: str, rename_from: str = "") -> str:
            """Write a page."""
            if slug == "refused": raise ValueError("revision_conflict")
            pages[slug] = content; return f"wrote {slug}"
        @m.tool
        def edit_page(slug: str, expected_revision: str, edits: list[dict]) -> str:
            """Edit a page."""
            pages[slug] = pages.get(slug, "") + "+"; return f"edited {slug}"
        @m.tool
        def append_page(slug: str, text: str, request_id: str) -> str:
            """Append to a page."""
            pages[slug] = pages.get(slug, "") + text; return f"appended {slug}"
        @m.tool
        def delete_page(slug: str, expected_revision: str = "") -> str:
            """Delete a page."""
            pages.pop(slug, None); return f"deleted {slug}"
        @m.tool
        def put_pages(pages: list[dict]) -> str:
            """Write several pages."""
            return f"wrote {len(pages)}"
        m.add_middleware(fb.Record(self.calls))
        self.server = fb.Server(fb.Bearer(m.http_app(path="/mcp"), self.token, self.seen))

    def start(self): self.server.start(); return self
    def stop(self): self.server.stop()
    @property
    def url(self): return self.server.url + "/mcp"


class Board:
    """A stand-in board: its route records (identity, authorization, body) and answers by `mode`: ok, 503, slow (never in time), down (no server)."""
    def __init__(self):
        self.seen, self.mode, self.delay = [], "ok", 0.0
        async def page_written(request):
            self.seen.append({"identity": request.headers.get(ident.HEADER), "auth": request.headers.get("authorization"), "body": await request.json()})
            if self.mode == "slow": await asyncio.sleep(self.delay)
            return JSONResponse({"error": "no"} if self.mode == "503" else {"committed": True}, status_code=503 if self.mode == "503" else 200)
        async def health(request): return JSONResponse({"ok": True})
        self.server = fb.Server(Starlette(routes=[Route("/frontdoor/page-written", page_written, methods=["POST"]), Route("/healthz", health)]))

    def start(self): self.server.start(); return self
    def stop(self): self.server.stop()


def secret(name, value):
    p = pathlib.Path(tmp) / name; fd = os.open(p, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f: f.write(value + "\n")
    return str(p)


def door(brain, board_url, members, label, timeout=1.0):
    """The real front door over `brain` (of the board `label`) and a board backend at `board_url` named `label` (None: the config has no board of that name)."""
    mp = pathlib.Path(tmp) / f"members-{label}.json"; mp.write_text(json.dumps(members))
    backends = [{"name": "brain", "kind": "brain", "url": brain.url, "token_file": secret("brain.token", brain.token), "board": label}]
    if board_url:
        backends.append({"name": label, "kind": "board", "url": board_url + "/mcp", "token_file": secret("board.token", BOARD_TOKEN)})
    cfg = {"frontdoor": {"listen_port": 8999, "identity_header": fb.IDENT_HEADER, "identity_secret_file": secret("identity.key", SECRET), "members_file": str(mp),
                         "health_cache_seconds": 0, "backend_timeout_seconds": timeout, "backends": backends}}
    settings, notes = fc.parse(cfg)
    front, d = fdapp.build(settings)
    fdprov.MISS_RECHECK_SECONDS = 0
    srv = fb.Server(fdapp.asgi_app(front, d)).start()
    return srv, d, notes


async def waited(cond, limit=5.0):
    t = time.monotonic()
    while time.monotonic() - t < limit:
        if cond(): return True
        await asyncio.sleep(0.05)
    return cond()


async def main():
    brain, board = PagesBrain().start(), Board().start()
    servers = [brain.server, board.server]
    def client(srv, user):
        return fb.Client(fb.StreamableHttpTransport(srv.url + "/mcp", headers={fb.IDENT_HEADER: user, "authorization": f"Bearer CALLER-{user}"}), mode="legacy")
    try:
        srv, d, notes = door(brain, board.server.url, {"ann": ["brain"]}, "alpha"); servers.append(srv)
        check("config: the brain and its board are served with no note", notes == [], notes)

        async with client(srv, "ann") as c:
            await fb.call(c, "put_page", {"slug": "projects/x", "content": "one"})
            check("put: the board is called once", await waited(lambda: len(board.seen) == 1), board.seen)
            got = board.seen[0]
            check("put: slug, deleted and rename_from are as the route expects", got["body"] == {"slug": "projects/x", "deleted": False, "rename_from": ""}, got)
            check("put: the identity is the signed-in person, signed with the door's secret", ident.verify(SECRET.encode(), got["identity"]) == "ann", got)
            check("put: the door's own credential for the board went with it, never the caller's", got["auth"] == "Bearer " + BOARD_TOKEN, got)
            await fb.call(c, "edit_page", {"slug": "projects/x", "expected_revision": "r1", "edits": [{"old_text": "a", "new_text": "b"}]})
            check("edit: called once with the slug", await waited(lambda: len(board.seen) == 2) and board.seen[1]["body"] == {"slug": "projects/x", "deleted": False, "rename_from": ""}, board.seen)
            await fb.call(c, "append_page", {"slug": "projects/x", "text": "more", "request_id": "r"})
            check("append: called once with the slug", await waited(lambda: len(board.seen) == 3) and board.seen[2]["body"]["slug"] == "projects/x", board.seen)
            await fb.call(c, "delete_page", {"slug": "projects/x", "expected_revision": "r2"})
            check("delete: called once with deleted true", await waited(lambda: len(board.seen) == 4) and board.seen[3]["body"] == {"slug": "projects/x", "deleted": True, "rename_from": ""}, board.seen)
            await fb.call(c, "put_page", {"slug": "projects/new", "content": "moved", "rename_from": "projects/old"})
            check("rename: called once with the new slug and rename_from", await waited(lambda: len(board.seen) == 5) and board.seen[4]["body"] == {"slug": "projects/new", "deleted": False, "rename_from": "projects/old"}, board.seen)
            await fb.call(c, "put_pages", {"pages": [{"slug": "a/1", "content": "x"}, {"slug": "a/2", "content": "y"}]})
            check("batch: called once a page", await waited(lambda: len(board.seen) == 7) and [s["body"]["slug"] for s in board.seen[5:]] == ["a/1", "a/2"], board.seen)

            n = len(board.seen)
            await fb.call(c, "get_page", {"slug": "projects/new"}); await fb.call(c, "search", {"query": "x"})
            e = await fb.refusal(c, "put_page", {"slug": "refused", "content": "x"})
            await asyncio.sleep(0.5)
            check("read, search and a refused write call nothing", len(board.seen) == n and e is not None, (n, len(board.seen), e))

            # the board fails: the brain's reply is intact, the next call is served
            board.mode = "503"
            r = await fb.call(c, "put_page", {"slug": "p/503", "content": "x"})
            check("board 503: the brain's reply is intact and its page is written", r == "wrote p/503" and "p/503" in brain.pages, r)
            check("board 503: the board was called once", await waited(lambda: len(board.seen) == n + 1), board.seen)
            board.mode, board.delay = "slow", 2.0
            t0 = time.monotonic()
            r = await fb.call(c, "put_page", {"slug": "p/slow", "content": "x"})
            took = time.monotonic() - t0
            check("slow board: the reply is not held back by it", r == "wrote p/slow" and took < 0.9, (r, took))
            await waited(lambda: not d.notices, 4.0)
            check("slow board: the call was given up on at the door's bound, nothing left running", not d.notices, d.notices)
            board.mode = "ok"
            r = await fb.call(c, "put_page", {"slug": "p/after", "content": "x"})
            check("after a failed board the next call is served and told", r == "wrote p/after" and await waited(lambda: board.seen[-1]["body"]["slug"] == "p/after"), board.seen[-1])

        # a board that is down, and a brain whose board the config does not have
        board.stop()
        async with client(srv, "ann") as c:
            r = await fb.call(c, "put_page", {"slug": "p/down", "content": "x"})
            check("board down: the brain's reply is intact", r == "wrote p/down", r)
            await waited(lambda: not d.notices, 4.0)
        srv2, d2, _ = door(brain, None, {"ann": ["brain"]}, "gamma"); servers.append(srv2)
        async with client(srv2, "ann") as c:
            r = await fb.call(c, "put_page", {"slug": "p/lone", "content": "x"})
            check("no board in the config: the brain's reply is intact and nothing is sent", r == "wrote p/lone" and not d2.notices, r)
    finally:
        for s in servers: s.stop()
    return servers


servers = []
try:
    servers = asyncio.run(main())
except Exception as e:      # noqa: BLE001
    import traceback; traceback.print_exc(); fails.append(f"the scenario raised {type(e).__name__}: {e}")
check("cleanup: every stand-in thread ended", not [s for s in servers if s.th.is_alive()])
print(("ok" if not fails else "FAILED") + f": front door page-written scenario, {len(ran)} checks" + (f", {len(fails)} failed" if fails else "")); sys.stdout.flush()
sys.exit(1 if fails else 0)
