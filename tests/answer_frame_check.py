"""Answer-frame check (a browser; run by .github/workflows/browser.yml, not in the suite loop). The routes and what the pages say are tests/answer_routes_scenario.py; this is what only a
browser shows. It starts the server in-process over HTTPS on localhost with a temporary config and fixture data (no live store, no network beyond this machine), and two parent pages on other
origins (two more ports): one the signed-in person's own setting lists, one it does not. A browser signed in with the board's cookie then checks that:

  - the listed parent gets the frame's messages, with exactly the contract's fields: on load, the height (and no scroll inside the frame at that height), the state and whether the note box has focus;
  - at 390 px wide nothing scrolls sideways, in every state the frame can show;
  - a pick and Send record exactly one answer, from the click and from Ctrl+Enter; a send that fails says so and records nothing; a pick on a rewritten question records nothing;
  - two frames of one item share the pick, the note, the send under way and how it ended;
  - the parent's refresh and theme are taken from the parent window at a listed origin and from nobody else;
  - a parent that is not listed cannot frame it, nor a listed parent that is itself framed by an unlisted page;
  - an option of an item with no draft is a button: one press records one answer under the member who pressed (not the first member), with a note in the box; a double press records one; a press on a
    rewritten question records nothing; each is 44 px tall or more. Yes and No with nothing recommended and a consent step are buttons too, held off like any other. An answer that sends a draft (a draft held, a
    Gmail draft linked, or a head that says the text is in Gmail; also beside a consent record) takes a pick and then Confirm, its text read in the block first; with no text on the item there is nothing to press;
  - with no draft, a question that speaks of sending or posting (ask, option labels and lines, open steps; English and Korean) has nothing to press whatever its options are called, a plain decision stays
    one press; the first pick of a draft answer opens the draft and sends nothing; a recipient changed before Confirm refuses the press;
  - mis-taps send nothing: a press just after the buttons are drawn or swapped in, one begun then and let go later, and one that slips off its button (mouse and touch); the page is served with the
    buttons off, so none can be pressed before the script runs; one begun on a ready button and let go after the frame changed under it sends nothing;
  - a frame that loads late or changes width under the finger holds its buttons off for half a second again, and so does every redraw of the buttons (after a send that failed, after signing in again), buttons uncovered, and a frame hidden and shown again;
  - a press on buttons the parent page covers or fades sends nothing and says so (a browser that tracks visibility, as Chromium does; elsewhere the listed parent is trusted);
  - of several frames on one page, a press answers only its own item, also the first press in the one that shows less of itself;
  - a change of height inside the frame that moves the buttons holds them off for half a second again;
  - with [sala_app] origins set, an admin who has a list of their own also gets the frame, its messages and one press from the app's origin; another member does not, nor does a person with no list;
  - a Korean frame reads the item's question and options in their stored translation, open and answered, and a tap on one records the stored label;
  - the throwaway server a phone web view loads (tests/answer_frame_stub.py): sign-in through a redirect, one press recorded under the person's id, a draft's first press sends nothing and Confirm does, and
    an answer posted from its plain http address is accepted;

    tests/run-suite answer_frame_check     → exit 0 / 1
    (the browser, once per machine: uvx playwright@1.63.0 install chromium)
    ANSWER_FRAME_SHOTS=<folder> also saves a screenshot of each state there."""
import contextlib, http.server, json, logging, os, pathlib, re, socket, ssl, subprocess, sys, threading, time, urllib.error, urllib.parse, urllib.request
SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _scratch, _instance, _env
tmp = _scratch.mkdtemp(prefix="framechk-"); T = pathlib.Path(tmp)
SHOTS = os.environ.get("ANSWER_FRAME_SHOTS", "")
EMAIL = "oliver@example.org"
PAT = "pat@example.org"

subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "1", "-subj", "/CN=localhost", "-addext", "subjectAltName=DNS:localhost,IP:127.0.0.1",
                "-keyout", str(T / "tls.key"), "-out", str(T / "tls.crt")], check=True, capture_output=True)
TLS = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER); TLS.load_cert_chain(str(T / "tls.crt"), str(T / "tls.key"))
with socket.socket() as s:
    s.bind(("127.0.0.1", 0)); PORT = s.getsockname()[1]
BOARD = f"https://localhost:{PORT}"

# the parent page: it holds the frames, keeps every message it gets (with which frame sent it) and gives a frame the height it asked for
PARENT_PAGE = """<!doctype html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>parent</title>
<style>html,body{margin:0;padding:0;background:#7f7f7f}iframe{display:block;width:100%;border:0;height:40px;margin:0 0 12px}</style></head><body><div id="slot"></div><script>
var BOARD="__BOARD__";window.got=[];window.pressed=[];
addEventListener('message',function(e){var f=[].find.call(document.querySelectorAll('iframe'),function(x){return x.contentWindow===e.source});
(e.data&&e.data.event==='pressed'?window.pressed:window.got).push({origin:e.origin,frame:f?f.id:'',data:e.data});if(f&&e.origin===BOARD&&e.data&&e.data.kind==='answer-frame')f.style.height=e.data.height+'px'});
function add(id,src){var f=document.createElement('iframe');f.id=id;f.src=src;document.getElementById('slot').appendChild(f)}
function send(id,msg){document.getElementById(id).contentWindow.postMessage(msg,BOARD)}
var q=new URLSearchParams(location.search);if(q.get('frame'))add('f',q.get('frame'));
</script></body></html>"""
# a page that is not the frame's parent and posts to the first frame beside it
POKE_PAGE = """<!doctype html><html><body><script>parent.frames[0].postMessage({source:'x',kind:'answer-frame',v:1,do:'theme',theme:'dark'},'*');document.title='poked'</script></body></html>"""


class Quiet(http.server.ThreadingHTTPServer):
    def handle_error(self, request, client_address):      # a browser drops a connection it opened ahead of need, and says so about the self-signed certificate: no finding of this check
        if not isinstance(sys.exc_info()[1], (ssl.SSLError, ConnectionError)): super().handle_error(request, client_address)


def parent_server():
    class H(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            body = (POKE_PAGE if self.path.startswith("/poke") else PARENT_PAGE.replace("__BOARD__", BOARD)).encode()
            self.send_response(200); self.send_header("Content-Type", "text/html; charset=utf-8"); self.send_header("Content-Length", str(len(body))); self.end_headers(); self.wfile.write(body)
        def log_message(self, *a): pass
    srv = Quiet(("127.0.0.1", 0), H); srv.daemon_threads = True
    srv.socket = TLS.wrap_socket(srv.socket, server_side=True, do_handshake_on_connect=False)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, f"https://localhost:{srv.server_address[1]}"


LISTED_SRV, LISTED = parent_server()
APP_SRV, APP = parent_server()      # the app's address: named by [sala_app] origins, on nobody's own list
UNLISTED_SRV, UNLISTED = parent_server()

toml = _instance.apply(pathlib.Path(STACK, "stackshot.example.toml").read_text(encoding="utf-8"))
toml = toml.replace('session_links = "~/.local/state/salamander/fleet"', 'session_links = ""', 1); assert 'session_links = ""' in toml
for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"),
                 ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"), ("project_touch", f"{tmp}/touch"), ("rules", f"{tmp}/RULES.md"), ("timezone", "Asia/Dubai")):
    toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
toml = _instance.set_person(toml)
for pat, rep in ((r'(?m)^prefixes = .*$', 'prefixes = ["[home] "]'), (r'(?m)^board_url = "[^"]*"', f'board_url = "{BOARD}"'),
                 (r'(?m)^base_url = "[^"]*"', f'base_url = "{BOARD}"'),
                 (r'(?m)^emails = \[[^\]]*\]', f'emails = ["{EMAIL}"]'), (r'(?m)^ui_open = true', 'ui_open = false')):
    toml, n = re.subn(pat, rep, toml); assert n == 1, pat
(T / "stackshot.toml").write_text(toml, encoding="utf-8")
(T / "RULES.md").write_text("# rules\n\n" + "- a rule the connector serves, long enough to count as a rulebook.\n" * 20, encoding="utf-8")
os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off", STACKSHOT_FLEET_DIR=f"{tmp}/fleet"); os.environ.pop("STACKSHOT_URL", None)
for d in ("store/a", "fleet/a", "state/site", "brain/projects", "secrets"): (T / d).mkdir(parents=True)
OWNER = "00000000-0000-4000-8000-000000000001"
now = time.time()
(T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "testbox", "claude": "1.0.0"}))
(T / "fleet/a/sessions.json").write_text(json.dumps({OWNER: {"name": "home-here", "machine": "a", "seen": now}}))
(T / "store/projects.json").write_text(json.dumps({"pages": {"projects/alpha": {"title": "Alpha", "name": "Alpha", "org": "home", "tags": [], "type": "project",
                                                                                "session": "home-here", "status": "active", "board": [], "board_open": 0}}}))
ASK = "Decide: whether to ship zebraword · Recommend: ship · Stakes: none either way · By: no date"
ASK2 = "Decide: whether to ship the rewritten question · Recommend: ship · Stakes: none either way · By: no date"
OPTS = [{"label": "Wait", "line": "Wait for the next release", "recommended": False}, {"label": "Ship", "line": "Ship it now", "recommended": True},
        {"label": "Drop", "line": "Drop the feature", "recommended": False}]
LONG = "https://example.org/" + "averyveryveryunbrokenaddress" * 5


PICK = {2, 3, 4, 5, 6, 7, 10, 11, 17}


def item(i, ask=ASK, opts=OPTS, description="Background words.", **meta):
    m = {"owner": OWNER, "project": "projects/alpha", "next": "the next step", "needs": ["decision"], "ask": ask, **meta}
    if i in PICK: m.setdefault("draft", "a draft to read before answering")      # a draft keeps a pick and then Confirm (the other items' options are one-press buttons)
    if opts: m["options"] = opts
    (T / f"store/a/{i}.json").write_text(json.dumps({"id": str(i), "subject": f"[home] titleword a{i}", "description": description, "status": "open",
                                                     "updated": now - 3600, "state_updated": now - 3600, "confirmed": now - 3600, "metadata": m}))


