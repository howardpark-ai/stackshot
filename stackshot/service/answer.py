"""answer.py: the owner's answer from the board: its record, its delivery, the settle of a pending one and the escalation.

`_answer` records one answer (a decision, a comment, a Done or a note on his step) on the item under the item lock and then the answer lock, in the order every writer takes them, and hands the item over; `_answer_deliver` tells the item's mover and every
session named in its needs, one line each, through the notice path, and then the item's contact and the front agents he is talking to now, the same line once each (a front agent's as a held line for its next turn); `_answer_ack` settles the answer pending on an item when a session that was told of it writes to the item; `_answer_tick` is the escalation pass of the minute set: a decision
answer that no session it was sent to has followed with a write within `_ANSWER_ESCALATE_S` goes to the project's keeper, once. `_keep_note` keeps an answer note that has no decision to go with it as his comment and tells the mover. The hand-over after an answer is service/answer_handover.py's.

A service module: it reads the store and writes an item through `writes.save`, under the locks it takes itself. The answer form's lock, its limits, the file of pending answers and its words (web/answers.py), the renderer's reader of the
options, its words for a time and the board's time zone, the debounced publish and the session id of a name are the surface's, reached through service/save_hooks.py; the lock is looked up on web/answers.py each time it is taken, so a suite that
puts a spy in its place sets it there (`answers._ANSWER_LOCK = ...`). A suite that replaces one of these functions sets it on this module (and `time` here, since this module reads its own).

Imports point down only: this module imports the domain, core and the services beside it, never web/ and never audit/."""
from __future__ import annotations

import contextlib
import datetime as dt
import sys
import time
from typing import Any, Iterator

from fastmcp.exceptions import ToolError

from stackshot.core import config as _cfg
from stackshot.core import members as _members
from stackshot.core.instance import NAME
from stackshot.fleet import sessions_registry as _sr
from stackshot.github import ghsync as _gh
from stackshot.model import line_forms as _forms
from stackshot.model import ask_leaves as _askl
from stackshot.model import ask_read as _ar
from stackshot.model import brief_text as _bt
from stackshot.model import consent_step as _consent_step
from stackshot.model import draft as _draft
from stackshot.model import holders as _holders
from stackshot.model import key_card as _key_card
from stackshot.model import member_gates as _mgates
from stackshot.model import model as _model
from stackshot.model import note_read as _noteread
from stackshot.model import owner_steps as _hs
from stackshot.model import states as _states
from stackshot.model import steps as _steps
from stackshot.model.bullet_text import _clip_line
from stackshot.model.ids import _item_url
from stackshot.model.needs import _NEEDS_KINDS, _canon_needs, _needs_kinds, _needs_of, _needs_sessions, _needs_store
from stackshot.projects import pages as _pages
from stackshot.service import owner_ok as _owner_ok
from stackshot.service import answer_handover as _handover
from stackshot.service import answer_timeline as _timeline
from stackshot.service import contacts as _contacts
from stackshot.service import event_waits as _evwaits
from stackshot.service import item_read as _item_read
from stackshot.service import memo_files as _memo
from stackshot.service import owner_words as _owner_words
from stackshot.service import pane_recovery as _pane_recovery
from stackshot.service import store as _svcstore
from stackshot.service import telling as _telling
from stackshot.service import wait_gates as _wait_gates
from stackshot.service import wake_event as _wake_event
from stackshot.service import wakes as _wakes
from stackshot.service import writes as _writes
from stackshot.service.save_hooks import hooks as _hooks
from stackshot.waits import event_waits as _ew
from stackshot.waits import held as _held
from stackshot.waits import parked_step as _parked_step
from stackshot.waits import watchers as _watch
from stackshot.core.text import one_line
from stackshot.model.answer_code import AnswerCode, AnswerKind
from stackshot.model.item import is_open, meta_of

_NO_CALL = ("No decision is taken. Answer the question on the item (rewrite its description, saying it answers the question), then put the decision back (needs=decision with its ask): "
            "after that rewrite the same ask line is accepted at once.")      # ends the line that takes a question of his, asked in place of a call, to a session that acts on it


def _session_id(value: str) -> str:
    """The session id of a name, as the server reads it (service/save_hooks.py's `session_id` hook)."""
    return _hooks().session_id(value)


def _answers() -> Any:
    """web/answers.py, looked up when it is read (service/save_hooks.py's `answers_mod` hook): the answer form's lock, its limits, the file of pending answers and its words."""
    return _hooks().answers_mod()


def _answer_ack(gid: str, writer: str) -> None:
    """A session's write to an item settles the answer pending on it when that session was told of the answer (its
    mover, or a session named in its needs): the keeper is then not told. A pending note of his (a comment: it keeps `answer_was`, the Answer part of the brief as it stood) is settled only by a write that leaves
    another, non-empty Answer part; any other write by the told session leaves it pending."""
    with _answers()._ANSWER_LOCK:
        st = _answers()._answers_load()
        e = st.get(gid)
        if not e or _session_id(writer) not in (e.get("told") or []):
            return
        if "answer_was" in e:
            try:
                part = _bt.answer_of(_svcstore._load(gid))
            except ToolError:
                return
            if not part or part == e["answer_was"]:
                return
        st.pop(gid, None)
        _answers()._answers_save(st)


def _tell_aside(gid: str, sid: str, line: str, tail: str, contact: bool = False) -> bool:
    """His answer for a session that only keeps up with the item (its contact, a front agent he is talking to): a front agent gets it through the front gate as a held line, which rides its next turn, starts none and carries no
    mark (`telling.front_fyi`; where the gate holds it back, because its hook cannot fetch held lines, the gate says so in the routing log and, for the contact, the board's History line stays). Only the contact leaves a History line on the
    item: a front agent of another project that he happens to be talking to keeps the routing-log line alone. It fails closed: a session that is a front agent, or whose role could not be read, is never sent the plain push; when the gate does not handle
    it (it failed) the line goes onto the item's History for the contact and nobody is told. Any other session gets the plain send, as the sessions in the needs do. A held line is cut at `held.LINE_MAX`: the item's link, the tail, is kept and his words are cut.
    → whether the session was handed the line (sent, or filed for its next turn)."""
    if _telling.front_role(sid) is False or _telling.door_target(sid, gid, "answer"):      # the board's front agent has one door, its back session (the board's `back` field): his answer goes there unless he asked the front agent about the item
        _telling.tell_woken(gid, sid, line, tag="answer")
        return True
    fyi = line if len(line) <= _held.LINE_MAX or not line.endswith(tail) else line[:-len(tail)][:max(0, _held.LINE_MAX - len(tail) - 2)].rstrip() + " …" + tail
    res = _telling.front_fyi(sid, fyi, gid=gid, board=contact)
    if res != ("", ""):
        return res[0] == "fyi"
    why = "the front gate could not file it"
    if contact:
        _telling._front_board_line(gid, sid, False, why, line)
    _telling._front_held_log(gid, sid, "message", f"archived: front agent, {why} (message)", line)
    return False


def _record_told(gid: str, rec: dict[str, Any], ids: list[str]) -> None:
    """Keep the sessions his answer was handed to on the answer's own record (`metadata.answers[].told`, the session ids), so an update by one of them is not told his answer again, whatever came of the pending
    answer since (a first told session's write settles it, the escalation drops it, and a comment or a Done has none). A server save like the front gate's History line: no writer, no clock moves, nothing posted
    to the issue. The caller holds the item lock. Never raises."""
    if not ids:
        return
    try:
        it = _svcstore._load(gid)
        meta = dict(meta_of(it))
        recs = [dict(a) if isinstance(a, dict) else a for a in (meta.get("answers") or [])]
        mine = next((a for a in reversed(recs) if isinstance(a, dict) and a.get("ts") == rec.get("ts")), None)
        if mine is None:
            return
        mine["told"] = list(ids)
        meta["answers"] = recs
        it["metadata"] = meta
        _writes.save(gid, it, note=f"who {'the' if _mgates.many() else 'his'} answer was handed to")
    except Exception as e:  # noqa: BLE001  — a record kept for a reply line: the answer stands without it
        print(f"answer: {gid} told names not kept: {e.__class__.__name__}: {e}", file=sys.stderr, flush=True)


