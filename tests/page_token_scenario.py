"""Scenario test for the page token ([web] page_token with client_api_under_name; web/member_reach.py `PAGE_TOKEN_ROUTES`): a page on another server reads this board at its own name and records the taps of
its signed-in member. A board of two members with made-up data, a temp folder, the routes through Starlette's test client; no live store, no network.

One item or canvas that is only the other member's is answered as one that is not there.

Covers: with the setting unset, naming another token, or with the client API not served by name, the token is refused as any other; with it, that token alone (found by its own hash) reads your-move,
requests, one item, one canvas and four item-facts fields of one item, the lists hold no row that is only the other member's, and every other client route stays closed; `POST /bd/keys/pass` is open to that token alone and takes the
address with the name as its only `aud`; the pass it gives opens `POST /bd/client/answer` and `POST /bd/client/said-vouch` and no other route, each only with one X-Sala-Signed-In header of the member a tap is recorded as; a vouch by name takes a listed front agent only, gives the same id for the same ts and text and writes one log line with no text or address; a pass minted at the root
does not answer by name and the reverse; the address is written nowhere; a board with two admins refuses every tap; the API mint refuses the name.

    tests/run-suite page_token        -> exit 0 / 1"""
import base64, hashlib, io, json, logging, os, pathlib, re, secrets, sys, time

SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _scratch, _instance, _env
sys.path.insert(0, STACK)
tmp = _scratch.mkdtemp(prefix="page-token-"); T = pathlib.Path(tmp)
BOARD = "https://board.example.org"
NAMED = BOARD + "/bd"
AUD = NAMED + "/client/answer"      # the aud of a claim sent by the name
ADA, BEA = "member-a@example.org", "member-b@example.org"
PAGE, OTHER = "sample-page", "box-w"
TOKEN, TOKEN_W = "p" * 40, "w" * 40

toml = _instance.apply(_instance.base_toml())
toml = _instance.set_person(toml, "member-a")
for pat, rep in ((r'(?m)^prefixes = .*$', 'prefixes = ["[work] "]'), (r'(?m)^board_url = "[^"]*"', f'board_url = "{NAMED}"'), (r'(?m)^base_url = "[^"]*"', f'base_url = "{BOARD}"'),
                 (r'(?m)^emails = \[[^\]]*\]', f'emails = ["{ADA}"]'), (r'(?m)^ui_open = true', 'ui_open = false'), (r'(?m)^panel = true', 'panel = false')):
    toml, n = re.subn(pat, rep, toml); assert n == 1, pat
toml += f'\n[web]\npath_prefix = "bd"\nclient_api_under_name = true\npage_token = "{PAGE}"\n'
_env.write(tmp, toml)
for d in ("store/a", "fleet/a", "state/anchors", "brain/projects", "secrets", "touch"): (T / d).mkdir(parents=True)
(T / "secrets/clients.json").write_text(json.dumps({m: {"sha256": hashlib.sha256(t.encode()).hexdigest(), "created": "2026-01-01T00:00:00"} for m, t in ((PAGE, TOKEN), (OTHER, TOKEN_W))}))
now = time.time()
(T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "box-a", "claude": "1.0.0"}))
(T / "fleet/a/sessions.json").write_text("{}")
(T / "store/projects.json").write_text(json.dumps({"pages": {"projects/alpha": {"title": "Alpha", "name": "Alpha", "org": "work", "tags": [], "type": "project", "session": "alpha-main",
    "status": "active", "board": [], "board_open": 0}}}))
(T / "brain/projects/alpha.md").write_text("---\ntitle: Alpha\n---\n\n# Alpha\n")
ASK = "Decide: ship ZEBRAWORD on Friday · Recommend: yes · Stakes: low · By: Fri"
ASK_B = "Decide: member-b: pick GIRAFFEWORD · Recommend: yes · Stakes: low · By: Fri"
OPTS = [{"label": "Ship it", "line": "Ship on Friday.", "recommended": True}, {"label": "Hold it", "line": "Wait a week.", "recommended": False}]


