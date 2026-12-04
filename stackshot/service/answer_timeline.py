"""answer_timeline.py: one timeline line on the item's project page for each answer the person gives on the board.

The catch-up notes for a second reader are written from the notes brains alone, and a decision reached a project page only when the item's mover wrote it. With `[answer_timeline] enabled = true`
the server writes the line itself, once per answer, on the brain that holds the page.

Which answers count (`counts`): a decision (his pick of an option, or his words typed as the answer to a call that stood) given from the board. Not counted: a comment or a question, a note on a step
(a step-reply: the mover judges it, it decides nothing), a bare Done on a step (no words, no decision), a mail tick of the server, an answer that was kept as a stale note.

The line, by the brain the page is on (`brains.for_key`): a page of the default brain gets `<owner> answered the board name and item number <subject>: <choice> — <words>` with the source `stackshot`; a page of any other brain
(a second notes brain, read by people who do not read the board) gets plain words, `<owner> decided: <subject>: <answer>.`, with the source `<owner>'s assistant` and no item id, session name or link. The date is the board's day.
The words are cut at CUT characters. A page of a brain marked `shared` is never written (the page store refuses it) and the answer is not queued, with ONE named exception: `[answer_timeline] second_brain = true` (default false, beside `enabled`) lets the plain line of a second brain's page through
`BrainIO.add_answer_line` (router/page_debt.py), which writes that dated line and nothing else; every other write to a shared brain is still refused.

Once only: an answer is keyed `<item id>:<answer time>`. The state file `<state>/answer_timeline.json` keeps {"queue": {key: entry}, "done": {key: time}, "failed": {key: entry}}; a key in any of the three is never queued
again, so a retry, a re-read, a double click or a restart writes no second line (the request id of the line is the key too, so gbrain's own dedupe holds if a write was cut off after it landed).

The answer is stored first and returned as ever. `note` only queues the line and starts one write in a thread; a write that fails stays queued, and the runner's `answer_timeline_tick` (once a minute) tries it again every
RETRY_S seconds for GIVE_UP_S (a day). Then the entry moves to `failed` and the page's keeper gets one notice naming the item, the page and the line; the line is also in the state file. Test items (`test: true`) write
nothing to a real page: with no store handed in through `IO` (a suite's fake) they are skipped.

Imports point down only: the page store is router/page_debt.page_io(), the one every other timeline line of the server goes through; this module opens no brain of its own."""
from __future__ import annotations

import contextlib
import datetime as dt
import fcntl
import json
import os
import sys
import threading
import time
from pathlib import Path
from typing import Any, Callable, Iterator

from stackshot.core import config as _cfg
from stackshot.core.store import is_test
from stackshot.model import item_project as _item_project
from stackshot.model import title_label as _tl
from stackshot.projects import brains as _brains

CUT = 300               # characters of his words on the line
RETRY_S = 300.0         # seconds between two tries of a line that did not go
GIVE_UP_S = 86400.0     # after this long without a write the keeper is told, once
TICK_MAX = 3            # lines one minute pass tries
KEEP_DONE_S = 90 * 86400.0
IO: list[Any] = [None]  # a suite's page store (add_timeline(slug, date, summary, detail, source, request_id) -> "" or why not); None = the instance's own (page_debt.page_io())
SPAWN: list[Callable[[Callable[[], None]], None]] = [lambda fn: threading.Thread(target=fn, name="answer-timeline", daemon=True).start()]
_LOCK = threading.Lock()


def enabled() -> bool:
    """[answer_timeline] enabled (default false): only a true switches the line on."""
    return _cfg.get("answer_timeline", "enabled", default=False) is True


def second_brain() -> bool:
    """[answer_timeline] second_brain (default false): only a true also writes the plain decision line on a page of a non-default brain, a brain marked `shared` included (that one is the exception to the mark; `enabled` must be on too)."""
    return _cfg.get("answer_timeline", "second_brain", default=False) is True


def state_path() -> Path:
    return _cfg.state("answer_timeline.json")


@contextlib.contextmanager
def _locked() -> Iterator[None]:
    """The state file's lock: the thread lock, and a file lock for the runner when it is another process."""
    with _LOCK:
        p = state_path(); p.parent.mkdir(parents=True, exist_ok=True)
        with open(p.with_suffix(".lock"), "a") as f:
            fcntl.flock(f, fcntl.LOCK_EX)
            try:
                yield
            finally:
                fcntl.flock(f, fcntl.LOCK_UN)


