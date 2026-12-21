"""Scenario test for a Korean item that is whole or not at all, and for the line a decision leaves in the steps (translate.held, ui/item_words.py, render_home.pick_step): a scratch store, the server in-process,
the translator with a fake model that puts two Hangul syllables before every line, no network.

  1  an open decision whose options are not stored yet (the translator stores one string at a time) is served in English as a whole: the item page, the side panel and the client's read carry no Korean, not even the ask
  2  once every string the panel shows is stored, the same reads are in Korean
  3  a finished step of a decision reads as the step and the picked option's Korean label, never as the label put into Korean on its own
  4  the decided row reads the same way, and in English both are as they were

    tests/run-suite translate_whole_item  -> exit 0 / 1"""
import html, json, logging, os, pathlib, re, subprocess, sys, time
from decimal import Decimal

SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _scratch, _instance
sys.path.insert(0, STACK)
tmp = _scratch.mkdtemp(prefix="itemwords-"); T = pathlib.Path(tmp)
BOARD, EMAIL = "https://board.example.org", "oliver@example.org"

toml = _instance.apply(_instance.base_toml())
toml = toml.replace('session_links = "~/.local/state/salamander/fleet"', 'session_links = ""', 1)
for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"),
                 ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"), ("project_touch", f"{tmp}/touch"), ("rules", f"{tmp}/RULES.md"), ("timezone", "Asia/Dubai")):
    toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
toml = _instance.set_person(toml)
for pat, rep in ((r'(?m)^prefixes = .*$', 'prefixes = ["[home] "]'), (r'(?m)^board_url = "[^"]*"', f'board_url = "{BOARD}"'), (r'(?m)^base_url = "[^"]*"', f'base_url = "{BOARD}"'),
                 (r'(?m)^emails = \[[^\]]*\]', f'emails = ["{EMAIL}"]'), (r'(?m)^ui_open = true', 'ui_open = false')):
    toml, n = re.subn(pat, rep, toml); assert n == 1, pat
(T / "stackshot.toml").write_text(toml, encoding="utf-8")
(T / "RULES.md").write_text("# rules\n\n" + "- a rule the connector serves, long enough to count as a rulebook.\n" * 20, encoding="utf-8")
os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off", STACKSHOT_FLEET_DIR=f"{tmp}/fleet"); os.environ.pop("STACKSHOT_URL", None)
for d in ("store/a", "fleet/a", "state/site", "brain/projects", "secrets", "locale"): (T / d).mkdir(parents=True)

OWNER = "00000000-0000-4000-8000-000000000001"
now = time.time()
(T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "testbox", "claude": "1.0.0"}))
(T / "fleet/a/sessions.json").write_text(json.dumps({OWNER: {"name": "home-here", "machine": "a", "seen": now}}))
(T / "store/projects.json").write_text(json.dumps({"pages": {"projects/alpha": {"title": "Alpha", "name": "Alpha", "org": "home", "tags": [], "type": "project",
                                                                                "session": "home-here", "status": "active", "board": [], "board_open": 0}}}))
(T / "store/next-id").write_text("1000"); (T / "store/anchors.json").write_text("{}")
(T / "brain/projects/alpha.md").write_text("---\ntitle: Alpha\n---\n\n# Alpha\n")

SUBJECT = "Release the sample application next week"
GOAL = "every user runs the newest sample application"
BULLET = "The release notes are already written and checked"
DESC = f"- Goal: {GOAL}\n- {BULLET}"
SENTENCE = "The build passed on both test machines this morning"
STEP_DONE = "Collected the feedback from the early testers"
NEXT = "publish the sample application to the download page"
DECIDE, RECOMMEND, STAKES = "whether to release the application now", "release it because the build is green", "users wait another week otherwise"
ASK = f"Decide: {DECIDE} · Recommend: {RECOMMEND} · Stakes: {STAKES} · By: no date"
OPTS = [{"label": "Ship", "line": "Release it today as it stands", "recommended": True}, {"label": "Wait", "line": "Hold it until the following week", "recommended": False}]
DRAFT = "Hello, the sample application is out today"
EVIL = 'quoted "><img src=x onerror=alert(1)><script>alert(2)</script> words here'


