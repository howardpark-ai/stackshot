"""app_links.py (web/routes): the Android App Links file.

    GET /.well-known/assetlinks.json

Android fetches it when the app is installed, with no session, to check that links of this address may open in the app, so the route has no sign-in and never redirects. The values are
the instance's, from `[android_app_links]` (`package_name`, `sha256_cert_fingerprints`), read at each request. Unset or malformed: 404 and one line on stderr.
"""
from __future__ import annotations

import re
import sys

from starlette.requests import Request
from starlette.responses import JSONResponse, PlainTextResponse, Response

from stackshot.core import config as _cfg

PATH = "/.well-known/assetlinks.json"
TABLE = "android_app_links"
_PACKAGE = re.compile(r"[A-Za-z][A-Za-z0-9_]*(\.[A-Za-z][A-Za-z0-9_]*)+")
_FINGERPRINT = re.compile(r"[0-9A-Fa-f]{2}(:[0-9A-Fa-f]{2}){31}")


def statements() -> tuple[list[dict] | None, str]:
    """(the file's content, "") from the running config, or (None, why there is none)."""
    table = _cfg.get(TABLE)
    if not isinstance(table, dict):
        return None, f"no [{TABLE}] table"
    name, prints = _cfg.ANDROID_PACKAGE_NAME.value(), _cfg.ANDROID_FINGERPRINTS.value()
    if not isinstance(name, str) or not _PACKAGE.fullmatch(name):
        return None, f"[{TABLE}] package_name is not an Android package name"
    if not isinstance(prints, list) or not prints or not all(isinstance(p, str) and _FINGERPRINT.fullmatch(p) for p in prints):
        return None, f"[{TABLE}] sha256_cert_fingerprints is not a list of SHA-256 fingerprints (32 hex pairs joined by colons)"
    return [{"relation": ["delegate_permission/common.handle_all_urls"],
             "target": {"namespace": "android_app", "package_name": name, "sha256_cert_fingerprints": [p.upper() for p in prints]}}], ""


async def assetlinks(request: Request) -> Response:
    body, why = statements()
    if body is None:
        print(f"app_links: {PATH} answered 404: {why}", file=sys.stderr, flush=True)
        return PlainTextResponse("not found", status_code=404, headers={"Cache-Control": "no-store"})
    return JSONResponse(body, headers={"Cache-Control": "no-store"})


def register(mcp) -> None:
    """Add the route to the server's `mcp`. Called once, before the page catch-all, which would send the address to the sign-in."""
    mcp.custom_route("/.well-known/assetlinks.json", methods=["GET"])(assetlinks)
