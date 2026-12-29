"""Scenario test for the sign-in page (web/routes/signins.py and the store half of service/jobs.py): `GET /signins` and `POST /signins`, over the real app with the board's own sign-in on.

The registry's answer (which walls a person registers) is made up here; its rules are tests/registry_jobs_scenario.py's, against a throwaway Postgres. The store command is a script of this
suite's that writes down what it was given. Made-up people and values, temp folders, nothing but the loopback.

    tests/run-suite signins   -> exit 0 / 1"""
import contextlib, io, json, os, pathlib, re, sys, time
from urllib.parse import urlencode

SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
sys.path.insert(0, SCR); sys.path.insert(0, STACK)
import _scratch, _instance

fails, ran = [], []
def check(name, cond, got=None):
    ran.append(name)
    if not cond:
        fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:600]}" if got is not None else ""), flush=True)

BOARD, ADA = "https://board.example.invalid", "ada@example.invalid"
PAGE = {"accept": "text/html,application/xhtml+xml", "sec-fetch-mode": "navigate", "sec-fetch-dest": "document"}
T = pathlib.Path(_scratch.mkdtemp(prefix="signins-"))
toml = _instance.set_person(_instance.apply(_instance.base_toml()), "ada")
toml = toml.replace('session_links = "~/.local/state/salamander/fleet"', 'session_links = ""', 1)
for key, val in (("repo", T), ("store", T / "store"), ("markdown", T / "board.md"), ("brain", T / "brain"), ("state", T / "state"), ("secrets", T / "secrets"), ("project_touch", T / "touch"), ("rules", T / "RULES.md")):
    toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
for pat, rep in ((r'(?m)^board_url = "[^"]*"', f'board_url = "{BOARD}"'), (r'(?m)^base_url = "[^"]*"', f'base_url = "{BOARD}"'), (r'(?m)^emails = \[[^\]]*\]', f'emails = ["{ADA}"]'),
                 (r'(?m)^ui_open = true', 'ui_open = false')):
    toml, n = re.subn(pat, rep, toml); assert n == 1, pat
for sub in ("store/a", "fleet", "state", "brain/projects", "touch", "secrets", "home"):
    (T / sub).mkdir(parents=True, exist_ok=True)
(T / "stackshot.toml").write_text(toml, encoding="utf-8")
(T / "RULES.md").write_text("# rules\n", encoding="utf-8")
os.environ.update(STACKSHOT_CONFIG=str(T / "stackshot.toml"), STACKSHOT_AUTH="off", STACKSHOT_FLEET_DIR=str(T / "fleet"), HOME=str(T / "home")); os.environ.pop("STACKSHOT_URL", None)

from starlette.testclient import TestClient
from stackshot.core import config as _cfg
from stackshot.web import server
from stackshot.web.auth import signin as _signin
from stackshot.web.routes import signins as route
from stackshot.web import app as _app
from stackshot.web import i18n as _i18n
from stackshot.service import jobs as svc

_signin._ui_client_id = lambda: "test-client"
_signin._auth_mode = lambda: "google"

# the registry's answer
WALLS = [{"machine": "box", "board": "team", "member": "ada", "sign_ins": ["gh", "keyfile"]},
         {"machine": "box", "board": "team", "member": None, "sign_ins": ["deploy"]},
         {"machine": "lab", "board": "team", "member": "ada", "sign_ins": ["gh"]}]
asked, broken = [], []
class _Conn:
    def __enter__(self): return self
    def __exit__(self, *a): return False
def _walls(conn, address):
    asked.append(address)
    if broken: raise RuntimeError("no database")
    return [dict(w) for w in WALLS] if address == ADA else []
svc._connect.settings = lambda: object()
svc._connect.connect = lambda s: _Conn()
svc._jobs.has_table = lambda conn: True
svc._jobs.walls = _walls

