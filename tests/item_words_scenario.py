"""Scenario test for item text in Korean on the item page, the side panel and the lists (ui/item_words.py): a scratch store, the server in-process, the translator with a fake model that puts two Hangul syllables
before every line, no network.

  1  Korean with no translation: the original, no gap and no button
  2  Korean with a translation: title, goal, description, timeline, next steps, question, recommendation and option cards are in it, on the item page and in the panel
  3  an answer button reads in Korean and posts the stored label; the answer recorded is the original option, and the note it leaves reads in Korean afterwards
  4  the button switches the whole item to the original (the page is then the one with no translation, plus the button) and back
  5  English: the pages are byte for byte the same with a full cache as with none
  6  translated text is escaped as the original is
  7  what the tools return is the same with a full cache
  8  the text to paste stays as written
  9  each list (home, the rows sent to the all-boards page, the Closed page's two sections, a project page, search) is in Korean, in the original where nothing is stored, and in English as before
  10 a new translation redraws the kept Korean home at once; search still matches the original
  11 the History, on the item page and in a search hit, stays as written; the Korean panel and lists say a step as often as the English ones
  12 an item's canvas (its title line and its page) and its reference link labels are in Korean, and as written with the switch to the original
13 the answer frame, open and answered, is in the frame's own language (`lang`, else the person's), posts the stored label and leaves the draft as written

    tests/run-suite item_words  -> exit 0 / 1"""
import ast, hashlib, html, json, logging, os, pathlib, re, subprocess, sys, time
from decimal import Decimal

SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _scratch, _instance, _env
sys.path.insert(0, STACK)
tmp = _scratch.mkdtemp(prefix="itemwords-"); T = pathlib.Path(tmp)
BOARD, EMAIL = "https://board.example.org", "oliver@example.org"

toml = _instance.apply(_instance.base_toml())
for pat, rep in ((r'(?m)^prefixes = .*$', 'prefixes = ["[home] "]'), (r'(?m)^board_url = "[^"]*"', f'board_url = "{BOARD}"'), (r'(?m)^base_url = "[^"]*"', f'base_url = "{BOARD}"'),
                 (r'(?m)^emails = \[[^\]]*\]', f'emails = ["{EMAIL}"]'), (r'(?m)^ui_open = true', 'ui_open = false')):
    toml, n = re.subn(pat, rep, toml); assert n == 1, pat
_env.write(tmp, toml, person=True)
for d in ("store/a", "fleet/a", "state/site", "brain/projects", "secrets", "locale"): (T / d).mkdir(parents=True)

OWNER = "00000000-0000-4000-8000-000000000001"
now = time.time()
(T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "testbox", "claude": "1.0.0"}))
(T / "fleet/a/sessions.json").write_text(json.dumps({OWNER: {"name": "home-here", "machine": "a", "seen": now}}))
(T / "store/projects.json").write_text(json.dumps({"pages": {"projects/alpha": {"title": "Alpha", "name": "Alpha", "org": "home", "tags": [], "type": "project",
                                                                                "session": "home-here", "status": "active", "board": [], "board_open": 0}}}))
(T / "store/next-id").write_text("1000"); (T / "store/anchors.json").write_text("{}")
(T / "brain/projects/alpha.md").write_text("---\ntitle: Alpha\n---\n\n# Alpha\n")

SUBJECT = "Release the sample application next week"
GOAL = "every user runs the newest sample application"
BULLET = "The release notes are already written and checked"
DESC = f"- Goal: {GOAL}\n- {BULLET}"
SENTENCE = "The build passed on both test machines this morning"
STEP_DONE = "Collected the feedback from the early testers"
NEXT = "publish the sample application to the download page"
DECIDE, RECOMMEND, STAKES = "whether to release the application now", "release it because the build is green", "users wait another week otherwise"
ASK = f"Decide: {DECIDE} · Recommend: {RECOMMEND} · Stakes: {STAKES} · By: no date"
OPTS = [{"label": "Ship", "line": "Release it today as it stands", "recommended": True}, {"label": "Wait", "line": "Hold it until the following week", "recommended": False}]
DRAFT = "Hello, the sample application is out today"
EVIL = 'quoted "><img src=x onerror=alert(1)><script>alert(2)</script> words here'


