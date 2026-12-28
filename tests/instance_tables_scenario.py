"""Scenario test: `[sessions_proxy]`, `[sala_app]` and the other settings of the server (config.INSTANCE_TABLES, INSTANCE_KEYS) are written once, in the instance config (the main board's ~/.config/stackshot/stackshot.toml), and hold on every board of the
instance (stackshot/core/config.py read, signature; members.is_instance_admin_email; web/routes/sessions_proxy.py; stackshot/tools/board_check.py --live's app probes). A main config and
boards rendered by board-create's own renderer (cli.board_files) in a scratch HOME, invented people; every board is read in a process of its own. The one server is on 127.0.0.1.

  1  holds        a new board, whose file has neither table, reads both from the main config: it takes the app's answers from every configured origin and its relay lets the instance owner through
  2  closed       the admin of another board is 403 on the relay and is not an owner; a shared board's member who is no admin is 403 too, and her app answer is refused as before
  3  copies       the tables in a board's own file are not read, one note says so; a main config without a table gives the board none
  4  apart        a config that is not one of the instance's (no front door, or another members file) keeps its own tables and its own owner rule
  5  reload       an edit of the main config alone changes a board's signature() and reload() takes it; a main config that cannot be read is refused and the running config kept
  6  check        board check --live: a clean board has no finding; a board the instance owner does not run is a note and no finding; a board that refuses its own admin's app answers is named
                  per origin; a running board that answers 404 is named
  7  served       the same check against a board process on the loopback: a signed-out request is refused, so no finding; a board whose gate lets a stranger through is named
  8  shared       the other settings of the server: board-create writes none of them, a new board reads the instance config's (board check too), a board's own copy is not read and a note
                names it (board check too), its other keys of [ui] and [router] stay its own, and a config outside the instance takes none
  9  defaults   a key of INSTANCE_DEFAULTS: a new board takes the instance config's, a board that writes it (an empty value included) keeps its own, [fleet] retired_letters is never taken

    tests/run-suite instance_tables        -> exit 0 / 1"""
import json, os, pathlib, re, socket, subprocess, sys, time, tomllib, types, urllib.request

SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
sys.path.insert(0, SCR); sys.path.insert(0, STACK)


def serve(port, how):
    """The board process of part 7 (STACKSHOT_CONFIG set by the caller). `open` breaks its owner gate, so that it does answer a stranger, with a stand-in for what is behind the gate."""
    import uvicorn
    from starlette.responses import PlainTextResponse
    from stackshot.web import sala_relay, server
    from stackshot.web.auth import signin
    from stackshot.web.routes import sessions_proxy as sp
    signin._ui_client_id = lambda: "test-client"
    import _env
    _env.sign_in("google")
    if how == "open":
        async def anyone(request, script=False, say=True):
            return "stranger@example.invalid", None

        async def answer(*a, **k):
            return PlainTextResponse("here you are")
        sp.proven_address, sp.is_owner, sp._pass_on, sala_relay.relay = anyone, lambda who: True, answer, answer
    uvicorn.run(server.mcp.http_app(), host="127.0.0.1", port=port, log_level="warning", access_log=False)


if sys.argv[1:2] == ["--serve"]:
    serve(int(sys.argv[2]), sys.argv[3])
    sys.exit(0)

import _scratch, _instance

tmp = _scratch.mkdtemp(prefix="instance-tables-"); T = pathlib.Path(tmp)
HOME = T / "home"; (HOME / ".config/stackshot").mkdir(parents=True)
os.environ["HOME"] = str(HOME)
for k in ("STACKSHOT_CONFIG", "BOARD_MCP_CONFIG", "STACKSHOT_FLEET_DIR", "STACKSHOT_URL", "STACKSHOT_AUTH", "BOARD_MCP_AUTH"):
    os.environ.pop(k, None)

ADA, BEA, CAS = "ada@example.invalid", "bea@example.invalid", "cas@example.invalid"
ORIGINS = ["https://app.example.invalid", "https://app2.example.invalid:8443"]
MAIN = HOME / ".config/stackshot/stackshot.toml"
MEMBERS = T / "members.json"
MEMBERS.write_text(json.dumps({"ada": {"boards": ["main", "den"], "emails": [ADA]}, "cas": {"boards": ["main"], "emails": [CAS]},
                               "bea": {"boards": ["lab", "den"], "emails": [BEA]}}), encoding="utf-8")
