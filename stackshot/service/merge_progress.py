"""merge_progress.py: a merged pull request is progress for the item it is tied to.

An item whose pull request merged has moved, whether or not the merge settles a step: a pull request that is one of several steps never wrote the "merged <ref>" entry of `released_told` (that is the settle path's,
`proofs.proof_item`, and it also tells the mover), so the last-activity record (model/last_activity.py) saw no merge for it. The earliest reliable signal is the hub's merge log (anchors/merge_log.py): `Hub.emit` appends
one line for every merge it sees, from the read it makes anyway, with the board ids the pull request's body names; nothing here reads GitHub. A merge is tied to an item (model/merge_tie.py) by an anchor scoped to it
(never a project-wide one), by its body naming the item, or by the item's own words naming the pull request. The pass stores the key in `metadata.merged_seen` through `writes.save` (activity kind `event`), so
`progress.merges` sees a merge newly recorded and the last-activity record takes it. The item shows the merge at once, with no builder write: the same save appends the server's timeline line "PR <n> merged <HH:MM>"
(its sender is the server's own name) and its mover is sent ONE notice (`announce`, the settle path's `telling.tell_woken`). An item the board shows waiting, held or in the owner's lane gets both too (a merge is the
event that ends many waits); for it only a firm tie counts (an anchor of the item, the pull request's body), because a stray mention of the item's own words must not reset its silence clock.

A pull request that goes live gets its own line on the same items (`live_pass`): when release.sh's live check passed at a commit that holds the merge, `service/released.py` calls it once per released pull request. It writes
"PR <n> live <HH:MM> (live check passed at <commit>)" and a History line with the proof, whether the item is waiting or not, once (the key in `metadata.live_seen`); it completes nothing, ticks nothing and tells nobody (the
settle path of `released` does that, and a merge notice already told the mover).

A pull request that leaves the merge queue unmerged is written on the same items (`queue_line`, called by the green pull request pass, which reads the queue events): "PR <n> removed from the merge queue
<HH:MM> (<GitHub's reason>)" and a History line, once per removal (`metadata.queue_seen`), and "PR <n> back in the merge queue <HH:MM>" when it is queued again after such a line. Nobody is told.

`_merge_progress_tick` is the minute pass (a wake-hook entry); `_merge_tied` is the tie the last-activity pass and the event pass share (`_TiedRows` carries its `problem`).

A service module: it reads the store and writes an item only through `writes.save` under the item lock, and it reaches nothing in the surface. A suite that replaces one of these functions sets it on this module (and
`time` here, since this module reads its own clock).

Imports point down only: this module imports the domain, core and the services beside it, never web/ and never audit/."""
from __future__ import annotations

import datetime as dt
import json
import re
import sys
import time
from pathlib import Path
from typing import Any

from stackshot.anchors import anchors as _anc
from stackshot.anchors import merge_log as _mlog
from stackshot.core import config as _cfg
from stackshot.core.instance import NAME
from stackshot.core.store import _item_files
from stackshot.model import activity as _activity
from stackshot.model import holders as _holders
from stackshot.model import merge_tie as _mtie
from stackshot.model import progress as _progress
from stackshot.model import steps as _steps
from stackshot.model import timeline as _timeline
from stackshot.model.ids import _norm_id
from stackshot.service import event_waits as _evwaits
from stackshot.service import item_read as _item_read
from stackshot.service import released_live as _rlive
from stackshot.service import store as _svcstore
from stackshot.service import telling as _telling
from stackshot.service.checks_hooks import hooks as _hooks
from stackshot.github import ghsync as _gh
from stackshot.service import writes as _writes
from stackshot.waits import event_waits as _ew
from stackshot.waits import stall as _stall
from stackshot.waits import wait_end as _wend
from stackshot.waits import watchers as _watch
from stackshot.core import atomic as _atomic


_MERGE_PROG_KEEP = 20       # keys kept in an item's merged_seen (as released_told keeps its last 20)
_MERGE_BACKLOG_S = 6 * 3600.0      # a merge older than this is not recorded: the backlog of a day of downtime, or a shorter file read again from its start


