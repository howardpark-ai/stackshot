"""Scenario test for the GitHub tokens of one VM (service/vm_github.py, `POST /client/vm-github-tokens`, `client.py vm-github-tokens`) — a real server on a loopback port, a fake GitHub on another, a throwaway
RSA key made with the openssl CLI; no network, no real login, no real key.

Covers: only the delivery key of a VM [vm_github] token_machines names is served (the VM's own machine token, another machine's, the key of a VM of `machine` alone, another member's VM, a jobs-only token of the same VM, a live pass, a session's key shape, the board's connector token, a web sign-in's cookie and bearer and no
header at all are refused, with no call to GitHub); the delivery key is refused on the board, a page, a message, another /client route and /mcp, with or without the config; the route is off (404) until it is configured; with no `delivery` a caller gets 401 or 403; `[web] client_api_under_name` leaves it open to a delivery key alone; a token asks contents:write, pull_requests:write and metadata:read on the
group's `write` repositories and nothing else, and a wider or misspelt group is refused; nothing in the query or body changes what is asked; each token is asked with exactly the listed repositories and
permissions, one per owner; `workflows`, `actions` and `checks` are added, each as the group names it, only for a group an entry of the server's pin file names (its one machine and two or three repositories; one entry a VM, and none counts for another; a missing, writable, linked, wrongly owned or malformed file, or one bad or doubled entry,
refuses those rights alone); a group that cannot be used refuses its own machines alone and is reported as a job alert; and an answer that is wider, names another repository or comes from another account is not served and what was minted is revoked; no token and no key is in a log line, an error or any
file of the server; each mint and refusal is one line naming the machine; the client writes the file 0600, replaced whole, and leaves it as it was on a failure.
A job account's key gets, by job name, exactly what the job table (a file of root's, held to the pin file's rules) gives that job, for at most an hour: another key, VM or job name, a right or repository no job may have, a call from another address, a row without its VM kind, its private-repository statement or its addresses, a table that cannot be used and a token GitHub gives wider or longer are refused, and a job taken out is off at once.

    tests/run-suite vm_github       -> exit 0 / 1"""
import contextlib, http.client, io, json, os, pathlib, re, subprocess, sys, threading, time, urllib.error, urllib.request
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
MODE = {"wider": "", "account": "", "fail": "", "cut": "", "expires": ""}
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
        self._say(201, {"token": tok, "expires_at": MODE["expires"] or "2099-01-01T00:00:00Z", "permissions": perms, "repositories": repos})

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
client.mint("sample-deliver"); client.mint("other-box-deliver"); client.mint("third-box-deliver")
KEY, KEY2, KEY3 = read_token("sample-deliver"), read_token("other-box-deliver"), read_token("third-box-deliver")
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
CONF = {"machine": "builder-vm", "token_machines": ["builder-vm"], "delivery": {"builder-vm": "sample-deliver"}, "group": {"build": GROUP}}


def keys_of(*names):
    """The `delivery` table that gives each of the VMs `names` its key."""
    return {n: "sample-deliver" if n == "builder-vm" else f"{n.removesuffix('-vm')}-deliver" for n in names}


def grouped(**keys):
    """CONF with keys of its one group replaced or added."""
    return {**CONF, "group": {"build": {**GROUP, **keys}}}


def given(*names):
    """CONF where each of `names` is a VM that is given the group."""
    return {**grouped(machines=list(names)), "machine": list(names), "token_machines": list(names), "delivery": keys_of(*names)}


for label, off in (("no token_machines", {k: v for k, v in CONF.items() if k != "token_machines"}), ("an empty token_machines", {**CONF, "token_machines": []}),
                   ("no group and no app", {k: v for k, v in CONF.items() if k != "group"})):
    _cfg.CFG["vm_github"] = off
    for who, tok in (("the machine token", VM), ("the delivery key", KEY)):
        st, text, _h = call(tok)
        check(f"off with {label}: {who} gets none", st == 404 and ASKED == [], (st, text, ASKED))
for label, unkeyed in (("no delivery key", {k: v for k, v in CONF.items() if k != "delivery"}), ("an empty delivery", {**CONF, "delivery": {}})):
    _cfg.CFG["vm_github"] = unkeyed
    for who, tok, want in (("nobody", None, 401), ("the machine token", VM, 403), ("the delivery key", KEY, 403)):
        st, text, _h = call(tok)
        check(f"with {label}: {who} gets {want}", st == want and "ghs_" not in text and ASKED == [], (st, text, ASKED))
_cfg.CFG["vm_github"] = dict(CONF); lines()

# ---- who is refused
for name, tok, want, who, hdr in (("no header", None, 401, "none", None), ("the VM's own machine token", VM, 403, "builder-vm", None), ("another machine's token", OTHER, 403, "other-box", None), ("another member's VM", MEMBER, None, None, None),
                                  ("the VM's jobs-only token", JOBS, 401, "none", None), ("a live pass", PASS, 401, "none", None), ("a session's key", "ssk_" + "k" * 43, 401, "none", None),
                                  ("the connector token", PORTAL, 401, "none", None), ("a web sign-in bearer", "ya29." + "g" * 60, 401, "none", None),
                                  ("a web sign-in cookie", None, 401, "none", {"Cookie": "stackshot_session=" + "c" * 43}), ("the token in the query", None, 401, "none", None)):
    path = "/client/vm-github-tokens" + (f"?token={KEY}" if name == "the token in the query" else "")
    st, text, _h = call(tok, path=path, headers=hdr)
    said = lines()
    if name == "another member's VM":      # refused either as nobody (the member has no such board) or as another machine
        check(f"refused: {name}", st in (401, 403) and len(said) == 1 and "refused" in said[0], (st, said))
    else:
        check(f"refused: {name}", st == want and said == [f"vm-github: machine={who} " + ("refused: not a delivery key" if want == 403 else "refused: not a machine token")], (st, said))
    check(f"refused: {name} gets no token", "ghs_" not in text, text)
