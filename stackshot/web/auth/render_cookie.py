"""render_cookie.py: the read-only session a session on the server box uses to look at signed-in pages headlessly (docs/render-cookie.md).

`stackshot render-cookie issue` signs a `stackshot_ui` cookie with the board's own key (<secrets>/ui-session.key) for the board owner's address, marks it read-only (`ro`) and gives it a random id
(`rid`), and writes `stackshot_ui=<value>` to ~/.config/stackshot/render-cookie (a temp file made 0600 in the same folder, fsynced, then renamed over the target). The value is printed nowhere and
logged nowhere. <state>/render-cookies.json keeps the id, the issue and expiry times and the revoked time of each cookie, never a value. `list` shows them; `revoke <id>` marks one revoked.

The board checks the cookie in one place: `RenderCookieGuard`, a pure ASGI wrapper around the HTTP app (installed by web/app.py). A request whose cookie is signed and carries `ro` is served only when the cookie
is in the state file, not revoked and not expired (read from the file on each such request, so no cache outlives a revocation), and only for GET or HEAD of a path in `PAGE_VIEWS` or of a project's page (`_project_page_rx`); any other request gets a plain
403 and a line in the access log (id, method, path; never the value). A request with no `ro` cookie is not looked at. A request it lets through carries MARK in its scope, and then the board answers a page at the board's own address (`/<name>/canvas/<n>`, `/<name>/items/<id>`, `/<name>/`, `/<name>/closed`, `/<name>/projects`, a project's page) itself instead of
redirecting to its place in the `/` shell: that shell is served by the server at `/`, whose own state file does not hold this board's cookies, so the redirect would end in a 403 there. The cookie is never renewed (signin._ui_renewed skips it) and no route that mints a
cookie or a token is in `PAGE_VIEWS`.

The module imports the sign-in (starlette): the command needs the server extra, as `stackshot server` does."""
from __future__ import annotations
from stackshot.core import timing as _timing

import argparse
import base64
import contextlib
import datetime as dt
import fcntl
import json
import os
import re
import secrets
import sys
from pathlib import Path
from typing import Any, Iterator

from stackshot.core import config as _cfg

COOKIE_DAYS = 30
COOKIE_FILE = "~/.config/stackshot/render-cookie"      # what a headless renderer reads: one line, `stackshot_ui=<value>`; the owner board's file, and any other board's is `<this>.<board>`
STATE_FILE = "render-cookies.json"                      # under <paths.state>: ids and times only

# The paths a read-only cookie may GET or HEAD, with the board's own address (/<name>) taken off: the signed-in page views and the static files they load. Everything else is refused 403, whatever the method:
# the API (/client, /prefs, /colors, /answer*, /audit/..., /runners/... and /runners.json), the MCP and OAuth routes (/mcp, /authorize, /token, /register, /consent, /auth, /keys, /frontdoor ...), the sign-in routes (/ui/login,
# /ui/callback, /ui/logout), attachments (/items/<id>/files...), board.md and the other site files. Add a path here only when it is a page that changes nothing and hands out no credential.
_KEY = r"[A-Za-z0-9_.-]+"
PAGE_VIEWS = (
    r"/(?:index\.html)?",                                                           # the board home
    r"/boards",                                                                     # my boards
    r"/(?:closed|projects|search|canvas)",                                          # the lists (closed items, projects, search, canvases)
    r"/items/" + _KEY + r"(?:/brief|/answer-frame)?",                               # an item's page, its brief, its answer frame
    r"/canvas/[1-9][0-9]{0,9}(?:/versions/[0-9]{8}T[0-9]{6}\.[0-9]{6}Z)?(?:/raw|/revision)?",      # a canvas page, a version, its source, its revision
    r"/(?:favicon\.svg|favicon\.ico|robots\.txt|manifest\.webmanifest|icon-192\.png|icon-512\.png|icon-maskable-512\.png|apple-touch-icon\.png)",      # static files
    r"/fonts/[A-Za-z0-9_.-]+",
    r"/static/[0-9a-f]{12}\.(?:js|css)",
    r"/open",                                                                       # the Open items page (its count feed /open-counts.json is not a page and stays refused)
    r"/render-stamp",                                                               # an open page's poll: when the home was drawn and its fingerprints, both in the home's own head
    r"/runners",                                                                    # the CI runners page: a GET changes nothing, and for a render cookie it is drawn with no switch button and no form token (ui_api._runners_token_maker); /runners.json, /runners/switch and any other /runners/... stay refused
    r"/fragment-routes\.json",                                                      # the pages the app can draw inline and their boxes: route patterns and titles
    r"/audits",                                                                     # the Audits page: a GET only reads the run records; its Audit now button posts to /audit/now, refused here by its method. The admin's page (web/auth/admin.py): 403 when the cookie's address is not an admin
)
_PAGE_RX = re.compile("|".join(f"(?:{p})" for p in PAGE_VIEWS))

