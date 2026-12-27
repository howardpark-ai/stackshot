"""invites.py: registrations: a Google address an admin lets in to a board behind a front door, kept as an entry of the front door's members file.

Where the board is shared and `[behind_frontdoor] brains` lists `<board>-brain`, the entry gets that name too (`_brain_of`), and removal takes it back.

An entry the board writes carries `invited`:

    "new@example.com": {"boards": ["main"], "emails": ["new@example.com"],
                        "invited": {"by": "alice", "at": "2027-01-02T10:00:00+09:00", "google_sub": ""}}

The front door, the sign-in service and the board read it as any other member, so removing it refuses the next request. What only an invited entry asks for is
checked by the board, which is the sign-in server: the Google sign-in has to report the address as verified, the first one records the Google account's id
(`sub`), and every later one has to be that account (`admit`; the words for a refusal are `frontdoor_identity.REFUSALS`). Taking an address off its last board writes `cut_off` into `invited`: every web session and
connector sign-in made until then is refused for good (`signed_out`, `session_standing`), and the entry is kept, on no board, so a later registration or removal does not lose it. An address taken off one of
several boards stays signed in for the others; giving it that board again writes the cut-off (`_given_back`), so nothing made before reaches it. A members entry without `invited` is not touched by anything here, and a board with no
`[behind_frontdoor] members_file` is not affected at all.

An invitation nobody has joined ends `DAYS` days after an admin last sent it (`invited.at`, which registering the address again, or adding a board to it, sets anew):
from then on `admit` refuses it as `expired`. One with no recorded time counts from the day this board first ran the rule (`live_since`). Once an account has joined,
the time says nothing.

The check holds for any invited entry of the members file, whether or not this board registers people. Registering is on only with `[invites]`:

    admins    the members (their names in the members file) who may register and remove an address. Missing or empty: off, and the board has no `invite` tool
    mcp_url   the address an app adds as its MCP server (default: [auth] base_url followed by /mcp)

and only on a board that can enforce the above: `[auth] mode = "google"` with an https base_url, and `[behind_frontdoor]` members_file, board_name and
verify_secret_file (the board the sign-in service asks). `notes` says what is missing. Calling `invite` through the front door also needs [behind_frontdoor]
identity_secret_file, which is not checked here: without it the board takes the call as the account of the door's own credential. See docs/front-door.md, *Inviting a person*.

Every change of the members file is made under a lock, as one rename, and never one that loses part of the file (a name written twice) or makes it too large to read.
With a `[registry_database]` table the entries are the registry database's, read from it or from its last good copy and never from the file (`_document`); a change is made in the database first
and the file is rewritten from it afterwards (`_change_database`)."""
from __future__ import annotations

import contextlib
import copy
import datetime
import fcntl
import json
import logging
import math
import os
import re
import stat
import tempfile
import time
from dataclasses import dataclass
from typing import Any, Callable, Iterator

from stackshot.core import access_log as _access
from stackshot.core import behind_door_log as _log
from stackshot.core import behind_door_settings as _door
from stackshot.core import board_names as _names
from stackshot.core import config as _cfg
from stackshot.core import frontdoor_files as _files
from stackshot.core import readonly as _ro
from stackshot.core import registry_snapshot as _snapshot
from stackshot.core.frontdoor_config import NAME
from stackshot.registry import connect as _regdb
from stackshot.registry import exchange as _regexchange
from stackshot.registry import store as _regstore

TABLE = "invites"
KEY = "invited"                       # the key of a members entry the board wrote
PIN = "google_sub"                    # inside it: the id of the Google account that joined first ("" until one has)
SENT = "at"                           # inside it: when an admin last sent the invitation; one nobody has joined ends DAYS after it
CUTOFF = "cut_off"                    # inside it: a web session or connector sign-in made until this time is over
REMOVED = "removed_from"              # inside it: the boards taken off an entry others stayed on; giving one of them again writes a cut-off
FORMER = "former_subs"                # inside it, as an earlier release wrote it: the accounts taken off their last board, refused until the address is next registered from no board
PAGE_PATH = "/join"                   # the setup page the link names (web/routes/join.py)
LOCK_SECONDS = 2.0                    # the longest a change waits for another change of the file
DAYS = 7                              # an invitation nobody has joined holds this many days
SINCE_FILE = "invite_expiry_since"    # in [paths] state: when this board first ran the rule that ends an invitation (`live_since`)

