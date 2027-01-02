"""get.py: the `get` tool: one item, or the items of a project, with what the server shows about them, and the item as get and the brief show it (`_fmt`), the lines under next that name other items
(`_next_names_lines`) and a notice's ruling (`_notice_asked`, `_notice_report`: get with a notice id)."""
from __future__ import annotations

import datetime as dt
import re
import sys
import time
from typing import Any
from urllib.parse import quote

from fastmcp.exceptions import ToolError

from stackshot.anchors import anchor_scope as _ascope
from stackshot.anchors import anchors as _anc
from stackshot.core import members as _members
from stackshot.core import passmemo as _passmemo
from stackshot.core import instance as _inst
from stackshot.github import ghsync as _gh
from stackshot.model import brief_text as _brief_text
from stackshot.model import draft as _draft
from stackshot.model import item_project as _ip
from stackshot.model import member_gates as _mgates
from stackshot.model import draft_head as _draft_head
from stackshot.model import consent as _consent
from stackshot.model import canvas_field as _cfield
from stackshot.model import ref_links as _ref_links
from stackshot.model import model as _model
from stackshot.model import said as _said
from stackshot.model import states as _states
from stackshot.model import step_proof as _sp
from stackshot.model import steps as _steps
from stackshot.model import timeline as _timeline
from stackshot.model import work as _work
from stackshot.model.bullet_text import _clip_line
from stackshot.model.ids import _GID, _norm_id
from stackshot.model.needs import _after_of, _needs_of, _observers_of, _tell_him_of
from stackshot.fleet import sessions_registry as _sr
from stackshot.router import router as _router
from stackshot.router import router_live as _router_live
from stackshot.router import routing as _routing
from stackshot.service import checks as _checks
from stackshot.service import contacts as _contacts
from stackshot.service import handoff as _handoff
from stackshot.service import item_read as _item_read
from stackshot.service import item_times as _item_times
from stackshot.service import memo_files as _memo
from stackshot.service import mover_steps as _mover_steps
from stackshot.service import pr_link as _pr_link
from stackshot.service import proofs as _proofs
from stackshot.service import store as _svcstore
from stackshot.service.store import _load, _path
from stackshot.waits import stall as _stall
from stackshot.waits import waiting as _wt
from stackshot.web import render as _rmod
from stackshot.web.answers import _answer_words
from stackshot.web.auth import oauth as _oauth
from stackshot.web.page_debts import _shown_needs, _shown_ref
from stackshot.web.tools import notes as _notes
from stackshot.web.tools import text as _wttext
from stackshot.web.tools.text import _lead, load_text, _READS
from stackshot.core.text import one_line
from stackshot.model.item import is_completed, is_open, meta_of
from stackshot.model.answer_code import AnswerKind

_T = load_text("get")


_NEXT_NAMES_MAX = 8      # how many items next names get a line in get (the first ones, in the order next names them)


_BOARD_REF_RX = _gh.NamedRx(r"(?<![\w#/&-])<B>#([1-9]\d*)(?!\d)", re.I)      # <board name>#N or <this board's name>#N


_EARLIER = " (the earlier question's)"      # after the number: the canvas was written for a question the item no longer asks

def _next_names_lines(item: dict[str, Any]) -> list[str]:
    """(a closed item must not be reported as waiting): the lines get shows under next, one per
    <board name>#N that next names, in the order it names them, with that item's live state: `<board name>#N: closed Tue Feb 3rd 2099 14:10 (done)`, `<board name>#N: open, mover my-engineer`, `<board name>#N: open,
    waiting after <board name>#N`, `<board name>#N: not found`. The item itself is left out. A reading that fails gives no line, never a failed get."""
    m = meta_of(item)
    me = _gh.resolve(str(item.get("gid") or item.get("id") or ""))
    seen: list[str] = []
    for n in _BOARD_REF_RX.findall(str(m.get("next") or "")):
        try:
            g = _norm_id(f"board#{n}")
        except ToolError:
            continue
        if g != me and g not in seen:
            seen.append(g)
    lines = []
    for g in seen[:_NEXT_NAMES_MAX]:
        try:
            it = _svcstore._load(g); it["gid"] = g
        except ToolError:
            lines.append(f"- {_gh.shown(g)}: not found")
            continue
        except Exception:  # noqa: BLE001
            continue
        cm = meta_of(it)
        if is_completed(it):
            at = float(it.get("state_updated") or it.get("updated") or 0)
            sup = str(cm.get("superseded_by") or "")
            lines.append(f"- {_gh.shown(g)}: closed" + (f" {_rmod.when_words(dt.datetime.fromtimestamp(at, _wttext.ZONE))}" if at else "")
                         + f" ({_rmod.outcome_word(cm.get('outcome') or 'done')}{' by ' + _gh.shown(sup) if sup else ''})")
            continue
        try:
            mod = _model.view(it, _item_read._model_of(it), after_open=lambda i_: _item_read._after_open(meta_of(i_)))      # the same view as the home page, so a long-doing item reads as waiting here too
            who = lambda w: _sr._session_label(w) if w and not _members.is_member(w) else (w or "no one")
            if mod.state == _model.WAITING:
                left = _item_read._after_open(cm)
                lines.append(f"- {_gh.shown(g)}: open, waiting" + (f" after {', '.join(_gh.shown(x) for x in left)}" if left else ""))
            else:
                lines.append(f"- {_gh.shown(g)}: open, mover {who(mod.mover)}")
        except Exception:  # noqa: BLE001
            lines.append(f"- {_gh.shown(g)}: open")
    if len(seen) > _NEXT_NAMES_MAX:
        lines.append(f"- … and {len(seen) - _NEXT_NAMES_MAX} more")
    return ["named in next:", *lines] if lines else []


