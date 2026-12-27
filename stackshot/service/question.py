"""question.py: `client.py post question`, a script's question for the owner as a needs=decision item.

`_question` files one open item on a project for the owner, under the project's front agent, written by a script on a machine; it goes through the create tool's own code (service/create.py), so the subject's length,
the ask's form, the options, the page-debt rules and the GitHub mirror all apply. `_question_text` turns the script's text into the item's `- ` bullets. `_QUESTION_LOCK` makes the look in the request map and the write
one step. The write sets the QUESTION flag of service/writes.py for its duration (the guard on alarming words does not judge a script's text), and the terminal prompt and the job gap use the same flag.

A service module: it reads the project record and the store and writes through `create_item`. The route that calls it (`_client_post`) is the surface's.

Imports point down only: this module imports the domain, core and the services beside it, never web/ and never audit/."""
from __future__ import annotations

import threading
from typing import Any

from fastmcp.exceptions import ToolError

from stackshot.model import line_forms as _forms
from stackshot.model import model as _model
from stackshot.anchors import anchors as _anc
from stackshot.fleet import sessions_registry as _sr
from stackshot.github import ghsync as _gh
from stackshot.core import members as _members
from stackshot.model import bullet_text as _bt
from stackshot.model import member_gates as _mg
from stackshot.model.field_gates import _bullets_on, _close_reason_max, _description_limits, fit_subject
from stackshot.projects import projects as _prj
from stackshot.projects.project_registry import _registry
from stackshot.service import create as _create_svc
from stackshot.service import front_turn as _front_turn
from stackshot.service import item_read as _item_read
from stackshot.service import owner_words as _owner_words
from stackshot.service import store as _svcstore
from stackshot.service import terminal_prompt as _terminal
from stackshot.service import update as _update_svc
from stackshot.service import writes as _writes


_QUESTION_LOCK = threading.Lock()
_CLOSE_REASON_DEFAULT = "the script no longer needs the answer"
_QUESTION_MAX_CHARS = 8000       # a question's text, well under GitHub's 65,536-character issue body


def _question_text(text: str, machine: str, sender: str, kept_by: str = "") -> tuple[str, str]:
    """The question's text as an item's description -> (the description, "") or ("", why it is refused). A script's lines are written as `- `
    bullets (a bullet or star marker it already carries is not doubled; a line with no letter or digit is skipped), each clipped by how it reads to [description]
    line_max characters at a word outside any link, with an ellipsis (bullet_text.clip_bullet: the description gate judges the item like any create),
    and the last bullet says who filed it (clipped the same way, so a long sender is never a 400), so the owner sees it on the item page and in the GitHub issue
    body, which both show the description: "- Filed by <sender> (a script on <machine>)". A text over the description gate's line limit ([description] max_lines
    non-blank lines, less the one bullet of provenance, and less one more when `kept_by` is given: the bullet that says who keeps the item) or over _QUESTION_MAX_CHARS is refused, and the script shortens it. With [description] require_bullets =
    false the text is kept as it was before an earlier change: its lines as written, then a blank line and the plain line "Filed by <sender> (a script on <machine>)"."""
    max_lines, line_max = _description_limits()
    limit = max_lines - 1 - bool(kept_by)
    body = text.strip()
    on = _bullets_on()
    lines = _bt.clean_lines(body) if on else [ln for ln in body.splitlines() if ln.strip()]       # a line that is empty once its marker is off (or has no letter or digit) is no line
    if not lines:
        return "", "the question's text has no line of words (only markers, digits or punctuation)"
    if len(lines) > limit:
        return "", f"the question's text has {len(lines)} lines and an item's description takes at most {limit} (one more is the line that says who filed it{', and one the line that says who keeps it' if kept_by else ''}); shorten it, and put long detail on the project's page"
    if len(body) > _QUESTION_MAX_CHARS:
        return "", f"the question's text has {len(body)} characters and at most {_QUESTION_MAX_CHARS} are taken; shorten it, and put long detail on the project's page"
    if not on:
        return "\n".join(ln.rstrip() for ln in body.splitlines()) + (f"\n{kept_by}" if kept_by else "") + f"\n\nFiled by {sender} (a script on {machine})", ""
    out = [_bt.clip_bullet("- " + t, line_max) for t in lines] + ([_bt.clip_bullet("- " + kept_by, line_max)] if kept_by else [])
    return "\n".join(out + [_bt.clip_bullet(f"- Filed by {sender} (a script on {machine})", line_max)]), ""


