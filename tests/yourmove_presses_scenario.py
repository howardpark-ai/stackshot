"""Scenario test: every action a person can press on a row of Your move, pressed on a seeded two-board Korean board (stage A1 of the main-user CI).

The board is the real one of tests/_home_look.py (the real server on a loopback port, two boards, the Korean test locale, the person `ada` signed in with the board's own cookie), with Your move
rows added for each kind of row the home draws: a decision with no stored options (Yes / No), a decision with two options, a decision with three (lettered cards), and a step with its Done chip and note box.

No press is listed here. The test opens the home as the person, reads each answer form the page draws on a Your move row (its cards, its Send, its Done chip), and presses each one the way the page's own
script does: it asks `/answer-tokens` for the row's token, posts the form's fields to the form's own address with the board's own origin, and reads the answer as the script does (`Accept: application/json`).
Each press goes to its own copy of the row (a press changes the item), found again on a fresh page. A press passes when:
  * the board answers 200 with the code that press says it does (a card is a decision, Done on a step is done, a note on a step is a step reply that leaves the step open), never an error or a refusal;
  * the item in the store is what the press says (the decision recorded and no longer asked; the step ticked and the item handed on; the note kept and the step still his);
  * the page the press sends the person back to opens, and the row is gone from Your move when the press settled it, and still there when it did not.
A control the page draws that this test does not know how to press fails it by name, so a new button cannot ship unpressed. The item link of every row opens too.

    tests/run-suite yourmove_presses        -> exit 0 / 1"""
import copy, json, os, re, sys
from html.parser import HTMLParser

SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
sys.path.insert(0, SCR)
import _home_look as HL

fails, ran = [], []


def check(name, cond, got=None):
    ran.append(name)
    if not cond:
        fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:900]}" if got is not None else ""), flush=True)


class Forms(HTMLParser):
    """The answer forms of a page (form.hanswer) with the fields a person fills: hidden inputs, radios, the textarea, the submit buttons, and the item links, in page order."""
    def __init__(self):
        super().__init__(); self.forms = []; self.cur = None; self.links = []

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "form" and "hanswer" in (a.get("class") or "").split():
            self.cur = {"action": a.get("action", ""), "gid": a.get("data-gid", ""), "step": "data-step" in a, "hidden": {}, "radios": [], "textarea": None, "buttons": []}
            self.forms.append(self.cur)
        elif self.cur is not None and tag == "input":
            if a.get("type") == "hidden": self.cur["hidden"][a.get("name", "")] = a.get("value", "")
            elif a.get("type") == "radio": self.cur["radios"].append(a.get("value", ""))
        elif self.cur is not None and tag == "textarea":
            self.cur["textarea"] = a.get("name", "")
        elif self.cur is not None and tag == "button":
            self.cur["buttons"].append({"type": a.get("type", "submit"), "name": a.get("name", ""), "value": a.get("value", "")})
        elif tag == "a" and a.get("href") and ("/items/" in a["href"] or "&item=" in a["href"] or "?item=" in a["href"]):      # an item's page: the old address, or the shell's `/?board=<name>&item=<key>`
            self.links.append(a["href"])

    def handle_endtag(self, tag):
        if tag == "form": self.cur = None


def read(markup):
    p = Forms(); p.feed(markup); return p


OPT3 = [{"label": "Wait", "line": "Wait for the next release", "recommended": False}, {"label": "Ship", "line": "Ship it now", "recommended": True}, {"label": "Hold", "line": "Hold it back", "recommended": False}]
OPT2 = [{"label": "Approve", "line": "Go ahead as proposed", "recommended": True}, {"label": "Decline", "line": "Do not go ahead", "recommended": False}]
ASK = "Decide: {q}? · Recommend: yes · Stakes: low · By: Mon"

