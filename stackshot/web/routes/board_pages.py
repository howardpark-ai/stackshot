"""board_pages.py: the board at the root: /, /index.html, /render-stamp and the catch-all /{name:path} that serves the page files, the icons, the manifest and the details pages, with the helpers only they read
(the healthz body and the checkout's commit, the page at a path, the receivers' response).

`register(mcp, *, contact_label)` adds the routes to the server's `mcp` in the order they were declared in server.py, the catch-all last. `contact_label` is the server's own, looked up when a call is made."""
from __future__ import annotations

import asyncio
import datetime as dt
import inspect
import json
import re
import sys
import threading
import time
from pathlib import Path
from typing import Any

from starlette.requests import Request
from starlette.responses import FileResponse, HTMLResponse, JSONResponse, PlainTextResponse, RedirectResponse

from stackshot import paths as _paths, version as _version
from stackshot.anchors import receiver_health as _rh
from stackshot.core import config as _cfg, readonly as _ro, readonly_standby as _standby, store as _store, interp as _interp, behind_door_members as _bdm
from stackshot.github import ghsync as _gh
from stackshot.model.ids import _ITEM_PATH, _item_gid
from stackshot.service import translate as _translate
from stackshot.service.store import _load
from stackshot.web import i18n as _i18n, render as _rmod
from stackshot.web.answers import _answer_token
from stackshot.web.auth import signin as _signin
from stackshot.web import stopping as _stopping
from stackshot.web import live as _live
from stackshot.web import legacy_redirect as _legacy
from stackshot.web.routes import my_boards as _my_boards
from stackshot.web.auth import admin as _admin
from stackshot.web.routes import app_passthrough as _app_passthrough
from stackshot.web.routes import app_root_calls as _app_root_calls
from stackshot.web import app_root_session as _app_root_session
from stackshot.web.routes import sessions_proxy as _sessions_proxy
from stackshot.web.auth.signin import _APP_ICON_DIR, _APP_ICONS, _FONT_PATHS, _UI_PUBLIC, _ui_guard
from stackshot.web.ui import item_words as _item_words, under
from stackshot.web.ui import releasing as _releasing
from stackshot.web.board_home import WAKE as _HOME_WAKE, slots as _home_slots, _BOARD_GEN_LOCK, _STREAMS, _board_home_changed, _board_home_slot, _hold_enter, _hold_leave, links_open as _links_open, use_links_open as _use_links_open, use_viewer as _use_viewer, viewer as _viewer
from stackshot.core import timing as _timing
from stackshot.core import members as _members
from stackshot.model import model as _model
from stackshot.web import home_inputs as _home_inputs, uiprefs as _uiprefs


ZONE = _cfg.tz()
_HERE = _paths.ROOT
_contact_label = None      # the server's own, set by register()


def _healthz_body() -> str:
    """/healthz: "ok" always (the status is what a unit and deploy.sh read); a second line when the interpreter this server runs on
    is gone (a cache clean-up deleted its uv environment): children still start through uv, and the line says so.
    One stat, no process."""
    st = _interp.interpreter_status()
    body = "ok" if st["exists"] else f"ok\ndelivery interpreter missing: {st['path']} (children start with {st['fallback'] or 'nothing: deliveries fail'})"
    return body + "\n" + _standby.healthz_line(_store.STORE) if _ro.is_read_only() else body      # a standby adds `read-only: yes; data age: <s>s`; the first line stays "ok"


def _head_commit() -> str | None:
    """The short commit this server's checkout is at (file reads: no process, no lock); None when it cannot be read. For /healthz?format=json."""
    return _version.head_short(_HERE)


_RUNNING_COMMIT = _version.head_short(_HERE)      # read once, when this module loads (the server's start): the code this process runs, unlike _head_commit, which follows the checkout as a deploy moves it


def _healthz_json() -> dict:
    return {**_standby.healthz_json(_store.STORE, _head_commit(), _version.read(_HERE)), "running_commit": _RUNNING_COMMIT}


_SITE_DIR = _cfg.state("site")
_SITE_TYPES = {".html": "text/html", ".svg": "image/svg+xml", ".txt": "text/plain", ".json": "application/json", ".md": "text/markdown", ".css": "text/css", ".png": "image/png"}


def _ui_mods():
    """The page renderers: (render, search, runners) of the board (ui/render.py, ui/search.py, ui/runners.py)."""
    from stackshot.web.ui import render as r2, runners as n2, search as s2
    return r2, s2, n2


_RO_BOARD: dict[str, Any] = {"at": 0.0, "r": None}


def _ro_board() -> dict[str, Any] | None:
    """The board's two renders (full, brief) made in memory from the copy's store, for a standby: the publisher is off there, so
    board.md never exists and nothing may be written to make it. Kept 60 s; the last good one is served if a render fails."""
    now = time.time()
    if _RO_BOARD["r"] is None or now - _RO_BOARD["at"] > 60:
        try:
            _RO_BOARD["r"] = _rmod.render_all(str(_store.STORE))
            _RO_BOARD["at"] = now
        except Exception as e:  # noqa: BLE001
            print(f"standby render failed: {e.__class__.__name__}: {e}", file=sys.stderr, flush=True)
    return _RO_BOARD["r"]


_STAMP_RE = re.compile(rb'<meta name="stackshot-rendered" content="([0-9]+)">')   # the stamp the page carries: when it was drawn


