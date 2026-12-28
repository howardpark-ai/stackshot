window.ssWatch=function(url,on,lost){var all=window.ssWatches||(window.ssWatches={});if(all[url])all[url].stop();
var es=null,wait=1000,t=0,w=0,ended=false,told=false,root=document.querySelector('[data-ss-fragment]'),me={stop:stop};all[url]=me;
function shut(){clearTimeout(t);clearTimeout(w);if(es){es.close();es=null}}
function gone(){if(root&&!root.isConnected)stop();return ended}
function stop(){ended=true;shut()}
function alive(){clearTimeout(w);w=setTimeout(retry,60000)}
function retry(){shut();if(gone()||document.hidden)return;if(!told){told=true;if(lost)lost()}if(ended)return;t=setTimeout(open,wait+Math.random()*wait/4);wait=Math.min(wait*2,60000)}
function get(e){if(gone())return;wait=1000;told=false;alive();var d;try{d=JSON.parse(e.data)}catch(x){return}on(d)}
function open(){if(es||gone()||document.hidden||!window.EventSource)return;es=new EventSource(url);alive();es.onmessage=get;es.addEventListener('ping',get);es.onerror=retry}
function now(){if(ended)return;shut();wait=1000;told=false;open()}
document.addEventListener('visibilitychange',function(){if(document.hidden)shut();else now()});
window.addEventListener('online',now);window.addEventListener('pagehide',shut);window.addEventListener('pageshow',function(e){if(e.persisted)now()});
open();return me};
