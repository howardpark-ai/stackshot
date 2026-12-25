#!/usr/bin/env python3
"""Invite expiry check (a browser; run by .github/workflows/browser.yml): what a person sees at the end of the board's web sign-in when their invitation has run out. The server is the real app on
loopback with one made-up board, in a temporary folder; the sign-in starts at the real /ui/login and ends at the real /ui/callback, and only Google's part is stood in for. At 390 px (touch) and 1280 px:

  - an invitee whose invitation was sent eight days ago and never used reads one line that says to ask the board's admin for a new one, and gets no session;
  - once an admin sends it again, the same sign-in opens the board;
  - a person who joined long ago signs in as before;
  - the setup page an invitation's link names, `GET /join`, is read signed out: the line about who can see a person's data is shown, the page does not scroll sideways, and a screenshot of it is saved.

    tests/run-suite invite_expiry_check     -> exit 0 / 1
    (the browser, once per machine: uvx playwright@1.63.0 install chromium)"""
import datetime, json, logging, os, pathlib, re, socket, sys, threading, time, types
from urllib.parse import parse_qs, urlsplit

SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
sys.path.insert(0, SCR); sys.path.insert(0, STACK)
import _scratch, _instance

tmp = _scratch.mkdtemp(prefix="invite-expiry-check-"); T = pathlib.Path(tmp)
for k in ("STACKSHOT_FLEET_DIR", "STACKSHOT_URL", "STACKSHOT_AUTH", "BOARD_MCP_AUTH", "STACKSHOT_PORTAL_TOKEN"):
    os.environ.pop(k, None)
os.environ.update(STACKSHOT_GOOGLE_CLIENT_ID="test-client-id.apps.googleusercontent.com", STACKSHOT_GOOGLE_CLIENT_SECRET="test-secret")
NAME = "northwind"
NEW = "new@example.com"
ADA = "ada@example.com"
LINE = f"{NEW} is not let in. This invitation has expired. Ask the board's admin for a new one."
MEMBERS = T / "members.json"
IDENTITY = T / "identity.key"
IDENTITY.write_text("identity-secret-for-this-check-1\n", encoding="utf-8"); IDENTITY.chmod(0o600)


def ago(days):
    return (datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(days=days)).isoformat(timespec="seconds")


def save(doc):
    """written whole, then renamed into place: the running server may read the file at any moment"""
    part = MEMBERS.with_suffix(".part"); part.write_text(json.dumps(doc), encoding="utf-8"); os.replace(part, MEMBERS)


def members():
    """The members as each width starts: an admin written by hand, and an invitation sent eight days ago that nobody has used."""
    save({"ada": {"boards": [NAME], "emails": [ADA]},
          NEW: {"boards": [NAME], "emails": [NEW], "invited": {"by": "ada", "at": ago(8), "google_sub": ""}}})


members()
with socket.socket() as s:
    s.bind(("127.0.0.1", 0)); PORT = s.getsockname()[1]
BASE = f"http://127.0.0.1:{PORT}"

toml = _instance.apply(_instance.base_toml())
for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"), ("fleet_names", f"{tmp}/names.tsv"),
                 ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"), ("session_links", f"{tmp}/sala"), ("project_touch", f"{tmp}/touch"), ("base_url", BASE)):
    toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
toml, n = re.subn(r"(?m)^ui_open = (true|false)", "ui_open = false", toml); assert n == 1
assert len(re.findall(r'(?m)^mode = "google"', toml)) == 1      # [auth] as the example ships it
toml += f'\n[behind_frontdoor]\nidentity_secret_file = "{IDENTITY}"\nmembers_file = "{MEMBERS}"\nboard_name = "{NAME}"\n'
(T / "stackshot.toml").write_text(toml, encoding="utf-8")
os.environ["STACKSHOT_CONFIG"] = str(T / "stackshot.toml")
for d in ("store/a", "state/site", "secrets", "brain/projects"):
    (T / d).mkdir(parents=True)
(T / "names.tsv").write_text("# hostname\tfleet\tletter\n")
(T / "store/projects.json").write_text(json.dumps({"pages": {}}))
(T / "store/next-id").write_text("10"); (T / "store/anchors.json").write_text("{}")
(T / "state/site/favicon.svg").write_text('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64"/>')
logging.disable(logging.WARNING)

import uvicorn
from fastmcp.server.auth import AccessToken
from stackshot.core import invites
from stackshot.web import i18n
from stackshot.web.routes import join as _join
# the board here is on plain http, where [invites] stays off; the setup page's module alone is told it is on, so the server has the real /join route
_join._invites = types.SimpleNamespace(PAGE_PATH=invites.PAGE_PATH, settings=lambda: invites.Settings(on=True, mcp_url="https://board.example.invalid/mcp"))
from stackshot.web import server
from stackshot.web import publish as _web_publish
from stackshot.web.auth import signin as _signin
from stackshot.web.tools import anchors as _wt_anchors, route as _wt_route

_web_publish._publish = _wt_anchors._publish = _wt_route._publish = lambda: None

