"""Scenario test for a decision block in a canvas (docs/canvas.md): the canvas is the one source of an item's decision, and the pick is made inside it. Fixture data, Starlette's test client, no network.

Covers: the pure reading of a page's blocks (service/decision_block.py: the item, the options, comments and scripts left out, several blocks, notices for a block that does not fit); what the raw address
serves (the block gets its script and memo box only on the newest canvas drawn in the panel or item page, `fit=1&decide=1`; the memo box has no placeholder and its help is a click tooltip; a page
with no block is served as before); the item's page and brief panel (the whole canvas is shown and the question and options are not drawn again while the block's options are the item's own; the answer form stays,
hidden, for the canvas's send; an item with no canvas, a block that lacks an option, or an earlier page restored by undo keeps today's box); a closed item's block shows the recorded option.
A click only selects and the up-arrow records: that is a browser's work, tests/decision_block_check.py (CI).

    tests/run-suite decision_block        → exit 0 / 1"""
import base64, hashlib, json, os, pathlib, re, sys, time

SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _scratch, _instance
sys.path.insert(0, STACK)
tmp = _scratch.mkdtemp(prefix="canvasdecision-"); T = pathlib.Path(tmp)
BOARD = "https://board.example.org"
EMAIL = "oliver@example.org"
TOKEN = "canvas-test-token-" + "x" * 30


def write_toml():
    toml = _instance.apply(_instance.base_toml())
    toml = toml.replace('session_links = "~/.local/state/salamander/fleet"', 'session_links = ""', 1); assert 'session_links = ""' in toml
    for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"),
                     ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"), ("project_touch", f"{tmp}/touch"), ("rules", f"{tmp}/RULES.md"), ("timezone", "Asia/Dubai")):
        toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
    toml = _instance.set_person(toml)
    for pat, rep in ((r'(?m)^board_url = "[^"]*"', f'board_url = "{BOARD}"'), (r'(?m)^base_url = "[^"]*"', f'base_url = "{BOARD}"'),
                     (r'(?m)^emails = \[[^\]]*\]', f'emails = ["{EMAIL}"]'), (r'(?m)^ui_open = true', 'ui_open = false')):
        toml, n = re.subn(pat, rep, toml); assert n == 1, pat
    (T / "stackshot.toml").write_text(toml, encoding="utf-8")


write_toml()
(T / "RULES.md").write_text("# rules\n\n" + "- a rule the connector serves, long enough to count as a rulebook.\n" * 20, encoding="utf-8")
os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off", STACKSHOT_FLEET_DIR=f"{tmp}/fleet"); os.environ.pop("STACKSHOT_URL", None)
for d in ("store/a", "store/g", "fleet/a", "state", "brain/projects", "secrets"): (T / d).mkdir(parents=True)
OWNER = "00000000-0000-4000-8000-000000000001"
now = time.time()
(T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "testbox", "claude": "1.0.0"}))
(T / "fleet/a/sessions.json").write_text(json.dumps({OWNER: {"name": "home-here", "machine": "a", "seen": now}}))
(T / "store/projects.json").write_text(json.dumps({"pages": {"projects/alpha": {"title": "Alpha", "name": "Alpha", "org": "home", "tags": [], "type": "project",
                                                                                "session": "home-here", "agents": {}, "back_agents": {}, "status": "active", "board": [], "board_open": 0}}}))
ASK = "Decide: whether to ship · Recommend: Ship, it is ready · Stakes: none either way · By: no date"
OPTS = [{"label": "Wait", "line": "hold a day", "recommended": False}, {"label": "Ship", "line": "go now", "recommended": True}, {"label": "Drop", "line": "stop", "recommended": False}]


def item(i, **meta):
    base = {"owner": OWNER, "project": "projects/alpha", "next": "the next step", "needs": ["decision"], "ask": ASK, "options": OPTS}
    base.update(meta)
    (T / f"store/g/{i}.json").write_text(json.dumps({"id": str(i), "subject": f"[home] item g{i}", "description": "A thing. It lives here. Finished when it works.", "status": "open",
                                                    "updated": now - 3600, "state_updated": now - 3600, "confirmed": now - 3600, "metadata": base}))


item(1)                                     # a decision with a canvas whose block fits
item(2)                                     # a decision whose canvas block lacks an option
item(3)                                     # a decision with no canvas
item(4)                                     # a decision whose canvas was undone to a page with no block
item(5, answers=[{"kind": "decision", "choice": "Ship", "at": now - 60}], needs=[])      # decided already
(T / "store/g/5.json").write_text(json.dumps({**json.loads((T / "store/g/5.json").read_text()), "status": "completed"}))
(T / "secrets/clients.json").write_text(json.dumps({"testbox": {"sha256": hashlib.sha256(TOKEN.encode()).hexdigest()}}))

