"""recheck.py: when an item closes, a pull request merges, or an item or a session is renamed, ask a model which lines that mention it are now wrong, and tell their keeper (docs/line-recheck.md). Off unless
`[recheck] enabled = true`.

A write only appends one line to `<state>/recheck-queue.jsonl` (`on_save`, `on_session_rename`): no model is called on a request. One thread of the server (`start`) reads that queue and the hub's merge log
(anchors/merge_log.py), waits `settle_minutes` so a keeper can fix the line themselves, then reads the lines as they are then. It reads this board's own store and pages alone, never a second brain marked
`shared`. It never edits a line, and it never writes to a person.

A line there is no room for (more than eight on a trigger, or no room under the daily cap) waits in `later` of `<state>/recheck.json` for a later
day. Every line judged, queued, expired or dropped is one row of `<state>/recheck.jsonl`."""
from __future__ import annotations

import contextlib
import fcntl
import hashlib
import json
import math
import os
import re
import sys
import threading
import time
from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any

from stackshot.anchors import merge_log as _mlog
from stackshot.core import config as _cfg
from stackshot.core import members as _members
from stackshot.core import readonly as _ro
from stackshot.core import store as _cstore
from stackshot.core.lines import MSG_MAX
from stackshot.fleet import clients as _clients
from stackshot.fleet import sessions_registry as _sr
from stackshot.model import recheck_lines as _lines
from stackshot.service import translate_spend as _spend
from stackshot.model.item import is_completed, meta_of
from stackshot.core import atomic as _atomic

DEFAULT_MODEL = "global.anthropic.claude-sonnet-5-6"
SENDER = "stackshot line check"
SETTLE_MINUTES = 30
PER_TRIGGER = 8         # lines judged for one trigger on its own day; the rest wait for a later day
QUEUE_DAYS = 7          # how long a waiting line is worth judging: a week is more than a busy stretch at the cap takes, and an older change is stale news to its keeper
QUEUE_MAX = 500         # waiting lines kept; past it the oldest is dropped. Days of judging at the example cap, so only a flood reaches it
CHANGE_CHARS = 1500     # of what changed in a keeper's message: a line that waited through several changes names them all, and the message has a limit
TRIES = 3               # passes a model that cannot be called, or a message that is not sent, is given before it is given up
RETRY_S = 600
PASS_S = 60
MERGE_BACKLOG_S = 6 * 3600      # an older line of the merge log is no news
CLI_TOKENS = 1000       # more than the router's command adds to a call of its own


@dataclass(frozen=True)
class Settings:
    aws_profile: str
    region: str
    model: str
    daily_cap: Decimal | None
    settle_s: float
    queue_s: float
    via: str = ""         # as [translate] via: "router" = the [router] command, anything else = Amazon Bedrock


def settings() -> Settings | None:
    """`[recheck]`, or None when it is off (no section, or `enabled` not a TOML true)."""
    t = _cfg.get("recheck")
    if not isinstance(t, dict) or t.get("enabled") is not True:
        return None
    word = lambda k: str(t.get(k) or "").strip()      # noqa: E731
    wait = t.get("settle_minutes", SETTLE_MINUTES)
    if isinstance(wait, bool) or not isinstance(wait, (int, float)) or not 0 <= wait <= 1440:
        wait = SETTLE_MINUTES
    days = t.get("queue_days", QUEUE_DAYS)
    if isinstance(days, bool) or not isinstance(days, (int, float)) or not 0 <= days <= 90:
        days = QUEUE_DAYS
    return Settings(word("aws_profile"), word("region"), word("model") or DEFAULT_MODEL, _spend.cap_of(t.get("daily_cap_usd")), wait * 60, days * 86400, word("via"))


def _say(text: str) -> None:
    print(f"recheck: {text}", file=sys.stderr, flush=True)


# ---------------------------------------------------------------- what a write leaves

def _queue() -> Any:
    return _cfg.state("recheck-queue.jsonl")