def _question(machine: str, body: dict[str, Any], written: str = "") -> tuple[int, dict[str, Any]]:
    """`client.py post question --project P --ask "…" --subject "…" --request-id T [--option "label=line" …] [--recommended label] [--sender label] [--test]`
    (the question text on stdin): file an open needs=decision item on project P for the owner, filed under the project's front agent (its
    -main agent first, as the create tool's owner refusals name them) or, when it lists none, its lead, written by a script on `machine` named `sender`. It goes
    through create_item (service/create.py), the create tool's own code: the subject's length, the ask's form, the options (2 to 6, exactly one recommended),
    the one-decision gate, the project page, the page-debt rules (charged to the page's keeper only) and the GitHub mirror all apply, and a refusal is
    the tool's text (400). A project with no front agent listed (in the board's roster) is filed under the configured one front (anchors.sole_front, which says when the setting counts), else under the project's lead (anchors.background_lead, as item-open does), who is the owner and the next mover, and the description says in one more line before the attribution that the lead keeps it; it is refused (409) when the project has neither a front agent nor a lead. The subject and the request_id are required: there is no
    default prefix, and every filing is safe to repeat. The call is idempotent per (machine, sender, request_id): the same triple again
    answers the same item and files nothing, kept in the server's request map (REQUESTS in service/create.py, <state>/requests.json) like a tool create's
    request_id; an entry whose item is gone files anew. The text is written as `- ` bullets, each clipped to the line limit; too many lines or characters is a 400. The description ends
    with the bullet "- Filed by <sender> (a script on <machine>)". `written` (the client API's own, never the body's) is the name the item shows in place of `sender`, which then only keys the request map. -> (status, {item, project, owner, repeat}). The decision is the member's: mover is the member the ask's Decide part names, else the first member (a board of several refuses a decision that names none)."""
    project, ask, sender, subject, rid = (str(body.get(k) or "").strip() for k in ("project", "ask", "sender", "subject", "request_id"))
    text = body.get("text") if isinstance(body.get("text"), str) else ""
    options = body.get("options")
    if not (project and ask and text.strip()):
        return 400, {"error": "project, ask and text are required: the project, the ask line (Decide: \u2026 \u00b7 Recommend: \u2026 \u00b7 Stakes: \u2026 \u00b7 By: \u2026) and the question's text"}
    if options is not None and not isinstance(options, list):
        return 400, {"error": "options is a list of {label, line, recommended}"}
    if not subject:
        return 400, {"error": "subject is required (--subject): the item's subject, the action and its object (no tag is needed: the project gives the group)"}
    if not rid:
        return 400, {"error": "request_id is required (--request-id): a token of the script's own, the same each time one question is filed again, so a retry files nothing twice"}
    if len(rid) > 120 or any(ord(c) < 32 or ord(c) == 127 for c in rid):
        return 400, {"error": "request_id = a token of the script's own: one line of at most 120 characters"}
    sender = sender or "client.py"
    if len(sender) > 80 or any(ord(c) < 32 or ord(c) == 127 for c in sender):
        return 400, {"error": "sender = the script's own label: one line of at most 80 characters (nightly-job, size-watch)"}
    written = written or sender
    try:
        _owner_words._sender_not_owner(written)
    except ToolError as e:
        return 400, {"error": str(e)}
    try:
        recs = _prj.refs(project, _registry("projects"))
    except ValueError as e:         # the project record's id file is damaged (projects.py raises, mints and writes nothing): nothing was filed, say so
        return 503, {"error": f"the project record cannot be read right now, nothing was filed: {e}"}
    if not recs:
        return 404, {"error": f"no project {project!r}: an id (prj_<8 hex>), a page key or a bare slug of a page in the registry"}
    if len(recs) > 1:
        return 400, {"error": f"{project!r} is ambiguous: it names {' and '.join(r['key'] for r in recs)}; write the full key or the id"}
    key = recs[0]["key"]
    front = _item_read._front_keepers(key, "question")
    lead = "" if front else _anc.background_lead(key)      # a project that lists no front agent: its lead keeps the question, as item-open files it
    if not front and not lead:
        return 409, {"error": f"no front agent is listed and no lead is known for {key} ({_item_read.FRONT_SRC}; a lead is a background agent the record lists on the project, or on its hub), so there is nobody to take the question after {_model.member_word()} answers; "
                              + _item_read.FRONT_FIX + ", and a lead also serves"}
    keeper = front[0] if front else lead
    then = _front_turn.door_back() if _front_turn.door_refusal("then", [keeper]) else keeper      # while the board's `back` field is set the front agent is no item's then (gates.gate_door_item): its back session takes the item, as that gate asks. The owner is not gated and stays the keeper
    desc, why = _question_text(text, machine, written, f"{key} lists no front agent, so this is kept by {keeper}, its lead" if lead else "")
    if why:
        return 400, {"error": why}
    try:
        with _QUESTION_LOCK:       # the check of the request map and the write are one step, so two calls with one triple file one item
            _writes.QUESTION.on = True
            try:
                subject = fit_subject(_svcstore._shown_ids(subject))      # a script's subject is said short within the limit (ids expanded first, no cut mark), never refused: a script's item must not be lost on a 400
                member = (_forms.named_in(_forms.decide_of(ask)) or _members.first()).name if _mg.many() else ""      # on a board of one nothing is named. The decision is a member's: the one the ask's Decide part names, else the first (a board of several refuses a decision that names none)
                gid, _reply = _create_svc.create_item(subject=subject, description=desc, project=key, owner=keeper, then=then, needs=["decision"], ask=ask, options=options, mover=member,      # the project's -main agent takes it after the member
                                           by=f"{written} (a script on {machine})", request_id=f"question\x1f{machine}\x1f{sender}\x1f{rid}", test=body.get("test") is True)
            finally:
                _writes.QUESTION.on = False
        meta = _svcstore._load(gid).get("metadata") or {}
    except ToolError as e:
        return 400, {"error": str(e)}
    return 200, {"item": _gh.shown(gid), "project": str(meta.get("project") or key), "owner": _sr._session_label(str(meta.get("owner") or "")) or keeper,
                 "repeat": _reply.startswith("already created")}


