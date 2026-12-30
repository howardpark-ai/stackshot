"""Scenario test for the GitHub tokens of one VM (service/vm_github.py, `POST /client/vm-github-tokens`, `client.py vm-github-tokens`) — a real server on a loopback port, a fake GitHub on another, a throwaway
RSA key made with the openssl CLI; no network, no real login, no real key.

Covers: only a machine token [vm_github] token_machines names is served (another machine's, a VM of `machine` alone, another member's VM, a jobs-only token of the same VM, a live pass, a session's key shape, the board's connector token, a web sign-in's cookie and bearer and no
header at all are refused, with no call to GitHub); the route is off (404) until it is configured; `[web] client_api_under_name` leaves it open to a token machine alone; a token asks contents:write and metadata:read on the
group's `write` repositories and nothing else, and a wider or misspelt group is refused; nothing in the query or body changes what is asked; each token is asked with exactly the listed repositories and
permissions, one per owner, and an answer that is wider, names another repository or comes from another account is not served and what was minted is revoked; no token and no key is in a log line, an error or any
file of the server; each mint and refusal is one line naming the machine; the client writes the file 0600, replaced whole, and leaves it as it was on a failure.

    tests/run-suite vm_github       -> exit 0 / 1"""
import contextlib, io, json, os, pathlib, re, subprocess, sys, threading, time, urllib.error, urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
sys.path.insert(0, SCR); sys.path.insert(0, STACK)
import _scratch, _instance, _form_pass, _env
tmp = _scratch.mkdtemp(prefix="vmgithub-"); T = pathlib.Path(tmp)
fails = []; ran = []


def check(name, cond, got=None):
    ran.append(name)
    if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:500]}" if got is not None else ""))


# ---- the fake GitHub
ASKED: list = []            # (method, path, body)
REVOKED: list = []
MINTED: list = []
MODE = {"wider": "", "account": "", "fail": "", "cut": ""}
INSTALLS = {11: "acme-org", 22: "acme"}


class GH(BaseHTTPRequestHandler):
    def log_message(self, *a): pass

    def _say(self, code, doc):
        raw = json.dumps(doc).encode()
        self.send_response(code); self.send_header("Content-Length", str(len(raw))); self.end_headers(); self.wfile.write(raw)

    def _go(self):
        body = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"null")
        ASKED.append((self.command, self.path, body))
        bearer = self.headers.get("Authorization", "").removeprefix("Bearer ")
        if self.command == "DELETE":
            REVOKED.append(bearer)
            if not MODE["cut"]:
                return self._say(200, {})
            self.send_response(200); self.send_header("Content-Length", "100"); self.end_headers(); self.wfile.write(b"{")      # fewer bytes than promised, then the connection closes
            return None
        iid = int(re.search(r"/installations/(\d+)", self.path)[1])
        if self.command == "GET":
            return self._say(200, {"account": {"login": MODE["account"] or INSTALLS[iid]}})
        owner = INSTALLS[iid]
        if MODE["fail"] == owner:
            return self._say(422, {"message": "a text of GitHub's that must not travel"})
        tok = f"ghs_fake_{len(MINTED) + 1}_{owner}"
        MINTED.append(tok)
        repos = [{"full_name": f"{owner}/{n}"} for n in body["repositories"]]
        perms = dict(body["permissions"])
        if MODE["wider"] == "permissions" or MODE["wider"] == owner: perms["administration"] = "write"
        if MODE["wider"] == "repositories": repos.append({"full_name": f"{owner}/extra"})
        self._say(201, {"token": tok, "expires_at": "2099-01-01T00:00:00Z", "permissions": perms, "repositories": repos})

    do_GET = do_POST = do_DELETE = _go


gh = ThreadingHTTPServer(("127.0.0.1", 0), GH); threading.Thread(target=gh.serve_forever, daemon=True).start()

# ---- the instance
APP = T / "app"; APP.mkdir()
subprocess.run(["openssl", "genrsa", "-out", str(APP / "app.private-key.pem"), "2048"], check=True, capture_output=True)
KEY_LINES = [ln for ln in (APP / "app.private-key.pem").read_text().splitlines() if "-----" not in ln]
(APP / "app.json").write_text(json.dumps({"app_id": 4242, "installations": {"acme-org": 11, "acme": 22}}))