# Google's part: the code of a sign-in is traded for the token below, and the token's check says who it is
WHO = {}


async def _verify(token):
    return AccessToken(token=token, client_id="c", scopes=["openid"], expires_at=None, claims=dict(WHO))


server.mcp.auth.verify_token = _verify
_signin._ui_client_id = lambda: "test-client"
_signin._ui_http = lambda *a, **k: (200, {"access_token": "google-token"})

fails, ran = [], []


def check(name, cond, got=None):
    ran.append(name); print(("ok   " if cond else "FAIL ") + name + ("" if cond or got is None else f": {str(got)[:900]}"), flush=True)
    if not cond:
        fails.append(name)


def signed_in(ctx):
    return any(c["name"] == _signin._UI_COOKIE and c["value"] for c in ctx.cookies())


def sign_in(ctx, page, email, sub):
    """The board's sign-in as a browser goes through it: /ui/login sets the flow cookie and names the state, and Google sends the browser back to /ui/callback."""
    WHO.clear(); WHO.update(email=email, sub=sub, email_verified="true")
    started = ctx.request.get(BASE + "/ui/login", max_redirects=0)
    state = parse_qs(urlsplit(started.headers.get("location", "")).query).get("state", [""])[0]
    assert started.status == 302 and state, (started.status, started.headers)
    return page.goto(f"{BASE}/ui/callback?code=abc&state={state}")


srv = uvicorn.Server(uvicorn.Config(server.mcp.http_app(), host="127.0.0.1", port=PORT, log_level="warning", lifespan="on", timeout_graceful_shutdown=3))
th = threading.Thread(target=srv.run, daemon=True); th.start()
for _ in range(200):
    if srv.started:
        break
    time.sleep(0.05)

SHOTS = os.environ.get("INVITE_EXPIRY_SHOTS") or ""
if SHOTS:
    pathlib.Path(SHOTS).mkdir(parents=True, exist_ok=True)

from playwright.sync_api import sync_playwright
try:
    assert srv.started, "the server did not start"
    with sync_playwright() as p:
        try:
            br = p.chromium.launch()
        except Exception as e:
            print(f"no browser: {str(e).splitlines()[0][:200]}\n  install it once: uvx playwright@1.63.0 install chromium"); sys.exit(1)
        for width, phone in ((390, True), (1280, False)):
            members()
            options = {"viewport": {"width": width, "height": 800}, **({"has_touch": True, "is_mobile": True} if phone else {})}

            ctx = br.new_context(**options); page = ctx.new_page()
            r = sign_in(ctx, page, NEW, "111")
            said = page.locator("body").inner_text().strip()
            if SHOTS:
                page.screenshot(path=os.path.join(SHOTS, f"expired-{width}.png"))
            check(f"{width} px: an expired invitation reads one line that says whom to ask", r.status == 403 and said == LINE, (r.status, page.url, said[:300]))
            check(f"{width} px: ... and the browser holds no session", not signed_in(ctx), [c["name"] for c in ctx.cookies()])
            again = ctx.request.get(BASE + "/", max_redirects=0, headers={"Sec-Fetch-Mode": "navigate"})
            check(f"{width} px: ... so the board sends it back to the sign-in", again.status == 302 and again.headers.get("location", "").startswith("/ui/login"), (again.status, again.headers.get("location")))

            invites.register(NEW, "ada", invites.Settings(on=True, board=NAME, members_file=str(MEMBERS)))      # the admin sends it again
            r = sign_in(ctx, page, NEW, "111")
            check(f"{width} px: sent again, the same sign-in opens the board", r.status == 200 and urlsplit(page.url).path == "/" and signed_in(ctx), (r.status, page.url))
            ctx.close()

            got = json.loads(MEMBERS.read_text(encoding="utf-8")); got[NEW]["invited"]["at"] = ago(100); save(got)
            ctx = br.new_context(**options); page = ctx.new_page()
            r = sign_in(ctx, page, NEW, "111")
            check(f"{width} px: a person who joined long ago signs in as before", r.status == 200 and urlsplit(page.url).path == "/" and signed_in(ctx), (r.status, page.url))
            ctx.close()

            ctx = br.new_context(**options); page = ctx.new_page()
            r = page.goto(BASE + invites.PAGE_PATH)
            line = page.get_by_text(i18n.t("join.operator"), exact=True)
            check(f"{width} px: the setup page, read signed out, says who can see a person's data", r.status == 200 and line.is_visible(), (r.status, page.url, page.locator("body").inner_text()[:300]))
            wide = page.evaluate("document.documentElement.scrollWidth")
            check(f"{width} px: ... and does not scroll sideways", wide <= width, wide)
            if SHOTS:
                page.screenshot(path=os.path.join(SHOTS, f"join-{width}.png"), full_page=True)
            ctx.close()
        br.close()
finally:
    srv.should_exit = True; th.join(timeout=10)
print(("ok" if not fails else "FAILED") + f": invite expiry check, {len(ran)} checks" + (f", {len(fails)} failed" if fails else "")); sys.stdout.flush(); os._exit(1 if fails else 0)