def _question_fields(item: dict[str, Any], text: str) -> dict[str, Any]:
    """The mark a record of words he typed with no option picked gets when they are nothing but a question (model/note_read.py `is_question`), with the description he asked under; {} when they are
    none. Only the server calls it, on an answer from the board's sign-in and on his comment on GitHub: no session's write reaches metadata.answers."""
    forms = _answers()._option_forms(item)
    names = [n for f in forms for n in f] + [chr(ord("A") + i) for i in range(len(forms))]
    return _noteread.question_fields(item.get("description")) if _noteread.is_question(text, _ar.recommend_stance, names) else {}


def _also_reached(meta: dict[str, Any]) -> list[tuple[str, bool]]:
    """The sessions beside the item's mover, its needs and its then-mover that hear his answer: the item's contact (`_contact_of`: the stored one while it is a front agent, else the project's -main agent) and every front
    agent he is in conversation with now (`telling.present_fronts`: his last message in its pane within the presence window), whether or not the item names it. (name, is the item's contact), contact first. Never raises."""
    out: list[tuple[str, bool]] = []
    try:
        c = _contacts._contact_of(meta)
        if c:
            out.append((c, True))
    except Exception as e:  # noqa: BLE001  — a contact that cannot be read leaves that line out; the answer is saved
        print(f"answer: contact not read: {e.__class__.__name__}: {e}", file=sys.stderr, flush=True)
    try:
        out += [(n, False) for n in _telling.present_fronts()]
    except Exception as e:  # noqa: BLE001
        print(f"answer: front agents in conversation not read: {e.__class__.__name__}: {e}", file=sys.stderr, flush=True)
    return out


def _shared_line(gid: str, rec: dict[str, Any], stays: str, done: bool, moved: bool) -> str:
    """The line the sessions get for an answer on a step that more than one member has a part in (a board of several members): who answered, the step, and who it is with now, whether it passed on
    (`moved`) or stayed. A note that does not finish the step (`done` false) is quoted."""
    step = _states.clean(rec.get("step"))
    step = step if len(step) <= 240 else step[:240].rstrip() + " …"
    head = f"[stackshot] {_members.recorded_by(rec)}"
    note = _answers()._answer_words({"text": rec.get("text"), "files": rec.get("files")}, 300) if rec.get("text") or rec.get("files") else ""
    if not done:
        return f"{head} sent a note on their step on {_gh.shown(gid)}: {step}. The item stays with {stays}: “{note}”"
    where = f"It goes to {stays} for their step now" if moved else f"The item stays with {stays}"
    return f"{head} did their step on {_gh.shown(gid)}: {step}. {where}" + (f", with their note: “{note}”" if note else "")


def _answer_deliver(gid: str, item: dict[str, Any], rec: dict[str, Any], then: str = "", handed: str = "", also: str = "", said: str = "") -> list[str]:
    """Push the answer to the item's mover (holder, never the creator) and to every session named in its needs, one line each, through the owner-notice
    path (tell_woken). A front-agent mover's line carries the mark a front agent takes. A front agent that is named in needs but neither moves the item nor takes it after the answer (the project's builder does) gets the line held for its
    next turn (_tell_aside), never the plain send that starts one. After a Done or a note on his step (`then` is who the item moved to) the then-mover is told too,
    in its own line: the step he did and "it's yours now". After a decision that handed the item to its stored then-mover (`handed`) the same: its line ends "It's yours now". A line that carries his words (a pick, a note, a Done with
    its note) is pushed to a front agent as ever; the bare hand-over of a Done with no note is a progress notice (telling.tell_own_move) when the item holds nothing for him and the front agent's own named step is not the next one: filed for its next turn, or archived with him away; a front agent whose own step is the item's first open named step is given a turn (`named=True`).
    A line that takes words he typed alone (a comment, an answer with no button) or his note on a step to a session that acts on it also says the answer or result he asks for belongs in the Answer part of the item's brief (telling.ON_BRIEF); a note the server applied itself and a held
    line for a session that only keeps up (_tell_aside) do not.
    `said` (with it no `then`): the line in place of the ones above, for an answer on a step more than one member has a part in (_shared_line); `also` is the session that takes the item once the members are through, told that line as the then-mover is.
    → the session ids told: one the front gate archived is left out, so its next write is still told his answer."""
    meta = meta_of(item)
    owner, project = _telling.holder(item), str(meta.get("project") or "")
    verb = "answered" if rec.get("kind") == AnswerKind.DECISION else "asked a question on" if rec.get("question") else "commented on"
    asked = bool(rec.get("question") and rec.get("ask"))      # a question in place of his call: the line for a session that acts on it says what to do (a comment keeps no ask)
    his, he = ("their", "they") if _mgates.many() else ("his", "he")      # beside a member's name, never "his"
    url = _item_url(gid) or _telling.notice_link(gid)
    done = f"; parked with a wake on {rec['parked']}, set by the server" if rec.get("parked") else ""   # a stored raise's park, applied
    by = _members.recorded_by(rec)      # who answered (the item's member may be another once the answer has moved it)
    line = f"[stackshot] {by} {verb} {_gh.shown(gid)} on the board: {_answers()._answer_words(rec)}{done} → {url}"
    thenid = _session_id(then or handed or also) if (then or handed or also) else ""
    if then:      # a Done: the step he did, then who has the item now and his note
        step = _states.clean(rec.get("step"))
        step = step if len(step) <= 240 else step[:240].rstrip() + " …"
        note = f", with {his} note: “{_answers()._answer_words({'text': rec.get('text'), 'files': rec.get('files')}, 300)}”" if rec.get("text") or rec.get("files") else ""
        line = f"[stackshot] {by} did {his} step on {_gh.shown(gid)}: {step}. It goes to {_sr._session_label(then)} now{note} → {url}"
    judge = ""
    if then and rec.get("kind") == AnswerKind.STEPREPLY:      # his note on the step, sent with no Done: the session that takes the item judges it (only its own line says so)
        line = (f"[stackshot] {by} sent a note on {his} step on {_gh.shown(gid)}: {step}. It goes to {_sr._session_label(then)} now with {his} note: "
                f"“{_answers()._answer_words({'text': rec.get('text'), 'files': rec.get('files')}, 300)}” → {url}")
        noted = _parked_step.unjudged(meta_of(item)) + 1
        mark = f"mark it done (done=[{noted}]) and " if noted else ""      # his step stays open under a note: this is the act that ticks it
        judge = (f". Judge the note: if it finishes the step, {mark}carry on as after a Done; if it is a question or a request, answer it or do it, then hand the item back to {by} "
                 f"with a new step (step=…); if it says {he} will do the step at a later time, park the item until then "
                 f"(update until=<that time, YYYY-MM-DDTHH:MM {_cfg.tz_abbr()}>, wait_reason=<what it waits on, at least {_cfg.WAIT_GUARD_REASON_MIN} characters>), "
                 f"leave {his} step open and hand no new step back. {_telling.ON_ITEM}")
    if said:
        line = f"{said} → {url}"
    typed = bool(rec.get("text")) and not rec.get("choice") and not rec.get("applied") and not (rec.get("kind") == AnswerKind.STEPREPLY and then)      # words alone: a comment, an answer typed with no button, a note on a step the item did not move on from (a note he sends the then-mover says it in `judge`)
    def acting(t: str) -> str:      # the line for a session that acts on his words: typed words alone also say where an answer goes
        body = t.removesuffix(f" → {url}")
        if asked:
            return f"{body}{'' if body.endswith(stops) else '.'} {_NO_CALL} → {url}"
        return f"{body}{_telling.on_brief(body)} → {url}" if typed else t
    stops = (".", "!", ")", *_noteread.ASK_MARKS)      # a line that ends in one of these takes no full stop before the next sentence
    yours = ("" if _answers()._answer_words(rec).rstrip().endswith(stops) else ".") + " It's yours now" if handed and not then else ""      # a decision handed over: the mover's line plus the tail
    to_then = lambda t: t.replace(f"It goes to {_sr._session_label(then)} now", "It's yours now", 1).replace(f" → {url}", f"{yours}{judge} → {url}", 1)      # the then-mover's own line: "It's yours now", and for a note the instruction to judge it
    told: list[str] = []
    if judge and rec.get("applied"):      # the server read his note and applied it (note_read.py): the then-mover is told what was done instead of being asked to judge the note
        judge = ". " + str(rec["applied"])
    bare = bool(then or said) and not str(rec.get("text") or "").strip()      # a Done with no note: the hand-over line carries none of his words, only that the item is the then-mover's now
    tried: list[str] = []      # every session a line was sent to, held or not: one line each, and the ones he is in conversation with (below) are not sent it twice
    def tell(sid: str, text: str, yours: bool = False) -> None:
        if yours and bare:      # the bare hand-over ("It's yours now" and nothing of his): to a front agent it is a progress notice when the item holds nothing for him (telling.own_move_kind), filed for its next turn, unless the item's first open named step is that agent's own (`named=True`): its step is the work, and the line starts its turn. A line that carries his words (a pick, a note, a Done with its note) keeps its kind and starts a turn as ever
            _telling.tell_own_move(gid, sid, text, tag="answer", items={gid: item}, named=True)
        else:
            _telling.tell_kind("", gid, sid, text, tag="answer")      # the tag's own kind (exempt); tell_kind also clears the gate's last verdict, read just below
        tried.append(sid)
        if _telling.gate_result()[0] != "held":      # the front gate archived it: nobody was told, so the session is not on the answer's record (it is told his answer at its next write) and the reply does not name it
            told.append(sid)
    if owner:
        oid = _session_id(owner)
        front = _telling.front_keeper(owner, project)[0]
        mine = oid == thenid
        base = acting(to_then(line) if mine else line)      # the mark is the item's member's (as every other notice to a front agent, _telling._mark_of), not the answerer's: the front agent mover is the item's member's, whoever answered
        tell(oid, f"{_telling._mark_of(item)} {base}" if front else base, yours=mine)
    held: list[str] = []      # front agents named in needs that neither move the item nor take it after this answer: a held line for their next turn (below), never the exempt tell that starts one
    for s in _needs_sessions(meta):
        sid = _session_id(s)
        if sid and sid not in tried:
            if sid != thenid and _handover._builder_for_front(s, meta):      # a front agent of a project whose live builder can take the item; a builderless project, a dead builder and every other session are told as ever
                held.append(s)
                continue
            tell(sid, acting(to_then(line) if sid == thenid else line), yours=sid == thenid)
    if thenid and thenid not in tried:          # the then-mover is neither the mover nor in needs (a stored `then`): it is told, and its write settles the answer
        tell(thenid, acting(to_then(line)), yours=True)
    if not tried and not held:
        print(f"answer: {gid} has no mover and names no session to tell", file=sys.stderr, flush=True)
    seen, handed_to = list(tried), list(told)
    reached = _also_reached(meta)
    reached += [(h, False) for h in held if _session_id(h) not in {_session_id(r) for r, _c in reached}]      # a front agent named in needs hears of it the same way, whether or not it is the contact or present
    for s, is_contact in reached:     # the item's contact and the front agents he is talking to now: his answer is a held line for their next turn, never a turn of its own
        sid = _session_id(s)
        if sid and sid not in seen:
            seen.append(sid)
            if _tell_aside(gid, sid, line, f" → {url}", is_contact):      # not in `told`: a front agent's write must not settle an answer the sessions that hold the item have not acted on
                handed_to.append(sid)
    _record_told(gid, rec, handed_to)
    return told


