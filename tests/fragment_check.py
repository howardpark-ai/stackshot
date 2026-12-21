"""Fragment check (a browser; run by .github/workflows/browser.yml). A request with the header `X-Sala-Shell: 1` gets a board page as a content-only fragment (docs/board-ui.md), a request without it the full
page as before. The board root and an item page are drawn by the real app (a made-up board and its one member, in a temporary folder, no network). Checked:

  - with the header, each page has no document wrapper (no html, head, body, #layout), no summary panel, no panel button and no Sessions icon, and carries `Vary: X-Sala-Shell`, no validators;
  - without the header the page is the full page (html, body, the panel, the panel button, the Sessions icon for the owner) and carries the same Vary;
  - a signed-out request with the header gets a bare 401: no body, no redirect;
  - a fragment dropped into a host element of a scratch page renders (the page's own header and main) and its scripts run, raising no script error;
  - `window.SSI_init(root)` called two and three times leaves the same listeners on document and window, and one click runs one handler (one registered by a part of the fragment itself).

    tests/run-suite fragment_check     -> exit 0 / 1
    (the browser, once per machine: uvx playwright@1.63.0 install chromium)"""
import http.server, json, logging, os, pathlib, re, subprocess, sys, threading, time
SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _scratch, _instance, _look_assets
sys.path.insert(0, STACK)
tmp = _scratch.mkdtemp(prefix="fragment-check-"); T = pathlib.Path(tmp)
BOARD = "https://board.example.invalid"
NAME = "northwind"
ADA = "ada@example.invalid"
SECRET = "[masked secret]" + "s" * 32
(T / "secrets").mkdir()
(T / "secrets/identity").write_text(SECRET)
(T / "secrets/board-token").write_text("token-board-" + "t" * 40)
for f in (T / "secrets").iterdir():
    f.chmod(0o600)

toml = _instance.apply(_instance.base_toml())
toml = toml.replace('session_links = "~/.local/state/salamander/fleet"', 'session_links = ""', 1); assert 'session_links = ""' in toml
for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"),
                 ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"), ("project_touch", f"{tmp}/touch"), ("rules", f"{tmp}/RULES.md"), ("timezone", "Asia/Dubai")):
    toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
toml = _instance.set_person(toml, "ada")
for pat, rep in ((r'(?m)^prefixes = .*$', 'prefixes = ["[work] "]'), (r'(?m)^board_url = "[^"]*"', f'board_url = "{BOARD}"'), (r'(?m)^base_url = "[^"]*"', f'base_url = "{BOARD}"'),
                 (r'(?m)^emails = \[[^\]]*\]', f'emails = ["{ADA}"]'), (r'(?m)^ui_open = true', 'ui_open = false'), (r'(?m)^panel = true', 'panel = true')):
    toml, n = re.subn(pat, rep, toml); assert n == 1, pat
(T / "stackshot.toml").write_text(toml, encoding="utf-8")
(T / "RULES.md").write_text("# rules\n\n" + "- a rule the connector serves, long enough to count as a rulebook.\n" * 20, encoding="utf-8")
os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off", STACKSHOT_FLEET_DIR=f"{tmp}/fleet"); os.environ.pop("STACKSHOT_URL", None)
for d in ("store/a", "fleet/a", "state/anchors", "brain/projects", "touch"): (T / d).mkdir(parents=True)
now = time.time(); H = 3600
(T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "box-a", "claude": "1.0.0"}))
(T / "store/a/1.json").write_text(json.dumps({"id": "1", "subject": "[work] the agent job", "description": "- A fixture item.", "status": "open", "updated": now - 3 * H, "state_updated": now - 3 * H,
    "confirmed": now - 3 * H, "metadata": {"project": "projects/alpha", "mover": "alpha-build", "next": "alpha-build: build it"}}))
(T / "store/next-id").write_text("40"); (T / "store/anchors.json").write_text("{}")
git = lambda *a: subprocess.run(["git", "-C", f"{tmp}/store", "-c", "user.name=t", "-c", "user.email=t@example.invalid", *a], check=True, capture_output=True)
git("init", "-q"); git("add", "-A"); git("commit", "-q", "-m", "fixture")

logging.disable(logging.INFO)
fails, ran = [], []


def check(name, cond, got=None):
    ran.append(name)
    if not cond:
        fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:900]}" if got is not None else ""), flush=True)


from starlette.testclient import TestClient
from stackshot.web import server, publish as _web_publish, ui as _ui
from stackshot.web.auth import signin as _signin
from stackshot.core import config as _cfg
from stackshot.web.tools import anchors as _wt_anchors, route as _wt_route
from stackshot.audit import audit as _audit, audit_overview as _ov
from stackshot.web import runners as _runners
from stackshot.github import ghsync as _gh

_web_publish._publish = _wt_anchors._publish = _wt_route._publish = lambda: None
_cfg.CFG["sessions_proxy"] = {"url": "https://127.0.0.1:9", "host": "sessions.example.test"}      # a named manager listener: the owner's header carries the Sessions icon (nothing is sent to it)
_signin._ui_client_id = lambda: "test-client"
_signin._auth_mode = lambda: "google"
_audit.status = lambda *a, **k: {"enabled": True, "running": False, "last": None}
_ov.card = lambda *a, **k: {"groups": [], "note": ""}
_runners.enabled = lambda: False

