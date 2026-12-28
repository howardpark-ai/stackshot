(function(){var P=document.getElementById('panel'),L=document.getElementById('panel-live'),M=document.getElementById('panel-menu');
if(!P||!M||!window.fetch)return;
var DEF=__DEF__,URL='@ROOT@/prefs/panel-order',drag=null,cur=null,line=null,lastDrag=0,busy=false,next=null;
function secs(){return [].slice.call(P.children).filter(function(e){return e.tagName==='SECTION'&&DEF.indexOf(e.id)>=0})}
function order(){return secs().map(function(e){return e.id})}
function grip(id){return P.querySelector('.pgrip[data-sec="'+id+'"]')}
function label(id){var g=grip(id);return g?g.getAttribute('data-label'):id}
function say(t){if(!L)return;L.textContent='';setTimeout(function(){L.textContent=t},40)}
function place(id,to){var l=secs(),el=document.getElementById(id),i=l.indexOf(el);if(i<0)return false;l.splice(i,1);to=Math.max(0,Math.min(l.length,to));if(to===i)return false;
if(to<l.length)P.insertBefore(el,l[to]);else{var z=l[l.length-1];P.insertBefore(el,z?z.nextSibling:M)}return true}
function save(b){next=b;if(!busy)flush()}
function flush(){var b=next;next=null;if(!b)return;busy=true;
fetch(URL,{method:'POST',credentials:'same-origin',cache:'no-store',headers:{'Content-Type':'application/json','Accept':'application/json'},body:JSON.stringify(b)})
.then(function(r){if(!r.ok)throw r.status;return r.json()})
.then(null,function(e){say(SST(e===403||e===401?'panel.order_signin':'panel.order_failed'))})
.then(function(){busy=false;flush()})}
function moved(id,refocus){var o=order();say(SST('panel.moved',{label:label(id),pos:o.indexOf(id)+1,n:o.length}));save({order:o});
if(refocus){var g=grip(id);if(g)g.focus()}}
function act(id,a){var o=order(),i=o.indexOf(id),n=o.length;if(i<0)return;var to=a==='up'?i-1:a==='down'?i+1:a==='top'?0:n-1;if(to<0||to>=n)return;if(place(id,to))moved(id,true)}
function closeMenu(back){if(M.hidden)return;M.hidden=true;if(cur){cur.setAttribute('aria-expanded','false');if(back)cur.focus()}cur=null}
function items(){return [].slice.call(M.querySelectorAll('.pmi')).filter(function(b){return !b.disabled})}
function openMenu(g){var id=g.getAttribute('data-sec'),o=order(),i=o.indexOf(id),n=o.length;
[].forEach.call(M.querySelectorAll('.pmi'),function(b){var a=b.getAttribute('data-act');b.disabled=(a==='up'||a==='top')?i<=0:i>=n-1});
M.setAttribute('data-for',id);M.setAttribute('aria-label',SST('panel.move_for',{label:label(id)}));M.hidden=false;g.setAttribute('aria-expanded','true');cur=g;
var pr=P.getBoundingClientRect(),gr=g.getBoundingClientRect(),h=M.offsetHeight,top=gr.bottom-pr.top+P.scrollTop+4;
if(gr.bottom+4+h>pr.bottom&&gr.top-4-h>pr.top)top=gr.top-pr.top+P.scrollTop-h-4;
M.style.top=Math.max(0,top)+'px';var f=items()[0];if(f)f.focus()}
P.addEventListener('click',function(e){var g=e.target.closest&&e.target.closest('.pgrip');
if(g){e.preventDefault();e.stopPropagation();if(Date.now()-lastDrag<400)return;if(cur===g)closeMenu(true);else openMenu(g);return}
var b=e.target.closest&&e.target.closest('.pmi');
if(b&&!b.disabled){var id=M.getAttribute('data-for'),a=b.getAttribute('data-act');closeMenu(false);act(id,a);return}});
M.addEventListener('keydown',function(e){var k=e.key,l=items(),i=l.indexOf(document.activeElement);
if(k==='Escape'){e.preventDefault();e.stopPropagation();closeMenu(true)}
else if(k==='ArrowDown'){e.preventDefault();if(l.length)l[(i+1)%l.length].focus()}
else if(k==='ArrowUp'){e.preventDefault();if(l.length)l[(i<=0?l.length:i)-1].focus()}
else if(k==='Home'){e.preventDefault();if(l[0])l[0].focus()}
else if(k==='End'){e.preventDefault();if(l.length)l[l.length-1].focus()}
else if(k==='Tab')closeMenu(true)});
document.addEventListener('pointerdown',function(e){if(!M.hidden&&!(e.target.closest&&(e.target.closest('#panel-menu')||e.target.closest('.pgrip'))))closeMenu(false)});
function dropAt(y){var l=secs();for(var k=0;k<l.length;k++){var r=l[k].getBoundingClientRect();if(y<r.top+r.height/2)return k}return l.length}
function mark(){if(!drag)return;var l=secs(),k=drag.to=dropAt(drag.cy),pr=P.getBoundingClientRect(),y;
if(!l.length)return;if(k<l.length)y=l[k].getBoundingClientRect().top;else y=l[l.length-1].getBoundingClientRect().bottom;
line.style.top=(y-pr.top+P.scrollTop)+'px'}
function stop(apply){if(!drag)return;var d=drag;drag=null;P.removeAttribute('data-pbusy');clearInterval(d.t);try{d.g.releasePointerCapture(d.pid)}catch(x){}
document.body.classList.remove('pdrag');var s=document.getElementById(d.id);if(s)s.classList.remove('pdragging');if(line){line.remove();line=null}
if(d.on){lastDrag=Date.now();if(apply){var i=order().indexOf(d.id),to=d.to>i?d.to-1:d.to;if(d.to>=0&&place(d.id,to))moved(d.id,false)}}}
P.addEventListener('pointerdown',function(e){var g=e.target.closest&&e.target.closest('.pgrip');if(!g||(e.pointerType==='mouse'&&e.button!==0)||!e.isPrimary)return;
drag={g:g,id:g.getAttribute('data-sec'),x:e.clientX,y:e.clientY,cy:e.clientY,on:false,pid:e.pointerId,to:-1,t:0,dir:0};P.setAttribute('data-pbusy','');try{g.setPointerCapture(e.pointerId)}catch(x){}});
P.addEventListener('pointermove',function(e){if(!drag||e.pointerId!==drag.pid)return;drag.cy=e.clientY;
if(!drag.on){if(Math.abs(e.clientX-drag.x)+Math.abs(e.clientY-drag.y)<5)return;drag.on=true;closeMenu(false);document.body.classList.add('pdrag');
var s=document.getElementById(drag.id);if(s)s.classList.add('pdragging');line=document.createElement('div');line.id='panel-drop';line.setAttribute('aria-hidden','true');P.appendChild(line);
drag.t=setInterval(function(){if(drag&&drag.dir){P.scrollTop+=drag.dir*10;mark()}},16)}
e.preventDefault();var pr=P.getBoundingClientRect();drag.dir=e.clientY<pr.top+36?-1:e.clientY>pr.bottom-36?1:0;mark()});
P.addEventListener('pointerup',function(e){if(drag&&e.pointerId===drag.pid)stop(true)});
P.addEventListener('pointercancel',function(e){if(drag&&e.pointerId===drag.pid)stop(false)});
document.addEventListener('keydown',function(e){if(e.key==='Escape'&&drag){e.preventDefault();e.stopPropagation();stop(false)}},true)})();