def _details_key(path: str) -> str:
    """A project details page's key from a request path ("projects/x", "projects/x.html", "projects/x/"), '' when the path
    is not a page key. The pattern is the page dirs + a slug path; nothing is looked up here."""
    key = str(path or "").strip("/")
    if key.endswith(".html"): key = key[:-5]
    return key if re.fullmatch(_cfg.page_dirs_re() + r"/[\w./-]+", key) and ".." not in key else ""


def _answer_box(request: Request, email: str | None, gid: str) -> dict[str, Any] | None:
    """What a page needs to draw one item's answer box for this viewer: the form's address and token, the notice code and the member. None for a viewer who is not signed in."""
    return {"action": under(_gh.item_path(gid, "/answer")), "token": _answer_token(email, gid),
            "sent": str(request.query_params.get("sent") or ""), "member": _viewer()} if email else None


async def _item_page(request: Request, gid: str):
    """An item's own page at /items/<gid>: its fields, scoped anchors and its history from the store's
    git, rendered on request so it is always current. Behind the board's sign-in; an id the store does not hold is 404.
    for a signed-in viewer (_ui_email) the page carries the answer box, with the form's token for this item.
    The page is built in a worker thread, off the event loop, as the brief (routes/brief.py, the same Board.item_html) is: the Board is this request's own, what it keeps for every request sits behind a lock or is
    replaced whole, and the language and item words are context variables, which the thread is given a copy of."""
    g = _ui_guard(request)
    if g is not None:
        return g
    if (shell := _my_boards.item_redirect(request, _gh.href_id(gid))) is not None:      # `/<board>/items/<key>` is the board's page in the `/` shell with the item open
        return shell
    if _my_boards.enabled() and not _my_boards.render_read(request):      # in the shell an item's address shows its full view
        from stackshot.web.routes import brief      # at the call: that module reads this one
        return await brief.drawn(request, gid, counts_later=True)
    email = _signin._ui_email(request)
    rmod = _ui_mods()[0]
    box = _answer_box(request, email, gid)
    chips = _my_boards.admin_chips(request)      # the `/` shell's header (account title and chips), '' where there is no shell

    def draw() -> str:
        board = rmod.Board(str(_store.STORE))
        board.admit_test_item(gid)
        kw: dict[str, Any] = {"chips": chips}
        if "contact" in inspect.signature(board.item_html).parameters:     # chosen by the renderer, not the URL prefix: the one that draws the side column's first row takes the derived contact (an open item's live one)
            try:
                kw["contact"] = _contact_label(_load(gid))
            except Exception:  # noqa: BLE001  — an extra; the row then reads the stored contact
                pass
        return board.item_html(gid, answer=box, **kw)
    try:
        with _item_words.reading(request.cookies):      # the thread the page is drawn in takes the context along
            page = await _timing.in_thread(draw)
        return HTMLResponse(page, headers={"Cache-Control": "no-store"})
    except KeyError:
        return PlainTextResponse("no such item", status_code=404)


async def _details_page(request: Request, key: str):
    """The details page of one board row (a top-level project and its sub-pages: sessions, anchors, the routing log),
    rendered on request: the hub appends between publishes, so this page is always current. Behind the board's sign-in."""
    g = _ui_guard(request)
    if g is not None:
        return g
    if (shell := _my_boards.view_redirect(request, "/" + key)) is not None:      # `/<board>/<page key>` is `/<page key>?board=<board>` in the `/` shell
        return shell
    try:
        rmod, chips = _ui_mods()[0], _my_boards.admin_chips(request)
        page = await _timing.in_thread(lambda: rmod.Board(str(_store.STORE)).routing_html(key, chips=chips))
    except KeyError:
        return PlainTextResponse("no such project", status_code=404)
    if _my_boards.enabled() and (_legacy.names_boards(request.url.query) or request.query_params.get("at") == "board"):      # in the shell (`/<page key>?board=<name>`, or sent here from it: `elsewhere_view`): its items open in the shell too
        from stackshot.web import all_boards_view as _view, ui as _ui
        page = _view.item_links(page, _my_boards.resolve_board(request), _ui.PREFIX)
    return HTMLResponse(page, headers={"Cache-Control": "no-store"})


# The web app manifest, so the board installs as an app window (Chrome "Install page as app"). ui/render_js.py's _APP_HEAD links it
# with crossorigin="use-credentials" so Chrome's fetch carries the Cloudflare Access cookie; in the server's own sign-in it is
# public like the icons it names: the favicon (icons/favicon.svg, sizes "any") and the PNGs of _APP_ICONS (a launcher
# or splash screen that rasterises the SVG at a small size and scales it up looks soft). theme_color
# is the light theme's --bg token, the background of the board's sticky header; background_color, the splash screen's, is the
# mark's tile colour (#1f1f21), the full-bleed background of every PNG icon, so the splash is the icon's own dark.
# Each icon's src carries its version (web/render.py icon_href, read at the start), so a new icon is a new URL to the installer;
# the manifest itself is no-cache, so the next fetch sees the new src.
_MANIFEST = {"id": "/", "name": "stackshot", "short_name": "stackshot", "start_url": "/", "scope": "/", "display": "standalone",
             "theme_color": "#fafaf8", "background_color": "#1f1f21",
             "icons": [{"src": _rmod.icon_href("favicon.svg"), "type": "image/svg+xml", "sizes": "any", "purpose": "any"}]
                      + [{"src": _rmod.icon_href(n), "type": "image/png", "sizes": f"{px}x{px}", "purpose": p} for n, (px, p) in _APP_ICONS.items()]}
_IMMUTABLE = {"Cache-Control": "public, max-age=31536000, immutable"}


