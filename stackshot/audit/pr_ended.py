"""pr_ended.py: the audit's pr-ended check: an open item whose pull request ended (merged, or closed without a merge) ten or more minutes ago.

The item's mover or a member (or, on an item a member moves, the project's -main agent, who gets its findings) who has written it since the pull request ended has answered (`mover_wrote_at`, writes.record_mover_write): that end is no finding, and a later end of another named pull
request is one. A script's write, the server's own, another session's and a write with no sender answer nothing.

The board must not trail the code. A pull request an item names (an anchor of the item that is a GitHub pull request) ends, and the item still reads open: its mover missed the news. The server writes the
merge to the item itself; this check is the net under that write, for a merge the write did not reach and for a pull request closed without one.

No new read of GitHub: the end time comes from two records the server already keeps. `pr_state.known` is the process-wide record of the pull requests the done checks, step proofs and event waits read
(`merged_at`, and `closed_at` for one closed unmerged); `merge_log` is the hub's line for each merge it saw (`ts`, when it saw it). A pull request in neither is no finding: unread is not ended.

Pure apart from the merge log's file read (once per pass, lazily) and the in-memory record; the caller passes `now`.

    tests/run-suite filing        → exit 0 / 1"""
from __future__ import annotations

from typing import Any, Callable

from stackshot.anchors import anchor_scope as _ascope
from stackshot.anchors import anchors as _anc
from stackshot.anchors import merge_log as _ml
from stackshot.core import config as _cfg
from stackshot.github import pr_state as _prs

MIN_AGE_S = 600.0             # the pull request ended at least this long ago: the server's own write has had its time
MAX_AGE_S = 7 * 86400.0       # and at most this long ago: an item left open on purpose past a week is the stale rules' matter, not news
SHOW = 3                      # pull requests named in one finding


def anchor_prs(anchors: Any, gid: str, project: str) -> list[str]:
    """The pull requests the item names as anchors, as "owner/repo#n" in the repo's current name, in the order the anchors list them, each once."""
    out: list[str] = []
    for a in _ascope.anchor_scope(anchors or {}, gid, project):
        m = _anc._GITHUB.match(str(a.get("url") or ""))
        if m and "/pull/" in a["url"]:
            ref = f"{_cfg.canon_name(m.group(1))}#{int(m.group(2))}"
            if ref not in out:
                out.append(ref)
    return out


class Feed:
    """When each pull request ended, read from the records above; the merge log is read once, at the first question."""

    def __init__(self) -> None:
        self._merges: dict[str, float] | None = None

    def _merge_log(self) -> dict[str, float]:
        if self._merges is None:
            self._merges = {}
            rows, _ = _ml.read(0)
            for row in rows:
                try:
                    r = _ml.normal(row)
                except Exception:  # noqa: BLE001  (a line of the wrong shape is skipped, as the server's merge pass skips it)
                    continue
                key = f"{r['repo']}#{r['n']}"
                self._merges[key] = max(self._merges.get(key, 0.0), r["ts"])
        return self._merges

    def ended_at(self, ref: str) -> float:
        """The epoch second the pull request ended, 0.0 when no record says it did."""
        rec = _prs.known(ref)
        at = float(rec.get("merged_at") or 0) if rec.get("merged") else float(rec.get("closed_at") or 0) if rec.get("dead") else 0.0
        return at or self._merge_log().get(ref.lower(), 0.0)


def finding(prs: list[str], ended_at: Callable[[str], float], now: float, answered: float = 0.0) -> str:
    """The evidence line, "" when none: the open item names a pull request that ended between MIN_AGE_S and MAX_AGE_S ago, and after `answered`, the last write of the item by its mover, a member or, on a member's item, the -main agent."""
    hits = []
    for ref in prs:
        at = ended_at(ref)
        if at and at > answered and MIN_AGE_S <= now - at <= MAX_AGE_S:
            hits.append((at, ref))
    if not hits:
        return ""
    hits.sort()
    shown = ", ".join(f"{ref} ({int((now - at) // 60)} min ago)" for at, ref in hits[:SHOW])
    more = f" and {len(hits) - SHOW} more" if len(hits) > SHOW else ""
    return f"the item is open, but its pull request ended: {shown}{more}"
