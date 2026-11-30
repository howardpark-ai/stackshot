"""Scenario test for the item brief, GET /items/<key>/brief, and the panel the home page opens it in (docs/board-ui.md). Fixture data, the HTTP routes through Starlette's test client,
no live store, no network. What the page's script does in a browser (opening, closing, Back, drafts, sending, failures, the installed app, the live refresh) is tests/brief_check.py.

Covers: the brief is behind the same sign-in as the item's page and answers an unknown or malformed address with a 404; an old form of an id goes to the one address, the query kept; a GET
writes nothing; its answer boxes are the item page's own (same forms, fields and buttons, for each viewer and item) and post to the one answer route with every gate as it was; the notice
after a send, the codes that keep the box and the codes that mean something was written; what the brief shows (the item's link, the question, the recommendation, the choices or the step, the draft, the box) and
leaves out, nothing twice and no section headings; what bears on it (stakes, date, the first lines of the background) and the sentences that explain a control sit behind a "?" with a role="tooltip" the button names;
no visible word names the view; nothing drawn from an item reaches the page unescaped; the home page carries one empty panel and its
script, its rows' links stay the item pages' own, and the item's page is as it was; the words follow the viewer's language; the scripts parse.

    tests/run-suite brief        → exit 0 / 1"""
import hashlib, html.parser, json, logging, os, pathlib, re, shutil, subprocess, sys, time

SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _scratch, _instance
sys.path.insert(0, STACK)
tmp = _scratch.mkdtemp(prefix="brieftest-"); T = pathlib.Path(tmp)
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
                     (r'(?m)^ui_open = true', 'ui_open = false')):
        toml, n = re.subn(pat, rep, toml); assert n == 1, pat
    toml = _instance.drop_members(toml) + f'\n[[members]]\nname = "Oliver"\nemails = ["{EMAIL}"]\n\n[[members]]\nname = "Pat"\nemails = ["{EMAIL2}"]\n'
    (T / "stackshot.toml").write_text(toml, encoding="utf-8")


