"""front_handon.py: an idle front agent with an open step of its own on an item it moves hands the item to a free background agent of its project; the front agent stays the item's contact and stays named in its needs.

The module note is in docs/audit-modules.md. Pure: no server import, no file, no clock read. This module decides; the server writes.
"""
from __future__ import annotations

from typing import Any, Callable, Iterable

from stackshot.audit import audit_checks as _ac
from stackshot.audit import front_pickup as _fp
from stackshot.audit import hand_idle as _hi

WHY = "its front agent was idle with a step of its own open and nobody was typing to it"      # the reason the History line and the new mover's notice carry


def due(items: dict[str, dict[str, Any]], gid: str, now: float, front: Callable[[Any, str], bool], idle: Callable[[str], bool], present: Callable[[str], bool],
        same: Callable[[Any, Any], bool], skip: Iterable[str] = ()) -> dict[str, Any] | None:
    """The row of the open item `gid` when it is to be handed on now (see the module doc), else None. Each test is fail closed: one that raises reads as "no"."""
    row = _fp.eligible(items, gid, now, front, idle, present, same, skip)
    if row is None:
        return None
    meta = (items.get(gid) or {}).get("metadata")
    if _hi.handed_recently(meta if isinstance(meta, dict) else {}, now):
        return None      # handed on in the last 24 hours (by this or by the idle pass): the hand-over's own guard
    if not _hi.mover_due(meta if isinstance(meta, dict) else {}, now):
        return None      # its mover was told less than `MOVER_EVERY` ago (audit/hand_idle.py `mover_told_at`, said "not handed to anyone"): the hand-on waits; at the tick where the tell is due again it runs first (it comes earlier in the tick) and the tell then leaves the item alone
    return row


def due_all(items: dict[str, dict[str, Any]], now: float, front: Callable[[Any, str], bool], idle: Callable[[str], bool], present: Callable[[str], bool],
            same: Callable[[Any, Any], bool], skip: Iterable[str] = (), errors: list[str] | None = None) -> list[tuple[str, dict[str, Any]]]:
    """[(gid, row)] of every item to be handed on now, in id order; reads only. An item that cannot be read is left out, and `errors` (when given) gets one line for it."""
    out: list[tuple[str, dict[str, Any]]] = []
    skip = set(skip)
    for gid in sorted(items, key=_ac._num):
        if items[gid].get("status") != "open":
            continue
        try:
            row = due(items, gid, now, front, idle, present, same, skip)
        except Exception as e:  # noqa: BLE001  — one item never stops the others
            if errors is not None:
                errors.append(f"{gid} not read: {e.__class__.__name__}: {e}")
            continue
        if row is not None:
            out.append((gid, row))
    return out


def why(label: str) -> str:
    """The reason the History line and the new mover's notice carry, naming the mover the item left (`label`, the name as the registry shows it)."""
    return f"{WHY} (it was with {label})"
