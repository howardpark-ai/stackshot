"""canvas.py (web/ui): the shell a canvas is read in (docs/canvas.md): one bar (the way back to the board, the canvas's number and title, its item, its versions), a second bar that offers a newer revision
of the current page, and the page in a sandboxed frame.

The shell is the board's own page. Its one script is fixed text its policy (web/canvas_guard.py) allows by hash (web/canvas_bar.py): it gives the shell the board's theme and, on the current page's shell, shows the
newer-revision bar. The versions are a <details> list of links, so switching version loads a new shell and the frame never has to ask for anything itself. Nothing of the canvas is written into the shell but its title, escaped; the page is only ever the frame's address, so the bar is never part of what is stored and a
later reader of the bare page (…/raw) gets none of it. The frame's `sandbox` is `allow-scripts` and nothing else: no same origin, no forms, no popups, no moving the window.
"""
from __future__ import annotations

import html
from typing import Any

from stackshot.model import canvas_field as _cfield
from stackshot.core import config as _cfg
from stackshot.github import ghsync as _gh
from stackshot.service import canvas as _canvas
from stackshot.service import decision_block as _decision
from stackshot.service import translate as _translate
from stackshot.web import canvas_bar as _bar
from stackshot.web import i18n as _i18n
from stackshot.web.ui import item_words as _iw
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


def link(number: int, version: str | None = None) -> str:
    """Where a canvas is opened from a page of the board: its view in the `/` shell (`/?board=<board>&canvas=<n>`, `&v=<id>`) on a server that offers the shell, else its own page `address`."""
    from stackshot.web.routes import my_boards as _mb      # at the call: the route module reads the sign-in, which reads this one
    return _mb.canvas_at(number, version) if _mb.enabled() else address(number, version)


def shell(rec: dict[str, Any], version: str | None, in_shell: bool = False) -> str:
    """The shell of canvas `rec`, on its current page or on `version`, in the request's language. `in_shell` (the canvas drawn at `/?board=<board>&canvas=<n>`, routes/my_boards.py `canvas_view`) is the same bar and the
    same frame, with the bar's own links the `/` shell's addresses; the frame's address and the revision address stay the board's own, the canvas's raw path."""
    t, lang = _i18n.t, _i18n.current()
    number = rec["number"]
    name = t("canvas.name", n=number)
    title = name + (f" · {rec['title']}" if rec["title"] else "")
    if in_shell:
        from stackshot.web.routes import my_boards as _mb      # at the call, as `link` does
        where, home, item = _mb.canvas_at, _mb.own_home(), _mb.item_at(_gh.href_id(rec["item"])) if rec["item"] else ""
    else:
        where, home, item = address, under("/"), under(_gh.item_path(rec["item"])) if rec["item"] else ""
    bar = [f'<a href="{_esc(home)}">&#8249; {_esc(t("canvas.board"))}</a><span class="cv-name">{_esc(title)}</span>']
    if rec["item"]:
        bar.append(f'<a href="{_esc(item)}">{_esc(_gh.shown(rec["item"]))}</a>')
    if version:
        bar.append(f'<a href="{_esc(where(number))}">{_esc(t("canvas.current"))}</a>')
    rows = []
    for v in sorted(rec["versions"], key=lambda x: x["id"], reverse=True):
        when = _i18n.fmt_date(_canvas.version_time(v["id"]).astimezone(_cfg.tz()))
        here = ' aria-current="page"' if v["id"] == version else ""
        rows.append(f'<li><a href="{_esc(where(number, v["id"]))}"{here}>{_esc(t("canvas.until", when=when))}</a></li>')
    if rows:
        label = _esc(t("canvas.versions"))
        bar.append(f'<details><summary aria-label="{label}" title="{label}">{_CLOCK}</summary><ul>{"".join(rows)}</ul></details>')
    fresh = "" if version or not rec.get("current") else (f'<div class="cv-new" id="cv-new" role="status" hidden data-rev="{_esc(rec["current"]["sha256"])}" data-url="{_esc(address(number) + "/revision")}">'
                                f'<span>{_esc(t("canvas.newer"))}</span><button type="button">{_esc(t("canvas.reload"))}</button></div>')
    return (f'<!doctype html><html lang="{_esc(lang)}"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><meta name="robots" content="noindex,nofollow">'
            f'<title>{_esc(title)}</title><link rel="icon" href="{_esc(under("/favicon.svg"))}" type="image/svg+xml"><style>{_CSS}</style></head><body><header>{"".join(bar)}</header>{fresh}'
            f'<iframe sandbox="allow-scripts" src="{_esc(address(number, version) + "/raw")}" data-items="{_esc(under(_gh.item_page("")))}" data-canvases="{_esc(under(_canvas.PATH + "/"))}" title="{_esc(name)}"></iframe><script>{_bar.SCRIPT}</script></body></html>')


