"""Scenario tests for the item brief, in two parts that each run in a process of their own (the second part was the suite item_brief): the text rule of the brief (the field, the hint, the parts, the tool text) and the route that serves it with the panel the home page opens it in. They set up two different instances (the second signs members in), and the server modules read their config and keep module state when they are imported.

Part `brief`:

Scenario test for the item brief, GET /items/<key>/brief, and the panel the home page opens it in (docs/board-ui.md). Fixture data, the HTTP routes through Starlette's test client,
no live store, no network. What the page's script does in a browser (opening, closing, Back, drafts, sending, failures, the installed app, the live refresh) is tests/brief_check.py.

Covers: the brief is behind the same sign-in as the item's page and answers an unknown or malformed address with a 404; an old form of an id goes to the one address, the query kept; a GET
writes nothing; its answer boxes are the item page's own (same forms, fields and buttons, for each viewer and item) and post to the one answer route with every gate as it was; the notice
after a send, the codes that keep the box and the codes that mean something was written; what the brief shows (the item's link, the question, the recommendation, the choices or the step, the draft, the box) and
leaves out, nothing twice and no section headings; what bears on it (stakes, date, the first lines of the background) and the sentences that explain a control sit behind a "?" with a role="tooltip" the button names;
no visible word names the view; nothing drawn from an item reaches the page unescaped; the home page carries one empty panel and its
script, its rows' links stay the item pages' own, and the item's page is as it was; the words follow the viewer's language; the scripts parse.

Part `item_brief` (formerly the suite item_brief):

Scenario test for the item's brief (model/brief_text.py): the optional text a decision's mover writes so the owner can decide from the item's panel. Not the `brief` tool.
Fixture data, no live store, no network, no server socket.

  1  the field: create and update take `brief`, kept as written (many lines); get prints a `brief:` block; a later write that does not pass it keeps it; brief="none" and clear_brief=true
     remove it, an empty value does not; a clear does not go with a new text; over the cap is refused with the cap, nothing written
  2  the hint: a write of an open decision with no brief returns one hint line; with a brief, on an item that is no decision, and on a closed item it returns none; nothing is refused for lacking one
  3  the parts: the seven labeled lines are cut apart, other text is kept as one unlabeled piece
  4  the tool text: create and update name brief (and update clear_brief) in their parameters
  5  the refusal: a session's write that puts a decision to the owner with no brief is refused
  6  the same refusal for a step of his (your-step, he is the mover); an old step, a cleared one and other fields are not judged

    tests/run-suite brief       -> exit 0 / 1"""
import hashlib, html.parser, json, logging, os, pathlib, re, shutil, subprocess, sys, time

SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _page_files, _scratch, _instance, _env
sys.path.insert(0, STACK)
_made = []      # the scratch folder of the part this process runs, removed in the finally of _run_part (and by _scratch at exit, whatever ends the process)


def _checker():
    fails = []; ran = []
    def check(name, cond, got=None):
        ran.append(name)
        if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:900]}" if got is not None else ""))
    return check, fails, ran


