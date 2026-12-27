(function(){var NF=!(window.CSS&&CSS.supports&&CSS.supports('field-sizing','content'));
function ag(t){if(!NF||!t.getClientRects().length)return;if(!t.value){t.style.height='';t.style.overflowY='';return}
var y=window.scrollY,c=getComputedStyle(t),b=(parseFloat(c.borderTopWidth)||0)+(parseFloat(c.borderBottomWidth)||0),m=parseFloat(c.maxHeight)||1e5;
t.style.height='auto';var s=t.scrollHeight+b;t.style.height=Math.min(s,m)+'px';t.style.overflowY=s>m?'auto':'hidden';if(window.scrollY!==y)window.scrollTo(window.scrollX,y)}
function agAll(){[].forEach.call(document.querySelectorAll('.abox textarea'),ag)}
document.addEventListener('input',function(e){var t=e.target;if(t&&t.matches&&t.matches('.abox textarea'))ag(t)});
document.addEventListener('reset',function(){setTimeout(agAll,0)});var agR=0;window.addEventListener('resize',function(){if(agR)return;agR=requestAnimationFrame(function(){agR=0;agAll()})});
agAll();document.addEventListener('stackshot:swapped',agAll);document.addEventListener('stackshot:inserted',agAll);window.addEventListener('pageshow',agAll)})();
