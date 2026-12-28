(function(){var M=document.querySelector('meta[name="stackshot-rendered"]'),R=M?+M.content:0,B=document.getElementById('conn');if(!B)return;
var SH=document.querySelector('meta[name="stackshot-shell"]'),BM=document.querySelector('meta[name="stackshot-blocks"]'),V=bl(document),KY='stackshot.reload.y',KF='stackshot.reload.for',down=false,newer=false,out=false,told=false,tried=0,inflight=null,last=null,again=0;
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
if(k){var b=[].slice.call(x.querySelectorAll(a.tagName)).filter(function(e){return key(e)===k})[0];if(b)try{F(b)}catch(e){}}
return x}
function apply(t){var D=new DOMParser().parseFromString(t,'text/html'),m=D.querySelector('meta[name="stackshot-rendered"]'),S=m?+m.content:0,
sh=D.querySelector('meta[name="stackshot-shell"]');if(!S)throw 0;if(S<=R)return 'old';
if(!SH||!sh||sh.content!==SH.content){if(busy())return 'busy';throw 0}
var W=bl(D),K=Object.keys(W);if(!K.length||K.join(' ')!==Object.keys(V).join(' ')){if(busy())return 'busy';throw 0}
var P=K.map(function(k){var o=document.getElementById(k),n=D.getElementById(k);if(!o||!n){if(busy())return 0;throw 0}return[k,o,n]});
if(P.indexOf(0)>=0)return 'busy';
var y=window.scrollY,did=false,stuck=false;
P.forEach(function(p){var k=p[0];if(V[k]===W[k])return;var r=ssRows(p[1],p[2],busy,swap);did=did||r.did;if(r.held){stuck=true;V[k]=null}else V[k]=W[k]});
if(!stuck){if(BM)BM.content=D.querySelector('meta[name="stackshot-blocks"]').content;var g=document.getElementById('rendered'),ng=D.getElementById('rendered'),c=B.querySelector('.c-down'),nc=D.querySelector('#conn .c-down');
if(g&&ng)g.innerHTML=ng.innerHTML;if(c&&nc)c.textContent=nc.textContent;R=S;M.content=String(S)}
if(window.scrollY!==y)window.scrollTo(0,y);
if(did)document.dispatchEvent(new Event('stackshot:swapped'));return stuck?'busy':'done'}
function update(ts){if(inflight)return inflight;
inflight=fetch(location.pathname+location.search,{cache:'no-store',credentials:'same-origin',headers:{'Accept':'text/html'}})
.then(function(r){if(r.status===401){out=true;throw 0}if(!r.ok||r.redirected)throw 0;return r.text()})
.then(function(t){var k;last=t;try{k=apply(t)}catch(e){k='fail'}
if(k==='fail')fallback(ts);else if(k==='old'){tried=ts;newer=true}else if(k==='busy')newer=true;else{newer=false;ss(KF,null)}})
.then(function(){inflight=null},function(e){inflight=null;throw e});return inflight}
function same(v){return typeof v==='string'&&!!SH&&!!BM&&v===SH.content+'|'+BM.content}
function quiet(ts){var g=document.getElementById('rendered'),s=g&&g.querySelector('[data-ts]');R=ts;M.content=String(ts);newer=false;ss(KF,null);
if(s){s.setAttribute('data-ts',String(ts));if(Date.now()/1000-ts<60)s.textContent=SST('age.now');g.className=g.className.replace(/(^|\s)old(?=\s|$)/g,'')}}
function seen(ts,v){if(!R||ts<=R){newer=false;ss(KF,null);return}
if(same(v)){quiet(ts);return}
document.dispatchEvent(new CustomEvent('stackshot:newer',{detail:ts}));
if(tried===ts){newer=true;return}return update(ts)}
function heard(d){down=false;if(d.audit||d.rcv)document.dispatchEvent(new CustomEvent('stackshot:live',{detail:d}));if(typeof d.ts!=='number'){draw();return}
Promise.resolve(seen(d.ts,d.v)).catch(function(){if(!out)down=true}).then(draw)}
function lost(){down=true;draw();fetch('@ROOT@/render-stamp',{cache:'no-store',credentials:'same-origin',headers:{'Accept':'application/json'}}).then(function(r){if(r.status===401){out=true;down=false;w.stop();draw()}}).catch(function(){})}
// a held row is drawn as soon as the person leaves it: the copy already read is applied again, nothing is asked anew
function release(){clearTimeout(again);again=setTimeout(function(){if(!newer||!last)return;try{if(apply(last)==='done'){newer=false;ss(KF,null);draw()}}catch(e){}},200)}
['focusout','input','change','toggle','click','selectionchange'].forEach(function(n){document.addEventListener(n,release,true)});
var w=ssWatch('@ROOT@/render-stamp?live=1',heard,lost);
window.addEventListener('offline',function(){down=true;draw()})})();
