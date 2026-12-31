"""board_trial_speed.py: what a person or a session waits for, today and with the database, on a copied or generated board (tools/board_trial.py `speed`).

For each checkout given, its own server is started on a private copy of the board inside the work folder, on 127.0.0.1, read-only, and asked for the board page, item pages and the front page
(the all-boards view at `/`). Each request is split into reading the board's data, drawing the HTML and sending it (all the rest: routing, sign-in, the page's rewrites, compression, the
transfer), wall and CPU time. The database path is this checkout's server with items and their versions read from the database the importer filled.

On a generated board only, a second server on a fresh private copy then takes writes, alone and beside many readers (board_trial_load.py). Only numbers are printed, and they are also written to
`results-<boards>.json` in the work folder, after each part, so a run that is stopped keeps what it measured."""
from __future__ import annotations

import contextlib
import dataclasses
import http.client
import json
import math
import os
import random
import re
import shutil
import socket
import subprocess
import sys
import time
from pathlib import Path
from typing import Iterator
from urllib.parse import quote

from stackshot.tools import board_trial_load as _load
from stackshot.tools import board_trial_synth as _synth
from stackshot.tools import board_trial_work as _work

CHECKOUT = Path(__file__).resolve().parents[2]
SERVE = Path(__file__).resolve().parent / "board_trial_serve.py"
DRAW_WATCHED_MS = 300.0      # drawing alone past this is the figure to watch
# what a server that takes writes has off: the check that asks a model, and the hand-off clocks (no session of an invented board runs)
WRITE_OFF = (("wait_guard", "enabled", "false"), ("model", "handoff", "false"), ("model", "cold_call", "false"))
OUTWARD = ("sala", "gh", "claude", "ssh", "systemctl", "curl")      # commands a write might start that would leave this folder: each is answered by a stand-in that fails


def database_name(board: Path) -> str:
    return "trial_" + re.sub(r"[^a-z0-9]+", "_", board.name.lower())[:40]


def percentile(values: list[float], p: int) -> float:
    v = sorted(values)
    return v[max(0, math.ceil(p / 100 * len(v)) - 1)] if v else 0.0


def _cell(values: list[float]) -> str:
    return f"{percentile(values, 50):.0f}/{percentile(values, 95):.0f}"


def _spread(values: list[float]) -> str:
    """median/90th percentile/worst."""
    return f"{percentile(values, 50):.0f}/{percentile(values, 90):.0f}/{max(values):.0f}" if values else "-"


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _where_it_failed(log: Path) -> str:
    """The places and exception names of a server log, never a message: a message can quote a board."""
    try:
        text = log.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return "no server log"
    places = [ln.strip() for ln in text.splitlines() if re.match(r'\s*File "[^"]+", line \d+', ln)]
    names = re.findall(r"\b[A-Za-z_]*(?:Error|Exception)\b", text)
    return "; ".join([*places[-6:], "raised: " + ", ".join(sorted(set(names))[:6])])


