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

    tests/run-suite ref_links        -> exit 0 / 1"""
import html, json, os, re, subprocess, sys, pathlib, time, logging
SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _scratch, _instance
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
