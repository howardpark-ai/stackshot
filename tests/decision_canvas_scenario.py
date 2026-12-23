"""Scenario test for a decision's canvas field (model/canvas_field.py, service/canvas_arg.py): the canvas a decision's owner opens before he decides is `metadata.canvas`, a number of the item's own
board, drawn on one line right under the question ("Canvas <n> · <title>" in the reader's language, built from the canvas record), and never a link typed into the ask. Fixture data, no live store,
no network, no server socket.

  1  the save check: a link to a canvas in the ask, an option's label or line, or a step is refused naming `canvas`; nothing is written
  2  the field: create and update store it, get prints it, a canvas that is not on the board is refused, none / 0 / clear_canvas clear it, a close, an answer and clear_ask keep it
  3  the mover: canvas alone keeps the ask on his move; an options change still takes it off
  4  the drawing: item page, home row and brief draw the line once, directly under the question, in English and in Korean (a test locale), the title from the record, never in the ask
  5  the migration: the dry run lists each open decision's ask before and after and writes nothing; the apply sets the field and takes the link out; a ask left empty is manual
  6  the tool text: create and update teach `canvas`, the snapshot carries it

    tests/run-suite decision_canvas        -> exit 0 / 1"""
import html, json, os, re, subprocess, sys, pathlib, time, logging
SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _scratch, _instance
tmp = _scratch.mkdtemp(prefix="decision-canvas-"); T = pathlib.Path(tmp)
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
from stackshot.model import canvas_field as _cfield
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
import inspect

import hashlib
from stackshot.web import i18n
from stackshot.model import canvas_field as CF, states as _states
from stackshot.service import canvas as _canvas_store, canvas_migrate as CM
from stackshot.web.ui import brief as ui_brief
from stackshot.web.ui import render as ui_render
KO_WORD = chr(0xCE94) + chr(0xBC84) + chr(0xC2A4)       # the Korean for "canvas", built from code points: this file holds no Hangul
LOC = T / "locales"; LOC.mkdir()
def put_canvas(number, title, item="a10"):
    d = pathlib.Path(_canvas_store.root()) / str(number); d.mkdir(parents=True)
    page = f"<!doctype html><title>{title}</title><p>{title}</p>".encode(); sha = hashlib.sha256(page).hexdigest(); (d / f"{sha}.html").write_bytes(page)
    (d / "canvas.json").write_text(json.dumps({"schema": 1, "number": number, "title": title, "item": item, "current": {"sha256": sha, "bytes": len(page), "modified": now0 - 600, "session": "home-front"}, "versions": []}))
put_canvas(96, "Jobs <page> shape"); put_canvas(12, "Second")
LINK = "[mockup](https://stackshot.example.test/board/canvas/96)"
ASK = "Decide: which strip to build · Recommend: A one-line strip · Stakes: the page layout waits either way · By: no date"
ASK_LINK = f"Decide: which strip to build {LINK} · Recommend: A one-line strip · Stakes: the page layout waits either way · By: no date"
OPTS = [{"label": "Approve", "line": "Oliver builds the one-line strip.", "recommended": True}, {"label": "Decline", "line": "Oliver keeps the page as it is.", "recommended": False}]
dec = lambda i, **kw: item(i, **({"needs": ["decision"], "ask": ASK, "options": OPTS, "mover": "Oliver", "then": "team-back"} | kw))

# ================================================================ 1. the save check
dec(1)
refused_nw("1 update: a canvas link in the ask is refused, naming canvas", 1, lambda: upd(1, ask=ASK_LINK), "Refused", "canvas=96")
refused_nw("1 update: …a bare canvas address too", 1, lambda: upd(1, ask=ASK.replace("strip to build", "strip to build https://stackshot.example.test/board/canvas/96")), "Refused", "canvas=96")
refused_nw("1 update: a canvas link in an option's line is refused", 1, lambda: upd(1, options=[{**OPTS[0], "line": f"Oliver builds it, see {LINK}."}, OPTS[1]]), "canvas=96")
refused_nw("1 update: …in an option's label", 1, lambda: upd(1, options=[{**OPTS[0], "label": "[m](https://x.test/canvas/96)"}, OPTS[1]]), "canvas")
item(3, needs=["team-back"], mover="team-back")
refused_nw("1 update: a canvas link in a step is refused", 3, lambda: upd(3, step=f"Oliver: open {LINK} and pick"), "Refused", "canvas=96")
refused("1 create: a canvas link in the ask is refused", lambda: _wt_create._create(subject="[home] linked ask", description=DESC, project="projects/alpha", owner="home-front", next="team-back: build it", needs=["decision"], ask=ASK_LINK, options=OPTS), "Refused", "canvas=96")
check("1 a link to another page in the ask is no canvas link", CF.first_link("see [x](https://example.com/a/b)") is None and CF.first_link(f"see {LINK}") == (LINK, 96), CF.first_link(f"see {LINK}"))

