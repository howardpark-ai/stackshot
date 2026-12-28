"""Answering from the board: who may answer on a board of several members, how an answer reaches the item's contact and front agents, and the answer frame of one item.

Each part below was a suite of its own; tests/_parts.py runs each in a child process of its own (a fresh interpreter, scratch folder and config), so no part sees another's state.

    tests/run-suite answer_routes  -> exit 0 / 1"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _parts, _env
import _stored_roles


def part_answer_other_person():
    """Scenario test for who may answer on a board of several members, only the member an item asks (model/member_gates.py, service/answer.py, service/handoff.py, service/github_events.py,
web/routes/answers.py, ui/render_item.py, ui/render_home.py, ui/answer_frame.py) — made-up data, a temp folder, the routes through Starlette's test client, no live store, no network.

A board of two members (member-a the first, member-b with the alias MB). Covers:

  * whom an item asks: the member the ask's Decide part opens with, else the stored mover, else a line of next, else the first member; a step is every member's who has a part in it;
  * another member's pick, typed answer, Done and note: kept as their own comment, or nothing written; the ask, the options, the checklist, the state, the mover, the clock and a hand-off stay, no park is set,
    no answer is left pending and the sessions are told of the comment;
  * the member asked answers as before;
  * the item page (a comment box for the others), the tokens of the rows' forms, the answer frame and the notice;
  * each reason a Done on a step is refused, by itself: another member's question, one's own question on a step two members have had, a mail tick on another member's step, no part in the step; the notice a
    member with a part in the step gets while the question stands says what to do;
  * a hand-off to a member is not ended by another member's comment, on the board or on GitHub;
  * a question beside a step, asked of the other member: each member's Home (the asked one's Your move with the cards, the step's owner waiting on that pick, another member with a line on it left on
    Your move with no form), the pages and tokens, the Done held until the pick, and the step finished after it; options with no ask hold another member's Done too; a stored ask with no decision need
    holds nothing;
  * the answer line a script reads: a decision of a member who was not asked, and another member's Done on a shared step, are no decision;
  * the lines the sessions get say "their" beside a member's name (one member: "his"), and an item that cannot be read gives no token;
  * one member: whatever an ask names, the item gets its answer form, a token and an open frame, a pick is a decision, a comment ends the hand-off, and the notice only a board of several members answers
    with is left out.

    tests/run-suite answer_routes  → exit 0 / 1"""
    import html, json, logging, os, pathlib, re, subprocess, sys, time

    SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
    import _scratch, _instance, _stored_roles
    sys.path.insert(0, STACK)
    tmp = _scratch.mkdtemp(prefix="answer-other-"); T = pathlib.Path(tmp)
    BOARD = "https://board.example.org"
    PARENT = "https://chat.example.com"
    ADA, BEA = "member-a@example.org", "member-b@example.org"
    toml = _instance.apply(_instance.base_toml())
    toml = _instance.set_person(toml, "member-a")
    for pat, rep in ((r'(?m)^prefixes = .*$', 'prefixes = ["[work] "]'), (r'(?m)^board_url = "[^"]*"', f'board_url = "{BOARD}"'), (r'(?m)^base_url = "[^"]*"', f'base_url = "{BOARD}"'),
                     (r'(?m)^emails = \[[^\]]*\]', f'emails = ["{ADA}"]'), (r'(?m)^ui_open = true', 'ui_open = false'), (r'(?m)^panel = true', 'panel = false')):
        toml, n = re.subn(pat, rep, toml); assert n == 1, pat
    _env.write(tmp, toml)
    for d in ("store/a", "fleet/a", "state/anchors", "brain/projects", "secrets", "touch"): (T / d).mkdir(parents=True)
    BUILD_S = "00000000-0000-4000-8000-000000000001"
    FRONT_S = "00000000-0000-4000-8000-000000000002"
    now = time.time()
    (T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "box-a", "claude": "1.0.0"}))
    (T / "fleet/a/sessions.json").write_text(json.dumps({BUILD_S: {"name": "alpha-build", "machine": "a", "seen": now}, FRONT_S: {"name": "alpha-main", "machine": "a", "seen": now}}))
    (T / "store/projects.json").write_text(json.dumps({"pages": {"projects/alpha": {"title": "Alpha", "name": "Alpha", "org": "work", "tags": [], "type": "project", "session": "alpha-main",
        "agents": {"alpha-build": "builds it"}, "back_agents": {"alpha-build": "builds it"}, "status": "active", "board": [], "board_open": 0}}}))
    _stored_roles.backfill((T / "store/projects.json").parent)
    (T / "brain/projects/alpha.md").write_text("---\ntitle: Alpha\n---\n\n# Alpha\n")
    ASK = "Decide: ship ZEBRAWORD on Friday · Recommend: yes · Stakes: low · By: Fri"
    ASK_B = "Decide: member-b: pick GIRAFFEWORD · Recommend: yes · Stakes: low · By: Fri"
    OPTS = [{"label": "Ship it", "line": "Ship on Friday.", "recommended": True}, {"label": "Hold it", "line": "Wait a week.", "recommended": False},
            {"label": "Park it", "line": "Look again later.", "recommended": False, "wake": "2099-01-01"}]


    def item(i, **meta):
        (T / f"store/a/{i}.json").write_text(json.dumps({"id": str(i), "subject": f"[work] item a{i}", "description": "- A fixture item.", "status": "open",
                                                         "updated": now - 3600, "state_updated": now - 3600, "confirmed": now - 3600,
                                                         "metadata": {"owner": BUILD_S, "project": "projects/alpha", **meta}}))


    def question(i, ask=ASK, options=OPTS, **meta):
        item(i, needs=["decision"], ask=ask, **({"options": options} if options else {}), **meta)


    def step(i, who="member-a", **meta):
        item(i, **{"state": "your-step", "step": f"sign WHY{i}", "mover": who, "then": "alpha-build", "next": f"{who}: sign WHY{i}", **meta})


    def handed(to):
        return {"to": to, "from": "alpha-main", "at": now - 1800, "delivered_at": now - 1700, "taken_at": None, "events": []}


    question(1, mover="member-a", then="alpha-build", draft="ALPHADRAFT to paste.", next="member-a: answer the ask above", handoff=handed("member-a"))
    question(2, ask=ASK_B, mover="member-a", then="alpha-build")                  # the Decide part names member-b, whatever the stored mover says
    question(3, next="MB: decide it", then="alpha-build")                         # no mover: the member a line of next opens with
    question(4, options=None, then="alpha-build")                                 # nobody named: the first member; no stored options, so Yes and No
    step(5)
    item(6, needs=["alpha-build"], mover="alpha-build", next="alpha-build: build it")      # asks no member
    question(7, mover="member-b", then="alpha-build", handoff=handed("member-b"), next="member-b: answer the ask above")
    question(8, mover="member-b", then="alpha-build", handoff=handed("member-b"), next="member-b: answer the ask above")
    question(9, mover="member-a", then="alpha-build", handoff=handed("member-a"), next="member-a: answer the ask above")
    step(10, who="member-b")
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


    from stackshot.web import server, i18n
    from stackshot.core import config as _cfg
    from stackshot.model import ask_leaves as _askl
    from stackshot.model import member_gates as _mgates
    from stackshot.model import line_forms as _forms
    from stackshot.model import steps as _steps
    from stackshot.service import answer as answer_svc
    from stackshot.service import answer_handover as handover_svc
    from stackshot.service import github_events as ghev_svc
    from stackshot.service import store as _svcstore
    from stackshot.service import telling
    from stackshot.service import writes as _writes
    from stackshot.waits import handoff as _ho
    from stackshot.web import answers as _web_answers
    from stackshot.web import board_home
    from stackshot.web import publish as _web_publish
    from stackshot.web.ui import render as ui_render
    from stackshot.web import page_debts as _web_page_debts
    from stackshot.web.tools import anchors as _wt_anchors, route as _wt_route
    from stackshot.web.auth import signin as _signin

    _env.no_publish()
    _web_page_debts._owing_note = lambda debtor: ""
    told = []      # (item, the line)
    _env.notices(lambda gid, owner, note, tag="wake": told.append((gid, note)))
    telling.tell_kind = lambda kind, gid, owner, note, tag="wake": told.append((gid, note))
    telling.tell_own_move = lambda gid, owner, note, **k: told.append((gid, note))
    telling.gate_result = lambda: ("", "")
    telling.tell_comment = lambda *a, **k: []
    ONE = [{"name": "member-a", "emails": [ADA]}]
    TWO = [*ONE, {"name": "member-b", "aliases": ["MB"], "emails": [BEA]}]
    _cfg.CFG["members"] = TWO
    from stackshot.web import uiprefs as _uiprefs
    _uiprefs.set_frame_origins(ADA, [PARENT]); _uiprefs.set_frame_origins(BEA, [PARENT])      # the frame is a person's own setting: both members have set their parent site

    for i in range(1, 11):      # one save of the server's own: each item then holds what any first save puts on it (its member's step on the checklist), so a later save that changes nothing shows as that
        with _writes.ITEM_LOCK:
            _writes.save(f"a{i}", _svcstore._load(f"a{i}"))

    from starlette.testclient import TestClient

    COOKIE = {e: _signin._ui_sign(json.dumps({"email": e, "exp": time.time() + 3600})) for e in (ADA, BEA)}


    def meta(i): return rd(i)["metadata"]
    def kept(i): return {k: v for k, v in meta(i).items() if k != "answers"}      # all of the item's record but its answers
    def last(i): return (meta(i).get("answers") or [{}])[-1]
    def pending(i): return f"a{i}" in _web_answers._answers_load()
    def answered_pending(i): r = _web_answers._answers_load().get(f"a{i}"); return bool(r) and "answer_was" not in r      # a pending answer of his that is not a note: a comment waits for the brief's Answer part (tests/answer_scenario.py 7b)
    def said(i): return [text for gid, text in told if gid == f"a{i}"]
    def handoff_open(i): return _ho.pending_his({**rd(i), "gid": f"a{i}"}) is not None
    def code(r): return re.search(r"[?&]sent=([a-z]+)", r.headers.get("location", "")).group(1) if "sent=" in r.headers.get("location", "") else f"{r.status_code} {r.text[:200]}"


    def only_a_comment(i, was, text, by):
        """The one write another member's words make: a comment of theirs on the record, everything else of the item as it was."""
        rec = last(i)
        got = {k: v for k, v in rec.items() if k in ("kind", "text", "via", "by", "choice", "step")}
        want = {"kind": "comment", "text": text, "via": "board", **({"by": by} if by else {})}
        return (got == want and kept(i) == was["metadata"] and rd(i)["state_updated"] == was["state_updated"] and rd(i)["status"] == "open"
                and len(meta(i)["answers"]) == len(was.get("answers_before", [])) + 1)


    def before(i):
        r = rd(i)
        m = dict(r["metadata"])
        answers = m.pop("answers", [])
        return {"metadata": m, "state_updated": r["state_updated"], "answers_before": answers}


    with TestClient(server.mcp.http_app(), base_url=BOARD, raise_server_exceptions=False) as c:
        def get(path, email):
            c.cookies.clear(); c.cookies.set(_signin._UI_COOKIE, COOKIE[email])
            return c.get(path, follow_redirects=False)

        def post(i, email, **data):
            c.cookies.clear(); c.cookies.set(_signin._UI_COOKIE, COOKIE[email])
            return c.post(f"/items/a{i}/answer", data={"token": _web_answers._answer_token(email, f"a{i}"), **data}, headers={"Origin": BOARD}, follow_redirects=False)

        def page(i, email): return get(f"/items/a{i}", email).text

        def form_of(i, email):
            p = page(i, email)
            found = re.findall(r'<form class="ianswer"[^>]*>.*?</form>', p, re.S)
            return "".join(found)

        def tokens(email, *items): return sorted(get("/answer-tokens?ids=" + ",".join(f"a{i}" for i in items), email).json())

        def frame(i, email):
            r = get(f"/items/a{i}/answer-frame", email)
            state = re.search(r'data-state="([^"]*)"', r.text)
            return (state.group(1) if state else f"{r.status_code}"), r.text

        # ---- 1. whom an item asks
        asked = {i: _mgates.asked_member(meta(i)) for i in (1, 2, 3, 4)}
        check("a question is asked of the member its Decide part opens with, else of the item's member", asked == {1: "member-a", 2: "member-b", 3: "member-b", 4: "member-a"}, asked)
        may = {i: [m for m in ("member-a", "member-b") if _mgates.may_answer(meta(i), m)] for i in (1, 2, 3, 4, 5, 10)}
        check("…and only that member may answer it; a step is its member's", may == {1: ["member-a"], 2: ["member-b"], 3: ["member-b"], 4: ["member-a"], 5: ["member-a"], 10: ["member-b"]}, may)

        # ---- 2. the item page, the row tokens and the frame, before anyone answers
        for i, mine, other in ((1, ADA, BEA), (2, BEA, ADA), (3, BEA, ADA), (4, ADA, BEA)):
            a, b = form_of(i, mine), form_of(i, other)
            check(f"item {i}'s page draws the answer cards for the member asked", 'name="choice"' in a and 'value="answer"' in a, a[:600])
            check(f"item {i}'s page draws the other member a comment box and nothing that answers", 'value="comment"' in b and 'name="choice"' not in b and 'value="answer"' not in b and 'value="done"' not in b, b[:600])
        seen = page(1, BEA)
        check("the other member still reads the question and its options", "ZEBRAWORD" in seen and "Ship on Friday." in seen and 'class="iopts"' in seen, seen[-3000:])
        a, b = form_of(5, ADA), form_of(5, BEA)
        check("a step's Done and Send note are drawn for its member alone, the other has a comment box", 'value="done"' in a and 'value="note"' in a and 'value="done"' not in b and 'value="note"' not in b and 'value="comment"' in b, (a[:400], b[:400]))
        check("the tokens for the rows' forms are given for what asks the signed-in member", tokens(ADA, 1, 2, 3, 4, 5, 10) == ["a1", "a4", "a5"] and tokens(BEA, 1, 2, 3, 4, 5, 10) == ["a10", "a2", "a3"], (tokens(ADA, 1, 2, 3, 4, 5, 10), tokens(BEA, 1, 2, 3, 4, 5, 10)))
        for i, mine, other in ((1, ADA, BEA), (2, BEA, ADA)):
            sm, tm = frame(i, mine)
            so, to = frame(i, other)
            check(f"item {i}'s answer frame is open for the member asked", sm == "open" and 'name="choice"' in tm and _web_answers._answer_token(mine, f"a{i}") in tm, (sm, tm[-1500:]))
            check(f"item {i}'s answer frame is closed to the other member: no token, nothing to pick", so == "closed" and 'name="choice"' not in to and _web_answers._answer_token(other, f"a{i}") not in to, (so, to[-1500:]))
        msgs = json.loads(html.unescape(re.search(r'data-msgs="([^"]*)"', frame(1, ADA)[1]).group(1)))
        check("the frame knows the notice", msgs.get("notyours") == ["warn", i18n.EN["sent.notyours_home"]], msgs.get("notyours"))
        board_home._board_home_drop()
        item_page = html.unescape(get("/items/a1?sent=notyours", BEA).text)
        check("the item page words the notice", i18n.EN["sent.notyours"] in item_page and i18n.EN["sent.notyours"] not in html.unescape(page(1, BEA)), item_page[:1500])
        home_page = html.unescape(get("/?sent=notyours", BEA).text)
        check("…and the home page its own wording", i18n.EN["sent.notyours_home"] in home_page, home_page[:1500])

        # ---- 3. another member on a question: a pick, a typed answer, a Done, a note
        told.clear()
        was = rd(1)
        r = post(1, BEA, choice="Ship it", act="answer")
        check("another member's pick with no note writes nothing", code(r) == "notyours" and rd(1) == was, (code(r), meta(1)))
        r = post(1, BEA, choice="Park it", act="answer")
        check("…nor does a card that carries a wake", code(r) == "notyours" and rd(1) == was, (code(r), meta(1)))
        r = post(1, BEA, act="done")
        check("…a Done on a question that is no step writes nothing", code(r) == "nostep" and rd(1) == was, (code(r), meta(1)))
        out = answer_svc._answer("a1", "Ship it", "", "answer", by="MB")
        check("…and the answer path refuses it whoever calls, an alias read as its member", out == "notyours" and rd(1) == was, (out, meta(1)))
        check("…nobody is told and nothing is pending", not said(1) and not pending(1), (said(1), pending(1)))
        snap = before(1)
        r = post(1, BEA, choice="Park it", text="I would wait", act="answer")
        check("another member's pick with a note is kept as their comment, the card named in front of it; nothing else of the item changes", code(r) == "comment" and only_a_comment(1, snap, "(pressed: Park it) I would wait", "member-b"), (code(r), last(1), kept(1), snap["metadata"]))
        check("…no park, no pending answer, and the sessions are told of a comment", "until" not in meta(1) and not answered_pending(1) and any("member-b commented on" in t and "I would wait" in t for t in said(1)), (meta(1).get("until"), pending(1), said(1)))
        check("…the hand-off to the member asked stays open", handoff_open(1), meta(1).get("handoff"))
        for label, data, words in (("typed answer", {"act": "answer", "text": "my two cents"}, "my two cents"), ("comment", {"act": "comment", "text": "a plain word"}, "a plain word"),
                                   ("note", {"act": "note", "text": "a side note"}, "a side note")):
            snap = before(1)
            r = post(1, BEA, **data)
            check(f"another member's {label} is a comment of theirs and answers nothing", code(r) == "comment" and only_a_comment(1, snap, words, "member-b") and not answered_pending(1) and handoff_open(1), (code(r), last(1), meta(1)))
        for i, other, by, opt in ((2, ADA, "", "Hold it"), (3, ADA, "", "Hold it"), (4, BEA, "member-b", "Yes")):
            was = rd(i)
            r = post(i, other, choice=opt, act="answer")
            check(f"item {i}: a pick by the member not asked writes nothing", code(r) == "notyours" and rd(i) == was, (code(r), meta(i)))
            snap = before(i)
            r = post(i, other, choice=opt, text="from the side", act="answer")
            check(f"item {i}: …and with a note it is their comment", code(r) == "comment" and only_a_comment(i, snap, f"(pressed: {opt}) from the side", by) and not answered_pending(i), (code(r), last(i), meta(i)))

        # ---- 4. the member asked answers as before
        r = post(1, ADA, choice="Ship it", act="answer")
        m = meta(1)
        check("the member asked picks: a decision, the question off the item, the item handed on, the answer pending", code(r) == "decision" and "ask" not in m and "options" not in m and "decision" not in (m.get("needs") or []) and m.get("mover") == "alpha-build"
              and last(1)["kind"] == "decision" and last(1)["choice"] == "Ship it" and "by" not in last(1) and pending(1) and not handoff_open(1), (code(r), m, pending(1)))
        for i, label in ((2, "Ship it"), (3, "Ship it")):
            r = post(i, BEA, choice=label, act="answer")
            check(f"item {i}: the second member, asked, picks: a decision under their name", code(r) == "decision" and "ask" not in meta(i) and last(i).get("by") == "member-b" and last(i)["kind"] == "decision" and pending(i), (code(r), meta(i)))
        r = post(4, ADA, choice="Yes", act="answer")
        check("item 4: the first member, asked, picks Yes", code(r) == "decision" and "ask" not in meta(4) and last(4)["choice"] == "Yes", (code(r), meta(4)))

        # ---- 5. a step
        was = rd(5)
        r = post(5, BEA, act="done")
        check("a Done by a member with no part in the step writes nothing", code(r) == "nostep" and rd(5) == was, (code(r), meta(5)))
        snap = before(5)
        r = post(5, BEA, act="note", text="ran it")
        check("…their note, even one that says done, is a comment: the step stands", code(r) == "comment" and only_a_comment(5, snap, "ran it", "member-b") and not answered_pending(5), (code(r), last(5), meta(5)))
        r = post(5, ADA, act="done")
        check("…and the step's member finishes it", code(r) == "done" and meta(5).get("state") != "your-step" and meta(5).get("mover") == "alpha-build", (code(r), meta(5)))

        # ---- 6. an item that asks no member takes anyone's comment
        r = post(6, BEA, act="comment", text="looks right")
        check("a comment on an item on an agent is a comment, as ever", code(r) == "comment" and last(6).get("by") == "member-b" and meta(6).get("mover") == "alpha-build", (code(r), meta(6)))

        # ---- 7. a hand-off to a member and another member's comment
        check("setup: the hand-offs to a member are open", handoff_open(7) and handoff_open(8) and handoff_open(9), [meta(i).get("handoff") for i in (7, 8, 9)])
        post(7, ADA, act="comment", text="a word from member-a")
        check("the first member's comment on the board leaves a hand-off to the second member open", last(7)["text"] == "a word from member-a" and handoff_open(7), meta(7).get("handoff"))
        post(7, BEA, act="comment", text="a word from member-b")
        check("…and the comment of the member it was handed to ends it", not handoff_open(7), meta(7).get("handoff"))
        comment = lambda n: {"id": n, "ts": time.time(), "text": "from github", "url": f"https://example.test/{n}"}
        check("the first member's comment on GitHub leaves a hand-off to the second member open", ghev_svc._github_comment("a8", comment(1)) is True and last(8)["via"] == "github" and handoff_open(8), meta(8).get("handoff"))
        check("…and ends one to the first member", ghev_svc._github_comment("a9", comment(2)) is True and last(9)["via"] == "github" and not handoff_open(9), meta(9).get("handoff"))

        # ---- 7b. what asks whom, case by case (no store: the item's record alone)
        both_ = ("member-a", "member-b")
        asks = lambda m: [who for who in both_ if _mgates.may_answer(m, who)]
        on_step = lambda who, **m: {"state": "your-step", "step": f"{who}: sign IBIS", "next": f"{who}: sign IBIS", **m}
        cases = (("options alone beside a step are a question, the item's member's", on_step("member-b", mover="member-a", needs=["decision"], options=OPTS), ["member-a"]),
                 ("an ask alone beside a step is a question, its member's", on_step("member-a", mover="member-a", needs=["decision"], ask=ASK_B), ["member-b"]),
                 ("a decision need beside a step with neither is the step", on_step("member-b", mover="member-a", needs=["decision"]), ["member-b"]),
                 ("with no decision need the step asks, whatever else is stored", on_step("member-b", mover="member-a", needs=[], ask=ASK, options=OPTS), ["member-b"]),
                 ("a step two members have an open line on asks both", {**on_step("member-a", mover="member-a"), "next": "member-a: sign IBIS\nmember-b: file IBIS"}, ["member-a", "member-b"]),
                 ("an item that asks neither is its stored mover's", {"needs": ["alpha-build"], "mover": "member-b"}, ["member-b"]),
                 ("…else the member its next names", {"needs": ["alpha-build"], "next": "member-b: look"}, ["member-b"]),
                 ("…else the first member's", {"needs": ["alpha-build"]}, ["member-a"]),
                 ("a step line left on an item in no step asks nobody by itself", {"state": "parked", "step": "member-a: sign IBIS", "mover": "member-b"}, ["member-b"]))
        for name, m, want in cases:
            check(name, asks(m) == want, asks(m))

        # ---- 7c. a Done on a step: each reason it is refused, alone
        def beside(i, step_, next_, mover="member-a", **m):
            item(i, state="your-step", step=step_, next=next_, mover=mover, then="alpha-build", **m)

        q = dict(needs=["decision"], ask=ASK, options=OPTS)
        beside(11, "member-b: sign QUILL", "member-b: sign QUILL", **q)                                   # member-a's question on a step member-b alone has had
        beside(12, "member-a: sign HERON", "member-a: sign HERON\nmember-b: file HERON", **q)              # member-a's own question on a step both have had
        beside(13, "member-b: sign OWL", "member-b: sign OWL\nmember-a: file OWL", mover="member-b")       # a mail tick, which is the first member's, on the second member's step
        beside(14, "member-a: sign CRANE", "member-a: sign CRANE", **q)                                   # member-b has no part in it
        check("setup: one member alone has had the first and the last of these steps, two the others", [_steps.several_hold(meta(i)) for i in (11, 12, 13, 14)] == [False, True, True, False], [_steps.several_hold(meta(i)) for i in (11, 12, 13, 14)])
        told.clear()
        for i, email, what in ((11, BEA, "another member's question holds back the Done of the member whose step it is"), (12, ADA, "one's own question on a step two have had holds back the Done")):
            was = rd(i)
            r = post(i, email, act="done")
            check(f"{what}: nothing written, and the notice is the one that says why", code(r) == "askwaits" and rd(i) == was and not pending(i) and not said(i), (code(r), meta(i)))
        was = rd(14)
        r = post(14, BEA, act="done")
        check("a member with no part in the step is told there is no step for them, question or not", code(r) == "nostep" and rd(14) == was, (code(r), meta(14)))
        was = rd(13)
        out = answer_svc._answer("a13", "", "", "done", via="mail", mail={"step": "member-b: sign OWL", "since": was["state_updated"], "note": "A sent mail fits the step."})
        check("a mail tick on another member's step is dropped, though the first member has a line on it", out == "nostep" and rd(13) == was, (out, meta(13)))
        for path, words in (("/items/a11?sent=askwaits", i18n.EN["sent.askwaits"]), ("/?sent=askwaits", i18n.EN["sent.askwaits_home"])):
            text = html.unescape(get(path, BEA).text)
            check(f"{path} draws the notice", words in text, text[:1500])
        msgs = json.loads(html.unescape(re.search(r'data-msgs="([^"]*)"', frame(5, ADA)[1]).group(1)))
        check("the frame knows that notice too", msgs.get("askwaits") == ["warn", i18n.EN["sent.askwaits_home"]], msgs.get("askwaits"))
        snap = before(11)
        r = post(11, BEA, act="done", text="mine is signed")
        check("…and a note sent with that Done is kept as their comment", code(r) == "comment" and last(11)["kind"] == "comment" and last(11).get("by") == "member-b"
              and all(meta(11).get(k) == v for k, v in snap["metadata"].items()), (code(r), meta(11)))

        # ---- 7d. a question beside a step, asked of the other member
        def section(text, sid):
            i = text.index(f'<section id="{sid}">')
            j = text.find('<section id="', i + 10)
            return text[i:j if j > 0 else text.index("</main>")]

        def home_row(i, email):
            """(the list the item's row stands in on that member's Home, the row's who line as text, the row's markup)."""
            board_home._board_home_drop()
            text = get("/", email).text
            for sid in ("your-move", "agents-at-work", "queued-release", "waiting-list"):
                part = section(text, sid)
                m = re.search(rf'<li[^>]*\bid="task-a-{i}"', part)
                if not m:
                    continue
                rest = part[m.end():]
                cut = rest.find('<li class="irow')
                markup = m.group(0) + (rest[:cut] if cut >= 0 else rest)
                line = re.search(r'<div class="ir-who">(.*?)</div>', markup, re.S)
                return sid, " ".join(html.unescape(re.sub(r"<[^>]+>", "", line.group(1) if line else "")).replace("\u2197", "").split()), markup
            return "", "", ""

        def settle(*ids_):
            for i in ids_:
                with _writes.ITEM_LOCK:
                    _writes.save(f"a{i}", _svcstore._load(f"a{i}"))

        def held(i, mover="member-a", ask=ASK_B, nxt="", **m):
            item(i, **{"state": "your-step", "step": f"{mover}: sign IBIS{i}", "mover": mover, "next": nxt or f"{mover}: sign IBIS{i}", "needs": ["decision"], "options": OPTS, **({"ask": ask} if ask else {}), **m})

        held(31)                                                                                          # member-b's question beside member-a's step
        held(32, ask="", nxt="member-a: sign IBIS32\nmember-b: file IBIS32")                              # options with no ask, on a step both have
        held(33, mover="member-b", nxt="member-b: sign IBIS33\nmember-a: file IBIS33")                    # asked of the step's own member, the other has a line
        held(34, mover="member-b")                                                                        # …and the other has none
        question(35, ask=ASK_B, mover="member-a", then="alpha-build", next="member-a: gather the numbers")  # asked of the second member, no step
        held(36, needs=[])                                                                                # an ask still stored, no decision need
        settle(31, 32, 33, 34, 35, 36)
        try:
            _mgates.gate_members(meta(31))
            accepted = True
        except Exception as e:  # noqa: BLE001
            accepted = str(e)
        check("a write may leave a question for one member beside the other's step", accepted is True, accepted)

        where, line, mark = home_row(31, BEA)
        check("the member asked has the item in Your move with the question's cards, though another member moves it", where == "your-move" and 'name="choice"' in mark and 'value="answer"' in mark and "GIRAFFEWORD" in mark and 'value="done"' not in mark and "waiting on" not in line, (where, line, mark))
        where, line, mark = home_row(31, ADA)
        check("the step's owner sees it under Waiting, waiting on that member's pick, with nothing to press", where == "waiting-list" and line == "waiting on member-b's pick" and "<form" not in mark and "GIRAFFEWORD" in mark, (where, line, mark))
        check("the row's token and the pick are the asked member's alone", tokens(BEA, 31) == ["a31"] and tokens(ADA, 31) == [], (tokens(BEA, 31), tokens(ADA, 31)))
        a, b = form_of(31, BEA), form_of(31, ADA)
        check("…as on the item's page, where the owner of the step has a comment box", 'name="choice"' in a and 'name="choice"' not in b and 'value="done"' not in b and 'value="comment"' in b, (a[:500], b[:500]))
        check("…and in the answer frame", frame(31, BEA)[0] == "open" and frame(31, ADA)[0] == "closed", (frame(31, BEA)[0], frame(31, ADA)[0]))
        was = rd(31)
        r = post(31, ADA, act="done")
        check("a Done on that step waits for the pick", code(r) == "askwaits" and rd(31) == was, (code(r), meta(31)))
        r = post(31, BEA, choice="Ship it", act="answer")
        m = meta(31)
        check("the member asked picks: the question goes, the step stays", code(r) == "decision" and "ask" not in m and "options" not in m and m.get("state") == "your-step" and m.get("step") == "member-a: sign IBIS31", (code(r), m))
        where, line, mark = home_row(31, ADA)
        check("…and the step's owner has it back in Your move with Done", where == "your-move" and 'value="done"' in mark, (where, line, mark))
        where, line, mark = home_row(31, BEA)
        check("…while the other member sees whose move it is, as for any item", where == "waiting-list" and line == "member-a picks it up · on member-a's move", (where, line, mark))
        r = post(31, ADA, act="done")
        check("…and their Done is taken", code(r) == "done" and meta(31).get("state") != "your-step", (code(r), meta(31)))

        where, line, mark = home_row(32, ADA)
        check("options with no ask are the item's member's question: theirs in Your move, their part of the step with the cards and no Done", where == "your-move" and "sign IBIS32" in mark and "file IBIS32" not in mark and 'name="choice"' in mark and 'value="answer"' in mark and 'value="done"' not in mark, (where, line, mark))
        check("…with the row's token and the pick theirs alone", tokens(ADA, 32) == ["a32"] and tokens(BEA, 32) == [], (tokens(ADA, 32), tokens(BEA, 32)))
        where, line, mark = home_row(32, BEA)
        check("…and the other member with a line on the step keeps it on Your move, their own line and nothing to press", where == "your-move" and "file IBIS32" in mark and "<form" not in mark, (where, line, mark))
        b = form_of(32, BEA)
        check("…whose page offers a comment box, as the server takes it", 'value="done"' not in b and 'value="comment"' in b, b[:500])
        was = rd(32)
        r = post(32, BEA, act="done")
        check("…their Done writes nothing while the options stand", code(r) == "askwaits" and rd(32) == was, (code(r), meta(32)))
        r = post(32, ADA, act="done")
        check("…nor does a Done of the member asked, which would pass the question on with the step", code(r) == "askwaits" and rd(32) == was and _mgates.asked_member(meta(32)) == "member-a", (code(r), meta(32)))
        r = post(32, ADA, act="note", text="done")
        check("…and their note that says done is kept as a comment: the question is still theirs", code(r) == "comment" and only_a_comment(32, was, "done", "") and _mgates.asked_member(meta(32)) == "member-a" and not answered_pending(32), (code(r), meta(32)))
        r = post(32, BEA, choice="Ship it", act="answer")
        check("…so the other member's pick is still not taken", code(r) == "notyours" and "options" in meta(32), (code(r), meta(32)))
        r = post(32, ADA, choice="Ship it", act="answer")
        m = meta(32)
        check("…and the member asked picks: the question goes, the step stays with them", code(r) == "decision" and "options" not in m and "decision" not in str(m.get("needs")) and m.get("state") == "your-step" and m.get("step") == "member-a: sign IBIS32", (code(r), m))
        r = post(32, ADA, act="done")
        check("…after which their Done passes the step on", code(r) == "done" and meta(32).get("mover") == "member-b" and meta(32).get("state") == "your-step", (code(r), meta(32)))

        question(46, ask="", mover="member-b", then="alpha-build", next="member-b: weigh IBIS46", draft="IBISDRAFT46")      # options with no ask and no step, asked of the second member
        held(47, ask="", nxt="member-a: sign IBIS47\nmember-b: file IBIS47", draft="IBISDRAFT47")                          # …and beside a step both have, with a draft
        held(48, ask="", mover="member-b")                                                                                 # …and beside a step one member alone has
        settle(46, 47, 48)
        where, line, mark = home_row(46, BEA)
        check("options with no ask and no step: the member asked has the cards under their next step, the draft once", where == "your-move" and "weigh IBIS46" in mark and 'name="choice"' in mark and 'value="answer"' in mark and mark.count("IBISDRAFT46") == 1, (where, line, mark))
        where, line, mark = home_row(46, ADA)
        check("…and the other member nothing to press", where == "waiting-list" and "<form" not in mark, (where, line, mark))
        where, line, mark = home_row(47, ADA)
        check("…beside a step, the draft stands once, in the asked member's step", where == "your-move" and 'name="choice"' in mark and mark.count("IBISDRAFT47") == 1, (where, line, mark))
        where, line, mark = home_row(48, BEA)
        check("…also on a step one member alone has: the cards, no step form", where == "your-move" and "sign IBIS48" in mark and 'name="choice"' in mark and 'value="done"' not in mark, (where, line, mark))
        r = post(48, BEA, act="done")
        check("…whose Done, from a page drawn before, ends the item's step as before: it passes to no other member", code(r) == "done" and meta(48).get("state") != "your-step", (code(r), meta(48)))
        held(50, ask="", mover="member-b", options="not a list of options")
        settle(50)
        where, line, mark = home_row(50, BEA)
        check("stored options that break the shape draw no cards, and leave the step its buttons", where == "your-move" and 'value="done"' in mark and 'name="choice"' not in mark, (where, line, mark))

        item(49, state="your-step", step="member-a: sign IBIS49", mover="member-a", then="alpha-build", next="member-a: sign IBIS49\nmember-b: file IBIS49\nmember-b: send IBIS49")
        settle(49)
        waiting = lambda: _web_answers._answers_load().get("a49") or {}
        post(49, BEA, act="note", text="first part word")
        check("another member's part waits for a session like any answer when none waits yet", waiting().get("by") == "member-b" and "first part word" in str(waiting().get("words")), waiting())
        post(49, BEA, act="note", text="second part word")
        check("…and their next one takes its place", waiting().get("by") == "member-b" and "second part word" in str(waiting().get("words")), waiting())
        post(49, ADA, act="note", text="which pen word")
        check("…as the answer of the member asked does", waiting().get("by") == "member-a" and "which pen word" in str(waiting().get("words")), waiting())
        held_back = waiting()
        r = post(49, BEA, act="done", text="done")
        check("another member's Done takes the place of no answer that still waits", code(r) == "partdone" and waiting() == held_back, (code(r), waiting()))

        where, line, mark = home_row(33, ADA)
        check("a member with a line on a step whose member is asked keeps that line on Your move, nothing to press", where == "your-move" and "file IBIS33" in mark and "<form" not in mark, (where, line, mark))
        where, line, mark = home_row(33, BEA)
        check("…which is in that member's Your move", where == "your-move" and 'name="choice"' in mark, (where, line, mark))
        where, line, mark = home_row(34, ADA)
        check("a member with no part reads whose move it is", where == "waiting-list" and line == "member-b picks it up · on member-b's move", (where, line, mark))
        where, line, mark = home_row(35, BEA)
        check("a question with no step, asked of a member who does not move the item, is in their Your move with the cards", where == "your-move" and 'name="choice"' in mark, (where, line, mark))
        where, line, mark = home_row(35, ADA)
        check("…and stays on the mover's Your move, their own next line and no cards", where == "your-move" and "gather the numbers" in mark and 'name="choice"' not in mark, (where, line, mark))
        where, line, mark = home_row(36, ADA)
        check("an ask left with no decision need holds nothing: the step is its owner's", where == "your-move" and 'value="done"' in mark, (where, line, mark))
        where, line, mark = home_row(36, BEA)
        check("…and asks nobody else", where == "waiting-list" and line == "member-a picks it up · on member-a's move", (where, line, mark))
        r = post(36, ADA, act="done")
        check("…and the Done is taken", code(r) == "done" and meta(36).get("state") != "your-step", (code(r), meta(36)))

        question(38, options=None, ask=ASK_B, mover="member-a", then="alpha-build", next="member-a: gather the totals")      # a question to write an answer to: no options
        settle(38)
        where, line, mark = home_row(38, BEA)
        check("a question with no options is a question: in the asked member's Your move", where == "your-move" and "<form" in mark, (where, line, mark))
        beside_q = {"state": "your-step", "step": "member-a: sign IBIS31", "mover": "member-a", "needs": ["decision"], "ask": ASK_B}
        check("the step is held for the member asked, and waits for the step's member alone", _mgates.held_for(beside_q) == "member-b" and [_mgates.step_waits(beside_q, w) for w in ("member-a", "member-b")] == [True, False],
              (_mgates.held_for(beside_q), [_mgates.step_waits(beside_q, w) for w in ("member-a", "member-b")]))
        own = {**beside_q, "step": "member-b: sign IBIS31", "mover": "member-b"}
        check("…never for the member asked, whose own step stands beside their question", not _mgates.step_waits(own, "member-b"))
        bare = {"state": "your-step", "step": "member-a: sign IBIS31", "mover": "member-a", "needs": ["decision"], "next": "member-a: sign IBIS31\nmember-b: file IBIS31"}
        check("a decision need with neither ask nor options is no question: nobody's pick is waited for, and the step's members answer the step", _mgates.pick_of(bare) == "" and _mgates.held_for(bare) == "" and _mgates.may_answer(bare, "member-b") and _mgates.may_answer(bare, "member-a"), (_mgates.pick_of(bare), _mgates.may_answer(bare, "member-b")))
        check("…and with an option stored, or an ask, the question is the asked member's alone", _mgates.pick_of({**bare, "options": OPTS}) == "member-a" and not _mgates.may_answer({**bare, "ask": ASK}, "member-b"), (_mgates.pick_of({**bare, "options": OPTS}),))
        stale = {**beside_q, "state": "your-call"}
        check("an item that is no step holds none, whatever step text it still stores", _mgates.held_for(stale) == "" and not _mgates.step_waits(stale, "member-a") and _mgates.pick_of(stale) == "member-b", (_mgates.held_for(stale), _mgates.pick_of(stale)))

        # ---- the line `client.py get answer` prints, read by the parked-question reader of the fleet's supervisor (contrib/question-board.py answer), when a checkout of it is at hand
        SALA = pathlib.Path(os.environ.get("SALAMANDER_DIR") or os.path.expanduser("~/salamander"))
        READER = SALA / "contrib/question-board.py"
        SALA_STATE = T / "sala-state"
        PERM = [{"label": "Yes", "line": "Allow this exact call.", "recommended": False}, {"label": "No", "line": "Deny it.", "recommended": True}]
        QCALLS = {"one": {"tool": "AskUserQuestion", "tool_input": {"questions": [{"question": "Which?", "header": "Pick", "multiSelect": False, "options": [{"label": "Ship it", "description": "a"}, {"label": "Hold it", "description": "b"}]}]}},
                  "two": {"tool": "AskUserQuestion", "tool_input": {"questions": [{"question": "Which plan?", "header": "Plan", "multiSelect": False, "options": [{"label": "Plan A", "description": "a"}, {"label": "Plan B", "description": "b"}]},
                                                                                    {"question": "Which colour?", "header": "Colour", "multiSelect": False, "options": [{"label": "Red", "description": "a"}, {"label": "Blue", "description": "b"}]}]}},
                  "perm": {"tool": "Bash", "tool_input": {"command": "ls"}}}
        for qid, call in QCALLS.items():
            (SALA_STATE / "questions" / qid).mkdir(parents=True, exist_ok=True)
            (SALA_STATE / "questions" / qid / "record.json").write_text(json.dumps({"qid": qid, **call, "state": "parked", "item": "", "filed": ""}))
        FAKE = T / "fake-client"
        FAKE.write_text('#!/bin/sh\ncat "$0.line"\n'); FAKE.chmod(0o755)

        def reader_takes(qid, line):
            """The words question-board.py answer hands to the parked call for this line (None when it refuses): the client it runs prints the line."""
            pathlib.Path(f"{FAKE}.line").write_text(line + "\n")
            env = {**os.environ, "SALA_STACKSHOT_CLIENT": str(FAKE), "SALA_STATE_DIR": str(SALA_STATE), "SALA_QUESTION_ID": qid, "SALA_QUESTION_ITEM": "item-1"}
            r = subprocess.run([sys.executable, "-I", "-S", str(READER), "answer"], env=env, capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=60)
            return r.stdout.strip() if r.returncode == 0 else None

        def table(tag, base, email, mover):
            """The rows a parked question is answered by, each through the item's answer route as the member asked: the line a script gets is a decision whose label and words are the member's own, and the reader takes it."""
            rows = [("a picked option", "one", OPTS[:2], dict(choice="Hold it"), "Hold it"),
                    ("a picked option with a note", "one", OPTS[:2], dict(choice="Hold it", text="go slow"), "Hold it"),
                    ("a picked Yes on a permission question", "perm", PERM, dict(choice="Yes"), "Yes"),
                    ("a typed option label", "one", None, dict(text="Hold it"), "Hold it"),
                    ("a typed number", "one", None, dict(text="2"), "2"),
                    ("typed answers to a two-question call", "two", None, dict(text="1: Plan B\n2: Blue"), "1: Plan B\n2: Blue"),
                    ("a typed yes", "perm", None, dict(text="yes"), "yes")]
            for n, (what, qid, opts, data, want) in enumerate(rows):
                i = base + n
                question(i, ask="Decide: Which? · Recommend: none · Stakes: low · By: Fri", options=opts, mover=mover, then="alpha-build")
                r = post(i, email, act="answer", **data)
                line = handover_svc._answer_line(rd(i)); f = line.split("\t")
                check(f"{tag}: {what} is a decision, the label and the words are the member's own", code(r) == "decision" and f[0] == "decision" and f[1] == data.get("choice", "") and f[2] == data.get("text", "").replace("\n", " / "), (code(r), line))
                if READER.is_file():
                    got = reader_takes(qid, line)
                    check(f"{tag}: the parked-question reader takes {what}", got is not None and want in got, (line, got))

        # ---- 7e. the answer line a script reads
        kind = lambda m: handover_svc._answer_line({"metadata": m}).split("\t")[0]
        text_of = lambda i: handover_svc._answer_line(rd(i)).split("\t")[2]
        item(37, state="your-step", step="member-a: sign IBIS37", mover="member-a", then="alpha-build", next="member-a: sign IBIS37\nmember-b: file IBIS37")
        settle(37)
        r = post(37, BEA, act="done")
        check("another member's Done on a shared step is no decision to a script", code(r) == "partdone" and kind(meta(37)) == "comment" and text_of(37).startswith("member-b, on the step"), (code(r), handover_svc._answer_line(rd(37))))
        r = post(37, ADA, act="done")
        check("…the Done of the member the step is asked of is", code(r) == "done" and kind(meta(37)) == "decision", (code(r), handover_svc._answer_line(rd(37))))
        rec = lambda by, ts, **k: {"ts": ts, "kind": "decision", "choice": "Ship it", "via": "board", **({"by": by} if by else {}), **k}
        mine, theirs = rec("", 100.0, ask=ASK), rec("member-b", 200.0, ask="Decide: member-a: pick · Recommend: yes · Stakes: low · By: Fri")
        check("a decision on a question that names another member is no decision", kind({"answers": [theirs]}) == "comment", handover_svc._answer_line({"metadata": {"answers": [theirs]}}))
        got = handover_svc._answer_line({"metadata": {"answers": [mine, theirs]}})
        check("…and does not take the place of the one that is", got.startswith("decision\t") and "member-b" not in got, got)
        check("the named member's own decision counts, and one on a question that names nobody", kind({"answers": [rec("member-b", 1.0, ask=ASK_B)]}) == "decision" and kind({"answers": [rec("member-b", 1.0, ask=ASK)]}) == "decision")
        check("…so does a first member's, written under no name, on a question that names them", kind({"answers": [rec("", 1.0, ask="Decide: member-a: pick · Recommend: yes · Stakes: low · By: Fri")]}) == "decision")

        # ---- 7e2. whom a question names is read one way, by the member asked and by the record of the answer
        for n, (what, ask_text, mover) in enumerate((("`<name> to …`", "Decide: member-b to own the vendor call? · Recommend: Ship it · Stakes: low · By: Fri", "member-a"),
                                                     ("an alias", "Decide: MB to own the vendor call? · Recommend: Ship it · Stakes: low · By: Fri", "member-a"),
                                                     ("`you:`, which names nobody", "Decide: you: pick it · Recommend: Ship it · Stakes: low · By: Fri", "member-b"),
                                                     ("a name before a colon", "Decide: member-b: pick it · Recommend: Ship it · Stakes: low · By: Fri", "member-a"))):
            i = 60 + n
            question(i, ask=ask_text, options=OPTS[:2], mover=mover, then="alpha-build")
            m_ = meta(i); m_["answers"] = [{"ts": now - 500, "kind": "decision", "choice": "Hold it", "via": "board", "by": "member-a", "ask": "Decide: older · Recommend: Hold it · Stakes: low · By: Mon"}]
            (T / f"store/a/{i}.json").write_text(json.dumps({**rd(i), "metadata": m_}))
            r = post(i, ADA, choice="Ship it", act="answer")
            check(f"{what}: the member not asked is refused", code(r) == "notyours", code(r))
            r = post(i, BEA, choice="Ship it", act="answer")
            line = handover_svc._answer_line(rd(i))
            check(f"{what}: the member asked answers it, and the line is that decision, not the earlier one", code(r) == "decision" and line.split("\t")[:3] == ["decision", "Ship it", ""], (code(r), line))
            r = post(i, BEA, choice="Ship it", act="answer")
            check(f"{what}: the question is answered once", code(r) == "stale", code(r))
        # the home row of the member asked draws the answer form for either opener, with no stored options
        for n, (what, ask_text) in enumerate((("`<name>:`", "Decide: member-b: own the vendor call? · Recommend: Ship it · Stakes: low · By: Fri"),
                                              ("`<name> to …`", "Decide: member-b to own the vendor call? · Recommend: Ship it · Stakes: low · By: Fri"),
                                              ("an alias", "Decide: MB to own the vendor call? · Recommend: Ship it · Stakes: low · By: Fri"))):
            i = 80 + n
            question(i, ask=ask_text, options=None, mover="member-a", then="alpha-build", next="member-a: gather the numbers")
            settle(i)
            where, line, mark = home_row(i, BEA)
            check(f"{what}, no stored options: the member asked has it in Your move with the answer form", where == "your-move" and 'name="choice"' in mark and 'name="text"' in mark and "hanswer" in mark, (where, line, mark))
            where, line, mark = home_row(i, ADA)
            check(f"{what}, no stored options: the mover has no answer form for it", 'name="choice"' not in mark and "hanswer" not in mark, (where, line, mark))
        check("one rule names the member a Decide part asks", [getattr(_forms.named_in(d), "name", None) for d in ("member-b to own it?", "MB: pick", "you: pick", "whether member-b owns it", "Member-B: pick")] == ["member-b", "member-b", None, None, "member-b"])
        table("two members", 100, BEA, "member-b")

        # ---- 7e3. an answer already waiting at deploy time, stored with no `by`, is no sender's: another member's Done on a shared step leaves its words
        for i, by in ((70, None), (71, "member-b")):
            item(i, state="your-step", step=f"member-a: sign IBIS{i}", mover="member-a", then="alpha-build", next=f"member-a: sign IBIS{i}\nmember-b: file IBIS{i}")
            settle(i)
            st = _web_answers._answers_load()
            st[f"a{i}"] = {"ts": now - 10, "owner": "", "project": "projects/alpha", "told": [], "words": "OLDWORDS", **({"by": by} if by else {})}
            _web_answers._answers_save(st)
            r = post(i, BEA, act="done", text="done")
            words = _web_answers._answers_load().get(f"a{i}", {}).get("words", "")
            check(f"a waiting answer stored {'with no `by`' if not by else 'by the sender'}: another member's Done {'leaves its words' if not by else 'replaces them with the sender'}", code(r) == "partdone" and (words == "OLDWORDS") == (by is None), (code(r), words))

        # ---- 7f. the lines the sessions get, beside a member's name
        def heard(i): return " | ".join(said(i))
        item(41, state="your-step", step="member-b: sign IBIS41", mover="member-b", then="alpha-build", next="member-b: sign IBIS41")
        item(42, state="your-step", step="member-b: sign IBIS42", mover="member-b", then="alpha-build", next="member-b: sign IBIS42")
        item(43, state="your-step", step="member-a: send IBIS43", mover="member-a", then="alpha-build", next="member-a: send IBIS43")
        item(44, state="your-step", step="member-b: sign IBIS44", mover="member-b", then="alpha-build", next="member-b: sign IBIS44")
        item(45, needs=["alpha-build"], mover="alpha-build", next="alpha-build: build it", **{_askl.LEFT: {"ask": ASK_B}})
        settle(41, 42, 43, 44, 45)
        told.clear()
        post(41, BEA, act="done", text="")
        check("a Done: their step", "member-b did their step" in heard(41) and " his " not in heard(41), heard(41))
        item(90, state="your-step", step="member-b: sign IBIS90", mover="member-b", then="alpha-build", next="member-b: sign IBIS90")
        settle(90)
        post(90, BEA, act="done", text="signed, I think")
        check("a Done pressed with a note is a note: their note, to judge, and their step is not told as done", all(w in heard(90) for w in ("sent a note on their step", "with their note")) and "did their step" not in heard(90), heard(90))
        post(42, BEA, act="note", text="which pen should it be?")
        check("a note: their step and note, and what they will do", all(w in heard(42) for w in ("sent a note on their step", "with their note", "if it says they will do the step", "leave their step open")) and " his " not in heard(42), heard(42))
        answer_svc._answer("a43", "", "", "done", via="mail", mail={"step": "member-a: send IBIS43", "since": rd(43)["state_updated"], "note": "A sent mail fits the step."})
        check("a mail tick: their step", "fits their step" in heard(43), heard(43))
        post(44, BEA, act="note", text="done")
        check("a note read as done: their step was ticked", "ticked their step" in heard(44) + str(last(44).get("applied")), (heard(44), last(44)))
        post(45, BEA, choice="Ship it", act="answer")
        check("a late pick: the ask taken off their move", "took off their move" in str(last(45).get("text")), last(45))

        # ---- 7g. an item that cannot be read gives no token
        (T / "store/a/39.json").write_text("{")
        try:
            check("an item that cannot be read gives no member its row's token", tokens(ADA, 39) == [] and tokens(BEA, 39) == [], (tokens(ADA, 39), tokens(BEA, 39)))
        finally:
            (T / "store/a/39.json").unlink()

        # ---- 8. one member: nothing here applies
        _cfg.CFG["members"] = ONE
        board_home._board_home_drop()
        check("a board of one member is not one of several", not _mgates.many())
        check("one member: no item waits for a member's pick, and no step is held", _mgates.pick_of(beside_q) == "" and _mgates.held_for(beside_q) == "" and not _mgates.step_waits(beside_q, "member-a"), (_mgates.pick_of(beside_q), _mgates.held_for(beside_q)))
        question(21, ask=ASK_B, mover="member-a", then="alpha-build")          # the ask names somebody who is no member of this board
        question(22, next="Acme: price the quote", then="alpha-build")
        step(23)
        question(24, mover="member-a", then="alpha-build", handoff=handed("member-a"), next="member-a: answer the ask above")
        question(25, mover="member-a", then="alpha-build", handoff=handed("member-a"), next="member-a: answer the ask above")
        question(26, ask=ASK_B, then="alpha-build")
        held(28, ask="")                                                       # options with no ask beside a step
        settle(28)
        where, line, mark = home_row(28, ADA)
        check("one member: options with no ask beside a step draw the step's buttons on Home, as before", where == "your-move" and 'value="done"' in mark and 'name="choice"' not in mark, (where, line, mark))
        check("one member: any item may be answered", all(_mgates.may_answer(meta(i), "member-a") and _mgates.may_answer(meta(i), "somebody-else") for i in (21, 22, 23)))
        for i in (21, 22):
            f = form_of(i, ADA)
            check(f"one member: item {i}'s page draws the answer cards, whatever it names", 'name="choice"' in f and 'value="answer"' in f, f[:600])
            s, text = frame(i, ADA)
            check(f"one member: item {i}'s answer frame is open", s == "open" and 'name="choice"' in text, (s, text[-1200:]))
        f = form_of(23, ADA)
        check("one member: the step has its Done and Send note", 'value="done"' in f and 'value="note"' in f, f[:600])
        check("one member: a token for every item asked about", tokens(ADA, 21, 22, 23, 24) == ["a21", "a22", "a23", "a24"], tokens(ADA, 21, 22, 23, 24))
        msgs = json.loads(html.unescape(re.search(r'data-msgs="([^"]*)"', frame(21, ADA)[1]).group(1)))
        check("one member: the frame's notices are the ones every board has", set(msgs) == set(ui_render.Board._SENT_KEYS), sorted(msgs))
        for path in ("/items/a21?sent=notyours", "/?sent=notyours", "/items/a21?sent=askwaits", "/?sent=askwaits"):
            text = html.unescape(get(path, ADA).text)
            check(f"one member: {path} draws no notice of a board of several members", not any(i18n.EN[k] in text for k in ("sent.notyours", "sent.notyours_home", "sent.askwaits", "sent.askwaits_home")), text[:1500])
        r = post(21, ADA, choice="Ship it", act="answer")
        check("one member: a pick is a decision, recorded under no name", code(r) == "decision" and "ask" not in meta(21) and "by" not in last(21) and pending(21), (code(r), meta(21)))
        out = answer_svc._answer("a26", "Ship it", "", "answer", by="somebody-else")
        check("one member: the answer path asks no name of its caller, as before", out == "decision" and "ask" not in meta(26), (out, meta(26)))
        told.clear()
        r = post(23, ADA, act="done")
        check("one member: a Done ends the step", code(r) == "done" and meta(23).get("mover") == "alpha-build", (code(r), meta(23)))
        check("one member: the lines the sessions get read as before", "did his step" in " | ".join(said(23)), said(23))
        held(27, ask=ASK, mover="member-a")
        settle(27)
        where, line, mark = home_row(27, ADA)
        check("one member: a question beside a step is on Your move with its cards, as before", where == "your-move" and 'name="choice"' in mark and "waiting on" not in line, (where, line, mark))
        r = post(27, ADA, act="done")
        check("one member: a Done beside the question is taken, as before", code(r) == "done", (code(r), meta(27)))
        old = {"answers": [rec("somebody-else", 1.0, ask="Decide: member-b: pick · Recommend: yes · Stakes: low · By: Fri", asked="member-b")]}
        check("one member: every decision is a decision to a script", kind(old) == "decision", handover_svc._answer_line({"metadata": old}))
        post(24, ADA, act="comment", text="noted")
        check("one member: a comment on the board ends the hand-off", not handoff_open(24), meta(24).get("handoff"))
        ghev_svc._github_comment("a25", comment(3))
        check("one member: a comment on GitHub ends the hand-off", not handoff_open(25), meta(25).get("handoff"))
        table("one member", 120, ADA, "member-a")

    print(("ok" if not fails else "FAILED") + f": answer other person scenario, {len(ran)} checks" + (f", {len(fails)} failed" if fails else "")); sys.stdout.flush(); os._exit(1 if fails else 0)



