"""Scenario test for the per-person shell (web/routes/user_shell.py, core/user_vm_config.py): made-up members, a temp folder, two fake machines and a fake owner's sessions manager on 127.0.0.1,
each with its own certificate and key. No real machine, network or account.

Covers:
  * the `[user_vms]` table: a usable record, and every record that is not (incomplete, the board's own address, the owner's url, host or key, a value two records share);
  * the hand-over: `GET /shell` on the board only for a signed-in member with a record, a one-time ticket posted to that person's own address by the board's own page;
  * refused, with nothing sent to any machine: signed out, another person (either way round), the instance's owner, a member with no machine, a read-only cookie, a forged, edited, replayed or
    expired ticket or session, a board cookie used as a shell session and the reverse, forged identity, key and name in headers, query or path, another origin's write or socket;
  * a shell address serves no board route; the owner's `/sessions/` is as before and no shell request reaches its listener;
  * the machine is reached only with its own certificate and key; an open socket is closed when the record or the account goes, and signing out ends the sessions;
  * with no table, or a board that asks for no sign-in, there is no shell.

    tests/run-suite user_shell        → exit 0 / 1"""
import asyncio, datetime, http.server, json, logging, os, pathlib, re, ssl, sys, threading, time

SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _scratch, _instance
sys.path.insert(0, STACK)
tmp = _scratch.mkdtemp(prefix="user-shell-"); T = pathlib.Path(tmp)
BOARD = "https://board.example.invalid"
ADA, BEA, CAL, DEE, EVE = (f"{n}@example.invalid" for n in ("ada", "bea", "cal", "dee", "eve"))
toml = _instance.apply(_instance.base_toml())
toml = toml.replace('session_links = "~/.local/state/salamander/fleet"', 'session_links = ""', 1); assert 'session_links = ""' in toml
for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"),
                 ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"), ("project_touch", f"{tmp}/touch"), ("rules", f"{tmp}/RULES.md"), ("timezone", "Asia/Dubai")):
    toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
toml = _instance.set_emails(_instance.set_person(toml, "ada"), [ADA])
for pat, rep in ((r'(?m)^board_url = "[^"]*"', f'board_url = "{BOARD}"'), (r'(?m)^base_url = "[^"]*"', f'base_url = "{BOARD}"'), (r'(?m)^ui_open = true', 'ui_open = false')):
    toml, n = re.subn(pat, rep, toml); assert n == 1, pat
for name, mail in (("bea", BEA), ("cal", CAL), ("dee", DEE)):
    toml += f'\n[[members]]\nname = "{name}"\nemails = ["{mail}"]\n'
(T / "stackshot.toml").write_text(toml, encoding="utf-8")
(T / "RULES.md").write_text("# rules\n\n" + "- a rule the connector serves, long enough to count as a rulebook.\n" * 20, encoding="utf-8")
os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off", STACKSHOT_FLEET_DIR=f"{tmp}/fleet"); os.environ.pop("STACKSHOT_URL", None)
for d in ("store/a", "fleet/a", "state/anchors", "state/audit", "state/site", "brain/projects", "secrets", "touch"): (T / d).mkdir(parents=True)
(T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "boxmark-a", "claude": "1.0.0"})); (T / "fleet/a/sessions.json").write_text("{}")
(T / "store/projects.json").write_text(json.dumps({"pages": {}})); (T / "store/anchors.json").write_text("{}"); (T / "store/next-id").write_text("40")
(T / "state/site/versions.json").write_text(json.dumps({"packages": []}))
logging.disable(logging.INFO)
fails, ran = [], []


def check(name, cond, got=None):
    ran.append(name)
    if not cond:
        fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:700]}" if got is not None else ""), flush=True)


# ---------------------------------------------------------------- the fake listeners: each with its own self-signed certificate
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import NameOID


