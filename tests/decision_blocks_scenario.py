"""The decision block and the pick made on it.

Each part below was a suite of its own; tests/_parts.py runs each in a child process of its own (a fresh interpreter, scratch folder and config), so no part sees another's state.

    tests/run-suite decision_blocks  -> exit 0 / 1"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _parts


def part_block():
    # was tests/decision_block_scenario.py
    """Scenario test for a decision block in a canvas (docs/canvas.md): the canvas is the one source of an item's decision, and the pick is made inside it. Fixture data, Starlette's test client, no network.

Covers: the pure reading of a page's blocks (service/decision_block.py: the item, the options, comments and scripts left out, several blocks, notices for a block that does not fit); what the raw address
serves (the block gets its script only on the newest canvas drawn in the panel or item page, `fit=1&decide=1`, and the page has no note box or send of its own; a page
with no block is served as before); the item's page and brief panel (the whole canvas is shown and the question and options are not drawn again while the block's options are the item's own; the answer form stays
under it, with its note box and Send; an item with no canvas, a block that lacks an option, or an earlier page restored by undo keeps today's box); a closed item's block shows the recorded option.
A click in the canvas picks on the form (tests/decision_blocks_scenario.py) and the form's Send records: in a browser, tests/decision_block_check.py (CI).

    tests/run-suite decision_blocks        → exit 0 / 1"""
    import base64, hashlib, json, os, pathlib, re, sys, time

    SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
    import _scratch, _instance, _env
    sys.path.insert(0, STACK)
    tmp = _scratch.mkdtemp(prefix="canvasdecision-"); T = pathlib.Path(tmp)
    BOARD = "https://board.example.org"
    EMAIL = "oliver@example.org"
    TOKEN = "canvas-test-token-" + "x" * 30


    def write_toml():
        toml = _instance.apply(_instance.base_toml())
        for pat, rep in ((r'(?m)^board_url = "[^"]*"', f'board_url = "{BOARD}"'), (r'(?m)^base_url = "[^"]*"', f'base_url = "{BOARD}"'),
                         (r'(?m)^emails = \[[^\]]*\]', f'emails = ["{EMAIL}"]'), (r'(?m)^ui_open = true', 'ui_open = false')):
            toml, n = re.subn(pat, rep, toml); assert n == 1, pat
        _env.write(tmp, toml, person=True)


    write_toml()
    os.environ.update(STACKSHOT_FLEET_DIR=f"{tmp}/fleet"); os.environ.pop("STACKSHOT_URL", None)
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
    import unicodedata
    HANGUL = "".join(chr(c) for c in (0xBC30, 0xD3EC, 0x20, 0xC548, 0x20, 0xD568))                            # the stored label, composed (NFC); a page may write it decomposed
    VARIANTS = {                                       # item number: (the stored options' labels, the page's labels for the same options)
        6: (["Don't ship", "Wait", "Drop"], ["Don’t ship", "Wait", "Drop"]),
        7: ([HANGUL, "Wait", "Drop"], [unicodedata.normalize("NFD", HANGUL), "Wait", "Drop"]),
        8: (["Wait...", "Ship", "Drop"], ["Wait…", "Ship", "Drop"]),
    }
    for _n, (_stored, _page) in VARIANTS.items():
        item(_n, options=[{"label": x, "line": "a line", "recommended": i == 1} for i, x in enumerate(_stored)])
    item(9)                                     # an empty first block, then the full one, for the same item
    (T / "secrets/clients.json").write_text(json.dumps({"testbox": {"sha256": hashlib.sha256(TOKEN.encode()).hexdigest()}}))

    from starlette.testclient import TestClient
    from stackshot.web import server
    from stackshot.web.auth import signin as _signin
    from stackshot.core import config as _cfg
    from stackshot.core import board_names as _bd
    from stackshot.github import ghsync as _gh
    from stackshot.service import decision_block as D

    FAILS = []


    def check(name, ok, detail=""):
        print(("ok    " if ok else "FAIL  ") + name + ("" if ok else f"  :: {str(detail)[:600]}"), flush=True)
        if not ok:
            FAILS.append(name)


    _env.sign_in("oauth")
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
    check("injection: a pick is all the page does: no note box, no send", "placeholder" not in inj and "cvd-box" not in inj and "cvd-send" not in inj, inj)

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
        check("raw: the page has no note box or send of its own", "cvd-box" not in dec.text and "cvd-send" not in dec.text and "canvasPick" in dec.text, dec.text[-900:])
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
        check("item page: the form under the canvas gets the answer forms' own scripts", "window.ssCards={sync" in r1.text and 'name="act" value="answer"' in r1.text, "ssCards")
        b1 = get("/items/1/brief")
        check("brief: a fitting block carries the decision; question and recommendation are not drawn again", b1.status_code == 200 and "ianswer cvcarried" in b1.text and 'class="bq nq"' not in b1.text and 'class="breco' not in b1.text, b1.text[-700:])
        check("brief: the canvas frame asks to decide", "decide=1" in b1.text and "fit=1" in b1.text)
        r2, c2 = carried("/items/2")
        check("item page: a block lacking an option keeps today's box", not c2 and "go now" in r2.text, r2.status_code)
        b2 = get("/items/2/brief")
        check("brief: a block lacking an option keeps today's question", "ianswer cvcarried" not in b2.text and 'class="bq nq"' in b2.text, b2.text[-500:])
        r3, c3 = carried("/items/3")
        b3 = get("/items/3/brief")
        check("item page: an item with no canvas is as it was", not c3 and "go now" in r3.text and "<iframe" not in r3.text and "ianswer cvcarried" not in b3.text and 'class="bq nq"' in b3.text, r3.status_code)
        check("item page: no canvas draws no decide address", "decide=1" not in r3.text and "decide=1" not in b3.text)

        # ---------------------------------------------------------------- undo: an earlier page with no block restores today's box
        put("g4", page("<p>earlier, no block</p>"), 14, 1790000100.0, title="Undone")
        r4, c4 = carried("/items/4")
        check("undo: the current page has no block, so the item's own question and options are back", not c4 and "go now" in r4.text, (c4, r4.status_code))
        put("g4", page(block(k4, ["Wait", "Ship", "Drop"])), 14, 1790000200.0, title="Undone")
        r4, c4 = carried("/items/4")
        check("undo: a page with the block again carries the decision", c4, c4)

        # ---------------------------------------------------------------- one rule for a label: the server matches, the script is handed the stored label
        import html as _html

        def cfg_of(text, key):
            m = re.search(r'<script data-canvas-decision data-c="([^"]*)"', text)
            return json.loads(_html.unescape(m.group(1)))["items"][str(key)] if m else None

        def radios(text):
            out = []
            for v in re.findall(r'<input type="radio" name="choice" value="([^"]*)"', text):
                v = _html.unescape(v)
                out.append(v[4:] if re.match(r"^[A-Z] · ", v) else v)
            return out

        for n, (stored, written) in VARIANTS.items():
            kn = _gh.href_id(f"g{n}")
            put(f"g{n}", page(block(kn, written)), 30 + n, 1790000000.0, title="Variant")
            rv = get(f"/items/{n}")
            check(f"variant {n}: the page's label equals the stored one, so the canvas carries the decision", "ianswer cvcarried" in rv.text, rv.status_code)
            cfg = cfg_of(get(f"/canvas/{30 + n}/raw?fit=1&decide=1").text, kn)
            check(f"variant {n}: the script is handed the stored label of each page option", cfg is not None and cfg.get("labels") == stored, cfg)
            check(f"variant {n}: each label the script sends is a radio on the item's own form", cfg is not None and all(x in radios(rv.text) for x in cfg.get("labels", [])), (cfg, radios(rv.text)))
        cl = cfg_of(get("/canvas/15/raw?fit=1&decide=1").text, k5)
        check("closed: the recorded option is named by its place in the block", cl is not None and cl.get("open") is False and cl.get("chosen") == 1, cl)
        check("variant: the script holds no second normalizer", "toLowerCase" not in D.injection({"words": {}, "items": {}}))

        # ---------------------------------------------------------------- the block the script adopts is the one the server chose
        k9 = _gh.href_id("g9")
        put("g9", page(f'<div data-decision="{k9}"><p>no options yet</p></div>', block(k9, ["Wait", "Ship", "Drop"]), f'<div data-decision="x{k9}"><i data-option="Ship"></i></div>'), 39, 1790000000.0, title="Empty first")
        cfg9 = cfg_of(get("/canvas/39/raw?fit=1&decide=1").text, k9)
        check("live block: an empty first block is passed over, the options belong to the second", cfg9 is not None and cfg9.get("labels") == ["Wait", "Ship", "Drop"], cfg9)
        check("live block: a data-decision with letters in front of the number names no item", D.blocks('<div data-decision="x12"><i data-option="A"></i></div>')[0]["item"] == "")
        check("parse: the board's own name and the word board both read as the item", all(D.blocks(f'<div data-decision="{w}#12"><i data-option="A"></i></div>')[0]["item"] == "12" for w in ("board", _gh.id_prefix())))
        check("live block: the script reads the key as strictly as the server", "(\\d+)/.exec" not in D.injection({"words": {}, "items": {}}) and "^\\s*(?:" + _bd.id_word() + "#)?(\\d+)\\s*$" in D.injection({"words": {}, "items": {}}))

        # ---------------------------------------------------------------- a pick only where the viewer has the carried form
        script = D.injection({"words": {}, "items": {}})
        check("pick: the page asks the window whether the carried form exists and lets a pick be made on its answer only", "canvasDecisionHello" in script and "canvasDecisionForm" in script, script[-600:])
        from stackshot.web.ui import canvas as _uicv
        check("pick: the window answers from the carried form it holds", "canvasDecisionForm" in _uicv.FIT_JS and "canvasDecisionHello" in _uicv.FIT_JS)

        # ---------------------------------------------------------------- no adopted block: the item's own answer form shows
        from stackshot.web.ui import render_css as _rcss
        hide = [y for x in re.findall(r"([^{}]+)\{display:none!important\}", _rcss.CARRIED_CSS) for y in x.split(",")]
        check("fallback: the form's cards are hidden only after the script adopted a block (class cvadopted)", bool(hide) and all("cvcarried.cvadopted" in x for x in hide), hide)
        check("composer: the adopted form keeps its note box and Send", not any(x.endswith((".abox", ".abtns-send", "label", ".bfoot")) for x in hide), hide)
        check("fallback: the server never draws the adopted class, so the form shows until a block is adopted", not re.search(r'class="[^"]*cvadopted', r1.text + b1.text), "cvadopted")
        check("fallback: the window marks the form adopted only when a block asked and the form can answer", "if(has){F.classList.add('cvadopted')" in _uicv.FIT_JS)
        check("fallback: a block whose options the script does not count the same sends no hello, so nothing is adopted", script.index("opts.length!==st.labels.length)return") < script.index("canvasDecisionHello"), "order")

        from stackshot.web.ui import render_brief as _rbrief      # the module that puts the card sheet on every page
        check("fallback: the pages' card sheet ends with that rule", _rbrief._CARDS_CSS.endswith("\nform.ianswer.cvcarried.cvadopted>b,form.ianswer.cvcarried.cvadopted .acards{display:none!important}\n"), _rbrief._CARDS_CSS[-300:])

        import ast
        tree = ast.parse(pathlib.Path(_rcss.__file__).read_text(encoding="utf-8"))
        found = sorted(f"{n.module}.{a.name}" if isinstance(n, ast.ImportFrom) else a.name for n in ast.walk(tree) if isinstance(n, (ast.Import, ast.ImportFrom)) for a in n.names)
        check("render_css.py imports of the package only the asset reader, so it is on no import cycle", [n for n in found if n.startswith("stackshot")] == ["stackshot.web.ui.asset"], found)

        # ---------------------------------------------------------------- a decided item
        r5 = get("/items/5")
        check("decided: the item page draws without error", r5.status_code == 200, r5.status_code)

    shutil_ok = True
    print(f"{len(FAILS)} failed" if FAILS else "all ok")
    sys.exit(1 if FAILS else 0)


def part_pick():
    # was tests/decision_block_pick_scenario.py
    """Scenario test for sending a decision whose options are drawn in a canvas (ui/canvas.py FIT_JS with the card script of the answer forms, run together in node against a stand-in window). The
