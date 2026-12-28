"""behind_door.py: a board that sits behind a front door: what it reads from its own config and what it does with it.

See docs/core-modules.md, "behind_door.py": the `[behind_frontdoor]` table and the module's parts.

A key that is present but wrong is not read as absent: it refuses every call or every member, never the other way.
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
