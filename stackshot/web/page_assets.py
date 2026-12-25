"""page_assets.py (web): the pages' scripts and styles as files the browser keeps.

A page is drawn with its scripts and styles inline. On the way out, a `<script>` or `<style>` block whose whole text is one of the code's own constants becomes a link to `/static/<hash of the text>.js|css`,
which the browser keeps for a year. The list of those texts is built when the server starts, before any request, from module constants alone, so no page's data can reach such a file: a block the list
does not hold stays in the page. A style block that opens with the site's stylesheet (Board._css) and goes on with a page's own rules becomes the link and then the rules (a second link when those are listed too).
The files are behind the board's sign-in (`Cache-Control: private`: no shared cache holds them)."""
from __future__ import annotations

import hashlib
import json
import re

from starlette.requests import Request
from starlette.responses import PlainTextResponse, Response

from stackshot.core import behind_door_members as _door_members
from stackshot.core import config as _cfg
from stackshot.web import all_boards_view, i18n as _i18n, landing_live
from stackshot.web.auth import signin as _signin
from stackshot.web.ui import PREFIX, attach, brief_assets, colortool, explain, render as _render, render_chrome, render_css, render_js, send_js, under
from stackshot.web.ui import runners as _runners_page, search as _search_page

MIN_CHARS = 2000      # a smaller block costs more as a request of its own than as text in the page
_KINDS = {"script": ("js", "text/javascript; charset=utf-8"), "style": ("css", "text/css; charset=utf-8")}
_BLOCK = re.compile(r'<(script|style)((?: id="ssi")?)>(.*?)</\1>', re.S)
_CACHE = "private, max-age=31536000, immutable"

_names: dict[tuple[str, str], str] = {}      # (tag, the block's text) -> the file's name
_files: dict[str, tuple[bytes, str]] = {}      # the file's name -> (its bytes, its media type)
_sheets: list[str] = []      # the stylesheets a page's style block may open with, longest first


def _add(tag: str, text: str) -> None:
    if len(text) < MIN_CHARS or (tag, text) in _names:
        return
    ext, media = _KINDS[tag]
    data = text.encode("utf-8")
    name = f"{hashlib.sha256(data).hexdigest()[:12]}.{ext}"
    _names[(tag, text)] = name
    _files[name] = (data, media)


def _add_constant(value: str) -> None:
    """One constant: the blocks written inside it, or, for bare text, the text a page puts between the tags."""
    found = _BLOCK.findall(value)
    for tag, _, text in found:
        _add(tag, text)
    if not found:
        _add("script", value)
        _add("style", value)


def build() -> None:
    for module in (all_boards_view, brief_assets, colortool, explain, landing_live, render_chrome, render_css, render_js, _runners_page, _search_page, send_js):
        for value in list(vars(module).values()):
            if isinstance(value, str):
                _add_constant(value)
    # the texts a page composes from constants
    _add_constant(attach.bundle())
    _add_constant(landing_live.script())
    _add_constant(render_chrome._AUDIT_JS.replace(PREFIX + "/audit/", "/audit/") if PREFIX else render_chrome._AUDIT_JS)      # the `/` shell's form (render_chrome._audit_js)
    for path in (under("/runners.json"), "/runners.json"):      # the runners page's refresh script and its own rules (ui/runners.page_html)
        _add_constant(_runners_page.script(path, path + "?live=1"))
    _add("style", _runners_page._CSS + _runners_page._hosted_css())
    for lang in _i18n.available():      # the page scripts' words in each language (render_chrome.apply_lang)
        _add("script", "window.SSI=" + json.dumps(_i18n.js_table(lang)).replace("</", "<\\/") + ";")
    sheet = _render.Board._css(None)
    _add("style", sheet)
    from stackshot.web.routes.my_boards_links import rootward      # at the call: the route modules read the pages
    for tag, text in list(_names):      # the root's form of each block, which a page for someone who is no member of this board carries (my_boards_links.rootward)
        if (plain := rootward(text)) != text:
            _add(tag, plain)
    _sheets[:] = sorted({sheet, *(text for tag, text in _names if tag == "style")}, key=len, reverse=True)


def may_read(request: Request) -> bool:
    """Whether this request's own cookie opens the files: a person of this board, or one listed on any board (the `/` shell is drawn for them too)."""
    who = _signin._ui_signed_address(request)      # asked first: the guard logs a refusal for a person of another board, and a page's own file is none
    if who and _door_members.listed(who):
        return True
    return _signin._ui_guard(request) is None


def externalize(request: Request, resp):
    """`resp` with the listed blocks of a page turned into links. As it came when it is no page, when the page sets its own content policy for scripts or styles, when it is a fragment for a shell, or
    when this request could not then read the files (the sign-in's own pages)."""
    body = getattr(resp, "body", None)
    policy = str(getattr(resp, "headers", {}).get("content-security-policy") or "")
    if (getattr(resp, "status_code", 0) != 200 or not isinstance(body, (bytes, bytearray)) or not str(resp.headers.get("content-type") or "").startswith("text/html")
            or "content-encoding" in resp.headers or "etag" in resp.headers or "content-disposition" in resp.headers
            or any(word in policy for word in ("default-src", "script-src", "style-src", "sandbox"))
            or request.headers.get("x-sala-shell") or request.url.path.startswith("/ui/") or not may_read(request)):
        return resp
    own = bool(request.scope.get("board_own_address"))      # under the board's name the file is asked of the server that drew the page; at the root address, of the root

    def link(tag: str, name: str, mark: str = "") -> str:
        at = under(f"/static/{name}") if own else f"/static/{name}"
        return f'<script{mark} src="{at}"></script>' if tag == "script" else f'<link rel="stylesheet" href="{at}">'

    def swap(m: re.Match) -> str:
        tag, mark, text = m.groups()
        name = _names.get((tag, text))
        if name:
            return link(tag, name, mark)
        if tag == "style":
            for sheet in _sheets:
                if text.startswith(sheet):
                    rest = text[len(sheet):]
                    own_rules = _names.get((tag, rest))
                    return link(tag, _names[(tag, sheet)]) + (link(tag, own_rules) if own_rules else f"<style>{rest}</style>" if rest.strip() else "")
        return m.group(0)

    resp.body = _BLOCK.sub(swap, bytes(body).decode("utf-8")).encode("utf-8")
    resp.headers["content-length"] = str(len(resp.body))
    return resp


async def asset(request: Request) -> Response:
    """`GET /static/<hash>.js|css`."""
    if not may_read(request):
        return PlainTextResponse("signed out", status_code=401, headers={"Cache-Control": "no-store"})
    found = _files.get(request.path_params["name"])
    if found is None:
        return PlainTextResponse("not found", status_code=404, headers={"Cache-Control": "no-store"})
    return Response(found[0], media_type=found[1], headers={"Cache-Control": _CACHE, "X-Content-Type-Options": "nosniff"})


def register(mcp) -> None:
    build()
    mcp.custom_route("/static/{name}", methods=["GET"])(asset)
