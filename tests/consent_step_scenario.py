"""Scenario test for the consent decision step of a shared item that waits on a member's personal source (model/consent_step.py, service/consent_ask.py settle, web/home.py list_of, ui/render_state.py,
service/answer.py) — made-up data, a temp folder, the routes through Starlette's test client, no live store, no network.

A shared board of two members. An item that waits on a Gmail thread (a partner's reply that carries a signed document) cannot hold an open decision (the wait wins), so the question for the member is the
consent record (state asked) and a `<member>:` line on the checklist, drawn in the member's own Your move while the wait stays. Option B only: the member checks the mail by hand and tells the item.

  * `[consent] enforce_from` unset: a new item that waits on the thread asks nobody, and its page and Home are as they were;
  * set: the member is asked once, on the first save (the consent record, the step line, the log line); another save asks nothing more; an item made before the day, one on a GitHub anchor and one of a
    personal board ask nobody; the wait is still there (model.derive) and the item is in the asked member's Your move and in the other member's Waiting;
  * the member's answer B writes state B, may_cross none, the source, the condition, the item and the member; the step is ticked with the answer; the item keeps waiting; the other member's answer writes nothing;
    declined writes declined; `get` and the item page show the consent;
  * the item closes: the consent ends (stopped) and an open step goes; a second item asks again.

    tests/run-suite consent_step  → exit 0 / 1"""
import json, logging, os, pathlib, re, subprocess, sys, time

SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _scratch, _instance
sys.path.insert(0, STACK)
tmp = _scratch.mkdtemp(prefix="consent-step-"); T = pathlib.Path(tmp)
BOARD = "https://board.example.org"
ADA, BEA = "member-a@example.org", "member-b@example.org"
toml = _instance.apply(_instance.base_toml())
toml = toml.replace('session_links = "~/.local/state/salamander/fleet"', 'session_links = ""', 1); assert 'session_links = ""' in toml
for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"),
                 ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"), ("project_touch", f"{tmp}/touch"), ("rules", f"{tmp}/RULES.md"), ("timezone", "Asia/Dubai")):
    toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
toml = _instance.set_person(toml, "member-a")
for pat, rep in ((r'(?m)^prefixes = .*$', 'prefixes = ["[work] "]'), (r'(?m)^board_url = "[^"]*"', f'board_url = "{BOARD}"'), (r'(?m)^base_url = "[^"]*"', f'base_url = "{BOARD}"'),
                 (r'(?m)^emails = \[[^\]]*\]', f'emails = ["{ADA}"]'), (r'(?m)^ui_open = true', 'ui_open = false'), (r'(?m)^panel = true', 'panel = false')):
    toml, n = re.subn(pat, rep, toml); assert n == 1, pat
(T / "stackshot.toml").write_text(toml, encoding="utf-8")
(T / "RULES.md").write_text("# rules\n\n" + "- a rule the connector serves, long enough to count as a rulebook.\n" * 20, encoding="utf-8")
os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off", STACKSHOT_FLEET_DIR=f"{tmp}/fleet"); os.environ.pop("STACKSHOT_URL", None)
for d in ("store/a", "fleet/a", "state/anchors", "brain/projects", "secrets", "touch"): (T / d).mkdir(parents=True)
OWNER_S = "00000000-0000-4000-8000-000000000001"
AGENT = "00000000-0000-4000-8000-000000000002"
now = time.time()
(T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "box-a", "claude": "1.0.0"}))
(T / "fleet/a/sessions.json").write_text(json.dumps({OWNER_S: {"name": "alpha-build", "machine": "a", "seen": now}, AGENT: {"name": "alpha-main", "machine": "a", "seen": now}}))
(T / "store/projects.json").write_text(json.dumps({"pages": {"projects/alpha": {"title": "Alpha", "name": "Alpha", "org": "work", "tags": [], "type": "project", "session": "alpha-main",
    "agents": {"alpha-build": "builds it"}, "back_agents": {"alpha-build": "builds it"}, "status": "active", "board": [], "board_open": 0}}}))
(T / "brain/projects/alpha.md").write_text("---\ntitle: Alpha\n---\n\n# Alpha\n")
OPTS = [{"label": "Ship it", "line": "Ship on Friday.", "recommended": True}, {"label": "Hold it", "line": "Wait a week.", "recommended": False}]
ASK = "Decide: ship on Friday · Recommend: yes · Stakes: low · By: Fri"
A_STEP = "sign the ALPHASEVEN form"
B_LINE = "member-b: countersign BRAVOSEVEN with `fleet countersign box-a --now`"
NEXT = f"member-a: {A_STEP}\n{B_LINE}\n  - take the SUBSEVEN card"