# ================================================================ 2. the field
out = _wt_create._create(subject="[home] filed with canvas", description=DESC, project="projects/alpha", owner="home-front", next="team-back: build it", needs=["decision"], ask=ASK, options=OPTS, canvas=96)
g = (re.match(r"created (\w\d+)", out) or [0, ""])[1]
check("2 create: stores the canvas number", bool(g) and rd(g)["metadata"].get("canvas") == 96 and rd(g)["metadata"].get("ask") == ASK, (out[:300], g))
refused("2 create: a canvas that is not on the board is refused, naming canvas", lambda: _wt_create._create(subject="[home] no such canvas", description=DESC, project="projects/alpha", owner="home-front", next="team-back: build it", needs=["decision"], ask=ASK, options=OPTS, canvas=777), "Refused", "canvas")
dec(4)
upd(4, canvas=96)
check("2 update: sets the canvas, the ask untouched", mt(4).get("canvas") == 96 and mt(4).get("ask") == ASK, mt(4))
check("2 get: prints canvas: N", "canvas: 96" in get(4), get(4))
upd(4, canvas="12")
check("2 update: a number as a string is read, a new one replaces the old", mt(4).get("canvas") == 12, mt(4))
upd(4, next="team-back: another step")
check("2 update: a write that passes none keeps it", mt(4).get("canvas") == 12, mt(4))
refused_nw("2 update: an unknown canvas is refused", 4, lambda: upd(4, canvas=500), "Refused", "canvas")
refused_nw("2 update: a bad value is refused, with the form", 4, lambda: upd(4, canvas="abc"), "canvas=<number")
for how in ({"canvas": "none"}, {"canvas": 0}, {"clear_canvas": True}):
    upd(4, canvas=96); upd(4, **how)
    check(f"2 update: {how} clears", "canvas" not in mt(4), mt(4))
refused_nw("2 update: clear_canvas with a number is refused", 4, lambda: upd(4, canvas=12, clear_canvas=True), "canvas")
check("2 close: states.CLOSE_EXTRA does not list canvas", "canvas" not in _states.CLOSE_EXTRA, None)
dec(5, canvas=96); upd(5, clear_ask=True)
check("2 clear_ask: keeps the canvas, the ask goes", mt(5).get("canvas") == 96 and "ask" not in mt(5), mt(5))

# ================================================================ 3. the mover
from stackshot.model import ask_leaves as _askl_
dec(6)
M = {"ask": ASK, "options": OPTS, "needs": ["decision"]}
check("3 canvas alone is no change of the question's fields, so it does not take the ask off his move", _askl_.fields_changed({**M, "canvas": 96}, M) == [] and not _askl_.moves_ask({**M, "canvas": 96}, M), _askl_.fields_changed({**M, "canvas": 96}, M))
M2 = {**M, "options": [OPTS[0], {**OPTS[1], "line": "Oliver keeps the page, and says so."}]}
check("3 an options change still does", "options" in _askl_.fields_changed(M2, M), _askl_.fields_changed(M2, M))
was = mt(6).get("ask"); upd(6, canvas=96)
check("3 the stored write of canvas alone leaves the ask, the options and the mover as they were", mt(6).get("ask") == was and mt(6).get("options") == OPTS and mt(6).get("mover") == "Oliver", mt(6))

