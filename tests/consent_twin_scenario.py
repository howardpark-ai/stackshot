"""Scenario test for the consent twin (stage 4b: service/consent_twin.py, `POST /client/consent-twin`, client.py `post consent-twin`) on two real board stores — made-up data, temp folders, no live store.

Two boards, two processes. The SHARED board runs as a child of this file (`consent_twin_scenario.py --shared <dir> <port> <token file>`: a real uvicorn server on a local port, a real store holding one
item whose consent is state A for member-a). The PERSONAL board is this process (member-a's own board: one member, kind personal), its routes through Starlette's test client. The test reads the shared board's
`GET /client/consents` over HTTP, hands the row to the personal board's `POST /client/consent-twin`, and checks:

  * a first call makes one twin on the personal board: the anchor is on the project's anchors, the item waits on it, carries the mark `consent_twin = "<board>#<item>"`, and holds no text of the shared item;
  * a repeat call answers the same twin and writes nothing; a second shared item makes a second twin (the anchor is already on the project);
  * each refusal (a field outside the nine, a state other than A, another member, another sender, an anchor that is not the member's own, no such project, `enforce_from` unset, a shared board, no token)
    leaves the personal store exactly as it was;
  * nothing the personal board does touches the shared store;
  * `client.py post consent-twin` prints the twin, and the usage names it.

    tests/run-suite consent_twin  → exit 0 / 1"""
import hashlib, json, logging, os, pathlib, re, socket, subprocess, sys, time

SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _scratch, _instance
sys.path.insert(0, STACK)
CHILD = len(sys.argv) > 1 and sys.argv[1] == "--shared"
ADA = "member-a@example.org"
GM = "gmail:0123456789abcdef"
OWNER_S = "00000000-0000-4000-8000-000000000001"
AGENT = "00000000-0000-4000-8000-000000000002"
SHARED_SUBJECT = "SHAREDSUBJECTWORDS"


def build(role, tmp, port):
    """The folders, the config and the fixture items of one board (role shared | personal); sets the environment the code reads before it is imported."""
    T = pathlib.Path(tmp)
    url = f"http://127.0.0.1:{port}"
    toml = _instance.apply(_instance.base_toml())
    toml = toml.replace('session_links = "~/.local/state/salamander/fleet"', 'session_links = ""', 1)
    for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"), ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"),
                     ("project_touch", f"{tmp}/touch"), ("rules", f"{tmp}/RULES.md"), ("timezone", "Asia/Dubai")):
        toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
    toml = _instance.set_person(toml, "member-a")
    for pat, rep in ((r'(?m)^prefixes = .*$', 'prefixes = ["[work] "]'), (r'(?m)^board_url = "[^"]*"', f'board_url = "{url}"'), (r'(?m)^base_url = "[^"]*"', f'base_url = "{url}"'),
                     (r'(?m)^emails = \[[^\]]*\]', f'emails = ["{ADA}"]'), (r'(?m)^ui_open = true', 'ui_open = false'), (r'(?m)^panel = true', 'panel = false'), (r'(?m)^port = \d+', f'port = {port}')):
        toml = re.sub(pat, rep, toml)
    (T / "stackshot.toml").write_text(toml, encoding="utf-8")
    (T / "RULES.md").write_text("# rules\n\n" + "- a rule the connector serves, long enough to count as a rulebook.\n" * 20, encoding="utf-8")
    os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off", STACKSHOT_FLEET_DIR=f"{tmp}/fleet"); os.environ.pop("STACKSHOT_URL", None)
    for d in ("store/a", "fleet/a", "state/anchors", "brain/projects", "secrets", "touch"): (T / d).mkdir(parents=True, exist_ok=True)
    now = time.time()
    (T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "box-a", "claude": "1.0.0"}))
    (T / "fleet/a/sessions.json").write_text(json.dumps({OWNER_S: {"name": "alpha-build", "machine": "a", "seen": now}, AGENT: {"name": "alpha-main", "machine": "a", "seen": now}}))
    (T / "store/projects.json").write_text(json.dumps({"pages": {"projects/alpha": {"title": "Alpha", "name": "Alpha", "org": "work", "tags": [], "type": "project", "session": "alpha-main",
        "agents": {"alpha-main": "the front", "alpha-build": "builds it"}, "back_agents": {"alpha-build": "builds it"}, "status": "active", "board": [], "board_open": 0}}}))
    (T / "brain/projects/alpha.md").write_text("---\ntitle: Alpha\n---\n\n# Alpha\n")
    if role == "shared":      # two items that wait on the member's mail thread, consent state A for member-a
        for i in (1, 2):
            meta = dict(owner=OWNER_S, project="projects/alpha", wait_kind="anchor", wait_anchor=GM, wait_event="a reply with the signed document", ask_by="2099-01-01", mover="alpha-main", needs=[],
                        next="alpha-main: wait for the partner's reply",
                        consent={"source": "the mail thread", "condition": "a reply", "item": f"a{i}", "member": "member-a", "state": "A", "may_cross": "none", "offer": "A"})
            (T / f"store/a/{i}.json").write_text(json.dumps({"id": str(i), "subject": f"[work] {SHARED_SUBJECT}", "description": "- A fixture item.", "status": "open", "updated": now - 3600,
                                                              "state_updated": now - 3600, "confirmed": now - 3600, "created": now, "metadata": meta}))
    (T / "store/next-id").write_text("40"); (T / "store/anchors.json").write_text("{}")
    git = lambda *a: subprocess.run(["git", "-C", f"{tmp}/store", "-c", "user.name=t", "-c", "user.email=t@example.invalid", *a], check=True, capture_output=True)
    git("init", "-q"); git("add", "-A"); git("commit", "-q", "-m", "fixture")


