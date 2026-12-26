"""fragment.py (web/ui): a board page as a content-only FRAGMENT, for a shell that owns the page frame (docs/board-ui.md).

A request with the header `X-Sala-Shell: 1` gets, in place of the full page, the page's own content: its <main>, the page's styles, the page's scripts and the page's words. A request
without the header gets the page as before. `to_fragment` is a pure string function on the page the renderers drew (the home is one kept draw per person, so the frame cannot be left out at
draw time); the page-frame helpers (`_PANEL_BODY`, `page_header`, `panel_tail`) draw what it takes out and what it keeps, so every page they open has a fragment form. The server stage that calls
it is `app.py` `_fragment`, which also marks every page answer `Vary: X-Sala-Shell`.

Shape (one element, no document wrapper):
  <div data-ss-fragment="1" data-title="TAB TITLE" data-lang="en" style="display:contents">
    <style data-ss-style>...</style>                  the page's own <head> styles
    <main ...>...</main>                              the page's content, header (title, counts, search) included; without the panel button
    <meta ...> / other markup the page keeps after <main>   (the item side panel's markup, the home's stackshot-* metas)
    <script type="text/plain" data-ss-part>JS</script> ...  the page's scripts, inert until SSI_init runs them, in page order
    <script data-ss-boot>...</script>                 defines window.SSI_init (the one script that must run as inserted)
  </div>
The home (address "/") and an item page also drop the header's site title, a link to "/": a shell's own bars name the page. Every other page drops it where the header opens under the account title (a server
of several boards); on a one-board server the title stays, since it names the board. Without the title the updated time shows only once it is stale.
Left out: html/head/body, #layout, the summary panel (#panel and its edge, scrim), the panel button, the floating reload and to-top buttons, the theme and colour-tool scripts and every
script that drives the panel or the header's height: the shell owns these.
The Audits page is the exception (`_audit_cards`): what its panel holds that a shell shows nowhere else stays, at the foot of its <main> in `<div class="ss-cards">` (the Audit card with its script,
the GitHub calls card, the Anchor hub receiver cards, the machine list's notes and the pane-recycle line), with the panel's card styles widened to reach them.
"""
from __future__ import annotations
import html, json, re
from typing import NamedTuple
from stackshot.github import ghsync as _gh      # the one place an item page address is spelled
from stackshot.web import i18n as _i18n

HEADER = "x-sala-shell"      # the request header (any case); the value "1" asks for the fragment
VARY = "X-Sala-Shell"
ROUTES_PATH = "/fragment-routes.json"      # the route list a shell reads (`listing`), served by web/routes/ui_api.py `fragment_routes`


class Page(NamedTuple):
    """One page that answers as a fragment: `key` names it (the checks prove it by key), `route` is its address under the board's mount (`{id}` an item's id, `{page}` a project page's slug, `{dir}` each
    configured page directory), `title_key` the catalog key of its English title."""
    key: str
    route: str
    title_key: str


# THE registry of fragment pages: the route list (`listing`) is drawn from it and from nothing else, and tests/fragment_check.py and tests/fragment_routes_scenario.py read it, so a page cannot be listed unless the
# checks prove it (a key with no path there fails them) and a page proved there but not here is not listed. Not here on purpose: the join page, the unknown-board 404 and a canvas itself (never a fragment; the list of them is one).
PAGES = (
    Page("home", "/", "shell.page.home"),
    Page("item", _gh.item_page("{id}"), "shell.page.item"),
    Page("project", "/{dir}/{page}", "shell.page.project"),
    Page("brief", _gh.item_page("{id}", "/brief"), "shell.page.brief"),
    Page("runners", "/runners", "runners.heading"),
    Page("closed", "/closed", "boards.closed.title"),
    Page("projects", "/projects", "projects.title"),
    Page("canvases", "/canvas", "canvas.list_title"),
    Page("audits", "/audits", "audit.title"),
    Page("search", "/search", "search.heading"),
    Page("open", "/open", "shell.page.open"),
)