# ================================================================ 4. the drawing
dec(10, canvas=96); dec(11)
b = ui_render.Board(f"{tmp}/store")
ym = {r["gid"]: (r, m) for r, m in b.home_pairs()[home.YOUR_MOVE]}
def line(h, lang="en"): return re.findall(r'<span class="askcanvas"><a class="askcanvas-link" href="([^"]*)">([^<]*)</a></span>', h)
def draws(lang):
    with i18n.use(lang):
        return b.home_row(*ym["a10"], home.YOUR_MOVE), b.item_html("a10", answer=BOX), ui_brief.article(b, "a10", BOX)[0], b.home_row(*ym["a11"], home.YOUR_MOVE), b.item_html("a11", answer=BOX)
BOX = {"action": "/items/a10/answer", "token": "TOKEN", "sent": "", "member": "Oliver"}
for lang, label in (("en", "Canvas 96 · Jobs <page> shape"), ("ko", KO_WORD + " 96 · Jobs <page> shape")):
    (LOC / "ko.json").write_text(json.dumps({"item.canvas": KO_WORD + " {n} · {title}"}), encoding="utf-8")
    _cfg.CFG.setdefault("ui", {})["locale_dir"] = str(LOC); i18n._WARNED.clear(); i18n._LOADED.clear()
    row, page, art, row11, page11 = draws(lang)
    for where, h in (("home row", row), ("item page", page), ("brief", art)):
        got = line(h)
        check(f"4 {lang} {where}: exactly one canvas line, the label built from the record, linking to the canvas", len(got) == 1 and html.unescape(got[0][1]) == label and got[0][0].endswith("/canvas/96"), got)
        check(f"4 {lang} {where}: the line sits after the question's own text", h.index("which strip to build") < h.index('class="askcanvas"'), None)
        check(f"4 {lang} {where}: the title is escaped", "<page>" not in h, None)
    check(f"4 {lang}: an item with no canvas draws no line", 'class="askcanvas"' not in row11 + page11, None)
check("4 the field adds no text to the ask: the brief and the row carry no canvas address in the question", "/canvas/96\">which" not in row, None)
# the canvas stays: after an answer, after the server or a watcher takes the ask down, after a close, on a reopen; only a clear removes it
from stackshot.service import asks as _asks, wait_gates as _wg
EARLIER = "Earlier question's canvas 96 · Jobs <page> shape"
def drawn(i, what, past=True):
    b = ui_render.Board(f"{tmp}/store"); box = {**BOX, "action": f"/items/a{i}/answer"}
    with i18n.use("en"):
        for where, h in (("item page", b.item_html(f"a{i}", answer=box)), ("brief", ui_brief.article(b, f"a{i}", box)[0])):
            got = line(h)
            check(f"4 {what}: the {where} draws the canvas link once", len(got) == 1 and got[0][0].endswith("/canvas/96"), got)
            label = html.unescape(got[0][1]) if got else ""
            check(f"4 {what}: the {where} labels the link {'as the earlier question' if past else 'plainly'}", label == (EARLIER if past else "Canvas 96 · Jobs <page> shape"), label)
    check(f"4 {what}: get prints the canvas", "canvas: 96" in get(i) and ("earlier question" in get(i)) == past, get(i))
