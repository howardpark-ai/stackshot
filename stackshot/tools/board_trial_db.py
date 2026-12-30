"""board_trial_db.py: the importer of one copied board into a board database, and the compare of that database against the files (tools/board_trial.py `check`; docs/design/010-board-database.md).

Every kind that moves with items is imported and compared: items with their columns and dates, their versions from the store's git, translations, the For you, Landed, pending answer, page debt,
held line and recheck records, the next id and issue map, canvas records with their decision blocks, and page dates. A row that names an item holds its uid. The compare reads the files again and
the database back. What it reports is counts and item ids, never anything a file holds.

Imported only after the environment names a scratch config (board_trial_work.scratch_instance): the dates come from the code that works them out today (service/item_times.py)."""
from __future__ import annotations

import datetime
import json
import re
import time
from pathlib import Path
from typing import Any

from stackshot.registry import connect as _regdb
from stackshot.registry import db as _migrations
from stackshot.service import decision_block as _decision
from stackshot.service import item_times as _item_times
from stackshot.tools import board_trial_work as _work

# kind -> (file under state/, the containers whose entries become rows; None: the document itself; "*": every object one level down)
STATE_FILES: dict[str, tuple[str, tuple[str | None, ...]]] = {
    "for_you": ("for-you.json", ("rows", "keys")),
    "landed": ("landed.json", ("closes",)),
    "pending_answer": ("answers.json", (None,)),
    "page_debt": ("ledger.json", ("*",)),
    "held_line": ("handback-held.json", (None,)),
    "recheck": ("recheck.json", ("pending", "later")),
}
QUEUE = ("recheck_queue", "recheck-queue.jsonl")
COLUMNS = ("status", "project", "mover", "needs", "due", "priority", "test", "issue", "after_uids", "row", "updated_at", "created_at", "completed_at", "progressed_at", "confirmed_at",
           "created_by", "written_by")


# ---------------------------------------------------------------- reading the files

def _text(path: Path) -> str | None:
    """The file's text, None when there is none or it is not utf-8."""
    try:
        return path.read_bytes().decode("utf-8")
    except (OSError, UnicodeDecodeError):
        return None


def _object(text: str | None) -> dict | None:
    value = _work.parsed(text) if text is not None else None
    return value if isinstance(value, dict) else None


def _at(value: object) -> datetime.datetime | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or value <= 0:
        return None
    try:
        return datetime.datetime.fromtimestamp(float(value), datetime.timezone.utc)
    except (OverflowError, OSError, ValueError):
        return None


def _str(value: object) -> str | None:
    return (value.replace("\x00", "") or None) if isinstance(value, str) else None


def _day(value: object) -> datetime.date | None:
    try:
        return datetime.date.fromisoformat(str(value)[:10])
    except ValueError:
        return None


def _strings(value: object) -> list[str]:
    values = value if isinstance(value, list) else [value]
    return [v.replace("\x00", "") for v in values if isinstance(v, str) and v]


def _own_time(doc: dict) -> float:
    return max((float(v) for v in (doc.get("updated"), doc.get("confirmed")) if isinstance(v, (int, float)) and not isinstance(v, bool)), default=0.0)