FIT_JS = r"""var FIT={};
function fitKey(f){return (f.getAttribute('src')||'').replace(/&theme=[a-z]*/,'')}
function fitIn(r){var t=document.documentElement.getAttribute('data-theme');t=t==='dark'||t==='light'?t:'';
[].slice.call((r||document).querySelectorAll('.bcanvas>iframe')).forEach(function(f){var s=f.getAttribute('src')||'',u=fitKey(f)+(t?'&theme='+t:'');if(u!==s)f.setAttribute('src',u);var h=FIT[fitKey(f)];if(h)f.style.height=h+'px'})}
// a decision block in a canvas page only picks. The send is the item's own answer form (the one `form.ianswer.cvcarried` the page keeps), with the composer and Send every decision has: once the script has adopted a block and
// asked for it (class `cvadopted`) only that form's own option cards are hidden, since the canvas draws them. A tap in the canvas checks the form's radio; the block is told which one the form holds and the board's selection color. `canvasDecision`, which a saved page's own send button may still post, is taken as a pick.
// the page sends the item's STORED label (the server matched the page's words to it, service/decision_block.py stored_labels), so a radio is found by that label as it is, with no comparison of its own
function carriedForm(f,k){var scope=f.closest('article.bitem')||document,F=null,end='/'+k+'/answer';
if(/^[A-Za-z0-9_.-]+$/.test(k))[].slice.call(scope.querySelectorAll('form.ianswer.cvcarried')).forEach(function(x){var a=x.getAttribute('action')||'';if(a.slice(-end.length)===end)F=x});return F}
function checkedIn(F){return F.querySelector('input[name=choice]:checked')}
function tellBlock(F,k,src,has){var c=has&&checkedIn(F),a='';try{a=getComputedStyle(F||document.documentElement).getPropertyValue('--acc').trim()}catch(x){}try{src.postMessage({canvasDecisionForm:{item:k,has:has,pick:c?c.value:'',accent:a}},'*')}catch(x){}}
function formAnswer(f,h,src){var k=String(h&&h.item||''),F=carriedForm(f,k),has=!!(F&&F.querySelector('input[name=choice]')&&F.querySelector('button[name=act][value=answer]'));if(has){F.classList.add('cvadopted');F._cv={k:k,src:src}}tellBlock(F,k,src,has)}
function picked(f,d,src){var k=String(d&&d.item||''),F=carriedForm(f,k);if(!F)return;
if(!F.hasAttribute('aria-busy')){var want=String(d.choice||''),radio=null;
[].forEach.call(F.querySelectorAll('input[name=choice]'),function(i){var v=i.value,p=v.indexOf(' · ');if(want&&(v===want||(p===1&&v.slice(4)===want)))radio=i});
var t=radio||(!want&&checkedIn(F));if(t){t.checked=!!radio;F._was=F._cvPick=radio?radio.value:'';if(window.ssCards)ssCards.sync(F);t.dispatchEvent(new Event('change',{bubbles:true}))}}
tellBlock(F,k,src,true)}
// the same item's pick can change outside the canvas (its home row, a restored draft): the block follows the form
['click','change'].forEach(function(n){document.addEventListener(n,function(){setTimeout(function(){[].forEach.call(document.querySelectorAll('form.ianswer.cvadopted'),function(F){if(F._cv)tellBlock(F,F._cv.k,F._cv.src,true)})},0)})});
window.addEventListener('message',function(e){var d=e.data,h=d&&typeof d==='object'?d.canvasHeight:0,c=d&&typeof d==='object'?d.canvasPick||d.canvasDecision:null,q=d&&typeof d==='object'?d.canvasDecisionHello:null;
var f=[].slice.call(document.querySelectorAll('.bcanvas>iframe')).filter(function(x){return x.contentWindow===e.source})[0];if(!f)return;
if(q&&typeof q==='object')return formAnswer(f,q,e.source);
if(c&&typeof c==='object')return picked(f,c,e.source);
if(typeof h!=='number'||!isFinite(h))return;
h=Math.max(120,Math.min(20000,Math.ceil(h)));FIT[fitKey(f)]=h;f.style.height=h+'px'});
"""      # the script that sizes a canvas frame to its page, tells it the theme and takes a decision block's pick, shared by the board's panel (brief_assets.py) and the item page
LINKS_JS = _bar.LINK_FN + "window.addEventListener('message',function(e){canvasLink(e,ssToItem)});"      # a link clicked in a canvas frame is opened here, never in the frame (canvas_bar.py LINK_FN); the page defines ssToItem(key, prefix)
ITEM_FIT = "<script>(function(){" + FIT_JS + LINKS_JS + "function ssToItem(k,p){location.href=p+k}function t(){fitIn(document)}t();if(window.MutationObserver)new MutationObserver(t).observe(document.documentElement,{attributes:true,attributeFilter:['data-theme']})})()</script>"


