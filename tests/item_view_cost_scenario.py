"""Scenario test for what one item's full view reads (stackshot/web/routes/brief.py `drawn` and `counts`, web/ui/brief.py `_COUNTS_JS`, routes/my_boards.py `root`, web/ui/render_home.py `queued_behind`): one made-up board in the `/`
shell, its one member, a temp folder, the routes through Starlette's test client, no network.

Covers:
  * an item's page classifies the item it shows and no other (model.derive is watched), so its cost does not grow with the board; with `[model] queued_behind` on, the same for an item that cannot be queued;
  * the page is sent with its count cards not yet read, never as 0, and the script that asks for them;
  * the counts it then asks for (`/?part=counts`) are the numbers `/` shows.

    tests/run-suite item_view_cost        -> exit 0 / 1"""
import json, logging, os, pathlib, re, subprocess, sys, time

SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _scratch, _instance
sys.path.insert(0, STACK)
tmp = _scratch.mkdtemp(prefix="item-view-cost-"); T = pathlib.Path(tmp)
BOARD = "https://board.example.invalid"
ADA = "ada@example.invalid"
MEMBERS = T / "members.json"
MEMBERS.write_text(json.dumps({"ada": {"boards": ["main"], "emails": [ADA]}}))
toml = _instance.apply(_instance.base_toml())
toml = toml.replace('session_links = "~/.local/state/salamander/fleet"', 'session_links = ""', 1)
for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"),
                 ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"), ("project_touch", f"{tmp}/touch"), ("rules", f"{tmp}/RULES.md"), ("timezone", "Asia/Dubai")):
    toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
toml = _instance.set_person(toml, "ada")
for pat, rep in ((r'(?m)^prefixes = .*$', 'prefixes = ["[work] "]'), (r'(?m)^board_url = "[^"]*"', f'board_url = "{BOARD}"'), (r'(?m)^base_url = "[^"]*"', f'base_url = "{BOARD}"'),
                 (r'(?m)^emails = \[[^\]]*\]', f'emails = ["{ADA}"]'), (r'(?m)^ui_open = true', 'ui_open = false')):
    toml, n = re.subn(pat, rep, toml); assert n == 1, pat
toml += f'''
[behind_frontdoor]
members_file = "{MEMBERS}"
board_name = "main"

[frontdoor]
identity_header = "x-forwarded-user"
members_file = "{MEMBERS}"

[[frontdoor.backends]]
name = "main"
url = "http://127.0.0.1:8010/mcp"
token_file = "{tmp}/secrets/main-token"
'''
(T / "stackshot.toml").write_text(toml, encoding="utf-8")
(T / "RULES.md").write_text("# rules\n\n" + "- a rule the connector serves, long enough to count as a rulebook.\n" * 20, encoding="utf-8")
os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off", STACKSHOT_FLEET_DIR=f"{tmp}/fleet"); os.environ.pop("STACKSHOT_URL", None)
for d in ("store/a", "fleet/a", "state/anchors", "brain/projects", "secrets", "touch"):
    (T / d).mkdir(parents=True)
BUILD_S = "00000000-0000-4000-8000-000000000001"
now = time.time()
(T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "box-a", "claude": "1.0.0"}))
(T / "fleet/a/sessions.json").write_text(json.dumps({BUILD_S: {"name": "alpha-build", "machine": "a", "seen": now}}))
(T / "store/projects.json").write_text(json.dumps({"pages": {"projects/alpha": {"title": "Alpha", "name": "Alpha", "org": "work", "tags": [], "type": "project", "session": "alpha-build",
    "agents": {"alpha-build": "builds it"}, "back_agents": {"alpha-build": "builds it"}, "status": "active", "board": [], "board_open": 0}}}))
(T / "brain/projects/alpha.md").write_text("---\ntitle: Alpha\n---\n\n# Alpha\n")
ASK = "Decide: whether to ship the change · Recommend: Ship · Stakes: a week of delay · By: no date"
OPTS = [{"label": "Wait", "line": "Wait for the next release", "recommended": False}, {"label": "Ship", "line": "Ship it now", "recommended": True}]
DECISION, PARKED, CLOSED, AGENT = "a4", "a1", "a2", "a3"      # by i % 4 below


def item(i):
    meta = {"owner": BUILD_S, "project": "projects/alpha", "mover": "alpha-build", "next": "alpha-build: build it"}
    status = "open"
    if i % 4 == 0:
        meta.update(needs="decision", ask=ASK, options=OPTS, mover="ada")
    elif i % 4 == 1:
        meta.update(until="2099-01-01", wait_kind="time", wait_basis="soak ends 2099-01-01")
    elif i % 4 == 2:
        status = "completed"; meta.update(outcome="done", reason="shipped", outcome_text="- done")
    return {"id": str(i), "subject": f"[work] item number {i}", "description": "- A fixture item.", "status": status,
            "updated": now - 3600 - i, "state_updated": now - 3600 - i, "confirmed": now - 3600 - i, "metadata": meta}


