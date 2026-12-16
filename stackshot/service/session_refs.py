"""session_refs.py: an agent was renamed, so the references open items hold to it follow (`client.py rename-session-refs OLD NEW [--apply]`, `tools/rename_session_refs.py`, and the end of every agent rename).

A project's agent rename moves the record, the keeper mark, the board's fields and the page. An item names its sessions in its own fields, and those names are not followed by the session's id (a reference stored
as a plain name stays the old name); left alone they point at a session nobody answers to. `rewrite_session_refs` moves the live ones, on OPEN items only:

  mover, then                 the name, when it is the old one
  needs                       the old name in the list (each session once)
  next                        each line whose actor (the name before its colon) is the old name: only that name changes, the line keeps its marker, number and text; the sender stored beside it (`next_by`) follows
  steps                       the same for the checklist's open and done lines (a step keeps its status, tag and proof); `by` of an open step
  handoff                     `from` and `to` of the item's current hand-off record
  options[].line, brief       the old name as a whole token (`old-extra` is another name and stays)

Never changed: a closed item, the timeline and the History, `handoff_history`, the item's creator (`owner`), `written_by`, a dropped step, the description, `contact` and `observers`. An item is saved as a filing write of
the server's own (`WriteContext` QUIET: no mover, checklist or hand-off record is settled, no clock moves, nobody is told). A second run finds nothing left, and a name no open item holds changes nothing.

One store: the process's own. A project belongs to one board and its rename runs on that board's server, so the items are this server's; another board's items are reached by asking that board's server
(`client.py --board NAME rename-session-refs`).

A service module: it reads the store and writes through the write path (`service/writes.py`)."""
from __future__ import annotations

import copy
import re
import sys
from typing import Any

from fastmcp.exceptions import ToolError

from stackshot.core.store import _item_files
from stackshot.github import ghsync as _gh
from stackshot.model import migration as _mig
from stackshot.model import needs as _nd
from stackshot.model import nextlines as _nl
from stackshot.model import steps as _st
from stackshot.service import proofs as _proofs
from stackshot.service import store as _svcstore
from stackshot.service import writes as _writes

FIELDS = ("mover", "then", "needs", "next", "next_by", "steps", "steps_by", "handoff_from", "handoff_to", "options", "brief")      # the counts, in this order


def own_board() -> str:
    """The name of this server's board, `main` when it has none."""
    from stackshot.projects import project_verbs as _verbs  # noqa: PLC0415  — the one reader of the board's name
    return _verbs.board_name() or "main"


def _is(v: Any, old: str) -> bool:
    return isinstance(v, str) and v.strip().casefold() == old.casefold()


def _token(old: str) -> re.Pattern[str]:
    """The old name as a whole token: not inside a longer name (`old-extra`, `x-old`, `old_x`)."""
    return re.compile(rf"(?<![\w-]){re.escape(old)}(?![\w-])", re.IGNORECASE)


def _reopen(entry: str, old: str, new: str) -> str | None:
    """The line `entry` with its actor `old` named `new`; None when the line's actor is another name. Only the name changes: the marker, bold marks and text stay."""
    name = _st.opener(entry)
    if not name or name.casefold() != old.casefold():
        return None
    return entry.replace(name, new, 1)


def _follow_next(meta: dict[str, Any], old: str, new: str, n: dict[str, int]) -> None:
    text = meta.get("next")
    if not isinstance(text, str) or not text.strip():
        return
    out, cur, swaps = [], 0, {}
    for e in _nl.split(text):
        at = text.find(e, cur)
        ne = _reopen(e, old, new) if at >= 0 else None
        if ne is None:
            continue
        out.append(text[cur:at] + ne)
        cur = at + len(e)
        swaps[_nl.key_of(e)] = _nl.key_of(ne)
        n["next"] += 1
    if out:
        meta["next"] = "".join(out) + text[cur:]
    pairs = _nl.stored(meta)
    if not pairs:
        return
    moved = [[new if _is(w, old) else w, swaps.get(k, k)] for w, k in pairs]
    n["next_by"] += sum(1 for w, _k in pairs if _is(w, old))
    if moved != pairs:
        meta["next_by"] = moved


def _follow_steps(meta: dict[str, Any], old: str, new: str, n: dict[str, int]) -> None:
    steps = meta.get("steps")
    if not isinstance(steps, list):
        return
    for s in steps:
        if not isinstance(s, dict):
            continue
        status = s.get("status")
        ne = _reopen(s["text"], old, new) if status in (_st.OPEN, _st.DONE) and isinstance(s.get("text"), str) else None
        if ne is not None:
            if status == _st.OPEN:
                _proofs.step_proof_move(meta, s["text"], ne)
            s["text"] = ne
            n["steps"] += 1
        if status == _st.OPEN and _is(s.get("by"), old):
            s["by"] = new
            n["steps_by"] += 1