def item(i, status="open", subject=SUBJECT, description=DESC, **meta):
    (T / f"store/a/{i}.json").write_text(json.dumps({"id": str(i), "subject": subject, "description": description, "status": status,
                                                     "updated": now - 3600, "state_updated": now - 3600, "confirmed": now - 3600,
                                                     "metadata": {"owner": OWNER, "project": "projects/alpha", **meta}}))


item(1, goal=GOAL, needs=["decision"], ask=ASK, options=OPTS, next=f"home-here: {NEXT}", draft=DRAFT, timeline=[{"at": now - 7200, "by": "home-here", "text": SENTENCE}],
     steps=[{"text": f"home-here: {STEP_DONE}", "status": "done", "by": "home-here", "at": now - 90000}, {"text": f"home-here: {NEXT}", "status": "open"}])
OUTCOME, REASON = "The download page now serves the new build", "shipped to every user without trouble"
item(2, status="completed", outcome="done", reason=REASON, outcome_text=f"- {OUTCOME}\n- Nobody reported a problem afterwards")
STEP = "send the signed release form to the office"
item(3, state="your-step", step=STEP, needs=["home-here"], next=f"Oliver: {STEP}")
item(4, subject=f"Check the {EVIL}", description=f"- Look at the {EVIL}", needs=["decision"], ask=f"Decide: whether the {EVIL} · Recommend: yes the {EVIL} · Stakes: none at all here · By: no date",
     options=[{"label": "Keep it", "line": f"keep the {EVIL}", "recommended": True}, {"label": "Remove it", "line": "remove it from the page", "recommended": False}],
     timeline=[{"at": now - 7200, "by": "home-here", "text": f"Found the {EVIL}"}])
AGENT_SUBJECT, AGENT_NEXT = "Move the old archive onto the larger disk", "copy the remaining folders across tonight"
WAIT_SUBJECT, WAIT_NEXT = "Announce the archive move to everyone", "write the short announcement for the team"
item(6, subject=AGENT_SUBJECT, description="- The disk is nearly full", next=f"home-here: {AGENT_NEXT}")
item(7, subject=WAIT_SUBJECT, description="- Everyone should know where the files went", next=f"home-here: {WAIT_NEXT}", after=["a6"])


def git(*a): return subprocess.run(["git", "-C", str(T / "store"), "-c", "user.name=t", "-c", "user.email=t@example.invalid", *a], check=True, capture_output=True, text=True)


ASKED = "bring the signed lease to the front desk"
item(5, subject="Hand over the lease", description="", state="your-step", step=ASKED, needs=["home-here"], brief=f"Question: {ASKED}")

# item 1 as it was a day ago, then as it is now, so its History holds a finished step and a new next
as_now = (T / "store/a/1.json").read_text()
before = json.loads(as_now)
before.update(updated=now - 90000, state_updated=now - 90000)
before["metadata"].update(next=f"home-here: {STEP_DONE}", steps=[{"text": f"home-here: {STEP_DONE}", "status": "open"}])
(T / "store/a/1.json").write_text(json.dumps(before))
git("init", "-q"); git("add", "-A"); git("commit", "-q", "-m", "fixture")
(T / "store/a/1.json").write_text(as_now)
git("add", "-A"); git("commit", "-q", "-m", "step done")

logging.disable(logging.INFO)
from starlette.testclient import TestClient                          # noqa: E402
from stackshot.core import config as cfg                             # noqa: E402
from stackshot.web import server, i18n, uiprefs, answers as web_answers   # noqa: E402
from stackshot.web import publish as web_publish          # noqa: E402
from stackshot.web.tools import anchors as wt_anchors, get as wt_get, route as wt_route   # noqa: E402
from stackshot.web.auth import signin                                # noqa: E402
from stackshot.web.ui import item_words, render as ui_render         # noqa: E402
from stackshot.service import translate as tr, answer as answer_svc, landed as landed_svc   # noqa: E402
from stackshot.web import board_home, home_rows, search, render as web_render   # noqa: E402
_env.no_publish()
_env.no_owing_note()
_env.notices()
answer_svc._answer_deliver = lambda *a, **k: []

FAILS = []


def check(name, ok, got=None):
    print(("ok   " if ok else "FAIL ") + name + ("" if ok else f"   got: {str(got)[:700]!r}"))
    if not ok:
        FAILS.append(name)


KO = chr(0xBC88) + chr(0xC5ED)          # two Hangul syllables: what the fake model puts before every line
SHOW_ORIGINAL, SHOW_TRANSLATION = chr(0xC6D0) + chr(0xBB38), chr(0xBC88) + chr(0xC5ED) + chr(0xBB38)
ko = lambda s: f"{KO} {s}"
LINE = re.compile(r"^(\d+)\| (.*)$")


