#!/usr/bin/env python3
"""Scenario test for the header's search box (stackshot/web/app.py, ui/search.py): a person who has the app's search, which is the owner of a server that serves the app ([sessions_proxy],
routes/sessions_proxy.py `has_app_search`), gets no search box in any page's header; everyone else keeps it. Every page's header is made of the same parts for a given person.

One made-up board named `northwind` behind its path prefix, with two people: ada, who runs it, and bob, a member who does not.

    tests/run-suite header_search        -> exit 0 / 1"""
import json, logging, os, pathlib, re, sys, time
from urllib.parse import urlsplit, parse_qs

SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _scratch, _instance
sys.path.insert(0, STACK)
tmp = _scratch.mkdtemp(prefix="header-search-"); T = pathlib.Path(tmp)
BOARD = "https://board.example.invalid"
NAME = "northwind"
ADA = "ada@example.invalid"
BOB = "bob@example.invalid"
MEMBERS = T / "members.json"
SECRET = "[masked secret]" + "s" * 32
MEMBERS.write_text(json.dumps({"ada": {"boards": [NAME], "emails": [ADA]}, "bob": {"boards": [NAME], "emails": [BOB]}}), encoding="utf-8")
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
PROXY = {"url": "https://127.0.0.1:9", "host": "sessions.example.test", "key_file": f"{tmp}/none.key"}
SHELL_TOML = f'''
[sessions_proxy]
url = "{PROXY['url']}"
host = "{PROXY['host']}"
key_file = "{PROXY['key_file']}"

[behind_frontdoor]
members_file = "{MEMBERS}"
board_name = "{NAME}"
identity_secret_file = "{tmp}/secrets/identity"

[frontdoor]
identity_header = "x-forwarded-user"
identity_secret_file = "{tmp}/secrets/identity"
members_file = "{MEMBERS}"

[[frontdoor.backends]]
name = "{NAME}"
url = "http://127.0.0.1:8010/mcp"
token_file = "{tmp}/secrets/board-token"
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
(T / "store/a/1.json").write_text(json.dumps({"id": "1", "subject": "[work] the agent job", "description": "- A fixture item.", "status": "open", "updated": now - 3 * H, "state_updated": now - 3 * H,
    "confirmed": now - 3 * H, "metadata": {"owner": BUILD_S, "project": "projects/alpha", "mover": "alpha-build", "next": "alpha-build: build it"}}))
(T / "store/next-id").write_text("40"); (T / "store/anchors.json").write_text("{}")
import subprocess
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
from stackshot.service import store as _svcstore, writes as _writes
from stackshot.web.auth import signin as _signin
from stackshot.web.routes import canvas as _routes_canvas
from stackshot.web.routes import my_boards as _mb, my_boards_links as _mbl
from stackshot.web.tools import anchors as _wt_anchors, route as _wt_route
from stackshot.audit import audit as _audit, audit_overview as _ov
from stackshot.web import runners as _runners

_web_publish._publish = _wt_anchors._publish = _wt_route._publish = lambda: None
_signin._ui_client_id = lambda: "test-client"
_signin._auth_mode = lambda: "google"
with _writes.ITEM_LOCK:
    _writes.save("a1", _svcstore._load("a1"))
_audit.status = lambda *a, **k: {"enabled": True, "running": False, "last": None}
_ov.card = lambda *a, **k: {"groups": [], "note": ""}
_runners.enabled = lambda: True
_runners.peek = lambda: {"ts": time.time(), "runners": [{"name": "r1"}], "failed": [], "errors": {}}
_runners.counts = lambda snap: [{"box": "box-a", "online": 1, "active": 0, "state": "idle"}]
_runners.card_total = lambda c: {"cls": "", "text": "0/1"}
_runners.serve = lambda: {"ts": time.time(), "runners": [{"name": "r1", "box": "box-a", "repo": "o/r", "state": "idle", "disabled": False, "kind": "", "reason": "", "job": None}], "failed": [], "errors": {},
                          "switch": {"box-a": {"ok": True, "mode": "on"}}, "route": {}, "recent": {}}
# a canvas the store has: the canvas routes read it through `lookup`
CANVAS = ({"number": 1, "item": "", "title": "a canvas", "current": {"id": "x", "sha256": "0" * 64}, "versions": []}, None, {"id": "x", "sha256": "0" * 64})
_routes_canvas.lookup = lambda number, version=None: CANVAS if str(number) == "1" else None


from stackshot.core import config as _cfg

PAGES = (f"/?board={NAME}", f"/{NAME}/items/a1", f"/projects?board={NAME}", f"/projects/alpha?board={NAME}", f"/closed?board={NAME}", f"/{NAME}/search?q=agent")
NO_BOARD_PAGES = ("/", "/closed", "/runners", "/audits")      # no board named: no box for anyone, as before
BOX = '<form class="sbox"'


def header_of(page):
    m = re.search(r'<header class="top">.*?</header>', page, re.S)
    return m.group(0) if m else ""


def parts_of(header):
    """Which of the header's parts it draws, in their order (the board links and the connection strip are a page's own)."""
    marks = (("panel", 'id="panel-open"'), ("title", 'class="hbar"'), ("counts", '<nav class="hcards"'), ("search", BOX))
    return [name for _at, name in sorted((header.find(mark), name) for name, mark in marks if mark in header)]


def get(c, who, path, **headers):
    c.cookies.clear()
    c.cookies.set(_signin._UI_COOKIE, _signin._ui_sign(json.dumps({"email": who, "exp": time.time() + 3600})))
    r = c.get(path, headers=headers)
    check(f"{who.split('@')[0]} {path}: answers 200", r.status_code == 200, (r.status_code, r.headers.get("location")))
    return r.text


FULL, WITHOUT = ["panel", "title", "counts", "search"], ["panel", "title", "counts"]
app = server.mcp.http_app()
try:
    _ui.PREFIX = "/" + NAME
    with TestClient(_webapp.BoardAddress(app, "/" + NAME), base_url=BOARD, raise_server_exceptions=False) as c:
        _ab.clear(); _rows.clear()
        for path in PAGES:
            page = get(c, ADA, path)
            check(f"owner {path}: no search box, and the header's parts are the same as every other page's", BOX not in page and parts_of(header_of(page)) == WITHOUT, (parts_of(header_of(page)), BOX in page))
            frag = get(c, ADA, path, **{"X-Sala-Shell": "1"})
            check(f"owner {path}: the fragment the app mounts has no search box", 'data-ss-fragment="1"' in frag and BOX not in frag, frag[:200])
            page = get(c, BOB, path)
            check(f"member {path}: the header has the search box, and the same parts as every other page's", parts_of(header_of(page)) == FULL, parts_of(header_of(page)))
        for path in NO_BOARD_PAGES:
            for who in (ADA,) if path in ("/runners", "/audits") else (ADA, BOB):      # Runners and Audits are the owner's
                page = get(c, who, path)
                check(f"{who.split('@')[0]} {path}: a page of no one board draws no search box", BOX not in page)
        page = get(c, ADA, f"/{NAME}/search?q=agent")
        check("owner: the Search page keeps its own query box and form", 'id="se-form"' in page and 'id="se-query"' in page)
        held = _cfg.CFG.pop("sessions_proxy")
        try:
            page = get(c, ADA, f"/{NAME}/items/a1")
            check("a server that serves no app: the owner has no other search, so the header keeps the box", parts_of(header_of(page)) == FULL, parts_of(header_of(page)))
        finally:
            _cfg.CFG["sessions_proxy"] = held
finally:
    _ui.PREFIX = ""

print(f"{len(ran) - len(fails)}/{len(ran)} checks passed")
sys.exit(1 if fails else 0)
