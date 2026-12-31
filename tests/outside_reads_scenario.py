"""Scenario test for the client API's reads and writes of what jobs used to take from the server's folders (service/outside_reads.py) — fixture data, no live store, no network.

Covers: each read answers what the file holds; message and routing rows carry no text; the event feed's positions; the item lock probe while the lock is held; a person's autonomy levels; keys-approve, client-mint and delivery-points
through fleet/client.py's own command line against a served app; the refusals (no token, a wrong token, a member's token, an unmarked token on the two access writes, a shared or several-member board in
either member order, the instance-wide reads without an admin's token, a taken name, the server's own name, a read-only standby) and the access log line of each refused approve or mint.

    tests/run-suite outside_reads        -> exit 0 / 1"""
import os, sys
SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
sys.path.insert(0, SCR)
import contextlib, copy, fcntl, io, json, logging, pathlib, re, socket, stat, subprocess, threading, time
import _scratch, _instance, _form_pass, _env
sys.path.insert(0, STACK)

tmp = _scratch.mkdtemp(prefix="outsidereads-"); T = pathlib.Path(tmp)
toml = _instance.apply(_instance.base_toml(), owner=True)
toml, n = re.subn(r'(?m)^kind = "shared"', 'kind = "personal"', toml); assert n == 1
_env.write(tmp, toml, transcripts=("no-such-root",), rulebook=False)
(T / "RULES.md").write_text("# rules\n", encoding="utf-8")
os.environ.update(HOME=tmp)
for name in ("STACKSHOT_URL", "STACKSHOT_CLIENT_PASS", "STACKSHOT_READ_ONLY"): os.environ.pop(name, None)
for d in ("store/a", "fleet/a", "brain/projects", "state/routing", "state/site", "state/anchor-hub", "state/clients/fleet/a", "secrets"): (T / d).mkdir(parents=True)
(T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "testbox", "claude": "1.0.0"}))
now0 = time.time()
(T / "store/next-id").write_text("900"); (T / "store/projects.json").write_text(json.dumps({"pages": {}}))
ITEM = {"id": "1", "subject": "the thing is shipped", "status": "completed", "created": now0 - 7200, "updated": now0 - 600,
        "metadata": {"outcome": "done", "project": "projects/x", "merged_seen": ["acme/app#5"], "live_seen": [], "released_told": ["merged acme/app#6"],
                     "timeline": [{"by": "stackshot", "at": now0 - 900, "text": "PR acme/app#5 live 10:00 (release r1)"}, {"by": "stackshot", "at": now0 - 800, "text": "PR #9 live 10:05 (release r1)"}]}}
(T / "store/a/1.json").write_text(json.dumps(ITEM))
(T / "store/anchors.json").write_text(json.dumps({"projects/x": [{"url": "https://github.com/acme/app/pull/7", "items": ["a1"]}]}))
for cmd in (["init", "-q"], ["add", "-A"], ["-c", "user.name=t", "-c", "user.email=t@example.test", "commit", "-qm", "x"]):
    subprocess.run(["git", "-C", f"{tmp}/store", *cmd], check=True, env={**os.environ, "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1"})
EVENTS = b'{"ts": "2026-12-01T00:00:00Z", "n": 1}\n{"ts": "2026-12-02T00:00:00Z", "n": 2}\n'
(T / "state/events.jsonl").write_bytes(EVENTS)
(T / "state/messages.jsonl").write_text("".join(json.dumps(r) + "\n" for r in (
    {"t": "2026-12-01T00:00:00+00:00", "from": "a-main", "to": "b-main", "outcome": "delivered", "text": "SECRETBODY one"},
    {"t": "2026-12-03T00:00:00+00:00", "from": "b-main", "to": "a-main", "outcome": "held", "text": "SECRETBODY two"})) + "not json\n")