def _merge_progress_state_path() -> Path:
    return _cfg.state("merge-progress.json")


def _merge_progress_offset() -> int | None:
    """Where in the hub's merge log the pass stopped (a byte offset), None for a pass that has never run on this state directory."""
    try:
        v = json.load(open(_merge_progress_state_path(), encoding="utf-8")).get("offset")
        return int(v) if isinstance(v, int) and not isinstance(v, bool) and v >= 0 else None
    except Exception:  # noqa: BLE001
        return None


def _merge_progress_save(offset: int) -> None:
    try:
        p = _merge_progress_state_path(); p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_suffix(".tmp"); _atomic.write_text(p, json.dumps({"offset": int(offset)}) + "\n", tmp=tmp)
    except Exception as e:  # noqa: BLE001
        print(f"merge progress: offset not saved: {e}", file=sys.stderr, flush=True)


def _anchor_repo(url: str) -> str:
    """The GitHub repository ("owner/repo", through [github.moved]) an anchor URL is in (a pull request, a repository's releases or notifications), "" for any other anchor."""
    a = str(_anc.anchor_id(url) or "")
    return _cfg.canon_repo(a[7:].split("#", 1)[0].split("@", 1)[0]) if a.startswith("github:") else ""


def _merge_rows(rows: list[dict[str, Any]], now: float) -> list[dict[str, Any]]:
    """The lines worth acting on: each parsed on its own (merge_log.normal), so a line of the wrong shape (a hand edit, a torn write that still parsed) is logged and skipped and the offset moves on
    past it; and only those younger than `_MERGE_BACKLOG_S` (six hours), on every pass. A merge from the backlog of a day of downtime would be recorded at the time of the save, which would move
    the item's clocks for work that happened long ago: it is no news now, so it is not recorded."""
    out: list[dict[str, Any]] = []
    floor = now - _MERGE_BACKLOG_S
    for row in rows:
        try:
            r = _mlog.normal(row)
        except Exception as e:  # noqa: BLE001
            print(f"merge progress: line skipped ({e.__class__.__name__}: {str(e)[:80]}): {_mlog.shown(row)}", file=sys.stderr, flush=True)      # the class, the first of the message and a bounded look, never str(row): a line can nest deeper than str() can follow
            continue
        if r["ts"] >= floor:
            out.append(r)
    return out


class _TiedRows(list):
    """`_merge_tied`'s answer: the list of (line, key, tied), plus `problem`, why the anchors could not be read ("" = they were). The live passes log it and carry on with the other ties; the last-activity backfill
    (`last_activity_pass.ties`) reports it as a ties problem, so its apply refuses instead of filling an item without the ties its anchors would give."""
    problem: str = ""

    def __init__(self, *a: Any) -> None:
        super().__init__(*a)
        self.waiting: set[str] = set()      # with `waiting=True`: the items the board shows waiting, held or in the owner's lane, which were read and tied all the same