item(12, status="completed", mover=None, canvas=96, outcome="done", reason="x")
drawn(12, "a completed item", past=False)
dec(40, canvas=96); answer_svc._answer("a40", "Approve", "", "answer")
check("2 answer: the ask goes, the canvas stays", "ask" not in mt(40) and mt(40).get("canvas") == 96, mt(40))
drawn(40, "an answered item")
upd(40, status="completed", outcome="done", reason="x", outcome_text="- y")
check("2 close: the canvas stays", rd(40)["status"] == "completed" and mt(40).get("canvas") == 96, mt(40))
drawn(40, "an answered and closed item")
upd(40, status="open", next="team-back: again")
check("2 reopen: the canvas stays", rd(40)["status"] == "open" and mt(40).get("canvas") == 96, mt(40))
dec(41, canvas=96); _asks._ask_leave("a41", "its author said so", sender="home-front")
check("2 the server takes the ask down: the canvas stays", "ask" not in mt(41) and mt(41).get("canvas") == 96, mt(41))
m42 = {"ask": ASK, "options": OPTS, "canvas": 96, "project": "projects/alpha", "mover": "Oliver", "owner": U["home-front"], "then": "team-back", "watch": {"asked": "Oliver", "was": {}}}
_wg._watch_answer({"gid": "a42", "status": "open", "metadata": m42}, m42, {"do": "words", "text": "not sure yet"}, now0)
check("2 words on a watcher ask: the ask goes, the canvas stays", "ask" not in m42 and m42.get("canvas") == 96, m42)
item(43, status="completed", mover=None, outcome="done", reason="x")
upd(43, canvas=96)
check("2 a completed item takes a canvas", rd(43)["status"] == "completed" and mt(43).get("canvas") == 96, mt(43))
upd(43, clear_canvas=True)
check("2 …and loses it only on a clear", "canvas" not in mt(43), mt(43))
set_dir = _cfg.CFG.get("ui", {}).pop("locale_dir", None)
# a typed link to the item's own canvas is the canvas line already: drawn once; a link to another canvas still shows
put_canvas(330, "Own canvas"); put_canvas(328, "Other canvas")
dec(30, canvas=330, links=[{"label": "Own canvas page", "url": "https://stackshot.example.test/board/canvas/330"}, {"label": "Other canvas page", "url": "https://stackshot.example.test/board/canvas/328"}])
b = ui_render.Board(f"{tmp}/store"); ym = {r["gid"]: (r, m) for r, m in b.home_pairs()[home.YOUR_MOVE]}
BOX30 = {**BOX, "action": "/items/a30/answer"}
with i18n.use("en"):
    for where, h in (("home row", b.home_row(*ym["a30"], home.YOUR_MOVE)), ("item page", b.item_html("a30", answer=BOX30)), ("brief", ui_brief.article(b, "a30", BOX30)[0])):
        got = {n: len(re.findall(rf'class="(?:reflink|askcanvas-link)" href="[^"]*/canvas/{n}"', h)) for n in (330, 328)}
        check(f"4 {where}: canvas 330 as the field and as a link is drawn once beside the ask (the canvas block of the item page is another element), a link to canvas 328 still shows", got == {330: 1, 328: 1}, got)

# ---------------------------------------------------------------- the kept canvas is the earlier question's, never a new question's
from stackshot.github import ghsync as _gh
from stackshot.service import ask_page_note as _apn, writes as _writes
from stackshot.web.ui import canvas as _ui_canvas
L = _gh.letter(); (T / f"store/{L}").mkdir(exist_ok=True)
def numbered(n, desc=DESC, **meta):
    """A decision stored under a numbered id, which a decision block can name."""
    (T / f"store/{L}/{n}.json").write_text(json.dumps({"id": str(n), "subject": f"[home] item {n}", "description": desc, "status": "open", "updated": now0 - 3 * H, "state_updated": now0 - 3 * H,
        "confirmed": now0 - 3 * H, "metadata": {"owner": U["home-front"], "project": "projects/alpha", "next": "team-back: do the thing", "needs": ["decision"], "ask": ASK, "options": OPTS,
                                                "mover": "Oliver", "then": "team-back", **meta}}))
    return f"{L}{n}"
def block_canvas(number, title, gid):
    put_canvas(number, title, item=gid)
    d = pathlib.Path(_canvas_store.root()) / str(number)
    key = _gh.href_id(gid)
    page = (f'<!doctype html><title>{title}</title><section data-decision="{key}"><p data-option="Approve">Approve</p><p data-option="Decline">Decline</p></section>').encode()
    sha = hashlib.sha256(page).hexdigest(); (d / f"{sha}.html").write_bytes(page)
    rec = json.loads((d / "canvas.json").read_text()); rec["current"].update(sha256=sha, bytes=len(page)); (d / "canvas.json").write_text(json.dumps(rec))
ASK2 = "Decide: which footer to build · Recommend: A short footer · Stakes: the page layout waits either way · By: no date"
def said(gid, **kw): return _update_svc._update(gid, sender="home-front", **kw)
g = numbered(60, canvas=601)
block_canvas(601, "Old strip", g)
answer_svc._answer(g, "Approve", "", "answer")
# answered, no newer question: the canvas still opens with the chosen option marked
with i18n.use("en"):
    page = ui_render.Board(f"{tmp}/store").item_html(g)
    art = ui_brief.article(ui_render.Board(f"{tmp}/store"), g, None)[0]