(T / "state/site/versions.json").write_text(json.dumps({"packages": [{"name": "p", "latest": "1"}]}))
(T / "state/anchor-hub/status.json").write_text("{broken")
(T / "state/clients/fleet/a/machine.json").write_text(json.dumps({"fleet": "testbox"}))
(T / "state/clients/advertised-commit").write_text("abc123\n")
(T / "state/clients/state.json").write_text(json.dumps({"machines": {"box-far": {"fleet": "testbox", "puller": "2026-12-01T09:00:00+09:00", "facts": {}}}, "sessions": {}}))

fails: list = []; ran: list = []
def check(name, cond, got=None):
    ran.append(name)
    if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:600]}" if got is not None else ""))
logging.disable(logging.INFO)

from starlette.testclient import TestClient
from stackshot.core import access_log as _access
from stackshot.core import autonomy as _autonomy
from stackshot.core import config as _cfg
from stackshot.router import routing as _routing
from stackshot.service import released_live as _rlive
from stackshot.core import members as _members
from stackshot.core import readonly as _ro
from stackshot.fleet import caller_keys as _keys
from stackshot.fleet import client
from stackshot.service import outside_reads as _outside
from stackshot.web import server

LOG: list = []
_event, _refusal = _access.event, _access.refusal
_access.event = lambda name, outcome="ok", **kw: (LOG.append((name, outcome, kw)), _event(name, outcome, **kw))[1]
_access.refusal = lambda name, outcome="refused", **kw: (LOG.append((name, outcome, kw)), _refusal(name, outcome, **kw))[1]
ADMIN = _members.first().name
# the routing log as its writer writes it: `ts` is epoch seconds
T1, T3 = 1796083200.0, 1796256000.0      # 2026-12-01 and 2026-12-03, 00:00 UTC
_routing.record("projects/x", kind="comment", to="a-main", text="SECRETBODY three", ts=T1)
_routing.record("projects/x", kind="board", to="b-main", text="SECRETBODY four", ts=T3)
_rlive._OWN_REPO[:] = ["acme/own"]      # this checkout's repository, whatever the copy the suite runs in has as origin
token = lambda *a, **kw: pathlib.Path(client.mint(*a, **kw)).read_text().strip()
PLAIN, OPS = token("box-far"), token("box-ops", member=ADMIN, operations=True)
MARKED = token("box-marked", member=ADMIN)

# a pending caller key, as `POST /keys/enroll` keeps it
import base64
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
pub = base64.urlsafe_b64encode(Ed25519PrivateKey.generate().public_key().public_bytes_raw()).rstrip(b"=").decode()
FP = _keys.fingerprint(pub)
pathlib.Path(_keys._pending_path()).write_text(json.dumps({FP: {"public_key": pub, "sender": "alpha-main", "label": "a test key", "enrolled": "2026-12-01T09:00:00+09:00", "enrolled_at": now0}}))