def _icon_file(request: Request, p: Path, media_type: str) -> FileResponse:
    """An icon from disk. A request whose ?v= is the version of the bytes on disk now (web/render.py asset_version) may be kept a
    year and never revalidated: that URL can only ever name these bytes. Any other request, the unversioned URL and a stale
    version included, is served exactly as before (no Cache-Control of its own)."""
    v = request.query_params.get("v")
    return FileResponse(str(p), media_type=media_type, headers=_IMMUTABLE if v and v == _rmod.asset_version(p) else None)


async def _page_at(request: Request, name: str):
    """The page a path names (`name` is the path with the first slash off): an item's page at items/<gid>, a project's details page at <page key>; None when the
    path names neither. The redirects (items/<gid>.html, items/<gid>/ and an id's old form to its address now, <key>.html and <key>/ to <key>) go to the page."""
    m = _ITEM_PATH.fullmatch(name)
    if m:                                 # /items/<gid>: the item's page; /items/<gid>.html and /items/<gid>/ → 301 to /items/<gid>
        raw = m.group(1)
        gid = _item_gid(raw)              # a temporary id's address → l<n>, /items/<n> → g<n>, an old id → its id now
        if not gid:
            return PlainTextResponse("no such item", status_code=404)
        at = _gh.href_id(gid)             # where the page lives: the id, an issue-numbered one at its number (/items/g<n> redirects to /items/<n>),
                                          # a temporary one at board-tmp-<machine>-<n> (/items/l<n> redirects there)
        if m.group(2) or at != raw:
            return _my_boards.before_move(request) or RedirectResponse(_my_boards.item_page_at(request, at), status_code=301)
        return await _item_page(request, gid)
    items = _gh.item_page("").lstrip("/")
    if request.scope.get("board_own_address") and name.startswith(items) and name.endswith("/brief"):      # `<board>/items/<key>/brief` with no path prefix (my_boards_links.unprefixed_item): no route of its own takes it
        from stackshot.web.routes import brief
        request.path_params["key"] = name[len(items):-len("/brief")]
        return await brief.item_brief(request)
    key = _details_key(name)
    if key:                               # /<page key>: the project's details page; /<key>.html and /<key>/ → 301 to /<key>
        if name != key:
            return _my_boards.before_move(request) or RedirectResponse(_my_boards.page_at(request, key), status_code=301)
        return await _details_page(request, key)
    return None


_ADMIN_FILES = frozenset({"receivers.json", "versions.json", "versions.ssh.json"})      # the files behind the panel's Anchor hub and Machines sections: the admin's alone
_PUBLIC_FILES = frozenset({"robots.txt", "favicon.ico", "versions.latest.json"})      # the only other files read from the site dir (the package versions in versions.latest.json name no machine); anything else is 404 for everyone


def _admin_only_file(name: str) -> bool:
    """A site file that names machines or receivers: the listed ones and any other versions*, receivers* or machines* file (versions.latest.json aside)."""
    return name in _ADMIN_FILES or (name not in _PUBLIC_FILES and name.startswith(("versions", "receivers", "machines")))


def _receivers_response():
    """anchor-hub's live receiver checks (receivers.json), read on each request: no render, no git."""
    try:
        ast = json.load(open(_cfg.state("anchor-hub", "status.json"), encoding="utf-8"))
        out = {}
        for k, v in (ast.get("receivers") or {}).items():
            try: ts = int(dt.datetime.strptime(str(v.get("checked", "")), "%Y-%m-%d %H:%M:%S").replace(tzinfo=ZONE).timestamp())
            except Exception: ts = 0
            late = _rh.stale_age(k, bool(v.get("ok")), ts, time.time(), (ast.get("hold") or {}).get(k, 0))      # seconds since a healthy receiver's last check when that is over twice its beat (an announced wait counted out), else 0
            out[k] = {"ok": bool(v.get("ok")), "error": v.get("error"), "checked": v.get("checked", ""), "ts": ts, "type": _rmod.receiver_type(ast, k),
                      "stale": late, "stale_note": _rh.stale_note(k, late) if late else ""}
        return JSONResponse(out, headers={"Cache-Control": "no-store"})
    except FileNotFoundError:      # a board with no anchor hub has no status file: no data, not an error
        return JSONResponse({}, headers={"Cache-Control": "no-store"})
    except Exception:
        return PlainTextResponse("unavailable", status_code=503)


# ----------------------------------------------------------------------------- the board at the root
# The board is drawn by the page renderers in ui/ (ui/render.py, ui/search.py, ui/runners.py), on request, from the store, behind the sign-in. The home is drawn on request and kept for
# _BOARD_HOME_TTL_S, or on a serving server until something it is drawn from changes (keep_ready; then handed over marked while it is drawn again: _board_home), and dropped at once by a publish and by a write from a page of the board.
_BOARD_HOME_LOCK = threading.Lock()         # one draw behind the requests at a time
_BOARD_HOME_TTL_S = 30.0
_STAMP_HOLD_S = 25.0                        # how long /render-stamp?after= holds a request whose stamp has not moved
_BOARD_FAIL_BACKOFF_S = 10.0               # after a failed draw no other is tried for this long: the last good copy (or the plain 503) is served meanwhile
_BOARD_BEHIND_MAX_S = 300.0                # the oldest copy handed over while its new draw runs (from the start of its draw); an older one is drawn first
_BEHIND_MARK = '<span id="rendered" data-behind class="old" '      # the "rendered ... ago" line of a copy that is not current: warn-coloured until the page takes a newer draw
_KEEPING = {"on": False, "inputs": None}   # on: the server keeps the homes ready (keep_ready), and a copy is current while nothing it is drawn from changed. `inputs`: home_inputs.signature() as last read
_LOOK_S = 5.0                              # how often what the home is drawn from is read; a write this server makes does not wait for it
_KEEP_S = 12 * 3600.0                      # a home asked for this recently is drawn again at a change
_KEEP_SLOTS = 8                            # and at most this many, the ones asked for last
_RESTAMP_S = 60.0                          # a current copy older than this takes the time of this look as its "rendered" time
_REDRAW_S = 300.0                          # the longest a copy counts as current on a server that keeps them: not every input is watched (home_inputs.py), so it is drawn again by then
_REDRAW_AHEAD_S = 30.0                     # a kept copy is drawn again this long before that


