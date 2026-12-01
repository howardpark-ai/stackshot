"""board_names.py: the rule a board's name must pass, because the name becomes the first segment of the board's web address (`/<name>/items/N`).

    valid(name)   → the reason the name is refused, or None when it can be a board's name
    NAME          → the rule as regex text, the one grammar a pattern builds on when it reads a board's name (an item id is <name>#N)
    id_names()    → the words an item id of this board may start with before the #: "board", and this board's own name when it has one
    id_word()     → id_names() as a regex group, (?:board|<name>)

The rule: lower-case ASCII letters, digits and hyphens, 2 to 32 characters, starting with a letter. Names compare lower-case, so `Canvas` is
refused as the reserved word `canvas` (the reserved check comes first, so the reason says so). A name in RESERVED is refused: it is the first
path segment of a route the server or the edge already answers, so a board with that name would be shadowed by it or would shadow it.

RESERVED is the first path segment of every route the board's server registers (tests/board_names_scenario.py builds the real app's route table
and fails when a route's first segment is missing here, so a later route cannot silently take a board's name), the front door's and the edge's own
paths, and the words kept for pages and areas that are still to come. The rule reads no file: the names in use (`main`, `brain`, ...)
pass it, so no running board is refused. id_names() reads the config at each call (core/config.py path_prefix), so a rename or a test's config is seen at once.

Callers: the front door's config load (`frontdoor/config.py`, each backend's name), a board's `[behind_frontdoor] board_name` (`core/behind_door.py`),
and through that the config notes `stackshot doctor` prints; id_names() and id_word() are read through github/ghsync.py, and by core/ (call_log.py) here.
"""
from __future__ import annotations

import re

NAME = r"[a-z][a-z0-9-]{1,31}"
SLUG = re.compile(NAME)

# The first path segment of the routes of the board's server (its pages, its client API, its sign-in and OAuth routes, its static files), of the
# front door and of the edge in front of them, and the words kept for what comes next. Lower-case, as names compare.
RESERVED = frozenset({
    # the board's pages and API
    "items", "canvas", "mockup", "client", "files", "search", "closed", "projects", "runners", "audits", "audit", "for-you", "landed", "prefs",
    "routing", "frontdoor", "static", "fonts", "favicon.svg", "manifest.webmanifest", "apple-touch-icon.png", "answer-tokens", "colors", "index.html",
    "keys", "probe", "render-stamp", "runners.json", "infra", "hook",
    # the edge's and the sign-in's own paths
    ".well-known", "well-known", "authorize", "token", "register", "consent", "auth", "join", "mcp", "healthz", "ui", "login", "verify",
    # kept: the my-boards list, the API prefix and the words a later page will want
    "api", "boards", "admin", "new",
})


# The names kept for the first board. Only the first board, OWNER_BOARD, may have one as its address, and the address of that board opens it under every name here (aliases()).
OWNER_NAMES = ("howard", "howardpark")
OWNER_BOARD = "main"


def owner_refusal(name: str, board: str) -> str | None:
    """The reason `name` cannot be the name or the address of the board `board`: it is kept for the first board (OWNER_BOARD). None for any other name and for the owner's board itself."""
    if isinstance(name, str) and name.lower() in OWNER_NAMES and board != OWNER_BOARD:
        return f"the name {name[:40]!r} is reserved for the first board, so no other board can have it"
    return None


def aliases(address: str, board: str) -> tuple[str, ...]:
    """The other names that open the board `board` when its address is `address`: the other owner names for the owner's board at an owner name, none for any other board or address."""
    if board != OWNER_BOARD or address not in OWNER_NAMES:
        return ()
    return tuple(n for n in OWNER_NAMES if n != address)


def _page_dirs() -> set[str]:
    """The first part of each configured page directory (`[pages] dirs`): the board's page route serves `/<dir>/<slug>`, so a board cannot have such a name. Read at the call; none when no config is loaded."""
    try:
        from stackshot.core import config as _cfg      # at the call: the config module reads others of core/
        return {d.split("/", 1)[0].lower() for d in _cfg.page_dirs()}
    except Exception:
        return set()


def valid(name: object) -> str | None:
    """The reason `name` cannot be a board's name, or None when it can."""
    if not isinstance(name, str):
        return f"a board's name is text, not {type(name).__name__}"
    shown = repr(name[:40]) + ("..." if len(name) > 40 else "")
    if name.lower() in RESERVED:
        return f"the board name {shown} is reserved: it is the first part of a web address the server already answers, so a board cannot have it"
    if name.lower() in _page_dirs():
        return f"the board name {shown} is reserved: it is a page directory of [pages] dirs, which the server answers at /{name.lower()}/<page>, so a board cannot have it"
    if not SLUG.fullmatch(name):
        return (f"the board name {shown} is not allowed: use 2 to 32 lower-case letters, digits and hyphens, starting with a letter "
                f"(it is the first part of the board's web address)")
    return None


def id_names() -> tuple[str, ...]:
    """The words an item id of this board may start with before the #: "board" always, and this board's own name when it has one
    (core/config.py path_prefix, the stored address). Read at each call, so a rename or a test's config is seen at once; another
    board's name is not in it, so `other#7` is no item id here."""
    try:
        from stackshot.core import config as _cfg      # at the call: the config module reads this one for the rule
        name = _cfg.path_prefix().strip("/").lower()
    except Exception:
        name = ""
    return ("board", name) if name and name != "board" else ("board",)


def id_word() -> str:
    """id_names() as a regex group, (?:board|<name>)."""
    return "(?:" + "|".join(re.escape(n) for n in id_names()) + ")"
