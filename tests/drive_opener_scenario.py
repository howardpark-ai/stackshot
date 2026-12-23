"""The Drive opener page (web/routes/drive.py, core/drive_open.py): the values that go into an address, the configured local scheme, the board's sign-in on the way in, and the two link handlers
that let a canvas's link to the page out of its frame. What only a browser shows (the click, the two devices, the fragment) is tests/canvas_check.py.

    tests/run-suite drive_opener      -> exit 0 / 1"""
import base64, hashlib, json, logging, os, pathlib, re, shutil, subprocess, sys, time
from urllib.parse import quote

SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
sys.path.insert(0, SCR); sys.path.insert(0, STACK)
import _scratch, _instance

tmp = _scratch.mkdtemp(prefix="driveopener-"); T = pathlib.Path(tmp)
EMAIL = "oliver@example.org"
BOARD = "https://stackshot.test"
for k in ("STACKSHOT_FLEET_DIR", "STACKSHOT_URL", "STACKSHOT_AUTH", "BOARD_MCP_AUTH"): os.environ.pop(k, None)
toml = _instance.apply(_instance.base_toml())
for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"), ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"),
                 ("project_touch", f"{tmp}/touch"), ("timezone", "Asia/Dubai"), ("base_url", BOARD), ("board_url", BOARD)):
    toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
toml = _instance.set_emails(_instance.set_person(toml), [EMAIL])
toml, n = re.subn(r"(?m)^ui_open = true", "ui_open = false", toml); assert n == 1
(T / "stackshot.toml").write_text(toml + '\n[web]\npath_prefix = "atlas"\n', encoding="utf-8")
os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off", STACKSHOT_FLEET_DIR=f"{tmp}/fleet")
for d in ("store/a", "fleet/a", "state/site", "brain/projects", "secrets"): (T / d).mkdir(parents=True)
(T / "store/projects.json").write_text(json.dumps({"pages": {}}))
(T / "store/next-id").write_text("10"); (T / "store/anchors.json").write_text("{}")
logging.disable(logging.WARNING)

fails, ran = [], []


def check(name, cond, got=None):
    ran.append(name)
    if not cond:
        fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:600]}" if got is not None else ""), flush=True)


from starlette.testclient import TestClient

from stackshot.core import board_names, config as _cfg, drive_open
from stackshot.service import canvas_page
from stackshot.web import canvas_bar, server
from stackshot.web.routes import drive as drive_route
from stackshot.web.auth import signin as _signin

# ---- the values that go into an address
check("a Drive file id passes", drive_open.file_id("1AbC_d-9") == "1AbC_d-9")
for bad in ("", "a b", "a/b", "a&x=1", "a#b", 'a"b', "a\nb", "a" * 201):
    check(f"a value that is no file id is as absent: {bad!r}", drive_open.file_id(bad) == "")
for good in ("reader@example.com", "a.b+c@sub.example.com", "0", "2"):
    check(f"an account passes: {good}", drive_open.account(good) == good)
for bad in ("", "reader", "reader@example.com&x=1", "a@b@c", "reader@example.com\n", "<x>@example.com", "123"):
    check(f"a value that is no account is as absent: {bad!r}", drive_open.account(bad) == "")
check("the Drive address is drive.google.com with the id and the account", drive_open.drive_url("abc", "reader@example.com") == "https://drive.google.com/open?id=abc&authuser=reader%40example.com")
check("…without the account when there is none or it is refused", drive_open.drive_url("abc", "") == drive_open.drive_url("abc", "not one") == "https://drive.google.com/open?id=abc")
check("…and there is none without a good id", drive_open.drive_url("", "0") == drive_open.drive_url("https://example.com", "0") == "")

# ---- the configured scheme
ui = _cfg.CFG.setdefault("ui", {})
check("no drive_scheme in the example config", "drive_scheme" not in ui and drive_open.scheme() == "", ui)
for value, want in (("drive-open", "drive-open"), (" Drive-Open ", "drive-open"), ("x+y.z", "x+y.z"), ("", ""), ("c", ""), ("1ab", ""), ("a b", ""), ("ab:", ""), ('ab"><i', ""), (7, ""),
                    ("javascript", ""), ("JavaScript", ""), ("data", ""), ("vbscript", ""), ("file", ""), ("http", ""), ("https", ""), ("blob", ""), ("ms-msdt", ""), ("search-ms", "")):
    ui["drive_scheme"] = value
    check(f"drive_scheme {value!r} reads as {want!r}", drive_open.scheme() == want, drive_open.scheme())
