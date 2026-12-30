"""update_notes.py: the reply notes an update builds and the small step and hand-off helpers beside them: the retired-input note, the dropped-lines note, the goal-moved note, the answered-since note, the draft note, the missing-draft-box note (create's too), the hand-over line, the contact after a move,
the stale-next mark, the server's reword of its own step, and the helpers that put lines into next or find what a write leaves out.

Every function here reads only its arguments (and the hooks table `update_hooks._hooks()`), never a local of `update_unlocked`; service/update.py imports them back, so `update._retired_note` and the rest keep their names. This module never imports update."""
from __future__ import annotations

import datetime as dt
import json
import re
import sys
import time
from typing import Any

from stackshot.anchors import anchors as _anc
from stackshot.core import call_log as _calls
from stackshot.core import config as _cfg
from stackshot.core import members as _members
from stackshot.fleet import sessions_registry as _sr
from stackshot.fleet.sessions_registry import _session_label
from stackshot.github import ghsync as _gh
from stackshot.model import brief_text as _brief_text
from stackshot.model import draft as _draft
from stackshot.model import draft_boxes as _draft_boxes
from stackshot.model import member_gates as _mgates
from stackshot.model import field_gates as _fg
from stackshot.model import model as _model
from stackshot.model import next_rules as _nr
from stackshot.model import owner_steps as _hs
from stackshot.model import steps as _steps
from stackshot.model.bullet_text import RX_MD_LINK, RX_NAKED_URL, _clip_line, goal_of, goal_words, stated_goal
from stackshot.model.needs import _needs_of, _needs_sessions
from stackshot.service import agents as _agents
from stackshot.service import contacts as _contacts
from stackshot.service import mover_steps as _mover_steps
from stackshot.service import proofs as _proofs
from stackshot.service import telling as _telling
from stackshot.service import writes as _writes
from stackshot.service.save_hooks import hooks as _save_hooks
from stackshot.service.update_hooks import _hooks
from stackshot.waits import handoff as _ho
from stackshot.core.text import one_line
from stackshot.model.item import is_completed, is_open, meta_of
from stackshot.model.answer_code import AnswerKind


RETIRED_NOTE = ("\n(note: expected_by and expected_reason are no longer kept: a doing item carries no expected time and shows how long it has run. "
                "If it waits on a date or a person, park it: update(until=\"YYYY-MM-DD\", wait_kind=\"time\", wait_basis=\"<what the date is, with its date YYYY-MM-DD>\"), or after=[\"<board name>#N\"], "
                "or wait_kind=\"relay\" with wait_event=<who> and until=<the day to chase>. A park of the wait cap's days or less needs his recorded words: there set a bare until with wait_reason.)")


_DROPPED_NOTE_MAX = 5           # the old description lines a dropped-lines note names, then "and N more"


_DROPPED_NOTE_LINE_MAX = 120    # the characters of each old line the note shows


_DROPPED_NOTE_LINK_MAX = 300    # a cut that would fall inside a link runs on to the link's end, up to this many characters; past it the line is cut plainly


def _retired_note(*vals: Any) -> str:
    """The reply note for a write that passes expected_by or expected_reason (accepted and dropped), "" when it passes neither."""
    return RETIRED_NOTE if any(str(v or "").strip() for v in vals) else ""


def _next_names_session(next_text: str, who: str) -> bool:
    """Does a line of next start with `<session>:` for this session (a hand-off line)?"""
    if not who or not str(next_text or "").strip():
        return False
    nm = _anc.names()
    cw = _anc.canonical(who, nm)
    return any(s == who or _anc.canonical(s, nm) == cw for s in _agents._handoffs_in(next_text, _agents._session_roster()))


