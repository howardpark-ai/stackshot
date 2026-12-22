"""Font slices check (a browser; run by .github/workflows/browser.yml). The code font is served in slices by `unicode-range` (fonts/README.md); this asks a real
browser, at 390 px, which slices an item page downloads and which face draws it. The page is the real app's (a made-up board and its one member, in a temporary
folder, no network), and the fonts come from the app's own /fonts/ route. Checked:

  - an item page whose code text is English downloads the latin slice and no hangul or hanja slice;
  - an item page whose code text is Korean downloads the common hangul slice (no rare-syllable or hanja slice), and the browser draws that text with the
    served Stackshot Mono face, not a system font;
  - box drawing, arrow and symbol characters advance as far as Latin ones, drawn by the same face.

The bytes each page downloaded are printed. (tests/font_slices_scenario.py proves the files and the CSS without a browser.)

    tests/run-suite font_slices_check     -> exit 0 / 1
    (the browser, once per machine: uvx playwright@1.63.0 install chromium)"""
import json, logging, os, pathlib, re, subprocess, sys, time
SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _scratch, _instance
sys.path.insert(0, STACK)
tmp = _scratch.mkdtemp(prefix="font-slices-check-"); T = pathlib.Path(tmp)
BOARD = "https://board.example.invalid"
ADA = "ada@example.invalid"
(T / "secrets").mkdir()
(T / "secrets/identity").write_text("s" * 40)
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
                 (r'(?m)^emails = \[[^\]]*\]', f'emails = ["{ADA}"]'), (r'(?m)^ui_open = true', 'ui_open = false')):
    toml, n = re.subn(pat, rep, toml); assert n == 1, pat
(T / "stackshot.toml").write_text(toml, encoding="utf-8")
(T / "RULES.md").write_text("# rules\n\n" + "- a rule the connector serves, long enough to count as a rulebook.\n" * 20, encoding="utf-8")
os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off", STACKSHOT_FLEET_DIR=f"{tmp}/fleet"); os.environ.pop("STACKSHOT_URL", None)
for d in ("store/a", "fleet/a", "state/anchors", "brain/projects", "touch"): (T / d).mkdir(parents=True)

# made-up code text; the Korean is written by code point
KOREAN = "".join(map(chr, (0xD55C, 0xAE00))) + " " + "".join(map(chr, (0xCF54, 0xB4DC)))
CODE = {"1": "git status --short", "2": KOREAN}
now = time.time(); H = 3600
(T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "box-a", "claude": "1.0.0"}))
for i, text in CODE.items():
    (T / f"store/a/{i}.json").write_text(json.dumps({"id": i, "subject": f"[work] the code font, item {i}", "description": f"- A fixture item.\n- Run `{text}` here.",
        "status": "open", "updated": now - 3 * H, "state_updated": now - 3 * H, "confirmed": now - 3 * H,
        "metadata": {"project": "projects/alpha", "mover": "alpha-build", "next": "alpha-build: build it"}}))
(T / "store/projects.json").write_text(json.dumps({"pages": {"projects/alpha": {"title": "Alpha", "status": "active"}}}))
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
from stackshot.web import server, publish as _web_publish
from stackshot.web.auth import signin as _signin
from stackshot.web.tools import anchors as _wt_anchors, route as _wt_route
from stackshot.audit import audit as _audit, audit_overview as _ov
from stackshot.web import runners as _runners
from stackshot.github import ghsync as _gh

_web_publish._publish = _wt_anchors._publish = _wt_route._publish = lambda: None
_signin._ui_client_id = lambda: "test-client"
_signin._auth_mode = lambda: "google"
_audit.status = lambda *a, **k: {"enabled": True, "running": False, "last": None}
_ov.card = lambda *a, **k: {"groups": [], "note": ""}
_runners.enabled = lambda: False

# the text in a code element, and what the browser drew it with
FIND = """text => { const e = [...document.querySelectorAll('code')].find(c => c.textContent === text && c.getClientRects().length);
  if (!e) return false; e.id = 'probe'; return true; }"""
# ten of each character in the page's own code style: the width of one
ADVANCE = """chars => { const host = document.getElementById('probe').parentElement, out = [];
  for (const ch of chars) { const c = document.createElement('code'); c.id = 'adv' + out.length; c.style.cssText = 'white-space:pre;padding:0;border:0';
    c.textContent = ch.repeat(10); host.appendChild(document.createElement('br')); host.appendChild(c); out.push(c); }
  return document.fonts.ready.then(() => out.map(c => c.getBoundingClientRect().width / 10)); }"""
