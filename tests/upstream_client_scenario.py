"""Scenario test for the client the calls to the private listener share (web/upstream_client.py): made-up addresses, a fake HTTP/1.1 upstream on 127.0.0.1 with its own certificate authority,
in this process's own event loop, no real network. It is driven through the three callers: the relay (web/sala_relay.py), the sessions page's pass-through (web/routes/sessions_proxy.py) and the
sign-in check (web/sala_owner.py).

Covers:
  * one connection serves request after request, of all three callers;
  * a cookie the upstream sets on one person's answer is on nobody's next request, and the client keeps none;
  * a connection the upstream closed while it was idle is replaced, also for a write, which is sent once;
  * another certificate name or other authorities never use a connection opened for the first: the call fails and the upstream is sent nothing;
  * a request's own read timeout applies on a reused connection, and the next request is served;
  * an answer nobody read gives its connection back; long streams do not use up a cap; the clients are closed at shutdown;
  * a rehearsal of moving the listener: changing `[sessions_proxy]` (url and certificate name) sends the sessions page, the app's calls and the sign-in check to the new listener together,
    and putting the old values back returns all three, with no restart.

    tests/run-suite upstream_client        → exit 0 / 1"""
import asyncio, datetime, os, pathlib, ssl, sys

SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
sys.path.insert(0, STACK)
import _scratch
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import NameOID

NAME, OTHER, SCREEN = "sala.example.test", "other.example.test", "screen.example.test"
ADA, BEA = "ada@example.org", "bea@example.org"
T = pathlib.Path(_scratch.mkdtemp(prefix="upstream-client-"))
fails, ran = [], []


def check(name, cond, got=None):
    ran.append(name)
    if not cond:
        fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:700]}" if got is not None else ""), flush=True)


def _make(cn, issuer=None):
    k = ec.generate_private_key(ec.SECP256R1())
    nm = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, cn)])
    now = datetime.datetime.now(datetime.timezone.utc)
    b = x509.CertificateBuilder().subject_name(nm).issuer_name(issuer[1].subject if issuer else nm).public_key(k.public_key()).serial_number(x509.random_serial_number())
    b = b.not_valid_before(now - datetime.timedelta(hours=1)).not_valid_after(now + datetime.timedelta(hours=2))
    b = b.add_extension(x509.BasicConstraints(ca=not issuer, path_length=None), critical=True).add_extension(x509.SubjectKeyIdentifier.from_public_key(k.public_key()), critical=False)
    if issuer:
        b = b.add_extension(x509.AuthorityKeyIdentifier.from_issuer_public_key(issuer[1].public_key()), critical=False)
        b = b.add_extension(x509.SubjectAlternativeName([x509.DNSName(cn)]), critical=False)
    else:
        b = b.add_extension(x509.KeyUsage(False, False, False, False, False, True, True, False, False), critical=True)
    return k, b.sign(issuer[0] if issuer else k, hashes.SHA256())


def _pem(cert):
    return cert.public_bytes(serialization.Encoding.PEM)


