(function(){
@BUSY@
var ROOTS=['#counts','.bchips','#sent-notes','#boards','#status','#your-move','#agents-at-work','#queued-release','#waiting-list'],FIELD=/^(INPUT|TEXTAREA|SELECT)$/,WEIGHT={'':0,later:1,busy:2};
function list(x){return [].slice.call(x)}
function worse(a,b){return WEIGHT[b]>WEIGHT[a]?b:a}
function box(e){return !e.matches('li.irow')&&!!e.querySelector('li.irow')&&plain(e)}
function plain(e){return !list(e.childNodes).some(function(n){return n.nodeType===3&&/\S/.test(n.nodeValue)})}
function server(e){return e._sv!==undefined||e._sa!==undefined}
// an element as the server drew it, without what differs between two renders of the same board (ages) and without what is the reader's own (folds)
function sig(e){var c=document.createElement('div');c.appendChild(document.importNode(e,true));
list(c.querySelectorAll('[data-ts],[data-wait]')).forEach(function(n){if(!n.firstElementChild)n.textContent=''});
list(c.querySelectorAll('.ir-age[data-at],.ir-pill[data-at]')).forEach(function(n){n.textContent='';n.removeAttribute('data-b')});
list(c.querySelectorAll('details')).forEach(function(n){n.removeAttribute('open')});
list(c.querySelectorAll('#audit')).forEach(function(n){n.textContent=''});
list(c.querySelectorAll('input[name=token]')).forEach(function(n){n.removeAttribute('value')});
return c.innerHTML}
function names(e){return list(e.attributes).map(function(a){return a.name})}
// what each server element was when it arrived, noted before any page script changes it
function stamp(e){if(box(e)){e._sa=names(e);list(e.children).forEach(stamp)}else e._sv=sig(e)}
function keys(els){var seen={};return els.map(function(e){var k=e.id?'#'+e.id:e.getAttribute('data-fold')?'f:'+e.getAttribute('data-fold'):e.tagName+'.'+e.getAttribute('class');
seen[k]=(seen[k]||0)+1;return k+'|'+seen[k]})}
// why this element cannot be redrawn now ('' when it can): 'busy' shows the notice, 'later' waits in silence. `to` is what the server draws in its place
function held(o,to,D){var a=document.activeElement,s=window.getSelection?window.getSelection():null;
if(a&&o.contains(a)&&(FIELD.test(a.tagName)||(a.closest('form')&&typed(o))))return 'busy';
if(s&&String(s)&&s.containsNode(o,true))return 'busy';
if(o.querySelector('.attach-chips .chip'))return 'busy';
if(o.closest('#panel')&&document.querySelector('#panel[data-pbusy],#panel-menu:not([hidden])'))return 'busy';
if(typed(o)&&!carries(o,to||(o.id&&D.getElementById(o.id))))return 'busy';
if(o.matches('li.lcleared')||o.querySelector('li.lcleared,form[data-lock],[data-sending],form[aria-busy]'))return 'later';
if(o.querySelector('details:not(.fold):not(.istepabout)[open]'))return 'later';
return ''}
// whether what was typed in the row `o` is put back in the row `n` by the drafts of ui/static/brief.js: the same kind of form, and a row that script reads. A note with no pick goes only under the same question
// (its `ref`); a step form carries no reference to compare, so its note waits. A pick whose question changed is dropped by those drafts, which say so
function ref(f){var x=f.querySelector('input[name=ref]');return x?x.value:''}
function carries(o,n){var f=o.querySelector('form.hanswer'),g=n&&n.querySelector('form.hanswer'),b=window.ssBrief;
return !!(f&&g&&g.querySelector('textarea')&&b&&b.takes(o.querySelector('a.ir-link'))&&f.hasAttribute('data-step')===g.hasAttribute('data-step')&&f.hasAttribute('data-cards')===g.hasAttribute('data-cards')&&
(o.querySelector('form.hanswer input[name=choice]:checked')||(!f.hasAttribute('data-step')&&ref(f)===ref(g))))}
function all(e,q){var l=list(e.querySelectorAll(q));if(e.matches(q))l.unshift(e);return l}
function fkey(a){return a.id?'#'+a.id:a.getAttribute('href')?a.tagName+'|'+a.className+'|'+a.getAttribute('href'):a.tagName==='SUMMARY'?'S|'+a.textContent:''}
// a fold that arrives new takes the viewer's stored state (window.stackshotFold)
function swap(o,n){var x=document.importNode(n,true),f={},a=document.activeElement,k='';
o.querySelectorAll('details.fold').forEach(function(d){f[d.getAttribute('data-fold')]=d.open});
x.querySelectorAll('details.fold').forEach(function(d){var k=d.getAttribute('data-fold');if(k in f){if(d.open!==f[k])d.open=f[k]}else if(window.stackshotFold)window.stackshotFold(d);d._fs=d.open});
var oa=o.querySelector('#audit'),na=x.querySelector('#audit');if(oa&&na)na.parentNode.replaceChild(oa,na);
if(a&&a!==document.body&&o.contains(a)&&!(oa&&oa.contains(a)))k=fkey(a);
var F=window.stackshotBack||function(e){e.focus({preventScroll:true})};      // a "?" gets the focus back without opening (ui/explain.py)
o.parentNode.replaceChild(x,o);if(oa&&a&&oa.contains(a)&&document.activeElement!==a)try{F(a)}catch(e){}
if(k){var b=[].slice.call(x.querySelectorAll(a.tagName)).filter(function(e){return fkey(e)===k})[0];if(b)try{F(b)}catch(e){}}
return x}
function place(o,n){var x,open=[];
if(!o){x=document.importNode(n,true);stamp(x);all(x,'details.fold').forEach(function(d){if(window.stackshotFold)window.stackshotFold(d);d._fs=d.open});return x}
all(o,'details:not(.fold)').forEach(function(d){open.push(d.open)});
x=swap(o,n);stamp(x);all(x,'details:not(.fold)').forEach(function(d,i){if(i<open.length&&d.open!==open[i])d.open=open[i]});
return x}
// makes `o` show what `n` (the server's) holds, touching only what differs: a box of rows is walked into, anything else is replaced whole or left as it is
function patch(o,n,D,out){
if(o.tagName!==n.tagName||o._sa===undefined||!plain(o)||!plain(n)){      // only what arrived as a box of rows is walked: what inside it is the server's is known
if(o._sv!==undefined&&o._sv===sig(n))return o;
var why=held(o,n,D);if(why){out.held=worse(out.held,why);out.kept.push(o);return o}
out.did=true;return place(o,n)}
(o._sa||[]).forEach(function(x){if(x!=='open'&&!n.hasAttribute(x))o.removeAttribute(x)});
list(n.attributes).forEach(function(a){if(a.name!=='open'&&o.getAttribute(a.name)!==a.value){o.setAttribute(a.name,a.value);out.did=true}});
o._sa=names(n);delete o._sv;
var old=list(o.children),ok=keys(old),by={};old.forEach(function(e,i){by[ok[i]]=e});
var next=list(n.children),nk=keys(next),used=[];
var now=next.map(function(c,i){var m=by[nk[i]];if(m){used.push(m);return patch(m,c,D,out)}out.did=true;return place(null,c)});
old.forEach(function(e){if(used.indexOf(e)>=0||!(server(e)||e.matches('li.irow')))return;
var why='';all(e,'li.irow').forEach(function(r){why=worse(why,held(r,null,D))});
if(why){out.held=worse(out.held,why);out.kept.push(e);return}
e.remove();out.did=true});
order(o,now);return o}
// puts `now` in that order without moving the child that holds the focus (a moved field loses it)
function order(o,now){if(!now.length)return;var a=document.activeElement,at=0,i;now.forEach(function(e,j){if(e.parentNode===o&&e.contains(a))at=j});
if(now[at].parentNode!==o)o.appendChild(now[at]);
for(i=at-1;i>=0;i--)if(now[i].parentNode!==o||now[i].nextElementSibling!==now[i+1])o.insertBefore(now[i],now[i+1]);
for(i=at+1;i<now.length;i++)if(now[i].parentNode!==o||now[i].previousElementSibling!==now[i-1])o.insertBefore(now[i],now[i-1].nextSibling)}
// runs `change` and keeps what the reader is looking at where it is on the screen: the row of the focused box, else the rows in view (the middle one of their shifts, so one row the board re-sorts drags
// nothing). A row that leaves its list (answered, moved on) is no mark, and the room it gave up is not counted against the rows under it: the page follows neither it nor them
function steady(change){var y=window.scrollY,a=document.activeElement,h=window.innerHeight,marks=[];
function section(e){var s=e.closest('section');return s?s.id:''}
if(y>0)list(document.querySelectorAll('li.irow')).forEach(function(e){var r=e.getBoundingClientRect();
if(!e.getClientRects().length||r.bottom<=0||r.top>=h)return;
var n=e.nextElementSibling,h2=n&&n.getClientRects().length?n.getBoundingClientRect().top-r.top:r.height;
marks.push({e:e,id:e.id,in:section(e),top:r.top,left:r.left,h:h2,held:!!a&&FIELD.test(a.tagName)&&e.contains(a)})});
var out=change(),moved=[],left=[],own=null;
marks.forEach(function(m){var e=m.e.isConnected?m.e:m.id&&document.getElementById(m.id);if(!e||section(e)!==m.in||!e.getClientRects().length){left.push(m);return}
var d=e.getBoundingClientRect().top-m.top;if(m.held)own=d;
left.forEach(function(g){if(g.top<m.top&&Math.abs(g.left-m.left)<8)d+=g.h});moved.push(d)});
moved.sort(function(x,z){return x-z});
var by=own!==null?own:moved.length?moved[moved.length>>1]:null;
if(by===null){if(window.scrollY!==y)window.scrollTo(0,y)}else if(Math.abs(by)>=1)window.scrollBy(0,by);
return out}
// a row in something held stays where it is: any other copy drawn for its item is taken out, and what held that copy no longer counts as the server's, so the next redraw puts it back
function once(kept,pairs){var rows=[];
kept.forEach(function(k){all(k,'li.irow').forEach(function(r){rows.push(r)})});
rows.forEach(function(r){if(!r.id||!r.isConnected)return;pairs.forEach(function(p){all(p[0],'li.irow').forEach(function(e){if(e===r||e.id!==r.id)return;
for(var up=e.parentNode;up&&up.nodeType===1;up=up.parentNode)if(up._sv!==undefined)up._sv=null;
e.remove()})})})}
// redraws each [element, the server's element] pair -> {did: something changed, held: '', 'later' or 'busy'}. Every part that changed goes in one call: a row moves from one to another
function draw(pairs,D){return steady(function(){var out={did:false,held:'',kept:[]};
pairs.forEach(function(p){patch(p[0],p[1],D,out)});
once(out.kept,pairs);
return out})}
// calls `again` once the reader lets go of something: leaves a field, drops a selection, closes a popover, or a send ends
function released(again){var t=0;function soon(){clearTimeout(t);t=setTimeout(again,400)}
['focusout','selectionchange','toggle','click','change','stackshot:replied'].forEach(function(n){document.addEventListener(n,soon,true)})}
window.ssRedraw={draw:draw,stamp:stamp,released:released};
ROOTS.forEach(function(q){var e=document.querySelector(q);if(e)stamp(e)});
})();
