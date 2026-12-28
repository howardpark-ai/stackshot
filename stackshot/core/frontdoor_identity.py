"""frontdoor_identity.py: the caller's identity, signed by the front door for a backend and checked by the backend (a board).

The front door learns who is calling from a header its reverse proxy sets after the sign-in check. It then calls a backend with its own credential,
which says nothing about the caller, so it adds the caller's identity as a second header the backend can check: the identity and the time it was
signed, under a keyed hash (HMAC-SHA256) of a secret the front door and the backend share.

    value = sign(secret, "alice")           "v1.<identity, base64url>.<seconds since the epoch>.<hex of the hash>"
    verify(secret, value)                   "alice", or None when the value is missing, malformed, altered, signed with another secret, older than
                                            `max_age` seconds, or dated more than MAX_FUTURE seconds ahead of the verifier's clock

Pure functions of their arguments: no file, no clock but the optional `now`, no import outside the standard library. The secret is bytes the
caller has read from its file (`core/frontdoor_files.py: read_secret`); a value that fails to verify is never explained, so a caller learns nothing
about which part was wrong.

This module is in core/ because both ends use it: the front door signs with it (`stackshot/frontdoor/identity.py` re-exports it under its old name) and a
board verifies with it (`core/behind_door.py`); the board server imports nothing of `stackshot/frontdoor/`.
"""
from __future__ import annotations

import base64
import binascii
import hashlib
import hmac
import re
import time

VERSION = "v1"
HEADER = "x-stackshot-identity"      # the header a backend reads the signed identity from
MAX_AGE = 300.0                      # seconds a signed identity is accepted after it was signed
MAX_FUTURE = 30.0                    # seconds a signed time may be ahead of the verifier's clock (clocks of two processes on one box differ by far less)
NOT_MEMBER_CODE = -32003             # the JSON-RPC error code a board refuses a list or a read with when the caller is no member; the front door tells it from a board that is down

# A Google sign-in a registration refuses (core/invites.py) travels from the board to the sign-in service as one of these words, and from there to the front door
# inside the identity the proxy sets, so the person is told in words which address signed in and why. Such an identity is a member of nothing.
REFUSALS = {
    "expired": "This invitation has expired. Ask the board's admin for a new one.",
    "unverified": "Google does not report this address as verified.",
    "other_account": "This address first joined with another Google account, or was registered anew after this account joined. An admin can remove the registration, on every board it is on, and make it again.",
    "unrecorded": "The first sign-in could not be recorded, so nothing is let in yet. Try again, or ask the person who invited you.",
    "unreadable": "The board cannot check this address's registration now. Try again, or ask the person who invited you.",
}
_BARRED = "!refused:"


def barred(why: str, address: str) -> str:
    """The identity that says the sign-in of `address` is refused for the reason `why` (a key of REFUSALS)."""
    return f"{_BARRED}{why}:{address}"


def barred_of(identity: str | None) -> tuple[str, str] | None:
    """(why, address) of an identity `barred` made; None for every other. A reason this version does not know reads as "unreadable": still refused."""
    if not identity or not identity.startswith(_BARRED):
        return None
    why, _, address = identity[len(_BARRED):].partition(":")
    return (why if why in REFUSALS else "unreadable"), address


# An agent that signed in with its key (service/agent_keys.py `sign_in`) travels the same way, as an identity of its own shape: the sign-in service makes it from a board's answer, the front door lists the one
# board it names and signs it to that board, and the board checks it against its own key store. It is no member's key and no address, whatever a members file holds, and it is never found in one.
# The shape is `!agent:<board>:<agent>:<sid>`: the sid is the store's stamp of the key (the key store's stamp), so a key issued again for the same agent is another identity and the old one is refused at once.
# A key deliberately issued as a member's own agent (`tools/agent_keys.py issue AGENT --member M`) adds `:<member>`: the identity is still the agent's (no member's key, no address); the member is only what the
# front door checks the personal brain of the agent's board against (frontdoor/provider.py `backends_of`). A release that does not know the fourth part reads such an identity as nobody's.
# A VM-held key (the key store's mark) with a member adds `:vm-held`: the member's front-door rules still hold it, and it reaches no personal brain.
AGENT_SIGNIN_EVENT = "agent_key_signin"        # the access-log events of a key sign-in and of a refusal of a key or of a call it makes (one definition for the board, the sign-in service and the front door)
AGENT_REFUSED_EVENT = "agent_key_refused"
KEY_PREFIX = "ssk_"                              # an agent key starts with this (the key store's PREFIX)
AGENT_WRONG_BOARD = "wrong-board"                # the `reason` of an `agent_key_refused` line for a call that names another board than the agent's
KEY_VIA = "agent-key"                           # the `via` of a board's token check that was answered for an agent key
_AGENT = "!agent:"
AGENT_LABEL = "agent:"      # what `oauth._who` answers for an agent signed in by its key: not a member's name or address (a member's key is a name with no colon, an address has an @)
_AGENT_BOARD = r"[a-z][a-z0-9-]{1,31}"           # a board's name (core/board_names.py)
_AGENT_NAME = r"[A-Za-z0-9][A-Za-z0-9-]{0,60}"   # an agent's name (the key store's NAME)
_AGENT_SID = r"[0-9]{1,20}"                      # the store's stamp of a key (digits)
_AGENT_MEMBER = r"(?![ ])[\x20-\x39\x3b-\x7e]{1,254}(?<![ ])"      # a member's key in the members file: a name or an address, printable ASCII (the sign-in service puts the identity in a header) with no colon
_AGENT_SHAPE = re.compile(rf"({_AGENT_BOARD}):({_AGENT_NAME}):({_AGENT_SID})(?::({_AGENT_MEMBER}))?(:vm-held)?")


