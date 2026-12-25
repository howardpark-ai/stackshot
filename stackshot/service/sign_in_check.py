"""sign_in_check.py: whether an email address may sign in to the fleet tool's web server, which keeps no list of its own and asks here (docs/client-contract.md, *May this address sign in?*).

`POST /client/may-sign-in` `{sender, address, door}` with a pass of the key approved under `sala-web` -> `{allowed, reason, member, expires_at}`. A yes is only for a member explicitly marked admin
(`members.sign_in_list`). Member records that cannot be read are no answer (503), never a no. No line written here holds the address, the body or the sender: they are what a caller typed."""
from __future__ import annotations

import datetime as dt
import time
from typing import Any

from stackshot.core import access_log as _access
from stackshot.core import members as _members
from stackshot.fleet import caller_keys as _keys
from stackshot.service import caller_pass as _caller_pass

VERB = "may-sign-in"
CALLER = _caller_pass.SIGN_IN_SENDER         # the sender of the web server's key, exactly: a session's `sala` key covers this name on other calls and may not ask this
TTL = 600                   # seconds a yes or a no is good for
DOORS = ("relay", "app", "tailnet")
KST = dt.timezone(dt.timedelta(hours=9), "KST")


def _web_key(machine: str) -> bool:
    entry = _keys.lookup_approved(machine[len(_caller_pass.MACHINE_PREFIX):]) if _caller_pass.is_pass(machine) else None
    return bool(entry) and entry.get("sender") == CALLER and not _caller_pass.held(machine)      # a member's key is not the web server's


def _log(door: Any, reason: str, answer: str, member: str | None = None, outcome: str = "") -> None:
    _access.event("may_sign_in", outcome or ("refused" if answer == "none" else "ok"), actor=member or "unknown", reason=reason,
                  detail={"door": door if door in DOORS else "invalid", "answer": answer, "at": dt.datetime.now(KST).strftime("%Y-%m-%d %H:%M:%S KST")})


def bad_body() -> None:
    """The log line of a question whose body was no JSON object (the route answers it before `check`)."""
    _log(None, "body", "none")


def _refuse(status: int, code: str, error: str, door: Any) -> tuple[int, dict[str, Any]]:
    _log(door, code, "none")
    return status, {"error": error, "code": code}


def _decide(address: str) -> tuple[str, str | None]:
    """(the reason, the member's name or None) for an address. Raises when the records cannot be read."""
    people = _members.sign_in_list()
    wanted = address.strip().lower()
    found = next((p for p in people if wanted in (e.lower() for e in p[1])), None) if wanted.isascii() else None      # a look-alike letter that lowers to ASCII is nobody's
    member = found[0] if found else None
    if not any(admin for _name, _emails, admin in people):
        return "no_owner_list", member
    if found is None:
        return "unknown_address", None
    return ("admin" if found[2] else "not_admin"), member


def check(machine: str, body: dict[str, Any]) -> tuple[int, dict[str, Any]]:
    """`POST /client/may-sign-in` -> (status, JSON)."""
    door, address = body.get("door"), body.get("address")
    if not _web_key(machine):
        return _refuse(403, "key", f"refused: only the web server's own key, approved as `{CALLER}`, may ask who signs in", door)
    if body.get("sender") != CALLER:
        return _refuse(403, "sender", f"refused: `sender` is `{CALLER}`", door)
    if not isinstance(address, str) or not address.strip() or len(address) > 320:
        return _refuse(400, "address", "address = the email address, at most 320 characters", door)
    if door not in DOORS:
        return _refuse(400, "door", "door = " + " | ".join(DOORS), door)
    try:
        reason, member = _decide(address)
    except Exception:  # noqa: BLE001  — whatever stopped the read, there is no answer; the error's text may name an address, so it is not logged
        _log(door, "unavailable", "none", outcome="error")
        return 503, {"error": "the member records cannot be read, so there is no answer; ask again", "code": "unavailable"}
    expires = int(time.time()) + TTL
    allowed = reason == "admin"
    _log(door, reason, "yes" if allowed else "no", member)
    return 200, {"allowed": allowed, "reason": reason, "member": member, "expires_at": expires}