def _question_close(machine: str, body: dict[str, Any], written: str = "") -> tuple[int, dict[str, Any]]:
    """`client.py post question-close --request-id T [--reason "<why>"] [--sender L]`: the script that filed a question with `post question` retires it. The item is found by the same
    (machine, sender, request_id) triple the filing is remembered by (REQUESTS in service/create.py), so a call closes only the item that triple filed, never one another sender, machine or
    token filed. A reason that starts with "moot" closes it as dropped, any other (or none) as done; the close is the update's own (outcome, reason, the end state in outcome_text), which also
    ends the item's ask and its need for the owner's decision. A reason over [close] reason_max is a 400, not cut. An item that is already closed (by this route, by a session or by the owner)
    is a 200 that does nothing, and so is a triple the map does not know or whose item is gone.
    `written` as for `_question`.
    -> (status, {item, closed, note})."""
    rid, sender, reason = (str(body.get(k) or "").strip() for k in ("request_id", "sender", "reason"))
    if not rid:
        return 400, {"error": "request_id is required (--request-id): the token the question was filed with"}
    if len(rid) > 120 or any(ord(c) < 32 or ord(c) == 127 for c in rid):
        return 400, {"error": "request_id = a token of the script's own: one line of at most 120 characters"}
    sender = sender or "client.py"
    if len(sender) > 80 or any(ord(c) < 32 or ord(c) == 127 for c in sender):
        return 400, {"error": "sender = the script's own label: one line of at most 80 characters (nightly-job, size-watch)"}
    cap = _close_reason_max()
    if any(ord(c) < 32 or ord(c) == 127 for c in reason):
        return 400, {"error": "reason = one line of text"}
    if cap and len(reason) > cap:
        return 400, {"error": f"reason is {len(reason)} characters and at most {cap} are taken ([close] reason_max): shorten it"}
    try:
        with _QUESTION_LOCK, _writes.ITEM_LOCK:
            gid = _gh.resolve(_create_svc._requests().get(f"question\x1f{machine}\x1f{sender}\x1f{rid}") or "")
            if not gid:
                return 200, {"item": "", "closed": False, "note": "no question for that token; nothing closed"}
            if not _svcstore._path(gid).exists() or _svcstore._load(gid).get("status") != "open":      # removed, or closed by anyone
                return 200, {"item": _gh.shown(gid), "closed": False, "note": f"{_gh.shown(gid)} already closed"}
            moot = reason.lower().startswith("moot")
            reason = reason or _CLOSE_REASON_DEFAULT
            text = _terminal._terminal_bullets(f"{'Dropped' if moot else 'Closed'} by {written or sender} (a script on {machine}): {reason}")
            _writes.QUESTION.on = _writes.TERMINAL_ROW.on = True      # a script's write: no alarm-word judgement, no session told
            try:
                with _writes.close_write():
                    _update_svc._update(gid, outcome_text=text, status="completed", outcome="dropped" if moot else "done", reason=reason, sender=f"{written or sender} (a script on {machine})")
            finally:
                _writes.QUESTION.on = _writes.TERMINAL_ROW.on = False
    except ToolError as e:
        return 400, {"error": str(e)}
    return 200, {"item": _gh.shown(gid), "closed": True, "note": f"{_gh.shown(gid)} closed"}