# The redirect URIs of the apps the setup page names, added to [auth] allowed_client_redirect_uris where `takes_app_sign_ins`. Each is the one its app documents:
# exact hosts and paths. (A loopback entry written with no port takes any port, as RFC 8252 section 7.3 asks of a native app that picks one at run time.)
APP_REDIRECT_URIS = (
    # ChatGPT, the stable callback it uses with a server that names itself in its authorization answers (RFC 9207), which this sign-in does.
    # https://developers.openai.com/apps-sdk/build/auth ; https://chatgpt.com/oauth/client.json
    "https://chatgpt.com/connector_platform_oauth_redirect",
    # Claude Code. https://claude.ai/oauth/claude-code-client-metadata ; https://code.claude.com/docs/en/mcp
    "http://localhost/callback",
    "http://127.0.0.1/callback",
    # Cursor, the desktop app and the web. https://cursor.com/docs/mcp
    "http://localhost:8787/callback",
    "https://www.cursor.com/agents/mcp/oauth/callback",
)

# Why a Google sign-in is refused by a registration: the keys of frontdoor_identity.REFUSALS.
UNVERIFIED, OTHER_ACCOUNT, UNRECORDED, UNREADABLE, EXPIRED = "unverified", "other_account", "unrecorded", "unreadable", "expired"

_ADDRESS = re.compile(r"[a-z0-9._%+'-]{1,64}@(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}")
_URL = re.compile(r"https://[A-Za-z0-9.-]+(?::[0-9]{1,5})?(?:/[A-Za-z0-9._~/-]*)?")      # nothing a shell, JSON or a page reads as more than text


class InviteError(Exception):
    """A registration that cannot be made or removed: the message is what the admin is told."""


@dataclass(frozen=True)
class Settings:
    on: bool = False
    admins: tuple[str, ...] = ()
    link: str = ""                    # the setup page's address
    mcp_url: str = ""
    board: str = ""                   # this board's name in the members file
    members_file: str = ""
    brain: str = ""                   # the board's brain, which an invite gives with the board ("" = none: `_brain_of`)


def _brain_of(cfg: dict[str, Any] | None, door: _door.Settings) -> str:
    """The name of this board's brain where an invite may give it, else "". Only a board whose config says `[board] kind = "shared"` in words, so never a personal board's
    (that brain is one person's notes) nor one that says nothing; only a brain the board is told the front door has (`[behind_frontdoor] brains`); and never one the
    front door's table, where this config holds it, marks personal."""
    name = door.board + _names.BRAIN
    if str(_cfg.get("board", "kind", cfg=cfg) or "").strip().lower() != "shared" or name not in door.brains:
        return ""
    listed = _cfg.get("frontdoor", "backends", cfg=cfg)      # read as written: an entry the front door would leave out for another fault still counts
    mine = any(isinstance(b, dict) and b.get("name") == name and b.get("personal") not in (None, False) for b in (listed if isinstance(listed, list) else ()))
    return "" if mine else name


def _auth_mode(cfg: dict[str, Any] | None) -> str:
    return os.environ.get("STACKSHOT_AUTH") or os.environ.get("BOARD_MCP_AUTH") or str(_cfg.get("auth", "mode", cfg=cfg) or "")


def _admins(t: Any) -> tuple[str, ...]:
    raw = t.get("admins") if isinstance(t, dict) else None
    return tuple(dict.fromkeys(a.strip() for a in raw if isinstance(a, str) and a.strip())) if isinstance(raw, list) else ()


def wanted(cfg: dict[str, Any] | None = None) -> bool:
    """Whether the config names an admin: the board then has the `invite` tool (which says what else is missing while `settings` is off)."""
    return bool(_admins(_cfg.get(TABLE, cfg=cfg)))


def takes_app_sign_ins(cfg: dict[str, Any] | None = None) -> bool:
    """Whether this board's sign-in takes `APP_REDIRECT_URIS`: a board that can invite people, and the first board behind a front door. Every member's app signs in at the first
    board, whichever board invited them, and that board needs no `[invites]` of its own."""
    door = _door.settings(cfg)
    first = door.board == _names.OWNER_BOARD and bool(door.members_file and door.verify_file)
    return first or parse(cfg)[0].on


