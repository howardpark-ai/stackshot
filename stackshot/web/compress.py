"""compress.py: gzip for the board's larger HTML and JSON answers.

The server has no compression of its own, so the home page (a few hundred KB) and the two JSON polls (/audit/status, /runners.json) went out whole to every client that was not
behind a proxy that compresses. `gzipped(request, resp)` answers a GET or HEAD whose request accepts gzip with the body gzipped when the answer is a plain 200 HTML, JSON or text body of at
least MIN_BYTES with no content-encoding and no validator of its own; the answer gets `Content-Encoding: gzip` and `Vary: Accept-Encoding`, its other headers as they were. Anything else (a
streamed or file answer, a redirect, a body too small to gain, a client that did not ask) is returned as it is, and a failure here serves the answer whole, never refuses it.
"""
from __future__ import annotations

import gzip
import re
import sys

MIN_BYTES = 1024
_LEVEL = 5      # a 400 KB page takes a few ms; the body is mostly repeated markup, so level 5 holds nearly all of the gain of 9
_TYPES = ("text/html", "application/json", "text/plain", "text/css", "text/javascript", "application/javascript")
_GZIP = re.compile(r"(?:^|,)\s*(?:x-)?gzip\s*(?:;\s*q=([0-9.]+))?\s*(?:,|$)", re.I)


def accepts(header: str | None) -> bool:
    """Does an Accept-Encoding value ask for gzip (and not with q=0)?"""
    for m in _GZIP.finditer(header or ""):
        try:
            if m.group(1) is None or float(m.group(1)) > 0:
                return True
        except ValueError:
            continue
    return False


def _vary(resp) -> None:
    cur = resp.headers.get("vary") or ""
    if "accept-encoding" not in [x.strip().lower() for x in cur.split(",")]:
        resp.headers["vary"] = f"{cur}, Accept-Encoding" if cur else "Accept-Encoding"


def gzipped(request, resp):
    try:
        if request.method not in ("GET", "HEAD") or getattr(resp, "status_code", 0) != 200:
            return resp
        body = getattr(resp, "body", None)
        mt = str(getattr(resp, "media_type", "") or resp.headers.get("content-type", "")).lower()
        if not isinstance(body, (bytes, bytearray)) or not mt.startswith(_TYPES):
            return resp
        if "content-encoding" in resp.headers or "etag" in resp.headers or "content-range" in resp.headers:
            return resp
        _vary(resp)      # the answer differs by the request's Accept-Encoding whether or not this one is gzipped
        if len(body) < MIN_BYTES or not accepts(request.headers.get("accept-encoding")):
            return resp
        resp.body = gzip.compress(bytes(body), compresslevel=_LEVEL, mtime=0)
        resp.headers["content-encoding"] = "gzip"
        resp.headers["content-length"] = str(len(resp.body))
    except Exception as e:  # noqa: BLE001
        print(f"gzip not made: {e.__class__.__name__}: {e}", file=sys.stderr, flush=True)
    return resp