ui["drive_scheme"] = "drive-open"

# ---- the route
check("the name `drive` is no board's", board_names.valid("drive") is not None)
NAV = {"sec-fetch-mode": "navigate", "accept": "text/html"}
ASK = "/atlas/drive?id=abc123&u=reader%40example.com"
_signin._auth_mode = lambda: "oauth"
COOKIE = _signin._ui_sign(json.dumps({"email": EMAIL, "exp": time.time() + 3600}))
with TestClient(server.mcp.http_app(), base_url=BOARD, follow_redirects=False) as c:
    r = c.get(ASK, headers=NAV)
    to = r.headers.get("location", "")
    check("signed out, a navigation goes to the sign-in and comes back to the same address", r.status_code == 302 and to == "/ui/login?next=" + quote(ASK, safe=""), (r.status_code, to))
    check("…with no fragment of its own, so a browser carries the page's over the redirect", "#" not in to, to)
    check("…and the sign-in accepts that address to come back to", _signin._safe_next(ASK) == ASK, _signin._safe_next(ASK))
    r = c.get(ASK, headers={"sec-fetch-mode": "cors"})
    check("signed out, a script's request is a plain 401", r.status_code == 401 and "drive.google.com" not in r.text, r.status_code)

    c.cookies.set(_signin._UI_COOKIE, COOKIE)
    r = c.get(ASK, headers=NAV)
    page, csp = r.text, r.headers.get("content-security-policy", "")
    check("signed in, the page", r.status_code == 200 and "Open in Drive" in page and "Open in Explorer on this PC" in page, (r.status_code, page[-600:]))
    check("its Drive link is the fixed address", 'id="drive" href="https://drive.google.com/open?id=abc123&amp;authuser=reader%40example.com"' in page, page[-600:])
    check("its local link has the scheme and the id and no address until the script writes one", 'id="local" data-scheme="drive-open" data-id="abc123" hidden>' in page, page[-600:])
    script = re.search(r"<script>(.*?)</script>", page, re.S).group(1)
    digest = "'sha256-" + base64.b64encode(hashlib.sha256(script.encode()).digest()).decode() + "'"
    check("the policy runs that one script and nothing else", f"script-src {digest}" in csp and "default-src 'none'" in csp, csp)
    check("no referrer, not kept, not framed", r.headers.get("referrer-policy") == "no-referrer" and r.headers.get("cache-control") == "no-store" and r.headers.get("x-frame-options") == "DENY", dict(r.headers))

    r = c.get("/atlas/drive?id=%22%3E%3Cscript%3Ealert(1)%3C%2Fscript%3E&u=%22%3Exx&next=https%3A%2F%2Fevil.example.com&p=C%3A%5Csecret", headers=NAV)
    check("a refused id and account, another address and a path in the query are nowhere in the page", r.status_code == 200 and not any(x in r.text for x in ("alert(1)", '">xx', "evil.example.com", "secret"))
          and 'id="drive"' not in r.text and 'data-id=""' in r.text, r.text[-600:])
    ui["drive_scheme"] = "javascript"
    r = c.get(ASK, headers=NAV)
    check("a refused scheme: no local link", 'id="local"' not in r.text and 'id="drive"' in r.text and "javascript:" not in r.text, r.text[-600:])
    del ui["drive_scheme"]
    r = c.get("/atlas/drive", headers=NAV)
    check("with nothing given and no scheme: no link, and the words for it", r.status_code == 200 and 'id="drive"' not in r.text and 'id="local"' not in r.text and "There is nothing to open on this device." in r.text, r.text[-600:])

