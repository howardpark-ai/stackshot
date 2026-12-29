"""Home step-with-a-command check (a browser; run by .github/workflows/browser.yml, not in the suite loop). Starts the server in-process on 127.0.0.1 with a temporary config and fixture data (no
live store, no network), signs a browser in with the board's cookie, and loads the home page and the item page in Chromium at 1280 and 390 px.

The fixture is a your-step item whose own line of next is a command alone, beside the server's line that says what to do. Both pages must show what to do, then the command under it: the
words are drawn on screen, above the command box, once.

The board has a second language (a ko.json of two box words, so a visitor reads Korean pages). A second item's step is an English sentence with a URL to paste, a third's is a command alone: the sentence reads in English
with "the value below", the command alone takes the page's words. A fourth item's step is a numbered list whose second line says "run the command below", with the command on a line of next of its own, as stored by older
writes: the page shows four steps, the command box inside the second, and no command-only row on the checklist. A fifth item's steps hand him values with a space in them (a name, a chat message) beside
one real command: the values are copy boxes with no machine heading, shell link or word "command"; the command keeps all three. The URL's box also has a link that opens it in a new tab, on the home row, the
item page and the item panel, and no other box has one. A sixth item's step does not say how to do it, its brief does (a line with no label
and a How to check part): the home row, the panel and the item page each draw both under the step, with nothing to open. A seventh item has a stored Korean translation and a brief that repeats its step before
saying how to check it: the home row and the item page, read in Korean, draw the step once. An eighth item's main action is only the step (the server's own line),
beside two other steps of his: all three are drawn. A ninth item's summary is the server's line after two
lines of his, with a message to paste: two steps are drawn, the message inside the one that pastes it.

    tests/run-suite home_step_command_check     -> exit 0 / 1
    (the browser, once per machine: uvx playwright@1.63.0 install chromium)
    STEP_COMMAND_SHOTS=<folder> saves a screenshot of each rendering there"""
import hashlib, json, logging, os, pathlib, re, socket, subprocess, sys, threading, time
SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
sys.path.insert(0, SCR)
import _scratch, _instance, _env
tmp = _scratch.mkdtemp(prefix="stepcmd-"); T = pathlib.Path(tmp)
SHOTS = os.environ.get("STEP_COMMAND_SHOTS", "")
EMAIL = "oliver@example.org"
with socket.socket() as s:
    s.bind(("127.0.0.1", 0)); PORT = s.getsockname()[1]
BASE = f"http://127.0.0.1:{PORT}"

toml = _instance.apply(pathlib.Path(STACK, "stackshot.example.toml").read_text(encoding="utf-8"))
toml = toml.replace('session_links = "~/.local/state/salamander/fleet"', 'session_links = ""', 1); assert 'session_links = ""' in toml
for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"),
                 ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"), ("project_touch", f"{tmp}/touch"), ("rules", f"{tmp}/RULES.md"), ("timezone", "Asia/Dubai")):
    toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
toml = _instance.set_person(toml)
for pat, rep in ((r'(?m)^prefixes = .*$', 'prefixes = ["[home] "]'), (r'(?m)^board_url = "[^"]*"', f'board_url = "{BASE}"'),
                 (r'(?m)^base_url = "[^"]*"', f'base_url = "{BASE}"'),
                 (r'(?m)^emails = \[[^\]]*\]', f'emails = ["{EMAIL}"]'), (r'(?m)^ui_open = true', 'ui_open = false')):
    toml, n = re.subn(pat, rep, toml); assert n == 1, pat
(T / "locales").mkdir()
KO_CMD, KO_VALUE, NOUN_CMD = "[x:command]", "[x:value]", "[x:noun-command]"
(T / "locales/ko.json").write_text(json.dumps({"home.cmd_below": KO_CMD, "home.value_below": KO_VALUE, "home.command": NOUN_CMD}), encoding="utf-8")
# the owner types in a browser shell, so a command box names the machine and links that shell
for pat, rep in ((r'(?m)^owner_shell = "[^"]*"', 'owner_shell = "sala-shell"'), (r'(?m)^bash_host = "[^"]*"', 'bash_host = "box-a"'), (r'(?m)^shell_url = "[^"]*"', 'shell_url = "https://shell.example.org"')):
    toml, n = re.subn(pat, rep, toml); assert n == 1, pat