SESSIONS = '\n[sessions_proxy]\nurl = "https://192.0.2.10:8445"\nhost = "sessions.example.test"\n'
SALA = f'\n[sala_app]\norigins = {json.dumps(ORIGINS)}\n'
BEHIND = f'\n[behind_frontdoor]\nmembers_file = "{MEMBERS}"\nboard_name = "main"\n'
BASE = _instance.apply(_instance.base_toml())
MAIN.write_text(BASE + BEHIND + SESSIONS + SALA, encoding="utf-8")

from stackshot import cli
from stackshot.core import board_create as bc

fails, ran = [], []


def check(name, cond, got=None):
    ran.append(name)
    if not cond:
        fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:900]}" if got is not None else ""), flush=True)


def board(name, port, extra=""):
    """A board as board-create writes it, from the main config."""
    home = T / "boards" / name
    home.mkdir(parents=True, exist_ok=True)
    plan = types.SimpleNamespace(name=name, home=home, admin="ada", address="postgresql://example.invalid/x")
    req = bc.Request(name, (ADA,), port)
    text, _ = cli.board_files(plan, req, tomllib.loads(MAIN.read_text()), str(MEMBERS))
    path = home / "stackshot.toml"
    path.write_text(text + extra, encoding="utf-8")
    return path


# run in a process of its own with STACKSHOT_CONFIG set: what the board reads, and the status the relay's gate gives each signed-in address (None = let through)
READ = """
import asyncio, json, sys
from starlette.requests import Request
from stackshot.core import config, members
from stackshot.web.routes import sessions_proxy as sp
from stackshot.web import app_origin, sala_owner

async def main():
    out = {"sessions": config.CFG.get("sessions_proxy"), "sala": config.CFG.get("sala_app"), "ignored": list(config.CFG.ignored),
           "notes": [n for n in config.notes(config.CFG) if "not read: the instance config" in n], "gate": {}, "answers": {}}
    for who in sys.argv[1:]:
        sp._signin._ui_signed_address = lambda request, who=who: who
        async def vouched(cookie, who=who):
            return sala_owner.Verdict("ok", who)
        sala_owner.verify = vouched
        scope = {"type": "http", "method": "GET", "path": "/sessions/", "query_string": b"", "scheme": "https", "headers": []}
        early = (await sp._gate(Request(scope)))[2]
        out["gate"][who] = None if early is None else early.status_code
        post = {**scope, "method": "POST", "path": "/answer", "headers": [(b"host", b"board.invalid"), (b"origin", b"ORIGIN"), (b"cookie", (sala_owner.COOKIE + "=x").encode())]}
        got = []
        for origin in ORIGINS:
            post["headers"][1] = (b"origin", origin.encode())
            got.append(await app_origin.from_own_page(Request(post)))
        out["answers"][who] = got
    print(json.dumps(out))

ORIGINS = json.loads(%r)
asyncio.run(main())
""" % json.dumps(ORIGINS)


def python(config, code, *args):
    env = {**os.environ, "STACKSHOT_CONFIG": str(config), "PYTHONPATH": STACK}
    r = subprocess.run([sys.executable, "-c", code, *args], capture_output=True, text=True, env=env, cwd=STACK, timeout=120)
    try:
        return json.loads(r.stdout.strip().splitlines()[-1])
    except (ValueError, IndexError):
        raise SystemExit(f"the probe of {config} failed:\n{r.stderr[-3000:]}") from None


den, lab = board("den", 8061), board("lab", 8071)
check("1 board-create writes neither table", not ({"sessions_proxy", "sala_app"} & tomllib.loads(den.read_text()).keys()), tomllib.loads(den.read_text()).keys())
got = python(den, READ, ADA, BEA, CAS)
check("1 a new board reads both tables from the main config", got["sessions"] and got["sala"] == {"origins": ORIGINS} and not got["notes"], got)
check("1 it takes the owner's app answers from every configured origin", got["answers"][ADA] == [True, True], got["answers"])
check("1 the instance owner passes its relay", got["gate"][ADA] is None, got["gate"])
check("2 a shared board's member is 403 on the relay, and her app answer is refused as before", got["gate"][BEA] == 403 and got["answers"][BEA] == [False, False], got)
got = python(lab, READ, ADA, BEA, CAS)
check("2 the admin of another board alone is 403 on the relay", got["gate"][BEA] == 403, got["gate"])
check("2 she still answers her own board from the app", got["answers"][BEA] == [True, True], got["answers"])
check("2 a member of the main board who is no admin there is 403 on every board", got["gate"][CAS] == 403 and python(den, READ, CAS)["gate"][CAS] == 403, got["gate"])
check("2 the main board: its admin passes, another member does not", (main_gate := python(MAIN, READ, ADA, CAS, BEA)["gate"]) == {ADA: None, CAS: 403, BEA: 403}, main_gate)