def model(system, user, max_tokens):
    return tr.Reply("\n".join(f"{m.group(1)}| {KO} {m.group(2)}" for m in map(LINE.match, user.splitlines()) if m), 100, 100, "end_turn")


def translate_all():
    t = tr.Translator(model, kind="daily", cap=lambda: Decimal(100), model_id=tr.DEFAULT_MODEL)
    for i in (1, 2, 3, 4, 5, 6, 7):
        t.item(f"a{i}", json.loads((T / f"store/a/{i}.json").read_text()))


def forget():
    for p in tr.cache_dir().glob("*.json"):
        p.unlink()


(T / "locale/ko.json").write_text(json.dumps({"item.show_original": SHOW_ORIGINAL, "item.show_translation": SHOW_TRANSLATION}), encoding="utf-8")
cfg.CFG.setdefault("ui", {})["locale_dir"] = str(T / "locale")
restore_mode = _env.sign_in("oauth")
COOKIE = signin._ui_sign(json.dumps({"email": EMAIL, "exp": time.time() + 3600}))


def stable(page):
    """The page without what differs between two draws of the same item: the answer form's token and the second it was drawn."""
    return re.sub(r'data-ts="\d+"', "data-ts", re.sub(r'name="token" value="[^"]*"', 'name="token"', page))


def article(page):
    return page[page.index('<article class="bitem"'):page.index("</article>") + 10]


def words(markup):
    return " ".join(html.unescape(re.sub(r"<[^>]+>", " ", re.sub(r"<(script|style)\b.*?</\1>", " ", markup, flags=re.S))).split())


landed_svc.record("a2", now - 3600, "done")


def steady(markup):
    """A list page without what differs between two draws of the same board: tokens, clock readings and the fingerprints made of them."""
    markup = re.sub(r'(<meta name="stackshot-(?:rendered|shell|blocks)" content=")[^"]*', r"\1", stable(markup))
    markup = re.sub(r'data-at="\d+"|data-tip="[^"]*"', "", markup)
    return re.sub(r"\b\d{1,2}:\d{2}\b|\b\d+[smhd]\b", "", markup)


def section(page, sid):
    """The markup of one top-level section of a page, by its id."""
    start = page.index(f'id="{sid}"')
    ends = [k for k in (page.find(f'id="{x}"', start + 1) for x in ("your-move", "agents-at-work", "queued-release", "waiting-list", "new", "completed")) if k > start]
    return page[start:min(ends, default=page.index("</main>", start))]