class Server:
    """A checkout's server on a private copy of the board. Only the process started here is ever signalled."""

    def __init__(self, run: Path, code: Path, env: dict[str, str], port: int, database: tuple[str, ...], write: bool = False) -> None:
        self.port, self.log, self.cookie, self.asked = port, run / "server.log", "", 0
        with self.log.open("wb") as out:
            self.proc = subprocess.Popen([sys.executable, str(SERVE), str(code), *(["--write"] if write else []), *database],
                                         env=env if write else {**env, "STACKSHOT_READ_ONLY": "1"}, cwd=run, stdout=out, stderr=out)

    def __enter__(self) -> "Server":
        until = time.monotonic() + 900
        try:
            while True:
                if self.proc.poll() is not None or time.monotonic() > until:
                    raise _work.Refused(f"the server did not start: {_where_it_failed(self.log)}")
                try:
                    self.control("setup")
                    return self
                except (OSError, http.client.HTTPException):      # not listening yet
                    time.sleep(0.5)
        except BaseException:
            self.__exit__()
            raise

    def __exit__(self, *_exc) -> None:
        self.proc.terminate()
        try:
            self.proc.wait(timeout=30)
        except subprocess.TimeoutExpired:
            self.proc.kill()
            self.proc.wait()

    def get(self, path: str, headers: dict[str, str], timeout: float = 900) -> tuple[int, float, int]:
        """(status, seconds until the last byte, bytes on the wire)."""
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=timeout)
        try:
            began = time.perf_counter()
            conn.request("GET", path, headers=headers)
            answer = conn.getresponse()
            body = answer.read()
            return answer.status, time.perf_counter() - began, len(body)
        finally:
            conn.close()

    def post(self, path: str, body: dict, timeout: float) -> dict:
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=timeout)
        try:
            conn.request("POST", path, body=json.dumps(body).encode(), headers={"Content-Type": "application/json"})
            answer = conn.getresponse()
            got = answer.read()
            if answer.status != 200:
                raise http.client.HTTPException(f"HTTP {answer.status}")
            return json.loads(got)
        finally:
            conn.close()

    def control(self, what: str, **query: str) -> dict:
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=600)
        try:
            conn.request("GET", f"/__trial/{what}" + ("?" + "&".join(f"{k}={quote(v)}" for k, v in query.items()) if query else ""))
            answer = conn.getresponse()
            body = answer.read()
            if answer.status != 200:
                raise _work.Refused(f"the server answered HTTP {answer.status} to the trial's `{what}`: {_where_it_failed(self.log)}")
            return json.loads(body)
        finally:
            conn.close()

    def timed(self, path: str) -> dict[str, float]:
        """One page asked and its parts, in milliseconds; `kb` is what was sent."""
        self.asked += 1
        headers = {"Accept": "text/html", "Accept-Encoding": "gzip", "X-Trial-Id": str(self.asked), **({"Cookie": self.cookie} if self.cookie else {})}
        status, seconds, size = self.get(path, headers)
        if status != 200:
            raise _work.Refused(f"a page answered HTTP {status}: {_where_it_failed(self.log)}")
        spent = self.control("result", id=str(self.asked))
        if not spent:
            raise _work.Refused("the server kept no timing for a request: this checkout's server is not wrapped as the trial expects")
        read, draw = spent["wall"]["read"] * 1000, spent["wall"]["draw"] * 1000
        return {"read": read, "read cpu": spent["cpu"]["read"] * 1000, "draw": draw, "draw cpu": spent["cpu"]["draw"] * 1000,
                "send": max(0.0, seconds * 1000 - read - draw), "send cpu": spent["send_cpu"] * 1000, "total": seconds * 1000, "kb": size / 1000}


def _commit(data: Path) -> None:
    """A commit that changes no file: every answer kept per head of the store's git is stale after it."""
    command = ["git", "-C", str(data), "-c", f"core.hooksPath={os.devnull}", "-c", "commit.gpgsign=false", "commit", "-q", "--allow-empty", "-m", "a change"]
    if subprocess.run(command, capture_output=True, env=_synth._git_env(), timeout=600).returncode:
        raise _work.Refused("git commit failed in the private copy")


def _samples(server: Server, data: Path, paths: list[str], runs: int) -> dict[str, list[dict[str, float]]]:
    """`runs` pairs of requests: right after a change someone else made, then again with nothing changed."""
    out: dict[str, list[dict[str, float]]] = {"after a change": [], "unchanged": []}
    server.timed(paths[0])      # the process's first draw (imports, caches) is not measured
    server.control("quiet")
    for i in range(runs):
        path = paths[i % len(paths)]
        _commit(data)
        server.control("changed")
        out["after a change"].append(server.timed(path))
        server.control("quiet")
        out["unchanged"].append(server.timed(path))
        server.control("quiet")
    return out


def _front_door(instance: Path, member: str) -> str:
    """The tables and files that make this server offer the all-boards page at `/`, to one signed-in member of this one board."""
    key = member if all(" " <= c <= "~" for c in member) else "person"
    (instance / "secrets").mkdir(parents=True, exist_ok=True)
    (instance / "secrets/identity").write_text(os.urandom(32).hex(), encoding="utf-8")
    (instance / "secrets/identity").chmod(0o600)
    (instance / "members.json").write_text(json.dumps({key: {"boards": ["main"], "aliases": [member] if key != member else [], "emails": [_work.ADDRESS]}}), encoding="utf-8")
    return (f"\n[behind_frontdoor]\nmembers_file = {json.dumps(str(instance / 'members.json'))}\nboard_name = \"main\"\n"
            f"identity_secret_file = {json.dumps(str(instance / 'secrets/identity'))}\n")


