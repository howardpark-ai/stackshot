"""Scenario test for the boards the splitter's Caddyfile routes by path (units/stackshot-splitter.Caddyfile.in, stackshot/core/frontdoor_splitter_config.py,
the part of install.sh that renders it). Nothing outside a temp dir: HOME is a temp folder.

Covers: with no other board among the `[[frontdoor.backends]]` tables the rendered Caddyfile is the one the template always gave; each other board
(kind = "board", not the one the catch-all serves) gets a matcher `@b_<address> path /<address> /<address>/*` (the bare address too) with a proxy to its own loopback port, inside the route, after the /mcp
check and the /client line and before the catch-all, in the order of the tables; the address is the `address` key or else the name; a brain or the
board on the splitter's own board port gets none; a bad address, a url that is not plain loopback http with a port, and two boards with one address
are refused with a message, nothing is rendered, and `units` leaves an installed Caddyfile as it was. With a `caddy` on PATH the output is validated.

    tests/run-suite splitter_boards        → exit 0 / 1"""
import json, os, pathlib, re, shutil, subprocess, sys
SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _scratch, _instance

T = pathlib.Path(_scratch.mkdtemp(prefix="splitterboards-"))
fails = []; ran = []
def check(name, cond, got=None):
    ran.append(name)
    if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:900]}" if got is not None else ""), flush=True)

toml = _instance.apply(_instance.base_toml())
toml, n = re.subn(r'(?m)^session_links = ".*"', 'session_links = ""', toml, count=1); assert n == 1
CADDYUNIT = "stackshot-splitter.Caddyfile"
(T / "caddy").write_text('#!/bin/sh\n[ "$1" = version ] || exit 64\necho "v2.11.8 h1:abcdef="\n'); (T / "caddy").chmod(0o755)
ENV = {k: v for k, v in os.environ.items() if k not in ("STACKSHOT_CONFIG", "BOARD_MCP_CONFIG")}
ENV["PATH"] = f"{T}/bin:" + os.environ.get("PATH", "")
ENV["UV_PROJECT_ENVIRONMENT"] = str(T / "uv-env"); ENV.pop("VIRTUAL_ENV", None)      # install.sh's `uv run` installs the project into its environment: a private one, never the shared test environment other runs on this box use at the same time
(T / "bin").mkdir()
for n_ in ("sudo", "loginctl", "systemctl"):
    (T / "bin" / n_).write_text('#!/bin/sh\nexit 0\n'); (T / "bin" / n_).chmod(0o755)

def conf(name, *extra, split=""):
    """A config with the front door's three tables, the first board (`main`) on 18010, and each of `extra` (a [[frontdoor.backends]] body) after it."""
    t, n = re.subn(r'(?ms)^(\[server\]\n.*?^port = )\d+', lambda m: m.group(1) + "18010", toml, count=1); assert n == 1
    t += (f'\n[frontdoor]\nlisten_port = 18030\nidentity_header = "X-Forwarded-User"\nidentity_secret_file = "{T}/identity.key"\nmembers_file = "{T}/members.json"\n'
          f'\n[[frontdoor.backends]]\nname = "main"\nurl = "http://127.0.0.1:18010/mcp"\ntoken_file = "{T}/main.token"\n')
    for body in extra:
        t += f'\n[[frontdoor.backends]]\ntoken_file = "{T}/x.token"\n{body}\n'
    t += f'\n[frontdoor_signin]\nlisten_port = 18031\nboard_verify_url = "http://127.0.0.1:18010/frontdoor/verify"\nverify_secret_file = "{T}/verify.key"\n'
    t += f'\n[frontdoor_splitter]\nlisten_port = 18020\ncaddy = "{T}/caddy"\n{split}'
    p = T / name; p.write_text(t, encoding="utf-8"); return str(p)

def board(name, port, extra=""): return f'name = "{name}"\nkind = "board"\nurl = "http://127.0.0.1:{port}/mcp"\n{extra}'
def render(cfg, home):
    r = subprocess.run([os.path.join(STACK, "install.sh"), "render", CADDYUNIT, "--config", cfg], capture_output=True, text=True, env={**ENV, "HOME": str(home)}, timeout=120)
    return r.returncode, r.stdout, r.stderr
def units(cfg, home):
    r = subprocess.run([os.path.join(STACK, "install.sh"), "units", "--config", cfg], capture_output=True, text=True, env={**ENV, "HOME": str(home)}, stdin=subprocess.DEVNULL, timeout=180)
    return r.returncode, r.stdout + r.stderr