def item(i, status="open", subject=SUBJECT, description=DESC, **meta):
    (T / f"store/a/{i}.json").write_text(json.dumps({"id": str(i), "subject": subject, "description": description, "status": status,
                                                     "updated": now - 3600, "state_updated": now - 3600, "confirmed": now - 3600,
                                                     "metadata": {"owner": OWNER, "project": "projects/alpha", **meta}}))


item(1, goal=GOAL, needs=["decision"], ask=ASK, options=OPTS, next=f"home-here: {NEXT}", draft=DRAFT, timeline=[{"at": now - 7200, "by": "home-here", "text": SENTENCE}],
     steps=[{"text": f"home-here: {STEP_DONE}", "status": "done", "by": "home-here", "at": now - 90000}, {"text": f"home-here: {NEXT}", "status": "open"}])
OUTCOME, REASON = "The download page now serves the new build", "shipped to every user without trouble"
item(2, status="completed", outcome="done", reason=REASON, outcome_text=f"- {OUTCOME}\n- Nobody reported a problem afterwards")
STEP = "send the signed release form to the office"
item(3, state="your-step", step=STEP, needs=["home-here"], next=f"Oliver: {STEP}")
item(4, subject=f"Check the {EVIL}", description=f"- Look at the {EVIL}", needs=["decision"], ask=f"Decide: whether the {EVIL} · Recommend: yes the {EVIL} · Stakes: none at all here · By: no date",
     options=[{"label": "Keep it", "line": f"keep the {EVIL}", "recommended": True}, {"label": "Remove it", "line": "remove it from the page", "recommended": False}],
     timeline=[{"at": now - 7200, "by": "home-here", "text": f"Found the {EVIL}"}])
AGENT_SUBJECT, AGENT_NEXT = "Move the old archive onto the larger disk", "copy the remaining folders across tonight"
WAIT_SUBJECT, WAIT_NEXT = "Announce the archive move to everyone", "write the short announcement for the team"
item(6, subject=AGENT_SUBJECT, description="- The disk is nearly full", next=f"home-here: {AGENT_NEXT}")
item(7, subject=WAIT_SUBJECT, description="- Everyone should know where the files went", next=f"home-here: {WAIT_NEXT}", after=["a6"])


def git(*a): return subprocess.run(["git", "-C", str(T / "store"), "-c", "user.name=t", "-c", "user.email=t@example.invalid", *a], check=True, capture_output=True, text=True)


ASKED = "bring the signed lease to the front desk"
item(5, subject="Hand over the lease", description="", state="your-step", step=ASKED, needs=["home-here"], brief=f"Question: {ASKED}")

# item 1 as it was a day ago, then as it is now, so its History holds a finished step and a new next
as_now = (T / "store/a/1.json").read_text()
before = json.loads(as_now)
before.update(updated=now - 90000, state_updated=now - 90000)
before["metadata"].update(next=f"home-here: {STEP_DONE}", steps=[{"text": f"home-here: {STEP_DONE}", "status": "open"}])
(T / "store/a/1.json").write_text(json.dumps(before))
git("init", "-q"); git("add", "-A"); git("commit", "-q", "-m", "fixture")
(T / "store/a/1.json").write_text(as_now)
git("add", "-A"); git("commit", "-q", "-m", "step done")

logging.disable(logging.INFO)
from starlette.testclient import TestClient                          # noqa: E402
from stackshot.core import config as cfg                             # noqa: E402
from stackshot.web import server, i18n, uiprefs, answers as web_answers   # noqa: E402
from stackshot.web import publish as web_publish, page_debts          # noqa: E402
from stackshot.web.tools import anchors as wt_anchors, get as wt_get, route as wt_route   # noqa: E402
from stackshot.web.auth import signin                                # noqa: E402
from stackshot.web.ui import item_words                              # noqa: E402
from stackshot.service import translate as tr, answer as answer_svc, telling, landed as landed_svc   # noqa: E402
from stackshot.web import board_home, home_rows, search, render as web_render   # noqa: E402
web_publish._publish = wt_anchors._publish = wt_route._publish = lambda: None
page_debts._owing_note = lambda debtor: ""
telling.tell_woken = lambda *a, **k: None
answer_svc._answer_deliver = lambda *a, **k: []