item(1, draft="a draft to paste\nover two lines\nand a third")
for i in range(2, 8): item(i)
item(8, ask=f"Decide: whether {LONG} · Recommend: yes · Stakes: none · By: no date",
     opts=[{"label": "A" * 60, "line": LONG, "recommended": True}, {"label": "B", "line": LONG, "recommended": False}], draft=LONG)
item(9, opts=None)                                     # Yes and No
item(10); item(11); item(17)
REFLINKS = [{"label": "Gmail draft", "url": "https://mail.google.com/mail/u/0/#drafts/abc"}, {"label": "Canvas of the long strip design", "url": "https://claude.ai/canvas/abc"}, {"label": "Page", "url": "https://example.org/p"}]
item(16, links=REFLINKS)                               # the reference links, drawn as chips beside the ask
STEP = "run the second line"
OLD = {"ts": now - 3 * 86400, "kind": "decision", "choice": "Drop", "via": "board", "ask": ASK}
def off(i, *answers): item(i, ask="", opts=None, needs=[], answers=list(answers))      # nothing to pick, off his move
for i in (12, 14, 15): item(i, ask="", opts=None, needs=[], state="your-step", step=STEP, answers=[OLD])      # on his move for a step, with an older answer
off(13, OLD)
(T / "store/next-id").write_text("30"); (T / "store/anchors.json").write_text("{}")
(T / "brain/projects/alpha.md").write_text("---\ntitle: Alpha\n---\n\n# Alpha\n")


def git(*a): subprocess.run(["git", "-C", str(T / "store"), "-c", "user.name=t", "-c", "user.email=t@example.invalid", *a], check=True, capture_output=True)


git("init", "-q"); git("add", "-A"); git("commit", "-q", "-m", "fixture")

sys.path.insert(0, STACK); logging.disable(logging.INFO)
import uvicorn
from stackshot.web import server, i18n
from stackshot.web.tools import anchors as _wt_anchors, route as _wt_route
from stackshot.service import answer as answer_svc
from stackshot.web import publish as _web_publish, page_debts as _web_page_debts, answers as _web_answers
from stackshot.web.auth import signin as _signin
_env.no_publish()
_web_page_debts._owing_note = lambda debtor: ""
_env.notices()
answer_svc._answer_deliver = lambda *a, **k: time.sleep(1.0) or []      # a send takes a second, so the state "under way" can be seen


def rd(i): return json.loads((T / f"store/a/{i}.json").read_text())
def answers(i): return [a for a in (rd(i).get("metadata") or {}).get("answers") or [] if a.get("kind") == "decision"]


fails, ran = [], []
def check(name, cond, got=None):
    ran.append(name); print(("ok   " if cond else "FAIL ") + name + ("" if cond or got is None else f": {str(got)[:900]}"), flush=True)
    if not cond: fails.append(name)


FIELDS = {"source", "kind", "v", "item", "height", "state", "typing"}
STATES = {"open", "sending", "answered", "changed", "closed", "signed_out"}
seen = []          # every message any parent page got
PRESSED = {"source": "stackshot", "kind": "answer-frame", "v": 1, "event": "pressed"}      # and the item's key: the one message a press sends


def msgs(pg, fid="f"):
    return pg.evaluate("(f) => window.got.filter(x => x.frame === f && x.origin === BOARD).map(x => x.data)", fid)


def wait_state(pg, state, fid="f", timeout=10000):
    pg.wait_for_function("([f, s]) => { const m = window.got.filter(x => x.frame === f && x.origin === BOARD); return m.length > 0 && m[m.length - 1].data.state === s }", arg=[fid, state], timeout=timeout)


def inner(pg, fid="f"):
    return pg.query_selector(f"#{fid}").content_frame()


def measure(pg, fid="f"):
    return inner(pg, fid).evaluate("""() => { const d = document.documentElement;
        return {sw: d.scrollWidth, cw: d.clientWidth, sh: d.scrollHeight, ch: d.clientHeight, bh: Math.ceil(document.body.getBoundingClientRect().height)} }""")


def fits(name, pg, fid="f"):
    """once settled: the height told is the content's, the parent's frame of that height scrolls neither way, and it is 390 px wide"""
    pg.wait_for_timeout(500)
    m = measure(pg, fid); told = msgs(pg, fid)[-1]["height"]
    check(f"{name}: 390 px, no sideways scroll", m["cw"] == 390 and m["sw"] <= 390, m)
    check(f"{name}: the height told is the content's, and at that height nothing scrolls inside", told == m["bh"] and m["sh"] <= m["ch"], (told, m))


def look(pg, fid="f"):
    """what the frame's form holds"""
    return inner(pg, fid).evaluate("""() => { const f = document.querySelector('form.hanswer'); if (!f) return null; const c = f.querySelector('input[name=choice]:checked');
        return {pick: c ? c.value : '', note: f.querySelector('textarea').value, send: !f.querySelector('button[name=act]').disabled, busy: f.getAttribute('aria-busy') === 'true'} }""")


def chips(pg, fid="f"):
    """the reference-link chips of the frame: text, link, size, the sides they sit between, and the contrast of their text with the page behind them"""
    return inner(pg, fid).evaluate(r"""() => { const lum = c => { const v = c.match(/[\d.]+/g).slice(0, 3).map(x => { x = +x / 255; return x <= .03928 ? x / 12.92 : Math.pow((x + .055) / 1.055, 2.4) }); return .2126 * v[0] + .7152 * v[1] + .0722 * v[2] };
        const bgOf = el => { for (let e = el; e; e = e.parentElement) { const c = getComputedStyle(e).backgroundColor, m = c.match(/[\d.]+/g); if (m && (m.length < 4 || +m[3] > 0)) return c } return 'rgb(255,255,255)' };
        return [...document.querySelectorAll('.hq a.reflink')].map(a => { const r = a.getBoundingClientRect(), f = lum(getComputedStyle(a).color), b = lum(bgOf(a));
            return {text: a.textContent, href: a.getAttribute('href'), target: a.target, h: Math.round(r.height), left: Math.round(r.left), right: Math.round(r.right), ratio: (Math.max(f, b) + .05) / (Math.min(f, b) + .05)} }) }""")


def body_text(pg, fid="f"):
    return inner(pg, fid).evaluate("() => document.getElementById('aframe').innerText")


def card(pg, label, fid="f"):
    inner(pg, fid).click(f"form.hanswer .acard:has-text('{label}')")


def press(pg, fid="f"):
    inner(pg, fid).click("form.hanswer button[name=act]")


def shot(pg, name):
    if SHOTS:
        pathlib.Path(SHOTS).mkdir(parents=True, exist_ok=True); pg.wait_for_timeout(300); pg.screenshot(path=str(pathlib.Path(SHOTS, name + ".png")), full_page=True)


from stackshot.web import uiprefs as _uiprefs
_uiprefs.set_frame_origins(EMAIL, [LISTED, "https://chat.example.com"])      # the person's own setting: the one place the allowed origins come from
srv = uvicorn.Server(uvicorn.Config(server.mcp.http_app(), host="127.0.0.1", port=PORT, log_level="warning", lifespan="on", ssl_certfile=str(T / "tls.crt"), ssl_keyfile=str(T / "tls.key")))
th = threading.Thread(target=srv.run, daemon=True); th.start()


def cookie(email=EMAIL):
    return {"name": _signin._UI_COOKIE, "value": _signin._ui_sign(json.dumps({"email": email, "exp": time.time() + 3600})), "domain": "localhost", "path": "/",
            "secure": True, "httpOnly": True, "sameSite": "Lax"}