def code(text): return [l.strip() for l in text.splitlines() if l.strip() and not l.strip().startswith("#")]
BLOCK = (r"\t\t@b_(\S+) path /\1 /\1/\*\n\t\t@long_b_\1 \{\n\t\t\tpath /\1 /\1/\*\n\t\t\timport long_body\n\t\t\}\n\t\treverse_proxy @long_b_\1 \S+ \{\n\t\t\timport no_reuse\n\t\t\}\n"
         r"\t\treverse_proxy @b_\1 (\S+) \{\n\t\t\timport restart_wait_send\n\t\t\}\n")      # one board's lines: the matcher (the bare address and everything under it), then the proxy, which waits out a restart
def handles(text): return [(f"/{a}/*", hp) for a, hp in re.findall(BLOCK, text)]

H = T / "home"
# ---------------------------------------------------------------- zero
rc, zero, err = render(conf("zero.toml"), H)
check("no other board: renders, with no handle block", rc == 0 and "handle" not in zero and "@BOARD_ROUTES@" not in zero, (rc, err[-300:]))
rc, brain, _ = render(conf("brain.toml", 'name = "brain1"\nkind = "brain"\nurl = "http://127.0.0.1:18050/mcp"'), H)
check("only a brain besides the first board: the output is the same, byte for byte", brain == zero)
rc, same, _ = render(conf("same.toml", board("main2", 18010)), H)
check("a board on the first board's own port is served by the catch-all: the output is the same, byte for byte", rc == 0 and same == zero, (rc, same[:200]))
check("no other board: the route ends with /client, then the waiting catch-all, each after its long-body twin",
      [l for l in code(zero) if l.startswith("reverse_proxy @client") or l.startswith("reverse_proxy @long") or l.startswith("reverse_proxy 127.0.0.1:18010")][-4:]
      == ["reverse_proxy @client_long 127.0.0.1:18010 {", "reverse_proxy @client 127.0.0.1:18010 {", "reverse_proxy @long 127.0.0.1:18010 {", "reverse_proxy 127.0.0.1:18010 {"], code(zero))

# ---------------------------------------------------------------- one and two
rc, one, err = render(conf("one.toml", board("second", 18040)), H)
check("one other board: its handle block, address = its name, port its own", rc == 0 and handles(one) == [("/second/*", "127.0.0.1:18040")], (rc, err[-300:], handles(one)))
rc, two, err = render(conf("two.toml", board("second", 18040, 'address = "ops-room"\n'), board("third", 18041)), H)
check("two other boards: both blocks, in the order of the tables, the address key winning over the name",
      rc == 0 and handles(two) == [("/ops-room/*", "127.0.0.1:18040"), ("/third/*", "127.0.0.1:18041")], (rc, err[-300:], handles(two)))
for label, text, n_ in (("one", one, 1), ("two", two, 2)):
    stripped = re.sub(r"\t\t# the other boards[^\n]*\n", "", re.sub(BLOCK, "", text))
    check(f"{label}: without the handle blocks the output is the output with no other board", stripped == zero)
    c = code(text)
    i = [k for k, l in enumerate(c) if l.startswith("@b_")]
    check(f"{label}: the blocks come after the /mcp check and the /client line and before the catch-all",
          i and c.index("reverse_proxy @client 127.0.0.1:18010 {") < i[0] and i[-1] < c.index("reverse_proxy 127.0.0.1:18010 {") and c.index("reverse_proxy @mcp 127.0.0.1:18030 {") < i[0], c)
check("the prefix is kept (never handle_path or uri strip_prefix)", "handle_path" not in two and "strip_prefix" not in two)
check("each board's matcher names the bare address and the address with a slash and more, never a prefix of the name",
      re.findall(r"(?m)^\t\t@b_\S+ path (.*)$", two) == ["/ops-room /ops-room/*", "/third /third/*"], re.findall(r"(?m)^\t\t@b_\S+ path (.*)$", two))
rc, ipv6, _ = render(conf("v6.toml", 'name = "v6"\nkind = "board"\nurl = "http://[::1]:18042/mcp"', 'name = "lo"\nkind = "board"\nurl = "http://localhost:18043/mcp"'), H)
check("a loopback name and the IPv6 loopback address are accepted", handles(ipv6) == [("/v6/*", "[::1]:18042"), ("/lo/*", "localhost:18043")], handles(ipv6))