with TestClient(server.mcp.http_app(), base_url=BOARD) as c:
    def get(path, original=(), fetch=False):
        c.cookies.clear(); c.cookies.set(signin._UI_COOKIE, COOKIE)
        if original: c.cookies.set(item_words.COOKIE, "|".join(original))
        r = c.get(path, headers={"Sec-Fetch-Dest": "empty"} if fetch else {}, follow_redirects=False)
        assert r.status_code == 200, (path, r.status_code, r.text[:200])
        return r.text

    def draw(i, **kw):
        """(the item page, the panel's article) of one item."""
        return stable(get(f"/items/a{i}", **kw)), stable(article(get(f"/items/a{i}/brief", fetch=True, **kw)))

    def tools():
        restore_mode()      # the tools as a local session calls them
        try:
            return [re.sub(r"\d+[smhd] ago", "", wt_get.stackshot_get(f"a{i}")) for i in (1, 2, 3)]
        finally:
            _env.sign_in("oauth")

    SEARCH = "/search?q=archive+sample&f=1&when=all&kind=item&state=open&state=closed"

    def lists(lang):
        """Every list as {name: markup}, drawn now."""
        board_home._board_home_drop(); home_rows.clear()
        with i18n.use(lang):
            rows = home_rows.read("")
        assert home_rows.valid(rows), "the rows sent to the all-boards page pass its check"
        return {"home": get("/"), "closed": get("/closed"), "project": get("/projects/alpha"),
                "search": get("/search?q=application&f=1&when=all&kind=item&state=open&state=closed"),
                "search, other words": get("/search?q=archive&f=1&when=all&kind=item&state=open"),
                **{f"all boards {k}": "".join(v) for k, v in rows["lists"].items()}}

    # (which list, the part of it, the sources it must show in Korean)
    SHOWN = (("home", "your-move", (SUBJECT, DECIDE, OPTS[0]["line"], "Wait", STEP)), ("home", "agents-at-work", (AGENT_SUBJECT, AGENT_NEXT)), ("home", "waiting-list", (WAIT_SUBJECT, WAIT_NEXT)),
             ("closed", "new", (SUBJECT, REASON)), ("closed", "completed", (SUBJECT, REASON)), ("project", "", (SUBJECT, DECIDE, AGENT_SUBJECT, AGENT_NEXT, WAIT_SUBJECT, REASON)),
             ("search", "", (SUBJECT,)), ("search, other words", "", (AGENT_SUBJECT, WAIT_SUBJECT)),
             ("all boards your-move", "", (SUBJECT, DECIDE, OPTS[0]["line"], STEP)), ("all boards agents", "", (AGENT_SUBJECT, AGENT_NEXT)), ("all boards waiting", "", (WAIT_SUBJECT, WAIT_NEXT)),
             ("all boards closed", "", (SUBJECT, REASON)), ("all boards landed", "", (SUBJECT, REASON)))
    part = lambda drawn, name, sid: section(drawn[name], sid) if sid else drawn[name]

    uiprefs.set_lang(EMAIL, "en")
    forget()
    search.sync(web_render.Board(str(T / "store")))      # the History is indexed by the server's thread; here, now
    lists_en = lists("en")
    english = {i: draw(i) for i in (1, 2, 3, 4, 5)}
    tools_before = tools()
    uiprefs.set_lang(EMAIL, "ko")
    bare = {i: draw(i) for i in (1, 2, 3, 4, 5)}
    lists_bare = lists("ko")
    for name, sid, sources in SHOWN:
        got = words(part(lists_bare, name, sid))
        check(f"no translation, {name} {sid}: the original", all(s in got for s in sources) and KO not in got, ([s for s in sources if s not in got], got[:500]))
    board_home._board_home_drop()
    get("/")      # a Korean home is now kept, with nothing translated
    check("setup: the page is drawn in Korean", i18n.available() and 'lang="ko"' in bare[1][0], bare[1][0][:300])
    for where, page in zip(("page", "panel"), bare[1]):
        check(f"no translation, {where}: the original and no button", SUBJECT in page and DECIDE in page and KO not in page and "data-orig" not in page, words(page)[:500])

    translate_all()
    kept = words(get("/"))
    check("a new translation redraws the kept Korean home at once", ko(AGENT_SUBJECT) in kept, kept[:600])
    have = {i: tr.cached(f"a{i}") for i in (1, 2, 3, 4, 5)}
    check("setup: the fake translator filled the cache", all(have.values()), have)
    korean = {i: draw(i) for i in (1, 2, 3, 4, 5)}
    page, panel = korean[1]
    for name, source, where in (("title", SUBJECT, "both"), ("goal", GOAL, "both"), ("description", BULLET, "page"), ("timeline sentence", SENTENCE, "panel"), ("finished step", STEP_DONE, "page"),
                                ("next step", NEXT, "both"), ("question", DECIDE, "both"), ("recommendation", RECOMMEND, "both"), ("stakes", STAKES, "both"),
                                ("option line", OPTS[0]["line"], "both"), ("short option label", "Wait", "both")):
        for label, markup in (("page", page), ("panel", panel)):
            if where in ("both", label):
                check(f"translated, {label}: {name}", ko(source) in words(markup), words(markup)[:900])
    for label, markup, bare_markup in (("page", page, bare[1][0]), ("panel", panel, bare[1][1])):
        values = lambda s: re.findall(r'name="choice" value="([^"]*)"', s)
        check(f"translated, {label}: an answer button posts the stored label", values(markup) == values(bare_markup) == ["Ship", "Wait"], (values(markup), values(bare_markup)))
        check(f"translated, {label}: one button to the original", markup.count(f'data-orig="a1"') == 1 and SHOW_ORIGINAL in markup, markup.count("data-orig"))
        check(f"translated, {label}: the text to paste stays as written", DRAFT in markup and ko(DRAFT) not in words(markup), words(markup)[:900])
    check("closed item: outcome and reason are translated", all(ko(s) in words(m) for s in (OUTCOME, REASON) for m in korean[2]), words(korean[2][1])[:900])
    check("a step asked of a person is translated, on the page and in the panel", all(ko(STEP) in words(m) for m in korean[3]), words(korean[3][1])[:900])
    history = words(page[page.index('id="history"'):page.index('id="comments"')])
    check("History stays as written, its finished step and next rows included", STEP_DONE in history and NEXT in history and KO not in history, history[:900])
    said = [words(m).count(ko(ASKED)) for m in korean[5]]
    check("a step the brief's question already says is said once in the Korean panel, as in English", words(english[5][1]).count(ASKED) == 1 and said[1] == 1, (said, words(korean[5][1])[:900]))
    # the lists
    lists_ko = lists("ko")
    for name, sid, sources in SHOWN:
        got = words(part(lists_ko, name, sid))
        check(f"translated, {name} {sid}", all(ko(s) in got for s in sources), ([s for s in sources if ko(s) not in got], got[:900]))
    posted = lambda s: re.findall(r'name="choice" value="([^"]*)"', s)
    for name in ("home", "project", "all boards your-move"):
        check(f"translated, {name}: an answer button posts the stored label", posted(lists_ko[name]) == posted(lists_bare[name]) and "Ship" in posted(lists_ko[name]), (posted(lists_ko[name]), posted(lists_bare[name])))
    for name in ("home", "project", "all boards your-move"):
        en, korean_n = words(lists_en[name]).count(ASKED), words(lists_ko[name]).count(ko(ASKED))
        check(f"translated, {name}: a step the brief's question already says is said as often as in English", en >= 1 and korean_n == en, (en, korean_n))
    hits = words(get(f"/search?q=feedback&f=1&when=all&kind=history&state=open&state=closed"))
    check("translated search, a History hit: the item's title in Korean, what History holds as written", ko(SUBJECT) in hits and STEP_DONE in hits and ko(STEP_DONE) not in hits, hits[:900])
    check("translated search: the typed English words find the item by its original", all(f'href="/items/a{i}"' in lists_ko["search, other words"] for i in (6, 7)), words(lists_ko["search, other words"])[:900])

    # the switch
    for label, shown, none in zip(("page", "panel"), draw(1, original=("a1",)), bare[1]):
        button = re.search(r'<button type="button" class="b ico iorig".*?</button>', shown, re.S)
        check(f"original, {label}: a button back to the translation", bool(button) and f'title="{SHOW_TRANSLATION}"' in button.group(0) and 'aria-pressed="true"' in button.group(0) and 'data-to="translation"' in button.group(0), shown[:300])
        cut = lambda s: re.sub(r' data-fp="[^"]*"', "", re.sub(r'<button type="button" class="b ico iorig".*?</button>', "", s, flags=re.S))
        check(f"original, {label}: the whole item as written", cut(shown) == cut(none), words(shown)[:900])
    check("another item's switch leaves this one translated", ko(SUBJECT) in words(draw(1, original=("a2",))[1]))

    # escaping
    for label, markup in zip(("page", "panel"), korean[4]):
        check(f"escaped, {label}: translated text holds no tag of its own", "<img src=x" not in markup and "<script>alert" not in markup and KO in markup and "&lt;img src=x" in markup, words(markup)[:900])

    # English
    uiprefs.set_lang(EMAIL, "en")
    for i in (1, 2, 3, 4, 5):
        again = draw(i)
        check(f"English, a{i}: byte for byte the same with a full cache", again == english[i], next(((a[max(0, k - 80):k + 80], b[max(0, k - 80):k + 80]) for a, b in zip(english[i], again)
                                                                                                   for k in [next((k for k, (x, y) in enumerate(zip(a, b)) if x != y), -1)] if k >= 0), None))
    check("tools: get returns the same with a full cache", tools() == tools_before)
    again = lists("en")
    for name in lists_en:
        a, b = steady(lists_en[name]), steady(again[name])
        k = next((k for k, (x, y) in enumerate(zip(a, b)) if x != y), min(len(a), len(b)))
        check(f"English, {name}: the same with a full cache", a == b, (a[max(0, k - 80):k + 80], b[max(0, k - 80):k + 80]))

    # answering from the Korean page records the original option
    uiprefs.set_lang(EMAIL, "ko")
    page = get("/items/a1")
    fields = {"token": re.search(r'name="token" value="([^"]*)"', page).group(1), "ref": re.search(r'name="ref" value="([^"]*)"', page).group(1),
              "choice": re.findall(r'name="choice" value="([^"]*)"', page)[0], "act": "answer", "text": ""}
    r = c.post("/items/a1/answer", data=fields, headers={"Origin": BOARD, "Accept": "application/json"})
    got = [a for a in json.loads((T / "store/a/1.json").read_text())["metadata"].get("answers") or [] if a.get("kind") == "decision"]
    check("an answer given on the Korean page records the stored option", r.status_code == 200 and [a.get("choice") for a in got] == ["Ship"] and got[0].get("choice_line") == OPTS[0]["line"], (r.status_code, r.text[:300], got))
    translate_all()
    after = words(get("/items/a1"))
    check("the step the answer leaves reads in Korean once translated, its name as written", f"Oliver: {KO} {DECIDE}" in after, after[after.find("Next"):][:600])

    # an item with a canvas and a reference link: everything the page draws of them is in the reader's language
    CT, CBODY, LABEL = "Keep the sign-ins of two people apart", "Every person gets a wall of their own", "All scheduled jobs by category"
    cpage = (f'<!doctype html><html lang="en"><head><title>{CT}</title></head><body><h1>{CBODY}</h1><div data-decision="8"><div data-option="Ship">{OPTS[0]["line"]}</div></div>'
             f'<a href="{BOARD}/canvas/9">{LABEL}</a></body></html>').encode()
    sha = hashlib.sha256(cpage).hexdigest()
    cdir = T / "state/canvas/7"; cdir.mkdir(parents=True, exist_ok=True); (cdir / f"{sha}.html").write_bytes(cpage)
    entry = {"id": "20261203T000000.000000Z", "sha256": sha, "bytes": len(cpage), "modified": now - 100, "session": "home-here"}
    (cdir / "canvas.json").write_text(json.dumps({"schema": 1, "number": 7, "title": CT, "item": "a8", "current": {k: v for k, v in entry.items() if k != "id"}, "versions": [entry]}))
    item(8, subject="Keep the work of two people apart", needs=["decision"], ask=ASK, options=OPTS, canvas=7, links=[{"label": LABEL, "url": f"{BOARD}/reports/jobs"}])
    t = tr.Translator(model, kind="daily", cap=lambda: Decimal(100), model_id=tr.DEFAULT_MODEL)
    t.item("a8", json.loads((T / "store/a/8.json").read_text())); t.canvas(7)
    chip = lambda m: re.findall(r'<a class="reflink"[^>]*>([^<]*)</a>', m)
    line = lambda m: re.findall(r'<a class="askcanvas-link"[^>]*>([^<]*)</a>', m)
    frames = lambda m: [html.unescape(x) for x in re.findall(r'<iframe [^>]*src="([^"]*)"', m)]
    for label, shown in zip(("page", "panel"), draw(8)):
        check(f"links, {label}: the label is in Korean", chip(shown) and all(x == f"{ko(LABEL)} \u2197" for x in chip(shown)), chip(shown))
        check(f"canvas line, {label}: the title is in Korean", line(shown) and all(ko(CT) in x for x in line(shown)), line(shown))
        check(f"canvas frame, {label}: the page is asked in the reader's language", frames(shown) and not any("lang=en" in x for x in frames(shown)), frames(shown))
    raw = get("/canvas/7/raw")
    check("canvas page declared English: a Korean reader gets it in Korean, its tags and marks kept", ko(CBODY) in raw and ko(LABEL) in raw and 'data-option="Ship"' in raw and 'data-decision="8"' in raw and f'href="{BOARD}/canvas/9"' in raw, raw[-700:])
    for label, shown in zip(("page", "panel"), draw(8, original=("a8",))):
        check(f"original, {label}: the link label and canvas title as written, and the frame asks for the stored page", all(x.startswith(LABEL) for x in chip(shown)) and all(CT in x and KO not in x for x in line(shown)) and frames(shown) and all("lang=en" in x for x in frames(shown)), (chip(shown), line(shown), frames(shown)))
    for path in ("/canvas/7", f"/canvas/7/versions/{entry['id']}"):      # the canvas's own page, opened from the item's: it follows the item's switch
        a, b = frames(get(path)), frames(get(path, original=("a8",)))
        check(f"canvas shell {path}: the frame asks for the reader's language, and for the page as written while the item is switched to its original", len(a) == 1 and "lang=en" not in a[0] and len(b) == 1 and b[0].endswith("/raw?lang=en"), (a, b))

    # the answer frame (docs/answer-frame.md) words the item as its page does, in the frame's own language
    uiprefs.set_frame_origins(EMAIL, ["https://chat.example.org"])
    CHIP, NOTE = "Numbers behind the release plan", "please also tell the front desk about it"
    item(9, needs=["decision"], ask=ASK, options=OPTS, draft=DRAFT, links=[{"label": CHIP, "url": f"{BOARD}/reports/release"}])

    def translate_nine():
        tr.Translator(model, kind="daily", cap=lambda: Decimal(100), model_id=tr.DEFAULT_MODEL).item("a9", json.loads((T / "store/a/9.json").read_text()))

    def framed(query="", **kw):
        page = get(f"/items/a9/answer-frame{query}", **kw)
        return words(page[page.index('<div id="afbody">'):page.index('<div id="afmsg"')]), page

    OPEN_STRINGS = (DECIDE, OPTS[0]["line"], OPTS[1]["line"], "Ship", "Wait", CHIP)
    translated_all = lambda got: all(ko(s) in got for s in OPEN_STRINGS)
    as_stored = lambda got: all(s in got for s in OPEN_STRINGS) and KO not in got
    got, page = framed()
    check("frame, open, nothing stored: every string as written", as_stored(got), got)
    translate_nine()
    got, page = framed()
    check("frame, open, the person's language: question, option labels and lines and the link label are in Korean", translated_all(got), got)
    check("frame, open: an answer button posts the stored label", re.findall(r'name="choice" value="([^"]*)"', page) == ["Ship", "Wait"], re.findall(r'name="choice" value="([^"]*)"', page))
    check("frame, open: the text to paste stays as written", DRAFT in got and ko(DRAFT) not in got, got)
    check("frame, open, lang=en: as written though the person reads Korean", as_stored(framed("?lang=en")[0]), framed("?lang=en")[0])
    check("frame, open, the item switched to its original: as written", as_stored(framed(original=("a9",))[0]), framed(original=("a9",))[0])
    uiprefs.set_lang(EMAIL, "en")
    check("frame, open, lang=ko: in Korean though the person reads English", translated_all(framed("?lang=ko")[0]), framed("?lang=ko")[0])
    check("frame, open, English: as written", as_stored(framed()[0]), framed()[0])
    uiprefs.set_lang(EMAIL, "ko")

    fields = {"token": re.search(r'name="token" value="([^"]*)"', page).group(1), "ref": re.search(r'name="ref" value="([^"]*)"', page).group(1), "choice": "Ship", "act": "answer", "text": NOTE}
    r = c.post("/items/a9/answer", data=fields, headers={"Origin": BOARD, "Accept": "application/json"})
    check("setup: the frame's pick is recorded", r.status_code == 200 and r.json() == {"sent": "decision"}, (r.status_code, r.text[:300]))
    got, page = framed()
    check("frame, answered: the question, the picked label and its line are in Korean, a note with none stored as written", 'data-state="answered"' in page and all(ko(s) in got for s in (DECIDE, "Ship", OPTS[0]["line"])) and NOTE in got and ko(NOTE) not in got, got)
    translate_nine()
    got = framed()[0]
    check("frame, answered: the note is in Korean once stored", ko(NOTE) in got, got)
    got = framed("?lang=en")[0]
    check("frame, answered, lang=en: as written", all(s in got for s in (DECIDE, "Ship", OPTS[0]["line"], NOTE)) and KO not in got, got)