def wire(role):
    """The modules, with the board's people and kind; the notifications that would leave the process are stubbed."""
    from stackshot.core import config as _cfg
    from stackshot.service import telling
    from stackshot.web import publish as _web_publish, page_debts as _web_page_debts
    from stackshot.web.tools import anchors as _wt_anchors, route as _wt_route
    _web_publish._publish = _wt_anchors._publish = _wt_route._publish = lambda: None
    _web_page_debts._owing_note = lambda debtor: ""
    telling.tell_woken = lambda gid, owner, note, tag="wake": None
    telling.tell_kind = lambda kind, gid, owner, note, tag="wake": None
    telling.tell_own_move = lambda gid, owner, note, **k: None
    telling.gate_result = lambda: ("", "")
    telling.tell_comment = lambda *a, **k: []
    _cfg.CFG["consent"] = {"enforce_from": "2026-12-10"}
    if role == "shared":
        _cfg.CFG["members"] = [{"name": "member-a", "emails": [ADA], "agents": ["agent-a"], "personal_board": "personal-a"}, {"name": "member-b", "emails": ["member-b@example.org"]}]
        _cfg.CFG["board"] = {**(_cfg.CFG.get("board") or {}), "kind": "shared"}
    else:
        _cfg.CFG["members"] = [{"name": "member-a", "emails": [ADA], "agents": ["agent-a"]}]
        _cfg.CFG["board"] = {**(_cfg.CFG.get("board") or {}), "kind": "personal"}
    return _cfg


if CHILD:      # ---- the shared board: a real server in this process, until its parent ends it
    _tmp, _port, _tokfile = sys.argv[2], int(sys.argv[3]), sys.argv[4]
    build("shared", _tmp, _port)
    from stackshot.web import server
    from stackshot.fleet import client as _client
    wire("shared")
    pathlib.Path(_tokfile).write_text(open(_client.mint("box-far")).read().strip())
    import uvicorn
    uvicorn.run(server.mcp.http_app(), host="127.0.0.1", port=_port, log_level="warning", lifespan="on")
    sys.exit(0)

# ---- the parent: the personal board here, the shared board as a child
tmp = _scratch.mkdtemp(prefix="consent-twin-"); T = pathlib.Path(tmp)
SH = T / "shared"; SH.mkdir()
with socket.socket() as _s:
    _s.bind(("127.0.0.1", 0)); PORT = _s.getsockname()[1]
with socket.socket() as _s:
    _s.bind(("127.0.0.1", 0)); PPORT = _s.getsockname()[1]
build("personal", tmp, PPORT)
logging.disable(logging.INFO)
fails, ran = [], []


def check(name, cond, got=None):
    ran.append(name)
    if not cond:
        fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:900]}" if got is not None else ""), flush=True)


def tree(root):
    """A hash of every file under `root` (the store's .git left out): what a refusal must not change."""
    h = hashlib.sha256()
    for p in sorted(pathlib.Path(root).rglob("*")):
        if p.is_file() and ".git" not in p.parts:
            h.update(str(p.relative_to(root)).encode()); h.update(p.read_bytes())
    return h.hexdigest()


def personal_state(): return tree(T / "store") + (T / "store/anchors.json").read_text() + (T / "store/next-id").read_text()