STALL_DAYS, STALL_MAX = 7, 3


def stall_lines(m: dict[str, Any], now: float) -> list[str]:
    """The `stall:` lines of an item read: the entries of the last STALL_DAYS days, at most the last STALL_MAX, oldest first, and one line counting the older ones left out. Only the text a session reads is cut; the stored log and the item page are not."""
    log = _stall.log_of(m)
    recent = [x for x in log if float(x.get("at") or 0) >= now - STALL_DAYS * 86400][-STALL_MAX:]
    out = [f"stall: {_rmod.when_words(dt.datetime.fromtimestamp(float(x.get('at') or 0), _wttext.ZONE))} {x.get('text') or ''}" for x in recent]
    if len(log) > len(recent):
        hidden = len(log) - len(recent)
        out.insert(0, f"{hidden} earlier stall line{'' if hidden == 1 else 's'} hidden")
    return out


def _entries(item: dict[str, Any], brief: bool = False, reply: bool = False, anchors: bool = True) -> list[str]:
    """What `_fmt` prints, one string per field in its order: a field of several lines (the description, the timeline, the checklist) is one entry. `anchors=False` leaves the anchors unread (an update's reply, which shows none)."""
    m = meta_of(item)
    out = [f"{_gh.shown(item.get('gid') or item['id'])} [{item.get('status')}{' · parked' if _item_read._is_parked(item) else ''}] {_anc.notice_title(item)}"]
    mt = m.get("moved_to")
    if is_completed(item) and isinstance(mt, dict):     # a stub left by a move to another board: the one line and its link lead, the old text stays below
        out.append(str(m.get("reason") or f"moved to {mt.get('board')}#{mt.get('id')} {mt.get('url') or ''}").strip())
    if not brief:                            # step 4b: get leads with the mover (and then); the brief's item lines carry the `model:` line, which names it
        out.extend(_notes._mover_lines(item))
    if item.get("description"):
        out.append(item["description"])
    if m.get("goal"):                        # the end-state in one sentence
        out.append(f"goal: {m['goal']}")
    if is_completed(item) and m.get("outcome"):   # how it ended
        by_server = _model.server_outcome(m)                 # the fields the server wrote in the close's place, each marked so (a default whose words already say so is not marked twice)
        mark = lambda f: f" {_model.SERVER_SET}" if f in by_server and _model.SERVER_SET not in str(m.get(f) or "") else ""
        out.append(f"outcome: {_rmod.outcome_word(m['outcome'])}" + (f" by {m['superseded_by']}" if m.get("superseded_by") else "") + mark("outcome"))
        if m.get("reason"):
            out.append(f"reason: {m['reason']}" + mark("reason"))
        if m.get("outcome_text") and not brief:    # how it ended, in bullets: the description above stays what the item was about (the brief leaves it out, like the description's length)
            out.append(f"outcome text:{mark('outcome_text')}\n{m['outcome_text']}")
    b_ = _brief_text.kept(item)              # the item's own brief (not this brief mode): the text its mover wrote for deciding, as stored; the brief mode, which loads into every session, only says it is there
    if b_:
        out.append(f"brief: {len(b_.splitlines())} lines, {len(b_)} characters (get shows it)" if brief else "brief:\n" + b_)
    if not brief and (tl_ := _timeline.entries(m)):      # what happened, as its writers said it (happened=), oldest first
        out.append("timeline:\n" + "\n".join(f"- {_rmod.when_words(dt.datetime.fromtimestamp(e['at'], _wttext.ZONE))} {e['by']}: {e['text']}" for e in tl_))
    if c_ := _consent.of(m):                 # the member's consent for a personal source this item waits on: its state and what may cross, never any content (it stays after a stop or a close)
        out.append(_consent.line(c_))
    if is_open(item):         # where it stands: the stored state with the fields it carries; an item that stores none shows no state line (the model line below says alive or waiting)
        out.extend(w for w in [_states.words(item, lambda i_: _item_read._after_open(meta_of(i_)))] if w)
        out.extend(f"{k}: {v}" for k, v in _states.carry_of(item).items())
        ls_ = _ref_links.of(item.get("metadata"))    # the reference links the card shows beside the ask, label: url, one per line
        if ls_:
            out.append("links:\n" + "\n".join(f"{x['label']}: {x['url']}" for x in ls_))
        if (cv_ := _cfield.of(item.get("metadata"))):      # the item's canvas, kept after the answer and the close: its number as stored (the board writes the line in the reader's language)
            out.append(f"canvas: {cv_}" + _EARLIER * bool(_cfield.past(item.get("metadata"))))
        dh_ = _draft_head.of(item.get("metadata")) if _draft.of(item) else {}    # the draft's header facts, shown above its box and never copied, one per line
        if dh_:
            rows_ = [f"{k}: {', '.join(dh_[k]) if isinstance(dh_[k], list) else dh_[k]}" for k in (*_draft_head.LINES, "attachments") if dh_.get(k)]
            out.append("draft head:\n" + "\n".join(rows_ + (["the text is in the Gmail draft linked above: the page draws no box for it"] if _draft_head.box_hidden(item.get("metadata"), ls_) else [])))
        d_ = _draft.kept(item)                       # the verbatim text the owner pastes elsewhere, as stored (many lines); the brief, which loads into every session, only says it is there
        if d_:
            size_ = f"{len(d_.splitlines())} lines, {len(d_)} characters"
            if not _draft.retired(item):
                out.append(f"draft: {size_} (get shows it)" if brief else "draft:\n" + d_)
            elif _draft.to_send(item):               # he answered on it: no page offers it, the session that sends it still reads it here
                out.append(f"draft: kept for sending, {size_} (get shows it)" if brief else "draft: kept for sending (he answered on it and its step is closed, so no page offers it for copying):\n" + d_)
            else:
                out.append(f"draft: retired, its step is closed ({size_} stored, offered nowhere; pass draft= to show a text)")
        out.extend(_mover_steps._state_check_notes(item))            # next names the owner under an agent's state; next may be stale (the owner-step and stale-next checks)
    elif (cv_ := _cfield.of(m)):             # a closed item keeps its canvas
        out.append(f"canvas: {cv_}" + _EARLIER * bool(_cfield.past(m)))
    out.extend(_notes._model_lines(item, brief))                   # dead, alive or waiting, with the mover and the wait
    if not brief:
        out.extend(_handoff.handoff_lines(item))                    # step 2: handed to X, not yet taken | taken | returned
    if not brief and is_open(item) and (_prn := _pr_link.name_of(str(item.get("gid") or ""))):      # the name a public repository's pull request may carry: the server anchors that pull request to this item
        out.append(f"pr ref: {_prn} (a public pull request cannot name this item: put the ref on a line of its own in the PR body or end the head branch with it, and the server anchors the PR to this item)")
    for k in ("project", "needs", "ask", "priority", "due", "wake", "until"):       # the creator is no line here (the History says "created by"); the mover leads the model line
        if k == "needs":                     # the list
            needs = _needs_of(m)
            if needs:
                out.append("needs: " + ", ".join(_shown_needs(needs)))
            continue
        if k == "ask":                       # the ask only while it waits on his decision, as the options below
            if _rmod.open_ask(item):
                out.append(f"ask: {_rmod.open_ask(item)}")
        elif k == "project":
            if m.get(k):
                out.append(f"project: {_ip.line_of(m)}")      # the top-level project, with the page the item is filed on after it when that is a sub-page (item_project.line_of)
        elif m.get(k):
            out.append(f"{k}: {m[k]}" + (f" {_model.SERVER_SET}" if k == "until" and _model.server_end(m) else ""))      # a backstop day the server stored is marked as such
        if k == "ask" and _rmod.open_options(item):   # under the ask, one line each; only while it waits on his decision
            out.append("options:\n" + "\n".join("- " + ln for ln in _rmod.option_lines(item)))
    if not brief and _contacts._contact_label(item):   # the front agent the person talks to about the item (the brief, which loads into every session, leaves it out)
        out.append(f"contact: {_contacts._contact_label(item)}")
    if _item_read._is_parked(item) and _rmod.hold_set_of(item):   # who set the hold, and when
        hs = _rmod.hold_set_of(item)
        out.append(f"parked: set by {_rmod.hold_by(item) or 'unknown'}"
                   + (f" {_rmod.when_words(dt.datetime.fromtimestamp(_rmod.hold_at(item), _wttext.ZONE))}" if _rmod.hold_at(item) else ""))
    if is_open(item) and _wt.basis_of(m):   # a wake past the cap that stands on a real-world date, and who said so
        wb = m["wait_basis"]
        out.append(f"wait basis: {_wt.basis_of(m)} (lifts the {_wt.cap_days():g}-day cap for the wake {_wt.wake_value(m)} only; set by {wb.get('by') or 'unknown'}"
                   + (f" {_rmod.when_words(dt.datetime.fromtimestamp(float(wb['at']), _wttext.ZONE))}" if isinstance(wb.get("at"), (int, float)) else "") + ")")
    if is_open(item) and _wt.reason_of(m) and _wt.stored_until(m) and _wt.kind_of(m) in ("", "time"):   # the reason a wait on a date alone was accepted with
        out.append(f"wait reason: {_clip_line(_wt.reason_of(m), 300)} (for the wait until {_wt.wake_value(m)})")
    if is_open(item) and _wt.words_of(m):   # his words behind the wake, quoted, and where they came from
        ww = _wt.words_of(m)
        head = "words behind the wake" if _mgates.many() else f"{_model.item_person(m).name}'s words behind the wake"      # several members: the source names whose they are
        out.append(f"{head} {_wt.wake_value(m)}: “{_clip_line(ww['quote'], 300)}”" + (f" ({ww['source']})" if ww["source"] else ""))
    if _after_of(m):                         # what must close first, each with its state
        states = []
        for g in _after_of(m):
            try:
                states.append(f"{g} ({_svcstore._load(g).get('status')})")
            except ToolError:
                states.append(f"{g} (missing)")
        out.append("after: " + ", ".join(states) + ("" if _item_read._after_open(m) else " — all closed" if is_open(item) else ""))
    if _observers_of(m):
        out.append("observers: " + ", ".join(_shown_ref(x) for x in _observers_of(m)))
    if _tell_him_of(m):
        out.append("tell_him: " + ", ".join(_shown_ref(x) for x in _tell_him_of(m)))
    if not is_completed(item) and _work.lines_of(m):   # what is in motion on it, one line (the item page shows each on its step)
        out.append("step status: " + _work.words(m))
    for e in _said.entries_of(m):            # the trailers: his words on the item, each with where it was checked; an acted entry is a pasted result that proves a step, not his words
        sess_ = _sr._session_label(e["session"]) or "unknown session"
        when_ = f" · {_rmod.when_words(dt.datetime.fromtimestamp(e['ts'], _wttext.ZONE))}" if e["ts"] else ""
        if e["kind"] == _said.ACTED:
            out.append(f"{e['tag']}: pasted in {sess_}{when_} · " + ("checked against the transcript" if e["checked"] else "unchecked") + f" (proof of a step, not his words) · “{_clip_line(e['quote'], 200)}”")
            continue
        out.append(f"{e['tag']}: {_model.item_person(m).name} · {sess_}{when_}" + (" · checked" + (f" (vouched by sala as a message of {e['relay']}'s transcript)" if e["relay"] else "") if e["checked"] else " · unchecked")
                   + f" · “{_clip_line(e['quote'], 200)}”")
    ans = _rmod.answers_of(item)
    if ans:                                  # phase 3: his answers from the board, the last three, oldest first; with several members each line names who recorded it and the heading claims nobody's
        shared = _mgates.many()
        by = lambda a: f"{_members.recorded_by(a)}, " if shared else ""
        step_note = "note on their step" if shared else "note on his step"
        out.append(("answers on the board" if shared else f"{_model.item_person(m).name}'s answers on the board") + (f" (last 3 of {len(ans)})" if len(ans) > 3 else "") + ":\n" + "\n".join(
            f"- {_rmod.when_words(dt.datetime.fromtimestamp(float(a.get('ts') or 0), _wttext.ZONE))} {by(a)}{'comment' if a.get('kind') == AnswerKind.COMMENT else step_note if a.get('kind') == AnswerKind.STEPREPLY else 'answer'}: "
            + _answer_words(a, 1200) + (f" [chosen option: {a['choice']}: {a['choice_line']}]" if a.get("choice") and a.get("choice_line") else "") for a in ans[-3:]))
    if _memo.listing(item):                  # the files he sent with a note: where a machine fetches each (the client route, with its token)
        base = _gh.board_base(_inst.BOARD_URL)
        out.append("files:\n" + "\n".join(f"- {f['name']} ({_memo.size_words(int(f.get('size') or 0))}) {base}/client/items/{_gh.href_id(str(item.get('gid') or item.get('id')))}/files/{f['id']}/{quote(str(f['name']), safe='')}" for f in _memo.listing(item)))
    idle = m.get("idle") if isinstance(m.get("idle"), dict) else {}
    if idle.get("poked"):                    # what the idle pass did; the audit skips an item it poked after its last confirm. The idle pass only ever asked the fleet's builder (no code writes `recovery` now; the line reads the record it left), so this line keeps that wording: the hand-off and stall ladders, which can ask a front-only project's front agent, write their own lines ("handoff:", "stall:")
        w = lambda k: _rmod.when_words(dt.datetime.fromtimestamp(float(idle[k]), _wttext.ZONE))
        out.append(f"idle: poked {_shown_ref(str(idle.get('to') or '')) or '?'} {w('poked')}" + (f", the fleet's builder was asked to recover it {w('recovery')}" if idle.get("recovery") else ""))
    from stackshot.audit import hourly_log as _hlog
    for x in _hlog.log_of(m)[-1:]:           # the newest hourly audit line (audit/hourly.py), with its own prefix: it is no step of the stall pass
        out.append(f"audit: {_rmod.when_words(dt.datetime.fromtimestamp(float(x.get('at') or 0), _wttext.ZONE))} {x.get('text') or ''}")
    out.extend(stall_lines(m, time.time()))  # what the stall pass did (its mover's pane had no turn running): the last 7 days, at most three, oldest first
    if _rmod.waits_recycle(item):            # waits for a pane recycle, since when
        at = m.get("recycle_at")
        out.append("recycle: waits for a pane recycle" + (f" (since {_rmod.when_words(dt.datetime.fromtimestamp(float(at), _wttext.ZONE))})" if isinstance(at, (int, float)) else ""))
    gid = str(item.get("gid") or "")
    if is_open(item) and m.get("check"):   # the done check: what closes it, and what the last pass found
        out.append("check: " + _checks.check_shown(str(m["check"])) + _checks.check_words(gid, item))
    if is_open(item) and isinstance(m.get("step_proof"), dict) and m["step_proof"]:   # a step that names the event which ticks it (step_proof)
        told_ = {str(x) for x in (m.get(_proofs.RELEASED_TOLD) or [])}
        sp_, dead_ = [], False
        for s_ in _drawn_steps(m, keeper=str(m.get("owner") or "")):
            i = s_["n"]
            if s_["status"] == _steps.OPEN and _steps.key(s_["text"]) in m["step_proof"]:
                pv = m["step_proof"][_steps.key(s_["text"])]
                isdead = f"dead {_sp.read_stored(pv)[1]}" in told_
                dead_ = dead_ or isdead
                sp_.append(f"{i}. {_steps.quoted(s_['text'])[:70]} ← {pv}" + (" (dead: that pull request was closed without being merged; reword or drop the step)" if isdead else ""))
        if sp_:
            out.append("step proof: " + "; ".join(sp_) + ("" if dead_ and all("(dead:" in x for x in sp_) else " (the server ticks the step when it happens)"))
    if is_open(item) and _GID.match(gid):   # a wait that can no longer end
        fail = _wt.failed_of(m)
        if fail:
            out.append(f"wait failed: {fail.get('what') or 'a wait'}: {fail.get('why') or 'it can no longer end'} ({_rmod.when_words(dt.datetime.fromtimestamp(float(fail['at']), _wttext.ZONE))})")
    if is_open(item) and isinstance(m.get("undelivered"), list) and m["undelivered"]:   # a notice that was not delivered (a log line nobody read)
        out.append("undelivered notices:\n" + "\n".join(
            f"- {_rmod.when_words(dt.datetime.fromtimestamp(float(u.get('at') or 0), _wttext.ZONE))} ({u.get('tag') or 'notice'}) to {u.get('to') or '?'}: {u.get('why') or 'not delivered'}"
            for u in m["undelivered"] if isinstance(u, dict)))
    seen = _rmod.confirmed_at(item, _path(gid) if _GID.match(gid) else None)
    if seen:                                 # when the item was last confirmed true, and whether that is stale for its lane
        fresh, age = _rmod.freshness(item, time.time())
        out.append(f"confirmed: {_rmod.when_words(dt.datetime.fromtimestamp(seen, _wttext.ZONE))} ({'stale ' + _rmod.age_words(age) if fresh == 'stale' else fresh})")
    if m.get("next"):
        out.append("next:\n" + _steps.shown(m["next"]))
        if is_open(item) and not brief:
            out.extend(["\n".join(named)] if (named := _next_names_lines(item)) else [])      # the live state of each item next names, so nobody relays a stale status
    try:                                     # the whole checklist with its positions (done=[…], dropped=[…] and reword={n: …} take them); the brief, which loads into every session, only once a step is done or dropped
        cl = _drawn_steps(m, closed=is_completed(item))
        if cl and (not brief or any(x["status"] != _steps.OPEN for x in cl)):
            def _cl_line(i: int, x: dict[str, Any]) -> str:
                who = f" · {_shown_ref(str(x['by']))}" if x.get("by") else ""
                when = f" · {_rmod.when_words(dt.datetime.fromtimestamp(float(x['at']), _wttext.ZONE))}" if x.get("at") else ""
                return f"{i}. [{x['status']}{who}{when}] {_clip_line(_steps.quoted(x['text']), 110)}"
            out.append("checklist:\n" + "\n".join(_cl_line(x["n"], x) for x in cl))
    except Exception:  # noqa: BLE001  — a reading that fails never fails the get
        pass
    if not anchors:
        return out
    try:                                     # the anchors that count for this item: those scoped to it on any project's page (a page other than the item's own project is named) + its project's project-wide ones
        project = str(m.get("project") or "")
        pa = _ascope.anchor_scope(_anc.load(), str(item.get("gid") or item.get("id")), project, wide=True)
        rows = [e for e in pa if e.get("scoped") or not reply]      # a write reply: the item's own; the page's project-wide ones, the same on every write and hundreds on a big page, only counted
        words = [f"{e['url']} [{'items: ' + ', '.join(e['items']) if e.get('scoped') else 'project-wide'}"
                 + (f"; held by {', '.join(x for x in e['pages'] if x != project)}" if any(x != project for x in e["pages"]) else "") + "]" for e in rows]
        if len(rows) < len(pa):
            words.append(f'{len(pa) - len(rows)} project-wide not listed (anchors(project="{project}") lists them)')
        if words:
            out.append("anchors (any project): " + " · ".join(words))
    except Exception:
        pass
    return out


