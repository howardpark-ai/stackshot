"""Scenario test for the record of sends from the board's pages: one `"kind":"send"` line in the request log per attempt (web/send_log.py), and the page script that names the surface a send
came from and reports a send that failed before it reached the answer route (ui/send_js.py). A temporary config and fixture store, an in-process server on 127.0.0.1; the page script runs in node
with a fake page. No live store, no network.

    tests/run-suite send_log     → exit 0 / 1"""
import json, logging, os, pathlib, re, shutil, socket, subprocess, sys, threading, time
SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _page_files, _scratch, _instance
tmp = _scratch.mkdtemp(prefix="sendlog-"); T = pathlib.Path(tmp)
EMAIL = "oliver@example.org"
with socket.socket() as s:
    s.bind(("127.0.0.1", 0)); PORT = s.getsockname()[1]
BASE = f"http://127.0.0.1:{PORT}"

toml = _instance.apply(pathlib.Path(STACK, "stackshot.example.toml").read_text(encoding="utf-8"))
toml = toml.replace('session_links = "~/.local/state/salamander/fleet"', 'session_links = ""', 1)
for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"),
                 ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"), ("project_touch", f"{tmp}/touch"), ("rules", f"{tmp}/RULES.md"), ("timezone", "Asia/Dubai")):
    toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
toml = _instance.set_person(toml)
for pat, rep in ((r'(?m)^prefixes = .*$', 'prefixes = ["[home] "]'), (r'(?m)^board_url = "[^"]*"', f'board_url = "{BASE}"'),
                 (r'(?m)^base_url = "[^"]*"', f'base_url = "{BASE}"'),
                 (r'(?m)^emails = \[[^\]]*\]', f'emails = ["{EMAIL}"]'), (r'(?m)^ui_open = true', 'ui_open = false')):
    toml, n = re.subn(pat, rep, toml); assert n == 1, pat
(T / "stackshot.toml").write_text(toml, encoding="utf-8")
(T / "RULES.md").write_text("# rules\n\n" + "- a rule the connector serves, long enough to count as a rulebook.\n" * 20, encoding="utf-8")
os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off", STACKSHOT_FLEET_DIR=f"{tmp}/fleet"); os.environ.pop("STACKSHOT_URL", None)
for d in ("store/a", "fleet/a", "state/site", "state/anchor-hub", "brain/projects", "secrets"): (T / d).mkdir(parents=True)
OWNER = "00000000-0000-4000-8000-000000000001"
now = time.time()
(T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "testbox", "claude": "1.0.0"}))
(T / "fleet/a/sessions.json").write_text(json.dumps({OWNER: {"name": "home-here", "machine": "a", "seen": now}}))
(T / "store/projects.json").write_text(json.dumps({"pages": {"projects/alpha": {"title": "Alpha", "name": "Alpha", "org": "home", "tags": [], "type": "project",
                                                                                "session": "home-here", "status": "active", "board": [], "board_open": 0}}}))
ASK = "Decide: whether to ship · Recommend: ship · Stakes: none either way · By: no date"
OPTS = [{"label": "Ship", "line": "Ship it now", "recommended": True}, {"label": "Wait", "line": "Wait a week", "recommended": False}]
def item(i, **meta):
    (T / f"store/a/{i}.json").write_text(json.dumps({"id": str(i), "subject": f"[home] item a{i}", "description": "A thing. It lives here. Done when it works.",
                                                     "status": "open", "updated": now - 3600, "state_updated": now - 3600, "confirmed": now - 3600,
                                                     "metadata": {"owner": OWNER, "project": "projects/alpha", "next": "the next step", **meta}}))
for i in (1, 3, 4, 5): item(i, needs=["decision"], ask=ASK, options=OPTS)
item(2, state="your-step", step="Call the office and say done")
(T / "store/next-id").write_text("20"); (T / "store/anchors.json").write_text("{}")
(T / "brain/projects/alpha.md").write_text("---\ntitle: Alpha\n---\n\n# Alpha\n")
def git(*a): subprocess.run(["git", "-C", str(T / "store"), *a], check=True, capture_output=True)
git("init", "-q"); git("config", "user.email", "t@example.org"); git("config", "user.name", "t"); git("add", "-A"); git("commit", "-q", "-m", "fixture")

