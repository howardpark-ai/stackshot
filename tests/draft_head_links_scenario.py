"""The head of a draft and the link lines of a draft.

Each part below was a suite of its own; tests/_parts.py runs each in a child process of its own (a fresh interpreter, scratch folder and config), so no part sees another's state.

    tests/run-suite draft_head_links  -> exit 0 / 1"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _parts


def part_head():
    # was tests/draft_head_scenario.py
    """Scenario test for the header facts of a drafted email (draft_head.py): from, to, cc, subject and attachments kept in metadata.draft_head, drawn above the draft's box and never copied, and the box left
out when the Gmail draft the links name already holds the text. Fixture data, no live store, no network, no server socket.

  1  the field: create and update take `draft_head` (from, to, cc, subject, attachments, in_gmail_draft); a clear (none, {}), a write that passes none keeps it, clear_draft and a close drop it, a bad value is
     refused naming `draft_head` and the form, nothing written; it needs a draft, and in_gmail_draft needs a Gmail link; get prints it apart from the draft
  2  the drawing: the home row, the item page and the brief draw the head above the box, in order, escaped, and the box's <code> (the one the Copy script reads) holds the body alone; with in_gmail_draft and the
     Gmail link no box and no Copy is drawn, the head and a note are; an item without a head is drawn as before
  3  the ask's bookkeeping: a head change is a change of the question's own fields
  6  the tool text: create and update teach draft_head; the snapshot carries the parameter

    tests/run-suite draft_head_links       -> exit 0 / 1"""
    import html, json, os, re, subprocess, sys, pathlib, time, logging
    SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
    import _scratch, _instance
    tmp = _scratch.mkdtemp(prefix="draft-head-"); T = pathlib.Path(tmp)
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

    from stackshot.model import ask_leaves as _askl, draft_head as DH
    from stackshot.web.ui import brief as ui_brief
    import inspect

    GMAIL = "https://mail.google.com/mail/u/0/#drafts/FMfcgzQbcGxyz"
    CANVAS = "https://claude.ai/canvas/abc123"
    LINKS = [{"label": "Gmail draft", "url": GMAIL}, {"label": "Canvas", "url": CANVAS}]
    HEAD = {"from": "me@example.com", "to": "Ann <ann@example.com>", "cc": "bo@example.com", "subject": "Q3 <plan> & budget", "attachments": ["plan.pdf", "budget & notes.xlsx"]}
    BODY = "Hi Ann,\n\nThe plan is attached.\n\nThanks"
    ASK = "Decide: send the plan email · Recommend: send it · Stakes: the plan waits either way · By: no date"
    OPTS = [{"label": "Send", "line": "Oliver sends the Gmail draft.", "recommended": True}, {"label": "Hold", "line": "Oliver keeps the draft.", "recommended": False}]
    BOX = {"action": "/items/a1/answer", "token": "TOKEN", "sent": "", "member": "Oliver"}
    FIX = "draft_head={"

    # ================================================================ 1. the field
    check("1 shape: a good head parses, trimmed, in_gmail_draft false is left out", DH.parse({"from": " a@x.example ", "subject": "S", "in_gmail_draft": False}) == ({"from": "a@x.example", "subject": "S"}, []), DH.parse({"from": " a@x.example ", "subject": "S", "in_gmail_draft": False}))
    check("1 shape: {}, none, clear, - and an empty string clear; None is not passed", all(DH.parse(x) == ({}, []) for x in ({}, "none", " Clear ", "-", "")) and DH.parse(None) == (None, []), None)
    check("1 shape: a JSON string of the mapping is read as the mapping", DH.parse(json.dumps(HEAD))[0] == HEAD, None)
    check("1 shape: of() reads the stored head and gives {} for a damaged one", DH.of({"draft_head": HEAD}) == HEAD and DH.of({"draft_head": {"from": 3}}) == {} and DH.of({"draft_head": "x"}) == {} and DH.of({}) == {}, None)
    check("1 shape: box_hidden needs the flag and a Gmail link", DH.box_hidden({"draft_head": {"to": "a", "in_gmail_draft": True}}, LINKS) and not DH.box_hidden({"draft_head": {"to": "a", "in_gmail_draft": True}}, LINKS[1:])
          and not DH.box_hidden({"draft_head": {"to": "a"}}, LINKS) and not DH.box_hidden({}, LINKS) and not DH.is_gmail("https://mail.google.com.evil.example/x") and not DH.is_gmail("http://mail.google.com/x"), None)

    item(1, needs=["decision"], ask=ASK, options=OPTS, mover="Oliver", then="team-back", links=LINKS, draft=BODY, draft_head=HEAD)
    g = get(1)
    check("1 get: prints a draft head: block apart from the draft, the body alone under draft:", "draft head:\nfrom: me@example.com\nto: Ann <ann@example.com>\ncc: bo@example.com\nsubject: Q3 <plan> & budget\nattachments: plan.pdf, budget & notes.xlsx" in g
          and "draft:\n" + BODY in g and "subject:" not in g.split("draft:\n", 1)[1], g)
    item(2, mover="team-back", needs=["team-back"], draft=BODY)
    check("1 get: an item without a head prints no draft head: line", "draft head:" not in get(2), None)

    mk = lambda **kw: _wt_create._create(subject="[home] filed with a head", description=DESC, project="projects/alpha", owner="home-front", next="team-back: build it", needs=["team-back"], **kw)
    gid_of = lambda out: (re.match(r"created (\w\d+)", out) or [0, ""])[1]
    out = mk(draft=BODY, draft_head=HEAD)
    check("1 create: stores the head as the metadata's draft_head key", rd(gid_of(out))["metadata"].get("draft_head") == HEAD and rd(gid_of(out))["metadata"].get("draft") == BODY, out[:200])
    out = mk(draft=BODY, draft_head=json.dumps({"to": "ann@example.com"}))
    check("1 create: a JSON string of the mapping is accepted", rd(gid_of(out))["metadata"].get("draft_head") == {"to": "ann@example.com"}, out[:200])
    out = mk(draft=BODY)
    check("1 create: with no head the key is absent", "draft_head" not in rd(gid_of(out))["metadata"], None)
    refused("1 create: a head with no draft is refused", lambda: mk(draft_head=HEAD), "Refused", "draft_head", "draft")
    refused("1 create: in_gmail_draft with no Gmail link is refused", lambda: mk(draft=BODY, draft_head={**HEAD, "in_gmail_draft": True}), "Refused", "in_gmail_draft", "mail.google.com")
    refused("1 create: in_gmail_draft with only a canvas link is refused", lambda: mk(draft=BODY, links=LINKS[1:], draft_head={**HEAD, "in_gmail_draft": True}), "Refused", "in_gmail_draft")
    out = mk(draft=BODY, links=LINKS, draft_head={**HEAD, "in_gmail_draft": True})
    check("1 create: in_gmail_draft with the Gmail link passes", rd(gid_of(out))["metadata"].get("draft_head", {}).get("in_gmail_draft") is True, out[:200])

    item(3, needs=["team-back"], mover="team-back", draft=BODY)
    upd(3, draft_head=HEAD)
    check("1 update: sets the head", mt(3).get("draft_head") == HEAD, mt(3))
    upd(3, draft_head={"subject": "Only"})
    check("1 update: a new head replaces the old one", mt(3).get("draft_head") == {"subject": "Only"}, mt(3))
    upd(3, next="team-back: another step")
    check("1 update: a write that passes no head keeps it", mt(3).get("draft_head") == {"subject": "Only"}, mt(3))
    upd(3, draft="Hi again")
    check("1 update: a new draft text keeps the head (the text changes, the header stays)", mt(3).get("draft_head") == {"subject": "Only"} and mt(3).get("draft") == "Hi again", mt(3))
    upd(3, draft_head={})
    check("1 update: draft_head={} clears", "draft_head" not in mt(3), mt(3))
    upd(3, draft_head=HEAD); upd(3, draft_head="none")
    check("1 update: draft_head=\"none\" clears", "draft_head" not in mt(3), mt(3))
    upd(3, draft_head=HEAD); upd(3, clear_draft=True)
    check("1 update: clear_draft drops the head with the text", "draft_head" not in mt(3) and "draft" not in mt(3), mt(3))
    refused_nw("1 update: a head on an item with no draft is refused", 3, lambda: upd(3, draft_head=HEAD), "Refused", "draft_head", "draft")
    upd(3, draft=BODY); refused_nw("1 update: in_gmail_draft with no Gmail link is refused", 3, lambda: upd(3, draft_head={**HEAD, "in_gmail_draft": True}), "Refused", "in_gmail_draft")
    upd(3, links=LINKS, draft_head={**HEAD, "in_gmail_draft": True})
    check("1 update: in_gmail_draft with links given in the same write passes", mt(3).get("draft_head", {}).get("in_gmail_draft") is True, mt(3))
    item(4, status="completed", mover=None, outcome="done", reason="x")
    refused("1 update: a completed item takes no head", lambda: upd(4, draft_head=HEAD), "Refused")

    BAD = {"an unknown key": {"bcc": "x"}, "an empty subject": {"subject": "  "}, "a subject with a line break": {"subject": "a\nb"}, "a subject over 200 characters": {"subject": "x" * 201},
           "a number as the sender": {"from": 3}, "no fact at all": {"in_gmail_draft": True}, "eleven attachments": {"attachments": [f"f{i}.pdf" for i in range(11)]},
           "an attachment with a line break": {"attachments": ["a\nb"]}, "an empty list of attachments": {"attachments": []}, "in_gmail_draft as a word": {"to": "a", "in_gmail_draft": "yes"}, "a value that is no mapping": ["x"]}
    for what, bad in BAD.items():
        refused_nw(f"1 update: {what} is refused, the refusal names draft_head and shows the form", 3, lambda bad=bad: upd(3, draft_head=bad), "Refused", "draft_head", FIX)
        refused(f"1 create: {what} is refused", lambda bad=bad: mk(draft=BODY, draft_head=bad), "Refused", "draft_head")
    refused("1 update: a bad value that is no JSON string is refused", lambda: upd(3, draft_head="not json"), "draft_head must be a mapping")

    # a close drops it
    from stackshot.model import states as _states
    check("1 close: the head is among what a close drops (CLOSE_EXTRA)", "draft_head" in _states.CLOSE_EXTRA, None)

    # ================================================================ 3. the ask's bookkeeping
    m_a = {"draft": BODY, "draft_head": HEAD}; m_b = {"draft": BODY, "draft_head": {**HEAD, "subject": "Another"}}; m_c = {"draft": BODY}
    check("3 fields: a head change is a change of the question's own fields", _askl.fields_changed(m_b, m_a) == ["draft_head"] and _askl.fields_changed(m_c, m_a) == ["draft_head"] and _askl.fields_changed(m_a, m_a) == [] and _askl.fields_changed({"draft": BODY, "draft_head": {}}, m_c) == [], None)

    # ================================================================ 2. the drawing
    item(10, needs=["decision"], ask=ASK, options=OPTS, mover="Oliver", then="team-back", links=LINKS, draft=BODY, draft_head=HEAD)
    item(11, needs=["decision"], ask=ASK, options=OPTS, mover="Oliver", then="team-back", links=LINKS, draft=BODY)
    item(12, needs=["decision"], ask=ASK, options=OPTS, mover="Oliver", then="team-back", links=LINKS, draft=BODY, draft_head={**HEAD, "in_gmail_draft": True})
    item(13, needs=["decision"], ask=ASK, options=OPTS, mover="Oliver", then="team-back", links=LINKS[1:], draft=BODY, draft_head={**HEAD, "in_gmail_draft": True})
    item(14, status="completed", mover=None, links=LINKS, draft=BODY, draft_head=HEAD, outcome="done", reason="x")
    b = ui_render.Board(f"{tmp}/store")
    ym = {r["gid"]: (r, m) for r, m in b.home_pairs()[home.YOUR_MOVE]}
    check("2 fixture: the decisions are on his move", all(f"a{i}" in ym for i in (10, 11, 12, 13)), sorted(ym))
    ROWS = [("From", "me@example.com"), ("To", "Ann &lt;ann@example.com&gt;"), ("Cc", "bo@example.com"), ("Subject", "Q3 &lt;plan&gt; &amp; budget"), ("Attachments", "plan.pdf, budget &amp; notes.xlsx")]
    heads = lambda h_: re.findall(r'<div class="dmrow"><dt>(.*?)</dt><dd>(.*?)</dd></div>', h_)
    inside = lambda h_: "".join(re.findall(r"<pre><code>(.*?)</code></pre>", h_, re.S))

    for where, htm in (("home", b.home_row(*ym["a10"], home.YOUR_MOVE)), ("page", b.item_html("a10", answer=BOX)), ("brief", ui_brief.article(b, "a10", BOX)[0])):
        check(f"2 {where}: the head's rows are drawn in order, escaped, one block", heads(htm) == ROWS and htm.count('class="dmeta"') == 1, heads(htm))
        check(f"2 {where}: the head sits above the box inside the .draft block, and not inside <pre><code> (what Copy reads)", re.search(r'<div class="draft[^"]*"><dl class="dmeta">.*?</dl>.*?<pre><code>', htm, re.S) is not None
              and "ann@example.com" not in inside(htm) and "Q3" not in inside(htm) and "plan.pdf" not in inside(htm), htm[:900])
        check(f"2 {where}: the box holds the body alone, as written", html.unescape(inside(htm)) == BODY, inside(htm))
        check(f"2 {where}: the Copy button is still drawn once", htm.count('class="b copy"') == 1, None)
        check(f"2 {where}: the head's text is not in the draft's own markup twice (escaped, no raw tag)", "<plan>" not in htm and "Ann <ann" not in htm, None)

    check("2 home: an item with no head draws no dmeta markup, and its box is as before", 'class="dmeta"' not in b.home_row(*ym["a11"], home.YOUR_MOVE) and html.unescape(inside(b.home_row(*ym["a11"], home.YOUR_MOVE))) == BODY, None)
    check("2 page: …on the item page and the brief too", all('class="dmeta"' not in x for x in (b.item_html("a11", answer=BOX), ui_brief.article(b, "a11", BOX)[0])), None)
    check("2 page: a completed item draws no head", 'class="dmeta"' not in b.item_html("a14", answer=BOX), None)

    # the Copy script takes the first <code> of the .draft block: replay it on the drawn markup
    def copy_text(htm):
        blk = re.search(r'<div class="draft[^"]*">.*', htm, re.S).group(0)
        m = re.search(r"<code>(.*?)</code>", blk, re.S)
        return html.unescape(m.group(1)) if m else None
    for where, htm in (("home", b.home_row(*ym["a10"], home.YOUR_MOVE)), ("page", b.item_html("a10", answer=BOX)), ("brief", ui_brief.article(b, "a10", BOX)[0])):
        check(f"2 copy: the Copy script's text on the {where} is the body and nothing of the head", copy_text(htm) == BODY, copy_text(htm))
    copy_js = ui_render._COPY_JS
    check("2 copy: the script reads the first <code> of the .draft block (so a head outside it is never copied)", "closest('.draft')" in copy_js and "querySelector('code')" in copy_js, copy_js[:300])

    # in_gmail_draft with the Gmail link: no box, no Copy, the head and a note
    for where, htm in (("home", b.home_row(*ym["a12"], home.YOUR_MOVE)), ("page", b.item_html("a12", answer=BOX)), ("brief", ui_brief.article(b, "a12", BOX)[0])):
        check(f"2 gmail {where}: the head and the note are drawn, no box and no Copy", heads(htm) == ROWS and 'class="dmnote"' in htm and "<pre><code>" not in htm.split('class="dmeta"', 1)[1].split("Gmail draft ↗")[0] + "" and BODY.splitlines()[0] not in htm
              and 'class="b copy"' not in htm.split('class="dmeta"', 1)[1], htm[:900])
        check(f"2 gmail {where}: the Gmail draft stays a chip beside the ask", f'href="{GMAIL}"' in htm and htm.count('class="reflink"') == 2, None)
    h13 = b.home_row(*ym["a13"], home.YOUR_MOVE)
    check("2 gmail: the flag without the Gmail link in links draws the box as before (the only copy is never hidden)", html.unescape(inside(h13)) == BODY and 'class="dmnote"' not in h13 and heads(h13) == ROWS, h13[:600])

    # the home page keeps a row only when its markup passes the row check (web/home_rows.py); a row that fails is shown as plain text, so the head must pass it with the rest of the card
    from stackshot.web import home_rows as _hr
    whole = lambda row: {"v": _hr.VERSION, "prefix": "", "new": 0, "counts": {n: 1 if n == "your-move" else 0 for n in (*_hr.LISTS, _hr.CLOSED)}, "lists": {n: [row] if n == "your-move" else [] for n in (*_hr.LISTS, _hr.CLOSED)}}
    for name, i in (("a head and a box", 10), ("no head", 11), ("a head, the Gmail note and no box", 12), ("the flag without the Gmail link", 13)):
        row = b.home_row(*ym[f"a{i}"], home.YOUR_MOVE)
        got = _hr.checked(whole(row), "t")
        check(f"2 row check: the decision card with {name} passes whole, not as plain text", _hr._row_ok(row) and got is not None and got["lists"]["your-move"] == [row], row[:600])
    check("2 row check: a head's definition list is part of the drawn row the check passed", 'class="dmeta"' in b.home_row(*ym["a10"], home.YOUR_MOVE), None)
    bad = '<li class="irow hrow"><span class="hgoal">Plain <blink>words</blink> kept</span></li>'
    fell = _hr.checked(whole(bad), "t")["lists"]["your-move"][0]
    check("2 row check: a row with a tag outside the list still falls back to its plain text", not _hr._row_ok(bad) and "<blink>" not in fell and "Plain words kept" in fell and _hr._row_ok(fell), fell)

    # the held box of the brief: the panel script's note box holds what he typed; no head markup is drawn there
    src_js = inspect.getsource(sys.modules["stackshot.web.ui.brief_assets"])
    check("2 panel: the held box is built from the typed text alone (d.h); the head is drawn by the server above the draft", "dmeta" not in src_js and "el('code','',d.h)" in src_js, None)

    # the style is in the page
    CSSB = b._css()
    check("2 style: the head's rows, label and note have rules", ".draft .dmeta" in CSSB and ".draft .dmrow" in CSSB and ".draft .dmnote" in CSSB, None)

    # ================================================================ 6. the tool text
    snap = json.loads(pathlib.Path(STACK, "tests/tool_text.snapshot.json").read_text(encoding="utf-8"))["tools"]
    check("6 text: create and update take draft_head (the snapshot and the functions)", "draft_head" in snap["create"]["parameters"] and "draft_head" in snap["update"]["parameters"]
          and "draft_head" in inspect.signature(_wt_create.stackshot_create).parameters and "draft_head" in inspect.signature(_wt_update.stackshot_update).parameters, None)
    for tool in ("create", "update"):
        d = snap[tool]["description"]
        check(f"6 text: {tool} teaches the head: it goes in draft_head, never in the draft, and the box can be left out", "go in draft_head, never into the draft text" in d and "in_gmail_draft" in d, d[:100])
        check(f"6 text: {tool}'s draft_head parameter says the form", "in_gmail_draft" in snap[tool]["parameters"]["draft_head"]["description"] and "Copy never takes them" in snap[tool]["parameters"]["draft_head"]["description"], None)
    check("6 text: get's lines carry the draft head: label", "draft head:" in snap["get"]["labels"], snap["get"]["labels"])
    check("6 text: update's parameter lists place draft_head (a text parameter)", "draft_head" in _wt_update._ASK_TEXT_PARAMS and "draft_head" not in _wt_update._ASK_NONTEXT_PARAMS, None)

    import shutil; shutil.rmtree(tmp, ignore_errors=True)
    print(("ok" if not fails else "FAILED") + f": draft head scenario, {len(ran)} checks" + (f", {len(fails)} failed" if fails else "")); sys.stdout.flush(); os._exit(1 if fails else 0)


def part_link_lines():
    # was tests/draft_link_lines_scenario.py
    """Scenario test for the refusal of a link line in a draft (model/draft_links.py): a save whose CHANGED draft holds a URL line or a "label: link" line is refused naming `links`; a URL in a sentence,