# The boxes: pages a shell frames whole instead of mounting, because they are a page somebody else wrote and keep their own isolation headers (web/canvas_guard.py). `{n}` is a canvas's number. The same
# `Page` shape as `PAGES`, and a box is never in `PAGES`: a box has no fragment form.
BOXES = (
    Page("canvas", "/canvas/{n}", "shell.page.canvas"),
)


def box_listing() -> list[dict[str, str]]:
    """The boxes a shell reads beside the pages: one `{route, box_url, title}` per entry of `BOXES`, the route an address under the board's own mount and the title in English. `box_url` is the address to
    put in a same-origin frame, asked with no header: the page answers whole, as a page of the board."""
    return [{"route": b.route, "box_url": b.route, "title": _i18n.t(b.title_key, "en")} for b in BOXES]


def listing() -> list[dict[str, str]]:
    """The route list a shell reads: one `{route, fragment_url, title}` per page of `PAGES` (a project page once for each configured page directory), the routes as addresses under the board's own mount (the
    server strips a board's prefix before it routes, so the same list serves the board at the root and a board at `/<name>/`) and the title in English. `fragment_url` is the address to ask with `X-Sala-Shell: 1`."""
    from stackshot.core import config as _cfg
    out = []
    for p in PAGES:
        for route in ([p.route.replace("{dir}", d) for d in _cfg.page_dirs()] if "{dir}" in p.route else [p.route]):
            out.append({"route": route, "fragment_url": route, "title": _i18n.t(p.title_key, "en")})
    return out


def wanted(headers) -> bool:
    """True when the request's headers (a mapping with a case-insensitive get, as a Starlette request's) ask for the fragment."""
    try:
        return str(headers.get(HEADER) or "").strip() == "1"
    except Exception:  # noqa: BLE001
        return False


def is_signed_out(resp) -> bool:
    """True for the answer the sign-in guard gives a request from nobody (web/auth/signin.py `_ui_guard`): the 401, or the redirect to `/ui/login`."""
    if resp.status_code == 401:
        return True
    return resp.status_code in (301, 302, 303, 307, 308) and str(resp.headers.get("location") or "").startswith("/ui/login")


def vary(resp) -> None:
    """`Vary: X-Sala-Shell` on `resp`, added to any Vary it has."""
    cur = resp.headers.get("vary") or ""
    if VARY.lower() not in [x.strip().lower() for x in cur.split(",")]:
        resp.headers["vary"] = f"{cur}, {VARY}" if cur else VARY


