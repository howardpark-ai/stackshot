"""green_tick.py: a pull request that is green and mergeable and nobody moves.

A pull request tied to an open board item (service/merge_progress.py `_merge_tied`: an anchor scoped to the item, the description naming `board#N`, the item's own words; an item the body names or an anchor ties owns the pull request, and the item's own words are used only for one nobody owns) can sit green and mergeable with
no one queueing it and no wait stored on the item. The pass reads the open pull requests of the repositories in `[green_pr] repos` and of the repositories of the pull requests anchored to open items (one list call per repository, paced by `[check] github_minutes`), asks GitHub for the
state of each one that is tied to an item the board shows as live (an item waiting, held or in the owner's lane is left out by `_merge_tied`: that is the stated wait), and keeps when each one turned
green (<state>/green-pr.json, the clock restarts when the head commit changes, when the pull request stops being green or is queued, and starts when the pass first sees it green). "Green and mergeable" is
GitHub's `mergeable_state` "clean" on a pull request that is open and not a draft (the same word as GraphQL's mergeStateStatus CLEAN, in lower case): every required check passed and nothing blocks the merge.

A pull request is queued when GitHub shows auto-merge enabled on it, or when a marker file exists at <state>/queued/<owner>__<repo>/<number> (a queue writes it when it takes the pull request, and removes it when
it merges or drops it; a marker not touched for `MARKER_HOURS` hours is not read, so one a queue forgot silences nothing for long).
A pull request of the repository release.sh serves that is listed in release.sh's own queue (<state>/releases/queue) is queued too, and so is one that is an entry of its repository's GitHub merge queue (one GraphQL read per repository per pass, only for a
repository with a green pull request that is not queued otherwise; an answer that fails, or a repository with no merge queue, is "unknown": the pull request is then not counted as queued).
A pull request the release feeder says it will queue by itself (core/release_running.py `waiting`: its list for this head, not yet stale) is treated as queued here, unless its body holds the release.

After `[green_pr] minutes` (30) green, unqueued and with no wait (a pull request whose body holds the release, `Release: hold (<tag>: <why>)`, gets its own notice when the hold has stood that long: held on purpose, the tag and why, who owns the hold; tag `hold_pr`, a wake route, no ladder): (1) the item's mover is told once per hour ("PR <repo>#<n> has been green and mergeable for <m> min and is not queued or waiting"), a History line on
the item says it, and a front agent gets the History line alone (as `ladder_quiet_look` does: no item notice wakes one); (2) `minutes` after the first notice, still green and unqueued, the item enters the
one ladder at its look rung (`ladder_enter_quiet`, as the dates pass does), once per episode, when `[ladder] enabled` is on; the stall pass then walks the rungs. With the ladder off, the hourly notice is all.
Neither happens while the newest verification verdict on the head commit is FAIL: nothing should be queued there. The comments are read only when one of the two is due (after a FAIL, at most every ten minutes); a list that cannot be read silences nothing.

Feeder-skipped check (same pass, same notice kind): the release feeder never queues a pull request that conflicts with main, has a failed check, or is a draft, and says nothing. Only a pull request of a repository released here (`releases`) is looked at. A tied one that reads as one of
these (from the detail already read: `mergeable_state` dirty or `mergeable` false; `unstable`; draft; a `blocked` one only when a check run on its head failed, one more read of the commit's check runs, and of its workflow runs when a name is listed in several suites, so a run replaced in another suite does not count; made when it is due and at most every ten minutes)
for `minutes` (30 from when the pass first read it as skipped, kept in <state>/green-pr.json `skipped` with the head, the first-seen time and the reason) tells its item's mover once. A new head restarts the clock; a changed reason keeps the first-seen
time and takes the new reason; a pull request that stops being skipped, closes or merges drops its record. A body line `Release: hold` never alarms as skipped. A green pull request without a verdict is not covered.

Second check: an item whose `next` line says a step waits for a pull request ("waits for PR 482") while no wait is stored on it (no `after`, no event wait, no date) is flagged once per wording: a History line
and a notice to its mover to store an event wait (pr_released or pr_merged) or remove the line.

Merge queue removals (same pass): a pull request that leaves the merge queue unmerged keeps no mark on the pull request itself (its `updated_at` does not move), so for the open, non-draft pull requests
tied to an item (waiting, held and owner's-lane items included) the newest queue event is read, one GraphQL query per repository for `QUEUE_BATCH` of them, and `merge_progress.queue_line` writes it on the item.
A removal because it merged is none; a query that fails writes nothing and is made again next pass.

A service module: it reads the store and writes an item only through `writes.save` under the item lock. A suite that replaces a function or the clock of the pass sets it on this module (and `time` here).

Imports point down only: this module imports the domain, core and the services beside it, never web/ and never audit/."""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import re
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Any

