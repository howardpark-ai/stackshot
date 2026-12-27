"""run.py: one run of the board health check on one board (`python -m stackshot.health.run`, started for each board by health/all_boards.py; `stackshot health run` by hand).

  tick(now, ...)      the no-token part: read the board, find the items of trigger A and B, and the episodes whose raise is due. It makes no model call unless an item is found, and then one call per item at most.
  session(...)        the capped model part, one tool-less call per item, whose answer is checked in code before anything is done
  parked(...)         the third look, no model: a parked item with an open step of a session and no basis left on its wait is listed (health/parked.py), nothing sent and nothing written to it
  raise_due(...)      the one raise to the owner, as a decision item, 60 minutes after the check's last act with no move

An item whose mover has a running subagent tied to it (the hourly audit's reading and tie) is left alone: not woken, handed over or raised.

What the run does for an item it found: it asks the seams for the mover's pane, makes the order of sessions to turn to (health/route.py) and decides (the model's answer when it is valid, else the code's order); it writes
its mark (health.json and a History line "health: ...") BEFORE it sends anything, then wakes or hands over. The model never raises: raising is code, after `raise_after_minutes` with no move, once per stall episode.
The first run on a board only records when it ran (`_pass.since`): no clock starts before it, so a deploy never raises an old item.

Gates, as the stall pass has them: `[health] mode` (off | shadow | on; shadow journals what it would do and sends and writes nothing), the stall pass switched on and not paused, the board not paused, the instance not a read-only copy.

Journal lines (stderr): `health: <gid> trigger A: no progress <m> min, mover <x>, pane <p>` · `health: <gid> woke <to> (rung <r>)` · `health: <gid> rerouted <from> -> <to> (rung <r>)` ·
`health: <gid> raised: <m> min with no move` · `health: <gid> not raised: already raised at <t>` · `health: <gid> parked with nothing behind it: <why>`; the last line of stdout is the board's summary `<n> items, A=<a> B=<b> calls=<c>` (and `, parked <n>` when the third look listed some)."""
from __future__ import annotations

import argparse
import datetime as dt
import json
import sys
import time
from pathlib import Path
from typing import Any, Callable

from stackshot.core import config as _cfg
from stackshot.health import parked as _parked
from stackshot.health import route as _route
from stackshot.health import seams as _seams
from stackshot.health import state as _state
from stackshot.health import triggers as _tr

FAIL_STOP = 3          # model calls in a row that failed: the rest of the items take the code's order
RECORDS_KEEP = 40


def _say(line: str) -> None:
    print(line, file=sys.stderr, flush=True)


class Opts:
    """What a run is told, over the config: the minutes of the two triggers and the raise, the one item, test items, a stand-in for the model."""
    def __init__(self, minutes_a: float | None = None, minutes_b: float | None = None, raise_after: float | None = None, item: str = "", include_test: bool = False,
                 runner: Callable[[str], dict[str, Any]] | None = None, mode: str = "", judge: str = "", dry_run: bool = False) -> None:
        self.minutes_a = float(minutes_a if minutes_a is not None else _cfg.health_progress_minutes())
        self.minutes_b = float(minutes_b if minutes_b is not None else _cfg.health_unanswered_minutes())
        self.raise_after = float(raise_after if raise_after is not None else _cfg.health_raise_after_minutes())
        self.item = item
        self.skip_test = not include_test and _cfg.health_skip_test_items()
        self.runner = runner
        self.mode = mode or _cfg.health_mode()
        self.judge = judge or _cfg.health_judge()
        self.dry_run = dry_run      # decide as a real pass does, stop where it would act: nothing is woken, sent, moved, raised or written
        self.plan: list[str] = []   # what a dry run would have done, one line per item