def part_answer_reach():
    """Scenario test for: his board answer reaches the item's contact and the front agents he is talking to, as a held line and never a turn of its own, and a session that writes with an older picture of the item is told so.
Fixture data, no live store, no network, no tmux: the push is a fake script that logs what it was given; the front gate and the held store are the real ones.

  1  an answer on an item reaches the item's contact when that session is not in the item's needs: a held line for its next turn (no push, no mark), the same line the sessions in the needs get, handed over once; the sessions in
     the needs are pushed as before; the pending answer lists only the sessions that hold the item, so a contact's write does not settle it
  2  a session that is both in the needs and the contact is told once, by the needs path
  3  a front agent he talked to 10 minutes ago, which the item does not name, gets the held line; the same agent 31 minutes ago does not; the window is the presence window (the one constant); a background agent he wrote to does not
  4  a contact that is a background agent gets the plain push; an item with no contact to name is unchanged; an item with no stored contact reaches its project's -main agent; a front agent whose hook cannot fetch held lines is
     told nothing, as the front gate does for any fyi; a long answer is cut to the store's line limit with the link kept
  5  a comment and a Done on his step reach them too; two answers wait together and are handed over in one turn, oldest first
  6  an update by a session that has not written since his answer carries the line (his words and their time) and still applies; a session that wrote after his answer, an item he never answered and a write with no
     session behind it carry none; a close carries it too
  7  a session the answer was handed to (the told list kept on the answer's own record: a decision, a comment, two sessions writing in turn, after the escalation dropped the pending answer) is not told its own news on its first write; one that was not told is
  8  a front agent is never sent the plain push: when the gate fails, when the role read fails, nobody is told and the contact's History line stays; a front agent that is no contact leaves no History line on the item
  9  the line leans toward silence when the item's history cannot be read in full: more than 60 newer revisions, a store outside git
 10  a contact that is also a front agent he is talking to now is told once
 11  after his answer the project's builder moves an item whose needs name a front agent (the front agent stays in needs and is handed a held line, never a push); a project with no builder, a builder that cannot take the item,
     a stored then that is the front agent, and a comment, keep what they had or follow the same rule
 12  a front agent that holds the item's first open named step (past his own lines) keeps the item after his answer, a pick or a Done: the answer is pushed to it as the holder, marked for him (a bare Done too: a turn), and the
     builder is neither made the mover nor told; a step of the builder's, one that comes after it, or none, leaves the builder taking the item as in 11
 13  the raise a front agent files itself with the update tool (needs the decision alone, or a step of his with the front agent in needs, or with no session in needs), its own named step first: the write stores no builder as `then`,
     and his pick or Done keeps the front agent as the mover, pushed as the holder; a builder's first step, or none, leaves the builder as before

    tests/run-suite answer_routes        → exit 0 / 1"""
    import json, os, re, sys, pathlib, time, logging, subprocess
    SCR =os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
    import _scratch, _instance, _stored_roles
    tmp = _scratch.mkdtemp(prefix="answerreach-"); T = pathlib.Path(tmp)
    toml = _instance.apply(pathlib.Path(STACK, "stackshot.example.toml").read_text(encoding="utf-8"))
    toml, n = re.subn(r'(?m)^fleet_names = "[^"]*"', f'fleet_names = "{tmp}/names.tsv"', toml); assert n == 1
    toml = _instance.set_person(toml)
    _env.write(tmp, toml, prefixes=True, transcripts=("no-such-root", "transcripts"), require_marks=False)
    for d in ("state", "store/a", "fleet/a", "brain/projects", "transcripts/-home-x", "cli", "secrets"): (T / d).mkdir(parents=True)
    NAMES = ("demo-main", "demo-lead", "demo-side", "demo-builder", "demo-peer", "demo-keeper", "demo-solo")
    U = {n: f"00000000-0000-4000-8000-0000000000{i:02d}" for i, n in enumerate(NAMES, 1)}
    now0 = time.time()
    (T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "testbox", "claude": "1.0.0", "online": {"ok": True, "since": "2026-01-01T00:00:00Z"}}))
    (T / "fleet/a/sessions.json").write_text(json.dumps({u: {"name": n, "machine": "a"} for n, u in U.items()}))
    def proj(session, agents, back):
        return {"title": "x", "name": "x", "org": "home", "tags": [], "type": "project", "session": session, "status": "active", "board": [], "board_open": 0, "agents": agents, "back_agents": back}
    # alpha: front demo-main (its -main agent) and demo-lead, background demo-builder (builds); beta: front demo-side; gamma: one background agent and no front agent
    ALPHA = {"demo-main": "the front", "demo-lead": "the second front", "demo-builder": "builds, merges and releases the code"}
    BETA = {"demo-side": "the front"}
    GAMMA = {"demo-peer": "keeps the pages"}
    (T / "store/projects.json").write_text(json.dumps({"pages": {
        "projects/alpha": proj("demo-keeper", ALPHA, {"demo-builder": ALPHA["demo-builder"]}),
        "projects/beta": proj("demo-solo", BETA, {}),
        "projects/gamma": proj("demo-keeper", GAMMA, GAMMA)}}))
    _stored_roles.backfill((T / "store/projects.json").parent)
    for key, name, agents, back in (("alpha", "demo-keeper", ALPHA, ["demo-builder"]), ("beta", "demo-solo", BETA, []), ("gamma", "demo-keeper", GAMMA, ["demo-peer"])):
        front = [k for k in agents if k not in back]
        (T / f"brain/projects/{key}.md").write_text(f"---\ntitle: {key}\ndisplay-name: {name}\nagents:\n" + "".join(f"  {k}: {agents[k]}\n" for k in front)
                                                     + ("  background:\n" + "".join(f"    {k}: {agents[k]}\n" for k in back) if back else "") + f"---\n\n# {key}\n\n## Current state\n\nSTATE-OF-{key.upper()}: open.\n\n<!-- timeline -->\n")
    (T / "store/next-id").write_text("900"); (T / "store/anchors.json").write_text("{}")
    git = lambda *a: subprocess.run(["git", "-C", f"{tmp}/store", "-c", "user.name=t", "-c", "user.email=t@example.invalid", *a], check=True, capture_output=True)
    git("init", "-q"); git("add", "-A"); git("commit", "-q", "--allow-empty", "-m", "fixture")      # the store is under git, as the board's is: a session's earlier writes are read from its revisions
    DESC = "- A thing\n- It lives here\n- Done when done"
    OPTS = [{"label": "Wait", "line": "Wait for the next release", "recommended": False}, {"label": "Ship", "line": "Ship it now as it is", "recommended": True}]
    STEP = "run the one line `deploy it` on the box"
    def item(i, project="projects/alpha", mover="demo-builder", **meta):
        base = {"owner": U["demo-peer"], "project": project, "next": f"{mover}: do the thing", "mover": mover}
        base.update(meta)
        (T / f"store/a/{i}.json").write_text(json.dumps({"id": str(i), "subject": f"[home] item {i}", "description": DESC, "status": "open", "updated": now0 - 7200, "state_updated": now0 - 7200,
                                                          "confirmed": now0 - 7200, "written_by": "demo-lead", "written_by_id": U["demo-lead"], "written_at": now0 - 7200, "metadata": base}))
    def rd(i): return json.loads((T / f"store/a/{i}.json").read_text())
    fails = []; ran = []
    def check(name, cond, got=None):
        ran.append(name)
        if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:900]}" if got is not None else ""))
    sys.path.insert(0, STACK); logging.disable(logging.INFO)
    from stackshot.web import server; from stackshot.web.tools import anchors as _wt_anchors; from stackshot.web.tools import route as _wt_route
    from stackshot.core import config as _config
    from stackshot.service import answer as answer_svc, update as update_svc, telling, handoff as handoff_svc
    from stackshot.waits import held
    from stackshot.router import routing
    from stackshot.service import contacts as contacts_svc, github_events as ghev
    from stackshot.web import publish as _web_publish, page_debts as _web_page_debts
    _env.no_publish()
    _web_page_debts._owing_note = lambda debtor: ""
    PUSHLOG = T / "push.log"
    (T / "fakepush.py").write_text(f"import sys, json\na = sys.argv[1:]\nif a[:1] == ['--from']: a = a[2:]\nopen({str(PUSHLOG)!r}, 'a').write(json.dumps(a) + '\\n')\nprint('delivered → ' + a[0])\n")
    telling.PUSH = [sys.executable, str(T / "fakepush.py")]
    THREADS = []
    _real_tell = telling.tell_woken
    def _tell(gid, who, note, tag="wake", result=None):
        th = _real_tell(gid, who, note, tag)
        if th: THREADS.append(th)
        return th
    telling.tell_woken = _tell
    def drain():
        while THREADS: THREADS.pop(0).join(30)
    def pushes(): return [json.loads(l) for l in PUSHLOG.read_text().splitlines()] if PUSHLOG.exists() else []
    handoff_svc.CLI_SESSIONS = T / "cli"
    def cli_row(who):
        """The CLI's own registry row of a pane on this box: an interactive pane with its sessionId."""
        (T / f"cli/{os.getpid()}-{who}.json").write_text(json.dumps({"pid": os.getpid(), "kind": "interactive", "sessionId": U[who], "name": who, "status": "idle", "startedAt": int((now0 - 3600) * 1000),
                                                                      "statusUpdatedAt": int((now0 - 75) * 1000), "updatedAt": int((now0 - 75) * 1000)}))
    def stamp(who, age=60.0):
        """The prompt hook's stamp file for a pane: epoch seconds of his last prompt in it, `age` seconds ago."""
        p = T / "state/prompts" / U[who]; p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(f"{time.time() - age:.0f}\n")
    def unstamp(who): (T / "state/prompts" / U[who]).unlink(missing_ok=True)
    for n in NAMES: cli_row(n)
    _config.CFG["model"] = {"brief_required": False}      # these decisions are about who is told, not about the brief
    _config.CFG.pop("presence", None)

    LOGGED = []
    _real_log = telling._front_held_log
    telling._front_held_log = lambda gid, who, kind, reason, note, **kw: (LOGGED.append((gid, who)), _real_log(gid, who, kind, reason, note, **kw))[1]
    def answer(gid, *a):
        """One answer through the real `_answer` and the real tell_woken (the fake push) and the real front gate → (what happened, {name: [notes pushed to it]}, {name: the text its next turn is handed from the held store})."""
        p0 = len(pushes()); h0 = {n: held.count(U[n]) for n in NAMES}
        out = answer_svc._answer(gid, *a); drain()
        got = {}
        for who, note in pushes()[p0:]:
            got.setdefault(next((n for n, u in U.items() if u == who), who), []).append(note)
        kept = {n: held.take(U[n]) for n in NAMES if held.count(U[n]) > h0[n]}
        return out, got, kept
    ASK = "Decide: whether to ship · Recommend: ship · Stakes: a day · By: no date"
    FRONTS = ("demo-main", "demo-lead", "demo-side")
    for n in FRONTS: held.mark_client(U[n], n)      # the hooks of the front panes fetch held lines (the gate's rollout test)

    # ================================================================ 1. the contact, not in the needs
    item(1, needs=["decision", "demo-builder"], ask=ASK, options=OPTS, contact="demo-lead")
    out, got, kept = answer("a1", "Ship", "go now", "answer")
    check("1 the answer is recorded as a decision", out == "decision" and rd(1)["metadata"]["answers"][-1]["choice"] == "Ship", out)
    check("1 the session in the needs hears it, once, as before: a push, unmarked", len(got.get("demo-builder", [])) == 1 and got["demo-builder"][0].startswith("[stackshot] Oliver answered a1 on the board: Ship — go now"), got)
    check("1 the contact, not in the needs, is handed it as a held line: no push, so no turn of its own", "demo-lead" not in got and set(got) == {"demo-builder"} and "demo-lead" in kept, (got, kept))
    check("1 …the held line is the same line, with his words and the item's link, and carries no mark", got["demo-builder"][0] in kept.get("demo-lead", "") and "[for Oliver]" not in kept.get("demo-lead", ""), kept)
    check("1 …it is handed over once: the next turn finds the store empty", held.count(U["demo-lead"]) == 0 and held.take(U["demo-lead"]) == "")
    check("1 the project's -main agent, not named by the item and not in conversation, is told nothing", "demo-main" not in kept and "demo-main" not in got, (got, kept))
    check("1 the pending answer lists the session that holds the item, not the contact (its write must not settle it)",
          json.loads((T / "state/answers.json").read_text())["a1"]["told"] == [U["demo-builder"]], (T / "state/answers.json").read_text())
    check("1 the front gate left its board line on the item, as for any held notice to a front agent", "demo-lead" in json.dumps(rd(1)["metadata"].get("front_quiet")), rd(1)["metadata"].get("front_quiet"))

    # ================================================================ 2. both in the needs and the contact: once, by the needs path
    item(2, needs=["decision", "demo-builder", "demo-lead"], ask=ASK, options=OPTS, contact="demo-lead")
    out, got, kept = answer("a2", "Ship", "", "answer")
    check("2 a front agent in the needs and the contact is told once, as a held line (the builder holds the item, so no push starts a turn of its own)", "demo-lead" not in got and kept.get("demo-lead", "").count("answered a2") == 1 and len(got.get("demo-builder", [])) == 1, (got, kept))

    # ================================================================ 3. the front agent he is talking to now
    item(3, needs=["decision", "demo-builder"], ask=ASK, options=OPTS, contact="demo-lead")
    stamp("demo-side", 10 * 60)
    out, got, kept = answer("a3", "Ship", "go", "answer")
    check("3 a front agent of another project he talked to 10 minutes ago, not on the item, is handed it as a held line, no push", "demo-side" in kept and "demo-side" not in got and got["demo-builder"][0] in kept.get("demo-side", ""), (got, kept))
    FQ3 = json.dumps(rd(3)["metadata"].get("front_quiet"))
    check("3 only the contact leaves a History line on the item: a front agent of another project he talks to has the routing-log line alone", "demo-lead" in FQ3 and "demo-side" not in FQ3, FQ3)
    check("3 …the routing-log line is written for it all the same", ("a3", U["demo-side"]) in LOGGED, LOGGED)
    check("3 …and the contact and the session in the needs are told as in 1", "demo-lead" in kept and len(got.get("demo-builder", [])) == 1 and set(got) == {"demo-builder"} and set(kept) == {"demo-lead", "demo-side"}, (got, kept))
    item(4, needs=["decision", "demo-builder"], ask=ASK, options=OPTS, contact="demo-lead")
    stamp("demo-side", 31 * 60)
    out, got, kept = answer("a4", "Ship", "go", "answer")
    check("3 the same agent 31 minutes after his last message is not told (the presence window is 30 minutes)", "demo-side" not in kept and "demo-side" not in got and set(kept) == {"demo-lead"}, (got, kept))
    item(5, needs=["decision", "demo-builder"], ask=ASK, options=OPTS, contact="demo-lead")
    stamp("demo-side", 29 * 60); stamp("demo-peer", 60)     # a background agent he wrote to is no front agent: not reached by the window
    _config.CFG["presence"] = {"minutes": 5}
    out, got, kept = answer("a5", "Ship", "go", "answer")
    check("3 the window is the presence constant: with [presence] minutes = 5 a 29 minute old stamp is out", "demo-side" not in kept and "demo-peer" not in got and "demo-peer" not in kept, (got, kept))
    _config.CFG.pop("presence", None)
    item(6, needs=["decision"], ask=ASK, options=OPTS, contact="demo-lead")
    stamp("demo-side", 20 * 60); stamp("demo-peer", 60)
    out, got, kept = answer("a6", "Ship", "go", "answer")
    check("3 a background agent he talked to is not told for that (only a front agent is reached by the window)", "demo-peer" not in got and "demo-peer" not in kept and "demo-side" in kept, (got, kept))
    unstamp("demo-side"); unstamp("demo-peer")

    # ================================================================ 4. a background contact, no contact at all, no stored contact; what the front gate does when it cannot hold
    item(7, needs=["decision", "demo-builder"], ask=ASK, options=OPTS)
    _real_contact_of = contacts_svc._contact_of
    contacts_svc._contact_of = lambda meta: "demo-peer"        # a contact the roles do not list as a front agent: a background agent
    out, got, kept = answer("a7", "Ship", "go", "answer")
    contacts_svc._contact_of = _real_contact_of
    check("4 a contact that is a background agent is told as the sessions in the needs are: the plain push, no mark, no held line", got.get("demo-peer") == got.get("demo-builder") and len(got.get("demo-peer", [])) == 1 and not got["demo-peer"][0].startswith("[for ") and "demo-peer" not in kept, (got, kept))
    item(8, project="projects/gamma", mover="demo-peer", needs=["decision", "demo-peer"], ask=ASK, options=OPTS)
    out, got, kept = answer("a8", "Ship", "go", "answer")
    check("4 a project that lists no front agent and an item with no contact: only the session in the needs is told, as before", set(got) == {"demo-peer"} and len(got["demo-peer"]) == 1 and not kept, (got, kept))
    item(18, project="projects/gamma", needs=["decision", "demo-builder"], ask=ASK, options=OPTS)
    check("4 a project with a lead and no front agent: the board reads the lead as the contact", contacts_svc._contact_label(rd(18)) == "demo-peer", contacts_svc._contact_label(rd(18)))
    out, got, kept = answer("a18", "Ship", "go", "answer")
    check("4 …and the answer is not copied to the lead: only the session in the needs is told", set(got) == {"demo-builder"} and not kept, (got, kept))
    item(9, needs=["decision", "demo-builder"], ask=ASK, options=OPTS)
    out, got, kept = answer("a9", "Ship", "go", "answer")
    check("4 an item with no stored contact reaches its project's -main agent (the contact as the board reads it), as a held line, once", set(kept) == {"demo-main"} and set(got) == {"demo-builder"}, (got, kept))
    item(15, needs=["decision", "demo-builder"], ask=ASK, options=OPTS, contact="demo-lead")
    _real_can = held.can_fetch
    held.can_fetch = lambda target, now=None: False      # a front pane whose hook does not fetch held lines (a cloud session, an old checkout)
    out, got, kept = answer("a15", "Ship", "go", "answer")
    held.can_fetch = _real_can
    check("4 a front agent whose hook cannot fetch held lines: what the front gate does for any fyi, nobody told (no push, no held line); the board's History line stays",
          "demo-lead" not in got and "demo-lead" not in kept and "demo-lead" in json.dumps(rd(15)["metadata"].get("front_quiet")), (got, kept, rd(15)["metadata"].get("front_quiet")))
    item(16, needs=["decision", "demo-builder"], ask=ASK, options=OPTS, contact="demo-lead")
    out, got, kept = answer("a16", "Ship", "word " * 120, "answer")
    last = (kept.get("demo-lead", "").splitlines() or [""])[-1]
    check("4 a long answer: the held line is cut to the store's line limit, his words cut and the item's link kept", len(last.split(" · ", 2)[-1]) <= held.LINE_MAX and last.rstrip().endswith("/items/a16") and "…" in last, last)

    # ================================================================ 5. everything `_answer` records, and two answers in one hand-over
    item(10, needs=["demo-builder"], contact="demo-lead")
    out, got, kept = answer("a10", "", "a question about it", "comment")
    check("5 a comment reaches the contact too, as a held line with the comment's own words", out == "comment" and "commented on a10 on the board: a question about it" in kept.get("demo-lead", "") and "demo-lead" not in got and len(got.get("demo-builder", [])) == 1, (got, kept))
    check("5 …the line of the session that acts says the answer belongs in the Answer part of the brief, and the held line beside it does not", telling.ON_BRIEF in "".join(got.get("demo-builder", [])) and telling.ON_ITEM not in "".join(got.get("demo-builder", [])) and telling.ON_BRIEF not in kept.get("demo-lead", ""), (got, kept))
    item(11, state="your-step", step=STEP, needs=["demo-builder"], contact="demo-lead")
    out, got, kept = answer("a11", "", "", "done")
    check("5 a Done on his step reaches the contact as a held line saying he did his step", out == "done" and "did his step on a11" in kept.get("demo-lead", "") and "demo-lead" not in got and len(got.get("demo-builder", [])) == 1, (out, got, kept))
    check("5 …and the contact is not told it is the item's now", "It's yours now" not in kept.get("demo-lead", ""), kept)
    item(17, needs=["demo-builder"], contact="demo-lead"); item(18, needs=["demo-builder"], contact="demo-lead")
    answer_svc._answer("a17", "", "first thing", "comment"); answer_svc._answer("a18", "", "second thing", "comment"); drain()
    txt = held.take(U["demo-lead"])
    check("5 two answers wait together: one hand-over, oldest first, one line each (the store's own form)", txt.startswith("[stackshot] 2 notices held for you") and txt.index("first thing") < txt.index("second thing") and txt.count("\n- ") == 2, txt)

    # ================================================================ 6. an update by a session whose picture is older than his answer
    def upd(gid, who, **kw):
        return update_svc.update_item(gid, sender=who, **kw)
    item(12, needs=["decision", "demo-builder"], ask="Decide: whether to ship · Recommend: ship · Stakes: a day · By: no date", options=OPTS, contact="demo-lead")
    answer("a12", "Ship", "go now", "answer")
    ts12 = rd(12)["metadata"]["answers"][-1]["ts"]
    out = upd("a12", "demo-peer", priority="p3")
    LINE = re.compile(r"\(note: Oliver answered a12 on the board at \w{3} \w{3} \d+\w\w(?: \d{4})? \d\d:\d\d [^:]*: Ship — go now\. You have not written to the item since")
    check("6 a session that has not written since his answer: the reply carries one line naming the answer, its time and his words", len(LINE.findall(out)) == 1 and out.count("\n(note: Oliver answered") == 1, out)
    check("6 …and the update applied", rd(12)["metadata"].get("priority") == "p3" and rd(12)["written_by"] == "demo-peer" and rd(12)["written_at"] > ts12, rd(12))
    out = upd("a12", "demo-peer", priority="p2")
    check("6 a session that wrote after his answer: no line", "Oliver answered" not in out and rd(12)["metadata"].get("priority") == "p2", out)
    item(13, needs=["demo-builder"])
    out = upd("a13", "demo-lead", priority="p3")
    check("6 an item he never answered: no line", "Oliver answered" not in out and "Oliver commented" not in out and rd(13)["metadata"].get("priority") == "p3", out)
    item(14, needs=["demo-builder"], contact="demo-lead")
    answer("a14", "", "keep it small", "comment")
    out = upd("a14", "demo-peer", priority="p3")
    check("6 a comment of his counts too, worded as a comment", "Oliver commented on a14 on the board at" in out and "keep it small" in out, out)
    out = upd("a14", "", priority="p2")
    check("6 a write with no session behind it (no sender): no line, and it applies", "Oliver commented" not in out and rd(14)["metadata"].get("priority") == "p2", out)
    out = upd("a14", "a script on demo-box", priority="p3")
    check("6 a script's write: no line", "Oliver commented" not in out, out)

    item(23, needs=["demo-builder"], contact="demo-lead", next="")
    answer("a23", "", "hold the release", "comment")
    out = update_svc.complete_item("a23", outcome="dropped", reason="No longer needed", outcome_text="- gone", sender="demo-peer")
    check("6 a close by a session that has not written since his answer carries the line too, and the item closes", "Oliver commented on a23 on the board at" in out and rd(23)["status"] == "completed", out)

    # ================================================================ 7. a session the answer was pushed to holds it already
    item(20, needs=["decision", "demo-builder"], ask=ASK, options=OPTS, contact="demo-lead")
    answer("a20", "Ship", "go now", "answer")
    out = upd("a20", "demo-builder", priority="p3")
    check("7 the session the answer was pushed to (in the pending answer's told list) gets no line on its first write, and the write applies", "Oliver answered" not in out and rd(20)["metadata"].get("priority") == "p3", out)
    item(21, needs=["decision", "demo-builder"], ask=ASK, options=OPTS, contact="demo-lead")
    answer("a21", "Ship", "go now", "answer")
    out = upd("a21", "demo-peer", priority="p3")
    check("7 a session that was not told and has not written since gets the line", "Oliver answered a21 on the board" in out and rd(21)["metadata"].get("priority") == "p3", out)

    item(24, needs=["decision", "demo-builder", "demo-peer"], ask=ASK, options=OPTS, contact="demo-main")
    answer("a24", "Ship", "go now", "answer")
    out_b = upd("a24", "demo-builder", priority="p3")
    out_p = upd("a24", "demo-peer", priority="p3")
    check("7 two sessions were handed the answer and write in turn: the first write settles the pending answer, and the second still gets no line", "Oliver answered" not in out_b and "Oliver answered" not in out_p and rd(24)["metadata"].get("priority") == "p3", (out_b, out_p))
    check("7 the sessions handed the answer are kept on the answer's own record", set(rd(24)["metadata"]["answers"][-1].get("told", [])) == {U["demo-builder"], U["demo-peer"], U["demo-main"]}, rd(24)["metadata"]["answers"][-1])
    item(25, needs=["decision", "demo-builder"], ask=ASK, options=OPTS, contact="demo-main")
    answer("a25", "Ship", "go now", "answer")
    _st = answer_svc._answers()._answers_load(); _st.pop("a25", None); answer_svc._answers()._answers_save(_st)      # the escalation pass drops the pending answer after 30 minutes
    out = upd("a25", "demo-builder", priority="p3")
    check("7 after the pending answer is gone (escalated), a session that was handed the answer still gets no line on its first write", "Oliver answered" not in out and rd(25)["metadata"].get("priority") == "p3", out)
    item(26, needs=["demo-builder"], contact="demo-lead")
    answer("a26", "", "keep it small", "comment")
    out = upd("a26", "demo-builder", priority="p3")
    check("7 a comment has no pending answer: the session it was pushed to still gets no line on its first write", "Oliver commented" not in out and rd(26)["metadata"].get("priority") == "p3", out)
    out = upd("a26", "demo-peer", priority="p3")
    check("7 …and one it was not pushed to does", "Oliver commented on a26 on the board" in out, out)
    item(28, needs=["decision", "demo-builder"], ask=ASK, options=OPTS, contact="demo-lead")
    answer("a28", "Ship", "go now", "answer")
    out = upd("a28", "demo-lead", priority="p3")
    check("7 a contact that was handed the answer as a held line gets no line on its first write either", "Oliver answered" not in out, out)

    item(60, needs=["demo-builder"], contact="demo-lead")
    ghev._github_comment("a60", {"id": 99, "ts": time.time(), "text": "from github"}); drain()
    check("7 his comment on the item's GitHub issue records the sessions it was pushed to, on its own record", U["demo-builder"] in (rd(60)["metadata"]["answers"][-1].get("told") or []) and rd(60)["metadata"]["answers"][-1].get("via") == "github", rd(60)["metadata"].get("answers"))
    out = upd("a60", "demo-builder", priority="p3")
    check("7 …and the session told of it gets no line on its first write", "commented on" not in out and rd(60)["metadata"].get("priority") == "p3", out)
    out = upd("a60", "demo-peer", priority="p2")
    check("7 …one that was not told gets the line, and it names GitHub as the place, not the board", "Oliver commented on a60 on GitHub at" in out and "commented on a60 on the board" not in out, out)
    item(62, needs=["demo-builder"], contact="demo-lead", answers=[{"ts": now0 - 3000, "kind": "comment", "text": "older", "told": [U["demo-peer"]]}, {"ts": now0 - 1000, "kind": "comment", "text": "newer", "told": [U["demo-builder"]]}])
    out = upd("a62", "demo-builder", priority="p3")
    check("7 two answers with different told lists: the newest record's list decides (the session told of the newest answer gets no line)", "Oliver commented" not in out and rd(62)["metadata"].get("priority") == "p3", out)
    out = upd("a62", "demo-peer", priority="p3")
    check("7 …and a session told of the older answer only gets the line, naming the newest", "Oliver commented on a62 on the board at" in out and "newer" in out, out)

    # ================================================================ 8. a front agent is never sent the plain push
    item(30, needs=["decision", "demo-builder"], ask=ASK, options=OPTS, contact="demo-lead")
    _real_can = held.can_fetch
    def _raises(target, now=None): raise RuntimeError("the held store is unreadable")
    held.can_fetch = _raises                       # a failure inside the front gate: it hands the notice back ("", "")
    out, got, kept = answer("a30", "Ship", "go", "answer")
    held.can_fetch = _real_can
    check("8 the gate fails for the contact: no push to it (no turn), no held line; the session in the needs is told as before", "demo-lead" not in got and "demo-lead" not in kept and len(got.get("demo-builder", [])) == 1, (got, kept))
    check("8 …the contact's History line says it was not told, and the routing log has its line", "demo-lead" in json.dumps(rd(30)["metadata"].get("front_quiet")) and ("a30", U["demo-lead"]) in LOGGED, (rd(30)["metadata"].get("front_quiet"), LOGGED))
    _proj30 = telling._hold_project(U["demo-lead"], "a30")
    _line30 = [x for x in routing.read(_proj30) if x.get("label") == "message a30"] if _proj30 else []
    check("8 …and that line says archived, with no next_turn mark and an archived reason: the answer the gate could not file waits for no one's next turn", len(_line30) == 1 and _line30[0]["ruling"] == "archived"
          and str(_line30[0].get("reason", "")).startswith("archived: front agent, the front gate could not file it") and not [d for d in routing._file(_proj30).read_text(encoding="utf-8").splitlines() if '"next_turn"' in d and _line30[0]["id"] in d], (_proj30, _line30))
    out = upd("a30", "demo-lead", priority="p3")
    check("8 …and a contact the gate could not file is not recorded as told: it gets the line on its first write", "Oliver answered a30 on the board at" in out, out)
    item(31, needs=["decision", "demo-builder"], ask=ASK, options=OPTS, contact="demo-lead")
    _real_sender, _real_role = telling.front_sender, telling.front_role
    telling.front_sender = lambda who: False       # the open read the gate takes when the roles cannot be read: no front agent
    telling.front_role = lambda who: None          # and the strict read that says so
    out, got, kept = answer("a31", "Ship", "go", "answer")
    telling.front_sender, telling.front_role = _real_sender, _real_role
    check("8 the roles cannot be read (the contact read falls back to the project's -main agent): that session is taken for a front agent, never pushed to; nobody is told, the History line stays", set(got) == {"demo-builder"} and not kept and "demo-main" in json.dumps(rd(31)["metadata"].get("front_quiet")), (got, kept, rd(31)["metadata"].get("front_quiet")))
    _real_roles = telling._anc.session_roles
    def _roles_fail(*a, **k): raise RuntimeError("the page list is unreadable")
    telling._anc.session_roles = _roles_fail
    check("8 the strict role read says None when the roles fail, where the open one says False", telling.front_role("demo-lead") is None and telling.front_sender("demo-lead") is False)
    telling._anc.session_roles = _real_roles
    check("8 …and a real read says True for a front agent, False for a background one", telling.front_role("demo-lead") is True and telling.front_role("demo-builder") is False)

    # ================================================================ 9. the line leans toward silence when the history cannot be read in full
    def revise(gid, n, first_writer, rest_writer, base):
        """n revisions of the item committed to the store: the first written by `first_writer`, the others by `rest_writer`, each stamped after the answer."""
        for i in range(n):
            v = rd(gid[1:]); w = first_writer if i == 0 else rest_writer
            v.update(written_by=w, written_by_id=U[w], written_at=base + 1 + i * 0.001, description=DESC + f"\n- revision {i}")
            (T / f"store/a/{gid[1:]}.json").write_text(json.dumps(v)); git("add", "-A"); git("commit", "-q", "-m", f"r{i}")
    item(40, needs=["decision", "demo-builder"], ask=ASK, options=OPTS, contact="demo-main")
    answer("a40", "Ship", "go now", "answer")
    t40 = rd(40)["metadata"]["answers"][-1]["ts"]
    revise("a40", 4, "demo-lead", "demo-peer", t40)
    out = upd("a40", "demo-lead", priority="p3")
    check("9 a session whose write is in the history, a few revisions back: no line (the history is read in full)", "Oliver answered" not in out and rd(40)["metadata"].get("priority") == "p3", out)
    item(41, needs=["decision", "demo-builder"], ask=ASK, options=OPTS, contact="demo-main")
    answer("a41", "Ship", "go now", "answer")
    t41 = rd(41)["metadata"]["answers"][-1]["ts"]
    revise("a41", 62, "demo-lead", "demo-peer", t41)
    out = upd("a41", "demo-lead", priority="p3")
    check("9 more than 60 newer revisions, the sender's own among the oldest: no line (a missing line is better than a wrong one)", "Oliver answered" not in out and rd(41)["metadata"].get("priority") == "p3", out)
    item(42, needs=["decision", "demo-builder"], ask=ASK, options=OPTS, contact="demo-main")
    answer("a42", "Ship", "go now", "answer")
    os.rename(T / "store/.git", T / "store/.git-off")
    out = upd("a42", "demo-lead", priority="p3")
    os.rename(T / "store/.git-off", T / "store/.git")
    check("9 a store outside git has no history to read: no line for a session that never wrote, and the write applies", "Oliver answered" not in out and rd(42)["metadata"].get("priority") == "p3", out)

    # ================================================================ 10. the contact that is also a front agent he is talking to now
    item(50, needs=["decision", "demo-builder"], ask=ASK, options=OPTS, contact="demo-lead")
    stamp("demo-lead", 60)
    out, got, kept = answer("a50", "Ship", "go", "answer")
    check("10 a contact that is also in conversation is told once: one held line, no push", kept.get("demo-lead", "").count("answered a50") == 1 and "demo-lead" not in got and "notices held" not in kept.get("demo-lead", ""), (got, kept))
    unstamp("demo-lead")

    # ================================================================ 11. after his answer the builder moves the item, not the front agent in its needs
    from stackshot.model import model as _model
    from stackshot.service import answer_handover as handover_svc
    def names_of(meta): return [next((n for n, u in U.items() if u == x), x) for x in meta.get("needs") or []]
    def derived(i): return _model.derive({**rd(i), "id": str(i)})
    item(70, mover="Oliver", needs=["decision", "demo-lead"], ask=ASK, options=OPTS)
    out, got, kept = answer("a70", "Ship", "", "answer")
    meta = rd(70)["metadata"]
    check("11 a decision on an item whose needs name a front agent and no then: the builder is the mover and first in needs, then is not stored, the front agent stays named",
          out == "decision" and meta.get("mover") == "demo-builder" and "then" not in meta and names_of(meta) == ["demo-builder", "demo-lead"] and derived(70).mover == "demo-builder" and not derived(70).conflicts, (out, meta, derived(70)))
    check("11 ...the builder is pushed it with 'It's yours now'; the front agent is handed a held line and no push", "It's yours now" in " ".join(got.get("demo-builder", [])) and "demo-lead" not in got and "answered a70" in kept.get("demo-lead", ""), (got, kept))
    check("11 ...the pending answer lists the builder alone (the front agent's line is held, not a hand-over)", json.loads((T / "state/answers.json").read_text())["a70"]["told"] == [U["demo-builder"]], (T / "state/answers.json").read_text())
    check("11 ...the held line starts no turn and carries no mark for him", "[for Oliver]" not in kept.get("demo-lead", ""), kept)
    item(71, project="projects/beta", mover="Oliver", needs=["decision", "demo-side"], ask=ASK, options=OPTS)
    out, got, kept = answer("a71", "Ship", "", "answer")
    meta = rd(71)["metadata"]
    check("11 a project with no builder keeps its front agent: the stored mover goes, the front agent moves the item by the model's default, and it is pushed the line as before",
          out == "decision" and "mover" not in meta and "then" not in meta and names_of(meta) == ["demo-side"] and derived(71).mover == "demo-side" and len(got.get("demo-side", [])) == 1 and "demo-side" not in kept, (out, meta, got, kept))
    _live = handover_svc._then_live
    handover_svc._then_live = lambda then, m: False if then == "demo-builder" else _live(then, m)      # a builder that cannot take the item (retired, unknown)
    try:
        item(72, mover="Oliver", needs=["decision", "demo-lead"], ask=ASK, options=OPTS)
        out, got, kept = answer("a72", "Ship", "", "answer")
    finally:
        handover_svc._then_live = _live
    meta = rd(72)["metadata"]
    check("11 a builder that cannot take the item (_then_live says no): as before, the front agent moves it and is pushed the line",
          out == "decision" and "mover" not in meta and names_of(meta) == ["demo-lead"] and derived(72).mover == "demo-lead" and len(got.get("demo-lead", [])) == 1 and "demo-builder" not in got, (out, meta, got, kept))
    item(73, mover="Oliver", state="your-step", step=STEP, needs=["demo-lead"])
    out, got, kept = answer("a73", "", "", "done")
    meta = rd(73)["metadata"]
    check("11 a Done on his step whose needs name a front agent: the builder takes the item (mover, first in needs), the front agent stays named",
          out == "done" and meta.get("mover") == "demo-builder" and names_of(meta) == ["demo-builder", "demo-lead"] and "then" not in meta and derived(73).mover == "demo-builder" and not derived(73).conflicts, (out, meta, derived(73)))
    check("11 ...the builder is told it is its now; the front agent has a held line and no push", "demo-lead" not in got and "did his step on a73" in kept.get("demo-lead", "") and "It's yours now" in " ".join(got.get("demo-builder", [])), (got, kept))
    item(74, project="projects/beta", mover="Oliver", state="your-step", step=STEP, needs=["demo-side"])
    out, got, kept = answer("a74", "", "", "done")
    meta = rd(74)["metadata"]
    check("11 a Done on a project with no builder: the front agent takes the item, as before (no builder is named, and its own-move notice is the front gate's, not a held line of this change)", out == "done" and meta.get("mover") == "demo-side" and "demo-builder" not in names_of(meta) and "demo-builder" not in got, (out, meta, got, kept))
    item(75, mover="Oliver", needs=["decision", "demo-lead"], then="demo-lead", ask=ASK, options=OPTS)
    out, got, kept = answer("a75", "Ship", "", "answer")
    meta = rd(75)["metadata"]
    check("11 a then the writer stored is left as written, even when it is the front agent: it moves the item and is pushed the line",
          out == "decision" and meta.get("mover") == "demo-lead" and "demo-builder" not in got and len(got.get("demo-lead", [])) == 1, (out, meta, got, kept))
    item(79, mover="Oliver", state="your-step", step=STEP, then="demo-lead", needs=["demo-lead"])
    out, got, kept = answer("a79", "", "", "done")
    meta = rd(79)["metadata"]
    check("11 a Done on an item that stores a front agent as its then leaves it as written: the front agent takes the item and is told, the builder is not named", out == "done" and meta.get("mover") == "demo-lead" and "demo-builder" not in names_of(meta) and "demo-builder" not in got, (out, meta, got, kept))
    item(76, mover="Oliver", then="demo-builder", needs=["decision", "demo-lead"], ask=ASK, options=OPTS)      # the then a write stores now (the builder), the front agent beside it in needs
    out, got, kept = answer("a76", "", "a thought, no decision yet", "comment")
    check("11 a comment (the item stays his): the builder is its then, so the front agent in needs is handed a held line, no push", out == "comment" and "demo-lead" not in got and "commented on a76" in kept.get("demo-lead", "") and len(got.get("demo-builder", [])) == 1, (out, got, kept))
    item(77, project="projects/beta", mover="Oliver", needs=["decision", "demo-side"], ask=ASK, options=OPTS)
    out, got, kept = answer("a77", "", "a thought, no decision yet", "comment")
    check("11 a comment on a project with no builder: the front agent in needs is pushed it, as before", out == "comment" and len(got.get("demo-side", [])) == 1 and "demo-side" not in kept, (out, got, kept))
    item(78, project="projects/beta", mover="Oliver", then="demo-solo", needs=["decision", "demo-side"], ask=ASK, options=OPTS)      # another session holds the item (its then), and the front agent is only named in needs
    out, got, kept = answer("a78", "", "a thought, no decision yet", "comment")
    check("11 …also when another session holds the item: with no builder a front agent in needs is not demoted to a held line, as before", out == "comment" and len(got.get("demo-side", [])) == 1 and "demo-side" not in kept, (out, got, kept))

    # ================================================================ 12. a front agent that holds the item's open step is the one to act on his answer
    # the item's first open named step is the front agent's own ("demo-lead: carry out ..."), its builder is live: the answer stays with the front agent and is pushed to it as the holder, marked for him (a turn); the builder takes
    # the item only when the open step is not the front agent's
    STEP_F = "carry out whichever way he picks"
    def holder_pushed(who, got, kept):
        return len(got.get(who, [])) == 1 and got[who][0].startswith("[for Oliver] ") and who not in kept
    item(80, mover="demo-lead", needs=["decision", "demo-lead"], ask=ASK, options=OPTS, next=f"demo-lead: {STEP_F}")
    out, got, kept = answer("a80", "Ship", "", "answer")
    meta = rd(80)["metadata"]
    check("12 a pick on an item the front agent moves, with its own open step: the front agent stays the mover and first in needs, the builder is not named",
          out == "decision" and meta.get("mover") == "demo-lead" and names_of(meta) == ["demo-lead"] and "then" not in meta and derived(80).mover == "demo-lead" and not derived(80).conflicts, (out, meta, derived(80)))
    check("12 ...the answer is pushed to the front agent as the holder, marked for him, and is held for nobody; the builder is told nothing", holder_pushed("demo-lead", got, kept) and "demo-builder" not in got and "demo-builder" not in kept, (got, kept))
    check("12 ...the pending answer lists the front agent, so its write settles it", json.loads((T / "state/answers.json").read_text())["a80"]["told"] == [U["demo-lead"]], (T / "state/answers.json").read_text())
    item(81, mover="Oliver", needs=["decision", "demo-lead"], ask=ASK, options=OPTS, next=f"demo-lead: {STEP_F}")      # the mover stored as the owner's, as an ask on it leaves it
    out, got, kept = answer("a81", "Ship", "", "answer")
    meta = rd(81)["metadata"]
    check("12 the same with the owner as the stored mover: the front agent moves the item by the default and is pushed the line, the builder is not named",
          out == "decision" and "demo-builder" not in names_of(meta) and derived(81).mover == "demo-lead" and not derived(81).conflicts and holder_pushed("demo-lead", got, kept) and "demo-builder" not in got, (out, meta, got, kept))
    item(82, mover="demo-lead", needs=["decision", "demo-lead"], ask=ASK, options=OPTS, next="demo-builder: build whatever he picks")
    out, got, kept = answer("a82", "Ship", "", "answer")
    meta = rd(82)["metadata"]
    check("12 the open step names the builder: as before, the builder takes the item and the front agent is handed a held line, no push",
          out == "decision" and meta.get("mover") == "demo-builder" and names_of(meta) == ["demo-builder", "demo-lead"] and "demo-lead" not in got and "answered a82" in kept.get("demo-lead", ""), (out, meta, got, kept))
    item(83, mover="demo-lead", needs=["decision", "demo-lead"], ask=ASK, options=OPTS, next=f"demo-builder: build whatever he picks\ndemo-lead: {STEP_F}")
    out, got, kept = answer("a83", "Ship", "", "answer")
    meta = rd(83)["metadata"]
    check("12 the first open named step is the builder's, the front agent's comes after it: the builder takes the item as before",
          out == "decision" and meta.get("mover") == "demo-builder" and "demo-lead" not in got and "answered a83" in kept.get("demo-lead", ""), (out, meta, got, kept))
    item(84, mover="Oliver", state="your-step", step=STEP, needs=["demo-lead"], next=f"Oliver: {STEP}\ndemo-lead: {STEP_F}")
    out, got, kept = answer("a84", "", "", "done")
    meta = rd(84)["metadata"]
    check("12 a bare Done (no note) on his step, the front agent's own step next after it: his own line is passed over, the front agent takes the item (mover, first in needs) and is told through the exempt marked push (a turn, not a progress notice); the builder is not named or told",
          out == "done" and meta.get("mover") == "demo-lead" and names_of(meta) == ["demo-lead"] and "demo-builder" not in got and "demo-builder" not in kept and derived(84).mover == "demo-lead" and not derived(84).conflicts and holder_pushed("demo-lead", got, kept), (out, meta, got, kept))
    item(85, mover="Oliver", state="your-step", step=STEP, needs=["demo-lead"], next=f"Oliver: {STEP}\ndemo-builder: build it after")
    out, got, kept = answer("a85", "", "", "done")
    meta = rd(85)["metadata"]
    check("12 a Done on his step, the next open step the builder's: the builder takes the item as before, the front agent has a held line",
          out == "done" and meta.get("mover") == "demo-builder" and names_of(meta) == ["demo-builder", "demo-lead"] and "demo-lead" not in got and "did his step on a85" in kept.get("demo-lead", ""), (out, meta, got, kept))
    item(86, project="projects/beta", mover="Oliver", state="your-step", step=STEP, needs=["demo-side"], next=f"Oliver: {STEP}")
    out, got, kept = answer("a86", "", "", "done")
    meta = rd(86)["metadata"]
    check("12 a bare Done where no named step follows his own and the project has no builder: the front agent takes the item as before, and the line stays a progress notice (no push, no builder)",
          out == "done" and meta.get("mover") == "demo-side" and "demo-side" not in got and "demo-builder" not in got, (out, meta, got, kept))
    item(87, mover="Oliver", state="your-step", step=STEP, needs=["demo-lead"], next=f"Oliver: {STEP}")
    out, got, kept = answer("a87", "", "", "done")
    meta = rd(87)["metadata"]
    check("12 a bare Done where no named step follows his own and the project has a builder: the builder takes the item as before, told it is its now; the front agent has a held line, no push",
          out == "done" and meta.get("mover") == "demo-builder" and names_of(meta) == ["demo-builder", "demo-lead"] and "demo-lead" not in got and "did his step on a87" in kept.get("demo-lead", "") and "It's yours now" in " ".join(got.get("demo-builder", [])), (out, meta, got, kept))
    # the unit: the predicate the swap reads
    check("12 _builder_for_front: \"\" when the front agent holds the first open named step (past his own lines), the builder otherwise",
          handover_svc._builder_for_front("demo-lead", {"project": "projects/alpha", "next": f"demo-lead: {STEP_F}"}) == ""
          and handover_svc._builder_for_front("demo-lead", {"project": "projects/alpha", "next": "demo-builder: build it"}) == "demo-builder"
          and handover_svc._builder_for_front("demo-lead", {"project": "projects/alpha", "next": f"Oliver: {STEP}\ndemo-lead: {STEP_F}"}) == ""
          and handover_svc._builder_for_front("demo-lead", {"project": "projects/alpha"}) == "demo-builder")
    check("12 own_step with past_his skips the owner's line that comes first, and without it that line is the first step; a builder's line first still decides against the front agent",
          telling.own_step({"next": f"Oliver: {STEP}\ndemo-lead: {STEP_F}"}, "demo-lead", past_his=True)
          and not telling.own_step({"next": f"Oliver: {STEP}\ndemo-lead: {STEP_F}"}, "demo-lead")
          and not telling.own_step({"next": f"Oliver: {STEP}\ndemo-builder: build it\ndemo-lead: {STEP_F}"}, "demo-lead", past_his=True)
          and telling.own_step({"next": f"demo-lead: {STEP_F}"}, "DEMO-LEAD", past_his=True))

    # ================================================================ 13. the raise a front agent files itself, through the update tool, and his answer to it
    # the front agent raises the item on the owner with the update tool (nothing is written to the store by hand, so the write-time defaults, the stored `then`, are the real ones), its own named step first; then his answer
    # (a shape that names the front agent in needs beside his decision is refused by the one-mover guard, so a front agent in needs reaches him only with a step of his: the Done cases)
    from stackshot.web.tools import update as _wt_update
    STORED = {}
    def raised(i, sender="demo-lead", **kw):
        """the update tool as a session calls it → its reply, or the refusal's text; what the write left on the item is kept in STORED"""
        try:
            r = _wt_update.stackshot_update(item_id=f"a{i}", sender=sender, **kw)
        except Exception as e:  # noqa: BLE001  — a refusal is a failed check, not the end of the suite
            r = f"REFUSED: {e}"
        drain(); STORED[i] = dict(rd(i)["metadata"])      # the raise's own notice to the item's mover is sent and read before his answer starts
        return r
    def pick(i, nxt, needs=("decision",)):
        item(i, mover="demo-lead", next=nxt)
        r = raised(i, mover="Oliver", needs=list(needs), ask=ASK, options=OPTS)
        return (r, *answer(f"a{i}", "Ship", "", "answer"))
    def done(i, nxt, needs=("demo-lead",)):
        item(i, mover="demo-lead", next=nxt)
        r = raised(i, mover="Oliver", step=STEP, needs=list(needs) or "")
        return (r, *answer(f"a{i}", "", "", "done"))
    # (a) needs is the decision alone, no `then`: the pick keeps the front agent that holds the first open named step as the mover and first in needs
    r, out, got, kept = pick(90, f"demo-lead: {STEP_F}")
    meta = rd(90)["metadata"]
    check("13 a front agent's own raise (needs = the decision alone, its own step first): accepted, no `then` stored, he is the mover, no session in needs",
          not r.startswith("REFUSED") and "then" not in STORED[90] and STORED[90].get("needs") == ["decision"] and STORED[90].get("mover") == "Oliver", (r, STORED[90]))
    check("13 ...his pick: the front agent that holds its own first open named step is the mover and first in needs, the builder is not named",
          out == "decision" and meta.get("mover") == "demo-lead" and names_of(meta) == ["demo-lead"] and "then" not in meta and derived(90).mover == "demo-lead" and not derived(90).conflicts, (out, meta, r))
    check("13 ...it is pushed the answer as the holder, marked for him (a turn), and the builder is told nothing", holder_pushed("demo-lead", got, kept) and "demo-builder" not in got and "demo-builder" not in kept, (got, kept))
    check("13 ...the pending answer lists the front agent, so its write settles it", json.loads((T / "state/answers.json").read_text())["a90"]["told"] == [U["demo-lead"]], (T / "state/answers.json").read_text())
    r, out, got, kept = pick(91, f"demo-lead: {STEP_F}\ndemo-builder: build what he picks")
    meta = rd(91)["metadata"]
    check("13 a builder line after the front agent's step in next: the write does not store the builder as `then`, and the pick reaches the front agent as the holder",
          "then" not in STORED[91] and out == "decision" and meta.get("mover") == "demo-lead" and holder_pushed("demo-lead", got, kept) and "demo-builder" not in got, (r, STORED[91], out, meta, got, kept))
    # (c) the first open named step is the builder's, or there is none: the builder, as before
    r, out, got, kept = pick(92, f"demo-builder: build what he picks\ndemo-lead: {STEP_F}")
    meta = rd(92)["metadata"]
    check("13 the first open named step is the builder's (the front agent's after it): the write stores the builder as `then` as before, the pick hands the item to it, the front agent is pushed nothing",
          STORED[92].get("then") == "demo-builder" and out == "decision" and meta.get("mover") == "demo-builder" and "demo-lead" not in got, (r, STORED[92], out, meta, got, kept))
    r, out, got, kept = pick(93, "demo-builder: build what he picks")
    meta = rd(93)["metadata"]
    check("13 ...a builder's step alone, needs the decision alone: the builder takes the item as before", out == "decision" and meta.get("mover") == "demo-builder" and "demo-lead" not in got, (r, out, meta, got, kept))
    r, out, got, kept = pick(94, "carry out whichever way he picks")
    meta = rd(94)["metadata"]
    check("13 ...no named step at all: the builder takes the item as before (the model's default, nothing stored)", out == "decision" and derived(94).mover == "demo-builder" and "demo-lead" not in got and "demo-lead" not in names_of(meta), (r, out, meta, got, kept))
    # (b) a front agent in needs (a raise on his step): the write must not store the builder as `then`, and his Done reaches the front agent
    r, out, got, kept = done(95, f"demo-lead: {STEP_F}")
    meta = rd(95)["metadata"]
    check("13 a raise on his step that names the front agent in needs, its own step first: accepted, the write stores no `then` (rule: the builder is stored only when the front agent does not hold the first step)",
          not r.startswith("REFUSED") and "then" not in STORED[95] and names_of(STORED[95]) == ["demo-lead"], (r, STORED[95]))
    check("13 ...his bare Done: the front agent takes the item and is told through the exempt marked push; the builder is not named or told",
          out == "done" and meta.get("mover") == "demo-lead" and names_of(meta) == ["demo-lead"] and holder_pushed("demo-lead", got, kept) and "demo-builder" not in got, (out, meta, got, kept))
    r, out, got, kept = done(96, f"demo-builder: build it\ndemo-lead: {STEP_F}")
    meta = rd(96)["metadata"]
    check("13 ...the builder's step first, the front agent's after it: the write stores the builder as `then` as before, and his Done hands the item to the builder, the front agent has a held line, no push",
          STORED[96].get("then") == "demo-builder" and out == "done" and meta.get("mover") == "demo-builder" and "demo-lead" not in got and "did his step on a96" in kept.get("demo-lead", ""), (r, STORED[96], out, meta, got, kept))
    r, out, got, kept = done(97, "carry out whichever way he picks")
    meta = rd(97)["metadata"]
    check("13 ...no named step at all: the write stores the builder as `then` as before, his Done hands the item to the builder", STORED[97].get("then") == "demo-builder" and out == "done" and meta.get("mover") == "demo-builder", (r, STORED[97], out, meta, got, kept))
    # a Done with no session in needs: the front agent whose step is next takes the item
    r, out, got, kept = done(98, f"demo-lead: {STEP_F}", needs=())
    meta = rd(98)["metadata"]
    check("13 a Done with no session in needs, the front agent's own step next after his: it takes the item and is told through the exempt marked push; the builder is not named",
          out == "done" and meta.get("mover") == "demo-lead" and names_of(meta) == ["demo-lead"] and holder_pushed("demo-lead", got, kept) and "demo-builder" not in got, (r, out, meta, got, kept))
    r, out, got, kept = done(99, f"demo-builder: build it\ndemo-lead: {STEP_F}", needs=())
    meta = rd(99)["metadata"]
    check("13 ...the builder's step first: the builder takes the item as before", out == "done" and meta.get("mover") == "demo-builder" and "demo-lead" not in got, (r, out, meta, got, kept))
    r, out, got, kept = done(100, "carry out whichever way he picks", needs=())
    meta = rd(100)["metadata"]
    check("13 ...no named step: the builder takes the item as before", out == "done" and meta.get("mover") == "demo-builder" and "demo-lead" not in got, (r, out, meta, got, kept))
    # the units
    check("13 _front_step_holder: the front agent that holds the first open named step past his lines, only when the project has a live builder",
          handover_svc._front_step_holder({"project": "projects/alpha", "next": f"Oliver: {STEP}\ndemo-lead: {STEP_F}"}) == "demo-lead"
          and handover_svc._front_step_holder({"project": "projects/alpha", "next": f"demo-builder: build it\ndemo-lead: {STEP_F}"}) == ""
          and handover_svc._front_step_holder({"project": "projects/alpha", "next": "do it"}) == ""
          and handover_svc._front_step_holder({"project": "projects/alpha", "next": "demo-keeper: file the page"}) == ""      # a step held by a session that is no front agent
          and handover_svc._front_step_holder({"project": "projects/beta", "next": "demo-side: carry it out"}) == "")
    check("13 telling.step_holder: the name that opens the first open named step, the owner's lines passed over unless asked not to",
          telling.step_holder({"next": f"Oliver: {STEP}\ndemo-lead: {STEP_F}"}) == "demo-lead" and telling.step_holder({"next": f"Oliver: {STEP}\ndemo-lead: {STEP_F}"}, past_his=False) == "Oliver"
          and telling.step_holder({"next": "do it"}) == "")

    # ================================================================ 14. the holder is a live front agent of the item's own project, read in any letter case; the writes that leave it as the holder
    # the pick or Done reaches the front agent that holds the first open named step only when that agent is live and a front agent of THIS project; a retired or offline one, or another project's, leaves what main does (the builder, or the model's default)
    from stackshot.model import model_guards as _mg
    def with_state(who, state, fn):
        """fn() with the session `who` read in the given state (retired, gone, ...), put back after"""
        orig = _mg.Ctx.session_state
        _mg.Ctx.session_state = lambda self, w: state if w in (who, U[who]) else orig(self, w)
        try:
            return fn()
        finally:
            _mg.Ctx.session_state = orig
    def raise_pick(i, nxt):
        item(i, mover="demo-lead", next=nxt)
        return raised(i, mover="Oliver", needs=["decision"], ask=ASK, options=OPTS)
    def builder_took(i, out, kind, got):
        meta = rd(i)["metadata"]
        return out == kind and derived(i).mover == "demo-builder" and meta.get("mover") != "demo-lead" and "demo-lead" not in got and "demo-lead" not in names_of(meta) and not derived(i).conflicts
    r = raise_pick(110, f"demo-lead: {STEP_F}")
    out, got, kept = with_state("demo-lead", "retired", lambda: answer("a110", "Ship", "", "answer"))
    check("14 the front agent that holds the first step is retired: the pick does not make it the mover or push it; the builder takes the item as on main", builder_took(110, out, "decision", got), (r, out, rd(110)["metadata"], got, kept))
    r = raise_pick(111, f"demo-lead: {STEP_F}")
    out, got, kept = with_state("demo-lead", "gone", lambda: answer("a111", "Ship", "", "answer"))
    check("14 ...offline (gone) the same", builder_took(111, out, "decision", got), (r, out, rd(111)["metadata"], got, kept))
    r = raise_pick(112, "demo-side: carry out whichever way he picks")
    out, got, kept = answer("a112", "Ship", "", "answer")
    check("14 the first named step is another project's front agent's: the pick does not make it the mover or push it; the builder takes the item as on main", builder_took(112, out, "decision", {k: v for k, v in got.items() if k != "demo-side"}) and "demo-side" not in got and rd(112)["metadata"].get("mover") != "demo-side", (r, out, rd(112)["metadata"], got, kept))
    item(113, mover="demo-lead", next=f"demo-lead: {STEP_F}"); raised(113, mover="Oliver", step=STEP, needs="")
    out, got, kept = with_state("demo-lead", "retired", lambda: answer("a113", "", "", "done"))
    check("14 a Done with no session in needs, the front agent whose step is next is retired: the builder takes the item as on main", out == "done" and rd(113)["metadata"].get("mover") == "demo-builder" and "demo-lead" not in got, (out, rd(113)["metadata"], got, kept))
    item(114, mover="demo-lead", next="demo-side: carry out the result"); raised(114, mover="Oliver", step=STEP, needs="")
    out, got, kept = answer("a114", "", "", "done")
    check("14 ...the step is another project's front agent's: the builder takes the item as on main, nothing is pushed to that agent", out == "done" and rd(114)["metadata"].get("mover") == "demo-builder" and "demo-side" not in got, (out, rd(114)["metadata"], got, kept))
    # the case of the step line: read as own_step reads it
    r = raise_pick(115, f"DEMO-LEAD: {STEP_F}")
    out, got, kept = answer("a115", "Ship", "", "answer")
    meta = rd(115)["metadata"]
    check("14 a step line in another letter case (DEMO-LEAD) with needs the decision alone: the front agent takes the item (mover, first in needs, as the roles list it) and is pushed as the holder; the builder is not named",
          out == "decision" and meta.get("mover") == "demo-lead" and names_of(meta) == ["demo-lead"] and holder_pushed("demo-lead", got, kept) and "demo-builder" not in got, (r, out, meta, got, kept))
    item(116, mover="demo-lead", next=f"DEMO-LEAD: {STEP_F}"); raised(116, mover="Oliver", step=STEP, needs="")
    out, got, kept = answer("a116", "", "", "done")
    meta = rd(116)["metadata"]
    check("14 ...a Done with no session in needs, the same: the front agent takes the item (mover, first in needs, under its listed name) and the builder is not named; the bare line to it rides as a progress notice, as own_step reads an id against a step line in another case", out == "done" and meta.get("mover") == "demo-lead" and names_of(meta) == ["demo-lead"] and "demo-builder" not in got and "demo-builder" not in kept, (out, meta.get("mover"), meta.get("then"), names_of(meta), got, kept))
    check("14 telling.front_name: a front agent in any letter case and by id as the roles list it; its project decides when one is asked; no other session, the owner or an empty name",
          telling.front_name("DEMO-LEAD") == "demo-lead" and telling.front_name(U["demo-lead"]) == "demo-lead" and telling.front_name("demo-lead", "projects/alpha") == "demo-lead"
          and telling.front_name("demo-lead", "projects/beta") == "" and telling.front_name("demo-side", "projects/alpha") == "" and telling.front_name("demo-side") == "demo-side"
          and telling.front_name("demo-builder") == "" and telling.front_name("Oliver") == "" and telling.front_name("") == "")
    # the writes that leave the front agent as the holder (each through the update tool, then his answer)
    r, out, got, kept = done(117, f"Oliver: {STEP}\ndemo-lead: {STEP_F}")
    meta = rd(117)["metadata"]
    check("14 a raise on his step with the front agent in needs, the owner's own line first and the front agent's step next: no `then` is stored, and his Done hands the item to the front agent",
          not r.startswith("REFUSED") and "then" not in STORED[117] and out == "done" and meta.get("mover") == "demo-lead" and holder_pushed("demo-lead", got, kept), (r, STORED[117], out, meta, got, kept))
    r, out, got, kept = pick(118, f"Oliver: {STEP}\ndemo-lead: {STEP_F}\ndemo-builder: build what he picks")
    meta = rd(118)["metadata"]
    check("14 a raise whose next has the owner's line, then the front agent's, then the builder's: the builder is not stored as `then` (the front agent holds the first step past his line), and his pick reaches the front agent",
          not r.startswith("REFUSED") and "then" not in STORED[118] and out == "decision" and meta.get("mover") == "demo-lead" and holder_pushed("demo-lead", got, kept), (r, STORED[118], out, meta, got, kept))
    r = raise_pick(121, f"DEMO-LEAD: {STEP_F}\ndemo-builder: build what he picks")
    check("14 a raise whose first step is the front agent's in another letter case, a builder line after it: the builder is not stored as `then`", not r.startswith("REFUSED") and "then" not in STORED[121], (r, STORED[121]))
    item(119, mover="demo-lead", next=f"demo-lead: {STEP_F}\ndemo-builder: build what he picks")
    r = raised(119, needs=["decision"], ask=ASK, options=OPTS)      # the front agent raises the item on him and names no mover: the write settles it onto him and the stored mover becomes `then`
    check("14 the front agent raises the item with no mover= (its own step, then a builder line): the stored mover, the front agent, becomes `then`, not the builder",
          not r.startswith("REFUSED") and STORED[119].get("then") == "demo-lead" and STORED[119].get("mover") == "Oliver", (r, STORED[119]))
    item(120, mover="Oliver", next=f"demo-lead: {STEP_F}", needs=["decision", "demo-builder"], ask=ASK, options=OPTS)
    out, got, kept = answer("a120", "Ship", "", "answer")
    meta = rd(120)["metadata"]
    check("14 a pick with the builder named in needs beside the decision and the front agent's step first: the builder stays the mover (the front agent is not made the mover over a session in needs)",
          out == "decision" and derived(120).mover == "demo-builder" and meta.get("mover") != "demo-lead" and names_of(meta)[:1] == ["demo-builder"] and "demo-lead" not in got, (out, meta, got, kept))

    if fails:
        print(f"\n{len(fails)} of {len(ran)} checks failed"); sys.exit(1)
    print(f"ok: {len(ran)} checks")