copies = board("den", 8061, '\n[sessions_proxy]\nurl = "https://192.0.2.99:1"\nhost = "other.example.test"\n\n[sala_app]\norigins = ["https://evil.example.invalid"]\n')
got = python(copies, READ, BEA)
check("3 a board's own copies are not read", got["sessions"]["host"] == "sessions.example.test" and got["sala"] == {"origins": ORIGINS} and got["ignored"] == ["sessions_proxy", "sala_app"], got)
check("3 one note says so", len(got["notes"]) == 1 and "[sessions_proxy] and [sala_app]" in got["notes"][0], got["notes"])
MAIN.write_text(BASE + BEHIND + SALA, encoding="utf-8")
got = python(copies, READ, ADA)
check("3 a table the main config lacks is not taken from the board's file", got["sessions"] is None and got["gate"][ADA] == 404, got)
MAIN.write_text(BASE + BEHIND + SESSIONS + SALA, encoding="utf-8")

(T / "other-members.json").write_text(json.dumps({"bea": {"boards": ["far"], "emails": [BEA]}}), encoding="utf-8")
own = T / "far.toml"
own.write_text(BASE + f'\n[behind_frontdoor]\nmembers_file = "{T}/other-members.json"\nboard_name = "far"\n' + SESSIONS, encoding="utf-8")
got = python(own, READ, BEA, ADA)
check("4 another front door's board keeps its own table and owner", got["sala"] is None and got["gate"] == {BEA: None, ADA: 403} and not got["notes"], got)
alone = T / "alone.toml"
alone.write_text(BASE, encoding="utf-8")
got = python(alone, READ)
check("4 a config with no front door takes nothing from the main config", got["sessions"] is None and got["sala"] is None, got)

RELOAD = """
import json, os, pathlib, sys
from stackshot.core import config
main = pathlib.Path(os.environ["HOME"]) / ".config/stackshot/stackshot.toml"
text = main.read_text()
before = config.signature()
main.write_text(text.replace("sessions.example.test", "changed.example.test"))
out = {"changed": config.signature() != before, "reload": config.reload(), "host": config.CFG["sessions_proxy"]["host"]}
main.write_text("[broken\\n")
out["broken"], out["kept"] = config.reload(), config.CFG["sessions_proxy"]["host"]
main.write_text(text)
print(json.dumps(out))
"""
got = python(den, RELOAD)
check("5 an edit of the main config alone reaches a board at its reload", got["changed"] and got["host"] == "changed.example.test" and "sessions_proxy.host" in got["reload"], got)
check("5 a main config that cannot be read is refused and the running config kept", got["broken"] is None and got["kept"] == "changed.example.test", got)

CHECK = """
import json, sys, tomllib, pathlib
from stackshot.tools import board_check as bk
main_path, board_path, status = pathlib.Path(sys.argv[1]), pathlib.Path(sys.argv[2]), sys.argv[3]
asked = []
def ask(port, method, path):
    asked.append([port, method, path]); return int(status)
found, skips = bk.app_problems(board_path, tomllib.loads(main_path.read_text()), main_path, **({} if status == "real" else {"ask": ask}))
print(json.dumps({"found": found, "skips": skips, "asked": asked}))
"""
den = board("den", 8061)
got = python(MAIN, CHECK, str(MAIN), str(den), "401")
check("6 a board made from the main config passes the app probes", got["found"] == [] and got["skips"] == [], got)
check("6 the running board is asked at its own port, with no sign-in", got["asked"] == [[8061, "GET", "/sessions/"], [8061, "POST", "/api/call-record"]], got["asked"])
got = python(MAIN, CHECK, str(MAIN), str(lab), "401")
check("6 a board the instance owner does not run is a note, not a finding", got["found"] == [] and len(got["skips"]) == 1 and got["skips"][0].startswith("NOTE: "), got)
NOTED = """
import argparse, sys
from stackshot import cli
from stackshot.tools import board_check as bk
bk.check = lambda *a, **k: ([], [bk.NOTE + ": app answers: an expected state"])
rc = cli.cmd_board_check(argparse.Namespace(board=sys.argv[1], live=True, unit_dir="/nonexistent", main_config=None))
print('{"rc": %d}' % rc)
"""
run = subprocess.run([sys.executable, "-c", NOTED, str(lab)], capture_output=True, text=True, env={**os.environ, "STACKSHOT_CONFIG": str(MAIN), "PYTHONPATH": STACK}, cwd=STACK, timeout=120)
check("6 a note is printed and counts as no probe left out", run.returncode == 0 and "NOTE: app answers" in run.stdout and "board check lab: complete\n" in run.stdout and '{"rc": 0}' in run.stdout, run.stdout + run.stderr)
got = python(MAIN, CHECK, str(MAIN), str(own), "401")
got["found"] = [f for f in got["found"] if f[0] == "app answers"]      # that board is outside the instance, so its relay line is named too
check("6 a board that refuses its own admin's app answers is named for each origin", [w for w, _, _ in got["found"]] == ["app answers"] * 2 and all(o in got["found"][i][1] for i, o in enumerate(ORIGINS)), got)
got = python(MAIN, CHECK, str(MAIN), str(den), "404")
check("6 a running board that does not serve the tables is named", [w for w, _, _ in got["found"]] == ["/sessions/", "/api/call-record"], got)
got = python(MAIN, CHECK, str(MAIN), str(den), "200")
check("6 a running board that answers with no sign-in is named", len(got["found"]) == 2 and "no sign-in" in got["found"][0][1], got)