MARK = "render_cookie_id"      # the scope key the guard sets on a request it let through: the id of the board's own read-only cookie
REFUSE_WRITE = "refused: a render cookie reads pages only (GET and HEAD); this request would change something"
REFUSE_PATH = "refused: a render cookie reads pages only; this address is not a page view"
REFUSE_STATE = "refused: this render cookie is revoked or has expired; issue a new one on the server box"
REFUSE_UNKNOWN = "refused: this render cookie is not known to this board: issue one for this board on the server box"
REFUSE_BAD = "refused: this cookie does not verify"


def _ui():
    from stackshot.web.auth import signin
    return signin


# ----------------------------------------------------------------------------- the state file: ids and times, written atomically
def _state_path() -> Path:
    return _cfg.state(STATE_FILE)


def cookie_file() -> Path:
    """The file `issue` writes for the loaded board: render-cookie for the owner board (and a board with no front-door name), render-cookie.<board> for any other."""
    from stackshot.core import board_names as _names, behind_door_settings as _door
    try:
        board = _door.settings().board
    except Exception:  # noqa: BLE001
        board = ""
    base = Path(os.path.expanduser(COOKIE_FILE))
    if board and board != _names.OWNER_BOARD and not _names.SLUG.fullmatch(board):
        raise ValueError(f"the board name {board[:40]!r} is not a name this command writes a file for: use 1 lower-case letter then 1 to 31 lower-case letters, digits or '-' ([a-z][a-z0-9-]{{1,31}})")
    return base if not board or board == _names.OWNER_BOARD else base.with_name(f"{base.name}.{board}")


def atomic_write(path: Path, data: bytes) -> None:
    """Write `data` to `path` through a temp file in the same folder, made 0600 from the start (O_CREAT | O_EXCL), fsynced, then renamed over the target."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.{os.getpid()}.{secrets.token_hex(4)}.tmp")
    fd = os.open(str(tmp), os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    except BaseException:
        with contextlib.suppress(OSError):
            os.unlink(tmp)
        raise


def load() -> list[dict[str, Any]]:
    """The cookies the state file knows (id, issued, exp, revoked: epoch seconds, revoked null while live); [] when there is no file or it does not read."""
    try:
        rows = json.loads(_state_path().read_text(encoding="utf-8")).get("cookies", [])
    except (OSError, ValueError, AttributeError):
        return []
    return [r for r in rows if isinstance(r, dict) and isinstance(r.get("id"), str)] if isinstance(rows, list) else []


@contextlib.contextmanager
def _locked() -> Iterator[None]:
    p = _state_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(str(p.with_name(STATE_FILE + ".lock")), os.O_RDWR | os.O_CREAT, 0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        yield
    finally:
        os.close(fd)


def _save(rows: list[dict[str, Any]]) -> None:
    atomic_write(_state_path(), (json.dumps({"cookies": rows}, indent=1) + "\n").encode("utf-8"))


def _day(ts: float) -> str:
    """The ISO date of an epoch time, in the instance's timezone."""
    try:
        import zoneinfo
        tz: dt.tzinfo = zoneinfo.ZoneInfo(str(_cfg.get("instance", "timezone") or "UTC"))
    except Exception:  # noqa: BLE001
        tz = dt.timezone.utc
    return dt.datetime.fromtimestamp(ts, tz).date().isoformat()


# ----------------------------------------------------------------------------- issue, list, revoke
def issue(now: float | None = None) -> tuple[str, float, Path]:
    """Make a read-only cookie for the board owner: (its id, its expiry, the file it was written to). The value goes to the file and nowhere else."""
    s = _ui()
    from stackshot.core import invites as _invites, members as _members
    now = s._ui_now() if now is None else now
    person = _members.first()
    email = person.emails[0] if person.emails else ""
    if not email or not _invites.session_holds(email, "", now):
        raise SystemExit("render-cookie: the board's first member has no address that signs in without a Google account id, so no cookie can stand for it")
    out = cookie_file()      # before anything is stored: a board name that cannot make a file name refuses here, with nothing saved
    rid, exp = secrets.token_hex(8), int(now) + COOKIE_DAYS * 86400
    value = s._ui_sign(json.dumps({"email": email, "exp": exp, "iat": now, "ro": 1, "rid": rid}))
    with _locked():
        rows = [r for r in load() if float(r.get("exp") or 0) > now - COOKIE_DAYS * 86400]      # one that ran out a month ago is forgotten
        _save(rows + [{"id": rid, "issued": int(now), "exp": exp, "revoked": None}])
    try:
        atomic_write(out, f"{s._UI_COOKIE}={value}\n".encode("utf-8"))
    except BaseException:
        revoke(rid, quiet=True)      # a cookie nobody holds is not left valid
        raise
    from stackshot.core import access_log as _access
    _access.event("render_cookie_issue", "ok", actor="render-cookie", board=s._board(), detail={"id": rid, "expires": _day(exp)})
    return rid, exp, out