def _stand_ins(folder: Path) -> str:
    folder.mkdir(parents=True, exist_ok=True)
    for name in OUTWARD:
        (folder / name).write_text("#!/bin/sh\nexit 1\n", encoding="utf-8")
        (folder / name).chmod(0o700)
    return str(folder)


@contextlib.contextmanager
def _server(work: Path, board: _work.Board, code: Path, member: str, shell: bool, database: tuple[str, ...], write: bool = False):
    """(the running server, the private copy's data folder); everything made for it is removed after."""
    run = work / "run"
    shutil.rmtree(run, ignore_errors=True)
    try:
        replica = run / "board"
        shutil.copytree(board.root, replica, symlinks=True)
        for name in ("state", "pages"):
            (replica / name).mkdir(exist_ok=True)
        instance = run / "instance"
        port = _free_port()
        extra = _front_door(instance, member) if shell else ""
        env = _work.scratch_instance(instance, replica / "data", replica / "data/board-data", replica / "state", replica / "pages", port=port, extra=extra,
                                     open_ui=not shell, member=member, example=code / "stackshot.example.toml", off=WRITE_OFF if write else ())
        if write:
            env["PATH"] = _stand_ins(instance / "bin") + os.pathsep + env["PATH"]
            env.update({k: v for k, v in _synth._git_env().items() if k.startswith(("GIT_AUTHOR_", "GIT_COMMITTER_", "GIT_CONFIG_"))})
        with Server(run, code, env, port, database, write) as server:
            if shell:
                server.cookie = server.control("cookie", email=_work.ADDRESS)["cookie"]
            yield server, replica / "data"
    finally:
        shutil.rmtree(run, ignore_errors=True)


def measure(work: Path, board: _work.Board, code: Path, member: str, runs: int, items: int, database: tuple[str, ...]) -> Iterator[tuple[str, dict]]:
    """(page, {state: [samples]}) of one checkout on one board, each as soon as it is measured: a later page that fails loses no earlier one."""
    docs = ((gid, _work.parsed(path.read_bytes())) for gid, path in _work.item_files(board.store))
    ids = [gid for gid, doc in docs if isinstance(doc, dict) and doc.get("status") != "deleted"]      # a deleted item has no page
    if not ids:
        raise _work.Refused("the board holds no item")
    chosen = random.Random(1).sample(ids, min(items, len(ids)))
    with _server(work, board, code, member, False, database) as (server, data):
        yield "board page", _samples(server, data, ["/"], runs)
        urls = server.control("urls", ids=",".join(chosen))
        yield "item page", _samples(server, data, [urls[g] for g in chosen], runs)
    with _server(work, board, code, member, True, database) as (server, data):
        yield "front page", _samples(server, data, ["/"], runs)


QUERIES = (("one item with its versions", ("SELECT doc::text FROM items WHERE gid = %(gid)s",
                                           "SELECT v.doc::text FROM item_versions v JOIN items i USING (uid) WHERE i.gid = %(gid)s ORDER BY v.seq")),
           ("open items as list rows", ("SELECT gid, \"row\"::text, doc::text FROM items WHERE status <> 'completed'",)),
           ("one page of closed items", ("SELECT gid, doc::text FROM items WHERE status = 'completed' ORDER BY completed_at DESC NULLS LAST LIMIT 50",)))


def queries_alone(sock: str, dbname: str, ids: list[str], runs: int) -> list[str]:
    """What the design's own reads cost once a route asks only for what it shows: time and bytes, no drawing."""
    import psycopg
    lines = []
    with psycopg.connect(host=sock, port=5432, dbname=dbname, user=_work.db_user(), autocommit=True) as conn:
        for name, statements in QUERIES:
            times, size = [], 0
            for i in range(runs):
                began = time.perf_counter()
                with conn.transaction():
                    conn.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
                    got = [row for sql in statements for row in conn.execute(sql, {"gid": ids[i % len(ids)]}).fetchall()]
                times.append((time.perf_counter() - began) * 1000)
                size = sum(len(v) for row in got for v in row if isinstance(v, str))
            lines.append(f"| {name} | {percentile(times, 50):.1f}/{percentile(times, 95):.1f} | {size / 1000:.0f} |")
    return lines