for where, h in (("item page", page), ("brief", art)):
    decide = [n for n, q in re.findall(r'src="[^"]*/canvas/(\d+)/raw\?([^"]*)"', h) if "decide=1" in q]
    check(f"6 answered: on the {where} the canvas may draw its decision", decide == ["601"], decide)
rec_ = _canvas_store.read(601)
conf = _ui_canvas.decision_for(rec_, (pathlib.Path(_canvas_store.root()) / "601" / f"{rec_['current']['sha256']}.html").read_text())
check("6 answered: the canvas is read-only with the chosen option marked", bool(conf) and [(x["open"], x["chosen"]) for x in conf["items"].values()] == [(False, 0)], conf)
block_canvas(602, "New strip", g)
said(g, needs=["decision"], ask=ASK2, options=OPTS, mover="Oliver", then="team-back", next="team-back: build it", brief="Question: which footer\nRecommendation: short\nNext: build\nSearched: none found", happened="Asked about the footer")
check("6 new ask: the stored canvas is marked as the earlier question's", rd(g)["metadata"].get("canvas") == 601 and rd(g)["metadata"].get("canvas_past") is True, rd(g)["metadata"])
b = ui_render.Board(f"{tmp}/store"); ym = {r["gid"]: (r, m) for r, m in b.home_pairs()[home.YOUR_MOVE]}
with i18n.use("en"):
    row = b.home_row(*ym[g], home.YOUR_MOVE)
    page = b.item_html(g, answer={**BOX, "action": f"/items/{g}/answer"})
    art = ui_brief.article(b, g, {**BOX, "action": f"/items/{g}/answer"})[0]
check("6 new ask: the home card draws no earlier canvas", not line(row) and "/canvas/601" not in row, line(row))
for where, h in (("item page", page), ("brief", art)):
    frames = re.findall(r'src="[^"]*/canvas/(\d+)/raw\?([^"]*)"', h)
    decide = [n for n, q in frames if "decide=1" in q]
    check(f"6 new ask: on the {where} only the new canvas may decide", "601" not in decide and (where == "item page" and decide in ([], ["602"]) or decide == ["602"]), frames)
    fold = re.search(r'<details class="bcanvas-older[^"]*"[^>]*><summary>([^<]*)</summary>(.*?)</details>', h, re.S)
    check(f"6 new ask: on the {where} the earlier canvas is folded under its own label", bool(fold) and html.unescape(fold.group(1)) == "Earlier question's canvas 601" and "/canvas/602/" not in fold.group(2), fold and fold.group(0)[:300])
    got = [(u, html.unescape(t)) for u, t in line(h)]
    check(f"6 new ask: the {where} keeps one link to the earlier canvas, labeled", [t for u, t in got] == ["Earlier question's canvas 601 · Old strip"], got)
    # the new canvas carries the decision, so the question and its options are in its frame and not drawn a second time
    check(f"6 new ask: the {where} asks the new question", "cvcarried" in h or "which footer to build" in h, None)