def _home_sig() -> tuple:
    """What a kept draw of the home depends on besides its age: the words (a catalog added, removed or edited), the board's name in the header (a rename) and, for a Korean draw, the stored translations of item text; a change makes the held draws stale at once."""
    return (_i18n.signature(), _bdm.site_title(), _translate.stamp(_i18n.current()), _links_open())


def _board_home_draw_locked(ahead: float = 0.0) -> dict[str, Any]:
    """Draw the root home if none is held or the held one is older than _BOARD_HOME_TTL_S, and no draw failed within _BOARD_FAIL_BACKOFF_S. The caller holds _BOARD_HOME_LOCK. Each language and viewer
    has its own kept draw (the request's: i18n.current() and board_home.viewer(); English with no viewer is _BOARD_HOME). → that draw's slot: the caller reads the page from it, never by a second look-up,
    since a viewer's slot can be dropped for room while the page is drawn."""
    now = time.time()
    who = _viewer()
    slot = _board_home_slot(_i18n.current(), who)
    sig = _home_sig()
    if _board_home_current(slot, sig, ahead):
        return slot
    if now - slot["failed"] < _BOARD_FAIL_BACKOFF_S:
        return slot
    with _BOARD_GEN_LOCK:
        gen = slot["gen"]
        seq = slot["seq"] = slot.get("seq", 0) + 1      # draws of one slot can overlap (a request's and the one behind): the one begun last is kept
    try:
        from stackshot.web.ui import render as r2
        if _KEEPING["on"]:      # read before the draw: a change during it leaves the copy behind
            _KEEPING["inputs"] = inputs = _home_inputs.signature()
        else:
            inputs = None
        page = _stamp_past(r2.Board(str(_store.STORE), **({"viewer": who} if who else {})).html(), slot["html"])
        if seq < slot.get("kept", 0):
            return slot
        slot["kept"] = seq
        slot["drawn"] = int(now)
        slot["sig"] = sig
        slot["inputs"] = inputs
        slot["made"] = now      # when it was drawn; `drawn` moves with a restamp
        with _BOARD_GEN_LOCK:      # a restamp never writes the copy before over this one
            slot["html"] = page
        slot["failed"] = 0.0
        with _BOARD_GEN_LOCK:                # a drop between the start of the draw and here is not overwritten: the next read draws again
            slot["at"] = now if slot["gen"] == gen else 0.0
            if slot["gen"] == gen:
                slot["hard"] = False
                slot["changed"] = None
        _board_home_changed()                # the copy and its stamp are in the slot: a held /render-stamp reads them only now, never the stamp of the copy before
    except Exception as e:  # noqa: BLE001
        slot["failed"] = time.time()  # when it failed, not when it started: a slow failing draw still backs off
        print(f"home render failed: {e.__class__.__name__}: {e}", file=sys.stderr, flush=True)
    return slot


def _stamp_in(page: str | None) -> int | None:
    """The stamp a drawn home carries in its head (its stackshot-rendered meta), None for none."""
    m_ = _STAMP_RE.search(page.encode("utf-8", "replace")[:4096]) if page is not None else None
    return int(m_.group(1)) if m_ else None


def _stamp_past(page: str, held: str | None) -> str:
    """`page`, a new draw of a home, with a stamp later than that of `held`, the copy it replaces. The stamp counts whole seconds and an open page takes a copy only when its stamp is later
    than its own, so a draw in the same second as the copy before (a write just after a draw) would carry the same stamp, and the write would not reach an open page until a draw in a later
    second. Such a draw carries the held stamp plus one instead."""
    new, old = _stamp_in(page), _stamp_in(held)
    if new is None or old is None or new > old:
        return page
    return page.replace(f'<meta name="stackshot-rendered" content="{new}">', f'<meta name="stackshot-rendered" content="{old + 1}">', 1)


@_timing.timed("home")
def _board_home() -> str | None:
    """The root home page as HTML. A current copy is handed over as it is. One a write or its age has passed is handed over at once, marked as not current (_BEHIND_MARK), and drawn again behind: the open
    page takes the new draw by itself. The request draws it itself when there is no copy to hand over: none yet, one older than _BOARD_BEHIND_MAX_S, one from before the reader's own write (or from before
    a drop that asks for a draw), or one of other words or another board name. It waits then only for a request drawing the same copy, never for another viewer's or language's draw. The last good copy,
    marked, if a draw fails (and for _BOARD_FAIL_BACKOFF_S after it, with no new draw); None before the first."""
    slot = _board_home_slot(_i18n.current(), _viewer())
    slot["ctx"], slot["used"] = (_i18n.current(), _viewer(), _links_open()), time.time()
    sig, page = _home_sig(), slot["html"]
    if _board_home_current(slot, sig):
        return _board_home_restamped(slot)
    if _board_home_behind_ok(slot, sig):
        _board_home_kick()
        return _behind(page)
    with slot.setdefault("lock", threading.Lock()):
        drawn = _board_home_draw_locked()
    page = drawn["html"]
    return page if page is None or _board_home_current(drawn, _home_sig()) else _behind(page)


