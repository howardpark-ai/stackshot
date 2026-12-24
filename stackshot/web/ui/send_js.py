"""send_js.py: the one script that tags every send from a page with the surface it came from, and reports a send that failed with no reply from the answer route (web/send_log.py).

It wraps `fetch`, so it covers whatever script sends (the home rows' and item page's, the panel's, the answer frame's) with no line in any of them: a POST to `.../items/<key>/answer`
gets the headers X-Send-Surface, X-Send-App and X-Send-Attempt. The surface is read off where the submitted form stands in the page, so a form moved or reused elsewhere is named for where it is
(in the answer frame, `?surface=<name>` of the frame's address names it instead).

A reply with X-Send-Logged was logged by the server. Anything else the page would call a failure is POSTed to `.../items/<key>/send-report`: no network, no reply in a minute, an error status or a page
in place of the reply, a press that sent nothing, an error thrown while sending. A report that cannot be delivered is kept in this browser (10 at most), tried again when a page loads or the network
returns, and dropped after 5 tries. It waits for nothing and changes nothing the page's own script gets.

A press that sends nothing by design is also said on the form's message line (`.aerr`) and reported with its reason: a greyed Send (tapped, or Ctrl+Enter, `window.ssSend.off`), a second press within 8 s (`ssSend.say`),
and a row whose send token could not be read (`ssSend.report`). A greyed Send takes no press of its own (ui/render_css.py lets it fall through), so the tap is read off the form by where it landed."""

# `left()`, for a script that sends: true once a shell has dropped the fragment the script ran in (ui/fragment.py), so a reply that arrives then changes nothing on the page shown next.
# A full page (opened directly, or framed) has no fragment and is never left.
LEFT_JS = "var PG=document.querySelector('[data-ss-fragment]');function left(){return !!PG&&!PG.isConnected}"

