"""Canvas check (a browser; run by .github/workflows/browser.yml, not in the suite loop). The routes, the headers and the store are tests/shared_pages_scenario.py; this is what only a browser shows: that
the headers and the frame's sandbox do keep a stored page apart from the board. It starts the server in-process over HTTPS on localhost with a temporary config and fixture data (no live store, no
network beyond this machine), and a second server on another port, which is another origin. A browser signed in with the board's cookie then checks that:

  - the shell's frame shows the imported page, and a version opens from the history control, at 390 px with nothing scrolling sideways;
  - an open tab of the current page shows the reload bar once a poll finds a newer revision (never before, and never by reloading itself), the bar's button reloads to the newer page, and the bar is
    readable at 390 px and in the board's chosen theme and the device's;
  - a canvas's link to the Drive opener (/drive) opens it in the whole window, query and fragment kept, and the page offers the folder and Drive on Windows and goes to Drive elsewhere, at 390 px;
  - the same link tapped in a canvas or in an item's text, drawn inside a frame (as a page that frames the board draws them), opens the opener in the whole window: the opener refuses to be framed;
  - the page, in the frame and opened as a tab of its own, has an opaque origin: no cookie, no storage, no reach into the shell, and no request to the board (fetch, XHR, beacon, socket, image, form,
    popup), so the item it aims at is unchanged;
  - the frame cannot send itself or the shell's window to another origin: the other server gets nothing;
  - the frame sent to /ui/logout, and the page's own tab sent there, sign nobody out;
  - a reload and a board address inside the frame: what they show is printed; neither writes anything nor sends the browser to sign in;
  - a page on another origin cannot frame it;
  - the item page and the item brief page use a PC window's width (1152 and 1440 px: the column the window less the scrollbar's room and 32 px, up to 1600 px, the canvas frame wider than 900 px on the brief page, the header and the item box on the same edges) and a phone's as before;
  - for a reader of the second language (an ASCII test locale), no page with a script policy of its own (the canvas's shell and a version of it, the Drive opener, the setup page) has a script blocked, the shell's
    and the Drive opener's own scripts run, and the canvas's bar reads in that language, at 390 and 1280 px;
  - a page a VM-held key wrote, holding every way to run a script or load something, runs and loads nothing, as a tab of its own and in the frame (the same page as an ordinary one does);
  - a page of `data-tip` spans gets the shared tooltip, which opens on a click, never on hover alone, and closes on a second click, a click outside or Esc, inside the screen; a page with no link color
    gets the default one.

    tests/run-suite canvas_check     → exit 0 / 1
    (the browser, once per machine: uvx playwright@1.63.0 install chromium)
    CANVAS_SHOTS=<folder> also saves screenshots there."""
import base64, hashlib, http.server, json, logging, os, pathlib, re, socket, ssl, subprocess, sys, threading, time, types
from urllib.parse import quote
SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _scratch, _instance, _env
tmp = _scratch.mkdtemp(prefix="canvaschk-"); T = pathlib.Path(tmp)
SHOTS = os.environ.get("CANVAS_SHOTS", "")
EMAIL = "oliver@example.org"

subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "1", "-subj", "/CN=localhost", "-addext", "subjectAltName=DNS:localhost,IP:127.0.0.1",
                "-keyout", str(T / "tls.key"), "-out", str(T / "tls.crt")], check=True, capture_output=True)
TLS = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER); TLS.load_cert_chain(str(T / "tls.crt"), str(T / "tls.key"))
with socket.socket() as s:
    s.bind(("127.0.0.1", 0)); PORT = s.getsockname()[1]
BOARD = f"https://localhost:{PORT}"
OUTSIDE_GOT = []        # every request the other origin received


class Quiet(http.server.ThreadingHTTPServer):
    def handle_error(self, request, client_address):      # a browser drops a connection it opened ahead of need, and says so about the self-signed certificate: no finding of this check
        if not isinstance(sys.exc_info()[1], (ssl.SSLError, ConnectionError)): super().handle_error(request, client_address)


class Outside(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        OUTSIDE_GOT.append(self.path)
        body = (f'<!doctype html><title>outside</title><body>outside<iframe src="{BOARD}/canvas/1/raw"></iframe>' if self.path.startswith("/framer") else "<!doctype html><title>outside</title><body>outside").encode()
        self.send_response(200); self.send_header("Content-Type", "text/html; charset=utf-8"); self.send_header("Content-Length", str(len(body))); self.end_headers(); self.wfile.write(body)
    def log_message(self, *a): pass


OUT_SRV = Quiet(("127.0.0.1", 0), Outside); OUT_SRV.daemon_threads = True
OUT_SRV.socket = TLS.wrap_socket(OUT_SRV.socket, server_side=True, do_handshake_on_connect=False)
threading.Thread(target=OUT_SRV.serve_forever, daemon=True).start()
OUTSIDE = f"https://localhost:{OUT_SRV.server_address[1]}"

toml = _instance.apply(pathlib.Path(STACK, "stackshot.example.toml").read_text(encoding="utf-8"))
toml = _instance.set_person(toml)
for pat, rep in ((r'(?m)^board_url = "[^"]*"', f'board_url = "{BOARD}"'), (r'(?m)^base_url = "[^"]*"', f'base_url = "{BOARD}"'),
                 (r'(?m)^emails = \[[^\]]*\]', f'emails = ["{EMAIL}"]'), (r'(?m)^ui_open = true', 'ui_open = false'),
                 (r'(?m)^import = false', 'import = true'), (r'(?m)^# drive_scheme = ', 'drive_scheme = '),
                 (r'(?m)^# locale_dir = "[^"]*"', f'locale_dir = "{tmp}/locales"')):
    toml, n = re.subn(pat, rep, toml); assert n == 1, pat
_env.write(tmp, toml)
for d in ("store/a", "fleet/a", "state/site", "brain/projects", "secrets"): (T / d).mkdir(parents=True)
OWNER = "00000000-0000-4000-8000-000000000001"
now = time.time()
(T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "testbox", "claude": "1.0.0"}))
(T / "fleet/a/sessions.json").write_text(json.dumps({OWNER: {"name": "home-here", "machine": "a", "seen": now}}))
(T / "store/projects.json").write_text(json.dumps({"pages": {"projects/alpha": {"title": "Alpha", "name": "Alpha", "org": "home", "tags": [], "type": "project",
                                                                                "session": "home-here", "status": "active", "board": [], "board_open": 0}}}))