class Files:
    """One read of the copy: what the database should hold. `unreadable` counts the files (and versions) that hold no usable document, `items` named where one is an item's."""

    def __init__(self, board: _work.Board, now: float):
        self.board, self.now = board, now
        self.unreadable: list[str] = []
        self.orphan_versions = 0
        self.docs: dict[str, str] = {}
        parsed: dict[str, dict] = {}
        for gid, path in _work.item_files(board.store):
            text = _text(path)
            doc = _object(text)
            if doc is None:
                self.unreadable.append(gid)
                continue
            self.docs[gid], parsed[gid] = text, doc
        self.parsed = parsed
        self.uid = {gid: n for n, gid in enumerate(parsed, 1)}
        self.map = _object(_text(board.store / "github.json"))
        aliases = (self.map or {}).get("aliases")
        self.aliases = {str(old): str(new) for old, new in aliases.items() if str(new) in self.uid} if isinstance(aliases, dict) else {}
        issues = (self.map or {}).get("issues")
        self.issues = {str(g): n for g, n in issues.items() if str(g) in self.uid and type(n) is int and 0 < n < 2**31} if isinstance(issues, dict) else {}
        self.versions = self._versions()
        self.open_uids = {self.uid[g] for g, d in parsed.items() if d.get("status") != "completed"}
        self.columns = {gid: self._columns(gid, doc) for gid, doc in parsed.items()}

    def resolve(self, name: object) -> int:
        """The uid of the item `name` names (its id, an old id, or its bare number), 0 for none."""
        if not isinstance(name, str):
            return 0
        name = name.strip()
        for candidate in ([f"{letter}{name}" for letter in "sgl"] if name.isdigit() else [name]):
            found = self.uid.get(self.aliases.get(candidate, candidate))
            if found:
                return found
        return 0

    def _versions(self) -> dict[str, list[tuple[float, str | None, str]]]:
        """{id: [(time, writer, text)]} from the store's git, oldest first, then the file on disk when git does not hold it yet. A version under an old id belongs to the item."""
        prefix, commits = _work.history(self.board.store)
        wanted, meta = [], []
        for sha, ct, rels in commits:
            for rel in rels:
                folder, _, name = rel.partition("/")
                if len(folder) != 1 or not name.endswith(".json") or not name[:-5].isdigit():
                    continue
                gid = f"{folder}{name[:-5]}"
                gid = self.aliases.get(gid, gid)
                if gid not in self.uid:
                    self.orphan_versions += 1
                    continue
                wanted.append(f"{sha}:{prefix}{rel}")
                meta.append((gid, ct))
        out: dict[str, list[tuple[float, str | None, str]]] = {gid: [] for gid in self.uid}
        for (gid, ct), blob in zip(meta, _work.blobs(self.board.store, wanted), strict=True):
            if blob is None:
                continue      # the commit removed the file (a re-key)
            text = blob.decode("utf-8", "replace")
            doc = _object(text)
            if doc is None:
                self.unreadable.append(gid)
                continue
            out[gid].append((_own_time(doc) or float(ct), _str(doc.get("written_by")), text))
        for gid, doc in self.parsed.items():
            if not out[gid] or _work.parsed(out[gid][-1][2]) != doc:
                out[gid].append((_own_time(doc) or (self.board.store / gid[0] / f"{gid[1:]}.json").stat().st_mtime, _str(doc.get("written_by")), self.docs[gid]))
        return out

    def _columns(self, gid: str, doc: dict) -> dict[str, Any]:
        meta = doc.get("metadata") if isinstance(doc.get("metadata"), dict) else {}
        after = [uid for uid in (self.resolve(a) for a in _strings(meta.get("after"))) if uid]
        times = _item_times.of(gid, self.now, self.board.store)
        first = _object(self.versions[gid][0][2]) or {}
        return {"status": _str(doc.get("status")) or "open", "project": _str(meta.get("project")), "mover": _str(meta.get("mover")), "needs": _strings(meta.get("needs")),
                "due": _day(meta.get("due")), "priority": _str(meta.get("priority")), "test": meta.get("test") is True, "issue": self.issues.get(gid), "after_uids": after,
                "row": {"after_open": [u for u in after if u in self.open_uids]}, "updated_at": _at(doc.get("updated")), "created_at": _at(times.created), "completed_at": _at(times.completed),
                "progressed_at": _at(times.progress), "confirmed_at": _at(times.confirmed), "created_by": _str(first.get("written_by")) or _str(first.get("filed_by")),
                "written_by": _str(doc.get("written_by"))}

    # ---- the other moving kinds

    def translations(self):
        """(language, file name without .json, text) of every stored translation file."""
        root = self.board.state / "translations"
        for folder in sorted(p for p in root.glob("*") if p.is_dir()):
            for path in sorted(folder.glob("*.json")):
                yield folder.name, path.stem, _text(path)

    def canvases(self):
        """(number, record text, uids of the items it names, its current page's decision blocks) of every canvas record."""
        for folder in sorted((self.board.state / "canvas").glob("*")):
            path = folder / "canvas.json"
            if not (folder.name.isdigit() and int(folder.name) < 2**31 and path.is_file()):
                continue
            text = _text(path)
            rec = _object(text)
            if rec is None:
                self.unreadable.append(f"canvas {int(folder.name)}")
                continue
            also = rec.get("also") if isinstance(rec.get("also"), list) else []
            items = list(dict.fromkeys(uid for uid in (self.resolve(n) for n in (rec.get("item"), *also)) if uid))
            current = rec.get("current") if isinstance(rec.get("current"), dict) else {}
            sha = str(current.get("sha256") or "")
            page = _text(folder / f"{sha}.html") if len(sha) == 64 and sha.isalnum() else None
            blocks = [{"item": b["item"], "uid": self.resolve(b["item"]), "options": b["options"]} for b in _decision.blocks(page)] if page is not None else []
            yield int(folder.name), text, items, blocks

    def _item_of(self, name: object, value: object) -> int:
        """The uid of the item a record is about, 0 for none."""
        names: list[object] = []
        if isinstance(name, str):
            names += [name.split("|")[0], name.split(":")[0], name.split(":")[-1]]      # "<id>|<write>", "<id>:<kind>:...", "close:<id>"
        if isinstance(value, dict):
            names += [value.get("gid"), value.get("item")]
            triggers = value.get("triggers")
            if isinstance(triggers, dict):
                names += [t.get("gid") for t in triggers.values() if isinstance(t, dict)]
        return next((uid for uid in (self.resolve(n) for n in names if isinstance(n, str) and not n.isdigit()) if uid), 0)

    def split(self, doc: dict, containers: tuple[str | None, ...]) -> tuple[dict, list[tuple[int, dict]]]:
        """(the document with its containers emptied, [(uid, part)]): `join` of the two is the document again."""
        rest = {k: v for k, v in doc.items()} if containers != (None,) else {}
        parts: list[tuple[int, dict]] = []
        for container in containers:
            if container is None:
                parts += [(self._item_of(k, v), {"path": None, "name": k, "value": v}) for k, v in doc.items()]
            elif container == "*":
                for path, inner in doc.items():
                    if isinstance(inner, dict):
                        rest[path] = {}
                        parts += [(self._item_of(k, v), {"path": path, "name": k, "value": v}) for k, v in inner.items()]
            elif isinstance(doc.get(container), dict):
                rest[container] = {}
                parts += [(self._item_of(k, v), {"path": container, "name": k, "value": v}) for k, v in doc[container].items()]
            elif isinstance(doc.get(container), list):
                rest[container] = []
                parts += [(self._item_of(None, v), {"path": container, "name": i, "value": v}) for i, v in enumerate(doc[container])]
        return rest, parts

    def state_docs(self):
        """(kind, the parsed document of its state file) of each that is there; one that holds no object is counted as unreadable."""
        for kind, (name, _containers) in STATE_FILES.items():
            if not (self.board.state / name).is_file():
                continue
            doc = _object(_text(self.board.state / name))
            if doc is None:
                self.unreadable.append(name)
                continue
            yield kind, doc

    def queue(self) -> list[str]:
        text = _text(self.board.state / QUEUE[1])
        return [ln for ln in text.split("\n") if ln] if text else []

    def next_id(self) -> int:
        text = (_text(self.board.store / "next-id") or "").strip()
        return int(text) if text.isdigit() else 1

    def page_times(self) -> dict[str, int]:
        """{page path: time of the last commit that changed it} of the pages repository."""
        pages = self.board.pages
        out: dict[str, int] = {}
        if pages is None or not (pages / ".git").is_dir() or not _work.has_head(pages):
            return out
        log = _work.git(pages, "log", "--format=%x01%ct", "--name-only").decode("utf-8", "replace")
        for chunk in log.split("\x01")[1:]:
            ct, _, names = chunk.partition("\n")
            for name in names.split("\n"):
                if name and name not in out and (pages / name).is_file():      # newest first: the first time seen is the last change
                    out[name] = int(ct)
        return out