class Calls:
    """The model's budget for one run: calls (`[health] max_calls`), minutes (`max_minutes`), the day's calls (`max_calls_per_day`), and a stop after FAIL_STOP failures in a row."""
    def __init__(self, st: dict[str, Any], now: float, opts: Opts) -> None:
        self.st, self.opts, self.start, self.made, self.failed, self.streak = st, opts, now, 0, 0, 0
        self.notes: list[str] = []

    def allowed(self) -> bool:
        if self.opts.judge != "model" or self.opts.mode != "on":
            return False
        if self.made >= _cfg.health_max_calls():
            self._note(f"{_cfg.health_max_calls()} calls made: the rest take the code's order")
            return False
        if time.time() - self.start >= _cfg.health_max_minutes() * 60:
            self._note(f"{_cfg.health_max_minutes()} minutes passed: the rest take the code's order")
            return False
        if _state.day(self.st, self.start)["calls"] >= _cfg.health_max_calls_per_day():
            self._note("the day's calls are used: the rest take the code's order")
            return False
        if self.streak >= FAIL_STOP:
            self._note(f"{FAIL_STOP} calls in a row failed: the rest take the code's order")
            return False
        return True

    def _note(self, text: str) -> None:
        if text not in self.notes:
            self.notes.append(text)
            _say(f"health: {text}")

    def ask(self, message: str, listed: list[str]) -> dict[str, str] | None:
        from stackshot.model import cold_call as _cc
        from stackshot.router import router as _router
        model, lane = _cfg.health_model(), _cfg.health_lane()
        runner = self.opts.runner
        if runner is None:
            def runner(m: str) -> dict[str, Any]:      # noqa: F811 — the router's tool-less call, on [health] lane and model
                return _router.run_call(m, _route.SYSTEM, model_name=model or None, lane=lane or None)
        self.made += 1
        _state.day(self.st, self.start)["calls"] += 1
        status, ans, note, _raw = _cc.run_with(message, _route.SYSTEM, lambda t: _route.parse_answer(t, listed), runner)
        if status != "ok" or ans is None:
            self.failed += 1
            self.streak += 1
            _say(f"health: model call failed ({status}): {note}")
            return None
        self.streak = 0
        return ans


def _times(now: float) -> str:
    return dt.datetime.fromtimestamp(now, _cfg.tz()).strftime("%H:%M")


def _lead(gid: str, item: dict[str, Any]) -> str:
    from stackshot.anchors import anchors as _anc
    meta = item.get("metadata") if isinstance(item.get("metadata"), dict) else {}
    return f"{_seams.shown(gid)} \"{_anc.notice_title(item)}\" ({meta.get('project') or ''})"


def _link(gid: str) -> str:
    from stackshot.service import telling as _telling
    return _telling.notice_link(gid)


def _history(meta: dict[str, Any]) -> list[str]:
    from stackshot.waits import stall as _stall
    try:
        return [str(e.get("text") or "") for e in _stall.log_of(meta)]
    except Exception:  # noqa: BLE001
        return []