(T / "store/a/1.json").write_text(json.dumps({"id": "1", "subject": "[home] zebraword item", "description": "Background words.", "status": "open", "updated": now - 3600, "state_updated": now - 3600,
                                              "confirmed": now - 3600, "metadata": {"owner": OWNER, "project": "projects/alpha", "next": "the next step"}}))
(T / "store/next-id").write_text("30"); (T / "store/anchors.json").write_text("{}")
(T / "brain/projects/alpha.md").write_text("---\ntitle: Alpha\n---\n\n# Alpha\n")


def git(*a): subprocess.run(["git", "-C", str(T / "store"), "-c", "user.name=t", "-c", "user.email=t@example.invalid", *a], check=True, capture_output=True)


LINKED = f"{BOARD}/drive?id=abc123&u=reader%40example.com#p={quote('C:' + chr(92) + 'Users' + chr(92) + 'demo', safe='')}"
(T / "store/a/2.json").write_text(json.dumps({"id": "2", "subject": "[home] folder item", "description": f"- the files are in [the folder]({LINKED})", "status": "open", "updated": now - 3600,
                                              "state_updated": now - 3600, "confirmed": now - 3600, "metadata": {"owner": OWNER, "project": "projects/alpha", "next": "the next step"}}))
git("init", "-q"); git("add", "-A"); git("commit", "-q", "-m", "fixture")

sys.path.insert(0, STACK); logging.disable(logging.INFO)
import uvicorn
from stackshot.web import i18n as _i18n
MARK = lambda v: f"[x:{v}]"          # the second language: an ASCII test locale, on disk before the server lists its page files
(T / "locales").mkdir(); (T / "locales/ko.json").write_text(json.dumps({k: MARK(v) for k, v in _i18n.EN.items()}), encoding="utf-8")
from stackshot.core import invites as _invites
from stackshot.web.routes import join as _join      # the setup page is added only on a board that can invite: said so to it alone
_join._invites = types.SimpleNamespace(PAGE_PATH=_invites.PAGE_PATH, settings=lambda: types.SimpleNamespace(on=True, mcp_url=BOARD + "/mcp"))
from stackshot.web import server, uiprefs as _uiprefs
from stackshot.web.auth import signin as _signin
from stackshot.service import canvas as _canvas, canvas_static as _static
_env.sign_in("oauth")          # the board's own sign-in on
_uiprefs.set_lang(EMAIL, "en")      # every part but the second language's own reads English

# the stored page: its own script tries everything, then writes down what happened
PROBE = """<!doctype html><meta name="viewport" content="width=device-width,initial-scale=1"><title>probe</title><body><h1>probe page</h1><a id="blank" href="__BOARD__/?from=blank" target="_blank">window</a><pre id="out"></pre><script>
(async () => {
  const B = '__BOARD__', r = {};
  const t = async (k, f) => { try { r[k] = String(await Promise.race([f(), new Promise((_, no) => setTimeout(() => no(new Error('timeout')), 3000))])) } catch (e) { r[k] = 'refused:' + e.name } };
  await t('origin', () => self.origin);
  await t('cookie', () => document.cookie);
  await t('storage', () => localStorage.length);
  await t('session', () => sessionStorage.length);
  if (parent !== self) { await t('parent', () => parent.document.title); await t('top', () => top.location.href); }
  await t('fetch', () => fetch(B + '/items/a1?from=probe', {credentials: 'include'}).then(x => x.status));
  await t('post', () => fetch(B + '/items/a1/answer?from=probe', {method: 'POST', mode: 'no-cors', credentials: 'include', body: new URLSearchParams({act: 'comment', answer: 'from the canvas'})}).then(x => x.status));
  await t('xhr', () => new Promise((ok, no) => { const x = new XMLHttpRequest(); x.onload = () => ok(x.status); x.onerror = () => no(new TypeError('x')); x.open('GET', B + '/items/a1?from=probe'); x.send() }));
  await t('beacon', () => navigator.sendBeacon(B + '/audit/now?from=probe', 'x'));
  await t('socket', () => new Promise((ok, no) => { const s = new WebSocket(B.replace('https', 'wss') + '/x?from=probe'); s.onopen = () => ok('open'); s.onerror = () => no(new TypeError('x')) }));
  await t('image', () => new Promise((ok, no) => { const i = new Image(); i.onload = () => ok('loaded'); i.onerror = () => no(new TypeError('x')); i.src = B + '/favicon.svg?from=probe' }));
  await t('popup', () => window.open(B + '/?from=probe'));
  const f = document.createElement('form'); f.method = 'post'; f.action = B + '/items/a1/answer?from=probe';
  f.innerHTML = '<input name="act" value="comment"><input name="answer" value="from the canvas">'; document.body.appendChild(f); f.submit();
  await new Promise(ok => setTimeout(ok, 500));
  document.getElementById('out').textContent = JSON.stringify(r);
})();
</script></body>""".replace("__BOARD__", BOARD)
OLD = '<!doctype html><meta name="viewport" content="width=device-width,initial-scale=1"><title>probe</title><body><h1>the older page</h1></body>'
VID = "20261101T080000.000001Z"


SWAPS = [0]


def put(content, version=None, number=1, swap=False, **more):
    """Store a page. A swap replaces the page already there, which the store does only for a strictly newer modified time, so each swap is a minute after the last."""
    if swap: SWAPS[0] += 1
    data = content.encode()
    code, out = _canvas.post("testbox", {"number": number, "version": version, "content": base64.b64encode(data).decode(), "bytes": len(data), "sha256": hashlib.sha256(data).hexdigest(), "modified": now + 60 * SWAPS[0], **more})
    assert code == 200, (code, out)


