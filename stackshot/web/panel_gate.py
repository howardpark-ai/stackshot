"""panel_gate.py (web): who a page's side panel is drawn for, asked on the way out of every page.

The panel is for an admin of the instance (web/auth/admin.py `is_machine_admin`: an admin of the board who also runs the main board), and, where the sessions relay is set up, only while that
admin has the Advanced setting on in the sessions app (web/sala_owner.py `advanced_on`). With no relay there is no such setting and the admin has the panel. Everyone else gets the page without the
panel, its header button and its blocks (ui/render_chrome.py `without_panel`): not hidden, not sent."""
from __future__ import annotations

from starlette.requests import Request
from starlette.responses import HTMLResponse, Response

from stackshot.web import sala_owner as _sala
from stackshot.web.auth import admin as _admin
from stackshot.web.auth import signin as _signin
from stackshot.web.ui import render_chrome as _chrome


async def shown(request: Request) -> bool:
    """Whether this request's person gets the side panel. A failure to tell is a no."""
    if not _admin.is_machine_admin(request):
        return False
    email = _signin._ui_email(request)
    return not email or await _sala.advanced_on(email) is not False


async def hidden(request: Request, resp: Response) -> bool:
    """Whether the panel is to be taken out of `resp`. Asked of a page that has one, so no other answer costs a call to the sessions app."""
    return request.method == "GET" and isinstance(resp, HTMLResponse) and b'id="panel' in resp.body and not await shown(request)


def strip(hide: bool, resp: Response) -> Response:
    """`resp` without the side panel when `hide`. A fragment has none of the panel's frame, and its audit cards stay."""
    if not hide or getattr(resp, "_ss_fragment", False):
        return resp
    resp.body = _chrome.without_panel(bytes(resp.body).decode("utf-8")).encode("utf-8")
    resp.headers["content-length"] = str(len(resp.body))
    return resp
