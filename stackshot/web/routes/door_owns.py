"""door_owns.py (web/routes): `GET /frontdoor/owns?item=<id>&to=<recipient>`, the question the front door asks each board a caller is on when a call names no board and the caller is on several (frontdoor/infer.py).

The answer is `{"item": bool|null, "to": bool|null}`, null for a parameter that was not asked:
  * item: the id is written in this board's own letter form, `<letter><n>` or `<letter>#<n>`, where the letter is this board's `[github] issues_letter` or `local_letter`. A bare number and `<board name>#N` fit every board
    and are never claimed here (the front door reads a qualified id by its name, and leaves a bare number to the refusal that names the choices);
  * to: the recipient is a session of this board's registry (id, name or alias) or a project page of its registry.
The route has the checks of `home-rows` (`door_home.member_of`: the signed identity, the board's bearer, a listed member) and reads and writes nothing else. Only on a board that checks a front door's identity."""
from __future__ import annotations

import re
import sys
from typing import Any

from starlette.requests import Request
from starlette.responses import JSONResponse, Response

from stackshot.anchors import anchors as _anc
from stackshot.core import behind_door_settings as _door_settings
from stackshot.core import config as _cfg
from stackshot.core import members as _members
from stackshot.fleet import sessions_registry as _sr
from stackshot.github import ghsync as _gh
from stackshot.projects import projects as _prj
from stackshot.service import member_scope as _scope
from stackshot.web.routes import door_home as _home

PATH = "/frontdoor/owns"
_MAX = 200      # longest value read; anything longer is no id and no name


def owns_item(item: str) -> bool:
    """Whether `item` is an id in the letter form of this board (see the module)."""
    t = str(item or "").strip().lower().replace("\x23", "", 1)
    return len(t) > 1 and t[1:].isascii() and t[1:].isdigit() and t[0] in (_gh.letter(), _gh.local_letter())


def owns_recipient(to: str, member: str = "") -> bool:
    """Whether `to` names a session of this board's registry or a project page of it. To a member who is no admin of the instance, only this board's own sessions count
    (member_scope): the registry holds every board's, and the answer must not say which exist."""
    to = str(to or "").strip()
    if not to:
        return False
    key = _prj.to_key(to).rstrip("/").removesuffix(".md")
    if re.match(_cfg.page_dirs_re() + "/", key):
        return key in _anc.registry()
    person = next((p for p in _members.members() if p.name == member), None)
    who = person.emails[0] if person and person.emails else member      # the name the rest of the board knows the caller by (oauth._who)
    return _sr.resolve(to) is not None and (not _scope.restricted(who) or _scope.own(to, who))


def make(mcp: Any):
    async def owns(request: Request) -> Response:
        try:
            who, refused = await _home.member_of(mcp, request)
            if refused is not None:
                return refused
            q = request.query_params
            item, to = q.get("item"), q.get("to")
            if any(v is not None and len(v) > _MAX for v in (item, to)):
                return JSONResponse({"error": "too_long"}, status_code=400, headers=_home._NO_STORE)
            return JSONResponse({"item": None if item is None else owns_item(item), "to": None if to is None else owns_recipient(to, who)}, headers=_home._NO_STORE)
        except Exception as e:  # noqa: BLE001  (a read that failed says so and nothing more)
            print(f"owns read failed: {e.__class__.__name__}", file=sys.stderr, flush=True)
            return JSONResponse({"error": "unavailable"}, status_code=503, headers=_home._NO_STORE)
    return owns


def register(mcp: Any) -> None:
    """Add the route when this board checks a front door's identity; any other board has no such route."""
    if not _door_settings.settings().identity:
        return
    mcp.custom_route(PATH, methods=["GET"])(make(mcp))