HDR = {"X-Sala-Shell": "1"}
ITEM = _gh.item_path("a1")
PATHS = {"home": "/", "item": ITEM}
FULL, FRAG = {}, {}
FRAME_MARKS = ("<html", "<head>", "<body", "</body", 'id="layout"', 'id="panel"', 'id="panel-open"', 'id="panel-edge"', 'id="panel-scrim"', 'class="b ico sbtn"', 'id="reload"', 'id="totop"')
app = server.mcp.http_app()
COOKIE = _signin._ui_sign(json.dumps({"email": ADA, "exp": time.time() + 3600}))
with TestClient(app, base_url=BOARD, raise_server_exceptions=False) as c:
    for key, path in PATHS.items():
        c.cookies.clear(); c.cookies.set(_signin._UI_COOKIE, COOKIE)
        full = c.get(path, follow_redirects=False)
        frag = c.get(path, headers=HDR, follow_redirects=False)
        FULL[key], FRAG[key] = full, frag
        check(f"{key}: the full page answers 200 ({full.status_code}, {full.headers.get('location')})", full.status_code == 200)
        check(f"{key}: the fragment answers 200 ({frag.status_code})", frag.status_code == 200)
        check(f"{key}: the full page carries Vary: X-Sala-Shell", "x-sala-shell" in full.headers.get("vary", "").lower(), full.headers.get("vary"))
        check(f"{key}: the fragment carries Vary: X-Sala-Shell", "x-sala-shell" in frag.headers.get("vary", "").lower(), frag.headers.get("vary"))
        check(f"{key}: the fragment carries no validator", "etag" not in frag.headers and "last-modified" not in frag.headers, dict(frag.headers))
        for mark in FRAME_MARKS:
            check(f"{key}: the fragment has no {mark}", mark not in frag.text, frag.text[:300])
        for mark in ("<!doctype", "<html", "<body", 'id="layout"', 'id="panel"', 'id="panel-open"', 'class="b ico sbtn"'):
            check(f"{key}: the full page keeps {mark}", mark in full.text.lower() or mark in full.text, full.text[:200])
        check(f"{key}: the fragment holds the page's main, its marker, its styles and its init entry", all(x in frag.text for x in ('<main', 'data-ss-fragment="1"', "<style data-ss-style>", "window.SSI_init", 'data-ss-part')), frag.text[:300])
        check(f"{key}: the fragment is no longer than the full page", len(frag.text) < len(full.text), (len(frag.text), len(full.text)))
        c.cookies.clear()
        out = c.get(path, headers=HDR, follow_redirects=False)
        check(f"{key}: signed out with the header, a bare 401 (not a redirect, no body) ({out.status_code}, {len(out.content)})", out.status_code == 401 and out.content == b"", out.headers)
        check(f"{key}: the signed-out 401 carries the Vary too", "x-sala-shell" in out.headers.get("vary", "").lower(), out.headers)
        out = c.get(path, follow_redirects=False)
        check(f"{key}: signed out without the header, the sign-in as before ({out.status_code})", out.status_code in (302, 401), out.status_code)
check("the item fragment names the item", "agent job" in FRAG["item"].text, FRAG["item"].text[:300])
# the other pages that open with the same frame helpers: the same stage covers them, shown here without a browser
OTHER = ("/closed", "/projects", "/audits", "/search?q=job")
with TestClient(app, base_url=BOARD, raise_server_exceptions=False) as c:
    for path in OTHER:
        c.cookies.clear(); c.cookies.set(_signin._UI_COOKIE, COOKIE)
        full, frag = c.get(path, follow_redirects=False), c.get(path, headers=HDR, follow_redirects=False)
        if full.status_code != 200:
            print(f"note: {path} answers {full.status_code} on this fixture; not checked", flush=True); continue
        check(f"{path}: the fragment has no frame ({[m for m in FRAME_MARKS if m in frag.text]})", frag.status_code == 200 and all(m not in frag.text for m in FRAME_MARKS) and "<main" in frag.text, frag.text[:200])
        check(f"{path}: the full page and the fragment both carry the Vary", all("x-sala-shell" in r.headers.get("vary", "").lower() for r in (full, frag)), (full.headers, frag.headers))
print(f"drew {len(FRAG)} fragments: {[len(v.text) for v in FRAG.values()]}", flush=True)

HOST = """<!doctype html><html><head><meta charset="utf-8"><title>host</title></head><body><div id="host"></div><script>
window.__live = {}; window.__n = 0;
(function(){var P=EventTarget.prototype,a=P.addEventListener,r=P.removeEventListener;
function k(t,ty,f){return (t===document?'D':t===window?'W':'E')+'|'+ty+'|'+String(f)}
P.addEventListener=function(ty,f,o){if(this===document||this===window){var key=k(this,ty,f);window.__live[key]=(window.__live[key]||0)+1}return a.call(this,ty,f,o)};
P.removeEventListener=function(ty,f,o){if(this===document||this===window){var key=k(this,ty,f);if(window.__live[key])window.__live[key]--}return r.call(this,ty,f,o)}})();
</script></body></html>"""