def _load() -> dict[str, dict[str, Any]]:
    """The state; a missing file is an empty state. A file that does not parse is moved aside (`answer_timeline.json.corrupt-<unix time>`, the one newest kept) and the state starts empty, so the next save never
    overwrites it; a file that cannot be read (permission, IO) raises OSError: the caller skips its pass and the file stays as it is."""
    p = state_path()
    try:
        text = p.read_text(encoding="utf-8")
    except FileNotFoundError:
        return {k: {} for k in ("queue", "done", "failed")}
    try:
        d = json.loads(text)
        if not isinstance(d, dict):
            raise ValueError("not an object")
    except ValueError:
        for old in p.parent.glob(p.name + ".corrupt-*"):
            old.unlink(missing_ok=True)
        os.replace(p, p.parent / f"{p.name}.corrupt-{int(time.time())}")
        print(f"answer-timeline: {p} did not parse; kept as {p.name}.corrupt-*, starting empty", file=sys.stderr, flush=True)
        return {k: {} for k in ("queue", "done", "failed")}
    return {k: (d.get(k) if isinstance(d.get(k), dict) else {}) for k in ("queue", "done", "failed")}


def _save(st: dict[str, dict[str, Any]]) -> None:
    p = state_path()
    tmp = p.with_suffix(".tmp"); tmp.write_text(json.dumps(st, indent=1, ensure_ascii=False) + "\n", encoding="utf-8"); os.replace(tmp, p)


def counts(rec: dict[str, Any]) -> bool:
    """Is this stored answer one that gets a line: the owner's own decision from the board (a record with a `by` is another member's: no line, it would be written as the owner's) that is no question and no tick of a step (a step's answer is `step` on the record)."""
    return (rec.get("kind") == "decision" and rec.get("via", "board") == "board" and not rec.get("by") and not rec.get("question") and not rec.get("step")
            and bool(rec.get("choice") or rec.get("text")))


def _words(text: Any) -> str:
    one = " / ".join(ln.strip() for ln in str(text or "").splitlines() if ln.strip())
    return one if len(one) <= CUT else one[:CUT].rstrip() + "…"


def compose(gid: str, page: str, subject: str, rec: dict[str, Any], choice: str) -> dict[str, Any]:
    """The entry for one answer: the page, the dated line's parts and the key. The style follows the page's brain (see the module text)."""
    from stackshot.github import ghsync as _gh
    owner = _cfg.owner()
    said = f"{choice} — {_words(rec.get('text'))}" if choice and rec.get("text") else choice or _words(rec.get("text"))
    at = dt.datetime.fromtimestamp(float(rec.get("ts") or time.time()), _cfg.tz())
    if _brains.for_key(page).default:
        summary, source = f"{owner} answered {_gh.shown(gid)} {subject}: {said}", "stackshot"
    else:
        summary, source = f"{owner} decided: {subject}: {said.rstrip('.')}.", f"{owner}'s assistant"
    key = f"{gid}:{rec.get('ts')}"
    return {"gid": gid, "page": page, "date": at.strftime("%Y-%m-%d"), "summary": summary, "source": source, "rid": f"stackshot-answer-{key}", "tries": 0}


def note(gid: str, item: dict[str, Any], rec: dict[str, Any], choice: str = "") -> bool:
    """Queue the line for a stored answer and start the first write; True when it was queued. Never raises, never waits on a brain. `choice` is the pick as he reads it (the label, with its letter)."""
    try:
        if not enabled() or not counts(rec):
            return False
        if is_test(item) and IO[0] is None:
            return False        # a test item writes nothing to a real page
        meta = item.get("metadata") or {}
        page = _item_project.key_of(meta)
        if not page:
            return False
        if not _brains.for_key(page).default and not second_brain():
            return False        # a page of a non-default brain gets its line only with [answer_timeline] second_brain
        why = _brains.shared_refusal(page)
        shared = bool(why)
        if shared and not (second_brain() and not _brains.for_key(page).default):
            print(f"answer-timeline: {gid} not written: {why}", file=sys.stderr, flush=True)
            return False
        entry = compose(gid, page, _tl.bare(item.get("subject")), rec, choice)
        if shared:
            entry["shared"] = True      # the one named exception to the shared mark (BrainIO.add_answer_line)
        key = f"{gid}:{rec.get('ts')}"
        now = time.time()
        with _locked():
            st = _load()
            if any(key in st[k] for k in ("queue", "done", "failed")):
                return False
            st["queue"][key] = {**entry, "first": now, "next_at": now}
            _save(st)
        SPAWN[0](lambda: run_due())
        return True
    except Exception as e:  # noqa: BLE001  — the answer is stored; a line that could not be queued is said and the answer stands
        print(f"answer-timeline: {gid} not queued: {e.__class__.__name__}: {e}", file=sys.stderr, flush=True)
        return False