check("no refusal asked GitHub", ASKED == [], ASKED)


# ---- the delivery key is refused on everything but its own routes
def reach(token, method, path):
    req = urllib.request.Request(URL + path, data=b"{}" if method == "POST" else None, method=method, headers={"Authorization": "Bearer " + token, "Content-Type": "application/json"})
    with contextlib.redirect_stderr(LOG):
        try:
            with urllib.request.urlopen(req, timeout=60) as r: return r.status, r.read().decode()
        except urllib.error.HTTPError as e: return e.code, e.read().decode()


CLOSED = "not open to a VM's delivery key"
ELSEWHERE = (("the board", "GET", "/"), ("the board's list", "GET", "/board"), ("a page", "GET", "/agents"), ("a message", "POST", "/client/message"), ("another client write", "POST", "/client/poll"),
             ("another client read", "GET", "/client/whoami"), ("an item read", "GET", "/client/items/1"), ("a declared client write", "POST", "/client/for-you/seen"), ("MCP", "POST", "/mcp"),
             ("the key sign-in", "POST", "/keys/pass"), ("a route nobody wrote yet", "POST", "/client/added-later"), ("another method on the token route", "GET", "/client/vm-github-tokens"))
for label, conf in (("", CONF), (" with no [vm_github]", None)):
    _cfg.CFG["vm_github"] = dict(conf) if conf else {}
    for name, method, path in ELSEWHERE:
        lines()
        st, text = reach(KEY, method, path); said = lines()
        check(f"the delivery key is refused on {name}{label}", st == 403 and CLOSED in text and said == ["vm-github: machine=sample-deliver refused: a delivery key calls its own routes alone"], (st, text[:200], said))
_cfg.CFG["vm_github"] = dict(CONF)
st, text = reach(VM, "GET", "/client/whoami")
check("control: the machine token is not held to the delivery key's routes", CLOSED not in text, (st, text[:200]))
lines()


def reach_twice(first, second, path):
    conn = http.client.HTTPConnection(URL.removeprefix("http://"), timeout=60)
    with contextlib.redirect_stderr(LOG):
        try:
            conn.putrequest("POST", path)
            for token in (first, second): conn.putheader("Authorization", "Bearer " + token)
            conn.putheader("Content-Length", "2"); conn.endheaders(b"{}")
            r = conn.getresponse()
            return r.status, r.read().decode()
        finally:
            conn.close()


for name, first, second in (("the machine token before a delivery key", VM, KEY), ("a delivery key before the machine token", KEY, VM)):
    st, text = reach_twice(first, second, "/client/vm-github-tokens")
    check(f"two Authorization headers are refused: {name}", st == 403 and CLOSED in text, (st, text[:200]))
lines()

# ---- the mint, with a caller that tries to widen it
wide = json.dumps({"repositories": ["acme/secret"], "permissions": {"administration": "write"}, "write": ["acme/notes"], "machine": "other-box", "owner": "evil"}).encode()
st, text, hdr = call(KEY, path="/client/vm-github-tokens?repositories=secret&permissions=administration&owner=evil", body=wide)
doc = json.loads(text)
check("the VM is served", st == 200 and sorted(doc["tokens"]) == ["acme", "acme-org"], (st, text))
check("no-store", hdr.get("cache-control") == "no-store", hdr)
posts = {p: b for m, p, b in ASKED if m == "POST"}
W = {"contents": "write", "pull_requests": "write", "metadata": "read"}
check("asked of GitHub: exactly one owner's repositories, contents, pull requests and metadata", posts.get("/app/installations/11/access_tokens") == {"repositories": ["site", "app"], "permissions": W}, posts)
check("asked of GitHub: exactly the other's", posts.get("/app/installations/22/access_tokens") == {"repositories": ["notes", "tools"], "permissions": W}, posts)
entry = doc["tokens"]["acme-org"]
check("the entry", entry == {"token": MINTED[0 if MINTED[0].endswith("_acme-org") else 1], "expires_at": 4070908800, "repositories": ["acme-org/app", "acme-org/site"], "permissions": W}, entry)
said = lines()
check("a mint is one line naming the machine and the repositories", len(said) == 1 and said[0].startswith("vm-github: machine=sample-deliver minted for ") and "acme/tools" in said[0], said)
check("the line holds no token", "ghs_" not in said[0], said)
st2, text2, _h = call(KEY)
check("nothing is cached: a second fetch mints anew", st2 == 200 and len(MINTED) == 4 and json.loads(text2)["tokens"]["acme-org"]["token"] != entry["token"], MINTED)
lines()

# ---- GitHub gives something else, or less
for label, key, value, want in (("wider permissions", "wider", "permissions", 502), ("another repository", "wider", "repositories", 502), ("another account", "account", "stranger", 502), ("the second owner fails", "fail", "acme-org", 502)):
    MODE[key] = value; before, gone = len(MINTED), len(REVOKED)
    st, text, _h = call(KEY)
    said = lines()
    check(f"{label}: nothing served", st == want and "ghs_" not in text and "must not travel" not in text, (st, text))
    check(f"{label}: what was minted is revoked", REVOKED[gone:] == MINTED[before:], (MINTED[before:], REVOKED[gone:]))
    check(f"{label}: one line, no token", len(said) == 1 and "machine=sample-deliver failed: " in said[0] and "ghs_" not in said[0] and "must not travel" not in said[0], said)
    MODE[key] = ""

# the second owner's answer is wider, and GitHub's answer to every revocation is cut off: each token is still revoked
MODE["wider"], MODE["cut"] = "acme-org", "yes"; before, gone = len(MINTED), len(REVOKED)
st, text, _h = call(KEY); said = lines()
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
    st, text, _h = call(KEY)
finally:
    _svc._checked = real