# The init entry. window.SSI_init(root) runs the fragment's parts (the scripts of the page, in order) after tearing down what the previous call bound:
# every listener (on document, window or an element) and every interval/timeout a part registered while it ran is removed first, so a second call leaves exactly one live handler per event, and the
# closures are the new ones (they read the DOM now in place, not the one a swap replaced). A part is run as a script element appended to <head> and removed, so no eval is needed.
# Helpers the page's scripts call in a fragment (see SHELL_SAFE): SSI_url() is the address the fragment was drawn for (the wrapper's data-url, which a shell may set to the address it fetched the fragment from;
# else the document's own), SSI_loc() the same as a URL, and SSI_nav(href, replace) asks the shell to go somewhere: it fires a cancelable `ssi:navigate` event on the document ({href, replace}; an empty href
# means "fetch this fragment again, in place") and returns true when a listener took it (preventDefault). SSI_in() is where a part looks an id up (the fragment's wrapper, never the whole document: a shell has
# elements of its own, which may carry the same ids) and SSI_id(id) is its getElementById. A page script never moves the shell's own page, but for a
# canvas's link to the Drive opener (web/canvas_bar.py): the opener refuses to be framed and the shell would draw it in a frame.
# BOOT_VERSION: a change to BOOT bumps it. A boot whose version is already the current one returns early (defined once per shell page); an older one is replaced, after its init is run on an empty fragment so
# that every listener and timer it bound is removed first (the new init then binds each once).
BOOT = r"""(function(){var o=window.SSI_init;if(o&&o.v>=3)return;if(o)try{o(document.createDocumentFragment())}catch(e){}var U=[];
window.SSI_url=function(){var f=document.querySelector('[data-ss-fragment]'),u=f&&f.getAttribute('data-url');return u||location.pathname+location.search};
window.SSI_loc=function(){return new URL(window.SSI_url(),location.href)};
window.SSI_in=function(){return document.querySelector('[data-ss-fragment]')||document.createDocumentFragment()};
window.SSI_id=function(i){return i?window.SSI_in().querySelector('#'+CSS.escape(i)):null};
window.SSI_nav=function(h,r){var e=new CustomEvent('ssi:navigate',{cancelable:true,detail:{href:h,replace:!!r}});document.dispatchEvent(e);return e.defaultPrevented};
function undo(){var u=U;U=[];u.forEach(function(f){try{f()}catch(e){}})}
function init(root){root=root||document;undo();
var P=EventTarget.prototype,add=P.addEventListener,rm=P.removeEventListener,si=window.setInterval,st=window.setTimeout;
P.addEventListener=function(t,f,o){var th=this;U.push(function(){rm.call(th,t,f,o)});return add.call(this,t,f,o)};
window.setInterval=function(){var i=si.apply(window,arguments);U.push(function(){clearInterval(i)});return i};
window.setTimeout=function(){var i=st.apply(window,arguments);U.push(function(){clearTimeout(i)});return i};
try{var ps=root.querySelectorAll('script[data-ss-part]');
for(var k=0;k<ps.length;k++){var s=document.createElement('script');s.text=ps[k].textContent;document.head.appendChild(s);document.head.removeChild(s)}}
finally{P.addEventListener=add;window.setInterval=si;window.setTimeout=st}}
init.v=3;window.SSI_init=init})();"""

_MAIN = re.compile(r"<main\b.*?</main>", re.S)
_HEAD = re.compile(r"<head>.*?</head>", re.S)
_NOSCRIPT = re.compile(r"<noscript>.*?</noscript>", re.S)
_STYLE = re.compile(r"<style>.*?</style>", re.S)
_TITLE = re.compile(r"<title>(.*?)</title>", re.S)
_SCRIPT = re.compile(r"<script>(.*?)</script>", re.S)
_FRAME = re.compile(r'<div id="panel-edge".*?<div id="panel-scrim"></div>', re.S)
_SITE = re.compile(r'<(h1|p) class="site(?: acct-n)?">.*?</\1>', re.S)      # the header's site title, in each form render_chrome.py and my_boards_links.py draw it
_BOARD_VIEW = re.compile(r"/(?:items/[^/]+/?)?")      # the paths the shell draws as its board view: the home and an item page
_ACCOUNT_TITLE = '<p class="site acct-n">'      # the title of a header on a server of several boards (my_boards_links.account_title)
_PANEL_OPEN = re.compile(r'<button\b[^>]*\bid="panel-open"[^>]*>.*?</button>', re.S)      # by its id: its labels are in the page's language


_AUDITS_MAIN = 'class="audits-page"'      # the Audits page's own <main> (ui/render_panel.py audits_html)
_CARD_SECTIONS = ("anchorhub", "audit-panel")      # the panel sections that fragment keeps whole
_GRIP = re.compile(r'<button type="button" class="pgrip".*?</button>', re.S)      # a section's reorder handle: the panel's, and dead without its script
_MACH_NOTE = re.compile(r'<p (?:id="recycle" )?class="mnote[^"]*"[^>]*>.*?</p>', re.S)      # the machines section's own lines: the machine list's notes, the recycle line
_PANEL_RULE = re.compile(r"#panel(?= |>section)")      # a style rule for what is inside the panel; the panel's own box rules are left alone


