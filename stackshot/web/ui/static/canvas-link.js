function canvasLink(e,go){var d=e.data,u=d&&typeof d==='object'?d.canvasLink:'';if(typeof u!=='string'||u.length>16384)return;
var f=[].slice.call(document.querySelectorAll('iframe[data-items]')).filter(function(x){return x.contentWindow===e.source})[0];if(!f)return;
var a;try{a=new URL(u)}catch(x){return}if(a.origin!==location.origin)return;
var c=f.getAttribute('data-canvases'),o=!!c&&a.pathname===c.replace(/canvas\/$/,'drive');if(o){top.location.href=a.pathname+a.search+a.hash;return}if(u.length>2048)return;
var p=f.getAttribute('data-items'),k=a.origin===location.origin&&a.pathname.indexOf(p)===0?a.pathname.slice(p.length).replace(/\/$/,''):'';
if(/^[A-Za-z0-9][A-Za-z0-9_-]*$/.test(k)){go(k,p);return}
if(c&&a.pathname.indexOf(c)===0&&/^[1-9][0-9]{0,9}(\/versions\/[0-9]{8}T[0-9]{6}\.[0-9]{6}Z)?\/?$/.test(a.pathname.slice(c.length)))location.href=a.pathname+a.search+a.hash}
