"""Scenario test for the four gaps the consent step's first verifier named (stage 1c; model/consent_step.py, web/consent_words.py, ui/render_state.py open_ask and open_options, ui/answer_frame.py,
service/answer.py `_consent_answer`) — made-up data, a temp folder, the routes through Starlette's test client, no live store, no network. The board is built as tests/consent_step_scenario.py builds it.

  * the consent question is the asked member's own: `get`, the client payload, a signed-out page and the other member's page and Home do not carry it as an open decision (`ask:`, `options:`, `ask` in the
    payload); the asked member's own item page, Home row and answer frame draw it;
  * the answer frame reads a consent-asked item for the member it asks (open) and not for another member (closed), and shows the recorded answer (answered) after the pick;
  * a consent record that names another item (copied or moved here) is not answered (`stale`) and writes nothing;
  * the answer record carries the question it answered (`ask`), as every decision record does, so the frame's reader shows it;
  * the question and the two answers are in the string table: in a second language (an ASCII test locale) a page draws that language, and the form still posts the English label; in English the page
    reads as the record's own wording.

    tests/run-suite consent_fix  → exit 0 / 1"""
import json, logging, os, pathlib, re, subprocess, sys, time

SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _scratch, _instance
sys.path.insert(0, STACK)
tmp = _scratch.mkdtemp(prefix="consent-fix-"); T = pathlib.Path(tmp)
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
for d in ("store/a", "fleet/a", "state/anchors", "brain/projects", "secrets", "touch", "locale"): (T / d).mkdir(parents=True)
OWNER_S = "00000000-0000-4000-8000-000000000001"
AGENT = "00000000-0000-4000-8000-000000000002"
now = time.time()
(T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "box-a", "claude": "1.0.0"}))
(T / "fleet/a/sessions.json").write_text(json.dumps({OWNER_S: {"name": "alpha-build", "machine": "a", "seen": now}, AGENT: {"name": "alpha-main", "machine": "a", "seen": now}}))
(T / "store/projects.json").write_text(json.dumps({"pages": {"projects/alpha": {"title": "Alpha", "name": "Alpha", "org": "work", "tags": [], "type": "project", "session": "alpha-main",
    "agents": {"alpha-build": "builds it"}, "back_agents": {"alpha-build": "builds it"}, "status": "active", "board": [], "board_open": 0}}}))
(T / "brain/projects/alpha.md").write_text("---\ntitle: Alpha\n---\n\n# Alpha\n")
# the test locale: ASCII only, every consent text wrapped as [x:...] so a page in it cannot be mistaken for English
EN_CATALOG = json.loads((pathlib.Path(STACK) / "stackshot/web/i18n_catalog.json").read_text(encoding="utf-8"))
(T / "locale/ko.json").write_text(json.dumps({k: "[x:" + v + "]" for k, v in EN_CATALOG.items() if k.startswith("consent.")}), encoding="utf-8")


def item(i, subject="", status="open", **meta):
    (T / f"store/a/{i}.json").write_text(json.dumps({"id": str(i), "subject": f"[work] {subject or f'item a{i}'}", "description": "- A fixture item.", "status": status,
                                                     "updated": now - 3600, "state_updated": now - 3600, "confirmed": now - 3600,
                                                     "metadata": {"owner": OWNER_S, "project": "projects/alpha", **meta}}))


GM = "gmail:0123456789abcdef"
def waits(i, anchor=GM, **meta):
    base = dict(wait_kind="anchor", wait_anchor=anchor, wait_event="a reply with the signed document", ask_by="2099-01-01", mover="alpha-main", needs=[], next="alpha-main: wait for the partner's reply")
    base.update(meta)
    item(i, **base)
    d = json.loads((T / f"store/a/{i}.json").read_text()); d["created"] = now
    (T / f"store/a/{i}.json").write_text(json.dumps(d))
waits(1); waits(2); waits(3)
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
def wr(i, d): (T / f"store/a/{i}.json").write_text(json.dumps(d))


from stackshot.web import server
from stackshot.core import config as _cfg
from stackshot.service import telling
from stackshot.web import answers as _web_answers
from stackshot.web import board_home
from stackshot.web import publish as _web_publish
from stackshot.web import i18n as _i18n
from stackshot.web import client_item as _client_item
from stackshot.web import page_debts as _web_page_debts
from stackshot.web.ui import render as ui_render
from stackshot.web.ui import answer_frame as frame
from stackshot.web.tools import anchors as _wt_anchors, route as _wt_route, update as _wt_update, get as _wt_get
from stackshot.web.auth import signin as _signin
from stackshot.model import consent as K
from stackshot.model import consent_step as CS

