(function(){var K='stackshot.fold.';
function get(k){try{return localStorage.getItem(K+k)}catch(e){return null}}function put(k,v){try{localStorage.setItem(K+k,v)}catch(e){}}
function ap(d){var v=get(d.getAttribute('data-fold'));if(d.open){if(v==='0')d.open=false}else if(v==='1')d.open=true}
window.stackshotFold=ap;[].forEach.call(document.querySelectorAll('details.fold'),function(d){ap(d);d._fs=d.open});
@GO@document.addEventListener('toggle',function(e){var d=e.target;if(d&&d.matches&&d.matches('details.fold')&&d.isConnected){var m=d._fs;d._fs=null;if(m===d.open)return;put(d.getAttribute('data-fold'),d.open?'1':'0')}},true);
go(location.hash,false);window.addEventListener('load',function(){if(location.hash)go(location.hash,true)});
window.addEventListener('hashchange',function(){go(location.hash,true)});
document.addEventListener('click',function(e){var a=e.target&&e.target.closest?e.target.closest('a.hcard[href^="#"]'):null;if(a){var h=a.getAttribute('href');if(h===location.hash)go(h,true)}});})();
