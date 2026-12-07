"""item_times.py: when an item was created, when it was completed and when it last really moved, read from the store's git History, the way the item page's History reads it.

The item file stores no created or completed time, so the times come from the item's versions in the store's git (model/last_activity_pass.py `store_log` and `git_versions`: the whole store's log is walked
once per head commit, never `--follow`), each version dated by its own clock (`updated` or `confirmed`, else its commit), as the History dates it.

  created    the time of the item's first version.
  completed  the time of the last version that has status completed where the version before it had not (a reopened and closed item shows its last close); None for an item that is not completed.
  progress   the last time the item really moved: the newest signal of the History's replay (`last_activity_pass.replay`, the same test a save goes through: model/progress.py `moved`): a step marked done or
             dropped, a state change (the status, the phase, the kind of a wait, the mover, the state, the needs: an answer that hands the item on is one), a pull request recorded as merged; the first version
             counts as the item being created. A mover's own work line with new text (a stored `last_activity` record of kind `update`, read in every version, since a later audit or comment replaces the record) counts when it is later. A confirm, an audit line, a new or reworded step,
             a note, a reply and a description edit do not.
  confirmed  the newest `confirmed` clock across the versions: when a mover last confirmed the item. It is not progress; the `times:` line shows it only when it is later than `progress`.

A store outside git, a History that cannot be read, or a missing item gives None for all three: nothing is made up. A file git has not seen (untracked or not yet committed) is dated by its own clock."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any, NamedTuple

from stackshot.core import store as _cstore
from stackshot.model import last_activity as _la
from stackshot.model import last_activity_pass as _lap


class Times(NamedTuple):
    created: float | None
    completed: float | None
    progress: float | None
    confirmed: float | None = None


NONE = Times(None, None, None, None)


def _rel(gid: str) -> str:
    return f"{gid[0]}/{gid[1:]}.json"


def of(gid: str, now: float, store: Path | None = None) -> Times:
    """The times of item `gid` (the letter and number as the store names it: "s5"), None where they cannot be told."""
    store = Path(store if store is not None else _cstore.STORE)
    try:
        log, why = _lap.store_log(store)
        if why:
            return NONE
        versions, why = _lap.git_versions(store, _rel(gid), log)
        if why:
            return NONE
        try:
            cur = json.loads((store / _rel(gid)).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            cur = None
        if isinstance(cur, dict) and (not versions or versions[-1][1] != cur):      # the server commits on a debounce: the file on disk is the newest version when git has not seen it yet
            versions.append((float(_lap.vtime(cur) or (store / _rel(gid)).stat().st_mtime), cur))
        if not versions:
            return NONE
        stamps = [(_lap.vtime(v) or ct, v) for ct, v in versions]
        created = stamps[0][0]
        completed = None
        before = ""
        for t, v in stamps:
            status = str(v.get("status") or "open")
            if status == "completed" and before != "completed":
                completed = t
            before = status
        if before != "completed":
            completed = None
        sigs, why = _lap.replay(versions, now)
        progress = max((float(s["at"]) for s in sigs), default=None) if not why else None
        for _ct, v in versions:      # the record keeps only the newest event of any kind, so a later audit or comment replaces a work line: every version's record is read
            rec = _la.read(v, now)
            if rec and rec["kind"] == _la.UPDATE and (progress is None or rec["at"] > progress):
                progress = float(rec["at"])
        confirmed = max((_lap._num(v.get("confirmed")) for _ct, v in versions), default=0.0)
        return Times(created or None, completed, progress, confirmed or None)
    except Exception:  # noqa: BLE001 — a time that cannot be read never fails a read of the item
        return NONE
