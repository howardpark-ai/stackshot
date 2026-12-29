"""all_boards.py (web): what waits on one person on every board they are on, read for the all-boards view at the address root (routes/my_boards.py draws it, web/all_boards_view.py is its markup).

`read_all(address)` returns one `Read` per board the front door's members file lists for the sign-in address `address` (`behind_door_members.board_ids_of`: the file is read now, by stamp), in the file's order, and
no other: a board the person is not on is never asked and never named. Each is the answer of that board's own home lists (`home_rows.read`: the counts and the rows the board's own home page draws, as markup), as its state:

  ok       the board answered (`data` holds it)
  slow     no answer inside TIMEOUT_SECONDS, or an answer whose rows the board could not redraw in time (`drawn`, home_rows.read: `data` holds them, `at` is when they were drawn)
  closed   the board did not accept a connection
  refused  the board answered that the caller may not read it (401, 403: for instance it no longer lists the person)
  away     this server has no way to ask the board (no `[frontdoor]` entry for it, or no identity secret)
  error    any other failure, the credential file that cannot be read included

The board this server serves is read in-process. Every other board is read as the front door reads for a caller: `GET /frontdoor/home-rows` (routes/door_home.py) with the front door's credential for that
board and the member's signed identity, built by the one function that builds a front door call's headers (`frontdoor.backend.Backends.http_headers`). The board checks both and the membership, so a read for
the person shows nothing of a board whose file does not list them, whatever this server holds. All boards are read at once; a failure of one is its state and never the others'. An answer, a failure
included, is kept CACHE_SECONDS per (member, board) so a page load does not ask again at once; an answer recorded here drops every kept read (`drop`), and a page that has sent one, to this or another board, asks past them (`fresh`). A board that cannot be reached (slow, closed, error) comes back with the `data` of its last good read for this person,
page and language: the one this process holds, else the one kept across a restart (web/kept_rows.py, the first page of each list alone), else, when there is neither, with the counts of its last good read alone (empty lists; web/last_counts.py). None is served
once older than last_counts.MAX_AGE_SECONDS, and rows only while the person's rights are what they were when the board sent them. A refusal (refused, away) drops them all, and a board the members file no longer lists for the person loses what is kept.
A copy with rows that is younger than QUIET_SECONDS is `quiet`: the page shows it without saying the board is late, unless an answer was recorded since it was sent or the page asked past what is kept. A page view that asks for it (`soft`: the Closed page) waits SOFT_SECONDS only for another board whose last good read it holds: past that it draws the board as slow from that read and lets the read finish for the next one. Callers asking for one read of another board while it is under way share it (never across members, languages or pages, nor across a `drop`; `fresh` starts its own), and what is kept is that of the read begun latest, not of the one ending last. A board with no last good read is waited for as above. Nothing printed or logged holds a header, a token, a url or a secret: a failure is logged by the board's id and
the exception's class."""
from __future__ import annotations

import asyncio
import itertools
import logging
import time
import urllib.parse
from dataclasses import dataclass
from typing import Any

from stackshot.core import behind_door_members as _members
from stackshot.core import behind_door_settings as _door
from stackshot.core import frontdoor_config as _fc
from stackshot.web import home_rows as _rows
from stackshot.web import i18n as _i18n
from stackshot.web import kept_rows as _kept_rows
from stackshot.web import last_counts as _counts
from stackshot.core import timing as _timing

log = logging.getLogger("stackshot.all_boards")
TIMEOUT_SECONDS = 3.0
SOFT_SECONDS = 0.5      # a `soft` page's wait for another board it holds a last good read of
CACHE_SECONDS = 5.0
CACHE_MAX = 256
# A copy younger than this raises no late line. An open page reads its boards every landing_live.LOOK_S (30 s), and a restart of every board service took at most 27.6 s (192 restarts over three days, median 9.7 s): together under 60 s.
QUIET_SECONDS = 60.0
PATH = "/frontdoor/home-rows"      # routes/door_home.py PATH (not imported: that module needs the server)
OK, SLOW, CLOSED, REFUSED, AWAY, ERROR = "ok", "slow", "closed", "refused", "away", "error"
UNREACHABLE = (SLOW, CLOSED, ERROR)

_cache: dict[tuple[str, str, int, str, tuple[bool, bool]], tuple[float, "Read", int]] = {}      # (member, board, page, language, (with the Closed page's rows, with the home lists' rows)): the rows hold the words of the draw, so a read in one language is never served to a viewer of another


