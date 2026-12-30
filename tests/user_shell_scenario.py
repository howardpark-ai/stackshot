"""Scenario test for the per-person shell (web/routes/user_shell.py, core/user_vm_config.py): made-up members, a temp folder, two fake machines and a fake owner's sessions manager on 127.0.0.1,
each with its own certificate and key. No real machine, network or account.

Covers:
  * the `[user_vms]` table: a usable record, and every record that is not (incomplete, the board's own address, the owner's url, host or key, a value two records share);
  * the hand-over: `GET /shell` on the board only for a signed-in member with a record, a one-time ticket posted to that person's own address by the board's own page;
  * refused, with nothing sent to any machine: signed out, another person (either way round), the instance's owner, a member with no machine, a read-only cookie, a forged, edited, replayed or
    expired ticket or session, a board cookie used as a shell session and the reverse, forged identity, key and name in headers, query or path, another origin's write or socket;
  * a shell address serves no board route; the owner's `/sessions/` is as before and no shell request reaches its listener;
  * the machine is reached only with its own certificate and key; an open socket or streamed answer is closed when the record or the account goes;
  * every way the browser's board sign-in changes or ends (both sign-outs, another person's sign-in over it, the app's, its end, the signing key replaced) ends the shell it opened, sockets included, and
    nothing else in the package writes or deletes that cookie; a sign-in that is over opens no shell again;
  * the access log has a line for each session and socket opened and for each refusal, never a ticket or a cookie value;
  * with no table, or a board that asks for no sign-in, there is no shell.

    tests/run-suite user_shell        → exit 0 / 1"""
import asyncio, datetime, http.server, json, logging, os, pathlib, re, ssl, sys, threading, time

SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _scratch, _instance, _env
sys.path.insert(0, STACK)
tmp = _scratch.mkdtemp(prefix="user-shell-"); T = pathlib.Path(tmp)
BOARD = "https://board.example.invalid"
ADA, BEA, CAL, DEE, EVE = (f"{n}@example.invalid" for n in ("ada", "bea", "cal", "dee", "eve"))
toml = _instance.apply(_instance.base_toml())
toml = _instance.set_emails(_instance.set_person(toml, "ada"), [ADA])
for pat, rep in ((r'(?m)^board_url = "[^"]*"', f'board_url = "{BOARD}"'), (r'(?m)^base_url = "[^"]*"', f'base_url = "{BOARD}"'), (r'(?m)^ui_open = true', 'ui_open = false')):
    toml, n = re.subn(pat, rep, toml); assert n == 1, pat
for name, mail in (("bea", BEA), ("cal", CAL), ("dee", DEE)):
    toml += f'\n[[members]]\nname = "{name}"\nemails = ["{mail}"]\n'
_env.write(tmp, toml)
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
begun = threading.Event()      # a streamed answer has sent its first part
STREAM_PARTS = 60      # at 0.1 s each: what a streamed answer lasts when nothing ends it
ws_seen = []


PERSON = {"bea-vm": BEA, "cal-vm": CAL}      # who each machine is set up for


def admits(name, headers):
    """What a machine's own listener asks of every request (its sign-in check in front of its pages and terminal): its key, and its person's address in
    `X-Auth-Request-Email`, once. The owner's manager has a rule of its own and takes anything here."""
    return name not in PERSON or (headers.get_all("x-stackshot-proxy-key"), headers.get_all("x-auth-request-email")) == ([KEYS[name]], [PERSON[name]])


# A browser's own peer key, as sent, in another case and with underscores: a machine's listener takes this header for another machine's sign-in.
FORGED_PEER = {n: "forged-peer-key" for n in ("X-Sala-Peer-Key", "x-SALA-peer-KEY", "X_Sala_Peer_Key")}


def peer_keys(headers):
    return [n for n in headers if n.replace("_", "-") == "x-sala-peer-key"]


def listener(name):
    class Handler(http.server.BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, *a):
            pass

        def _go(self):
            n = int(self.headers.get("content-length") or 0)
            body = self.rfile.read(n) if n else b""
            seen.append({"machine": name, "method": self.command, "path": self.path, "headers": {k.lower(): v for k, v in self.headers.items()}, "body": body})
            if not admits(name, self.headers):
                self.send_response(403); self.send_header("Content-Length", "0"); self.end_headers()
                return
            if self.path.endswith("/stream"):
                return self._stream()
            out = json.dumps({"machine": name}).encode()
            self.send_response(200)
            if body == b"a good app sign-in":
                self.send_header("Set-Cookie", "__Host-sala_app=app-session; Path=/; Secure; HttpOnly")
            for k, v in (("Content-Type", "application/json"), ("Content-Length", str(len(out))), ("Set-Cookie", "up=1; Domain=example.test"), ("Clear-Site-Data", '"cookies"'),
                         ("Access-Control-Allow-Origin", "*"), ("X-Frame-Options", "ALLOWALL")):
                self.send_header(k, v)
            self.end_headers(); self.wfile.write(out)
        do_GET = do_POST = do_PUT = do_DELETE = _go

        def _stream(self):
            self.send_response(200); self.send_header("Content-Type", "text/plain"); self.send_header("Transfer-Encoding", "chunked"); self.end_headers()
            self.close_connection = True
            try:
                for part in [b"part "] * STREAM_PARTS + [b"its own end"]:
                    self.wfile.write(b"%x\r\n%s\r\n" % (len(part), part)); self.wfile.flush()
                    begun.set(); time.sleep(0.1)
                self.wfile.write(b"0\r\n\r\n")
            except OSError:      # the board closed it
                pass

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
        def gate(conn, request):
            return None if admits(name, request.headers) else conn.respond(403, "owner only")
        srv = await _wss.serve(handle, "127.0.0.1", 0, ssl=server_context(name), subprotocols=["tty"], compression=None, process_request=gate)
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

