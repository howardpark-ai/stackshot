"""review_allow.py: `/review-verdicts/allow?repo=<owner/name>&patch_id=<40 hex>`, where the board's owner lets a change be reviewed again after a FAIL or an UNCLEAR (core/review_verdicts.py).

GET draws one button, POST writes the allow. Both take the owner's own sign-in at the sign-in page alone: an agent's key, a client token, a pass and the session made from the sala app's cookie are
nobody here, and the POST must come from the board's own page."""
from __future__ import annotations

import html
import re
import sys
from urllib.parse import parse_qs

from starlette.requests import Request
from starlette.responses import HTMLResponse, PlainTextResponse, Response

from stackshot.core import members as _members
from stackshot.core import review_verdicts as _rv
from stackshot.web import page_title as _pt
from stackshot.web.app_origin import from_own_page as _from_own_page
from stackshot.web.auth import signin as _signin

_BODY_MAX = 1024
_REPO = re.compile(r"[A-Za-z0-9][A-Za-z0-9-]*/[A-Za-z0-9._-]+")
_SHA = re.compile(r"[0-9a-f]{40}")
_HEADERS = {"Cache-Control": "no-store", "Content-Security-Policy": "default-src 'none'; img-src 'self'; form-action 'self'; frame-ancestors 'none'", "X-Frame-Options": "DENY"}


def _say(status: int, text: str) -> Response:
    return PlainTextResponse(text, status_code=status, headers=_HEADERS)


def _owner(request: Request) -> str:
    """The signed-in address when it is the board owner's own sign-in, else ""."""
    if request.headers.get("authorization"):
        return ""
    address = _signin._ui_browser_address(request)
    person = _members.person_of_email(address) if address else None
    return address if person is not None and person.name == _members.first_name() else ""


async def allow_page(request: Request) -> Response:
    if not request.headers.get("authorization") and (there := _signin._ui_guard(request)) is not None:      # signed out: to the sign-in and back
        return there
    if not _owner(request):
        return _say(403, "Only the board's owner, signed in on this board, may allow a rerun. Sign in on the board, then open this address again.")
    repo, patch_id = str(request.query_params.get("repo") or ""), str(request.query_params.get("patch_id") or "")
    if not (_REPO.fullmatch(repo) and _SHA.fullmatch(patch_id)):
        return _say(400, "repo = owner/name and patch_id = 40 lower-case hex digits")
    return HTMLResponse(f'<!doctype html><meta charset="utf-8">{_pt.head("Allow a rerun")}<p>Allow a new review of patch {patch_id} of {html.escape(repo)}. What was said of it so far stops counting.</p>'
                        f'<form method="post"><input type="hidden" name="repo" value="{html.escape(repo)}"><input type="hidden" name="patch_id" value="{patch_id}"><button>Allow the rerun</button></form>',
                        headers=_HEADERS)


async def allow_post(request: Request) -> Response:
    from starlette.concurrency import run_in_threadpool
    who = _owner(request)
    if not who or not await _from_own_page(request):
        return _say(403, "Only the board's owner, signed in on this board, may allow a rerun, from this board's own page.")
    raw = b""
    async for chunk in request.stream():
        raw += chunk
        if len(raw) > _BODY_MAX:
            return _say(413, "too large")
    form = {k: v[0] for k, v in parse_qs(raw.decode("utf-8", "replace")).items()}
    try:
        why = await run_in_threadpool(_rv.allow, form.get("repo", ""), form.get("patch_id", ""), who)
    except (_rv.Unreadable, OSError) as e:
        print(f"review verdicts: the allow was not written: {e.__class__.__name__}", file=sys.stderr, flush=True)
        return _say(503, "The allow could not be written.")
    if why:
        return _say(409, why)
    print(f"review verdicts: the owner allowed a rerun of patch {form['patch_id']}", file=sys.stderr, flush=True)
    return _say(200, "Allowed. The reviewer can record a new verdict for this patch.")


def register(mcp) -> None:
    mcp.custom_route("/review-verdicts/allow", methods=["GET"])(allow_page)
    mcp.custom_route("/review-verdicts/allow", methods=["POST"])(allow_post)
