(function(){var P=document.getElementById('panel'),B=document.getElementById('panel-open'),E=document.getElementById('panel-edge'),S=document.getElementById('panel-scrim'),X=document.getElementById('panel-close');
if(!P||!B)return;
var M=window.matchMedia('(max-width: __NARROW__px)'),b=document.body,D=b.classList.contains('panel-pin'),s={peek:false,pin:D&&!M.matches,open:false,t:0},LV=250;
function narrow(){return M.matches}
var KN=null,KB=false;
function keep(v){KN=v;if(!KB)kflush()}
function kflush(){var v=KN;KN=null;if(v===null||!window.fetch)return;KB=true;
fetch('@ROOT@/prefs/panel-open',{method:'POST',keepalive:true,credentials:'same-origin',cache:'no-store',headers:{'Content-Type':'application/json','Accept':'application/json'},body:JSON.stringify({open:v})})
.then(null,function(){}).then(function(){KB=false;kflush()})}
function apply(){b.classList.toggle('panel-peek',s.peek);b.classList.toggle('panel-pin',s.pin);b.classList.toggle('panel-open',s.open);
var held=s.pin||s.open,on=held||s.peek;
B.setAttribute('aria-expanded',String(on));B.title=SST(held?'panel.hide':s.peek?'panel.pin':'panel.show')}
function peek(){clearTimeout(s.t);if(narrow()||s.pin)return;s.peek=true;apply()}
function leave(){clearTimeout(s.t);if(!narrow()&&s.peek)s.t=setTimeout(settle,LV)}
function settle(){if([E,P,B].some(function(e){return e&&e.matches(':hover')})||document.querySelector('.ct-pop:not([hidden])')){s.t=setTimeout(settle,LV);return}s.peek=false;apply()}
[E,P,B].forEach(function(e){if(!e)return;e.addEventListener('mouseenter',peek);e.addEventListener('mouseleave',leave)});
function shut(){var was=s.open;s.open=false;apply();if(was)B.focus({preventScroll:true})}
B.addEventListener('click',function(){clearTimeout(s.t);
if(narrow()){if(s.open)shut();else{s.open=true;apply();if(X)X.focus({preventScroll:true})}return}
s.pin=!s.pin;s.peek=false;D=s.pin;apply();keep(s.pin)});
if(X)X.addEventListener('click',shut);if(S)S.addEventListener('click',shut);
document.addEventListener('keydown',function(e){if(e.key!=='Escape')return;if(s.open)shut();else if(s.peek){clearTimeout(s.t);s.peek=false;apply()}});
function inside(h){var id;try{id=decodeURIComponent(String(h||'').replace(/^#/,''))}catch(e){return false}var el=id&&document.getElementById(id);return !!el&&P.contains(el)}
function reveal(){if(!inside(location.hash))return;if(narrow()){if(!s.open){s.open=true;apply()}}else if(!s.pin){s.pin=true;s.peek=false;apply()}}
P.addEventListener('click',function(e){var a=e.target.closest&&e.target.closest('a[href]');if(!a||!narrow()||!s.open||a.origin!==location.origin||a.target)return;var h=a.getAttribute('href');
if(h.charAt(0)==='#'?!inside(h):(a.pathname===location.pathname&&a.hash&&!inside(a.hash)))shut()});
M.addEventListener('change',function(){clearTimeout(s.t);s.peek=s.open=false;s.pin=!M.matches&&D;apply()});
apply();reveal();window.addEventListener('hashchange',reveal)})();
