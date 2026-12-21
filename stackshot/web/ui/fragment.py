"""fragment.py (web/ui): a board page as a content-only FRAGMENT, for a shell that owns the page frame (docs/board-ui.md).

A request with the header `X-Sala-Shell: 1` gets, in place of the full page, the page's own content: its <main>, the page's styles, the page's scripts and the page's words. A request
without the header gets the page as before. `to_fragment` is a pure string function on the page the renderers drew (the home is one kept draw per person, so the frame cannot be left out at
draw time); the page-frame helpers (`_PANEL_BODY`, `page_header`, `panel_tail`) draw what it takes out and what it keeps, so every page they open has a fragment form. The server stage that calls
it is `app.py` `_fragment`, which also marks every page answer `Vary: X-Sala-Shell`.

Shape (one element, no document wrapper):
  <div data-ss-fragment="1" data-title="TAB TITLE" data-lang="en" style="display:contents">
    <style data-ss-style>...</style>                  the page's own <head> styles
    <main ...>...</main>                              the page's content, header (title, counts, search) included; without the panel button and the Sessions icon
    <meta ...> / other markup the page keeps after <main>   (the item side panel's markup, the home's stackshot-* metas)
    <script type="text/plain" data-ss-part>JS</script> ...  the page's scripts, inert until SSI_init runs them, in page order
    <script data-ss-boot>...</script>                 defines window.SSI_init (the one script that must run as inserted)
  </div>
Left out: html/head/body, #layout, the summary panel (#panel and its edge, scrim), the panel button, the Sessions icon, the floating reload and to-top buttons, the theme and colour-tool scripts and every
script that drives the panel or the header's height: the shell owns these.
"""
from __future__ import annotations
import html, json, re
from stackshot.web import i18n as _i18n

HEADER = "x-sala-shell"      # the request header (any case); the value "1" asks for the fragment
VARY = "X-Sala-Shell"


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
BOOT = r"""(function(){if(window.SSI_init&&window.SSI_init.v===1)return;var U=[];
function undo(){var u=U;U=[];u.forEach(function(f){try{f()}catch(e){}})}
function init(root){root=root||document;undo();
var P=EventTarget.prototype,add=P.addEventListener,rm=P.removeEventListener,si=window.setInterval,st=window.setTimeout;
P.addEventListener=function(t,f,o){var th=this;U.push(function(){rm.call(th,t,f,o)});return add.call(this,t,f,o)};
window.setInterval=function(){var i=si.apply(window,arguments);U.push(function(){clearInterval(i)});return i};
window.setTimeout=function(){var i=st.apply(window,arguments);U.push(function(){clearTimeout(i)});return i};
try{var ps=root.querySelectorAll('script[data-ss-part]');
for(var k=0;k<ps.length;k++){var s=document.createElement('script');s.text=ps[k].textContent;document.head.appendChild(s);document.head.removeChild(s)}}
finally{P.addEventListener=add;window.setInterval=si;window.setTimeout=st}}
init.v=1;window.SSI_init=init})();"""

_MAIN = re.compile(r"<main\b.*?</main>", re.S)
_HEAD = re.compile(r"<head>.*?</head>", re.S)
_NOSCRIPT = re.compile(r"<noscript>.*?</noscript>", re.S)
_STYLE = re.compile(r"<style>.*?</style>", re.S)
_TITLE = re.compile(r"<title>(.*?)</title>", re.S)
_SCRIPT = re.compile(r"<script>(.*?)</script>", re.S)
_FRAME = re.compile(r'<div id="panel-edge".*?<div id="panel-scrim"></div>', re.S)
_SESS = re.compile(re.escape("\x00sess\x00") + ".*?" + re.escape("\x00sess\x00"), re.S)


def _shell_owned() -> tuple[str, ...]:
    """The exact strings of the page the shell owns (taken out of a page whole): the panel's scripts, the header-height script, the theme, reload, to-top and bfcache scripts, the floating buttons and the colour tool's init."""
    from stackshot.web.ui import render_js as J, render_chrome as C      # at the call: the page modules fill their text with the prefix at import
    return (f"<script>{J._PANEL_JS}</script>", f"<script>{J._PORDER_JS}</script>", f"<script>{C._audit_js()}</script>", f"<script>{J._HDR_JS}</script>",
            J._THEME_JS, J._RELOAD_JS, J._TOTOP_JS, J._BFCACHE_JS, C._RELOAD_FAB + "\n" + C._TOTOP_LINK, C._ct.BODY)


def to_fragment(page: str, lang: str | None = None) -> str | None:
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
    for s in _shell_owned():
        body, tail = body.replace(s, ""), tail.replace(s, "")
    tail = re.sub(r"</body>\s*</html>\s*$", "", tail.rstrip())
    from stackshot.web.ui import render_js as _js, render_chrome as _ch
    body = body.replace(_ch._panel_btn(), "", 1)
    body, tail = _SESS.sub("", body), _SESS.sub("", tail)
    words = []
    lg = lang if isinstance(lang, str) and lang != _i18n.DEFAULT else None
    if lg:
        words.append("window.SSI=Object.assign(window.SSI||{}," + json.dumps(_i18n.js_table(lg)).replace("</", "<\\/") + ");")
    sst = _js._SST_HEAD[len("<script>"):-len("</script>")]
    words.append(sst)
    parts = []

    def part(mo):
        js = mo.group(1)
        if js.strip():
            parts.append(js)
        return ""
    body, tail = _SCRIPT.sub(part, body), _SCRIPT.sub(part, tail)       # a script inside <main> runs first, the tail's after, as in the page
    keep = tail.strip()
    out = (f'<div data-ss-fragment="1" data-title="{html.escape(html.unescape(t.group(1)) if t else "", quote=True)}" data-lang="{html.escape(lg or _i18n.DEFAULT)}" style="display:contents">'
           + styles + metas + body + keep
           + "".join(f'<script type="text/plain" data-ss-part>{p}</script>' for p in ["".join(words), *parts])
           + f"<script data-ss-boot>{BOOT}</script></div>")
    return out