def run(br):
    errors = []
    def context(signed_in=True, **kw):
        ctx = br.new_context(viewport={"width": 390, "height": 900}, ignore_https_errors=True, **kw)
        if signed_in: ctx.add_cookies([cookie()])
        return ctx
    def parent(ctx, *frames, origin=LISTED):
        pg = ctx.new_page(); pg.on("pageerror", lambda e: errors.append(str(e))); pg.goto(origin + "/")
        for fid, path in frames: pg.evaluate("([i, s]) => add(i, s)", [fid, BOARD + path])
        return pg
    def done(pg):
        seen.extend(pg.evaluate("window.got.filter(x => x.origin === BOARD).map(x => x.data)")); pg.close()
    ctx = context()

    # ---- 1. the messages, the size, the note box
    pg = parent(ctx, ("f", "/items/a2/answer-frame?theme=light")); wait_state(pg, "open")
    first = msgs(pg)[0]
    check("on load: the contract's message from the board's origin", set(first) == FIELDS and first["source"] == "stackshot" and first["kind"] == "answer-frame" and first["v"] == 1 and first["item"] == "a2"
          and first["state"] == "open" and first["typing"] is False and isinstance(first["height"], int) and first["height"] > 100, first)
    fits("open", pg); shot(pg, "01-open-light")
    check("open: nothing picked, Send disabled", look(pg) == {"pick": "", "note": "", "send": False, "busy": False}, look(pg))
    check("open: no title or background of the item", "titleword" not in body_text(pg) and "Background words" not in body_text(pg), body_text(pg))
    box = "form.hanswer textarea"
    inner(pg).click(box); pg.wait_for_timeout(300)
    check("the note box focused: typing true", msgs(pg)[-1]["typing"] is True, msgs(pg)[-1])
    small = msgs(pg)[-1]["height"]
    inner(pg).fill(box, "\n".join(f"line {n} of a long note" for n in range(25))); pg.wait_for_timeout(500)
    tall = msgs(pg)[-1]["height"]
    check("a long note grows the frame", tall > small + 200, (small, tall)); fits("a long note", pg)
    inner(pg).fill(box, "short"); pg.wait_for_timeout(500)
    check("…and it shrinks again with the note", msgs(pg)[-1]["height"] <= small + 40, (small, msgs(pg)[-1]["height"])); fits("a short note again", pg)
    inner(pg).evaluate("() => document.activeElement.blur()"); pg.wait_for_timeout(300)
    check("the note box left: typing false", msgs(pg)[-1]["typing"] is False, msgs(pg)[-1])

    # ---- 2. the parent's two requests
    theme = lambda: inner(pg).evaluate("() => [document.documentElement.getAttribute('data-theme'), getComputedStyle(document.body).backgroundColor]")
    light = theme()
    ASKD = {"source": "parent-page", "kind": "answer-frame", "v": 1, "do": "theme", "theme": "dark"}
    for what, m in (("no source", {k: v for k, v in ASKD.items() if k != "source"}), ("another kind", {**ASKD, "kind": "other"}), ("another version", {**ASKD, "v": 2}),
                    ("another theme", {**ASKD, "theme": "blue"}), ("a string", "theme dark")):
        pg.evaluate("(m) => send('f', m)", m); pg.wait_for_timeout(150)
        check(f"a message with {what} is ignored", theme() == light, theme())
    for origin in (UNLISTED, LISTED):
        pg.evaluate("(s) => add('poke', s)", origin + "/poke"); pg.wait_for_timeout(1200)
        check(f"a message from a frame beside it ({'an unlisted' if origin == UNLISTED else 'the listed'} origin) is ignored: it is not the parent window", theme() == light, theme())
        pg.evaluate("() => document.getElementById('poke').remove()")
    pg.evaluate("(m) => send('f', m)", ASKD); pg.wait_for_timeout(300)
    dark = theme()
    check("the parent's theme is taken, whatever source it names", light[0] == "light" and dark[0] == "dark" and dark[1] != light[1], (light, dark)); shot(pg, "02-open-dark")
    card(pg, "Drop"); inner(pg).fill(box, "kept over a refresh"); mine = look(pg)
    item(2, next="another next step")
    pg.evaluate("(m) => send('f', m)", {**ASKD, "do": "refresh"}); pg.wait_for_timeout(1500)
    check("refresh with the question unchanged: the pick and the note stay, still open", look(pg) == mine and msgs(pg)[-1]["state"] == "open" and mine["pick"] and mine["send"], (mine, look(pg)))
    item(2, ask=ASK2)
    pg.evaluate("(m) => send('f', m)", {**ASKD, "do": "refresh"}); wait_state(pg, "changed")
    t = body_text(pg)
    check("refresh with the question rewritten: changed, a board link and nothing to press", i18n.EN["frame.changed"] in t and "rewritten" not in t and "zebraword" not in t
          and inner(pg).query_selector("form, input, button, textarea") is None and inner(pg).get_attribute("#aframe a", "href") == "/items/a2", t)
    fits("changed", pg); shot(pg, "03-changed")
    check("…nothing was recorded", answers(2) == [], answers(2))
    inner(pg).evaluate("() => location.reload()"); wait_state(pg, "open")
    check("a reload of the frame shows the new question", "rewritten" in body_text(pg), body_text(pg))
    done(pg)

    # ---- 3. two frames of one item: one pick, one note, one send, one result
    pg = parent(ctx, ("f", "/items/a1/answer-frame")); wait_state(pg, "open")
    check("an item with a draft keeps cards to pick and Confirm", inner(pg).query_selector("form.hanswer button[name=choice]") is None and inner(pg).query_selector("form.hanswer button.done") is not None)
    card(pg, "Ship"); inner(pg).fill("form.hanswer textarea", "typed in the first")
    pg.evaluate("(s) => add('g', s)", BOARD + "/items/a1/answer-frame"); wait_state(pg, "open", "g"); pg.wait_for_timeout(800)
    check("a second frame opened later takes the pick and the note", look(pg, "g") == look(pg) and look(pg, "g")["note"] == "typed in the first" and look(pg, "g")["pick"], (look(pg), look(pg, "g")))
    card(pg, "Drop", "g"); inner(pg, "g").fill("form.hanswer textarea", "changed in the second"); pg.wait_for_timeout(500)
    check("a pick and a note in the second reach the first", look(pg) == look(pg, "g") and look(pg)["note"] == "changed in the second" and "Drop" in look(pg)["pick"], (look(pg), look(pg, "g")))
    card(pg, "Drop"); pg.wait_for_timeout(500)
    check("a pick taken back is taken back in both", look(pg)["pick"] == "" and look(pg, "g")["pick"] == "", (look(pg), look(pg, "g")))
    card(pg, "Drop"); pg.wait_for_timeout(500)
    other = parent(ctx, ("f", "/items/a3/answer-frame")); wait_state(other, "open")
    check("a frame of another item takes nothing of it", look(other) == {"pick": "", "note": "", "send": False, "busy": False}, look(other)); done(other)
    pg.bring_to_front()
    shot(pg, "04-two-frames-picked")
    fits("the draft opened", pg, "g")
    press(pg); wait_state(pg, "sending", "f", 5000); wait_state(pg, "sending", "g", 5000)
    check("a send under way: both frames say so and neither can be pressed", look(pg)["busy"] and look(pg, "g")["busy"] and not look(pg)["send"] and not look(pg, "g")["send"], (look(pg), look(pg, "g")))
    wait_state(pg, "answered", "f"); wait_state(pg, "answered", "g"); pg.wait_for_timeout(800)
    a = answers(1)
    check("one pick and Send record exactly one answer, the card and the note", len(a) == 1 and a[0].get("choice") == "Drop" and a[0].get("text") == "changed in the second" and a[0].get("via") == "board", a)
    for fid in ("f", "g"):
        t = body_text(pg, fid)
        check(f"answered, frame {fid}: the recorded answer, nothing to press", "Drop" in t and "changed in the second" in t and inner(pg, fid).query_selector("form, input, button, textarea") is None, t)
        fits(f"answered, frame {fid}", pg, fid)
        states = [m["state"] for m in msgs(pg, fid)]
        order = [s for n, s in enumerate(states) if n == 0 or states[n - 1] != s]
        check(f"frame {fid} told the parent open, sending, answered", order == ["open", "sending", "answered"], order)
    shot(pg, "05-answered")
    done(pg)

    pg = parent(ctx, ("f", "/items/a17/answer-frame"), ("g", "/items/a17/answer-frame")); wait_state(pg, "open"); wait_state(pg, "open", "g"); pg.wait_for_timeout(800)
    ctx.route("**/items/a17/answer", lambda route: route.abort())      # no reply: the frame beside the sender hears the same as the sender
    card(pg, "Wait"); pg.wait_for_timeout(500); press(pg)
    for fid in ("f", "g"):
        inner(pg, fid).wait_for_selector("#afmsg .isent.warn", timeout=8000)
        t = body_text(pg, fid)
        check(f"a send with no reply, frame {fid}: not known whether it was recorded, never that nothing was sent",
              i18n.EN["js.brief.unsure"] in t and i18n.EN["js.answer.nothing_sent"].split("{")[0].strip() not in t and answers(17) == [], (t, answers(17)))
    ctx.unroute("**/items/a17/answer"); done(pg)

    # ---- 4. a send that fails, then Ctrl+Enter
    pg = parent(ctx, ("f", "/items/a3/answer-frame")); wait_state(pg, "open")
    card(pg, "Wait"); inner(pg).fill("form.hanswer textarea", "held through a failure")
    ctx.route("**/items/a3/answer", lambda route: route.abort())
    press(pg); inner(pg).wait_for_selector("#afmsg .isent.warn", timeout=8000); pg.wait_for_timeout(500)
    t = body_text(pg)
    check("a failed send: open again, said in words, the pick and the note kept, nothing recorded", msgs(pg)[-1]["state"] == "open" and i18n.EN["js.brief.unsure"] in t and i18n.EN["js.answer.nothing_sent"].split("{")[0].strip() not in t
          and look(pg)["pick"] and look(pg)["note"] == "held through a failure" and look(pg)["send"] and answers(3) == [], (t, look(pg), answers(3)))
    fits("a failed send", pg); shot(pg, "06-failed-send")
    ctx.unroute("**/items/a3/answer")
    inner(pg).click("form.hanswer textarea"); inner(pg).press("form.hanswer textarea", "Control+Enter"); wait_state(pg, "answered")
    a = answers(3)
    check("Ctrl+Enter sends the pick and the note, once", len(a) == 1 and a[0].get("choice") == "Wait" and a[0].get("text") == "held through a failure", a)
    check("…and the box that had focus is gone: typing false", msgs(pg)[-1]["typing"] is False, msgs(pg)[-1])
    done(pg)

    pg = parent(ctx, ("f", "/items/a10/answer-frame")); wait_state(pg, "open")      # sent, and the frame cannot read the item again
    ctx.route("**/items/a10/answer-frame?**", lambda route: route.abort())
    card(pg, "Wait"); press(pg); wait_state(pg, "answered"); pg.wait_for_timeout(500)
    t = body_text(pg)
    answered_by = i18n.EN["frame.answered_by"].split("{")[0].strip()      # only a page read from the server draws it
    check("sent, the reading after it failed: answered, said once, nothing about his queue", len(answers(10)) == 1 and t.count(i18n.EN["frame.sent"]) == 1 and answered_by not in t and "queue" not in t, (answers(10), t))
    ctx.unroute("**/items/a10/answer-frame?**"); done(pg)
    pg = parent(ctx, ("f", "/items/a11/answer-frame")); wait_state(pg, "open")      # nothing recorded, and the frame cannot read the item again
    ctx.route("**/items/a11/answer-frame?**", lambda route: route.abort())
    card(pg, "Ship"); item(11, ask=ASK2); press(pg); wait_state(pg, "changed"); pg.wait_for_timeout(500)
    t = body_text(pg)
    check("a stale pick, the reading after it failed: changed, and the notice says nothing was sent", answers(11) == [] and i18n.EN["frame.changed"] in t and i18n.EN["sent.stale_home"] in t, (answers(11), t))
    ctx.unroute("**/items/a11/answer-frame?**"); done(pg)

    # ---- 5. the question rewritten under a pick; answered on the board; taken off his move
    pg = parent(ctx, ("f", "/items/a4/answer-frame")); wait_state(pg, "open")
    card(pg, "Ship"); item(4, ask=ASK2); press(pg); wait_state(pg, "changed")
    check("a pick on a question rewritten since it was shown records nothing and says changed", answers(4) == [] and i18n.EN["frame.changed"] in body_text(pg) and i18n.EN["sent.stale_home"] in body_text(pg), (answers(4), body_text(pg)))
    fits("a stale send", pg); shot(pg, "07-stale-send"); done(pg)
    pg = parent(ctx, ("f", "/items/a5/answer-frame")); wait_state(pg, "open")
    board = ctx.new_page(); board.goto(BOARD + "/items/a5"); board.click("form.ianswer .acard:has-text('Wait')")
    with board.expect_response(lambda r: r.url.endswith("/items/a5/answer"), timeout=10000): board.click("form.ianswer button[name=act]")
    board.close()
    pg.bring_to_front(); pg.evaluate("(m) => send('f', m)", {**ASKD, "do": "refresh"}); wait_state(pg, "answered")
    check("answered on the board: the parent's refresh shows it answered", len(answers(5)) == 1 and "Wait" in body_text(pg), (answers(5), body_text(pg))); done(pg)
    pg = parent(ctx, ("f", "/items/a6/answer-frame")); wait_state(pg, "open")
    item(6, opts=None, needs=[], ask="")
    pg.evaluate("(m) => send('f', m)", {**ASKD, "do": "refresh"}); wait_state(pg, "closed")
    check("taken off his move: closed, a line and a board link", i18n.EN["frame.closed"] in body_text(pg) and inner(pg).query_selector("form, input, button") is None, body_text(pg))
    fits("closed", pg); shot(pg, "08-closed"); done(pg)

    # ---- 5b. the refresh of a frame that has drawn no question
    def reread(pg, i):      # the parent's refresh, waited for to the frame's own read of the item and the time to draw it; the address it read
        with pg.expect_response(lambda r: r.url.split("?")[0].endswith(f"/items/a{i}/answer-frame"), timeout=8000) as got:      # by the path: with no time and no reference the read has no query
            pg.evaluate("(m) => send('f', m)", {**ASKD, "do": "refresh"})
        pg.wait_for_timeout(500); return got.value.url
    pg = parent(ctx, ("f", "/items/a12/answer-frame")); wait_state(pg, "closed")
    off(12, OLD); url = reread(pg, 12)
    check("first drawn closed, the item then off his move: the refresh sends its time and stays closed", "since=" in url and msgs(pg)[-1]["state"] == "closed" and answered_by not in body_text(pg), (url, body_text(pg)))
    off(12, OLD, {**OLD, "ts": time.time(), "choice": "Ship"}); reread(pg, 12); wait_state(pg, "answered")
    check("...an answer recorded since is shown", "Ship" in body_text(pg), body_text(pg)); done(pg)
    pg = parent(ctx, ("f", "/items/a13/answer-frame")); wait_state(pg, "answered")
    url = reread(pg, 13)
    check("first drawn answered: the refresh sends no time and the answer stays", "since=" not in url and msgs(pg)[-1]["state"] == "answered" and answered_by in body_text(pg), (url, body_text(pg))); done(pg)
    pg = parent(ctx, ("f", "/items/a15/answer-frame")); wait_state(pg, "closed")
    unread = {**OLD, "ts": time.time(), "choice": "Ship"}
    item(15, ask=ASK2, answers=[OLD, unread]); reread(pg, 15); wait_state(pg, "open")
    off(15, OLD, unread); reread(pg, 15); wait_state(pg, "closed")
    check("a question drawn after an answer the frame never read, then taken off: closed, that answer not shown", answered_by not in body_text(pg), body_text(pg)); done(pg)

    # ---- 6. long words; the device's theme
    pg = parent(ctx, ("f", "/items/a8/answer-frame")); wait_state(pg, "open"); fits("long unbroken words", pg)
    inner(pg).click("details summary .dlab"); pg.wait_for_timeout(500); fits("a long unbroken draft, opened", pg); shot(pg, "09-long-words"); done(pg)
    shades = []
    for scheme in ("light", "dark"):
        c2 = context(color_scheme=scheme); pg = parent(c2, ("f", "/items/a9/answer-frame")); wait_state(pg, "open")
        shades.append(inner(pg).evaluate("() => getComputedStyle(document.body).backgroundColor")); fits(f"Yes and No, a {scheme} device", pg); shot(pg, f"10-yes-no-{scheme}"); done(pg); c2.close()
    for scheme in ("light", "dark"):
        c2 = context(color_scheme=scheme); pg = parent(c2, ("f", "/items/a16/answer-frame")); wait_state(pg, "open")
        got = chips(pg)
        check(f"reference links, a {scheme} device: one chip per link beside the ask, opening its page in a new tab", [(c["text"], c["href"], c["target"]) for c in got] == [(x["label"] + " ↗", x["url"], "_blank") for x in REFLINKS], got)
        check(f"reference links, a {scheme} device: each chip's text reads at 4.5:1 or better and is a tap target of at least 24 px", all(c["ratio"] >= 4.5 and c["h"] >= 24 for c in got), got)
        check(f"reference links, a {scheme} device: every chip stays inside the 390 px frame", all(0 <= c["left"] and c["right"] <= 390 for c in got), got)
        fits(f"reference links, a {scheme} device", pg); shot(pg, f"11-reference-links-{scheme}"); done(pg); c2.close()
    check("with no theme asked the frame follows the device", shades == [light[1], dark[1]], (shades, light, dark))

    # ---- 7. who may frame it
    path = "/items/a9/answer-frame"
    pg = ctx.new_page(); said = []; pg.on("console", lambda m: said.append(m.text))
    pg.goto(UNLISTED + "/"); pg.evaluate("(s) => add('f', s)", BOARD + path); pg.wait_for_timeout(3000)
    drawn = [f for f in pg.frames if f.url.startswith(BOARD) and f.query_selector("#aframe")]
    check("an unlisted parent cannot frame it: nothing drawn, no message, and the browser names frame-ancestors", drawn == [] and pg.evaluate("window.got") == [] and any("frame-ancestors" in s for s in said), (drawn, pg.evaluate("window.got"), said))
    pg.close()
    pg = ctx.new_page(); said = []; pg.on("console", lambda m: said.append(m.text))
    from urllib.parse import quote
    pg.goto(UNLISTED + "/"); pg.evaluate("(s) => add('mid', s)", LISTED + "/?frame=" + quote(BOARD + path, safe="")); pg.wait_for_timeout(3000)
    mid = pg.query_selector("#mid").content_frame()
    drawn = [f for f in pg.frames if f.url.startswith(BOARD) and f.query_selector("#aframe")]
    check("nor a listed parent that an unlisted page frames", drawn == [] and mid.evaluate("window.got") == [] and any("frame-ancestors" in s for s in said), (drawn, mid.evaluate("window.got"), said))
    pg.close()
    check("nothing was recorded by any of it", answers(9) == [], answers(9))
    ctx.close()

    lapse = context(); pg = parent(lapse, ("f", "/items/a14/answer-frame")); wait_state(pg, "closed")
    inner(pg).evaluate("() => { window.drawnClosed = true }")
    lapse.clear_cookies(); reread(pg, 14); wait_state(pg, "signed_out")
    off(14, OLD); lapse.add_cookies([cookie()]); reread(pg, 14); wait_state(pg, "closed")
    check("first drawn closed, the sign-in run out and back: it reads again without loading anew, the older answer not shown", answered_by not in body_text(pg) and inner(pg).evaluate("() => window.drawnClosed === true"), body_text(pg))
    done(pg); lapse.close()
    lapse = context(); pg = parent(lapse, ("f", "/items/a7/answer-frame")); wait_state(pg, "open")
    card(pg, "Ship"); inner(pg).fill("form.hanswer textarea", "kept over a sign-in that ran out")
    lapse.clear_cookies(); reread(pg, 7); wait_state(pg, "signed_out")
    t = body_text(pg)
    check("first drawn open, the sign-in run out: the frame says signed out, with a link to the item and no word of it", i18n.EN["frame.signed_out"] in t and "zebraword" not in t and inner(pg).query_selector("form, input, button, textarea") is None, t)
    fits("signed out", pg); shot(pg, "11-signed-out")
    lapse.add_cookies([cookie()]); reread(pg, 7); wait_state(pg, "open"); pg.wait_for_timeout(500)
    check("…signed in again, the pick and the note are still there and it can be answered", look(pg)["note"] == "kept over a sign-in that ran out" and "Ship" in look(pg)["pick"] and look(pg)["send"], look(pg))
    done(pg); lapse.close()

    # ---- 8. a Korean frame: the item's own words in Korean, open and answered; a tap records the stored label
    from decimal import Decimal
    from stackshot.core import config as cfg
    from stackshot.service import translate
    KO = chr(0xBC88) + chr(0xC5ED)          # two Hangul syllables: what the fake model puts before every line
    def model(system, user, max_tokens):
        return translate.Reply("\n".join(f"{m.group(1)}| {KO} {m.group(2)}" for m in map(re.compile(r"^(\d+)\| (.*)$").match, user.splitlines()) if m), 100, 100, "end_turn")
    (T / "locale").mkdir()
    (T / "locale/ko.json").write_text(json.dumps({"item.show_original": KO}), encoding="utf-8")
    cfg.CFG.setdefault("ui", {})["locale_dir"] = str(T / "locale")      # from here on: with a Korean catalog the board's own default is Korean
    opts = [{**o, "line": "Ship it to everyone now"} if o["label"] == "Ship" else o for o in OPTS]      # the translator sends no line under 12 Latin letters (docs/item-translation.md), so every line here is longer
    item(18, opts=opts)
    translate.Translator(model, kind="daily", cap=lambda: Decimal(100), model_id=translate.DEFAULT_MODEL).item("a18", rd(18))
    reads_korean = lambda words, text: [w for w in words if f"{KO} {w}".lower() not in text.lower()]      # the words that are not in Korean
    korean = context(has_touch=True)
    pg = parent(korean, ("f", "/items/a18/answer-frame?lang=ko")); wait_state(pg, "open")
    t = body_text(pg)
    words = ["whether to ship zebraword", *[o["label"] for o in opts], *[o["line"] for o in opts]]
    assert all(translate.wants(o["line"]) for o in opts), opts      # a line the translator does not send would read in English by design
    check("a Korean frame, open: the question, the option labels and their lines read in Korean", reads_korean(words, t) == [], (reads_korean(words, t), t))
    fits("a Korean frame, open", pg); shot(pg, "12-korean-open")
    inner(pg).tap("form.hanswer button[name=choice]:has-text('Wait')"); wait_state(pg, "answered")
    got = [a.get("choice") for a in answers(18)]
    check("a Korean frame, a tapped option: the recorded answer is the stored label, not the translation", got == ["Wait"], got)
    inner(pg).wait_for_selector("form.hanswer", state="detached", timeout=8000); pg.wait_for_timeout(800)
    t = body_text(pg)
    words = ["whether to ship zebraword", "Wait", OPTS[0]["line"]]
    check("a Korean frame, answered: the question and the picked option read in Korean", reads_korean(words, t) == [], (reads_korean(words, t), t))
    fits("a Korean frame, answered", pg); shot(pg, "13-korean-answered"); done(pg); korean.close()

    # ---- 9. one press, as a member who is not the first
    del cfg.CFG["ui"]["locale_dir"]      # English again
    cfg.CFG["members"] = [{"name": "Oliver", "emails": [EMAIL]}, {"name": "Pat", "emails": [PAT]}]
    _uiprefs.set_frame_origins(PAT, [LISTED])
    PATS = "Decide: Pat to ship zebraword or not · Recommend: ship · Stakes: none either way · By: no date"
    PATS2 = "Decide: Pat to ship the rewritten question or not · Recommend: ship · Stakes: none either way · By: no date"
    for i in (20, 21, 22, 25, 26, 27, 28, 30, 31): item(i, ask=PATS)
    item(23, ask="", opts=None, needs=[])
    item(24, ask=PATS, opts=[{"label": "A" * 40, "line": LONG, "recommended": True}, {"label": "B", "line": LONG, "recommended": False}])
    def as_pat(**kw):
        c = br.new_context(viewport={"width": 390, "height": 900}, ignore_https_errors=True, has_touch=True, **kw); c.add_cookies([cookie(PAT)]); return c
    button = "form.hanswer button[name=choice]:has-text('Ship')"
    heights = lambda pg, fid="f": inner(pg, fid).evaluate("() => [...document.querySelectorAll('form.hanswer button[name=choice]')].map(b => b.getBoundingClientRect().height)")

    pat = as_pat()
    pat.add_init_script("if (location.search.includes('surface=early')) addEventListener('DOMContentLoaded', () => { const b = document.querySelector('form.hanswer button[name=choice]'); if (b) { window.early = true; b.click() } })")
    pg = parent(pat, ("f", "/items/a20/answer-frame?surface=early")); wait_state(pg, "open")
    pg.wait_for_timeout(1500)
    check("a press just after the frame is drawn does nothing", inner(pg).evaluate("() => window.early === true") and answers(20) == [] and msgs(pg)[-1]["state"] == "open", (answers(20), msgs(pg)[-1]))
    got = heights(pg)
    check("one press: a button per option, each 44 px tall or more, no card to pick and no Confirm", len(got) == 3 and min(got) >= 44 and inner(pg).query_selector("form.hanswer input[name=choice], form.hanswer button.done") is None, got)
    check("...the note box and Send stay, Send off until there is a note", look(pg) == {"pick": "", "note": "", "send": False, "busy": False}, look(pg))
    fits("one press, open", pg); shot(pg, "14-one-press")
    pressed = lambda: pg.evaluate("window.pressed")
    at = inner(pg).query_selector(".hq").bounding_box(); before = len(pressed())
    pg.mouse.move(at["x"] + 8, at["y"] + 8); pg.mouse.down(); pg.wait_for_timeout(200)
    held = pressed()[before:]
    check("a press that began, not yet let go: the parent is told once, by the frame, with the item's key and nothing else", held == [{"origin": BOARD, "frame": "f", "data": {**PRESSED, "item": "a20"}}], held)
    pg.mouse.up(); pg.wait_for_timeout(200)
    check("...and nothing more on release", len(pressed()) == before + 1 and answers(20) == [], (pressed(), answers(20)))
    inner(pg).fill("form.hanswer textarea", "a note with the press")
    inner(pg).tap(button); wait_state(pg, "answered"); pg.wait_for_timeout(500)
    check("a touch on an option tells the parent too", [x["data"] for x in pressed()[before + 1:]][-1:] == [{**PRESSED, "item": "a20"}], pressed()[before:])
    a = answers(20)
    check("one press records one answer, with the note, by the member who pressed", len(a) == 1 and a[0].get("choice") == "Ship" and a[0].get("text") == "a note with the press" and a[0].get("by") == "Pat" and a[0].get("via") == "board", a)
    done(pg)

    pg = parent(pat, ("f", "/items/a21/answer-frame"), ("g", "/items/a21/answer-frame")); wait_state(pg, "open"); wait_state(pg, "open", "g"); pg.wait_for_timeout(700)
    posts = []; pg.on("request", lambda r: posts.append(r.url) if r.method == "POST" and r.url.endswith("/items/a21/answer") else None)
    inner(pg).evaluate("() => { const b = document.querySelectorAll('form.hanswer button[name=choice]'); b[0].click(); b[0].click(); b[1].click() }")
    wait_state(pg, "sending", "g", 5000)
    check("a send under way locks every button, in the frame beside it too", all(inner(pg, fid).evaluate("() => [...document.querySelectorAll('form.hanswer button')].every(b => b.disabled)") for fid in ("f", "g")))
    wait_state(pg, "answered"); wait_state(pg, "answered", "g"); pg.wait_for_timeout(500)
    a = answers(21)
    check("a double press, and another button's after it, send once and record one answer", len(posts) == 1 and len(a) == 1 and a[0].get("choice") == "Wait" and a[0].get("by") == "Pat", (posts, a))
    done(pg)

    pg = parent(pat, ("f", "/items/a22/answer-frame")); wait_state(pg, "open"); pg.wait_for_timeout(700)
    item(22, ask=PATS2); inner(pg).tap(button); wait_state(pg, "changed")
    check("one press on a question rewritten since it was drawn records nothing and says changed", answers(22) == [] and i18n.EN["frame.changed"] in body_text(pg), (answers(22), body_text(pg)))
    done(pg)

    pg = parent(pat, ("f", "/items/a23/answer-frame")); wait_state(pg, "closed")
    inner(pg).evaluate("() => new MutationObserver(() => { const b = document.querySelector('form.hanswer button[name=choice]'); if (b && !window.early) { window.early = true; setTimeout(() => { window.wasOff = b.disabled; b.click() }, 20) } }).observe(document.getElementById('afbody'), {childList: true})")
    pg.wait_for_timeout(1500)      # no half second left over from the load: the buttons' own is what holds and frees them
    item(23, ask=PATS); pg.evaluate("(m) => send('f', m)", {**ASKD, "do": "refresh"}); wait_state(pg, "open"); pg.wait_for_timeout(1500)
    check("a press just after the buttons are swapped in does nothing", inner(pg).evaluate("() => window.early === true && window.wasOff === true") and answers(23) == [], answers(23))
    free = inner(pg).query_selector("form.hanswer button[name=choice]:not([disabled])") is not None
    check("...half a second on the swapped-in buttons are on", free)
    if free: inner(pg).tap(button); wait_state(pg, "answered")
    check("...and a press answers", [(x.get("choice"), x.get("by")) for x in answers(23)] == [("Ship", "Pat")], answers(23))
    done(pg)

    served = pat.request.get(BOARD + "/items/a25/answer-frame").text()
    tags = re.findall(r'<button[^>]*name="choice"[^>]*>', served)
    check("the page is served with the option buttons off", len(tags) == 3 and all(x.endswith(" disabled>") for x in tags), tags)

    pg = parent(pat, ("f", "/items/a25/answer-frame")); wait_state(pg, "open"); pg.wait_for_timeout(800)
    box_of = lambda label: inner(pg).query_selector(f"form.hanswer button[name=choice]:has-text('{label}')").bounding_box()
    mid_of = lambda b: (b["x"] + b["width"] / 2, b["y"] + b["height"] / 2)
    ship, wait = mid_of(box_of("Ship")), mid_of(box_of("Wait"))
    for to in (wait, (ship[0], 880)):
        pg.mouse.move(*ship); pg.mouse.down(); pg.mouse.move(*to, steps=5); pg.mouse.up()
    cdp = pat.new_cdp_session(pg)
    touch = lambda kind, at=None: cdp.send("Input.dispatchTouchEvent", {"type": kind, "touchPoints": [{"x": at[0], "y": at[1]}] if at else []})
    touch("touchStart", ship); touch("touchMove", (ship[0], ship[1] + 60)); touch("touchMove", (ship[0], ship[1] + 160)); touch("touchEnd")
    pg.wait_for_timeout(1500)
    check("a press that slips off its button sends nothing, by mouse or by touch", answers(25) == [] and msgs(pg)[-1]["state"] == "open", answers(25))

    inner(pg).evaluate("() => addEventListener('resize', () => { window.early = true; const b = document.querySelector('form.hanswer button[name=choice]'); window.wasOff = b.disabled; b.click() }, {once: true})")
    pg.evaluate("() => { document.getElementById('f').style.width = '340px' }"); pg.wait_for_timeout(100)
    pg.mouse.move(*mid_of(box_of("Ship"))); pg.mouse.down(); pg.wait_for_timeout(900); pg.mouse.up(); pg.wait_for_timeout(1500)
    check("a frame resized under the finger holds its buttons off again", inner(pg).evaluate("() => window.early === true && window.wasOff === true"))
    check("a press begun while they are held off and let go later sends nothing", answers(25) == [] and msgs(pg)[-1]["state"] == "open", answers(25))

    COVER = "() => { const d = document.createElement('div'); d.id = 'cover'; d.style.cssText = 'position:fixed;inset:0;pointer-events:none;background:%s'; document.body.appendChild(d) }"
    REARM = ("() => { window.rearmed = false; const o = new MutationObserver(() => { const b = document.querySelector('form.hanswer button[name=choice]'); if (b.disabled) { window.rearmed = true; o.disconnect(); b.click() } }); "
             "o.observe(document.getElementById('afbody'), {subtree: true, attributes: true, attributeFilter: ['disabled']}) }")
    covers = (("under a see-through layer", COVER % "transparent", "() => document.getElementById('cover').remove()"),
              ("under a faint layer", COVER % "rgba(255,0,0,.02)", "() => document.getElementById('cover').remove()"),
              ("faded out", "() => { document.getElementById('f').style.opacity = '0.01' }", "() => { document.getElementById('f').style.opacity = '' }"),
              ("scaled down", "() => { document.getElementById('f').style.transform = 'scale(0.9)' }", "() => { document.getElementById('f').style.transform = '' }"))
    for what, lay, lift in covers:
        pg.evaluate(lay); pg.wait_for_timeout(800)
        inner(pg).click(button); pg.wait_for_timeout(1500)
        check(f"buttons {what}: a press sends nothing and the frame says so", answers(25) == [] and i18n.EN["frame.covered"] in body_text(pg), (answers(25), body_text(pg)))
        inner(pg).evaluate(REARM); pg.evaluate(lift); pg.wait_for_timeout(1000)
        check(f"...no longer {what}: the buttons are held off again before they take a press", inner(pg).evaluate("() => window.rearmed === true") and answers(25) == [], answers(25))
    check("...uncovered, the line goes", i18n.EN["frame.covered"] not in body_text(pg), body_text(pg))
    inner(pg).tap(button); wait_state(pg, "answered")
    check("...and the press answers", [x.get("choice") for x in answers(25)] == ["Ship"], answers(25))
    done(pg)

    pg = parent(pat, ("f", "/items/a26/answer-frame"), ("g", "/items/a27/answer-frame")); wait_state(pg, "open"); wait_state(pg, "open", "g"); pg.wait_for_timeout(800)
    inner(pg, "g").tap(button); wait_state(pg, "answered", "g"); pg.wait_for_timeout(700)
    check("several frames on one page: a press answers only its own item", [x.get("choice") for x in answers(27)] == ["Ship"] and answers(26) == [] and msgs(pg)[-1]["state"] == "open"
          and inner(pg).query_selector("form.hanswer button[name=choice]:not([disabled])") is not None, (answers(26), answers(27), msgs(pg)[-1]))
    done(pg)

    pg = parent(pat, ("f", "/items/a30/answer-frame")); wait_state(pg, "open"); pg.wait_for_timeout(800)
    mid = mid_of(box_of("Ship"))
    pg.mouse.move(*mid); pg.mouse.down(); pg.evaluate("() => { document.getElementById('f').style.width = '340px' }"); pg.wait_for_timeout(900)
    under = box_of("Ship")
    pg.mouse.up(); pg.wait_for_timeout(1500)
    check("a press begun on a ready button, the frame resized under it, let go later: nothing is sent", under["x"] < mid[0] < under["x"] + under["width"] and under["y"] < mid[1] < under["y"] + under["height"]
          and answers(30) == [] and msgs(pg)[-1]["state"] == "open", (mid, under, answers(30)))
    done(pg)

    for what, hidden in (("the frame", "document.getElementById('f')"), ("the page around it", "document.body")):
        pg = parent(pat, ("f", "/items/a31/answer-frame")); wait_state(pg, "open"); pg.wait_for_timeout(800)
        mid = mid_of(box_of("Ship"))
        pg.evaluate(f"() => {{ {hidden}.style.display = 'none' }}"); pg.wait_for_timeout(800)
        pg.evaluate(f"() => {{ {hidden}.style.display = '' }}"); pg.wait_for_timeout(30)
        pg.mouse.click(*mid); pg.wait_for_timeout(1500)
        check(f"{what} hidden and shown again: a press at once sends nothing", answers(31) == [] and msgs(pg)[-1]["state"] == "open", answers(31))
        done(pg)

    # every answer that sends no draft is one press, also one nobody recommends and the consent step's; the same hold keeps a press just after the draw from sending
    item(33, ask="Decide: Pat to ship zebraword or not · Stakes: none either way · By: no date", opts=None)
    item(34, ask="", opts=None, needs=[], wait_kind="anchor", wait_anchor="gmail:0123456789abcdef", wait_event="a reply", mover="home-other", watch={"set_at": now - 3600}, draft="a text the consent answer does not send",
         consent={"source": "the mail thread", "condition": "a reply", "item": "a34", "member": "Pat", "state": "asked", "may_cross": "none"})
    for i, what, label in ((33, "Yes and No with nothing recommended", "No"), (34, "a consent step", "Decline")):
        pg = parent(pat, ("f", f"/items/a{i}/answer-frame?surface=early")); wait_state(pg, "open"); pg.wait_for_timeout(1500)
        check(f"{what}: buttons, no Confirm, and a press just after the draw sends nothing", inner(pg).evaluate("() => window.early === true") and answers(i) == []
              and inner(pg).query_selector("form.hanswer input[name=choice], form.hanswer button.done") is None, answers(i))
        inner(pg).tap(f"form.hanswer button[name=choice]:has-text('{label}')"); wait_state(pg, "answered")
        check("...one press records it", [(x.get("choice"), x.get("by")) for x in answers(i)] == [(label, "Pat")], answers(i))
        done(pg)

    item(32, ask=PATS, draft="Dear zebraword,\nthe text this answer sends.")
    pg = parent(pat, ("f", "/items/a32/answer-frame")); wait_state(pg, "open"); pg.wait_for_timeout(800)
    inner(pg).click("details summary .dlab"); pg.wait_for_timeout(500)
    read = inner(pg).query_selector("#afbody details")
    check("an answer that sends a draft: the draft's text is readable in the block before Confirm", read is not None and "the text this answer sends." in read.inner_text()
          and inner(pg).query_selector("form.hanswer button[name=choice]") is None and not look(pg)["send"], (read and read.inner_text(), look(pg)))
    card(pg, "Ship"); pg.wait_for_timeout(1500)
    check("...the first press on an option sends nothing", answers(32) == [] and msgs(pg)[-1]["state"] == "open", answers(32))
    press(pg); wait_state(pg, "answered")
    check("...and Confirm records it", [(x.get("choice"), x.get("by")) for x in answers(32)] == [("Ship", "Pat")], answers(32))
    done(pg)

    # every answer that sends a draft is pick, read, Confirm, also beside a consent record and where the Gmail draft holds the text; with no text on the item there is nothing to press
    mail = "https://mail.google.com/mail/u/0/#drafts/abc"
    linked = [{"label": "Gmail draft", "url": mail}]
    head = {"to": "someone@example.org", "in_gmail_draft": True}
    text = "the text this answer sends."
    item(35, ask=PATS, draft=f"Dear zebraword,\n{text}", wait_kind="anchor", wait_anchor="gmail:0123456789abcdef", wait_event="a reply", mover="home-other", watch={"set_at": now - 3600},
         consent={"source": "the mail thread", "condition": "a reply", "item": "a35", "member": "Pat", "state": "asked", "may_cross": "none"})
    item(36, ask=PATS, draft=f"Dear zebraword,\n{text}", draft_head=head, links=linked)
    item(40, ask=PATS, draft=f"Dear zebraword,\n{text}", links=linked)
    for i, what, goes in ((35, "a decision written beside a consent record", False), (36, "a text the draft head says is in Gmail", True), (40, "a draft whose Gmail draft is linked", True)):
        pg = parent(pat, ("f", f"/items/a{i}/answer-frame")); wait_state(pg, "open"); pg.wait_for_timeout(800)
        inner(pg).click("details summary .dlab"); pg.wait_for_timeout(500)
        read = inner(pg).query_selector("#afbody details")
        check(f"{what}: the text is readable before Confirm, and the block says which copy goes out", read is not None and text in read.inner_text() and (i18n.EN["frame.gmail_goes"] in body_text(pg)) == goes
              and inner(pg).query_selector("form.hanswer button[name=choice]") is None and inner(pg).query_selector("form.hanswer button.done") is not None and not look(pg)["send"], body_text(pg))
        card(pg, "Ship"); pg.wait_for_timeout(1500)
        check("...the first press sends nothing", answers(i) == [] and msgs(pg)[-1]["state"] == "open", answers(i))
        press(pg); wait_state(pg, "changed" if i == 35 else "answered")      # the consent question stands after the decision beside it is answered
        check("...and Confirm records it", [(x.get("choice"), x.get("by")) for x in answers(i)] == [("Ship", "Pat")], answers(i))
        done(pg)
    send = [{"label": "Send", "line": "Send it", "recommended": True}, {"label": "Wait", "line": "Not yet", "recommended": False}]
    item(37, ask=PATS, draft_head=head, links=linked)
    item(38, ask=PATS, opts=send, links=linked)
    item(39, ask=f"Decide: Pat to send [the zebraword note]({mail}) or not · Recommend: send · Stakes: none · By: no date", opts=send)
    for i, what in ((37, "a draft head that says Gmail, with no text"), (38, "a Gmail draft link and no draft"), (39, "a Gmail draft link in the ask and no draft")):
        pg = parent(pat, ("f", f"/items/a{i}/answer-frame")); wait_state(pg, "open"); pg.wait_for_timeout(800)
        hrefs = inner(pg).eval_on_selector_all("#afbody a", "els => els.map(a => a.getAttribute('href'))")
        check(f"{what}: no Send, Confirm or option to press, only links to read it and to answer on the item", inner(pg).query_selector("#afbody form, #afbody button, #afbody input, #afbody textarea") is None
              and i18n.EN["frame.no_text"] in body_text(pg) and mail in hrefs and f"/items/a{i}" in hrefs and answers(i) == [], (hrefs, body_text(pg)))
        fits(what, pg); done(pg)
    # an option that offers to send or post, with no text on the item: nothing to press, wherever the text is, and only a link to answer on the item
    yes_send = "Decide: Pat to send the zebraword note or not · Recommend: send · Stakes: none · By: no date"
    post = [{"label": "Go", "line": "Post the zebraword note today", "recommended": True}, {"label": "Wait", "line": "Not yet", "recommended": False}]
    thread = "https://mail.google.com/mail/u/0/#all/abc"
    other_language = chr(0xCD08) + chr(0xC548)      # "draft" in Korean
    cases = ((41, "the text in an unlabelled Gmail thread", {"opts": send, "links": [{"label": "Thread", "url": thread}]}),
             (42, "the text only in a document", {"opts": send, "links": [{"label": "Doc", "url": "https://docs.google.com/document/d/abc/edit"}]}),
             (43, "a Gmail draft linked only in the description", {"opts": send, "description": f"The text: {mail}"}),
             (44, "a Gmail draft linked only in the next steps", {"opts": send, "next": f"home-other: finish the text at {mail}"}),
             (45, "a draft link labelled in another language", {"opts": send, "links": [{"label": other_language, "url": thread}]}),
             (46, "a Yes and No question that asks to send", {"ask": yes_send, "opts": None}),
             (47, "an option whose line says it posts", {"opts": post}))
    for i, what, fields in cases:
        item(i, **{"ask": PATS, **fields})
        pg = parent(pat, ("f", f"/items/a{i}/answer-frame")); wait_state(pg, "open"); pg.wait_for_timeout(800)
        hrefs = inner(pg).eval_on_selector_all("#afbody a", "els => els.map(a => a.getAttribute('href'))")
        check(f"{what}: no button or form, a link to the item", inner(pg).query_selector("#afbody form, #afbody button, #afbody input, #afbody textarea") is None
              and i18n.EN["frame.no_text"] in body_text(pg) and f"/items/a{i}" in hrefs and answers(i) == [], (hrefs, body_text(pg)))
        fits(what, pg); done(pg)

    # the first press on an option of a draft answer shows the draft open beside Confirm and sends nothing
    item(48, ask=PATS, draft=f"Dear zebraword,\n{text}")
    pg = parent(pat, ("f", "/items/a48/answer-frame")); wait_state(pg, "open"); pg.wait_for_timeout(800)
    posts = []; pg.on("request", lambda r: posts.append(r.url) if r.method == "POST" and r.url.endswith("/items/a48/answer") else None)
    shut = inner(pg).query_selector("#afbody details[open]") is None
    card(pg, "Ship"); pg.wait_for_timeout(1500)
    read = inner(pg).query_selector("#afbody details[open]")
    check("the first press shows the draft open beside Confirm", shut and read is not None and text in read.inner_text() and look(pg)["send"], (shut, body_text(pg)))
    check("...and sends nothing", posts == [] and answers(48) == [] and msgs(pg)[-1]["state"] == "open", (posts, answers(48)))
    fits("a draft opened by a pick", pg); done(pg)

    # with no draft the whole question is read, never the label: words that send or post anywhere in it leave only a link, a plain decision stays one press
    ko = lambda codes: " ".join("".join(chr(int(w[i:i + 4], 16)) for i in range(0, len(w), 4)) for w in codes.split())
    kim_send = ko("AE40C5D0AC8C ACACC801C11CB97C BCF4B0BCAE4CC694")           # shall we send Kim the quote
    ko_yes, ko_approve, ko_proceed = ko("B124"), ko("C2B9C778"), ko("C9C4D589")
    send_q = "Decide: Pat to send the zebraword note or not · Recommend: send · Stakes: none · By: no date"
    pair = lambda label, line="Go on": [{"label": label, "line": line, "recommended": True}, {"label": "Wait", "line": "Not yet", "recommended": False}]
    linked_only = [(label, {"ask": send_q, "opts": pair(label)}) for label in ("Confirm", "Proceed", "Do it", "Accept", "Sure", "Approved", "Okay", "Yep", "A. Yes")]
    linked_only += [(label, {"ask": f"Decide: Pat: {kim_send}", "opts": pair(label)}) for label in (ko_yes, ko_approve, ko_proceed)]
    linked_only += [(line, {"opts": pair("A", line)}) for line in (
        "Send back the signed NDA to Acme.", "Reply back to Kim with this.", "Publish it on the site.", "Tweet the launch note.", "DM Kim the number.", "Deliver it to Acme.",
        ko("AE40C5D0AC8C D68CC2E0D569B2C8B2E4"), ko("BE14B85CADF8C5D0 AC8CC2DCD569B2C8B2E4"), ko("C11CBA85BCF8C744 C804B2ECD569B2C8B2E4"))]
    plain_ask = "Decide: Pat to say whether to go on · Recommend: yes · Stakes: none · By: no date"
    linked_only += [("the send only in the stakes", {"ask": "Decide: Pat to say whether to go on · Recommend: yes · Stakes: we send Kim the quote · By: no date", "opts": None}),
                    ("the send only in a next step", {"ask": plain_ask, "opts": None, "next": "home-other: send Kim the quote"}),
                    ("the send only in a next step, in Korean", {"ask": plain_ask, "opts": None, "next": f"home-other: {kim_send}"})]
    plain = [("keep or rebuild", {"ask": "Decide: Pat to say whether to keep the old index or rebuild it · Recommend: keep · Stakes: an hour of slow search · By: no date", "opts": pair("Keep", "Leave it as it is")}),
             ("which region", {"ask": "Decide: Pat to say which region the new database runs in · Recommend: Seoul · Stakes: latency · By: no date", "opts": pair("Seoul", "Run it in Seoul")}),
             ("a plan to buy", {"ask": "Decide: Pat to say whether to buy the $20 a month plan · Recommend: yes · Stakes: $240 a year · By: no date", "opts": None}),
             ("stale branches", {"ask": "Decide: Pat to say whether to delete the stale branches · Recommend: yes · Stakes: they are merged · By: no date", "opts": None, "next": "home-other: delete them and record the count"}),
             ("when to merge", {"ask": "Decide: Pat to say whether to merge now or after the release · Recommend: after · Stakes: none · By: no date", "opts": pair("Now", "Merge it today")}),
             ("a Korean question", {"ask": f"Decide: Pat: {ko('C0C8 C0C9C778C744 B2E4C2DC B9CCB4E4AE4CC694')}", "opts": pair(ko_yes, ko("C9C4D589D569B2C8B2E4"))})]
    wrong = []
    for n, (what, fields, sends) in enumerate([(w, f, False) for w, f in linked_only] + [(w, f, True) for w, f in plain]):
        item(100 + n, **{"ask": PATS, **fields})
        html = pat.request.get(f"{BOARD}/items/a{100 + n}/answer-frame").text().split('<div id="afbody">')[1].split('<div id="afmsg"')[0]
        if not (('name="choice"' in html) if sends else (i18n.EN["frame.no_text"] in html and "<form" not in html and "<button" not in html)):
            wrong.append((what, "one press" if not sends else "no button"))
    check(f"no draft: each of {len(linked_only)} questions that send or post is link-only, each of {len(plain)} plain ones is one press", wrong == [], wrong)

    # the recipient the reader saw is part of the question: changed before Confirm, the press is refused
    item(49, ask=PATS, draft=f"Dear zebraword,\n{text}", draft_head={"to": "kim@example.org"})
    pg = parent(pat, ("f", "/items/a49/answer-frame")); wait_state(pg, "open"); pg.wait_for_timeout(800)
    card(pg, "Ship"); item(49, ask=PATS, draft=f"Dear zebraword,\n{text}", draft_head={"to": "lee@example.org"}); press(pg); wait_state(pg, "changed")
    check("a recipient changed between reading and Confirm records nothing and says changed", answers(49) == [] and i18n.EN["frame.changed"] in body_text(pg), (answers(49), body_text(pg)))
    done(pg)

    # every redraw starts the half second again: a press made the moment the buttons are back sends nothing
    again = "() => { window.early = false; new MutationObserver((_, o) => { const b = document.querySelector('form.hanswer button[name=choice]'); if (b) { o.disconnect(); window.early = true; setTimeout(() => { window.wasOff = b.disabled; b.click() }, 20) } }).observe(document.getElementById('afbody'), {childList: true}) }"
    pg = parent(pat, ("f", "/items/a28/answer-frame")); wait_state(pg, "open"); pg.wait_for_timeout(800)
    posts = []; pg.on("request", lambda r: posts.append(r.url) if r.method == "POST" and r.url.endswith("/items/a28/answer") else None)
    pat.route("**/items/a28/answer", lambda route: route.abort())
    inner(pg).evaluate("() => new MutationObserver((_, o) => { const b = document.querySelector('form.hanswer button[name=choice]'); if (document.querySelector('#afmsg .isent')) { o.disconnect(); window.wasOff = b.disabled; b.click() } }).observe(document.getElementById('afmsg'), {childList: true})")
    inner(pg).tap(button); inner(pg).wait_for_selector("#afmsg .isent.warn", timeout=8000); pg.wait_for_timeout(1500)
    check("a press the moment the buttons come back from a failed send sends nothing", len(posts) == 1 and inner(pg).evaluate("() => window.wasOff === true") and answers(28) == [], (posts, answers(28)))
    pat.unroute("**/items/a28/answer")
    pat.clear_cookies(); reread(pg, 28); wait_state(pg, "signed_out")
    inner(pg).evaluate(again); pat.add_cookies([cookie(PAT)]); reread(pg, 28); wait_state(pg, "open"); pg.wait_for_timeout(1500)
    check("a press the moment the buttons are drawn again in place sends nothing", inner(pg).evaluate("() => window.early === true && window.wasOff === true") and len(posts) == 1 and answers(28) == [], (posts, answers(28)))
    done(pg)

    # a change of height inside the frame that moves the buttons holds them off again, so a finger aimed at one button cannot send the one that moved under it
    moves = (("a block grown above the buttons", "(d) => { const b = document.createElement('div'); b.style.height = d + 'px'; const f = document.querySelector('form.hanswer'); f.parentNode.insertBefore(b, f) }"),
             ("the buttons moved with the frame's height unchanged", "(d) => { const f = document.querySelector('form.hanswer'); f.style.position = 'relative'; f.style.top = d + 'px' }"))
    for n, (what, move) in enumerate(moves):
        item(50 + n, ask=PATS)
        pg = parent(pat, ("f", f"/items/a{50 + n}/answer-frame")); wait_state(pg, "open"); pg.wait_for_timeout(800)
        aim, above = mid_of(box_of("Ship")), mid_of(box_of("Wait"))
        inner(pg).evaluate(move, aim[1] - above[1]); pg.wait_for_timeout(100)
        under = box_of("Wait")
        pg.mouse.click(*aim); pg.wait_for_timeout(1500)
        check(f"{what}: a press at once, where another button now stands, sends nothing", under["y"] < aim[1] < under["y"] + under["height"] and answers(50 + n) == [] and msgs(pg)[-1]["state"] == "open", (aim, under, answers(50 + n)))
        inner(pg).tap(button); wait_state(pg, "answered")
        check("...half a second on a press answers", [x.get("choice") for x in answers(50 + n)] == ["Ship"], answers(50 + n))
        done(pg)

    # the first press inside a frame that shows less of itself than another on screen: the parent is told which frame while the finger is down, nothing moves, and the press answers
    item(52, ask=PATS); item(53, ask=PATS)
    pg = parent(pat, ("f", "/items/a52/answer-frame"), ("g", "/items/a53/answer-frame")); wait_state(pg, "open"); wait_state(pg, "open", "g"); pg.wait_for_timeout(800)
    low = inner(pg, "g").query_selector("form.hanswer button[name=choice]:has-text('Wait')").bounding_box()
    pg.set_viewport_size({"width": 390, "height": int(low["y"] + low["height"] + 4)}); pg.wait_for_timeout(800)
    shown = pg.evaluate("() => ['f', 'g'].map(i => { const r = document.getElementById(i).getBoundingClientRect(); return (Math.min(r.bottom, innerHeight) - Math.max(r.top, 0)) / r.height })")
    place = lambda: (inner(pg, "g").query_selector("form.hanswer button[name=choice]:has-text('Wait')").bounding_box(), pg.evaluate("scrollY"))
    before, told = place(), len(pg.evaluate("window.pressed"))
    pg.mouse.move(*mid_of(before[0])); pg.mouse.down(); pg.wait_for_timeout(700)
    during, heard = place(), pg.evaluate("window.pressed")[told:]
    pg.mouse.up(); wait_state(pg, "answered", "g")
    check("a first press in the frame that shows less: told of it by that frame, neither the button nor the page moves, and it answers",
          shown[1] < shown[0] and [x["frame"] for x in heard] == ["g"] and during == before and [x.get("choice") for x in answers(53)] == ["Wait"] and answers(52) == [], (shown, before, during, heard, answers(53)))
    done(pg)

    pg = parent(pat, ("f", "/items/a24/answer-frame")); wait_state(pg, "open"); fits("one press, long unbroken words", pg); done(pg)
    pg = pat.new_page(); said = []; pg.on("console", lambda m: said.append(m.text))
    pg.goto(UNLISTED + "/"); pg.evaluate("(s) => add('f', s)", BOARD + "/items/a24/answer-frame"); pg.wait_for_timeout(3000)
    drawn = [f for f in pg.frames if f.url.startswith(BOARD) and f.query_selector("#aframe")]
    check("an unlisted parent cannot frame the buttons: nothing drawn, nothing recorded", drawn == [] and answers(24) == [] and any("frame-ancestors" in s for s in said), (drawn, said))
    pg.close(); pat.close()

    # ---- 10. the app's address, which nobody lists
    cfg.CFG["sessions_proxy"] = {"url": "https://127.0.0.1:1", "host": "sessions.example.test"}
    cfg.CFG["sala_app"] = {"origins": [APP]}
    item(29)
    ctx = context(has_touch=True)
    pg = parent(ctx, ("f", "/items/a29/answer-frame"), origin=APP); wait_state(pg, "open"); pg.wait_for_timeout(800)
    inner(pg).tap("form.hanswer button[name=choice]:has-text('Ship')"); wait_state(pg, "answered")
    check("an admin whose list has only the web chat: in a page at the app's address the frame is drawn, speaks, and one press answers", [x.get("choice") for x in answers(29)] == ["Ship"], answers(29))
    done(pg); ctx.close()
    named = lambda c: c.request.get(BOARD + "/items/a29/answer-frame")
    pat = as_pat()
    got = named(pat)
    check("another member's frame names their own list alone", APP not in got.headers.get("content-security-policy", "") and APP not in got.text(), got.headers.get("content-security-policy"))
    _uiprefs.set_frame_origins(PAT, [])
    check("a person with no list gets no frame", named(pat).status == 404)
    pat.close(); del cfg.CFG["sala_app"], cfg.CFG["sessions_proxy"]

    # ---- every message of the run
    check("every message held exactly the contract's fields and a contract state", seen and all(set(m) == FIELDS and m["state"] in STATES and m["source"] == "stackshot" and m["v"] == 1 and isinstance(m["typing"], bool) and isinstance(m["height"], int) for m in seen),
          [m for m in seen if set(m) != FIELDS or m["state"] not in STATES][:3])
    all_text = json.dumps(seen)
    tokens = [_web_answers._answer_token(EMAIL, f"a{i}") for i in range(1, 16)]
    check("no message held a word of an item, an answer or a token", not any(w in all_text for w in ("zebraword", "titleword", "rewritten", "typed", "changed in the second", "held through", "Drop", "Ship", *tokens)), all_text[:400])
    check("no script error on any page", errors == [], errors)


