"""Pull-refresh check (a browser, phone width; not in the suite loop). `window.ssPull()` (stackshot/web/ui/static/pull.js) on the real app's pages, with made-up data:

  - typed text, a pick, an attached picture, the open item's panel, focus and caret are kept while the new data is drawn, in the full page and in a shell's fragment;
    the same steps after a plain redraw of <main> lose them, so the checks are not ones any redraw passes;
  - an item with something unsent that closed, left the list or asks another question keeps the text and the pictures' names beside it, in no other question's box, sent by nothing;
  - a send under way finishes first and happens once; a failed or signed-out read leaves the page as it was; ten pulls leave the listeners and the node count as one did;
  - the item page and the search page (filters in the address, a query typed and not sent).

    tests/run-suite pull_refresh_check     → exit 0 / 1
    PULL_SHOTS=<dir> saves two screenshots; PULL_LOCALE=<dir with a ko.json> draws them in that language."""
import json, logging, os, pathlib, re, socket, subprocess, sys, threading, time
SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _scratch, _instance, _env
tmp = _scratch.mkdtemp(prefix="pullrefresh-"); T = pathlib.Path(tmp)
EMAIL = "oliver@example.org"
with socket.socket() as s:
    s.bind(("127.0.0.1", 0)); PORT = s.getsockname()[1]
BASE = f"http://127.0.0.1:{PORT}"
SHOTS, LOCALE = os.environ.get("PULL_SHOTS", ""), os.environ.get("PULL_LOCALE", "")
UNDER = os.environ.get("PULL_PREFIX", "")      # the run of itself for a board served under its name: [web] path_prefix, read once at import

toml = _instance.apply(pathlib.Path(STACK, "stackshot.example.toml").read_text(encoding="utf-8"))
toml = _instance.set_person(toml)
for pat, rep in ((r'(?m)^prefixes = .*$', 'prefixes = ["[home] "]'), (r'(?m)^board_url = "[^"]*"', f'board_url = "{BASE}"'),
                 (r'(?m)^base_url = "[^"]*"', f'base_url = "{BASE}"'),
                 (r'(?m)^emails = \[[^\]]*\]', f'emails = ["{EMAIL}"]'), (r'(?m)^ui_open = true', 'ui_open = false')):
    toml, n = re.subn(pat, rep, toml); assert n == 1, pat
if UNDER: toml += f'\n[web]\npath_prefix = "{UNDER}"\n'
_env.write(tmp, toml)
for d in ("store/a", "fleet/a", "state/site", "state/anchor-hub", "brain/projects", "secrets"): (T / d).mkdir(parents=True)
OWNER = "00000000-0000-4000-8000-000000000001"
(T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "testbox", "claude": "1.0.0"}))
(T / "fleet/a/sessions.json").write_text(json.dumps({OWNER: {"name": "home-here", "machine": "a", "seen": time.time()}}))
(T / "store/projects.json").write_text(json.dumps({"pages": {"projects/alpha": {"title": "Alpha", "name": "Alpha", "org": "home", "tags": [], "type": "project",
                                                                                "session": "home-here", "status": "active", "board": [], "board_open": 0}}}))
OPTS = [{"label": "Ship", "line": "Ship it now", "recommended": True}, {"label": "Wait", "line": "Wait a week", "recommended": False}]
ITEMS = (1, 2, 3, 4, 5, 6)


def ask(what): return f"Decide: {what} · Recommend: ship · Stakes: none either way · By: no date"


def item(i, title="item", question="whether to ship", **over):
    now = time.time()
    (T / f"store/a/{i}.json").write_text(json.dumps({"id": str(i), "subject": f"[home] {title} a{i}", "description": "A thing. It lives here. Done when it works.",
                                                     "status": "open", "updated": now - 60, "state_updated": now - 3600, "confirmed": now - 3600,
                                                     "metadata": {"owner": OWNER, "project": "projects/alpha", "next": "the next step", "needs": ["decision"], "ask": ask(question), "options": OPTS}, **over}))


def reset():
    for i in ITEMS: item(i)


def rd(i): return json.loads((T / f"store/a/{i}.json").read_text())


reset()
(T / "store/next-id").write_text("20"); (T / "store/anchors.json").write_text("{}")
(T / "brain/projects/alpha.md").write_text("---\ntitle: Alpha\n---\n\n# Alpha\n")
def git(*a): subprocess.run(["git", "-C", str(T / "store"), *a], check=True, capture_output=True)
git("init", "-q"); git("config", "user.email", "t@example.org"); git("config", "user.name", "t"); git("add", "-A"); git("commit", "-q", "-m", "fixture")

