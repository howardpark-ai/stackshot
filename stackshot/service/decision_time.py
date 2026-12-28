"""decision_time.py: for each item completed with outcome done, the minutes from the moment nothing waits on a member to the last live deploy it needed. Read only: it reads the item files and the store's git, and writes nothing.

  on the member's move   `model.derive(version, at).owner_moves`, the reading that puts an item in Your move, or, on a version not completed, an open consent question (`consent_step.asks`), asked of each version of the item's History.
  start                  the item's creation if it was not on a member's move then, else the first version where it was not. Every later stretch on a member's move, before the end, is subtracted; nothing restarts the clock.
  end                    the last "PR <n> live HH:MM (...)" line the server wrote on the item (service/merge_progress.py `live_pass`), at the time the line itself stores; else the completion.
  repos                  per repository with such a line, the same figure ending at that repository's own last line ("PR owner/repo#<n>", and a bare "PR #<n>" is this checkout's repository).
                         merged_repos is the repositories the item records a merge in (metadata.merged_seen), with a live line or not.
  parked, outside        the stretches of the figure the board draws as parked (`waiting.is_parked`: on hold, or a wait on a date alone) and, of the rest, those in the state `outside`: they stay in it and are also given apart.

The state between two versions is the earlier version's: a wait whose date passes with no write is seen at the next write."""
from __future__ import annotations

import datetime as dt
import json
import re
from pathlib import Path
from typing import Any

from stackshot.core import config as _cfg
from stackshot.core import instance as _inst
from stackshot.core import legacy_owner as _lo
from stackshot.core import store as _cstore
from stackshot.github import ghsync as _gh
from stackshot.model import consent_step as _consent_step
from stackshot.service import item_times as _item_times
from stackshot.model import last_activity_pass as _lap
from stackshot.model import model as _model
from stackshot.model import progress as _progress
from stackshot.model import states as _states
from stackshot.model import timeline as _timeline
from stackshot.waits import waiting as _wt
from stackshot.model.item import is_completed, meta_of

PAGE_HOURS = 24      # the CI runners page's window (`recent`); the record itself and its other readers keep --days
GRAPH_DAYS = 14      # the days of the page's graph (`daily`), days in the board's zone, the last one the day of the count
WEEK_DAYS = 7        # the window the page's figure is called higher or lower than

LIVE_LINE = re.compile(r"PR (?:(\S+?)#|#)?\d+ live \d\d:\d\d \(")


def _has_pr(item: dict[str, Any]) -> bool:
    """Did the server record a pull request on the item: a merge, a live line, or any event of a tied pull request."""
    meta = meta_of(item)
    return bool(_progress.merges(item) or meta.get("live_seen") or meta.get("last_pr_event"))


def _live(item: dict[str, Any], own: str) -> tuple[float | None, dict[str, float]]:
    """(the time of the item's last live line, {repository: the time of its last one}). A bare "PR #n" is `own`; with `own` unknown it counts for the first figure only."""
    last: float | None = None
    repos: dict[str, float] = {}
    for e in _timeline.entries(item.get("metadata")):
        m = LIVE_LINE.match(e["text"]) if e["by"] == _inst.NAME and e["at"] > 0 else None
        if not m:
            continue
        last = e["at"] if last is None else max(last, e["at"])
        repo = _cfg.canon_repo((m.group(1) or own).lower())
        if repo:
            repos[repo] = max(repos.get(repo, 0.0), e["at"])
    return last, repos


def _merged_repos(item: dict[str, Any]) -> list[str]:
    seen = (meta_of(item)).get(_progress.SEEN)
    return sorted({_cfg.canon_repo(str(x).rpartition("#")[0].lower()) for x in (seen if isinstance(seen, list) else []) if "/" in str(x).rpartition("#")[0]})