def _server_step_reworded(item_was: dict[str, Any], reword: Any, step: str) -> tuple[Any, str]:
    """A reword of the line the server keeps from the item's step (metadata.owner_step of an item that stores a step) is the step's new words: → (the reword without that entry, None when nothing is left of it; the step
    to set, the new words with his name off), and the reply says so (call_log.fixed). A call that passes step= too, an item that stores no step (his step then comes from the ask: the reword loop refuses it,
    naming the ask) and a new text that opens with another actor are left as they are. The server then makes the line again from the new step and drops the old one, as every change of the step does."""
    m = meta_of(item_was)
    rec = _hs.recorded(m)
    if step.strip() or not rec or not str(m.get("step") or "").strip() or not is_open(item_was) or not _steps.reword_given(reword):
        return reword, step
    spec = reword
    if isinstance(spec, str):
        try:
            spec = json.loads(spec)
        except ValueError:
            return reword, step
    if not isinstance(spec, dict):
        return reword, step
    cl = _steps.view(m, keeper=str(m.get("owner") or ""))
    for ref, text in spec.items():
        try:
            (i,) = _steps.resolve(cl, [ref], "reword", "reworded")
        except _steps.StepError:
            continue
        if cl[i]["status"] == _steps.OPEN and _hs.same_line(cl[i]["text"], rec) and isinstance(text, str) and text.strip() and (not _steps.opener(text) or _hs.is_named(text)):
            rest = {k: v for k, v in spec.items() if k != ref}
            body = _steps.without_owner(text)
            _calls.fixed("step-reworded", f"the reword of {_model.item_name(item_was.get('metadata'))}'s own step {i + 1} was done as a new step text (the line comes from step=): the step now reads \"{_clip_line(body, 90)}\", and the old line shows as dropped",
                         fields=["reword", "step"])
            return (rest or None), body
    return reword, step


def _with_lines(next_text: str, own_text: str, lines: list[str], have: set[str], fresh: bool) -> str:
    """The text of next with `lines` (each a step) added at its end, the ones that read as a step already there left out (`have`: steps.key of every open step and every line of the text). `next_text` is what the call
    passes; when it passes none, `own_text` stands in for it: the lines of the sender's own that the write would otherwise replace (nextlines.write replaces the sender's lines as a whole). `fresh`: the call wipes or
    removes the sender's lines (clear_next, next="none"), so none stands in. `next_text` as it is when every line is there already."""
    mine = [ln for ln in lines if _steps.key(ln) not in have]
    if not mine:
        return next_text
    base = next_text.rstrip() if next_text.strip() else ("" if fresh else own_text.rstrip())
    return (base + "\n" if base else "") + "\n".join(mine)


def _left_out(dry_meta: dict[str, Any], steps_old: list[dict[str, Any]], done_ix: list[int], drop_ix: list[int], reword_ix: dict[int, str], keeper: str,
              moved: tuple[list[tuple[int, str]], list[str]] | None = None) -> tuple[list[int], bool]:
    """What a write of next (`dry_meta`: the item's metadata with the write put in) does to the open steps, lined up as steps.apply lines them (next_rules.moves): (the positions of the open steps it leaves out with no word on
    them, whether a new line is a leaving step's text with words added: the rewrite N3 refuses). A step this call marks done or dropped or rewords is not left out, and the new words of a reword are not a new line.
    `moved`: those moves as the step ledger has them, by each step's number (step_ledger.Ledger.moved); without it they are read from the words of the lines."""
    if moved is not None:
        leaving, arriving = moved
    else:
        text = _fg._nl_text_without(dry_meta, [steps_old[i]["text"] for i in (*done_ix, *drop_ix)], keeper)
        leaving, arriving = _nr.moves(steps_old, done_ix, drop_ix, text)
    skip = {*drop_ix, *reword_ix}
    worded = {_steps.key(t) for t in reword_ix.values()}
    fresh = [c for c in arriving if _steps.key(c) not in worded]
    return [i for i, _t in leaving if i not in skip], bool(_nr.growths([t for i, t in leaving if i not in skip], fresh))


def _dropped_line_shown(text: str) -> str:
    """One old description line as the dropped-lines note shows it: whole when it is at most _DROPPED_NOTE_LINE_MAX characters, else cut at a word before that limit. A cut never falls inside a
    link or a naked URL (the address is the fact the writer would want back): it runs on to the end of the link, unless that is past _DROPPED_NOTE_LINK_MAX, where the line is cut plainly. A cut
    line ends with an ellipsis."""
    t = one_line(text)
    if len(t) <= _DROPPED_NOTE_LINE_MAX:
        return t
    spans = [m.span() for rx in (RX_MD_LINK, RX_NAKED_URL) for m in rx.finditer(t)]
    lim = _DROPPED_NOTE_LINE_MAX
    cut = next((e for b, e in spans if b < lim < e), 0)      # the limit falls inside a link: run on to its end
    if not cut:
        cut = len(t[:lim].rsplit(" ", 1)[0]) if " " in t[:lim] else lim      # else a word boundary before the limit
        cut = next((e for b, e in spans if b < cut < e), cut)      # …which moves to the end of a link it falls inside
    cut = min(cut, max(_DROPPED_NOTE_LINK_MAX, lim))
    return t if cut >= len(t) else t[:cut].rstrip(" ,;:") + " …"


