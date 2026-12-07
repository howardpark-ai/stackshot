"""The panel, header and chrome helpers of ui/render.py: the title bar buttons, the folds and section heads, the site title, the side panel frame, its order and open state, the language switch and the
answer-box pieces every page shares. render.py imports every name below back, so `render.apply_lang` and the rest keep working. This module imports render_text and render_state, never render.py."""
import json, re
from urllib.parse import quote
from stackshot.web.i18n import t as _t
from stackshot.web.ui import explain as _xp   # the "?" control that holds a page's explainer text (explain.py)
from stackshot.web.ui import colortool as _ct   # the shared color tool's settings and script blocks (ui/colortool.py, shared/colortool.js)
from stackshot.web.ui import under
from stackshot.web.ui import PREFIX
from stackshot.web import home as _home   # the home page's three lists on that model: Your move, On agent, Waiting (home.py)
from stackshot.web import uiprefs as _up   # the signed-in person's panel order (uiprefs.py): the default order, normalize
from stackshot.web import i18n as _i18n   # the string table: a page's words in the person's language, the English ones when it has none (i18n.py)
from stackshot.core import members as _members
from stackshot.core import config as _cfg  # stackshot.toml: paths, fleet, scopes, the Machines panel, branding
from stackshot.web.ui.render_js import _AUDIT_JS
from stackshot.web.ui.render_text import esc
from stackshot.web.ui.render_state import parse_ask, RELEASE_LIST


def _panel_btn(is_open: bool = True, lang: str | None = None) -> str:
    """The summary panel's button in the title bar, in `lang` (default: the request's): drawn for an open panel (aria-expanded true, "Hide summary panel"), or for a closed one (apply_panel_open)."""
    return ('<button type="button" class="b ico pbtn" id="panel-open" aria-label="' + esc(_t("panel.button", lang)) + '" aria-controls="panel" aria-expanded="' + ("true" if is_open else "false")
            + '" title="' + esc(_t("panel.hide" if is_open else "panel.show", lang)) + '">'
            '<svg viewBox="0 0 20 20" width="18" height="18" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="1.5"><rect x="2.5" y="3.5" width="15" height="13" rx="2.5"/><path d="M12.5 3.8v12.4"/></svg></button>')
_PANEL_BTN = _panel_btn(True, "en")
_PANEL_BTN_CLOSED = _panel_btn(False, "en")   # the button as drawn for a person whose panel is stored closed (apply_panel_open)
def _theme_btn(lang: str | None = None) -> str:
    """The theme button (system, light, dark) in `lang`; the page script puts the label of the theme in use on it (js.theme.*)."""
    return _THEME_BTN.replace('aria-label="Theme: system" title="Theme: system"', 'aria-label="' + esc(_t("js.theme.system", lang)) + '" title="' + esc(_t("js.theme.system", lang)) + '"', 1)
_THEME_BTN = ('<button type="button" class="b ico theme" id="theme" aria-label="Theme: system" title="Theme: system">'
              '<svg class="i-system" viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><rect x="3" y="4" width="18" height="12" rx="2"/><path d="M8 20h8M12 16v4"/></svg>'
              '<svg class="i-light" viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4"/></svg>'
              '<svg class="i-dark" viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M21 12.8A9 9 0 1 1 11.2 3a7 7 0 0 0 9.8 9.8z"/></svg></button>')
