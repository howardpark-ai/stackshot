"""Item brief check (a browser; run by .github/workflows/browser.yml, not in the suite loop). The route and what the pages say are tests/brief_scenario.py; this is what only a browser
shows. It starts the server in-process over HTTPS on localhost with a temporary config and fixture data (no live store, no network beyond this machine). A browser signed in with the
board's cookie then checks that:

  - on a wide screen a row opens in a panel on the right (address ?item=<key>), the lists stay beside it, Escape and Back close it, the list keeps its scroll, j and k step;
  - the box of an item with nothing to ask says the step under way and since when, and the full page redraws it without a reload;
  - a pick and a note are one draft with the row's, survive closing, the live refresh and a changed item; a send records one answer and moves on; a send that fails records nothing;
  - at 390 and 360 px it is a bottom sheet that fits, closes by a drag, the dimmed page and Back, and keeps the answer box in view;
  - the "?" shows its words on hover, focus and tap; the full screen page fits and carries the draft there;
  - one answer is sent once, from the panel, the item opened again or the row; a send under way on one item leaves the others alone; a failure or a reply that never comes is said;
  - a brief that cannot be read, and an item that cannot be read again after a send, never leave the page; drafts come back after a reload, the detail view and the full screen view,
    and where the browser keeps nothing leaving is asked about; a pick or a note that no longer fits its item is named or held; in the installed app a title opens the panel;
  - each of those fails when its line is taken out of the script as the page serves it (MUTANTS);
  - item text in Korean in the panel and on the item page, PC and phone width, with the button to the original and back, and English as written;
  - an item with a canvas shows it in the panel in a sandboxed frame whose own script runs, between the question and the choices, on a wide screen and at 390 px;
  - an item whose own text links a canvas of another item shows that canvas in its panel with a link to open it in full, and its card and panel say the ask's one question;
  - after a send the next-item button stands clear of the notice's lines, and the notice does not repeat the head's state;
  - without the script a row leads to the item's page.

The checks run as PARTS (at the end of the file), side by side, each in a process of its own with its own store, server and browser.

    tests/run-suite brief_check     → exit 0 / 1
    (the browser, once per machine: uvx playwright@1.63.0 install chromium)
    BRIEF_SHOTS=<folder> also saves screenshots there."""
import functools, hashlib, json, logging, os, pathlib, re, socket, ssl, subprocess, sys, threading, time
from decimal import Decimal
SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _scratch, _instance, _env, _parts
tmp = _scratch.mkdtemp(prefix="briefchk-"); T = pathlib.Path(tmp)
SHOTS = os.environ.get("BRIEF_SHOTS", "")
EMAIL = "oliver@example.org"

subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "1", "-subj", "/CN=localhost", "-addext", "subjectAltName=DNS:localhost,IP:127.0.0.1",
                "-keyout", str(T / "tls.key"), "-out", str(T / "tls.crt")], check=True, capture_output=True)
with socket.socket() as s:
    s.bind(("127.0.0.1", 0)); PORT = s.getsockname()[1]
BOARD = f"https://localhost:{PORT}"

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
ASK = "Decide: whether to ship the next version of the sample app · Recommend: ship · Stakes: the users wait another week otherwise · By: no date"
OPTS = [{"label": "Wait", "line": "Wait for the next release window", "recommended": False}, {"label": "Ship", "line": "Ship it now as it is", "recommended": True},
        {"label": "Drop", "line": "Drop the feature for this version", "recommended": False}]
DESC = "\n".join(f"- background fact number {n}: the sample app has a part that this line describes in a few words" for n in range(1, 9))
LONG = "https://example.org/" + "averyveryveryunbrokenaddress" * 5


def item(i, ask=ASK, opts=OPTS, description=DESC, subject=None, **meta):
    m = {"owner": OWNER, "project": "projects/alpha", "next": "the next step", **meta}
    if ask: m.update(needs=["decision"], ask=ask)
    if opts: m["options"] = opts
    (T / f"store/a/{i}.json").write_text(json.dumps({"id": str(i), "subject": f"[home] {subject or f'sample question a{i}'}", "description": description, "status": "open",
                                                     "updated": now - 3600 - i, "state_updated": now - 3600 - i, "confirmed": now - 3600, "metadata": m}))


for i in range(1, 7):
    item(i, answers=[{"ts": now - 90000, "kind": "decision", "choice": "Wait", "text": "not this week", "via": "board"}] if i == 1 else [])
item(7, ask=None, opts=None, state="your-step", step="run the one line `true`", needs=["home-here"])
LONG_ITEM = dict(ask=f"Decide: whether {LONG} · Recommend: yes · Stakes: {LONG} · By: no date", subject="an item with " + LONG, description=f"- {LONG}\n\n```\n{LONG}\n```",
                 opts=[{"label": "A" * 60, "line": LONG, "recommended": True}, {"label": "B", "line": LONG, "recommended": False}])
item(8, **LONG_ITEM)
for i in range(10, 40): item(i, ask=None, opts=None, subject=f"work under way a{i}")
(T / "store/next-id").write_text("1000"); (T / "store/anchors.json").write_text("{}")
(T / "brain/projects/alpha.md").write_text("---\ntitle: Alpha\n---\n\n# Alpha\n")


def git(*a): subprocess.run(["git", "-C", str(T / "store"), "-c", "user.name=t", "-c", "user.email=t@example.invalid", *a], check=True, capture_output=True)


git("init", "-q"); git("add", "-A"); git("commit", "-q", "-m", "fixture")

sys.path.insert(0, STACK); logging.disable(logging.INFO)
import uvicorn
from stackshot.web import server, board_home, uiprefs
from stackshot.core import config as _cfg
from stackshot.service import translate
from stackshot.web.tools import anchors as _wt_anchors, route as _wt_route
from stackshot.service import answer as answer_svc
from stackshot.web import publish as _web_publish
from stackshot.web.auth import signin as _signin
_env.no_publish()
_env.no_owing_note()
_env.notices()
answer_svc._answer_deliver = lambda *a, **k: []


def rd(i): return json.loads((T / f"store/a/{i}.json").read_text())
def answers(i): return [a for a in (rd(i).get("metadata") or {}).get("answers") or [] if a.get("kind") == "decision" and a.get("ts", 0) > now]


def rewrite(i, **meta):
    """another session changes an item, and the next read of the home draws it anew, with a later stamp even within the same second (board_pages._stamp_past)"""
    d = rd(i); d["metadata"].update(meta); d["updated"] = d["state_updated"] = time.time()
    (T / f"store/a/{i}.json").write_text(json.dumps(d)); git("add", "-A"); git("commit", "-q", "-m", f"change a{i}")
    board_home._board_home_drop()


fails, ran = [], []
def check(name, cond, got=None):
    ran.append(name); print(("ok   " if cond else "FAIL ") + name + ("" if cond or got is None else f": {str(got)[:900]}"), flush=True)
    if not cond: fails.append(name)


srv = uvicorn.Server(uvicorn.Config(server.mcp.http_app(), host="127.0.0.1", port=PORT, log_level="warning", lifespan="on", ssl_certfile=str(T / "tls.crt"), ssl_keyfile=str(T / "tls.key")))
th = threading.Thread(target=srv.run, daemon=True)      # started by the part that serves (part())


def cookie():
    return {"name": _signin._UI_COOKIE, "value": _signin._ui_sign(json.dumps({"email": EMAIL, "exp": time.time() + 3600})), "domain": "localhost", "path": "/",
            "secure": True, "httpOnly": True, "sameSite": "Lax"}


def row(i): return f"li.irow.hrow:has(a.ir-link[href='/items/a{i}'])"


def shot(pg, name):
    if SHOTS:
        pathlib.Path(SHOTS).mkdir(parents=True, exist_ok=True); pg.wait_for_timeout(300); pg.screenshot(path=str(pathlib.Path(SHOTS, name + ".png")))


def loaded(pg, i):
    pg.wait_for_selector(f"#brief article.bitem[data-key='a{i}']")


def open_(pg, i, how="a.ir-link"):
    pg.click(f"{row(i)} {how}"); loaded(pg, i)


def closed(pg):
    pg.wait_for_selector("#brief", state="hidden")


def home(pg, clean=False):
    """the home page; `clean`: with no draft left over from the checks before"""
    if clean: pg.goto(BOARD + "/"); pg.evaluate("() => sessionStorage.clear()")      # storage can be read only once the page is on the board's origin, not on about:blank
    pg.goto(BOARD + "/"); pg.wait_for_selector(f"{row(12)} a.ir-link", state="attached")
    pg.evaluate("() => { document.querySelector('#agents-at-work > details').open = true }")      # the list of items under way starts closed


def send_and_wait(pg):
    """click Send and wait up to 10 s for the sent panel's next-item button. A miss has flaked twice on a loaded runner with nothing to tell a slow reply from a panel drawn and then replaced, so it raises
    with what the page's requests answered, when, and the panel as it stands, which names the cause the next time"""
    seen, t0 = [], time.time()
    def note(r): seen.append((round(time.time() - t0, 2), r.status, r.request.method, r.url.replace(BOARD, "")))
    pg.on("response", note)
    try:
        pg.click("#brief button[name=act]")
        try: pg.wait_for_selector("#brief .bsent .bnext", timeout=10000)
        except Exception as e:  # noqa: BLE001  — re-raised with the evidence
            raise AssertionError(f"no sent panel after 10 s; responses (s after click, status, method, path): {seen}; panel: {pg.evaluate('() => document.getElementById(`brief`).innerHTML.slice(0, 1500)')}") from e
    finally: pg.remove_listener("response", note)


def reload_wanted(pg, i):
    """make the live refresh find a page frame that no longer matches, which it answers with a full reload unless the open panel holds it, and wait until it has done the one or said the other; a page that
    stayed gets its frame's fingerprint back, and a reloaded one has item `i` drawn in the panel again"""
    frame = pg.evaluate("() => { window.sameDocument = true; const m = document.querySelector('meta[name=\"stackshot-shell\"]'), was = m.content; m.content = 'another-frame'; return was }")
    done = "() => window.sameDocument === undefined || document.getElementById('conn').classList.contains('new')"
    rewrite(11, next="moved on after the answer"); poll(pg, done); pg.wait_for_function(done, timeout=10000)
    loaded(pg, i)
    pg.evaluate("(was) => { if (window.sameDocument) document.querySelector('meta[name=\"stackshot-shell\"]').content = was }", frame)


def poll(pg, until=None):
    """make the page reconnect its event stream, which answers with the current state; with `until` (a JavaScript test), again each second until it holds, for up to 12 s"""
    if not until:
        pg.evaluate("() => window.dispatchEvent(new Event('online'))"); return
    end = time.time() + 12
    while time.time() < end:
        try:                                     # a draw under way when this asks answers with the state before it: asked again
            pg.evaluate("() => window.dispatchEvent(new Event('online'))")
            pg.wait_for_function(until, timeout=1000); return
        except Exception:  # noqa: BLE001  — the next try asks again; the caller's own wait reports a miss
            pass


# the form's message line once a reply (or the lack of one) has been said on it: while the send is under way the same line reads Sending
REPLIED = "(s) => { const e = document.querySelector(s); return !!e && !e.hidden && e.textContent !== 'Sending…' }"


def state(pg):
    """what the panel and the page hold now"""
    return pg.evaluate("""() => { const p = document.getElementById('brief'), f = p.querySelector('form.ianswer'), c = f && f.querySelector('input[name=choice]:checked'),
        t = f && f.querySelector('textarea'), b = f && f.querySelector('button[name=act]');
        return {open: !p.hidden, url: location.pathname + location.search, pick: c ? c.value : '', note: t ? t.value : '', send: b ? !b.disabled : null,
                y: window.scrollY, inside: p.contains(document.activeElement), current: [...document.querySelectorAll('li.irow.is-open a.ir-link')].map(a => a.getAttribute('href'))} }""")


def away(pg):
    """a click on the panel's head beside the item's link, which takes the focus off a box"""
    pg.click("#brief .bhead", position={"x": 4, "y": 2})


def rowstate(pg, i):
    return pg.evaluate("""(s) => { const li = document.querySelector(s), f = li.querySelector('form.hanswer'), c = f && f.querySelector('input[name=choice]:checked'), t = f && f.querySelector('textarea');
        return {form: !!f, pick: c ? c.value : '', note: t ? t.value : '', sent: li.classList.contains('sent'), hidden: f ? f.hidden : null, text: li.innerText} }""", row(i))


ROW_PUT_AWAY = """(s) => { const li = document.querySelector(s); if (!li) return false; const f = li.querySelector('form.hanswer');
    return (!f || f.hidden) && (!li.classList.contains('sent') || li.innerText.includes('Sent')) }"""


def row_put_away(pg, i):
    """(whether, the row now) once the row of a sent item has no box to send it twice, waiting up to 10 s. Two rows are right: the one the panel marked (class `sent`, a Sent line, the box hidden),
    and the one the lists' own refresh drew from the board after the answer (the item no longer asks, so no box, and the page puts one Sent line back, dimmed). Which of the two is on the page when this reads depends on the timing
    of that refresh, so neither is asserted alone; a box that is still there and shown, or a mark with no Sent line, is what fails."""
    try:
        pg.wait_for_function(ROW_PUT_AWAY, arg=row(i), timeout=10000)
    except Exception:  # noqa: BLE001  — the caller's check reports the row as it stands
        pass
    try: r = rowstate(pg, i)
    except Exception as e: r = {"row": f"not on the page ({type(e).__name__})"}      # noqa: BLE001
    return pg.evaluate(ROW_PUT_AWAY, row(i)), {"waited for": f"the row of a{i} to have no shown box, and a Sent line if marked sent", **r}


def visible(pg, sel):
    return pg.evaluate("(s) => { const e = document.querySelector(s); return !e.hidden && e.getClientRects().length > 0 && getComputedStyle(e).visibility === 'visible' ? 'visible' : 'hidden' }", sel)


PANEL_FORM = """() => { const f = document.querySelector('#brief form.ianswer'), b = f && f.querySelector('.abox'), c = f && f.querySelector('.astepdone > button, .alead > .aside > button, button[value=done]'), a = f && f.querySelector('.attach-btn');
    if (!f || !b || !c) return null; const x = b.getBoundingClientRect(), y = c.getBoundingClientRect(), s = getComputedStyle(f);
    return {attach: !!a, cw: f.clientWidth - parseFloat(s.paddingLeft) - parseFloat(s.paddingRight), left: y.right <= x.left + 1, above: y.bottom <= x.top + 1} }"""
def sc_age(pg, say):
    """a row's age over the page's own tick, every 30 s, which the context's clock is moved on to reach"""
    pg.clock.install(); home(pg)
    # work under way, which no check answers: an answered row's age is no longer counted from data-ts, and its mutant runs after the checks that answer items
    age = f"{row(12)} .ir-age[data-ts]"      # the age says what it counts, and the 30 s redraw keeps those words (an age stamp with a label must not lose it)
    drawn = pg.eval_on_selector(age, "e => [e.textContent, e.getAttribute('data-l')]")
    say("a row's age is drawn with the words that say what it counts, and names them for the page script", bool(drawn[1]) and re.fullmatch(r"(your move for|on agent for|in the release queue for|waiting for) \S+", drawn[0]) is not None, drawn)
    pg.evaluate("(s) => document.querySelector(s).setAttribute('data-ts', String(Math.floor(Date.now() / 1000) - 3 * 3600 - 20))", age)
    pg.clock.fast_forward(30000)
    soon(pg, "(s) => /for 3h$/.test(document.querySelector(s).textContent)", age)
    say("the redrawn age keeps its words and counts from its time", pg.eval_on_selector(age, "e => e.textContent") == drawn[0].rsplit(" for ", 1)[0] + " for 3h", pg.eval_on_selector(age, "e => e.textContent"))