def _dropped_lines_note(old: Any, new: Any) -> str:
    """The reply line of a write that changed the description and left out lines the old one held: every old line (whitespace trimmed and collapsed, the leading `- ` off, so a line that is only
    re-indented, re-spaced, reordered or moved under another bullet is kept) that no line of the new one matches, at most _DROPPED_NOTE_MAX of them, each cut at _DROPPED_NOTE_LINE_MAX, then
    "and N more". A reworded line is one dropped and one new line: the note shows its old text, so the writer can put a fact back. No refusal and nothing stored differently. "" when no line is dropped."""
    key = lambda ln: one_line(re.sub(r"^-[ \t]+", "", ln.strip()))
    kept = {key(ln) for ln in str(new or "").splitlines()}
    gone: list[str] = []
    for ln in str(old or "").splitlines():
        k = key(ln)
        if k and k not in kept and k not in gone:
            gone.append(k)
    if not gone:
        return ""
    shown = [f'"{_dropped_line_shown(k)}"' for k in gone[:_DROPPED_NOTE_MAX]]
    if len(gone) > _DROPPED_NOTE_MAX:
        shown.append(f"and {len(gone) - _DROPPED_NOTE_MAX} more")
    return (f"\n(note: this write dropped {len(gone)} line{'' if len(gone) == 1 else 's'} of the old description (a reworded line counts as dropped, its new wording as a new line); "
            f"put back any fact you meant to keep: {'; '.join(shown)})")


def _goal_moved_note(item_was: dict[str, Any], item: dict[str, Any], sent: str) -> str:
    """The reply line of a write that changed the words of the item's Goal sentence and left its subject as stored: the title names the work that reaches the `Goal:` bullet's outcome, so the subject is quoted, with what to send when
    that work changed with it. Counted in the call log (call_log.noted). Information only: nothing is refused or stored differently. `sent` is the description as the call passed it: the words must differ both there and as
    stored, so neither the server's split of a long bullet nor a long Goal sent again and split the same way is a change. "" when the stored description opens with no `Goal:` bullet, the one it replaces gave no
    sentence, the words are the same (a re-formatting, a label put right) or the write stored another subject."""
    new, old, said = goal_of(item.get("description")), stated_goal(item_was.get("description")), stated_goal(sent)
    subject = str(item.get("subject") or "")
    if new is None or old is None or said is None or subject != str(item_was.get("subject") or "") or goal_words(old) in (goal_words(new), goal_words(said)):
        return ""
    _calls.noted("goal-moved")
    return f'\n(note: the Goal changed and the subject did not; the stored subject is "{_clip_line(_anc.notice_title(item))}": send subject= if the work it names no longer reaches that Goal)'


def _mark_next_stale(item_was: dict[str, Any], item: dict[str, Any], meta: dict[str, Any], writer: str, naming_added: list[str], next_passed: bool) -> None:
    """A write by a session that is neither the item's mover nor named by its next, which changes needs, state, hold, wake or after and not next, marks next
    as needing a rewrite (metadata.next_stale {by, fields, at}), until a write passes next."""
    h = _hooks()
    if next_passed:
        meta.pop("next_stale", None)
        return
    m0 = meta_of(item_was)
    chg = []
    if sorted(x for x in _needs_of(meta) if x not in naming_added) != sorted(_needs_of(m0)):
        chg.append("needs")
    if m0.get("state") != meta.get("state") and _mover_steps._eff_state(item_was) != _mover_steps._eff_state(item):      # a stored state that moved the state read (a hold or an after link changes the derived one by itself: that is hold, after)
        chg.append("state")
    for k in ("hold", "wake", "after"):
        if (bool(m0.get(k)) if k == "hold" else m0.get(k) or None) != (bool(meta.get(k)) if k == "hold" else meta.get(k) or None):
            chg.append(k)
    if not chg:
        return                                             # nothing it watches changed: no roster or fleet read
    if not writer or h.session_id(writer) in {h.session_id(_telling.holder(item_was)), h.session_id(_telling.holder(item))}:
        return
    if _next_names_session(str(m0.get("next") or ""), writer):
        return
    old = meta.get("next_stale") if isinstance(meta.get("next_stale"), dict) else {}
    meta["next_stale"] = {"by": _session_label(writer) or writer, "fields": list(dict.fromkeys([*(old.get("fields") or []), *chg])), "at": time.time()}


