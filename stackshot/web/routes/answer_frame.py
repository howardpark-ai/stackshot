"""answer_frame.py: the route of GET /items/{key}/answer-frame, one item's answer block for another site of the instance to show in a frame (docs/answer-frame.md; the page itself is ui/answer_frame.py).

It exists only for a viewer who has set origins of their own (uiprefs frame_origins, POST /prefs/frame-origins); with none the address is answered by the board's catch-all, as a path no route has. Its answers, and no
other route's, say who may frame them (Content-Security-Policy: frame-ancestors) and so leave out the X-Frame-Options every other answer gets (web/frame_guard.py). Who may answer is not
decided here: the form posts to the item's own answer route (routes/answers.py) with its own gates. A GET writes nothing.

`register(mcp)` adds the route to the server's `mcp`; it goes before the catch-all."""
from __future__ import annotations

import datetime as dt
import logging
import math
import re
import sys
import time

from starlette.concurrency import run_in_threadpool
from starlette.requests import Request
from starlette.responses import PlainTextResponse, Response

from stackshot.core import config as _cfg, members as _members, sala_app_config as _sala_app, store as _store
from stackshot.model.ids import _ITEM_KEY, _item_gid
from stackshot.web import i18n as _i18n
from stackshot.web.answers import _answer_token
from stackshot.web import uiprefs as _uiprefs
from stackshot.web.auth import signin as _signin
from stackshot.web.board_home import viewer as _viewer
from stackshot.web.routes.board_pages import site_file
from stackshot.web.ui import under


LOG = logging.getLogger("stackshot.answer_frame")
_APP_TOKEN = re.compile(r"(?<![\w./-])([A-Za-z][A-Za-z0-9._-]{0,30}/[0-9][A-Za-z0-9.]{0,15})")
_ENGINE = frozenset({"mozilla", "applewebkit", "khtml", "gecko", "chrome", "chromium", "safari", "version", "mobile", "firefox", "edg", "edge", "edga", "edgios", "opr", "crios", "fxios", "samsungbrowser", "build"})


def app_token(ua: str) -> str:
    """The short app token of a User-Agent, never the string: the first `name/version` token that is not a browser engine's own (`salaapp/1.2`), else `webview` (an Android web view or an iOS web view with no app token),
    `browser` (any other Mozilla-style agent) or `none` (no User-Agent, or one of no known shape)."""
    ua = str(ua or "")[:512]
    for m in _APP_TOKEN.finditer(ua):
        if m.group(1).split("/", 1)[0].lower() not in _ENGINE:
            return m.group(1)
    if not ua.strip():
        return "none"
    if "; wv)" in ua or (re.search(r"\bMobile/\w+\s*$", ua) and "Safari/" not in ua):
        return "webview"
    return "browser" if "mozilla/" in ua.lower() else "none"


def _log(raw: str, state: str, request: Request) -> None:
    """One line per request to the frame: `answer_frame ts=<UTC ISO> item=<key> state=<state> app=<token>`, on the `stackshot.answer_frame` logger's standard error (the server's journal). The state is open, answered, changed, closed,
    signed_out (no board sign-in), not_set_up (signed in with no frame origins: the catch-all answers) or bad_key. Nothing else of the request is written: no question text, cookie, query string, header or name. Never raises."""
    try:
        if not LOG.handlers:
            h = logging.StreamHandler(sys.stderr)
            h.setFormatter(logging.Formatter("%(message)s"))
            LOG.addHandler(h); LOG.setLevel(logging.INFO); LOG.propagate = False
        item = raw if re.fullmatch(_ITEM_KEY, raw) else "-"
        ts = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        LOG.info("answer_frame ts=%s item=%s state=%s app=%s", ts, item, state, app_token(request.headers.get("user-agent", "")))
    except Exception:  # noqa: BLE001  — a line lost is not a request failed
        pass


def frame_parents(email: str) -> list[str]:
    """The origins that may hold this person's frame: their own list, and for an admin who has one, the app's (`[sala_app] origins`): the app shows its pages from those, and an admin's sala app
    session is what the board takes a write from there with (web/app_origin.py). With no list of their own there is no frame, so the app's origins add nothing."""
    own = _uiprefs.frame_origins_of(email)
    app = _sala_app.settings()
    if not own or not app.enabled or not _members.is_admin_email(email):
        return own
    return list(dict.fromkeys(own + [o for o in map(_cfg.frame_origin, app.origins) if o]))


def _headers(origins: list[str]) -> dict[str, str]:
    """The frame page's headers. `origins` are validated ones (core/config.py frame_origin, from frame_parents): nothing else is ever written into the header. The answer depends on who asks, so it varies by cookie."""
    return {"Content-Security-Policy": "frame-ancestors 'self' " + " ".join(origins), "Cache-Control": "no-store", "Vary": "Cookie", "X-Content-Type-Options": "nosniff"}


def _since(v: str) -> float | None:
    """The time the frame reads against (ui/answer_frame.py state_of), None when it sends none; a value that is no time counts as never (no recorded answer is newer than it)."""
    if not v:
        return None
    try:
        x = float(v)
    except ValueError:
        return math.inf
    return x if math.isfinite(x) else math.inf


def _draw(raw: str, email: str, lang: str, theme: str, origins: list[str], was: str, since: str) -> tuple[str, int, str]:
    """(the page, its status, its state). The route answers only a signed-in person with a setting of their own."""
    from stackshot.web.ui import answer_frame as frame, item_words, render
    common = {"key": raw, "origins": origins, "lang": lang, "theme": theme, "drawn": time.time()}      # the time is taken before the store is read: an answer recorded after it is newer than this drawing
    with _i18n.use(lang):
        gid = _item_gid(raw)
        board = render.Board(str(_store.STORE)) if gid else None
        try:
            r = board.item(gid) if board else None
        except KeyError:
            r = None
        if r is None:
            home = under("/")
            return frame.page(frame.closed_body(home), state="closed", href=home, **common), 404, "closed"
        with item_words.drawing(r):      # the item's words in the frame's language, as its page draws them
            state, what = frame.state_of(board, r, _answer_token(email, gid), was, _since(since), member=_viewer())
            body = frame.item_body(board, r, state, what, member=_viewer())
        return frame.page(body, state=state, href=render.id_href(gid), ref=render.question_ref(r) if state == "open" else "", channel=gid, **common), 200, state


async def answer_frame(request: Request):
    raw = str(request.path_params.get("key") or "")
    email = _signin._ui_email(request)
    origins = frame_parents(email)      # read on every request
    if not origins:      # not set up: no such page. The catch-all answers, with its own sign-in and 404, as it did before the route was there
        _log(raw, "not_set_up" if email else "signed_out", request)
        request.scope["path_params"] = {"name": f"items/{raw}/answer-frame"}
        return await site_file(request)
    if not re.fullmatch(_ITEM_KEY, raw):
        _log(raw, "bad_key", request)
        return PlainTextResponse("no such item", status_code=404)
    q = request.query_params
    lang = str(q.get("lang") or "")
    if lang not in _i18n.available():
        lang = _i18n.current()
    from stackshot.web.ui import item_words
    with item_words.reading(request.cookies):      # an item switched to its original on its page is read so here too; the thread takes the context along
        page, status, state = await run_in_threadpool(_draw, raw, email, lang, str(q.get("theme") or ""), origins, str(q.get("was") or ""), str(q.get("since") or ""))
    _log(raw, state, request)
    return Response(page, status_code=status, media_type="text/html", headers=_headers(origins))


def register(mcp) -> None:
    mcp.custom_route("/items/{key}/answer-frame", methods=["GET"])(answer_frame)
