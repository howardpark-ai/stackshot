(function(){var B=document.getElementById('conn'),M=document.querySelector('meta[name="stackshot-landing"]');if(!B||!M)return;
var H=M.content,S=@SWAPPED@,KF='stackshot.landing.for',down=false,newer=false,out=false,told=false,inflight=null,done=null,tries=0,w=null,sent=false;
@BUSY@
function ss(k,v){try{if(v===undefined)return sessionStorage.getItem(k);if(v===null)sessionStorage.removeItem(k);else sessionStorage.setItem(k,v)}catch(e){return null}}
function draw(){var k=out?'out':down?'down':newer?'new':'';if(out&&!told){told=true;var a=B.querySelector('#conn-signin');if(a)a.setAttribute('href',location.pathname+location.search);document.dispatchEvent(new Event('stackshot:signedout'))}B.className='conn'+(k?' '+k:'');B.hidden=!k;var F=document.getElementById('reload'),N=B.querySelector('.c-new');if(F){if(!F.hasAttribute('data-l0'))F.setAttribute('data-l0',F.getAttribute('aria-label')||'');F.className=k==='new'?'fab new':'fab';F.setAttribute('aria-label',k==='new'&&N?N.textContent.trim():F.getAttribute('data-l0'))}}
function reload(){location.reload()}
function fresh(){var s=document.querySelector('#rendered [data-ts]');if(s){s.setAttribute('data-ts',String(Math.floor(Date.now()/1000)));s.textContent=SST('age.now');s.parentNode.classList.remove('old')}}      // the header's age is not swapped: the page is current as of now
function parse(t){return new DOMParser().parseFromString(t,'text/html')}
function apply(D){var m=D.querySelector('meta[name="stackshot-landing"]');if(!m)throw 0;if(m.content===H)return 'same';
var P=[];S.forEach(function(q){var o=document.querySelector(q),n=D.querySelector(q);if(!o!==!n)P.push(0);else if(o)P.push([o,n])});
if(P.indexOf(0)>=0){if(busy())return 'busy';throw 0}
if(P.some(function(p){return busy(p[0])||p[0].querySelector('details:not(.fold)[open]')||p[0].querySelector('li.lcleared')}))return 'busy';
var y=window.scrollY,open={};P.forEach(function(p){p[0].querySelectorAll('details.fold').forEach(function(d){open[d.getAttribute('data-fold')||d.id]=d.open})});
P.forEach(function(p){var x=document.importNode(p[1],true);x.querySelectorAll('details.fold').forEach(function(d){var k=d.getAttribute('data-fold')||d.id;if(k in open&&d.open!==open[k])d.open=open[k]});p[0].parentNode.replaceChild(x,p[0])});
H=m.content;M.content=H;if(window.scrollY!==y)window.scrollTo(0,y);document.dispatchEvent(new Event('stackshot:swapped'));return 'done'}
function check(){if(inflight)return inflight;
inflight=fetch(location.pathname+location.search,{cache:'no-store',credentials:'same-origin',headers:sent?{'Accept':'text/html','X-Stackshot-Fresh':'1'}:{'Accept':'text/html'}})
.then(function(r){if(r.status===401){out=true;throw 0}if(!r.ok||r.redirected)throw 0;return r.text()})
.then(function(t){var D=parse(t),m=D.querySelector('meta[name="stackshot-landing"]');return (m&&m.content!==H&&window.stackshotRows?stackshotRows.fill(D):Promise.resolve()).then(function(){return D})})      // the rows this page holds are fetched into the new page first, so the swap never takes them off
.then(function(D){down=false;var k;try{k=apply(D)}catch(e){k='fail'}
if(k==='fail'){if(ss(KF)!==H&&!busy()&&!(history.state&&history.state.brief)){ss(KF,H);reload()}else newer=true}else if(k==='busy')newer=true;else{newer=false;ss(KF,null);fresh()}})
.then(function(){inflight=null},function(e){inflight=null;throw e});return inflight}
function run(v){check().then(function(){down=false;if(!newer){tries=done===v?tries+1:1;done=v}},function(){if(out){if(w)w.stop()}else down=true}).then(draw)}
function heard(d){down=false;if(d.audit)document.dispatchEvent(new CustomEvent('stackshot:live',{detail:d}));if(d.v&&d.v!==H&&(d.v!==done||tries<3))run(d.v);else{if(d.v===H){newer=false;fresh()}draw()}}
w=ssWatch(location.pathname+(location.search?location.search+'&':'?')+'live=1',heard,function(){down=true;draw();run(null)});
window.addEventListener('offline',function(){down=true;draw()});
document.addEventListener('submit',function(e){if(e.target.matches&&e.target.matches('form.hanswer,form.ianswer'))sent=true},true)})();