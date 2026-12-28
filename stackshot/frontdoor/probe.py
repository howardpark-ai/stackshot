"""probe.py: one request to a part of the front door, made directly, and the failure that says a part did not do its work.

check.py and signin.py both use it: check.py asks signin.py about the verify secret, so signin.py imports this and never check.py."""
from __future__ import annotations

import http.client
from urllib.parse import urlsplit

from stackshot.core import local_socket as _local

STEP_TIMEOUT = 20.0          # one request, and the connection's handshake
INITIALIZE = (b'{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2025-03-26","capabilities":{},'
              b'"clientInfo":{"name":"stackshot-front-door-check","version":"1"}}}')


class Failed(Exception):
    """A part did not do its work: the message is what a person reads."""


def status(url: str, method: str = "GET", headers: dict[str, str] | None = None) -> int:
    """The HTTP status of one request to `url`, made directly (no proxy of the environment, no redirect followed). A POST sends an MCP initialize. Failed when nothing answers."""
    u = urlsplit(url)
    where = f"{method} {u.path or '/'}"
    try:
        if path := _local.of(url):
            c: http.client.HTTPConnection = _local.Connection(path, u.hostname or "", u.port, timeout=STEP_TIMEOUT)
        else:
            make = http.client.HTTPSConnection if u.scheme == "https" else http.client.HTTPConnection
            c = make(u.hostname or "", u.port, timeout=STEP_TIMEOUT)
        try:
            h = {"Accept": "application/json, text/event-stream", **({"Content-Type": "application/json"} if method == "POST" else {}), **(headers or {})}
            c.request(method, u.path or "/", body=INITIALIZE if method == "POST" else None, headers=h)
            return c.getresponse().status
        finally:
            c.close()
    except Exception as e:      # noqa: BLE001  (only the class: a message of the HTTP library can quote a header, and a header here can hold the token)
        raise Failed(f"{where}: no answer ({e.__class__.__name__})") from None
