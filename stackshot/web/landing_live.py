"""landing_live.py (web): what keeps the landing page (`/`, `/?board=a,b`, `/<board>`) current, as the board's own home keeps itself current.

The page is drawn per request from the boards the person is on, so there is no render stamp of its own to poll. The page carries a fingerprint of what it shows (`fingerprint`: the count cards, the
chips and the body, with the per-render age texts taken out as the board home's block fingerprints do, `ui/render_parts.py _blk_fp`); the script fetches the page's own address (uncached, with the
person's own sign-in, so the answer is what a reload would show: only boards they are on, and the same 404 for any other) when its event stream
(`?live=1`, web/live.py) says the fingerprint is no longer its own. A different one draws the changed rows in place (ui/static/rows.js) (the stream's look is shared and can be older than the page, so a value the fetched page did not show is asked again on the next two events, pings included); a row the board home's guard holds
(`ui/render_js.py _BUSY_JS`: a popover open, a field focused, text selected, an answer form holding a picked card or a typed note) is left as it is, and only when that row itself changed it shows the home's
"newer board" notice until the row is released. Signed out (a 401) shows the home's "signed out" banner and stops listening; any other failure shows its "can't reach" banner while the stream reconnects. A page whose shape
differs (a board added or taken off) reloads once, then shows the banner if the reload lands on the same fingerprint. Once an answer form has been submitted on the page, every fetch asks past the server's read cache (another board may have recorded
it)."""
from __future__ import annotations

import html
import re

from stackshot.web import i18n as _i18n
from stackshot.web import live as _live
from stackshot.web.ui import asset

SWAPPED = ("#counts", ".bchips", "#sent-notes", "#boards")      # the parts the update replaces; the header's menus and search box and the page's scripts are never touched

_JS = asset("landing-live.js")


LOOK_S = 30.0      # how often the boards of a scope are read while pages listen, one read for all of them
_META = re.compile(r'<meta name="stackshot-landing" content="([^"]*)">')


def version(page: str) -> "str | None":
    """The fingerprint a drawn landing page carries."""
    m = _META.search(page)
    return m.group(1) if m else None


def fingerprint(*parts: str) -> str:
    """The meta tag holding the fingerprint of the page's changing parts (as `ui/render_parts.py _blk_fp` makes it for a block of the board home)."""
    from stackshot.web.ui import render as R
    return f'<meta name="stackshot-landing" content="{R._blk_fp("".join(parts))}">'


def banner(as_of: str) -> str:
    """The home's connection notice (its `home.conn.*` texts and its ids), hidden until the script shows one of its three messages."""
    t = _i18n.t
    reload_btn = html.escape(t("home.conn.reload"))      # plain words: the button is the page's floating #reload, which grows into a pill while the board is newer
    signin = f'<a href="/" id="conn-signin">{html.escape(t("home.conn.signin"))}</a>'
    return (f'<div id="conn" class="conn" role="status" aria-live="polite" hidden><span class="c-down">{t("home.conn.down", as_of=html.escape(as_of))}</span>'
            f'<span class="c-new">{t("home.conn.new", btn=reload_btn)}</span><span class="c-out">{t("home.conn.out", link=signin)}</span></div>\n')


def script() -> str:
    """The script, with the board home's guard (`_BUSY_JS`) in it."""
    import json
    from stackshot.web.ui import render as R
    return "<script>" + _live.WATCH_JS + "\n" + _JS.replace("@BUSY@", R._BUSY_JS).replace("@SWAPPED@", json.dumps(list(SWAPPED))) + "</script>"
