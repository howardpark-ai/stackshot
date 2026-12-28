(function(){
function pick(f){return f.querySelector('input[name=choice]:checked')}
function step(f){var t=f.querySelector('textarea'),ok=(!!t&&t.value.trim()!=='')||f._nf>0;[].forEach.call(f.querySelectorAll('button[data-needs-text]:not([data-spent])'),function(b){b.disabled=!ok||!!f._up;if(b.hasAttribute('data-hint')){if(ok)b.removeAttribute('title');else b.title=b.getAttribute('data-hint')}});
if(f._att)[].forEach.call(f.querySelectorAll('button[name=act]:not([data-needs-text]):not([data-spent])'),function(b){b.disabled=!!f._up})}
function sync(f){if(!f||f.hasAttribute('aria-busy'))return;if(f.hasAttribute('data-step'))return step(f);var t=f.querySelector('textarea'),ok=!!pick(f)||(!!t&&t.value.trim()!=='')||f._nf>0;
[].forEach.call(f.querySelectorAll('button[name=act]'),function(b){b.disabled=!ok||!!f._up})}
function all(){[].forEach.call(document.querySelectorAll('form[data-cards],form[data-step]'),function(f){var p=pick(f);f._was=p?p.value:'';sync(f)})}
document.addEventListener('click',function(e){var i=e.target;if(!i||!i.matches||!i.matches('form[data-cards] input[name=choice]'))return;var f=i.form;
if(f._was===i.value){i.checked=false;f._was=''}else f._was=i.value;sync(f)},true);
document.addEventListener('input',function(e){var t=e.target;if(t&&t.matches&&t.matches('form[data-cards] textarea,form[data-step] textarea'))sync(t.form)});
document.addEventListener('stackshot:swapped',all);window.addEventListener('pageshow',all);window.ssCards={sync:sync,all:all};all()})();