toml, n = re.subn(r'(?m)^\[ui\].*$', lambda m: f'{m.group(0)}\nlocale_dir = "{tmp}/locales"', toml); assert n == 1, "[ui]"
(T / "stackshot.toml").write_text(toml, encoding="utf-8")
(T / "RULES.md").write_text("# rules\n\n" + "- a rule the connector serves, long enough to count as a rulebook.\n" * 20, encoding="utf-8")
os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off", STACKSHOT_FLEET_DIR=f"{tmp}/fleet"); os.environ.pop("STACKSHOT_URL", None)
for d in ("store/a", "fleet/a", "state/site", "state/anchor-hub", "brain/projects", "secrets"): (T / d).mkdir(parents=True)
OWNER = "00000000-0000-4000-8000-000000000001"
now = time.time()
(T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "testbox", "claude": "1.0.0"}))
(T / "fleet/a/sessions.json").write_text(json.dumps({OWNER: {"name": "home-here", "machine": "a", "seen": now}}))
(T / "store/projects.json").write_text(json.dumps({"pages": {"projects/alpha": {"title": "Alpha", "name": "Alpha", "org": "home", "tags": [], "type": "project",
                                                                                "session": "home-here", "status": "active", "board": [], "board_open": 0}}}))
SAY = "Sign in to the code host again on box-a"
COMMAND = "gh auth login -h github.com -w -p ssh --skip-ssh-key"
MINE, SERVER = f"Oliver: `{COMMAND}`", f"Oliver: {SAY}"
(T / "store/a/1.json").write_text(json.dumps({"id": "1", "subject": "[home] a new sign-in", "description": "- A thing.", "status": "open", "updated": now - 3600, "state_updated": now - 3600,
    "confirmed": now - 3600, "metadata": {"owner": OWNER, "project": "projects/alpha", "state": "your-step", "step": SAY, "owner_step": SERVER, "next": f"{MINE}\n{SERVER}"}}))
URL = "https://x.example/board"
ENGLISH = f"Open `{URL}` in a private window and check only one board shows"
for n, step, listed in (("2", ENGLISH, f"Oliver: {ENGLISH}"), ("3", f"`{COMMAND}`", "")):      # the third has no line of next: its step field is what is drawn
    (T / f"store/a/{n}.json").write_text(json.dumps({"id": n, "subject": f"[home] box words {n}", "description": "- A thing.", "status": "open", "updated": now - 3600, "state_updated": now - 3600,
        "confirmed": now - 3600, "metadata": {"owner": OWNER, "project": "projects/alpha", "state": "your-step", "step": step, "next": listed}}))
FOUR = ["Open the sign-in page on box-a", "Open the host's shell and run the command below", "Paste the link into the browser", "Press Approve"]
STEP4 = "\n".join(f"{i}. {t}" for i, t in enumerate(FOUR, 1))
(T / "store/a/4.json").write_text(json.dumps({"id": "4", "subject": "[home] four steps", "description": "- A thing.", "status": "open", "updated": now - 3600, "state_updated": now - 3600,
    "confirmed": now - 3600, "metadata": {"owner": OWNER, "project": "projects/alpha", "state": "your-step", "step": STEP4, "owner_step": SERVER, "next": f"{MINE}\n{SERVER}"}}))
NAME, LINK = "stackshot box7", "https://x.example/mcp"
SAID = " ".join("".join(map(chr, w)) for w in ((0xB0B4,), (0xD56D, 0xBAA9, 0xB9CC), (0xBCF4, 0xC5EC), (0xC918,)))      # a Korean chat message
BUTTON, RUN = "+ Create new secret key", "sala sign-in-link"
PASTED = [f"Enter the name `{NAME}`, paste `{LINK}` in Connection", f"In a new chat, send `{SAID}`", f"Open the keys page and click `{BUTTON}`", f"Open Shell and run `{RUN}`"]
(T / "store/a/5.json").write_text(json.dumps({"id": "5", "subject": "[home] a connector", "description": "- A thing.", "status": "open", "updated": now - 3600, "state_updated": now - 3600,
    "confirmed": now - 3600, "metadata": {"owner": OWNER, "project": "projects/alpha", "state": "your-step", "step": "Set up the connector", "next": "\n".join(f"Oliver: {t}" for t in PASTED)}}))