# ---- the path goes to the local address still encoded, exactly as it came (the page's script, run in node over a stand-in page)
SIM = """
const script = require('fs').readFileSync(0, 'utf8'), out = [];
for (const hash of JSON.parse(process.argv[1])) {
  const el = () => ({hidden: true, textContent: '', attrs: {'data-scheme': 'drive-open', 'data-id': 'abc123'}, getAttribute(k) { return this.attrs[k]; }, removeAttribute() { delete this.href; }});
  const els = {drive: Object.assign(el(), {href: 'https://drive.google.com/open?id=abc123'}), local: el(), path: el(), none: el()};
  const document = {documentElement: el(), getElementById: k => els[k]};
  new Function('document', 'navigator', 'location', 'localStorage', 'window', script)(document, {platform: 'Win32'}, {hash}, {getItem: () => null}, {addEventListener() {}});
  out.push([els.local.href, els.path.textContent]);
}
process.stdout.write(JSON.stringify(out));
"""
HANGUL = chr(0xD55C) + chr(0xAE00)
PATH_TEXT = "C:\\Users\\demo\\A+B " + HANGUL + " (1)'s"
ENC = quote(PATH_TEXT, safe="")
BASE = "drive-open:open?id=abc123"
CASES = [("#p=" + ENC, BASE + "&p=" + ENC, PATH_TEXT), ("#p=a%20b+c%2bd", BASE + "&p=a%20b+c%2bd", "a b+c+d"), ("#p=%E0%A4", BASE, ""), ("#p=a%0Ab", BASE, "")]
check("node is there to run the page's script", bool(shutil.which("node")))
if shutil.which("node"):
    sp = subprocess.run(["node", "-e", SIM, json.dumps([c[0] for c in CASES])], input=drive_route.SCRIPT, capture_output=True, text=True, timeout=60)
    got = json.loads(sp.stdout) if sp.returncode == 0 else []
    check("the script runs", len(got) == len(CASES), sp.stderr[-600:])
    for (hash_, href, text), seen in zip(CASES, got):
        check(f"local address and shown path for {hash_[:40]}", seen == [href, text], seen)

# ---- a canvas's link to the page passes out of the frame
served = canvas_page.served('<body><a href="/atlas/drive?id=a#p=b">file</a></body>', items="/atlas/items/", canvases="/atlas/canvas/")
check("the frame's script sends the page's address, and only that one beside items and canvases", r"C&&n===C.replace(/canvas\/$/,'drive')" in served, served[-900:])
check("the window that holds the frame takes the same one", r"a.pathname===c.replace(/canvas\/$/,'drive')" in canvas_bar.LINK_FN and canvas_bar.LINK_FN in canvas_bar.SCRIPT)

# ---- the link in item text and in a board row takes the whole window, since the page refuses to be framed
from stackshot.web import home_rows, render
from stackshot.web.ui import render_text
own = str(_cfg.get("instance", "board_url") or "").rstrip("/")
check("the config names the board's address", own.startswith("https://"), own)
OPEN_AT = own + "/drive?id=abc123&u=reader%40example.com"
for mod in (render, render_text):
    for text in (f"[file]({OPEN_AT})", f"see {OPEN_AT} now", f"![file]({own}/atlas/drive?id=a)"):
        out = mod._md().render(text)
        check(f"{mod.__name__} markdown: the opener's link takes the whole window: {text[:30]}", ' target="_top">' in out and "_blank" not in out, out)
    out = mod.linkify(f"[file]({OPEN_AT})") + mod.linkify(f"see {OPEN_AT}")
    check(f"{mod.__name__} one-line text: the same", out.count(' target="_top">') == 2 and "_blank" not in out, out)
    other = f"[a]({own}/items/a1) [b]({own}/drivex?id=a) [c]({own}/drive/x) [d](https://example.com/drive?id=a)"
    out = mod._md().render(other) + mod.linkify(other)
    check(f"{mod.__name__}: no other link does", "_top" not in out, out)
ROW = '<li class="irow hrow"><span class="hgoal">' + render.linkify(f"[file]({OPEN_AT})") + "</span></li>"
check("a board row holding the opener's link is one the all-boards page takes", home_rows.parse(ROW) is not None, ROW)

print(("ok" if not fails else "FAILED") + f": drive opener, {len(ran)} checks" + (f", {len(fails)} failed" if fails else "")); sys.stdout.flush(); os._exit(1 if fails else 0)
