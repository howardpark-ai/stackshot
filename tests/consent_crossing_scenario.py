"""The consent across two boards: the verdict that crosses, the twin item and how a consent ends.

Each part below was a suite of its own; tests/_parts.py runs each in a child process of its own (a fresh interpreter, scratch folder and config), so no part sees another's state.

    tests/run-suite consent_crossing  -> exit 0 / 1"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _parts


def part_consent_cross():
    """Scenario test for the verdict-only crossing of the personal-source consent (stage 3; service/consent_cross.py, `POST /client/consent-verdict`, client.py `post consent-verdict`) — made-up data, a temp
folder, the route through Starlette's test client and the client script in process, no live store, no network. The board is built as tests/consent_asks_scenario.py builds it: a shared board with
`[consent] enforce_from` set, items that wait on a mail thread, each with the consent record the member's answer B leaves.

  * the member (or a session in their agents) tells an item "arrived" after their own check: the item's wait is arrived and the consent record and the rest of the item stay as they were;
  * a notice writes one timeline line and marks nothing; a summary crosses only where the member ticked it, and is refused where they did not;
  * refused, each leaving the item as it was: a field outside the closed set (raw text in an unknown field), a forged consent id, the id of another item's consent, a record that names another item, a colleague
    (and a colleague's agent), a consent that was stopped, declined, only asked or never given, an item with no consent record at all, a verdict that is neither flag nor notice;
  * no refusal and no success writes the text that was sent in a refused field anywhere in the store;
  * the client script prints the server's line and exits 0, and prints the refusal and exits 1.

    tests/run-suite consent_crossing  → exit 0 / 1"""
    import json, logging, os, pathlib, re, subprocess, sys, time

    SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
    import _scratch, _instance
    sys.path.insert(0, STACK)
    tmp = _scratch.mkdtemp(prefix="consent-cross-"); T = pathlib.Path(tmp)
    BOARD = "https://board.example.org"
    ADA, BEA = "member-a@example.org", "member-b@example.org"
    toml = _instance.apply(_instance.base_toml())
    toml = toml.replace('session_links = "~/.local/state/salamander/fleet"', 'session_links = ""', 1); assert 'session_links = ""' in toml
    for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"),
                     ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"), ("project_touch", f"{tmp}/touch"), ("rules", f"{tmp}/RULES.md"), ("timezone", "Asia/Dubai")):
        toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
    toml = _instance.set_person(toml, "member-a")
    for pat, rep in ((r'(?m)^prefixes = .*$', 'prefixes = ["[work] "]'), (r'(?m)^board_url = "[^"]*"', f'board_url = "{BOARD}"'), (r'(?m)^base_url = "[^"]*"', f'base_url = "{BOARD}"'),
                     (r'(?m)^emails = \[[^\]]*\]', f'emails = ["{ADA}"]'), (r'(?m)^ui_open = true', 'ui_open = false'), (r'(?m)^panel = true', 'panel = false')):
        toml, n = re.subn(pat, rep, toml); assert n == 1, pat
    (T / "stackshot.toml").write_text(toml, encoding="utf-8")
    (T / "RULES.md").write_text("# rules\n\n" + "- a rule the connector serves, long enough to count as a rulebook.\n" * 20, encoding="utf-8")
    os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off", STACKSHOT_FLEET_DIR=f"{tmp}/fleet"); os.environ.pop("STACKSHOT_URL", None)
    for d in ("store/a", "fleet/a", "state/anchors", "brain/projects", "secrets", "touch", "locale"): (T / d).mkdir(parents=True)
    OWNER_S = "00000000-0000-4000-8000-000000000001"
    AGENT = "00000000-0000-4000-8000-000000000002"
    now = time.time()
    (T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "box-a", "claude": "1.0.0"}))
    (T / "fleet/a/sessions.json").write_text(json.dumps({OWNER_S: {"name": "alpha-build", "machine": "a", "seen": now}, AGENT: {"name": "alpha-main", "machine": "a", "seen": now},
        "00000000-0000-4000-8000-0000000000a1": {"name": "member-a", "machine": "a", "seen": now}, "00000000-0000-4000-8000-0000000000a2": {"name": "agent-a", "machine": "a", "seen": now}}))      # the member and their agent run on box-a: a verdict is taken only from a session on the machine of the token
    (T / "store/projects.json").write_text(json.dumps({"pages": {"projects/alpha": {"title": "Alpha", "name": "Alpha", "org": "work", "tags": [], "type": "project", "session": "alpha-main",
        "agents": {"alpha-build": "builds it"}, "back_agents": {"alpha-build": "builds it"}, "status": "active", "board": [], "board_open": 0}}}))
    (T / "brain/projects/alpha.md").write_text("---\ntitle: Alpha\n---\n\n# Alpha\n")
    # the test locale: ASCII only, every consent text wrapped as [x:...] so a page in it cannot be mistaken for English
    EN_CATALOG = json.loads((pathlib.Path(STACK) / "stackshot/web/i18n_catalog.json").read_text(encoding="utf-8"))
    (T / "locale/ko.json").write_text(json.dumps({k: "[x:" + v + "]" for k, v in EN_CATALOG.items() if k.startswith("consent.")}), encoding="utf-8")


    def item(i, subject="", status="open", **meta):
        (T / f"store/a/{i}.json").write_text(json.dumps({"id": str(i), "subject": f"[work] {subject or f'item a{i}'}", "description": "- A fixture item.", "status": status,
                                                         "updated": now - 3600, "state_updated": now - 3600, "confirmed": now - 3600,
                                                         "metadata": {"owner": OWNER_S, "project": "projects/alpha", **meta}}))


    GM = "gmail:0123456789abcdef"
    def waits(i, anchor=GM, **meta):
        base = dict(wait_kind="anchor", wait_anchor=anchor, wait_event="a reply with the signed document", ask_by="2099-01-01", mover="alpha-main", needs=[], next="alpha-main: wait for the partner's reply")
        base.update(meta)
        item(i, **base)
        d = json.loads((T / f"store/a/{i}.json").read_text()); d["created"] = now
        (T / f"store/a/{i}.json").write_text(json.dumps(d))

    RAW = "RAWMAILTEXT-quarterly figures attached, please sign by Friday"      # the text of a mail: it must never reach the store
    def rec(i, state="B", may="none", member="member-a", item_=None):
        return {"source": "the mail thread", "condition": "a reply", "item": item_ or f"a{i}", "member": member, "state": state, "may_cross": may}
    # 1 flag by the member; 2 notice by an agent; 3 flag with a ticked summary; 4 summary, no tick; 5 raw text in an unknown field; 6 forged and foreign ids; 7 colleague; 8 states that do not cross;
    # 9 no record; 10 a record that names another item; 11 an item that is not waiting on a personal source
    for i in (1, 2, 5, 6, 7, 9, 10, 11): waits(i)
    waits(3); waits(4)
    for i in (12, 13, 14, 15): waits(i)
    CONSENTS = {1: rec(1), 2: rec(2), 3: rec(3, may="summary"), 4: rec(4), 5: rec(5), 6: rec(6), 7: rec(7), 10: rec(10, item_="a5"),
                12: rec(12, "stopped"), 13: rec(13, "declined"), 14: rec(14, "asked"), 15: rec(15, "none")}
    for i, c in CONSENTS.items():
        d = json.loads((T / f"store/a/{i}.json").read_text()); d["metadata"]["consent"] = c; (T / f"store/a/{i}.json").write_text(json.dumps(d))
    item(11, subject="waits on a pull request, not a personal source", wait_kind="anchor", wait_anchor="https://github.com/example-org/example-repo/pull/7", wait_event="a merge",
         ask_by="2099-01-01", mover="alpha-main", needs=[], next="alpha-main: wait for the merge")
    d = json.loads((T / "store/a/11.json").read_text()); d["created"] = now; d["metadata"]["consent"] = rec(11); (T / "store/a/11.json").write_text(json.dumps(d))

    (T / "store/next-id").write_text("40"); (T / "store/anchors.json").write_text("{}")
    git = lambda *a: subprocess.run(["git", "-C", f"{tmp}/store", "-c", "user.name=t", "-c", "user.email=t@example.invalid", *a], check=True, capture_output=True)
    git("init", "-q"); git("add", "-A"); git("commit", "-q", "-m", "fixture")
    logging.disable(logging.INFO)
    fails, ran = [], []


    def check(name, cond, got=None):
        ran.append(name)
        if not cond:
            fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:900]}" if got is not None else ""), flush=True)


    def rd(i): return json.loads((T / f"store/a/{i}.json").read_text(encoding="utf-8"))
    def wr(i, d): (T / f"store/a/{i}.json").write_text(json.dumps(d))

    from stackshot.web import server
    from stackshot.core import config as _cfg
    import _door
    from stackshot.service import telling
    from stackshot.web import board_home
    from stackshot.web import publish as _web_publish
    from stackshot.web import page_debts as _web_page_debts
    from stackshot.web.tools import anchors as _wt_anchors, route as _wt_route
    from stackshot.model import consent as K
    from stackshot.fleet import client

    _web_publish._publish = _wt_anchors._publish = _wt_route._publish = lambda: None
    _web_page_debts._owing_note = lambda debtor: ""
    told = []
    telling.tell_woken = lambda gid, owner, note, tag="wake": told.append(gid)
    telling.tell_kind = lambda kind, gid, owner, note, tag="wake": None
    telling.tell_own_move = lambda gid, owner, note, **k: told.append(gid)
    telling.gate_result = lambda: ("", "")
    telling.tell_comment = lambda *a, **k: []
    _cfg.CFG["members"] = [{"name": "member-a", "emails": [ADA], "agents": ["agent-a"]}, {"name": "member-b", "aliases": ["MB"], "emails": [BEA], "agents": ["agent-b"]}]
    _cfg.CFG["consent"] = {"enforce_from": "2026-12-10"}
    _cfg.CFG["board"] = {**(_cfg.CFG.get("board") or {}), "kind": "shared"}

    from starlette.testclient import TestClient

    TOK = open(client.mint("box-a")).read().strip()
    H = {"Authorization": "Bearer " + TOK}
    def meta(i): return rd(i)["metadata"]
    def waiting(i): return meta(i).get("wait_kind") == "anchor" and bool(meta(i).get("wait_anchor"))
    def store_text(): return "".join(p.read_text(errors="replace") for p in sorted((T / "store").rglob("*")) if p.is_file() and ".git" not in p.parts)
    def history(i): return json.dumps(rd(i), sort_keys=True)      # the item as stored: its wait, its timeline and the words its turn recorded
    def timeline(i): return [e["text"] for e in meta(i).get("timeline", [])]
    DERIVED = ("phase", "waits_on", "timeline")      # fields a save derives from the rest of the item
    def core(i): return {k: v for k, v in rd(i)["metadata"].items() if k not in DERIVED}
    SNAP = {i: rd(i) for i in (*CONSENTS, 9, 11)}
    def untouched(i): return rd(i) == SNAP[i]
    def body(i, verdict="flag", consent=None, sender="member-a", **more):
        return {"item": f"a{i}", "consent": consent or f"a{i}", "verdict": verdict, "sender": sender, **more}

    with TestClient(server.mcp.http_app(), base_url=BOARD, raise_server_exceptions=False) as c:
        def send(b, hdr=H):
            r = c.post("/client/consent-verdict", json=b, headers=hdr)
            board_home._board_home_drop()
            try: return r.status_code, r.json()
            except Exception: return r.status_code, {"error": r.text}
        def refused(name, i, b, why=""):
            st, d = send(b)
            check(f"refused: {name}", st in (400, 404) and "Refused" in str(d.get("error")) and why in str(d.get("error")) and untouched(i), (st, d))
            return st, d

        check("fixture: five items wait on the mail thread with a consent record and none has arrived", all(waiting(i) and K.of(meta(i)) for i in (1, 2, 3, 4, 5, 6, 7)), [meta(i) for i in (1, 2)])
        st, d = send(body(1), {})
        check("no machine token: 401 and the item is untouched", st == 401 and untouched(1), (st, d))

        # ---- 1. the member tells the item "arrived" after their own mail check
        before = rd(1)
        st, d = send(body(1))
        check("flag from the member: 200", st == 200 and d.get("verdict") == "flag", (st, d))
        check("flag: the wait is arrived (no wait of that source is left on the item)", not waiting(1), meta(1))
        check("flag: the consent record is as it was", K.of(meta(1)) == CONSENTS[1], K.of(meta(1)))
        check("flag: the item records that a verdict arrived from the member's own check", "a verdict arrived" in history(1) and "member-a's own check" in history(1), history(1)[-600:])
        keep = ("subject", "description", "status")
        check("flag: subject, description and status are as they were", all(rd(1)[k] == before[k] for k in keep), rd(1))
        check("flag: no other item changed", all(untouched(i) for i in CONSENTS if i != 1), [i for i in CONSENTS if i != 1 and not untouched(i)])
        st, d = send(body(1))
        check("a second flag for the same wait changes nothing more (409, nothing to mark)", st == 409 and not waiting(1), (st, d))

        # ---- 2. a notice, from the member's agent
        before = rd(2)
        st, d = send(body(2, "notice", sender="agent-a"))
        check("notice from the member's agent: 200", st == 200 and d.get("verdict") == "notice", (st, d))
        check("notice: one timeline line says a verdict arrived from the member's own check, with no source text", timeline(2) == ["member-a's own check of the mail thread: a verdict arrived"], timeline(2))
        check("notice: the wait is still waiting and the record is as it was", waiting(2) and meta(2).get("wait_anchor") == before["metadata"]["wait_anchor"] and K.of(meta(2)) == CONSENTS[2], meta(2))
        check("notice: nothing else of the item changed (metadata but the timeline and what a save derives, subject, description and status)", core(2) == {k: v for k, v in SNAP[2]["metadata"].items() if k not in DERIVED} and all(rd(2)[k] == SNAP[2][k] for k in ("subject", "description", "status")), rd(2))

        # ---- 3. a summary the member ticked
        st, d = send(body(3, summary="the signed copy is in, nothing else needed", sender="agent-a"))
        check("flag with a ticked summary: 200 and the wait is arrived", st == 200 and not waiting(3), (st, d, meta(3)))
        check("the ticked summary is on the item", "the signed copy is in" in history(3), history(3)[-600:])
        refused("a summary of two lines", 5, body(5, summary="line one\nline two"), "one line")

        # ---- 4. a summary the member did not tick
        refused("a summary with no tick", 4, body(4, summary="the signed copy is in"), "ticked")
        st, d = send(body(4, summary="x" * 5, verdict="notice"))
        check("a summary on a notice with no tick is refused too", st == 400 and untouched(4), (st, d))
        st, d = send(body(4))
        check("the same verdict with no summary is taken", st == 200 and not waiting(4), (st, d))

        # ---- 5. raw text in an unknown field
        for f in ("body", "text", "mail", "snippet", "subject"):
            refused(f"mail text in the field {f!r}", 5, body(5, **{f: RAW}), "not a field")
        refused("mail text as the verdict", 5, body(5, verdict=RAW), "verdict")
        refused("mail text as the sender", 5, body(5, sender=RAW + "\nmore"), "sender")
        refused("a non-text consent id", 5, {**body(5), "consent": {"x": RAW}}, "consent")

        # ---- 6. forged and foreign consent ids
        refused("a forged consent id", 6, body(6, consent="a999"), "no such consent")
        refused("the id of another item's consent", 6, body(6, consent="a1"), "no such consent")
        refused("a consent id that is no id at all", 6, body(6, consent="not an id !"), "no such consent")
        st, d = send(body(8, consent="a8"))
        check("an item that has no file is refused", st == 404, (st, d))
        refused("a record copied from another item (it names a5)", 10, body(10, consent="a5"), "no such consent")
        refused("a record copied from another item (it names a5), the id of this item", 10, body(10), "no such consent")

        # ---- 7. a colleague, and whoever is not the member's own
        refused("a colleague", 7, body(7, sender="member-b"), "only member-a")
        refused("a colleague by alias", 7, body(7, sender="MB"), "only member-a")
        refused("a colleague's agent", 7, body(7, sender="agent-b"), "only member-a")
        refused("a session no member lists", 7, body(7, sender="alpha-main"), "only member-a")
        refused("the member's agent under another letter case (the registry's name is exact)", 7, body(7, sender="AGENT-A"), "registered on the machine")
        st, d = send(body(7, sender="agent-a"))
        check("the member's agent, as the registry names it, is taken", st == 200 and not waiting(7), (st, d))

        # ---- 7b. the sender must be a session registered on the machine the token stands for
        TOK_FAR = open(client.mint("box-far")).read().strip()
        refused_far = send(body(6, sender="agent-a"), {"Authorization": "Bearer " + TOK_FAR})
        check("a session of the member's on another machine than the token's is refused", refused_far[0] == 400 and "registered on the machine" in str(refused_far[1]) and untouched(6), refused_far)
        _cfg.CFG["members"][0] = {**_cfg.CFG["members"][0], "agents": ["agent-a", "agent-ghost"]}
        st, d = send(body(6, sender="agent-ghost"))
        check("an agent the member lists, that no session carries, is refused", st == 400 and "registered on the machine" in str(d) and untouched(6), (st, d))
        _cfg.CFG["members"][0] = {**_cfg.CFG["members"][0], "agents": ["agent-a"]}

        # ---- 8. a consent that does not let anything cross
        for i, state in ((12, "stopped"), (13, "declined"), (14, "asked"), (15, "none")):
            refused(f"a consent in state {state}", i, body(i), "not given")
        refused("no consent record at all (an item as it always was)", 9, body(9), "no such consent")
        refused("a verdict that is neither flag nor notice", 6, body(6, verdict="arrived"), "verdict")
        check("a wait on a pull request is not a personal source: a flag marks nothing and says so", send(body(11))[0] == 409 and untouched(11), meta(11))

        # ---- 9. nothing that was sent as raw text is in the store
        check("no refused text is anywhere in the store", "RAWMAILTEXT" not in store_text(), "")
        check("no item that was only refused changed", all(untouched(i) for i in (5, 6, 9, 10, 12, 13, 14, 15)), [i for i in (5, 6, 9, 10, 12, 13, 14, 15) if not untouched(i)])

        # ---- 10. the client script
        import contextlib, io
        def cli(*a):
            client.post = lambda what, b, timeout=20.0: (lambda r: (r.status_code, r.json()))(c.post("/client/" + what, json=b, headers=H))
            out, err = io.StringIO(), io.StringIO()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err): rc = getattr(client, "consent_verdict", lambda argv: (print("no such call", file=sys.stderr), 2)[1])(list(a))
            board_home._board_home_drop()
            return rc, out.getvalue(), err.getvalue()
        waits(20); (T / "store/a/20.json").write_text(json.dumps({**json.loads((T / "store/a/20.json").read_text()), "metadata": {**json.loads((T / "store/a/20.json").read_text())["metadata"], "consent": rec(20, may="summary")}}))
        rc, out, err = cli("a20", "--consent", "a20", "--verdict", "notice", "--sender", "agent-a", "--summary", "the reply is in")
        check("client: a notice is sent, the server's line is printed, exit 0", rc == 0 and "a verdict arrived" in out and "the reply is in" in out, (rc, out, err))
        rc, out, err = cli("a20", "--consent", "a21", "--verdict", "flag", "--sender", "agent-a")
        check("client: a refusal is printed on stderr, exit 1", rc == 1 and "no such consent" in err and not out, (rc, out, err))
        rc, out, err = cli("a20", "--verdict", "flag")
        check("client: a call with no consent id and no sender prints the usage, exit 1", rc == 1 and "usage" in err, (rc, out, err))
        check("client: the usage text names the call and its fields", all(w in getattr(client, "CONSENT_VERDICT_USAGE", "") for w in ("consent-verdict", "--consent", "--verdict", "--sender", "--summary")), getattr(client, "CONSENT_VERDICT_USAGE", ""))

        # ---- 11. [consent] enforce_from unset: an item with no consent record is as it always was
        _cfg.CFG["consent"] = {}
        st, d = send(body(9))
        check("with enforce_from unset an item with no record is refused as before and unchanged", st == 400 and rd(9)["metadata"].get("consent") is None, (st, d))

    print(f"\n{len(ran) - len(fails)}/{len(ran)} checks passed")
    sys.exit(1 if fails else 0)


def part_consent_twin():
    """Scenario test for the consent twin (stage 4b: service/consent_twin.py, `POST /client/consent-twin`, client.py `post consent-twin`) on two real board stores — made-up data, temp folders, no live store.

Two boards, two processes. The SHARED board runs as a child of this file (tests/_twoboards.py: a real uvicorn server on a local port, a real store holding two
items whose consent is state A for member-a). The PERSONAL board is this process (member-a's own board: one member, kind personal), its routes through Starlette's test client. The test reads the shared board's
`GET /client/consents` over HTTP, hands the row to the personal board's `POST /client/consent-twin`, and checks:

  * a first call makes one twin on the personal board: the anchor is on the project's anchors, the item waits on it, carries the mark `consent_twin = "<board>#<item>"`, and holds no text of the shared item;
  * while the board's `back` field is set the twin of a project of the board's front agent is made too: the front agent keeps it, the back session moves it;
  * a repeat call answers the same twin and writes nothing; a second shared item makes a second twin (the anchor is already on the project);
  * each refusal (a field outside the nine, a state other than A, another member, another sender, an anchor that is not the member's own, no such project, `enforce_from` unset, a shared board, no token)
    leaves the personal store exactly as it was;
  * nothing the personal board does touches the shared store;
  * `client.py post consent-twin` prints the twin, and the usage names it.

    tests/run-suite consent_crossing  → exit 0 / 1"""
    import json, logging, os, pathlib, re, sys, time

    SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
    import _scratch
    import _twoboards as TB
    sys.path.insert(0, STACK)
    GM, SHARED_SUBJECT = TB.GM, TB.SHARED_SUBJECT

    # ---- the parent: the personal board here, the shared board as a child
    tmp = _scratch.mkdtemp(prefix="consent-twin-"); T = pathlib.Path(tmp)
    PPORT = TB.free_port()
    TB.build("personal", tmp, PPORT)
    logging.disable(logging.INFO)
    fails, ran = [], []


    def check(name, cond, got=None):
        ran.append(name)
        if not cond:
            fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:900]}" if got is not None else ""), flush=True)


    tree = TB.tree


    def personal_state(): return tree(T / "store") + (T / "store/anchors.json").read_text() + (T / "store/next-id").read_text()


    sh = TB.Shared(tmp)
    try:
        sh.__enter__()
        import httpx
        shared_h = sh.h()
        rows = sh.rows()
        check("shared board: the child serves and lists the state-A rows of member-a", bool(rows) and len(rows) == 2, rows)
        if not rows:
            raise SystemExit(1)
        SH, PORT = sh.dir, sh.port
        shared_before = tree(SH / "store")
        ROW = rows[0]
        check("shared board: a row names the item, anchor, condition, member and source, no text", set(ROW) == {"item", "anchor", "condition", "member", "source"} and ROW["anchor"] == GM and SHARED_SUBJECT not in json.dumps(rows), ROW)
        BOARD_NAME, ITEM = ROW["item"].split("#") if "#" in ROW["item"] else ("shared-board", ROW["item"])      # the shown id has no board prefix on a one-board instance

        from stackshot.core import config as _cfg
        import _door
        from stackshot.fleet import client
        TB.wire("personal")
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

            # ---- the project's front agent is the board's one front agent and stands behind its back session (the board's `back` field): the twin is made all the same, kept by the front agent and moved by the back session
            def close_twins():
                for p in (T / "store").glob("*/*.json"):
                    j = json.loads(p.read_text())
                    if j["metadata"].get("consent_twin") == d["pointer"]: j["status"] = "completed"; p.write_text(json.dumps(j))
            def mover_of(answer):
                m_ = next(j["metadata"] for g, j in items().items() if g == re.sub(r"[^0-9]", "", answer.get("twin", "")))
                return sr._session_label(m_["mover"]), sr._session_label(m_["owner"])
            from stackshot.fleet import sessions_registry as sr
            front_was = _cfg.CFG.get("front")
            try:
                for back, mover in (("alpha-build", "alpha-build"), ("", "alpha-main")):
                    close_twins(); _door.front({"agent": "alpha-main", **({"back": back} if back else {})})
                    s5, d5 = post(BODY)
                    check(f"`back` {back or 'not set'}: the twin is made, kept by the front agent and moved by {mover}", s5 == 200 and d5.get("made") is True and mover_of(d5) == (mover, "alpha-main"), (s5, d5))
            finally:
                _door.front(front_was)
                if front_was is None: _cfg.CFG.pop("front", None)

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
        sh.__exit__(None, None, None)

    print(f"\n{len(ran) - len(fails)}/{len(ran)} checks passed")
    sys.exit(1 if fails else 0)


def part_consent_two_board():
    """Scenario test for the whole path of the personal-source consent, A (stage 4c) on two real boards — made-up data, temp folders, no live store.

The SHARED board is a child server (tests/_twoboards.py): three items that wait on member-a's mail thread: items 1 and 2 in consent state A, item 3 in state B with a summary the member ticked. The PERSONAL board is this process
(one member, kind personal), its routes through Starlette's test client; `client.py` runs in this process, and a call with `--board shared` goes over HTTP to the child with that board's own token.

  * the path: `get consents` on the shared board lists the rows; the personal board makes a twin of each (`post consent-twin`); the member's agent sends the verdict
    to the shared board (`post consent-verdict ... --board shared`); the shared item's wait has arrived and its consent record is as it was;
  * only the verdict crosses: text sent in a field the call does not take, or as the verdict or sender, is refused and found in neither store; a summary crosses only for the consent the member ticked it for;
  * the sender is a session the shared board's registry holds on the machine of the token: the member's agent on another machine, an agent no session carries, a colleague and a name no one carries are
    refused, each leaving both stores exactly as they were; a second verdict for a wait that has arrived is refused (409) and changes nothing;
  * `post consent-twin --board shared` goes to the shared board, which refuses it (it is not a personal board) and writes nothing;
  * two concurrent `post consent-twin` for one shared item make one twin;
  * nothing the member's agent sends carries source text: neither store holds the marker text.

    tests/run-suite consent_crossing  → exit 0 / 1"""
    import contextlib, io, json, logging, os, pathlib, re, sys, threading

    SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
    import _scratch
    import _twoboards as TB
    sys.path.insert(0, STACK)
    GM = TB.GM
    RAW = "RAWMAILBODY-7f3a the signed copy is attached and the price is 40"

    tmp = _scratch.mkdtemp(prefix="consent-two-"); T = pathlib.Path(tmp)
    PPORT = TB.free_port()
    TB.build("personal", tmp, PPORT)
    logging.disable(logging.INFO)
    fails, ran = [], []


    def check(name, cond, got=None):
        ran.append(name)
        if not cond:
            fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:900]}" if got is not None else ""), flush=True)


    def tree_text(root):
        return "".join(p.read_text(errors="replace") for p in sorted(pathlib.Path(root).rglob("*")) if p.is_file() and ".git" not in p.parts)


    def personal_state(): return TB.tree(T / "store")


    sh = TB.Shared(tmp, items=3)
    try:
        sh.__enter__()
        SHS = sh.dir / "store"
        def shared_state(): return TB.tree(SHS)
        def sitem(i): return json.loads((SHS / f"a/{i}.json").read_text())
        def swaits(i): return sitem(i)["metadata"].get("wait_kind") == "anchor" and bool(sitem(i)["metadata"].get("wait_anchor"))

        from stackshot.core import config as _cfg
        import _door
        from stackshot.fleet import client
        TB.wire("personal")
        from stackshot.web import server
        from starlette.testclient import TestClient

        rows = sh.rows()
        check("shared board: two state-A rows of member-a, none with text", len(rows) == 2 and all(set(r) == {"item", "anchor", "condition", "member", "source"} for r in rows) and TB.SHARED_SUBJECT not in json.dumps(rows), rows)

        # the machine's own board is this process; another board of this machine, `shared`, is called at the child's address with its own token
        (T / "boards/shared/puller").mkdir(parents=True); (T / "boards/shared/secrets").mkdir()
        (T / "boards/shared/puller/stackshot.toml").write_text(f'[paths]\nsecrets = "{T}/boards/shared/secrets"\n[client]\nurl = "{sh.url}"\n')
        (T / "boards/shared/secrets/client.token").write_text(sh.token + "\n")
        _cfg.CFG["board_create"] = {"boards_dir": str(T / "boards")}

        TOK = open(client.mint("box-far")).read().strip()
        H = {"Authorization": "Bearer " + TOK}
        real_post = client.post
        with TestClient(server.mcp.http_app(), base_url="http://127.0.0.1") as c:
            def own_post(what, body, timeout=20.0):
                r = c.post("/client/" + what, json=body, headers=H)
                return r.status_code, (r.json() if r.headers.get("content-type", "").startswith("application/json") else r.text)
            def post(what, body, timeout=20.0):      # a call for another board (a token file in the call's state) is the real one, over HTTP; the own board's goes to the test client
                return real_post(what, body, timeout) if client._CALL.get("token_file") else own_post(what, body, timeout)
            client.post = post
            def cli(*a):
                out, err = io.StringIO(), io.StringIO()
                with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err): rc = client.main(["client.py", *a])
                return rc, out.getvalue(), err.getvalue()
            def pitems(): return {p.stem: json.loads(p.read_text()) for p in sorted((T / "store").glob("*/*.json"))}
            def twin_of(pointer): return next((k for k, v in pitems().items() if (v["metadata"] or {}).get("consent_twin") == pointer), "")
            def twin_args(r, who="agent-a"):
                return ["post", "consent-twin", r["item"], "--shared", "shared", "--anchor", r["anchor"], "--source", r["source"], "--condition", r["condition"], "--member", r["member"], "--project", "projects/alpha", "--sender", who]
            def verdict_args(i, verdict="flag", who="agent-a", *more):
                return ["post", "consent-verdict", f"a{i}", "--consent", f"a{i}", "--verdict", verdict, "--sender", who, "--board", "shared", *more]

            def both_unchanged(name, fn):
                before = (personal_state(), shared_state())
                out = fn()
                check(name, (personal_state(), shared_state()) == before, out)
                return out

            # ---- 1. the twins: one per shared item, on the personal board
            R1, R2 = rows
            rc, out, err = cli(*twin_args(R1))
            check("twin: the member's agent makes the twin of item 1 on the personal board", rc == 0 and out.strip().endswith(" made") and twin_of("shared#" + R1["item"]), (rc, out, err))
            check("twin: the twins hold no text of the shared items", TB.SHARED_SUBJECT not in tree_text(T / "store"), "")
            tw1 = twin_of("shared#" + R1["item"])
            check("twin: it waits on the member's anchor", pitems()[tw1]["metadata"].get("wait_anchor") == GM and pitems()[tw1]["status"] == "open", pitems()[tw1]["metadata"])

            # ---- 2. `--board`: the call goes where it is told, and the shared board is not a personal board
            rc, out, err = both_unchanged("board flag: a twin asked of the shared board writes nothing on either board", lambda: cli(*twin_args(R2), "--board", "shared"))
            check("board flag: the shared board answers, refusing, with exit 1", rc == 1 and "not a personal board" in err, (rc, out, err))
            check("board flag: no twin of item 2 on the personal board", twin_of("shared#" + R2["item"]) == "", "")

            # ---- 3. two concurrent calls for one shared item make one twin
            results = []
            def go(): results.append(own_post("consent-twin", {"board": "shared", "item": R2["item"], "anchor": R2["anchor"], "source": R2["source"], "condition": R2["condition"], "member": "member-a",
                                                               "state": "A", "project": "projects/alpha", "sender": "agent-a"}))
            ts = [threading.Thread(target=go) for _ in range(2)]
            [t.start() for t in ts]; [t.join(timeout=60) for t in ts]
            check("concurrent: both calls answer 200, one made and one existing", sorted(d.get("made") for s, d in results) == [False, True] and all(s == 200 for s, d in results), results)
            check("concurrent: one twin of item 2", len([1 for v in pitems().values() if (v["metadata"] or {}).get("consent_twin") == "shared#" + R2["item"]]) == 1, list(pitems()))

            # ---- 4. the refusals of the verdict, each leaving both stores as they were
            def refused(name, args, token_far=False, why="Refused", status_word=None):
                if token_far:      # the member's agent on a machine where no session of it runs: that machine's token for the shared board
                    (T / "boards/shared/secrets/client.token").write_text(sh.token_far + "\n")
                try: rc, o, e = both_unchanged(f"refused: {name} leaves both stores as they were", lambda: cli(*args))
                finally: (T / "boards/shared/secrets/client.token").write_text(sh.token + "\n")
                check(f"refused: {name}", rc == 1 and why in e, (rc, o, e))
            refused("an agent of the member on another machine than the token's", verdict_args(1), token_far=True, why="registered on the machine")
            refused("a colleague", verdict_args(1, who="member-b"), why="only member-a")
            refused("a colleague's agent", verdict_args(1, who="agent-b"), why="only member-a")
            refused("a name no member lists", verdict_args(1, who="alpha-main"), why="only member-a")
            refused("a verdict that is neither flag nor notice", verdict_args(1, verdict="arrived"), why="verdict")
            refused("the text of the mail as the verdict", verdict_args(1, verdict=RAW), why="verdict")
            refused("a summary where the member did not tick one", verdict_args(1, "notice", "agent-a", "--summary", RAW[:60]), why="summary")
            refused("a consent id that is not the item's", ["post", "consent-verdict", "a1", "--consent", "a2", "--verdict", "flag", "--sender", "agent-a", "--board", "shared"], why="no such consent")
            st, d = both_unchanged("refused: a field the call does not take, with mail text in it, writes nothing", lambda: sh.post("consent-verdict", {"item": "a1", "consent": "a1", "verdict": "flag", "sender": "agent-a", "text": RAW}))
            check("refused: the extra field is named and refused", st == 400 and "not a field" in str(d), (st, d))
            st, d = both_unchanged("refused: no token writes nothing", lambda: sh.post("consent-verdict", {"item": "a1", "consent": "a1", "verdict": "flag", "sender": "agent-a"}, headers={}))
            check("refused: no token is 401", st == 401, (st, d))

            # ---- 5. the verdicts: a flag for item 1, a notice with a ticked summary for item 3
            check("shared: items 1 and 3 still wait", swaits(1) and swaits(3))
            rc, out, err = cli(*verdict_args(1))
            check("verdict: the member's agent flags item 1 through `--board shared`, exit 0", rc == 0 and "marked" in out, (rc, out, err))
            check("verdict: the wait of item 1 has arrived and its consent record is as it was", not swaits(1) and sitem(1)["metadata"]["consent"]["state"] == "A" and sitem(1)["metadata"]["consent"]["may_cross"] == "none", sitem(1)["metadata"])
            check("verdict: the item says a verdict arrived from the member's own check, nothing more", "a verdict arrived" in json.dumps(sitem(1)) and RAW not in json.dumps(sitem(1)), "")
            rc, out, err = cli(*verdict_args(3, "notice", "agent-a", "--summary", "the signed copy is in"))
            check("verdict: a notice with the summary the member ticked for item 3 is taken", rc == 0 and "the signed copy is in" in out and swaits(3), (rc, out, err))
            check("verdict: a notice marks no wait", swaits(3), sitem(3)["metadata"])
            rc, o2, e2 = both_unchanged("verdict: a second flag for an item whose wait has arrived writes nothing", lambda: cli(*verdict_args(1)))
            check("verdict: and is refused", rc == 1 and "[409]" in e2 or "does not wait" in e2, (rc, o2, e2))
            check("verdict: item 2, never told, still waits and is untouched", swaits(2), sitem(2)["metadata"])

            # ---- 6. no source text anywhere
            check("no text: neither store holds the marker text", RAW[:16] not in tree_text(SHS) and RAW[:16] not in tree_text(T / "store"), "")
            check("no text: the shared store holds none of the personal board's words and the personal none of the shared subject", TB.SHARED_SUBJECT not in tree_text(T / "store"), "")
    finally:
        client_post = None
        sh.__exit__(None, None, None)

    print(f"\n{len(ran) - len(fails)}/{len(ran)} checks passed")
    sys.exit(1 if fails else 0)


def part_consent_end():
    """Scenario test for the end of a personal-source consent (stage 5): the member stops it, or the shared item closes, and the twin on the personal board goes — made-up data, temp folders, no live store.

Two boards as in tests/consent_crossing_scenario.py (tests/_twoboards.py): the SHARED board is a child server with four items that wait on member-a's mail thread (items 1, 2 and 4 in consent state A, item 3 in
state B with a ticked summary); the PERSONAL board is this process (one member, kind personal), its routes through Starlette's test client. `client.py` runs here; a call with `--board shared` goes over HTTP.

  * stop (shared board): the member's agent on the calling machine stops a given consent (`post consent-stop`): the record is stopped with nothing that may cross, one timeline line says so, the item stays open,
    a later verdict is refused and `get consents` no longer lists it; a consent that is not given, a colleague, a wrong machine, another item's consent id and a field outside the three each leave the shared store as it was;
  * end (personal board, `post consent-twin-end`): twins of the shared board whose item is absent from the list `get consents` gave are ended; a twin of another board and a twin whose item is listed are not;
    log-only until `[consent] end_twins_from` (unset, or a day to come): the call says what it would end and changes nothing, the answer says `live` false;
  * the anchor: the first twin put it on the project and the second found it there; the anchor stays while one twin waits on it and goes with the last; an anchor the member had before the twin is never taken off;
  * refusals leave BOTH stores as they were: the shared board refuses `consent-twin-end` (it is not personal), a colleague, a wrong machine, a body field outside the three, `[consent] enforce_from` unset;
  * a shared item that closed (its file now completed, as the shared board's own close writes it) ends its twin the same way.

    tests/run-suite consent_crossing  → exit 0 / 1"""
    import contextlib, datetime as dt, io, json, logging, os, pathlib, sys

    SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
    import _scratch
    import _twoboards as TB
    sys.path.insert(0, STACK)
    GM = TB.GM

    tmp = _scratch.mkdtemp(prefix="consent-end-"); T = pathlib.Path(tmp)
    TB.build("personal", tmp, TB.free_port())
    logging.disable(logging.INFO)
    fails, ran = [], []


    def check(name, cond, got=None):
        ran.append(name)
        if not cond:
            fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:900]}" if got is not None else ""), flush=True)


    def state(root):      # what a refusal must not change: the items, the anchors and the counter (the state dir's logs are not the store)
        return TB.tree(root / "store"), (root / "store/anchors.json").read_text() if (root / "store/anchors.json").exists() else ""


    sh = TB.Shared(tmp, items=4)
    try:
        sh.__enter__()
        SHD = sh.dir
        sitem = lambda i: json.loads((SHD / f"store/a/{i}.json").read_text())

        from stackshot.core import config as _cfg
        import _door
        from stackshot.fleet import client
        TB.wire("personal")
        from stackshot.web import server
        from starlette.testclient import TestClient

        (T / "boards/shared/puller").mkdir(parents=True); (T / "boards/shared/secrets").mkdir()
        (T / "boards/shared/puller/stackshot.toml").write_text(f'[paths]\nsecrets = "{T}/boards/shared/secrets"\n[client]\nurl = "{sh.url}"\n')
        (T / "boards/shared/secrets/client.token").write_text(sh.token + "\n")
        _cfg.CFG["board_create"] = {"boards_dir": str(T / "boards")}

        H = {"Authorization": "Bearer " + open(client.mint("box-a")).read().strip()}
        HFAR = {"Authorization": "Bearer " + open(client.mint("box-far")).read().strip()}
        real_post = client.post
        with TestClient(server.mcp.http_app(), base_url="http://127.0.0.1") as c:
            def own_post(what, body, far=False):
                r = c.post("/client/" + what, json=body, headers=HFAR if far else H)
                return r.status_code, (r.json() if r.headers.get("content-type", "").startswith("application/json") else r.text)
            client.post = lambda what, body, timeout=20.0: real_post(what, body, timeout) if client._CALL.get("token_file") else own_post(what, body)
            def cli(*a):
                out, err = io.StringIO(), io.StringIO()
                with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err): rc = client.main(["client.py", *a])
                return rc, out.getvalue(), err.getvalue()
            def pitems(): return {p.stem: json.loads(p.read_text()) for p in sorted((T / "store").glob("*/*.json"))}
            def twin_of(pointer): return next((k for k, v in pitems().items() if (v["metadata"] or {}).get("consent_twin") == pointer and v["status"] == "open"), "")
            def p_anchors(): return [e["url"] for e in json.loads((T / "store/anchors.json").read_text()).get("projects/alpha", [])]
            def twin_args(r): return ["post", "consent-twin", r["item"], "--shared", "shared", "--anchor", r["anchor"], "--source", r["source"], "--condition", r["condition"], "--member", r["member"], "--project", "projects/alpha", "--sender", "agent-a"]
            def stop_args(i, who="agent-a", cid=None): return ["post", "consent-stop", f"a{i}", "--consent", cid or f"a{i}", "--sender", who, "--board", "shared"]
            def end_args(active, who="agent-a", *more, board="shared"): return ["post", "consent-twin-end", "--shared", board, "--active", active, "--sender", who, *more]
            def active_now(): return ",".join(r["item"] for r in sh.rows()) or "-"
            def both_unchanged(name, fn):
                before = (state(T), state(SHD))
                out = fn()
                check(name, (state(T), state(SHD)) == before, out)
                return out

            _cfg.CFG["consent"] = {"enforce_from": "2026-12-10"}      # the personal board's own view; the shared child has its own
            rows = sh.rows()
            R1, R2, R4 = rows
            check("shared board: three state-A rows (items 1, 2 and 4; 3 is state B)", [r["item"] for r in rows] == ["a1", "a2", "a4"], rows)

            # ---- 1. two twins on one anchor: the first adds it, the second finds it there
            rc, o, e = cli(*twin_args(R1)); tw1 = twin_of("shared#a1")
            check("twin of item 1 is made and its anchor added by the twin", rc == 0 and tw1 and pitems()[tw1]["metadata"].get("consent_twin_anchor") == "added" and GM in p_anchors(), (rc, o, e, p_anchors()))
            rc, o, e = cli(*twin_args(R2)); tw2 = twin_of("shared#a2")
            check("twin of item 2 finds the anchor there and carries the mark on (the last twin takes it off)", rc == 0 and tw2 and pitems()[tw2]["metadata"].get("consent_twin_anchor") == "added", (rc, o, e, pitems().get(tw2)))
            rc, o, e = cli("post", "consent-twin", "a1", "--shared", "other", "--anchor", R1["anchor"], "--source", R1["source"], "--condition", R1["condition"], "--member", "member-a", "--project", "projects/alpha", "--sender", "agent-a")
            tw_other = twin_of("other#a1")
            check("a twin of ANOTHER shared board exists (its pointer names that board)", rc == 0 and tw_other, (rc, o, e))

            # ---- 2. refusals of stop, each leaving both stores as they were
            def refused(name, args, why, far=False):
                rc, o, e = both_unchanged(f"refused: {name}: both stores unchanged", lambda: cli(*args))
                check(f"refused: {name}", rc == 1 and why in e, (rc, o, e))
            refused("a colleague stops it", stop_args(1, who="member-b"), "only member-a")
            refused("a consent id that is not the item's", stop_args(1, cid="a2"), "no such consent")
            refused("an item that is not open", stop_args(99), "not an open item")
            refused("a name no member lists", stop_args(1, who="alpha-main"), "only member-a")
            (T / "boards/shared/secrets/client.token").write_text(sh.token_far + "\n")
            try: refused("the member's agent from another machine than the token's", stop_args(1), "registered on the machine")
            finally: (T / "boards/shared/secrets/client.token").write_text(sh.token + "\n")
            st, d = both_unchanged("refused: a field the call does not take writes nothing", lambda: sh.post("consent-stop", {"item": "a1", "consent": "a1", "sender": "agent-a", "text": "RAWMAILBODY"}))
            check("refused: the extra field is named", st == 400 and "not a field" in str(d), (st, d))
            st, d = both_unchanged("refused: no token writes nothing", lambda: sh.post("consent-stop", {"item": "a1", "consent": "a1", "sender": "agent-a"}, headers={}))
            check("refused: no token is 401", st == 401, (st, d))

            # ---- 3. stop: item 1 on the shared board
            rc, o, e = cli(*stop_args(1))
            m1 = sitem(1)["metadata"]
            check("stop: exit 0 and the line says stopped", rc == 0 and "stopped" in o, (rc, o, e))
            check("stop: the record is stopped, nothing may cross, the item is open and still waits", m1["consent"]["state"] == "stopped" and m1["consent"]["may_cross"] == "none" and sitem(1)["status"] == "open" and m1.get("wait_anchor"), m1)
            check("stop: one timeline line says the member stopped it", "stopped the consent" in json.dumps(sitem(1)), "")
            check("stop: `get consents` no longer lists item 1", [r["item"] for r in sh.rows()] == ["a2", "a4"], sh.rows())
            refused("a verdict for a stopped consent", ["post", "consent-verdict", "a1", "--consent", "a1", "--verdict", "flag", "--sender", "agent-a", "--board", "shared"], "stopped")
            refused("a second stop of a stopped consent", stop_args(1), "not given")
            check("stop: item 2's consent is untouched", sitem(2)["metadata"]["consent"]["state"] == "A", sitem(2)["metadata"])

            # ---- 4. end, log-only: end_twins_from unset, and a day to come
            for label, val in (("unset", None), ("a day to come", (dt.date.today() + dt.timedelta(days=30)).isoformat())):
                _cfg.CFG["consent"] = {"enforce_from": "2026-12-10", **({"end_twins_from": val} if val else {})}
                before = (state(T), state(SHD))
                rc, o, e = cli(*end_args(active_now()))
                check(f"log-only ({label}): the answer lists the twin it would end", rc == 0 and "would end (log-only)" in o and o.count("would end") == 1, (rc, o, e))
                check(f"log-only ({label}): both stores are as they were, the twin is open", (state(T), state(SHD)) == before and twin_of("shared#a1") == tw1, (o, e))
                check(f"log-only ({label}): a stderr line says it would end", "would end" in e, e)

            # ---- 5. end, live: today
            today = dt.datetime.now(_cfg.tz()).date().isoformat()
            _cfg.CFG["consent"] = {"enforce_from": "2026-12-10", "end_twins_from": today}
            refused("a colleague ends twins", end_args(active_now(), who="member-b"), "member")
            refused("a sender no session carries", end_args(active_now(), who="ghost"), "member")
            st, d = both_unchanged("refused: a field outside the three writes nothing", lambda: own_post("consent-twin-end", {"board": "shared", "active": [], "sender": "agent-a", "text": "x"}))
            check("refused: the extra field is named (400)", st == 400 and "not a field" in str(d), (st, d))
            st, d = both_unchanged("refused: a wrong machine writes nothing", lambda: own_post("consent-twin-end", {"board": "shared", "active": [], "sender": "agent-a"}, far=True))
            check("refused: wrong machine is 400", st == 400 and "registered on the machine" in str(d), (st, d))
            st, d = both_unchanged("refused: the shared board is not a personal board", lambda: sh.post("consent-twin-end", {"board": "shared", "active": [], "sender": "agent-a"}))
            check("refused: shared board says so", st == 400 and "not a personal board" in str(d), (st, d))
            _cfg.CFG["consent"] = {"end_twins_from": today}
            st, d = both_unchanged("refused: enforce_from unset writes nothing", lambda: own_post("consent-twin-end", {"board": "shared", "active": [], "sender": "agent-a"}))
            check("refused: unset enforce_from is 400", st == 400 and "enforce_from" in str(d), (st, d))
            _cfg.CFG["consent"] = {"enforce_from": "2026-12-10", "end_twins_from": today}

            rc, o, e = cli(*end_args(active_now()))
            pi = pitems()
            check("end: twin 1 is ended (completed), twin 2 and the other board's twin stay open", rc == 0 and pi[tw1]["status"] == "completed" and pi[tw2]["status"] == "open" and pi[tw_other]["status"] == "open", (rc, o, e))
            check("end: the anchor stays while twin 2 waits on it", GM in p_anchors(), p_anchors())
            rc, o, e = cli(*end_args(active_now()))
            check("end: a repeat ends nothing", rc == 0 and "no twin to end" in o, (rc, o, e))

            # ---- 6. the shared item closes: its file is completed as a close writes it
            s2 = sitem(2); s2["status"] = "completed"; (SHD / "store/a/2.json").write_text(json.dumps(s2))
            check("closed: `get consents` no longer lists item 2", [r["item"] for r in sh.rows()] == ["a4"], sh.rows())
            rc, o, e = cli(*end_args(active_now()))
            check("closed: twin 2 is ended", rc == 0 and pitems()[tw2]["status"] == "completed", (rc, o, e))
            check("closed: the anchor stays while the other board's twin waits on it, and that twin was never touched", GM in p_anchors() and pitems()[tw_other]["status"] == "open", p_anchors())
            rc, o, e = cli(*end_args("-", board="other"))
            check("closed: ended for the other board, its last twin takes the anchor off (the twins put it there)", rc == 0 and pitems()[tw_other]["status"] == "completed" and GM not in p_anchors(), (rc, o, e, p_anchors()))
            check("closed: nothing on the personal board still waits on the source", not [1 for v in pitems().values() if v["status"] == "open" and (v["metadata"] or {}).get("wait_anchor") == GM], "")

            # ---- 7. an anchor the member had before is never taken off
            from stackshot.web.tools import anchors as _wt
            _wt._anchors("projects/alpha", [GM], None, None, "member-a")
            rc, o, e = cli(*twin_args(R4)); tw4 = twin_of("shared#a4")
            check("had: the twin of item 4 finds the member's own anchor and says so", rc == 0 and tw4 and pitems()[tw4]["metadata"].get("consent_twin_anchor") == "had", (rc, o, e, pitems().get(tw4)))
            rc, o, e = cli(*stop_args(4))
            check("had: item 4 is stopped on the shared board", rc == 0 and sitem(4)["metadata"]["consent"]["state"] == "stopped", (rc, o, e))
            rc, o, e = cli(*end_args(active_now()))
            check("had: the twin ends and the member's anchor stays", rc == 0 and pitems()[tw4]["status"] == "completed" and GM in p_anchors(), (rc, o, e, p_anchors()))
            check("had: item 3 (state B, no twin) still holds its consent", sitem(3)["metadata"]["consent"]["state"] == "B", sitem(3)["metadata"])
    finally:
        sh.__exit__(None, None, None)

    print(f"\n{len(ran) - len(fails)}/{len(ran)} checks passed")
    sys.exit(1 if fails else 0)


_parts.main(__file__, "consent_crossing", [("consent_cross", part_consent_cross, []), ("consent_twin", part_consent_twin, []), ("consent_two_board", part_consent_two_board, []), ("consent_end", part_consent_end, [])])