def _load_with_tests() -> dict[str, dict[str, Any]]:
    """Every item of the store, test items included (the board's own loader leaves them out); for `--include-test`."""
    import json  # noqa: PLC0415
    import re  # noqa: PLC0415
    out: dict[str, dict[str, Any]] = {}
    for p in sorted(_cfg.path("paths", "store").glob("*/*.json")):
        gid = p.parent.name + p.stem
        if not re.fullmatch(r"[a-z]\d+", gid):
            continue
        try:
            d = json.loads(p.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if isinstance(d, dict):
            out[gid] = d
    return out


def _note_item(gid: str, now: float, line: str, mutate: Callable[[dict[str, Any], dict[str, Any]], None] | None = None) -> bool:
    """One History line (prefix `health: `) on the item, under the item lock, after `mutate(item, meta)` when given. → whether the item was written. The write is no activity."""
    from stackshot.service import store as _svcstore
    from stackshot.service import writes as _writes
    from stackshot.waits import stall as _stall
    with _writes.ITEM_LOCK:
        item = _svcstore._load(gid)
        if not item or item.get("status") != "open":
            return False
        meta = item.setdefault("metadata", {})
        if mutate is not None:
            mutate(item, meta)
            meta = item.setdefault("metadata", meta)      # a hand-over replaces the metadata dict
        _stall.note(meta, now, f"health: {line}")
        _writes.save(gid, item, note="health: board health check")
    return True


def _episode(st: dict[str, Any], gid: str, trig: str, mover: str, why: str, now: float, progress: float) -> dict[str, Any]:
    ep = _state.episode(st, gid)
    if ep is None or _tr.episode_over(ep, mover, progress):
        ep = {"trigger": trig, "mover": mover, "since": now, "progress_at": progress, "acts": [], "raised_at": 0.0, "why": why}
    st[gid] = ep
    return ep


def _message(kind: str, lead: str, gid: str, mover: str, why: str, extra: str) -> str:
    if kind == "reroute":
        body = f"{lead} was handed to you: {mover} has not taken it ({why}). Take it: write where it stands, or do its next step."
    elif extra:
        body = f"{lead}: {extra}"
    else:
        body = f"{lead} has had no progress for a while ({why}). Write where it really stands (an update, a step done), or do its next step."
    return f"[stackshot] {body} (no reply is owed) -> {_link(gid)}"


def _decide(gid: str, item: dict[str, Any], trig: str, why: str, now: float, calls: Calls, st: dict[str, Any], mover: str, mover_pane: str,
            cands: list[tuple[str, str]], tried: list[str]) -> dict[str, str]:
    dec = _route.choose(mover, trig, mover_pane, cands, _seams.pane, tried, _seams.usable)
    if dec["action"] == "wait" and dec["rung"] == "" and mover_pane in _route.WORKING:
        return dec      # a working pane has taken it: no call is made for that
    if not calls.allowed():
        return dec
    listed = [mover, *[n for _r, n in cands]]
    meta = item.get("metadata") if isinstance(item.get("metadata"), dict) else {}
    ans = calls.ask(_route.ask_text(_seams.shown(gid), item, why, mover, mover_pane, cands, _seams.pane, _history(meta)), listed)
    if ans is None:
        return dec
    if ans["action"] == "wait":
        return {"action": "wait", "to": mover, "rung": "", "why": "the check's call judged nothing is wrong", "text": ""}
    rung = next((r for r, n in cands if _route._same(n, ans["to"])), "mover")
    if ans["action"] == "reroute" and (_route._same(ans["to"], mover) or not _seams.awake(ans["to"]) or not _seams.usable(ans["to"])):
        _say(f"health: {gid} the call named {ans['to']}, which cannot take the item: the code's order stands")
        return dec
    if ans["action"] == "reroute" and dec["action"] == "wake":
        _say(f"health: {gid} the call named a reroute, but {mover} is awake and has not been woken: the code's order stands")
        return dec
    if ans["action"] == "wake" and not _seams.awake(ans["to"]):
        _say(f"health: {gid} the call named {ans['to']} to wake, but its pane is not awake: the code's order stands")
        return dec
    return {"action": ans["action"], "to": ans["to"], "rung": rung, "why": dec["why"], "text": ans["text"]}


def _act(gid: str, why: str, trig: str, now: float, items: dict[str, dict[str, Any]], st: dict[str, Any], calls: Calls, opts: Opts) -> str:
    """Look at one item the triggers found, and wake or hand it over. → "woke" | "rerouted" | "wait" | "skipped"."""
    from stackshot.audit import audit_checks as _ac
    it, meta, _after, mover = _ac._item_view(items, gid)
    mover = str(mover or "")
    project = str(meta.get("project") or "")
    mp = _seams.pane(mover) if not mover or _seams.usable(mover) else "gone"      # a retired mover is a gone pane
    _say(f"health: {gid} trigger {trig}: {why}, pane {mp or 'none'}")
    if mover and mp != "gone" and _seams.subagent_on(items, gid, mover, now):      # nothing is stored: every run looks again
        line = f"{mover} has a subagent running on it"
        if opts.dry_run:
            opts.plan.append(f"{gid} trigger {trig}: would wait: {line}")
        _say(f"health: {gid} left alone: {line}")
        return "wait"
    cands = _route.candidates(_seams.main_operator(), _seams.keeper(project), _seams.lead(project), _seams.board_operator(), _seams.front)
    progress = _tr.progress_at(it, now, mover)
    ep0 = _state.episode(st, gid)
    tried = [str(a.get("to") or "") for a in (ep0 or {}).get("acts", []) if isinstance(a, dict)] if ep0 and not _tr.episode_over(ep0, mover, progress) else []
    shadow = opts.mode == "shadow"
    dec = _decide(gid, it, trig, why, now, calls, st, mover, mp, cands, tried)
    if opts.dry_run:      # the one place a decision turns into an act: a dry run stops here
        line = f"{gid} trigger {trig}: would {dec['action']}" + (f" {dec['to']} (rung {dec['rung'] or 'mover'})" if dec["action"] != "wait" else "") + f": {dec['why']}"
        opts.plan.append(line)
        _say(f"health: {line} (dry run)")
        return "skipped"
    if shadow:
        _say(f"health: {gid} (shadow) would {dec['action']} {dec['to']}: {dec['why']}")
        return "skipped"
    ep = _episode(st, gid, trig, mover, why, now, progress)
    if dec["action"] == "wait":
        ep["checked_at"] = now
        acts = [x for x in ep.get("acts", []) if isinstance(x, dict)]
        if dec["why"] == _route.NOBODY and not (acts and acts[-1].get("kind") == "nobody"):
            _state.add_act(ep, now, "nobody", "")      # nothing is sent and the item does not move; the act starts the raise clock, once per episode
            try:
                _note_item(gid, now, f"nobody was awake to take it: left with {mover}")
            except Exception as e:  # noqa: BLE001
                ep["acts"].pop()
                _say(f"health: {gid} the note was not written: {e.__class__.__name__}: {e}")
        _save(st)
        _say(f"health: {gid} left alone: {dec['why']}")
        return "wait"
    to, rung, kind = dec["to"], dec["rung"], dec["action"]
    lead = _lead(gid, it)
    text = _message(kind, lead, gid, mover, why, dec.get("text", ""))
    _state.add_act(ep, now, kind, to)
    ep["checked_at"] = now
    _save(st)      # the mark is written before anything is sent
    line = f"woke {to} (rung {rung}): {why}" if kind == "wake" else f"rerouted {mover} -> {to} (rung {rung}): {dec['why']}"
    try:
        if kind == "reroute":
            def move(item: dict[str, Any], m: dict[str, Any]) -> None:
                if not _route._same(str((_ac._item_view({gid: item}, gid)[3]) or ""), mover):
                    raise RuntimeError("the mover changed")
                _seams.move(item, gid, mover, to, f"the board health check: {dec['why']}", now)
            wrote = _note_item(gid, now, line, move)
            ep["mover"] = to
        else:
            wrote = _note_item(gid, now, line)
    except Exception as e:  # noqa: BLE001
        ep["acts"].pop()
        _save(st)
        _say(f"health: {gid} not {kind}d: {e.__class__.__name__}: {e}")
        return "skipped"
    if not wrote:
        return "skipped"
    ok, bad = _seams.tell(gid, to, text)
    _say(f"health: {gid} " + (f"woke {to} (rung {rung})" if kind == "wake" else f"rerouted {mover} -> {to} (rung {rung})") + ("" if ok else f", the notice was not delivered: {bad}"))
    if not ok:
        ep["acts"][-1]["failed"] = bad[:120]
        _save(st)
    return "woke" if kind == "wake" else "rerouted"


def _save(st: dict[str, Any]) -> None:
    with _state.LOCK:
        _state.save(st)


def _raise_ask(shown: str, title: str, mover: str, minutes: int) -> str:
    head = f"Decide: how {shown} moves on, stalled with {mover}"
    ask = f"{head} · Recommend: hand it to a session that is awake · Stakes: no move for {minutes} min after two notices · By: no date"
    if len(ask) > 240:
        head = f"Decide: how {shown} moves on"
        ask = f"{head} · Recommend: hand it to a session that is awake · Stakes: no move for {minutes} min after two notices · By: no date"
    return ask


def _raise(gid: str, ep: dict[str, Any], st: dict[str, Any], now: float, minutes: int) -> bool:
    """Raise the item to the owner as a decision, once: the marks (health.json and metadata.health) first, under the item lock, then the write. A refused write takes the marks back, so the next run tries again."""
    from stackshot.core import members as _members
    from stackshot.service import store as _svcstore
    from stackshot.service import writes as _writes
    from stackshot.service import update as _update_svc
    prog = _num(ep.get("progress_at"))
    with _writes.ITEM_LOCK:
        item = _svcstore._load(gid)
        meta = item.get("metadata") if isinstance(item, dict) else None
        if not item or item.get("status") != "open" or not isinstance(meta, dict):
            return False
        if _state.raised_for(meta, prog):
            _say(f"health: {gid} not raised: already raised at {_times(_state.meta_record(meta)['raised_at'])}")
            ep["raised_at"] = _state.meta_record(meta)["raised_at"]
            _save(st)
            return False
        mover = str(ep.get("mover") or "")
        ep["raised_at"] = now
        _save(st)
        meta[_state.META] = {"raised_at": now, "for": prog}
        _writes.save(gid, item, note="health: raise marked")
        title = str(item.get("subject") or "")
        options = [{"label": "Hand it to another session", "line": f"Name the session that takes {_seams.shown(gid)} and tell it", "recommended": True},
                   {"label": "Park it", "line": "Park the item until you want it back", "recommended": False},
                   {"label": "Drop it", "line": "Close the item as dropped", "recommended": False}]
        try:
            with _writes.cold_write():
                _update_svc._update(gid, needs=["decision"], ask=_raise_ask(_seams.shown(gid), title, mover, minutes), options=options,
                                    next=f"{_members.first_name()}: answer the ask on the item", clear_next=True, sender=_cfg.HEALTH_SENDER,
                                    **({"clear_mover": True} if meta.get("mover") else {}))
        except Exception as e:  # noqa: BLE001
            ep["raised_at"] = 0.0
            _save(st)
            item = _svcstore._load(gid)
            item.get("metadata", {}).pop(_state.META, None)
            _writes.save(gid, item, note="health: raise mark taken back")
            _say(f"health: {gid} not raised, the write was refused: {str(e)[:200]}")
            return False
    try:
        _note_item(gid, now, f"raised to {_members.first_name()}: {minutes} min with no move")
    except Exception:  # noqa: BLE001
        pass
    _say(f"health: {gid} raised: {minutes} min with no move")
    return True


def _num(v: Any) -> float:
    return _state.num(v)


def raise_due(items: dict[str, dict[str, Any]], now: float, st: dict[str, Any], opts: Opts) -> list[str]:
    """The episodes whose last act is `raise_after` old with no move since: raised once each, up to `[health] max_raises_per_day`. An episode that has ended (progress, or someone else moved the item) is dropped."""
    from stackshot.audit import audit_checks as _ac
    from stackshot.model import last_activity as _la
    raised: list[str] = []
    for gid in sorted([g for g in st if not g.startswith("_")], key=_ac._num):
        ep = _state.episode(st, gid)
        if ep is None:
            continue
        it = items.get(gid)
        if not it or it.get("status") != "open":
            _state.forget(st, gid)
            continue
        try:
            mover = str(_ac._item_view(items, gid)[3] or "")
        except Exception:  # noqa: BLE001
            continue
        prog = _tr.progress_at(it, now, mover)
        acts = [a for a in ep.get("acts", []) if isinstance(a, dict)]
        if _tr.episode_over(ep, mover, prog):
            _state.forget(st, gid)
            continue
        if not acts:
            if now - _num(ep.get("checked_at")) >= opts.minutes_a * 60:
                _state.forget(st, gid)      # looked at and left alone: the item may be looked at again after the trigger's own time
            continue
        last = _num(acts[-1].get("at"))
        if _num(ep.get("raised_at")) > 0 or now - last < opts.raise_after * 60:
            continue
        if _la.at(it, now) > last or prog > last:
            _state.forget(st, gid)      # it moved: the stall is over
            continue
        if mover and _seams.usable(mover) and _seams.subagent_on(items, gid, mover, now):
            _state.forget(st, gid)      # it is being worked on: the stall is over
            continue
        if opts.mode != "on":
            _say(f"health: {gid} (shadow) would raise: {int((now - last) // 60)} min with no move")
            continue
        if _state.day(st, now)["raises"] >= _cfg.health_max_raises_per_day():
            _say(f"health: {gid} not raised: {_cfg.health_max_raises_per_day()} raises made today")
            continue
        if opts.dry_run:
            opts.plan.append(f"{gid} would raise as a decision: {int((now - last) // 60)} min with no move")
            continue
        if _raise(gid, ep, st, now, int((now - last) // 60)):
            _state.day(st, now)["raises"] += 1
            raised.append(gid)
    return raised


def skip_reason(now: float, mode: str) -> str:
    """"" when the check may act on this board now, else why not: the gates of a run (`[health] mode` off, a read-only copy, a paused board, the stall pass off or paused). The stale-wait wake (health/stale_wait_wake.py) asks the same."""
    from stackshot.core import readonly as _ro
    from stackshot.service import handoff as _handoff
    from stackshot.service import stall as _stallsvc
    if mode == "off":
        return "[health] mode is off"
    if _ro.is_read_only():
        return "a read-only copy"
    if _handoff.handoff_paused():
        return "the board is paused"
    if not _stallsvc.stall_on(now):
        return "the stall pass is off or paused"
    return ""


def tick(now: float | None = None, items: dict[str, dict[str, Any]] | None = None, opts: Opts | None = None) -> dict[str, Any]:
    """One run on this board (see the module text) → {"items", "A", "B", "calls", "woke", "rerouted", "raised", "skipped": why the run did nothing, "first": the first run}."""
    from stackshot.service import audit_ticks as _audit_ticks
    from stackshot.audit import silence as _silence
    from stackshot.service.stall_hooks import hooks as _hooks
    now = time.time() if now is None else now
    opts = opts or Opts()
    out: dict[str, Any] = {"items": 0, "A": 0, "B": 0, "calls": 0, "woke": [], "rerouted": [], "raised": [], "parked": [], "skipped": "", "first": False, "plan": []}
    out["skipped"] = skip_reason(now, opts.mode)
    if out["skipped"]:
        return out
    if not _run_lock.acquire(blocking=False):
        out["skipped"] = "a run is already in progress"
        return out
    try:
        st = _state.load()
        if not isinstance(st.get(_tr.PASS), dict):
            st[_tr.PASS] = {"since": now}
            if not opts.dry_run:
                _save(st)
            out.update(first=True, skipped="first run: the check's clock starts now")
            return out
        items = items if items is not None else (_hooks().next_report_all(None) if opts.skip_test else _load_with_tests())
        out["items"] = sum(1 for i in items.values() if i.get("status") == "open")
        env = _audit_ticks._silence_env()
        queue = _silence.queued(items, now, env)
        front = getattr(env, "is_front", None)
        _tr.seen_update(items, now, st)
        raised = raise_due(items, now, st, opts)
        out["raised"] = raised
        a = _tr.trigger_a(items, now, queue, front, st, opts.minutes_a, opts.skip_test)
        b = _tr.trigger_b(items, now, _seams.msg_rows(_tr.pass_since(st)), st, opts.minutes_b, queue, _seams.wrote, _seams.shown, opts.skip_test)
        picked: dict[str, tuple[str, str]] = {g: ("A", w) for g, w in a}
        for g, w in b:
            picked.setdefault(g, ("B", w))
        if opts.item:
            picked = {g: v for g, v in picked.items() if g == opts.item}
        out["A"], out["B"] = sum(1 for t, _w in picked.values() if t == "A"), sum(1 for t, _w in picked.values() if t == "B")
        for gid, why in _parked.flagged(items, now, front, opts.skip_test):
            if opts.item and gid != opts.item:
                continue
            out["parked"].append([gid, why])
            line = f"{gid} parked with nothing behind it: {why}"
            _say(f"health: {line}")
            if opts.dry_run:
                opts.plan.append(line)
        calls = Calls(st, now, opts)
        for gid in sorted(picked, key=lambda g: (len(g), g)):
            trig, why = picked[gid]
            try:
                res = _act(gid, why, trig, now, items, st, calls, opts)
            except Exception as e:  # noqa: BLE001  — one item never stops the others
                _say(f"health: {gid} not looked at: {e.__class__.__name__}: {e}")
                continue
            if res == "woke":
                out["woke"].append(gid)
            elif res == "rerouted":
                out["rerouted"].append(gid)
        out["calls"] = calls.made
        out["plan"] = list(opts.plan)
        if opts.mode == "on" and not opts.dry_run:
            _save(st)
            _record(now, out, calls)
        return out
    finally:
        _run_lock.release()


def _record(now: float, out: dict[str, Any], calls: Calls) -> None:
    d = _cfg.state("health")
    try:
        d.mkdir(parents=True, exist_ok=True)
        (d / f"run-{dt.datetime.fromtimestamp(now, _cfg.tz()).strftime('%Y%m%d-%H%M%S')}.json").write_text(json.dumps({**out, "at": now, "notes": calls.notes, "failed": calls.failed}, indent=1), encoding="utf-8")
        for old in sorted(d.glob("run-*.json"))[:-RECORDS_KEEP]:
            old.unlink()
    except OSError:
        pass


def summary(out: dict[str, Any]) -> str:
    if out.get("skipped"):
        return f"skipped: {out['skipped']}"
    return f"{out['items']} items, A={out['A']} B={out['B']} calls={out['calls']}" + (f", raised {len(out['raised'])}" if out["raised"] else "") + (f", parked {len(out['parked'])}" if out.get("parked") else "")


from stackshot.core import xlock as _xlock      # noqa: E402

_run_lock = _xlock.XLock("health-run")


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(prog="stackshot health run", description="One run of the board health check on this board.")
    ap.add_argument("--item", default="", help="look at this item only (an id as stored, g12)")
    ap.add_argument("--minutes-a", type=float, default=None)
    ap.add_argument("--minutes-b", type=float, default=None)
    ap.add_argument("--raise-after", type=float, default=None)
    ap.add_argument("--include-test", action="store_true")
    ap.add_argument("--dry-run", action="store_true", help="read only: run both triggers as a real pass does and print, per item, the trigger and the act it would take (wake, reroute to a rung, raise); nothing is woken, sent, moved or written, the health state file included")
    ap.add_argument("--forget", default="", help="forget the episode of this item and exit")
    a = ap.parse_args(argv)
    from stackshot.web import server as _server      # noqa: F401, PLC0415  — the hook tables, as the minute runner installs them: nothing starts
    if a.forget:
        with _state.LOCK:
            st = _state.load()
            had = _state.forget(st, a.forget)
            _state.save(st)
        print(f"health: {a.forget} " + ("forgotten" if had else "had no episode"))
        return 0
    out = tick(opts=Opts(a.minutes_a, a.minutes_b, a.raise_after, a.item, a.include_test, dry_run=a.dry_run))
    print(summary(out))
    for line in out.get("plan", []):
        print(f"dry run: {line}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