from stackshot.core import access_log as _access, config as _cfg, invites as _invites, readonly as _ro, user_vm_config as _conf
from stackshot.web import sala_owner as _sala, server
from stackshot.web.auth import render_cookie as _render, signin as _signin
from stackshot.web.routes import user_shell as _shell

_env.client_id()
_env.sign_in("google")
_shell.RECHECK_SECONDS = 0.2
from starlette.requests import Request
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


secrets_seen = set()      # every ticket, shell session and board cookie of this run: none may be in the access log


def cookie(email, **more):
    value = _signin._ui_sign(json.dumps({"email": email, "exp": time.time() + 3600, "iat": time.time(), **more}))
    secrets_seen.add(value)
    return value


def log_lines():
    return [json.loads(x) for f in sorted((T / "state/access").glob("*.jsonl")) for x in f.read_text(encoding="utf-8").splitlines()]


def logged(call):
    """The access log's lines of `call()`, as (event, outcome, reason, account, actor, board), with the once-an-hour limit of a refusal started again."""
    _access._seen.clear(); _access._bucket.clear()
    n = len(log_lines())
    call()
    return [tuple(x.get(k, "") for k in ("event", "outcome", "reason", "account", "actor", "board")) for x in log_lines()[n:]]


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

    def handover(email, **over):
        r, _ = req("GET", "/shell", board=cookie(email, **over))
        m = re.search(r'action="([^"]+)".*?name="ticket" value="([^"]+)"', r.text)
        secrets_seen.update(m.groups()[1:] if m else ())
        return (r, m.group(1), m.group(2)) if m else (r, "", "")

    def enter(at, ticket, origin=BOARD):
        return req("POST", at + "/shell/enter", headers={"origin": origin} if origin is not None else {}, data={"ticket": ticket})

    def open_shell(email, at, **over):
        _, _, ticket = handover(email, **over)
        r, _ = enter(at, ticket)
        m = re.search(rf"{_shell.COOKIE}=([^;]+)", r.headers.get("set-cookie", ""))
        secrets_seen.update(m.groups() if m else ())
        return m.group(1) if m else ""

    def answers(at, shell):
        """(status, whether the machine was asked) of the front page of a shell address with this session."""
        r, got = req("GET", at + "/shell/", shell=shell)
        return r.status_code, bool(got)

    # ------------------------------------------------------------ the hand-over on the board's address
    _cfg.CFG["sala_app"] = {"origins": ["https://app.example.invalid"]}
    app_ua = {"user-agent": "Mozilla/5.0 (Linux; Android 14; wv) Chrome/126.0.0.0 Mobile Safari/537.36 salaapp/0.5.9"}
    query = "arg=s1&x=a%2Fb&y=%0d%0a"
    r, got = req("GET", "/shell?" + query, headers=app_ua)
    check("the sala app's Shell link on the browser host goes to the app host before any sign-in, the query kept",
          r.status_code == 302 and r.headers["location"] == "https://app.example.invalid/shell?" + query and r.headers["cache-control"] == "no-store" and not got, (r.status_code, r.headers))
    for label, url, headers in (("a bare /shell", "/shell", app_ua), ("another User-Agent", "/shell?arg=s1", {"user-agent": "Mozilla/5.0"}), ("the app host itself", "https://app.example.invalid/shell?arg=s1", app_ua)):
        r, _ = req("GET", url, headers=headers)
        check(f"{label} is not sent to the app host", not r.headers.get("location", "").startswith("https://app.example.invalid"), (r.status_code, r.headers))
    named = {"type": "http", "method": "GET", "path": "/shell", "query_string": b"arg=s1", "board_own_address": True, "headers": [(b"host", b"board.example.invalid"), (b"user-agent", app_ua["user-agent"].encode())]}
    r = asyncio.run(_shell.shell(Request(named)))
    check("`/<name>/shell` of a board's own address is not sent to the app host", not r.headers.get("location", "").startswith("https://app.example.invalid"), (r.status_code, r.headers))
    del _cfg.CFG["sala_app"]
    r, _ = req("GET", "/shell?arg=s1", headers=app_ua)
    check("with no app host configured nothing is redirected", "app.example.invalid" not in r.headers.get("location", ""), (r.status_code, r.headers))

    r, got = req("GET", "/shell")
    check("signed out, a browser: to the sign-in and back to /shell", r.status_code == 302 and r.headers["location"] == "/ui/login?next=%2Fshell" and not got, (r.status_code, r.headers))
    r, got = req("GET", "/shell", headers={"sec-fetch-mode": "cors"})
    check("signed out, a script: 401", r.status_code == 401, r.status_code)
    for label, who in (("a member with no machine", DEE), ("the instance's owner, who has no record", ADA), ("an address that is no member", EVE)):
        r, got = req("GET", "/shell", board=cookie(who))
        check(f"{label}: 404 and no ticket", r.status_code == 404 and "ticket" not in r.text and not got, (r.status_code, r.text[:200]))
    r, got = req("GET", "/shell", board=cookie(BEA, ro=1, rid="x"))
    check("a read-only render cookie gets no ticket", r.status_code == 403 and "ticket" not in r.text, (r.status_code, r.text[:200]))

    def direct(mark=None, **more):
        """`GET /shell` asked of the route itself, without the render cookie's guard in front of it, which refuses every address but a page view."""
        scope = {"type": "http", "method": "GET", "path": "/shell", "query_string": b"", "headers": [(b"cookie", f"{_signin._UI_COOKIE}={cookie(BEA, **more)}".encode())], **({_render.MARK: mark} if mark else {})}
        return asyncio.run(_shell.shell(Request(scope))).status_code
    check("the route itself refuses a read-only cookie, whatever stands in front of it", (direct(), direct(ro=1), direct(mark="x")) == (200, 403, 403), (direct(), direct(ro=1), direct(mark="x")))
    _cfg.CFG["user_vms"] = {**records(), EVE: record("owner-box", "https://eve-shell.example.test", port=1)}; _cfg.CFG["sessions_proxy"] = {}
    r, got = req("GET", "/shell", board=cookie(EVE))
    check("a record whose person is no member any more gives no ticket", EVE in _conf.table().vms and r.status_code == 404 and "ticket" not in r.text, (sorted(_conf.table().vms), r.status_code))
    _cfg.CFG["user_vms"] = records(); _cfg.CFG["sessions_proxy"] = dict(OWNER_TABLE)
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
    put_back = _env.clock(lambda: real_now() + _shell.TICKET_SECONDS + 1, "signin")
    r, _ = enter(BEA_AT, ticket)
    put_back()
    check("an expired ticket: refused", r.status_code == 403, r.status_code)
    _, _, ticket = handover(BEA)
    r, _ = enter(BEA_AT, "x" * _shell.MAX_TICKET_BODY)
    check("a ticket form past its limit: 413", r.status_code == 413 and "set-cookie" not in r.headers, r.status_code)

    # ------------------------------------------------------------ the shell
    mine, theirs = open_shell(BEA, BEA_AT), open_shell(CAL, CAL_AT)
    r, got = req("GET", BEA_AT + "/shell/tty/?arg=s1", shell=mine, headers={"x-forwarded-user": CAL, "x-stackshot-proxy-key": "forged-forged-forged", "x-forwarded-prefix": "/x", "authorization": "Bearer nope",
                                                                        "X-Auth-Request-Email": CAL, "x_auth_request_email": CAL})
    check("the person's own machine answers", r.status_code == 200 and r.json() == {"machine": "bea-vm"} and [g["machine"] for g in got] == ["bea-vm"], (r.status_code, r.text, got))
    h = got[0]["headers"] if got else {}
    check("the machine is told who, its own key and the prefix, in the certificate's name", (h.get("x-forwarded-user"), h.get("x-auth-request-email"), h.get("x-stackshot-proxy-key"), h.get("x-forwarded-prefix"), h.get("host")) == (BEA, BEA, KEYS["bea-vm"], "/shell", "bea-vm")
          and "x_auth_request_email" not in h
          and got[0]["path"] == "/tty/?arg=s1", sorted(h))
    check("the browser's cookie and authorization never go", "cookie" not in h and "authorization" not in h, sorted(h))
    check("the machine's cookie, site clearing and cross-origin headers are dropped, framing is ours", not any(k in r.headers for k in ("set-cookie", "clear-site-data", "access-control-allow-origin"))
          and r.headers.get("x-frame-options") == "SAMEORIGIN" and "frame-ancestors 'self'" in r.headers.get("content-security-policy", ""), r.headers)
    r, got = req("GET", CAL_AT + "/shell/", shell=theirs)
    check("the other person reaches their own", r.json() == {"machine": "cal-vm"} and [g["machine"] for g in got] == ["cal-vm"], (r.status_code, got))
    for method, path in (("GET", "/shell/"), ("GET", "/shell/tty/"), ("POST", "/shell/api/send")):
        r, got = req(method, BEA_AT + path, shell=mine, headers={**FORGED_PEER, "origin": BEA_AT})
        check(f"a browser's peer key never goes on: {method} {path}", [g["machine"] for g in got] == ["bea-vm"] and not peer_keys(got[0]["headers"]), (r.status_code, got))
    r, got = req("POST", BEA_AT + "/shell/api/send?vm=cal-vm&user=" + CAL, shell=mine, headers={"origin": BEA_AT}, content=b"ls")
    check("a write from the shell's own page goes to the person's own machine whatever it names", r.status_code == 200 and [(g["machine"], g["body"], g["headers"]["x-forwarded-user"]) for g in got] == [("bea-vm", b"ls", BEA)], (r.status_code, got))

    big = b"x" * (1 << 20)
    for label, more, want in (("of 1 MiB", b"", (200, True)), ("past 1 MiB", b"x", (413, False))):
        r, got = req("POST", BEA_AT + "/shell/api/send", shell=mine, headers={"origin": BEA_AT}, content=big + more)
        check(f"a body {label} that says its length: {want[0]}", (r.status_code, bool(got)) == want, (r.status_code, len(got)))
        r, got = req("POST", BEA_AT + "/shell/api/send", shell=mine, headers={"origin": BEA_AT}, content=(part for part in (big, more) if part))
        check(f"a body {label} that does not: {want[0]}", (r.status_code, bool(got)) == want, (r.status_code, len(got)))
    r, got = req("POST", BEA_AT + "/shell/api/send", shell=mine, headers={"origin": BEA_AT, "content-length": str(len(big) + 1)}, content=b"x")
    check("a body that says it is past 1 MiB is refused by what it says, before it is read", (r.status_code, bool(got)) == (413, False), (r.status_code, len(got)))
    _ro._RO = True
    r, got = req("GET", BEA_AT + "/shell/tty/", shell=mine)
    r2, _ = req("GET", "/shell", board=cookie(BEA))
    _ro._RO = False
    check("a standby copy passes no request on and gives no ticket", r.status_code == 503 and not got and r2.status_code == 503 and "ticket" not in r2.text, (r.status_code, got, r2.status_code))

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
    r, got = req("GET", BEA_AT + "/shell/", shell=open_shell(BEA, BEA_AT))
    os.environ["SSL_CERT_FILE"] = trusted
    check("a certificate the system trusts but the record does not: 502 and nothing is sent", r.status_code == 502 and not got, (r.status_code, got))
    for label, key in (("the owner's key", KEYS["owner-box"]), ("another machine's key", KEYS["cal-vm"]), ("an empty key", "")):
        (T / "bea-copy.key").write_text(key); os.chmod(T / "bea-copy.key", 0o600)
        _cfg.CFG["user_vms"] = {BEA: record("bea-vm", BEA_AT, key_file=str(T / "bea-copy.key")), CAL: record("cal-vm", CAL_AT)}
        r, got = req("GET", BEA_AT + "/shell/", shell=open_shell(BEA, BEA_AT))
        check(f"a key file holding {label}: 403 and nothing sent", r.status_code == 403 and not got, (r.status_code, got))

    # ------------------------------------------------------------ a changed record ends what was opened under the old one
    HTTPDS["bea-moved"] = listener("bea-vm")
    (T / "bea-new.crt").write_bytes((T / "bea-vm.crt").read_bytes())
    (T / "bea-new.key").write_text("kn-" + "n" * 29); os.chmod(T / "bea-new.key", 0o600)
    for field, value in (("url", f"https://127.0.0.1:{HTTPDS['bea-moved'].server_address[1]}"), ("host", "bea-moved"), ("cert_file", str(T / "bea-new.crt")), ("key_file", str(T / "bea-new.key"))):
        _cfg.CFG["user_vms"] = records()
        old = open_shell(BEA, BEA_AT)
        _, _, unused = handover(BEA)
        _cfg.CFG["user_vms"] = {**records(), BEA: {**records()[BEA], field: value}}
        got = []
        lines = logged(lambda got=got, old=old: got.append(req("GET", BEA_AT + "/shell/", shell=old)))
        r, sent = got[0]
        check(f"after a change of {field} the session is refused and nothing is sent", r.status_code == 401 and not sent, (r.status_code, sent))
        check(f"a request refused after a change of {field}: one line that says so", lines == [("shell_request", "refused", "record_changed", BEA, BEA, _signin._board())], lines)
        r, _ = enter(BEA_AT, unused)
        check(f"after a change of {field} an unused ticket is refused", bool(unused) and r.status_code == 403 and "set-cookie" not in r.headers, r.status_code)
        check(f"after a change of {field} a new hand-over opens a shell", bool(open_shell(BEA, BEA_AT)))
    _cfg.CFG["user_vms"] = records()

    # ------------------------------------------------------------ the socket
    _cfg.CFG["user_vms"] = records(WS_PORTS)
    mine, theirs = open_shell(BEA, BEA_AT), open_shell(CAL, CAL_AT)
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
    with c.websocket_connect(PATH, **wsargs(shell=mine, extra={"x-forwarded-user": CAL, "x-auth-request-email": CAL, "x-stackshot-proxy-key": "forged-forged-forged", **FORGED_PEER})) as w:
        w.send_text("hello"); answer = w.receive_text()
    h = ws_seen[n]["headers"]
    check("the socket reaches the person's own machine, both ways", answer == "bea-vm:hello" and ws_seen[n]["path"] == "/tty/ws?arg=s1", (answer, ws_seen[n:]))
    check("the socket carries who and that machine's key, never the browser's", (h.get("x-forwarded-user"), h.get("x-auth-request-email"), h.get("x-stackshot-proxy-key")) == (BEA, BEA, KEYS["bea-vm"]) and "cookie" not in h, sorted(h))
    check("a browser's peer key never goes on the socket", not peer_keys(h), sorted(h))
    for label, kw in (("signed out", {}), ("an edited session", {"shell": edited}), ("another person's session", {"shell": theirs}), ("my session on another's address", {"at": CAL_AT, "shell": mine, "origin": CAL_AT}),
                      ("another shell's page", {"shell": mine, "origin": CAL_AT}), ("the board's page", {"shell": mine, "origin": BOARD}), ("no Origin", {"shell": mine, "origin": None}),
                      ("a null Origin", {"shell": mine, "origin": "null"}), ("the board's address", {"at": BOARD, "shell": mine, "origin": BOARD})):
        code, sent = refused(**kw)
        check(f"a socket with {label} is refused before any machine is contacted", code != "accepted" and not sent, (code, sent))

    _ro._RO = True
    code, sent = refused(shell=mine)
    _ro._RO = False
    check("a standby copy takes no socket", code == 1008 and not sent, (code, sent))

    def closed_by(change, shell=None):
        """The close code of an open socket after `change()`, or "open" when the machine still answers it seconds later (so a missing check fails here and never hangs)."""
        with c.websocket_connect(PATH, **wsargs(shell=shell or mine)) as w:
            w.send_text("x"); w.receive_text()
            change()
            probe = threading.Timer(4, lambda: w.send_text("still there"))
            probe.start()
            try:
                w.receive_text()
                return "open"
            except WebSocketDisconnect as e:
                return e.code
            finally:
                probe.cancel()

    check("an open socket is closed when the record goes", closed_by(lambda: _cfg.CFG.__setitem__("user_vms", {CAL: record("cal-vm", CAL_AT)})) == 1008)
    _cfg.CFG["user_vms"] = records(WS_PORTS)
    standing = _invites.session_standing
    check("an open socket is closed when the account is removed", closed_by(lambda: setattr(_invites, "session_standing", lambda email, sub, issued=None: email != BEA)) == 1008)
    r, got = req("GET", BEA_AT + "/shell/", shell=mine)
    check("and the removed account's session opens nothing", r.status_code == 401 and not got, (r.status_code, got))
    _invites.session_standing = standing

    # ------------------------------------------------------------ a streamed answer lasts no longer than what let it start
    def streamed(change):
        """Whether a streamed answer reached the machine's own end after `change()`, None when it never began."""
        got = {}
        t = threading.Thread(target=lambda: got.update(r=c.get(BEA_AT + "/shell/live/stream", headers={"cookie": f"{_shell.COOKIE}={mine}"})))
        begun.clear(); t.start()
        started = begun.wait(10)
        change()
        t.join(30)
        return "its own end" in got["r"].text if started and "r" in got and got["r"].status_code == 200 else None

    _cfg.CFG["user_vms"] = records()
    mine = open_shell(BEA, BEA_AT)
    check("a streamed answer that nothing ends reaches the machine's own end", streamed(lambda: None) is True)
    check("a streamed answer ends when the record goes", streamed(lambda: _cfg.CFG.__setitem__("user_vms", {CAL: record("cal-vm", CAL_AT)})) is False)
    _cfg.CFG["user_vms"] = records()
    check("a streamed answer ends when the person signs out", streamed(lambda: req("GET", "/ui/logout", board=cookie(BEA))) is False)
    mine = open_shell(BEA, BEA_AT)

    # ------------------------------------------------------------ another sign-in in the same browser
    signs_in = {"who": ""}
    _signin._ui_exchange = lambda code, verifier: (signs_in["who"], "", "")

    def sign_in(who, over=None, state="s"):
        """The sign-in's callback for `who`, in a browser that holds the board cookie `over`: (the answer, the board cookie it sets)."""
        signs_in["who"] = who
        flow = _signin._ui_sign(json.dumps({"state": "s", "verifier": "v", "next": "/", "exp": time.time() + 600}))
        r, _ = req("GET", f"/ui/callback?code=x&state={state}", headers={"cookie": "; ".join([f"{_signin._UI_FLOW}={flow}"] + ([f"{_signin._UI_COOKIE}={over}"] if over else []))})
        m = re.search(rf"{_signin._UI_COOKIE}=([^;]+)", r.headers.get("set-cookie", ""))
        return r, m.group(1) if m else ""

    for age, over in (("a live", {}), ("a run-out", {"exp": time.time() - 60})):
        mine, theirs = open_shell(BEA, BEA_AT), open_shell(CAL, CAL_AT)
        _, _, unused = handover(BEA)
        r, new = sign_in(CAL, cookie(BEA, **over))
        check(f"another person's sign-in over {age} cookie ends the first one's shell", new and answers(BEA_AT, mine) == (401, False), (r.status_code, answers(BEA_AT, mine)))
        r, _ = enter(BEA_AT, unused)
        check(f"another person's sign-in over {age} cookie ends the first one's unused ticket", unused and r.status_code == 403, r.status_code)
        check(f"another person's sign-in over {age} cookie leaves their own shell", answers(CAL_AT, theirs) == (200, True), answers(CAL_AT, theirs))
        req("GET", "/ui/logout", board=new)
        check(f"after that person signs out too, neither shell opens ({age} cookie)", (answers(BEA_AT, mine), answers(CAL_AT, theirs)) == ((401, False), (401, False)), (answers(BEA_AT, mine), answers(CAL_AT, theirs)))
    mine = open_shell(BEA, BEA_AT)
    for label, who, over, state in (("the person's own sign-in again", BEA, cookie(BEA), "s"), ("a sign-in in a browser with no cookie", CAL, None, "s"), ("a sign-in over an edited cookie", CAL, cookie(BEA)[:-1] + "x", "s"),
                                    ("a sign-in that is refused", EVE, cookie(BEA), "s"), ("a callback that is no sign-in", CAL, cookie(BEA), "other")):
        r, new = sign_in(who, over, state)
        check(f"{label} ends nobody's shell", bool(new) == (who != EVE and state == "s") and answers(BEA_AT, mine) == (200, True), (r.status_code, bool(new), answers(BEA_AT, mine)))
    left = cookie(BEA)
    sign_in(CAL, left)
    r, _ = req("GET", "/shell", board=left)
    check("a sign-in that another one replaced opens no shell again: it is sent to sign in", r.status_code == 302 and r.headers["location"].startswith("/ui/login") and "ticket" not in r.text, r.status_code)
    left = cookie(BEA)
    req("GET", "/ui/logout", board=left)
    r, _ = req("GET", "/shell", board=left)
    check("a sign-in that was signed out opens no shell again: it is sent to sign in", r.status_code == 302 and r.headers["location"].startswith("/ui/login") and "ticket" not in r.text, r.status_code)
    check("the person's next sign-in does", bool(open_shell(BEA, BEA_AT)))

    _cfg.CFG["user_vms"] = records(WS_PORTS); _shell.RECHECK_SECONDS = 60      # the end of a session closes a socket by itself, not at the next look
    for label, change in (("another person's sign-in", lambda: sign_in(CAL, cookie(BEA))), ("signing out", lambda: req("GET", "/ui/logout", board=cookie(BEA)))):
        got = closed_by(change, open_shell(BEA, BEA_AT))
        check(f"{label} closes the open terminal at once", got == 1008, got)
    _cfg.CFG["user_vms"] = records(); _shell.RECHECK_SECONDS = 0.2

    # ------------------------------------------------------------ the sign-in ends with no request that says so
    def later(seconds, call):
        put_back = _env.clock(lambda: real_now() + seconds, "signin")
        try:
            return call()
        finally:
            put_back()
    mine = open_shell(BEA, BEA_AT, exp=time.time() + 1800)
    check("a shell session lasts while its sign-in does", later(1700, lambda: answers(BEA_AT, mine)) == (200, True))
    check("and ends with it", later(1900, lambda: answers(BEA_AT, mine)) == (401, False), later(1900, lambda: answers(BEA_AT, mine)))
    long = open_shell(BEA, BEA_AT, exp=time.time() + 30 * 86400)
    check("a shell session of a long sign-in ends after its own 12 hours", (later(12 * 3600 - 60, lambda: answers(BEA_AT, long)), later(12 * 3600 + 60, lambda: answers(BEA_AT, long))) == ((200, True), (401, False)))
    _cfg.CFG["user_vms"] = records(WS_PORTS)
    code = closed_by(lambda: _env.clock(lambda: real_now() + 1900, "signin"), open_shell(BEA, BEA_AT, exp=time.time() + 1800))
    _env.clock(real_now, "signin")
    check("an open socket is closed when its sign-in runs out", code == 1008, code)
    _cfg.CFG["user_vms"] = records()
    mine, key_file = open_shell(BEA, BEA_AT), T / "secrets/ui-session.key"
    was = key_file.read_bytes(); key_file.write_bytes(bytes(32))
    got = answers(BEA_AT, mine)
    key_file.write_bytes(was)
    check("a new signing key, which signs everybody out, ends the shell sessions too", got == (401, False) and answers(BEA_AT, mine) == (200, True), got)

    # ------------------------------------------------------------ the sala app's sign-in and the session it gives at the root
    _cfg.CFG["sala_app"] = {}
    for path in ("/app-signin/google", "/app-signin/pickup"):
        mine, theirs = open_shell(BEA, BEA_AT), open_shell(CAL, CAL_AT)
        r, _ = req("POST", path, board=cookie(BEA), content=b"a refused one")
        check(f"{path} that signs nobody in changes nothing", _signin._UI_COOKIE not in r.headers.get("set-cookie", "") and answers(BEA_AT, mine) == (200, True), (r.headers, answers(BEA_AT, mine)))
        r, _ = req("POST", path, content=b"a good app sign-in")
        check(f"{path} with no board cookie sets the app's cookie alone", r.headers.get_list("set-cookie") == ["__Host-sala_app=app-session; Path=/; Secure; HttpOnly"], r.headers.get_list("set-cookie"))
        r, _ = req("POST", path, board=cookie(BEA), content=b"a good app sign-in")
        put = r.headers.get_list("set-cookie")
        check(f"{path} over a person's board cookie ends that sign-in and their shell", len(put) == 2 and put[1].startswith(f'{_signin._UI_COOKIE}=""') and "max-age=0" in put[1].lower() and answers(BEA_AT, mine) == (401, False), (put, answers(BEA_AT, mine)))
        check(f"{path} ends nobody else's", answers(CAL_AT, theirs) == (200, True), answers(CAL_AT, theirs))

    said = {"who": BEA}

    async def vouch(value):
        return _sala.Verdict("ok", said["who"], time.time() + 3600)
    asked, _sala.verify = _sala.verify, vouch
    for path in ("/app-signin/google", "/app-signin/pickup"):
        mine, theirs, said["who"] = open_shell(BEA, BEA_AT), open_shell(CAL, CAL_AT), CAL
        r, _ = req("POST", path, board=cookie(BEA), content=b"a good app sign-in")
        put = r.headers.get_list("set-cookie")
        check(f"{path} that sala says is another person ends that sign-in and their shell", len(put) == 2 and put[1].startswith(f'{_signin._UI_COOKIE}=""') and answers(BEA_AT, mine) == (401, False), (put, answers(BEA_AT, mine)))
        check(f"{path} that sala says is another person ends nobody else's", answers(CAL_AT, theirs) == (200, True), answers(CAL_AT, theirs))
    said["who"] = BEA
    mine = open_shell(BEA, BEA_AT)
    r, _ = req("POST", "/app-signin/pickup", board=cookie(BEA), content=b"a good app sign-in")
    check("the person's own app sign-in ends nothing", len(r.headers.get_list("set-cookie")) == 1 and answers(BEA_AT, mine) == (200, True), (r.headers, answers(BEA_AT, mine)))
    said["who"] = ADA
    r, _ = req("GET", "/", headers={"cookie": f"__Host-sala_app=app-session; {_signin._UI_COOKIE}={cookie(BEA)}"})
    m = re.search(rf"{_signin._UI_COOKIE}=([^;]+)", r.headers.get("set-cookie", ""))
    check("the app's cookie never replaces a person's live sign-in", (m is None or json.loads(_signin._ui_unsign(m.group(1)))["email"] == BEA) and answers(BEA_AT, mine) == (200, True), (r.headers, answers(BEA_AT, mine)))
    r, _ = req("GET", "/", headers={"cookie": f"__Host-sala_app=app-session; {_signin._UI_COOKIE}={cookie(BEA, exp=time.time() - 60)}"})
    check("the owner's session at the root, in place of a run-out cookie, ends that person's shell", _signin._UI_COOKIE + "=" in r.headers.get("set-cookie", "") and answers(BEA_AT, mine) == (401, False), (r.headers, answers(BEA_AT, mine)))
    _sala.verify = asked
    del _cfg.CFG["sala_app"]

    # ------------------------------------------------------------ the access log
    BOARD_NAME = _signin._board()
    mine, theirs = open_shell(BEA, BEA_AT), open_shell(CAL, CAL_AT)
    got = logged(lambda: open_shell(BEA, BEA_AT))
    check("a session opened: one line with the account and the board", got == [("shell_open", "ok", "", BEA, BEA, BOARD_NAME)], got)
    _cfg.CFG["user_vms"] = records(WS_PORTS)
    mine, theirs = open_shell(BEA, BEA_AT), open_shell(CAL, CAL_AT)
    got = logged(lambda: refused(shell=mine))
    check("a terminal socket opened: one line with the account and the board", got == [("shell_socket", "ok", "", BEA, BEA, BOARD_NAME)], got)
    for label, kw, line in (("no session", {}, ("no_session", BEA, "")), ("another person's session", {"shell": theirs}, ("not_theirs", BEA, CAL)), ("another origin", {"shell": mine, "origin": CAL_AT}, ("cross_origin", BEA, ""))):
        got = logged(lambda kw=kw: refused(**kw))
        check(f"a socket refused for {label}: one line that says so", got == [("shell_socket", "refused", *line, BOARD_NAME)], got)
    _cfg.CFG["user_vms"] = records()
    mine, theirs = open_shell(BEA, BEA_AT), open_shell(CAL, CAL_AT)
    _, _, ticket = handover(BEA)
    _, _, other = handover(CAL)
    for label, call, line in (("a made-up ticket", lambda: enter(BEA_AT, "forged"), ("shell_open", "bad_ticket", BEA, "")), ("another person's ticket", lambda: enter(BEA_AT, other), ("shell_open", "not_theirs", BEA, CAL)),
                              ("a ticket from another page", lambda: enter(BEA_AT, ticket, CAL_AT), ("shell_open", "cross_origin", BEA, "")),
                              ("no session", lambda: req("GET", BEA_AT + "/shell/"), ("shell_request", "no_session", BEA, "")), ("another person's session", lambda: req("GET", BEA_AT + "/shell/", shell=theirs), ("shell_request", "not_theirs", BEA, CAL)),
                              ("another origin's write", lambda: req("POST", BEA_AT + "/shell/x", shell=mine, headers={"origin": CAL_AT}), ("shell_request", "cross_origin", BEA, BEA)),
                              ("a body too large", lambda: req("POST", BEA_AT + "/shell/x", shell=mine, headers={"origin": BEA_AT}, content=big + b"x"), ("shell_request", "too_large", BEA, BEA)),
                              ("a member with no machine", lambda: req("GET", "/shell", board=cookie(DEE)), ("shell_open", "no_machine", DEE, DEE)), ("a frame", lambda: req("GET", "/shell", board=cookie(BEA), headers={"sec-fetch-dest": "iframe"}), ("shell_open", "not_a_page", BEA, BEA))):
        got = logged(call)
        check(f"refused for {label}: one line that says so", got == [(line[0], "refused", *line[1:], BOARD_NAME)], got)
    text = "".join(f.read_text(encoding="utf-8") for f in (T / "state/access").glob("*.jsonl"))
    check("no ticket, session or cookie value is in the access log", len(secrets_seen) > 50 and not any(v in text for v in secrets_seen), [v[:6] for v in secrets_seen if v in text])

    # ------------------------------------------------------------ sign-out, and off
    mine, theirs = open_shell(BEA, BEA_AT), open_shell(CAL, CAL_AT)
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
        out, got = req(method, path, board=cookie(BEA), headers={"sec-fetch-site": "cross-site", "sec-fetch-dest": "document"})
        r, _ = req("GET", BEA_AT + "/shell/", shell=mine)
        check(f"{method} {path} from another site ends nobody's", out.status_code == 403 and "set-cookie" not in out.headers and not got and r.status_code == 200, (out.status_code, got, r.status_code))
        for label, board in (("no cookie", None), ("an edited cookie", cookie(BEA)[:-1] + "x"), ("an unsigned cookie", json.dumps({"email": BEA}))):
            req(method, path, board=board)
            r, got = req("GET", BEA_AT + "/shell/", shell=mine)
            check(f"{method} {path} with {label} ends nobody's", r.status_code == 200 and got, r.status_code)
    del _cfg.CFG["sala_app"]
    mine = open_shell(BEA, BEA_AT)
    _env.sign_in("off")
    r, got = req("GET", "/shell", board=cookie(BEA))
    r2, got2 = req("GET", BEA_AT + "/shell/", shell=mine)
    check("a board that asks for no sign-in has no shell", r.status_code == 404 and r2.status_code == 404 and not got + got2, (r.status_code, r2.status_code))
    _env.sign_in("google")
    del _cfg.CFG["user_vms"]
    r, got = req("GET", "/shell", board=cookie(BEA))
    r2, got2 = req("GET", BEA_AT + "/shell/", shell=mine)
    check("with no table there is no shell", r.status_code == 404 and r2.status_code != 200 and not got + got2, (r.status_code, r2.status_code))

for h in HTTPDS.values():
    h.shutdown()
print(f"{len(ran) - len(fails)}/{len(ran)} checks passed", flush=True)
sys.exit(1 if fails else 0)
