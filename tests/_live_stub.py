"""For a browser check whose server is a stub: `route.fulfill` cannot hold an event stream open, so the page's EventSource is replaced by one that reads the address once
and gives the page its body as one event (a JSON answer), then stays open. A new one (the page reconnects on `online` and when shown) reads it again."""
ONE_SHOT = ("window.EventSource=class{constructor(u){this.onmessage=null;this.on=true;fetch(u,{cache:'no-store'}).then(r=>r.ok?r.text():Promise.reject())"
            ".then(t=>{if(this.on&&this.onmessage)this.onmessage({data:t})}).catch(()=>{})}addEventListener(){}close(){this.on=false}};")