def _board_home_current(slot: dict[str, Any], sig: tuple, ahead: float = 0.0) -> bool:
    """Whether the slot's copy may be served as it is: drawn, not dropped by a write (`at` 0), under the same `sig`, and on a server that keeps the homes ready nothing it is
    drawn from seen to change and drawn no longer ago than _REDRAW_S less `ahead`, or else no older than _BOARD_HOME_TTL_S."""
    if slot["html"] is None or slot.get("sig") != sig or slot["at"] == 0.0:
        return False
    if _KEEPING["on"]:
        return slot.get("inputs") == _KEEPING["inputs"] and time.time() - slot.get("made", 0.0) <= _REDRAW_S - ahead
    return time.time() - slot["at"] <= _BOARD_HOME_TTL_S


def _board_home_restamped(slot: dict[str, Any]) -> str:
    """The current copy of `slot`, its "rendered" time brought to now once it is _RESTAMP_S old (a server that keeps the homes ready): it is what a draw now would show, and the page's own age rule would
    otherwise show it as old. The stamp the poll reads moves with it, its version does not."""
    page, now = slot["html"], int(time.time())
    if not _KEEPING["on"] or now - slot["drawn"] <= _RESTAMP_S or (old := _stamp_in(page)) is None or old >= now:
        return page
    head, mark, tail = page.replace(f'<meta name="stackshot-rendered" content="{old}">', f'<meta name="stackshot-rendered" content="{now}">', 1).partition('<span id="rendered"')
    stamped = head + mark + tail.replace(f'data-ts="{old}"', f'data-ts="{now}"', 1)
    with _BOARD_GEN_LOCK:
        if slot["html"] is not page:
            return slot["html"]
        slot["html"], slot["drawn"] = stamped, now
    return stamped


def _board_home_behind_ok(slot: dict[str, Any], sig: tuple) -> bool:
    """Whether a copy that is not current may still be handed over, marked: behind for no longer than _BOARD_BEHIND_MAX_S (from the first change it lacks, else from its draw), not one a drop asks to be drawn first, and of the same words and board name (new translations of item text alone,
    after a write that dropped it, do not hold a reader up)."""
    kept, now = slot.get("sig"), time.time()
    if slot["html"] is None or slot.get("hard") or kept is None:
        return False
    since = slot.get("changed") or (now if _KEEPING["on"] else slot["drawn"])      # with none noted yet on a server that keeps them, the change is younger than one look (_LOOK_S)
    if now - since > _BOARD_BEHIND_MAX_S:
        return False
    return kept == sig or (slot["at"] == 0.0 and (kept[:2], kept[3:]) == (sig[:2], sig[3:]))


def _behind(page: str) -> str:
    """`page` with its "rendered ... ago" line marked: it is not current."""
    return page.replace('<span id="rendered" ', _BEHIND_MARK, 1)


def _board_home_kick(ahead: float = 0.0) -> None:
    """Start one background draw of the root home when none is held or the held one is not current (and no draw failed within _BOARD_FAIL_BACKOFF_S). It never waits: one draw is queued for a slot at most,
    and the queued draws run one at a time (_BOARD_HOME_LOCK), so a burst of polls makes at most one thread for each home."""
    lang, who, links = _i18n.current(), _viewer(), _links_open()
    slot = _board_home_slot(lang, who)
    slot["ctx"], slot["used"] = (lang, who, links), time.time()
    now = time.time()
    if _board_home_current(slot, _home_sig(), ahead):
        _board_home_restamped(slot)
        return
    if now - slot["failed"] < _BOARD_FAIL_BACKOFF_S:
        return
    with _BOARD_GEN_LOCK:
        if slot.get("queued"):
            return
        slot["queued"] = True
    held = _BOARD_HOME_LOCK.acquire(blocking=False)

    def run() -> None:
        if not held:
            _BOARD_HOME_LOCK.acquire()
        try:
            with _i18n.use(lang), _use_viewer(who), _use_links_open(links):       # a new thread has no request language or viewer: the draw is the one asked for
                _board_home_draw_locked(ahead)
        finally:
            slot["queued"] = False
            _BOARD_HOME_LOCK.release()
            _board_home_changed()      # a drop during the draw: who waits looks again and may queue the next

    try:
        threading.Thread(target=run, name="home-draw", daemon=True).start()
    except RuntimeError:      # no thread to be had: the next look tries again
        slot["queued"] = False
        if held:
            _BOARD_HOME_LOCK.release()


def _board_home_look() -> None:
    """Read what the home is drawn from, and queue a draw of each home asked for lately that the reading leaves behind (one draw for a slot at most, one at a time over all: _board_home_kick)."""
    inputs = _home_inputs.signature()
    _KEEPING["inputs"] = inputs
    now = time.time()
    held = sorted((s for s in _home_slots() if s.get("ctx") and s["html"] is not None), key=lambda s: -s["used"])
    kept = 0
    for slot in held:      # every held copy notes its first change; the ones asked for lately are drawn
        lang, who, links = slot["ctx"]
        with _i18n.use(lang), _use_viewer(who), _use_links_open(links):
            sig = _home_sig()
            if _board_home_current(slot, sig, _REDRAW_AHEAD_S):
                continue
            if not _board_home_current(slot, sig):
                slot["changed"] = slot.get("changed") or now
            used = slot["used"]
            if now - used > _KEEP_S or kept >= _KEEP_SLOTS:
                continue
            kept += 1
            _board_home_kick(_REDRAW_AHEAD_S)
            slot["used"] = used      # the server's own look is no reader's