def item(i, description="- A fixture item.", **meta):
    (T / f"store/a/{i}.json").write_text(json.dumps({"id": str(i), "subject": f"[work] item a{i}", "description": description, "status": "open",
                                                     "updated": now - 3600, "state_updated": now - 3600, "confirmed": now - 3600,
                                                     "metadata": {"owner": "alpha-main", "project": "projects/alpha", "then": "alpha-main", **meta}}))


def req(by="alpha-main"):
    return {"by": by, "to": "alpha-main", "message": "m1", "asked_at": int(now) - 60, "hash": "h"}


item(1, description="- Reach the writer at someone@example.net.", needs=["decision"], ask=ASK, options=OPTS, mover="member-a")
item(2, needs=["decision"], ask=ASK_B, options=OPTS, mover="member-b")
item(3, state="your-step", step="sign it", mover="member-b", next="member-b: sign it")
item(4, needs=["decision"], ask=ASK, options=OPTS, mover="member-a")
item(5, mover="alpha-main", next="alpha-main: build it", request=req())
item(6, mover="member-b", next="member-b: look at it", request=req())
item(7, mover="member-a", next="member-a: look at it", request=req())
# closed: no mover and no next left, only the steps or the answers say whose they were
item(8, steps=[{"text": "member-b: sign it", "status": "done", "by": "member-b", "at": now - 100}])
item(9, answers=[{"kind": "decision", "choice": "Ship it", "by": "member-b", "ts": now - 100}])
item(10, answers=[{"kind": "decision", "choice": "Ship it", "ts": now - 100}])
for i in (8, 9, 10):
    d = json.loads((T / f"store/a/{i}.json").read_text()); d["status"] = "completed"; (T / f"store/a/{i}.json").write_text(json.dumps(d))


def canvas(n, gid, also=()):
    d = T / f"state/canvas/{n}"; d.mkdir(parents=True)
    html = f"<p>canvas {n}</p>".encode(); sha = hashlib.sha256(html).hexdigest()
    (d / f"{sha}.html").write_bytes(html)
    (d / "canvas.json").write_text(json.dumps({"schema": 1, "number": n, "title": f"canvas {n}", "item": gid, "also": list(also), "current": {"sha256": sha, "modified": now}, "versions": []}))


canvas(1, "a1"); canvas(2, "a2"); canvas(3, None); canvas(4, "a2", ["a1"])
(T / "store/next-id").write_text("40"); (T / "store/anchors.json").write_text("{}")
logging.disable(logging.INFO)
fails, ran = [], []


def check(name, cond, got=None):
    ran.append(name)
    if not cond:
        fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:900]}" if got is not None else ""), flush=True)


def rd(i): return json.loads((T / f"store/a/{i}.json").read_text(encoding="utf-8"))
def raw(i): return (T / f"store/a/{i}.json").read_bytes()


from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
import _form_pass
from stackshot.web import member_reach as _reach, server
from stackshot.web.routes import client_api as _capi
from stackshot.anchors import anchors as _anc
from stackshot.core import config as _cfg
from stackshot.core import vouches as _vouches
from stackshot.fleet import caller_keys as _keys
from stackshot.github import ghsync as _gh
from stackshot.service import outside_reads as _outside, telling

_env.no_publish()
_env.no_owing_note()
for n in ("tell_woken", "tell_kind", "tell_own_move"): setattr(telling, n, lambda *a, **k: None)
telling.gate_result = lambda: ("", "")
telling.tell_comment = lambda *a, **k: []
TWO = [{"name": "member-a", "emails": [ADA]}, {"name": "member-b", "emails": [BEA]}]
_cfg.CFG["members"] = TWO

from starlette.testclient import TestClient


def b64(b): return base64.urlsafe_b64encode(b).decode().rstrip("=")


def enroll(sender, member=""):
    key = Ed25519PrivateKey.generate()
    state, fp, _ = _keys.enroll(b64(key.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)), "a key", sender)
    assert state == "pending" and _keys.approve(fp[:16], member=member)[0] == fp
    return key, fp