# ---- a drawn item's cut text is kept from one draw to the next, and cut again when the catalog's words change
def box_catalog(word):
    (T / "locale/ko.json").write_text(json.dumps({"item.show_original": SHOW_ORIGINAL, "home.cmd_below": word}), encoding="utf-8")


item(8, next="home-here: run `git a b` now", steps=[{"text": "home-here: run `git a b` now", "status": "open"}])
tr.Translator(model, kind="daily", cap=lambda: Decimal(100), model_id=tr.DEFAULT_MODEL).item("a8", json.loads((T / "store/a/8.json").read_text()))
boxed = {**json.loads((T / "store/a/8.json").read_text()), "gid": "a8"}
for word in ("[first]", "[changed word]"):
    box_catalog(word)
    with i18n.use("ko"), item_words.drawing(boxed):
        said = item_words.tr("run the command below now")
    check(f"box words in a translated step are the catalog's as it stands ({word})", said == ko(f"run {word} now"), said)
with i18n.use("ko"):
    check("a second draw of the same item does not cut its text again", item_words._index(boxed) is item_words._index(boxed))

# ---- the translated line keeps the boxes of the line it translates: a value he pastes stays a value where the Korean sentence has no word that says so
VALUE_LINE = "home-here: Enter the name `stackshot box7` in the form"
item(12, next=VALUE_LINE, steps=[{"text": VALUE_LINE, "status": "open"}])
plain = lambda system, user, max_tokens: tr.Reply(model(system, user, max_tokens).text.replace("Enter the name ", "").replace(" in the form", ""), 100, 100, "end_turn")      # the translation carries none of the English cue words
tr.Translator(plain, kind="daily", cap=lambda: Decimal(100), model_id=tr.DEFAULT_MODEL).item("a12", json.loads((T / "store/a/12.json").read_text()))
valued = {**json.loads((T / "store/a/12.json").read_text()), "gid": "a12"}
with i18n.use("ko"), item_words.drawing(valued):
    said, word = item_words.tr("Enter the name the value below in the form"), i18n.t("home.value_below")
