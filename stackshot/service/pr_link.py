"""pr_link.py: a pull request ties itself to its item, with no builder write.

A pull request of the repository itself (not a fork's) whose body holds an item's public-safe name on a line of its own, or whose head branch ends with it, (model/pr_ref.py: `bx-` and eight characters; the item's `get` shows it) is
anchored to that item by the server: the anchor the item would otherwise wait for a session to add. From then on the merge tie (model/merge_tie.py, `ANCHORED`) and the green-pull-request
check treat the pull request as the item's, so the item follows its merge. The pass is `service/green_tick.py`'s, over the open pull requests it already reads, so it adds no GitHub call.

Why the name and not `board#N`: a public repository refuses a board id in a pull request's text and a branch name. Why only a branch of the repository itself: in a public repository anyone can
open a pull request whose body quotes another pull request's name, and that must not put their pull request on the item. The key that makes the names is the server's (`secrets/pr-ref.key`)."""
from __future__ import annotations

import os
import secrets
import sys
import tempfile
import threading
import time
from typing import Any

from stackshot.anchors import anchor_scope as _ascope
from stackshot.anchors import anchors as _anc
from stackshot.core import config as _cfg
from stackshot.model import pr_ref as _ref
from stackshot.service import watching as _watching
from stackshot.service import writes as _writes
from stackshot.service.store import _load
from stackshot.waits import stall as _stall
from stackshot.model.item import is_open

BY = "server"
_KEY_LOCK = threading.Lock()


def _read(p: Any) -> bytes | None:
    """The key in the file: 64 hex characters (32 bytes); None for a missing, empty or malformed file."""
    try:
        t = p.read_text(encoding="utf-8").strip()
    except (OSError, ValueError):      # ValueError: bytes that are not UTF-8
        return None
    if len(t) != 64:
        return None
    try:
        return bytes.fromhex(t)
    except ValueError:
        return None


def key(create: bool = True) -> bytes:
    """The server's key for item names, from `secrets/pr-ref.key`. A missing, empty or malformed file is made again: the key is written to a temp file of its own in the same folder (0600, flushed), then
    linked into place without clobbering, so a crash never leaves an empty key and a second process that raced keeps the first one's. A folder that cannot be written gives b"" (no item is named, none is linked)."""
    p = _cfg.secrets("pr-ref.key")
    with _KEY_LOCK:
        k = _read(p)
        if k or not create:
            return k or b""
        tmp = ""
        try:
            p.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
            fd, tmp = tempfile.mkstemp(dir=str(p.parent), prefix=".pr-ref.")      # mode 0600
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                f.write(secrets.token_hex(32) + "\n")
                f.flush()
                os.fsync(f.fileno())
            try:
                os.link(tmp, p)      # no clobber
            except FileExistsError:
                if _read(p) is None:      # an empty or malformed file stands there: it is replaced
                    os.replace(tmp, p)
                    tmp = ""
        except OSError as e:
            print(f"pr link: key not made: {e.__class__.__name__}: {e}", file=sys.stderr, flush=True)
        finally:
            if tmp:
                try:
                    os.unlink(tmp)
                except OSError:
                    pass
        return _read(p) or b""


def name_of(gid: str) -> str:
    """The item's public-safe name ("" while there is no key: a read (`get`) never makes it; the green pass does, through `link`)."""
    k = key(create=False)
    return _ref.token(k, gid) if k else ""


def _link(row: dict[str, Any], t: dict[str, Any], now: float) -> bool:
    """Anchor the pull request to the item `t` (once) and say so in its History. → whether it was newly linked."""
    gid, project = str(t["gid"]), _anc.project_of(t)
    url = f"https://github.com/{row['repo']}/pull/{int(row['n'])}"
    if not project:
        return False
    if not _anc.signins_serve_board():
        print(f"pr link: {gid} not anchored: {_anc.NOT_SERVED}", file=sys.stderr, flush=True)
        return False
    with _anc.LOCK:
        store = _anc.load()
        here = [e for e in _ascope.clean_entries(store.get(project)) if gid in (e.get("linked") or [])]
        if any(_watching.same_anchor(e["url"], url) for e in [*here, *_ascope.anchor_scope(store, gid, project)]):
            return False
        for e in _anc.add(store, project, [url], [gid], by=BY):
            if e.get("items") is None and _watching.same_anchor(e["url"], url):      # someone's project-wide watch stays project-wide; `linked` says whose merge and release it is
                e["linked"] = sorted({*(e.get("linked") or []), gid})
        _anc.save(store)
    try:
        with _writes.ITEM_LOCK:
            item = _load(gid)
            if is_open(item):
                _stall.note(item.setdefault("metadata", {}), now, f"PR {row['repo']}#{row['n']} carries this item's reference: the server anchored it, so the item follows its merge", width=300)
                _writes.save(gid, item, note="pr link: anchored")
    except Exception as e:  # noqa: BLE001  — the anchor is stored; the History line is only a note
        print(f"pr link: {gid} History not written: {e.__class__.__name__}: {e}", file=sys.stderr, flush=True)
    return True


def _rank(t: dict[str, Any]) -> tuple[bool, int, str, str]:
    """the order two items of one name are told apart by: a digit id by its number, ahead of an id that is not digits, then by text, then by gid."""
    i = str(t.get("id", ""))
    return (i.isdigit(), int(i) if i.isdigit() else 0, i, str(t["gid"]))


def link(rows: list[dict[str, Any]], now: float | None = None) -> list[str]:
    """For each open pull request of the repository itself (`own`) that names an item (body or head branch), anchor it to the open item. → the ids of the items newly linked."""
    now = time.time() if now is None else now
    k = key()      # the pass makes the key (a read never does), so an item's `get` can show its name
    if not k:
        return []
    named = [(r, _ref.found(r.get("body"), r.get("head_ref"))) for r in rows if r.get("own")]
    named = [(r, f) for r, f in named if f]
    if not named:
        return []
    by_name: dict[str, dict[str, Any]] = {}
    # the store lists items in file-system order, which differs between machines: sort, so the greater id (by number when the id is digits, else by text) wins a clash whatever the listing order
    for t in sorted((t for t in _anc.items() if is_open(t)), key=_rank):
        nm = _ref.token(k, str(t["gid"]))
        if nm in by_name:      # the greater id wins; say so
            print(f"pr link: items {by_name[nm]['gid']} and {t['gid']} have the same name: {t['gid']} is the one linked", file=sys.stderr, flush=True)
        by_name[nm] = t
    done: list[str] = []
    for row, names in named:
        hits = list(dict.fromkeys(str(by_name[nm]["gid"]) for nm in names if nm in by_name))
        if len(hits) != 1:
            if len(hits) > 1:
                print(f"pr link: {row['repo']}#{row['n']} names {len(hits)} items: linked to none", file=sys.stderr, flush=True)
            continue      # no open item has the name, or the pull request names more than one: nothing is written
        t = by_name[names[[nm in by_name for nm in names].index(True)]]
        try:
            if _link(row, t, now):
                done.append(str(t["gid"]))
        except Exception as e:  # noqa: BLE001  — one pull request's failure never stops the rest
            print(f"pr link: {row['repo']}#{row['n']} not linked: {e.__class__.__name__}: {e}", file=sys.stderr, flush=True)
    return done