# The reload button. It floats on every page, stacked right above the floating 'to the top' button: the same round 44 px
# button as #totop (shared CSS rule), fixed 10 px above it at the bottom right. Back to top is always shown (it does not wait for a scroll),
# so the pair is always a stack and neither moves. A full reload; the browser keeps the scroll position, every fold of every page is in localStorage and
# the panel pins again on load. One delegated listener (_RELOAD_JS) serves the button wherever the page puts it, so the board's in-place
# swap needs no re-bind; the pair sits outside every swapped block. The target of Back to top is the page's id="top" element (the board's
# main, the item page's and the project page's main). When the board is newer, the page script (draw() of _LIVE_JS and of the landing script) puts the class `new` on the button:
# it grows to the left into an accent pill (a dot and the home.conn.pill label, apply_lang puts the person's language in) and its aria-label becomes the whole notice. _FAB_PAIR is the one copy of the markup, _TOTOP_JS of its click handler.
_RELOAD_FAB = ('<button type="button" class="fab" id="reload" aria-label="Reload" title="Reload page">'
               '<svg viewBox="0 0 24 24" width="22" height="22" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round"><path d="M21 12a9 9 0 1 1-9-9c2.52 0 4.93 1 6.74 2.74L21 8"/><path d="M21 3v5h-5"/></svg><span class="fab-d"></span><span class="fab-l">New</span></button>')
_TOTOP_LINK = ('<a href="#top" id="totop" aria-label="Back to top" title="Back to top"><svg viewBox="0 0 24 24" width="22" height="22" fill="none" stroke="currentColor" stroke-width="2.5" '
               'stroke-linecap="round" stroke-linejoin="round"><path d="M6 14l6-6 6 6"/></svg></a>')
_FAB_PAIR = _RELOAD_FAB + "\n" + _TOTOP_LINK
_FAB_PAIR += _xp.SCRIPT   # the one script of every page's "?" explainers (explain.py); ahead of the color tool's, so an Escape closes an open popup before the panel it sits in
_FAB_PAIR += _ct.BODY   # the color tool's init, at the end of every page's body: it draws the Colors button into the side panel's mount (#panel-colors) and the panel in the body
# The top-level sections (Your move, On agent, Queued for release and Waiting in the main column; Machines, Runners, Anchor hub, Audit and Projects in the panel) fold like the item sections: the same details.fold
# markup.
# In the main column Your move and Queued for release render open and the others closed, the panel's sections all render open; each is remembered per browser (_FOLD_JS) and a
# fold never touched keeps that default. A hash to the section id opens it, and the in-place swap carries the live open state over. The key is the section id (distinct from every item section's and scope group's). The Tasks tiles are in the summary panel (_PANEL_JS), with Machines and Anchor hub, not in the main column.
def _top_fold(sid: str, h2: str, body: str, is_open: bool = False, aside: str = "") -> str:
    # A side-panel section carries the grip that moves it (see the panel order, below) beside the fold, not inside its <summary>: a button in a summary is nested interactive
    # content and merges its name into the summary's ("Runners Move Runners section"); beside it, the summary keeps the title as its name and the grip its own.
    grip = _pgrip(sid) if sid in _PANEL_LABELS else ""
    return f'<section id="{sid}"><details class="fold" data-fold="{sid}"{" open" if is_open else ""}><summary>{h2}</summary>{body}</details>{grip}{aside}</section>'
def new_head(n: int) -> str:
    """The heading of the Closed page's New section (the h2, its count and its "?"): the board's own page and the all-boards page's review draw it here."""
    return _xp.head(f'<h2 class="lsec">{_t("closed.new")} <span class="count">{n}</span></h2>', _xp.explain("closed-new", _t("closed.new_help"), _t("closed.new")))
def completed_head(n: int) -> str:
    """The heading of the Closed page's Last 14 days section."""
    return _xp.head(f'<h2 class="lsec">{_t("closed.last14")} <span class="count">{n}</span></h2>', _xp.explain("closed-last14", _t("closed.last14_note"), _t("closed.last14")))
def state_fold(sid: str, title: str, n: int, body: str, which: str) -> str:
    # The one heading of a state list (Your move, On agent, Queued for release, Waiting): the h2 with its count, open by default for Your move and Queued for release, and Queued for release's "?" beside it.
    # The home page's lists and the all-boards page's state sections both draw their heading here, so the two cannot drift apart.
    aside = _xp.explain("queued-release", _t("home.queued_tip"), title) if which == RELEASE_LIST else ""
    return _top_fold(sid, f'<h2>{esc(title)} <span class="count">{n}</span></h2>', body, is_open=(which in (_home.YOUR_MOVE, RELEASE_LIST)), aside=aside)
