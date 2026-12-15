"""Scenario test for consent state A (stage 4a: model/consent.py `offer`, model/consent_step.py LABEL_A, service/consent_ask.py settle, service/consent_cross.py ACTIVE, service/consent_list.py,
`GET /client/consents`, client.py `get consents`) — made-up data, a temp folder, the routes through Starlette's test client and the client script in process, no live store, no network.

A shared board of two members; member-a has a personal board, member-b has none.

  * the record: an optional `offer` marker (A only); a record without it is read and hashed as it always was, one with it hashes differently; A can be answered only where the record offers it;
  * the ask: an item that waits on a mail thread asks member-a to pick A, B or Decline, and member-b to pick B or Decline with the ask saying it is the only way; the answer A writes state A, ticks the
    step and leaves the wait; A is refused where the record does not offer it; a close ends A as it ends B;
  * a verdict crosses in state A as it does in B;
  * `GET /client/consents?member=` lists only the open state-A items of that member (item, anchor, condition, member, source: no text), `[]` while `[consent] enforce_from` is unset and for a member
    with no personal board, 400 with no member, 401 with no token; `client.py get consents <member>` prints it;
  * with `[consent] enforce_from` unset nothing is asked and nothing is offered.

    tests/run-suite consent_state_a  → exit 0 / 1"""
import json, logging, os, pathlib, re, subprocess, sys, time

SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _scratch, _instance
sys.path.insert(0, STACK)
tmp = _scratch.mkdtemp(prefix="consent-a-"); T = pathlib.Path(tmp)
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
(T / "fleet/a/sessions.json").write_text(json.dumps({OWNER_S: {"name": "alpha-build", "machine": "a", "seen": now}, AGENT: {"name": "alpha-main", "machine": "a", "seen": now},
    "00000000-0000-4000-8000-0000000000a1": {"name": "member-a", "machine": "a", "seen": now}, "00000000-0000-4000-8000-0000000000a2": {"name": "agent-a", "machine": "a", "seen": now}}))      # the member and their agent run on box-a: a verdict is taken only from a session on the machine of the token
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



GM = "gmail:0123456789abcdef"
def waits(i, anchor=GM, **meta):
    base = dict(wait_kind="anchor", wait_anchor=anchor, wait_event="a reply with the signed document", ask_by="2099-01-01", mover="alpha-main", needs=[], next="alpha-main: wait for the partner's reply")
    base.update(meta)
    item(i, **base)
    d = json.loads((T / f"store/a/{i}.json").read_text()); d["created"] = now
    (T / f"store/a/{i}.json").write_text(json.dumps(d))


def with_consent(i, c, status="open"):
    d = json.loads((T / f"store/a/{i}.json").read_text()); d["metadata"]["consent"] = c; d["status"] = status
    (T / f"store/a/{i}.json").write_text(json.dumps(d))


def rec(i, state="A", member="member-a", item_=None, **more):
    return {"source": "the mail thread", "condition": "a reply", "item": item_ or f"a{i}", "member": member, "state": state, "may_cross": "none", **more}


for i in (1, 2, 3, 5, 6): waits(i)                               # 1: asked while unset; 2, 3: member-a, asked; 5: member-a, B; 6: member-a, closed with A
waits(4, mover="member-b")                                       # member-b has no personal board
waits(7)                                                         # a record that does not offer A
for i in (8, 9, 10, 11, 12, 13, 14): waits(i)
with_consent(7, rec(7, "asked"))                                 # asked, no offer
with_consent(8, rec(8, "A", offer="A"))                          # listed
with_consent(9, rec(9, "A", offer="A"), status="completed")      # closed
with_consent(10, rec(10, "A", item_="a8", offer="A"))            # names another item
with_consent(11, rec(11, "A", member="member-b", offer="A"))     # member-b: no personal board
with_consent(12, rec(12, "B"))                                   # B
with_consent(13, rec(13, "A", offer="A"))                        # listed, a second one
with_consent(14, rec(14, "A", offer="A"))                        # listed until a verdict marks its wait arrived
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
from stackshot.model import steps as _steps
from stackshot.model import model as M
from stackshot.model import consent as K
from stackshot.model import consent_step as CS
from stackshot.model import ask_ref
from stackshot.service import answer_handover
from stackshot.service import consent_cross
from stackshot.service import telling
from stackshot.web import answers as _web_answers
from stackshot.web import board_home
from stackshot.web import publish as _web_publish
from stackshot.web import page_debts as _web_page_debts
from stackshot.web.tools import anchors as _wt_anchors, route as _wt_route, update as _wt_update
from stackshot.web.auth import signin as _signin
from stackshot.fleet import client