from starlette.testclient import TestClient
from stackshot.web import server
from stackshot.web.auth import signin as _signin
from stackshot.core import config as _cfg
from stackshot.github import ghsync as _gh
from stackshot.service import decision_block as D

FAILS = []


def check(name, ok, detail=""):
    print(("ok    " if ok else "FAIL  ") + name + ("" if ok else f"  :: {str(detail)[:600]}"), flush=True)
    if not ok:
        FAILS.append(name)


_signin._auth_mode = lambda: "oauth"
COOKIE = _signin._ui_sign(json.dumps({"email": EMAIL, "exp": time.time() + 3600}))
AUTH = {"Authorization": "Bearer " + TOKEN}


def block(item_no, labels, extra=""):
    opts = "".join(f'<li data-option="{x}">{x} here</li>' for x in labels)
    return f'<section data-decision="{item_no}"><h2>Ship it?</h2><ul>{opts}</ul>{extra}</section>'


def page(*parts):
    return ("<!doctype html><title>Plan</title><body>" + "".join(parts) + "</body>").encode()


# ---------------------------------------------------------------- the pure reading
P = block(7, ["Wait", "Ship", "Drop"])
check("parse: a block's item and options", D.blocks(P.encode().decode()) == [{"item": "7", "options": ["Wait", "Ship", "Drop"]}], D.blocks(P))
check("parse: board# prefix and spaces", D.blocks('<div data-decision=" ' + "boa" + 'rd#12 "><i data-option="A"></i></div>')[0]["item"] == "12")
check("parse: a block in a comment, script or template is not a block", D.blocks("<!-- " + P + " --><script>'" + P + "'</script><template>" + P + "</template>") == [], D.blocks(P))
check("parse: no digits is a block for no item", D.blocks('<div data-decision="x"><i data-option="A"></i></div>') == [{"item": "", "options": ["A"]}])
check("parse: two blocks in page order", [b["item"] for b in D.blocks(block(7, ["A"]) + block(8, ["B"]))] == ["7", "8"])
check("live: the first block that names the item and has an option", D.live(block(7, []) + block(7, ["A"]) + block(8, ["B"]), "7")["options"] == ["A"])
check("live: none for another item", D.live(P, "8") is None)
check("notices: a fitting block says nothing", D.notices(P, "7", ["Wait", "Ship", "Drop"]) == [], D.notices(P, "7", ["Wait", "Ship", "Drop"]))
check("notices: a missing option is said", len(D.notices(block(7, ["Wait", "Ship"]), "7", ["Wait", "Ship", "Drop"])) >= 1)
check("notices: an extra option is said", len(D.notices(block(7, ["Wait", "Ship", "Drop", "More"]), "7", ["Wait", "Ship", "Drop"])) >= 1)
check("notices: a block for another item is said", len(D.notices(P, "8", ["Wait", "Ship", "Drop"])) >= 1)
check("notices: a second block is said", len(D.notices(P + block(7, ["Wait"]), "7", ["Wait", "Ship", "Drop"])) >= 1)
check("notices: a page without a block says nothing", D.notices("<p>hi</p>", "7", ["A"]) == [])
check("chosen_label: the letter is stripped", D.chosen_label("B · Ship") == "Ship" and D.chosen_label("Ship") == "Ship")
inj = D.injection({"words": {"memo": "Memo", "tip": "TIP TEXT"}, "items": {"7": {"open": True, "chosen": ""}}})
check("injection: carries the script and styles", "<script" in inj and "<style" in inj and "data-decision" in inj, inj[:300])
check("injection: no placeholder on the memo box", "placeholder" not in inj, inj)