def _keep_looking() -> None:
    while not _stopping.stopping():
        _HOME_WAKE.wait(_LOOK_S)
        time.sleep(0.5)      # writes close together cost one draw
        _HOME_WAKE.clear()
        try:
            _board_home_look()
        except Exception as e:  # noqa: BLE001  (a request still draws what it needs)
            print(f"home not kept ready: {e.__class__.__name__}: {e}", file=sys.stderr, flush=True)


def _first_copies() -> None:
    """The shared page's copy, and on a board of several members each member's own, in the language they read."""
    _board_home()
    for p in _members.members():
        who = _model.board_viewer(p.name)
        if not who:
            continue
        with _i18n.use(_uiprefs.lang_of(p.emails[0] if p.emails else "")), _use_viewer(who), _use_links_open(False):
            _board_home()


def keep_ready() -> None:
    """Called by the server before it serves, and returns at once: from here a copy is current while nothing it is drawn from is seen to change (at most _REDRAW_S), and a change is drawn behind the
    readers. The first copies are drawn in a thread of their own; until a copy is there its request draws it (_board_home), and /healthz answers from the start."""
    _KEEPING["on"] = True
    _releasing.keep_units()

    def first() -> None:
        try:
            _first_copies()
        except Exception as e:  # noqa: BLE001
            print(f"first copies: {e.__class__.__name__}: {e}", file=sys.stderr, flush=True)

    threading.Thread(target=first, name="first-copies", daemon=True).start()
    threading.Thread(target=_keep_looking, name="home-look", daemon=True).start()


def _first_draw() -> None:
    """One draw of the root home and of /open. What a new process has not done yet, later draws keep: the modules a draw imports, the item files read and parsed, the registry built, the patterns compiled.
    The home goes through the held copy, so a `/` asked meanwhile waits for this draw instead of drawing beside it; the /open page is thrown away. A failure is one line and nothing else: it does not
    start the back-off, so the first reader draws as if there had been no first draw."""
    began = time.monotonic()
    try:
        from stackshot.web.ui import render as r2
        if _board_home() is None:
            _board_home_slot(_i18n.current())["failed"] = 0.0
            print("first draw: home not drawn", file=sys.stderr, flush=True)
            return
        r2.Board(str(_store.STORE)).open_html("")
    except Exception as e:  # noqa: BLE001  (a warm-up only)
        print(f"first draw: failed: {e.__class__.__name__}: {e}", file=sys.stderr, flush=True)
        return
    print(f"first draw: home and /open drawn after serving, {time.monotonic() - began:.1f} s", file=sys.stderr, flush=True)


def first_draw() -> None:
    """Start the first draw in a thread of its own and return at once: the server's start registers it in web/stopping.py AFTER_START, so it runs once the server answers."""
    _releasing.keep_units()      # from here a draw does not wait for systemctl
    threading.Thread(target=_first_draw, name="first-draw", daemon=True).start()


def _board_home_stamp() -> int | None:
    """When the root home the server holds was drawn (epoch seconds): the stamp the page carries, else the time of the draw; None while nothing has been drawn. It only reads: it never draws and
    never waits for a draw, and a drop does not change it (the copy held is the one the stamp tells). Never 0."""
    slot = _board_home_slot(_i18n.current(), _viewer())
    page = slot["html"]
    if page is None:
        return None
    ts = _stamp_in(page)
    ts = ts if ts is not None else int(slot["drawn"])
    return ts if ts > 0 else None


async def board_home(request: Request):
    """The board: the home drawn by the page renderer (ui/render.py), on request, behind the sign-in."""
    g = _ui_guard(request)
    if g is not None:
        return g
    if (every := _my_boards.needs_board(request)) is not None:      # `/index.html` at the root names no board: with the `/` shell it is every board, never this one's home
        return every
    page = await _timing.in_thread(_board_home)
    if page is None:
        return PlainTextResponse("board not rendered yet", status_code=503)
    return HTMLResponse(page, headers={"Cache-Control": "no-store"})


