"""search_json.py (web): the search of /search as data, over every board a person is on (routes/search_json.py serves it).

Each board keeps its own index (search.py) and no other is built: this server searches its own board in-process, with the engine of the /search page (ui/search.py `hits_of`), and asks every other board of
the person's over `GET /frontdoor/search`, which runs the same on that board, under the checks and headers of the all-boards view (all_boards.py). Every board is asked at once; one that does not answer
(slow, closed, refused, away, error: all_boards.py's states, logged) is named in `missing`, never dropped silently or guessed at; one that answered while its index was still being made is named in `building`.
There is no time window."""
from __future__ import annotations

import asyncio
import logging
import urllib.parse
from typing import Any

from starlette.concurrency import run_in_threadpool

from stackshot.core import behind_door_members as _members
from stackshot.core import behind_door_settings as _door
from stackshot.core import frontdoor_config as _fc
from stackshot.core import readonly as _ro
from stackshot.github import ghsync as _gh
from stackshot.web import all_boards as _ab
from stackshot.web import i18n as _i18n
from stackshot.service import member_scope as _scope
from stackshot.web import search as _s
from stackshot.web.ui import item_words as _words
from stackshot.web.ui import search as _page
from stackshot.web.ui import under
from stackshot.core.text import one_line

log = logging.getLogger("stackshot.search_json")
PATH = "/frontdoor/search"
LIMIT, MAX_LIMIT = 25, 100
_STATES = ("open", "closed", "")
_TEXTS = ("id", "title", "line", "href")


def query_of(text: Any) -> str:
    return one_line(text)[:_s.MAX_Q]


def limit_of(text: Any) -> int:
    """The `limit` of an address: 1 to MAX_LIMIT, LIMIT for none or for no number."""
    try:
        return max(1, min(MAX_LIMIT, int(str(text))))
    except ValueError:
        return LIMIT


def problem_of(q: str) -> str:
    """Why `q` is not searched ("short", "wide"), or "": the /search page's rule."""
    if _s.unit_count(q) > _s.MAX_TERMS:
        return "wide"
    return "" if _s.long_enough(_s.words(q)) else "short"


def held_viewer(who: str) -> str | None:
    """`who` (the viewer's address or name, "" for nobody signed in) when a session's machine is not theirs to see (member_scope.restricted), else None."""
    return who if _scope.restricted(who) else None


def own(board: Any, q: str, limit: int, held: str | None = None) -> dict[str, Any]:
    """This board's answer: {total, results, building}; a result's `href` is the address on this board without the board's name (a session's: the fleet tool's view of it, "" with no live pane)."""
    ws = _s.words(q)
    hits, rebuilding = _page.hits_of(board, ws, held=held)
    top = sorted(hits, key=_page.newest_first)[:limit]
    snips = _s.snippets(ws, [h["rowid"] for h in top if h["kind"] != "session"])
    out = []
    for h in top:
        kind, r, key = h["kind"], h["r"], h["key"]
        snip = snips.get(h["rowid"], "")
        line = " ".join(snip.replace("\x02", "").replace("\x03", "").split()) if "\x02" in snip else ""
        ident, state = key, ""
        if r is not None and kind in ("item", "history"):
            href = _gh.item_path(r["gid"])
            ident, state = href.rsplit("/", 1)[-1], "closed" if h["closed"] else "open"
            with _words.drawing(r):
                title = board.bare(_words.tr(r.get("subject") or ""))
            if kind == "history":
                line = line or str(h["sub"] or "")
        elif kind == "project":
            href, title = "/" + key, board.proj_title(key)
        else:
            href, title, line = board.sess_href(key), key, str(h["sub"] or "")
        out.append({"kind": kind, "id": str(ident), "title": str(title), "line": line, "href": str(href), "state": state, "updated": int(h["t"])})
    return {"total": len(hits), "results": out, "building": rebuilding or (not _ro.is_read_only() and _s.building())}


def _local(href: str) -> bool:
    return href.startswith("/") and not href.startswith("//") and "\\" not in href and ".." not in href.split("/")


def checked(data: Any) -> dict[str, Any] | None:
    """Another board's answer with the known fields only, or None when it is not the shape `own` gives (a link that leaves that board included)."""
    if not isinstance(data, dict):
        return None
    total, rows = data.get("total"), data.get("results")
    if type(total) is not int or total < 0 or not isinstance(rows, list) or len(rows) > MAX_LIMIT:
        return None
    out = []
    for x in rows:
        if not isinstance(x, dict) or x.get("kind") not in _s.KINDS or x.get("state") not in _STATES or type(x.get("updated")) is not int or not all(isinstance(x.get(k), str) for k in _TEXTS):
            return None
        href = x["href"]
        if not (_local(href) or (x["kind"] == "session" and (href == "" or href.startswith("https://")))):
            return None
        out.append({k: x[k] for k in ("kind", *_TEXTS, "state", "updated")})
    return {"total": total, "results": out, "building": data.get("building") is True}


