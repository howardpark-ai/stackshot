(function(){var O=null,P=null,quiet=false;
window.stackshotExplain=function(key,text,label){function el(t,a,x){var n=document.createElement(t);for(var k in a)n.setAttribute(k,a[k]);if(x!==undefined)n.textContent=x;return n}
var w=el('span',{'class':'xp','data-xp':key}),b=el('button',{type:'button','class':'xp-b',id:'xpb-'+key,'aria-label':label,'aria-expanded':'false','aria-controls':'xp-'+key,'aria-describedby':'xp-'+key});
b.appendChild(el('span',{'aria-hidden':'true'},'?'));w.appendChild(b);w.appendChild(el('span',{'class':'xp-pop',id:'xp-'+key,role:'tooltip',tabindex:'-1',hidden:''},text));return w};
function wrap(t){return t&&t.closest?t.closest('.xp'):null}
function find(k){return document.querySelector('.xp[data-xp="'+k+'"]')}
function set(w,on){w.firstElementChild.setAttribute('aria-expanded',String(on));w.lastElementChild.hidden=!on}
function over(s){return [].filter.call(document.querySelectorAll('#totop,.fab'),function(f){var c=f.getBoundingClientRect();return c.left<s.x+s.W&&s.x<c.right&&c.top<s.y+s.h&&s.y<c.bottom})}
function atop(f,s){var c=f.getBoundingClientRect();function near(v,a,z){return Math.max(a+.5,Math.min(v,z-.5))}
var t=document.elementFromPoint(near((c.left+c.right)/2,Math.max(c.left,s.x),Math.min(c.right,s.x+s.W)),near((c.top+c.bottom)/2,Math.max(c.top,s.y),Math.min(c.bottom,s.y+s.h)));return !!t&&f.contains(t)}
function place(w){var b=w.firstElementChild,p=w.lastElementChild;function aside(){p.style.position='fixed';p.style.left='0px';p.style.top='0px'}aside();
var L=0,R=document.documentElement.clientWidth,T=0,H=window.innerHeight;
for(var n=w.parentElement;n&&n!==document.body&&n!==document.documentElement;n=n.parentElement){var s=window.getComputedStyle(n),c=n.getBoundingClientRect();if(s.display==='contents')continue;
if(s.overflowX!=='visible'){L=Math.max(L,c.left);R=Math.min(R,c.right)}if(s.overflowY!=='visible'){T=Math.max(T,c.top);H=Math.min(H,c.bottom)}}
var r=b.getBoundingClientRect(),o=w.getBoundingClientRect();
function spot(R){p.style.maxWidth=Math.max(0,Math.min(320,R-L-16))+'px';var W=p.offsetWidth,h=p.offsetHeight,y=r.bottom;if(y+h>H-8&&r.top-h>=T+8)y=r.top-h;
return {x:Math.max(L+8,Math.min(r.left+r.width/2-W/2,R-8-W)),y:y,W:W,h:h}}
function put(s){p.style.position='';p.style.left=(s.x-o.left)+'px';p.style.top=(s.y-o.top)+'px'}
var at=spot(R);put(at);
var f=over(at).filter(function(f){return atop(f,at)});if(!f.length)return;
var y=at.y<r.top?r.bottom:r.top-at.h,to={x:at.x,y:y,W:at.W,h:at.h};
if(y>=T+8&&y+at.h<=H-8&&!over(to).length)put(to);else{aside();put(spot(Math.min.apply(null,f.map(function(f){return f.getBoundingClientRect().left}))))}}
function hide(){if(!O)return;var w=find(O.k);O=null;if(w)set(w,false)}
function show(w,how){var k=w.getAttribute('data-xp');shut();if(O&&O.k!==k)hide();O={k:k,h:how};set(w,true);place(w)}
function is(w){return !!O&&O.k===w.getAttribute('data-xp')}
function back(e){quiet=true;try{e.focus({preventScroll:true})}finally{quiet=false}}
window.stackshotBack=back;
function words(h){var t=h.getAttribute('data-tip');if(t===null)t=h.getAttribute('title');if(!t)return '';
var u=h.parentElement&&h.parentElement.closest('[data-xt-also]'),m=u&&u.getAttribute('title');return m?t+'\n'+m:t}
function held(t){if(!t||!t.closest||t.closest('a[href],button,input,select,textarea,label,summary,iframe,.xp'))return null;var h=t.closest('[data-tip],[title]');return h&&words(h)?h:null}
function alike(q){return [].filter.call(document.getElementsByTagName(q.tag),function(n){return (n.getAttribute('class')||'')===q.c&&words(n)===q.t})}
function shut(){if(!P)return;P.h.removeAttribute('data-xt-open');P.p.remove();P=null}
function put(){if(!P)return;var h=P.h,p=P.p,r=h.isConnected&&h.getBoundingClientRect(),D=document.documentElement,W=Math.min(D.clientWidth,D.getBoundingClientRect().width||D.clientWidth),H=window.innerHeight;
if(!r||(!r.width&&!r.height)||r.bottom<=0||r.top>=H||r.right<=0||r.left>=W||window.getComputedStyle(h).visibility==='hidden'){shut();return}
p.style.maxWidth=Math.max(0,Math.min(320,W-16))+'px';p.style.left='0px';p.style.top='0px';
var w=p.offsetWidth,t=p.offsetHeight,y=r.bottom+4;if(y+t>H-8)y=r.top-4-t>=8?r.top-4-t:Math.max(8,H-8-t);
p.style.left=Math.max(8,Math.min(r.left+r.width/2-w/2,W-8-w))+'px';p.style.top=y+'px'}
function lift(h){shut();hide();var p=document.createElement('span');p.setAttribute('class','xp-pop xt-pop');p.setAttribute('role','tooltip');p.textContent=words(h);
var q={h:h,p:p,tag:h.tagName,c:h.getAttribute('class')||'',t:words(h)};q.i=alike(q).indexOf(h);P=q;h.setAttribute('data-xt-open','');(h.closest('[data-ss-fragment]')||document.body).appendChild(p);put()}
function redrawn(){if(!P)return;if(!P.h.isConnected){var n=alike(P)[P.i];if(!n){shut();return}P.h=n;n.setAttribute('data-xt-open','')}
if(!words(P.h)){shut();return}P.p.textContent=words(P.h);put()}
document.addEventListener('click',function(e){var w=wrap(e.target);if(!w||!e.target.closest('.xp-b'))return;e.preventDefault();if(is(w)&&O.h==='pin')hide();else show(w,'pin')});
document.addEventListener('pointerover',function(e){var w=wrap(e.target);if(w&&!(w.hasAttribute&&w.hasAttribute('data-xp-click'))&&e.pointerType==='mouse'&&!w.contains(e.relatedTarget)&&!is(w))show(w,'hover')});
document.addEventListener('pointerout',function(e){var w=wrap(e.target);if(w&&e.pointerType==='mouse'&&!w.contains(e.relatedTarget)&&is(w)&&O.h==='hover')hide()});
document.addEventListener('pointerup',function(e){if(O&&wrap(e.target)!==find(O.k))hide();if(P&&!P.p.contains(e.target)&&!P.h.contains(e.target))shut()},true);
document.addEventListener('click',function(e){if(P&&P.p.contains(e.target))return;var h=held(e.target);if(!h){shut();return}
if(String(window.getSelection?window.getSelection():''))return;if(P&&P.h===h)shut();else lift(h)});
document.addEventListener('focusin',function(e){var b=e.target;if(quiet||!b.classList||!b.classList.contains('xp-b'))return;var key=true;try{key=b.matches(':focus-visible')}catch(x){}if(key&&!(wrap(b).hasAttribute&&wrap(b).hasAttribute('data-xp-click'))&&!is(wrap(b)))show(wrap(b),'focus')});
document.addEventListener('focusout',function(e){var t=e.target,w=wrap(t);if(!w)return;setTimeout(function(){if(t.isConnected&&is(w)&&O.h!=='hover'&&!w.contains(document.activeElement))hide()},0)});
document.addEventListener('keydown',function(e){if(e.key!=='Escape'||e.isComposing||!P)return;e.preventDefault();e.stopImmediatePropagation();shut()},true);
document.addEventListener('keydown',function(e){if(e.key!=='Escape'||e.isComposing||!O)return;var w=find(O.k);if(!w){O=null;return}
var p=w.lastElementChild;if(!p.getClientRects().length||window.getComputedStyle(p).visibility==='hidden'){hide();return}      // one nobody can see leaves the Escape to the page
e.preventDefault();e.stopImmediatePropagation();var inside=w.contains(document.activeElement);hide();if(inside)back(w.firstElementChild)},true);
window.addEventListener('resize',function(){var w=O&&find(O.k);if(w)place(w);put()});
window.addEventListener('scroll',put,true);document.addEventListener('transitionend',put,true);
function again(){if(!O)return;var w=find(O.k);if(w){set(w,true);place(w)}else O=null}
function both(){again();redrawn()}
document.addEventListener('stackshot:swapped',both);document.addEventListener('stackshot:redrawn',both)})();