def part_answer_frame():
    """Scenario test for the answer frame, GET /items/<key>/answer-frame (docs/answer-frame.md): one item's answer block for another site of the instance to show in a frame. Fixture data,
the HTTP routes through Starlette's test client, no live store, no network. What the page's script does in a browser (the messages, the sizing, two frames) is tests/answer_frame_check.py.

Covers: an origin is taken only as exactly https://<host>[:<port>] and nothing a header would read as more; the frame comes from the viewer's own setting alone (a leftover [ui] answer_frame_origins in the config is ignored, and is no note); with no setting the address is answered as one no route has, and no response of the board changes; only this route's answers say who may frame them (frame-ancestors, no X-Frame-Options), no-store
and nosniff; a caller with no board session gets the signed_out page, with no word of the item, no token, no redirect, the same for an item that exists and one that does not, without a
read of the store; a signed-in member gets the home page's own question and form with their token and the question's reference; the states open, answered, changed and closed, on a first
load and on a refresh against the question first drawn; everything drawn from an item is escaped and no script text holds item data; the answer goes through POST /items/<key>/answer with
every gate as it was, answered as JSON only to a request that asks for exactly that, recorded under the signed-in member; a GET writes nothing.

    tests/run-suite answer_routes        → exit 0 / 1"""
    import hashlib, html.parser, json, logging, os, pathlib, re, subprocess, sys, time

    SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
    import _scratch, _instance, _stored_roles
    sys.path.insert(0, STACK)
    tmp = _scratch.mkdtemp(prefix="frametest-"); T = pathlib.Path(tmp)
    BOARD = "https://board.example.org"
    PARENT = "https://chat.example.com"
    PARENT2 = "https://two.example.com:8443"
    EMAIL, EMAIL2 = "oliver@example.org", "pat@example.org"


    def write_toml():
        toml = _instance.apply(_instance.base_toml())
        toml = _instance.set_person(toml)
        for pat, rep in ((r'(?m)^prefixes = .*$', 'prefixes = ["[work] ", "[home] "]'), (r'(?m)^board_url = "[^"]*"', f'board_url = "{BOARD}"'),
                         (r'(?m)^base_url = "[^"]*"', f'base_url = "{BOARD}"'),
                         (r'(?m)^ui_open = true', 'ui_open = false')):
            toml, n = re.subn(pat, rep, toml); assert n == 1, pat
        toml = _instance.drop_members(toml) + f'\n[[members]]\nname = "Oliver"\nemails = ["{EMAIL}"]\n\n[[members]]\nname = "Pat <b>"\nemails = ["{EMAIL2}"]\n'
        return _env.write(tmp, toml)


    TOML = write_toml()
    for d in ("store/a", "store/g", "fleet/a", "state", "brain/projects", "secrets", "locale"): (T / d).mkdir(parents=True)
    OWNER = "00000000-0000-4000-8000-000000000001"
    now = time.time()
    (T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "testbox", "claude": "1.0.0"}))
    (T / "fleet/a/sessions.json").write_text(json.dumps({OWNER: {"name": "home-here", "machine": "a", "seen": now}}))
    (T / "store/projects.json").write_text(json.dumps({"pages": {"projects/alpha": {"title": "Alpha", "name": "Alpha", "org": "home", "tags": [], "type": "project",
                                                                                    "session": "home-here", "agents": {}, "back_agents": {}, "status": "active", "board": [], "board_open": 0}}}))
    _stored_roles.backfill((T / "store/projects.json").parent)
    DESC = "Background words that the frame never draws."
    SUBJECT = "[home] titleword of item"
    ASK = "Decide: whether to ship zebraword · Recommend: yes · Stakes: stakesword either way · By: no date"
    ASK2 = "Decide: whether to ship the rewritten giraffeword · Recommend: yes · Stakes: stakesword either way · By: no date"
    OPTS = [{"label": "Wait", "line": "Wait for the next release", "recommended": False}, {"label": "Ship", "line": "Ship it now as it is", "recommended": True},
            {"label": "Drop", "line": "Drop the feature", "recommended": False}]


    def item(L, i, status="open", **meta):
        (T / f"store/{L}/{i}.json").write_text(json.dumps({"id": str(i), "subject": f"{SUBJECT} {L}{i}", "description": DESC, "status": status,
                                                           "updated": now - 3600, "state_updated": now - 3600, "confirmed": now - 3600,
                                                           "metadata": {"owner": OWNER, "project": "projects/alpha", "next": "nextword step", **meta}}))


    def ask_(i, **more): item("a", i, needs=["decision"], ask=ASK, options=OPTS, **more)


    ask_(1, draft="draftword to send as it is", draft_label="Reply")
    item("a", 2, needs=["decision"], ask=ASK)                                   # no stored options: Yes and No
    item("a", 3)                                                                # on an agent
    item("a", 4, status="completed", outcome="done", reason="it worked")        # closed, never asked
    for i in range(5, 11): ask_(i)
    item("a", 9, state="your-step", step="run the one line `true`")             # a step of his: nothing to pick
    ask_(10, until="2099-01-01")     # a decision item on hold: not on his move
    EVIL = '"><img src=x onerror=alert(1)></script><script>alert(2)</script>'
    item("a", 11, needs=["decision"], ask=f"Decide: whether {EVIL} [go](javascript:alert(3)) · Recommend: yes · Stakes: none · By: no date",
         options=[{"label": 'A"><i>x</i>', "line": f"line {EVIL}", "recommended": True}, {"label": "B", "line": "x", "recommended": False}], draft=f"draft {EVIL}")
    OLD = {"ts": now - 7200, "kind": "decision", "choice": "Ship", "via": "board", "ask": ASK}
    item("a", 12, answers=[{**OLD, "via": "mail"}, {"ts": now - 60, "kind": "comment", "text": "commentword", "via": "board"}, {"ts": now - 50, "kind": "decision", "step": True, "via": "board"}])   # no answer to a question
    ask_(13, answers=[OLD], until="2099-01-01")      # an ask stored after the last answer, not on his move
    item("a", 14, answers=[OLD], ask_left={"at": now - 100, "why": "t"})                       # an ask the server took off his move after the last answer
    item("a", 15, status="completed", outcome="done", reason="r", answers=[{**OLD, "choice": f"B · {EVIL}", "letter": "B", "choice_line": f"cl {EVIL}", "text": f"note {EVIL}\nsecond line", "ask": f"Decide: q {EVIL} · Recommend: yes"}])
    ask_(16, mover="Pat <b>")                                                    # asked of the second member, who answers it through the frame
    ask_(17)
    item("a", 18, status="completed", outcome="done", reason="r", needs=["decision"], ask=ASK, options=OPTS)      # closed with its question still stored
    item("g", 5, needs=["decision"], ask=ASK, options=OPTS)                      # an item addressed by its number
    (T / "store/next-id").write_text("20"); (T / "store/anchors.json").write_text("{}")
    (T / "brain/projects/alpha.md").write_text("---\ntitle: Alpha\n---\n\n# Alpha\n")
    git = lambda *a: subprocess.run(["git", "-C", f"{tmp}/store", "-c", "user.name=t", "-c", "user.email=t@example.invalid", *a], check=True, capture_output=True)
    git("init", "-q"); git("add", "-A"); git("commit", "-q", "-m", "fixture")
    logging.disable(logging.INFO)
    fails = []; ran = []


    def check(name, cond, got=None):
        ran.append(name)
        if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:900]}" if got is not None else ""))


    def rd(L, i): return json.loads((T / f"store/{L}/{i}.json").read_text())
    STORE = T / "store"

    from stackshot.web import server, i18n, uiprefs
    from stackshot.web.tools import anchors as _wt_anchors, route as _wt_route
    from stackshot.github import ghsync as G
    from stackshot.service import answer as answer_svc
    from stackshot.web import publish as _web_publish, page_debts as _web_page_debts, answers as _web_answers
    from stackshot.web.auth import signin as _signin
    from stackshot.web.ui import render as ui_render, answer_frame as ui_frame
    from stackshot.core import config as _cfg, readonly as _ro
    from stackshot.model import ids as _ids
    from starlette.testclient import TestClient
    _env.no_publish()
    _web_page_debts._owing_note = lambda debtor: ""
    _env.notices(lambda *a, **k: None)
    delivered = []
    answer_svc._answer_deliver = lambda *a, **k: delivered.append(a) or []

    # ---- 1. the config key
    GOOD = {"https://chat.example.com": PARENT, "https://CHAT.Example.com": PARENT, "https://chat.example.com:443": PARENT, "https://two.example.com:8443": PARENT2,
            "https://localhost": "https://localhost", "https://127.0.0.1:9000": "https://127.0.0.1:9000", "https://a-b.xn--bcher-kva.example:65535": "https://a-b.xn--bcher-kva.example:65535"}
    check("an https origin is taken, written as a browser writes it", {k: _cfg.frame_origin(k) for k in GOOD} == GOOD, {k: _cfg.frame_origin(k) for k in GOOD})
    BAD = ["http://chat.example.com", "chat.example.com", "//chat.example.com", "wss://chat.example.com", "https://", "https://chat.example.com/", "https://chat.example.com/path",
           "https://chat.example.com?q=1", "https://chat.example.com#f", "https://*.example.com", "https://*", "*", "'self'", "data:", "https://a.example.com https://b.example.com",
           "https://a.example.com;script-src *", "https://a.example.com,https://b.example.com", '"https://a.example.com"', "https://a.example.com'", "https://a.example.com\n", "\nhttps://a.example.com",
           "https://a.example.com\r\nSet-Cookie: x=1", " https://a.example.com", "https://a.example.com ", "https://a.example.com\t", "https://user@a.example.com", "https://user:pw@a.example.com",
           "https://a.example.com:", "https://a.example.com:0", "https://a.example.com:01", "https://a.example.com:65536", "https://a.example.com:80a", "https://-a.example.com", "https://a-.example.com",
           "https://a..example.com", "https://a.example.com.", "https://.example.com", "https://[::1]", "https://" + chr(0xE9) + "x.example.com", "https://" + chr(0x212A) + ".example.com", "https://a_b.example.com",
           "https://" + "a" * 64 + ".example.com", "https://" + ".".join(["abcdefgh"] * 29) + ".com", "https://a.example.com%2f", "https://a.example.com\\", "https://a.example.com\x00", "", None, 1, True, ["https://a.example.com"], {"origin": PARENT}]
    check("nothing else is taken: another scheme, a path, query, wildcard, list, quote, space, newline, user, bad port or host", [v for v in BAD if _cfg.frame_origin(v)] == [], [v for v in BAD if _cfg.frame_origin(v)])
    LEFT = {"ui": {"answer_frame_origins": [PARENT, "http://plain.example.com", 7]}}
    check("the config key is gone: no reader of it, no example line, no note for a leftover one", not hasattr(_cfg, "answer_frame_origins") and not hasattr(_cfg, "answer_frame_notes")
          and "answer_frame_origins" not in _instance.base_toml() and not [n for n in _cfg.notes(LEFT) if "answer_frame" in n] and _cfg.notes(LEFT) == _cfg.notes({"ui": {}}), _cfg.notes(LEFT))

    class Main(html.parser.HTMLParser):
        def __init__(self):
            super().__init__(convert_charrefs=True); self.at = {}; self.scripts = []; self._in = False; self.tags = []; self.root = {}
        def handle_starttag(self, tag, attrs):
            a = dict(attrs); self.tags.append((tag, a))
            if tag == "html": self.root = a
            if tag == "main" and a.get("id") == "aframe": self.at = a
            if tag == "script": self._in = True; self.scripts.append("")
        def handle_endtag(self, tag):
            if tag == "script": self._in = False
        def handle_data(self, data):
            if self._in: self.scripts[-1] += data


    def parsed(text):
        p = Main(); p.feed(text); return p


    def body_of(text):
        """the frame's own content, as markup"""
        return text.split('<div id="afbody">', 1)[1].split('</div><div id="afmsg"', 1)[0]


    OURS = (["SAMEORIGIN"], ["frame-ancestors 'self'"])
    framing = lambda r: (r.headers.get_list("x-frame-options"), r.headers.get_list("content-security-policy"))
    cookie_for = lambda email, ttl=3600: _signin._ui_sign(json.dumps({"email": email, "exp": time.time() + ttl}))
    ME, SECOND = cookie_for(EMAIL), cookie_for(EMAIL2)
    tok = lambda g, email=EMAIL: _web_answers._answer_token(email, g)
    SAME = {"Origin": BOARD}
    JSON = {"Origin": BOARD, "Accept": "application/json"}
    NAV = {"Sec-Fetch-Mode": "navigate"}


    def digest():
        out = {}
        for p in sorted(STORE.rglob("*")):
            if p.is_file() and ".git" not in p.parts: out[str(p.relative_to(STORE))] = hashlib.sha256(p.read_bytes()).hexdigest()
        return out, git("log", "--format=%H").stdout, len(G.pending()), len(delivered)


    with TestClient(server.mcp.http_app(), base_url=BOARD) as c:
        def get(path, cookie=ME, headers=None):
            c.cookies.clear()
            if cookie: c.cookies.set(_signin._UI_COOKIE, cookie)
            return c.get(path, headers=headers or {}, follow_redirects=False)
        def post(path, data, headers=SAME, cookie=ME):
            c.cookies.clear()
            if cookie: c.cookies.set(_signin._UI_COOKIE, cookie)
            return c.post(path, data=data, headers=headers, follow_redirects=False)
        def frame(key, query="", **kw):
            r = get(f"/items/{key}/answer-frame{query}", **kw); return r, parsed(r.text)

        OTHERS = [("/", ME), ("/items/a1", ME), ("/items/a1", None), ("/projects/alpha", ME), ("/answer-tokens?ids=a1", ME), ("/healthz", None), ("/nothing/here", ME), ("/items/a999", ME), ("/items/a1/answer-framz", ME)]
        def others(): return [(p, get(p, cookie=ck).status_code, framing(get(p, cookie=ck))) for p, ck in OTHERS]

        # ---- 2. nobody has set an origin: the page does not exist, whatever the config still holds
        before = others()
        check("with no person's setting every response of the board says only its own origin may frame it", all(f == OURS for _, _, f in before), before)
        restore_mode = _env.sign_in("off")
        for mode in ("off", "oauth"):
            _env.sign_in(mode)
            for who, ck, hd in (("signed in", ME, NAV), ("not signed in, a page load", None, NAV), ("not signed in, a script's request", None, {"Sec-Fetch-Mode": "cors"})):
                for key in ("a1", "a999", "zz!"):
                    a, b = get(f"/items/{key}/answer-frame?lang=en", cookie=ck, headers=hd), get(f"/items/{key}/answer-framz?lang=en", cookie=ck, headers=hd)
                    strip = lambda r: {k: v.replace("answer-framz", "answer-frame") for k, v in r.headers.items() if k not in ("date", "set-cookie")}
                    check(f"no setting, auth {mode}, {who}, {key}: the address is answered as one no route has",
                          (a.status_code, a.content, strip(a)) == (b.status_code, b.content, strip(b)) and framing(a) == OURS and "zebraword" not in a.text,
                          (a.status_code, b.status_code, strip(a), strip(b), a.text[:200]))
            a, b = post("/items/a1/answer-frame", {}), post("/items/a1/answer-framz", {})
            check(f"no setting, auth {mode}: a POST to the address is refused as to any address that only a GET may reach", (a.status_code, a.content, framing(a)) == (b.status_code, b.content, framing(b)) and a.status_code == 405, (a.status_code, b.status_code))
        restore_mode()
        _cfg.CFG.setdefault("ui", {})["answer_frame_origins"] = [PARENT, PARENT2]      # a leftover key of an older config: ignored
        for who, ck in (("signed in", ME), ("not signed in", None)):
            a, b = get("/items/a1/answer-frame", cookie=ck, headers=NAV), get("/items/a1/answer-framz", cookie=ck, headers=NAV)
            check(f"a person with no setting gets the catch-all ({who}) even while the config still carries answer_frame_origins",
                  a.status_code == 404 and (a.status_code, a.content, framing(a)) == (b.status_code, b.content, framing(b)) and framing(a) == OURS and "zebraword" not in a.text and PARENT not in a.headers.get("content-security-policy", ""),
                  (a.status_code, framing(a)))

        # ---- 3. the person's setting: the headers, and nothing else of the board changes
        _cfg.CFG["ui"].pop("answer_frame_origins")
        uiprefs.set_frame_origins(EMAIL, [PARENT, PARENT2])
        uiprefs.set_frame_origins(EMAIL2, [PARENT, PARENT2])      # the second member answers in a frame too, further down
        after = others()
        check("with a setting made every other response of the board keeps its headers and status", after == before, [x for x, y in zip(after, before) if x != y])
        FRAMED = ([], [f"frame-ancestors 'self' {PARENT} {PARENT2}"])
        OKHEAD = lambda r: framing(r) == FRAMED and r.headers.get("cache-control") == "no-store" and r.headers.get("x-content-type-options") == "nosniff" and r.headers.get("content-type") == "text/html; charset=utf-8"
        snap = digest()
        r, p = frame("a1")
        check("the frame page: 200, only the configured origins and the board may frame it, no X-Frame-Options, no-store, nosniff", r.status_code == 200 and OKHEAD(r), (r.status_code, dict(r.headers)))
        for what, res, status in (("an unknown item", get("/items/a999/answer-frame"), 404), ("closed", get("/items/a3/answer-frame"), 200)):
            check(f"the same headers on the frame page when {what}", res.status_code == status and OKHEAD(res), (res.status_code, dict(res.headers)))
        for res in (get("/items/zz!/answer-frame"), get("/items/a1;x/answer-frame", cookie=None), get("/items/0/answer-frame")):
            check("an address that names no item form is a plain 404 nobody else may frame", res.status_code == 404 and framing(res) == OURS and "zebraword" not in res.text, (res.status_code, framing(res)))
        rp = post("/items/a1/answer-frame", {"token": tok("a1"), "choice": "Ship"})
        check("the address takes no POST", rp.status_code == 405 and framing(rp) == OURS and rd("a", 1)["metadata"].get("answers") is None, rp.status_code)

        # ---- 4. what a signed-in member is shown
        B = ui_render.Board(str(STORE))
        q, form = B.home_ask(B.item("a1"), tok("a1"))
        check("open: the question and the form are the home page's own, with this member's token and the question's reference",
              p.at["data-state"] == "open" and form in r.text and q in r.text and f'name="token" value="{tok("a1")}"' in form and f'name="ref" value="{ui_render.question_ref(B.item("a1"))}"' in form
              and p.at["data-ref"] == ui_render.question_ref(B.item("a1")), (p.at, form[:300]))
        q0, form0 = B.home_ask(B.item("a1"))
        check("the home page's form is as before: no token in it", 'name="token" value=""' in form0 and form0 == form.replace(tok("a1"), "") and q0 == q)
        b = body_of(r.text)
        check("open: nothing preselected, Send disabled until a card or a note", b.count('type="radio" name="choice"') == 3 and " checked" not in b and re.search(r'<button type="submit" class="b main sendbtn" name="act" value="answer" aria-label="Send" disabled>', b) is not None, b[:600])
        check("open: the item's draft is there, as on the home page", "draftword" in b and 'class="draft hdraft"' in b, b[:600])
        check("open: no title, background or next line of the item, and no link to the item", all(w not in r.text for w in ("titleword", "Background words", "nextword")) and 'href="/items/a1"' not in b, [w for w in ("titleword", "Background words", "nextword") if w in r.text])
        check("the messages' data: the address's key, the configured origins and nothing else as targets", p.at["data-item"] == "a1" and json.loads(p.at["data-origins"]) == [PARENT, PARENT2] and p.at["data-chan"] == "a1", p.at)
        check("links open in a new tab, the page is not indexed and is sized to the device's width", '<base target="_blank">' in r.text and 'content="noindex,nofollow"' in r.text and 'name="viewport" content="width=device-width,initial-scale=1"' in r.text)
        check("no panel, header or other board chrome", all(x not in r.text for x in ('id="panel"', 'id="layout"', 'id="panel-lang"')) )
        r2, p2 = frame("a2")
        check("an ask with no stored options offers Yes and No", p2.at["data-state"] == "open" and re.findall(r'name="choice" value="([^"]*)"', r2.text) == ["Yes", "No"], re.findall(r'name="choice" value="([^"]*)"', r2.text))
        r5, p5 = frame("5")
        check("an item addressed by its number: the key in the page is the address's, the form posts to that address", p5.at.get("data-item") == "5" and 'action="/items/5/answer"' in r5.text and p5.at["data-chan"] == "g5" and f'value="{tok("g5")}"' in r5.text, p5.at)
        r5g, p5g = frame("g5")
        check("…and by its store id: the key follows the address, the channel is the item's", p5g.at.get("data-item") == "g5" and p5g.at["data-chan"] == "g5" and 'action="/items/5/answer"' in r5g.text, p5g.at)
        for dark in ("dark", "light"):
            check(f"theme={dark} is set on the page", frame("a1", f"?theme={dark}")[1].root.get("data-theme") == dark)
        for q_ in ("", "?theme=", "?theme=blue", '?theme=dark"%20onload="x'):
            check(f"no theme or another value follows the device ({q_!r})", "data-theme" not in frame("a1", q_)[1].root)

        # ---- 5. the language
        LOC = T / "locale"
        (LOC / "ko.json").write_text(json.dumps({"frame.title": "XX-title", "home.send": "XX-send", "frame.signed_out": "XX-signed-out", "js.brief.unsure": "XX-sending", "frame.sent": "XX-sent"}), encoding="utf-8")
        _cfg.CFG["ui"]["locale_dir"] = str(LOC); i18n._WARNED.clear(); i18n._LOADED.clear()
        check("the test locale loaded", i18n.available() == ["en", "ko"], i18n.available())
        rk, pk = frame("a1", "?lang=ko&theme=dark")
        check("lang picks the page's language: its html tag, its words, its script's words and notices", pk.root == {"lang": "ko", "data-theme": "dark"} and "XX-send" in rk.text and "<title>XX-title</title>" in rk.text and "XX-sending" in rk.text and json.loads(pk.at["data-msgs"])["decision"] == ["ok", "XX-sent"], (pk.root, pk.at.get("data-msgs")[:200]))
        uiprefs.set_lang(EMAIL, "en")      # a member with no choice reads the board's default (ko here); this one chose English
        check("an unknown language is the board's", frame("a1", "?lang=xx")[1].root.get("lang") == "en" and frame("a1", '?lang=ko"<x>')[1].root.get("lang") == "en")
        uiprefs.set_lang(EMAIL, "ko")
        check("with none asked, the member's own board language; asked for, the asked one", frame("a1")[1].root.get("lang") == "ko" and frame("a1", "?lang=en")[1].root.get("lang") == "en" and "XX-send" not in frame("a1", "?lang=en")[0].text)
        uiprefs.set_lang(EMAIL, "en")
        _cfg.CFG["ui"].pop("locale_dir"); i18n._WARNED.clear(); i18n._LOADED.clear()
        msgs = json.loads(p.at["data-msgs"])
        check("the notices are the board's own, the home page's wording where it has one", set(msgs) == set(ui_render.Board._SENT_KEYS) | set(ui_render.Board._SENT_SHARED) and msgs["stale"] == ["warn", i18n.EN["sent.stale_home"]] and msgs["comment"] == ["ok", i18n.EN["sent.comment"]], msgs)
        check("…but a recorded answer says only that, and no notice says the item left his queue", msgs["decision"] == ["ok", i18n.EN["frame.sent"]] and not any("queue" in t for _, t in msgs.values()), msgs)

        # ---- 6. no board session (and the key of the config still set: ignored)
        _cfg.CFG["ui"]["answer_frame_origins"] = [PARENT]
        _bad_reads = []
        real_board, real_gid = ui_render.Board, _ids._item_gid
        from stackshot.web.routes import answer_frame as rt_frame
        class NoRead:
            _SENT_KEYS = real_board._SENT_KEYS; _SENT_SHARED = real_board._SENT_SHARED; _css = staticmethod(real_board._css)
            def __init__(self, *a): _bad_reads.append(a); raise AssertionError("a signed-out frame read the store")
        real_route_gid = rt_frame._item_gid
        ui_render.Board = NoRead; rt_frame._item_gid = lambda raw: _bad_reads.append(raw) or ""
        try:
            norm = lambda r, key: re.sub(r'data-drawn="[0-9.]+"', 'data-drawn="T"', r.text).replace(f'"/items/{key}"', '"/items/K"').replace(f'data-item="{key}"', 'data-item="K"')
            callers = [("no cookie", None, None), ("a forged cookie", "forged.cookie", None), ("an expired one", cookie_for(EMAIL, -5), None), ("an address not on the board", cookie_for("eve@example.org"), None),
                       ("a bearer token", None, {"Authorization": "Bearer some-session-token"}), ("a page load", None, NAV), ("a script's request", None, {"Sec-Fetch-Mode": "cors"})]
            restore_mode = _env.sign_in("off")
            for mode, ui_open in (("off", False), ("off", True), ("oauth", False), ("oauth", True)):
                _env.sign_in(mode); _cfg.CFG["auth"]["ui_open"] = ui_open
                for who, ck, hd in callers:
                    a, gone = get("/items/a1/answer-frame?was=x&since=0", cookie=ck, headers=hd), get("/items/a999/answer-frame?was=x&since=0", cookie=ck, headers=hd)
                    ref = get("/items/a1/answer-framz?was=x&since=0", cookie=ck, headers=hd)
                    nrm = lambda r: (r.status_code, r.content, {k: v.replace("answer-framz", "answer-frame") for k, v in r.headers.items() if k not in ("date", "set-cookie")})
                    check(f"no board session ({who}, auth {mode}, ui_open {ui_open}): the catch-all, as for an address no route has, the same status for an item that does not exist, and nothing of the item",
                          nrm(a) == nrm(ref) and a.status_code == gone.status_code and framing(a) == OURS and all(w not in a.text for w in ("zebraword", "titleword", "Ship it now", tok("a1"))),
                          (a.status_code, gone.status_code, ref.status_code, framing(a)))
            check("a request with no board session reads nothing of the store", _bad_reads == [], _bad_reads)
        finally:
            ui_render.Board = real_board; rt_frame._item_gid = real_route_gid; restore_mode(); _cfg.CFG["auth"]["ui_open"] = False

        # ---- 7. the states, first load
        for key, want, why in (("a3", "closed", "on an agent"), ("a4", "closed", "closed without a question"), ("a18", "closed", "closed with its question still stored"), ("a9", "closed", "a step: nothing to pick"), ("a10", "closed", "on hold"),
                               ("a12", "closed", "only a mail tick, a comment and a step's Done"), ("a13", "closed", "an ask newer than the last answer, not on his move"), ("a14", "closed", "an ask the server took off after the last answer")):
            rr, pp = frame(key); bb = body_of(rr.text)
            check(f"{why}: closed, a line and a board link, nothing to press", pp.at["data-state"] == want and bb == f'<p class="afline">{i18n.EN["frame.closed"]}</p><p class="aflink"><a href="/items/{key}" target="_blank" rel="noopener">{i18n.EN["frame.open_board"]}</a></p>', (pp.at["data-state"], bb[:300]))
            check(f"{why}: no token, no question", tok(key) not in rr.text and "zebraword" not in rr.text and pp.at["data-ref"] == "")
        r999, p999 = frame("a999")
        check("an item the store lacks, signed in: closed, 404, a link to the board's home", r999.status_code == 404 and p999.at["data-state"] == "closed" and 'href="/" target="_blank" rel="noopener"' in body_of(r999.text), (r999.status_code, p999.at))

        # ---- 8. escaping
        r11, p11 = frame("a11"); b11 = body_of(r11.text)
        check("what an item says is escaped: question, options and draft", p11.at["data-state"] == "open" and "<img src=x" not in r11.text and "<script>alert" not in r11.text and "<i>x</i>" not in r11.text and 'href="javascript:' not in r11.text and "&lt;img src=x" in b11 and "&lt;i&gt;x" in b11, b11[:900])
        r15, p15 = frame("a15"); b15 = body_of(r15.text)
        check("…and in a recorded answer: question, choice, its line, the note and the member's name", p15.at["data-state"] == "answered" and "<img src=x" not in r15.text and "<script>alert" not in r15.text and b15.count("&lt;img src=x") >= 4 and "second line" in b15, b15[:900])
        for res, words in ((r, ("zebraword", "draftword", "Ship it now", tok("a1"))), (r11, ("alert(1)", "alert(2)", tok("a11"))), (r15, ("alert(1)", "second line"))):
            scripts = "".join(parsed(res.text).scripts)
            check("no script text holds a word of the item or the token", scripts and all(w not in scripts for w in words), [w for w in words if w in scripts])
        pa0 = parsed(r.text); lines = json.loads(pa0.at.get("data-lines") or "{}")
        check("the frame carries the words of its signed-out line, and its script draws it when a read comes back as a sign-in redirect or a page that is no frame",
              lines.get("signed_out") == i18n.EN["frame.signed_out"] and lines.get("signed_out_link") == i18n.EN["frame.signed_out_link"]
              and all(w in "".join(pa0.scripts) for w in ("r.redirected", "r.status===401", "function out()", "return out()")), (lines, [w for w in ("r.redirected", "function out()") if w not in "".join(pa0.scripts)]))
        check("the scripts of the page are the same whatever the item", parsed(r.text).scripts == parsed(r11.text).scripts)

        # ---- 8b. the reading of a send: only words by which a message or a post goes out
        said = lambda **m: ui_frame.speaks_of_sending(m)
        plain = [{"ask": "Decide: whether to keep the flag · Recommend: keep · Stakes: your answer unblocks the build · By: no date"}, {"ask": "the answer decides which region the database runs in"},
                 {"next": "member-a: answer the ask on the item"}, {"step": "answer on the item"}, {"next": "member-a: answer the question on the board"},
                 {"ask": "whether to cut the response time in half"}, {"ask": "whether to run a post-merge check"}, {"ask": "whether to move it into a shared library"}, {"ask": "whether to reword the error message"}]
        check("words about the answer itself, or a noun that sends nothing, are no send", [m for m in plain if said(**m)] == [], [m for m in plain if said(**m)])
        out_ = [{"ask": t} for t in ("answer Kim", "answer the customer's question", "answer the question Kim asked", "answer the ask from Acme", "answer Kim on the board", "give Kim your answer",
                                     "your answer goes to Kim", "Kim is waiting for your answer", "your answer unblocks the build, then answer Acme", "answer on the item, then send Kim the quote",
                                     "we shared files with Acme", "share the library with Acme", "give Acme a response", "post the release notes", "message Kim the error message")]
        out_ += [{"next": "member-a: answer Kim"}, {"step": "answer the thread"}]
        check("each send or post stays a send", [m for m in out_ if not said(**m)] == [], [m for m in out_ if not said(**m)])

        # ---- 9. the script's fixed ends (their behaviour is the browser check's)
        sc = ui_frame._SCRIPT
        check("the status message to the parent carries exactly these fields", "var m={source:'stackshot',kind:'answer-frame',v:1,item:item,height:Math.ceil(document.body.getBoundingClientRect().height),state:state,typing:typing}" in sc)
        check("it is posted only to a configured origin by name", sc.count("parent.postMessage") == 1 and "origins.forEach(function(o){window.parent.postMessage(m,o)})" in sc and "'*'" not in sc and '"*"' not in sc)
        check("a message is taken only from the parent window at a configured origin", "e.source!==window.parent||origins.indexOf(e.origin)<0)return" in sc and "d.kind!=='answer-frame'||d.v!==1" in sc and "typeof d.source!=='string'" in sc)
        check("a GET writes nothing: no item, commit, GitHub job or delivery", digest() == snap, "changed")

        # ---- 10. a refresh against the question first drawn
        def first(key):
            rr, pp = frame(key); return pp.at["data-ref"], pp.at["data-drawn"]
        def again(key, ref, since, **kw):
            rr, pp = frame(key, f"?was={ref}&since={since}", **kw); return rr, pp, body_of(rr.text)
        ref, t0 = first("a6")
        rr, pp, bb = again("a6", ref, t0)
        check("a refresh of an unchanged question: open, with the same reference", pp.at["data-state"] == "open" and pp.at["data-ref"] == ref, pp.at)
        ref7, t7 = first("a7"); item("a", 7, needs=["decision"], ask=ASK2, options=OPTS)
        rr, pp, bb = again("a7", ref7, t7)
        check("the question rewritten: changed, one line and a board link, neither question", pp.at["data-state"] == "changed" and bb == f'<p class="afline">{i18n.EN["frame.changed"]}</p><p class="aflink"><a href="/items/a7" target="_blank" rel="noopener">{i18n.EN["frame.open_board"]}</a></p>'
              and "giraffeword" not in rr.text and "zebraword" not in rr.text and tok("a7") not in rr.text, (pp.at, bb))
        rr, pp = frame("a7")
        check("a reload of the frame shows the new question, open", pp.at["data-state"] == "open" and "giraffeword" in rr.text and pp.at["data-ref"] != ref7, pp.at)
        ref8, t8 = first("a8"); item("a", 8)
        rr, pp, bb = again("a8", ref8, t8)
        check("off his move with no answer: closed", pp.at["data-state"] == "closed" and "zebraword" not in rr.text, pp.at)
        item("a", 8, answers=[OLD])
        check("…an answer older than the frame is not its result", again("a8", ref8, t8)[1].at["data-state"] == "closed")
        for bad in ("", "nan", "inf", "-inf", "x", "1e999"):
            item("a", 8, answers=[{**OLD, "ts": time.time() + 60}])
            check(f"…nor when the frame's time is no time ({bad!r})", again("a8", ref8, bad)[1].at["data-state"] == "closed")
        check("…and a newer one is: answered", again("a8", ref8, t8)[1].at["data-state"] == "answered")
        ref6, t6 = first("a6")
        br = post("/items/a6/answer", {"token": tok("a6"), "choice": "C · Drop", "text": "from the board's page", "ref": ref6, "act": "answer"})
        rr, pp, bb = again("a6", ref6, t6)
        check("answered on the board: the frame's refresh shows the recorded answer", br.status_code == 303 and br.headers["location"] == "/items/a6?sent=decision" and pp.at["data-state"] == "answered" and "Drop" in bb and "from the board&#x27;s page" in bb, (br.status_code, br.headers.get("location"), bb[:500]))
        check("answered: the question, who and when, the card and the note; nothing to press, no form, token or board link",
              "zebraword" in bb and "Answered by Oliver, " in bb and '<span class="alab">C \u00b7 Drop</span>' in bb and "Drop the feature" in bb
              and all(x not in bb for x in ("<input", "<button", "<textarea", "<form", "<a ")) and tok("a6") not in rr.text and pp.at["data-ref"] == "", bb[:700])
        check("…the same on a first load", body_of(frame("a6")[0].text) == bb and frame("a6")[1].at["data-state"] == "answered")

        # ---- 10b. on his move for a step: never an older answer
        STEP = "run the second line `true`"
        item("a", 40, state="your-step", step=STEP, answers=[{"ts": now - 3 * 86400, "kind": "decision", "choice": "Ship", "via": "board", "ask": ASK}])   # a days-old answer; the item now on his move for a step
        rr, pp = frame("a40"); bb = body_of(rr.text)
        check("a step on his move after an older answer, first load: closed, not answered", pp.at["data-state"] == "closed" and "Ship it now" not in rr.text and "zebraword" not in rr.text and tok("a40") not in rr.text
              and bb == f'<p class="afline">{i18n.EN["frame.closed"]}</p><p class="aflink"><a href="/items/a40" target="_blank" rel="noopener">{i18n.EN["frame.open_board"]}</a></p>', (pp.at["data-state"], bb[:300]))
        rr, pp = frame("a40", f"?was=&since={now - 60}")
        check("…and a reload with no reference and a time: still closed", pp.at["data-state"] == "closed" and "Ship it now" not in rr.text, pp.at)
        item("a", 41, needs=["decision"], ask=ASK, options=OPTS)
        ref41, t41 = first("a41")
        check("an open question on his move still draws its cards on the first load", ref41 != "" and frame("a41")[1].at["data-state"] == "open")
        item("a", 41, state="your-step", step=STEP, answers=[{"ts": time.time() + 60, "kind": "decision", "choice": "Ship", "via": "board", "ask": ASK}])   # answered, then the item moved to a step of his
        rr, pp, bb = again("a41", ref41, t41)
        check("an answer recorded since the frame was drawn, the item then on a step of his, on a later poll: answered", pp.at["data-state"] == "answered" and '<span class="alab">Ship</span>' in bb and tok("a41") not in rr.text, (pp.at, bb[:300]))
        check("…and on a first load closed, the answer not shown", frame("a41")[1].at["data-state"] == "closed" and "Ship it now" not in frame("a41")[0].text)
        item("a", 42, status="doing", answers=[{"ts": now - 60, "kind": "decision", "choice": "Ship", "via": "board", "ask": ASK}])   # just answered, the item off his move
        rr, pp = frame("a42"); bb = body_of(rr.text)
        check("a just-given answer, the item off his move: answered, with the recorded answer", pp.at["data-state"] == "answered" and '<span class="alab">Ship</span>' in bb and "zebraword" in bb, (pp.at, bb[:300]))

        # ---- 10c. a question beside a step, answered through the frame: the item stays on his move and the answer is the frame's result
        def on_move(g):
            board = ui_render.Board(str(STORE))
            return ui_frame._home.list_of(board.mod_of(board.item(g))) == ui_frame._home.YOUR_MOVE
        older = {"ts": now - 3 * 86400, "kind": "decision", "choice": "Drop", "text": "olderword", "via": "board", "ask": ASK}
        item("a", 43, needs=["decision"], ask=ASK, options=OPTS, state="your-step", step=STEP, answers=[older])
        r43, p43 = frame("a43"); ref43, t43 = p43.at["data-ref"], p43.at["data-drawn"]
        check("an open question beside a step: open, with its cards and not the older answer", p43.at["data-state"] == "open" and r43.text.count('class="acard apress') == 3 and "olderword" not in r43.text, p43.at)
        res = post("/items/a43/answer", {"token": tok("a43"), "choice": "B · Ship", "text": "besideword", "ref": ref43, "act": "answer"}, headers=JSON)
        m43 = rd("a", 43)["metadata"]
        check("…its answer is recorded, and the item stays on his move for the step", res.json() == {"sent": "decision"} and m43.get("state") == "your-step" and m43.get("step") == STEP and "decision" not in (m43.get("needs") or []) and on_move("a43"), (res.text, m43))
        rr, pp, bb = again("a43", ref43, t43)
        check("…the frame's refresh after the send: answered, with the recorded answer", pp.at["data-state"] == "answered" and "Answered by Oliver, " in bb and '<span class="alab">B \u00b7 Ship</span>' in bb and "besideword" in bb and "olderword" not in rr.text
              and all(x not in bb for x in ("<input", "<button", "<textarea", "<form", "<a ", i18n.EN["frame.closed"])) and tok("a43") not in rr.text and pp.at["data-ref"] == "", (pp.at, bb[:500]))
        notices = json.loads(pp.at["data-msgs"])
        check("…and nothing on that page says the item left his queue", notices["decision"] == ["ok", i18n.EN["frame.sent"]] and "left your queue" not in rr.text, notices["decision"])
        rr2, pp2, bb2 = again("a43", ref43, t43)
        check("…a later poll: still answered", pp2.at["data-state"] == "answered" and bb2 == bb, (pp2.at, bb2[:300]))
        for what, query in (("a reload", ""), ("a reload with a time and no reference", f"?was=&since={t43}")):
            rr, pp = frame("a43", query)
            check(f"…{what}: closed, no answer shown", pp.at["data-state"] == "closed" and "besideword" not in rr.text and "olderword" not in rr.text and "zebraword" not in rr.text, pp.at)
        item("a", 44, needs=["decision"], ask=ASK, options=OPTS, state="your-step", step=STEP, answers=[older])
        ref44, t44 = first("a44")
        item("a", 44, state="your-step", step=STEP, answers=[older])      # the question taken off, unanswered
        rr, pp, bb = again("a44", ref44, t44)
        check("a question beside a step taken off unanswered, on a later poll: closed, not the older answer", on_move("a44") and pp.at["data-state"] == "closed" and "olderword" not in rr.text, (pp.at, bb[:300]))

        # ---- 10d. on his move with no step: never an older answer
        for i, what, meta in ((45, "needs a decision and stores no ask", {"needs": ["decision"]}), (46, "a your-call with no ask", {"state": "your-call", "needs": ["decision"]}),
                              (47, "a stored your-call with no needs and no ask", {"state": "your-call"})):
            item("a", i, answers=[older], **meta)
            check(f"{what}: the item is on his move", on_move(f"a{i}"))
            rr, pp = frame(f"a{i}")
            check(f"{what}, an older answer, first load: closed", pp.at["data-state"] == "closed" and "olderword" not in rr.text and "zebraword" not in rr.text and tok(f"a{i}") not in rr.text, pp.at)
            rr, pp, bb = again(f"a{i}", "0" * 16, now - 60)
            check(f"{what}, an older answer, a poll: closed", pp.at["data-state"] == "closed" and "olderword" not in rr.text, pp.at)

        # ---- 10e. the refresh of a frame that has drawn no question: first drawn closed it sends its time and reads only a newer answer, first drawn answered it sends none
        item("a", 48, state="your-step", step=STEP, answers=[older])
        rr, pp = frame("a48"); t48 = pp.at["data-drawn"]
        check("a frame first drawn closed beside a step", pp.at["data-state"] == "closed" and on_move("a48"), pp.at)
        res = post("/items/a48/answer", {"token": tok("a48"), "act": "done"}, headers=JSON)
        check("…the step's Done takes the item off his move", res.json() == {"sent": "done"} and not on_move("a48"), res.text)
        rr, pp = frame("a48", f"?since={t48}")
        check("…the closed frame's refresh then: still closed, not the older answer", pp.at["data-state"] == "closed" and "olderword" not in rr.text and "zebraword" not in rr.text, (pp.at, body_of(rr.text)[:300]))
        for what, query in (("a first load or a reload", ""), ("the refresh of a frame first drawn answered, which sends no time", "?lang=en")):
            rr, pp = frame("a48", query)
            check(f"…{what}: the item's latest answer to a question", pp.at["data-state"] == "answered" and "olderword" in rr.text, (pp.at, body_of(rr.text)[:300]))
        item("a", 49, status="doing", answers=[older])
        for what, query in (("a time before the answer", f"?since={older['ts'] - 60}"), ("no time at all", "")):
            rr, pp = frame("a49", query)
            check(f"an item off his move with an old answer, {what}: answered", pp.at["data-state"] == "answered" and "olderword" in rr.text, pp.at)
        for bad in (str(now - 60), "nan", "-inf", "x"):
            check(f"…a refresh of a closed frame with a later time or no time ({bad!r}): closed", frame("a49", f"?since={bad}")[1].at["data-state"] == "closed")
        check("…a reference with no time reads no answer", frame("a49", f"?was={'0' * 16}")[1].at["data-state"] == "closed")
        item("a", 49, status="doing", answers=[older, {"ts": time.time() + 60, "kind": "decision", "choice": "Ship", "text": "newerword", "via": "board", "ask": ASK}])
        rr, pp = frame("a49", f"?since={now - 60}")
        check("…and an answer recorded since the closed frame was drawn is shown", pp.at["data-state"] == "answered" and "newerword" in rr.text and "olderword" not in rr.text, pp.at)

        # ---- 11. answering: the board's one answer path, its gates unchanged
        ref5, t5 = first("a5")
        base = {"token": tok("a5"), "choice": "B · Ship", "text": "a note from the frame", "ref": ref5, "act": "answer", "back": ""}
        before5 = rd("a", 5)
        for what, kw in (("not signed in", {"cookie": None}), ("a bearer token and no cookie", {"cookie": None, "headers": {**JSON, "Authorization": "Bearer some-session-token"}}),
                         ("a forged cookie", {"cookie": "forged.cookie"}), ("another origin", {"headers": {**JSON, "Origin": PARENT}}), ("origin null", {"headers": {**JSON, "Origin": "null"}}),
                         ("neither Origin nor Referer", {"headers": {"Accept": "application/json"}}), ("another member's token", {"cookie": SECOND})):
            res = post("/items/a5/answer", base, **{"headers": JSON, **kw})
            check(f"asking for JSON loosens nothing: {what} is refused", res.status_code == 403 and rd("a", 5) == before5, (res.status_code, res.text[:200]))
        res = post("/items/a5/answer", {**base, "token": tok("a6")}, headers=JSON)
        check("…another item's token too", res.status_code == 403 and rd("a", 5) == before5, res.status_code)
        res = post("/items/a5/answer", {**base, "ref": "0" * 16, "text": ""}, headers=JSON)
        check("a pick on a question that is not the one shown records nothing and says stale", res.status_code == 200 and res.json() == {"sent": "stale"} and (rd("a", 5)["metadata"].get("answers") is None) and "decision" in rd("a", 5)["metadata"]["needs"], (res.status_code, res.text))
        res = post("/items/a5/answer", {**base, "choice": "", "text": " "}, headers=JSON)
        check("an empty Send says empty and records nothing", res.json() == {"sent": "empty"} and rd("a", 5) == before5, res.text)
        res = post("/items/a5/answer", base, headers=JSON)
        a = (rd("a", 5)["metadata"].get("answers") or [{}])[-1]
        check("the frame's send: its code as JSON, no-store, nosniff, no redirect", res.status_code == 200 and res.json() == {"sent": "decision"} and res.headers.get("cache-control") == "no-store" and res.headers.get("x-content-type-options") == "nosniff" and "location" not in res.headers and framing(res) == OURS, (res.status_code, res.text, dict(res.headers)))
        check("…recorded as from the item page: the card, the note, via the board", a.get("choice") == "Ship" and a.get("letter") == "B" and a.get("text") == "a note from the frame" and a.get("via") == "board" and a.get("kind") == "decision" and "decision" not in (rd("a", 5)["metadata"].get("needs") or []), a)
        res = post("/items/a5/answer", base, headers=JSON)
        check("a second Send of the same pick records no second decision", res.json()["sent"] != "decision" and sum(1 for x in rd("a", 5)["metadata"]["answers"] if x.get("kind") == "decision") == 1, (res.text, rd("a", 5)["metadata"]["answers"]))
        check("the refresh after it: answered", again("a5", ref5, t5)[1].at["data-state"] == "answered")
        for i, accept in enumerate((None, "*/*", "text/html", "application/json, text/plain", "text/html,application/json")):
            res = post("/items/a17/answer", {"token": tok("a17"), "text": " ", "act": "comment"}, headers={**SAME, **({"Accept": accept} if accept else {})})
            check(f"any other Accept keeps the redirect ({accept!r})", res.status_code == 303 and res.headers["location"].startswith("/items/a17?sent="), (res.status_code, res.headers.get("location")))
        ref16 = frame("a16", cookie=SECOND)[1].at["data-ref"]
        r16 = frame("a16", cookie=SECOND)[0]
        check("a second member's frame carries their own token", f'value="{tok("a16", EMAIL2)}"' in r16.text and tok("a16") not in r16.text)
        res = post("/items/a16/answer", {"token": tok("a16", EMAIL2), "choice": "A · Wait", "ref": ref16, "act": "answer"}, headers=JSON, cookie=SECOND)
        a = (rd("a", 16)["metadata"].get("answers") or [{}])[-1]
        check("the answer is recorded under the member who is signed in", res.json() == {"sent": "decision"} and a.get("by") == "Pat <b>", (res.text, a))
        check("…and shown with that name", "Answered by Pat &lt;b&gt;, " in frame("a16")[0].text)

        # ---- 11b. who can answer a card: the person asked, with their own sign-in, and nobody and nothing else. The only sign-in here is the one this test signs with the fixture board's own secret
        ask_(90, mover="Pat <b>")                                                        # asked of the second member
        ask_(91, mover="Pat <b>", draft="draftword to send as it is", draft_label="Reply")
        ref90 = first("a90")[0]
        before90 = rd("a", 90)
        pick = lambda email, i=90, ref=ref90: {"token": tok(f"a{i}", email), "choice": "B · Ship", "ref": ref, "act": "answer"}
        check("another member's frame of it has no option to press", 'name="choice"' not in frame("a90")[0].text)
        res = post("/items/a90/answer", pick(EMAIL), headers=JSON)
        check("another person's sign-in cannot answer the card", res.json() == {"sent": "notyours"} and rd("a", 90) == before90, (res.status_code, res.text))
        res = post("/items/a90/answer", pick(EMAIL2), headers=JSON)
        check("…nor with the token of the person asked", res.status_code == 403 and rd("a", 90) == before90, (res.status_code, res.text))
        from stackshot.service import agent_key_store as _keys, agent_keys as _agent_keys
        key = _keys.issue("home-here", member="Pat <b>", mark=_keys.ORDINARY)
        check("fixture: the board knows the agent key", _keys.agent_for_key(key) == "home-here")
        machine = {"a session token": {"Authorization": "Bearer some-session-token"}, "an agent key as the bearer": {"Authorization": f"Bearer {key}"},
                   "an agent key in its header": {_agent_keys.HEADER: key}, "a front door's word for who it is": {"Cf-Access-Authenticated-User-Email": EMAIL2, "X-Forwarded-User": EMAIL2}}
        for what, extra in machine.items():
            res = post("/items/a90/answer", pick(EMAIL2), headers={**JSON, **extra}, cookie=None)
            check(f"{what} cannot answer as the person asked", res.status_code == 403 and rd("a", 90) == before90, (res.status_code, res.text))
            res = post("/client/answer", {}, headers={**JSON, **extra}, cookie=None)
            check(f"…nor through the app's answer call ({what})", res.status_code in (401, 403) and rd("a", 90) == before90, (res.status_code, res.text))

        # ---- 11c. no setting of the server signs anybody in: with the sign-in off and the pages open to anyone, only a cookie this server signed answers
        import base64, hmac
        was_open, was_auth = _cfg.CFG["auth"].get("ui_open"), _env.sign_in("off")
        _cfg.CFG["auth"]["ui_open"] = True
        try:
            claim = json.dumps({"email": EMAIL2, "exp": time.time() + 3600})
            b64 = base64.urlsafe_b64encode(claim.encode()).decode().rstrip("=")
            forged = {"no cookie": None, "an unsigned one": b64, "one signed with another secret": b64 + "." + hmac.new(b"stub" * 8, b64.encode(), hashlib.sha256).hexdigest(),
                      "a plain address": EMAIL2}
            for what, value in forged.items():
                res = post("/items/a90/answer", pick(EMAIL2), headers=JSON, cookie=value)
                check(f"with every setting at its loosest, {what} still cannot answer", res.status_code == 403 and rd("a", 90) == before90, (res.status_code, res.text))
            for path in ("/stub/sign-in?next=/", "/ui/login", f"/ui/login?email={EMAIL2}", f"/ui/callback?email={EMAIL2}&code=stub&state=stub"):
                res = get(path, cookie=None, headers=NAV)
                check(f"…and {path.split('?')[0]} hands out no sign-in", _signin._UI_COOKIE not in res.cookies and not any(h.startswith(_signin._UI_COOKIE + "=") for h in res.headers.get_list("set-cookie")), (res.status_code, res.headers.get_list("set-cookie")))
        finally:
            was_auth()
            _cfg.CFG["auth"]["ui_open"] = was_open

        # ---- 11d. the old buttons stay beside the new ones: a frame with buttons says open, which the embedding page keeps its own buttons for, and the item's page keeps its form
        check("a frame with buttons says open", frame("a90", cookie=SECOND)[1].at["data-state"] == "open")
        page = get("/items/a90", cookie=SECOND).text
        check("…and the item's own page still has its answer form", 'action="/items/a90/answer"' in page and 'name="choice"' in page)

        res = post("/items/a90/answer", pick(EMAIL2), headers=JSON, cookie=SECOND)
        a = (rd("a", 90)["metadata"].get("answers") or [{}])[-1]
        check("the person asked, signed in, answers it, and the record names them", res.json() == {"sent": "decision"} and a.get("by") == "Pat <b>" and a.get("choice") == "Ship", (res.text, a))

        # ---- 12. a read-only standby copy
        _ro._reload_for_test(True)
        try:
            res = get("/items/a1/answer-frame")
            check("on a standby copy the frame page keeps its headers under the banner", res.status_code == 200 and framing(res) == FRAMED and res.headers.get("cache-control") == "no-store" and 'id="aframe"' in res.text, (res.status_code, dict(res.headers)))
        finally:
            _ro._reload_for_test(False)
        uiprefs.set_frame_origins(EMAIL, []); uiprefs.set_frame_origins(EMAIL2, [])
        r = get("/items/a1/answer-frame")
        check("the person's list emptied again (read live): the page is gone", r.status_code == 404 and framing(r) == OURS and "zebraword" not in r.text, (r.status_code, framing(r)))

        # ---- 13. the viewer's own origins (POST /prefs/frame-origins), the only source
        XA, XB = "https://frame-a.example.test", "https://frame-b.example.test:8443"
        PJ = {**SAME, "Content-Type": "application/json"}
        def save_origins(value, cookie=ME, headers=PJ, raw=None):
            c.cookies.clear()
            if cookie: c.cookies.set(_signin._UI_COOKIE, cookie)
            return c.post("/prefs/frame-origins", content=raw if raw is not None else json.dumps({"origins": value}), headers=headers, follow_redirects=False)
        stored = lambda email=EMAIL: json.loads(uiprefs.path().read_text(encoding="utf-8"))["users"].get(email, {})
        ancestors = lambda r: r.headers.get_list("content-security-policy")
        check("setup: nobody has an origin of their own", uiprefs.frame_origins_of(EMAIL) == [] and uiprefs.frame_origins_of(EMAIL2) == [] and uiprefs.frame_origins_of("") == [])
        res = save_origins([XA])
        check("a signed-in member saves their own origin", res.status_code == 200 and res.json() == {"origins": [XA]} and uiprefs.frame_origins_of(EMAIL) == [XA] and uiprefs.frame_origins_of(EMAIL2) == [], (res.status_code, res.text))
        ra, pa = frame("a1")
        check("a member with an origin gets the frame: only their origin may frame it, no X-Frame-Options",
              ra.status_code == 200 and framing(ra) == ([], [f"frame-ancestors 'self' {XA}"]) and json.loads(pa.at["data-origins"]) == [XA], (ra.status_code, framing(ra), pa.at.get("data-origins")))
        check("the answer varies by cookie, so a shared cache never serves one member's list to another", "cookie" in ra.headers.get("vary", "").lower(), dict(ra.headers))
        rb = get("/items/a1/answer-frame", cookie=SECOND)
        check("a member with none gets the board's catch-all and SAMEORIGIN", rb.status_code == 404 and framing(rb) == OURS and "zebraword" not in rb.text, (rb.status_code, framing(rb)))
        rn = get("/items/a1/answer-frame", cookie=None, headers=NAV)
        rz = get("/items/a1/answer-framz", cookie=None, headers=NAV)
        check("not signed in is today's: the catch-all, the same as for an address no route has", (rn.status_code, rn.content, framing(rn)) == (rz.status_code, rz.content, framing(rz)) and framing(rn) == OURS, (rn.status_code, rz.status_code))
        ra, pa = frame("a1")
        check("a leftover answer_frame_origins in the config is ignored: the member's own list alone, the key's origin not added", framing(ra) == ([], [f"frame-ancestors 'self' {XA}"]) and json.loads(pa.at["data-origins"]) == [XA] and PARENT not in ra.headers.get("content-security-policy", ""), (framing(ra), pa.at.get("data-origins")))
        rb, pb = frame("a1", cookie=SECOND)
        check("a member with none gets the catch-all, not the key's origin", rb.status_code == 404 and framing(rb) == OURS and PARENT not in rb.headers.get("content-security-policy", ""), (rb.status_code, framing(rb)))
        check("…signed out too", get("/items/a1/answer-frame", cookie=None).status_code == 404 and framing(get("/items/a1/answer-frame", cookie=None)) == OURS)
        res = save_origins([XB, XA.upper().replace("HTTPS", "https"), XB, XA + ":443"])
        check("entries are written as a browser writes them and kept once each", res.status_code == 200 and res.json() == {"origins": [XB, XA]} and stored()["frame_origins"] == [XB, XA], (res.status_code, res.text, stored()))
        check("…and the page names them in that order", framing(get("/items/a1/answer-frame")) == ([], [f"frame-ancestors 'self' {XB} {XA}"]), framing(get("/items/a1/answer-frame")))
        keep = stored()
        for what, value, raw in (("an http origin", ["http://plain.example.test"], None), ("an origin with a path", ["https://frame-c.example.test/p"], None), ("a wildcard", ["*"], None), ("a header break", ["https://frame-c.example.test;script-src"], None),
                                 ("a number among them", [XA, 7], None), ("one bad among good", [XB, "https://frame-c.example.test/"], None), ("a text, not a list", XA, None), ("no origins key", None, json.dumps({"x": [XA]})), ("a body that is not an object", None, json.dumps([XA]))):
            res = save_origins(value, raw=raw)
            check(f"{what} is refused with a message and nothing is changed", res.status_code == 400 and res.text and not res.text.startswith("{") and stored() == keep, (res.status_code, res.text[:200], stored()))
        check("the refusal says which entry", "https://frame-c.example.test/p" in save_origins(["https://frame-c.example.test/p"]).text.replace("\\", ""))
        many = [f"https://frame-{i}.example.test" for i in range(9)]
        res = save_origins(many)
        check("nine origins are refused", res.status_code == 400 and stored() == keep, (res.status_code, res.text[:200]))
        res = save_origins(many[:8])
        check("eight are kept", res.status_code == 200 and stored()["frame_origins"] == many[:8] and uiprefs.frame_origins_of(EMAIL) == many[:8], (res.status_code, res.text[:200]))
        res = save_origins(many[:2] + [many[0]] * 8)
        check("the cap counts the entries after repeats are dropped", res.status_code == 200 and uiprefs.frame_origins_of(EMAIL) == many[:2], (res.status_code, res.text[:200]))
        before_gates = stored()
        for what, kw, want in (("not signed in", {"cookie": None}, 403), ("a forged cookie", {"cookie": "forged.cookie"}, 403), ("another origin", {"headers": {**PJ, "Origin": PARENT}}, 403),
                               ("no Origin or Referer", {"headers": {"Content-Type": "application/json"}}, 403), ("a body that is not JSON content", {"headers": {**SAME, "Content-Type": "text/plain"}}, 415), ("a body that is not JSON", {"raw": "origins=x"}, 400)):
            res = save_origins([XA], **kw)
            check(f"the setter refuses {what}", res.status_code == want and stored() == before_gates, (what, res.status_code, res.text[:100]))
        res = save_origins([XA], raw=json.dumps({"origins": [XA], "pad": "x" * 5000}))
        check("the setter refuses a body over 4 KB", res.status_code == 413 and stored() == before_gates, res.status_code)
        check("one member's save leaves another's alone", uiprefs.frame_origins_of(EMAIL2) == [] and EMAIL2 not in json.loads(uiprefs.path().read_text(encoding="utf-8"))["users"])
        uiprefs.set_lang(EMAIL, "ko"); uiprefs.set_lang(EMAIL, "en")
        res = save_origins([])
        check("an empty list removes the key and leaves the member's other settings", res.status_code == 200 and res.json() == {"origins": []} and "frame_origins" not in stored() and stored().get("lang") == "en" and uiprefs.frame_origins_of(EMAIL) == [], (res.status_code, stored()))
        res = save_origins([])
        check("…again is no error", res.status_code == 200 and "frame_origins" not in stored())
        r = get("/items/a1/answer-frame")
        check("with the member's list gone: the catch-all again, read live", r.status_code == 404 and framing(r) == OURS, (r.status_code, framing(r)))
        res = save_origins([XA], cookie=SECOND)
        uiprefs.set_frame_origins(EMAIL2, [])
        check("a member with nothing else and an empty list has no entry", res.status_code == 200 and EMAIL2 not in json.loads(uiprefs.path().read_text(encoding="utf-8"))["users"], res.status_code)

    print(("ok" if not fails else "FAILED") + f": answer frame scenario, {len(ran)} checks" + (f", {len(fails)} failed" if fails else "")); sys.stdout.flush(); os._exit(1 if fails else 0)


_parts.main(__file__, "answer_routes", [("answer_other_person", part_answer_other_person, []), ("answer_reach", part_answer_reach, []), ("answer_frame", part_answer_frame, [])])