def parse(cfg: dict[str, Any] | None = None) -> tuple[Settings, list[str]]:
    """(the settings, the problems) of the config `cfg` (the running one when None). Off, with the reason, unless everything registering needs is there. Never raises."""
    t = _cfg.get(TABLE, cfg=cfg)
    if t is None:
        return Settings(), []
    if not isinstance(t, dict):
        return Settings(), [f"[{TABLE}] is not a table, so nobody can be invited: write [{TABLE}] with admins"]
    admins = _admins(t)
    missing: list[str] = []
    if not admins:
        missing.append(f"[{TABLE}] admins (a list of member names)")
    if _auth_mode(cfg) != "google":
        missing.append('[auth] mode = "google"')
    base = str(_cfg.get("auth", "base_url", cfg=cfg) or "").rstrip("/")
    if not _URL.fullmatch(base):
        missing.append("[auth] base_url (an https address)")
    door = _door.settings(cfg)
    if not door.members_file:
        missing.append(f"[{_door.TABLE}] members_file")
    if not NAME.fullmatch(door.board):
        missing.append(f"[{_door.TABLE}] board_name")
    if not door.verify_file:
        missing.append(f"[{_door.TABLE}] verify_secret_file")
    url = t.get("mcp_url")
    mcp_url = f"{base}/mcp"
    if url is not None:
        if isinstance(url, str) and _URL.fullmatch(url.strip()):
            mcp_url = url.strip()
        else:
            missing.append(f"[{TABLE}] mcp_url as an https address (or no mcp_url)")
    if missing:
        return Settings(), [f"[{TABLE}] is off, so nobody can be invited and there is no setup page; it needs: {'; '.join(missing)}"]
    out: list[str] = []
    if _cfg.get("frontdoor_signin", "accept_portal_token", cfg=cfg) is True:
        out.append(f"[{TABLE}] is on and [frontdoor_signin] accept_portal_token is true: whoever holds the board's machine token reaches the front door as its identity, "
                   f"and invites as that member where the member is an admin")
    at = "" if door.board == _names.OWNER_BOARD else _cfg.path_prefix(cfg)      # the root addresses of a shared host are the first board's, so another board's page is under its name
    return Settings(True, admins, base + at + PAGE_PATH, mcp_url, door.board, door.members_file, _brain_of(cfg, door)), out


def settings(cfg: dict[str, Any] | None = None) -> Settings:
    return parse(cfg)[0]


def notes(cfg: dict[str, Any] | None = None) -> list[str]:
    return parse(cfg)[1]


def address_of(text: Any) -> str:
    """`text` as the address a registration is kept by (lower case), or "" when it is no plain address."""
    a = str(text or "").strip()
    if not a.isascii() or len(a) > 254:
        return ""
    a = a.lower()
    return a if _ADDRESS.fullmatch(a) else ""


# ------------------------------------------------------------------------------------------------ the members file

class _Object(dict):
    """A JSON object that keeps every pair as written, a name written twice included."""

    def __init__(self, pairs: list[tuple[str, Any]]):
        super().__init__(pairs)
        self.pairs = pairs


def _document(path: str) -> _Object:
    """The registry the invite reads answer from, as the members file would write it: with a registry database, the database's members or those of its last good copy
    (`frontdoor_files.database_members`), never the file; without one, the members file (`_document_file`). FileError when the source cannot be used, which includes a database below the
    migration that holds an entry's other fields, `invited` among them."""
    got = _files.database_members(path)
    if got is None:
        return _document_file(path)
    pairs, _age, _source, whole = got
    if not whole:
        why = "the registry database is below the migration that holds invitations: run tools/registry_provision.py --migrate"
        _snapshot.say_once(logging.ERROR, f"registry: {why}")
        raise _files.FileError(why)
    return _Object(copy.deepcopy(pairs))


def _document_file(path: str) -> _Object:
    """The members file as parsed. FileError when it cannot be used."""
    raw = _files._read_text(path, "members_file")
    try:
        d = json.loads(raw, object_pairs_hook=_Object)
    except (ValueError, RecursionError):
        raise _files.FileError(f"members_file {os.path.expanduser(path)} is not valid JSON") from None
    if not isinstance(d, _Object):
        raise _files.FileError(f"members_file {os.path.expanduser(path)} is not a JSON object of member -> [boards]")
    return d


def _twice(value: Any) -> bool:
    """Whether an object anywhere in `value` writes a name twice: writing the file again would drop one of the two."""
    if isinstance(value, _Object):
        return len(value) != len(value.pairs) or any(_twice(v) for v in value.values())
    return isinstance(value, list) and any(_twice(v) for v in value)


def _holds(key: str, value: Any, address: str, aliases: bool = False) -> bool:
    """Whether the entry `key: value` is written with `address` (lower case) as its key or one of its sign-in addresses (or, with `aliases`, one of its aliases)."""
    texts = [key]
    if isinstance(value, dict):
        for name in ("emails", "aliases") if aliases else ("emails",):
            if isinstance(value.get(name), list):
                texts.extend(x for x in value[name] if isinstance(x, str))
    return any(x.strip().lower() == address for x in texts)


def _invitations(doc: _Object, address: str) -> list[Any]:
    """The values of the invited entries that hold `address`, every one the file writes."""
    return [v for k, v in doc.pairs if isinstance(v, dict) and KEY in v and _holds(k, v, address)]


