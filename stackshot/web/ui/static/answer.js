(function(){if(!window.fetch||!window.URLSearchParams)return;
@LEFT@
function pageScope(k){var q=new URLSearchParams(location.search),v=(q.has('sent')&&!/^\/projects\//.test(location.pathname)?q.getAll('scope'):q.getAll('board')).join(',');return /^[a-z0-9,-]+$/.test(v)?k+v:''}
function btns(F,on){[].forEach.call(F.querySelectorAll('button'),function(b){b.disabled=!on})}
function held(F){var p=F.querySelector('input[name=choice]:checked'),t=F.querySelector('textarea');return JSON.stringify([p?p.value:'',t?t.value:'',F._ids?F._ids():''])}
var N=window.ssSends||(window.ssSends={});      // sends per form address, the panel's counted too (ui/brief_assets.py post): a late reply counts only while its own send is the newest
document.addEventListener('submit',function(ev){var F=ev.target,s=ev.submitter;if(!F||!F.matches||!F.matches('form.ianswer,form.hanswer')||ev.defaultPrevented||s===undefined)return;ev.preventDefault();if(F.hasAttribute('aria-busy'))return;
var E=F.querySelector('.aerr'),S=s,L=s?s.innerHTML:'',C=F.closest('[id^="task-"]')||F,d=new FormData(F),BR=window.ssBrief;if(s&&s.name)d.append(s.name,s.value);if(F._ids){var fi=F._ids();if(fi)d.append('files',fi)}
btns(F,false);F.setAttribute('aria-busy','true');C.setAttribute('data-sending','');if(s){s.setAttribute('aria-busy','true')}if(E){E.textContent=SST('js.send.sending');E.hidden=false}      // the button keeps its label and width: the words are on the message line
function replied(ok,lost){if(left())return;try{var t=F;if(t.isConnected===false)t=[].filter.call(document.querySelectorAll('form.hanswer'),function(x){return x.getAttribute('action')===F.getAttribute('action')})[0]||t;t.dispatchEvent(new CustomEvent('stackshot:replied',{bubbles:true,detail:{ok:!!ok,lost:!!lost}}))}catch(e){}}      // this send is over, answered or not: the brief's script releases the row, and drops its stored marker when a reply came (ui/brief_assets.py); a row drawn again while it was under way hears it on its new form
function fail(t,lost){replied(0,lost);btns(F,true);F.removeAttribute('aria-busy');C.removeAttribute('data-sending');F._sent=0;if(S){S.removeAttribute('aria-busy');S.innerHTML=L}if(E){E.textContent=lost?SST('js.brief.unsure'):SST('js.answer.nothing_sent',{why:t});E.hidden=false}if(window.ssCards)ssCards.sync(F)}
var A=F.getAttribute('action'),n=N[A]=(N[A]||0)+1,H=held(F),late=false,tm=setTimeout(function(){late=true;fail('',1)},29000);function got(){clearTimeout(tm)}      // a second before the brief's own limit (ui/brief_assets.py LIMIT), so one of the two speaks
fetch(F.action,{method:'POST',body:new URLSearchParams(d),credentials:'same-origin',headers:{'Accept':'application/json'}}).then(function(r){
return r.text().then(function(t){got();var j=null;try{j=JSON.parse(t)}catch(e){}
var ok=r.ok&&j&&typeof j.sent==='string';
if(left()){if(ok&&N[A]===n&&F.matches('form.hanswer')&&BR&&BR.row)BR.row(F,j.sent);return}      // the page was left: its own brief script only ends the draft of a recorded send
if(late){if(!ok||!/^(decision|comment|done|donenote|stepreply|stalenote|closednote|partdone)$/.test(j.sent)||N[A]!==n)return;if(held(F)!==H){replied(1);if(E){E.textContent=SST('js.brief.sent');E.hidden=false}return}}
if(ok){if(E)E.hidden=true;if(F.matches('form.hanswer')&&window.ssBrief&&ssBrief.row){if(F._att)F._att.clear();replied(1);F.removeAttribute('aria-busy');C.removeAttribute('data-sending');if(S){S.removeAttribute('aria-busy');S.innerHTML=L}if(ssBrief.row(F,j.sent))return}      // a row of a page that has the brief's script is marked sent where it stands: the address, the scroll and the open panel stay as they are
var bb=F.getAttribute('data-board'),m2=/\/items\/([^\/]+)\/answer$/.exec(F.getAttribute('action')||''),to=bb&&m2?location.pathname+'?sent='+encodeURIComponent(j.sent)+'&item='+encodeURIComponent(m2[1])+'&board='+encodeURIComponent(bb)+pageScope('&scope='):typeof j.to==='string'?j.to:F.getAttribute('action').replace(/\/answer$/,'')+'?sent='+encodeURIComponent(j.sent);if(/^\/(?!\/)/.test(to)){replied(1);location.replace(to);return}}
if(r.status>=500)return fail('',1);
t=String(t||'').replace(/\s+/g,' ').trim();if(!r.ok&&t&&t.length<400&&!/^</.test(t))return fail(t);
fail(SST('js.answer.bad_reply',{what:r.ok?SST('js.answer.unexpected_page'):r.status}))})
}).catch(function(){got();if(!late)fail('',1)})})})();
