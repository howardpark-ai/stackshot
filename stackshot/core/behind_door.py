"""behind_door.py: a board that sits behind a front door: what it reads from its own config and what it does with it.

A front door (`stackshot/frontdoor/`, docs/front-door.md) calls a board with its own credential and adds the caller's identity as a signed header
(`frontdoor_identity.HEADER`). A board that is told so by its config does two things with what the door holds, and nothing when it is not told:

  * it checks the signed identity of every call to its MCP endpoint: `check(value)` says who the call is for, or why it is refused; a call with no identity, or one that
    does not verify under the shared secret inside the replay window, is refused (`web/door_guard.py` is the ASGI wrapper that asks, `web/auth/oauth.py: _who` asks again
    where a tool needs the caller);
  * it reads its members from the front door's members file (one source): `members(cfg)` is the identities the file lists for this board, read at each call,
    which `core/members.py` turns into the board's people (that part is `core/behind_door_members.py`).

The `[behind_frontdoor]` table of the config:

    identity_secret_file      the secret the front door signs with. Set: the board takes calls to /mcp through the front door only. Unset: no call is checked (the board as it was)
    identity_max_age_seconds  the replay window: how old a signed identity may be (1 to 3600, default 300)
    members_file              the front door's members file ({"alice": ["main", "side"]}, member -> the backends the member is on). Set: this file is the board's list of members
    brains                    the front door's brain backends (a list of names): a name in the members file listed here is no board of the menu, the / list or the all-boards view (a board has no backend list to say so), and neither is any name ending in `-brain`
    board_name                the name this board has in the front door's [[frontdoor.backends]] and in that file (required with members_file; it must pass core/board_names.py: lower-case letters, digits and hyphens, a letter first, not a reserved word)
    verify_secret_file        the secret the sign-in service signs a token check with. Set: the board answers `GET /frontdoor/verify` (web/routes/door_verify.py) for a request that carries that signed
                              header and a bearer token: who the board's own sign-in says the token is for. Unset: the route does not exist. Independent of the other keys (a board can offer the check before it
                              takes calls through the door only). Its value must differ from identity_secret_file's: a board whose two files hold the same value answers no check

Absent table: `settings()` is all off and every function here answers "not behind a front door". A key that is present but wrong is not read as absent: a board that was told to check
identities and cannot read its secret refuses every call, and a board that was told to read its members and cannot refuses everyone (never the other way: an unreadable file lets nobody in).
`notes` says what is wrong, as every other table's notes do.

The parts: this module is the identity check and its refusal texts; the table read into settings is `core/behind_door_settings.py`, the log line and the serving flag are `core/behind_door_log.py`, the members file is
`core/behind_door_members.py`. The names of the first two are re-exported at the foot, so `behind_door.settings` still answers; code that reads one part names that part.

The module reads files and the config and imports nothing of fastmcp or the web layer (the board server does not import `stackshot/frontdoor/`; the shared code is in core/).
"""
from __future__ import annotations

import hmac
from dataclasses import dataclass
from typing import Any

from stackshot.core import behind_door_settings as _set
from stackshot.core import frontdoor_files as _files
from stackshot.core import frontdoor_identity as _ident
from stackshot.core.behind_door_log import _tell

OWN_KEY = "stackshot.door_own_only"          # true on a request of a connection the front door holds to some backends: the board holds the caller to its own
SCOPE_KEY = "stackshot.door_identity"        # the key of the request's ASGI scope the guard puts the verified identity on (a client cannot write a scope)

# What a refused call is told. HTTP 403 with one of these as plain text: never 401, which would make a front door whose backend credential is an OAuth client ask for a new token and retry.
NO_IDENTITY = "refused: this board takes calls through its front door only, and this call carries no signed identity."
BAD_IDENTITY = ("refused: the signed identity of this call is not accepted (it is altered, signed with another secret, older than this board's replay window, "
                "or dated ahead of its clock).")