async def board_render_stamp(request: Request):
    """{"ts": the draw time of the home the server holds}: its staleness and reachability poll. It never waits for a draw: when the held copy is expired or
    absent it starts one in the background (at most one at a time, not within the back-off after a failure) and answers at once with the stamp held, so an open page sees the new stamp at its next
    poll. With none held it answers 503 JSON (the page's script reads that as unreachable and asks again in 15 s), never a ts of 0.

    `?after=<stamp>` is the page's long poll: while the stamp is still that one the request is held up to _STAMP_HOLD_S and answers the moment a draw finishes after a write in this process
    (a drop wakes it, it starts the draw, the end of the draw wakes it again and it reads the stamp then: the old stamp is never sent as new). A stamp that is not `after` at the start answers at once.
    At most HOLD_MAX requests are held in the process; the rest, and any request once the server was told to stop, get the plain answer. A write made by another process is not seen here:
    the page's 60 s poll covers it."""
    g = _ui_guard(request)
    if g is not None:
        return g
    if _live.wanted(request):
        return _home_stream(request)
    raw = request.query_params.get("after")
    after = int(raw) if raw and raw.isdigit() and len(raw) < 16 else None
    loop = ev = None
    if after is not None and not _stopping.stopping():
        loop, ev = asyncio.get_running_loop(), asyncio.Event()
        if not _hold_enter(loop, ev):
            ev = None
    if ev is None:
        _board_home_kick()
        return _stamp_answer(_board_home_stamp())
    gone = asyncio.ensure_future(_disconnected(request))
    try:
        end = time.monotonic() + _STAMP_HOLD_S
        while True:
            ev.clear()                                   # cleared before the look: a wake after it is kept
            ts = _board_home_stamp()
            if ts is None or _board_home_dropped():
                _board_home_kick()                       # nothing held, or a write dropped the copy: draw it now (not on a held copy that only aged, the page's 60 s poll does that one)
            left = end - time.monotonic()
            if ts is None or ts != after or left <= 0 or _stopping.stopping():
                return _stamp_answer(ts)
            woke = asyncio.ensure_future(ev.wait())
            stop = asyncio.ensure_future(_stopping.pause(left))
            try:
                await asyncio.wait({woke, stop, gone}, return_when=asyncio.FIRST_COMPLETED)
            finally:
                woke.cancel(); stop.cancel()
            if gone.done():
                return _stamp_answer(ts)                 # the client left: free the slot now, not at the next wake or the limit
    finally:
        gone.cancel()
        _hold_leave(loop, ev)


async def panel_state(request: Request) -> "tuple[Any, dict[str, Any]]":
    """What a page's stream carries of the side panel and the home's receiver chips, for the reader allowed to see them: (what to compare, the fields). One read for all the open pages."""
    from stackshot.web.routes import ui_api as _ui_api
    key, out = [], {}
    if _admin.guard(request) is None:
        async def audit():
            r = await _ui_api.audit_status(request)
            d = json.loads(r.body) if r.status_code == 200 else None
            return None if d is None else {"enabled": d.get("enabled"), "running": d.get("running"), "running_since": d.get("running_since"),
                                           "last": {"finished": d["last"].get("finished")} if d.get("last") else None, "card": d.get("card")}
        a = await _live.shared(("audit", _i18n.current()), 30.0, audit)
        if a is not None:
            out["audit"] = a
            key.append(json.dumps(a, sort_keys=True))
        async def receivers():      # under the same guard: the landing page's reader may be signed in and on no list of this board, whom `is_admin` alone reads as a one-member board's admin
            r = _receivers_response()
            return json.loads(r.body) if r.status_code == 200 else None
        v = await _live.shared("receivers", 15.0, receivers)
        if v:
            out["rcv"] = v
            key.append(json.dumps({k: {**x, "stale": bool(x.get("stale")), "stale_note": ""} for k, x in v.items()}, sort_keys=True))      # how long it is stale moves on its own
    return tuple(key), out


def _home_stream(request: Request):
    """The board home's stream (`/render-stamp?live=1`): the stamp and version of the home held for this reader, and the panel's state; an event when the version or the panel differs.
    While a page listens the home is drawn again each minute (one draw for all of them), which is how a write made by another process is seen; a write made here wakes the stream at once."""
    woke = asyncio.Event()
    mine = (asyncio.get_running_loop(), woke)
    _STREAMS.add(mine)

    async def wake() -> None:
        await woke.wait()
        woke.clear()

    async def look():
        if _ui_guard(request) is not None:
            return None
        if _board_home_stamp() is None or _board_home_dropped():
            _board_home_kick()
        else:
            async def kick():
                _board_home_kick()
            await _live.shared(("home-draw", _i18n.current(), _viewer(), _links_open()), 60.0, kick)
        ts, v = _board_home_stamp(), _board_home_version()
        behind = not _board_home_current(_board_home_slot(_i18n.current(), _viewer()), _home_sig())      # a change of it is an event too: a page handed a marked copy clears its mark, the version unchanged or not
        key, extra = await panel_state(request)
        return (v or ts, key, behind), {**({"ts": ts, "v": v} if ts is not None else {}), **extra}

    return _live.stream(look, wake, lambda: _STREAMS.discard(mine))


async def _disconnected(request: Request) -> None:
    """Returns when the client has gone away (the server's disconnect message); a held request does not otherwise notice it."""
    while (await request.receive())["type"] != "http.disconnect":
        pass


_SHELL_RE = re.compile(r'<meta name="stackshot-shell" content="([^"]*)">')
_BLOCKS_RE = re.compile(r'<meta name="stackshot-blocks" content="([^"]*)">')


def _board_home_version() -> str | None:
    """What the page's in-place update compares, of the home the server holds: the page frame's fingerprint and the block fingerprints (the stackshot-shell and stackshot-blocks metas) joined by `|`,
    None for a copy that has neither. The stamp moves with every draw, this moves only when a draw differs in what an open page would swap in (the age texts and other per-draw text are not in it)."""
    page = _board_home_slot(_i18n.current(), _viewer())["html"]
    head = page[:16384] if page is not None else ""
    sh, bl = _SHELL_RE.search(head), _BLOCKS_RE.search(head)
    return f"{sh.group(1)}|{bl.group(1)}" if sh and bl else None


def _stamp_answer(ts: int | None):
    if ts is None:
        return JSONResponse({"error": "board not rendered yet"}, status_code=503, headers={"Cache-Control": "no-store"})
    out: dict[str, Any] = {"ts": ts}
    if (v := _board_home_version()) is not None:
        out["v"] = v      # an open page whose own copy has this version takes the new stamp without fetching the page
    return JSONResponse(out, headers={"Cache-Control": "no-store"})