def desktop(br, errors):
    ctx = br.new_context(ignore_https_errors=True, viewport={"width": 1280, "height": 800}); ctx.add_cookies([cookie()]); ctx.set_default_timeout(10000)
    pg = ctx.new_page(); pg.on("pageerror", lambda e: errors.append(str(e)))
    home(pg)
    check("no row has a button of its own: the title is the way in", pg.eval_on_selector_all("li.irow.hrow", "l => l.length > 5 && l.every(x => x.querySelectorAll('.bopen').length === 0 && x.querySelectorAll('a.ir-link').length === 1)"))
    pg.click(f"{row(2)} .ir-age"); pg.wait_for_timeout(200)
    got = (pg.eval_on_selector_all(".xt-pop", "l => l.length"), state(pg))
    check("a tap on a row's time opens its explanation, not the panel", got[0] == 1 and not got[1]["open"], got)
    pg.keyboard.press("Escape"); pg.mouse.move(5, 5)
    said, errs, _ = play(br, sc_age); errors.extend(errs)
    for what, holds, got in said: check(what, holds, got)
    order = pg.eval_on_selector_all("li.irow.hrow a.ir-link", "l => l.filter(a => a.getClientRects().length).map(a => a.getAttribute('href'))")
    shot(pg, "desktop-home")
    top = "(s) => document.querySelector(s).getBoundingClientRect().top"
    pg.evaluate("(s) => document.querySelector(s).scrollIntoView({block: 'start'})", row(3)); y, at3 = pg.evaluate("() => window.scrollY"), pg.evaluate(top, row(3))
    open_(pg, 3); s = state(pg)
    check("a title opens the panel, the address names the item, the row is marked", s["open"] and s["url"] == "/?item=a3" and s["current"] == ["/items/a3"] and s["inside"], s)
    box = pg.eval_on_selector("#brief", "e => { const r = e.getBoundingClientRect(); return {x: r.x, w: r.width, h: r.height} }")
    pad = pg.eval_on_selector("#layout", "e => parseFloat(getComputedStyle(e).paddingRight)")
    # where a fixed element's right edge sits: the window less the gutter the stylesheet keeps for the scrollbar (clientWidth does not tell: it counts the gutter where scrollbars are hidden)
    edge = pg.evaluate("() => { const p = document.body.appendChild(document.createElement('div')); p.style.cssText = 'position:fixed;top:0;right:0;width:0;height:0'; const x = p.getBoundingClientRect().x; p.remove(); return x }")
    check("the panel stands on the right and the lists make room for it", abs(box["x"] + box["w"] - edge) < 1 and box["w"] == 560 and box["h"] == 800 and pad >= 559, (box, pad, edge))
    check("nothing scrolls sideways", pg.evaluate("() => document.documentElement.scrollWidth <= document.documentElement.clientWidth"))
    send = pg.eval_on_selector("#brief button[name=act]", "e => e.getBoundingClientRect().bottom")
    check("Send is in view with nothing picked, and is off", send <= 800 and s["send"] is False, (send, s))
    check("no inline hint is drawn", pg.query_selector("#brief .ahint") is None)
    shot(pg, "desktop-panel")
    check("the lists stay in use: the page is not inert", pg.evaluate("() => !document.querySelector('#layout').inert && document.getElementById('brief-scrim').hidden"))
    seen = pg.inner_text("#brief")
    check("the panel shows the project line, the question, the recommendation, the stakes as a plain line, the choices and the item's link, and no heading or background",
          all(w in seen for w in ("Alpha", "whether to ship the next version", "Recommend", "Stakes: the users wait another week", "sample question a3", "Ship it now as it is"))
          and not any(w in seen for w in ("background fact", "Your answer", "Detail view", "Picked"))
          and pg.eval_on_selector_all("#brief h3, #brief .iask > b", "l => l.length") == 0, seen)
    links = pg.eval_on_selector_all("#brief a[href]", "l => l.filter(a => a.getClientRects().length).map(a => a.getAttribute('href'))")
    check("…with one link to the item's page", links.count("/items/a3") == 1, links)
    said = pg.evaluate("() => { const p = document.getElementById('brief'); return [p.innerText, ...[...p.querySelectorAll('[aria-label],[title],[placeholder]')].flatMap(e => ['aria-label', 'title', 'placeholder'].map(a => e.getAttribute(a) || ''))] }")
    check("…and nowhere the panel's inner name", not any("brief" in w.lower() for w in said), said)

    # the panel's "?" only explains
    check("the panel's ? is put away until asked for", visible(pg, "#xp-brief-help-a3") == "hidden")
    pg.click("#xpb-brief-help-a3")
    more = pg.inner_text("#xp-brief-help-a3"); tip = pg.eval_on_selector("#xp-brief-help-a3", "e => { const r = e.getBoundingClientRect(); return [r.left, r.right, r.top, r.bottom] }")
    check("…its ? says what the panel is, with no line of the item and no ellipsis", "This is the brief" in more and "another week" not in more and "number 5" not in more and "…" not in more, more)
    check("…and no popup in the panel holds the background", pg.eval_on_selector_all("#brief .xp-pop", "l => l.filter(e => /background fact|number [0-9]|…/.test(e.textContent)).length") == 0)
    check("…inside the panel and the window", tip[0] >= box["x"] and tip[1] <= 1280 and tip[2] >= 0 and tip[3] <= 800, tip)
    shot(pg, "desktop-more")
    pg.keyboard.press("Escape"); check("…and Escape puts it away, the panel stays", visible(pg, "#xp-brief-help-a3") == "hidden" and state(pg)["open"])

    # the "?" beside Send
    check("the explanation is put away until asked for", visible(pg, "#xp-brief-pick-a3") == "hidden")
    pg.hover("#xpb-brief-pick-a3"); check("…it shows on hover", visible(pg, "#xp-brief-pick-a3") == "visible")
    said = pg.inner_text("#xp-brief-pick-a3"); marks = pg.eval_on_selector_all("#brief form.ianswer .xp-b", "l => l.length")
    check("…and it is the answer box's one ?, which says where the message goes too", marks == 1 and "AI agent" in said and "under Answer" in said, (marks, said))
    tip = pg.eval_on_selector("#xp-brief-pick-a3", "e => { const r = e.getBoundingClientRect(); return [r.left, r.right] }")
    check("…inside the panel", tip[0] >= box["x"] and tip[1] <= 1280, tip)
    shot(pg, "desktop-tooltip")
    pg.keyboard.press("Escape"); check("Escape puts it away and the panel stays", visible(pg, "#xp-brief-pick-a3") == "hidden" and state(pg)["open"])
    pg.mouse.move(5, 5); pg.focus("#brief textarea")
    for _ in range(4):
        pg.keyboard.press("Tab")
        if pg.evaluate("() => document.activeElement.classList.contains('xp-b')"): break
    check("…it shows on keyboard focus", pg.evaluate("() => document.activeElement.classList.contains('xp-b')") and visible(pg, "#xp-brief-pick-a3") == "visible")
    away(pg); check("…and goes when the focus leaves", visible(pg, "#xp-brief-pick-a3") == "hidden")

    # Escape, Back, scroll, focus
    pg.keyboard.press("Escape"); closed(pg); pg.wait_for_function("() => location.search === ''"); s = state(pg)
    check("Escape closes it, the address is the list's again and the focus is back on the row", s["url"] == "/" and s["current"] == [] and pg.evaluate("() => document.activeElement.getAttribute('href')") == "/items/a3", s)
    check("the list kept its place", y > 0 and abs(pg.evaluate(top, row(3)) - at3) <= 4, (y, s["y"], at3, pg.evaluate(top, row(3))))
    open_(pg, 3); pg.go_back(); closed(pg); s = state(pg)
    check("Back closes it, the list in its place", s["url"] == "/" and not s["open"] and abs(pg.evaluate(top, row(3)) - at3) <= 4, (y, s, at3, pg.evaluate(top, row(3))))
    pg.go_forward(); loaded(pg, 3); check("Forward opens it again", state(pg)["url"] == "/?item=a3", state(pg))
    pg.click("#brief [data-bact=close]"); closed(pg); pg.wait_for_function("() => location.search === ''")
    pg.click(f"{row(3)} .ir-det", position={"x": 2, "y": 2}); pg.wait_for_timeout(200)
    check("a click on the row away from its title opens nothing", not state(pg)["open"], state(pg))
    open_(pg, 3); check("the title opens it", state(pg)["open"])
    at = order.index("/items/a3"); nxt = order[(at + 1) % len(order)].rsplit("/", 1)[1]; after = order[(at + 2) % len(order)].rsplit("/", 1)[1]
    pg.keyboard.press("j"); pg.wait_for_selector(f"#brief article[data-key='{nxt}']"); pg.keyboard.press("j"); pg.wait_for_selector(f"#brief article[data-key='{after}']")
    pg.wait_for_function(f"() => location.search === '?item={after}'")
    check("j steps to the next row", True)
    pg.keyboard.press("k"); pg.wait_for_selector(f"#brief article[data-key='{nxt}']"); pg.wait_for_function(f"() => location.search === '?item={nxt}'")
    pg.go_back(); closed(pg)
    check("one Back leaves the panel after stepping", state(pg)["url"] == "/", state(pg))

    # one draft with the row
    open_(pg, 2)
    pg.click("#brief .acard:has-text('Drop')"); pg.fill("#brief textarea", "a note kept with the pick"); r = rowstate(pg, 2); s = state(pg)
    check("a pick and a note show in the row too", r["form"] and "Drop" in r["pick"] and r["note"] == "a note kept with the pick", r)
    check("with a pick, Send is on", "Drop" in s["pick"] and s["send"], s)
    pg.keyboard.press("Escape")
    check("Escape in the box leaves the box first", state(pg)["open"] and pg.evaluate("() => document.activeElement.id") == "brief", state(pg))
    pg.keyboard.press("Escape"); closed(pg)
    open_(pg, 1); check("another item starts empty", state(pg)["note"] == "" and state(pg)["pick"] == "", state(pg))
    open_(pg, 2); s = state(pg); check("the draft is back when the item is", "Drop" in s["pick"] and s["note"] == "a note kept with the pick" and s["send"], s)
    open_(pg, 1)
    pg.evaluate("(s) => { const t = document.querySelector(s + ' form.hanswer textarea'); t.value = 'typed in the row'; t.dispatchEvent(new Event('input', {bubbles: true})) }", row(1))
    check("what is typed in a row shows in the open item's panel", state(pg)["note"] == "typed in the row", state(pg))
    pg.keyboard.press("Escape"); closed(pg); open_(pg, 1)
    check("…and is there when it is opened again", state(pg)["note"] == "typed in the row", state(pg))
    pg.evaluate("(s) => { const t = document.querySelector(s + ' form.hanswer textarea'); t.value = ''; t.dispatchEvent(new Event('input', {bubbles: true})) }", row(1))

    # the live refresh and a change under an open item
    open_(pg, 5); pg.fill("#brief textarea", "half written"); pg.click("#brief .acard:has-text('Wait')"); pg.evaluate("() => { window.sameDocument = true }")
    rewrite(5, ask=ASK.replace("next version", "rewritten version")); poll(pg, "() => !!document.querySelector('#brief .bchanged')"); pg.wait_for_selector("#brief .bchanged", timeout=10000); s = state(pg)
    check("a change under a half-written answer is told, the answer stays", s["note"] == "half written" and "Wait" in s["pick"] and "rewritten" not in pg.inner_text("#brief"), s)
    shot(pg, "desktop-changed")
    pg.click("#brief .bchanged button"); pg.wait_for_selector("#brief .bchanged", state="detached"); pg.wait_for_function("() => document.querySelector('#brief').innerText.includes('rewritten')"); s = state(pg)
    foot = pg.inner_text("#brief .bfoot")
    check("the latest keeps the note, drops the pick made on the old question and names it", s["note"] == "half written" and s["pick"] == "" and answers(5) == []
          and "The question changed since you picked" in foot and "Wait" in foot, (s, foot))
    open_(pg, 6); rewrite(6, ask=ASK.replace("next version", "second version")); poll(pg, "() => document.querySelector('#brief').innerText.includes('second version')")
    pg.wait_for_function("() => document.querySelector('#brief').innerText.includes('second version')", timeout=10000)
    check("with nothing written the open item is simply drawn anew", pg.query_selector("#brief .bchanged") is None and pg.evaluate("() => window.sameDocument === true"))

    # a draft on an item whose row has no box, while the whole page wants a reload
    home(pg, clean=True); open_(pg, 10); pg.fill("#brief textarea", "a comment under way"); away(pg)
    pg.evaluate("() => { window.sameDocument = true; document.querySelector('meta[name=\"stackshot-shell\"]').content = 'another-frame' }")
    rewrite(11, next="something else now"); poll(pg)
    pg.wait_for_function("() => { const c = document.getElementById('conn'); return !!c && !c.hidden && c.classList.contains('new') }", timeout=15000)      # the refresh ran and left the draft alone: the page says a newer one waits (ui/render_js.py _LIVE_JS, newer = true), not a time passing
    check("the live refresh does not reload the page over a draft in the panel", pg.evaluate("() => window.sameDocument === true") and state(pg)["note"] == "a comment under way", state(pg))
    pg.fill("#brief textarea", ""); away(pg); rewrite(11, next="and again"); poll(pg, "() => window.sameDocument === undefined")
    pg.wait_for_function("() => window.sameDocument === undefined", timeout=10000)
    check("…and with nothing written it reloads as before, the panel open again", True)
    loaded(pg, 10)

    # sends that write nothing
    home(pg); open_(pg, 4); pg.fill("#brief textarea", "kept when the send fails")
    pg.route("**/items/a4/answer", lambda r: r.abort()); pg.click("#brief button[name=act]"); pg.wait_for_function(REPLIED, arg="#brief .aerr"); s = state(pg)
    check("a send that gets no reply says it is not known whether it was recorded, and keeps the note", "may or may not have been recorded" in pg.inner_text("#brief .aerr") and s["note"] == "kept when the send fails" and s["send"] and answers(4) == [], (s, pg.inner_text("#brief .aerr")))
    pg.unroute("**/items/a4/answer")
    pg.route("**/items/a4/answer", lambda r: r.fulfill(status=200, content_type="application/json", body='{"sent":"empty"}')); pg.click("#brief button[name=act]")
    pg.wait_for_function("() => document.querySelector('#brief .aerr').textContent.includes('pick an option')"); s = state(pg)
    check("a notice that wrote nothing leaves the box as it is", s["note"] == "kept when the send fails" and pg.query_selector("#brief .bsent") is None and not rowstate(pg, 4)["sent"], s)
    pg.unroute("**/items/a4/answer")
    pg.fill("#brief textarea", ""); pg.click("#brief .acard:has-text('Ship')"); rewrite(4, ask=ASK.replace("next version", "third version")); pg.click("#brief button[name=act]")
    pg.wait_for_selector("#brief .bsent .isent.warn", timeout=10000)
    check("a pick on a question written again records nothing and says so", answers(4) == [] and not rowstate(pg, 4)["sent"], (answers(4), pg.inner_text("#brief .bsent")))

    # a send
    home(pg); open_(pg, 7); shot(pg, "desktop-step")
    pf = pg.evaluate(PANEL_FORM)
    check(f"the panel's step form has the paperclip, and Done sits left of the composer on the same row at the default width ({(pf or {}).get('cw', 0):.0f} px)", bool(pf) and pf["attach"] and pf["left"] and not pf["above"], pf)
    open_(pg, 2)
    check("the panel's decision form has the paperclip", pg.evaluate("() => !!document.querySelector('#brief form.ianswer .abox .attach-btn')"), None)
    pg.click("#brief .acard:has-text('Drop')")
    pg.fill("#brief textarea", "sent from the panel"); send_and_wait(pg)
    reload_wanted(pg, 2); s = state(pg)      # the live refresh wants the whole page anew just as the sent panel is drawn: left to chance this failed a run, so here it is every time
    check("one answer is recorded, from one click", len(answers(2)) == 1 and "Drop" in str(answers(2)[0].get("choice")) and answers(2)[0].get("text") == "sent from the panel", answers(2))
    ok, r = row_put_away(pg, 2)
    check("the row says it was sent and its box is put away", ok, r)
    check("the panel says so, with no box left", pg.query_selector("#brief form.ianswer[data-cards]") is None and not pg.is_visible("#brief textarea") and s["inside"], s)
    check("the panel stays open on the same item after the answer, at the item's address, and names the answer", s["open"] and s["url"] == "/?item=a2" and pg.inner_text("#brief .bsent .bsaid").startswith("You answered: ") and "sent from the panel" in pg.inner_text("#brief .bsent .bsaid"), (s, pg.inner_text("#brief .bsent")))
    pg.wait_for_timeout(1500); s = state(pg)
    check("it is still open after the live refresh had its time", s["open"] and s["url"] == "/?item=a2" and pg.query_selector("#brief .bsent .bsaid") is not None, s)
    shot(pg, "desktop-sent")
    pg.click("#brief .bnext"); pg.wait_for_function("() => document.querySelector('#brief article') && document.querySelector('#brief article').getAttribute('data-key') !== 'a2'")
    check("next goes to a question still waiting", state(pg)["open"] and state(pg)["url"] != "/?item=a2", state(pg))
    for _ in range(12):
        pg.wait_for_function("() => !!document.querySelector('#brief article') || document.getElementById('brief').hidden")
        if not state(pg)["open"]: break
        key = pg.eval_on_selector("#brief article", "e => e.getAttribute('data-key')")
        if pg.query_selector("#brief form.ianswer[data-step]"):
            pg.click("#brief button[value=done]")
        else:
            pg.click("#brief .acard >> nth=0"); pg.focus("#brief textarea"); pg.keyboard.press("Control+Enter")
        pg.wait_for_selector("#brief .bnext", timeout=10000); pg.click("#brief .bnext")
        pg.wait_for_function("(k) => { const a = document.querySelector('#brief article'); return document.getElementById('brief').hidden || (!!a && a.getAttribute('data-key') !== k) }", arg=key, timeout=10000)
    check("after the last one the panel closes and says all are answered", not state(pg)["open"] and pg.is_visible("#brief-toast") and "All answered" in pg.inner_text("#brief-toast"), state(pg))
    check("…each answered once", all(len(answers(i)) == 1 for i in (1, 2, 3, 4, 5, 6, 8)), {i: len(answers(i)) for i in range(1, 9)})

    # opening by address; addresses that are not the panel's
    pg.evaluate("() => sessionStorage.clear()")
    pg.goto(BOARD + "/?item=a12"); loaded(pg, 12); pg.keyboard.press("Escape"); closed(pg)
    check("an address that names an item opens it, and closing stays on the list", state(pg)["url"] == "/", state(pg))
    pg.goto(BOARD + "/?sent=decision&item=a12"); pg.wait_for_timeout(1500)
    check("the address of a row's own send is not the panel's", not state(pg)["open"], state(pg))
    pg.goto(BOARD + "/?item=../x"); pg.wait_for_timeout(800); check("an address that names no item form opens nothing", not state(pg)["open"], state(pg))

    # a new tab
    home(pg)
    with ctx.expect_page() as new:
        pg.click(f"{row(12)} a.ir-link", modifiers=["Control"])
    other = new.value; other.wait_for_url(BOARD + "/items/a12", timeout=10000)      # a new tab is about:blank before its first navigation
    check("Ctrl+click opens the item's page in a new tab and no panel", other.url == BOARD + "/items/a12" and not state(pg)["open"], other.url); other.close()
    ctx.close()


def fullpage(br, errors):
    ctx = br.new_context(ignore_https_errors=True, viewport={"width": 1280, "height": 800}); ctx.add_cookies([cookie()]); ctx.set_default_timeout(10000)
    pg = ctx.new_page(); pg.on("pageerror", lambda e: errors.append(str(e)))
    item(40); git("add", "-A"); git("commit", "-q", "-m", "a40"); board_home._board_home_drop()
    home(pg); open_(pg, 40); pg.fill("#brief textarea", "carried to the full page"); pg.click("#brief .acard:has-text('Ship')")
    pg.click("#brief [data-bact=full]"); pg.wait_for_url(BOARD + "/items/a40/brief"); pg.wait_for_selector("#brief-page article")
    pg.wait_for_function("() => document.querySelector('#brief-page textarea').value !== ''", timeout=5000)
    got = pg.evaluate("() => ({t: document.querySelector('#brief-page textarea').value, c: (document.querySelector('#brief-page input[name=choice]:checked') || {}).value})")
    check("full screen keeps the draft", got["t"] == "carried to the full page" and "Ship" in (got["c"] or ""), got)
    links = pg.eval_on_selector_all("main.briefpage #brief-page a[href]", "l => l.map(a => a.getAttribute('href'))")
    seen = pg.inner_text("main.briefpage #brief-page")
    check("the full page is as lean: one link to the item's page, no background, no heading", links.count("/items/a40") == 1 and "background fact" not in seen and "Detail view" not in pg.inner_text("body")
          and pg.query_selector("#brief-page h3") is None, (links, seen))
    check("the full page fits", pg.evaluate("() => document.documentElement.scrollWidth <= document.documentElement.clientWidth"))
    shot(pg, "desktop-full")
    pg.evaluate("() => { window.sameDocument = true }")
    pg.click("#brief-page button[name=act]"); pg.wait_for_selector("#brief-page .bsent .isent.ok")
    check("a send on the full page records one answer and says so there, in the same page", len(answers(40)) == 1 and answers(40)[0].get("text") == "carried to the full page"
          and pg.url == BOARD + "/items/a40/brief" and pg.evaluate("() => window.sameDocument === true"), (answers(40), pg.url))
    back = pg.query_selector("#brief-page > .bback a.b")
    check("the full page has one back button, above the item, to the panel", back is not None and back.inner_text() == "Back to panel" and back.get_attribute("href") == "/?item=a40"
          and len(pg.query_selector_all("#brief-page .bback")) == 1 and pg.evaluate("() => document.querySelector('.bback').compareDocumentPosition(document.querySelector('#brief-page article')) & 4") != 0, back and back.get_attribute("href"))
    pg.click("#brief-page .bback a.b"); pg.wait_for_url(BOARD + "/?item=a40"); loaded(pg, 40)
    check("Back to panel lands on the home page with the item open in the panel", state(pg)["open"] and state(pg)["url"] == "/?item=a40", state(pg))
    pg.goto(BOARD + "/items/a40"); pg.wait_for_selector("main.itempage h1")
    check("the item's own page has the same back button, above the title", pg.get_attribute("main.itempage > .bback a.b", "href") == "/?item=a40"
          and pg.evaluate("() => document.querySelector('.bback').compareDocumentPosition(document.querySelector('main.itempage h1')) & 4") != 0)
    pg.click("main.itempage > .bback a.b"); pg.wait_for_url(BOARD + "/?item=a40"); loaded(pg, 40)
    check("…and it too lands on the panel", state(pg)["open"], state(pg))
    item(42, **LONG_ITEM); git("add", "-A"); git("commit", "-q", "-m", "a42"); board_home._board_home_drop()
    pg.goto(BOARD + "/items/a42/brief"); pg.wait_for_selector("#brief-page article")
    check("long unbroken text does not widen the full page", pg.evaluate("() => document.documentElement.scrollWidth <= document.documentElement.clientWidth")); ctx.close()
    dark = br.new_context(ignore_https_errors=True, viewport={"width": 1280, "height": 800}, color_scheme="dark"); dark.add_cookies([cookie()])
    pg = dark.new_page(); pg.on("pageerror", lambda e: errors.append(str(e)))
    item(41); git("add", "-A"); git("commit", "-q", "-m", "a41"); board_home._board_home_drop()
    home(pg); open_(pg, 41); shot(pg, "desktop-panel-dark"); dark.close()