class H1(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        p = self.path.split("?", 1)[0]
        icon = _look_assets.asset(p)
        if icon is not None:
            self.send_response(200); self.send_header("Content-Type", icon[0]); self.end_headers(); self.wfile.write(icon[1]); return
        if p == "/host":
            body, ct = HOST, "text/html; charset=utf-8"
        elif p.startswith("/frag/") and p[6:] in FRAG:
            body, ct = FRAG[p[6:]].text, "text/plain; charset=utf-8"
        else:
            self.send_response(404); self.end_headers(); return
        self.send_response(200); self.send_header("Content-Type", ct); self.end_headers(); self.wfile.write(body.encode("utf-8"))

    def log_message(self, *a):
        pass


srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H1)
threading.Thread(target=srv.serve_forever, daemon=True).start()
ORIGIN = f"http://127.0.0.1:{srv.server_address[1]}"
# what the shell does after a swap: the fragment's scripts run as inserted (a contextual fragment), then SSI_init(host)
MOUNT = """async (key) => {
  const t = await (await fetch('/frag/' + key)).text(), h = document.getElementById('host');
  h.replaceChildren(document.createRange().createContextualFragment(t));
  return typeof window.SSI_init;
}"""
STATE = """() => { const q = s => Array.from(document.querySelectorAll(s));
  return {init: typeof window.SSI_init, main: q('#host main#top').length, header: q('#host header.top').length, h1: (document.querySelector('#host h1, #host .itemhead, #host main#top') || {textContent: ''}).textContent.trim().slice(0, 80),
          panel: q('#panel, #panel-open, .sbtn').length, live: Object.assign({}, window.__live), n: window.__n, title: (document.querySelector('#host [data-ss-fragment]') || {dataset: {}}).dataset.title}; }"""
PROBE = """() => { const s = document.createElement('script'); s.type = 'text/plain'; s.setAttribute('data-ss-part', ''); s.textContent = "document.addEventListener('click', function(){ window.__n++ })";
  document.querySelector('#host [data-ss-fragment]').appendChild(s); }"""
try:
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        try:
            br = p.chromium.launch()
        except Exception as e:
            print(f"no browser: {str(e).splitlines()[0][:200]}\n  install it once: uvx playwright@1.63.0 install chromium"); sys.exit(1)
        for key in PATHS:
            for width, phone in ((1280, False), (390, True)):
                ctx = br.new_context(viewport={"width": width, "height": 800}, **({"has_touch": True, "is_mobile": True} if phone else {}))
                pg = ctx.new_page(); errs = []
                pg.on("pageerror", lambda e, errs=errs: errs.append(str(e)[:200]))
                pg.goto(ORIGIN + "/host", wait_until="load")
                label = f"{key} at {width} px"
                pg.evaluate(MOUNT, key)
                st0 = pg.evaluate(STATE)
                check(f"{label}: the boot script defines window.SSI_init as inserted ({st0['init']})", st0["init"] == "function", st0)
                check(f"{label}: the fragment's main and header render in the host ({st0['main']}, {st0['header']})", st0["main"] == 1 and st0["header"] == 1 and bool(st0["h1"]), st0)
                check(f"{label}: no panel, panel button or Sessions icon in the host ({st0['panel']})", st0["panel"] == 0, st0)
                check(f"{label}: the tab title is carried ({st0['title']!r})", bool(st0["title"]), st0)
                pg.evaluate(PROBE)
                pg.evaluate("() => window.SSI_init(document.getElementById('host'))"); pg.wait_for_timeout(200)
                one = pg.evaluate(STATE)
                pg.evaluate("() => { window.SSI_init(document.getElementById('host')); window.SSI_init(document.getElementById('host')); }"); pg.wait_for_timeout(200)
                three = pg.evaluate(STATE)
                grown = {k: (one["live"].get(k, 0), v) for k, v in three["live"].items() if v != one["live"].get(k, 0)}
                check(f"{label}: init called three times leaves the same listeners on document and window (changed: {list(grown)[:2]})", not grown, grown)
                check(f"{label}: some page listeners are bound on document or window ({sum(v for v in one['live'].values())})", sum(v for v in one["live"].values()) > 0, one["live"])
                pg.evaluate("() => { window.__n = 0 }")
                pg.mouse.click(5, 5); pg.wait_for_timeout(100)
                check(f"{label}: one click runs the fragment's click handler once, after three inits ({pg.evaluate('() => window.__n')})", pg.evaluate("() => window.__n") == 1)
                check(f"{label}: no script error ({errs[:2]})", not errs, errs)
                ctx.close()
        br.close()
finally:
    srv.shutdown()
print(f"{len(ran) - len(fails)}/{len(ran)} checks passed")
sys.exit(1 if fails else 0)
