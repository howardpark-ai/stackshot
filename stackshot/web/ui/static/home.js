(function(){var T={},SK='ss-home-scroll';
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
if(window.history&&history.replaceState)history.replaceState(null,'',location.pathname+pageScope('?board=')+location.hash)})()})();