def certificate(name):
    k = ec.generate_private_key(ec.SECP256R1())
    nm = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, name)])
    now = datetime.datetime.now(datetime.timezone.utc)
    cert = (x509.CertificateBuilder().subject_name(nm).issuer_name(nm).public_key(k.public_key()).serial_number(x509.random_serial_number())
            .not_valid_before(now - datetime.timedelta(hours=1)).not_valid_after(now + datetime.timedelta(hours=2))
            .add_extension(x509.BasicConstraints(ca=True, path_length=None), critical=True)
            .add_extension(x509.SubjectAlternativeName([x509.DNSName(name)]), critical=False).sign(k, hashes.SHA256()))
    (T / f"{name}.crt").write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    (T / f"{name}.pem").write_bytes(k.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()) + cert.public_bytes(serialization.Encoding.PEM))


def server_context(name):
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER); ctx.load_cert_chain(str(T / f"{name}.pem"))
    return ctx


seen = []          # one dict per request any listener got
ws_seen = []


def listener(name):
    class Handler(http.server.BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, *a):
            pass

        def _go(self):
            n = int(self.headers.get("content-length") or 0)
            body = self.rfile.read(n) if n else b""
            seen.append({"machine": name, "method": self.command, "path": self.path, "headers": {k.lower(): v for k, v in self.headers.items()}, "body": body})
            out = json.dumps({"machine": name}).encode()
            self.send_response(200)
            for k, v in (("Content-Type", "application/json"), ("Content-Length", str(len(out))), ("Set-Cookie", "up=1; Domain=example.test"), ("Clear-Site-Data", '"cookies"'),
                         ("Access-Control-Allow-Origin", "*"), ("X-Frame-Options", "ALLOWALL")):
                self.send_header(k, v)
            self.end_headers(); self.wfile.write(out)
        do_GET = do_POST = do_PUT = do_DELETE = _go

    httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler); httpd.daemon_threads = True
    httpd.socket = server_context(name).wrap_socket(httpd.socket, server_side=True)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    return httpd


import websockets.asyncio.server as _wss
import websockets.exceptions


def socket_listener(name):
    ready, state = threading.Event(), {}

    async def handle(conn):
        ws_seen.append({"machine": name, "path": conn.request.path, "headers": {k.lower(): v for k, v in conn.request.headers.items()}})
        try:
            async for m in conn:
                await conn.send(f"{name}:{m}")
        except websockets.exceptions.ConnectionClosedError:
            pass

    async def main():
        srv = await _wss.serve(handle, "127.0.0.1", 0, ssl=server_context(name), subprotocols=["tty"], compression=None)
        state["port"] = srv.sockets[0].getsockname()[1]
        ready.set()
        await srv.serve_forever()
    threading.Thread(target=lambda: asyncio.run(main()), daemon=True).start()
    assert ready.wait(15)
    return state["port"]


NAMES = ("bea-vm", "cal-vm", "owner-box")
KEYS = {"bea-vm": "kb-" + "b" * 29, "cal-vm": "kc-" + "c" * 29, "owner-box": "ko-" + "o" * 29}
for name in NAMES:
    certificate(name)
    (T / f"{name}.key").write_text(KEYS[name] + "\n"); os.chmod(T / f"{name}.key", 0o600)
os.environ["SSL_CERT_FILE"] = str(T / "owner-box.crt")      # what the owner's proxy trusts; the shell must not use it
HTTPDS = {name: listener(name) for name in NAMES}
PORTS = {name: h.server_address[1] for name, h in HTTPDS.items()}
WS_PORTS = {name: socket_listener(name) for name in NAMES}

from stackshot.core import config as _cfg, invites as _invites, user_vm_config as _conf
from stackshot.web import server
from stackshot.web.auth import signin as _signin
from stackshot.web.routes import user_shell as _shell

_signin._ui_client_id = lambda: "test-client"
_signin._auth_mode = lambda: "google"
_shell.RECHECK_SECONDS = 0.2
from starlette.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

BEA_AT, CAL_AT = "https://bea-shell.example.test", "https://cal-shell.example.test"


def record(name, origin, port=None, **over):
    return {"origin": origin, "url": f"https://127.0.0.1:{port or PORTS[name]}", "host": name, "cert_file": str(T / f"{name}.crt"), "key_file": str(T / f"{name}.key"), **over}


def records(ports=PORTS):
    return {BEA: record("bea-vm", BEA_AT, ports["bea-vm"]), CAL: record("cal-vm", CAL_AT, ports["cal-vm"])}