def item(i, subject="", status="open", **meta):
    (T / f"store/a/{i}.json").write_text(json.dumps({"id": str(i), "subject": f"[work] {subject or f'item a{i}'}", "description": "- A fixture item.", "status": status,
                                                     "updated": now - 3600, "state_updated": now - 3600, "confirmed": now - 3600,
                                                     "metadata": {"owner": OWNER_S, "project": "projects/alpha", **meta}}))


def pair(i, **meta):
    """A your-step asked of member-a with an open step of each member on the checklist; the server's own line is member-a's."""
    item(i, **{"state": "your-step", "step": A_STEP, "mover": "member-a", "then": "alpha-build", "owner_step": f"member-a: {A_STEP}", "next": NEXT, "draft": "ALPHADRAFT to paste.", **meta})


pair(1)                                                                              # drawn per member
pair(2, watch_reason="an old watch")                                                 # Done by member-a, then by member-b
pair(3)                                                                              # Done by member-b first
pair(4)                                                                              # a note of member-a's that does not say done
pair(5)                                                                              # a note of member-a's that says done
pair(6)                                                                              # a note of member-b's that does not say done
pair(7)                                                                              # a note of member-b's that says done
item(8, state="your-step", step=A_STEP, mover="member-a", then="alpha-build", next=f"member-a: {A_STEP}")      # member-b has no part
pair(9, needs=["decision"], ask=ASK, options=OPTS, draft="ALPHADRAFT to paste.")       # a question of member-a's stands beside the step
item(10, state="your-step", step="send the BRAVOTEN mail", mover="member-b", then="alpha-build", next=f"member-b: send the BRAVOTEN mail\nmember-a: file ELEVENA")      # a mail tick on a step asked of member-b
pair(11)                                                                             # a mail tick on member-a's step
item(12, state="your-step", step="sign the form on paper", mover="member-a", then="alpha-build", next="member-b: countersign BRAVOSEVEN")      # member-a has no line of their own
pair(13, project="projects/ghost", then="", needs=[])                                # no session stands to take it, and member-b's step is still open
item(15, state="your-step", step="sign the TWIN form", mover="member-a", then="alpha-build", owner_step="member-a: sign the TWIN form",
     next="member-a: sign the TWIN form\nmember-b: sign the TWIN form")              # both members' lines say the same words
item(16, state="your-step", step="Run `fleet sign ALPHACMD --now` and say done", mover="member-a", then="alpha-build",
     next="member-a: sign the form\nmember-b: countersign BRAVOSIXTEEN")               # the step field's command is member-a's
item(17, state="your-step", step="member-a: sign SEVENTEEN", mover="member-b", then="alpha-build", next="alpha-build: prepare the papers")      # member-b moves it, the step names member-a
item(18, state="your-step", step="sign EIGHTEEN", mover="member-a", then="alpha-build", next="alpha-build: prepare FIRSTAGENT\nmember-a: sign EIGHTEEN")
item(19, state="your-step", step="read the page", mover="member-a", then="alpha-build", next="alpha-build: prepare AGENTNINETEEN\ncheck PLAINNINETEEN")      # no line names a member
item(20, state="your-step", step="sign TWENTYFIELD", mover="member-a", then="alpha-build", next="alpha-build: prepare AGENTTWENTY")      # only the step field says what member-a does
item(23, state="your-step", step="sign the form on paper", mover="member-a", then="alpha-build", next="member-b: countersign BRAVOSEVEN")      # member-a's part is the step field alone
item(24, state="your-step", step="sign the form on paper", mover="member-a", then="alpha-build", steps=[{"text": "member-b: countersign BRAVOSEVEN", "status": "done", "by": "member-b", "at": now - 60}])      # a ticked line of member-b's, and no line of member-a's
pair(21, next=f"{NEXT}\ncheck SHAREDLINE")                                            # a line that names no one stands beside both members' lines
pair(22, next=f"{NEXT}\n- file the BAREBRAVO slip")                                # a bullet that names no one, under member-b's line, is member-b's

def stored(*lines): return [{"text": t, "status": "open", "by": "", "at": 0} for t in lines]


# a later write added the bare sub-line: the checklist holds it last, next holds it under member-a's line
item(30, state="your-step", step="sign THIRTYA", mover="member-a", then="alpha-build", steps=stored("member-a: sign THIRTYA", "member-b: countersign THIRTYB"),
     next="member-a: sign THIRTYA\n- file SUBTHIRTY\nmember-b: countersign THIRTYB")