HOW = ("Hold the round key until the lamp turns green", "Look for a second lamp on the back")
BRIEF = f"{HOW[0]}\nQuestion: Turn the spare box on\nRecommendation: do it on your next visit\nHow to check: {HOW[1]}\nSearched: none found"
(T / "store/a/6.json").write_text(json.dumps({"id": "6", "subject": "[home] a spare box", "description": "- A thing.", "status": "open", "updated": now - 3600, "state_updated": now - 3600,
    "confirmed": now - 3600, "metadata": {"owner": OWNER, "project": "projects/alpha", "state": "your-step", "step": "Turn the spare box on", "next": "Oliver: Turn the spare box on", "brief": BRIEF}}))
THREE = ["Send the report to the reviewer", "Check who can open the draft", "Settle the five open points in the draft"]
(T / "store/a/8.json").write_text(json.dumps({"id": "8", "subject": "[home] three steps", "description": "- A thing.", "status": "open", "updated": now - 3600, "state_updated": now - 3600,
    "confirmed": now - 3600, "metadata": {"owner": OWNER, "project": "projects/alpha", "state": "your-step", "step": THREE[0], "owner_step": f"Oliver: {THREE[0]}", "next": "\n".join(f"Oliver: {t}" for t in THREE),
    "next_by": [[OWNER, hashlib.sha1(f"Oliver: {t}".encode()).hexdigest()[:10]] for t in THREE]}}))      # written by a session, the first one adopted as the server's step
PASTE = ("In Slack, open your DM with Sam and paste the message", "Say done here")
(T / "store/a/9.json").write_text(json.dumps({"id": "9", "subject": "[home] a message to paste", "description": "- A thing.", "status": "open", "updated": now - 3600, "state_updated": now - 3600,
    "confirmed": now - 3600, "metadata": {"owner": OWNER, "project": "projects/alpha", "state": "your-step", "step": "Send Sam the update on Slack", "owner_step": "Oliver: Send Sam the update on Slack",
    "draft": "Hi Sam, the update", "next": "\n".join(f"Oliver: {t}" for t in (*PASTE, "Send Sam the update on Slack"))}}))      # the server's own line last
(T / "store/next-id").write_text("20"); (T / "store/anchors.json").write_text("{}")
(T / "brain/projects/alpha.md").write_text("---\ntitle: Alpha\n---\n\n# Alpha\n")
STEP7, HOW7 = "Open the sign-in page and approve the spare laptop", "The device list shows the laptop as trusted"
ko = lambda *words: " ".join("".join(map(chr, w)) for w in words)
KO_STEP = ko((0xB85C, 0xADF8, 0xC778), (0xD654, 0xBA74, 0xC744), (0xC5F4, 0xACE0), (0xB178, 0xD2B8, 0xBD81, 0xC744), (0xC2B9, 0xC778, 0xD558, 0xC138, 0xC694))
KO_HOW = ko((0xAE30, 0xAE30), (0xBAA9, 0xB85D, 0xC5D0), (0xC2E0, 0xB8B0, 0xB428, 0xC73C, 0xB85C), (0xBCF4, 0xC785, 0xB2C8, 0xB2E4))
BRIEF7 = f"{STEP7}\nHow to check: {HOW7}"
(T / "store/a/7.json").write_text(json.dumps({"id": "7", "subject": "[home] a spare laptop", "description": "- A thing.", "status": "open", "updated": now - 3600, "state_updated": now - 3600,
    "confirmed": now - 3600, "metadata": {"owner": OWNER, "project": "projects/alpha", "state": "your-step", "step": STEP7, "next": f"Oliver: {STEP7}", "brief": BRIEF7}}))
(T / "state/translations/ko").mkdir(parents=True)
(T / "state/translations/ko/a7.json").write_text(json.dumps({"tries": {}, "strings":{hashlib.sha256(en.encode()).hexdigest(): said for en, said in
    ((STEP7, KO_STEP), (f"Oliver: {STEP7}", f"Oliver: {KO_STEP}"), (HOW7, KO_HOW), (BRIEF7, f"{KO_STEP}\nHow to check: {KO_HOW}"))}}), encoding="utf-8")