def _fmt(item: dict[str, Any], brief: bool = False, reply: bool = False) -> str:
    return "\n".join(_entries(item, brief, reply))


def fmt_reply(item: dict[str, Any]) -> str:
    """`_fmt` as a create, complete or confirm reply carries it: the project-wide anchors of the item's page are counted, not listed (get lists them). An update's reply is `fmt_change`."""
    return _fmt(item, reply=True)


# The lines an update's reply always carries, changed or not: who moves the item, what it waits for and what it asks, so a session goes on without reading the item again, and the facts a server pass or another item changes between two writes
# (a wait that failed or that nobody watches, a met check, a dead step proof, the items next names), which no comparison of this write would show. The page rule's hook reads `project:` (`projects/pages.py` `reply_project`).
_CHANGE_ALWAYS = frozenset({"project", "mover", "then", "state", "model", "model conflict", "needs", "ask", "wake", "until", "after", "recycle", "matches", "check", "step proof", "named in next", "wait failed", "undelivered notices"})
# Never in it: the same on every write, or said by the steps below (`_change_steps`).
_CHANGE_NEVER = frozenset({"next", "checklist", "confirmed", "pr ref"})
_FIELD_LABEL = re.compile(r"[a-z][a-z _]{1,24}")      # the label of a field's line, as in `wait reason: …` (a heading in the owner's name is no such label)
_ANSWERS_HEAD = re.compile(r"(?:.*'s )?answers on the board(?: \(last 3 of \d+\))?:")
CHANGE_END = "(the lines this write left as they were are not shown: get shows the whole item)"


