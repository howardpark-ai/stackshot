"""recheck.py: when an item closes, a pull request merges, or an item or a session is renamed, ask a model which lines that mention it are now wrong, and tell their keeper (docs/line-recheck.md). Off unless
`[recheck] enabled = true`.

A write only appends one line to `<state>/recheck-queue.jsonl` (`on_save`, `on_session_rename`): no model is called on a request. One thread of the server (`start`) reads that queue and the hub's merge log
(anchors/merge_log.py), waits `settle_minutes` so a keeper can fix the line themselves, then reads the lines as they are then. It reads this board's own store and pages alone, never a second brain marked
`shared`. Every line that was judged, or skipped for a cap, is one row of `<state>/recheck.jsonl`. It never edits a line, and it never writes to a person."""
from __future__ import annotations

import contextlib
import fcntl
import hashlib
import json
import os
import sys
import threading
import time
from dataclasses import dataclass
from decimal import Decimal
from typing import Any

from stackshot.anchors import merge_log as _mlog
from stackshot.core import config as _cfg
from stackshot.core import members as _members
from stackshot.core import readonly as _ro
from stackshot.core import store as _cstore
from stackshot.fleet import clients as _clients
from stackshot.model import recheck_lines as _lines
from stackshot.service import translate_spend as _spend

DEFAULT_MODEL = "global.anthropic.claude-sonnet-5-6"
SENDER = "stackshot line check"
SETTLE_MINUTES = 30
PER_TRIGGER = 8         # lines judged for one trigger; the rest are logged as skipped
TRIES = 3               # passes a model that cannot be called is given before the trigger is dropped
RETRY_S = 600
PASS_S = 60
MERGE_BACKLOG_S = 6 * 3600      # an older line of the merge log is no news


@dataclass(frozen=True)
class Settings:
    aws_profile: str
    region: str
    model: str
    daily_cap: Decimal | None
    settle_s: float


def settings() -> Settings | None:
    """`[recheck]`, or None when it is off (no section, or `enabled` not a TOML true)."""
    t = _cfg.get("recheck")
    if not isinstance(t, dict) or t.get("enabled") is not True:
        return None
    word = lambda k: str(t.get(k) or "").strip()      # noqa: E731
    wait = t.get("settle_minutes", SETTLE_MINUTES)
    if isinstance(wait, bool) or not isinstance(wait, (int, float)) or not 0 <= wait <= 1440:
        wait = SETTLE_MINUTES
    return Settings(word("aws_profile"), word("region"), word("model") or DEFAULT_MODEL, _spend.cap_of(t.get("daily_cap_usd")), wait * 60)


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
    if item.get("status") == "completed":
        if before.get("status") != "completed":
            _note("close", gid=gid)
    elif str(before.get("subject") or "").strip() != str(item.get("subject") or "").strip():
        _note("renamed", gid=gid, old=str(before.get("subject") or "").strip())


def on_session_rename(old: str, new: str) -> None:
    old, new = str(old or "").strip(), str(new or "").strip()
    if old and new and old.casefold() != new.casefold():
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
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(state, f)
    os.replace(tmp, path)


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


def _take_in(state: dict[str, Any], s: Settings, now: float) -> None:
    pending = state["pending"]
    rows, state["queue_at"] = _appended(_queue(), int(state.get("queue_at") or 0))
    for r in rows:
        kind, t = r.get("kind"), float(r.get("t") or now)
        if kind == "session":
            key = f"session:{r.get('old')}:{r.get('new')}"
            if pending.pop(f"session:{r.get('new')}:{r.get('old')}", None):     # renamed back before anything was judged
                continue
        elif kind in ("close", "renamed"):
            key = f"{kind}:{r.get('gid')}"
        else:
            continue
        first = pending.get(key) or {}
        pending[key] = {**r, "old": first.get("old", r.get("old")), "id": first.get("id") or f"{key}@{int(t)}", "due": t + s.settle_s}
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


def _found(p: dict[str, Any]) -> tuple[str, list[dict[str, Any]]]:
    """(what changed, in words; the lines that mention it) for one pending trigger, read now. ("", []) when the change has been undone."""
    from stackshot.github import ghsync as _gh  # noqa: PLC0415
    kind, gid = p["kind"], str(p.get("gid") or "")
    skip = ""
    matches: Any
    if kind in ("close", "renamed"):
        item = _loaded(gid)
        if item is None or (item.get("status") == "completed") != (kind == "close"):
            return "", []
        meta, shown, subject, skip = item.get("metadata") or {}, _gh.shown(gid), _lines.cut(item.get("subject"), 200), gid
        if kind == "close":
            how = _lines.cut(meta.get("outcome_text") or meta.get("reason"), 500)
            change = f'{shown} "{subject}" was closed ({meta.get("outcome") or "no outcome"}).' + (f" How it ended: {how}" if how else "")
        else:
            if str(item.get("subject") or "").strip() == p.get("old"):
                return "", []
            change = f'{shown} was renamed from "{_lines.cut(p.get("old"), 200)}" to "{subject}".'
        from stackshot.core.instance import BOARD_URL  # noqa: PLC0415
        rx = _lines.item_forms_re(_gh.id_forms(shown), BOARD_URL, gid[1:])
        matches = lambda line, project, own: bool(rx.search(line))      # noqa: E731
    elif kind == "session":
        change = f'The session "{p["old"]}" was renamed to "{p["new"]}".'
        rx = _lines.word_re(p["old"])
        matches = lambda line, project, own: bool(rx.search(line))      # noqa: E731
    else:
        pr = p["pr"]
        change = f"The pull request {pr} was merged."
        anchored, pages = _anchors()
        repo = pr.rpartition("#")[0]
        # a number alone ("PR 12") counts only where the repository is known: the item or its page has an anchor in it
        matches = lambda line, project, own: _lines.names_pr(line, pr, repo in anchored.get(own, ()) or project in pages.get(repo, ()), _cfg.canon_repo)      # noqa: E731
    found = []
    for key in _page_keys():
        found += [{"location": f"page:{key}", "where": f"page {key}, Current state", "project": key, "gid": "", "line": line}
                  for line in _page_lines(key) if matches(line, key, "")]
    for other, item in _items():
        if other == skip:
            continue
        meta = item.get("metadata") or {}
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
    """The message, sent as a script's from inside the server; the message id."""
    from stackshot.service import messaging as _messaging  # noqa: PLC0415
    out = _messaging._message(to, text, SENDER, "server", os.uname().nodename, False, name_items=False)
    return next((w.rstrip(".,)") for w in out.split() if w.startswith("m-")), "")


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
    return sum(r.get("action") != "skipped:cap" for r in _logged(trigger))