def follow(meta: dict[str, Any], old: str, new: str) -> dict[str, int]:
    """Change `meta` (an open item's metadata) in place so its live references to `old` name `new` → the number of values changed, by field (FIELDS; a field with none is left out)."""
    n = dict.fromkeys(FIELDS, 0)
    for k in ("mover", "then"):
        if _is(meta.get(k), old):
            meta[k] = new
            n[k] += 1
    needs = _nd._needs_of(meta)
    if any(_is(x, old) for x in needs):
        out: list[str] = []
        for x in needs:
            x = new if _is(x, old) else x
            if not any(_is(y, x) for y in out):
                out.append(x)
        _nd._needs_store(meta, out)
        n["needs"] += 1
    _follow_next(meta, old, new, n)
    _follow_steps(meta, old, new, n)
    ho = meta.get("handoff")
    if isinstance(ho, dict):
        for k in ("from", "to"):
            if _is(ho.get(k), old):
                ho[k] = new
                n["handoff_" + k] += 1
    rx = _token(old)
    if isinstance(meta.get("options"), list):
        for o in meta["options"]:
            if isinstance(o, dict) and isinstance(o.get("line"), str) and rx.search(o["line"]):
                o["line"] = rx.sub(lambda _m: new, o["line"])
                n["options"] += 1
    if isinstance(meta.get("brief"), str) and rx.search(meta["brief"]):
        meta["brief"] = rx.sub(lambda _m: new, meta["brief"])
        n["brief"] += 1
    return {k: v for k, v in n.items() if v}


def rewrite_session_refs(board: str, old: str, new: str, *, apply: bool) -> dict[str, Any]:
    """Move the live references of `old` to `new` on every open item of this server's store (see the module text); `board` names the board for the answer. With `apply` False nothing is written.
    → {board, old, new, dry_run, items: [{item, fields: {field: n}, written?}], counts: {field: total}, touched, written}. No record text is in the answer. Refused (ToolError): a name missing, the two names one name, or a
    word that is no session (`decision`, `external`). Idempotent: a second run finds nothing left to move."""
    old, new = str(old or "").strip(), str(new or "").strip()
    if not old or not new:
        raise ToolError("old and new = two session names")
    if old.casefold() == new.casefold():
        raise ToolError(f"{old} and {new} are one name")
    for x in (old, new):
        if x.casefold() in _nd._NEEDS_KINDS:
            raise ToolError(f"{x} is not a session name")
    rows: list[dict[str, Any]] = []
    counts: dict[str, int] = {}
    written = 0
    for gid, _p in _item_files():
        try:
            it = _svcstore._load_open(gid)
        except Exception:  # noqa: BLE001
            continue
        if it is None or not isinstance(it.get("metadata"), dict):
            continue
        done = follow(copy.deepcopy(it["metadata"]), old, new)
        if not done:
            continue
        row: dict[str, Any] = {"item": _gh.shown(gid)}
        if apply:
            with _writes.ITEM_LOCK:
                it = _svcstore._load(gid)                     # read again under the lock: the item may have moved on
                if it.get("status") != "open" or not isinstance(it.get("metadata"), dict):
                    continue
                meta = copy.deepcopy(it["metadata"])
                done = follow(meta, old, new)
                if not done:
                    continue
                it["metadata"] = meta
                _writes.save(gid, it, note=f"{old} is now {new}: {', '.join(done)} follow", author=(_mig.AUTHOR, _mig.AUTHOR), mirror=False, ctx=_writes.QUIET)
                row["written"] = True
                written += 1
        row["fields"] = done
        rows.append(row)
        for k, v in done.items():
            counts[k] = counts.get(k, 0) + v
    return {"board": board, "old": old, "new": new, "dry_run": not apply, "items": rows, "counts": counts, "touched": len(rows), "written": written}


def after_rename(out: tuple[int, dict[str, Any]], old: str, new: str) -> tuple[int, dict[str, Any]]:
    """An agent entry was renamed `old` → `new` (200): the open items' references follow, and the answer names the items as `refs_moved` (left out when none). Any other answer passes through untouched, and a pass that fails is
    one log line: the rename stands, and a repeat of it (an "already renamed" answer runs this too) or `client.py rename-session-refs` takes what was left."""
    status, body = out
    if status != 200 or not isinstance(body, dict):
        return out
    try:
        res = rewrite_session_refs(own_board(), old, new, apply=True)
    except Exception as e:  # noqa: BLE001
        print(f"rename: the open items' references to {old} were not moved: {e.__class__.__name__}: {e}", file=sys.stderr, flush=True)
        return out
    moved = [r["item"] for r in res["items"]]
    return (status, {**body, "refs_moved": moved}) if moved else out