sys.path.insert(0, STACK); logging.disable(logging.INFO)
import uvicorn
from stackshot.web import server
from stackshot.service import answer as answer_svc
from stackshot.web.auth import signin as _signin
from stackshot.core import config as _cfg
from stackshot.web import uiprefs as _uiprefs
from stackshot.service import memo_files as _memo
_memo.PENDING_PER_ITEM = 1000      # every case uploads to the same few items and sends none of it
from stackshot.web.routes import board_pages as _bp
_bp._BOARD_HOME_TTL_S = 0      # the files are written here directly, so no board write drops the held draw of the home
_env.no_publish()
_env.no_owing_note()
_env.notices()
if LOCALE:
    _cfg.CFG.setdefault("ui", {})["locale_dir"] = LOCALE
    _uiprefs.set_lang(EMAIL, "ko")

fails, ran = [], []


def check(name, cond, got=None):
    ran.append(name); print(("ok   " if cond else "FAIL ") + name + ("" if cond or got is None else f": {got}"), flush=True)
    if not cond: fails.append(name)


COUNT = """(function(){window.__live={};var P=EventTarget.prototype,a=P.addEventListener,r=P.removeEventListener,seen=new Map();
function k(t,ty,f){var id=seen.get(f);if(!id){id=seen.size+1;seen.set(f,id)}return (t===document?'D':'W')+'|'+ty+'|'+id}
P.addEventListener=function(ty,f,o){if(this===document||this===window)window.__live[k(this,ty,f)]=1;return a.call(this,ty,f,o)};
P.removeEventListener=function(ty,f,o){if(this===document||this===window)delete window.__live[k(this,ty,f)];return r.call(this,ty,f,o)}})()"""
# what a page without ssPull could do: <main> read again and put in, the page's own swap event said
PLAIN = """window.ssPull = () => fetch(location.pathname + location.search, {cache: 'no-store', headers: {'X-Stackshot-Fresh': '1'}}).then(r => r.text()).then(t => {
  const d = new DOMParser().parseFromString(t, 'text/html'); document.querySelector('main').innerHTML = d.querySelector('main').innerHTML;
  document.dispatchEvent(new Event('stackshot:swapped')); return 'done' })"""


def row(i, sel="textarea"): return f'form.hanswer[action$="/items/a{i}/answer"] {sel}'


def held(pg, scope="main"):
    return pg.evaluate("s => [...document.querySelectorAll(s + ' .pheld')].map(b => [b.getAttribute('data-k'), b.textContent])", scope)


def boxes(pg): return pg.evaluate("[...document.querySelectorAll('textarea')].map(t => t.value).filter(Boolean)")


def pull(pg): return pg.evaluate("ssPull()")


def attach(pg, sel):
    """a real picture into the form `sel`, through the page's own attach module; waits for its upload"""
    pg.wait_for_function("s => !!document.querySelector(s)._att", arg=sel)
    pg.evaluate("""s => new Promise(done => { const c = document.createElement('canvas'); c.width = c.height = 40; c.getContext('2d').fillRect(5, 5, 20, 20);
      c.toBlob(b => done(document.querySelector(s)._att.add([new File([b], 'pic.png', {type: 'image/png'})])), 'image/png') })""", sel)
    try:
        pg.wait_for_function("s => { const u = document.querySelector(s)._att.getUploads(); return u.length === 1 && !u[0].uploading && !!u[0].name }", arg=sel)
    except Exception:
        print("     upload not seen:", pg.evaluate("s => { const f = document.querySelector(s); return [f.getAttribute('action'), f._att.getUploads().map(u => [u.uploading, u.name, u.error]), f.textContent.slice(-200)] }", sel), flush=True)
        raise


def form(i): return f'form.hanswer[action$="/items/a{i}/answer"]'


def open_panel(pg, i):
    pg.click(f'li.irow a.ir-link[href*="a{i}"]')
    pg.wait_for_selector('#brief article.bitem textarea')


def shot(pg, name):
    if SHOTS:
        pathlib.Path(SHOTS).mkdir(parents=True, exist_ok=True); pg.screenshot(path=os.path.join(SHOTS, name))


def fill_all(pg, more=None):
    pg.goto(BASE + "/"); pg.wait_for_selector(row(1), state="visible")
    for i, words in (more or {}).items(): pg.fill(row(i), words)      # before the panel opens: a phone's sheet makes the rows inert
    pg.fill(row(1), "note on one")
    pg.click(f'{form(2)} label.acard:has(input[value="Wait"])')
    attach(pg, form(3))
    open_panel(pg, 4)
    pg.fill('#brief textarea', "panel words")
    pg.evaluate("() => { const t = document.querySelector('#brief textarea'); t.focus(); t.setSelectionRange(3, 3); window.__mark = 1; document.querySelector('%s').__same = 1 }" % form(3))