write_toml()
(T / "RULES.md").write_text("# rules\n\n" + "- a rule the connector serves, long enough to count as a rulebook.\n" * 20, encoding="utf-8")
os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off", STACKSHOT_FLEET_DIR=f"{tmp}/fleet"); os.environ.pop("STACKSHOT_URL", None)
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
ask_(1, draft="draftword to send as it is", draft_label="Reply", answers=PAST)
item("a", 2, needs=["decision"], ask=ASK)                                   # no stored options: Yes and No
item("a", 3, description=f"{SUBJECT} a3")                                   # on an agent; its description only repeats the subject
item("a", 4, status="completed", outcome="done", reason="it worked", outcome_text="outcomeword shipped")
ask_(5, until="2099-01-01")                                                  # on hold
item("a", 6, needs=["decision"], ask="Decide: whether to plainword · Recommend: nothing recoword · Stakes: none · By: 2099-03-04",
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
BRIEFTXT = ("Question: whether to ship briefq\nRecommendation: yes, briefreco <b>x</b>\nNow: today the nightly run takes 9 minutes;\nAfter: it ends in 40 seconds.\n"
            "Risk: briefrisk\nHow to check: open the page briefcheck\nFirst said: in his message briefsaid")
ask_(24, brief=BRIEFTXT); ask_(25, brief=BRIEFTXT)         # a24 has a brief and a canvas, a25 a brief and none
ask_(26, brief="Question: q26\nNow and after: oldcombinedword")         # a brief written with the old combined part
(T / "store/next-id").write_text("27"); (T / "store/anchors.json").write_text("{}")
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
put_canvas(9, "a22", current=False)                           # versions only, no current page
put_canvas(10, "nonsense")                                    # an item that is no id
(CANVAS / "11").mkdir(); (CANVAS / "11/canvas.json").write_text("{not json")      # a record that cannot be read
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
from stackshot.service import answer as answer_svc, telling
from stackshot.web import publish as _web_publish, page_debts as _web_page_debts, answers as _web_answers
from stackshot.web.auth import signin as _signin
from stackshot.web.ui import brief as ui_brief, answer_frame as ui_frame, explain as _explain, render as ui_render
from stackshot.core import config as _cfg, members as _members
from stackshot.model import ids as _ids
from starlette.testclient import TestClient
_web_publish._publish = _wt_anchors._publish = _wt_route._publish = lambda: None
_web_page_debts._owing_note = lambda debtor: ""
telling.tell_woken = lambda *a, **k: None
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


with TestClient(server.mcp.http_app(), base_url=BOARD) as c:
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

    real_mode = _signin._auth_mode
    _signin._auth_mode = lambda: "oauth"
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
          shapes == {"a1": [["data-cards"]], "a3": [["data-comment-only"]], "a4": [], "a9": [["data-step"]]}, shapes)

    # ---- 4. what is shown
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
    q = re.search(r'<div class="iask"><p class="bq"><span>whether to ship zebraword</span></p>', art)
    reco = art.find('<p class="breco"><b>Recommend</b> yes recoword</p>')
    check("the question is one line, with no ? beside it, the recommendation and its reason under it, over the choices",
          q and 0 <= q.start() < reco < art.find('name="choice"') and 'class="badge rec"' in art, art[:2500])
    words = " ".join(text.split())
    check("nothing is shown twice", all(words.count(w) == 1 for w in ("zebraword", "recoword", "titleword", "draftword", "Ship it now as it is")), words)
    gone = [w for w in ("Decide", "no date", "pointone", "Background", "Your answer", "Picked", "Past answers", "pick4word", "words4", "commentword", "Pat", "nextword", "Detail view", "since") if w in words]
    check("the background, past answers and section headings are not drawn", not gone and not [t for t, _ in d.tags if t in ("h2", "h3", "section", "details", "dl")] and art.count("<details") == 0, (gone, words))
    facts = re.sub(r"<[^>]+>", "", re.search(r'<p class="bfacts">(.*?)</p>', art).group(1))
    check("the stakes are one plain line under the recommendation, and no ? holds the background or an ellipsis", facts == "Stakes: stakesword either way" and art.find('class="breco"') < art.find('class="bfacts"') < art.find('name="choice"')
          and "pointone" not in art and "brief-more" not in art and not [v for v in d.tips.values() if "pointone" in v or "…" in v], (facts, d.tips))
    pj = re.search(r'<header class="bhead"><div class="ir-proj">(.*?)</div><h1 class="ir-top">', art)
    check("the head has the home row's project line above the title and the age at the right of it", pj and "Alpha" in pj.group(1) and re.search(r'</span><span class="tip ir-age" data-ts="\d+"[^>]*>[^<]+</span></h1></header>', art), art[:900])
    check("past answers are nowhere in it, the ? included", not [w for w in ("pick2word", "words4", "commentword") if w in art], art[-1500:])
    check("the draft to paste is there", "draftword to send as it is" in text)
    check("a title is never cut: no head carries the one-line class", all('class="bhead"' in x and "bwhole" not in x for x in (art, article(brief("a9")[0].text), article(brief("a3")[0].text), article(brief("a4")[0].text))))
    r6, d6 = brief("a6")
    a6 = article(r6.text)
    check("with no card recommended the recommendation is still under the question, and the date it is wanted by is a plain line",
          "nothing recoword" in a6.split('<p class="breco">', 1)[1].split("</p>", 1)[0] and "badge rec" not in a6 and "By: 2099-03-04" in d6.shown() and not [v for v in d6.tips.values() if "2099-03-04" in v], (d6.shown(), d6.tips))
    d7 = brief("a7")[1]; d16 = brief("a16")[1]
    check("a long background and a short one are in no ?: nothing is cut and nothing ends in an ellipsis", not [v for d_ in (d7, d16) for v in d_.tips.values() if "…" in v or "pointfive" in v or "no more" in v] and "pointsix" not in d7.shown() and "no more" not in d16.shown(), (d7.tips, d16.tips))
    r17, d17 = brief("a17"); a17 = article(r17.text)
    check("a question's mockup link sits beside it, ahead of the ?",
          re.search(r'<p class="bq"><span>whether to ship zebraword <a class="mockup" href="' + re.escape(ART) + '"', a17) and "recoword" in d17.shown() and d17.shown().count("Mockup") == 1, (d17.shown(), a17[:300]))
    asked = lambda k: re.sub(r"<[^>]+>", "", re.search(r'<p class="bq"><span>(.*?)</span>', brief(k)[0].text).group(1))
    check("a question in no set form loses its label, and its options where they are drawn as choices", asked("a18") == "has relayword arrived?" and "tailword" not in article(brief("a18")[0].text).split('<form', 1)[0]
          and 'name="choice"' in article(brief("a18")[0].text), (asked("a18"), article(brief("a18")[0].text)[:1500]))
    check("with no options stored its line keeps all it says", asked("a19") == "has relayword arrived? · Options: tailword or drop", asked("a19"))
    r3, d3 = brief("a3"); a3 = article(r3.text)
    check("an item that asks nothing shows its state line; one with only its subject to add has no ? but the panel's own", re.search(r'<div class="bbody"><p class="bstate">.+?</p><form', a3) and set(d3.tips) == {"xp-brief-help-a3"} and 'class="iask"' not in a3, a3)
    r4, d4 = brief("a4"); a4 = article(r4.text)
    check("a closed item shows its state, no outcome and no answer box", 'class="bstate"' in a4 and "outcomeword" not in a4 and not d4.forms and "zebraword" not in a4 and "pointone" not in a4 and set(d4.tips) == {"xp-brief-help-a4"}, a4)
    r5w, d5w = brief("a5"); a5 = article(r5w.text)
    check("an item on hold that asks shows its question and choices, and no waiting block", 'class="bq"' in a5 and 'class="iwait"' not in a5 and 'name="choice"' in a5, a5[:3000])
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
          not db.forms and bare.count('class="iopts"') == 1 and listed.count("Ship it now as it is") == 1 and "Owner" not in listed and "recoword" in listed and bare.find('class="breco"') < bare.find('class="iopts"'), (listed, bare[:2500]))

    # ---- 4b. the item's canvas
    r, d20 = brief("a20"); a20 = article(r.text)
    frames = [a for t, a in d20.tags if t == "iframe"]
    check("an item with a canvas shows it in a frame of the canvas's own raw address, the newest canvas of the item first and unfolded",
          len(frames) == 2 and frames[0].get("src") == f"/canvas/7/raw?v={SHA7[:12]}&fit=1" and frames[0].get("sandbox") == "allow-scripts" and frames[0].get("title") == "Canvas", frames)
    check("the older canvas of the item is folded under it and loads only when opened",
          frames[1].get("src") == f"/canvas/3/raw?v={SHA3[:12]}&fit=1" and frames[1].get("loading") == "lazy" and frames[1].get("sandbox") == "allow-scripts"
          and re.search(r'<details class="bcanvas-older"><summary>1 older canvas</summary><section class="bcanvas"><iframe[^>]*/canvas/3/raw', a20) and a20.find("/canvas/7/raw") < a20.find('<details class="bcanvas-older">'), a20[a20.find("<iframe"):][:900])
    check("the frame is sandboxed with scripts only, and the canvas is not read into the brief", "allow-same-origin" not in a20 and "newcanvasword" not in a20 and "oldcanvasword" not in a20)
    check("the canvas sits after the question and the recommendation and before the choices",
          a20.find('class="bq"') < a20.find('class="breco"') < a20.find("<iframe") < a20.find('class="acards"'), [a20.find(x) for x in ('class="bq"', 'class="breco"', "<iframe", 'class="acards"')])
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
    put_canvas(14, "a4", PAGE("closedcanvasword"))
    ip4, b4 = page_of("a4"), article(brief("a4")[0].text)
    check("a completed item keeps its canvas on its page and in its brief", "/canvas/14/raw" in ip4 and "/canvas/14/raw" in b4 and "closedcanvasword" not in ip4, ip4[:200])
    check("an item with no canvas has no canvas frame on its page", "/canvas/" not in page_of("a15"))
    put_canvas(15, "a12", PAGE("answeredcanvasword"))
    check("an open decision shows its canvas on its page and in its brief before it is answered", "/canvas/15/raw" in page_of("a12") and "/canvas/15/raw" in article(brief("a12")[0].text))

    # ---- 4c. the item's own brief (the field, not the `brief` tool): its parts, with the canvas on top
    put_canvas(13, "a24", PAGE("briefcanvasword"))
    r, d24 = brief("a24"); a24 = article(r.text)
    check("an item with a brief draws it under the canvas and before the choices",
          a24.find("<iframe") < a24.find('class="bbrief"') < a24.find('class="acards"') and a24.count('class="bbrief"') == 1, [a24.find(x) for x in ("<iframe", 'class="bbrief"', 'class="acards"')])
    parts_ = re.findall(r'<b class="bpl">([^<]*)</b>', a24)
    check("all seven parts are drawn, each under its label, in the order of the brief", parts_ == ["Question", "Recommendation", "Now", "After", "Risk", "How to check", "First said"], parts_)
    check("the brief's words are all on the page, as text, its lines kept", all(w in d24.shown() for w in ("briefq", "briefreco", "9 minutes;", "40 seconds.", "briefrisk", "briefcheck", "briefsaid")) and "<b>x</b>" not in a24 and "&lt;b&gt;x&lt;/b&gt;" in a24, d24.shown()[:500])
    check("the home row's line is not repeated: no question line and no recommendation line, and the item's own ask words are not drawn", 'class="bq"' not in a24 and 'class="breco"' not in a24 and "zebraword" not in d24.shown() and "recoword" not in d24.shown(), d24.shown()[:400])
    check("the item's link, the choices and the answer box are still there", 'class="ir-link"' in a24 and "Ship it now as it is" in a24 and 'class="acards"' in a24, a24[:300])
    a25 = article(brief("a25")[0].text)
    check("an item with a brief and no canvas draws the brief and no frame", 'class="bbrief"' in a25 and "<iframe" not in a25)
    check("an item with no brief draws as before: the question line, the recommendation and no brief block", 'class="bq"' in a20 and 'class="breco"' in a20 and "bbrief" not in a20)
    before = fp_of(a25)
    raw25 = (T / "store/a/25.json").read_text(); j = json.loads(raw25); j["metadata"]["brief"] += "\nRisk: anotherrisk"; (T / "store/a/25.json").write_text(json.dumps(j))
    a25b = article(brief("a25")[0].text)
    (T / "store/a/25.json").write_text(raw25)      # the fixture as it was, for the check that a GET writes nothing
    check("a changed brief changes the block's fingerprint and shows its new words", fp_of(a25b) != before and "anotherrisk" in a25b, a25b[:300])
    from stackshot.web.i18n_catalog import CATALOG as _CAT
    check("the labels of the seven parts are in the catalog, English, and the combined one is gone", all(_CAT.get(f"brief.part.{k}") for k in ("question", "recommendation", "now", "after", "risk", "check", "said")) and "brief.part.now_after" not in _CAT)
    check("the panel's \"?\" is at its top right corner, before the head, and says only what the panel is: its words are the catalog's, with no item field", a24.find('class="bhelp"') < a24.find('class="bhead') and a24.count('class="bhelp"') == 1 and d24.tips["xp-brief-help-a24"] == _CAT["brief.help"] and "canvas shows above" in _CAT["brief.help"]
          and not [w for w in ("briefq", "briefrisk", "titleword") if w in _CAT["brief.help"]], d24.tips)
    check("the old combined label of a stored brief still draws, as the Now part with its text", "Now" in re.findall(r'<b class="bpl">([^<]*)</b>', article(brief("a26")[0].text)) and "oldcombinedword" in article(brief("a26")[0].text))

    # ---- 5. the answer box in the brief
    foot = art.split('<div class="bfoot">', 1)
    check("under the cards: the note and Send, in one foot inside the form", len(foot) == 2 and '<div class="bfoot"><label class="anote"' in art
          and 'value="answer"' in foot[1].split("</form>", 1)[0] and 'name="choice"' not in foot[1] and "</div></form>" in foot[1], art[art.find("bfoot") - 200:][:1500])
    headed = [k for k in ("a1", "a2", "a3", "a9", "5") if re.search(r'<form class="ianswer"[^>]*><b>', article(brief(k)[0].text)) or "<b>Your step</b>" in brief(k)[0].text]
    check("no answer box or step has a heading", not headed, headed)
    fields = lambda doc: [a for t, a in doc.tags if t == "textarea"]
    check("the note box says it is optional", fields(d)[0].get("placeholder") == "Note (optional)", fields(d))
    check("the comment box and the step's box say what they take", fields(d3)[0].get("placeholder") == "Write a comment; the agent on it is told" and fields(brief("a9")[1])[0].get("placeholder"), fields(d3))
    check("a comment box has no foot of cards", 'class="bfoot"' not in r3.text.split('<article', 1)[1])

    def tooltip_ok(doc, tid, words, about):
        buttons = [a for t, a in doc.tags if t == "button" and a.get("aria-describedby") == tid]
        popup = [a for _, a in doc.tags if a.get("id") == tid]
        return (len(buttons) == 1 and "xp-b" in buttons[0].get("class", "").split() and buttons[0].get("type") == "button" and buttons[0].get("aria-label") == about and "name" not in buttons[0]
                and len(popup) == 1 and popup[0].get("role") == "tooltip" and "hidden" in popup[0]
                and doc.tips.get(tid, "").startswith(words) and words not in doc.shown() and not [a for _, a in doc.tags if words in (a.get("title") or "")])
    check("how to send a pick is behind a ? button, not inline", tooltip_ok(d, "xp-brief-pick-a1", "Pick an option or write a note", "Help: Send"), (d.tips, d.shown()[-600:]))
    check("the panel has its own ? and the pick's, and no ? for the item's matter", tooltip_ok(d, "xp-brief-help-a1", _CAT["brief.help"][:30], "Help: About this panel") and set(d.tips) == {"xp-brief-help-a1", "xp-brief-pick-a1"}, d.tips)
    r9, d9 = brief("a9"); a9 = article(r9.text)
    check("what Send note needs is behind a ? button, with no hover title left", tooltip_ok(d9, "xp-brief-note-a9", "Write a note to send it", "Help: Send note") and "data-hint" not in a9 and "data-needs-text" in a9, (d9.tips, a9[-1500:]))
    check("a step is shown in its block, ahead of the box, with no ? of its own for the item's matter", re.search(r'<div class="iask istep"><div class="istepbody">.*?</div></div><form class="ianswer" data-step', a9, re.S)
          and "nextword step" in d9.shown() and set(d9.tips) == {"xp-brief-help-a9", "xp-brief-note-a9"}, a9)
    css = r.text.split("<style>", 1)[1].split("</style>", 1)[0]
    check("the inline hint is not drawn in a brief", ".bitem .ahint{display:none}" in css)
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
    check("its bar: previous, next, full screen, close", [x[1] for x in acts] == ["prev", "next", "full", "close"] and all(lbl for t, _, lbl in acts if t == "button"), acts)
    scripts = [s for s in hd.scripts if "window.ssBrief={" in s]
    check("its script is there once", len(scripts) == 1, len(scripts))
    check("the live refresh leaves a page with a draft in the panel alone and tells the panel of a newer board", any("ssBrief.draft()){newer=true;return}" in s and "stackshot:newer" in s and "dispatchEvent(new CustomEvent('stackshot:newer'" in s for s in hd.scripts))
    at = {mark: next((n for n, s in enumerate(hd.scripts) if mark in s), -1) for mark in ("window.ssBrief={", "SK='ss-home-scroll'", "ssBrief.takes(a)")}
    check("the installed app's link rule leaves a title the panel takes, and the panel's script reads the address before the home script clears it",
          0 <= at["ssBrief.takes(a)"] < at["window.ssBrief={"] < at["SK='ss-home-scroll'"] and "takes:function(a)" in scripts[0], at)
    check("the panel opens from a row's title link alone: no click elsewhere on the row, no button, a modifier click left to the link", "e.target.closest('a.ir-link')" in scripts[0] and "e.ctrlKey||e.metaKey||e.shiftKey||e.altKey" in scripts[0] and "bopen" not in scripts[0] and "pills" not in scripts[0])
    check("the box and send-key scripts take a form put in by the script", sum(s.count("addEventListener('stackshot:inserted'") for s in hd.scripts) == 2, [s.count("stackshot:inserted") for s in hd.scripts])
    links = [a.get("href") for t, a in hd.tags if t == "a" and "ir-link" in (a.get("class") or "").split()]
    check("every row's link is still the item's own page", links and all(re.fullmatch(r"/items/" + _ids._ITEM_KEY, h) for h in links), links)
    ipage = get("/items/a1", headers=NAV).text
    check("the item's page is as it was: no brief, no panel, no ? button, its own script", 'class="bitem"' not in ipage and 'id="brief"' not in ipage and "brief-pick-" not in ipage and "window.ssBrief={" not in ipage
          and "<form class=\"ianswer\" data-cards" in ipage and '<div class="bfoot">' not in ipage, [w for w in ('class="bitem"', 'id="brief"', "brief-pick-") if w in ipage])
    full = get("/items/a1/brief", headers=NAV).text
    fd = Doc(full)
    hrefs = [a.get("href") for t, a in fd.tags if t == "a"]
    check("the full page: the board's header (the way home), then the view alone, with one link to the item's page and no panel", '<div id="brief-page"><article class="bitem"' in full and full.count('<article class="bitem"') == 1
          and "/" in hrefs and hrefs.count("/items/a1") == 1 and 'class="bpbar"' not in full and 'id="brief"' not in full and 'id="brief-main"' not in full, hrefs[:20])
    from stackshot.web.i18n_catalog import CATALOG
    named = [k for k, v in CATALOG.items() if "brief" in v.lower() and ("brief" in k) and k != "brief.help"]      # the panel's own "?" is the one place that says who writes the brief
    seen = lambda doc, tags: [doc.shown()] + list(doc.tips.values()) + [a.get(n, "") for _, a in tags for n in ("aria-label", "title", "placeholder", "alt")]
    panel = Doc(home.split('<div id="brief-scrim"', 1)[1].split('<div id="brief-toast"', 1)[0])
    said = [x for x in seen(fd, fd.tags) + seen(panel, panel.tags) + seen(d, d.tags) if "brief" in x.lower() and x != CATALOG["brief.help"]]
    check("the view names itself nowhere a person reads: not in its words, labels or tab title", not named and not said and "<title>a1 · titleword of item a1</title>" in full, (named, said[:5]))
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
    (T / "locale/ko.json").write_text(json.dumps({"item.ask.recommend": "XX-reco", "item.ask.stakes": "XX-stakes", "brief.help_name": "XX-panel", "brief.close": "XX-close", "explain.about": "XX-about {what}"}), encoding="utf-8")
    _cfg.CFG.setdefault("ui", {})["locale_dir"] = str(T / "locale")
    uiprefs.set_lang(EMAIL, "ko")
    r, d = brief("a1", cookie=ME)
    check("the brief is drawn in the viewer's language, the ? included", "XX-reco" in d.shown() and "XX-stakes: " in d.shown() and 'aria-label="XX-about XX-panel"' in r.text
          and 'aria-label="XX-about Send"' in r.text, (d.shown()[:600], d.tips))
    check("another viewer's stays English", "XX-" not in article(brief("a1", cookie=SECOND)[0].text))
    home2 = get("/", cookie=ME, headers=NAV).text
    check("the home panel's bar words follow it too, and the rows carry no button", 'aria-label="XX-close"' in home2 and "item contents" not in home2, [x for x in re.findall(r'aria-label="[^"]*"', home2.split('<aside id="brief"', 1)[-1][:900])])
    _signin._auth_mode = real_mode

print(("ok" if not fails else "FAILED") + f": brief scenario, {len(ran)} checks" + (f", {len(fails)} failed" if fails else "")); sys.stdout.flush(); os._exit(1 if fails else 0)