def served(how):
    """The check's app probes, with its own request, against a board process of `how`."""
    with socket.socket() as sk:
        sk.bind(("127.0.0.1", 0)); port = sk.getsockname()[1]
    config = board("den", port)
    with open(T / f"board-{how}.err", "wb") as err:
        proc = subprocess.Popen([sys.executable, os.path.abspath(__file__), "--serve", str(port), how], env={**os.environ, "STACKSHOT_CONFIG": str(config), "PYTHONPATH": STACK, "STACKSHOT_GOOGLE_CLIENT_ID": "test-client", "STACKSHOT_GOOGLE_CLIENT_SECRET": "test-only"},
                                stdout=err, stderr=err, cwd=tmp)
        try:
            end = time.time() + 90
            while True:
                try:
                    with urllib.request.urlopen(f"http://127.0.0.1:{port}/healthz", timeout=2):
                        break
                except OSError:
                    if proc.poll() is not None or time.time() > end:
                        raise SystemExit(f"the {how} board did not start:\n{(T / f'board-{how}.err').read_text(errors='replace')[-3000:]}") from None
                    time.sleep(0.3)
            return python(MAIN, CHECK, str(MAIN), str(config), "real")
        finally:
            proc.terminate()
            try:
                proc.wait(15)
            except subprocess.TimeoutExpired:
                proc.kill(); proc.wait()


def with_key(text, section, key, value):
    """`text` with `key = value` in [section]: the line replaced, or added under the header, or with a new table at the end."""
    head = re.search(rf"(?m)^\[{section}\][ \t]*(?:#.*)?$", text)
    if not head:
        return f"{text}\n[{section}]\n{key} = {value}\n"
    rest = text[head.end():]
    cut = re.search(r"(?m)^\[", rest)
    body, after = (rest[:cut.start()], rest[cut.start():]) if cut else (rest, "")
    body, n = re.subn(rf"(?m)^{key}[ \t]*=.*$", lambda _: f"{key} = {value}", body)
    return text[:head.end()] + (body if n else f"\n{key} = {value}{body}") + after


SHARED = {("agents_box", "ssh"): "box-a", ("hosts", "lookup"): "name-the-host", ("registry_database", "host"): "db.example.invalid",
          ("said", "transcripts"): ["~/transcripts-of-the-box"], ("said", "injected_marker"): "[from the fleet]", ("consent", "enforce_from"): "2030-01-01",
          ("ui", "locale_dir"): str(T / "locales"), ("router", "command"): ["claude", "--instance"]}
text = BASE + BEHIND + SESSIONS + SALA
for (section, key), value in SHARED.items():
    text = with_key(text, section, key, json.dumps(value))
