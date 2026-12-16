"""Scenario test for `POST /client/answer` (web/client_answer.py): the sala app's tap on a decision card, recorded as the owner's answer through the board's own answer path, and for the `ask_ref` field of `GET /client/items/{key}`
that a card sends back as `ref`. A temporary config and fixture store, the routes through Starlette's test client; no live store, no network.

Covers: a picked option is recorded as the owner's answer (`via` app, no `by`) and read back through `GET /client/answer`; free text on a question; no choice and no text is 400, a key that is missing or no id 400, a field that is no text 400; an item that does not exist
is 404; a question that changed after the card was drawn is 409 `stale` (with words too: nothing is kept) and the item file is untouched by a stale pick; a second tap after the answer gets the code the page's form gets for the same second tap;
a machine that is not in `[client] answer_machines` (and every machine while the list is empty) is 403 and nothing is written; a board of several members refuses the verb with 403; a body over the answer form's limit is 413; no token is 401;
every call that names a machine is one send line with `source` client, the machine, the item, the status and the code, and none holds a word of the answer; `ask_ref` is in the item read, equals the page's own question reference and changes when the ask does.

    tests/run-suite client_answer  → exit 0 / 1"""
import hashlib, json, logging, os, pathlib, re, subprocess, sys, time
SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _scratch, _instance
sys.path.insert(0, STACK)
tmp = _scratch.mkdtemp(prefix="clientanswer-"); T = pathlib.Path(tmp)
BOARD = "https://board.example.org"
ADA = "member-a@example.org"
BEA = "member-b@example.org"
TOKENS = {"alpha": "a" * 40, "beta": "b" * 40}
toml = _instance.apply(_instance.base_toml())
toml = toml.replace('session_links = "~/.local/state/salamander/fleet"', 'session_links = ""', 1); assert 'session_links = ""' in toml
for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"),
                 ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"), ("project_touch", f"{tmp}/touch"), ("rules", f"{tmp}/RULES.md"), ("timezone", "Asia/Dubai")):
    toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
toml = _instance.set_person(toml, "member-a")
for pat, rep in ((r'(?m)^prefixes = .*$', 'prefixes = ["[work] "]'), (r'(?m)^board_url = "[^"]*"', f'board_url = "{BOARD}"'), (r'(?m)^base_url = "[^"]*"', f'base_url = "{BOARD}"'),
                 (r'(?m)^emails = \[[^\]]*\]', f'emails = ["{ADA}"]'), (r'(?m)^ui_open = true', 'ui_open = false'), (r'(?m)^panel = true', 'panel = false'),
                 (r'(?m)^answer_machines = \[\]', 'answer_machines = ["alpha"]')):
    toml, n = re.subn(pat, rep, toml); assert n == 1, pat
(T / "stackshot.toml").write_text(toml, encoding="utf-8")
(T / "RULES.md").write_text("# rules\n\n" + "- a rule the connector serves, long enough to count as a rulebook.\n" * 20, encoding="utf-8")
os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off", STACKSHOT_FLEET_DIR=f"{tmp}/fleet"); os.environ.pop("STACKSHOT_URL", None)
for d in ("store/a", "fleet/a", "state/anchors", "brain/projects", "secrets", "touch"): (T / d).mkdir(parents=True)
(T / "secrets/clients.json").write_text(json.dumps({m: {"sha256": hashlib.sha256(t.encode()).hexdigest(), "created": "2026-01-01T00:00:00"} for m, t in TOKENS.items()}))
now = time.time()
(T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "box-a", "claude": "1.0.0"}))
(T / "fleet/a/sessions.json").write_text("{}")
(T / "store/projects.json").write_text(json.dumps({"pages": {"projects/alpha": {"title": "Alpha", "name": "Alpha", "org": "work", "tags": [], "type": "project", "session": "alpha-main",
    "status": "active", "board": [], "board_open": 0}}}))
(T / "brain/projects/alpha.md").write_text("---\ntitle: Alpha\n---\n\n# Alpha\n")
ASK = "Decide: ship ZEBRAWORD on Friday · Recommend: yes · Stakes: low · By: Fri"
ASK2 = "Decide: ship GIRAFFEWORD on Monday instead · Recommend: no · Stakes: low · By: Mon"
OPTS = [{"label": "Ship it", "line": "Ship on Friday.", "recommended": True}, {"label": "Hold it", "line": "Wait a week.", "recommended": False}]


def item(i, **meta):
    (T / f"store/a/{i}.json").write_text(json.dumps({"id": str(i), "subject": f"[work] item a{i}", "description": "- A fixture item.", "status": "open",
                                                     "updated": now - 3600, "state_updated": now - 3600, "confirmed": now - 3600,
                                                     "metadata": {"owner": "alpha-main", "project": "projects/alpha", "mover": "member-a", "then": "alpha-main", **meta}}))