def _size_line(head: str, text: str) -> str:
    return f"{head}: {len(text.splitlines())} lines, {len(text)} characters (get shows it)"


def _change_steps(item: dict[str, Any], was: dict[str, Any]) -> str:
    """The checklist of an update's reply: every open step in full under its stored number (what done=[…], dropped=[…] and reword={n: …} take), then each finished step this write changed, clipped; "" with none of either."""
    before = {x["n"]: (x["status"], x["text"]) for x in _drawn_steps(meta_of(was))}
    opened, changed = [], []
    for x in _drawn_steps(meta_of(item)):
        if x["status"] == _steps.OPEN:
            opened.append(f"{x['n']}. [open] {_steps.shown(x['text'])}")
        elif before.get(x["n"]) != (x["status"], x["text"]):
            changed.append(f"{x['n']}. [{x['status']}] {_clip_line(_steps.quoted(x['text']), 110)}")
    return "checklist:\n" + "\n".join(opened + changed) if opened or changed else ""


def _change_line(entry: str, seen_lines: set[str]) -> str:
    """One entry of `_entries` the write changed, as an update's reply carries it: of a block that only grows (the timeline, the owner's answers) the new lines, of a long text the caller sent (the brief, the draft) its size,
    any other entry as it is; "" when nothing of it is new."""
    first, _, rest = entry.partition("\n")
    if rest and first.partition(":")[0] in ("brief", "draft"):
        return _size_line(first.rstrip(":"), rest)
    if rest and (first == "timeline:" or _ANSWERS_HEAD.fullmatch(first)):
        new = [ln for ln in rest.split("\n") if ln not in seen_lines]
        return "\n".join([first, *new]) if new else ""
    return entry