MAIN.write_text(text, encoding="utf-8")
PICK = """
import json, sys
from stackshot.core import config
print(json.dumps({f"{t}.{k}": config.CFG.get(t, {}).get(k) for t, k in json.loads(sys.argv[1])}))
"""
asked = json.dumps([*SHARED, ("ui", "title")])
want = {f"{t}.{k}": v for (t, k), v in SHARED.items()}
den = board("den", 8061)
written = tomllib.loads(den.read_text())
check("8 board-create writes no setting of the server", not [(t, k) for t, k in SHARED if k in written.get(t, {})], written)
got = python(den, READ)
check("8 a board board-create wrote has nothing to be told", got["ignored"] == [] and not got["notes"], got)
got = python(den, PICK, asked)
check("8 a new board reads each from the instance config", {k: got[k] for k in want} == want, got)
NOW = """
import json, pathlib, sys
from stackshot.tools import board_check as bk
found, skips = bk.check(pathlib.Path(sys.argv[1]), False, pathlib.Path("/nonexistent"), "den", pathlib.Path(sys.argv[2]))
print(json.dumps({"found": [f for f in found if "agents_box" in f or "[router] command" in f], "notes": [s for s in skips if "not read: the instance config" in s]}))
"""
got = python(MAIN, NOW, str(den), str(MAIN))
check("8 board check reads the board as its server does", got == {"found": [], "notes": []}, got)
own_values = with_key(with_key(with_key(den.read_text(), "said", "transcripts", '["~/its-own"]'), "router", "command", '["claude", "--den"]'), "ui", "title", '"Den"')
den.write_text(own_values, encoding="utf-8")
got = python(den, PICK, asked)
check("8 a board's own copy is not read", {k: got[k] for k in want} == want, got)
check("8 its own settings of the same table stay", got["ui.title"] == "Den", got)
got = python(den, READ)
check("8 one note names each copy", len(got["notes"]) == 1 and got["notes"][0].startswith("[said] and [router] command in this board's file are not read"), got["notes"])
got = python(MAIN, NOW, str(den), str(MAIN))
check("8 board check says so, in a note", got["found"] == [] and len(got["notes"]) == 1 and got["notes"][0].startswith("NOTE: [said] and [router] command"), got)
got = python(alone, PICK, asked)
check("8 a config outside the instance takes none", not [k for k in want if got[k] == want[k]], got)
MAIN.write_text(BASE + BEHIND + SESSIONS + SALA, encoding="utf-8")

# part 9: keys a board may set for itself and otherwise takes from the instance config (config.INSTANCE_DEFAULTS)
DEFAULTED = {"released.repos": {"acme/tool": {"checkout": "/srv/tool"}}, "keywords.dates.hour_suffix": ["oclock"], "keywords.dates.weekday_suffix": ["day"],
             "client.mockup_hosts": ["mockup.example.invalid"], "ui.drive_scheme": "drive-open", "front.turn_senders": ["nightly"], "front.request_item_senders": ["ada-front"], "front.to_background_senders": ["ada-front"]}
EMPTY = {k: type(v)() for k, v in DEFAULTED.items()}


def with_dotted(text, values):
    for dotted, value in values.items():
        section, _, key = dotted.rpartition(".")
        inline = "{" + ", ".join(f"{json.dumps(k)} = {{checkout = {json.dumps(v['checkout'])}}}" for k, v in value.items()) + "}" if isinstance(value, dict) else json.dumps(value)
        text = with_key(text, section, key, inline)
    return text


READ_KEYS = """
import functools, json, sys
from stackshot.core import config
print(json.dumps({d: functools.reduce(lambda t, k: (t or {}).get(k), d.split("."), config.CFG) for d in json.loads(sys.argv[1])}))
"""
asked = json.dumps([*DEFAULTED, "fleet.retired_letters"])
MAIN.write_text(with_dotted(BASE + BEHIND + SESSIONS + SALA, {**DEFAULTED, "fleet.retired_letters": ["q"]}), encoding="utf-8")
den = board("den", 8061)
got = python(den, READ_KEYS, asked)
check("9 a board board-create wrote takes each from the instance config", {k: got[k] for k in DEFAULTED} == DEFAULTED, got)
check("9 retired box letters stay each board's own", got["fleet.retired_letters"] != ["q"], got)
check("9 nothing is said of an unread copy", python(den, READ)["ignored"] == [], None)
OWN = {**{k: ["own"] for k in DEFAULTED}, "released.repos": {"acme/own": {"checkout": "/srv/own"}}}
for label, values in (("its own value", OWN), ("an empty one", EMPTY)):
    den = board("den", 8061)
    den.write_text(with_dotted(den.read_text(), values), encoding="utf-8")
    got = python(den, READ_KEYS, asked)
    check(f"9 a board keeps {label}", {k: got[k] for k in DEFAULTED} == values, got)
got = python(alone, READ_KEYS, asked)
check("9 a config outside the instance takes none of them", not [k for k, v in DEFAULTED.items() if got[k] == v], got)
MAIN.write_text(BASE + BEHIND + SESSIONS + SALA, encoding="utf-8")

got = served("closed")
check("7 a served board that refuses the signed-out requests has no finding", got["found"] == [] and got["skips"] == [], got)
got = served("open")
check("7 a served board that answers a stranger is named for both paths", [w for w, _, _ in got["found"]] == ["/sessions/", "/api/call-record"] and all("answers 200" in f[1] for f in got["found"]), got)

print(f"{len(ran) - len(fails)}/{len(ran)} checks passed")
sys.exit(1 if fails else 0)
