var FIT={};
function fitKey(f){return (f.getAttribute('src')||'').replace(/&theme=[a-z]*/,'')}
function fitIn(r){var t=document.documentElement.getAttribute('data-theme');t=t==='dark'||t==='light'?t:'';
[].slice.call((r||document).querySelectorAll('.bcanvas>iframe')).forEach(function(f){var s=f.getAttribute('src')||'',u=fitKey(f)+(t?'&theme='+t:'');if(u!==s)f.setAttribute('src',u);var h=FIT[fitKey(f)];if(h)f.style.height=h+'px'})}
// a decision block in a canvas page only picks. The send is the item's own answer form (the one `form.ianswer.cvcarried` the page keeps), with the composer and Send every decision has: once the script has adopted a block and
// asked for it (class `cvadopted`) only that form's own option cards are hidden, since the canvas draws them. A tap in the canvas checks the form's radio; the block is told which one the form holds and the board's selection color. `canvasDecision`, which a saved page's own send button may still post, is taken as a pick.
// the page sends the item's STORED label (the server matched the page's words to it, service/decision_block.py stored_labels), so a radio is found by that label as it is, with no comparison of its own
function carriedForm(f,k){var scope=f.closest('article.bitem')||document,F=null,end='/'+k+'/answer';
if(/^[A-Za-z0-9_.-]+$/.test(k))[].slice.call(scope.querySelectorAll('form.ianswer.cvcarried')).forEach(function(x){var a=x.getAttribute('action')||'';if(a.slice(-end.length)===end)F=x});return F}
function checkedIn(F){return F.querySelector('input[name=choice]:checked')}
function tellBlock(F,k,src,has){var c=has&&checkedIn(F),a='';try{a=getComputedStyle(F||document.documentElement).getPropertyValue('--acc').trim()}catch(x){}try{src.postMessage({canvasDecisionForm:{item:k,has:has,pick:c?c.value:'',accent:a}},'*')}catch(x){}}
function formAnswer(f,h,src){var k=String(h&&h.item||''),F=carriedForm(f,k),has=!!(F&&F.querySelector('input[name=choice]')&&F.querySelector('button[name=act][value=answer]'));if(has){F.classList.add('cvadopted');F._cv={k:k,src:src}}tellBlock(F,k,src,has)}
function picked(f,d,src){var k=String(d&&d.item||''),F=carriedForm(f,k);if(!F)return;
if(!F.hasAttribute('aria-busy')){var want=String(d.choice||''),radio=null;
[].forEach.call(F.querySelectorAll('input[name=choice]'),function(i){var v=i.value,p=v.indexOf(' · ');if(want&&(v===want||(p===1&&v.slice(4)===want)))radio=i});
var t=radio||(!want&&checkedIn(F));if(t){t.checked=!!radio;F._was=F._cvPick=radio?radio.value:'';if(window.ssCards)ssCards.sync(F);t.dispatchEvent(new Event('change',{bubbles:true}))}}
tellBlock(F,k,src,true)}
// the same item's pick can change outside the canvas (its home row, a restored draft): the block follows the form
['click','change'].forEach(function(n){document.addEventListener(n,function(){setTimeout(function(){[].forEach.call(document.querySelectorAll('form.ianswer.cvadopted'),function(F){if(F._cv)tellBlock(F,F._cv.k,F._cv.src,true)})},0)})});
window.addEventListener('message',function(e){var d=e.data,h=d&&typeof d==='object'?d.canvasHeight:0,c=d&&typeof d==='object'?d.canvasPick||d.canvasDecision:null,q=d&&typeof d==='object'?d.canvasDecisionHello:null;
var f=[].slice.call(document.querySelectorAll('.bcanvas>iframe')).filter(function(x){return x.contentWindow===e.source})[0];if(!f)return;
if(q&&typeof q==='object')return formAnswer(f,q,e.source);
if(c&&typeof c==='object')return picked(f,c,e.source);
if(typeof h!=='number'||!isFinite(h))return;
h=Math.max(120,Math.min(20000,Math.ceil(h)));FIT[fitKey(f)]=h;f.style.height=h+'px'});
