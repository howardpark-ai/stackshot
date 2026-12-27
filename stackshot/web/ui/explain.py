"""ui/explain.py — the one "?" control that holds a page's explainer text, and the popup a tap opens on words that carry their explanation in an attribute.

Text that explains what a section is, or how something works, is not drawn on the page: it sits behind a small "?" next to the thing it explains (CONTRIBUTING.md, *Page
text*). `explain(key, text, what)` is the markup; CSS joins the shared stylesheet (render.Board._css) and SCRIPT ends every page's body (render._FAB_PAIR), so a page
that draws the board's chrome only has to call explain().

The popup opens on a tap or click, and on a desktop also on hover and on keyboard focus; Escape, a tap outside and tabbing away close it. The button's accessible
description is the text itself, so a screen reader says it on focus, open or not. The popup stays inside the window and inside any ancestor that clips it. An Escape that
closes it reaches no listener added after this script, so SCRIPT comes ahead of the scripts of a panel a "?" can sit in. The script is delegated on the document and
remembers the open popup by its key, so a block the home page's live refresh swaps in keeps it open.

A hover explanation (a `data-tip` or a `title`) on anything that is not a control opens the same way for a finger: a tap or click on it draws its text in a popup of
the same look, so a page writes the attribute and nothing else. A control (a link, a button, a form field, a <summary>) and whatever is inside one keep their own tap.
`data-xt-also` on an element adds its title under the text of an explanation inside it. A second tap, a tap elsewhere and Escape close the popup, and only one popup
is open at a time. A script that redraws elements with an explanation (the side panel's Audit card) says so with a `stackshot:redrawn` event."""
from __future__ import annotations

import html as _html

from stackshot.web import i18n as _i18n
from stackshot.web.ui import asset


def explain(key: str, text: str, what: str, lang: str | None = None, click_only: bool = False) -> str:
    """HTML: the "?" button and its popup. `key` names this explainer on the page (letters, digits and hyphens, one per page, the same on every draw, so an open popup
    survives a redraw); `text` is the explainer and `what` the name of the thing it explains, both plain text in the request's language (escaped here). `click_only` marks one that opens on a click or tap alone (never on hover or focus). Every element
    is phrasing content, so it may sit in a paragraph; put it beside a heading or a <summary>, not inside one, so it does not join the heading's name."""
    k = _html.escape(key, quote=True)
    label = _html.escape(_i18n.t("explain.about", lang, what=what), quote=True)
    return (f'<span class="xp" data-xp="{k}"{" data-xp-click" if click_only else ""}><button type="button" class="xp-b" id="xpb-{k}" aria-label="{label}" aria-expanded="false" aria-controls="xp-{k}" aria-describedby="xp-{k}">'
            f'<span aria-hidden="true">?</span></button><span class="xp-pop" id="xp-{k}" role="tooltip" tabindex="-1" hidden>{_html.escape(text, quote=True)}</span></span>')


def head(heading: str, tip: str) -> str:
    """HTML: a heading with its "?" beside it on one line. `heading` is the whole <h1> or <h2> element, `tip` what explain() gave; both are markup. The wrapper takes over
    the heading's margins and rule (class xp-h1 or xp-h2), so the rule still runs under the whole line."""
    return f'<div class="xp-head xp-{heading[1:3]}">{heading}{tip}</div>'


# `word-break:keep-all` keeps a word of a language written with spaces between words whole (Korean breaks inside a word without it); a word wider than the popup
# still breaks (`overflow-wrap:anywhere`).
# The popup a tap opens on an explanation in an attribute (.xt-pop) is fixed to the screen at the end of <body> (in a fragment, of its wrapper), so no panel or table clips it. On a screen with a
# finger the words say they take a tap (iOS sends a click only to an element with a pointer cursor), the CSS tooltip of a hover is off where there is no hover, and
# the two marks too small for a finger (the stale sign in a list, the box of a waiting line) get a larger target.
# The button is a 28 px target (44 px for a finger) round an 18 px circle, and it takes its own room: a line that holds one grows, so the target never lies over the words or
# a link on the line above or below. Only a heading's line, which has blank margins round it, lets a finger's target reach 4 px into them. A waiting item's rows align on
# their words, so a label stays level with a line that grew. The popup sets every inherited text property itself, since it can sit in a heading.
CSS = "\n" + asset("explain.css")

# O is the one open popup: {k: its key, h: how it opened ('hover', 'focus' or 'pin')}. A tap or click pins it; hover and focus open only a popup that is not open, so they
# never undo its pin. stackshotExplain is explain()'s markup for a script that adds an explainer to markup the server did not draw (ui/colortool.py).
# place() measures the popup while it is fixed to the screen: one that reaches past the right edge even for the one measuring pass widens a phone's layout viewport for
# that pass, which pulls a page scrolled near its end back up. A floating button (Back to top and the round buttons above it) is drawn over the pinned side panel, whose
# popups cannot rise above it: one that would lie under a button goes to the other side of its "?", or, when no room is there, stops left of the button.
# stackshotBack gives a "?" the focus back (after Escape, or a script that moved it) without opening it or scrolling to it.
# P is the one popup a tap opened on an explanation in an attribute: {h: the element, p: the popup, tag, c: its class, t: its words, i: which of the elements alike it
# is}, so a redrawn page keeps it open on the element drawn in its place. held() is the element a tap explains: the nearest with an explanation, unless the tap is on a
# control. A tap that ends a text selection opens nothing. A popup whose element has gone, been hidden or left the screen closes.
JS = asset("explain.js").removesuffix("\n")
SCRIPT = f"<script>{JS}</script>"
