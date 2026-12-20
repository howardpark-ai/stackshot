"""Scenario test for two fail-closed edges of the /client and /keys routes: a clients file that holds valid JSON which is not an object, and the arrival log of paths that carry no page.

Covers:
  * a clients file holding `[]`, `"x"`, `null` or `1` (valid JSON, not an object) is the same as no clients: a machine route with a 40-character bearer answers 401 (never 500), and a pass-taking verb
    with a live caller pass answers what it answers when the file is `{}` (never 500); a clients file that is an object still lets its machine's token through (the control);
  * a GET to /keys, /keys/other, /client and /client/a/b writes no arrival line, while a GET to another unmatched path still writes one.

    tests/run-suite client_fail_closed  → exit 0 / 1"""
import hashlib, json, logging, os, pathlib, re, sys, time
SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _scratch, _instance, _form_pass
sys.path.insert(0, STACK)
tmp = _scratch.mkdtemp(prefix="clientfailclosed-"); T = pathlib.Path(tmp)
BOARD = "https://board.example.org"
TOKEN = "a" * 40
toml = _instance.apply(_instance.base_toml())
toml = toml.replace('session_links = "~/.local/state/salamander/fleet"', 'session_links = ""', 1); assert 'session_links = ""' in toml
for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"),
                 ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"), ("project_touch", f"{tmp}/touch"), ("rules", f"{tmp}/RULES.md"), ("timezone", "Asia/Dubai")):
    toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
toml = _instance.set_person(toml, "member-a")
(T / "stackshot.toml").write_text(toml, encoding="utf-8")
(T / "RULES.md").write_text("# rules\n\n" + "- a rule the connector serves, long enough to count as a rulebook.\n" * 20, encoding="utf-8")
os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off", STACKSHOT_FLEET_DIR=f"{tmp}/fleet"); os.environ.pop("STACKSHOT_URL", None)
for d in ("store", "fleet", "state", "brain/projects", "secrets", "touch"): (T / d).mkdir(parents=True)
(T / "store/next-id").write_text("1"); (T / "store/anchors.json").write_text("{}"); (T / "store/projects.json").write_text(json.dumps({"pages": {}}))
CLIENTS = T / "secrets/clients.json"
logging.disable(logging.INFO)
fails, ran = [], []


def check(name, cond, got=None):
    ran.append(name)
    if not cond:
        fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:700]}" if got is not None else ""), flush=True)


def arrival_lines():
    out = []
    for p in sorted((T / "state/arrivals").glob("*")) if (T / "state/arrivals").is_dir() else []:
        out += [x for x in p.read_text(encoding="utf-8").splitlines() if x.strip()]
    return out


from stackshot.web import server
from starlette.testclient import TestClient

PASS, _PASS_M = _form_pass.issue("sala", "sala key")
HM = {"Authorization": "Bearer " + TOKEN}
HP = {"Authorization": "Bearer " + PASS}
RETIRE = {"project": "no-such-project", "name": "x"}

with TestClient(server.mcp.http_app(), base_url=BOARD, raise_server_exceptions=False) as c:
    # ---- 1. the clients file
    CLIENTS.write_text(json.dumps({"alpha": {"sha256": hashlib.sha256(TOKEN.encode()).hexdigest(), "created": "2026-01-01T00:00:00"}}))
    r = c.get("/client/whoami", headers=HM)
    check("control: an object file lets its machine's token through", r.status_code == 200, (r.status_code, r.text))
    CLIENTS.write_text("{}")
    r = c.post("/client/project-agent-retire", json=RETIRE, headers=HP)
    base_pass = r.status_code
    check("control: a live pass on a pass verb is not a 500 with an empty object file", base_pass < 500 and base_pass != 401, base_pass)
    for body in ("[]", '"x"', "null", "1"):
        CLIENTS.write_text(body)
        r = c.get("/client/whoami", headers=HM)
        check(f"clients file {body}: a 40-character bearer is 401", r.status_code == 401, (r.status_code, r.text))
        r = c.post("/client/project-agent-retire", json=RETIRE, headers=HP)
        check(f"clients file {body}: a live pass on a pass verb answers as it does with {{}}", r.status_code == base_pass, (r.status_code, base_pass))
        r = c.post("/client/project-agent-retire", json=RETIRE, headers=HM)
        check(f"clients file {body}: a 40-character bearer on a pass verb is 401 or 403, not 500", r.status_code in (401, 403), r.status_code)
    CLIENTS.write_text(json.dumps({"alpha": {"sha256": hashlib.sha256(TOKEN.encode()).hexdigest(), "created": "2026-01-01T00:00:00"}}))
    check("control again: the object file still lets the token through", c.get("/client/whoami", headers=HM).status_code == 200)

    # ---- 2. the arrival log
    time.sleep(1.0)
    before = len(arrival_lines())
    for path in ("/keys", "/keys/other", "/client", "/client/a/b"):
        c.get(path)
    time.sleep(1.0)
    check("a GET to /keys, /keys/other, /client and /client/a/b writes no arrival line", len(arrival_lines()) == before, arrival_lines()[before:])
    c.get("/no-such-page-here")
    for _ in range(50):
        if len(arrival_lines()) > before:
            break
        time.sleep(0.1)
    time.sleep(0.5)
    check("a GET to another unmatched path writes one arrival line", len(arrival_lines()) == before + 1, arrival_lines()[before:])

print(("ok" if not fails else "FAILED") + f": client fail closed scenario, {len(ran)} checks" + (f", {len(fails)} failed" if fails else "")); sys.stdout.flush()
os._exit(1 if fails else 0)