def _handoff_to(was: dict[str, Any], meta: dict[str, Any], next_: str, writer: str) -> list[str]:
    """The sessions an update hands the item to, the gate's trigger: a `<session>: <action>` line of the next this write passes
    (_handoffs_in); never the mover or the writer, and never one the stored next or needs already named (that hand-off was made
    earlier, by a write this rule saw or did not see; a session in needs is asked about the item at each of its turn ends anyway,
    so a write that only names one there is not gated). → their names, [] when the write creates no hand-off."""
    if not str(next_ or "").strip():
        return []
    nm = _anc.names()
    roster = _agents._session_roster()
    skip: set[str] = set()
    for who in (_telling.holder({"status": "open", "metadata": meta}), _telling.holder({"status": "open", "metadata": was}), str(writer or "")):
        if who:
            sid = _anc.canonical(who, nm)
            skip |= {who, sid, str(nm.get(sid) or ""), _session_label(who)}
    skip.discard("")
    now_named = set(_agents._handoffs_in(next_, roster))
    before = set(_needs_sessions(was)) | set(_needs_sessions(meta)) | set(_agents._handoffs_in(str(was.get("next") or ""), roster))
    before |= {_anc.canonical(s, nm) for s in before}
    return [s for s in sorted(now_named) if s not in skip and _anc.canonical(s, nm) not in skip and s not in before and _anc.canonical(s, nm) not in before]


def _contact_after_move(meta: dict[str, Any], new_project: str) -> str:
    """The contact an item has once it is filed under `new_project`: the stored one when it is a front agent of that project (a page rename moves the keys of a project that
    keeps its agents) or the item's creator while that is a front agent of any project, else the new project's -main agent. "" when neither can be named."""
    c = str(meta.get("contact") or "").strip()
    if c and (any(_contacts._contact_same(f, c) for f in _contacts._contact_fronts(new_project)) or (_contacts._contact_same(c, str(meta.get("owner") or "")) and _contacts._contact_alive(c))):
        return c                                  # a front agent there too, or the creator that is a front agent (of any project): the front agent that made the item stays its contact
    main = _agents._contact_main(new_project)
    return _sr._store_ref(main) if main else ""


def _answered_since_note(gid: str, item: dict[str, Any], sender: str) -> str:
    """The reply line for a write by a session whose picture of the item is older than his answer: the latest answer recorded on the item (`metadata.answers`) is newer than the sender's last write to it (`telling.touched_or_unknown`: one
    of the item's revisions since then names the sender as its writer). The server keeps no log of what a session read, so a write is the signal there is: a session that wrote after his answer has seen the item as it stands. The
    write itself is never refused; the line says the item has moved. "" for a write with no session behind it (the server's own, a script's), an item he never answered, a session the answer was handed to (its `told` list on the
    answer's own record: it holds the answer already, whether the pending answer is settled or not), a sender that wrote after his answer, and when the item's history could not be read in full (a store outside git, more than 60 newer
    revisions, a failed read): a missing line is better than a wrong one. Never raises: read before the write is saved, since that write is the sender's too."""
    who = sender.strip()
    try:
        if not who or who == _ho.COLD or who.startswith("a script on "):
            return ""
        recs = [a for a in ((meta_of(item)).get("answers") or []) if isinstance(a, dict) and isinstance(a.get("ts"), (int, float)) and not isinstance(a.get("ts"), bool)]
        if not recs:
            return ""
        rec = max(recs, key=lambda a: a["ts"])
        if _save_hooks().session_id(who) in (rec.get("told") or []):      # handed his answer already (kept on the record by service/answer.py `_record_told`)
            return ""
        if _telling.touched_or_unknown(gid, who, float(rec["ts"])):
            return ""
        at = _hooks().render_when_words(dt.datetime.fromtimestamp(float(rec["ts"]), _hooks().zone()))
        verb = "answered" if rec.get("kind") == AnswerKind.DECISION else "asked a question on" if rec.get("question") else "commented on"
        words = _save_hooks().answers_mod()._answer_words(rec, 200)
        where = "on GitHub" if rec.get("via") == "github" else "on the board"
        shared = _mgates.many()
        by = _members.recorded_by(rec) if shared else _model.item_person(item.get("metadata")).name      # several members: whose it is, which need not be the item's member
        return f"\n(note: {by} {verb} {_gh.shown(gid)} {where} at {at} {_cfg.tz_abbr()}{': ' + words if words else ''}. You have not written to the item since {'that' if shared else 'his answer'}, so what you hold of it may be out of date: read it again before you rely on it)"
    except Exception as e:  # noqa: BLE001  — the write goes on; a note that fails is a stderr line
        print(f"update: {gid} answer note not made: {e.__class__.__name__}: {e}", file=sys.stderr, flush=True)
        return ""


