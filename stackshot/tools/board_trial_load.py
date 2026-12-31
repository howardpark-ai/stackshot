"""board_trial_load.py: writes, and many readers and writers at once, on a generated board (tools/board_trial.py `speed`).

The server it drives is board_trial_serve.py `--write` on a private copy inside the work folder. First each operation alone, then levels of concurrent readers and writers. Every write carries a mark
of its own, and after the run each acknowledged one is looked for: missing is a lost write, there without what belongs to it is a half-done one. Only numbers, ids and marks are kept; a write is
never made on a board that is not a generated one."""
from __future__ import annotations

import http.client
import json
import os
import random
import secrets
import subprocess
import threading
import time
from pathlib import Path

from stackshot.tools import board_trial_synth as _synth
from stackshot.tools import board_trial_work as _work

OPERATIONS = ("update", "create", "complete", "answer")
MIX = ("update", "update", "update", "create", "update", "complete", "update", "answer", "update", "create")      # what each writer does, over and over
PARTS = ("lock", "read", "check", "save", "reply")
COMMIT_EVERY_S = 5.0      # how often the files' changes are committed while writers run, as the server's export does after writes
READ_TIMEOUT_S, WRITE_TIMEOUT_S = 60.0, 120.0


def levels(clients: list[int]) -> list[tuple[int, int]]:
    """(readers, writers): each number of clients, a writer for every five of them; then five times the most readers with the same writers."""
    most = max(clients)
    return [(c, max(1, c // 5)) for c in clients] + [(5 * most, max(1, most // 5))]


def _documents(store: Path):
    for gid, path in _work.item_files(store):
        doc = _work.parsed(path.read_bytes())
        if isinstance(doc, dict):
            yield gid, doc


class Targets:
    """The items each operation is made on. A close and an answer use an item up; an update goes round; a create makes its own. Safe to call from several threads."""

    def __init__(self, store: Path, member: str) -> None:
        plain, decisions, self.highest = [], [], 0
        for gid, doc in _documents(store):
            self.highest = max(self.highest, int(gid[1:]))
            meta = doc.get("metadata") or {}
            if doc.get("status") != "open":
                continue
            if "decision" in (meta.get("needs") or []) and meta.get("options"):
                decisions.append((gid, meta["options"][0]["label"]))
            elif (not meta.get("after") and str(meta.get("mover") or "").startswith("builder-") and any(s.get("status") == "open" for s in meta.get("steps") or [])):
                plain.append((gid, meta["mover"]))
        rng = random.Random(3)
        rng.shuffle(plain)
        rng.shuffle(decisions)
        cut = max(1, len(plain) // 3)
        self.closing, self.updating, self.asked = plain[:cut], plain[cut:], decisions
        if not self.updating:
            raise _work.Refused("the board holds too few open items to write on")
        self.member, self.turn, self.lock = member, 0, threading.Lock()

    def pages(self, count: int) -> list[str]:
        """Ids of items that are written, for their pages to be read meanwhile."""
        return [gid for gid, _mover in self.updating[:count]]

    def next(self, op: str) -> tuple[str, dict, str] | None:
        """(operation, arguments, mark) of the next write; None when no item is left for it."""
        mark = "q" + secrets.token_hex(6)
        with self.lock:
            if op == "update":
                gid, mover = self.updating[self.turn % len(self.updating)]
                self.turn += 1
                return op, {"item_id": gid, "sender": mover, "happened": f"Load run line {mark}"}, mark
            if op == "create":
                return op, {"subject": f"Invented load task {mark}", "description": "- Goal: The invented load task is done.\n- one invented line of the load run.",
                            "project": "projects/area-0", "sender": "builder-0", "mover": "builder-0", "next": "builder-0: run the invented step"}, mark
            if op == "complete" and self.closing:
                gid, mover = self.closing.pop()
                return op, {"item_id": gid, "sender": mover, "outcome": "done", "reason": f"The invented work reached its end state {mark}", "outcome_text": "- The invented work is done"}, mark
            if op == "answer" and self.asked:
                gid, label = self.asked.pop()
                return op, {"item_id": gid, "choice": label}, mark
        return None


def write(server, targets: Targets, asked: tuple[str, dict, str]) -> dict:
    """Make one write and say what it cost, in milliseconds. `unknown`: no reply came, so whether it was made cannot be told."""
    op, args, mark = asked
    record = {"op": op, "gid": args.get("item_id", ""), "mark": mark, "choice": args.get("choice", ""), "ok": False, "unknown": False, "why": "", "retries": 0, "total": 0.0, "cpu": 0.0,
              **dict.fromkeys(PARTS, 0.0)}
    began = time.perf_counter()
    try:
        got = server.post("/__trial/call", {"op": op, "args": args, "member": targets.member}, WRITE_TIMEOUT_S)
    except (OSError, ValueError, http.client.HTTPException) as e:
        record.update(unknown=True, why=e.__class__.__name__, total=(time.perf_counter() - began) * 1000)
        return record
    total = (time.perf_counter() - began) * 1000
    record.update({k: got[k] for k in ("ok", "why", "retries", "cpu", "lock", "read", "check", "save")}, total=total, reply=max(0.0, total - got["handler"]))
    return record


def alone(server, targets: Targets, count: int) -> list[dict]:
    """Each operation `count` times, one at a time, with nothing else asked of the server."""
    out = []
    for op in OPERATIONS:
        for _ in range(count):
            asked = targets.next(op)
            if asked is None:
                break
            out.append(write(server, targets, asked))
    return out


def commit(data: Path) -> None:
    """Commit what the writes changed, as the server's export would. A commit that fails leaves them for the next."""
    base = ["git", "-C", str(data), "-c", f"core.hooksPath={os.devnull}", "-c", "commit.gpgsign=false"]
    for args in (["add", "-A"], ["commit", "-q", "-m", "writes"]):
        subprocess.run([*base, *args], capture_output=True, env=_synth._git_env(), timeout=600)


def at_once(server, targets: Targets, pages: list[str], readers: int, writers: int, seconds: float, data: Path | None) -> tuple[float, list[tuple[str, float, bool]], list[dict]]:
    """`readers` ask the board page and item pages and `writers` write, each again as soon as it is answered, for `seconds`: (seconds it took until all were answered, reads as
    (page, milliseconds, answered), writes). `data`: the files' repository, committed every few seconds."""
    stop = threading.Event()
    reads: list[tuple[str, float, bool]] = []
    written: list[dict] = []

    def read(first: int) -> None:
        n = first
        while not stop.is_set():
            name, path = ("board page", "/") if n % 2 == 0 else ("item page", pages[(n // 2) % len(pages)])
            n += 1
            began = time.perf_counter()
            try:
                status = server.get(path, {"Accept": "text/html", "Accept-Encoding": "gzip"}, READ_TIMEOUT_S)[0]
            except (OSError, http.client.HTTPException):
                status = 0
            reads.append((name, (time.perf_counter() - began) * 1000, status == 200))

    def put(first: int) -> None:
        n = first
        while not stop.is_set():
            asked = targets.next(MIX[n % len(MIX)]) or targets.next("update")
            n += 1
            written.append(write(server, targets, asked))

    threads = [threading.Thread(target=read, args=(i,), daemon=True) for i in range(readers)] + [threading.Thread(target=put, args=(i,), daemon=True) for i in range(writers)]
    began = time.monotonic()
    try:
        for thread in threads:
            thread.start()
        while (left := began + seconds - time.monotonic()) > 0:
            time.sleep(min(COMMIT_EVERY_S, left))
            if data is not None:
                commit(data)
    finally:
        stop.set()      # a run that is being stopped waits for nobody: the server goes, and the threads end with this process
    for thread in threads:
        thread.join(timeout=WRITE_TIMEOUT_S + 30)
    return time.monotonic() - began, reads, written


# ---------------------------------------------------------------- was every write kept, and whole

def check_files(store: Path, state: Path, targets_highest: int, written: list[dict]) -> tuple[int, int]:
    """(lost, half-done) writes among the acknowledged ones, on the files."""
    made = [w for w in written if w["ok"]]
    docs = dict(_documents(store))
    subjects = [str(doc.get("subject") or "") for gid, doc in docs.items() if int(gid[1:]) > targets_highest]
    landed = _work.parsed((state / "landed.json").read_bytes()) if (state / "landed.json").is_file() else None
    closes = (landed or {}).get("closes") or {}
    lost = half = 0
    for w in made:
        doc = docs.get(w["gid"]) or {}
        meta = doc.get("metadata") or {}
        if w["op"] == "update":
            lost += not any(w["mark"] in str(line.get("text")) for line in meta.get("timeline") or [])
        elif w["op"] == "create":
            found = sum(w["mark"] in subject for subject in subjects)
            lost += found == 0
            half += found > 1
        elif w["op"] == "complete":
            if doc.get("status") != "completed":
                lost += 1
            else:
                half += w["gid"] not in closes
        elif not any(a.get("kind") == "decision" and a.get("choice") == w["choice"] for a in meta.get("answers") or []):
            lost += 1
        else:
            half += "decision" in (meta.get("needs") or [])
    half += sum(1 for _gid, path in _work.item_files(store) if not isinstance(_work.parsed(path.read_bytes()), dict))
    return lost, half


def _connect(sock: str, dbname: str):
    """By the driver itself: the board's connector reads a config at import, and this process names none."""
    import psycopg
    return psycopg.connect(host=sock, port=5432, dbname=dbname, user=_work.db_user(), autocommit=True)


def counts(sock: str, dbname: str) -> tuple[int, int, int]:
    """(board revision, item versions, outbox rows)."""
    with _connect(sock, dbname) as conn:
        return conn.execute("SELECT (SELECT rev FROM board), (SELECT count(*) FROM item_versions), (SELECT count(*) FROM outbox)").fetchone()


def check_database(sock: str, dbname: str, before: tuple[int, int, int], written: list[dict]) -> tuple[int, int]:
    """(lost, half-done) writes among the acknowledged ones, on the database. Each committed write moves the revision, adds one version and one outbox row, so the three together also show a write
    that was made in part."""
    made = [w for w in written if w["ok"]]
    unknown = sum(w["unknown"] for w in written)
    lost = half = 0
    with _connect(sock, dbname) as conn:
        for w in made:
            if w["op"] == "create":
                found = conn.execute("SELECT count(*) FROM items WHERE strpos(doc ->> 'subject', %s) > 0", (w["mark"],)).fetchone()[0]
                lost += found == 0
                half += found > 1
                continue
            row = conn.execute("SELECT uid, doc::text, status FROM items WHERE gid = %s", (w["gid"],)).fetchone()
            if row is None:
                lost += 1
                continue
            uid, text, status = row
            meta = json.loads(text).get("metadata") or {}
            latest = conn.execute("SELECT doc::text FROM item_versions WHERE uid = %s ORDER BY seq DESC LIMIT 1", (uid,)).fetchone()
            half += latest is None or latest[0] != text
            if w["op"] == "update":
                lost += not any(w["mark"] in str(line.get("text")) for line in meta.get("timeline") or [])
                continue
            kind = "landed" if w["op"] == "complete" else "pending_answer"
            beside = conn.execute("SELECT count(*) FROM records WHERE kind = %s AND key LIKE %s", (kind, f"{uid}:w%")).fetchone()[0]
            kept = status == "completed" if w["op"] == "complete" else any(a.get("kind") == "decision" and a.get("choice") == w["choice"] for a in meta.get("answers") or [])
            lost += not kept
            half += kept and not beside
    for was, now in zip(before, counts(sock, dbname), strict=True):
        more = now - was
        if not len(made) <= more <= len(made) + unknown:
            half += abs(more - len(made))
    return lost, half