sys.path.insert(0, STACK); logging.disable(logging.INFO)
import httpx, uvicorn
from stackshot.web import server
from stackshot.web.tools import anchors as _wt_anchors, route as _wt_route
from stackshot.service import answer as answer_svc, telling
from stackshot.web import publish as _web_publish, page_debts as _web_page_debts, answers as web_answers
from stackshot.web.auth import signin as _signin
_web_publish._publish = _wt_anchors._publish = _wt_route._publish = lambda: None
_web_page_debts._owing_note = lambda debtor: ""
telling.tell_woken = lambda *a, **k: None

fails, ran = [], []
def check(name, cond, got=None):
    ran.append(name); print(("ok   " if cond else "FAIL ") + name + ("" if cond or got is None else f": {got}"))
    if not cond: fails.append(name)

def log_text():
    return "".join(p.read_text(encoding="utf-8") for p in sorted((T / "state/requests").glob("requests-*.jsonl")))
def sends():
    return [r for r in (json.loads(x) for x in log_text().splitlines() if x.strip()) if r.get("kind") == "send"]
def one(before):
    """The send lines written since there were `before` of them."""
    return sends()[before:]

srv = uvicorn.Server(uvicorn.Config(server.mcp.http_app(), host="127.0.0.1", port=PORT, log_level="critical", lifespan="on"))
th = threading.Thread(target=srv.run, daemon=True); th.start()
for _ in range(200):
    if srv.started: break
    time.sleep(0.05)
if not srv.started: print("the test server did not start"); sys.exit(1)

COOKIE = f"{_signin._UI_COOKIE}={_signin._ui_sign(json.dumps({'email': EMAIL, 'exp': time.time() + 3600}))}"
from stackshot.web import uiprefs as _uiprefs
_uiprefs.set_frame_origins(EMAIL, ["https://chat.example.org"])      # the answer frame is the member's own setting (the server runs in this process)
TYPED = "TYPEDWORDS my private note"
def tok(gid): return web_answers._answer_token(EMAIL, gid)
def head(surface=None, signed=True, origin=BASE, **more):
    h = {"Accept": "application/json", "Origin": origin, **more}
    if signed: h["Cookie"] = COOKIE
    if surface is not None: h["X-Send-Surface"] = surface
    return h
def answer(key, form, **kw):
    return httpx.post(f"{BASE}/items/{key}/answer", data={"token": tok(key), **form}, headers=head(**kw), timeout=30)
def report(key, form, **kw):
    return httpx.post(f"{BASE}/items/{key}/send-report", data=form, headers=head(**kw), timeout=30)

