"""app_origin.py (web): the one check every write of the board's own pages makes, "did this come from the board's own page", with the app's address counted in.

    if not await from_own_page(request): refuse with 403

The board's pages post from `[auth] base_url` or `[instance] board_url` (`answers._answer_same_origin`). The Android app shows the same pages from another address, whose Origin (or Referer) the
operator lists in `[sala_app] origins` (full https origins, exact match, none by default). Such an origin is accepted only for a request the server already takes as the owner's: it carries a sala
app cookie that sala vouches for (`sala_owner.verify`, the cached verdict) and whose address is an admin's (`members.is_admin_email`), with `[sala_app]` on. The Host header is never read (a tunnel
may rewrite it). No Origin and no Referer, `null`, an origin not listed, `http://`, and a listed origin with no valid app cookie are refused as before.
"""
from __future__ import annotations

from starlette.requests import Request

from stackshot.core import members as _members
from stackshot.core import sala_app_config as _conf
from stackshot.web import sala_owner as _sala
from stackshot.web.answers import _answer_same_origin, _origin_of


def _listed(request: Request, origins: tuple[str, ...]) -> bool:
    got = str(request.headers.get("origin") or "").strip()
    if got:
        return got != "null" and _origin_of(got) in origins
    return _origin_of(request.headers.get("referer") or "") in origins


async def from_own_page(request: Request) -> bool:
    """True when the POST came from the board's own page: from its configured address, or from a listed app origin with a valid app cookie (see the module's text)."""
    if _answer_same_origin(request):
        return True
    conf = _conf.settings()
    if not conf.enabled or not conf.origins or not _listed(request, conf.origins):
        return False
    cookie = _sala.cookie_of(request)
    if not cookie:
        return False
    verdict = await _sala.verify(cookie)
    return verdict.kind == "ok" and _members.is_admin_email(verdict.email)
