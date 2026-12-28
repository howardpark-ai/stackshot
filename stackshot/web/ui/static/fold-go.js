function go(h,scroll){if(!h)return;var id=decodeURIComponent(h.replace(/^#/,''));var el=document.getElementById(id);if(!el)return;
if(el.matches&&el.matches('section')){var s=el.querySelector('details.fold');if(s&&!s.open)s.open=true}
else for(var d=el.closest&&el.closest('details.fold');d;d=d.parentElement&&d.parentElement.closest('details.fold'))if(!d.open)d.open=true;if(scroll)el.scrollIntoView()}
