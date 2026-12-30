"""Scenario test for a board's client API under its own name (`[web] client_api_under_name`; web/app.py BoardAddress, core/config.py web_client_api_under_name) — made-up data, a temp folder, the
routes through Starlette's test client, no live store, no network.

Covers:
  * on: every declared `/client/...` route is reached at `/bd/client/...`; no token, a wrong token, another board's token and a member's browser sign-in are refused there with the answer the
    root gives, and this board's token is accepted on the named reads and the held poll and refused on the rest (the GitHub token route among them);
  * everything else answers the same with the setting on and off: the pages, the sign-in, `/mcp`, `/keys`, the other machine routes, `/bd/client`, a path under it that no route takes, another
    name, path tricks and the root addresses;
  * off (the default), and any value but the TOML boolean true: `/bd/client/...` answers as before (the sign-in redirect, or the one 404 for a signed-in person);
  * the request log names the route as at the root and the machine, and holds no token.

    tests/run-suite client_under_name        -> exit 0 / 1"""
import hashlib, json, logging, os, pathlib, re, sys, time

SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _scratch, _instance, _env
sys.path.insert(0, STACK)
tmp = _scratch.mkdtemp(prefix="client-under-name-"); T = pathlib.Path(tmp)
BOARD = "https://board.example.org"
MEMBER = "member-a@example.org"
VM, OTHER_MACHINE = "box-vm", "box-w"
TOKEN, TOKEN_W, TOKEN_ELSEWHERE, TOKEN_WRONG = ("t" * 20 + c * 20 for c in "abcd")

toml = _instance.apply(_instance.base_toml())
toml = _instance.set_person(toml, "member-a")
for pat, rep in ((r'(?m)^board_url = "[^"]*"', f'board_url = "{BOARD}/bd"'), (r'(?m)^base_url = "[^"]*"', f'base_url = "{BOARD}"'), (r'(?m)^emails = \[[^\]]*\]', f'emails = ["{MEMBER}"]'),
                 (r'(?m)^ui_open = true', 'ui_open = false'), (r'(?ms)^(\[vm_github\][^\n]*\n.*?)^machine = ""', rf'\g<1>machine = ["{VM}", "sample"]\ntoken_machines = ["sample"]\ndelivery = {{ "sample" = "sample-deliver" }}'),
                 (r'(?ms)^(\[vm_github\][^\n]*\n.*?)^app_dir = ""', rf'\g<1>app_dir = "{tmp}/no-app"'), (r'(?ms)^(\[vm_github\][^\n]*\n.*?)^write = \[\]', r'\g<1>write = ["example-org/example-repo"]')):
    toml, n = re.subn(pat, rep, toml); assert n == 1, pat
toml += '\n[web]\npath_prefix = "bd"\nclient_api_under_name = true\n'
toml = _env.write(tmp, toml)
for d in ("store/a", "fleet/a", "state/anchors", "brain/projects", "secrets", "other-board/secrets", "touch"): (T / d).mkdir(parents=True)


def clients(folder, tokens):
    (T / folder / "clients.json").write_text(json.dumps({m: {"sha256": hashlib.sha256(t.encode()).hexdigest(), "created": "2026-01-01T00:00:00Z"} for m, t in tokens.items()}))


clients("secrets", {VM: TOKEN, OTHER_MACHINE: TOKEN_W})
clients("other-board/secrets", {VM: TOKEN_ELSEWHERE})      # the same machine name, minted by another board
now = time.time()
(T / "store/projects.json").write_text(json.dumps({"pages": {}}))
(T / "store/a/1.json").write_text(json.dumps({"id": "1", "subject": "[work] item a1", "description": "- A fixture item.", "status": "open", "updated": now - 3600, "state_updated": now - 3600,
                                              "confirmed": now - 3600, "metadata": {"owner": "alpha-build", "mover": "alpha-build", "next": "alpha-build: build it"}}))
(T / "store/next-id").write_text("40"); (T / "store/anchors.json").write_text("{}")
logging.disable(logging.INFO)
fails, ran = [], []


def check(name, cond, got=None):
    ran.append(name)
    if not cond:
        fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:900]}" if got is not None else ""), flush=True)


from stackshot.web import member_reach as _reach, server
from stackshot.core import config as _cfg
from stackshot.web.auth import signin as _signin

_env.no_publish()
_cfg.CFG["members"] = [{"name": "member-a", "emails": [MEMBER]}]
_env.sign_in("google")

from starlette.testclient import TestClient

COOKIE = _signin._ui_sign(json.dumps({"email": MEMBER, "exp": time.time() + 3600}))
app = server.mcp.http_app()
routed = app
while not hasattr(routed, "routes"): routed = routed.app
ROUTES = [(m, r.path) for r in routed.routes if str(getattr(r, "path", "")).startswith("/client/") for m in sorted(r.methods - {"HEAD"})]
check("the client routes are read from the app", len(ROUTES) >= 10 and ("POST", "/client/vm-github-tokens") in ROUTES, ROUTES)


def concrete(method, pattern):
    return pattern.replace("{what}", "whoami" if method == "GET" else "poll").replace("{key}", "a1").replace("{n}", "1").replace("{id}", "x").replace("{name}", "y")


def setting(value):
    _cfg.CFG["web"]["client_api_under_name"] = value


# A page drawn a minute later says so: its second, its minute in the tooltips, and the date in the "drawn at" title and the offline line.
DRAWN = re.compile(rb' data-ts="\d+"| data-tip="[^"]*\d{4}-\d{2}-\d{2} \d{2}:\d{2}[^"]*"|<meta name="stackshot-rendered" content="\d+">|[A-Z][a-z]{2} [A-Z][a-z]{2} \d{1,2}[a-z]{2} \d{2}:\d{2}')


