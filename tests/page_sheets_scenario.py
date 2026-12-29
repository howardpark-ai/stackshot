"""Static checks of the board's pages.

Each part below was a suite of its own; tests/_parts.py runs each in a child process of its own (a fresh interpreter, scratch folder and config), so no part sees another's state.

    tests/run-suite page_sheets  -> exit 0 / 1"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _parts


def part_page_poll():
    """Static scenario test for the cost of an open board page: what its scripts do on a poll and on a window resize.

Covers:
  * the home page's live script takes the stamp's `v` (the shell and block fingerprints of the server's copy) and, when it equals the page's own, takes the new stamp without
    fetching the page; the event stream's handler passes `v` on;
  * the Runners page's refresh skips the table's innerHTML replace when the table text is the one already drawn, and keeps the scroll position when it does replace;
  * the three resize handlers (header height, answer-box growth, brief panel width) run at most once per animation frame;
  * the gzip helper: what it compresses, what it leaves alone, Vary.

    tests/run-suite page_sheets        -> exit 0 / 1"""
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
    seen = live[live.index("function seen("):live.index("function heard(")]
    check("live script: an equal v takes the stamp without fetching the page (quiet before update)", "if(same(v)){quiet(ts);return}" in seen and seen.index("if(same(v))") < seen.index("return update(ts)"), seen)
    check("live script: same() compares the answer's v with the page's shell|blocks metas", "v===SH.content+'|'+BM.content" in live)
    check("live script: the stream's answer passes d.v", live.count("seen(d.ts,d.v)") == 1 and "function heard(d)" in live, live.count("seen(d.ts,d.v)"))
    check("live script: quiet() moves the stamp meta and the rendered line's data-ts", "M.content=String(ts)" in live and "setAttribute('data-ts',String(ts))" in live and "g.className=g.className.replace" in live)

    js = runners._JS
    check("runners refresh: the table is replaced only when its html changed", "if(d.html!==shown){" in js and "shown=d.html" in js)
    check("runners refresh: the scroll position is kept across a replace", "var y=window.scrollY;box.innerHTML=d.html" in js and "window.scrollTo(0,y)" in js)
    check("runners refresh: the data-ts and stale flag are still set on an unchanged table",
          "last=d.ts;" in js and "box.setAttribute('data-stale','1')" in js and js.index("if(d.html!==shown)") < js.index("V=d.v;mark(d);count()"))

    src = "".join(open(os.path.join(STACK, "stackshot/web/ui", n), encoding="utf-8").read() for n in ("render_js.py", "static/answer-box.js"))
    bsrc = open(os.path.join(STACK, "stackshot/web/ui/static/brief.js"), encoding="utf-8").read()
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


def part_wide_pages():
    """The board pages' width caps, read from the stylesheets (a browser check of the rendered widths is in tests/canvas_check.py).

A PC window (1152 CSS px is a 1440 px screen at 125% zoom) must not meet a narrow cap: the content column (`main`, which holds the header too) is at least 1200 px, and the item brief
page's item box has no cap of its own that would leave it narrower than the header. The sign-in, join and audits-notes reading widths stay.

    tests/run-suite page_sheets  -> exit 0 / 1"""
    import os, re, sys
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    from stackshot.web.ui import brief_assets
    from stackshot.web.ui.render import Board

    fails = []
    def check(name, cond, got=None):
        print(("ok   " if cond else "FAIL ") + name + ("" if cond or got is None else f": {got}"), flush=True)
        if not cond: fails.append(name)

    css = Board._css(None)
    caps = re.findall(r"(?:^|[};\n])main\{max-width:(\d+)px", css)
    check("the content column has one max-width, at least 1600 px (a 1920 px screen is used past the old 1232 px frame)", len(caps) == 1 and int(caps[0]) >= 1600, caps)
    meas = re.findall(r"\.md :is\(p,ul,ol,blockquote\)\{max-width:(\d+)px\}", css)
    check("running prose in an item's text keeps a reading measure of 900 to 1000 px, with no cap on tables and code", len(meas) == 1 and 900 <= int(meas[0]) <= 1000
          and not re.search(r"\.md[ >](?:table|pre)[^{]*\{[^}]*max-width:\d+px", css), meas)
    check("the item brief page's item box and its changed-notice have no max-width of their own",
          not re.search(r"#brief-page>\.(bitem|bchanged)\{[^}]*max-width", brief_assets.CSS), re.findall(r"#brief-page>\.b(?:item|changed)\{[^}]*\}", brief_assets.CSS))
    check("the canvas frame takes the width of its column", ".bcanvas>iframe{flex:none;width:100%" in brief_assets.CSS and ".imain .bcanvas>iframe{width:100%" in css)

    print(("ok" if not fails else "FAILED") + f": wide pages, {len(fails)} failed"); sys.exit(1 if fails else 0)


def part_look_fixtures():
    """Scenario test for the fixtures of the browser look checks: they must draw a page the way the live app does. A browser is not needed here.

The explain check opens saved pages from `file://` and the account-pages check serves two pages from a stand-in, so the logo beside the site title (`<img src="/favicon.svg?v=...">`) has no file behind it and the
screenshots showed a broken-image icon that the live app never shows. tests/_look_assets.py is what both fixtures use to give the logo its file: the real icon file (icons/favicon.svg, the one the board's own route serves).
This proves, against the real server, that

  * the pages those fixtures draw name the logo at /favicon.svg, and the real route answers it with the bytes of the file the fixtures use;
  * a page made ready for `file://` has no address left that a file has no answer for, and still shows the logo;
  * the stand-in's answer for the logo is the same bytes and type as the real route's, and any other address it does not know stays "not found".

    tests/run-suite page_sheets        -> exit 0 / 1"""
    import base64, os, re, sys

    SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
    sys.path.insert(0, SCR)
    import _home_look as HL

    fails, ran = [], []


    def check(name, cond, got=None):
        ran.append(name)
        if not cond:
            fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:1200]}" if got is not None else ""), flush=True)


    LOGO = re.compile(r'<img\b[^>]*\bsrc="(/favicon\.svg(?:\?v=[0-9a-f]+)?)"')

    env = HL.start()
    try:
        import httpx
        import _look_assets as LA
        client = httpx.Client(base_url=env.base, follow_redirects=False, timeout=20)
        ck = env.cookie(HL.ADA); client.cookies.set(ck["name"], ck["value"])
        pages = {}
        for path in ("/runners", "/audits"):
            r = client.get(path, headers=HL.NAV)
            check(f"{path} answers a page", r.status_code == 200, (r.status_code, r.text[:120]))
            pages[path] = r.text
            m = LOGO.search(r.text)
            check(f"{path}: the site title's logo is an image at /favicon.svg", m is not None, r.text[:300])
            if m is None:
                continue
            real = client.get(m.group(1), headers={"accept": "image/svg+xml,image/*"})
            check(f"{path}: the real route answers the logo's address with the icon file's bytes as SVG", real.status_code == 200 and real.content == LA.FAVICON.read_bytes() and "svg" in real.headers.get("content-type", ""),
                  (real.status_code, real.headers.get("content-type")))
            got = LA.asset(m.group(1))
            check(f"{path}: the stand-in answers the same address with the same bytes and type", got is not None and got[1] == real.content and got[0] == real.headers.get("content-type", "").split(";")[0], got and got[0])
            ready = LA.inline_favicon(r.text)
            check(f"{path}: a page made ready for file:// no longer has a logo image at /favicon.svg, and its logo is the icon's own bytes", LOGO.search(ready) is None
                  and ("data:image/svg+xml;base64," + base64.b64encode(real.content).decode()) in ready, ready[:200])
        check("an address the stand-in does not know stays unanswered", LA.asset("/nothing-here.svg") is None and LA.asset("/runners") is None)
        check("a page with no logo is left as it was", LA.inline_favicon("<p>x</p>") == "<p>x</p>")
    finally:
        env.stop()

    if fails:
        print(f"{len(fails)} of {len(ran)} checks failed"); sys.exit(1)
    print(f"ok: look fixtures, {len(ran)} checks")


_parts.main(__file__, "page_sheets", [("page_poll", part_page_poll, []), ("wide_pages", part_wide_pages, []), ("look_fixtures", part_look_fixtures, [])])