SEND_JS = r"""<script>(function(){if(!window.fetch||!window.Promise||!window.URLSearchParams||!window.Headers||!window.URL)return;
var raw=window.fetch,RX=/\/items\/[^\/?#]+\/answer$/,STORE='ss-send-reports',LIMIT=60000,TRIES=5,FROM={},ONCE='ss-send-once',mem={},now=null;
raw=raw.ssRaw||raw;      // a fragment's shell runs this again on each swap, the last run's listeners gone (ui/fragment.py BOOT): take its wrapper's place, since left inside it would relabel every send 'unknown'
function path(u){try{return new URL(String(u),location.href).pathname}catch(e){return ''}}
function framedBy(){try{var v=new URLSearchParams(location.search).get('surface')||'';return /^[a-z][a-z0-9-]{0,31}$/.test(v)?v:'answer-frame'}catch(e){return 'answer-frame'}}      // a site that frames the answer block may name its own screen
function surface(f,d){function at(s){return !!(f.closest&&f.closest(s))}
var s=at('#aframe')?framedBy():at('#brief')?'panel':at('#brief-page')?'brief-page':f.matches('form.hanswer')?'home-card':'item-page';
return f._cvPick&&d&&d.get('choice')===f._cvPick?s+'-canvas':s}      // the option sent is the one picked in a canvas (ui/canvas.py FIT_JS)
function app(){try{return (window.matchMedia&&matchMedia('(display-mode: standalone)').matches)||(window.navigator&&navigator.standalone===true)?'standalone':'browser'}catch(e){return 'browser'}}
function facts(d){function g(k){try{return String(d.get(k)||'')}catch(e){return ''}}return {act:g('act'),picked:g('choice')?'1':'',noted:g('text').trim()||g('files')?'1':''}}      // which fields were filled, never what was in them
function attempt(url,from,data){var a=facts(data);a.url=String(url);a.surface=from;a.app=app();a.attempt=Math.random().toString(36).slice(2,10);return a}
// one id per thing sent: a send that got no reply keeps its id, so sending the same again is known to the server, which records it once (web/send_once.py). A real reply ends the id
function marks(){try{return JSON.parse(sessionStorage.getItem(ONCE))||{}}catch(e){return mem}}
function mark(m){mem=m;try{sessionStorage.setItem(ONCE,JSON.stringify(m))}catch(e){}}
function idOf(url,body){if(!(body instanceof URLSearchParams))return null;var s=JSON.stringify(['choice','text','act','ref','files'].map(function(k){return body.getAll(k)})),h=5381,i;for(i=0;i<s.length;i++)h=(h*33^s.charCodeAt(i))>>>0;
var k=path(url)+' '+h+' '+s.length,m=marks(),now=Date.now();Object.keys(m).forEach(function(x){if(now-m[x][1]>3600000)delete m[x]});if(!m[k])m[k]=[Math.random().toString(36).slice(2,12)+Math.random().toString(36).slice(2,12),now];mark(m);return {key:k,id:m[k][0]}}
function forget(k){var m=marks();delete m[k];mark(m)}
function kept(){try{return JSON.parse(localStorage.getItem(STORE))||[]}catch(e){return []}}
function keep(l){try{if(l.length)localStorage.setItem(STORE,JSON.stringify(l.slice(-10)));else localStorage.removeItem(STORE)}catch(e){}}
function deliver(q){var b=new URLSearchParams(q.d);b.set('ago',String(Math.max(0,Math.round((Date.now()-q.t)/1000))));
try{raw.call(window,q.u,{method:'POST',body:b,credentials:'same-origin',cache:'no-store',keepalive:true}).then(function(r){
if(r.status===204||r.status===404||r.status===413)keep(kept().filter(function(x){return x.d.attempt!==q.d.attempt}))},function(){})}catch(e){}}
function flush(){var l=kept().filter(function(q){return q&&q.d&&q.n<TRIES});l.forEach(function(q){q.n++});keep(l);l.forEach(deliver)}
function report(a,reason,status){try{var q={u:a.url.replace(/\/answer$/,'/send-report'),t:Date.now(),n:1,
d:{attempt:a.attempt,surface:a.surface,app:a.app,reason:reason,status:String(status||0),act:a.act,picked:a.picked,noted:a.noted}};keep(kept().concat([q]));deliver(q)}catch(e){}}
function watch(a,p){var over=false,t=setTimeout(function(){end('timeout')},LIMIT);
function end(why,status){if(over)return;over=true;clearTimeout(t);if(why)report(a,why,status)}
p.then(function(r){if(r.headers.get('X-Send-Logged'))return end('');if(!r.ok)return end('http',r.status);
r.clone().text().then(function(x){var ok=false;try{ok=typeof JSON.parse(x).sent==='string'}catch(e){}end(ok?'':'bad-reply',r.status)},function(){end('bad-reply',r.status)})},
function(e){end(e&&e.name==='AbortError'?'timeout':'network')})}
window.fetch=function(u,o){if(!o||o.method!=='POST'||!RX.test(path(u)))return raw.apply(window,arguments);
var a=null,opts=o,one=null;
try{a=attempt(u,FROM[path(u)]||'unknown',o.body);var h=new Headers(o.headers||{});h.set('X-Send-Surface',a.surface);h.set('X-Send-App',a.app);h.set('X-Send-Attempt',a.attempt);one=idOf(u,o.body);if(one)h.set('X-Send-Once',one.id);
opts=Object.assign({},o,{headers:h})}catch(e){}      // a send is never lost to its own label
if(now)now.sent=true;
var p=raw.call(window,u,opts);if(one)p.then(function(r){if(r.status<500&&(!r.ok||/json/.test(r.headers.get('content-type')||'')))forget(one.key)},function(){});if(a)watch(a,p);return p};window.fetch.ssRaw=raw;
// a press: its surface is noted for the send that follows. A press the page took over (preventDefault) that sends nothing, or throws, is reported, unless the page means to swallow it:
// a send under way, files still uploading (ui/attach.py), a second press on a row within 8 s (ui/render_js.py _HOME_JS). Read here, before those handlers run
window.addEventListener('submit',function(e){var f=e.target,to=f&&f.getAttribute&&f.getAttribute('action');if(!to||!RX.test(path(to)))return;
var data=null;try{data=new FormData(f)}catch(x){}var from=surface(f,data);FROM[path(to)]=from;
var me={sent:false,quiet:f.hasAttribute('aria-busy')||!!f._up||(f.matches('form.hanswer')&&!!f._sent&&Date.now()-f._sent<8000),a:attempt(to,from,data)};now=me;
setTimeout(function(){if(now===me)now=null;if(!me.sent&&!me.quiet&&e.defaultPrevented)report(me.a,'not-sent')},0)},true);
window.addEventListener('error',function(e){if(!now||now.sent)return;now.sent=true;var n=String(e&&e.error&&e.error.name||'').replace(/[^A-Za-z]/g,'').slice(0,40);report(now.a,n?'exception:'+n:'exception')});
function why(f,b){var s=b.getAttribute('data-spent'),k=f.querySelector('input[name=token]');
return f.hasAttribute('aria-busy')||s==='lock'?'busy':f._up?'uploading':s?'spent':!k||!k.value?'no-token':f.hasAttribute('data-step')||!f.querySelector('input[name=choice]')?'no-note':'empty'}
var SAY={empty:function(){return SST('js.send.empty')},'no-note':function(){return SST('js.send.no_note')},uploading:function(){return SST('js.send.uploading')},busy:function(){return SST('js.send.busy')},
spent:function(){return SST('js.send.spent')},repeat:function(){return SST('js.send.repeat')},'no-token':function(){return SST('js.send.no_token')}};
function sent(f,r,act){var d=null;try{d=new FormData(f)}catch(x){}var a=attempt(f.getAttribute('action'),surface(f,d),d);if(act)a.act=act;report(a,r)}
function hush(f){var E=f&&f.querySelector&&f.querySelector('.aerr');if(E&&E._told){if(E.textContent===E._told){E.hidden=true;E.textContent=''}E._told=''}}
function say(f,r,act){if(now)now.quiet=true;var E=f.querySelector('.aerr');
if(E&&!E.querySelector('.bdismiss')){E._told=E.textContent=SAY[r]();E.hidden=false;clearTimeout(E._off);E._off=setTimeout(function(){hush(f)},8000)}      // a line with its own Dismiss (the brief's, about a draft) stays: it is what the press is told
sent(f,r,act)}
function at(e,x,p){var r=x.getBoundingClientRect();return r.width&&e.clientX>=r.left-p&&e.clientX<=r.right+p&&e.clientY>=r.top-p&&e.clientY<=r.bottom+p}
function off(e){var f=e.target&&e.target.closest&&e.target.closest('form.hanswer,form.ianswer');
if(!f){var c=[].filter.call(document.querySelectorAll('[data-sending]'),function(x){return at(e,x,0)})[0];      // a card with a send under way takes no press at all ([data-sending], ui/render_css.py): the tap lands under it
f=c&&(c.matches('form')?c:c.querySelector('form.hanswer,form.ianswer'))}if(!f)return null;
return [].filter.call(f.querySelectorAll('button[name=act]:disabled'),function(b){return at(e,b,b.classList.contains('sendbtn')?7:0)})[0]||null}      // 7: the arrow's wider press area (ui/render_css.py)
var down=null;document.addEventListener('pointerdown',function(e){down=off(e)},true);
document.addEventListener('pointerup',function(e){var b=e.button===0&&off(e);if(b&&b===down)say(b.form,why(b.form,b),b.value)},true);      // pointer events: a tap on plain ground brings no click on every phone
['input','change'].forEach(function(n){document.addEventListener(n,function(e){hush(e.target&&e.target.form)},true)});
window.ssSend={off:function(f,b){say(f,why(f,b),b.value)},say:say,report:sent};
window.addEventListener('online',flush);flush()})();</script>"""