OWNER_TABLE = {"url": f"https://127.0.0.1:{PORTS['owner-box']}", "host": "owner-box", "key_file": str(T / "owner-box.key")}
_cfg.CFG["sessions_proxy"] = dict(OWNER_TABLE)
_cfg.CFG["user_vms"] = records()

# ---------------------------------------------------------------- the table
table, problems = _conf.parse()
check("two usable records and no problem", sorted(table.vms) == [BEA, CAL] and not problems, (table, problems))
check("no table is empty and silent", _conf.parse({}) == (_conf.Table({}, frozenset()), []), _conf.parse({}))
base = {"auth": {"base_url": BOARD}, "instance": {"board_url": BOARD}, "sessions_proxy": OWNER_TABLE}
good = records()
for label, change in (("the board's own address", {"origin": BOARD}), ("plain http as origin", {"origin": "http://x.example.test"}), ("a path in the origin", {"origin": BEA_AT + "/x"}),
                      ("the owner's url", {"url": OWNER_TABLE["url"]}), ("the owner's certificate name", {"host": "owner-box"}), ("the owner's key file", {"key_file": OWNER_TABLE["key_file"]}),
                      ("an address as certificate name", {"host": "192.0.2.1"}), ("no certificate", {"cert_file": ""}), ("no key", {"key_file": ""}), ("plain http as url", {"url": "http://127.0.0.1:1"})):
    t, probs = _conf.parse({**base, "user_vms": {BEA: {**good[BEA], **change}}})
    check(f"a record with {label} is not used, and says so", not t.vms and probs, (t, probs))
for label, origin, claimed in (("the board's host at another port", BOARD + ":8443", set()), ("a sub-domain of the board's host", "https://vm.board.example.invalid", {"vm.board.example.invalid"}),
                               ("a sub-domain at a port", "https://a.b.board.example.invalid:8443", {"a.b.board.example.invalid:8443"})):
    t, probs = _conf.parse({**base, "user_vms": {BEA: {**good[BEA], "origin": origin}}})
    check(f"an origin on {label} is not used, and says so", not t.vms and probs and t.origin_hosts == claimed, (t, probs))
t, probs = _conf.parse({**base, "user_vms": {BEA: {**good[BEA], "origin": "https://notboard.example.invalid"}}})
check("a name that only ends like the board's host is another host", sorted(t.vms) == [BEA] and not probs, (t, probs))
for field in ("origin", "url", "host", "cert_file", "key_file"):
    t, probs = _conf.parse({**base, "user_vms": {BEA: good[BEA], CAL: {**good[CAL], field: good[BEA][field]}}})
    check(f"two records with one {field}: neither is used", not t.vms and probs, (t, probs))
t, probs = _conf.parse({**base, "user_vms": {BEA: good[BEA], BEA.upper(): good[CAL]}})
check("one address written twice in other case: neither is used", not t.vms and probs, (t, probs))
t, _ = _conf.parse({**base, "user_vms": {BEA: {**good[BEA], "cert_file": ""}, CAL: {**good[CAL], "origin": BOARD}}})
check("a broken record still claims its address, the board's own is never claimed", t.origin_hosts == {"bea-shell.example.test"}, t.origin_hosts)


def cookie(email, **more):
    return _signin._ui_sign(json.dumps({"email": email, "exp": time.time() + 3600, "iat": time.time(), **more}))


