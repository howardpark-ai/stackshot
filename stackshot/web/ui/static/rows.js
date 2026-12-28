(function(){
// window.ssRows(o,n,busy,put) draws the server's copy n of a part of the page over o, one row at a time: an unchanged row keeps its node, a changed one is replaced, and a row the person is on
// (busy(), an open popover, a cleared line) is left as it is and counted in `held` when the server has something else for it. Each node remembers the server's markup it was drawn from.
// put(o,n), when given, replaces one changed node and returns the new one (the home page's swap, live.js).
var UNIT='li,[id^="task-"]';
function sig(e){return e.outerHTML.replace(/(<span class="tip[^"]*" data-ts="\d+"[^>]*>)[^<]*/g,'$1').replace(/(data-at="\d+") data-b="\w+"([^>]*>)[^<]*/g,'$1$2').replace(/(data-wait="\d+"[^>]*>)[^<]*/g,'$1').replace(/<details[^>]*>/g,function(d){return d.replace(' open=""','')}).replace(/<div id="audit"[\s\S]*?<\/div>/g,'')}
function box(e){if(e.id==='audit')return false;if(e.querySelector('[id^="task-"]'))return true;return !e.matches(UNIT)&&!!e.querySelector('li,section,details.fold')}
function note(e){e._sig=sig(e);if(box(e))[].forEach.call(e.children,note)}
function all(e,s){return (e.matches(s)?[e]:[]).concat([].slice.call(e.querySelectorAll(s)))}
function mine(e,busy){return busy(e)||all(e,'details:not(.fold)[open],[data-sending]').length>0}
function stays(e,busy){return mine(e,busy)||all(e,'li.lcleared').length>0}
function key(a){return a.id?'#'+a.id:a.getAttribute('href')?a.tagName+'|'+a.className+'|'+a.getAttribute('href'):''}
function fresh(n,o){var x=document.importNode(n,true),f={};
if(o)all(o,'details.fold').forEach(function(d){f[d.getAttribute('data-fold')||d.id]=d.open});
all(x,'details.fold').forEach(function(d){var k=d.getAttribute('data-fold')||d.id;if(k in f){if(d.open!==f[k])d.open=f[k]}else if(window.stackshotFold)window.stackshotFold(d);d._fs=d.open});
note(x);var oa=o&&o.querySelector('#audit'),na=x.querySelector('#audit');if(oa&&na)na.parentNode.replaceChild(oa,na);return x}
function kids(p){var seen={},out=[];[].forEach.call(p.childNodes,function(c){var k;
if(c.nodeType===1)k=c.id?'#'+c.id:c.tagName+'|'+(c.getAttribute('data-fold')||c.getAttribute('href')||c.getAttribute('class')||'');
else if(c.nodeType===3&&c.nodeValue.trim())k='text';else return;
seen[k]=(seen[k]||0)+1;out.push([k+'~'+seen[k],c])});return out}
function patch(o,n,busy,r,put){if(o.id==='audit')return o;
if(o._sig===undefined)note(o);
var s=sig(n);if(s===o._sig)return o;
if(o.tagName===n.tagName&&box(o)&&box(n)){var before=r.held;
[].forEach.call(n.attributes,function(a){if(!(a.name==='open'&&o.tagName==='DETAILS')&&o.getAttribute(a.name)!==a.value)o.setAttribute(a.name,a.value)});
children(o,n,busy,r,put);if(r.held===before)o._sig=s;return o}
if(stays(o,busy)){if(mine(o,busy))r.held++;return o}
var x;if(put){x=put(o,n)||o;if(x!==o)note(x)}else{x=fresh(n,o);o.parentNode.replaceChild(x,o)}r.did=true;return x}
function children(o,n,busy,r,put){var old={},now=kids(n),want={},prev=null;
now.forEach(function(p){want[p[0]]=1});
kids(o).forEach(function(p){var c=p[1];if(want[p[0]]){old[p[0]]=c;return}
if(c.nodeType===1&&stays(c,busy)){if(mine(c,busy))r.held++;return}
o.removeChild(c);r.did=true});
now.forEach(function(p){var c=p[1],m=old[p[0]],e;
if(m&&c.nodeType===3){if(m.nodeValue!==c.nodeValue){m.nodeValue=c.nodeValue;r.did=true}e=m}
else if(m)e=patch(m,c,busy,r,put);
else{e=c.nodeType===1?fresh(c):document.importNode(c,true);r.did=true}
if(e.parentNode!==o||(prev&&!(prev.compareDocumentPosition(e)&4))){o.insertBefore(e,prev?prev.nextSibling:o.firstChild);r.did=true}
prev=e})}
window.ssRows=function(o,n,busy,put){var r={held:0,did:false},a=document.activeElement,k='',s=null,t=null;
if(a&&a!==document.body&&o.contains(a)){k=key(a);try{s=a.selectionStart;t=a.selectionEnd}catch(e){}}else a=null;
var x=patch(o,n,busy,r,put);
if(a&&document.activeElement!==a){var b=a.isConnected?a:k&&all(x,a.tagName).filter(function(e){return key(e)===k})[0];
if(b){try{(window.stackshotBack||function(e){e.focus({preventScroll:true})})(b);if(b===a&&s!==null)b.setSelectionRange(s,t)}catch(e){}}}
return r};
[].forEach.call(document.querySelectorAll('#counts,.bchips,#sent-notes,#boards,main,#panel'),note)})();