check("6 new ask: the new canvas carries the decision", _ui_canvas.carries(g, ["Approve", "Decline"]) and _ui_canvas._newest_page(g).count("New strip") == 1, _ui_canvas._newest_page(g))
check("6 new ask: the earlier canvas's block takes no pick", _ui_canvas.decision_for(_canvas_store.read(601), (pathlib.Path(_canvas_store.root()) / "601" / f"{_canvas_store.read(601)['current']['sha256']}.html").read_text()) is None, None)
g = numbered(61, canvas=611)
block_canvas(611, "Only strip", g)
said(g, clear_ask=True)
check("6 clear_ask marks the canvas", rd(g)["metadata"].get("canvas_past") is True, rd(g)["metadata"])
said(g, needs=["decision"], ask=ASK2, options=OPTS, mover="Oliver", then="team-back", brief="Question: which footer\nRecommendation: short\nNext: build\nSearched: none found", happened="Asked about the footer")
check("6 only an earlier canvas: it does not carry the new question", not _ui_canvas.carries(g, ["Approve", "Decline"]), None)
art = ui_brief.article(ui_render.Board(f"{tmp}/store"), g, {**BOX, "action": f"/items/{g}/answer"})[0]
box = art.split('<div class="nbox', 1)[-1].split('class="bfold', 1)[0]
check("6 only an earlier canvas: the brief asks the new question itself", "which footer to build" in art and "cvcarried" not in art, None)
check("6 only an earlier canvas: the brief keeps its link, labeled", [html.unescape(t) for _u, t in line(art)] == ["Earlier question's canvas 611 · Only strip"], line(art))
check("6 only an earlier canvas: the ask-page note fires, the earlier canvas is no page of this ask", "nothing to open" in _apn.note(g), _apn.note(g))
check("6 field_lead does not promote an earlier canvas", _canvas_store.field_lead({"canvas": 96, "canvas_past": True}, "x") == "x" and _canvas_store.field_lead({"canvas": 96}, "x") == "/canvas/96\nx", None)
said(g, canvas=611)
check("6 a canvas write makes it this question's again", "canvas_past" not in rd(g)["metadata"], rd(g)["metadata"])
said(g, clear_ask=True, canvas=611)
check("6 …also when the same write takes the ask down", "canvas_past" not in rd(g)["metadata"], rd(g)["metadata"])
said(g, needs=["decision"], ask=ASK2, options=OPTS, mover="Oliver", then="team-back", brief="Question: which footer\nRecommendation: short\nNext: build\nSearched: none found", happened="Asked again")
said(g, clear_ask=True)
said(g, clear_canvas=True)
check("6 an explicit clear drops the number and the mark", "canvas" not in rd(g)["metadata"] and "canvas_past" not in rd(g)["metadata"], rd(g)["metadata"])
g = numbered(62, canvas=621)
block_canvas(621, "Kept strip", g)
again = dict(needs=["decision"], mover="Oliver", then="team-back", brief="Question: which strip\nRecommendation: one line\nNext: build\nSearched: none found", happened="Asked again")
said(g, clear_needs=True)
said(g, **again)
check("6 clear_needs, then the same question put back: the canvas is current", _cfield.current(rd(g)["metadata"]) == 621 and _ui_canvas.carries(g, ["Approve", "Decline"]), rd(g)["metadata"])
said(g, clear_needs=True)
said(g, ask=ASK2, options=OPTS, **again)
check("6 clear_needs, then a different question: the canvas is the earlier one", _cfield.past(rd(g)["metadata"]) == 621, rd(g)["metadata"])
ART = "https://claude.ai/code/artifact/0f0e0d0c-1111-2222-3333-444455556666"
dec(63, canvas=96, needs=["decision"]); upd(63, clear_ask=True)
(T / "store/a/63.json").write_text(json.dumps(rd(63) | {"description": DESC + f"\n- The mockup: {ART}"}))
refused_nw("6 an earlier canvas does not stand in for the mockup link a new ask owes", 63, lambda: upd(63, needs=["decision"], ask=ASK, options=OPTS, mover="Oliver", then="team-back", brief="Question: which strip\nRecommendation: one line\nNext: build\nSearched: none found", happened="Asked again"), "mockup")
item(64, desc=DESC + f"\n- The mockup: {ART}", needs=["decision"], ask=ASK, options=OPTS, mover="Oliver", then="team-back", canvas=96, canvas_past=True)
b = ui_render.Board(f"{tmp}/store"); ym = {r["gid"]: (r, m) for r, m in b.home_pairs()[home.YOUR_MOVE]}
with i18n.use("en"):
    row = b.home_row(*ym["a64"], home.YOUR_MOVE)
check("6 an earlier canvas does not hide the new ask's mockup chip", 'class="mockup"' in row and "/canvas/96" not in row, row[-600:])
dec(65, canvas=96); _asks._ask_leave("a65", "its author said so", sender="home-front")
check("6 the server's take-down marks the canvas", mt(65).get("canvas_past") is True, mt(65))
dec(66, canvas=96, watch={"asked": "Oliver", "was": {}})
it66 = rd(66) | {"gid": "a66"}
_wg._watch_answer(it66, it66["metadata"], {"do": "words", "text": "not sure yet"}, now0)
_writes.save("a66", it66)      # as answer.py saves it
check("6 a watcher's answer marks the canvas", mt(66).get("canvas_past") is True and mt(66).get("canvas") == 96, mt(66))