# ---------------------------------------------------------------- refusals
BAD = {
    "an address with a slash": board("second", 18040, 'address = "a/b"\n'),
    "a reserved address": board("second", 18040, 'address = "mcp"\n'),
    "a url that is not loopback": 'name = "second"\nkind = "board"\nurl = "http://example.com:18040/mcp"',
    "a url with a name that only starts like loopback": 'name = "second"\nkind = "board"\nurl = "http://127.0.0.1.evil.example:18040/mcp"',
    "a url with credentials": 'name = "second"\nkind = "board"\nurl = "http://127.0.0.1:18040@example.com:80/mcp"',
    "a url that is https": 'name = "second"\nkind = "board"\nurl = "https://127.0.0.1:18040/mcp"',
    "a url with no port": 'name = "second"\nkind = "board"\nurl = "http://127.0.0.1/mcp"',
    "a url with a port out of range": 'name = "second"\nkind = "board"\nurl = "http://127.0.0.1:99999/mcp"',
}
for label, body in BAD.items():
    rc, out, err = render(conf("bad.toml", body), H)
    check(f"refused: {label}: nothing rendered, a message names the board", rc != 0 and not out.strip() and "second" in err and "Traceback" not in err, (rc, out[:100], err[-400:]))
rc, out, err = render(conf("dup.toml", board("second", 18040, 'address = "shared"\n'), board("third", 18041, 'address = "shared"\n')), H)
check("refused: two boards with one address", rc != 0 and not out.strip() and "shared" in err, (rc, out[:100], err[-400:]))

# ---------------------------------------------------------------- units: an installed file is never half written
H2 = T / "home2"
good = conf("good.toml", board("second", 18040))
rc, out = units(good, H2)
cf = H2 / ".config/stackshot/splitter.Caddyfile"
check("units writes the Caddyfile with the block", rc == 0 and cf.is_file() and handles(cf.read_text()) == [("/second/*", "127.0.0.1:18040")], (rc, out[-500:]))
before = cf.read_bytes() if cf.is_file() else b""
rc, out = units(conf("bad2.toml", BAD["a url that is not loopback"]), H2)
check("units with a refused board leaves the installed Caddyfile as it was, and says why", cf.read_bytes() == before and "second" in out, (rc, out[-500:]))

# ---------------------------------------------------------------- the app-only listener ([frontdoor_splitter] app_listen_port)
APP = 18021
def app_block(text):
    """The text of the site block `http://:<APP>` ('' when there is none)."""
    m = re.search(r"(?ms)^http://:%d \{\n.*?^\}\n" % APP, text)
    return m.group(0) if m else ""
def main_block(text): return re.search(r"(?ms)^http://:18020 \{\n.*?^\}\n", text).group(0)
CLOSED = ["/mcp", "/mcp/*", "/client", "/client/*", "/frontdoor", "/frontdoor/*", "/.well-known/*", "/authorize", "/token", "/register", "/consent", "/auth/callback", "/join", "/keys", "/keys/*"]
tmpl = (pathlib.Path(STACK) / "units" / "stackshot-splitter.Caddyfile.in").read_text()
want_zero = ("# Rendered by install.sh from units/stackshot-splitter.Caddyfile.in — edit the template, not this file.\n" + tmpl.replace("\t\t@BOARD_ROUTES@\n", "").replace("@LISTEN_PORT@", "18020").replace("@IDENTITY_HEADER@", "x-forwarded-user").replace("@SIGNIN_ADDR@", "127.0.0.1:18031")
             .replace("@DOOR_ADDR@", "127.0.0.1:18030").replace("@BOARD_ADDR@", "127.0.0.1:18010"))
