(function(){var r=document.documentElement;
try{var s=localStorage.getItem('stackshot-theme');if(s==='dark'||s==='light')r.setAttribute('data-theme',s)}catch(e){}
@LINK@
window.addEventListener('message',function(e){canvasLink(e,function(k,p){location.href=p+k})});
var b=document.getElementById('cv-new');if(!b||!window.EventSource)return;
var seen=b.getAttribute('data-rev'),url=b.getAttribute('data-url');
@WATCH@
var w=ssWatch(url+'?live=1',function(d){if(d.rev&&d.rev!==seen){b.hidden=false;w.stop()}},
function(){fetch(url,{cache:'no-store',credentials:'same-origin'}).then(function(x){if(x.status===401||x.status===404)w.stop()}).catch(function(){})});
b.querySelector('button').addEventListener('click',function(){location.reload()})})();