# The site title: the logo and the board's name, the home page's h1, now the first line of the header every page draws (page_header) and a link to "/"
# (the item, project, Landed and Search pages had a small grey "← title" link in its place). On the home page it is the page's h1; on the others, where
# the page's own heading is the h1 (the item's subject, the project's name, Landed, Search), the same markup is a <p>, so a page has one h1. The link takes the
# text colour and is underlined only on hover and keyboard focus (.site in the CSS). On the home page it also clears a #hash: a click on a link to "/" there
# loads the page without it. `src` is the logo's address: the home page's is relative (its markup is published as a file), the others' absolute.
def _account_title(src: str) -> str:
    """The landing page's title, `stackshot: <display name>`, a link to `/` (my_boards.account_title); '' on a server with no sign-in, which keeps the board's own title."""
    from stackshot.web.routes import my_boards as _mb      # at the call: the route module reads the sign-in, which reads this one
    return _mb.account_title(src)
def _viewer_is_admin() -> bool:
    """Whether the page being drawn is the admin's (core/members.py is_admin_viewer): Machines, Runners, Anchor hub and Audit are drawn for the admin only."""
    from stackshot.web.board_home import viewer as _viewer
    return _members.is_admin_viewer(_viewer())
def _landing() -> str:
    """Where the logo goes: `/`, the page of every board the person is on, on a server that offers one (routes/my_boards.py enabled); else this board's own home."""
    from stackshot.web.routes import my_boards as _mb      # at the call: the route module reads the sign-in, which reads this one
    return "/" if _mb.enabled() else under("/")
def _back_to_panel(key: str) -> str:
    """The button that goes from an item's own page to the same item open in the home page's side panel: `/?item=<board>/<key>` in the `/` shell (routes/my_boards_links.py item_at), `<board's home>?item=<key>` on a
    server that offers no shell (the board's own home draws the panel there too, and the panel's Full screen is what leads here)."""
    from stackshot.web.routes import my_boards as _mb      # at the call: the route module reads the sign-in, which reads this one
    href = _mb.item_at(key) if _mb.enabled() else under("/") + "?item=" + quote(key, safe="")
    return f'<div class="bback"><a class="b" href="{esc(href)}">{esc(_t("brief.back"))}</a></div>'
def _view(path: str) -> str:
    """The address of a view the side panel, the count cards and a project's name link to (`/audits`, `/runners`, `/projects`, `/<page key>`): `<path>?board=<this board>` in the `/` shell where it is offered (routes/my_boards.py own_view), else under(path)."""
    from stackshot.web.routes import my_boards as _mb      # at the call: the route module reads the sign-in, which reads this one
    return _mb.own_view(path) if _mb.enabled() else under(path)
def _at(path: str) -> str:
    """The address a form or a script of a page posts to or fetches (`/runners/switch`, `/audit/now`): the root address `path` in the `/` shell where it is offered (the shell's pages are at `/`, and these routes answer there, never moved), else under(path)."""
    from stackshot.web.routes import my_boards as _mb      # at the call: the route module reads the sign-in, which reads this one
    return path if _mb.enabled() else under(path)
def _audit_js() -> str:
    """The Audit card's script for a page's panel: its `/audit/status` and `/audit/now` at the root in the `/` shell (`_at`), as the module's text (filled with the prefix at import) otherwise."""
    return _AUDIT_JS.replace(PREFIX + "/audit/", _at("/audit/")) if PREFIX else _AUDIT_JS
def _logout_ui() -> str:
    from stackshot.web.routes import my_boards as _mb      # at the call, as `_landing` does
    return _mb.logout_ui()