def phone(br, errors, scheme, w=390, h=844):
    n = 50 if scheme == "light" else 51
    if w != 390: n += 2
    tag = scheme if w == 390 else f"{scheme}-{w}"
    item(n); item(n + 5, ask=None, opts=None, state="your-step", step="run the one line `true`", needs=["home-here"])
    git("add", "-A"); git("commit", "-q", "-m", f"a{n}"); board_home._board_home_drop()
    ctx = br.new_context(ignore_https_errors=True, viewport={"width": w, "height": h}, is_mobile=True, has_touch=True, device_scale_factor=2, color_scheme=scheme); ctx.add_cookies([cookie()]); ctx.set_default_timeout(10000)
    pg = ctx.new_page(); pg.on("pageerror", lambda e: errors.append(str(e)))
    home(pg); shot(pg, f"phone-home-{tag}")
    over = pg.evaluate("() => document.querySelectorAll('.bopen').length")
    check(f"{tag}: the rows carry no button, and nothing scrolls sideways", over == 0 and pg.evaluate("() => document.documentElement.scrollWidth") <= w, (over, pg.evaluate("() => document.documentElement.scrollWidth")))
    reach = pg.eval_on_selector(f"{row(20)} a.ir-link", "a => { a.scrollIntoView({block: 'center'}); const r = a.getClientRects()[0], x = r.x + r.width / 2, y = r.y + r.height / 2; return [r.height, [-8, 0, 8].every(d => a.contains(document.elementFromPoint(x, y + d)))] }")
    check(f"{tag}: the row's title is a target a finger reaches", reach[1], reach)
    pg.evaluate("(s) => document.querySelector(s).scrollIntoView({block: 'center'})", row(20)); y = pg.evaluate("() => window.scrollY")
    pg.tap(f"{row(20)} a.ir-link"); loaded(pg, 20); pg.keyboard.press("Escape"); closed(pg)
    check(f"{tag}: the list is where it was after the sheet", y > 0 and abs(pg.evaluate("() => window.scrollY") - y) < 2, (y, pg.evaluate("() => window.scrollY")))
    pg.tap(f"{row(n)} a.ir-link"); loaded(pg, n)
    box = pg.eval_on_selector("#brief", "e => { const r = e.getBoundingClientRect(); return {x: r.x, w: r.width, h: r.height, b: r.bottom} }")
    check(f"{tag}: a bottom sheet, the full width and most of the height", box["x"] == 0 and box["w"] == w and abs(box["h"] - 0.92 * h) < 2 and abs(box["b"] - h) < 1, box)
    fit = pg.evaluate("() => { const b = document.querySelector('#brief .bbody'); return [document.documentElement.scrollWidth, b.scrollWidth, b.clientWidth] }")
    check(f"{tag}: nothing scrolls sideways", fit[0] <= w and fit[1] <= fit[2], fit)
    check(f"{tag}: the page behind is dimmed, still and out of reach", pg.evaluate("() => !document.getElementById('brief-scrim').hidden && document.documentElement.classList.contains('sheet') && document.getElementById('layout').inert && document.getElementById('brief').getAttribute('aria-modal') === 'true'"))
    send = pg.eval_on_selector("#brief button[name=act]", "e => e.getBoundingClientRect().bottom")
    small = pg.eval_on_selector_all("#brief .brief-bar .b, #brief .xp-b, #brief .bhead a.ir-link", "l => l.filter(e => e.getClientRects().length).map(e => [e.textContent, e.getBoundingClientRect().height]).filter(x => x[1] < 43.9)")
    check(f"{tag}: Send is in view, the bar's buttons, each ? and the item's link are large enough to tap", send <= h and small == [], (send, small))
    off = pg.evaluate("""() => [...document.querySelectorAll('#brief .brief-bar .b, #brief button[name=act]')].filter(e => e.getClientRects().length)
        .map(e => { const r = e.getBoundingClientRect(); return [e.textContent, r.left, r.right, r.top, r.bottom] }).filter(x => x[1] < -0.5 || x[2] > innerWidth + 0.5 || x[3] < -0.5 || x[4] > innerHeight + 0.5)""")
    check(f"{tag}: the bar's buttons and Send are wholly on the screen", off == [], off)
    shot(pg, f"phone-sheet-{tag}")
    pg.keyboard.press("Escape"); closed(pg); pg.tap(f"{row(n + 5)} a.ir-link"); loaded(pg, n + 5); pf = pg.evaluate(PANEL_FORM)
    check(f"{tag}: the panel's step form has the paperclip, and Done stays left of the composer on a phone too ({(pf or {}).get('cw', 0):.0f} px form)", bool(pf) and pf["attach"] and pf["left"] and not pf["above"], pf)
    pg.keyboard.press("Escape"); closed(pg); pg.tap(f"{row(n)} a.ir-link"); loaded(pg, n)
    q = pg.evaluate("""() => { const p = document.querySelector('#brief .bq'), t = p.querySelector(':scope > span').getBoundingClientRect(), line = parseFloat(getComputedStyle(p).lineHeight); return {lines: t.height / line} }""")
    check(f"{tag}: the question's lines stay close", abs(q["lines"] - round(q["lines"])) < 0.05, q)
    side = pg.evaluate("() => ['#brief .abox', '#brief textarea', '#brief button[name=act]'].map(s => { const r = document.querySelector(s).getBoundingClientRect(); return [r.left, r.right, r.top, r.bottom] })")
    (xl, xr, xt, xb), (_, tr, tt, tb), (bl, br_, bt, bb) = side
    check(f"{tag}: Send sits inside the note box, below or beside its text, wholly on the screen", xl - 0.5 <= bl and br_ <= xr + 0.5 and xt - 0.5 <= bt and bb <= xb + 0.5 and (bt >= tb - 1 or bl >= tr) and bl >= 0 and br_ <= w and bb <= h, side)
    low = pg.eval_on_selector("#brief textarea", "e => e.getBoundingClientRect().height")
    pg.tap("#brief textarea"); pg.wait_for_timeout(300)
    tall = pg.eval_on_selector("#brief textarea", "e => [e.getBoundingClientRect().height, parseFloat(getComputedStyle(e).fontSize)]")
    check(f"{tag}: the note box is one line until used (focus alone does not grow it), with text large enough not to zoom", low < 50 and abs(tall[0] - low) < 2 and tall[1] >= 16, (low, tall))
    pg.fill("#brief textarea", "\n".join(["a line of the note"] * 8)); grown = pg.eval_on_selector("#brief textarea", "e => e.getBoundingClientRect().height")
    check(f"{tag}: …and grows with its text", grown > tall[0] + 20, (tall, grown)); pg.fill("#brief textarea", "")
    for what, name, words in (("the panel's", "help", "This is the brief"), ("Send's", "pick", "write a note")):
        tid, button = f"#xp-brief-{name}-a{n}", f"#xpb-brief-{name}-a{n}"
        pg.tap(button); pg.wait_for_selector(tid, timeout=5000)
        tip = pg.eval_on_selector(tid, "e => { const r = e.getBoundingClientRect(); return [r.left, r.right, r.top, r.bottom] }")
        check(f"{tag}: a tap on {what} ? shows the words, on the screen", words in pg.inner_text(tid) and tip[0] >= 0 and tip[1] <= w and tip[2] >= 0 and tip[3] <= h, (tip, pg.inner_text(tid)))
        shot(pg, f"phone-tooltip-{name}-{tag}")
        pg.tap(button); check(f"{tag}: a second tap puts {what} words away", visible(pg, tid) == "hidden")
    # a press on the head's own bare box (not its title, link or "?") is a drag; find such a spot by looking
    head = pg.evaluate("""() => { const h = document.querySelector('#brief .bhead'), r = h.getBoundingClientRect(), met = [];
        for (let y = r.bottom - 3; y >= r.y + 3; y -= 4) for (let x = r.right - 4; x >= r.x + 4; x -= 6) {
            const t = document.elementFromPoint(x, y);
            if (t === h) return [x, y];
            const k = t ? t.tagName + (t.id ? '#' + t.id : '') + (t.className ? '.' + String(t.className).split(' ')[0] : '') : 'none'
            if (!met.includes(k)) met.push(k) }
        return [r.x, r.y, r.width, r.height, met.join(' ')] }""")
    free = len(head) == 2
    check(f"{tag}: the head has a free spot to press", free, head)
    if not free: head = [head[0] + head[2] / 2, head[1] + head[3] - 3]      # no free spot: the checks below fail too, the rest still runs
    pg.mouse.move(*head); pg.mouse.down(); pg.mouse.move(head[0], head[1] + 40, steps=4); pg.mouse.up()
    check(f"{tag}: a short drag leaves it open", state(pg)["open"])
    picked = pg.evaluate("() => { const s = getSelection(); return [s.type, String(s).slice(0, 80)] }")
    check(f"{tag}: a drag on the head selects no text, so a second press there moves the sheet, not the words", picked[0] != "Range", picked)
    pg.mouse.move(*head); pg.mouse.down(); pg.mouse.move(head[0], head[1] + 180, steps=8); pg.mouse.up()
    try: closed(pg)
    except Exception: pass
    check(f"{tag}: a drag down closes it", pg.evaluate("() => !document.documentElement.classList.contains('sheet') && !document.getElementById('layout').inert"),
          pg.evaluate("p => { const t = document.elementFromPoint(p[0], p[1]); return [p, t && t.tagName + '.' + t.className, document.getElementById('brief').style.transform] }", head) + [state(pg)])
    pg.tap(f"{row(n)} a.ir-link"); loaded(pg, n); pg.touchscreen.tap(w / 2, 20); closed(pg)
    check(f"{tag}: a tap on the dimmed page closes it", state(pg)["url"] == "/", state(pg))
    pg.tap(f"{row(n)} a.ir-link"); loaded(pg, n); pg.go_back(); closed(pg)
    check(f"{tag}: Back closes it", state(pg)["url"] == "/", state(pg))
    pg.goto(BOARD + f"/?item=a{n + 5}"); loaded(pg, n + 5); shot(pg, f"phone-step-{tag}")
    tid = f"#xp-brief-help-a{n + 5}"
    pg.tap(f"#xpb-brief-help-a{n + 5}"); pg.wait_for_selector(tid, timeout=5000)
    tip = pg.eval_on_selector(tid, "e => { const r = e.getBoundingClientRect(); return [r.left, r.right, r.top, r.bottom] }")
    seen = pg.inner_text("#brief .istep .istepbody")
    check(f"{tag}: a step is shown with no heading, the panel's ? opens on the screen",
          "the next step" in seen and "This is the brief" in pg.inner_text(tid) and "background fact" not in pg.inner_text(tid) and pg.query_selector("#brief .istep > b") is None and tip[0] >= 0 and tip[1] <= w and tip[2] >= 0 and tip[3] <= h, (seen, tip))
    shot(pg, f"phone-step-more-{tag}")
    pg.goto(BOARD + "/?item=a42"); loaded(pg, 42)
    fit = pg.evaluate("() => { const b = document.querySelector('#brief .bbody'); return [document.documentElement.scrollWidth, b.scrollWidth, b.clientWidth] }")
    check(f"{tag}: long unbroken text stays inside the sheet", fit[0] <= w and fit[1] <= fit[2], fit)
    shot(pg, f"phone-long-{tag}")
    pg.goto(BOARD + "/items/a42/brief"); pg.wait_for_selector("#brief-page article")
    check(f"{tag}: long unbroken text does not widen the full page", pg.evaluate("() => document.documentElement.scrollWidth") <= w, pg.evaluate("() => document.documentElement.scrollWidth"))
    pg.goto(BOARD + f"/items/a{n}/brief"); pg.wait_for_selector("#brief-page article"); shot(pg, f"phone-full-{tag}")
    bb = pg.eval_on_selector("#brief-page .bback a.b", "e => { const r = e.getBoundingClientRect(), t = document.querySelector('#brief-page h1').getBoundingClientRect(); return [r.left, r.right, r.height, r.bottom, t.top, e.scrollWidth, e.clientWidth] }")
    check(f"{tag}: the back button is on one line, inside the screen and above the title", bb[0] >= 0 and bb[1] <= w and bb[2] <= 48 and bb[3] <= bb[4] and bb[5] <= bb[6], bb); ctx.close()


def noscript(br):
    ctx = br.new_context(ignore_https_errors=True, java_script_enabled=False); ctx.add_cookies([cookie()])
    pg = ctx.new_page(); pg.goto(BOARD + "/"); pg.wait_for_selector("li.irow.hrow a.ir-link")
    check("without the script there is no panel and no button", pg.query_selector(".bopen") is None and not pg.is_visible("#brief"))
    pg.click("#agents-at-work > details > summary")
    with ctx.expect_page() as new:
        pg.click(f"{row(12)} a.ir-link")
    other = new.value; other.wait_for_url(BOARD + "/items/a12", timeout=10000)
    check("…a row's title opens the item's page", other.url == BOARD + "/items/a12", other.url); ctx.close()


# ---- what a person must not lose: each of these runs in a browser of its own, on items of its own, and again with one line of the script taken out (MUTANTS), where it must fail
NEXT = [100]


def fresh(**kw):
    """an item nobody has touched, for one scenario"""
    NEXT[0] += 1; n = NEXT[0]
    item(n, **kw); git("add", "-A"); git("commit", "-q", "-m", f"a{n}"); board_home._board_home_drop()
    return n


def soon(pg, js, arg=None):
    """True once the JavaScript test holds, False when it never does"""
    try:
        pg.wait_for_function(js, arg=arg); return True
    except Exception:  # noqa: BLE001  — the check that follows says what is missing
        print(f"     (waited and it never held: {js[:110]})", flush=True)      # so a check that fails after a wait says the wait lapsed, not only what it then saw
        return False


def until(pg, js, arg=None, limit=30.0):
    """soon() for a test that awaits (a fetch): Playwright's wait_for_function takes the promise such a test returns as a pass at once, so this asks every half second itself"""
    end = time.time() + limit
    while True:
        try:
            if pg.evaluate(js, arg): return True
        except Exception:  # noqa: BLE001  — a page drawn anew in between: asked again
            pass
        if time.time() >= end: return False
        pg.wait_for_timeout(500)


def tokened(pg, n):
    """the row's own box is drawn once its token has come"""
    pg.wait_for_function("(s) => { const i = document.querySelector(s + ' form.hanswer input[name=token]'); return !!i && !!i.value }", arg=row(n))


def rowtype(pg, n, text):
    pg.evaluate("([s, v]) => { const t = document.querySelector(s + ' form.hanswer textarea'); t.value = v; t.dispatchEvent(new Event('input', {bubbles: true})) }", [row(n), text])


def rowshut(pg, n):
    return pg.evaluate("(s) => { const f = document.querySelector(s + ' form.hanswer'); return [f.querySelector('button[name=act]').disabled, f.getAttribute('aria-busy')] }", row(n))


def panelsend(pg):
    return pg.evaluate("() => { const b = document.querySelector('#brief button[name=act]'); return b ? [b.disabled, b.getAttribute('aria-busy') === 'true', b.textContent.trim()] : null }")


def shut_panel(pg):
    """close it, and wait for the history to have gone back before anything else is opened"""
    pg.click("#brief [data-bact=close]"); closed(pg); pg.wait_for_function("() => location.search === ''")


def posts_of(pg):
    sent = []
    pg.on("request", lambda q: sent.append(q.url) if q.method == "POST" and q.url.endswith("/answer") else None)
    return lambda n: len([u for u in sent if u.endswith(f"/items/a{n}/answer")])


ARMED = "() => { const e = new Event('beforeunload', {cancelable: true}); window.dispatchEvent(e); return e.defaultPrevented }"      # would leaving be asked about
ROW_SEND = "(s) => { const f = document.querySelector(s + ' form.hanswer'); f.querySelector('input[name=choice]').click(); f.requestSubmit(f.querySelector('button[name=act]')) }"
STORED = "() => sessionStorage.getItem('ss-brief-drafts') || ''"


def sc_double(pg, say):
    a, b, c = fresh(), fresh(), fresh()
    count = posts_of(pg); home(pg); tokened(pg, a); held = []
    pg.route(f"**/items/a{a}/answer", lambda r: held.append(r))
    open_(pg, a); pg.click("#brief .acard:has-text('Drop')"); pg.click("#brief button[name=act]")
    soon(pg, "() => document.querySelector('#brief button[name=act]').disabled")
    shut = rowshut(pg, a)
    say("a send under way from the panel shuts the row's Send", shut == [True, "true"], shut)
    say("…and leaving the page is asked about while it is", pg.evaluate(ARMED))
    shut_panel(pg); open_(pg, a); got = panelsend(pg)
    say("…the item opened again has its Send shut and busy, and its label unchanged", bool(got) and got[0] and got[1] is True and "Sending" not in got[2], got)
    pg.evaluate("""(s) => { const r = document.querySelector(s + ' form.hanswer'), p = document.querySelector('#brief form.ianswer'); r.requestSubmit(); if (p) p.requestSubmit();
        for (const f of [r, p]) { const t = f && f.querySelector('textarea'); if (t) t.dispatchEvent(new KeyboardEvent('keydown', {key: 'Enter', ctrlKey: true, bubbles: true})) } }""", row(a))
    pg.wait_for_timeout(500)
    say("…and no way of sending it again makes a second request", count(a) == 1 and len(held) == 1, (count(a), len(held)))
    held[0].continue_(); soon(pg, "() => !!document.querySelector('#brief .bsent .bnext')")
    say("one answer is recorded", len(answers(a)) == 1, answers(a))
    say("…and then leaving is not asked about", not pg.evaluate(ARMED))
    # the other way round: the row's own Send first (its request held here, so it stays under way), then the panel
    shut_panel(pg); tokened(pg, b)
    rowheld = []
    pg.route(f"**/items/a{b}/answer", lambda r: rowheld.append(r))
    pg.evaluate(ROW_SEND, row(b)); soon(pg, "(s) => !!document.querySelector(s + ' form.hanswer[aria-busy]')", row(b))
    pg.focus(f"{row(b)} a.ir-link"); pg.keyboard.press("Enter"); loaded(pg, b); got = panelsend(pg)      # by key: a row sending is dimmed and takes no pointer (data-sending), so a click would land on the list
    say("a send under way from a row shuts the panel's Send", bool(got) and got[0] and got[1] is True and "Sending" not in got[2], got)
    pg.evaluate("() => document.querySelector('#brief form.ianswer').requestSubmit()"); pg.wait_for_timeout(500)
    say("…and the panel sends nothing", count(b) == 1 and len(rowheld) == 1, (count(b), len(rowheld)))
    rowheld[0].abort()
    # a row's own send, to its end: the page it comes back as ends that draft
    home(pg); tokened(pg, c)
    where = pg.evaluate("() => [location.href, Math.round(window.scrollY)]"); pg.evaluate("() => { window.__same = 1 }")
    pg.evaluate(ROW_SEND, row(c))
    pg.wait_for_selector(row(c) + ".sent"); kept = pg.evaluate(STORED)
    say("a row's own send records once and leaves no draft of it", len(answers(c)) == 1 and f'"a{c}"' not in kept, (answers(c), kept))
    say("…and the page stays where it was: same address and scroll, the document not reloaded, the row marked sent in place",
        pg.evaluate("() => [location.href, Math.round(window.scrollY), window.__same === 1]") == where + [True], (where, pg.evaluate("() => [location.href, Math.round(window.scrollY), window.__same]")))


ROW_WATCH = """(s) => { window.__rowlog = []; const t0 = performance.now(); let last = '';
    new MutationObserver(() => { const r = document.querySelector(s), f = r && r.querySelector('form.hanswer');
        const v = r ? [r.querySelectorAll('.bsentline').length, r.classList.contains('sent'), !!f, !!f && f.hidden].join() : 'no row';
        if (v !== last) { last = v; window.__rowlog.push([Math.round(performance.now() - t0), v]) } }).observe(document.body, {childList: true, subtree: true, attributes: true}) }"""      # [ms after the send, "Sent lines, dimmed, has a form, form hidden"] at each change of the row

STEP_ITEM = dict(ask=None, opts=None, state="your-step", step="run the one line `true`", needs=["home-here"])
TRIGGERS = {      # what a person does on the row, each one the form's own submit
    "option pick": lambda pg, n: pg.evaluate(ROW_SEND, row(n)),
    "comment": lambda pg, n, t="why is this the one to ship?": (rowtype(pg, n, t), pg.evaluate("(s) => { const f = document.querySelector(s + ' form.hanswer'); f.requestSubmit(f.querySelector('button[name=act]')) }", row(n))),
    "Done": lambda pg, n: pg.evaluate("(s) => { const f = document.querySelector(s + ' form.hanswer'); f.requestSubmit(f.querySelector('button[value=done]')) }", row(n)),
    "step note": lambda pg, n, t="a note, the step stays open": (rowtype(pg, n, t), pg.evaluate("(s) => { const f = document.querySelector(s + ' form.hanswer'); f.requestSubmit(f.querySelector('button[value=note]')) }", row(n))),
}


def inplace(pg, say, kind, url, width):
    """a row's send keeps the page where it was: the same address (path and query), scroll and document, nothing navigated, the row says Sent. `url` is the page the row is on (a chip's `/?board=main` is read by the page
    script the same way on this one-board server: the query rides in the address and must come out of the send unchanged)."""
    n = fresh(**(STEP_ITEM if kind in ("Done", "step note") else {})); tag = f"{kind} at {width}px on {url}"
    pg.set_viewport_size({"width": width, "height": 844 if width < 800 else 800})
    pg.goto(BOARD + "/"); pg.evaluate("() => sessionStorage.clear()"); pg.goto(BOARD + url); pg.wait_for_selector(f"{row(n)} a.ir-link", state="attached"); tokened(pg, n)
    pg.evaluate("(s) => document.querySelector(s).scrollIntoView({block: 'center'})", row(n)); pg.wait_for_timeout(200)
    before = pg.evaluate("() => { window.__same = 1; return [location.href, Math.round(window.scrollY)] }")
    bodies = []; pg.on("request", lambda q: bodies.append(q.post_data or "") if q.method == "POST" and q.url.endswith(f"/items/a{n}/answer") else None)
    pg.evaluate(ROW_WATCH, row(n))      # what the row went through after the send, for the message of a check that fails
    TRIGGERS[kind](pg, n)
    ok = soon(pg, "(s) => !!document.querySelector(s + ' .bsentline')", row(n)); pg.wait_for_timeout(300)
    after = pg.evaluate("() => [location.href, Math.round(window.scrollY), window.__same === 1]")
    say(f"{tag}: the row says Sent in place and the page stays where it was (same address and query, same scroll, same document)", ok and after == before + [True] and "sent=" not in after[0],
        (before, after, pg.evaluate("() => window.__rowlog")))
    if kind in ("comment", "step note", "Done"):      # words typed with no pick are the decision (act=answer), a step note or a Done ends the step: the server takes the ask or the step off, the item asks no more, so the row is dimmed as Sent and its form put away (the `rowAgain` dim branch)
        say(f"{tag}: the item asks no more, so the row is dimmed as Sent, its form put away, with one Sent line", soon(pg, "(s) => { const l = document.querySelector(s); const f = l && l.querySelector('form.hanswer'); return !!l && l.classList.contains('sent') && (!f || f.hidden) && l.querySelectorAll('.bsentline').length === 1 }", row(n)),
            pg.evaluate("(s) => (document.querySelector(s) || {}).outerHTML.slice(0, 300)", row(n)))


NEW_ASK = "Decide: whether to hold the release for a week · Recommend: hold · Stakes: the fix is not tested yet · By: no date"
NEW_OPTS = [{"label": "Hold", "line": "Hold the release a week", "recommended": True}, {"label": "Go", "line": "Release it now", "recommended": False}]