NO_SECRET = "refused: this board cannot read the secret that checks a signed identity, so it accepts no call until that is fixed (the board's log says why)."
NO_VERIFY = "refused: this check takes a request from the sign-in service only, and this request carries no signed header."
BAD_VERIFY = "refused: the signed header of this request is not accepted (it is altered, signed with another secret, older than this board's replay window, or dated ahead of its clock)."
NO_VERIFY_SECRET = "refused: this board cannot read the secret that checks the sign-in service's header, so it answers no check until that is fixed (the board's log says why)."
SAME_SECRET = "refused: this board's secret for the sign-in service's header is the same as its identity secret, so it answers no check until the two differ (the board's log says why)."
VERIFY_HEADER = "x-stackshot-verify"   # the header the sign-in service signs a token check with (frontdoor_identity.sign of VERIFY_WHO under verify_secret_file)
VERIFY_WHO = "token-check"             # what the signature covers: the header proves the sender holds the secret, and carries no person
ASKING_OTHERS_HEADER = "x-stackshot-verify-others"   # sent beside it, for an agent key, while the sign-in service has other boards to ask: a "not my key" here writes no refused line (web/auth/oauth.py)


@dataclass(frozen=True)
class Check:
    who: str = ""                   # the identity the call is for ("" when refused)
    refusal: str = ""               # the text the caller is told ("" when accepted)


# ------------------------------------------------------------------------------------------------ the signed identity

def check(value: str | None, cfg: dict[str, Any] | None = None, now: float | None = None) -> Check:
    """Who the signed identity `value` (the header's text) is for, or the refusal text. Call it only for a board that checks (`settings().identity`): the secret is read now, so a rotated one applies to the next call."""
    s = _set.settings(cfg)
    if not value or not value.strip():
        return Check(refusal=NO_IDENTITY)
    try:
        secret = _files.read_secret(s.secret_file, "identity_secret_file")
    except _files.FileError as e:
        _tell(str(e))
        return Check(refusal=NO_SECRET)
    who = _ident.verify(secret.encode("utf-8"), value, now=now, max_age=s.max_age)
    return Check(who=who) if who else Check(refusal=BAD_IDENTITY)


def caller_of(scope: Any) -> str:
    """The identity the guard verified for the request whose ASGI scope this is; "" when it verified none."""
    v = scope.get(SCOPE_KEY) if hasattr(scope, "get") else None
    return v if isinstance(v, str) else ""


# ------------------------------------------------------------------------------------------------ the token check

def _holds(path: str, secret: str) -> bool:
    """Whether the identity secret file `path` holds `secret`. A file that cannot be used holds nothing: the identity check then refuses every call by itself."""
    try:
        other = _files.read_secret(path, "identity_secret_file")
    except _files.FileError:
        return False
    return hmac.compare_digest(other.encode("utf-8"), secret.encode("utf-8"))


def check_verify(value: str | None, cfg: dict[str, Any] | None = None, now: float | None = None) -> Check:
    """Whether `value` (the header's text) was signed by the sign-in service: `Check(who=VERIFY_WHO)` or the refusal text. Call it only for a board that offers the check (`settings().verify`):
    the secret is read now, so a rotated one applies to the next request. The same window as the signed identity's (`identity_max_age_seconds`). A board that also checks identities and whose two
    secret files hold the same value answers no check (the service holds the verify secret, and with the identity secret it could sign a call as anyone); only a correctly signed request is told that."""
    s = _set.settings(cfg)
    if not value or not value.strip():
        return Check(refusal=NO_VERIFY)
    try:
        secret = _files.read_secret(s.verify_file, "verify_secret_file")
    except _files.FileError as e:
        _tell(str(e))
        return Check(refusal=NO_VERIFY_SECRET)
    who = _ident.verify(secret.encode("utf-8"), value, now=now, max_age=s.max_age)
    if who != VERIFY_WHO:
        return Check(refusal=BAD_VERIFY)
    if s.identity and _holds(s.secret_file, secret):
        _tell("verify_secret_file and identity_secret_file hold the same value, so this board answers no token check until they differ: give the sign-in service a secret of its own")
        return Check(refusal=SAME_SECRET)
    return Check(who=who)


# Names that moved to the parts, still answered here for a reader that names this module (the importers in the tree name the part they read; `_SERVING` stays in behind_door_log only: an assignment to a copy would set nothing).
from stackshot.core.behind_door_log import serving  # noqa: E402,F401
from stackshot.core.behind_door_settings import MAX_AGE_LIMIT, TABLE, Settings, notes, parse, settings  # noqa: E402,F401
