(function(){var box=document.getElementById('rn-body'),note=document.getElementById('rn-note'),res=document.getElementById('rn-result'),TZ=@TZ@,last=+box.getAttribute('data-ts')||0,busy=false,gone=false,shown=null,V=box.getAttribute('data-v')||'',skew=(+box.getAttribute('data-now')||Date.now()/1000)-Date.now()/1000,W=null;
function hm(t){try{return new Intl.DateTimeFormat('en-GB',{hour:'2-digit',minute:'2-digit',timeZone:TZ}).format(new Date(t*1000))}catch(e){return new Date(t*1000).toTimeString().slice(0,5)}}
function bad(why){if(why==='login'||!last||Date.now()/1000-last>600)box.setAttribute('data-stale','1');else box.removeAttribute('data-stale');note.textContent=why==='login'?SST('js.runners.stale_login'):SST('js.runners.stale_since',{time:hm(last),tz:@TZ_ABBR@});note.className='rstale-js on'}
function mark(d){last=d.ts;box.setAttribute('data-ts',d.ts);if(d.stale)box.setAttribute('data-stale','1');else box.removeAttribute('data-stale');note.className='rstale-js'}
function dr(s){s=Math.max(0,Math.floor(s));if(s<60)return SST('js.runners.dur_s',{n:s});var m=Math.floor(s/60);return m<60?SST('js.runners.dur_m',{n:m}):SST('js.runners.dur_hm',{h:Math.floor(m/60),m:('0'+m%60).slice(-2)})}
function count(){var n=Date.now()/1000+skew;box.querySelectorAll('[data-since]').forEach(function(e){var s=n-e.getAttribute('data-since'),t=dr(s);if(e.textContent!==t)e.textContent=t;if(s>=5&&e.parentNode.className==='rago')e.parentNode.hidden=false})}
function live(d){skew=d.now-Date.now()/1000;if(d.v!==V){load();return}var moved=d.ts!==last;mark(d);var p=box.querySelector('.rasof');if(moved&&p&&d.asof){var x=document.createElement('div');x.innerHTML=d.asof;p.parentNode.replaceChild(x.firstChild,p);count()}}
function load(){if(busy||gone)return;busy=true;var ac=window.AbortController?new AbortController():null,tm=setTimeout(function(){if(ac)ac.abort();busy=false},15000);
fetch('@RUNNERS_JSON@',{cache:'no-store',credentials:'same-origin',headers:{'Accept':'application/json'},signal:ac?ac.signal:undefined})
.then(function(r){if(r.status===401)throw 'login';if(!r.ok)throw 'http';if((r.headers.get('content-type')||'').indexOf('json')<0)throw 'login';return r.json()})
.then(function(d){if(d.html!==shown){var y=window.scrollY;box.innerHTML=d.html;shown=d.html;if(document.dispatchEvent)document.dispatchEvent(new Event('stackshot:redrawn'));if(window.scrollY!==y)window.scrollTo(0,y)}V=d.v;mark(d);count()})
.catch(function(e){if(e==='login'){gone=true;if(W)W.stop()}bad(e==='login'?'login':'net')}).then(function(){clearTimeout(tm);busy=false})}
function show(t,ok){res.textContent=t;res.className=t?(ok?'ok':'err'):''}
document.addEventListener('submit',function(e){var f=e.target;if(!f.classList||!f.classList.contains('mact'))return;e.preventDefault();
var b=f.querySelector('button'),was=b.textContent,off=f.elements['act'].value==='off',ac=window.AbortController?new AbortController():null,tm=setTimeout(function(){if(ac)ac.abort()},150000);
b.disabled=true;b.textContent=SST(off?'js.runners.disabling':'js.runners.enabling');show('',true);
fetch(f.getAttribute('action'),{method:'POST',credentials:'same-origin',headers:{'Accept':'application/json','Content-Type':'application/x-www-form-urlencoded'},body:new URLSearchParams(new FormData(f)).toString(),signal:ac?ac.signal:undefined})
.then(function(r){return r.text().then(function(t){var d=null;try{d=JSON.parse(t)}catch(x){}return {ok:!!(r.ok&&d&&d.ok),text:d&&d.text?d.text:(t||SST('js.runners.failed',{status:r.status}))}})})
.catch(function(){return {ok:false,text:SST('js.runners.no_answer')}})
.then(function(o){clearTimeout(tm);show(o.text,o.ok);b.disabled=false;b.textContent=was;busy=false;load()})});
function line(t){if(!t||!t.closest||t.closest('a,button,input,select,label,form,.xp'))return null;var r=t.closest('.rtab tbody tr');return r&&r.querySelector('.rmb')}
var was=null;      // the popup open when the finger went down: the popup script has closed it by the click, so that line is not opened again
document.addEventListener('pointerdown',function(e){var b=line(e.target);was=b&&b.getAttribute('aria-expanded')==='true'?b.id:null},true);
document.addEventListener('click',function(e){var b=line(e.target);if(b&&b.id!==was&&!String(window.getSelection?window.getSelection():'')){b.click();b.focus({preventScroll:true})}was=null});      // focused as a tap on the name would: else a finger's tap, which takes the focus off the name it last tapped, has the popup script close what just opened
W=ssWatch('@LIVE@',live,function(){load()});count();
setInterval(function(){if(!document.hidden)count()},1000);document.addEventListener('visibilitychange',function(){if(!document.hidden)count()})})();