def join(rest: dict, parts: list[dict]) -> dict:
    """The document a state file held, from the emptied one and its parts in order."""
    doc = json.loads(json.dumps(rest))
    for part in parts:
        target = doc if part["path"] is None else doc[part["path"]]
        if isinstance(target, list):
            target.append(part["value"])
        else:
            target[part["name"]] = part["value"]
    return doc


def _dump(value: object) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True)


# ---------------------------------------------------------------- the database

def connect(sock: str, dbname: str):
    return _regdb.connect_peer(sock, dbname, user=_work.db_user())


def create(sock: str, dbname: str) -> None:
    """A new, empty board database under `dbname`, its schema applied."""
    if not re.fullmatch(r"[a-z][a-z0-9_]{0,50}", dbname):
        raise _work.Refused("a database's name is lowercase letters, digits and _, starting with a letter")
    with connect(sock, "postgres") as conn:
        conn.execute(f'DROP DATABASE IF EXISTS "{dbname}"')
        conn.execute(f'CREATE DATABASE "{dbname}"')
    with connect(sock, dbname) as conn:
        _migrations.apply_migrations(conn, _migrations.BOARD_DIR)


def load(conn, files: Files) -> None:
    """Write what `files` read into an empty board database, in one transaction."""
    with conn.transaction():
        cur = conn.cursor()
        cur.execute("UPDATE board SET rev = rev + 1, next_id = %s", (files.next_id(),))
        names = ", ".join(f'"{c}"' for c in COLUMNS)
        marks = ", ".join("%s::json" if c == "row" else "%s" for c in COLUMNS)
        cur.executemany(f"INSERT INTO items (uid, gid, doc, {names}) VALUES (%s, %s, %s::json, {marks})",
                        [(files.uid[gid], gid, text, *(json.dumps(files.columns[gid][c]) if c == "row" else files.columns[gid][c] for c in COLUMNS)) for gid, text in files.docs.items()])
        if files.uid:
            cur.execute("SELECT setval(pg_get_serial_sequence('items', 'uid'), %s)", (len(files.uid),))
        cur.executemany("INSERT INTO item_alias (alias, uid) VALUES (%s, %s)", [(old, files.uid[new]) for old, new in files.aliases.items()])
        cur.executemany("INSERT INTO item_versions (uid, rev, at, writer, doc) VALUES (%s, 1, %s, %s, %s::json)",
                        [(files.uid[gid], _at(at), writer, text) for gid, versions in files.versions.items() for at, writer, text in versions])
        for lang, name, text in files.translations():
            if _object(text) is None:
                files.unreadable.append(f"translation {lang}/{name}" if name in files.uid else f"translation in {lang}")
                continue
            if name in files.uid:
                cur.execute("INSERT INTO item_text (uid, lang, doc, rev) VALUES (%s, %s, %s::json, 1)", (files.uid[name], lang, text))
            else:      # a canvas's words, or a file left under an old id
                cur.execute("INSERT INTO records (kind, key, doc, rev) VALUES ('translation_file', %s, %s::json, 1)", (f"{files.resolve(name)}:{lang}/{name}", text))
        records: list[tuple[str, str, str]] = []
        for kind, doc in files.state_docs():
            rest, parts = files.split(doc, STATE_FILES[kind][1])
            records.append((kind, "0:rest", json.dumps(rest, ensure_ascii=False)))
            records += [(kind, f"{uid}:{n:08d}", json.dumps(part, ensure_ascii=False)) for n, (uid, part) in enumerate(parts)]
        for n, line in enumerate(files.queue()):
            entry = _object(line) or {}
            records.append((QUEUE[0], f"{files.resolve(entry.get('gid'))}:{n:08d}", json.dumps({"line": line}, ensure_ascii=False)))
        if files.map is not None:
            rest = dict(files.map)
            for field, held in (("issues", files.issues), ("aliases", files.aliases)):
                if isinstance(rest.get(field), dict):
                    rest[field] = {k: v for k, v in rest[field].items() if str(k) not in held}
            records.append(("issue_map", "0:rest", json.dumps(rest, ensure_ascii=False)))
        cur.executemany("INSERT INTO records (kind, key, doc, rev) VALUES (%s, %s, %s::json, 1)", records)
        cur.executemany("INSERT INTO canvases (number, doc, items, decision, rev) VALUES (%s, %s::json, %s, %s::json, 1)",
                        [(number, text, items, json.dumps(blocks, ensure_ascii=False)) for number, text, items, blocks in files.canvases()])
        cur.executemany("INSERT INTO page_times (path, changed_at) VALUES (%s, %s)", [(path, _at(ct)) for path, ct in files.page_times().items()])