check("app_listen_port unset: the Caddyfile is the template filled in, byte for byte, with no second site block", zero == want_zero and zero.count("http://:") == 1, zero[-300:])
rc, off, err = render(conf("app0.toml", split="app_listen_port = 0\n"), H)
check("app_listen_port = 0: the output is the same, byte for byte", rc == 0 and off == zero, (rc, err[-300:]))
rc, app, err = render(conf("app1.toml", board("second", 18040), split=f"app_listen_port = {APP}\n"), H)
blk = app_block(app)
check("app_listen_port set: renders, with one more site block", rc == 0 and blk and app.count("http://:") == 2, (rc, err[-300:], app[-300:]))
check("the main listener's block is untouched by the key", rc == 0 and main_block(app) == main_block(one), None)
check("the app block listens on the loopback address only", "\tbind 127.0.0.1\n" in blk and "\troute {\n" in blk, blk[:200])
hdr = lambda t: re.findall(r"(?m)^\t\trequest_header -\S+$", t)
check("the app block strips the same identity headers as the main block, first in the route", hdr(blk) and hdr(blk) == hdr(main_block(app)) and code(blk)[3:3 + len(hdr(blk))] == [h.strip() for h in hdr(blk)], (hdr(blk), code(blk)[:8]))
sec = {}
for m in re.finditer(r"(?m)^\t\t(@\S+) path (.*)$", blk): sec[m.group(1)] = m.group(2).split()
dead = {n for n in sec if f"\t\trespond {n} 404\n" in blk}
closed = sorted(p for n in dead for p in sec[n])
check("every closed path answers 404 in the app block", closed == sorted(CLOSED), closed)
check("the app block passes the App Links file to the board ahead of the closed paths, the main block has no such line",
      "reverse_proxy @app_assetlinks 127.0.0.1:" in blk and blk.index("reverse_proxy @app_assetlinks") < blk.index("respond @app_closed_0") and "assetlinks" not in main_block(app), blk)
check("/keys and what is under it answer 404 in the app block only: machine callers enroll and fetch their pass on the main listener",
      {"/keys", "/keys/*"} <= set(closed) and "/keys" not in main_block(app), (closed, main_block(app)))
check("the app block has no connector route: no sign-in check, no front door, no client proxy",
      all(w not in blk for w in ("forward_auth", "127.0.0.1:18030", "127.0.0.1:18031", "reverse_proxy @mcp", "reverse_proxy @client")), blk)
c_ = code(blk)
i404 = max(c_.index(f"respond {n} 404") for n in dead)
check("the 404s come before the board routes and the default backend", i404 < c_.index("reverse_proxy @b_second 127.0.0.1:18040 {") < c_.index("reverse_proxy 127.0.0.1:18010 {"), c_)
check("the app block keeps each other board's prefix route and the default backend with the same retry",
      [hp for _a, hp in re.findall(BLOCK, blk)] == ["127.0.0.1:18040"]
      and "\t\treverse_proxy @long 127.0.0.1:18010 {\n\t\t\timport restart_wait\n\t\t}\n\t\treverse_proxy 127.0.0.1:18010 {\n\t\t\timport restart_wait_send\n\t\t}\n" in blk, blk)
check("the global trusted_proxies option still covers the app listener", "trusted_proxies static 127.0.0.1/32 ::1/128" in app and app.index("trusted_proxies") < app.index("http://:"), None)
rc, a2, _ = render(conf("app2.toml", split=f"app_listen_port = {APP}\n"), H)
check("with no other board: the app block has the 404s and the default backend only", rc == 0 and "@b_" not in app_block(a2) and "reverse_proxy 127.0.0.1:18010 {" in app_block(a2), app_block(a2))
rc, outu, err = render(conf("app3.toml", split=f"app_listen_port = {APP}\n"), T / "home3")
check("the rendered Caddyfile has no placeholder left", rc == 0 and not re.search(r"@[A-Z0-9_]+@", outu), (rc, err[-200:]))
BADAPP = {
    "below 1024": "app_listen_port = 80", "above 65535": "app_listen_port = 70000", "negative": "app_listen_port = -5", "a string": 'app_listen_port = "18021"',
    "a boolean": "app_listen_port = true", "a float": "app_listen_port = 18021.5",
    "the main listener's port": "app_listen_port = 18020", "the board's port": "app_listen_port = 18010", "the front door's port": "app_listen_port = 18030",
    "the sign-in service's port": "app_listen_port = 18031", "another board's backend port": "app_listen_port = 18040",
}
for label, line in BADAPP.items():
    rc, out, err = render(conf("badapp.toml", board("second", 18040), split=line + "\n"), H)
    check(f"refused: app_listen_port {label}: nothing rendered, the message names the key", rc != 0 and not out.strip() and "app_listen_port" in err and "Traceback" not in err, (rc, out[:80], err[-300:]))