def measure(versions: list[tuple[float, dict[str, Any]]], now: float, own: str = "", at: list[float] | None = None) -> dict[str, Any]:
    """One item's figures from its History: `versions` as `last_activity_pass.git_versions` gives them, oldest first, the last one completed. With `at`, the row also has `points`: (minutes, parked minutes) up to each of those times in place of the end."""
    stamps: list[float] = []
    for commit_time, v in versions:
        t = min(_lap.vtime(v) or commit_time, now)
        stamps.append(max(t, stamps[-1]) if stamps else t)
    last = versions[-1][1]
    first_done = len(versions) - 1
    while first_done > 0 and is_completed(versions[first_done - 1][1]):
        first_done -= 1
    completed = stamps[first_done]
    live, live_repos = _live(last, own)
    end = completed if live is None else live

    his = [_model.derive(v, t).owner_moves or not is_completed(v) and _consent_step.asks(v.get("metadata")) for t, (_ct, v) in zip(stamps, versions)]
    made = min(_lap._num(last.get("created")) or stamps[0], stamps[0])
    stamps[0] = made
    start_i = next(i for i, mine in enumerate(his) if not mine)      # the last version is completed, which is never on a member's move
    start = stamps[start_i]

    def stretches(until: float) -> dict[str, float]:
        spent = {"on_member": 0.0, "parked": 0.0, "outside": 0.0}
        for i in range(start_i, len(versions)):
            lo, hi = stamps[i], min(stamps[i + 1] if i + 1 < len(stamps) else until, until)
            if hi <= lo:
                continue
            v = versions[i][1]
            kind = "on_member" if his[i] else "parked" if _wt.is_parked(v) else "outside" if _states.of(v)[0] == "outside" else ""
            if kind in spent:
                spent[kind] += hi - lo
        return spent

    def minutes(until: float, spent: dict[str, float]) -> float:
        return (max(0.0, until - start) - spent["on_member"]) / 60

    spent = stretches(end)

    has_pr = live is not None or _has_pr(last)
    flags = []
    if has_pr and live is None:
        flags.append("pr_without_live_line")
    if is_completed(versions[0][1]):
        flags.append("no_open_history")
    if isinstance((meta_of(last)).get("moved_from"), (str, dict)):
        flags.append("moved_in")            # its History here starts at the move
    if his[0] and start == completed:
        flags.append("closed_from_member_move")
    if live is not None and live < start:
        flags.append("live_before_start")
    points = {} if at is None else {"points": [[minutes(t, s), s["parked"] / 60] for t in at for s in [stretches(t)]]}
    return {**points, "start": start, "end": end, "completed": completed, "end_source": "completion" if live is None else "live",
            "minutes": minutes(end, spent), "on_member_minutes": spent["on_member"] / 60,
            "repos": {repo: minutes(at, stretches(at)) for repo, at in live_repos.items()}, "merged_repos": _merged_repos(last),
            "parked_minutes": spent["parked"] / 60, "outside_minutes": spent["outside"] / 60, "has_pr": has_pr, "flags": flags}


def _files(store: Path) -> list[tuple[str, Path, Any]]:
    """(gid, path, value) of every item file of `store`, test items too, in the order of the sorted paths, through the store's cached reader: a file that was not written is not opened again. The value is None
    where the file cannot be read or holds no object: the caller reads that one itself, and fails or skips in its own words."""
    bad: list[Path] = []
    held: dict[str, Any] = _cstore.read_items(store, test=True, skipped=bad)
    rows = [(gid, store / gid[0] / f"{gid[1:]}.json", item) for gid, item in held.items()]
    return sorted(rows + [(p.parent.name + p.stem, p, None) for p in bad], key=lambda r: r[1])