LATIN = "M"
# light box lines and a corner, a full block, a black square, an arrow, a check mark (the last is in the symbols slice, the others in the latin one)
MARKS = [chr(c) for c in (0x2500, 0x2502, 0x250C, 0x2588, 0x25A0, 0x2192, 0x2713)]


def faces(cdp, selector):
    root = cdp.send("DOM.getDocument", {"depth": -1})["root"]["nodeId"]
    node = cdp.send("DOM.querySelector", {"nodeId": root, "selector": selector})["nodeId"]
    return cdp.send("CSS.getPlatformFontsForNode", {"nodeId": node})["fonts"]


def ours(fonts):
    return bool(fonts) and all(f.get("isCustomFont") and "Stackshot Mono" in f["familyName"] for f in fonts)


app = server.mcp.http_app()
COOKIE = _signin._ui_sign(json.dumps({"email": ADA, "exp": time.time() + 3600}))
with TestClient(app, base_url=BOARD, raise_server_exceptions=False) as c:
    c.cookies.set(_signin._UI_COOKIE, COOKIE)
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        try:
            br = p.chromium.launch()
        except Exception as e:
            print(f"no browser: {str(e).splitlines()[0][:200]}\n  install it once: uvx playwright@1.63.0 install chromium"); sys.exit(1)

        def open_item(num):
            """the item's page in a fresh context (an empty font cache) -> (page, {font file: bytes downloaded})"""
            got = {}

            def serve(route):
                url = route.request.url
                if route.request.method != "GET" or not url.startswith(BOARD + "/"):
                    return route.abort()
                r = c.get(url[len(BOARD):], follow_redirects=False)
                if "/fonts/" in url:
                    got[url.rsplit("/", 1)[1]] = len(r.content) if r.status_code == 200 else f"status {r.status_code}"
                route.fulfill(status=r.status_code, body=r.content,
                              headers={k: v for k, v in r.headers.items() if k.lower() not in ("content-length", "content-encoding", "transfer-encoding")})

            ctx = br.new_context(viewport={"width": 390, "height": 800}, has_touch=True, is_mobile=True)
            pg = ctx.new_page()
            pg.route("**/*", serve)
            pg.goto(BOARD + _gh.item_path(f"a{num}"), wait_until="load")
            pg.evaluate("() => document.fonts.ready.then(() => null)")
            pg.wait_for_timeout(1000)
            return pg, got

        for num, lang in (("1", "English"), ("2", "Korean")):
            pg, got = open_item(num)
            total = sum(v for v in got.values() if isinstance(v, int))
            print(f"{lang} code text at 390 px: {total} bytes of font in {len(got)} file(s) {got}", flush=True)
            names = {n.partition("?")[0] for n in got}        # each URL carries ?v=<version> of its bytes
            check(f"{lang}: every font file answered", all(isinstance(v, int) for v in got.values()), got)
            check(f"{lang}: the latin slice is downloaded", "StackshotMono-latin.woff2" in names, got)
            check(f"{lang}: no hanja slice is downloaded", not any("hanja" in n for n in names), got)
            if lang == "English":
                check("English: no hangul slice is downloaded", not any("hangul" in n for n in names), got)
            else:
                check("Korean: the common hangul slice is downloaded", "StackshotMono-hangul.woff2" in names, got)
                check("Korean: no rare-syllable slice is downloaded", not any("hangul-rare" in n for n in names), got)
            found = pg.evaluate(FIND, CODE[num])
            check(f"{lang}: the code text is on the page", found)
            if found:
                cdp = pg.context.new_cdp_session(pg)
                cdp.send("DOM.enable"); cdp.send("CSS.enable")
                drew = faces(cdp, "#probe")
                print(f"{lang} code text is drawn with {[(f['familyName'], f['glyphCount']) for f in drew]}", flush=True)
                check(f"{lang}: the code text is drawn with the served Stackshot Mono face", ours(drew), drew)
                if lang == "English":
                    widths = pg.evaluate(ADVANCE, [LATIN] + MARKS)
                    print("advance in px: " + ", ".join(f"U+{ord(ch):04X} {w:g}" for ch, w in zip([LATIN] + MARKS, widths)), flush=True)
                    for i, (ch, w) in enumerate(zip([LATIN] + MARKS, widths)):
                        check(f"U+{ord(ch):04X} advances as far as Latin ({w} and {widths[0]})", w > 0 and abs(w - widths[0]) < 0.05, widths)
                        drew = faces(cdp, f"#adv{i}")
                        check(f"U+{ord(ch):04X} is drawn with the served face", ours(drew), drew)
            pg.context.close()
        br.close()

print(f"{len(ran) - len(fails)}/{len(ran)} checks passed", flush=True)
sys.exit(1 if fails else 0)