def revoke(rid: str, quiet: bool = False) -> bool:
    """Mark cookie `rid` revoked; False when no cookie has that id. Revoking one again keeps its first time."""
    s = _ui()
    with _locked():
        rows = load()
        row = next((r for r in rows if r["id"] == rid), None)
        if row is None:
            return False
        if not row.get("revoked"):
            row["revoked"] = int(s._ui_now())
            _save(rows)
    if not quiet:
        from stackshot.core import access_log as _access
        _access.event("render_cookie_revoke", "ok", actor="render-cookie", board=s._board(), detail={"id": rid})
    return True


def standing(rid: str, now: float) -> str:
    """"" when cookie `rid` may be served now, else why not: unknown, revoked or expired. Reads the state file each time: a revocation holds from the next request."""
    row = next((r for r in load() if r["id"] == rid), None)
    if row is None:
        return "unknown"
    if row.get("revoked"):
        return "revoked"
    return "expired" if float(row.get("exp") or 0) <= now else ""


# ----------------------------------------------------------------------------- the one place a request with a read-only cookie is checked
def is_page_view(method: str, path: str) -> str:
    """"" for a GET or HEAD of a page view, else the refusal's text."""
    if method not in ("GET", "HEAD"):
        return REFUSE_WRITE
    from stackshot.web import canvas_guard as _cg
    from stackshot.web.routes import my_boards_links as _mbl
    page = _cg.board_path(path)
    rest = _mbl.unprefixed_rest(page[1:])      # with no path prefix nothing takes `/<name>` off an item's address: the item's page alone is read there, as at `/items/<id>`
    if re.fullmatch("items/" + _KEY, rest):
        page = "/" + rest
    return "" if _PAGE_RX.fullmatch(page) or _project_page_rx().fullmatch(page) else REFUSE_PATH


def _project_page_rx() -> re.Pattern[str]:
    """A project's page, `/<page dir>/<slug>`: a [pages] dir (read now, as the route reads it) and one segment, never any `/<a>/<b>`. Nothing but project pages is served under a page dir; a page's answer forms
    hold no token (the page's script fetches them from /answer-tokens, which is refused)."""
    return re.compile("/" + _cfg.page_dirs_re() + r"/[A-Za-z0-9_][A-Za-z0-9_.-]*")


def _payload(raw: str) -> tuple[bool, dict[str, Any]]:
    """(the cookie says it is read-only, its payload when this server signed it else {}). The claim is read before the signature is checked so that a forged read-only cookie is refused, not treated as no cookie."""
    b = raw.partition(".")[0]
    try:
        claim = json.loads(base64.urlsafe_b64decode(b + "=" * (-len(b) % 4)).decode())
        claimed = isinstance(claim, dict) and bool(claim.get("ro"))
    except Exception:  # noqa: BLE001
        return False, {}
    if not claimed:
        return False, {}
    try:
        d = json.loads(_ui()._ui_unsign(raw) or "{}")
    except Exception:  # noqa: BLE001
        d = {}
    return True, d if isinstance(d, dict) and d.get("ro") else {}


@_timing.timed("auth")
def judge(scope: dict[str, Any]) -> tuple[str, str, str]:
    """(refusal text, reason key, cookie id) for a request: ("", "", "") when it carries no read-only cookie or the cookie may do this."""
    from starlette.requests import HTTPConnection      # not Request: a WebSocket's scope is judged here too, and Request refuses it
    s = _ui()
    raw = HTTPConnection(scope).cookies.get(s._UI_COOKIE, "")
    if "." not in raw:
        return "", "", ""
    claimed, d = _payload(raw)
    if not claimed:
        return "", "", ""
    if not d:
        return REFUSE_BAD, "bad_signature", ""
    rid = str(d.get("rid") or "")
    why = standing(rid, s._ui_now())
    if not why and float(d.get("exp") or 0) <= s._ui_now():
        why = "expired"
    if why:
        return (REFUSE_UNKNOWN if why == "unknown" else REFUSE_STATE), why, rid
    method, path = str(scope.get("method") or ""), str(scope.get("path") or "/")
    text = is_page_view(method, path)
    return (text, "write_refused" if method not in ("GET", "HEAD") else "not_a_page", rid) if text else ("", "", rid)