from stackshot.anchors import anchors as _anc
from stackshot.anchors import event_log as _events
from stackshot.anchors import merge_log as _mlog
from stackshot.core import check_runs as _runs
from stackshot.core import config as _cfg
from stackshot.core import release_running as _relrun
from stackshot.core import review_verdicts as _verdicts
from stackshot.github import ghsync as _gh
from stackshot.model import holders as _holders
from stackshot.model import merge_tie as _mtie
from stackshot.model.ids import _norm_id
from stackshot.service import checks as _checks
from stackshot.service import item_read as _item_read
from stackshot.service import ladder as _laddersvc
from stackshot.service import merge_progress as _mp
from stackshot.service import pr_link as _prlink
from stackshot.service import released_live as _rlive
from stackshot.service import stall as _stallsvc
from stackshot.service import telling as _telling
from stackshot.service import writes as _writes
from stackshot.service.items import open_items as _open_items
from stackshot.service.stall_hooks import hooks as _hooks
from stackshot.service.store import _load, _load_open
from stackshot.waits import handoff as _ho
from stackshot.waits import stall as _stall
from stackshot.waits import watchers as _watch
from stackshot.core import atomic as _atomic
from stackshot.core import proc as _proc
from stackshot.model.item import is_open, meta_of

REALARM_S = 3600.0          # one notice per pull request per hour
MARKER_HOURS = 6.0          # a queued marker not touched for this long is not read
LIST_MAX = 100              # open pull requests read per repository (one page)
COMMENT_PAGES = 5           # pages of LIST_MAX comments read for a verdict
LAST = [0.0]                # when the pass last ran (its pace is [check] github_minutes)
LOCK = threading.Lock()

WAITS_FOR_PR = re.compile(r"^(?!.*\bnobody\b.*\bwaits?\b)(?!.*\bany\s*more\b).*?\bwaits?\s+(?:for|on)\s+(?:the\s+)?(?:[\w.-]+\s+)?PRs?\s*#?\d+", re.I | re.S)   # "waits for PRs 12 and 13", "waits for the widgets PR 3"; not "nobody waits for PR 5", not "... any more"


def green_repos() -> list[str]:
    """The repositories whose open pull requests are read: `[green_pr] repos` (a list of "owner/repo"), and the repository of every pull request anchored to an open item (the anchor is how a builder ties its pull
    request to the item, so a repository nobody anchored to is not read)."""
    src: list[str] = list(_cfg.GREEN_PR_REPOS.value())
    for gid, keys in _rlive.released_anchors().items():
        try:
            if _load_open(gid) is not None:
                src.extend(k.partition("#")[0] for k in keys)
        except Exception:  # noqa: BLE001  — an item that cannot be read adds none
            continue
    return [r for r in dict.fromkeys(_cfg.canon_repo(x.strip().strip("/")) for x in src) if r and "/" in r]


def green_minutes() -> float:
    """`[green_pr] minutes` (30): how long a pull request may be green and mergeable, unqueued and with no wait, before its item's mover is told."""
    return _cfg.GREEN_PR_MINUTES.value()


def _state_path() -> Path:
    return _cfg.state("green-pr.json")


def _load_state() -> dict[str, Any]:
    try:
        d = json.load(open(_state_path(), encoding="utf-8"))
    except Exception:  # noqa: BLE001
        d = {}
    d = d if isinstance(d, dict) else {}
    prs = d["prs"] if isinstance(d.get("prs"), dict) else {}
    keep: dict[str, Any] = {}
    for k, rec in prs.items():      # a record that is no object, or whose clock is no number, is repaired (the clock restarts) or dropped: one bad record must not stop every pass
        if not isinstance(rec, dict):
            continue
        since = rec.get("since")
        if since is not None and (isinstance(since, bool) or not isinstance(since, (int, float))):
            rec = {k2: v for k2, v in rec.items() if k2 not in ("since", "alarm_at", "ladder_at")}
        keep[k] = rec
    sk = d["skipped"] if isinstance(d.get("skipped"), dict) else {}
    return {"prs": keep, "flags": d["flags"] if isinstance(d.get("flags"), dict) else {},
            "skipped": {k: r for k, r in sk.items() if isinstance(r, dict) and isinstance(r.get("since"), (int, float)) and not isinstance(r.get("since"), bool)}}


def _save_state(st: dict[str, Any]) -> None:
    try:
        p = _state_path(); p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_suffix(".tmp"); _atomic.write_text(p, json.dumps(st) + "\n", tmp=tmp)
    except Exception as e:  # noqa: BLE001
        print(f"green pr: state not saved: {e.__class__.__name__}: {e}", file=sys.stderr, flush=True)


def marker_path(repo: str, n: int) -> Path:
    """<state>/queued/<owner>__<repo>/<number>: the file a queue writes while it holds the pull request."""
    return _cfg.state("queued", repo.replace("/", "__"), str(int(n)))


_ORIGIN: dict[str, str] = {}