try:
    # a send that is recorded
    n = len(sends())
    r = answer("a1", {"choice": "Ship", "text": TYPED, "act": "answer"}, surface="home-card", **{"X-Send-App": "standalone", "X-Send-Attempt": "abc123"})
    got = one(n)
    check("success: the answer is recorded and the reply says its attempt was logged", r.status_code == 200 and r.json()["sent"] == "decision" and r.headers.get("x-send-logged") == "1", (r.status_code, r.text, dict(r.headers)))
    L = got[0] if got else {}
    check("success: one send line with surface, action, board, item, outcome", len(got) == 1 and L.get("surface") == "home-card" and L.get("action") == "decision" and L.get("ok") is True and L.get("status") == 200
          and L.get("code") == "decision" and L.get("item", "").endswith("a1") and L.get("board") and L.get("source") == "server" and "error" not in L, got)
    check("success: the line says when, who, the app mode, the device class and the attempt", L.get("ts") and L.get("who") == "Oliver" and L.get("app") == "standalone" and L.get("dev") and L.get("attempt") == "abc123", L)

    # a send that is refused
    n = len(sends())
    r = httpx.post(f"{BASE}/items/a3/answer", data={"token": "WRONGTOKEN", "choice": "Ship", "act": "answer", "text": TYPED}, headers=head("panel"), timeout=30)
    got = one(n); L = got[0] if got else {}
    check("failure: a refused send is one line with its status and the server's reason", r.status_code == 403 and len(got) == 1 and L.get("ok") is False and L.get("status") == 403 and "token does not match" in L.get("error", "")
          and L.get("surface") == "panel" and L.get("action") == "decision" and L.get("item", "").endswith("a3"), (r.status_code, got))
    n = len(sends())
    r = answer("a3", {"act": "answer"}, surface="item-page")
    got = one(n); L = got[0] if got else {}
    check("failure: a reply that records nothing is not ok, and the line says which", r.status_code == 200 and r.json()["sent"] == "empty" and L.get("ok") is False and L.get("code") == "empty" and "nothing recorded" in L.get("error", ""), got)
    n = len(sends())
    r = answer("a3", {"choice": "Ship", "act": "answer"}, surface="panel", signed=False)
    got = one(n); L = got[0] if got else {}
    check("failure: a signed-out send is logged with its 403", r.status_code == 403 and L.get("status") == 403 and "sign in" in L.get("error", "") and "who" not in L, got)
    real = answer_svc._answer
    def boom(*a, **k): raise RuntimeError("SECRETINEXCEPTION " + TYPED)
    answer_svc._answer = boom
    n = len(sends()); r = answer("a3", {"choice": "Ship", "act": "answer"}, surface="panel"); answer_svc._answer = real
    got = one(n); L = got[0] if got else {}
    check("failure: a crash in the answer path is a 500 line with the exception's type and place only", r.status_code == 500 and L.get("status") == 500 and L.get("ok") is False and L.get("error", "").startswith("RuntimeError at "), got)

    # no surface, a surface nobody listed, another app's own
    n = len(sends()); r = answer("a2", {"act": "done"}); got = one(n); L = got[0] if got else {}
    check("missing surface: the send still succeeds and is logged as unknown", r.status_code == 200 and r.json()["sent"] == "done" and L.get("surface") == "unknown" and L.get("action") == "step-done" and L.get("ok") is True, (r.text, got))
    n = len(sends()); r = answer("a4", {"choice": "Wait", "act": "answer"}, surface="Not A Surface <" + "x" * 300); got = one(n); L = got[0] if got else {}
    check("junk surface: the send still succeeds and is logged as unknown", r.status_code == 200 and r.json()["sent"] == "decision" and L.get("surface") == "unknown", (r.text, got))
    n = len(sends()); r = answer("a5", {"text": TYPED, "act": "comment"}, surface="sala"); got = one(n); L = got[0] if got else {}
    check("another web app names its own surface, and a comment is a comment", r.status_code == 200 and L.get("surface") == "sala" and L.get("action") == "comment", (r.text, got))
    n = len(sends())
    r = httpx.post(f"{BASE}/items/a5/answer", data={"token": tok("a5"), "text": "plain form", "act": "comment"}, headers={"Cookie": COOKIE, "Origin": BASE}, timeout=30)
    got = one(n)
    check("the plain form post (no script) still redirects and is logged", r.status_code == 303 and len(got) == 1 and got[0]["ok"] is True and got[0]["surface"] == "unknown", (r.status_code, got))

    # the page's report of a send that failed on its side
    n = len(sends())
    r = report("a3", {"surface": "panel-canvas", "app": "browser", "attempt": "zz9", "reason": "network", "status": "0", "act": "answer", "picked": "1", "ago": "42", "text": TYPED})
    got = one(n); L = got[0] if got else {}
    check("report: a failure that never reached the answer route is one line from the page", r.status_code == 204 and len(got) == 1 and L.get("source") == "page" and L.get("ok") is False and L.get("surface") == "panel-canvas"
          and L.get("error") == "network" and L.get("action") == "decision" and L.get("attempt") == "zz9" and L.get("ago_s") == 42 and L.get("item", "").endswith("a3"), (r.status_code, got))
    n = len(sends()); r = report("a3", {"surface": "panel", "reason": "http", "status": "502"}); got = one(n)
    check("report: a gateway's status is kept", r.status_code == 204 and got and got[0]["status"] == 502 and got[0]["error"] == "http", got)
    n = len(sends()); r = report("a3", {"surface": "panel", "reason": TYPED}); got = one(n)
    check("report: free text is no reason", r.status_code == 204 and got and got[0]["error"] == "other", got)
    n = len(sends())
    rs = [report("a3", {"reason": "network"}, signed=False), report("a3", {"reason": "network"}, origin="https://evil.example")]
    check("report: signed in and from the board's own origin, as other writes; a refusal writes nothing", [x.status_code for x in rs] == [403, 403] and not one(n), ([x.status_code for x in rs], one(n)))
    r = report("a3", {"reason": "network", "pad": "x" * 5000})
    r2 = report("a999", {"reason": "network"})
    check("report: size-capped, and an item that is none is a 404", r.status_code == 413 and r2.status_code == 404 and not one(n), (r.status_code, r2.status_code))

    # an address that names no item puts none of itself in the log, signed in or not
    n = len(sends())
    r = httpx.post(f"{BASE}/items/board-tmp-{'k' * 3000}-1/answer", data={"act": "answer"}, headers=head(signed=False), timeout=30)
    r2 = answer("board-tmp-nosuchitem-1", {"act": "answer"}, surface="panel")
    got = one(n)
    check("an address that names no item: one line each, without an item and with nothing of the address", r.status_code == 403 and r2.status_code == 404 and len(got) == 2 and not any("item" in x for x in got)
          and "kkkkkkkk" not in log_text() and "nosuchitem" not in "".join(json.dumps(x) for x in got), (r.status_code, r2.status_code, [json.dumps(x)[:200] for x in got]))

    # nothing typed, no token, no cookie
    text = log_text()
    check("the log holds no typed text, no form token, no cookie and no exception message", not [s for s in ("TYPEDWORDS", "private note", "plain form", "WRONGTOKEN", "SECRETINEXCEPTION", tok("a1"), COOKIE.split("=", 1)[1]) if s in text], text[-1500:])

    # every page that can send carries the script, once
    from stackshot.web.ui import send_js

    def page(path):      # the status and the page with its linked scripts put back
        r = httpx.get(BASE + path, headers={"Cookie": COOKIE}, timeout=30, follow_redirects=True)
        return r.status_code, _page_files.inline(r.text, lambda f: httpx.get(BASE + f, headers={"Cookie": COOKIE}, timeout=30).raise_for_status().text)
    for path in ("/", "/items/a3", "/items/a3/brief", "/items/a3/answer-frame"):
        status, text = page(path)
        check(f"page {path} carries the send script once", status == 200 and text.count(send_js.SEND_JS) == 1, (status, text.count(send_js.SEND_JS)))
    from stackshot.web.ui import canvas as ui_canvas
    real_carries = ui_canvas.carries
    ui_canvas.carries = lambda gid, labels: True      # the item's canvas draws its options
    status, text = page("/items/a3")
    ui_canvas.carries = real_carries
    check("an item page whose canvas carries the decision has the send script once", "ianswer cvcarried" in text and text.count(send_js.SEND_JS) == 1, (status, "ianswer cvcarried" in text, text.count(send_js.SEND_JS)))