def fmt_change(item: dict[str, Any], was: dict[str, Any]) -> str:
    """The item as an update's reply carries it: its first line, its project, the other lines of _CHANGE_ALWAYS, each other line the write changed (found by comparing what `_entries` prints of the item before, `was`, and after the write),
    the labels of the lines it no longer prints, and the steps. The whole item, as `fmt_reply` prints it, when the write closed or reopened it, and when the comparison fails: the write is saved by then, so a fault here never fails it."""
    if not (is_open(item) and is_open(was)):
        return fmt_reply(item)
    try:
        after, before = _entries(item, anchors=False), _entries({**was, "gid": item.get("gid")}, anchors=False)
        for entries, it in ((after, item), (before, was)):
            if it.get("description") in entries:
                entries.remove(it["description"])      # compared apart, below: its first line may read as a field's label
        seen, seen_lines = set(before), {ln for e in before for ln in e.split("\n")}
        notes = set(_mover_steps._state_check_notes(item))      # what is wrong with the item as it stands: said until it is put right
        label = lambda e: e.partition("\n")[0].partition(":")[0]
        out = [after[0]] + [e for e in after[1:] if label(e) == "project"]      # the project before any text a caller wrote: the hook takes the first `project:` of the reply
        if item.get("description") and item["description"] != was.get("description"):
            out.append(_size_line("description", item["description"]))
        for e in after[1:]:
            if label(e) == "project":
                continue
            if e in notes or label(e) in _CHANGE_ALWAYS:
                out.append(e)
            elif e not in seen and label(e) not in _CHANGE_NEVER and (line := _change_line(e, seen_lines)):
                out.append(line)
        kept = {label(e) for e in after} | _CHANGE_NEVER | {"note"}
        gone = [x for x in dict.fromkeys(label(e) for e in before[1:] if ":" in e.partition("\n")[0]) if x not in kept and _FIELD_LABEL.fullmatch(x)]
        if gone:      # not "removed": an ask its need was taken from stays stored and is only not printed
            out.append("no longer shown: " + ", ".join(gone))
        if steps := _change_steps(item, was):
            out.append(steps)
        return "\n".join([*out, CHANGE_END])
    except Exception as err:  # noqa: BLE001
        print(f"update reply: {item.get('gid') or item.get('id')} shown whole: {err.__class__.__name__}: {err}", file=sys.stderr, flush=True)
        return fmt_reply(item)


