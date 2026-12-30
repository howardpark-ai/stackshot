"""board_trial_serve.py: one checkout's board server, with each request's time split into reading the board's data, drawing the HTML and the rest. Run as a script by
board_trial_speed.py, never imported by the board:

    python board_trial_serve.py <checkout> [<database socket folder> <database name> <user>]

The environment names a scratch config. The server is the checkout's own, unchanged: this file times the calls that load a board and draw a page, answers a few `/__trial/` requests of its own
and, given a database, makes the renderers read items and their versions from it instead of the files."""
from __future__ import annotations

import asyncio
import contextvars
import functools
import inspect
import json
import os
import runpy
import sys
import threading
import time
from pathlib import Path
from urllib.parse import parse_qs

DRAW_THREADS = ("home-draw", "home-rows-draw", "first-copies", "first-draw")


class Spent:
    """One request's time in each part, and the part of it spent on the event loop's thread."""

    def __init__(self) -> None:
        self.loop = threading.get_ident()
        self.wall = {"read": 0.0, "draw": 0.0}
        self.cpu = {"read": 0.0, "draw": 0.0}
        self.on_loop = 0.0
        self.lock = threading.Lock()

    def add(self, kind: str, wall: float, cpu: float) -> None:
        with self.lock:
            self.wall[kind] += wall
            self.cpu[kind] += cpu
            if threading.get_ident() == self.loop:
                self.on_loop += cpu


SPENT: "contextvars.ContextVar[Spent | None]" = contextvars.ContextVar("trial.spent", default=None)      # a thread started with no context (a draw behind) is charged to no request
_frames = threading.local()


def part(kind: str, fn):
    """`fn`, its time added to the request's part `kind`, less the parts timed inside it."""
    @functools.wraps(fn)
    def timed(*a, **kw):
        spent = SPENT.get()
        if spent is None:
            return fn(*a, **kw)
        stack = _frames.__dict__.setdefault("stack", [])
        inner = [0.0, 0.0]
        stack.append(inner)
        wall0, cpu0 = time.perf_counter(), time.thread_time()
        try:
            return fn(*a, **kw)
        finally:
            wall, cpu = time.perf_counter() - wall0, time.thread_time() - cpu0
            stack.pop()
            if stack:
                stack[-1][0] += wall
                stack[-1][1] += cpu
            spent.add(kind, wall - inner[0], cpu - inner[1])
    return timed


class Database:
    """The two reads the pages take from the database in place of the files: the items of a letter folder, and one item's versions. One snapshot a read, one connection a thread."""

    def __init__(self, sock: str, dbname: str, user: str) -> None:
        self.args = (sock, dbname, user)
        self.local = threading.local()

    def rows(self, sql: str, params: tuple) -> list:
        conn = getattr(self.local, "conn", None)
        if conn is None:
            from stackshot.registry.connect import connect_peer
            sock, dbname, user = self.args
            conn = self.local.conn = connect_peer(sock, dbname, user=user)
        with conn.transaction():
            conn.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
            return conn.execute(sql, params).fetchall()

    def patch(self, render, render_item) -> None:
        from stackshot.core.store import is_test

        def load_dir(d, test: bool = False, skip_status: str = "") -> dict:
            folder, out = os.fspath(d), {}
            for (text,) in self.rows("SELECT doc::text FROM items WHERE left(gid, 1) = %s", (os.path.basename(folder),)):
                item = json.loads(text)
                if not isinstance(item, dict) or "id" not in item or (not test and is_test(item)) or (skip_status and item.get("status") == skip_status):
                    continue
                item["_path"] = os.path.join(folder, f"{item['id']}.json")
                out[str(item["id"])] = item
            return out

        def item_versions(board, row) -> list:
            legacy = render_item._lo.name_from_owner(render_item._cfg.owner())
            out = []
            sql = "SELECT extract(epoch FROM v.at)::float8, v.doc::text FROM item_versions v JOIN items i USING (uid) WHERE i.gid = %s ORDER BY v.seq"
            for at, text in self.rows(sql, (row["gid"],)):
                version = json.loads(text)
                if isinstance(version, dict):
                    version = render_item._lo.history_version(version, legacy)
                    out.append((render_item._vtime(version) or at, version))
            return out

        render.load_dir = load_dir
        render.Board.item_versions = item_versions