said = lines()
check("an unexpected error: 500, nothing served", st == 500 and "ghs_" not in text and "leaky-text-marker" not in text, (st, text))
check("an unexpected error: the earlier tokens are revoked", len(MINTED) - before == 2 and REVOKED[gone:] == MINTED[before:], (MINTED[before:], REVOKED[gone:]))
check("an unexpected error: the line holds its type, never its text", said == ["vm-github: machine=sample-deliver failed: RuntimeError"], said)

# ---- a read-only standby copy mints nothing
before = len(ASKED)
_ro._reload_for_test(True)
try:
    st, text, _h = call(KEY)
finally:
    _ro._reload_for_test(False)
check("standby: 503, GitHub not asked", st == 503 and text == _ro.REFUSAL and len(ASKED) == before, (st, text, ASKED[before:]))
lines()

# ---- a list of machines: each listed one is served, and no other, a part of a name included
_cfg.CFG["vm_github"] = given("builder-vm", "other-box")
for name, tok in (("first", KEY), ("second", KEY2)):
    st, text, _h = call(tok); said = lines()
    check(f"a list: the {name} machine is served", st == 200 and "ghs_" in text and len(said) == 1, (st, said))
for label, listed in (("a list without it", ["builder-vm", "second-vm"]), ("a longer name", ["builder-vm", "other-box-2"])):
    _cfg.CFG["vm_github"] = given(*listed); before = len(ASKED)
    st, text, _h = call(KEY2)
    check(f"{label}: 403, GitHub not asked", st == 403 and len(ASKED) == before, (st, text))
lines()

# ---- a VM of `machine` that token_machines leaves out gets none; a listed one in no group gets none
two = ["builder-vm", "other-box"]
for label, conf, why in (("a VM of machine alone", {**CONF, "machine": two}, "refused: not a token machine"), ("a token machine in no group", {**CONF, "machine": two, "token_machines": two}, "refused: given no repository")):
    _cfg.CFG["vm_github"] = {**conf, "delivery": keys_of("builder-vm", "other-box")}; before = len(ASKED)
    st, text, _h = call(KEY2); said = lines()
    check(f"{label}: 403, GitHub not asked, one line", st == 403 and "ghs_" not in text and len(ASKED) == before and said == [f"vm-github: machine=other-box-deliver {why}"], (st, text, said))

# ---- under [web] client_api_under_name the VM's token is held to its routes, this one not among them; the delivery key is served as before
web_was = _cfg.CFG.get("web")
_cfg.CFG["web"] = {**(web_was or {}), "client_api_under_name": True}
_cfg.CFG["vm_github"] = {**CONF, "machine": two}
st, text, _h = call(KEY); said = lines()
check("held: the delivery key is served", st == 200 and "ghs_" in text and len(said) == 1, (st, said))
before = len(ASKED)
st, text, _h = call(VM)
refusal = LOG.getvalue(); lines()
check("held: the VM's machine token is refused at the gate, with a line", st == 403 and "board token" in text and len(ASKED) == before and "member refused: post /client/" in refusal, (st, text, refusal))
_cfg.CFG["web"] = web_was if web_was is not None else {}
_cfg.CFG["vm_github"] = dict(CONF)

# ---- a token that names a member who is no admin is refused, though [vm_github] names it
before, held = len(ASKED), _scope.restricted
_scope.restricted = lambda who: who == _scope.MACHINE + "sample-deliver"
try:
    st, text, _h = call(KEY)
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
for label, conf in (("a repository in read", grouped(read=["third/x"])), *((f"a wider permission ({p})", grouped(permissions={"contents": "write", p: "write"})) for p in ("administration", "organization_administration")),
                    ("a workflows level other than write", grouped(permissions={"contents": "write", "workflows": "read"})),
                    *((f"{p} = {level}", grouped(permissions={"contents": "write", p: level})) for p, level in (("members", "read"), ("checks", "write"), ("actions", "read"))),
                    ("pull requests without contents", grouped(permissions={"pull_requests": "write"})),
                    ("a wider metadata", grouped(permissions={"contents": "write", "metadata": "write"})), ("a misspelt level", grouped(permissions={"contents": "wrote"})),
                    ("a misspelt permission", grouped(permissions={"content": "write"})), ("no permissions", grouped(permissions=None)), ("a misspelt group key", grouped(permisions={})),
                    ("a repo that is no owner/name", grouped(write=["stackshot"])), ("no app.json", grouped(app_dir=str(T / "nowhere"))), ("an owner with no installation", grouped(write=["third/x"])),
                    ("a token machine that machine does not name", {**CONF, "machine": "other-box"}),
                    ("the machine token as the delivery key", {**CONF, "delivery": {"builder-vm": "builder-vm"}}),
                    ("a delivery key of another ending", {**CONF, "delivery": {"builder-vm": "builder-vm-key"}}),
                    ("one delivery key for two VMs", {**given("builder-vm", "other-box"), "delivery": {"builder-vm": "sample-deliver", "other-box": "sample-deliver"}}),
                    ("the lists outside a group", {"machine": "builder-vm", "token_machines": ["builder-vm"], "delivery": {"builder-vm": "sample-deliver"}, "app_dir": str(APP), "write": ["acme-org/app"]})):
    _cfg.CFG["vm_github"] = conf; before = len(MINTED)
    st, text, _h = call(KEY); said = lines()
    check(f"{label}: 503, nothing minted", st == 503 and len(MINTED) == before and len(said) == 1, (st, text, said))
_cfg.CFG["vm_github"] = dict(CONF)
good = (APP / "app.private-key.pem").read_text()
(APP / "app.private-key.pem").write_text("-----BEGIN PRIVATE KEY-----\nnot-a-key-marker\n-----END PRIVATE KEY-----\n")
st, text, _h = call(KEY); said = lines()
check("a key openssl cannot use: an error that holds none of it", st == 502 and "not-a-key-marker" not in text + said[0], (st, text, said))
(APP / "app.private-key.pem").write_text(good)