a website line in the signature at the end, an unchanged old draft and a changed draft with no link line pass. Fixture data, no live store, no network, no server socket.

  1  the rule (pure): bare URL, markdown link, labeled link, bulleted link; prose with a URL passes; the tail of the text (a signature) passes unless the URL is in links or is a Gmail address
  2  create: a draft holding a link line is refused naming links, nothing written; a sentence, a signature website line and a real Gmail-draft email body pass
  3  update: a changed draft is judged; an unchanged old draft holding a URL keeps saving (an update that leaves the draft out, or sends it as stored); a changed one that still holds the line is refused
  4  the tool text: create and update teach the refusal in the draft parameter and the snapshot carries it

    tests/run-suite draft_head_links       -> exit 0 / 1"""
    import html, json, os, re, subprocess, sys, pathlib, time, logging
    SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
    import _scratch, _instance
    tmp = _scratch.mkdtemp(prefix="draft-links-"); T = pathlib.Path(tmp)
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

    from stackshot.model import draft_links as DL

    GMAIL = "https://mail.google.com/mail/u/0/#drafts/FMfcgzQbcGxyz"
    CANVAS = "https://claude.ai/canvas/abc123"
    SITE = "https://www.example.com"
    LINKS = [{"label": "Gmail draft", "url": GMAIL}, {"label": "Canvas", "url": CANVAS}]
    # a realistic Gmail-draft email body: paragraphs, a sign-off and a signature block whose last line is the website
    EMAIL = ("Hi Ann,\n\nThanks for the call yesterday. The revised plan is attached; the budget moves from Q3 to Q4 and the hiring line stays as we agreed.\n\n"
             "Could you confirm by Friday that the new dates work for your team? If not, I will propose two alternatives.\n\nBest regards,\nHoward Park\nHead of Operations, Example Co\n+82 10 0000 0000\n" + SITE)
    DESC = "- A thing\n- It lives here\n- Done when done"
    mk = lambda **kw: _wt_create._create(subject="[home] filed with a draft", description=DESC, project="projects/alpha", owner="home-front", next="team-back: build it", needs=["team-back"], **kw)
    gid_of = lambda out: (re.match(r"created (\w\d+)", out) or [0, ""])[1]
    NAME = ("links", "Refused")

    # ================================================================ 1. the rule
    check("1 rule: a bare URL line, with a bullet or angle brackets, is a link line", all(DL.link_url(x) for x in ("https://x.example.com/p", "- https://x.example.com/p", "<https://x.example.com/p>", "  * https://x.example.com/p  ")), None)
    check("1 rule: a markdown link alone and a short label with a URL are link lines", DL.link_url("[the plan](https://x.example.com/p)") and DL.link_url("Gmail draft: https://mail.google.com/x") and DL.link_url("Website: https://x.example.com"), None)
    check("1 rule: prose with a URL is no link line", not any(DL.link_url(x) for x in ("The plan is at https://x.example.com/p and ready.", "See https://x.example.com/p", "Note: see https://x.example.com/p for the plan",
          "Please look at the long plan we wrote together last week: https://x.example.com/p", "no link here")), [DL.link_url(x) for x in ("See https://x.example.com/p", "Note: see https://x.example.com/p for the plan")])
    check("1 rule: a link line above the tail is refused", DL.faults("Hi\nhttps://x.example.com/p\na\nb\nc\nd\ne\nf\ng") != [], None)
    check("1 rule: a link line 6th from the end passes, the 7th from the end does not", DL.faults("a\nhttps://x.example.com\nb\nc\nd\ne\nf") == [] and DL.faults("https://x.example.com\nb\nc\nd\ne\nf\ng") != [], None)
    check("1 rule: a numbered line and a bold-wrapped line are link lines, above the tail refused", all(DL.link_url(x) == "https://x.example.com/p" for x in ("1. https://x.example.com/p", "2) https://x.example.com/p", "**https://x.example.com/p**", "__https://x.example.com/p__", "- **https://x.example.com/p**"))
          and all(DL.faults(x + "\nb\nc\nd\ne\nf\ng") != [] for x in ("1. https://x.example.com/p", "1) https://x.example.com/p", "**https://x.example.com/p**", "__https://x.example.com/p__")), None)
    check("1 rule: a numbered or bold line in a sentence is no link line, and a numbered tail website line passes", not any(DL.link_url(x) for x in ("1. See https://x.example.com/p", "**Plan** https://x.example.com/p and more", "**see https://x.example.com/p**"))
          and DL.faults("a\n1. https://x.example.com/p") == [], None)
    check("1 rule: a tail URL matches links whatever the scheme, www, query or fragment", all(DL.faults("a\n" + u, LINKS) != [] for u in ("http://claude.ai/canvas/abc123", "https://www.claude.ai/canvas/abc123", "https://claude.ai/canvas/abc123?x=1", "https://claude.ai/canvas/abc123#top", "HTTP://WWW.CLAUDE.AI/canvas/abc123/?a=b#c"))
          and DL.faults("a\nhttps://claude.ai/canvas/other", LINKS) == [], None)
    check("1 rule: a tail Gmail address is refused in http, trailing-dot and www.google.com/mail forms", all(DL.faults("a\n" + u) != [] for u in ("http://mail.google.com/mail/u/0/", "https://mail.google.com./mail/u/0/", "https://www.google.com/mail/u/0/#inbox", "http://www.google.com/mail"))
          and DL.faults("a\nhttps://www.google.com/maps") == [] and DL.faults("a\nhttps://www.google.com/mailing") == [], None)
    check("1 rule: blank lines do not count toward the tail", DL.faults("a\nb\nhttps://x.example.com\n\n\nc\n\nd\n\ne\n") == [], None)
    check("1 rule: a tail line whose URL is in links, or a Gmail address, is refused", DL.faults("a\nWebsite: " + CANVAS, LINKS) != [] and DL.faults("a\n" + GMAIL) != [] and DL.faults("a\n" + CANVAS) == [], None)
    check("1 rule: the refusal names links and the form", all(w in DL.faults("a\nhttps://x.example.com/p\n1\n2\n3\n4\n5\n6")[0] for w in ("`links`", "Refused", "inside a sentence", "chip")), DL.faults("a\nhttps://x.example.com/p\n1\n2\n3\n4\n5\n6"))

    # ================================================================ 2. create
    BAD = "Hi Ann,\n\nThe plan is here:\nhttps://docs.example.com/plan\n\nThanks for reading.\nWe talk Friday.\nPlease reply soon.\nBest\nHoward\nCo"
    refused("2 create: a draft with a bare URL line is refused naming links", lambda: mk(draft=BAD), *NAME, "inside a sentence")
    refused("2 create: a labeled link line is refused", lambda: mk(draft=BAD.replace("https://docs.example.com/plan", "Plan: https://docs.example.com/plan")), *NAME)
    refused("2 create: the Gmail draft link at the end of the box is refused", lambda: mk(draft="Hi Ann,\n\nShort note.\n\nGmail draft: " + GMAIL), *NAME)
    n_before = len(list((T / "store/a").glob("*.json")))
    check("2 create: the refusals write nothing", len(list((T / "store/a").glob("*.json"))) == n_before, None)
    out = mk(draft="Hi Ann,\n\nThe plan is at https://docs.example.com/plan and ready.\n\nThanks")
    check("2 create: a URL inside a sentence passes", rd(gid_of(out))["metadata"].get("draft", "").count("https://docs.example.com/plan") == 1, out[:200])
    out = mk(draft="Hi Ann,\n\nThe plan is attached.\n\nThanks")
    check("2 create: a draft with no URL passes", gid_of(out) != "", out[:200])
    out = mk(draft=EMAIL, links=LINKS)
    check("2 create: a real email body whose signature ends in a website line passes (the website is not in links)", rd(gid_of(out))["metadata"].get("draft") == EMAIL, out[:200])
    refused("2 create: the same email with the Gmail-draft link above the signature is refused", lambda: mk(draft=EMAIL.replace("Could you confirm", GMAIL + "\n\nCould you confirm"), links=LINKS), *NAME)
    refused("2 create: the same email whose last line is a URL that links already holds is refused", lambda: mk(draft=EMAIL.replace(SITE, CANVAS), links=LINKS), *NAME)

    # ================================================================ 3. update
    OLD = BAD
    item(5, mover="team-back", needs=["team-back"], draft=OLD)
    upd(5, next="team-back: another step")
    check("3 update: an update that leaves the draft out saves, the old draft with its URL stays", mt(5).get("draft") == OLD and "another step" in str(mt(5).get("next")), mt(5))
    upd(5, draft=OLD, next="team-back: one more")
    check("3 update: sending the stored draft again is no change and saves", mt(5).get("draft") == OLD and "one more" in str(mt(5).get("next")), mt(5))
    upd(5, draft=OLD + "\n", next="team-back: third")
    check("3 update: the same text with a trailing blank line is no change", mt(5).get("draft") == OLD and "third" in str(mt(5).get("next")), mt(5))
    refused_nw("3 update: a changed draft that still holds the line is refused naming links", 5, lambda: upd(5, draft=OLD.replace("reply soon", "reply by Friday")), *NAME)
    refused_nw("3 update: a changed draft with a new link line is refused", 5, lambda: upd(5, draft="Hi\n\nShort.\nCanvas: " + CANVAS + "\n\nThanks\nA\nB\nC\nD\nE"), *NAME)
    upd(5, draft="Hi Ann,\n\nThe plan is at https://docs.example.com/plan.\n\nThanks")
    check("3 update: a changed draft with the URL in a sentence passes", "plan." in mt(5)["draft"], mt(5))
    item(6, mover="team-back", needs=["team-back"], draft=OLD)
    upd(6, draft="Hi Ann,\n\nThe plan is attached.\n\nThanks")
    check("3 update: a changed draft with no URL passes", mt(6)["draft"].endswith("Thanks") and "https" not in mt(6)["draft"], mt(6))
    item(7, mover="team-back", needs=["team-back"], draft="Hi\n\nOld text.", links=LINKS)
    refused_nw("3 update: a changed draft whose last line is a URL in the item's stored links is refused", 7, lambda: upd(7, draft="Hi\n\nNew text.\n" + CANVAS), *NAME)
    upd(7, draft=EMAIL)
    check("3 update: the real email body with a signature website passes", mt(7)["draft"] == EMAIL, mt(7))
    upd(7, clear_draft=True)
    check("3 update: clear_draft needs no check", "draft" not in mt(7), mt(7))

    # ================================================================ 4. the tool text
    snap = json.loads(pathlib.Path(STACK, "tests/tool_text.snapshot.json").read_text(encoding="utf-8"))["tools"]
    for tool in ("create", "update"):
        d = snap[tool]["parameters"]["draft"]["description"]
        check(f"4 text: {tool}'s draft parameter says a link line is refused and names links", "Refused" in d and "links" in d and "link line" in d, d[:200])
        check(f"4 text: {tool} says the unchanged draft and the signature pass", "unchanged" in d and "signature" in d, d[:300])

    import shutil; shutil.rmtree(tmp, ignore_errors=True)
    print(("ok" if not fails else "FAILED") + f": draft link lines scenario, {len(ran)} checks" + (f", {len(fails)} failed" if fails else "")); sys.stdout.flush(); os._exit(1 if fails else 0)


_parts.main(__file__, "draft_head_links", [("head", part_head, []), ("link_lines", part_link_lines, [])])
