"""Scenario test for who gets the side panel (web/panel_gate.py), on the three made-up boards of tests/_member_boards.py with a fake sessions listener for the Advanced setting.

Covers:
  * a member (no admin of the instance, also the admin of nothing) gets no side panel, no button that opens it, no pinned body and no panel block fingerprint on any page, and no title in the header of the
    landing page or an account page; the routes only the panel uses answer 403 to them, each with a line in the log;
  * the admin of the instance with no sessions relay gets the panel; with the relay, only while `GET /api/prefs` says `v3Advanced` true: not for false, an error status or a listener that is down, and the
    relay is asked with the shared key and the admin's address, once per few seconds;
  * the page stamp of a reader without the panel names none of its blocks;
  * an admin of one board who does not run the instance gets no receiver data: not on that board's live stream (the instance's admin does), not in its board.md, and a home drawn for them neither holds a
    receiver card nor asks for receivers.json.

    tests/run-suite panel_admin       -> exit 0 / 1"""
import contextlib, datetime, http.server, io, json, os, pathlib, secrets, socket, ssl, sys, threading, time

SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
sys.path.insert(0, SCR); sys.path.insert(0, STACK)
import _scratch, _member_boards
from _member_boards import Boards

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import NameOID

NAME = "sala.example.test"
tmp = pathlib.Path(_scratch.mkdtemp(prefix="panel-admin-"))
fails = []


def check(name, cond, got=None):
    print(("ok   " if cond else "FAIL ") + name + ("" if cond or got is None else f": {str(got)[:500]}"), flush=True)
    if not cond:
        fails.append(name)


def _make(cn, issuer=None, ca=False, san=None):
    k = ec.generate_private_key(ec.SECP256R1())
    nm = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, cn)])
    now = datetime.datetime.now(datetime.timezone.utc)
    b = x509.CertificateBuilder().subject_name(nm).issuer_name(issuer[1].subject if issuer else nm).public_key(k.public_key()).serial_number(x509.random_serial_number())
    b = b.not_valid_before(now - datetime.timedelta(hours=1)).not_valid_after(now + datetime.timedelta(hours=2)).add_extension(x509.BasicConstraints(ca=ca, path_length=None), critical=True)
    b = b.add_extension(x509.SubjectKeyIdentifier.from_public_key(k.public_key()), critical=False)
    if issuer:
        b = b.add_extension(x509.AuthorityKeyIdentifier.from_issuer_public_key(issuer[1].public_key()), critical=False)
    if ca:
        b = b.add_extension(x509.KeyUsage(False, False, False, False, False, True, True, False, False), critical=True)
    if san:
        b = b.add_extension(x509.SubjectAlternativeName([x509.DNSName(san)]), critical=False)
    return k, b.sign(issuer[0] if issuer else k, hashes.SHA256())


ca_key, ca_cert = _make("test authority", ca=True)
(tmp / "ca.pem").write_bytes(ca_cert.public_bytes(serialization.Encoding.PEM))
k, c = _make(NAME, issuer=(ca_key, ca_cert), san=NAME)
(tmp / "srv.pem").write_bytes(c.public_bytes(serialization.Encoding.PEM) + k.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
KEYF = tmp / "sala.key"
KEYF.write_text(secrets.token_hex(24) + "\n", encoding="utf-8"); os.chmod(KEYF, 0o600)
SAYS = {"status": 200, "advanced": False}
asked = []


class Up(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *a):
        pass

    def do_GET(self):
        keyed = self.headers.get("x-stackshot-proxy-key") == KEYF.read_text(encoding="utf-8").strip()
        asked.append((self.path, self.headers.get("x-forwarded-user"), keyed))
        body = json.dumps({"v3Advanced": SAYS["advanced"]}).encode()
        self.send_response(SAYS["status"] if keyed else 401)
        self.send_header("Content-Type", "application/json"); self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


class Quiet(http.server.ThreadingHTTPServer):
    daemon_threads = True

    def handle_error(self, request, client_address):
        pass


httpd = Quiet(("127.0.0.1", 0), Up)
ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER); ctx.load_cert_chain(str(tmp / "srv.pem"))
httpd.socket = ctx.wrap_socket(httpd.socket, server_side=True)
PORT = httpd.server_address[1]
threading.Thread(target=httpd.serve_forever, daemon=True).start()
os.environ["SSL_CERT_FILE"] = str(tmp / "ca.pem")