held = [p for p in T.rglob("*") if p.is_file() and APP not in p.parents and any(s in p.read_bytes().decode("utf-8", "replace") for s in [*MINTED, *KEY_LINES])]
check("no file of the server holds a token or the key", held == [], held)

# ---- `workflows`, `actions` and `checks`, for the groups the pin file names and no other
check("the pin's place is fixed", (str(_svc.PIN), _svc.PIN_OWNER, str(_svc.PIN_TOP)) == ("/etc/stackshot-vm-github/workflows-pin.toml", 0, "/"), (_svc.PIN, _svc.PIN_OWNER))
real_pin = (_svc.PIN, _svc.PIN_OWNER, _svc.PIN_TOP)
PINDIR = T / "etc"; PINDIR.mkdir(); PINDIR.chmod(0o755)
_svc.PIN, _svc.PIN_OWNER, _svc.PIN_TOP = PINDIR / "pin.toml", os.getuid(), T
TWO = ["acme-org/site", "acme/notes"]
PINNED = 'machine = "builder-vm"\ndelivery = "sample-deliver"\nwrite = ["Acme-Org/site", "acme/notes"]\n'
WF = {"contents": "write", "workflows": "write"}
WITH = {**W, "workflows": "write"}


def pin(text=PINNED, mode=0o644):
    _svc.PIN.unlink(missing_ok=True)
    if text is not None:
        _svc.PIN.write_text(text); _svc.PIN.chmod(mode)


def asked_with(conf, token=KEY):
    """(status, the permissions of each token asked of GitHub, the server's lines)."""
    _cfg.CFG["vm_github"] = conf; before = len(ASKED); lines()
    st, _text, _h = call(token)
    return st, [b["permissions"] for m, _p, b in ASKED[before:] if m == "POST"], lines()


def refused_workflows(label, conf=None, token=KEY, n=2, right="workflows"):
    st, perms, said = asked_with(conf or grouped(permissions=WF, write=TWO), token)
    check(f"{right} refused: {label}", st == 200 and perms == [W] * n and any(f"{right} refused" in ln for ln in said), (st, perms, said))


pin()
st, perms, said = asked_with(grouped(permissions=WF, write=TWO))
check("the pinned machine with its two repositories gets workflows", st == 200 and perms == [WITH, WITH] and len(said) == 1, (st, perms, said))
st, perms, _said = asked_with(grouped(write=TWO))
check("without the workflows line, the three permissions exactly", st == 200 and perms == [W, W], (st, perms))
MODE["wider"] = "permissions"
st, perms, _said = asked_with(grouped(write=TWO))
check("an answer wider than asked is still not served", st == 502, st)
MODE["wider"] = ""
other = {**CONF, "machine": "other-box", "token_machines": ["other-box"], "delivery": keys_of("other-box"), "group": {"build": {**GROUP, "machines": ["other-box"], "permissions": WF, "write": TWO}}}
refused_workflows("another machine", other, KEY2)
refused_workflows("a second machine in the group", {**given("builder-vm", "other-box"), "group": {"build": {**GROUP, "machines": two, "permissions": WF, "write": TWO}}})
refused_workflows("a third repository", grouped(permissions=WF, write=[*TWO, "acme/tools"]))
refused_workflows("another repository in place of one", grouped(permissions=WF, write=["acme-org/site", "acme/tools"]))
refused_workflows("one of the two alone", grouped(permissions=WF, write=TWO[:1]), n=1)
# the config points the pinned machine's delivery at another client: that client is served, without workflows
retarget = {**grouped(permissions=WF, write=TWO), "delivery": {"builder-vm": "other-box-deliver"}}
refused_workflows("delivery retargeted to another client", retarget, KEY2)
pin(PINNED.replace('delivery = "sample-deliver"\n', ""))
refused_workflows("a pin that names no client")
pin(PINNED.replace("sample-deliver", "Sample-Deliver"))
refused_workflows("a client name of another case")
pin()
st, perms, _said = asked_with(grouped(permissions=WF, write=TWO), VM)
check("the pinned machine's own token is given nothing", st == 403 and perms == [], (st, perms))
for label, text, mode in (("no file", None, 0), ("writable by group", PINNED, 0o664), ("writable by others", PINNED, 0o646), ("mode 600", PINNED, 0o600), ("not TOML", "machine =", 0o644),
                          ("another key", PINNED + 'also = "x"\n', 0o644), ("write is no list", 'machine = "builder-vm"\ndelivery = "sample-deliver"\nwrite = "acme/notes"\n', 0o644)):
    pin(text, mode)
    refused_workflows(label)
pin()
_svc.PIN_OWNER = 0      # as in production: the file is the server account's own, so it could write it
refused_workflows("a file the server account can write (it is not root's)")
_svc.PIN_OWNER = os.getuid()
for mode in (0o775, 0o757):
    PINDIR.chmod(mode); refused_workflows(f"a folder of mode {mode:o}")
PINDIR.chmod(0o755)
_svc.PIN.rename(PINDIR / "real.toml"); _svc.PIN.symlink_to(PINDIR / "real.toml")
refused_workflows("a link to the file")
_svc.PIN.unlink(); (PINDIR / "real.toml").rename(_svc.PIN)
(T / "linked").symlink_to(PINDIR); _svc.PIN = T / "linked/pin.toml"
refused_workflows("a link to a folder")
_svc.PIN = PINDIR / "pin.toml"; _svc.PIN.unlink(); os.mkfifo(_svc.PIN, 0o644)
refused_workflows("a pipe")
_svc.PIN.unlink()

