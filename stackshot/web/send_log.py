"""send_log.py (web): one `"kind":"send"` line in the request log for every send from a page, whether it was recorded or not (docs/request-log.md, *Sends from the pages*).

`logged(handler)` wraps the answer route: whatever the route replies (a recorded answer, a refusal, a crash) is one line, and the reply carries `X-Send-Logged: 1`. `report` is POST
/items/{key}/send-report, where the page's script (ui/send_js.py) tells of a send that failed with no such reply: no network, no answer in time, a gateway's error, an error in the page.

Where a send came from is the request header `X-Send-Surface`, any name of the shape SURFACE; a send without one, or with anything else, is `unknown` and is otherwise treated the same.

A line holds no word anyone typed, no token, no cookie and no file name: the action is worked out from which fields the form had, the surface and the attempt are shape-checked, a page's reason is
one of REASON, and a refusal's text is the route's own sentence."""
from __future__ import annotations

import re
from typing import Any
from urllib.parse import parse_qs

from starlette.requests import Request
from starlette.responses import PlainTextResponse, Response

from stackshot.core import members as _members
from stackshot.github import ghsync as _gh
from stackshot.model.ids import _ITEM_KEY, _item_gid
from stackshot.service.store import _path
from stackshot.web import requestlog as _requestlog
from stackshot.web.app_origin import from_own_page as _from_own_page
from stackshot.web.auth import signin as _signin

SURFACE = re.compile(r"[a-z][a-z0-9-]{0,31}")
ATTEMPT = re.compile(r"[a-z0-9]{1,16}")
REASON = re.compile(r"network|timeout|bad-reply|http|not-sent|empty|no-note|uploading|busy|spent|repeat|no-token|exception(:[A-Za-z]{1,40})?")
REPORT_MAX = 1024      # bytes of a report's body


def _shaped(rx: re.Pattern[str], value: Any) -> str:
    v = str(value or "")
    return v if rx.fullmatch(v) else ""


def action(act: str, picked: bool, noted: bool) -> str:
    """What kind of send it was, from the pressed button (`act`), whether an option was picked, and whether there was a note or a file."""
    if picked:
        return "decision"
    if act in ("done", "send"):
        return "step-note" if noted else "step-done"
    return {"note": "step-note", "comment": "comment", "answer": "note"}.get(act, "other")


def note(request: Request, **fields: Any) -> None:
    """What the answer route knows about the send it is handling: `form` (the parsed fields), `code` (what the answer path replied), `error` (words to log in place of the reply's)."""
    request.scope.setdefault("stackshot.send", {}).update(fields)


def _who(request: Request) -> str:
    try:
        email = _signin._ui_email(request)
        return _members.signed_in(email).name if email else ""
    except Exception:  # noqa: BLE001  — a line without a name is still a line
        return ""


def _item(request: Request) -> str:
    """The item the address names, "" unless the board holds it: an address is the sender's own text, signed in or not, so nothing else of it is written."""
    raw = str(request.path_params.get("key") or "")
    try:
        gid = _item_gid(raw) if re.fullmatch(_ITEM_KEY, raw) else ""
        return _gh.shown(gid) if gid and _path(gid).exists() else ""
    except (OSError, ValueError):      # a name too long for a file
        return ""


def _write(request: Request, **fields: Any) -> None:
    """One send line. Never raises: a record is never worth a failed send."""
    try:
        rec = {"kind": "send", **fields, "board": _gh.id_prefix(), "item": _item(request),
               "dev":_requestlog.device(request.headers.get("user-agent", "")), "who": _who(request)}
        _requestlog.log().write({k: v for k, v in rec.items() if v != ""})
    except Exception:  # noqa: BLE001
        pass


