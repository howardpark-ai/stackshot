"""An item's draft: what it is and when it stops being offered.

Each part below was a suite of its own; tests/_parts.py runs each in a child process of its own (a fresh interpreter, scratch folder and config), so no part sees another's state.

    tests/run-suite draft_rules  -> exit 0 / 1"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _parts, _env


def part_draft():
    """Scenario test for an item's draft (draft.py) — fixture
data, no live store, no network, no server socket.

  1  the field: create and update take `draft`, the text as written (many lines, Japanese, indentation), at most 20000 characters; get shows a `draft:` block, the brief only says it is there;
     clear_draft=true and draft="none" remove it; a clear does not go with a new text; a close and his Done drop it; a completed item takes none
  2  the page: the item page draws the draft inside the Your step block (inside the step that uses it, labelled "Message to paste", "Email text to paste" for an email, never "Draft") as one code-style block with a Copy button, escaped, its lines kept; a draft on an item that is not in that block still
     shows; the home row's Your move entry puts it under the step line, labelled "Message to paste" with the same Copy; an Agents row does not
  3  the write guard: an update (step=, which stores your-step; an old your-step item is fixture data) that leaves an item in your-step with the owner as the mover, whose step names a text to post, send or paste (Japanese and English stems), is refused
     unless the item has a draft (stored or in the write) or its step or description links the document; the refusal is one line that names `draft` and the link; a write that sets none of
     step, mover or draft is never held up by it; [model] guards = false skips it
  4  the mirror: the issue body carries the draft in a code block; a change says "draft set", "draft edited" or "draft cleared"
  6  the tool text: create and update name draft (and clear_draft) in their parameters and their descriptions

    tests/run-suite draft_rules        → exit 0 / 1"""
    import html, json, os, re, subprocess, sys, pathlib, time, logging
    SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
    import _scratch, _instance
    tmp = _scratch.mkdtemp(prefix="draft-"); T = pathlib.Path(tmp)
    toml = _instance.apply(_instance.base_toml(), keywords=True)
    toml, n = re.subn(r'(?m)^transcripts = .*$', f'transcripts = ["{tmp}/no-such-root", "{tmp}/transcripts"]', toml); assert n == 1
    # this suite is about the draft text, its writes replace next wholesale; the checklist has its own suite: checklist
    _env.write(tmp, toml, prefixes=True, person=True, require_marks=False)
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
    from stackshot.web.tools import create as _wt_create
    from stackshot.web.tools import get as _wt_get
    from stackshot.web.tools import update as _wt_update
    from stackshot.web.ui import render as ui_render
    _env.no_publish()
    _env.no_owing_note()
    _env.notices()
    upd = lambda i, sender="home-front", **kw: _update_svc._update(f"a{i}", sender=sender, **kw)
    get = lambda i: _wt_get.stackshot_get(f"a{i}")
    GUARDS = _cfg.CFG.setdefault("model", {})

    JA = "こんにちは、オリバーです。\n\n  - 第一: 日程はそのままです。\n  - 第二: <b>リンク</b>は https://example.com/a?b=1&c=2 です。\n\nよろしくお願いします。\nThanks, Alex."
    POST = "Post the message in #general (the text is on the item)"

    # ================================================================ the helpers
    check("1 helper: normalize keeps the text as written (indent, blank lines, Japanese), makes the breaks \\n and drops the blank lines around it", D.normalize("\r\n \n" + JA.replace("\n", "\r\n") + "\r\n\r\n  \n") == JA, repr(D.normalize("\r\n \n" + JA + "\n\n")))
    check("1 helper: …and keeps a first line's own indentation", D.normalize("\n    code\nline") == "    code\nline", repr(D.normalize("\n    code\nline")))
    check("1 helper: none, clear and - clear; an empty value is not a clear", all(D.is_clear(x) for x in ("none", " Clear ", "-")) and not D.is_clear("") and not D.is_clear("none of them"))
    check("1 helper: fenced uses a fence longer than any run of backticks in the text", D.fenced("a ``` b") == "````\na ``` b\n````" and D.fenced("plain") == "```\nplain\n```", D.fenced("a ``` b"))
    for w in ("投稿", "送信", "転送", "貼り付け", "返信", "下書き", "メッセージ", "メール", "Eメール", "文書を 上げる", "文書 作成", "文書は 別に", "送る", "送り先", "共有", "チームに共有"):
        check(f"3 stem: Japanese {w!r} names a text", D.names_text(f"チャンネルに {w} する") != "" or D.names_text(w) != "", w)
    for w in ("post", "Post the update", "send it", "sends", "sending", "sent", "paste this", "pasted", "reply to Kim", "replied", "draft the note", "drafts", "message Kim", "messages", "email Kim", "e-mail Kim", "emailed", "posting", "share", "Share the note with Kim", "sharing it", "forward the email to Kim", "forwarded", "submit the text to the portal", "submitted"):
        check(f"3 stem: English {w!r} names a text", D.names_text(w) != "", w)
    for w in ("文書化する", "電子文書管理", "文書名", "文書類", "run `git send-email x`", "open https://example.com/send/now", "read the post-mortem", "install postgres", "check the error message", "the commit message is wrong",
              "read the log message", "run it and send me the output", "send back the result", "reply here when done", "message me when it is done", "email me the log", "画面共有をオンにする", "画面共有", "送別会に行く", "share your screen", "share the screen", "going forward we", "look forward to it", "moving forward", "submit the form", "submit a PR", "submit the pull request", "restart the server", "approve the PR", "Sign the contract", "sala reauth box-a"):
        check(f"3 stem: {w!r} is no text to post", D.names_text(w) == "", D.names_text(w))
    for w in ("Approve the bank transfer batch Alex submitted today", "Approve the invoice the vendor sent", "Check the figures Kim has posted", "Approve the batch that was submitted on Monday"):
        check(f"3 past: {w!r} only mentions what was done, so it asks for no text", D.names_text(w) == "", D.names_text(w))
    for w, hit in (("Approve it, then send the reply to Alex", "send"), ("Approve the batch Alex submitted, then send the reply", "send"), ("Submit the text Alex sent", "Submit"), ("Submitted copy goes to Kim", "Submitted"),
                   ("Get the report submitted today", "submitted"), ("Have the note sent to Kim", "sent"), ("Make sure the summary is posted", "posted"), ("The notice needs to be emailed", "emailed")):
        check(f"3 past: {w!r} still asks for the text", D.names_text(w) == hit, D.names_text(w))
    for w in ("Could someone share feedback", "Let's share feedback with Kim", "Do share feedback with Kim", "Go share minutes with Kim", "Before Monday share feedback with Kim", "Afterwards share feedback with Kim",
              "Review, then quickly share the notes", "By Friday share these with Kim", "By Friday share that with Kim", "By Friday share results with Kim", "Review the notes & share feedback",
              "Review the notes / share feedback", "1) share feedback with Kim", "Kim shares minutes of the call", "Before Dec 24 share feedback with Kim", "Have her share feedback",
              "議事録 share お願い", "チームに資料を share してください", "報告書 submitted 対応", "We want the report submitted by Friday", "I'd like the summary emailed to Kim", "Kim wants the deck shared",
              "Return the signed NDA, scanned and emailed to Kim", "Sign the letter and return it emailed to Kim", "Due Friday: signed NDA emailed to legal",
              "The signed consent should go to the bank emailed by Friday", "Have sent to Kim the signed copy"):
        check(f"3 request: {w!r} still asks for the text", D.names_text(w) != "", D.names_text(w))
    for w in ("Sign the prior written consent for Acme's preferred share issuance, and the notice-period waiver", "Approve the share transfer", "Sign for 500 shares", "Confirm Kim's share of the round",
              "Check the common share price"):
        check(f"3 noun: {w!r} names shares, not an act of sharing", D.names_text(w) == "", D.names_text(w))
    for w, hit in (("Share the update in #general", "Share"), ("Sign it, then share the copy with Kim", "share"), ("Please share it", "share"), ("By Friday share the deck", "share"),
                   ("Kim: share minutes of the call", "share"), ("Sign the share issuance and share the copy", "share")):
        check(f"3 noun: {w!r} still asks for the text", D.names_text(w) == hit, D.names_text(w))
    check("3 link: a GitHub issue, PR or commit link cannot hold the text", not D.has_link("see https://github.com/example-owner/stackshot/pull/9") and not D.has_link("https://github.com/o/r/issues/5#issuecomment-1")
          and not D.has_link("[c](https://github.com/o/r/commit/abc123)") and not D.has_link("https://www.github.com/o/r/pulls", "https://github.com/o/r/commits/main"), None)
    check("3 link: …a doc, Drive, Notion, Slack, a file in a repo and the issues list's lookalikes still count", all(D.has_link(u) for u in (
          "https://docs.google.com/document/d/1/edit", "https://drive.google.com/file/d/1/view", "https://www.notion.so/x-123", "https://x.slack.com/archives/C1/p1", "https://github.com/o/r/blob/main/draft.md",
          "https://gist.github.com/o/1", "https://github.com/o/r/discussions/3", "https://example.com/issues/5")), None)
    check("3 link: …one that counts among ones that do not still counts", D.has_link("https://github.com/o/r/pull/1 and https://docs.google.com/document/d/1"), None)
    BU = str(_cfg.get("instance", "board_url") or "").rstrip("/")
    check("3 link: the board's own links (the configured public base URL) cannot hold it", bool(BU) and not D.has_link(BU + "/items/12") and not D.has_link(BU) and D.has_link(BU + ".evil.example/x") and D.has_link("https://other.example/" + BU), BU)
    check("3 stem: a link in the text is found; a bare word is not", D.has_link("see https://docs.google.com/d/1") and D.has_link("x", "[doc](http://example.com/x)") and not D.has_link("see the doc", "ftp://x", None))

    # ================================================================ 1. the field
    out = _wt_create._create(subject="[home] filed with a draft", description=DESC, project="projects/alpha", owner="home-front", next="team-back: build it", needs=["team-back"], draft=JA)
    gid = (re.match(r"created (\w\d+)", out) or [0, ""])[1]
    (T / f"store/{gid[0]}").mkdir(exist_ok=True) if gid else None
    check("1 field: create stores the draft as written, many lines, Japanese and indentation", bool(gid) and rd(gid)["metadata"].get("draft") == JA, (out[:200], gid))
    g = _wt_get.stackshot_get(gid)
    check("1 field: get shows it as a `draft:` block, every line as written", "\ndraft:\n" + JA + "\n" in "\n" + g + "\n", g)
    item(1, needs=["team-back"], next="team-back: build it", draft=JA)
    bf = _get_tool._fmt(json.loads(raw(1)) | {"gid": "a1"}, brief=True)
    check("1 field: the brief only says the draft is there (it loads into every session)", "draft: 7 lines" in bf and "オリバー" not in bf, bf)
    item(2, needs=["team-back"], next="team-back: build it")
    out = upd(2, draft=JA + "\r\n\r\n")
    check("1 field: update sets it; the line breaks are made \\n and the blank lines after it dropped", mt(2).get("draft") == JA and "draft:\n" + JA in out, mt(2).get("draft"))
    check("1 field: a draft write is a filing edit: no clock moves", rd(2)["state_updated"] == now0 - 3 * H and rd(2)["confirmed"] == now0 - 3 * H, rd(2))
    out = upd(2, draft="a second text\nof two lines")
    check("1 field: update replaces it", mt(2)["draft"] == "a second text\nof two lines", mt(2))
    upd(2, priority="p1")
    check("1 field: a write that leaves draft out keeps it", mt(2)["draft"] == "a second text\nof two lines", mt(2))
    upd(2, clear_draft=True)
    check("1 field: clear_draft=true removes it", "draft" not in mt(2) and "draft:" not in get(2), mt(2))
    upd(2, draft="again")
    upd(2, draft="none")
    check("1 field: draft=\"none\" removes it too", "draft" not in mt(2), mt(2))
    upd(2, draft="again"); upd(2, draft="-")
    check("1 field: …and \"-\", like the ask", "draft" not in mt(2), mt(2))
    refused_nw("1 field: a clear does not go with a new text", 2, lambda: upd(2, draft="new", clear_draft=True), "clear_draft", "does not go with")
    upd(2, draft="x" * D.MAX)
    check("1 field: a draft of exactly the cap is stored", len(mt(2)["draft"]) == D.MAX, len(mt(2).get("draft", "")))
    refused_nw("1 field: a draft over the cap is refused, naming the cap", 2, lambda: upd(2, draft="x" * (D.MAX + 1)), "draft is at most 20000 characters", "20001")
    refused("1 field: a create over the cap is refused", lambda: _wt_create._create(subject="[home] too long", description=DESC, project="projects/alpha", owner="home-front", next="team-back: x", needs=["team-back"], draft="y" * (D.MAX + 1)), "draft is at most")
    refused_nw("1 field: a draft that is not a string is refused", 2, lambda: upd(2, draft=["a", "b"]), "draft is a string")
    item(3, needs=["team-back"], next="team-back: build it", draft="to post")
    upd(3, status="completed", outcome="done", reason="finished", description="- It shipped\n- Closed as done\n- Nothing left")
    check("1 field: a close drops the draft", "draft" not in mt(3) and rd(3)["status"] == "completed", mt(3))
    refused("1 field: a completed item takes no draft", lambda: upd(3, draft="late"), "completed item keeps no draft")
    refused("1 field: …nor one passed with the close", lambda: upd(2, status="completed", outcome="done", reason="finished", description="- It shipped\n- Closed as done\n- Nothing left", draft="late"), "completed item keeps no draft")
    # his Done
    item(4, needs=["team-back"], mover="Oliver", then="team-back", state="your-step", step="paste the text from the item page into #general", draft="the text to paste")
    r = answer_svc._answer("a4", "", "", "done")
    check("1 field: his Done drops the draft with the step", r == "done" and "draft" not in mt(4) and "state" not in mt(4), (r, mt(4)))

    # ================================================================ 3. the write guard
    item(10, needs=["team-back"], next="team-back: build it")
    refused_nw("3 guard: your-step whose step posts a text, no draft, no link: refused in one line that names draft and the link", 10, lambda: upd(10, step=POST), "a10: the step asks", "draft=", "an https:// link", "\"Post\"")
    try:
        upd(10, step=POST)
    except Exception as e:
        check("3 guard: …a single line", "\n" not in str(e).strip() and str(e).startswith("Refused: "), str(e))
    for stem, step in (("投稿", "チャンネルに投稿する"), ("送信", "チームに送信する"), ("転送", "内容を転送"), ("貼り付け", "本文を貼り付け"), ("返信", "田中さんに返信"), ("下書き", "下書きを確認して出す"),
                       ("文書", "お知らせ 文書を 上げる"), ("メッセージ", "スラックのメッセージ"), ("メール", "メール一通"), ("送る", "ファイルを送る"), ("send", "Send the note to Kim"), ("paste", "Paste it into the doc"), ("reply", "Reply on the thread"),
                       ("draft", "Review the draft and ship it"), ("message", "Message Kim"), ("email", "Email Kim today")):
        refused_nw(f"3 guard: {stem!r} in the step is refused without a draft", 10, lambda step=step: upd(10, step=step), "draft=")
    out = upd(10, step=POST, draft=JA)
    check("3 guard: …with the draft in the same write it stands", mt(10).get("state") == "your-step" and mt(10)["draft"] == JA and "state: your-step" in out, mt(10))
    item(11, needs=["team-back"], next="team-back: build it", draft=JA)
    upd(11, step=POST)
    check("3 guard: …and with a draft already stored", mt(11).get("state") == "your-step", mt(11))
    item(12, needs=["team-back"], next="team-back: build it")
    upd(12, step=POST + " — text: https://docs.google.com/document/d/1abc/edit")
    check("3 guard: a link in the step is the alternative", mt(12).get("state") == "your-step" and "draft" not in mt(12), mt(12))
    item(19, needs=["team-back"], next="team-back: build it")
    refused_nw("3 guard: a PR link in the step is no document that holds the text", 19, lambda: upd(19, step=POST + " (see https://github.com/example-owner/stackshot/pull/9)"), "draft=", "GitHub issue or PR link does not count")
    refused_nw("3 guard: …nor a link to a board item", 19, lambda: upd(19, step=POST + " " + BU + "/items/12"), "draft=")
    upd(19, step="Share the figures: https://docs.google.com/document/d/1abc/edit")
    check("3 guard: …a doc link does, and share is a stem", mt(19).get("state") == "your-step", mt(19))
    item(13, desc="- The text is in https://docs.google.com/document/d/1abc/edit\n- Done when posted", needs=["team-back"], next="team-back: build it")
    upd(13, step=POST)
    check("3 guard: …and a link in the description", mt(13).get("state") == "your-step", mt(13))
    item(14, needs=["team-back"], next="team-back: build it")
    upd(14, step="In PowerShell run the command in your Next line and say done", next="team-back: build it\nOliver: run `ssh -t box-a 'sala op reauth box-a --words send'` in PowerShell")
    check("3 guard: a step that points at a command in Next, or names no text, needs no draft (code spans are not prose)", mt(14).get("state") == "your-step", mt(14))
    item(15, needs=["team-back"], next="team-back: build it")
    upd(15, step="Sign the contract and say done")
    check("3 guard: …plain words that name no text", mt(15).get("state") == "your-step", mt(15))
    item(901, needs=["team-back"], next="team-back: build it")
    upd(901, step="Approve the bank transfer batch Alex submitted today")
    check("3 guard: …a mention of what another person submitted asks for none either", mt(901).get("state") == "your-step", mt(901))
    item(902, needs=["team-back"], next="team-back: build it")
    upd(902, step="Sign the prior written consent for Acme's preferred share issuance, and the notice-period waiver")
    check("3 guard: …nor does share as a noun", mt(902).get("state") == "your-step", mt(902))
    item(903, needs=["team-back"], next="team-back: build it")
    refused_nw("3 guard: …share as the act still does", 903, lambda: upd(903, step="Share the update in #general"), "draft=")
    # a write that sets none of step, state, mover, draft is never held up
    item(16, needs=["team-back"], state="your-step", step=POST, mover="Oliver", then="team-back", next="Oliver: post it")
    upd(16, priority="p1")
    check("3 guard: an unrelated write to an old your-step item with no draft is not held up", mt(16).get("priority") == "p1", mt(16))
    upd(16, next="Oliver: post it, then tell team-back")
    check("3 guard: …nor a write of next", "tell team-back" in mt(16)["next"], mt(16))
    upd(16, description="- A thing\n- It lives here\n- Done when posted")
    check("3 guard: …nor a write of the description", "posted" in rd(16)["description"], rd(16)["description"])
    refused_nw("3 guard: a write that sets the step on it is judged", 16, lambda: upd(16, step="Send the update to Kim"), "draft=")
    refused_nw("3 guard: …and so is one that sets the mover to the owner", 16, lambda: upd(16, mover="Oliver"), "draft=")
    upd(16, draft=JA)
    check("3 guard: a draft written on it satisfies the guard", mt(16)["draft"] == JA, mt(16))
    refused_nw("3 guard: clearing the draft off a step that posts a text is refused", 16, lambda: upd(16, clear_draft=True), "draft=")
    upd(16, clear_draft=True, step=POST + " https://example.com/doc")
    check("3 guard: …unless the step links the document in the same write", "draft" not in mt(16), mt(16))
    # an agent's stored mover is not his step
    check("3 guard: problem(): a stored mover that is an agent is not his step", D.problem({"status": "open", "metadata": {"state": "your-step", "step": POST, "mover": "team-back"}}) == "")
    check("3 guard: problem(): a stored mover that is the owner is", "draft=" in D.problem({"status": "open", "metadata": {"state": "your-step", "step": POST, "mover": "Oliver"}}))
    check("3 guard: problem(): any other state, and a closed item, are not judged", D.problem({"status": "open", "metadata": {"state": "doing", "step": POST}}) == "" and D.problem({"status": "completed", "metadata": {"state": "your-step", "step": POST}}) == "")
    # guards off
    item(17, needs=["team-back"], next="team-back: build it")
    GUARDS["guards"] = False
    upd(17, step=POST)
    check("3 guard: [model] guards = false skips it, as the other write guards", mt(17).get("state") == "your-step" and "draft" not in mt(17), mt(17))
    GUARDS["guards"] = True
    # (the client API's state route is retired: retired_inputs scenario covers its refusal)

    # ================================================================ 2. the page
    bd = ui_render.Board(f"{tmp}/store")
    BOX = {"action": "/items/a4/answer", "token": "TOKEN", "sent": ""}
    page = lambda i, **kw: ui_render.Board(f"{tmp}/store").item_html(f"a{i}", **kw)
    item(20, subject="[home] post it", mover="Oliver", then="team-back", needs=["team-back"], state="your-step", step=POST, draft=JA, next="team-back: check it")
    p20 = page(20, answer=BOX)
    blk = re.search(r'<div class="iask istep"><b>Your step</b><div class="istepbody">(.*?)</div></div><form class="ianswer"', p20, re.S)
    check("2 page: the Your step block holds the draft under a \"Message to paste\" label with the Copy button just beside it", bool(blk) and '<div class="draft"><div class="dhead"><b class="dlab">Message to paste</b><button type="button" class="b copy" aria-label="Copy the message to paste">Copy</button></div><pre><code>' in blk.group(1) and ">Draft<" not in blk.group(1), (blk.group(1) if blk else p20[:600]))
    check("2 page: ...and it is no command block (not .cmd, so not monospace)", bool(blk) and 'class="cmd' not in blk.group(1) and "draft below" not in p20.lower(), None)
    code = re.search(r'<div class="draft"><div class="dhead">.*?<pre><code>(.*?)</code></pre>', p20, re.S).group(1)
    check("2 page: the text is escaped and keeps every line, space and Japanese character", html.unescape(code) == JA and "<b>リンク</b>" not in code and "&lt;b&gt;リンク&lt;/b&gt;" in code and "\n\n  - 第一" in code, code)
    check("2 page: ...and sits right under the step's own text, before the note box and the buttons", p20.index("Post the message") < p20.index('<b class="dlab">Message to paste</b>') < p20.index('<form class="ianswer"') < p20.index('name="act" value="note"') < p20.index('name="act" value="done"'), None)
    CSS = ui_render.Board(f"{tmp}/store")._css()
    DPRE = CSS.split(".draft pre{")[1].split("}")[0]
    check("2 page: the Copy script and the block's style are on the page", "closest('button.copy')" in p20 and "navigator.clipboard" in p20 and "select" in p20 and ".cmd button.copy{" in CSS and "white-space:pre-wrap" in CSS, None)
    check("2 page: the draft's text takes the page's own font and keeps its breaks; a command block stays monospace", "font:inherit" in DPRE and "white-space:pre-wrap" in DPRE and "overflow-wrap:anywhere" in DPRE and "font:inherit" in CSS.split(".draft pre code{")[1].split("}")[0] and "font" not in CSS.split(".cmd pre code{")[1].split("}")[0], DPRE)
    check("2 page: the copy script reads a draft's text from its own block, beside the label", "closest('.draft')" in p20, None)
    item(25, mover="Oliver", then="team-back", needs=["team-back"], state="your-step", step="Post the message in the channel, then run `uv run x y`", draft=JA, next="team-back: check it")
    p25 = page(25, answer=BOX)
    check("2 page: with a command in the step too, the draft sits between the step's text and the command block", p25.index("Post the message") < p25.index('<b class="dlab">Message to paste</b>') < p25.index('<div class="cmd"><pre><code>uv run x y'), p25[p25.find("Your step"):][:900])
    p20b = page(20)
    check("2 page: signed out, the step block still carries the draft", 'class="draft"' in p20b and "Your step" in p20b, None)
    HOST = "<script>alert(1)</script> & \"q\" <img src=x onerror=alert(1)>"
    item(21, mover="Oliver", then="team-back", needs=["team-back"], state="your-step", step=POST, draft=HOST, next="team-back: check it")
    p21 = page(21, answer=BOX)
    check("2 page: a hostile draft is only text", "<script>alert(1)</script>" not in p21 and "&lt;script&gt;alert(1)&lt;/script&gt; &amp; &quot;q&quot; &lt;img" in p21 and "<img src=x" not in p21, p21[p21.find('class="draft"') - 50:p21.find('class="draft"') + 400])
    item(22, mover="Oliver", then="team-back", needs=["team-back"], state="your-step", step="run `uv run x y` and say done", next="team-back: check it")
    p22 = page(22, answer=BOX)
    check("2 page: an item with no draft draws none", "Your step" in p22 and 'class="draft"' not in p22 and '>Draft<' not in p22, None)
    item(23, mover="team-back", needs=["team-back"], draft=JA, next="team-back: write it")
    p23 = page(23, answer=BOX)
    check("2 page: a draft on an item that is not in the Your step block is still drawn, in a block of its own", 'class="iask idraft"' in p23 and 'class="draft"' in p23 and "Your step" not in p23, p23[:300])
    item(24, status="completed", mover=None, draft="stale", outcome="done", reason="x")
    check("2 page: a closed item draws none", 'class="draft"' not in page(24, answer=BOX), None)

    # the home row
    b = ui_render.Board(f"{tmp}/store")
    pairs = b.home_pairs()
    ym = {r["gid"]: (r, m) for r, m in pairs[home.YOUR_MOVE]}
    aw = {r["gid"]: (r, m) for r, m in pairs[home.AGENTS]}
    r20 = b.home_row(*ym["a20"], home.YOUR_MOVE)
    item(26, mover="Oliver", then="team-back", needs=["team-back"], state="your-step", step="Post the message in the channel, then run `uv run x y`", draft=JA, next="team-back: check it")
    b = ui_render.Board(f"{tmp}/store")
    pairs = b.home_pairs()
    ym = {r["gid"]: (r, m) for r, m in pairs[home.YOUR_MOVE]}
    aw = {r["gid"]: (r, m) for r, m in pairs[home.AGENTS]}
    r20 = b.home_row(*ym["a20"], home.YOUR_MOVE)
    dr = re.search(r'<div class="draft hdraft"><details><summary><span class="dlab">Message to paste</span><button type="button" class="b copy" aria-label="Copy the message to paste">Copy</button></summary><pre><code>(.*?)</code></pre></details></div>', r20, re.S)
    check("2 home: a Your move row labels the draft \"Message to paste\" (never \"draft\"), Copy beside the label inside the summary, the text behind it", bool(dr) and html.unescape(dr.group(1)) == JA and "draft below" not in r20, r20[-900:])
    check("2 home: ...under the step line, before the note box, its arrow and the Done chip", r20.index("Post the message") < r20.index('class="draft hdraft"') < r20.index('<form class="hanswer hstep"') < r20.index('name="act" value="note"') < r20.index('name="act" value="done"'), r20[:900])
    check("2 home: ...and still inside the row's detail block", r20.index('class="ir-det"') < r20.index('class="draft hdraft"'), None)
    check("2 home: ...the step and its note box, arrow and Done chip are still the row's", 'name="act" value="note"' in r20 and "Done" in r20 and "Post the message" in r20, r20[:300])
    r26 = b.home_row(*ym["a26"], home.YOUR_MOVE)
    check("2 home: with a command in the step too, the draft sits between the step's text and the command block", r26.index("Post the message") < r26.index('class="draft hdraft"') < r26.index('<div class="cmd"><pre><code>uv run x y') < r26.index('<form class="hanswer hstep"'), r26[:1200])
    r21 = b.home_row(*ym["a21"], home.YOUR_MOVE)
    check("2 home: a hostile draft is only text on the row too", "<script>alert(1)</script>" not in r21 and "<img src=x" not in r21 and "&lt;script&gt;alert(1)&lt;/script&gt; &amp; &quot;q&quot; &lt;img" in r21 and 'class="draft hdraft"' in r21, r21[r21.find('class="draft hdraft"') - 50:][:500])
    check("2 home: a Your move row without a draft has no marker", "hdraft" not in b.home_row(*ym["a22"], home.YOUR_MOVE), None)
    check("2 home: an Agents row never carries it", "a23" in aw and "hdraft" not in b.home_row(*aw["a23"], home.AGENTS), None)
    check("2 home: the marker's style is in the page", ".hdraft{" in b._css() and ".hdraft summary{" in b._css(), None)

    # ================================================================ 4. the mirror (the issue carries the subject, open or closed and the description alone)
    it = json.loads(raw(20)); it["gid"] = "a20"
    body = ghsync.body_of("a20", it)
    check("4 mirror: the issue body does not carry the draft", "Draft" not in body and JA not in body, body[-600:])
    it2 = json.loads(raw(20)); it2["metadata"]["draft"] = "has ``` inside"
    none_ = json.loads(raw(20)); none_["metadata"].pop("draft")
    check("4 mirror: a draft set, edited or cleared is no change of what the issue carries: no GitHub write", ghsync.mirrored(none_) == ghsync.mirrored(it) == ghsync.mirrored(it2), None)

    # ================================================================ 6. the tool text
    import inspect
    from stackshot.web import snapshot_dir
    snap = snapshot_dir.read(pathlib.Path(STACK, "tests/tool_text.snapshot"))["tools"]
    check("6 text: create and update take draft, update clear_draft (the snapshot)", "draft" in snap["create"]["parameters"] and "draft" in snap["update"]["parameters"] and "clear_draft" in snap["update"]["parameters"], None)
    check("6 text: …as the functions do", {"draft"} <= set(inspect.signature(_wt_create.stackshot_create).parameters) and {"draft", "clear_draft"} <= set(inspect.signature(_wt_update.stackshot_update).parameters), None)
    for tool in ("create", "update"):
        d = snap[tool]["description"]
        check(f"6 text: {tool}'s description says what a draft is, the Copy button and that a post or send step needs one", "draft: the text exactly as it is to be posted, sent or pasted" in d and "Copy button" in d
              and "refused unless the item has a draft" in d and "an https:// link" in d and "post, send, paste" in d and "[keywords.draft]" in d and "email" in d
              and "sets the step or mover of an item so that it is his step" in d and "share, forward" in d and "a heuristic, not a complete list" in d and "GitHub issue, pull request or commit link" in d, d[-900:])
    check("6 text: get's lines carry the draft: label", "draft:" in snap["get"]["labels"], snap["get"]["labels"])

    import shutil; shutil.rmtree(tmp, ignore_errors=True)
    print(("ok" if not fails else "FAILED") + f": draft scenario, {len(ran)} checks" + (f", {len(fails)} failed" if fails else "")); sys.stdout.flush(); os._exit(1 if fails else 0)



def part_draft_retire():
    """Scenario test for when an item's draft stops being offered (draft.py, THE STEP IT SERVES) — fixture data, the tools called in-process, no live store, no network, no server socket.