def _merge_tied(rows: list[dict[str, Any]], now: float, waiting: bool = False) -> list[tuple[dict[str, Any], str, dict[str, str]]]:
    """For each merge line the open items on the stall ladder it is tied to: [(line, "owner/repo#n", {item id: why})]. The items are read once for all lines; one that cannot be read is logged and left out.
    `waiting` (the merge pass only): an item the board shows waiting, held or in the owner's lane is tied as well, and named in the answer's `waiting`; the other passes (the last-activity record, the green-pull-request tick) leave it out, as before.
    The anchors that cannot be read are logged and the other ties (the pull request's body, the item's own words) are still made; the answer's `problem` says so (`_TiedRows`)."""
    scoped = _rlive.released_anchors()
    texts: dict[str, str] = {}
    projects: dict[str, str] = {}
    off_ladder: set[str] = set()
    for gid, _p in _item_files():
        try:
            it = _svcstore._load_open(gid)
            if it is None:
                continue
            meta = it.get("metadata") or {}
            cl = _steps.view(meta, keeper=str(meta.get("owner") or ""))
            if _stall.not_due(it, now, lambda i_: _item_read._after_open(i_.get("metadata") or {})) or _holders._is_held(it):
                if not waiting:
                    continue      # the board shows it waiting, held or in the owner's lane: not on the stall ladder, and a stray mention must not reset its silence clock
                off_ladder.add(gid)      # the merge pass ties it too (a merge ends many waits) and keeps the silence clock safe itself: only a firm tie counts there
            # the item's own words: its description, its steps, the status tag of each open step (a tag is where a session writes "PR 136 released; PR 137 in review", often before the step's text says it) and the lines of `next`
            tags = [t["text"] for t in (_steps.tag_of(c) for c in cl if c.get("status") == _steps.OPEN) if t]      # an open step's tag only: a done or dropped step keeps its tag, and a stale "PR 137 released" must not tie a later merge
            texts[gid] = "\n".join([str(it.get("description") or ""), *(c["text"] for c in cl), *tags, str(meta.get("next") or "")])
            projects[gid] = str(meta.get("project") or "")
        except Exception as e:  # noqa: BLE001
            print(f"merge progress: {gid} not read: {e.__class__.__name__}: {e}", file=sys.stderr, flush=True)
    problem = ""
    try:
        pages = _mtie.repo_pages(_anc.load(), _anchor_repo)
    except Exception as e:  # noqa: BLE001
        pages = {}
        problem = f"the anchors could not be read ({e.__class__.__name__}: {str(e)[:120]})"
        print(f"merge progress: anchors not read: {e.__class__.__name__}: {e}", file=sys.stderr, flush=True)
    out = _TiedRows()
    out.problem = problem
    out.waiting = off_ladder & set(texts)
    for row in rows:
        key = f"{_cfg.canon_repo(str(row['repo']))}#{int(row['n'])}"
        body: list[str] = []
        for ref in row.get("refs") or []:
            try:
                g = _norm_id(str(ref))
            except Exception:      # an id that names no item (another machine's temporary id, a word that only looks like an id)
                continue
            if g in texts and g not in body:
                body.append(g)
        tied = _mtie.tied(key, body, {g: ks for g, ks in scoped.items() if g in texts}, texts, projects, pages, _cfg.canon_repo)
        out.append((row, key, tied))
    return out


def _clock(now: float) -> str:
    """The time of day in the instance's timezone, as 14:05."""
    return dt.datetime.fromtimestamp(now, _cfg.tz()).strftime("%H:%M")


def announce(gid: str, it: dict[str, Any], meta: dict[str, Any], key: str, word: str, now: float, sends: list[Any], tell: bool = True) -> str:
    """The item shows an event of a pull request at once: appends the server's timeline line "PR <n> <word> <HH:MM>" to `meta` (its sender is the server's own name, never a session) and puts ONE notice for the
    item's mover into `sends` (the caller sends them with `flush` once it let go of the item lock; the notice is the settle path's: `telling.tell_woken`, tag release). `word` is "merged". Under the item lock, the item loaded; the caller saves it, and its dedupe (`merged_seen`) is what makes this run once. → "" when the mover is told, else why not
    (the timeline line is written all the same). `tell` False: the line only (the settle path told the mover). The mover is told whatever the item's state: held, waiting, or asked of a decision, because a merge is
    the event that ends those waits; the settle path's own skips (`released_skip`) do not apply here."""
    ref = _rlive.pr_shown(key)
    at = _clock(now)
    _timeline.add(meta, f"{ref} {word} {at}", NAME, now)
    if not tell:
        return "the settle path told its mover"
    mover = _telling.holder(it)
    if not mover:
        return "it has no mover to tell"
    sid = _hooks().session_id(mover)
    if not sid:
        return f"its mover {mover} has no session"
    keys, what = _wend.awaited_prs(_watch.stored_kind(meta), meta.get("wait_anchor"), meta.get("wait_event"), _rlive.own_repo())
    live = what == _ew.PR_RELEASED
    done = _wend.stamped(meta, LIVE_AT, "live_seen") if live else {key: 0.0, **_wend.stamped(meta, MERGED_AT, "merged_seen")}
    left = sorted(keys - set(done))
    if not keys or (key in keys and not live and not left):
        says = "the step that waited on it may be done. Check it and mark the step if it is."
    elif not left:
        says = f"{', '.join(_rlive.pr_shown(k) for k in sorted(keys))} had already {'gone live' if live else 'merged'}, so the item's wait on that is over. Check the step that waited on it."
    else:
        says = f"the item waits for {', '.join(_rlive.pr_shown(k) for k in left)} to {'go live' if live else 'merge'}, which this merge alone is not. Check whether a step depended on this one."
    text = f"[stackshot] {_gh.shown(gid)}: {ref} {word} at {at}; {says} {_anc.notice_title(it)} \u2192 {_telling.notice_link(gid)}"
    def send() -> Any:
        return _telling.tell_woken(gid, sid, text, tag="release")
    send.told = (gid, sid)      # type: ignore[attr-defined]  # the pair a wake that ends a wait on the same event must not tell again
    sends.append(send)
    return ""