def _audit_cards(page: str, lang: str) -> str:
    """The Audits page's side-panel cards, as one block for its fragment: "" for a viewer whose panel holds none. The sections keep the order `page` has them in (web/app.py `_fragment` puts the person's in).
    `lang` is the page's: the request's own language is no longer set when a fragment is made, so a word added here is looked up in `lang`."""
    from stackshot.web.ui import render_chrome as C
    out = []
    for sid, sec in C._PSEC_RX.findall(page):
        if sid in _CARD_SECTIONS:
            out.append(_GRIP.sub("", sec))
        elif sid == "machines" and (notes := "".join(_MACH_NOTE.findall(sec))):      # the machine cards are not kept, so the notes get the section's heading
            out.append(f'<section><h2 class="hdr">{html.escape(_i18n.t("panel.sec." + sid, lang))}</h2>{notes}</section>')
    cards = "".join(out)
    return f'<div class="ss-cards">{cards}</div>' if cards else ""


def _shell_owned(body: str) -> tuple[str, ...]:
    """The exact strings of the page the shell owns (taken out of a page whole): the panel's scripts, the header-height script, the theme, reload, to-top and bfcache scripts, the floating buttons and the colour tool's init.
    The Audit card's script is one of them unless `body`, the page's <main>, is the Audits page's, whose fragment keeps the card."""
    from stackshot.web.ui import render_js as J, render_chrome as C      # at the call: the page modules fill their text with the prefix at import
    audit = () if _AUDITS_MAIN in body else (f"<script>{C._audit_js()}</script>",)
    return (f"<script>{J._PANEL_JS}</script>", f"<script>{J._PORDER_JS}</script>", *audit, f"<script>{J._HDR_JS}</script>",
            J._THEME_JS, J._RELOAD_JS, J._TOTOP_JS, J._BFCACHE_JS, C._RELOAD_FAB + "\n" + C._TOTOP_LINK, C._ct.BODY)


