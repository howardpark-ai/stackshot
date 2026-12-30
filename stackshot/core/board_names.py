"""board_names.py: the rule a board's name must pass, because the name becomes the first segment of the board's web address (`/<name>/items/N`).

    valid(name)   → the reason the name is refused, or None when it can be a board's name
    NAME          → the rule as regex text, the one grammar a pattern builds on when it reads a board's name (an item id is <name>#N)
    id_names()    → the words an item id of this board may start with before the #: "board", and this board's own name when it has one
    id_word()     → id_names() as a regex group, (?:board|<name>|<alias>...)
    text_names(), text_word()
                  → the same two for matching a text the board holds: without "board" where `board#N` cannot mean this board (old_form_is_own)
    id_prefix()   → the one word an item id is written with: the board's own name, else "board" (an alias is read, never written)
    aliases_of(name), canonical(name), alias_problems(...)
                  → the board's aliases, `[board] aliases` of the config (see "Aliases" below)

The rule: lower-case ASCII letters, digits and hyphens, 2 to 32 characters, starting with a letter. Names compare lower-case, so `Canvas` is
refused as the reserved word `canvas` (the reserved check comes first, so the reason says so). A name in RESERVED is refused: it is the first
path segment of a route the server or the edge already answers, so a board with that name would be shadowed by it or would shadow it.

RESERVED is the first path segment of every route the board's server registers (tests/board_names_scenario.py builds the real app's route table
and fails when a route's first segment is missing here, so a later route cannot silently take a board's name), the front door's and the edge's own
paths, and the words kept for pages and areas that are still to come. The rule reads no file: the names in use (`main`, `brain`, ...)
pass it, so no running board is refused. id_names() reads the config at each call (core/config.py path_prefix), so a rename or a test's config is seen at once.

Aliases: a board may have other names that are read where its own name is read, and that nothing writes. `[board] aliases = ["m1"]` names them for the board
this config describes (its name is core/config.py path_prefix; the front door passes the name of its own board). An alias passes valid() like a name, is not the board's own name,
not the name or address of another board or backend (the config's `[[frontdoor.backends]]` and the addresses file), and not another alias; one that fails is not an alias, and
alias_problems() says why (the config notes print it). The only place an alias is defined is that key, and the only place it is judged is here. It is read as the name in an item id
(`m1#7` is item 7, through id_names()/id_word(), so every pattern built on them reads it), in a call's `board` argument, and as the first part of a web address, which redirects to the
board's own (web/app.py BoardAddress). What the server writes (a link, an item id shown, a reply) always carries the canonical name (id_prefix()).

Callers: the front door's config load (`frontdoor/config.py`, each backend's name), a board's `[behind_frontdoor] board_name` (`core/behind_door.py`),
and through that the config notes `stackshot doctor` prints; id_names() and id_word() are read through github/ghsync.py, and by core/ (call_log.py) here.
"""
from __future__ import annotations

import re
from typing import Any

NAME = r"[a-z][a-z0-9-]{1,31}"
SLUG = re.compile(NAME)