def _note(kind: str, **fields: str) -> None:
    """One line of the queue. Never raises: nothing here may fail a write."""
    try:
        if settings() is None or _ro.is_read_only():
            return
        _mlog.append({"t": time.time(), "kind": kind, **fields}, _queue())
    except Exception as e:  # noqa: BLE001
        _say(f"not queued: {e.__class__.__name__}: {e}")


def on_save(gid: str, before: dict[str, Any] | None, item: dict[str, Any]) -> None:
    """writes.save calls it with the stored version before and the one saved: a close, or an open item's new subject."""
    if not before or _cstore.is_test(item):
        return
    if is_completed(item):
        if not is_completed(before):
            _note("close", gid=gid)
    elif str(before.get("subject") or "").strip() != str(item.get("subject") or "").strip():
        _note("renamed", gid=gid, old=str(before.get("subject") or "").strip())


def on_session_rename(old: str, new: str) -> None:
    old, new = str(old or "").strip(), str(new or "").strip()
    if old and new and old != new:
        _note("session", old=old, new=new)


# ---------------------------------------------------------------- the pending triggers

def _state() -> dict[str, Any]:
    try:
        with open(_cfg.state("recheck.json"), encoding="utf-8") as f:
            got = json.load(f)
        if isinstance(got, dict) and isinstance(got.get("pending"), dict):
            return got
    except FileNotFoundError:
        pass
    except (OSError, ValueError) as e:
        _say(f"the state file cannot be read, starting again from now: {e.__class__.__name__}")
    # a first run takes no backlog: what closed or merged before the switch was on is not looked at
    return {"queue_at": _size(_queue()), "merges_at": _size(_mlog.path()), "pending": {}}


def _size(path: Any) -> int:
    try:
        return os.path.getsize(path)
    except OSError:
        return 0


def _keep(state: dict[str, Any]) -> None:
    path = _cfg.state("recheck.json")
    tmp = path.with_name(path.name + ".tmp")
    _atomic.write_text(path, json.dumps(state), tmp=tmp)


def _appended(path: Any, offset: int) -> tuple[list[dict[str, Any]], int]:
    """The whole JSON lines of `path` from byte `offset` on, and the offset after them."""
    try:
        with open(path, "rb") as f:
            if offset > f.seek(0, 2) or offset < 0:
                offset = 0
            f.seek(offset)
            data = f.read()
    except OSError:
        return [], offset
    end = data.rfind(b"\n") + 1
    rows = []
    for raw in data[:end].splitlines():
        with contextlib.suppress(ValueError, RecursionError):
            row = json.loads(raw)
            if isinstance(row, dict):
                rows.append(row)
    return rows, offset + end


def _queued(pending: dict[str, Any], r: dict[str, Any], s: Settings) -> None:
    """One line of the queue into `pending`. ValueError for one of the wrong shape."""
    kind, t = r.get("kind"), r.get("t")
    fields = {"close": ("gid",), "renamed": ("gid", "old"), "session": ("old", "new")}.get(kind) if isinstance(kind, str) else None
    if fields is None or isinstance(t, bool) or not isinstance(t, (int, float)) or not math.isfinite(t) or not all(isinstance(r.get(f), str) for f in fields):
        raise ValueError(f"wrong shape (kind {str(kind)[:20]!r})")
    if kind == "session":
        key = f"session:{r['old']}:{r['new']}"
        if pending.pop(f"session:{r['new']}:{r['old']}", None):     # renamed back before anything was judged
            return
    else:
        key = f"{kind}:{r['gid']}"
    first = pending.get(key) or {}
    pending[key] = {**r, "old": first.get("old", r.get("old")), "id": first.get("id") or f"{key}@{int(t)}", "due": t + s.settle_s}


