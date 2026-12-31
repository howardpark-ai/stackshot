"""board_trial_serve.py: one checkout's board server, with each request's time split into its parts. Run as a script by board_trial_speed.py, never imported by the board:

    python board_trial_serve.py <checkout> [--write] [<database socket folder> <database name> <user>]

The environment names a scratch config. The server is the checkout's own, unchanged: this file times the calls that load a board and draw a page, answers a few `/__trial/` requests of its own
and, given a database, makes the renderers read items and their versions from it instead of the files.

`--write` serves a private copy that may be written: `/__trial/call` makes one update, create, complete or answer, by the server's own tools (with a database, by the writes of `Writer` below) and says where the
time went. Nothing outward happens there: no model call, no notice pushed to a session, no export; and the server's start passes and background threads are not run."""
from __future__ import annotations

import asyncio
import contextlib
import contextvars
import datetime
import functools
import inspect
import json
import os
import queue
import runpy
import sys
import threading
import time
from pathlib import Path
from urllib.parse import parse_qs

DRAW_THREADS = ("home-draw", "home-rows-draw", "first-copies", "first-draw")
PARTS = ("read", "draw", "lock", "save")
# The design's pool in the server has 8 connections and gives up after 2 s, with a 2 s limit on a read. Here a request waits as long as a client does, and a read has no limit: the trial's page reads load
# every item, which the design's own routes do not, so its limits would refuse them.
POOL, ACQUIRE_S = 8, 60.0
RETRIED = ("40001", "40P01", "55P03")      # serialization failure, deadlock, lock not available: the write is run again


class Spent:
    """One request's time in each part, and the part of it spent on the event loop's thread."""

    def __init__(self) -> None:
        self.loop = threading.get_ident()
        self.wall = dict.fromkeys(PARTS, 0.0)
        self.cpu = dict.fromkeys(PARTS, 0.0)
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


class Pool:
    """A few connections shared by every request, reads and writes alike; one not had within ACQUIRE_S fails."""

    def __init__(self, sock: str, dbname: str, user: str) -> None:
        self.args = (sock, dbname, user)
        self.free: "queue.LifoQueue" = queue.LifoQueue()
        for _ in range(POOL):
            self.free.put(None)

    @contextlib.contextmanager
    def connection(self):
        from stackshot.registry.connect import connect_peer
        conn = self.free.get(timeout=ACQUIRE_S)
        try:
            if conn is None or conn.closed:
                sock, dbname, user = self.args
                conn = connect_peer(sock, dbname, user=user)
            yield conn
        finally:
            self.free.put(None if conn is None or conn.closed or conn.broken else conn)


class Database:
    """The two reads the pages take from the database in place of the files: the items of a letter folder, and one item's versions. One snapshot a read."""

    def __init__(self, sock: str, dbname: str, user: str) -> None:
        self.pool = Pool(sock, dbname, user)

    def rows(self, sql: str, params: tuple) -> list:
        with self.pool.connection() as conn, conn.transaction():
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


def changed_document(op: str, item: dict | None, args: dict, member: str, number: int, now: float) -> dict:
    """The item as one write leaves it: the same change for each operation that the server's tool makes, without what its rules add."""
    if op == "create":
        sender = args["sender"]
        step = {"text": args["next"], "status": "open", "by": sender, "at": now}
        return {"id": str(number), "subject": args["subject"], "description": args["description"], "status": "open", "updated": now, "state_updated": now, "created": now,
                "confirmed": now, "written_by": sender, "metadata": {"project": args["project"], "mover": args["mover"], "next": args["next"], "steps": [step]}}
    meta = item.setdefault("metadata", {})
    before = item.get("written_by")
    item["updated"], item["written_by"] = now, args.get("sender") or member
    if op == "update":
        meta["timeline"] = [*(meta.get("timeline") or []), {"at": now, "by": args["sender"], "text": args["happened"]}]
    elif op == "complete":
        item["status"], item["state_updated"] = "completed", now
        meta["outcome"] = {"outcome": args["outcome"], "reason": args["reason"], "text": args["outcome_text"], "at": now}
        meta["steps"] = [{**step, "status": "done"} for step in meta.get("steps") or []]
        meta.pop("next", None)
    else:
        meta["answers"] = [*(meta.get("answers") or []), {"ts": now, "kind": "decision", "choice": args["choice"], "via": "board"}]
        for key in ("needs", "ask", "options"):
            meta.pop(key, None)
        meta["mover"] = before
        item["state_updated"] = item["confirmed"] = now
    return item