with TestClient(app, base_url=BOARD, raise_server_exceptions=False) as c:
    def req(method, path, token=None, member=False):
        c.cookies.clear()
        if member: c.cookies.set(_signin._UI_COOKIE, COOKIE)
        headers = {"Authorization": f"Bearer {token}"} if token else {}
        body = {"json": {"wait": 0, "sessions": []}} if method == "POST" else {}
        return c.request(method, path, headers=headers, follow_redirects=False, **body)

    def shape(r): return (r.status_code, r.headers.get("location", ""), DRAWN.sub(b"", r.content))      # without the stamps of when a page was drawn

    refused = (("no token", {}), ("a wrong token", {"token": TOKEN_WRONG}), ("another board's token", {"token": TOKEN_ELSEWHERE}), ("a member's browser sign-in", {"member": True}))
    for method, pattern in ROUTES:
        path = concrete(method, pattern)
        for who, kw in refused:
            here, root = req(method, "/bd" + path, **kw), req(method, path, **kw)
            check(f"on: {method} {pattern} refuses {who}, as at the root", here.status_code == 401 and shape(here) == shape(root), (shape(here), shape(root)))

    r = req("GET", "/bd/client/items?key=alpha-build", TOKEN)
    check("on: this board's token is accepted", r.status_code == 200 and b"item a1" in r.content, shape(r))
    r = req("POST", "/bd/client/poll", TOKEN)
    check("on: the held poll answers", r.status_code == 200 and r.json()["machine"] == VM, shape(r))
    # a machine token on the name opens the named routes alone (web/member_reach.py VM_TOKEN_ROUTES; client_under_name_hold holds the whole list)
    for method, path in (("GET", "/bd/client/whoami"), ("GET", "/bd/client/config"), ("GET", "/bd/client/items/a1"), ("POST", "/bd/client/vm-github-tokens")):
        r = req(method, path, TOKEN)
        check(f"on: {method} {path} is refused to the token", r.status_code == 403 and r.json() == {"error": _reach.VM_TOKEN_CLOSED}, shape(r))

    PATHS = ["/bd", "/bd/", "/bd/items/a1", "/bd/closed", "/bd/client", "/bd/client/", "/bd/client/whoami/deeper", "/bd/client/items/a1/deeper/still", "/bd/clientx/whoami", "/bd/mcp", "/bd/ui/login",
             "/bd/keys/enroll", "/bd/keys/pass", "/bd/frontdoor/verify", "/bd/healthz", "/bd/.well-known/oauth-authorization-server", "/bd/api/call-record", "/bd/hook/github", "/bd/join", "/bd/bd/client/whoami",
             "/other/client/whoami", "/BD/client/whoami", "/bd//client/whoami", "/bd/client%2Fwhoami", "/bd/client/%2e%2e/mcp", "/client/whoami", "/client/items/a1", "/healthz", "/items/a1", "/"]
    CASES = [(m, p, kw) for p in PATHS for m in ("GET", "POST") for kw in ({}, {"token": TOKEN}, {"member": True})]
    CASES += [(m, "/bd/client/whoami", {"token": TOKEN}) for m in ("DELETE", "PUT", "OPTIONS")]
    req("GET", "/bd/", member=True)      # the first read draws the home
    on = [shape(req(m, p, **kw)) for m, p, kw in CASES]
    setting(False)
    off = [shape(req(m, p, **kw)) for m, p, kw in CASES]
    moved = [(m, p, sorted(kw), a[:2], b[:2]) for (m, p, kw), a, b in zip(CASES, on, off, strict=True) if a != b]
    held = {("GET", "/client/whoami"), ("POST", "/client/whoami"), ("GET", "/client/items/a1")}      # the VM's own token at the root: not named routes, so refused while the setting is on
    check("the VM's token at the root is refused the routes that are not named", {(x[0], x[1]) for x in moved if x[2] == ["token"] and x[3][0] == 403} == held, moved[:6])
    rest = [x for x in moved if not ((x[0], x[1]) in held and x[2] == ["token"])]
    check("every other request answers the same with the setting on and off", not rest, rest[:6])

    for value in (False, None, "true", 1):
        setting(value)
        r, m = req("GET", "/bd/client/whoami", TOKEN), req("GET", "/bd/client/whoami", member=True)
        check(f"off ({value!r}): the token gets the sign-in redirect", r.status_code == 302 and r.headers["location"].startswith("/ui/login?next=%2Fbd%2Fclient%2Fwhoami"), shape(r))
        check(f"off ({value!r}): a signed-in person gets the one 404", m.status_code == 404, shape(m))
    setting(True)
    check("read live: on again without a restart", req("GET", "/bd/client/items?key=alpha-build", TOKEN).status_code == 200)

text = "".join(p.read_text() for p in sorted((T / "state/requests").glob("requests-*.jsonl")))
lines = [json.loads(x) for x in text.splitlines()]
check("log: a call at the name is logged as the route and the machine", any(x.get("route") == "/client/items" and x.get("caller") == VM and x.get("status") == 200 for x in lines), lines[:3])
check("log: a refused call is logged by the root's route name", any(x.get("route") == "/client/{other}" and x.get("caller") == "anon" and x.get("status") == 401 for x in lines), lines[:3])
check("log: no client call is logged under the name once it is served", not [x for x in lines if x.get("status") in (200, 401, 403) and str(x.get("route", "")).startswith("/bd/client/")])
check("log: no token in it", not any(t in text for t in (TOKEN, TOKEN_W, TOKEN_ELSEWHERE, TOKEN_WRONG)))
print(f"{len(ran) - len(fails)}/{len(ran)} checks passed")
sys.exit(1 if fails else 0)