def _held(doc: _Object, address: str) -> list[Any]:
    """`_invitations` less the entries that list no board (a person taken off their last board, kept only for the accounts to refuse): the sign-in checks speak of the rest."""
    return [v for v in _invitations(doc, address) if v.get("boards") != []]


def _former(value: Any) -> list[str]:
    inv = value.get(KEY)
    got = inv.get(FORMER) if isinstance(inv, dict) else None
    return [x for x in got if isinstance(x, str)] if isinstance(got, list) else []


def _cut_of(value: Any) -> float:
    """The cut-off of the invited entry `value` in epoch seconds: 0.0 when it has none, infinity when what is written cannot be read (nothing made holds then)."""
    inv = value.get(KEY)
    if not isinstance(inv, dict) or CUTOFF not in inv:
        return 0.0
    try:
        return datetime.datetime.fromisoformat(inv[CUTOFF]).timestamp()
    except (TypeError, ValueError):
        return math.inf


def _over(entries: list[Any], issued: Any) -> bool:
    """Whether what was made at `issued` (epoch seconds, None when no time is known) is over by a cut-off of the invited entries `entries` of one address."""
    cut = max(map(_cut_of, entries), default=0.0)
    return bool(cut) and not (isinstance(issued, (int, float)) and issued > cut)


def _given_back(value: Any, adding: list[str]) -> None:
    """The entry `value` is about to be put on the boards `adding`. Where that is a return (it is on no board, or was taken off one of these), every web session and
    connector sign-in made until now is over."""
    inv = value.get(KEY) if isinstance(value, dict) else None
    if not isinstance(inv, dict):
        return
    back = all(str(b).endswith(_names.BRAIN) for b in value["boards"])
    gone = [b for b in inv.get(REMOVED) or [] if isinstance(b, str)]
    if not (back or FORMER in inv or set(gone) & set(adding)):      # FORMER: an earlier release took the last board off and wrote no cut-off
        return
    inv[CUTOFF] = _now().isoformat()
    inv.pop(FORMER, None)
    rest = [] if back else [b for b in gone if b not in adding]
    if rest:
        inv[REMOVED] = rest
    else:
        inv.pop(REMOVED, None)


def _pin_of(value: Any) -> str | None:
    """The account id an invited entry has recorded, "" for none yet, None when the entry's `invited` cannot be read."""
    inv = value.get(KEY)
    if not isinstance(inv, dict) or not isinstance(inv.get(PIN, ""), str):
        return None
    return inv.get(PIN, "")


def _now() -> datetime.datetime:
    return datetime.datetime.now(_cfg.tz())


def _time_of(text: Any) -> datetime.datetime | None:
    """The time `text` writes (ISO 8601; one with no zone is the board's), None when it writes none."""
    try:
        t = datetime.datetime.fromisoformat(text)
    except (TypeError, ValueError):
        return None
    return t if t.tzinfo else t.replace(tzinfo=_cfg.tz())


def live_since() -> datetime.datetime | None:
    """When this board first ran the rule that ends an invitation: `[paths] state`/invite_expiry_since, written once (the server does at its start). An invitation
    with no recorded time counts from it. None while it can be neither read nor written, and such an invitation then does not end."""
    p = _cfg.state(SINCE_FILE)
    try:
        if not p.exists() and not _ro.is_read_only():
            with contextlib.suppress(FileExistsError), open(p, "x", encoding="utf-8") as f:
                f.write(_now().isoformat(timespec="seconds") + "\n")
        return _time_of(p.read_text(encoding="utf-8").strip())
    except (OSError, UnicodeError):
        return None


def _ends(value: Any) -> datetime.datetime | None:
    """When the invitation of the invited entry `value` ends if nobody joins it; None when there is no time to count from, so it does not end."""
    inv = value.get(KEY)
    sent = (_time_of(inv.get(SENT)) if isinstance(inv, dict) else None) or live_since()
    return sent + datetime.timedelta(days=DAYS) if sent else None


def _expired(held: list[Any]) -> bool:
    """Whether the invited entries `held` of one address are an invitation that has ended: no account has joined with any of them, and the time of each is up."""
    if not held or any(_pin_of(v) != "" for v in held):
        return False
    now = _now()
    return all(end is not None and end <= now for end in map(_ends, held))


def _send(value: Any) -> None:
    """The invitation of `value` is sent now: its DAYS start over."""
    value[KEY][SENT] = _now().isoformat(timespec="seconds")


def _members_path() -> str | None:
    """The members file this board checks registrations against: None when it reads no members file, "" when it was told to and the key names no file."""
    door = _door.settings()
    return door.members_file if door.members else None


