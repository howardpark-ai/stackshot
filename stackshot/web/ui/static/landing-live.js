(function(){var B=document.getElementById('conn'),M=document.querySelector('meta[name="stackshot-landing"]');if(!B||!M)return;
var H=M.content,S=@SWAPPED@,KF='stackshot.landing.for',down=false,newer=false,out=false,told=false,inflight=null,done=null,tries=0,w=null,sent=false,last=null,recorded=0;
@BUSY@
function ss(k,v){try{if(v===undefined)return sessionStorage.getItem(k);if(v===null)sessionStorage.removeItem(k);else sessionStorage.setItem(k,v)}catch(e){return null}}
function draw(){var k=out?'out':down?'down':newer?'new':'';if(out&&!told){told=true;var a=B.querySelector('#conn-signin');if(a)a.setAttribute('href',location.pathname+location.search);document.dispatchEvent(new Event('stackshot:signedout'))}B.className='conn'+(k?' '+k:'');B.hidden=!k;var F=document.getElementById('reload'),N=B.querySelector('.c-new');if(F){if(!F.hasAttribute('data-l0'))F.setAttribute('data-l0',F.getAttribute('aria-label')||'');F.className=k==='new'?'fab new':'fab';F.setAttribute('aria-label',k==='new'&&N?N.textContent.trim():F.getAttribute('data-l0'))}}
function reload(){location.reload()}
function fresh(){var s=document.querySelector('#rendered [data-ts]');if(s){s.setAttribute('data-ts',String(Math.floor(Date.now()/1000)));s.textContent=SST('age.now');s.parentNode.classList.remove('old')}}      // the header's age is not swapped: the page is current as of now
function apply(t){var D=new DOMParser().parseFromString(t,'text/html'),m=D.querySelector('meta[name="stackshot-landing"]');if(!m)throw 0;if(m.content===H)return 'same';
var P=[];S.forEach(function(q){var o=document.querySelector(q),n=D.querySelector(q);if(!o!==!n)P.push(0);else if(o)P.push([o,n])});
if(P.indexOf(0)>=0){if(busy())return 'busy';throw 0}
var r=ssRedraw.draw(P,D);if(r.did||!r.held)document.dispatchEvent(new Event('stackshot:swapped'));
if(r.held){if(r.did)H='';return r.held}      // part of the page is newer than H now, so no read counts as the same page until the rest is drawn
H=m.content;M.content=H;return 'done'}
function took(k,t){last=k==='busy'||k==='later'?t:null;newer=k==='busy';if(k==='done'||k==='same'){ss(KF,null);fresh()}}
function check(){if(inflight)return inflight;var was=recorded;
inflight=fetch(location.pathname+location.search,{cache:'no-store',credentials:'same-origin',headers:sent?{'Accept':'text/html','X-Stackshot-Fresh':'1'}:{'Accept':'text/html'}})
.then(function(r){if(r.status===401){out=true;throw 0}if(!r.ok||r.redirected)throw 0;return r.text()})
.then(function(t){down=false;if(was!==recorded)return 1;var k;try{k=apply(t)}catch(e){k='fail'}
if(k==='fail'){last=null;if(ss(KF)!==H&&!busy()&&!(history.state&&history.state.brief)){ss(KF,H);reload()}else newer=true}else took(k,t)})
.then(function(again){inflight=null;if(again)return check()},function(e){inflight=null;throw e});return inflight}
function run(v){check().then(function(){down=false;if(!newer&&!last){tries=done===v?tries+1:1;done=v}},function(){if(out){if(w)w.stop()}else down=true}).then(draw)}
function heard(d){down=false;if(d.audit)document.dispatchEvent(new CustomEvent('stackshot:live',{detail:d}));if(d.v&&d.v!==H&&(d.v!==done||tries<3))run(d.v);else{if(d.v===H){newer=false;last=null;fresh()}draw()}}
w=ssWatch(location.pathname+(location.search?location.search+'&':'?')+'live=1',heard,function(){down=true;draw();run(null)});
window.addEventListener('offline',function(){down=true;draw()});
if(window.ssRedraw)ssRedraw.released(function(){if(!last)return;var t=last,k;try{k=apply(t)}catch(e){return}took(k,t);draw()});      // what was left for later, from the read already made
document.addEventListener('stackshot:recorded',function(){last=null;recorded++});      // a read made before an answer was recorded would draw the answered row as unanswered: one still under way is made again
document.addEventListener('submit',function(e){if(e.target.matches&&e.target.matches('form.hanswer,form.ianswer'))sent=true},true)})();