app = server.mcp.http_app()
with TestClient(app, base_url=BOARD, raise_server_exceptions=False) as c:
    def req(method, url, board=None, shell=None, **kw):
        """One request with exactly these cookies: (the answer, what the machines got)."""
        c.cookies.clear()
        h = dict(kw.pop("headers", {}))
        jar = [f"{_signin._UI_COOKIE}={board}"] if board else []
        jar += [f"{_shell.COOKIE}={shell}"] if shell else []
        if jar:
            h["cookie"] = "; ".join(jar)
        n = len(seen)
        r = c.request(method, url, headers=h, follow_redirects=False, **kw)
        return r, seen[n:]

    def handover(email):
        r, _ = req("GET", "/shell", board=cookie(email))
        m = re.search(r'action="([^"]+)".*?name="ticket" value="([^"]+)"', r.text)
        return (r, m.group(1), m.group(2)) if m else (r, "", "")

    def enter(at, ticket, origin=BOARD):
        return req("POST", at + "/shell/enter", headers={"origin": origin} if origin is not None else {}, data={"ticket": ticket})

    def open_shell(email, at):
        _, _, ticket = handover(email)
        r, _ = enter(at, ticket)
        m = re.search(rf"{_shell.COOKIE}=([^;]+)", r.headers.get("set-cookie", ""))
        return m.group(1) if m else ""

    # ------------------------------------------------------------ the hand-over on the board's address
    r, got = req("GET", "/shell")
    check("signed out, a browser: to the sign-in and back to /shell", r.status_code == 302 and r.headers["location"] == "/ui/login?next=%2Fshell" and not got, (r.status_code, r.headers))
    r, got = req("GET", "/shell", headers={"sec-fetch-mode": "cors"})
    check("signed out, a script: 401", r.status_code == 401, r.status_code)
    for label, who in (("a member with no machine", DEE), ("the instance's owner, who has no record", ADA), ("an address that is no member", EVE)):
        r, got = req("GET", "/shell", board=cookie(who))
        check(f"{label}: 404 and no ticket", r.status_code == 404 and "ticket" not in r.text and not got, (r.status_code, r.text[:200]))
    r, got = req("GET", "/shell", board=cookie(BEA, ro=1, rid="x"))
    check("a read-only render cookie gets no ticket", r.status_code == 403 and "ticket" not in r.text, (r.status_code, r.text[:200]))
    r, got = req("GET", "/shell", board=cookie(BEA), headers={"sec-fetch-dest": "iframe"})
    check("a frame gets no ticket", r.status_code == 403 and "ticket" not in r.text, r.status_code)
    r, action, ticket = handover(BEA)
    check("a member with a machine: a form to their own address", r.status_code == 200 and action == BEA_AT + "/shell/enter" and ticket, (r.status_code, r.text[:300]))
    check("the page lets the browser send the board's origin, and is not stored", r.headers.get("referrer-policy") == "origin" and r.headers.get("cache-control") == "no-store", r.headers)
    r, got = req("GET", f"/shell?vm=cal-vm&user={CAL}&origin={CAL_AT}", board=cookie(BEA), headers={"x-forwarded-user": CAL})
    check("a name in the query or a header changes nothing", BEA_AT in r.text and CAL_AT not in r.text, r.text[:300])
    for p in ("/shell/", "/shell/tty/", "/shell/enter", "/shell/cal-vm/"):
        r, got = req("GET", p, board=cookie(BEA))
        check(f"the board's address serves nothing under {p}", r.status_code == 404 and not got, (r.status_code, got))

    # ------------------------------------------------------------ the ticket
    r, _ = enter(BEA_AT, "")
    check("no ticket: refused", r.status_code == 403, r.status_code)
    r, _ = enter(BEA_AT, "forged" * 8)
    check("a made-up ticket: refused", r.status_code == 403 and "set-cookie" not in r.headers, r.status_code)
    r, _ = enter(BEA_AT, ticket[:-1] + ("A" if ticket[-1] != "A" else "B"))
    check("an edited ticket: refused", r.status_code == 403, r.status_code)
    for origin in (None, "null", CAL_AT, BEA_AT, "https://evil.example.test", "http://board.example.invalid"):
        r, _ = enter(BEA_AT, ticket, origin)
        check(f"a ticket posted with Origin {origin}: refused", r.status_code == 403 and "set-cookie" not in r.headers, r.status_code)
    r, _ = req("GET", BEA_AT + "/shell/enter?ticket=" + ticket)
    check("a ticket in a link: refused", r.status_code == 405 and "set-cookie" not in r.headers, r.status_code)
    r, _ = enter(BEA_AT, ticket)
    sc = r.headers.get("set-cookie", "")
    check("the ticket from the board's page: a session cookie and the shell", r.status_code == 200 and sc.startswith(_shell.COOKIE + "="), (r.status_code, r.headers))
    check("the shell is opened by this address's own page, not by a redirect of the board's post", 'http-equiv="refresh" content="0;url=/shell/"' in r.text and "location" not in r.headers, (r.text, r.headers))
    check("the cookie is for this address alone", all(a in sc.lower() for a in ("secure", "httponly", "path=/", "samesite=lax")) and "domain" not in sc.lower(), sc.split(";", 1)[1])
    r, _ = enter(BEA_AT, ticket)
    check("the same ticket again: refused", r.status_code == 403, r.status_code)
    _, _, ticket = handover(BEA)
    r, _ = enter(CAL_AT, ticket)
    check("one person's ticket on another's address: refused", r.status_code == 403 and "set-cookie" not in r.headers, r.status_code)
    _, _, ticket = handover(BEA)
    real_now = _signin._ui_now
    _signin._ui_now = lambda: real_now() + _shell.TICKET_SECONDS + 1
    r, _ = enter(BEA_AT, ticket)
    _signin._ui_now = real_now
    check("an expired ticket: refused", r.status_code == 403, r.status_code)

    # ------------------------------------------------------------ the shell
    mine, theirs = open_shell(BEA, BEA_AT), open_shell(CAL, CAL_AT)
    r, got = req("GET", BEA_AT + "/shell/tty/?arg=s1", shell=mine, headers={"x-forwarded-user": CAL, "x-stackshot-proxy-key": "forged-forged-forged", "x-forwarded-prefix": "/x", "authorization": "Bearer nope"})
    check("the person's own machine answers", r.status_code == 200 and r.json() == {"machine": "bea-vm"} and [g["machine"] for g in got] == ["bea-vm"], (r.status_code, r.text, got))
    h = got[0]["headers"] if got else {}
    check("the machine is told who, its own key and the prefix, in the certificate's name", (h.get("x-forwarded-user"), h.get("x-stackshot-proxy-key"), h.get("x-forwarded-prefix"), h.get("host")) == (BEA, KEYS["bea-vm"], "/shell", "bea-vm")
          and got[0]["path"] == "/tty/?arg=s1", sorted(h))
    check("the browser's cookie and authorization never go", "cookie" not in h and "authorization" not in h, sorted(h))
    check("the machine's cookie, site clearing and cross-origin headers are dropped, framing is ours", not any(k in r.headers for k in ("set-cookie", "clear-site-data", "access-control-allow-origin"))
          and r.headers.get("x-frame-options") == "SAMEORIGIN" and "frame-ancestors 'self'" in r.headers.get("content-security-policy", ""), r.headers)
    r, got = req("GET", CAL_AT + "/shell/", shell=theirs)
    check("the other person reaches their own", r.json() == {"machine": "cal-vm"} and [g["machine"] for g in got] == ["cal-vm"], (r.status_code, got))
    r, got = req("POST", BEA_AT + "/shell/api/send?vm=cal-vm&user=" + CAL, shell=mine, headers={"origin": BEA_AT}, content=b"ls")
    check("a write from the shell's own page goes to the person's own machine whatever it names", r.status_code == 200 and [(g["machine"], g["body"], g["headers"]["x-forwarded-user"]) for g in got] == [("bea-vm", b"ls", BEA)], (r.status_code, got))

    edited = mine[:-1] + ("A" if mine[-1] != "A" else "B")
    for label, at, kw in (("signed out", BEA_AT, {}), ("an edited session", BEA_AT, {"shell": edited}), ("another person's session", BEA_AT, {"shell": theirs}),
                          ("my session on another's address", CAL_AT, {"shell": mine}), ("the owner's board sign-in", BEA_AT, {"board": cookie(ADA)}),
                          ("my own board sign-in alone", BEA_AT, {"board": cookie(BEA)}), ("a board cookie used as a shell session", BEA_AT, {"shell": cookie(BEA)}),
                          ("another's board sign-in", CAL_AT, {"board": cookie(BEA)})):
        r, got = req("GET", at + "/shell/tty/", **kw)
        check(f"{label}: 401 and nothing sent", r.status_code == 401 and not got, (r.status_code, got))
    r, got = req("GET", BEA_AT + "/shell/tty/", headers={"sec-fetch-mode": "cors"})
    check("signed out, a script: 401 as plain text", r.status_code == 401 and "<a " not in r.text, r.text[:200])
    r, got = req("GET", "/sessions/api/x", board=mine)
    check("a shell session is no board sign-in", r.status_code in (302, 401) and not got, (r.status_code, got))

    for origin in (None, "null", CAL_AT, BOARD, "http://bea-shell.example.test"):
        r, got = req("POST", BEA_AT + "/shell/api/send", shell=mine, headers={"origin": origin} if origin else {}, content=b"x")
        check(f"a write with Origin {origin}: 403 and nothing sent", r.status_code == 403 and not got, (r.status_code, got))
    for site in ("same-site", "cross-site"):
        r, got = req("GET", BEA_AT + "/shell/tty/?arg=rm", shell=mine, headers={"sec-fetch-site": site})
        check(f"a {site} page's request below the front page: 403", r.status_code == 403 and not got, (r.status_code, got))
    r, got = req("GET", BEA_AT + "/shell/", shell=mine, headers={"sec-fetch-site": "cross-site"})
    check("the front page is where the hand-over lands", r.status_code == 200 and got, r.status_code)
    for p in ("/shell//x", "/shell/a%2fb", "/shell/a%5cb", "/shell/%2e%2e/sessions", "/shell/a%00b"):
        r, got = req("GET", BEA_AT + p, shell=mine)
        check(f"the tricked address {p}: 404 and nothing sent", r.status_code == 404 and not got, (r.status_code, got))

    # ------------------------------------------------------------ a shell address is no board and no way to the host or the owner's shell
    for p in ("/sessions/", "/sessions/tty/", "/chat", "/items/a1", "/ui/login", "/mcp", "/healthz", "/api/x", "/boards", "/not-set-up/shell"):
        r, got = req("GET", BEA_AT + p, board=cookie(ADA), shell=mine)
        check(f"on a shell address {p} is 404 and nothing is sent", r.status_code == 404 and not got, (r.status_code, got))
    r, got = req("GET", BEA_AT + "/", shell=mine)
    check("its root goes to the shell", r.status_code == 302 and r.headers["location"] == "/shell/", (r.status_code, r.headers))
    for host in ("BEA-SHELL.example.test", "bea-shell.example.test:443", "bea-shell.example.test."):
        r, got = req("GET", BOARD + "/sessions/", board=cookie(ADA), headers={"host": host})
        check(f"Host {host} is the shell address too", r.status_code == 404 and not got, (r.status_code, got))
    r, got = req("GET", "/sessions/api/x", board=cookie(ADA))
    check("the owner's sessions pages are as before, on the owner's listener", r.status_code == 200 and [(g["machine"], g["headers"]["x-forwarded-user"], g["headers"]["x-stackshot-proxy-key"]) for g in got] == [("owner-box", ADA, KEYS["owner-box"])], (r.status_code, got))
    r, got = req("GET", "/sessions/api/x", board=cookie(BEA))
    check("a member with a machine still has no owner's shell", r.status_code == 403 and not got, (r.status_code, got))
    check("no shell request ever reached the owner's listener", [g["path"] for g in seen if g["machine"] == "owner-box"] == ["/api/x"], [g for g in seen if g["machine"] == "owner-box"])

    # ------------------------------------------------------------ the menu
    r, _ = req("GET", "/not-set-up/jobs", board=cookie(BEA))
    check("the menu's Shell row of a member with a machine opens it", 'href="/shell"' in r.text and "/not-set-up/shell" not in r.text, r.status_code)
    r, _ = req("GET", "/not-set-up/jobs", board=cookie(DEE))
    check("without a machine it says it is not set up, as before", 'href="/shell"' not in r.text and "/not-set-up/shell" in r.text, r.status_code)

    # ------------------------------------------------------------ the machine must be the recorded one
    _cfg.CFG["user_vms"] = {BEA: record("bea-vm", BEA_AT, PORTS["cal-vm"]), CAL: record("cal-vm", CAL_AT)}
    r, got = req("GET", BEA_AT + "/shell/", shell=mine)
    check("two records at one address: nobody is served", r.status_code == 404 and not got, (r.status_code, got))
    _cfg.CFG["user_vms"] = {BEA: record("bea-vm", BEA_AT, PORTS["cal-vm"], host="cal-vm")}      # cal's listener and its name, bea's certificate
    trusted, os.environ["SSL_CERT_FILE"] = os.environ["SSL_CERT_FILE"], str(T / "cal-vm.crt")
    r, got = req("GET", BEA_AT + "/shell/", shell=mine)
    os.environ["SSL_CERT_FILE"] = trusted
    check("a certificate the system trusts but the record does not: 502 and nothing is sent", r.status_code == 502 and not got, (r.status_code, got))
    for label, key in (("the owner's key", KEYS["owner-box"]), ("another machine's key", KEYS["cal-vm"]), ("an empty key", "")):
        (T / "bea-copy.key").write_text(key); os.chmod(T / "bea-copy.key", 0o600)
        _cfg.CFG["user_vms"] = {BEA: record("bea-vm", BEA_AT, key_file=str(T / "bea-copy.key")), CAL: record("cal-vm", CAL_AT)}
        r, got = req("GET", BEA_AT + "/shell/", shell=mine)
        check(f"a key file holding {label}: 403 and nothing sent", r.status_code == 403 and not got, (r.status_code, got))

    # ------------------------------------------------------------ the socket
    _cfg.CFG["user_vms"] = records(WS_PORTS)
    PATH = "/shell/tty/ws?arg=s1"

    def wsargs(at=BEA_AT, shell=None, origin=BEA_AT, extra=None):
        c.cookies.clear()
        h = {"host": at.removeprefix("https://")}
        if shell:
            h["cookie"] = f"{_shell.COOKIE}={shell}"
        if origin is not None:
            h["origin"] = origin
        h.update(extra or {})
        return dict(headers=h, subprotocols=["tty"])

    def refused(**kw):
        n = len(ws_seen)
        try:
            with c.websocket_connect(PATH, **wsargs(**kw)):
                return "accepted", len(ws_seen) - n
        except WebSocketDisconnect as e:
            return e.code, len(ws_seen) - n

    n = len(ws_seen)
    with c.websocket_connect(PATH, **wsargs(shell=mine, extra={"x-forwarded-user": CAL, "x-stackshot-proxy-key": "forged-forged-forged"})) as w:
        w.send_text("hello"); answer = w.receive_text()
    h = ws_seen[n]["headers"]
    check("the socket reaches the person's own machine, both ways", answer == "bea-vm:hello" and ws_seen[n]["path"] == "/tty/ws?arg=s1", (answer, ws_seen[n:]))
    check("the socket carries who and that machine's key, never the browser's", (h.get("x-forwarded-user"), h.get("x-stackshot-proxy-key")) == (BEA, KEYS["bea-vm"]) and "cookie" not in h, sorted(h))
    for label, kw in (("signed out", {}), ("an edited session", {"shell": edited}), ("another person's session", {"shell": theirs}), ("my session on another's address", {"at": CAL_AT, "shell": mine, "origin": CAL_AT}),
                      ("another shell's page", {"shell": mine, "origin": CAL_AT}), ("the board's page", {"shell": mine, "origin": BOARD}), ("no Origin", {"shell": mine, "origin": None}),
                      ("a null Origin", {"shell": mine, "origin": "null"}), ("the board's address", {"at": BOARD, "shell": mine, "origin": BOARD})):
        code, sent = refused(**kw)
        check(f"a socket with {label} is refused before any machine is contacted", code != "accepted" and not sent, (code, sent))

    def closed_by(change):
        with c.websocket_connect(PATH, **wsargs(shell=mine)) as w:
            w.send_text("x"); w.receive_text()
            change()
            try:
                w.receive_text()
                return "open"
            except WebSocketDisconnect as e:
                return e.code

    check("an open socket is closed when the record goes", closed_by(lambda: _cfg.CFG.__setitem__("user_vms", {CAL: record("cal-vm", CAL_AT)})) == 1008)
    _cfg.CFG["user_vms"] = records(WS_PORTS)
    standing = _invites.session_standing
    check("an open socket is closed when the account is removed", closed_by(lambda: setattr(_invites, "session_standing", lambda email, sub, issued=None: email != BEA)) == 1008)
    r, got = req("GET", BEA_AT + "/shell/", shell=mine)
    check("and the removed account's session opens nothing", r.status_code == 401 and not got, (r.status_code, got))
    _invites.session_standing = standing

    # ------------------------------------------------------------ sign-out, and off
    _cfg.CFG["user_vms"] = records()
    r, got = req("GET", "/ui/logout", board=cookie(CAL))
    r, got = req("GET", CAL_AT + "/shell/", shell=theirs)
    check("signing out of the board ends the person's shell sessions", r.status_code == 401 and not got, (r.status_code, got))
    r, got = req("GET", BEA_AT + "/shell/", shell=mine)
    check("and nobody else's", r.status_code == 200 and got, r.status_code)
    mine = open_shell(BEA, BEA_AT)
    req("GET", "/ui/logout")
    req("GET", "/ui/logout", board=cookie(BEA)[:-1] + "x")
    r, got = req("GET", BEA_AT + "/shell/", shell=mine)
    check("a sign-out with no sign-in cookie, or an edited one, ends nobody's", r.status_code == 200 and got, r.status_code)
    req("GET", "/ui/logout", board=cookie(BEA, exp=time.time() - 60))
    r, got = req("GET", BEA_AT + "/shell/", shell=mine)
    check("a sign-out with a run-out cookie this server signed ends the person's sessions", r.status_code == 401 and not got, (r.status_code, got))

    # every way of signing out, the sala app's call included: the session and the unused ticket go
    _cfg.CFG["sala_app"] = {}
    for path, method in (("/ui/logout", "GET"), ("/app-signin/signout", "GET"), ("/app-signin/signout", "HEAD")):
        for age, over in (("a live", {}), ("a run-out", {"exp": time.time() - 60})):
            label = f"{method} {path} with {age} cookie"
            mine, theirs = open_shell(BEA, BEA_AT), open_shell(CAL, CAL_AT)
            _, _, unused = handover(BEA)
            out, _ = req(method, path, board=cookie(BEA, **over))
            r, got = req("GET", BEA_AT + "/shell/", shell=mine)
            check(f"{label} ends the person's shell sessions", f"{_signin._UI_COOKIE}=" in out.headers.get("set-cookie", "") and r.status_code == 401 and not got, (out.status_code, r.status_code, got))
            r, _ = enter(BEA_AT, unused)
            check(f"{label} ends their unused ticket", bool(unused) and r.status_code == 403, r.status_code)
            r, got = req("GET", CAL_AT + "/shell/", shell=theirs)
            check(f"{label} ends nobody else's", r.status_code == 200 and got, r.status_code)
        mine = open_shell(BEA, BEA_AT)
        for label, board in (("no cookie", None), ("an edited cookie", cookie(BEA)[:-1] + "x"), ("an unsigned cookie", json.dumps({"email": BEA}))):
            req(method, path, board=board)
            r, got = req("GET", BEA_AT + "/shell/", shell=mine)
            check(f"{method} {path} with {label} ends nobody's", r.status_code == 200 and got, r.status_code)
    del _cfg.CFG["sala_app"]
    mine = open_shell(BEA, BEA_AT)
    _signin._auth_mode = lambda: "off"
    r, got = req("GET", "/shell", board=cookie(BEA))
    r2, got2 = req("GET", BEA_AT + "/shell/", shell=mine)
    check("a board that asks for no sign-in has no shell", r.status_code == 404 and r2.status_code == 404 and not got + got2, (r.status_code, r2.status_code))
    _signin._auth_mode = lambda: "google"
    del _cfg.CFG["user_vms"]
    r, got = req("GET", "/shell", board=cookie(BEA))
    r2, got2 = req("GET", BEA_AT + "/shell/", shell=mine)
    check("with no table there is no shell", r.status_code == 404 and r2.status_code != 200 and not got + got2, (r.status_code, r2.status_code))

for h in HTTPDS.values():
    h.shutdown()
print(f"{len(ran) - len(fails)}/{len(ran)} checks passed", flush=True)
sys.exit(1 if fails else 0)
