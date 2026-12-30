(function(){var d=document.getElementById('hist-later');if(!d)return;
var l=d.querySelector('.hl'),f=d.querySelector('.hf');
function get(){l.hidden=false;f.hidden=true;
var a=window.AbortController?new AbortController():null,t=a&&setTimeout(function(){a.abort()},30000);
fetch(d.getAttribute('data-src'),{credentials:'same-origin',cache:'no-store',signal:a?a.signal:undefined}).then(function(r){if(!r.ok||r.redirected)throw 0;return r.text()}).then(function(s){
var x=document.createElement('div');x.innerHTML=s;var b=x.querySelector('.hbody[data-count]');if(!b)throw 0;
var c=document.querySelector('#history>summary .count');if(c)c.textContent=b.getAttribute('data-count');
d.replaceWith(b);dispatchEvent(new Event('hashchange'))
}).catch(function(){l.hidden=true;f.hidden=false}).then(function(){clearTimeout(t)})}
f.querySelector('button').addEventListener('click',get);get()})();