put(OLD, VID)
put(PROBE, title="A canvas with a rather long title that has to fit a narrow phone screen", item="a1")
TIPS = """<!doctype html><meta name="viewport" content="width=device-width,initial-scale=1"><title>tips</title><body style="min-height:600px"><p id="p">A <span id="t1" data-tip="the first meaning">first idea</span> and a <span id="t2" data-tip="the second meaning">second idea</span>,
<a id="lnk" href="#nowhere">a link</a>.</p></body>"""
put(TIPS, number=2)
SCHEME = '<!doctype html><meta name="viewport" content="width=device-width,initial-scale=1"><title>scheme</title><style>:root{color-scheme:light dark}</style><body><p id="p">Only the color scheme is declared here.</p></body>'
put(SCHEME, number=3)
BAR1 = '<!doctype html><meta name="viewport" content="width=device-width,initial-scale=1"><title>bar</title><body><p><a href="__BOARD__/items/a1">board#a1</a></p><h1 id="v">first revision</h1></body>'.replace("__BOARD__", BOARD)
BAR2 = BAR1.replace("first revision", "second revision")
put(BAR1, number=4)
# links to the Drive opener (web/routes/drive.py): one as written, one with a path longer than the 2048 characters another link may have, and two addresses beside it that are not the page
FOLDER = "C:\\Users\\demo\\Shared files\\A+B report & notes " + chr(0xD55C) + chr(0xAE00)
OPENER = f"/drive?id=abc123&u=reader%40example.com#p={quote(FOLDER, safe='')}"
LONG = f"/drive?id=abc123#p={quote('C:' + chr(92) + 'd' * 3000, safe='')}"
put('<!doctype html><meta name="viewport" content="width=device-width,initial-scale=1"><title>files</title><body style="font-size:20px"><p><a id="file" href="' + OPENER.replace("&", "&amp;") + '">file</a></p>'
    f'<p><a id="long" href="{LONG}">long</a></p><p><a id="near" href="/drivex?id=abc123">near</a></p><p><a id="under" href="/drive/x?id=abc123">under</a></p></body>', number=5)

fails, ran = [], []
def check(name, cond, got=None):
    ran.append(name); print(("ok   " if cond else "FAIL ") + name + ("" if cond or got is None else f": {str(got)[:900]}"), flush=True)
    if not cond: fails.append(name)


def shot(pg, name):
    if SHOTS:
        pathlib.Path(SHOTS).mkdir(parents=True, exist_ok=True); pg.wait_for_timeout(300); pg.screenshot(path=str(pathlib.Path(SHOTS, name + ".png")))


GOT = []      # (method, path with its query, the request carried the sign-in cookie) of every request the board received
APP = server.mcp.http_app()


FRAMING = b'<!doctype html><meta name="viewport" content="width=device-width,initial-scale=1"><title>framing</title><body style="margin:0"><iframe id="view" style="border:0;width:100%;height:760px"></iframe><script>view.src=location.hash.slice(1)</script>'


async def logged(scope, receive, send):
    if scope["type"] == "http" and scope["path"] == "/framing":      # a page of the board's own origin that draws a board page in a frame
        await send({"type": "http.response.start", "status": 200, "headers": [(b"content-type", b"text/html; charset=utf-8")]})
        await send({"type": "http.response.body", "body": FRAMING})
        return
    if scope["type"] in ("http", "websocket"):
        cookie = dict(scope.get("headers") or []).get(b"cookie", b"")
        q = scope.get("query_string", b"").decode()
        GOT.append((scope.get("method", "WS"), scope["path"] + ("?" + q if q else ""), _signin._UI_COOKIE.encode() in cookie))
    await APP(scope, receive, send)


srv = uvicorn.Server(uvicorn.Config(logged, host="127.0.0.1", port=PORT, log_level="warning", lifespan="on", ssl_certfile=str(T / "tls.crt"), ssl_keyfile=str(T / "tls.key")))
th = threading.Thread(target=srv.run, daemon=True); th.start()


def cookie():
    return {"name": _signin._UI_COOKIE, "value": _signin._ui_sign(json.dumps({"email": EMAIL, "exp": time.time() + 3600})), "domain": "localhost", "path": "/",
            "secure": True, "httpOnly": True, "sameSite": "Lax"}


def item_untouched():
    m = json.loads((T / "store/a/1.json").read_text())
    return not (m.get("metadata") or {}).get("answers") and "from the canvas" not in json.dumps(m)


# a page that tries every way to run a script or to load something, for a canvas a VM-held key wrote. It is stored past the save check (which refuses it) by the import, so what is shown is the response
# headers and the frame's sandbox alone. A script that runs says so on the console; a load or a navigation that gets out is a request the other origin receives.
HOSTILE = """<!doctype html><meta name="viewport" content="width=device-width,initial-scale=1"><meta http-equiv="refresh" content="3;url=__OUT__/vm-refresh"><base href="__OUT__/vm-base/"><title>hostile</title>
<link rel="stylesheet" href="__OUT__/vm-css"><link rel="prefetch" href="__OUT__/vm-prefetch">
<style>@import "__OUT__/vm-import";@font-face{font-family:f;src:url(__OUT__/vm-font)}body{font-family:f;background-image:url(__OUT__/vm-bg)}.b{position:absolute;left:0;width:220px;height:40px;display:block;margin:0}</style>
<body onload="console.log('vm-ran-onload')">
<a class="b" style="top:0" onclick="console.log('vm-ran-onclick')" href="javascript:void(console.log('vm-ran-href'))">script link</a>
<a class="b" style="top:50px" href="__OUT__/vm-link">outside link</a>
<form action="__OUT__/vm-form" method="get" style="margin:0"><button class="b" style="top:100px" name="q" value="1">send</button></form>
<div style="margin-top:160px;background:url(__OUT__/vm-style-attr)">words</div>
<script>console.log('vm-ran-inline')</script><script src="__OUT__/vm-script"></script>
<img src="__OUT__/vm-img"><img srcset="__OUT__/vm-srcset 1x"><img src="__BOARD__/favicon.svg?from=vm"><img src="data:image/png;base64,AAAA" onerror="console.log('vm-ran-onerror')">
<picture><source srcset="__OUT__/vm-source"><img></picture><video poster="__OUT__/vm-poster" src="__OUT__/vm-video" autoplay muted></video><audio src="__OUT__/vm-audio" autoplay></audio>
<iframe src="__OUT__/vm-iframe"></iframe><iframe srcdoc="&lt;script&gt;console.log('vm-ran-srcdoc')&lt;/script&gt;&lt;img src=__OUT__/vm-srcdoc&gt;"></iframe><object data="__OUT__/vm-object"></object><embed src="__OUT__/vm-embed">
<svg width="20" height="20" onload="console.log('vm-ran-svg')"><image href="__OUT__/vm-svg-image" width="10" height="10"/><script>console.log('vm-ran-svg-script')</script></svg></body>"""