def flush(sends: list[Any]) -> None:
    """Send what `announce` collected, with no lock held: a notice that fails is a stderr line, never a failed pass (the item is saved)."""
    for fn in sends:
        try:
            fn()
        except Exception as e:  # noqa: BLE001
            print(f"merge progress: a notice was not sent: {e.__class__.__name__}: {e}", file=sys.stderr, flush=True)


LIVE_SEEN = "live_seen"      # metadata: the keys of the pull requests whose live line is on the item (the stored marker that makes it once, over a repeated call, a double poll and a restart)
MERGED_AT = "merged_at"      # metadata: {key: epoch the hub saw it merge}, beside merged_seen; the first time stands
LIVE_AT = "live_at"      # metadata: {key: epoch its live line was written}, beside live_seen; the first time stands


def _log_refs(repo: str, n: int) -> list[str]:
    """The board ids the hub's merge log names for this pull request's body (all lines of it, whatever their age), [] when the log cannot be read."""
    out: list[str] = []
    try:
        for row in _mlog.read(0)[0]:
            r = _mlog.normal(row)
            if _cfg.canon_repo(str(r["repo"])) == repo and int(r["n"]) == n:
                out += [x for x in (r.get("refs") or []) if x not in out]
    except Exception as e:  # noqa: BLE001
        print(f"merge progress: merge log not read for {repo}#{n}: {e.__class__.__name__}: {e}", file=sys.stderr, flush=True)
    return out


def _log_times() -> dict[str, float]:
    """{"owner/repo#n": when the hub saw it merge}, the first line of each, from the whole merge log; {} when it cannot be read."""
    out: dict[str, float] = {}
    try:
        for row in _mlog.read(0)[0]:
            r = _mlog.normal(row)
            out.setdefault(f"{_cfg.canon_repo(str(r['repo']))}#{int(r['n'])}", r["ts"])
    except Exception as e:  # noqa: BLE001
        print(f"merge progress: merge log not read: {e.__class__.__name__}: {e}", file=sys.stderr, flush=True)
    return out


def note_settled(meta: dict[str, Any], key: str) -> None:
    """The event of the pull request `key` ticks a step of the item or closes it (proofs.proof_item): keep the key, so merged_at and live_at reach the item even when it closes before the merge pass or
    the live pass reads them, or is tied by the step's proof alone. A merge the hub's log holds already is recorded at once: the merge pass does not read that line again."""
    meta[_progress.SETTLED] = list(dict.fromkeys([*(meta.get(_progress.SETTLED) or []), key]))[-_MERGE_PROG_KEEP:]
    ts = _log_times().get(key)
    if ts is not None:
        meta[MERGED_AT] = {key: ts, **(meta.get(MERGED_AT) or {})}