def _store() -> Any:
    if IO[0] is not None:
        return IO[0]
    from stackshot.router import page_debt as _pd
    return _pd.page_io()


def run_due(now: float | None = None, limit: int | None = None) -> list[str]:
    """Try every queued line that is due (the first write, and each retry) → the keys written now. A line is claimed first (its next try set RETRY_S on), so a thread and the tick never write one twice at once."""
    now = time.time() if now is None else now
    with _locked():
        try:
            st = _load()
        except OSError as e:
            print(f"answer-timeline: state not read, pass skipped: {e.__class__.__name__}: {e}", file=sys.stderr, flush=True)
            return []
        due = [k for k, e in st["queue"].items() if float(e.get("next_at") or 0) <= now][:limit]
        for k in due:
            st["queue"][k]["next_at"] = now + RETRY_S
        if due:
            _save(st)
    wrote: list[str] = []
    results: dict[str, str] = {}
    for k in due:
        e = st["queue"][k]
        try:
            if e.get("shared"):
                results[k] = str((_store().add_answer_line(e["page"], e["date"], e["summary"], e["source"], e["rid"]) if second_brain() else "the second_brain setting is off") or "")
            else:
                results[k] = str(_store().add_timeline(e["page"], e["date"], e["summary"], "", e["source"], e["rid"]) or "")
        except Exception as ex:  # noqa: BLE001
            results[k] = f"{ex.__class__.__name__}: {str(ex)[:120]}"
    if not due:
        return wrote
    raise_for: list[tuple[str, dict[str, Any]]] = []
    with _locked():
        st = _load()
        for k, why in results.items():
            e = st["queue"].get(k)
            if e is None:
                continue
            if not why:
                st["queue"].pop(k); st["done"][k] = now; wrote.append(k)
                continue
            e["tries"] = int(e.get("tries") or 0) + 1; e["why"] = why[:160]
            if now - float(e.get("first") or now) >= GIVE_UP_S:
                raise_for.append((k, e))
        st["done"] = {k: t for k, t in st["done"].items() if now - float(t) < KEEP_DONE_S}
        _save(st)
    for k, e in raise_for:
        if _raise(e):
            with _locked():
                st = _load()
                if k in st["queue"]:
                    st["failed"][k] = {**st["queue"].pop(k), "gave_up": now}; _save(st)
    return wrote


def _raise(e: dict[str, Any]) -> bool:
    """The one notice for a line that no write took in a day: to the page's keeper, naming the item, the page and the line. → True when it was sent (a send that raised is tried again by the next tick)."""
    from stackshot.github import ghsync as _gh
    from stackshot.model.ids import _item_url
    from stackshot.service import telling as _telling
    gid, page = str(e["gid"]), str(e["page"])
    try:
        keeper = _telling.page_keeper(page) or _telling.project_keeper(page)
        sid = str(keeper or "").strip()
        text = (f"[stackshot] The timeline line for {_cfg.owner()}'s answer on {_gh.shown(gid)} could not be written to {page} in {GIVE_UP_S / 3600:g} h ({e.get('why') or 'no reason given'}). "
                f"Write it on the page yourself, then it is done: - **{e.get('date')}** | {e.get('source')} — {e.get('summary')} → {_item_url(gid) or _telling.notice_link(gid)}")
        if not sid:
            print(f"answer-timeline: {gid} line for {page} never written and no keeper to tell; it is in {state_path()}: {text}", file=sys.stderr, flush=True)
            return True
        _telling.tell_woken(gid, sid, text, tag="answer")
        return True
    except Exception as ex:  # noqa: BLE001
        print(f"answer-timeline: {gid} keeper not told: {ex.__class__.__name__}: {ex}", file=sys.stderr, flush=True)
        return False


def answer_timeline_tick(now: float | None = None) -> list[str]:
    """The runner's minute pass: the retries, at most TICK_MAX lines per pass (a slow brain holds the pass for TICK_MAX writes, not for the whole queue). Does nothing while the setting is off (a line queued before it went off waits)."""
    return run_due(now, TICK_MAX) if enabled() else []