ca, other_ca = _make("test authority"), _make("another authority")
leaf = _make(NAME, ca)
(T / "ca.pem").write_bytes(_pem(ca[1]))
(T / "other-ca.pem").write_bytes(_pem(other_ca[1]))
for file, (key, cert) in (("srv.pem", leaf), ("screen.pem", _make(SCREEN, ca))):
    (T / file).write_bytes(_pem(cert) + key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
os.environ["SSL_CERT_FILE"] = str(T / "ca.pem")
(T / "key").write_text("k" * 48 + "\n", encoding="utf-8"); os.chmod(T / "key", 0o600)

from starlette.requests import Request
from stackshot.core import config as _cfg
from stackshot.core import sala_app_config as _app_conf
from stackshot.core import sessions_proxy_config as _proxy_conf
from stackshot.web import sala_owner as O
from stackshot.web import sala_relay as R
from stackshot.web import stopping
from stackshot.web import upstream_client as U
from stackshot.web.routes import sessions_proxy as SP


class Upstream:
    def __init__(self):
        self.seen, self.connections, self.open = [], 0, set()

    async def handle(self, reader, writer):
        self.connections += 1
        number = self.connections
        self.open.add(number)
        try:
            while True:
                head = (await reader.readuntil(b"\r\n\r\n")).decode("latin-1").split("\r\n")
                method, path, _ = head[0].split(" ")
                headers = dict((k.lower(), v.strip()) for k, v in (line.split(":", 1) for line in head[1:] if line))
                body = await reader.readexactly(int(headers.get("content-length", 0)))
                self.seen.append({"method": method, "path": path, "headers": headers, "body": body, "connection": number})
                if path == "/slow":
                    await asyncio.sleep(1.0)
                if path.endswith("/stream"):
                    writer.write(b"HTTP/1.1 200 OK\r\ntransfer-encoding: chunked\r\n\r\n3\r\none\r\n")
                    await writer.drain()
                    await reader.read()      # until the other side closes
                    return
                extra = b"set-cookie: sid=ADA-SECRET; Path=/; Secure\r\n" if path == "/setcookie" else b""
                writer.write(b"HTTP/1.1 200 OK\r\n" + extra + b"x-auth-request-email: " + ADA.encode() + b"\r\ncontent-length: 2\r\n\r\n" + (b"" if method == "HEAD" else b"ok"))
                await writer.drain()
                if path == "/drop":      # closed a moment later, without a word of it in the answer, as a listener whose idle time ran out does
                    await asyncio.sleep(0.05)
                    return
                if path == "/cut":      # the TCP connection closed right behind the answer, as a listener that is restarting does
                    writer.transport.abort()
                    return
        except (asyncio.IncompleteReadError, ConnectionError, ssl.SSLError):
            pass
        finally:
            self.open.discard(number)
            writer.close()


def request(path, method="GET", headers=()):
    return Request({"type": "http", "method": method, "path": path, "raw_path": path.encode(), "query_string": b"", "scheme": "https", "server": ("board.example.invalid", 443),
                    "client": ("127.0.0.1", 1), "asgi": {"spec_version": "2.3"}, "headers": [(b"host", b"board.example.invalid"), *headers]}, _empty)


async def _empty():
    return {"type": "http.request", "body": b"", "more_body": False}


async def answered(answer):
    """Run the answer as the server would, to its end: (status, body)."""
    got = []

    async def receive():
        await asyncio.Event().wait()

    async def send(message):
        got.append(message.get("body", b""))

    await asyncio.wait_for(answer({"type": "http", "method": "GET", "asgi": {"spec_version": "2.3"}}, receive, send), 10)
    return answer.status_code, b"".join(got)


async def until(cond, seconds=5.0):
    end = asyncio.get_running_loop().time() + seconds
    while not cond() and asyncio.get_running_loop().time() < end:
        await asyncio.sleep(0.02)
    return cond()


async def main():
    up = Upstream()
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER); ctx.load_cert_chain(str(T / "srv.pem"))
    server = await asyncio.start_server(up.handle, "127.0.0.1", 0, ssl=ctx)
    url = f"https://127.0.0.1:{server.sockets[0].getsockname()[1]}"
    settings = _app_conf.Settings(True, url, NAME, str(T / "key"))
    proxy = _proxy_conf.Settings(True, url, NAME, str(T / "key"), 10.0)

    async def relay(path, method="GET", s=settings, headers=()):
        return await answered(await R.relay(request(path, method, headers), path, R.Route(carve_out=True), s))

    async def passed(path, who, method="GET"):
        req = request(path, method, ((b"origin", b"https://board.example.invalid"),))
        return await answered(await SP._pass_on(req, proxy, who, path))

    try:
        # ---------------------------------------------- reuse and cookies, two people, all three callers
        for label, call in (("relay", lambda who, path: relay(path)), ("sessions page", lambda who, path: passed(path, who))):
            up.seen.clear()
            first = await call(ADA, "/setcookie")
            second = await call(BEA, "/plain")
            check(f"{label}: both calls are answered", first == (200, b"ok") and second == (200, b"ok"), (first, second))
            check(f"{label}: the second person's request carries no cookie", len(up.seen) == 2 and "cookie" not in up.seen[1]["headers"] and "ADA-SECRET" not in str(up.seen[1]), up.seen)
        verdict = await O._ask("bea-cookie", settings)
        check("sign-in check: it carries the caller's own cookie and no other", verdict.kind == "ok" and up.seen[-1]["headers"].get("cookie") == f"{O.COOKIE}=bea-cookie", up.seen[-1])
        await relay("/plain")
        check("after it, the next request carries no cookie", "cookie" not in up.seen[-1]["headers"], up.seen[-1])
        clients = list(U._clients.values())
        check("one client for the one listener, with an empty cookie jar", len(clients) == 1 and not list(clients[0].cookies.jar), clients)
        check("one connection served every request so far", up.connections == 1, up.connections)

        head = await relay("/plain", "HEAD")
        check("HEAD is answered", head == (200, b""), head)

        # ---------------------------------------------- a connection the upstream closed
        for path, how in (("/drop", "while it was idle"), ("/cut", "right after its answer")):
            await relay(path)
            await asyncio.sleep(0.2)
            before, sent = up.connections, len(up.seen)
            r = await relay("/write", "POST")
            check(f"a write after the upstream closed the connection {how} is answered", r == (200, b"ok"), r)
            check(f"closed {how}: on a new connection, sent once", up.connections == before + 1 and len(up.seen) == sent + 1, (up.connections - before, len(up.seen) - sent))

        # ---------------------------------------------- the request's own timeout on a reused connection
        before = up.connections
        r = await relay("/slow", s=_app_conf.Settings(True, url, NAME, str(T / "key"), read_timeout_seconds=0.2))
        check("a request's own read timeout applies to a reused connection", r[0] == 502 and up.connections == before, (r, up.connections - before))
        r = await relay("/plain")
        check("and the next request is served", r == (200, b"ok"), r)

        # ---------------------------------------------- another certificate name, other authorities
        sent = len(up.seen)
        r = await relay("/plain", s=_app_conf.Settings(True, url, OTHER, str(T / "key")))
        check("another certificate name does not use the open connection: 502, nothing sent", r[0] == 502 and len(up.seen) == sent, (r, len(up.seen) - sent))
        os.environ["SSL_CERT_FILE"] = str(T / "other-ca.pem")
        r = await relay("/plain")
        check("other authorities do not use the open connection: 502, nothing sent", r[0] == 502 and len(up.seen) == sent, (r, len(up.seen) - sent))
        os.environ["SSL_CERT_FILE"] = str(T / "ca.pem")
        r = await relay("/plain")
        check("the first setting is served as before", r == (200, b"ok"), r)

        # ---------------------------------------------- an answer nobody read
        async def gone(message):
            raise OSError("the caller left")

        for label, make in (("relay", lambda: R.relay(request("/held/stream"), "/held/stream", R.Route(), settings)),
                            ("sessions page", lambda: SP._pass_on(request("/held/stream"), proxy, ADA, "/held/stream"))):
            answer = await make()
            number = up.seen[-1]["connection"]
            try:
                await answer({"type": "http", "method": "GET", "asgi": {"spec_version": "2.4"}}, _empty, gone)
            except Exception:  # noqa: BLE001  (starlette says the caller left)
                pass
            check(f"{label}: an answer nobody read closes its stream's connection", await until(lambda: number not in up.open), (number, up.open))

        # ---------------------------------------------- long streams and the pool
        held = [await asyncio.wait_for(R.relay(request("/held/stream"), "/held/stream", R.Route(), settings), 10) for _ in range(110)]
        r = await relay("/plain")
        check("110 live streams leave room for one more request", r == (200, b"ok"), r)
        for answer in held:
            await answer._upstream.aclose()

        # ---------------------------------------------- the listener moves, and moves back
        screen = Upstream()
        screen_ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER); screen_ctx.load_cert_chain(str(T / "screen.pem"))
        screen_server = await asyncio.start_server(screen.handle, "127.0.0.1", 0, ssl=screen_ctx)
        screen_url = f"https://127.0.0.1:{screen_server.sockets[0].getsockname()[1]}"
        _cfg.CFG["sala_app"] = {}
        try:
            for step, to, host, new, old in (("before the move", url, NAME, up, screen), ("moved", screen_url, SCREEN, screen, up), ("moved back", url, NAME, up, screen)):
                _cfg.CFG["sessions_proxy"] = {"url": to, "host": host, "key_file": str(T / "key")}      # the only thing that changes
                O._cache.clear()      # a sign-in answer is otherwise kept for its 60 seconds, whichever listener gave it
                had, kept = len(new.seen), len(old.seen)
                page = await answered(await SP._pass_on(request("/page"), _proxy_conf.settings(), ADA, "/page"))
                app = await answered(await R.relay(request("/app-call"), "/app-call", R.Route()))
                check(f"{step}: the sessions page and the app's call are answered", page == app == (200, b"ok"), (page, app))
                check(f"{step}: the sign-in check is answered", (await O.verify("ada-cookie")).kind == "ok")
                got = [(r["path"], r["headers"].get("host")) for r in new.seen[had:]]
                check(f"{step}: all three reach the listener the table names, and the other gets nothing", got == [("/page", host), ("/app-call", host), (O.VERIFY_PATH, host)] and len(old.seen) == kept, (got, old.seen[kept:]))
        finally:
            del _cfg.CFG["sala_app"], _cfg.CFG["sessions_proxy"]
            screen_server.close()

        # ---------------------------------------------- shutdown
        client = next(iter(U._clients.values()))
        check("the shutdown hook is registered", U._close_at_stop in stopping.BEFORE_STOP)
        await asyncio.to_thread(U._close_at_stop)
        check("at shutdown the clients are closed", client.is_closed and not U._clients, U._clients)
        check("and their connections", await until(lambda: not up.open), up.open)
    finally:
        await U.close_all()
        server.close()


asyncio.run(main())
print(f"{len(ran) - len(fails)} of {len(ran)} checks passed")
sys.exit(1 if fails else 0)