# The first path segment of the routes of the board's server (its pages, its client API, its sign-in and OAuth routes, its static files), of the
# front door and of the edge in front of them, and the words kept for what comes next. Lower-case, as names compare.
# The first segments of the sessions manager's pages at the root of the address ([sessions_proxy] chat_at_root; `chat`, `s` and `new` are below). Reserved as names whether the switch is on or off;
# the address check (web/app.py BoardAddress) counts them as routes only while it is on.
CHAT_ROOT_PAGES = frozenset({"overview", "machines", "agents", "usage", "lane", "jobs", "find", "side", "harness", "board"})
RESERVED = CHAT_ROOT_PAGES | frozenset({
    # the board's pages and API
    "items", "canvas", "drive", "mockup", "client", "files", "search", "search.json", "closed", "projects", "runners", "audits", "audit", "for-you", "landed", "prefs",
    "routing", "frontdoor", "static", "fonts", "favicon.svg", "manifest.webmanifest", "apple-touch-icon.png", "answer-tokens", "colors", "index.html",
    "keys", "probe", "render-stamp", "runners.json", "fragment-routes.json", "open", "open-counts.json", "infra", "hook", "not-set-up", "review-verdicts",
    # the edge's and the sign-in's own paths
    ".well-known", "well-known", "authorize", "token", "register", "consent", "auth", "join", "mcp", "healthz", "ui", "login", "verify",
    # kept: the my-boards list, the API prefix and the words a later page will want
    "api", "boards", "admin", "new", "sessions", "app-signin", "app-update", "chat", "s", "shell",
    # `--board all` of the command-line client means every board of the machine, so no board may be called that
    "all",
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


BRAIN = "-brain"      # the ending of a board's brain access name (`team-brain`): a link beside the board `team`, never a board of its own (registry/store.py brain_stem)


def brain_refusal(name: str) -> str | None:
    """The reason a NEW board cannot be created as, or renamed to, `name`: the `-brain` ending is kept for a board's brain access. None for any other name. Not part of valid(), which the brain backends' own names pass."""
    if isinstance(name, str) and name.lower().endswith(BRAIN):
        return f"the name {name[:40]!r} is reserved: a name ending in {BRAIN!r} is a board's brain access, which takes that board's kind and roles, so no board can be called that"
    return None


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


def _own_name() -> str:
    """This board's own name (core/config.py path_prefix, the stored address), lower-case; "" when it has none. Read at each call."""
    try:
        from stackshot.core import config as _cfg      # at the call: the config module reads this one for the rule
        return _cfg.path_prefix().strip("/").lower()
    except Exception:
        return ""


def _held_names(cfg: dict[str, Any] | None) -> dict[str, str]:
    """{lower-case name: who holds it} for every backend id, backend address and stored board address the config and its addresses file know: the names an alias may not take. Never raises."""
    held: dict[str, str] = {}
    try:
        from stackshot.core import behind_door_settings as _door, board_addresses as _ba, frontdoor_config as _fc
        s = _fc.parse(cfg)[0]
        for b in s.backends:
            held[b.name.lower()] = f"the backend {b.name!r}"
            if b.address:
                held[b.address.lower()] = f"the board {b.name!r}"
        members_file = _door.settings(cfg).members_file or s.members_file
        if members_file:
            for k, v in _ba.stored(members_file).items():
                held[k.lower()] = f"the board {k!r}"
                held[str(v).lower()] = f"the board {k!r}"
    except Exception:
        pass
    return held


def alias_problems(raw: object, own: str, held: dict[str, str] | None = None) -> tuple[tuple[str, ...], list[str]]:
    """(the aliases of the board named `own` that `raw` (the value of `[board] aliases`) holds and that stand, one line for each entry that does not and why). An alias passes valid() like a board's
    name, is not `own`, not a name in `held` ({lower-case name: who holds it}: another board's or a backend's), not an earlier alias. A board with no name has no alias."""
    if raw is None or raw == []:
        return (), []
    if not isinstance(raw, list):
        return (), ["[board] aliases is not a list, so the board has no alias: write it as aliases = [\"m1\"]"]
    out: list[str] = []
    why: list[str] = []
    for a in raw:
        shown = repr(a)[:40]
        if (r := valid(a)) is not None:
            why.append(f"[board] aliases entry {shown} is not an alias: {r}")
        elif not own:
            why.append(f"[board] aliases entry {shown} is not an alias: this board has no name of its own (a name in its web address) for it to be another name of")
        elif a == own:
            why.append(f"[board] aliases entry {shown} is not an alias: it is the board's own name")
        elif a in (held or {}):
            why.append(f"[board] aliases entry {shown} is not an alias: it is the name of {held[a]}")
        elif a in out:
            why.append(f"[board] aliases entry {shown} is not an alias: it is listed twice")
        else:
            out.append(a)
    return tuple(out), why


def _aliases(cfg: dict[str, Any] | None, own: str) -> tuple[tuple[str, ...], list[str]]:
    try:
        from stackshot.core import config as _cfg
        raw = _cfg.get("board", "aliases", default=None, cfg=cfg)
    except Exception:
        return (), []
    if raw is None or raw == []:
        return (), []
    return alias_problems(raw, own, _held_names(cfg))


def aliases_of(name: str, cfg: dict[str, Any] | None = None, *, own: str = "") -> tuple[str, ...]:
    """The aliases of the board named `name`: `[board] aliases` of the config when `name` is the board the config describes (`own`, when the config does not carry it as its path_prefix: the
    front door's own board), else (). Only the entries that stand (alias_problems). Read at each call."""
    own = (own or _own_name()).lower()
    if not own or not isinstance(name, str) or name.lower() != own:
        return ()
    return _aliases(cfg, own)[0]


def canonical(name: str, cfg: dict[str, Any] | None = None, *, own: str = "") -> str:
    """The board's own name when `name` is one of its aliases (compared lower-case), else `name` as it came. `own` as in aliases_of."""
    own = (own or _own_name()).lower()
    if own and isinstance(name, str) and name.strip().lower() in aliases_of(own, cfg, own=own):
        return own
    return name


def alias_holder(name: str, cfg: dict[str, Any] | None = None) -> str:
    """The name of the board that `name` is an alias of, per this config; "" when it is none's alias."""
    own = _own_name()
    return own if own and isinstance(name, str) and name.lower() in aliases_of(own, cfg, own=own) else ""


def alias_notes(cfg: dict[str, Any] | None = None, *, own: str = "") -> list[str]:
    """The config notes for `[board] aliases`: one line for each entry that is not an alias and why. [] when the key is unset."""
    return _aliases(cfg, (own or _own_name()).lower())[1]


def _url_name() -> str:
    """The board's name that `[instance] board_url` ends in (`https://host/north`; github/ghsync.py board_root reads it the same way), "" when it ends in none."""
    try:
        from stackshot.core import config as _cfg
        head, _, last = str(_cfg.get("instance", "board_url") or "").strip().rstrip("/").rpartition("/")
    except Exception:
        return ""
    return last if head.count("/") >= 2 and not valid(last) else ""


def id_names() -> tuple[str, ...]:
    """The words an item id of this board may start with before the #: "board" always, and this board's own name when it has one
    (core/config.py path_prefix, the stored address), then its aliases (`[board] aliases`). Read at each call, so a rename or a test's config is seen at once; another
    board's name is not in it, so `other#7` is no item id here. The own name is the second word, always.
    A machine that only calls the board has no record of the stored address (no registry database, no members file), so there the name `[instance] board_url`
    ends in is read. It is read only: id_prefix does not take it."""
    name = _own_name() or _url_name()
    if not name or name == "board":
        return ("board",)
    return ("board", name, *(a for a in aliases_of(name, own=name) if a != "board"))


def old_form_is_own() -> bool:
    """Whether `board#N` in a text the board holds names this board's item N. The form carries no board name, so it means the numbers of the board it was written for. A board created with its own name
    (`[behind_frontdoor] board_name` set and not `main`, the first board's id) and counting its own numbers (`[github] issue_ids` not true) has never written the form: there it was copied or quoted from an
    earlier single board and names none of this board's items. A board with no such name, the first board, and a board numbered by its issues do read it. Ids a caller types are read either way (id_names)."""
    try:
        from stackshot.core import config as _cfg
        own = str(_cfg.get("behind_frontdoor", "board_name") or "").strip().lower()
        ids = _cfg.get("github", "issue_ids")
    except Exception:
        return True
    return own in ("", "main") or ids is True or str(ids).strip().lower() in ("true", "1", "yes")


def text_names() -> tuple[str, ...]:
    """id_names() as a matcher of a stored text reads them: without "board" where the old form is not this board's (old_form_is_own)."""
    names = id_names()
    return names if len(names) == 1 or old_form_is_own() else names[1:]


def text_word() -> str:
    """text_names() as a regex group."""
    return "(?:" + "|".join(re.escape(n) for n in text_names()) + ")"


def id_prefix() -> str:
    """The word an item id is written with: this board's own name when it has one, else "board". An alias is read (id_names) and never written."""
    name = _own_name()
    return name if name and name != "board" else "board"


def id_word() -> str:
    """id_names() as a regex group, (?:board|<name>|<alias>...)."""
    return "(?:" + "|".join(re.escape(n) for n in id_names()) + ")"
