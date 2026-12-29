"""legacy_redirect.py (web): the old root addresses of a board that is served at /<name>/... ([web] path_prefix, or the board's stored address).

With the prefix on, a board's pages answer under it, and the addresses they had at the root (`/items/N`, `/closed`, `/projects/x`, ...) are kept as 302s to the same address under the prefix until
`[web] legacy_redirects` is turned off (read live), when they are a 404. The decision is pure and sits here; web/app.py BoardAddress asks it for each request it leaves to the root and
web/auth/signin.py `_safe_next` asks `moved` for a stale sign-in link. Only GET and HEAD move: a POST at the old address is answered as before. With no prefix nothing here runs.

`REDIRECTED` holds the first path segments of the root GET routes that are board pages. `EXEMPT` holds the others, each with why it stays at the root. tests/board_address_scenario.py reads the
route table of the app and fails on a GET route whose first segment is in neither, so a new root page cannot be added without choosing."""
from __future__ import annotations

import re
from typing import Any

from stackshot.model.ids import _ITEM_KEY

# The first segment of a root GET address that is a board page: it answers under the prefix too, so it moves there. (`/for-you` and `/mockup` have no GET route: a new one is added here with it.)
REDIRECTED = frozenset({"items", "closed", "projects", "search", "runners", "audits", "open", "landed", "routing", "canvas", "drive", "index.html"})

# The first segment of a root GET address that is not a board page, and why it stays where it is.
EXEMPT = {
    "": "the list of the person's boards (web/routes/my_boards.py), the root address on purpose",
    "boards": "the list's own address",
    "sessions": "the sessions manager's pages, passed through to it for the board's owner (web/routes/sessions_proxy.py)",
    "mcp": "the machines' route", "client": "the machines' routes", "keys": "the machines' routes", "frontdoor": "the front door's check",
    ".well-known": "the discovery documents", "authorize": "the OAuth routes", "token": "the OAuth routes", "register": "the OAuth routes", "consent": "the OAuth routes",
    "auth": "the OAuth routes", "join": "the invitation page", "verify": "the front door's check", "login": "the sign-in", "ui": "the sign-in",
    "healthz": "the health check", "render-stamp": "the render stamp of the root board", "answer-tokens": "a script's data route", "colors": "a script's data route",
    "app-signin": "the sala app's pass-through address (docs/front-door/296-the-sala-app-sign-in-and-update.md)", "app-update": "the sala app's pass-through address (docs/front-door/296-the-sala-app-sign-in-and-update.md)",
    "shell": "the way into a person's own shell (web/routes/user_shell.py), served at the root address alone; it never had another address",
    "api": "the sala app's root calls, 404 but for two POSTs (docs/front-door/297-the-sala-app-root-calls-and-uploads.md)",
    "chat": "a push url's address, redirected into /sessions/ (docs/front-door/298-the-sala-app-session-at-the-root.md)", "s": "a push url's address, redirected into /sessions/ (docs/front-door/298-the-sala-app-session-at-the-root.md)",
    **dict.fromkeys(("overview", "machines", "usage", "new", "side", "find", "harness", "board", "jobs", "lane"), "the sessions manager's page at the root with chat_at_root (web/routes/sessions_proxy.py), else what the catch-all answers"),
    "audit": "the audit's status route", "runners.json": "a data file", "search.json": "a data file (the search of every board the person is on)", "fragment-routes.json": "a data file (the shell's list of fragment pages)", "open-counts.json": "a data file (the count feed of the Open items page)", "prefs": "a script's route",
    "files": "static file", "static": "static file", "fonts": "static file", "favicon.svg": "static file", "manifest.webmanifest": "static file", "apple-touch-icon.png": "static file",
    "not-set-up": "the two-line page a session app screen's menu row opens for a member without that app (web/routes/member_menu.py); it never had another address",
    "signins": "the page a person registers the sign-ins of their scheduled jobs on (web/routes/signins.py); it never had another address",
}


def first_segment(path: str) -> str:
    return path[1:].split("/", 1)[0] if path.startswith("/") else ""


def is_page(path: str) -> bool:
    """True when `path` (a root address, no query) is a board page that has an address under the prefix."""
    first = first_segment(path)
    if first in REDIRECTED:
        return True
    from stackshot.core import config as _cfg
    return bool(first) and "/" in path[1:] and first.lower() in {d.split("/", 1)[0].lower() for d in _cfg.page_dirs()}      # /<page dir>/<slug>


def names_boards(query: str) -> bool:
    """Whether a `/closed` query names a board: some `board=` value that is not blank. The one rule of the shell's Closed address, asked by `shell_page` (what stays at the root) and by `closed_redirect` /
    `landed_page` (what the shell serves), so they cannot disagree: a blank `board=` names none."""
    from urllib.parse import parse_qs
    return any(parse_qs(query).get("board") or [])


SHELL_VIEWS = frozenset({"/closed", "/audits", "/runners", "/projects", "/open", "/canvas"})      # the views that the `/` shell draws, each at its own root address (web/routes/my_boards.py `own_view`); `/projects` and `/canvas` with `?board=<name>`, the account's views plain
ACCOUNT_VIEWS = frozenset({"/closed", "/audits", "/runners"})      # the account's own views: each stands at its plain root address with no board picked (`/closed` also with `?board=` for a subset); an old link to one with a board, or under `/<board>`, lands on the plain page


