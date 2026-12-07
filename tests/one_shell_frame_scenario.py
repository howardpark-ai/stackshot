"""Scenario test for the canvas in the `/` shell (stackshot/web/routes/my_boards.py `canvas_redirect`, `root`; web/routes/canvas.py; web/ui/canvas.py `shell`) — one made-up board whose server names it in its
address (`[web] path_prefix`, the prefix is `/main`), its one member, a temp folder, the routes through Starlette's test client, no live store, no network.

The canvas page opens inside the `/` shell: `/?board=<board>&canvas=<n>` (`&v=<version id>` for a version) draws the canvas bar and ONE frame whose address is the existing raw path, `/<board>/canvas/<n>/raw`, sandboxed with
`allow-scripts` and nothing else. The old shell address `/<board>/canvas/<n>` (and `/versions/<id>`) is one 302 to it. The isolation is the one tests/canvas_scenario.py holds: this suite adds the shell view and the hop.

Covers:
  * the old address is one 302 to `/?board=<board>&canvas=<n>`, which answers 200 and moves no further (no loop); a version's address goes to `&v=<id>`; the board name is url-encoded in the target;
  * the shell view is a 200 page with exactly one frame, `sandbox="allow-scripts"`, its address the raw path; it carries no canvas page policy, no `allow-same-origin` anywhere, none of the stored page's text, and
    every link of its bar is the shell's address (the frame's raw address and the revision address are the board's, as they were);
  * the raw page, its revision, the JSON route and a POST are never redirected; the raw answer still carries the exact page policy, SAMEORIGIN, nosniff, no referrer, no cache, and no cookie;
  * a canvas there is none of, a version there is none of, a malformed number, a board the person is not on and a board there is none of are the one 404 the old address gives, byte for byte;
  * the link under an item's canvas in its brief is the shell's address; a server that offers no shell keeps the canvas page at the old address and links it there.

    tests/run-suite one_shell_frame        → exit 0 / 1"""
import asyncio, json, logging, os, pathlib, re, subprocess, sys, time
from urllib.parse import urlsplit

SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _scratch, _instance
sys.path.insert(0, STACK)
tmp = _scratch.mkdtemp(prefix="one-shell-canvas-"); T = pathlib.Path(tmp)
BOARD = "https://board.example.invalid"
ADA, BEA = "ada@example.invalid", "bea@example.invalid"
MEMBERS = T / "members.json"
SECRET = "[masked secret]" + "s" * 32
MEMBERS.write_text(json.dumps({"ada": {"boards": ["main"], "emails": [ADA]}, "bea": {"boards": ["side"], "emails": [BEA]}}), encoding="utf-8")      # bea is on the front door's list, on another board only
(T / "secrets").mkdir()
(T / "secrets/identity").write_text(SECRET)
(T / "secrets/main-token").write_text("token-main-" + "t" * 40)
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
SHELL_TOML = f'''
[behind_frontdoor]
members_file = "{MEMBERS}"
board_name = "main"
identity_secret_file = "{tmp}/secrets/identity"

[frontdoor]
identity_header = "x-forwarded-user"
identity_secret_file = "{tmp}/secrets/identity"
members_file = "{MEMBERS}"

[[frontdoor.backends]]
name = "main"
url = "http://127.0.0.1:8010/mcp"
token_file = "{tmp}/secrets/main-token"
'''
(T / "stackshot.toml").write_text(toml + SHELL_TOML, encoding="utf-8")
(T / "RULES.md").write_text("# rules\n\n" + "- a rule the connector serves, long enough to count as a rulebook.\n" * 20, encoding="utf-8")
os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off", STACKSHOT_FLEET_DIR=f"{tmp}/fleet"); os.environ.pop("STACKSHOT_URL", None)
for d in ("store/a", "fleet/a", "state/anchors", "brain/projects", "touch"): (T / d).mkdir(parents=True)
BUILD_S = "00000000-0000-4000-8000-000000000001"
now = time.time(); H = 3600; D = 86400
(T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "box-a", "claude": "1.0.0"}))
(T / "fleet/a/sessions.json").write_text(json.dumps({BUILD_S: {"name": "alpha-build", "machine": "a", "seen": now}}))
(T / "store/projects.json").write_text(json.dumps({"pages": {"projects/alpha": {"title": "Alpha", "name": "Alpha", "org": "work", "tags": [], "type": "project", "session": "alpha-build",
    "agents": {"alpha-build": "builds it"}, "back_agents": {"alpha-build": "builds it"}, "status": "active", "board": [], "board_open": 0}}}))