def _note(why: str, rid: str, method: str, path: str) -> None:
    from stackshot.core import access_log as _access
    s = _ui()
    if why == "bad_signature":
        _access.refusal("render_cookie", "refused", reason=why, board=s._board())
    elif _access.hourly(f"render_cookie:{rid}:{why}:{method}:{path}"):      # a script that keeps asking is one line an hour per request
        _access.event("render_cookie", "refused", actor="render-cookie:" + rid, board=s._board(), reason=why, detail={"id": rid, "method": method[:16], "path": path[:200]})


class RenderCookieGuard:
    def __init__(self, app: Any):
        self.app = app

    def __getattr__(self, name: str) -> Any:      # what the guard does not have itself (`state`, `router`, `routes` ...) is the app's
        return getattr(self.__dict__["app"], name)

    async def __call__(self, scope: dict[str, Any], receive: Any, send: Any) -> None:
        if scope.get("type") not in ("http", "websocket"):
            await self.app(scope, receive, send)
            return
        text, why, rid = judge(scope)
        if not text:
            if rid:      # a read-only cookie this board knows, for a page view: the mark the shell redirects read (`my_boards_links.render_read`); only this guard sets it, a request cannot
                scope = {**scope, MARK: rid}
            await self.app(scope, receive, send)
            return
        _note(why, rid, str(scope.get("method") or "GET"), str(scope.get("path") or "/"))
        if scope["type"] == "websocket":
            await send({"type": "websocket.close", "code": 1008})
            return
        body = text.encode("utf-8")
        await send({"type": "http.response.start", "status": 403, "headers": [(b"content-type", b"text/plain; charset=utf-8"), (b"content-length", str(len(body)).encode("ascii")), (b"cache-control", b"no-store")]})
        await send({"type": "http.response.body", "body": body})


def install(mcp: Any) -> None:
    """Make `mcp.http_app(...)` return the app inside the guard."""
    plain = mcp.http_app

    def http_app(*a: Any, **kw: Any) -> Any:
        return RenderCookieGuard(plain(*a, **kw))
    mcp.http_app = http_app


# ----------------------------------------------------------------------------- the command
def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="stackshot render-cookie", description="On the server box: a read-only session cookie for a headless renderer. The cookie is signed with the board's key, works 30 days, "
                                "and serves GET and HEAD of the signed-in page views only. The value is written to ~/.config/stackshot/render-cookie (0600) and never printed. "
                                "Needs the server extra: uv run --extra server stackshot render-cookie ...")
    sub = p.add_subparsers(dest="cmd", required=True, metavar="{issue,list,revoke}")
    sub.add_parser("issue", help="make a cookie and write it to ~/.config/stackshot/render-cookie; prints its id, expiry date and the file's path")
    sub.add_parser("list", help="the cookies issued: id, issued, expires, revoked")
    r = sub.add_parser("revoke", help="refuse a cookie from the next request on")
    r.add_argument("id", help="the cookie's id, as `issue` and `list` print it")
    a = p.parse_args(sys.argv[1:] if argv is None else argv)
    why = _cfg.server_host_refusal()
    if why:
        print(f"render-cookie: refused: {why}. Run it on the server box: the cookie is signed with the key that stays there.", file=sys.stderr)
        return 2
    from stackshot.core import readonly as _ro
    if a.cmd != "list" and _ro.is_read_only():
        print("render-cookie: refused: " + _ro.REFUSAL, file=sys.stderr)
        return 2
    if a.cmd == "issue":
        try:
            rid, exp, out = issue()
        except ValueError as e:
            print(f"render-cookie: refused: {e}", file=sys.stderr)
            return 2
        print(f"id {rid}\nexpires {_day(exp)}\nfile {out}")
        return 0
    if a.cmd == "list":
        rows = load()
        if not rows:
            print("no render cookies")
            return 0
        print(f"{'id':<18}{'issued':<12}{'expires':<12}revoked")
        for x in rows:
            print(f"{x['id']:<18}{_day(float(x.get('issued') or 0)):<12}{_day(float(x.get('exp') or 0)):<12}{_day(float(x['revoked'])) if x.get('revoked') else '-'}")
        return 0
    if not revoke(a.id):
        print(f"render-cookie: no cookie has the id {a.id[:40]!r}; `stackshot render-cookie list` shows them", file=sys.stderr)
        return 1
    print(f"revoked {a.id}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