def git(*a): subprocess.run(["git", "-C", str(T / "store"), *a], check=True, capture_output=True)
git("init", "-q"); git("config", "user.email", "t@example.org"); git("config", "user.name", "t"); git("add", "-A"); git("commit", "-q", "-m", "fixture")

sys.path.insert(0, STACK); logging.disable(logging.INFO)
import uvicorn; from stackshot.web import server; from stackshot.web.tools import anchors as _wt_anchors; from stackshot.web.tools import route as _wt_route
from stackshot.web import publish as _web_publish
from stackshot.web.auth import signin as _signin
_env.no_publish()
_env.no_owing_note()
_env.notices()

fails, ran = [], []
def check(name, cond, got=None):
    ran.append(name); print(("ok   " if cond else "FAIL ") + name + ("" if cond or got is None else f": {got}"))
    if not cond: fails.append(name)

srv = uvicorn.Server(uvicorn.Config(server.mcp.http_app(), host="127.0.0.1", port=PORT, log_level="warning", lifespan="on"))
th = threading.Thread(target=srv.run, daemon=True); th.start()
for _ in range(200):
    if srv.started: break
    time.sleep(0.05)
if not srv.started: print("the test server did not start"); sys.exit(1)

COOKIE = {"name": _signin._UI_COOKIE, "value": _signin._ui_sign(json.dumps({"email": EMAIL, "exp": time.time() + 3600})), "url": BASE}
# what the step block draws, as a person sees it: its words and the box, and where each stands
DRAWN = """(sel) => { const b = document.querySelector(sel); if (!b) return null;
  const list = b.querySelector('.istepnext') || b, li = list.querySelector('li'), box = list.querySelector('.cmd');
  return {text: list.innerText, items: list.querySelectorAll('li').length, boxes: list.querySelectorAll('.cmd').length,
          words: li ? li.getBoundingClientRect().top : null, box: box && box.checkVisibility() ? box.getBoundingClientRect().top : null}; }"""
# the top-level numbered entries of the step block, which of them holds the command box, and the checklist rows that are a command and nothing else
NUMBERED = """(sel) => { const b = document.querySelector(sel); if (!b) return null;
  const list = b.querySelector('.istepnext') || b;
  const tops = [...list.querySelectorAll('li')].filter(l => { const up = l.parentElement.closest('li'); return !up || !list.contains(up) || up === list; });
  const bare = [...document.querySelectorAll('ul.inext > li')].filter(l => { const t = l.querySelector(':scope > .cl-b > .cl-t'); if (!t) return false; const c = t.cloneNode(true); c.querySelectorAll('.cmd').forEach(x => x.remove()); return t.querySelector('.cmd') && !c.textContent.replace(/^\\s*Oliver:/, '').trim(); }).length;
  return {count: tops.length, boxed: tops.map(l => l.querySelectorAll('.cmd').length), text: list.innerText, bare}; }"""
# every copy box of a part of the page: what it holds, the place heading over it, whether that links the shell, and what its button says
BOXES = """(sel) => [...document.querySelectorAll(sel + ' .cmd')].map(c => { const p = c.previousElementSibling, h = p && p.classList.contains('cplace') ? p : null;
  return {code: c.querySelector('code').textContent, place: h ? h.textContent : '', link: !!(h && h.querySelector('a')),
  opens: p && p.classList.contains('copen') ? [...p.querySelectorAll('a')].map(a => [a.getAttribute('href'), a.target, a.rel]) : [], label: c.querySelector('button').getAttribute('aria-label')}; })"""