(T / "brain/projects/alpha.md").write_text("---\ntitle: Alpha\n---\n\n# Alpha\n")


def item(i, subject, age, **meta):
    meta = {"owner": BUILD_S, "project": "projects/alpha", **meta}
    (T / f"store/a/{i}.json").write_text(json.dumps({"id": str(i), "subject": subject, "description": "- A fixture item.", "status": "open", "updated": now - age, "state_updated": now - age,
                                                    "confirmed": now - age, "metadata": meta}))


item(1, "[work] main agent job", 3 * H, mover="alpha-build", next="alpha-build: build it")
item(2, "[work] main decision", 6 * D, needs=["decision"], ask="Decide: decide the main thing? · Recommend: yes · Stakes: low · By: Mon", next="ada: decide the main thing")
item(4, "[work] main blocked", 2 * D, after=["a1"], next="alpha-build: continue once a1 is done")
(T / "store/a/7.json").write_text(json.dumps({"id": "7", "subject": "[work] main shipped", "description": "- A fixture item.", "status": "completed", "updated": now - 2 * D, "state_updated": now - 2 * D,
                                              "confirmed": now - 2 * D, "metadata": {"owner": BUILD_S, "project": "projects/alpha", "outcome": "done", "reason": "the thing shipped", "needs": []}}))
(T / "store/next-id").write_text("40"); (T / "store/anchors.json").write_text("{}")
git = lambda *a: subprocess.run(["git", "-C", f"{tmp}/store", "-c", "user.name=t", "-c", "user.email=t@example.invalid", *a], check=True, capture_output=True)
git("init", "-q"); git("add", "-A"); git("commit", "-q", "-m", "fixture")
logging.disable(logging.INFO)
fails, ran = [], []


def check(name, cond, got=None):
    ran.append(name)
    if not cond:
        fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:1500]}" if got is not None else ""), flush=True)


from starlette.testclient import TestClient

from stackshot.web import server, all_boards as _ab, home_rows as _rows, publish as _web_publish, app as _webapp, ui as _ui
from stackshot.core import board_names as _bn
from stackshot.service import store as _svcstore, writes as _writes, landed as _ldsvc
from stackshot.web.auth import signin as _signin
from stackshot.web.tools import anchors as _wt_anchors, route as _wt_route
from stackshot.audit import audit as _audit, audit_overview as _ov
from stackshot.web import runners as _runners

_web_publish._publish = _wt_anchors._publish = _wt_route._publish = lambda: None
_signin._ui_client_id = lambda: "test-client"
_signin._auth_mode = lambda: "google"
with _writes.ITEM_LOCK:
    for k in ("1", "2", "4", "7"):
        _writes.save(f"a{k}", _svcstore._load(f"a{k}"))
_ldsvc.record("a7", now - 2 * D, "done", by="alpha-build", project="projects/alpha")

# The admin's sidebar draws its Audit and Runners cards only where the audit and the runners are on, which here they are by the fake that stands for their last reading.
_audit.status = lambda *a, **k: {"enabled": True, "running": False, "last": None}
_ov.card = lambda *a, **k: {"groups": [], "note": ""}
_runners.enabled = lambda: True
_runners.peek = lambda: {"ts": time.time(), "runners": [{"name": "r1"}], "failed": [], "errors": {}}
_runners.counts = lambda snap: [{"box": "box-a", "online": 1, "active": 0, "state": "idle"}]
_runners.card_total = lambda c: {"cls": "", "text": "0/1"}


# ---- the canvases: imported through the service's own import (the store is the state folder's, outside the item store)
import base64, hashlib
from stackshot.core import config as _cfg
from stackshot.service import canvas as _canvas
from stackshot.web import canvas_guard as _guard
from stackshot.web.routes import my_boards as _mb, my_boards_links as _mbl

_cfg.CFG.setdefault("canvas", {})["import"] = True
WORD = "storedcanvasword"
PAGE = f'<!doctype html><title>Plan</title><body>{WORD}<script>1</script></body>'.encode()
OLD1 = b'<!doctype html><title>Plan</title><body>firstversionword</body>'
V1 = "20261101T080000.000001Z"
T0 = 1790000000.25


