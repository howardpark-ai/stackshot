"""Static scenario test for the cost of an open board page: what its scripts do on a poll and on a window resize.

Covers:
  * the home page's live script takes the stamp's `v` (the shell and block fingerprints of the server's copy) and, when it equals the page's own, takes the new stamp without
    fetching the page; the long poll and the 60 s poll both pass `v` on;
  * the Runners page's refresh skips the table's innerHTML replace when the table text is the one already drawn, and keeps the scroll position when it does replace;
  * the three resize handlers (header height, answer-box growth, brief panel width) run at most once per animation frame;
  * the gzip helper: what it compresses, what it leaves alone, Vary.

    tests/run-suite page_poll        -> exit 0 / 1"""
import gzip, os, re, sys

SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
sys.path.insert(0, STACK)
import _scratch  # noqa: F401  (the suite's shared setup: scratch folders are removed at exit)

failed = []
def check(name, cond, got=None):
    print(("ok   " if cond else "FAIL ") + name + ("" if cond else f"  {got!r}"))
    if not cond: failed.append(name)

from stackshot.web.ui import brief_assets, render_js, runners
from stackshot.web import compress

live = render_js._LIVE_JS
check("live script: seen() takes the stamp's v", "function seen(ts,v)" in live)
check("live script: an equal v takes the stamp without fetching the page (quiet before update)", "if(same(v)){quiet(ts);return}" in live and live.index("if(same(v))") < live.index("return update(ts)"))
check("live script: same() compares the answer's v with the page's shell|blocks metas", "v===SH.content+'|'+BM.content" in live)
check("live script: the 60 s poll and the long poll both pass d.v", "seen(d.ts,d.v)" in live and live.count("seen(d.ts,d.v)") == 2, live.count("seen(d.ts,d.v)"))
check("live script: quiet() moves the stamp meta and the rendered line's data-ts", "M.content=String(ts)" in live and "setAttribute('data-ts',String(ts))" in live and "g.className=g.className.replace" in live)

js = runners._JS
check("runners refresh: the table is replaced only when its html changed", "if(d.html!==shown){" in js and "shown=d.html" in js)
check("runners refresh: the scroll position is kept across a replace", "var y=window.scrollY;box.innerHTML=d.html" in js and "window.scrollTo(0,y)" in js)
check("runners refresh: the data-ts, stale flag and refresh follow-up still run on an unchanged table", js.index("if(d.html!==shown)") < js.index("last=d.ts;") < js.index("quick++<10"))

src = open(os.path.join(STACK, "stackshot/web/ui/render_js.py"), encoding="utf-8").read()
bsrc = open(os.path.join(STACK, "stackshot/web/ui/brief_assets.py"), encoding="utf-8").read()
for label, text in (("header height (render_js)", src), ("brief panel width (brief_assets)", bsrc)):
    m = [x.start() for x in re.finditer(r"addEventListener\('resize',(\w+)\)", text)]
    check(f"resize: {label} passes no handler straight to the event", not m, [text[i:i + 60] for i in m])
check("resize: the header height handler waits for an animation frame", "requestAnimationFrame(function(){hr=0;hdr()})" in src)
check("resize: the answer-box growth handler waits for an animation frame", "requestAnimationFrame(function(){agR=0;agAll()})" in src)
check("resize: the brief panel width handler waits for an animation frame", "requestAnimationFrame(function(){rz=0;W.apply(W.read());grip()})" in bsrc)
check("resize: a pending frame blocks a second request (one layout per burst)", "if(hr)return" in src and "if(agR)return" in src and "if(rz)return" in bsrc)

class Req:
    def __init__(self, ae="gzip", method="GET"): self.method = method; self.headers = {"accept-encoding": ae} if ae is not None else {}
from starlette.responses import HTMLResponse, JSONResponse, PlainTextResponse, RedirectResponse
big = "<p>" + "board row " * 400 + "</p>"
r = compress.gzipped(Req(), HTMLResponse(big))
check("gzip: a large HTML answer for a client that accepts gzip is gzipped, whole when decoded", r.headers.get("content-encoding") == "gzip" and gzip.decompress(r.body).decode() == big and int(r.headers["content-length"]) == len(r.body) and len(r.body) < len(big) // 4)
check("gzip: Vary carries Accept-Encoding", "accept-encoding" in r.headers.get("vary", "").lower())
r = HTMLResponse(big); r.headers["vary"] = "X-Sala-Shell"; r = compress.gzipped(Req(), r)
check("gzip: an existing Vary is kept and extended", [x.strip().lower() for x in r.headers["vary"].split(",")] == ["x-sala-shell", "accept-encoding"], r.headers["vary"])
r = compress.gzipped(Req(ae="identity"), HTMLResponse(big))
check("gzip: a client that does not accept gzip gets the plain body (Vary still set)", "content-encoding" not in r.headers and r.body == big.encode() and "accept-encoding" in r.headers["vary"].lower())
r = compress.gzipped(Req(ae=None), HTMLResponse(big)); check("gzip: no Accept-Encoding: plain", "content-encoding" not in r.headers)
r = compress.gzipped(Req(), HTMLResponse("<p>small</p>")); check("gzip: a body under the minimum is left alone", "content-encoding" not in r.headers)
r = compress.gzipped(Req(), JSONResponse({"k": "v" * 5000})); check("gzip: a large JSON answer is gzipped", r.headers.get("content-encoding") == "gzip")
r = compress.gzipped(Req(), HTMLResponse(big, status_code=503)); check("gzip: a non-200 answer is left alone", "content-encoding" not in r.headers)
r = compress.gzipped(Req(), RedirectResponse("/x")); check("gzip: a redirect is left alone", "content-encoding" not in r.headers)
r = compress.gzipped(Req(method="POST"), HTMLResponse(big)); check("gzip: a POST answer is left alone", "content-encoding" not in r.headers)
r = HTMLResponse(big); r.headers["etag"] = '"x"'; r = compress.gzipped(Req(), r); check("gzip: an answer with its own validator is left alone", "content-encoding" not in r.headers)
r = compress.gzipped(Req(), compress.gzipped(Req(), HTMLResponse(big))); check("gzip: never twice", gzip.decompress(r.body).decode() == big)

if failed:
    print(f"\n{len(failed)} failed"); sys.exit(1)
print("\nall ok")