def _take_in(state: dict[str, Any], s: Settings, now: float) -> None:
    pending = state["pending"]
    rows, state["queue_at"] = _appended(_queue(), int(state.get("queue_at") or 0))
    for r in rows:
        try:
            _queued(pending, r, s)
        except Exception as e:  # noqa: BLE001  — the offset is past it: one bad line does not stop the rest, or any later pass
            _say(f"a queue line is skipped: {e.__class__.__name__}: {e}")
    merges, state["merges_at"] = _mlog.read(int(state.get("merges_at") or 0))
    for row in merges:
        try:
            m = _mlog.normal(row)
        except Exception:  # noqa: BLE001  — merge_progress logs a line of the wrong shape
            continue
        if m["ts"] >= now - MERGE_BACKLOG_S:
            pr = f"{_cfg.canon_repo(m['repo'])}#{m['n']}".lower()
            pending.setdefault(f"merge:{pr}", {"kind": "merge", "pr": pr, "id": f"merge:{pr}", "due": m["ts"] + s.settle_s})


# ---------------------------------------------------------------- the lines a trigger reaches

def _items() -> list[tuple[str, dict[str, Any]]]:
    from stackshot.service import store as _svcstore  # noqa: PLC0415  — imported by the writes this module is called from
    out = []
    for gid, _ in _cstore._item_files():
        try:
            item = _svcstore._load_open(gid)
        except Exception as e:  # noqa: BLE001
            _say(f"{gid} not read: {e.__class__.__name__}")
            continue
        if item is not None:
            out.append((gid, item))
    return out


def _page_keys() -> list[str]:
    """This board's pages: every brain it reads, but a second one marked `shared`, which holds the pages of people other than the board's."""
    from stackshot.projects import brains as _brains  # noqa: PLC0415
    from stackshot.projects import pages as _pages  # noqa: PLC0415
    fms, _ = _pages.read_pages()
    return sorted(k for k in fms if (b := _brains.for_key(k)).default or not b.shared)


def _page_lines(key: str) -> list[str]:
    from stackshot.projects import pages as _pages  # noqa: PLC0415
    return _lines.state_lines(_pages.ct_now(key) or "")


def _loaded(gid: str) -> dict[str, Any] | None:
    from stackshot.service import store as _svcstore  # noqa: PLC0415
    try:
        return _svcstore._load(gid)
    except Exception:  # noqa: BLE001
        return None


def _change(p: dict[str, Any], load: Any = None) -> str:
    """What changed, in words, for one trigger, read now; "" when the change has been undone. `load` reads the item: by default one that cannot be read counts as undone."""
    from stackshot.github import ghsync as _gh  # noqa: PLC0415
    kind = p["kind"]
    if kind in ("close", "renamed"):
        gid = str(p.get("gid") or "")
        item = (load or _loaded)(gid)
        if item is None or (is_completed(item)) != (kind == "close"):
            return ""
        meta, shown, subject = meta_of(item), _gh.shown(gid), _lines.cut(item.get("subject"), 200)
        if kind == "close":
            how = _lines.cut(meta.get("outcome_text") or meta.get("reason"), 500)
            return f'{shown} "{subject}" was closed ({meta.get("outcome") or "no outcome"}).' + (f" How it ended: {how}" if how else "")
        if str(item.get("subject") or "").strip() == p.get("old"):
            return ""
        return f'{shown} was renamed from "{_lines.cut(p.get("old"), 200)}" to "{subject}".'
    if kind == "session":
        old, new = p["old"], p["new"]
        if _sr.same(old, new) is False:     # the old name is another session's now: a line that uses it may mean that one
            return ""
        new = _sr.display_name(new) or new
        return "" if new == old else f'The session "{old}" was renamed to "{new}".'     # equal: renamed back
    return f"The pull request {p['pr']} was merged."