def sc_inplace_again(pg, say):
    """a send that REALLY leaves the item asking: the question changed after the page drew the row, so his pick with a note is kept as a comment (`stalenote`) and the ask stands, now with other options. The row is
    drawn again from the page (`rowAgain`) and takes a second send, which the server records as the decision; the page stays where it was throughout."""
    n = fresh(); tag = "a pick on a question that changed"
    pg.set_viewport_size({"width": 1280, "height": 800})
    pg.goto(BOARD + "/"); pg.evaluate("() => sessionStorage.clear()"); pg.goto(BOARD + "/"); pg.wait_for_selector(f"{row(n)} a.ir-link", state="attached"); tokened(pg, n)
    pg.evaluate("(s) => document.querySelector(s).scrollIntoView({block: 'center'})", row(n)); pg.wait_for_timeout(200)
    before = pg.evaluate("() => { window.__same = 1; return [location.href, Math.round(window.scrollY)] }")
    bodies = []; pg.on("request", lambda q: bodies.append(q.post_data or "") if q.method == "POST" and q.url.endswith(f"/items/a{n}/answer") else None)
    pg.evaluate("(s) => document.querySelector(s + ' form.hanswer input[name=choice]').click()", row(n)); rowtype(pg, n, "my note on the old question")      # picked and typed: the lists' refresh leaves the row alone while it holds a draft
    rewrite(n, ask=NEW_ASK, options=NEW_OPTS)
    pg.evaluate("(s) => { const f = document.querySelector(s + ' form.hanswer'); f.requestSubmit(f.querySelector('button[name=act]')) }", row(n))
    soon(pg, "(s) => !!document.querySelector(s + ' .bsentline')", row(n)); pg.wait_for_timeout(500)
    meta = rd(n)["metadata"]; kinds = [a.get("kind") for a in meta.get("answers") or []]
    say(f"{tag}: the note is kept as a comment and the item still asks", kinds == ["comment"] and "decision" in (meta.get("needs") or []) and meta.get("ask") == NEW_ASK, (kinds, meta))
    live = soon(pg, "(s) => { const l = document.querySelector(s), f = l && l.querySelector('form.hanswer'); return !!f && !f.hidden && !!f.querySelector('input[name=choice][value=Go]') && !l.classList.contains('sent') }", row(n))
    say(f"{tag}: the row is drawn again with the new question's options and a live form, and one Sent line", live and pg.evaluate("(s) => document.querySelectorAll(s + ' .bsentline').length", row(n)) == 1,
        pg.evaluate("(s) => (document.querySelector(s) || {}).outerHTML.slice(0, 400)", row(n)))
    tokened(pg, n)
    pg.evaluate("(s) => { const f = document.querySelector(s + ' form.hanswer'); f.querySelector('input[name=choice][value=Go]').click(); f.requestSubmit(f.querySelector('button[name=act]')) }", row(n))
    done = soon(pg, "(s) => { const r = document.querySelector(s), f = r && r.querySelector('form.hanswer'), l = r ? r.querySelectorAll('.bsentline') : []; return !!r && r.classList.contains('sent') && (!f || f.hidden) && l.length === 1 && l[0].textContent.trim() !== '' }", row(n)); pg.wait_for_timeout(300)      # the outcome: the row dimmed with its one Sent line (the page script keeps that node and rewrites its text, so a new node is not the signal; the row was live and undimmed before this send)
    after = pg.evaluate("() => [location.href, Math.round(window.scrollY), window.__same === 1]"); got = answers(n)
    say(f"{tag}: a second send from the drawn-again row is recorded as the decision, the row is dimmed with one Sent line, and the page stays where it was",
        done and len(bodies) == 2 and len(got) == 1 and got[0].get("choice") == "Go" and pg.evaluate("(s) => document.querySelectorAll(s + ' .bsentline').length", row(n)) == 1 and after == before + [True] and "sent=" not in after[0],
        (bodies, got, before, after, pg.evaluate("(s) => (document.querySelector(s) || {}).outerHTML.slice(0, 400)", row(n))))


def sc_inplace_pick(pg, say): inplace(pg, say, "option pick", "/", 1280)
def sc_inplace_comment(pg, say): inplace(pg, say, "comment", "/", 1280)
def sc_inplace_done(pg, say): inplace(pg, say, "Done", "/", 1280)
def sc_inplace_note(pg, say): inplace(pg, say, "step note", "/", 1280)
def sc_inplace_chip(pg, say):
    for kind in ("option pick", "Done"): inplace(pg, say, kind, "/?board=main", 1280)
def sc_inplace_phone(pg, say):
    for kind in ("option pick", "Done", "step note"): inplace(pg, say, kind, "/", 390)


def sc_replied(pg, say):
    """a row's send the server has answered is no longer in flight: the page opened again never says a send was under way when it was left; a send that got no answer still does"""
    a, b = fresh(), fresh()
    home(pg, clean=True); tokened(pg, a)
    pg.route(f"**/items/a{a}/answer", lambda r: r.fulfill(status=403, content_type="text/plain", body="refused for this check"))
    pg.evaluate(ROW_SEND, row(a)); soon(pg, REPLIED, row(a) + " .aerr")
    kept = pg.evaluate(STORED)
    say("a row's send the server refused leaves no in-flight marker", '"s":1' not in kept, kept)
    pg.unroute(f"**/items/a{a}/answer"); home(pg)
    say("…and the page opened again does not say it was left mid-send", "under way" not in pg.inner_text(row(a)), pg.inner_text(row(a)))
    tokened(pg, b); pg.route(f"**/items/a{b}/answer", lambda r: r.abort())
    pg.evaluate(ROW_SEND, row(b)); pg.wait_for_timeout(500)
    pg.unroute(f"**/items/a{b}/answer"); home(pg)
    say("a send that got no answer, then a reload, still says it may not have been recorded", "under way" in pg.inner_text(row(b)), pg.inner_text(row(b)))


def sc_left(pg, say):
    """a decision answered by its option leaves no in-flight marker, from the panel as from the row; a stored marker says it was left mid-send only while it is a few minutes old, and Dismiss removes it from the storage"""
    a, b = fresh(), fresh()
    home(pg, clean=True); tokened(pg, a)
    pg.focus(f"{row(a)} a.ir-link"); pg.keyboard.press("Enter"); loaded(pg, a)      # by key, as the checks above do
    pg.evaluate("() => { const f = document.querySelector('#brief form.ianswer'); [...f.querySelectorAll('.acard')].find(c => c.textContent.includes('Drop')).querySelector('input[name=choice]').click(); f.requestSubmit(f.querySelector('button[name=act]')) }")
    soon(pg, "() => !!document.querySelector('#brief .bsent')")
    kept = pg.evaluate(STORED)
    say("an option answered in the panel leaves no in-flight marker", len(answers(a)) == 1 and '"s":' not in kept, (answers(a), kept))
    home(pg)
    say("…and the page opened again does not say it was left mid-send", "under way" not in pg.inner_text(row(a)), pg.inner_text(row(a)))
    seed = "([k, t]) => sessionStorage.setItem('ss-brief-drafts', JSON.stringify({[k]: {s: t, c: 'Drop'}}))"
    pg.evaluate("() => sessionStorage.setItem('ss-brief-drafts', JSON.stringify({a12: {x: 'Drop'}}))"); home(pg)
    say("a pick set aside for an item that asks nothing now is not told as unsent, and leaves the storage", "no longer asks" not in pg.inner_text(row(12)) and "Drop" not in pg.evaluate(STORED), (pg.inner_text(row(12)), pg.evaluate(STORED)))
    pg.evaluate(seed, [f"a{b}", 1]); home(pg)
    say("a stored marker with no time (an old build's) or an old one does not say it was left mid-send", "under way" not in pg.inner_text(row(b)), pg.inner_text(row(b)))
    pg.evaluate(seed, [f"a{b}", int(time.time() * 1000) - 60000]); home(pg)
    say("a stored marker of a minute ago still does", "under way" in pg.inner_text(row(b)), pg.inner_text(row(b)))
    pg.evaluate("(s) => document.querySelector(s + ' .bdismiss').click()", row(b))
    say("Dismiss takes the line out of the storage too", '"e"' not in pg.evaluate(STORED) and "under way" not in pg.inner_text(row(b)), pg.evaluate(STORED))


def sc_apart(pg, say):
    a, b = fresh(), fresh()
    home(pg); held = []
    pg.route(f"**/items/a{a}/answer", lambda r: held.append(r))
    open_(pg, a); pg.click("#brief .acard:has-text('Drop')"); pg.click("#brief button[name=act]"); soon(pg, "() => document.querySelector('#brief button[name=act]').disabled")
    open_(pg, b); pg.click("#brief .acard:has-text('Ship')"); got = panelsend(pg)
    say("a send under way on one item leaves another's Send on", bool(got) and not got[0], got)
    pg.click("#brief button[name=act]"); soon(pg, "() => !!document.querySelector('#brief .bsent .bnext')")
    say("…which records its own answer", len(answers(b)) == 1 and answers(a) == [], (answers(a), answers(b)))
    held[0].fulfill(status=403, content_type="text/plain", body="refused for this check")
    soon(pg, "() => !document.getElementById('brief-toast').hidden")
    told = pg.inner_text("#brief-toast")
    say("the send that failed is told, with its item, though another is open", "refused for this check" in told and f"a{a}" in told and state(pg)["url"] == f"/?item=a{b}", (told, state(pg)))
    pg.wait_for_timeout(4600)
    say("…and the line stays until it is acted on", pg.is_visible("#brief-toast"))
    pg.click("#brief-toast button.main"); loaded(pg, a); s = state(pg)
    why = pg.inner_text("#brief .aerr")
    say("…its button opens the item, which says why and keeps the pick", "refused for this check" in why and "Drop" in s["pick"] and s["send"], (why, s))


def sc_timeout(pg, say):
    n = fresh(); pg.clock.install(); home(pg); held = []
    pg.route(f"**/items/a{n}/answer", lambda r: held.append(r))
    open_(pg, n); pg.fill("#brief textarea", "kept when no reply comes"); pg.click("#brief button[name=act]"); pg.wait_for_selector("#brief button[name=act]:disabled")
    pg.clock.fast_forward(31000); pg.wait_for_function(REPLIED, arg="#brief .aerr"); s = state(pg); why = pg.inner_text("#brief .aerr")
    say("a send with no reply ends after its time, says it is not known whether it was recorded, and keeps the note",
        "may or may not have been recorded" in why and s["note"] == "kept when no reply comes" and s["send"] and answers(n) == [], (why, s))


def sc_failed_load(pg, say):
    n = fresh(); home(pg); tokened(pg, n); rowtype(pg, n, "typed before the read failed")
    pg.evaluate("() => { window.sameDocument = true }")
    broken = re.compile(rf"/items/a{n}/brief$")
    pg.route(broken, lambda r: r.fulfill(status=500, body="broken")); pg.click(f"{row(n)} a.ir-link")
    soon(pg, "() => !!document.querySelector('#brief .bfail')"); pg.wait_for_timeout(500)
    got = pg.evaluate("""() => ({same: window.sameDocument === true, url: location.pathname + location.search, text: (document.querySelector('#brief .bfail') || {}).innerText || '',
        link: (document.querySelector('#brief .bfail a') || {getAttribute: () => ''}).getAttribute('href')})""")
    say("a brief that cannot be read stays on the list and says so", got["same"] and got["url"] == f"/?item=a{n}" and "This item could not be read." in got["text"], got)
    say("…with a way to try again and a link to the item's page", "Try again" in got["text"] and got["link"] == f"/items/a{n}", got)
    say("…and the row keeps what was typed", rowstate(pg, n)["note"] == "typed before the read failed", rowstate(pg, n))
    shot(pg, "desktop-failed")
    pg.unroute(broken); pg.click("#brief .bretry"); loaded(pg, n)
    say("…Try again reads it, the draft in its box", state(pg)["note"] == "typed before the read failed", state(pg))
    # recorded, and then the item cannot be read again
    m = fresh(); home(pg); open_(pg, m); pg.evaluate("() => { window.sameDocument = true }")
    again = re.compile(rf"/items/a{m}/brief(\?.*)?$")      # every read of it from here on: the read after the send, and any the live refresh asks for
    pg.route(again, lambda r: r.fulfill(status=500, body="broken"))
    pg.route(re.compile(r"/render-stamp(\?.*)?$"), lambda r: r.fulfill(status=500, body="held back"))      # the lists stay as they are, so the row below is the one that was marked
    pg.click("#brief .acard:has-text('Ship')"); pg.click("#brief button[name=act]")
    soon(pg, "() => !!document.querySelector('#brief .bretry')")
    text = pg.inner_text("#brief"); r = rowstate(pg, m)
    say("a send recorded on an item that then cannot be read says it was sent, in the same page",
        "Sent. The item could not be read again." in text and pg.evaluate("() => window.sameDocument === true") and state(pg)["url"] == f"/?item=a{m}" and len(answers(m)) == 1, (text, answers(m)))
    say("…leaves no box to send it twice, and marks the row", pg.query_selector("#brief textarea") is None and r["sent"], r)
    pg.unroute(again)
    # Once the route is gone, the panel's own live refresh may read the item before this click lands and draw the item over the Try again button (Playwright then waits for a button that
    # is gone, until the 10 s limit). Either way the item is read, which is what the checks below assert, so a button that went away while clicking is not a failure; one still there is.
    try: pg.click("#brief .bretry", timeout=3000)
    except Exception:  # noqa: BLE001
        if pg.query_selector("#brief .bretry") is not None: raise
    soon(pg, "() => !document.querySelector('#brief .bretry')")
    soon(pg, "() => document.querySelector('#brief').innerText.includes('Sent')")
    say("…and reads it on asking, still saying it was sent", pg.query_selector("#brief .bretry") is None and pg.query_selector("#brief article.bitem .bsent .isent.ok") is not None, pg.inner_text("#brief"))


def sc_drafts(pg, say):
    n = fresh(); home(pg); open_(pg, n); pg.click("#brief .acard:has-text('Drop')"); pg.fill("#brief textarea", "kept across the pages"); away(pg)
    kept = lambda s: s["note"] == "kept across the pages" and "Drop" in s["pick"]
    onpage = "() => { const t = document.querySelector('#brief-page textarea'), c = document.querySelector('#brief-page input[name=choice]:checked'); return [t ? t.value : '', c ? c.value : ''] }"
    pg.reload(); loaded(pg, n); s = state(pg)
    say("a reload brings the draft back to the panel", kept(s), s)
    tokened(pg, n); r = rowstate(pg, n)
    say("…and to the row", r["note"] == "kept across the pages" and "Drop" in r["pick"], r)
    say("…and with the draft kept, leaving is not asked about", not pg.evaluate(ARMED))
    pg.click("#brief .bhead a.ir-link"); pg.wait_for_url(BOARD + f"/items/a{n}"); pg.go_back(); loaded(pg, n); s = state(pg)
    say("the item's link and Back keep it", kept(s), s)
    pg.click("#brief [data-bact=full]"); pg.wait_for_url(BOARD + f"/items/a{n}/brief"); pg.wait_for_selector("#brief-page article"); got = pg.evaluate(onpage)
    say("Full screen shows it", got[0] == "kept across the pages" and "Drop" in got[1], got)
    pg.fill("#brief-page textarea", "kept across the pages, and changed there"); pg.reload(); pg.wait_for_selector("#brief-page article"); got = pg.evaluate(onpage)
    say("…keeps it over a reload", got[0] == "kept across the pages, and changed there" and "Drop" in got[1], got)
    pg.go_back(); loaded(pg, n); soon(pg, "() => document.querySelector('#brief textarea').value.endsWith('changed there')"); s = state(pg)
    say("…and Back to the panel shows what was written there", s["note"] == "kept across the pages, and changed there" and "Drop" in s["pick"], s)


def sc_no_storage(pg, say):
    pg.add_init_script("""(() => { const real = Storage.prototype.setItem; Storage.prototype.setItem = function (k, v) {
        if (String(k).startsWith('ss-brief-')) throw new DOMException('full', 'QuotaExceededError'); return real.call(this, k, v) } })()""")
    n = fresh(); home(pg); open_(pg, n)
    say("where the browser keeps nothing: with nothing written, leaving is not asked about", not pg.evaluate(ARMED))
    pg.fill("#brief textarea", "only in this page")
    say("…and with a draft it is", pg.evaluate(ARMED))
    pg.fill("#brief textarea", "")
    say("…until the draft is gone", not pg.evaluate(ARMED))


def sc_lost_pick(pg, say):
    n = fresh(); home(pg); open_(pg, n); pg.click("#brief .acard:has-text('Drop')"); pg.fill("#brief textarea", "a note on the first question")
    shut_panel(pg)
    rewrite(n, ask=ASK.replace("next version", "other version")); open_(pg, n)
    soon(pg, "() => { const e = document.querySelector('#brief .aerr'); return !!e && !e.hidden && e.textContent.includes('The question changed since you picked') }")
    s = state(pg); foot = pg.inner_text("#brief .bfoot")
    say("a pick dropped because the question changed is named under Send",
        "The question changed since you picked" in foot and "Drop" in foot and s["pick"] == "" and s["note"] == "a note on the first question", (foot, s))
    told = pg.evaluate("(s) => (document.querySelector(s + ' .bnote') || {}).textContent || ''", row(n))
    say("…and on the row", "Drop" in told, told)
    shot(pg, "desktop-lost-pick")
    pg.click("#brief .acard:has-text('Wait')"); soon(pg, "() => document.querySelector('#brief .aerr').hidden")
    say("…and a new pick puts the line away", pg.eval_on_selector("#brief .aerr", "e => e.hidden") and pg.query_selector(f"{row(n)} .bnote") is None)


def click_marked(pg, sel, phase=None):
    """click, and mark the read that click starts (a header on the fetch it makes at once), so a route holds that read and not one the page's own refresh started;
    with phase, window.__phase is set in the same script, right before the click, so no fetch can start between the two"""
    pg.evaluate("""([sel, phase]) => { if (phase) window.__phase = phase; const f = window.fetch; window.fetch = (u, o) => f(u, Object.assign({}, o, {headers: Object.assign({}, o && o.headers, {'X-Asked': '1'})}));
        try { document.querySelector(sel).click(); } finally { window.fetch = f; } }""", [sel, phase])


def sc_held(pg, say):
    n = fresh(ask=None, opts=None, state="your-step", step="run the one line `true`", needs=["home-here"])
    home(pg); open_(pg, n); pg.fill("#brief textarea", "a note on the old step")
    rewrite(n, state="", step="", needs=["decision"], ask=ASK, options=OPTS)
    pg.click("#brief button[value=done]")
    soon(pg, "() => !!document.querySelector('#brief .bheld')")
    held = pg.evaluate("() => { const h = document.querySelector('#brief .bheld'); return h ? [h.querySelector('code').textContent, [...h.querySelectorAll('button')].map(b => b.textContent)] : null }")
    say("Done with a note on a step that is gone records nothing; the note that fits no box is held, offered with Copy and Put it in the box",
        bool(held) and held[0] == "a note on the old step" and "Put it in the box" in held[1] and "Discard" in held[1] and len(held[1]) >= 3 and answers(n) == [], (held, answers(n)))
    say("…and is not put in the decision's box by itself", state(pg)["note"] == "", state(pg))
    shot(pg, "desktop-held")
    pg.reload(); loaded(pg, n)
    say("…a reload keeps it held", pg.query_selector("#brief .bheld code") is not None and pg.inner_text("#brief .bheld code") == "a note on the old step")
    pg.click("#brief .bheld .buse"); soon(pg, "() => !document.querySelector('#brief .bheld')"); s = state(pg)
    say("…Put it in the box does so", s["note"] == "a note on the old step" and pg.query_selector("#brief .bheld") is None, s)
    # a comment that was being written when the item became a question
    m = fresh(ask=None, opts=None); home(pg); open_(pg, m); pg.fill("#brief textarea", "only a comment"); away(pg)
    rewrite(m, needs=["decision"], ask=ASK, options=OPTS); pg.evaluate("() => document.dispatchEvent(new CustomEvent('stackshot:newer', {detail: 424242}))")
    soon(pg, "() => !!document.querySelector('#brief .bchanged')")
    # the live refresh the write started lands while the read Show latest asked for is under way (it did by chance, often enough to fail one run in twenty): here every time
    plain, asked = re.compile(rf"/items/a{m}/brief$"), []
    pg.route(plain, lambda r: r.continue_() if asked or "x-asked" not in r.request.headers else asked.append(r))
    click_marked(pg, "#brief .bchanged button")
    for _ in range(40):
        if asked: break
        pg.wait_for_timeout(100)
    pg.evaluate("() => document.dispatchEvent(new CustomEvent('stackshot:newer', {detail: 424243}))"); pg.wait_for_timeout(300)
    if asked: asked[0].continue_()
    pg.unroute(plain); soon(pg, "() => !!document.querySelector('#brief .bheld')")
    s = state(pg)
    say("a comment under way does not move into a decision's box", s["note"] == "" and pg.query_selector("#brief .bheld code") is not None and pg.inner_text("#brief .bheld code") == "only a comment", s)
    pg.click("#brief .bheld .bdrop")
    say("…and Discard drops it", soon(pg, "() => !document.querySelector('#brief .bheld')") and "only a comment" not in pg.evaluate(STORED), pg.evaluate(STORED))


