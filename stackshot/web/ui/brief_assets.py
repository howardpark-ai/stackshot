"""brief_assets.py — the style and the script of the item brief (ui/brief.py), and the panel the home page and the Closed review open it in.

The brief is a short view of one item: what it asks, enough to decide, and the answer box. The all-boards pages (the home `/` and the Closed review `/closed`) show it in a panel (on the right from 800 px wide, a bottom sheet below that); a title on any list row there (`ROW` in the script) opens it in place, so the page's path and its board selection never change;
/items/<key>/brief shows it as a page of its own. The renderer (ui/render_brief.py) puts CSS in every page's style, PANEL and JS on the home page and the Closed review (routes/my_boards.py).
"""
from __future__ import annotations

import html as _html

from stackshot.web.i18n import t as _t
from stackshot.web.ui import PREFIX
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


CSS = """
:root{--bw:min(__DEF__px,48vw)}
li.irow.is-open{background:var(--selbg);box-shadow:0 0 0 2px var(--acc)}
li.irow.hrow.sent>.ir-top,li.irow.hrow.sent>.ir-det{opacity:.45}
li.irow.hrow>.bnote{clear:both}
.bdismiss,.bnote .bdismiss,.aerr .bdismiss{margin-left:6px;font-size:13px}
#brief{position:fixed;z-index:30;top:0;right:0;bottom:0;width:var(--bw);display:flex;flex-direction:column;background:var(--bg);border-left:1px solid var(--line);box-shadow:-10px 0 24px -18px rgba(0,0,0,.45);outline:0}
#brief-resize{position:absolute;z-index:4;top:0;bottom:0;left:-4px;width:8px;cursor:col-resize;touch-action:none;background:transparent;outline:0}
#brief-resize::after{content:'';position:absolute;top:0;bottom:0;left:3px;width:2px;background:var(--acc);opacity:0}
#brief-resize:hover::after,#brief-resize:focus-visible::after,body.brief-resizing #brief-resize::after{opacity:1}
body.brief-resizing{user-select:none;-webkit-user-select:none;cursor:col-resize}
body.brief-resizing iframe{pointer-events:none}
#brief[hidden],#brief-scrim[hidden],#brief-toast[hidden]{display:none}
.brief-top{flex:none;background:var(--card)}
.bgrab{display:none}
.brief-bar{display:flex;align-items:center;justify-content:flex-end;gap:6px;padding:10px 16px 0}
.brief-bar .b{flex:none;min-height:32px;padding:3px 9px;white-space:nowrap}
@media(pointer:coarse){.brief-bar .b{min-width:44px;min-height:44px}}
#brief-main{flex:1 1 auto;min-height:0;display:flex;flex-direction:column}
#brief-totop{position:absolute;right:20px;bottom:20px;z-index:3}      /* the script raises it above the answer bar */
.bload{margin:0;padding:20px 16px;color:var(--mut)}
.bfail{display:flex;flex-wrap:wrap;align-items:center;gap:8px;padding:20px 16px}
.bfail>p{flex:1 0 100%;margin:0}
.bfail a.b{text-decoration:none}
.bchanged{flex:none;display:flex;flex-wrap:wrap;align-items:center;gap:8px;padding:8px 16px;border-bottom:1px solid var(--warn);background:var(--card);font-size:13px}
.bitem{flex:1 1 auto;min-height:0;display:flex;flex-direction:column;position:relative}
.bcorner{position:absolute;top:4px;right:4px;z-index:3;display:flex;align-items:center;gap:2px}.bcorner .xp-pop{left:auto;right:0}
.bhead{flex:none;position:relative;padding:4px 16px 10px;border-bottom:1px solid var(--line);background:var(--card)}
/* the corner's buttons share the project line's row, so the title under it keeps the head's whole width */
.bhead .ir-proj{display:flex;flex-wrap:wrap;align-items:center;column-gap:4px;min-height:28px;margin:0;padding-right:24px}
.bhead>.ir-top:first-child{padding-right:24px}.bhead:has(.iorig) .ir-proj,.bhead:has(.iorig)>.ir-top:first-child{padding-right:52px}
@media(pointer:coarse){.bhead .ir-proj{min-height:44px}.bhead .ir-proj,.bhead>.ir-top:first-child{padding-right:40px}.bhead:has(.iorig) .ir-proj,.bhead:has(.iorig)>.ir-top:first-child{padding-right:84px}}
.bhead .ir-top{margin:0;font-family:inherit;font-size:15px;line-height:22px;font-weight:inherit}
.bhead .ir-link:focus-visible{outline:2px solid var(--acc);outline-offset:2px}
@media(pointer:coarse){.bhead .ir-link{padding:15px 0}li.irow.hrow a.ir-link{padding:11px 0}}
.bq{display:flex;align-items:flex-start;gap:4px;margin:0;font-size:16px;font-weight:600;line-height:1.45}
.bq>span{min-width:0}
.bstate{margin:6px 0 0;font-size:14px;color:var(--mut)}
.nl{display:block;font-size:12px;font-weight:600;color:var(--mut);margin:0 0 4px}
.nwhat{margin:0 0 10px}.nwhat .nl{display:inline;margin-right:6px}
.ng{margin:0;font-size:15px;line-height:1.5;font-weight:600;color:var(--fg)}
.bbody ol.tl{list-style:none;margin:6px 0 14px;padding:0}
.bbody .tl>li{position:relative;display:grid;grid-template-columns:40px minmax(0,1fr);column-gap:8px;padding:0 0 10px 18px;margin:0;font-size:14px;line-height:1.5;list-style:none}
.tl>li::before{content:'';position:absolute;left:3px;top:6px;width:9px;height:9px;border-radius:50%;background:var(--ibd);box-sizing:border-box}
.tl>li::after{content:'';position:absolute;left:7px;top:17px;bottom:-4px;width:1px;background:var(--line)}
.tl>li:last-child::after{display:none}
.tt{font-size:12px;color:var(--mut);line-height:21px;font-variant-numeric:tabular-nums}
.tx{min-width:0;color:var(--fg)}
.tl>li.more::before{display:none}
.tl .more summary,.nbox .bev>summary,.bback-old>summary{cursor:pointer;color:var(--mut);font-size:13px}
.tl .more summary{list-style:none;position:relative;margin-left:-66px;padding-left:66px;line-height:21px}
.tl .more summary::-webkit-details-marker{display:none}
.tl .more summary::before{content:'▸';position:absolute;left:0;top:0;z-index:1;width:15px;text-align:center;line-height:21px}
.tl .more details[open]>summary::before{content:'▾'}
.tl .more summary:focus-visible{outline:2px solid var(--acc);outline-offset:-2px;border-radius:4px}
.tl .more details p{margin:6px 0 0;font-size:13px;color:var(--mut)}
@media(pointer:coarse){.nbox .bev>summary,.bback-old>summary{min-height:44px;display:flex;align-items:center;gap:4px}.nbox .bev>summary::before,.bback-old>summary::before{content:'▸'}.nbox .bev[open]>summary::before,.bback-old[open]>summary::before{content:'▾'}.tl .more summary{min-height:44px;display:flex;align-items:center}.tl .more summary::before{top:50%;transform:translateY(-50%)}}
.bbody .tl>li.now,.bbody .tl>li.end{grid-template-columns:minmax(0,1fr);row-gap:4px}
.tl>li.now::before{left:0;top:12px;width:15px;height:15px;background:var(--acc);box-shadow:0 0 0 3px color-mix(in srgb,var(--acc) 18%,transparent)}
.tl>li.now::after{top:30px}
.tl>li.end::before{left:0;top:3px;width:15px;height:15px;background:var(--fg)}
.tl>li.nx::before{background:var(--bg);border:2px dashed var(--mut);width:11px;height:11px;left:2px}
.tl>li.nx .tx{color:var(--mut)}
.nbox{border:1px solid var(--ibd);border-radius:10px;padding:10px 12px;background:var(--card);color:var(--fg)}
.nbox.you{border:2px solid var(--acc)}.nbox.you>.nl{color:var(--acc);font-size:13px}
.nq{margin:0;font-size:16px;font-weight:600;line-height:1.45}
.nr{margin:6px 0 0;font-size:14px;line-height:1.5}.nr.warnline{color:var(--warn)}
.bbody .nbox .iask{margin:0;padding:0;border:0;border-radius:0;background:transparent}
.nbox .bpart{margin:0 0 8px}.nbox .bpl{display:block;font-size:12px;font-weight:600;color:var(--mut)}
.nbox .bev{margin:6px 0 0;font-size:13px}
.bback-old{margin:0 0 14px}.bback-old>.bbrief{margin-top:8px}
.bitem .istep{display:flex;align-items:flex-start;gap:4px}
.bitem .istep>.istepbody{flex:1 1 auto;min-width:0;margin-top:0}
.bitem .istep>.xp{flex:none;margin-top:4px}
@media(pointer:coarse){.bitem .istep>.xp{margin-top:-4px}}
.bbody{flex:1 1 auto;min-height:0;display:flex;flex-direction:column;overflow-y:auto;overscroll-behavior:contain;padding:12px 16px 0;overflow-wrap:anywhere}
.bbody>*{flex:none;min-width:0}
.bbody::after{content:'';order:1;flex:none;height:20px}
.bfacts{margin:8px 0 0;font-size:13px;line-height:1.5;color:var(--mut)}
.bitem .iask .breco{margin:6px 0 0;font-size:14px;line-height:1.5}
.bitem .iask .iopts{margin-top:8px}
.bsent .bnext,.bsent .bretry{margin:10px 8px 14px 0}
.bheld{margin:0 0 14px}
.bheld .dhead{display:flex;flex-wrap:wrap;align-items:center;gap:8px}
.bheld .dhead button.copy{margin-left:0}
.bbody>form.ianswer[data-cards]{display:contents}
.bbody>form.ianswer[data-cards]>.acards{margin-bottom:14px}
.bbody .bfoot,.bbody>form.ianswer:not([data-cards]){order:2;position:sticky;bottom:0;z-index:2;margin:auto -16px 0;padding:8px 16px calc(10px + env(safe-area-inset-bottom));border:0;border-top:2px solid var(--line);border-radius:0;background:var(--card)}
.bbody .nbox>form.ianswer{margin:10px 0 0;padding:0;border:0;border-radius:0;background:transparent}
.bbody .nbox>form.ianswer[data-cards]{display:contents}
.bbody .nbox>form.ianswer[data-cards]>.acards{margin:10px 0}
.bbody .nbox .bfoot,.bbody .nbox>form.ianswer:not([data-cards]){position:sticky;bottom:0;z-index:2;margin:10px -12px -10px;padding:8px 12px calc(10px + env(safe-area-inset-bottom));border:0;border-top:1px solid var(--line);border-radius:0 0 8px 8px;background:var(--card)}
.bitem .bfoot label,.bbody>form.ianswer:not([data-cards])>label,.bbody .nbox>form.ianswer:not([data-cards])>label{position:absolute;width:1px;height:1px;margin:-1px;overflow:hidden;clip:rect(0 0 0 0);white-space:nowrap}
.bitem .abtns,.bitem .abtns-send{align-items:center}
.bitem.justsent form[data-comment-only]{display:none}
#brief-toast{position:fixed;left:50%;bottom:24px;z-index:32;transform:translateX(-50%);display:flex;flex-wrap:wrap;align-items:center;gap:8px;width:max-content;max-width:calc(100vw - 32px);box-sizing:border-box;margin:0;padding:10px 16px;border:1px solid var(--ibd);border-radius:8px;background:var(--card);color:var(--fg);font-size:14px;box-shadow:0 6px 24px rgba(0,0,0,.22);overflow-wrap:anywhere}
#brief-scrim{position:fixed;inset:0;z-index:29;background:rgba(0,0,0,.42)}
body.brief-open::after{display:none}
@media(min-width:800px){body.brief-open #layout,body.panel-pin.brief-open #layout{padding-right:var(--bw)}
body.brief-open #panel,body.brief-open #panel-edge,body.brief-open #panel-scrim,body.brief-open #panel-open{visibility:hidden}
body.brief-open #reload,body.brief-open #totop{right:calc(var(--bw) + 20px)}      /* the page's pair stays in use, left of the panel */
#brief-scrim{display:none}}
@media__NARROW__{#brief-resize{display:none}
body.brief-open #panel-open{visibility:hidden}
#brief{top:auto;left:0;width:auto;height:92vh;height:92dvh;border-left:0;border-radius:16px 16px 0 0;overflow:hidden}
.brief-top,#brief .bhead{touch-action:none;user-select:none;-webkit-user-select:none}
.bgrab{display:block;width:44px;height:5px;margin:0 auto;border-radius:3px;background:var(--ibd);position:relative;top:6px}
.brief-bar{flex-wrap:wrap;gap:4px;padding:12px 8px 0}
.brief-bar .b{min-width:44px;min-height:44px;padding:3px 8px}
.bitem form.ianswer textarea{font-size:16px}
.bitem .bfoot{display:grid;grid-template-columns:minmax(0,1fr) auto;column-gap:8px;align-items:center}
.bitem .bfoot>*{grid-column:1/-1}
.bbody .tl>li.now{margin-right:-8px}      /* on a 360 px phone the step form in the box stays 300 px or wider, so its chip stays left of the composer */
.bbody .nbox .bfoot,.bbody .nbox>form.ianswer:not([data-cards]){padding-left:6px;padding-right:6px}
html.sheet,html.sheet body{overflow:hidden}}
main.briefpage{overflow-wrap:anywhere}
#brief-page>.bitem{margin-top:12px;border:1px solid var(--line);border-radius:12px}
#brief-page>.bchanged{box-sizing:border-box}
#brief-page .bhead{border-radius:12px 12px 0 0;position:sticky;top:var(--bhd,var(--hdr,0px));z-index:4}
#brief-page .bbody{flex:none;overflow:visible}
#brief-page .bfoot,#brief-page .bbody>form.ianswer:not([data-cards]){border-radius:0 0 12px 12px}
body:has(main.briefpage) .fab,body:has(main.briefpage) #totop{display:none}
.bbody .bcanvas{flex:none;display:flex;flex-direction:column;margin:10px 0 0}
.bcanvas>iframe{flex:none;width:100%;height:360px;border:0;border-radius:8px;box-shadow:0 0 0 1px var(--line);background:transparent}      /* no scroll box of its own: the page reports its height and the script sets it (360 px until then); */      /* the frame takes the board's color-scheme (inherited), so its backdrop matches the theme the page is served in */
.bbody .bcanvas-older{margin:10px 0 0;font-size:13px}.bcanvas-older>summary{cursor:pointer;color:var(--mut);min-height:28px}.bcanvas-older>.bcanvas{display:flex;flex-direction:column;margin:8px 0 0}
.bsent .bnow{margin:4px 0 0;font-size:13px;color:var(--mut)}
.bcanvas-open{align-self:flex-end;margin-top:4px;font-size:13px;color:var(--mut)}
@media(pointer:coarse){.bcanvas-open{display:inline-flex;align-items:center;min-height:44px}}
.bbody .bbrief{margin:0;font-size:14px;line-height:1.5}
.bbrief .bpart{margin:0 0 8px}.bbrief .bpart:last-child{margin-bottom:0}
.bbrief .bpl{display:block;font-size:12px;font-weight:600;color:var(--mut);text-transform:uppercase;letter-spacing:.03em}
.bbrief .bpart-question .bpt{font-size:16px;font-weight:600;line-height:1.45}
.bbrief .bpt{overflow-wrap:anywhere}
.bbrief>.xp{margin-top:4px}
.bbody .iask,.bbody .draft{margin-bottom:14px}.bbody .isent{margin-bottom:12px}
""".replace("__NARROW__", _NARROW).replace("__DEF__", str(DEFAULT_W))

