(function(){var o=document.querySelectorAll('header.top #counts .hcard');if(!o.length)return;
var b=[].map.call(document.querySelectorAll('nav.bchips a.bchip[aria-current]'),function(a){return (a.getAttribute('href')||'').split('?board=')[1]}).filter(Boolean).join(',');
fetch('/?part=counts'+(b?'&board='+b:''),{cache:'no-store',credentials:'same-origin'}).then(function(r){if(!r.ok||r.redirected)throw 0;return r.text()}).then(function(t){
var d=new DOMParser().parseFromString(t,'text/html'),n=d.querySelectorAll('#counts .hcard');if(n.length!==o.length)return;
[].forEach.call(o,function(c,i){c.className=n[i].className;if(n[i].title)c.title=n[i].title;c.innerHTML=n[i].innerHTML});
var at=o[0].parentNode;[].forEach.call(d.querySelectorAll('.bdown'),function(m){at.insertAdjacentElement('afterend',m);at=m})}).catch(function(){})})();
