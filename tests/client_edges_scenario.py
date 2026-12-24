"""Edges of the client routes: a tapped answer and the fail-closed cases.

Each part below was a suite of its own; tests/_parts.py runs each in a child process of its own (a fresh interpreter, scratch folder and config), so no part sees another's state.

    tests/run-suite client_edges  -> exit 0 / 1"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _parts


def part_client_answer():
    """Scenario test for `POST /client/answer` (web/client_answer.py): the sala app's tap on a decision card, recorded as the owner's answer through the board's own answer path, and for the `ask_ref` field of `GET /client/items/{key}`
that a card sends back as `ref`. A temporary config and fixture store, the routes through Starlette's test client; no live store, no network.

Covers: a picked option is recorded as the owner's answer (`via` app, no `by`) and read back through `GET /client/answer`; free text on a question; no choice and no text is 400, a key that is missing or no id 400, a field that is no text 400; an item that does not exist
is 404; a question that changed after the card was drawn is 409 `stale` (with words too: nothing is kept) and the item file is untouched by a stale pick; a second tap after the answer gets the code the page's form gets for the same second tap;
a caller that does not carry the pass of an approved key labeled `sala` (or `sala-...`) is 403 and nothing is written, whatever the item (a machine token, a pass of another label, an old `answer_machines` list: refused alike, an unknown item as a real one), a key revoked or a pass expired is refused at the route (401, nothing written), the same key through the verb is 403; on a board of several members the tap is the one admin's answer, on a question asked of them only (another member's is 403, and so is any tap when that admin is not the one member whose Approve counts for a key); a repeated ref and eight concurrent taps record one decision; a body over the answer form's limit is 413; no token is 401;
every call that names a machine is one send line with `source` client, the machine, the item, the status and the code, and none holds a word of the answer; `ask_ref` is in the item read, equals the page's own question reference and changes when the ask does.

    tests/run-suite client_edges  → exit 0 / 1"""
    import hashlib, json, logging, os, pathlib, re, subprocess, sys, time
    SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
    import _scratch, _instance, _form_pass
    sys.path.insert(0, STACK)
    tmp = _scratch.mkdtemp(prefix="clientanswer-"); T = pathlib.Path(tmp)
    BOARD = "https://board.example.org"
    ADA = "member-a@example.org"
    BEA = "member-b@example.org"
    TOKENS = {"alpha": "a" * 40, "beta": "b" * 40}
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
    for d in ("store/a", "fleet/a", "state/anchors", "brain/projects", "secrets", "touch"): (T / d).mkdir(parents=True)
    (T / "secrets/clients.json").write_text(json.dumps({m: {"sha256": hashlib.sha256(t.encode()).hexdigest(), "created": "2026-01-01T00:00:00"} for m, t in TOKENS.items()}))
    now = time.time()
    (T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "box-a", "claude": "1.0.0"}))
    (T / "fleet/a/sessions.json").write_text("{}")
    (T / "store/projects.json").write_text(json.dumps({"pages": {"projects/alpha": {"title": "Alpha", "name": "Alpha", "org": "work", "tags": [], "type": "project", "session": "alpha-main",
        "status": "active", "board": [], "board_open": 0}}}))
    (T / "brain/projects/alpha.md").write_text("---\ntitle: Alpha\n---\n\n# Alpha\n")
    ASK = "Decide: ship ZEBRAWORD on Friday · Recommend: yes · Stakes: low · By: Fri"
    ASK2 = "Decide: ship GIRAFFEWORD on Monday instead · Recommend: no · Stakes: low · By: Mon"
    OPTS = [{"label": "Ship it", "line": "Ship on Friday.", "recommended": True}, {"label": "Hold it", "line": "Wait a week.", "recommended": False}]


    def item(i, **meta):
        (T / f"store/a/{i}.json").write_text(json.dumps({"id": str(i), "subject": f"[work] item a{i}", "description": "- A fixture item.", "status": "open",
                                                         "updated": now - 3600, "state_updated": now - 3600, "confirmed": now - 3600,
                                                         "metadata": {"owner": "alpha-main", "project": "projects/alpha", "mover": "member-a", "then": "alpha-main", **meta}}))


    for i in range(1, 10): item(i, needs=["decision"], ask=ASK, options=OPTS)
    (T / "store/next-id").write_text("40"); (T / "store/anchors.json").write_text("{}")
    git = lambda *a: subprocess.run(["git", "-C", f"{tmp}/store", "-c", "user.name=t", "-c", "user.email=t@example.invalid", *a], check=True, capture_output=True)
    git("init", "-q"); git("add", "-A"); git("commit", "-q", "-m", "fixture")
    logging.disable(logging.INFO)
    fails, ran = [], []


    def check(name, cond, got=None):
        ran.append(name)
        if not cond:
            fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:700]}" if got is not None else ""), flush=True)


    def rd(i): return json.loads((T / f"store/a/{i}.json").read_text(encoding="utf-8"))
    def raw(i): return (T / f"store/a/{i}.json").read_bytes()
    def answers(i): return rd(i)["metadata"].get("answers") or []


    from stackshot.web import server
    from stackshot.core import config as _cfg
    from stackshot.github import ghsync as _gh
    from stackshot.service import telling
    from stackshot.web import answers as _web_answers
    from stackshot.web import page_debts as _web_page_debts
    from stackshot.web import publish as _web_publish
    from stackshot.web.auth import signin as _signin
    from stackshot.web.tools import anchors as _wt_anchors, route as _wt_route
    _web_publish._publish = _wt_anchors._publish = _wt_route._publish = lambda: None
    _web_page_debts._owing_note = lambda debtor: ""
    for n in ("tell_woken", "tell_kind", "tell_own_move"): setattr(telling, n, lambda *a, **k: None)
    telling.gate_result = lambda: ("", "")
    telling.tell_comment = lambda *a, **k: []

    from starlette.testclient import TestClient

    HM, HB = ({"Authorization": "Bearer " + TOKENS[m]} for m in ("alpha", "beta"))      # machine tokens: the reads, and callers the answer verb refuses
    SALA, SALA_M = _form_pass.issue("sala", "sala key")
    SALA2, SALA2_M = _form_pass.issue("sala-ios", "sala second key")
    OTHER, OTHER_M = _form_pass.issue("other-tool", "another key")
    HA, HS2, HO = ({"Authorization": "Bearer " + t} for t in (SALA, SALA2, OTHER))      # the answer verb takes the pass of sala's key
    FP = lambda m: "key " + m[len("pass:"):][:16]      # the caller as the log writes it
    COOKIE = _signin._ui_sign(json.dumps({"email": ADA, "exp": time.time() + 3600}))
    SECRETS = ("ZEBRAWORD-FREE-TEXT", "WALRUSWORD-NOTE", "OTTERWORD-LONG")


    def sends():
        out = []
        for p in sorted((T / "state/requests").glob("requests-*.jsonl")):
            out += [r for r in (json.loads(x) for x in p.read_text(encoding="utf-8").splitlines() if x.strip()) if r.get("kind") == "send" and r.get("source") == "client"]
        return out


    with TestClient(server.mcp.http_app(), base_url=BOARD, raise_server_exceptions=False) as c:
        shown = lambda i: _gh.shown(f"a{i}")

        def call(i_or_key, headers=HA, expect_line=True, **fields):
            key = shown(i_or_key) if isinstance(i_or_key, int) else i_or_key
            body = {k: v for k, v in {"key": key, **fields}.items() if v is not None}
            before = len(sends())
            r = c.post("/client/answer", json=body, headers=headers)
            added = sends()[before:]
            check(f"one line for the call {key!r} {fields.get('choice', '')!r} → {r.status_code}", len(added) == (1 if expect_line else 0), added)
            return r, (added[0] if added else {})

        def ref_of(i): return c.get(f"/client/items/{shown(i)}", headers=HM).json()["ask_ref"]

        # ---- 1. the item read carries the ask reference
        r = c.get(f"/client/items/{shown(1)}", headers=HA); d = r.json()
        check("the item read carries ask_ref, the page's own question reference", r.status_code == 200 and d.get("ask_ref") and d["ask_ref"] == _web_answers._question_ref(rd(1) | {"gid": "a1"}), d)
        ref1 = d["ask_ref"]
        item(8, needs=["decision"], ask=ASK2, options=OPTS)
        check("ask_ref changes when the ask does", ref_of(8) != ref1 and ref_of(1) == ref1, (ref_of(8), ref1))
        item(8, needs=["decision"], ask=ASK, options=OPTS + [{"label": "Park it", "line": "Later.", "recommended": False}])
        check("ask_ref changes when the options do", ref_of(8) not in (ref1,), ref_of(8))
        item(8, needs=["decision"], ask=ASK, options=OPTS)
        check("…and is the same again for the same question", ref_of(8) == ref1, ref_of(8))

        # ---- 2. a picked option
        r, line = call(1, choice="Ship it", text="", ref=ref1)
        last = (answers(1) or [{}])[-1]
        check("a pick is 200 decision", r.status_code == 200 and r.json() == {"sent": "decision"}, (r.status_code, r.text))
        check("…recorded as the owner's answer: the option, via app, no `by` for the first member", last.get("kind") == "decision" and last.get("choice") == "Ship it" and last.get("via") == "app" and "by" not in last, last)
        rr = c.get("/client/answer", params={"key": shown(1)}, headers=HM)
        check("…and read back through GET /client/answer", rr.status_code == 200 and rr.text.split("\t")[:2] == ["decision", "Ship it"], rr.text)
        check("…the line holds the machine, the item, the status and the code", line.get("caller") == FP(SALA_M) and line.get("item") == shown(1) and line.get("status") == 200 and line.get("code") == "decision" and line.get("ok") is True, line)

        # ---- 3. free text
        r, line = call(2, choice="", text="ZEBRAWORD-FREE-TEXT", ref=_web_answers._question_ref(rd(2)))
        last = (answers(2) or [{}])[-1]
        check("free text on a question is 200 decision with the words", r.status_code == 200 and r.json() == {"sent": "decision"} and last.get("text") == "ZEBRAWORD-FREE-TEXT" and last.get("via") == "app", (r.text, last))
        rr = c.get("/client/answer", params={"key": shown(2)}, headers=HM)
        check("…read back with the text", rr.text.split("\t")[0] == "decision" and rr.text.split("\t")[2] == "ZEBRAWORD-FREE-TEXT", rr.text)

        # ---- 4. refusals of the body
        snap = {i: raw(i) for i in range(3, 10)}
        r, _ = call(3, choice="", text="", ref=ref1); check("no choice and no text is 400", r.status_code == 400, (r.status_code, r.text))
        r, _ = call(3, choice="  ", text=" \n ", ref=ref1); check("blanks only is 400", r.status_code == 400, r.status_code)
        r, _ = call(None, choice="Ship it"); check("a missing key is 400", r.status_code == 400, r.status_code)
        r, _ = call("a b c", choice="Ship it"); check("a key with a space is 400", r.status_code == 400, r.status_code)
        r, _ = call(3, choice=5); check("a choice that is no text is 400", r.status_code == 400, r.status_code)
        r, _ = call("a99999", choice="Ship it", ref=ref1); check("no such item is 404", r.status_code == 404, (r.status_code, r.text))
        r, _ = call("nonsense", choice="Ship it", ref=ref1); check("a key that names nothing is 404", r.status_code == 404, r.status_code)
        r0 = c.post("/client/answer", content=b"[1]", headers={**HA, "Content-Type": "application/json"})
        check("a body that is no object is 400", r0.status_code == 400, r0.status_code)
        check("…none of those wrote an item", all(raw(i) == snap[i] for i in snap))

        # ---- 5. a changed ask
        stale_ref = ref_of(3)
        item(3, needs=["decision"], ask=ASK2, options=OPTS)
        was = raw(3)
        r, line = call(3, choice="Ship it", text="", ref=stale_ref)
        check("a pick on a changed ask is 409 stale", r.status_code == 409 and r.json().get("sent") == "stale", (r.status_code, r.text))
        check("…and the item file is untouched", raw(3) == was and not answers(3))
        check("…its line says 409 stale", line.get("status") == 409 and line.get("code") == "stale" and line.get("ok") is False, line)
        r, line = call(3, choice="Ship it", text="WALRUSWORD-NOTE", ref=stale_ref)
        check("…with words it is 409 stale too, and the words are not kept: a refusal writes nothing", r.status_code == 409 and r.json().get("sent") == "stale" and raw(3) == was, (r.text, answers(3)))
        r, _ = call(3, choice="", text="WALRUSWORD-ONLY", ref=stale_ref)
        check("…words alone on a changed ask: 409 stale, nothing written", r.status_code == 409 and raw(3) == was, (r.text, answers(3)))
        r, _ = call(3, choice="Ship it", text="")
        check("a call with no ref is 400 and writes nothing (an answer says which question it answers)", r.status_code == 400 and raw(3) == was, (r.status_code, r.text))
        r, _ = call(3, choice="Approve", text="", ref=ref_of(3))
        check("a label the item does not offer is 400, the offered labels in the error, nothing written", r.status_code == 400 and "Ship it" in r.json().get("options", []) and raw(3) == was, (r.status_code, r.text))
        r, _ = call(3, choice="Approve", text="BADOPTION-NOTE", ref=ref_of(3))
        check("…with words beside it too: no note is kept", r.status_code == 400 and raw(3) == was, (r.status_code, r.text))
        item(11, needs=["decision"], ask=ASK, options=OPTS); d11 = rd(11); d11["status"] = "completed"; (T / "store/a/11.json").write_text(json.dumps(d11)); item(12)
        w11, w12 = raw(11), raw(12)
        r, _ = call(11, choice="", text="CLOSED-NOTE", ref=ref1)
        check("words on a closed item: 409 closed, nothing written", r.status_code == 409 and r.json().get("sent") == "closed" and raw(11) == w11, (r.status_code, r.text))
        r, _ = call(12, choice="", text="NOASK-NOTE", ref=ref1)
        check("words on an item that asks no decision: 409, nothing written", r.status_code == 409 and r.json().get("sent") == "asksnothing" and raw(12) == w12, (r.status_code, r.text))
        check("…and still asks the question", rd(3)["metadata"].get("needs") == ["decision"], rd(3)["metadata"].get("needs"))

        # ---- 6. a second tap behaves as the page's form does
        ref4 = ref_of(4)
        r1, _ = call(4, choice="Ship it", text="", ref=ref4)
        r2, _ = call(4, choice="Ship it", text="", ref=ref4)
        c.cookies.clear(); c.cookies.set(_signin._UI_COOKIE, COOKIE)
        def page(i, **data):
            return c.post(f"/items/a{i}/answer", data={"token": _web_answers._answer_token(ADA, f"a{i}"), "act": "answer", **data}, headers={"Origin": BOARD, "Accept": "application/json"}, follow_redirects=False)
        ref5 = ref_of(5)
        p1, p2 = page(5, choice="Ship it", ref=ref5), page(5, choice="Ship it", ref=ref5)
        check("the first tap is the page's first tap", r1.json() == p1.json() == {"sent": "decision"}, (r1.text, p1.text))
        check("a second tap on the same ask is refused as the page's form refuses it (409 here, stale there), nothing added", r2.status_code == 409 and p2.json()["sent"] == "stale" and r2.json()["sent"] == "asksnothing",
              (r2.status_code, r2.text, p2.text))
        check("…and the second tap added no second decision", len([a for a in answers(4) if a.get("kind") == "decision"]) == len([a for a in answers(5) if a.get("kind") == "decision"]) == 1, (answers(4), answers(5)))

        # ---- 7. who may call: the pass of sala's key, as the said-vouch verb takes it, and nothing else
        from stackshot.fleet import caller_keys as _keys
        from stackshot.service import caller_pass as _cp
        from stackshot.web.routes import client_api
        snap = {i: raw(i) for i in range(6, 10)}
        n_before = len(sends())
        r, line = call(6, headers=HB, choice="Ship it", ref=ref1)
        check("a machine token is 403 with a plain sentence that names sala's key", r.status_code == 403 and "only sala's own key" in r.json()["error"] and "answer_machines" not in r.json()["error"], (r.status_code, r.text))
        check("…nothing is written, and its line names the machine and no item", raw(6) == snap[6] and line.get("caller") == "beta" and line.get("code") == "refused" and "item" not in line, line)
        r, line = call(6, headers=HM, choice="Ship it", ref=ref1)
        check("a machine token that an old `answer_machines` list would have named is refused too, nothing written", r.status_code == 403 and raw(6) == snap[6], (r.status_code, r.text))
        saved = _cfg.CFG["client"].get("answer_machines")
        _cfg.CFG["client"]["answer_machines"] = ["alpha", "beta"]
        r, _ = call(6, headers=HM, choice="Ship it", ref=ref1)
        check("…with the list set in the config it is still refused: the list is ignored", r.status_code == 403 and raw(6) == snap[6], (r.status_code, r.text))
        _cfg.CFG["client"].pop("answer_machines", None) if saved is None else _cfg.CFG["client"].__setitem__("answer_machines", saved)
        r, line = call(6, headers=HO, choice="Ship it", ref=ref1)
        check("a pass of a key with another label is 403, nothing written", r.status_code == 403 and "only sala's own key" in r.json()["error"] and raw(6) == snap[6], (r.status_code, r.text))
        check("…its line names the key as the request log does, with the code refused", line.get("caller") == FP(OTHER_M) and line.get("code") == "refused" and line.get("status") == 403 and "item" not in line, line)
        r, line = call("a99999", headers=HO, choice="Ship it", ref=ref1)
        r2, _ = call(6, headers=HO, choice="Ship it", ref=ref1)
        check("an unauthorized caller learns nothing of the item: an unknown item and a real one are refused alike", r.status_code == r2.status_code == 403 and r.json() == r2.json() and "item" not in line, (r.text, r2.text, line))
        r, _ = call(6, headers=HO, choice="Ship it", ref=ref1, text=5)
        check("…and so is a body that would be 400 for the right caller: the pass is checked first, the body second", r.status_code == 403, (r.status_code, r.text))
        r, line = call(7, headers=HO, choice="", text="OTTERWORD-LONG" * 5000, ref=ref1)
        check("a body over the limit from a pass of another label is 403, not 413: the pass is checked before the body is read", r.status_code == 403 and line.get("code") == "refused", (r.status_code, line))
        r = c.post("/client/answer", json={"key": shown(6), "choice": "Ship it"})
        check("no token is 401 and is no line", r.status_code == 401 and len(sends()) == n_before + 8, (r.status_code, len(sends()) - n_before))
        r, line = call(9, headers=HS2, choice="Ship it", ref=ref_of(9))
        check("a pass of a key labeled `sala-<more>` answers, as for the vouch verb", r.status_code == 200 and r.json() == {"sent": "decision"} and line.get("caller") == FP(SALA2_M), (r.status_code, r.text, line))
        # a key revoked or a pass past its life is no live pass: the route answers 401 and writes nothing, no line
        REV, REV_M = _form_pass.issue("sala", "sala key to revoke")
        n_rev = len(sends())
        check("before it is revoked the third key's pass answers a question", c.post("/client/answer", json={"key": shown(6), "choice": "Ship it", "ref": "stale-ref"}, headers={"Authorization": "Bearer " + REV}).status_code == 409, None)
        _keys.revoke(REV_M[len("pass:"):][:16])
        r = c.post("/client/answer", json={"key": shown(6), "choice": "Ship it", "ref": ref_of(6)}, headers={"Authorization": "Bearer " + REV})
        check("a revoked key's pass is refused at once (401), nothing written", r.status_code == 401 and raw(6) == snap[6] and len(sends()) == n_rev + 1, (r.status_code, r.text))
        stt, out = client_api._client_post(REV_M, "answer", {"key": shown(6), "choice": "Ship it", "ref": ref_of(6)})
        check("…and the verb itself, reached with that key's pass, is 403 with the one sentence and one line, nothing written", stt == 403 and "only sala's own key" in out["error"] and raw(6) == snap[6] and len(sends()) == n_rev + 2 and sends()[-1].get("caller") == FP(REV_M), (stt, out))
        EXP, EXP_M = _form_pass.issue("sala", "sala key to expire")
        with _cp._LOCK:
            for v in _cp._PASSES.values():
                if v["fp"] == EXP_M[len("pass:"):]: v["exp"] = time.time() - 5
        n_exp = len(sends())
        r = c.post("/client/answer", json={"key": shown(6), "choice": "Ship it", "ref": ref_of(6)}, headers={"Authorization": "Bearer " + EXP})
        check("a pass past its life is refused (401), nothing written", r.status_code == 401 and raw(6) == snap[6] and len(sends()) == n_exp, (r.status_code, r.text))
        A, B = {"name": "member-a", "emails": [ADA]}, {"name": "member-b", "emails": [BEA]}
        _cfg.CFG["members"] = [A, B]
        for i in (30, 32): item(i, needs=["decision"], ask=ASK, options=OPTS)
        for i in (31, 33): item(i, needs=["decision"], ask=ASK, options=OPTS, mover="member-b")
        item(34, needs=["decision"], ask="Decide: member-b to " + ASK[len("Decide: "):], options=OPTS)
        r, line = call(30, choice="Ship it", ref=ref_of(30))
        check("several members: a tap on the admin's question is recorded as theirs", r.status_code == 200 and r.json() == {"sent": "decision"} and [(a.get("choice"), a.get("by")) for a in answers(30)] == [("Ship it", None)], (r.status_code, r.text, answers(30)))
        for i, how in ((31, "by its mover"), (34, "by its ask")):
            was = raw(i)
            for fields in ({"choice": "Ship it"}, {"text": "OTTERWORD-LONG"}):
                r, line = call(i, ref=ref_of(i), **fields)
                check(f"…another member's question ({how}, {list(fields)[0]}) is 403, says so, nothing written",
                      r.status_code == 403 and "another member" in r.json().get("error", "") and raw(i) == was and line.get("code") == "notyours", (r.status_code, r.text, line))
        _cfg.CFG["members"] = [A, {**B, "admin": True}]
        for i in (32, 33):
            was = raw(i)
            r, _ = call(i, choice="Ship it", ref=ref_of(i))
            check(f"…an admin who is not the member whose Approve counts for a key is 403, nothing written (item {i})", r.status_code == 403 and "several members" in r.json()["error"] and raw(i) == was, (r.status_code, r.text))
        _cfg.CFG["members"] = [{**A, "admin": True}, {**B, "admin": True}]
        r, _ = call(32, choice="Ship it", ref=ref_of(32))
        check("…two admins name no single member: 403, nothing written", r.status_code == 403 and "several members" in r.json()["error"] and not answers(32), (r.status_code, r.text))
        was_instance = getattr(_cfg.CFG, "instance", None)
        _cfg.CFG["members"] = [A, B]
        _cfg.CFG.instance = {"members": [{**A, "admin": True}, {"name": "member-c", "emails": ["member-c@example.org"], "admin": True}]}
        try:
            r, _ = call(32, choice="Ship it", ref=ref_of(32))
        finally:
            _cfg.CFG.instance = was_instance
        check("…of two instance admins the one who is a member of this board is accepted", r.status_code == 200 and r.json() == {"sent": "decision"}, (r.status_code, r.text))
        item(35, needs=["decision"], state="your-step", step="member-b: sign the form", next="member-b: sign the form\nmember-a: file the copy", mover="member-b")
        r, _ = call(35, text="OTTERWORD-LONG", ref=ref_of(35))
        check("…text on a decision with no ask or options, the admin holding an open next line, is kept as their own comment", r.status_code == 200 and r.json() == {"sent": "comment"} and [(a.get("kind"), a.get("by")) for a in answers(35)] == [("comment", None)], (r.status_code, r.text, answers(35)))
        _cfg.CFG["members"] = [A]

        # ---- 7b. a repeated ref, and taps that arrive together
        item(13, needs=["decision"], ask=ASK, options=OPTS); ref13 = ref_of(13)
        r1, _ = call(13, choice="Ship it", text="", ref=ref13)
        r2, _ = call(13, choice="Hold it", text="", ref=ref13)
        check("the same ref sent twice: the first tap decides, the second is 409 asksnothing and records nothing (another pick with it included)", r1.status_code == 200 and r2.status_code == 409 and r2.json()["sent"] == "asksnothing"
              and [a.get("choice") for a in answers(13) if a.get("kind") == "decision"] == ["Ship it"], (r1.text, r2.text, answers(13)))
        import threading
        item(14, needs=["decision"], ask=ASK, options=OPTS); ref14 = ref_of(14)
        go, codes = threading.Barrier(8), []
        def tap(n):
            go.wait(); codes.append(client_api._client_post(SALA_M, "answer", {"key": shown(14), "choice": "Ship it" if n % 2 else "Hold it", "text": "", "ref": ref14}))
        ts = [threading.Thread(target=tap, args=(n,)) for n in range(8)]
        [t.start() for t in ts]; [t.join(30) for t in ts]
        decided = [a for a in answers(14) if a.get("kind") == "decision"]
        check("eight taps at once on one card: exactly one 200 and seven 409, one decision stored", len(codes) == 8 and sorted(s for s, _ in codes) == [200] + [409] * 7 and len(decided) == 1, (sorted(s for s, _ in codes), decided))
        check("…every tap left one line", len([x for x in sends() if x.get("item") == shown(14)]) == 8, len([x for x in sends() if x.get("item") == shown(14)]))

        # ---- 7c. a drop answered through the route releases the items that waited on it, with the item locks let go
        from stackshot.service import wakes as _wakes, writes as _writes
        from stackshot.web import answers as _answers_mod
        from stackshot.waits import watchers as _wk
        wmeta = {"wait_kind": "relay", "wait_event": "the parcel", "mover": "member-a", "then": "alpha-main"}
        asked_meta = {**wmeta, "needs": ["decision"], "watch": {"asked": "relay", "was": dict(wmeta), "at": now - 60}}
        asked_meta["ask"], asked_meta["options"] = _wk.relay_ask(asked_meta), _wk.options()
        item(20, **asked_meta)
        item(21, wait_kind="item", after=["a20"], mover="member-b", needs=[])
        from stackshot.service import watching as _watching
        probe, was_release, was_tell = [], _wakes.release_after, _watching.watch_tell
        held = lambda: (_writes.ITEM_LOCK._is_owned(), _answers_mod._ANSWER_LOCK._is_owned())
        def spy_release(gid, outcome, *a, **k):
            probe.append(("release", gid, outcome, held())); return was_release(gid, outcome, *a, **k)
        def spy_tell(sid, rows, *a, **k):
            probe.append(("tell", sid, [x[0] for x in rows], held())); return None
        _wakes.release_after, _watching.watch_tell = spy_release, spy_tell
        try:
            r, line = call(20, choice=_wk.DROP, text="", ref=ref_of(20))
        finally:
            _wakes.release_after, _watching.watch_tell = was_release, was_tell
        check("a drop pick on a watcher ask is 200 decision through the route and closes the item as dropped", r.status_code == 200 and r.json() == {"sent": "decision"} and rd(20)["status"] == "completed" and rd(20)["metadata"].get("outcome") == "dropped", (r.status_code, r.text, rd(20)["metadata"]))
        check("…the item that waited on it is released through the route (its after link and item wait are gone)", "after" not in rd(21)["metadata"] and rd(21)["metadata"].get("wait_kind") != "item" and "a20" not in json.dumps(rd(21)["metadata"].get("after") or []), rd(21)["metadata"])
        rel = [x for x in probe if x[0] == "release"]
        check("…release_after ran once, for the dropped item, as `dropped`", len(rel) == 1 and rel[0][1:3] == ("a20", "dropped"), probe)
        check("…and it ran with neither the item lock nor the answers lock held by the route", rel and rel[0][3] == (False, False), probe)
        tells = [x for x in probe if x[0] == "tell"]
        check("…the waiter's notice was sent, with the locks let go too", tells and all(x[3] == (False, False) for x in tells), probe)
        pre = len(probe)
        r, _ = call(20, choice=_wk.DROP, text="", ref=ref_of(20))
        check("a second tap on the closed item is 409 closed and releases nothing", r.status_code == 409 and r.json()["sent"] == "closed" and len(probe) == pre, (r.status_code, r.text, probe))

        # ---- 8. a body over the limit
        was7 = raw(7)
        r, line = call(7, choice="", text="OTTERWORD-LONG" * 5000, ref=ref1)
        check("a body over the answer form's limit is 413, nothing written", r.status_code == 413 and raw(7) == was7, r.status_code)
        check("…and its line is the 413", line.get("status") == 413 and line.get("code") == "toolong", line)

        # ---- 9. the log never holds a word of an answer
        text = "".join(p.read_text(encoding="utf-8") for p in (T / "state/requests").glob("requests-*.jsonl"))
        check("no answer text is in any log line", not any(s in text for s in SECRETS) and "Ship it" not in "".join(json.dumps(x) for x in sends()), [s for s in SECRETS if s in text])
        check("every line of the verb is a client send line with a status and a code", sends() and all(x.get("caller") in (FP(SALA_M), FP(SALA2_M), FP(OTHER_M), FP(REV_M), "alpha", "beta") and x.get("status") and x.get("code") for x in sends()), sends()[:2])

    print(("ok" if not fails else "FAILED") + f": client answer scenario, {len(ran)} checks" + (f", {len(fails)} failed" if fails else "")); sys.stdout.flush()
    os._exit(1 if fails else 0)


def part_client_fail_closed():
    """Scenario test for two fail-closed edges of the /client and /keys routes: a clients file that holds valid JSON which is not an object, and the arrival log of paths that carry no page.

