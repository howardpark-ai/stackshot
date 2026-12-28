(function(){var TM=window.matchMedia?matchMedia('(pointer: coarse) and (hover: none)'):null,Q='form.ianswer textarea,form.hanswer textarea';
function touch(){return !!(TM&&TM.matches)}
document.addEventListener('keydown',function(e){if(e.key!=='Enter'||e.isComposing||e.keyCode===229)return;
var t=e.target;if(!t||!t.matches||!t.matches(Q))return;var f=t.form;if(!f)return;var mod=e.ctrlKey||e.metaKey;
if(!mod&&(e.shiftKey||e.altKey||touch()))return;
e.preventDefault();if(e.repeat)return;var b=f.querySelector('button[name=act]');if(!b)return;if(b.disabled){if(window.ssSend)ssSend.off(f,b);return}if(f.requestSubmit)f.requestSubmit(b);else b.click()})})();