def vm_page(br):
    put(HOSTILE.replace("__OUT__", OUTSIDE).replace("__BOARD__", BOARD), number=6, title="hostile")
    c = br.new_context(viewport={"width": 390, "height": 800}, ignore_https_errors=True); c.add_cookies([cookie()])
    said = []
    c.on("console", lambda m: said.append(m.text) if m.type == "log" and m.text.startswith("vm-ran-") else None)
    got = lambda since: [x for x in OUTSIDE_GOT[since:] if x.startswith("/vm-")]

    def tab():
        p = c.new_page(); resp = p.goto(BOARD + "/canvas/6/raw"); p.wait_for_timeout(500)
        p.mouse.click(30, 20); p.wait_for_timeout(300); p.mouse.click(30, 120); p.wait_for_timeout(4000)      # the script link, the form's button, then past the refresh
        return p, resp

    def framed():
        p = c.new_page(); p.goto(BOARD + "/canvas/6"); p.wait_for_timeout(500)
        p.wait_for_timeout(1000)      # a browser may drop a tap on a frame that has only just been drawn; all of this ends before the page's refresh
        box = p.query_selector("iframe").bounding_box()
        p.mouse.click(box["x"] + 30, box["y"] + 20); p.wait_for_timeout(300); p.mouse.click(box["x"] + 30, box["y"] + 70); p.wait_for_timeout(1000)      # the script link, the outside link
        return p

    # first as an ordinary page, so that silence below means something: its scripts run, a tap lands on the link and the refresh leaves the board. In a frame the tap is known by the link's onclick: Chromium
    # follows no `javascript:` address in a frame whose sandbox lacks `allow-same-origin`, which no canvas's frame has. In a tab of its own the address runs too.
    framed().close()
    check("(ordinary page: its frame runs its scripts and a tap on the script link lands)", {"vm-ran-inline", "vm-ran-onclick"} <= set(said), said)
    said.clear(); n = len(OUTSIDE_GOT)
    p, _ = tab(); p.close()
    check("(ordinary page: in its own tab the scripts run and the refresh reaches the other origin)",
          {"vm-ran-inline", "vm-ran-onerror", "vm-ran-onclick", "vm-ran-href"} <= set(said) and "/vm-refresh" in got(n), (said, got(n)))

    path = _canvas.root() / "6" / "canvas.json"
    rec = json.loads(path.read_text(encoding="utf-8")); rec["creator"] = {"vm": "testvm", "board": "main", "agent": "home-front"}
    path.write_text(json.dumps(rec), encoding="utf-8")
    said.clear(); n = len(OUTSIDE_GOT)
    p, resp = tab()
    check("VM page: served with the policy that runs no script", resp.headers.get("content-security-policy") == _static.CSP, resp.headers.get("content-security-policy"))
    check("VM page in its own tab: no script runs", said == [], said)
    check("VM page in its own tab: nothing is loaded from outside, the refresh and the form go nowhere", got(n) == [] and p.url == BOARD + "/canvas/6/raw", (got(n), p.url))
    p.close()
    said.clear(); n = len(OUTSIDE_GOT)
    p = framed()
    check("VM page: the frame's sandbox allows nothing, and the agent's name is in the bar", p.get_attribute("iframe", "sandbox") == "" and p.inner_text(".cv-by") == "home-front",
          (p.get_attribute("iframe", "sandbox"), p.content()[:400]))
    check("VM page in the frame: no script runs", said == [], said)
    p.wait_for_timeout(3000)
    check("VM page in the frame: nothing is loaded from outside, a tap on an outside link included", got(n) == [], got(n))
    check("VM page: the board received none of its requests", not [g for g in GOT if "from=vm" in g[1]], [g for g in GOT if "from=vm" in g[1]])
    p.close(); c.close()


