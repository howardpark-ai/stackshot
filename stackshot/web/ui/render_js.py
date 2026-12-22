"""The page scripts and head blocks of ui/render.py: the inline JavaScript (the _..._JS constants: the fold, theme, panel, answer-box and live-update scripts) and the
head constants (_THEME_HEAD, _SST_HEAD, _APP_HEAD, _FOLD_HEAD), with the three values they are built from (_PANEL_DOCK_PX, _AUDIT_GROUPS, _AUDIT_NOTES).
render.py imports every name below back, so `render._LIVE_JS` and the rest keep working. This module never imports render.py."""
import json
from stackshot.web.ui import PREFIX
from stackshot.web.ui.send_js import SEND_JS   # names the surface of every send and reports a failed one; it rides in front of _CARDS_JS, which every page with an answer form carries
from stackshot.web.ui import colortool as _ct   # the shared color tool's settings and script blocks (ui/colortool.py, shared/colortool.js)
from stackshot.web import i18n as _i18n   # the string table: a page's words in the person's language, the English ones when it has none (i18n.py)
from stackshot.web import uiprefs as _up   # the signed-in person's panel order (uiprefs.py): the default order, normalized
from stackshot.model import last_activity as _lastact   # the item's last-activity record: the bands and the clock skew the pill script reads
from stackshot.web.render import icon_href   # the icon's versioned address (render.py, the shared one)

# The theme switch: system → light → dark, one icon button, remembered per browser in
# localStorage; the board and the routing pages share the origin, so one choice covers both. _THEME_HEAD runs before the
# first paint so a re-rendered page never flashes the wrong theme; storage that throws (a private window) means "system".
_THEME_KEY = "stackshot-theme"
_THEME_HEAD = ("<script>(function(){var p='system';try{p=localStorage.getItem('" + _THEME_KEY + "')||p}catch(e){}"
               "if(p!=='light'&&p!=='dark')p='system';var r=document.documentElement;r.setAttribute('data-pref',p);"
               "if(p!=='system')r.setAttribute('data-theme',p)})();</script>")
# The page scripts' words: SST(key, {field: value}) answers from window.SSI (the person's language, put in the head by apply_lang) else window.SSD (these English ones, from the string table's js.* and age.* keys), so the English page
# says exactly what the table says and a script never carries a copy of a word. A key in neither is returned as it is.
_SST_HEAD = ("<script>window.SSD=" + json.dumps(_i18n.js_table("en")).replace("</", "<\\/") + ";window.SSI=window.SSI||{};"
             "window.SST=function(k,f){var s=window.SSI[k];if(s==null)s=window.SSD[k];if(s==null)s=k;"
             "return f?s.replace(/\\{(\\w+)\\}/g,function(m,x){return f[x]==null?m:f[x]}):s}</script>")
# How long ago, in script: the same forms as i18n.fmt_age ("just now", "12m ago", "3h ago" to 48 h, "5d ago"; q: the ">21h ago" mark of a silence's start), from the table's age.* keys.
_AGE_FN = ("function fa(s,q){var m=Math.floor(Math.max(s,0)/60),k=m<60?'age.min':m<2880?'age.hour':'age.day',n=m<60?m:m<2880?Math.floor(m/60):Math.floor(m/1440);"
           "return q?'>'+SST(k,{n:n}):s<60?SST('age.now'):SST(k,{n:n})}"
           "function fl(l,s){var m=Math.floor(Math.max(s,0)/60);return SST(l,{age:m<1?SST('age.span_now'):SST(m<60?'age.dur_min':m<2880?'age.dur_hour':'age.dur_day',{n:m<60?m:m<2880?Math.floor(m/60):Math.floor(m/1440)})})}")      # an age that says what it counts (i18n.fmt_label)
# The ages kept current in script: every [data-ts] (epoch seconds) is redrawn every 30 s, and the "rendered" line of the home page goes grey when its stamp is older than its limit. The home page and the all-boards page run it the same.
_TICK_JS = ("function dur(s){var m=Math.floor(Math.max(s,0)/60);return m<60?m+'m':m<2880?Math.floor(m/60)+'h':Math.floor(m/1440)+'d'}" + _AGE_FN +
            "\nfunction tick(){var n=Date.now()/1000;document.querySelectorAll('[data-ts]').forEach(function(e){var s=n-(+e.getAttribute('data-ts'));var l=e.getAttribute('data-l');e.textContent=l?fl(l,s):fa(s,e.hasAttribute('data-q'))});\n\n"
            "var g=document.getElementById('rendered'),gs=g&&g.querySelector('[data-ts]');if(gs)g.classList.toggle('old',n-(+gs.getAttribute('data-ts'))>+g.getAttribute('data-stale'))}\n"
            "tick();setInterval(tick,30000);")
_LACT_JS = ("function lact(){var n=Date.now()/1000;document.querySelectorAll('[data-at]').forEach(function(e){var s=n-(+e.getAttribute('data-at'));if(s<-%d)return;s=Math.max(s,0);var m=Math.floor(s/60),"
            "b=s>%d?'bad':s>=%d?'warn':'ok';e.setAttribute('data-b',b);"
            "e.textContent=e.classList.contains('ir-pill')?e.getAttribute('data-w-'+b):"
            "(function(a){var l=e.getAttribute('data-l');return l?SST(l,{age:a}):a})(m<1?SST('age.span_now'):m<60?SST('age.span_min',{m:m}):m<1440?SST('age.span_hour',{h:Math.floor(m/60),m:m%%60}):SST('age.span_day',{d:Math.floor(m/1440),h:Math.floor(m%%1440/60)}))})}"
            "lact();setInterval(lact,30000);document.addEventListener('stackshot:swapped',lact);") % (int(_lastact.SKEW_S), _lastact.BAND_BAD_S, _lastact.BAND_WARN_S)
_APP_HEAD = _SST_HEAD + ('<link rel="manifest" href="/manifest.webmanifest" crossorigin="use-credentials">'
             f'<link rel="apple-touch-icon" href="{icon_href("apple-touch-icon.png")}">'          # 180 px, opaque (auth/signin.py _APP_ICONS)
             '<meta name="theme-color" content="#fafaf8" media="(prefers-color-scheme: light)">'   # the app's title bar: each theme's --bg
             '<meta name="theme-color" content="#161617" media="(prefers-color-scheme: dark)">'
             "<script>(function(){var m=window.matchMedia?matchMedia('(display-mode: standalone)'):null;"
             "function app(){return !!((m&&m.matches)||window.navigator.standalone===true)}"
             "document.addEventListener('click',function(ev){if(ev.defaultPrevented||ev.button!==0||ev.metaKey||ev.ctrlKey||ev.shiftKey||ev.altKey||!app())return;"
             "var a=ev.target&&ev.target.closest?ev.target.closest('a[href]'):null;if(!a||String(a.target).toLowerCase()!=='_blank'||a.hasAttribute('download'))return;"
             "var u;try{u=new URL(a.href,location.href)}catch(e){return}if(u.origin!==location.origin)return;"
             "if(window.ssBrief&&ssBrief.takes(a))return;"      # a title the home page opens in its panel (ui/brief_assets.py): left to its script, which comes after this one
             "ev.preventDefault();location.assign(u.href)});"
             # the search box's form opens its results in a new tab; an app window has none, so a same-origin GET form with target=_blank goes to the window itself, as its link does
             "document.addEventListener('submit',function(ev){var f=ev.target;if(ev.defaultPrevented||!app()||!f||!f.getAttribute||String(f.getAttribute('target')).toLowerCase()!=='_blank'||String(f.getAttribute('method')).toLowerCase()!=='get')return;"
             "var u;try{u=new URL(f.getAttribute('action')||location.href,location.href)}catch(e){return}if(u.origin!==location.origin)return;"
             "u.search=new URLSearchParams(new FormData(f)).toString();ev.preventDefault();location.assign(u.href)})})();</script>")
_APP_HEAD += _ct.HEAD   # the color tool's library (once per page) and the script that applies the stored look, in the head of every page after the theme script, before the page's own style
_RELOAD_JS = ("<script>document.addEventListener('click',function(e){var b=e.target&&e.target.closest?e.target.closest('#reload'):null;"
              "if(b)location.reload()})</script>")
_TOTOP_JS = ("<script>(function(){var b=document.getElementById('totop');if(!b)return;"
             "b.addEventListener('click',function(e){e.preventDefault();window.scrollTo(0,0);history.replaceState(history.state,'',' ')})})();</script>")
