(function(){
if(!window.SalaAttach||!window.fetch||!window.XMLHttpRequest)return;
var MB=1048576,live=[];
function T(k,v){var f='js.attach.'+k.toLowerCase(),r=SST(f,v);return r===f?k:r}
function tok(F){var i=F.querySelector('input[name=token]');return i?i.value:''}
function done(F){return F._att?F._att.getUploads().filter(function(u){return u.name&&!u.uploading&&!u.error}):[]}
function stateful(F){return F.hasAttribute('data-cards')||F.hasAttribute('data-step')}
function upd(F){var A=F._att;if(!A)return;F._up=A.isUploading();F._nf=done(F).length;
if(stateful(F)){if(window.ssCards)ssCards.sync(F)}else if(!F.hasAttribute('aria-busy'))[].forEach.call(F.querySelectorAll('button[type=submit]:not([data-spent])'),function(b){b.disabled=!!F._up})}
function setup(F){
if(F._att)return;var t=tok(F),row=F.querySelector('.abtns-send,.abtns'),box=F.querySelector('.abox'),ta=F.querySelector('textarea');
if(!t||!row||!box||!ta)return;
var chips=document.createElement('div');(box.closest('.alead')||box).insertAdjacentElement('afterend',chips);
var mine=[],add=document.addEventListener;
document.addEventListener=function(a,b,c){mine.push([a,b,c]);return add.call(document,a,b,c)};
try{F._att=SalaAttach.create(row,{
endpoint:F.getAttribute('action').replace(/\/answer$/,'')+'/files-up/'+encodeURIComponent(t),
fetch:function(u,o){var n=o&&o.body&&o.body.name;return fetch(u+'?name='+encodeURIComponent(n||''),Object.assign({credentials:'same-origin'},o)).then(function(r){if(n&&r.clone)r.clone().json().then(function(d){if(d&&d.name)(F._names=F._names||{})[d.name]=n},function(){});return r})},      // the file's own name, kept for a pull's set-aside note (pull.js)
limits:{perFile:10*MB,perImageSource:5*MB,maxFiles:4,totalBytes:100*MB},
t:T,chipsEl:chips,dropTarget:F,
isBusy:function(){return F.hasAttribute('aria-busy')},
onChange:function(){upd(F)},
renderSend:function(slot){[].slice.call(row.children).forEach(function(c){if(c.matches('button[type=submit]'))slot.appendChild(c)})}})}
finally{delete document.addEventListener}
var ab=row.querySelector('.attach-btn');if(ab)ab.classList.add('b');
F._mine=mine;F._ids=function(){return done(F).map(function(u){return u.name}).join(',')};
F.setAttribute('data-attach','');F._att.bindPaste(ta);live.push(F)}
function sweep(){live=live.filter(function(F){if(F.isConnected)return true;(F._mine||[]).forEach(function(m){document.removeEventListener(m[0],m[1],m[2])});return false})}
function all(){[].forEach.call(document.querySelectorAll('form.ianswer,form.hanswer'),setup);sweep()}
document.addEventListener('submit',function(ev){var F=ev.target;if(F&&F._up){ev.preventDefault();ev.stopImmediatePropagation()}},true);
document.addEventListener('stackshot:swapped',all);document.addEventListener('stackshot:inserted',all);window.addEventListener('pageshow',all);window.ssAttach={all:all};all()})();