app = server.mcp.http_app()
with TestClient(app) as web:
    H = lambda t: {"Authorization": "Bearer " + t}
    def get(what, key="", tok=PLAIN):
        return web.get(f"/client/{what}", params={"key": key} if key else {}, headers=H(tok) if tok else {})
    def post(what, body, tok=OPS):
        return web.post(f"/client/{what}", json=body, headers=H(tok) if tok else {})

    # ---- refusals
    for what in _outside.READS:
        check(f"{what}: no token is 401", get(what, tok="").status_code == 401)
        check(f"{what}: a wrong token is 401", get(what, tok="x" * 43).status_code == 401)
    from stackshot.service import member_scope as _scope
    _restricted = _scope.restricted
    _scope.restricted = lambda who: who == _scope.MACHINE + "box-marked" or _restricted(who)
    for what in _outside.READS:
        r = get(what, tok=MARKED)
        check(f"{what}: a held member's token is 403", r.status_code == 403, (r.status_code, r.text[:100]))
    for what, body in (("keys-approve", {"prefix": FP[:12]}), ("client-mint", {"name": "box-new"}), ("delivery-points", {"points": {}})):
        r = post(what, body, MARKED)
        check(f"{what}: a held member's token is 403", r.status_code == 403, (r.status_code, r.text[:100]))
    _scope.restricted = _restricted
    for what in ("brains", "boards"):
        r = get(what)
        check(f"{what}: a token that names no member is 403", r.status_code == 403, (r.status_code, r.text[:100]))
    for what, body in (("keys-approve", {"prefix": FP[:12]}), ("client-mint", {"name": "box-new"})):
        for label, tok in (("an unmarked token", PLAIN), ("a member token without the operations mark", MARKED)):
            r = post(what, body, tok)
            check(f"{what}: {label} is 403", r.status_code == 403, (r.status_code, r.text))
        check(f"{what}: no token is 401", post(what, body, "").status_code == 401)
    def logged(**want):
        """The written access log lines that have all of `want`."""
        lines = [json.loads(x) for p in sorted((T / "state/access").glob("*.jsonl")) for x in p.read_text().splitlines()]
        return [x for x in lines if all(x.get(k) == v for k, v in want.items())]

    @contextlib.contextmanager
    def board(kind, *people):
        """The running config as a board of `kind` with these members."""
        old = _cfg.CFG
        new = copy.deepcopy(old)
        new["members"], new["board"]["kind"] = list(people), kind
        _cfg.CFG = new
        try:
            yield
        finally:
            _cfg.CFG = old

    OWN = {**_cfg.CFG["members"][0], "admin": True}
    PAT = {"name": "Pat", "emails": ["pat@example.com"]}
    held = token("box-pat", member="Pat")
    access = (("keys-approve", {"prefix": FP[:12]}), ("client-mint", {"name": "box-new"}))
    for label, kind, people in (("a shared board", "shared", (OWN,)), ("a board of two, the admin first", "personal", (OWN, PAT)),
                                ("a board of two, the admin second", "personal", (PAT, OWN))):
        with board(kind, *people):
            for what, body in access:
                r = post(what, body)
                check(f"{what}: refused on {label}", r.status_code == 403, (r.status_code, r.text))
    with board("personal", PAT):
        for what, body in access:
            check(f"{what}: refused on a personal board of another member alone", post(what, body).status_code in (401, 403))      # the admin's token has no such board: refused at sign-in
    with board("personal", OWN, PAT):
        for what, body in access:
            r = post(what, {**body, "sender": "someone-else"}, held)
            check(f"{what}: a held member's write is 403 and logged", r.status_code == 403 and logged(tool=what, reason="held_member", actor="machine:box-pat"), (r.status_code, r.text))
    check("nothing was approved or minted by a refused call", FP in json.loads(pathlib.Path(_keys._pending_path()).read_text()) and "box-new" not in client._clients())
    for what, body in access:
        before_n = len(logged(tool=what, reason="not_admin_token", actor="machine:box-far"))
        post(what, body, PLAIN); post(what, body, PLAIN)
        check(f"{what}: every refused call has its own log line", len(logged(tool=what, reason="not_admin_token", actor="machine:box-far")) == before_n + 2)

    # ---- reads
    r = get("keys-list")
    check("keys-list: the command line's lines and the agent keys", r.status_code == 200 and r.json() == {"keys": _keys.listing(), "agents": []} and "pending" in r.text, r.text)
    head = get("events")
    ino = os.stat(T / "state/events.jsonl").st_ino
    check("events: with no position only the header, at the end", head.content == f"{ino} {len(EVENTS)} {len(EVENTS)}\n".encode(), head.content)
    cut = EVENTS.index(b"\n") + 1
    check("events: from the saved offset", get("events", f"{ino}:{cut}").content == f"{ino} {len(EVENTS)} {cut}\n".encode() + EVENTS[cut:])
    check("events: another inode is read from the start", get("events", f"{ino + 1}:{cut}").content == f"{ino} {len(EVENTS)} 0\n".encode() + EVENTS)
    check("events: a bad position is 400", get("events", "x").status_code == 400)
    m = get("message-log").json()["rows"]
    check("message-log: every row's four fields and no text", [sorted(x) for x in m] == [["from", "outcome", "t", "to"]] * 2 and "SECRETBODY" not in get("message-log").text, m)
    check("message-log: since", [x["to"] for x in get("message-log", "2026-12-02T00:00:00+09:00").json()["rows"]] == ["a-main"])
    r = get("routing-log")
    check("routing-log: the named fields and no text", r.json()["rows"] == [{"ts": T1, "kind": "comment", "to": "a-main"}, {"ts": T3, "kind": "board", "to": "b-main"}], r.text)
    r = get("routing-log", "2026-12-02T09:00:00+09:00")
    check("routing-log: since keeps the router's later rows", [x["to"] for x in r.json()["rows"]] == ["b-main"], r.text)
    d = get("delivery", "14").json()
    row = (d.get("rows") or [{}])[0]
    check("delivery: the row, its live line, ties", row.get("live_lines") == [["acme/app", 5, ITEM["metadata"]["timeline"][0]["at"]], ["", 9, ITEM["metadata"]["timeline"][1]["at"]]]
          and row.get("ties") == {"live_seen": [], "merged": ["acme/app#5", "acme/app#6"], "anchor": ["acme/app#7"]} and row.get("end_source") == "live", d)
    report = json.loads(subprocess.run([sys.executable, f"{STACK}/tools/decision_time_report.py", "--json", "--repo", "acme/own"], capture_output=True, text=True, check=True).stdout)["items"][0]
    check("delivery: a bare live line counts for this checkout's repository, as in the report", sorted(row.get("repos", {})) == ["acme/app", "acme/own"] and row["repos"] == report["repos"], (row.get("repos"), report["repos"]))
    check("delivery: days out of range is 400", get("delivery", "0").status_code == 400 and get("delivery", "x").status_code == 400)
    item = row.get("item", "")
    r = post("delivery-points", {"days": 14, "points": {item: [row.get("end", 0)], f"{item} acme/app": [row.get("start", 0)], "gone#1": [1]}}, PLAIN)
    check("delivery-points: up to the end is the row's own figure, up to the start is 0, an item not in the export is left out",
          r.status_code == 200 and r.json()["points"] == {item: [[row["minutes"], row["parked_minutes"]]], f"{item} acme/app": [[0.0, 0.0]]}, r.text)
    check("delivery-points: a bad body is 400", post("delivery-points", {"points": [1]}, PLAIN).status_code == 400)
    check("item-ids", get("item-ids").json() == {"items": [item]}, get("item-ids").text)
    p = get("panel-status").json()
    check("panel-status: the source files as they are", p["versions"] == {"packages": [{"name": "p", "latest": "1"}]} and "_unreadable" in p["status"] and p["commit"] == "abc123"
          and p["machines"] == {"a": {"fleet": "testbox"}} and p["checkins"] == {"box-far": {"fleet": "testbox", "puller": "2026-12-01T09:00:00+09:00"}}, p)
    check("item-lock: no lock file is not held", get("item-lock").json() == {"held": False})
    lock = os.open(T / "state/item.lock", os.O_RDWR | os.O_CREAT, 0o600)
    try:
        fcntl.flock(lock, fcntl.LOCK_EX)
        check("item-lock: held while a writer holds it", get("item-lock").json() == {"held": True})
        fcntl.flock(lock, fcntl.LOCK_UN)
        check("item-lock: free after, and the probe took nothing", get("item-lock").json() == {"held": False} and fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB) is None)
    finally:
        os.close(lock)
    NONE = {k: "hand-on" for k in _autonomy.KIND_NAMES}
    profile = _autonomy.path()
    assert profile.is_relative_to(T), profile      # HOME is the temp folder: never the real table
    profile.parent.mkdir(parents=True, exist_ok=True)
    r = get("autonomy")
    check("autonomy: with no file the owner reads hand-on for every kind", r.status_code == 200 and r.json() == {"person": ADMIN, "levels": NONE}, r.text)
    profile.write_text(f'version = 1\n[person."{ADMIN}"]\nrelease = "auto"\nspend = "no-such-level"\n', encoding="utf-8")
    want = {"person": ADMIN, "levels": {**NONE, "release": "auto"}}
    check("autonomy: no person named is the board's owner", get("autonomy").json() == want, get("autonomy").text)
    check("autonomy: the owner by name, any case", get("autonomy", ADMIN.upper()).json() == want, get("autonomy", ADMIN.upper()).text)
    check("autonomy: an unknown person reads hand-on", get("autonomy", "nobody").json() == {"person": "nobody", "levels": NONE}, get("autonomy", "nobody").text)
    r = web.get("/client/autonomy", headers=H(_form_pass.issue("alpha-main")[0]))
    check("autonomy: a caller pass opens nothing", r.status_code in (401, 403) and "levels" not in r.text, (r.status_code, r.text[:100]))
    r = post("autonomy", {"release": "auto"}, OPS)
    check("autonomy: there is no write", r.status_code >= 400 and get("autonomy").json() == want, (r.status_code, r.text[:100]))
    r = get("boards", tok=MARKED)
    check("boards: this board by name", r.status_code == 200 and len(r.json()["boards"]) >= 1, r.text)
    r = get("brains", tok=MARKED)
    check("brains: with no registry set up, 503 and not an empty list", r.status_code == 503, (r.status_code, r.text))

    # ---- writes, through the client's own command line
    def cli(*argv, tok=OPS, stdin=""):
        def send(req, timeout=0):
            r = web.request(req.get_method(), req.full_url.split("://", 1)[1].split("/", 1)[1].join(("/", "")), content=req.data, headers=dict(req.header_items()))
            if r.status_code >= 400:
                raise client.urllib.error.HTTPError(req.full_url, r.status_code, "", {}, io.BytesIO(r.content))
            return contextlib.nullcontext(type("R", (), {"status": r.status_code, "read": lambda self: r.content})())
        real, real_auth, real_in = client.urllib.request.urlopen, client._auth, sys.stdin
        client.urllib.request.urlopen, client._auth, sys.stdin = send, lambda machine=False: ("", tok, ""), io.StringIO(stdin)
        out = io.TextIOWrapper(io.BytesIO(), encoding="utf-8", write_through=True)
        try:
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
                code = client.main(["client.py", *argv])
        finally:
            client.urllib.request.urlopen, client._auth, sys.stdin = real, real_auth, real_in
        return code, out.buffer.getvalue()

    code, out = cli("get", "events", f"{ino}:{cut}", tok=PLAIN)
    check("client get events: the bytes as they came", code == 0 and out == f"{ino} {len(EVENTS)} {cut}\n".encode() + EVENTS[cut:], out)
    _ro._reload_for_test(True)
    try:
        code, out = cli("post", "keys-approve", FP[:12])
        check("a read-only standby approves nothing", code == 1 and b"[503]" in out, out)
    finally:
        _ro._reload_for_test(False)
    code, out = cli("post", "keys-approve", FP[:12])
    check("keys-approve: the pending key is approved", code == 0 and json.loads(out)["approved"] == _keys.short(FP) and _keys.lookup_approved(FP) is not None, out)
    check("keys-approve: logged with who", any(n == "client_key_approved" and kw.get("account") == ADMIN and kw.get("actor") == "machine:box-ops" for n, _o, kw in LOG), LOG)
    check("keys-approve: none pending is 404, and logged", cli("post", "keys-approve", FP[:12])[0] == 1 and len(logged(tool="keys-approve", reason="no_pending_key")) == 1)
    dest = T / "out" / "box-new.token"
    code, out = cli("post", "client-mint", "box-new", "--out", str(dest))
    minted = dest.read_text().strip() if dest.exists() else ""
    check("client-mint: the token is in a 0600 file and never printed", code == 0 and minted and minted.encode() not in out and stat.S_IMODE(dest.stat().st_mode) == 0o600, out)
    check("a minted token reads no instance-wide list", get("boards", tok=minted).status_code == 403 and get("brains", tok=minted).status_code == 403)
    loose = T / "out" / "box-two.token"
    pathlib.Path(f"{loose}.tmp").write_text("left behind\n"); os.chmod(f"{loose}.tmp", 0o644)
    code, out = cli("post", "client-mint", "box-two", "--out", str(loose))
    check("client-mint: a leftover .tmp of a looser mode does not loosen the token file", code == 0 and stat.S_IMODE(loose.stat().st_mode) == 0o600 and len(loose.read_text().strip()) > 20, (out, oct(loose.stat().st_mode)))
    check("client-mint: it signs in, with no member or mark", get("item-ids", tok=minted).status_code == 200 and sorted(client._clients()["box-new"]) == ["created", "sha256"])
    check("client-mint: logged with who", any(n == "client_token_minted" and kw.get("detail") == {"name": "box-new"} and kw.get("account") == ADMIN for n, _o, kw in LOG), LOG)
    before = client._clients()
    check("client-mint: a taken name is 409", post("client-mint", {"name": "box-new"}).status_code == 409)
    check("client-mint: the server's own name is 409", post("client-mint", {"name": socket.gethostname()}).status_code == 409)
    check("client-mint: a bad name is 400", post("client-mint", {"name": "../x"}).status_code == 400)
    check("client-mint: a refused mint changes nothing", client._clients() == before)
    check("client-mint: the 409 and 400 refusals are logged", [len(logged(tool="client-mint", reason=x)) for x in ("name_taken", "server_name", "bad_name")] == [1, 1, 1])
    written = "".join(p.read_text() for p in (T / "state/access").glob("*.jsonl"))
    check("the access log has no token", not any(t in written for t in (PLAIN, OPS, MARKED, minted, held)))
    before = client._clients()
    for label, name in (("a 300-character name", "n" * 300), ("the name .", "."), ("the name ..", "..")):
        r = post("client-mint", {"name": name})
        check(f"client-mint: {label} is 400 and writes nothing", r.status_code == 400 and client._clients() == before, (r.status_code, r.text[:200]))
    (T / "renamed.tsv").write_text("lab-new\tlab-new\tn\t\t\tid-9\tbox-never\n")
    _had = client._cfg.CFG["paths"].get("fleet_names")
    client._cfg.CFG["paths"]["fleet_names"] = str(T / "renamed.tsv")
    try:
        r = post("client-mint", {"name": "box-never"})
        check("client-mint: a former name of a renamed machine is 409, naming the current one, and writes nothing",
              r.status_code == 409 and "lab-new" in r.text and client._clients() == before, (r.status_code, r.text[:200]))
        check("client-mint: that refusal is logged once", len(logged(tool="client-mint", reason="former_name")) == 1)
    finally:
        client._cfg.CFG["paths"]["fleet_names"] = _had
    before = client._clients()
    for label, name in (("a reviewer's", "box-new-" + "x" + client._cfg.REVIEW_KEY_SUFFIX), ("a job account's", "box-new-vmjob")):
        r = post("client-mint", {"name": name})
        check(f"client-mint: {label} key is 403 and writes nothing", r.status_code == 403 and client._clients() == before, (r.status_code, r.text[:200]))
    pass_token, pass_name = _form_pass.issue("alpha-main")
    for what in _outside.ACCESS:
        r = web.post(f"/client/{what}", content=b"[1]", headers={**H(OPS), "Content-Type": "application/json"})
        check(f"{what}: a body that is no object is 400 and logged", r.status_code == 400 and len(logged(tool=what, reason="bad_body", actor="machine:box-ops")) == 1, (r.status_code, r.text))
        r = post(what, {}, pass_token)
        check(f"{what}: a caller pass is 403 and logged", r.status_code == 403 and len(logged(tool=what, reason="pass", actor="machine:" + pass_name[:len("pass:") + 16])) == 1, (r.status_code, r.text))

    code, out = cli("get", "autonomy", tok=PLAIN)
    check("client get autonomy: the owner's levels", code == 0 and json.loads(out) == want, out)
    code, out = cli("get", "autonomy", "nobody", tok=PLAIN)
    check("client get autonomy <person>", code == 0 and json.loads(out)["person"] == "nobody", out)

    code, out = cli("post", "delivery-points", stdin=json.dumps({"points": {item: [row["end"]]}}), tok=PLAIN)
    check("client post delivery-points", code == 0 and json.loads(out)["points"][item][0][0] == row["minutes"], out)

print(f"{len(ran) - len(fails)}/{len(ran)} checks passed")
sys.exit(1 if fails else 0)