for i in range(1, 10): item(i, needs=["decision"], ask=ASK, options=OPTS)
(T / "store/next-id").write_text("40"); (T / "store/anchors.json").write_text("{}")
git = lambda *a: subprocess.run(["git", "-C", f"{tmp}/store", "-c", "user.name=t", "-c", "user.email=t@example.invalid", *a], check=True, capture_output=True)
git("init", "-q"); git("add", "-A"); git("commit", "-q", "-m", "fixture")
logging.disable(logging.INFO)
fails, ran = [], []


def check(name, cond, got=None):
    ran.append(name)
    if not cond:
        fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:700]}" if got is not None else ""), flush=True)


def rd(i): return json.loads((T / f"store/a/{i}.json").read_text(encoding="utf-8"))
def raw(i): return (T / f"store/a/{i}.json").read_bytes()
def answers(i): return rd(i)["metadata"].get("answers") or []


from stackshot.web import server
from stackshot.core import config as _cfg
from stackshot.github import ghsync as _gh
from stackshot.service import telling
from stackshot.web import answers as _web_answers
from stackshot.web import page_debts as _web_page_debts
from stackshot.web import publish as _web_publish
from stackshot.web.auth import signin as _signin
from stackshot.web.tools import anchors as _wt_anchors, route as _wt_route
_web_publish._publish = _wt_anchors._publish = _wt_route._publish = lambda: None
_web_page_debts._owing_note = lambda debtor: ""
for n in ("tell_woken", "tell_kind", "tell_own_move"): setattr(telling, n, lambda *a, **k: None)
telling.gate_result = lambda: ("", "")
telling.tell_comment = lambda *a, **k: []

from starlette.testclient import TestClient

HA, HB = ({"Authorization": "Bearer " + TOKENS[m]} for m in ("alpha", "beta"))
COOKIE = _signin._ui_sign(json.dumps({"email": ADA, "exp": time.time() + 3600}))
SECRETS = ("ZEBRAWORD-FREE-TEXT", "WALRUSWORD-NOTE", "OTTERWORD-LONG")


def sends():
    out = []
    for p in sorted((T / "state/requests").glob("requests-*.jsonl")):
        out += [r for r in (json.loads(x) for x in p.read_text(encoding="utf-8").splitlines() if x.strip()) if r.get("kind") == "send" and r.get("source") == "client"]
    return out


