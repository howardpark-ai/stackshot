"""Scenario test for the session links an Android request is given: core/android_link.py (is_android, plain_session_links) and its use on a page's answer (web/app.py _android_links). Fixture data, the route
through Starlette's test client, no live store, no network.

Covers:
  * an Android request (the User-Agent says Android) gets a session link as a plain `<a href>` (no target, no rel): the form the installed app opens the sala app with; a desktop request, an iPhone and a request with no User-Agent
    get the link exactly as drawn (target="_blank" rel="noopener"), the same bytes as before;
  * only the session links change: another link on the page, with its own target, is as drawn on an Android request too;
  * the helper: Android token only, an address that has to match the session view's prefix, a template with no prefix changes nothing, an escaped address matches as the page writes it;
  * the temporary probe page is gone: /probe/sala-link answers the normal not-found, and the board has no handler named for it.

    tests/run-suite android_session_link        -> exit 0 / 1"""
import json, logging, os, pathlib, re, sys, time

SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _scratch, _instance
sys.path.insert(0, STACK)
tmp = _scratch.mkdtemp(prefix="andlink-"); T = pathlib.Path(tmp)
BOARD = "https://board.example.org"; EMAIL = "user@example.org"; SALA = "https://sala.example.org"
toml = _instance.apply(_instance.base_toml())
toml = toml.replace('session_links = "~/.local/state/salamander/fleet"', 'session_links = ""', 1); assert 'session_links = ""' in toml
toml = toml.replace('session_view = ""', f'session_view = "{SALA}/#s={{name}}"', 1); assert "sala.example.org" in toml
for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"),
                 ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"), ("project_touch", f"{tmp}/touch"), ("rules", f"{tmp}/RULES.md"), ("timezone", "Asia/Dubai")):
    toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
for pat, rep in ((r'(?m)^prefixes = .*$', 'prefixes = ["[work] ", "[home] "]'), (r'(?m)^board_url = "[^"]*"', f'board_url = "{BOARD}"'), (r'(?m)^base_url = "[^"]*"', f'base_url = "{BOARD}"'),
                 (r'(?m)^emails = \[[^\]]*\]', f'emails = ["{EMAIL}"]'), (r'(?m)^ui_open = true', 'ui_open = false'), (r'(?m)^panel = true', 'panel = false')):
    toml, n = re.subn(pat, rep, toml); assert n == 1, pat
(T / "stackshot.toml").write_text(toml, encoding="utf-8")
os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off", STACKSHOT_FLEET_DIR=f"{tmp}/fleet"); os.environ.pop("STACKSHOT_URL", None)
for d in ("store/a", "fleet/a", "state/site", "secrets", "touch", "brain/projects"): (T / d).mkdir(parents=True)
(T / "store/next-id").write_text("100"); (T / "store/anchors.json").write_text("{}")
now = time.time()
(T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "testbox", "claude": "1.0.0"}))
LIVE = "00000000-0000-4000-8000-000000000001"
(T / "fleet/a/sessions.json").write_text(json.dumps({LIVE: {"name": "zeta-main", "machine": "a", "seen": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(now - 60)), "url": ""}}))
(T / "store/projects.json").write_text(json.dumps({"pages": {}}))
logging.disable(logging.INFO)

fails, ran = [], []
def check(name, cond, got=None):
    ran.append(name)
    if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:700]}" if got is not None else ""))

from stackshot.core import android_link as AL
from stackshot.core import config as _cfg
from stackshot.web import server
from stackshot.web import search as _search
from stackshot.web import publish as _web_publish
from stackshot.web.tools import anchors as _wt_anchors
from stackshot.web.tools import route as _wt_route
from stackshot.web.ui import render as r2
from starlette.testclient import TestClient
_web_publish._publish = _wt_anchors._publish = _wt_route._publish = lambda: None
_search.sync(__import__("stackshot.web.render", fromlist=["_"]).Board(str(T / "store")))
URL = f"{SALA}/#s=zeta-main"
ANDROID = "Mozilla/5.0 (Linux; Android 14; Pixel 8) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/158.0.0.0 Mobile Safari/537.36"
DESKTOP = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/158.0.0.0 Safari/537.36"
IPHONE = "Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.0 Mobile/15E148 Safari/604.1"
OLD = f'href="{URL}" target="_blank" rel="noopener"'
NEW = f'href="{URL}"'