FAILS = []


def check(name, ok, got=None):
    print(("ok   " if ok else "FAIL ") + name + ("" if ok else f"   got: {str(got)[:700]!r}"))
    if not ok:
        FAILS.append(name)


KO = chr(0xBC88) + chr(0xC5ED)          # two Hangul syllables: what the fake model puts before every line
SHOW_ORIGINAL, SHOW_TRANSLATION = chr(0xC6D0) + chr(0xBB38), chr(0xBC88) + chr(0xC5ED) + chr(0xBB38)
ko = lambda s: f"{KO} {s}"
LINE = re.compile(r"^(\d+)\| (.*)$")


def model(system, user, max_tokens):
    return tr.Reply("\n".join(f"{m.group(1)}| {KO} {m.group(2)}" for m in map(LINE.match, user.splitlines()) if m), 100, 100, "end_turn")


def translate_all():
    t = tr.Translator(model, kind="daily", cap=lambda: Decimal(100), model_id=tr.DEFAULT_MODEL)
    for i in (1, 2, 3, 4, 5, 6, 7):
        t.item(f"a{i}", json.loads((T / f"store/a/{i}.json").read_text()))


def forget():
    for p in tr.cache_dir().glob("*.json"):
        p.unlink()


(T / "locale/ko.json").write_text(json.dumps({"item.show_original": SHOW_ORIGINAL, "item.show_translation": SHOW_TRANSLATION}), encoding="utf-8")
cfg.CFG.setdefault("ui", {})["locale_dir"] = str(T / "locale")
REAL_MODE, OAUTH = signin._auth_mode, (lambda: "oauth")
signin._auth_mode = OAUTH
COOKIE = signin._ui_sign(json.dumps({"email": EMAIL, "exp": time.time() + 3600}))


def stable(page):
    """The page without what differs between two draws of the same item: the answer form's token and the second it was drawn."""
    return re.sub(r'data-ts="\d+"', "data-ts", re.sub(r'name="token" value="[^"]*"', 'name="token"', page))


def article(page):
    return page[page.index('<article class="bitem"'):page.index("</article>") + 10]


def words(markup):
    return " ".join(html.unescape(re.sub(r"<[^>]+>", " ", re.sub(r"<(script|style)\b.*?</\1>", " ", markup, flags=re.S))).split())



PICK_STEM = "decide whether to ship the release"
PICK_NOW = now - 600
item(8, subject="Pick how to ship the release", description="- Goal: ship the release", next="home-here: publish the release to the download page",
     steps=[{"text": f"Oliver: {PICK_STEM}", "status": "dropped", "by": "stackshot", "at": now - 5000},
            {"text": f"Oliver: {PICK_STEM} \u2192 Ship", "status": "done", "by": "Oliver", "at": PICK_NOW},
            {"text": "home-here: publish the release to the download page", "status": "open"}],
     answers=[{"ts": PICK_NOW, "kind": "decision", "choice": "Ship", "via": "board", "options": OPTS, "choice_line": OPTS[0]["line"], "ask": ASK, "step": f"Oliver: {PICK_STEM}"}])
DECIDED_NOW = now - 300
item(9, subject="Pick when to announce the release", description="- Goal: announce the release", next="home-here: write the announcement for the team",
     steps=[{"text": "home-here: write the announcement for the team", "status": "open"}],
     answers=[{"ts": DECIDED_NOW, "kind": "decision", "choice": "Wait", "via": "board", "options": OPTS, "choice_line": OPTS[1]["line"], "ask": ASK}])

