"""admin.py (web/auth): the admin's routes: the data behind the side panel's Machines, Runners, Anchor hub and Audit sections, which only the board's admin may read or start.

The admin is the person who runs the board (core/members.py `admins`: a member written `admin = true`, else the first member); not the owner of an item. The panel leaves those four sections
out of every other person's page, and the routes that feed them answer 403 to anyone else (a browser opening one of the two admin pages gets that refusal as a page with a way back), so hiding them is not the only wall. `guard` is `_ui_guard` first (signed out is the sign-in or the plain 401, as
on every page) and then this check; it returns None when the request may go on. A request with no sign-in on a board whose sign-in is left to the edge is the one member of a one-member board (the
admin) or, on a board of several, nobody the board can name (refused). Someone signed in who is no member of this board is never the admin."""
from __future__ import annotations

import re

from starlette.requests import Request
from starlette.responses import PlainTextResponse

from stackshot.core import frontdoor_identity as _ident, members as _members
from stackshot.web.auth import signin as _signin
from stackshot.service import member_scope as _scope

REFUSED = "refused: this is for the board's admin"


def is_admin(request: Request) -> bool:
    """Whether the request comes from an admin of the board."""
    email = _signin._ui_email(request)
    if email:
        return _members.is_admin_email(email)
    if _signin._ui_signed_in(request):      # signed in and no member of this board: never the unnamed viewer
        return False
    return (_signin._ui_open() or _signin._auth_mode() == "off") and _members.is_admin_viewer("")


def is_admin_caller(who: str) -> bool:
    """`is_admin` for a tool call, `who` being what `oauth._who` answered. An agent signed in by its key counts as the member it is listed as; one no member lists is the board's own and reads it whole.
    "" is a board with auth off: nobody signed in, as on the web."""
    if not who:
        return _members.is_admin_viewer("")
    if who.startswith(_ident.AGENT_LABEL):
        p = _members.agent_member(who.removeprefix(_ident.AGENT_LABEL))
        return p is None or p in _members.admins()
    p = _members.person_of_email(who) or next((p for p in _members.members() if p.declared and p.name == who), None)      # a front door's member with no address is answered by name
    return p is not None and p in _members.admins()


def guard(request: Request):
    """None when the request may use an admin route, else the answer: the sign-in's (signed out) or a 403 with no-store."""
    g = _signin._ui_guard(request)
    if g is not None:
        return g
    if is_admin(request):
        return None
    from stackshot.web.routes import my_boards as _mb      # at the call: the route modules read the sign-in and this
    if _mb.opens_a_page(request):      # a person opening the page: the refusal in the board's own look, with a way back
        return _mb.refusal_page(("adminonly.title", "adminonly.text"), 403)
    return PlainTextResponse(REFUSED, status_code=403, headers={"Cache-Control": "no-store"})


_MD_HIDDEN = ("Machines", "Anchor hub")      # board.md's sections that only the admin reads (the panel's Machines and Anchor hub; it prints no Runners or Audit text)
_MD_HEAD = re.compile(r" · machines: .*?(?= · rendered by |_?$)", re.M)
_MD_PROVISION = re.compile(r"^(## Your move\n\n)Provision needed for .*\n\n", re.M)      # the line leading Your move that names the boxes to provision: the admin's, as the Machines section is
_FENCE = re.compile(r"^ {0,3}(```|~~~)")


_MD_SESSION_LINK = re.compile(r" · \[open\]\(<[^>\n]*>\)")


def without_session_links(text: str) -> str:
    """board.md for who may open no session (member_scope): each agent's name stays, the `[open]` link after it goes."""
    return _MD_SESSION_LINK.sub("", text)


def may_open_sessions(request: Request) -> bool:
    """False for a signed-in member who is held to what is their own (member_scope.restricted)."""
    email = _signin._ui_email(request)
    return not (email and _scope.restricted(email))


def board_md_for(text: str, admin: bool) -> str:
    """board.md as one viewer may read it: whole for the admin; for anyone else without the Machines and Anchor hub sections (a section runs to the next `## ` heading outside a code fence) and without the head line's `machines:` part and the provisioning line under Your move."""
    if admin:
        return text
    out, hidden, fence = [], False, ""
    for ln in text.split("\n"):
        m = _FENCE.match(ln)
        if fence:
            if m and m.group(1) == fence: fence = ""
        elif m:
            fence = m.group(1)
        elif ln.startswith("## "):
            hidden = ln[3:].strip() in _MD_HIDDEN
        if not hidden:
            out.append(ln)
    res = _MD_PROVISION.sub(r"\1", _MD_HEAD.sub("", "\n".join(out), count=1), count=1)
    return res + "\n" if text.endswith("\n") and not res.endswith("\n") else res