# Every fold on every page of the board keeps its open state per browser (localStorage, key `stackshot.fold.<data-fold>`), whichever page it is on: the home page's
# sections (Your move, On agent, Queued for release, Waiting) and the project groups inside them, the item and project pages' sections, the Closed and Projects pages' groups, and the side
# panel's sections (Machines, Runners, Anchor hub, Audit, Projects). A panel section's data-fold is its section id, the same on every page that draws the panel, so one choice holds on all of them.
# The toggle listener is delegated (toggle does not bubble: capture on the document), so a section the in-place update swaps in (_LIVE_JS) keeps recording without a
# re-bind (the same-hash click on a count card is delegated on the document too); the swap itself carries each fold's live open state over to its new node, and a fold the old block did not have gets its stored state through window.stackshotFold (the
# one apply function, defined here). The swap's carry-over must not write: it marks every fold it brings in (`_fs`, the open state the node now has: a node that arrives open fires a toggle in the browser even when the swap changed nothing) and the listener skips the toggle that carries the mark, so a stale tab's live refresh never overwrites a choice another tab stored since. Two kinds (the scope groups inside a section collapsible like the sections): a section fold renders closed and opens on a stored '1'; a scope group
# fold renders open and closes on a stored '0'; a fold never touched has nothing stored and keeps what the page renders. A hash to a line opens every fold around it (its group and its
# section); to a section, the section: the hash stays in the address, and the open is recorded like any other toggle (the listener writes on a programmatic open too).
# The script runs after the panel's markup (panel_tail and the home page put it at the end of the body), so its first pass reaches the panel's folds as well.
_FOLD_GO = r"""function go(h,scroll){if(!h)return;var id=decodeURIComponent(h.replace(/^#/,''));var el=document.getElementById(id);if(!el)return;
if(el.matches&&el.matches('section')){var s=el.querySelector('details.fold');if(s&&!s.open)s.open=true}
else for(var d=el.closest&&el.closest('details.fold');d;d=d.parentElement&&d.parentElement.closest('details.fold'))if(!d.open)d.open=true;if(scroll)el.scrollIntoView()}
"""
_FOLD_JS = (r"""(function(){var K='stackshot.fold.';
function get(k){try{return localStorage.getItem(K+k)}catch(e){return null}}function put(k,v){try{localStorage.setItem(K+k,v)}catch(e){}}
function ap(d){var v=get(d.getAttribute('data-fold'));if(d.open){if(v==='0')d.open=false}else if(v==='1')d.open=true}
window.stackshotFold=ap;[].forEach.call(document.querySelectorAll('details.fold'),ap);
""" + _FOLD_GO + r"""document.addEventListener('toggle',function(e){var d=e.target;if(d&&d.matches&&d.matches('details.fold')&&d.isConnected){var m=d._fs;d._fs=null;if(m===d.open)return;put(d.getAttribute('data-fold'),d.open?'1':'0')}},true);
go(location.hash,false);window.addEventListener('load',function(){if(location.hash)go(location.hash,true)});
window.addEventListener('hashchange',function(){go(location.hash,true)});
document.addEventListener('click',function(e){var a=e.target&&e.target.closest?e.target.closest('a.hcard[href^="#"]'):null;if(a){var h=a.getAttribute('href');if(h===location.hash)go(h,true)}});})();""")
# First paint (a fold whose stored state differs from what the page renders, a section drawn open and stored '0', would paint open and snap shut):
# _FOLD_JS runs at the end of the body, so a fold whose stored state differs from its rendered default painted in the default state
# and snapped a moment later. _FOLD_HEAD sits in the head, next to _THEME_HEAD, on every page that has folds (all of them draw the side panel),
# and watches the parser: a MutationObserver on the document element sees each details.fold as it is inserted (and any inside an
# added subtree) and applies the stored state exactly as _FOLD_JS does, in a microtask, before the browser renders. It stops at
# DOMContentLoaded (after one last pass over the pending records). _FOLD_JS keeps its own pass as a backstop, for a browser without
# MutationObserver. Storage that throws (a private window) leaves the rendered default.
_FOLD_HEAD = ("<script>(function(){if(!window.MutationObserver)return;"
              "function ap(d){var v=null;try{v=localStorage.getItem('stackshot.fold.'+d.getAttribute('data-fold'))}catch(e){}"
              "if(d.open){if(v==='0')d.open=false}else if(v==='1')d.open=true}"
              "function sc(n){if(n.nodeType!==1)return;if(n.matches('details.fold'))ap(n);[].forEach.call(n.querySelectorAll('details.fold'),ap)}"
              "function run(rs){rs.forEach(function(r){[].forEach.call(r.addedNodes,sc)})}"
              "var o=new MutationObserver(run);o.observe(document.documentElement,{childList:true,subtree:true});"
              "document.addEventListener('DOMContentLoaded',function(){run(o.takeRecords());o.disconnect()})})();</script>")
# The header's height: the sticky header (a phone's is not sticky) is as tall as `--hdr` says, which the rows' and sections' scroll margin and a notice that sticks under it read. One copy for home (which swaps its blocks: the
# swap event) and for every other page (panel_tail).
_HDR_JS = ("(function(){var h=document.querySelector('header.top');if(!h)return;function hdr(){document.documentElement.style.setProperty('--hdr',(getComputedStyle(h).position==='sticky'?h.offsetHeight:0)+'px')}"
           "hdr();var hr=0;window.addEventListener('resize',function(){if(hr)return;hr=requestAnimationFrame(function(){hr=0;hdr()})});document.addEventListener('stackshot:swapped',hdr)})();")
# The age on a page that is not home (home's tick does the same for the whole page): the stamp's text redrawn every 30 s from its data-ts and the old class set past data-stale. A page without the line does nothing.
_STAMP_JS = ("<script>(function(){var g=document.getElementById('rendered'),s=g&&g.querySelector('[data-ts]');if(!s)return;"
             + _AGE_FN +
             "function tick(){var d=Date.now()/1000-(+s.getAttribute('data-ts'));s.textContent=fa(d);g.classList.toggle('old',d>+g.getAttribute('data-stale'))}"
             "tick();setInterval(tick,30000)})();</script>")
_AUDIT_GROUPS = {v: k[len("panel.audit.group."):] for k, v in _i18n.EN.items() if k.startswith("panel.audit.group.")}     # an audit group's English name -> its key (audit_overview.GROUPS names, the audit card)
_AUDIT_NOTES = {v: k[len("panel.audit.note."):] for k, v in _i18n.EN.items() if k.startswith("panel.audit.note.")}        # the card's note line, English -> key (audit_overview.NOTE_*)
# The copy button on a command block: the clipboard API on the https board, a hidden textarea where it is missing
_COPY_JS = ("<script>document.addEventListener('click',function(ev){var b=ev.target.closest&&ev.target.closest('button.copy');if(!b)return;"
            "var p=b.closest('.draft')||b.parentNode,t=p.querySelector('code').textContent;function ok(){b.textContent=SST('js.copied');setTimeout(function(){b.textContent=SST('js.copy')},1500)}"
            "function fb(){var a=document.createElement('textarea');a.value=t;a.setAttribute('readonly','');a.style.position='fixed';a.style.opacity='0';"
            "document.body.appendChild(a);a.select();var d=false;try{d=document.execCommand('copy')}catch(e){}a.remove();"
            "if(d)ok();else{var c=p.querySelector('code'),g=document.createRange(),n=window.getSelection();g.selectNodeContents(c);n.removeAllRanges();n.addRange(g)}}"      # no copy at all: the text is selected, for the person's own copy
            "if(navigator.clipboard&&window.isSecureContext)navigator.clipboard.writeText(t).then(ok,fb);else fb()});</script>")
_SAID_JS = ("<script>(function(){function o(){var h=location.hash;if(!h||h.indexOf('#said-')!==0)return;var d=document.getElementById(h.slice(1));"
            "if(d&&d.tagName==='DETAILS'){d.open=true;d.scrollIntoView()}}o();addEventListener('hashchange',o)})()</script>")   # the issue's trailer link opens its entry
_THEME_JS = ("<script>(function(){var r=document.documentElement,o=['system','light','dark'];"
             "function show(p){if(o.indexOf(p)<0)p='system';r.setAttribute('data-pref',p);if(p==='system')r.removeAttribute('data-theme');"
             "else r.setAttribute('data-theme',p)}"
             "window.addEventListener('storage',function(e){if(e.key==='" + _THEME_KEY + "')show(e.newValue||'system')})})();</script>")   # no theme button on the board: the choice is made in the sala app's account popup and arrives here through localStorage (same origin)