def put(content, number, version=None, modified=T0, **more):
    st, out = _canvas.post("testbox", {"number": number, "version": version, "content": base64.b64encode(content).decode(), "bytes": len(content),
                                       "sha256": hashlib.sha256(content).hexdigest(), "modified": modified, **more})
    assert st == 200, (st, out)


put(OLD1, 7, V1, modified=T0 - 200)
put(PAGE, 7, title="Release plan", item="a1")
app = server.mcp.http_app()
COOKIE = _signin._ui_sign(json.dumps({"email": ADA, "exp": time.time() + 3600}))
COOKIE_BEA = _signin._ui_sign(json.dumps({"email": BEA, "exp": time.time() + 3600}))
SHELL = "/?board=main&canvas=7"
FRAME = {"sec-fetch-mode": "cors"}      # a script or a frame (not a page opened by a person): the plain 401
NAV = {"accept": "text/html", "sec-fetch-mode": "navigate", "sec-fetch-dest": "document"}
unesc = lambda s: s.replace("&amp;", "&")
try:
    _ui.PREFIX = "/main"
    with TestClient(_webapp.BoardAddress(app, "/main"), base_url=BOARD, raise_server_exceptions=False) as c:
        def req(path, who=COOKIE, method="GET", **kw):
            c.cookies.clear()
            if who:
                c.cookies.set(_signin._UI_COOKIE, who)
            return c.request(method, path, follow_redirects=False, **kw)

        _ab.clear(); _rows.clear()
        # (a) the old address: one hop in, never a second
        r = req("/main/canvas/7")
        check(f"/main/canvas/7 is one 302 to {SHELL}", r.status_code == 302 and r.headers.get("location") == SHELL, (r.status_code, r.headers.get("location")))
        hop = req(r.headers.get("location", "/"))
        check("... which answers 200, an html page, and moves no further (no loop)", hop.status_code == 200 and "location" not in hop.headers and hop.headers["content-type"].startswith("text/html"), (hop.status_code, hop.headers.get("location")))
        for old in ("/main/canvas/7?x=1", BOARD + "/main/canvas/7"):
            r2 = req(old)
            check(f"{old} is the same one hop", r2.status_code == 302 and r2.headers.get("location") == SHELL, (r2.status_code, r2.headers.get("location")))
        r = req(f"/main/canvas/7/versions/{V1}")
        check("(e) a version's address is one 302 with &v=<id>", r.status_code == 302 and r.headers.get("location") == f"{SHELL}&v={V1}", (r.status_code, r.headers.get("location")))
        check("... which answers 200 and moves no further", (lambda h: h.status_code == 200 and "location" not in h.headers)(req(r.headers.get("location", "/"))))
        real_name = _mb.own_name
        _mb.own_name = _mbl.own_name = lambda: "x y&z"      # the link helpers read `own_name` of their own module, so both are set
        try:
            check("the board value of the target is url-encoded", _mb.canvas_at(7) == "/?board=x%20y%26z&canvas=7" and _mb.canvas_at(7, V1) == f"/?board=x%20y%26z&canvas=7&v={V1}", _mb.canvas_at(7))
        finally:
            _mb.own_name = _mbl.own_name = real_name
        r = req("/main/canvas/7", method="HEAD")
        check("a HEAD of the old address is the same hop", r.status_code == 302 and r.headers.get("location") == SHELL, (r.status_code, r.headers.get("location")))

        # (b) the shell view: one sandboxed frame at the raw path, no page policy, nothing of the stored page
        v = req(SHELL)
        frames = re.findall(r"<iframe\b[^>]*>", v.text)
        attrs = dict(re.findall(r'([a-z-]+)="([^"]*)"', frames[0])) if len(frames) == 1 else {}
        check("the shell view answers 200 html with exactly one frame", v.status_code == 200 and v.headers["content-type"].startswith("text/html") and len(frames) == 1, (v.status_code, frames))
        check("... whose sandbox is exactly allow-scripts and whose address is the raw path", attrs.get("sandbox") == "allow-scripts" and attrs.get("src") == "/main/canvas/7/raw", attrs)
        csp = v.headers.get("content-security-policy", "")
        check("... which carries neither the canvas page policy nor the canvas shell policy, and no sandbox directive", csp not in (_guard.PAGE_CSP, _guard.SHELL_CSP) and "sandbox" not in csp and "default-src 'none'" not in csp, csp)
        check("... and no allow-same-origin anywhere in the page or its headers", "allow-same-origin" not in v.text and "allow-same-origin" not in str(dict(v.headers)))
        check("... nothing of the stored page is written into it", WORD not in v.text and "<script>1</script>" not in v.text)
        check("... it is never cached (as a page of the board it renews the sign-in like every other; only the raw page sets none)", v.headers.get("cache-control") == "no-store", dict(v.headers))
        check("... the bar names the canvas by number and title", "Release plan" in v.text and "7" in v.text)
        links = [unesc(a) for a in re.findall(r'<a\b[^>]*\bhref="([^"]*)"', v.text)]
        check("every link of the bar is the shell's address: the board, the item, each version", "/?board=main" in links and "/?board=main&item=a1" in links and f"{SHELL}&v={V1}" in links, links)
        check("... and none is a /main/canvas address", not [a for a in links if "/canvas/" in a], links)
        check("the revision poll still asks the board's own revision address", 'data-url="/main/canvas/7/revision"' in v.text, re.findall(r'data-url="[^"]*"', v.text))
        vv = req(f"{SHELL}&v={V1}")
        fv = re.findall(r"<iframe\b[^>]*>", vv.text)
        check("a version in the shell: one sandboxed frame at the version's raw path, no newer-revision bar, a link back to the current page",
              vv.status_code == 200 and len(fv) == 1 and 'sandbox="allow-scripts"' in fv[0] and f'src="/main/canvas/7/versions/{V1}/raw"' in fv[0] and 'id="cv-new"' not in vv.text and f'href="{SHELL}"' in unesc(vv.text), (vv.status_code, fv))
        check("the view carries the frame guard's header and nothing wider", "frame-ancestors 'self'" in csp and v.headers.get("x-frame-options") == "SAMEORIGIN", (csp, v.headers.get("x-frame-options")))

        # (c) the page, its revision and the JSON are the board's own and never move; neither does a POST
        for path in ("/main/canvas/7/raw", f"/main/canvas/7/versions/{V1}/raw", "/main/canvas/7/revision", "/main/canvas/7/raw?theme=dark&fit=1&decide=1"):
            r = req(path)
            check(f"{path} is never redirected", r.status_code == 200 and "location" not in r.headers, (r.status_code, r.headers.get("location")))
        for who in (COOKIE, None):
            r = req("/client/canvases/7", who)
            check("the JSON route is never redirected", "location" not in r.headers and r.status_code != 302, (r.status_code, r.headers.get("location")))
        r = req("/main/canvas/7", method="POST")
        check("a POST at the old address is not redirected (405 as ever)", r.status_code == 405 and "location" not in r.headers, (r.status_code, r.headers.get("location")))
        r = req("/main/canvas/7/raw", method="POST")
        check("a POST at the raw address is not redirected", r.status_code == 405 and "location" not in r.headers, (r.status_code, r.headers.get("location")))
        r = req("/main/canvas/7/raw", None, headers=FRAME)
        check("the raw address signed out is the plain 401 it was, no sign-in hop", r.status_code == 401 and "location" not in r.headers, (r.status_code, r.headers.get("location")))
        r = req("/main/canvas/7", None, headers=NAV)
        check("the old address signed out in a browser is the sign-in", r.status_code == 302 and r.headers.get("location", "").startswith("/ui/login"), (r.status_code, r.headers.get("location")))

        # (d) the raw page keeps the isolation of tests/canvas_scenario.py
        raw = req("/main/canvas/7/raw")
        got = {k: raw.headers.get_list(k) for k in ("content-security-policy", "x-frame-options", "x-content-type-options", "referrer-policy", "cache-control")}
        want = {"content-security-policy": [_guard.PAGE_CSP], "x-frame-options": ["SAMEORIGIN"], "x-content-type-options": ["nosniff"], "referrer-policy": ["no-referrer"], "cache-control": ["no-store"]}
        check("the raw answer carries the exact page policy, SAMEORIGIN, nosniff, no referrer, no cache, once each", got == want, got)
        check("... sets no cookie and holds the stored page", "set-cookie" not in raw.headers and WORD in raw.text)
        check("the page policy is the sandboxed one (scripts only, framed by the board only)", _guard.PAGE_CSP.startswith("sandbox allow-scripts;") and "frame-ancestors 'self'" in _guard.PAGE_CSP and "allow-same-origin" not in _guard.PAGE_CSP)
        red = req("/main/canvas/7")
        check("the redirect itself leaves with the canvas guard's headers like any answer under /canvas", red.headers.get("x-frame-options") == "SAMEORIGIN" and red.headers.get("x-content-type-options") == "nosniff" and "set-cookie" not in red.headers, dict(red.headers))

        # (f) nothing new is told: a canvas, a version, a number or a board that is none, and a person not on the board
        for old, new in (("/main/canvas/99", "/?board=main&canvas=99"), ("/main/canvas/7/versions/20261101T080000.000009Z", f"{SHELL}&v=20261101T080000.000009Z"),
                         ("/main/canvas/007", "/?board=main&canvas=007"), ("/main/canvas/abc", "/?board=main&canvas=abc"), ("/main/canvas/7/versions/x", f"{SHELL}&v=x")):
            a, b = req(old), req(new)
            check(f"{new} gives the one 404 {old} gives, byte for byte", a.status_code == 404 == b.status_code and a.text == b.text == "not found" and "location" not in a.headers, (a.status_code, a.text[:60], b.status_code, b.text[:60]))
        for q in ("/?board=nonesuch&canvas=7", "/?board=main,nonesuch&canvas=7", "/?canvas=7"):
            r = req(q)
            check(f"{q} is the one 404", (r.status_code, r.text) == (404, "not found"), (r.status_code, r.text[:60]))
        old, new = req("/main/canvas/7", COOKIE_BEA), req(SHELL, COOKIE_BEA)
        check("a signed-in person who is not on the board gets the one 404 at both addresses", (old.status_code, old.text) == (404, "not found") and (new.status_code, new.text) == (404, "not found") and WORD not in new.text and "Release plan" not in new.text, (old.status_code, new.status_code, new.text[:80]))
        r = req(SHELL, None, headers=NAV)
        check("signed out in a browser, the shell view is the sign-in", r.status_code == 302 and r.headers.get("location", "").startswith("/ui/login"), (r.status_code, r.headers.get("location")))
        r = req(SHELL, None, headers={"sec-fetch-mode": "cors"})
        check("signed out and not a browser, the shell view is a 401 that holds nothing of the canvas", r.status_code == 401 and "Release plan" not in r.text, (r.status_code, r.text[:80]))

        # the link under an item's canvas in its brief, drawn by the shell's server, opens the shell view
        b = req("/main/items/a1/brief")
        opens = [unesc(a) for a in re.findall(r'class="bcanvas-open" href="([^"]*)"', b.text)]
        check("the link under the item's canvas in its brief is the shell's address", b.status_code == 200 and opens == [SHELL], (b.status_code, opens))
        check("... and the brief's frame is still the sandboxed raw address", re.search(r'<iframe sandbox="allow-scripts" src="/main/canvas/7/raw\?v=', b.text) is not None, b.text[:300])

    # a server that offers no shell keeps the canvas page at its old address
    real = _mb.enabled
    _mb.enabled = _mbl.enabled = lambda: False      # both: the link helpers and the redirects read `enabled` of their own module
    try:
        with TestClient(_webapp.BoardAddress(app, "/main"), base_url=BOARD, raise_server_exceptions=False) as c2:
            c2.cookies.set(_signin._UI_COOKIE, COOKIE)
            r = c2.get("/main/canvas/7", follow_redirects=False)
            fr = re.findall(r"<iframe\b[^>]*>", r.text)
            check("with no shell, /main/canvas/7 is the canvas page itself (200, no redirect) with its one sandboxed frame", r.status_code == 200 and "location" not in r.headers and len(fr) == 1 and 'sandbox="allow-scripts"' in fr[0], (r.status_code, r.headers.get("location"), fr))
            check("... and its bar links the old addresses", 'href="/main/canvas/7/versions/' in r.text and "/?board=" not in r.text, re.findall(r'href="[^"]*"', r.text)[:6])
            b = c2.get("/main/items/a1/brief", follow_redirects=False)
            check("... and the brief's link is /main/canvas/7", 'class="bcanvas-open" href="/main/canvas/7"' in b.text, re.findall(r'class="bcanvas-open" href="[^"]*"', b.text))
    finally:
        _mb.enabled = _mbl.enabled = real
finally:
    _ui.PREFIX = ""

print(f"{len(ran) - len(fails)}/{len(ran)} checks passed")
sys.exit(1 if fails else 0)