Covers:
  * a clients file holding `[]`, `"x"`, `null` or `1` (valid JSON, not an object) is the same as no clients: a machine route with a 40-character bearer answers 401 (never 500), and a pass-taking verb
    with a live caller pass answers what it answers when the file is `{}` (never 500); a clients file that is an object still lets its machine's token through (the control);
  * a GET to /keys, /keys/other, /client and /client/a/b writes no arrival line, while a GET to another unmatched path still writes one.

    tests/run-suite client_edges  → exit 0 / 1"""
    import hashlib, json, logging, os, pathlib, re, sys, time
    SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
    import _scratch, _instance, _form_pass
    sys.path.insert(0, STACK)
    tmp = _scratch.mkdtemp(prefix="clientfailclosed-"); T = pathlib.Path(tmp)
    BOARD = "https://board.example.org"
    TOKEN = "a" * 40
    toml = _instance.apply(_instance.base_toml())
    toml = toml.replace('session_links = "~/.local/state/salamander/fleet"', 'session_links = ""', 1); assert 'session_links = ""' in toml
    for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"),
                     ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"), ("project_touch", f"{tmp}/touch"), ("rules", f"{tmp}/RULES.md"), ("timezone", "Asia/Dubai")):
        toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
    toml = _instance.set_person(toml, "member-a")
    (T / "stackshot.toml").write_text(toml, encoding="utf-8")
    (T / "RULES.md").write_text("# rules\n\n" + "- a rule the connector serves, long enough to count as a rulebook.\n" * 20, encoding="utf-8")
    os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off", STACKSHOT_FLEET_DIR=f"{tmp}/fleet"); os.environ.pop("STACKSHOT_URL", None)
    for d in ("store", "fleet", "state", "brain/projects", "secrets", "touch"): (T / d).mkdir(parents=True)
    (T / "store/next-id").write_text("1"); (T / "store/anchors.json").write_text("{}"); (T / "store/projects.json").write_text(json.dumps({"pages": {}}))
    CLIENTS = T / "secrets/clients.json"
    logging.disable(logging.INFO)
    fails, ran = [], []


    def check(name, cond, got=None):
        ran.append(name)
        if not cond:
            fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:700]}" if got is not None else ""), flush=True)


    def arrival_lines():
        out = []
        for p in sorted((T / "state/arrivals").glob("*")) if (T / "state/arrivals").is_dir() else []:
            out += [x for x in p.read_text(encoding="utf-8").splitlines() if x.strip()]
        return out


    from stackshot.web import server
    from starlette.testclient import TestClient

    PASS, _PASS_M = _form_pass.issue("sala", "sala key")
    HM = {"Authorization": "Bearer " + TOKEN}
    HP = {"Authorization": "Bearer " + PASS}
    RETIRE = {"project": "no-such-project", "name": "x"}

    with TestClient(server.mcp.http_app(), base_url=BOARD, raise_server_exceptions=False) as c:
        # ---- 1. the clients file
        CLIENTS.write_text(json.dumps({"alpha": {"sha256": hashlib.sha256(TOKEN.encode()).hexdigest(), "created": "2026-01-01T00:00:00"}}))
        r = c.get("/client/whoami", headers=HM)
        check("control: an object file lets its machine's token through", r.status_code == 200, (r.status_code, r.text))
        CLIENTS.write_text("{}")
        r = c.post("/client/project-agent-retire", json=RETIRE, headers=HP)
        base_pass = r.status_code
        check("control: a live pass on a pass verb is not a 500 with an empty object file", base_pass < 500 and base_pass != 401, base_pass)
        for body in ("[]", '"x"', "null", "1"):
            CLIENTS.write_text(body)
            r = c.get("/client/whoami", headers=HM)
            check(f"clients file {body}: a 40-character bearer is 401", r.status_code == 401, (r.status_code, r.text))
            r = c.post("/client/project-agent-retire", json=RETIRE, headers=HP)
            check(f"clients file {body}: a live pass on a pass verb answers as it does with {{}}", r.status_code == base_pass, (r.status_code, base_pass))
            r = c.post("/client/project-agent-retire", json=RETIRE, headers=HM)
            check(f"clients file {body}: a 40-character bearer on a pass verb is 401 or 403, not 500", r.status_code in (401, 403), r.status_code)
        CLIENTS.write_text(json.dumps({"alpha": {"sha256": hashlib.sha256(TOKEN.encode()).hexdigest(), "created": "2026-01-01T00:00:00"}}))
        check("control again: the object file still lets the token through", c.get("/client/whoami", headers=HM).status_code == 200)

        # ---- 2. the arrival log
        time.sleep(1.0)
        before = len(arrival_lines())
        for path in ("/keys", "/keys/other", "/client", "/client/a/b"):
            c.get(path)
        time.sleep(1.0)
        check("a GET to /keys, /keys/other, /client and /client/a/b writes no arrival line", len(arrival_lines()) == before, arrival_lines()[before:])
        c.get("/no-such-page-here")
        for _ in range(50):
            if len(arrival_lines()) > before:
                break
            time.sleep(0.1)
        time.sleep(0.5)
        check("a GET to another unmatched path writes one arrival line", len(arrival_lines()) == before + 1, arrival_lines()[before:])

    print(("ok" if not fails else "FAILED") + f": client fail closed scenario, {len(ran)} checks" + (f", {len(fails)} failed" if fails else "")); sys.stdout.flush()
    os._exit(1 if fails else 0)


_parts.main(__file__, "client_edges", [("client_answer", part_client_answer, []), ("client_fail_closed", part_client_fail_closed, [])])