@contextlib.contextmanager
def stub(*more):
    """tests/answer_frame_stub.py on a free port, stopped at the end: (the address it printed, its port)"""
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0)); port = s.getsockname()[1]
    proc = subprocess.Popen([sys.executable, os.path.join(SCR, "answer_frame_stub.py"), "--port", str(port), *more], stdout=subprocess.PIPE, text=True)
    patience = threading.Timer(90, proc.kill); patience.start()      # a stub that never says ready ends the read below
    try:
        line = proc.stdout.readline().split()
        assert line[:1] == ["ready"], f"the stub server did not start: {line}"
        patience.cancel()
        yield line[1], port
    finally:
        patience.cancel(); proc.terminate()
        try: proc.wait(20)
        except subprocess.TimeoutExpired: proc.kill(); proc.wait()


def stub_proof(br):
    """The throwaway server a phone web view loads: a phone-width browser, its sign-in through a redirect, one press, a draft answer, and the record read back."""
    with stub("--host", "127.0.0.1") as (first, port):
        base = f"http://127.0.0.1:{port}"
        ctx = br.new_context(viewport={"width": 390, "height": 844}, has_touch=True)
        pg = ctx.new_page(); pg.on("pageerror", lambda e: fails.append(f"stub page error: {e}"))
        record = lambda n: ctx.request.get(f"{base}/stub/record/{n}").json()
        def load(url):
            pg.goto(url); pg.wait_for_selector("#aframe[data-state=open]", timeout=15000); pg.wait_for_timeout(800)
        load(first)
        kept = [c for c in ctx.cookies() if c["name"] == _signin._UI_COOKIE]
        check("stub: the frame asked with no sign-in comes back signed in, over http, the cookie not Secure", pg.url == first and len(kept) == 1 and not kept[0]["secure"], (pg.url, kept))
        check("stub: nothing is recorded before the press", record(1)["answers"] == [], record(1))
        pg.tap("form.hanswer button[name=choice]:has-text('Ship')"); pg.wait_for_selector("#aframe[data-state=answered]", timeout=15000)
        got = record(1)
        check("stub: one press at phone width records the answer under the signed-in person's id", [(a["choice"], a["by"], a["via"]) for a in got["answers"]] == [("Ship", got["person"]["id"], "board")] and got["person"] == {"id": "Pat", "email": PAT}, got)
        load(first.replace("/items/1/", "/items/2/"))
        posts = []; pg.on("request", lambda r: posts.append(r.url) if r.method == "POST" else None)
        pg.tap("form.hanswer .acard:has-text('Ship')"); pg.wait_for_timeout(1500)
        check("stub: the first press on an answer that sends a draft sends nothing", posts == [] and record(2)["answers"] == [], (posts, record(2)))
        pg.tap("form.hanswer button[name=act]"); pg.wait_for_selector("#aframe[data-state=answered]", timeout=15000)
        check("stub: ...and Confirm does", len(posts) == 1 and [(a["choice"], a["by"]) for a in record(2)["answers"]] == [("Ship", "Pat")], (posts, record(2)))
        ctx.close()

    class Stay(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, *a, **k): return None
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), Stay)
    with stub("--host", "emulator-host.example") as (first, port):      # as an emulator reaches it: by another name than the one the server listens on
        there = f"http://emulator-host.example:{port}"
        def ask(path, data=None, **headers):
            req = urllib.request.Request(f"http://127.0.0.1:{port}{path}", data=data, headers={"Host": f"emulator-host.example:{port}", **headers})
            try:
                with opener.open(req, timeout=30) as r: return r.status, r.headers, r.read().decode()
            except urllib.error.HTTPError as e: return e.code, e.headers, e.read().decode()
        check("stub: the address it prints is under the name it was given", first == f"{there}/items/1/answer-frame?lang=en", first)
        status, head, _ = ask("/items/1/answer-frame?lang=en")
        to = head.get("location", "")
        check("stub: no sign-in, a redirect whose address a web view's loader takes", status == 302 and re.fullmatch(r"/stub/sign-in\?next=[A-Za-z0-9_./?=&%-]+", to), (status, to))
        status, head, _ = ask(to)
        ck = head.get("set-cookie", "")
        check("stub: the sign-in sends back to the frame with a cookie that http keeps", status == 302 and head.get("location") == "/items/1/answer-frame?lang=en" and "secure" not in ck.lower(), (status, head.get("location")))
        ck = ck.split(";")[0]
        status, _, page = ask("/items/1/answer-frame?lang=en", Cookie=ck)
        field = lambda pat: re.search(pat, page)[1]
        form = urllib.parse.urlencode({"token": field(r'name="token" value="([^"]+)"'), "ref": field(r'data-ref="([^"]+)"'), "choice": "B · Ship", "act": "answer"}).encode()
        kind = {"Cookie": ck, "Accept": "application/json", "Content-Type": "application/x-www-form-urlencoded"}
        status, _, said = ask("/items/1/answer", form, Origin="http://other.example", **kind)
        check("stub: an answer from another origin is refused", status == 403, (status, said))
        status, _, said = ask("/items/1/answer", form, Origin=there, **kind)
        check("stub: an answer posted from the http address is accepted", status == 200 and json.loads(said) == {"sent": "decision"}, (status, said))


try:
    for _ in range(200):
        if srv.started: break
        time.sleep(0.05)
    if not srv.started: print("the test server did not start"); sys.exit(1)
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        try: br = p.chromium.launch()
        except Exception as e:
            print(f"no browser: {str(e).splitlines()[0][:200]}\n  install it once: uvx playwright@1.63.0 install chromium"); sys.exit(1)
        try: run(br); stub_proof(br)
        finally: br.close()
except Exception as e:
    import traceback; traceback.print_exc(); fails.append(f"stopped: {type(e).__name__}")
finally:
    srv.should_exit = True; th.join(timeout=10)
    for s in (LISTED_SRV, APP_SRV, UNLISTED_SRV): s.shutdown(); s.server_close()

print(("ok" if not fails else "FAILED") + f": answer frame check, {len(ran)} checks" + (f", {len(fails)} failed" if fails else "")); sys.stdout.flush(); os._exit(1 if fails else 0)