def kept(pg):
    return pg.evaluate("""() => { const q = s => document.querySelector(s), t = q('#brief textarea'), f = q('%s'); return {
      text: q('%s').value === 'note on one', pick: !!q('%s:checked') && q('%s:checked').value === 'Wait',
      picture: !!f._att && f._att.getUploads().length === 1 && !!f.querySelector('.chip') && f.__same === 1,
      panel: !q('#brief').hidden && !!t && t.value === 'panel words', caret: document.activeElement === t && !!t && t.selectionStart === 3,
      fresh: q('main').textContent.includes('renamed a1') && q('#brief').textContent.includes('renamed a4'), same_document: window.__mark === 1 } }"""
                       % (form(3), row(1), row(2, "input[name=choice]"), row(2, "input[name=choice]")))


def rename():
    for i in (1, 2, 3, 4): item(i, title="renamed")


srv = uvicorn.Server(uvicorn.Config(server.mcp.http_app(), host="127.0.0.1", port=PORT, log_level="warning", lifespan="on"))
th = threading.Thread(target=srv.run, daemon=True); th.start()
for _ in range(200):
    if srv.started: break
    time.sleep(0.05)
if not srv.started: print("the test server did not start"); sys.exit(1)
COOKIE = {"name": _signin._UI_COOKIE, "value": _signin._ui_sign(json.dumps({"email": EMAIL, "exp": time.time() + 3600})), "url": BASE}
from playwright.sync_api import sync_playwright
try:
    with sync_playwright() as p:
        br = p.chromium.launch()
        errors, posts = [], []

        def tab():
            ctx = br.new_context(viewport={"width": 390, "height": 844}, has_touch=True, is_mobile=True); ctx.add_cookies([COOKIE]); ctx.add_init_script(COUNT)
            pg = ctx.new_page(); pg.set_default_timeout(10000)
            pg.on("pageerror", lambda e: errors.append(str(e)))
            pg.on("request", lambda r: posts.append(r.url) if r.method == "POST" and r.url.endswith("/answer") else None)
            return ctx, pg

        def case(name, run):
            reset(); posts.clear(); ctx, pg = tab()
            try: run(ctx, pg)
            except Exception as e: check(name + ": the case ran", False, str(e).splitlines()[0][:200])
            ctx.close()

        def stored(pg): return pg.evaluate("JSON.parse(sessionStorage.getItem('ss-brief-drafts') || '{}')")

        def prefixed(ctx, pg):      # a board served under its name: the item page's form carries the prefix, and its item is the same one
            home, one = f"{BASE}/{UNDER}/", f"{BASE}/{UNDER}/items/a1"
            def rowtext(): return pg.evaluate("""() => document.querySelector('li.irow a.ir-link[href*="a1"]').closest('li').textContent""")
            pg.goto(one); pg.wait_for_selector("#atext")
            check("prefix: the item page's form carries it", pg.get_attribute("form.ianswer", "action") == f"/{UNDER}/items/a1/answer", pg.get_attribute("form.ianswer", "action"))
            pg.fill("#atext", "from the item page"); item(1, question="a second question"); pull(pg)
            keys = list(stored(pg)); pg.goto(home); pg.wait_for_selector(row(1), state="visible")
            check("prefix: a note made on the item page is the bare item's, shown in its row at home", keys == ["a1"] and "from the item page" in rowtext(), (keys, rowtext()[-200:]))
            pg.evaluate("sessionStorage.clear()"); pg.reload(); pg.wait_for_selector(row(1), state="visible")
            pg.fill(row(1), "from the home page"); item(1, question="a third question"); pull(pg)
            pg.goto(one); pg.wait_for_selector("#atext")
            check("prefix: a note made at home is shown on the item's page", "from the home page" in dict(held(pg)).get("a1", ""), held(pg))
            pg.click('.pheld [data-held="use"]'); pg.click('button[name="act"][value="answer"]'); pg.wait_for_url("**sent=**"); pg.wait_for_selector("main")
            left = stored(pg).get("a1", {}); pg.goto(home); pg.wait_for_selector("main")
            check("prefix: a send on the item's page clears the note, there and at home", "h" not in left and "from the home page" not in pg.text_content("main") and len(posts) == 1, (left, posts))
            pg.evaluate("sessionStorage.clear()"); reset(); pg.goto(one); pg.fill("#atext", "for the other board")
            pg.evaluate("document.querySelector('form.ianswer').setAttribute('action', '/other/items/a1/answer')"); pull(pg)
            keys = list(stored(pg)); pg.goto(home); pg.wait_for_selector(row(1), state="visible")
            check("prefix: another board's item of the same number stays apart", keys == ["other/a1"] and "for the other board" not in rowtext(), (keys, rowtext()[-200:]))

        if UNDER:
            case("under a path prefix", prefixed)
            check("no script error on any page", not errors, errors)
            br.close()
            print(f"ok: under a prefix, {len(ran)} checks" if not fails else f"{len(fails)} check(s) failed under a prefix: {fails}"); sys.exit(1 if fails else 0)

        # 1. everything unsent is kept, the data is new; a plain redraw is the baseline
        reset(); ctx, pg = tab(); fill_all(pg); pg.evaluate(PLAIN); rename(); pull(pg); pg.wait_for_timeout(600)
        base = kept(pg); ctx.close()
        lost = [k for k, v in base.items() if not v]
        print(f"baseline, a plain redraw loses: {lost}", flush=True)
        check("a plain redraw does lose the picture, the caret and the panel's fresh text", {"picture", "fresh"} <= set(lost), base)
        reset(); ctx, pg = tab(); fill_all(pg); rename()
        got = pull(pg); pg.wait_for_timeout(600)
        k = kept(pg)
        check("pull: done, and the text, pick, picture, panel, caret are kept with the new data, in the same document", got == "done" and all(k.values()), (got, k))
        check("pull: nothing was set aside and nothing was sent", not held(pg, "body") and not posts, (held(pg, "body"), posts))
        shot(pg, "1-kept.png")
        ctx.close()

        # the shell's fragment: the same page in a host, its scripts run by SSI_init
        reset(); posts.clear(); ctx, pg = tab()
        pg.route(BASE + "/host", lambda r: r.fulfill(status=200, content_type="text/html; charset=utf-8", body='<!doctype html><html><head><meta name="viewport" content="width=device-width, initial-scale=1"></head><body><div id="host"></div></body></html>'))
        pg.goto(BASE + "/host")
        pg.evaluate("""() => fetch('/', {headers: {'X-Sala-Shell': '1'}}).then(r => r.text()).then(t => { const h = document.getElementById('host'), g = document.createRange(); g.selectNodeContents(h);
          h.appendChild(g.createContextualFragment(t)); h.querySelector('[data-ss-fragment]').setAttribute('data-url', '/'); window.SSI_init(h) })""")
        pg.wait_for_selector(row(1), state="visible")
        pg.fill(row(1), "note on one"); pg.click(f'{form(2)} label.acard:has(input[value="Wait"])'); attach(pg, form(3)); open_panel(pg, 4); pg.fill('#brief textarea', "panel words")
        pg.evaluate("() => { const t = document.querySelector('#brief textarea'); t.focus(); t.setSelectionRange(3, 3); window.__mark = 1; document.querySelector('%s').__same = 1 }" % form(3))
        rename(); got = pull(pg); pg.wait_for_timeout(600); k = kept(pg)
        check("fragment: done, everything kept with the new data, in the host's document", got == "done" and all(k.values()) and pg.url == BASE + "/host", (got, k, pg.url))
        item(2, title="renamed", question="whether to ship another thing"); got = pull(pg)
        check("fragment: a changed question's pick is set aside beside it", got == "done" and "Wait" in dict(held(pg)).get("a2", "") and not posts, (got, held(pg)))
        ctx.close()
        # 2. the items closed, changed their question, or left; a plain redraw first, as the baseline
        more = {2: "two words", 3: "three words"}
        reset(); ctx, pg = tab(); fill_all(pg, more); pg.evaluate(PLAIN)
        item(2, question="whether to ship another thing"); (T / "store/a/3.json").unlink(); pull(pg); pg.wait_for_timeout(600)
        seen = pg.evaluate("document.body.textContent + [...document.querySelectorAll('textarea')].map(t => t.value).join(' ')")
        print(f"baseline, a plain redraw: the gone item's words on the page: {'three words' in seen}; the old words in the changed question's box: {pg.input_value(row(2))!r}", flush=True)
        check("a plain redraw does lose the words of an item that left the list", "three words" not in seen)
        ctx.close()
        for variant in ("closed", "changed", "left"):
            reset(); posts.clear(); ctx, pg = tab(); fill_all(pg, more)
            item(1, status="completed")
            item(2, question="whether to ship another thing")
            (T / "store/a/3.json").unlink()
            if variant == "closed": item(4, status="completed")
            elif variant == "changed": item(4, question="whether to ship something else")
            else: (T / "store/a/4.json").unlink()
            got = pull(pg); pg.wait_for_timeout(600)
            texts = dict(held(pg))
            check(f"{variant}: done", got == "done", got)
            check(f"{variant}: the closed item's text is readable", "note on one" in texts.get("a1", ""), texts)
            check(f"{variant}: the changed question's text and pick are readable beside it", "two words" in texts.get("a2", "") and "Wait" in texts.get("a2", ""), texts)
            check(f"{variant}: the item that left keeps its text and its picture's name", "three words" in texts.get("a3", "") and "pic.png" in texts.get("a3", ""), texts)
            check(f"{variant}: the changed question's box is empty", pg.input_value(row(2)) == "" and not pg.is_checked(row(2, 'input[value="Wait"]')), boxes(pg))
            panel = pg.evaluate("[document.querySelector('#brief').textContent, [...document.querySelectorAll('#brief textarea')].map(t => t.value)]")
            check(f"{variant}: the panel holds its words as a note, in no box", "panel words" in panel[0] and "panel words" not in panel[1], panel)
            check(f"{variant}: nothing was sent", not posts and all("answers" not in rd(i)["metadata"] for i in (1, 2)), posts)
            if variant == "changed":
                pg.click('#brief [data-bact="close"]'); pg.evaluate("window.scrollTo(0, 0)")
                shot(pg, "2-set-aside.png")
                pg.reload(); pg.wait_for_selector('.pheld')
                check("after a real page load the set-aside text and names are still there", "three words" in dict(held(pg)).get("a3", "") and "pic.png" in dict(held(pg)).get("a3", ""), held(pg))
                pg.click('.pheld[data-k="a2"] [data-held="use"]')
                check("Put it in the box puts the text in the box, on the person's press only", pg.input_value(row(2)) == "two words" and not posts, boxes(pg))
                pg.click('.pheld[data-k="a3"] [data-held="drop"]')
                check("Discard removes the note", "a3" not in dict(held(pg)), held(pg))
                pull(pg)
                check("the next pull brings the discarded note back nowhere and keeps the box", "a3" not in dict(held(pg)) and pg.input_value(row(2)) == "two words", (held(pg), boxes(pg)))
            ctx.close()

        # 3. a send under way finishes first and happens once
        real = answer_svc._answer
        answer_svc._answer = lambda *a: (time.sleep(1.5), real(*a))[1]
        try:
            reset(); posts.clear(); ctx, pg = tab(); pg.goto(BASE + "/"); pg.wait_for_selector(row(5), state="visible")
            pg.fill(row(1), "still typing")
            pg.click(f'{form(5)} label.acard:has(input[value="Ship"])'); pg.click(f'{form(5)} button.done')
            began = time.time(); got = pull(pg); took = time.time() - began
            check("send: the pull waits for the send, then is done", got == "done" and took > 1.0, (got, took))
            check("send: it was sent once and recorded once", len(posts) == 1 and len(rd(5)["metadata"].get("answers", [])) == 1, (posts, rd(5)["metadata"].get("answers")))
            check("send: the other row's text is kept", pg.input_value(row(1)) == "still typing", boxes(pg))
            posts.clear(); pg.evaluate("window.ssPullWait = 200; window.__m = document.querySelector('main').innerHTML")
            pg.click(f'{form(6)} label.acard:has(input[value="Ship"])'); pg.click(f'{form(6)} button.done')
            got = pull(pg)
            check("send: past the bounded wait the pull is failed", got == "failed", got)
            pg.wait_for_timeout(2500)
            check("send: the send still finished, once", len(posts) == 1 and len(rd(6)["metadata"].get("answers", [])) == 1, (posts, rd(6)["metadata"].get("answers")))
            ctx.close()
        finally:
            answer_svc._answer = real

        # 4. a failed or signed-out read leaves the page as it was
        reset(); ctx, pg = tab(); fill_all(pg)
        # the connection banner is the live update's own: its reads meet the same stubs, so it is left out
        snap = "[(m => (m.querySelector('#conn') && m.querySelector('#conn').remove(), m.innerHTML))(document.querySelector('main').cloneNode(true)), document.querySelector('#brief').innerHTML]"
        pg.wait_for_timeout(500)
        def unchanged(name):
            before = pg.evaluate(snap); got = pull(pg)
            check(f"{name}: failed, the page untouched", got == "failed" and pg.evaluate(snap) == before, (got, pg.evaluate("fetch(location.pathname + location.search, {cache: 'no-store'}).then(r => [r.status, r.redirected])")))
        for name, pattern in (("the page's read fails", lambda u: u.startswith(BASE + "/?") or u == BASE + "/"), ("the panel's read fails", lambda u: u.endswith("/brief"))):
            rename(); pg.route(pattern, lambda r: r.fulfill(status=500, body="no")); unchanged(name); pg.unroute(pattern)
        # the sign-in guard's two answers to a script's request (auth/signin.py _ui_guard): the bare 401, and a redirect to the sign-in
        for name, answer in (("signed out (401)", {"status": 401, "body": "signed out"}), ("signed out (sent to sign in)", {"status": 302, "headers": {"location": BASE + "/ui/login"}})):
            pg.route(lambda u: u.startswith(BASE + "/?") or u == BASE + "/", lambda r, q, answer=answer: r.fulfill(**answer)); unchanged(name); pg.unroute_all()
        check("signed out: the address stays", pg.url.startswith(BASE + "/"), pg.url)
        ctx.close()

        # 5. ten pulls
        reset(); posts.clear(); ctx, pg = tab(); fill_all(pg); pg.click('#brief [data-bact="close"]')
        reads = []
        pg.on("request", lambda r: reads.append(r.url) if r.url == BASE + "/" else None)
        same = pg.evaluate("(() => { const a = ssPull(), b = ssPull(); return a === b && a.then(() => true) })()")
        check("two pulls at once are one run", same is True and len(reads) == 1, (same, reads))
        size = "[Object.keys(window.__live).length, document.getElementsByTagName('*').length]"
        pg.wait_for_timeout(500); one = pg.evaluate(size)
        for _ in range(9): pull(pg)
        pg.wait_for_timeout(500); ten = pg.evaluate(size)
        check("ten pulls leave the listeners and the node count of one", one == ten, (one, ten))
        check("ten pulls keep the text, pick and picture", all(v for k, v in kept_rows.items()) if (kept_rows := pg.evaluate("""() => ({text: document.querySelector('%s').value === 'note on one',
          pick: document.querySelector('%s').checked, picture: document.querySelector('%s')._att.getUploads().length === 1})""" % (row(1), row(2, 'input[value="Wait"]'), form(3)))) else False, kept_rows)
        # the live update still works: a newer stamp, and the row it changes is swapped in
        pg.evaluate("document.activeElement && document.activeElement.blur()")
        item(5, title="livenew", metadata={"owner": OWNER, "project": "projects/alpha", "next": "the next step"})      # it moves to a list with nothing typed in it
        ctx.request.get(BASE + "/")      # another reader draws the home: the server's own stream tells the open page
        try:
            pg.wait_for_function("document.querySelector('main').textContent.includes('livenew a5')")
        except Exception:
            print("     live update not seen:", pg.evaluate("[document.getElementById('conn').className, document.querySelector('meta[name=stackshot-rendered]').content, "
                  "[...document.querySelectorAll('main > *[id]')].map(e => [e.id, e.textContent.includes('a5')])]"), errors, flush=True)
        check("the live update works after the pulls, the typed text still there", "livenew a5" in pg.text_content("main") and pg.input_value(row(1)) == "note on one", boxes(pg))
        pg.click(f'{form(2)} button.done'); pg.wait_for_timeout(1500)
        check("after ten pulls one press is one send", len(posts) == 1 and [a.get("choice") for a in rd(2)["metadata"].get("answers", [])] == ["Wait"], posts)
        ctx.close()

        # 6. the item page
        reset(); ctx, pg = tab(); pg.goto(BASE + "/items/a1"); pg.fill("#atext", "item page words"); pg.evaluate(PLAIN); pull(pg)
        check("a plain redraw does lose the item page's text", pg.input_value("#atext") == "", pg.input_value("#atext"))
        ctx.close()
        reset(); posts.clear(); ctx, pg = tab(); pg.goto(BASE + "/items/a1")
        pg.fill("#atext", "item page words"); pg.click('label.acard:has(input[value="Wait"])'); attach(pg, "form.ianswer")
        pg.evaluate("() => { const t = document.querySelector('#atext'); t.focus(); t.setSelectionRange(4, 4) }")
        item(1, title="renamed")
        got = pull(pg)
        state = pg.evaluate("[document.querySelector('#atext').value, document.querySelector('input[value=Wait]').checked, document.querySelector('form.ianswer')._att.getUploads().length, document.activeElement.id, document.activeElement.selectionStart, document.querySelector('main').textContent.includes('renamed a1')]")
        check("item page: text, pick, picture and caret kept, the new title drawn", got == "done" and state == ["item page words", True, 1, "atext", 4, True], (got, state))
        item(1, question="whether to ship anything")
        got = pull(pg)
        note = dict(held(pg)).get("a1", "")
        check("item page, question changed: text and picture's name kept beside the new box, which is empty", got == "done" and "item page words" in note and "pic.png" in note and pg.input_value("#atext") == "" and not posts, (got, note, boxes(pg)))
        pg.reload(); pg.wait_for_selector(".pheld")
        check("item page: the note is there after a real load", "item page words" in dict(held(pg)).get("a1", ""), held(pg))
        pg.click('.pheld [data-held="use"]')
        note = dict(held(pg)).get("a1", "")
        check("item page: Put it in the box; the held copy stays until the box is sent, and is not offered twice", pg.input_value("#atext") == "item page words" and "item page words" in note and "pic.png" in note
              and not pg.query_selector('.pheld [data-held="use"]'), (boxes(pg), note))
        ctx.close()

        # the search page: the filters are in the address, a query typed and not sent stays
        reset(); ctx, pg = tab(); pg.goto(BASE + "/search?q=item")
        pg.click('button.se-chip[aria-pressed="false"]'); pg.wait_for_load_state()
        url = pg.url
        pg.fill("#se-query", "typed not sent"); pg.evaluate("() => { window.__mark = 1; document.querySelector('#se-query').focus() }")
        pressed = "[...document.querySelectorAll('button.se-chip[aria-pressed=true]')].map(b => b.value)"
        chips = pg.evaluate(pressed)
        item(1, title="item renamed")
        got = pull(pg)
        check("search: the query and the chosen filter are kept, the results are new", got == "done" and pg.input_value("#se-query") == "typed not sent" and pg.evaluate(pressed) == chips and pg.url == url
              and "item renamed" in pg.text_content("main") and pg.evaluate("window.__mark === 1 && document.activeElement.id === 'se-query'"), (got, pg.url, pg.evaluate(pressed)))
        box = 'input[name="state"][value="closed"]'
        was = pg.is_checked(box)
        pg.click(box); pg.wait_for_function("u => location.href !== u", arg=url)
        check("search: a filter box still submits its form after a pull", pg.is_checked(box) != was, pg.url)
        ctx.close()

        # the other pages a shell can show: each answers a pull
        for path in ("/projects", "/projects/alpha", "/closed", "/open", "/runners", "/audits", "/canvas", "/items/a1/brief"):
            ctx, pg = tab(); r = pg.goto(BASE + path)
            if r.status != 200: print(f"     {path}: not served here ({r.status})"); ctx.close(); continue
            if path.endswith("/brief"): pg.fill("textarea", "brief page words")
            pg.evaluate("window.__mark = 1"); got = pull(pg)
            if path.endswith("/brief"): check(f"{path}: the typed words are kept", pg.input_value("textarea") == "brief page words", boxes(pg))
            check(f"{path}: a pull is done, in place", got == "done" and pg.evaluate("window.__mark === 1 && !!document.querySelector('main, #brief-page')"), got)
            ctx.close()

        # ---- what a reader of the code found: each red before its fix

        def overtaken(ctx, pg):      # a slow page read, an answer sent and read again meanwhile
            pg.goto(BASE + "/"); pg.wait_for_selector(row(1), state="visible"); open_panel(pg, 4)
            pg.evaluate("""() => { const o = window.fetch; window.fetch = (u, x) => o(u, x).then(r => x && x.headers && x.headers['X-Stackshot-Fresh'] && x.signal && !window.__once ? (window.__once = 1, new Promise(d => setTimeout(() => d(r), 4000))) : r) }""")
            state = """() => { const a = document.querySelector('li.irow a.ir-link[href*="a4"]'), li = a && a.closest('li'), f = li && li.querySelector('form.hanswer');
              return [!!document.querySelector('#brief .bsent[data-ok="1"]'), !!document.querySelector('#brief form.ianswer input[name=choice]'), !!li && li.classList.contains('sent'), !!f && !f.hidden] }"""
            pg.evaluate("s => { window.__p = ssPull().then(g => [g, eval(s)()]) }", state); pg.wait_for_timeout(500)
            pg.click('#brief label.acard:has(input[value="Wait"])'); pg.click('#brief button[value=answer]')
            pg.wait_for_selector('#brief .bsent[data-ok="1"]')
            got, landed = pg.evaluate("window.__p"); pg.wait_for_timeout(3000); later = pg.evaluate(state)
            check("an answer sent during a pull: the panel says Sent and the row stays dimmed, when the pull lands and 3 s later",
                  got == "done" and landed == [True, False, True, False] and later == [True, False, True, False] and len(posts) == 1, (got, landed, later, len(posts)))
        case("overtaken by an answer", overtaken)

        def stale(ctx, pg):
            pg.goto(BASE + "/"); pg.wait_for_selector(row(1), state="visible")
            old = pg.evaluate("fetch('/').then(r => r.text())")
            item(1, title="renamed"); pg.wait_for_timeout(1100); pull(pg)
            pg.route(BASE + "/", lambda r: r.fulfill(status=200, content_type="text/html; charset=utf-8", body=old))
            got = pull(pg)
            check("a read older than the page shown is not drawn: failed, the newer page stays", got == "failed" and "renamed a1" in pg.text_content("main"), got)
        case("an older read", stale)

        def paragraphs(ctx, pg):
            pg.goto(BASE + "/"); pg.wait_for_selector(row(1), state="visible")
            for words, question in (("please do not ship", "a second question"), ("ship", "a third question")):
                pg.fill(row(1), words); item(1, question=question); pull(pg); pg.wait_for_selector(row(1), state="visible")
            code = pg.evaluate("document.querySelector('.pheld code').textContent")
            check("a note that ends an earlier held one is still held, as its own paragraph", code == "please do not ship\n\nship", code)
        case("paragraphs", paragraphs)

        def other_board(ctx, pg):
            pg.goto(BASE + "/items/a1"); pg.fill("#atext", "for the other board")
            pg.evaluate("document.querySelector('form.ianswer').setAttribute('action', '/other/items/a1/answer')"); pull(pg)
            keys = pg.evaluate("Object.keys(JSON.parse(sessionStorage.getItem('ss-brief-drafts') || '{}'))")
            pg.goto(BASE + "/"); pg.wait_for_selector(row(1), state="visible")
            mine = pg.evaluate("""() => { const li = document.querySelector('li.irow a.ir-link[href*="a1"]').closest('li'); return li.textContent }""")
            check("another board's item page keys its note by board and number, and this board's item of that number does not show it", keys == ["other/a1"] and "for the other board" not in mine, (keys, mine[-200:]))
        case("another board", other_board)

        def steps(ctx, pg):
            def step(words, title="item"): item(5, title=title, metadata={"owner": OWNER, "project": "projects/alpha", "state": "your-step", "step": words})
            step("Call the office and say done")
            for where, address, box in (("row", "/", row(5)), ("item page", "/items/a5", "#atext")):
                step("Call the office and say done"); pg.evaluate("window.sessionStorage && sessionStorage.clear()") if pg.url.startswith(BASE) else None
                pg.goto(BASE + address); pg.wait_for_selector(box, state="visible"); pg.fill(box, "about step one")
                step("Call the office and say done", title="renamed"); pull(pg)
                check(f"step on the {where}: the same step keeps the note in its box", pg.input_value(box) == "about step one", boxes(pg))
                step("Write to the bank and say done"); got = pull(pg); pg.wait_for_selector(box, state="visible")
                check(f"step on the {where}: another step is another question: the box is empty and the note is held", got == "done" and pg.input_value(box) == "" and "about step one" in dict(held(pg)).get("a5", ""), (got, boxes(pg), held(pg)))
        case("steps", steps)

        def use_then_send(ctx, pg):
            pg.goto(BASE + "/items/a1"); pg.fill("#atext", "held until sent")
            item(1, question="a second question"); pull(pg)
            pg.click('.pheld [data-held="use"]'); pg.reload(); pg.wait_for_selector("#atext")
            check("item page: after Put it in the box and a real load, the copy is still held", "held until sent" in dict(held(pg)).get("a1", ""), (boxes(pg), held(pg)))
            pg.click('.pheld [data-held="use"]'); pg.click('button[name="act"][value="answer"]'); pg.wait_for_url("**sent=**"); pg.wait_for_selector("main")
            check("item page: once the box is sent the held copy goes", "held until sent" not in dict(held(pg)).get("a1", "") and len(posts) == 1, (held(pg), posts))
        case("use then send", use_then_send)

        def looks(ctx, pg):
            for width in (390, 360):
                reset(); pg.set_viewport_size({"width": width, "height": 844}); pg.goto(BASE + "/"); pg.evaluate("sessionStorage.clear()"); pg.reload(); pg.wait_for_selector(row(1), state="visible")
                pg.fill(row(1), "note on one"); pg.fill(row(3), "three words"); attach(pg, form(3))
                item(1, status="completed"); (T / "store/a/3.json").unlink(); pull(pg); pg.evaluate("window.scrollTo(0, 0)")
                gaps = pg.evaluate("""() => [...document.querySelectorAll('.pheld .dhead')].map(h => { const r = [...h.children].map(e => e.getBoundingClientRect());
                  return Math.min(...r.slice(1).map((b, i) => b.top >= r[i].bottom ? b.top - r[i].bottom : b.left - r[i].right)) })""")
                lines = dict(held(pg))
                check(f"at {width} px the note's label and buttons stand apart", len(gaps) == 2 and min(gaps) >= 6, gaps)
                check(f"at {width} px the note names the item by its title, the number after it", "item a1 (#a1)" in lines.get("a1", "") and "item a3 (#a3)" in lines.get("a3", ""), lines)
                check(f"at {width} px nothing is wider than the screen", pg.evaluate("document.documentElement.scrollWidth") <= width, pg.evaluate("document.documentElement.scrollWidth"))
                shot(pg, f"3-notes-{width}.png")
        case("the notes' looks", looks)

        def use_then_change(ctx, pg):
            pg.goto(BASE + "/items/a1"); pg.fill("#atext", "held words"); item(1, question="a second question"); pull(pg)
            pg.fill("#atext", "typed words"); pg.click('.pheld [data-held="use"]')
            item(1, question="a third question"); pull(pg)
            h = stored(pg).get("a1", {}).get("h", "")
            check("Put it in the box, then another question: each paragraph is held once", h == "held words\n\ntyped words", h)
        case("use then change", use_then_change)

        sub_run = subprocess.run([sys.executable, __file__], env={**os.environ, "PULL_PREFIX": "demo"}, capture_output=True, text=True, timeout=300)
        print(sub_run.stdout, end="", flush=True)
        check("the same items under a path prefix", sub_run.returncode == 0, sub_run.stderr[-600:])
        check("no script error on any page", not errors, errors)
        br.close()
finally:
    srv.should_exit = True; th.join(timeout=10)
print(f"ok: pull refresh check, {len(ran)} checks" if not fails else f"{len(fails)} check(s) failed of {len(ran)}: {fails}"); sys.exit(1 if fails else 0)