def _own_repo() -> str:
    """The repository release.sh serves (the origin of [paths] repo), lower-case "owner/repo"; "" when it cannot be read."""
    root = str(_cfg.path("paths", "repo"))
    if root not in _ORIGIN:
        try:
            u = _proc.git(root, "config", "--get", "remote.origin.url", text=True, timeout=10).stdout.strip()
        except (OSError, subprocess.SubprocessError):
            u = ""
        m = re.search(r"github\.com[:/]+([^/\s]+/[^/\s]+?)(?:\.git)?/?$", u)
        if not m:
            return ""      # not kept: the next pass reads it again
        _ORIGIN[root] = _cfg.canon_repo(m.group(1))
    return _ORIGIN[root]


def release_queue() -> set[int]:
    """The pull request numbers in release.sh's own queue (<state>/releases/queue: numbers, one a line)."""
    try:
        return {int(x) for x in open(_cfg.state("releases", "queue"), encoding="utf-8").read().split() if x.isdigit()}
    except OSError:
        return set()


MERGE_QUEUE_QUERY = ("query($org: String!, $repo: String!, $branch: String!, $after: String) { repository(" + "own" + "er: $org, name: $repo) { mergeQueue(branch: $branch) { entries(first: 100, after: $after) "
                     "{ pageInfo { hasNextPage endCursor } nodes { pullRequest { number } } } } } }")
QUEUE_PAGES = 5      # pages of 100 entries read per queue; a queue longer than that is read as far as this, and the rest counts as not queued (the notice is the same one any unqueued pull request gets)


def _queue_entries(repo: str, branch: str = "main") -> set[int] | None:
    """The numbers of the pull requests in the GitHub merge queue of `repo`'s `branch`; None when that is not known (no merge queue on the branch, an error, a rate limit): never raises.
    One page holds 100 entries, so the pages are followed by the cursor (up to QUEUE_PAGES): a pull request past position 100 is still seen as queued, not given a false notice."""
    try:
        c = _checks.check_gh(repo)
        org, _, name = repo.partition("/")
        out: set[int] = set()
        after: str | None = None
        for _page in range(QUEUE_PAGES):
            v: dict[str, Any] = {"org": org, "repo": name, "branch": branch}
            if after:
                v["after"] = after
            r = c.request("POST", "/graphql", {"query": MERGE_QUEUE_QUERY, "variables": v}, read=True)
            if not isinstance(r, dict) or r.get("errors"):
                return None
            mq = (((r.get("data") or {}).get("repository") or {}).get("mergeQueue"))
            if not isinstance(mq, dict):
                return None
            es = mq.get("entries") or {}
            out |= {int(x["pullRequest"]["number"]) for x in (es.get("nodes") or []) if isinstance(x, dict) and isinstance(x.get("pullRequest"), dict)}
            pi = es.get("pageInfo") or {}
            after = str(pi.get("endCursor") or "")
            if not pi.get("hasNextPage") or not after:
                break
        return out
    except Exception as e:  # noqa: BLE001  — unknown, not queued: the pass goes on as it did before the merge queue was read
        print(f"green pr: {repo} merge queue not read: {e.__class__.__name__}: {str(e)[:120]}", file=sys.stderr, flush=True)
        return None


QUEUE_BATCH = 50      # pull requests asked about in one query
_EVENT_FIELDS = ("state timelineItems(last: 1, itemTypes: [ADDED_TO_MERGE_QUEUE_EVENT, REMOVED_FROM_MERGE_QUEUE_EVENT]) "
                 "{ nodes { __typename ... on AddedToMergeQueueEvent { createdAt } ... on RemovedFromMergeQueueEvent { reason createdAt } } }")


def _queue_events(repo: str, numbers: list[int]) -> dict[int, tuple[bool, float, str]]:
    """{number: (removed, epoch, reason)}: the newest merge queue event of each of the pull requests `numbers` of `repo` that is still open and has one. A removal whose reason is "merged" is left out.
    A batch that cannot be read adds nothing: never raises."""
    out: dict[int, tuple[bool, float, str]] = {}
    org, _, name = repo.partition("/")
    for i in range(0, len(numbers), QUEUE_BATCH):
        batch = numbers[i:i + QUEUE_BATCH]
        query = ("query($org: String!, $repo: String!) { repository(" + "own" + "er: $org, name: $repo) { "
                 + " ".join(f"p{int(n)}: pullRequest(number: {int(n)}) {{ {_EVENT_FIELDS} }}" for n in batch) + " } }")
        try:
            r = _checks.check_gh(repo).request("POST", "/graphql", {"query": query, "variables": {"org": org, "repo": name}}, read=True)
            if not isinstance(r, dict) or r.get("errors"):
                print(f"green pr: {repo} queue events not read: {str(r)[:120]}", file=sys.stderr, flush=True)
                continue
            got = (r.get("data") or {}).get("repository") or {}
            for n in batch:
                p = got.get(f"p{int(n)}") or {}
                nodes = [x for x in ((p.get("timelineItems") or {}).get("nodes") or []) if x]
                if p.get("state") != "OPEN" or not nodes:
                    continue
                removed = nodes[-1]["__typename"] == "RemovedFromMergeQueueEvent"
                reason = str(nodes[-1].get("reason") or "")
                if removed and reason.lower() == "merged":
                    continue
                out[int(n)] = (removed, dt.datetime.fromisoformat(str(nodes[-1]["createdAt"]).replace("Z", "+00:00")).timestamp(), reason)
        except Exception as e:  # noqa: BLE001  — unknown: nothing is written, the next pass asks again
            print(f"green pr: {repo} queue events not read: {e.__class__.__name__}: {str(e)[:120]}", file=sys.stderr, flush=True)
    return out