# What a page script does that would move or rewrite the shell's own page (a reload, a navigation, a history entry), as the exact text of the page's scripts and its one inline handler, and what the fragment runs in its place.
# Applied to the fragment only; the full page keeps its text. tests/fragment_check.py proves each is found and that no reload, navigation, history call or window.open is left in any fragment.
SHELL_SAFE: tuple[tuple[str, str], ...] = (
    # the home's in-place update (render_js _LIVE_JS): a render it cannot swap in asks the shell to fetch the fragment again (else it shows the "newer" banner), never a page reload
    ("function reload(){ss(KY,String(window.scrollY||0));location.reload()}", "function reload(){if(!SSI_nav('',1))newer=true}"),
    # the landing page's update (web/landing_live.py): the same
    ("function reload(){location.reload()}", "function reload(){if(!SSI_nav('',1))newer=true}"),
    # a page script that fetches its own page again asks for the address the fragment was drawn for, as a fragment
    ("fetch(location.pathname+location.search,{cache:'no-store',credentials:'same-origin',headers:{'Accept':'text/html'}})", "fetch(SSI_url(),{cache:'no-store',credentials:'same-origin',headers:{'Accept':'text/html','X-Sala-Shell':'1'}})"),
    # the landing page's update, which asks past the server's read cache once an answer was sent, and the brief's after-answer row refresh
    ("fetch(location.pathname+location.search,{cache:'no-store',credentials:'same-origin',headers:sent?{'Accept':'text/html','X-Stackshot-Fresh':'1'}:{'Accept':'text/html'}})", "fetch(SSI_url(),{cache:'no-store',credentials:'same-origin',headers:sent?{'Accept':'text/html','X-Stackshot-Fresh':'1','X-Sala-Shell':'1'}:{'Accept':'text/html','X-Sala-Shell':'1'}})"),
    ("fetch(location.pathname+location.search,{cache:'no-store',credentials:'same-origin',headers:{'Accept':'text/html','X-Stackshot-Fresh':'1'}})", "fetch(SSI_url(),{cache:'no-store',credentials:'same-origin',headers:{'Accept':'text/html','X-Stackshot-Fresh':'1','X-Sala-Shell':'1'}})"),
    # the blocks of the summary panel (machines, runners, audit and projects panels) are the shell's, not in the fragment: a block that is in neither copy is not one to swap (else every update read it as a changed page frame)
    ("var P=K.map(function(k){var o=document.getElementById(k)", "var P=K.filter(function(k){return document.getElementById(k)||D.getElementById(k)}).map(function(k){var o=document.getElementById(k)"),
    # id lookups made through a variable (the brief's `$` helper, the landing update's list of parts): the fragment's own, as the literal ones are (_BY_ID, _BY_HASH)
    ("function $(s,r){return (r||document).querySelector(s)}", "function $(s,r){return (r||(s.charAt(0)==='#'?SSI_in():document)).querySelector(s)}"),
    ("var o=document.querySelector(q),n=D.querySelector(q)", "var o=(q.charAt(0)==='#'?SSI_in():document).querySelector(q),n=D.querySelector(q)"),
    # a late answer for a fragment the shell already replaced swaps nothing
    ("function apply(t){var D=new DOMParser()", "function apply(t){if(!B.isConnected)return 'busy';var D=new DOMParser()"),
    # a sent answer opens the item (or the page with the sent notice) through the shell; with no one to take it the form is simply given back
    ("if(/^\\/(?!\\/)/.test(to)){replied(1);location.replace(to);return}",
     "if(/^\\/(?!\\/)/.test(to)){replied(1);if(!SSI_nav(to,1)){btns(F,true);F.removeAttribute('aria-busy');C.removeAttribute('data-sending');if(S)S.removeAttribute('aria-busy')}return}"),
    # the sent notice cleans ?sent off the address: the shell's address is not the page's to rewrite
    ("if(window.history&&history.replaceState)history.replaceState(null,'',location.pathname+pageScope('?board=')+location.hash)", ""),
    # a count card scrolls to its section and writes the hash
    ("if(history.replaceState)history.replaceState(null,'','#'+id);", ""),
    # the brief panel: no history entry for the open item, no clean-up of ?sent, a link to an item goes through the shell
    ("if(/[?&]sent=/.test(location.search)&&history.replaceState)history.replaceState(history.state,'',location.pathname);", ""),
    ("function address(k){var q=where(k);if(param()===k)return;if(param())history.replaceState(history.state,'',q);else{history.scrollRestoration='manual';history.pushState({brief:1},'',q)}}", "function address(k){}"),
    ("if(history.state&&history.state.brief)history.back();else history.replaceState(null,'',where(''))", ""),
    ("history.scrollRestoration='auto';", ""),
    ("location.replace(b.getAttribute('href'))", "SSI_nav(b.getAttribute('href'),1)"),
    ("else location.href=page(k)}", "else SSI_nav(page(k))}"),
    # a link to a canvas of the board, clicked in a canvas frame (web/canvas_bar.py LINK_FN): the shell opens it in the whole window
    (")))location.href=a.pathname+a.search+a.hash}", ")))SSI_nav(a.pathname+a.search+a.hash)}"),
    # the answer frame came back signed in
    ("{location.reload();return}", "{SSI_nav('',1);return}"),
    # the age sweeps (render_js _TICK_JS, _LACT_JS) redraw the fragment's own stamps only: a shell's element may carry data-at or data-ts for its own use
    ("document.querySelectorAll('[data-ts]')", "document.querySelector('[data-ss-fragment]').querySelectorAll('[data-ts]')"),
    ("document.querySelectorAll('[data-at]')", "document.querySelector('[data-ss-fragment]').querySelectorAll('[data-at]')"),
)
INLINE_SAFE: tuple[tuple[str, str], ...] = (      # the one inline handler (the item page's translation switch, item_words.py): it set its cookie, the shell fetches the page again
    (";location.reload()\"", ";SSI_nav('',1)\""),
)
_BY_ID = re.compile(r"(?<![\w.$])document\.getElementById\(")      # an id looked up in the whole document: in the fragment, in its wrapper
_BY_HASH = re.compile(r"""(?<![\w.$])document\.(?=querySelector(?:All)?\(['"][^'"]*#)""")      # the same, written as a selector
_READ = re.compile(r"(?<![\w.$])location\.(pathname|search|hash|href)\b(?!\s*=[^=])")      # the page's own address, read: the one the fragment was drawn for, not the shell's