A draft is offered for copying only while a step of the owner's that it could serve is open. Retiring it keeps the text: the item page, the home row, the answer frame and the sent-mail watch take none,
get says it is retired, and the update that retired it says so in its reply.

  1  a step of his dropped or ticked retires it; every view and read; the record; that step open again, or draft=, shows a draft
  2  several steps of his open: it stays until the last closes, and any of them open again shows it
  3  the same write: a reword, a replace, a new draft (the same text too) keep it; a tick with a new step retires it; a reopened step wins over what else that write ticks
  4  a draft stored before any step of his; a your-step withdrawn and replaced; a close and a clear
  5  a decision (Send / Change it / Leave it unsent): shown while asked, kept for sending in get after his answer, a re-ask, a withdrawn ask
  6  his Done and his note on a step
  7  items stored before the record: read as they stand, no write, no notice; the first write stores what was read
  8  the write guard, the ask's reference and the sent-mail watch
  9  after his answer get keeps printing the text until a new draft, a clear or the close: a later comment, a stale pick, another line of his, a Done, a shared step, a late pick, older items
  10 the guards read the draft as the save will leave it: a tick with a paste step in one write; a decision that offers Send over a retired draft
  11 a decision card carries the item's current draft: a draft replaced beside the ask keeps the ask, a new question after an answer names its draft, a retired draft shows beside a new ask
  12 a step that names a draft box his page does not draw: a note on the create or update reply, never a refusal

    tests/run-suite draft_rules        → exit 0 / 1"""
    import json, logging, os, pathlib, re, subprocess, sys, time

    SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
    import _scratch, _instance
    tmp = _scratch.mkdtemp(prefix="draftretire-"); T = pathlib.Path(tmp)
    toml = _instance.apply(_instance.base_toml())
    _env.write(tmp, toml, prefixes=True, person=True)
    for d in ("store/a", "fleet/a", "state","brain/projects", "secrets"): (T / d).mkdir(parents=True)
    OWNER = "00000000-0000-4000-8000-000000000001"
    now = time.time(); H = 3600.0
    (T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "testbox", "claude": "1.0.0"}))
    (T / "fleet/a/sessions.json").write_text(json.dumps({OWNER: {"name": "home-agent", "machine": "a", "seen": now}}))
    (T / "store/projects.json").write_text(json.dumps({"pages": {"projects/alpha": {"title": "Alpha", "name": "Alpha", "org": "home", "tags": [], "type": "project",
                                                                                    "session": "home-agent", "status": "active", "board": [], "board_open": 0}}}))
    (T / "brain/projects/alpha.md").write_text("---\ntitle: Alpha\n---\n\n# Alpha\n")
    (T / "store/next-id").write_text("900"); (T / "store/anchors.json").write_text("{}")
    DESC = "- Goal: A thing, finished when it works"
    AG = "home-agent: build it"
    A, B, C = "Oliver: run the first check", "Oliver: confirm the second check", "Oliver: look at the third check"
    TEXT = "the first line to copy\n\n  - and a second one"
    ASK = "Decide: whether to send the note now · Recommend: send · Stakes: a day either way · By: no date"
    ASK2 = "Decide: whether to send the shorter note · Recommend: send · Stakes: a week either way · By: no date"
    OPTS = [{"label": "Send", "line": "Send the note as written", "recommended": True}, {"label": "Change it", "line": "Change the wording first", "recommended": False},
            {"label": "Leave it unsent", "line": "Drop the note", "recommended": False}]


    def item(i, status="open", **meta):
        (T / f"store/a/{i}.json").write_text(json.dumps({"id": str(i), "subject": f"[home] item a{i}", "description": DESC, "status": status, "updated": now - 3 * H, "state_updated": now - 3 * H,
                                                         "confirmed": now - 3 * H, "metadata": {"owner": OWNER, "project": "projects/alpha", "needs": ["home-agent"], "next": AG, **meta}}))


    git = lambda *a: subprocess.run(["git", "-C", f"{tmp}/store", "-c", "user.name=t", "-c", "user.email=t@example.invalid", *a], check=True, capture_output=True)
    git("init", "-q"); git("add", "-A"); git("commit", "-q", "-m", "fixture")
    sys.path.insert(0, STACK); logging.disable(logging.INFO)
    fails = []; ran = []
    def check(name, cond, got=None):
        ran.append(name)
        if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:900]}" if got is not None else ""))
    def rd(i): return json.loads((T / f"store/a/{i}.json").read_text())
    mt = lambda i: rd(i)["metadata"]
    raw = lambda i: (T / f"store/a/{i}.json").read_text()

    from stackshot.web import server; from stackshot.web.tools import anchors as _wt_anchors; from stackshot.web.tools import route as _wt_route; from stackshot.model import draft as D; from stackshot.model import draft_boxes as DB; from stackshot.model import steps as S
    from stackshot.web import home; from stackshot.web.ui import render as ui_render; from stackshot.web.ui import answer_frame; from stackshot.model import ask_leaves as AL
    from stackshot.service import answer as answer_svc, gates, sent_match, writes
    from stackshot.service import asks as asks_svc
    from stackshot.service import update as _update_svc
    from stackshot.web import publish as _web_publish
    from stackshot.web.tools import create as _wt_create
    from stackshot.web.tools import get as _wt_get
    from stackshot.web.tools import update as _wt_update
    _env.no_publish()
    _env.no_owing_note()
    told = []
    _env.notices(lambda *a, **k: told.append(a))
    upd = lambda i, sender="home-agent", **kw: _update_svc._update(f"a{i}", sender=sender, **kw)
    get = lambda i: _wt_get.stackshot_get(f"a{i}")
    brief = lambda i: _wt_get._fmt(rd(i) | {"gid": f"a{i}"}, brief=True)
    nx = lambda *lines: "\n".join(lines)
    RETIRED_REPLY = "this write retired the draft"
    STILL_REPLY = "draft stays retired"
    BOX = lambda i: {"action": f"/items/a{i}/answer", "token": "TOKEN", "sent": ""}
    page = lambda i: ui_render.Board(f"{tmp}/store").item_html(f"a{i}", answer=BOX(i))


    def row(i):
        """the item's home row, wherever it is listed ("" when no list has it)"""
        b = ui_render.Board(f"{tmp}/store")
        for where, pairs in b.home_pairs().items():
            for r, m in pairs:
                if r["gid"] == f"a{i}":
                    return b.home_row(r, m, where)
        return ""


    def offered(name, i, text=TEXT):
        p, g = page(i), get(i)
        check(f"{name}: offered — the page has the Copy block, get the text, the brief says it is there",
              'class="draft"' in p and "\ndraft:\n" + text + "\n" in "\n" + g + "\n" and "(get shows it)" in brief(i) and not D.retired(rd(i)), (g, mt(i), 'class="draft"' in p))


    def gone(name, i, text=TEXT):
        p, g, h, bf = page(i), get(i), row(i), brief(i)
        first = text.split("\n")[0]
        check(f"{name}: no view offers it — no block on the page or the home row, no text in get or the brief", 'class="draft' not in p and 'class="draft' not in h and "\ndraft:\n" not in g and first not in g and first not in bf, (g, h[-300:]))
        check(f"{name}: …and the text is kept on the item, said retired by get", mt(i).get("draft") == text and "draft: retired, its step is closed" in g and "draft: retired" in bf and D.of(rd(i)) == "", (g, mt(i)))


    # ================================================================ 1. dropped, ticked, reopened
    item(1, next=nx(AG, A), draft=TEXT)
    offered("1 an open step of his", 1)
    ref0 = ui_render.question_ref(rd(1) | {"gid": "a1"})
    was_hist = page(1).count("draft cleared")
    out = upd(1, next=AG, dropped=[A])
    check("1 drop: the reply says the write retired the draft", RETIRED_REPLY in out and "stays stored" in out, out)
    gone("1 drop", 1)
    check("1 drop: the record holds the step that closed", mt(1).get("draft_retired") is True and mt(1).get("draft_closed") == [S.owner_key(A)], mt(1))
    check("1 drop: no line of History says the text was cleared, and the ask's reference reads the stored text as before", page(1).count("draft cleared") == was_hist and ui_render.question_ref(rd(1) | {"gid": "a1"}) == ref0, None)
    out = upd(1, priority="p1")
    check("1 drop: a later write keeps it retired and says nothing more", RETIRED_REPLY not in out and STILL_REPLY not in out and "draft: retired" in out, out)
    gone("1 later write", 1)
    out = upd(1, next=nx(AG, B))
    check("1 drop: another step of his does not bring it back, and the reply says to pass draft=", STILL_REPLY in out and "draft=" in out, out)
    gone("1 another step", 1)
    out = upd(1, next=nx(AG, B, A))
    offered("1 the dropped step open again", 1)
    check("1 reopen: the retired mark goes, no note", "draft_retired" not in mt(1) and RETIRED_REPLY not in out and STILL_REPLY not in out, (mt(1), out))
    item(2, next=nx(AG, A), draft=TEXT)
    upd(2, priority="p2")
    out = upd(2, next=AG, done=[A])
    check("1 tick: a done step retires it too", RETIRED_REPLY in out, out)
    gone("1 tick", 2)
    out = upd(2, draft=TEXT)
    offered("1 tick: draft= with the same text shows it again", 2)
    check("1 draft=: the record starts over", mt(2).get("draft_closed") == [] and "draft_retired" not in mt(2), mt(2))
    upd(2, priority="p3")
    offered("1 …and the next write does not retire it again (nothing of his closed in it)", 2)

    # ================================================================ 2. several steps of his
    item(3, next=nx(AG, A, B), draft=TEXT)
    out = upd(3, next=nx(AG, B), dropped=[A])
    offered("2 one of two dropped", 3)
    check("2 …no note", RETIRED_REPLY not in out, out)
    out = upd(3, next=AG, done=[B])
    check("2 the last one closed retires it", RETIRED_REPLY in out, out)
    gone("2 both closed", 3)
    upd(3, next=nx(AG, A))
    offered("2 the one that closed first, open again, shows it (it may be the one the draft served)", 3)
    out = upd(3, next=AG, dropped=[A])
    check("2 …and closing it again retires it again", RETIRED_REPLY in out, out)
    upd(3, next=nx(AG, B))
    offered("2 the other one open again shows it too", 3)

    # ================================================================ 3. the same write
    item(4, next=nx(AG, A), draft=TEXT)
    out = upd(4, reword={A: "Oliver: run the first check on the new box"})
    offered("3 reword of his step", 4)
    check("3 reword: no note", RETIRED_REPLY not in out, out)
    item(5, next=nx(AG, A), draft=TEXT)
    out = upd(5, next=nx(AG, C), dropped=[A])
    offered("3 his step replaced by another in one write", 5)
    check("3 replace: no note", RETIRED_REPLY not in out, out)
    out = upd(5, next=AG, dropped=[C])
    check("3 …the replacement closed retires it", RETIRED_REPLY in out, out)
    upd(5, next=nx(AG, A))
    offered("3 …and the step it replaced, open again, shows it", 5)
    item(6, next=nx(AG, A), draft=TEXT)
    out = upd(6, next=nx(AG, C), done=[A])
    check("3 tick with a new step in the same write: retired", RETIRED_REPLY in out, out)
    gone("3 tick and add", 6)
    item(7, next=nx(AG, A), draft=TEXT)
    out = upd(7, next=AG, dropped=[A], draft="a new text")
    offered("3 a new draft set in the write that drops the old step", 7, "a new text")
    check("3 …no note", RETIRED_REPLY not in out, out)
    item(8, next=nx(AG, A), draft=TEXT)
    out = upd(8, next=AG, done=[A], draft=TEXT)
    offered("3 the same text passed again with the write that ticks", 8)
    item(9, next=nx(AG, A, B), draft=TEXT)
    out = upd(9, next=nx(AG, C), done=[A], dropped=[B])
    offered("3 one ticked, one replaced: kept (whose draft it is cannot be known)", 9)
    item(10, next=nx(AG, A), draft=TEXT)
    upd(10, next=AG, dropped=[A]); upd(10, next=nx(AG, B))
    out = upd(10, next=nx(AG, A), done=[B])
    offered("3 a reopened step wins over another the same write ticks", 10)

    # ================================================================ 4. before any step; your-step; close and clear
    item(11, draft=TEXT)
    offered("4 a draft with no step of his", 11)
    upd(11, priority="p1")
    offered("4 …after a write", 11)
    upd(11, next=nx(AG, A))
    offered("4 …then its step", 11)
    upd(11, next=AG, dropped=[A])
    gone("4 …then the step dropped", 11)
    POST = "Post the message in the channel"
    POST2 = "Paste the message into the tracker"
    item(12)
    upd(12, step=POST, draft=TEXT)
    offered("4 a your-step", 12)
    upd(12, step=POST2)
    offered("4 step= replaced by another step=", 12)
    out = upd(12, step="none", needs="home-agent")
    check("4 the step withdrawn retires it", RETIRED_REPLY in out and "state" not in mt(12), (out, mt(12)))
    gone("4 withdrawn", 12)
    upd(12, step=POST2)
    offered("4 the same step= again shows it", 12)
    out = upd(12, status="completed", outcome="done", reason="finished", description="- It shipped\n- Closed as done\n- Nothing left")
    check("4 a close drops the draft and its record, and the reply says so", not any(k in mt(12) for k in ("draft", "draft_closed", "draft_retired")) and "close drops the item's draft" in out and 'class="draft' not in page(12), (mt(12), out))
    upd(1, next=nx(AG, B), dropped=[A])
    upd(1, clear_draft=True)
    check("4 clear_draft drops the record with the text", not any(k in mt(1) for k in ("draft", "draft_closed", "draft_retired")) and "draft:" not in get(1), mt(1))
    out = _wt_create._create(subject="[home] filed with a draft", description=DESC, project="projects/alpha", owner="home-agent", next=nx(AG, A), needs=["home-agent"], draft=TEXT)
    gid = re.match(r"created (\w)(\d+)", out)
    made = json.loads((T / f"store/{gid[1]}/{gid[2]}.json").read_text())
    check("4 a create stores a draft that is offered, its record empty", made["metadata"].get("draft_closed") == [] and D.of(made | {"gid": gid[1] + gid[2]}) == TEXT, made["metadata"])

    # ================================================================ 5. a decision
    def ask(i, a=ASK, **kw):
        return upd(i, needs="decision", ask=a, options=OPTS, **kw)


    item(20)
    ask(20, draft=TEXT)
    offered("5 a decision with a draft", 20)
    check("5 …the answer frame and the home row show it while asked", 'class="draft' in row(20) and 'class="draft' in answer_frame.item_body(ui_render.Board(f"{tmp}/store"), rd(20) | {"gid": "a20"}, "open", ("q", "form")), row(20)[-400:])
    r = answer_svc._answer("a20", "Send", "", "")
    g = get(20)
    check("5 Send: no page offers it any more", r == "decision" and 'class="draft' not in page(20) and 'class="draft' not in row(20) and D.of(rd(20)) == "", (r, mt(20)))
    check("5 Send: get still shows the text, for the session that sends it", "draft: kept for sending (he answered on it" in g and TEXT in g, g)
    check("5 Send: the brief says so without the text", "draft: kept for sending" in brief(20) and "the first line" not in brief(20), brief(20))
    upd(20, next="home-agent: send the note")
    check("5 …and still does after the session's next write", TEXT in get(20) and "draft: kept for sending" in get(20), get(20))
    try:
        ask(20, ASK2)
        check("5 another question that offers Send with no draft= is refused", False, mt(20))
    except Exception as e:  # noqa: BLE001
        check("5 another question that offers Send with no draft= is refused", "draft=" in str(e) and D.of(rd(20)) == "" and "ask" not in mt(20), (str(e), mt(20)))
    ask(20, ASK2, draft="the shorter text")
    offered("5 …a re-ask with draft= shows the new text", 20, "the shorter text")
    item(21)
    ask(21, draft=TEXT)
    answer_svc._answer("a21", "Change it", "shorter please", "")
    check("5 Change it: kept for the session to rework", "draft: kept for sending" in get(21) and TEXT in get(21), get(21))
    gates._DECISION_AGAIN_S = 0                  # the same question may be asked again an hour after his answer; here at once
    ask(21)
    offered("5 …the same question asked again shows it", 21)
    item(22)
    ask(22, draft=TEXT)
    out = upd(22, clear_ask=True, clear_options=True, needs="home-agent")
    check("5 an ask the session withdraws retires it", RETIRED_REPLY in out, out)
    gone("5 withdrawn ask", 22)
    item(23)
    ask(23, draft=TEXT)
    out = ask(23, ASK2)
    offered("5 a changed question in one write keeps it", 23)
    item(24, next=nx(AG, A))
    upd(24, needs="decision", ask=ASK, options=OPTS, draft=TEXT)
    answer_svc._answer("a24", "Send", "", "")
    offered("5 an answer that leaves a step of his open keeps it offered", 24)
    # a card stored before the third option was renamed still carries "Don't send": its pick reads and acts as the new label's
    for i, label in ((25, "Don't send"), (26, "Leave it unsent")):
        item(i)
        upd(i, needs="decision", ask=ASK, options=[*OPTS[:2], {**OPTS[2], "label": label}], draft=TEXT)
        r = answer_svc._answer(f"a{i}", label, "", "")
        check(f"5 {label}: the pick is taken and recorded as the answer, the question is off his queue",
              r == "decision" and mt(i)["answers"][-1].get("choice") == label and "decision" not in (mt(i).get("needs") or []), (r, mt(i)))
        check(f"5 {label}: the draft is kept for the session, which drops it, and no page offers it",
              D.to_send(rd(i)) and D.of(rd(i)) == "" and 'class="draft' not in page(i), mt(i))
        upd(i, clear_draft=True)
        check(f"5 {label}: the session's clear_draft deletes the draft", "draft" not in mt(i), mt(i))

    # ================================================================ 6. his Done and Send note on a step
    item(30)
    upd(30, step=POST, draft=TEXT)
    r = answer_svc._answer("a30", "", "", "done")
    check("6 Done with no other step of his open drops the draft and its record", r == "done" and not any(k in mt(30) for k in ("draft", "draft_closed", "draft_retired")), (r, mt(30)))
    item(31, next=nx(AG, B))
    upd(31, step=POST, draft=TEXT)
    r = answer_svc._answer("a31", "", "", "done")
    check("6 Done ticks every open line of his, so the draft goes with them", r == "done" and "draft" not in mt(31), (r, mt(31)))
    item(32)
    upd(32, step=POST, draft=TEXT)
    r = answer_svc._answer("a32", "", "I will do it tomorrow", "note")
    check("6 a note that names a later time holds the item and keeps the text", r == "stepreply" and mt(32).get("until"), (r, mt(32)))
    offered("6 …still offered while his parked step stays open on the checklist (waits/parked_step.py)", 32)
    upd(32, step=POST)
    offered("6 …and the same step asked again shows it", 32)
    item(33, next=nx(AG, B))
    upd(33, step=POST, draft=TEXT)
    r = answer_svc._answer("a33", "", "the channel says forbidden", "note")
    check("6 a note that leaves another line of his open keeps the draft", r == "stepreply" and mt(33).get("draft") == TEXT, (r, mt(33)))
    offered("6 …and offers it beside that line", 33)
    item(34)
    upd(34, step=POST, draft=TEXT)
    r = answer_svc._answer("a34", "", "the channel says forbidden", "note")
    check("6 a note no session has judged yet leaves his step open and keeps the draft", r == "stepreply" and D.his_open(rd(34)) == {S.owner_key(f"Oliver: {POST}")} and mt(34).get("draft") == TEXT, (r, mt(34)))
    offered("6 …and offers it with that step", 34)
    n = next(i for i, s in enumerate(S.view(mt(34), keeper=OWNER), 1) if s["text"] == f"Oliver: {POST}")
    out = upd(34, done=[n])
    check("6 …the session's done on the step retires it, and the reply says so", not D.his_open(rd(34)) and RETIRED_REPLY in out, (out, mt(34)))
    gone("6 …done after his note", 34)
    item(35)
    upd(35, step=POST, draft=TEXT)
    answer_svc._answer("a35", "", "the channel says forbidden", "note")
    out = upd(35, dropped=[n])
    check("6 …the session's drop of the step retires it too", not D.his_open(rd(35)) and RETIRED_REPLY in out, (out, mt(35)))
    gone("6 …dropped after his note", 35)
    item(36)
    upd(36, step=POST, draft=TEXT)
    r = answer_svc._answer("a36", "", "I did it already", "note")
    check("6 a note that says he did it leaves nothing of his open, so it drops the draft and its record", r == "stepreply" and not D.his_open(rd(36)) and not any(k in mt(36) for k in ("draft", "draft_closed", "draft_retired")), (r, mt(36)))

    # ================================================================ 7. stored before the record
    def old(i, steps, **meta):
        """an item as an older server stored it: the checklist given, a draft and no record of it"""
        entries = [{"text": t, "status": s, **({} if s == "open" else {"by": "home-agent", "at": now - 2 * H})} for t, s in steps]
        item(i, steps=entries, next=nx(*[t for t, s in steps if s == "open"]), draft=TEXT, **meta)


    old(40, [(A, "dropped"), (AG, "open")])
    was = raw(40); n_told = len(told)
    gone("7 stale: his step dropped, only an agent's open", 40)
    check("7 …read at the view: nothing written, nothing told", raw(40) == was and len(told) == n_told and "draft_closed" not in mt(40), mt(40))
    old(41, [(A, "done"), (B, "open"), (AG, "open")])
    offered("7 an open step of his: shown", 41)
    old(42, [("home-agent: set it up", "done"), (AG, "open")])
    offered("7 no step of his ever: shown", 42)
    old(43, [(A, "done"), (AG, "open")], state="your-step", step=POST, mover="Oliver", then="home-agent")
    offered("7 a your-step still standing: shown", 43)
    old(44, [(A, "done"), (AG, "open")], needs=["decision"], ask=ASK, options=OPTS)
    offered("7 a decision still asked: shown", 44)
    old(45, [(AG, "open")])
    offered("7 a draft with no checklist of his: shown", 45)
    out = upd(40, priority="p1")
    check("7 the first write stores what was read and says nothing", mt(40).get("draft_retired") is True and mt(40).get("draft_closed") == [S.owner_key(A)] and RETIRED_REPLY not in out and STILL_REPLY not in out, (mt(40), out))
    gone("7 after the first write", 40)
    upd(40, next=nx(AG, A))
    offered("7 …the step open again shows it", 40)
    old(46, [(A, "dropped"), (AG, "open")])
    out = upd(46, next=nx(AG, B))
    check("7 a first write that adds another step of his does not bring a stale draft back", STILL_REPLY in out and RETIRED_REPLY not in out, out)
    gone("7 stale plus a new step", 46)
    old(47, [(A, "open"), (AG, "open")])
    out = upd(47, next=AG, dropped=[A])
    check("7 an older draft whose step this write drops: retired, said", RETIRED_REPLY in out, out)
    ARROWED = "Oliver: " + "whether to send the note now" + " → Send"
    old(48, [(ARROWED, "done"), (AG, "open")], answers=[{"kind": "decision", "choice": "Send", "ts": now - 2 * H, "ask": ASK, "by": "Oliver"}])
    g = get(48)
    check("7 an answered decision stored before the record: no page offers it, get keeps it for sending", D.of(rd(48)) == "" and 'class="draft' not in page(48) and "draft: kept for sending" in g and TEXT in g, g)
    upd(48, priority="p1")
    check("7 …after the first write too", "draft: kept for sending" in get(48) and mt(48).get("draft_retired") is True, mt(48))
    ask(48)
    offered("7 …and the same question asked again shows it", 48)
    item(49, status="completed", draft=TEXT, mover=None, outcome="done", reason="x")
    check("7 a closed item offers none", D.of(rd(49)) == "" and 'class="draft' not in page(49), None)

    # ================================================================ 8. the guard, the sent-mail watch, the server's own saves
    item(50)
    upd(50, step=POST, draft=TEXT)
    upd(50, step="none", needs="home-agent")
    try:
        upd(50, step="Send the note to Kim")
        check("8 guard: a step that names a text is refused on a retired draft", False, mt(50))
    except Exception as e:  # noqa: BLE001
        check("8 guard: a step that names a text is refused on a retired draft, saying why", "draft=" in str(e) and "retired" in str(e) and "\n" not in str(e).strip(), str(e))
    upd(50, step="Send the note to Kim", draft="for Kim")
    offered("8 guard: …with draft= it stands", 50, "for Kim")
    old(54, [(A, "dropped"), (AG, "open")])
    try:
        upd(54, step="Send the note to Kim")
        check("8 guard: a stale draft stored before the record does not pass a new step that names a text", False, mt(54))
    except Exception as e:  # noqa: BLE001
        check("8 guard: a stale draft stored before the record does not pass a new step that names a text", "retired" in str(e), str(e))
    MAIL = "Send Kim the note by email: https://docs.google.com/document/d/1/edit"
    item(51)
    upd(51, step=MAIL, draft="zebracrossing words for kim@example.invalid")
    view = lambda i: next((v for v in sent_match._views() if v["gid"] == f"a{i}"), None)
    msg = lambda i: sent_match.build_message(rd(i), {"to": [("Kim", "kim@example.invalid")], "cc": [], "subject": "s", "snip": "t"})
    check("8 sent-mail watch: an offered draft is read, its addresses too", "zebracrossing" in msg(51) and "kim@example.invalid" in view(51)["addrs"], (view(51), msg(51)))
    upd(51, step="none", needs="home-agent")
    MAIL2 = "Email Kim the summary: https://docs.google.com/document/d/2/edit"
    upd(51, step=MAIL2)
    check("8 sent-mail watch: a retired one is not", D.retired(rd(51)) and "<draft>(none)</draft>" in msg(51) and view(51) is not None and "kim@example.invalid" not in view(51)["addrs"], (view(51), msg(51), mt(51)))


    def closed_by_server(i):
        """a save of the server's own that drops his step, with no update call"""
        it = rd(i)
        it["metadata"]["steps"] = [{**s, "status": "dropped", "by": "home-agent", "at": now} if s["text"] == A else s for s in it["metadata"]["steps"]]
        it["metadata"]["next"] = AG
        writes.save(f"a{i}", it)


    old(52, [(A, "open"), (AG, "open")])
    closed_by_server(52)
    gone("8 a save of the server's own that closes his step retires it", 52)
    old(53, [(A, "open"), (AG, "open")])
    writes.save("a53", rd(53))
    offered("8 …and one that closes nothing keeps it", 53)

    # ================================================================ 9. an answered text is not lost before it is sent
    def refused(name, i, call, *words):
        """the write is refused, says each of `words`, and stores nothing"""
        was = raw(i)
        try:
            out = call()
        except Exception as e:  # noqa: BLE001
            check(name, all(w in str(e) for w in words) and raw(i) == was, str(e))
        else:
            check(name, False, out)


    def sending(name, i):
        g = get(i)
        check(f"{name}: get still prints the approved text, no page offers it", "draft: kept for sending" in g and TEXT in g and "draft: kept for sending" in brief(i) and D.of(rd(i)) == ""
              and 'class="draft' not in page(i) and 'class="draft' not in row(i), (g, mt(i)))


    def sent(i, choice="Send", **kw):
        item(i, **kw)
        ask(i, draft=TEXT)
        answer_svc._answer(f"a{i}", choice, "", "")


    LATER = "Oliver: open the settings page"
    sent(60)
    answer_svc._answer("a60", "", "one more thought", "comment")
    sending("9 a comment after Send", 60)
    sent(61)
    r = answer_svc._answer("a61", "Change it", "on second thought", "")
    check("9 a second pick on the answered question is kept as a comment", r == "stalenote" and mt(61)["answers"][-1]["kind"] == "comment", (r, mt(61)))
    sending("9 a stale second pick", 61)
    sent(62)
    upd(62, next=nx(AG, LATER))
    upd(62, next=AG, dropped=[LATER])
    sending("9 another line of his added and dropped", 62)
    sent(63, next=nx(AG, A))
    offered("9 Send with another line of his open", 63)
    upd(63, next=AG, dropped=[A])
    sending("9 …that line dropped later", 63)
    sent(64)
    upd(64, step="Open the settings page and switch it on")
    r = answer_svc._answer("a64", "", "", "done")
    check("9 Done on a later step of his", r == "done" and mt(64).get("draft") == TEXT, (r, mt(64)))
    sending("9 …after that Done", 64)
    item(65, draft=TEXT, draft_closed=[S.owner_key(A)], draft_retired=True, ask_left={"at": now, "ask": ASK, "how": "word", "why": "no answer", "by": "", "draft": TEXT})
    r = answer_svc._answer("a65", "Send", "", "")
    check("9 a pick on an ask the server took off is kept as a comment", mt(65)["answers"][-1]["kind"] == "comment", (r, mt(65)))
    sending("9 …and its text stays readable", 65)
    sent(66)
    upd(66, draft="the paste text", step=POST)
    check("9 a new draft= is a new text: the answered mark goes", "draft_answered" not in mt(66), mt(66))
    answer_svc._answer("a66", "", "", "done")
    check("9 …and his Done on its step drops it as before", "draft" not in mt(66) and "draft:" not in get(66), mt(66))
    sent(67)
    upd(67, clear_draft=True)
    check("9 clear_draft, once it is sent, drops the text and the whole record", not any(k.startswith("draft") for k in mt(67)) and "draft:" not in get(67), mt(67))
    sent(68)
    upd(68, status="completed", outcome="done", reason="finished", description="- It shipped\n- Closed as done\n- Nothing left")
    check("9 a close drops it too", not any(k.startswith("draft") for k in mt(68)), mt(68))
    item(69, next=nx(AG, A), draft=TEXT)
    upd(69, needs="decision", ask=ASK, options=OPTS)
    upd(69, clear_ask=True, clear_options=True, needs="home-agent", next=AG, dropped=[A])
    check("9 a decision withdrawn unanswered marks nothing", "draft_answered" not in mt(69) and "draft: retired" in get(69), (mt(69), get(69)))

    item(90, next=nx(AG, A), draft=TEXT)
    ask(90)
    asks_svc._ask_leave("a90", "the ask is wrong", "", ASK)
    r = answer_svc._answer("a90", "Send", "", "")
    check("9 a late pick on a withdrawn Send ask is a comment", mt(90)["answers"][-1]["kind"] == "comment", (r, mt(90)))
    upd(90, next=AG, dropped=[A])
    sending("9 a late Send pick, the other line of his closed after it: kept for sending like a pick made in time", 90)
    item(91, next=nx(AG, A), draft=TEXT)
    upd(91, next=AG, dropped=[A])
    upd(91, needs="decision", ask=ASK2, options=[{"label": "Keep it", "line": "Keep the note", "recommended": True}, {"label": "Drop it", "line": "Drop the note", "recommended": False}])
    asks_svc._ask_leave("a91", "the ask is wrong", "", ASK2)
    r = answer_svc._answer("a91", "Keep it", "", "")
    check("9 a late pick on an ask asked beside a retired draft is a comment", mt(91)["answers"][-1]["kind"] == "comment", (r, mt(91)))
    check("9 …the card of that ask showed the draft, so the late pick marks it answered: kept for sending", mt(91).get("draft_answered") is True and "draft: kept for sending" in get(91) and TEXT in get(91), (mt(91), get(91)))
    item(92, next=nx(AG, A), draft=TEXT)
    upd(92, next=AG, dropped=[A])
    with writes.cold_write():
        ask(92)
    check("10 the server's own cold-call question that offers Send over a retired draft is not refused", mt(92).get("ask") == ASK, mt(92))

    item(75)
    upd(75, step="Open the settings page and switch it on")
    upd(75, needs="decision", ask=ASK, options=OPTS, draft=TEXT)
    answer_svc._answer("a75", "Send", "", "")
    upd(75, step="none", needs="home-agent", next="home-agent: send the note")
    sending("9 Send picked beside a step of his that names no text, the step then withdrawn", 75)
    item(76)
    upd(76, step=POST, draft=TEXT)
    upd(76, needs="decision", ask=ASK, options=[{"label": "Keep", "line": "Keep the channel", "recommended": True}, {"label": "Drop", "line": "Leave the channel", "recommended": False}])
    answer_svc._answer("a76", "Keep", "", "")
    check("9 an answer beside a step, about no text, marks nothing", "draft_answered" not in mt(76), mt(76))

    PICKED = [{"kind": "decision", "choice": "Send", "ts": now - 2 * H, "ask": ASK, "by": "Oliver"}]
    old(90, [(ARROWED, "done"), (AG, "open")], answers=PICKED + [{"kind": "comment", "text": "and thanks", "ts": now - H, "by": "Oliver"}])
    sending("9 stored before the record, a comment after Send", 90)
    upd(90, next=nx(AG, LATER))
    upd(90, next=AG, dropped=[LATER])
    sending("9 …and another line of his added and dropped", 90)
    old(91, [(ARROWED, "done"), (B, "dropped"), (AG, "open")], answers=PICKED)
    sending("9 stored before the record, a line of his closed after Send", 91)

    from stackshot.service import answer_handover as HO
    real = (HO._check_his_step, HO._steps.member_for, HO._steps.member_rows)
    HO._check_his_step = lambda *a, **k: None
    HO._steps.member_for = lambda text, meta=None: "Oliver"
    HO._steps.member_rows = lambda meta: ([{"text": "Kim: do the rest", "status": "open"}], [0], ["Kim"])
    try:
        for mark in (True, False):
            shared = {"owner": OWNER, "state": "your-step", "step": "Do your part", "draft": TEXT, "draft_closed": [], **({"draft_answered": True} if mark else {})}
            HO._share_step(shared, {"kind": "decision"}, "Oliver", True, now)
            check("9 a shared step passing on " + ("keeps an answered text" if mark else "takes its own draft with it"), ("draft" in shared) is mark, shared)
    finally:
        HO._check_his_step, HO._steps.member_for, HO._steps.member_rows = real

    # ================================================================ 10. the guards read the draft as the save leaves it
    item(70, next=nx(AG, A), draft=TEXT)
    refused("10 a tick and a paste step in one write, no draft=: refused as in two writes", 70, lambda: upd(70, done=[A], step=POST2), "retired", "draft=")
    item(74, next=nx(AG, A), draft=TEXT)
    upd(74, done=[A], step=POST2, draft="for the tracker")
    offered("10 …with draft= it stands", 74, "for the tracker")
    old(71, [(A, "open"), (AG, "open")])
    refused("10 the same on a draft stored before the record", 71, lambda: upd(71, done=[A], step=POST2), "retired")
    item(72, next=nx(AG, A), draft=TEXT)
    upd(72, dropped=[A], step=POST2)
    offered("10 a line replaced by a paste step in one write keeps the box", 72)
    item(73, next=nx(AG, A), draft=TEXT)
    upd(73, done=[A], step="Paste the note from https://docs.google.com/document/d/3/edit into the tracker")
    check("10 a tick with a paste step that links the document passes", D.retired(rd(73)), mt(73))
    KEEP = [{"label": "Keep it", "line": "Keep the note", "recommended": True}, {"label": "Drop it", "line": "Drop the note", "recommended": False}]
    sent(80, "Change it")
    refused("10 a reworded decision that offers Send after his answer, no draft=: refused", 80, lambda: ask(80, ASK2), "draft=", "retired", "clear_draft")
    ask(80, ASK2, draft="the reworked text")
    offered("10 …with draft= the new text is shown", 80, "the reworked text")
    sent(81, "Change it")
    ask(81, ASK2, clear_draft=True)
    check("10 …clear_draft passes for a question about no text", "draft" not in mt(81) and mt(81).get("ask") == ASK2, mt(81))
    sent(82)
    refused("10 a new question after his answer on a text is refused whatever its options say, and the answered text stays readable", 82, lambda: upd(82, needs="decision", ask=ASK2, options=KEEP), "draft=", "clear_draft")
    check("10 …nothing of it was stored, the text is still printed for sending", mt(82).get("ask") != ASK2 and TEXT in get(82), (mt(82), get(82)))
    upd(82, needs="decision", ask=ASK2, options=KEEP, clear_draft=True)
    check("10 …clear_draft passes it", mt(82).get("ask") == ASK2 and "draft" not in mt(82), mt(82))
    item(83, next=nx(AG, A), draft=TEXT)
    refused("10 a tick and a Send decision in one write, no draft=: refused", 83, lambda: ask(83, done=[A]), "draft=")
    item(84, next=nx(AG, A), draft=TEXT)
    upd(84, next=AG, dropped=[A])
    refused("10 a Send decision after the line was dropped: refused", 84, lambda: ask(84), "draft=")

    # ================================================================ 11. a decision card always carries the item's current draft
    PLAIN = [{"label": "Go ahead", "line": "Use the text above", "recommended": True}, {"label": "Hold off", "line": "Wait for another round", "recommended": False}]
    NEWER = "the newer text to copy"
    tupd = lambda i, **kw: _wt_update.stackshot_update(f"a{i}", **{"sender": "home-agent", **kw})      # the tool itself: the ask's tail (taking a changed question off his move) is the tool's, not the service's
    plain = lambda i, a=ASK, **kw: tupd(i, needs="decision", ask=a, options=PLAIN, **kw)
    standing = lambda i, a=ASK: mt(i).get("ask") == a and "decision" in (mt(i).get("needs") or []) and "ask_left" not in mt(i)
    item(190)
    plain(190, draft=TEXT)
    out = plain(190, draft=NEWER)
    check("11 the draft replaced with the ask passed again in the same call keeps the ask on his move", standing(190) and "took the ask off" not in out, (out, mt(190)))
    offered("11 …and the card shows the new text", 190, NEWER)
    check("11 …the ask's own record is re-dated, so the ask-edited audit finds nothing", AL.stale_fields(mt(190)) is None, mt(190).get("ask_rec"))
    item(191)
    plain(191, draft=TEXT)
    out = tupd(191, draft=NEWER)
    check("11 a draft written alone under a standing ask still takes it off (the question he read changed)", not standing(191) and "took the ask off" in out, (out, mt(191)))
    item(192)
    plain(192, draft=TEXT)
    answer_svc._answer("a192", "Go ahead", "", "")
    refused("11 a new question after his answer on a text, options that do not name Send, no draft=: refused", 192, lambda: plain(192, ASK2), "draft=", "clear_draft")
    plain(192, ASK2, draft=NEWER)
    offered("11 …with draft= the card shows the new text, not the one he answered on", 192, NEWER)
    check("11 …the old text is nowhere in the item", TEXT.split("\n")[0] not in raw(192), raw(192)[:300])
    item(193, next=nx(AG, A), draft=TEXT)
    upd(193, next=AG, dropped=[A])
    check("11 a draft whose step was dropped is retired", D.retired(rd(193)), mt(193))
    plain(193, ASK2)
    check("11 a decision asked beside it: the card shows the text and get prints it as offered", 'class="draft' in row(193) and 'class="draft' in page(193) and "\ndraft:\n" + TEXT in "\n" + get(193), (row(193)[-300:], get(193)))
    item(194)
    plain(194, draft=TEXT)
    answer_svc._answer("a194", "Hold off", "", "")
    plain(194, ASK2, clear_draft=True)
    check("11 clear_draft with the new question leaves no draft", "draft" not in mt(194) and standing(194, ASK2), mt(194))

    # ================================================================ 12. a step that names a draft box his page does not draw: a note on the reply, never a refusal
    NOTE, DOC = "the step names a draft box", "https://docs.google.com/document/d/3/edit"
    MAIL = [{"label": "Gmail draft", "url": "https://mail.google.com/mail/u/0/#drafts/abc"}]
    HIS = "Oliver: paste the text below into #general"

    def created(subject, **kw):
        """the create's reply and the metadata it stored"""
        out = _wt_create._create(subject=subject, description=DESC, project="projects/alpha", owner="home-agent", needs=["home-agent"], **kw)
        gid = re.match(r"created (\w)(\d+)", out)
        return out, json.loads((T / f"store/{gid[1]}/{gid[2]}.json").read_text())["metadata"]


    item(300)
    out = upd(300, step=f"Paste the note from the draft box, {DOC}, into the tracker")
    check("12 a document link and no draft: noted, naming the box words and the fix, and the step is saved", NOTE in out and '("draft box")' in out and "Oliver's page shows none: the item holds no draft" in out and "draft=" in out
          and mt(300).get("state") == "your-step", (out, mt(300)))
    out = upd(300, priority="p1")
    check("12 …a later write that changes none of it says nothing", NOTE not in out, out)

    item(301, draft=TEXT, links=MAIL, draft_head={"to": "kim@example.com", "in_gmail_draft": True})
    out = upd(301, step="Send the note in the draft box")
    check("12 the text is in the linked Gmail draft, so no box is drawn: noted, and the fix is the Gmail link", NOTE in out and "linked Gmail draft" in out and "name the Gmail link" in out
          and mt(301).get("state") == "your-step" and 'class="draft dnobox"' in page(301), (out, mt(301)))

    item(302, next=nx(AG, A), draft=TEXT)
    upd(302, next=AG, dropped=[A])
    out = upd(302, next=nx(AG, "Oliver: paste it from the draft box"))
    check("12 a retired draft: the draft note says it, once, and the line is saved", STILL_REPLY in out and NOTE not in out and "paste it from the draft box" in mt(302)["next"], (out, mt(302)))
    check("12 …and the rule reads it as retired", [(x[1], x[2], x[3]) for x in DB.missing_boxes(rd(302))] == [("Oliver", "draft box", "retired")], DB.missing_boxes(rd(302)))

    item(303)
    out = upd(303, next=nx(AG, HIS))
    check("12 his next line with no draft: noted, and the line is saved", NOTE in out and '("the text below")' in out and HIS in mt(303)["next"], (out, mt(303)))

    for i, name, meta, line in ((304, "a drawn draft", {"draft": TEXT}, HIS),
                                (305, "a Gmail draft, which is no box", {}, "Oliver: open the Gmail draft and press Send"),
                                (306, "a session's own line", {}, "home-agent: fill the draft box"),
                                (307, "a boxed value beside copy box", {}, "Oliver: paste `kim@example.com` from the copy box into the form"),
                                (308, "the text below a heading", {}, "Oliver: check the text below the heading"),
                                (309, "a form's tick box", {}, "Oliver: check the box below to accept the terms"),
                                (310, "a boxed value beside the text below", {}, "Oliver: paste the text below into the form: `kim@example.com`")):
        item(i, **meta)
        out = upd(i, next=nx(AG, line))
        check(f"12 silent for {name}, and the line is saved", NOTE not in out and line in mt(i)["next"], (out, mt(i)))

    out, made = created("[home] a step with a box", next=nx(AG, HIS))
    check("12 create: noted, and the item is stored", NOTE in out and "the item holds no draft" in out and HIS in made["next"], (out, made))
    out, made = created("[home] another step with its text", next=nx(AG, HIS), draft=TEXT)
    check("12 create: silent when the draft is drawn", NOTE not in out and made["draft"] == TEXT, (out, made))

    print(("ok" if not fails else "FAILED") + f": draft retire scenario, {len(ran)} checks" + (f", {len(fails)} failed" if fails else "")); sys.stdout.flush(); os._exit(1 if fails else 0)


_parts.main(__file__, "draft_rules", [("draft", part_draft, []), ("draft_retire", part_draft_retire, [])])