with TestClient(server.mcp.http_app(), base_url=BOARD, raise_server_exceptions=False) as c:
    shown = lambda i: _gh.shown(f"a{i}")

    def call(i_or_key, headers=HA, expect_line=True, **fields):
        key = shown(i_or_key) if isinstance(i_or_key, int) else i_or_key
        body = {k: v for k, v in {"key": key, **fields}.items() if v is not None}
        before = len(sends())
        r = c.post("/client/answer", json=body, headers=headers)
        added = sends()[before:]
        check(f"one line for the call {key!r} {fields.get('choice', '')!r} → {r.status_code}", len(added) == (1 if expect_line else 0), added)
        return r, (added[0] if added else {})

    def ref_of(i): return c.get(f"/client/items/{shown(i)}", headers=HA).json()["ask_ref"]

    # ---- 1. the item read carries the ask reference
    r = c.get(f"/client/items/{shown(1)}", headers=HA); d = r.json()
    check("the item read carries ask_ref, the page's own question reference", r.status_code == 200 and d.get("ask_ref") and d["ask_ref"] == _web_answers._question_ref(rd(1) | {"gid": "a1"}), d)
    ref1 = d["ask_ref"]
    item(8, needs=["decision"], ask=ASK2, options=OPTS)
    check("ask_ref changes when the ask does", ref_of(8) != ref1 and ref_of(1) == ref1, (ref_of(8), ref1))
    item(8, needs=["decision"], ask=ASK, options=OPTS + [{"label": "Park it", "line": "Later.", "recommended": False}])
    check("ask_ref changes when the options do", ref_of(8) not in (ref1,), ref_of(8))
    item(8, needs=["decision"], ask=ASK, options=OPTS)
    check("…and is the same again for the same question", ref_of(8) == ref1, ref_of(8))

    # ---- 2. a picked option
    r, line = call(1, choice="Ship it", text="", ref=ref1)
    last = (answers(1) or [{}])[-1]
    check("a pick is 200 decision", r.status_code == 200 and r.json() == {"sent": "decision"}, (r.status_code, r.text))
    check("…recorded as the owner's answer: the option, via app, no `by` for the first member", last.get("kind") == "decision" and last.get("choice") == "Ship it" and last.get("via") == "app" and "by" not in last, last)
    rr = c.get("/client/answer", params={"key": shown(1)}, headers=HA)
    check("…and read back through GET /client/answer", rr.status_code == 200 and rr.text.split("\t")[:2] == ["decision", "Ship it"], rr.text)
    check("…the line holds the machine, the item, the status and the code", line.get("caller") == "alpha" and line.get("item") == shown(1) and line.get("status") == 200 and line.get("code") == "decision" and line.get("ok") is True, line)

    # ---- 3. free text
    r, line = call(2, choice="", text="ZEBRAWORD-FREE-TEXT", ref=_web_answers._question_ref(rd(2)))
    last = (answers(2) or [{}])[-1]
    check("free text on a question is 200 decision with the words", r.status_code == 200 and r.json() == {"sent": "decision"} and last.get("text") == "ZEBRAWORD-FREE-TEXT" and last.get("via") == "app", (r.text, last))
    rr = c.get("/client/answer", params={"key": shown(2)}, headers=HA)
    check("…read back with the text", rr.text.split("\t")[0] == "decision" and rr.text.split("\t")[2] == "ZEBRAWORD-FREE-TEXT", rr.text)

    # ---- 4. refusals of the body
    snap = {i: raw(i) for i in range(3, 10)}
    r, _ = call(3, choice="", text="", ref=ref1); check("no choice and no text is 400", r.status_code == 400, (r.status_code, r.text))
    r, _ = call(3, choice="  ", text=" \n ", ref=ref1); check("blanks only is 400", r.status_code == 400, r.status_code)
    r, _ = call(None, choice="Ship it"); check("a missing key is 400", r.status_code == 400, r.status_code)
    r, _ = call("a b c", choice="Ship it"); check("a key with a space is 400", r.status_code == 400, r.status_code)
    r, _ = call(3, choice=5); check("a choice that is no text is 400", r.status_code == 400, r.status_code)
    r, _ = call("a99999", choice="Ship it", ref=ref1); check("no such item is 404", r.status_code == 404, (r.status_code, r.text))
    r, _ = call("nonsense", choice="Ship it", ref=ref1); check("a key that names nothing is 404", r.status_code == 404, r.status_code)
    r0 = c.post("/client/answer", content=b"[1]", headers={**HA, "Content-Type": "application/json"})
    check("a body that is no object is 400", r0.status_code == 400, r0.status_code)
    check("…none of those wrote an item", all(raw(i) == snap[i] for i in snap))

    # ---- 5. a changed ask
    stale_ref = ref_of(3)
    item(3, needs=["decision"], ask=ASK2, options=OPTS)
    was = raw(3)
    r, line = call(3, choice="Ship it", text="", ref=stale_ref)
    check("a pick on a changed ask is 409 stale", r.status_code == 409 and r.json().get("sent") == "stale", (r.status_code, r.text))
    check("…and the item file is untouched", raw(3) == was and not answers(3))
    check("…its line says 409 stale", line.get("status") == 409 and line.get("code") == "stale" and line.get("ok") is False, line)
    r, line = call(3, choice="Ship it", text="WALRUSWORD-NOTE", ref=stale_ref)
    check("…with words it is 409 stale too, and the words are not kept: a refusal writes nothing", r.status_code == 409 and r.json().get("sent") == "stale" and raw(3) == was, (r.text, answers(3)))
    r, _ = call(3, choice="", text="WALRUSWORD-ONLY", ref=stale_ref)
    check("…words alone on a changed ask: 409 stale, nothing written", r.status_code == 409 and raw(3) == was, (r.text, answers(3)))
    r, _ = call(3, choice="Ship it", text="")
    check("a call with no ref is 400 and writes nothing (an answer says which question it answers)", r.status_code == 400 and raw(3) == was, (r.status_code, r.text))
    r, _ = call(3, choice="Approve", text="", ref=ref_of(3))
    check("a label the item does not offer is 400, the offered labels in the error, nothing written", r.status_code == 400 and "Ship it" in r.json().get("options", []) and raw(3) == was, (r.status_code, r.text))
    r, _ = call(3, choice="Approve", text="BADOPTION-NOTE", ref=ref_of(3))
    check("…with words beside it too: no note is kept", r.status_code == 400 and raw(3) == was, (r.status_code, r.text))
    item(11, needs=["decision"], ask=ASK, options=OPTS); d11 = rd(11); d11["status"] = "completed"; (T / "store/a/11.json").write_text(json.dumps(d11)); item(12)
    w11, w12 = raw(11), raw(12)
    r, _ = call(11, choice="", text="CLOSED-NOTE", ref=ref1)
    check("words on a closed item: 409 closed, nothing written", r.status_code == 409 and r.json().get("sent") == "closed" and raw(11) == w11, (r.status_code, r.text))
    r, _ = call(12, choice="", text="NOASK-NOTE", ref=ref1)
    check("words on an item that asks no decision: 409, nothing written", r.status_code == 409 and r.json().get("sent") == "asksnothing" and raw(12) == w12, (r.status_code, r.text))
    check("…and still asks the question", rd(3)["metadata"].get("needs") == ["decision"], rd(3)["metadata"].get("needs"))

    # ---- 6. a second tap behaves as the page's form does
    ref4 = ref_of(4)
    r1, _ = call(4, choice="Ship it", text="", ref=ref4)
    r2, _ = call(4, choice="Ship it", text="", ref=ref4)
    c.cookies.clear(); c.cookies.set(_signin._UI_COOKIE, COOKIE)
    def page(i, **data):
        return c.post(f"/items/a{i}/answer", data={"token": _web_answers._answer_token(ADA, f"a{i}"), "act": "answer", **data}, headers={"Origin": BOARD, "Accept": "application/json"}, follow_redirects=False)
    ref5 = ref_of(5)
    p1, p2 = page(5, choice="Ship it", ref=ref5), page(5, choice="Ship it", ref=ref5)
    check("the first tap is the page's first tap", r1.json() == p1.json() == {"sent": "decision"}, (r1.text, p1.text))
    check("a second tap on the same ask is refused as the page's form refuses it (409 here, stale there), nothing added", r2.status_code == 409 and p2.json()["sent"] == "stale" and r2.json()["sent"] == "asksnothing",
          (r2.status_code, r2.text, p2.text))
    check("…and the second tap added no second decision", len([a for a in answers(4) if a.get("kind") == "decision"]) == len([a for a in answers(5) if a.get("kind") == "decision"]) == 1, (answers(4), answers(5)))

    # ---- 7. who may call
    snap = {i: raw(i) for i in range(6, 10)}
    n_before = len(sends())
    r, line = call(6, headers=HB, choice="Ship it", ref=ref1)
    check("a machine that is not on the list is 403 with a plain sentence", r.status_code == 403 and "answer_machines" in r.json()["error"], (r.status_code, r.text))
    check("…nothing is written, and its line names the machine and no item", raw(6) == snap[6] and line.get("caller") == "beta" and line.get("code") == "refused" and "item" not in line, line)
    r = c.post("/client/answer", json={"key": shown(6), "choice": "Ship it"})
    check("no token is 401 and is no line", r.status_code == 401 and len(sends()) == n_before + 1, r.status_code)
    saved = list(_cfg.CFG["client"].get("answer_machines") or [])
    _cfg.CFG["client"]["answer_machines"] = []
    r, _ = call(6, choice="Ship it", ref=ref1)
    check("with the list empty no machine may", r.status_code == 403 and raw(6) == snap[6], r.status_code)
    _cfg.CFG["client"].pop("answer_machines", None)
    r, _ = call(6, choice="Ship it", ref=ref1)
    check("with the key absent no machine may", r.status_code == 403 and raw(6) == snap[6], r.status_code)
    _cfg.CFG["client"]["answer_machines"] = saved
    _cfg.CFG["members"] = [{"name": "member-a", "emails": [ADA]}, {"name": "member-b", "emails": [BEA]}]
    r, line = call(6, choice="Ship it", ref=ref1)
    check("a board of several members refuses the verb, 403, nothing written", r.status_code == 403 and "several members" in r.json()["error"] and raw(6) == snap[6], (r.status_code, r.text))
    _cfg.CFG["members"] = [{"name": "member-a", "emails": [ADA]}]

    # ---- 8. a body over the limit
    was7 = raw(7)
    r, line = call(7, choice="", text="OTTERWORD-LONG" * 5000, ref=ref1)
    check("a body over the answer form's limit is 413, nothing written", r.status_code == 413 and raw(7) == was7, r.status_code)
    check("…and its line is the 413", line.get("status") == 413 and line.get("code") == "toolong", line)

    # ---- 9. the log never holds a word of an answer
    text = "".join(p.read_text(encoding="utf-8") for p in (T / "state/requests").glob("requests-*.jsonl"))
    check("no answer text is in any log line", not any(s in text for s in SECRETS) and "Ship it" not in "".join(json.dumps(x) for x in sends()), [s for s in SECRETS if s in text])
    check("every line of the verb is a client send line with a status and a code", sends() and all(x.get("caller") in ("alpha", "beta") and x.get("status") and x.get("code") for x in sends()), sends()[:2])

print(("ok" if not fails else "FAILED") + f": client answer scenario, {len(ran)} checks" + (f", {len(fails)} failed" if fails else "")); sys.stdout.flush()
os._exit(1 if fails else 0)