def _read(gid: str) -> tuple[dict[str, Any], str]:
    """(the item's metadata, the text the item itself writes: its ask, brief, description and next); empty when it cannot be read. The canvases the text links are drawn, the first link leading (service/canvas.py for_item)."""
    try:
        from stackshot.service.store import _load
        it = _load(gid)
        meta = it.get("metadata") or {}
        return meta, "\n".join(str(x) for x in (meta.get("ask"), meta.get("brief"), it.get("description"), meta.get("next")) if x)
    except Exception:      # noqa: BLE001  (an item that cannot be read: the newest canvas leads)
        return {}, ""


def item_block(gid: str, fit: bool = False) -> tuple[str, str]:
    """(the canvases of the item `gid` drawn for the brief and the item page, the earlier question's canvas in a fold of its own under its own label; each "" when there is none). The earlier question's canvas (model/canvas_field.py PAST) is set apart, and never decides, only while a newer decision is asked; with none it is drawn as any canvas of the item. Every canvas that names the item is drawn, whatever the item's state (service/canvas.py for_item):
    the one its ask links (else the newest) in a frame of its own raw address, in the same sandboxed frame the shell uses (`allow-scripts` and nothing else), with a link under it to its page (its versions, the way back); the
    older ones in one fold under it, each the same way (the frames in the fold load only when it is opened). The frame's address carries the page's hash, so a revised canvas is a different block. `fit` (the board's panel) adds `&fit=1` to each address, so the page reports its height and the panel sizes the frame to it (service/canvas_page.py)."""
    meta, text = _read(gid)
    old = _cfield.superseded(meta)
    try:
        every = _canvas.for_item(gid, _canvas.field_lead(meta, text), linked=True)
    except Exception:      # noqa: BLE001  (a store that cannot be read: the item is drawn without a canvas)
        every = []
    if not every:
        return "", ""
    recs = [r for r in every if r["number"] != old]
    _t = _i18n.t
    original = "&lang=en" if _i18n.current() == _translate.LANG and not _iw.translated(gid) else ""      # the item's switch to its original covers its canvases

    def one(rec: dict[str, Any], older: bool) -> str:
        n = rec["number"]
        src = f'{address(n)}/raw?v={rec["current"]["sha256"][:12]}' + ("&fit=1" if fit else "") + ("&decide=1" if fit and not older else "") + original      # only the newest canvas may decide: an older one is read
        title = _t("brief.canvas") + (f" {n}" if older else "")
        return (f'<section class="bcanvas"><iframe sandbox="allow-scripts" src="{_esc(src)}" data-items="{_esc(under(_gh.item_page("")))}" data-canvases="{_esc(under(_canvas.PATH + "/"))}" title="{_esc(title)}" loading="{"lazy" if older else "eager"}"></iframe>'
                f'<a class="bcanvas-open" href="{_esc(link(n))}">{_esc(_t("brief.canvas_open"))}</a></section>')
    before = ""
    if len(recs) < len(every):
        rec = next(r for r in every if r["number"] == old)
        before = (f'<details class="bcanvas-older bcanvas-past"><summary>{_esc(_t("item.canvas_past_untitled", n=old))}</summary>' + one(rec, True) + "</details>")
    if not recs:
        return "", before
    out = one(recs[0], False)
    if len(recs) > 1:
        head = _t("brief.canvas_older_one") if len(recs) == 2 else _t("brief.canvas_older", n=len(recs) - 1)
        out += f'<details class="bcanvas-older"><summary>{_esc(head)}</summary>' + "".join(one(r, True) for r in recs[1:]) + "</details>"
    return out, before


