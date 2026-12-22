"""landing_live.py (web): what keeps the landing page (`/`, `/?board=a,b`, `/<board>`) current, as the board's own home keeps itself current.

The page is drawn per request from the boards the person is on, so there is no render stamp of its own to poll. The page carries a fingerprint of what it shows (`fingerprint`: the count cards, the
chips and the body, with the per-render age texts taken out as the board home's block fingerprints do, `ui/render_parts.py _blk_fp`); the script fetches the page's own address (uncached, with the
person's own sign-in, so the answer is what a reload would show: only boards they are on, and the same 404 for any other) every 60 s while the tab is visible and when it comes back (focus,
visibility, online, a page restored from the back-forward cache), and compares the fingerprint of the answer with its own. A different one swaps the changed parts in place; while the guard of the
board home (`ui/render_js.py _BUSY_JS`: a popover open, a field focused, text selected, an answer form holding a picked card or a typed note) holds, or a fold is open in a part, it shows the home's
"newer board" banner instead. Signed out (a 401) shows the home's "signed out" banner and stops polling; any other failure shows its "can't reach" banner and retries every 15 s. A page whose shape
differs (a board added or taken off) reloads once, then shows the banner if the reload lands on the same fingerprint.

A page sent with an item and without its lists (`PENDING`, routes/my_boards.py item_first) asks for them at once, with the same fetch, and swaps them in whatever the busy guard says (a placeholder holds nothing of the person's); an answer
sent from the panel while that fetch was out makes it ask again (every fetch after an answer asks past the server's read cache), and a fetch that fails says so in the list area, with a button to try again."""
from __future__ import annotations

import html

from stackshot.web import i18n as _i18n

SWAPPED = ("#counts", ".bchips", "#sent-notes", "#boards")      # the parts the update replaces; the header's menus and search box and the page's scripts are never touched

PENDING = '<meta name="stackshot-landing" content="pending">'

_JS = r"""(function(){var B=document.getElementById('conn'),M=document.querySelector('meta[name="stackshot-landing"]');if(!B||!M)return;
var H=M.content,S=@SWAPPED@,KF='stackshot.landing.for',KY='stackshot.landing.y',sends=0,down=false,newer=false,out=false,told=false,timer=null,last=0,inflight=null;
@BUSY@
function ss(k,v){try{if(v===undefined)return sessionStorage.getItem(k);if(v===null)sessionStorage.removeItem(k);else sessionStorage.setItem(k,v)}catch(e){return null}}
function draw(){var k=out?'out':down?'down':newer?'new':'';if(out&&!told){told=true;var a=B.querySelector('#conn-signin');if(a)a.setAttribute('href',location.pathname+location.search);document.dispatchEvent(new Event('stackshot:signedout'))}B.className='conn'+(k?' '+k:'');B.hidden=!k;var F=document.getElementById('reload'),N=B.querySelector('.c-new');if(F){if(!F.hasAttribute('data-l0'))F.setAttribute('data-l0',F.getAttribute('aria-label')||'');F.className=k==='new'?'fab new':'fab';F.setAttribute('aria-label',k==='new'&&N?N.textContent.trim():F.getAttribute('data-l0'))}}
function reload(){location.reload()}
function pend(){return document.querySelector('#boards[data-pending]')}
function lists(failed){var W=pend();if(!W)return;var l=W.querySelector('.bload');l.hidden=failed;l.nextElementSibling.hidden=!failed}
function scrolled(){var n=performance.getEntriesByType('navigation')[0],y=ss(KY),at=location.pathname+location.search+'|';
if(n&&(n.type==='reload'||n.type==='back_forward')&&y&&y.indexOf(at)===0&&!window.scrollY&&!document.documentElement.classList.contains('sheet'))window.scrollTo(0,+y.slice(at.length))}
function apply(t,n0){var D=new DOMParser().parseFromString(t,'text/html'),m=D.querySelector('meta[name="stackshot-landing"]');if(!m)throw 0;if(m.content===H)return 'same';
var W=pend();if(W&&n0!==sends)return 'stale';
var P=[];S.forEach(function(q){var o=document.querySelector(q),n=D.querySelector(q);if(!o!==!n)P.push(0);else if(o)P.push([o,n])});
if(P.indexOf(0)>=0){if(!W&&busy())return 'busy';throw 0}
if(!W&&P.some(function(p){return busy(p[0])||p[0].querySelector('details:not(.fold)[open]')||p[0].querySelector('li.lcleared')}))return 'busy';
var y=window.scrollY,open={};P.forEach(function(p){p[0].querySelectorAll('details.fold').forEach(function(d){open[d.getAttribute('data-fold')||d.id]=d.open})});
P.forEach(function(p){var x=document.importNode(p[1],true);x.querySelectorAll('details.fold').forEach(function(d){var k=d.getAttribute('data-fold')||d.id;if(k in open){if(d.open!==open[k])d.open=open[k]}else if(window.stackshotFold)window.stackshotFold(d);d._fs=d.open});p[0].parentNode.replaceChild(x,p[0])});
H=m.content;M.content=H;if(window.scrollY!==y)window.scrollTo(0,y);if(W)scrolled();document.dispatchEvent(new Event('stackshot:swapped'));return 'done'}
function check(){if(inflight)return inflight;var n0=sends,c=pend()&&window.AbortController?new AbortController():null;if(c)setTimeout(function(){c.abort()},30000);
inflight=fetch(location.pathname+location.search,{cache:'no-store',credentials:'same-origin',headers:sends?{'Accept':'text/html','X-Stackshot-Fresh':'1'}:{'Accept':'text/html'},signal:c?c.signal:undefined})
.then(function(r){if(r.status===401){out=true;throw 0}if(!r.ok||r.redirected)throw 0;return r.text()})
.then(function(t){down=false;var k;try{k=apply(t,n0)}catch(e){k='fail'}
if(k==='stale'){setTimeout(go,0)}else if(pend()&&k!=='done'){throw 0}else if(k==='fail'){if(ss(KF)!==H&&!busy()){ss(KF,H);reload()}else newer=true}else if(k==='busy')newer=true;else{newer=false;ss(KF,null)}})
.then(function(){inflight=null},function(e){inflight=null;throw e});return inflight}
function go(){clearTimeout(timer);check().catch(function(){if(!out)down=true;lists(true)}).then(function(){draw();if(!out)timer=setTimeout(poll,down?15000:60000)})}
function poll(){if(out)return;if(document.hidden){clearTimeout(timer);timer=setTimeout(poll,60000);return}var t=Date.now();if(t-last<2000)return;last=t;
document.dispatchEvent(new Event('stackshot:poll'));go()}
document.addEventListener('stackshot:sent',function(){sends++});
document.addEventListener('click',function(e){if(e.target.closest&&e.target.closest('[data-lists-retry]')){lists(false);go()}});
window.addEventListener('pagehide',function(){if(!pend())ss(KY,location.pathname+location.search+'|'+Math.round(window.scrollY))});
window.addEventListener('focus',poll);window.addEventListener('online',poll);
window.addEventListener('offline',function(){down=true;draw()});
document.addEventListener('visibilitychange',function(){if(!document.hidden)poll()});
window.addEventListener('pageshow',function(e){if(e.persisted){last=0;poll()}});
if(pend())go();else timer=setTimeout(poll,60000)})();"""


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
    """The polling script, with the board home's guard (`_BUSY_JS`) in it."""
    import json
    from stackshot.web.ui import render as R
    return "<script>" + _JS.replace("@BUSY@", R._BUSY_JS).replace("@SWAPPED@", json.dumps(list(SWAPPED))) + "</script>"