def _same(a: object, b: object) -> bool:
    if isinstance(a, datetime.datetime) and isinstance(b, datetime.datetime):
        return abs((a - b).total_seconds()) < 0.001
    return a == b


def _ids(gids, limit: int = 50) -> str:
    gids = sorted(set(gids), key=lambda g: (g[:1], int(g[1:]) if g[1:].isdigit() else 0, g))
    return ", ".join(gids[:limit]) + (f" and {len(gids) - limit} more" if len(gids) > limit else "")


def compare(conn, files: Files) -> tuple[list[str], bool]:
    """(the report's lines, whether anything differs): the database read back against the files. Counts and item ids only."""
    lines: list[str] = []
    bad = False

    def say(kind: str, in_files: int, in_db: int, differ: int, which: str = "") -> None:
        nonlocal bad
        bad = bad or bool(differ) or in_files != in_db
        lines.append(f"{kind}: {in_files} in the files, {in_db} in the database, {differ} differ" + (f" ({which})" if which else ""))

    gid_of = dict(conn.execute("SELECT uid, gid FROM items").fetchall())
    names = ", ".join(f'"{c}"' for c in COLUMNS)
    rows = {r[0]: r[1:] for r in conn.execute(f"SELECT gid, doc::text, {names} FROM items").fetchall()}
    fields: dict[str, list[str]] = {}
    for gid, text in files.docs.items():
        row = rows.get(gid)
        if row is None:
            fields[gid] = ["missing"]
            continue
        differ = ["doc"] if row[0] != text else []
        differ += [c for c, got in zip(COLUMNS, row[1:], strict=True) if not _same(files.columns[gid][c], got)]
        if differ:
            fields[gid] = differ
    fields.update({gid: ["no file"] for gid in rows.keys() - files.docs.keys()})
    say("items", len(files.docs), len(rows), len(fields))
    for gid in sorted(fields, key=lambda g: (g[:1], int(g[1:]))):
        lines.append(f"  item {gid}: {', '.join(fields[gid])}")

    held: dict[str, list[str]] = {}
    for uid, text in conn.execute("SELECT uid, doc::text FROM item_versions ORDER BY uid, seq").fetchall():
        held.setdefault(gid_of.get(uid, "?"), []).append(text)
    wrong = [gid for gid in files.docs if [t for _a, _w, t in files.versions[gid]] != held.get(gid, [])]
    say("versions", sum(len(v) for v in files.versions.values()), sum(len(v) for v in held.values()), len(wrong), _ids(wrong) if wrong else "")

    texts = {(gid_of.get(uid), lang): text for uid, lang, text in conn.execute("SELECT uid, lang, doc::text FROM item_text").fetchall()}
    for key, text in conn.execute("SELECT key, doc::text FROM records WHERE kind = 'translation_file'").fetchall():
        lang, _, name = key.partition(":")[2].partition("/")
        texts[(name, lang)] = text
    want = {(name, lang): text for lang, name, text in files.translations()}
    wrong = [k for k in want.keys() | texts.keys() if want.get(k) != texts.get(k)]
    say("translations", len(want), len(texts), len(wrong), _ids(g for g, _l in wrong if g in files.uid))

    alias_rows = {alias: gid_of.get(uid) for alias, uid in conn.execute("SELECT alias, uid FROM item_alias").fetchall()}
    stored: dict[str, dict[int, tuple[str, dict]]] = {}
    rests: dict[str, dict] = {}
    for kind, key, text in conn.execute("SELECT kind, key, doc::text FROM records WHERE kind <> 'translation_file'").fetchall():
        uid, _, n = key.partition(":")
        if n == "rest":
            rests[kind] = json.loads(text)
        else:
            stored.setdefault(kind, {})[int(n)] = (uid, json.loads(text))
    docs = dict(files.state_docs())
    for kind, (_name, containers) in STATE_FILES.items():
        doc = docs.get(kind)
        parts = files.split(doc, containers)[1] if doc is not None else []
        got = stored.get(kind, {})
        differ = [n for n, (uid, part) in enumerate(parts) if n not in got or got[n][0] != str(uid) or _dump(got[n][1]) != _dump(part)]
        whole = (kind in rests) == (doc is not None)
        if whole and doc is not None:
            whole = _dump(join(rests[kind], [got[n][1] for n in sorted(got)])) == _dump(doc)
        say(kind, len(parts), len(got), len(differ) or (0 if whole else 1), _ids(gid_of[parts[n][0]] for n in differ if parts[n][0] in gid_of))
    queue = files.queue()
    got = stored.get(QUEUE[0], {})
    differ = [n for n, line in enumerate(queue) if n not in got or got[n][1]["line"] != line]
    say(QUEUE[0], len(queue), len(got), len(differ))

    next_id = conn.execute("SELECT next_id FROM board").fetchone()[0]
    say("next id", 1, 1, int(next_id != files.next_id()))
    rebuilt = None
    if "issue_map" in rests:
        rebuilt = dict(rests["issue_map"])
        issues = {gid: n for gid, n in conn.execute("SELECT gid, issue FROM items WHERE issue IS NOT NULL").fetchall()}
        for field, more in (("issues", issues), ("aliases", alias_rows)):
            if isinstance(rebuilt.get(field), dict):
                rebuilt[field] = {**rebuilt[field], **more}
    say("issue map", int(files.map is not None), int(rebuilt is not None), int(files.map is not None and rebuilt is not None and _dump(rebuilt) != _dump(files.map)))

    canvases = {n: (text, items, json.loads(decision)) for n, text, items, decision in conn.execute("SELECT number, doc::text, items, decision::text FROM canvases").fetchall()}
    want_canvases = {n: (text, items, blocks) for n, text, items, blocks in files.canvases()}
    wrong = [n for n in want_canvases.keys() | canvases.keys() if want_canvases.get(n) != canvases.get(n)]
    say("canvases", len(want_canvases), len(canvases), len(wrong), ", ".join(f"canvas {n}" for n in sorted(wrong)[:50]))

    pages = {path: int(at.timestamp()) for path, at in conn.execute("SELECT path, changed_at FROM page_times").fetchall()}
    want_pages = files.page_times()
    say("page dates", len(want_pages), len(pages), sum(1 for p in want_pages.keys() | pages.keys() if want_pages.get(p) != pages.get(p)))

    unreadable = sorted(set(files.unreadable))
    if unreadable:
        bad = True
        lines.append(f"unreadable, so not imported: {len(unreadable)} ({', '.join(unreadable[:50])})")
    if files.orphan_versions:
        lines.append(f"versions in git of items the store no longer holds, not imported: {files.orphan_versions}")
    return lines, bad


def check(sock: str, board: _work.Board, dbname: str) -> tuple[list[str], bool]:
    """Import the board into a new database and compare it item by item: (the report's lines, whether anything differs)."""
    now = time.time()
    create(sock, dbname)
    began = time.monotonic()
    files = Files(board, now)
    with connect(sock, dbname) as conn:
        load(conn, files)
        conn.execute("ANALYZE")
        took = time.monotonic() - began
        size = conn.execute("SELECT pg_database_size(current_database())").fetchone()[0]
        lines, bad = compare(conn, files)
    lines.append(f"import: {took:.1f} s; database size: {size / 1e6:.1f} MB")
    lines.append("result: DIFFERENCE" if bad else "result: no difference")
    return lines, bad