def _found(p: dict[str, Any]) -> tuple[str, list[dict[str, Any]]]:
    """(what changed, in words; the lines that mention it) for one pending trigger, read now. ("", []) when the change has been undone."""
    from stackshot.github import ghsync as _gh  # noqa: PLC0415
    change = _change(p)
    if not change:
        return "", []
    kind, gid = p["kind"], str(p.get("gid") or "")
    skip = ""
    matches: Any
    if kind in ("close", "renamed"):
        from stackshot.core.instance import BOARD_URL  # noqa: PLC0415
        skip = gid
        rx = _lines.item_forms_re(_gh.id_forms(_gh.shown(gid)), _gh.item_link(BOARD_URL, gid))
        matches = lambda line, project, own: bool(rx.search(line))      # noqa: E731
    elif kind == "session":
        rx = _lines.word_re(p["old"])
        matches = lambda line, project, own: bool(rx.search(line))      # noqa: E731
    else:
        pr = p["pr"]
        anchored, pages = _anchors()
        repo = pr.rpartition("#")[0]
        numbers = _gh.item_numbers(g for g, _ in _cstore._item_files())
        # a number alone ("PR 12") counts only where the repository is known: the item or its page has an anchor in it
        matches = lambda line, project, own: _lines.names_pr(line, pr, repo in anchored.get(own, ()) or project in pages.get(repo, ()), _cfg.canon_repo, numbers)      # noqa: E731
    found = []
    for key in _page_keys():
        found += [{"location": f"page:{key}", "where": f"page {key}, Current state", "project": key, "gid": "", "line": line}
                  for line in _page_lines(key) if matches(line, key, "")]
    for other, item in _items():
        if other == skip:
            continue
        meta = meta_of(item)
        project = str(meta.get("project") or "")
        found += [{"location": f"item:{other}:{field}", "where": f"{_gh.shown(other)}, {field}", "project": project, "gid": other, "line": line}
                  for field, line in _lines.item_lines(item.get("description"), meta.get("next")) if matches(line, project, other)]
    return change, found


def _anchors() -> tuple[dict[str, set[str]], dict[str, set[str]]]:
    """({item id: the repositories of the pull requests anchored to it}, {repository: the pages with an anchor in it}); both empty when the anchors cannot be read."""
    try:
        from stackshot.anchors import anchors as _anc  # noqa: PLC0415
        from stackshot.model import merge_tie as _mtie  # noqa: PLC0415
        from stackshot.service import merge_progress as _mp  # noqa: PLC0415
        from stackshot.service import released_live as _rlive  # noqa: PLC0415
        anchored = {g: {_mtie.repo_of(k) for k in keys} for g, keys in _rlive.released_anchors().items()}
        return anchored, _mtie.repo_pages(_anc.load(), _mp._anchor_repo)
    except Exception as e:  # noqa: BLE001
        _say(f"anchors not read: {e.__class__.__name__}: {e}")
        return {}, {}


# ---------------------------------------------------------------- the keeper, and the send

def keeper_of(row: dict[str, Any]) -> str:
    """Who fixes the line: the session an item's notices go to, else the keeper of the project; for a front agent the keeper behind it. "" for no one, and never a person."""
    from stackshot.service import telling as _telling  # noqa: PLC0415
    project = row["project"]
    item = _loaded(row["gid"]) if row["gid"] else None
    who = (_telling.holder(item) if item else "") or _telling.project_keeper(project)
    if not who:
        return ""
    front, behind = _telling.front_keeper(who, project)
    who = behind if front else who
    return "" if not who or _members.is_member(who) else who


def send(to: str, text: str) -> str:
    """The message, sent as a script's from inside the server; the message id. An error for one that was not passed on."""
    from stackshot.service import messaging as _messaging  # noqa: PLC0415
    out = _messaging._message(to, text, SENDER, "server", os.uname().nodename, False, name_items=False)
    if out.lower().startswith("not passed on"):
        raise RuntimeError(out[:200])
    found = re.search(r"^message id (m-[0-9a-f]+)", out, re.M)
    return found.group(1) if found else ""


# ---------------------------------------------------------------- one trigger

def _log_path() -> Any:
    return _cfg.state("recheck.jsonl")


def _logged(trigger: str) -> list[dict[str, Any]]:
    rows, _ = _appended(_log_path(), 0)
    return [r for r in rows if r.get("trigger") == trigger]


def _done(trigger: str) -> set[tuple[str, str]]:
    return {(r.get("location"), r.get("hash")) for r in _logged(trigger)}


def _judged(trigger: str) -> int:
    """The lines of this trigger that already had their turn under the cap: a later pass of it has only the room left over."""
    return sum(r.get("action") not in ("queued", "expired", "dropped", "skipped:cap") for r in _logged(trigger))


def _hash(line: str) -> str:
    return hashlib.sha256(" ".join(line.split()).encode()).hexdigest()[:16]


