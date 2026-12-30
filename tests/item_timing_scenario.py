"""Each view of an item prints one `write timing:` line saying where its time went: the page of its own (op=item_page), the full view (op=item_full) and the panel's article (op=item_panel).
Fixture data in a temporary folder, no live store, no network. The measured lines are printed, with no threshold.

    tests/run-suite item_timing     → exit 0 / 1"""
import contextlib, io, json, logging, os, pathlib, re, sys, time
SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _scratch, _instance, _env
tmp = _scratch.mkdtemp(prefix="itemtiming-"); T = pathlib.Path(tmp)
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

sys.path.insert(0, STACK); logging.disable(logging.INFO)
from starlette.testclient import TestClient
from stackshot.web import server; from stackshot.web.tools import anchors as _wt_anchors; from stackshot.web.tools import route as _wt_route
from stackshot.web.auth import signin as _signin
from stackshot.core import timing as _timing
_env.no_publish()

fails, ran = [], []


def check(name, cond, got=None):
    ran.append(name); print(("ok   " if cond else "FAIL ") + name + ("" if cond or got is None else f": {got}"))
    if not cond: fails.append(name)


with TestClient(server.mcp.http_app(), base_url=BASE) as c:
    c.cookies.set(_signin._UI_COOKIE, _signin._ui_sign(json.dumps({"email": EMAIL, "exp": time.time() + 3600})))
    for op, path, headers in (("item_page", "/items/a1", {}), ("item_full", "/items/a1/brief", {"Sec-Fetch-Dest": "document"}), ("item_panel", "/items/a1/brief", {"Sec-Fetch-Dest": "empty"})):
        said = io.StringIO()
        with contextlib.redirect_stderr(said):
            r = c.get(path, headers=headers, follow_redirects=False)
        lines = [x for x in said.getvalue().splitlines() if x.startswith("write timing: ")]
        print("measured, no threshold: " + " | ".join(lines), flush=True)
        shape = rf"write timing: op={op} outcome=ok total=\d+ms " + " ".join(rf"{k}=\d+ms" for k in _timing.ITEM_PARTS)
        check(f"{op}: the view answers and prints one timing line with every part", r.status_code == 200 and len(lines) == 1 and re.fullmatch(shape, lines[0]) is not None, (r.status_code, lines))

print(("ok" if not fails else "FAILED") + f": item timing scenario, {len(ran)} checks" + (f", {len(fails)} failed" if fails else "")); sys.stdout.flush(); os._exit(1 if fails else 0)
