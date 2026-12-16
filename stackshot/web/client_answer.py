"""client_answer.py: `POST /client/answer`, the owner's answer on an item sent by a machine that holds an answering client's token (the sala app, for a tap on a decision card).

The answer is the board's own: `post` hands the pick and the words to `service.answer._answer`, the function the page's answer form calls, as the owner's answer with `via` "app".
It owns no second answer path: what the board records, refuses or keeps as a comment is `_answer`'s.

Body `{"key": "<board name>#<n>", "choice": "<an option's label, "" for none>", "text": "<free text, "" for none>", "ref": "<the ask reference the card was drawn from>"}`
(`ref` is the `ask_ref` of `GET /client/items/{key}`, sent back unchanged). Answers:

  200 {"sent": <the code `_answer` returns: decision, comment, done, closed, empty, notyours, ...>}
  409 {"sent": "stale" | "closed" | "asksnothing"}   the ask changed after the card was drawn, the item is closed, or it asks no decision: nothing is written, words included
  400 a key that is missing or no id, a choice, text or ref that is no text, no choice and no text, no ref, or a choice the item does not offer (`options` lists the labels it does)
  403 the machine is not one of `[client] answer_machines`, or the board has several members (no single owner to record it under)
  404 no such item
  413 a body over the answer form's limit (web/answers.py `_ANSWER_BODY_MAX`), refused before it is parsed

Every call that names a machine writes one `"kind":"send"` line with `source` "client" (web/send_log.py, docs/request-log.md): the machine, the item, the status and the code, never the pick or the words."""
from __future__ import annotations

from typing import Any

from fastmcp.exceptions import ToolError

from stackshot.core import config as _cfg
from stackshot.core import members as _members
from stackshot.github import ghsync as _gh
from stackshot.model import member_gates as _mgates
from stackshot.model.ids import _norm_id
from stackshot.model.needs import _needs_kinds
from stackshot.service import answer as _answer_svc
from stackshot.service import store as _svcstore
from stackshot.service import writes as _writes
from stackshot.service.save_hooks import hooks as _hooks
from stackshot.service.store import _path
from stackshot.web import answers as _answers
from stackshot.web import send_log as _sendlog
from stackshot.web.answers import _ANSWER_BODY_MAX

VERB = "answer"
VIA = "app"
_STALE = ("stale", "stalenote")
_KEY_MAX = 80
_NOT_ALLOWED = "refused: this machine is not set up to answer as the board's first member ([client] answer_machines)"
_SEVERAL = "refused: this board has several members, so no single member can be named to record the answer under"


def too_large(size: Any) -> str:
    """The refusal when a body of `size` bytes (a declared length, or the bytes read so far) is over the answer form's limit, else ""."""
    try:
        n = int(size)
    except (TypeError, ValueError):
        return ""
    return "refused: the answer is too long" if n > _ANSWER_BODY_MAX else ""


def allowed(machine: str) -> bool:
    """Whether `machine` is named in `[client] answer_machines`; the list is empty unless the operator writes it, so by default no machine may answer."""
    names = _cfg.get("client", "answer_machines", default=[])
    return isinstance(names, list) and machine in [str(n) for n in names]


def line(machine: str, item: str, status: int, code: str) -> None:
    """The call's one log line (never raises): machine, item, status, code."""
    _sendlog.client_line(machine, item, status, code)


def _text(body: dict[str, Any], name: str) -> str | None:
    v = body.get(name, "")
    return "" if v is None else v if isinstance(v, str) else None


def _answered(machine: str, body: dict[str, Any]) -> tuple[int, dict[str, Any], str, str]:
    """(status, JSON, the item as shown or "", the code to log) of one call."""
    if not allowed(machine):
        return 403, {"error": _NOT_ALLOWED}, "", "refused"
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
    if _mgates.many():
        return 403, {"error": _SEVERAL}, shown, "refused"
    if not ref:
        return 400, {"error": "ref = the `ask_ref` of the item as the card drew it; an answer says which question it answers"}, shown, "noref"
    with _writes.ITEM_LOCK, _answers._ANSWER_LOCK:      # the checks and the write are one hold (both locks re-entrant, taken again by `_answer`): what was checked is what `_answer` finds, so a refusal here writes nothing, not even the note `_answer` would keep
        item = _svcstore._load(gid)
        meta = item.get("metadata") or {}
        if item.get("status") != "open":
            return 409, {"error": "the item is closed: nothing was recorded", "sent": "closed"}, shown, "closed"
        if "decision" not in _needs_kinds(meta):
            return 409, {"error": "the item asks no decision now: nothing was recorded", "sent": "asksnothing"}, shown, "asksnothing"
        if ref != _answers._question_ref(item):
            return 409, {"error": "stale: the ask changed since the card was drawn; nothing was recorded", "sent": "stale"}, shown, "stale"
        if choice:
            offered = [f[0] for f in _answers._option_forms(item)] or [o["label"] for o in _hooks().yesno_options(item)]
            if _answers._split_letter(item, choice)[0] not in offered:
                return 400, {"error": f"the item offers no option {choice[:80]!r}: nothing was recorded", "options": offered}, shown, "nooption"
        code = _answer_svc._answer(gid, choice, text, "answer", VIA, None, _members.first_name(), ref, [])
    return (409 if code in _STALE else 200), {"sent": code}, shown, code


def post(machine: str, body: dict[str, Any]) -> tuple[int, dict[str, Any]]:
    """`POST /client/answer` → (status, JSON); one log line whatever the answer."""
    status, out, shown, code = _answered(machine, body)
    line(machine, shown, status, code)
    return status, out
