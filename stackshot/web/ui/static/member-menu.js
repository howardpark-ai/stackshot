(function(){
var r=document.documentElement,m=document.getElementById('mm'),f=document.getElementById('mm-fold'),dock=window.matchMedia('(min-width:@DOCK@px)');
var get=function(k){try{return localStorage.getItem(k)}catch(e){return null}},put=function(k,v){try{localStorage.setItem(k,v)}catch(e){}};
var fold=function(on){if(on)r.setAttribute('data-mm','folded');else r.removeAttribute('data-mm');
f.setAttribute('aria-expanded',String(!dock.matches||!on));
m.querySelectorAll('.mm-r,#mm-acc').forEach(function(e){var t=e.querySelector('.mm-l');if(on&&dock.matches&&t)e.title=t.textContent;else e.removeAttribute('title')})};
fold(get('sala-v3-side')==='folded');
dock.addEventListener('change',function(){fold(r.getAttribute('data-mm')==='folded')});
f.addEventListener('click',function(){if(!dock.matches){m.hidePopover();return}var on=r.getAttribute('data-mm')!=='folded';put('sala-v3-side',on?'folded':'open');fold(on)});
var th=document.getElementById('mm-theme');
if(th){var v=th.querySelector('.mm-v'),o=['system','light','dark'];
var show=function(p){if(o.indexOf(p)<0)p='system';r.setAttribute('data-pref',p);if(p==='system')r.removeAttribute('data-theme');else r.setAttribute('data-theme',p);v.textContent=v.getAttribute('data-'+p);return p};
var now=show(get('@THEME_KEY@'));
th.addEventListener('click',function(){now=show(o[(o.indexOf(now)+1)%3]);put('@THEME_KEY@',now)})}
var lg=document.getElementById('mm-language');
if(lg)lg.addEventListener('click',function(e){var b=e.target.closest('.mm-lang');if(!b)return;var said=document.getElementById('mm-said');said.textContent='';
Promise.all(lg.getAttribute('data-save').split(' ').map(function(u){return fetch(u,{method:'POST',credentials:'same-origin',headers:{'Content-Type':'application/json'},body:JSON.stringify({lang:b.getAttribute('data-lang')})}).then(function(a){if(!a.ok)throw 0})}))
.then(function(){location.reload()},function(){said.textContent=lg.getAttribute('data-failed')})});
})();