# the run rights, and a pin of three repositories
THREE = [*TWO, "acme/tools"]
PINNED3 = PINNED.replace('"acme/notes"]', '"acme/notes", "acme/tools"]')
RUN = {**WF, "actions": "write", "checks": "read"}
pin(PINNED3)
st, perms, said = asked_with(grouped(permissions=RUN, write=THREE))
check("the pinned group with three repositories gets all three rights", st == 200 and perms == [{**W, "workflows": "write", "actions": "write", "checks": "read"}] * 2 and len(said) == 1, (st, perms, said))
st, perms, said = asked_with(grouped(permissions={"contents": "write", "actions": "write"}, write=THREE))
check("a group naming only actions gets that one", st == 200 and perms == [{**W, "actions": "write"}] * 2 and len(said) == 1, (st, perms, said))
st, perms, said = asked_with(grouped(write=THREE))
check("a pinned group naming no extra right gets none, and no line", st == 200 and perms == [W, W] and len(said) == 1, (st, perms, said))
for right, level in (("actions", "write"), ("checks", "read")):
    refused_workflows("another VM's group", {**other, "group": {"build": {**GROUP, "machines": ["other-box"], "permissions": {"contents": "write", right: level}, "write": THREE}}}, KEY2, right=right)
refused_workflows("a repository that is not in the pin", grouped(permissions=RUN, write=[*TWO, "acme-org/app"]), right="workflows, actions, checks")
for p, level in (("administration", "write"), ("members", "read"), ("organization_administration", "read"), ("checks", "write"), ("actions", "read")):
    st, perms, said = asked_with(grouped(permissions={**RUN, p: level}, write=THREE))
    check(f"the pinned group with {p} = {level}: 503, nothing asked", st == 503 and perms == [] and len(said) == 1, (st, perms, said))
pin(PINNED3.replace('"acme/tools"]', '"acme/tools", "acme-org/app"]'))
refused_workflows("a pin of four repositories", grouped(permissions=RUN, write=GROUP["write"]), right="workflows, actions, checks")
for label, named in (("one repository", ["acme-org/site"]), ("one repository twice, in another case", ["acme-org/site", "Acme-Org/Site"])):
    pin(PINNED.replace('["Acme-Org/site", "acme/notes"]', json.dumps(named)))
    refused_workflows(f"a pin and group of {label}", grouped(permissions=RUN, write=named), n=1, right="workflows, actions, checks")
pin()
st, perms, _said = asked_with(grouped(permissions=RUN, write=TWO))
check("a pin of two repositories still serves all three rights", st == 200 and perms == [{**W, "workflows": "write", "actions": "write", "checks": "read"}] * 2, (st, perms))

# one [[pin]] table a VM
OTHERS = ["acme-org/app", "acme/tools"]
EVERY = "workflows, actions, checks"


def entry_text(machine, delivery, write):
    return f'[[pin]]\nmachine = "{machine}"\ndelivery = "{delivery}"\nwrite = {json.dumps(write)}\n'


def fleet(first=TWO, second=OTHERS):
    """Three VMs, each with a group of its own."""
    groups = {"build": {**GROUP, "permissions": RUN, "write": first}, "spare": {**GROUP, "machines": ["other-box"], "permissions": WF, "write": second},
              "third": {**GROUP, "machines": ["third-box"], "permissions": WF, "write": TWO}}
    return {**given("builder-vm", "other-box", "third-box"), "group": groups}


FIRST, SECOND = entry_text("builder-vm", "sample-deliver", TWO), entry_text("other-box", "other-box-deliver", OTHERS)
pin(FIRST + SECOND)
st, perms, said = asked_with(fleet())
check("the first of two pinned machines gets its own rights", st == 200 and perms == [{**W, "workflows": "write", "actions": "write", "checks": "read"}] * 2 and len(said) == 1, (st, perms, said))
st, perms, said = asked_with(fleet(), KEY2)
check("the second gets its own", st == 200 and perms == [WITH, WITH] and len(said) == 1, (st, perms, said))
refused_workflows("a third machine that is not pinned", fleet(), KEY3)
refused_workflows("the other entry's repositories", fleet(first=OTHERS), right=EVERY)
refused_workflows("the other entry's repositories, second machine", fleet(second=TWO), KEY2)
pin(FIRST + entry_text("other-box", "other-box-deliver", TWO))
st, perms, said = asked_with(fleet(second=TWO), KEY2)
check("two entries may share repositories", st == 200 and perms == [WITH, WITH] and len(said) == 1, (st, perms, said))
for label, text in (("a machine pinned twice", FIRST + SECOND + entry_text("builder-vm", "third-box-deliver", TWO)),
                    ("a delivery key pinned twice", FIRST + SECOND + entry_text("third-box", "sample-deliver", TWO)),
                    ("an entry that lacks a key", FIRST + SECOND + '[[pin]]\nmachine = "third-box"\ndelivery = "third-box-deliver"\n'),
                    ("an entry with another key", FIRST + SECOND + entry_text("third-box", "third-box-deliver", TWO) + 'also = "x"\n'),
                    ("an entry of a wrong type", FIRST + SECOND + '[[pin]]\nmachine = ["third-box"]\ndelivery = "third-box-deliver"\nwrite = []\n'),
                    ("both forms", PINNED + FIRST + SECOND),
                    ("an empty list", "pin = []\n"),
                    ("a file over the size read", FIRST + SECOND + "#" * 4096 + "\n")):
    pin(text)
    refused_workflows(label, fleet(), right=EVERY)
    refused_workflows(label, fleet(), KEY2)
_svc.PIN.unlink()
_svc.PIN, _svc.PIN_OWNER, _svc.PIN_TOP = real_pin

