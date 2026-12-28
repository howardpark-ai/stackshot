(function(){var o=window.SSI_init;if(o&&o.v>=3)return;if(o)try{o(document.createDocumentFragment())}catch(e){}var U=[];
window.SSI_url=function(){var f=document.querySelector('[data-ss-fragment]'),u=f&&f.getAttribute('data-url');return u||location.pathname+location.search};
window.SSI_loc=function(){return new URL(window.SSI_url(),location.href)};
window.SSI_in=function(){return document.querySelector('[data-ss-fragment]')||document.createDocumentFragment()};
window.SSI_id=function(i){return i?window.SSI_in().querySelector('#'+CSS.escape(i)):null};
window.SSI_nav=function(h,r){var e=new CustomEvent('ssi:navigate',{cancelable:true,detail:{href:h,replace:!!r}});document.dispatchEvent(e);return e.defaultPrevented};
function undo(){var u=U;U=[];u.forEach(function(f){try{f()}catch(e){}})}
function init(root){root=root||document;undo();
var P=EventTarget.prototype,add=P.addEventListener,rm=P.removeEventListener,si=window.setInterval,st=window.setTimeout;
P.addEventListener=function(t,f,o){var th=this;U.push(function(){rm.call(th,t,f,o)});return add.call(this,t,f,o)};
window.setInterval=function(){var i=si.apply(window,arguments);U.push(function(){clearInterval(i)});return i};
window.setTimeout=function(){var i=st.apply(window,arguments);U.push(function(){clearTimeout(i)});return i};
try{var ps=root.querySelectorAll('script[data-ss-part]');
for(var k=0;k<ps.length;k++){var s=document.createElement('script');s.text=ps[k].textContent;document.head.appendChild(s);document.head.removeChild(s)}}
finally{P.addEventListener=add;window.setInterval=si;window.setTimeout=st}}
init.v=3;window.SSI_init=init})();