CARRIED_CSS = "form.ianswer.cvcarried.cvadopted>b,form.ianswer.cvcarried.cvadopted .acards{display:none!important}"      # a canvas whose script adopted the block draws the options, so the form's own cards are not drawn again; its note box, Send and notices stay as on every decision


def _newest_page(gid: str) -> str | None:
    """The current page's text of the newest canvas that names the item `gid`; None when there is none or it cannot be read."""
    meta, text = _read(gid)
    try:
        recs = _canvas.standing_for_item(gid, meta, text, linked=True)
        raw = _canvas.page(int(recs[0]["number"]), recs[0]["current"]) if recs else None
    except Exception:      # noqa: BLE001  (a store that cannot be read: the item has no canvas to carry its decision)
        return None
    return None if raw is None else raw.decode("utf-8", "replace")


def asks_decision(gid: str) -> bool:
    """True when the newest canvas of the item `gid` holds a decision block for it, whatever the item asks now."""
    text = _newest_page(gid)
    return text is not None and _decision.live(text, _gh.href_id(gid)) is not None


def carries(gid: str, labels: list[str]) -> bool:
    """True when the newest canvas of the item `gid` carries its decision: its current page holds a decision block for this item whose options are exactly the item's option `labels` (compared as
    words, service/decision_block.py flat). Then the canvas is the one place the question and the options are read, and the item's panel and page do not draw them again; with any option the block lacks,
    or one the item does not store, the item's own box stays, so a reader is never left without a way to pick."""
    if not labels:
        return False
    text = _newest_page(gid)
    block = None if text is None else _decision.live(text, _gh.href_id(gid))
    return block is not None and {_decision.flat(x) for x in block["options"]} == {_decision.flat(x) for x in labels}


def _answered(item: dict[str, Any]) -> str:
    """The label of the item's newest recorded decision, "" when it has none."""
    for a in reversed((item.get("metadata") or {}).get("answers") or []):
        if isinstance(a, dict) and a.get("kind") == "decision" and a.get("choice"):
            return _decision.chosen_label(str(a["choice"]))
    return ""


def decision_for(rec: dict[str, Any], text: str) -> dict[str, Any] | None:
    """What the raw page of canvas `rec` (its current page, drawn in the board's panel or item page) is given for its decision block: the config of service/decision_block.py injection, or None when the
    page has no live block for the canvas's own item. An item still asking for a decision is open; any other is read-only, with the option recorded marked."""
    gid = rec.get("item")
    block = _decision.live(text, _gh.href_id(gid)) if gid else None
    if block is None:
        return None
    try:
        from stackshot.service.store import _load
        item = _load(gid)
    except Exception:      # noqa: BLE001  (an item that cannot be read: the block is drawn read-only)
        item = {}
    if _cfield.superseded(item.get("metadata")) == rec.get("number") is not None:
        return None      # an earlier question's canvas while a new one is asked: a pick here would answer the new question
    needs = (item.get("metadata") or {}).get("needs")
    needs = needs if isinstance(needs, list) else [needs]
    is_open = item.get("status") not in (None, "completed") and "decision" in [str(x).strip().lower() for x in needs]
    t = _i18n.t
    words = {"closed": t("canvas.decide.closed")}
    from stackshot.web.render import options_of, yesno_options
    stored = [o["label"] for o in (options_of(item) or yesno_options(item))]      # the labels the item's own form posts (carries compares the page with the same ones)
    answered = "" if is_open else _decision.flat(_answered(item))
    chosen = next((i for i, x in enumerate(block["options"]) if answered and _decision.flat(x) == answered), -1)
    return {"words": words, "items": {_gh.href_id(gid): {"open": is_open, "chosen": chosen, "labels": _decision.stored_labels(block, stored)}}}