class Writer:
    """The four writes against the database, as the design's write path says: one transaction that opens by moving the board's revision (so one writer at a time, at the default READ COMMITTED), reads,
    checks, saves the item with its version and what the save changes beside it, and commits; no file lock, as once the database is the only store. The server's write rules are not run here:
    the check is the item model's reading of the result alone."""

    def __init__(self, pool: Pool) -> None:
        self.pool = pool

    def write(self, op: str, args: dict, member: str) -> tuple[dict[str, float], int]:
        """(seconds in each part, how often it was run again)."""
        parts, retries = {"lock": 0.0, "read": 0.0, "save": 0.0, "other": 0.0}, 0
        while True:
            try:
                self._once(op, args, member, parts)
                return parts, retries
            except Exception as e:
                if getattr(e, "sqlstate", "") not in RETRIED or retries >= 3:
                    e.retries = retries
                    raise
                retries += 1

    def _once(self, op: str, args: dict, member: str, parts: dict) -> None:
        from stackshot.model import model as _model
        mark = [time.perf_counter()]

        def took(part_name: str) -> None:
            now = time.perf_counter()
            parts[part_name] += now - mark[0]
            mark[0] = now

        with self.pool.connection() as conn:
            with conn.transaction():
                conn.execute("SET LOCAL lock_timeout = '5s'")
                conn.execute("SET LOCAL idle_in_transaction_session_timeout = '10s'")
                if conn.info.server_version >= 170000:
                    conn.execute("SET LOCAL transaction_timeout = '10s'")
                rev = conn.execute("UPDATE board SET rev = rev + 1 RETURNING rev").fetchone()[0]
                took("lock")
                uid, item, number = None, None, 0
                if op == "create":
                    number = conn.execute("UPDATE board SET next_id = next_id + 1 RETURNING next_id - 1").fetchone()[0]
                else:
                    uid, text = conn.execute("SELECT uid, doc::text FROM items WHERE gid = %s", (args["item_id"],)).fetchone()
                    item = json.loads(text)
                took("read")
                now = time.time()
                item = changed_document(op, item, args, member, number, now)
                _model.derive(item)
                took("other")
                self._save(conn, op, uid, number, item, args, rev, now)
            took("save")

    def _save(self, conn, op: str, uid: int | None, number: int, item: dict, args: dict, rev: int, now: float) -> None:
        text, meta, writer = json.dumps(item, ensure_ascii=False, indent=1), item["metadata"], item["written_by"]
        at = datetime.datetime.fromtimestamp(now, datetime.timezone.utc)
        needs = [n for n in meta.get("needs") or [] if isinstance(n, str)]
        if op == "create":
            gid = f"s{number}"
            uid = conn.execute('INSERT INTO items (gid, doc, "row", rev, status, project, mover, needs, updated_at, created_at, confirmed_at, created_by, written_by) '
                               "VALUES (%s, %s::json, %s::json, %s, 'open', %s, %s, %s, %s, %s, %s, %s, %s) RETURNING uid",
                               (gid, text, '{"after_open": []}', rev, meta.get("project"), meta.get("mover"), needs, at, at, at, writer, writer)).fetchone()[0]
        else:
            gid = args["item_id"]
            conn.execute("UPDATE items SET doc = %s::json, rev = %s, status = %s, mover = %s, needs = %s, updated_at = %s, completed_at = coalesce(%s, completed_at), written_by = %s WHERE uid = %s",
                         (text, rev, item.get("status") or "open", meta.get("mover"), needs, at, at if op == "complete" else None, writer, uid))
        conn.execute("INSERT INTO item_versions (uid, rev, at, writer, doc) VALUES (%s, %s, %s, %s, %s::json)", (uid, rev, at, writer, text))
        record = None
        if op == "complete":
            record = ("landed", {"path": "closes", "key": gid, "value": {"ts": now, "outcome": "done", "by": writer, "project": meta.get("project"), "cleared": 0}})
            conn.execute('UPDATE items SET "row" = json_build_object(\'after_open\', (SELECT coalesce(json_agg(a), \'[]\') FROM unnest(items.after_uids) AS a JOIN items o ON o.uid = a '
                         "WHERE o.status <> 'completed')), rev = %s WHERE after_uids @> ARRAY[%s]::bigint[]", (rev, uid))
        elif op == "answer":
            record = ("pending_answer", {"path": None, "key": gid, "value": meta["answers"][-1]})
        if record is not None:
            conn.execute("INSERT INTO records (kind, key, doc, rev) VALUES (%s, %s, %s::json, %s)", (record[0], f"{uid}:w{rev}", json.dumps(record[1], ensure_ascii=False), rev))
        conn.execute("INSERT INTO outbox (rev, kind, key, payload) VALUES (%s, %s, %s, %s::json)",
                     (rev, "inbox" if op == "answer" else "export", f"{op}:{uid}:{rev}", json.dumps({"item": gid})))


