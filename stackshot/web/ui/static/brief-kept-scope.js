(function(){var k=null;try{k=sessionStorage.getItem('ssScope');if(k===null)k=localStorage.getItem('ssScope')}catch(e){}if(!k)return;
var C=[].slice.call(document.querySelectorAll('nav.bchips a.bchip'));function at(n){return '/?board='+encodeURIComponent(n)}
var N=k.split(',').filter(function(n){return C.some(function(a){return a.getAttribute('href')===at(n)})});if(!N.length)return;
var q='?board='+N.map(encodeURIComponent).join(',');
[].forEach.call(document.querySelectorAll('header.top a,.bback a'),function(a){if(a.closest('nav.bchips'))return;var h=a.getAttribute('href')||'';if(h==='/')a.setAttribute('href','/'+q);else if(h==='/closed')a.setAttribute('href','/closed'+q);else if(h.indexOf('/#')===0)a.setAttribute('href','/'+q+h.slice(1))});
C.forEach(function(a){if(N.some(function(n){return a.getAttribute('href')===at(n)}))a.setAttribute('aria-current',N.length===1?'page':'true');else a.removeAttribute('aria-current')})})();