def _board_home_dropped() -> bool:
    """A write dropped the held copy of this request's home and it is not drawn again yet."""
    slot = _board_home_slot(_i18n.current(), _viewer())
    return slot["html"] is not None and slot["at"] == 0.0


async def site_file(request: Request):
    """Static files next to the board (favicon, robots.txt, versions.json), a project's details page at /<page key>
    (projects/x, projects/hub, projects/x/sub), and an item's page at /items/<gid>. Anything else is 404; /mcp, the OAuth, /client, /routing and /audit routes are matched first.
    The page dirs ([pages] dirs: projects/, infra/) are thereby reserved in the site's URL namespace: no static file is served under them."""
    name = request.path_params.get("name", "")
    if _app_passthrough.in_families(name) or _app_root_calls.in_family(name):      # the sala app's address families belong to routes/app_passthrough.py and routes/app_root_calls.py; a spelling those routes do not take (another case, a doubled slash) is no page and no file
        return PlainTextResponse("not found", status_code=404, headers={"Cache-Control": "no-store"})
    if name == "healthz":
        if str(request.query_params.get("format") or "").lower() == "json":       # {ok, read_only, data_age_s, commit, version}, public like the plain one
            return JSONResponse(_healthz_json(), headers={"Cache-Control": "no-store"})
        return PlainTextResponse(_healthz_body())
    if name == "healthz.json":
        return JSONResponse(_healthz_json(), headers={"Cache-Control": "no-store"})
    r = await _page_at(request, _my_boards.unprefixed_item(request, name))
    if r is not None:
        return r
    if name not in _UI_PUBLIC:
        g = _ui_guard(request)
        if g is not None:
            return g
    if name == "manifest.webmanifest":
        return JSONResponse(_MANIFEST, media_type="application/manifest+json", headers={"Cache-Control": "no-cache"})
    if name in _FONT_PATHS:               # /fonts/<a slice of the bundled font>, versioned by ?v= like the icons (immutable when the version is current)
        p = _rmod.FONT_DIR / name.removeprefix("fonts/")
        return _icon_file(request, p, "font/woff2") if p.is_file() else PlainTextResponse("not found", status_code=404)
    if name in _APP_ICONS or name == "favicon.svg":   # from the checkout, not <state>/site: they ship with the code that names them
        p = _APP_ICON_DIR / name
        return _icon_file(request, p, "image/svg+xml" if name == "favicon.svg" else "image/png") if p.is_file() else PlainTextResponse("not found", status_code=404)
    if name == "board.md" and _ro.is_read_only():       # standby: from the in-memory render (_ro_board), no file
        from starlette.concurrency import run_in_threadpool
        r = await run_in_threadpool(_ro_board)
        if not r:
            return PlainTextResponse("board not rendered yet", status_code=503)
        text = _admin.board_md_for(r["full"], _admin.is_admin(request), _admin.is_machine_admin(request))
        return PlainTextResponse(text if _admin.may_open_sessions(request) else _admin.without_session_links(text), media_type="text/markdown")
    if _admin_only_file(name) and not (_admin.is_admin(request) if name.startswith("receivers") else _admin.is_machine_admin(request)):       # the Anchor hub's and the Machines' data are the admin's (web/auth/admin.py)
        _admin.log_refusal(_signin._ui_email(request), name)
        return PlainTextResponse(_admin.REFUSED, status_code=403, headers={"Cache-Control": "no-store"})
    if name == "receivers.json":          # anchor-hub's live receiver checks, read on each request (no render, no git)
        return _receivers_response()
    if name == "board.md":
        md = _cfg.path("paths", "markdown")
        if not md.exists():
            return PlainTextResponse("board.md not rendered yet", status_code=503)
        admin, machines, opens = _admin.is_admin(request), _admin.is_machine_admin(request), _admin.may_open_sessions(request)
        if admin and machines and opens:
            return FileResponse(str(md), media_type="text/markdown")
        text = _admin.board_md_for(md.read_text(encoding="utf-8"), admin, machines)      # the Machines and Anchor hub parts are the admin's
        return PlainTextResponse(text if opens else _admin.without_session_links(text), media_type="text/markdown")
    if name not in _PUBLIC_FILES and not _admin_only_file(name):      # the site dir is served by an allow-list, not a block-list
        return PlainTextResponse("not found", status_code=404)
    p = _SITE_DIR / name
    if p.is_file() and p.suffix in _SITE_TYPES:
        return FileResponse(str(p), media_type=_SITE_TYPES[p.suffix])
    return PlainTextResponse("not found", status_code=404)


async def _root(request: Request):
    # the sala app's cold start goes to its chat page (web/app_root_session.py chat_start); with [sessions_proxy] chat_at_root an owner's browser is sent off the board home too (sessions_proxy.chat_first); every other request is the root as ever
    return _app_root_session.chat_start(request) or await _sessions_proxy.chat_first(request) or await _my_boards.root(request)


def register(mcp, *, contact_label) -> None:
    """Add the routes to the server's `mcp`, in the order they were declared in server.py. Called once."""
    global _contact_label
    _contact_label = contact_label
    mcp.custom_route("/index.html", methods=["GET"])(board_home)
    mcp.custom_route("/", methods=["GET"])(_root)      # the list of the person's boards, else this board's home (web/routes/my_boards.py)
    mcp.custom_route("/render-stamp", methods=["GET"])(board_render_stamp)
    mcp.custom_route("/{name:path}", methods=["GET"])(site_file)
