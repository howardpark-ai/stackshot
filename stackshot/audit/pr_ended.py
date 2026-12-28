"""pr_ended.py: the audit's pr-ended check: an open item whose pull request ended (merged, or closed without a merge) ten or more minutes ago.

The module note is in docs/audit-modules.md. Warning: it makes no new read of GitHub. A pull request the server has no record of is no finding: unread is not ended.
"""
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