# One script for both places. On the home page it opens the brief of the row whose title was clicked in the panel (the address becomes ?item=<key>: Back, Escape and the close button
# close it) and says when the open item changed under it. In both places an answer is the page's own form, posted to the one answer route with `Accept: application/json`;
# the brief read again with ?sent=<code> says what happened, and is drawn in place. Nothing here leaves the page by itself: a brief that cannot be read says so, with a link.
#
# What he has picked or written and not sent is a draft, one per item (D), kept in sessionStorage so it comes back after the detail view, the full screen view or a reload;
# where the browser keeps nothing, leaving asks first. A draft's fields: c the picked value, l that card's words, r the question the pick was made on (the form's ref),
# t the note, f the kind of box the note was written in (ask, step, comment), h a note that no longer fits the item's box (offered, never put in another kind of box by
# itself), x the words of a pick that was dropped because the question changed, e why the last send failed, s a send under way.
_TO_ITEM = "function ssToItem(k,p){k=keyAt(p||'@ROOT@/items/',k);if(!k)return false;if(P)open(k,cur?'step':'click');else location.href=page(k)}"      # a link to an item in a canvas frame (p: the address its items start at, the frame's data-items): the panel opens it, on the board the frame is of (the brief's own page goes to it)
JS = r"""(function(){
if(!window.fetch||!window.DOMParser||!window.URLSearchParams)return;
var P=document.getElementById('brief'),FULL=document.getElementById('brief-page'),V=P?document.getElementById('brief-main'):FULL;
if(!V)return;
@LEFT@
var ID=/^([a-z][0-9]+|[1-9][0-9]*|board-tmp-[a-z0-9-]*[a-z0-9]-[1-9][0-9]*)$/,KEY=/^(?:[a-z][a-z0-9-]{1,31}\/)?([a-z][0-9]+|[1-9][0-9]*|board-tmp-[a-z0-9-]*[a-z0-9]-[1-9][0-9]*)$/,ADDR=/^(?:\/([A-Za-z0-9._-]+))?\/items\/([^\/?#]+)$/,OWN='@ROOT@'.slice(1),STORE='ss-brief-drafts',LIMIT=30000,
D={},SENDING={},ANSWERED={},LINE={},LINEKEEP=120000,stored=true,armed=false,cur=null,toast=document.getElementById('brief-toast'),tt=0;
function $(s,r){return (r||document).querySelector(s)}
function all(s,r){return [].slice.call((r||document).querySelectorAll(s))}
// An item is keyed by its number on this page's own board (a2) and by board and number on any other (other/a2), so two boards that both have a2 are two items. `page` is where the key's item is served: another board's under
// its name (`/other/items/a2`, the address its row links), this board's at this page's own prefix.
function page(k){var i=k.indexOf('/');return i<0?'@ROOT@/items/'+k:['',k.slice(0,i),'items',k.slice(i+1)].join('/')}
// the key of an item address `<prefix><number>` (a row's link, a canvas frame's items address plus a number), '' for any other shape: the address is matched whole, so `/x/y/items/5` is nothing and a board's name is never read off a longer path
function keyAt(p,k){var m=ADDR.exec(p+k);if(!m||!ID.test(m[2]))return '';return m[1]&&m[1]!==OWN?m[1]+'/'+m[2]:m[2]}
function el(tag,cls,text){var e=document.createElement(tag);if(cls)e.className=cls;if(text)e.textContent=text;return e}
function btn(cls,text,fn){var b=el('button',cls,text);b.type='button';if(fn)b.addEventListener('click',fn);return b}
function link(k,cls,text){var a=el('a',cls,text);a.setAttribute('href',page(k.indexOf('/')<0&&ownb()?ownb()+'/'+k:k));return a}      // the page of an item, the board named where the page has a board name (an item address with no board is no address there)
// another board's article comes drawn for that board: a root-relative address in it that does not already start with the board's name is put under it, so a form posts and a link goes to the board it is of. A `/?board=` address (the canvas line) is the shell's own, at the root already
function under(n,k){var i=k.indexOf('/');if(i<0)return;var b='/'+k.slice(0,i);all('form',n).forEach(function(f){f.setAttribute('data-base',b);f.setAttribute('data-board',b.slice(1))});      // a form of another board asks that board for its token and returns to this page naming it
all('[href],[action],[src]',n).forEach(function(e){['href','action','src'].forEach(function(x){var v=e.getAttribute(x);
if(v&&v.charAt(0)==='/'&&v.charAt(1)!=='/'&&v!==b&&v.indexOf(b+'/')!==0&&v.indexOf(b+'?')!==0&&!/^\/(\?board=|ui\/|fonts\/|favicon|manifest|apple-touch|icon-)/.test(v))e.setAttribute(x,b+v)})})}
// a canvas frame is as tall as its page, so the panel is the one thing that scrolls: the page (served with ?fit=1) posts its height to this window, and only the frame it came from is sized, within 120 to 20000 px.
// A frame drawn again (the panel redrawn) starts at the height its page last gave, and with the board's theme in its address before it is inserted, so it is asked for once.
@FIT@
function load(url){var c=window.AbortController?new AbortController():null,t=c?setTimeout(function(){c.abort()},15000):0;
return fetch(url,{cache:'no-store',credentials:'same-origin',headers:{'Accept':'text/html'},signal:c?c.signal:undefined})
.then(function(r){if(!r.ok)throw 0;return r.text()}).then(function(x){clearTimeout(t);var a=new DOMParser().parseFromString(x,'text/html').querySelector('article.bitem');if(!a)throw 0;return a},function(e){clearTimeout(t);throw e})}
// ---- the rows of every list this page draws: one selector for them all (the home's lists, the Closed page's New and Last 14 days, this board's rows and another's). A row opens the panel when its title link is one keyOf reads
var ROW='li.irow';
function keyOf(li){var a=li&&$('a.ir-link',li),h=a&&(a.getAttribute('href')||''),m=a&&/\/items\/([^\/?#]+)$/.exec(h),x=a&&ADDR.exec(h),b=li&&li.getAttribute('data-bd')||'';      // this board's own address only: a row of another board stays a link, unless this page placed it (data-bd, all_boards_view.place), whose link must name that board
var s=a&&/^\/\?(?:board=[^&#]+&)?item=([^&#]+)$/.exec(h);if(s){var sk='';try{sk=decodeURIComponent(s[1])}catch(e){}if(!sk||!KEY.test(sk))return '';if(b)return sk.indexOf(b+'/')===0?sk:'';var i=sk.indexOf('/');return i<0?sk:sk.slice(0,i)===ownb()?sk.slice(i+1):''}      // an item's address in the `/` shell (`/?item=<key>`, all_boards_view.item_href; the older `/?board=<name>&item=<key>` is read too): the key is its `item`, every link names its board; a row without `data-bd` is this page's own board's, so its key is the bare id, and another board's is `<name>/<id>`
if(!b)return m&&(h===page(m[1])||x&&x[1]&&x[1]===ownb()&&h===x[0])&&KEY.test(m[1])?m[1]:'';return x&&ID.test(x[2])&&x[1]===b&&KEY.test(b+'/'+x[2])?b+'/'+x[2]:''}
function ownb(){var p=document.getElementById('brief');return p&&p.getAttribute('data-own')||''}      // this page's own board's name (panel_html), the name its rows' links carry
function rows(){return all(ROW).filter(function(li){return li.getClientRects().length&&keyOf(li)})}
function rowFor(k){return left()?null:all(ROW).filter(function(li){return keyOf(li)===k})[0]||null}
function rowForm(li){return li?$('form.hanswer',li):null}
// ---- a form and its draft
function form(r){return r?$('form.ianswer',r):null}
function boxForm(){var a=cur&&$('article.bitem',V);return a?form(a):null}
function drawn(f){return !!f&&f.matches('[data-cards],[data-step]')}
function family(f){return f.hasAttribute('data-step')?'step':f.hasAttribute('data-cards')||$('button[value=answer]',f)?'ask':'comment'}
function refOf(f){var x=$('input[name=ref]',f);return x?x.value:''}
function chosen(f){return $('input[name=choice]:checked',f)}
function noteOf(f){var t=$('textarea',f);return t?t.value:''}
function label(p){var c=p.closest('.acard'),l=c&&$('.alab',c),k=l&&$('.akey',l);return l?(k?k.textContent+' · '+l.textContent.slice(k.textContent.length):l.textContent):p.value}
function sync(f){if(window.ssCards&&drawn(f))ssCards.sync(f)}
function entry(k){return D[k]||(D[k]={})}
// what no longer fits the box is set aside, never dropped: the note is held, the pick is named
function stash(d){if(d.t){d.h=d.h&&d.h!==d.t?d.h+'\n\n'+d.t:d.t;d.t=''}if(d.c){d.x=d.l||d.c;d.c=''}d.f=''}
function holds(d){return !!(d.c||d.t||d.h||d.x||d.e||d.s)}
function read(){try{var v=JSON.parse(sessionStorage.getItem(STORE)||'{}');return v&&typeof v==='object'?v:{}}catch(e){return null}}
function save(){Object.keys(D).forEach(function(k){if(!holds(D[k]))delete D[k]});
if(stored)try{if(Object.keys(D).length)sessionStorage.setItem(STORE,JSON.stringify(D));else sessionStorage.removeItem(STORE)}catch(e){stored=false}
guard()}
// leaving is asked about only when it would lose something: a send from the brief is under way, or this browser keeps no draft and there is one
function warn(e){if(left())return;e.preventDefault();e.returnValue=''}
function guard(){var need=Object.keys(SENDING).some(function(k){return !SENDING[k].row})||(!stored&&Object.keys(D).some(function(k){var d=D[k];return !SENDING[k]&&!!(d.c||d.t||d.h)}));
if(need!==armed){armed=need;window[need?'addEventListener':'removeEventListener']('beforeunload',warn)}}
// the one place a field he touched goes into the draft
function capture(k,f,t){var fam=family(f),d=entry(k);if(d.f&&d.f!==fam)stash(d);
if(t.tagName==='TEXTAREA')d.t=t.value;else{var p=chosen(f);d.c=p?p.value:'';d.l=p?label(p):'';d.r=refOf(f);delete d.x}
d.f=d.c||d.t?fam:'';save()}
// the draft into a form. `fresh`: the form has just arrived from the server, so what no longer fits it is set aside; a form already on the page only shows what fits
function put(k,f,fresh){var d=D[k];if(!f){if(fresh&&d){stash(d);delete d.x;save()}return}      // no form at all: the item asks nothing now, so a pick has no question to be picked again for
if(!d){if(fresh)return;d={}}
var ref=refOf(f),radios=all('input[name=choice]',f);
if(fresh){if(d.f&&d.f!==family(f))stash(d);else if(d.c&&((ref&&d.r&&ref!==d.r)||!radios.some(function(i){return i.value===d.c}))){d.x=d.l||d.c;d.c=''}save()}
var mine=!d.f||d.f===family(f),t=$('textarea',f),v=(mine&&d.t)||'';
if(t&&t.value!==v)t.value=v;
radios.forEach(function(i){i.checked=mine&&!!d.c&&i.value===d.c&&(!ref||!d.r||ref===d.r)});
var p=chosen(f);f._was=p?p.value:'';sync(f)}
function words(d,f){var o=[];if(d&&d.e)o.push(d.e);if(d&&d.x)o.push(SST(f&&f.matches('[data-cards]')?'js.brief.repick':'js.brief.pick_gone',{what:d.x}));return o}
function tellIn(box,k,lines){box.textContent=lines.join(' ')+' ';var b=btn('b bdismiss',SST('js.brief.dismiss'));b.setAttribute('data-dismiss',k);box.appendChild(b)}
// what the brief says about the open item's draft: under Send where there is a box, else at the top, with the note that fits no box
function notes(){var art=cur&&$('article.bitem',V);if(!art)return;var k=cur.k,f=form(art),d=D[k],E=f&&$('.aerr',f),lines=words(d,f),sig=JSON.stringify([!!f,lines,d&&d.h||'']);
if(art._said===sig)return;art._said=sig;var old=$('.bheld',art);if(old)old.remove();
if(E){if(lines.length)tellIn(E,k,lines);else E.textContent='';E.hidden=!lines.length}
if(!d||!(d.h||(!E&&lines.length)))return;var box=el('div','bheld');
if(!E&&lines.length){var p=el('p','isent warn');p.setAttribute('role','alert');tellIn(p,k,lines);box.appendChild(p)}
if(d.h){var dr=el('div','draft'),head=el('div','dhead'),pre=el('pre');head.appendChild(el('b','dlab',SST('js.brief.unsent')));head.appendChild(btn('b copy',SST('js.copy')));
if(f){var u=btn('b buse',SST('js.brief.use_held'));u.setAttribute('data-use',k);head.appendChild(u)}
var x=btn('b bdrop',SST('js.brief.discard'));x.setAttribute('data-discard',k);head.appendChild(x);pre.appendChild(el('code','',d.h));dr.appendChild(head);dr.appendChild(pre);box.appendChild(dr)}
var body=$('.bbody',art),s=$('.bsent',body);body.insertBefore(box,s?s.nextSibling:body.firstChild)}
function rowNote(k){var li=rowFor(k);if(!li)return;var d=D[k];if(d&&d.x&&!rowForm(li)){delete d.x;save()}      // a pick set aside for a row that asks nothing now: the item moved on, there is nothing to pick again
var lines=words(d,rowForm(li));if(d&&d.h)lines.push(SST('js.brief.held_row'));var p=$('.bnote',li),sig=lines.join(' ');
if(!sig){if(p)p.remove();return}
if(!p){p=el('p','isent warn bnote');p.setAttribute('role','status');li.appendChild(p)}
if(p._said!==sig){p._said=sig;tellIn(p,k,lines)}}
// every form of an item with a send under way is shut, wherever it is drawn, until the reply
function lock(f,v){if(f.hasAttribute('data-lock'))return;f.setAttribute('data-lock','');f.setAttribute('aria-busy','true');
all('button[name=act]',f).forEach(function(b){b.disabled=true;if(!b.hasAttribute('data-spent'))b.setAttribute('data-spent','lock');
if(b.value===v){b._label=b.innerHTML;b.setAttribute('aria-busy','true')}});var E=$('.aerr',f);if(E){E.textContent=SST('js.send.sending');E.hidden=false}}
function unlock(f){if(!f.hasAttribute('data-lock'))return;f.removeAttribute('data-lock');f.removeAttribute('aria-busy');var tk=$('input[name=token]',f);
all('button[name=act]',f).forEach(function(b){if(b.getAttribute('data-spent')==='lock'){b.removeAttribute('data-spent');b.disabled=!(tk&&tk.value)}
if(b._label!==undefined){b.innerHTML=b._label;delete b._label;b.removeAttribute('aria-busy')}});var E=$('.aerr',f);if(E&&(E.textContent===SST('js.send.sending')||E.textContent===SST('js.send.busy'))){E.textContent='';E.hidden=true}sync(f)}
function lockAll(){if(left())return;var l=[],f=boxForm();if(f)l.push([cur.k,f]);all('li.irow.hrow').forEach(function(li){var r=rowForm(li),k=keyOf(li);if(r&&k)l.push([k,r])});
l.forEach(function(p){var s=SENDING[p[0]];if(s)lock(p[1],s.v);else unlock(p[1])})}
// the draft changed by something other than typing: say it everywhere the item shows
function both(k){if(cur&&cur.k===k){var f=boxForm();if(f)put(k,f,false);notes()}var r=rowForm(rowFor(k));if(r&&D[k])put(k,r,false);rowNote(k)}
// ---- sending
function noticeOf(code,i){try{return JSON.parse((PG&&PG.querySelector('#sent-notes')||document.getElementById('sent-notes')).getAttribute('data-notes'))[code][i]}catch(e){return i?code:''}}
// no reply (in time, or at all) and a server that failed both leave it unknown whether the answer was recorded, and say so. The request stays open past the limit: a save that comes back
// later goes to `late`, unless a newer send of the item has started, from here or from a row (window.ssSends, counted per form address and shared with ui/render_js.py _ANSWER_JS)
var SENDS=window.ssSends||(window.ssSends={});
function post(url,data,done,fail,late){var n=SENDS[url]=(SENDS[url]||0)+1,over=false,t=setTimeout(function(){end(fail,SST('js.brief.unsure'))},LIMIT);
function end(fn,v){if(over){if(fn===done&&late&&SENDS[url]===n)late(v);return}over=true;clearTimeout(t);fn(v)}
fetch(url,{method:'POST',body:data,credentials:'same-origin',cache:'no-store',headers:{'Accept':'application/json'}})
.then(function(r){return r.text().then(function(x){var j=null;try{j=JSON.parse(x)}catch(e){}
if(r.ok&&j&&typeof j.sent==='string'&&j.sent)return end(done,j.sent);
if(r.status>=500)return end(fail,SST('js.brief.unsure'));
x=String(x||'').replace(/\s+/g,' ').trim();end(fail,SST('js.answer.nothing_sent',{why:!r.ok&&x&&x.length<400&&x.charAt(0)!=='<'?x:SST('js.answer.bad_reply',{what:r.ok?SST('js.answer.unexpected_page'):r.status})}))})})
.catch(function(){end(fail,SST('js.brief.unsure'))})}
function failure(k,why){var d=entry(k);d.e=why;delete d.s;save();notes();rowNote(k);if(P&&!(cur&&cur.k===k))tell(k,why)}
function send(f,b){var k=cur.k,art=f.closest('article.bitem');if(SENDING[k])return;
var data=new URLSearchParams(new FormData(f));if(b&&b.name)data.append(b.name,b.value);if(f._ids){var fi=f._ids();if(fi)data.append('files',fi)}      // the files of the note (the attach glue, ui/attach.py); the panel is drawn anew from the server's page after a recorded send, so its chips go with it, and a refused send keeps them
var p=chosen(f),snap={c:p?p.value:'',l:p?label(p):'',t:noteOf(f),rec:(art.getAttribute('data-recorded')||'').split(' '),quiet:(art.getAttribute('data-keep')||'').split(' ')};
var d=entry(k);if(d.f&&d.f!==family(f))stash(d);d.t=snap.t;d.c=snap.c;d.l=p?label(p):'';d.r=refOf(f);d.f=d.c||d.t?family(f):'';d.s=Date.now();delete d.e;
SENDING[k]={v:b?b.value:''};cur.n++;save();notes();lockAll();rowNote(k);
var url=f.getAttribute('action'),n;
post(url,data,function(code){if(left()&&SENDS[url]!==n){delete SENDING[k];return}answered(k,code,snap)},function(why){delete SENDING[k];if(left()){if(SENDS[url]===n)window.ssSettle(k,snap,why);return}guard();lockAll();failure(k,why);if(cur&&cur.k===k)check()},
function(code){if(SENDING[k])return;SENDING[k]={v:''};if(toast&&toast.getAttribute('data-k')===k)toast.hidden=true;if(cur&&cur.k===k)cur.n++;lockAll();answered(k,code,snap)});      // the save came back after the give-up: shown as one in time is
n=SENDS[url]}
// the board replied with a code: a code that recorded something ends the draft (what he typed meanwhile stays), any other keeps all of it. Then the item is read again.
function answered(k,code,snap){var rec=snap.rec.indexOf(code)>=0;
if(left()){delete SENDING[k];window.ssSettle(k,snap,rec?'':SST('js.answer.nothing_sent',{why:noticeOf(code,1)}));return}      // the page was left: the script of the page shown now ends the draft
var d=entry(k);delete d.s;
if(rec){if(d.t===snap.t)d.t='';if(d.c===snap.c)d.c='';delete d.e;delete d.x;if(!d.c&&!d.t)d.f=''}
save();
load(page(k)+'/brief?sent='+encodeURIComponent(code)).then(function(a){if(left())return;delete SENDING[k];guard();
var s=$('.bsent',a),ok=!!s&&s.getAttribute('data-ok')==='1',said=s?($('.isent',s)||s).textContent:noticeOf(code,1),here=!!cur&&cur.k===k;
if(ok&&here)yours(s,[snap.l||snap.c,snap.t.trim()].filter(Boolean).join(': '));      // the panel stays on the item: the notice names his answer, then what happens next (drawn by the server under it)
if(ok){if(!!form(a)&&rowFor(k))rowAgain(k,said);else{ANSWERED[k]=1;rowSent(k,said)}}else if(rec)rowReset(k);      // an item that still asks keeps its row usable (the row is drawn again from the page); one that does not is dimmed as Sent
lockAll();
if(here&&snap.quiet.indexOf(code)>=0)failure(k,said);
else if(here){cur.n++;cur.sent=ok?s.cloneNode(true):null;cur.sentFp=a.getAttribute('data-fp')||'';render(a);show()}
else if(!rec)failure(k,said);
rowNote(k);if(!ok)window.dispatchEvent(new Event('focus'))},      // refused: the row is behind, so ask for the lists now; a sent one stays dimmed until their next refresh
function(){if(left())return;delete SENDING[k];guard();lockAll();
if(rec){ANSWERED[k]=1;rowSent(k,SST('js.brief.sent'));if(cur&&cur.k===k)unread(k)}
else failure(k,SST('js.answer.nothing_sent',{why:noticeOf(code,1)}));
window.dispatchEvent(new Event('focus'))})}
// a reply to a send of a page since left, run by the newest script of this kind (window.ssSettle): it changes this item's draft and nothing else, on what is stored now, never on the left page's copy.
// Recorded (no `why`): what was sent goes, from the draft and the note; what differs was written since and stays. Not recorded, or unknown: the item says why.
function settle(k,snap,why){if(SENDING[k])return;if(stored)D=read()||D;var d=D[k];
if(why){d=entry(k);d.e=why;delete d.s}
else{if(!d)return;if(d.t===snap.t)d.t='';if(d.h===snap.t)delete d.h;if(d.c===snap.c)d.c='';if(d.x===(snap.l||snap.c))delete d.x;delete d.e;delete d.s;if(!d.c&&!d.t)d.f=''}
save();var r=rowForm(rowFor(k));if(r)put(k,r,false);both(k)}
function yours(s,words){if(!words||$('.bsaid',s))return;var p=el('p','bnow bsaid',SST('js.brief.you_said',{what:words.length>300?words.slice(0,300)+'…':words}));s.insertBefore(p,s.children[1]||null)}
function rowReset(k){var f=rowForm(rowFor(k));if(f){f.reset();f._sent=0;sync(f);if(D[k])put(k,f,false)}}      // f._sent: the submit guard of the page's own script, cleared so a second send is not held back
function rowSent(k,said){rowDim(rowFor(k),said)}
function sentLine(li,said,t){var p=$('.bsentline',li),k=keyOf(li),f=rowForm(li);if(k)LINE[k]={s:said,t:t||Date.now(),r:f?refOf(f):(LINE[k]&&LINE[k].r)||''};if(p)p.textContent=said;else li.appendChild(el('p','isent ok bsentline',said))}      // one Sent line on a row, saying the newest send; LINE keeps it (and the question the row asked) for the lists' refresh, which draws the row anew
function lineBack(){Object.keys(LINE).forEach(function(k){var li=rowFor(k),f=rowForm(li),l=LINE[k];if(Date.now()-l.t>LINEKEEP){delete LINE[k];return}if(!li||$('.bsentline',li))return;if(f&&l.r&&refOf(f)!==l.r){delete LINE[k];return}if(!f)li.classList.add('sent');sentLine(li,l.s,l.t)})}      // a row the refresh drew from the board keeps its Sent line, so the answer is not told for a moment and then gone; a row that asks another question now is clean, and a line is kept for two minutes only (an identical ask has the same ref, so a long-kept line could be put on a new ask)
function rowDim(li,said){if(!li)return;li.classList.add('sent');var f=rowForm(li);if(f){f.reset();f.hidden=true;f.removeAttribute('data-gid')}
sentLine(li,said)}
// the item still asks after the send (a pick with a note on a question that changed, which is kept as a comment while the ask stands): the row is read again from the page itself and put back in its place, so its form
// takes the next send; the page's address, scroll and panel are not touched. A page that cannot be read leaves the row as it was: its form reset, with what was typed while the send was under way (the draft) put back, and the Sent line.
function rowAgain(k,said){var li=rowFor(k),id=li&&li.id;if(!li)return;var keep=function(){var l=rowFor(k);if(!l)return;rowReset(k);sentLine(l,said)};
if(!id||!window.fetch){keep();return}
fetch(location.pathname+location.search,{cache:'no-store',credentials:'same-origin',headers:{'Accept':'text/html','X-Stackshot-Fresh':'1'}}).then(function(r){if(!r.ok||r.redirected)throw 0;return r.text()}).then(function(t){
var doc=new DOMParser().parseFromString(t,'text/html'),n=[].filter.call(doc.querySelectorAll('li[id]'),function(x){return x.id===id})[0],cur_=rowFor(k);
if(!cur_)return;if(!n||!$('form.hanswer',n)){rowDim(cur_,said);ANSWERED[k]=1;return}
var x=document.importNode(n,true);cur_.parentNode.replaceChild(x,cur_);sentLine(x,said);document.dispatchEvent(new Event('stackshot:swapped'))}).catch(keep)}
// ---- the brief itself
function show(){if(P)P.focus({preventScroll:true});else window.scrollTo(0,0)}
function nextButton(s){if(P&&!$('.bnext',s))s.appendChild(btn('b bnext',SST('js.brief.next')))}
function render(a,keep){var k=cur.k,b=$('.bbody',V),y=keep&&b?b.scrollTop:0,had=!!P&&P.contains(document.activeElement),n=document.importNode(a,true);under(n,k);fitIn(n);
[].slice.call(V.children).forEach(function(c){if(!c.classList.contains('bback'))c.remove()});V.appendChild(n);cur.fp=n.getAttribute('data-fp')||'';
var f=form(n);if(cur.sent&&cur.fp!==cur.sentFp&&drawn(f))cur.sent=null;      // the item asks again: the last answer's notice goes
put(k,f,true);if(f)sync(f);
if(cur.sent){n.classList.add('justsent');var s=$('.bsent',n),into=$('.bbody',n);if(!s){s=cur.sent.cloneNode(true);into.insertBefore(s,into.firstChild)}nextButton(s)}
lockAll();notes();var r=rowForm(rowFor(k));if(r&&D[k])put(k,r,false);rowNote(k);
$('.bbody',n).scrollTop=y;if(had&&!P.contains(document.activeElement))P.focus({preventScroll:true});
document.dispatchEvent(new Event('stackshot:inserted'));
document.dispatchEvent(new Event('stackshot:redrawn'))}      // a "?" left open stays open on the markup that came; one of another item is forgotten
// recorded, but the item could not be read again: say so where the box was
function unread(k){var art=$('article.bitem',V);if(!art)return;var f=form(art);if(f)f.remove();var body=$('.bbody',art),s=el('div','bsent'),p=el('p','isent ok',SST('js.brief.sent_unread')+' ');
s.setAttribute('data-ok','1');p.setAttribute('role','status');p.appendChild(link(k,'',SST('js.brief.open_page')));s.appendChild(p);s.appendChild(btn('b bretry',SST('js.brief.retry'),latest));nextButton(s);
body.insertBefore(s,body.firstChild);cur.fp='unread';
var done=el('div','bsent');done.setAttribute('data-ok','1');done.appendChild(el('p','isent ok',SST('js.brief.sent')));cur.sent=done;cur.sentFp='';      // once the item can be read, it still says Sent
notes();show()}
function banner(text){var old=$('.bchanged',V);if(old)old.remove();var n=el('div','bchanged');n.setAttribute('role','status');n.appendChild(el('span','',text));n.appendChild(btn('b warn',SST('js.brief.show_latest'),latest));V.insertBefore(n,V.firstChild)}
// each read has a number: only the newest one is drawn, so an older one cannot put the item back as it was. The read he asked for (Show latest, Try again) is not dropped by a check of the
// live refresh that comes while it is under way (the refresh a write starts lands within moments of it): that check waits for the read, then runs, whether the read was drawn or failed
function latest(){var me=cur;if(!me)return;var n=++me.n;me.asked=n;
function end(){if(me.asked!==n)return;me.asked=0;if(me.again&&cur===me){me.again=0;check()}}
load(page(me.k)+'/brief').then(function(a){try{if(cur===me&&me.n===n)render(a,true)}finally{end()}},function(){try{if(cur===me&&me.n===n)banner(SST('js.brief.fail_load'))}finally{end()}})}
// the lists moved on: read the open item again; with nothing half-written it is drawn anew, else a line says it changed and the draft stays
function check(){var me=cur;if(!me||!me.fp||SENDING[me.k])return;if(me.asked){me.again=1;return}var n=++me.n;load(page(me.k)+'/brief').then(function(a){if(cur!==me||me.n!==n||SENDING[me.k])return;var old=$('.bchanged',V);
if(a.getAttribute('data-fp')===me.fp){if(old)old.remove();return}
var f=boxForm(),at=document.activeElement,typing=!!f&&f.contains(at)&&at.tagName==='TEXTAREA',d=D[me.k];
if(!(d&&(d.c||d.t))&&!typing){render(a,true);return}
if(!old)banner(SST('js.brief.changed'))},function(){})}
V.addEventListener('submit',function(e){var f=e.target;if(!f.matches('form.ianswer')||e.submitter===undefined)return;e.preventDefault();send(f,e.submitter)});
function typed(e){var t=e.target;if(!t||!t.matches||!t.form)return;var radio=t.matches('input[name=choice]'),text=t.matches('textarea[name=text]');
if(!((radio&&e.type!=='input')||(text&&e.type==='input')))return;
var f=t.form,k='',inside=V.contains(f);if(inside)k=cur?cur.k:'';else if(f.matches('form.hanswer'))k=keyOf(f.closest('li.irow.hrow'));if(!k)return;
capture(k,f,t);
// the row and the brief are one draft: what is picked or written in either shows in the other
var other=inside?rowForm(rowFor(k)):cur&&cur.k===k?boxForm():null;if(other)put(k,other,false);notes();rowNote(k)}
['input','change','click'].forEach(function(n){document.addEventListener(n,typed)});
document.addEventListener('click',function(e){var b=e.target.closest&&e.target.closest('[data-dismiss],[data-use],[data-discard]');if(!b)return;e.preventDefault();
var k=b.getAttribute('data-dismiss')||b.getAttribute('data-use')||b.getAttribute('data-discard'),d=D[k];if(!d)return;
if(b.hasAttribute('data-dismiss')){delete d.e;delete d.x}
else if(b.hasAttribute('data-discard'))delete d.h;
else{var f=cur&&cur.k===k?boxForm():null,t=f&&$('textarea',f);if(!t||SENDING[k])return;var held=d.h;delete d.h;t.value=t.value?t.value+'\n\n'+held:held;capture(k,f,t);sync(f)}
save();both(k)});
// ---- the drafts a page starts with
try{sessionStorage.setItem(STORE+'-probe','1');sessionStorage.removeItem(STORE+'-probe')}catch(e){stored=false}
D=(stored&&read())||{};
// a row's own Send leaves the page and comes back as ?sent=<code>&item=<key>: a code that recorded something ends that draft
if(P){var q0=new URLSearchParams(location.search),sk=q0.get('sent'),si=q0.get('item');
if(si&&q0.get('board'))si=q0.get('board')+'/'+si;      // a row of another board comes back with that board's name beside the number
if(sk&&si&&D[si]){var d0=D[si];delete d0.s;if(noticeOf(sk,0)==='ok'){d0.t='';d0.c='';d0.f='';delete d0.e;delete d0.x}}}
// a send that never came back to a page: it may have been recorded
// the marker holds the time it was set: one older than a few minutes (or an old build's, a plain 1) is a send long settled, and says nothing
function lost(){var now=Date.now();Object.keys(D).forEach(function(k){var d=D[k];if(d.s&&!SENDING[k]){if(now-d.s<300000)d.e=SST('js.brief.was_sending');delete d.s}});save()}
lost();
window.ssSettle=settle;      // set on the full brief page too, which returns below: a reply to a page since left goes to the newest script (answered, send)
if(!P){var art=$('article.bitem',FULL);if(art){cur={k:art.getAttribute('data-key'),fp:art.getAttribute('data-fp')||'',sent:null,sentFp:'',n:0};var first=form(art);
put(cur.k,first,true);if(first)sync(first);lockAll();notes()}
if(/[?&]sent=/.test(location.search)&&history.replaceState)history.replaceState(history.state,'',location.pathname);
return}
// ---- the panel
var scrim=$('#brief-scrim'),root=document.documentElement,body=document.body,MQ=matchMedia('__NARROW__'),homeY=0,last=null,inerted=[],drag=null;
// the panel's width, on a wide screen: dragged by its left edge or with the arrow keys, and kept in this browser (ssBW, the head script, holds the bounds and reads the stored width)
var H=$('#brief-resize'),W=window.ssBW,rs=null,sx=0,sw=0;
function wide(){return P.getBoundingClientRect().width}
function grip(){if(!H||!W)return;H.setAttribute('aria-valuemin',W.min);H.setAttribute('aria-valuemax',W.max());H.setAttribute('aria-valuenow',Math.round(wide()))}
function widen(n,keep){n=Math.round(W.clamp(n));W.apply(n);if(keep)try{localStorage.setItem(W.key,String(n))}catch(e){}grip()}
function fresh(){try{localStorage.removeItem(W.key)}catch(e){}W.apply(null);grip()}
function ungrab(){if(rs===null)return;var id=rs;rs=null;body.classList.remove('brief-resizing');try{H.releasePointerCapture(id)}catch(x){}}
if(H&&W){
H.addEventListener('pointerdown',function(e){if(MQ.matches||(e.pointerType==='mouse'&&e.button!==0))return;e.preventDefault();rs=e.pointerId;sx=e.clientX;sw=wide();try{H.setPointerCapture(e.pointerId)}catch(x){}body.classList.add('brief-resizing')});
H.addEventListener('pointermove',function(e){if(rs===e.pointerId)widen(sw+(sx-e.clientX),false)});
function release(e){if(rs!==e.pointerId)return;var save=e.type==='pointerup';ungrab();if(save)widen(wide(),true);else grip()}
H.addEventListener('pointerup',release);H.addEventListener('pointercancel',release);
H.addEventListener('dblclick',fresh);
H.addEventListener('keydown',function(e){if(e.ctrlKey||e.metaKey||e.altKey)return;var d=e.key==='ArrowLeft'?1:e.key==='ArrowRight'?-1:0;
if(e.key==='Enter'){e.preventDefault();e.stopPropagation();fresh();return}
if(!d)return;e.preventDefault();e.stopPropagation();widen(wide()+d*(e.shiftKey?64:16),true)});
var rz=0;window.addEventListener('resize',function(){if(rz)return;rz=requestAnimationFrame(function(){rz=0;W.apply(W.read());grip()})})}
function mark(){all('li.irow.is-open').forEach(function(li){li.classList.remove('is-open')});var li=cur&&rowFor(cur.k);if(li)li.classList.add('is-open')}
// the sheet is modal: what stands beside it is inert under it (its siblings, never an ancestor: in a fragment a shell's own element holds the sheet). The panel on a wide screen is not, the lists stay in use beside it
function lay(){var on=!!cur,n=on&&MQ.matches;root.classList.toggle('sheet',n);scrim.hidden=!n;if(n)P.setAttribute('aria-modal','true');else P.removeAttribute('aria-modal');
inerted.forEach(function(e){e.inert=false});inerted=[];
if(n)[].forEach.call(P.parentNode.children,function(e){if(e!==P&&e!==scrim&&e!==toast&&!e.inert&&e.tagName!=='SCRIPT'){e.inert=true;inerted.push(e)}})}
function param(){var q=new URLSearchParams(location.search),k=q.get('item')||'',i=k.indexOf('/');if(ownb()&&i<0)return '';if(i>0&&k.slice(0,i)===ownb())k=k.slice(i+1);return !q.has('sent')&&KEY.test(k)?k:''}      // this board's own item, named in the address (`?item=<this board>/<id>`), is the bare id the page keys it by; where this page has a board name (the shell) a bare `?item=<id>` names no board and opens nothing
// opening from the list adds one history entry; going on to another item replaces it, so one Back returns to the lists
// the address keeps the page's own scope (`?board=a,b`; after a row's send that scope is in `scope`, `board` being the marker) and adds the open item: `?board=other&item=other/a2`
function where(k){var q=new URLSearchParams(location.search);if(q.has('sent')){var s=q.get('scope');['sent','item','board','scope'].forEach(function(x){q.delete(x)});if(s)q.set('board',s)}q.delete('item');if(k)q.set('item',ownb()&&k.indexOf('/')<0?ownb()+'/'+k:k);
var t=q.toString().replace(/%2F/g,'/').replace(/%2C/g,',');return location.pathname+(t?'?'+t:'')}
function address(k){var q=where(k);if(param()===k)return;if(param())history.replaceState(history.state,'',q);else{history.scrollRestoration='manual';history.pushState({brief:1},'',q)}}
function say(t){toast.textContent=t;toast.removeAttribute('data-k');toast.hidden=false;clearTimeout(tt);tt=setTimeout(function(){toast.hidden=true},4000)}
// a send that failed on an item that is not on screen: stays until he opens it or dismisses it
function tell(k,why){clearTimeout(tt);var li=rowFor(k),id=li&&$('.ir-id',li);toast.textContent='';toast.setAttribute('data-k',k);
toast.appendChild(el('span','',SST('js.brief.toast',{item:id?id.textContent:k,why:why})));
toast.appendChild(btn('b main',SST('js.brief.open_item'),function(){toast.hidden=true;open(k,cur?'step':'click')}));
toast.appendChild(btn('b',SST('js.brief.dismiss'),function(){toast.hidden=true}));toast.hidden=false}
function fill(me){V.innerHTML='';var w=el('p','bload',SST('js.brief.loading'));w.id='brief-title';V.appendChild(w);P.focus({preventScroll:true});
var n=++me.n;load(page(me.k)+'/brief').then(function(a){if(cur===me&&me.n===n)render(a)},function(){if(cur===me&&me.n===n)failed(me)})}
function failed(me){V.innerHTML='';var w=el('div','bfail'),h=el('p','',SST('js.brief.fail_load'));h.id='brief-title';h.setAttribute('role','alert');w.appendChild(h);
w.appendChild(btn('b main bretry',SST('js.brief.retry'),function(){if(cur===me)fill(me)}));w.appendChild(link(me.k,'b',SST('js.brief.open_page')));V.appendChild(w)}
function open(k,how){var me=cur={k:k,fp:'',sent:null,sentFp:'',seen:0,n:0};
if(P.hidden){homeY=window.scrollY;last=document.activeElement;P.hidden=false;body.classList.add('brief-open')}
lay();mark();grip();$('[data-bact=full]',P).setAttribute('href',page(k)+'/brief');
if(toast.getAttribute('data-k')===k)toast.hidden=true;
if(how==='click'||how==='step')address(k);
if(how==='click'&&!MQ.matches){var li=rowFor(k);if(li)li.scrollIntoView({block:'nearest'})}
fill(me)}
function closeUI(){if(!cur)return;var k=cur.k;cur=null;P.hidden=true;P.style.transform='';V.innerHTML='';document.dispatchEvent(new Event('stackshot:redrawn'));body.classList.remove('brief-open');lay();mark();
if(MQ.matches)window.scrollTo(0,homeY);var li=rowFor(k),a=li&&$('a.ir-link',li),t=a&&a.getClientRects().length?a:last;if(t&&t.focus)t.focus({preventScroll:true})}
function close(){if(!cur)return;var p=param();closeUI();if(!p)return;if(history.state&&history.state.brief)history.back();else history.replaceState(null,'',where(''))}
function step(d){if(!cur)return;var l=rows().map(keyOf),n=l.length,i=l.indexOf(cur.k);if(!n)return;var k=i<0?l[d>0?0:n-1]:l[(i+d+n)%n];if(k!==cur.k)open(k,'step')}
// the next of his turn not answered here, the ones in a folded part of the list included
function nextOpen(){var l=all('#your-move li.irow.hrow').map(keyOf).filter(Boolean),i=l.indexOf(cur.k),k=l.slice(i+1).concat(l.slice(0,i+1)).filter(function(x){return x!==cur.k&&!ANSWERED[x]})[0];
if(k)open(k,'step');else{close();say(SST('js.brief.all_done'))}}
// the rows the page has now: each gets its draft once, and says what is held for it (while the item is open, its draft is the panel's to set aside, not a new row's)
function restore(){all('li.irow.hrow').forEach(function(li){var k=keyOf(li),r=rowForm(li);if(!k)return;if(r&&!r._ss){r._ss=1;if(D[k]&&!li.classList.contains('sent'))put(k,r,!(cur&&cur.k===k&&boxForm()))}rowNote(k)})}
document.addEventListener('stackshot:newer',function(e){if(cur&&cur.seen!==e.detail){cur.seen=e.detail;check()}});
document.addEventListener('stackshot:swapped',function(){Object.keys(ANSWERED).forEach(function(k){var li=rowFor(k);if(li&&rowForm(li)&&!li.classList.contains('sent'))delete ANSWERED[k]});      // a row that asks again is open again
lineBack();restore();lockAll();mark();check()});
// a row's own Send: one at a time per item, and the item's other forms are shut with it. Heard as the event bubbles, never in capture: the capture listeners that hold a press back (a repeat within 8 s,
// files still uploading) have run by then, so a press that sends nothing shuts no form and leaves its message
document.addEventListener('submit',function(e){var f=e.target;if(!f||!f.matches||!f.matches('form.hanswer')||e.defaultPrevented)return;var k=keyOf(f.closest('li.irow.hrow')),tk=$('input[name=token]',f);if(!k||!tk||!tk.value)return;
if(SENDING[k]){e.preventDefault();return}
var p=chosen(f),d=entry(k);if(d.f&&d.f!==family(f))stash(d);d.t=noteOf(f);d.c=p?p.value:'';d.l=p?label(p):'';d.r=refOf(f);d.f=d.c||d.t?family(f):'';d.s=Date.now();delete d.e;
var s=SENDING[k]={v:e.submitter?e.submitter.value:'',row:true};save();
setTimeout(lockAll,0);      // after the form's data is taken: a button shut now would not be sent
setTimeout(function(){if(left()||SENDING[k]!==s)return;delete SENDING[k];lockAll();failure(k,SST('js.brief.unsure'))},LIMIT)});
// a row's send is over (ui/render.py _ANSWER_JS says so before it opens the reply's page, on a refusal and when no reply came): it is no longer in flight. A reply ends its stored marker too; with no reply the marker stays, so the page opened again within minutes still says to check the item
document.addEventListener('stackshot:replied',function(e){var f=e.target,k=f&&f.closest?keyOf(f.closest('li.irow.hrow')):'';if(!k)return;
if(SENDING[k]&&SENDING[k].row)delete SENDING[k];if(D[k]&&!(e.detail&&e.detail.lost))delete D[k].s;save();if(!(e.detail&&e.detail.ok))lockAll()});
// the panel opens from a row's title link alone: a click on the title (not one with a modifier key, which keeps the link's own new tab) opens it; a click anywhere else on the row does nothing of its own.
// Listened in the capture phase: a shell that hosts the page takes every plain click on a link without a target (another board's title) to the item's page, unless the click was already taken here
document.addEventListener('click',function(e){if(e.defaultPrevented||e.button!==0||e.ctrlKey||e.metaKey||e.shiftKey||e.altKey)return;var a=e.target.closest&&e.target.closest('a.ir-link'),li=a&&a.closest(ROW);
var k=li&&keyOf(li);if(!k)return;e.preventDefault();open(k,cur?'step':'click')},true);
P.addEventListener('click',function(e){var b=e.target.closest('[data-bact]');if(b){var a=b.getAttribute('data-bact');if(a==='prev')step(-1);else if(a==='next')step(1);else if(a==='close')close();else if(a==='top')$('.bbody',V).scrollTop=0;
else if(a==='full'&&ownb()&&history.state&&history.state.brief&&!(e.ctrlKey||e.metaKey||e.shiftKey||e.altKey)){e.preventDefault();location.replace(b.getAttribute('href'))}return}
if(e.target.closest('.bnext')){nextOpen();return}
// a plain click on a link in the item's text to another item (its whole address, on this host) opens that item here
var l=!(e.defaultPrevented||e.button!==0||e.ctrlKey||e.metaKey||e.shiftKey||e.altKey)&&e.target.closest('a[href]');
if(!l||!V.contains(l)||l.target||l.hasAttribute('download')||l.origin!==location.origin||l.search||l.hash)return;
var to=keyAt('',l.pathname);if(ownb()&&to.indexOf(ownb()+'/')===0)to=to.slice(ownb().length+1);
if(to&&cur&&to!==cur.k){e.preventDefault();open(to,'step')}});
scrim.addEventListener('click',close);
// the panel's own Back to top floats at the foot of the item's text, above an answer bar stuck there; with no item drawn, or no room above the bar, it is put away
var T=$('#brief-totop');
function seat(){var b=cur&&$('.bbody',V);if(!b){T.style.visibility='hidden';return}
var s=b.getBoundingClientRect(),h=T.offsetHeight,y=s.bottom-20;
all('#brief .bbody .bfoot,#brief .bbody form.ianswer:not([data-cards])').map(function(f){return f.getBoundingClientRect()}).sort(function(m,n){return n.top-m.top}).forEach(function(r){if(r.height&&r.top<y&&r.bottom>y-h)y=r.top-10});
T.style.bottom=(P.getBoundingClientRect().bottom-y)+'px';T.style.visibility=y-h<s.top?'hidden':''}
new MutationObserver(seat).observe(V,{childList:true,subtree:true,attributes:true});new ResizeObserver(seat).observe(P);
P.addEventListener('scroll',seat,true);P.addEventListener('input',seat);
document.addEventListener('keydown',function(e){if(!cur||e.defaultPrevented||e.isComposing||e.keyCode===229)return;var t=e.target,
typing=!!t&&(/^(TEXTAREA|SELECT)$/.test(t.tagName)||(t.tagName==='INPUT'&&!/^(radio|checkbox|button|submit)$/.test(t.type))||t.isContentEditable);
if(e.key==='Escape'){if(typing&&!P.contains(t))return;e.preventDefault();if(typing){t.blur();P.focus({preventScroll:true})}else close();return}
if((e.key==='j'||e.key==='k')&&!typing&&!e.ctrlKey&&!e.metaKey&&!e.altKey){e.preventDefault();step(e.key==='j'?1:-1)}});
// the sheet is dragged down by its head to close it
P.addEventListener('pointerdown',function(e){if(!MQ.matches||e.button!==0||!e.target.closest('.brief-top,.bhead')||e.target.closest('a,button'))return;drag={id:e.pointerId,y:e.clientY,d:0};try{P.setPointerCapture(e.pointerId)}catch(x){}});
P.addEventListener('pointermove',function(e){if(drag&&e.pointerId===drag.id){drag.d=Math.max(0,e.clientY-drag.y);P.style.transform='translateY('+drag.d+'px)'}});
function drop(e){if(!drag||e.pointerId!==drag.id)return;var d=drag.d;drag=null;P.style.transform='';if(e.type==='pointerup'&&d>90)close()}
P.addEventListener('pointerup',drop);P.addEventListener('pointercancel',drop);
if(MQ.addEventListener)MQ.addEventListener('change',lay);
window.addEventListener('popstate',function(){history.scrollRestoration='auto';var k=param();if(k){if(!cur||cur.k!==k)open(k,'pop')}else closeUI()});
// this page brought back by the browser (Back from another one): the drafts may have been sent or changed since it was left
window.addEventListener('pageshow',function(e){if(!e.persisted)return;var was=D;if(stored)D=read()||D;
Object.keys(SENDING).forEach(function(k){if(SENDING[k].row)delete SENDING[k]});lost();
all('li.irow.hrow').forEach(function(li){var k=keyOf(li),r=rowForm(li);if(!k)return;if(r&&!li.classList.contains('sent')&&(was[k]||D[k]))put(k,r,false);rowNote(k)});lockAll();if(cur&&!SENDING[cur.k])latest()});
// the live refresh reloads the whole page when its frame changed: not while a send is under way, while the panel shows what was just answered (a reload would draw the item without it), or while an answer
// is half-written in a box that is still there (a draft of an item that has left the lists is kept in the browser and holds nothing up). takes: a title's link opens the panel, in the installed app too.
window.ssBrief={draft:function(){if(Object.keys(SENDING).length||(cur&&cur.sent))return true;return Object.keys(D).some(function(k){var d=D[k];if(!(d.c||d.t||(!stored&&d.h)))return false;if(!stored)return true;
var li=rowFor(k);return !!(cur&&cur.k===k&&boxForm())||!!(li&&rowForm(li)&&!li.classList.contains('sent'))})},
row:function(f,code){var li=f.closest('li.irow.hrow')||f.closest('li'),k=keyOf(li);if(!k){rowDim(li,noticeOf(code,1));return true}      // a row whose link names no item this script reads is still marked sent in place: the page never reloads for a row
var p=chosen(f);SENDING[k]={v:''};answered(k,code,{c:p?p.value:'',l:p?label(p):'',t:noteOf(f),rec:noticeOf(code,0)==='ok'?[code]:[],quiet:[]});return true},      // a row's send answered with `code`: the row says Sent in place, as the panel's own send does
takes:function(a){return !!a&&a.classList.contains('ir-link')&&!!keyOf(a.closest(ROW))}};
// send the frame the board's theme (dark or light, if one is set) on load, on panel draw and on theme switch
function tint(){fitIn(document)}
if(window.MutationObserver){new MutationObserver(tint).observe(document.documentElement,{attributes:true,attributeFilter:['data-theme']});new MutationObserver(tint).observe(document.body,{childList:true,subtree:true})}
tint();
restore();var k0=param();if(k0)open(k0,'load')})();""".replace("__NARROW__", _NARROW).replace("@LEFT@", LEFT_JS).replace("@FIT@", FIT_JS + LINKS_JS + _TO_ITEM).replace("@ROOT@", PREFIX)