_web_publish._publish = _wt_anchors._publish = _wt_route._publish = lambda: None
_web_page_debts._owing_note = lambda debtor: ""
telling.tell_woken = lambda gid, owner, note, tag="wake": None
telling.tell_kind = lambda kind, gid, owner, note, tag="wake": None
telling.tell_own_move = lambda gid, owner, note, **k: None
telling.gate_result = lambda: ("", "")
telling.tell_comment = lambda *a, **k: []
_cfg.CFG["members"] = [{"name": "member-a", "emails": [ADA]}, {"name": "member-b", "aliases": ["MB"], "emails": [BEA]}]
_cfg.CFG["consent"] = {"enforce_from": "2026-12-10"}
_cfg.CFG["board"] = {**(_cfg.CFG.get("board") or {}), "kind": "shared"}

from starlette.testclient import TestClient

COOKIE = {e: _signin._ui_sign(json.dumps({"email": e, "exp": time.time() + 3600})) for e in (ADA, BEA)}
def meta(i): return rd(i)["metadata"]
def consent(i): return K.of(meta(i))
def code(r): return re.search(r"[?&]sent=([a-z]+)", r.headers.get("location", "")).group(1) if "sent=" in r.headers.get("location", "") else f"{r.status_code} {r.text[:200]}"
def text_of(page): return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", page))
def upd(i, **kw):
    out = _wt_update.stackshot_update(f"a{i}", sender="alpha-build", **kw)
    board_home._board_home_drop()
    return out
def board(): return ui_render.Board(str(T / "store"))
QUESTION, OPT_B, OPT_NO = "check the mail thread yourself", "I check by hand", "Decline"

for i in (1, 2, 3):
    upd(i, description="- Goal: a note")
check("fixture: the three items ask member-a", all(consent(i) is not None and consent(i)["state"] == "asked" for i in (1, 2, 3)), [consent(i) for i in (1, 2, 3)])

