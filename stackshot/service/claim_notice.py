"""claim_notice.py: a session claim the server refuses is also one line to the session [client] session_claims_tell names (fleet/claims.py calls this once enforcing, at most once an hour
per claim). Unset, nothing is sent and the access-log line is the record."""
from __future__ import annotations

import logging
import socket
import threading

from stackshot.core import config as _cfg
from stackshot.fleet import claims as _claims
from stackshot.service import messaging as _messaging

SENDER = "stackshot session claims"
log = logging.getLogger("stackshot.claims")


def _send(to: str, text: str) -> None:
    try:
        _messaging._message(to, text, SENDER, "server", socket.gethostname(), False, name_items=False)
    except Exception as e:  # noqa: BLE001  — the access-log line is written already
        log.warning("refused claim not told to %s (%s: %s)", to, type(e).__name__, e)


def tell(session: str, holder: str, machine: str, reason: str) -> None:
    to = str(_cfg.get("client", "session_claims_tell") or "").strip()
    if to:      # its own thread: a delivery takes seconds and the claim came in on a poll
        threading.Thread(target=_send, args=(to, f"Session claim refused ({reason}): session {session or '?'} is held by {holder}, claimed by {machine}."), daemon=True).start()


_claims.ON_REFUSED.append(tell)