# ---- the helper
check("is_android: the Android token only", AL.is_android(ANDROID) and not AL.is_android(DESKTOP) and not AL.is_android(IPHONE) and not AL.is_android("") and not AL.is_android(None))
tpl = SALA + "/#s={name}"
p = f'<a class="x" href="{SALA}/#s=a%20b" target="_blank" rel="noopener" title="t">a b</a> <a href="https://github.com/x" target="_blank" rel="noopener">gh</a>'
got = AL.plain_session_links(p, tpl)
check("plain_session_links: the session link loses target and rel, its other attributes stay, another link is untouched",
      got == f'<a class="x" href="{SALA}/#s=a%20b" title="t">a b</a> <a href="https://github.com/x" target="_blank" rel="noopener">gh</a>', got)
check("plain_session_links: no prefix (empty, or the template starts with {name}) changes nothing", AL.plain_session_links(p, "") == p and AL.plain_session_links(p, "{name}") == p)
amp = '<a href="https://s.example/v?a=1&amp;n=b" target="_blank" rel="noopener">b</a>'
check("plain_session_links: a prefix with & matches the page's escaped form", AL.plain_session_links(amp, "https://s.example/v?a=1&n={name}") == '<a href="https://s.example/v?a=1&amp;n=b">b</a>')

with TestClient(server.mcp.http_app(), base_url=BOARD) as c:
    def get(path, ua=None):
        c.cookies.clear()
        return c.get(path, headers={"user-agent": ua} if ua else {}, follow_redirects=False)

    PAGE = "/search?q=zeta-main"
    def drawn(t): return re.sub(r'data-ts="\d+"', 'data-ts="0"', t)   # the page says when it was drawn (a whole second): two answers a second apart differ in that one number only
    base = get(PAGE, DESKTOP)
    check("desktop: the page answers and holds the session link as it always did (new tab, noopener)", base.status_code == 200 and OLD in base.text, (base.status_code, re.findall(r'<a[^>]*zeta[^>]*>', base.text)[:3]))
    check("desktop: no trace of the Android form", NEW + ">" not in base.text and NEW + " " not in base.text.replace(OLD, ""))
    for who, ua in (("iPhone", IPHONE), ("no User-Agent", None)):
        r = get(PAGE, ua)
        check(f"{who}: the same bytes as the desktop's", r.status_code == 200 and drawn(r.text) == drawn(base.text), r.status_code)
    r = get(PAGE, ANDROID)
    others = re.sub(r'<a\b[^>]*zeta-main[^>]*>', "", r.text)
    check("Android: the session link is a plain link, no target, no rel", r.status_code == 200 and NEW in r.text and OLD not in r.text and re.search(r'<a [^>]*href="' + re.escape(URL) + r'"(?! target)[^>]*>', r.text) is not None, re.findall(r'<a[^>]*zeta[^>]*>', r.text)[:3])
    check("Android: the answer is the desktop's with only that change (length header right, no other byte)", drawn(r.text) == drawn(base.text.replace(OLD, NEW)) and (r.headers.get("content-encoding") == "gzip" or int(r.headers.get("content-length", -1)) == len(r.content)), (len(r.text), len(base.text)))
    check("Android: still never cached", r.headers.get("cache-control") == "no-store", r.headers.get("cache-control"))

    # ---- the probe page is gone
    for ua in (None, ANDROID):
        r = get("/probe/sala-link", ua)
        check(f"/probe/sala-link: the normal not-found ({'Android' if ua else 'no User-Agent'})", r.status_code == 404 and "intent://" not in r.text and "Opening a session link" not in r.text, (r.status_code, r.text[:200]))
    r = get("/nonesuch/page"); check("the probe's answer is the same as any other unknown address's", get("/probe/sala-link").status_code == r.status_code and get("/probe/sala-link").text == r.text, (r.status_code, r.text[:100]))
    check("the board no longer has probe_html, probe_target or probe_intents", not any(hasattr(r2.Board, n) for n in ("probe_html", "probe_target", "probe_intents")))
    check("no route of the app has probe in its path", not any("probe" in str(getattr(x, "path", "")) for x in server.mcp.http_app().routes))

print(f"ok: android session link scenario, {len(ran)} checks" if not fails else f"FAILED: android session link scenario, {len(ran)} checks, {len(fails)} failed"); sys.exit(1 if fails else 0)
