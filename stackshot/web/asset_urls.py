"""The versioned addresses of the icons and the code font that every page links, read from the committed icons/ and fonts/. web/render.py imports these names back."""
import hashlib, json
from pathlib import Path
from stackshot import paths as _paths

# The board as an installed app (Chrome "Install page as app", display standalone). The manifest (/manifest.webmanifest,
# served by server.py) is fetched with credentials: Chrome fetches a manifest without cookies unless the link says
# use-credentials, and the hostname sits behind Cloudflare Access, which turns a cookieless request away. In an app window a
# target="_blank" link opens another app window whose Back closes it, so there a click on a same-origin _blank link
# navigates the window itself; links to other origins keep opening outside the app, and an ordinary browser tab is
# unchanged (items still open in a new tab). The listener is delegated on the document, so links the board's in-place
# update swaps in (_LIVE_JS) are covered without a re-bind, and the display mode is read at click time, so a page that
# moves between a tab and an app window follows the move. A click with a modifier or another button keeps its default.
# The icons' URLs carry a version, ?v=<the first 12 hex digits of the SHA-256 of the file's bytes>, so a new icon is a new URL:
# an installed app (Chrome, Android) takes its icons through the browser's HTTP cache and Cloudflare's edge, and an icon
# under an unchanged URL never reached it (the maskable icon stayed the old white one). The
# versions are read once, when this module is imported (the server's start; deploy.sh restarts it when icons/ changes),
# from the committed icons/ (auth/signin.py _APP_ICONS, and favicon.svg beside them). The version is a query string and the
# file names stay: the Cloudflare Access bypass names the icons' exact paths, which a query string keeps and a new name would
# not. server.py serves a request whose ?v= is the version of the bytes it sends as immutable; any other, as before.
ICON_DIR = _paths.ROOT / "icons"
def asset_version(p) -> str:
    """A file's version for its URL: the first 12 hex digits of the SHA-256 of its bytes; "" when it cannot be read."""
    try:
        return hashlib.sha256(Path(p).read_bytes()).hexdigest()[:12]
    except OSError:
        return ""
ICON_V = {p.name: asset_version(p) for p in sorted(ICON_DIR.glob("*")) if p.suffix in (".png", ".ico", ".svg")}
def icon_href(name: str) -> str:
    """An icon's URL with its version: /<name>?v=<version>, or /<name> for a file that is not there."""
    v = ICON_V.get(name)
    return f"/{name}?v={v}" if v else f"/{name}"
# The font of command blocks and inline code on the board and the item pages: D2Coding (Naver, SIL OFL 1.1) cut into WOFF2
# slices by unicode-range, named "Stackshot Mono" as the license asks of a changed font (stackshot/tools/font_slices.py,
# fonts/README.md), so a page downloads only the slices holding characters it shows. stackshot serves them itself from the
# committed fonts/ (auth/signin.py _FONT_PATHS). Each URL carries the version of its bytes, like the icons', so a file is kept a
# year; the @font-face has font-display:swap, so the text shows in the fallback stack until it is in.
FONT_DIR = _paths.ROOT / "fonts"
FONT_FAMILY = "Stackshot Mono"
def font_slices() -> dict:
    """{file name: its unicode-range} in @font-face order, from fonts/slices.json; empty when that file is not there."""
    try:
        return {x["file"]: x["unicodeRange"] for x in json.loads((FONT_DIR / "slices.json").read_text(encoding="utf-8"))}
    except OSError:
        return {}
FONT_SLICES = font_slices()
def font_href(name: str) -> str:
    """A font file's URL with its version: /fonts/<name>?v=<version>, unversioned when the file is not there."""
    v = asset_version(FONT_DIR / name)
    return f"/fonts/{name}?v={v}" if v else f"/fonts/{name}"