canvas's page only picks; the send is the item's own answer form, with its own composer. What only a browser shows is tests/decision_block_check.py.

Covers: the panel draws the form with Send off, as every decision form is; the canvas's block is told the form is there; a tap on an option in the canvas checks that option on the form, turns
Send on and tells the draft (a change event); a second tap clears it and Send goes off again; a pick while a send is under way changes nothing; a frame the page does not hold changes nothing;
the message a saved page's own send button posts picks the option and sends nothing. Also what the panel does with the item's home row after a send: marked Sent, drawn again, or reset when refused.

    tests/run-suite decision_blocks  -> exit 0 / 1"""
    import json, os, shutil, subprocess, sys

    SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
    sys.path.insert(0, SCR); sys.path.insert(0, STACK)
    import _instance, _scratch

    if not shutil.which("node"):
        print("skipped: no node"); sys.exit(0)

    tmp = _scratch.mkdtemp(prefix="canvaspick-")
    _cfg = os.path.join(tmp, "stackshot.toml")
    with open(os.path.join(STACK, "stackshot.example.toml"), encoding="utf-8") as src, open(_cfg, "w", encoding="utf-8") as out:
        out.write(_instance.apply(src.read()))
    os.environ["STACKSHOT_CONFIG"] = _cfg

    from stackshot.web.ui.canvas import FIT_JS
    from stackshot.web.ui.render_js import _CARDS_JS

    CARDS = _CARDS_JS.rsplit("<script>", 1)[1].rsplit("</script>", 1)[0]      # the card script alone: the send script rides in front of it
    WINDOW = r"""
