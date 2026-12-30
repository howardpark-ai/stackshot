"""ui — the board's web pages, at the root address ("/", "/items/<id>", "/closed", "/projects", "/search", "/runners", "/audits", a project's page), served by the server from the store, behind the sign-in.

The page markup, style and scripts live here (most scripts and style sheets as files in ui/static/, loaded with asset()): ui/render.py and the ui/render_*.py modules (the home, an item page, a project page, Projects, Closed, Audits), the page half of search (ui/search.py) and of runners
(ui/runners.py), ui/kit.py (the state words, the one row every list draws, the type scale) and ui/releasing.py (which pull requests are in the release script's queue).

What the pages share with the rest of the server: the data and logic modules (home, itempage, landed, model, states, fleet, config, ...), search.py's index, runners.py's snapshot
and switch, web/render.py's text renderer (markdown and brief, drawn in web/board_text.py) and address helpers, the icons and the font (their addresses: web/asset_urls.py), the manifest (static files at their root addresses), and the server's write routes: a form or
fetch on a page posts to the handler, which redirects back to the page.

PREFIX is the one place the path is named. It is empty unless [web] path_prefix names the board ("/<name>"): every link, form action, redirect target and fetch address a page carries goes
through under(), so with it empty an address of a page is the bare root address, and with it set the same address starts with the board's name. Shared static files keep their root addresses (/favicon.svg, /fonts/..., /manifest.webmanifest, /apple-touch-icon.png).
"""
from pathlib import Path

from stackshot.core import config as _cfg

PREFIX = _cfg.path_prefix()      # "" (the root address, as ever) or "/<name>"; read once, at import (RESTART_ONLY: web.path_prefix)


def under(path: str) -> str:
    """An app address under the prefix: under("/") is "/", under("/closed") is "/closed", under("/items/<n>") is "/items/<n>"."""
    return PREFIX + (path if path.startswith("/") else "/" + path)


def asset(name: str) -> str:
    """The text of ui/static/<name>, a page's script or stylesheet. Read once, at the import of the module that names it (units/restart-map.toml restarts the server for a change)."""
    return (Path(__file__).parent / "static" / name).read_text(encoding="utf-8")


def joined_asset(name: str) -> str:
    """asset(name) with its line breaks taken out, for a text a page carries as one line. The file's lines only make it readable, so it takes no `//` comment."""
    return asset(name).replace("\n", "")