# ================================================================ part brief
def part_brief():
    tmp = _scratch.mkdtemp(prefix="brieftest-"); T = pathlib.Path(tmp); _made.append(tmp)
    check, fails, ran = _checker()
    BOARD = "https://board.example.org"
    EMAIL, EMAIL2 = "oliver@example.org", "pat@example.org"
    def write_toml():
        toml = _instance.apply(_instance.base_toml())
        toml = _instance.set_person(toml)
        for pat, rep in ((r'(?m)^prefixes = .*$', 'prefixes = ["[work] ", "[home] "]'), (r'(?m)^board_url = "[^"]*"', f'board_url = "{BOARD}"'),
                         (r'(?m)^base_url = "[^"]*"', f'base_url = "{BOARD}"'),
                         (r'(?m)^ui_open = true', 'ui_open = false')):
            toml, n = re.subn(pat, rep, toml); assert n == 1, pat
        toml = _instance.drop_members(toml) + f'\n[[members]]\nname = "Oliver"\nemails = ["{EMAIL}"]\n\n[[members]]\nname = "Pat"\nemails = ["{EMAIL2}"]\n'
        _env.write(tmp, toml)


    write_toml()
    for d in ("store/a", "store/g", "fleet/a", "state", "brain/projects", "secrets", "locale"): (T / d).mkdir(parents=True)
    OWNER = "00000000-0000-4000-8000-000000000001"
    now = time.time()
    (T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "testbox", "claude": "1.0.0"}))
    (T / "fleet/a/sessions.json").write_text(json.dumps({OWNER: {"name": "home-here", "machine": "a", "seen": now}}))
    (T / "store/projects.json").write_text(json.dumps({"pages": {"projects/alpha": {"title": "Alpha", "name": "Alpha", "org": "home", "tags": [], "type": "project",
                                                                                    "session": "home-here", "agents": {}, "back_agents": {}, "status": "active", "board": [], "board_open": 0}}}))
    BULLETS = [f"- point{w} of the background" for w in ("one", "two", "three", "four", "five", "six", "seven")]
    DESC = "\n".join(BULLETS)
    SUBJECT = "[home] titleword of item"
    ASK = "Decide: whether to ship zebraword · Recommend: yes recoword · Stakes: stakesword either way · By: no date"
    OPTS = [{"label": "Wait", "line": "Wait for the next release", "recommended": False}, {"label": "Ship", "line": "Ship it now as it is", "recommended": True},
            {"label": "Drop", "line": "Drop the feature", "recommended": False}]


    def item(L, i, status="open", description=DESC, subject=SUBJECT, **meta):
        (T / f"store/{L}/{i}.json").write_text(json.dumps({"id": str(i), "subject": f"{subject} {L}{i}", "description": description, "status": status,
                                                           "updated": now - 3600, "state_updated": now - 3600, "confirmed": now - 3600,
                                                           "metadata": {"owner": OWNER, "project": "projects/alpha", "next": "nextword step", **meta}}))


    def ask_(i, **more): item("a", i, needs=["decision"], ask=ASK, options=OPTS, **more)


    PAST = [{"ts": now - 900 + n, "kind": "decision", "choice": f"pick{n}word", "text": f"words{n}", "via": "board", "by": "Pat", "ask": ASK} for n in range(1, 5)]
    PAST += [{"ts": now - 100, "kind": "comment", "text": "commentword", "via": "board"}]
    PIC = "62f8ff605f124c03bf4267868f47d7e6"
    item("a", 64, state="your-step", step="a step of his", needs=["home-here"], answers=[{"ts": now - 300, "kind": "comment", "text": "shotword here", "via": "board", "files": [{"id": PIC, "name": "shot.png", "size": 2048, "type": "image"}]}])      # a comment with a screenshot
    ask_(1, draft="draftword to send as it is", draft_label="Reply", answers=PAST)
    item("a", 2, needs=["decision"], ask=ASK)                                   # no stored options: Yes and No
    item("a", 3, description=f"{SUBJECT} a3")                                   # on an agent; its description only repeats the subject
    item("a", 4, status="completed", outcome="done", reason="reasonword it worked", outcome_text="- outcomebulletword shipped\n- second outcomebullet", description="- Goal: goalword reached\n" + DESC)
    ask_(5, until="2099-01-01")                                                  # on hold
    item("a", 6, description="- Goal: askgoalword of six\n" + DESC, needs=["decision"], ask="Decide: whether to plainword · Recommend: nothing recoword · Stakes: none · By: 2099-03-04",
         options=[{"label": "Left", "line": "go left", "recommended": False}, {"label": "Right", "line": "go right", "recommended": False}])
    item("a", 7, description="\n".join(BULLETS[:6]))
    item("a", 9, state="your-step", step="run the one line `true`", needs=["home-here"])      # a step of his: nothing to pick
    EVIL = '"><img src=x onerror=alert(1)></script><script>alert(2)</script>'
    item("a", 11, subject=f"[home] {EVIL}", description=f"- {EVIL}\n- [go](javascript:alert(3))", needs=["decision"], ask=f"Decide: whether {EVIL} [go](javascript:alert(3)) · Recommend: yes · Stakes: {EVIL} · By: {EVIL}",
         options=[{"label": 'A"><i>x</i>', "line": f"line {EVIL}", "recommended": True}, {"label": "B", "line": "x", "recommended": False}], draft=f"draft {EVIL}",
         answers=[{"ts": now - 60, "kind": "decision", "choice": f"{EVIL}", "text": EVIL, "via": "board", "by": EVIL}])
    for n in (12, 13, 14, 15): ask_(n)
    item("a", 16, needs=["decision"], ask='"><img src=x onerror=alert(4)> [go](javascript:alert(5))', description="- five\n- of\n- these\n- and\n- no more")      # a short ask in no set form, which the brief draws as the page does
    item("a", 18, needs=["decision"], ask="Decide: has relayword arrived? · Options: tailword or drop", options=OPTS)      # no set form, as a wait's own question: its options are stored too
    item("a", 19, needs=["decision"], ask="Decide: has relayword arrived? · Options: tailword or drop")                    # …and the same line with none stored
    item("g", 5, needs=["decision"], ask=ASK, options=OPTS)                      # an item addressed by its number
    ART = "https://claude.ai/artifact/00000000-0000-4000-8000-000000000053"       # a made-up mockup page
    item("a", 17, description=f"- [mockup]({ART})", needs=["decision"], ask=ASK, options=OPTS)
    ask_(20); ask_(21, description=f"- [mockup]({ART})")       # a20 has a canvas (and an older one), a21 has a mockup link and a canvas
    ask_(22); ask_(23)                                                                # a22's canvas is no page yet, a23's names no readable item
    item("a", 60, needs=["decision"], ask="Decide: whether to ship cardwording · Recommend: yes · Stakes: a week · By: no date", options=OPTS,
         brief="Question: briefwording that differs from the ask\nRecommendation: yes")      # the ask and the brief's Question line say two things
    item("a", 63, needs=["decision"], ask=ASK, options=OPTS, brief="Question: q43\nRecommendation: yes, **boldreco** with [reflink](https://example.org/ref)")      # [p3]
    item("a", 61, needs=["decision"], ask="Decide: whether to ship [linkedcanvas](https://board.example.org/canvas/30) · Recommend: yes · Stakes: a week · By: no date", options=OPTS)      # links a canvas that names another item
    item("a", 62, needs=["decision"], ask="Decide: whether to ship prefixed · Recommend: yes · Stakes: a week · By: no date", options=OPTS, brief="Question: see [the mockup](https://board.example.org/main/canvas/31)")
    BRIEFTXT = ("Question: whether to ship briefq\nRecommendation: yes, briefreco <b>x</b>\nNow: today the nightly run takes 9 minutes;\nAfter: it ends in 40 seconds.\n"
                "Risk: briefrisk\nHow to check: open the page briefcheck\nFirst said: in his message briefsaid")
    ask_(24, brief=BRIEFTXT); ask_(25, brief=BRIEFTXT)         # a24 has a brief and a canvas, a25 a brief and none
    ask_(26, brief="Question: q26\nNow and after: oldcombinedword")         # a brief written with the old combined part
    item("a", 27, needs=["home-here"], brief="Answer: answerword27 the reply\nmore27")         # a brief that holds only the Answer part
    # the panel in time order: finished steps (one dropped), the owner's next line, an agent's next line
    DAY = 86400
    def done_(n, text, ago, status="done"): return {"text": text, "status": status, "by": "home-here", "at": now - ago}
    STEPS = [done_(1, "home-here: firstrow did it", 6 * DAY), done_(2, "home-here: secondrow did it", 5 * DAY), done_(3, "home-here: droppedrow gave up", 4 * DAY, "dropped"),
             done_(4, "home-here: thirdrow did it", 3 * DAY), done_(5, "home-here: fourthrow did it\n  - subnote", 2 * DAY), done_(6, "home-here: fifthrow did it", 7200)]
    item("a", 28, status="completed", outcome="done", reason="closedreason it is fixed", outcome_text="- proofone\n- prooftwo", brief=BRIEFTXT, steps=STEPS,
         description="- Goal: goaltwentyeight holds\n" + DESC, next="")
    item("a", 29, state="your-step", step="press the stepword button", needs=["home-here"], brief=BRIEFTXT.replace("Question:", "Answer: replyword29\nQuestion:"),
         steps=STEPS + [{"text": "Oliver: press the stepword button", "status": "open"}, {"text": "home-here: agentline checks it", "status": "open"}],
         next="Oliver: press the stepword button\nhome-here: agentline checks it")
    item("a", 30, status="completed", description="- nothing more", next="")                       # no steps, no outcome
    item("a", 31, brief="plainbriefword with no labels", needs=["decision"], ask=ASK, options=OPTS, goal="metagoalword", next="")
    HOWTO_STEPS = ["Oliver: open Settings, then Network", "Oliver: choose Reset and confirm"]
    item("a", 32, state="your-step", step="reset the network", needs=["home-here"], brief="Question: Reset the network once?", description="- Click Settings → Network → howtoword",
         steps=[{"text": x, "status": "open"} for x in HOWTO_STEPS], next="\n".join(HOWTO_STEPS))      # instructions the question does not hold
    item("a", 33, state="your-step", step="press the repeatword button once", needs=["home-here"], brief="Question: Press the repeatword button once?", description="- nothing more",
         steps=[{"text": "Oliver: press the repeatword button once", "status": "open"}], next="Oliver: press the repeatword button once")      # the step only says the question again
    item("a", 34, wait_kind="time", until="2099-03-28", mover="team-back", brief=BRIEFTXT, next="team-back: look again")      # a date wait that still holds the brief of an ask long answered
    item("a", 35, state="doing", mover="team-back", needs=["team-back"], brief=BRIEFTXT, next="team-back: build it")      # an agent holds it
    item("a", 36, steps=[{"text": "Oliver: Has what this item is waiting for happened? Waiting for: zebranews", "status": "done", "at": now - 7200}], next="home-here: go on")      # the server's own wait step
    (T / "store/next-id").write_text("37"); (T / "store/anchors.json").write_text("{}")
    (T / "brain/projects/alpha.md").write_text("---\ntitle: Alpha\n---\n\n# Alpha\n")
    git = lambda *a: subprocess.run(["git", "-C", f"{tmp}/store", "-c", "user.name=t", "-c", "user.email=t@example.invalid", *a], check=True, capture_output=True)
    git("init", "-q"); git("add", "-A"); git("commit", "-q", "-m", "fixture")
    CANVAS = T / "state/canvas"
    BID = lambda n: "board" + "#" + str(n)      # an item's shown id, built here so no line holds the written form
    PAGE = lambda word: f'<!doctype html><title>{word}</title><a href="{BOARD}/items/20">{BID(20)}</a><p>{word}</p>'.encode()


    def put_canvas(number, item, page=b"", current=True):
        """One canvas record and its page on disk, as service/canvas.py keeps them (docs/canvas.md)."""
        d = CANVAS / str(number); d.mkdir(parents=True)
        sha = hashlib.sha256(page).hexdigest(); (d / f"{sha}.html").write_bytes(page)
        entry = {"sha256": sha, "bytes": len(page), "modified": now - 600, "session": "home-here"}
        (d / "canvas.json").write_text(json.dumps({"schema": 1, "number": number, "title": f"canvas {number}", "item": item, "current": entry if current else None, "versions": []}))
        return sha


    SHA3 = put_canvas(3, "a20", PAGE("oldcanvasword"))            # an older canvas of the item: the newer one is shown
    SHA7 = put_canvas(7, "a20", PAGE("newcanvasword"))
    SHA5 = put_canvas(5, BID(5), PAGE("numberedword"))      # an issue-numbered item, written the way the import may send it
    SHA8 = put_canvas(8, "a21", PAGE("secondcanvasword"))
    put_canvas(30, "a99", PAGE("linkedword30")); put_canvas(31, "a99", PAGE("linkedword31"))      # canvases of another item that items a41 and a42 link in their text
    put_canvas(9, "a22", current=False)                           # versions only, no current page
    put_canvas(10, "nonsense")                                    # an item that is no id
    (CANVAS / "11").mkdir(); (CANVAS / "11/canvas.json").write_text("{not json")      # a record that cannot be read
    logging.disable(logging.INFO)


    def rd(L, i): return json.loads((T / f"store/{L}/{i}.json").read_text())
    STORE = T / "store"

    from stackshot.web import server, i18n, uiprefs
    from stackshot.web.tools import anchors as _wt_anchors, route as _wt_route
    from stackshot.github import ghsync as G
    from stackshot.service import answer as answer_svc
    from stackshot.web import publish as _web_publish, answers as _web_answers
    from stackshot.web.auth import signin as _signin
    from stackshot.web.ui import brief as ui_brief, answer_frame as ui_frame, explain as _explain, render as ui_render
    from stackshot.core import config as _cfg, members as _members
    from stackshot.model import ids as _ids
    from starlette.testclient import TestClient
    _env.no_publish()
    _env.no_owing_note()
    _env.notices()
    delivered = []
    answer_svc._answer_deliver = lambda *a, **k: delivered.append(a) or []


    class Doc(html.parser.HTMLParser):
        """The tags of a page, its scripts, its answer forms (each as what it would post) and the text a reader sees, tooltips apart."""
        VOID = {"br", "img", "input", "meta", "link", "hr", "source", "wbr"}

        def __init__(self, text):
            super().__init__(convert_charrefs=True)
            self.tags, self.scripts, self.forms, self.stack, self.seen, self.tips = [], [], [], [], [], {}
            self.feed(text)

        def handle_starttag(self, tag, attrs):
            a = dict(attrs); self.tags.append((tag, a))
            if tag == "form" and "ianswer" in (a.get("class") or "").split():
                self.forms.append({"action": a.get("action"), "method": a.get("method"), "kind": sorted(k for k in a if k.startswith("data-")), "fields": [], "open": True})
            f = self.forms[-1] if self.forms and self.forms[-1]["open"] else None
            if f is not None and tag in ("input", "textarea", "button", "select") and a.get("name"):
                f["fields"].append((tag, a.get("type") or "", a.get("name"), a.get("value") or ""))
            if tag not in self.VOID:
                self.stack.append((tag, a))
            if tag == "script": self.scripts.append("")

        def handle_endtag(self, tag):
            if tag == "form" and self.forms: self.forms[-1]["open"] = False
            for i in range(len(self.stack) - 1, -1, -1):
                if self.stack[i][0] == tag:
                    del self.stack[i:]; break

        def handle_data(self, data):
            tags = [t for t, _ in self.stack]
            if "script" in tags:
                self.scripts[-1] += data; return
            if "style" in tags: return
            tip = next((a for _, a in self.stack if a.get("role") == "tooltip"), None)
            if tip is not None: self.tips[tip.get("id")] = self.tips.get(tip.get("id"), "") + data
            elif not any("hidden" in a for _, a in self.stack): self.seen.append(data)

        def shown(self): return " ".join(" ".join(self.seen).split())
        def posts(self): return [(f["action"], f["method"], f["kind"], f["fields"]) for f in self.forms]


    def article(text):
        """the brief's own markup, with its opening tag"""
        return '<article class="bitem"' + text.split('<article class="bitem"', 1)[1].split("</article>", 1)[0] + "</article>"


    cookie_for = lambda email, ttl=3600: _signin._ui_sign(json.dumps({"email": email, "exp": time.time() + ttl}))
    ME, SECOND = cookie_for(EMAIL), cookie_for(EMAIL2)
    tok = lambda g, email=EMAIL: _web_answers._answer_token(email, g)
    JSON = {"Origin": BOARD, "Accept": "application/json"}
    NAV = {"Sec-Fetch-Mode": "navigate"}
    FETCH = {"Sec-Fetch-Mode": "cors", "Accept": "text/html"}


    def digest():
        out = {}
        for p in sorted(STORE.rglob("*")):
            if p.is_file() and ".git" not in p.parts: out[str(p.relative_to(STORE))] = hashlib.sha256(p.read_bytes()).hexdigest()
        return out, git("log", "--format=%H").stdout, len(G.pending()), len(delivered)


    with _page_files.whole(TestClient(server.mcp.http_app(), base_url=BOARD)) as c:
        def get(path, cookie=ME, headers=None):
            c.cookies.clear()
            if cookie: c.cookies.set(_signin._UI_COOKIE, cookie)
            return c.get(path, headers=headers or {}, follow_redirects=False)
        def post(path, data, headers=JSON, cookie=ME):
            c.cookies.clear()
            if cookie: c.cookies.set(_signin._UI_COOKIE, cookie)
            return c.post(path, data=data, headers=headers, follow_redirects=False)
        def brief(key, query="", **kw):
            r = get(f"/items/{key}/brief{query}", **kw); return r, Doc(article(r.text)) if r.status_code == 200 else None

        restore_mode = _env.sign_in("oauth")
        snap = digest()

        # ---- 2. the address, the sign-in
        r, d = brief("a1")
        check("the brief: 200, HTML, not stored", r.status_code == 200 and r.headers.get("cache-control") == "no-store" and r.headers.get("content-type", "").startswith("text/html"), (r.status_code, dict(r.headers)))
        check("it is framed by nobody else, as every page", r.headers.get_list("x-frame-options") == ["SAMEORIGIN"], dict(r.headers))
        out = get("/items/a1/brief", cookie=None, headers=NAV)
        check("signed out, a page load goes to the sign-in and comes back to the brief", out.status_code == 302 and out.headers["location"] == "/ui/login?next=%2Fitems%2Fa1%2Fbrief" and "zebraword" not in out.text, (out.status_code, dict(out.headers)))
        out = get("/items/a1/brief", cookie=None, headers=FETCH)
        check("signed out, a script's request is a plain 401 with no word of the item", out.status_code == 401 and "zebraword" not in out.text and "titleword" not in out.text, (out.status_code, out.text[:200]))
        out = get("/items/a999/brief", cookie=None, headers=FETCH)
        check("signed out, an item that does not exist reads the same", out.status_code in (401, 404), out.status_code)
        for key in ("a999", "999999", "zz!", "a1;x", "0", "board-tmp-nowhere-1", ".."):
            res = get(f"/items/{key}/brief")
            check(f"no brief for {key!r}", res.status_code == 404 and "titleword" not in res.text, (res.status_code, res.text[:200]))
        res = get("/items/g5/brief?sent=decision")
        check("an old form of an id goes to the item's one address, the query kept", res.status_code == 301 and res.headers["location"] == "/items/5/brief?sent=decision", (res.status_code, res.headers.get("location")))
        # the panel's own fetch (a script's request) is given the article alone: no board header, no side panel, so the drawing builds neither (counted, not timed)
        built = {"header": 0}; real_header = ui_render.Board.page_header
        def counted(self, *a, **k): built["header"] += 1; return real_header(self, *a, **k)
        ui_render.Board.page_header = counted
        try:
            asked = {"Sec-Fetch-Mode": "cors", "Sec-Fetch-Dest": "empty", "Accept": "text/html"}
            pr = get("/items/a1/brief", headers=asked); n_panel = built["header"]
            built["header"] = 0; pg = get("/items/a1/brief", headers=NAV); n_page = built["header"]
        finally:
            ui_render.Board.page_header = real_header
        check("the panel's fetch is the article alone, built without the page header or the side panel", pr.status_code == 200 and n_panel == 0 and pr.text.startswith('<article class="bitem"') and pr.text.count("<article") == 1
              and "<script" not in pr.text and 'class="top"' not in pr.text and pr.headers.get("cache-control") == "no-store", (pr.status_code, n_panel, pr.text[:120]))
        check("a page load still gets the whole page, and the article in the fetch is the page's own", n_page == 1 and pg.status_code == 200 and '<article class="bitem" data-key="a1"' in pg.text and 'data-key="a1"' in pr.text and len(pr.text) * 10 < len(pg.text), (n_page, len(pr.text), len(pg.text)))
        check("the panel's fetch of an unknown item is a 404 too", get("/items/a999/brief", headers=asked).status_code == 404)
        r5, d5 = brief("5")
        check("the numbered address draws the item and posts to its own answer route", r5.status_code == 200 and d5.forms and d5.forms[0]["action"] == "/items/5/answer" and ("article", "5") in [(t, a.get("data-key")) for t, a in d5.tags], (r5.status_code, d5 and d5.posts()))
        check("a POST to the brief is refused", post("/items/a1/brief", {"token": tok("a1"), "choice": "Ship"}).status_code == 405)

        # ---- 3. the answer boxes are the item page's own
        for who, ck in (("the first member", ME), ("the second member", SECOND)):
            for key in ("a1", "a2", "a3", "a4", "a5", "a6", "a9", "a11", "a16", "5"):
                page_forms = Doc(get(f"/items/{key}", cookie=ck).text).posts()
                _, b = brief(key, cookie=ck)
                check(f"{who}, {key}: the brief posts the forms the item's page posts, field for field", b.posts() == page_forms, (b.posts(), page_forms))
        shapes = {k: [f["kind"] for f in brief(k)[1].forms] for k in ("a1", "a3", "a4", "a9")}
        check("cards on a decision, a comment box on an item on its agent, nothing on a closed one, the step's own box on a step",
              shapes == {"a1": [["data-cards"]], "a3": [["data-comment-only"]], "a4": [], "a9": [["data-of", "data-step"]]}, shapes)

        # ---- 4. what is shown
        def at(text, *words):      # every word is there, in this order
            found = [text.find(w) for w in words]
            return all(x >= 0 for x in found) and found == sorted(found)
        r, d = brief("a1"); art = article(r.text); text = d.shown()
        root = d.tags[0][1]
        check("the article names the item, its fingerprint and the notices that keep the box", root.get("data-key") == "a1" and re.fullmatch(r"[0-9a-f]{6,}", root.get("data-fp") or "") and root.get("data-keep") == " ".join(ui_frame._QUIET), root)
        codes = (root.get("data-recorded") or "").split()
        check("it names the notices that mean something was written, and no other",
              sorted(codes) == sorted(["closednote", "comment", "decision", "done", "donenote", "partdone", "stalenote", "stepreply"]) and not set(codes) & set(ui_frame._QUIET), codes)
        heads = [t for t, a in d.tags if a.get("id") == "brief-title"]
        links = lambda doc, href: [a for t, a in doc.tags if t == "a" and a.get("href") == href]
        check("the heading is the item's id and title, as the one link to the item's page", heads == ["span"] and re.search(r'<h1 class="ir-top"><span class="ir-title" id="brief-title"><a class="ir-link" href="/items/a1"><span class="ir-id">a1</span> <span class="hgoal">titleword of item a1</span></a></span>', art)
              and len(links(d, "/items/a1")) == 1 and "[home]" not in text, (heads, art[:600]))
        q = re.search(r'<div class="iask"><p class="bq nq"><span>whether to ship zebraword</span></p>', art)
        reco = art.find('<p class="breco nr"><b>Recommend</b> yes recoword</p>')
        check("the question is one line, with no ? beside it, the recommendation and its reason under it, over the choices",
              q and 0 <= q.start() < reco < art.find('name="choice"') and 'class="badge rec"' in art, art[:2500])
        words = " ".join(text.split())
        check("nothing is shown twice", all(words.count(w) == 1 for w in ("zebraword", "recoword", "titleword", "draftword", "Ship it now as it is")), words)
        gone = [w for w in ("Decide:", "no date", "pointone", "Background", "Your answer", "Past answers", "words4", "commentword", "nextword", "Detail view") if w in words]
        check("the description, comments and page headings are not drawn, and a next line that names nobody is not Next", not gone and not [t for t, _ in d.tags if t in ("h2", "h3", "section", "dl")], (gone, words))
        check("his past decisions are rows of the timeline, the newest outside the fold", art.find("pick1word") < art.find("</details>") < art.find("pick4word") < art.find('<li class="now">'), art[:2500])
        facts = re.sub(r"<[^>]+>", "", re.search(r'<p class="bfacts">(.*?)</p>', art).group(1))
        check("the stakes are one plain line under the recommendation, and no ? holds the background or an ellipsis", facts == "Stakes: stakesword either way" and art.find('class="breco ') < art.find('class="bfacts"') < art.find('name="choice"')
              and "pointone" not in art and "brief-more" not in art and not [v for v in d.tips.values() if "pointone" in v or "…" in v], (facts, d.tips))
        pj = re.search(r'<header class="bhead"><div class="ir-proj">(.*?)</div><h1 class="ir-top">', art)
        check("the head has the home row's project line above the title and the age at the right of it", pj and "Alpha" in pj.group(1) and re.search(r'</span><span class="tip ir-age" data-ts="\d+"[^>]*>[^<]+</span></h1><span class="bcorner">', art), art[:900])
        check("an answer's note and the comments are nowhere in it, the ? included", not [w for w in ("words4", "commentword") if w in art], art[-1500:])
        check("the draft to paste is there", "draftword to send as it is" in text)
        check("a title is never cut: no head carries the one-line class", all('class="bhead"' in x and "bwhole" not in x for x in (art, article(brief("a9")[0].text), article(brief("a3")[0].text), article(brief("a4")[0].text))))
        r6, d6 = brief("a6")
        a6 = article(r6.text)
        check("with no card recommended the recommendation is still under the question, and the date it is wanted by is a plain line",
              "nothing recoword" in a6.split('<p class="breco nr">', 1)[1].split("</p>", 1)[0] and "badge rec" not in a6 and "By: 2099-03-04" in d6.shown() and not [v for v in d6.tips.values() if "2099-03-04" in v], (d6.shown(), d6.tips))
        d7 = brief("a7")[1]; d16 = brief("a16")[1]
        check("a long background and a short one are in no ?: nothing is cut and nothing ends in an ellipsis", not [v for d_ in (d7, d16) for v in d_.tips.values() if "…" in v or "pointfive" in v or "no more" in v] and "pointsix" not in d7.shown() and "no more" not in d16.shown(), (d7.tips, d16.tips))
        r17, d17 = brief("a17"); a17 = article(r17.text)
        check("a question's mockup link sits beside it, ahead of the ?",
              re.search(r'<p class="bq nq"><span>whether to ship zebraword <a class="mockup" href="' + re.escape(ART) + '"', a17) and "recoword" in d17.shown() and d17.shown().count("Mockup") == 1, (d17.shown(), a17[:300]))
        asked = lambda k: re.sub(r"<[^>]+>", "", re.search(r'<p class="bq nq"><span>(.*?)</span>', brief(k)[0].text).group(1))
        check("a question in no set form loses its label, and its options where they are drawn as choices", asked("a18") == "has relayword arrived?" and "tailword" not in article(brief("a18")[0].text).split('<form', 1)[0]
              and 'name="choice"' in article(brief("a18")[0].text), (asked("a18"), article(brief("a18")[0].text)[:1500]))
        check("with no options stored its line keeps all it says", asked("a19") == "has relayword arrived? · Options: tailword or drop", asked("a19"))
        r3, d3 = brief("a3"); a3 = article(r3.text)
        check("an item on its agent has the Now box without the session that has it (a session is no one a member reads), not the state or the age the head says, and the comment box at the foot, outside it", '<div class="nbox"><b class="nl">Now</b>' in a3 and "<b>Mover</b>" not in a3 and 'class="tip ir-age"' in a3 and a3.find("</ol>") < a3.find("<form")
              and set(d3.tips) == {"xp-brief-help-a3", "xp-answer-where-a3"} and 'class="iask"' not in a3, a3)
        r4, d4 = brief("a4"); a4 = article(r4.text)
        check("a closed item shows its goal and its result box, no other background and no answer box", 'class="nbox ok"' in a4 and not d4.forms and "zebraword" not in a4 and "pointone" not in a4 and set(d4.tips) == {"xp-brief-help-a4"}, a4)
        shown4 = d4.shown(); pg4 = Doc(get("/items/a4/brief", headers=NAV).text).shown()
        for what, d_text in (("the article", shown4), ("the page", pg4)):
            check(f"a completed item's brief ({what}) says its goal, its reason and its outcome bullets", all(w in d_text for w in ("goalword reached", "reasonword it worked", "outcomebulletword shipped", "second outcomebullet")) and "Goal:" not in d_text, d_text)
        check("the goal leads, then the result: the reason as its headline, the outcome bullets folded under it", at(a4, '<div class="nwhat">', "goalword reached", 'class="nbox ok"', '<p class="nq">reasonword it worked</p>', '<details class="bev">', "<ul>"), a4)
        check("an item that asks something has its goal too, above the box, and no result", at(a6, '<div class="nwhat">', "askgoalword", "Please decide") and 'class="nbox ok"' not in a6, a6[:1500])
        r5w, d5w = brief("a5"); a5 = article(r5w.text)
        check("an item on hold that asks shows its question and choices, and no waiting block", 'class="bq nq"' in a5 and 'class="iwait"' not in a5 and 'name="choice"' in a5, a5[:3000])
        import datetime as _dt
        b_now = ui_render.Board(str(STORE)); b_late = ui_render.Board(str(STORE), now=b_now.now + _dt.timedelta(days=2))
        now_a, late_a = ui_brief.article(b_now, "a1", None)[0], ui_brief.article(b_late, "a1", None)[0]
        fp_of = lambda text: re.search(r'data-fp="([0-9a-f]+)"', text).group(1)
        age_of = lambda x: re.search(r'<span class="tip ir-age"[^>]*>([^<]*)</span>', x).group(1)
        check("the age is not in the fingerprint: two renders two days apart show another age and carry the same data-fp", age_of(now_a) != age_of(late_a) and fp_of(now_a) == fp_of(late_a), (age_of(now_a), age_of(late_a)))
        check("the age is plain: no amber or red class on the panel's age", not re.search(r'class="tip ir-age [^"]*(amber|red)', late_a), age_of(late_a))
        from stackshot.web.ui import kit as _kit
        check("an item with no project and no owner draws no project line, and the heading form wraps the same top", "ir-proj" not in _kit.top(href="/items/a1", rid="a1", title="t") and _kit.top(href="/items/a1", rid="a1", title="t", heading="h2").startswith('<h2 class="ir-top">')
              and _kit.row(href="/items/a1", rid="a1", title="t").count('<div class="ir-top">') == 1)
        bare = ui_brief.article(ui_render.Board(str(STORE)), "a1", None)[0]; db = Doc(bare)
        listed = " ".join(db.shown().split())
        check("with no answer box the options are listed once under the question, and nothing else is added",
              not db.forms and bare.count('class="iopts"') == 1 and listed.count("Ship it now as it is") == 1 and "Owner" not in listed and "recoword" in listed and bare.find('class="breco ') < bare.find('class="iopts"'), (listed, bare[:2500]))

        # ---- 4b. the item's canvas
        r, d20 = brief("a20"); a20 = article(r.text)
        frames = [a for t, a in d20.tags if t == "iframe"]
        check("an item with a canvas shows it in a frame of the canvas's own raw address, the newest canvas of the item first and unfolded",
              len(frames) == 2 and frames[0].get("src") == f"/canvas/7/raw?v={SHA7[:12]}&fit=1&decide=1" and frames[0].get("sandbox") == "allow-scripts" and frames[0].get("title") == "Canvas", frames)
        check("the older canvas of the item is folded under it and loads only when opened",
              frames[1].get("src") == f"/canvas/3/raw?v={SHA3[:12]}&fit=1" and frames[1].get("loading") == "lazy" and frames[1].get("sandbox") == "allow-scripts"
              and re.search(r'<details class="bcanvas-older"><summary>1 older canvas</summary><section class="bcanvas"><iframe[^>]*/canvas/3/raw', a20) and a20.find("/canvas/7/raw") < a20.find('<details class="bcanvas-older">'), a20[a20.find("<iframe"):][:900])
        check("the frame is sandboxed with scripts only, and the canvas is not read into the brief", "allow-same-origin" not in a20 and "newcanvasword" not in a20 and "oldcanvasword" not in a20)
        check("the canvas sits after the question and the recommendation and before the choices",
              a20.find('class="bq nq"') < a20.find('class="breco nr"') < a20.find("<iframe") < a20.find('class="acards"'), [a20.find(x) for x in ('class="bq nq"', 'class="breco nr"', "<iframe", 'class="acards"')])
        check("a link under it opens the canvas on its own page", '<a class="bcanvas-open" href="/canvas/7">Open the canvas</a>' in a20, a20[a20.find("<iframe"):][:400])
        check("it adds no section heading and the item's link, the question, the recommendation and the choices are all still there",
              not re.search(r"<h[2-6]", a20) and 'class="ir-link"' in a20 and "zebraword" in d20.shown() and "recoword" in d20.shown() and "Ship it now as it is" in a20, d20.shown()[:400])
        fp_of = lambda text: re.search(r'data-fp="([0-9a-f]+)"', text).group(1)
        r, d21 = brief("a21"); a21 = article(r.text)
        check("an item with a mockup link and a canvas shows the canvas and leaves the mockup chip out", "<iframe" in a21 and 'class="mockup"' not in a21 and "/canvas/8/raw" in a21, a21[:500])
        for key, why in (("a15", "no canvas"), ("a22", "a canvas with no current page"), ("a23", "a canvas whose item is no id, and one that cannot be read")):
            got = article(brief(key)[0].text)
            check(f"an item with {why} draws no frame and no canvas link", "<iframe" not in got and "bcanvas" not in got)
        check("the item with a mockup link and no canvas keeps its chip", 'class="mockup"' in article(brief("a17")[0].text))
        check("a canvas that names its item as board#N is the issue-numbered item's", f"/canvas/5/raw?v={SHA5[:12]}&amp;fit=1" in article(brief("5")[0].text))

        # ---- 4c. one question, links as the card draws them, a canvas the item's text links
        r, d60 = brief("a60"); a60 = article(r.text)
        check("the panel draws the ask's Decide text, the same words as the card, and not the brief's own Question line",
              "cardwording" in d60.shown() and "briefwording" not in d60.shown() and "briefwording" not in a60, d60.shown()[:500])
        card = ui_render.Board(str(STORE)).home_ask(ui_render.Board(str(STORE)).item("a60"))[0]
        check("the card and the panel hold one question text", "cardwording" in card and re.sub(r"<[^>]+>", "", card).strip() in d60.shown(), (card, d60.shown()[:300]))
        a63 = article(brief("a63")[0].text)
        check("brief text is drawn by the card's function: bold and a link read as the card draws them", "<strong>boldreco</strong>" in a63 and 'href="https://example.org/ref"' in a63, a63[a63.find("breco"):][:400])
        from stackshot.service import canvas as _cv
        check("an item whose ask links a canvas that names another item shows that canvas in its panel", "/canvas/30/raw" in article(brief("a61")[0].text) and 'href="/canvas/30"' in article(brief("a61")[0].text), article(brief("a61")[0].text)[:300])
        _cv._own_name = lambda: "main"
        got42 = article(brief("a62")[0].text)
        check("a brief link of the form /<board>/canvas/<n> to this board's canvas shows it too, and another board's name does not",
              "/canvas/31/raw" in got42 and _cv.asked_numbers("x https://h.example/main/canvas/5 y /main/canvas/6 main/canvas/7", "main") == [5, 6, 7] and _cv.asked_numbers("https://h.example/other/canvas/5 other/canvas/6", "main") == [], got42[:300])
        SHA9 = put_canvas(12, "a20", PAGE("revisedword"))
        a20b = article(brief("a20")[0].text)
        check("a newer canvas of the item changes the block's fingerprint and the frame's address", fp_of(a20b) != fp_of(a20) and f"/canvas/12/raw?v={SHA9[:12]}&amp;fit=1" in a20b)
        check("the frame's address is one the canvas route serves a signed-in viewer", get("/canvas/12/raw").status_code == 200 and "revisedword" in get("/canvas/12/raw").text)

        # ---- 4b2. a canvas stays with its item for the item's whole life: on its brief and its page, open, decided or completed
        page_of = lambda key: get(f"/items/{key}").text
        ip20 = page_of("a20")
        order = [m.group(1) for m in re.finditer(r'<iframe sandbox="allow-scripts" src="/canvas/(\d+)/raw', ip20)]
        check("the item's page draws every canvas of the item, newest first, the older ones folded",
              order == ["12", "7", "3"] and '<details class="bcanvas-older"><summary>2 older canvases</summary>' in ip20
              and ip20.find("/canvas/12/raw") < ip20.find('class="bcanvas-older"') < ip20.find("/canvas/7/raw") < ip20.find("/canvas/3/raw"), order)
        check("the canvas is not read into the page, and its frame is sandboxed with scripts only", "revisedword" not in ip20 and "allow-same-origin" not in ip20)
        check("each frame names the board's item address, and the page opens a link sent from a frame itself (an item of the board, and nothing else)",
              ip20.count('data-items="/items/"') == 3 and ip20.count('data-canvases="/canvas/"') == 3 and "iframe[data-items]" in ip20 and "data-canvases" in ip20 and "function canvasLink(" in ip20 and "function ssToItem(k,p){location.href=p+k}" in ip20 and "window.open(a.href" not in ip20)
        check("the item's page asks each frame for its page's height and sets the board's theme in its address, and pins the frame to neither a white backdrop nor a light scheme nor a height of its own",
              "/raw?v=" in ip20 and "&amp;fit=1" in ip20 and "function fitIn(" in ip20 and "attributeFilter:['data-theme']" in ip20
              and ".imain .bcanvas>iframe{width:100%;height:360px;border:0;" in ip20 and "background:#fff;color-scheme:light" not in ip20 and "min(70vh,520px)" not in ip20)
        check("an item with no canvas carries no frame-sizing script on its page", "function fitIn(" not in page_of("a15"))
        put_canvas(14, "a4", PAGE("closedcanvasword"))
        ip4, b4 = page_of("a4"), article(brief("a4")[0].text)
        check("a completed item keeps its canvas on its page and in its brief", "/canvas/14/raw" in ip4 and "/canvas/14/raw" in b4 and "closedcanvasword" not in ip4, ip4[:200])
        check("an item with no canvas has no canvas frame on its page", "/canvas/" not in page_of("a15"))
        put_canvas(15, "a12", PAGE("answeredcanvasword"))
        check("an open decision shows its canvas on its page and in its brief before it is answered", "/canvas/15/raw" in page_of("a12") and "/canvas/15/raw" in article(brief("a12")[0].text))
    
        # ---- 4c. the item's own brief (the field, not the `brief` tool): its parts, with the canvas on top
        put_canvas(13, "a24", PAGE("briefcanvasword"))
        r, d24 = brief("a24"); a24 = article(r.text)
        check("an item with a brief asks its question in the box, then the canvas and the choices; the background fold comes after",
              at(a24, "zebraword", "briefreco", "briefrisk", "<iframe", 'class="acards"', 'class="bbrief"') and a24.count('class="bbrief"') == 1, [a24.find(x) for x in ("zebraword", "<iframe", 'class="acards"', 'class="bbrief"')])
        parts_ = re.findall(r'<b class="bpl">([^<]*)</b>', a24)
        check("the parts that are background are the ones under a label there", parts_ == ["Now", "How to check", "First said"], parts_)
        check("the brief's words are all on the page, as text, its lines kept", all(w in d24.shown() for w in ("zebraword", "briefreco", "9 minutes;", "40 seconds.", "briefrisk", "briefcheck", "briefsaid")) and "<b>x</b>" not in a24 and "&lt;b&gt;x&lt;/b&gt;" in a24, d24.shown()[:500])
        check("the ask's Decide text is the one question (the brief's Question line is not drawn beside it) and the brief's recommendation stands for the ask's", a24.count('class="bq nq"') == 1 and a24.count('class="breco nr"') == 1 and "briefq" not in d24.shown() and "recoword" not in d24.shown(), d24.shown()[:400])
        check("the item's link, the choices and the answer box are still there", 'class="ir-link"' in a24 and "Ship it now as it is" in a24 and 'class="acards"' in a24, a24[:300])
        a25 = article(brief("a25")[0].text)
        check("an item with a brief and no canvas draws the brief and no frame", 'class="bbrief"' in a25 and "<iframe" not in a25)
        check("an item with no brief draws the ask: the question line, the recommendation and no brief block", 'class="bq nq"' in a20 and 'class="breco nr"' in a20 and "bbrief" not in a20)
        before = fp_of(a25)
        raw25 = (T / "store/a/25.json").read_text(); j = json.loads(raw25); j["metadata"]["brief"] += "\nRisk: anotherrisk"; (T / "store/a/25.json").write_text(json.dumps(j))
        a25b = article(brief("a25")[0].text)
        (T / "store/a/25.json").write_text(raw25)      # the fixture as it was, for the check that a GET writes nothing
        check("a changed brief changes the block's fingerprint and shows its new words", fp_of(a25b) != before and "anotherrisk" in a25b, a25b[:300])
        from stackshot.web.i18n_catalog import CATALOG as _CAT
        check("the label of each part is in the catalog, English, and the retired ones are gone", all(_CAT.get(f"brief.part.{k}") for k in ("question", "recommendation", "next", "risk", "now", "check", "said", "answer")) and not {"brief.part.after", "brief.part.now_after"} & set(_CAT))
        check("the panel's \"?\" is at its top right corner, in the head, and says only what the panel is: its words are the catalog's, with no item field", a24.find('class="bhead') < a24.find('class="bhelp"') < a24.find('class="bbody"') and a24.count('class="bhelp"') == 1 and d24.tips["xp-brief-help-a24"] == _CAT["brief.help"] and "canvas shows above" in _CAT["brief.help"]
              and not [w for w in ("briefq", "briefrisk", "titleword") if w in _CAT["brief.help"]], d24.tips)
        check("the old combined label of a stored brief still draws, as the Now part with its text", "Now" in re.findall(r'<b class="bpl">([^<]*)</b>', article(brief("a26")[0].text)) and "oldcombinedword" in article(brief("a26")[0].text))

        a27 = article(brief("a27")[0].text)
        check("the Answer part draws under its own label with its lines, on a brief that holds nothing else", re.findall(r'<b class="bpl">([^<]*)</b>', a27) == ["Answer"] and "answerword27 the reply" in a27 and "more27" in a27 and 'bpart bpart-answer' in a27, a27[:400])

        # ---- 4d. the panel in time order: goal, timeline, the now box, next
        def fold_of(text, summary):
            m = re.search(r"<details(?P<a>[^>]*)><summary>" + re.escape(summary) + r"</summary>(?P<b>.*?)</details>", text, re.S)
            return (m.group("a"), m.group("b")) if m else ("", "")
        r28, d28 = brief("a28"); a28 = article(r28.text)
        check("a completed item with an old brief shows its result: the label by outcome, the reason as the headline", "Result · Resolved" in d28.shown() and 'class="nbox ok"' in a28 and "closedreason it is fixed" in a28, a28)
        check("…and the steps it went through, in time order, goal first", at(a28, "goaltwentyeight", '<ol class="tl">', "firstrow", "secondrow", "thirdrow", "fourthrow", "fifthrow", "closedreason"), a28)
        check("a dropped step is left out; a step is its first line", "droppedrow" not in a28 and "subnote" not in a28, a28)
        mid = fold_of(a28, "1 in between")[1]
        check("a closed item folds the middle: the first and the last three rows stay out", "secondrow" in mid and not any(w in mid for w in ("firstrow", "thirdrow", "fourthrow", "fifthrow")), a28)
        from stackshot.web.ui import brief_assets as _ba
        _css = _ba.CSS
        check("the folded timeline row's toggle is its glyph on the line: no dot, no native marker, the summary spans the row, the text starts in the text column, the touch rule is kept", ".tl>li.more::before{display:none}" in _css and ".tl .more summary::-webkit-details-marker{display:none}" in _css and "margin-left:-66px;padding-left:66px" in _css and ".tl .more details[open]>summary::before{content:'▾'}" in _css and "left:0;top:0;z-index:1;width:15px" in _css and ".tl .more summary{min-height:44px" in _css and ".tl .more summary:focus-visible{outline:2px solid" in _css and ".nbox .bev>summary,.bback-old>summary{min-height:44px" in _css, None)
        ev = fold_of(a28, "Evidence (2)")
        check("the outcome bullets are folded under a count", "proofone" in ev[1] and "prooftwo" in ev[1] and "open" not in ev[0], a28)
        bg = fold_of(a28, "Background")
        check("a closed item draws no past question; the old brief is in the closed Background fold", all(w in bg[1] for w in ("briefq", "briefreco", "briefrisk", "briefcheck", "briefsaid"))
              and a28.count("briefq") == 1 and "open" not in bg[0] and 'class="nx"' not in a28, a28)
        r29, d29 = brief("a29"); a29 = article(r29.text)
        box = a29.split('<li class="now">', 1)[-1].split('<li class="nx">', 1)[0]
        check("a to-do: the timeline, then the box with Answer on top, the question, the recommendation, the risk, then the step form and Done",
              "Your to-do" in box and at(box, "replyword29", "briefq", "briefreco", "briefrisk", "<form", 'value="done"'), a29)
        check("…the form is the item page's, once", [f["kind"] for f in d29.forms] == [["data-of", "data-step"]], d29.forms)
        nx = a29.split('<li class="nx">', 1)[-1].split("</ol>", 1)[0]
        check("Next is the brief's Next (written After here)","Next" in nx and "it ends in 40 seconds." in nx, a29)
        early = fold_of(a29, "4 earlier")[1]
        check("an open item shows the newest row, the earlier ones folded", "firstrow" in early and "fifthrow" not in early and at(a29, "4 earlier", "fifthrow", '<li class="now">'), a29)
        bg = fold_of(a29, "Background")[1]
        check("Now and First said go under Background; How to check is in the box with his to-do", all(w in bg for w in ("9 minutes", "briefsaid")) and "briefcheck" in box and not any(w in bg for w in ("briefcheck", "briefq", "replyword29")), a29)
        check("a row from another day shows its date, today's its time", len(re.findall(r'<span class="tt">\d{1,2}/\d{1,2}</span>', a29)) >= 4, re.findall(r'<span class="tt">[^<]*</span>', a29))
        r30, d30 = brief("a30"); a30 = article(r30.text)
        check("an item with no steps and no outcome renders: the result box says none was recorded, no timeline label, no goal", r30.status_code == 200 and "no outcome recorded" in d30.shown()
              and "Timeline" not in d30.shown() and "How it went" not in d30.shown() and "Goal" not in d30.shown(), a30)
        r31, d31 = brief("a31"); a31 = article(r31.text)
        check("with no Goal bullet the stored goal is drawn", "metagoalword" in d31.shown(), a31)
        check("a brief with no labels is drawn as is inside the fold, and the box falls back to the ask", "plainbriefword" in fold_of(a31, "Background")[1] and "zebraword" in a31.split('<details class="bmore bback-old"')[0], a31)
        for k in ("a1", "a24", "a25", "a28", "a29", "a31"):
            t_ = article(brief(k)[0].text)
            check(f"no empty ask box: {k}", not re.search(r'<div class="iask[^"]*">\s*</div>', t_), t_)
        check("the header carries the state tag beside the project", re.search(r'<div class="ir-proj"><a class="pjl"[^>]*>[^<]*</a> <span class="tag t-done">', a28), a28)

        # ---- 4e. the box says enough on its own
        def now_box(key):
            t_ = article(brief(key)[0].text)
            return t_, t_.split('<li class="now">', 1)[-1].split('<li class="nx">', 1)[0].split("</ol></article>", 1)[0].split('<details class="bmore bback-old"', 1)[0]
        a32, box = now_box("a32")
        check("a to-do with a brief question keeps its instructions in view above Done: the numbered steps and the how-to fold",
              at(box, "Reset the network once?", "open Settings, then Network", "choose Reset and confirm", 'value="done"') and "howtoword" in box, box)
        a33, box = now_box("a33")
        check("a step that only says the question again is not drawn twice", "istepbody" not in box and box.count("repeatword") == 1 and 'value="done"' in box, box)
        a34, box = now_box("a34")
        check("a waiting item's Now says what it waits on, with the date", "Until" in box and "Mar 28th" in box, box)
        check("…and the brief of an ask that is not open is under Background, not under Now", not any(w in box for w in ("briefq", "briefreco", "briefrisk"))
              and all(w in fold_of(a34, "Background")[1] for w in ("briefq", "briefreco", "briefrisk")), a34)
        nx = a34.split('<li class="nx">', 1)[-1].split("</ol>", 1)[0]
        check("…and its Next is the item's own next step, the old brief's After under Background", "look again" in nx and "40 seconds" not in nx
              and "it ends in 40 seconds." in fold_of(a34, "Background")[1], a34)
        a35, box = now_box("a35")
        check("an item an agent holds names no session, and draws no old question", "team-back" not in box and "Mover" not in box and "briefq" not in box and "briefq" in fold_of(a35, "Background")[1], a35)
        put_canvas(16, "a34", PAGE("waitingcanvasword"))
        a34, box = now_box("a34")
        check("a waiting item's canvas that asks nothing is shown in the Now box", "/canvas/16/raw" in box and a34.count("/canvas/16/raw") == 1, a34)
        # a canvas with a decision block, on a waiting item with a brief (g41) and one without (g42)
        ASKING = lambda n: f'<!doctype html><title>asks</title><section data-decision="{n}"><div data-option="Yes">Yes</div><div data-option="No">No</div></section>'.encode()
        item("g", 41, brief=BRIEFTXT, next="look again"); item("g", 42, next="look again")
        put_canvas(41, BID(41), ASKING(41)); put_canvas(42, BID(42), ASKING(42))
        a41, box = now_box("41")
        bg = a41.split('<details class="bmore bback-old"', 1)[-1]
        check("a waiting item's canvas that asks for a decision is in the closed Background fold, not in the Now box, so its question does not read as pending",
              "<iframe" not in box and "/canvas/41/raw" in bg and a41.count("/canvas/41/raw") == 1 and not bg.startswith(" open"), a41)
        a42, box = now_box("42")
        check("…and an item with such a canvas and no brief gets the fold for it", "<iframe" not in box and "/canvas/42/raw" in a42.split('<details class="bmore bback-old"', 1)[-1] and 'class="bbrief"' not in a42, a42)
        for n in (41, 42):
            (T / f"store/g/{n}.json").unlink(); (CANVAS / f"{n}/canvas.json").unlink()

        # ---- 4f. the timeline reads the sentences (happened=): an item with some from part way through, then one with only his answers beside them
        raw29 = (T / "store/a/29.json").read_text(); j = json.loads(raw29)
        j["metadata"]["timeline"] = [{"at": now - 2.5 * DAY, "by": "home-here", "text": "sentenceone because"}, {"at": now - 3600, "by": "home-here", "text": "sentencetwo because"}]
        (T / "store/a/29.json").write_text(json.dumps(j))
        mixed = article(brief("a29")[0].text)
        (T / "store/a/29.json").write_text(raw29)
        check("a half-old item: the steps done before its first sentence are rows, then the sentences, and the later steps are not",
              at(mixed, "firstrow", "secondrow", "thirdrow", "sentenceone", "sentencetwo") and "fourthrow" not in mixed and "fifthrow" not in mixed, mixed)
        from stackshot.web.ui import panel_timeline as _ptl
        cl = [{"text": "home-here: early", "status": "done", "at": 10.0}, {"text": "home-here: later", "status": "done", "at": 30.0},
              {"text": "Oliver: picked A", "status": "decided", "at": 40.0}, {"text": "Oliver: pressed it", "status": "done", "at": 50.0},
              {"text": "home-here: gone", "status": "dropped", "at": 60.0}, {"text": "home-here: open", "status": "open"}]
        words = [w for w, _ in _ptl.rows(cl, {"timeline": [{"at": 20.0, "by": "x", "text": "said20"}, {"at": 45.0, "by": "x", "text": "said45"}]}, [{"kind": "decision", "step": True, "ts": 50.0}])]
        check("rows: sentences and his answers in time order, a step done after the first sentence left out unless it is his Done", words == ["early", "said20", "Oliver: picked A", "said45", "Oliver: pressed it"], words)
        words = [w for w, _ in _ptl.rows(cl, {})]
        check("rows: an item with no sentence shows every finished step and answer, as before", words == ["early", "later", "Oliver: picked A", "Oliver: pressed it"], words)

        # ---- 4f2. a comment with an image is a row of the timeline: the image is drawn in it, from the item's own files route
        pic = article(brief("a64")[0].text)
        check("a comment's image is in the panel's timeline: an <img> of the item's files route, under the comment's words",
              re.search(rf'<li class="past">.*?shotword here.*?<img src="/items/a64/files/{PIC}/shot\.png"', pic, re.S) is not None and "commentword" not in pic, pic)
        check("an answer with no files adds no row of files", 'class="mfiles"' not in article(brief("a1")[0].text))

        # ---- 4g. the head says the state and its age once: nothing under it says them again, and what the head does not say stays
        for k, what in (("a35", "an agent's"), ("a34", "a waiting"), ("a9", "a to-do"), ("a1", "a decision"), ("a4", "a completed")):
            t_ = article(brief(k, "?sent=comment")[0].text)
            told = re.search(r'<div class="bsent" data-ok="1">(.*?)</div>', t_, re.S)
            check(f"the notice after a send on {what} item has no Now line", told and "Now:" not in told.group(1) and 'class="bstate"' not in t_, t_[:1500])
        kept_ = (STORE / "a/35.json").read_bytes()
        try:
            def a35_with(**handoff):
                d_ = json.loads(kept_); d_["metadata"]["handoff"] = handoff
                (STORE / "a/35.json").write_text(json.dumps(d_))
                return article(brief("a35", "?sent=comment")[0].text)
            t_ = a35_with(to="team-back", at=now - 3600)
            line = re.search(r'<p class="bstate">(.*?)</p>', t_)
            check("a hand-off not yet taken is still said, once, without the age the head has", line and re.sub(r"<[^>]+>", "", line.group(1)) == "handed over, not yet taken" and t_.count("handed over, not yet taken") == 1, t_)
            def a35_steps(words, running=None, **handoff):
                """The panel of a35 with these steps of an agent, a status line in progress on the step numbered `running`, under a taken hand-off (a since that is not the head's age)."""
                d_ = json.loads(kept_)
                d_["metadata"].update(handoff=handoff or {"to": "somebody-else", "at": now - 120, "taken_at": now - 100}, next="\n".join(f"team-back: {w}" for w in words))
                if running is not None:
                    d_["metadata"]["steps"] = [{"text": f"team-back: {words[running]}", "status": "open", "tag": {"text": "runningword", "state": "in progress", "ts": now - 60}}]
                (STORE / "a/35.json").write_text(json.dumps(d_))
                return article(brief("a35", "?sent=comment")[0].text)
            def said_since(t_):
                return [w for w in (re.sub(r"<[^>]+>", "", x) for x in re.findall(r'<p class="bstate[^"]*">(.*?)</p>', t_)) if w.startswith("since ")]
            def next_row(t_):
                return t_.split('<li class="nx">', 1)[-1].split("</li>", 1)[0] if '<li class="nx">' in t_ else ""
            t_ = a35_steps([])
            check("a since that is not the head's age is still said", len(said_since(t_)) == 1, t_)
            t_ = a35_steps(["firstword", "secondword"])
            check("a step with no status line says no since: the item's state time is not the step's", "firstword" in t_ and said_since(t_) == [], t_)
            t_ = a35_steps(["firstword", "secondword", "thirdword"], running=1)
            check("a step under way says since when", "runningword" in t_ and len(said_since(t_)) == 1, t_)
            check("Next is the first open step after the one under way, not an earlier one", "thirdword" in next_row(t_) and "firstword" not in next_row(t_), next_row(t_))
            t_ = a35_steps(["firstword", "secondword"], running=1)
            check("with no open step after the one under way, Next is another open step", "firstword" in next_row(t_), next_row(t_))
        finally:
            (STORE / "a/35.json").write_bytes(kept_)

        from stackshot.web import wait_words as _ww
        said_ = _ww._t
        _ww._t = lambda key, **fields: "XL-" + key
        try:
            a36 = ui_brief.article(ui_render.Board(str(STORE)), "a36", None)[0]
        finally:
            _ww._t = said_
        check("the server's own wait step is a timeline row in the reader's language", "XL-wait_ask.q.relay" in a36 and "Has what this item is waiting for" not in a36, a36)

        # ---- 5. the answer box in the brief
        foot = art.split('<div class="bfoot">', 1)
        check("under the cards: the note and Send, in one foot inside the form", len(foot) == 2 and '<div class="bfoot"><label class="anote avh"' in art
              and 'value="answer"' in foot[1].split("</form>", 1)[0] and 'name="choice"' not in foot[1] and "</div></form>" in foot[1], art[art.find("bfoot") - 200:][:1500])
        headed = [k for k in ("a1", "a2", "a3", "a9", "5") if re.search(r'<form class="ianswer"[^>]*><b>', article(brief(k)[0].text)) or "<b>Your step</b>" in brief(k)[0].text]
        check("no answer box or step has a heading", not headed, headed)
        fields = lambda doc: [a for t, a in doc.tags if t == "textarea"]
        check("the note box has no placeholder (its name is a label not drawn)", "placeholder" not in fields(d)[0], fields(d))
        check("the comment box and the step's box carry no placeholder either", "placeholder" not in fields(d3)[0] and "placeholder" not in fields(brief("a9")[1])[0], fields(d3))
        check("a comment box has no foot of cards", 'class="bfoot"' not in r3.text.split('<article', 1)[1])

        def tooltip_ok(doc, tid, words, about):
            buttons = [a for t, a in doc.tags if t == "button" and a.get("aria-describedby") == tid]
            popup = [a for _, a in doc.tags if a.get("id") == tid]
            return (len(buttons) == 1 and "xp-b" in buttons[0].get("class", "").split() and buttons[0].get("type") == "button" and buttons[0].get("aria-label") == about and "name" not in buttons[0]
                    and len(popup) == 1 and popup[0].get("role") == "tooltip" and "hidden" in popup[0]
                    and doc.tips.get(tid, "").startswith(words) and words not in doc.shown() and not [a for _, a in doc.tags if words in (a.get("title") or "")])
        check("how to send a pick is behind a ? button, not inline", tooltip_ok(d, "xp-brief-pick-a1", "Pick an option or write a note", "Help: Picking an answer") and _CAT["home.pick_hint_name"] != _CAT["home.confirm"], (d.tips, d.shown()[-600:]))
        check("the panel has its own ? and the pick's, and no ? for the item's matter", tooltip_ok(d, "xp-brief-help-a1", _CAT["brief.help"][:30], "Help: About this panel") and set(d.tips) == {"xp-brief-help-a1", "xp-brief-pick-a1"}, d.tips)
        check("the pick's ? also says where the message goes, so the box has no second ?", all(_CAT[k] in d.tips["xp-brief-pick-a1"] for k in ("answer.where", "answer.where_reply")), d.tips["xp-brief-pick-a1"])
        r9, d9 = brief("a9"); a9 = article(r9.text)
        check("what the Done chip does is behind its ? button, with no hover title left", tooltip_ok(d9, "xp-step-done-a9", "Finishes the step with nothing to say", "Help: Done") and "data-hint" not in a9 and "data-needs-text" in a9, (d9.tips, a9[-1500:]))
        check("a step is shown in its block, ahead of the box, with no ? of its own for the item's matter", re.search(r'<div class="iask istep"><div class="istepbody">.*?</div></div><form class="ianswer" data-step', a9, re.S)
              and "nextword step" in d9.shown() and set(d9.tips) == {"xp-brief-help-a9", "xp-step-done-a9", "xp-answer-where-a9"}, a9)
        css = r.text.split("<style>", 1)[1].split("</style>", 1)[0]
        check("no inline hint is drawn in a brief: the pick's words are only in the click-open ?", ".ahint" not in css and "ahint" not in r.text and r.text.count("Pick an option or write a note") == len(re.findall(r'xp-pop"[^>]*hidden>Pick an option or write a note', r.text)) >= 1)
        check("the ? is the board's shared control: its style and its script are on the brief's page, once", css.count(_explain.CSS) == 1 and Doc(r.text).scripts.count(_explain.JS) == 1)

        # ---- 6. nothing of an item's text becomes markup
        r11, d11 = brief("a11"); art11 = article(r11.text)
        bad = [(t, a) for t, a in d11.tags if t in ("img", "script", "i") or any(k.startswith("on") for k in a) or str(a.get("href") or "").lower().startswith("javascript:")]
        check("an item's words are text everywhere in the brief", not bad and "alert(2)" in art11 and "<script>alert" not in r11.text, bad)
        check("…and no ? holds them", "xp-brief-more-a11" not in d11.tips and "javascript:alert(3)" not in [a.get("href") for _, a in d11.tags], d11.tips)
        r16, d16 = brief("a16"); art16 = article(r16.text)
        bad = [(t, a) for t, a in d16.tags if t in ("img", "script") or any(k.startswith("on") for k in a) or str(a.get("href") or "").lower().startswith("javascript:")]
        check("so is a short ask in no set form", not bad and 'class="iask"' in art16 and "alert(4)" in d16.shown() and "<img" not in art16, (bad, art16[:1500]))

        check("a GET writes nothing", digest() == snap)

        # ---- 7. sending from the brief: the one route, its gates, the notices
        def form_data(key, cookie=ME, **more):
            f = brief(key, cookie=cookie)[1].forms[0]
            data = {n: v for t, ty, n, v in f["fields"] if t == "input" and ty == "hidden"}
            data.update(more); return f["action"], data
        action, data = form_data("a12", choice="Ship", act="answer")
        check("the form carries this member's token and the question it shows", data.get("token") == tok("a12") and data.get("ref"), data)
        before = digest()
        for what, res in (("no session", post(action, data, cookie=None)), ("another origin", post(action, data, headers={**JSON, "Origin": "https://other.example.com"})),
                          ("another member's token", post(action, {**data, "token": tok("a12", EMAIL2)})), ("another item's token", post(action, {**data, "token": tok("a13")}))):
            check(f"refused with {what}, nothing written", res.status_code == 403 and digest() == before, (res.status_code, res.text[:200]))
        res = post(action, {**data, "choice": "", "text": ""})
        check("a blank Send writes nothing and says so in a code that keeps the box", res.json() == {"sent": "empty"} and "empty" in ui_frame._QUIET and digest() == before, res.text)
        _, de = brief("a12", "?sent=empty")
        notes = [a for _, a in de.tags if "bsent" in (a.get("class") or "").split()]
        check("the brief read with that code carries its notice, marked as not sent", notes and notes[0].get("data-ok") == "0" and de.forms and "pick an option" in de.shown().lower(), (notes, de.shown()[:300]))
        fp = lambda doc: doc.tags[0][1].get("data-fp")
        check("a notice does not change the fingerprint", fp(de) == fp(brief("a12")[1]), (fp(de), fp(brief("a12")[1])))
        old = fp(brief("a12")[1])
        res = post(action, data)
        check("the pick is recorded under the signed-in member", res.json() == {"sent": "decision"} and rd("a", 12)["metadata"]["answers"][-1].get("choice") == "Ship" and _members.recorded_by(rd("a", 12)["metadata"]["answers"][-1]) == "Oliver", (res.text, rd("a", 12)["metadata"].get("answers")))
        ra, da = brief("a12", "?sent=decision")
        notes = [a for _, a in da.tags if "bsent" in (a.get("class") or "").split()]
        check("the brief read after it says so, marked as sent, and has changed", notes and notes[0].get("data-ok") == "1" and 'class="isent ok" role="status"' in ra.text and fp(da) != old, (notes, fp(da), old))
        check("after the decision was answered the item keeps its canvas on its page and in its brief", "/canvas/15/raw" in page_of("a12") and "/canvas/15/raw" in ra.text, ra.text[:300])
        notice = re.search(r'<div class="bsent" data-ok="1">(.*?)</div>', ra.text, re.S)
        check("the notice that the answer was recorded says what happens next, once, under it",
              notice and notice.group(1).count('class="isent ok"') == 1 and '<p class="bnow">Next: nextword step</p>' in notice.group(1), notice and notice.group(1))
        class _Md:      # the board's md_line, as `_after` calls it: the step's own words with a bold mark in them
            def md_line(self, step, gid): return f"<b>{step}</b> for {gid}"
        after = ui_brief._after(_Md(), {"gid": "a12", "metadata": {"next": "- the first step\n- the second step"}}, {})
        check("_after: the first next line only, as plain text, in the notice's own paragraph", after == '<p class="bnow">Next: the first step for a12</p>', after)
        check("_after: an item with no next line, or none at all, gives nothing", ui_brief._after(_Md(), {"gid": "a12", "metadata": {}}, {}) == "" == ui_brief._after(_Md(), {"gid": "a12"}, {}))
        check("no notice without a code, or with one the board does not know", 'class="bsent"' not in brief("a12")[0].text and 'class="bsent"' not in brief("a12", "?sent=made-up")[0].text)
        same = fp(brief("a13")[1])
        check("an item nobody touched keeps its fingerprint", fp(brief("a13")[1]) == same)
        it = rd("a", 13); it["metadata"]["ask"] = ASK.replace("zebraword", "otterword"); (STORE / "a/13.json").write_text(json.dumps(it))
        check("a question written again changes the fingerprint", fp(brief("a13")[1]) != same)
        action, data = form_data("a9", act="done")
        res = post(action, data)
        check("a step is ticked from the brief", res.json() == {"sent": "done"}, res.text)
        plain = post(*form_data("a14", choice="Wait", act="answer"), headers={"Origin": BOARD})
        check("without the script the form is the item page's: it lands on the item's page", plain.status_code == 303 and plain.headers["location"] == "/items/a14?sent=decision", (plain.status_code, plain.headers.get("location")))

        # ---- 8. the home page and the item's page
        home = get("/", headers=NAV).text
        hd = Doc(home)
        panels = [a for t, a in hd.tags if t == "aside" and a.get("id") == "brief"]
        check("the home page carries one panel, empty and hidden, a dialog named by the item's title", len(panels) == 1 and panels[0].get("role") == "dialog" and panels[0].get("aria-labelledby") == "brief-title" and "hidden" in panels[0]
              and '<div id="brief-main"></div></aside>' in home, panels)
        acts = [(t, a.get("data-bact"), a.get("aria-label")) for t, a in hd.tags if a.get("data-bact")]
        check("its bar: previous, next, full screen, close; then the panel's own Back to top", [x[1] for x in acts] == ["prev", "next", "full", "close", "top"] and all(lbl for t, _, lbl in acts if t == "button") and acts[-1][2] == "Back to top", acts)
        top = [a for t, a in hd.tags if a.get("id") == "brief-totop"]
        check("that one is the floating button the pages already have", len(top) == 1 and top[0].get("class") == "fab", top)
        check("an open panel moves the page's reload and Back to top beside it and hides neither", "body.brief-open #reload,body.brief-open #totop{right:calc(var(--bw,var(--bw-def)) + 20px)}" in home and "body.brief-open .fab" not in home)
        check("the page's Back to top keeps the history entry's state, which closing the panel reads", "history.replaceState(history.state,'',' ')" in home)
        scripts = [s for s in hd.scripts if "window.ssBrief={" in s]
        check("its script is there once", len(scripts) == 1, len(scripts))
        check("the live refresh leaves a page with a draft in the panel alone and tells the panel of a newer board", any("ssBrief.draft()){newer=true;return}" in s and "stackshot:newer" in s and "dispatchEvent(new CustomEvent('stackshot:newer'" in s for s in hd.scripts))
        at = {mark: next((n for n, s in enumerate(hd.scripts) if mark in s), -1) for mark in ("window.ssBrief={", "SK='ss-home-scroll'")}
        check("the panel takes a title before the installed app's link rule hears the click, and its script reads the address before the home script clears it",
              0 <= at["window.ssBrief={"] < at["SK='ss-home-scroll'"] and "open(k,cur?'step':'click')},true)" in scripts[0] and "takes:function(a)" in scripts[0], at)
        check("the panel opens from a row's title link alone: no click elsewhere on the row, no button, a modifier click left to the link", "e.target.closest('a.ir-link')" in scripts[0] and "e.ctrlKey||e.metaKey||e.shiftKey||e.altKey" in scripts[0] and "bopen" not in scripts[0] and "pills" not in scripts[0])
        check("the box script and the attach script (the paperclip) take a form put in by the script (the send-key script listens on the document, so it needs no re-run)", sum(s.count("addEventListener('stackshot:inserted'") for s in hd.scripts) == 2 and sum("document.addEventListener('stackshot:inserted',all)" in s for s in hd.scripts) == 1, [s.count("stackshot:inserted") for s in hd.scripts])
        links = [a.get("href") for t, a in hd.tags if t == "a" and "ir-link" in (a.get("class") or "").split()]
        check("every row's link is still the item's own page", links and all(re.fullmatch(r"/items/" + _ids._ITEM_KEY, h) for h in links), links)
        ipage = get("/items/a1", headers=NAV).text
        check("the item's page is as it was: no brief, no panel, no ? button, its own script", 'class="bitem"' not in ipage and 'id="brief"' not in ipage and "brief-pick-" not in ipage and "window.ssBrief={" not in ipage
              and "<form class=\"ianswer\" data-cards" in ipage and '<div class="bfoot">' not in ipage, [w for w in ('class="bitem"', 'id="brief"', "brief-pick-") if w in ipage])
        full = get("/items/a1/brief", headers=NAV).text
        fd = Doc(full)
        hrefs = [a.get("href") for t, a in fd.tags if t == "a"]
        check("the full page: the board's header (the way home), then the view alone, with the view's title as its one link to the item's page, shown once, and no panel", '<div id="brief-page"><div class="bback"><a class="b" href="/?item=a1">Back to panel</a></div><article class="bitem"' in full and full.count('<article class="bitem"') == 1
              and hrefs.count("/?item=a1") == 1 and "/" in hrefs and hrefs.count("/items/a1") == 1 and 'pinline' not in full and 'class="bpbar"' not in full and 'id="brief"' not in full and 'id="brief-main"' not in full, hrefs[:20])
        from stackshot.web.i18n_catalog import CATALOG
        named = [k for k, v in CATALOG.items() if "brief" in v.lower() and ("brief" in k) and k != "brief.help"]      # the panel's own "?" is the one place that says who writes the brief
        seen = lambda doc, tags: [doc.shown()] + list(doc.tips.values()) + [a.get(n, "") for _, a in tags for n in ("aria-label", "title", "placeholder", "alt")]
        panel = Doc(home.split('<div id="brief-scrim"', 1)[1].split('<div id="brief-toast"', 1)[0])
        said = [x for x in seen(fd, fd.tags) + seen(panel, panel.tags) + seen(d, d.tags) if "brief" in x.lower() and x != CATALOG["brief.help"]]
        check("the view names itself nowhere a person reads: not in its words, labels or tab title", not named and not said and "<title>a1 · titleword of item a1 - stackshot</title>" in full, (named, said[:5]))
        ran_by = {"card": "window.ssCards=", "box": ui_render._ABOX_JS, "send-key": "form.ianswer textarea,form.hanswer textarea", "brief": "getElementById('brief-page')"}
        gone = [name for name, mark in ran_by.items() if sum(mark in s for s in fd.scripts) != 1]
        check("it runs the card, box, send-key and brief scripts once each, not the item page's sender", not gone and not any("location.replace('/items/" in s for s in fd.scripts), (gone, [s[:60] for s in fd.scripts]))

        # ---- 9. the scripts parse
        if shutil.which("node"):
            for name, group in (("home", hd.scripts), ("full", fd.scripts)):
                for n, s in enumerate(x for x in group if "ssBrief" in x or "xp-b" in x or "stackshot:inserted" in x):
                    f = T / f"{name}{n}.js"; f.write_text(s, encoding="utf-8")
                    p = subprocess.run(["node", "--check", str(f)], capture_output=True, text=True, timeout=60)
                    check(f"{name} script {n} is valid JavaScript", p.returncode == 0, p.stderr[:600])

        # ---- 10. the viewer's language
        (T / "locale/ko.json").write_text(json.dumps({"item.ask.recommend": "XX-reco", "item.ask.stakes": "XX-stakes", "brief.help_name": "XX-panel", "home.pick_hint_name": "XX-pick", "brief.close": "XX-close", "explain.about": "XX-about {what}"}), encoding="utf-8")
        _cfg.CFG.setdefault("ui", {})["locale_dir"] = str(T / "locale")
        uiprefs.set_lang(EMAIL, "ko"); uiprefs.set_lang(EMAIL2, "en")      # the other viewer chose English: with no choice they would read the board's default (ko)
        r, d = brief("a1", cookie=ME)
        check("the brief is drawn in the viewer's language, the ? included", "XX-reco" in d.shown() and "XX-stakes: " in d.shown() and 'aria-label="XX-about XX-panel"' in r.text
              and 'aria-label="XX-about XX-pick"' in r.text, (d.shown()[:600], d.tips))
        check("another viewer's stays English", "XX-" not in article(brief("a1", cookie=SECOND)[0].text))
        home2 = get("/", cookie=ME, headers=NAV).text
        check("the home panel's bar words follow it too, and the rows carry no button", 'aria-label="XX-close"' in home2 and "item contents" not in home2, [x for x in re.findall(r'aria-label="[^"]*"', home2.split('<aside id="brief"', 1)[-1][:900])])
        restore_mode()
    return ran, fails