# the store command: it writes down its arguments and what it read, and exits with the number in `code`
OUT, CODE = T / "stored.json", T / "code"
SCRIPT = "import json,pathlib,sys; pathlib.Path(sys.argv[1]).write_text(json.dumps([sys.argv[3:], sys.stdin.buffer.read().decode()])); print(sys.argv[2]); sys.exit(int(pathlib.Path(sys.argv[2]).read_text()))"
CODE.write_text("0")
COMMAND = [sys.executable, "-c", SCRIPT, str(OUT), str(CODE)]
def stored():
    got = json.loads(OUT.read_text()) if OUT.exists() else None
    OUT.unlink(missing_ok=True)
    return got

client = TestClient(server.mcp.http_app(), base_url=BOARD, raise_server_exceptions=False, follow_redirects=False)
with client:
    cookie = {"cookie": "stackshot_ui=" + _signin._ui_sign(json.dumps({"email": ADA, "exp": time.time() + 3600}))}
    def show(**headers):
        return client.get("/signins", headers={**PAGE, **cookie, **headers})
    def save(value, name="gh", machine="box", board="team", member="ada", headers=None, content=None, signed=True):
        body = content if content is not None else urlencode({"machine": machine, "board": board, "member": member, "name": name, "value": value}).encode()
        h = {"content-type": "application/x-www-form-urlencoded", "origin": BOARD, **(cookie if signed else {}), **(headers or {})}
        return client.post("/signins", content=body, headers={k: v for k, v in h.items() if v is not None})

    r, p = show(), save("x")
    check("with no store command in the config there is no page", r.status_code == 404 and p.status_code == 404 and stored() is None, (r.status_code, p.status_code))
    _cfg.CFG["job_walls"] = {"store": {"box": COMMAND}}

    r = client.get("/signins", headers=PAGE)
    check("a signed-out browser is sent to the sign-in", r.status_code == 302 and r.headers["location"] == "/ui/login?next=%2Fsignins", (r.status_code, r.headers.get("location")))
    p = save("s3cret-signed-out", signed=False)
    check("a signed-out save is refused and nothing runs", p.status_code == 403 and stored() is None, p.status_code)

    r = show()
    forms = re.findall(r'name="machine" value="([^"]*)"><input type="hidden" name="board" value="([^"]*)"><input type="hidden" name="member" value="([^"]*)"><input type="hidden" name="name" value="([^"]*)"', r.text)
    check("the page has one form per name of each wall with a store", r.status_code == 200 and forms == [("box", "team", "ada", "gh"), ("box", "team", "ada", "keyfile"), ("box", "team", "", "deploy")], (r.status_code, forms))
    check("a machine with no store command says so and has no form", "Saving is not set up for this machine yet." in r.text and "on lab" in r.text, r.text[-900:])
    check("the page is not cached", r.headers.get("cache-control") == "no-store", r.headers.get("cache-control"))
    check("the registry is asked for the signed-in address", asked[-1] == ADA, asked[-1:])

    SECRET = "s3cret-one-line & = + %"
    log, out = io.StringIO(), io.StringIO()
    with contextlib.redirect_stderr(log), contextlib.redirect_stdout(out):
        p = save(SECRET + "\r\n")
    got = stored()
    check("a save runs the machine's command with the wall and the name", p.status_code == 303 and p.headers["location"] == "signins?saved=1" and got is not None and got[0] == ["--board", "team", "--member", "ada", "gh"], (p.status_code, got))
    check("the value reaches the command's stdin as typed, a one-line one with no line end", got is not None and got[1] == SECRET, got)
    check("the value is in no answer and no output of the server", SECRET not in p.text + log.getvalue() + out.getvalue(), log.getvalue())
    held = [str(f) for f in T.rglob("*") if f.is_file() and b"s3cret-one-line" in f.read_bytes()]
    check("the value is in no file the server writes", not held, held)
    r = client.get("/signins?saved=1", headers={**PAGE, **cookie})
    check("after a save the page says it is saved and shows no value", "Saved." in r.text and "s3cret" not in r.text, r.status_code)

    save("first\r\nsecond", name="keyfile")
    got = stored()
    check("a value of several lines reaches the command with LF line ends and one at the end", got is not None and got[1] == "first\nsecond\n", got)
    save("ops-value", name="deploy", member="")
    got = stored()
    check("an operations wall's command names no member", got is not None and got[0] == ["--board", "team", "deploy"], got)

    for what, args in (("a name no job of the wall names", {"name": "other"}), ("a name of another wall", {"name": "deploy"}), ("another board", {"board": "crew"}),
                       ("another member", {"member": "bo"}), ("a machine the jobs are not on", {"machine": "spare"})):
        p = save("s3cret-refused", **args)
        check(f"{what} is refused and nothing runs", p.status_code == 403 and stored() is None and "s3cret" not in p.text, p.status_code)
    p = save("s3cret-lab", machine="lab")
    check("a machine with no store command takes no value", p.status_code == 503 and stored() is None, p.status_code)
    for what, value in (("an empty value", ""), ("a value of spaces", "   "), ("a value over the limit", "v" * (svc.VALUE_MAX + 1))):
        p = save(value)
        check(f"{what} is refused and nothing runs", p.status_code == 400 and stored() is None, p.status_code)
    p = save("", content=b"value=" + b"v" * route.BODY_MAX)
    check("a body longer than a form can be is refused", p.status_code == 413 and stored() is None, p.status_code)
    for what, headers, status in (("another site's Origin", {"origin": "https://other.example.invalid"}, 403), ("no Origin and no Referer", {"origin": None}, 403), ("a body that is no form", {"content-type": "text/plain"}, 415)):
        p = save("s3cret-forged", headers=headers)
        check(f"a save with {what} is refused and nothing runs", p.status_code == status and stored() is None, p.status_code)

    drawn, real = [], (route._draw, _app._uiprefs.lang_of, _i18n.norm)
    route._draw = lambda *a: (drawn.append(_i18n.current()), real[0](*a))[1]
    _app._uiprefs.lang_of, _i18n.norm = (lambda email: "xx" if email == ADA else "en"), (lambda lang: lang)
    try:
        show(), save("")
    finally:
        route._draw, _app._uiprefs.lang_of, _i18n.norm = real
    check("the page and a refused save are drawn in the person's language", drawn == ["xx", "xx"], drawn)

    CODE.write_text("1")
    log = io.StringIO()
    with contextlib.redirect_stderr(log):
        p = save("s3cret-failing")
    stored()
    check("a command that fails is said so, without the value", p.status_code == 503 and "did not take the value" in p.text and "s3cret" not in p.text + log.getvalue() and "failed (1)" in log.getvalue(), (p.status_code, log.getvalue()))
    _cfg.CFG["job_walls"] = {"store": {"box": [str(T / "no-such-command")]}}
    with contextlib.redirect_stderr(io.StringIO()):
        p = save("s3cret-missing")
    check("a command that is not there is said so", p.status_code == 503 and "s3cret" not in p.text, p.status_code)
    _cfg.CFG["job_walls"] = {"store": {"box": COMMAND}}
    CODE.write_text("0")

    broken.append(True)
    with contextlib.redirect_stderr(io.StringIO()):
        r, p = show(), save("s3cret-no-database")
    check("a record that cannot be read is said so and nothing runs", r.status_code == 200 and "cannot be read" in r.text and p.status_code == 503 and stored() is None, (r.status_code, p.status_code))
    broken.clear()

    _cfg.CFG["auth"]["ui_open"] = True
    r, p = show(), save("s3cret-open")
    check("on a board with no sign-in of its own there is no page", r.status_code == 404 and p.status_code == 404 and stored() is None, (r.status_code, p.status_code))

print(("ok" if not fails else "FAILED") + f": sign-in page scenario, {len(ran)} checks" + (f", {len(fails)} failed" if fails else ""), flush=True)
sys.exit(1 if fails else 0)