def collect(store: Path, now: float, days: float, own: str = "", points: dict[str, list[float]] | None = None) -> tuple[list[dict[str, Any]], list[dict[str, str]]]:
    """The rows of the items of `store` completed with outcome done in the last `days` days, oldest completion first, and the items left out because their History is not usable, each with why and `at`, its last write (0 when the file cannot be read)."""
    store = Path(store)
    log, why = _lap.store_log(store)
    if why:
        raise OSError(why)
    legacy = _lo.name_from_owner(_cfg.owner())
    since = now - days * 86400
    rows: list[dict[str, Any]] = []
    unread: list[dict[str, str]] = []
    for gid, p, held in _files(store):
        cur = {}
        try:
            cur = json.loads(p.read_text(encoding="utf-8")) if held is None else held
            meta = meta_of(cur)
            if not is_completed(cur) or meta.get("outcome") != "done" or meta.get("moved_to") or meta.get("superseded_by") or _cstore.is_test(cur):
                continue
            if 0 < _lap.vtime(cur) < since:      # the last write is never before the completion, so an older one needs no History
                continue
            versions, why = _lap.git_versions(store, p.relative_to(store).as_posix(), log)
            if not why:
                if not versions or versions[-1][1] != cur:      # the server commits on a debounce: the file on disk is the newest version when git has not seen it yet
                    versions.append((_lap.vtime(cur) or p.stat().st_mtime, cur))
                versions = [(t, _lo.history_version(v, legacy)) for t, v in versions]
                _signals, why = _lap.replay(versions, now)      # the History's own test of whether it can be trusted
            if why:
                unread.append({"item": _gh.shown(gid), "why": why, "at": _lap.vtime(cur)})
                continue
            row = measure(versions, now, own, None if points is None else points.get(gid, []))
            if row["completed"] < since:
                continue
            if "moved_in" in row["flags"] and "no_open_history" in row["flags"]:
                unread.append({"item": _gh.shown(gid), "why": "moved here already closed: its open History is on the other board", "at": _lap.vtime(cur)})
                continue
            rows.append({"item": _gh.shown(gid), **row})
        except Exception as e:  # noqa: BLE001  — one item that cannot be read never stops the report
            unread.append({"item": _gh.shown(gid), "why": f"{e.__class__.__name__}: {str(e)[:200]}", "at": _lap.vtime(cur) if isinstance(cur, dict) else 0})
    rows.sort(key=lambda r: r["completed"])
    return rows, unread


def open_ages(store: Path, now: float) -> tuple[list[float | None], list[str]]:
    """The age in seconds, from the day it was made (service/item_times.py), of each item of `store` that is not completed; None where it cannot be told. With them, the items whose file cannot be read."""
    out: list[float | None] = []
    bad: list[str] = []
    for gid, p, held in _files(Path(store)):
        try:
            cur = json.loads(p.read_text(encoding="utf-8")) if held is None else held
            if is_completed(cur) or _cstore.is_test(cur):
                continue
        except (OSError, ValueError, AttributeError):
            bad.append(_gh.shown(gid))
            continue
        made = _item_times.of(gid, now, Path(store)).created
        out.append(None if made is None else max(0.0, now - made))
    return out, bad


def quantile(xs: list[float], p: float) -> float:
    xs = sorted(xs)
    k = (len(xs) - 1) * p
    i = int(k)
    return xs[i] if i + 1 >= len(xs) else xs[i] + (xs[i + 1] - xs[i]) * (k - i)


def duration(minutes: float | None) -> str:
    """A number of minutes as a person reads it: "8m", "14h 46m", and from two days up "22d"."""
    if minutes is None:
        return "n/a"
    m = int(minutes)
    if m < 60:
        return f"{m}m"
    return f"{m // 60}h {m % 60:02d}m" if m < 2 * 1440 else f"{round(m / 1440)}d"


def stats(rows: list[dict[str, Any]], key: str = "minutes") -> dict[str, Any]:
    xs = [r[key] for r in rows]
    return {"n": len(xs), "median": quantile(xs, 0.5) if xs else None, "p90": quantile(xs, 0.9) if xs else None}