def claim(who, aud):
    key, fp = who
    t = int(time.time())
    head = b64(json.dumps({"alg": "EdDSA"}).encode()) + "." + b64(json.dumps({"iss": fp, "aud": aud, "iat": t, "exp": t + 30, "jti": secrets.token_hex(8)}).encode())
    return {"claim": head + "." + b64(key.sign(head.encode()))}


def bearer(t): return {"Authorization": "Bearer " + t} if t else {}


SALA, TOOL = enroll("sala"), enroll("other-tool")
ROOT_PASS = _form_pass.issue("sala", "root pass")[0]
logged = io.StringIO()
real_err, sys.stderr = sys.stderr, logged
try:
    with TestClient(server.mcp.http_app(), base_url=BOARD, raise_server_exceptions=False) as c:
        def get(path, token=TOKEN):
            return c.get(path, headers=bearer(token), follow_redirects=False)

        def mint(who=SALA, token=TOKEN, aud=AUD, path="/bd/keys/pass"):
            return c.post(path, json=claim(who, aud), headers=bearer(token), follow_redirects=False)

        def tap(i, pas, address=ADA, path="/bd/client/answer", **fields):
            headers = [("Authorization", "Bearer " + pas)] + [("X-Sala-Signed-In", a) for a in ([address] if isinstance(address, str) else address or [])]
            ref = get(f"/bd/client/items/{_gh.shown(f'a{i}').replace('#', '%23')}").json().get("ask_ref")
            return c.post(path, json={"key": _gh.shown(f"a{i}"), "choice": "Ship it", "text": "", "ref": ref, **fields}, headers=headers, follow_redirects=False)

        READS = ("your-move", "requests?done_hours=24", f"items/{_gh.shown('a1').replace('#', '%23')}", "canvases/1")

        # ---- who reads what
        check("the named reads are these five", _reach.PAGE_TOKEN_ROUTES == {("GET", "your-move"), ("GET", "requests"), ("GET", "/client/items/{key}"), ("GET", "/client/canvases/{n}"), ("GET", "item-facts")}, _reach.PAGE_TOKEN_ROUTES)
        for read in READS:
            r = get(f"/bd/client/{read}")
            check(f"the page token reads {read}", r.status_code == 200, (r.status_code, r.text[:200]))
            r = get(f"/bd/client/{read}", TOKEN_W)
            check(f"another token is refused {read}", r.status_code == 403 and _reach.VM_TOKEN_CLOSED in r.text, (r.status_code, r.text[:200]))
        mine = [r["shown"] for r in get("/bd/client/your-move").json()["items"]]
        check("your-move holds the first member's rows", {_gh.shown("a1"), _gh.shown("a4"), _gh.shown("a7")} <= set(mine), mine)
        check("…and none that is only the other member's", not {_gh.shown(f"a{i}") for i in (2, 3, 6)} & set(mine), mine)
        rows = {r["shown"] for r in get("/bd/client/requests?done_hours=24").json()["items"]}
        check("requests holds the first member's rows and no other member's", rows == {_gh.shown("a5"), _gh.shown("a7")}, rows)
        rows = {r["shown"] for r in c.get("/client/requests", headers=bearer(TOKEN_W)).json()["items"]}
        check("control: at the root the list is whole", _gh.shown("a6") in rows, rows)
        check("the item read holds no address", "example.net" not in get(f"/bd/client/{READS[2]}").text)

        VERBS = {"GET": set(_reach.CLIENT_READS) | set(_outside.READS), "POST": set(_capi._VERBS) | set(_reach.CLIENT_WRITES)}
        open_to_it = {("GET", "your-move"), ("GET", "requests"), ("GET", "item-facts")}
        for method, whats in VERBS.items():
            for what in sorted(whats - {w for m, w in open_to_it if m == method}):
                r = c.request(method, f"/bd/client/{what}", headers=bearer(TOKEN), **({"json": {}} if method == "POST" else {}))
                check(f"the page token is refused {method} {what}", r.status_code == 403 and _reach.VM_TOKEN_CLOSED in r.text, (r.status_code, r.text[:200]))
        # what a VM's board token reads by the name would show another member's item: the page token has none of it
        for path, what in (("item-record?key=a2", "item-record"), ("items?key=alpha-main", "items")):
            seen = len(logged.getvalue())
            r = get(f"/bd/client/{path}")
            check(f"the page token is refused {path}", r.status_code == 403 and _reach.VM_TOKEN_CLOSED in r.text and "GIRAFFEWORD" not in r.text, (r.status_code, r.text[:300]))
            check(f"…and the refusal of {what} leaves a line", f"'{what}' by 'machine:{PAGE}'" in logged.getvalue()[seen:], logged.getvalue()[seen:])
            r = get(f"/bd/client/{path}", TOKEN_W)
            check(f"control: another token still reads {what} by the name", r.status_code == 200, (r.status_code, r.text[:300]))
            r = c.get(f"/client/{path}", headers=bearer(TOKEN))
            check(f"control: at the root the page token reads {what} as any token does", r.status_code == 200, (r.status_code, r.text[:300]))
        def facts(query, token=TOKEN):
            return get(f"/bd/client/item-facts?{query}", token)

        def rows(query):
            return facts(query).json()["items"]

        row = rows("key=sala-web&ids=a1")
        check("item-facts by the name holds four fields of one row", list(row) == ["a1"] and set(row["a1"]) == {"shown", "status", "mover", "project"} and row["a1"]["shown"] == _gh.shown("a1")
              and row["a1"]["status"] == "open" and row["a1"]["mover"], row)
        theirs, unknown = facts("key=sala-web&ids=a2"), facts("key=sala-web&ids=a999")
        check("another member's item answers exactly as an unknown id", (theirs.status_code, theirs.content) == (unknown.status_code, unknown.content) and theirs.status_code == 200
              and theirs.json() == {"items": {}}, (theirs.text, unknown.text))
        for i in (2, 3, 6, 8, 9):
            check(f"item {i} of the other member is left out", rows(f"ids=a{i}") == {}, rows(f"ids=a{i}"))
        check("control: a closed item of nobody else is there", list(rows("ids=a10")) == ["a10"], rows("ids=a10"))
        for query in ("key=member-b&ids=a1", "key=made-up&ids=a1", "key=&ids=a1", "ids=a1"):
            check(f"the key changes nothing ({query})", facts(query).content == facts("key=sala-web&ids=a1").content, facts(query).text)
        for query in ("key=member-b&ids=a2", "key=made-up&ids=a2"):
            check(f"…and grants nothing ({query})", rows(query) == {}, facts(query).text)
        for query in ("ids=a1,a2", "ids=a1,a4", "ids=a1&ids=a4", "ids=a1,", "ids=", "key=sala-web"):
            r = facts(query)
            check(f"item-facts takes one id ({query})", r.status_code == 400 and "shown" not in r.text, (r.status_code, r.text[:200]))
        r = facts("key=sala-web&ids=a2", TOKEN_W)
        check("control: another token reads item-facts by the name as before", r.status_code == 200 and "mover_me" in r.json()["items"].get("a2", {}), r.text[:300])
        r = c.get("/client/item-facts?key=sala-web&ids=a1,a2", headers=bearer(TOKEN))
        check("control: at the root the page token reads item-facts as any token does", r.status_code == 200 and set(r.json()["items"]) == {"a1", "a2"} and "mover_me" in r.json()["items"]["a1"], r.text[:300])
        for what in ("poll", "job-ok"):
            r = c.post(f"/bd/client/{what}", headers=bearer(TOKEN), json={"wait": 0})
            check(f"the page token is refused the write {what}", r.status_code == 403 and _reach.VM_TOKEN_CLOSED in r.text, (r.status_code, r.text[:200]))
        r = get(f"/bd/client/items/{_gh.shown('a1').replace('#', '%23')}/files/x/y")
        check("…and an item's file", r.status_code == 403, (r.status_code, r.text[:200]))

        # ---- the pass
        for label, token in (("no token", ""), ("another token", TOKEN_W)):
            r = mint(token=token)
            check(f"keys/pass by the name with {label} is not there", r.status_code == 404, (r.status_code, r.text[:200]))
        check("…and the refusal leaves a line", "page token refused: POST /keys/pass by machine:box-w" in logged.getvalue() and "by no token of this board" in logged.getvalue(), logged.getvalue()[-500:])
        r = c.post("/bd/keys/enroll", json={}, headers=bearer(TOKEN))
        check("enrolment stays at the root", r.status_code == 404, (r.status_code, r.text[:200]))
        for aud in (BOARD, NAMED):
            r = mint(aud=aud)
            check(f"a claim sent by the name takes no other aud ({aud})", r.status_code == 401 and "aud" in r.text, (r.status_code, r.text))
        r = mint(path="/keys/pass", token="", aud=AUD)
        check("a claim sent by the name cannot be traded at the root", r.status_code == 401 and "aud" in r.text, (r.status_code, r.text))
        for on in (PAGE, ""):
            _cfg.CFG["web"]["page_token"] = on
            r = mint(path="/keys/pass", token="", aud=NAMED)
            check(f"the root still trades a claim for the board's address with its name (page_token {on or 'unset'})", r.status_code == 200, (r.status_code, r.text))
        _cfg.CFG["web"]["page_token"] = PAGE
        r = mint(path="/keys/pass", token="", aud=BOARD)
        check("control: the root still trades a claim for the origin", r.status_code == 200, (r.status_code, r.text))
        minted_root = r.json()["pass"]
        # the root has never read a bearer on keys/pass: a stale or unknown one refuses no trade there, with the setting on or off
        for on in (PAGE, ""):
            _cfg.CFG["web"]["page_token"] = on
            for label, token in (("an unknown", "s" * 40), ("a malformed", "x"), ("another board token as", TOKEN_W), ("the page token as", TOKEN)):
                r = mint(path="/keys/pass", token=token, aud=BOARD)
                check(f"at the root, {label} bearer refuses no trade (page_token {on or 'unset'})", r.status_code == 200, (r.status_code, r.text))
        _cfg.CFG["web"]["page_token"] = PAGE
        r = mint()
        check("the page token trades a claim by the name", r.status_code == 200 and r.json()["sender"] == "sala", (r.status_code, r.text))
        PASS = r.json()["pass"]

        # ---- the pass opens the answer and the vouch alone
        for path in ("/bd/client/your-move", f"/bd/client/{READS[2]}", "/bd/client/canvases/1", "/client/your-move", f"/client/{READS[2]}"):
            seen = len(logged.getvalue())
            r = get(path, PASS)
            check(f"the by-name pass does not read {path}", r.status_code == 401, (r.status_code, r.text[:200]))
            check(f"…and {path} leaves a line", logged.getvalue()[seen:].count("page pass refused") == 1, logged.getvalue()[seen:])
        r = c.post("/bd/client/message", json={}, headers=bearer(PASS))
        check("…nor write another verb", r.status_code == 401 and "page pass refused: it opens /client/answer and /client/said-vouch at the board's name alone: POST" in logged.getvalue(), (r.status_code, r.text))

        # ---- the tap
        before = raw(1)
        for label, address in (("no header", None), ("the other member's address", BEA), ("an address of nobody", "x@example.org"), ("two headers", [ADA, ADA]), ("an empty header", "")):
            r = tap(1, PASS, address)
            check(f"a tap with {label} is refused and writes nothing", r.status_code == 403 and "X-Sala-Signed-In" in r.json()["error"] and raw(1) == before, (r.status_code, r.text))
        r = tap(1, minted_root, path="/client/answer", address=None, ref="stale")
        check("control: a root pass still answers at the root with no header", r.status_code == 409, (r.status_code, r.text))
        for label, pas in (("a pass minted at the root", minted_root), ("a root pass of the form's table", ROOT_PASS)):
            r = tap(1, pas)
            check(f"{label} does not answer by the name", r.status_code == 403 and "only sala's own key" in r.json()["error"] and raw(1) == before, (r.status_code, r.text))
        r = tap(1, PASS, path="/client/answer")
        check("a by-name pass does not answer at the root", r.status_code == 401 and raw(1) == before, (r.status_code, r.text))
        r = tap(1, mint(TOOL).json()["pass"])
        check("a by-name pass of a key that is not sala's does not answer", r.status_code == 403 and raw(1) == before, (r.status_code, r.text))
        r = tap(2, PASS, ref="drawn-before")
        check("the other member's question is not answered", r.status_code == 403 and "another member" in r.json()["error"], (r.status_code, r.text))
        _cfg.CFG["members"] = [{**p, "admin": True} for p in TWO]
        r = tap(1, PASS)
        check("a board with two admins refuses every tap", r.status_code == 403 and "several members" in r.json()["error"] and raw(1) == before, (r.status_code, r.text))
        _cfg.CFG["members"] = TWO
        r = tap(1, PASS, ADA.upper())
        check("the member's own tap is recorded", r.status_code == 200 and r.json() == {"sent": "decision"}, (r.status_code, r.text))
        check("…as their answer", [a.get("kind") for a in rd(1)["metadata"].get("answers") or []] == ["decision"], rd(1)["metadata"].get("answers"))

        # ---- the vouch for a member's typed words, by name
        WORDS, VPATH = "HERONWORD please ship it", "/bd/client/said-vouch"

        def vouch(pas, address=ADA, path=VPATH, **fields):
            headers = [("Authorization", "Bearer " + pas)] + [("X-Sala-Signed-In", a) for a in ([address] if isinstance(address, str) else address or [])]
            return c.post(path, json={"sender": "sala", "agent": "alpha-main", "text": WORDS, "ts": int(now) - 5, **fields}, headers=headers, follow_redirects=False)

        def refused(r, status, code):
            return r.status_code == status and r.json().get("code") == code and not _vouches._ROWS

        _vouches.reset()
        real_roles = _anc.session_roles
        _anc.session_roles = lambda *a, **k: {"alpha-main": {"role": "front", "project": "projects/alpha"}, "alpha-build": {"role": "back", "project": "projects/alpha"}}
        for label, address in (("no header", None), ("the other member's address", BEA), ("an address of nobody", "x@example.org"), ("two headers", [ADA, ADA]), ("an empty header", "")):
            r = vouch(PASS, address)
            check(f"a vouch with {label} is refused", refused(r, 403, "not_signed_in"), (r.status_code, r.text))
        _cfg.CFG["members"] = [{**p, "admin": True} for p in TWO]
        r = vouch(PASS)
        check("a board that can name no member refuses every vouch", refused(r, 403, "not_signed_in"), (r.status_code, r.text))
        _cfg.CFG["members"] = TWO
        for label, pas, more in (("a key that is not sala's", mint(TOOL).json()["pass"], {}), ("the sala-web key", mint(enroll("sala-web")).json()["pass"], {}),
                                 ("a member's key", mint(enroll("sala-laptop", member="member-b")).json()["pass"], {"sender": "sala-laptop"}),
                                 ("a sender the key does not cover", PASS, {"sender": "other-tool"})):
            r = vouch(pas, **more)
            check(f"a vouch by {label} is refused", refused(r, 403, "not_sala"), (r.status_code, r.text))
        for label, pas in (("a pass minted at the root", minted_root), ("the page token", TOKEN), ("another machine token", TOKEN_W), ("no token", "")):
            r = vouch(pas)
            check(f"{label} does not vouch by the name", r.status_code in (401, 403) and not _vouches._ROWS, (r.status_code, r.text))
        r = vouch(PASS, path="/client/said-vouch")
        check("a by-name pass does not vouch at the root", r.status_code == 401 and not _vouches._ROWS, (r.status_code, r.text))
        for agent in ("alpha-build", "nobody-main"):
            r = vouch(PASS, agent=agent)
            check(f"a vouch of {agent}, no listed front agent, is refused", refused(r, 400, "not_front"), (r.status_code, r.text))

        def lines():
            return [x for f in sorted((T / "state/requests").glob("requests-*.jsonl")) for x in map(json.loads, f.read_text().splitlines()) if x.get("kind") == "vouch"]

        seen = len(lines())
        r = vouch(PASS, ADA.upper())
        got = r.json()
        check("the member's own typed message is vouched for", r.status_code == 200 and set(got) == {"ok", "agent", "id", "life_seconds"} and got["ok"] is True and got["agent"] == "alpha-main", (r.status_code, r.text))
        new = lines()[seen:]
        check("…with one log line: time, agent, id, status", len(new) == 1 and set(new[0]) == {"ts", "kind", "agent", "id", "status"} and (new[0]["agent"], new[0]["id"], new[0]["status"]) == ("alpha-main", got["id"], 200), new)
        check("a retry of the same ts and text gives the same id", vouch(PASS).json().get("id") == got["id"] and len(_vouches._ROWS) == 1, _vouches._ROWS)
        ahead = int(now) + 45      # a caller's clock a little ahead of the server's
        ids = []
        for _ in range(2):
            ids.append(vouch(PASS, ts=ahead).json().get("id"))
            time.sleep(0.02)
        check("…also when the caller's clock is ahead", ids[0] and ids[0] == ids[1], ids)
        r = vouch(ROOT_SALA := _form_pass.issue("sala", "root vouch")[0], None, path="/client/said-vouch")
        check("control: the call at the root takes no header and gives the same id", r.status_code == 200 and r.json()["id"] == got["id"], (r.status_code, r.text))
        seen = len(lines())
        vouch(PASS, None)
        new = lines()[seen:]
        check("a refused vouch leaves one line with its status alone", len(new) == 1 and set(new[0]) == {"ts", "kind", "status"} and new[0]["status"] == 403, new)
        whole = "".join(f.read_text() for f in (T / "state/requests").glob("requests-*.jsonl"))
        check("the request log holds neither the text nor the address", "HERONWORD" not in whole and ADA not in whole.lower() and "HERONWORD" not in logged.getvalue(), whole[-900:])

        _anc.session_roles = real_roles

        # every other route by the name refuses the pass
        others = [(m, f"/bd/client/{w}") for m, whats in VERBS.items() for w in sorted(whats) if not (m == "POST" and w in ("answer", "said-vouch"))]
        for route in server.mcp._additional_http_routes:
            if route.path.startswith("/client/") and route.path != "/client/{what}":
                others += [(m, "/bd" + re.sub(r"\{[^}]+\}", "1", route.path)) for m in sorted(route.methods - {"HEAD"})]
        check("control: the list of other routes holds the declared ones", ("POST", "/bd/client/for-you/seen") in others and len(others) > 40, others)
        opened = [(m, path, r.status_code) for m, path in others if (r := c.request(m, path, headers={**bearer(PASS), "X-Sala-Signed-In": ADA}, **({"json": {"sender": "sala"}} if m == "POST" else {}))).status_code != 401
                  and not (r.status_code == 404 and path.startswith("/bd/client/vm-"))]      # a VM delivery key's routes are not there on a board without it
        check("the by-name pass opens no other route", not opened, opened)

        # ---- unset, or naming another token: as any other
        for label, key, value in (("unset", "page_token", ""), ("naming another token", "page_token", "someone-else")):
            _cfg.CFG["web"][key] = value
            for read in READS:
                r = get(f"/bd/client/{read}")
                check(f"{label}: {read} is refused", r.status_code == 403 and _reach.VM_TOKEN_CLOSED in r.text, (r.status_code, r.text[:200]))
            path = "/bd/client/item-facts?key=sala-web&ids=a2"
            check(f"{label}: item-facts answers it as it answers any other token", get(path).content == get(path, TOKEN_W).content and "mover_me" in get(path).text, get(path).text[:300])
            r = mint()
            check(f"{label}: keys/pass by the name is not there", r.status_code == 404, (r.status_code, r.text[:200]))
        _cfg.CFG["web"]["page_token"] = ""
        r = tap(4, PASS)
        check("unset: a by-name pass already given answers nothing", r.status_code == 401 and not rd(4)["metadata"].get("answers"), (r.status_code, r.text))
        r = vouch(PASS)
        check("…and vouches for nothing", r.status_code == 401, (r.status_code, r.text))
        _cfg.CFG["web"]["page_token"] = PAGE
        _cfg.CFG["web"]["client_api_under_name"] = False
        r = get("/bd/client/your-move")
        check("with the client API not served by the name nothing is there", r.status_code != 200 and mint().status_code == 404, (r.status_code, r.text[:200]))
        _cfg.CFG["web"]["client_api_under_name"] = True

        # ---- no token over the API takes the name
        _outside._admin_member = lambda machine: "member-a"
        status, out = _outside.write("client-mint", OTHER, {"name": PAGE})
        check("client-mint refuses the page token's name", status == 403 and "server box" in out.get("error", ""), (status, out))
        _cfg.CFG["web"]["client_api_under_name"] = False
        status, out = _outside.write("client-mint", OTHER, {"name": PAGE})
        check("…and with the client API not served by the name", status == 403 and "server box" in out.get("error", ""), (status, out))
        _cfg.CFG["web"]["client_api_under_name"] = True

        # ---- one item and one canvas: what the lists would show, else as one that is not there
        def one(i): return get(f"/bd/client/items/{_gh.shown(f'a{i}').replace('#', '%23')}")

        listed = [r["shown"] for r in get("/bd/client/your-move").json()["items"]] + [r["shown"] for r in get("/bd/client/requests").json()["items"]]
        for shown_id in listed:
            r = get(f"/bd/client/items/{shown_id.replace('#', '%23')}")
            check(f"every listed row is readable: {shown_id}", r.status_code == 200, (r.status_code, r.text[:200]))
        missing = get("/bd/client/items/bd%23999999")
        for i, what in ((2, "a question asked of the other member"), (3, "the other member's step"), (6, "the other member's request"), (8, "the other member's closed item"), (9, "an item the other member decided, now closed")):
            r = one(i)
            check(f"{what} is answered as a missing one", r.status_code == 404 and r.json()["error"].split("'")[0] == missing.json()["error"].split("'")[0], (r.status_code, r.text[:300]))
        for i in (5, 7, 10):
            r = one(i)
            check(f"control: a{i} is the first member's to read", r.status_code == 200, (r.status_code, r.text[:300]))
        status, gone = 404, get("/bd/client/canvases/99")
        for n, ok, what in ((1, True, "the first member's item"), (2, False, "the other member's item"), (3, False, "no item"), (4, True, "both members' items")):
            r = get(f"/bd/client/canvases/{n}")
            check(f"a canvas of {what} is {'read' if ok else 'answered as a missing one'}",
                  r.status_code == 200 if ok else r.status_code == 404 and r.json()["error"] == gone.json()["error"].replace("99", str(n)), (r.status_code, r.text[:300]))
        _cfg.CFG["web"]["page_token"] = ""
        r = c.get("/client/canvases/2", headers=bearer(TOKEN_W))
        check("control: at the root nothing is narrowed", r.status_code == 200 and c.get(f"/client/items/{_gh.shown('a2').replace('#', '%23')}", headers=bearer(TOKEN_W)).status_code == 200, (r.status_code, r.text[:200]))
        _cfg.CFG["web"]["page_token"] = PAGE
finally:
    sys.stderr = real_err

written = [p for p in T.rglob("*") if p.is_file() and p.name not in ("stackshot.toml",)]
check("the signed-in address is in no log line", ADA.upper() not in logged.getvalue() and ADA not in logged.getvalue(), logged.getvalue()[-900:])
check("…and in no file of the store or the state", not [p for p in written if ADA.upper().encode() in p.read_bytes()], [str(p) for p in written if ADA.upper().encode() in p.read_bytes()])
print(f"{len(ran) - len(fails)}/{len(ran)} passed")
sys.exit(1 if fails else 0)