finally:
    srv.should_exit = True; th.join(15)

# ------------------------------------------------------------------ the page script, in node with a fake page
HARNESS = r"""
const src=require('fs').readFileSync(process.argv[2],'utf8').replace(/^<script>/,'').replace(/<\/script>$/,'');
const calls=[],on={},store={};let mode='ok';
global.window=global;
global.location={href:'https://board.example/'};
global.localStorage={getItem:k=>k in store?store[k]:null,setItem:(k,v)=>{store[k]=String(v)},removeItem:k=>{delete store[k]}};
global.matchMedia=()=>({matches:false});
global.addEventListener=(n,f)=>{(on[n]=on[n]||[]).push(f)};
global.document={addEventListener:global.addEventListener};
global.FormData=function(f){return new URLSearchParams(f.fields)};
global.fetch=function(u,o){calls.push({u:String(u),o});
 if(String(u).endsWith('/send-report'))return mode==='offline'?Promise.reject(new TypeError('x')):Promise.resolve(new Response(null,{status:204}));
 if(mode==='offline')return Promise.reject(new TypeError('Failed to fetch'));
 if(mode==='gateway')return Promise.resolve(new Response('<html>bad gateway',{status:502}));
 if(mode==='html')return Promise.resolve(new Response('<html>sign in',{status:200}));
 if(mode==='refused')return Promise.resolve(new Response('refused',{status:403,headers:{'X-Send-Logged':'1'}}));
 return Promise.resolve(new Response('{"sent":"decision"}',{status:200,headers:{'X-Send-Logged':'1'}}))};
eval(src);
const tick=()=>new Promise(r=>setTimeout(r,20));
function form(where,cls){return {fields:{choice:'Ship',text:'TYPEDWORDS',act:'answer'},getAttribute:n=>n==='action'?'/items/a1/answer':null,hasAttribute:()=>false,
 matches:s=>s.split(',').includes('form.'+cls),closest:s=>s===where?{}:null}}
async function send(f,opts){const e={target:f,defaultPrevented:false,submitter:null};(on.submit||[]).forEach(h=>h(e));e.defaultPrevented=true;
 if(opts&&opts.nofetch){await tick();return null}
 const body=new URLSearchParams(f.fields);
 const p=window.fetch('https://board.example/items/a1/answer',{method:'POST',body,headers:{'Accept':'application/json'}});
 let r=null;try{r=await p;r=await r.text()}catch(x){r='rejected'}await tick();return r}
const reports=()=>calls.filter(c=>c.u.endsWith('/send-report'));
const surfaceOf=c=>new Headers(c.o.headers).get('X-Send-Surface');
(async()=>{
 const out={};
 const places=[[null,'hanswer'],['#brief','ianswer'],['#brief-page','ianswer'],[null,'ianswer'],['#aframe','hanswer'],['#brief','hanswer']];
 out.surfaces=[];for(const [w,c] of places){calls.length=0;await send(form(w,c));out.surfaces.push(surfaceOf(calls[0]))}
 location.search='?surface=chat-panel';calls.length=0;await send(form('#aframe','hanswer'));out.framed=surfaceOf(calls[0]);location.search='';
 const cv=form('#brief','ianswer');cv._cvPick='Ship';calls.length=0;await send(cv);out.canvas=surfaceOf(calls[0]);
 out.accept=new Headers(calls[0].o.headers).get('Accept');
 const moved=form('#brief','ianswer');moved._cvPick='Wait';calls.length=0;await send(moved);out.moved=surfaceOf(calls[0]);
 const again=form(null,'hanswer');again._sent=Date.now()-1000;const up=form('#brief','ianswer');up._up=1;
 calls.length=0;await send(again,{nofetch:true});await send(up,{nofetch:true});out.swallowed=reports().length;
 for(const m of ['ok','refused','offline','gateway','html']){calls.length=0;for(const k in store)delete store[k];mode=m;const r=await send(form('#brief','ianswer'));
  out[m]={reports:reports().map(c=>Object.fromEntries(new URLSearchParams(c.o.body))),page:r,left:JSON.parse(store['ss-send-reports']||'[]').length}}
 mode='ok';calls.length=0;await send(form('#brief','ianswer'),{nofetch:true});out.notsent=reports().map(c=>Object.fromEntries(new URLSearchParams(c.o.body)));
 // offline: the report is kept, tried again when the network is back, and given up after a few tries
 for(const k in store)delete store[k];mode='offline';await send(form('#brief','ianswer'));calls.length=0;
 for(let i=0;i<20;i++){(on.online||[]).forEach(h=>h({}));await tick()}
 out.retries=reports().length;out.leftAfter=JSON.parse(store['ss-send-reports']||'[]').length;
 for(const k in store)delete store[k];mode='offline';await send(form('#brief','ianswer'));mode='ok';calls.length=0;(on.online||[]).forEach(h=>h({}));await tick();
 out.delivered={sent:reports().length,left:JSON.parse(store['ss-send-reports']||'[]').length};
 calls.length=0;await window.fetch('https://board.example/prefs/lang',{method:'POST',body:'x'});out.other=calls[0].o.headers===undefined&&calls.length===1;
 // a shell that mounts the page as a fragment runs its scripts again on every swap, after taking the last run's listeners off (ui/fragment.py BOOT): each send is still named, and labeled once
 for(let i=0;i<3;i++){for(const k in on)delete on[k];eval(src)}
 mode='ok';calls.length=0;await send(form(null,'hanswer'));out.remounted=calls.map(surfaceOf);
 console.log(JSON.stringify(out));process.exit(0)})();
"""
if shutil.which("node"):
    (T / "harness.js").write_text(HARNESS, encoding="utf-8"); (T / "send.js").write_text(send_js.SEND_JS, encoding="utf-8")
    p = subprocess.run(["node", str(T / "harness.js"), str(T / "send.js")], capture_output=True, text=True, timeout=60)
    o = json.loads(p.stdout) if p.returncode == 0 and p.stdout.strip() else {}
    check("script: runs", bool(o), p.stderr[:1500])
    if o:
        check("script: the surface is read off where the form stands", o["surfaces"] == ["home-card", "panel", "brief-page", "item-page", "answer-frame", "panel"], o["surfaces"])
        check("script: a site that frames the answer block names its own screen", o["framed"] == "chat-panel", o["framed"])
        check("script: a send of the option picked in a canvas says so, and the page's own headers stay", o["canvas"] == "panel-canvas" and o["accept"] == "application/json", (o["canvas"], o["accept"]))
        check("script: another option than the canvas's pick is the panel's own send", o["moved"] == "panel", o["moved"])
        check("script: a press the page swallows on purpose (a second one within 8 s, an upload still running) is not reported", o["swallowed"] == 0, o["swallowed"])
        check("script: a send the answer route replied to is not reported again", not o["ok"]["reports"] and not o["refused"]["reports"], (o["ok"], o["refused"]))
        check("script: a network error, a gateway's error and a page in place of the reply are each reported once", [[x["reason"] for x in o[m]["reports"]] for m in ("offline", "gateway", "html")] == [["network"], ["http"], ["bad-reply"]]
              and o["gateway"]["reports"][0]["status"] == "502", o)
        check("script: the page still gets its reply or its error", o["offline"]["page"] == "rejected" and o["gateway"]["page"] == "<html>bad gateway", (o["offline"], o["gateway"]))
        check("script: a report carries no typed text", "TYPEDWORDS" not in json.dumps([o[m]["reports"] for m in ("offline", "gateway", "html")] + [o["notsent"]]), o)
        check("script: a press that sends nothing is reported", [x["reason"] for x in o["notsent"]] == ["not-sent"], o["notsent"])
        check("script: a report that cannot be delivered is retried a few times, then dropped", 1 <= o["retries"] <= 5 and o["leftAfter"] == 0, (o["retries"], o["leftAfter"]))
        check("script: a kept report is delivered when the network is back", o["delivered"] == {"sent": 1, "left": 0}, o["delivered"])
        check("script: any other request passes through untouched", o["other"] is True, o["other"])
        check("script: run again over itself, as a fragment's shell does, it still names the screen", o["remounted"] == ["home-card"], o["remounted"])
else:
    print("skip the page script: no node")

print(f"\n{len(ran) - len(fails)}/{len(ran)} passed")
sys.exit(1 if fails else 0)
