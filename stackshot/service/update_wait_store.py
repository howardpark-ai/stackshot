"""update_wait_store.py: how an update stores the wait it leaves, once its gates have judged it in the words of the old fields: the one date `until` or the hand-off's backstop, and the day the server chose as an end.

Moved out of service/update.py, which calls `store_wait` after the write guards and before it raises the faults the write collected. This module imports nothing of update."""
from __future__ import annotations

import sys
from typing import Any

from stackshot.anchors import anchors as _anc
from stackshot.core import call_log as _calls
from stackshot.core import members as _members
from stackshot.fleet.sessions_registry import _session_label
from stackshot.github import ghsync as _gh
from stackshot.model import faults as _faults
from stackshot.model import model as _model
from stackshot.model.item import is_open, meta_of
from stackshot.service import gates as _gates
from stackshot.service import handoff as _handoff
from stackshot.service import item_read as _item_read
from stackshot.service import wait_fixes as _wait_fixes
from stackshot.service.update_args import UpdateArgs
from stackshot.service.update_waits import _wait_is_bare
from stackshot.waits import handoff as _ho
from stackshot.waits import until_write as _uw
from stackshot.waits import wait_list as _wl
from stackshot.waits import waiting as _wt


def _hands_on(gid: str, was: dict[str, Any], now_item: dict[str, Any], handed: Any, writer: str, failed: list[bool] | None = None) -> bool:
    """Does this write hand the item on to a session: a hand-off line in next, or a change of the DERIVED mover (what the hand-off record reads, handoff.detect): a mover argument, needs naming a
    session, a reopen with one. The date a bare wait carries is left out of both readings (an item with it reads as waiting and has no mover), so the question is the write's own: with the date
    it gives (or already held) set aside, did the mover change to a session other than the writer? A hand-off to the owner is none here (his step with a date is a park of its own). A reading that fails counts as a hand-off (fail closed), and says so in `failed` when the caller passes a list."""
    if handed:
        return True
    try:
        def undated(it: dict[str, Any]) -> dict[str, Any]:
            m = meta_of(it)
            return {**it, "gid": gid, "metadata": {k: v for k, v in m.items() if k not in ("wake", "until", "ask_by")}} if _wait_is_bare(m) else {**it, "gid": gid}
        to = _ho.detect(undated(was), undated(now_item), _session_label(writer) or writer, writer if _anc.is_id(writer) else "", _handoff.ho_derive, _handoff.ho_same)
        return bool(to) and not _members.is_member(to)
    except Exception as e:  # noqa: BLE001  — the reading is an extra: a failure fails closed, the date stays the hand-off's backstop and the item stays active (a park that hides a hand-off costs more than a date left as a wake)
        print(f"handoff: {gid} backstop not judged: {e.__class__.__name__}: {e}; the date stays a backstop and the item stays active", file=sys.stderr, flush=True)
        if failed is not None:
            failed.append(True)
        return True