@dataclass(frozen=True)
class Read:
    id: str
    name: str
    state: str
    data: dict[str, Any] | None = None
    at: float | None = None      # when the board sent a kept `data` (epoch seconds); None for a read just made
    quiet: bool = False      # a kept `data` young enough that the page does not call the board late

    @property
    def ok(self) -> bool:
        return self.state == OK and self.data is not None


_last: dict[tuple[str, str, int, str, tuple[bool, bool]], tuple[int, float, dict[str, Any], str]] = {}      # (address, board, page, language, the rows as in _cache): of the newest good read, its start number, when it came, its data and the rights it was read under
_refused: dict[tuple[str, str], int] = {}      # (address, board): the start number of the newest read the board refused; a read started before it keeps nothing
_forgotten: dict[str, int] = {}      # address: the number drawn when it was last forgotten (sign-out): a read begun before keeps nothing
_over: dict[tuple[str, float], None] = {}      # (address, when it signed in) of each session that was ended: a read such a session asks for keeps nothing, whenever it begins (a stream left open in another tab still holds the cookie)
_starts = itertools.count(1)      # the order the reads began in: a slow read may end after one started later, and must not replace it
_inflight: dict[tuple, "asyncio.Task[Read]"] = {}      # (event loop, address, _cache's key, _gen): the read of another board under way, shared by all who ask for it; also holds it to its end
_gen = 0      # moved by drop()
_dropped = 0.0      # when drop() last ran: a copy sent before it may lack an answer


def drop() -> None:
    """An answer was recorded: no read kept, or begun, before this moment is served again. The last good reads stay, for a board that cannot be reached."""
    global _gen, _dropped
    _gen += 1
    _dropped = time.time()
    _cache.clear()
    _rows.clear()


def clear() -> None:
    drop()
    _last.clear()
    _refused.clear()
    _forgotten.clear()
    _over.clear()
    _counts.clear()
    _kept_rows.clear()


def forget(address: str, session: float | None = None) -> None:
    """Delete what is kept of the rows for `address`, in memory and on disk: its session here has ended. `session`: when the session that ended signed in (`read_all`'s); nothing it asks for later is kept."""
    if session is not None:
        _over[address, session] = None
        while len(_over) > CACHE_MAX:
            _over.pop(next(iter(_over)))
    _forgotten[address] = next(_starts)
    while len(_forgotten) > CACHE_MAX:
        _forgotten.pop(next(iter(_forgotten)))
    for k in [k for k in _last if k[0] == address]:
        del _last[k]
    _kept_rows.forget(address)


def _kind(lang: str, rows: tuple[bool, bool]) -> str:
    return f"{lang} {int(rows[0])}{int(rows[1])}"


def _kept_data(key: tuple[str, str, int, str, tuple[bool, bool]]) -> tuple[float, dict[str, Any]] | None:
    """(time, data) of the last good read for `key` (a key of `_last`), in memory or kept across a restart, if not too old and read under the rights the person still has; a read with every row serves a page that needs fewer, never the reverse."""
    address, board, page, lang, rows = key
    may = _kept_rows.rights(address)
    for wanted in (rows, (True, True)):
        have = _last.get((address, board, page, lang, wanted))
        if have:
            if have[3] == may and time.time() - have[1] <= _counts.MAX_AGE_SECONDS:
                return have[1], have[2]
        elif page == 1 and (kept := _kept_rows.get(address, board, _kind(lang, wanted), may)):
            return kept
    return None


def _quiet(at: float) -> bool:
    """Whether a copy of rows sent at `at` is shown without calling its board late."""
    return at > _dropped and time.time() - at < QUIET_SECONDS


def _last_known(member: str, key: tuple[str, str, int, str, tuple[bool, bool]]) -> tuple[float, dict[str, Any], bool] | None:
    """(time, data, with rows) to show for a board that cannot be reached: the last good answer that had rows, else the kept counts with none."""
    if held := _kept_data(key):
        return held[0], held[1], True
    if (kept := _counts.get(member, key[1])) is None:
        return None
    return kept[0], {**kept[1], "prefix": "", "lists": {k: [] for k in _rows.LISTS + (_rows.IDLE, _rows.CLOSED, _rows.LANDED)}}, False