def _language_mix_note(item: dict[str, Any], was: dict[str, Any], sender: str) -> str:
    """The reply line of a session's write whose step, his next lines and brief are not in one language (brief_text.language_note): a note, never a refusal; a failed note is a stderr line."""
    try:
        return _brief_text.language_note(item, was) if _writes.session_next() and not sender.strip().startswith("a script on ") else ""
    except Exception as e:  # noqa: BLE001  — the write is saved and published
        print(f"update: language mix note not made: {e.__class__.__name__}: {e}", file=sys.stderr, flush=True)
        return ""


def _draft_note(was: dict[str, Any], item: dict[str, Any]) -> str:
    """The reply line of an update on the item's draft (draft.py): this write retired it (a close drops it), or it gave him a step while the draft stays retired. "" otherwise."""
    if is_completed(item):
        return "\n(note: the close drops the item's draft)" if _draft.kept(was) else ""
    if not _draft.retired(item):
        return ""
    if not _draft.retired(was):
        return ("\n(note: this write retired the draft: it closed the step of his the draft served, so no page offers it for copying any more. The text stays stored on the item; a step of his that closed under it open again, "
                "or draft=, shows a draft)")
    if _draft.his_open(item) - _draft.his_open(was):
        return "\n(note: the item's draft stays retired, its step closed earlier: pass draft= to show a text under this step)"
    return ""


_NO_BOX = {"none": "the item holds no draft", "retired": "its draft is retired", "gmail": "the text is in the linked Gmail draft, so no box is drawn"}


def _draft_box_note(item: dict[str, Any], was: dict[str, Any] | None = None) -> str:
    """The reply line of a write that leaves a member's step naming a draft box his page does not draw (draft_boxes.missing_boxes), when this write made it so (`was`: the item before, none for a create).
    A retired draft that `_draft_note` already speaks of in the same reply is not said twice. A note, never a refusal; a failed note is a stderr line."""
    try:
        before = _draft_boxes.missing_boxes(was) if was else []
        new = [x for x in _draft_boxes.missing_boxes(item) if x not in before]
        if was and _draft_note(was, item):
            new = [x for x in new if x[3] != "retired"]
        if not new:
            return ""
        _, who, hit, why = new[0]
        fix = "Reword the step to name the Gmail link" if why == "gmail" else "Pass draft=<the text> to show one, or reword the step"
        return f'\n(note: the step names a draft box ("{hit}"), but {who}\'s page shows none: {_NO_BOX[why]}. {fix})'
    except Exception as e:  # noqa: BLE001  — the write is saved
        print(f"{item.get('gid')}: draft box note not made: {e.__class__.__name__}: {e}", file=sys.stderr, flush=True)
        return ""


def _handover_by_hand(gid: str, done: list[str], unnamed: list[str] | None = None) -> str:
    """The reply line of an update that marked steps done: proofs.handover for the item, a failure a stderr line and no line. A write that names the mover or needs itself makes its own hand-off and never reaches this.
    `unnamed`: the writer's naming this write took back (the item stays on the owner's move): the hand-over's holder and skip rule read needs with it, so the item ends where it would with the agent named."""
    h = _hooks()
    try:
        ho = _proofs.handover(gid, time.time(), done, unnamed=unnamed or ())
    except Exception as e:  # noqa: BLE001  — the write is saved: a hand-over that fails is a stderr line, and the audit finds the next session unreached
        print(f"handover: {gid} not made: {e.__class__.__name__}: {e}", file=sys.stderr, flush=True)
        return ""
    if not ho or ho["action"] not in ("moved", "fallback"):
        return ""
    h.publish()
    to = _session_label(ho["to"])
    return (f"\n(the next step is {to}'s: {_gh.shown(gid)} is handed to {to}, who is told)" if ho["action"] == "moved"
            else f"\n(the next step is {to}'s, but {to} cannot take the item now ({_clip_line(ho['why'], 80)}): it stays with you)")
