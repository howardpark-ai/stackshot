(function(){
var r=document.documentElement;
try{var s=localStorage.getItem('stackshot-theme');if(s==='dark'||s==='light')r.setAttribute('data-theme',s)}catch(e){}
var drive=document.getElementById('drive'),local=document.getElementById('local'),shown=document.getElementById('path'),none=document.getElementById('none');
var ua=navigator.userAgentData,win=/^win/i.test((ua&&ua.platform)||navigator.platform||'');
function read(){var m=/(?:^#|&)p=([^&]*)/.exec(location.hash),raw=m?m[1]:'',p='';try{p=decodeURIComponent(raw)}catch(e){}if(!p||p.length>4096||/[\u0000-\u001f\u007f]/.test(p))return['',''];return[raw.replace(/#/g,'%23'),p]}
function draw(){
var got=read(),raw=got[0],p=got[1],any=!!drive;
if(win&&local){var id=local.getAttribute('data-id'),q=[];if(id)q.push('id='+encodeURIComponent(id));if(raw)q.push('p='+raw);
local.hidden=!q.length;if(q.length){local.href=local.getAttribute('data-scheme')+':open?'+q.join('&');any=true}else local.removeAttribute('href');
shown.textContent=p;shown.hidden=!p}
none.hidden=any}
if(!win&&drive){location.replace(drive.href);return}
draw();window.addEventListener('hashchange',draw)})();