def tables(results: list[tuple[str, str, str, dict]]) -> list[str]:
    """The report's two tables from [(board, code, page, {state: samples})]."""
    parts = ("read", "read cpu", "draw", "draw cpu", "send", "send cpu")
    lines = ["", "After a change, milliseconds as median/95th percentile:", "",
             "| board | path | page | read | read CPU | draw | draw CPU | send | send CPU | total | KB sent |", "|" + "---|" * 11]
    watched = []
    for board, code, page, states in results:
        got = states["after a change"]
        cells = [_cell([s[p] for s in got]) for p in parts]
        if percentile([s["draw"] for s in got], 50) > DRAW_WATCHED_MS:
            cells[2] += " (!)"
            watched.append(f"{page} on {board}, {code}")
        lines.append(f"| {board} | {code} | {page} | " + " | ".join(cells) + f" | {_cell([s['total'] for s in got])} | {percentile([s['kb'] for s in got], 50):.0f} |")
    lines += ["", "Drawing alone over 0.3 s (median): " + ("; ".join(watched) if watched else "no page"), "",
              "With nothing changed since the last request:", "", "| board | path | page | total | of it read | of it draw | KB sent |", "|" + "---|" * 7]
    for board, code, page, states in results:
        got = states["unchanged"]
        lines.append(f"| {board} | {code} | {page} | {_cell([s['total'] for s in got])} | {_cell([s['read'] for s in got])} | {_cell([s['draw'] for s in got])} | "
                     f"{percentile([s['kb'] for s in got], 50):.0f} |")
    return lines


def write_table(rows: list[tuple[str, str, list[dict]]]) -> list[str]:
    """Each operation by part, one at a time, from [(board, path, records)]."""
    lines = ["", "Writes, one at a time, milliseconds as median/90th percentile (total and server CPU: median/90th/worst):", "",
             "| board | path | operation | done | not done | lock wait | read | check | save/commit | reply | total | server CPU |", "|" + "---|" * 12]
    for board, path, records in rows:
        for op in _load.OPERATIONS:
            asked = [r for r in records if r["op"] == op]
            done = [r for r in asked if r["ok"]]
            cells = [f"{percentile([r[p] for r in done], 50):.1f}/{percentile([r[p] for r in done], 90):.1f}" if done else "-" for p in _load.PARTS]
            lines.append(f"| {board} | {path} | {op} | {len(done)} | {len(asked) - len(done)} | " + " | ".join(cells)
                         + f" | {_spread([r['total'] for r in done])} | {_spread([r['cpu'] for r in done])} |")
    return lines


def summary(reads: list[tuple[str, str, str, dict]], alone: list[tuple[str, str, list[dict]]], loaded: list[tuple]) -> list[str]:
    """One table, the paths side by side: every page and operation, alone and under each level of load."""
    cells: dict[tuple[str, str, str], dict[str, str]] = {}
    paths: list[str] = []

    def put(board: str, level: str, what: str, path: str, times: list[float], failed: int, seconds: float = 0.0) -> None:
        if path not in paths:
            paths.append(path)
        text = _spread(times) + (f", {len(times) / seconds:.1f}/s" if seconds else "") + (f", {failed} failed" if failed else "")
        cells.setdefault((board, level, what), {})[path] = text

    for board, path, page, states in reads:
        put(board, "one at a time", page, path, [s["total"] for s in states["after a change"]], 0)
    for board, path, records in alone:
        for op in _load.OPERATIONS:
            asked = [r for r in records if r["op"] == op]
            if asked:
                put(board, "one at a time", op, path, [r["total"] for r in asked if r["ok"]], sum(not r["ok"] for r in asked))
    for board, path, readers, writers, seconds, got, written in loaded:
        level = f"{readers} readers, {writers} writers"
        for page in ("board page", "item page"):
            put(board, level, page, path, [ms for name, ms, ok in got if name == page and ok], sum(1 for name, _ms, ok in got if name == page and not ok), seconds)
        for op in _load.OPERATIONS:
            asked = [r for r in written if r["op"] == op]
            if asked:
                put(board, level, op, path, [r["total"] for r in asked if r["ok"]], sum(not r["ok"] for r in asked), seconds)
    order = {key: n for n, key in enumerate(cells)}
    boards = list(dict.fromkeys(key[0] for key in cells))
    levels = list(dict.fromkeys(key[1] for key in cells))
    lines = ["", "Summary: milliseconds as median/90th percentile/worst (writes under load: with answers per second):", "",
             "| board | load | page or operation | " + " | ".join(paths) + " |", "|" + "---|" * (3 + len(paths))]
    for key in sorted(cells, key=lambda k: (boards.index(k[0]), levels.index(k[1]), order[k])):
        lines.append(f"| {key[0]} | {key[1]} | {key[2]} | " + " | ".join(cells[key].get(p, "-") for p in paths) + " |")
    return lines