def _with_last(address: str, member: str, got: Read, page: int, lang: str, rows: tuple[bool, bool], start: int, may: str, session: float | None) -> Read:
    """`got`, of the read that began as number `start`, as the page draws it: a good read is remembered unless a later-begun one already is, an unreachable board carries the last known data (`_last_known`), a board that will not be read loses it."""
    key = (address, got.id, page, lang, rows)
    if got.ok:
        data, late = got.data, got
        drawn = data.get("drawn")      # rows the board could not redraw in time (home_rows.read): the page calls the board late and says when they are from
        if type(drawn) in (int, float) and 0 < drawn <= time.time() + 60:
            late = Read(got.id, got.name, SLOW, data, drawn, _quiet(drawn))
        else:
            drawn = None
        if start < _refused.get(key[:2], 0) or (key in _last and start < _last[key][0]):
            return late
        if start < _forgotten.get(address, 0) or (address, session) in _over:      # signed out since this read began, or asked by a session that was ended: nothing is kept of it
            return late
        if drawn and key in _last and drawn < _last[key][1]:      # never newer rows replaced with older
            return late
        _last.pop(key, None)      # re-inserted last, so the oldest is the first to go
        _last[key] = (start, drawn or time.time(), got.data, may)
        if page == 1 and not drawn:      # the copy on disk and the counts are stamped with the time they are put
            _kept_rows.put(address, got.id, _kind(lang, rows), may, got.data)
        while len(_last) > CACHE_MAX:
            _last.pop(next(iter(_last)))
        if not drawn and not any(k[:2] == key[:2] and v[0] > start for k, v in _last.items()):      # another page's later-begun read has the newer counts
            _counts.put(member, got.id, got.data["counts"], got.data["new"])
        return late
    elif got.state in UNREACHABLE:
        at, data, whole = _last_known(member, key) or (None, None, False)
        return Read(got.id, got.name, got.state, data, at, whole and _quiet(at))
    else:
        _refused[key[:2]] = max(start, _refused.get(key[:2], 0))
        while len(_refused) > CACHE_MAX:
            _refused.pop(next(iter(_refused)))
        for k in [k for k in _last if k[:2] == key[:2]]:
            del _last[k]
        _kept_rows.drop_board(address, got.id)
        _counts.keep_only(member, {b for b, _n in _members.board_ids_of(address) or ()} - {got.id})
    return got


async def _over_http(settings: Any, backend: Any, member: str, page: int = 1, lang: str = "en", lean: bool = False, cards: bool = True) -> Read:
    import httpx2 as httpx      # installed with the `server` extra, as the front door needs it
    from stackshot.core import local_socket
    from stackshot.frontdoor.backend import Backends
    hdr, auth = Backends(settings).http_headers(backend.name, member)
    u = urllib.parse.urlsplit(backend.url)
    q = urllib.parse.urlencode(([("page", page)] if page > 1 else []) + ([("lang", lang)] if lang != "en" else []) + ([("closed", "0")] if lean else []) + ([] if cards else [("cards", "0")]))      # the viewer's language rides along: the board draws its rows in it (a board of an older release ignores it and draws English); `closed=0` asks for no Closed page row and `cards=0` for no home list row (an older board ignores either and sends them all)
    url = f"{u.scheme}://{u.netloc}{PATH}" + (f"?{q}" if q else "")
    async with httpx.AsyncClient(trust_env=False, follow_redirects=False, timeout=httpx.Timeout(TIMEOUT_SECONDS), headers=hdr, auth=auth, mounts=local_socket.mounts([url])) as c:
        r = await c.get(url)
    if r.status_code in (401, 403):
        return Read(backend.name, "", REFUSED)
    if r.status_code != 200 or len(r.content) > 12_000_000:
        return Read(backend.name, "", ERROR)
    data = _rows.checked(r.json(), backend.name)      # a row that fails its check is drawn as plain text and logged; only an answer whose whole shape is wrong reads as unread
    return Read(backend.name, "", OK, data) if data is not None else Read(backend.name, "", ERROR)


async def _one(bid: str, name: str, address: str, member: str, own: str, page: int = 1, lang: str | None = None, lean: bool = False, cards: bool = True) -> Read:
    """The read of one board, never raising. A read that runs past TIMEOUT_SECONDS is logged with the board, the language and the seconds it took."""
    t0 = time.monotonic()
    try:
        if bid == own:
            with _timing.phase("rows"):
                data = await asyncio.wait_for(_timing.in_thread(_rows.read, _rows.viewer_of(address), page, not lean, cards), TIMEOUT_SECONDS)
            return Read(bid, name, OK, data)
        settings = _fc.parse()[0]
        backend = next((b for b in settings.backends if b.name == bid and b.kind == "board"), None)
        if backend is None or not settings.identity_secret_file or not member:
            return Read(bid, name, AWAY)
        with _timing.phase("peer", longest=True):      # the other boards are asked side by side: the slowest of them
            got = await asyncio.wait_for(_over_http(settings, backend, member, page, lang or _i18n.current(), lean, cards), TIMEOUT_SECONDS)
        return Read(bid, name, got.state, got.data)
    except (asyncio.TimeoutError, TimeoutError):
        _slow(bid, lang, t0)
        return Read(bid, name, SLOW)
    except OSError as e:
        log.info("home rows of board %s: %s", bid, type(e).__name__)
        return Read(bid, name, CLOSED)
    except Exception as e:  # noqa: BLE001  (a board that fails is its own grey section, never the page's failure; the transport's own timeout and connect errors are told by class)
        kind = type(e).__name__
        log.info("home rows of board %s: %s", bid, kind)
        if "Timeout" in kind:
            _slow(bid, lang, t0)
        return Read(bid, name, SLOW if "Timeout" in kind else CLOSED if "Connect" in kind else ERROR)