var L={},told=[],changes=0,busy=false;
function Event(t){this.type=t}
function radio(v){return {value:v,checked:false,dispatchEvent:function(e){if(e.type==='change')changes++}}}
var radios=[radio('A · Wait'),radio('B · Ship'),radio('C · Drop')],send={disabled:false};
function checked(){return radios.filter(function(r){return r.checked})[0]||null}
var F={classList:{add:function(){}},hasAttribute:function(a){return a==='aria-busy'&&busy},getAttribute:function(a){return a==='action'?'/items/1/answer':null},
querySelector:function(q){if(q==='input[name=choice]:checked')return checked();if(q==='input[name=choice]')return radios[0];if(q==='textarea')return {value:''};return q.indexOf('button')===0?send:null},
querySelectorAll:function(q){return q==='input[name=choice]'?radios:q==='button[name=act]'?[send]:[]}};
var src={postMessage:function(m){told.push(m)}};
var frame={contentWindow:src,closest:function(){return {querySelectorAll:function(){return [F]}}}};
var window=globalThis;window.addEventListener=function(n,f){(L[n]=L[n]||[]).push(f)};
function getComputedStyle(){return {getPropertyValue:function(){return ' #c60'}}}
var document={addEventListener:function(){},documentElement:{getAttribute:function(){return ''}},
querySelectorAll:function(q){return q==='.bcanvas>iframe'?[frame]:q.indexOf('form[data-cards]')===0?[F]:[]}};
"""
    RUN = r"""