def _drawn_steps(m: dict[str, Any], closed: bool = False, keeper: str = "") -> list[dict[str, Any]]:
    """The checklist in the order the item page draws it (finished steps first, then the open ones in the order of their lines in next), each step with `n`, its stored number: the one done=[…] / dropped=[…] take. Numbers never move for the order."""
    rows, at = _steps.view_rows(m, closed=closed, keeper=keeper)
    return _steps.drawn_order([{**x, "n": i} for i, x in enumerate(rows, 1)], None, at)


def _when(t: float) -> str:
    return _rmod.when_words(dt.datetime.fromtimestamp(t, _wttext.ZONE))


def times_line(gid: str, tm: _item_times.Times | None = None) -> str:
    """`times: created <t> · completed <t> · last progress <t> · confirmed <t>` from the item's History (service/item_times.py), "" when none can be read. A time shows only when known; `completed` only for a closed item, `confirmed` only when a confirm is newer than the last progress."""
    tm = tm or _item_times.kept(gid)
    parts = [f"{w} {_when(t)}" for w, t in (("created", tm.created), ("completed", tm.completed), ("last progress", tm.progress)) if t]
    if tm.confirmed and tm.confirmed > (tm.progress or 0):      # a confirm is not progress, but a live item reads stalled without its time
        parts.append(f"confirmed {_when(tm.confirmed)}")
    return "times: " + " · ".join(parts) if parts else ""