def agent(board: str, name: str, sid: str, member: str = "", vm_held: bool = False) -> str:
    """The identity of the agent `name` signed in by the key the store stamps `sid` on the board `board`, marked as `member`'s own agent when one is named; "" when any is not shaped as it should be
    (nothing is made from a text that could be taken for anything else)."""
    if not all(isinstance(v, str) for v in (board, name, sid, member)):
        return ""
    text = f"{board}:{name}:{sid}" + (f":{member}" if member else "") + (":vm-held" if member and vm_held else "")
    return f"{_AGENT}{text}" if _AGENT_SHAPE.fullmatch(text) else ""


def member_shaped(member: str) -> bool:
    """Whether `member` can be named in an agent identity (a member's key: printable ASCII, no colon, no blank end)."""
    return isinstance(member, str) and re.fullmatch(_AGENT_MEMBER, member) is not None


def _agent_parts(identity: str | None) -> re.Match[str] | None:
    return _AGENT_SHAPE.fullmatch(identity[len(_AGENT):]) if identity and identity.startswith(_AGENT) else None


def agent_of(identity: str | None) -> tuple[str, str, str] | None:
    """(board, agent name, sid) of an identity `agent` made; None for every other identity, a member's key included."""
    m = _agent_parts(identity)
    return (m[1], m[2], m[3]) if m else None


def agent_member(identity: str | None) -> str:
    """The member whose own agent the identity is marked as; "" for an unmarked agent and for every identity that is no agent's."""
    m = _agent_parts(identity)
    return (m[4] or "") if m else ""


def agent_vm_held(identity: str | None) -> bool:
    """Whether the identity is a VM-held key's: its member's rules hold it, and it reaches no personal brain."""
    m = _agent_parts(identity)
    return bool(m and m[5])


# The app a person's sign-in was made with travels in the identity too, and only for a member the front door holds to it (`[frontdoor.members]` `only_backends`): the sign-in service writes
# `!app:<host of the callback address>|<member>`, the front door reads it and, where the connection is held to some backends, signs `!own:<member>` to a board, which then holds the caller to what is
# that board's own (service/member_scope.py). A board that does not know the shape finds no such member and refuses.
_APP = "!app:"
_OWN = "!own:"
_APP_SHAPE = re.compile(r"[a-z0-9.:-]{1,253}")


def with_app(app: str, identity: str) -> str:
    """`identity` with the host of the callback address its sign-in was made with; `identity` as it is when `app` is no host."""
    return f"{_APP}{app}|{identity}" if isinstance(app, str) and _APP_SHAPE.fullmatch(app) else identity


def app_of(identity: str) -> tuple[str, str]:
    """(app, identity) of what `with_app` made; ("", identity) for every other."""
    if identity.startswith(_APP):
        app, sep, who = identity[len(_APP):].partition("|")
        if sep and who and _APP_SHAPE.fullmatch(app):
            return app, who
    return "", identity


def own_only(identity: str) -> str:
    """The identity signed to a board for a connection held to some backends."""
    return _OWN + identity


def own_only_of(identity: str) -> str:
    """The member of an identity `own_only` made; "" for every other."""
    return identity[len(_OWN):] if identity.startswith(_OWN) else ""


def _b64(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).decode("ascii").rstrip("=")


def _unb64(s: str) -> bytes:
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


def _mac(secret: bytes, body: str) -> str:
    return hmac.new(secret, body.encode("ascii"), hashlib.sha256).hexdigest()


def sign(secret: bytes, identity: str, now: float | None = None) -> str:
    """The signed form of `identity`, dated `now` (the clock's time when None). An empty secret or identity signs nothing: ValueError."""
    if not secret:
        raise ValueError("an empty secret signs nothing")
    if not identity or not identity.strip():
        raise ValueError("an empty identity is not signed")
    body = f"{VERSION}.{_b64(identity.encode('utf-8'))}.{int(time.time() if now is None else now)}"
    return f"{body}.{_mac(secret, body)}"


def verify(secret: bytes, value: str | None, now: float | None = None, max_age: float = MAX_AGE) -> str | None:
    """The identity `value` was signed for, or None. The hash is compared in constant time, before anything else of the value is read."""
    if not secret or not value or not isinstance(value, str):
        return None
    parts = value.split(".")
    if len(parts) != 4 or parts[0] != VERSION:
        return None
    body = ".".join(parts[:3])
    try:
        if not hmac.compare_digest(parts[3].encode("ascii"), _mac(secret, body).encode("ascii")):
            return None
        if not parts[2].isascii() or not parts[2].isdigit():
            return None
        signed = int(parts[2])
        who = _unb64(parts[1]).decode("utf-8")
    except (UnicodeError, ValueError, binascii.Error):
        return None
    t = time.time() if now is None else now
    if t - signed > max_age or signed - t > MAX_FUTURE:
        return None
    return who or None
