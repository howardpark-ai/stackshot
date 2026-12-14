"""Answers: who an answer is recorded under, a question typed in place of an answer and the timeline line an answer leaves.

Each part below was a suite of its own; tests/_parts.py runs each in a child process of its own (a fresh interpreter, scratch folder and config), so no part sees another's state.

    tests/run-suite answer_records  -> exit 0 / 1"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _parts


def part_answer_author():
    """Scenario test for who an answer, a tick and a kept note are recorded under (stage 3 of the several-people plan): fixture data, the answer route through
Starlette's test client, no live store, no network.

A board with one person is unchanged: an answer, a tick and a note record no `by`, the revision's author is that person, and History shows that person. With a second
person on the list, the route passes the signed-in person to the answer path, and then
  - the answer record carries `by` (its name), written only when the person is not the first: a record with none reads as the first person's;
  - the tick of his step (the Done, the server's own step ticked by his note, his decision) and the checklist line it ticks carry that person as `by`;
  - a note kept on a closed item, or on a question that changed, carries `by`, and the save's author (the item's written_by) is that person;
  - a mail tick is the server's own: no `by`, the author stays the server;
  - a GitHub comment carries no `by` (the one login the reader follows is the first person's): History shows the first person;
  - History and the decision rows read `by`, else the first person.

    tests/run-suite answer_records  → exit 0 / 1"""
    import json, logging, os, pathlib, re, subprocess, sys, time

    SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
    import _scratch, _instance
    sys.path.insert(0, STACK)
    tmp = _scratch.mkdtemp(prefix="answerauthor-"); T = pathlib.Path(tmp)
    BOARD = "https://board.example.org"
    EMAIL, EMAIL2 = "oliver@example.org", "pat@example.org"


    def write_toml():
        toml = _instance.apply(_instance.base_toml())
        toml = toml.replace('session_links = "~/.local/state/salamander/fleet"', 'session_links = ""', 1); assert 'session_links = ""' in toml
        for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"),
                         ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"), ("project_touch", f"{tmp}/touch"), ("rules", f"{tmp}/RULES.md"), ("timezone", "Asia/Dubai")):
            toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
        toml = _instance.set_person(toml)
        for pat, rep in ((r'(?m)^prefixes = .*$', 'prefixes = ["[work] ", "[home] "]'), (r'(?m)^board_url = "[^"]*"', f'board_url = "{BOARD}"'),
                         (r'(?m)^base_url = "[^"]*"', f'base_url = "{BOARD}"'),
                         (r'(?m)^emails = \[[^\]]*\]', f'emails = ["{EMAIL}"]'), (r'(?m)^ui_open = true', 'ui_open = false'),
                         (r'(?m)^sync = false', 'sync = true'), (r'(?m)^issues_repo = ""', 'issues_repo = "o/r"'),
                         (r'(?m)^api_url = "[^"]*"', 'api_url = "http://127.0.0.1:9"'), (r'(?m)^token_file = ""', f'token_file = "{tmp}/github.token"')):
            toml, n = re.subn(pat, rep, toml); assert n == 1, pat
        (T / "stackshot.toml").write_text(toml, encoding="utf-8")


    write_toml()
    (T / "github.token").write_text("test-token\n")
    (T / "RULES.md").write_text("# rules\n\n" + "- a rule the connector serves, long enough to count as a rulebook.\n" * 20, encoding="utf-8")
    os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off", STACKSHOT_FLEET_DIR=f"{tmp}/fleet"); os.environ.pop("STACKSHOT_URL", None)
    for d in ("store/a", "fleet/a", "state/anchors","brain/projects", "secrets"): (T / d).mkdir(parents=True)
    OWNER_S = "00000000-0000-4000-8000-000000000001"
    AGENT = "00000000-0000-4000-8000-000000000002"
    now = time.time()
    (T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "testbox", "claude": "1.0.0"}))
    (T / "fleet/a/sessions.json").write_text(json.dumps({OWNER_S: {"name": "home-here", "machine": "a", "seen": now}, AGENT: {"name": "home-agent", "machine": "a", "seen": now}}))
    (T / "store/projects.json").write_text(json.dumps({"pages": {"projects/alpha": {"title": "Alpha", "name": "Alpha", "org": "home", "tags": [], "type": "project",
                                                                                    "session": "home-agent", "agents": {"home-here": "builds it"}, "back_agents": {"home-here": "builds it"}, "status": "active", "board": [], "board_open": 0}}}))
    DESC = "A thing. It lives here. Finished when it works."
    ASK = "Decide: whether to ship · Recommend: yes · Stakes: none either way · By: no date"
    OPTS = [{"label": "Wait", "line": "Wait for the next release", "recommended": False}, {"label": "Ship", "line": "Ship it now as it is", "recommended": True},
            {"label": "Drop", "line": "Drop the feature", "recommended": False}]
    STEP = "run the one line to reauth the box"
    STEP4 = "Run the 8 run deletions yourself: my delete call is refused by the permission layer"


    def item(i, status="open", **meta):
        (T / f"store/a/{i}.json").write_text(json.dumps({"id": str(i), "subject": f"[home] item a{i}", "description": DESC, "status": status,
                                                         "updated": now - 3600, "state_updated": now - 3600, "confirmed": now - 3600,
                                                         "metadata": {"owner": OWNER_S, "project": "projects/alpha", "next": "the next step", **meta}}))


    item(1, needs=["decision", "home-agent"], ask=ASK, options=OPTS, mover="Pat")      # a decision asked of the second person, picked by them
    item(2, needs=["decision"], ask=ASK, options=OPTS)                         # the same, picked by the first person
    item(3, state="your-step", step=STEP, needs=["home-agent"], mover="Pat")   # a Done by the second person on their step
    item(4, needs=["home-agent"], next="home-agent: confirm the runs are gone")      # a step the server makes for the second person, ticked by their note
    item(5, status="completed", outcome="done", reason="it worked")           # a note on a closed item
    item(6, needs=["home-agent"])                                              # a pick on a question that changed, with a note
    item(7, needs=["home-agent"])                                              # a comment
    item(8, state="your-step", step=STEP, needs=["home-agent"])                # a mail tick
    item(9, needs=["decision"], ask=ASK, options=OPTS)                         # a direct caller that names no person
    item(10, needs=["home-agent"])                                             # a GitHub comment
    item(11, needs=["home-agent"])                                             # History: records with and without `by`
    item(12, needs=["home-agent"])                                             # History: GitHub comments with and without `by`
    (T / "store/next-id").write_text("20"); (T / "store/anchors.json").write_text("{}")
    (T / "brain/projects/alpha.md").write_text("---\ntitle: Alpha\n---\n\n# Alpha\n")
    git = lambda *a: subprocess.run(["git", "-C", f"{tmp}/store", "-c", "user.name=t", "-c", "user.email=t@example.invalid", *a], check=True, capture_output=True)
    git("init", "-q"); git("add", "-A"); git("commit", "-q", "-m", "fixture")
    def snap(msg): git("add", "-A"); git("commit", "-q", "--allow-empty", "-m", msg)
    logging.disable(logging.INFO)
    fails = []; ran = []
    def check(name, cond, got=None):
        ran.append(name)
        if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:900]}" if got is not None else ""))
    def rd(i): return json.loads((T / f"store/a/{i}.json").read_text())
    def wr(i, d): (T / f"store/a/{i}.json").write_text(json.dumps(d))
    STORE = T / "store"

    from stackshot.web import server
    from stackshot.core import members as _members
    from stackshot.core.instance import NAME
    from stackshot.service import answer as answer_svc
    from stackshot.service import github_events as ghev_svc
    from stackshot.service import telling
    from stackshot.service import store as _service_store
    from stackshot.model import owner_steps as _hs
    from stackshot.web import answers as _web_answers
    from stackshot.web import publish as _web_publish
    from stackshot.web import page_debts as _web_page_debts
    from stackshot.web.tools import anchors as _wt_anchors, route as _wt_route, update as _wt_update
    from stackshot.web.auth import signin as _signin
    from stackshot.web.ui import render as ui_render
    _web_publish._publish = _wt_anchors._publish = _wt_route._publish = lambda: None
    _web_page_debts._owing_note = lambda debtor: ""
    told = []
    telling.tell_woken = lambda gid, owner, note, tag="wake": told.append((gid, owner, note, tag))
    telling.tell_comment = lambda *a, **k: []

    OLIVER = _members.first()
    PAT = _members.Person("Pat", (), (EMAIL2,))
    check("the fixture: one person, Oliver, and the list is read through the one reader", [p.name for p in _members.members()] == ["Oliver"] and OLIVER.name == "Oliver")
    # the pure helpers, with one person
    check("one person: stamp writes nothing, recorded_by reads the first person, signed_in is the first person for any address",
          _members.stamp({"a": 1}, "Oliver") == {"a": 1} and _members.recorded_by({"a": 1}) == "Oliver" and _members.recorded_by({"by": "  Pat  x "}) == "Pat x"
          and _members.signed_in("anyone@example.org").name == "Oliver" and _members.signed_in(EMAIL).name == "Oliver" and _members.recorded_by(None) == "Oliver")

    # a second person, for the rest of the run (the config takes one person; the list is what every module asks)
    _members.members = lambda: [OLIVER, PAT]
    check("two persons: stamp writes the second person only, recorded_by reads `by` else the first, signed_in picks by address and falls back to the first",
          _members.stamp({}, "Pat") == {"by": "Pat"} and _members.stamp({}, "Oliver") == {} and _members.stamp({}, "") == {} and _members.recorded_by({"by": "Pat"}) == "Pat"
          and _members.recorded_by({}) == "Oliver" and _members.signed_in(EMAIL2).name == "Pat" and _members.signed_in(EMAIL).name == "Oliver" and _members.signed_in("x@example.org").name == "Oliver")

    from starlette.testclient import TestClient
    COOKIE1 = _signin._ui_sign(json.dumps({"email": EMAIL, "exp": time.time() + 3600}))
    COOKIE2 = _signin._ui_sign(json.dumps({"email": EMAIL2, "exp": time.time() + 3600}))
    tok = lambda g, email=EMAIL: _web_answers._answer_token(email, g)
    SAME = {"Origin": BOARD}
    steps_of = lambda i: _hs._steps.view(rd(i)["metadata"], keeper=_service_store._load(f"a{i}").get("metadata", {}).get("owner") or "")
    done_by = lambda i: [(x["status"], x["by"]) for x in steps_of(i) if x["status"] == "done"]

    with TestClient(server.mcp.http_app(), base_url=BOARD) as c:
        def post(i, data, cookie, email):
            c.cookies.clear(); c.cookies.set(_signin._UI_COOKIE, cookie)
            return c.post(f"/items/a{i}/answer", data={"token": tok(f"a{i}", email), **data}, headers=SAME, follow_redirects=False)
        pat = lambda i, data: post(i, data, COOKIE2, EMAIL2)
        oli = lambda i, data: post(i, data, COOKIE1, EMAIL)

        # ---- 1. a decision
        r1 = pat(1, {"choice": "Ship", "text": "go"}); a1 = rd(1)
        check("a decision picked by the second person: recorded with `by`, the record otherwise as ever",
              r1.status_code == 303 and r1.headers["location"] == "/items/a1?sent=decision" and [(a["kind"], a["choice"], a["text"], a["via"], a.get("by")) for a in a1["metadata"]["answers"]] == [("decision", "Ship", "go", "board", "Pat")],
              (r1.headers.get("location"), a1["metadata"].get("answers")))
        check("…the save's author is that person, and the step line his answer ticked is ticked by him", a1["written_by"] == "Pat" and done_by(1) and all(b == "Pat" for _s, b in done_by(1)), (a1.get("written_by"), done_by(1)))
        r2 = oli(2, {"choice": "Ship", "text": "go"}); a2 = rd(2)
        check("the same pick by the first person: no `by` on the record (a board with one person is written as it always was), the author and the tick are him",
              r2.headers["location"] == "/items/a2?sent=decision" and all("by" not in a for a in a2["metadata"]["answers"]) and a2["written_by"] == "Oliver" and done_by(2) and all(b == "Oliver" for _s, b in done_by(2)),
              (a2["metadata"].get("answers"), a2.get("written_by"), done_by(2)))
        check("…and the two records differ in the one key `by` and the text of the tick's author",
              {k: v for k, v in a1["metadata"]["answers"][0].items() if k not in ("ts", "by", "told")} == {k: v for k, v in a2["metadata"]["answers"][0].items() if k not in ("ts", "by", "told")},
              (a1["metadata"]["answers"][0], a2["metadata"]["answers"][0]))

        # ---- 2. a Done, and a note on his step
        r3 = pat(3, {"act": "done", "text": ""}); a3 = rd(3)
        check("a Done by the second person: the answer has `by`, the checklist line it checked is done by him, the author is him, the item went on to its then-mover",
              r3.headers["location"].startswith("/items/a3?sent=done") and [(a["kind"], a["choice"], a.get("by")) for a in a3["metadata"]["answers"]] == [("decision", "Done", "Pat")]
              and done_by(3) == [("done", "Pat")] and a3["written_by"] == "Pat" and "step" not in a3["metadata"], (r3.headers.get("location"), a3["metadata"], done_by(3)))
        _wt_update.stackshot_update("a4", sender="home-agent", step=STEP4, mover="Pat", next="home-agent: confirm the runs are gone\nPat: `for id in 1 2; do echo $id; done`")
        check("setup: the server made his step on item 4 (owner_step)", rd(4)["metadata"].get("owner_step") == f"Pat: {STEP4}", rd(4)["metadata"].get("owner_step"))
        r4 = pat(4, {"act": "note", "text": "tried it, it says forbidden"}); a4 = rd(4)
        mine = [(x["status"], x["by"]) for x in steps_of(4) if x["text"].startswith(f"Pat: {STEP4}")]
        check("a note on his step by the second person: the answer has `by` (kind step-reply), the server's step is ticked by him, the author is him",
              r4.headers["location"].startswith("/items/a4?sent=stepreply") and [(a["kind"], a.get("by")) for a in a4["metadata"]["answers"]] == [("step-reply", "Pat")] and mine == [("done", "Pat")]
              and a4["written_by"] == "Pat", (r4.headers.get("location"), a4["metadata"].get("answers"), mine))

        # ---- 3. a kept note: a closed item, a question that changed, a comment
        r5 = pat(5, {"act": "comment", "text": "late"}); a5 = rd(5)
        check("a note on a closed item by the second person is kept as his comment with `by`, the author is him, the item stays closed",
              r5.headers["location"] == "/items/a5?sent=closednote" and a5["status"] == "completed" and [(a["kind"], a["text"], a.get("by")) for a in a5["metadata"]["answers"]] == [("comment", "late", "Pat")]
              and a5["written_by"] == "Pat", (r5.headers.get("location"), a5["metadata"].get("answers"), a5.get("written_by")))
        r5b = oli(5, {"act": "comment", "text": "later still"}); a5b = rd(5)
        check("…and the first person's note on it has none, the author is him", r5b.headers["location"] == "/items/a5?sent=closednote" and [a.get("by") for a in a5b["metadata"]["answers"]] == ["Pat", None]
              and a5b["written_by"] == "Oliver", (a5b["metadata"].get("answers"), a5b.get("written_by")))
        r6 = pat(6, {"choice": "Ship", "text": "my words", "act": "answer"}); a6 = rd(6)
        check("a pick on a question that changed, with a note: the note is kept as his comment with `by`, the author is him",
              r6.headers["location"] == "/items/a6?sent=stalenote" and [(a["kind"], a["text"].endswith("my words"), a.get("by")) for a in a6["metadata"]["answers"]] == [("comment", True, "Pat")] and a6["written_by"] == "Pat",
              (r6.headers.get("location"), a6["metadata"].get("answers"), a6.get("written_by")))
        r7 = pat(7, {"act": "comment", "text": "a thought"}); a7 = rd(7)
        check("a comment by the second person: `by` on the record, the author is him; the item's needs stay",
              r7.headers["location"] == "/items/a7?sent=comment" and [(a["kind"], a.get("by")) for a in a7["metadata"]["answers"]] == [("comment", "Pat")] and a7["written_by"] == "Pat" and a7["metadata"]["needs"] == ["home-agent"],
              (r7.headers.get("location"), a7["metadata"]))

        # ---- 4. what is not a person's answer: a mail tick, a direct caller, a GitHub comment
        clock = float(rd(8)["state_updated"])
        r8 = answer_svc._answer("a8", "", "", "done", via="mail", mail={"step": STEP, "since": clock, "note": "a mail he sent fits it"}, by="Pat"); a8 = rd(8)
        check("a mail tick is the server's own: no `by` even when a person is named, the author stays the server, the checklist line is ticked by the first person as ever",
              r8 == "done" and [(a["via"], a.get("choice")) for a in a8["metadata"]["answers"]] == [("mail", "Done")] and all("by" not in a for a in a8["metadata"]["answers"]) and a8["written_by"] == NAME,
              (r8, a8["metadata"].get("answers"), a8.get("written_by")))
        r9 = answer_svc._answer("a9", "Ship", "", "answer"); a9 = rd(9)
        check("a caller that names no person records the first person: no `by`, the author and the tick are him",
              r9 == "decision" and all("by" not in a for a in a9["metadata"]["answers"]) and a9["written_by"] == "Oliver" and done_by(9) and all(b == "Oliver" for _s, b in done_by(9)), (r9, a9["metadata"].get("answers"), done_by(9)))
        check("a GitHub comment records no `by` while one login is followed (the first person's)",
              ghev_svc._github_comment("a10", {"id": 555, "ts": time.time(), "text": "from github", "url": "https://example.test/c"}) is True
              and [(a["via"], a.get("by")) for a in rd(10)["metadata"]["answers"]] == [("github", None)], rd(10)["metadata"].get("answers"))

        # ---- 5. History and the decision rows read `by`, else the first person
        d11, d12 = rd(11), rd(12)
        d11["metadata"]["answers"] = [{"ts": now - 50, "kind": "decision", "choice": "Ship", "choice_line": "Ship it now as it is", "via": "board"},
                                      {"ts": now - 40, "kind": "decision", "choice": "Wait", "choice_line": "Wait for the next release", "via": "board", "by": "Pat"},
                                      {"ts": now - 30, "kind": "comment", "text": "old words", "via": "board"}, {"ts": now - 20, "kind": "comment", "text": "pat words", "via": "board", "by": "Pat"}]
        d12["metadata"]["answers"] = [{"ts": now - 50, "kind": "comment", "text": "gh one", "via": "github", "url": "https://example.test/1", "comment_id": 1},
                                      {"ts": now - 40, "kind": "comment", "text": "gh two", "via": "github", "url": "https://example.test/2", "comment_id": 2, "by": "Pat"}]
        for i_, d_ in ((11, d11), (12, d12)):
            wr(i_, d_); snap(f"history {i_}")
        snap("answers")
        B = ui_render.Board(str(STORE))
        rows = B.decision_rows(rd(11), [])
        check("the decision rows name the person who decided: `by`, else the first person", [(r["text"], r["by"]) for r in rows] == [("Oliver: picked Ship (Ship it now as it is)", "Oliver"), ("Pat: picked Wait (Wait for the next release)", "Pat")], rows)
        h11 = B.item_html("a11")
        check("History: a board answer and a comment show their person, a record with no `by` shows the first person",
              "Oliver (board): <b>Ship</b>" in h11 and "Pat (board): <b>Wait</b>" in h11 and "Oliver (board): old words" in h11 and "Pat (board): pat words" in h11, re.findall(r'<li class="ev ev-answer">.*?</li>', h11))
        h12 = B.item_html("a12")
        check("History: a GitHub comment shows the first person when it has no `by`, the person when it has one", "Oliver commented" in h12 and "Pat commented" in h12,
              re.findall(r'commented[^<]{0,40}', h12))
        h1 = B.item_html("a1"); h2 = B.item_html("a2")
        check("History of the answers made above: the second person's pick shows Pat, the first person's shows Oliver, each under its author",
              "Pat (board): <b>Ship</b>" in h1 and "Oliver (board): <b>Ship</b>" in h2 and "<b>Pat</b>" in h1 and "<b>Pat</b>" not in h2, (re.findall(r'<li class="ev ev-answer">.*?</li>', h1), re.findall(r'<li class="ev ev-answer">.*?</li>', h2)))

    print(("ok" if not fails else "FAILED") + f": answer author scenario, {len(ran)} checks" + (f", {len(fails)} failed" if fails else "")); sys.stdout.flush(); os._exit(1 if fails else 0)


def part_answer_question():
    """Scenario test for a question typed in place of an answer (docs/asks-and-answers.md, *A question in place of an answer*) — fixture data, the real answer path, update tool, GitHub comment
hook and answer frame state on a temporary store, no network, no live store.

Covers: the reading of typed words (model/note_read.py is_question: every sentence a question; a yes or a no, an option's name, a statement, a semicolon or a dash keep them a decision); a
question typed on a decision item is recorded as a comment marked `question`, takes no option, ticks no step, leaves his queue for the mover and says what to do on the line to it; the same
decision put back is refused while the description is the one he asked under (nothing written) and accepted at once with the same ask line after a rewrite, in that write or an earlier one; a
pick, and words that say something beside what they ask, still hold the same ask for an hour whatever the description says; a question comment does not lift the hold of a decision before it;
a stale form's question and a GitHub comment are marked; the answer frame shows no older answer after a question.

    tests/run-suite answer_records        → exit 0 / 1"""
    import json, logging, os, pathlib, re, sys, time

    SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
    import _scratch, _instance
    tmp = _scratch.mkdtemp(prefix="askquestion-"); T = pathlib.Path(tmp)
    toml = _instance.apply(_instance.base_toml(), owner=True)
    toml = toml.replace('session_links = "~/.local/state/salamander/fleet"', 'session_links = ""', 1); assert 'session_links = ""' in toml
    for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"),
                     ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"), ("project_touch", f"{tmp}/touch"), ("rules", f"{tmp}/RULES.md"), ("timezone", "Asia/Dubai")):
        toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
    toml, n = re.subn(r'(?m)^transcripts = .*$', f'transcripts = ["{tmp}/no-such-root"]', toml); assert n == 1      # never the host's transcripts
    toml, n = re.subn(r"(?m)^require_marks = true", "require_marks = false", toml); assert n == 1      # the writes here replace next wholesale; the checklist has its own suite
    (T / "stackshot.toml").write_text(toml, encoding="utf-8")
    (T / "RULES.md").write_text("# rules\n\n" + "- a rule the connector serves, long enough to count as a rulebook.\n" * 20, encoding="utf-8")
    os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off", STACKSHOT_FLEET_DIR=f"{tmp}/fleet"); os.environ.pop("STACKSHOT_URL", None)
    for d in ("store/a", "store/g", "fleet/a", "state", "brain/projects"): (T / d).mkdir(parents=True)
    NAMES = ("home-owner", "team-back", "home-front")
    U = {n: f"00000000-0000-4000-8000-00000000000{i}" for i, n in enumerate(NAMES, 1)}
    (T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "testbox", "claude": "1.0.0"}))
    (T / "fleet/a/sessions.json").write_text(json.dumps({u: {"name": n, "machine": "a"} for n, u in U.items()}))
    (T / "store/projects.json").write_text(json.dumps({"pages": {"projects/alpha": {"title": "Alpha", "name": "Alpha", "org": "home", "tags": [], "type": "project", "session": "home-front",
                                                                                    "status": "active", "board": [], "board_open": 0, "agents": {"home-front": "the front", "team-back": "the back"},
                                                                                    "back_agents": {"team-back": "the back"}}}}))
    (T / "brain/projects/alpha.md").write_text("---\ntitle: Alpha\ndisplay-name: home-front\nagents:\n  home-front: the front\n  background:\n    team-back: the back\n---\n\n# Alpha\n")
    (T / "store/next-id").write_text("900"); (T / "store/anchors.json").write_text("{}")
    BACK = "team-back"
    DESC = "- A thing\n- It lives here\n- Done when done"
    DESC2 = "- A thing\n- It lives here\n- Answer to your question: it costs nothing more\n- Done when done"
    ASK = "Decide: ship the thing now · Recommend: yes · Stakes: a week of delay · By: no date"
    ASK2 = "Decide: ship the thing next week · Recommend: yes · Stakes: two weeks of delay · By: no date"
    ASK_O = "Decide: which way to ship · Recommend: Slowly · Stakes: a week of delay · By: no date"
    OPTS = [{"label": "Slowly", "line": "one step at a time", "recommended": True}, {"label": "At once", "line": "all of it today"}]


    def item(i, **meta):
        (T / f"store/a/{i}.json").write_text(json.dumps({"id": str(i), "subject": f"[home] item {i}", "description": DESC, "status": "open", "updated": time.time(), "state_updated": time.time() - 7200,
                                                         "confirmed": time.time() - 7200, "metadata": {"owner": U[BACK], "mover": BACK, "project": "projects/alpha", "next": "do the thing", "needs": [], **meta}}))


    def rd(i): return json.loads((T / f"store/a/{i}.json").read_text())
    def raw(i): return (T / f"store/a/{i}.json").read_text()
    def mt(i): return rd(i)["metadata"]
    def last(i): return mt(i)["answers"][-1]
    def his(i): return [s.get("status") for s in mt(i).get("steps") or [] if s.get("text") != "do the thing"]      # the states of his steps (the other is the mover's own next)


    fails = []; ran = []


    def check(name, cond, got=None):
        ran.append(name)
        if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:900]}" if got is not None else ""))


    sys.path.insert(0, STACK); logging.disable(logging.INFO)
    from stackshot.web import server  # noqa: F401  (installs the hooks the services reach the web side through)
    from stackshot.web import publish as _web_publish, page_debts as _web_page_debts
    from stackshot.web.tools import anchors as _wt_anchors, route as _wt_route
    from stackshot.service import answer as answer_svc, github_events as ghev_svc, update as update_svc, telling
    from stackshot.model import note_read, ask_read
    from stackshot.web.ui import render, answer_frame as ui_frame

    _web_publish._publish = _wt_anchors._publish = _wt_route._publish = lambda: None
    _web_page_debts._owing_note = lambda debtor: ""
    told = []
    telling.tell_woken = lambda gid, sid, note, tag="wake": told.append((gid, sid, note))
    telling.front_sender = lambda who: False


    def upd(i, **kw): return update_svc._update(f"a{i}", sender=BACK, **kw)


    def refused(name, i, f, *want, never=()):
        """refused with the words, and the item's file is byte for byte as it was"""
        was = raw(i)
        try:
            out = f(); check(name, False, out)
        except Exception as e:  # noqa: BLE001
            check(name, all(w in str(e) for w in want) and not any(w in str(e) for w in never), str(e))
        check(name + " (nothing written)", raw(i) == was)


    def passes(name, i, **kw):
        """accepted: a refusal is one failed check, not the end of the run"""
        try:
            upd(i, **kw); check(name, True)
        except Exception as e:  # noqa: BLE001
            check(name, False, str(e))


    def ask(i, line=ASK, **kw):
        """an item put on his call by a session's write, so the server makes his step"""
        item(i)
        upd(i, needs=["decision"], ask=line, **kw)


    # ================================================================ 2. a question in place of his call
    ask(1)
    check("2: (setup) the write that asks makes his step", his(1) == ["open"], mt(1))
    del told[:]
    saves, real_save = [], answer_svc._writes.save
    def spy(gid, it, **kw):
        saves.append([s_.get("status") for s_ in it["metadata"].get("steps") or [] if s_.get("text") != "do the thing"])      # his steps as the caller hands them to the save
        return real_save(gid, it, **kw)
    answer_svc._writes.save = spy
    out = answer_svc._answer("a1", "", "What does it cost?", "answer")
    answer_svc._writes.save = real_save
    check("2: the answer's own save already drops his step: it is not left to a later one", saves[:1] == [["dropped"]], saves)
    rec = last(1)
    check("2: the page is told it was a comment", out == "comment", out)
    check("2: the record is a comment marked as a question, with his words, the ask and the description's mark", rec["kind"] == "comment" and rec.get("question") is True and rec["text"] == "What does it cost?"
          and rec.get("ask") == ASK and rec.get("description_at") and "choice" not in rec and "options" not in rec, rec)
    check("2: it leaves his queue for the mover", "decision" not in mt(1).get("needs", []) and "ask" not in mt(1) and mt(1).get("mover") == BACK, mt(1))
    check("2: no step of his reads as done or answered", his(1) == ["dropped"] and "What does it cost" not in json.dumps(mt(1).get("steps") or []), mt(1).get("steps"))
    lines = [n for g, s, n in told if g == "a1" and s == U[BACK]]
    check("2: the mover is told once that it is a question and what to do", len(lines) == 1 and "asked a question on" in lines[0] and "No decision is taken" in lines[0] and "same ask line is accepted at once" in lines[0]
          and "?." not in lines[0], told)
    check("2: …and the answer waits for a write as a decision does", "a1" in json.loads((T / "state/answers.json").read_text()))
    refused("2: the decision put back with no answer on the item is refused, saying to answer it there", 1, lambda: upd(1, needs=["decision"], ask=ASK),
            "asked a question", "does not answer yet", "description", "accepted at once", never=("one ask per decision",))
    refused("2: …also when the write sends the description as it stands, spacing aside", 1, lambda: upd(1, needs=["decision"], ask=ASK, description=DESC.replace(" ", "  ")), "asked a question")
    passes("2: with the answer in the description of the same write the same ask line is accepted at once", 1, needs=["decision"], ask=ASK, description=DESC2)
    check("2: …and is his to decide again", mt(1).get("needs") == ["decision"] and mt(1).get("ask") == ASK, mt(1))
    check("2: …and his step is open again", his(1).count("open") == 1, mt(1).get("steps"))
    check("2: his words stay on the item as he typed them", [a["text"] for a in mt(1)["answers"]] == ["What does it cost?"], mt(1)["answers"])

    ask(2)
    answer_svc._answer("a2", "", "Why now?", "answer")
    upd(2, description=DESC2)
    passes("2: an earlier write's rewrite counts as well", 2, needs=["decision"], ask=ASK)

    ask(3, ASK_O, options=OPTS)
    answer_svc._answer("a3", "", "How long is slowly?", "answer")
    check("2: a question on an ask with options takes none and leaves them on the item", [o["label"] for o in mt(3).get("options") or []] == ["Slowly", "At once"] and "choice" not in last(3) and "options" not in last(3), mt(3))
    read_history, telling.touched_or_unknown = telling.touched_or_unknown, lambda *a: False      # this store keeps no history: the writer is taken as one that has not written since
    note = update_svc._answered_since_note("a3", rd(3), "home-owner")
    telling.touched_or_unknown = read_history
    check("2: the note to a session that has not written since says he asked a question", "asked a question on" in note, note)
    refused("2: …with no ask line in the write at all it is refused too", 3, lambda: upd(3, needs=["decision"]), "asked a question")
    passes("2: a changed ask line passes, answered or not", 3, needs=["decision"], ask=ASK2, options=[])

    # ================================================================ 3. a decision still holds
    for i, what, args in ((10, "typed words that decide", ("", "ship it", "answer")), (11, "a yes with a question added", ("", "yes, but why so late?", "answer")),
                          (12, "a statement beside a question", ("", "Ship it. Who tells them?", "answer")), (13, "a pressed pick with a question as its note", ("Yes", "why so late?", "answer"))):
        ask(i)
        out = answer_svc._answer(f"a{i}", *args)
        check(f"3: {what} is his decision", out == "decision" and last(i)["kind"] == "decision" and "question" not in last(i) and his(i) == ["done"], (out, mt(i)))
        refused(f"3: …and the same ask stays refused after a rewrite ({what})", i, lambda: upd(i, needs=["decision"], ask=ASK, description=DESC2), "one ask per decision")

    ask(14, ASK_O, options=OPTS)
    out = answer_svc._answer("a14", "", "B: can it start today?", "answer")
    check("3: typed words that open with an option's letter are his decision", out == "decision" and "question" not in last(14), (out, last(14)))

    ask(20)
    answer_svc._answer("a20", "", "ship it", "answer")
    answer_svc._answer("a20", "", "Who tells them?", "comment")
    check("3: (setup) a question typed as a comment is marked and carries no ask", last(20).get("question") is True and "ask" not in last(20), last(20))
    refused("3: a question after his decision does not lift its hold before an answer", 20, lambda: upd(20, needs=["decision"], ask=ASK), "asked a question")
    refused("3: …nor after one", 20, lambda: upd(20, needs=["decision"], ask=ASK, description=DESC2), "one ask per decision")

    ask(21)
    answer_svc._answer("a21", "", "Who tells them?", "comment")
    check("3: a question typed as a comment while the item is on his call leaves it there", "decision" in mt(21)["needs"] and mt(21)["ask"] == ASK and last(21).get("question") is True, mt(21))

    ask(22)
    answer_svc._answer("a22", "", "Why now?", "answer")
    it = rd(22); it["metadata"]["answers"][-1]["ts"] = time.time() - 3700
    (T / "store/a/22.json").write_text(json.dumps(it))
    passes("3: an hour after the question the same ask passes, as after any words of his", 22, needs=["decision"], ask=ASK)

    # ---- a newer question typed as a comment holds no ask of its own: the ask he was asking about still stands
    DESC3 = DESC2.replace("nothing more", "nothing more, and we pay")


    def comment_by(way, i, text, n):
        if way == "board":
            answer_svc._answer(f"a{i}", "", text, "comment")
        else:
            ghev_svc._github_comment(f"a{i}", {"id": n, "ts": time.time(), "text": text, "url": f"https://example.test/{n}"})


    for i, way in ((23, "board"), (24, "GitHub")):
        ask(i)
        answer_svc._answer(f"a{i}", "", "What does it cost?", "answer")
        comment_by(way, i, "And who pays?", 200 + i)
        check(f"3: (setup, {way}) the later question comment is marked and stores no ask", last(i).get("question") is True and "ask" not in last(i) and len(mt(i)["answers"]) == 2, mt(i)["answers"])
        refused(f"3: a question comment ({way}) after a question in place of his call keeps the ask held", i, lambda: upd(i, needs=["decision"], ask=ASK), "asked a question", "does not answer yet")
        passes(f"3: …and the rewrite lets the same ask line through ({way})", i, needs=["decision"], ask=ASK, description=DESC2)

    for i, way in ((25, "board"), (26, "GitHub")):
        ask(i)
        answer_svc._answer(f"a{i}", "", "What does it cost?", "answer")
        upd(i, description=DESC2)
        comment_by(way, i, "And who pays?", 200 + i)
        refused(f"3: an answered question, a rewrite, then a new question ({way}): the ask is still held", i, lambda: upd(i, needs=["decision"], ask=ASK), "asked a question", "does not answer yet")
        refused(f"3: …also when the write sends the description he asked under ({way})", i, lambda: upd(i, needs=["decision"], ask=ASK, description=DESC2), "asked a question")
        passes(f"3: …until the new question is answered on the item too ({way})", i, needs=["decision"], ask=ASK, description=DESC3)

    ask(27)
    answer_svc._answer("a27", "", "What does it cost?", "answer")
    comment_by("board", 27, "And who pays?", 227)
    comment_by("GitHub", 27, "And when?", 228)
    refused("3: several question comments in a row keep it held", 27, lambda: upd(27, needs=["decision"], ask=ASK), "asked a question")
    passes("3: …and a changed ask line still passes", 27, needs=["decision"], ask=ASK2)

    # ================================================================ 4. the other ways his words arrive
    ask(30)
    out = answer_svc._answer("a30", "", "Why that one?", "answer", ref="0" * 12)
    check("4: a question from a form that showed an older question is kept as a comment, marked", out == "stalenote" and last(30).get("question") is True and "Why that one?" in last(30)["text"] and "decision" in mt(30)["needs"], (out, last(30)))
    ask(31)
    ghev_svc._github_comment("a31", {"id": 99, "ts": time.time(), "text": "Why that one?", "url": "https://example.test/c"})
    ghev_svc._github_comment("a31", {"id": 100, "ts": time.time(), "text": "go ahead", "url": "https://example.test/d"})
    check("4: a GitHub comment that is a question is marked, another is not", [a.get("question") for a in mt(31)["answers"]] == [True, None] and "decision" in mt(31)["needs"], mt(31)["answers"])

    # ================================================================ 4b. the words other lines use for a question
    ask(32)
    answer_svc._answer("a32", "", "Why now?", "answer")
    ask(33)
    answer_svc._answer("a33", "", "ship it", "answer")
    del told[:]
    answer_svc._answer_tick(time.time() + 1801)
    for i, want, never in ((32, "asked a question on", "answered"), (33, "answered", "asked a question")):
        lines = [n for g, s, n in told if g == f"a{i}"]
        check(f"4b: the line to the keeper on an unacted item says what he did ({i})", len(lines) == 1 and want in lines[0].split(" on the board at ")[0] and never not in lines[0].split(" on the board at ")[0], lines)

    WATCHED = "Decide: has the lease arrived? " + chr(0xB7) + " Options: arrived / drop"      # a watcher's ask: no Recommend part
    item(34, needs=["decision"], ask=WATCHED, watch={"asked": "relay", "was": {"wait_kind": "relay", "wait_event": "the lease", "mover": BACK}})
    answer_svc._answer("a34", "", "Which lease is this?", "answer")
    woke = str((mt(34).get("woke") or {}).get("what") or "")
    check("4b: a question on a watcher ask is not called an answer on the item", "asked a question" in woke and "Which lease is this?" in woke and "answered" not in woke, mt(34).get("woke"))
    item(35, needs=["decision"], ask=WATCHED, watch={"asked": "relay", "was": {"wait_kind": "relay", "wait_event": "the lease", "mover": BACK}})
    answer_svc._answer("a35", "", "not yet, try next week", "answer")
    check("4b: …and words that decide still read as one", "answered in words" in str((mt(35).get("woke") or {}).get("what") or ""), mt(35).get("woke"))

    # ================================================================ 5. the answer frame
    ask(40)
    answer_svc._answer("a40", "", "ship it", "answer")
    passes("5: (setup) a changed ask line is put to him", 40, needs=["decision"], ask=ASK2)
    drawn = time.time() - 1
    answer_svc._answer("a40", "", "Why next week?", "answer")
    board = render.Board(str(T / "store"))
    state = lambda was, since: ui_frame.state_of(board, board.item("a40"), "t", was, since)
    check("5: after a question the frame that drew it shows closed", state("ref", drawn)[0] == "closed", state("ref", drawn))
    check("5: …and a first load shows no older answer as its answer", state("", None)[0] == "closed", state("", None))

    # ================================================================ 6. the reading
    reads = lambda t, *names: note_read.is_question(t, ask_read.recommend_stance, names)
    WIDE = chr(0xFF1F)
    QUESTIONS = ["Why that one?", "What does it cost? And who pays?", "Why that one?\nWhen?", "(is it safe?)", "Is that so" + WIDE, "Why" + WIDE + "When" + WIDE, "Is version 3.5 meant?"]
    DECIDED = ["", "ship it", "Ship it. Why was it late?", "Why was it late? Ship it", "yes, but why that one?", "No, why would we?", "I wonder; is it safe?", "ship it - can you do it today?",
               "ship it " + chr(0x2014) + " today?", "ship it " + chr(0x2013) + " today?", "why that one", "ship it" + chr(0x3002) + "why" + WIDE]
    ELL = chr(0x2026)
    YES_KO, WHEN_KO = "\uc88b\uc544", "\uc5b8\uc81c \uc2dc\uc791\ud574?"      # Korean "good" and "when does it start?"
    DECIDED += ["ship it" + ELL + " why?", "ship it" + ELL + "why?", "ship it...why?", "Ship it.Who tells them?", YES_KO + "." + WHEN_KO, YES_KO + ELL + WHEN_KO]
    QUESTIONS += ["Why" + ELL + "?", "Is it safe...?", "Is server.py ready?", "Is example.com up?", "Is README.MD there?", WHEN_KO]
    check("6: words that are nothing but questions read as a question", [t for t in QUESTIONS if not reads(t)] == [], [t for t in QUESTIONS if not reads(t)])
    check("6: …a statement beside the question, a yes or a no, a semicolon or a dash keeps them a decision", [t for t in DECIDED if reads(t)] == [], [t for t in DECIDED if reads(t)])
    NAMED = ["B, but why so late?", "Slowly: can it start today?", "option A) when?"]
    check("6: …and so does an option's name or letter set off in front", [t for t in NAMED if reads(t, "Slowly", "At once", "A", "B")] == [], [t for t in NAMED if reads(t, "Slowly", "At once", "A", "B")])
    check("6: an option's name inside a question is no pick", reads("Slowly means how many days?", "Slowly", "At once"))

    print(("ok" if not fails else "FAILED") + f": answer question scenario, {len(ran)} checks" + (f", {len(fails)} failed" if fails else "")); sys.stdout.flush(); os._exit(1 if fails else 0)


def part_answer_timeline():
    """Scenario test for the timeline line of the person's answer (service/answer_timeline.py): fixture data, a fake page store, no live store, no brain, no network.

The server writes ONE timeline line on the item's project page for a decision answered on the board: with the id and the board's name on a page of the default brain, in plain words (no id, no link) on a page of a second
brain, never on a page of a brain marked shared unless `[answer_timeline] second_brain` is on, and then only through the one named exception (BrainIO.add_answer_line).

  1  off by default: an answer writes no line and queues nothing
  2  on: a decision on a test item gives exactly one line on a fake page of the default brain, with the board id and the subject; the same answer again (a re-read, a double click, a restart) adds none
  3  a page of a second brain gets plain words: no item id, no stackshot link, the source `<owner>'s assistant`
  4  a failing write leaves the answer stored; the retry writes the line once, and a later pass writes no second
  5  a write that no retry could land for a day moves to `failed` and the keeper is told once
  6  what does not count: a comment, a question, a bare Done on a step, a mail tick, a note on a step; a test item with no store handed in writes nothing
  7  a shared brain: nothing without `second_brain`; with it, only the plain line, and every other write to a shared brain is still refused

    tests/run-suite answer_records  -> exit 0 / 1"""
    import json, logging, os, pathlib, re, subprocess, sys, time

    SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
    import _scratch, _instance
    sys.path.insert(0, STACK)
    tmp = _scratch.mkdtemp(prefix="answertl-"); T = pathlib.Path(tmp)


    def write_toml():
        toml = _instance.apply(_instance.base_toml())
        toml = toml.replace('session_links = "~/.local/state/salamander/fleet"', 'session_links = ""', 1); assert 'session_links = ""' in toml
        for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"),
                         ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"), ("project_touch", f"{tmp}/touch"), ("rules", f"{tmp}/RULES.md"), ("timezone", "Asia/Seoul")):
            toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
        toml = _instance.set_person(toml)
        toml, n = re.subn(r'(?m)^prefixes = .*$', 'prefixes = ["[work] ", "[home] "]', toml); assert n == 1
        toml += (f'\n[[brains]]\nname = "other"\npath = "{tmp}/brain2"\nhome = "{tmp}/home2"\nslugs = ["projects/beta"]\n'
                 f'\n[[brains]]\nname = "sh"\npath = "{tmp}/brain3"\nhome = "{tmp}/home3"\nslugs = ["projects/gamma"]\nshared = true\n')
        (T / "stackshot.toml").write_text(toml, encoding="utf-8")


    write_toml()
    (T / "RULES.md").write_text("# rules\n\n" + "- a rule the connector serves, long enough to count as a rulebook.\n" * 20, encoding="utf-8")
    os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off", STACKSHOT_FLEET_DIR=f"{tmp}/fleet"); os.environ.pop("STACKSHOT_URL", None)
    for d in ("store/a", "fleet/a", "state/anchors", "brain/projects", "secrets"): (T / d).mkdir(parents=True)
    OWNER_S = "00000000-0000-4000-8000-000000000001"; AGENT = "00000000-0000-4000-8000-000000000002"
    now = time.time()
    (T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "testbox", "claude": "1.0.0"}))
    (T / "fleet/a/sessions.json").write_text(json.dumps({OWNER_S: {"name": "home-here", "machine": "a", "seen": now}, AGENT: {"name": "home-agent", "machine": "a", "seen": now}}))
    PAGE = lambda t: {"title": t, "name": t, "org": "home", "tags": [], "type": "project", "session": "home-agent", "agents": {"home-here": "builds it"}, "back_agents": {"home-here": "builds it"}, "status": "active", "board": [], "board_open": 0}
    (T / "store/projects.json").write_text(json.dumps({"pages": {f"projects/{n}": PAGE(n) for n in ("alpha", "beta", "gamma")}}))
    DESC = "A thing. It lives here. Finished when it works."
    ASK = "Decide: whether to ship · Recommend: yes · Stakes: none either way · By: no date"
    OPTS = [{"label": "Wait", "line": "Wait for the next release", "recommended": False}, {"label": "Ship", "line": "Ship it now as it is", "recommended": True}]
    STEP = "run the one line to reauth the box"


    def item(i, project="projects/alpha", status="open", **meta):
        (T / f"store/a/{i}.json").write_text(json.dumps({"id": str(i), "subject": f"[home] item a{i}", "description": DESC, "status": status,
                                                         "updated": now - 3600, "state_updated": now - 3600, "confirmed": now - 3600,
                                                         "metadata": {"owner": OWNER_S, "project": project, "next": "the next step", **meta}}))


    for i, kw in ((1, {"test": True}), (2, {}), (3, {"test": True}), (4, {"test": True}), (5, {"test": True}), (6, {"test": True}), (9, {"test": True})):
        item(i, **kw, needs=["decision"], ask=ASK, options=OPTS)
    item(3, project="projects/beta", test=True, needs=["decision"], ask=ASK, options=OPTS)
    item(14, project="projects/beta", test=True, needs=["decision"], ask=ASK, options=OPTS)
    item(4, project="projects/gamma", test=True, needs=["decision"], ask=ASK, options=OPTS)
    item(7, test=True, state="your-step", step=STEP, needs=["home-agent"])
    item(8, test=True, needs=["home-agent"])
    item(10, test=True, needs=["decision"], ask=ASK, options=OPTS)
    item(11, test=True, project="projects/gamma", needs=["decision"], ask=ASK, options=OPTS)
    (T / "store/next-id").write_text("30"); (T / "store/anchors.json").write_text("{}")
    (T / "brain/projects/alpha.md").write_text("---\ntitle: alpha\n---\n\n# alpha\n")
    git = lambda *a: subprocess.run(["git", "-C", f"{tmp}/store", "-c", "user.name=t", "-c", "user.email=t@example.invalid", *a], check=True, capture_output=True)
    git("init", "-q"); git("add", "-A"); git("commit", "-q", "-m", "fixture")
    logging.disable(logging.INFO)
    fails = []; ran = []
    def check(name, cond, got=None):
        ran.append(name)
        if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:900]}" if got is not None else ""))
    def rd(i): return json.loads((T / f"store/a/{i}.json").read_text())

    from stackshot.web import server
    from stackshot.core import config as _cfg
    from stackshot.service import answer as answer_svc
    from stackshot.service import answer_timeline as TL
    from stackshot.service import telling
    from stackshot.github import ghsync as _gh
    from stackshot.router import page_debt as pd
    from stackshot.web import publish as _web_publish
    from stackshot.web.tools import anchors as _wt_anchors, route as _wt_route
    _web_publish._publish = _wt_anchors._publish = _wt_route._publish = lambda: None
    told = []
    telling.tell_woken = lambda gid, owner, note, tag="wake", **kw: told.append((gid, owner, note, tag))
    telling.page_keeper = lambda project: "keeper-session"
    OWN = _cfg.owner()
    TL.SPAWN[0] = lambda fn: fn()          # the first write runs at once, in this thread


    class Fake:
        """A page store that records the lines; `fail` makes every write answer with a reason."""
        def __init__(self): self.lines = []; self.fail = ""; self.other = []
        def add_timeline(self, slug, date, summary, detail, source, request_id=""):
            if self.fail: return self.fail
            self.lines.append((slug, date, summary, detail, source, request_id)); return ""
        def put(self, slug, content, rev): self.other.append(("put", slug)); return "ok", ""
        def create(self, slug, content): self.other.append(("create", slug)); return "ok", ""


    def state(): return json.loads(TL.state_path().read_text()) if TL.state_path().exists() else {}


    fake = Fake()
    real_enabled = TL.enabled
    # ---- 1. off by default
    check("1 the setting is off in the example config and in the code", real_enabled() is False and TL.second_brain() is False and _cfg.get("answer_timeline", "enabled") is False)
    TL.IO[0] = fake
    check("1 off: a decision answer is recorded and writes no line, queues nothing", answer_svc._answer("a1", "Ship", "go", "answer") == "decision" and fake.lines == [] and not TL.state_path().exists())
    # switch it on for the rest (the setting is read at each use; the suite sets what the toml would)
    _cfg_get = _cfg.get
    def cfg_get(*a, **k):
        if a[:1] == ("answer_timeline",): return {"enabled": ON[0], "second_brain": SECOND[0]}.get(a[1], k.get("default"))
        return _cfg_get(*a, **k)
    ON, SECOND = [True], [False]
    _cfg.get = cfg_get
    check("1 on: the setting reads true", TL.enabled() is True)

    # ---- 2. the default brain's style, once only
    item(1, test=True, needs=["decision"], ask=ASK, options=OPTS)
    check("2 a decision pick with his words on a test item: answered", answer_svc._answer("a1", "Ship", "go ahead, with the long words" + " x" * 200, "answer") == "decision")
    rec1 = rd(1)["metadata"]["answers"][-1]
    L = fake.lines
    check("2 exactly one line, on the item's page", len(L) == 1 and L[0][0] == "projects/alpha", L)
    check("2 …with the date (Seoul), the board id, the subject, the option and his words cut at 300", L and re.fullmatch(r"\d{4}-\d\d-\d\d", L[0][1]) and _gh.shown("a1") in L[0][2] and "item a1" in L[0][2] and "Ship — go ahead" in L[0][2]
          and L[0][2].endswith("…") and L[0][4] == "stackshot" and L[0][3] == "", L)
    check("2 …and the answer stays stored, the line is in the state's done", rec1["choice"] == "Ship" and len(state()["done"]) == 1 and not state()["queue"], state())
    item_now = rd(1); item_now["gid"] = "a1"
    TL.note("a1", item_now, rec1, "Ship"); TL.run_due(time.time() + 99999)
    check("2 the same answer again (a retry, a re-read, a double click) adds no line", len(fake.lines) == 1, fake.lines)
    st0 = json.dumps(state()); TL.run_due(time.time() + 99999)
    check("2 a restart (state read afresh) and a pass later write nothing", len(fake.lines) == 1 and json.dumps(state()) == st0)

    # ---- 3. a second brain: plain words
    check("3 a non-default brain's page gets no line while the second_brain switch is off", answer_svc._answer("a14", "Ship", "x", "answer") == "decision" and not any(x[0] == "projects/beta" for x in fake.lines))
    SECOND[0] = True
    check("3 a decision on a page of a second brain: answered", answer_svc._answer("a3", "Ship", "yes", "answer") == "decision")
    P = [x for x in fake.lines if x[0] == "projects/beta"]
    check("3 one line, plain: no id, no link, no board name, the owner's assistant as source", len(P) == 1 and P[0][2] == OWN + " decided: item a3: Ship — yes." and P[0][4] == OWN + "'s assistant"
          and "#" not in P[0][2] and "a3" not in P[0][2].replace("item a3", "") and "http" not in P[0][2] and P[0][3] == "", P)

    # ---- 4. a failing write
    fake.fail = "the brain is down"
    n0 = len(fake.lines)
    check("4 a failing write: the answer is stored and returned", answer_svc._answer("a5", "Wait", "", "answer") == "decision" and rd(5)["metadata"]["answers"][-1]["choice"] == "Wait")
    q = state()["queue"]
    check("4 the line waits in the queue, tried once, no line written", len(q) == 1 and list(q.values())[0]["tries"] == 1 and len(fake.lines) == n0, state())
    TL.run_due(time.time() + 10)
    check("4 not tried again before the retry time", list(state()["queue"].values())[0]["tries"] == 1)
    fake.fail = ""
    TL.run_due(time.time() + TL.RETRY_S + 60)
    check("4 the retry writes the line once", len(fake.lines) == n0 + 1 and fake.lines[-1][0] == "projects/alpha" and not state()["queue"], fake.lines)
    TL.run_due(time.time() + 99999)
    check("4 …and no pass after it writes it again", len(fake.lines) == n0 + 1)
    check("4 the minute pass is the retry's clock: the answers' tick runs it", answer_svc._answer_tick(time.time()) is not None)

    # ---- 5. a day without a write
    fake.fail = "still down"
    check("5 another failing answer", answer_svc._answer("a6", "Ship", "", "answer") == "decision" and len(state()["queue"]) == 1)
    told.clear()
    TL.run_due(time.time() + TL.GIVE_UP_S + 1000)
    check("5 after a day the keeper is told once, the entry is kept as failed, nothing is dropped silently",
          len(told) == 1 and "could not be written" in told[0][2] and len(state()["failed"]) == 1 and not state()["queue"], (told, state()))
    TL.run_due(time.time() + TL.GIVE_UP_S * 3)
    check("5 …and not told again", len(told) == 1)
    fake.fail = ""

    # ---- 6. what does not count
    n1 = len(fake.lines)
    answer_svc._answer("a7", "", "", "done")                                                       # a bare Done on a step
    answer_svc._answer("a8", "", "just a comment", "comment")                                      # a comment
    answer_svc._answer("a9", "", "what is the cost?", "answer")                                    # words that are only a question
    answer_svc._answer("a10", "", "", "done", via="mail", mail={"step": STEP, "since": 0, "note": "n"})   # a mail tick (dropped)
    check("6 a Done, a comment, a question and a mail tick write no line", len(fake.lines) == n1, fake.lines[n1:])
    item(15, test=True, state="your-step", step=STEP, needs=["home-agent"])      # a Done with words
    item(16, test=True, needs=["home-agent"])                                      # a stale tab's pick: no decision stands
    answer_svc._answer("a15", "", "ran it, all done", "done")                      # a Done pressed with words: a note on the step
    answer_svc._answer("a16", "Ship", "late pick", "answer")                       # a stale tab's pick: stored as a comment
    check("6 a Done with words and a stale tab's pick (stored as a comment) write no line", len(fake.lines) == n1 and not any(k.startswith(("a15:", "a16:")) for k in {**state()["queue"], **state()["done"]}), (fake.lines[n1:], state()))
    mem = {"ts": time.time(), "kind": "decision", "choice": "Ship", "via": "board", "by": "Pat"}
    check("6 an answer another member gave (its record carries `by`) is not counted, the owner's own is", TL.counts(mem) is False and TL.counts({k: v for k, v in mem.items() if k != "by"}) is True)
    item_m = rd(1); item_m["gid"] = "a1"
    check("6 …and queues nothing", TL.note("a1", item_m, mem, "Ship") is False and len(fake.lines) == n1)
    IO_was = TL.IO[0]; TL.IO[0] = None
    item(12, test=True, needs=["decision"], ask=ASK, options=OPTS)
    answer_svc._answer("a12", "Ship", "go", "answer")
    check("6 a test item with no store handed in queues nothing", not any("a12" in k for k in state().get("queue", {}) | state().get("done", {})), state())
    TL.IO[0] = IO_was

    # ---- 6b. a corrupt state file is kept aside, never overwritten
    item(17, test=True, needs=["decision"], ask=ASK, options=OPTS)
    TL.state_path().write_text("{ not json", encoding="utf-8")
    check("6 a corrupt state file: a new answer is still written once", answer_svc._answer("a17", "Ship", "ok", "answer") == "decision" and sum(1 for x in fake.lines if "item a17" in x[2]) == 1)
    aside = list(TL.state_path().parent.glob("answer_timeline.json.corrupt-*"))
    check("6 …the corrupt file is kept aside, and the new state is valid", len(aside) == 1 and aside[0].read_text() == "{ not json" and any(k.startswith("a17:") for k in state()["done"]), (aside, state()))
    real_read = pathlib.Path.read_text
    def deny(self, *a, **k):
        if self.name == "answer_timeline.json": raise PermissionError("denied")
        return real_read(self, *a, **k)
    before = TL.state_path().read_bytes()
    item(18, test=True, needs=["decision"], ask=ASK, options=OPTS)
    pathlib.Path.read_text = deny
    try:
        answer_svc._answer("a18", "Ship", "x", "answer"); TL.run_due(time.time() + 99999)
    finally:
        pathlib.Path.read_text = real_read
    check("6 a state file that cannot be read is never written over", TL.state_path().read_bytes() == before)

    # ---- 7. a shared brain
    shared_io = pd.BrainIO(Fake())
    shared_io.gb = Fake()
    n2 = len(fake.lines)
    TL.IO[0] = shared_io
    SECOND[0] = False
    answer_svc._answer("a4", "Ship", "ok", "answer")
    check("7 a shared brain's page, `second_brain` off: nothing is queued or written", shared_io.gb.lines == [] and not any(k.startswith("a4:") for k in {**state()["queue"], **state()["done"]}), state())
    SECOND[0] = True
    answer_svc._answer("a11", "Ship", "ok then", "answer")
    G = shared_io.gb.lines
    check("7 `second_brain` on: the plain line is written on the shared page through the exception, and nothing else is", len(G) == 1 and G[0][0] == "projects/gamma" and G[0][2] == OWN + " decided: item a11: Ship — ok then."
          and G[0][4] == OWN + "'s assistant" and "#" not in G[0][2] and G[0][3] == "" and shared_io.gb.other == [], G)
    r_tl = shared_io.add_timeline("projects/gamma", "2026-01-01", "x", "", "stackshot", "r1")
    r_put = shared_io.put("projects/gamma", "x", "rev"); r_cr = shared_io.create("projects/gamma", "x")
    check("7 every other write to the shared brain is still refused: a normal timeline line, a put, a create", "shared" in r_tl and r_put[0] == "refused" and r_cr[0] == "refused" and len(shared_io.gb.lines) == 1 and shared_io.gb.other == [], (r_tl, r_put, r_cr))
    shared_io.base = Fake()
    check("7 the exception names no default-brain page: it answers by the page's own rule", shared_io.add_answer_line("projects/alpha", "2026-01-01", "x", "s", "r") != "" and shared_io.base.lines == [])
    SECOND[0] = False
    item(13, project="projects/gamma", test=True, needs=["decision"], ask=ASK, options=OPTS)
    check("7 `second_brain` back off: the setting is the only gate (no line on a shared page)", answer_svc._answer("a13", "Ship", "again", "answer") == "decision" and len(shared_io.gb.lines) == 1)

    print(("ok" if not fails else "FAILED") + f": answer timeline scenario, {len(ran)} checks" + (f", {len(fails)} failed" if fails else "")); sys.stdout.flush(); os._exit(1 if fails else 0)


_parts.main(__file__, "answer_records", [("answer_author", part_answer_author, []), ("answer_question", part_answer_question, []), ("answer_timeline", part_answer_timeline, [])])