with TestClient(server.mcp.http_app(), base_url=BOARD, raise_server_exceptions=False) as c:
    def get(path, person):
        c.cookies.clear(); c.cookies.set(_signin._UI_COOKIE, COOKIE[person])
        return c.get(path, follow_redirects=False).text
    def post(i, person, **data):
        c.cookies.clear(); c.cookies.set(_signin._UI_COOKIE, COOKIE[person])
        return c.post(f"/items/a{i}/answer", data={"token": _web_answers._answer_token(person, f"a{i}"), **data}, headers={"Origin": BOARD}, follow_redirects=False)

    # ---- 1. the question is the asked member's own
    g = _wt_get.stackshot_get("a1")
    check("get: a consent-asked waiting item shows no ask and no options (no open decision) to a session", "ask:" not in g and "options:" not in g and QUESTION not in g and OPT_B not in g, g)
    check("get: the consent line itself is still there", "consent:" in g, g)
    status, payload = _client_item.payload("a1")
    check("client payload: ask is empty for a consent-asked item", status == 200 and payload["ask"] == "", payload)
    row = board().item("a1")
    def readers():
        return (ui_render.open_ask(row) == "" and ui_render.open_options(row) == [] and ui_render.open_ask(row, "member-b") == "" and ui_render.open_options(row, "member-b") == []
                and QUESTION in ui_render.open_ask(row, "member-a") and [o["label"] for o in ui_render.open_options(row, "member-a")] == [OPT_B, OPT_NO])
    try: ok_ = readers()
    except Exception as e: ok_ = repr(e)      # a reader that takes no viewer cannot tell the members apart
    check("open_ask and open_options: nothing for no viewer, nothing for the other member, the question for the asked member", ok_ is True, ok_)
    signed_out = board().item_html("a1", answer=None)
    check("a signed-out item page draws no consent question and no answers", QUESTION not in text_of(signed_out) and OPT_B not in signed_out, text_of(signed_out)[:600])
    pa_, pb_ = get("/items/a1", ADA), get("/items/a1", BEA)
    check("the asked member's page draws the question and the two answers; the other member's page draws neither",
          QUESTION in text_of(pa_) and OPT_B in pa_ and OPT_NO in pa_ and QUESTION not in text_of(pb_) and OPT_B not in pb_, text_of(pb_)[:600])
    A, B = get("/", ADA), get("/", BEA)
    check("Home: the asked member's row draws the question and the form; the other member's Home holds neither", QUESTION in text_of(A) and OPT_B in A and QUESTION not in text_of(B) and OPT_B not in B, text_of(B)[:600])

    # ---- 2. the answer frame
    r1 = board().item("a1")
    st_a, what_a = frame.state_of(board(), r1, "tok", "", None, member="member-a")
    st_b, what_b = frame.state_of(board(), r1, "tok", "", None, member="member-b")
    check("frame: the asked member's frame is open with the question and the answers", st_a == "open" and QUESTION in text_of(what_a[0]) and OPT_B in what_a[1], (st_a, st_b))
    check("frame: the other member's frame is closed, with nothing of the question", st_b == "closed" and what_b is None, (st_b, what_b))
    ref = ui_render.question_ref(r1)
    for who_, st_ in (("member-b", "closed"),):
        st2, _ = frame.state_of(board(), r1, "tok", ref, 0.0, member=who_)
        check("frame: a refresh of the other member's frame stays closed (never reads the question as open)", st2 == st_, st2)
    st_r, _ = frame.state_of(board(), r1, "tok", ref, 0.0, member="member-a")
    check("frame: a refresh of the asked member's frame reads the same question as open", st_r == "open", st_r)

    # ---- 3. a record that names another item is not answered
    d = rd(2); d["metadata"]["consent"] = {**d["metadata"]["consent"], "item": "99"}; wr(2, d); board_home._board_home_drop()
    was = json.dumps(rd(2), sort_keys=True)
    r = post(2, ADA, choice=OPT_B)
    check("a consent record naming another item is not answered: stale, nothing written", code(r) == "stale" and json.dumps(rd(2), sort_keys=True) == was and consent(2)["state"] == "asked", (code(r), consent(2)))

    # ---- 4. the answer record carries the question; the frame and the History read it
    r = post(1, ADA, choice=OPT_B)
    rec = meta(1).get("answers", [{}])[-1]
    check("B: the answer is recorded with the question it answered", code(r) == "decision" and rec.get("kind") == "decision" and QUESTION in str(rec.get("ask") or "") and rec.get("choice") == OPT_B and consent(1)["state"] == "B", (code(r), rec))
    r1b = board().item("a1")
    st_ans, what_ans = frame.state_of(board(), r1b, "tok", ref, 0.0, member="member-a")
    body = frame.item_body(board(), r1b, st_ans, what_ans) if st_ans == "answered" else ""
    check("frame: after the pick the member's frame reads answered, and draws the question and the pick", st_ans == "answered" and QUESTION in text_of(body) and OPT_B in text_of(body), (st_ans, body[:400]))
    check("frame: last_answer is the consent answer, with its question", (frame.last_answer(r1b) or {}).get("ask", "") != "", frame.last_answer(r1b))

    # ---- 5. the string table
    try:
        from stackshot.web import consent_words as CW
    except ImportError as e:
        CW = None; check("the string table holds the consent question (web/consent_words.py)", False, repr(e))
    if CW is not None:
        for anchor, src in ((GM, "the mail thread"), ("drive:abcdef", "the Drive file"), ("github:acme/widgets#7", "the repo notifications"), ("slack:C1", "the Slack direct message")):
            rec_ = CS.new_record("a9", "member-a", anchor, "a reply with the signed document")
            with _i18n.use("en"):
                check(f"English: the string table says what the record keeps ({src})", rec_["source"] == src and CW.ask_line(rec_) == CS.ask_line(rec_), (CW.ask_line(rec_), CS.ask_line(rec_)))
        with _i18n.use("en"):
            opts = CW.options()
            check("English: the two answers' labels are the identity a form posts and their drawn text", [(o["label"], o["shown"]) for o in opts] == [(CS.LABEL_B, CS.LABEL_B), (CS.LABEL_NO, CS.LABEL_NO)] and all(o["line"] == o["shown_line"] for o in opts), opts)
        _cfg.CFG["ui"] = {**(_cfg.CFG.get("ui") or {}), "locale_dir": str(T / "locale")}
        with _i18n.use("ko"):
            ko = board().home_ask(board().item("a3"), "tok", "member-a")
            q_ko, form_ko = ko
            check("second language: the question draws in it (the source, the recommendation and the stakes)", "[x:" in q_ko and "[x:the mail thread]" in q_ko and QUESTION not in q_ko, q_ko)
            check("second language: the cards draw their text in it and still post the English label", "[x:I check by hand]" in form_ko and "[x:Decline]" in form_ko and f'value="{OPT_B}"' in form_ko and f'value="{OPT_NO}"' in form_ko, form_ko[:1500])
            page_ko = board().item_html("a3", answer={"action": "/items/a3/answer", "token": "tok", "member": "member-a"})
            check("second language: the item page draws the question and the answers in it", "[x:" in page_ko and OPT_B + "<" not in page_ko.replace("[x:" + OPT_B + "]", ""), text_of(page_ko)[:900])
        r = post(3, ADA, choice=OPT_NO)
        check("an answer posted from a page in the second language is the English label and is taken", code(r) == "decision" and consent(3)["state"] == "declined", (code(r), consent(3)))

print(f"\n{len(ran) - len(fails)}/{len(ran)} checks passed")
sys.exit(1 if fails else 0)