_web_publish._publish = _wt_anchors._publish = _wt_route._publish = lambda: None
_web_page_debts._owing_note = lambda debtor: ""
told = []
telling.tell_woken = lambda gid, owner, note, tag="wake": told.append(gid)
telling.tell_kind = lambda kind, gid, owner, note, tag="wake": None
telling.tell_own_move = lambda gid, owner, note, **k: told.append(gid)
telling.gate_result = lambda: ("", "")
telling.tell_comment = lambda *a, **k: []
_cfg.CFG["members"] = [{"name": "member-a", "emails": [ADA], "agents": ["agent-a"], "personal_board": "personal-a"}, {"name": "member-b", "aliases": ["MB"], "emails": [BEA]}]

from starlette.testclient import TestClient

COOKIE = {e: _signin._ui_sign(json.dumps({"email": e, "exp": time.time() + 3600})) for e in (ADA, BEA)}
TOK = open(client.mint("box-a")).read().strip()
H = {"Authorization": "Bearer " + TOK}


def meta(i): return rd(i)["metadata"]
def consent(i): return K.of(meta(i))
def steps_of(i, who): return [(_steps.first_line(x["text"]), x["status"]) for x in _steps.view(meta(i)) if x["text"].startswith(who + ":")]
def waiting(i): return M.derive({**rd(i), "gid": f"a{i}"}).state == M.WAITING
def code(r): return re.search(r"[?&]sent=([a-z]+)", r.headers.get("location", "")).group(1) if "sent=" in r.headers.get("location", "") else f"{r.status_code} {r.text[:200]}"
def upd(i, sender="alpha-build", **kw):
    out = _wt_update.stackshot_update(f"a{i}", sender=sender, **kw)
    board_home._board_home_drop()
    return out
def text_of(page): return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", page))


# ---- 1. the record: the offer marker
C0 = rec(1, "asked")
META0 = {"needs": ["decision"], "ask": "Decide: x", "options": []}
check("record: an offer of A is a whole record and keeps the marker; the state A is a state", K.parse({**C0, "offer": "A"})[0] == {**C0, "offer": "A"} and "A" in K.STATES and not K.faults({**rec(1, "A"), "offer": "A"}))
check("record: an offer that is not A is refused, and a record without one has none", K.faults({**C0, "offer": "B"}) and "offer" not in K.parse(C0)[0], K.faults({**C0, "offer": "B"}))
check("record: another extra field is still refused", K.faults({**C0, "text": "x"}) != [], "")
check("reference: a record without the offer keeps the reference it had, one with it has another", ask_ref.ref_of({**META0, "consent": C0}, "") == ask_ref.ref_of({**META0, "consent": dict(C0)}, "") != ask_ref.ref_of({**META0, "consent": {**C0, "offer": "A"}}, ""))
check("reference: the part has no marker without an offer and the marker last with one", K.ref_part({"consent": C0}) == [C0[k] for k in K.FIELDS] and K.ref_part({"consent": {**C0, "offer": "A"}})[-1] == "A", K.ref_part({"consent": C0}))
check("step: A is an answer only where the record offers it", CS.answer({"consent": dict(C0)}, CS.LABEL_A, "member-a", 1.0) == "" and CS.answer({"consent": {**C0, "offer": "A"}}, CS.LABEL_A, "member-a", 1.0) == "A")
check("step: the words of A", K.state_words(rec(1, "A")) == "member-a's personal board watches the mail thread", K.state_words(rec(1, "A")))

# ---- 2. enforce_from unset: nothing is asked, nothing is offered, nothing is listed
upd(1, description="- Goal: a note")
check("unset: a save asks nobody and offers nothing", consent(1) is None, meta(1))
_cfg.CFG["consent"] = {"enforce_from": "2026-12-10"}
_cfg.CFG["board"] = {**(_cfg.CFG.get("board") or {}), "kind": "shared"}