def _queue_removals(rows: list[dict[str, Any]], now: float) -> list[str]:
    """Write the merge queue removals (and re-entries) of the listed pull requests on the items tied to them. → the items written."""
    rows = [r for r in rows if not r["draft"]]      # a draft cannot be queued
    if not rows:
        return []
    ties = _mp._merge_tied([{"repo": r["repo"], "n": r["n"], "refs": r["refs"]} for r in rows], now, waiting=True)
    waiting = getattr(ties, "waiting", set())
    want: dict[str, list[tuple[int, str, dict[str, str]]]] = {}
    for row, key, tied in ties:
        if any(g not in waiting or how != _mtie.WORDS for g, how in tied.items()):
            want.setdefault(_cfg.canon_repo(row["repo"]), []).append((int(row["n"]), key, tied))
    acted: list[str] = []
    for repo, prs in want.items():
        events = _queue_events(repo, [n for n, _key, _tied in prs])
        for n, key, tied in prs:
            if n in events:
                removed, at, reason = events[n]
                acted += _mp.queue_line(key, tied, waiting, removed, at, reason, now)
    return acted


def queued(repo: str, n: int, auto_merge: Any, now: float, entries: set[int] | None = None) -> bool:
    """Is the pull request queued: GitHub shows auto-merge on it, it is one of `entries` (the numbers in its repository's GitHub merge queue, None when unknown), a marker file for it was touched within `MARKER_HOURS`,
    or (a pull request of the repository release.sh serves) it is in release.sh's queue, here or as the box that runs release.sh last told it."""
    if auto_merge or (entries is not None and int(n) in entries):
        return True
    try:
        if now - marker_path(repo, n).stat().st_mtime < MARKER_HOURS * 3600.0:
            return True
    except OSError:
        pass
    return (int(n) in release_queue() or int(n) in _relrun.queue_told()) and bool(_own_repo()) and _cfg.canon_repo(repo) == _own_repo()


def _client_get(repo: str, rest: str, params: dict[str, Any] | None = None) -> Any:
    c = _checks.check_gh(repo)
    path = c.repo_path(rest) if getattr(c, "repo_id", 0) else f"/repos/{repo}{rest}"
    return c.request("GET", path, params=params, etag=True)


def _open_prs(repo: str, theirs: set[str]) -> list[dict[str, Any]] | None:
    """The open pull requests of `repo` as {repo, n, refs, sha, draft, base} (base: the branch the pull request merges into, which is the branch of the merge queue it waits in); None when GitHub could not be read (the repository's records are left as they are)."""
    try:
        r = _client_get(repo, "/pulls", {"state": "open", "per_page": LIST_MAX})
    except (_gh.GitHubDown, _gh.GitHubError) as e:
        print(f"green pr: {repo} not listed: {e.__class__.__name__}: {str(e)[:120]}", file=sys.stderr, flush=True)
        return None
    out: list[dict[str, Any]] = []
    for p in r if isinstance(r, list) else []:
        try:
            out.append({"repo": repo, "n": int(p["number"]), "refs": _mlog.refs(p.get("body"), _mlog.anchored_in(theirs, str(_anc.anchor_id(f"github:{repo}#{int(p['number'])}")))), "sha": str((p.get("head") or {}).get("sha") or ""), "draft": bool(p.get("draft")), "body": str(p.get("body") or ""),
                        "base": str((p.get("base") or {}).get("ref") or "main"), "head_ref": str((p.get("head") or {}).get("ref") or ""),
                        "own": _cfg.canon_repo(str(((p.get("head") or {}).get("repo") or {}).get("full_name") or "")) == _cfg.canon_repo(repo)})      # own: a branch of the repository itself, not a fork's
        except (KeyError, TypeError, ValueError):
            continue
    return out


def _detail(repo: str, n: int) -> dict[str, Any] | None:
    try:
        r = _client_get(repo, f"/pulls/{int(n)}")
    except (_gh.GitHubDown, _gh.GitHubError) as e:
        print(f"green pr: {repo}#{n} not read: {e.__class__.__name__}: {str(e)[:120]}", file=sys.stderr, flush=True)
        return None
    return r if isinstance(r, dict) else None


def is_green(d: dict[str, Any]) -> bool:
    """Open, not a draft, `mergeable_state` clean."""
    return d.get("state") == "open" and not d.get("draft") and not d.get("merged") and str(d.get("mergeable_state") or "").lower() == "clean"


