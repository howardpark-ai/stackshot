"""canvas.py (web/ui): the shell a canvas is read in (docs/canvas.md): one bar (the way back to the board, the canvas's number and title, its item, its versions), a second bar that offers a newer revision
of the current page, and the page in a sandboxed frame.

The shell is the board's own page. Its one script is fixed text its policy (web/canvas_guard.py) allows by hash (web/canvas_bar.py): it gives the shell the board's theme and, on the current page's shell, shows the
newer-revision bar. The versions are a <details> list of links, so switching version loads a new shell and the frame never has to ask for anything itself. Nothing of the canvas is written into the shell but its title, escaped; the page is only ever the frame's address, so the bar is never part of what is stored and a
later reader of the bare page (…/raw) gets none of it. The frame's `sandbox` is `allow-scripts` and nothing else: no same origin, no forms, no popups, no moving the window.
"""
from __future__ import annotations

import html
from typing import Any

from stackshot.core import config as _cfg
from stackshot.github import ghsync as _gh
from stackshot.service import canvas as _canvas
from stackshot.web import canvas_bar as _bar
from stackshot.web import i18n as _i18n
from stackshot.web.ui import under

_CSS = """
:root{color-scheme:light dark;--nb:#e8f1ff;--nf:#0a2a5c;--nbtn:#0a4fb4;--nbtnf:#fff}
@media(prefers-color-scheme:dark){:root:not([data-theme=light]){--nb:#1d2b45;--nf:#e6eeff;--nbtn:#8ab4ff;--nbtnf:#0b1b36}}
:root[data-theme=dark]{color-scheme:dark;--nb:#1d2b45;--nf:#e6eeff;--nbtn:#8ab4ff;--nbtnf:#0b1b36}
:root[data-theme=light]{color-scheme:light}
*{box-sizing:border-box}
html,body{margin:0;height:100%}
body{display:flex;flex-direction:column;height:100dvh;font:15px/1.35 system-ui,sans-serif;background:Canvas;color:CanvasText}
header{display:flex;flex-wrap:wrap;align-items:center;gap:0 6px;padding:0 8px;border-bottom:1px solid GrayText}
header a,summary{display:inline-flex;align-items:center;justify-content:center;min-height:44px;min-width:44px;padding:0 8px;color:LinkText}
.cv-name{flex:1 1 8em;min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;font-weight:600}
details{position:relative}
summary{cursor:pointer;list-style:none;color:CanvasText}
summary::-webkit-details-marker{display:none}
ul{position:absolute;right:0;top:100%;z-index:1;margin:0;padding:4px 0;list-style:none;max-height:70vh;overflow:auto;background:Canvas;border:1px solid GrayText;border-radius:8px;white-space:nowrap}
li a{display:flex;justify-content:flex-start;padding:0 16px}
li a[aria-current]{font-weight:600}
.cv-new{display:flex;flex-wrap:wrap;align-items:center;justify-content:center;gap:4px 12px;padding:6px 12px;background:var(--nb);color:var(--nf);border-bottom:1px solid GrayText}
.cv-new[hidden]{display:none}
.cv-new button{min-height:44px;min-width:44px;padding:0 16px;border:0;border-radius:8px;font:inherit;font-weight:600;background:var(--nbtn);color:var(--nbtnf);cursor:pointer}
iframe{flex:1 1 auto;width:100%;min-height:0;border:0;background:Canvas}
"""
_CLOCK = ('<svg viewBox="0 0 24 24" width="22" height="22" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">'
          '<path d="M3 12a9 9 0 1 0 3-6.7L3 8"/><path d="M3 3v5h5"/><path d="M12 7v5l3 2"/></svg>')


def _esc(x: Any) -> str:
    return html.escape(str(x), quote=True)


def address(number: int, version: str | None = None) -> str:
    """The path of a canvas, or of one of its versions."""
    return under(f"{_canvas.PATH}/{number}" + (f"/versions/{version}" if version else ""))