# ---- 3. the ask: A offered to a member with a personal board, B only to one without
upd(2, description="- Goal: a note"); upd(3, description="- Goal: a note"); upd(4, description="- Goal: a note")
check("ask: member-a (a personal board) is asked with the offer of A", consent(2)["state"] == "asked" and consent(2).get("offer") == "A" and consent(2)["member"] == "member-a", consent(2))
check("ask: member-b (none) is asked with no offer", consent(4)["state"] == "asked" and "offer" not in consent(4) and consent(4)["member"] == "member-b", consent(4))
check("ask: the wait stays on both", waiting(2) and waiting(4))
check("ask: the English ask names the personal board when offered and says B is the only way when not", "your personal board watches" in CS.ask_line(consent(2)) and "only way" in CS.ask_line(consent(4)) and "personal board" not in CS.ask_line(consent(4)).replace("you have no personal board", ""), (CS.ask_line(consent(2)), CS.ask_line(consent(4))))
check("ask: a closed set of two or three answers", [o for o in CS.LABELS] == [CS.LABEL_A, CS.LABEL_B, CS.LABEL_NO] and CS.LABELS[CS.LABEL_A] == "A")

with TestClient(server.mcp.http_app(), base_url=BOARD, raise_server_exceptions=False) as c:
    def get(path, person):
        c.cookies.clear(); c.cookies.set(_signin._UI_COOKIE, COOKIE[person])
        return c.get(path, follow_redirects=False).text
    def post(i, person, **data):
        c.cookies.clear(); c.cookies.set(_signin._UI_COOKIE, COOKIE[person])
        return c.post(f"/items/a{i}/answer", data={"token": _web_answers._answer_token(person, f"a{i}"), **data}, headers={"Origin": BOARD}, follow_redirects=False)
    pa, pb = text_of(get("/items/a2", ADA)), text_of(get("/items/a4", BEA))
    check("page: member-a's question offers A, B and Decline", "My personal board watches" in pa and "I check by hand" in pa and "Decline" in pa, pa[:600])
    check("page: member-b's question offers B and Decline, says it is the only way, and has no A", "My personal board watches" not in pb and "I check by hand" in pb and "Decline" in pb and "it is the only way" in pb, pb[:600])

    # ---- 4. the answer
    ans4, file4 = meta(4).get("answers"), rd(4)
    r = post(4, BEA, choice="My personal board watches")
    check("answer A where it is not offered is refused as stale: no answer record, no write, the state stays asked", code(r) == "stale" and meta(4).get("answers") == ans4 and rd(4) == file4 and consent(4)["state"] == "asked", (code(r), consent(4), meta(4).get("answers")))
    r = post(2, BEA, choice="My personal board watches")
    check("another member's A writes nothing", consent(2)["state"] == "asked", (code(r), consent(2)))
    r = post(2, ADA, choice="My personal board watches")
    c2 = consent(2)
    check("A: state A, nothing may cross but the verdict, the offer stays on the record", code(r) == "decision" and c2["state"] == "A" and c2["may_cross"] == "none" and c2.get("offer") == "A", (code(r), c2))
    check("A: the step is ticked and the item keeps waiting", steps_of(2, "member-a") and all(st == "done" for _l, st in steps_of(2, "member-a")) and waiting(2) and "consent_step" not in meta(2), (steps_of(2, "member-a"), meta(2)))
    check("A: the answer is kept as the member's own", meta(2)["answers"][-1]["choice"] == "My personal board watches", meta(2).get("answers"))
    check("A: the item page says it", "member-a's personal board watches the mail thread" in text_of(get("/items/a2", ADA)))
    r = post(2, ADA, choice="Decline")
    check("a second answer to a settled step writes nothing", consent(2)["state"] == "A", consent(2))
    upd(5, description="- Goal: a note"); r = post(5, ADA, choice="I check by hand")
    check("B still works where A is offered", code(r) == "decision" and consent(5)["state"] == "B" and consent(5).get("offer") == "A", (code(r), consent(5)))

    # ---- 5. a verdict crosses in state A
    def send(b, hdr=H):
        r = c.post("/client/consent-verdict", json=b, headers=hdr)
        board_home._board_home_drop()
        return r.status_code, r.json()
    keep14 = consent(14)
    st, d = send({"item": "a14", "consent": "a14", "verdict": "flag", "sender": "member-a"})
    check("verdict: a flag crosses in state A and the wait has arrived", st == 200 and meta(14).get("wait_kind") != "anchor", (st, d, meta(14)))
    check("verdict: the consent record is as it was", consent(14) == keep14, consent(14))
    st, d = send({"item": "a7", "consent": "a7", "verdict": "flag", "sender": "member-a"})
    check("verdict: an asked consent still refuses", st == 400 and "not given" in str(d), (st, d))

    # ---- 6. the close ends A
    upd(6, description="- Goal: a note"); post(6, ADA, choice="My personal board watches")
    check("close: setup, 6 is in state A", consent(6)["state"] == "A", consent(6))
    upd(6, status="completed", outcome="done", reason="the reply came", outcome_text="- the reply came", dropped=[1])
    check("close: the state A ends as stopped", consent(6)["state"] == "stopped" and consent(6).get("offer") == "A", consent(6))

    # ---- 7. GET /client/consents
    def read(member=None, hdr=H, **q):
        p = {**({"member": member} if member is not None else {}), **q}
        r = c.get("/client/consents", params=p, headers=hdr)
        return r.status_code, (r.json() if r.headers.get("content-type", "").startswith("application/json") else r.text)
    st, d = read("member-a")
    got = sorted((r["item"], r["anchor"]) for r in d["consents"]) if st == 200 else d
    check("consents: member-a's open state-A items: the ones whose record names its own item, each with its anchor", st == 200 and got == [("a13", "gmail:0123456789abcdef"), ("a8", "gmail:0123456789abcdef")], (st, d))
    check("consents: a row is exactly item, anchor, condition, member, source and no text of the source", all(sorted(r) == ["anchor", "condition", "item", "member", "source"] and r["member"] == "member-a" and r["source"] == "the mail thread" and r["condition"] == "a reply" for r in d["consents"]) if st == 200 else False, d)
    check("consents: not the closed, B, asked, stopped, another-item, other-member ones, nor one whose wait has arrived", all(x not in {g[0] for g in got} for x in ("a9", "a10", "a11", "a12", "a7", "a2", "a5", "a6", "a14")) if st == 200 else False, got)
    check("consents: member-b has no personal board: []", read("member-b") == (200, {"consents": []}), read("member-b"))
    check("consents: an alias is read as the member", read("MB") == (200, {"consents": []}) and read("member-a")[1] == d, "")
    check("consents: a name that is no member: []", read("nobody") == (200, {"consents": []}))
    st2, d2 = read(); check("consents: no member: 400", st2 == 400, (st2, d2))
    st3, _ = read("member-a", hdr={}); check("consents: no token: 401", st3 == 401, st3)
    r4 = c.get("/client/consents", params={"key": "member-a"}, headers=H)
    check("consents: key= is read as the member (what the client script sends)", r4.status_code == 200 and r4.json() == d, r4.text[:200])
    before = {i: rd(i) for i in (8, 13)}
    read("member-a"); check("consents: a read changes nothing", all(rd(i) == before[i] for i in before))
    _cfg.CFG["consent"] = {}
    check("consents: enforce_from unset: []", read("member-a") == (200, {"consents": []}), read("member-a"))
    _cfg.CFG["consent"] = {"enforce_from": "2026-12-10"}
    _cfg.CFG["board"] = {**_cfg.CFG["board"], "kind": "personal"}
    both = _cfg.CFG["members"]; _cfg.CFG["members"] = both[:1]      # a personal board is one person's: with two members it reads as shared
    check("consents: a personal board: []", read("member-a") == (200, {"consents": []}), read("member-a"))
    _cfg.CFG["members"] = both
    _cfg.CFG["board"] = {**_cfg.CFG["board"], "kind": "shared"}
    _cfg.CFG["members"][0] = {**_cfg.CFG["members"][0], "personal_board": ""}
    check("consents: a member with no personal board: []", read("member-a") == (200, {"consents": []}), read("member-a"))
    _cfg.CFG["members"][0] = {**_cfg.CFG["members"][0], "personal_board": "personal-a"}

    # ---- 8. the client script
    import contextlib, io
    def cli(*a):
        def fake_get(what, key="", timeout=10.0, **extra):
            r = c.get("/client/" + what, params={**({"key": key} if key else {}), **{k: v for k, v in extra.items() if v}}, headers=H)
            return r.status_code, r.text
        client.get = fake_get
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err): rc = client.main(["client.py", *a])
        return rc, out.getvalue(), err.getvalue()
    rc, out, err = cli("get", "consents", "member-a")
    check("client: get consents <member> prints the rows, exit 0", rc == 0 and json.loads(out) == d, (rc, out, err))
    rc, out, err = cli("get", "consents")
    check("client: get consents with no member prints the refusal, exit 1", rc == 1 and "[400]" in out, (rc, out, err))
    check("client: consents is a read, and the usage names it", "consents" in client.READS and "get consents <member>" in client._usage(), "")

print(f"\n{len(ran) - len(fails)}/{len(ran)} checks passed")
sys.exit(1 if fails else 0)
