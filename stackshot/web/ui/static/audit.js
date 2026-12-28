(function(){var E=document.getElementById('audit');if(!E)return;
var T=E.querySelector('.a-txt'),N=document.getElementById('audit-now'),P=document.getElementById('audit-now-page'),G=[E.querySelector('.a-msg'),document.getElementById('audit-page-msg')].filter(Boolean),B=[N,P].filter(Boolean),Z=E.getAttribute('data-tz'),inflight=false,run=false,hold=0,mt=null;
var O={weekday:'short',year:'numeric',month:'short',day:'numeric',hour:'2-digit',minute:'2-digit',hourCycle:'h23'},F;try{F=new Intl.DateTimeFormat('en-US',Object.assign({timeZone:Z},O))}catch(e){F=new Intl.DateTimeFormat('en-US',O)}
function pt(ts){var o={};F.formatToParts(new Date(ts*1000)).forEach(function(p){o[p.type]=p.value});return o}
var WD=['Mon','Tue','Wed','Thu','Fri','Sat','Sun'],MO=['Jan','Feb','Mar','Apr','May','Jun','Jul','Aug','Sep','Oct','Nov','Dec'],GK=@GK@,NK=@NK@;
function ord(d){return d%100>=11&&d%100<=13?'date.ord.n':({1:'date.ord.1',2:'date.ord.2',3:'date.ord.3'})[d%10]||'date.ord.n'}
function when(ts){var p=pt(ts),k=p.year===pt(Date.now()/1000).year?'date.full':'date.full_year';return SST(k,{wd:SST('date.wd.'+WD.indexOf(p.weekday)),month:SST('date.mon.'+(MO.indexOf(p.month)+1)),day:SST('date.day',{n:+p.day,ord:SST(ord(+p.day))}),year:p.year,hm:p.hour+':'+p.minute})}
function clock(ts){var p=pt(ts),q=pt(Date.now()/1000);return p.year===q.year&&p.month===q.month&&p.day===q.day?p.hour+':'+p.minute:when(ts)}
function num(v){return typeof v==='number'&&isFinite(v)}
function sig(e){return [].map.call(e.childNodes,function(c){return c.nodeType===1?c.className+'|'+c.title+'|'+c.textContent:'#'+c.textContent}).join('\u0001')}
function sp(c,t,tip){var e=document.createElement('span');e.className=c;e.textContent=t;if(tip)e.title=tip;return e}
function btn(){B.forEach(function(b){b.disabled=run||inflight||Date.now()<hold;if(inflight)b.setAttribute('aria-busy','true');else b.removeAttribute('aria-busy')})}
function draw(d){if(!d.enabled){E.hidden=true;if(P)P.hidden=true;return}
var L=d.last,C=d.card,f=document.createDocumentFragment();run=!!d.running;
if(run)f.appendChild(sp('a-run',num(d.running_since)?SST('panel.audit.running_since',{at:clock(d.running_since)}):SST('panel.audit.running')));
else if(L&&L.finished==null)f.appendChild(sp('a-run a-bad',SST('panel.audit.unfinished')));
if(C&&C.groups&&C.groups.length){f.appendChild(sp('a-h',''));f.appendChild(sp('a-h',SST('panel.audit.h_audits')));f.appendChild(sp('a-h',SST('panel.audit.h_found')));
var why=C.note&&NK[C.note]==='unlogged'?SST('panel.audit.dash_help'):'';      // what a dash means is its explanation; any other note is a state and stays on the card
C.groups.forEach(function(g){var none=g.found===null;f.appendChild(sp('lbl',GK[g.name]?SST('panel.audit.group.'+GK[g.name]):g.name));f.appendChild(sp('val a-n',String(g.audits)));f.appendChild(sp('val a-n'+(g.found?' hit':'')+(none&&why?' a-none':''),none?'–':String(g.found),none?why:''))});
if(C.note&&NK[C.note]!=='unlogged')f.appendChild(sp('a-cn',NK[C.note]?SST('panel.audit.note.'+NK[C.note]):C.note))}
else{btn();E.hidden=false;if(P)P.hidden=false;return}
if(sig(f)!==sig(T)){if(T.replaceChildren)T.replaceChildren(f);else{T.textContent='';T.appendChild(f)}
document.dispatchEvent(new Event('stackshot:redrawn'))}
btn();E.hidden=false;if(P)P.hidden=false}
function refresh(){fetch('@ROOT@/audit/status',{cache:'no-store',credentials:'same-origin',headers:{'Accept':'application/json'}})
.then(function(r){if(r.status===404&&!r.redirected){E.hidden=true;return null}if(!r.ok||r.redirected)throw 0;return r.json()})
.then(function(d){if(d===null)return;if(!d||typeof d.enabled!=='boolean')throw 0;draw(d)}).catch(function(){})}
function say(t,warn){G.forEach(function(g){g.textContent=t;g.className=g.className.replace(/ ?warn/,'')+(warn?' warn':'')});clearTimeout(mt);mt=setTimeout(function(){G.forEach(function(g){g.textContent=''});hold=0;btn()},10000)}
function cue(){if(inflight||run)return;inflight=true;btn();
fetch('@ROOT@/audit/now',{method:'POST',cache:'no-store',credentials:'same-origin'})
.then(function(r){if(r.redirected||r.status===401)return[0,''];return r.text().then(function(t){return[r.status,t]})})
.then(function(a){var s=a[0],t=String(a[1]||'').trim().slice(0,200);
if(s===404){E.hidden=true;if(P)P.hidden=true;return}
if(s===202){hold=Date.now()+10000;say(t||SST('panel.audit.cued'),false)}
else if(s===409||s===503)say(t||SST('panel.audit.http',{n:s}),true);
else say(s?SST('panel.audit.cue_failed',{n:s}):SST('panel.audit.cue_signin'),true)})
.catch(function(){say(SST('panel.audit.unreachable'),true)})
.then(function(){inflight=false;btn();refresh()})}
B.forEach(function(b){b.addEventListener('click',function(){if(!b.disabled)cue()})});
document.addEventListener('stackshot:live',function(e){var a=e.detail.audit;if(a&&typeof a.enabled==='boolean')draw(a)});refresh()})();