def _write(row: dict[str, Any], **more: Any) -> None:
    _mlog.append({"t": round(time.time(), 3), **{k: row[k] for k in ("trigger", "change", "location", "hash")}, "line": _lines.cut(row["line"]),
                  "verdict": "", "reason": "", "keeper": "", "model": "", "usd": "0", **more}, _log_path())


def make_model(s: Settings) -> Any:
    from stackshot.service import translate as _translate  # noqa: PLC0415  — the one model client of the server
    # one attempt a call, so a call that fails can have been billed once at most: a later pass is the retry
    return _translate.model_of(_translate.Settings(s.aws_profile, s.region, s.model, s.daily_cap, s.via), retries=0)


def _judge(model: Any, s: Settings, row: dict[str, Any]) -> bool:
    """Judge one line into `row`. False when the spend cap has no room for the call. A call that raises is charged the most it can have cost."""
    log = _cfg.state("recheck-spend.log")
    asked = _lines.question(row["change"], row["where"], row["line"])
    most = len((_lines.SYSTEM + asked).encode())       # a token is a byte at least
    if s.via == "router":
        most = 2 * (most + CLI_TOKENS)                 # the CLI adds its own prompt, and a cache write costs twice
    worst = _spend.price(s.model, most, _lines.MAX_TOKENS)
    with _spend.turn(log, _spend.DAILY):
        why = _spend.reason(log, _spend.DAILY, s.daily_cap)
        if not why and _spend.spent(log, _spend.DAILY) + worst > s.daily_cap:
            why = f"the daily cap of ${s.daily_cap} has no room for another call"
        if why:
            _say(why)
            return False
        try:
            reply = model(_lines.SYSTEM, asked, _lines.MAX_TOKENS)
        except BaseException:
            _spend.record(log, _spend.DAILY, worst)
            raise
        usd = _spend.price(s.model, reply.input_tokens, reply.output_tokens)
        _spend.record(log, _spend.DAILY, usd)
    verdict, reason = _lines.parse(reply.text)
    reason = reason.encode("utf-8", "replace").decode("utf-8")      # a lone surrogate, which JSON allows, cannot be written to the log or sent
    row.update(verdict=verdict, reason=reason, model=s.model, usd=str(usd))
    return True


# ---------------------------------------------------------------- the lines that wait

def _defer(state: dict[str, Any], p: dict[str, Any], row: dict[str, Any], why: str, now: float) -> None:
    """Put a line of the trigger `p` among those that wait, once however often it is put there, and log it. The state is on disk before the log says so: a line logged here is never looked for again."""
    later = state.setdefault("later", {})
    key = f"{row['location']} {row['hash']}"
    entry = later.setdefault(key, {"at": now, "tries": 0, "location": row["location"], "hash": row["hash"], "line": row["line"], "triggers": {}, "change": ""})
    entry["triggers"][p["id"]] = {k: p[k] for k in ("kind", "gid", "old", "new", "pr") if k in p}
    entry["change"], entry["fresh"] = row["change"], now       # its age counts from the newest change that reached it; its place in line from the first
    full = [later.pop(k) for k in sorted(later, key=lambda k: later[k]["at"])[:max(0, len(later) - QUEUE_MAX)]]
    _keep(state)
    _write(row, reason=why, action="queued")
    for old in full:
        _write(_waiting_row(old), action="dropped", reason="the queue is full")


def _waiting_row(entry: dict[str, Any]) -> dict[str, Any]:
    return {"trigger": next(iter(entry["triggers"])), "change": entry["change"], "location": entry["location"], "hash": entry["hash"], "line": entry["line"]}


def _day(t: float) -> Any:
    return datetime.fromtimestamp(t, _spend.KST).date()