def _stamp_settled(field: str, times: dict[str, float]) -> None:
    """Write `field` (merged_at or live_at) for the keys of `times` on every item whose step the pull request's event settled (`settled_prs`), closed ones included, where it is not there yet."""
    def due(meta: Any) -> list[str]:
        if not isinstance(meta, dict):
            return []
        return [k for k in (meta.get(_progress.SETTLED) or []) if k in times and k not in (meta.get(field) or {})]
    for gid, _p in _item_files():
        try:
            if not due(_svcstore._load(gid).get("metadata")):
                continue
            with _writes.ITEM_LOCK:
                it = _svcstore._load(gid)
                meta = it.get("metadata")
                keys = due(meta)
                if keys:
                    meta[field] = {**(meta.get(field) or {}), **{k: times[k] for k in keys}}
                    it["metadata"] = meta
                    _writes.save(gid, it)      # a record only: no clock moves, nothing is told, a closed item stays closed
        except Exception as e:  # noqa: BLE001  — one item that cannot be read or saved never stops the others
            print(f"merge progress: {gid} has no {field} written: {e.__class__.__name__}: {e}", file=sys.stderr, flush=True)


def live_pass(key: str, proof: str, now: float, dry: bool = False) -> list[dict[str, Any]]:
    """The pull request `key` ("owner/repo#n") is live and its live check passed (`proof`, the words of it: "live check passed at <commit>"; the caller read it against git). For each open item the pull request is
    tied to (`_merge_tied`, as the merge line: an anchor, the merge log's body, the item's own words; an item the board shows waiting, held or in the owner's lane by a firm tie only) the server appends the timeline line
    "PR <n> live <HH:MM> (<proof>)" and a History line, under the item lock, and stores the key in `live_seen`: one line per item and pull request, whatever repeats. Nothing is completed, ticked or told, and a closed item and
    an item the pull request is not tied to get no line; one whose step the pull request settled gets `live_at` all the same (`_stamp_settled`). `dry`: writes nothing. → one row per item {item, shown, subject, action: written | already | would write}; an item that cannot be read or saved is logged and left out."""
    repo, _, num = key.rpartition("#")
    ref = _rlive.pr_shown(key)
    ties = _merge_tied([{"repo": repo, "n": int(num), "refs": _log_refs(repo, int(num))}], now, waiting=True)
    waiting = getattr(ties, "waiting", set())
    rows: list[dict[str, Any]] = []
    for _row, _key, tied in ties:
        for gid, how in sorted(tied.items()):
            if gid in waiting and how == _mtie.WORDS:
                continue      # a stray mention on an item that waits: not a tie (the merge line keeps the same rule)
            try:
                with _writes.ITEM_LOCK:
                    it = _svcstore._load(gid)
                    meta = it.get("metadata")
                    if it.get("status") != "open" or not isinstance(meta, dict):
                        continue
                    seen = [str(x) for x in (meta.get(LIVE_SEEN) or []) if str(x)]
                    base = {"item": gid, "shown": _gh.shown(gid), "subject": _anc.notice_title(it)}
                    if key in seen:
                        rows.append({**base, "action": "already"})
                        continue
                    if dry:
                        rows.append({**base, "action": "would write"})
                        continue
                    meta[LIVE_SEEN] = [*seen, key][-_MERGE_PROG_KEEP:]
                    meta[LIVE_AT] = {key: now, **(meta.get(LIVE_AT) or {})}
                    _timeline.add(meta, f"{ref} live {_clock(now)} ({proof})", NAME, now)
                    what = f"{ref} is live ({proof}), and {_mtie.HOW[how]}"
                    _stall.note(meta, now, what)
                    it["metadata"] = meta
                    it["updated"] = now
                    _writes.save(gid, it, note=f"{NAME}: {what}", activity=_activity.EVENT)
                    rows.append({**base, "action": "written"})
            except Exception as e:  # noqa: BLE001  — one item that cannot be read or saved never stops the others
                print(f"live line: {gid} not written for {key}: {e.__class__.__name__}: {e}", file=sys.stderr, flush=True)
    if not dry:
        _stamp_settled(LIVE_AT, {key: now})
    return rows