def _site_title(title: str, src: str, h1: bool = False, board: str = "", named: bool = False) -> str:
    """The site title, a link to the landing page. `board` (the landing page scoped to one board, web/routes/my_boards.py) adds that board's small tag after the link; `named` makes the board's name the
    title itself and draws no tag (a person on several boards: the chips row marks the board too, so the name is shown once)."""
    tag = "h1" if h1 else "p"
    shown, mark = (board, "") if named and board else (title, board)
    return (f'<{tag} class="site"><a href="{_landing()}"><img class="logo" src="{src}" alt="" aria-hidden="true">{esc(shown)}</a>'
            + (f'<span class="btag">{esc(mark)}</span>' if mark else "") + f'</{tag}>')
# The "rendered … ago" line, drawn once for every page with the header (page_header) and kept beside the site title: grey while the page is current, warn-coloured past the stale threshold
# (_stale_s: 1.5 publish periods). `stamp_html` is the stamp span (Board.stamp); the home page's shell fingerprint passes "" (the per-render value taken out). The text of the span and the
# warn colour are kept current by the home page's tick and live update, and on every other page by _STAMP_JS (panel_tail). Under 600 px the word "rendered" is left off (.rw), the age stays.
# `tip` is the span's title text: home's (the default) is about the server's publishing; a page drawn per request says when it was drawn, since its amber only means that page is old.
_AGE_AT = "\x00age\x00"      # where the template of the rendered line puts the age (never in a translation)
def _rendered_line(stamp_html: str, tip: str | None = None) -> str:
    tip = _t("home.rendered_tip", every=f"{_every_m():g}", stale=_stale_s() // 60) if tip is None else tip
    parts = _t("home.rendered_line", age=_AGE_AT).split(_AGE_AT)      # one template, so a language can put the age first ("3m ago updated"); the words around the age are what the narrow page leaves off (.rw)
    # The age is drawn once, at the template's first {age}: a second {age} draws nothing (its place is empty, the marker never reaches the page); a template with none (a language may leave a field out) puts
    # the age span after its words, since the span carries the stale colour, the title text and the tick.
    pre, post = parts[0], "".join(parts[1:])
    rw = lambda x: f'<span class="rw">{esc(x)}</span>' if x else ""
    return f'<p class="rline">{rw(pre)}<span id="rendered" data-stale="{_stale_s()}" title="{esc(tip)}" data-xt-also>{stamp_html}</span>{rw(post)}</p>'
# The summary panel's frame: the hover strip, the aside with its five blocks (Board.panel_blocks, keyed as the home page swaps them) and the scrim. The
# home page draws it from its blocks (or their placeholders, for its shell fingerprint), every other page from Board.panel_tail; both put it after the page's <main>
# inside <div id="layout">, the grid that docks it (the CSS, _PANEL_DOCK_PX).
def _panel_frame(B: dict) -> str:
    return ('<div id="panel-edge" aria-hidden="true"></div>\n<aside id="panel" aria-label="' + esc(_t("panel.title")) + '">\n'
            '<div class="phead"><span class="ptitle">' + esc(_t("panel.title")) + '</span><button type="button" class="b ico pbtn" id="panel-close" aria-label="' + esc(_t("panel.close")) + '">&times;</button></div>\n'
            + "\n".join(f'<!--ps:{k}-->{B[k]}<!--/ps:{k}-->' for k in _up.PANEL_SECTIONS)
            + _lang_toggle()
            + '\n<div id="panel-colors-gap" aria-hidden="true"></div><div id="panel-colors"></div>'      # the color tool's mount (ui/colortool.py): the last thing in the panel, outside the sections that move, with the gap before it
            + '\n<div id="panel-menu" class="pmenu" role="menu" aria-label="' + esc(_t("panel.move_menu")) + '" hidden>'
            + "".join(f'<button type="button" role="menuitem" class="pmi" data-act="{a}" tabindex="-1">{esc(_t("panel.move." + a))}</button>' for a in _PANEL_MOVES)
            + '</div>\n<div id="panel-live" class="pvh" role="status" aria-live="polite" aria-atomic="true"></div>\n</aside>\n<div id="panel-scrim"></div>')
# The order of the side panel's sections (Machines, Runners, Anchor hub, Audit, Projects) is the signed-in person's own, kept on the server (uiprefs.py) so a PC tab and a
# phone show the same. The page is drawn in the default order and the server puts it in the person's order on the way out (apply_panel_order, called by the root
# routes' wrapper): the saved order is in the first paint, so nothing moves when the page loads, and the home page's one kept draw serves everyone. Each section is
# wrapped in <!--ps:id-->...<!--/ps:id--> in the frame so the reorder is a split on markers, never a parse of the section's own markup. The grip on each section's
# header (_pgrip; in the section, outside the fold's <summary>, at the header's right end) is the one control: dragged with a pointer (mouse, touch, pen) it moves the section, with an accent-coloured (orange) drop line where it will land; clicked, or
# focused and Enter / Space, it opens a menu of the four moves (Move up, Move down, Move to top, Move to bottom; the ones that do not apply are disabled), the way for the
# keyboard and a phone. Each move is announced in the live region and saved at once (POST /prefs/panel-order). The default order needs no control of its own: moving the sections back is moving them.
def _audit_word(table: dict, english: str, prefix: str) -> str:
    """An audit group's name or the card's note in the request's language: by the English text the audit module gives; one the table does not know stays as it is."""
    k = table.get(english)
    return _t(prefix + k) if k else english
_AUDIT_PACES = {v: k[len("audit.pace."):] for k, v in _i18n.EN.items() if k.startswith("audit.pace.")}      # an audit's pace and mode words, English -> key (audit_overview.GROUPS, _mode); the Audits page draws them through the table
_AUDIT_MODES = {v: k[len("audit.mode."):] for k, v in _i18n.EN.items() if k.startswith("audit.mode.")}
_PANEL_LABELS = {"machines": "Machines", "runners": "Runners", "anchorhub": "Anchor hub", "audit-panel": "Audit", "projects-panel": "Projects"}      # English; the section's name in the person's language is panel.sec.<id> (panel_label)
assert tuple(_PANEL_LABELS) == _up.PANEL_SECTIONS
_PANEL_MOVES = ("up", "down", "top", "bottom")      # the move menu's items; their words are panel.move.<name>
def panel_label(sid: str) -> str:
    """A side-panel section's name in the request's language."""
    return _t("panel.sec." + sid)
def _lang_toggle() -> str:
    """The language switch at the foot of the side panel: EN and KO as two buttons (the pressed one is the language in use), drawn only when a second language has loaded (i18n.available()), so a board
    with no locale folder shows none. _LANG_JS saves the choice (POST /prefs/lang) and reloads the page."""
    langs = _i18n.available()
    if len(langs) < 2: return ""
    cur = _i18n.norm(_i18n.current())
    btns = "".join(f'<button type="button" class="b plg" data-lang="{c}" lang="{c}" aria-pressed="{"true" if c == cur else "false"}" title="{esc(_t("panel.lang." + c))}">{c.upper()}</button>' for c in langs)
    return f'\n<div id="panel-lang" role="group" aria-label="{esc(_t("panel.lang"))}">{btns}</div>'
_LANG_TOGGLE_RX = re.compile(r'\n<div id="panel-lang" .*?</div>', re.S)
def strip_lang_toggle(page: str) -> str:
    """The page without its language switch. The switch saves a choice for a signed-in person (POST /prefs/lang), so a visitor who is not signed in gets none: the draw is shared, the server takes it out on the way."""
    return _LANG_TOGGLE_RX.sub("", page, count=1)
_PGRIP_SVG = ('<svg viewBox="0 0 10 16" width="10" height="16" aria-hidden="true" focusable="false"><g fill="currentColor"><circle cx="2.5" cy="3" r="1.4"/><circle cx="7.5" cy="3" r="1.4"/>'
              '<circle cx="2.5" cy="8" r="1.4"/><circle cx="7.5" cy="8" r="1.4"/><circle cx="2.5" cy="13" r="1.4"/><circle cx="7.5" cy="13" r="1.4"/></g></svg>')
def _pgrip(sid: str) -> str:
    lab = esc(panel_label(sid))
    return (f'<button type="button" class="pgrip" id="pgrip-{sid}" data-sec="{sid}" data-label="{lab}" aria-label="{esc(_t("panel.move_section", label=panel_label(sid)))}" aria-haspopup="menu" aria-expanded="false" aria-controls="panel-menu" '
            f'title="{esc(_t("panel.grip_tip"))}">{_PGRIP_SVG}</button>')
_PSEC_RX = re.compile(r"<!--ps:([a-z0-9-]+)-->(.*?)<!--/ps:\1-->", re.S)
def apply_panel_order(page: str, order) -> str:
    """The page (drawn in the default order) with the side panel's sections in `order` (made whole by uiprefs.normalize).
    A page with no side panel, or whose sections are not wrapped as _panel_frame writes them, comes back as it was."""
    want = _up.normalize(order)
    if _up.is_default(want):
        return page
    secs = {m.group(1): m for m in _PSEC_RX.finditer(page)}
    if set(secs) != set(_up.PANEL_SECTIONS):
        return page
    it = iter(want)
    return _PSEC_RX.sub(lambda m: secs[next(it)].group(0), page)

# The Closed card's "N new" sits on the label line, right after the word Closed. Where that line is too narrow for it (the card's content width, which a container query on the card measures,
# is at or under a limit that grows with the count's digits), "N new" moves up to the number line, beside the number: never clipped, never cut to the bare count. The word is the
# page's own, the string catalog's "home.new_word" in the person's language (_new_word); the limits below are the English word's (79 px for a count of one digit, 6 more for each digit up to four) plus the room a longer word needs, estimated
# per character at the badge's size (a wide character, as east-asian text has, takes 12 px, any other 7: the English word's 21 px is within the limits as they were), so a longer word
# only moves up sooner. The row then needs the number's width, the count and the word (the card's --need, estimated in px at the full sizes: 22 px digits, 12 px badge); where the card's
# content (and the 6 px of its side padding the badge may use) is narrower than that, both shrink in that proportion (the badge never under 9 px unless the word is so long that the number would then fall under its 6 px; the number then takes what the badge leaves, --nk and --bk), so the whole stays inside the card. The card is 60 px tall and its label one line either way.
def _new_word():
    """The word after the Closed card's count as the page says it, in the request's language: the catalog's "home.new_word" without its leading space."""
    return _t("home.new_word").strip()
_HNEW_LIMITS = (79, 85, 92, 98)
_HNEW_DIGIT_PX, _HNEW_SMALL_DIGIT_PX, _HNEW_SPACE_PX, _HNEW_CHAR_PX, _HNEW_WIDE_PX = 15.4, 7.2, 3.4, 7, 12
def _word_px(word):
    """The room a word takes in the badge, estimated: 7 px a character, 12 for a wide (east-asian) one."""
    import unicodedata
    return sum(_HNEW_WIDE_PX if unicodedata.east_asian_width(c) in "WF" else _HNEW_CHAR_PX for c in word)
def _hnew_need(n, new, word=None):
    """The number line's need in px, for the Closed number `n` and the count `new`, at the full sizes, without the 4 px between them: the card's --need."""
    return round(_HNEW_DIGIT_PX * len(str(n)) + _HNEW_SMALL_DIGIT_PX * len(str(new)) + _HNEW_SPACE_PX + _word_px(_new_word() if word is None else word))
def _hnew_parts(n, new, word=None):
    """The card's --nk (the number's width in px at its full 22 px size) and --bk (the badge's width per px of its font size: its digits, the space and the word at the full 12 px, over 12), for the narrow rules."""
    full = _HNEW_SMALL_DIGIT_PX * len(str(new)) + _HNEW_SPACE_PX + _word_px(_new_word() if word is None else word)
    return round(_HNEW_DIGIT_PX * len(str(n)), 1), round(full / 12, 2)
_HNEW_BF = "min(max(9px,min(12px,calc((100cqw + 2px) * 12 / var(--need,1)))),calc((100cqw + 2px - var(--nk,0) * 6px / 22) / var(--bk,1)))"      # the badge's font size: shrinks with the card as the number does, but never under 9 px, so a big count stays readable; the last term lets a very long word go under 9 px rather than leave the number under its own 6 px floor (the pair must fit)
_HNEW_UP = ("a.hcard i.hnew{position:absolute;top:9px;right:12px;margin:0;font-size:" + _HNEW_BF + "}"
            "@supports (left:anchor(--hcn right)){a.hcard i.hnew{position-anchor:--hcn;left:calc(anchor(right) + 4px);right:auto;top:auto;bottom:calc(anchor(bottom) + 2px)}}"
            "a.hcard:has(i.hnew) b{font-size:min(22px,max(6px,calc((100cqw + 2px - var(--bk,0) * " + _HNEW_BF + ") * 22 / var(--nk,1))))}")      # the number takes what the badge at its own size leaves, so the pair stays inside the card
def _hnew_css(word=None):
    """The rules that move the Closed card's "N new" up beside the number where the label line is too narrow for it, for the word `word` (default: the catalog's, _new_word)."""
    extra = max(0, _word_px(_new_word() if word is None else word) - 21)
    out = []
    for lim, cls in zip(_HNEW_LIMITS, ("", ".w2", ".w3", ".w4")):
        out.append(f"@container hcard (max-width:{lim + extra}px){{{_HNEW_UP.replace('a.hcard i.hnew', 'a.hcard i.hnew' + cls).replace('a.hcard:has(i.hnew)', 'a.hcard:has(i.hnew' + cls + ')')}}}")
    return "".join(out)
def _scoped(css: str, prefix: str) -> str:
    """css (plain rules, no at-rules) with `prefix` put before every selector."""
    return re.sub(r"([^{}]+)\{([^{}]*)\}", lambda m: ",".join(prefix + x.strip() for x in m.group(1).split(",")) + "{" + m.group(2) + "}", css)
# The panel's pin state is the page's own markup, and the signed-in person's stored choice (uiprefs.panel_open) puts it in. Every page, the item page too, is DRAWN pinned, <body class="panel-pin"> (the
# home is one kept draw for everyone, so the draw cannot differ per person); apply_panel_open turns it into the closed form, a bare <body>, for a person whose panel is stored closed, and a hover still peeks a
# closed panel open. A pin or unpin made with the button on a wide screen is saved (POST /prefs/panel-open) and so holds on the next page, reload and device.
_PANEL_BODY = '<body class="panel-pin">'
_PANEL_BODY_CLOSED = '<body>'   # the closed form of _PANEL_BODY
def apply_panel_open(page: str, is_open: bool, lang: str | None = None) -> str:
    """The page (drawn with the panel open) with the panel closed when `is_open` is false: the body without panel-pin and the button offering to show the panel, so the first paint is closed on a wide
    screen (a narrow one shows a closed drawer either way). A page with no side panel comes back as it was; only the first body tag and the first panel button are touched."""
    open_btn = _panel_btn(True, lang)
    if is_open or _PANEL_BODY not in page or open_btn not in page:
        return page
    return page.replace(_PANEL_BODY, _PANEL_BODY_CLOSED, 1).replace(open_btn, _panel_btn(False, lang), 1)
_CHROME = (('aria-label="Reload" title="Reload page"', "chrome.reload", "chrome.reload_tip"), ('aria-label="Back to top" title="Back to top"', "chrome.totop", "chrome.totop"))      # fixed English markup every page carries (the floating buttons), in the person's language by apply_lang
def apply_lang(page: str, lang: str) -> str:
    """The page (drawn in `lang` by a Board) with the language put in on the way out: <html lang>, the page scripts' words (window.SSI, the table's js.* and age.* keys in that language, ahead of the English ones the head
    carries), and the fixed chrome the pages share as constants (the floating buttons). English comes back as it was; so does a page already done (the marker id="ssi")."""
    if not isinstance(lang, str) or lang == _i18n.DEFAULT or 'id="ssi"' in page: return page
    page = page.replace('<html lang="en">', f'<html lang="{esc(lang)}">', 1)
    blob = json.dumps(_i18n.js_table(lang)).replace("</", "<\\/")
    page = page.replace('<meta charset="utf-8">', f'<meta charset="utf-8"><script id="ssi">window.SSI={blob};</script>', 1)
    for frag, aria, tip in _CHROME:
        if frag in page: page = page.replace(frag, f'aria-label="{esc(_t(aria, lang))}" title="{esc(_t(tip, lang))}"')
    page = page.replace('<span class="fab-l">New</span>', f'<span class="fab-l">{esc(_t("home.conn.pill", lang))}</span>')
    return page
def _abox(textarea: str, inner: str = "") -> str:
    """The answer box: the textarea (it carries its id) and `inner`, the form's button row (`.abtns` or `.abtns-send`: the Send button, which _ABOX_CSS lays out at the box's right, and the module's paperclip, which it puts at the left), in one bordered row."""
    return f'<div class="abox">{textarea}{inner}</div>'
# the Send arrow: sala's up arrow (16 px, stroke 2), the label only in aria-label, the button the page's main .b made a 30 px square (with a 44 px tap area on every side, that takes no room)
_SEND_ICON = '<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12 20V4M6 10l6-6 6 6"/></svg>'
def _step_done_chip(gid: str, disabled: bool = False) -> str:
    """The step form's Done chip: an accent-filled .b.done (the main button's solid --acc fill and --on-acc label) above the box at its left (_ABOX_CSS), for a step finished with nothing to say (it posts act=done, as before), and the click-open "?" that says what it does and where a note goes.
    It follows the box in the markup, so the box's Send is the form's first act button (Ctrl+Enter sends the note)."""
    return (f'<div class="astepdone aside"><button type="submit" class="b done" name="act" value="done"{" disabled" if disabled else ""}>{esc(_t("home.step_done"))}</button>'
            + _xp.explain(f"step-done-{gid}", _t("home.step_done_hint"), _t("home.step_done")) + '</div>')
def _decision_send_chip(disabled: bool = True) -> str:
    """A decision form's Confirm button (home.confirm: it confirms the picked card, which "Send" did not say), at the left of the composer: the step form's Done chip in the same place and look (an accent-filled .b.done of normal height, centred on the composer's row). It posts act=answer, the arrow's own path: the picked card and the note as one answer;
    it is greyed with the arrow until a card is picked or the note has text (the card script, _CARDS_JS), labeled home.confirm (the arrow beside it keeps home.send for a screen reader)."""
    return f'<div class="aside"><button type="submit" class="b done" name="act" value="answer"{" disabled" if disabled else ""}>{esc(_t("home.confirm"))}</button></div>'
def _send_btn(act: str, extra: str = "") -> str:
    """The box's Send button: a submit button named act (value `act`) with the up arrow, labeled by home.send for a screen reader; `extra` is more attributes (disabled, data-needs-text)."""
    return f'<button type="submit" class="b main sendbtn" name="act" value="{act}" aria-label="{esc(_t("home.send"))}"{extra}>{_SEND_ICON}</button>'
def decide_words(ask):
    """The question an ask line puts: its Decide part; an ask with no Recommend, Stakes or By (a watcher's relay or stop-waiting ask) its whole question."""
    pa = parse_ask(ask)
    return pa["decide"] if pa else re.sub(r"^Decide:\s*", "", ask).split(" · Options:")[0].strip()
def _every_m() -> float: return float(_cfg.get("publish", "every_minutes") or 10)   # read at each render: a reload is live
def _stale_s() -> int: return int(_every_m() * 60 * 1.5)