function post(data,from){L.message.forEach(function(f){f({source:from||src,data:data})})}
function state(){var c=checked();return {pick:c?c.value:'',off:send.disabled,changes:changes}}
var out={drawn:state()};
post({canvasDecisionHello:{item:'1'}});out.hello=told[told.length-1];
post({canvasPick:{item:'1',choice:'Ship'}});out.picked=state();out.echo=told[told.length-1];out.mark=F._cvPick;
post({canvasPick:{item:'1',choice:''}});out.cleared=state();out.unmark=F._cvPick;
post({canvasPick:{item:'1',choice:'Drop'}},{postMessage:function(){}});out.stranger=state();
busy=true;post({canvasPick:{item:'1',choice:'Drop'}});out.busy=state();
busy=false;post({canvasDecision:{item:'1',choice:'Wait',text:'x'}});out.old=state();
console.log(JSON.stringify(out));
"""

    FAILS: list[str] = []


    def check(name, cond, got=None):
        print(("ok   " if cond else "FAIL ") + name + ("" if cond else f"  got: {got!r}"))
        if not cond: FAILS.append(name)


    p = subprocess.run(["node", "-e", "\n".join((WINDOW, CARDS, FIT_JS, RUN))], capture_output=True, text=True, timeout=60)
    check("the scripts run", p.returncode == 0, p.stderr[-900:])
    o = json.loads(p.stdout) if p.returncode == 0 else {}
    if o:
        check("a drawn decision form has Send off until something is picked", o["drawn"] == {"pick": "", "off": True, "changes": 0}, o["drawn"])
        told = (o.get("hello") or {}).get("canvasDecisionForm") or {}
        check("the block is told the form is there, with the board's own selection color", told.get("has") is True and told.get("accent") == "#c60" and told.get("pick") == "", told)
        check("a tap in the canvas picks that option on the form and turns its Send on", o["picked"] == {"pick": "B · Ship", "off": False, "changes": 1}, o["picked"])
        check("the form keeps which option the canvas picked, so its send is logged as one from the canvas (ui/send_js.py)", o.get("mark") == "B · Ship" and o.get("unmark") == "", (o.get("mark"), o.get("unmark")))
        check("the block is told which option the form holds", ((o.get("echo") or {}).get("canvasDecisionForm") or {}).get("pick") == "B · Ship", o.get("echo"))
        check("a second tap clears the pick and Send goes off", o["cleared"] == {"pick": "", "off": True, "changes": 2}, o["cleared"])
        check("a window the page does not frame picks nothing", o["stranger"]["pick"] == "", o["stranger"])
        check("a pick while a send is under way changes nothing", o["busy"]["pick"] == "" and o["busy"]["changes"] == 2, o["busy"])
        check("a saved page's own send message only picks the option", o["old"] == {"pick": "A · Wait", "off": False, "changes": 3}, o["old"])

    from stackshot.web.ui.brief_assets import JS as PANEL

    # what the panel does with the item's home row once the server has answered a send (brief_assets.py answered)
    ANSWERED_FN = "function answered(" + PANEL.split("function answered(", 1)[1].split("\nfunction yours(", 1)[0]
    ROW = r"""