toml = _instance.apply(_instance.base_toml(), owner=True)
toml, n = re.subn(r'(?m)^api_url = "[^"]*"', f'api_url = "http://127.0.0.1:{gh.server_address[1]}"', toml); assert n == 1
_env.write(tmp, toml, rulebook=False, rules=False, timezone=None)
HOME = T / "home"; HOME.mkdir()
PORTAL = "portal-token-" + "p" * 40
os.environ.update(HOME=str(HOME), STACKSHOT_PORTAL_TOKEN=PORTAL)
for k in ("STACKSHOT_URL", "STACKSHOT_CLIENT_PASS", "BOARD_MCP_CONFIG"): os.environ.pop(k, None)
for d in ("store", "state", "secrets", "fleet"): (T / d).mkdir()

import uvicorn
from stackshot.core import config as _cfg
from stackshot.web import server
from stackshot.core import readonly as _ro
from stackshot.service import member_scope as _scope, vm_github as _svc
from stackshot.fleet import client

check("the shipped example leaves the route off", _cfg.get("vm_github", "machine") == "" and _cfg.get("vm_github", "write") == [])

sock_server = uvicorn.Server(uvicorn.Config(server.mcp.http_app(), host="127.0.0.1", port=0, log_level="critical"))
thread = threading.Thread(target=sock_server.run, daemon=True); thread.start()
for _ in range(400):
    if sock_server.started: break
    time.sleep(0.05)
assert sock_server.started
URL = f"http://127.0.0.1:{sock_server.servers[0].sockets[0].getsockname()[1]}"


def read_token(name):
    return (T / "secrets/client-tokens" / f"{name}.token").read_text().strip()


client.mint("builder-vm"); client.mint("other-box"); client.mint("member-vm", member="Someone Else")
VM, OTHER, MEMBER = read_token("builder-vm"), read_token("other-box"), read_token("member-vm")
JOBS = "jobs-only-" + "j" * 40
reg = json.loads((T / "secrets/clients.json").read_text())
reg["builder-vm-jobs"] = {"sha256": __import__("hashlib").sha256(JOBS.encode()).hexdigest(), "jobs_only": True}
(T / "secrets/clients.json").write_text(json.dumps(reg))
PASS, _ = _form_pass.issue("sala")

LOG = io.StringIO()      # everything the server says on stderr while the calls below run


def call(token=None, path="/client/vm-github-tokens", body=b"{}", headers=None):
    h = {"Content-Type": "application/json", **({"Authorization": "Bearer " + token} if token else {}), **(headers or {})}
    req = urllib.request.Request(URL + path, data=body, method="POST", headers=h)
    with contextlib.redirect_stderr(LOG):
        try:
            with urllib.request.urlopen(req, timeout=60) as r: return r.status, r.read().decode(), dict(r.headers)
        except urllib.error.HTTPError as e: return e.code, e.read().decode(), dict(e.headers)


def lines():
    out = [ln for ln in LOG.getvalue().splitlines() if ln.startswith("vm-github: ")]
    LOG.seek(0); LOG.truncate()
    return out


# ---- off unless configured
for name, tok, want in (("the VM", VM, ["vm-github: machine=builder-vm refused: the route is off"]), ("nobody", None, [])):
    st, _b, _h = call(tok); said = lines()
    check(f"unconfigured: {name} gets 404", st == 404, st)
    check(f"unconfigured: {name}'s lines", said == want, said)
check("unconfigured: GitHub is not asked", ASKED == [], ASKED)

GROUP = {"machines": ["builder-vm"], "app_dir": str(APP), "permissions": {"contents": "write"}, "write": ["acme-org/site", "acme-org/app", "acme/notes", "acme/tools"]}
CONF = {"machine": "builder-vm", "token_machines": ["builder-vm"], "group": {"build": GROUP}}


def grouped(**keys):
    """CONF with keys of its one group replaced or added."""
    return {**CONF, "group": {"build": {**GROUP, **keys}}}


def given(*names):
    """CONF where each of `names` is a VM that is given the group."""
    return {**grouped(machines=list(names)), "machine": list(names), "token_machines": list(names)}


for label, off in (("no token_machines", {"machine": "builder-vm", "group": CONF["group"]}), ("an empty token_machines", {**CONF, "token_machines": []}),
                   ("no group and no app", {"machine": "builder-vm", "token_machines": ["builder-vm"]})):
    _cfg.CFG["vm_github"] = off
    st, _b, _h = call(VM)
    check(f"off with {label}", st == 404 and ASKED == [], (st, ASKED))
_cfg.CFG["vm_github"] = dict(CONF); lines()