for i in range(1, 41):
    (T / f"store/a/{i}.json").write_text(json.dumps(item(i)))
(T / "store/next-id").write_text("50"); (T / "store/anchors.json").write_text("{}")
git = lambda *a: subprocess.run(["git", "-C", f"{tmp}/store", "-c", "user.name=t", "-c", "user.email=t@example.invalid", *a], check=True, capture_output=True)
git("init", "-q"); git("add", "-A"); git("commit", "-q", "-m", "fixture")
logging.disable(logging.INFO)
fails, ran = [], []


def check(name, cond, got=None):
    ran.append(name)
    if not cond:
        fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:900]}" if got is not None else ""), flush=True)


from stackshot.web import server, all_boards as _ab, home_rows as _rows
from stackshot.core import config as _cfg
from stackshot.model import model as _model
from stackshot.web import publish as _web_publish
from stackshot.web.auth import signin as _signin
from stackshot.web.tools import anchors as _wt_anchors, route as _wt_route

_web_publish._publish = _wt_anchors._publish = _wt_route._publish = lambda: None
_ab.TIMEOUT_SECONDS = 60.0      # a slow machine must not turn the board's rows into "slow"
_signin._ui_client_id = lambda: "test-client"
_signin._auth_mode = lambda: "google"

from starlette.testclient import TestClient

COOKIE = _signin._ui_sign(json.dumps({"email": ADA, "exp": time.time() + 3600}))
NAV = {"accept": "text/html", "sec-fetch-mode": "navigate", "sec-fetch-dest": "document"}
derived = set()
real_derive = _model.derive


def watched(row, *a, **kw):
    derived.add(str(row.get("gid")))
    return real_derive(row, *a, **kw)


def cards(page):
    """The numbers of the count cards in a page's header, in order."""
    nav = re.search(r'<nav class="hcards" id="counts".*?</nav>', page, re.S)
    return re.findall(r"<b>([^<]*)</b>", nav.group(0)) if nav else []


with TestClient(server.mcp.http_app(), base_url=BOARD, raise_server_exceptions=False) as c:
    c.cookies.set(_signin._UI_COOKIE, COOKIE)

    def view(key):
        """An item's link followed as a browser does, and the items classified on the way."""
        derived.clear()
        r = c.get(f"/?item=main/{key}", headers=NAV, follow_redirects=False)
        path = r.headers.get("location", "")
        r = c.get(path, headers=NAV, follow_redirects=False)
        return path, r, set(derived)

    _model.derive = watched
    try:
        for rule in (False, True):
            _cfg.CFG.setdefault("model", {})["queued_behind"] = rule
            for what, key in (("a decision", DECISION), ("a parked item", PARKED), ("a closed item", CLOSED), ("an item on an agent", AGENT)):
                if rule and key == AGENT:      # it can be queued behind its mover's other work, which takes every open row
                    continue
                _rows.clear(); _ab.clear()
                path, r, seen = view(key)
                on = f"queued_behind {'on' if rule else 'off'}: {what}"
                check(f"{on}: its page is the full view of the item", r.status_code == 200 and '<article class="bitem"' in r.text and 'id="brief-page"' in r.text, (path, r.status_code))
                check(f"{on}: the view classifies no item but the one shown", len(seen) <= 1 and seen <= {key, key[1:]}, sorted(seen))
                check(f"{on}: the five count cards are sent not yet read, never 0, with the script that reads them", cards(r.text) == ["\u2026"] * 5 and "/?part=counts" in r.text, cards(r.text))
        _cfg.CFG["model"]["queued_behind"] = False
        _rows.clear(); _ab.clear()
        path, _r, _seen = view(DECISION)
        derived.clear()
        counts = c.get("/?part=counts")
        check("the watch is not vacuous: reading the counts classifies the board", len(derived) > 10, len(derived))
        home = c.get("/", headers=NAV)
        check("the counts the view asks for are the ones `/` shows", counts.status_code == 200 and len(cards(home.text)) == 5 and cards(counts.text) == cards(home.text) and cards(home.text)[0] == "10", (counts.status_code, cards(counts.text), cards(home.text)))
        c.cookies.clear()
        r = c.get("/?part=counts", follow_redirects=False)
        check("signed out, the counts are not given", r.status_code != 200 and 'id="counts"' not in r.text, (r.status_code, r.text[:80]))
    finally:
        _model.derive = real_derive

print(f"{len(ran) - len(fails)}/{len(ran)} checks passed")
sys.exit(1 if fails else 0)