def _waiting_page(key: str) -> list[str]:
    """The Current state lines of a waiting line's page; none when the page is no longer there or no longer read. OSError or ValueError when it cannot be read now: that is not the same."""
    from stackshot.projects import brains as _brains  # noqa: PLC0415
    from stackshot.projects import pages as _pages  # noqa: PLC0415
    brain = _brains.for_key(key)
    if not brain.default:
        if brain.shared:
            return []
        if why := _brains.unusable(brain):
            raise OSError(why)
    base = Path(_pages._base(key))
    if not _brains._has_pages(base):      # the copy is missing or empty (not mounted): it says nothing about one page
        raise OSError(f"no pages in {base}")
    try:
        text = (base / f"{key}.md").read_text(encoding="utf-8")
    except FileNotFoundError:
        return []
    if str(_pages.frontmatter_text(text).get("type") or "").strip().lower() in ("redirect", "archive"):
        return []
    return _lines.state_lines(_pages.compiled_truth(text))


def _reread(entry: dict[str, Any], changes: dict[str, str]) -> tuple[dict[str, Any] | None, str]:
    """(the row to judge, "") for a waiting line, read now; (None, why) when it is gone, its text changed or every change that reached it has been undone. Raises when it cannot be read."""
    from stackshot.github import ghsync as _gh  # noqa: PLC0415
    from stackshot.service import store as _svcstore  # noqa: PLC0415
    kind, _, rest = entry["location"].partition(":")
    if kind == "page":
        where, project, gid = f"page {rest}, Current state", rest, ""
        lines = _waiting_page(rest)
    else:
        gid, _, field = rest.rpartition(":")
        item = _svcstore._load_open(gid)
        meta = meta_of(item) if item else {}
        where, project = f"{_gh.shown(gid)}, {field}", str(meta.get("project") or "")
        lines = [ln for f, ln in _lines.item_lines(item.get("description"), meta.get("next")) if f == field] if item else []
    line = next((ln for ln in lines if _hash(ln) == entry["hash"]), "")
    if not line:
        return None, "the line is gone or its text changed"
    said = []
    for tid, p in entry["triggers"].items():
        if tid not in changes:
            changes[tid] = _change(p, _svcstore._load)
        if changes[tid]:
            said.append((tid, changes[tid]))
    if not said:
        return None, "the change was undone"
    return {"trigger": said[0][0], "change": "\n".join(c for _, c in said), "location": entry["location"], "hash": entry["hash"], "line": line, "where": where, "project": project, "gid": gid}, ""


def _work_later(state: dict[str, Any], s: Settings, now: float) -> None:
    """The lines that wait: expire the old, then judge those queued on an earlier day (KST), oldest first, while the cap has room. A line leaves `later` only with a verdict, or expired or dropped."""
    later = state.setdefault("later", {})
    for key, e in list(later.items()):
        if now - e.get("fresh", e["at"]) > s.queue_s:
            del later[key]
            _keep(state)
            _write(_waiting_row(e), action="expired")
    _tell(state, now)          # first: what an earlier pass, or one that was stopped, judged and did not tell
    if now < state.get("hold", 0) or _spend.reason(_cfg.state("recheck-spend.log"), _spend.DAILY, s.daily_cap):
        return
    due = sorted((k for k, e in later.items() if _day(e["at"]) < _day(now)), key=lambda k: (later[k]["tries"] >= TRIES, later[k]["at"]))     # one that keeps failing goes behind the rest
    if not due:
        return
    changes, rows = {}, []
    for key in due:
        try:
            row, gone = _reread(later[key], changes)
        except Exception as e:  # noqa: BLE001  — not read is not gone: it waits
            _say(f"{later[key]['location']} not read: {e.__class__.__name__}: {e}")
            continue
        if row is None:
            dropped = later.pop(key)
            _keep(state)
            _write(_waiting_row(dropped), action="dropped", reason=gone)
        else:
            rows.append((key, row))
    model = None
    place = {change: n for n, change in enumerate(dict.fromkeys(row["change"] for _, row in rows))}
    rows.sort(key=lambda kr: place[kr[1]["change"]])       # the lines of one change together, so a keeper gets one message for them
    for key, row in rows:
        try:
            model = model or make_model(s)
            if not _judge(model, s, row):
                state["hold"] = now + RETRY_S
                break
        except Exception as e:  # noqa: BLE001
            _say(f"a waiting line could not be judged: {e.__class__.__name__}: {e}")
            later[key]["tries"] += 1
            state["fails"] = state.get("fails", 0) + 1
            midnight = datetime.combine(_day(now) + timedelta(days=1), datetime.min.time(), _spend.KST).timestamp()
            state["hold"] = now + RETRY_S if state["fails"] < TRIES else midnight      # each failure is charged, so a model that is down does not get the day's cap
            break
        state["fails"] = 0
        del later[key]
        state.setdefault("judged", []).append(row)
        _keep(state)        # before anything is told: a pass stopped from here on does not ask about this line again
    _keep(state)
    _tell(state, now)


