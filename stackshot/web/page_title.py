"""page_title.py (web): the one place a page's tab title and icon are made.

A page of no board is "<page> - stackshot"; a page of a board is "<page> - <board> - stackshot". An item, a brief and a canvas give their id and title as <page>, and a board's home has no page name of its
own ("<board> - stackshot"). Every page that answers HTML puts `head()` (or, for a page a library drew, `restamp()`) in its <head>; tests/page_titles_scenario.py walks the route table and fails on any other."""
from __future__ import annotations

import base64
import html
import re

from stackshot.core import behind_door_members as _bdm
from stackshot.core import config as _cfg
from stackshot.web.asset_urls import ICON_DIR, icon_href

SITE = "stackshot"

_TITLE = re.compile(r"<title>(.*?)</title>", re.S | re.I)
_H1 = re.compile(r"<h1[^>]*>(.*?)</h1>", re.S | re.I)
_ICON = re.compile(r"""<link\b[^>]*\brel=["'](?:shortcut )?icon["'][^>]*>""", re.I)


def title(page: str = "", board: str = "") -> str:
    """The title text (not escaped). `board` is "" for a page of no board; `page` is "" for a board's home."""
    return " - ".join(part for part in (page, board, SITE) if part)


def board_name() -> str:
    """The board of the page being drawn, as a title names it: the one the request names (routes/my_boards_links.py `page_board`), "" for a request that names none or another on a server with the `/` shell.
    A server with no shell and no name of its own for the board gives the instance's configured title or name. "" too when that is the product's own word, which the ending already says."""
    from stackshot.web.routes import my_boards_links as _links      # at the call: it imports the page renderers, which import this module
    name = _links.page_board()
    if not name and not _links.enabled():
        name = str(_cfg.get("instance", "title") or _cfg.get("instance", "name") or "").removeprefix(_bdm.SITE_PREFIX)
    return "" if name == SITE else name


def head(page: str = "", board: str = "", inline: bool = False) -> str:
    """The <title> and the icon link of a page, escaped. `inline`: the icon travels inside the page, for a page that may be sent under a policy that loads no file (web/canvas_guard.py, which covers a refusal too)."""
    href = "data:image/svg+xml;base64," + base64.b64encode((ICON_DIR / "favicon.svg").read_bytes()).decode("ascii") if inline else icon_href("favicon.svg")
    return f'<title>{html.escape(title(page, board))}</title><link rel="icon" href="{href}" type="image/svg+xml">'


def restamp(page: str) -> str:
    """A page a library drew, with its own title (with none, its first heading) kept as the page's name, ours around it, and our icon in place of any of its own."""
    m = _TITLE.search(page)
    if m is None:      # an error page of the library is a heading and a sentence, no <head> at all
        h = _H1.search(page)
        name = html.unescape(re.sub(r"<[^>]*>", "", h.group(1))).strip() if h else ""
        return f'<!doctype html><head><meta charset="utf-8">{head(name)}</head>{page}'
    name = html.unescape(m.group(1)).strip()
    if name == SITE or name.endswith(" - " + SITE):      # already one of ours (web/auth/app_accounts.py)
        return page
    page = _ICON.sub("", page)
    return _TITLE.sub(lambda _m: head(name), page, count=1)


def restamped(app):
    """The ASGI app `app`, a library's route, with every HTML page it answers restamped. Any other answer passes through as it is sent."""
    async def wrapped(scope, receive, send):
        if scope["type"] != "http":
            return await app(scope, receive, send)
        start: dict = {}
        body = bytearray()

        async def held(message):
            if message["type"] == "http.response.start":
                if any(k.lower() == b"content-type" and v.lower().startswith(b"text/html") for k, v in message["headers"]):
                    start.update(message)
                    return
            elif start and message["type"] == "http.response.body":
                body.extend(message.get("body", b""))
                if message.get("more_body"):
                    return
                out = restamp(body.decode("utf-8", "replace")).encode("utf-8")
                start["headers"] = [(k, v) for k, v in start["headers"] if k.lower() != b"content-length"] + [(b"content-length", str(len(out)).encode())]
                await send(start)
                message = {"type": "http.response.body", "body": out}
            await send(message)

        await app(scope, receive, held)
    return wrapped