@contextlib.contextmanager
def _locked(real: str) -> Iterator[None]:
    fd = os.open(real + ".lock", os.O_RDWR | os.O_CREAT | getattr(os, "O_CLOEXEC", 0), 0o600)
    try:
        until = time.monotonic() + LOCK_SECONDS
        while True:
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                if time.monotonic() >= until:
                    raise InviteError("the members file is being changed by someone else: try again in a moment") from None
                time.sleep(0.02)
        yield
    finally:
        os.close(fd)


def _write(real: str, doc: _Object) -> None:
    """`doc` in the place of the file `real`, as one rename, with the file's mode."""
    data = (json.dumps(doc, indent=2, ensure_ascii=False) + "\n").encode("utf-8")
    if len(data) > _files.MAX_BYTES:
        raise InviteError(f"the members file would grow past {_files.MAX_BYTES} bytes, which no reader takes, so it is not changed")
    mode = stat.S_IMODE(os.stat(real).st_mode)
    fd, part = tempfile.mkstemp(dir=os.path.dirname(real), prefix=".members-", suffix=".part")
    try:
        with os.fdopen(fd, "wb") as f:
            os.fchmod(f.fileno(), mode)
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        os.replace(part, real)
    finally:
        with contextlib.suppress(FileNotFoundError):
            os.unlink(part)


def _change(path: str, edit: Callable[[_Object], tuple[Any, bool]], event: str = "member_change", actor: str = "", account: str = "", board: str = "",
            prepare: Callable[[Any], None] | None = None) -> Any:
    """Run `edit` on the members read under the lock (the database's where there is one, `_change_database`, else the file's): it returns (the answer, whether it changed the document).
    InviteError when they cannot be read or written.
    A change that is written leaves one line in the access log (core/access_log.py): `event`, who made it, whose entry, and what changed field by field."""
    if _ro.is_read_only():
        raise InviteError(_ro.REFUSAL)
    if _regdb.configured():
        return _change_database(path, edit, event, actor, account, board, prepare)
    real = os.path.realpath(os.path.expanduser(path))
    try:
        with _locked(real):
            doc = _document_file(real)
            if _twice(doc):
                raise InviteError(f"the members file {real} writes a name twice, so changing it here would lose one: fix the file first")
            before = json.loads(json.dumps(doc))
            answer, changed = edit(doc)
            if changed:
                _write(real, doc)
                _access.event(event, "ok", actor=actor, account=account, board=board, changes=_access.diff(before, doc))
            return answer
    except _files.FileError as e:
        raise InviteError(str(e)) from None
    except UnicodeError:
        raise InviteError(f"the members file {real} holds text that cannot be written back, so it is not changed") from None
    except OSError as e:
        raise InviteError(f"the members file {real} cannot be changed: {e.strerror or type(e).__name__}") from None


def _change_database(path: str, edit: Callable[[_Object], tuple[Any, bool]], event: str, actor: str, account: str, board: str, prepare: Callable[[Any], None] | None = None) -> Any:
    """`_change` with a registry database: `edit` runs on the members as the registry database holds them, under the lock of its state row, and the database is written first
    (one transaction). Only then are both files rewritten from the database (`registry/exchange.py`): a file that cannot be written is logged by its class and does not fail the change. InviteError
    when the database cannot be read or written (naming its class, never a password or a row)."""
    try:
        with _regstore.writing() as w:
            doc = _Object(w.read().members)
            before = json.loads(json.dumps(doc))
            answer, changed = edit(doc)
            if changed:
                if prepare:
                    prepare(w)      # rows the members write relies on, in the same transaction
                w.put_members(list(doc.items()))
    except InviteError:
        raise
    except Exception as e:      # noqa: BLE001  (the driver's errors, a password file, a database that is not loaded)
        raise InviteError(f"the registry database cannot be changed ({_regstore.why(e)}): nothing was written") from None
    if changed:
        from stackshot.registry import reader as _regreader
        _regreader.reset()      # the invite reads that follow in this process see the write, not the read of up to `cache_seconds` ago
        _access.event(event, "ok", actor=actor, account=account, board=board, changes=_access.diff(before, doc))
        _regexchange.export_quietly(path)
    return answer


# ------------------------------------------------------------------------------------------------ the sign-in

def _refusal(held: list[Any], account: str, verified: Any) -> str:
    """The key of the refusal the invited entries `held` give a sign-in of `account`, "" when none."""
    if account and any(account in _former(v) for v in held):
        return OTHER_ACCOUNT
    if not (verified is True or (isinstance(verified, str) and verified.lower() == "true")):      # Google's token check says it as text, and "false" is not empty
        return UNVERIFIED
    pins = [_pin_of(v) for v in held]
    if not account or None in pins:
        return UNREADABLE
    if any(p and p != account for p in pins):
        return OTHER_ACCOUNT
    return EXPIRED if _expired(held) else ""


