(function(){var B=document.getElementById('conn'),M=document.querySelector('meta[name="stackshot-landing"]');if(!B||!M)return;
var H=M.content,S=@SWAPPED@,KF='stackshot.landing.for',down=false,newer=false,out=false,told=false,inflight=null,done=null,tries=0,w=null,sent=false,last=null,again=0;
@BUSY@
function ss(k,v){try{if(v===undefined)return sessionStorage.getItem(k);if(v===null)sessionStorage.removeItem(k);else sessionStorage.setItem(k,v)}catch(e){return null}}
function draw(){var k=out?'out':down?'down':newer?'new':'';if(out&&!told){told=true;var a=B.querySelector('#conn-signin');if(a)a.setAttribute('href',location.pathname+location.search);document.dispatchEvent(new Event('stackshot:signedout'))}B.className='conn'+(k?' '+k:'');B.hidden=!k;var F=document.getElementById('reload'),N=B.querySelector('.c-new');if(F){if(!F.hasAttribute('data-l0'))F.setAttribute('data-l0',F.getAttribute('aria-label')||'');F.className=k==='new'?'fab new':'fab';F.setAttribute('aria-label',k==='new'&&N?N.textContent.trim():F.getAttribute('data-l0'))}}
function reload(){location.reload()}
function apply(t){var D=new DOMParser().parseFromString(t,'text/html'),m=D.querySelector('meta[name="stackshot-landing"]');if(!m)throw 0;if(m.content===H)return 'same';
var P=[];S.forEach(function(q){var o=document.querySelector(q),n=D.querySelector(q);if(!o!==!n)P.push(0);else if(o)P.push([o,n])});
if(P.indexOf(0)>=0){if(busy())return 'busy';throw 0}
var y=window.scrollY,did=false,held=false;P.forEach(function(p){var r=ssRows(p[0],p[1],busy);did=did||r.did;held=held||r.held>0});
if(!held){H=m.content;M.content=H}if(window.scrollY!==y)window.scrollTo(0,y);if(did)document.dispatchEvent(new Event('stackshot:swapped'));return held?'busy':'done'}
function check(){if(inflight)return inflight;
inflight=fetch(location.pathname+location.search,{cache:'no-store',credentials:'same-origin',headers:sent?{'Accept':'text/html','X-Stackshot-Fresh':'1'}:{'Accept':'text/html'}})
.then(function(r){if(r.status===401){out=true;throw 0}if(!r.ok||r.redirected)throw 0;return r.text()})
.then(function(t){down=false;var k;last=t;try{k=apply(t)}catch(e){k='fail'}
if(k==='fail'){if(ss(KF)!==H&&!busy()&&!(history.state&&history.state.brief)){ss(KF,H);reload()}else newer=true}else if(k==='busy')newer=true;else{newer=false;ss(KF,null)}})
.then(function(){inflight=null},function(e){inflight=null;throw e});return inflight}
function run(v){check().then(function(){down=false;if(!newer){tries=done===v?tries+1:1;done=v}},function(){if(out){if(w)w.stop()}else down=true}).then(draw)}
function heard(d){down=false;if(d.audit)document.dispatchEvent(new CustomEvent('stackshot:live',{detail:d}));if(d.v&&d.v!==H&&(d.v!==done||tries<3))run(d.v);else{if(d.v===H)newer=false;draw()}}
function release(){clearTimeout(again);again=setTimeout(function(){if(!newer||!last)return;try{var k=apply(last);if(k==='done'||k==='same'){newer=false;ss(KF,null);draw()}}catch(e){}},200)}
['focusout','input','change','toggle','click','selectionchange'].forEach(function(n){document.addEventListener(n,release,true)});
w=ssWatch(location.pathname+(location.search?location.search+'&':'?')+'live=1',heard,function(){down=true;draw();run(null)});
window.addEventListener('offline',function(){down=true;draw()});
document.addEventListener('submit',function(e){if(e.target.matches&&e.target.matches('form.hanswer,form.ianswer'))sent=true},true)})();