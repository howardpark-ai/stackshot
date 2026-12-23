"""Marks and fields an item carries: reference links, the test flag and then.

Each part below was a suite of its own; tests/_parts.py runs each in a child process of its own (a fresh interpreter, scratch folder and config), so no part sees another's state.

    tests/run-suite item_marks  -> exit 0 / 1"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _parts


def part_ref_links():
    """Scenario test for an item's reference links (ref_links.py): the Gmail draft, canvas or page a decision's owner opens before he decides, kept in metadata.links and drawn as chips beside
the ask, never inside the draft. Fixture data, no live store, no network, no server socket.

  1  the field: create and update take `links` (1 to 5 {label, url} pairs, https, a label of at most 40 characters on one line, a url of at most 500 without whitespace, a repeated url dropped);
     links=[] and "none" clear; a write that passes none keeps them; a bad value is refused with a message that names `links` and shows the form, nothing written; a close drops them; get prints a `links:` block
  2  the drawing: the home row, the item page's Ask block and the brief carry exactly one chip per link beside the ask (escaped, a new tab) and none inside the draft box; an item with no links draws no
     reflinks markup; a link that is the item's mockup shows one chip, not two
  3  the ask's bookkeeping: a links change that replaces or removes a link is a change of the question's own fields (fields_changed, so the item leaves his move as for a draft or options change); links only added to an ask that had none are not (moves_ask) and the ask, his step and its number stay, the reference of the question
     (ask_ref) carries the links so an open form is stale after a change, and an item without links keeps the reference it had
  6  the tool text: create and update teach links; the snapshot carries the parameter
  7  the other clients: nothing outside the web UI draws a card from the item's fields

    tests/run-suite item_marks        -> exit 0 / 1"""
    import html, json, os, re, subprocess, sys, pathlib, time, logging
    SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
    import _scratch, _instance, _stored_roles
    tmp = _scratch.mkdtemp(prefix="ref-links-"); T = pathlib.Path(tmp)
    toml = _instance.apply(_instance.base_toml(), keywords=True)
    toml = toml.replace('session_links = "~/.local/state/salamander/fleet"', 'session_links = ""', 1); assert 'session_links = ""' in toml
    for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"),
                     ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"), ("project_touch", f"{tmp}/touch"), ("rules", f"{tmp}/RULES.md"), ("timezone", "Asia/Dubai")):
        toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
    toml, n = re.subn(r'(?m)^prefixes = .*$', 'prefixes = ["[work] ", "[home] "]', toml); assert n == 1
    toml = _instance.set_person(toml)
    toml, n = re.subn(r'(?m)^transcripts = .*$', f'transcripts = ["{tmp}/no-such-root", "{tmp}/transcripts"]', toml); assert n == 1
    toml, n = re.subn(r"(?m)^require_marks = true", "require_marks = false", toml); assert n == 1   # this suite is about the draft text, its writes replace next wholesale; the checklist has its own suite: checklist
    (T / "stackshot.toml").write_text(toml, encoding="utf-8")
    (T / "RULES.md").write_text("# rules\n\n" + "- a rule the connector serves, long enough to count as a rulebook.\n" * 20, encoding="utf-8")
    os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off", STACKSHOT_FLEET_DIR=f"{tmp}/fleet"); os.environ.pop("STACKSHOT_URL", None)
    for d in ("store/a", "fleet/a", "state/anchor-hub", "brain/projects", "transcripts/-home-x"): (T / d).mkdir(parents=True)
    NAMES = ("home-front", "team-back", "home-stew")
    U = {n: f"00000000-0000-4000-8000-00000000000{i}" for i, n in enumerate(NAMES, 1)}
    now0 = time.time(); H = 3600.0; DAY = 86400.0
    (T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "testbox", "claude": "1.0.0"}))
    (T / "fleet/a/sessions.json").write_text(json.dumps({u: {"name": n, "machine": "a", "seen": now0} for n, u in U.items()}))
    (T / "store/projects.json").write_text(json.dumps({"pages": {"projects/alpha": {"title": "Alpha", "name": "Alpha", "org": "home", "tags": [], "type": "project", "session": "home-stew", "status": "active",
                                                                                    "board": [], "board_open": 0, "agents": {"home-front": "the front", "team-back": "the back"}, "back_agents": {"team-back": "the back"}}}}))
    _stored_roles.backfill(T / "store")
    (T / "brain/projects/alpha.md").write_text("---\ntitle: Alpha\ndisplay-name: home-stew\nagents:\n  home-front: the front\n  background:\n    team-back: the back\n---\n\n# Alpha\n")
    (T / "store/next-id").write_text("900"); (T / "store/anchors.json").write_text("{}")
    DESC = "- A thing\n- It lives here\n- Done when done"
    def item(i, status="open", desc=None, subject=None, **meta):
        (T / f"store/a/{i}.json").write_text(json.dumps({"id": str(i), "subject": subject or f"[home] item {i}", "description": desc or DESC, "status": status, "updated": now0 - 3 * H, "state_updated": now0 - 3 * H,
                                                          "confirmed": now0 - 3 * H, "metadata": {"owner": U["home-front"], "project": "projects/alpha", "next": "team-back: do the thing", **meta}}))
    def rd(i): return json.loads((T / (f"store/{i[0]}/{i[1:]}.json" if isinstance(i, str) else f"store/a/{i}.json")).read_text())
    mt = lambda i: rd(i)["metadata"]
    raw = lambda i: (T / f"store/a/{i}.json").read_text()
    fails = []; ran = []
    def check(name, cond, got=None):
        ran.append(name)
        if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:900]}" if got is not None else ""))
    def refused(name, f, *want):
        try:
            out = f(); check(name, False, out)
        except Exception as e:
            check(name, all(w in str(e) for w in want), str(e))
    def refused_nw(name, i, f, *want):
        was = raw(i); refused(name, f, *want); check(name + " (nothing written)", raw(i) == was, None)
    sys.path.insert(0, STACK); logging.disable(logging.INFO)
    from stackshot.web import server; from stackshot.web.tools import anchors as _wt_anchors; from stackshot.web.tools import route as _wt_route; from stackshot.model import draft as D; from stackshot.github import ghsync; from stackshot.web import home; from stackshot.model import model
    from stackshot.service import answer as answer_svc
    from stackshot.web.tools import get as _get_tool
    from stackshot.service import update as _update_svc
    from stackshot.core import config as _cfg
    from stackshot.web import publish as _web_publish
    from stackshot.web import page_debts as _web_page_debts
    from stackshot.web.tools import create as _wt_create
    from stackshot.web.tools import get as _wt_get
    from stackshot.web.tools import update as _wt_update
    from stackshot.service import telling
    from stackshot.web.ui import render as ui_render
    _web_publish._publish = _wt_anchors._publish = _wt_route._publish = lambda: None
    _web_page_debts._owing_note = lambda debtor: ""
    telling.tell_woken = lambda *a, **k: None
    upd = lambda i, sender="home-front", **kw: _update_svc._update(f"a{i}", sender=sender, **kw)
    get = lambda i: _wt_get.stackshot_get(f"a{i}")
    GUARDS = _cfg.CFG.setdefault("model", {})




    from stackshot.model import ask_ref as _ask_ref, ref_links as RL, states as _states, steps as _steps
    from stackshot.service import gates as _gates
    from stackshot.web.ui import brief as ui_brief
    import inspect
    from stackshot.audit import audit_checks as AC

    GMAIL = "https://mail.google.com/mail/u/0/#drafts/FMfcgzQbcGxyz"
    CANVAS = "https://claude.ai/canvas/abc123"
    ART = "https://claude.ai/artifact/00000000-0000-4000-8000-000000000053"
    LINKS = [{"label": "Gmail draft", "url": GMAIL}, {"label": "Canvas <b>&</b>", "url": CANVAS}]
    ASK = "Decide: which strip to build · Recommend: A one-line strip · Stakes: the page layout waits either way · By: no date"
    OPTS = [{"label": "Approve", "line": "Oliver builds the one-line strip.", "recommended": True}, {"label": "Decline", "line": "Oliver keeps the page as it is.", "recommended": False}]
    BOX = {"action": "/items/a1/answer", "token": "TOKEN", "sent": "", "member": "Oliver"}
    chips = lambda html_: re.findall(r'<a class="reflink" href="([^"]*)" target="_blank" rel="noopener">([^<]*)</a>', html_)
    no_draft = lambda html_: re.sub(r'<div class="draft.*?</div>', "", html_, flags=re.S)

    # ================================================================ 1. the field: shape, create, update, clear
    check("1 shape: a good list parses, the label and url trimmed, a repeated url dropped (the first stands)",
          RL.parse([{"label": " A ", "url": f" {GMAIL} "}, {"label": "again", "url": GMAIL}, {"label": "B", "url": CANVAS}]) == ([{"label": "A", "url": GMAIL}, {"label": "B", "url": CANVAS}], []), None)
    check("1 shape: [], none, clear, - and an empty string clear; None is not passed", all(RL.parse(x) == ([], []) for x in ([], "none", " Clear ", "-", "")) and RL.parse(None) == (None, []), None)
    check("1 shape: a JSON string of the list is read as the list", RL.parse(json.dumps(LINKS))[0] == LINKS, None)
    check("1 shape: of() reads the stored list and leaves a damaged entry out", RL.of({"links": LINKS + [{"label": "", "url": GMAIL}, "x", {"label": "http", "url": "http://x.example/a"}]}) == LINKS and RL.of({}) == [] and RL.of({"links": "x"}) == [], None)

    item(1, needs=["decision"], ask=ASK, options=OPTS, mover="Oliver", then="team-back", links=LINKS)
    check("1 get: prints a links: block, label: url, one a line", "links:\nGmail draft: " + GMAIL + "\nCanvas <b>&</b>: " + CANVAS in get(1), get(1))
    check("1 get: the brief view prints it too, and an item without the field prints no links: line", "links:" in _get_tool._fmt(json.loads(raw(1)) | {"gid": "a1"}, brief=True) and "links:" not in (item(2, mover="team-back", needs=["team-back"]) or get(2)), None)

    out = _wt_create._create(subject="[home] filed with links", description=DESC, project="projects/alpha", owner="home-front", next="team-back: build it", needs=["team-back"], links=LINKS)
    gid = (re.match(r"created (\w\d+)", out) or [0, ""])[1]
    check("1 create: stores the links as the metadata's links key", bool(gid) and rd(gid)["metadata"].get("links") == LINKS, (out[:200], gid))
    out = _wt_create._create(subject="[home] filed with a JSON string", description=DESC, project="projects/alpha", owner="home-front", next="team-back: build it", needs=["team-back"], links=json.dumps(LINKS[:1]))
    check("1 create: a JSON string of the list is accepted", rd((re.match(r"created (\w\d+)", out) or [0, ""])[1])["metadata"].get("links") == LINKS[:1], out[:200])
    out = _wt_create._create(subject="[home] filed with none", description=DESC, project="projects/alpha", owner="home-front", next="team-back: build it", needs=["team-back"])
    check("1 create: with no links the key is absent", "links" not in rd((re.match(r"created (\w\d+)", out) or [0, ""])[1])["metadata"], None)

    item(3, needs=["team-back"], mover="team-back")
    upd(3, links=LINKS)
    check("1 update: sets the links", mt(3).get("links") == LINKS, mt(3))
    upd(3, links=[{"label": "Only", "url": CANVAS}])
    check("1 update: a new list replaces the old one", mt(3).get("links") == [{"label": "Only", "url": CANVAS}], mt(3))
    upd(3, next="team-back: another step")
    check("1 update: a write that passes no links keeps them", mt(3).get("links") == [{"label": "Only", "url": CANVAS}], mt(3))
    upd(3, links=[])
    check("1 update: links=[] clears", "links" not in mt(3), mt(3))
    upd(3, links=LINKS); upd(3, links="none")
    check("1 update: links=\"none\" clears", "links" not in mt(3), mt(3))

    FIX = "links=[{"
    BAD = {"a scheme other than https": [{"label": "L", "url": "http://example.com/a"}], "a url with no scheme": [{"label": "L", "url": "example.com/a"}], "an empty label": [{"label": "  ", "url": CANVAS}],
           "a missing url": [{"label": "L"}], "a url with a space": [{"label": "L", "url": "https://example.com/a b"}], "a url over 500 characters": [{"label": "L", "url": "https://example.com/" + "a" * 500}],
           "a label over 40 characters": [{"label": "x" * 41, "url": CANVAS}], "a label with a line break": [{"label": "a\nb", "url": CANVAS}],
           "six links": [{"label": f"L{i}", "url": f"https://example.com/{i}"} for i in range(6)], "an entry that is no object": ["https://example.com/a"], "a value that is no list": {"label": "L", "url": CANVAS}}
    for what, bad in BAD.items():
        refused_nw(f"1 update: {what} is refused, the refusal names links and shows the form", 3, lambda bad=bad: upd(3, links=bad), "Refused", "links", FIX)
        refused(f"1 create: {what} is refused", lambda bad=bad: _wt_create._create(subject="[home] bad links", description=DESC, project="projects/alpha", owner="home-front", next="team-back: build it", needs=["team-back"], links=bad), "Refused", "links")
    refused("1 update: a bad value that is no JSON string is refused", lambda: upd(3, links="not json"), "links must be a list")
    G = "https://mail.google.com/mail/"
    for what, url in {"the API draft id (compose=r- in the query)": G + "u/0/?compose=r-123456789#inbox", "the API draft id (compose=r- in the fragment)": G + "u/0/#drafts?compose=r-123456789",
                      "the email address in the path": G + "u/me@example.com/#drafts/FMfcgzQbcGxyz", "the email address in the path, escaped": G + "u/me%40example.com/#all/FMfcgzQbcGxyz"}.items():
        refused_nw(f"1 update: a Gmail address with {what} is refused and names the working forms", 3, lambda url=url: upd(3, links=[{"label": "Gmail draft", "url": url}]),
                   "Refused", "links", "404", "https://mail.google.com/mail/?authuser=<email address>#drafts/<message id>", "#all/<thread id>")
    for what, url in {"authuser and #drafts": G + "?authuser=me@example.com#drafts/FMfcgzQbcGxyz", "authuser and #all": G + "?authuser=me%40example.com#all/FMfcgzQbcGxyz", "a numeric account index and #all": G + "u/0/#all/FMfcgzQbcGxyz",
                      "a numeric account index and #drafts": GMAIL, "a compose that is no draft id": G + "u/0/?compose=new#inbox", "another host that holds the same words": "https://example.com/mail/u/me@example.com/?compose=r-1"}.items():
        check(f"1 update: a Gmail address with {what} passes", upd(3, links=[{"label": "Gmail draft", "url": url}]) is not None and mt(3).get("links") == [{"label": "Gmail draft", "url": url}], mt(3))
    check("1 update: five links and a 40-character label pass", upd(3, links=[{"label": "x" * 40, "url": f"https://example.com/{i}"} for i in range(5)]) is not None and len(mt(3)["links"]) == 5, mt(3))
    try:
        upd(3, links=[{"label": "a", "url": "http://x"}, {"label": "", "url": CANVAS}]); check("1 update: two faults are both named", False)
    except Exception as e:
        check("1 update: two faults are both named", "link 1" in str(e) and "link 2" in str(e), str(e))
    item(4, status="completed", mover=None, outcome="done", reason="x")
    refused("1 update: a completed item takes none", lambda: upd(4, links=LINKS), "completed item keeps no links")
    item(5, needs=["team-back"], mover="team-back", links=LINKS)
    upd(5, status="completed", outcome="done", reason="finished", outcome_text="- finished", done=[1])
    check("1 close: a close drops the links", "links" not in mt(5), mt(5))

    item(30, needs=["decision"], ask=ASK, options=OPTS, mover="Oliver", then="team-back", links=LINKS)
    upd(30, clear_ask=True)
    check("1 clear_ask: clearing the ask clears its links with it", "ask" not in mt(30) and "links" not in mt(30), mt(30))

    # ================================================================ 3. the ask's bookkeeping
    M = {"needs": ["decision"], "ask": ASK, "options": OPTS}
    check("3 ref: an item without links keeps the reference it had before the field (the base's value for this fixture)",
          _ask_ref.ref_of({**M, "draft": "d", "options": [{"label": "A", "line": "a", "recommended": True}], "ask": "Decide: x"}, "") == "5899121e20e1d72359f1a568a8b94b71", None)
    check("3 ref: links, their order and a label each change the reference; an empty list is none", len({_ask_ref.ref_of(M, ""), _ask_ref.ref_of({**M, "links": LINKS}, ""), _ask_ref.ref_of({**M, "links": LINKS[::-1]}, ""),
          _ask_ref.ref_of({**M, "links": [{**LINKS[0], "label": "Other"}, LINKS[1]]}, "")}) == 4 and _ask_ref.ref_of({**M, "links": []}, "") == _ask_ref.ref_of(M, ""), None)
    _askl_ = __import__("stackshot.model.ask_leaves", fromlist=["x"])
    check("3 fields_changed: links count with the draft and the options", _askl_.fields_changed({**M, "links": LINKS}, M) == ["links"]
          and _askl_.fields_changed({**M, "links": LINKS}, {**M, "links": LINKS}) == [] and _askl_.fields_changed(M, {**M, "links": []}) == [] and _askl_.fields_changed({**M, "links": LINKS, "draft": "x"}, M) == ["draft", "links"], None)
    item(6, needs=["team-back"], mover="team-back", next="team-back: build the strip")
    upd(6, ask=ASK, needs=["decision"], options=OPTS, then="team-back")      # written through the tool, so the server's own step line for the decision is on the item as it is on a real one
    ref_before = ui_render.question_ref(rd(6) | {"gid": "a6"})
    steps6 = lambda k: [(x["text"], x["status"]) for x in _steps.view(mt(k))]
    before6 = (mt(6).get("next"), steps6(6), mt(6).get("mover"), mt(6).get("needs"))
    out = _wt_update.stackshot_update(item_id="a6", sender="home-front", links=LINKS)
    check("3 update: links added to a standing ask that had none leave the ask where it is, with no 'taken off' line and no reply about it",
          "took the ask off" not in out and "changed its links" not in out and mt(6).get("ask") == ASK and mt(6).get("options") == OPTS and mt(6).get("links") == LINKS, out[-700:])
    check("3 update: ...`decision` stays in needs, he stays the mover and his step keeps its place and number (the next lines and the checklist are as they were)",
          "decision" in mt(6).get("needs", []) and (mt(6).get("next"), steps6(6), mt(6).get("mover"), mt(6).get("needs")) == before6
          and not any("taken off" in str(x) for x in ((mt(6).get("stall") or {}).get("log") or [])) and "ask_left" not in mt(6), (mt(6), before6))
    check("3 update: ...and the ask-edited audit finds nothing on it (the real item: ask, options, record, then links only)", AC.check_ask_edited(mt(6)) == "" and mt(6)["ask_rec"]["fields_at"] > mt(6)["ask_rec"]["at"], mt(6).get("ask_rec"))
    check("3 update: ...and the stale-page audit still sees the added link (fields_at is stamped, later than the ask's own time)", "fields_at" in mt(6).get("ask_rec", {}), mt(6).get("ask_rec"))
    for what, first, second, want in (
            ("replaced", LINKS[:1], LINKS[1:], "this write changed its links"),
            ("removed", LINKS, [], "this write changed its links"),
            ("replaced by a longer list that keeps the first", LINKS[:1], LINKS, "this write changed its links")):
        k = {"replaced": 60, "removed": 61, "replaced by a longer list that keeps the first": 62}[what]
        item(k, needs=["decision"], ask=ASK, options=OPTS, mover="Oliver", then="team-back", links=first, next="Oliver: pick the strip\nteam-back: build the strip")
        out = _wt_update.stackshot_update(item_id=f"a{k}", sender="home-front", links=second)
        check(f"3 update: links {what} on a standing ask still take it off his move in the same call", want in out and "ask" not in mt(k) and "decision" not in mt(k).get("needs", []) and mt(k).get("mover") != "Oliver", (out[-500:], mt(k)))
    item(63, needs=["decision"], ask=ASK, options=OPTS, mover="Oliver", then="team-back")
    out = _wt_update.stackshot_update(item_id="a63", sender="home-front", links=LINKS, ask=ASK.replace("strip", "bar"), options=OPTS)
    check("3 update: links added together with changed ask text keep the item on his move through the fresh ask (the ask is the new text, the links are stored)", mt(63).get("ask") == ASK.replace("strip", "bar") and mt(63).get("links") == LINKS and "decision" in mt(63).get("needs", []), (out[-500:], mt(63)))
    item(64, needs=["decision"], ask=ASK, options=OPTS, mover="Oliver", then="team-back")
    out = _wt_update.stackshot_update(item_id="a64", sender="home-front", links=LINKS, draft="the text to paste")
    check("3 update: links added together with a changed draft still take it off his move", "this write changed its draft" in out and "ask" not in mt(64), (out[-500:], mt(64)))
    item(65, needs=["decision"], ask=ASK, options=OPTS, mover="Oliver", then="team-back")
    out = _wt_update.stackshot_update(item_id="a65", sender="home-front", links=LINKS, options=OPTS[:1] + [{"label": "Later", "line": "Oliver decides next week.", "recommended": False}])
    check("3 update: links added together with changed options still take it off his move", "ask" not in mt(65) and "decision" not in mt(65).get("needs", []), (out[-500:], mt(65)))
    check("3 moves_ask: only links added to an ask that had none are left out of what moves it", _askl_.moves_ask({**M, "links": LINKS}, M) == [] and _askl_.moves_ask({**M, "links": LINKS}, {**M, "links": []}) == []
          and _askl_.moves_ask({**M, "links": LINKS}, {**M, "links": LINKS[:1]}) == ["links"] and _askl_.moves_ask(M, {**M, "links": LINKS}) == ["links"] and _askl_.moves_ask({**M, "links": LINKS, "draft": "x"}, M) == ["draft"], None)
    item(8, needs=["decision"], ask=ASK, options=OPTS, mover="Oliver", then="team-back", links=LINKS)
    check("3 form: a form drawn before the links changed carries another reference than the card as it stands now", ref_before != ui_render.question_ref(rd(8) | {"gid": "a8"}), None)
    a8 = json.loads(raw(8)); a8["metadata"].pop("links")
    check("3 form: ...and the reference of the same card without links is the one it had", ref_before == ui_render.question_ref(a8 | {"gid": "a8"}), None)
    check("3 close: states.CLOSE_EXTRA lists links (a close drops them with the ask)", "links" in _states.CLOSE_EXTRA, None)

    # ================================================================ 2. the drawing
    item(10, needs=["decision"], ask=ASK, options=OPTS, mover="Oliver", then="team-back", links=LINKS, draft="Gmail draft: " + GMAIL + "\nhello")
    item(11, needs=["decision"], ask=ASK, options=OPTS, mover="Oliver", then="team-back")
    item(12, needs=["decision"], ask=ASK, options=OPTS, mover="Oliver", then="team-back", links=[{"label": "Mockup", "url": ART}, {"label": "Canvas", "url": CANVAS}], desc=f"- Look at [the mockup]({ART})\n- Done when picked")
    item(13, needs=["decision"], ask=ASK, options=OPTS, mover="Oliver", then="team-back", desc=f"- Look at [the mockup]({ART})\n- Done when picked")
    item(14, status="completed", mover=None, links=LINKS, outcome="done", reason="x")
    item(15, mover="team-back", needs=["team-back"], links=LINKS)
    b = ui_render.Board(f"{tmp}/store")
    ym = {r["gid"]: (r, m) for r, m in b.home_pairs()[home.YOUR_MOVE]}
    check("2 fixture: the decisions are on his move", all(f"a{i}" in ym for i in (10, 11, 12, 13)), sorted(ym))
    EXPECT = [(GMAIL, "Gmail draft ↗"), (CANVAS, "Canvas &lt;b&gt;&amp;&lt;/b&gt; ↗")]

    row = b.home_row(*ym["a10"], home.YOUR_MOVE)
    q = re.search(r'<span class="hnext hq">(.*?)(?:<div class="draft|</span></div>)', row, re.S)
    got = re.findall(r'<a class="reflink" href="([^"]*)" target="_blank" rel="noopener">(.*?)</a>', row)
    check("2 home: exactly one chip per link, in the stored order, the label escaped", got == EXPECT and row.count('class="reflink"') == 2, got)
    check("2 home: the chips sit in the question's own span (beside the ask) and not in the draft box", bool(q) and q.group(1).count('class="reflink"') == 2 and 'class="reflinks"' in q.group(1) and q.group(1).index("which strip to build") < q.group(1).index('class="reflinks"')
          and 'class="reflink"' not in "".join(re.findall(r'<div class="draft.*?</div>', row, re.S)), row[:900])
    check("2 home: the label's markup is only text", "<b>&</b>" not in row, None)
    check("2 home: an item with no links draws no reflinks markup", 'class="reflink' not in b.home_row(*ym["a11"], home.YOUR_MOVE), None)
    CSSB = b._css()
    check("2 home: the chip's style is in the page: at least 32px high on touch, no colour of its own so it takes the link's accent", "a.reflink{" in CSSB and "@media(pointer:coarse){a.reflink{min-height:32px" in CSSB and "color:" not in CSSB.split("a.reflink{")[1].split("}")[0], None)

    pg = b.item_html("a10", answer=BOX)
    blk = re.search(r'<div class="iask"><b>Ask</b><dl>(.*?)</dl>', pg, re.S)
    check("2 page: the Ask block's Decide part carries exactly one chip per link", bool(blk) and re.search(r"<dt>Decide</dt><dd>.*?</dd><dt>Recommend</dt>", blk.group(1), re.S) is not None
          and re.findall(r'<a class="reflink" href="([^"]*)" target="_blank" rel="noopener">(.*?)</a>', re.search(r"<dt>Decide</dt><dd>(.*?)</dd>", blk.group(1), re.S).group(1)) == EXPECT and pg.count('class="reflink"') == 2, blk.group(1)[:600] if blk else pg[:300])
    check("2 page: …none inside the draft box, which keeps its text as written", 'class="reflink"' not in "".join(re.findall(r'<div class="draft.*?</pre>', pg, re.S)) and "Gmail draft: " + GMAIL in html.unescape(pg), None)
    check("2 page: an item with no links, and a completed one, draw none", 'class="reflink' not in b.item_html("a11", answer=BOX) and 'class="reflink' not in b.item_html("a14", answer=BOX) and 'class="reflink' not in b.item_html("a15", answer=BOX), None)

    art, _subj = ui_brief.article(b, "a10", BOX)
    check("2 brief: exactly one chip per link beside the ask, none in the draft", art.count('class="reflink"') == 2 and re.findall(r'<a class="reflink" href="([^"]*)" target="_blank" rel="noopener">(.*?)</a>', art) == EXPECT
          and 'class="reflink"' not in "".join(re.findall(r'<div class="draft.*?</pre>', art, re.S)) and art.index("which strip to build") < art.index('class="reflinks"'), art[:900])
    check("2 brief: an item with no links draws none", 'class="reflink' not in ui_brief.article(b, "a11", BOX)[0], None)
    written = "Question: which strip?\nRecommendation: A."
    item(16, needs=["decision"], ask=ASK, options=OPTS, mover="Oliver", then="team-back", links=LINKS, brief=written)
    art16 = ui_brief.article(ui_render.Board(f"{tmp}/store"), "a16", BOX)[0]
    check("2 brief: with the item's own brief the ask's Decide text is the one question, the brief's own Question line is not drawn, and the links sit beside it, once each", art16.count('class="reflink"') == 2 and "which strip?" not in art16
          and re.search(r'<p class="bq nq"><span>which strip to build.*?class="reflinks".*?</span></p>', art16, re.S) is not None, art16[:900])

    # the mockup chip and the typed one are one chip
    row12 = b.home_row(*ym["a12"], home.YOUR_MOVE)
    check("2 mockup: a link that is the mockup shows only the typed chip, no Mockup ↗ beside it", 'class="mockup"' not in row12 and row12.count('class="reflink"') == 2 and f'href="{ART}"' in row12, row12[:900])
    pg12 = b.item_html("a12", answer=BOX)
    check("2 mockup: …on the item page too", 'class="mockup"' not in pg12 and pg12.count('class="reflink"') == 2, None)
    row13 = b.home_row(*ym["a13"], home.YOUR_MOVE)
    check("2 mockup: an item with the mockup in its text and no typed link keeps its Mockup ↗ chip as before", 'class="mockup"' in row13 and 'class="reflink' not in row13, row13[:600])

    # an item with no links is drawn as it was: the one link-free markup differs from a plain one only by the style
    check("2 page: the new markup appears only with links (a page of an item without them carries no reflinks element)", 'class="reflinks"' not in b.item_html("a11", answer=BOX), None)

    # ================================================================ 7. the other clients
    # the Slack and mail notices, the For you rows and the search read an item's ask and title, never its draft or its other fields: nothing else builds a card.
    src = "".join(p.read_text(encoding="utf-8") for p in pathlib.Path(STACK, "stackshot").rglob("*.py") if "/web/ui/" not in str(p) and p.name not in ("draft.py", "ref_links.py"))
    check("7 clients: no module outside the web UI draws or sends a draft beside the ask (nothing to add the links to)", "mockup_link" not in src, None)

    # ================================================================ 6. the tool text
    snap = json.loads(pathlib.Path(STACK, "tests/tool_text.snapshot.json").read_text(encoding="utf-8"))["tools"]
    check("6 text: create and update take links (the snapshot and the functions)", "links" in snap["create"]["parameters"] and "links" in snap["update"]["parameters"]
          and "links" in inspect.signature(_wt_create.stackshot_create).parameters and "links" in inspect.signature(_wt_update.stackshot_update).parameters, None)
    for tool in ("create", "update"):
        d = snap[tool]["description"]
        check(f"6 text: {tool} teaches links beside the ask and never inside the draft", "links=[{label, url}], never inside the draft text" in d and "clickable chips beside the ask" in d and "The paste box holds only text to paste" in d, d[:100])
        check(f"6 text: {tool}'s links parameter says the form", "https" in snap[tool]["parameters"]["links"]["description"] and "links=[]" in snap[tool]["parameters"]["links"]["description"], None)
    check("6 text: get's lines carry the links: label", "links:" in snap["get"]["labels"], snap["get"]["labels"])
    _ASK_TEXT, _ASK_NON = _wt_update._ASK_TEXT_PARAMS, _wt_update._ASK_NONTEXT_PARAMS
    check("6 text: update's parameter lists place links (a text parameter)", "links" in _ASK_TEXT and "links" not in _ASK_NON, None)

    import shutil; shutil.rmtree(tmp, ignore_errors=True)
    print(("ok" if not fails else "FAILED") + f": ref links scenario, {len(ran)} checks" + (f", {len(fails)} failed" if fails else "")); sys.stdout.flush(); os._exit(1 if fails else 0)


def part_test_flag():
    """Scenario test for the `test` flag of an item (create's `test` parameter, metadata.test, core/store.is_test) — fixture data, no live store, no network.

An item a proof or a live check makes is created with test=true. It still exists and is read by its id, and `client.py get test-items` lists it; no list a person reads shows it. Each reader class
is proved with a normal item beside it (the normal item is present, and unchanged by the flag's existence):

  1  create         test=true stores metadata.test; no parameter stores nothing; an update keeps the flag and has no parameter to change it; the question route files a test item too
  2  home           the home page's lists and header counts (the two board renderers), Your move, `get your-move` and `get items` leave it out
  3  brief, board.md  the brief tool's full list and the board's markdown leave it out
  4  For you, Landed  a save makes no For you row and no Landed record for it (a normal one makes both); the due-date pass makes no row for it
  5  Slack          the urgent post of a due decision goes out for the normal item only
  6  audit, store   the audit's loaders (next_report.load_all, wait_loops.read_raw), the anchors' item list, a project's open-item count, the GitHub move and the store's file list leave it out; the explicit list and the read by id still have it
  7  GitHub         the save of a test item queues no mirror job

    tests/run-suite item_marks        -> exit 0 / 1"""
    import datetime as dt, inspect, json, os, pathlib, re, sys, time, logging
    SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
    import _scratch, _instance, _stored_roles
    tmp = _scratch.mkdtemp(prefix="testflag-"); T = pathlib.Path(tmp)
    toml = _instance.apply(_instance.base_toml())
    toml = toml.replace('session_links = "~/.local/state/salamander/fleet"', 'session_links = ""', 1); assert 'session_links = ""' in toml   # never the host's fleet store
    for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"),
                     ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"), ("project_touch", f"{tmp}/touch"), ("rules", f"{tmp}/RULES.md"), ("timezone", "Asia/Dubai")):
        toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
    toml, n = re.subn(r'(?m)^prefixes = .*$', 'prefixes = ["[work] ", "[home] "]', toml); assert n == 1
    toml, n = re.subn(r'(?m)^transcripts = .*$', f'transcripts = ["{tmp}/transcripts"]', toml); assert n == 1   # never the host's transcripts
    (T / "stackshot.toml").write_text(toml, encoding="utf-8")
    (T / "RULES.md").write_text("# rules\n\n" + "- a rule the connector serves, long enough to count as a rulebook.\n" * 20, encoding="utf-8")
    os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off", STACKSHOT_FLEET_DIR=f"{tmp}/fleet"); os.environ.pop("STACKSHOT_URL", None)
    for d in ("store/s", "fleet/a", "state/anchor-hub", "state/site", "brain/projects"): (T / d).mkdir(parents=True)
    MAIN, BUILD = "home-delta-main", "home-delta-builder"
    U = {n: f"00000000-0000-4000-8000-00000000000{i}" for i, n in enumerate((MAIN, BUILD), 1)}
    (T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "testbox", "claude": "1.0.0"}))
    (T / "fleet/a/sessions.json").write_text(json.dumps({u: {"name": n, "machine": "a", "url": "", "seen": "x"} for n, u in U.items()}))
    page = lambda **kw: {"title": "T", "name": "T", "org": "home", "tags": [], "type": "project", "session": "", "status": "active", "board": [], "board_open": 0, **kw}
    (T / "store/projects.json").write_text(json.dumps({"pages": {"projects/delta": page(title="Delta", name="Delta", agents={MAIN: "talks to the owner about the delta project", BUILD: "builds it"},
                                                                                           back_agents={BUILD: "builds it"})}}))
    _stored_roles.backfill(T / "store")
    (T / "store/next-id").write_text("40"); (T / "store/anchors.json").write_text("{}")
    sys.path.insert(0, STACK); logging.disable(logging.INFO)
    fails = []; ran = []
    def check(name, cond, got=None):
        ran.append(name)
        if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:900]}" if got is not None else ""))
    def rd(g):
        g = str(g)
        return json.loads((T / f"store/{g[0]}/{g[1:]}.json").read_text())

    from stackshot.web import server
    from stackshot.core import config as _cfg, instance as _core_instance, store as cstore
    from stackshot.core import members as _own_members
    from stackshot.github import ghsync as _gh
    from stackshot.service import client_reads as client_reads_svc, foryou as fy, foryou_events as fyev, landed as ld, question as _question_svc
    from stackshot.web import publish as _web_publish, page_debts as _web_page_debts, render as rmod
    from stackshot.web.ui import render as uirender
    from stackshot.web.tools import anchors as _wt_anchors, route as _wt_route, create as _wt_create, update as _wt_update, complete as _wt_complete, brief as _wt_brief, get as _wt_get
    from stackshot.service import telling
    from stackshot.anchors import anchors as _anc
    from stackshot.audit import wait_loops as _wl
    from stackshot.tools import next_report as _nr
    _web_publish._publish = _wt_anchors._publish = _wt_route._publish = lambda: None
    _web_page_debts._owing_note = lambda debtor: ""
    telling.tell_woken = lambda *a, **k: None
    jobs = []                                                   # the GitHub mirror's jobs: recorded, never queued
    class _MirrorOn:
        """The save's view of the GitHub module with the mirror on: every call goes to the real module, except that a change is recorded instead of queued."""
        enabled = staticmethod(lambda: True)
        on_change = staticmethod(lambda gid, before, after, background=False: jobs.append(gid))
        def __getattr__(self, name): return getattr(_gh, name)
    from stackshot.service import writes as _writes
    _writes._gh = _MirrorOn()
    posted = []                                                 # the Slack posts of urgent rows: recorded, never sent
    fyev._foryou_slack = lambda row: posted.append(str(row.get("gid") or row.get("item") or row))
    DESC = "- Goal: A thing\n- It lives here\n- Done when done"
    OWNER = _own_members.first_name()
    TODAY = dt.datetime.now(_cfg.tz()).date().isoformat()
    ASK = "Decide: whether to ship the export · Recommend: Yes · Stakes: a week · By: no date"

    def mk(**kw):
        base = dict(subject="[home] a thing", description=DESC, project="projects/delta", sender=BUILD, mover=BUILD, next=f"{BUILD}: build it")
        base.update(kw)
        r = _wt_create.stackshot_create(**base)
        assert r.startswith("created"), r
        return gid_of(r.split()[1])
    def gid_of(token): return token if not token.startswith("board#") else cstore.LETTER + token.split("#")[-1]
    def num(g): return g[1:]
    def shown(g): return _gh.shown(g)
    def has(text, g): return re.search(rf"{re.escape(shown(g))}(?!\d)", text) is not None

    # ---- fixtures: a normal and a test item of each kind, made through the tool
    ND = mk(subject="[home] normal decision", mover="", next="", needs=["decision"], ask=ASK, then=BUILD, due=TODAY)
    NA = mk(subject="[home] normal agent work")
    TD = mk(subject="[home] test decision", mover="", next="", needs=["decision"], ask=ASK, then=BUILD, due=TODAY, test=True)
    TA = mk(subject="[home] test agent work", test=True)

    # ---- 1. create
    check("1 test=true is stored with the item", rd(TD)["metadata"].get("test") is True and rd(TA)["metadata"].get("test") is True, rd(TA)["metadata"])
    check("1 …no parameter stores nothing: a normal item has no such key", "test" not in rd(ND)["metadata"] and "test" not in rd(NA)["metadata"], rd(NA)["metadata"])
    check("1 …test=false is the same as none", "test" not in rd(mk(subject="[home] explicit false", test=False))["metadata"])
    _wt_update.stackshot_update(item_id=TA, sender=BUILD, priority="p2")
    check("1 an update keeps the flag, and the update tool has no parameter to change it", rd(TA)["metadata"].get("test") is True and "test" not in inspect.signature(_wt_update.stackshot_update).parameters)
    check("1 the create tool and its text carry the parameter", "test" in inspect.signature(_wt_create.stackshot_create).parameters)
    st, body = _question_svc._question("a", {"project": "projects/delta", "ask": ASK, "text": "Should the export ship?", "subject": "[home] test question", "request_id": "q-1", "sender": "proof", "test": True})
    QT = gid_of(body["item"]) if st == 200 else ""
    st2, body2 = _question_svc._question("a", {"project": "projects/delta", "ask": ASK, "text": "Should the export ship?", "subject": "[home] normal question", "request_id": "q-2", "sender": "proof"})
    QN = gid_of(body2["item"]) if st2 == 200 else ""
    check("1 the question route files a test item with test, and a normal one without", st == 200 and rd(QT)["metadata"].get("test") is True and st2 == 200 and "test" not in rd(QN)["metadata"], (st, body, st2, body2))

    # ---- 2. the home lists and counts
    SUBJ_T = ("test decision", "test agent work", "test question")
    SUBJ_N = ("normal decision", "normal agent work", "normal question")
    for name, Board in (("ui", uirender.Board), ("web", rmod.Board)):
        b = Board(str(T / "store"))
        gids = {r["gid"] for r in b.rows} if hasattr(b, "rows") else set()
        check(f"2 the {name} board's rows hold the normal items and no test item", {ND, NA, QN} <= gids and not ({TD, TA, QT} & gids), sorted(gids))
        pairs = b.home_pairs()
        lists = {k: {r["gid"] for r, _m in v} for k, v in pairs.items()}
        check(f"2 the {name} board's three home lists hold the normal items and no test item", {ND, QN} <= lists["your-move"] and NA in lists["agents"]
              and not ({TD, TA, QT} & set().union(*lists.values())), lists)
    html = uirender.Board(str(T / "store")).html()
    check("2 the home page shows the normal items' subjects and no test item's", all(s in html for s in SUBJ_N) and not any(s in html for s in SUBJ_T))
    CARD = r'<a class="hcard[^"]*" href="([^"]+)"[^>]*><b>(\d+)</b>'
    cards = re.findall(CARD, html)
    counts = {h: int(n) for h, n in cards}
    import shutil
    shutil.copytree(T / "store", T / "store_normal"); shutil.rmtree(T / "store_normal/.git", ignore_errors=True)
    for g in (TD, TA, QT): (T / f"store_normal/{g[0]}/{num(g)}.json").unlink()
    cards_n = re.findall(CARD, uirender.Board(str(T / "store_normal")).html())
    check("2 the header counts equal those of a board that holds the normal items alone", cards == cards_n and counts.get("#your-move") == 2, (cards, cards_n))
    st, _ct, jbody = client_reads_svc._client_get("your-move", {})
    ym = json.dumps(json.loads(jbody)["items"])
    check("2 `get your-move` has the normal decision and not the test one", st == 200 and has(ym, ND) and not has(ym, TD), ym[:300])
    st, _ct, jbody = client_reads_svc._client_get("items", {"key": BUILD})
    it = json.dumps(json.loads(jbody)["items"])
    check("2 `get items` for the mover has the normal item and not the test one", st == 200 and has(it, NA) and not has(it, TA) and not has(it, TD), it[:300])

    # ---- 3. the brief and board.md
    brief = _wt_brief.stackshot_brief()
    check("3 the brief lists the normal item in full and no test item", "normal agent work" in brief and "test agent work" not in brief and "test decision" not in brief, brief[:400])
    md = uirender.Board(str(T / "store")).markdown()
    md2 = rmod.Board(str(T / "store")).markdown()
    check("3 board.md (both renderers) lists the normal items and no test item", all("normal decision" in m and "test decision" not in m and "test agent work" not in m for m in (md, md2)), (md[:300], md2[:300]))

    # ---- 4. For you and Landed
    rows = json.dumps(fy.payload()["rows"])
    check("4 the For you list has the normal decision's row and none for the test decision", has(rows, ND) and not has(rows, TD), rows[:400])
    before = {r["gid"] for r in ld.records()}
    _wt_complete.stackshot_complete(NA, outcome="done", reason="proved", description="- Goal: The thing works and is in use", sender=BUILD)
    _wt_complete.stackshot_complete(TA, outcome="done", reason="proved", description="- Goal: The thing works and is in use", sender=BUILD)
    landed = {r["gid"] for r in ld.records()} - before
    check("4 a close by an agent lands the normal item and not the test item", landed == {NA}, landed)
    fyev._FORYOU_LAST[0] = 0.0
    made_rows = fyev._foryou_tick(time.time())
    rows = json.dumps(fy.payload()["rows"])
    check("4 the due-date pass made a due row for the normal decision and none for the test one", ND in made_rows and TD not in made_rows and QT not in made_rows, (made_rows, rows[:300]))

    # ---- 5. Slack
    check("5 the urgent post went out for the normal decision alone", posted.count(ND) + posted.count(shown(ND)) >= 1 and not any(TD in str(p) or shown(TD) in str(p) for p in posted), posted)
    posted.clear()
    from stackshot.service import store as _svcstore
    it_t = _svcstore._load(TD); it_n = _svcstore._load(ND)
    check("5 an urgent row for a test item is refused at its source, and a normal one is made and posted", fyev._foryou_make(TD, it_t, "due", "due today", "x-t", urgent=True) is None and posted == []
          and fyev._foryou_make(ND, it_n, "due", "due today", "x-n", urgent=True) is not None and len(posted) == 1, posted)

    # ---- 6. the audit's loaders, the store's list, the explicit list, the read by id
    store = T / "store"
    loaded = _nr.load_all(store)
    check("6 the audit's loader (next_report.load_all) has the normal items and no test item", {ND, NA} <= set(loaded) and not ({TD, TA, QT} & set(loaded)), sorted(loaded))
    raw, _by = _wl.read_raw(store)
    check("6 the wait-loop pass's read has the normal items and no test item", {ND, NA} <= set(raw) and not ({TD, TA, QT} & set(raw)), sorted(raw))
    check("6 the anchors' item list leaves the test items out", {ND, NA} <= {t["gid"] for t in _anc.items()} and not ({TD, TA, QT} & {t["gid"] for t in _anc.items()}))
    from stackshot.projects import project_archive as _pa
    open_n = set(_pa.open_items("projects/delta"))
    check("6 a project's open-item count (the archive check) leaves the test items out", {ND, QN} <= open_n and not ({TD, TA, QT} & open_n), sorted(open_n))
    from stackshot.github import ghsync as _ghs
    moved = {g for g, _p, _it in _ghs.open_items(store)}
    check("6 the move onto GitHub leaves the test items out", {ND, QN} <= moved and not ({TD, TA, QT} & moved), sorted(moved))
    files = {g for g, _p in cstore._item_files()}; files_all = {g for g, _p in cstore._item_files(test=True)}
    check("6 the store's file list leaves them out unless asked, and the id counter asks", {ND, NA} <= files and not ({TD, TA, QT} & files) and {TD, TA, QT, ND, NA} <= files_all)
    st, _ct, jbody = client_reads_svc._client_get("test-items", {})
    listed = json.loads(jbody)["items"]
    check("6 `get test-items` lists the test items (open or closed) and no normal item", st == 200 and {i["shown"] for i in listed} == {shown(TD), shown(TA), shown(QT)}, listed)
    check("6 a test item is still read by its id (the get tool, and the stored record)", "test decision" in _wt_get.stackshot_get(shown(TD)) and client_reads_svc._client_get("item-record", {"key": shown(TD)})[0] == 200)

    # ---- 7. the GitHub mirror
    check("7 the save of a normal item queued a mirror job and a test item's queued none", NA in jobs and ND in jobs and not ({TD, TA, QT} & set(jobs)), jobs)

    print(f"{len(ran) - len(fails)}/{len(ran)} checks passed")
    sys.exit(1 if fails else 0)


def part_then_stands():
    """Scenario test for: `then` stands only while the user moves the item — fixture data, no live store, no network, no server socket.

`then` is the session that takes an item after the user's answer or step. A write stores it only while the user is the alive mover (or the picker of a waiting item); anywhere else it is data nobody reads,
so the write drops it and the reply says so ("then dropped: it stands only while <the user> moves the item; to hand it on, set mover=<session>"), never a refusal. A stored `then` that is no longer
read is dropped by the next save of that item, on any path. `clear_then` and then="none" clear it as before. A waiting item whose picker is an agent keeps the agent as its `mover`, so the wake and the
`after` release find it with no stored `then`. Covered:

  1  model           stray_then and settle's third result ({"then": ""}) for an alive agent mover, a user mover, a wait an agent picks up and a wait the user picks up
  2  create          an agent's item drops `then` with the note; the user's item (a decision) keeps it
  3  update          an update on an agent's item drops `then` (named alone, or beside a mover the write sets) with the note
  4  the user's step  a write that gives the user a step or a decision keeps `then`; a write that moves the item off the user drops it
  5  user picker     a waiting item the user picks up keeps `then` through a save, and the wake's turn to the user hands it on (turn_to_owner)
  6  agent picker    a waiting item an agent picks up drops it
  7  no stored then  the wake pass, the watchers' time wait and the `after` release find the agent with no stored `then`
  8  clears          clear_then and then="none" still clear it
  9  notice words    then_part names `, then <agent>` beside the user and `, mover <agent>` for an agent that picks a wait up, and never the notice's own recipient
  10 edges           [model] guards = false, a hand-back that drops nothing, a filing-only write, the wake notice's recipient, the retired [model] watchers key

    tests/run-suite item_marks        → exit 0 / 1"""
    import json, logging, os, pathlib, re, sys, time
    SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
    import _scratch, _instance, _stored_roles
    sys.path.insert(0, STACK)
    tmp = _scratch.mkdtemp(prefix="thenstands-"); T = pathlib.Path(tmp)
    toml = _instance.apply(pathlib.Path(STACK, "stackshot.example.toml").read_text(encoding="utf-8"), owner=True)
    toml = toml.replace('session_links = "~/.local/state/salamander/fleet"', 'session_links = ""', 1); assert 'session_links = ""' in toml
    for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"),
                     ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"), ("project_touch", f"{tmp}/touch"), ("rules", f"{tmp}/RULES.md"), ("timezone", "Asia/Dubai")):
        toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
    toml, n = re.subn(r'(?m)^prefixes = .*$', 'prefixes = ["[zed] "]', toml); assert n == 1
    toml, n = re.subn(r'(?m)^transcripts = .*$', f'transcripts = ["{tmp}/no-such-root", "{tmp}/transcripts"]', toml); assert n == 1   # never the host's transcripts
    toml, n = re.subn(r"(?m)^require_marks = true", "require_marks = false", toml); assert n == 1
    toml, n = re.subn(r'(?m)^(\[audit\][^\n]*\n)enabled = false', r'\g<1>enabled = true', toml); assert n == 1
    (T / "stackshot.toml").write_text(toml, encoding="utf-8")
    (T / "RULES.md").write_text("# rules\n\n" + "- a rule the connector serves, long enough to count as a rulebook.\n" * 20, encoding="utf-8")
    (T / "home/.claude/sessions").mkdir(parents=True)
    os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off", HOME=str(T / "home"), STACKSHOT_FLEET_DIR=f"{tmp}/fleet"); os.environ.pop("STACKSHOT_URL", None)
    for d in ("store/a", "store/g", "fleet/a", "brain/projects", "transcripts/-zed"): (T / d).mkdir(parents=True)
    NAMES = ("zed-stew", "zed-back", "zed-helper", "zed-front")
    U = {n: f"00000000-0000-4000-8000-00000000000{i}" for i, n in enumerate(NAMES, 1)}
    now0 = time.time()
    DAY = 86400.0
    (T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "testbox", "claude": "1.0.0"}))
    (T / "fleet/a/sessions.json").write_text(json.dumps({u: {"name": n, "machine": "a"} for n, u in U.items()}))
    (T / "store/projects.json").write_text(json.dumps({"pages": {"projects/zedwork": {"title": "Zedwork", "name": "Zedwork", "org": "zed", "tags": [], "type": "project",
                                                                                       "session": "zed-stew", "status": "active", "board": [], "board_open": 0,
                                                                                       "agents": {"zed-front": "the front", "zed-back": "the back", "zed-helper": "the helper"},
                                                                                       "back_agents": {"zed-back": "the back", "zed-helper": "the helper"}}}}))
    _stored_roles.backfill(T / "store")
    (T / "brain/projects/zedwork.md").write_text("---\ntitle: Zedwork\ndisplay-name: zed-stew\nagents:\n  zed-front: the front\n  background:\n    zed-back: the back\n    zed-helper: the helper\n---\n\n# Zedwork\n")
    (T / "store/next-id").write_text("900"); (T / "store/anchors.json").write_text("{}")
    DESC = "- A thing\n- It lives here\n- Done when done"
    def item(i, status="open", subject=None, store="a", **meta):
        su = now0 - 10 * DAY
        (T / f"store/{store}/{i}.json").write_text(json.dumps({"id": str(i), "subject": subject or f"[zed] item {i}", "description": DESC, "status": status,
                                                                 "updated": su, "state_updated": su, "confirmed": su,
                                                                 "metadata": {"owner": U["zed-front"], "project": "projects/zedwork", "next": "zed-back: do the thing", **meta}}))
    def rd(i, store="a"): return json.loads((T / f"store/{store}/{i}.json").read_text())
    def mt(i, store="a"): return rd(i, store)["metadata"]
    fails = []; ran = []
    def check(name, cond, got=None):
        ran.append(name)
        if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:900]}" if got is not None else ""))
    logging.disable(logging.INFO)
    from stackshot.web import server; from stackshot.web.tools import anchors as _wt_anchors; from stackshot.web.tools import route as _wt_route; from stackshot.web.tools import create as _wt_create; from stackshot.web.tools import update as _wt_update; from stackshot.model import model; from stackshot.waits import waiting, watchers as wk
    from stackshot.model import cold_call as cold
    from stackshot.model import holders as _holders
    from stackshot.model import migration as M
    from stackshot.audit import audit_run as AR
    from stackshot.core import config as _cfg
    from stackshot.service import store as _service_store
    from stackshot.service import update as _update_svc
    from stackshot.service import migrations as migsvc
    from stackshot.service import watching as watching_svc
    from stackshot.service import wakes as wakes_svc
    from stackshot.service import event_waits as evwaits_svc
    from stackshot.service import telling
    from stackshot.service import answer_handover as handover_svc
    from stackshot.service import wait_gates as wait_gates_svc, released as released_svc
    from stackshot.service import wait_fixes as _wait_fixes_svc
    from stackshot.fleet import liveness as LV
    from stackshot.web import home
    from stackshot.web import publish as _web_publish
    from stackshot.web import page_debts as _web_page_debts
    _web_publish._publish = _wt_anchors._publish = _wt_route._publish = lambda: None
    _web_page_debts._owing_note = lambda debtor: ""
    SENT = []
    telling.tell_woken = lambda gid, owner, note, tag="wake": SENT.append((gid, owner, note, tag))
    telling.front_sender = lambda who: False
    released_svc._own_repo = lambda: "acme/widgets"
    wait_gates_svc._evwait_preread = lambda kind, phrase: None
    evwaits_svc.evw_boxes = lambda: {}
    LV.puller_online = lambda rec: bool(rec)
    (T / "state").mkdir(parents=True, exist_ok=True); (T / "state/waiting.json").write_text(json.dumps({"baseline": now0 - 100 * DAY, "seen": {}, "reported": []}))
    CFG = _cfg.CFG.setdefault("model", {}); CFG.update(guards=True, pause=False)
    ZONE_HOURS = 4
    day = lambda n: time.strftime("%Y-%m-%d", time.gmtime(now0 + n * DAY + ZONE_HOURS * 3600))
    BACK, HELP, FRONT = "zed-back", "zed-helper", "zed-front"
    OWN = model.item_person().name
    LEG = "post_wake_mover"
    FUT = day(5)

    def its(**meta): return {"status": "open", "metadata": {"project": "projects/zedwork", **meta}}
    from stackshot.core import instance as _core_instance
    from stackshot.core import members as _own_members
    OWNER =_own_members.first_name()
    GOAL = "- Goal: A thing\n- It lives here\n- Done when done"
    NOTE = f"then dropped: it stands only while {OWNER} moves the item; to hand it on, set mover=<session>"
    ASK = "Decide: whether to ship it \u00b7 Recommend: yes \u00b7 Stakes: none \u00b7 By: no date"
    SET_AT = now0 - 5000.0
    def upd(n, **kw): return _wt_update.stackshot_update(item_id=f"a{n}", sender=BACK, **kw)
    def rdg(g):
        g = str(g)
        return json.loads((T / f"store/{g[0]}/{g[1:]}.json").read_text())
    def made(r): return r.split()[1]
    def told_to(n, who): return any(x[0] == f"a{n}" and x[1] in (who, U[who]) for x in SENT)
    def user_item(n, **meta):
        """an item at the user's decision, an agent stored as `then`"""
        item(n, needs=["decision"], ask=ASK, state="your-call", next=f"{OWN}: pick one", **{"then": HELP, **meta})

    # ================================================================ 1. the model
    agent = its(mover=BACK, then=HELP)
    check("1 an alive agent mover with a then: the then is stray, settle drops it alone", model.stray_then(agent) and model.settle(agent) == {"then": ""}, model.settle(agent))
    check("1 the user as alive mover keeps it: not stray, settle says nothing", not model.stray_then(its(mover=OWN, then=HELP, needs=["decision"], ask=ASK)) and model.settle(its(mover=OWN, then=HELP, needs=["decision"], ask=ASK)) is None, None)
    check("1 an agent picking up a wait: stray", model.stray_then(its(mover=HELP, then=BACK, wait_kind="time", hold=True, wake=FUT, needs=[HELP])), None)
    check("1 the user picking up a wait: not stray", not model.stray_then(its(mover=OWN, then=HELP, wait_kind="time", hold=True, wake=FUT, needs=[BACK])), None)
    check("1 a closed item is never stray", not model.stray_then({"status": "completed", "metadata": {"project": "projects/zedwork", "mover": BACK, "then": HELP}}) and model.settle({"status": "completed", "metadata": {"mover": BACK, "then": HELP}}) is None, None)
    _old = its(mover=OWN, then=HELP, wait_kind="time", hold=True, wake=FUT, needs=[BACK], **{LEG: BACK})
    check("1 a retired post_wake_mover key stored beside the owner as mover is not read: the owner picks the wait up and his then stands", not model.stray_then(_old) and model.settle(_old, True, None, False) is None, model.settle(_old, True, None, False))
    check("1 no then, nothing to drop",not model.stray_then(its(mover=BACK)) and model.settle(its(mover=BACK)) is None, None)

    # ================================================================ 2. create
    r = _wt_create.stackshot_create(subject="[zed] an agent's item with a then", description=GOAL, project="projects/zedwork", sender=BACK, mover=HELP, next=f"{HELP}: build it", then=BACK)
    m_ = rdg(made(r))["metadata"]
    check("2 create, an agent as mover and a then: created, then dropped, the reply says so", r.startswith("created") and NOTE in r and "then" not in m_ and m_.get("mover") == HELP, (r, m_))
    r = _wt_create.stackshot_create(subject="[zed] the default mover with a then", description=GOAL, project="projects/zedwork", sender=BACK, next=f"{HELP}: build it", then=BACK)
    m_ = rdg(made(r))["metadata"]
    check("2 create, no mover named (an agent moves it by default) and a then: dropped with the note", r.startswith("created") and NOTE in r and "then" not in m_, (r, m_))
    r = _wt_create.stackshot_create(subject="[zed] the user's decision", description=GOAL, project="projects/zedwork", sender=BACK, mover=OWN, needs=["decision"], ask=ASK, then=HELP)
    m_ = rdg(made(r))["metadata"]
    check("2 create, the user as mover at a decision: the then stays, no note", r.startswith("created") and NOTE not in r and m_.get("then") == HELP, (r, m_))
    r = _wt_create.stackshot_create(subject="[zed] an agent's item, no then", description=GOAL, project="projects/zedwork", sender=BACK, mover=HELP, next=f"{HELP}: build it")
    check("2 create with no then: no note", r.startswith("created") and NOTE not in r, r)

    # ================================================================ 3. update on an agent's item
    item(20, mover=BACK)
    r = upd(20, then=HELP)
    check("3 update, a then alone on an agent's item: dropped, the reply says so", NOTE in r and "then" not in mt(20) and mt(20).get("mover") == BACK, (r, mt(20)))
    item(21, mover=HELP)
    r = upd(21, mover=BACK, then=HELP, next=f"{BACK}: take it")
    check("3 update, a mover the write names and a then beside it: the mover is stored, the then dropped with the note", NOTE in r and mt(21).get("mover") == BACK and "then" not in mt(21), (r, mt(21)))
    item(22, mover=BACK, then=HELP)
    r = upd(22, next=f"{BACK}: carry on")
    check("3 update, a stored then that stands beside an agent (a write about something else): the save drops it", "then" not in mt(22) and mt(22).get("mover") == BACK, (r, mt(22)))
    item(23)
    r = upd(23, then=HELP)
    check("3 update, an item with no mover stored (the default mover is an agent): a then is dropped", NOTE in r and "then" not in mt(23), (r, mt(23)))
    item(24, mover=BACK)
    r = upd(24, next=f"{BACK}: carry on")
    check("3 update, nothing about then: no note", NOTE not in r, r)
    from stackshot.service import writes as _writes_svc
    item(25, mover=BACK, then=HELP)
    _writes_svc.save("a25", rd(25))
    check("3 any other save (a server's own write) drops a stored then that stands beside an agent", "then" not in mt(25) and mt(25).get("mover") == BACK, mt(25))
    item(26, mover=OWN, then=HELP, needs=["decision"], ask=ASK, state="your-call", next=f"{OWN}: pick one")
    _writes_svc.save("a26", rd(26))
    check("3 …and keeps the one beside the user", mt(26).get("then") == HELP, mt(26))

    # ================================================================ 4. the user's step keeps it; moving the item off him drops it
    item(30, mover=BACK)
    r = upd(30, mover=OWN, step="press the button", then=HELP)
    check("4 a write that gives the user a step keeps the then, no note", NOTE not in r and mt(30).get("then") == HELP and mt(30).get("mover") == OWN, (r, mt(30)))
    r = upd(30, mover=BACK, step="none", next=f"{BACK}: carry on")
    check("4 …a write that moves the item back to an agent drops it (the mover was his, the then goes with it)", "then" not in mt(30) and mt(30).get("mover") in (BACK, None), (r, mt(30)))
    user_item(31)
    r = upd(31, then=BACK)
    check("4 a decision item: a new then is kept, no note", NOTE not in r and mt(31).get("then") == BACK, (r, mt(31)))
    item(32, mover=BACK)
    r = upd(32, needs=["decision"], ask=ASK, then=HELP)
    check("4 a write that turns an agent's item into the user's decision keeps the then", NOTE not in r and mt(32).get("then") == HELP and "decision" in (mt(32).get("needs") or []), (r, mt(32)))
    user_item(33)
    r = upd(33, clear_needs=True, clear_next=True, next=f"{BACK}: carry on")
    check("4 a write that takes the item off the user's decision: the then is the mover again and is gone, no stray left", "then" not in mt(33) and mt(33).get("mover") in (HELP, None), (r, mt(33)))
    item(34, mover=OWN, then=HELP, next=f"{OWN}: press the button")
    r = upd(34, mover=BACK, clear_next=True, next=f"{BACK}: carry on")
    check("4 a write that sets an agent as mover on the user's step item drops the then with it", "then" not in mt(34) and mt(34).get("mover") == BACK, (r, mt(34)))

    # ================================================================ 5. a waiting item the user picks up keeps the then
    UW = dict(wait_kind="time", hold=True, needs=[BACK], watch={"set_at": SET_AT})
    item(40, mover=OWN, then=HELP, wake=FUT, **UW)
    check("5 the user as the wait's picker: not stray", not model.stray_then(rd(40)) and model.derive(rd(40), now0).wait.mover == OWN, model.derive(rd(40), now0))
    r = upd(40, next=f"{BACK}: wait for it")
    check("5 a save on the waiting item keeps the then, no note", NOTE not in r and mt(40).get("then") == HELP and mt(40).get("mover") == OWN, (r, mt(40)))
    item(41, mover=OWN, then=HELP, wake=day(-1), **UW)
    SENT.clear(); watching_svc.watch_pass()
    m_ = mt(41)
    check("5 the wake turns it to the user (turn_to_owner): his decision is up, the stored then is the one who takes it after him", m_.get("needs") == ["decision"] and m_.get("then") == HELP and "mover" not in m_ and "hold" not in m_ and "wait_kind" not in m_, m_)
    check("5 …and the arrival is owed to the user, not to the then", (m_.get("woke") or {}).get("to") == OWN and not told_to(41, HELP), (m_.get("woke"), SENT))
    _out = {}
    item(42, mover=OWN, then=HELP, wake=day(-1), **UW)
    watching_svc.watch_fire("a42", "time", now0, _out)
    check("5 watch_fire on it: the same turn", mt(42).get("then") == HELP and mt(42).get("needs") == ["decision"], (mt(42), _out))

    # ================================================================ 6. a waiting item an agent picks up drops it
    AW = dict(wait_kind="time", hold=True, watch={"set_at": SET_AT})
    item(50, mover=HELP, then=BACK, wake=FUT, needs=[HELP], **{k: v for k, v in AW.items()})
    check("6 an agent as the wait's picker: stray, settle drops the then alone", model.stray_then(rd(50)) and model.settle(rd(50)) == {"then": ""}, model.settle(rd(50)))
    r = upd(50, next=f"{HELP}: wait for it")
    check("6 a save on the waiting item drops it, the picker stays", "then" not in mt(50) and mt(50).get("mover") == HELP and mt(50).get("wait_kind") == "time", (r, mt(50)))
    item(51, mover=HELP, wake=FUT, needs=[HELP], **AW)
    r = upd(51, then=BACK, wait_basis=f"a soak ends {FUT}")
    check("6 a then written on it is dropped with the note", NOTE in r and "then" not in mt(51), (r, mt(51)))
    item(52, mover=OWN, then=HELP, wake=FUT, **UW)
    r = upd(52, mover=BACK, next=f"{BACK}: take it over", wait_basis=f"a soak ends {FUT}")
    check("6 a write that makes an agent the picker takes the then with it", "then" not in mt(52) and mt(52).get("mover") == BACK, (r, mt(52)))

    # ================================================================ 7. the wake and the after release find the agent with no stored then
    item(60, mover=HELP, wake=day(-1), needs=[HELP], **AW)
    SENT.clear(); watching_svc.watch_pass()
    m_ = mt(60)
    check("7 the watchers' time wait ends: the picker moves it, nothing stored as then, and it is told", m_.get("mover") == HELP and "then" not in m_ and "wait_kind" not in m_ and "hold" not in m_ and told_to(60, HELP), (m_, SENT))
    item(61, hold=True, wake=day(-1), mover=HELP)
    SENT.clear(); woke = wakes_svc.wake_pass()
    m_ = mt(61)
    check("7 the wake pass on an old hold: the stored agent mover moves it, no then needed", "hold" not in m_ and "wake" not in m_ and m_.get("mover") == HELP and "then" not in m_ and model.derive(rd(61), now0).mover == HELP, (m_, woke))
    item(63, hold=True, after=["a64"], mover=HELP, needs=[HELP])
    item(64, mover=BACK)
    _p = rd(64); _p["status"] = "completed"; _p["outcome"] = "done"; (T / "store/a/64.json").write_text(json.dumps(_p))
    SENT.clear(); wakes_svc.release_after("a64", "done", "", BACK)
    m_ = mt(63)
    check("7 the after release: the stored picker moves it, no then, and it is told", "hold" not in m_ and "after" not in m_ and m_.get("mover") == HELP and "then" not in m_ and model.derive(rd(63), now0).mover == HELP and told_to(63, HELP), (m_, SENT))
    item(65, hold=True, wake=day(-1), mover=OWN, then=HELP)
    SENT.clear(); wakes_svc.wake_pass()
    check("7 a stored legacy shape (the user as mover beside a then, hold due) is no longer rewritten into a picker by the wake: the mover and the then stay as stored, for the migration", mt(65).get("mover") == OWN and mt(65).get("then") == HELP and "hold" not in mt(65), (mt(65), SENT))

    # ================================================================ 8. clear_then and then="none"
    user_item(70)
    r = upd(70, clear_then=True)
    check("8 clear_then on a decision item: the then goes, no note", "then" not in mt(70) and NOTE not in r, (r, mt(70)))
    user_item(71)
    r = upd(71, then="none")
    check('8 then="none" on a decision item: the then goes, no note', "then" not in mt(71) and NOTE not in r, (r, mt(71)))
    item(72, mover=BACK, then=HELP)
    r = upd(72, then="none")
    check('8 then="none" on an agent item that stores a stray then: gone, no note', "then" not in mt(72) and NOTE not in r, (r, mt(72)))
    item(73, mover=BACK, then=HELP)
    r = upd(73, clear_then=True)
    check("8 clear_then on an agent item that stores a stray then: gone, no note", "then" not in mt(73) and NOTE not in r, (r, mt(73)))
    r = _wt_create.stackshot_create(subject="[zed] then none on create", description=GOAL, project="projects/zedwork", sender=BACK, mover=HELP, next=f"{HELP}: build it", then="none")
    check('8 create with then="none": created, nothing stored, no note', r.startswith("created") and NOTE not in r and "then" not in rdg(made(r))["metadata"], r)

    # ================================================================ 9. the notice's words
    def _g(**meta): return {**its(**meta), "gid": "a999"}
    alive_user = _g(mover=OWN, then=HELP, needs=["decision"], ask=ASK)
    agent_pick = _g(mover=HELP, wake=FUT, needs=[HELP], **AW)
    user_pick = _g(mover=OWN, then=HELP, wake=FUT, **UW)
    check("9 an alive item the user moves: `, then <agent>`, as before", telling.then_part(alive_user) == f", then {HELP}", telling.then_part(alive_user))
    check("9 a wait the user picks up: `, then <agent>`, as before", telling.then_part(user_pick) == f", then {HELP}", telling.then_part(user_pick))
    check("9 a wait an agent picks up: `, mover <agent>`, no longer `, then <agent>`", telling.then_part(agent_pick) == f", mover {HELP}" and telling.then_label(agent_pick) == HELP, (telling.then_part(agent_pick), telling.then_label(agent_pick)))
    check("9 the notice's own recipient is not named again", telling.then_part(agent_pick, to=HELP) == "" and telling.then_part(alive_user, to=HELP) == "" and telling.then_part(agent_pick, to=BACK) == f", mover {HELP}", telling.then_part(agent_pick, to=HELP))
    check("9 an agent's alive item names no then", telling.then_part(_g(mover=BACK)) == "" and telling.then_part(_g(mover=BACK, then=HELP)) == "", telling.then_part(_g(mover=BACK, then=HELP)))

    # ================================================================ 10. the edges: guards off, a hand-back, a filing write, the wake notice, the retired switch
    CFG.update(guards=False)
    try:
        item(90, mover=BACK)
        r = upd(90, then=HELP)
    finally:
        CFG.update(guards=True)
    check("10 [model] guards = false: a then on an agent's item is left as written, no note", NOTE not in r and mt(90).get("then") == HELP, (r, mt(90)))
    item(91, mover=OWN, then=HELP, needs=["decision"], ask=ASK, state="your-call", next=f"{OWN}: pick one")
    r = upd(91, clear_needs=True, clear_next=True, next=f"{HELP}: carry on")
    check("10 a hand-back whose then becomes the mover: the mover line says so, nothing else was dropped, so the reply carries no `then dropped` note", NOTE not in r and "then" not in mt(91) and mt(91).get("mover") == HELP, (r, mt(91)))
    item(92, mover=BACK, then=HELP)
    r = upd(92, priority="p1")
    check("10 a filing-only write (a priority) leaves an already stored stray then as it is, with no note: the next real write or save drops it", NOTE not in r and mt(92).get("then") == HELP, (r, mt(92)))
    r = upd(92, next=f"{BACK}: carry on")
    check("10 …and the next write that is not a filing write drops it", "then" not in mt(92), (r, mt(92)))
    user_item(93)      # the user's decision, HELP stored as the then
    SENT.clear(); wakes_svc.wake_tell(U[HELP], [("a93", rd(93), "woke", "as the one who takes it after him", False)])
    _txt = " ".join(x[2] for x in SENT)
    check("10 the wake notice to the session named in then does not name it again (`to=` is the recipient)", len(SENT) == 1 and f", then {HELP}" not in _txt and "a93" in _txt, SENT)
    SENT.clear(); wakes_svc.wake_tell(U[BACK], [("a93", rd(93), "woke", "as the keeper", False)])
    _txt = " ".join(x[2] for x in SENT)
    check("10 …while a notice to another session names it", len(SENT) == 1 and f", then {HELP}" in _txt, SENT)
    _held, _recs = [], []
    _rl, _rt = wakes_svc._router_live, wakes_svc._routing
    _real = (_rl.holds, _rl.stash, _rt.record)
    _rl.holds = lambda project, session, *a, **k: True; _rl.stash = lambda nid, text: _held.append(text); _rt.record = lambda *a, **k: (_recs.append(k.get("text", "")) or "n1")
    try:
        wakes_svc.wake_tell(U[HELP], [("a93", rd(93), "woke", "as the keeper", False)])
        _own = (list(_recs), list(_held)); _recs.clear(); _held.clear()
        wakes_svc.wake_tell(U[BACK], [("a93", rd(93), "woke", "as the keeper", False)])
    finally:
        _rl.holds, _rl.stash, _rt.record = _real
    check("10 the notice held for the router does not name its own recipient either, and names the then to another session", len(_own[0]) == 1 and f", then {HELP}" not in _own[0][0] and f", then {HELP}" not in _own[1][0]
          and len(_recs) == 1 and f", then {HELP}" in _recs[0] and f", then {HELP}" in _held[0], (_own, _recs, _held))
    import subprocess
    stale = T / "stale.toml"; stale.write_text(re.sub(r"(?m)^\[model\]", "[model]\nwatchers = false", toml, count=1), encoding="utf-8")
    cp = subprocess.run([sys.executable, "-I", f"{STACK}/stackshot/core/config.py", "check"], env={**os.environ, "STACKSHOT_CONFIG": str(stale)}, capture_output=True, text=True, timeout=60)
    check("10 a file that still carries [model] watchers = false loads and passes `config.py check`", cp.returncode == 0, (cp.returncode, cp.stdout[-300:], cp.stderr[-300:]))
    cp = subprocess.run([sys.executable, "-I", "-c", "import sys; sys.path.insert(0, sys.argv[1]); from stackshot.core import config; print('\\n'.join(config.notes()))", STACK], env={**os.environ, "STACKSHOT_CONFIG": str(stale)}, capture_output=True, text=True, timeout=60)
    check("10 …and its notes carry the one line about the retired key", cp.returncode == 0 and cp.stdout.count("[model] watchers is retired") == 1, (cp.returncode, cp.stdout[-300:], cp.stderr[-300:]))
    check("10 …while a file without it carries none", "watchers is retired" not in "\n".join(_cfg.notes({"model": {"guards": True}})), None)

    import shutil; shutil.rmtree(tmp, ignore_errors=True)
    print(("ok" if not fails else "FAILED") + f": then stands scenario, {len(ran)} checks" + (f", {len(fails)} failed" if fails else "")); sys.stdout.flush(); os._exit(1 if fails else 0)


_parts.main(__file__, "item_marks", [("ref_links", part_ref_links, []), ("test_flag", part_test_flag, []), ("then_stands", part_then_stands, [])])