item(31, state="your-step", step="sign THIRTYONEA", mover="member-a", then="alpha-build", steps=stored("member-a: sign THIRTYONEA", "member-b: countersign THIRTYONEB", "alpha-build: write AGENTLAST"),
     next="member-a: sign THIRTYONEA\n- file SUBTHIRTYONE\nmember-b: countersign THIRTYONEB\nalpha-build: write AGENTLAST")
item(32, state="your-step", step=A_STEP, mover="member-a", then="alpha-build", next=f"member-a: {A_STEP}", needs=["decision"], ask=ASK, options=OPTS)      # a question beside a step one member alone has had
pair(33, needs=["decision"], ask=ASK, options=OPTS)                                   # a question added to a two-member step after its page was drawn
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


from stackshot.web import server
from stackshot.core import config as _cfg
from stackshot.model import states as _states
from stackshot.model import steps as _steps
from stackshot.service import answer as answer_svc
from stackshot.service import answer_handover
from stackshot.service import telling
from stackshot.web import answers as _web_answers
from stackshot.web import board_home
from stackshot.web import publish as _web_publish
from stackshot.web.ui import render as ui_render
from stackshot.web import page_debts as _web_page_debts
from stackshot.web.tools import anchors as _wt_anchors, route as _wt_route, update as _wt_update
from stackshot.web.auth import signin as _signin

_web_publish._publish = _wt_anchors._publish = _wt_route._publish = lambda: None
_web_page_debts._owing_note = lambda debtor: ""
told = []      # (item, the line, how it was sent)
telling.tell_woken = lambda gid, owner, note, tag="wake": told.append((gid, note, "woken"))
telling.tell_kind = lambda kind, gid, owner, note, tag="wake": told.append((gid, note, "turn"))
telling.tell_own_move = lambda gid, owner, note, **k: told.append((gid, note, "own-move"))
telling.gate_result = lambda: ("", "")
telling.tell_comment = lambda *a, **k: []
TWO = [{"name": "member-a", "emails": [ADA]}, {"name": "member-b", "aliases": ["MB"], "emails": [BEA]}]
_cfg.CFG["members"] = TWO

from starlette.testclient import TestClient

COOKIE = {e: _signin._ui_sign(json.dumps({"email": e, "exp": time.time() + 3600})) for e in (ADA, BEA)}


def section(page, sid):
    i = page.index(f'<section id="{sid}">')
    j = page.find('<section id="', i + 10)
    return page[i:j if j > 0 else page.index("</main>")]


def ids(page, sid):
    return [int(x) for x in re.findall(r'<li[^>]*\bid="task-a-(\d+)"', section(page, sid))]


def row(page, i):
    m = re.search(rf'<li[^>]*\bid="task-a-{i}"', page)
    if not m:
        return ""
    rest = page[m.end():]
    ends = [x for x in (rest.find('<li class="irow'), rest.find('<section id="'), rest.find("</main>")) if x >= 0]
    return m.group(0) + rest[:min(ends)]


def block(page):
    """The Your step block of an item page: from its box to the form under it; "" when the page draws none."""
    i = page.find('<div class="iask istep">')
    if i < 0:
        return ""
    j = page.find("<form", i)
    return page[i:j if j > 0 else i + 3000]


def meta(i): return rd(i)["metadata"]
def answer_line(i): return answer_handover._answer_line(rd(i)).split("\t")
def lines(i, status): return [_steps.first_line(x["text"]) for x in _steps.view(meta(i)) if x["status"] == status]
def done(i): return [(_steps.first_line(x["text"]), x["by"]) for x in _steps.view(meta(i)) if x["status"] == _steps.DONE]
def said(i): return [(text, how) for gid, text, how in told if gid == f"a{i}"]
def pending(i): return f"a{i}" in _web_answers._answers_load()
def code(r): return re.search(r"[?&]sent=([a-z]+)", r.headers.get("location", "")).group(1) if "sent=" in r.headers.get("location", "") else f"{r.status_code} {r.text[:200]}"


def mail(i):
    it = rd(i)
    out = answer_svc._answer(f"a{i}", "", "", "done", via="mail", mail={"step": _states.clean(it["metadata"].get("step")), "since": it["state_updated"], "note": "a mail went out"})
    board_home._board_home_drop()
    return out


GM, GH = "gmail:0123456789abcdef", "github:acme/widgets#7"
DAY = 86400.0
def waits(i, anchor=GM, created=None, **meta):
    base = dict(wait_kind="anchor", wait_anchor=anchor, wait_event="a reply with the signed document", ask_by="2099-01-01", mover="alpha-main", needs=[], next="alpha-main: wait for the partner's reply")
    base.update(meta)
    item(i, **base)
    d = rd(i); d["created"] = now if created is None else created
    if created == 0: del d["created"]
    (T / f"store/a/{i}.json").write_text(json.dumps(d))