def _mail_deliver(gid: str, item: dict[str, Any], rec: dict[str, Any], then: str, stays: str = "") -> list[str]:
    """The notice after the server ticked his send step on a mail he sent (`_answer` with via "mail"): a plain line to each session that now has the item, in its own words (the server did it, from a mail: it is not his
    answer and not his note), and only to a background agent. A front agent is told nothing: the board shows the step ticked, and a front turn is for what he must do. A session whose role cannot be read counts as front. `stays`: the member the
    item passed to for their own step (a board of several members), which every line then names. → the session ids told."""
    meta = meta_of(item)
    project = str(meta.get("project") or "")
    url = _item_url(gid) or _telling.notice_link(gid)
    step = _states.clean(rec.get("step"))
    step = step if len(step) <= 240 else step[:240].rstrip() + " …"
    thenid = _session_id(then) if then else ""
    head = f"[stackshot] The server saw a mail {_members.recorded_by(rec)} sent that fits {'their' if _mgates.many() else 'his'} step on {_gh.shown(gid)}: {step}. It ticked the step"
    told: list[str] = []
    names = [n for n in (_telling.holder(item), *_needs_sessions(meta), then) if n]
    for n in names:
        sid = _session_id(n)
        if not sid or sid in told or _telling.front_keeper(n, project, strict=True)[0]:
            continue
        goes = f"It goes to {stays} for their step now" if stays else "It's yours now" if sid == thenid else f"It goes to {_sr._session_label(then)} now"
        _telling.tell_woken(gid, sid, f"{head}. {goes} → {url}", tag="answer")
        told.append(sid)
    return told


ANSWERED = "answered"      # in `drop`: a decision's call was recorded (not a question, not a watcher's ask)


@contextlib.contextmanager
def _release_dropped(gid: str, drop: list[Any]) -> Iterator[None]:
    """The outermost of `_answer`'s locks: when the body that held them saved the drop of `gid` (`drop` is then not empty), the items that waited on it are released as the body is left, whatever way it is left: a delivery or a
    bookkeeping step that raised after the close was saved must not keep its dependents blocked, and the error goes on up. The release takes the item lock itself and tells the waiters once it is let go: here, no lock is held.
    A release that fails is a stderr line (the close is saved; the error already on its way up is the one the caller sees). The same way out tells the event waits that wait on the answer to a decision (`drop` holds
    ANSWERED: the call was recorded): every item with an `item_answered <gid>` wait turns to its mover (service/event_waits.evwait_report)."""
    try:
        yield
    finally:
        if True in drop:
            try:
                _wakes.release_after(gid, "dropped", "", "")
            except Exception as e:  # noqa: BLE001
                print(f"answer: {gid} dropped but its after releases failed: {e}", file=sys.stderr, flush=True)
        if ANSWERED in drop:
            try:
                _evwaits.evwait_report(_ew.event(_ew.ITEM_ANSWERED, key=gid, what=f"the decision on {_gh.shown(gid)} was answered"))
            except Exception as e:  # noqa: BLE001
                print(f"answer: {gid} answered but the waits on its answer were not told: {e.__class__.__name__}: {e}", file=sys.stderr, flush=True)


def _consent_answer(gid: str, item: dict[str, Any], meta: dict[str, Any], choice: str, text: str, who: str) -> AnswerCode:
    """The consent step's answer, under the item lock: the member it asks writes B or declined into `metadata.consent` and ticks the step, and the item keeps waiting (nothing is handed over, no session is told).
    Another member's pick writes nothing (`notyours`), and a record that names another item (copied or moved here) writes nothing (`stale`). → the code the page's notice reads: decision | notyours | stale (also an A that the record does not offer)."""
    c = _consent_step.asking(meta)
    if c["item"] not in {x for x in (str(gid), str(item.get("gid") or ""), str(item.get("id") or "")) if x}:
        print(f"consent: {gid}: the record names item {c['item']}, not this one: not answered", file=sys.stderr, flush=True)
        return AnswerCode.STALE
    if _mgates.many() and not _model.names_member(c["member"], _model.norm_who(who)):
        return AnswerCode.NOTYOURS
    if _consent_step.LABELS[choice] == "A" and not _consent_step.offers_a(c):      # A was never offered on this record (no personal board): the question the page drew had no such answer, nothing is written
        return AnswerCode.STALE
    now = time.time()
    rec: dict[str, Any] = {"ts": now, "kind": AnswerKind.DECISION, "choice": choice, "via": "board", "ask": _consent_step.ask_line(c), **({"text": text} if text else {})}      # `ask`: the question he answered, as every decision record keeps it (the answer frame's and the History's readers)
    _members.stamp(rec, who)
    meta["answers"] = [*(meta.get("answers") if isinstance(meta.get("answers"), list) else []), rec]
    state = _consent_step.answer(meta, choice, who, now)
    item["metadata"], item["updated"] = meta, now
    _writes.save(gid, item, note=f"consent {state}: {choice}", author=(who, "board"))
    print(f"consent: {gid}: {c['member']} answered {choice} ({state}) for {c['source']}", file=sys.stderr, flush=True)
    _hooks().publish()
    return AnswerCode.DECISION