rc, out = units(conf("badapp2.toml", split="app_listen_port = 18020\n"), H2)
cf_before = cf.read_bytes()
check("units with a refused app_listen_port leaves the installed Caddyfile as it was", cf.read_bytes() == cf_before and "app_listen_port" in out, (rc, out[-300:]))
sys.path.insert(0, STACK)
from stackshot.core import frontdoor_splitter_config as _sp
_s, _ = _sp.parse({"frontdoor_splitter": {"listen_port": 18020, "app_listen_port": 80}, "server": {"port": 18010}})
check("the splitter's start check (blocking) refuses a bad app port too", any("app_listen_port" in w for w in _sp.blocking(_s, {"frontdoor_splitter": {"listen_port": 18020, "app_listen_port": 80}, "server": {"port": 18010}})), None)

# ---------------------------------------------------------------- the steps that read the registry run as the services do
# The splitter's board routes read the board addresses, which can come from the registry database; the database's driver is in the server extra only, so a bare python3 would take the
# last-good copy, then the files. A stand-in `uv` records its call and runs the real python for what follows `python`.
(T / "uvbin").mkdir(); UVLOG = T / "uv.log"
(T / "uvbin/uv").write_text(f'#!/bin/sh\necho "$*" >> {UVLOG}\nwhile [ $# -gt 0 ] && [ "$1" != python ]; do shift; done\nshift\nexec {shutil.which("python3")} "$@"\n'); (T / "uvbin/uv").chmod(0o755)
UVENV = {**ENV, "PATH": f"{T}/uvbin:" + ENV["PATH"], "HOME": str(T / "uvhome")}
def uv_calls(): return UVLOG.read_text().splitlines() if UVLOG.is_file() else []
def render_uv(unit, cfg):
    UVLOG.unlink(missing_ok=True)
    r = subprocess.run([os.path.join(STACK, "install.sh"), "render", unit, "--config", cfg], capture_output=True, text=True, env=UVENV, timeout=120)
    return r.returncode, r.stdout, uv_calls()
want = f"run --project {STACK} --locked --extra server python"
rc, out, calls = render_uv(CADDYUNIT, conf("uv-split.toml", board("second", 18040)))
check("the splitter's Caddyfile renders, and the check of whether a splitter is allowed and its board routes both run through uv with the server extra",
      rc == 0 and handles(out) == [("/second/*", "127.0.0.1:18040")] and len(calls) == 2 and all(c.startswith(want) for c in calls), (rc, calls))
rc, out, calls = render_uv("stackshot.service", conf("uv-server.toml"))
check("a unit that reads no registry renders with one uv call, the read of which front door units the config has, and no more", rc == 0 and len(calls) == 1 and calls[0].startswith(want), (rc, calls))