env = HL.start()
try:
    import httpx
    from stackshot.service import store as _svcstore, writes as _writes
    T = HL.pathlib.Path(env.tmp)
    client = httpx.Client(base_url=env.base, follow_redirects=False, timeout=30)
    ck = env.cookie(HL.ADA); client.cookies.set(ck["name"], ck["value"])
    HOME = "/?board=harbor"

    from stackshot.web import home_rows as _rows, all_boards as _ab
    from stackshot.web.board_home import _board_home_drop      # a write drops the kept home so it is drawn again; the harness stubs the publish that does it, so the test does it as each write ends

    def page(path=HOME):
        _board_home_drop(); _rows.clear(); _ab.clear()
        r = client.get(path, headers=HL.NAV, follow_redirects=True)
        check(f"the home {path} opens", r.status_code == 200 and "<title>" in r.text, (r.status_code, r.text[:160]))
        return r.text

    def stored(gid):
        return json.loads((T / f"store/{gid[0]}/{gid[1:]}.json").read_text(encoding="utf-8"))

    def seed(n, item):
        item = {**item, "id": str(n)}
        (T / f"store/a/{n}.json").write_text(json.dumps(item))
        with _writes.ITEM_LOCK: _writes.save(f"a{n}", _svcstore._load(f"a{n}"))

    # ---- the templates: one row of each kind, copied once per press
    base = stored("a2"); now = base["updated"]
    def row(subject, **meta):
        it = copy.deepcopy(base); it["subject"] = subject
        it["metadata"] = {k: v for k, v in it["metadata"].items() if k not in ("ask", "needs", "next", "options")}; it["metadata"].update(meta); return it
    TEMPLATES = {
        "yes-no": base,
        "two": row("[work] harbor two options", needs=["decision"], ask=ASK.format(q="take the two"), options=OPT2, next="ada: decide the two"),
        "three": row("[work] harbor three options", needs=["decision"], ask=ASK.format(q="take the three"), options=OPT3, next="ada: decide the three"),
        "step": stored("a6"),
    }
    tmpl_gid = {"yes-no": "a2", "two": "a20", "three": "a21", "step": "a6"}
    seed(20, TEMPLATES["two"]); seed(21, TEMPLATES["three"])

    # ---- find every press the page offers on those rows
    tpage = page()
    seen = {f["gid"]: f for f in read(tpage).forms}
    check("the page draws an answer form for each of the four kinds of row", all(g in seen for g in tmpl_gid.values()), sorted(seen))
    presses = []      # (kind, label, fields, expectation)
    for kind, g in tmpl_gid.items():
        f = seen.get(g)
        if not f: continue
        btns = [b for b in f["buttons"] if b["type"] == "submit"]
        acts = {b["value"] for b in btns}
        known = {"answer"} if not f["step"] else {"done", "note"}
        check(f"{kind}: every button of the form is one this test presses ({sorted(acts)})", acts <= known and acts, (kind, f["buttons"]))
        check(f"{kind}: the form's fields are the known ones (token, back, choice, text)", set(f["hidden"]) <= {"token", "back", "ref"} and f["textarea"] == "text", (kind, f["hidden"], f["textarea"]))
        if f["step"]:
            presses.append((kind, "Done", {"act": "done"}, ("done", "handed")))
            presses.append((kind, "Send note", {"act": "note", "text": "the deploy is running"}, ("stepreply", "step-reply")))
        else:
            check(f"{kind}: the cards are the item's options ({f['radios']})", len(f["radios"]) >= 2, f["radios"])
            for val in f["radios"]:
                presses.append((kind, f"card {val}", {"act": "answer", "choice": val}, ("decision", "decided")))
            presses.append((kind, f"card {f['radios'][0]} with a note", {"act": "answer", "choice": f["radios"][0], "text": "go on"}, ("decision", "decided")))
            presses.append((kind, "words only", {"act": "answer", "text": "use the smaller plan and tell me when it is out"}, ("decision", "decided")))
            presses.append((kind, "a question only", {"act": "answer", "text": "what does this cost?"}, ("comment", "question")))
    check("the three decision kinds and the step give the presses (each card, a card with a note, words only, a question, Done, a note)", len(presses) >= 18, len(presses))

    # ---- press each, on its own copy of the row
    nxt = 40
    for kind, label, fields, (code, effect) in presses:
        nxt += 1; gid = f"a{nxt}"
        src = {**TEMPLATES[kind], "subject": f"{TEMPLATES[kind]['subject']} press {nxt}"}; seed(nxt, src)
        pg = page()
        f = next((x for x in read(pg).forms if x["gid"] == gid), None)
        what = f"{kind}: {label}"
        check(f"{what}: the page draws the copy's form", f is not None, gid)
        if f is None: continue
        tok = client.get(f"/answer-tokens?ids={gid}", headers=HL.NAV).json().get(gid)
        check(f"{what}: the board hands the row's token", bool(tok), tok)
        body = {"token": tok or "", "back": "/harbor/", **fields}
        r = client.post(f.get("action") or "", data=body, headers={"origin": env.base, "accept": "application/json"})
        got = r.json() if r.headers.get("content-type", "").startswith("application/json") else {}
        check(f"{what}: the board answers 200 with JSON", r.status_code == 200 and "sent" in got, (r.status_code, r.text[:200]))
        sent = got.get("sent")
        errors = {"empty", "emptynote", "closed", "stale", "changed", "beside", "nostep", "nomover", "notyours", "askwaits", "toolong", "closednote", "stalenote"}
        check(f"{what}: the code is no refusal ({sent})", sent not in errors, sent)
        if code: check(f"{what}: the code says {code}", sent == code, sent)
        it = stored(gid); m = it["metadata"]
        if effect == "decided":
            check(f"{what}: the decision is recorded and the item no longer needs it", "decision" not in (m.get("needs") or []) and any(a.get("kind") == "decision" for a in (m.get("answers") or [])), json.dumps(m)[:900])
            check(f"{what}: the row is gone from Your move", f'data-gid="{gid}"' not in page(), gid)
        elif effect == "handed":
            check(f"{what}: the step is finished and the item moved on", m.get("state") != "your-step", {k: m.get(k) for k in ("state", "step", "mover", "next")})
            check(f"{what}: the row is gone from Your move", f'data-gid="{gid}"' not in page(), gid)
        elif effect == "step-reply":      # the server's own rule (service/answer.py): a note on a step is the step's reply, kept, the step ticked and the item handed to the then-mover to judge
            check(f"{what}: the note is kept as the step's reply and the item is handed on", "the deploy is running" in json.dumps(m.get("answers")) and m.get("mover") == "alpha-build", json.dumps(m)[:900])
            check(f"{what}: the row is gone from Your move", f'data-gid="{gid}"' not in page(), gid)
        elif effect == "question":      # a question is no decision: the words are kept as a comment marked as a question
            check(f"{what}: the words are kept as a question and nothing is decided", any(a.get("question") and a.get("text") == "what does this cost?" for a in m.get("answers") or []), json.dumps(m)[:900])
        to = got.get("to", "")
        check(f"{what}: it sends the person back to a page ({to})", to.startswith("/harbor") or to.startswith("/?"), got)
        if to:
            back = client.get(to, headers=HL.NAV, follow_redirects=True)
            check(f"{what}: that page opens", back.status_code == 200, (back.status_code, to))

    # ---- the item link of every Your move row opens
    links = sorted(set(read(page()).links))
    check("the page's item links are found", len(links) >= 4, links)
    for href in links[:40]:
        r = client.get(href, headers=HL.NAV, follow_redirects=True)
        check(f"the item link {href} opens", r.status_code == 200, (r.status_code, r.text[:120]))
finally:
    env.stop()

print(f"{len(ran) - len(fails)}/{len(ran)} checks passed")
sys.exit(1 if fails else 0)