def _keep_note(gid: str, item: dict[str, Any], note: str, code: AnswerCode, pick: str = "", why: str = "", by: str = "", mark: dict[str, Any] | None = None, files: list[dict[str, Any]] | None = None) -> AnswerCode:
    """An answer note that has no decision to go with it (the item is closed, or the question it answered has changed) is kept as his comment on the item and told to the mover, as any comment of his
    is: the board never drops what he wrote. `pick` is the option he sent with it and `why` the words that name it in front of the note ("the item is closed", "the item no longer asks this"). A second
    send of the same thing by the same person is a no-op: the same text, or the same pick with the same note that a decision just recorded, among the item's latest answers within ten minutes (a double click). `by` is the person who wrote it (the first person when none is named): it is kept on the comment and is the save's author. `files` (service/memo_files.records) go with the comment and move from pending to the item once it is saved.
    → `code`, the notice the page shows (it says the note was kept). `mark`: what the caller read of the words and keeps on the record (a question's mark). The caller holds the item and answer locks."""
    now = time.time()
    meta = dict(meta_of(item))
    text = f"({why}: {pick}) {note}" if why and pick else note
    def _ts(a: dict[str, Any]) -> float:
        try:
            return float(a.get("ts") or 0)
        except (TypeError, ValueError):      # a hand-edited record
            return 0.0
    who = by or _members.first_name()
    for a in (meta.get("answers") if isinstance(meta.get("answers"), list) else [])[-3:]:
        if isinstance(a, dict) and _mgates.said_by(a, who) and now - _ts(a) < 600 and (a.get("text") == text or (pick and a.get("choice") == pick and a.get("text") == note)):
            return code
    rec: dict[str, Any] = _members.stamp({"ts": now, "kind": AnswerKind.COMMENT, **(mark or {}), "text": text, "via": "board"}, who)      # `by` only when it is not the first person's (a record with none reads as the first person's)
    if files:
        rec["files"] = files
    prior = meta.get("answers") if isinstance(meta.get("answers"), list) else []
    meta["answers"] = [*prior, rec]
    item["metadata"], item["updated"] = meta, now
    _writes.save(gid, item, note=_hooks().answer_note(rec), author=(who, "board"))
    if files:
        _memo.commit(gid, files)
    item["gid"] = gid
    told = [t for t in _answer_deliver(gid, item, rec) if t]
    print(f"answer: {gid} {code}: his note kept as a comment, told {', '.join(told) or 'nobody'}", file=sys.stderr, flush=True)
    _hooks().publish()
    return code


def _rule_held(gid: str, item: dict[str, Any], choice: str, text: str, who: str, files: list[dict[str, Any]]) -> AnswerCode:
    """The owner's OK or Reject of a member's waiting change (service/owner_ok.py): recorded as their answer, the hold ended, and the agents whose move it is told. The caller holds the item and answer locks."""
    meta = dict(meta_of(item))
    now = time.time()
    rec: dict[str, Any] = _members.stamp({"ts": now, "kind": AnswerKind.DECISION, "choice": choice, "via": "board", **({"text": text} if text else {}), **({"files": files} if files else {})}, who)
    meta["answers"] = [*(meta.get("answers") if isinstance(meta.get("answers"), list) else []), rec]
    item["metadata"] = meta
    ok = choice == _owner_ok.OK
    new = _owner_ok.end(item, ok)
    item["updated"] = item["state_updated"] = item["confirmed"] = now
    _writes.save(gid, item, author=(who, "board"))
    meta = meta_of(item)
    if is_open(item):
        then = [_telling.holder(item), *(meta.get("needs") or [])]
        did = "OK'd" if ok else "rejected, and the server put back,"
        for name in dict.fromkeys(str(x) for x in then if x and not _members.is_member(str(x)) and str(x) not in _NEEDS_KINDS):
            _telling.tell_woken(gid, name, f"[stackshot] {who} {did} a member's {'new item' if new else 'change'} on {_gh.shown(gid)}. It may be acted on now. → {_telling.notice_link(gid)}", tag="answer")
    return AnswerCode.DECISION