# ---------------------------------------------------------------- a real Caddy, when there is one, validates the output
if shutil.which("caddy"):
    f = T / "Caddyfile"; f.write_text(two, encoding="utf-8")
    fa = T / "Caddyfile.app"; fa.write_text(app, encoding="utf-8")
    va = subprocess.run(["caddy", "validate", "--config", str(fa), "--adapter", "caddyfile"], capture_output=True, text=True, timeout=120, env={**os.environ, "HOME": str(T / "chome"), "XDG_CONFIG_HOME": str(T / "cx"), "XDG_DATA_HOME": str(T / "cd")})
    check("real Caddy: validates the Caddyfile with the app listener", va.returncode == 0, va.stderr[-600:])
    v = subprocess.run(["caddy", "validate", "--config", str(f), "--adapter", "caddyfile"], capture_output=True, text=True, timeout=120, env={**os.environ, "HOME": str(T / "chome"), "XDG_CONFIG_HOME": str(T / "cx"), "XDG_DATA_HOME": str(T / "cd")})
    check("real Caddy: validates the Caddyfile with two other boards", v.returncode == 0, v.stderr[-600:])
    a = subprocess.run(["caddy", "adapt", "--config", str(f), "--adapter", "caddyfile"], capture_output=True, text=True, timeout=120, env={**os.environ, "HOME": str(T / "chome"), "XDG_CONFIG_HOME": str(T / "cx"), "XDG_DATA_HOME": str(T / "cd")})
    def paths(node):
        """Every route of the adapted JSON that has a `path` matcher: (the path list, the route's text, which holds the proxy's dial address), at any depth."""
        if isinstance(node, dict):
            for m in node.get("match") or []:
                if isinstance(m, dict) and "path" in m: yield m["path"], json.dumps(node.get("handle"))
            for v_ in node.values(): yield from paths(v_)
        elif isinstance(node, list):
            for v_ in node: yield from paths(v_)
    got = list(paths(json.loads(a.stdout))) if a.returncode == 0 else []
    check("real Caddy: each other board's path matcher is its bare address and the address with a slash and more, each to the board's own port",
          ["/ops-room", "/ops-room/*"] in [g[0] for g in got] and ["/third", "/third/*"] in [g[0] for g in got]
          and any(pp == ["/third", "/third/*"] and "18041" in up for pp, up in got) and any(pp == ["/ops-room", "/ops-room/*"] and "18040" in up for pp, up in got), (a.returncode, a.stderr[-300:], got))
    check("real Caddy: no matcher takes `/third*` or `/third` as a bare prefix, so `/thirdfoo` goes to the catch-all", all("/third*" not in pp for pp, _u in got))

    # which request lines the running app block passes to the board: a stub board records them
    import http.client, http.server, socket, threading, time
    reached = []

    class Stub(http.server.BaseHTTPRequestHandler):
        def log_message(self, *a): pass

        def do_GET(self):
            reached.append((self.command, self.path)); self.send_response(200); self.send_header("Content-Length", "0"); self.end_headers()
        do_HEAD = do_POST = do_PUT = do_DELETE = do_PATCH = do_OPTIONS = do_GET

    def free_port():
        with socket.socket() as sk:
            sk.bind(("127.0.0.1", 0)); return sk.getsockname()[1]

    stub = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Stub)
    threading.Thread(target=stub.serve_forever, daemon=True).start()
    front = free_port()
    live = app.replace(f"http://:{APP} ", f"http://:{front} ").replace("http://:18020 ", f"http://:{free_port()} ").replace("127.0.0.1:18010", f"127.0.0.1:{stub.server_address[1]}")
    lf = T / "Caddyfile.live"; lf.write_text(live, encoding="utf-8")
    proc = subprocess.Popen(["caddy", "run", "--config", str(lf), "--adapter", "caddyfile"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                            env={**os.environ, "HOME": str(T / "chome"), "XDG_CONFIG_HOME": str(T / "cx"), "XDG_DATA_HOME": str(T / "cd")})

    def ask(method, path):
        c = http.client.HTTPConnection("127.0.0.1", front, timeout=20)
        try:
            c.request(method, path); r = c.getresponse(); r.read(); return r.status
        finally:
            c.close()

    try:
        for _ in range(200):
            try:
                ask("GET", "/healthz"); break
            except OSError:
                time.sleep(0.05)
        A = "/.well-known/assetlinks.json"
        for method in ("GET", "HEAD"):
            del reached[:]
            st = ask(method, A)
            check(f"real Caddy: {method} {A} reaches the board", st == 200 and reached == [(method, A)], (st, reached))
        del reached[:]
        got = {(m, p): ask(m, p) for m, p in [(m, A) for m in ("POST", "PUT", "PATCH", "DELETE", "OPTIONS")] + [("GET", p) for p in (
            A + "/", A + "/x", "/.well-known", "/.well-known/", "/.well-known/other.json", A.upper(), "/.Well-Known/assetlinks.json", "/.well-known/AssetLinks.json", "/.well-known/%61ssetlinks.json",
            "/%2ewell-known/assetlinks.json", "/.well-known%2Fassetlinks.json", "//.well-known/assetlinks.json", "/.well-known//assetlinks.json", "/.well-known/./assetlinks.json",
            "/x/../.well-known/assetlinks.json", A + "%2F", A + "%3Fx", A + ";x=1", A + ".bak")]}
        stray = [r for r in reached if "well" in r[1].lower() and r[1] != "/.well-known"]      # the bare folder name is no closed path (`/.well-known/*`): it goes to the board, as before
        check("real Caddy: no other method or spelling under /.well-known/ reaches the board", not stray, (stray, got))
    finally:
        proc.terminate(); proc.wait(timeout=30); stub.shutdown(); stub.server_close()
else:
    print("skipped: the real Caddy check (no caddy on PATH)", flush=True)

check("install.sh runs its `uv run` in a private uv environment under the scratch folder, never the shared test one", ENV.get("UV_PROJECT_ENVIRONMENT", "").startswith(str(T) + os.sep), ENV.get("UV_PROJECT_ENVIRONMENT"))
print(("ok" if not fails else "FAILED") + f": splitter boards scenario, {len(ran)} checks" + (f", {len(fails)} failed" if fails else ""), flush=True)
sys.exit(1 if fails else 0)
