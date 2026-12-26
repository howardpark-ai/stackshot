"""Korean item text: the client reads, the canvases and the translation tools.

Each part below was a suite of its own; tests/_parts.py runs each in a child process of its own (a fresh interpreter, scratch folder and config), so no part sees another's state.

    tests/run-suite korean_text  -> exit 0 / 1"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _parts


def part_translate_retranslate_plain():
    """Scenario test for tools/translate_retranslate_plain.py, the tool that drops the cached Korean strings in the plain register so that the translator makes them again: fixture caches in a temporary state folder, no live board, no model, no network.

Covers: a dry run (the default) lists the plain strings and writes nothing (the files' bytes are the same); --apply drops only those strings and their tries and parked marks, keeps every polite string, noun fragment and
other item's cache as it was, leaves a canvas cache alone, and reads back; a second apply is a no-op that says so; a cache with nothing plain is not rewritten; a file that cannot be written exits 1. The Korean is written as escapes.

    tests/run-suite korean_text        -> exit 0 / 1"""
    import contextlib, io, json, os, pathlib, re, sys
    SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
    import _scratch, _instance
    tmp = _scratch.mkdtemp(prefix="retranslate-plain-"); T = pathlib.Path(tmp)
    toml = _instance.apply(_instance.base_toml())
    for key, val in (("store", f"{tmp}/store"), ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets")):
        toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
    (T / "stackshot.toml").write_text(toml, encoding="utf-8")
    os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_FLEET_DIR=f"{tmp}/fleet")
    for d in ("store", "state", "secrets"): (T / d).mkdir(parents=True)
    sys.path.insert(0, STACK)
    fails = []; ran = []
    def check(name, cond, got=None):
        ran.append(name)
        if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:900]}" if got is not None else ""))

    from stackshot.service import translate as tr
    from stackshot.tools import translate_retranslate_plain as R

    DIR = T / "state/translations/ko"; DIR.mkdir(parents=True)
    HEAD = "\uB450 Google Cloud \uC5F0\uB77D\uCC98\uC5D0\uC11C test-email \uD655\uC778\uC744 \uD558\uACE0"
    PLAIN = [HEAD + " \uBCF8 \uB0B4\uC6A9\uC744 \uC801\uC5B4 \uC918", HEAD + " \uC54C\uB824 \uC918", "\uD45C\uC2DC\uB418\uC9C0 \uC54A\uB3C4\uB85D \uD55C\uB2E4", "\uC0DD\uAC01\uC774 \uB4E0\uB2E4"]
    POLITE = [HEAD + " \uBCF8 \uB0B4\uC6A9\uC744 \uC801\uC5B4 \uC8FC\uC138\uC694", "\uB2E4\uC74C \uB2E8\uACC4\uB85C \uC774\uB3D9\uD569\uB2C8\uB2E4", "Gmail \uB85C\uADF8\uC778 \uD398\uC774\uC9C0", "\uACB0\uACFC:"]
    def k(s): return tr.key(s)
    def write(gid, strings, tries=None, parked=None):
        d = {"strings": strings, "tries": tries or {}}
        if parked: d["parked"] = parked
        (DIR / f"{gid}.json").write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")
    def load(gid): return json.loads((DIR / f"{gid}.json").read_text(encoding="utf-8"))
    def run(*argv):
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            try: rc = R.main(list(argv))
            except SystemExit as e: rc = e.code if isinstance(e.code, int) else 1
        return rc, out.getvalue()

    mixed = {k(f"p{i}"): s for i, s in enumerate(PLAIN)} | {k(f"q{i}"): s for i, s in enumerate(POLITE)}
    write("a1", mixed, tries={k("p0"): 2, k("q0"): 1}, parked={k("p1"): {"rounds": 1, "retry_at": 1.0}})
    write("a2", {k("r0"): POLITE[0]})
    write("canvas-3", {k("c0"): PLAIN[0]})
    (DIR / "changed").touch(); (DIR / "cache.lock").touch()
    snap = {p.name: p.read_bytes() for p in DIR.iterdir()}

    # ---- 1. a dry run writes nothing and lists the plain strings
    rc, out = run()
    check("1: dry run exits 0", rc == 0, (rc, out))
    check("1: dry run leaves every file's bytes as they were", {p.name: p.read_bytes() for p in DIR.iterdir()} == snap)
    check("1: dry run lists each plain string once and the totals", out.count("a1  ") == 4 and "plain strings: 4   dropped: 0" in out and "dry run" in out and "--apply" in out, out)
    check("1: it lists no polite string, no other item and no canvas", not re.search(r"(?m)^(a2|canvas-3)  ", out), out)

    # ---- 2. apply drops only the plain strings
    rc, out = run("--apply")
    a1 = load("a1")
    check("2: apply exits 0 and reads back", rc == 0 and "dropped: 4" in out and "read-back: no plain string is cached" in out, (rc, out))
    check("2: the polite strings and noun fragments stay", a1["strings"] == {k(f"q{i}"): s for i, s in enumerate(POLITE)}, a1)
    check("2: a dropped string's tries and parked mark go with it, another string's tries stay", a1["tries"] == {k("q0"): 1} and "parked" not in a1, a1)
    check("2: another item's cache is as it was", (DIR / "a2.json").read_bytes() == snap["a2.json"])
    check("2: a canvas's cache is as it was", (DIR / "canvas-3.json").read_bytes() == snap["canvas-3.json"])
    check("2: the translator now sees the dropped strings as missing", all(k(f"p{i}") not in tr.cached("a1") for i in range(4)) and k("q0") in tr.cached("a1"))

    # ---- 3. a second run changes nothing
    after = {p.name: p.read_bytes() for p in DIR.iterdir() if p.name != "changed"}
    for argv in ((), ("--apply",)):
        rc, out = run(*argv)
        check(f"3: run {argv or 'dry'} again: exit 0, nothing to do", rc == 0 and "nothing to do" in out, (rc, out))
    check("3: ... and no file changed", {p.name: p.read_bytes() for p in DIR.iterdir() if p.name != "changed"} == after)

    # ---- 4. an empty or missing cache folder is nothing to do; a file that cannot be written exits 1
    write("a5", {k("p0"): PLAIN[0]})
    os.chmod(DIR / "a5.json", 0o444); os.chmod(DIR, 0o555)
    try:
        rc, out = run("--apply")
    finally:
        os.chmod(DIR, 0o755); os.chmod(DIR / "a5.json", 0o644)
    check("4: a cache that cannot be written exits 1 and says which", rc == 1 and "a5" in out and "cannot be written" in out or os.geteuid() == 0, (rc, out))
    check("4: ... and the string is still there", k("p0") in load("a5")["strings"])

    # ---- 5. a missing cache folder and a missing config are said plainly, with a nonzero exit and no traceback
    away = DIR.with_name("ko-away"); DIR.rename(away)
    try:
        rc, out = run()
    finally:
        away.rename(DIR)
    check("5: a missing cache folder says so and exits 1", rc == 1 and "cache folder was not found" in out and "Traceback" not in out, (rc, out))
    import subprocess
    env = dict(os.environ, STACKSHOT_CONFIG=f"{tmp}/no-such-config.toml")
    r = subprocess.run([sys.executable, os.path.join(STACK, "stackshot/tools/translate_retranslate_plain.py")], env=env, capture_output=True, text=True, timeout=120)
    check("5: a missing config file says so and exits nonzero, with no traceback", r.returncode == 1 and "config cannot be read" in r.stdout and "no-such-config" in r.stdout and "Traceback" not in r.stdout + r.stderr, (r.returncode, r.stdout, r.stderr))

    # ---- 6. the tool and the translator agree: what the tool drops is what restore rejects, and what the tool keeps restore takes (this goes red when restore stops calling the check)
    SRC = "Do the test-email check on your two Google Cloud contacts and write back what you see"
    def verdict(ko):
        try:
            tr.prepare(SRC).restore("1| " + ko)
        except tr.Rejected as e:
            return str(e)
        return ""
    check("6: every string the tool drops is rejected by restore as plain register", all(verdict(x) == "plain register" for x in PLAIN), [verdict(x) for x in PLAIN])
    check("6: every string the tool keeps is taken by restore", all(verdict(x) == "" for x in POLITE), [verdict(x) for x in POLITE])

    if fails:
        print(f"\n{len(fails)} of {len(ran)} failed"); sys.exit(1)
    print(f"all passed ({len(ran)})")


def part_translate_whole_item():
    """Scenario test for a Korean item that is whole or not at all, and for the line a decision leaves in the steps (translate.held, ui/item_words.py, render_home.pick_step): a scratch store, the server in-process,
the translator with a fake model that puts two Hangul syllables before every line, no network.

  1  an open decision whose options are not stored yet (the translator stores one string at a time) is served in English as a whole: the item page, the side panel and the client's read carry no Korean, not even the ask
  2  once every string the panel shows is stored, the same reads are in Korean
  3  a finished step of a decision reads as the step and the picked option's Korean label, never as the label put into Korean on its own
  4  the decided row reads the same way, and in English both are as they were

    tests/run-suite korean_text  -> exit 0 / 1"""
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


def part_translation_names_report():
    """Scenario test for tools/translation_names_report.py: the read-only list of person-name candidates of open items and what their Korean text holds for each.

  1  a name that is gone from the Korean text is listed first, with its Korean sentence, and `latin_in_korean` false; a name that stays is listed with it true
  2  not names: sentence-start words, product words, a word of the glossary file, code, links, a closed item, a test item
  3  the names file's entry is marked `mapped`
  4  --json and the text form, --max caps the rows, the counts; a board that cannot be read does not stop the others; exit 0 always, nothing is written

    tests/run-suite korean_text  -> exit 0 / 1"""
    import contextlib, io, json, os, pathlib, re, sys

    SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
    import _scratch, _instance
    sys.path.insert(0, STACK)
    tmp = _scratch.mkdtemp(prefix="names-report-"); T = pathlib.Path(tmp)

    toml = _instance.apply(_instance.base_toml())
    for key, val in (("store", f"{tmp}/store"), ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets")):
        toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
    (T / "stackshot.toml").write_text(toml, encoding="utf-8")
    os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_FLEET_DIR=f"{tmp}/fleet")
    for d in ("store/a", "state/translations/ko", "secrets", "boards/broken"): (T / d).mkdir(parents=True)
    (T / "boards/broken/stackshot.toml").write_text("not = [toml", encoding="utf-8")

    from stackshot.core import config as cfg                     # noqa: E402
    from stackshot.service import translate as tr                # noqa: E402
    from stackshot.tools import translation_names_report as rep  # noqa: E402

    FAILS = []


    def check(name, ok, got=None):
        print(("ok   " if ok else "FAIL ") + name + ("" if ok else f"   got: {got!r}"))
        if not ok:
            FAILS.append(name)


    ALEX_KO = chr(0xC54C) + chr(0xB809) + chr(0xC2A4)
    GUESS_KO = chr(0xC568) + chr(0xB9AD) + chr(0xC2A4)
    SAM_KO_REST = chr(0xB2D8) + chr(0xC744)                      # filler Korean words around the names
    KO = chr(0xBC88) + chr(0xC5ED)
    GLOSS = T / "glossary.json"
    NAMES = T / "names.json"
    GLOSS.write_text(json.dumps({"avoid": [{"word": "Dispatcher", "hook": True, "regex": "Dispatcher", "use": ["Router"]}]}), encoding="utf-8")
    NAMES.write_text(json.dumps({"Alex Example": ALEX_KO}), encoding="utf-8")
    cfg.CFG["glossary"] = {"terms": str(GLOSS)}
    cfg.CFG["translate"] = {"names_file": str(NAMES)}
    cfg.CFG["board_create"] = {"boards_dir": str(T / "boards")}


    def put(n, subject, description="", status="open", test=False):
        meta = {"test": True} if test else {}
        (T / "store/a" / f"{n}.json").write_text(json.dumps({"id": str(n), "subject": subject, "description": description, "status": status, "metadata": meta}), encoding="utf-8")


    def korean(n, pairs):
        (T / "state/translations/ko" / f"a{n}.json").write_text(json.dumps({"strings": {tr.key(s): k for s, k in pairs}, "tries": {}}, ensure_ascii=False), encoding="utf-8")


    S1 = "Alex Example asked Sam Sample to review the draft today."
    S2 = "Please check Slack and the Dispatcher with Lee Person about `Hidden Name` and https://example.com/Some/Path now."
    put(1, S1, S2)
    korean(1, [(S1, f"{KO} {GUESS_KO} {KO} Sam Sample {KO}."), (S2, f"{KO} Lee Person {KO}.")])
    put(2, "Closed Person fixed the sample bug quickly in the code.", status="completed")
    korean(2, [("Closed Person fixed the sample bug quickly in the code.", KO)])
    put(3, "Test Person only exists for a test of the store, nothing more.", test=True)
    put(4, "Pat Nothing has no Korean text stored for this one item yet.")

    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        rc = rep.main(["--json"])
    res = json.loads(out.getvalue())
    rows = res["rows"]
    names = [r["name"] for r in rows]
    check("report: exit 0, one JSON object with counts and rows", rc == 0 and set(res) == {"counts", "rows"}, res)
    check("report: the candidates are the person names of the open item with Korean text", sorted(names) == ["Alex Example", "Lee Person", "Sam Sample"], names)
    by = {r["name"]: r for r in rows}
    check("report: a name gone from the Korean text is listed first, with latin_in_korean false and the Korean sentence", rows[0]["name"] == "Alex Example" and rows[0]["latin_in_korean"] is False and GUESS_KO in rows[0]["korean"], rows[:1])
    check("report: a name that stays in the Korean text says so", by["Sam Sample"]["latin_in_korean"] is True and by["Lee Person"]["latin_in_korean"] is True)
    check("report: the mapped name is marked", by["Alex Example"]["mapped"] is True and by["Sam Sample"]["mapped"] is False)
    check("report: sentence-start words, product words, glossary words, code and links are no names; a closed, a test and an untranslated item add nothing",
          not any(w in " ".join(names) for w in ("Please", "Slack", "Dispatcher", "Hidden", "Some", "Closed", "Test", "Pat")), names)
    c = res["counts"]
    check("report: the counts", c["open_items"] == 2 and c["items_with_korean"] == 1 and c["candidates"] == 3 and c["latin_missing_in_korean"] == 1 and c["shown"] == 3 and c["boards"] == 1 and c["boards_unreadable"] == 1, c)
    check("report: the row says the item, the subject and the English sentence", by["Alex Example"]["item"] == "a1" and by["Alex Example"]["board"] == "main" and by["Alex Example"]["subject"] == S1 and by["Alex Example"]["english"] == S1, by["Alex Example"])

    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        rc = rep.main(["--max", "1"])
    text = out.getvalue()
    check("report: --max caps the rows, the counts still say how many there were, and the text form names the row", rc == 0 and text.count("  name: ") == 1 and "candidates=3" in text and "shown=1" in text and "latin still in the Korean: NO" in text, text)

    before = sorted((str(p), p.read_bytes()) for p in T.rglob("*.json") if "boards" not in str(p))
    with contextlib.redirect_stdout(io.StringIO()):
        rep.main([])
    check("report: read only, nothing written", before == sorted((str(p), p.read_bytes()) for p in T.rglob("*.json") if "boards" not in str(p)))

    cfg.CFG["paths"] = {}
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        rc = rep.main([])
    check("report: a config it cannot use still exits 0, with one line", rc == 0 and out.getvalue().startswith("translation_names_report: cannot run"), out.getvalue())

    print(f"{len(FAILS)} failed" if FAILS else "all passed")
    sys.exit(1 if FAILS else 0)


def part_client_ko():
    """Scenario test for the client API's item text in Korean (`locale=ko`; service/client_words.py): a scratch store, translations written straight into the cache folder, no network, no model.

Items: one with a Korean stored for every field the two reads carry (an open request in progress with a work line, a closed request with its outcome, a decision with its ask, brief and step) and one with none.

  1  `requests`: locale=ko gives each field of the stored item in Korean (title, work line, outcome) and the item with none in English; en, empty and absent give the same bytes, which are the bytes
     of a board that has no translation at all
  2  `items/{key}`: title, ask, step, brief and description in Korean where stored, English where not, and the fields that are no text of the item (key, state, mover, needs, canvases, updated) unchanged
  3  `your-move` and `items?key=` and `involved?key=`: subject, ask and next in Korean where stored, English where not, everything else unchanged; en and absent are byte-identical to a board with no translation
  4  a value other than en or ko is refused (400) on every read that takes the parameter, and a Korean for another item's text is never used

    tests/run-suite korean_text  -> exit 0 / 1"""
    import json, os, pathlib, re, shutil, sys, time

    SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
    import _scratch, _instance
    sys.path.insert(0, STACK)
    tmp = _scratch.mkdtemp(prefix="clientko-"); T = pathlib.Path(tmp)

    toml = _instance.apply(_instance.base_toml(), owner=True)
    for key, val in (("store", f"{tmp}/store"), ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"), ("repo", tmp), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain")):
        toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
    (T / "stackshot.toml").write_text(toml, encoding="utf-8")
    os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off", STACKSHOT_FLEET_DIR=f"{tmp}/fleet"); os.environ.pop("STACKSHOT_URL", None)
    for d in ("store/a", "state", "secrets", "fleet", "brain/projects"): (T / d).mkdir(parents=True)
    (T / "store/next-id").write_text("900"); (T / "store/anchors.json").write_text("{}")

    from stackshot.web import server  # noqa: E402,F401  (installs the hooks the reads go through, as the real server does at its import)
    from stackshot.service import client_reads as cr  # noqa: E402
    from stackshot.service import request_item as ri  # noqa: E402
    from stackshot.service import translate as tr  # noqa: E402
    from stackshot.web import client_item as ci  # noqa: E402

    FAILS = []


    def check(name, ok, got=None):
        print(("ok   " if ok else "FAIL ") + name + ("" if ok else f"   got: {str(got)[:700]}"))
        if not ok:
            FAILS.append(name)


    # plain Korean sentences, written as escapes
    K_TITLE = "\ubcf4\uace0\uc11c \uc791\uc131 \uc694\uccad"
    K_WORK = "\ucd08\uc548\uc774 \uc808\ubc18\ucbe4 \ub05d\ub0ac\uc2b5\ub2c8\ub2e4"
    K_OUT = "\ubcf4\uace0\uc11c\ub97c \ubaa8\ub450 \uc804\ub2ec\ud588\uc2b5\ub2c8\ub2e4"
    K_ASK = "\ubc30\ud3ec \ubc29\uc2dd\uc744 \uacb0\uc815\ud574 \uc8fc\uc138\uc694"
    K_STEP = "\ub2e4\uc74c \ub2e8\uacc4\ub97c \uac80\ud1a0\ud569\ub2c8\ub2e4"
    K_DESC = "\uc0c1\uc138 \uc124\uba85\uc740 \uc544\ub798\uc640 \uac19\uc2b5\ub2c8\ub2e4"
    K_BRIEF = "\ud575\uc2ec \ub0b4\uc6a9\uc744 \uc694\uc57d\ud569\ub2c8\ub2e4"
    HANGUL = re.compile("[\uac00-\ud7a3]")

    now = time.time()
    REQ = {"by": "alpha-front", "asked_at": int(now) - 600, "message": "m-1", "to": "alpha-main", "hash": "h"}
    E = {  # the English each field is stored as
        "title1": "Write the quarterly report draft", "work1": "The first draft is half done", "step1": "write the report draft",
        "title2": "Send the report to the team", "out2": "The report went to every team member",
        "title3": "Check the report numbers", "work3": "Numbers are being compared",
        "title4": "Pick how the release goes out", "ask4": "Decide: ship today or wait for the next window", "step4": "alpha-main: review the two options",
        "desc4": "- The release is ready\n- Two ways to ship it\n- Done when it is out", "brief4": "Question: which way should the release go out",
        "title5": "Choose the color of the badge", "ask5": "Decide: blue or green for the badge",
    }


    def put(n, status, subject, **meta):
        rec = {"id": str(n), "subject": subject, "description": meta.pop("description", "- A thing\n- It lives here\n- Done when done"), "status": status,
               "updated": now - 60, "state_updated": now - 60, "confirmed": now - 60, "metadata": {"project": "projects/alpha", "owner": "alpha-main", **meta}}
        (T / f"store/a/{n}.json").write_text(json.dumps(rec, ensure_ascii=False), encoding="utf-8")


    def tagged(text, step):
        return {"steps": [{"text": step, "status": "open", "tag": {"text": text, "state": "in progress", "ts": now - 30}}], "next": step}


    put(1, "open", E["title1"], request=REQ, mover="alpha-main", **tagged(E["work1"], E["step1"]))
    put(2, "completed", E["title2"], request={**REQ, "message": "m-2", "hash": "h2"}, mover="alpha-main", outcome_text=E["out2"])
    put(3, "open", E["title3"], request={**REQ, "message": "m-3", "hash": "h3"}, mover="alpha-main", **tagged(E["work3"], "compare the report numbers"))
    put(4, "open", E["title4"], needs=["decision"], ask=E["ask4"], step=E["step4"], description=E["desc4"], brief=E["brief4"], then="alpha-main")
    put(5, "open", E["title5"], needs=["decision"], ask=E["ask5"], then="alpha-main")

    KO = {"a1": {E["title1"]: K_TITLE, E["work1"]: K_WORK}, "a2": {E["title2"]: K_TITLE + " 2", E["out2"]: K_OUT},
          "a4": {E["title4"]: K_TITLE + " 4", E["ask4"]: K_ASK, E["step4"]: K_STEP, E["desc4"]: K_DESC, E["brief4"]: K_BRIEF}}      # a3 and a5 have none


    def store_korean(on=True):
        d = T / "state/translations/ko"
        shutil.rmtree(T / "state/translations", ignore_errors=True)
        if not on:
            return
        d.mkdir(parents=True)
        for gid, strings in KO.items():
            (d / f"{gid}.json").write_text(json.dumps({"strings": {tr.key(s): ko for s, ko in strings.items()}, "tries": {}}, ensure_ascii=False), encoding="utf-8")


    def requests(**p):
        st, _ct, body = cr._client_get("requests", p)
        return st, body


    def rows_of(body):
        return {r["number"]: r for r in json.loads(body)["items"]}


    def get(what, **p):
        st, _ct, body = cr._client_get(what, p)
        return st, body


    # ---------------------------------------------------------------- 1  requests
    store_korean(False)
    st, plain = requests()
    check("requests: the board answers before any translation exists", st == 200 and len(rows_of(plain)) == 3 and rows_of(plain)[1]["title"] == E["title1"], plain)
    store_korean(True)
    r_absent, r_en, r_empty = requests()[1], requests(locale="en")[1], requests(locale="")[1]
    check("requests: absent, en and empty are the same bytes, and the bytes of a board with no translation", r_absent == r_en == r_empty == plain, (r_absent, plain))
    st, ko = requests(locale="ko")
    rows = rows_of(ko)
    check("requests: ko gives the stored Korean title and work line of the open item", st == 200 and rows[1]["title"] == K_TITLE and rows[1]["progress"] == K_WORK, rows.get(1))
    check("requests: ko gives the stored Korean title and outcome of the closed item", rows[2]["title"] == K_TITLE + " 2" and rows[2]["outcome"] == K_OUT and rows[2]["progress"] == "", rows.get(2))
    check("requests: the item with none stays English in each field", rows[3]["title"] == E["title3"] and rows[3]["progress"] == E["work3"], rows.get(3))
    base = rows_of(plain)
    same = lambda n: {k: v for k, v in rows[n].items() if k not in ("title", "progress", "outcome")} == {k: v for k, v in base[n].items() if k not in ("title", "progress", "outcome")}
    check("requests: no other field changes", all(same(n) for n in rows), rows)
    check("requests: the Korean answer carries Hangul where translated and none where not", bool(HANGUL.search(ko)) and not HANGUL.search(json.dumps(rows[3], ensure_ascii=False)))

    # ---------------------------------------------------------------- 2  items/{key}
    store_korean(False)
    _s, plain4 = ci.payload("a4")
    _s, plain5 = ci.payload("a5")
    store_korean(True)
    check("item: en and absent are the same as a board with no translation", ci.payload("a4") == (200, plain4) and ci.payload("a4", "en") == (200, plain4), ci.payload("a4", "en"))
    st, k4 = ci.payload("a4", "ko")
    check("item: title, ask, step, description and brief in Korean",
          st == 200 and (k4["title"], k4["ask"], k4["step"], k4["description"], k4["brief"]) == (K_TITLE + " 4", K_ASK, K_STEP, K_DESC, K_BRIEF), k4)
    check("item: the other fields are as they were", {k: v for k, v in k4.items() if k not in ("title", "ask", "step", "description", "brief")} == {k: v for k, v in plain4.items() if k not in ("title", "ask", "step", "description", "brief")}, k4)
    check("item: an item with no Korean stays English whole", ci.payload("a5", "ko") == (200, plain5), ci.payload("a5", "ko"))
    check("item: an unknown key is still a 404 in either language", ci.payload("a999", "ko")[0] == 404 and ci.payload("a999")[0] == 404)

    # ---------------------------------------------------------------- 3  the list reads
    store_korean(False)
    plain_ym, plain_inv, plain_it = get("your-move")[1], None, None
    store_korean(True)
    check("your-move: en, empty and absent are the bytes of a board with no translation", get("your-move")[1] == get("your-move", locale="en")[1] == get("your-move", locale="")[1] == plain_ym, get("your-move", locale="en")[1])
    st, body = get("your-move", locale="ko")
    ym = {r["shown"].split("#")[-1].lstrip("a"): r for r in json.loads(body)["items"]}
    check("your-move: subject and ask of the decision with Korean are Korean", st == 200 and ym["4"]["subject"] == K_TITLE + " 4" and ym["4"]["ask"] == K_ASK, ym.get("4"))
    check("your-move: the decision with none is English", ym["5"]["subject"] == E["title5"] and ym["5"]["ask"] == E["ask5"], ym.get("5"))
    check("your-move: the group heading and the other fields are as they were", json.loads(body)["group"] == json.loads(plain_ym)["group"] and {k: v for k, v in ym["4"].items() if k not in ("subject", "ask")} == {k: v for k, v in {r["shown"].split("#")[-1].lstrip("a"): r for r in json.loads(plain_ym)["items"]}["4"].items() if k not in ("subject", "ask")})

    # items?key= and involved?key= go through the one row rewriter, so a row of each shape is tried there as well as through the read
    rows_in = json.dumps({"items": [{"gid": "a1", "shown": "x#1", "subject": E["title1"], "next": E["step1"]}, {"gid": "a4", "shown": "x#4", "subject": E["title4"], "next": E["step4"], "held": False},
                                    {"gid": "a3", "shown": "x#3", "subject": E["title3"], "next": "compare the report numbers"}]}, ensure_ascii=False)
    from stackshot.service import client_words as cw  # noqa: E402
    out = json.loads(cw.localize_rows(rows_in, cw.Words("ko"), ("next",)))["items"]
    check("items rows: subject and next in Korean where stored, English where not", (out[1]["subject"], out[1]["next"]) == (K_TITLE + " 4", K_STEP) and out[2]["subject"] == E["title3"] and out[2]["next"] == "compare the report numbers" and out[0]["subject"] == K_TITLE, out)
    check("items rows: a row with another key is left as it is, and en rewrites nothing", out[1]["held"] is False and cw.localize_rows(rows_in, cw.Words("en"), ("next",)) == rows_in)
    involved_row = json.dumps({"items": [{"shown": "a4", "subject": E["title4"], "mover": "alpha-main"}]}, ensure_ascii=False)
    check("involved rows: found by shown, subject in Korean", json.loads(cw.localize_rows(involved_row, cw.Words("ko"), ()))["items"][0]["subject"] == K_TITLE + " 4", cw.localize_rows(involved_row, cw.Words("ko"), ()))
    st, body = get("items", key="alpha-main", locale="ko")
    check("items?key=: the read accepts locale=ko", st == 200 and "items" in json.loads(body), (st, body))
    st, body = get("involved", key="alpha-main", locale="ko")
    check("involved?key=: the read accepts locale=ko", st == 200 and "items" in json.loads(body), (st, body))
    store_korean(False)
    check("items?key= and involved?key=: en equals absent", get("items", key="alpha-main")[1] == get("items", key="alpha-main", locale="en")[1] and get("involved", key="alpha-main")[1] == get("involved", key="alpha-main", locale="en")[1])
    store_korean(True)

    # ---------------------------------------------------------------- 4  refusals, and no mixing
    for what, p in (("requests", {}), ("your-move", {}), ("items", {"key": "alpha-main"}), ("involved", {"key": "alpha-main"})):
        st, body = get(what, locale="fr", **p)
        check(f"{what}: another locale is refused", st == 400 and "locale" in body, (st, body))
    check("the other reads do not read the parameter", get("whoami-none", locale="fr")[0] == 404)
    w = cw.Words("ko")
    check("no mixing: the Korean of one item is not given for the same words of another", w("a3", E["title1"]) == E["title1"] and w("a1", E["title1"]) == K_TITLE and cw.Words("en")("a1", E["title1"]) == E["title1"])

    print(f"{len(FAILS)} failed" if FAILS else "all passed")
    sys.exit(1 if FAILS else 0)


def part_korean_reads():
    """Scenario test for the item text that the client API's For you, holds, answer and search reads give a Korean reader (`locale=ko`; service/client_words.py) and that the board's For you list shows one: a scratch store,
translations written straight into the cache folder, no network, no model.

  1  `for-you`: the item's own words inside a row's line (its title, an ask) in Korean where stored, English where not; the words around them, the ids and every other field as they were; en, empty and absent are the
     same bytes as a board with no translation; a row with no item is left alone; another value is 400
  2  `holds`: the item's title in each line in Korean where stored; en and absent unchanged; another value is 400
  3  `answer`: the text and the step an answer quotes in Korean where stored; the kind, the option's label (what a script matches), the time unchanged; another value is 400
  4  `search`: subject and line in Korean where stored, the matching and the order as they were; an item with none stays English; another value is 400
  5  the board's For you list in a Korean page shows the same words, and in an English page the stored line

    tests/run-suite korean_text  -> exit 0 / 1"""
    import json, os, pathlib, re, shutil, sys, time

    SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
    import _scratch, _instance
    sys.path.insert(0, STACK)
    tmp = _scratch.mkdtemp(prefix="koreanreads-"); T = pathlib.Path(tmp)

    toml = _instance.apply(_instance.base_toml(), owner=True)
    for key, val in (("store", f"{tmp}/store"), ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"), ("repo", tmp), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain")):
        toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
    (T / "stackshot.toml").write_text(toml, encoding="utf-8")
    os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off", STACKSHOT_FLEET_DIR=f"{tmp}/fleet"); os.environ.pop("STACKSHOT_URL", None)
    for d in ("store/a", "state", "secrets", "fleet", "brain/projects"): (T / d).mkdir(parents=True)
    (T / "store/next-id").write_text("900"); (T / "store/anchors.json").write_text("{}")

    from stackshot.web import server  # noqa: E402,F401  (installs the hooks the reads go through, as the real server does at its import)
    from stackshot.github import ghsync as gh  # noqa: E402
    from stackshot.service import client_reads as cr  # noqa: E402
    from stackshot.service import foryou as fy  # noqa: E402
    from stackshot.service import translate as tr  # noqa: E402
    from stackshot.web import client_search as cs  # noqa: E402
    from stackshot.web import i18n  # noqa: E402
    from stackshot.web.tools import notes  # noqa: E402

    FAILS = []


    def check(name, ok, got=None):
        print(("ok   " if ok else "FAIL ") + name + ("" if ok else f"   got: {str(got)[:700]}"))
        if not ok:
            FAILS.append(name)


    def ko(n):      # a Korean text built from code points, so that no file holds Hangul
        return "".join(chr(0xAC00 + (n * 37 + i * 91) % 11000) for i in range(6)) + " " + "".join(chr(0xAC00 + (n * 53 + i * 17) % 11000) for i in range(4))


    now = time.time()
    E = {"title4": "Pick how the release goes out", "ask4": "Decide: ship today or wait for the next window", "step4": "review the two options",
         "title5": "Choose the color of the badge", "ask5": "Decide: blue or green for the badge",
         "desc4": "The release is ready\nTwo ways to ship it\nDone when it is out", "said4": "Ship it today please", "said5": "Use the blue one",
         "title6": "Fix", "title7": "Done", "title8": "Run"}      # short titles: under 12 characters, so the translator is never asked for them but its cache can hold them
    K = {k: ko(i) for i, k in enumerate(E)}
    K["desc4"] = "\n".join(ko(40 + i) for i in range(3))
    HANGUL = re.compile("[\uac00-\ud7a3]")


    def put(n, subject, **meta):
        rec = {"id": str(n), "subject": subject, "description": meta.pop("description", "A thing\nIt lives here\nDone when done"), "status": "open",
               "updated": now - 60, "state_updated": now - 60, "confirmed": now - 60, "metadata": {"project": "projects/alpha", "owner": "alpha-main", **meta}}
        (T / f"store/a/{n}.json").write_text(json.dumps(rec, ensure_ascii=False), encoding="utf-8")


    put(4, E["title4"], needs=["decision"], ask=E["ask4"], step=E["step4"], description=E["desc4"], then="alpha-main",
        answers=[{"ts": now - 30, "kind": "decision", "choice": "A", "text": E["said4"], "step": E["step4"], "via": "board"}])
    put(6, E["title6"]); put(7, E["title7"]); put(8, E["title8"])
    LONG_EN = "Lead " + "filler words " * 30 + "zebra crossing ahead"      # the matching word sits far into a line that the search cuts to a window
    LONG_KO = ko(60) + " " + ko(61) * 30 + " zebra " + ko(62)
    DESC9 = "First\n" + LONG_EN
    put(9, "Crossing", description=DESC9)
    put(5, E["title5"], needs=["decision"], ask=E["ask5"], then="alpha-main", answers=[{"ts": now - 20, "kind": "decision", "choice": "B", "text": E["said5"], "via": "board"}])

    KO = {"a4": {E["title4"]: K["title4"], E["ask4"]: K["ask4"], E["step4"]: K["step4"], E["desc4"]: K["desc4"], E["said4"]: K["said4"]},      # a5 has none
          "a6": {E["title6"]: K["title6"]}, "a7": {E["title7"]: K["title7"]}, "a8": {E["title8"]: K["title8"]},
          "a9": {DESC9: ko(59) + "\n" + LONG_KO}}


    def store_korean(on=True):
        shutil.rmtree(T / "state/translations", ignore_errors=True)
        if not on:
            return
        d = T / "state/translations/ko"
        d.mkdir(parents=True)
        for gid, strings in KO.items():
            (d / f"{gid}.json").write_text(json.dumps({"strings": {tr.key(s): v for s, v in strings.items()}, "tries": {}}, ensure_ascii=False), encoding="utf-8")


    def get(what, **p):
        st, _ct, body = cr._client_get(what, p)
        return st, body


    # ---------------------------------------------------------------- 1  for-you
    fy.add(key="k1", kind="closed", gid="a4", item=gh.shown("a4"), what=f"closed by alpha-main (done): {E['title4']}", ts=now - 50)
    fy.add(key="k2", kind="decision", gid="a4", item=gh.shown("a4"), what="needs your decision: " + E["ask4"], ts=now - 40)
    fy.add(key="k3", kind="decision", gid="a5", item=gh.shown("a5"), what="needs your decision: " + E["ask5"], ts=now - 30)
    fy.add(key="k4", kind="due", what="something with no item at all", ts=now - 20)
    store_korean(False)
    _s, plain = get("for-you")
    store_korean(True)
    check("for-you: en, empty and absent are the bytes of a board with no translation", get("for-you")[1] == get("for-you", locale="en")[1] == get("for-you", locale="")[1] == plain, get("for-you", locale="en")[1])
    st, body = get("for-you", locale="ko")
    rows = {r["id"]: r for r in json.loads(body)["rows"]}
    base = {r["id"]: r for r in json.loads(plain)["rows"]}
    by_kind = {r["kind"] + ":" + r["item"]: r for r in rows.values()}
    closed = by_kind["closed:" + gh.shown("a4")]
    check("for-you: the title inside the line is Korean and the words around it stay", st == 200 and closed["what"] == f"closed by alpha-main (done): {K['title4']}", closed)
    check("for-you: the ask inside the line is Korean", by_kind["decision:" + gh.shown("a4")]["what"] == "needs your decision: " + K["ask4"], by_kind)
    check("for-you: an item with none stays English", by_kind["decision:" + gh.shown("a5")]["what"] == "needs your decision: " + E["ask5"], by_kind)
    check("for-you: a row with no item is left alone", rows[max(rows)]["what"] == "something with no item at all" or any(r["what"] == "something with no item at all" for r in rows.values()), rows)
    check("for-you: no other field changes", all({k: v for k, v in rows[i].items() if k != "what"} == {k: v for k, v in base[i].items() if k != "what"} for i in rows), rows)
    st, body = get("for-you", locale="fr")
    check("for-you: another locale is refused", st == 400 and "locale" in body, (st, body))

    # a short title is swapped where the line shows the title, never inside the words the server wrote around it
    fy.add(key="k6", kind="closed", gid="a6", item=gh.shown("a6"), what=f"closed by Fixer-main (done): {E['title6']}", ts=now - 10)
    fy.add(key="k7", kind="closed", gid="a7", item=gh.shown("a7"), what=f"closed by alpha-main (done): {E['title7']} \u2014 {E['title7']} by hand", ts=now - 9)
    fy.add(key="k8", kind="reopened", gid="a8", item=gh.shown("a8"), what=f"reopened by Runner-main: {E['title8']}", ts=now - 8)
    rows_ko = {r["item"]: r["what"] for r in json.loads(get("for-you", locale="ko")[1])["rows"]}
    check("for-you: a short title is Korean where the line shows it, not inside the word of the server's own text", rows_ko[gh.shown("a6")] == f"closed by Fixer-main (done): {K['title6']}", rows_ko)
    check("for-you: a title that the line says twice is swapped where it is the title only", rows_ko[gh.shown("a7")] == f"closed by alpha-main (done): {K['title7']} \u2014 {E['title7']} by hand", rows_ko)
    check("for-you: a short title after the words of the reopen line", rows_ko[gh.shown("a8")] == f"reopened by Runner-main: {K['title8']}", rows_ko)

    # ---------------------------------------------------------------- 2  holds
    notes._holds_unexplained = lambda: [{"gid": "a4", "owner": "alpha-main", "wake": "", "by": "", "at": 0, "subject": "alpha \u00b7 " + E["title4"]},
                                        {"gid": "a5", "owner": "alpha-main", "wake": "", "by": "", "at": 0, "subject": E["title5"]}]
    store_korean(False)
    _s, plain_h = get("holds")
    store_korean(True)
    check("holds: en and absent are the bytes of a board with no translation", get("holds")[1] == get("holds", locale="en")[1] == plain_h and E["title4"] in plain_h, plain_h)
    st, body = get("holds", locale="ko")
    lines = body.splitlines()
    check("holds: the title is Korean where stored, the group before it and the rest of the line stay", st == 200 and lines[1].endswith("alpha \u00b7 " + K["title4"]) and lines[1].startswith(gh.shown("a4") + " \u00b7 mover alpha-main"), lines)
    check("holds: an item with none stays English", lines[2].endswith(E["title5"]), lines)
    check("holds: another locale is refused", get("holds", locale="fr")[0] == 400)

    # ---------------------------------------------------------------- 3  answer
    store_korean(False)
    _s, plain_a = get("answer", key="a4")
    store_korean(True)
    check("answer: en and absent are the bytes of a board with no translation", get("answer", key="a4")[1] == get("answer", key="a4", locale="en")[1] == plain_a and E["said4"] in plain_a, plain_a)
    st, body = get("answer", key="a4", locale="ko")
    kind, choice, text = body.rstrip("\n").split("\t")[:3]
    check("answer: the text is Korean, the kind and the option's label are as stored", st == 200 and (kind, choice, text) == ("decision", "A", K["said4"]), body)
    check("answer: the time field is as it was", body.rstrip("\n").split("\t")[3:] == plain_a.rstrip("\n").split("\t")[3:], body)
    check("answer: an item with none stays English", get("answer", key="a5", locale="ko")[1] == get("answer", key="a5")[1] and E["said5"] in get("answer", key="a5", locale="ko")[1])
    check("answer: another locale is refused, an unknown key is still 404", get("answer", key="a4", locale="fr")[0] == 400 and get("answer", key="a999", locale="ko")[0] == 404)

    # ---------------------------------------------------------------- 4  search
    store_korean(False)
    _s, plain_s = cs.payload({"q": "ship"})
    store_korean(True)
    check("search: en, empty and absent are the answer of a board with no translation", cs.payload({"q": "ship"}) == cs.payload({"q": "ship", "locale": "en"}) == cs.payload({"q": "ship", "locale": ""}) == (200, plain_s) and plain_s["total"] == 1, plain_s)
    st, ks = cs.payload({"q": "ship", "locale": "ko"})
    hit = ks["items"][0] if st == 200 and ks["items"] else {}
    check("search: the subject and the matching line are Korean", hit.get("subject") == K["title4"] and hit.get("line") == K["desc4"].splitlines()[1], ks)
    check("search: the matching, the count and the other fields are as they were", st == 200 and ks["total"] == plain_s["total"] and ks["query"] == plain_s["query"] and {k: v for k, v in hit.items() if k not in ("subject", "line")} == {k: v for k, v in plain_s["items"][0].items() if k not in ("subject", "line")}, ks)
    st, k2 = cs.payload({"q": "badge", "locale": "ko"})
    check("search: an item with none stays English", st == 200 and k2["items"][0]["subject"] == E["title5"] and k2["items"][0]["line"] == cs.payload({"q": "badge"})[1]["items"][0]["line"], k2)
    st, kz = cs.payload({"q": "zebra", "locale": "ko"})
    check("search: the Korean line is cut around the word that matched, as the English one is", st == 200 and kz["items"] and "zebra" in kz["items"][0]["line"] and kz["items"][0]["line"].startswith("\u2026"), kz)
    st, subj_only = cs.payload({"q": "release", "locale": "ko"})
    check("search: a match in the subject alone gives the Korean subject as the line, or a Korean line", st == 200 and HANGUL.search(subj_only["items"][0]["line"]) is not None, subj_only)
    st, body = cs.payload({"q": "ship", "locale": "fr"})
    check("search: another locale is refused", st == 400 and "locale" in str(body), (st, body))

    # ---------------------------------------------------------------- 5  the board's For you list
    from stackshot.web.ui import render as _rmod  # noqa: E402
    board = _rmod.Board(str(T / "store"))
    with i18n.use("ko"):
        page_ko = board.for_you_html()
    page_en = board.for_you_html()
    check("board: a Korean page shows the Korean title inside the row's line", K["title4"] in page_ko and E["title4"] not in page_ko, page_ko[:600])
    check("board: an English page shows the line as stored", E["title4"] in page_en and not HANGUL.search(page_en), page_en[:600])

    shutil.rmtree(T / "state/translations", ignore_errors=True)
    print(f"{len(FAILS)} failed" if FAILS else "all passed")
    sys.exit(1 if FAILS else 0)


def part_page_korean():
    """Scenario test for Korean canvases and the fuller client item (service/page_nodes.py, service/translate.py `Translator.canvas`, web/routes/canvas.py, web/client_item.py): a scratch store, a fake model, no network.

  1  page_nodes: only text nodes are listed and replaced; tags, attributes, comments, script, style, pre, code and textarea come back byte for byte; a translation cannot open a tag
  2  the translator: one call for the text nodes of a page, none of them from pre, code or script; a second pass sends nothing; a revision sends only the words it changed; the title is translated
  3  the raw address: a Korean reader gets the Korean copy with the same tags, `?lang=en` and an English reader get the stored page, a page with no finished copy is English
  4  `GET /client/canvases/<n>`: locale=ko gives the Korean title and page, en and absent the English ones, another locale is refused
  5  `GET /client/items/<key>`: options, work, answers and timeline come in the locale asked, English where none is stored
  6  translation off: nothing is sent or written, and every read answers English with no error
  7  a sentence cut by inline tags is sent whole, and the Korean page carries each tag around the words the translation gives it

    tests/run-suite korean_text  -> exit 0 / 1"""
    import hashlib, json, os, pathlib, random, re, shutil, sys, time
    from decimal import Decimal

    SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
    import _scratch, _instance
    sys.path.insert(0, STACK)
    tmp = _scratch.mkdtemp(prefix="canvasko-"); T = pathlib.Path(tmp)

    toml = _instance.apply(_instance.base_toml(), owner=True)
    for key, val in (("store", f"{tmp}/store"), ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"), ("repo", tmp), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain")):
        toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
    (T / "stackshot.toml").write_text(toml, encoding="utf-8")
    os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off", STACKSHOT_FLEET_DIR=f"{tmp}/fleet"); os.environ.pop("STACKSHOT_URL", None)
    for d in ("store/a", "state/canvas", "secrets", "fleet/a", "brain/projects"): (T / d).mkdir(parents=True)
    (T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "testbox", "claude": "1.0.0"}))
    (T / "store/next-id").write_text("900"); (T / "store/anchors.json").write_text("{}")

    from stackshot.core import config as cfg  # noqa: E402
    from stackshot.fleet import client  # noqa: E402
    from stackshot.service import page_nodes as ct  # noqa: E402
    from stackshot.service import translate as tr  # noqa: E402
    from stackshot.service import translate_spend as spend  # noqa: E402
    from stackshot.web import client_item as ci  # noqa: E402
    from stackshot.web import server  # noqa: E402

    FAILS = []


    def check(name, ok, got=None):
        print(("ok   " if ok else "FAIL ") + name + ("" if ok else f"   got: {str(got)[:900]}"))
        if not ok:
            FAILS.append(name)


    KO = chr(0xBC88) + chr(0xC5ED)          # two Hangul syllables: what the fake model puts before every line it "translates"
    HANGUL = re.compile("[\uac00-\ud7a3]")
    LINE = re.compile(r"^(\d+)\| (.*)$")


    class Fake:
        def __init__(self):
            self.calls = []

        def __call__(self, system, user, max_tokens):
            self.calls.append(user)
            rows = [(int(m.group(1)), m.group(2)) for m in (LINE.match(x) for x in user.splitlines()) if m]
            return tr.Reply("\n".join(f"{n}| {KO} {t}" for n, t in rows), 100, 100, "end_turn")


    def translator(fake):
        return tr.Translator(fake, kind=spend.DAILY, cap=lambda: Decimal("5"), model_id="global.anthropic.claude-haiku-5-5")


    def turn(on):
        cfg.CFG = {k: v for k, v in cfg.CFG.items() if k != "translate"}
        if on:
            cfg.CFG["translate"] = {"enabled": True, "daily_cap_usd": 5}


    def canvas(n, title, pages, current=True):
        d = T / "state/canvas" / str(n); d.mkdir(parents=True, exist_ok=True)
        entries = []
        for i, data in enumerate(pages):
            sha = hashlib.sha256(data).hexdigest(); (d / f"{sha}.html").write_bytes(data)
            entries.append({"id": f"20261203T0{i}0000.000000Z", "sha256": sha, "bytes": len(data), "modified": time.time() - 100 + i, "session": "alpha-main"})
        cur = {k: entries[-1][k] for k in ("sha256", "bytes", "modified", "session")} if entries and current else None
        (d / "canvas.json").write_text(json.dumps({"schema": 1, "number": n, "title": title, "item": "a1", "current": cur, "versions": entries}))
        return entries[-1]["sha256"] if entries else ""


    def cache_of(gid):
        p = T / "state/translations/ko" / f"{gid}.json"
        return json.loads(p.read_text(encoding="utf-8")) if p.is_file() else {}


    # ---------------------------------------------------------------- 1  page_nodes
    SRC = ('<!doctype html><html><head><title>Release plan overview</title><style>.a::after{content:"Never touched"}</style>'
           '<script>var s = "Never touched either"; if (a<b && c>d) { go("Please keep this"); }</script></head>'
           '<body><!-- a comment that says hello there --><h1 title="A tooltip with words" data-x=\'single quoted words\'>The plan for the quarter</h1>'
           '<p>Fish &amp; chips are <b>cheap enough</b> today.</p><pre>Keep this preformatted block</pre>'
           '<p>Run <code>make check --full</code> before you merge</p><textarea>Type some notes here</textarea>'
           '<a href="https://example.com/some/long/path">Read the full document</a><p>   </p><p>\u00a0</p></body></html>')
    got = ct.nodes(SRC)
    check("page_nodes: the text nodes, each once, in order", got == ["Release plan overview", "The plan for the quarter", "Fish & chips are", "cheap enough", "today.", "Run", "before you merge", "Read the full document"], got)
    kept = ("Never touched", "Never touched either", "Please keep this", "a comment that says hello there", "A tooltip with words", "single quoted words", "Keep this preformatted block", "make check --full", "Type some notes here", "https://example.com/some/long/path")
    check("page_nodes: no style, script, comment, attribute, pre, code or textarea text is a node", not any(k in n for n in got for k in kept), got)
    out = ct.localize(SRC, lambda s: s.upper())
    check("page_nodes: the tags and what they hold are the same list", re.findall(r"<[^>]*>", out) == re.findall(r"<[^>]*>", SRC), out)
    check("page_nodes: every kept text is still there, byte for byte", all(k in out for k in kept) and "<style>.a::after{content:\"Never touched\"}</style>" in out, out)
    check("page_nodes: the nodes are replaced, their white space kept", "<h1 title=\"A tooltip with words\" data-x='single quoted words'>THE PLAN FOR THE QUARTER</h1>" in out and "FISH &amp; CHIPS ARE <b>CHEAP ENOUGH</b> TODAY." in out, out)
    check("page_nodes: a page with nothing to replace comes back identical", ct.localize(SRC, lambda s: None) == SRC)
    bad = ct.localize("<p>Some words</p>", lambda s: "<script>alert(1)</script> & more")
    check("page_nodes: a translation is escaped, so it opens no tag", bad == "<p>&lt;script&gt;alert(1)&lt;/script&gt; &amp; more</p>", bad)
    check("page_nodes: an unclosed tag or script costs nothing and breaks nothing", ct.localize("<p>Some words <script>var a = 1;", lambda s: s.upper()) == "<p>SOME WORDS <script>var a = 1;" and ct.nodes("<p>x <b") == ["x <b"], ct.nodes("<p>x <b"))

    # the scan costs time in step with the page, not with its square (a page is user written, and a request thread or the translator thread reads it)
    OLD_TAG = re.compile(r"<!--.*?-->|<!\[CDATA\[.*?\]\]>|<[!?][^>]*>|</?[A-Za-z][^\s/>]*(?:\"[^\"]*\"|'[^']*'|[^>\"'])*>", re.S)   # the tag pattern as it was before the scan was made linear


    def old_nodes(text):
        """The text nodes as the first scan found them (tags by OLD_TAG, then the same raw and skipped elements), for the pages below."""
        raw, skip = {"script", "style", "textarea"}, {"pre", "code", "kbd", "samp", "svg", "math", "noscript", "template"}
        out, depth, at, pos = [], 0, 0, 0
        while True:
            m = OLD_TAG.search(text, pos)
            end = m.start() if m else len(text)
            if end > at and not depth and text[at:end].strip():
                out.append(text[at:end])
            if not m:
                return list(dict.fromkeys(c for c in (ct.collapse(x) for x in out) if c))
            tag = m.group(0); named = re.match(r"</?([A-Za-z][^\s/>]*)", tag); pos = at = m.end()
            if not named:
                continue
            name = named.group(1).lower(); closing = tag.startswith("</")
            if name in raw and not closing and not tag.endswith("/>"):
                close = re.compile(rf"</{re.escape(name)}(?![A-Za-z0-9])", re.I).search(text, pos); pos = at = close.start() if close else len(text)
            elif name in skip:
                depth = max(0, depth - 1) if closing else depth + (0 if tag.endswith("/>") else 1)


    NORMAL = [
        SRC,
        '<p title="a > b and c">Quoted greater than</p><a href=\'x>y\'>Single quoted</a><img alt="no > text" src="a.png"><p>After the image</p>',
        '<!-- <p>hidden words</p> --><p>Shown words</p><!--> odd comment <p>Next words</p><![CDATA[ not text ]]><?php echo "x" ?><!DOCTYPE html><p>Last words</p>',
        '<div><ul><li>One <b>bold <i>and italic</i></b> end</li><li>Two</li></ul><svg><text>Never listed</text></svg><p>Three</p></div><br/><p>Four<br>five</p>',
        '<script src="a.js"></script><p>Between scripts</p><style>p > a { color: red }</style><SCRIPT>if (a<b) x()</SCRIPT><p>Upper case tags</p><template><p>Skipped</p></template><p>Back again</p>',
        '<p>Unclosed words <b',
        '<p>Fish &amp; chips &lt;tag&gt;</p><p>  spaced \n out  </p><textarea>kept <b>as is</b></textarea><p>Tail words',
        '<a\nhref="x"\n  class=\'y\'>Multi line tag</a><input value="1 > 0" disabled><p>Done</p>',
    ]
    for i, page in enumerate(NORMAL):
        check(f"page_nodes: normal page {i + 1} gives the nodes it gave before the scan was linear", ct.nodes(page) == old_nodes(page), (ct.nodes(page), old_nodes(page)))
    check("page_nodes: the quoted greater-than page gives its words", ct.nodes(NORMAL[1]) == ["Quoted greater than", "Single quoted", "After the image"], ct.nodes(NORMAL[1]))
    check("page_nodes: comments, cdata and script bodies give no words", ct.nodes(NORMAL[2]) == ["Shown words", "odd comment", "Next words", "Last words"] and ct.nodes(NORMAL[4]) == ["Between scripts", "Upper case tags", "Back again"], (ct.nodes(NORMAL[2]), ct.nodes(NORMAL[4])))
    check("page_nodes: nested tags give each run of words", ct.nodes(NORMAL[3]) == ["One", "bold", "and italic", "end", "Two", "Three", "Four", "five"], ct.nodes(NORMAL[3]))
    check("page_nodes: a Korean copy is stitched back into a normal page the same way", ct.localize(NORMAL[3], lambda s: s.upper()) == "<div><ul><li>ONE <b>BOLD <i>AND ITALIC</i></b> END</li><li>TWO</li></ul><svg><text>Never listed</text></svg><p>THREE</p></div><br/><p>FOUR<br>FIVE</p>", ct.localize(NORMAL[3], lambda s: s.upper()))
    for label, unit, count, tail in (("unclosed div tags", "<div ", 20000, ""), ("unclosed tags with a quote", "<a '", 8000, '"'), ("unclosed tags, a word between", "<p x", 8000, " word "), ("unclosed comments", "<!--x>", 8000, ""), ("tag names that run on with no white space", "<a<a", 20000, ""), ("tag openers with nothing between", "<a", 100000, "")):
        page = "<p>Start words</p>" + unit * count + tail
        t0 = time.monotonic(); got = ct.nodes(page); seen = time.monotonic() - t0
        check(f"page_nodes: {count} {label} are scanned in under 2 seconds (took {seen:.2f}s)", seen < 2.0 and got[0] == "Start words", (seen, len(got)))

    # a quote, `=` or `<` inside a tag name: the first scan read the name back to the quote that closes the tag, and a page written so keeps its tags
    ODD = ['=<b=" word /">-->', '<a"=/<![CDATA[<![CDATA["&amp;<br/>></script><i word', ' word <br/><b\'\n\'</a> <a<</pre>', "<p--><p<!<?'<i \"</pre> '</style>", "><<p'\"<! word <!--'</p>", '<img"src="a b.png">Shown after', '<a"b c">Shown<b\'d>e\'>after']
    for i, page in enumerate(ODD):
        check(f"page_nodes: odd tag page {i + 1} gives the nodes it gave before the scan was linear", ct.nodes(page) == old_nodes(page), (ct.nodes(page), old_nodes(page)))
    check("page_nodes: a quote inside a tag name keeps the tag whole", ct.nodes(ODD[5]) == ["Shown after"] and ct.localize(ODD[5], lambda s: s.upper()) == '<img"src="a b.png">SHOWN AFTER', ct.localize(ODD[5], lambda s: s.upper()))
    rnd = random.Random(7); soup = ["<", "<a", "<p ", ">", '"', "'", "x", " ", "<!--", "-->", "<![CDATA[", "]]>", "<!", "<?", "/", "word ", "=", "</b>", "\n"]
    bad = [t for t in ("".join(rnd.choice(soup) for _ in range(rnd.randint(1, 14))) for _ in range(30000)) if ct.nodes(t) != old_nodes(t)]
    check(f"page_nodes: 30000 random pages of tag pieces give the nodes they gave before ({len(bad)} differ)", not bad, bad[:3])

    # ---------------------------------------------------------------- 2  the translator
    turn(True)
    P1 = ('<!doctype html><html><head><title>Quarterly report</title><style>body{color:red}</style><script>var note = "Do not translate this";</script></head>'
          '<body><h1>Quarterly report</h1><p>The team shipped the new board this week.</p><pre>Do not translate this block</pre>'
          '<p>Run <code>make check --full</code> before you merge.</p></body></html>').encode()
    sha1 = canvas(7, "Quarterly report for the team", [P1])
    fake = Fake(); t = translator(fake)
    done = t.canvas(7)
    sent = "\n".join(fake.calls)
    check("translator: a page is one call for its text nodes and one for its title", done is True and len(fake.calls) == 2, len(fake.calls))
    check("translator: no pre, code, script or style text is sent", not any(x in sent for x in ("Do not translate", "make check", "color:red")), sent)
    c = cache_of("canvas-7")
    check("translator: every node and the title are stored under their own hash, the page is marked done", all(tr.key(s) in c["strings"] for s in ("Quarterly report", "The team shipped the new board this week.", f"Run {chr(0x27E6)}=1{chr(0x27E7)} before you merge.", "Quarterly report for the team")) and f"page:{sha1}" in c["strings"], c)
    check("translator: a second pass sends nothing", translator(fake).canvas(7) is True and len(fake.calls) == 2, len(fake.calls))
    P2 = P1.replace(b"this week", b"on Monday morning")
    sha2 = canvas(7, "Quarterly report for the team", [P1, P2])
    fake2 = Fake(); translator(fake2).canvas(7)
    check("translator: a revision sends only the words it changed", len(fake2.calls) == 1 and "Monday morning" in fake2.calls[0] and "Quarterly report" not in fake2.calls[0], fake2.calls)
    check("translator: the revision is marked done under its own hash, the first stays", f"page:{sha2}" in cache_of("canvas-7")["strings"] and f"page:{sha1}" in cache_of("canvas-7")["strings"])
    sha8 = canvas(8, "Draft with no translation", [b"<html><body><p>Nothing translated for this page yet</p></body></html>"])
    canvas(9, chr(0xD55C) * 12, ["<html><body><p>".encode() + (chr(0xD55C) * 20).encode() + b"</p></body></html>"])
    fake3 = Fake(); translator(fake3).canvas(9)
    check("translator: a page that is Korean already sends nothing", not fake3.calls, fake3.calls)

    # a deliverable keeps its own language: a Korean draft and an English draft on one page
    KDRAFT = chr(0xC624) + chr(0xB298) + " " + chr(0xCD9C) + chr(0xC2DC) + chr(0xD588) + chr(0xC2B5) + chr(0xB2C8) + chr(0xB2E4)
    EDRAFT = "Draft post: we shipped the board today &amp; it is <b>live</b>."
    P3 = ('<html><body><p>Review the two drafts below.</p>'
          f'<section data-deliverable-lang="en"><h2>English draft</h2><div><p>{EDRAFT}</p></div><p>Thanks for reading</p></section>'
          f'<section data-deliverable-lang="ko"><p>{KDRAFT}</p></section>'
          '<p translate="no">Ship note kept as written</p><p TRANSLATE=No>Upper case kept too</p><span translate=no>Unquoted kept</span>'
          '<div translate="no"><div>Inner box</div><script>var s = "</div>";</script>Tail after inner</div>'
          '<p translate="yes">Plain words after</p><pre>Fenced block text</pre><p>Run <code>make check</code> now</p>'
          '<img translate="no" alt="x"><p>Words after a void tag</p></body></html>').encode()
    sha40 = canvas(40, "Drafts to send", [P3])
    fake4 = Fake(); translator(fake4).canvas(40)
    sent4 = "\n".join(fake4.calls)
    kept4 = ("English draft", "Draft post", "Thanks for reading", "Ship note", "Upper case kept", "Unquoted kept", "Inner box", "Tail after inner", KDRAFT, "Fenced block", "make check")
    check("deliverable: no text of a deliverable, translate=no element, pre or code is sent", not any(k in sent4 for k in kept4), sent4)
    check("deliverable: the text around them is sent", all(k in sent4 for k in ("Review the two drafts below.", "Plain words after", "Words after a void tag")), sent4)
    ko_page = tr.canvas_page(40, sha40, P3.decode())
    check("deliverable: the Korean view keeps each deliverable block byte for byte", all(b in ko_page for b in (
        f'<section data-deliverable-lang="en"><h2>English draft</h2><div><p>{EDRAFT}</p></div><p>Thanks for reading</p></section>',
        f'<section data-deliverable-lang="ko"><p>{KDRAFT}</p></section>',
        '<p translate="no">Ship note kept as written</p><p TRANSLATE=No>Upper case kept too</p><span translate=no>Unquoted kept</span>',
        '<div translate="no"><div>Inner box</div><script>var s = "</div>";</script>Tail after inner</div>',
        "<pre>Fenced block text</pre>")), ko_page)
    check("deliverable: the other text is translated", KO in ko_page and ko_page.count(KO) == 4, ko_page)
    check("deliverable: a page with no mark gives the same nodes", ct.nodes("<div><p>Plain</p></div>") == ["Plain"] and ct.nodes('<p translate="yes">Yes</p><p data-deliverable-lang="">Empty</p>') == ["Yes", "Empty"], ct.nodes('<p translate="yes">Yes</p><p data-deliverable-lang="">Empty</p>'))
    check("deliverable: an element that never closes keeps the rest of the page", ct.nodes('<p>Before</p><div translate="no"><p>Open to the end') == ["Before"], ct.nodes('<p>Before</p><div translate="no"><p>Open to the end'))

    # a literal `{keep}` in a canvas text is the page's own words: the item-text marker does not apply there, so the span is sent like any text
    KEEPNOTE = "{keep}Words in a marked span here{/keep}"
    shaK = canvas(48, "A page that shows a marker", [f"<html><body><p>{KEEPNOTE}</p></body></html>".encode()])
    fakeK = Fake(); translator(fakeK).canvas(48)
    check("canvas text: a literal keep marker is page text, sent and translated like any other", any("Words in a marked span here" in c for c in fakeK.calls), fakeK.calls)

    # a page that declares English is translated like any other; one that declares another language, or marks `<html translate="no">`, is served as written
    PAGE_EN = "<!doctype html><html lang=\"en\"><head><title>Plan</title></head><body><h1>The release plan</h1><p>The team ships the new board on Monday morning.</p></body></html>"
    shaD = canvas(42, "A plan written in English", [PAGE_EN.encode()])
    fake5 = Fake(); done5 = translator(fake5).canvas(42)
    copy = tr.canvas_page(42, shaD, PAGE_EN)
    check("declared English: the page and its title are translated for the Korean view", done5 is True and copy is not None and KO + " The team ships" in copy and '<html lang="en">' in copy and tr.canvas_title(42, "A plan written in English") != "A plan written in English", (fake5.calls, copy))
    for n, mark, page in ((43, "declares Korean", PAGE_EN.replace('"en"', '"ko"')), (44, "is marked translate=no", PAGE_EN.replace('lang="en"', 'lang="en" translate="no"'))):
        sha = canvas(n, "A plan written in English", [page.encode()])
        fake6 = Fake(); done6 = translator(fake6).canvas(n)
        check(f"declared language: a page that {mark} is as written, title too, and nothing is sent", done6 is True and not fake6.calls and tr.canvas_page(n, sha, page) is None and tr.canvas_title(n, "A plan written in English") == "A plan written in English", (fake6.calls, cache_of(f"canvas-{n}")))
    check("declared language: what counts as a declaration", [ct.declared_lang(x) for x in ('<html lang="en">', "<HTML LANG='ko-KR' class=x>", "<html lang=en>", "<html>", '<html lang="">', "<p lang=\"en\">x</p>", "<htmlx lang=en>", "", '<html data-lang="en">')] == ["en", "ko-kr", "en", "", "", "", "", "", ""], [ct.declared_lang(x) for x in ('<html lang="en">', "<html>")])


    # one piece the model's answer is always rejected for does not keep the page in English: once it is parked it counts as settled
    class Refusing(Fake):
        """Answers every line but the ones that hold a word in `no`, which come back empty."""
        def __init__(self, *no):
            super().__init__()
            self.no = set(no)

        def __call__(self, system, user, max_tokens):
            reply = super().__call__(system, user, max_tokens)
            return tr.Reply("\n".join(x.split("|")[0] + "|" if any(w in x for w in self.no) else x for x in reply.text.split("\n")), 100, 100, "end_turn")


    STUCK, SLOW = "This stubborn paragraph is never accepted", "This slow paragraph is accepted much later"
    PAGE_STUCK = f"<html><body><p>The first paragraph is accepted at once</p><p>{STUCK}</p><p>{SLOW}</p></body></html>"
    shaS = canvas(50, "A page with a stubborn paragraph", [PAGE_STUCK.encode()])
    fakeS = Refusing("stubborn", "slow"); tS = translator(fakeS)
    with tr._cache("canvas-50") as c:       # the stubborn piece is parked already, the slow one has not been tried
        c["tries"][tr.key(STUCK)] = tr.MAX_TRIES
        c["parked"][tr.key(STUCK)] = {"rounds": 1, "retry_at": time.time() + 3600}
    tS.canvas(50)
    check("parked piece: the page is not served while another piece is still pending", tr.canvas_page(50, shaS, PAGE_STUCK) is None, cache_of("canvas-50"))
    for _ in range(tr.MAX_TRIES):
        tS.canvas(50)
    koS = tr.canvas_page(50, shaS, PAGE_STUCK)
    check("parked piece: once every other piece is stored or parked, the Korean page is served with only the parked ones in English", koS is not None and KO + " The first paragraph" in koS and f"<p>{STUCK}</p><p>{SLOW}</p>" in koS, (koS, cache_of("canvas-50")))
    check("parked piece: its retry stays scheduled after the page is served", "canvas-50" in tS.waits, tS.waits)
    with tr._cache("canvas-50") as c:
        for p in c["parked"].values():
            p["retry_at"] = 0.0
    fakeS.no = {"stubborn"}
    tS.canvas(50)
    koS = tr.canvas_page(50, shaS, PAGE_STUCK)
    check("parked piece: a later try that succeeds fills it in", koS is not None and f"{KO} {SLOW}" in koS and f"<p>{STUCK}</p>" in koS, (koS, cache_of("canvas-50")))


    class Failing(Fake):
        def __call__(self, system, user, max_tokens):
            self.calls.append(user)
            return tr.Reply("garbage", 1, 1, "end_turn")


    PAGE_NEVER = "<html><body><p>The model fails on this one</p></body></html>"
    sha10 = canvas(10, "A page the model cannot do", [PAGE_NEVER.encode()])
    bad_model = Failing()
    t10 = translator(bad_model)
    for _ in range(4):
        t10.canvas(10)
    check("translator: a rejected answer is tried three times at most per call and the finished page reads as written", len(bad_model.calls) == 6 and tr.canvas_page(10, sha10, PAGE_NEVER) == PAGE_NEVER, (len(bad_model.calls), cache_of("canvas-10")))

    class Lossy(Fake):
        """a model that, like the real one on a long batch, loses a line of any answer that holds more than one; a single line it does well"""
        def __call__(self, system, user, max_tokens):
            reply = super().__call__(system, user, max_tokens)
            lines = reply.text.split("\n")
            return tr.Reply("\n".join(lines[:-1]) if len(lines) > 1 else reply.text, reply.input_tokens, reply.output_tokens, reply.stop_reason)


    NODES = [f"Paragraph number {chr(97 + i) * 3} of the long page" for i in range(tr.MAX_SPLIT + 3)]          # more lines than a batch is asked again one line a call
    shaL = canvas(31, "A long page whose batch loses a line", ["<html><body>".encode() + "".join(f"<p>{x}</p>" for x in NODES).encode() + b"</body></html>"])
    lossy = Lossy()
    check("translator: a batch that comes back with a line missing is asked again a line to a call, and the page is whole in the first round", translator(lossy).canvas(31) is True and f"page:{shaL}" in cache_of("canvas-31")["strings"] and all(tr.key(x) in cache_of("canvas-31")["strings"] for x in NODES), (len(lossy.calls), cache_of("canvas-31")))
    check("translator: ... and the Korean page is served", tr.canvas_page(31, shaL, "<html><body>" + "".join(f"<p>{x}</p>" for x in NODES) + "</body></html>") is not None)
    shaE = canvas(32, "Short", [b"<html><body><p>Left menu follows the " + "\uBAA9\uC5C5".encode() + b"</p><p>Plain English paragraph here</p></body></html>"])
    MIX = "\uC67C\uCABD \uBA54\uB274\uB97C mockup\uB300\uB85C \uB9CC\uB4E4\uAE4C\uC694"
    shaM = canvas(33, "Mixed", ["<html><body><p>{}</p></body></html>".format(MIX).encode()])
    fakeM = Fake(); translator(fakeM).canvas(33)
    check("translator: a text node that is Korean with an English word in it is sent, so that page is marked done only when the word is rewritten", any("mockup" in c for c in fakeM.calls) and f"page:{shaM}" in cache_of("canvas-33")["strings"], (fakeM.calls, cache_of("canvas-33")))

    # ---------------------------------------------------------------- 3  the raw address
    from starlette.testclient import TestClient  # noqa: E402
    from stackshot.web import app as _app  # noqa: E402
    from stackshot.web.auth import signin as _signin  # noqa: E402
    _signin._auth_mode = lambda: "off"
    LANG = {"v": "ko"}
    _real_lang = _app._request_lang
    _app._request_lang = lambda request: LANG["v"]
    tok = open(client.mint("box-far")).read().strip(); H = {"Authorization": "Bearer " + tok}
    try:
        with TestClient(server.mcp.http_app(), base_url="https://board.example.org", raise_server_exceptions=False) as web:
            LANG["v"] = "ko"
            r_ko = web.get("/canvas/7/raw")
            r_orig = web.get("/canvas/7/raw", params={"lang": "en"})
            r_nocopy = web.get(f"/canvas/8/raw")
            r_old = web.get("/canvas/7/versions/20261203T000000.000000Z/raw")
            LANG["v"] = "en"
            r_en = web.get("/canvas/7/raw")
            # ---------------------------------------------------------------- 4  the client API
            c_ko = web.get("/client/canvases/7", params={"locale": "ko"}, headers=H)
            c_en = web.get("/client/canvases/7", params={"locale": "en"}, headers=H)
            c_abs = web.get("/client/canvases/7", headers=H)
            c_bad = web.get("/client/canvases/7", params={"locale": "fr"}, headers=H)
            c_8 = web.get("/client/canvases/8", params={"locale": "ko"}, headers=H)
            c_gone = web.get("/client/canvases/99", params={"locale": "ko"}, headers=H)
    finally:
        _app._request_lang = _real_lang

    check("raw: a Korean reader gets the Korean copy", r_ko.status_code == 200 and KO + " The team shipped the new board on Monday morning." in r_ko.text and HANGUL.search(r_ko.text), r_ko.text[:600])
    tags = lambda s: re.findall(r"<[^>]*>", re.sub(r"<(?:style|script)[^>]*>.*?</(?:style|script)>", "", s, flags=re.S))
    check("raw: its tags, style, script, pre and code are the stored page's", tags(r_ko.text) == tags(r_orig.text) and "Do not translate this block" in r_ko.text and "<code>make check --full</code>" in r_ko.text and 'var note = "Do not translate this";' in r_ko.text and "body{color:red}" in r_ko.text, r_ko.text)
    check("raw: ?lang=en gives the page as stored", r_orig.status_code == 200 and not HANGUL.search(r_orig.text) and "on Monday morning." in r_orig.text, r_orig.text[:300])
    check("raw: the page varies by the reader's sign-in (its language) and is never kept", all("Cookie" in r.headers.get("vary", "") and r.headers.get("cache-control") == "no-store" for r in (r_ko, r_orig, r_en, r_nocopy)), [(r.headers.get("vary"), r.headers.get("cache-control")) for r in (r_ko, r_en)])
    check("raw: an English reader gets the page as stored, the same bytes", r_en.text == r_orig.text, r_en.text[:200])
    check("raw: a page with no finished copy is English", r_nocopy.status_code == 200 and not HANGUL.search(r_nocopy.text) and "Nothing translated for this page yet" in r_nocopy.text, r_nocopy.text[:300])
    check("raw: an older version with a finished copy of its own is served in Korean, with its own words", r_old.status_code == 200 and KO + " The team shipped the new board this week." in r_old.text and "Monday" not in r_old.text, r_old.text[:300])
    j = c_ko.json()
    check("client canvas: locale=ko gives the Korean title and page, the same keys", c_ko.status_code == 200 and sorted(j) == ["html", "number", "title"] and j["title"] == KO + " Quarterly report for the team" and KO + " The team shipped" in j["html"], j)
    check("client canvas: the Korean page is the raw address's page", j["html"] == r_ko.text, (j["html"][:200], r_ko.text[:200]))
    check("client canvas: en and absent are the English title and page", c_en.status_code == 200 and c_en.json() == c_abs.json() and c_en.json()["title"] == "Quarterly report for the team" and not HANGUL.search(c_en.json()["html"]) and c_en.json()["html"] == r_orig.text, c_en.text[:300])
    check("client canvas: another locale is refused", c_bad.status_code == 400 and "locale" in c_bad.text, c_bad.text)
    check("client canvas: a canvas with no copy is English whole, a missing one is 404", c_8.status_code == 200 and not HANGUL.search(c_8.json()["html"]) and c_8.json()["title"] == "Draft with no translation" and c_gone.status_code == 404, (c_8.text[:200], c_gone.status_code))

    # ---------------------------------------------------------------- 5  the client item
    NOW = time.time()
    E = {"title": "Pick how the release goes out", "o1": "A: Ship it today", "o2": "B: Wait for the next window", "o3": "C: Ship it in two parts", "l1": "Fastest way, some risk remains",
         "l2": "Slowest way, the safest", "l3": "Middle way, two small changes", "w1": "Reading the release notes now", "a1": "Go with the first option please", "t1": "The question was sent to the owner"}
    ASK5 = "Decide: ship today or wait"
    rec = {"id": "5", "subject": E["title"], "description": "- A release\n- Ready to go\n- Done when it is out", "status": "open", "updated": NOW - 60, "state_updated": NOW - 60, "confirmed": NOW - 60,
           "metadata": {"project": "projects/alpha", "owner": "alpha-main", "needs": ["decision"], "ask": ASK5, "then": "alpha-main",
                        "options": [{"label": E["o1"], "line": E["l1"]}, {"label": E["o2"], "line": E["l2"]}, {"label": E["o3"], "line": E["l3"]}],
                        "work": [{"text": E["w1"], "at": NOW - 30, "state": "open"}], "answers": [{"ts": NOW - 20, "kind": "comment", "text": E["a1"], "via": "board", "files": [{"name": "x"}]}],
                        "timeline": [{"at": NOW - 10, "by": "alpha-main", "text": E["t1"]}]}}
    (T / "store/a/5.json").write_text(json.dumps(rec), encoding="utf-8")
    shown = {"Ship it today": "Ship K1", "Wait for the next window": "Wait K2", "Ship it in two parts": "Parts K3"}
    ko_strings = {E["title"]: "TT", ASK5: "AK", "ship today or wait": "AP", E["l1"]: "L1", E["l2"]: "L2", E["l3"]: "L3", E["w1"]: "W1", E["a1"]: "A1", E["t1"]: "T1", **shown}
    d = T / "state/translations/ko"; d.mkdir(parents=True, exist_ok=True)
    (d / "a5.json").write_text(json.dumps({"strings": {tr.key(s): v for s, v in ko_strings.items()}, "tries": {}}), encoding="utf-8")
    _s, en = ci.payload("a5")
    check("item: English carries the options, work, answers and timeline", [o["label"] for o in en["options"]] == ["Ship it today", "Wait for the next window", "Ship it in two parts"] and en["options"][0]["line"] == E["l1"]
          and en["work"][0]["text"] == E["w1"] and en["answers"][0]["text"] == E["a1"] and en["timeline"][0]["text"] == E["t1"], en)
    check("item: a row carries its plain fields and no nested one", en["answers"][0] == {"ts": rec["metadata"]["answers"][0]["ts"], "kind": "comment", "text": E["a1"], "via": "board"} and en["timeline"][0]["by"] == "alpha-main", en["answers"])
    st, ko = ci.payload("a5", "ko")
    check("item: ko gives the options' label and line, work, answers and timeline in Korean", st == 200 and [o["label"] for o in ko["options"]] == ["Ship K1", "Wait K2", "Parts K3"] and [o["line"] for o in ko["options"]] == ["L1", "L2", "L3"]
          and ko["work"][0]["text"] == "W1" and ko["answers"][0]["text"] == "A1" and ko["timeline"][0]["text"] == "T1" and ko["timeline"][0]["by"] == "alpha-main", ko)
    check("item: an open decision with every string it shows stored is in Korean, its title and ask included", ko["title"] == "TT" and ko["ask"] == "AK", (ko["title"], ko["ask"]))
    check("item: ko leaves the other fields as English carries them", {k: v for k, v in ko.items() if k not in ("options", "work", "answers", "timeline", "title", "ask")} == {k: v for k, v in en.items() if k not in ("options", "work", "answers", "timeline", "title", "ask")}, ko)
    (d / "a5.json").unlink()
    check("item: an item with no Korean stored is English whole", ci.payload("a5", "ko") == ci.payload("a5", "en"), ci.payload("a5", "ko"))
    (T / "state/canvas/7/canvas.json").write_text((T / "state/canvas/7/canvas.json").read_text().replace('"item": "a1"', '"item": "a5"'))
    check("item: the canvases' titles are Korean too", ci.payload("a5", "ko")[1]["canvases"][0]["title"] == KO + " Quarterly report for the team" and ci.payload("a5", "en")[1]["canvases"][0]["title"] == "Quarterly report for the team", ci.payload("a5", "ko")[1]["canvases"])

    # ---------------------------------------------------------------- 7  a sentence with inline tags
    def mark(s):
        return chr(0x27E6) + s + chr(0x27E7)


    class Reorder(Fake):
        """A model that moves the second tag's words in front of the first's, as another language's word order does."""
        def __init__(self, answer):
            super().__init__()
            self.answer, self.systems = answer, []

        def __call__(self, system, user, max_tokens):
            self.systems.append(system)
            if "AI app" not in user:
                return super().__call__(system, user, max_tokens)
            self.calls.append(user)
            return tr.Reply(f"1| {self.answer}", 100, 100, "end_turn")


    LINE7 = '<p>Their own AI app connected as <span data-tip="the name it shows">cos front</span> reads <a href="https://example.com/guide">the setup guide</a> first.</p>'
    P7 = f"<html><body>{LINE7}</body></html>"
    sha60 = canvas(60, "x", [P7.encode()])
    good = f"{KO} {mark('+2')}{KO} B{mark('-2')} {KO} {mark('+1')}{KO} A{mark('-1')} {KO}."
    turn(True)
    fake7 = Reorder(good)
    translator(fake7).canvas(60)
    whole = f"Their own AI app connected as {mark('+1')}cos front{mark('-1')} reads {mark('+2')}the setup guide{mark('-2')} first."
    check("sentence: a sentence holding a span and a link is sent as one line", fake7.calls == [f"1| {whole}"], fake7.calls)
    check("sentence: the call says what the tag marks are", bool(fake7.systems) and "carry a link, a tooltip" in fake7.systems[0], fake7.systems[:1])
    got7 = tr.canvas_page(60, sha60, P7)
    want7 = f'<html><body><p>{KO} <a href="https://example.com/guide">{KO} B</a> {KO} <span data-tip="the name it shows">{KO} A</span> {KO}.</p></body></html>'
    check("sentence: the Korean page holds each tag, attributes and all, around the words the translation gives it", got7 == want7, got7)

    # an answer that loses a mark or crosses two is not kept
    for n, broken in ((61, f"{KO} {mark('+1')}{KO}{mark('-1')} {KO}."), (62, f"{KO} {mark('+1')}{mark('+2')}{KO}{mark('-1')}{KO}{mark('-2')}.")):
        sha = canvas(n, "x", [P7.encode()])
        translator(Reorder(broken)).canvas(n)
        check(f"sentence: a broken answer ({'a tag lost' if n == 61 else 'tags crossed'}) is not stored, the page stays English", tr.canvas_page(n, sha, P7) is None, cache_of(f"canvas-{n}"))

    # a page finished node by node, before sentences were sent whole: served as it was, and nothing is sent for it again
    sha63 = canvas(63, "x", [P7.encode()])
    (T / "state/translations/ko/canvas-63.json").write_text(json.dumps({"strings": {**{tr.key(s): f"{KO} {s}" for s in ("Their own AI app connected as", "cos front", "reads", "the setup guide", "first.")}, f"page:{sha63}": "1"}, "tries": {}}))
    fake63 = Fake()
    translator(fake63).canvas(63)
    old63 = tr.canvas_page(63, sha63, P7)
    check("sentence: an older node-by-node copy is served as before and not sent again", not fake63.calls and old63 is not None and f'>{KO} cos front</span>' in old63 and f"<p>{KO} Their own AI app connected as <span" in old63, (fake63.calls, old63))

    check("sentence: tags that only sit side by side stay apart", [u.source for u in ct.units('<nav><a>Home page</a> | <a>Read the docs</a></nav><div><span>Ready</span> <span>Blocked</span></div>')] == ["Home page", "|", "Read the docs", "Ready", "Blocked"])
    one = ct.units('<p>Open <a href="x">https://example.com/a</a> and <em>then</em> run <code>make x</code> today.</p>')
    check("sentence: inline code is one mark, and a URL does not swallow the mark after it", len(one) == 1 and one[0].source == f"Open {mark('+1')}https://example.com/a{mark('-1')} and {mark('+2')}then{mark('-2')} run {mark('=3')} today." and tr.prepare(one[0].source).restore("1| " + tr.prepare(one[0].source).sent[0][1]) == one[0].source and mark("-1") not in "".join(tr.prepare(one[0].source).sent[0][2].values()), (one, tr.prepare(one[0].source).sent if one else None))
    check("sentence: a block tag or br still ends a sentence, a misnested tag joins nothing", [u.source for u in ct.units("<p>First line<br><b>Second</b> line</p><p>One <span>two</p> three</span> four")] == ["First line", f"{mark('+1')}Second{mark('-1')} line", "One", "two", "three", "four"])
    for label, unit, count in (("nested spans", "<span>a ", 3000), ("unclosed and stray inline tags", "</b><i>x ", 5000)):
        page = "<p>" + unit * count + "</p>"
        t0 = time.monotonic(); ct.localize(page, lambda s: None); seen = time.monotonic() - t0
        check(f"sentence: {count} {label} take under 3 seconds (took {seen:.2f}s)", seen < 3.0, seen)

    # what a script, style or textarea holds is no tag to the sentence scan
    AFTER = "<h1 class='t'>Release notes heading</h1><p>The first paragraph here.</p><p>The second paragraph here.</p>"
    WANT = ["Release notes heading", "The first paragraph here.", "The second paragraph here."]
    for n, label, page in ((64, "a < and a quote in a script", "<script>for (let i = 0; i<n; i++) { // it's one row\n }</script>" + AFTER),
                           (65, "a comment opener in a script string", "<script>s.replace('<!--','')</script>" + AFTER + "<!-- a real comment -->"),
                           (66, "a < and a quote in a style", "<style>a::after{content:\"<b '\"}</style>" + AFTER),
                           (67, "a < and a quote in a textarea", "<textarea>if i<n it's</textarea>" + AFTER),
                           (68, "a script inside a drawing", "<svg><script>a<b '</script></svg>" + AFTER)):
        sha = canvas(n, "x", [page.encode()])
        fake = Fake(); translator(fake).canvas(n)
        sent = "\n".join(fake.calls)
        check(f"sentence: with {label}, the words after it are sent and the page is in Korean", all(w in sent for w in WANT) and (tr.canvas_page(n, sha, page) or "").count(KO) == 3, fake.calls)
    page = "<script>t=i<a ? 1 : 2</script> hello </a> world"
    got = ct.localize(page, lambda s: "XX")
    check("sentence: no answer lands inside a script", got == "<script>t=i<a ? 1 : 2</script> XX </a> XX" and [u.source for u in ct.units(page)] == ["hello", "world"], (got, ct.units(page)))
    rnd = random.Random(11)
    soup = ["<p>", "</p>", "<b>", "</b>", "<a href='x'>", "</a>", "<code>", "</code>", "<svg>", "</svg>", "<span translate=no>", "</span>", "<script>", "</script>", "<style>", "</style>", "<textarea>", "</textarea>", "<pre>", "</pre>", "<!--", "-->", "<", "'", '"', "i<n", " words ", "more ", "<br>", "<img>"]
    lost = []
    for page in ("".join(rnd.choice(soup) for _ in range(rnd.randint(1, 14))) for _ in range(30000)):
        if set(ct.nodes(page)) - {p for u in ct.units(page) for p in u.parts}:
            lost.append(page)
    check(f"sentence: every text node of 30000 random pages is in a unit ({len(lost)} pages lose one)", not lost, lost[:3])

    # the cap counts words, not the marks between them
    BIG = "".join(f"<p>Note {i} <b>bold{i}</b> <i>ital{i}</i> <s>gone{i}</s> <u>line{i}</u></p>" for i in range(2000))
    words = sum(len(x) for x in ct.nodes(BIG) if tr.canvas_wants(x)); joined = sum(len(u.source) for u in ct.units(BIG))
    canvas(69, "x", [BIG.encode()])
    fake = Fake(); translator(fake).canvas(69)
    check(f"sentence: a page under the cap by its words ({words}) is sent though its marks take it over ({joined})", words < tr.CANVAS_CHARS < joined and len(fake.calls) > 1, (words, joined, len(fake.calls)))

    for label, unit, count in (("svg", "<svg>", 20000), ("code", "<code>", 10000), ("translate=no span", "<span translate=no>", 5000)):
        page = "<p>Start words</p>" + unit * count
        t0 = time.monotonic(); got = ct.localize(page, lambda s: s.upper()); seen = time.monotonic() - t0
        check(f"sentence: {count} unclosed {label} tags take under 3 seconds (took {seen:.2f}s)", seen < 3.0 and got.startswith("<p>START WORDS</p>"), seen)

    # one sentence whose mark the model always drops costs its own calls, not the batch's
    class Drops(Fake):
        def __call__(self, system, user, max_tokens):
            self.calls.append(user)
            rows = [(int(m.group(1)), m.group(2)) for m in (LINE.match(x) for x in user.splitlines()) if m]
            return tr.Reply("\n".join(f"{n}| {KO} {mark('+1') + KO if 'stubborn' in t and mark('+1') in t else t}" for n, t in rows), 100, 100, "end_turn")

    MANY = "".join(f"<p>Paragraph {i} has <b>bold words</b> in it.</p>" for i in range(20)) + "<p>The stubborn <b>marked words</b> stay.</p>"
    canvas(70, "x", [MANY.encode()])
    fake = Drops(); translator(fake).canvas(70)
    check("sentence: a mark dropped in one line stores the other lines and asks that one again alone", len(fake.calls) == 2 and "stubborn" in fake.calls[1] and "Paragraph" not in fake.calls[1], [c[:80] for c in fake.calls])
    check("sentence: and the other twenty sentences are kept", sum(1 for u in ct.units(MANY) if tr.key(u.source) in cache_of("canvas-70").get("strings", {})) == 20, cache_of("canvas-70").get("tries"))

    # a sentence out of tries is translated node by node, and the page is then finished
    sha = canvas(71, "x", [MANY.encode()])
    fake = Drops()
    for _ in range(tr.MAX_TRIES):
        translator(fake).canvas(71)
    ko = tr.canvas_page(71, sha, MANY) or ""
    check("sentence: after its tries the sentence whose mark is dropped is sent node by node", all(w in fake.calls[-1] for w in ("The stubborn", "marked words", "stay.")) and "Paragraph" not in fake.calls[-1] and mark("+1") not in fake.calls[-1], fake.calls[-2:])
    check("sentence: and the page is finished, that sentence node by node and the others whole", f"<b>{KO} marked words</b>" in ko and f"{KO} The stubborn <b>" in ko and ko.count(f"<b>{KO}") == 1 and ko.count("<b>") == 21, ko[-200:])
    with tr._cache("canvas-71") as c:
        for p in c["parked"].values():
            p["retry_at"] = 0.0      # the next round would be due
    before = len(fake.calls)
    translator(fake).canvas(71)
    check("sentence: and it is not asked for again", len(fake.calls) == before == tr.MAX_TRIES + 2, (before, len(fake.calls)))

    # a bold label that opens a block is translated apart from what follows it: this translator moves the words of a joined line over the label's end
    FOUR, ONE = chr(0x2463), chr(0x2460)          # circled 4 and 1
    LABELS = f"<p><b>Later, {FOUR}</b> More than one session machine.</p><div><strong>Merge screens only</strong>{ONE} only.</div>"

    class Moves(Fake):
        def __call__(self, system, user, max_tokens):
            self.calls.append(user)
            out = []
            for m in (LINE.match(x) for x in user.splitlines()):
                n, t = m.group(1), m.group(2)
                if mark("+1") in t:
                    head, tail = t.split(mark("-1"))
                    moved = head.endswith(FOUR)
                    out.append(f"{n}| {KO} {head.replace(FOUR, '').rstrip() if moved else head}{mark('-1')}{'' if moved else KO}{tail}{' ' + FOUR if moved else ''}")
                else:
                    out.append(f"{n}| {KO} {t}")
            return tr.Reply("\n".join(out), 100, 100, "end_turn")

    want = f"<p><b>{KO} Later, {FOUR}</b> {KO} More than one session machine.</p><div><strong>{KO} Merge screens only</strong>{KO} {ONE} only.</div>"
    sha = canvas(72, "x", [LABELS.encode()])
    translator(Moves()).canvas(72)
    got = tr.canvas_page(72, sha, LABELS)
    check("label: nothing moves between a bold label that opens a block and the text after it", got == want, got)
    for head, tail in (("Never", "delete it."), ("Ask", "Dana first."), ("Open", "Settings and press Save."), ("Then", "I run it."), ("Do not", "Delete the folder."), ("However,", "Slack keeps it.")):
        page = f"<p><b>{head}</b> {tail}</p>"
        check(f"label: a bold opening of one sentence stays joined with it ({head} / {tail})", [u.source for u in ct.units(page)] == [f"{mark('+1')}{head}{mark('-1')} {tail}"], ct.units(page))
    check("label: a bold label that ends in punctuation is cut from the sentence after it", [u.source for u in ct.units("<p><b>Note:</b> Slack keeps it.</p>")] == ["Note:", "Slack keeps it."], ct.units("<p><b>Note:</b> Slack keeps it.</p>"))
    # an option letter or a chip in its own span before the label: the label still opens the block
    OPTION = f'<div><span class="k">C</span><b>Merge screens only</b>{ONE} only.</div>'
    sha73 = canvas(73, "x", [OPTION.encode()])
    fake73 = Moves()
    translator(fake73).canvas(73)
    got = tr.canvas_page(73, sha73, OPTION)
    check("label: nothing moves over a label that follows an option letter, and the letter stays as written", got == f'<div><span class="k">C</span><b>{KO} Merge screens only</b>{KO} {ONE} only.</div>', got)
    K = '<span class="k">{}</span>'.format
    for name, page, sources in (
            ("letter, chip and label", f"{K('A')}<span class='m'>Recommended</span><b>Screens now</b>{ONE} starts now.", ["A", "Recommended", "Screens now", f"{ONE} starts now."]),
            ("number and punctuated label", f"{K('2')} <b>Note:</b> Slack keeps it.", ["2", "Note:", "Slack keeps it."]),
            ("letter and a one-word title joined with its text", f"{K('B')}<b>Later</b>Neither starts.", ["B", f"{mark('+1')}Later{mark('-1')}Neither starts."]),
            ("loose text before the bold", "Please <b>Note:</b> Slack keeps it.", [f"Please {mark('+1')}Note:{mark('-1')} Slack keeps it."]),
            ("a span of more than one word before the bold", f"<span>Please do</span> <b>Note:</b> Slack keeps it.", [f"{mark('+1')}Please do{mark('-1')} {mark('+2')}Note:{mark('-2')} Slack keeps it."]),
            ("a number before a sentence that runs on", f"{K('3')} <b>new</b> files.", [f"{mark('+1')}3{mark('-1')} {mark('+2')}new{mark('-2')} files."]),
            ("a chip before a bold first word", f"<span>Also</span> <b>ask</b> Dana first.", [f"{mark('+1')}Also{mark('-1')} {mark('+2')}ask{mark('-2')} Dana first."])):
        seen = [u.source for u in ct.units(f"<div>{page}</div>")]
        check(f"label: after a marker ({name})", seen == sources, seen)

    # a title with no closing punctuation, its text right after the closing tag: that abutment is the cut's sign
    for n, lead in ((74, '<span class="k">B</span>'), (75, "")):
        card = f"<div>{lead}<b>Both after the test</b>Neither starts.</div>"
        sha = canvas(n, "x", [card.encode()])
        translator(Moves()).canvas(n)
        got = tr.canvas_page(n, sha, card)
        check(f"label: nothing moves over a title its text abuts ({'after a letter' if lead else 'opening the block'})", got == f"<div>{lead}<b>{KO} Both after the test</b>{KO} Neither starts.</div>", got)
    for name, page, sources in (
            ("an enclosed number abuts", f"<b>Screens only</b>{ONE} only.", ["Screens only", f"{ONE} only."]),
            ("a space after the label", "<b>Talk to</b> Dana first.", [f"{mark('+1')}Talk to{mark('-1')} Dana first."]),
            ("a space inside the label's end", "<b>Talk to </b>Dana first.", [f"{mark('+1')}Talk to {mark('-1')}Dana first."]),
            ("an entity space after the label", "<b>Talk to</b>&nbsp;Dana first.", [f"{mark('+1')}Talk to{mark('-1')} Dana first."]),
            ("a split word", "<b>i</b>Phone ships.", [f"{mark('+1')}i{mark('-1')}Phone ships."]),
            ("a lowercase word abuts", "<b>Two screen</b>s remain.", [f"{mark('+1')}Two screen{mark('-1')}s remain."]),
            ("a bold that does not open the block", "Use <b>Visual Studio</b>Code now.", [f"Use {mark('+1')}Visual Studio{mark('-1')}Code now."])):
        seen = [u.source for u in ct.units(f"<div>{page}</div>")]
        check(f"label: text against the label ({name})", seen == sources, seen)

    # ---------------------------------------------------------------- 6  translation off
    shutil.rmtree(T / "state/translations")
    turn(False)
    fake4 = Fake()
    w = tr.Watcher(make_model=lambda s: fake4)
    pause = w.run_once()
    check("off: the watcher sends nothing and writes nothing", not fake4.calls and not (T / "state/translations").exists() and pause > 0, (fake4.calls, pause))
    try:
        LANG["v"] = "ko"
        _app._request_lang = lambda request: "ko"
        with TestClient(server.mcp.http_app(), base_url="https://board.example.org", raise_server_exceptions=False) as web:
            off_raw = web.get("/canvas/7/raw")
            off_cl = web.get("/client/canvases/7", params={"locale": "ko"}, headers=H)
    finally:
        _app._request_lang = _real_lang
    check("off: the raw address and the client read answer the stored English with no error", off_raw.status_code == 200 and off_raw.text == r_orig.text and off_cl.status_code == 200 and off_cl.json()["html"] == r_orig.text and off_cl.json()["title"] == "Quarterly report for the team", (off_raw.status_code, off_cl.status_code))
    check("off: the item read answers English", ci.payload("a5", "ko")[1] == ci.payload("a5", "en")[1])
    check("off: nothing was written by a read", not (T / "state/translations").exists())

    # the watcher meets a canvas that is older than its first run, once after a start
    import os as _os
    canvas(34, "An old canvas with no Korean yet", [b"<html><body><p>This page was written before the translator was switched on</p></body></html>"])
    # a page finished before the cut: its cache holds the joined lines, moved words and all
    sha35 = canvas(35, "x", [LABELS.encode()])
    for c in (T / "state/canvas").glob("*/canvas.json"):
        _os.utime(c, (time.time() - 90_000, time.time() - 90_000))
    turn(True)
    (T / "state/translations/ko").mkdir(parents=True, exist_ok=True)
    (T / "state/translations/ko/watch.since").write_text(str(time.time() - 3600))
    JOINED = (f"{mark('+1')}Later, {FOUR}{mark('-1')} More than one session machine.", f"{mark('+1')}Merge screens only{mark('-1')}{ONE} only.")
    (T / "state/translations/ko/canvas-35.json").write_text(json.dumps({"strings": {**{tr.key(x): f"{mark('+1')}{KO}{mark('-1')} {KO}" for x in JOINED}, f"page:{sha35}": "1"}, "tries": {}}))
    fakeW = Moves()
    w = tr.Watcher(make_model=lambda s: fakeW)
    for _ in range(3):
        w.run_once()
    check("watcher: a canvas older than the first run, with no Korean page, is translated after a start", any("before the translator" in c for c in fakeW.calls) and any(k.startswith("page:") for k in cache_of("canvas-34").get("strings", {})), (len(fakeW.calls), cache_of("canvas-34")))
    got = tr.canvas_page(35, sha35, LABELS)
    check("label: a page finished before the cut has its new pieces translated after a start", got == want, got)
    turn(False)

    print(f"{len(FAILS)} failed" if FAILS else "all passed")
    sys.exit(1 if FAILS else 0)


_parts.main(__file__, "korean_text", [("translate_retranslate_plain", part_translate_retranslate_plain, []), ("translate_whole_item", part_translate_whole_item, []), ("translation_names_report", part_translation_names_report, []), ("client_ko", part_client_ko, []), ("korean_reads", part_korean_reads, []), ("page_korean", part_page_korean, [])])