check("a translated step names the value below where the original does, never a command", KO in said and word in said, said)

# ---- a brief that repeats the step is left out of the fold under it on a translated page too, on the home row and the item page alike
SPARE, TRUSTED = "open the sign-in page and approve the spare laptop", "the device list shows that laptop as trusted"
item(13, subject="Approve the spare laptop", description="", state="your-step", step=SPARE, next=f"Oliver: {SPARE}", brief=f"{SPARE}\nHow to check: {TRUSTED}")
SPARE_KO, TRUSTED_KO = chr(0xC2B9) + chr(0xC778), chr(0xC2E0) + chr(0xB8B0)      # no English left in them: the fake model keeps the original's words, which a real translation does not
tr.cache_dir().mkdir(parents=True, exist_ok=True)
(tr.cache_dir() / "a13.json").write_text(json.dumps({"tries": {}, "strings": {tr.key(en): said for en, said in
    ((SPARE, SPARE_KO), (f"Oliver: {SPARE}", f"Oliver: {SPARE_KO}"), (TRUSTED, TRUSTED_KO), (f"{SPARE}\nHow to check: {TRUSTED}", f"{SPARE_KO}\nHow to check: {TRUSTED_KO}"))}}), encoding="utf-8")
board = ui_render.Board(str(T / "store"))
row = board.item("a13")
for where, at_home in (("home row", True), ("item page", False)):
    with i18n.use("ko"), item_words.drawing(row):
        drawn = words(board.your_step_html(row, home=at_home))
    check(f"translated, {where}: a step the brief repeats is said once, with how to check it", drawn.count(SPARE_KO) == 1 and drawn.count(TRUSTED_KO) == 1, drawn)

