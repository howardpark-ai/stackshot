"""client_answer.py: `POST /client/answer`, the owner's answer on an item, sent over sala's own key (the sala app, for a tap on a decision card).

Who may call is the said-vouch verb's rule (service/said_vouch.py `sala_key`): the call carries a pass (service/caller_pass.py) of an approved key whose label is `sala` or starts with `sala-` (not the sign-in key, `sala-web`). A machine token, a pass of another key and a call with
no live pass answer nothing: 403 for a token or another key's pass, 401 (the route's) for no pass or a pass of a key revoked or past its life, nothing written. The check comes before the body is read and before the item is looked up, so a caller that may not answer learns nothing of the board.
The config's old `[client] answer_machines` list is no longer read.

The answer is the board's own: `post` hands the pick and the words to `service.answer._answer`, the function the page's answer form calls, as the owner's answer with `via` "app".
It owns no second answer path: what the board records, refuses or keeps as a comment is `_answer`'s.

Whose answer it is (`_answerer`): the one member of a board of one. On a board of several members it is the one member of it who runs the instance (members.is_instance_admin_email), when that member is also the one
whose Approve counts for a sala key on the board (the first, member_gates.owners), and only on an item that member may answer (member_gates.may_answer): the pass says the call is sala's, not who tapped, so no other member's question is answered here.

**At the board's own name** (`/<name>/client/answer`, only where [web] page_token is set) the pass is one minted there (`POST /<name>/keys/pass`) and the call also carries `X-Sala-Signed-In`, the address the
page verified: 403 unless it is an address of the member the answer is recorded as. A pass minted at the root is refused there, and a pass minted there opens this and `/<name>/client/said-vouch` (`vouch` below), nothing else.

Body `{"key": "<board name>#<n>", "choice": "<an option's label, "" for none>", "text": "<free text, "" for none>", "ref": "<the ask reference the card was drawn from>"}`
(`ref` is the `ask_ref` of `GET /client/items/{key}`, sent back unchanged). Answers:

  200 {"sent": <the code `_answer` returns: decision, comment, done, closed, empty, notyours, ...>}
  409 {"sent": "stale" | "closed" | "asksnothing"}   the ask changed after the card was drawn, the item is closed, or it asks no decision: nothing is written, words included
  400 a key that is missing or no id, a choice, text or ref that is no text, no choice and no text, no ref, or a choice the item does not offer (`options` lists the labels it does)
  403 the call carries no pass of sala's key (`NOT_SALA`), or on a board of several members no one can be named to record it under (`_answerer`), or the question is asked of another member
  404 no such item
  413 a body over the answer form's limit (web/answers.py `_ANSWER_BODY_MAX`), refused before it is parsed

Every call that reaches the verb writes one `"kind":"send"` line with `source` "client" (web/send_log.py, docs/request-log.md): the caller (a key as `key <fingerprint start>`, as the request log names it; a machine token's machine), the item, the status and the code, never the pick or the words."""
from __future__ import annotations

from typing import Any

from fastmcp.exceptions import ToolError

from stackshot.core import members as _members
from stackshot.github import ghsync as _gh
from stackshot.model import member_gates as _mgates
from stackshot.model.answer_code import AnswerCode
from stackshot.model.ids import _norm_id
from stackshot.model.needs import _needs_kinds
from stackshot.service import answer as _answer_svc
from stackshot.service import caller_pass as _caller_pass
from stackshot.service import said_vouch as _said_vouch
from stackshot.service import store as _svcstore
from stackshot.service import writes as _writes
from stackshot.service.save_hooks import hooks as _hooks
from stackshot.service.store import _path
from stackshot.web import answers as _answers
from stackshot.web import send_log as _sendlog
from stackshot.web.answers import _ANSWER_BODY_MAX

VERB = "answer"
VIA = "app"
SIGNED_IN = "x-sala-signed-in"      # the address the page verified, on a tap at the board's own name
_STALE = (AnswerCode.STALE, AnswerCode.STALENOTE)
_KEY_MAX = 80
NOT_SALA = ("refused: only sala's own key may answer: the call must carry a pass of the approved key whose label is `sala` or starts with `sala-`; "
            "a machine token or a plain connector answers nothing")
_SEVERAL = "refused: this board has several members, so no single member can be named to record the answer under"
_NOT_SIGNED_IN = "refused: the tap must say, in one X-Sala-Signed-In header, an address of the member the answer is recorded under: nothing was recorded"
_ANOTHERS = "refused: the question is asked of another member, and only they can answer it: nothing was recorded"


def too_large(size: Any) -> str:
    """The refusal when a body of `size` bytes (a declared length, or the bytes read so far) is over the answer form's limit, else ""."""
    try:
        n = int(size)
    except (TypeError, ValueError):
        return ""
    return "refused: the answer is too long" if n > _ANSWER_BODY_MAX else ""


def refusal(machine: str, signed_in: list[str] | None = None) -> tuple[int, dict[str, Any]] | None:
    """The refusal (403) of a caller that does not carry the pass of sala's key, else None: the first check of the verb, made before the body is read.
    `signed_in` is None for a call at the root; for a tap at the board's own name it is every `X-Sala-Signed-In` header the call carried, and there must be one, an address of the member the answer is
    recorded as. The address is compared and nothing else: it is never written, logged or sent back."""
    if not _said_vouch.sala_key(machine, by_name=signed_in is not None):
        return 403, {"error": NOT_SALA}
    if signed_in is None:
        return None
    member = _answerer()
    if not member:
        return 403, {"error": _SEVERAL}
    address = signed_in[0].strip().casefold() if len(signed_in) == 1 else ""
    mine = {e.strip().casefold() for p in _members.members() if p.name == member for e in p.emails}
    return None if address and address in mine else (403, {"error": _NOT_SIGNED_IN})