def admit(email: Any, sub: Any, verified: Any) -> str:
    """Why the registrations refuse this Google sign-in (the address, the account's id and Google's `email_verified` of the token): a key of
    `frontdoor_identity.REFUSALS`, or "" when none holds it back:
    the address has no invited entry, or the account is the one that entry recorded. The first verified sign-in of an invited address records its account."""
    path = _members_path()
    if path is None:
        return ""
    address = str(email or "").strip().lower()
    account = sub if isinstance(sub, str) else ""
    try:
        held = _held(_document(path), address)
    except _files.FileError as e:
        _log._tell(str(e))
        return UNREADABLE
    if not held:
        return ""
    why = _refusal(held, account, verified)
    if why:
        _access.refusal("invite_refused", "refused", actor=address, account=address, board=_door.settings().board, reason=why)      # this runs at every call of a person's token: written once an hour
        return why
    pins = [_pin_of(v) for v in held]
    if all(pins):
        return ""

    recorded: list[bool] = []

    def pin(doc: _Object) -> tuple[str, bool]:
        now_held = _held(doc, address)
        why = _refusal(now_held, account, verified)      # what is read under the lock decides
        if why:
            return why, False
        changed = False
        for value in now_held:
            if not _pin_of(value):
                value[KEY][PIN] = account
                changed = True
        recorded[:] = [changed]
        return "", changed
    try:
        got = _change(path, pin, "invite_accepted", address, address, _door.settings().board)
    except InviteError as e:
        _log._tell(f"a first sign-in was not recorded: {e}")
        got = UNRECORDED
    if got:
        _access.refusal("invite_refused", "refused", actor=address, account=address, board=_door.settings().board, reason=got)
    elif recorded and recorded[0]:
        _personal_board_due(address, _door.settings().board)
    return got


def _personal_board_due(address: str, board: str) -> None:
    """The one line a sign-up leaves for the owner: this address has no personal board yet if none was made by hand. Nothing is made here (`stackshot board-personal` makes it; core/personal_boards.py)."""
    _access.event("personal_board_due", "ok", actor=address, account=address, board=board)


def invited(path: str, address: str) -> bool:
    """Whether the members of `path` hold an invited entry for `address`. FileError when their source cannot be used."""
    return bool(_invitations(_document(path), address.strip().lower()))


def session_account(email: str, sub: str) -> str:
    """What a browser session keeps of the account: its id for an invited address, "" for every other."""
    path = _members_path()
    try:
        return sub if path and invited(path, email) else ""
    except _files.FileError:
        return sub


def signed_out(email: Any, issued: Any) -> bool:
    """Whether a sign-in of `email` made at `issued` is over because the address has been taken off a board since. False when the members cannot be read: `admit` refuses that sign-in itself."""
    path = _members_path()
    if path is None:
        return False
    try:
        found = _invitations(_document(path), str(email or "").strip().lower())
    except _files.FileError as e:
        _log._tell(str(e))
        return False
    return _over(found, issued)


def session_holds(email: str, sub: str, issued: Any = None) -> bool:
    """Whether a browser session of `email`, begun by the Google account `sub` at `issued`, still holds: it was made after the address's cut-off, where it has one, and an invited
    address needs the very account its entry has recorded now."""
    return session_standing(email, sub, issued) is True


def session_standing(email: str, sub: str, issued: Any = None) -> bool | None:
    """`session_holds`, with None when the members cannot be read, which says nothing of the account."""
    path = _members_path()
    if path is None:
        return True
    try:
        doc = _document(path)
    except _files.FileError as e:
        _log._tell(str(e))
        return None
    address = email.strip().lower()
    if _over(_invitations(doc, address), issued):
        return False
    held = _held(doc, address)
    return not held or (bool(sub) and all(_pin_of(v) == sub and sub not in _former(v) for v in held))


def agent_member_in(path: str, member: str, issued: float) -> bool:
    """Whether the member `member` (a key of the members of `path`) is in, for an agent key marked as theirs and issued at `issued` (epoch seconds): where the board wrote their entry as an invitation, an account has
    joined with it, and the key is newer than its cut-off (a removal, or a return from one, ends what was made before). False for a member with no entry, and when the members cannot be read."""
    try:
        held = [v for k, v in _document(path).pairs if k.strip() == member]
    except _files.FileError as e:
        _log._tell(str(e))
        return False
    return bool(held) and all(not isinstance(v, dict) or KEY not in v or (bool(_pin_of(v)) and not _over([v], issued)) for v in held)


