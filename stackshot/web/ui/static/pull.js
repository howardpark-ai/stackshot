(function(){if(!window.fetch||!window.DOMParser||!window.Promise)return;
// window.ssPull(): the page at this address is read and drawn again in place, never reloaded, and what is unsent stays. A promise of 'done' or 'failed'; it never rejects.
var PG=document.querySelector('[data-ss-fragment]'),STORE='ss-brief-drafts',FORMS='form.hanswer,form.ianswer',FIELDS='input:not([type=hidden]):not([type=submit]):not([type=button]):not([type=file]),textarea,select',run=null,L=null,sent=0,OWN='@ROOT@'.slice(1),ADDR=/^(?:\/([A-Za-z0-9._-]+))?\/items\/([^\/?#]+)\/answer$/;
function all(s,r){return [].slice.call((r||document).querySelectorAll(s))}
function el(tag,cls,text){var e=document.createElement(tag);if(cls)e.className=cls;if(text)e.textContent=text;return e}
function br(){return window.ssHooks&&!ssHooks.left()?ssHooks:null}
// the one draft store is brief.js's own (ssBrief.store); a page without that script (an item's page) reads and writes the same sessionStorage entry
function store(){var b=br();if(b)return b.store;if(!L){try{L=JSON.parse(sessionStorage.getItem(STORE)||'{}')||{}}catch(e){L={}}}
return{all:function(){return L},save:function(){try{sessionStorage.setItem(STORE,JSON.stringify(L))}catch(e){}}}}
function top(){return PG?PG.querySelector('main'):document.querySelector('main')}
function keyOf(f){var b=br();if(b)return b.keyFor(f);var m=ADDR.exec(f.getAttribute('action')||''),base=f.getAttribute('data-base'),at=m&&(base?base.slice(1):m[1]);return m?(at&&at!==OWN?at+'/':'')+m[2]:''}      // this board's own item is its bare number, as in brief.js, with or without the path prefix
// the form that takes this item's answer now: the panel's or the row's, else the item page's own
function boxOf(k){var b=br(),f=b&&b.box(k);if(f)return f;var m=top();return m?all(FORMS,m).filter(function(x){return keyOf(x)===k})[0]||null:null}
function uploads(f){return f._att?f._att.getUploads():[]}
function picked(f){var p=f.querySelector('input[name=choice]:checked');if(!p)return '';var c=p.closest('.acard'),l=c&&c.querySelector('.alab');return l?l.textContent.trim():p.value}
function changed(i){return i.type==='radio'||i.type==='checkbox'?i.checked!==i.defaultChecked:i.tagName==='SELECT'?all('option',i).some(function(o){return o.selected!==o.defaultSelected})&&i.selectedIndex>0:i.value!==i.defaultValue}
function unsent(f){return all(FIELDS,f).some(changed)||uploads(f).length>0||f.contains(document.activeElement)}
// the question a form answers: its kind and its ref (ui/render_item.py _ref_field)
function asks(f){var r=f.querySelector('input[name=ref]');return[f.classList.contains('hanswer'),f.hasAttribute('data-step'),f.hasAttribute('data-cards'),f.hasAttribute('data-comment-only'),f.getAttribute('data-of'),r?r.value:''].join('|')}
function same(a,list){var w=a.getAttribute('action');return list.filter(function(b){return b.getAttribute('action')===w&&asks(a)===asks(b)})[0]||null}
// the paragraphs of one text that another does not have, whole
function missing(text,from){var have=from?from.split('\n\n'):[];return text.split('\n\n').filter(function(p){return have.indexOf(p)<0})}
// what a form that goes away held: the text joins the item's held note, the picked card's words and the pictures' names are kept beside it. Never put into another question's box, never sent.
function titleOf(f){var at=f.closest('li.irow,article.bitem')||top(),l=at&&(at.querySelector('a.ir-link')||at.querySelector('.ihead h1'));if(!l)return '';
var c=l.cloneNode(true);all('.ir-id,.hid',c).forEach(function(e){e.remove()});return c.textContent.trim()}
function aside(f,filesOnly){var k=keyOf(f);if(!k)return;var S=store(),D=S.all(),d=D[k]||(D[k]={}),t=f.querySelector('textarea'),title=titleOf(f),
names=uploads(f).map(function(u){return u.fileName||(f._names&&f._names[u.name])||u.name||SST('js.brief.picture')});
if(!filesOnly){[d.t,t?t.value:''].forEach(function(v){var add=v?missing(v,d.h).join('\n\n'):'';if(add.trim())d.h=d.h?d.h+'\n\n'+add:add});var w=picked(f)||d.x||(d.c&&d.l);if(w)d.w=w;d.t='';d.c='';d.f='';delete d.x}
if(names.length)d.n=(d.n||[]).filter(function(n){return names.indexOf(n)<0}).concat(names);
if(d.h||d.w||d.n){d.p=1;if(title)d.title=title}uploads(f).forEach(function(u){if(u.url&&window.URL)URL.revokeObjectURL(u.url)});S.save()}
function act(what,k,text){var b=el('button','b',text);b.type='button';b.setAttribute('data-held',what);b.setAttribute('data-k',k);return b}
function named(title,n){return title?title+' ('+n+')':n}
window.ssHeld=function(k,d,usable){var box=el('div','pheld');box.setAttribute('data-k',k);
var p=el('p','isent warn',SST('js.brief.aside',{item:named(d.title,(k.indexOf('/')<0?'#':'')+k)}));p.setAttribute('role','status');box.appendChild(p);
if(d.w)box.appendChild(el('p','isent',SST('js.brief.aside_pick',{what:d.w})));
if(d.n)box.appendChild(el('p','isent',SST('js.brief.aside_files',{names:d.n.join(', ')})));
var dr=el('div','draft'),head=el('div','dhead');head.appendChild(el('b','dlab',SST('js.brief.unsent')));
if(d.h){head.appendChild(act('copy',k,SST('js.copy')));if(usable)head.appendChild(act('use',k,SST('js.brief.use_held')))}
head.appendChild(act('drop',k,SST('js.brief.discard')));dr.appendChild(head);if(d.h){var pre=el('pre');pre.appendChild(el('code','',d.h));dr.appendChild(pre)}box.appendChild(dr);return box};
// a set-aside note stands at its item: under the box it now has, else in its row, else at the top of the page. The open panel says its own (brief.js notes).
function draw(){var m=top(),b=br(),D=store().all();if(!m)return;all('.pheld',m).forEach(function(e){if(!e.closest('.bheld'))e.remove()});
Object.keys(D).forEach(function(k){var d=D[k];if(!d||!d.p||(b&&b.openKey()===k))return;
var li=b&&b.at(k),f=li?li.querySelector(FORMS):all(FORMS,m).filter(function(x){return keyOf(x)===k})[0],t=f&&f.querySelector('textarea'),n=window.ssHeld(k,d,!!t&&!has(t,d.h));
if(f)f.parentNode.insertBefore(n,f.nextSibling);else if(li)li.appendChild(n);else{var h=m.querySelector('header.top');if(h)h.parentNode.insertBefore(n,h.nextSibling);else m.insertBefore(n,m.firstChild)}})}
function has(t,h){return !!h&&!missing(h,t.value).length}
function again(){draw();var b=br();if(b)b.redraw()}
document.addEventListener('click',function(e){var x=e.target.closest&&e.target.closest('[data-held]');if(!x)return;e.preventDefault();e.stopPropagation();
var k=x.getAttribute('data-k'),what=x.getAttribute('data-held'),S=store(),d=S.all()[k];if(!d)return;
if(what==='copy'){var done=function(){x.textContent=SST('js.copied')},sel=function(){var c=x.closest('.draft').querySelector('code'),g=document.createRange(),s=getSelection();g.selectNodeContents(c);s.removeAllRanges();s.addRange(g)};
if(navigator.clipboard&&window.isSecureContext)navigator.clipboard.writeText(d.h||'').then(done,sel);else sel();return}
if(what==='use'){var f=boxOf(k),t=f&&f.querySelector('textarea'),h=d.h;if(!t||!h||f.hasAttribute('aria-busy')||has(t,h))return;if(br()){delete d.h;if(!d.w&&!d.n)delete d.p;S.save()}
t.value=t.value?t.value+'\n\n'+h:h;t.dispatchEvent(new Event('input',{bubbles:true}));again();return}
delete d.h;delete d.w;delete d.n;delete d.p;if(!(d.c||d.t||d.x||d.e||d.s))delete S.all()[k];S.save();again()},true);
// what moves while a pull reads: an answer pressed here, and the open item read again by brief.js (after a send, a live update, another item opened)
document.addEventListener('submit',function(e){if(e.target.matches&&e.target.matches(FORMS))sent++},true);
function turn(){var b=br();return sent+'|'+(b?b.turn():'')}
function stamp(d){var m=d&&d.querySelector('meta[name="stackshot-rendered"]');return m?+m.content:0}
function older(D){var was=stamp(PG||document),is=stamp(D);return !!(was&&is&&is<was)}
document.addEventListener('stackshot:replied',function(e){if(br()||!e.detail||!e.detail.ok)return;var f=e.target,t=f.querySelector('textarea'),S=store(),d=S.all()[keyOf(f)];
if(!d||!d.p||!t||!has(t,d.h))return;delete d.h;if(!d.w&&!d.n)delete d.p;S.save()});
function sending(){var b=br();return !!(b&&b.sending())||!!(PG||document).querySelector('form.ianswer[aria-busy],form.hanswer[aria-busy]')}
function wait(ms){return new Promise(function(r){setTimeout(r,ms)})}
function read(){var c=window.AbortController?new AbortController():null,t=c?setTimeout(function(){c.abort()},15000):0,h={'Accept':'text/html','X-Stackshot-Fresh':'1'};if(PG)h['X-Sala-Shell']='1';
return fetch(PG?PG.getAttribute('data-url'):location.pathname+location.search,{cache:'no-store',credentials:'same-origin',headers:h,signal:c?c.signal:undefined})
.then(function(r){if(!r.ok||r.redirected)throw 0;return r.text()}).then(function(x){clearTimeout(t);return new DOMParser().parseFromString(x,'text/html')},function(e){clearTimeout(t);throw e})}
function idOf(d){return d.getAttribute('data-fold')||d.id||''}
function fieldKey(i){var f=i.form;return[f?f.id||f.getAttribute('action'):'',i.name||i.id,i.type,i.type==='radio'||i.type==='checkbox'?i.value:''].join('|')}
// an element a page script holds on to stays the same element: it takes the new one's attributes and children and stands where the new one stood
function adopt(old,x,sel,how){var a=old.querySelector(sel),b=x.querySelector(sel);if(!a||!b)return;
if(how!=='asis'){[].slice.call(a.attributes).forEach(function(t){if(!b.hasAttribute(t.name))a.removeAttribute(t.name)});[].slice.call(b.attributes).forEach(function(t){a.setAttribute(t.name,t.value)});
while(a.firstChild)a.removeChild(a.firstChild);while(b.firstChild)a.appendChild(b.firstChild)}
b.parentNode.replaceChild(a,b)}
// the item's own page of the panel (#brief-page) answers a script's read with the article alone, so a pull there is the article's read and nothing else
function article(panel){var a=document.activeElement,s0=a&&a.selectionStart,s1=a&&a.selectionEnd,old=panel.box,live=null;
if(old&&unsent(old)){if(panel.form&&asks(old)===asks(panel.form))live=old;else aside(old)}panel.put(live);
if(live&&live.contains(a)){a.focus({preventScroll:true});if(typeof s0==='number')a.setSelectionRange(s0,s1)}}
function apply(D,panel){var m=top(),n=D.querySelector(PG?'[data-ss-fragment] main':'main');if(!m||!n||(m.querySelector('header.top')&&!n.querySelector('header.top')))throw 0;
var x=document.importNode(n,true),a=document.activeElement,ak=a&&a.matches&&a.matches(FIELDS)?fieldKey(a):'',s0=null,s1=null;try{s0=a.selectionStart;s1=a.selectionEnd}catch(e){}
all('script:not([type]),script[type="text/javascript"]',x).forEach(function(s){s.remove()});
if(PG){all('style',x).forEach(function(s){s.remove()});all('style',m).forEach(function(s){x.appendChild(s)})}
var scrolls=[],e;for(e=m;e;e=e.parentElement)if(e.scrollTop||e.scrollLeft)scrolls.push([e,e.scrollTop,e.scrollLeft]);var wx=window.scrollX,wy=window.scrollY;
// ---- what is unsent: read whole before anything is changed
var live=null,pk='';if(panel){var old=panel.box;if(old&&unsent(old)){if(panel.form&&asks(old)===asks(panel.form)){live=old;pk=panel.k}else aside(old)}}
var nf=all(FORMS,x),kept=[];
all(FORMS,m).filter(unsent).forEach(function(f){var c=same(f,nf);if(c){nf.splice(nf.indexOf(c),1);kept.push([f,c])}else aside(f,keyOf(f)===pk)});
var fields={};all(FIELDS,m).forEach(function(i){if(!i.closest(FORMS)&&changed(i))fields[fieldKey(i)]={v:i.value,c:i.checked}});
var folds={};all('details',m).forEach(function(d){if(idOf(d))folds[idOf(d)]=d.open});
// ---- the new page in
kept.forEach(function(p){p[1].parentNode.replaceChild(p[0],p[1])});
all('details',x).forEach(function(d){var k=idOf(d);if(k&&k in folds){if(d.open!==folds[k])d.open=folds[k]}else if(d.matches('.fold')&&window.stackshotFold)window.stackshotFold(d);d._fs=d.open});
['#audit','#conn'].forEach(function(s){adopt(m,x,s,'asis')});
all('[id^="rn-"]',m).forEach(function(e){adopt(m,x,'#'+e.id,e.id==='rn-result'?'asis':'')});      // the runners page's script holds these
['#rendered [data-ts]','#rendered','#se-form','header.top'].forEach(function(s){adopt(m,x,s)});
var ih=m.querySelector('.ihead'),nh=x.querySelector('.ihead');if(ih&&nh&&ih.getAttribute('style'))nh.setAttribute('style',ih.getAttribute('style'));
while(m.firstChild)m.removeChild(m.firstChild);while(x.firstChild)m.appendChild(x.firstChild);
all('meta[name^="stackshot-"]',PG||document).forEach(function(t){var u=D.querySelector('meta[name="'+t.getAttribute('name')+'"]');if(u&&!/-(rendered|shell)$/.test(t.getAttribute('name')))t.content=u.content});
if(panel)panel.put(live);
all(FIELDS,m).forEach(function(i){var v=!i.closest(FORMS)&&fields[fieldKey(i)];if(v){if(i.type==='radio'||i.type==='checkbox')i.checked=v.c;else i.value=v.v}});
if(window.matchMedia&&matchMedia('(max-width:480px)').matches)all('input[data-hint-short]',m).forEach(function(i){i.placeholder=i.getAttribute('data-hint-short')});
document.dispatchEvent(new Event('stackshot:swapped'));document.dispatchEvent(new CustomEvent('stackshot:pulled',{detail:D}));draw();
scrolls.forEach(function(s){s[0].scrollTop=s[1];s[0].scrollLeft=s[2]});window.scrollTo(wx,wy);
if(ak){if(!a.isConnected)a=all(FIELDS,m).filter(function(i){return fieldKey(i)===ak})[0];
if(a){if(document.activeElement!==a)a.focus({preventScroll:true});if(s0!==null&&s0!==undefined)try{a.setSelectionRange(s0,s1)}catch(e){}}}}
function pull(end,tries){if(PG&&!PG.isConnected)return Promise.reject(0);
if(sending())return Date.now()<end?wait(100).then(function(){return pull(end,tries)}):Promise.reject(0);
var b=br(),alone=!!(PG||document).querySelector('#brief-page'),was=turn();return Promise.all([alone?null:read(),b?b.panel():null]).then(function(r){if(PG&&!PG.isConnected)throw 0;
// a read that an answer or a newer draw has overtaken is thrown away and made again; after the third, 'failed' and nothing changed
if(sending()||turn()!==was||older(r[0])){if(tries>1&&Date.now()<end)return wait(300).then(function(){return pull(end,tries-1)});throw 0}
if(!alone)apply(r[0],r[1]);else if(r[1])article(r[1]);else throw 0;return 'done'})}
window.ssPull=function(){if(run)return run;var p;try{p=pull(Date.now()+(window.ssPullWait||35000),3)}catch(e){p=Promise.reject(e)}
return run=p.then(function(){run=null;return 'done'},function(){run=null;return 'failed'})};
document.addEventListener('stackshot:swapped',draw);document.addEventListener('stackshot:redrawn',draw);
if(document.readyState==='loading')document.addEventListener('DOMContentLoaded',draw);else setTimeout(draw,0)})();