class Trial:
    def __init__(self, database: Database | None) -> None:
        self.database = database
        self.done: dict[str, dict] = {}

    def setup(self) -> None:
        """Wrap the calls that are timed. Asked once, when the server answers: every module is then loaded."""
        from stackshot.web import all_boards, home_rows
        from stackshot.web.routes import my_boards
        from stackshot.web.ui import render, render_item
        all_boards.TIMEOUT_SECONDS = 600.0      # the front page gives a slow board's rows up after seconds and sends none: the whole draw is what is measured
        if self.database is not None:
            self.database.patch(render, render_item)
        for target, name, kind in ((render.Board, "__init__", "read"), (render.Board, "item_versions", "read"), (render.Board, "html", "draw"),
                                   (render.Board, "item_html", "draw"), (my_boards, "page", "draw"), (home_rows, "_draw", "draw")):
            setattr(target, name, part(kind, getattr(target, name)))

    def changed(self) -> None:
        """What the server does with its kept pages and rows when someone else has written."""
        from stackshot.web import all_boards, board_home, home_rows
        drop = board_home._board_home_drop
        if "serve_behind" in inspect.signature(drop).parameters:
            drop(serve_behind=True, writer="someone else")
        else:
            drop()
        home_rows.clear()
        all_boards.drop()

    async def quiet(self) -> None:
        """Return once no page is being drawn behind the requests and the process is idle."""
        until = time.monotonic() + 300
        while time.monotonic() < until:
            cpu = time.process_time()
            await asyncio.sleep(0.25)
            if time.process_time() - cpu < 0.05 and not any(t.name.startswith(DRAW_THREADS) for t in threading.enumerate()):
                return

    async def control(self, what: str, query: dict) -> object:
        if what == "setup":
            self.setup()
        elif what == "changed":
            self.changed()
        elif what == "quiet":
            await self.quiet()
        elif what == "urls":
            from stackshot.github import ghsync
            from stackshot.web.ui import under
            return {gid: under(ghsync.item_page(ghsync.href_id(gid))) for gid in query["ids"][0].split(",")}
        elif what == "cookie":
            os.environ["STACKSHOT_AUTH"] = "google"      # read at each request: from here the pages ask for the sign-in, which this cookie is
            from stackshot.web.auth import signin
            return {"cookie": f"{signin._UI_COOKIE}={signin._ui_sign(json.dumps({'email': query['email'][0], 'exp': time.time() + 86400}))}"}
        elif what == "result":
            until = time.monotonic() + 30
            while query["id"][0] not in self.done and time.monotonic() < until:
                await asyncio.sleep(0.005)
            return self.done.pop(query["id"][0], {})
        return {"ok": True}

    def wrap(self, timing) -> None:
        """Put this in front of the server's outermost wrapper (core/timing.py Timing)."""
        inner, trial = timing.Timing.__call__, self

        async def measured(app, scope, receive, send):
            if scope.get("type") != "http":
                return await inner(app, scope, receive, send)
            path = scope.get("path", "")
            if path.startswith("/__trial/"):
                value = await trial.control(path.rsplit("/", 1)[1], parse_qs(scope.get("query_string", b"").decode()))
                body = json.dumps(value).encode()
                await send({"type": "http.response.start", "status": 200, "headers": [(b"content-type", b"application/json"), (b"content-length", str(len(body)).encode())]})
                await send({"type": "http.response.body", "body": body})
                return None
            asked = dict(scope.get("headers") or []).get(b"x-trial-id")
            if asked is None:
                return await inner(app, scope, receive, send)
            spent = Spent()
            token, cpu = SPENT.set(spent), time.thread_time()
            try:
                return await inner(app, scope, receive, send)
            finally:
                SPENT.reset(token)
                trial.done[asked.decode()] = {"wall": spent.wall, "cpu": spent.cpu, "send_cpu": max(0.0, time.thread_time() - cpu - spent.on_loop)}

        timing.Timing.__call__ = measured


def main(argv: list[str]) -> None:
    checkout = Path(argv[0]).resolve()
    here = os.path.dirname(os.path.abspath(__file__))
    sys.path[:] = [str(checkout)] + [p for p in sys.path if os.path.abspath(p or ".") != here]
    import stackshot
    if Path(stackshot.__file__).resolve().parents[1] != checkout:
        raise SystemExit(f"the server's code would not come from {checkout}")
    from stackshot.core import timing
    Trial(Database(*argv[1:4]) if len(argv) >= 4 else None).wrap(timing)
    sys.argv = ["stackshot-server"]
    runpy.run_module("stackshot.web.server", run_name="__main__", alter_sys=True)


if __name__ == "__main__":
    main(sys.argv[1:])
