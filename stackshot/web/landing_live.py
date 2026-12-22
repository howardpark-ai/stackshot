"""landing_live.py (web): what keeps the landing page (`/`, `/?board=a,b`, `/<board>`) current, as the board's own home keeps itself current.

The page is drawn per request from the boards the person is on, so there is no render stamp of its own to poll. The page carries a fingerprint of what it shows (`fingerprint`: the count cards, the
chips and the body, with the per-render age texts taken out as the board home's block fingerprints do, `ui/render_parts.py _blk_fp`); the script fetches the page's own address (uncached, with the
person's own sign-in, so the answer is what a reload would show: only boards they are on, and the same 404 for any other) every 60 s while the tab is visible and when it comes back (focus,
visibility, online, a page restored from the back-forward cache), and compares the fingerprint of the answer with its own. A different one swaps the changed parts in place; while the guard of the
board home (`ui/render_js.py _BUSY_JS`: a popover open, a field focused, text selected, an answer form holding a picked card or a typed note) holds, or a fold is open in a part, it shows the home's
"newer board" banner instead. Signed out (a 401) shows the home's "signed out" banner and stops polling; any other failure shows its "can't reach" banner and retries every 15 s. A page whose shape
differs (a board added or taken off) reloads once, then shows the banner if the reload lands on the same fingerprint. Once an answer form has been submitted on the page, every fetch asks past the server's read cache (another board may have recorded it)."""
from __future__ import annotations

import html

from stackshot.web import i18n as _i18n

SWAPPED = ("#counts", ".bchips", "#sent-notes", "#boards")      # the parts the update replaces; the header's menus and search box and the page's scripts are never touched

_JS = r"""(function(){var B=document.getElementById('conn'),M=document.querySelector('meta[name="stackshot-landing"]');if(!B||!M)return;
var H=M.content,S=@SWAPPED@,KF='stackshot.landing.for',down=false,newer=false,out=false,told=false,timer=null,last=0,inflight=null,sent=false;
@BUSY@
function ss(k,v){try{if(v===undefined)return sessionStorage.getItem(k);if(v===null)sessionStorage.removeItem(k);else sessionStorage.setItem(k,v)}catch(e){return null}}
function draw(){var k=out?'out':down?'down':newer?'new':'';if(out&&!told){told=true;var a=B.querySelector('#conn-signin');if(a)a.setAttribute('href',location.pathname+location.search);document.dispatchEvent(new Event('stackshot:signedout'))}B.className='conn'+(k?' '+k:'');B.hidden=!k;var F=document.getElementById('reload'),N=B.querySelector('.c-new');if(F){if(!F.hasAttribute('data-l0'))F.setAttribute('data-l0',F.getAttribute('aria-label')||'');F.className=k==='new'?'fab new':'fab';F.setAttribute('aria-label',k==='new'&&N?N.textContent.trim():F.getAttribute('data-l0'))}}
function reload(){location.reload()}
function apply(t){var D=new DOMParser().parseFromString(t,'text/html'),m=D.querySelector('meta[name="stackshot-landing"]');if(!m)throw 0;if(m.content===H)return 'same';
var P=[];S.forEach(function(q){var o=document.querySelector(q),n=D.querySelector(q);if(!o!==!n)P.push(0);else if(o)P.push([o,n])});
if(P.indexOf(0)>=0){if(busy())return 'busy';throw 0}
if(P.some(function(p){return busy(p[0])||p[0].querySelector('details:not(.fold)[open]')||p[0].querySelector('li.lcleared')}))return 'busy';
var y=window.scrollY,open={};P.forEach(function(p){p[0].querySelectorAll('details.fold').forEach(function(d){open[d.getAttribute('data-fold')||d.id]=d.open})});
P.forEach(function(p){var x=document.importNode(p[1],true);x.querySelectorAll('details.fold').forEach(function(d){var k=d.getAttribute('data-fold')||d.id;if(k in open&&d.open!==open[k])d.open=open[k]});p[0].parentNode.replaceChild(x,p[0])});
H=m.content;M.content=H;if(window.scrollY!==y)window.scrollTo(0,y);document.dispatchEvent(new Event('stackshot:swapped'));return 'done'}
function check(){if(inflight)return inflight;
inflight=fetch(location.pathname+location.search,{cache:'no-store',credentials:'same-origin',headers:sent?{'Accept':'text/html','X-Stackshot-Fresh':'1'}:{'Accept':'text/html'}})
.then(function(r){if(r.status===401){out=true;throw 0}if(!r.ok||r.redirected)throw 0;return r.text()})
.then(function(t){down=false;var k;try{k=apply(t)}catch(e){k='fail'}
if(k==='fail'){if(ss(KF)!==H&&!busy()&&!(history.state&&history.state.brief)){ss(KF,H);reload()}else newer=true}else if(k==='busy')newer=true;else{newer=false;ss(KF,null)}})
.then(function(){inflight=null},function(e){inflight=null;throw e});return inflight}
function poll(){if(out)return;if(document.hidden){clearTimeout(timer);timer=setTimeout(poll,60000);return}var t=Date.now();if(t-last<2000)return;last=t;clearTimeout(timer);
document.dispatchEvent(new Event('stackshot:poll'));
check().catch(function(){if(!out)down=true}).then(function(){draw();if(!out)timer=setTimeout(poll,down?15000:60000)})}
window.addEventListener('focus',poll);window.addEventListener('online',poll);
window.addEventListener('offline',function(){down=true;draw()});
document.addEventListener('visibilitychange',function(){if(!document.hidden)poll()});
window.addEventListener('pageshow',function(e){if(e.persisted){last=0;poll()}});
document.addEventListener('submit',function(e){if(e.target.matches&&e.target.matches('form.hanswer,form.ianswer'))sent=true},true);
timer=setTimeout(poll,60000)})();"""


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