def _tell_mover(gid: str, who: str, text: str, line: str, now: float, tag: str, notify: bool = True) -> bool:
    """The History line on the item and, for a session that is no front agent, the notice (`notify` False writes the line only, with its reason). → whether the item was saved."""
    with _writes.ITEM_LOCK:
        item = _load(gid)
        if not is_open(item):
            return False
        meta = item.setdefault("metadata", {})
        front = bool(who) and _telling.front_keeper(who, str(meta.get("project") or ""))[0]
        _stall.note(meta, now, line + (": no notice is sent to a front agent" if front else "" if notify else ": the conflict wake tells the builder, no notice is sent here"), width=300)
        _writes.save(gid, item, note="green pr: " + line[:80])
        link = _telling.notice_link(gid)
    if notify and who and _ho.is_session_name(who) and not front:
        _telling.tell_woken(gid, _hooks().session_id(who) or who, f"[stackshot] {text} → {link}", tag=tag)
    return True


def _verdict_failed(repo: str, n: int, sha: str) -> bool:
    """Is the newest verification verdict on the head commit `sha` a FAIL (anchors/event_log.py's line and authors; the login the sessions post as is `[anchor_hub] github_login`)? False when the comments cannot all be read."""
    try:
        server = _verdicts.on(repo)
    except _verdicts.Unreadable as e:      # the switch cannot be read: the comments are read, as with it off
        print(f"green pr: {repo}#{n} verdict switch not read: {e.__class__.__name__}", file=sys.stderr, flush=True)
        server = False
    try:
        if server:      # only the server's verdicts count there, no comment
            return _verdicts.lookup(repo, pr=int(n), head=sha)["verdict"] in ("FAIL", "UNCLEAR")
    except (_verdicts.Unreadable, OSError) as e:
        print(f"green pr: {repo}#{n} verdicts not read: {e.__class__.__name__}", file=sys.stderr, flush=True)
        return False
    me = str(_cfg.get("anchor_hub", "github_login") or "").strip()
    last = ""
    for page in range(1, COMMENT_PAGES + 1):      # GitHub lists them oldest first
        try:
            r = _client_get(repo, f"/issues/{int(n)}/comments", {"per_page": LIST_MAX, "page": page})
        except (_gh.GitHubDown, _gh.GitHubError) as e:
            print(f"green pr: {repo}#{n} comments not read: {e.__class__.__name__}: {str(e)[:120]}", file=sys.stderr, flush=True)
            return False
        if not isinstance(r, list):
            return False
        for c in r:
            if isinstance(c, dict) and _events.verdict_author(c, me):
                outcome, head = _events.verdict_of(c.get("body"))
                if head == sha:
                    last = outcome
        if len(r) < LIST_MAX:
            return last == "FAIL"
    return False


HOLD_TAG = "hold_pr"      # the held pull request's notice: its own tag, as `green_pr` (the green, skipped and next-line notices) is: both are wake tags (`wake_route.WAKE_TAGS`), and `tests/alarm_tags_scenario.py` fails on a tag sent here that is not