def by_repo(rows: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """{repository: stats} over the items that went live there; an item with pull requests in two repositories counts once in each."""
    found: dict[str, list[dict[str, Any]]] = {}
    for r in rows:
        for repo, minutes in r["repos"].items():
            found.setdefault(repo, []).append({"minutes": minutes})
    return {repo: stats(xs) for repo, xs in sorted(found.items())}


def combine(boards: list[dict[str, Any]], unreadable: list[dict[str, str]], per_day: dict[str, float | None]) -> dict[str, Any]:
    """The figures over the given boards only, so what a reader may not see is cut before anything is added up: the repository cards, the repositories with merges and no live time, the open
    items per board, the boards that could not be read and the number of items left out."""
    rows = [r for b in boards for r in b["items"]]
    repos = [{"repo": repo, "name": repo.split("/")[-1], **s, "median_text": duration(s["median"]), "p90_text": duration(s["p90"]), "per_day": per_day.get(repo)}
             for repo, s in by_repo(rows).items()]
    repos.sort(key=lambda r: (-r["n"], r["repo"]))
    unrecorded = [x.split("/")[-1] for x in sorted({repo for r in rows for repo in r["merged_repos"]} - {r["repo"] for r in repos})]
    return {"repos": repos, "unrecorded": unrecorded, "open": [{"board": b["board"], **b["open"]} for b in boards],
            "unread": [f"{u['board']}: {u['why']}"[:300] for u in unreadable], "left_out": sum(b["left_out"] for b in boards)}


def recent(boards: list[dict[str, Any]], unreadable: list[dict[str, str]], merged: dict[str, int | None], since: float) -> dict[str, Any]:
    """`combine` over the items completed since `since` alone. A repository the whole record has and this window has not keeps its row, with n 0 and no figure. `merged` is each repository's pull requests
    merged in the window (the row's `merged`). Which repositories record no live time is a fact of the whole record."""
    whole = combine(boards, unreadable, {})
    got = combine([{**b, "items": [x for x in b["items"] if x["completed"] >= since], "left_out": b["recent_left_out"]} for b in boards], unreadable, {})
    seen = {r["repo"] for r in got["repos"]}
    got["repos"] += [{**r, "n": 0, "median": None, "p90": None, "median_text": duration(None), "p90_text": duration(None)} for r in whole["repos"] if r["repo"] not in seen]
    got["repos"] = [{**r, "merged": merged.get(r["repo"])} for r in got["repos"]]
    return {**got, "unrecorded": whole["unrecorded"]}


def _dates(now: float) -> list[dt.date]:
    """The last GRAPH_DAYS days of the board's zone ([instance] timezone), oldest first, the last one the day of `now`."""
    today = dt.datetime.fromtimestamp(now, _cfg.tz()).date()
    return [today - dt.timedelta(days=i) for i in range(GRAPH_DAYS - 1, -1, -1)]


def day_counts(times: list[float], now: float) -> list[int]:
    """How many of `times` fall on each of the days of `_dates`."""
    zone = _cfg.tz()
    days = [dt.datetime.fromtimestamp(t, zone).date() for t in times if t <= now]
    return [days.count(d) for d in _dates(now)]


def pace(boards: list[dict[str, Any]], unreadable: list[dict[str, str]], merged: dict[str, list[int] | None], now: float) -> dict[str, Any]:
    """Per day of `_dates`: `merged`, the pull requests merged over the repositories that could be read (`merged` maps each repository to its `day_counts`, None where there is no checkout; None when none could be read),
    and `items`, the items completed with outcome done on `boards` (None when no board could be read). Beside them the names counted and not counted."""
    read = [c for c in merged.values() if c is not None]
    return {"dates": [d.isoformat() for d in _dates(now)],
            "merged": [sum(day) for day in zip(*read, strict=True)] if read else None,
            "repos": [r for r, c in merged.items() if c is not None], "no_repos": [r for r, c in merged.items() if c is None],
            "items": day_counts([x["completed"] for b in boards for x in b["items"]], now) if boards else None,
            "boards": [b["board"] for b in boards], "unread": [u["board"] for u in unreadable], "left_out": sum(b["left_out"] for b in boards)}


def daily(boards: list[dict[str, Any]], now: float) -> dict[str, dict[str, Any]]:
    """{repository: {days: [{date, n, median}] for the last GRAPH_DAYS days of the board's zone ([instance] timezone), oldest first, week: the median over the items completed in the last WEEK_DAYS × 24 hours}}, by each item's
    completion time. A day with no item has n 0 and median None, never 0."""
    zone = _cfg.tz()
    dates = _dates(now)
    found: dict[str, list[tuple[float, float]]] = {}
    for b in boards:
        for r in b["items"]:
            for repo, minutes in r["repos"].items():
                found.setdefault(repo, []).append((r["completed"], minutes))
    out = {}
    for repo, rows in found.items():
        by_date: dict[dt.date, list[float]] = {}
        for at, minutes in rows:
            by_date.setdefault(dt.datetime.fromtimestamp(at, zone).date(), []).append(minutes)
        week = [m for at, m in rows if at >= now - WEEK_DAYS * 86400]
        out[repo] = {"days": [{"date": d.isoformat(), "n": len(xs), "median": quantile(xs, 0.5) if xs else None} for d in dates for xs in [by_date.get(d, [])]],
                     "week": quantile(week, 0.5) if week else None}
    return out