def store_wait(call: UpdateArgs, gid: str, item: dict[str, Any], meta: dict[str, Any], item_was: dict[str, Any], debtor: str, *, handed: list[str], was_until: Any, had_hold: bool, wake: str, hold: bool,
               until_wait: bool, after_set: bool, clear_after: bool, list_set: bool, next_touch: Any, needs_set: bool, clear_needs: bool, model_set: dict[str, Any], model_drop: Any, gave_ask: bool,
               end_day: str, mark_was: str, end_refusals: list[str]) -> tuple[str, bool, bool]:
    """Put the wait of an open item, as this write leaves it, into the form it is stored in (`meta`, changed in place), and add to the write's faults what that form refuses.
    Returns the reply's notes, whether a wake given the older way was kept as one, and whether the date stayed a hand-off's backstop."""
    fc = _faults.current()
    wait_note = ""
    kept_legacy_wake = False
    backstop = False                       # a bare date beside a hand-off, kept as the wake it was (below)
    if is_open(item) and (was_until or wake or hold or call.ask_by.strip() or until_wait):
        if _wt.after_of(meta) and not _uw.kind_of(meta) and not clear_after and (after_set or had_hold or bool(_item_read._after_open(meta))) and _uw.date_of(meta):
            meta["wait_kind"] = "item"                   # a date beside an after link with no kind is that wait's backstop (as ask_by was); create does the same
        kept_legacy_wake = bool(meta.get("wake")) and not until_wait and (bool(wake) or not was_until)      # the wake as the old parameter (or an older write) gave it keeps the legacy-wake note; a date passed as until never does
        keep_hold = bool(meta.get("hold")) and bool(_wt.wake_value(meta)) and bool({"anchor", "recycle"} & set(_wait_fixes._hold_held_by(gid, meta)))      # a hold that waits on an anchor scoped to the item or on a pane recycle keeps its flag and record (the anchor release, the backstop gate and the recycle read them); the date is its backstop
        kept_hold_set = meta.get("hold_set")
        read_failed: list[bool] = []
        backstop = bool(_uw.date_of(meta)) and _wait_is_bare(meta) and _hands_on(gid, item_was, {**item, "metadata": meta}, handed, call.sender.strip() or debtor or "", read_failed)
        could_hand_on = bool(wake or hold or call.ask_by.strip() or until_wait or next_touch or needs_set or clear_needs or "mover" in model_set or "mover" in model_drop or call.agent.strip())      # a write that names a date or could hand the item on (next, needs, the mover, an agent); a write of anything else (a description, a contact) cannot, so a failed reading changes nothing it must say
        if backstop and read_failed and was_until and _wait_is_bare(meta_of(item_was)):
            backstop = False               # the reading failed on an item a bare until already parks: that wait is left untouched (not ended by a hand-off nobody could read), and the reply says so
            old_d, new_d = _uw.date_of(meta_of(item_was)), _uw.date_of(meta)
            if could_hand_on:
                wait_note += (f"\n(the hand-off reading failed, so the wait until {old_d} is kept as it was; if this write hands the item on, send it again)" if new_d == old_d
                              else f"\n(the hand-off reading failed, so the date is stored as the wait until {new_d}, not as a backstop (it was until {old_d}); if this write hands the item on, send it again)")
        elif backstop and read_failed and could_hand_on:
            wait_note += "\n(the hand-off reading failed, so the date is kept as it was given: a backstop, no wait, and the item stays active)"
        if backstop:
            meta.pop("until", None)        # a write that hands the item on never parks it: a bare date beside the hand-off (a wake, an until or an ask_by) stays the date it was, the backstop of the hand-off, and the item stays alive in the new mover's lane (the hand-off record needs a mover)
            kept_legacy_wake = False
            if gave_ask and meta.get("ask_by") and not meta.get("wake") and not _uw.kind_of(meta) and _item_read._model_of({**item, "gid": gid, "metadata": meta}).state == _model.WAITING:
                meta["wake"] = meta.pop("ask_by")      # the write leaves the item waiting (needs external), and the wake pass reads an ask_by only beside a relay or event kind: the backstop is stored where it is read
            if was_until and _wait_is_bare(meta_of(item_was)):
                wait_note += (f"\n(the item was waiting until {_uw.date_of(meta_of(item_was))}: this hand-off ends that wait. The date stays as the hand-off's backstop, and the item is active in the new mover's lane)")
        else:
            _uw.fold(meta)                 # every gate above judged the wait in the words of the old fields; it is stored as the one date, until, and none of them
            if str(meta.get("wait_kind") or "").strip().lower() == _wl.LIST and not _wl.valid(meta) and (list_set or _wl.valid(meta_of(item_was))):
                fc.add(f"Refused: this write would leave {_gh.shown(gid)} with a wait on a list that does not hold ({_wl.problem(meta) or 'no backstop day'}). A list needs its backstop day: "
                                "pass until=<date>, or clear_wait=true to end the wait")
            if _wl.valid(meta) and str(meta.get("until") or "") != _uw.date_of(meta_of(item_was)):      # the backstop day this write leaves a list (whichever parameter gave it: until, ask_by, a clear that let it through) is judged as until alone is: no open time line later than it
                fc.call(_gates.gate_time_lines, [(i, ln["until"]) for i, ln in enumerate(_wl.lines(meta), 1) if ln["kind"] == "time" and not _wl.arrived(ln)], str(meta["until"]))
        if keep_hold:
            meta["hold"] = True
            if kept_hold_set:
                meta["hold_set"] = kept_hold_set
    if end_day and is_open(item):
        meta[_model.SERVER_END_KEY] = end_day      # the day a park's wait_basis named, taken for the date the call left out: the server's, marked so
        if _model.server_end(meta):
            _calls.fixed("wait-end-defaulted", f"the park came with a wait_basis and no date, so the server stored {end_day}, the date the basis names, as its end; "
                         "it is a day set by the server: its mover replaces it with the real day (until=YYYY-MM-DD)")
    if is_open(item) and _model.server_end(meta) and not _wt.stored_until(meta) and _uw.date_of(meta):
        _uw.fold(meta)                     # the end this write's default stored beside the call's own fields (gates._default_wait_end) is stored as every end is: the one date, until
    if mark_was and not meta.get(_model.SERVER_END_KEY):
        meta[_model.SERVER_END_KEY] = mark_was      # an earlier write's mark, kept while the end is still that day (below)
    if meta.get(_model.SERVER_END_KEY) and not _model.server_end(meta):
        meta.pop(_model.SERVER_END_KEY, None)      # the mark of a day the server stored goes when the end is another day or the wait is gone
    if end_refusals and _gates.owner_waiting(meta):
        for refusal in end_refusals:
            fc.add(refusal)                # a default end above, on an item this write leaves waiting on the owner: refused as it was before the default existed
    return wait_note, kept_legacy_wake, backstop