# ---- a group that cannot be used refuses its own machines, and no other
spoiled = {**GROUP, "machines": ["other-box"], "permissions": {"contents": "write", "administration": "write"}}
both = {**given("builder-vm", "other-box"), "group": {"build": GROUP, "spare": spoiled}}
for label, conf, key, want in (("the other machine", both, KEY, 200), ("its own machine", both, KEY2, 503),
                               ("a machine of a good and a bad group", {**both, "group": {"build": GROUP, "spare": {**spoiled, "machines": two}}}, KEY, 503),
                               ("machines written as one name", {**both, "group": {"build": GROUP, "spare": {**GROUP, "machines": "other-box"}}}, KEY2, 503),
                               ("beside an entry that is no table", {**both, "group": {"build": GROUP, "spare": "x"}}, KEY, 200),
                               ("in two groups of one account", {**both, "group": {"build": {**GROUP, "machines": two}, "spare": GROUP}}, KEY, 503),
                               ("beside one in two groups", {**both, "group": {"build": {**GROUP, "machines": two}, "spare": GROUP}}, KEY2, 200),
                               ("a group table that is no table", {**both, "group": "x"}, KEY, 503)):
    st, _perms, said = asked_with(conf, key)
    check(f"a bad group: {label}: {want}", st == want and len(said) == 1, (st, said))

# ---- and is reported as the service's job alert, closed once it can be used
from stackshot.service import job_alert as _jobalert


def looked():
    with contextlib.redirect_stderr(LOG):
        _svc.alert_tick()
    return lines()


_cfg.CFG["vm_github"] = both
said = looked()
check("the alert call itself: with nowhere to file, it says so", any("vm-github-group.spare: no alert: " in ln for ln in said) and not any("tick not run" in ln for ln in said), said)
posted = []


def post(what):
    def take(machine, body):
        keys = ("unit", "host", "time", "project") if what == "failed" else ("unit", "host", "time")
        _got, bad = _jobalert._jobalert_check(body, keys)
        posted.append((what, body["unit"], bad))
        return bad or (200, {})
    return take


kept = (_jobalert._jobalert_failed_post, _jobalert._jobalert_ok_post)
_jobalert._jobalert_failed_post, _jobalert._jobalert_ok_post = post("failed"), post("ok")
_svc._TOLD.clear()
try:
    looked()
    check("the bad group alone is reported", sorted(posted) == [("failed", "vm-github-group.spare", None), ("ok", "vm-github-config", None), ("ok", "vm-github-group.build", None)], posted)
    posted.clear(); looked()
    check("said once, not at every look", posted == [], posted)
    _cfg.CFG["vm_github"] = {**both, "group": {"build": GROUP, "spare": {**GROUP, "machines": ["other-box"]}}}
    looked()
    check("a group put right closes its alert", posted == [("ok", "vm-github-group.spare", None)], posted)
    posted.clear(); _cfg.CFG["vm_github"] = {**both, "group": "x"}
    looked()
    check("a table that cannot be read is reported", posted == [("failed", "vm-github-config", None)], posted)
finally:
    _jobalert._jobalert_failed_post, _jobalert._jobalert_ok_post = kept
_cfg.CFG["vm_github"] = dict(CONF); lines()

# ---- the delivery key's one read: is `release` auto
PROFILE = T / "autonomy.toml"
_cfg.CFG.setdefault("paths", {})["autonomy"] = str(PROFILE)
ME = "/client/vm-release-autonomy"


def profile(level, person=None):
    PROFILE.write_text(f'[person."{person or _cfg.owner()}"]\nrelease = "{level}"\n')


def auto(token=KEY, **kw):
    lines()
    st, text, hdr = call(token, path=ME, **kw)
    said = [ln for ln in LOG.getvalue().splitlines() if ln.startswith("vm-autonomy: ")]
    LOG.seek(0); LOG.truncate()
    return st, json.loads(text), said, hdr


_cfg.CFG["vm_github"] = dict(CONF)
profile("auto")
st, doc, said, hdr = auto()
check("release auto: the delivery key reads true, unkept, in one line", (st, doc) == (200, {"release_auto": True}) and hdr.get("cache-control") == "no-store" and said == ["vm-autonomy: machine=sample-deliver read: release_auto=true"], (st, doc, said))
for level in ("when-told", "ask-first", "hand-on", "AUTO", "yes"):
    profile(level)
    check(f"release {level}: false", auto()[:2] == (200, {"release_auto": False}), auto()[:2])
for label, write in (("a file that does not parse", lambda: PROFILE.write_text("[person")), ("no file", lambda: PROFILE.unlink()), ("no table for the person", lambda: profile("auto", "Nobody Known"))):
    write()
    check(f"{label}: false", auto()[:2] == (200, {"release_auto": False}), auto()[:2])
profile("auto")
for name, tok, want in (("no token", None, 401), ("the VM's own machine token", VM, 403), ("another machine's token", OTHER, 403), ("another VM's key", KEY2, 403), ("a live pass", PASS, 401), ("the connector token", PORTAL, 401)):
    st, doc, _s, _h = auto(tok)
    check(f"the read refuses {name}", st == want and "release_auto" not in doc, (st, doc))
reg = json.loads((T / "secrets/clients.json").read_text())
reg["builder-vm"]["member"] = "Someone Else"
(T / "secrets/clients.json").write_text(json.dumps(reg))
st, doc, _s, _h = auto()
check("a VM that records someone who is no member of this board: refused", st == 503 and "release_auto" not in doc, (st, doc))
del reg["builder-vm"]["member"]
(T / "secrets/clients.json").write_text(json.dumps(reg))
_cfg.CFG["vm_github"] = {}
check("the read is off where the token route is off", auto()[0] == 404)
_cfg.CFG["vm_github"] = dict(CONF); lines()
check("another method on it is refused to the delivery key", reach(KEY, "GET", ME)[0] == 403)
lines()


# ---- the client
def fetch(token, *argv):
    pathlib.Path(client.TOKEN).write_text(token + "\n")
    out, err = io.StringIO(), io.StringIO()
    os.environ["STACKSHOT_URL"] = URL
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        rc = client.main(["client.py", "vm-github-tokens", *argv])
    return rc, out.getvalue() + err.getvalue()


