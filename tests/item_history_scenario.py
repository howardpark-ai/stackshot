"""An item's page answers with the item as it is and reads no git; its History is the page's own second fetch (`?part=history`), under the page's own sign-in. The line `write timing: op=item_page` says where the
page's time went. Fixture data in a temporary folder, no live store, no network.

    tests/run-suite item_history     → exit 0 / 1"""
import contextlib, io, json, logging, os, pathlib, re, subprocess, sys, time
SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _scratch, _instance, _env
tmp = _scratch.mkdtemp(prefix="itemhistory-"); T = pathlib.Path(tmp)
EMAIL = "oliver@example.org"
BASE = "http://127.0.0.1:8899"
toml = _instance.apply(pathlib.Path(STACK, "stackshot.example.toml").read_text(encoding="utf-8"))
toml = _instance.set_person(toml)
for pat, rep in ((r'(?m)^prefixes = .*$', 'prefixes = ["[home] "]'), (r'(?m)^board_url = "[^"]*"', f'board_url = "{BASE}"'),
                 (r'(?m)^base_url = "[^"]*"', f'base_url = "{BASE}"'),
                 (r'(?m)^emails = \[[^\]]*\]', f'emails = ["{EMAIL}"]'), (r'(?m)^ui_open = true', 'ui_open = false')):
    toml, n = re.subn(pat, rep, toml); assert n == 1, pat
_env.write(tmp, toml)
for d in ("store/a", "fleet/a", "state/site", "state/anchor-hub", "brain/projects", "secrets"): (T / d).mkdir(parents=True)
OWNER = "00000000-0000-4000-8000-000000000001"
now = time.time()
(T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "testbox", "claude": "1.0.0"}))
(T / "fleet/a/sessions.json").write_text(json.dumps({OWNER: {"name": "home-here", "machine": "a", "seen": now}}))
(T / "store/projects.json").write_text(json.dumps({"pages": {"projects/alpha": {"title": "Alpha", "name": "Alpha", "org": "home", "tags": [], "type": "project",
                                                                                "session": "home-here", "status": "active", "board": [], "board_open": 0}}}))
(T / "store/a/1.json").write_text(json.dumps({"id": "1", "subject": "[home] item a1", "description": "A thing. It lives here. Done when it works.", "status": "open",
                                              "updated": now - 3600, "state_updated": now - 3600, "confirmed": now - 3600, "metadata": {"owner": OWNER, "project": "projects/alpha", "next": "the next step"}}))
(T / "store/next-id").write_text("20"); (T / "store/anchors.json").write_text("{}")
(T / "brain/projects/alpha.md").write_text("---\ntitle: Alpha\n---\n\n# Alpha\n")


def git(*a): subprocess.run(["git", "-C", str(T / "store"), *a], check=True, capture_output=True)


git("init", "-q"); git("config", "user.email", "t@example.org"); git("config", "user.name", "t"); git("add", "-A"); git("commit", "-q", "-m", "fixture")

sys.path.insert(0, STACK); logging.disable(logging.INFO)
from starlette.testclient import TestClient
from stackshot.web import server; from stackshot.web.tools import anchors as _wt_anchors; from stackshot.web.tools import route as _wt_route
from stackshot.web import item_history as _ihist
from stackshot.web.auth import signin as _signin
from stackshot.core import timing as _timing
_env.no_publish()

fails, ran = [], []


def check(name, cond, got=None):
    ran.append(name); print(("ok   " if cond else "FAIL ") + name + ("" if cond or got is None else f": {got}"))
    if not cond: fails.append(name)


from stackshot.web.ui import render as _ui_render


def layers(fn):
    n = 0
    while hasattr(fn, "__wrapped__"): fn, n = fn.__wrapped__, n + 1
    return n


wrapped = {n: layers(getattr(_ui_render.Board, n)) for n in ("item_html", "history_html", "_log_row")}
check("a draw of the page and of its History is one read (and the page's is timed); a row of the list is neither", wrapped == {"item_html": 2, "history_html": 1, "_log_row": 0}, wrapped)

walks = []
_was = _ihist.commits
_ihist.commits = lambda *a: (walks.append(a), _was(*a))[1]


def signed(email): return _signin._ui_sign(json.dumps({"email": email, "exp": time.time() + 3600}))


try:
    with TestClient(server.mcp.http_app(), base_url=BASE) as c:
        def get(path, cookie):
            c.cookies.clear()
            if cookie: c.cookies.set(_signin._UI_COOKIE, cookie)
            return c.get(path, follow_redirects=False)
        said = io.StringIO()
        with contextlib.redirect_stderr(said):
            page = get("/items/a1", signed(EMAIL))
        head = page.text.split('id="comments"')[0].split('id="history"')[-1]
        check("the page answers with the item and 'Loading…' where its History goes, and reads no git", page.status_code == 200 and "item a1" in page.text and "Loading…" in head and 'class="hist"' not in head and not walks,
              (page.status_code, len(walks), head[:300]))
        lines = [x for x in said.getvalue().splitlines() if x.startswith("write timing: op=item_page ")]
        print("measured, no threshold: " + " | ".join(lines), flush=True)
        shape = r"write timing: op=item_page outcome=ok total=\d+ms " + " ".join(rf"{k}=\d+ms" for k in _timing.ITEM_PARTS)
        check("the page prints one timing line with every part", len(lines) == 1 and re.fullmatch(shape, lines[0]) is not None, lines)
        part = get("/items/a1?part=history", signed(EMAIL))
        check("the History comes from the same address, read from git", part.status_code == 200 and re.search(r'<div class="hbody" data-count="\d+">', part.text) and "ev-created" in part.text and len(walks) == 1,
              (part.status_code, len(walks), part.text[:300]))
        for name, cookie in (("nobody", None), ("a bad cookie", "not-a-cookie"), ("an address the board does not list", signed("someone@example.net"))):
            a, b = get("/items/a1", cookie), get("/items/a1?part=history", cookie)
            check(f"{name} is refused the History as the page is", a.status_code != 200 and b.status_code == a.status_code and "hbody" not in b.text and len(walks) == 1, (a.status_code, b.status_code, len(walks)))
        check("an item the board does not hold is 404", get("/items/a404?part=history", signed(EMAIL)).status_code == 404)
finally:
    _ihist.commits = _was

print(("ok" if not fails else "FAILED") + f": item history scenario, {len(ran)} checks" + (f", {len(fails)} failed" if fails else "")); sys.stdout.flush(); os._exit(1 if fails else 0)
