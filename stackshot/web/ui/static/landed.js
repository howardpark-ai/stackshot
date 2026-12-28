(function(){var M=document.querySelector('main#top');if(!M||!window.fetch||!window.URLSearchParams)return;
@AGE@
function ago(s){return fa(s)}
function tick(){var n=Date.now()/1000;M.querySelectorAll('.lago[data-ts]').forEach(function(e){e.textContent=ago(n-(+e.getAttribute('data-ts')))})}
tick();setInterval(tick,30000);
function live(sec){return [].filter.call(sec.querySelectorAll('li.lrow'),function(x){return!x.classList.contains('lcleared')})}
function counts(){var n=live(M).length;
[].forEach.call(M.querySelectorAll('#new details.hscope'),function(g){var c=g.querySelector('summary h3 .count');if(c)c.textContent=String(live(g).length)});
var h=M.querySelector('#new h2.lsec .count');if(h)h.textContent=String(n);[].forEach.call(M.querySelectorAll('form.lmark'),function(a){a.hidden=!live(a.closest('details.hscope')||M).length})}
function mk(cls,look,action,key,label,aria){var f=document.createElement('form');f.className=cls;f.method='post';f.action=action;
var i=document.createElement('input');i.type='hidden';i.name='keys';i.value=key;var b=document.createElement('button');b.type='submit';b.className=look;b.textContent=label;b.setAttribute('aria-label',SST('js.closed.aria',{label:label,id:aria}));
f.appendChild(i);f.appendChild(b);return f}
function setState(li,cleared,ok){var act=li.querySelector('.ir-act');if(!act){act=document.createElement('div');act.className='ir-act';li.appendChild(act)}var old=act.querySelector('form, span.lgone'),k=li.getAttribute('data-key'),id=(li.querySelector('.ir-id')||{}).textContent||'';
li.classList.toggle('lcleared',cleared||ok===false);var nf;
if(ok===false){nf=document.createElement('span');nf.className='lgone';nf.textContent=SST('js.closed.not_restored')}
else{var R='@ROOT@',U='@ROOT@/landed/unclear',C='@ROOT@/landed/clear',m=/^(.*)\/landed\/(un)?clear$/.exec(old?old.getAttribute('action')||'':'');if(m&&m[1]!==R){U=m[1]+U.slice(R.length);C=m[1]+C.slice(R.length)}      /* a board's own form keeps its board's address (the page of several boards) */
if(cleared)nf=mk('lundo','b',U,k,SST('js.closed.undo'),id);
else nf=mk('lclear','b',C,k,SST('js.closed.clear'),id)}
if(old)old.replaceWith(nf);else act.insertBefore(nf,act.firstChild)}
document.addEventListener('submit',function(ev){var f=ev.target;if(!f||!f.matches||!f.matches('form.lclear,form.lundo,form.lmark'))return;
ev.preventDefault();var all=f.classList.contains('lmark'),undo=f.classList.contains('lundo'),li=f.closest('li.lrow'),inp=f.querySelector('input[name=keys]');
var lis=all?live(f.closest('details.hscope')||M):li?[li]:[];if(all)inp.value=lis.map(function(x){return x.getAttribute('data-key')}).join(',');
if(!inp.value||f.hasAttribute('data-pending')||lis.some(function(x){return x.hasAttribute('data-pending')}))return;
[].forEach.call(M.querySelectorAll('.lerr'),function(e){e.remove()});
var was=lis.map(function(x){return x.classList.contains('lcleared')});
function mark(on){lis.forEach(function(x){if(on)x.setAttribute('data-pending','');else x.removeAttribute('data-pending')});if(on)f.setAttribute('data-pending','');else f.removeAttribute('data-pending')}
function back(){mark(false);lis.forEach(function(x,i){setState(x,was[i],true)});counts();var e=document.createElement('span');e.className='lerr';e.setAttribute('role','alert');e.textContent=SST('js.closed.failed');
var h=f.isConnected?f.parentNode:(lis[0]&&lis[0].querySelector('.ir-act'));if(h)h.appendChild(e)}
mark(true);lis.forEach(function(x){setState(x,!undo,true)});counts();
fetch(f.action,{method:'POST',body:new URLSearchParams({keys:inp.value}),credentials:'same-origin',headers:{'Accept':'application/json'},redirect:'manual'}).then(function(r){if(!r.ok)throw 0;return r.json()}).then(function(d){
if(!d||!d.ok)throw 0;mark(false);if(undo&&!d.changed)lis.forEach(function(x){setState(x,false,false)});counts()
}).catch(back)},true)})();
