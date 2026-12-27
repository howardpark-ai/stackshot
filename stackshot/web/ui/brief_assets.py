"""brief_assets.py — the style and the script of the item brief (ui/brief.py), and the panel the home page and the Closed review open it in.

The brief is a short view of one item: what it asks, enough to decide, and the answer box. The all-boards pages (the home `/` and the Closed review `/closed`) show it in a panel (on the right from 800 px wide, a bottom sheet below that); a title on any list row there (`ROW` in the script) opens it in place, so the page's path and its board selection never change;
/items/<key>/brief shows it as a page of its own. The renderer (ui/render_brief.py) puts CSS in every page's style, PANEL and JS on the home page and the Closed review (routes/my_boards.py).
CSS and JS are the files ui/static/brief.css and brief.js with their `__X__` and `@X@` markers filled in here.
"""
from __future__ import annotations

import html as _html

from stackshot.web.i18n import t as _t
from stackshot.web.ui import PREFIX, asset
from stackshot.web.ui.canvas import FIT_JS, LINKS_JS
from stackshot.web.ui.send_js import LEFT_JS

_NARROW = "(max-width:799.98px)"      # the complement of min-width:800px, the width the summary panel docks from
DEFAULT_W = 560      # the panel's width in px on a wide screen until a person drags it (a narrower window still gives it 48vw)
WIDTH_KEY = "ss-brief-width"      # where the dragged width is kept (localStorage, this browser only)
MIN_W, TOP_W, KEEP_BOARD = 320, 900, 360      # the narrowest it goes; the widest (also at most 70% of the window); the board column's least width beside it

# The width the person dragged the panel to, read before the first paint (a script in the home page's head): the panel is drawn from --bw, which this sets on <html> when a stored width is valid.
# The one place the bounds are (window.ssBW); the panel's script uses it. A stored value that is not a whole number of px between MIN_W and TOP_W is ignored, and one the window cannot hold is cut to the window.
HEAD = ("<script>(function(){var W=window.ssBW={key:'@KEY@',min:@MIN@,top:@TOP@,def:@DEF@,"
        "max:function(){var v=document.documentElement.clientWidth;return Math.max(W.min,Math.min(W.top,Math.round(v*.7),v-@KEEP@))},"
        "clamp:function(n){return Math.min(W.max(),Math.max(W.min,n))},"
        "read:function(){try{var s=localStorage.getItem(W.key);if(!/^[0-9]{1,4}$/.test(s||''))return null;var n=+s;return n>=W.min&&n<=W.top?n:null}catch(e){return null}},"
        "apply:function(n){var r=document.documentElement.style;if(n==null)r.removeProperty('--bw');else r.setProperty('--bw',W.clamp(n)+'px')}};"
        "W.apply(W.read())})();</script>").replace("@KEY@", WIDTH_KEY).replace("@MIN@", str(MIN_W)).replace("@TOP@", str(TOP_W)).replace("@DEF@", str(DEFAULT_W)).replace("@KEEP@", str(KEEP_BOARD))


def panel_html(own_board: str | None = None) -> str:
    """The home page's panel, empty and hidden, drawn once outside the blocks the live refresh swaps; its bar's words are in the page's language."""
    from stackshot.web.ui.render_chrome import _TOTOP_ICON
    totop = _html.escape(_t("chrome.totop"))
    def btn(act: str, key: str, glyph: str, hint: str = "") -> str:
        word = _html.escape(_t(key))
        return f'<button type="button" class="b" data-bact="{act}" aria-label="{word}" title="{word}{hint}">{glyph}</button>'
    from stackshot.web.routes import my_boards_links as _links      # at the call: the route module reads the sign-in, which reads this one
    name = _links.panel_board() if own_board is None else own_board      # a page that draws the rows of boards names the one it serves itself (the rows' links name it); any other page asks the server
    own = f' data-own="{_html.escape(name, quote=True)}"' if name else ""      # this board's name in the `/` shell: a row of this page's own board links `/?item=<this name>/<id>`, and keyOf reads that as the bare id (a row of another board is marked `data-bd`)
    grip = (f'<div id="brief-resize" role="separator" aria-orientation="vertical" tabindex="0" aria-label="{_html.escape(_t("brief.resize"))}" '
            f'aria-valuemin="{MIN_W}" aria-valuemax="{TOP_W}" aria-valuenow="{DEFAULT_W}"></div>')      # on a wide screen only (the CSS hides it below 800 px)
    return ('<div id="brief-scrim" hidden></div><aside id="brief" role="dialog" aria-labelledby="brief-title" tabindex="-1"' + own + ' hidden>' + grip +
            '<div class="brief-top"><span class="bgrab" aria-hidden="true"></span><div class="brief-bar">'
            + btn("prev", "brief.prev", "&#8249;", " (k)") + btn("next", "brief.next", "&#8250;", " (j)")
            + f'<a class="b" data-bact="full">{_html.escape(_t("brief.full"))}</a>'
            + btn("close", "brief.close", "&#215;", " (Esc)")
            + '</div></div>'
            + f'<button type="button" class="fab" id="brief-totop" data-bact="top" aria-label="{totop}" title="{totop}">{_TOTOP_ICON}</button>'
            + '<div id="brief-main"></div></aside><div id="brief-toast" role="status" hidden></div>')


CSS = ("\n" + asset("brief.css")).replace("__NARROW__", _NARROW).replace("__DEF__", str(DEFAULT_W))

# One script for both places. On the home page it opens the brief of the row whose title was clicked in the panel (the address becomes ?item=<key>: Back, Escape and the close button
# close it) and says when the open item changed under it. In both places an answer is the page's own form, posted to the one answer route with `Accept: application/json`;
# the brief read again with ?sent=<code> says what happened, and is drawn in place. Nothing here leaves the page by itself: a brief that cannot be read says so, with a link.
#
# What he has picked or written and not sent is a draft, one per item (D), kept in sessionStorage so it comes back after the detail view, the full screen view or a reload;
# where the browser keeps nothing, leaving asks first. A draft's fields: c the picked value, l that card's words, r the question the pick was made on (the form's ref),
# t the note, f the kind of box the note was written in (ask, step, comment), h a note that no longer fits the item's box (offered, never put in another kind of box by
# itself), x the words of a pick that was dropped because the question changed, e why the last send failed, s a send under way.
_TO_ITEM = "function ssToItem(k,p){k=keyAt(p||'@ROOT@/items/',k);if(!k)return false;if(P)open(k,cur?'step':'click');else location.href=page(k)}"      # a link to an item in a canvas frame (p: the address its items start at, the frame's data-items): the panel opens it, on the board the frame is of (the brief's own page goes to it)
JS = asset("brief.js").removesuffix("\n").replace("__NARROW__", _NARROW).replace("@LEFT@", LEFT_JS).replace("@FIT@", FIT_JS + LINKS_JS + _TO_ITEM).replace("@ROOT@", PREFIX)