def _told(message: dict[str, Any]) -> bool:
    """Does the log already say this message went out? A pass stopped between the send and the state write leaves it in the outbox."""
    keys = {(r["trigger"], r["location"], r["hash"]) for r in message["rows"]}
    return any(str(r.get("action")).startswith("sent") and r.get("t", 0) >= message["since"] and (r.get("trigger"), r.get("location"), r.get("hash")) in keys for r in _appended(_log_path(), 0)[0])


def _tell(state: dict[str, Any], now: float) -> None:
    """Turn the judged waiting lines into messages, and send what is due. Each step is on disk before the next."""
    judged = state.get("judged") or []
    if judged:
        since = round(time.time(), 3) - 0.001
        for change in dict.fromkeys(r["change"] for r in judged):
            rows = [r for r in judged if r["change"] == change]
            try:
                out = _outgoing(change, rows)
            except OSError:
                raise                   # the log cannot be written at all: the rows stay for a later pass
            except Exception:  # noqa: BLE001  — one row cannot be recorded: each on its own, so only that one is lost
                out = []
                for row in rows:
                    try:
                        out += _outgoing(change, [row])
                    except OSError:
                        raise
                    except Exception as e:  # noqa: BLE001
                        _say(f"a judged line of {row['location']} is dropped, it cannot be recorded: {e.__class__.__name__}: {e}")
            state.setdefault("outbox", []).extend({**m, "since": since} for m in out)
        state["judged"] = []
        _keep(state)
    for message in list(state.get("outbox") or []):
        if now < message.get("after", 0):
            continue
        try:
            over = _told(message) or not _deliver([message])
        except OSError:
            raise
        except Exception as e:  # noqa: BLE001  — as above: it does not hold up the rest
            _say(f"a message is dropped, it cannot be recorded: {e.__class__.__name__}: {e}")
            over = True
        if over:
            state["outbox"].remove(message)
        else:
            message["after"] = now + RETRY_S
        _keep(state)


def _process(state: dict[str, Any], p: dict[str, Any], s: Settings, now: float) -> bool:
    """One trigger's lines: judge, send what is wrong, log each. False when the model could not be called or a message was not sent, and a later pass has it to do."""
    p["unsent"] = _deliver(p.get("unsent") or [])       # first: nothing below may lose them
    change, found = _found(p)
    held = [row for m in p["unsent"] for row in m["rows"]]
    done = _done(p["id"]) | {(row["location"], row["hash"]) for row in held}
    todo = []
    for row in found:
        row.update(trigger=p["id"], change=change, hash=_hash(row["line"]))
        if (row["location"], row["hash"]) not in done:
            done.add((row["location"], row["hash"]))
            todo.append(row)
    waiting = [row for row in todo if f"{row['location']} {row['hash']}" in state.get("later", {})]
    for row in waiting:
        _defer(state, p, row, "already queued", now)
    todo = [row for row in todo if row not in waiting]
    room = max(0, PER_TRIGGER - _judged(p["id"]) - len(held))
    for row in todo[room:]:
        _defer(state, p, row, "cap", now)
    todo = todo[:room]
    judged, left, model, down = [], [], None, ""
    for i, row in enumerate(todo):
        try:
            model = model or make_model(s)
            if not _judge(model, s, row):
                for over in todo[i:]:
                    _defer(state, p, over, "spend", now)
                break
        except Exception as e:  # noqa: BLE001  — Unavailable, a refused input, a timeout, a spend log that cannot be written
            down, left = f"{e.__class__.__name__}: {e}", todo[i:]
            break
        judged.append(row)
    p["unsent"] += _deliver(_outgoing(change, judged))
    if down:
        _say(f"a line could not be judged: {down}")
        p["tries"] = int(p.get("tries") or 0) + 1
        if p["tries"] < TRIES:
            return False
        for row in left:
            _write(row, action="error:model", reason=down[:300])
    return not p["unsent"]