try:
    from playwright.sync_api import sync_playwright
    if SHOTS: os.makedirs(SHOTS, exist_ok=True)
    with sync_playwright() as p:
        try: br = p.chromium.launch()
        except Exception as e:
            print(f"no browser: {str(e).splitlines()[0][:200]}\n  install it once: uvx playwright@1.63.0 install chromium"); os._exit(1)
        for width in (1280, 390):
            ctx = br.new_context(viewport={"width": width, "height": 844}, color_scheme="dark"); ctx.add_cookies([COOKIE]); pg = ctx.new_page(); pg.set_default_timeout(15000)
            for name, path, sel in (("home", "/", "li#task-a-1 .hnext"), ("item", "/items/a1", ".istepbody")):
                pg.goto(BASE + path); pg.wait_for_selector(sel)
                got = pg.evaluate(DRAWN, sel)
                if SHOTS: pg.screenshot(path=os.path.join(SHOTS, f"{name}-{width}.png"), full_page=True)
                tag = f"{name} at {width} px"
                check(f"{tag}: the step says what to do", bool(got) and got["text"].count(SAY) == 1, got)
                check(f"{tag}: ... first, with the command box under the words", bool(got) and got["box"] is not None and 0 <= got["text"].find(SAY) < got["text"].find("gh auth login") and got["words"] < got["box"], got)
                check(f"{tag}: ... as one step with one box", bool(got) and got["items"] == 1 and got["boxes"] == 1, got)
            for name, path, sel, n in (("home", "/", "li#task-a-2 .hnext", "2"), ("item", "/items/a2", ".istepbody", "2"), ("home", "/", "li#task-a-3 .hnext", "3"), ("item", "/items/a3", ".istepbody", "3")):
                pg.goto(BASE + path); pg.wait_for_selector(sel)
                text = pg.evaluate("(sel) => document.querySelector(sel).innerText", sel)
                if SHOTS: pg.screenshot(path=os.path.join(SHOTS, f"{name}-a{n}-{width}.png"), full_page=True)
                want = "Open the value below in a private window" if n == "2" else KO_CMD
                check(f"{name} at {width} px: " + ("an English sentence on a Korean page reads in English" if n == "2" else "a command alone reads in the page's language"), want in text and (n == "3" or KO_VALUE not in text), text[:400])
            for name, path, sel in (("home", "/", "li#task-a-4 .hnext"), ("item", "/items/a4", ".istepbody")):
                pg.goto(BASE + path); pg.wait_for_selector(sel)
                got = pg.evaluate(NUMBERED, sel)
                if SHOTS: pg.screenshot(path=os.path.join(SHOTS, f"{name}-a4-{width}.png"), full_page=True)
                check(f"{name} at {width} px: a numbered step with its command on a line of next shows the four steps, no more", bool(got) and got["count"] == 4, got)
                check(f"{name} at {width} px: ... with the command box inside the step that says to run it", bool(got) and got["boxed"] == [0, 1, 0, 0], got)
                check(f"{name} at {width} px: ... and no checklist row that is only a command", bool(got) and got["bare"] == 0, got)
            for name, path, sel in (("home", "/", "li#task-a-5 .hnext"), ("item step block", "/items/a5", ".istepbody"), ("item checklist", "/items/a5", "ul.inext")):
                pg.goto(BASE + path); pg.wait_for_selector(sel)
                boxes, text = pg.evaluate(BOXES, sel), pg.evaluate("(sel) => document.querySelector(sel).textContent", sel)
                if SHOTS: pg.screenshot(path=os.path.join(SHOTS, f"{name.split()[-1]}-a5-{width}.png"), full_page=True)
                tag = f"{name} at {width} px"
                values = [b for b in boxes if b["code"] in (NAME, LINK, SAID)]
                check(f"{tag}: the name, the URL and the Korean message are copy boxes", sorted(b["code"] for b in values) == sorted([NAME, LINK, SAID]), boxes)
                check(f"{tag}: ... none under a machine heading or a shell link, none called a command", bool(values) and not any(b["place"] or b["link"] or NOUN_CMD in b["label"] for b in values), values)
                check(f"{tag}: the command keeps its machine heading and the shell link", [bool(b["place"] and b["link"]) for b in boxes if b["code"] == RUN] == [True], boxes)
                check(f"{tag}: the button name is no box, and only the command line says 'command'", not any(b["code"] == BUTTON for b in boxes) and BUTTON in text and text.count("command below") + len(re.findall(r"command \d below", text)) == 1, text[:600])
            ctx.route("https://x.example/**", lambda r: r.fulfill(body="opened", content_type="text/html"))
            for name, path, sel in (("home", "/", "li#task-a-5 .hnext"), ("item step block", "/items/a5", ".istepbody"), ("item checklist", "/items/a5", "ul.inext"), ("item panel", "/", "#brief")):
                pg.goto(BASE + path)
                if sel == "#brief": pg.click("li#task-a-5 a.ir-link")
                pg.wait_for_selector(sel + " .cmd")
                boxes = pg.evaluate(BOXES, sel)
                if SHOTS: pg.screenshot(path=os.path.join(SHOTS, f"open-{name.split()[-1]}-a5-{width}.png"), full_page=True)
                tag = f"{name} at {width} px"
                links = {b["code"]: b["opens"] for b in boxes}
                check(f"{tag}: the URL's box, and only it, has a link that opens the address in a new tab", links.get(LINK) == [[LINK, "_blank", "noopener noreferrer"]] and not any(v for k, v in links.items() if k != LINK), links)
                reached = None
                link = pg.locator(f'{sel} .copen a[href="{LINK}"]')
                if link.count():
                    with ctx.expect_page() as popped: link.first.click()
                    popped.value.wait_for_load_state(); reached = popped.value.url; popped.value.close()
                check(f"{tag}: ... and a tap on it reaches that address", reached == LINK, reached)
            for name, path, sel in (("home", "/", "li#task-a-8 .hnext"), ("item", "/items/a8", ".istepbody")):
                pg.goto(BASE + path); pg.wait_for_selector(sel)
                got = pg.evaluate(NUMBERED, sel)
                if SHOTS: pg.screenshot(path=os.path.join(SHOTS, f"{name}-a8-{width}.png"), full_page=True)
                check(f"{name} at {width} px: the main action is drawn beside his other steps, each once", bool(got) and got["count"] == 3 and all(got["text"].count(t) == 1 for t in THREE), got)
            for name, path, sel in (("home", "/", "li#task-a-9 .hnext"), ("item", "/items/a9", ".istepbody")):
                pg.goto(BASE + path); pg.wait_for_selector(sel)
                got = pg.evaluate("(sel) => [...document.querySelector(sel).querySelectorAll('ol.stepol > li')].map(li => [li.textContent, !!li.querySelector('.draft')])", sel)
                if SHOTS: pg.screenshot(path=os.path.join(SHOTS, f"{name}-a9-{width}.png"), full_page=True)
                check(f"{name} at {width} px: the message to paste sits in the paste step, and the summary is no third step", [d for _, d in got] == [True, False] and all(t in li for t, (li, _) in zip(PASTE, got, strict=True)), got)
            for name, path, sel in (("home", "/", "li#task-a-6 .hnext"), ("panel", "/", "#brief article.bitem[data-key='a6']"), ("item", "/items/a6", ".istepbody")):
                pg.goto(BASE + path)
                if name == "panel": pg.click("li#task-a-6 a[href='/items/a6']")
                pg.wait_for_selector(sel)
                text = pg.evaluate("(sel) => document.querySelector(sel).innerText", sel)      # what a person reads: nothing inside a closed fold
                if SHOTS: pg.screenshot(path=os.path.join(SHOTS, f"{name}-a6-{width}.png"), full_page=True)
                check(f"{name} at {width} px: how to do the step, written only in the brief, is read with the step, once", all(text.count(h) == 1 for h in HOW), text[:800])
            for name, path, sel in (("home", "/", "li#task-a-7 .hnext"), ("item", "/items/a7", ".istepbody")):
                pg.goto(BASE + path); pg.wait_for_selector(sel)
                text = pg.evaluate("(sel) => document.querySelector(sel).innerText", sel)
                if SHOTS: pg.screenshot(path=os.path.join(SHOTS, f"{name}-a7-{width}.png"), full_page=True)
                check(f"{name} at {width} px: a translated step that the brief repeats is read once, with how to check it", text.count(KO_STEP) == 1 and text.count(KO_HOW) == 1, text[:800])
            ctx.close()
        br.close()
finally:
    srv.should_exit = True; th.join(timeout=10)
print(f"{len(ran) - len(fails)}/{len(ran)} checks passed")
sys.exit(1 if fails else 0)