# ------------------------------------------------------------------------------------------------ registering and removing

def pending(s: Settings) -> list[tuple[str, datetime.datetime | None]]:
    """The invitations of this board nobody has joined: (address, when it ends or ended), the soonest end first. Changes no entry. InviteError when the members
    cannot be read."""
    try:
        doc = _document(s.members_file)
    except _files.FileError as e:
        raise InviteError(str(e)) from None
    got = {k.strip().lower(): _ends(v) for k, v in doc.pairs if isinstance(v, dict) and KEY in v and _listed_on(v, s.board) and _pin_of(v) == ""}
    return sorted(got.items(), key=lambda x: (x[1] is None, x[1].timestamp() if x[1] else 0, x[0]))


def _written_as(entries: list[tuple[str, Any]]) -> set[str]:
    """Every key, alias and sign-in address of the members entries `entries` (pairs of key and value)."""
    out: set[str] = set()
    for key, value in entries:
        out.add(key)
        for name in ("emails", "aliases"):
            if isinstance(value, dict) and isinstance(value.get(name), list):
                out.update(x for x in value[name] if isinstance(x, str))
    return out


def register(address: str, by: str, s: Settings, anew: Callable[[set[str]], None] | None = None) -> tuple[bool, bool]:
    """Register `address` (as `address_of` gives it) on this board and its brain (`s.brain`), by the admin `by`. (whether the registration is new or gained a board, whether an account has joined with it already).
    Where this puts the person on the board, `anew` is first given every name their entry is written with (it takes back what was issued to them before; an InviteError from it changes
    nothing), and an entry that was on no board keeps no `admin` mark and no earlier place in the file: a member invited again is an ordinary one. An invitation nobody has joined is
    thereby sent again: its DAYS start over, which is written."""
    wanted_names = [s.board, *([s.brain] if s.brain else [])]
    created: list[bool] = []      # set when this call wrote a new entry: only a person new to the file is due a personal board

    def own_label(doc: _Object) -> None:
        """InviteError when another entry listed on this board or its brain would be written under the same member label (`members.write_label`) as `address`."""
        from stackshot.core import members as _members
        label = lambda name: _members.write_label(_members.Person(name)).casefold()
        for k, v in doc.pairs:
            if k.strip().lower() != address and label(k) == label(address) and any(_listed_on(v, n) for n in wanted_names):
                raise InviteError(f"{address} would be written under the same member name as {k}, a member of this board: use another address")

    def add(doc: _Object) -> tuple[tuple[bool, bool], bool]:
        holders = [(k, v) for k, v in doc.pairs if _holds(k, v, address, aliases=True)]
        if not holders:
            own_label(doc)
            if anew:
                anew({address})
            created[:] = [True]
            doc[address] = _Object([])
            doc[address].update({"boards": wanted_names, "emails": [address],
                                 KEY: {"by": by, SENT: "", PIN: ""}})
            _send(doc[address])
            return (True, False), True
        key, value = holders[0]
        if (len(holders) != 1 or key.strip().lower() != address or not isinstance(value, dict) or _pin_of(value) is None
                or not isinstance(value.get("boards"), list)):
            raise InviteError(f"{address} is already written in the members file, in an entry that was not registered this way (or not only this way): "
                              f"change that entry in the file")
        joined = bool(_pin_of(value))
        missing = [n for n in wanted_names if n not in value["boards"]]
        if s.board not in missing:
            value["boards"].extend(missing)
            if not joined:
                _send(value)
            return (bool(missing), joined), bool(missing) or not joined
        own_label(doc)
        if anew:
            anew(_written_as(holders) | {address})
        back = all(str(b).endswith(_names.BRAIN) for b in value["boards"])      # on no board: back from a removal
        _given_back(value, missing)
        if back:      # the first listed member of a board runs it (members.admins), so the place is given up with the mark
            value.pop("admin", None)
            del doc[key]
            doc[key] = value
        value["boards"].extend(missing)
        if not joined:
            _send(value)
        return (True, joined), True
    got = _change(s.members_file, add, "invite_created", by, address, s.board)
    if created:
        _personal_board_due(address, s.board)
    return got