def client_line(machine: str, item: str, status: int, code: str) -> None:
    """The line of one `POST /client/answer` (web/client_answer.py), accepted or refused: the machine (`caller`), the item as shown ("" when none was named or found), the status and the code, and no word of the answer."""
    try:
        rec = {"kind": "send", "source": "client", "caller": machine, "board": _gh.id_prefix(), "item": item, "ok": status < 400, "status": status, "code": code}
        _requestlog.log().write({k: v for k, v in rec.items() if v != ""})
    except Exception:  # noqa: BLE001
        pass


def vouch_line(agent: str, vouch_id: str, status: int) -> None:
    """The line of one `POST /<name>/client/said-vouch`: the front agent and the vouch's id ("" when refused) and the status, never the text or the address."""
    try:
        rec = {"kind": "vouch", "agent": agent, "id": vouch_id, "status": status}
        _requestlog.log().write({k: v for k, v in rec.items() if v != ""})
    except Exception:  # noqa: BLE001
        pass


def _server_line(request: Request, status: int, error: str) -> None:
    from stackshot.web.ui.render_parts import _SENT_KEYS, _SENT_SHARED      # at the call: a page module bakes ui.PREFIX into its scripts when first imported, and a route module is no reason to import it
    seen = request.scope.get("stackshot.send", {})
    form = seen.get("form") or {}
    first = lambda k: (form.get(k) or [""])[0]
    code = str(seen.get("code") or "")
    ok = status < 400 and {**_SENT_KEYS, **_SENT_SHARED}.get(code, ("",))[0] == "ok"
    if not ok:
        error = seen.get("error") or error or (f"nothing recorded: {code}" if code else f"status {status}")
    _write(request, source="server", surface=_shaped(SURFACE, request.headers.get("x-send-surface")) or "unknown",
           app=_shaped(SURFACE, request.headers.get("x-send-app")), attempt=_shaped(ATTEMPT, request.headers.get("x-send-attempt")),
           action=action(first("act"), bool(first("choice")), bool(first("text").strip() or first("files"))) if form else "", ok=ok, status=status, code=code,
           error="" if ok else error)


def logged(handler):
    """The answer route, with its line."""
    async def with_line(request: Request):
        try:
            resp: Response = await handler(request)
        except Exception as e:
            _server_line(request, 500, _requestlog._err(e))
            raise
        refusal = bytes(resp.body).decode("utf-8", "replace")[:200] if resp.status_code >= 400 else ""
        _server_line(request, resp.status_code, refusal)
        resp.headers["X-Send-Logged"] = "1"
        return resp
    return with_line


async def report(request: Request):
    """A page's word that a send of its failed before the answer route replied. The same sign-in and origin check as an answer; no token (a stale one may be why it failed). 204 once written."""
    if not _signin._ui_email(request):
        return PlainTextResponse("sign in to the board", status_code=403)
    if not await _from_own_page(request):
        return PlainTextResponse("refused: this did not come from the board's own page", status_code=403)
    body = b""
    async for chunk in request.stream():
        body += chunk
        if len(body) > REPORT_MAX:
            return PlainTextResponse("refused: the report is too long", status_code=413)
    raw = str(request.path_params.get("key") or "")
    gid = _item_gid(raw) if re.fullmatch(_ITEM_KEY, raw) else ""
    if not gid or not _path(gid).exists():
        return PlainTextResponse("no such item", status_code=404)
    form = parse_qs(body.decode("utf-8", "replace"))
    f = lambda k: (form.get(k) or [""])[0]
    number = lambda k: int(f(k)) if re.fullmatch(r"[0-9]{1,7}", f(k)) else 0
    _write(request, source="page", surface=_shaped(SURFACE, f("surface")) or "unknown", app=_shaped(SURFACE, f("app")), attempt=_shaped(ATTEMPT, f("attempt")),
           action=action(f("act"), bool(f("picked")), bool(f("noted"))), ok=False, status=number("status"), error=_shaped(REASON, f("reason")) or "other",
           ago_s=number("ago"))      # seconds between the failure and this report: a report kept while offline arrives late
    return Response(status_code=204, headers={"Cache-Control": "no-store"})