def _slow(bid: str, lang: str | None, t0: float) -> None:
    log.warning("home rows of board %s: slow (language %s, %.2f s)", bid, lang or _i18n.current(), time.monotonic() - t0)


@_timing.timed("boards")
async def read_all(address: str, only: frozenset[str] | None = None, page: int = 1, fresh: bool = False, closed_rows: bool = True, cards: bool = True, soft: bool = False, session: float | None = None) -> list[Read]:
    """The reads of every board the members file lists for `address`, in the file's order (see the module). `only` (board ids) narrows it to the page's scope: a board of the person's that is not in it is not asked. `page` is the page of each board's Last 14 days rows (home_rows.CLOSED_ROWS to a page). `fresh` asks every board, whatever is kept. `closed_rows` False: every board is asked for no row of the Closed page (home_rows.read), which the home page does not show. `cards` False: every board is asked for no row of the four home lists, which the Closed page does not show. `soft`: see the module; never with `fresh`. `session`: when the asking browser session signed in (`forget`)."""
    listed = _members.board_ids_of(address)
    member = _members.member_key_of(address)
    if member and listed is not None:
        _counts.keep_only(member, {b for b, _n in listed})
        _kept_rows.keep_only(address, {b for b, _n in listed})
    boards = tuple(b for b in (listed or ()) if only is None or b[0] in only)
    own = _door.settings().board
    lang = _i18n.current()      # the viewer's language: the own board draws in it (in-process), every other board is asked for it
    now = time.monotonic()

    async def one(bid: str, name: str) -> Read:
        rows = (closed_rows, cards)
        key = (member, bid, page, lang, rows)
        have = None if fresh else _cache.get(key)
        if have and now - have[0] < CACHE_SECONDS:
            return Read(bid, name, have[1].state, have[1].data, have[1].at, have[1].quiet and _quiet(have[1].at))
        gen = _gen

        async def asked() -> Read:
            start = next(_starts)
            may = _kept_rows.rights(address)      # as they were before the read: a change made while it runs drops what it kept
            got = _with_last(address, member, await _one(bid, name, address, member, own, page, lang, not closed_rows, cards), page, lang, rows, start, may, session)
            if gen != _gen or (key in _cache and start < _cache[key][2]):
                return got
            _cache[key] = (time.monotonic(), got, start)
            while len(_cache) > CACHE_MAX:
                _cache.pop(min(_cache, key=lambda k: _cache[k][0]))
            return got

        if bid == own:
            return await asked()
        flight = (asyncio.get_running_loop(), address, key, gen)
        task = None if fresh else _inflight.get(flight)
        if task is None:
            task = _inflight[flight] = asyncio.ensure_future(asked())

            def landed(done: "asyncio.Task[Read]", flight: tuple = flight) -> None:
                if _inflight.get(flight) is done:
                    del _inflight[flight]

            task.add_done_callback(landed)
        kept = _kept_data((address, bid, page, lang, rows)) if soft and not fresh else None
        if kept is not None:
            done, _ = await asyncio.wait({task}, timeout=SOFT_SECONDS)
            if not done:
                return Read(bid, name, SLOW, kept[1], kept[0], _quiet(kept[0]))
        got = await asyncio.shield(task)      # a caller that goes away leaves the read to the others
        return Read(bid, name, got.state, got.data, got.at, got.quiet and not fresh)

    return list(await asyncio.gather(*(one(b, n) for b, n in boards)))


def totals(reads: list[Read]) -> dict[str, int]:
    """{list: sum of the counts of the boards there is data for}: each board's own count added, never a count made from rows, and nothing from a board with no data."""
    out = {k: sum(r.data["counts"][k] for r in reads if r.data is not None) for k in _rows.LISTS + (_rows.CLOSED,)}
    out["new"] = sum(r.data["new"] for r in reads if r.data is not None)
    if idle := sum(r.data["counts"].get(_rows.IDLE, 0) for r in reads if r.data is not None):
        out[_rows.IDLE] = idle
    return out