# ================================================================ part item_brief
def part_item_brief():
    tmp = _scratch.mkdtemp(prefix="itembrief-"); T = pathlib.Path(tmp); _made.append(tmp)
    check, fails, ran = _checker()
    toml = _instance.apply(_instance.base_toml(), keywords=True)
    toml = _instance.set_person(toml)
    _env.write(tmp, toml, prefixes=True, transcripts=("no-such-root", "transcripts"), require_marks=False)
    for d in ("store/a", "store/s", "fleet/a", "state/anchor-hub", "brain/projects", "transcripts/-home-x"): (T / d).mkdir(parents=True)
    NAMES = ("home-front", "team-back", "home-stew")
    U = {n: f"00000000-0000-4000-8000-00000000000{i}" for i, n in enumerate(NAMES, 1)}
    now0 = time.time()
    (T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "testbox", "claude": "1.0.0"}))
    (T / "fleet/a/sessions.json").write_text(json.dumps({u: {"name": n, "machine": "a", "seen": now0} for n, u in U.items()}))
    (T / "store/projects.json").write_text(json.dumps({"pages": {"projects/alpha": {"title": "Alpha", "name": "Alpha", "org": "home", "tags": [], "type": "project", "session": "home-stew", "status": "active",
                                                                                    "board": [], "board_open": 0, "agents": {"home-front": "the front", "team-back": "the back"}, "back_agents": {"team-back": "the back"}}}}))
    (T / "brain/projects/alpha.md").write_text("---\ntitle: Alpha\ndisplay-name: home-stew\nagents:\n  home-front: the front\n  background:\n    team-back: the back\n---\n\n# Alpha\n")
    (T / "store/next-id").write_text("900"); (T / "store/anchors.json").write_text("{}")
    DESC = "- A thing\n- It lives here\n- Done when done"
    def rd(i): return json.loads((T / f"store/{i[0]}/{i[1:]}.json").read_text())
    raw = lambda i: (T / f"store/{i[0]}/{i[1:]}.json").read_text()
    def refused(name, f, *want):
        try:
            out = f(); check(name, False, out)
        except Exception as e:
            check(name, all(w in str(e) for w in want), str(e))
    def refused_nw(name, i, f, *want):
        was = raw(i); refused(name, f, *want); check(name + " (nothing written)", raw(i) == was, None)
    sys.path.insert(0, STACK); logging.disable(logging.INFO)
    from stackshot.web import server; from stackshot.web.tools import anchors as _wt_anchors, route as _wt_route
    from stackshot.model import brief_text as BT
    from stackshot.core import members as _members
    from stackshot.service import update as _update_svc
    from stackshot.web import publish as _web_publish
    from stackshot.web.tools import create as _wt_create, get as _wt_get, update as _wt_update
    _env.no_publish()
    _env.no_owing_note()
    _env.notices()
    H = "asked about the export, because it needs a call"
    upd = lambda i, sender="team-back", **kw: _update_svc._update(i, sender=sender, **({"happened": H, **kw} if "brief" in kw else kw))      # a write that gives a brief gives its timeline sentence too, unless the check passes happened="" itself
    ASK = "Decide: whether to ship it · Recommend: yes · Stakes: none · By: no date"
    BRIEF = ("Question: whether to ship the export change\nRecommendation: yes, it is small\nNow: today the nightly run takes 9 minutes;\nAfter: it ends in 40 seconds.\n"
             "Risk: a slow first night\nHow to check: open the run page\nFirst said: in his message of Monday")
    HINT = "this decision has no brief"
    from stackshot.github import ghsync as _gh
    _gh_shown = lambda g: _gh.shown(g if g[:1].isalpha() else "a" + g)
    def made(out): return (re.match(r"created (\S+)", out) or [0, ""])[1]
    def key(g): return g.rsplit("#", 1)[-1] if "#" in g else g
    def create(**kw):
        return _wt_create._create(description=DESC, project="projects/alpha", owner="home-front", **kw)

    # ================================================================ 1. the field
    out = create(subject="[home] decide with a brief", needs=["decision"], ask=ASK, brief=BRIEF)
    gid = made(out)
    check("1 create: a decision with a brief is created and the reply carries no hint", out.startswith("created") and HINT not in out, out[:300])
    check("1 create: the brief is stored as written in metadata.brief", bool(gid) and rd(key(gid))["metadata"].get("brief") == BRIEF, rd(key(gid))["metadata"] if gid else out)
    g = _wt_get.stackshot_get(gid)
    check("1 get: prints a `brief:` block, every line as written", "\nbrief:\n" + BRIEF + "\n" in "\n" + g + "\n", g[:600])
    r = upd(gid, next="team-back: do the next thing")
    check("1 update: a write that does not pass brief keeps it", rd(key(gid))["metadata"].get("brief") == BRIEF and HINT not in r, (rd(key(gid))["metadata"].get("brief"), r[-200:]))
    NEW = "Question: another\nRisk: small"
    upd(gid, brief=NEW + "\r\n\r\n")
    check("1 update: brief= replaces it, line breaks made \\n and the blank lines at the end dropped", rd(key(gid))["metadata"].get("brief") == NEW, rd(key(gid))["metadata"].get("brief"))
    upd(gid, brief="")
    check("1 update: an empty brief is not passed, it does not clear", rd(key(gid))["metadata"].get("brief") == NEW, rd(key(gid))["metadata"].get("brief"))
    upd(gid, brief="none")
    check("1 update: brief=\"none\" clears it", "brief" not in rd(key(gid))["metadata"], rd(key(gid))["metadata"])
    upd(gid, brief=BRIEF); upd(gid, clear_brief=True)
    check("1 update: clear_brief=true clears it", "brief" not in rd(key(gid))["metadata"], rd(key(gid))["metadata"])
    upd(gid, brief=BRIEF)
    refused_nw("1 update: a clear beside a new text is refused", key(gid), lambda: upd(gid, brief="text", clear_brief=True), "clear_brief")
    refused_nw("1 update: over the cap is refused with the cap, nothing written", key(gid), lambda: upd(gid, brief="x" * (BT.MAX + 1)), "at most 2000 characters", f"got {BT.MAX + 1}")
    upd(gid, brief="y" * BT.MAX)
    check("1 update: a brief of exactly the cap is kept", len(rd(key(gid))["metadata"].get("brief", "")) == BT.MAX)
    refused("1 create: over the cap is refused", lambda: create(subject="[home] too long a brief", needs=["decision"], ask=ASK, brief="x" * (BT.MAX + 1)), "at most 2000 characters")
    refused("1 create: not a string is refused", lambda: _wt_create._create(subject="[home] odd brief", description=DESC, project="projects/alpha", owner="home-front", needs=["decision"], ask=ASK, brief=5), "brief is a string")

    # ================================================================ 2. the hint
    out = create(subject="[home] decide without a brief", needs=["decision"], ask=ASK)
    g2 = made(out)
    check("2 create: a decision with no brief is created, and the reply carries the hint once", out.startswith("created") and out.count(HINT) == 1 and "not the `brief` tool" in out, out[-500:])
    r = upd(g2, next="team-back: look again")
    check("2 update: a decision with no brief carries the hint once on a later write too, and nothing is refused", r.startswith("updated") and r.count(HINT) == 1, r[-400:])
    r = upd(g2, brief=BRIEF)
    check("2 update: the write that gives the brief carries no hint", r.startswith("updated") and HINT not in r, r[-300:])
    out = create(subject="[home] plain work item", mover="team-back", next="team-back: do it")
    check("2 create: an item that is no decision has no hint", out.startswith("created") and HINT not in out, out[-300:])
    out = create(subject="[home] plain work item with a brief", mover="team-back", next="team-back: do it", brief=BRIEF)
    g3 = made(out)
    check("2 create: an item that is no decision may carry a brief all the same, and get prints it", out.startswith("created") and HINT not in out and "\nbrief:\n" in "\n" + _wt_get.stackshot_get(g3), out[-300:])
    upd(g2, brief="none")
    r = upd(g2, status="completed", outcome="done", reason="finished the check by hand", outcome_text="- it shipped")
    check("2 update: a closed decision has no hint", HINT not in r and rd(key(g2))["status"] == "completed", r[-300:])
    check("2 hint(): only an open decision with no brief", BT.hint({"status": "open", "metadata": {"needs": ["decision"]}}) == BT.HINT and not BT.hint({"status": "open", "metadata": {"needs": ["decision"], "brief": "x"}})
          and not BT.hint({"status": "open", "metadata": {"needs": ["external"]}}) and not BT.hint({"status": "completed", "metadata": {"needs": ["decision"]}}) and not BT.hint({"status": "open", "metadata": {}}))

    # ================================================================ 3. the parts
    P = BT.parts(BRIEF)
    check("3 parts: an old seven-part brief still reads, After as Next, each part with its own lines", [k for k, _ in P] == ["question", "recommendation", "now", "next", "risk", "check", "said"] and P[2][1] == "today the nightly run takes 9 minutes;" and P[3][1] == "it ends in 40 seconds.", P)
    check("3 parts: Next is a part of its own label", BT.parts("Next: it ends sooner") == [("next", "it ends sooner")] and BT.parts("After: a") == [("next", "a")])
    check("3 folded_note: names the folded parts a brief uses, and says nothing of a brief without them",
          all(w in BT.folded_note(BRIEF) for w in ("Now", "How to check", "First said")) and BT.folded_note("Question: q\nRecommendation: r\nNext: n\nRisk: k\nAnswer: a") == "", BT.folded_note(BRIEF))
    check("3 parts: text before the first label, and a brief with no label, is one piece with no key", BT.parts("some words\nmore words") == [("", "some words\nmore words")] and BT.parts("intro\nRisk: r")[0][0] == "" and BT.parts("intro\nRisk: r")[1] == ("risk", "r"))
    check("3 parts: another word for a part is read as the part, and a colon in a sentence is no label", BT.parts("Recommend: yes\nNote that: x")[0] == ("recommendation", "yes\nNote that: x"), BT.parts("Recommend: yes\nNote that: x"))
    check("3 parts: the old combined label is read as the Now part, and its text is kept", BT.parts("Now and after: a\nb") == [("now", "a\nb")] and BT.parts("Before and after: a") == [("now", "a")] and BT.parts("Now / after: a") == [("now", "a")])
    check("3 parts: the Answer part is read as a part, and answer_of gives its lines alone", BT.parts("Question: q\nAnswer: a\nb") == [("question", "q"), ("answer", "a\nb")] and BT.answer_of({"metadata": {"brief": "Question: q\nAnswer: a\nb"}}) == "a\nb" and BT.answer_of({"metadata": {"brief": "Question: q"}}) == "" and BT.answer_of({}) == "" and "answer" in dict(BT.LABELS))
    check("3 parts: an empty brief has no parts", BT.parts("") == [] and BT.kept({"metadata": {"brief": "  "}}) == "" and BT.kept({}) == "")

    # ================================================================ 4. the tool text
    import inspect
    create_args, update_args = (inspect.signature(f).parameters for f in (_wt_create.stackshot_create, _wt_update.stackshot_update))
    check("4 text: the create tool takes brief and the update tool takes brief and clear_brief", "brief" in create_args and {"brief", "clear_brief"} <= set(update_args), (list(create_args), list(update_args)))

    # ================================================================ 5. the refusal: a session's write that puts a decision carries its brief
    from stackshot.service import writes as _writes
    from stackshot.core import config as _cfg
    _cfg.CFG.setdefault("model", {})["brief_required"] = True      # the suites' base config switches the rule off; this one is about it
    SDESC = "- Goal: the export change ships\n- It lives here\n- Done when done"
    def screate(**kw): return _wt_create._create(description=SDESC, project="projects/alpha", owner="home-front", **kw)
    def sess(f):
        with _writes.session_write():
            return f()
    BRIEF_S = BRIEF + "\nSearched: items and search for the export change, found one closed decision on the nightly run that does not settle this"      # the line a decision's brief carries
    WANT = ("needs a brief", "brief=<text>", "Question", "Next (", "happened=<", "2000 characters", "Nothing was written")
    refused("5 create: a decision with no brief is refused, naming what to add and how", lambda: sess(lambda: screate(subject="[home] refused with no brief", needs=["decision"], ask=ASK)), *WANT)
    out = sess(lambda: screate(subject="[home] accepted with a brief", needs=["decision"], ask=ASK, brief=BRIEF_S, happened=H))
    g5 = made(out)
    check("5 create: the same decision with a brief is created and stores it", out.startswith("created") and rd(key(g5))["metadata"].get("brief") == BRIEF_S, out[:300])
    out = sess(lambda: screate(subject="[home] plain work, no decision", mover="team-back", next="team-back: do it"))
    check("5 create: an item that puts no decision needs no brief", out.startswith("created"), out[:300])
    # an old decision (stored before the rule, no brief): reads and writes that leave its ask alone keep working; only a write that sets the decision asks for the brief
    old = made(create(subject="[home] old decision from before the rule", needs=["decision"], ask=ASK))
    check("5 old decision: stored with no brief", bool(old) and "brief" not in rd(key(old))["metadata"], old)
    check("5 old decision: get still reads it", "Decide: whether to ship it" in _wt_get.stackshot_get(old))
    r = sess(lambda: upd(old, next="team-back: look again"))
    check("5 old decision: a session's write that leaves its ask alone is not refused (hint only)", r.startswith("updated") and HINT in r, r[-300:])
    ASK2 = "Decide: whether to ship it on Friday · Recommend: yes · Stakes: none · By: no date"
    refused_nw("5 old decision: a write that changes its ask is refused without a brief", key(old), lambda: sess(lambda: upd(old, ask=ASK2)), *WANT)
    r = sess(lambda: upd(old, ask=ASK2, brief=BRIEF_S))
    check("5 old decision: the write that changes the ask with a brief is accepted", r.startswith("updated") and rd(key(old))["metadata"].get("brief") == BRIEF_S, r[-300:])
    plain = made(create(subject="[home] plain item to turn into a decision", mover="team-back", next="team-back: do it"))
    refused_nw("5 update: making an item a decision without a brief is refused", key(plain), lambda: sess(lambda: upd(plain, needs=["decision"], ask=ASK)), *WANT)
    r = sess(lambda: upd(plain, needs=["decision"], ask=ASK, brief=BRIEF_S))
    check("5 update: with a brief it is accepted", r.startswith("updated") and rd(key(plain))["metadata"].get("brief") == BRIEF_S, r[-300:])
    # a write that is not a session's (a script, the server) is not judged
    out = create(subject="[home] script write with no brief", needs=["decision"], ask=ASK)
    check("5 not a session's write: a decision with no brief is created", out.startswith("created"), out[:200])
    # clearing the ask of an old decision: the refusal says it is a clear and how to drop the decision
    old2 = made(create(subject="[home] old decision whose ask is cleared", needs=["decision"], ask=ASK))
    refused_nw("5 clear_ask: the refusal reads as a clear and names the way to drop the decision", key(old2), lambda: sess(lambda: upd(old2, clear_ask=True)), *WANT, "only clears the ask", "change needs")
    try:
        sess(lambda: upd(old2, ask=ASK2)); msg = "not refused"
    except Exception as e:
        msg = str(e)
    check("5 changed ask: the refusal does not carry the clear wording", "needs a brief" in msg and "only clears the ask" not in msg, msg)
    # a write labeled as a script's, coming through the tool, is not judged
    r = sess(lambda: upd(old2, sender="a script on box-a", ask=ASK2))
    check("5 script sender: a decision's changed ask with no brief is not refused", r.startswith("updated"), r[-300:])
    # the config key: false switches the rule off, the default (key absent) is on
    _cfg.CFG["model"]["brief_required"] = False
    out = sess(lambda: screate(subject="[home] key false, no brief", needs=["decision"], ask=ASK))
    check("5 config: brief_required=false lets a decision with no brief through", out.startswith("created"), out[:200])
    del _cfg.CFG["model"]["brief_required"]
    refused("5 config: with the key absent the rule is on", lambda: sess(lambda: screate(subject="[home] key absent, no brief", needs=["decision"], ask=ASK)), *WANT)
    _cfg.CFG["model"]["brief_required"] = True
    D = {"status": "open", "metadata": {"needs": ["decision"], "ask": "a"}}
    check("5 owed(): a decision set by the write; not one left alone, one with a brief or a closed one",
          BT.owed(D) and not BT.owed(D, D) and BT.owed({"status": "open", "metadata": {"needs": ["decision"], "ask": "b"}}, D)
          and not BT.owed({"status": "open", "metadata": {"needs": ["decision"], "brief": "x"}}) and not BT.owed({"status": "completed", "metadata": {"needs": ["decision"]}}))
    # ================================================================ 6. the same rule for a step put to the owner
    STEP = "check the export run page and say if the 40 seconds holds"
    WANT6 = ("a step for him needs a brief", "brief=<text>", "Question", "Next (", "happened=<", "2000 characters", "Nothing was written")
    s_plain = made(create(subject="[home] plain item that gets a step of his", mover="team-back", next="team-back: do it"))
    refused_nw("6 update: a step for him with no brief is refused, naming what to add", key(s_plain), lambda: sess(lambda: upd(s_plain, step=STEP)), *WANT6)
    r = sess(lambda: upd(s_plain, step=STEP, brief=BRIEF_S))
    check("6 update: the step with a brief is accepted and stores it", r.startswith("updated") and rd(key(s_plain))["metadata"].get("brief") == BRIEF_S and rd(key(s_plain))["metadata"].get("state") == "your-step", (r[-300:], rd(key(s_plain))["metadata"]))
    r = sess(lambda: upd(s_plain, next="team-back: a note"))
    check("6 update: an item that has the brief is not refused on a later write", r.startswith("updated"), r[-300:])
    # an old item of his step with no brief: a write that leaves the step alone is not refused; one that changes the step is
    s_old = made(create(subject="[home] old step of his from before the rule", mover="team-back", next="team-back: do it")); upd(s_old, step=STEP)
    check("6 old step: stored with no brief and in your-step", "brief" not in rd(key(s_old))["metadata"] and rd(key(s_old))["metadata"].get("state") == "your-step", rd(key(s_old))["metadata"])
    r = sess(lambda: upd(s_old, description=SDESC + "\n- also this"))
    check("6 old step: a write to another field is not refused", r.startswith("updated"), r[-300:])
    refused_nw("6 old step: a write that changes the step is refused without a brief", key(s_old), lambda: sess(lambda: upd(s_old, step=STEP + " again")), *WANT6)
    # the step handed back to an agent in the same write, or done, puts nothing to him
    r = sess(lambda: upd(s_old, step="none", next="team-back: take it from here"))
    check("6 cleared in the same write: step=\"none\" withdrawing the step is not refused", r.startswith("updated") and rd(key(s_old))["metadata"].get("state") != "your-step", (r[-300:], rd(key(s_old))["metadata"]))
    # a decision and a step together name both
    both = made(create(subject="[home] decision then step", mover="team-back", next="team-back: do it"))
    refused_nw("6 both: a decision and a step set together are named together", key(both), lambda: sess(lambda: upd(both, needs=["decision"], ask=ASK, step=STEP)), "needs a brief")
    # the model: only an open item that puts a step to him, and only when this write sets it
    S = {"status": "open", "metadata": {"state": "your-step", "step": "a"}}
    check("6 owed(): a step set by the write; not one left alone, one with a brief, a closed or agent's one, or a cleared one",
          BT.owed(S) and not BT.owed(S, S) and BT.owed({**S, "metadata": {**S["metadata"], "step": "b"}}, S) and not BT.owed({**S, "metadata": {**S["metadata"], "brief": "x"}})
          and not BT.owed({**S, "status": "completed"}) and not BT.owed({**S, "metadata": {"state": "doing", "step": "a"}}) and not BT.owed({**S, "metadata": {"state": "your-step", "step": ""}}, S)
          and not BT.owed({"status": "open", "metadata": {"state": "doing"}}, S), BT._put(S))

    # ================================================================ 6b. a step (like a decision) says what was searched in his earlier answers and orders
    OWNER_NAME = _members.first_name()
    WANT6B = ("needs a Searched: line", "answers and orders", "why none of it settles", "does not settle this because", "Nothing was written")
    q = made(create(subject="[home] step that owes its search", mover="team-back", next="team-back: do it"))
    refused_nw("6b step: a brief with no Searched: line is refused, with a worked example", key(q), lambda: sess(lambda: upd(q, step=STEP, brief=BRIEF)), "a step for him", *WANT6B)
    refused_nw("6b step: \"none\" is no search", key(q), lambda: sess(lambda: upd(q, step=STEP, brief=BRIEF + "\nSearched: none")), *WANT6B)
    refused_nw("6b step: a bare \"none found\" says not what was searched", key(q), lambda: sess(lambda: upd(q, step=STEP, brief=BRIEF + "\nSearched: none found.")), "not what was searched", *WANT6B)
    refused_nw("6b decision: a bare \"none found\" is refused too", key(q), lambda: sess(lambda: upd(q, needs=["decision"], ask=ASK, brief=BRIEF + "\nSearched: none found")), "a decision put to him", "not what was searched")
    r = sess(lambda: upd(q, step=STEP, brief=BRIEF_S))
    check("6b step: with the line it is accepted", r.startswith("updated") and rd(key(q))["metadata"].get("state") == "your-step", r[-300:])
    r = sess(lambda: upd(q, step=STEP, description=SDESC + "\n- more"))
    check("6b standing step: the same text again is not judged", r.startswith("updated"), r[-300:])
    refused_nw("6b reword: a new action is judged again", key(q), lambda: sess(lambda: upd(q, step=STEP + " and also the log", brief=BRIEF)), *WANT6B)
    old6 = made(create(subject="[home] old step with no search", mover="team-back", next="team-back: do it")); upd(old6, step=STEP)
    check("6b not a session's write: a step with no brief is stored", rd(key(old6))["metadata"].get("state") == "your-step", rd(key(old6))["metadata"])
    r = sess(lambda: upd(old6, description=SDESC + "\n- more"))
    check("6b standing step with no brief: a write that leaves it alone is not judged", r.startswith("updated"), r[-300:])
    refused_nw("6b next line: a new line for him beside his standing step is judged", key(old6), lambda: sess(lambda: upd(old6, next=f"{OWNER_NAME}: also send the run log to the vendor")), "a step for him", *WANT6B)
    r = sess(lambda: upd(old6, next=f"{OWNER_NAME}: also send the run log to the vendor", brief=BRIEF_S))
    check("6b next line: with the line it is accepted", r.startswith("updated") and "vendor" in raw(key(old6)), r[-300:])
    r = sess(lambda: upd(old6, description=SDESC + "\n- and more"))
    check("6b next line: once there it is not judged again", r.startswith("updated"), r[-300:])
    _cfg.CFG.setdefault("board", {})["agents"] = False
    q2 = made(create(subject="[home] a member's own step on a board with no agents", mover="team-back", next="team-back: do it"))
    r = sess(lambda: upd(q2, step=STEP))
    check("6b a board with no agents: the member's own step is not judged", r.startswith("updated"), r[-300:])
    del _cfg.CFG["board"]["agents"]

    # a member who is no admin, writing through their own connector, owes no Searched: line for a step or a next line; a decision of theirs owes it as any decision did, and the brief is owed as ever
    from stackshot.service import member_scope as _scope
    qm = made(create(subject="[home] a step a member's own connector writes", mover="team-back", next="team-back: do it"))
    qd = made(create(subject="[home] a decision a member's own connector writes", mover="team-back", next="team-back: do it"))
    held_as = _scope.CALLER.set("member@example.test")
    try:
        check("6b member connector: the caller is a held member", _scope.held_member(_scope.CALLER.get()))
        refused_nw("6b member connector: a step with no brief is still refused", key(qm), lambda: sess(lambda: upd(qm, step=STEP)), "needs a brief")
        r = sess(lambda: upd(qm, step=STEP, brief=BRIEF))
        check("6b member connector: step= with no Searched: line is accepted", r.startswith("updated") and rd(key(qm))["metadata"].get("state") == "your-step", r[-300:])
        r = sess(lambda: upd(qm, next=f"{OWNER_NAME}: also send the run log to the vendor", brief=BRIEF))
        check("6b member connector: a next line with no Searched: line is accepted", r.startswith("updated") and "vendor" in raw(key(qm)), r[-300:])
        refused_nw("6b member connector: a decision with no Searched: line is still refused", key(qd), lambda: sess(lambda: upd(qd, needs=["decision"], ask=ASK, brief=BRIEF)), "needs a Searched: line")
        r = sess(lambda: upd(qd, needs=["decision"], ask=ASK, brief=BRIEF + "\nSearched: none found"))      # a member who does not own the board: the write is then held for the owner's OK (service/owner_ok.py)
        check("6b member connector: a decision with a bare \"none found\" is accepted", r.startswith("updated"), r[:300])
    finally:
        _scope.CALLER.reset(held_as)

    # the member's own writes and the server's: no tool call, so nothing is asked of them (no brief here names a search)
    from stackshot.service import answer as _answer_svc, watching as _watching
    def note_on(title, text):
        g = made(create(subject=title, mover="team-back", next="team-back: do it")); upd(g, step=STEP)
        return g, _answer_svc._answer(key(g), "", text, "note")
    mine, code = note_on("[home] a step the member answers", "what does this mean?")
    check("6b the member's note on a step with no Searched: line is recorded", bool(rd(key(mine))["metadata"].get("answers")), (code, rd(key(mine))["metadata"]))
    later = made(create(subject="[home] a step the member put off", mover="team-back", next="team-back: do it"))
    upd(later, wake=time.strftime("%Y-%m-%d", time.localtime(now0 + 2 * 86400)), hold=True, wait_basis="the export window ends " + time.strftime("%Y-%m-%d", time.localtime(now0 + 2 * 86400)))
    f = T / f"store/{key(later)[0]}/{key(later)[1:]}.json"      # as a "tomorrow" on their step leaves it: parked, with the step kept (waits/parked_step.py)
    it = json.loads(f.read_text()); it["metadata"]["noted_step"] = {"step": STEP, "step_lines": None, "who": _members.first_name(), "armed": True, "line": False, "note": "tomorrow", "at": now0}; f.write_text(json.dumps(it))
    _watching.watch_pass(time.time() + 4 * 86400)
    back = rd(key(later))["metadata"]
    check("6b the server hands a parked step back with no Searched: line", back.get("state") == "your-step" and back.get("step") == STEP, back)

    # ================================================================ 7. a step that changes over a brief written for the earlier one; one language for the step, his lines and the brief
    # (the repository holds no Hangul: the Korean texts are escapes)
    STEP_EN = "Open the export run page and say if the 40 seconds holds"
    STEP_KO = "\uc2e4\ud589 \ud398\uc774\uc9c0\ub97c \uc5f4\uc5b4 40\ucd08\uac00 \ub9de\ub294\uc9c0 \ub9d0\ud574 \uc8fc\uc138\uc694"
    BRIEF_KO = "Question: \uc2e4\ud589 \ud398\uc774\uc9c0\uc758 40\ucd08\ub97c \ud655\uc778\ud574 \uc8fc\uc138\uc694\nRecommendation: \uc608, \uc791\uc740 \ubcc0\uacbd\uc785\ub2c8\ub2e4\nRisk: \uccab \ubc24\uc774 \ub290\ub9b4 \uc218 \uc788\uc74c\nSearched: \ud56d\ubaa9 \uac80\uc0c9 \uacb0\uacfc \uc5c6\uc74c"
    WANT7 = ("written for an earlier step", "brief=<text>", "clear_brief", "Nothing was written")
    LANG = "reads"      # the note's own word: "<owner> reads one language, and these differ: the step is English, the brief is Korean"
    s7 = made(create(subject="[home] step that changes over its brief", mover="team-back", next="team-back: do it"))
    r = sess(lambda: upd(s7, step=STEP_EN, brief=BRIEF_S))
    check("7 first step with its brief: accepted, no language note (English and English)", r.startswith("updated") and LANG not in r, r[-400:])
    refused_nw("7 stale brief: a new step text over a brief this call leaves alone is refused, naming both fixes", key(s7), lambda: sess(lambda: upd(s7, step=STEP_EN + " again")), *WANT7)
    refused_nw("7 stale brief: a reworded step in the other language is refused the same way", key(s7), lambda: sess(lambda: upd(s7, step=STEP_KO)), *WANT7)
    r = sess(lambda: upd(s7, step=STEP_EN))
    check("7 unchanged step: the same step text again is not refused", r.startswith("updated") and rd(key(s7))["metadata"].get("brief") == BRIEF_S, r[-300:])
    r = sess(lambda: upd(s7, description=SDESC + "\n- and this"))
    check("7 unrelated write: a write that leaves the step alone is not refused", r.startswith("updated"), r[-300:])
    BRIEF2 = BRIEF_S + "\nAnswer: it was 38 seconds"
    r = sess(lambda: upd(s7, step=STEP_EN + " again", brief=BRIEF2))
    check("7 new brief in the same call: accepted and stored", r.startswith("updated") and rd(key(s7))["metadata"].get("brief") == BRIEF2 and rd(key(s7))["metadata"].get("step") == STEP_EN + " again", r[-300:])
    _cfg.CFG["model"]["brief_required"] = False      # a step of his with no brief is otherwise refused for the missing brief; this check is about the stale one
    r = sess(lambda: upd(s7, step=STEP_EN + " a third time", clear_brief=True))
    check("7 clear in the same call: clear_brief=true with a new step is accepted and the brief is gone", r.startswith("updated") and "brief" not in rd(key(s7))["metadata"], (r[-300:], rd(key(s7))["metadata"]))
    upd(s7, brief=BRIEF_S)
    r = sess(lambda: upd(s7, step=STEP_EN + " a fourth time", brief="none"))
    check("7 clear in the same call: brief=\"none\" with a new step is accepted", r.startswith("updated") and "brief" not in rd(key(s7))["metadata"], (r[-300:], rd(key(s7))["metadata"]))
    r = sess(lambda: upd(s7, step=STEP_EN + " a fifth time"))
    check("7 no brief held: a new step text with no brief to go stale is not refused", r.startswith("updated"), r[-300:])
    _cfg.CFG["model"]["brief_required"] = True
    s7b = made(create(subject="[home] script write over a brief", mover="team-back", next="team-back: do it")); upd(s7b, step=STEP_EN, brief=BRIEF_S)
    r = upd(s7b, step=STEP_EN + " by a script write")
    check("7 not a session's write: a new step over a kept brief is not refused", r.startswith("updated"), r[-300:])
    # the language note: a note in the reply, never a refusal
    s8 = made(create(subject="[home] english step korean brief", mover="team-back", next="team-back: do it"))
    r = sess(lambda: upd(s8, step=STEP_EN, brief=BRIEF_KO))
    check("7 Korean brief over an English step: written, and the reply says which differ", r.startswith("updated") and LANG in r and "the step is English" in r and "the brief is Korean" in r and "nothing was refused" in r, r[-500:])
    check("7 Korean brief over an English step: stored as written", rd(key(s8))["metadata"].get("brief") == BRIEF_KO and rd(key(s8))["metadata"].get("step") == STEP_EN, rd(key(s8))["metadata"])
    s9 = made(create(subject="[home] korean step english brief", mover="team-back", next="team-back: do it"))
    r = sess(lambda: upd(s9, step=STEP_KO, brief=BRIEF_S))
    check("7 English brief under a Korean step: the note names the other way round", LANG in r and "the step is Korean" in r and "the brief is English" in r, r[-500:])
    s10 = made(create(subject="[home] korean step korean brief", mover="team-back", next="team-back: do it"))
    r = sess(lambda: upd(s10, step=STEP_KO, brief=BRIEF_KO))
    check("7 Korean and Korean: no note", r.startswith("updated") and LANG not in r, r[-400:])
    # the call log tags a call whose reply got the language note `note: ["language-mix"]` (no text); a call that did not mix carries no tag
    from stackshot.core import call_log as _calls
    def logged(call):
        tok = _calls.begin()
        try: out = call()
        finally: fixes, _ = _calls.end_detail(tok)
        _calls.record("update", True, item="an-item", sender="home-here", fixes=fixes, req=1, now=1_800_000_000)
        return out, [json.loads(ln) for ln in next((T / "state/calls").glob("*.jsonl")).read_text().splitlines()][-1]
    s13 = made(create(subject="[home] language note in the call log", mover="team-back", next="team-back: do it"))
    r, row = logged(lambda: sess(lambda: upd(s13, step=STEP_EN, brief=BRIEF_KO)))
    check("7 call log: an update whose reply got the language note is tagged note=language-mix, with no note text", LANG in r and row.get("note") == ["language-mix"] and "reads one language" not in json.dumps(row), (r[-300:], row))
    r, row = logged(lambda: sess(lambda: upd(s13, step=STEP_KO, brief=BRIEF_KO)))
    check("7 call log: an update that did not mix languages has no note tag", LANG not in r and "note" not in row, (r[-300:], row))
    s11 = made(create(subject="[home] english step name-only brief", mover="team-back", next="team-back: do it"))
    r = sess(lambda: upd(s11, step=STEP_EN, brief="Question: box-a `stackshot update` box-b\nRisk: #12\nSearched: items, none found"))
    check("7 a brief of ASCII names, ids and a code span is neutral: no note", r.startswith("updated") and LANG not in r, r[-400:])
    s12 = made(create(subject="[home] english step backtick korean", mover="team-back", next="team-back: do it"))
    r = sess(lambda: upd(s12, step=STEP_EN, brief="Question: open `" + STEP_KO + "` and read the run page\nRisk: none\nSearched: items, none found"))
    check("7 Hangul inside backticks is ignored: an English brief with a quoted Korean span agrees with an English step", r.startswith("updated") and LANG not in r, r[-400:])
    # the model: language_of reads Hangul outside backticks, links and ids; no letters left is neutral
    L = BT.language_of
    check("7 language_of: Korean, English and neutral",
          L(STEP_KO) == "Korean" and L(STEP_EN) == "English" and L("") == "" and L("`" + STEP_KO + "`") == "" and L("box-a box-b") == "" and L("see https://example.com/\uc2e4\ud589\ud398\uc774\uc9c0") == "" and L("#12 `x`") == ""
          and L("Run `x` on box-a and then " + STEP_KO) == "Korean" and L("`code` open the page and check it") == "English", [L(STEP_KO), L(STEP_EN), L("box-a")])
    own = _cfg.owner()
    mix = {"status": "open", "metadata": {"state": "your-step", "step": STEP_EN, "next": f"{own}: {STEP_KO}", "brief": BRIEF_KO}}
    n = BT.language_note(mix, None)
    check("7 language_note: names the step, his next line and the brief with their languages", "the step is English" in n and "his next line is Korean" in n and "the brief is Korean" in n and not n.startswith("Refused"), n)
    check("7 language_note: no note when they agree, when a part is neutral, or when this write touched none of them",
          not BT.language_note({**mix, "metadata": {**mix["metadata"], "step": STEP_KO}}, None) and not BT.language_note({**mix, "metadata": {**mix["metadata"], "step": "box-a"}}, None) and not BT.language_note(mix, mix)
          and not BT.language_note({**mix, "status": "completed"}, None))
    check("7 stale(): a changed step over a kept brief the call does not touch; not an unchanged one, a touched brief, a cleared step or no brief",
          BT.stale({"status": "open", "metadata": {"step": "b", "brief": "x"}}, {"status": "open", "metadata": {"step": "a", "brief": "x"}}, False)
          and not BT.stale({"status": "open", "metadata": {"step": "a", "brief": "x"}}, {"status": "open", "metadata": {"step": "a", "brief": "x"}}, False)
          and not BT.stale({"status": "open", "metadata": {"step": "b", "brief": "x"}}, {"status": "open", "metadata": {"step": "a", "brief": "x"}}, True)
          and not BT.stale({"status": "open", "metadata": {"step": "", "brief": "x"}}, {"status": "open", "metadata": {"step": "a", "brief": "x"}}, False)
          and not BT.stale({"status": "open", "metadata": {"step": "b"}}, {"status": "open", "metadata": {"step": "a"}}, False))
    check("7 stale(): his next line changed counts as the step changed", BT.stale({"status": "open", "metadata": {"next": f"{own}: new line", "brief": "x"}}, {"status": "open", "metadata": {"next": f"{own}: old line", "brief": "x"}}, False))

    # ================================================================ 8. the create path: its gate faults are still raised as refusals, and a language note is a note
    refused("8 create: a session create that main refuses (a decision with no brief) is still refused", lambda: sess(lambda: screate(subject="[home] still refused with no brief", needs=["decision"], ask=ASK)), "Refused:", "needs a brief")
    try:
        sess(lambda: screate(subject="[home] two faults at once", needs=["decision"], ask=ASK, next="a line that names nobody and says nothing of a step")); msg8 = "not refused"
    except Exception as e:
        msg8 = str(e)
    check("8 create: two faults in one create are refused together, the brief among them", msg8.startswith("Refused") and "needs a brief" in msg8 and msg8.count("Refused") >= 1 and msg8 != "not refused", msg8[:500])
    out = sess(lambda: screate(subject="[home] mixed languages on a create", needs=["decision"], ask=ASK, next=f"{_cfg.owner()}: {STEP_EN}", brief=BRIEF_KO + "\nSearched: items and search for the page time, found nothing that settles it", happened=H))
    check("8 create: an English step of his over a Korean brief is filed, and the reply carries the language note", out.startswith("created") and "his next lines are English" in out and "the brief is Korean" in out and "nothing was refused" in out, out[-500:])

    # ================================================================ 9. two next lines of his: one marked done is no changed step; a reworded one is
    own = _cfg.owner()
    s13 = made(create(subject="[home] two lines of his and a brief", mover="team-back", next="team-back: do it"))
    upd(s13, step=STEP_EN, brief=BRIEF_S)
    upd(s13, next=f"{own}: second thing to check on the run page")
    nx13 = rd(key(s13))["metadata"].get("next", "")
    check("9 setup: the item holds two next lines of his and a brief", nx13.count(f"{own}:") == 2 and rd(key(s13))["metadata"].get("brief") == BRIEF_S, nx13)
    r = sess(lambda: upd(s13, done=[1]))
    check("9 done=[1] on the mover's line beside two lines of his: not refused, the brief kept (no step text changed)", r.startswith("updated") and rd(key(s13))["metadata"].get("brief") == BRIEF_S, (r[-300:], nx13, rd(key(s13))["metadata"].get("next")))
    s14 = made(create(subject="[home] two lines of his reworded", mover="team-back", next="team-back: do it"))
    upd(s14, step=STEP_EN, brief=BRIEF_S)
    upd(s14, next=f"{own}: second thing to check on the run page")
    nx14 = rd(key(s14))["metadata"].get("next", "")
    keep14 = "\n".join(ln for ln in nx14.splitlines() if STEP_EN in ln)
    refused_nw("9 a line of his reworded to new text is still refused", key(s14), lambda: sess(lambda: upd(s14, next=f"{own}: a different second thing\n" + keep14)), *WANT7)
    # the two ways the gate stays off: the model guards switched off, and a script's write
    _cfg.CFG.setdefault("model", {})["guards"] = False
    r = sess(lambda: upd(s7b, step=STEP_EN + " with the guards off"))
    check("9 [model] guards = false: a new step over a kept brief is not refused", r.startswith("updated"), r[-300:])
    del _cfg.CFG["model"]["guards"]
    r = sess(lambda: upd(s7b, sender="a script on box-a", step=STEP_EN + " from a script sender"))
    check("9 a script sender: a new step over a kept brief is not refused", r.startswith("updated"), r[-300:])
    ow = lambda *lines: {"status": "open", "metadata": {"brief": "x", "next": "\n".join(f"{own}: {t}" for t in lines)}}
    check("9 stale(): lines dropped in order are no change; a changed or added line, or a swap, is",
          not BT.stale(ow("b"), ow("a", "b"), False) and not BT.stale(ow("a"), ow("a", "b"), False) and BT.stale(ow("c"), ow("a", "b"), False) and BT.stale(ow("a", "b", "c"), ow("a", "b"), False) and BT.stale(ow("b", "a"), ow("a", "b"), False))

    # ================================================================ 10. the timeline sentence: happened= on create, update and complete
    from stackshot.model import timeline as TL
    said = lambda i: [e["text"] for e in rd(key(i))["metadata"].get("timeline", [])]
    t1 = made(create(subject="[home] item with a sentence", mover="team-back", next="team-back: do it", happened="  Filed it,\n  because the run is slow  "))
    e1 = rd(key(t1))["metadata"].get("timeline", [])
    check("10 create: the sentence is stored on the item as one line, with who and when", len(e1) == 1 and e1[0]["text"] == "Filed it, because the run is slow" and e1[0]["by"] == "home-front" and e1[0]["at"] > 0, e1)
    upd(t1, happened="Measured the run at 9 minutes")
    upd(t1, happened="Measured the run at 9 minutes")
    check("10 update: a sentence is appended, and a repeat of the newest is not added twice", said(t1) == ["Filed it, because the run is slow", "Measured the run at 9 minutes"], said(t1))
    upd(t1, next="team-back: look again")
    check("10 update: a write with no sentence keeps the list", len(said(t1)) == 2, said(t1))
    g = _wt_get.stackshot_get(t1)
    check("10 get: prints the sentences in order", "\ntimeline:\n" in "\n" + g and 0 < g.find("Filed it") < g.find("Measured the run"), g[:900])
    refused_nw("10 update: over the cap is refused with the cap, nothing written", key(t1), lambda: upd(t1, happened="x" * (TL.MAX + 1)), "at most 160 characters", "got 161")
    refused("10 create: over the cap is refused", lambda: create(subject="[home] too long a sentence", mover="team-back", next="team-back: do it", happened="x" * 161), "at most 160 characters")
    upd(t1, happened="y" * TL.MAX)
    check("10 update: a sentence of exactly the cap is kept", said(t1)[-1] == "y" * 160, said(t1))

    ONLY = ("needs happened=", "at most 160 characters", "Nothing was written")
    refused("10 create: a session's decision with a brief and no sentence is refused", lambda: sess(lambda: screate(subject="[home] no sentence", needs=["decision"], ask=ASK, brief=BRIEF_S)), "a decision put to him", *ONLY)
    t2 = made(create(subject="[home] step with a kept brief", mover="team-back", next="team-back: do it", brief=BRIEF_S))
    refused_nw("10 update: a new step for him with no sentence is refused though the brief is given", key(t2), lambda: sess(lambda: upd(t2, step=STEP, brief=BRIEF_S, happened="")), "a step for him", *ONLY)
    try:
        sess(lambda: upd(t2, needs=["decision"], ask=ASK, happened="")); msg10 = "not refused"
    except Exception as e:
        msg10 = str(e)
    check("10 update: with a kept brief only the sentence is asked for", "needs happened=" in msg10 and "needs a brief" not in msg10, msg10)
    r = sess(lambda: upd(t2, step=STEP, brief=BRIEF_S, happened="Built the export, so it needs a check"))
    check("10 update: the same write with the sentence is accepted", r.startswith("updated") and said(t2) == ["Built the export, so it needs a check"], r[-300:])
    check("10 folded: a brief that uses an old part is accepted and the reply says it is folded", "folds away Now, How to check, First said" in r, r[-500:])
    r = sess(lambda: upd(t2, brief="Question: ship it?\nRecommendation: yes\nNext: it goes out tonight"))
    check("10 folded: a brief of the new parts gets no such note", r.startswith("updated") and "folds away" not in r, r[-300:])

    WANTH = "a done mark or a close takes happened="
    def two(subject):
        return made(create(subject=subject, mover="team-back", next="team-back: first thing\nteam-back: second thing\nteam-back: third thing"))
    t3 = two("[home] done marks")
    r = sess(lambda: upd(t3, done=[1]))
    check("10 hint: a done mark with no sentence is written, and the reply carries the hint once", r.startswith("updated") and r.count(WANTH) == 1, r[-500:])
    r = sess(lambda: upd(t3, done=[2], happened="Did the second thing too"))
    check("10 hint: a done mark with a sentence has no hint", r.startswith("updated") and WANTH not in r and said(t3) == ["Did the second thing too"], r[-300:])
    t4 = two("[home] a mark by a script")
    check("10 hint: a write that is not a session's gets none", WANTH not in upd(t4, done=[1]))
    t5 = two("[home] closed with no sentence")
    r = sess(lambda: _update_svc.complete_item(t5, outcome="done", reason="finished both by hand", outcome_text="- both done", sender="team-back"))
    check("10 hint: the complete tool's close with no sentence closes and hints", rd(key(t5))["status"] == "completed" and r.count(WANTH) == 1, r[-500:])
    r = _update_svc.complete_item(t3, outcome="done", reason="finished both by hand", outcome_text="- both done", sender="team-back", happened="Closed it, both things are done")
    check("10 complete: the sentence is stored on the close and there is no hint", rd(key(t3))["status"] == "completed" and said(t3)[-1] == "Closed it, both things are done" and WANTH not in r, r[-300:])
    upd(t3, status="open", next="team-back: one more thing")
    check("10 reopen: the list is kept", rd(key(t3))["status"] == "open" and said(t3) == ["Did the second thing too", "Closed it, both things are done"], said(t3))
    t6 = made(create(subject="[home] default close with a sentence", mover="team-back", next="team-back: do it"))
    r = sess(lambda: upd(t6, done=[1], status="completed", happened="Did it"))
    check("10 default close: a sentence beside the marks does not switch off the server's default outcome", rd(key(t6))["status"] == "completed" and said(t6) == ["Did it"], r[-400:])
    _cfg.CFG["model"]["brief_required"] = False
    out = sess(lambda: screate(subject="[home] rule off, no sentence", needs=["decision"], ask=ASK))
    check("10 config: brief_required=false asks for no sentence either", out.startswith("created"), out[:200])
    _cfg.CFG["model"]["brief_required"] = True

    # ================================================================ 11. the Searched: line a decision's (and a step's) brief carries
    SRCH = ("needs a Searched: line", "items", "why none of it settles", "Nothing was written")
    NOSRCH = BRIEF + "\nRisk: none"      # a full brief with no Searched part
    refused("11 create: a session's decision with a brief and a sentence but no Searched line is refused, naming the fix", lambda: sess(lambda: screate(subject="[home] no searched line", needs=["decision"], ask=ASK, brief=NOSRCH, happened=H)), "a decision put to him", *SRCH)
    for bad in ("Searched: nothing", "Searched:", "Searched: items", "Searched: I looked around"):
        refused(f"11 create: a shape-failing line ({bad!r}) is refused", lambda: sess(lambda: screate(subject="[home] bad searched line", needs=["decision"], ask=ASK, brief=NOSRCH + "\n" + bad, happened=H)), *SRCH)
    for good in ("Searched: items for the export change, found nothing that settles it", "Searched: items and pages, none found", "Searched: the board search for nightly run found two closed decisions, neither settles this"):
        out = sess(lambda: screate(subject="[home] good searched line", needs=["decision"], ask=ASK, brief=NOSRCH + "\n" + good, happened=H))
        check(f"11 create: a valid line ({good[:30]!r}) passes and is stored in the brief", out.startswith("created") and good in rd(key(made(out)))["metadata"].get("brief", ""), out[:300])
    for good in ("Searched: the board brief and stackshot-dev pages for KPI, lead time and release speed: found no earlier decision",
                 "Searched: items for \"KPI\" and \"release speed\", nothing settles it",
                 "Searched: the timelines of closed decisions on release speed, nothing settles it"):
        out = sess(lambda: screate(subject="[home] place named", needs=["decision"], ask=ASK, brief=NOSRCH + "\n" + good, happened=H))
        check(f"11 create: a line that names the place searched passes ({good[10:40]!r})", out.startswith("created"), out[:400])
    for bad, lacks in (("", "no Searched: line with text"), ("Searched:", "no Searched: line with text"), ("Searched: I looked around a lot", "names no place searched"),
                       ("Searched: items", "has 1 word"), ("Searched: nothing", "names no place searched")):
        try:
            sess(lambda: screate(subject="[home] lacking line", needs=["decision"], ask=ASK, brief=NOSRCH + "\n" + bad, happened=H)); m = "not refused"
        except Exception as e:
            m = str(e)
        check(f"11 refusal: says what {bad!r} lacks and shows a shape that passes", lacks in m and "Searched: items and" in m and "does not settle this because" in m, m)
        shown = re.findall(r"Searched: items and [^;]+", m)
        check(f"11 refusal: each shape shown for {bad!r} passes the check itself", len(shown) >= 1 and all(BT.searched_ok(x) for x in shown), str(shown))
    check("11 parts: Searched is a part of its own", BT.parts("Question: q\nSearched: items, none")[1] == ("searched", "items, none") and not BT.searched_ok("Searched: none found") and BT.searched_ok("Searched: items, none found") and not BT.searched_ok("Searched: nothing"), BT.parts("Searched: x"))
    # a Searched: line in Korean is judged on the same terms (the escapes: this file holds no Hangul)
    KO_GOOD = ("\ud56d\ubaa9\uc5d0\uc11c \ub0b4\ubcf4\ub0b4\uae30 \ubcc0\uacbd\uc744 \ucc3e\uc558\uace0 \uc815\ud560 \uacb0\uc815\uc740 \uc5c6\uc5c8\uc74c",      # names items, says what was found
               "\ub0b4\ubcf4\ub0b4\uae30 \ubcc0\uacbd\uc744 \uac80\uc0c9\ud588\uace0 \ub2eb\ud78c \uacb0\uc815 \ud558\ub098",      # names a search, says what was found
               "items\uc5d0\uc11c export \ubcc0\uacbd\uc744 search\ud588\uace0 \ub2eb\ud78c \uacb0\uc815 \ud558\ub098",      # English words with particles attached
               )
    KO_BAD = ("\uc5c6\uc74c", "\uac80\uc0c9", "\uac80\uc0c9 \uc548 \ud568", "items\ub97c", "\ub300\ucda9 \uc774\uac83\uc800\uac83 \ub458\ub7ec \ubd24\uc74c",      # no content, or vague
              "\uc544\uc9c1 \ubabb \ucc3e\uc544\ubd04", "\uc798\ubabb \ucc3e\uc74c", "myitems\uc5d0\uc11c \ud558\ub098\ub97c \ubcf4\uc558\uc74c \uadf8\ub9ac\uace0")
    KO_BAD += ("\uc544\uc9c1 \ubabb \ucc3e\uc544\ubd10\uc11c \ubaa8\ub984", "\uc2dc\uac04\uc774 \uc5c6\uc5b4 \ubabb \ucc3e\uc544\ubd10\uc694", "\uc544\uc9c1 \ubabb \ucc3e\uc544 \ubd10\uc11c \ubaa8\ub984",      # has not looked yet
               "\uc544\uc9c1 \ubabb \ucc3e\uc544\ubd05\ub2c8\ub2e4", "\uc544\uc9c1 \uacb0\uacfc \uc5c6\uc74c", "\uc544\uc9c1 \uc548 \ubd10\uc11c \uacb0\uacfc \uc5c6\uc74c", "\uac80\uc0c9 \uacb0\uacfc 10\uac74",
               "\uc544\uc9c1 \ucc3e\uc744 \uc218 \uc5c6\uc744 \uac83 \uac19\uc74c", "\uc798\ubabb \ucc3e\uc740 \ub0b4\uc6a9", "\uacb0\uacfc \uc5c6\uc74c\uc774 \uc544\ub2c8\ub77c \uc544\uc9c1 \uc548 \ubd04")
    KO_NONE = ("\uac80\uc0c9 \uacb0\uacfc \uc5c6\uc74c", "\ucc3e\uc740 \uac83 \uc5c6\uc74c", "\ubabb \ucc3e\uc74c", "\ucc3e\uc9c0 \ubabb\ud568", "\ubc1c\uacac\ub418\uc9c0 \uc54a\uc74c",      # ways to say nothing was found
               "\uac80\uc0c9 \uacb0\uacfc\ub3c4 \uc5c6\uc74c", "\ucc3e\uc740 \uac74 \uc5c6\uc74c", "\ucc3e\uc740 \uac83\uc740 \ud558\ub098\ub3c4 \uc5c6\uc74c", "\ucc3e\uc9c0\ub294 \ubabb\ud568",
               "\ucc3e\uc9c0\ub3c4 \ubabb\ud568", "\ubc1c\uacac \ubabb \ud568", "\uac80\uc0c9 \uacb0\uacfc 0\uac74", "\ucc3e\uc740 \ub0b4\uc6a9 \uc5c6\uc74c",
               "\ucc3e\uc744 \uc218 \uc5c6\uc5c8\uc74c", "\ubabb \ucc3e\uc558\uc74c", "none found\uc600\uc74c")
    for i, v in enumerate(KO_NONE + ("\uacb0\uacfc \uc5c6\uc74c", "\uac80\uc0c9 \uacb0\uacfc\uac00 \uc5c6\uc2b5\ub2c8\ub2e4.", "\uc544\ubb34\uac83\ub3c4 \ubabb \ucc3e\uc74c")):
        lack = BT.searched_lacks("Searched: " + v)
        check(f"11 korean: bare nothing-found line {i} is refused as a bare \"none found\" is", "not what was searched" in lack, (v, lack))
    for i, v in enumerate(KO_NONE): check(f"11 korean: nothing-found line {i} with what was searched passes", BT.searched_ok("Searched: \ud56d\ubaa9\uc5d0\uc11c " + v), v)
    for i, v in enumerate(KO_GOOD): check(f"11 korean: valid line {i} passes", BT.searched_ok("Searched: " + v), v)
    for i, v in enumerate(KO_BAD): check(f"11 korean: empty or vague line {i} is refused", not BT.searched_ok("Searched: " + v), v)
    out = sess(lambda: screate(subject="[home] korean searched line", needs=["decision"], ask=ASK, brief=NOSRCH + "\nSearched: " + KO_GOOD[1], happened=H))
    check("11 korean: a create with a Korean line passes", out.startswith("created"), out[:300])
    try:
        sess(lambda: screate(subject="[home] nothing at all", needs=["decision"], ask=ASK)); msg11 = "not refused"
    except Exception as e:
        msg11 = str(e)
    check("11 combined: a decision with no brief and no sentence is refused once, naming the brief, happened and Searched", msg11.count("Refused") == 1 and "needs a brief" in msg11 and "happened=<" in msg11 and "Searched:" in msg11 and "Nothing was written" in msg11, msg11)
    try:
        sess(lambda: screate(subject="[home] brief only", needs=["decision"], ask=ASK, brief=NOSRCH)); msg11b = "not refused"
    except Exception as e:
        msg11b = str(e)
    check("11 combined: a brief with no Searched line and no sentence is refused once for both", msg11b.count("Refused") == 1 and "needs happened=" in msg11b and "Searched:" in msg11b, msg11b)
    # an update: a session's write that changes a decision's ask needs the line; one that leaves the ask alone does not
    s11 = made(sess(lambda: screate(subject="[home] decision to update", needs=["decision"], ask=ASK, brief=BRIEF_S, happened=H)))
    r = sess(lambda: upd(s11, next="team-back: look again"))
    check("11 update: a write that leaves the ask alone is not judged", r.startswith("updated"), r[-300:])
    refused_nw("11 update: a changed ask over a brief with no Searched line is refused", key(s11), lambda: sess(lambda: upd(s11, ask=ASK2, brief=NOSRCH, happened=H)), *SRCH)
    r = sess(lambda: upd(s11, ask=ASK2, brief=BRIEF_S, happened=H))
    check("11 update: the changed ask with the line is accepted", r.startswith("updated"), r[-300:])
    o11 = made(create(subject="[home] decision from before the rule", needs=["decision"], ask=ASK, brief=NOSRCH))
    r = sess(lambda: upd(o11, next="team-back: look again"))
    check("11 update: an open decision with no Searched line is not refused on an unrelated write", r.startswith("updated"), r[-300:])
    refused_nw("11 update: a decision whose ask changes over a brief with no Searched line is refused", key(plain), lambda: sess(lambda: upd(plain, needs=["decision"], ask=ASK2, brief=NOSRCH, happened=H)), *SRCH)
    # a script's decision (client.py post question and the other scripts) is never judged: no session write
    out = create(subject="[home] script decision with no searched line", needs=["decision"], ask=ASK, brief=NOSRCH)
    check("11 script: a decision from a script with no Searched line is created", out.startswith("created"), out[:200])
    sp = made(create(subject="[home] a step with no decision", mover="team-back", next="team-back: do it"))
    refused_nw("11 step: a step for him needs the line too", key(sp), lambda: sess(lambda: upd(sp, step=STEP, brief=NOSRCH, happened=H)), "a step for him", *SRCH)
    # a decision whose question a closed decision already settled names that decision in its Searched line (the server reads the closed ones itself)
    ASK_Q = "Decide: whether held parcels are ordered oldest first when two parcels arrive together · Recommend: yes · Stakes: none · By: no date"
    ASK_Q2 = "Decide: whether two held parcels that arrive together are ordered newest first · Recommend: yes · Stakes: none · By: no date"
    old11 = made(create(subject="[home] held parcel order", needs=["decision"], ask=ASK_Q, brief=NOSRCH.replace("Question: whether to ship the export change", "Question: whether held parcels are ordered oldest first when two parcels arrive together")))
    r = upd(old11, status="completed", outcome="done", reason="he decided oldest first", outcome_text="- oldest first")
    check("11 cite: the earlier decision is closed", rd(key(old11))["status"] == "completed", r[-300:])
    CITE = ("closed decision", _gh_shown(old11), "Searched:", "Nothing was written")
    SHAPE_OK = "Searched: items for held parcel order, found nothing that settles it"      # a line of the right shape that names no item
    refused("11 cite: a decision on a settled question whose Searched line names no such item is refused, naming the item", lambda: sess(lambda: screate(subject="[home] parcels again", needs=["decision"], ask=ASK_Q2, brief=NOSRCH + "\n" + SHAPE_OK, happened=H)), *CITE)
    refused("11 cite: 'none found' does not pass either", lambda: sess(lambda: screate(subject="[home] parcels again", needs=["decision"], ask=ASK_Q2, brief=NOSRCH + "\nSearched: items, none found", happened=H)), *CITE)
    refused("11 cite: another item's number is no citation", lambda: sess(lambda: screate(subject="[home] parcels again", needs=["decision"], ask=ASK_Q2, brief=NOSRCH + "\nSearched: items for parcels, found " + _gh_shown(old11) + "9 only", happened=H)), *CITE)
    for how in (f"Searched: items for held parcel order, found {_gh_shown(old11)}, which does not settle this", f"Searched: items for parcels, found #{key(old11)[1:]} that does not settle it"):
        out = sess(lambda: screate(subject="[home] parcels cited", needs=["decision"], ask=ASK_Q2, brief=NOSRCH + "\n" + how, happened=H))
        check(f"11 cite: naming the item passes ({how[-30:]!r})", out.startswith("created"), out[:300])
    out = sess(lambda: screate(subject="[home] unrelated question", needs=["decision"], ask=ASK, brief=NOSRCH + "\n" + SHAPE_OK, happened=H))
    check("11 cite: a question that matches no closed decision needs no citation", out.startswith("created"), out[:300])
    s11b = made(sess(lambda: screate(subject="[home] parcels update", needs=["decision"], ask=ASK, brief=NOSRCH + "\n" + SHAPE_OK, happened=H)))
    refused_nw("11 cite: an update that changes the ask to a settled question is refused", key(s11b), lambda: sess(lambda: upd(s11b, ask=ASK_Q2, brief=NOSRCH + "\n" + SHAPE_OK, happened=H)), *CITE)
    held_as = _scope.CALLER.set("member@example.test")      # a member's own decision cites as any decision does
    try:
        refused_nw("11 cite: a member connector's decision on a settled question is refused too", key(s11b), lambda: sess(lambda: upd(s11b, ask=ASK_Q2, brief=NOSRCH + "\n" + SHAPE_OK, happened=H)), *CITE)
    finally:
        _scope.CALLER.reset(held_as)
    out = create(subject="[home] script parcels", needs=["decision"], ask=ASK_Q2, brief=NOSRCH)
    check("11 cite: a script's decision is not judged", out.startswith("created"), out[:200])
    check("11 cite: cited() reads the number in each form", BT.cited("Searched: see a7 and more", "a7") and BT.cited("Searched: item-7 done", "a7") and not BT.cited("Searched: a77 only", "a7") and not BT.cited("Risk: a7", "a7"))

    _cfg.CFG["model"]["brief_required"] = False
    out = sess(lambda: screate(subject="[home] rule off, no searched line", needs=["decision"], ask=ASK))
    check("11 config: brief_required=false skips the Searched check too", out.startswith("created"), out[:200])
    _cfg.CFG["model"]["brief_required"] = True

    return ran, fails