def is_project_page(path: str) -> bool:
    """True for a project's page at its one address, `/<page dir>/<slug>` (`/projects/x`, `/infra/x/sub`): not the `.html` or trailing-slash forms, which move on to it."""
    import re
    from stackshot.core import config as _cfg
    key = path[1:]
    return bool(key) and not key.endswith((".html", "/")) and ".." not in key and re.fullmatch(_cfg.page_dirs_re() + r"/[\w./-]+", key) is not None


def shell_page(path: str, query: str) -> bool:
    """True for the account's views `/closed`, `/audits` and `/runners` (plain: no board picked; `/closed` also with `?board=...` for a subset) and for `/projects` or a project's page (`/projects/x`) with `?board=...`, on a server that offers the `/` shell
    (routes/my_boards.py): the shell's own address of the view, which stays at the root (the board's `/<name><path>` redirects to it, so it must never redirect back). Only the account's views stand without a board in their query."""
    if (path not in SHELL_VIEWS and not is_project_page(path)) or (path not in ACCOUNT_VIEWS and not names_boards(query)):
        return False
    from stackshot.web.routes import my_boards as _mb
    return _mb.enabled()


def enabled() -> bool:
    from stackshot.core import config as _cfg
    return _cfg.web_legacy_redirects()


_DATA = frozenset({"answer-frame", "files", "raw", "revision"})      # the subpaths of an item or canvas that serve data to a frame or a script: they have no shell page, so an old link keeps its move under the prefix


def refused(path: str, query: str) -> bool:
    """True for an old root item address (`/items/<key>`, `.html`, `/brief` or a closing `/`) on a server that offers the `/` shell: it names no board, so this table neither moves it nor drops it on `/`; the item's route
    answers it and sends it to the item's one address, `/<board>/items/<key>`."""
    from stackshot.web.routes import my_boards as _mb
    return _mb.enabled() and not names_boards(query) and re.fullmatch(r"/items/[^/]+?(?:\.html|/brief)?/?", path) is not None


def bare_home(path: str, query: str) -> str | None:
    """Where an old root page address that names no board goes on a server that offers the `/` shell: `/` (every board), `/closed` (with its query) for `/landed`; None where the shell is off, the query names a board (the
    old move under the prefix keeps it) or the path is a data subpath. A redirect never picks the board the server holds: the person chooses it at `/`. An item's address is not moved here (`refused`)."""
    from stackshot.web.routes import my_boards as _mb
    if not _mb.enabled() or names_boards(query) or _DATA & set(path.split("/")):
        return None
    return "/closed" + ("?" + query if query else "") if path == "/landed" else "/"


def hides(prefix: str, where: str, query: str) -> bool:
    """Whether `where`, where an old root address moves, must not be told to someone not let in: it starts with the board's name, on a server that offers the `/` shell, and the query does not already name
    this board and no other (`?board=<name>`: an asker who wrote the name is told nothing by it). Such a person is sent to the sign-in for the address as asked, which comes back to it and is moved then.
    The one rule of that: web/app.py BoardAddress asks it for the sign-in's way back and `moved` for a stale sign-in link."""
    from urllib.parse import parse_qs
    from stackshot.web.routes import my_boards as _mb
    if not where.startswith(prefix + "/") or not _mb.enabled():
        return False
    return {n for v in parse_qs(query).get("board") or [] for n in v.split(",") if n} != {prefix[1:]}


def moved(prefix: str, address: str) -> str | None:
    """The address under `prefix` for an old root address (path, with its query and fragment as written), or None when it is no old page address or the switch is off."""
    if not prefix or not enabled():
        return None
    path = address.split("?", 1)[0].split("#", 1)[0]
    query = address.partition("?")[2].split("#", 1)[0]
    if not is_page(path) or shell_page(path, query) or refused(path, query):
        return None
    if (home := bare_home(path, query)) is not None:
        return home
    new = prefix + "/" + address[len("/index.html"):] if path == "/index.html" else prefix + address      # the old home goes straight to the clean address `<prefix>/`
    return None if hides(prefix, new, query) else new


def target(scope: dict[str, Any], prefix: str) -> str | None:
    """The Location of a GET or HEAD for an old root page address, or None when the request is none (another method, not a page, an address no browser sends). The path is kept as it was written (`raw_path`), with its query."""
    if scope.get("method") not in ("GET", "HEAD"):
        return None
    path = str(scope.get("path") or "")
    raw = bytes(scope.get("raw_path") or b"").split(b"?", 1)[0].decode("latin-1") or path
    if path.startswith("//") or not is_page(path) or not raw.startswith("/") or not raw.isascii() or not raw.isprintable() or " " in raw:
        return None
    query = bytes(scope.get("query_string") or b"").decode("latin-1")
    if shell_page(path, query) or refused(path, query):
        return None
    if (home := bare_home(path, query)) is not None:      # no board named: every board, never this server's
        return home
    if path == "/index.html":      # the old home goes straight to the clean address `<prefix>/`, one hop (BoardAddress sends `<prefix>/index.html` there too)
        return prefix + "/" + ("?" + query if query else "")
    return prefix + raw + ("?" + query if query else "")