def latest_fails(pg, say, stray):
    m = fresh(ask=None, opts=None); home(pg); open_(pg, m); pg.fill("#brief textarea", "only a comment"); away(pg)
    rewrite(m, needs=["decision"], ask=ASK, options=OPTS); pg.evaluate("() => document.dispatchEvent(new CustomEvent('stackshot:newer', {detail: 424250}))")
    soon(pg, "() => !!document.querySelector('#brief .bchanged')")
    # every fetch the page makes carries the phase it was made in, stamped when fetch is called (not when the request reaches the route), so a read the page's own live
    # refresh started before the click is never counted as one made after it, however late it arrives; only the reads of the 'after' phase are asserted on
    pg.evaluate("""() => { window.__phase = 'before'; const f = window.fetch;
        window.fetch = (u, o) => { const h = new Headers(o && o.headers); h.set('X-Phase', window.__phase); return f(u, Object.assign({}, o, {headers: h})) } }""")
    plain, held, reads, strays = re.compile(rf"/items/a{m}/brief$"), [], [], []

    def route(r):
        if not held and "x-asked" in r.request.headers: held.append(r)
        elif r.request.headers.get("x-phase") == "after": reads.append(r.request.url); r.continue_()
        else: strays.append(r.request.url); r.continue_()

    def waited(count):
        for _ in range(40):
            if len(reads) >= count: return True
            pg.wait_for_timeout(100)
        return False
    pg.route(plain, route)
    if stray:      # a read of the page's own, made before the click and landing at the route before it (what the live refresh does by chance): it must not count
        pg.evaluate("(u) => fetch(u, {credentials: 'same-origin'}).catch(() => 0)", BOARD + f"/items/a{m}/brief")
        for _ in range(40):
            if strays: break
            pg.wait_for_timeout(100)
    click_marked(pg, "#brief .bchanged button", "after")
    for _ in range(40):
        if held: break
        pg.wait_for_timeout(100)
    # a read that must not happen has nothing to wait on: this window is for a wrongly started read to reach the route
    pg.evaluate("() => document.dispatchEvent(new CustomEvent('stackshot:newer', {detail: 424251}))"); pg.wait_for_timeout(300)
    waiting = len(reads)
    if held: held[0].fulfill(status=500, body="broken")
    soon(pg, "() => (document.querySelector('#brief .bchanged') || {innerText: ''}).innerText.includes('could not be read')")
    say("a read Show latest asked for that fails says so, and the check that came during it ran after it" + (", with a read of the page's own made before the click" if stray else ""),
        waiting == 0 and waited(1) and "could not be read" in pg.inner_text("#brief .bchanged") and (not stray or (len(strays) >= 1 and BOARD + f"/items/a{m}/brief" in strays)), (waiting, reads, strays))
    again = len(reads); pg.evaluate("() => document.dispatchEvent(new CustomEvent('stackshot:newer', {detail: 424252}))")
    say("…and a later check reads the item, so the panel is not left waiting on the read that failed", waited(again + 1), reads)
    pg.unroute(plain); pg.click("#brief .bchanged button")
    say("…and Show latest asked again draws it", soon(pg, "() => !!document.querySelector('#brief .bheld')"), pg.inner_text("#brief"))


def sc_latest_fails(pg, say): latest_fails(pg, say, False)


def sc_latest_fails_stray(pg, say): latest_fails(pg, say, True)


def sc_older_read(pg, say):
    n = fresh(); home(pg); open_(pg, n); late = []
    plain = re.compile(rf"/items/a{n}/brief$")
    pg.route(plain, lambda r: late.append((r, r.fetch())))
    pg.evaluate("() => document.dispatchEvent(new CustomEvent('stackshot:newer', {detail: 987654}))")
    for _ in range(40):
        if late: break
        pg.wait_for_timeout(100)
    pg.click("#brief .acard:has-text('Drop')"); pg.click("#brief button[name=act]"); pg.wait_for_selector("#brief .bsent .bnext")
    late[0][0].fulfill(response=late[0][1]); pg.wait_for_timeout(700)
    say("an older read that lands late does not put the item back", pg.query_selector("#brief .bsent .isent.ok") is not None and pg.query_selector("#brief form.ianswer[data-cards]") is None, pg.inner_text("#brief"))
    pg.unroute(plain)
    rewrite(n, needs=["decision"], ask=ASK.replace("next version", "later version"), options=OPTS)
    pg.evaluate("() => document.dispatchEvent(new CustomEvent('stackshot:newer', {detail: 987655}))")
    soon(pg, "() => !!document.querySelector('#brief form.ianswer[data-cards]')")
    say("an item that asks again drops the last answer's notice", pg.query_selector("#brief form.ianswer[data-cards]") is not None and pg.query_selector("#brief .bsent") is None, pg.inner_text("#brief"))


def sc_standalone(pg, say):
    pg.add_init_script("Object.defineProperty(Navigator.prototype, 'standalone', {configurable: true, get: () => true})")
    n = fresh(); home(pg); tokened(pg, n); rowtype(pg, n, "typed before the tap")
    link = f"{row(n)} a.ir-link"
    say("this check runs as the installed app, on a link that asks for a new tab", pg.evaluate("() => navigator.standalone === true") and pg.get_attribute(link, "target") == "_blank", pg.get_attribute(link, "target"))
    pg.evaluate("() => { window.sameDocument = true }"); pg.click(link); pg.wait_for_timeout(1500)
    got = pg.evaluate("() => ({same: window.sameDocument === true, url: location.pathname + location.search, open: !!document.querySelector('#brief:not([hidden])')})")
    say("in the installed app a title opens the panel, in the same page", got == {"same": True, "url": f"/?item=a{n}", "open": True}, got)
    loaded(pg, n)
    say("…with what was typed in the row", state(pg)["note"] == "typed before the tap", state(pg))
    pg.click("#brief .bhead a.ir-link"); pg.wait_for_url(BOARD + f"/items/a{n}"); pg.go_back(); loaded(pg, n)
    say("…and the item's link and Back keep it", state(pg)["note"] == "typed before the tap", state(pg))
    pg.evaluate("() => { const a = document.body.appendChild(document.createElement('a')); a.id = 'other-link'; a.href = '/items/a12'; a.target = '_blank'; a.textContent = 'another'; a.style.cssText = 'position:fixed;left:8px;bottom:8px;z-index:99' }")
    pages = len(pg.context.pages); pg.click("#other-link"); pg.wait_for_url(BOARD + "/items/a12")
    say("…and any other such link still opens in the app's own window", len(pg.context.pages) == pages, len(pg.context.pages))


def sc_leftover(pg, say):
    home(pg); open_(pg, 15); pg.fill("#brief textarea", "left on an item with no box on its row")
    say("a draft in the open panel holds the live refresh", pg.evaluate("() => ssBrief.draft()"))
    shut_panel(pg)
    say("…and holds nothing once its box is no longer on the page", not pg.evaluate("() => ssBrief.draft()"))
    open_(pg, 15)
    say("…while the draft itself is kept", state(pg)["note"] == "left on an item with no box on its row", state(pg))


def sc_next_folded(pg, say):
    n, _ = fresh(), fresh(); home(pg); open_(pg, n); pg.click("#brief .acard:has-text('Ship')"); pg.click("#brief button[name=act]"); pg.wait_for_selector("#brief .bsent .bnext")
    pg.evaluate("(s) => document.querySelectorAll('#your-move li.irow.hrow').forEach(li => { if (!li.matches(s)) li.style.display = 'none' })", row(n))
    pg.click("#brief .bnext")
    went = soon(pg, "(k) => { const a = document.querySelector('#brief article'); return !!a && a.getAttribute('data-key') !== k }", f"a{n}")
    say("next goes on to a question in a folded part of the list instead of saying all are answered", went and state(pg)["open"], state(pg))


def sc_row_redrawn(pg, say):
    """the lists' refresh lands right after a send and draws the row anew, as it does at random in the check above: the row then has no box and keeps one Sent line (dimmed, class `sent`): the page puts the line back on a row the board no longer asks a question of"""
    n = fresh(); home(pg); open_(pg, n); pg.click("#brief .acard:has-text('Drop')")
    meta = "() => +((document.querySelector('meta[name=\"stackshot-rendered\"]') || {}).content || 0)"
    seen = pg.evaluate(meta)    # the stamp the page holds at the send
    pg.click("#brief button[name=act]"); pg.wait_for_selector("#brief .bsent .bnext")
    drawn = f"() => {{ const l = document.querySelector({json.dumps(row(n))}); return !!l && !l.querySelector('form.hanswer') && l.querySelectorAll('.bsentline').length === 1 }}"
    # The page swaps the lists only for a render stamp later than the one it holds (the server draws the board again right after the write, with a later stamp even within the same second)
    # and only while nothing is focused, picked or typed. A focus before that leaves the marked row as it is, so the focus waits for the stamp, and the fields are let go first.
    # The page's own refresh may land first and draw the row anew, taking the newest stamp: a row drawn anew (no box, one Sent line) passes as well as a stamp later than the one seen at the send.
    newer = f"""async (seen) => {{ if (await ({drawn})()) return true;
        try {{ const r = await fetch('/render-stamp', {{cache: 'no-store', credentials: 'same-origin'}}); return (await r.json()).ts > seen }} catch (e) {{ return false }} }}"""
    stamped = until(pg, newer, seen)
    stamp_now = "async () => { try { return (await (await fetch('/render-stamp', {cache: 'no-store', credentials: 'same-origin'})).json()).ts } catch (e) { return String(e) } }"
    server = pg.evaluate(stamp_now)
    pg.evaluate("() => { const a = document.activeElement; if (a && a !== document.body && a.blur) a.blur() }")
    say("the server draws a newer board after the send, for the lists to take", stamped, f"stamp seen at the send {seen}, server stamp {server}, page stamp now {pg.evaluate(meta)}, row {rowstate(pg, n)}")
    poll(pg, drawn)      # the focus brings the refresh now, not at the page's own pace
    redrawn = soon(pg, drawn)
    say("the lists' refresh after a send draws the row anew, with no box and one Sent line", redrawn, {"page stamp": pg.evaluate(meta), "server stamp": pg.evaluate(stamp_now), **rowstate(pg, n)})
    ok, r = row_put_away(pg, n)
    say("…and the row then has no box to send it twice", ok and not r.get("form"), r)


def sc_files(pg, say):
    """a note written in the panel with a file attached is sent WITH the file (`files=<ids>`), a refused send keeps the chip so it can be retried, and after the send the panel's box has no chip left"""
    n = fresh(); home(pg); open_(pg, n); box = "#brief form.ianswer"; posts = []
    pg.on("request", lambda q: posts.append(q.post_data or "") if q.method == "POST" and q.url.endswith(f"/items/a{n}/answer") else None)
    pg.wait_for_selector(f"{box}[data-attach] .attach-btn", state="attached")
    pg.set_input_files(f"{box} #file-input", {"name": "proof-note.txt", "mimeType": "text/plain", "buffer": b"a file of the note"})
    soon(pg, "() => { const f = document.querySelector('#brief form.ianswer'); return !!f && !!f._ids && f._ids() !== '' }")
    pg.fill(f"{box} textarea", "a note with a file")
    pg.route(f"**/items/a{n}/answer", lambda r: r.fulfill(status=400, content_type="text/plain", body="not today"))
    pg.click(f"{box} button[name=act]"); pg.wait_for_function(REPLIED, arg=f"{box} .aerr")
    say("a refused send keeps the file's chip, so the note can be sent again", pg.locator(f"{box} .attach-chips .chip").count() == 1 and pg.evaluate("() => document.querySelector('#brief form.ianswer')._ids() !== ''"), pg.inner_text("#brief"))
    pg.unroute(f"**/items/a{n}/answer")
    pg.click(f"{box} button[name=act]"); pg.wait_for_selector("#brief .bsent")
    sent = [b for b in posts if "text=a+note+with+a+file" in b]
    say("the note's send names the file (`files=` with its id)", len(sent) == 2 and all(re.search(r"(?:^|&)files=[^&]+", b) for b in sent), posts)
    got = [a for a in (rd(n).get("metadata") or {}).get("answers") or [] if a.get("files")]
    say("the item records the note with the file, not a plain comment", len(got) == 1 and [f.get("name") for f in got[0]["files"]] == ["proof-note.txt"], rd(n).get("metadata"))
    say("after the send the panel's box shows no chip", pg.locator(f"{box} .attach-chips .chip").count() == 0, pg.inner_text("#brief"))


def sc_files_row(pg, say):
    """a home row's note with a file is sent with it, and the row that stays on the page (marked sent where it stands) keeps no chip, so a second send could not name a file the server already took"""
    n = fresh(); home(pg); tokened(pg, n); form = f"{row(n)} form.hanswer"; posts = []
    pg.on("request", lambda q: posts.append(q.post_data or "") if q.method == "POST" and q.url.endswith(f"/items/a{n}/answer") else None)
    pg.wait_for_selector(f"{form}[data-attach] .attach-btn", state="attached")
    pg.set_input_files(f"{form} #file-input", {"name": "row-note.txt", "mimeType": "text/plain", "buffer": b"a file of the row note"})
    soon(pg, "(s) => { const f = document.querySelector(s); return !!f && !!f._ids && f._ids() !== '' }", form)
    TRIGGERS["comment"](pg, n, "a row note with a file"); pg.wait_for_selector(row(n) + ".sent")
    say("a row's note names its file", len(posts) == 1 and re.search(r"(?:^|&)files=[^&]+", posts[0]) is not None, posts)
    say("…the item records it with the file", [f.get("name") for a in (rd(n).get("metadata") or {}).get("answers") or [] for f in a.get("files") or []] == ["row-note.txt"], rd(n).get("metadata"))
    say("…and the row that stays marked sent has no chip left", pg.evaluate("(s) => { const f = document.querySelector(s); return !f || !f._ids || f._ids() === '' }", form), pg.inner_text(row(n)))


def sc_redrawn_tip(pg, say):
    n = fresh(); home(pg); open_(pg, n); tid, button = f"#xp-brief-help-a{n}", f"#xpb-brief-help-a{n}"
    pg.click(button)
    # rewrite() changes the board, and the home page's live poll then swaps its rows and fires stackshot:swapped, which the "?" script also answers by drawing an open one again:
    # if that lands before the check below, a panel that forgot its own stackshot:redrawn would still show the tip open. So only the panel's event may reach the "?" here.
    pg.evaluate("() => document.addEventListener('stackshot:swapped', (e) => e.stopImmediatePropagation(), true)")
    rewrite(n, ask=ASK.replace("next version", "newer version"))
    pg.evaluate("() => document.dispatchEvent(new CustomEvent('stackshot:newer', {detail: 313131}))")
    soon(pg, "() => document.querySelector('#brief').innerText.includes('newer version')")
    say("a ? left open stays open when the item is drawn anew", visible(pg, tid) == "visible", pg.inner_text("#brief"))
    pg.click(button); say("…and one click puts it away", visible(pg, tid) == "hidden")
    pg.click(button); pg.evaluate("() => history.back()"); closed(pg); open_(pg, n)
    say("…and one left open when the panel was left is not open when the item is opened again", visible(pg, tid) == "hidden", state(pg))


def pwidth(pg): return pg.evaluate("() => document.getElementById('brief').getBoundingClientRect().width")


def bwidth(pg):
    """the board column beside the open panel: the layout's width less its padding"""
    return pg.evaluate("() => { const l = document.getElementById('layout'), c = getComputedStyle(l); return l.clientWidth - parseFloat(c.paddingLeft) - parseFloat(c.paddingRight) }")


def drag(pg, dx, hold=None):
    """the handle taken by its middle and moved by dx px (a negative dx widens the panel); `hold` runs while the button is still down"""
    b = pg.locator("#brief-resize").bounding_box(); x, y = b["x"] + b["width"] / 2, b["y"] + b["height"] / 2
    pg.mouse.move(x, y); pg.mouse.down(); pg.mouse.move(x + dx, y, steps=10)
    if hold: hold()
    pg.mouse.up()


def sc_resize(pg, say):
    """the panel's width on a wide screen: dragged by the handle (the board column gives way), kept across a reload and another item, moved by the arrow keys, set back by a double click, cut to the window and
    to the range; a kept value that is no good is ignored"""
    n, m = fresh(), fresh(); home(pg, clean=True); open_(pg, n)
    w0, c0 = pwidth(pg), bwidth(pg); h = pg.get_attribute("#brief-resize", "role")
    say("the panel is 560 px wide until it is dragged, and the handle is a separator", abs(w0 - 560) < 1.5 and h == "separator", (w0, h))
    say("the handle shows on hover, as a col-resize edge", (pg.hover("#brief-resize"), pg.evaluate("() => getComputedStyle(document.getElementById('brief-resize')).cursor"),
        pg.evaluate("() => getComputedStyle(document.getElementById('brief-resize'), '::after').opacity"))[1:] == ("col-resize", "1"))
    seen = {}
    def mid(): seen.update(cls=pg.evaluate("() => document.body.classList.contains('brief-resizing')"), sel=pg.evaluate("() => getComputedStyle(document.body).userSelect"),
                           frame=pg.evaluate("() => { const f = document.querySelector('#brief iframe'); return f ? getComputedStyle(f).pointerEvents : 'none' }"))
    drag(pg, -120, mid)
    w1, c1 = pwidth(pg), bwidth(pg)
    say("dragging the handle 120 px to the left widens the panel by 120 px", abs(w1 - w0 - 120) < 1.5, (w0, w1))
    say("…and the board column narrows by as much", abs((c0 - c1) - 120) < 1.5, (c0, c1))
    say("…the page cannot be selected while it is dragged, and is again after", seen.get("cls") and seen.get("sel") == "none" and seen.get("frame") == "none"
        and pg.evaluate("() => !document.body.classList.contains('brief-resizing') && getComputedStyle(document.body).userSelect !== 'none'"), seen)
    say("…and the handle's numbers follow", abs(float(pg.get_attribute("#brief-resize", "aria-valuenow")) - w1) < 1.5 and pg.get_attribute("#brief-resize", "aria-valuemin") == "320", pg.get_attribute("#brief-resize", "aria-valuenow"))
    pg.reload(); loaded(pg, n)
    say("a reload keeps the width", abs(pwidth(pg) - w1) < 1.5, (pwidth(pg), w1))
    pg.click("#brief [data-bact=close]"); closed(pg); open_(pg, m)
    say("another item opens at the same width", abs(pwidth(pg) - w1) < 1.5, (pwidth(pg), w1))
    pg.focus("#brief-resize"); pg.keyboard.press("ArrowLeft")
    say("an arrow key widens by 16 px", abs(pwidth(pg) - w1 - 16) < 1.5, (pwidth(pg), w1))
    pg.keyboard.press("Shift+ArrowRight")
    say("Shift with an arrow moves it by 64 px", abs(pwidth(pg) - w1 - 16 + 64) < 1.5, (pwidth(pg), w1))
    pg.reload(); loaded(pg, m)
    say("…and a key's width is kept as well", abs(pwidth(pg) - (w1 - 48)) < 1.5, (pwidth(pg), w1))
    pg.focus("#brief-resize"); pg.keyboard.press("Enter")
    say("Enter on the handle sets the default width back", abs(pwidth(pg) - 560) < 1.5 and pg.evaluate("() => localStorage.getItem('ss-brief-width')") is None, pwidth(pg))
    drag(pg, -120); pg.dblclick("#brief-resize")
    say("a double click sets the default width back and forgets the kept one", abs(pwidth(pg) - 560) < 1.5 and pg.evaluate("() => localStorage.getItem('ss-brief-width')") is None, pwidth(pg))
    drag(pg, -2000)
    say("a drag to the far left stops at the widest: the smaller of 900 px and 70% of the window", abs(pwidth(pg) - 896) < 1.5, pwidth(pg))
    drag(pg, 3000)
    say("a drag to the far right stops at 320 px", abs(pwidth(pg) - 320) < 1.5, pwidth(pg))
    drag(pg, -2000)
    pg.set_viewport_size({"width": 1000, "height": 800}); pg.wait_for_timeout(300)
    say("a smaller window cuts the kept width again, leaving the board 360 px", abs(pwidth(pg) - 640) < 1.5 and pwidth(pg) <= 700, pwidth(pg))
    pg.set_viewport_size({"width": 1280, "height": 800}); pg.wait_for_timeout(300)
    for bad in ("abc", "5000", "100", "500.5"):
        pg.evaluate("(v) => localStorage.setItem('ss-brief-width', v)", bad); pg.reload(); loaded(pg, m)
        say(f"a kept width of {bad!r} is ignored", abs(pwidth(pg) - 560) < 1.5, pwidth(pg))


