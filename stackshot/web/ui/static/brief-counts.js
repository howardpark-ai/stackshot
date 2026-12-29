(function(){var o=document.querySelectorAll('header.top #counts .hcard');if(!o.length)return;
var b=[].map.call(document.querySelectorAll('nav.bchips a.bchip[aria-current]'),function(a){return (a.getAttribute('href')||'').split('?board=')[1]}).filter(Boolean).join(',');
fetch('/?part=counts'+(b?'&board='+b:''),{cache:'no-store',credentials:'same-origin'}).then(function(r){if(!r.ok||r.redirected)throw 0;return r.text()}).then(function(t){
var d=new DOMParser().parseFromString(t,'text/html'),n=d.querySelectorAll('#counts .hcard');if(n.length<o.length)return;
function k(a){return (a.getAttribute('href')||'').split('#')[1]||''}
var have={},last=null;[].forEach.call(o,function(c){have[k(c)]=c});
[].forEach.call(n,function(m){var c=have[k(m)];if(c){c.className=m.className;if(m.title)c.title=m.title;c.innerHTML=m.innerHTML}else{c=document.importNode(m,true);o[0].parentNode.insertBefore(c,last&&last.nextSibling)}last=c});
var at=o[0].parentNode;[].forEach.call(d.querySelectorAll('.bdown'),function(m){at.insertAdjacentElement('afterend',m);at=m})}).catch(function(){})})();