def replace_everywhere(original, wrapper) -> None:
    """Put `wrapper` wherever a loaded module of the board holds `original`: modules import these functions by name."""
    for name, module in list(sys.modules.items()):
        if name.startswith("stackshot.") and module is not None:
            for attr, value in list(vars(module).items()):
                if value is original:
                    setattr(module, attr, wrapper)


async def _body(receive) -> bytes:
    body = b""
    while True:
        message = await receive()
        body += message.get("body", b"")
        if not message.get("more_body"):
            return body


class Trial:
    def __init__(self, database: Database | None) -> None:
        self.database = database
        self.writer = Writer(database.pool) if database is not None else None
        self.server = None      # the server's module, when this one serves writes
        self.done: dict[str, dict] = {}

    def serve_writes(self, server) -> None:
        """Before the server answers: nothing goes outward, and, for the files, the parts of a write are timed."""
        self.server = server
        from stackshot.router import router
        from stackshot.service import telling
        from stackshot.web import publish
        router.run_call = lambda *_a, **_k: {"status": "spawn", "exit": None, "duration_s": 0.0, "text": "", "usage": {}, "cost_usd": None, "api_ms": None, "turns": None,
                                             "stop_reason": "", "note": "trial: no model"}
        telling.NOTICE_STAND_IN = lambda *_a, **_k: None
        telling.PUSH = [sys.executable, "-c", "pass"]
        publish.PUBLISHER = lambda: publish._board_home_drop()      # a write still drops the kept page; nothing is exported or committed
        if self.database is not None:
            return
        from stackshot.core import filecache, store as cstore, xlock
        from stackshot.service import store as sstore, writes
        xlock.XLock.acquire = part("lock", xlock.XLock.acquire)
        for kind, fn in (("read", sstore._load), ("read", cstore.read_items), ("read", cstore.load_dir), ("read", filecache.read_json_dir), ("read", filecache.read_json_copy),
                         ("save", writes.save), ("save", cstore._next_id)):
            replace_everywhere(fn, part(kind, fn))

    async def call(self, asked: dict) -> dict:
        """One write, timed. The refusal's words are of an invented board (writes run on no other)."""
        from starlette.concurrency import run_in_threadpool
        op, args, member = asked["op"], asked["args"], asked["member"]
        spent = Spent()
        token, cpu, began = SPENT.set(spent), time.process_time(), time.perf_counter()
        ok, why, retries = True, "", 0
        try:
            if self.writer is not None:
                parts, retries = await run_in_threadpool(self.writer.write, op, args, member)
                spent.wall.update(parts)
                from stackshot.web import publish
                publish._publish()
            elif op == "answer":      # the answer route's own call, past its sign-in and form checks
                from stackshot.service import answer
                from stackshot.web import all_boards
                code = await run_in_threadpool(answer._answer, args["item_id"], args["choice"], "", "answer", "board", None, member, "")
                all_boards.drop()
                ok, why = str(code) == "decision", f"answer code {code}"
            else:
                result = await self.server.mcp.call_tool(op, args)
                ok = not getattr(result, "is_error", False)
                why = "" if ok else " ".join(str(getattr(c, "text", "")) for c in result.content)
        except Exception as e:  # noqa: BLE001
            ok, why = False, f"{e.__class__.__name__}: {e}" if e.__class__.__name__ == "ToolError" else e.__class__.__name__
            retries = getattr(e, "retries", 0)
        finally:
            SPENT.reset(token)
        handler = (time.perf_counter() - began) * 1000
        parts = {name: spent.wall[name] * 1000 for name in ("lock", "read", "save")}
        return {"ok": ok, "why": "" if ok else why[:600], "retries": retries, "handler": handler, "cpu": (time.process_time() - cpu) * 1000,
                "check": max(0.0, handler - sum(parts.values())), **parts}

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
                if path == "/__trial/call":
                    value = await trial.call(json.loads(await _body(receive)))
                else:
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


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    checkout = Path(argv[0]).resolve()
    write = "--write" in argv
    rest = [a for a in argv[1:] if a != "--write"]
    here = os.path.dirname(os.path.abspath(__file__))
    sys.path[:] = [str(checkout)] + [p for p in sys.path if os.path.abspath(p or ".") != here]
    import stackshot
    if Path(stackshot.__file__).resolve().parents[1] != checkout:
        raise SystemExit(f"the server's code would not come from {checkout}")
    from stackshot.core import timing
    trial = Trial(Database(*rest) if rest else None)
    trial.wrap(timing)
    sys.argv = ["stackshot-server"]
    if not write:
        runpy.run_module("stackshot.web.server", run_name="__main__", alter_sys=True)
        return 0
    import anyio

    from stackshot.web import server      # imported, not run: no start pass and no background thread
    trial.serve_writes(server)
    anyio.run(server._serve)
    return 0


if __name__ == "__main__":
    sys.exit(main())
