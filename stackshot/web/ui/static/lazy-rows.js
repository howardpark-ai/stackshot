(function(){var KY='stackshot.rows.y',touched=false;
function all(d){return [].slice.call((d||document).querySelectorAll('div.lazy[data-part]'))}
function opened(h){var d=h.closest('details.fold');return !!d&&d.open}
function get(part){var path=location.pathname,s=location.search,at=path+(s?s+'&':'?')+'part=rows&list='+part;return fetch(at,{cache:'no-store',credentials:'same-origin',headers:{'Accept':'text/html'}})
.then(function(r){if(!r.ok||r.redirected)throw 0;return r.text()}).then(function(t){var b=new DOMParser().parseFromString(t,'text/html').body;if(!b.querySelector('li'))throw 0;return b})}
function put(h,b){var d=h.ownerDocument,f=d.createDocumentFragment();[].forEach.call(b.childNodes,function(n){f.appendChild(d.importNode(n,true))});h.textContent='';h.appendChild(f);h.setAttribute('data-loaded','1')}
function load(h){if(h.hasAttribute('data-loaded'))return Promise.resolve();if(h._p)return h._p;h.classList.remove('failed');
h._p=get(h.getAttribute('data-part')).then(function(b){h._p=null;if(!h.isConnected||h.hasAttribute('data-loaded'))return;put(h,b);
[].forEach.call(h.querySelectorAll('details.fold'),function(d){if(window.stackshotFold)stackshotFold(d);d._fs=d.open});
document.dispatchEvent(new Event('stackshot:swapped'))},function(){h._p=null;h.classList.add('failed')});return h._p}      // the event is the in-place update's: every script of the rows binds what arrived
function visible(){return Promise.all(all().filter(function(h){return opened(h)&&!h.classList.contains('failed')}).map(load))}
// a link into a row that is not here yet: open its folds, fetch, bring it into view
function into(){var id;try{id=decodeURIComponent(location.hash.slice(1))}catch(e){return}if(!id||document.getElementById(id))return;
var h=all().filter(function(h){return (' '+h.getAttribute('data-ids')+' ').indexOf(' '+id+' ')>=0})[0];if(!h)return;
for(var d=h.closest('details.fold');d;d=d.parentElement.closest('details.fold'))d.open=true;
load(h).then(function(){var el=document.getElementById(id);if(!el)return;for(var d=el.closest('details');d;d=d.parentElement.closest('details'))d.open=true;el.scrollIntoView()})}
document.addEventListener('toggle',function(e){var d=e.target;if(d&&d.matches&&d.matches('details.fold')&&d.open)all(d).forEach(load)},true);
document.addEventListener('click',function(e){var b=e.target.closest&&e.target.closest('div.lazy button.lretry');if(b)load(b.closest('div.lazy'))});
document.addEventListener('stackshot:swapped',visible);window.addEventListener('hashchange',into);
window.stackshotRows={fill:function(D){return Promise.all(all(D).map(function(n){var part=n.getAttribute('data-part'),o=all().filter(function(h){return h.getAttribute('data-part')===part})[0];
return o&&(o.hasAttribute('data-loaded')||opened(o))?get(part).then(function(b){put(n,b)}):null}))}};
// back and reload: the browser restores the scroll before the rows are here, so it is kept and put back after them
['wheel','touchstart','keydown','pointerdown'].forEach(function(n){window.addEventListener(n,function(){touched=true},{once:true,passive:true})});
window.addEventListener('pagehide',function(){if(all().some(opened))history.scrollRestoration='manual';
var r=[].filter.call(document.querySelectorAll('li.irow[id]'),function(l){return l.getBoundingClientRect().top>0})[0];
try{sessionStorage.setItem(KY,JSON.stringify([location.href,window.scrollY,r?r.id:'',r?r.getBoundingClientRect().top:0]))}catch(e){}});      // by the row at the top of the screen: a notice above the list moves the offset, not the row
var nav=window.performance&&performance.getEntriesByType('navigation')[0],y=null;
try{var was=JSON.parse(sessionStorage.getItem(KY));if(was&&was[0]===location.href&&nav&&(nav.type==='back_forward'||nav.type==='reload'))y=was}catch(e){}
var wait=all().filter(opened).length;visible().then(function(){if(wait&&y!==null&&!touched&&!location.hash&&!window.SSI_url){var r=y[2]&&document.getElementById(y[2]);window.scrollTo(0,r?window.scrollY+r.getBoundingClientRect().top-y[3]:y[1])}});into()})();