def _answer(gid: str, choice: str, text: str, act: str, via: str = "board", mail: dict[str, Any] | None = None, by: str = "", ref: str = "", files: list[str] | None = None, drop: list[Any] | None = None) -> AnswerCode:
    """Record one answer from the board → what happened, the code the page's notice reads (model/answer_code.py): decision | comment | done (sent), closednote | stalenote (a note he wrote on a closed item, or on a question that changed, is kept as a comment), closed | stale (no note: nothing written), or empty | emptynote | toolong | nostep | nomover | notyours | askwaits | keyitem (nothing written; `keyitem` = anyone but the owner, on the item that asks about a caller's key; `emptynote` is a Send note on a blank box, `notyours` a card another member was asked to pick, `askwaits` the Done of a member with a part in the step while a question on the item holds it back). A step form has two buttons and an optional note box.
    Done (act=done) with nothing in the box is his word that the step is finished (`done`: the item goes to its then-mover, recorded as his answer "Done"). A Done pressed with words or files in the box (a Ctrl+Enter in it presses the first button) is not
    that word: it is stored and handled as a note (act=note, below), because a note never closes the step by itself. `via` is where the answer came from: "board" for his click, "mail" when the server settles
    his send step because a mail he sent fits it (service/sent_match.py; the answer then reads Done by a mail, and is no word of his for a wait or a date). A mail tick passes `mail` = {"step": the step it was asked about, "since": the item's state clock then, "note": the server's
    own sentence} and no text: under the lock it is dropped, nothing written, unless the item is open, in your-step with that very step and clock (else `changed`, `closed`) and asks nothing beside it (an ask, options or a decision need: `beside`);
    the sentence is kept as `server_note`, never as his `text`; nobody is told it as his answer, a background agent is told plainly what the server did and a front agent nothing; no answer is left pending for escalation. Send note (act=note, text required) is his note on a step that stays open (`stepreply`: kind step-reply, and the item goes to its then-mover too, which judges whether the note finishes the step);
    on an item with no step any more it is a comment, and with no text nothing is written (`emptynote`). `ref` is the reference of the question the form showed (model/ask_ref.py): while the item needs a decision, a pick or an
    answer in the box sent with a reference other than the standing question's is no answer to it (`stale`, nothing written; with a note `stalenote`, the note kept as a comment, as for any answer to a question that changed,
    the pick named without its card letter); with no reference nothing is compared, unless the question was written again by a VM-held key (ask_rec `revised`) or such a key changed a page the item shows (`canvas_rev`): then it is stale too. `by` is the name of the person who answered (the route's signed-in person): it is stored on the answer as `by` (when it is not the first person, whose answers carry none), ticks his
    step and is the save's author; none stands for the first person, and a mail tick records no `by`. `files` are the ids of memo files uploaded to this item and not sent yet (service/memo_files.py): they are checked under the item lock before anything is written (one send takes a pending id) (`memo_files.Refused` for a bad list, nothing written), recorded on the answer (`files`) and moved from pending to the item once it is saved; a note of files alone is a comment. A page loaded before this form posts act=send (an empty box is a Done, a note is a step-reply, as ever) or act=comment (a comment only, the step stands).
    On a board of several members only the member an item asks answers it, whoever else has had a part in it: a question is its asked member's (member_gates.asked_member), a step is every member's who has a part
    in it (steps.takes_part). What anyone else sends is kept as their own comment and ticks nothing; with no text nothing is written: a pick or a bare answer to another member's question is `notyours`, a Done or a
    note on a step they have no part in `nostep`, and a Done on their step that a standing question holds back (below) `askwaits`. A step is answered member by member. Done ticks the steps that are the answering member's or no one's, never another member's. A Done on a step is also refused, the
    same way, for anyone while a question stands on an item two members have had a part in (steps.several_hold: a page drawn before the question was added, and a Done passed on would take the question to the next
    member), for anyone but the member asked on any other item while one stands, and as a mail tick on a step asked of anyone but the first person.
    While another member has a part in the step too (_handover._share_step): a Done on the member's own step passes the item to the member of the next open step
    (`done`, `stepreply`), a Done on another's step ticks only theirs and the item stays (`partdone`), a note that does not say done ticks and moves nothing (`comment`), and no session has to be set to take the item.
    Words typed with no button, off a step, that are nothing but a question (`_question_fields`) decide nothing (`comment`): they are recorded as a comment marked `question`. Typed in place of his call, the item still
    leaves his queue for its mover as after a decision, his step is not ticked and no option is taken; the mover answers on the item and puts the decision back (service/gates.py `gate_decision_again`).
    """
    choice, text, act = str(choice or "").strip(), str(text or "").replace("\r\n", "\n").replace("\r", "\n").strip(), str(act or "").strip()
    who = one_line(by) or _members.first_name()      # the person the answer is recorded under: the route passes the signed-in person's name (`by`); a server tick on a mail, and a caller that names none, stand for the first person
    if len(text) > _answers()._ANSWER_TEXT_MAX:
        return AnswerCode.TOOLONG
    own_release = drop is None      # a caller that holds the locks itself (web/client_answer.py) passes its own `drop` and runs the release as its outermost, with the locks let go
    drop = [] if drop is None else drop       # set once the drop is saved: the release below then runs on every way out of the locks, a delivery or a bookkeeping step that raised included
    stored: dict[str, Any] | None = None      # the answer's record once it is saved: the page's timeline line is queued from it after the locks (service/answer_timeline.py)
    with (_release_dropped(gid, drop) if own_release else contextlib.nullcontext()), _writes.ITEM_LOCK, _answers()._ANSWER_LOCK:      # the order every writer takes (an update holds the item lock and then acks here): the item first, the pending answers second; the release is the outermost, so it runs with both let go
        item = _svcstore._load(gid)
        about_key = _key_card.asks_about(item)
        if about_key and who != _members.first_name():      # whether to trust a caller's key is the owner's to say, and nobody else writes on that item (writes.key_item_guard)
            return AnswerCode.KEYITEM
        if about_key and act == "answer" and not choice:
            act = "comment"      # words with no button are his note there: the question stays put, since no session could put it back
        if _owner_ok.record(item) is not None and is_open(item):      # a member's change waits: only the owner's OK or Reject ends it; any other words are a comment
            kept = _memo.records(gid, [str(i) for i in files]) if files else []
            if choice in (_owner_ok.OK, _owner_ok.REJECT) and who == _members.first_name():
                return _rule_held(gid, item, choice, text, who, kept)
            if choice and who != _members.first_name():
                return AnswerCode.NOTYOURS
            return _keep_note(gid, item, text, AnswerCode.COMMENT, "", "", by=who, files=kept) if text else AnswerCode.EMPTY
        recs = _memo.records(gid, [str(i) for i in files]) if files else []      # the files of this note, checked under the item lock, where the files of the send before it have moved already: one send takes a pending id, a second naming it is refused (memo_files.Refused: nothing written, the other files stay waiting)
        if not is_open(item):
            return _keep_note(gid, item, text, AnswerCode.CLOSEDNOTE, choice, "the item is closed", by=who, files=recs) if text else AnswerCode.CLOSED      # a note on a closed item is kept as his comment
        meta = dict(meta_of(item))
        if via != "mail" and _consent_step.asking(meta) and choice in _consent_step.LABELS:      # the member's answer to the consent step of an item that waits (model/consent_step.py): no decision is stored, the wait stays
            return _consent_answer(gid, item, meta, choice, text, who)
        if via == "mail":               # the server's tick: checked again here, under the lock, against the step it was asked about; anything else dropped, nothing written
            if not mail or text or act != "done":
                return AnswerCode.EMPTY
            try:
                clock_ok = float(item.get("state_updated") or 0) == float(mail.get("since"))
            except (TypeError, ValueError):
                clock_ok = False
            if meta.get("state") != "your-step" or _states.clean(meta.get("step")) != mail.get("step") or not clock_ok:
                return AnswerCode.CHANGED
            if meta.get("ask") or meta.get("options") or "decision" in _needs_kinds(meta):
                return AnswerCode.BESIDE         # a question for him stands beside the step: a mail is no answer to it, and a Done would take his decision need off
        earlier = _watch.before_rewording(meta)      # the server worded its own question again (an earlier version's words, the same buttons): a page that showed it before asked this very question
        if ref and earlier and ref == _answers()._question_ref({**item, "metadata": earlier}):
            ref = _answers()._question_ref(item)
        if (ref or _askl.rec_of(meta).get("revised") or meta.get("canvas_rev")) and "decision" in _needs_kinds(meta) and (choice or (act == "answer" and text)) and ref != _answers()._question_ref(item):      # the question was rewritten after the page showed it: a label it kept is no pick of the new one
            late = "late, the question was rewritten after the page showed it"      # said in front of a note with no pick too: its reader must not take it for an answer to the new question
            pick = _answers()._posted_name(choice)      # never split against the item's options: they may stand in another order now
            return _keep_note(gid, item, text if pick else f"({late}) {text}", AnswerCode.STALENOTE, pick, late, by=who, mark={} if pick else _question_fields(item, text), files=recs) if text else AnswerCode.STALE
        stepped, then, handed, letter, until = False, "", "", "", ""
        pressed = choice      # the button he pressed, if any, whatever the branches below make of it
        if choice:
            choice, letter = _answers()._split_letter(item, _watch.current_choice(meta, choice))      # the board's box posts "B · <label>": the label is the choice, the letter is kept beside it (a label an earlier version gave a watcher's button reads as the button's own)
        if choice:                      # an option's button: only while the item needs his decision, and only one of the item's stored options (Approve and Decline are no fallback); with none stored, Yes or No (the same two the page draws)
            valid = [f[0] for f in _answers()._option_forms(item)] or [o["label"] for o in _hooks().yesno_options(item)]
            if "decision" not in _needs_kinds(meta) or choice not in valid:
                if "decision" in _needs_kinds(meta) or not isinstance(meta.get(_askl.LEFT), dict):
                    return _keep_note(gid, item, text, AnswerCode.STALENOTE, choice, "late, the item no longer asks this", by=who, files=recs) if text else AnswerCode.STALE      # his note is kept as a comment; a bare pick on a question that changed is not an answer to the new one
                text, choice, kind = f"(late, on the ask the server took off {'their' if _mgates.many() else 'his'} move: {_clip_line(str(meta[_askl.LEFT].get('ask') or ''), 120)}) {choice}" + (f" — {text}" if text else ""), "", AnswerKind.COMMENT      # his pick is kept as his comment, never lost
                if meta[_askl.LEFT].get("draft") and meta[_askl.LEFT]["draft"] == _draft.normalize(_draft.kept(item)):
                    meta[_draft.ANSWERED] = True      # that ask offered this very text (decided when it was taken off): it stays readable for the session his pick reaches, as a pick made in time leaves it
            else:
                kind = AnswerKind.DECISION
        elif act == "done" and not ((text or recs) and meta.get("state") == "your-step" and _states.clean(meta.get("step"))):      # the Done button of a step form with nothing written beside it. Only an item that stands in your-step with its step line has one: any other is refused, nothing written. Words or files beside a Done on a step are a note (the next branch): a note never closes the step, the session that takes the item judges it
            if meta.get("state") != "your-step" or not _states.clean(meta.get("step")):
                return AnswerCode.NOSTEP
            kind, choice, stepped = AnswerKind.DECISION, "Done", True
        elif act in ("note", "done"):    # the Send note button of a step form, and a Done pressed (a Ctrl+Enter in the box) with words or files in it: only with text (an empty box is no Done); his note on the step, handed to the then-mover to judge; an item that has no step any more: a comment
            if not text and not recs:
                return AnswerCode.EMPTYNOTE
            if meta.get("state") == "your-step" and _states.clean(meta.get("step")) and text:
                kind, choice, stepped = AnswerKind.STEPREPLY, "", True
            else:
                kind = AnswerKind.COMMENT
        elif act == "send":             # the one button of a step form before the two-button form (a page loaded earlier posts it). Empty box = the step is done; a note = his note on the step, handed to the then-mover to judge. An item that has no step any more: a note is a comment, an empty box nothing
            if meta.get("state") == "your-step" and _states.clean(meta.get("step")):
                kind, choice, stepped = (AnswerKind.STEPREPLY, "", True) if text else (AnswerKind.DECISION, "Done", True)
            elif text or recs:
                kind = AnswerKind.COMMENT
            else:
                return AnswerCode.NOSTEP
        elif act in ("answer", "comment") and (text or recs):
            kind = AnswerKind.DECISION if act == "answer" and text and "decision" in _needs_kinds(meta) else AnswerKind.COMMENT      # a stale tab's Send as an answer, after the decision is gone, is a comment: nothing he wrote is lost
        else:
            return AnswerCode.EMPTY
        sender = _model.norm_who(_members.first_name() if via == "mail" else who) if _mgates.many() else ""      # several members: only the one asked answers (a mail is the first person's)
        member = sender if stepped else ""      # and a step is answered member by member
        asked_of = _mgates.held_for(meta) if member else ""      # whose question stands beside the step
        if member and (asked_of not in ("", member) or (asked_of and _steps.several_hold(meta)) or (via == "mail" and member != _steps.member_for(meta.get("step"), meta)) or not _steps.takes_part(meta, member)):
            if not text:
                return AnswerCode.ASKWAITS if asked_of and _steps.takes_part(meta, member) else AnswerCode.NOSTEP      # a part in the step, held back by the question: the notice says what to do
            kind, choice, stepped, member = AnswerKind.COMMENT, "", False, ""      # not theirs to finish: what they wrote is kept as their note
        elif sender and not stepped and kind == AnswerKind.DECISION and sender != _mgates.asked_member(meta):      # a question asked of another member: nothing is answered
            if not text:
                return AnswerCode.NOTYOURS
            kind, text, choice = AnswerKind.COMMENT, f"(pressed: {choice}) {text}" if choice else text, ""      # their note, the card they picked named in front of it
        if member:
            _steps.settle_members(meta, meta)      # whose each bare step is, read before this answer takes any line out
        shared = bool(member) and (member != _steps.member_for(meta.get("step"), meta) or any(m != member for m in _steps.open_members(meta)))      # another member has a part in it too
        stays, done, moved = "", False, False      # of a shared step: who it is with after this answer, whether the answer finished the member's part, and whether the step passed on
        eff = _watch.answer_effect(meta, choice, text, _pages.zone_now().date()) if kind == AnswerKind.DECISION and not stepped else {"do": ""}     # a pick on a watcher ask, or his words in the box, acts on the item
        now = time.time()
        asks = _question_fields(item, text) if kind in (AnswerKind.DECISION, AnswerKind.COMMENT) and not stepped and not pressed and via != "mail" else {}      # nothing but a question, typed with no pick: no call of his
        if asks and eff["do"] == "words":
            eff["question"] = "1"      # a watcher ask: the item goes to its mover as with any words in the box, and the lines say he asked
        rec: dict[str, Any] = {"ts": now, "kind": AnswerKind.COMMENT if asks else kind, **asks}
        if choice:
            rec["choice"] = choice
        if text:
            rec["text"] = text
        if recs:
            rec["files"] = recs
        rec["via"] = via
        if about_key:
            rec["card"] = _key_card.seal(item)      # what the item showed when it was answered, read before the answer takes the question off: Approve counts only on the server's own words (caller_pass._settle_one)
        if via != "mail":
            _members.stamp(rec, who)     # whose answer it is (the board's sign-in), written when it is not the first person's: a record with no `by` reads as the first person's, and a server tick on a mail names no one
        if via == "mail":
            rec["server_note"] = _clip_line(str((mail or {}).get("note") or ""), 300)
        forms = _answers()._option_forms(item)         # the item's valid options, as the page drew them: (the name a pick is stored under, the label shown, the label stored)
        names = [f[0] for f in forms]
        if choice and not stepped and choice in names:      # the option picked, by the name it is stored under (the list is valid, so its places are the stored list's)
            picked = meta["options"][names.index(choice)]
        else:
            picked = next((o for o in meta.get("options") or [] if isinstance(o, dict) and str(o.get("label") or "").strip() == choice), {}) if choice and not stepped else {}     # a Done is no option: a stale option named Done (with a wake) is not his pick
        matched = bool(choice) and not stepped and choice in names   # his pick is one of the item's (valid) options, by label
        if kind == AnswerKind.DECISION and not stepped and forms and not asks:      # the options he was shown stay on his answer (the History lists them whole, the picked one marked, though a pick takes them off the item); as stored, the card's letter is dropped again on read
            rec["options"] = _hooks().options_of(item, raw=True)
        if matched:                     # the record keeps what he chose: the clear below takes the options off the item
            rec["choice_line"] = str(picked.get("line") or "").strip()
            if letter:
                rec["letter"] = letter      # the letter the box drew beside it (three or more options): a note that names a letter still reads right later
        parked = ""                     # an option that carries a wake (a stored raise's "Park until …"): the server applies his choice itself
        if kind == AnswerKind.DECISION and picked.get("wake"):
            parked = rec["parked"] = _pane_recovery._idle_park_at(str(picked["wake"]), text)
        prior = meta.get("answers") if isinstance(meta.get("answers"), list) else []
        meta["answers"] = [*prior, rec]
        if stepped or (kind == AnswerKind.DECISION and not asks):
            _parked_step.forget(meta)      # a newer answer of his replaces what an earlier note left to hand back
        if stepped:                     # the step is done: the state and its step go, and the item moves to its then-mover with his words (the answer) on it, recorded as his
            rec["step"] = _states.clean(meta.get("step"))
            _pm = dict(meta); _watch.end_wait(_pm)      # who takes it is read with any leftover wait already ended (a stored wait would make the item read as waiting, with no then)
            then = _model.derive({**item, "metadata": _pm}).then
            if then and not _members.is_member(then) and not _model.norm_who(meta.get("then")):      # no stored `then`: the default is the first session in needs; a front agent there is not who takes the item after his step, the project's builder is (a builderless project keeps the front agent)
                then = _handover._builder_for_front(then, meta, stamp=True) or then
            if not then or _members.is_member(then):      # no default mover and no session in needs: the front agent that holds the item's next open named step when the project has a builder; a project with no builder hands it to the session its next open step names, else its contact; else the item goes to its project's keeper at once, as mover
                then = _handover._front_step_holder(meta) or _holders._builderless_answer_to(meta, str(meta.get("project") or "")) or _telling.auto_mover(_telling.project_keeper(str(meta.get("project") or ""), ""), str(meta.get("project") or ""), admit=True, stamp=True)      # never a front agent when the project has a builder
            if not shared and (not then or _members.is_member(then)):      # nobody to take it (no default mover, no session in needs, no keeper): not recorded, nothing written
                return AnswerCode.NOMOVER
        if shared:                      # another member has a part in the step: it stays a step, with one of them
            done = kind == AnswerKind.DECISION or bool(_noteread.read(text, _pages.zone_now(), _watch.parse_date)["done"])
            was = _steps.member_for(meta.get("step"), meta)
            stays = rec["left_with"] = _handover._share_step(meta, rec, member, done, now)      # the item is still on a step, and whose: the answer line says so whenever it is read
            moved = stays != was
            if moved:
                item["state_updated"] = item["confirmed"] = now
        elif stepped:
            if kind == AnswerKind.DECISION:          # his word that the step is done checks it on the item's checklist (a note leaves it open: the session that takes the item judges it)
                _handover._check_his_step(meta, rec["step"], now, by=who, member=member)
            else:                           # his note on the step: the server applies the two notes it reads whole (note_read.py: he did it, or he names a later time); any other leaves the step open for the session that judges it (waits/parked_step.py)
                said = _noteread.read(text, _pages.zone_now(), _watch.parse_date)
                if said["until"]:           # "tomorrow evening": his step stays open and the item waits until then, on his words (the park path below); the then-mover is told it is held
                    until = said["until"]
                    rec["applied"] = f"The server read the note as a later time and parked the item until {until} {_cfg.tz_abbr()}: nothing is asked of you before then."
                elif said["done"]:          # "ran it": his step is ticked as a Done ticks it (every open line of his) and shows his words (N4), the then-mover is told
                    _hs.tick(meta, str(meta.get("owner") or ""), who, now, _hs.answer_words("", text), make=_holders._owner_want(meta), writer=NAME, add=False)
                    _handover._check_his_step(meta, rec["step"], now, by=who, member=member)
                    rec["applied"] = f"The server read the note as done and ticked {'their' if sender else 'his'} step: carry on as after a Done."
                if not said["done"]:
                    _parked_step.keep(meta, meta.get("step"), meta.get("step_lines"), sender or _model.item_person(meta).name, bool(until), now, _hs.answer_words("", text))
            if not until:
                _hs.route_answered(meta)      # a script's route does not ask him again on an item he answered
            _holders._state_end(meta, "your-step")
            meta.pop("mover", None); meta.pop("then", None)
            _watch.end_wait(meta)           # a hold, its wake and any wait end with his step, as at the watcher's arrival (one list, watchers.LIVE_DROP; the owner's words for the wake go with it)
            _needs_store(meta, _canon_needs([x for x in _needs_of(meta) if x.lower() != "decision"]))      # a needs that named him would read the item as his call again
            if not _draft.his_open({**item, "metadata": meta}) and not _draft.to_send(item):
                meta.pop("draft_head", None); meta.pop("draft", None)     # no line of his stays open: the text he was to post is posted (a note that names a later time, one that leaves a line of his open, or a text a session may still send keeps it; draft.settle says whether it is offered)
            if then and not _members.is_member(then):
                _handover._hand_to_mover(meta, then)      # mover = then and named first in needs, as the decision path does (else notice_to falls back to the page's keeper)
            if until:                       # a note that names a later time: on hold until then, as a park leaves it; his words are the ones behind the wake (they let it stand past the usual cap)
                until = _wakes.parse_wake(until)
                meta["until"] = until           # the one date the wait ends on (until_write.py); no hold and no wake are stored
                _owner_words._cap_ok_put(meta, "wake", until, "a board note", quote=text, source=f"{sender or _model.item_person(meta).name}'s note on {'their' if sender else 'his'} step, {_hooks().when_words(dt.datetime.fromtimestamp(now, _hooks().zone()))}")
            item["state_updated"] = item["confirmed"] = now
        if kind == AnswerKind.DECISION and not stepped:          # his call is in, or he asked about it first: off his queue at once; the sessions named in needs stay named
            mover_in, then_in = _model.norm_who(meta.get("mover")), _model.norm_who(meta.get("then"))      # as stored before the call: read now, for the hand-over below
            beside = meta.get("state") == "your-step" and bool(_states.clean(meta.get("step")))      # the ask stands beside a your-step: his answer to it is not his word that the step is done
            if beside and parked:      # "Park until" on the ask parks the step beside it too: it comes back when the wait ends
                _parked_step.keep(meta, meta.get("step"), meta.get("step_lines"), sender or _model.item_person(meta).name, True, now)
            if not asks:
                _hs.tick(meta, str(meta.get("owner") or ""), who, now, _hs.answer_words(choice, text), make=(_forms.decide_of(meta.get("ask")) or _holders._OWNER_STEP_NONE) if beside else _holders._owner_want(meta), writer=NAME, apart=beside)      # N4: his answer ticks his step, shown on it (`→ the option`); an item that asked before the server made his steps gets the step now, done
            elif not beside:      # a question ticks nothing: the server's open step goes with the decision need, and putting the decision back makes it anew (beside a your-step, the step that stands is that one: left)
                _hs.drop_open(meta, str(meta.get("owner") or ""), NAME, now, also=_holders._owner_want(meta))
            _needs_store(meta, _canon_needs([x for x in _needs_of(meta) if x.lower() != "decision"]))
            if meta.get("ask"):
                if meta.get("ask_rows"):
                    rec["ask_rows"] = meta["ask_rows"]
                rec["ask"] = str(meta["ask"])   # the ask he answered stays with his answer: the item drops it, and a decision asked again within an hour with that same ask is refused (gates.gate_decision_again)
            meta.pop("ask", None)
            meta.pop("ask_rows", None)
            meta.pop("links", None)         # the reference links stood beside that ask: they go with it (his answer keeps the ask's words)
            meta.pop(_askl.LEFT, None)      # an answered ask leaves no "taken off" record: a late pick on an older ask reads stale
            _holders._state_end(meta, "your-call")   # the call is made: a stored your-call no longer stands (a park picked below reads as derived)
            if matched:                 # a pick among the options settles the question: ask and options go, his answer keeps the label and line
                meta.pop("options", None)
            meta.pop("idle", None)
            if parked:                  # on hold until that day, as a time park by update(until=…, wait_kind="time") would leave it; "Owner acts now" leaves it on agent
                _holders._state_end(meta)        # a hold ends a stored state of any kind (it reads as derived: parked)
                meta["until"] = parked          # the one date the wait ends on (until_write.py); no hold and no wake are stored
                _owner_words._cap_ok_put(meta, "wake", parked, "a board answer", quote=text or str(rec.get("choice_line") or ""),
                            source=f"{sender or _model.item_person(meta).name}'s answer on the board, {_hooks().when_words(dt.datetime.fromtimestamp(now, _hooks().zone()))}")   # "Park until <date>" is his own word for that date
            item["state_updated"] = item["confirmed"] = now
            effect = _wait_gates._watch_answer(item, meta, eff, now) if eff["do"] else ""     # arrived, not yet (the date he gave), drop
            if not eff["do"]:           # the watcher asks above move the item themselves (arrived, words, wait, drop); any other call is handed over here
                handed = _handover._decision_hand_over(meta, mover_in, then_in, parked=bool(parked),
                                    waiting=_item_read._model_of({**item, "gid": gid, "metadata": meta}).state == _model.WAITING, now=now)
        item["metadata"] = meta
        item["updated"] = now
        _writes.save(gid, item, note=_answers()._answer_note(rec) + (f"\n\n(effect: {effect})" if kind == AnswerKind.DECISION and eff["do"] and effect else ""), author=(NAME, "mail") if via == "mail" else (who, "board"))
        stored = rec
        if recs:
            _memo.commit(gid, recs)      # the note is saved: its files move from pending to the item
        if parked or until or (kind == AnswerKind.DECISION and eff["do"] == "wait"):
            _wake_event.wake()                     # the minute loop takes the new wake in (the event, and the wake file for a runner in another process)
        if kind == AnswerKind.DECISION and not stepped and not asks and not eff["do"]:      # his call is recorded: the items that wait on it with item_answered are told once both locks are let go (_release_dropped)
            drop.append(ANSWERED)
        if kind == AnswerKind.DECISION and eff["do"] == "drop":      # the items that waited on this one are released after both locks are let go (_release_dropped): a release tells the waiters
            drop.append(True)
        item["gid"] = gid
        took = then if then and not _members.is_member(then) else ""      # the session that takes the item after the step
        if shared:
            told = _mail_deliver(gid, item, rec, took, stays) if via == "mail" else _answer_deliver(gid, item, rec, also=took, said=_shared_line(gid, rec, stays, done, moved))
        else:
            told = _mail_deliver(gid, item, rec, then) if via == "mail" else _answer_deliver(gid, item, rec, then if stepped else "", handed)
        told = [t for t in told if t]
        ticked = shared and done and not rec.get("text")      # a bare Done on a shared step asks no session for anything
        notes = kind == AnswerKind.COMMENT and bool(told)      # his note on the item (a comment, a question among them): the session told of it answers in the brief's Answer part, which settles it
        if notes:
            prior_rec = _answers()._answers_load().get(gid)
            notes = not prior_rec or "answer_was" in prior_rec      # a call or a step of his still waiting on its mover is not taken over by a note beside it
        if via != "mail" and (kind in (AnswerKind.DECISION, AnswerKind.STEPREPLY) or notes) and not ticked and not parked and eff["do"] != "wait" and is_open(item):   # a park is acted on here, and so is a wait put back; any other decision waits for a session's write
            st = _answers()._answers_load()
            if not (_mgates.partial(rec) and sender and gid in st and st[gid].get("by") != sender):      # another member's part takes the place of no answer that still waits: that one escalates
                st[gid] = {"ts": now, "owner": _session_id(_telling.holder(item)), "project": str(meta.get("project") or ""),
                           "told": told, "words": _answers()._answer_words(rec, 300), **({"question": True} if asks else {}), **({"by": sender} if sender else {}), **({"answer_was": _bt.answer_of(item)} if notes else {})}
                _answers()._answers_save(st)
    if stored is not None and not asks:
        _timeline.note(gid, item, stored, _answers()._choice_words(stored))      # never raises, never waits on a brain: the answer is stored and returned as ever
    if shared and not moved:      # the item is where it was: the notices that say it moved on do not fit
        code = AnswerCode.PARTDONE if done else AnswerCode.COMMENT
    elif stepped:      # a Done with words in the box is a step-reply by now (`donenote` is no code the server returns any more; the page keeps its notice for a link from an earlier version)
        code = AnswerCode.STEPREPLY if kind == AnswerKind.STEPREPLY else AnswerCode.DONE
    else:      # a question in place of his call decided nothing
        code = AnswerCode.DECISION if kind == AnswerKind.DECISION and not asks else AnswerCode.COMMENT
    print(f"answer: {gid} {code} from {'a sent mail' if via == 'mail' else 'the board'}" + (f", parked until {parked}" if parked else "") + f", told {', '.join(told) or 'nobody'}", file=sys.stderr, flush=True)
    _hooks().publish()
    if stored is not None and not asks:
        _hooks().stale_wake("answer")      # an item that waits on this one may now hold on a basis that happened: its mover is told once (health/stale_wait_wake.py)
    return code