def line(machine: str, item: str, status: int, code: str) -> None:
    """The call's one log line (never raises): the caller, item, status, code. A key is named as the request log names it (`key <fingerprint start>`), a machine by its name."""
    who = "key " + machine[len(_caller_pass.MACHINE_PREFIX):][:16] if _caller_pass.is_pass(machine) else machine
    _sendlog.client_line(who, item, status, code)


def vouch(machine: str, body: dict[str, Any], signed_in: list[str]) -> tuple[int, dict[str, Any]]:
    """`POST /<name>/client/said-vouch` (service/said_vouch.py) → (status, JSON): the caller and address rules of a tap (`refusal`), then the vouch; one log line whatever the answer."""
    no = refusal(machine, signed_in)
    code = "" if no is None else "not_sala" if no[1]["error"] == NOT_SALA else "not_signed_in"
    status, out = _said_vouch.vouch(machine, body, code)
    _sendlog.vouch_line(out.get("agent", ""), out.get("id", ""), status)
    return status, out


def _text(body: dict[str, Any], name: str) -> str | None:
    v = body.get(name, "")
    return "" if v is None else v if isinstance(v, str) else None


def _answerer() -> str:
    """The member a tap is recorded as: the one member of a board of one; on a board of several the first, when they are the one member of it who runs the instance, else ""."""
    if not _mgates.many():
        return _members.first_name()
    runs = [p.name for p in _members.members() if any(_members.is_instance_admin_email(e) for e in p.emails)]
    return runs[0] if runs == [_members.first_name()] else ""


def _answered(machine: str, body: dict[str, Any], signed_in: list[str] | None) -> tuple[int, dict[str, Any], str, str]:
    """(status, JSON, the item as shown or "", the code to log) of one call."""
    if (no := refusal(machine, signed_in)) is not None:
        return no[0], no[1], "", "refused"
    key = body.get("key")
    if not isinstance(key, str) or not key.strip() or len(key.strip()) > _KEY_MAX or any(c.isspace() or ord(c) < 32 for c in key.strip()):
        return 400, {"error": "key = the item as shown, <board name>#<n>"}, "", "badkey"
    fields = {n: _text(body, n) for n in ("choice", "text", "ref")}
    if any(v is None for v in fields.values()):
        return 400, {"error": "choice, text and ref are text"}, "", "badbody"
    choice, text, ref = fields["choice"].strip(), fields["text"].strip(), fields["ref"].strip()      # type: ignore[union-attr]
    if not choice and not text:
        return 400, {"error": "a choice or text is needed"}, "", "empty"
    k = key.strip()
    try:
        gid = _norm_id("board#" + k if k.isdigit() else k)
        found = bool(gid) and _path(gid).exists()
    except (ToolError, OSError, ValueError):
        found = False
    if not found:
        return 404, {"error": f"no item {k[:80]!r}: an id as shown, <board name>#<n>"}, "", "nosuch"
    shown = _gh.shown(gid)
    who = _answerer()
    if not who:
        return 403, {"error": _SEVERAL}, shown, "refused"
    if not ref:
        return 400, {"error": "ref = the `ask_ref` of the item as the card drew it; an answer says which question it answers"}, shown, "noref"
    drop: list[Any] = []
    with _answer_svc._release_dropped(gid, drop), _writes.ITEM_LOCK, _answers._ANSWER_LOCK:      # the release of the items that waited on a dropped one is the outermost, run with both locks let go, as in `_answer` (which is told to leave it to this one); the checks and the write are one hold (both locks re-entrant, taken again by `_answer`): what was checked is what `_answer` finds, so a refusal here writes nothing, not even the note `_answer` would keep
        item = _svcstore._load(gid)
        meta = item.get("metadata") or {}
        if item.get("status") != "open":
            return 409, {"error": "the item is closed: nothing was recorded", "sent": "closed"}, shown, "closed"
        if "decision" not in _needs_kinds(meta):
            return 409, {"error": "the item asks no decision now: nothing was recorded", "sent": "asksnothing"}, shown, "asksnothing"
        if not _mgates.may_answer(meta, who):
            return 403, {"error": _ANOTHERS}, shown, "notyours"
        if ref != _answers._question_ref(item):
            return 409, {"error": "stale: the ask changed since the card was drawn; nothing was recorded", "sent": "stale"}, shown, "stale"
        if choice:
            offered = [f[0] for f in _answers._option_forms(item)] or [o["label"] for o in _hooks().yesno_options(item)]
            if _answers._split_letter(item, choice)[0] not in offered:
                return 400, {"error": f"the item offers no option {choice[:80]!r}: nothing was recorded", "options": offered}, shown, "nooption"
        try:
            code = _answer_svc._answer(gid, choice, text, "answer", VIA, None, who, ref, [], drop)
        finally:
            from stackshot.web import all_boards as _ab      # at the call, as the page's answer route
            _ab.drop()      # the member's own write: no rows from before it are served
    return (409 if code in _STALE else 200), {"sent": code}, shown, code


def post(machine: str, body: dict[str, Any], signed_in: list[str] | None = None) -> tuple[int, dict[str, Any]]:
    """`POST /client/answer` → (status, JSON); one log line whatever the answer."""
    status, out, shown, code = _answered(machine, body, signed_in)
    line(machine, shown, status, code)
    return status, out