QUEUE_SEEN = "queue_seen"      # metadata: {key: [epoch of the queue event, "removed" or "queued"]}, the newest queue line written for each pull request: one line per removal over polls and restarts
# RemovedFromMergeQueueEvent's reason, lower case, as release.sh words it (`ghq_reason`)
QUEUE_WHY = {"failed_checks": "the merge group failed its required checks", "checks_timed_out": "the merge group's checks timed out", "merge_conflict": "a merge conflict with main",
             "manual": "removed from the queue by hand", "branch_protection_failure": "branch protection failed for the merge group"}


def _queue_why(reason: str) -> str:
    """The words for a removal reason. A value not known here is quoted, cut to the plain characters such a value has; none at all is said."""
    r = str(reason or "").strip().lower()
    if r in QUEUE_WHY:
        return QUEUE_WHY[r]
    r = " ".join(re.sub(r"[^a-z0-9_-]", " ", r).split())[:60]
    return f'GitHub gives the reason as "{r}"' if r else "GitHub gave no reason"


def queue_line(key: str, tied: dict[str, str], waiting: set[str], removed: bool, at: float, reason: str, now: float) -> list[str]:
    """The newest merge queue event of the open, unmerged pull request `key` ("owner/repo#n"): `removed` (with GitHub's `reason`) or added, at the epoch `at`. On each open item of `tied` (`_merge_tied`;
    one of `waiting` by a firm tie only, as the merge line) a removal not older than `_MERGE_BACKLOG_S` writes its timeline and History line, and an entry after a removal line writes "back in the merge
    queue", so the item does not go on reading as removed. An event no newer than the one on the item writes nothing. → the ids saved; an item that cannot be read or saved is logged and left out."""
    ref = _rlive.pr_shown(key)
    saved: list[str] = []
    for gid, how in sorted(tied.items()):
        if gid in waiting and how == _mtie.WORDS:
            continue      # a stray mention on an item that waits: not a tie
        try:
            with _writes.ITEM_LOCK:
                it = _svcstore._load(gid)
                meta = it.get("metadata")
                if it.get("status") != "open" or not isinstance(meta, dict):
                    continue
                seen = meta.get(QUEUE_SEEN) if isinstance(meta.get(QUEUE_SEEN), dict) else {}
                last = seen.get(key)
                if last and at <= float(last[0]):
                    continue
                if removed:
                    if at < now - _MERGE_BACKLOG_S:
                        continue
                    why = _queue_why(reason)
                    line, what = f"{ref} removed from the merge queue {_clock(at)} ({why})", f"{ref} left the merge queue unmerged ({why}), and {_mtie.HOW[how]}"
                elif last and last[1] == "removed":
                    line, what = f"{ref} back in the merge queue {_clock(at)}", f"{ref} is in the merge queue again, and {_mtie.HOW[how]}"
                else:
                    continue
                meta[QUEUE_SEEN] = dict([*((k, v) for k, v in seen.items() if k != key), (key, [at, "removed" if removed else "queued"])][-_MERGE_PROG_KEEP:])
                _timeline.add(meta, line, NAME, now)
                _stall.note(meta, now, what)
                it["metadata"] = meta
                it["updated"] = now
                _writes.save(gid, it, note=f"{NAME}: {what}", activity=_activity.EVENT)
                saved.append(gid)
        except Exception as e:  # noqa: BLE001  — one item that cannot be read or saved never stops the others
            print(f"queue line: {gid} not written for {key}: {e.__class__.__name__}: {e}", file=sys.stderr, flush=True)
    return saved