# ---- who is refused
for name, tok, want, who, hdr in (("no header", None, 401, "none", None), ("another machine's token", OTHER, 403, "other-box", None), ("another member's VM", MEMBER, None, None, None),
                                  ("the VM's jobs-only token", JOBS, 401, "none", None), ("a live pass", PASS, 401, "none", None), ("a session's key", "ssk_" + "k" * 43, 401, "none", None),
                                  ("the connector token", PORTAL, 401, "none", None), ("a web sign-in bearer", "ya29." + "g" * 60, 401, "none", None),
                                  ("a web sign-in cookie", None, 401, "none", {"Cookie": "stackshot_session=" + "c" * 43}), ("the token in the query", None, 401, "none", None)):
    path = "/client/vm-github-tokens" + (f"?token={VM}" if name == "the token in the query" else "")
    st, text, _h = call(tok, path=path, headers=hdr)
    said = lines()
    if name == "another member's VM":      # refused either as nobody (the member has no such board) or as another machine
        check(f"refused: {name}", st in (401, 403) and len(said) == 1 and "refused" in said[0], (st, said))
    else:
        check(f"refused: {name}", st == want and said == [f"vm-github: machine={who} " + ("refused: not a token machine" if want == 403 else "refused: not a machine token")], (st, said))
    check(f"refused: {name} gets no token", "ghs_" not in text, text)
check("no refusal asked GitHub", ASKED == [], ASKED)

# ---- the mint, with a caller that tries to widen it
wide = json.dumps({"repositories": ["acme/secret"], "permissions": {"administration": "write"}, "write": ["acme/notes"], "machine": "other-box", "owner": "evil"}).encode()
st, text, hdr = call(VM, path="/client/vm-github-tokens?repositories=secret&permissions=administration&owner=evil", body=wide)
doc = json.loads(text)
check("the VM is served", st == 200 and sorted(doc["tokens"]) == ["acme", "acme-org"], (st, text))
check("no-store", hdr.get("cache-control") == "no-store", hdr)
posts = {p: b for m, p, b in ASKED if m == "POST"}
W = {"contents": "write", "metadata": "read"}
check("asked of GitHub: exactly one owner's repositories, contents and metadata", posts.get("/app/installations/11/access_tokens") == {"repositories": ["site", "app"], "permissions": W}, posts)
check("asked of GitHub: exactly the other's", posts.get("/app/installations/22/access_tokens") == {"repositories": ["notes", "tools"], "permissions": W}, posts)
entry = doc["tokens"]["acme-org"]
check("the entry", entry == {"token": MINTED[0 if MINTED[0].endswith("_acme-org") else 1], "expires_at": 4070908800, "repositories": ["acme-org/app", "acme-org/site"], "permissions": W}, entry)
said = lines()
check("a mint is one line naming the machine and the repositories", len(said) == 1 and said[0].startswith("vm-github: machine=builder-vm minted for ") and "acme/tools" in said[0], said)
check("the line holds no token", "ghs_" not in said[0], said)
st2, text2, _h = call(VM)
check("nothing is cached: a second fetch mints anew", st2 == 200 and len(MINTED) == 4 and json.loads(text2)["tokens"]["acme-org"]["token"] != entry["token"], MINTED)
lines()

# ---- GitHub gives something else, or less
for label, key, value, want in (("wider permissions", "wider", "permissions", 502), ("another repository", "wider", "repositories", 502), ("another account", "account", "stranger", 502), ("the second owner fails", "fail", "acme-org", 502)):
    MODE[key] = value; before, gone = len(MINTED), len(REVOKED)
    st, text, _h = call(VM)
    said = lines()
    check(f"{label}: nothing served", st == want and "ghs_" not in text and "must not travel" not in text, (st, text))
    check(f"{label}: what was minted is revoked", REVOKED[gone:] == MINTED[before:], (MINTED[before:], REVOKED[gone:]))
    check(f"{label}: one line, no token", len(said) == 1 and "machine=builder-vm failed: " in said[0] and "ghs_" not in said[0] and "must not travel" not in said[0], said)
    MODE[key] = ""

# the second owner's answer is wider, and GitHub's answer to every revocation is cut off: each token is still revoked
MODE["wider"], MODE["cut"] = "acme-org", "yes"; before, gone = len(MINTED), len(REVOKED)
st, text, _h = call(VM); said = lines()
check("a cut revocation: 502, nothing served", st == 502 and "ghs_" not in text, (st, text))
check("a cut revocation does not stop the others", len(MINTED) - before == 2 and REVOKED[gone:] == MINTED[before:], (MINTED[before:], REVOKED[gone:]))
check("a cut revocation: each said, no token", sum("could not be revoked" in ln for ln in said) == 2 and "ghs_" not in "".join(said), said)
MODE["wider"], MODE["cut"] = "", ""