# ---- item_words is imported by the renderers and never imports render_text.py back (read with ast: any import form, anywhere in the file)
def imported(source):
    """Every dotted name a source of web/ui/ imports: `import a.b`, `from a import b` (as a.b), a relative one, a literal __import__ or import_module."""
    names = set()
    for n in ast.walk(ast.parse(source)):
        if isinstance(n, ast.Import):
            names.update(a.name for a in n.names)
        elif isinstance(n, ast.ImportFrom):
            base = ".".join(["stackshot", "web", "ui"][:4 - n.level] + ([n.module] if n.module else [])) if n.level else n.module
            names.update(f"{base}.{a.name}" for a in n.names)
        elif isinstance(n, ast.Call) and n.args and isinstance(n.args[0], ast.Constant) and getattr(n.func, "attr", getattr(n.func, "id", None)) in ("__import__", "import_module"):
            names.add(str(n.args[0].value))
    return names


BACK = "stackshot.web.ui.render_text"
reads_back = lambda source: any(n == BACK or n.startswith(BACK + ".") for n in imported(source))
FORMS = (f"import {BACK}", f"import {BACK} as r", f"from {BACK} import esc", "from stackshot.web.ui import render_text", "from . import render_text",
         "def f():\n    from .render_text import esc", f"importlib.import_module('{BACK}')")
check("the reader sees every form of the import", all(map(reads_back, FORMS)), [f for f in FORMS if not reads_back(f)])
check("ui/item_words.py does not import ui/render_text.py", not reads_back((pathlib.Path(STACK) / "stackshot/web/ui/item_words.py").read_text(encoding="utf-8")))

print(("ok" if not FAILS else f"FAILED {len(FAILS)}") + ": item words")
sys.exit(1 if FAILS else 0)