child = None
try:
    TOKF = SH / "token.path"
    child = subprocess.Popen([sys.executable, os.path.abspath(__file__), "--shared", str(SH), str(PORT), str(TOKF)], stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    import httpx
    shared_h = {}
    rows = None
    for _ in range(150):
        if child.poll() is not None: break
        if TOKF.exists() and TOKF.read_text().strip():
            shared_h = {"Authorization": "Bearer " + TOKF.read_text().strip()}
            try:
                r = httpx.get(f"http://127.0.0.1:{PORT}/client/consents", params={"member": "member-a"}, headers=shared_h, timeout=3)
                if r.status_code == 200: rows = r.json()["consents"]; break
            except Exception: pass
        time.sleep(0.2)
    check("shared board: the child serves and lists the state-A rows of member-a", bool(rows) and len(rows) == 2, (rows, child.poll(), child.stderr.read()[-600:] if child.poll() is not None else ""))
    if not rows:
        raise SystemExit(1)
    shared_before = tree(SH / "store")
    ROW = rows[0]
    check("shared board: a row names the item, anchor, condition, member and source, no text", set(ROW) == {"item", "anchor", "condition", "member", "source"} and ROW["anchor"] == GM and SHARED_SUBJECT not in json.dumps(rows), ROW)
    BOARD_NAME, ITEM = ROW["item"].split("#") if "#" in ROW["item"] else ("shared-board", ROW["item"])      # the shown id has no board prefix on a one-board instance

    from stackshot.core import config as _cfg
    from stackshot.fleet import client
    wire("personal")
    from stackshot.web import server
    from starlette.testclient import TestClient
    TOK = open(client.mint("box-far")).read().strip()
    H = {"Authorization": "Bearer " + TOK}
    BODY = {"board": BOARD_NAME, "item": ITEM, "anchor": ROW["anchor"], "source": ROW["source"], "condition": ROW["condition"], "member": ROW["member"], "state": "A",
            "project": "projects/alpha", "sender": "agent-a"}

    def items():
        return {p.stem: json.loads(p.read_text()) for p in sorted((T / "store").glob("*/*.json"))}

    with TestClient(server.mcp.http_app(), base_url="http://127.0.0.1") as c:
        def post(body, headers=H):
            r = c.post("/client/consent-twin", json=body, headers=headers)
            try: return r.status_code, r.json()
            except Exception: return r.status_code, r.text

        check("personal board: it holds no item to begin with", items() == {}, items())

        # ---- the refusals first: each leaves the store as it was
        before = personal_state()
        def refused(name, body, status=400, headers=H, word="Refused"):
            s, d = post(body, headers)
            check(f"refused: {name}", s == status and (word in str(d)) and personal_state() == before, (s, d))
        refused("a field outside the nine", {**BODY, "text": "the mail itself"})
        refused("a state other than A", {**BODY, "state": "B"})
        refused("a state that is missing", {k: v for k, v in BODY.items() if k != "state"})
        refused("another member", {**BODY, "member": "member-z"})
        refused("a sender who is not the member or an agent of the member", {**BODY, "sender": "someone-else"})
        refused("an anchor that is not the member's own account", {**BODY, "anchor": "https://github.com/o/r/pull/1"})
        refused("a project with no page", {**BODY, "project": "projects/nothere"})
        refused("a source that is not one plain line", {**BODY, "source": "two\nlines"})
        refused("a condition over its cap", {**BODY, "condition": "x" * 200})
        refused("no token", BODY, status=401, headers={}, word="")
        _cfg.CFG["consent"] = {}
        refused("enforce_from unset", BODY)
        _cfg.CFG["consent"] = {"enforce_from": "2026-12-10"}
        _cfg.CFG["board"] = {**_cfg.CFG["board"], "kind": "shared"}
        refused("a board that is not personal", BODY)
        _cfg.CFG["board"] = {**_cfg.CFG["board"], "kind": "personal"}
        check("refused: nothing was written by any of them", items() == {} and personal_state() == before)

        # ---- the first call: two writes, one twin
        s, d = post(BODY)
        check("twin: a first call makes one", s == 200 and d.get("made") is True and d.get("pointer") == f"{BOARD_NAME}#{ITEM}" and d.get("twin"), (s, d))
        its = items()
        check("twin: it is the one item of the personal store", len(its) == 1, list(its))
        tw = next(iter(its.values())) if its else {"metadata": {}}
        m = tw["metadata"]
        check("twin: marked with the pointer, waits on the member's anchor, in the project", m.get("consent_twin") == f"{BOARD_NAME}#{ITEM}" and m.get("wait_kind") == "anchor" and m.get("wait_anchor") == GM
              and m.get("project") == "projects/alpha" and tw.get("status") == "open", m)
        check("twin: the anchor is on the project's anchors (the first write)", GM in (T / "store/anchors.json").read_text() or GM in json.dumps([p.read_text() for p in (T / "state/anchors").glob("*")]), (T / "store/anchors.json").read_text()[:300])
        check("twin: the subject and the line come from the string table and hold no text of the shared item",
              ROW["source"] in tw["subject"] and ROW["condition"] in tw["subject"] and f"{BOARD_NAME}#{ITEM}" in tw["description"] and SHARED_SUBJECT not in json.dumps(tw), (tw["subject"], tw["description"]))
        check("twin: no consent record on it (it is the personal board's own item, not a consent)", "consent" not in m, m)
        check("twin: the answer shows the id the board shows", re.fullmatch(r"[a-z]\d+", d.get("twin", "")) is not None, d)
        after_one = personal_state()

        # ---- a repeat answers it and writes nothing
        s2, d2 = post(BODY)
        check("repeat: the same twin, made false, nothing written", s2 == 200 and d2.get("made") is False and d2.get("twin") == d.get("twin") and personal_state() == after_one and len(items()) == 1, (s2, d2))

        # ---- the second shared item: a second twin, the anchor already listed
        s3, d3 = post({**BODY, "item": rows[1]["item"].split("#")[-1]})
        check("second item: a second twin, the first stays", s3 == 200 and d3.get("made") is True and d3.get("twin") != d.get("twin") and len(items()) == 2, (s3, d3))
        check("second item: the anchor is listed once", (T / "store/anchors.json").read_text().count(GM) == 1, (T / "store/anchors.json").read_text()[:400])

        # ---- the twin closed: the same shared item gets a new one (the mark is looked for on open items)
        f = next(p for p in (T / "store").glob("*/*.json") if json.loads(p.read_text())["metadata"].get("consent_twin") == d["pointer"])
        j = json.loads(f.read_text()); j["status"] = "completed"; f.write_text(json.dumps(j))
        s4, d4 = post(BODY)
        check("closed: a call after the twin closed makes a new one", s4 == 200 and d4.get("made") is True and d4.get("twin") not in (d.get("twin"), d3.get("twin")), (s4, d4))

        # ---- the shared board never changed
        check("shared board: untouched by every call", tree(SH / "store") == shared_before)
        check("shared board: still lists its two rows after the twins", len(httpx.get(f"http://127.0.0.1:{PORT}/client/consents", params={"member": "member-a"}, headers=shared_h, timeout=5).json()["consents"]) == 2)

        # ---- the client script
        import contextlib, io
        def fake_post(what, body, timeout=20.0):
            r = c.post("/client/" + what, json=body, headers=H)
            return r.status_code, (r.json() if r.headers.get("content-type", "").startswith("application/json") else r.text)
        client.post = fake_post
        def cli(*a):
            out, err = io.StringIO(), io.StringIO()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err): rc = client.main(["client.py", *a])
            return rc, out.getvalue(), err.getvalue()
        args = ["post", "consent-twin", "7", "--shared", BOARD_NAME, "--anchor", GM, "--source", "the mail thread", "--condition", "a reply", "--member", "member-a", "--project", "projects/alpha", "--sender", "agent-a"]
        rc, out, err = cli(*args)
        check("client: prints the twin made, exit 0", rc == 0 and out.strip().endswith(" made"), (rc, out, err))
        rc, out, err = cli(*args)
        check("client: a repeat prints the twin exists, exit 0", rc == 0 and out.strip().endswith(" exists"), (rc, out, err))
        rc, out, err = cli(*args[:-1], "someone-else")
        check("client: a refusal prints its reason on stderr, exit 1", rc == 1 and "Refused" in err, (rc, out, err))
        rc, out, err = cli("post", "consent-twin")
        check("client: no item prints the usage, exit 1", rc == 1 and "consent-twin" in err and "--shared" in err, (rc, out, err))
        check("client: the usage names it", "post consent-twin" in client._usage(), "")
finally:
    if child is not None and child.poll() is None:      # this child only: its own pid, never a name
        child.terminate()
        try: child.wait(timeout=10)
        except subprocess.TimeoutExpired:
            child.kill(); child.wait(timeout=10)
    if child is not None and child.stderr is not None: child.stderr.close()

print(f"\n{len(ran) - len(fails)}/{len(ran)} checks passed")
sys.exit(1 if fails else 0)