PICKED = chr(0xACE0) + chr(0xB978) + " " + chr(0xB2F5) + ": {label}"          # the Korean catalog's "picked: {label}"
(T / "locale/ko.json").write_text(json.dumps({"item.show_original": SHOW_ORIGINAL, "item.show_translation": SHOW_TRANSLATION, "item.step.picked": PICKED}), encoding="utf-8")
from stackshot.web import client_item                                  # noqa: E402


def stored(i):
    return json.loads((T / f"store/a/{i}.json").read_text())


def translate_items(*ids):
    t = tr.Translator(model, kind="daily", cap=lambda: Decimal(100), model_id=tr.DEFAULT_MODEL)
    for i in ids:
        t.item(f"a{i}", stored(i))


def reads():
    """Every Korean read of item 1: (page, panel, client payload as text)."""
    uiprefs.set_lang(EMAIL, "ko")
    page, panel = draw(1)
    return page, panel, json.dumps(client_item.payload("a1", "ko")[1], ensure_ascii=False)


with TestClient(server.mcp.http_app(), base_url=BOARD) as c:
    def get(path, original=(), fetch=False):
        c.cookies.clear(); c.cookies.set(signin._UI_COOKIE, COOKIE)
        r = c.get(path, headers={"Sec-Fetch-Dest": "empty"} if fetch else {}, follow_redirects=False)
        assert r.status_code == 200, (path, r.status_code, r.text[:200])
        return r.text

    def draw(i):
        return stable(get(f"/items/a{i}")), stable(article(get(f"/items/a{i}/brief", fetch=True)))

    # 1 and 2: a decision with part of its Korean stored
    forget()
    translate_items(1)
    whole = reads()
    check("setup: every string stored, the three reads are in Korean", all(KO in m for m in whole), [m[:200] for m in whole])
    for o in OPTS:
        for s in (o["label"], o["line"]):
            with tr._cache("a1") as cache:
                cache["strings"].pop(tr.key(s), None)
    partial = reads()
    for name, markup in zip(("page", "panel", "client read"), partial):
        text = words(markup) if name != "client read" else markup
        check(f"options not stored yet, {name}: the whole item in English, no Korean at all", KO not in text and SUBJECT in text, text[:500])
    check("options not stored yet: the page offers no switch to the original of a page that is not translated", "data-orig" not in partial[0], partial[0][:200])
    translate_items(1)
    again = reads()
    check("stored again: the three reads are in Korean", all(KO in m for m in again) and ko(OPTS[0]["line"]) in words(again[0]), [m[:200] for m in again])

    # 3 and 4: the lines a decision leaves
    forget()
    translate_items(8, 9)
    label = ko("Ship")
    uiprefs.set_lang(EMAIL, "ko")
    page = words(get("/items/a8"))
    check("done step of a decision: the step, then the picked label as the item's Korean option label", f"{ko('Oliver: ' + PICK_STEM)} \u00b7 {PICKED.format(label=label)}" in page or f"{ko(PICK_STEM)} \u00b7 {PICKED.format(label=label)}" in page, page[page.find("Next"):][:900])
    check("done step of a decision: no half-translated tail", "\u2192 Ship" not in page, page[:600])
    page = words(get("/items/a9"))
    check("decided row: the picked label as the item's Korean option label, its line in Korean", f"{PICKED.format(label=ko('Wait'))} ({ko(OPTS[1]['line'])})" in page, page[page.find("Next"):][:900])
    uiprefs.set_lang(EMAIL, "en")
    page = words(get("/items/a8"))
    check("English: the done step is as it was", f"Oliver: {PICK_STEM} \u2192 Ship" in page and "picked:" not in page and KO not in page, page[:600])
    page = words(get("/items/a9"))
    check("English: the decided row is as it was", "picked Wait (" + OPTS[1]["line"] + ")" in page and KO not in page, page[:600])

print(("ok" if not FAILS else f"FAILED {len(FAILS)}") + ": translate whole item")
sys.exit(1 if FAILS else 0)