def sc_resize_phone(pg, say):
    """at 390 px the panel is the bottom sheet it was and has no handle; the handle is there from 800 px"""
    n = fresh(); pg.set_viewport_size({"width": 390, "height": 844}); home(pg, clean=True); open_(pg, n)
    say("at 390 px the handle is hidden, not just inert", pg.evaluate("() => getComputedStyle(document.getElementById('brief-resize')).display") == "none" and pg.locator("#brief-resize").bounding_box() is None)
    say("…and the panel is still the sheet", pg.evaluate("() => document.documentElement.classList.contains('sheet')"))
    pg.set_viewport_size({"width": 799, "height": 800}); say("at 799 px it is hidden", pg.evaluate("() => getComputedStyle(document.getElementById('brief-resize')).display") == "none")
    pg.set_viewport_size({"width": 800, "height": 800}); say("at 800 px it is there", pg.evaluate("() => getComputedStyle(document.getElementById('brief-resize')).display") != "none")


SCENARIOS = (sc_resize, sc_resize_phone, sc_inplace_pick, sc_inplace_comment, sc_inplace_done, sc_inplace_note, sc_inplace_again, sc_inplace_chip, sc_inplace_phone, sc_double, sc_replied, sc_left, sc_apart, sc_timeout, sc_failed_load, sc_drafts, sc_no_storage, sc_lost_pick, sc_held, sc_latest_fails, sc_latest_fails_stray, sc_older_read, sc_standalone, sc_leftover, sc_next_folded, sc_row_redrawn, sc_redrawn_tip, sc_files, sc_files_row)
# (what is taken out, the text as the page serves it, what it becomes, the scenario, the check of it that must then fail)
MUTANTS = (
    ("the server's reply does not end a row's in-flight marker", "if(D[k]&&!(e.detail&&e.detail.lost))delete D[k].s;save();if(!(e.detail", "save();if(!(e.detail", sc_replied, "a row's send the server refused leaves no in-flight marker"),
    ("a pick for an item that asks nothing is still told", "if(d&&d.x&&!rowForm(li)){delete d.x;save()}", "", sc_left, "a pick set aside for an item that asks nothing now is not told as unsent, and leaves the storage"),
    ("an old marker still says the send was left", "if(now-d.s<300000)d.e=", "d.e=", sc_left, "a stored marker with no time (an old build's) or an old one does not say it was left mid-send"),
    ("the panel's width is not cut to the range", "clamp:function(n){return Math.min(W.max(),Math.max(W.min,n))}", "clamp:function(n){return n}", sc_resize, "a drag to the far left stops at the widest: the smaller of 900 px and 70% of the window"),
    ("the panel's width is not kept", "localStorage.setItem(W.key,String(n))", "0", sc_resize, "a reload keeps the width"),
    ("the handle shows on a phone", "@media(max-width:799.98px){#brief-resize{display:none}", "@media(max-width:799.98px){", sc_resize_phone, "at 390 px the handle is hidden, not just inert"),
    ("no form is locked during a send", "function lock(f,v){", "function lock(f,v){return;", sc_double, "…the item opened again has its Send shut and busy, and its label unchanged"),
    ("the rows are not locked during a send", "all('li.irow.hrow').forEach(function(li){var r=rowForm(li),k=keyOf(li);if(r&&k)l.push([k,r])});", "", sc_double, "a send under way from the panel shuts the row's Send"),
    ("the panel hears a title only after the page's own listeners", "open(k,cur?'step':'click')},true);", "open(k,cur?'step':'click')});", sc_standalone, "in the installed app a title opens the panel, in the same page"),
    ("a failed read leaves for the item's page", "function failed(me){", "function failed(me){location.assign(page(me.k));return;", sc_failed_load, "a brief that cannot be read stays on the list and says so"),
    ("drafts are not stored", "if(stored)try{if(Object.keys(D).length)", "if(0)try{if(Object.keys(D).length)", sc_drafts, "a reload brings the draft back to the panel"),
    ("a dropped pick is not named", "){d.x=d.l||d.c;d.c=''}save()}", "){d.c=''}save()}", sc_lost_pick, "a pick dropped because the question changed is named under Send"),
    ("a note that fits no box is not set aside", "function stash(d){", "function stash(d){return;", sc_held,
     "Done with a note on a step that is gone records nothing; the note that fits no box is held, offered with Copy and Put it in the box"),
    ("a check under way drops the read Show latest asked for", "if(me.asked){me.again=1;return}", "", sc_held, "a comment under way does not move into a decision's box"),
    ("a read that fails leaves the check waiting", "banner(SST('js.brief.fail_load'))}finally{end()}", "banner(SST('js.brief.fail_load'))}finally{}", sc_latest_fails,
     "…and a later check reads the item, so the panel is not left waiting on the read that failed"),
    ("an older read is drawn when it lands", "if(cur!==me||me.n!==n||SENDING[me.k])return;var old", "if(cur!==me)return;var old", sc_older_read, "an older read that lands late does not put the item back"),
    ("a redraw forgets an open ?", "\ndocument.dispatchEvent(new Event('stackshot:redrawn'))}", "}", sc_redrawn_tip, "a ? left open stays open when the item is drawn anew"),
    ("the ages are not redrawn on the page's tick", "tick();setInterval(tick,30000);", "tick();", sc_age, "the redrawn age keeps its words and counts from its time"),
    ("the lists are not swapped for a newer draw", "function swap(o,n){", "function swap(o,n){return;", sc_row_redrawn, "the lists' refresh after a send draws the row anew, with no box and one Sent line"),
    ("a closed panel keeps its ? open", "V.innerHTML='';document.dispatchEvent(new Event('stackshot:redrawn'));", "V.innerHTML='';", sc_redrawn_tip,
     "…and one left open when the panel was left is not open when the item is opened again"),
)


def play(br, scenario, patch=None):
    """one scenario in a browser context of its own: (its checks, the script errors, whether the patch found its text)"""
    ctx = br.new_context(ignore_https_errors=True, viewport={"width": 1280, "height": 800}); ctx.add_cookies([cookie()]); ctx.set_default_timeout(4000 if patch else 10000)
    said, errs, found = [], [], []
    if patch:
        def serve(route):
            if route.request.resource_type not in ("document", "script", "stylesheet") or route.request.method != "GET": return route.fallback()      # the script lives in the page or in a /static file it links
            res = route.fetch(); body = res.text()
            if patch[0] in body: found.append(True)
            route.fulfill(response=res, body=body.replace(patch[0], patch[1]))
        ctx.route("**/*", serve)
    pg = ctx.new_page(); pg.on("pageerror", lambda e: errs.append(str(e)))
    try:
        scenario(pg, lambda what, holds, got=None: said.append((what, bool(holds), got)))
    except Exception as e:  # noqa: BLE001  — a scenario that stops is a failed check, and the others still run
        said.append((f"{scenario.__name__} ran to its end", False, f"{type(e).__name__}: {str(e)[:600]}"))
    finally:
        try:
            pg.unroute_all(behavior="ignoreErrors"); ctx.unroute_all(behavior="ignoreErrors")
        finally:
            ctx.close()
    return said, errs, bool(found)


def scenarios(br, errors):
    for scenario in SCENARIOS:
        said, errs, _ = play(br, scenario); errors.extend(errs)
        for what, holds, got in said: check(what, holds, got)


def mutants(br, which):
    global SHOTS
    kept, SHOTS = SHOTS, None      # a patched page's screen would be saved over the real one of the same name
    try:
        for what, old, new, scenario, target in which:
            said, errs, found = play(br, scenario, (old, new))
            failed = [name for name, holds, _ in said if not holds]
            broken = [e for e in errs if "SyntaxError" in e]      # a script that does not parse would fail everything and prove nothing
            check(f"mutant caught: {what}", found and not broken and target in failed, {"found": found, "script": broken, "failed": failed, "checks": len(said)})
    finally:
        SHOTS = kept


def canvasview(br, errors):
    """an item with a canvas: the panel shows the canvas in a sandboxed frame, between the question and the choices, and keeps both in reach; the page's own script runs in it"""
    item(9)
    page = (f'<!doctype html><title>t</title><a href="{BOARD}/items/9">{"board" + "#" + "9"}</a><h1 id="cv">canvasword</h1><p>a mockup page</p>'
            '<script>document.getElementById("cv").textContent="ranword"</script>').encode()
    sha = hashlib.sha256(page).hexdigest(); cdir = T / "state/canvas/4"; cdir.mkdir(parents=True); (cdir / f"{sha}.html").write_bytes(page)
    (cdir / "canvas.json").write_text(json.dumps({"schema": 1, "number": 4, "title": "a mockup", "item": "a9", "current": {"sha256": sha, "bytes": len(page), "modified": now - 60, "session": "x"}, "versions": []}))
    git("add", "-A"); git("commit", "-q", "-m", "a9 and its canvas"); board_home._board_home_drop()
    for name, size in (("desktop", {"width": 1280, "height": 800}), ("phone", {"width": 390, "height": 844})):
        ctx = br.new_context(ignore_https_errors=True, viewport=size); ctx.add_cookies([cookie()]); ctx.set_default_timeout(10000)
        pg = ctx.new_page(); pg.on("pageerror", lambda e: errors.append(str(e)))
        home(pg); open_(pg, 9)
        try:
            pg.frame_locator("#brief iframe").locator("#cv").filter(has_text="ranword").wait_for()
            ran_in_frame = True
        except Exception:  # noqa: BLE001  (the check below says it)
            ran_in_frame = False
        check(f"{name}: the canvas is drawn in the panel and the page's own script runs in it", ran_in_frame and pg.eval_on_selector_all("#brief iframe", "l => l.length") == 1)
        panel = pg.eval_on_selector("#brief", "e => { const r = e.getBoundingClientRect(); return {x: r.x, r: r.right} }")
        fr = pg.eval_on_selector("#brief iframe", "e => { const r = e.getBoundingClientRect(); return {x: r.x, r: r.right, h: r.height, sandbox: e.getAttribute('sandbox')} }")
        check(f"{name}: the frame is sandboxed with scripts only, inside the panel's width", fr["sandbox"] == "allow-scripts" and fr["x"] >= panel["x"] and fr["r"] <= panel["r"] + 1 and fr["h"] >= 100, (panel, fr))
        text = pg.inner_text("#brief")
        check(f"{name}: the panel's own text has the question, the recommendation, the choices and the item's link, and none of the canvas's words",
              all(w in text for w in ("whether to ship the next version", "Recommend", "sample question a9", "Ship it now as it is")) and "canvasword" not in text and "ranword" not in text, text)
        order = pg.evaluate("() => { const q = document.querySelector('#brief .bq'), f = document.querySelector('#brief iframe'), c = document.querySelector('#brief .acard'); "
                            "return [q.compareDocumentPosition(f) & 4, f.compareDocumentPosition(c) & 4] }")
        check(f"{name}: the canvas stands after the question and before the choices", order == [4, 4], order)
        check(f"{name}: a link under it opens the canvas page, and nothing scrolls sideways", pg.eval_on_selector_all("#brief a[href='/canvas/4']", "l => l.length") == 1
              and pg.evaluate("() => document.documentElement.scrollWidth <= document.documentElement.clientWidth"))
        shot(pg, f"{name}-panel-canvas")
        ctx.close()
        # the canvas follows the board's theme: the switch's choice (stored per browser) wins over the device's, and with none the device's is kept
        for chosen, device, want in (("dark", "light", "dark"), ("light", "dark", "light"), ("", "dark", "dark"), ("", "light", "light")):
            ctx = br.new_context(ignore_https_errors=True, viewport=size, color_scheme=device); ctx.add_cookies([cookie()]); ctx.set_default_timeout(10000)
            if chosen:
                ctx.add_init_script(f"try{{localStorage.setItem('stackshot-theme','{chosen}')}}catch(e){{}}")
            pg = ctx.new_page(); pg.on("pageerror", lambda e: errors.append(str(e)))
            home(pg); open_(pg, 9)
            try:
                if chosen:
                    pg.wait_for_function(f"() => (document.querySelector('#brief iframe').getAttribute('src') || '').includes('theme={chosen}')")
                fr = pg.frame_locator("#brief iframe").locator("#cv"); fr.filter(has_text="ranword").wait_for()
                got = fr.evaluate("e => [getComputedStyle(document.documentElement).colorScheme, getComputedStyle(e).color, matchMedia('(prefers-color-scheme: dark)').matches]")
            except Exception as e:  # noqa: BLE001  (the check below says it)
                got = str(e)
            ink = got[1] if isinstance(got, list) else ""
            light_ink = ink in ("rgb(255, 255, 255)",)
            check(f"{name}: the canvas is drawn {want} when the board's choice is {chosen or 'the device'} and the device is {device}", isinstance(got, list) and got[0] == (want if chosen else "light dark") and light_ink == (want == "dark"), got)
            shot(pg, f"{name}-panel-canvas-{chosen or 'device'}-{device}")
            ctx.close()


CONTRAST_JS = """() => {
  const rgba = s => { const m = s.match(/[\\d.]+/g).map(Number); return [m[0], m[1], m[2], m.length > 3 ? m[3] : 1] };
  const over = (f, b) => [0, 1, 2].map(i => f[i] * f[3] + b[i] * (1 - f[3]));
  const lin = v => { v /= 255; return v <= 0.03928 ? v / 12.92 : Math.pow((v + 0.055) / 1.055, 2.4) };
  const lum = c => 0.2126 * lin(c[0]) + 0.7152 * lin(c[1]) + 0.0722 * lin(c[2]);
  const probe = document.createElement('div'); probe.style.background = 'Canvas'; document.documentElement.appendChild(probe);
  const base = rgba(getComputedStyle(probe).backgroundColor).slice(0, 3); probe.remove();      // the surface behind the page: Canvas in the scheme the page ended up with
  const back = el => { const chain = []; for (let e = el; e; e = e.parentElement) chain.unshift(rgba(getComputedStyle(e).backgroundColor)); return chain.reduce((acc, c) => over(c, acc), base) };
  let worst = null, n = 0;
  const w = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  for (let t = w.nextNode(); t; t = w.nextNode()) {
    if (!t.textContent.trim()) continue;
    const el = t.parentElement, cs = getComputedStyle(el);
    if (!el.getClientRects().length || cs.visibility === 'hidden' || ['SCRIPT', 'STYLE', 'NOSCRIPT', 'TITLE'].includes(el.tagName)) continue;
    const bg = back(el), fg = over(rgba(cs.color), bg), l1 = lum(fg), l2 = lum(bg);
    const r = (Math.max(l1, l2) + 0.05) / (Math.min(l1, l2) + 0.05); n++;
    if (!worst || r < worst.ratio) worst = {ratio: Math.round(r * 100) / 100, text: t.textContent.trim().slice(0, 30), color: cs.color, bg: 'rgb(' + bg.map(Math.round).join(',') + ')'};
  }
  return {n, worst};
}"""
DARK_TEXT = ('<!doctype html><meta name="viewport" content="width=device-width,initial-scale=1"><title>a</title><style>body{font:16px system-ui;color:#1a1a1a;margin:12px}code{background:#eee;padding:2px 4px}'
             '.ok{background:#e8f5e9;padding:8px}</style><body><h1>Dark text, no dark rules</h1><p>Plain words in the body color, with <code>inline code</code> and <a href="__BOARD__/items/__ITEM__">a link</a>.</p>'
             '<div class="ok">A light-green box with its words.</div><ul><li>a list entry</li></ul></body>')
OWN_RULES = ('<!doctype html><meta name="viewport" content="width=device-width,initial-scale=1"><title>b</title><style>body{background:#fff;color:#111;font:16px system-ui;margin:12px}.box{background:#eef;padding:8px}'
             '@media (prefers-color-scheme: dark){body{background:#111;color:#eee}.box{background:#223}}</style><body><h1>Its own dark rules</h1><p>Words that follow the board.</p>'
             '<div class="box">A box with a dark variant.</div><a href="__BOARD__/items/__ITEM__">a link</a></body>')
NO_COLORS = ('<!doctype html><meta name="viewport" content="width=device-width,initial-scale=1"><title>c</title><body><h1>No colors at all</h1><p>Words in the browser default.</p>'
             '<ul><li>a list entry</li></ul><a href="__BOARD__/items/__ITEM__">a link</a></body>')


def canvascontrast(br, errors):
    """a canvas that sets text colors of its own and no dark ones (like canvas 199), one with its own prefers-color-scheme rules and one with no colors: every text node reads at 4.5:1 or more,
    on the canvas's own page and in the item panel's frame, at 390 px and on a wide screen, in light and dark"""
    pages = (("dark text only", DARK_TEXT), ("own dark rules", OWN_RULES), ("no colors", NO_COLORS))
    numbers = {}
    for k, (label, html) in enumerate(pages):
        n, i = 5 + k, 31 + k; item(i); numbers[label] = (n, i)
        page = html.replace("__BOARD__", BOARD).replace("__ITEM__", f"a{i}").encode()
        sha = hashlib.sha256(page).hexdigest(); cdir = T / f"state/canvas/{n}"; cdir.mkdir(parents=True); (cdir / f"{sha}.html").write_bytes(page)
        (cdir / "canvas.json").write_text(json.dumps({"schema": 1, "number": n, "title": label, "item": f"a{i}", "current": {"sha256": sha, "bytes": len(page), "modified": now - 60, "session": "x"}, "versions": []}))
    git("add", "-A"); git("commit", "-q", "-m", "three canvases for the contrast check"); board_home._board_home_drop()

    def frame_of(pg, theme):
        """the canvas's frame once it has loaded with the theme the panel asked for (the panel re-points it when it learns the board's theme)"""
        end = time.time() + 15
        while time.time() < end:
            for f in pg.frames:
                if "/raw" in f.url and (not theme or f"theme={theme}" in f.url):
                    f.wait_for_load_state("load"); return f
            pg.wait_for_timeout(100)
        raise AssertionError(f"no frame with theme {theme!r}: {[f.url for f in pg.frames]}")

    for name, size in (("phone", {"width": 390, "height": 844}), ("desktop", {"width": 1280, "height": 800})):
        for scheme in ("light", "dark"):
            for label, (n, i) in numbers.items():
                for where in ("page", "panel"):
                    # the page: the frame follows the device; the panel: the board's own choice (the opposite of the device, the harder case) is passed to the frame
                    chosen = ("dark" if scheme == "light" else "light") if where == "panel" else ""
                    ctx = br.new_context(ignore_https_errors=True, viewport=size, color_scheme=scheme); ctx.add_cookies([cookie()]); ctx.set_default_timeout(10000)
                    if chosen: ctx.add_init_script(f"try{{localStorage.setItem('stackshot-theme','{chosen}')}}catch(e){{}}")
                    pg = ctx.new_page(); pg.on("pageerror", lambda e: errors.append(str(e)))
                    try:
                        if where == "page": pg.goto(f"{BOARD}/canvas/{n}")
                        else: pg.goto(f"{BOARD}/?item=a{i}"); loaded(pg, i)
                        fr = frame_of(pg, chosen)
                        fr.wait_for_selector("h1"); got = fr.evaluate(CONTRAST_JS)
                    except Exception as e:  # noqa: BLE001  (the check below says it)
                        got = str(e)
                    ok = isinstance(got, dict) and got["n"] >= 3 and got["worst"]["ratio"] >= 4.5
                    check(f"{name}, {scheme} device, canvas with {label}, in the {where}{' (board theme ' + chosen + ')' if chosen else ''}: every text node has a contrast of at least 4.5:1", ok, got)
                    shot(pg, f"{name}-contrast-{label.replace(' ', '-')}-{scheme}-{where}")
                    ctx.close()