def _merge_progress_tick(now: float | None = None) -> list[str]:
    """The pass: read the hub's merge log from where it stopped, and for each open item a merged pull request is tied to (merge_tie.tied) add the pull request to the item's `merged_seen` and save it,
    which the last-activity record takes (progress.merges). On every pass a line that is malformed is logged and skipped, and one older than six hours is skipped (`_merge_rows`: the
    backlog of a day of downtime, or a shorter file read again from its start, would record merges long past), a pull request an item holds already is not saved again, and an item that is closed is left alone. An item the board shows waiting or held is tied too, by a firm tie only (the item's own words alone are a stray mention). Each skip writes one
    `merge progress: skipped <item> (<why>)` line. An item that cannot be read or saved is logged and skipped: the others are saved and the offset is stored, so one bad item does not abort the pass every minute. → the ids saved."""
    if _watch.holding():
        return []
    now = time.time() if now is None else now
    off = _merge_progress_offset()
    rows, new = _mlog.read(off or 0)      # an offset past the end of the file (replaced or shrunk) reads from its start
    rows = _merge_rows(rows, now)
    if not rows:
        if new != off:
            _merge_progress_save(new)
        return []
    saved: list[str] = []
    try:
        ties = _merge_tied(rows, now, waiting=True)
    except Exception as e:  # noqa: BLE001  — a read that failed as a whole: the offset stays where it was, and the next pass reads the lines again
        print(f"merge progress: items not read: {e.__class__.__name__}: {e}", file=sys.stderr, flush=True)
        return []
    waiting = getattr(ties, "waiting", set())
    merged_keys: list[str] = []
    told: dict[str, str] = {}
    for row, key, tied in ties:
        for gid, how in tied.items():
            sends: list[Any] = []
            try:
                with _writes.ITEM_LOCK:
                    it = _svcstore._load(gid)
                    meta = it.get("metadata")
                    if it.get("status") != "open" or not isinstance(meta, dict):
                        print(f"merge progress: skipped {gid} (it is closed)", file=sys.stderr, flush=True)
                        continue
                    seen = [str(x) for x in (meta.get(_progress.SEEN) or []) if str(x)]
                    if key in seen:
                        print(f"merge progress: skipped {gid} ({key} is recorded on it already)", file=sys.stderr, flush=True)
                        continue
                    if gid in waiting and how == _mtie.WORDS:
                        print(f"merge progress: skipped {gid} (the board shows it waiting, held or in the owner's lane, and only its own words name {key}: a stray mention)", file=sys.stderr, flush=True)
                        continue
                    meta[_progress.SEEN] = [*seen, key][-_MERGE_PROG_KEEP:]
                    meta[MERGED_AT] = {key: row["ts"], **(meta.get(MERGED_AT) or {})}
                    what = f"{_rlive.pr_shown(key)} merged, and {_mtie.HOW[how]}: that is progress on the item"
                    _stall.note(meta, now, what)      # the History line
                    mute = announce(gid, it, meta, key, "merged", now, sends)      # the timeline line, and the mover's one notice
                    if mute:
                        print(f"merge progress: skipped {gid} ({mute}; {key} is on its timeline)", file=sys.stderr, flush=True)
                    it["metadata"] = meta
                    it["updated"] = now      # as the event save of the settle path does (proofs.proof_item)
                    _writes.save(gid, it, note=f"{NAME}: {what}", activity=_activity.EVENT)
                    if gid not in saved:
                        saved.append(gid)
                    print(f"merge progress: {gid} moved by {key} ({how})", file=sys.stderr, flush=True)
                    if key not in merged_keys:
                        merged_keys.append(key)
            except Exception as e:  # noqa: BLE001  — one item that cannot be read or saved never stops the others
                sends = []      # nothing was saved: nothing is told
                print(f"merge progress: {gid} not saved for {key}: {e.__class__.__name__}: {e}", file=sys.stderr, flush=True)
            flush(sends)
            told.update(dict(f.told for f in sends if hasattr(f, "told")))
    times: dict[str, float] = {}
    for row, key, _tied in ties:
        times.setdefault(key, row["ts"])
    _stamp_settled(MERGED_AT, times)      # the items the tied loop leaves: closed by the pull request's own step before this pass, or tied by a step proof alone
    _merge_progress_save(new)
    for key in merged_keys:      # a wait on this pull request's merge ends at the minute the hub saw it, not at the done check's pace (the wake tells that mover itself; a failure is a log line and the catch-up poll finds the wait)
        repo, _, n = key.rpartition("#")
        try:
            _evwaits.evwait_hook(_ew.PR_MERGED, repo, int(n), f"{_rlive.pr_shown(key)} is merged", told=told)
        except Exception as e:  # noqa: BLE001
            print(f"merge progress: waits on {key} not ended: {e.__class__.__name__}: {e}", file=sys.stderr, flush=True)
    return saved