@_passmemo.scope()      # each contact and role lookup of the reply asks for the board roster: built once for the item
def fmt_timed(item: dict[str, Any], brief: bool = False) -> str:
    """`_fmt` with the `times:` line right under the item's first line."""
    text = _fmt(item, brief=brief)
    line = times_line(str(item.get("gid") or "")) if _GID.match(str(item.get("gid") or "")) else ""
    if not line:
        return text
    head, sep, rest = text.partition("\n")
    return head + "\n" + line + (sep + rest if sep else "")


# ----------------------------------------------------------------------------- a notice's ruling (get with a notice id)
_RULING_SAYS = {"merged": "merged into a digest (nobody is told at once)", "archived": "archived (kept in the daily digest record or for the page pass; nobody is told at once)",
                "held": "held for an agent's next turn (nobody is told at once)",
                "dropped": "dropped (nobody needed it)"}


_REPEAT_OF = re.compile(r"\brepeat of (?:notice )?([0-9a-f]{6}(?:[0-9a-f]{6})?)\b")


def _notice_asked(item_id: str) -> str:
    """The notice id get was asked for, "" when item_id names an item. A notice id is twelve hex characters (routing.record's token_hex(6); six on an older notice), with
    "notice " before it or not; bare, it is an item id first when the store holds an item of that name (a12345 reads as both)."""
    m = re.fullmatch(r"(notice[\s:#]*)?([0-9a-f]{6}(?:[0-9a-f]{6})?)", str(item_id).strip().lower())
    if not m:
        return ""
    if not m.group(1):
        try:
            if _path(_norm_id(m.group(2))).exists():
                return ""
        except ToolError:
            pass
    return m.group(2)