PARTS = {"brief": (part_brief, "brief"), "item_brief": (part_item_brief, "item brief")}


def _run_part(name):
    fn, label = PARTS[name]; code = 1
    try:
        ran, fails = fn()
        print(("ok" if not fails else "FAILED") + f": {label} scenario, {len(ran)} checks" + (f", {len(fails)} failed" if fails else "")); sys.stdout.flush()
        code = 1 if fails else 0
    finally:      # the folder goes whatever happened (a failing check, an exception); _scratch removes it at exit as well
        for d in _made: shutil.rmtree(d, ignore_errors=True)
    os._exit(code)      # as the suites always ended: nothing a thread of the part left behind holds the process


def _run_all():
    total = 0; failed = []
    for name in PARTS:
        r = subprocess.run([sys.executable, os.path.abspath(__file__), "--part", name], capture_output=True, text=True, timeout=1500)
        sys.stdout.write(r.stdout); sys.stdout.flush(); sys.stderr.write(r.stderr); sys.stderr.flush()
        m = re.search(r"^(ok|FAILED): .*? scenario, (\d+) checks", r.stdout, re.M)
        if m: total += int(m.group(2))
        if r.returncode != 0 or not m or m.group(1) != "ok":
            failed.append(name); print(f"FAIL part {name}: exit {r.returncode}, summary {m.group(0) if m else 'missing'}" + (f"\n{r.stderr[-600:]}" if not m else ""))
    print(("ok" if not failed else "FAILED") + f": brief scenario, {total} checks in {len(PARTS)} parts" + (f", failed: {', '.join(failed)}" if failed else ""))
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    if sys.argv[1:2] == ["--part"]: _run_part(sys.argv[2])
    else: _run_all()