# an unexpected error (no Failed) after the tokens were made: each is revoked, and the line says its type alone
real = _svc._checked


def broken(owner, perms, names, got):
    if owner == "acme-org":
        raise RuntimeError("leaky-text-marker " + got["token"])
    return real(owner, perms, names, got)


before, gone = len(MINTED), len(REVOKED)
_svc._checked = broken
try:
    st, text, _h = call(VM)
finally:
    _svc._checked = real
said = lines()
check("an unexpected error: 500, nothing served", st == 500 and "ghs_" not in text and "leaky-text-marker" not in text, (st, text))
check("an unexpected error: the earlier tokens are revoked", len(MINTED) - before == 2 and REVOKED[gone:] == MINTED[before:], (MINTED[before:], REVOKED[gone:]))
check("an unexpected error: the line holds its type, never its text", said == ["vm-github: machine=builder-vm failed: RuntimeError"], said)

# ---- a read-only standby copy mints nothing
before = len(ASKED)
_ro._reload_for_test(True)
try:
    st, text, _h = call(VM)
finally:
    _ro._reload_for_test(False)
check("standby: 503, GitHub not asked", st == 503 and text == _ro.REFUSAL and len(ASKED) == before, (st, text, ASKED[before:]))
lines()

# ---- a list of machines: each listed one is served, and no other, a part of a name included
_cfg.CFG["vm_github"] = given("builder-vm", "other-box")
for name, tok in (("first", VM), ("second", OTHER)):
    st, text, _h = call(tok); said = lines()
    check(f"a list: the {name} machine is served", st == 200 and "ghs_" in text and len(said) == 1, (st, said))
for label, listed in (("a list without it", ["builder-vm", "second-vm"]), ("a longer name", ["builder-vm", "other-box-2"])):
    _cfg.CFG["vm_github"] = given(*listed); before = len(ASKED)
    st, text, _h = call(OTHER)
    check(f"{label}: 403, GitHub not asked", st == 403 and len(ASKED) == before, (st, text))
lines()

# ---- a VM of `machine` that token_machines leaves out gets none; a listed one in no group gets none
two = ["builder-vm", "other-box"]
for label, conf, why in (("a VM of machine alone", {**CONF, "machine": two}, "refused: not a token machine"), ("a token machine in no group", {**CONF, "machine": two, "token_machines": two}, "refused: given no repository")):
    _cfg.CFG["vm_github"] = conf; before = len(ASKED)
    st, text, _h = call(OTHER); said = lines()
    check(f"{label}: 403, GitHub not asked, one line", st == 403 and "ghs_" not in text and len(ASKED) == before and said == [f"vm-github: machine=other-box {why}"], (st, text, said))

# ---- under [web] client_api_under_name the VM's token is held to its routes: this one is open to a token machine alone
web_was = _cfg.CFG.get("web")
_cfg.CFG["web"] = {**(web_was or {}), "client_api_under_name": True}
_cfg.CFG["vm_github"] = {**CONF, "machine": two}
st, text, _h = call(VM); said = lines()
check("held: a token machine is served", st == 200 and "ghs_" in text and len(said) == 1, (st, said))
before = len(ASKED)
st, text, _h = call(OTHER)
refusal = LOG.getvalue(); lines()
check("held: a VM of machine alone is refused at the gate, with a line", st == 403 and "board token" in text and len(ASKED) == before and "member refused: post /client/" in refusal, (st, text, refusal))
_cfg.CFG["web"] = web_was if web_was is not None else {}
_cfg.CFG["vm_github"] = dict(CONF)

# ---- a token that names a member who is no admin is refused, though [vm_github] names it
before, held = len(ASKED), _scope.restricted
_scope.restricted = lambda who: who == _scope.MACHINE + "builder-vm"
try:
    st, text, _h = call(VM)
finally:
    _scope.restricted = held
check("a held member's token: 403, GitHub not asked", st == 403 and "ghs_" not in text and len(ASKED) == before, (st, text, ASKED[before:]))
lines()

# ---- a table in an included base does not count
(T / "base.toml").write_text(f'[vm_github]\nmachine = "builder-vm"\ntoken_machines = ["builder-vm"]\napp_dir = "{APP}"\nwrite = ["acme-org/app"]\n')
(T / "board.toml").write_text('include = "base.toml"\n')
loaded = _cfg.load(T / "board.toml")
kept, _cfg.CFG = _cfg.CFG, loaded
try:
    check("a base's table leaves the route off", _svc.machines() == (), loaded.get("vm_github"))
    check("a base's table is said in one line", [n for n in _cfg.notes() if "vm_github" in n] == ["[vm_github] in the included base is not read: only the board's own config file counts"], _cfg.notes())