dest = T / "vm/github-tokens.json"
rc, said = fetch(KEY, "--out", str(dest))
data = json.loads(dest.read_text())
check("the client writes the file", rc == 0 and sorted(data) == ["tokens"] and data["tokens"]["acme-org"]["token"] == MINTED[-1 if MINTED[-1].endswith("_acme-org") else -2], (rc, said))
check("0600, folder 0700", dest.stat().st_mode & 0o777 == 0o600 and dest.parent.stat().st_mode & 0o777 == 0o700, oct(dest.stat().st_mode))
check("the client prints no token", "ghs_" not in said, said)
dest.chmod(0o644); first = dest.stat().st_ino
rc, said = fetch(KEY, "--out", str(dest))
check("replaced whole, 0600 again, no temporary left", rc == 0 and dest.stat().st_ino != first and dest.stat().st_mode & 0o777 == 0o600 and [p.name for p in dest.parent.iterdir()] == [dest.name], said)
kept = dest.read_bytes()
for name, tok in (("the VM's machine token", VM), ("another machine's token", OTHER)):
    rc, said = fetch(tok, "--out", str(dest))
    check(f"a refusal of {name} leaves the file and says why", rc == 1 and dest.read_bytes() == kept and "[403]" in said, (rc, said))
rc, said = fetch(KEY)
check("the default place is the secrets folder", rc == 0 and (T / "secrets/github-tokens.json").stat().st_mode & 0o777 == 0o600, said)

# ---- a job account's key: by job name, what the job table gives that job and nothing else
client.mint("check-vmjob"); client.mint("other-vmjob")
JOB, JOB2 = read_token("check-vmjob"), read_token("other-vmjob")
JOBDIR = T / "jobs-etc"; JOBDIR.mkdir(); JOBDIR.chmod(0o755)
real_jobs = (_svc.JOBS, _svc.PIN_OWNER, _svc.PIN_TOP)
check("the job table's place is fixed", str(_svc.JOBS) == "/etc/stackshot-vm-github/jobs.toml", _svc.JOBS)
_svc.JOBS, _svc.PIN_OWNER, _svc.PIN_TOP = JOBDIR / "jobs.toml", os.getuid(), T
HOME_ADDR = "192.0.2.10"      # the address the rows name; the test connects from loopback and says it as the proxy in front would, in X-Forwarded-For
ENTRY = {"vm": "builder-vm", "vm_kind": "review", "private_rules_or_skills": "none", "key": "check-vmjob", "addresses": [HOME_ADDR], "app_dir": str(APP), "repos": ["acme-org/site"], "permissions": {"contents": "read", "statuses": "write"}}
RIGHTS = {"contents": "read", "statuses": "write", "metadata": "read"}
JOBCONF = {"machine": two, "token_machines": two}      # no group and no delivery: a job needs neither


def table(jobs=None, top=None, mode=0o644):
    """Write the job table: `jobs` = {name: entry}, `top` = the keys above them."""
    head = {"withheld": ["acme/rules"], "review_vm": "builder-vm"} if top is None else top
    text = "".join(f"{k} = {json.dumps(v)}\n" for k, v in head.items())
    for name, entry in ({"example-job": ENTRY} if jobs is None else jobs).items():
        text += f"[job.{name}]\n" + "".join(f"{k} = " + ("{ " + ", ".join(f"{a} = {json.dumps(b)}" for a, b in v.items()) + " }" if isinstance(v, dict) else json.dumps(v)) + "\n" for k, v in entry.items())
    _svc.JOBS.unlink(missing_ok=True); _svc.JOBS.write_text(text); _svc.JOBS.chmod(mode)


def ask(token=JOB, job="example-job", body=None, lives=3600, sent=None):
    """(status, text, the server's lines, what was asked of GitHub)."""
    MODE["expires"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() + lives))
    lines(); before = len(ASKED)
    try:
        st, text, _h = call(token, body=json.dumps({"job": job}).encode() if body is None else body, headers={"X-Forwarded-For": HOME_ADDR} if sent is None else sent)
    finally:
        MODE["expires"] = ""
    return st, text, lines(), ASKED[before:]


def refused_job(label, want, **kw):
    st, text, said, asked = ask(**kw)
    check(f"job refused: {label}", st == want and "ghs_" not in text and asked == [] and len(said) == 1 and "refused" in said[0], (st, text, said, asked))


_cfg.CFG["vm_github"] = dict(JOBCONF)
table()
st, text, said, asked = ask()
doc = json.loads(text)
check("job: the named account is served", st == 200 and list(doc["tokens"]) == ["acme-org"] and doc["tokens"]["acme-org"]["permissions"] == RIGHTS, (st, text))
check("job: GitHub is asked exactly the job's repositories and rights", [b for m, _p, b in asked if m == "POST"] == [{"repositories": ["site"], "permissions": RIGHTS}], asked)
check("job: one line naming job, account, repositories and rights, no token", said == ["vm-github: job=example-job account=check-vmjob granted: repos=acme-org/site rights=contents:read,metadata:read,statuses:write"], said)

refused_job("another account's key", 403, token=JOB2)
refused_job("the right key from another address", 403, sent={"X-Forwarded-For": "192.0.2.11"})
refused_job("the job's address written by the caller before the one the proxy saw", 403, sent={"X-Forwarded-For": f"{HOME_ADDR}, 192.0.2.11"})
refused_job("the job's address in another header", 403, sent={"X-Real-IP": HOME_ADDR, "Forwarded": f"for={HOME_ADDR}"})
refused_job("no address but loopback", 403, sent={})
refused_job("a job the table does not have", 403, job="nothing")
refused_job("a body with no job", 400, body=b"{}")
refused_job("a body with more than the job", 400, body=json.dumps({"job": "example-job", "repos": ["acme/notes"]}).encode())
refused_job("a body that is no JSON", 400, body=b"job")
refused_job("an oversized body", 400, body=json.dumps({"job": "example-job"}).encode() + b" " * 5000)
refused_job("a job name that is no name", 400, job="a b\nvm-github: forged")
for name, method, path in ELSEWHERE:
    lines()
    st, text = reach(JOB, method, path); said = lines()
    check(f"the job key is refused on {name}", st == 403 and "job account's key" in text and said == ["vm-github: account=check-vmjob refused: a job key calls its own routes alone"], (st, text[:200], said))