var calls=[],ANSWERED,SENDING={},cur=null,reply='1',asks=false,window={dispatchEvent:function(){}},document={dispatchEvent:function(){}};
function Event(){}
function $(q){return q==='.bsent'?{getAttribute:function(){return reply},textContent:'said'}:null}
function load(){return {then:function(f){f({})}}}
function entry(){return {}}
function form(){return asks?{}:null}
function left(){return false}
function rowFor(){return {}}
function rowAgain(){calls.push('again')}
function rowSent(){calls.push('sent')}
function rowReset(){calls.push('reset')}
function page(k){return k}
function noticeOf(){return ''}
function save(){}function guard(){}function lockAll(){}function failure(){}function rowNote(){}
"""
    CASES = r"""
function run(r,a){reply=r;asks=a;calls=[];ANSWERED={};answered('a1','ok',{rec:['ok'],quiet:[],c:'',t:'',l:''});return {calls:calls,answered:!!ANSWERED.a1}}
console.log(JSON.stringify({done:run('1',false),still:run('1',true),refused:run('0',true)}));
"""
    r = subprocess.run(["node", "-e", "\n".join((ROW, ANSWERED_FN, CASES))], capture_output=True, text=True, timeout=60)
    check("the panel's after-send script runs", r.returncode == 0, r.stderr[-900:])
    a = json.loads(r.stdout) if r.returncode == 0 else {}
    if a:
        check("a recorded send marks the home row Sent and cannot be sent again", a["done"] == {"calls": ["sent"], "answered": True}, a["done"])
        check("a recorded send on an item that still asks draws its row again", a["still"] == {"calls": ["again"], "answered": False}, a["still"])
        check("a refused send resets a row that was already marked", a["refused"] == {"calls": ["reset"], "answered": False}, a["refused"])

    from stackshot.service import decision_block as D

    block = D.injection({"words": {"closed": "x"}, "items": {}}).split("<script", 1)[1].split(">", 1)[1].rsplit("</script>", 1)[0]
    q = subprocess.run(["node", "-e", "new Function(require('fs').readFileSync(0,'utf8'))"], input=block, capture_output=True, text=True, timeout=60)
    check("the script a canvas page is served with parses", q.returncode == 0, q.stderr[-900:])

    print(f"{len(FAILS)} failed" if FAILS else "all ok")
    sys.exit(1 if FAILS else 0)


_parts.main(__file__, "decision_blocks", [("block", part_block, []), ("pick", part_pick, [])])