def bare_top(markup: str) -> str:
    """`markup` with its header's site title taken out; `bare` hides the row the title leaves while the updated time is fresh (render_brief.py)."""
    return _SITE.sub("", markup.replace('<header class="top">', '<header class="top bare">', 1), count=1)


def shell_safe(s: str) -> str:
    """The text of a page script with each SHELL_SAFE text replaced, every id lookup on the document made inside the fragment (`SSI_id`, `SSI_in()`) and every read of the page's own address
    (`location.pathname`, `.search`, `.hash`, `.href`) taken from `SSI_loc()`."""
    for old, new in SHELL_SAFE:
        s = s.replace(old, new)
    s = _BY_HASH.sub("SSI_in().", _BY_ID.sub("SSI_id(", s))
    return _READ.sub(lambda m: "SSI_loc()." + m.group(1), s)


def to_fragment(page: str, lang: str | None = None, url: str | None = None) -> str | None:
    """The fragment of `page` (a full page the renderers drew), or None for a page with no <main> (a sign-in form, an error): that one is served as it is."""
    m = _MAIN.search(page)
    if m is None:
        return None
    hm = _HEAD.search(page)
    head = _NOSCRIPT.sub("", hm.group(0)) if hm else ""
    styles = "".join(s.replace("<style>", "<style data-ss-style>", 1) for s in _STYLE.findall(head))
    t = _TITLE.search(head)
    metas = "".join(re.findall(r'<meta name="stackshot-[^>]*>', head))      # the home's rendered / shell / blocks stamps, which its live update reads
    body = page[m.start():m.end()]
    tail = page[m.end():]
    tail = _FRAME.sub("", tail, count=1)
    tail = re.sub(r"^\s*</div>", "", tail, count=1)      # the end of #layout
    if _AUDITS_MAIN in body:
        body = body.removesuffix("</main>") + _audit_cards(page, lang or _i18n.DEFAULT) + "</main>"
        styles = _PANEL_RULE.sub(":is(#panel,.ss-cards)", styles)
    for s in _shell_owned(body):
        body, tail = body.replace(s, ""), tail.replace(s, "")
    tail = re.sub(r"</body>\s*</html>\s*$", "", tail.rstrip())
    from stackshot.web.ui import render_js as _js
    body = _PANEL_OPEN.sub("", body, count=1)
    if _ACCOUNT_TITLE in body or url and _BOARD_VIEW.fullmatch(url.split("?", 1)[0]):      # the board view, and every page of a several-board server
        body = bare_top(body)
    words = []
    lg = lang if isinstance(lang, str) and lang != _i18n.DEFAULT else None
    if lg:
        words.append("window.SSI=Object.assign(window.SSI||{}," + json.dumps(_i18n.js_table(lg)).replace("</", "<\\/") + ");")
    sst = _js._SST_HEAD[len("<script>"):-len("</script>")]
    words.append(sst)
    parts = []

    def part(mo):
        js = shell_safe(mo.group(1))
        if js.strip():
            parts.append(js)
        return ""
    for old, new in INLINE_SAFE:      # the markup is the page's words as well: only the exact handler text is changed, never the text around it
        body, tail = body.replace(old, new), tail.replace(old, new)
    body, tail = _SCRIPT.sub(part, body), _SCRIPT.sub(part, tail)       # a script inside <main> runs first, the tail's after, as in the page
    keep = tail.strip()
    out = (f'<div data-ss-fragment="1" data-title="{html.escape(html.unescape(t.group(1)) if t else "", quote=True)}" data-lang="{html.escape(lg or _i18n.DEFAULT)}"' + (f' data-url="{html.escape(url, quote=True)}"' if url else "") + ' style="display:contents">'
           + styles + metas + body + keep
           + "".join(f'<script type="text/plain" data-ss-part>{p}</script>' for p in ["".join(words), *parts])
           + f"<script data-ss-boot>{BOOT}</script></div>")
    return out