st, text = reach(JOB, "POST", "/client/vm-release-autonomy")
check("the job key is refused the delivery key's read", st == 403 and "job account's key" in text, (st, text))
_cfg.CFG["web"] = {**(web_was or {}), "client_api_under_name": True}
st, text, _said, _asked = ask()
check("job: served under client_api_under_name", st == 200, (st, text))
_cfg.CFG["web"] = web_was if web_was is not None else {}

# the delivery key is served as before, whatever job its body names
_cfg.CFG["vm_github"] = {**CONF, "machine": two, "token_machines": two}
st, text, said, asked = ask(token=KEY)
check("job: a delivery key that names a job gets its own group's tokens", st == 200 and sorted(json.loads(text)["tokens"]) == ["acme", "acme-org"] and "machine=sample-deliver minted for " in said[0], (st, text, said))
st, text, said, asked = ask(token=VM)
check("job: the VM's machine token is given nothing by naming a job", st == 403 and asked == [] and said == ["vm-github: machine=builder-vm refused: not a delivery key"], (st, text, said))

_cfg.CFG["vm_github"] = {"machine": two, "token_machines": ["other-box"]}
refused_job("a VM that token_machines leaves out", 403)
_cfg.CFG["vm_github"] = {"machine": two}
refused_job("no token_machines", 404)
_cfg.CFG["vm_github"] = dict(JOBCONF)

table({})
refused_job("a job taken out of the table is off at once", 403)

for label, change, want in (("workflows", {"permissions": {"workflows": "write"}}, 503), ("administration", {"permissions": {"administration": "read"}}, 503),
                            ("a secrets right", {"permissions": {"secrets": "read"}}, 503), ("an organization right", {"permissions": {"organization_administration": "read"}}, 503),
                            ("checks write", {"permissions": {"checks": "write"}}, 503), ("statuses read", {"permissions": {"statuses": "read"}}, 503),
                            ("members", {"permissions": {"members": "read"}}, 503), ("metadata write", {"permissions": {"metadata": "write"}}, 503),
                            ("a right that is not listed", {"permissions": {"environments": "read"}}, 503),
                            ("statuses on another VM", {"vm": "other-box"}, 503), ("a level that is neither", {"permissions": {"contents": "admin"}}, 503),
                            ("no rights", {"permissions": {}}, 503), ("a withheld repository", {"repos": ["acme-org/site", "Acme/Rules"]}, 503),
                            ("a repository that is no owner/name", {"repos": ["site"]}, 503), ("an unknown key", {"also": "x"}, 503),
                            ("a kind that is neither", {"vm_kind": "other"}, 503), ("statuses for the writing kind", {"vm_kind": "writing"}, 503),
                            ("a private statement that is not none", {"private_rules_or_skills": "some"}, 503),
                            ("a loopback address", {"addresses": ["127.0.0.1"]}, 503), ("a mapped loopback address", {"addresses": ["::ffff:127.0.0.1"]}, 503),
                            ("an address range", {"addresses": ["192.0.2.0/24"]}, 503), ("no address", {"addresses": []}, 503)):
    table({"example-job": {**ENTRY, **change}})
    refused_job(label, want)
for mark in ("vm_kind", "private_rules_or_skills", "addresses"):
    table({"example-job": {k: v for k, v in ENTRY.items() if k != mark}})
    refused_job(f"a row without {mark}", 503)
table({"example-job": ENTRY, "second": {**ENTRY, "vm": "other-box", "permissions": {"contents": "read"}}})
refused_job("one key written for two VMs", 503)

for label, kw in (("writable by group", {"mode": 0o664}), ("writable by others", {"mode": 0o646}), ("an unknown top key", {"top": {"withheld": [], "also": "x"}}), ("no withheld list", {"top": {}})):
    table(**kw)
    refused_job(f"a table that is {label}" if "mode" in kw else f"a table with {label}", 503)
table(); _svc.PIN_OWNER = 0
refused_job("a table that is not root's", 503)
_svc.PIN_OWNER = os.getuid()
table(); JOBDIR.chmod(0o777)
refused_job("a table in a folder others can write", 503)
JOBDIR.chmod(0o755)
_svc.JOBS.write_text("job =")
refused_job("a table that is not TOML", 503)
_svc.JOBS.write_text("#" * (_svc.JOBS_MAX + 1))
refused_job("a table over the size limit", 503)
_svc.JOBS.unlink()
refused_job("no table", 503)

table()
for label, mode, lives in (("wider rights", "permissions", 3600), ("another repository", "repositories", 3600), ("a life over an hour", "", 7200)):
    MODE["wider"] = mode; gone, made = len(REVOKED), len(MINTED)
    st, text, said, _asked = ask(lives=lives)
    MODE["wider"] = ""
    check(f"job: {label}: not served, revoked, one line", st == 502 and "ghs_" not in text and len(MINTED) == made + 1 and REVOKED[gone:] == MINTED[made:] and len(said) == 1 and "job=example-job account=check-vmjob refused: " in said[0] and "ghs_" not in said[0], (st, text, said))

_svc.JOBS, _svc.PIN_OWNER, _svc.PIN_TOP = real_jobs
_cfg.CFG["vm_github"] = dict(CONF); lines()

sock_server.should_exit = True; thread.join(10); gh.shutdown()
print(f"{len(ran) - len(fails)}/{len(ran)} ok")
sys.exit(1 if fails else 0)