finally:
    _cfg.CFG = kept
(T / "board.toml").write_text(f'include = "base.toml"\n[vm_github]\nmachine = "own-vm"\napp_dir = "{APP}"\nread = ["acme/notes"]\n')
own = _cfg.load(T / "board.toml")["vm_github"]
check("the board's own table counts, with nothing of the base's", own == {"machine": "own-vm", "app_dir": str(APP), "read": ["acme/notes"]}, own)

# ---- a config or a key that cannot be used
for label, conf in (("a repository in read", grouped(read=["third/x"])), ("a wider permission", grouped(permissions={"contents": "write", "pull_requests": "write"})),
                    ("a wider metadata", grouped(permissions={"contents": "write", "metadata": "write"})), ("a misspelt level", grouped(permissions={"contents": "wrote"})),
                    ("a misspelt permission", grouped(permissions={"content": "write"})), ("no permissions", grouped(permissions=None)), ("a misspelt group key", grouped(permisions={})),
                    ("a repo that is no owner/name", grouped(write=["stackshot"])), ("no app.json", grouped(app_dir=str(T / "nowhere"))), ("an owner with no installation", grouped(write=["third/x"])),
                    ("a token machine that machine does not name", {**CONF, "machine": "other-box"}),
                    ("the lists outside a group", {"machine": "builder-vm", "token_machines": ["builder-vm"], "app_dir": str(APP), "write": ["acme-org/app"]})):
    _cfg.CFG["vm_github"] = conf; before = len(MINTED)
    st, text, _h = call(VM); said = lines()
    check(f"{label}: 503, nothing minted", st == 503 and len(MINTED) == before and len(said) == 1, (st, text, said))
_cfg.CFG["vm_github"] = dict(CONF)
good = (APP / "app.private-key.pem").read_text()
(APP / "app.private-key.pem").write_text("-----BEGIN PRIVATE KEY-----\nnot-a-key-marker\n-----END PRIVATE KEY-----\n")
st, text, _h = call(VM); said = lines()
check("a key openssl cannot use: an error that holds none of it", st == 502 and "not-a-key-marker" not in text + said[0], (st, text, said))
(APP / "app.private-key.pem").write_text(good)

held = [p for p in T.rglob("*") if p.is_file() and APP not in p.parents and any(s in p.read_bytes().decode("utf-8", "replace") for s in [*MINTED, *KEY_LINES])]
check("no file of the server holds a token or the key", held == [], held)


# ---- the client
def fetch(token, *argv):
    pathlib.Path(client.TOKEN).write_text(token + "\n")
    out, err = io.StringIO(), io.StringIO()
    os.environ["STACKSHOT_URL"] = URL
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        rc = client.main(["client.py", "vm-github-tokens", *argv])
    return rc, out.getvalue() + err.getvalue()


dest = T / "vm/github-tokens.json"
rc, said = fetch(VM, "--out", str(dest))
data = json.loads(dest.read_text())
check("the client writes the file", rc == 0 and sorted(data) == ["tokens"] and data["tokens"]["acme-org"]["token"] == MINTED[-1 if MINTED[-1].endswith("_acme-org") else -2], (rc, said))
check("0600, folder 0700", dest.stat().st_mode & 0o777 == 0o600 and dest.parent.stat().st_mode & 0o777 == 0o700, oct(dest.stat().st_mode))
check("the client prints no token", "ghs_" not in said, said)
dest.chmod(0o644); first = dest.stat().st_ino
rc, said = fetch(VM, "--out", str(dest))
check("replaced whole, 0600 again, no temporary left", rc == 0 and dest.stat().st_ino != first and dest.stat().st_mode & 0o777 == 0o600 and [p.name for p in dest.parent.iterdir()] == [dest.name], said)
kept = dest.read_bytes()
rc, said = fetch(OTHER, "--out", str(dest))
check("a refusal leaves the file and says why", rc == 1 and dest.read_bytes() == kept and "[403]" in said, (rc, said))
rc, said = fetch(VM)
check("the default place is the secrets folder", rc == 0 and (T / "secrets/github-tokens.json").stat().st_mode & 0o777 == 0o600, said)

sock_server.should_exit = True; thread.join(10); gh.shutdown()
print(f"{len(ran) - len(fails)}/{len(ran)} ok")
sys.exit(1 if fails else 0)