_PANEL_DOCK_PX = 800   # the one width at which the panel docks (was 960): the CSS media query below and _PANEL_JS's matchMedia both take it from here, so they cannot drift apart. A zoomed desktop window is narrower in CSS px, so 960 was too high; at 800 the pinned main column is 480 px (800 - 2*16 padding - 288 room for the panel), measured usable by tests/phone_width_check.py.
_PANEL_JS = r"""(function(){var P=document.getElementById('panel'),B=document.getElementById('panel-open'),E=document.getElementById('panel-edge'),S=document.getElementById('panel-scrim'),X=document.getElementById('panel-close');
if(!P||!B)return;
var M=window.matchMedia('(max-width: __NARROW__px)'),b=document.body,D=b.classList.contains('panel-pin'),s={peek:false,pin:D&&!M.matches,open:false,t:0},LV=250;
function narrow(){return M.matches}
var KN=null,KB=false;
function keep(v){KN=v;if(!KB)kflush()}
function kflush(){var v=KN;KN=null;if(v===null||!window.fetch)return;KB=true;
fetch('@ROOT@/prefs/panel-open',{method:'POST',keepalive:true,credentials:'same-origin',cache:'no-store',headers:{'Content-Type':'application/json','Accept':'application/json'},body:JSON.stringify({open:v})})
.then(null,function(){}).then(function(){KB=false;kflush()})}
function apply(){b.classList.toggle('panel-peek',s.peek);b.classList.toggle('panel-pin',s.pin);b.classList.toggle('panel-open',s.open);
var held=s.pin||s.open,on=held||s.peek;
B.setAttribute('aria-expanded',String(on));B.title=SST(held?'panel.hide':s.peek?'panel.pin':'panel.show')}
function peek(){clearTimeout(s.t);if(narrow()||s.pin)return;s.peek=true;apply()}
function leave(){clearTimeout(s.t);if(!narrow()&&s.peek)s.t=setTimeout(settle,LV)}
function settle(){if([E,P,B].some(function(e){return e&&e.matches(':hover')})||document.querySelector('.ct-pop:not([hidden])')){s.t=setTimeout(settle,LV);return}s.peek=false;apply()}
[E,P,B].forEach(function(e){if(!e)return;e.addEventListener('mouseenter',peek);e.addEventListener('mouseleave',leave)});
function shut(){var was=s.open;s.open=false;apply();if(was)B.focus({preventScroll:true})}
B.addEventListener('click',function(){clearTimeout(s.t);
if(narrow()){if(s.open)shut();else{s.open=true;apply();if(X)X.focus({preventScroll:true})}return}
s.pin=!s.pin;s.peek=false;D=s.pin;apply();keep(s.pin)});
if(X)X.addEventListener('click',shut);if(S)S.addEventListener('click',shut);
document.addEventListener('keydown',function(e){if(e.key!=='Escape')return;if(s.open)shut();else if(s.peek){clearTimeout(s.t);s.peek=false;apply()}});
function inside(h){var id;try{id=decodeURIComponent(String(h||'').replace(/^#/,''))}catch(e){return false}var el=id&&document.getElementById(id);return !!el&&P.contains(el)}
function reveal(){if(!inside(location.hash))return;if(narrow()){if(!s.open){s.open=true;apply()}}else if(!s.pin){s.pin=true;s.peek=false;apply()}}
P.addEventListener('click',function(e){var a=e.target.closest&&e.target.closest('a[href]');if(!a||!narrow()||!s.open||a.origin!==location.origin||a.target)return;var h=a.getAttribute('href');
if(h.charAt(0)==='#'?!inside(h):(a.pathname===location.pathname&&a.hash&&!inside(a.hash)))shut()});
M.addEventListener('change',function(){clearTimeout(s.t);s.peek=s.open=false;s.pin=!M.matches&&D;apply()});
apply();reveal();window.addEventListener('hashchange',reveal)})();""".replace("__NARROW__", f"{_PANEL_DOCK_PX - 0.02:g}").replace("@ROOT@", PREFIX)   # max-width 799.98px: exactly the complement of min-width:800px, so a fractional width (zoom) is never in neither
# The panel order's script (see the comment above _PANEL_LABELS). All its listeners sit on #panel, which the in-place update never swaps, so the grips of swapped
# sections work without re-binding. A move is made in the page at once and saved with one POST (the next one waits for the one in flight, so the last move wins); a
# refused or failed save leaves the move in the page and says so in the live region. The page's own order is read from the DOM, never from a copy.
_PORDER_JS = r"""(function(){var P=document.getElementById('panel'),L=document.getElementById('panel-live'),M=document.getElementById('panel-menu');
if(!P||!M||!window.fetch)return;
var DEF=__DEF__,URL='@ROOT@/prefs/panel-order',drag=null,cur=null,line=null,lastDrag=0,busy=false,next=null;
function secs(){return [].slice.call(P.children).filter(function(e){return e.tagName==='SECTION'&&DEF.indexOf(e.id)>=0})}
function order(){return secs().map(function(e){return e.id})}
function grip(id){return P.querySelector('.pgrip[data-sec="'+id+'"]')}
function label(id){var g=grip(id);return g?g.getAttribute('data-label'):id}
function say(t){if(!L)return;L.textContent='';setTimeout(function(){L.textContent=t},40)}
function place(id,to){var l=secs(),el=document.getElementById(id),i=l.indexOf(el);if(i<0)return false;l.splice(i,1);to=Math.max(0,Math.min(l.length,to));if(to===i)return false;
if(to<l.length)P.insertBefore(el,l[to]);else{var z=l[l.length-1];P.insertBefore(el,z?z.nextSibling:M)}return true}
function save(b){next=b;if(!busy)flush()}
function flush(){var b=next;next=null;if(!b)return;busy=true;
fetch(URL,{method:'POST',credentials:'same-origin',cache:'no-store',headers:{'Content-Type':'application/json','Accept':'application/json'},body:JSON.stringify(b)})
.then(function(r){if(!r.ok)throw r.status;return r.json()})
.then(null,function(e){say(SST(e===403||e===401?'panel.order_signin':'panel.order_failed'))})
.then(function(){busy=false;flush()})}
function moved(id,refocus){var o=order();say(SST('panel.moved',{label:label(id),pos:o.indexOf(id)+1,n:o.length}));save({order:o});
if(refocus){var g=grip(id);if(g)g.focus()}}
function act(id,a){var o=order(),i=o.indexOf(id),n=o.length;if(i<0)return;var to=a==='up'?i-1:a==='down'?i+1:a==='top'?0:n-1;if(to<0||to>=n)return;if(place(id,to))moved(id,true)}
function closeMenu(back){if(M.hidden)return;M.hidden=true;if(cur){cur.setAttribute('aria-expanded','false');if(back)cur.focus()}cur=null}
function items(){return [].slice.call(M.querySelectorAll('.pmi')).filter(function(b){return !b.disabled})}
function openMenu(g){var id=g.getAttribute('data-sec'),o=order(),i=o.indexOf(id),n=o.length;
[].forEach.call(M.querySelectorAll('.pmi'),function(b){var a=b.getAttribute('data-act');b.disabled=(a==='up'||a==='top')?i<=0:i>=n-1});
M.setAttribute('data-for',id);M.setAttribute('aria-label',SST('panel.move_for',{label:label(id)}));M.hidden=false;g.setAttribute('aria-expanded','true');cur=g;
var pr=P.getBoundingClientRect(),gr=g.getBoundingClientRect(),h=M.offsetHeight,top=gr.bottom-pr.top+P.scrollTop+4;
if(gr.bottom+4+h>pr.bottom&&gr.top-4-h>pr.top)top=gr.top-pr.top+P.scrollTop-h-4;
M.style.top=Math.max(0,top)+'px';var f=items()[0];if(f)f.focus()}
P.addEventListener('click',function(e){var g=e.target.closest&&e.target.closest('.pgrip');
if(g){e.preventDefault();e.stopPropagation();if(Date.now()-lastDrag<400)return;if(cur===g)closeMenu(true);else openMenu(g);return}
var b=e.target.closest&&e.target.closest('.pmi');
if(b&&!b.disabled){var id=M.getAttribute('data-for'),a=b.getAttribute('data-act');closeMenu(false);act(id,a);return}});
M.addEventListener('keydown',function(e){var k=e.key,l=items(),i=l.indexOf(document.activeElement);
if(k==='Escape'){e.preventDefault();e.stopPropagation();closeMenu(true)}
else if(k==='ArrowDown'){e.preventDefault();if(l.length)l[(i+1)%l.length].focus()}
else if(k==='ArrowUp'){e.preventDefault();if(l.length)l[(i<=0?l.length:i)-1].focus()}
else if(k==='Home'){e.preventDefault();if(l[0])l[0].focus()}
else if(k==='End'){e.preventDefault();if(l.length)l[l.length-1].focus()}
else if(k==='Tab')closeMenu(true)});
document.addEventListener('pointerdown',function(e){if(!M.hidden&&!(e.target.closest&&(e.target.closest('#panel-menu')||e.target.closest('.pgrip'))))closeMenu(false)});
function dropAt(y){var l=secs();for(var k=0;k<l.length;k++){var r=l[k].getBoundingClientRect();if(y<r.top+r.height/2)return k}return l.length}
function mark(){if(!drag)return;var l=secs(),k=drag.to=dropAt(drag.cy),pr=P.getBoundingClientRect(),y;
if(!l.length)return;if(k<l.length)y=l[k].getBoundingClientRect().top;else y=l[l.length-1].getBoundingClientRect().bottom;
line.style.top=(y-pr.top+P.scrollTop)+'px'}
function stop(apply){if(!drag)return;var d=drag;drag=null;P.removeAttribute('data-pbusy');clearInterval(d.t);try{d.g.releasePointerCapture(d.pid)}catch(x){}
document.body.classList.remove('pdrag');var s=document.getElementById(d.id);if(s)s.classList.remove('pdragging');if(line){line.remove();line=null}
if(d.on){lastDrag=Date.now();if(apply){var i=order().indexOf(d.id),to=d.to>i?d.to-1:d.to;if(d.to>=0&&place(d.id,to))moved(d.id,false)}}}
P.addEventListener('pointerdown',function(e){var g=e.target.closest&&e.target.closest('.pgrip');if(!g||(e.pointerType==='mouse'&&e.button!==0)||!e.isPrimary)return;
drag={g:g,id:g.getAttribute('data-sec'),x:e.clientX,y:e.clientY,cy:e.clientY,on:false,pid:e.pointerId,to:-1,t:0,dir:0};P.setAttribute('data-pbusy','');try{g.setPointerCapture(e.pointerId)}catch(x){}});
P.addEventListener('pointermove',function(e){if(!drag||e.pointerId!==drag.pid)return;drag.cy=e.clientY;
if(!drag.on){if(Math.abs(e.clientX-drag.x)+Math.abs(e.clientY-drag.y)<5)return;drag.on=true;closeMenu(false);document.body.classList.add('pdrag');
var s=document.getElementById(drag.id);if(s)s.classList.add('pdragging');line=document.createElement('div');line.id='panel-drop';line.setAttribute('aria-hidden','true');P.appendChild(line);
drag.t=setInterval(function(){if(drag&&drag.dir){P.scrollTop+=drag.dir*10;mark()}},16)}
e.preventDefault();var pr=P.getBoundingClientRect();drag.dir=e.clientY<pr.top+36?-1:e.clientY>pr.bottom-36?1:0;mark()});
P.addEventListener('pointerup',function(e){if(drag&&e.pointerId===drag.pid)stop(true)});
P.addEventListener('pointercancel',function(e){if(drag&&e.pointerId===drag.pid)stop(false)});
document.addEventListener('keydown',function(e){if(e.key==='Escape'&&drag){e.preventDefault();e.stopPropagation();stop(false)}},true)})();""".replace("__DEF__", json.dumps(list(_up.PANEL_SECTIONS))).replace("@ROOT@", PREFIX)
# Back after an answer (Back after answering an item should go to where he came from,
# usually the board, not to the item page as the browser's back-forward cache holds it). The answer form submits by script: the POST is a fetch that follows the server's 303 to the item's
# page (?sent=<code>), and the page then location.replace()s itself with that address, so the answer replaces the pre-answer
# entry in history instead of stacking one; Back goes to the page before it. The pressed button's name and value (choice, or
# act) go with the form's fields, url-encoded as the plain form sends them. While the request runs every button of the form
# is disabled; a refusal or no answer shows inline under the buttons with the server's own words, the form left as it was.
# Without script, or a browser without SubmitEvent.submitter, the form is the plain POST and 303 it always was.
# This one script serves every send form of a decision or memo (the item page's form.ianswer and the home rows' form.hanswer, the step forms' note arrow and Done chip included), by one delegated listener, so the home
# page's in-place swap needs no re-binding. The moment Send is pressed: the form is aria-busy (a second press does nothing), its buttons are off, the pressed one is aria-busy (a fill and a cursor, never a ring or a new label, so its width holds)
# and keeps its label, and the card around the form (the home row, else the form) carries data-sending, which dims it. The .aerr line says Sending until the reply. The POST asks for JSON ({sent}, and for a home row {to}, the page the redirect would open);
# on success the page opens there, on any failure the card, the label and the typed text come back as they were and the .aerr line says why.
# No reply at all (no network, 29 s, a 5xx, a reply cut off) may follow a recorded answer: the line says that it may or may not have been recorded, never that nothing was sent (a second send is safe: web/send_once.py).
# The 29 s give-up releases the form but keeps the request open: a save that comes back later is shown as saved, unless a newer send of the item, from a row or the panel, is under way or done. With the pick, the text or the files changed since,
# the page stays where it is and the .aerr line says Sent.
# A late refusal (a code that recorded nothing: stale, closed, toolong, nostep, …) changes nothing here: the may-or-may-not line and the brief's send-under-way marker stay. The codes listed are the "ok" ones of ui/render_parts.py (checked by tests/home_scenario.py).
_ANSWER_JS = r"""<script>(function(){if(!window.fetch||!window.URLSearchParams)return;
function pageScope(k){var q=new URLSearchParams(location.search),v=(q.has('sent')&&!/^\/projects\//.test(location.pathname)?q.getAll('scope'):q.getAll('board')).join(',');return /^[a-z0-9,-]+$/.test(v)?k+v:''}
function btns(F,on){[].forEach.call(F.querySelectorAll('button'),function(b){b.disabled=!on})}
function held(F){var p=F.querySelector('input[name=choice]:checked'),t=F.querySelector('textarea');return JSON.stringify([p?p.value:'',t?t.value:'',F._ids?F._ids():''])}
var N=window.ssSends||(window.ssSends={});      // sends per form address, the panel's counted too (ui/brief_assets.py post): a late reply counts only while its own send is the newest
document.addEventListener('submit',function(ev){var F=ev.target,s=ev.submitter;if(!F||!F.matches||!F.matches('form.ianswer,form.hanswer')||ev.defaultPrevented||s===undefined)return;ev.preventDefault();if(F.hasAttribute('aria-busy'))return;
var E=F.querySelector('.aerr'),S=s,L=s?s.innerHTML:'',C=F.closest('[id^="task-"]')||F,d=new FormData(F);if(s&&s.name)d.append(s.name,s.value);if(F._ids){var fi=F._ids();if(fi)d.append('files',fi)}
btns(F,false);F.setAttribute('aria-busy','true');C.setAttribute('data-sending','');if(s){s.setAttribute('aria-busy','true')}if(E){E.textContent=SST('js.send.sending');E.hidden=false}      // the button keeps its label and width: the words are on the message line
function replied(ok,lost){try{var t=F;if(t.isConnected===false)t=[].filter.call(document.querySelectorAll('form.hanswer'),function(x){return x.getAttribute('action')===F.getAttribute('action')})[0]||t;t.dispatchEvent(new CustomEvent('stackshot:replied',{bubbles:true,detail:{ok:!!ok,lost:!!lost}}))}catch(e){}}      // this send is over, answered or not: the brief's script releases the row, and drops its stored marker when a reply came (ui/brief_assets.py); a row drawn again while it was under way hears it on its new form
function fail(t,lost){replied(0,lost);btns(F,true);F.removeAttribute('aria-busy');C.removeAttribute('data-sending');F._sent=0;if(S){S.removeAttribute('aria-busy');S.innerHTML=L}if(E){E.textContent=lost?SST('js.brief.unsure'):SST('js.answer.nothing_sent',{why:t});E.hidden=false}if(window.ssCards)ssCards.sync(F)}
var A=F.getAttribute('action'),n=N[A]=(N[A]||0)+1,H=held(F),late=false,tm=setTimeout(function(){late=true;fail('',1)},29000);function got(){clearTimeout(tm)}      // a second before the brief's own limit (ui/brief_assets.py LIMIT), so one of the two speaks
fetch(F.action,{method:'POST',body:new URLSearchParams(d),credentials:'same-origin',headers:{'Accept':'application/json'}}).then(function(r){
return r.text().then(function(t){got();var j=null;try{j=JSON.parse(t)}catch(e){}
var ok=r.ok&&j&&typeof j.sent==='string';
if(late){if(!ok||!/^(decision|comment|done|donenote|stepreply|stalenote|closednote|partdone)$/.test(j.sent)||N[A]!==n)return;if(held(F)!==H){replied(1);if(E){E.textContent=SST('js.brief.sent');E.hidden=false}return}}
if(ok){if(E)E.hidden=true;if(F.matches('form.hanswer')&&window.ssBrief&&ssBrief.row){if(F._att)F._att.clear();replied(1);F.removeAttribute('aria-busy');C.removeAttribute('data-sending');if(S){S.removeAttribute('aria-busy');S.innerHTML=L}if(ssBrief.row(F,j.sent))return}      // a row of a page that has the brief's script is marked sent where it stands: the address, the scroll and the open panel stay as they are
var bb=F.getAttribute('data-board'),m2=/\/items\/([^\/]+)\/answer$/.exec(F.getAttribute('action')||''),to=bb&&m2?location.pathname+'?sent='+encodeURIComponent(j.sent)+'&item='+encodeURIComponent(m2[1])+'&board='+encodeURIComponent(bb)+pageScope('&scope='):typeof j.to==='string'?j.to:F.getAttribute('action').replace(/\/answer$/,'')+'?sent='+encodeURIComponent(j.sent);if(/^\/(?!\/)/.test(to)){replied(1);location.replace(to);return}}
if(r.status>=500)return fail('',1);
t=String(t||'').replace(/\s+/g,' ').trim();if(!r.ok&&t&&t.length<400&&!/^</.test(t))return fail(t);
fail(SST('js.answer.bad_reply',{what:r.ok?SST('js.answer.unexpected_page'):r.status}))})
}).catch(function(){got();if(!late)fail('',1)})})})();</script>"""
_CARDS_JS = SEND_JS + r"""<script>(function(){
function pick(f){return f.querySelector('input[name=choice]:checked')}
function step(f){var t=f.querySelector('textarea'),ok=(!!t&&t.value.trim()!=='')||f._nf>0;[].forEach.call(f.querySelectorAll('button[data-needs-text]:not([data-spent])'),function(b){b.disabled=!ok||!!f._up;if(b.hasAttribute('data-hint')){if(ok)b.removeAttribute('title');else b.title=b.getAttribute('data-hint')}});
if(f._att)[].forEach.call(f.querySelectorAll('button[name=act]:not([data-needs-text]):not([data-spent])'),function(b){b.disabled=!!f._up})}
function sync(f){if(!f||f.hasAttribute('aria-busy'))return;if(f.hasAttribute('data-step'))return step(f);var t=f.querySelector('textarea'),ok=!!pick(f)||(!!t&&t.value.trim()!=='')||f._nf>0;
[].forEach.call(f.querySelectorAll('button[name=act]'),function(b){b.disabled=!ok||!!f._up})}
function all(){[].forEach.call(document.querySelectorAll('form[data-cards],form[data-step]'),function(f){var p=pick(f);f._was=p?p.value:'';sync(f)})}
document.addEventListener('click',function(e){var i=e.target;if(!i||!i.matches||!i.matches('form[data-cards] input[name=choice]'))return;var f=i.form;
if(f._was===i.value){i.checked=false;f._was=''}else f._was=i.value;sync(f)},true);
document.addEventListener('input',function(e){var t=e.target;if(t&&t.matches&&t.matches('form[data-cards] textarea,form[data-step] textarea'))sync(t.form)});
document.addEventListener('stackshot:swapped',all);window.addEventListener('pageshow',all);window.ssCards={sync:sync,all:all};all()})();</script>"""
_ABOX_JS = r"""(function(){var NF=!(window.CSS&&CSS.supports&&CSS.supports('field-sizing','content'));
function ag(t){if(!NF||!t.getClientRects().length)return;if(!t.value){t.style.height='';t.style.overflowY='';return}
var y=window.scrollY,c=getComputedStyle(t),b=(parseFloat(c.borderTopWidth)||0)+(parseFloat(c.borderBottomWidth)||0),m=parseFloat(c.maxHeight)||1e5;
t.style.height='auto';var s=t.scrollHeight+b;t.style.height=Math.min(s,m)+'px';t.style.overflowY=s>m?'auto':'hidden';if(window.scrollY!==y)window.scrollTo(window.scrollX,y)}
function agAll(){[].forEach.call(document.querySelectorAll('.abox textarea'),ag)}
document.addEventListener('input',function(e){var t=e.target;if(t&&t.matches&&t.matches('.abox textarea'))ag(t)});
document.addEventListener('reset',function(){setTimeout(agAll,0)});var agR=0;window.addEventListener('resize',function(){if(agR)return;agR=requestAnimationFrame(function(){agR=0;agAll()})});
agAll();document.addEventListener('stackshot:swapped',agAll);document.addEventListener('stackshot:inserted',agAll);window.addEventListener('pageshow',agAll)})();"""
# The For you list's "seen": the form is a plain POST to /for-you/seen that works without script; with script the page
# sends it as a fetch and drops the row (or every row, for "mark all seen") without leaving the board, and the count with it. One listener on
# the document, because the in-place update swaps the section's markup. A fetch that fails falls back to the plain form.
# The answer forms on Your move rows. The board is one static page for every viewer, so a row's form carries no token and is drawn hidden; this script asks
# GET /answer-tokens for the tokens of the forms on the page (the item page's own token, one per item, for the signed-in viewer) and shows each form it gets one for. A viewer
# with no token (not signed in, a failed fetch, a script off) keeps the row's "Open to answer" link to the item page. The in-place update swaps the lists: the forms are drawn again
# and shown again from the tokens already fetched. The form is a plain POST to /items/<n>/answer, which answers with a 303 to the item page's own "sent" notice.
# The form's `back` is the page's own path with no row fragment (a fragment scrolled home to the item's new place): the script saves scrollY in sessionStorage as the form is sent and, on the page the 303 lands on (?sent= present, no hash, the saved entry the same path and under 15 s old, used once), scrolls to it again, adding the height the notice takes, and keeps the notice stuck below the header for 8 s so it is seen. The server still follows a fragment in `back` for any other form.
# The keys of every answer, comment and note box (the home rows, the item page, the panel). A desktop (a fine pointer with hover): Enter sends, Shift+Enter is a new line, Ctrl/Cmd+Enter sends too.
# A phone or tablet on its on-screen keyboard (`(pointer: coarse) and (hover: none)`, read at the key, so a dock is followed): Enter is a new line, and only the arrow or Ctrl/Cmd+Enter sends. "Send" presses the form's first
# button[name=act] (the box's arrow: on a step form its note, the Done chip follows it in the markup); a disabled button (a home row before its token arrives, a form already sending, a box with nothing to send) is left alone, and
# requestSubmit(button) goes through the same submit event a click does (the item page's fetch, the home page's token check). A key press that is part of an IME composition (an input method for Chinese, Japanese or Korean:
# isComposing, or keyCode 229 in Safari) neither sends nor breaks a line, and a held key (repeat) sends once. One delegated listener on the document, so the home page's in-place swap needs no re-binding.
# The box says nothing about its keys: no placeholder, no hover title (an instruction is a click-open "?" or left out; tests/composer_text_scenario.py holds the line).
_SENDKEY_JS = r"""<script>(function(){var TM=window.matchMedia?matchMedia('(pointer: coarse) and (hover: none)'):null,Q='form.ianswer textarea,form.hanswer textarea';
function touch(){return !!(TM&&TM.matches)}
document.addEventListener('keydown',function(e){if(e.key!=='Enter'||e.isComposing||e.keyCode===229)return;
var t=e.target;if(!t||!t.matches||!t.matches(Q))return;var f=t.form;if(!f)return;var mod=e.ctrlKey||e.metaKey;
if(!mod&&(e.shiftKey||e.altKey||touch()))return;
e.preventDefault();if(e.repeat)return;var b=f.querySelector('button[name=act]');if(!b)return;if(b.disabled){if(window.ssSend)ssSend.off(f,b);return}if(f.requestSubmit)f.requestSubmit(b);else b.click()})})();</script>"""
_HOME_JS = r"""(function(){var T={},SK='ss-home-scroll';
function pageScope(k){var q=new URLSearchParams(location.search),v=(q.has('sent')&&!/^\/projects\//.test(location.pathname)?q.getAll('scope'):q.getAll('board')).join(',');return /^[a-z0-9,-]+$/.test(v)?k+v:''}
function bs(f){var b=f.getAttribute('data-base');return b?[b,'answer-tokens'].join('/'):'@ROOT@/answer-tokens'}
function kf(f){return bs(f)+'|'+f.getAttribute('data-gid')}
function run(){var F=[].slice.call(document.querySelectorAll('form.hanswer[data-gid]'));if(!F.length)return;if(!window.fetch){F.forEach(function(f){f.hidden=true});return}
var need={};F.forEach(function(f){var b=bs(f),g=f.getAttribute('data-gid');if(!(kf(f) in T)){var a=need[b]=need[b]||[];if(a.indexOf(g)<0)a.push(g)}});
function show(){F.forEach(function(f){var t=T[kf(f)],i=f.querySelector('input[name=token]');if(t&&i){i.value=t;f.hidden=false;if(f._lost){f._lost.remove();f._lost=null}[].forEach.call(f.querySelectorAll('button[disabled]:not([data-spent])'),function(b){b.disabled=false});if(window.ssCards)ssCards.sync(f)}});if(window.ssAttach)ssAttach.all()}
function giveup(failed){F.forEach(function(f){var i=f.querySelector('input[name=token]');if(i&&i.value)return;f.hidden=true;if(!failed||!failed[bs(f)]||f._lost)return;      // the tokens could not be read: say why the row has no Send. A read that answered without this item says nothing: it is not this viewer's to answer
var p=f._lost=document.createElement('p');p.className='isent warn';p.setAttribute('role','alert');p.textContent=SST('js.send.no_token');f.parentNode.insertBefore(p,f.nextSibling);if(window.ssSend)ssSend.report(f,'no-token')})}
var bases=Object.keys(need),failed={};if(!bases.length){show();giveup();return}
Promise.all(bases.map(function(b){return fetch(b+'?ids='+encodeURIComponent(need[b].join(',')),{credentials:'same-origin',cache:'no-store',headers:{'Accept':'application/json'}})
.then(function(r){return r.ok&&!r.redirected?r.json():null}).then(function(d){if(d)need[b].forEach(function(g){if(d[g])T[b+'|'+g]=d[g]});else failed[b]=1}).catch(function(){failed[b]=1})})).then(function(){show();giveup(failed)})}
run();document.addEventListener('stackshot:swapped',run);
document.addEventListener('submit',function(ev){var f=ev.target;if(!f||!f.matches||!f.matches('form.hanswer'))return;var tk=f.querySelector('input[name=token]');if(!tk||!tk.value){ev.preventDefault();if(window.ssSend)ssSend.say(f,'no-token');return}var tn=Date.now();if(f._sent&&tn-f._sent<8000){ev.preventDefault();if(window.ssSend)ssSend.say(f,f.hasAttribute('aria-busy')?'busy':'repeat');return}f._sent=tn;var b=f.querySelector('input[name=back]');if(!b||(f.hasAttribute&&f.hasAttribute('data-base')))return;
b.value=location.pathname+pageScope('?board=');try{sessionStorage.setItem(SK,JSON.stringify({y:Math.round(window.scrollY||0),t:Date.now(),p:location.pathname}))}catch(e){}},true);
(function(){var q=new URLSearchParams(location.search),k=q.get('sent'),N=document.getElementById('sent-notes');if(!k||!N)return;var m;try{m=JSON.parse(N.getAttribute('data-notes'))[k]}catch(e){}
var S=null,h0=document.documentElement.scrollHeight,np=null,Y=0;try{S=JSON.parse(sessionStorage.getItem(SK));sessionStorage.removeItem(SK)}catch(e){}
if(m){var p=document.createElement('p');p.className='isent '+m[0];p.setAttribute('role','status');var id=q.get('item'),nm='',lab='',bd=q.get('board');bd=bd&&/^[a-z0-9][a-z0-9-]*$/.test(bd)?bd:'';var pb='',ix=id?id.indexOf('/'):-1,bp=document.getElementById('brief'),ob=bp&&bp.getAttribute('data-own')||'';if(ix>0){pb=id.slice(0,ix);id=id.slice(ix+1);if(!/^[a-z0-9][a-z0-9-]*$/.test(pb))id='';else if(pb!==ob&&!bd)bd=pb}
if(id&&/^(?:[a-z]\d+|[1-9]\d*|board-tmp-[a-z0-9-]*[a-z0-9]-[1-9]\d*)$/.test(id)){lab=bd?bd+'#'+id:/^\d+$/.test(id)?(N.getAttribute('data-hash')||'')+id:id;var d=id.match(/^([a-z])(\d+)$/),rw=bd?null:document.getElementById(d?'task-'+d[1]+'-'+d[2]:/^\d+$/.test(id)?'task-g-'+id:''),g=rw&&rw.querySelector('.hgoal');nm=g?g.textContent:''}
var th=q.get('then'),ms=m[1],sk=k==='done'||k==='donenote'||k==='stepreply';if(sk&&th&&th.length<=80&&[].some.call(document.querySelectorAll('.hwho'),function(x){return x.textContent===th}))ms=SST(k==='done'?'js.sent_done':k==='donenote'?'js.sent_done_note':'js.sent_note',{who:th});
if(sk&&rw)[].forEach.call(rw.querySelectorAll('form.hstep button[name=act]'),function(b){b.disabled=true;b.setAttribute('data-spent','1')});
var tx=(nm?nm+' ('+lab+')':lab)+(nm||lab?' — ':'')+ms;
if(lab){var a=document.createElement('a');a.className='isentl';var lk=bd||ob;a.setAttribute('href',lk?['',lk,'items',id].join('/'):'@ROOT@/items/'+id);a.setAttribute('target','_blank');a.setAttribute('rel','noopener');a.textContent=tx;p.appendChild(a)}else p.textContent=tx;
var c=document.querySelector('header.top')||document.getElementById('counts')||N;if(c&&c.parentNode){c.parentNode.insertBefore(p,c.nextSibling);np=p}}
if(S&&S.y>0&&S.p===location.pathname&&!location.hash&&Date.now()-S.t>=0&&Date.now()-S.t<15000){Y=S.y+(document.documentElement.scrollHeight-h0);window.scrollTo(0,Y);
if(np){np.style.cssText='position:sticky;top:calc(var(--hdr,0px) + 8px);z-index:8';setTimeout(function(){np.style.cssText=''},8000)}
var u=0;['wheel','touchstart','keydown','pointerdown'].forEach(function(n){window.addEventListener(n,function(){u=1},{once:true,passive:true})});
window.addEventListener('load',function(){if(!u&&Math.abs(window.scrollY-Y)>2)window.scrollTo(0,Y)})}
if(window.history&&history.replaceState)history.replaceState(null,'',location.pathname+pageScope('?board=')+location.hash)})()})();"""
_FORYOU_JS = r"""(function(){document.addEventListener('submit',function(ev){var f=ev.target;
if(!f||!f.matches||!f.matches('form.fy-seen')||!window.fetch||!window.URLSearchParams||ev.submitter===undefined)return;
ev.preventDefault();var b=f.querySelector('button');if(b){b.disabled=true;b.setAttribute('aria-busy','true')}
fetch(f.action,{method:'POST',body:new URLSearchParams(new FormData(f)),credentials:'same-origin',redirect:'manual'}).then(function(r){
if(!(r.ok||r.type==='opaqueredirect'))throw 0;var S=document.getElementById('for-you');if(!S)return;
var all=f.classList.contains('fy-all'),li=f.closest('li.fy-row');
if(all)S.querySelectorAll('li.fy-row').forEach(function(x){x.remove()});else if(li)li.remove();
var n=S.querySelectorAll('li.fy-row').length,c=S.querySelector('h2 .count');if(c)c.textContent=String(n);
if(n<2){var a=S.querySelector('form.fy-all');if(a)a.remove()}
if(!n){var u=S.querySelector('ul.fy-list');if(u){var p=document.createElement('p');p.className='empty fy-empty';p.textContent='nothing new for you';u.replaceWith(p)}}
}).catch(function(){if(b){b.disabled=false;b.removeAttribute('aria-busy')}f.submit()})},true)})();"""
# The Landed page's script. Clear, Clear all and Undo ask the server (POST /landed/clear, /landed/unclear with Accept: application/json) without leaving the page: a cleared line stays where it is, dimmed, its Clear
# replaced by an Undo that stays until the page is reloaded (a reload draws only what the server holds uncleared); Clear all leaves every line it cleared with its own Undo. The counts on the page follow; the home Landed count is
# the server's (it republishes after each change, and an open home page picks that up). Without JavaScript the forms post as they always did (303 back to the page). The new state is drawn at once, before the reply (no pending word, no ring, so the button never changes width); a failed request puts the rows back and shows the .lerr line. Nothing here inserts HTML: text goes in with
# textContent, and the only nodes made are a form, an input and a button. The relative times redraw every 30 s (ago() says what render.landed_ago says; keep them in step).
_LANDED_JS = r"""(function(){var M=document.querySelector('main#top');if(!M||!window.fetch||!window.URLSearchParams)return;
""" + _AGE_FN + r"""
function ago(s){return fa(s)}
function tick(){var n=Date.now()/1000;M.querySelectorAll('.lago[data-ts]').forEach(function(e){e.textContent=ago(n-(+e.getAttribute('data-ts')))})}
tick();setInterval(tick,30000);
function live(sec){return [].filter.call(sec.querySelectorAll('li.lrow'),function(x){return!x.classList.contains('lcleared')})}
function counts(){var n=live(M).length;
[].forEach.call(M.querySelectorAll('#new details.hscope'),function(g){var c=g.querySelector('summary h3 .count');if(c)c.textContent=String(live(g).length)});
var h=M.querySelector('#new h2.lsec .count');if(h)h.textContent=String(n);[].forEach.call(M.querySelectorAll('form.lmark'),function(a){a.hidden=!live(a.closest('details.hscope')||M).length})}
function mk(cls,look,action,key,label,aria){var f=document.createElement('form');f.className=cls;f.method='post';f.action=action;
var i=document.createElement('input');i.type='hidden';i.name='keys';i.value=key;var b=document.createElement('button');b.type='submit';b.className=look;b.textContent=label;b.setAttribute('aria-label',SST('js.closed.aria',{label:label,id:aria}));
f.appendChild(i);f.appendChild(b);return f}
function setState(li,cleared,ok){var act=li.querySelector('.ir-act');if(!act){act=document.createElement('div');act.className='ir-act';li.appendChild(act)}var old=act.querySelector('form, span.lgone'),k=li.getAttribute('data-key'),id=(li.querySelector('.ir-id')||{}).textContent||'';
li.classList.toggle('lcleared',cleared||ok===false);var nf;
if(ok===false){nf=document.createElement('span');nf.className='lgone';nf.textContent=SST('js.closed.not_restored')}
else{var R='@ROOT@',U='@ROOT@/landed/unclear',C='@ROOT@/landed/clear',m=/^(.*)\/landed\/(un)?clear$/.exec(old?old.getAttribute('action')||'':'');if(m&&m[1]!==R){U=m[1]+U.slice(R.length);C=m[1]+C.slice(R.length)}      /* a board's own form keeps its board's address (the page of several boards) */
if(cleared)nf=mk('lundo','b',U,k,SST('js.closed.undo'),id);
else nf=mk('lclear','b',C,k,SST('js.closed.clear'),id)}
if(old)old.replaceWith(nf);else act.insertBefore(nf,act.firstChild)}
document.addEventListener('submit',function(ev){var f=ev.target;if(!f||!f.matches||!f.matches('form.lclear,form.lundo,form.lmark'))return;
ev.preventDefault();var all=f.classList.contains('lmark'),undo=f.classList.contains('lundo'),li=f.closest('li.lrow'),inp=f.querySelector('input[name=keys]');
var lis=all?live(f.closest('details.hscope')||M):li?[li]:[];if(all)inp.value=lis.map(function(x){return x.getAttribute('data-key')}).join(',');
if(!inp.value||f.hasAttribute('data-pending')||lis.some(function(x){return x.hasAttribute('data-pending')}))return;
[].forEach.call(M.querySelectorAll('.lerr'),function(e){e.remove()});
var was=lis.map(function(x){return x.classList.contains('lcleared')});
function mark(on){lis.forEach(function(x){if(on)x.setAttribute('data-pending','');else x.removeAttribute('data-pending')});if(on)f.setAttribute('data-pending','');else f.removeAttribute('data-pending')}
function back(){mark(false);lis.forEach(function(x,i){setState(x,was[i],true)});counts();var e=document.createElement('span');e.className='lerr';e.setAttribute('role','alert');e.textContent=SST('js.closed.failed');
var h=f.isConnected?f.parentNode:(lis[0]&&lis[0].querySelector('.ir-act'));if(h)h.appendChild(e)}
mark(true);lis.forEach(function(x){setState(x,!undo,true)});counts();
fetch(f.action,{method:'POST',body:new URLSearchParams({keys:inp.value}),credentials:'same-origin',headers:{'Accept':'application/json'},redirect:'manual'}).then(function(r){if(!r.ok)throw 0;return r.json()}).then(function(d){
if(!d||!d.ok)throw 0;mark(false);if(undo&&!d.changed)lis.forEach(function(x){setState(x,false,false)});counts()
}).catch(back)},true)})();"""
# A page restored from the back-forward cache is the copy from when it was left: an item page (and a project page) reloads
# instead, so Back always shows the item as it is now. They are served no-store as well; Chrome may still keep a no-store
# page in that cache, so the reload is what holds. The board has its own pageshow handler (_LIVE_JS): it polls the render
# stamp at once and updates in place, with no reload.
_BFCACHE_JS = "<script>window.addEventListener('pageshow',function(e){if(e.persisted)location.reload()})</script>"
# Is this copy of the board current? (a browser may show a cached
# board with nothing saying so.) The server publishes after every write (debounced 5 s) and on its own timer every
# [publish] every_minutes (10) on the dot, so a fresh page is at most one timer period old: past 1.5 periods (15 minutes)
# the "rendered … ago" stamp turns warn-coloured. The page polls /render-stamp (the render time of the home the server
# holds, no-store) every 60 s and whenever the tab comes back (focus, visibility, online, a page restored from the back-forward
# cache); beside that poll it keeps one long poll open (/render-stamp?after=<the newest stamp seen>: the server holds it up to 25 s and answers the moment a draw ends after a write made
# in that server process, then the script asks again at once; hang(), stopped while the tab is hidden, left to the 60 s poll when the server answers at once with the same stamp, as it does
# beyond its cap of held requests); a write by another process is only seen by the 60 s poll. Its answer takes the path of the poll's: seen(). Unreachable (a failed fetch, a non-OK answer, a redirect to a sign-in, anything that is not the stamp) → the
# warn banner, retried every 15 s until it answers; a newer render → the page updates itself in place, or the "newer board"
# banner while a popover is open, a field has focus or text is selected, or an answer form holds a picked card or a typed note. That check comes before the frame check below: a refresh already on its way when
# he picks, whose page differs in its frame (a deploy), would otherwise reload the page and take the pick and the note with it (tests/decision_pick_check.py).
# The stamp is the draw time and moves with every redraw, changed or not: /render-stamp also answers `v` (the held copy's stackshot-shell and stackshot-blocks metas joined by `|`), and a page whose own metas
# read the same takes the new stamp (quiet()) without fetching the page, since nothing in it would be swapped.
# In place, not a reload (the board "flickers" every few minutes, since every board write
# republishes it): the script fetches the page itself (same URL, uncached; a redirect or a non-OK answer reads as unreachable,
# as the stamp does), parses it, and swaps only the top-level blocks (the stat tiles, Need your call (agents), Machines, Anchor hub,
# the index, the four item sections, by id) whose fingerprint in the stackshot-blocks meta changed. Kept across a swap: the scroll
# position, each fold's open state, the live audit line (its own script keeps it current), the focused link; a block with a
# popover open in it is left for the next tick. A block that holds the viewer's focus, selection, typed answer or an open side-panel menu
# (busy(block)) is never swapped under them: the other changed blocks swap anyway, and the banner shows only when a held block itself changed. The page's own script and style are fingerprinted too (the stackshot-shell
# meta, Board.html): a render whose shell differs (a deploy that changed the page's JS, CSS or frame), a block set that
# differs, or anything that throws falls back to the full reload (scroll position kept, the folds back to their defaults). A fetch that
# still lands on the older copy (a cache in the way) does not loop: that stamp then only gets the banner; so does a fallback
# reload that lands on it.
# The guard of both live pages (the board home and the landing page, web/landing_live.py): busy(root) is true while a popover, a focused field, selected text or an answer form with a picked card or a typed note is in `root`.
_BUSY_JS = r"""function typed(r){var l=r.querySelectorAll('form.hanswer textarea,form.hanswer input[type=text],form.hanswer input:not([type])');for(var i=0;i<l.length;i++)if(l[i].value)return true;return !!r.querySelector('form.hanswer input[name=choice]:checked')||!!r.querySelector('form.hanswer .attach-chips .chip')}
function busy(r){r=r||document;var a=document.activeElement,g=window.getSelection?window.getSelection():null,s=g?String(g):'',pn=r===document||(r.closest&&r.closest('#panel'));return !!((a&&r.contains(a)&&/^(INPUT|TEXTAREA|SELECT)$/.test(a.tagName))||(pn&&document.querySelector('#panel[data-pbusy],#panel-menu:not([hidden])'))||(s&&(r===document||(g.anchorNode&&r.contains(g.anchorNode))||(g.focusNode&&r.contains(g.focusNode))))||typed(r))}"""
_LIVE_JS = r"""(function(){var M=document.querySelector('meta[name="stackshot-rendered"]'),R=M?+M.content:0,B=document.getElementById('conn');if(!B)return;
var SH=document.querySelector('meta[name="stackshot-shell"]'),BM=document.querySelector('meta[name="stackshot-blocks"]'),V=bl(document),KY='stackshot.reload.y',KF='stackshot.reload.for',down=false,newer=false,out=false,told=false,timer=null,last=0,tried=0,inflight=null,held=null,lastts=R;
function ss(k,v){try{if(v===undefined)return sessionStorage.getItem(k);if(v===null)sessionStorage.removeItem(k);else sessionStorage.setItem(k,v)}catch(e){return null}}
var y=ss(KY);if(y!==null){ss(KY,null);window.addEventListener('load',function(){window.scrollTo(0,+y)})}
@BUSY@
function draw(){var k=out?'out':down?'down':newer?'new':'';if(out&&!told){told=true;var a=B.querySelector('#conn-signin');if(a)a.setAttribute('href',location.pathname+location.search);document.dispatchEvent(new Event('stackshot:signedout'))}B.className='conn'+(k?' '+k:'');B.hidden=!k;var F=document.getElementById('reload'),N=B.querySelector('.c-new');if(F){if(!F.hasAttribute('data-l0'))F.setAttribute('data-l0',F.getAttribute('aria-label')||'');F.className=k==='new'?'fab new':'fab';F.setAttribute('aria-label',k==='new'&&N?N.textContent.trim():F.getAttribute('data-l0'))}}
function reload(){ss(KY,String(window.scrollY||0));location.reload()}
function fallback(ts){if(window.ssBrief&&ssBrief.draft()){newer=true;return}if(ss(KF)!==String(ts)){ss(KF,String(ts));reload()}else newer=true}
function bl(d){var m=d.querySelector('meta[name="stackshot-blocks"]'),o={};if(m)String(m.content).split(' ').forEach(function(p){var i=p.indexOf('=');if(i>0)o[p.slice(0,i)]=p.slice(i+1)});return o}
function key(a){return a.id?'#'+a.id:a.getAttribute('href')?a.tagName+'|'+a.className+'|'+a.getAttribute('href'):''}
function swap(o,n){var x=document.importNode(n,true),f={},a=document.activeElement,k='';
o.querySelectorAll('details.fold').forEach(function(d){f[d.getAttribute('data-fold')]=d.open});
x.querySelectorAll('details.fold').forEach(function(d){var k=d.getAttribute('data-fold');if(k in f){if(d.open!==f[k])d.open=f[k]}else if(window.stackshotFold)window.stackshotFold(d);d._fs=d.open});
var oa=o.querySelector('#audit'),na=x.querySelector('#audit');if(oa&&na)na.parentNode.replaceChild(oa,na);
if(a&&a!==document.body&&o.contains(a)&&!(oa&&oa.contains(a)))k=key(a);
var F=window.stackshotBack||function(e){e.focus({preventScroll:true})};      // a "?" gets the focus back without opening (ui/explain.py)
o.parentNode.replaceChild(x,o);if(oa&&a&&oa.contains(a)&&document.activeElement!==a)try{F(a)}catch(e){}
if(k){var b=[].slice.call(x.querySelectorAll(a.tagName)).filter(function(e){return key(e)===k})[0];if(b)try{F(b)}catch(e){}}}
function apply(t){var D=new DOMParser().parseFromString(t,'text/html'),m=D.querySelector('meta[name="stackshot-rendered"]'),S=m?+m.content:0,
sh=D.querySelector('meta[name="stackshot-shell"]');if(!S)throw 0;if(S<=R)return 'old';
if(!SH||!sh||sh.content!==SH.content){if(busy())return 'busy';throw 0}
var W=bl(D),K=Object.keys(W);if(!K.length||K.join(' ')!==Object.keys(V).join(' ')){if(busy())return 'busy';throw 0}
var P=K.map(function(k){var o=document.getElementById(k),n=D.getElementById(k);if(!o||!n){if(busy())return 0;throw 0}return[k,o,n]});
if(P.indexOf(0)>=0)return 'busy';
var y=window.scrollY,later=false,did=false,stuck=false;
P.forEach(function(p){var k=p[0],o=p[1];if(V[k]===W[k])return;
if(busy(o)){stuck=true;return}
if(o.querySelector('details:not(.fold)[open]')){later=true;return}swap(o,p[2]);V[k]=W[k];did=true});
if(!later&&!stuck){if(BM)BM.content=D.querySelector('meta[name="stackshot-blocks"]').content;var g=document.getElementById('rendered'),ng=D.getElementById('rendered'),c=B.querySelector('.c-down'),nc=D.querySelector('#conn .c-down');
if(g&&ng)g.innerHTML=ng.innerHTML;if(c&&nc)c.textContent=nc.textContent;R=S;M.content=String(S)}
if(window.scrollY!==y)window.scrollTo(0,y);
if(did)document.dispatchEvent(new Event('stackshot:swapped'));return stuck?'busy':later?'later':'done'}
function update(ts){if(inflight)return inflight;
inflight=fetch(location.pathname+location.search,{cache:'no-store',credentials:'same-origin',headers:{'Accept':'text/html'}})
.then(function(r){if(r.status===401){out=true;throw 0}if(!r.ok||r.redirected)throw 0;return r.text()})
.then(function(t){var k;try{k=apply(t)}catch(e){k='fail'}
if(k==='fail')fallback(ts);else if(k==='old'){tried=ts;newer=true}else if(k==='busy')newer=true;else{newer=false;ss(KF,null)}})
.then(function(){inflight=null},function(e){inflight=null;throw e});return inflight}
function same(v){return typeof v==='string'&&!!SH&&!!BM&&v===SH.content+'|'+BM.content}
function quiet(ts){var g=document.getElementById('rendered'),s=g&&g.querySelector('[data-ts]');R=ts;M.content=String(ts);newer=false;ss(KF,null);
if(s){s.setAttribute('data-ts',String(ts));if(Date.now()/1000-ts<60)s.textContent=SST('age.now');g.className=g.className.replace(/(^|\s)old(?=\s|$)/g,'')}}
function seen(ts,v){if(!R||ts<=R){newer=false;ss(KF,null);return}
if(same(v)){quiet(ts);return}
document.dispatchEvent(new CustomEvent('stackshot:newer',{detail:ts}));
if(tried===ts){newer=true;return}return update(ts)}
function poll(){if(out)return;var t=Date.now();if(t-last<2000)return;last=t;clearTimeout(timer);document.dispatchEvent(new Event('stackshot:poll'));
fetch('@ROOT@/render-stamp',{cache:'no-store',credentials:'same-origin',headers:{'Accept':'application/json'}}).then(function(r){if(r.status===401){out=true;throw 0}if(!r.ok||r.redirected)throw 0;return r.json()})
.then(function(d){if(!d||typeof d.ts!=='number')throw 0;down=false;lastts=d.ts;return seen(d.ts,d.v)}).catch(function(){if(!out)down=true})
.then(function(){draw();if(!out){timer=setTimeout(poll,down?15000:60000);hang()}})}
function hang(){if(out||held||document.hidden)return;var a=Math.max(R,lastts),t=Date.now(),c=window.AbortController?new AbortController():null;held=c||{abort:function(){}};var me=held;
fetch('@ROOT@/render-stamp?after='+a,{cache:'no-store',credentials:'same-origin',headers:{'Accept':'application/json'},signal:c?c.signal:undefined}).then(function(r){if(r.status===401){out=true;throw 0}if(!r.ok||r.redirected)throw 0;return r.json()})
.then(function(d){if(!d||typeof d.ts!=='number')throw 0;if(held===me)held=null;down=false;lastts=d.ts;var m=d.ts>a||Date.now()-t>=5000;return Promise.resolve(seen(d.ts,d.v)).catch(function(){}).then(function(){draw();if(m)hang()})}).catch(function(){if(held===me)held=null;draw()})}
document.addEventListener('visibilitychange',function(){if(document.hidden&&held){var c=held;held=null;try{c.abort()}catch(e){}}})
window.addEventListener('focus',poll);window.addEventListener('online',poll);
window.addEventListener('offline',function(){down=true;draw()});
document.addEventListener('visibilitychange',function(){if(!document.hidden)poll()});
window.addEventListener('pageshow',function(e){if(e.persisted){last=0;poll()}});
poll()})();"""
# The audit card (the side panel's Audit section): its name is a link to the Audits page, with the Audit now text link beside it, and under the name the shortlist: each audit group with its number of audits and
# its findings in the last 24 hours (a dash for a group that keeps no findings log, never a zero). The static page carries the card already drawn (Board.audit_line:
# a card that shipped hidden and empty blinked out on every reload; the rows this script draws are the ones the server draws, character for character, tests/phone_width_check.py compares them), hidden only when the audit is not enabled; this script
# redraws it from GET /audit/status on every tick of the reachability poll above (load, every 60 s, focus / visibility /
# online), uncached, building the new text before it swaps it in and leaving it alone when nothing changed. A failed fetch
# keeps what is drawn (the banner above says the server is unreachable); enabled false or a 404 hides the card. Times are drawn
# in the board's zone (data-tz), in the rulebook's "Thu Mar 5th 05:00" form. The button POSTs /audit/now once (no retry),
# is disabled while the request is in flight, while a run is in progress and for the 10 s the "cued" answer shows; the
# server's answer shows next to it for 10 s (202 plain; 409 / 503 / anything else warn; 404 hides the card), then the
# status is fetched again. The Audits page has the same button (#audit-now-page, with its message line #audit-page-msg): this one script drives both, so they post to the same route and share one state.
_AUDIT_JS = r"""(function(){var E=document.getElementById('audit');if(!E)return;
var T=E.querySelector('.a-txt'),N=document.getElementById('audit-now'),P=document.getElementById('audit-now-page'),G=[E.querySelector('.a-msg'),document.getElementById('audit-page-msg')].filter(Boolean),B=[N,P].filter(Boolean),Z=E.getAttribute('data-tz'),inflight=false,run=false,hold=0,mt=null;
var O={weekday:'short',year:'numeric',month:'short',day:'numeric',hour:'2-digit',minute:'2-digit',hourCycle:'h23'},F;try{F=new Intl.DateTimeFormat('en-US',Object.assign({timeZone:Z},O))}catch(e){F=new Intl.DateTimeFormat('en-US',O)}
function pt(ts){var o={};F.formatToParts(new Date(ts*1000)).forEach(function(p){o[p.type]=p.value});return o}
var WD=['Mon','Tue','Wed','Thu','Fri','Sat','Sun'],MO=['Jan','Feb','Mar','Apr','May','Jun','Jul','Aug','Sep','Oct','Nov','Dec'],GK=@GK@,NK=@NK@;
function ord(d){return d%100>=11&&d%100<=13?'date.ord.n':({1:'date.ord.1',2:'date.ord.2',3:'date.ord.3'})[d%10]||'date.ord.n'}
function when(ts){var p=pt(ts),k=p.year===pt(Date.now()/1000).year?'date.full':'date.full_year';return SST(k,{wd:SST('date.wd.'+WD.indexOf(p.weekday)),month:SST('date.mon.'+(MO.indexOf(p.month)+1)),day:SST('date.day',{n:+p.day,ord:SST(ord(+p.day))}),year:p.year,hm:p.hour+':'+p.minute})}
function clock(ts){var p=pt(ts),q=pt(Date.now()/1000);return p.year===q.year&&p.month===q.month&&p.day===q.day?p.hour+':'+p.minute:when(ts)}
function num(v){return typeof v==='number'&&isFinite(v)}
function sig(e){return [].map.call(e.childNodes,function(c){return c.nodeType===1?c.className+'|'+c.title+'|'+c.textContent:'#'+c.textContent}).join('\u0001')}
function sp(c,t,tip){var e=document.createElement('span');e.className=c;e.textContent=t;if(tip)e.title=tip;return e}
function btn(){B.forEach(function(b){b.disabled=run||inflight||Date.now()<hold;if(inflight)b.setAttribute('aria-busy','true');else b.removeAttribute('aria-busy')})}
function draw(d){if(!d.enabled){E.hidden=true;if(P)P.hidden=true;return}
var L=d.last,C=d.card,f=document.createDocumentFragment();run=!!d.running;
if(run)f.appendChild(sp('a-run',num(d.running_since)?SST('panel.audit.running_since',{at:clock(d.running_since)}):SST('panel.audit.running')));
else if(L&&L.finished==null)f.appendChild(sp('a-run a-bad',SST('panel.audit.unfinished')));
if(C&&C.groups&&C.groups.length){f.appendChild(sp('a-h',''));f.appendChild(sp('a-h',SST('panel.audit.h_audits')));f.appendChild(sp('a-h',SST('panel.audit.h_found')));
var why=C.note&&NK[C.note]==='unlogged'?SST('panel.audit.dash_help'):'';      // what a dash means is its explanation; any other note is a state and stays on the card
C.groups.forEach(function(g){var none=g.found===null;f.appendChild(sp('lbl',GK[g.name]?SST('panel.audit.group.'+GK[g.name]):g.name));f.appendChild(sp('val a-n',String(g.audits)));f.appendChild(sp('val a-n'+(g.found?' hit':'')+(none&&why?' a-none':''),none?'–':String(g.found),none?why:''))});
if(C.note&&NK[C.note]!=='unlogged')f.appendChild(sp('a-cn',NK[C.note]?SST('panel.audit.note.'+NK[C.note]):C.note))}
else{btn();E.hidden=false;if(P)P.hidden=false;return}
if(sig(f)!==sig(T)){if(T.replaceChildren)T.replaceChildren(f);else{T.textContent='';T.appendChild(f)}
document.dispatchEvent(new Event('stackshot:redrawn'))}
btn();E.hidden=false;if(P)P.hidden=false}
function refresh(){fetch('@ROOT@/audit/status',{cache:'no-store',credentials:'same-origin',headers:{'Accept':'application/json'}})
.then(function(r){if(r.status===404&&!r.redirected){E.hidden=true;return null}if(!r.ok||r.redirected)throw 0;return r.json()})
.then(function(d){if(d===null)return;if(!d||typeof d.enabled!=='boolean')throw 0;draw(d)}).catch(function(){})}
function say(t,warn){G.forEach(function(g){g.textContent=t;g.className=g.className.replace(/ ?warn/,'')+(warn?' warn':'')});clearTimeout(mt);mt=setTimeout(function(){G.forEach(function(g){g.textContent=''});hold=0;btn()},10000)}
function cue(){if(inflight||run)return;inflight=true;btn();
fetch('@ROOT@/audit/now',{method:'POST',cache:'no-store',credentials:'same-origin'})
.then(function(r){if(r.redirected||r.status===401)return[0,''];return r.text().then(function(t){return[r.status,t]})})
.then(function(a){var s=a[0],t=String(a[1]||'').trim().slice(0,200);
if(s===404){E.hidden=true;if(P)P.hidden=true;return}
if(s===202){hold=Date.now()+10000;say(t||SST('panel.audit.cued'),false)}
else if(s===409||s===503)say(t||SST('panel.audit.http',{n:s}),true);
else say(s?SST('panel.audit.cue_failed',{n:s}):SST('panel.audit.cue_signin'),true)})
.catch(function(){say(SST('panel.audit.unreachable'),true)})
.then(function(){inflight=false;btn();refresh()})}
B.forEach(function(b){b.addEventListener('click',function(){if(!b.disabled)cue()})});
document.addEventListener('stackshot:poll',refresh)})();"""
# The scripts above are written with @ROOT@ where an address starts, filled in once here.
_AUDIT_JS = _AUDIT_JS.replace("@GK@", json.dumps(_AUDIT_GROUPS)).replace("@NK@", json.dumps(_AUDIT_NOTES))     # the English names of the audit groups and the card's notes, to the keys the script asks the table for
_LIVE_JS = _LIVE_JS.replace("@BUSY@", _BUSY_JS)
_ANSWER_JS, _HOME_JS, _LANDED_JS, _LIVE_JS, _AUDIT_JS = (x.replace("@ROOTR@", PREFIX.replace("/", "\\/")).replace("@ROOT@", PREFIX) for x in (_ANSWER_JS, _HOME_JS, _LANDED_JS, _LIVE_JS, _AUDIT_JS))