def _close_rows(rows: list[dict[str, Any]], action: str) -> None:
    for row in rows:
        _write(row, **{k: row.get(k, "") for k in ("verdict", "reason", "keeper", "model", "usd")}, action=action)


def _outgoing(change: str, judged: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The messages for the lines judged wrong, a keeper's together; every line that gets no message is logged here."""
    wrong: dict[str, list[dict[str, Any]]] = {}
    for row in judged:
        if row["verdict"] != "wrong":
            _close_rows([row], "no_message" if row["verdict"] == _lines.UNREADABLE else "kept")
            continue
        try:
            row["keeper"] = keeper_of(row)
        except Exception as e:  # noqa: BLE001
            _say(f"no keeper for {row['location']}: {e.__class__.__name__}: {e}")
        if row.get("keeper"):
            wrong.setdefault(row["keeper"], []).append(row)
        else:
            _close_rows([row], "skipped:no_keeper")
    return [{"keeper": keeper, "text": text, "rows": carried, "tries": 0} for keeper, rows in wrong.items() for text, carried in _lines.messages(_lines.cut(change, CHANGE_CHARS), rows, MSG_MAX)]


def _deliver(out: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Send each message and log its lines; the ones not sent that have a try left."""
    left = []
    for m in out:
        try:
            mid = send(m["keeper"], m["text"])
        except Exception as e:  # noqa: BLE001  — a refusal of the message route included
            action = f"error:send {e.__class__.__name__}: {str(e)[:200]}"
            _say(action)
            m["tries"] += 1
            if m["tries"] < TRIES:
                left.append(m)
                continue
        else:
            action = f"sent {mid}".strip()
        _close_rows(m["rows"], action)
    return left


def run_once(now: float | None = None) -> None:
    """Take in what was queued and merged, then work each trigger that has settled. One process at a time."""
    s = settings()
    if s is None or _ro.is_read_only():
        return
    now = time.time() if now is None else now
    lock = _cfg.state("recheck.lock")
    lock.parent.mkdir(parents=True, exist_ok=True)
    with open(lock, "a") as held:
        try:
            fcntl.flock(held, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            return
        state = _state()
        _take_in(state, s, now)
        _keep(state)
        try:
            _work_later(state, s, now)         # before the triggers: the oldest lines get the day's cap first
        except Exception as e:  # noqa: BLE001
            _say(f"the waiting lines were not worked: {e.__class__.__name__}: {e}")
        for key, p in list(state["pending"].items()):
            if p["due"] > now:
                continue
            try:
                over = _process(state, p, s, now)
            except Exception as e:  # noqa: BLE001  — one trigger that cannot be handled does not hold up the rest
                _say(f"{p['id']} dropped: {e.__class__.__name__}: {e}")
                for m in p.get("unsent") or []:
                    _close_rows(m["rows"], "error:send the trigger was dropped")
                over = True
            if over:
                del state["pending"][key]
            else:
                p["due"] = now + RETRY_S
            _keep(state)


def _loop() -> None:
    while True:
        try:
            run_once()
        except Exception as e:  # noqa: BLE001  — the thread outlives a bad pass
            _say(f"a pass failed: {e.__class__.__name__}: {e}")
        time.sleep(PASS_S)


def start() -> list[str]:
    """Start the server's thread when the recheck is on; the names of the threads started."""
    if settings() is None or _ro.is_read_only():
        return []
    _clients.ON_RENAME.append(on_session_rename)
    state = _state()
    _keep(state)        # the offsets are taken now, so what happens before the first pass is not lost
    threading.Thread(target=_loop, name="recheck", daemon=True).start()
    return ["recheck"]
