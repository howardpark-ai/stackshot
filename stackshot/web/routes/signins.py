"""signins.py (web/routes): `GET /signins` and `POST /signins`, where a signed-in person registers the sign-ins their scheduled jobs name.

The page lists the walls the person registers (registry/jobs.py `walls`: their own jobs, and the operations jobs of a board they own) and one box per sign-in name. A value goes from the form to
the store command of the wall's machine (service/jobs.py `register_sign_in`) and nowhere else: no database, no file, no log and no answer holds it, and no route returns it. With no
`[job_walls.store]` in the config, on a board with no sign-in of its own, and to a render cookie (which is no person's visit) there is no such page."""
from __future__ import annotations

import html
from urllib.parse import parse_qs

from starlette.requests import Request
from starlette.responses import HTMLResponse, PlainTextResponse, RedirectResponse, Response

from stackshot.core import boards as _boards
from stackshot.core import timing as _timing
from stackshot.service import jobs as _jobs
from stackshot.web import app_origin as _origin
from stackshot.web import i18n as _i18n
from stackshot.web import uiprefs as _uiprefs
from stackshot.web.auth import render_cookie as _render
from stackshot.web.auth import signin as _signin
from stackshot.web.routes import my_boards as _mb
from stackshot.web.routes import my_boards_links as _links
from stackshot.web.ui import explain as _xp

_NO_STORE = {"Cache-Control": "no-store"}
BODY_MAX = 4 * _jobs.VALUE_MAX      # a urlencoded byte is up to three, plus the form's other fields
# why a save was refused -> (the status, the words); "read" has no words here: the page that cannot read the record says so itself
_REFUSED = {"value": (400, "signins.refused.value"), "wall": (403, "signins.refused.wall"), "store": (503, "signins.refused.store"), "read": (503, "")}
_CSS = ("<style>.signin textarea{display:block;box-sizing:border-box;width:100%;max-width:34rem;margin:4px 0 8px;font:inherit}"
        ".signin{margin:0 0 20px}</style>")


def _off(request: Request) -> bool:
    return not _jobs.storing() or _signin._ui_open() or _signin._auth_mode() == "off" or bool(request.scope.get(_render.MARK))


def _words(key: str, **fields: str) -> str:
    return html.escape(_i18n.t(key, **fields))


def _wall(wall: dict) -> str:
    board = _boards.address_of(wall["board"]) or wall["board"]
    heading = _words("signins.yours" if wall["member"] else "signins.operations", board=board, machine=wall["machine"])
    out = [f"<h2>{heading}</h2>"]
    if not wall["open"]:
        names = "".join(f"<li>{html.escape(n)}</li>" for n in wall["sign_ins"])
        return "".join(out) + f"<p>{_words('signins.closed')}</p><ul>{names}</ul>"
    for name in wall["sign_ins"]:
        fields = {"machine": wall["machine"], "board": wall["board"], "member": wall["member"] or "", "name": name}
        hidden = "".join(f'<input type="hidden" name="{k}" value="{html.escape(v)}">' for k, v in fields.items())
        out.append(f'<form class="signin" method="post" action="signins">{hidden}<label>{_words("signins.value", name=name)}'
                   '<textarea name="value" rows="2" required autocomplete="off" autocapitalize="off" autocorrect="off" spellcheck="false"></textarea></label>'
                   f'<button type="submit">{_words("signins.save")}</button></form>')
    return "".join(out)


def _draw(who: str, mine: bool, said: str) -> str:
    """The page for the person at `who`, `mine` when they are a member of this server's board; `said`: what a save just came to, "saved" or a refusal's reason, "" for none."""
    from stackshot.web.ui import render as R
    walls = _jobs.walls(who)
    title = _words("signins.title")
    head, _board_drawn = _mb._head(title)
    frame = (R._frame_open(pinned=False)
             + f'<header class="top"><div class="hbar"><p class="site"><a href="{R._landing()}"><img class="logo" src="{R.icon_href("favicon.svg")}" alt="" aria-hidden="true">stackshot</a></p></div></header>')
    if not mine:      # no member of this server's board: its address is in no address of the page
        head, frame = _links.rootward(head), _links.rootward(frame)
    body = [_CSS, _xp.head(f"<h1>{title}</h1>", _xp.explain("signins", _i18n.t("signins.about"), _i18n.t("signins.title")))]
    if said == "saved":
        body.append(f'<p role="status">{_words("signins.saved")}</p>')
    elif _REFUSED.get(said, (0, ""))[1]:
        body.append(f'<p role="alert">{_words(_REFUSED[said][1])}</p>')
    if walls is None:
        body.append(f'<p role="alert">{_words("signins.refused.read")}</p>')
    else:
        body.append("".join(_wall(w) for w in walls) or f"<p>{_words('signins.none')}</p>")
    return head + frame + "".join(body) + "</main></div>" + R._THEME_JS + _xp.SCRIPT + "</body></html>"


async def _answer(request: Request, who: str, said: str, status: int = 200) -> Response:
    return HTMLResponse(await _timing.in_thread(_draw, who, bool(_signin._ui_email(request)), said), status_code=status, headers=_NO_STORE)


async def show(request: Request) -> Response:
    if _off(request):
        return _mb.refused(request, missing=True, headers=_NO_STORE)
    who = _signin._ui_person(request)
    if not who:
        return _signin._ui_guard(request) or _mb.refused(request, missing=True, headers=_NO_STORE)
    return await _answer(request, who, "saved" if request.query_params.get("saved") else "")


async def _body(request: Request) -> bytes | None:
    """The request's body, or None when it is longer than a form of one value can be (read no further)."""
    got = b""
    async for chunk in request.stream():
        got += chunk
        if len(got) > BODY_MAX:
            return None
    return got


async def save(request: Request) -> Response:
    if _off(request):
        return _mb.refused(request, missing=True, headers=_NO_STORE)
    who = _signin._ui_person(request)
    if not who:
        return PlainTextResponse("sign in first", status_code=403, headers=_NO_STORE)
    # a refused save answers with the page, and the server reads a person's language for a GET alone: set here, and kept on the request for what is put around the page
    request.state.ui_lang = _i18n.norm(_uiprefs.lang_of(who))
    _i18n.set_current(request.state.ui_lang)      # the server's wrapper puts the language back after the handler
    if not await _origin.from_own_page(request):
        return PlainTextResponse("this form is sent from the board's own page only", status_code=403, headers=_NO_STORE)
    if str(request.headers.get("content-type") or "").split(";")[0].strip().lower() != "application/x-www-form-urlencoded":
        return PlainTextResponse("send the page's form", status_code=415, headers=_NO_STORE)
    raw = await _body(request)
    if raw is None:
        return PlainTextResponse("too long", status_code=413, headers=_NO_STORE)
    form = {k: v[0] for k, v in parse_qs(raw.decode("utf-8", "replace"), keep_blank_values=True).items()}
    why = await _timing.in_thread(_jobs.register_sign_in, who, *(form.get(k, "") for k in ("machine", "board", "member", "name", "value")))
    if why:
        return await _answer(request, who, why, _REFUSED[why][0])
    return RedirectResponse("signins?saved=1", status_code=303, headers=_NO_STORE)      # relative: the same page under the board's address and at the root


def register(mcp) -> None:
    mcp.custom_route("/signins", methods=["GET"])(show)      # literal paths and methods: tests/read_only_scenario.py reads each route's declared methods from these lines
    mcp.custom_route("/signins", methods=["POST"])(save)