# ================================================================ 5. the migration
dec(20, ask=ASK_LINK); dec(21, ask=ASK_LINK.replace("/canvas/96", "/canvas/999")); dec(22, ask=f"Decide: {LINK} · Recommend: A · Stakes: s · By: no date"); dec(23, ask=ASK_LINK, canvas=12); dec(24)
item(25, status="completed", mover=None, ask=ASK_LINK, needs=["decision"])
plan = lambda i: CM.plan(json.loads(raw(i)) | {"gid": f"a{i}"})
p20 = plan(20)
check("5 plan: a linked ask → the ask without the link, the Decide part staying, canvas 96", p20 and p20["state"] == "move" and p20["canvas"] == 96 and p20["after"] == ASK, p20)
check("5 plan: an unknown canvas, an ask that is no ask without the link, another canvas held are manual / has", plan(21)["state"] == "manual" and plan(22)["state"] == "manual" and plan(23)["state"] == "has", (plan(21), plan(22), plan(23)))
check("5 plan: no link and a completed item are no business of the migration", plan(24) is None and plan(25) is None, None)
before = {i: raw(i) for i in (20, 21, 22, 23, 24, 25)}
res = CM.run(dry=True)
check("5 dry run: lists the items with before and after and writes nothing", res["dry_run"] and res["counts"] == {"move": 1, "manual": 2, "has": 1} and all(raw(i) == before[i] for i in before)
      and any(r["before"] == ASK_LINK and r["after"] == ASK for r in res["items"]), res)
res = CM.run(dry=False)
check("5 apply: sets the canvas, takes the link out, writes only the movable one", mt(20).get("canvas") == 96 and mt(20).get("ask") == ASK and res["written"] == 1 and all(raw(i) == before[i] for i in (21, 22, 23, 24, 25)), (res["written"], mt(20)))
check("5 apply: the mover and the options are as they were, and a second run finds nothing to move", mt(20).get("mover") == "Oliver" and mt(20).get("options") == OPTS and CM.run(dry=False)["counts"]["move"] == 0, mt(20))
import subprocess as _sp
r = _sp.run([sys.executable, os.path.join(STACK, "stackshot/tools/decision_canvas_migrate.py"), "--here", "--json"], capture_output=True, text=True, env=os.environ | {"PYTHONPATH": STACK}, timeout=300)
try: j = json.loads(r.stdout)
except ValueError: j = None
check("5 tool: the script runs on this board's config as a dry run and reads the manual items", j is not None and j["dry_run"] and j["counts"]["manual"] == 2, (r.stdout[:300], r.stderr[-300:]))

# ================================================================ 6. the tool text
snap = json.loads(pathlib.Path(STACK, "tests/tool_text.snapshot.json").read_text(encoding="utf-8"))["tools"]
check("6 text: create and update take canvas, update takes clear_canvas (the snapshot and the functions)", "canvas" in snap["create"]["parameters"] and "canvas" in snap["update"]["parameters"] and "clear_canvas" in snap["update"]["parameters"]
      and "canvas" in inspect.signature(_wt_create.stackshot_create).parameters and "clear_canvas" in inspect.signature(_wt_update.stackshot_update).parameters, None)
for tool in ("create", "update"):
    check(f"6 text: {tool} says a canvas is the canvas field, never a link", "canvas=" in snap[tool]["description"] and "never a link" in snap[tool]["description"].lower().replace("\n", " "), snap[tool]["description"][:400])
check("6 text: update's parameter lists place canvas", "canvas" in _wt_update._ASK_NONTEXT_PARAMS, None)

import shutil; shutil.rmtree(tmp, ignore_errors=True)
print(("ok" if not fails else "FAILED") + f": decision canvas scenario, {len(ran)} checks" + (f", {len(fails)} failed" if fails else "")); sys.stdout.flush(); os._exit(1 if fails else 0)