def _answer_tick(now: float | None = None) -> list[str]:
    """The escalation pass (on the runner): a decision answer that no session it was sent to has followed with a write to
    the item within _ANSWER_ESCALATE_S goes to the project's keeper (page_keeper: the project's keeper), once; then it is dropped. A closed
    or missing item drops it silently, and so does a keeper that is the mover itself. A note of his (a record with `answer_was`) first sends its mover one reminder to write the Answer part of the
    item's brief, at the same age, and goes to the keeper one interval after that reminder when the Answer part is still as it was. → the gids escalated."""
    try:
        return _answer_escalate(now)
    finally:
        try:
            _timeline.answer_timeline_tick(now)      # after the escalation, so a slow brain never holds it up: the retries of the timeline lines of his answers (service/answer_timeline.py), at most a few lines per pass
        except Exception as e:  # noqa: BLE001
            print(f"answer: timeline retry failed: {e.__class__.__name__}: {e}", file=sys.stderr, flush=True)


def _answer_escalate(now: float | None = None) -> list[str]:
    now = time.time() if now is None else now
    out: list[str] = []
    tells: list[tuple[str, str, str, dict[str, Any]]] = []      # (gid, the keeper's session id, the notice, its pending record): sent after the lock is let go (a send that fails records itself on the item, and the item lock is taken before the pending answers, never after); the record is put back when its send raised
    nudges: list[tuple[str, str, str]] = []      # (gid, the mover's session id, the reminder): the same, for the reminder of a note; the record stays pending with `reminded` set
    with _answers()._ANSWER_LOCK:
        st = _answers()._answers_load()
        due = [g for g, e in st.items() if now - float(e.get("reminded") or e.get("ts") or 0) >= _answers()._ANSWER_ESCALATE_S]
        if not due:
            return out
        for gid in due:
            e = st.pop(gid)
            try:
                it = _svcstore._load(gid)
            except ToolError:
                continue
            if not is_open(it):
                continue
            meta = meta_of(it)
            owner, project = _telling.holder(it), str(e.get("project") or meta.get("project") or "")
            at = _hooks().when_words(dt.datetime.fromtimestamp(float(e.get("ts") or now), _hooks().zone()))
            who = e.get("by") or _model.item_person(meta).name
            if "answer_was" in e and not e.get("reminded") and owner:      # his note: its mover is asked once to write the Answer part, before the keeper hears of it
                nudges.append((gid, _session_id(owner), f"[stackshot] {who} {'asked a question on' if e.get('question') else 'commented on'} {_gh.shown(gid)} on the board at {at} and the Answer part of its brief "
                                                       f"has not changed in {_answers()._ANSWER_ESCALATE_S / 60:g} min: {e.get('words') or ''}. {_telling.ON_BRIEF} → {_item_url(gid) or _telling.notice_link(gid)}"))
                st[gid] = {**e, "reminded": now}
                continue
            stew = _telling.page_keeper(project) or _telling.project_keeper(project)
            sid = _session_id(stew) if stew else ""
            waited = _answers()._ANSWER_ESCALATE_S if not e.get("reminded") else now - float(e.get("ts") or now)
            if not sid or sid == _session_id(owner):
                print(f"answer: {gid} unacted after {_answers()._ANSWER_ESCALATE_S / 60:g} min, but no keeper other than its mover to tell", file=sys.stderr, flush=True)
                continue
            olabel = _sr._session_label(owner) if owner else "none"
            did, see = ("asked a question on", "see that his question is answered on the item") if e.get("question") else ("commented on" if "answer_was" in e else "answered", f"see that {'the' if e.get('by') else 'his'} answer is acted on")
            if "answer_was" in e:
                see = "see that his note is answered in the Answer part of the item's brief"
            tells.append((gid, sid, f"[stackshot] {who} {did} {_gh.shown(gid)} on the board at {at} and its mover {olabel} has not written to the item "
                                  f"in {round(waited / 60):g} min: {e.get('words') or ''}. As {_telling.keeper_words(project, stew)}: {see} "
                                  f"(by {olabel}, or the session named in its needs). → {_item_url(gid) or _telling.notice_link(gid)}", e))
            out.append(gid)
        _answers()._answers_save(st)
    failed: Exception | None = None
    unsent: list[tuple[str, dict[str, Any]]] = []
    unnudged: list[str] = []
    for gid, sid, text in nudges:      # a reminder that raised is taken back (its `reminded` mark goes), so the next tick sends it again
        try:
            _telling.tell_woken(gid, sid, text, tag="answer")
        except Exception as e:  # noqa: BLE001
            unnudged.append(gid)
            if failed is None:
                failed = e
            else:
                print(f"answer: {gid} mover not reminded: {e.__class__.__name__}: {e}", file=sys.stderr, flush=True)
    for gid, sid, text, rec in tells:       # each send is tried, whatever the one before it did; a record whose send raised goes back, so the next tick sends it again (one that was sent is not put back: nothing is sent twice)
        try:
            _telling.tell_woken(gid, sid, text, tag="answer")
        except Exception as e:  # noqa: BLE001
            unsent.append((gid, rec))
            out.remove(gid)
            if failed is None:
                failed = e
            else:
                print(f"answer: {gid} unacted, its keeper not told: {e.__class__.__name__}: {e}", file=sys.stderr, flush=True)
    if unsent or unnudged:
        with _answers()._ANSWER_LOCK:       # the pending answers alone (the item lock is not held): the records come back unless an answer was recorded for the item meanwhile
            st = _answers()._answers_load()
            for gid, rec in unsent:
                st.setdefault(gid, rec)
            for gid in unnudged:
                if gid in st:
                    st[gid] = {k: v for k, v in st[gid].items() if k != "reminded"}
            _answers()._answers_save(st)
    for gid in out:
        print(f"answer: {gid} unacted after {_answers()._ANSWER_ESCALATE_S / 60:g} min, its keeper told", file=sys.stderr, flush=True)
    if failed is not None:
        raise failed
    return out