waits(1); waits(2); waits(3); waits(4, anchor=GH); waits(5, created=now - 30 * DAY); waits(6); waits(7)
from stackshot.model import model as M
from stackshot.model import consent as K
from stackshot.model import consent_step as CS
from stackshot.web.tools import get as _wt_get
def upd(i, sender="alpha-build", **kw):
    out = _wt_update.stackshot_update(f"a{i}", sender=sender, **kw)
    board_home._board_home_drop()
    return out
def consent(i): return K.of(meta(i))
def step_lines(i): return [(_steps.first_line(x["text"]), x["status"]) for x in _steps.view(meta(i)) if x["text"].startswith("member-a:")]
def waiting(i): return M.derive({**rd(i), "gid": f"a{i}"}).state == M.WAITING

import io, contextlib
log = io.StringIO()
def logged(f, *a, **k):
    err = io.StringIO()
    with contextlib.redirect_stderr(err):
        out = f(*a, **k)
    log.write(err.getvalue()); return out, [l for l in err.getvalue().splitlines() if l.startswith("consent:")]

# ---- 1. enforce_from unset: nothing is asked
_, said_ = logged(upd, 1, description="- Goal: a note")
check("unset: a save of a waiting item on a Gmail thread asks nobody (no consent record, no member line, no log line)", consent(1) is None and not step_lines(1) and "consent_step" not in meta(1) and said_ == [], (meta(1), said_))
_cfg.CFG["consent"] = {"enforce_from": "2026-12-10"}
_cfg.CFG["board"] = {**(_cfg.CFG.get("board") or {}), "kind": "shared"}

# ---- 2. set: asked once
_, said_ = logged(upd, 2, description="- Goal: a note")
c2 = consent(2)
check("set: the first save asks the member, once: the record says asked, for the thread and the reply, the item and the member, nothing may cross",
      c2 is not None and c2["state"] == "asked" and c2["may_cross"] == "none" and c2["source"] == "the mail thread" and c2["condition"] == "a reply with the signed document" and c2["item"] == "2" and c2["member"] == "member-a", c2)
check("…the member's own line stands on the item's checklist and in next, open", step_lines(2) == [("member-a: tell the item whether you check the mail thread by hand (a reply with the signed document)", "open")] and "member-a: tell the item" in meta(2)["next"], (step_lines(2), meta(2).get("next")))
check("…the ask is logged once", len(said_) == 1 and "2" in said_[0] and "asked member-a" in said_[0], said_)
check("…the wait stays: the item still waits on the thread, with no decision stored", waiting(2) and meta(2)["wait_kind"] == "anchor" and "decision" not in (meta(2).get("needs") or []) and "ask" not in meta(2), meta(2))
_, said_ = logged(upd, 2, description="- Goal: another note")
check("a later save asks nothing more: one record, one open line, no log line", said_ == [] and len([1 for l, st in step_lines(2) if st == "open"]) == 1 and consent(2)["state"] == "asked", (step_lines(2), said_))
logged(upd, 4, description="- Goal: a note"); logged(upd, 5, description="- Goal: a note")
check("a GitHub anchor and an item made before the day are asked about nothing", consent(4) is None and consent(5) is None and not step_lines(4) and not step_lines(5), (meta(4), meta(5)))