def _alarm(key: str, row: dict[str, Any], rec: dict[str, Any], gids: list[str], now: float, minutes: float, ladder_on: bool) -> list[str]:
    """One PR's step when it is past the minutes: the hourly notice, then the ladder, neither while its head's verdict is FAIL. → the items acted on."""
    gid = gids[0]
    item = _load_open(gid)
    if item is None:
        return []
    who = _stallsvc.stall_mover(gid, item)
    held = hold_of(row.get("body"))
    age = int((now - float(rec["hold_since"] if held and rec.get("hold_since") else rec["since"])) // 60)
    shown = _gh.shown(gid)
    notice = not rec.get("alarm_at") or now - float(rec["alarm_at"]) >= REALARM_S
    ladder = bool(not notice and not held and ladder_on and not rec.get("ladder_at") and who and _ho.is_session_name(who) and now - float(rec["alarm_at"]) >= minutes * 60.0)
    if not (notice or ladder) or now - float(rec.get("failed_at") or 0.0) < SKIP_CHECK_S:
        return []
    if _verdict_failed(row["repo"], row["n"], rec["sha"]):      # nothing to queue
        rec["failed_at"] = now
        return []
    if notice and held:
        tag, why = held
        said = f"`Release: hold ({tag}: {why})`" if tag else "a `Release: hold` line"
        owner = who or "the item's mover"
        text = (f"PR {key} is held on purpose and nobody has lifted the hold for {age} min ({shown}). Its body says {said}, so it is not queued. {owner} owns the hold. "
                f"If what it waits for has happened, remove the hold line and queue the pull request. If the hold stands, store the wait on the item (an event wait, kind pr_released or pr_merged) "
                f"so the server watches it and stops asking. This is told again every hour.")
        if _tell_mover(gid, who, text, f"PR {key} is held on purpose ({tag + ': ' + why if tag else 'no reason given'}) and not lifted for {age} min", now, HOLD_TAG):
            rec["alarm_at"] = now
            return [gid]
        return []
    if notice:
        text = (f"PR {key} has been green and mergeable for {age} min and is not queued or waiting ({shown}). Queue it for release or merge it. If something has to happen first, "
                f"store the wait on the item (an event wait, kind pr_released or pr_merged) so the server watches it. If nothing moves in {minutes:g} minutes the item goes up the stall ladder.")
        if _tell_mover(gid, who, text, f"PR {key} has been green and mergeable for {age} min and is not queued or waiting", now, "green_pr"):
            rec["alarm_at"] = now
            return [gid]
        return []
    if ladder:
        if _laddersvc.ladder_enter_quiet(gid, who, now, f"PR {key} green and mergeable for {age} min, not queued or waiting"):
            rec["ladder_at"] = now
            return [gid]
        rec["ladder_at"] = now      # the item is not the mover's to ladder now (a wait, a new mover, already on the ladder): not asked again for this episode
    return []


HOLD_LINE = re.compile(r"(?m)^Release: hold")       # the feeder's own word: a pull request whose body holds the release is never pushed at
HOLD_FORM = re.compile(r"(?m)^Release: hold \(([A-Za-z-]+): (.*\S.*)\)[ \t]*$")      # the feeder's full form, `Release: hold (<tag>: <why>)`; any tag reads (unverified is the builder's own until its verdict is posted)


def hold_of(body: Any) -> tuple[str, str] | None:
    """The hold a pull request body states: (tag, why) for `Release: hold (<tag>: <why>)`, ("", "") for a bare `Release: hold` line of another form, None when the body holds nothing. No form is refused."""
    text = str(body or "")
    m = HOLD_FORM.search(text)
    if m:
        return m.group(1), m.group(2).strip()
    return ("", "") if HOLD_LINE.search(text) else None
FAILED_CONCLUSIONS = {"failure", "cancelled", "timed_out", "startup_failure", "action_required", "stale"}      # the feeder's list, in GitHub REST's lower case
SKIP_CHECK_S = 600.0        # a blocked pull request's check runs are read at most this often
SKIP_WHY = {"conflict": "it conflicts with main", "check": "a required check failed", "draft": "it is a draft"}
SKIP_DO = {"conflict": "Rebase it on main and resolve the conflict.", "check": "Fix the failing check (or re-run it if it was a flake).", "draft": "Mark it ready for review, or close it if it is not going to ship."}


def _workflow_runs(repo: str, sha: str) -> list[Any] | None:
    """The head commit's workflow runs (first page); None when GitHub refuses the read, so a failed row still counts. GitHubDown is the caller's: nothing is told until it can be read."""
    try:
        r = _client_get(repo, "/actions/runs", {"head_sha": sha, "per_page": LIST_MAX})
    except _gh.GitHubDown:
        raise
    except _gh.GitHubError as e:
        print(f"green pr: {repo}@{sha[:8]} workflow runs not read: {e.__class__.__name__}: {str(e)[:120]}", file=sys.stderr, flush=True)
        return None
    return r.get("workflow_runs") if isinstance(r, dict) else None


def _failed_check(repo: str, sha: str) -> bool:
    """Did the newest run of a check on the head commit fail (core/check_runs.py; one read of the commit's check runs, first page, and one of its workflow runs when a name is listed in several suites); False when that cannot be read."""
    try:
        r = _client_get(repo, f"/commits/{sha}/check-runs", {"per_page": LIST_MAX})
        runs = r.get("check_runs") if isinstance(r, dict) else None
        runs = _runs.newest(runs or [], lambda: _workflow_runs(repo, sha))
    except (_gh.GitHubDown, _gh.GitHubError) as e:
        print(f"green pr: {repo}@{sha[:8]} checks not read: {e.__class__.__name__}: {str(e)[:120]}", file=sys.stderr, flush=True)
        return False
    return any(str(x.get("conclusion") or "").lower() in FAILED_CONCLUSIONS for x in runs)


def releases(repo: str) -> bool:
    """Are this repository's pull requests released here: it is the one release.sh serves, or one [released.repos] lists. Of any other (a contribution to someone else's project) there is no release feeder to skip it."""
    r = _cfg.canon_repo(repo)
    return r == _own_repo() or r in _cfg.released_repos()


def skip_reason(d: dict[str, Any], row: dict[str, Any]) -> str | None:
    """Why the release feeder skips an open pull request, from the detail already read: "draft", "conflict", "check" (GitHub's `unstable`: a check failed), "blocked" (required checks or a
    review hold the merge: whether a check failed is read only when the pull request is about to be told), or None (nothing the feeder skips on, a hold, or not open). A body line `Release: hold` is the owner's stated hold: never told."""
    if d.get("state") != "open" or d.get("merged") or HOLD_LINE.search(str(row.get("body") or d.get("body") or "")):
        return None
    ms = str(d.get("mergeable_state") or "").lower()
    if d.get("draft") or row.get("draft") or ms == "draft":
        return "draft"
    if ms == "dirty" or d.get("mergeable") is False:
        return "conflict"
    return {"unstable": "check", "blocked": "blocked"}.get(ms)


def _skip_step(key: str, gids: list[str], row: dict[str, Any], d: dict[str, Any], sha: str, skipped: dict[str, dict[str, Any]], now: float, minutes: float) -> list[str]:
    """One live pull request's step in the feeder-skipped alarm. The record (`skipped[key]`: head sha, when it first read as skipped, the reason, when its item was told) is dropped when the pull request is not
    skipped, restarts on a new head, and keeps its first-seen time when the reason changes. After `minutes` the item's mover is told once, whatever the reason does later. → the items acted on."""
    why = skip_reason(d, row) if releases(row["repo"]) else None
    rec = skipped.get(key)
    if why is None:
        skipped.pop(key, None)
        return []
    if rec is None or rec.get("sha") != sha:
        rec = skipped[key] = {"sha": sha, "since": now, "reason": why}
    elif not (why == "blocked" and rec.get("reason") == "check"):
        rec["reason"] = why
    if rec.get("told") or now - float(rec["since"]) < minutes * 60.0:
        return []
    if why == "blocked":      # required checks or a review: only a check that failed is a skip the pass can name
        if now - float(rec.get("checked_at") or 0.0) < SKIP_CHECK_S:
            return []
        rec["checked_at"] = now
        if not _failed_check(row["repo"], sha):
            return []
        why = rec["reason"] = "check"
    gid = gids[0]
    item = _load_open(gid)
    if item is None:
        return []
    age = int((now - float(rec["since"])) // 60)
    line = f"PR {key} has been skipped by the release feeder for {age} min: {SKIP_WHY[why]}"
    text = (f"{line} ({_gh.shown(gid)}). {SKIP_DO[why]} If something has to happen first, store the wait on the item (an event wait, kind pr_released or pr_merged) so the server watches it. "
            f"This is told once.")
    if _tell_mover(gid, _stallsvc.stall_mover(gid, item), text, line, now, "green_pr", notify=why != "conflict"):      # a conflict is the conflict wake's notice: the item gets the line only
        rec["told"] = now
        return [gid]
    return []


def _skip_drop(skipped: dict[str, dict[str, Any]], live: dict[str, list[str]], listed: set[str]) -> None:
    """A record of a pull request that merged, closed, or has no live item tied to it now is dropped (only for a repository whose list was read)."""
    for key in list(skipped):
        if _cfg.canon_repo(key.partition("#")[0]) in listed and key not in live:
            del skipped[key]


def _opened(gid: str) -> bool:
    try:
        return _load_open(gid) is not None
    except Exception:  # noqa: BLE001  — an id that names no item
        return False


def _tellable(row: dict[str, Any], key: str, t: dict[str, str], anchored: dict[str, set[str]]) -> list[str]:
    """The live items a pull request is told to. An open item that the pull request's body names (`board#N`) or that an anchor ties to it owns it: when there is one, only such an item is told, and none when it is
    the one the board shows waiting or held (that is the stated wait; another item's words that mention the number are no reason to tell that item). Only a pull request nobody owns goes by the items' own words."""
    named: set[str] = set()
    for ref in row.get("refs") or []:
        try:
            g = _norm_id(str(ref))
        except Exception:  # noqa: BLE001  — a word that only looks like an id
            continue
        named.add(g)
    named |= {g for g, ks in anchored.items() if key in ks}
    named = {g for g in named if _opened(g)}
    return sorted((g for g in t if g in named) if named else t, key=lambda g: (len(g), g))


def _green_pass(now: float, st: dict[str, Any]) -> list[str]:
    minutes = green_minutes()
    ladder_on = _laddersvc.ladder_on()
    prs: dict[str, dict[str, Any]] = st["prs"]
    rows: list[dict[str, Any]] = []
    listed: set[str] = set()
    theirs = _anc.other_boards_anchors()
    for repo in green_repos():
        got = _open_prs(repo, theirs)
        if got is not None:
            listed.add(repo); rows.extend(got)
    try:
        acted_link = _prlink.link(rows, now)      # a pull request that carries an item's public-safe name is anchored to that item before the tie is read
    except Exception as e:  # noqa: BLE001  — the link is an extra: the pass goes on without it
        acted_link = []
        print(f"green pr: pr link failed: {e.__class__.__name__}: {e}", file=sys.stderr, flush=True)
    try:
        acted_queue = _queue_removals(rows, now)
    except Exception as e:  # noqa: BLE001  — the queue lines never stop the pass
        acted_queue = []
        print(f"green pr: queue removals not written: {e.__class__.__name__}: {e}", file=sys.stderr, flush=True)
    tied = _mp._merge_tied([{"repo": r["repo"], "n": r["n"], "refs": r["refs"]} for r in rows], now) if rows else []
    anchored = _rlive.released_anchors()
    live: dict[str, list[str]] = {}
    for row, key, t in tied:
        ids = _tellable(row, key, t, anchored)
        if ids:
            live[key] = ids
    by_key = {f"{_cfg.canon_repo(r['repo'])}#{r['n']}": r for r in rows}
    for key in list(prs):
        if _cfg.canon_repo(key.partition("#")[0]) in listed and key not in live:
            del prs[key]      # merged or closed, or no live item is tied to it now (a wait, a hold, a close): the clock is dropped
    _skip_drop(st.setdefault("skipped", {}), live, listed)
    acted: list[str] = [*acted_link, *acted_queue]
    mq: dict[tuple[str, str], set[int] | None] = {}      # per repository and base branch, one read a pass
    for key, gids in live.items():
        row = by_key[key]
        d = _detail(row["repo"], row["n"])
        rec = prs.get(key) or {}
        if d is None:
            continue
        green = is_green(d) and not row["draft"]
        sha = str((d.get("head") or {}).get("sha") or row["sha"])
        try:
            acted += _skip_step(key, gids, row, d, sha, st["skipped"], now, minutes)
        except Exception as e:  # noqa: BLE001  — one pull request's failure never stops the rest
            print(f"green pr: {key} skip not checked: {e.__class__.__name__}: {e}", file=sys.stderr, flush=True)
        fed = green and not hold_of(row.get("body")) and _relrun.waiting(row["repo"], now).get(int(row["n"])) == sha      # the release feeder will queue it itself
        is_q = green and (fed or queued(row["repo"], row["n"], d.get("auto_merge"), now))
        if green and not is_q:      # the merge queue is read only when nothing else says queued
            qk = (row["repo"], row["base"])
            if qk not in mq:
                mq[qk] = _queue_entries(row["repo"], row["base"])
            is_q = queued(row["repo"], row["n"], d.get("auto_merge"), now, mq[qk])
        if not green or is_q:
            prs[key] = {"sha": sha}      # not green, a draft, queued, or the feeder's to queue: no clock
            continue
        if rec.get("sha") != sha or not rec.get("since"):
            rec = {"sha": sha, "since": now}      # a new head restarts the clock
        if hold_of(row.get("body")):      # the hold's own clock: a hold written after the pull request went green waits its 30 minutes too
            if not rec.get("hold_since"):
                rec["hold_since"] = now; rec.pop("alarm_at", None); rec.pop("ladder_at", None)
        else:
            rec.pop("hold_since", None)
        prs[key] = rec
        if now - float(rec.get("hold_since") or rec["since"]) >= minutes * 60.0 and now - float(rec["since"]) >= minutes * 60.0:
            try:
                acted += _alarm(key, row, rec, gids, now, minutes, ladder_on)
            except Exception as e:  # noqa: BLE001  — one pull request's failure never stops the rest
                print(f"green pr: {key} not acted on: {e.__class__.__name__}: {e}", file=sys.stderr, flush=True)
    return acted


def _next_flags(now: float, st: dict[str, Any]) -> list[str]:
    """The second check: a `next` line that says a step waits for a pull request on an item with no wait. → the items flagged."""
    flags: dict[str, str] = st["flags"]
    seen: dict[str, str] = {}
    acted: list[str] = []
    for gid, _p, it in _open_items():
        try:
            if _stall.not_due(it, now, lambda i_: _item_read._after_open(meta_of(i_))) or _holders._is_held(it):
                continue      # a wait is stored (or the item is the owner's): the line has its wait
            meta = meta_of(it)
            m = WAITS_FOR_PR.search(str(meta.get("next") or ""))
            if not m:
                continue
            h = hashlib.sha1(m.group(0).lower().encode("utf-8")).hexdigest()[:12]
            seen[gid] = h
            if flags.get(gid) == h:
                continue
            who = _stallsvc.stall_mover(gid, it)
            said = m.group(0)
            text = (f"{_gh.shown(gid)}: its next line says \"{said}\" but no wait is stored on the item, so nothing watches that pull request. Store an event wait (kind pr_released or pr_merged) "
                    f"or remove the line from next.")
            if _tell_mover(gid, who, text, f"next says \"{said}\" and no wait is stored: set an event wait (pr_released or pr_merged) or remove the line", now, "green_pr"):
                acted.append(gid)
                flags[gid] = h
        except Exception as e:  # noqa: BLE001
            print(f"green pr: {gid} next line not checked: {e.__class__.__name__}: {e}", file=sys.stderr, flush=True)
    for gid in list(flags):
        if gid not in seen:
            del flags[gid]      # the line is gone or the item has its wait: a later wording is flagged again
    return acted


def green_tick(now: float | None = None) -> list[str]:
    """The pass (the runner calls it every minute, `[check] github_minutes` paces it): the items acted on, by id."""
    if _watch.holding():
        return []
    now = time.time() if now is None else now
    if not _stallsvc.stall_on(now):
        return []
    if now - LAST[0] < _checks.check_gh_every():
        return []
    LAST[0] = now
    with LOCK:
        st = _load_state()
        acted: list[str] = []
        for fn in (_green_pass, _next_flags):
            try:
                acted += fn(now, st)
            except Exception as e:  # noqa: BLE001  — one check's failure never stops the other
                print(f"green pr: {fn.__name__} failed: {e.__class__.__name__}: {e}", file=sys.stderr, flush=True)
        _save_state(st)
    if acted:
        _hooks().publish()
    return acted