def _write(row: dict[str, Any], **more: Any) -> None:
    _mlog.append({"t": round(time.time(), 3), **{k: row[k] for k in ("trigger", "change", "location", "hash")}, "line": _lines.cut(row["line"]),
                  "verdict": "", "reason": "", "keeper": "", "model": "", "usd": "0", **more}, _log_path())


def make_model(s: Settings) -> Any:
    from stackshot.service import translate as _translate  # noqa: PLC0415  — the one Bedrock client of the server
    return _translate.bedrock_model(_translate.Settings(s.aws_profile, s.region, s.model, s.daily_cap))


def _judge(model: Any, s: Settings, row: dict[str, Any]) -> bool:
    """Judge one line into `row`. False when the spend cap allows no call."""
    log = _cfg.state("recheck-spend.log")
    with _spend.turn(log, _spend.DAILY):
        why = _spend.reason(log, _spend.DAILY, s.daily_cap)
        if why:
            _say(why)
            return False
        reply = model(_lines.SYSTEM, _lines.question(row["change"], row["where"], row["line"]), _lines.MAX_TOKENS)
        usd = _spend.price(s.model, reply.input_tokens, reply.output_tokens)
        _spend.record(log, _spend.DAILY, usd)
    verdict, reason = _lines.parse(reply.text)
    row.update(verdict=verdict, reason=reason, model=s.model, usd=str(usd))
    return True


def _process(p: dict[str, Any], s: Settings) -> bool:
    """One trigger's lines: judge, send what is wrong, log each. False when the model could not be called and lines are left for a later pass."""
    change, found = _found(p)
    done = _done(p["id"])
    todo = []
    for row in found:
        row.update(trigger=p["id"], change=change, hash=hashlib.sha256(" ".join(row["line"].split()).encode()).hexdigest()[:16])
        if (row["location"], row["hash"]) not in done:
            done.add((row["location"], row["hash"]))
            todo.append(row)
    room = max(0, PER_TRIGGER - _judged(p["id"]))
    for row in todo[room:]:
        _write(row, action="skipped:cap")
    todo = todo[:room]
    if not todo:
        return True
    judged, left, model, down = [], [], None, ""
    for i, row in enumerate(todo):
        try:
            model = model or make_model(s)
            if not _judge(model, s, row):
                for over in todo[i:]:
                    _write(over, action="skipped:spend")
                break
        except Exception as e:  # noqa: BLE001  — Unavailable, a refused input, a timeout, a spend log that cannot be written
            down, left = f"{e.__class__.__name__}: {e}", todo[i:]
            break
        judged.append(row)
    _tell(change, judged)
    if not down:
        return True
    _say(f"a line could not be judged: {down}")
    p["tries"] = int(p.get("tries") or 0) + 1
    if p["tries"] < TRIES:
        return False
    for row in left:
        _write(row, action="error:model", reason=down[:300])
    return True


def _tell(change: str, judged: list[dict[str, Any]]) -> None:
    """One message a keeper for the lines judged wrong, then one log row for every line judged."""
    wrong: dict[str, list[dict[str, Any]]] = {}
    for row in judged:
        if row["verdict"] != "wrong":
            row["action"] = "no_message" if row["verdict"] == _lines.UNREADABLE else "kept"
            continue
        try:
            row["keeper"] = keeper_of(row)
        except Exception as e:  # noqa: BLE001
            _say(f"no keeper for {row['location']}: {e.__class__.__name__}: {e}")
        if row.get("keeper"):
            wrong.setdefault(row["keeper"], []).append(row)
        else:
            row["action"] = "skipped:no_keeper"
    for keeper, rows in wrong.items():
        try:
            mid = send(keeper, _lines.message(change, rows))
            action = f"sent {mid}".strip()
        except Exception as e:  # noqa: BLE001  — a refusal of the message route included
            action = f"error:send {e.__class__.__name__}: {str(e)[:200]}"
            _say(action)
        for row in rows:
            row["action"] = action
    for row in judged:
        _write(row, **{k: row.get(k, "") for k in ("verdict", "reason", "keeper", "model", "usd", "action")})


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
        for key, p in list(state["pending"].items()):
            if p["due"] > now:
                continue
            try:
                over = _process(p, s)
            except Exception as e:  # noqa: BLE001  — one trigger that cannot be handled does not hold up the rest
                _say(f"{p['id']} dropped: {e.__class__.__name__}: {e}")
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