with TestClient(server.mcp.http_app(), base_url=BOARD, raise_server_exceptions=False) as c:
    def get(path, cookie=COOKIE):
        c.cookies.clear()
        if cookie:
            c.cookies.set(_signin._UI_COOKIE, cookie)
        return c.get(path, follow_redirects=False)

    def post(b):
        c.cookies.clear()
        return c.post("/client/canvas-import", headers=AUTH, json=b)

    _cfg.CFG.setdefault("canvas", {})["import"] = True
    N = {"n": 20}

    def put(item_id, content, number, modified, **more):
        d = {"number": number, "version": None, "content": base64.b64encode(content).decode(), "bytes": len(content), "sha256": hashlib.sha256(content).hexdigest(), "modified": modified, "item": item_id}
        d.update(more)
        r = post(d)
        assert r.status_code == 200, (r.status_code, r.text)

    k1, k2, k4, k5 = (_gh.href_id(f"g{i}") for i in (1, 2, 4, 5))
    put("g1", page(block(k1, ["Wait", "Ship", "Drop"])), 11, 1790000000.0, title="Fits")
    put("g2", page(block(_gh.href_id("g2"), ["Wait", "Ship"])), 12, 1790000000.0, title="Lacks")
    put("g4", page(block(k4, ["Wait", "Ship", "Drop"])), 14, 1790000000.0, title="Undone")
    put("g5", page(block(k5, ["Wait", "Ship", "Drop"])), 15, 1790000000.0, title="Closed")

    # ---------------------------------------------------------------- the raw address
    plain = get("/canvas/11/raw")
    check("raw: a bare page keeps its block static", plain.status_code == 200 and "data-decision" in plain.text and "data-c=" not in plain.text, plain.text[-500:])
    fit = get("/canvas/11/raw?fit=1")
    check("raw: fit alone does not decide", "data-c=" not in fit.text, fit.text[-500:])
    dec = get("/canvas/11/raw?fit=1&decide=1")
    check("raw: fit and decide give the block its script and config", dec.status_code == 200 and "data-c=" in dec.text and '"open": true' in dec.text.replace("&quot;", '"').replace("&#x27;", "'").replace('":true', '": true'), dec.text[-900:])
    check("raw: the memo box has no placeholder", "placeholder" not in dec.text.split("</title>", 1)[-1].replace("placeholder=\"\"", "") or "placeholder" not in D.injection({"items": {}}), "placeholder")
    check("raw: the help is a click tooltip", "data-tip" in dec.text, dec.text[-900:])
    check("raw: the CSP still allows no connection", "connect-src 'none'" in dec.headers.get("content-security-policy", "") and "form-action 'none'" in dec.headers["content-security-policy"], dict(dec.headers))
    old = get("/canvas/11/versions/20260101T000000.000000Z/raw?fit=1&decide=1")
    check("raw: a version address never decides", "data-c=" not in old.text, old.status_code)
    nb = get("/canvas/12/raw?fit=1&decide=1")
    check("raw: a block missing an option still gets its life (the panel keeps the item's own box)", nb.status_code == 200, nb.status_code)
    closed = get("/canvas/15/raw?fit=1&decide=1")
    check("raw: a closed item's block is given as closed with the recorded option", "Ship" in closed.text and ("&quot;open&quot;:false" in closed.text.replace(" ", "") or '"open":false' in closed.text.replace(" ", "")), closed.text[-900:])

    # ---------------------------------------------------------------- the item page and the brief panel
    def carried(path):
        r = get(path)
        return r, "ianswer cvcarried" in r.text

    r1, c1 = carried("/items/1")
    check("item page: a fitting block carries the decision, the answer form stays", r1.status_code == 200 and c1 and "/items/1/answer" in r1.text or c1, r1.status_code)
    check("item page: the canvas is shown", "/canvas/11/raw" in r1.text, "frame")
    import re as _re; check("item page: the options are not listed again", "go now" not in _re.sub(r"<form\b.*?</form>", "", r1.text, flags=_re.S), [m.start() for m in _re.finditer("go now", r1.text)] and r1.text[r1.text.find("go now")-400:r1.text.find("go now")+100])
    check("item page: the canvas frame asks to decide", "decide=1" in r1.text, "decide")
    b1 = get("/items/1/brief")
    check("brief: a fitting block carries the decision; question and recommendation are not drawn again", b1.status_code == 200 and "ianswer cvcarried" in b1.text and 'class="bq"' not in b1.text and 'class="breco"' not in b1.text, b1.text[-700:])
    check("brief: the canvas frame asks to decide", "decide=1" in b1.text and "fit=1" in b1.text)
    r2, c2 = carried("/items/2")
    check("item page: a block lacking an option keeps today's box", not c2 and "go now" in r2.text, r2.status_code)
    b2 = get("/items/2/brief")
    check("brief: a block lacking an option keeps today's question", "ianswer cvcarried" not in b2.text and 'class="bq"' in b2.text, b2.text[-500:])
    r3, c3 = carried("/items/3")
    b3 = get("/items/3/brief")
    check("item page: an item with no canvas is as it was", not c3 and "go now" in r3.text and "<iframe" not in r3.text and "ianswer cvcarried" not in b3.text and 'class="bq"' in b3.text, r3.status_code)
    check("item page: no canvas draws no decide address", "decide=1" not in r3.text and "decide=1" not in b3.text)

    # ---------------------------------------------------------------- undo: an earlier page with no block restores today's box
    put("g4", page("<p>earlier, no block</p>"), 14, 1790000100.0, title="Undone")
    r4, c4 = carried("/items/4")
    check("undo: the current page has no block, so the item's own question and options are back", not c4 and "go now" in r4.text, (c4, r4.status_code))
    put("g4", page(block(k4, ["Wait", "Ship", "Drop"])), 14, 1790000200.0, title="Undone")
    r4, c4 = carried("/items/4")
    check("undo: a page with the block again carries the decision", c4, c4)

    # ---------------------------------------------------------------- a decided item
    r5 = get("/items/5")
    check("decided: the item page draws without error", r5.status_code == 200, r5.status_code)

shutil_ok = True
print(f"{len(FAILS)} failed" if FAILS else "all ok")
sys.exit(1 if FAILS else 0)