def canvasfit(br, errors):
    """a long canvas in the panel has no scroll box of its own: its frame is as tall as the page, the panel is the one thing that scrolls (the answer box's own textarea, a form control a few pixels taller inside than its 38 px box, is not a scroll box of the layout), the canvas's own link works and the panel's other parts stay in reach"""
    item(43)
    page = (f'<!doctype html><title>t</title><h1 id="cv">longword</h1><p><a id="go" href="#end">to the end</a></p><div style="height:3000px;background:linear-gradient(#ddd,#999)">tall</div><p id="end">the end</p>').encode()
    sha = hashlib.sha256(page).hexdigest(); cdir = T / "state/canvas/8"; cdir.mkdir(parents=True); (cdir / f"{sha}.html").write_bytes(page)
    (cdir / "canvas.json").write_text(json.dumps({"schema": 1, "number": 8, "title": "a long one", "item": "a43", "current": {"sha256": sha, "bytes": len(page), "modified": now - 60, "session": "x"}, "versions": []}))
    git("add", "-A"); git("commit", "-q", "-m", "a43 and its long canvas"); board_home._board_home_drop()
    scrolls = ("() => { const out = []; for (const e of document.querySelectorAll('#brief, #brief *')) { const s = getComputedStyle(e); "
               "if (e.tagName !== 'TEXTAREA' && /(auto|scroll)/.test(s.overflowY) && e.scrollHeight > e.clientHeight + 1 && e.getClientRects().length) out.push(e.tagName.toLowerCase() + (e.className ? '.' + String(e.className).split(' ')[0] : '')) } return out }")
    for name, size in (("desktop", {"width": 1280, "height": 800}), ("phone", {"width": 390, "height": 844})):
        ctx = br.new_context(ignore_https_errors=True, viewport=size); ctx.add_cookies([cookie()]); ctx.set_default_timeout(10000)
        pg = ctx.new_page(); pg.on("pageerror", lambda e: errors.append(str(e)))
        home(pg); open_(pg, 43)
        try:
            pg.wait_for_function("() => document.querySelector('#brief iframe').getBoundingClientRect().height > 2900"); sized = True
        except Exception:  # noqa: BLE001  (the check below says it)
            sized = False
        fr = pg.eval_on_selector("#brief iframe", "e => { const r = e.getBoundingClientRect(); return {h: r.height, w: r.width} }")
        inner = pg.frame_locator("#brief iframe").locator("html").evaluate("e => ({sh: e.scrollHeight, ch: e.clientHeight})") if sized else None
        check(f"{name}: the frame of a long canvas is as tall as the page, so it has no scroll box of its own", sized and inner["sh"] <= inner["ch"] + 1 and fr["h"] >= 3000, (fr, inner))
        got = pg.evaluate(scrolls)
        check(f"{name}: exactly one thing scrolls, the panel's body", got == ["div.bbody"], got)
        pg.eval_on_selector("#brief .bbody", "e => { e.scrollTop = e.scrollHeight }")
        pg.wait_for_timeout(200)
        after = pg.evaluate("() => { const b = document.querySelector('#brief .bbody'), c = document.querySelector('#brief .acard'), r = c && c.getBoundingClientRect(); return {top: b.scrollTop, card: !!r && r.height > 0 && r.bottom <= innerHeight + 1, send: !!document.querySelector('#brief button[type=submit], #brief .abtns-send button')} }")
        check(f"{name}: scrolling the panel reaches the choices and Send after the canvas, and the canvas's own scroll stays still",
              after["top"] > 1000 and after["card"] and after["send"] and pg.frame_locator("#brief iframe").locator("html").evaluate("e => e.scrollTop") == 0, after)
        pg.eval_on_selector("#brief .bbody", "e => { e.scrollTop = 0 }")
        pg.frame_locator("#brief iframe").locator("#go").click()
        check(f"{name}: a link in the canvas works and the panel stays open on the item", pg.frame_locator("#brief iframe").locator("html").evaluate("() => location.hash") == "#end"
              and pg.eval_on_selector_all("#brief a[href='/canvas/8']", "l => l.length") == 1 and pg.is_visible("#brief"), None)
        shot(pg, f"{name}-panel-canvas-long")
        ctx.close()


def _panels(br, errors, n, body):
    """`body(pg, name)` with the panel of item a<n> opened at 1280 and at 390 px"""
    for name, size in (("desktop", {"width": 1280, "height": 800}), ("phone", {"width": 390, "height": 844})):
        ctx = br.new_context(ignore_https_errors=True, viewport=size); ctx.add_cookies([cookie()]); ctx.set_default_timeout(10000)
        pg = ctx.new_page(); pg.on("pageerror", lambda e: errors.append(str(e)))
        home(pg); open_(pg, n); body(pg, name)
        ctx.close()


def questionone(br, errors):
    """the card and the panel of one item say one question, the ask's Decide text, never the brief's own Question line"""
    item(70, ask="Decide: whether to ship oneqtext · Recommend: yes · Stakes: a week · By: no date", brief="Question: otherqtext from the brief\nRecommendation: yes")
    git("add", "-A"); git("commit", "-q", "-m", "a70"); board_home._board_home_drop()

    def body(pg, name):
        text = pg.inner_text("#brief")
        check(f"{name}: the panel says the ask's question and not the brief's own Question line", "oneqtext" in text and "otherqtext" not in text, text)
        check(f"{name}: the card says the same question", "oneqtext" in pg.inner_text(row(70)) and "otherqtext" not in pg.inner_text(row(70)), pg.inner_text(row(70)))
    _panels(br, errors, 70, body)


def briefmarkup(br, errors):
    """bold and a link in the brief's text are drawn as the card draws them"""
    item(72, brief="Question: q72\nRecommendation: yes, **boldreco** with [reflink](https://example.org/ref)")
    git("add", "-A"); git("commit", "-q", "-m", "a72"); board_home._board_home_drop()
    _panels(br, errors, 72, lambda pg, name: check(f"{name}: bold and a link in the brief's recommendation are drawn as the card draws them",
            pg.eval_on_selector_all("#brief .breco strong", "l => l.length") == 1 and pg.eval_on_selector_all("#brief .breco a[href='https://example.org/ref']", "l => l.length") == 1))


def canvaslinked(br, errors):
    """an item whose own text links a canvas that names another item: the panel shows that canvas inline, with a link that opens it in full"""
    item(73, ask=f"Decide: whether to ship linkedq [the mockup]({BOARD}/canvas/21) · Recommend: yes · Stakes: a week · By: no date")
    page = '<!doctype html><title>t</title><h1 id="cv">linkedcanvasword</h1><p>a mockup page</p>'.encode()
    sha = hashlib.sha256(page).hexdigest(); cdir = T / "state/canvas/21"; cdir.mkdir(parents=True); (cdir / f"{sha}.html").write_bytes(page)
    (cdir / "canvas.json").write_text(json.dumps({"schema": 1, "number": 21, "title": "another item's mockup", "item": "a71", "current": {"sha256": sha, "bytes": len(page), "modified": now - 60, "session": "x"}, "versions": []}))
    git("add", "-A"); git("commit", "-q", "-m", "a73 links a canvas of a71"); board_home._board_home_drop()

    def body(pg, name):
        try:
            pg.frame_locator("#brief iframe").locator("#cv").filter(has_text="linkedcanvasword").wait_for()
            shown = True
        except Exception:  # noqa: BLE001  (the check below says it)
            shown = False
        check(f"{name}: the canvas the item's text links is drawn inline in its panel, with a link that opens it in full", shown and pg.eval_on_selector_all("#brief a.bcanvas-open[href='/canvas/21']", "l => l.length") == 1)
    _panels(br, errors, 73, body)


def canvasitempage(br, errors):
    """the item's own page (/items/a45, a long canvas with no colors of its own): the canvas follows the board's theme the way the panel's does (the switch's choice wins over the device's), its backdrop is not
    pinned white, and its frame is as tall as the canvas page with no scroll box of its own, so the page is the one thing that scrolls"""
    # a canvas of its own with no colors set (a page that sets its own light colors and has no dark ones is rightly drawn light in either theme, as canvasfit's gradient page is), 3000 px tall
    item(45)
    page = b'<!doctype html><title>t</title><h1 id="cv">plainword</h1><div style="height:3000px">tall</div><p>the end</p>'
    sha = hashlib.sha256(page).hexdigest(); cdir = T / "state/canvas/20"; cdir.mkdir(parents=True); (cdir / f"{sha}.html").write_bytes(page)
    (cdir / "canvas.json").write_text(json.dumps({"schema": 1, "number": 20, "title": "a plain one", "item": "a45", "current": {"sha256": sha, "bytes": len(page), "modified": now - 60, "session": "x"}, "versions": []}))
    git("add", "-A"); git("commit", "-q", "-m", "a45 and its plain canvas"); board_home._board_home_drop()
    for name, size in (("desktop", {"width": 1280, "height": 800}), ("phone", {"width": 390, "height": 844})):
        for chosen, device in (("dark", "light"), ("light", "dark"), ("dark", "dark"), ("light", "light")):
            ctx = br.new_context(ignore_https_errors=True, viewport=size, color_scheme=device); ctx.add_cookies([cookie()]); ctx.set_default_timeout(10000)
            ctx.add_init_script(f"try{{localStorage.setItem('stackshot-theme','{chosen}')}}catch(e){{}}")
            pg = ctx.new_page(); pg.on("pageerror", lambda e: errors.append(str(e)))
            pg.goto(f"{BOARD}/items/a45")
            try:
                pg.wait_for_function(f"() => (document.querySelector('.bcanvas iframe').getAttribute('src') || '').includes('theme={chosen}')")
                pg.wait_for_function("() => document.querySelector('.bcanvas iframe').getBoundingClientRect().height > 2900")
                inner = pg.frame_locator(".bcanvas iframe").locator("html").evaluate("e => ({scheme: getComputedStyle(e).colorScheme, sh: e.scrollHeight, ch: e.clientHeight})")
                box = pg.eval_on_selector(".bcanvas iframe", "e => ({h: e.getBoundingClientRect().height, bg: getComputedStyle(e).backgroundColor, cs: getComputedStyle(e).colorScheme})")
            except Exception as e:  # noqa: BLE001  (the check below says it)
                inner = box = str(e)
            ok = isinstance(inner, dict) and inner["scheme"] == chosen and box["bg"] in ("rgba(0, 0, 0, 0)", "transparent") and box["cs"] == chosen
            check(f"{name}: the item page's canvas is drawn {chosen} when the board's choice is {chosen} and the device is {device}, on no white backdrop", ok, (inner, box))
            check(f"{name}: the item page's canvas frame is as tall as its page, with no scroll box of its own ({chosen}, device {device})",
                  isinstance(inner, dict) and inner["sh"] <= inner["ch"] + 1 and box["h"] >= 3000, (inner, box))
            if (chosen, device) == ("dark", "light"): shot(pg, f"{name}-item-page-canvas-dark")
            ctx.close()


def canvastime(br, errors):
    """how long the panel takes to show an item's canvas at 390 px on a phone profile (touch, 2x, slow 4G: 150 ms, 1.6 Mbit/s down, 0.75 up), from the click on the row's title: the frame in the panel,
    the script of the canvas run, the last answer of the canvas's address, and how many times that address was asked. It prints the numbers (the logs of a run on main and of one on a branch are
    compared); it asserts only that the page ran."""
    import statistics
    for chosen in ("dark", ""):
        runs = []
        for _ in range(5):
            ctx = br.new_context(ignore_https_errors=True, viewport={"width": 390, "height": 844}, device_scale_factor=2, is_mobile=True, has_touch=True, color_scheme="light")
            ctx.add_cookies([cookie()]); ctx.set_default_timeout(15000)
            if chosen: ctx.add_init_script(f"try{{localStorage.setItem('stackshot-theme','{chosen}')}}catch(e){{}}")
            pg = ctx.new_page(); pg.on("pageerror", lambda e: errors.append(str(e)))
            home(pg)
            cdp = ctx.new_cdp_session(pg); cdp.send("Network.enable")
            cdp.send("Network.emulateNetworkConditions", {"offline": False, "latency": 150, "downloadThroughput": 200000, "uploadThroughput": 93750})
            asked, done = [], []
            pg.on("request", lambda r: asked.append(time.perf_counter()) if "/canvas/4/raw" in r.url else None)
            pg.on("requestfinished", lambda r: done.append(time.perf_counter()) if "/canvas/4/raw" in r.url else None)
            t0 = time.perf_counter()
            pg.click(f"{row(9)} a.ir-link"); pg.wait_for_selector("#brief iframe", state="attached"); t1 = time.perf_counter()
            try:
                pg.frame_locator("#brief iframe").locator("#cv").filter(has_text="ranword").wait_for(); ran = True
            except Exception:  # noqa: BLE001  (the check below says it)
                ran = False
            t2 = time.perf_counter()
            while time.perf_counter() - t2 < 10:      # the numbers are complete once every ask of the canvas's address has ended and none has followed for 700 ms
                if asked and len(done) >= len(asked) and time.perf_counter() - max(asked[-1], done[-1]) >= 0.7: break
                pg.wait_for_timeout(100)
            runs.append((ran, (t1 - t0) * 1000, (t2 - t0) * 1000, ((done[-1] - t0) * 1000) if done else -1, len(asked)))
            ctx.close()
        ms = lambda i: [round(r[i]) for r in runs]
        print(f"timing 390px phone, slow 4G, theme {chosen or 'the device'}: frame in the panel {statistics.median(ms(1))} ms, canvas script ran {statistics.median(ms(2))} ms "
              f"(runs {ms(2)}), last answer of the canvas address {statistics.median(ms(3))} ms, times the canvas address was asked {sorted(r[4] for r in runs)}", flush=True)
        check(f"timing: the canvas ran in the panel on every run, theme {chosen or 'the device'}", all(r[0] for r in runs), runs)


def timeline(br, errors):
    """The panel in time order, for a completed item, a to-do and a decision, on both phone widths and both schemes: nothing scrolls sideways, each fold opens by a tap on a target large enough, and Send stays on the screen."""
    steps = [{"text": f"home-here: step {n} of the work is done and written down", "status": "done", "by": "home-here", "at": now - 90000 * (6 - n)} for n in range(1, 7)]
    goal = "- Goal: the sample app starts on a phone without a second sign-in\n" + DESC
    brief_ = "Question: Press the sign-in button once?\nRecommendation: yes, it takes a minute\nAfter: the agent checks the next start\nRisk: the old sign-in stops\nNow: it asks twice"
    item(901, ask=None, opts=None, description=goal, subject="a completed sample", steps=steps, next="", outcome="done", reason="The app starts with one sign-in now",
         outcome_text="- two starts in a row asked once\n- the old session was kept", brief=brief_)
    d = rd(901); d["status"] = "completed"; (T / "store/a/901.json").write_text(json.dumps(d))
    item(902, ask=None, opts=None, description=goal, subject="a sample to-do", steps=steps[:4], state="your-step", step="press the sign-in button once", needs=["home-here"], brief=brief_)
    item(903, description=goal, subject="a sample decision", steps=steps[:2], brief=brief_)
    git("add", "-A"); git("commit", "-q", "-m", "timeline fixtures"); board_home._board_home_drop()
    for scheme, w, h in (("light", 390, 844), ("dark", 390, 844), ("light", 360, 740), ("dark", 360, 740)):
        ctx = br.new_context(ignore_https_errors=True, viewport={"width": w, "height": h}, is_mobile=True, has_touch=True, color_scheme=scheme)
        ctx.add_cookies([cookie()]); ctx.set_default_timeout(10000)
        pg = ctx.new_page(); pg.on("pageerror", lambda e: errors.append(str(e)))
        for n, name in ((901, "completed"), (902, "todo"), (903, "decision")):
            tag = f"{name} {scheme} {w}"
            pg.goto(BOARD + f"/?item=a{n}"); loaded(pg, n); shot(pg, f"timeline-{name}-{scheme}-{w}")
            fit = pg.evaluate("() => { const b = document.querySelector('#brief .bbody'); return [document.documentElement.scrollWidth, b.scrollWidth, b.clientWidth] }")
            check(f"{tag}: nothing scrolls sideways", fit[0] <= w and fit[1] <= fit[2], fit)
            if name != "completed":
                send = pg.eval_on_selector("#brief button[name=act]", "e => e.getBoundingClientRect().bottom")
                check(f"{tag}: Send is on the screen", send <= h, send)
            folds = pg.query_selector_all("#brief .bbody details > summary")
            heights = [s.bounding_box()["height"] for s in folds]
            check(f"{tag}: each fold has a target large enough to tap", bool(folds) and min(heights) >= 43.9, heights)
            for s in folds: s.tap()
            shut = pg.eval_on_selector_all("#brief .bbody details:not([open])", "l => l.length")
            fit = pg.evaluate("() => { const b = document.querySelector('#brief .bbody'); return [b.scrollWidth, b.clientWidth] }")
            check(f"{tag}: a tap opens each fold, and still nothing scrolls sideways", shut == 0 and fit[0] <= fit[1], (shut, fit))
            shot(pg, f"timeline-{name}-open-{scheme}-{w}")
        ctx.close()
    for n in (901, 902, 903): (T / f"store/a/{n}.json").unlink()      # the later scenarios count the lists without them
    git("add", "-A"); git("commit", "-q", "-m", "timeline fixtures gone"); board_home._board_home_drop()


# where the switch to an item's original sits: in the card's head, left of its "?", on no word of the title
SPOT = """(root) => { const h = document.querySelector(root + ' .bhead'), b = h && h.querySelector('[data-orig]'), q = h && h.querySelector('.xp-b'); if (!b || !q) return {head: false};
  const hr = h.getBoundingClientRect(), br = b.getBoundingClientRect(), qr = q.getBoundingClientRect(), words = document.createTreeWalker(h.querySelector('.ir-title'), NodeFilter.SHOW_TEXT); let n, over = false;
  while ((n = words.nextNode())) { const r = document.createRange(); r.selectNodeContents(n);
    for (const t of r.getClientRects()) if (t.left < br.right && t.right > br.left && t.top < br.bottom - 1 && t.bottom > br.top + 1) over = true; }
  return {head: true, top: br.top - hr.top, gap: qr.left - br.right, edge: hr.right - qr.right, over: over, w: br.width, h: br.height,
          name: b.getAttribute('aria-label'), tip: b.getAttribute('title'), pressed: b.getAttribute('aria-pressed')}; }"""


def spot(pg, tag, root, phone_, name, tip, pressed):
    a = pg.evaluate(SPOT, root)
    check(f"{tag}: the switch is an icon at the head's top right beside the \"?\", on no word of the title",
          a["head"] and 0 <= a["top"] <= 12 and 0 <= a["gap"] <= 8 and 0 <= a["edge"] <= 12 and not a["over"] and (not phone_ or min(a["w"], a["h"]) >= 44), a)
    check(f"{tag}: its name stays, its tooltip says what a press does, its pressed state says whether it is on", a["head"] and (a["name"], a["tip"], a["pressed"]) == (name, tip, pressed), a)


def korean(br, errors):
    """Item text in Korean (ui/item_words.py), with a fake translator that puts two Hangul syllables before every line: the panel and the item page at PC and phone width, in Korean and in English; the button
    switches the whole item to the original and back; an answer picked on its Korean card records the stored option."""
    KO = chr(0xD55C) + chr(0xAE00)      # in neither button label below: the button stays on the original, inside the panel's body
    labels ={"item.show_original": chr(0xC6D0) + chr(0xBB38) + " " + chr(0xBCF4) + chr(0xAE30), "item.show_translation": chr(0xBC88) + chr(0xC5ED) + " " + chr(0xBCF4) + chr(0xAE30)}
    subject = "release the sample application next week"
    n = fresh(subject=subject, description="- Goal: every user runs the newest sample application\n- The release notes are already written and checked",
              timeline=[{"at": now - 7200, "by": "home-here", "text": "The build passed on both test machines this morning"}])
    (T / "locale").mkdir(exist_ok=True)
    (T / "locale/ko.json").write_text(json.dumps(labels), encoding="utf-8")
    ui_before = dict(_cfg.CFG.get("ui") or {})
    _cfg.CFG.setdefault("ui", {})["locale_dir"] = str(T / "locale")
    line = re.compile(r"^(\d+)\| (.*)$")
    model = lambda system, user, max_tokens: translate.Reply("\n".join(f"{m.group(1)}| {KO} {m.group(2)}" for m in map(line.match, user.splitlines()) if m), 1, 1, "end_turn")
    translate.Translator(model, kind="daily", cap=lambda: Decimal(100), model_id=translate.DEFAULT_MODEL).item(f"a{n}", rd(n))
    title = lambda pg, sel: pg.inner_text(sel)
    try:
        for lang in ("ko", "en"):
            uiprefs.set_lang(EMAIL, lang); board_home._board_home_drop()
            for name, w, h, phone_ in (("desktop", 1280, 800, False), ("phone", 390, 844, True)):
                ctx = br.new_context(ignore_https_errors=True, viewport={"width": w, "height": h}, is_mobile=phone_, has_touch=phone_)
                ctx.add_cookies([cookie()]); ctx.set_default_timeout(10000)
                pg = ctx.new_page(); pg.on("pageerror", lambda e: errors.append(str(e)))
                tag = f"item text {lang} {name}"
                head = "#brief article.bitem .ir-title"
                pg.goto(BOARD + f"/?item=a{n}"); loaded(pg, n); shot(pg, f"item-text-{lang}-panel-{name}")
                buttons = lambda root: pg.eval_on_selector_all(f"{root} [data-orig]", "l => l.length")
                if lang == "en":
                    check(f"{tag}: the panel is as written, with no button", KO not in pg.inner_text("#brief") and buttons("#brief") == 0, title(pg, head))
                else:
                    check(f"{tag}: the panel is in Korean, with one button", KO in title(pg, head) and buttons("#brief") == 1, title(pg, head))
                    spot(pg, f"{tag} panel", "#brief", phone_, labels["item.show_original"], labels["item.show_original"], "false")
                    with pg.expect_navigation(): pg.click("#brief [data-orig]")
                    loaded(pg, n); shot(pg, f"item-text-{lang}-panel-original-{name}")
                    spot(pg, f"{tag} panel, original", "#brief", phone_, labels["item.show_original"], labels["item.show_translation"], "true")
                    check(f"{tag}: the button shows the whole item as written, the panel still open", KO not in pg.inner_text("#brief .bbody") and subject in title(pg, head) and KO not in title(pg, head), pg.inner_text("#brief"))
                    with pg.expect_navigation(): pg.click("#brief [data-orig]")
                    loaded(pg, n)
                    check(f"{tag}: and the translation again", KO in title(pg, head), title(pg, head))
                fit = pg.evaluate("() => { const b = document.querySelector('#brief .bbody'); return [b.scrollWidth, b.clientWidth] }")
                check(f"{tag}: nothing scrolls sideways in the panel", fit[0] <= fit[1], fit)
                if lang == "ko":
                    pg.goto(BOARD + f"/items/a{n}/brief"); pg.wait_for_selector("#brief-page .bhead"); shot(pg, f"item-text-{lang}-brief-page-{name}")
                    spot(pg, f"{tag} brief page", "#brief-page", phone_, labels["item.show_original"], labels["item.show_original"], "false")
                pg.goto(BOARD + f"/items/a{n}"); pg.wait_for_selector("main.itempage h1"); shot(pg, f"item-text-{lang}-page-{name}")
                check(f"{tag}: the item page's title", (KO in title(pg, "main.itempage h1")) == (lang == "ko"), title(pg, "main.itempage h1"))
                if lang == "ko":
                    with pg.expect_navigation(): pg.click("main.itempage [data-orig]")
                    shot(pg, f"item-text-{lang}-page-original-{name}")
                    check(f"{tag}: the item page as written after the button", KO not in pg.inner_text("main.itempage .imain") and KO not in title(pg, "main.itempage h1"), title(pg, "main.itempage h1"))
                    with pg.expect_navigation(): pg.click("main.itempage [data-orig]")
                ctx.close()
        uiprefs.set_lang(EMAIL, "ko"); board_home._board_home_drop()
        ctx = br.new_context(ignore_https_errors=True, viewport={"width": 1280, "height": 800}); ctx.add_cookies([cookie()]); ctx.set_default_timeout(10000)
        pg = ctx.new_page(); pg.on("pageerror", lambda e: errors.append(str(e)))
        pg.goto(BOARD + f"/?item=a{n}"); loaded(pg, n)
        card = "#brief label.acard:has(input[value$='Ship'])"
        check("item text: an answer card reads in Korean", KO in pg.inner_text(card), pg.inner_text(card))
        pg.click(card); pg.click("#brief button[name=act]"); pg.wait_for_selector("#brief .bsent")
        got = [a.get("choice") for a in answers(n)]
        check("item text: the answer records the stored option", got == ["Ship"], got)
        shot(pg, "item-text-ko-sent")
        ctx.close()
    finally:
        uiprefs.set_lang(EMAIL, "en"); _cfg.CFG["ui"] = ui_before
        (T / f"store/a/{n}.json").unlink(); git("add", "-A"); git("commit", "-q", "-m", "item text fixture gone"); board_home._board_home_drop()      # the later scenarios count the lists without it


