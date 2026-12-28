(function(){
var M=document.getElementById('aframe');if(!M)return;
var root=document.documentElement,framed=window.parent!==window;
function A(n){return M.getAttribute('data-'+n)||''}
function J(n,d){try{return JSON.parse(A(n))||d}catch(e){return d}}
var item=A('item'),since=A('drawn'),origins=J('origins',[]),msgs=J('msgs',{}),lines=J('lines',{}),quiet=A('quiet').split(' ');
var state=A('state'),first=state,was=state==='open'?A('ref'):'',typing=false,busy=false,mine=false,seq=0,last='',drafts={},bc=null,bcName='',watch=0;
function form(){return M.querySelector('form.hanswer')}
var at='',armed=0,down=0,eye=null,shown=null,covered=false,wide=window.innerWidth,gone=false;
function choices(){var f=form();return f?[].slice.call(f.querySelectorAll('button[name=choice]')):[]}
function hold(){var off=busy||performance.now()<armed;choices().forEach(function(b){b.disabled=off})}
function spot(){return choices().map(function(b){var r=b.getBoundingClientRect();return [r.left+window.scrollX,r.top+window.scrollY].map(Math.round)}).join(';')}
function arm(){armed=performance.now()+500;at=spot();hold();setTimeout(hold,510)}
// a height change inside the frame (a late font or picture) can put another button under the finger: buttons that moved are held off again. Asked on each resize and again as a press begins and lands
function stay(){if(spot()!==at)arm()}
function look(){if(eye)eye.disconnect();eye=null;shown=null;covered=false;var b=choices()[0];if(!b||!window.IntersectionObserver)return;
eye=new IntersectionObserver(function(es){var e=es[es.length-1];if(e.isVisible===undefined)return;var now=e.isIntersecting&&e.isVisible;covered=e.isIntersecting&&!e.isVisible;
if(now&&shown===false){arm();if(state==='open'&&M.querySelector('#afmsg .icovered'))say('','')}shown=now},{threshold:[0],trackVisibility:true,delay:100});eye.observe(b.parentNode)}
function box(f){return f&&f.querySelector('textarea')}
function isNote(t){return !!(t&&t.tagName==='TEXTAREA'&&M.contains(t))}
function up(m){origins.forEach(function(o){window.parent.postMessage(m,o)})}
function post(){if(!framed)return;var m={source:'stackshot',kind:'answer-frame',v:1,item:item,height:Math.ceil(document.body.getBoundingClientRect().height),state:state,typing:typing},s=JSON.stringify(m);
if(s===last)return;last=s;up(m)}
function to(s){state=s;M.setAttribute('data-state',s);post()}
function grow(t){if(!t)return;t.style.height='auto';t.style.height=(t.scrollHeight+t.offsetHeight-t.clientHeight)+'px'}
function picked(f){var p=f.querySelector('input[name=choice]:checked');return p?p.value:''}
function put(f,d){[].forEach.call(f.querySelectorAll('input[name=choice]'),function(i){i.checked=i.value===d.pick});f._was=picked(f);
var t=box(f);if(t&&t.value!==d.note){t.value=String(d.note||'');grow(t)}if(window.ssCards)ssCards.sync(f);unfold(f)}
function unfold(f){var d=M.querySelector('#afbody .hdraft details');if(d&&picked(f))d.open=true}
function keep(){var f=form();if(f&&A('ref'))drafts[A('ref')]={pick:picked(f),note:box(f).value}}
function say(cls,text){var m=M.querySelector('#afmsg');m.textContent='';if(text){var p=document.createElement('p');p.className='isent '+cls;p.textContent=text;m.appendChild(p)}post()}
function lock(on){var f=form();busy=on;if(!f)return;var b=f.querySelector('button[name=act]');
if(on)f.setAttribute('aria-busy','true');else f.removeAttribute('aria-busy');
[].forEach.call(f.querySelectorAll('input[name=choice],button'),function(x){x.disabled=on});box(f).readOnly=on;
if(b){if(on)b.setAttribute('aria-busy','true');else b.removeAttribute('aria-busy')}
if(!on){arm();if(window.ssCards)ssCards.sync(f)}}
function tell(m){if(bc)try{bc.postMessage(m)}catch(e){}}
function share(){var f=form();if(f&&state==='open'&&!busy)tell({k:'edit',ref:A('ref'),pick:picked(f),note:box(f).value})}
function join(){var n=A('chan');if(n===bcName||!window.BroadcastChannel)return;if(bc)bc.close();bc=null;bcName=n;if(!n)return;
bc=new BroadcastChannel('stackshot-answer-frame:'+n);bc.onmessage=heard}
function hello(){if(state==='open')tell({k:'hello',ref:A('ref')})}
function heard(e){var d=e.data||{},f=form();if(!f||d.ref!==A('ref'))return;
if(d.k==='hello'){if(busy&&mine)tell({k:'sending',ref:d.ref,pick:picked(f),note:box(f).value});else if(picked(f)||box(f).value)share();return}
if(d.k==='edit'){if(state==='open'&&!busy){put(f,d);post()}return}
if(d.k==='sending'){if(state!=='open')return;put(f,d);say('','');lock(true);mine=false;to('sending');clearTimeout(watch);watch=setTimeout(release,75000);return}
if(d.k==='done'){clearTimeout(watch);finish(d.ref,d)}
if(d.k==='gone'){clearTimeout(watch);release()}}
function release(){if(state!=='sending'||mine)return;lock(false);to('open');refresh()}
function load(){var u=new URL(location.href);if(was||first!=='answered')u.searchParams.set('since',since);else u.searchParams.delete('since');if(was)u.searchParams.set('was',was);else u.searchParams.delete('was');
return fetch(u.href,{credentials:'same-origin',cache:'no-store',headers:{'Accept':'text/html'}}).then(function(r){if(r.redirected||r.status===401)return null;if(r.status!==200&&r.status!==404)throw 0;return r.text()})
.then(function(t){var n=t===null?null:new DOMParser().parseFromString(t,'text/html').getElementById('aframe');if(!n)return out();if(n.getAttribute('data-item')!==item)throw 0;return n})}
function out(){var n=document.createElement('main'),b=document.createElement('div'),p=document.createElement('p'),q=document.createElement('p'),a=document.createElement('a');n.setAttribute('data-state','signed_out');n.setAttribute('data-item',item);n.setAttribute('data-href',A('href'));b.id='afbody';
p.className='afline';p.textContent=lines.signed_out||'';q.className='aflink';a.href=A('href');a.target='_blank';a.rel='noopener';a.textContent=lines.signed_out_link||'';q.appendChild(a);b.appendChild(p);b.appendChild(q);n.appendChild(b);return n}
function show(n){var next=n.getAttribute('data-state'),ref=n.getAttribute('data-ref'),f=form();
if(state==='signed_out'&&next!==state){if(!was&&first!=='closed'){location.reload();return}M.querySelector('#afmsg').textContent=''}
if(next==='open'&&state==='open'&&ref===A('ref')&&f){var a=f.querySelector('input[name=token]'),b=n.querySelector('input[name=token]');if(a&&b)a.value=b.value;return}
keep();M.querySelector('#afbody').innerHTML=n.querySelector('#afbody').innerHTML;
['ref','chan','href'].forEach(function(k){M.setAttribute('data-'+k,n.getAttribute('data-'+k)||'')});
state=next;M.setAttribute('data-state',next);busy=false;
if(next==='open'){if(!was){was=ref;since=n.getAttribute('data-drawn')}f=form();if(f&&drafts[ref])put(f,drafts[ref]);grow(box(f))}
arm();look();join();document.dispatchEvent(new Event('stackshot:swapped'));typing=isNote(document.activeElement);post();hello()}
function refresh(){if(busy)return Promise.resolve();var s=++seq;return load().then(function(n){if(s===seq&&!busy){var before=state;show(n);return before!==state?state:''}},function(){})}
function fall(code){var s=code==='decision'?'answered':code==='stale'||code==='stalenote'?'changed':'closed',b=M.querySelector('#afbody');b.textContent='';
var p=document.createElement('p');p.className='afline';p.textContent=lines[s]||'';b.appendChild(p);
if(s!=='answered'){var q=document.createElement('p');q.className='aflink';var a=document.createElement('a');a.href=A('href');a.target='_blank';a.rel='noopener';a.textContent=lines.link||'';q.appendChild(a);b.appendChild(q)}
to(s)}
function finish(ref,res){if(ref!==A('ref')||!form())return;
if(res.why){lock(false);to('open');say('warn',res.lost?res.why:SST('js.answer.nothing_sent',{why:res.why}));
refresh().then(function(s){if(s&&s!=='open'&&s!=='signed_out')say('','')});return}
var m=msgs[res.code]||['warn',''];
if(quiet.indexOf(res.code)>=0){lock(false);to('open');say(m[0],m[1]);return}
delete drafts[ref];var s=++seq;
load().then(function(n){if(s!==seq)return;var f=form();if(f){box(f).value='';put(f,{pick:'',note:''})}lock(false);show(n);delete drafts[ref];say(m[0],m[1])},
function(){if(s!==seq)return;busy=false;say(m[0],res.code==='decision'?'':m[1]);fall(res.code)})}
function send(f,submitter){var ref=A('ref'),data=new URLSearchParams(new FormData(f)),choice=submitter&&submitter.name==='choice'?submitter.value:picked(f),ctl=window.AbortController?new AbortController():null,timer=ctl&&setTimeout(function(){ctl.abort()},60000);
if(!choice&&!box(f).value.trim())return;
if(choice)data.set('choice',choice);data.set('act','answer');seq++;say('','');tell({k:'sending',ref:ref,pick:choice,note:box(f).value});mine=true;lock(true);to('sending');
fetch(f.getAttribute('action'),{method:'POST',body:data,credentials:'same-origin',cache:'no-store',headers:{'Accept':'application/json'},signal:ctl?ctl.signal:undefined})
.then(function(r){return r.text().then(function(t){var j=null;try{j=JSON.parse(t)}catch(e){}if(r.ok&&j&&typeof j.sent==='string')return {code:j.sent};
if(r.status>=500)return {why:SST('js.brief.unsure'),lost:1};
t=String(t||'').replace(/\s+/g,' ').trim();return {why:!r.ok&&t&&t.length<400&&!/^</.test(t)?t:SST('js.answer.bad_reply',{what:r.ok?SST('js.answer.unexpected_page'):r.status})}})}).catch(function(){return {why:SST('js.brief.unsure'),lost:1}})
.then(function(res){clearTimeout(timer);mine=false;tell({k:'done',ref:ref,code:res.code,why:res.why,lost:res.lost});finish(ref,res)})}
// the parent hears nothing of a touch on another origin until the finger lifts, so it is told at once that one began and can hold this frame still
document.addEventListener('pointerdown',function(){stay();down=performance.now();if(framed)up({source:'stackshot',kind:'answer-frame',v:1,item:item,event:'pressed'})},true);
document.addEventListener('click',function(e){var t=e.target;if(!t||!t.closest||!t.closest('form.hanswer button[name=choice]'))return;
stay();if(performance.now()<armed||(e.detail>0&&down<armed)){e.preventDefault();return}
if(covered){e.preventDefault();say('warn icovered',lines.covered)}},true);
document.addEventListener('submit',function(e){var f=e.target;if(f!==form())return;e.preventDefault();if(!busy&&state==='open')send(f,e.submitter)});
document.addEventListener('input',function(e){if(!M.contains(e.target))return;if(isNote(e.target))grow(e.target);share();post()});
document.addEventListener('click',function(e){var t=e.target;if(t&&t.matches&&t.matches('form.hanswer input[name=choice]')){unfold(form());share();post()}});
function focus(on){if(typing!==on){typing=on;post()}}
document.addEventListener('focusin',function(e){focus(isNote(e.target))});
document.addEventListener('focusout',function(e){if(isNote(e.target))focus(false)});
window.addEventListener('message',function(e){if(!framed||e.source!==window.parent||origins.indexOf(e.origin)<0)return;
var d=e.data;if(!d||typeof d!=='object'||typeof d.source!=='string'||d.kind!=='answer-frame'||d.v!==1)return;
if(d['do']==='refresh')refresh();else if(d['do']==='theme'&&(d.theme==='dark'||d.theme==='light')){root.setAttribute('data-theme',d.theme);post()}});
function back(){if(state==='signed_out'&&document.visibilityState!=='hidden')refresh()}
window.addEventListener('focus',back);document.addEventListener('visibilitychange',back);window.addEventListener('pageshow',function(e){if(e.persisted){arm();back()}});
window.addEventListener('pagehide',function(){if(busy&&mine)tell({k:'gone',ref:A('ref')})});
window.addEventListener('resize',function(){if(window.innerWidth!==wide){wide=window.innerWidth;arm()}grow(box(form()));post()});
document.addEventListener('toggle',post,true);window.addEventListener('load',post);if(document.fonts&&document.fonts.ready)document.fonts.ready.then(post);
if(window.ResizeObserver)new ResizeObserver(function(){if(!document.body.getBoundingClientRect().width)gone=true;else if(gone){gone=false;arm()}stay();post()}).observe(document.body);
arm();look();grow(box(form()));join();post();hello()})();