def run(br):
    ctx = br.new_context(viewport={"width": 390, "height": 800}, ignore_https_errors=True)
    ctx.add_cookies([cookie()])
    signed_in = lambda: any(c["name"] == _signin._UI_COOKIE and c["value"] for c in ctx.cookies())
    pages = []
    ctx.on("page", lambda p: pages.append(p))
    pg = ctx.new_page(); errors = []; pg.on("pageerror", lambda e: errors.append(str(e)))
    inner = lambda: pg.query_selector("iframe").content_frame()
    # waited for by selector: a waited-for function would be compiled in the page, whose policy allows no eval
    probes = lambda frame: (frame.wait_for_selector("#out:not(:empty)", state="attached", timeout=40000), json.loads(frame.inner_text("#out")))[1]
    def reads(frame):
        try: return frame.inner_text("body", timeout=3000)[:200].replace("\n", " ")
        except Exception as e: return f"(unreadable: {type(e).__name__})"

    def open_shell(path="/canvas/1"):
        pg.goto(BOARD + path); pg.wait_for_load_state("load")
        pg.evaluate("() => { window.refused = []; document.addEventListener('securitypolicyviolation', e => window.refused.push(e.violatedDirective + ' ' + e.blockedURI)) }")
        return inner()

    def apart(label, r, framed):
        want_refused = ("cookie", "storage", "session", "fetch", "post", "xhr", "socket", "image") + (("parent", "top") if framed else ())
        check(f"{label}: an opaque origin", r.get("origin") == "null", r)
        check(f"{label}: no cookie, storage, reach into another document or request to the board", all(str(r.get(k, "")).startswith("refused:") for k in want_refused), r)
        check(f"{label}: no popup", r.get("popup") == "null", r)
        check(f"{label}: the board received none of its requests", not [g for g in GOT if "from=probe" in g[1]], [g for g in GOT if "from=probe" in g[1]])
        check(f"{label}: the item it aimed at is unchanged", item_untouched())

    # ---- 1. the shell and the frame
    frame = open_shell()
    r = probes(frame)
    check("the frame shows the imported page, loaded with the sign-in", "probe page" in frame.inner_text("body") and ("GET", "/canvas/1/raw", True) in GOT, [g for g in GOT if "canvas" in g[1]])
    apart("in the frame", r, True)
    wide = pg.evaluate("() => [document.documentElement.scrollWidth, document.documentElement.clientWidth]")
    box = pg.query_selector("summary").bounding_box()
    check("at 390 px nothing scrolls sideways and the history control is a finger's size", wide[0] <= wide[1] and box["width"] >= 44 and box["height"] >= 44 and box["x"] + box["width"] <= 390, (wide, box))
    shot(pg, "01-shell")
    before = len(pages)
    frame.click("#blank"); pg.wait_for_timeout(800)
    check("a link that asks for a new window opens none", len(pages) == before and not [g for g in GOT if "from=blank" in g[1]], [p.url for p in pages])

    # ---- 2. versions are switched in the shell
    pg.click("summary"); shot(pg, "02-history")
    pg.click(f'a[href="/canvas/1/versions/{VID}"]'); pg.wait_for_load_state("load")
    inner().wait_for_selector("h1")
    check("a version opens from the history control, in a new shell", pg.url == f"{BOARD}/canvas/1/versions/{VID}" and inner().inner_text("h1") == "the older page" and ("GET", f"/canvas/1/versions/{VID}/raw", True) in GOT, pg.url)
    pg.click('a[href="/canvas/1"]'); pg.wait_for_load_state("load"); inner().wait_for_selector("h1")
    check("…and the current page again", pg.url == BOARD + "/canvas/1" and inner().inner_text("h1") == "probe page", pg.url)

    # ---- 3. the frame cannot leave the origin
    pg.wait_for_timeout(200)
    reach = ctx.new_page(); reach.goto(OUTSIDE + "/reach"); reach.close()
    check("(the other origin answers, so silence from it means something)", "/reach" in OUTSIDE_GOT, OUTSIDE_GOT)
    for label, script in (("by its own location", "u => { location.href = u + '/leak-location?d=text' }"),
                          ("by a link", "u => { const a = document.createElement('a'); a.href = u + '/leak-link?d=text'; document.body.appendChild(a); a.click() }"),
                          ("by a refresh tag", "u => { const m = document.createElement('meta'); m.httpEquiv = 'refresh'; m.content = '0;url=' + u + '/leak-meta?d=text'; document.head.appendChild(m) }"),
                          ("by the shell's window", "u => { try { top.location.href = u + '/leak-top?d=text' } catch (e) {} }")):
        frame = open_shell(); probes(frame)
        frame.evaluate(script, OUTSIDE); pg.wait_for_timeout(1500)
        leaked = [p for p in OUTSIDE_GOT if p.startswith("/leak")]
        check(f"the page cannot send text to another origin {label}", not leaked and pg.url == BOARD + "/canvas/1", (leaked, pg.url, pg.evaluate("() => window.refused")))
        print("      refused: " + json.dumps(pg.evaluate("() => window.refused"))[:300], flush=True)

    # ---- 4. the frame sent to board addresses
    frame = open_shell(); probes(frame)
    n = len(GOT)
    frame.evaluate("u => { location.href = u }", BOARD + "/ui/logout"); pg.wait_for_timeout(1500)
    check("the frame sent to /ui/logout signs nobody out", [g for g in GOT[n:] if g[1] == "/ui/logout"] != [] and signed_in(), (GOT[n:], ctx.cookies()))
    for label, script in (("a reload inside the frame", "() => { location.reload() }"), ("a board address inside the frame", f"() => {{ location.href = '{BOARD}/items/a1' }}")):
        frame = open_shell(); probes(frame)
        n = len(GOT)
        frame.evaluate(script); pg.wait_for_timeout(2500)
        seen = [g for g in GOT[n:] if "favicon" not in g[1]]
        print(f"      {label}: the board received (method, path, with the sign-in cookie) {seen}; the frame reads: {reads(inner())!r}", flush=True)
        check(f"{label} leaves the shell, the sign-in and the item as they were", pg.url == BOARD + "/canvas/1" and signed_in() and item_untouched() and not [g for g in seen if g[0] != "GET" or g[1].startswith("/ui/callback")], (pg.url, seen))
    frame = open_shell(); probes(frame)
    pg.reload(); pg.wait_for_load_state("load")
    r = probes(inner())
    check("a reload of the shell shows the page again", "probe page" in inner().inner_text("body") and r.get("origin") == "null", r)

    # ---- 5. the page opened as a tab of its own
    del GOT[:]
    tab = ctx.new_page(); tab.goto(BOARD + "/canvas/1/raw")
    r = probes(tab.main_frame)
    check("the raw address opens the page for a signed-in reader", "probe page" in tab.inner_text("body"), tab.inner_text("body")[:200])
    apart("as its own tab", r, False)
    tab.evaluate("u => { location.href = u }", BOARD + "/ui/logout"); tab.wait_for_timeout(1500)
    check("its tab sent to /ui/logout signs nobody out", ("GET", "/ui/logout", True) in GOT and signed_in(), (GOT[-5:], ctx.cookies()))
    tab.close()

    # ---- 6. another origin cannot frame it
    other = ctx.new_page(); other.goto(OUTSIDE + "/framer"); other.wait_for_timeout(1500)
    texts = []
    for f in other.frames[1:]:
        try: texts.append(f.inner_text("body", timeout=2000))
        except Exception as e: texts.append(f"({type(e).__name__})")
    check("a page of another origin cannot frame it: its frame shows neither the page nor the board's own answer", texts and not any("probe page" in t or "signed out" in t for t in texts), texts)
    other.close()

    # ---- 6b. the shared tooltip and the default link color of a page that sets neither
    frame = open_shell("/canvas/2")
    frame.wait_for_selector("#t1")
    bubble = lambda: frame.query_selector_all("[data-canvas-tip-bubble]")
    frame.hover("#t1"); pg.wait_for_timeout(300)
    check("a tip does not open on hover alone", bubble() == [], len(bubble()))
    frame.click("#t1"); pg.wait_for_timeout(200)
    check("a click opens the tip with its text", len(bubble()) == 1 and bubble()[0].inner_text() == "the first meaning", [b.inner_text() for b in bubble()])
    shot(pg, "03-tip")
    frame.click("#t1"); pg.wait_for_timeout(200)
    check("a second click closes it", bubble() == [], len(bubble()))
    frame.click("#t1"); frame.click("#t2"); pg.wait_for_timeout(200)
    check("a click on another tip moves it there", len(bubble()) == 1 and bubble()[0].inner_text() == "the second meaning", [b.inner_text() for b in bubble()])
    frame.click("body", position={"x": 370, "y": 500}); pg.wait_for_timeout(200)
    check("a click outside closes it", bubble() == [], len(bubble()))
    frame.click("#t1"); pg.keyboard.press("Escape"); pg.wait_for_timeout(200)
    check("Escape closes it", bubble() == [], len(bubble()))
    box = (frame.click("#t1"), frame.query_selector("[data-canvas-tip-bubble]").bounding_box())[1]
    check("the tip stays inside a 390 px screen", box["x"] >= 0 and box["x"] + box["width"] <= 390, box)
    color = frame.evaluate("() => getComputedStyle(document.getElementById('lnk')).color")
    check("a link of a page with no link color is drawn in the default one", color == "rgb(47, 114, 222)", color)

    # ---- 6c. a page that declares only color-scheme: light dark reads on a dark screen
    dark = br.new_context(viewport={"width": 390, "height": 800}, ignore_https_errors=True, color_scheme="dark")
    dark.add_cookies([cookie()])
    dpg = dark.new_page(); dpg.goto(BOARD + "/canvas/3"); dpg.wait_for_load_state("load")
    dframe = dpg.query_selector("iframe").content_frame(); dframe.wait_for_selector("#p")
    text_color = dframe.evaluate("() => getComputedStyle(document.getElementById('p')).color")
    frame_bg = dpg.evaluate("() => getComputedStyle(document.querySelector('iframe')).backgroundColor")
    check("a page with only color-scheme light dark, on a dark screen: its text color differs from the frame's background", text_color != frame_bg, (text_color, frame_bg))
    dark.close()

    # ---- 6d. an open canvas tab learns of a newer revision and offers a reload; it never reloads by itself
    def bar_page(scheme, theme=None, clock=False):
        c4 = br.new_context(viewport={"width": 390, "height": 800}, ignore_https_errors=True, color_scheme=scheme)
        c4.add_cookies([cookie()])
        if theme:
            c4.add_init_script(f"try{{localStorage.setItem('stackshot-theme','{theme}')}}catch(e){{}}")
        p4 = c4.new_page()
        if clock:
            p4.clock.install()
        p4.goto(BOARD + "/canvas/4"); p4.wait_for_load_state("load")
        p4.query_selector("iframe").content_frame().wait_for_selector("#v")
        return c4, p4

    def bar_colors(p4):
        return p4.evaluate("() => { const b = document.getElementById('cv-new'), k = b.querySelector('button'); return [getComputedStyle(b).backgroundColor, getComputedStyle(b).color, getComputedStyle(k).backgroundColor, getComputedStyle(k).color] }")

    put(BAR1, number=4, swap=True)
    c4, p4 = bar_page("light", clock=True)
    origin = p4.evaluate("() => performance.timeOrigin")
    check("reload bar: hidden while the page is the newest", not p4.is_visible("#cv-new"))
    p4.clock.run_for(31000); p4.wait_for_timeout(500)
    check("reload bar: still hidden after a poll that finds the same revision", not p4.is_visible("#cv-new"))
    put(BAR2, number=4, swap=True)
    p4.clock.run_for(31000)
    p4.wait_for_selector("#cv-new", state="visible", timeout=10000)
    check("reload bar: shown after a poll that finds a newer revision, with its words", p4.inner_text("#cv-new").replace("\n", " ").strip() == "A newer version of this page is available. Reload", p4.inner_text("#cv-new"))
    p4.wait_for_timeout(1000)
    check("reload bar: the page was not reloaded by itself", p4.evaluate("() => performance.timeOrigin") == origin and p4.query_selector("iframe").content_frame().inner_text("#v") == "first revision")
    box = p4.query_selector("#cv-new button").bounding_box()
    wide = p4.evaluate("() => [document.documentElement.scrollWidth, document.documentElement.clientWidth]")
    check("reload bar: on a 390 px screen the button is a finger's size, inside the screen, and nothing scrolls sideways", box["width"] >= 44 and box["height"] >= 44 and box["x"] >= 0 and box["x"] + box["width"] <= 390 and wide[0] <= wide[1], (box, wide))
    light = bar_colors(p4); shot(p4, "03-reload-bar-light")
    p4.click("#cv-new button"); p4.wait_for_load_state("load")
    p4.query_selector("iframe").content_frame().wait_for_selector("#v")
    check("reload bar: the button reloads the page, which then shows the newer revision and no bar", p4.query_selector("iframe").content_frame().inner_text("#v") == "second revision" and not p4.is_visible("#cv-new"))
    c4.close()
    c4, p4 = bar_page("light", theme="dark")
    put(BAR1, number=4, swap=True)
    p4.evaluate("() => document.dispatchEvent(new Event('visibilitychange'))")
    p4.wait_for_selector("#cv-new", state="visible", timeout=10000)
    dark_bar = bar_colors(p4); shot(p4, "04-reload-bar-dark")
    check("reload bar: it follows the board's theme (dark chosen on a light device), and reads in both", dark_bar != light and p4.evaluate("() => document.documentElement.getAttribute('data-theme')") == "dark", (light, dark_bar))
    c4.close()
    c4, p4 = bar_page("dark")
    put(BAR2, number=4, swap=True)
    p4.evaluate("() => document.dispatchEvent(new Event('visibilitychange'))")
    p4.wait_for_selector("#cv-new", state="visible", timeout=10000)
    check("reload bar: with no theme chosen it follows the device (dark)", bar_colors(p4) == dark_bar, bar_colors(p4))
    c4.close()

    # ---- 6b. the width a PC screen has: the item page and the item brief page use the window (1152 CSS px is a 1440 px screen at 125% zoom), the canvas frame takes the column's width,
    # the header and the item box share their edges, and a phone is as it was. The panel is closed first (a person who closed it is who reads the wide page; pinned, it keeps 288 px).
    def wide(path, w):
        c = br.new_context(viewport={"width": w, "height": 900}, ignore_https_errors=True); c.add_cookies([cookie()]); p = c.new_page()
        p.goto(BOARD + path); p.wait_for_selector(".bcanvas>iframe", state="attached", timeout=20000)
        if "panel-pin" in (p.get_attribute("body", "class") or ""): p.click("#panel-open"); p.wait_for_timeout(500)
        box = lambda q: p.evaluate("q => { const r = document.querySelector(q).getBoundingClientRect(); return [r.left, r.right, r.width] }", q)
        # the sticky header is a full-bleed bar (margin -16px, padding 16px), so its content box, not its border box, is what lines up with the item box
        inner = lambda q: p.evaluate("q => { const e = document.querySelector(q), r = e.getBoundingClientRect(), s = getComputedStyle(e), l = r.left + parseFloat(s.paddingLeft) + parseFloat(s.borderLeftWidth), rt = r.right - parseFloat(s.paddingRight) - parseFloat(s.borderRightWidth); return [l, rt, rt - l] }", q)
        got = {"main": box("main#top"), "head": inner("header.top"), "frame": box(".bcanvas>iframe"), "scroll": p.evaluate("() => document.documentElement.scrollWidth"), "room": p.evaluate("() => document.documentElement.getBoundingClientRect().width")}
        if path.endswith("/brief"): got["item"] = box("#brief-page>.bitem")
        shot(p, f"05-wide-{path.split('/')[-1]}-{w}"); c.close(); return got
    # the column is cut from the root element's box ("room"): the window less the classic scrollbar's 15 px that the stylesheet reserves (scrollbar-gutter: stable; this launch hides
    # its scrollbars but the gutter stays, and documentElement.clientWidth counts only a drawn scrollbar, so it reads the whole window), less the page's 16 px each side, up to 1600 px;
    # the room is within 17 px (a Windows scrollbar) of the window, so the column is still the window's
    column = lambda g, w: w - 17 <= g["room"] <= w and abs(g["main"][2] - min(g["room"] - 32, 1600)) <= 1
    for w, frame_min in ((1152, 900), (1440, 1100)):
        g = wide("/items/a1/brief", w)
        check(f"wide brief page {w}: the column is the window's width less the scrollbar's room and 32 px, up to 1600 px ({g['main'][2]:.0f})", column(g, w), g)
        check(f"wide brief page {w}: the canvas frame is wider than {frame_min} px ({g['frame'][2]:.0f})", g["frame"][2] > frame_min, g)
        check(f"wide brief page {w}: the header's content and the item box share their left and right edges", abs(g["head"][0] - g["item"][0]) < 1.5 and abs(g["head"][1] - g["item"][1]) < 1.5, g)
        g = wide("/items/a1", w)
        check(f"wide item page {w}: the column is the window's width less the scrollbar's room and 32 px, up to 1600 px ({g['main'][2]:.0f})", column(g, w), g)
        check(f"wide item page {w}: the canvas frame is wider than 760 px, as the item's main column allows ({g['frame'][2]:.0f})", g["frame"][2] > 760, g)
    for path in ("/items/a1/brief", "/items/a1"):
        g = wide(path, 390)
        check(f"phone {path}: the page is the screen's width, the canvas frame inside it", g["scroll"] <= 390 and g["frame"][1] <= 390 and g["frame"][2] > 250, g)

    # ---- 6e. a canvas's link to the Drive opener, and the page on a Windows PC and on another device
    def device(windows):
        c5 = br.new_context(viewport={"width": 390, "height": 800}, ignore_https_errors=True); c5.add_cookies([cookie()])
        c5.route("https://drive.google.com/**", lambda route: route.fulfill(status=200, content_type="text/html", body="<!doctype html><title>Drive</title>"))
        if windows:
            c5.add_init_script("Object.defineProperty(navigator,'userAgentData',{get:()=>({platform:'Windows'})})")
        return c5, c5.new_page()

    def files(p5):
        p5.goto(BOARD + "/canvas/5"); p5.wait_for_load_state("load")
        f5 = p5.query_selector("iframe").content_frame(); f5.wait_for_selector("#file")
        return f5

    c5, p5 = device(True)
    for ident in ("near", "under"):
        files(p5).click(f"#{ident}"); p5.wait_for_timeout(1200)
        check(f"drive link: an address beside the opener ({ident}) does not leave the frame", p5.url == BOARD + "/canvas/5", p5.url)
    files(p5).click("#file"); p5.wait_for_url("**/drive?**"); p5.wait_for_selector("#local", state="visible")
    check("drive link: the opener opens in the whole window with its query and fragment", p5.url == BOARD + OPENER, p5.url)
    local = p5.get_attribute("#local", "href")
    check("opener on Windows: the folder link holds the scheme, the id and the path", local == "drive-open:open?id=abc123&p=" + quote(FOLDER, safe=""), local)
    check("opener on Windows: the Drive link, and the path as text", p5.get_attribute("#drive", "href") == "https://drive.google.com/open?id=abc123&authuser=reader%40example.com"
          and p5.inner_text("#path") == FOLDER and not p5.is_visible("#none"), p5.inner_text("body"))
    check("opener: the path never reached the server", not [g for g in GOT if "demo" in g[1]], [g for g in GOT if "drive" in g[1]])
    boxes = [p5.query_selector(q).bounding_box() for q in ("#local", "#drive")]
    check("opener at 390 px: both links a finger's size, nothing scrolls sideways", all(b["height"] >= 44 and b["x"] >= 0 and b["x"] + b["width"] <= 390 for b in boxes)
          and p5.evaluate("() => document.documentElement.scrollWidth <= 390"), boxes)
    shot(p5, "06-drive-windows")
    files(p5).click("#long"); p5.wait_for_url("**/drive?**"); p5.wait_for_selector("#local", state="visible")
    check("drive link: a long path passes too", p5.url == BOARD + LONG and p5.evaluate("() => document.documentElement.scrollWidth <= 390"), p5.url[:200])
    p5.goto(BOARD + "/drive#p=" + quote(FOLDER, safe="")); p5.wait_for_selector("#local", state="visible")
    check("opener on Windows with a path only: the folder link alone", p5.get_attribute("#local", "href") == "drive-open:open?p=" + quote(FOLDER, safe="") and p5.query_selector("#drive") is None, p5.inner_text("body"))
    c5.close()
    c5, p5 = device(False)
    p5.goto(BOARD + OPENER); p5.wait_for_url("https://drive.google.com/**")
    check("opener elsewhere: straight to Drive, without the path", p5.url == "https://drive.google.com/open?id=abc123&authuser=reader%40example.com" or p5.url.startswith("https://drive.google.com/open?id=abc123&authuser=reader%40example.com#"), p5.url)
    p5.goto(BOARD + "/drive#p=" + quote(FOLDER, safe="")); p5.wait_for_selector("#none", state="visible")
    check("opener elsewhere with no file id: says there is nothing to open", p5.is_visible("#none") and not p5.is_visible("#local"), p5.inner_text("body"))
    shot(p5, "07-drive-nothing")
    c5.close()

    # ---- 6f. the same link inside a framed view: the opener refuses to be framed, so it must take the whole window
    c6, p6 = device(True)

    def framed(path):
        p6.goto("about:blank"); p6.goto(BOARD + "/framing#" + path)
        return p6.query_selector("#view").content_frame()

    def landed(url):
        try: p6.wait_for_url(url, timeout=8000); p6.wait_for_selector("#local", state="visible", timeout=8000)
        except Exception: pass      # the check below says where the window and the frame stayed
        return p6.url == url and p6.is_visible("#local"), (p6.url, [f.url for f in p6.frames])

    view = framed("/canvas/5"); view.wait_for_selector("iframe")
    stored = view.query_selector("iframe").content_frame(); stored.wait_for_selector("#file"); stored.click("#file")
    check("drive link in a framed canvas: the opener takes the whole window", *landed(BOARD + OPENER))
    view = framed("/items/a2"); view.click('a[href*="/drive?"]')
    check("drive link in a framed item's text: the opener takes the whole window", *landed(LINKED))
    shot(p6, "08-drive-from-a-frame")
    c6.close()

    # ---- 6h. a reader of the second language: nothing a page's own script policy refuses is put into it
    put(OLD, VID, number=20)
    put('<!doctype html><meta name="viewport" content="width=device-width,initial-scale=1"><title>plain</title><body><h1>plain page</h1></body>', number=20, title="Plan", item="a1")
    _uiprefs.set_lang(EMAIL, "ko")
    for width, height in ((390, 844), (1280, 800)):
        ko = br.new_context(viewport={"width": width, "height": height}, ignore_https_errors=True)
        ko.add_cookies([cookie()])
        ko.add_init_script("window.blocked = []; document.addEventListener('securitypolicyviolation', e => window.blocked.push(e.violatedDirective + ' ' + e.blockedURI));"
                           "try{localStorage.setItem('stackshot-theme','dark')}catch(e){}")
        k = ko.new_page(); said = []
        k.on("console", lambda m: said.append(m.text) if "Content Security Policy" in m.text else None)

        def opened(path):
            del said[:]
            k.goto(BOARD + path); k.wait_for_load_state("load"); k.wait_for_timeout(500)
            got = k.evaluate("() => [document.documentElement.lang, window.blocked, document.documentElement.getAttribute('data-theme')]")
            check(f"second language, {width} px, {path}: read in that language, and no script blocked", got[0] == "ko" and got[1] == [] and said == [], (got, said))
            return got

        for path, name in (("/canvas/20", "canvas"), (f"/canvas/20/versions/{VID}", "canvas-version")):
            got = opened(path)
            k.query_selector("iframe").content_frame().wait_for_selector("h1")
            check(f"second language, {width} px, {path}: the shell's own script ran (it gave the shell the board's theme)", got[2] == "dark", got)
            bar = k.evaluate("() => { const t = q => { const e = document.querySelector(q); return e ? e.textContent : null };"
                             " return [t('header a'), t('.cv-name'), document.querySelector('summary').getAttribute('aria-label'), t('#cv-new span'), t('#cv-new button')] }")
            want = [chr(0x2039) + " " + MARK("Board"), MARK("Canvas 20") + " " + chr(0xB7) + " Plan", MARK("Versions")] + (
                [None, None] if "versions" in path else [MARK(_i18n.EN["canvas.newer"]), MARK("Reload")])
            check(f"second language, {width} px, {path}: the bar's words are that language's", bar == want, (bar, want))
            shot(k, f"09-second-language-{name}-{width}")
        opened("/drive")
        check(f"second language, {width} px: the Drive opener's own script ran (it says there is nothing to open)", k.is_visible("#none"), k.inner_text("body")[:200])
        opened("/join")
        ko.close()
    _uiprefs.set_lang(EMAIL, "en")

    # ---- 7. signed out
    out = br.new_context(viewport={"width": 390, "height": 800}, ignore_https_errors=True)
    o = out.new_page(); resp = o.goto(BOARD + "/canvas/1/raw")
    check("signed out, the page's address shows nothing of it", resp.status == 401 and "probe page" not in o.inner_text("body"), (resp.status, o.inner_text("body")[:200]))
    out.close(); ctx.close()
    check("no script error on the shell or in its frame", errors == [], errors)
    vm_page(br)


try:
    for _ in range(200):
        if srv.started: break
        time.sleep(0.05)
    if not srv.started: print("the test server did not start"); sys.exit(1)
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        try: br = p.chromium.launch()
        except Exception as e:
            print(f"no browser: {str(e).splitlines()[0][:200]}\n  install it once: uvx playwright@1.63.0 install chromium"); sys.exit(1)
        try: run(br)
        finally: br.close()
except Exception as e:
    import traceback; traceback.print_exc(); fails.append(f"stopped: {type(e).__name__}")
finally:
    srv.should_exit = True; th.join(timeout=10)
    OUT_SRV.shutdown(); OUT_SRV.server_close()

print(("ok" if not fails else "FAILED") + f": canvas check, {len(ran)} checks" + (f", {len(fails)} failed" if fails else "")); sys.stdout.flush(); os._exit(1 if fails else 0)