def _notice_report(nid: str) -> str:
    """What the router did with a notice, from its own records: the routing log (the notice and its latest ruling: routing.lookup, which parses only the
    lines that carry the id) and live.jsonl (router_live.trace: the rule or call that ruled it, the item it went onto, an error while it waits). The
    live log is read first, only because it names the project's file; the ruling shown is the routing log's, so a `route` overrule shows as it stands."""
    tr = _router_live.trace(nid)
    hint = str(((tr.get("ruled") or tr.get("last")) or {}).get("key") or "")
    hit = _routing.lookup(nid, hint)
    if hit is None:
        raise ToolError(f"no notice {nid} in the routing log — a notice id is the twelve hex characters a message to a project returns (\"notice a1b2c3d4e5f6\"; six on an older notice); an item id reads <board name>#<n>"
                        + (f" (and the store holds no item {nid})" if _GID.match(nid) else ""))
    key, n = hit
    when = lambda t: _rmod.when_words(dt.datetime.fromtimestamp(float(t), _wttext.ZONE))
    text = one_line(n.get("text"))
    text = text if len(text) <= 120 else text[:119].rstrip() + "…"
    out = [f"notice {nid}: {n.get('label') or n.get('kind') or 'a notice'}", f"project: {key}", f"sender: {n.get('who') or 'unknown'}",
           f"sent: {when(n.get('ts') or 0)}", f"text: {text}"]
    ruling = str(n.get("ruling") or "")
    if ruling:
        by, target = str(n.get("ruled_by") or ""), str(n.get("ruled_to") or "")
        out.append("ruling: " + (f"passed to {target or 'nobody named'}" if ruling == "passed" else _RULING_SAYS.get(ruling, ruling)))
        if n.get("reason"):
            out.append(f"reason: {n['reason']}")
        rep = _REPEAT_OF.search(str(n.get("reason") or ""))
        if rep:
            out.append(f"repeat of: notice {rep.group(1)}")
        live = tr.get("ruled") if by == _router_live.BY and (tr.get("ruled") or {}).get("ruling") == ruling else None
        if live:
            how = {"code": "code", "call": "the router's call", "fallback": "fallback"}.get(str(live.get("source") or ""), str(live.get("source") or "the router"))
            out.append("rule: " + (f"{live['rule']} ({how})" if live.get("rule") else how))
            out.append(f"item: {_gh.shown(str(live['item'])) if live.get('item') else 'none'}")
        elif by == _routing.AUTO_RULER:
            out.append("rule: ruled at once when it was logged, nothing delivered (code)")
        elif by and by != _router_live.BY:
            out.append("rule: overruled by hand with the route tool")
        if by:
            out.append(f"ruled by: {by}")
        if n.get("ruled_at"):
            out.append(f"ruled: {when(n['ruled_at'])}")
        return "\n".join(out)
    now, tick = time.time(), _router_live.tick_s()
    if tr.get("stuck"):
        out += ["ruling: none, stuck", f"reason: {str(tr['stuck'].get('reason') or 'the router could not write its ruling')[:200]}"]
    elif n.get("live") and n.get("pilot"):
        due = float(n.get("ts") or 0) + tick
        late = now > due + _router.timeout_s()
        out += ["ruling: none yet, still held for the router",
                f"expected: by {when(due)} (the router takes up held notices every {int(tick)} s; a judgment call can add up to {int(_router.timeout_s())} s)"
                + (" — it is late: a failed judgment is tried again at the router's next tick" if late else "")]
        last = tr.get("last") or {}
        if last.get("status") == "error" and last.get("error"):
            out.append(f"last try: {str(last['error'])[:200]}")
    elif n.get("pilot"):
        out.append("ruling: none yet, waiting for a ruling (the route tool rules it)")
    else:
        out.append("ruling: none, recorded as a count only (no ruling is owed)")
    return "\n".join(out)


# What an agent does when the stall pass takes a wrong step; the same path is in stall.py's docstring and docs/stall-and-ladder.md.


def stackshot_get(item_id: str) -> str:
    """Read one item by id as shown (<board name>#N, or the older letter-and-number form for an older item). It shows `needs:` (whose move it is: decision, external and the sessions named), `after:` (the items that must close first, each with its state), and `observers:`. It leads with `mover:` (who moves the item now) and `then:` (who takes it after the answer or the wait); History says who created it. `model:` says alive or waiting, the mover and what it waits on (a time, the close of other items, an anchor, an answer relayed to a person, or a fleet event, shown as `a fleet event (<the event>; backstop <day>)`); on a doing item the board lists as waiting it ends with `· the board lists it as waiting until <time> (<why>)` (stored as doing, but its wake is more than an hour away and every open step is dated for that day or later, or its wake carries a wait_basis and is still ahead; a wake kept as a hand-off's backstop, with no wait_basis, is no wait; a date alone is a wait until it), so it is listed as waiting until then. After `next:` a `named in next:` block gives each <board name>#N the next names with its live state (closed with the time and outcome, open with its mover, waiting, or not found), so a status is never relayed from the words of next. The item model is on docs/design. item_id can also be a notice id (the twelve hex characters a message to a project returns; six on an older notice): it then shows who sent the notice and when, its project, a one-line excerpt, the router's ruling with its reason, rule and item, when it was ruled, or that it is still held and when the router rules it."""
    _oauth._who()
    nid = _notice_asked(item_id)
    if nid:
        return _notice_report(nid)
    gid = _norm_id(item_id, bare=True); it = _load(gid); it["gid"] = gid
    return fmt_timed(it)      # no pages-owed line: settling runs git, and the unsettled ledger can name a paid debt


def register(mcp) -> None:
    """Adds the tool of this module to `mcp`."""
    mcp.tool(name="get", description=_lead(_T.description("get")), annotations=_READS)(stackshot_get)