# The floating buttons with the panel open: the page's reload and Back to top beside it, the panel's own Back to top inside it
SEEN = """(s) => { const e = document.querySelector(s), r = e.getBoundingClientRect(), t = document.elementFromPoint(r.x + r.width / 2, r.y + r.height / 2);
    return {r: r.right, b: r.bottom, hit: getComputedStyle(e).visibility === 'visible' && !!t && e.contains(t)} }"""
COVERS = """() => { const a = document.querySelector('#brief-totop').getBoundingClientRect();
    const page = innerWidth >= 800 ? ', #reload, #totop' : '';      // below that the panel is a sheet over the page's pair
    return [...document.querySelectorAll('#brief .bfoot, #brief form.ianswer:not([data-cards]), #brief [data-bact=close]' + page)].filter(e => { const r = e.getBoundingClientRect();
        return r.width && getComputedStyle(e).visibility === 'visible' && r.left < a.right && a.left < r.right && r.top < a.bottom && a.top < r.bottom }).map(e => e.id || e.className || e.getAttribute('data-bact')) }"""
SCROLLS = "() => [window.scrollY, document.querySelector('#brief .bbody').scrollTop]"


def tall_panel(pg, y):
    """make the open item taller than the panel, and scroll it to `y`"""
    pg.evaluate("""(y) => { const b = document.querySelector('#brief .bbody');
        if (!b.querySelector('.t-tall')) { const d = document.createElement('div'); d.className = 't-tall'; d.style.height = '1500px'; b.prepend(d) }
        b.scrollTop = y }""", y); pg.wait_for_timeout(150)


def flat_panel(pg):
    """take the spacer tall_panel put in away and scroll the panel to its top: a screenshot of the item as a person sees it, not of 1500 px of padding over a body scrolled past its words"""
    pg.evaluate("""() => { const b = document.querySelector('#brief .bbody'); b.querySelectorAll('.t-tall').forEach(e => e.remove()); b.scrollTop = 0 }"""); pg.wait_for_timeout(150)


def panel_totop(pg, tag, press):
    for at, where in ((0, "at the item's top"), (700, "part way"), (99999, "at the item's end")):
        tall_panel(pg, at); got = (pg.evaluate(SEEN, "#brief-totop"), pg.evaluate(COVERS))
        check(f"{tag}: the panel's Back to top is on top {where}, over no answer bar, close or page button", got[0]["hit"] and got[1] == [], got)
    pg.fill("#brief textarea", "\n".join(["a line of the note"] * 8)); pg.wait_for_timeout(150); got = pg.evaluate(COVERS)
    check(f"{tag}: …nor over the answer bar once the note has grown", got == [], got); pg.fill("#brief textarea", "")
    tall_panel(pg, 700); y = pg.evaluate("() => window.scrollY"); press("#brief-totop"); pg.wait_for_timeout(150); got = pg.evaluate(SCROLLS)
    check(f"{tag}: it scrolls the panel to its top and leaves the page where it was", got[1] == 0 and abs(got[0] - y) < 2, (y, got))


def floating(br, errors):
    n = fresh()
    ctx = br.new_context(ignore_https_errors=True, viewport={"width": 1280, "height": 800}); ctx.add_cookies([cookie()]); ctx.set_default_timeout(10000)
    pg = ctx.new_page(); pg.on("pageerror", lambda e: errors.append(str(e)))
    home(pg, clean=True); pg.evaluate("() => window.scrollTo(0, 400)")
    pair = [pg.evaluate(SEEN, s) for s in ("#reload", "#totop")]
    check("panel closed: reload and Back to top sit at the window's bottom right", all(p["hit"] and 0 < 1280 - p["r"] < 40 for p in pair), pair)
    pg.click("#totop"); pg.wait_for_timeout(150)
    check("panel closed: Back to top scrolls the page", pg.evaluate("() => window.scrollY") == 0, pg.evaluate("() => window.scrollY"))
    open_(pg, n); tall_panel(pg, 700); pg.evaluate("() => window.scrollTo(0, 400)")
    left = pg.eval_on_selector("#brief", "e => e.getBoundingClientRect().left")
    pair = [pg.evaluate(SEEN, s) for s in ("#reload", "#totop")]
    check("panel open: reload and Back to top are on top, just left of the panel", all(p["hit"] and 0 < left - p["r"] < 40 and p["b"] <= 800 for p in pair), (left, pair))
    was = pg.evaluate(SCROLLS); pg.click("#totop"); pg.wait_for_timeout(150); got = pg.evaluate(SCROLLS)
    check("panel open: the page's Back to top scrolls the page and not the panel", was[0] > 0 and got == [0, was[1]], (was, got))
    pg.evaluate("() => window.scrollTo(0, 400)"); panel_totop(pg, "panel open", pg.click); shot(pg, "floating-desktop")
    pg.click("#totop"); pg.click("#brief [data-bact=close]"); closed(pg); pg.wait_for_function("() => location.search === ''")
    check("after the page's Back to top the panel still closes to the page's own address", state(pg)["url"] == "/", state(pg))
    ctx.close()
    ctx = br.new_context(ignore_https_errors=True, viewport={"width": 390, "height": 844}, is_mobile=True, has_touch=True); ctx.add_cookies([cookie()]); ctx.set_default_timeout(10000)
    pg = ctx.new_page(); pg.on("pageerror", lambda e: errors.append(str(e)))
    home(pg, clean=True); pg.tap(f"{row(n)} a.ir-link"); loaded(pg, n)
    pair = [pg.evaluate(SEEN, s) for s in ("#reload", "#totop")]
    check("390 px: the page's pair stays under the sheet", not any(p["hit"] for p in pair), pair)
    panel_totop(pg, "390 px", pg.tap); flat_panel(pg); shot(pg, "floating-phone")
    ctx.close()


def sentview(br, errors):
    """After a send, on a wide screen and at 390 px: the next-item button stands clear of the lines above it and of what follows, and the notice does not say again what the head says."""
    for n, w, h in ((911, 1280, 800), (912, 390, 844)):
        item(n); git("add", "-A"); git("commit", "-q", "-m", f"a{n}"); board_home._board_home_drop()
        ctx = br.new_context(ignore_https_errors=True, viewport={"width": w, "height": h}); ctx.add_cookies([cookie()]); ctx.set_default_timeout(10000)
        pg = ctx.new_page(); pg.on("pageerror", lambda e: errors.append(str(e)))
        pg.goto(BOARD + f"/?item=a{n}"); loaded(pg, n); pg.click("#brief .acard:has-text('Ship')"); pg.click("#brief button[name=act]"); pg.wait_for_selector("#brief .bsent .bnext")
        shot(pg, f"sent-{w}")
        gaps = pg.eval_on_selector("#brief .bsent .bnext", "b => { const s = b.parentElement, r = b.getBoundingClientRect(); return [r.top - b.previousElementSibling.getBoundingClientRect().bottom, s.nextElementSibling.getBoundingClientRect().top - r.bottom, r.left - s.getBoundingClientRect().left, s.getBoundingClientRect().right - r.right] }")
        check(f"sent {w}: the next-item button has room above and below, and lines up with the notice", gaps[0] >= 9.5 and gaps[1] >= 11.5 and abs(gaps[2]) < 1 and gaps[3] >= 0, gaps)
        told = pg.inner_text("#brief .bsent")
        check(f"sent {w}: the notice does not repeat the head's state", "Now:" not in told and "agents working" not in told.lower(), told)
        ctx.close()
        (T / f"store/a/{n}.json").unlink(); git("add", "-A"); git("commit", "-q", "-m", f"a{n} gone"); board_home._board_home_drop()


def commentimage(br, errors):
    """a comment with an uploaded image: the panel's timeline draws the image, an <img> of the item's own files route that the signed-in browser loads (no token in the page), at both phone widths without scrolling sideways"""
    import struct, zlib
    fid = "62f8ff605f124c03bf4267868f47d7e6"
    def chunk(k, d): return struct.pack(">I", len(d)) + k + d + struct.pack(">I", zlib.crc32(k + d))
    png = b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", 40, 30, 8, 2, 0, 0, 0)) + chunk(b"IDAT", zlib.compress(b"".join(b"\x00" + b"\x20\x80\xc0" * 40 for _ in range(30)))) + chunk(b"IEND", b"")
    fdir = _cfg.state("memo-files") / "a950" / fid; fdir.mkdir(parents=True); (fdir / "shot.png").write_bytes(png)
    item(950, ask=None, opts=None, subject="a comment with a screenshot", state="your-step", step="a step of his", needs=["home-here"],
         answers=[{"ts": now - 300, "kind": "comment", "text": "screenshotword", "via": "board", "files": [{"id": fid, "name": "shot.png", "size": len(png), "type": "image"}]}])
    git("add", "-A"); git("commit", "-q", "-m", "a950 and its comment with an image"); board_home._board_home_drop()
    for w, h in ((390, 844), (1100, 800)):
        ctx = br.new_context(ignore_https_errors=True, viewport={"width": w, "height": h}); ctx.add_cookies([cookie()]); ctx.set_default_timeout(10000)
        pg = ctx.new_page(); pg.on("pageerror", lambda e: errors.append(str(e)))
        pg.goto(BOARD + "/?item=a950"); loaded(pg, 950)
        img = "#brief .tl img"
        pg.wait_for_selector(img)
        try: pg.wait_for_function("() => { const i = document.querySelector('#brief .tl img'); return i && i.complete && i.naturalWidth > 0 }", timeout=8000)
        except Exception: pass  # noqa: BLE001  — the check below reports the image as it stands
        got = pg.eval_on_selector(img, "i => ({src: i.getAttribute('src'), w: i.naturalWidth, shown: i.getBoundingClientRect().width, href: i.closest('a') && i.closest('a').getAttribute('href')})")
        fit = pg.evaluate("() => { const b = document.querySelector('#brief .bbody'); return [document.documentElement.scrollWidth, b.scrollWidth, b.clientWidth] }")
        check(f"comment image at {w}: an <img> of the item's files route, loaded, with the comment's words beside it",
              got["src"] == f"/items/a950/files/{fid}/shot.png" and got["w"] == 40 and "screenshotword" in pg.inner_text("#brief .tl"), got)
        check(f"comment image at {w}: a tap opens the full image, and the image fits the panel", got["href"] == got["src"] and 0 < got["shown"] <= w and fit[0] <= w and fit[1] <= fit[2], (got, fit))
        shot(pg, f"comment-image-{w}"); ctx.close()
    (T / "store/a/950.json").unlink(); git("add", "-A"); git("commit", "-q", "-m", "a950 gone"); board_home._board_home_drop()


# the pixels between an item page's answer box and what stands above it: the last option card, or the box's heading; for a step form (only hidden things above the box in it) the box's place inside the form's padding
# and against the Done chip beside it. In the brief's footer, which pads itself, the box's place in the footer.
BOX_GAP = """() => { const f = document.querySelector('main.itempage form.ianswer'), b = f && f.querySelector('.abox'); if (!b) return null; const top = b.getBoundingClientRect().top;
    let a = b.previousElementSibling; while (a && (getComputedStyle(a).position === 'absolute' || !a.getClientRects().length)) a = a.previousElementSibling;
    const c = f.querySelector('.astepdone');
    return {above: a ? (a.className || a.tagName.toLowerCase()) : null, gap: a ? top - a.getBoundingClientRect().bottom : top - f.getBoundingClientRect().top - parseFloat(getComputedStyle(f).borderTopWidth) - parseFloat(getComputedStyle(f).paddingTop),
            chip: c ? c.getBoundingClientRect().top - top : null} }"""


def boxgap(br, errors):
    for w, h in ((390, 844), (1280, 800)):
        ctx = br.new_context(ignore_https_errors=True, viewport={"width": w, "height": h}); ctx.add_cookies([cookie()]); ctx.set_default_timeout(10000)
        pg = ctx.new_page(); pg.on("pageerror", lambda e: errors.append(str(e)))
        for i, kind in ((2, "a decision's options"), (10, "the comment box's heading"), (7, "the step form")):
            pg.goto(BOARD + f"/items/a{i}"); pg.wait_for_selector("main.itempage form.ianswer .abox"); g = pg.evaluate(BOX_GAP)
            print(f"measured at {w} px, {kind}: {g}", flush=True)
            if i == 2: ok = g["above"] == "acards" and abs(g["gap"] - 8) <= 0.5
            elif i == 10: ok = g["above"] == "b" and g["gap"] >= 8
            else: ok = g["above"] is None and abs(g["gap"] - 8) <= 0.5 and abs(g["chip"]) <= 0.5
            check(f"item page at {w} px: the answer box stands clear of {kind}", ok, g)
            shot(pg, f"box-gap-a{i}-{w}")
        pg.goto(BOARD + "/items/a2/brief"); pg.wait_for_selector("#brief-page .bfoot .abox")
        g = pg.evaluate("() => { const f = document.querySelector('#brief-page .bfoot'); return f.querySelector('.abox').getBoundingClientRect().top - f.getBoundingClientRect().top }")
        print(f"measured at {w} px, the brief's footer: {g}", flush=True)
        check(f"brief page at {w} px: the footer's padding and line alone stand above the box", 0 < g <= 10.5, g)
        ctx.close()


def nowbox(br, errors):
    """The box of an item with nothing to ask says what is being done and since when, never a label over nothing, and the full page redraws it without a reload."""
    steps = lambda words: [{"text": "home-here: write the export test", "status": "open", "tag": {"text": words, "state": "in progress", "ts": time.time() - 600}}]
    plan = "home-here: write the export test\nhome-here: open the pull request"
    busy = fresh(ask=None, opts=None, subject="the export work", next=plan, steps=steps("writing the export test"))
    idle = fresh(ask=None, opts=None, subject="work with no step", next="")
    replied = fresh(ask=None, opts=None, subject="work with a reply", next="", brief="Answer: the export keeps its column order")
    asking = fresh(subject="a decision with work after it", next="home-here: ship the export after the answer")
    order = "home-here: draft the schema\nhome-here: load the sample rows\nhome-here: review the numbers"
    later = fresh(ask=None, opts=None, subject="work running out of order", next=order, steps=[{"text": "home-here: load the sample rows", "status": "open", "tag": {"text": "loading rows", "state": "in progress", "ts": time.time() - 600}}])
    quiet = fresh(ask=None, opts=None, subject="work with no status line", next=plan)
    ctx = br.new_context(ignore_https_errors=True, viewport={"width": 1280, "height": 800}); ctx.add_cookies([cookie()]); ctx.set_default_timeout(10000)
    pg = ctx.new_page(); pg.on("pageerror", lambda e: errors.append(str(e)))
    home(pg, clean=True); open_(pg, later)
    after = pg.inner_text("#brief .tl .nx")
    check("Now box: Next is the first open step after the one under way", "review the numbers" in after and "draft the schema" not in after, after)
    home(pg); open_(pg, quiet)
    box = pg.inner_text("#brief .nbox")
    check("Now box: a step with no status line says no since", "write the export test" in box and "since" not in box.lower(), box)
    home(pg); open_(pg, busy)
    box, after = pg.inner_text("#brief .nbox"), pg.inner_text("#brief .tl")
    check("Now box: the step under way and since when", "writing the export test" in box and "since" in box.lower(), box)
    check("Now box: Next is the step after the one under way", "open the pull request" in after and "write the export test" not in after, after)
    pg.click("#brief [data-bact=full]"); pg.wait_for_url(BOARD + f"/items/a{busy}/brief"); pg.wait_for_selector("#brief-page article .nbox")
    pg.evaluate("() => { window.sameDocument = true }")
    rewrite(busy, steps=steps("running the export test"))
    moved = soon(pg, "() => document.querySelector('#brief-page .nbox').innerText.includes('running the export test')")
    check("Now box: the full page shows the new step without a reload", moved and pg.evaluate("() => window.sameDocument === true"), pg.inner_text("#brief-page .nbox"))
    pg.goto(BOARD + f"/items/a{idle}/brief"); pg.wait_for_selector("#brief-page article .nbox")
    box = pg.inner_text("#brief-page .nbox")
    check("Now box: with no step written it says so", "No step is written yet." in box, box)
    pg.goto(BOARD + f"/items/a{replied}/brief"); pg.wait_for_selector("#brief-page article .nbox")
    box = pg.inner_text("#brief-page .nbox")
    check("Now box: a reply with no step is drawn once", box.count("the export keeps its column order") == 1, box)
    pg.goto(BOARD + f"/items/a{asking}/brief"); pg.wait_for_selector("#brief-page article .nbox")
    after = pg.inner_text("#brief-page .tl .nx")
    check("Now box: on an item that asks, Next keeps the first step", "ship the export after the answer" in after, after)
    ctx.close()
    for n in (busy, idle, replied, asking, later, quiet): (T / f"store/a/{n}.json").unlink()      # the later scenarios count the lists without them
    git("add", "-A"); git("commit", "-q", "-m", "now box fixtures gone"); board_home._board_home_drop()


def pages(br, errors):
    boxgap(br, errors)
    nowbox(br, errors)
    floating(br, errors)
    desktop(br, errors); fullpage(br, errors); phone(br, errors, "light"); phone(br, errors, "dark"); phone(br, errors, "light", 360, 740)
    timeline(br, errors); commentimage(br, errors); sentview(br, errors); korean(br, errors); noscript(br)
    mutants(br, [m for m in MUTANTS if m[3] in WITH_PAGES])


def other_mutants(br, errors):      # a patched page's own script errors are judged per mutant, not here
    mutants(br, [m for m in MUTANTS if m[3] not in WITH_PAGES])


def scenarios_canvas(br, errors):
    scenarios(br, errors); canvasview(br, errors); canvascontrast(br, errors); canvasfit(br, errors); canvasitempage(br, errors); questionone(br, errors); briefmarkup(br, errors); canvaslinked(br, errors); canvastime(br, errors)


WITH_PAGES = (sc_age, sc_row_redrawn)      # their mutants run with the pages, which evens out the parts' lengths
PARTS = (("pages", pages), ("mutants", other_mutants), ("scenarios", scenarios_canvas))


def part(body):
    """one part, from the server's start to the process's end"""
    th.start()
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
            try:
                errors = []
                body(br, errors)
                if body is not other_mutants: check("no script error on any page", errors == [], errors)
            finally: br.close()
    except Exception as e:
        import traceback; traceback.print_exc(); fails.append(f"stopped: {type(e).__name__}")
    finally:
        srv.should_exit = True; th.join(timeout=10)
    print(("ok" if not fails else "FAILED") + f": brief check, {len(ran)} checks" + (f", {len(fails)} failed" if fails else "")); sys.stdout.flush(); os._exit(1 if fails else 0)


_parts.main(__file__, "brief_check", [(name, functools.partial(part, body), []) for name, body in PARTS], at_once=True)