with TestClient(server.mcp.http_app(), base_url=BOARD, raise_server_exceptions=False) as c:
    def get(path, person):
        c.cookies.clear(); c.cookies.set(_signin._UI_COOKIE, COOKIE[person])
        return c.get(path, follow_redirects=False).text
    def post(i, person, **data):
        c.cookies.clear(); c.cookies.set(_signin._UI_COOKIE, COOKIE[person])
        return c.post(f"/items/a{i}/answer", data={"token": _web_answers._answer_token(person, f"a{i}"), **data}, headers={"Origin": BOARD}, follow_redirects=False)
    home = lambda p: get("/", p)
    page = lambda i, p: get(f"/items/a{i}", p)
    A, B = home(ADA), home(BEA)
    check("Home: the asked member has the item in Your move, the other member in Waiting", 2 in ids(A, "your-move") and 2 not in ids(A, "waiting-list") and 2 in ids(B, "waiting-list") and 2 not in ids(B, "your-move"), (ids(A, "your-move"), ids(B, "waiting-list")))
    check("Home: an item with no ask stays in Waiting for both", 1 in ids(A, "waiting-list") and 1 in ids(B, "waiting-list") and 1 not in ids(A, "your-move"), ids(A, "waiting-list"))
    ra = row(A, 2)
    check("Home: the member's row draws the question and the two answers with a form", "check the mail thread yourself" in ra and "I check by hand" in ra and "Decline" in ra and "<form" in ra, ra[:1500])
    pa_, pb_ = page(2, ADA), page(2, BEA)
    check("page: the member's item page draws the question and both answers in a form", "check the mail thread yourself" in pa_ and "I check by hand" in pa_ and "Decline" in pa_ and re.search(r'<form[^>]*data-cards', pa_) is not None, pa_[:300])
    check("page: the other member has no answer form for it", re.search(r'<form[^>]*data-cards', pb_) is None and "I check by hand" not in pb_, "")

    # ---- 3. the answer
    was = rd(2)["state_updated"] if "state_updated" in rd(2) else None
    r = post(2, BEA, choice="I check by hand")
    check("another member's pick writes nothing", code(r) == "notyours" and consent(2)["state"] == "asked", (code(r), consent(2)))
    told.clear()
    r, said_ = logged(post, 2, ADA, choice="I check by hand")
    c2 = consent(2)
    check("B: the answer is recorded, nothing else changes: state B, may_cross none, the source, the condition, the item and the member",
          code(r) == "decision" and c2 == {"source": "the mail thread", "condition": "a reply with the signed document", "item": "2", "member": "member-a", "state": "B", "may_cross": "none"}, (code(r), c2))
    check("B: the step is ticked with the answer and the item keeps waiting on the thread", step_lines(2) and all(st == "done" for _l, st in step_lines(2)) and "→ I check by hand" in step_lines(2)[0][0] and waiting(2) and meta(2)["wait_kind"] == "anchor" and "consent_step" not in meta(2), (step_lines(2), meta(2)))
    check("B: the answer is logged and kept as the member's answer", len(said_) == 1 and "member-a answered I check by hand (B)" in said_[0] and meta(2)["answers"][-1]["choice"] == "I check by hand", (said_, meta(2).get("answers")))
    check("B: Home no longer asks, and the item is in Waiting again", 2 not in ids(home(ADA), "your-move") and 2 in ids(home(ADA), "waiting-list"), ids(home(ADA), "your-move"))
    g = _wt_get.stackshot_get("a2")
    check("get and the item page show the consent", "consent: member-a checks the mail thread and tells the item by hand" in g and "member-a checks the mail thread and tells the item by hand" in re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", page(2, ADA))), g)
    r = post(2, ADA, choice="Decline")
    check("a second answer to a settled step writes nothing (the item no longer asks)", consent(2)["state"] == "B", consent(2))

    # ---- 4. declined
    logged(upd, 3, description="- Goal: a note")
    r, said_ = logged(post, 3, ADA, choice="Decline")
    check("declined: the state is declined, the step is ticked, the item still waits", code(r) == "decision" and consent(3)["state"] == "declined" and consent(3)["may_cross"] == "none" and waiting(3) and step_lines(3) and all(st == "done" for _l, st in step_lines(3)), (code(r), consent(3), step_lines(3)))

    # ---- 5. a second item asks again; the close ends the consent
    logged(upd, 6, description="- Goal: a note"); _, said7 = logged(upd, 7, description="- Goal: a note")
    check("a second item asks again, for itself", consent(6)["state"] == "asked" and consent(6)["item"] == "6" and consent(7)["item"] == "7" and len(said7) == 1, (consent(6), consent(7)))
    out, said_ = logged(upd, 2, status="completed", outcome="done", reason="the document came", outcome_text="- the signed document came", dropped=[1])
    check("the item closes: the given consent ends (stopped) and is logged", consent(2)["state"] == "stopped" and any("consent: 2:" in l and "ended" in l for l in said_), (consent(2), said_, out))
    out, said_ = logged(upd, 6, status="completed", outcome="done", reason="no longer needed", outcome_text="- not needed", dropped=[1])
    check("a close with the question open: the consent stops and the open step goes", consent(6)["state"] == "stopped" and not [1 for _l, st in step_lines(6) if st == "open"] and "consent_step" not in meta(6), (consent(6), step_lines(6)))
    check("a declined consent is left as it was by the close", (logged(upd, 3, status="completed", outcome="done", reason="x", outcome_text="- not needed", dropped=[1]), consent(3)["state"])[1] == "declined", consent(3))

print(f"\n{len(ran) - len(fails)}/{len(ran)} checks passed")
sys.exit(1 if fails else 0)