async def _over_http(settings: Any, backend: Any, member: str, q: str, limit: int, lang: str) -> tuple[str, dict[str, Any] | None]:
    import httpx2 as httpx      # installed with the `server` extra, as the front door needs it
    from stackshot.core import local_socket
    from stackshot.frontdoor.backend import Backends
    hdr, auth = Backends(settings).http_headers(backend.name, member)
    u = urllib.parse.urlsplit(backend.url)
    url = f"{u.scheme}://{u.netloc}{PATH}?" + urllib.parse.urlencode({"q": q, "limit": limit, "lang": lang})
    async with httpx.AsyncClient(trust_env=False, follow_redirects=False, timeout=httpx.Timeout(_ab.TIMEOUT_SECONDS), headers=hdr, auth=auth, mounts=local_socket.mounts([url])) as c:
        r = await c.get(url)
    if r.status_code in (401, 403):
        return _ab.REFUSED, None
    data = checked(r.json()) if r.status_code == 200 and len(r.content) <= 2_000_000 else None
    return (_ab.OK, data) if data is not None else (_ab.ERROR, None)


async def _other(bid: str, member: str, q: str, limit: int) -> tuple[str, dict[str, Any] | None]:
    """One other board's (state, answer), never raising."""
    try:
        settings = _fc.parse()[0]
        backend = next((b for b in settings.backends if b.name == bid and b.kind == "board"), None)
        if backend is None or not settings.identity_secret_file or not member:
            return _ab.AWAY, None
        return await asyncio.wait_for(_over_http(settings, backend, member, q, limit, _i18n.current()), _ab.TIMEOUT_SECONDS)
    except Exception as e:  # noqa: BLE001  (a board that fails is named in `missing`, never the search's failure)
        kind = type(e).__name__
        log.info("search of board %s: %s", bid, kind)
        return (_ab.SLOW if "Timeout" in kind else _ab.CLOSED if isinstance(e, OSError) or "Connect" in kind else _ab.ERROR), None


async def _here(search: Any, q: str, limit: int) -> tuple[str, dict[str, Any] | None]:
    try:
        return _ab.OK, await run_in_threadpool(search, q, limit)
    except Exception as e:  # noqa: BLE001
        log.warning("search of this board: %s", type(e).__name__)
        return _ab.ERROR, None


def _merged(q: str, limit: int, problem: str, reads: list[tuple[str, str, tuple[str, dict[str, Any] | None]]]) -> dict[str, Any]:
    """The answer of `reads`, each (the board's shown name, what goes before its links, (state, answer))."""
    rows, missing, building, total = [], [], [], 0
    for name, base, (state, data) in reads:
        if data is None:
            log.info("search: no answer from board %s (%s)", name, state)
            missing.append(name)
            continue
        if data["building"]:
            building.append(name)
        total += data["total"]
        rows += [{**x, "board": name, "href": x["href"] if x["kind"] == "session" else base + x["href"]} for x in data["results"]]
    rows.sort(key=lambda x: (-x["updated"], _s.KINDS.index(x["kind"])))      # stable: ties keep the boards' file order and each board's own
    return {"query": q, "total": total, "results": rows[:limit], "problem": problem, "missing": missing, "building": building}


async def this_board(search: Any, q: str, limit: int) -> dict[str, Any]:
    """The answer of a server with no list of boards: its own board alone."""
    problem = problem_of(q)
    reads = [] if problem else [(under("/").strip("/"), under("/").rstrip("/"), await _here(search, q, limit))]
    return _merged(q, limit, problem, reads)


async def every_board(address: str, search: Any, q: str, limit: int) -> dict[str, Any]:
    """The answer for the signed-in `address`: the boards the members file lists for it (read now), and no other. `search(q, limit)` is this server's own board."""
    problem = problem_of(q)
    boards = () if problem else (_members.board_ids_of(address) or ())
    member, mine = _members.member_key_of(address), _door.settings().board

    async def one(bid: str, name: str) -> tuple[str, str, tuple[str, dict[str, Any] | None]]:
        if bid == mine:
            return name, under("/").rstrip("/"), await _here(search, q, limit)
        return name, "/" + name, await _other(bid, member, q, limit)

    return _merged(q, limit, problem, list(await asyncio.gather(*(one(b, n) for b, n in boards))))