def shell(rec: dict[str, Any], version: str | None) -> str:
    """The shell of canvas `rec`, on its current page or on `version`, in the request's language."""
    t, lang = _i18n.t, _i18n.current()
    number = rec["number"]
    name = t("canvas.name", n=number)
    title = name + (f" · {rec['title']}" if rec["title"] else "")
    bar = [f'<a href="{_esc(under("/"))}">&#8249; {_esc(t("canvas.board"))}</a><span class="cv-name">{_esc(title)}</span>']
    if rec["item"]:
        bar.append(f'<a href="{_esc(under(_gh.item_path(rec["item"])))}">{_esc(_gh.shown(rec["item"]))}</a>')
    if version:
        bar.append(f'<a href="{_esc(address(number))}">{_esc(t("canvas.current"))}</a>')
    rows = []
    for v in sorted(rec["versions"], key=lambda x: x["id"], reverse=True):
        when = _i18n.fmt_date(_canvas.version_time(v["id"]).astimezone(_cfg.tz()))
        here = ' aria-current="page"' if v["id"] == version else ""
        rows.append(f'<li><a href="{_esc(address(number, v["id"]))}"{here}>{_esc(t("canvas.until", when=when))}</a></li>')
    if rows:
        label = _esc(t("canvas.versions"))
        bar.append(f'<details><summary aria-label="{label}" title="{label}">{_CLOCK}</summary><ul>{"".join(rows)}</ul></details>')
    fresh = "" if version or not rec.get("current") else (f'<div class="cv-new" id="cv-new" role="status" hidden data-rev="{_esc(rec["current"]["sha256"])}" data-url="{_esc(address(number) + "/revision")}">'
                                f'<span>{_esc(t("canvas.newer"))}</span><button type="button">{_esc(t("canvas.reload"))}</button></div>')
    return (f'<!doctype html><html lang="{_esc(lang)}"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><meta name="robots" content="noindex,nofollow">'
            f'<title>{_esc(title)}</title><link rel="icon" href="{_esc(under("/favicon.svg"))}" type="image/svg+xml"><style>{_CSS}</style></head><body><header>{"".join(bar)}</header>{fresh}'
            f'<iframe sandbox="allow-scripts" src="{_esc(address(number, version) + "/raw")}" data-items="{_esc(under(_gh.item_page("")))}" title="{_esc(name)}"></iframe><script>{_bar.SCRIPT}</script></body></html>')


FIT_JS = r"""var FIT={};
function fitKey(f){return (f.getAttribute('src')||'').replace(/&theme=[a-z]*/,'')}
function fitIn(r){var t=document.documentElement.getAttribute('data-theme');t=t==='dark'||t==='light'?t:'';
[].slice.call((r||document).querySelectorAll('.bcanvas>iframe')).forEach(function(f){var s=f.getAttribute('src')||'',u=fitKey(f)+(t?'&theme='+t:'');if(u!==s)f.setAttribute('src',u);var h=FIT[fitKey(f)];if(h)f.style.height=h+'px'})}
window.addEventListener('message',function(e){var d=e.data,h=d&&typeof d==='object'?d.canvasHeight:0;if(typeof h!=='number'||!isFinite(h))return;
var f=[].slice.call(document.querySelectorAll('.bcanvas>iframe')).filter(function(x){return x.contentWindow===e.source})[0];if(!f)return;
h=Math.max(120,Math.min(20000,Math.ceil(h)));FIT[fitKey(f)]=h;f.style.height=h+'px'});
"""      # the script that sizes a canvas frame to its page and tells it the theme, shared by the board's panel (brief_assets.py) and the item page
LINKS_JS = _bar.LINK_FN + "window.addEventListener('message',function(e){canvasLink(e,ssToItem)});"      # a link clicked in a canvas frame is opened here, never in the frame (canvas_bar.py LINK_FN); the page defines ssToItem(key, prefix)
ITEM_FIT = "<script>(function(){" + FIT_JS + LINKS_JS + "function ssToItem(k,p){location.href=p+k}function t(){fitIn(document)}t();if(window.MutationObserver)new MutationObserver(t).observe(document.documentElement,{attributes:true,attributeFilter:['data-theme']})})()</script>"


def item_block(gid: str, fit: bool = False) -> tuple[str, bool]:
    """(the canvases of the item `gid` drawn for the brief and the item page, whether it has any). Every canvas that names the item is drawn, whatever the item's state (service/canvas.py for_item):
    the newest in a frame of its own raw address, in the same sandboxed frame the shell uses (`allow-scripts` and nothing else), with a link under it to its page (its versions, the way back); the
    older ones in one fold under it, each the same way (the frames in the fold load only when it is opened). The frame's address carries the page's hash, so a revised canvas is a different block. `fit` (the board's panel) adds `&fit=1` to each address, so the page reports its height and the panel sizes the frame to it (service/canvas_page.py)."""
    try:
        recs = _canvas.for_item(gid)
    except Exception:      # noqa: BLE001  (a store that cannot be read: the item is drawn without a canvas)
        recs = []
    if not recs:
        return "", False
    _t = _i18n.t

    def one(rec: dict[str, Any], older: bool) -> str:
        n = rec["number"]
        src = f'{address(n)}/raw?v={rec["current"]["sha256"][:12]}' + ("&fit=1" if fit else "")
        title = _t("brief.canvas") + (f" {n}" if older else "")
        return (f'<section class="bcanvas"><iframe sandbox="allow-scripts" src="{_esc(src)}" data-items="{_esc(under(_gh.item_page("")))}" title="{_esc(title)}" loading="{"lazy" if older else "eager"}"></iframe>'
                f'<a class="bcanvas-open" href="{_esc(address(n))}">{_esc(_t("brief.canvas_open"))}</a></section>')
    out = one(recs[0], False)
    if len(recs) > 1:
        head = _t("brief.canvas_older_one") if len(recs) == 2 else _t("brief.canvas_older", n=len(recs) - 1)
        out += f'<details class="bcanvas-older"><summary>{_esc(head)}</summary>' + "".join(one(r, True) for r in recs[1:]) + "</details>"
    return out, True