@dataclasses.dataclass
class Measured:
    """Everything measured so far, and the file it is kept in."""
    out: Path
    reads: list = dataclasses.field(default_factory=list)       # (board, path, page, {state: samples})
    alone: list = dataclasses.field(default_factory=list)       # (board, path, write records)
    loaded: list = dataclasses.field(default_factory=list)      # (board, path, readers, writers, seconds, reads, write records)
    checks: list = dataclasses.field(default_factory=list)      # (board, path, lost, half-done, run again, not done)

    def keep(self) -> None:
        def bare(records: list[dict]) -> list[dict]:
            return [{k: v for k, v in r.items() if k not in ("why", "mark", "choice")} for r in records]
        doc = {"cpus": os.cpu_count(), "python": sys.version.split()[0],
               "page reads": [{"board": b, "path": c, "page": p, "samples": states} for b, c, p, states in self.reads],
               "writes alone": [{"board": b, "path": c, "writes": bare(records)} for b, c, records in self.alone],
               "under load": [{"board": b, "path": c, "readers": r, "writers": w, "seconds": s, "reads": [{"page": n, "ms": ms, "answered": ok} for n, ms, ok in got], "writes": bare(records)}
                              for b, c, r, w, s, got, records in self.loaded],
               "checks": [{"board": b, "path": c, "lost": lost, "half done": half, "run again": again, "not done": refused} for b, c, lost, half, again, refused in self.checks]}
        part = self.out.with_suffix(".part")
        part.write_text(json.dumps(doc), encoding="utf-8")
        os.replace(part, self.out)


def _refusals(work: Path, board: str, path: str, records: list[dict]) -> None:
    """What the server said about the writes it did not make (an invented board's words), kept in the work folder and not printed."""
    lines = [f"{board} {path} {r['op']}: " + " ".join(str(r["why"]).split()) + "\n" for r in records if not r["ok"]]
    if lines:
        with (work / "refusals.txt").open("a", encoding="utf-8") as out:
            out.writelines(lines)


def writing(work: Path, board: _work.Board, path: str, code: Path, member: str, database: tuple[str, ...], writes: int, clients: list[int], seconds: float, got: Measured, say) -> int:
    """One path's writes on a fresh private copy: alone, then each level of load, then the look for every write. → 1 when one is lost or half done."""
    name = board.root.name
    with _server(work, board, code, member, False, database, write=True) as (server, data):
        store = data / "board-data"
        targets = _load.Targets(store, member)
        chosen = targets.pages(20)
        urls = server.control("urls", ids=",".join(chosen))
        server.get("/", {"Accept": "text/html"})      # the process's first draw is not measured
        server.control("quiet")
        before = _load.counts(database[0], database[1]) if database else None
        say(f"writing on {name}, {path}: each operation alone ...")
        records = _load.alone(server, targets, writes)
        got.alone.append((name, path, list(records)))
        _refusals(work, name, path, records)
        got.keep()
        for readers, writers in _load.levels(clients):
            say(f"  {readers} readers and {writers} writers for {seconds:g} s ...")
            server.control("quiet")
            took, reads, written = _load.at_once(server, targets, [urls[g] for g in chosen], readers, writers, seconds, None if database else data)
            records += written
            got.loaded.append((name, path, readers, writers, took, reads, written))
            _refusals(work, name, path, written)
            got.keep()
        server.control("quiet")
        if database:
            lost, half = _load.check_database(database[0], database[1], before, records)
        else:
            lost, half = _load.check_files(store, data.parent / "state", targets.highest, records)
    refused = sum(not r["ok"] for r in records)
    got.checks.append((name, path, lost, half, sum(r["retries"] for r in records), refused))
    got.keep()
    return int(bool(lost or half))