PANEL = ('id="panel"', 'id="panel-edge"', 'id="panel-scrim"', 'id="panel-open"', 'id="panel-colors"', 'class="panel-pin"', "projects-panel=", "audit-panel=", "anchorhub=")
ROUTES = (("GET", "/audit/status"), ("GET", "/audits"), ("POST", "/audit/now"), ("GET", "/receivers.json"), ("POST", "/prefs/panel-open"), ("POST", "/prefs/panel-order"), ("GET", "/colors/combos"), ("POST", "/colors/combos"), ("POST", "/colors/combos/delete"))
PLAIN = {"accept": "text/html"}      # a page asked for, not a browser's navigation: with the relay on, a navigation by the admin goes to the sessions app


def closed_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


with Boards("panel-admin-boards-", instance=True) as b:
    from stackshot.core import config as _cfg
    from stackshot.web import sala_owner as _sala
    from stackshot.web.auth import admin as _admin
    from stackshot.web.auth import signin as _signin

    # a member of the server's own board who is no admin of the instance: their refusals are the route table's, not the board's door
    DEE = "dee@example.invalid"
    listed = json.loads(b.members.read_text(encoding="utf-8"))
    listed["dee"] = {"boards": ["main"], "emails": [DEE]}
    b.members.write_text(json.dumps(listed), encoding="utf-8")
    b.cookie["dee"] = "stackshot_ui=" + _signin._ui_sign(json.dumps({"email": DEE, "exp": time.time() + 3600}))

    def page(address, who):
        r, final, _hops = b.get(address, who, PLAIN)
        assert r.status_code == 200 and '<header class="top"' in r.text, (address, who, r.status_code, final, r.text[:300])
        return r.text

    def stamp():
        """ada's answer of /render-stamp once the server has drawn a home to stamp."""
        for _ in range(100):
            got = b.send("GET", "/render-stamp", "ada").json()
            if "v" in got:
                return got
            time.sleep(0.1)
        return got

    def in_it(text):
        return [w for w in PANEL if w in text]

    # ---- a member: no panel on any page, at `/` and under a board's name
    for address, who in (("/", "zed"), ("/", "pia"), ("/closed", "zed"), ("/shop/", "zed"), ("/shop/closed", "zed"), ("/barn/", "pia"), ("/projects?board=shop", "zed"), ("/?board=main", "dee"), ("/", "dee")):
        text = page(address, who)
        check(f"{who} {address}: no side panel, button or panel block", not in_it(text), in_it(text))
    home = page("/", "zed")
    check("zed /: the header draws no title", '<div class="hbar noname">' in home and 'class="site' not in home, home.split('<header class="top"', 1)[1][:400])

    # ---- the routes only the panel uses
    events, _event = [], _admin._access.event
    _admin._access.event = lambda name, *a, **kw: (events.append((name, kw.get("tool"))), _event(name, *a, **kw))[1]
    for method, path in ROUTES:
        events.clear()
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            r = b.send(method, path, "dee", PLAIN)
        check(f"dee {method} {path}: refused", r.status_code == 403, (r.status_code, r.text[:200]))
        logged = "/{name:path}" if path == "/receivers.json" else path      # the line names the route, and a data file's route is the catch-all
        check(f"dee {method} {path}: a log line", f"member refused: {method} {logged}" in err.getvalue(), err.getvalue()[-400:])
        if path == "/receivers.json":
            check(f"dee {method} {path}: an access line naming the file", ("admin_page_refused", "receivers.json") in events, events)
        r = b.send(method, path, "zed", PLAIN)      # no member of the server's own board: its door refuses some of these first
        check(f"zed {method} {path}: refused", r.status_code in (403, 404), (r.status_code, r.text[:200]))

    _admin._access.event = _event

    # ---- the admin with no relay: the panel
    text = page("/", "ada")
    check("ada, no relay: the panel and its button", 'id="panel"' in text and 'id="panel-open"' in text, in_it(text))
    check("ada: /audit/status answers", b.send("GET", "/audit/status", "ada").status_code == 200)

    # ---- with the relay: only while Advanced is on
    _cfg.CFG["sessions_proxy"] = {"url": f"https://127.0.0.1:{PORT}", "host": NAME, "key_file": str(KEYF)}

    def as_ada(status=200, advanced=False):
        SAYS.update(status=status, advanced=advanced)
        _sala._prefs_cache.clear(); asked.clear()
        return page("/", "ada")

    text = as_ada(advanced=True)
    check("ada, Advanced on: the panel", 'id="panel"' in text and 'id="panel-open"' in text, in_it(text))
    check("the sessions app is asked for the settings with the key and ada's address", asked[:1] == [("/api/prefs", _member_boards.ADA, True)], asked)
    page("/", "ada")
    check("a second page asks nothing again", len(asked) == 1, asked)
    ts_on = stamp()
    text = as_ada(advanced=False)
    check("ada, Advanced off: no panel", not in_it(text), in_it(text))
    ts_off = stamp()
    check("the stamp of a page without the panel names none of its blocks", "projects-panel=" in ts_on.get("v", "") and "projects-panel=" not in ts_off.get("v", "projects-panel="), (ts_on, ts_off))
    check("ada, the sessions app answers an error: no panel", not in_it(as_ada(status=500, advanced=True)))
    SAYS.update(status=200, advanced=True)
    httpd.shutdown(); httpd.server_close()
    _cfg.CFG["sessions_proxy"]["url"] = f"https://127.0.0.1:{closed_port()}"      # nothing listens there: a connection already open to the server above would still be answered
    _sala._prefs_cache.clear()
    check("ada, the sessions app is down: no panel", not in_it(page("/", "ada")))
    asked.clear()
    zed = page("/shop/", "zed")
    check("a member's page asks the sessions app nothing", not asked and not in_it(zed))
    _cfg.CFG.pop("sessions_proxy")

    # ---- an admin of one board who does not run the instance: pia, alone on barn with no other member, is its admin
    state = b.root / "barn/state/anchor-hub"
    state.mkdir(parents=True, exist_ok=True)
    (state / "status.json").write_text(json.dumps({"receivers": {"hook-a": {"ok": False, "error": "hookboom", "checked": "2026-03-20 10:00:00"}}}), encoding="utf-8")

    def first_event(who):
        """The data of the first event of barn's home stream; leaving the block closes the stream."""
        with b._out.stream("GET", f"http://127.0.0.1:{b.ports['barn']}/barn/render-stamp?live=1", headers={"cookie": b.cookie[who], "host": "board.example.invalid"}) as r:
            assert r.status_code == 200 and r.headers["content-type"].startswith("text/event-stream"), (who, r.status_code, r.headers)
            for line in r.iter_lines():
                if line.startswith("data: "):
                    return json.loads(line[6:])

    got = first_event("ada")      # first, so the shared read is held when pia asks
    check("ada, who runs the instance: barn's stream carries the receivers", got.get("rcv", {}).get("hook-a", {}).get("error") == "hookboom", got)
    was = b.members.read_text(encoding="utf-8")
    try:
        listed = json.loads(was)
        for key, rec in listed.items():
            if key != "pia":
                rec["boards"] = [n for n in rec["boards"] if n != "barn"]
        b.members.write_text(json.dumps(listed), encoding="utf-8")
        got = first_event("pia")
        check("pia, barn's admin only: barn's stream carries no receiver data", "rcv" not in got and "hookboom" not in json.dumps(got), got)
        check("pia: barn's receivers.json is refused too", b.send("GET", "/barn/receivers.json", "pia").status_code == 403)
    finally:
        b.members.write_text(was, encoding="utf-8")

    # ---- the home as each of them is drawn: its script asks for receivers.json only for who may read it
    from stackshot.core import members as _members
    from stackshot.core import store as _store
    from stackshot.web import board_home as _board_home
    from stackshot.web.ui import render as _render
    (pathlib.Path(_cfg.state("anchor-hub"))).mkdir(parents=True, exist_ok=True)
    pathlib.Path(_cfg.state("anchor-hub", "status.json")).write_text(json.dumps({"receivers": {"hook-a": {"ok": True, "checked": "2026-03-20 10:00:00"}}}), encoding="utf-8")
    runs = _members.runs_instance
    for yes in (True, False):
        _members.runs_instance = lambda person, yes=yes: yes
        try:
            with _board_home.use_viewer("ada"):
                text = _render.Board(str(_store.STORE), viewer="ada").html()
        finally:
            _members.runs_instance = runs
        asks = "function rcv(){if(gone)return;fetch(" in text
        never = "function rcv(){if(gone||true)return;fetch(" in text
        if yes:
            check("an admin who runs the instance: the home holds the receiver card and asks for receivers.json", asks and not never and 'data-rcv="hook-a"' in text)
        else:
            check("an admin who does not: the home holds no receiver card and never asks for receivers.json", never and not asks and 'data-rcv="hook-a"' not in text)

print(f"\n{len(fails)} failed" if fails else "\nall passed")
sys.exit(1 if fails else 0)
