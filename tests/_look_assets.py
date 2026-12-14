"""tests/_look_assets.py: the logo file for the browser look checks that draw a page without the board's server behind it.

A page names its logo as `<img src="/favicon.svg?v=<hash>">` (the board's own route, routes/board_pages.py, serves icons/favicon.svg there). A check that opens a saved page from `file://` (tests/explain_check.py)
or serves a drawn page from a stand-in (tests/account_pages_check.py) has no such route, so the screenshot showed a broken-image icon the live app never shows. Both take the real icon file from here:

    inline_favicon(html)   the page with the logo's address replaced by the icon's own bytes (a data: address), for a page opened from a file
    asset(path)            (content type, bytes) of an address the stand-in answers from the icons folder (the logo), else None, for a stand-in that serves pages
"""
import base64, os, pathlib, re

FAVICON = pathlib.Path(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))) / "icons" / "favicon.svg"
_ADDRESS = re.compile(r'(\bsrc=")/favicon\.svg(?:\?v=[0-9a-f]+)?(")')


def inline_favicon(html: str) -> str:
    uri = "data:image/svg+xml;base64," + base64.b64encode(FAVICON.read_bytes()).decode()
    return _ADDRESS.sub(lambda m: m.group(1) + uri + m.group(2), html)


def asset(path: str):
    if path.split("?", 1)[0] == "/favicon.svg":
        return "image/svg+xml", FAVICON.read_bytes()
    return None
