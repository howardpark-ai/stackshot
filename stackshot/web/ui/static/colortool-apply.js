function(r,s,set,add,t){
if(s.bg)set('--ifill',r.ifill);
if(s.link){['--acc','--call','--t-you'].forEach(function(k){set(k,'var(--orange-text)')});set('--selbg','color-mix(in srgb,var(--orange-text) 8%,var(--card))');set('--t-you-bg','color-mix(in srgb,var(--orange-text) 12%,var(--card))')}
if(s.link||s.solid||s.onsolid){add('ct-on');set('--orange-solid',s.solid?r.solid:'var(--orange)');set('--on-solid',(s.solid||s.onsolid)?r.onsolid:'var(--on-acc)');if(t.lighter(s,r))add('ct-wl')}
if(s.labbg||s.labfg||s.labbd||s.link||s.bg||s.card){set('--lab-bg',r.labbg);set('--lab-fg',r.labfg);set('--lab-bd',r.labbd)}
if(s.disbg||s.disfg||s.solid||s.onsolid||s.bg){set('--dis-bg',r.disbg);set('--dis-fg',r.disfg)}}