def join(member: str, boards: tuple[str, ...], path: str, by: str = "") -> bool:
    """Put each of `boards` not yet there on the boards of the entry `member` (its key in the members file `path`), as the file's lock and rename do for a registration. Nothing else of the entry
    (aliases, emails, `invited`) is touched, but that a board added to an invitation nobody has joined starts its DAYS again. Whether the file changed. InviteError when the file cannot be used or the entry has no list of boards."""
    def add(doc: _Object) -> tuple[bool, bool]:
        found = [v for k, v in doc.pairs if k == member]
        if len(found) != 1:
            raise InviteError(f"member {member} is not in the members file (once)")
        value = found[0]
        have = value.get("boards") if isinstance(value, dict) else value
        if not isinstance(have, list):
            raise InviteError(f"the entry of member {member} has no list of boards: change that entry in the file")
        missing = [b for b in boards if b not in have]
        if missing and isinstance(value, dict):
            _given_back(value, missing)
        have.extend(missing)
        if missing and isinstance(value, dict) and KEY in value and _pin_of(value) == "":
            _send(value)
        hosted = False
        if isinstance(value, dict) and isinstance(value.get("unhosted"), list):      # a board joined with its backends is hosted now: the lists show it
            now = {*boards, *(b.removesuffix("-brain") for b in boards)}
            left = [b for b in value["unhosted"] if b not in now]
            hosted = left != value["unhosted"]
            if left:
                value["unhosted"] = left
            else:
                del value["unhosted"]
        return bool(missing) or hosted, bool(missing) or hosted
    return _change(path, add, "member_boards", by, member, ",".join(boards))


def record(member: str, board: str, path: str, by: str = "") -> None:
    """Record `board` as the personal board of `member` in the registry database without hosting it: its `boards` row, the one link of the member, and the entry's `unhosted` mark, which keeps it off
    every list until `board-create` makes the board under that name. One transaction, then the files are rewritten from the database."""
    if not _regdb.configured():
        raise InviteError("a board is recorded in the registry database, and this config has none ([registry_database])")

    def add(doc: _Object) -> tuple[None, bool]:
        value = next((v for k, v in doc.pairs if k == member), None)
        if not isinstance(value, dict) or not isinstance(value.get("boards"), list):
            raise InviteError(f"member {member} has no entry with a list of boards in the registry: change that entry first")
        value["boards"].append(board)
        value["unhosted"] = [*(value.get("unhosted") or []), board]
        return None, True
    _change(path, add, "member_boards", by, member, board, prepare=lambda w: w.add_board(board, "personal"))


def _listed_on(value: Any, board: str) -> bool:
    boards = value.get("boards") if isinstance(value, dict) else value
    return isinstance(boards, list) and board in boards


def remove(address: str, s: Settings, by: str = "", gone: Callable[[set[str]], None] | None = None) -> tuple[tuple[str, ...], bool]:
    """Take this board, and its brain, from the registration of `address`. An entry left on no board stays, with no account recorded and its cut-off (`CUTOFF`); one other
    boards stay on notes this board (`REMOVED`). (the boards the registration is still on, whether an entry
    that was not registered this way still lists the address on this board).
    `gone` is given every name the removed entries are written with."""
    def take(doc: _Object) -> tuple[tuple[tuple[str, ...], bool], bool]:
        holders = [(k, v) for k, v in doc.pairs if _holds(k, v, address)]
        mine = [(k, v) for k, v in holders if isinstance(v, dict) and KEY in v]
        if not mine:
            raise InviteError(f"{address} is listed in the members file by hand, not registered this way: change that entry in the file" if holders
                              else f"{address} is not registered")
        if any(k.strip() in s.admins for k, _v in mine):
            raise InviteError(f"{address} is an admin ([{TABLE}] admins): take the name out of that list first")
        here = [(k, v) for k, v in mine if _listed_on(v, s.board)]
        if not here:
            raise InviteError(f"{address} is not registered on board {s.board}")
        if gone:
            gone(_written_as(here))
        left: list[str] = []
        for key, value in here:
            value["boards"] = [b for b in value["boards"] if b not in (s.board, s.board + _names.BRAIN)]      # the brain goes whatever `s.brain` says now
            inv = value.get(KEY)
            if value["boards"]:
                left.extend(b for b in value["boards"] if isinstance(b, str) and not b.endswith(_names.BRAIN))
                if isinstance(inv, dict):      # they stay signed in for the other boards: say this one was taken off
                    inv[REMOVED] = list(dict.fromkeys([*(inv.get(REMOVED) or []), s.board]))
            elif isinstance(inv, dict):
                inv[CUTOFF] = _now().isoformat()      # every web session and connector sign-in made until now is over
                inv[PIN] = ""      # the next registration records the account that signs in then
                inv.pop(REMOVED, None)
            else:
                del doc[key]
        listed = any(_listed_on(v, s.board) for _k, v in holders if not (isinstance(v, dict) and KEY in v))
        return (tuple(dict.fromkeys(left)), listed), True
    return _change(s.members_file, take, "invite_removed", by, address, s.board)