def run(work: Path, boards: list[Path], codes: list[tuple[str, Path]], runs: int = 20, items: int = 20, member: str = _work.MEMBER, database: bool = True, load: bool = True,
        writes: int = 20, clients: tuple[int, ...] = (1, 5, 25), seconds: float = 60.0, say=print) -> int:
    """Measure every board with every checkout, then this checkout with the database. A part that fails is named and the others are still measured. → 1 when an import differed from its files, or a
    write was lost or half done; else 3 when a part was not measured."""
    if not boards or runs < 1:
        raise _work.Refused("there is no board to measure: run `synth` first, or give --board")
    if load and (writes < 1 or seconds <= 0 or not clients or min(clients) < 1):
        raise _work.Refused("--writes and --clients are 1 or more, and --seconds more than 0")
    read = [_work.board_at(work, b) for b in boards]
    for label, code in codes:
        if not (code / "stackshot/web/server.py").is_file():
            raise _work.Refused(f"--code {label}: {code} is no checkout of the board's code")
    got = Measured(work / ("results-" + "-".join(b.root.name for b in read) + ".json"))
    alone: list[str] = []
    missed: list[str] = []
    differed = 0

    @contextlib.contextmanager
    def part(what: str):
        try:
            yield
        except Exception as e:  # noqa: BLE001  (a refusal's words hold paths, counts and places only; another error's message can quote a board)
            missed.append(what)
            say(f"NOT MEASURED, {what}: " + (str(e) if isinstance(e, _work.Refused) else f"{e.__class__.__name__} at {_work.where(e)}"))

    def pages(board: _work.Board, path: str, code: Path, serving: tuple[str, ...]) -> None:
        for page, states in measure(work, board, code, member, runs, items, serving):
            got.reads.append((board.root.name, path, page, states))
            got.keep()

    say(f"machine: {os.cpu_count()} CPUs; python {sys.version.split()[0]}; {runs} requests a page and state, one at a time")
    for board in read:
        name = board.root.name
        written = load and (board.root / _synth.SYNTHETIC).is_file()
        if load and not written:
            say(f"{name} is not a generated board: nothing is written to it, so writes and load are not measured")
        for label, code in codes:
            say(f"measuring {name}, {label} ...")
            with part(f"pages of {name}, {label}"):
                pages(board, label, code, ())
            if written:
                with part(f"writes and load of {name}, {label}"):
                    differed |= writing(work, board, label, code, member, (), writes, list(clients), seconds, got, say)
        if not database:
            continue
        say(f"importing {name} ...")
        dbname, imported = database_name(board.root), False
        with part(f"the database of {name}"):
            report, bad = _work.check_board(work, board, dbname, member)
            for line in report:
                say(f"  {line}")
            differed |= bad
            imported = True
        if not imported:
            continue
        with part(f"the database of {name}"), _work.cluster(work) as sock:
            say(f"measuring {name}, database ...")
            serving = (sock, dbname, _work.db_user())
            with part(f"pages of {name}, database"):
                pages(board, "database", CHECKOUT, serving)
            with part(f"the database reads alone of {name}"):
                ids = [gid for gid, _path in _work.item_files(board.store)]
                alone += [f"| {name} " + ln for ln in queries_alone(sock, dbname, random.Random(2).sample(ids, min(items, len(ids))), runs)]
            if written:
                with part(f"writes and load of {name}, database"):
                    differed |= writing(work, board, "database", CHECKOUT, member, serving, writes, list(clients), seconds, got, say)
    for line in tables(got.reads):
        say(line)
    if alone:
        say("\nThe database reads alone, no drawing (milliseconds median/95th percentile):\n")
        say("| board | read | time | KB read |\n|---|---|---|---|")
        for line in alone:
            say(line)
    if got.alone:
        for line in write_table(got.alone):
            say(line)
    for line in summary(got.reads, got.alone, got.loaded):
        say(line)
    for board, path, lost, half, again, refused in got.checks:
        say(f"{board}, {path}: {lost} writes lost, {half} half done (both must be 0); {again} run again after a conflict; {refused} not done"
            + (f" (the reasons: {work / 'refusals.txt'})" if refused else ""))
    if missed:
        say("NOT MEASURED (each is explained above): " + "; ".join(missed))
    say(f"the measurements: {got.out} (`clean` removes it with the rest: copy it first)")
    return int(bool(differed)) or (3 if missed else 0)
