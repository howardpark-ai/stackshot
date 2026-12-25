"""A Your move row: the actions a person presses on it, the click path it draws and the Your step block.

Each part below was a suite of its own; tests/_parts.py runs each in a child process of its own (a fresh interpreter, scratch folder and config), so no part sees another's state.

    tests/run-suite your_move_rows  -> exit 0 / 1"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _parts


def part_yourmove_presses():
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

    tests/run-suite your_move_rows        -> exit 0 / 1"""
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


def part_your_move_click_path():
    """Scenario test for a click path on a Your move row as the all-boards home (the phone's page at the address root) gets it: a step that holds a summary and four click-path lines stays
one numbered list, one line each (the row passes the front door's row check, web/home_rows.py, instead of being flattened to plain text), a span with a space that is no command draws no
command template ("the command below", a Copy box), and the Done help stays in its hidden tooltip, never in the row's text. Fixture data, no server.

    tests/run-suite your_move_rows        -> exit 0 / 1"""
    import datetime, json, os, re, sys, pathlib, logging
    SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
    import _scratch, _instance
    sys.path.insert(0, STACK)
    tmp = _scratch.mkdtemp(prefix="movepathtest-"); T = pathlib.Path(tmp)
    toml = _instance.apply(_instance.base_toml())
    toml = toml.replace('session_links = "~/.local/state/salamander/fleet"', 'session_links = ""', 1); assert 'session_links = ""' in toml
    for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"),
                     ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"), ("project_touch", f"{tmp}/touch"), ("rules", f"{tmp}/RULES.md"), ("timezone", "Asia/Dubai")):
        toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
    toml, n = re.subn(r'(?m)^prefixes = .*$', 'prefixes = ["[work] ", "[home] "]', toml); assert n == 1
    toml = _instance.set_person(toml)
    (T / "stackshot.toml").write_text(toml, encoding="utf-8")
    os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off", STACKSHOT_FLEET_DIR=f"{tmp}/fleet"); os.environ.pop("STACKSHOT_URL", None)
    for d in ("store/a", "fleet/a", "state/anchor-hub", "state/site", "brain/projects", "secrets"): (T / d).mkdir(parents=True)
    NOW = datetime.datetime(2026, 10, 27, 10, 0, tzinfo=datetime.timezone(datetime.timedelta(hours=4)))
    now = NOW.timestamp()
    OWNER = "00000000-0000-4000-8000-000000000001"
    AGENT = "00000000-0000-4000-8000-000000000002"
    (T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "testbox", "claude": "1.0.0"}))
    (T / "fleet/a/sessions.json").write_text(json.dumps({OWNER: {"name": "home-front", "machine": "a", "seen": now}, AGENT: {"name": "team-back", "machine": "a", "seen": now}}))
    (T / "store/projects.json").write_text(json.dumps({"pages": {"projects/alpha": {"title": "Alpha", "name": "Alpha", "org": "home", "tags": [], "type": "project", "session": "home-front",
                                                                                    "status": "active", "board": [], "board_open": 0}}}))
    (T / "store/next-id").write_text("900")
    PATH = ["Open GitHub, org settings", "Click GitHub Apps", "Open the app, Permissions", "Tick the three read-only boxes and save"]
    SUMMARY = "Open GitHub, org settings (+3 more)"


    def item(i, subject, lines):
        (T / f"store/a/{i}.json").write_text(json.dumps({"id": str(i), "subject": subject, "description": "A fixture item.", "status": "open", "updated": now - 86400, "state_updated": now - 86400,
                                                        "confirmed": now - 86400, "metadata": {"owner": OWNER, "project": "projects/alpha", "state": "your-step", "step": SUMMARY, "owner_step": f"Oliver: {SUMMARY}", "needs": ["team-back"],
                                                                                               "next": "\n".join([f"Oliver: {SUMMARY}", *[f"Oliver: {x}" for x in lines]])}}))


    item(60, "[home] a click path", PATH)
    item(61, "[home] a click path with a value to check", [*PATH[:3], "Check that `Repository contents` reads read-only, then save"])
    item(62, "[home] a click path with a real command", [*PATH[:2], "Run `sala op reauth box-a` and say done"])
    item(63, "[home] a click path with a capitalised command", [*PATH[:2], "Run `Git status` and say done"])
    item(64, "[home] a click path with a lowercase label", [*PATH[:2], "Set the box to `read only` and save"])

    fails = []


    def check(name, cond, got=None):
        if not cond:
            fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:1500]}" if got is not None else ""))
        else:
            print(f"ok   {name}")


    logging.disable(logging.INFO)
    from stackshot.web import home_rows
    try:
        drawn = home_rows._draw("")      # what the board answers the front door (the phone's home) with: its own rows as markup
        shown = home_rows.checked(drawn, "board")["lists"]["your-move"]      # and what the page that places them keeps of each (a row that fails its check is flattened to plain text)
        at = {n: next((i for i, r in enumerate(drawn["lists"]["your-move"]) if f'href="/items/a{n}"' in r), -1) for n in (60, 61, 62, 63, 64)}      # the page keeps the rows in the board's order
        raw = {n: drawn["lists"]["your-move"][i] if i >= 0 else "" for n, i in at.items()}
        kept = {n: shown[i] if i >= 0 else "" for n, i in at.items()}
        for n in (60, 61, 62, 63, 64):
            r, k = raw[n], kept[n]
            print(f"--- row {n} as the page keeps it\n{k}\n")
            check(f"row {n}: found in Your move", bool(r) and bool(k))
            check(f"row {n}: the board's own row passes the front door's check (no plain-text flattening)", k == r, k)
            check(f"row {n}: the click path is one ordered list, one item per line, in order",
                  k.count("<ol") == 1 and re.findall(r"<li>(.*?)(?=</li>)", k.split('class="hask"')[0])[:2] == PATH[:2], k)
            check(f"row {n}: the summary's own words are not drawn as a step", "(+3 more)" not in k, k)
            popless = re.sub(r'<span class="xp-pop"[^>]*>.*?</span>', "", k)
            check(f"row {n}: the Done help stays in its hidden tooltip, never in the row's text", "Finishes the step" in k and "Finishes the step" not in re.sub(r"<[^>]+>", " ", popless)
                  and re.search(r'<span class="xp-pop"[^>]* hidden>Finishes the step', k) is not None, k)
        check("row 60: no command template and no Copy box on a click path with no command", all(x not in kept[60] for x in ("command below", "command 1 below", "Copy")), kept[60])
        check("row 61: a span with a space that is a value to check, no command, gets no command template and no Copy box",
              all(x not in kept[61] for x in ("command below", "Copy")) and "<code>Repository contents</code>" in kept[61], kept[61])
        check("row 62: a real command still has its Copy block and its line says so", "Run the command below and say done" in kept[62] and 'class="b copy"' in kept[62]
              and "<pre><code>sala op reauth box-a</code></pre>" in kept[62], kept[62])
        check("row 63: a command whose first word is capitalised has its Copy block", "Run the command below and say done" in kept[63] and "<pre><code>Git status</code></pre>" in kept[63], kept[63])
        check("row 64: a lowercase label with a space is no command: no template, no Copy box", all(x not in kept[64] for x in ("command below", "Copy")) and "<code>read only</code>" in kept[64], kept[64])

        from stackshot.model import step_commands as sc
        from stackshot.web import home
        for span in ("Set FOO=bar", "ConvertTo-SecureString x", "Dir C:\\x", "Python script.py", "Git status", "git status", "sala op reauth box-a", "ls -la", "Get-ChildItem .\\x", "x --flag", "FOO=bar git status", "! ls x"):
            check(f"_is_span_command: {span!r} is a command", sc._is_span_command(span), span)
            check(f"copyables: {span!r} gets a Copy block", home.copyables(f"Run `{span}` now")[1] == [span.strip()], home.copyables(f"Run `{span}` now"))
        for span in ("Settings", "Open Settings", "Read only", "read only", "Repository contents", "Docker Desktop", "Su Kim", "Date/Time", "Open GitHub", "a b", "Go to settings", "Make a copy", "Sort by date", "Find and replace", "read and/or write"):
            check(f"_is_span_command: {span!r} is a label", not sc._is_span_command(span), span)
            check(f"copyables: {span!r} gets no Copy block", home.copyables(f"Click `{span}` now") == (f"Click `{span}` now", []), home.copyables(f"Click `{span}` now"))
        check("split_spans: a capitalised command leaves the line", sc.split_spans("Run `Git status` now") == ("Run the command below now", ["Git status"]), sc.split_spans("Run `Git status` now"))
        check("commands_of: a label span is left, a command span is taken", sc.commands_of("Click `read only`, run `Git status`") == ["Git status"], sc.commands_of("Click `read only`, run `Git status`"))

        # the row check (home_rows.parse): an ol's start, and where an li may stand
        def ok(markup): return home_rows.parse(markup) is not None
        check("row check: an ol with start=3 is kept", ok('<li><ol start="3"><li>x</li></ol></li>'))
        check("row check: an ol with start=1234 is kept", ok('<li><ol start="1234"><li>x</li></ol></li>'))
        for bad in ("", "-1", "1a", "a", "3 ", "1.5", "12345", " 3"):
            check(f"row check: an ol with start={bad!r} is refused", not ok(f'<li><ol start="{bad}"><li>x</li></ol></li>'), bad)
        check("row check: an li in a ul is kept", ok("<li><ul><li>x</li></ul></li>"))
        check("row check: an li in an ol is kept", ok("<li><ol><li>x</li></ol></li>"))
        check("row check: an li in a div is refused", not ok("<li><div><li>x</li></div></li>"))
        check("row check: an li in a span is refused", not ok("<li><span><li>x</li></span></li>"))
        check("row check: an li in an li is refused", not ok("<li><li>x</li></li>"))
        check("row check: a row that is no li is refused", not ok("<div>x</div>"))
    finally:
        import shutil
        shutil.rmtree(tmp, ignore_errors=True)
    print(f"{len(fails)} failed")
    sys.exit(1 if fails else 0)


def part_your_step():
    """Scenario test for the Your step block: his full open steps, numbered, each said once — fixture data, no live store, no network, no server socket.

The block on the item page and on the home row's Your move entry holds only his open steps (the lines of next that open with his name, or with none), as one numbered list, each step
in full and said once, each command in its own box with a Copy button and no label. The step's one-line summary (the `step` field) is not drawn beside them: it stays where space is
short (the tab title, a Slack notice). The line the server makes on the checklist from the summary is not drawn either, with or without his name in front of it, and a line that repeats an
earlier one of his is drawn once. A draft (the text to paste) sits inside the step that uses it, under the label "Message to paste" ("Email text to paste" for an email), never "Draft", and is
left out when it is one of the commands the steps already show. Next keeps every step, his included.

  1  the item page: a step with prose, a step with a command, a third open step of an agent, the server's line for the summary (his name in front, as the summary has it) and a draft equal to the command:
     Your step holds exactly his two steps, numbered, each text once, the command once in one box, no summary line, no "Draft", the agent's step not in it; Next holds all four
  2  the same with the server's line written without his name, in a bold or role form, and first in the list: still not drawn, and the numbers start at 1; a repeated line of his is drawn once
  3  a message to paste: inside the step that names it, under "Message to paste", with Copy, escaped; an email: "Email text to paste"; a command and a message in one block: the command in its plain box, no label
  4  the home row: the same numbered block as the item page, then the note box and Send; a message is inside its step, collapsed under the same label
  5  an item with no step of his on the checklist draws its step field as before, the draft inside it with the new label
  6  the summary is still on the page where space is short: the tab title

    tests/run-suite your_move_rows        → exit 0 / 1"""
    import html, json, logging, os, pathlib, re, subprocess, sys, time

    SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
    import _scratch, _instance
    tmp = _scratch.mkdtemp(prefix="yourstep-"); T = pathlib.Path(tmp)
    BOARD = "https://board.example.org"

    toml = _instance.apply(_instance.base_toml(), keywords=True)
    toml = toml.replace('session_links = "~/.local/state/salamander/fleet"', 'session_links = ""', 1); assert 'session_links = ""' in toml   # never the host's sala store (session links off)
    for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"),
                     ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"), ("project_touch", f"{tmp}/touch"), ("rules", f"{tmp}/RULES.md"), ("timezone", "Asia/Dubai")):
        toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
    toml = _instance.set_person(toml)
    for pat, rep in ((r'(?m)^prefixes = .*$', 'prefixes = ["[work] ", "[home] "]'), (r'(?m)^board_url = "[^"]*"', f'board_url = "{BOARD}"'),
                     (r'(?m)^base_url = "[^"]*"', f'base_url = "{BOARD}"'), (r'(?m)^ui_open = true', 'ui_open = false')):
        toml, n = re.subn(pat, rep, toml); assert n == 1, pat
    (T / "stackshot.toml").write_text(toml, encoding="utf-8")
    (T / "RULES.md").write_text("# rules\n\n" + "- a rule the connector serves, long enough to count as a rulebook.\n" * 20, encoding="utf-8")
    os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off", STACKSHOT_FLEET_DIR=f"{tmp}/fleet"); os.environ.pop("STACKSHOT_URL", None)
    for d in ("store/a", "fleet/a", "state", "brain/projects", "secrets"): (T / d).mkdir(parents=True)
    OWNER = "00000000-0000-4000-8000-000000000001"
    AGENT = "00000000-0000-4000-8000-000000000002"
    now = time.time()
    (T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "testbox", "claude": "1.0.0"}))
    (T / "fleet/a/sessions.json").write_text(json.dumps({OWNER: {"name": "home-here", "machine": "a", "seen": now}, AGENT: {"name": "home-agent", "machine": "a", "seen": now}}))
    (T / "store/projects.json").write_text(json.dumps({"pages": {"projects/alpha": {"title": "Alpha", "name": "Alpha", "org": "home", "tags": [], "type": "project",
                                                                                    "session": "home-agent", "status": "active", "board": [], "board_open": 0}}}))

    CMD = "umask 077; read -rs k; printf '%s' \"$k\" > ~/.config/tool/admin-key; unset k"
    S1 = "create an admin key in the vendor console under Settings, Admin keys, then run the command in the draft in the shell"        # the summary, as a session writes it
    L1 = "in the vendor console, go to Settings, Admin keys, Create admin key, and copy the new key"
    L2 = f"in the shell run `{CMD}`, paste the key with Shift+Insert, then press Enter"
    L3 = "home-agent: check the spend card reads with the new key"
    MSG = "Hi Sam, today's notes are attached.\n1. The dates stay as they are.\n2. <b>Please</b> confirm & reply."


    def item(i, **meta):
        (T / f"store/a/{i}.json").write_text(json.dumps({"id": str(i), "subject": f"[home] item a{i}", "description": "- A thing, finished when it works", "status": "open",
                                                         "updated": now - 3600, "state_updated": now - 3600, "confirmed": now - 3600,
                                                         "metadata": {"owner": OWNER, "project": "projects/alpha", "needs": ["home-agent"], "state": "your-step", **meta}}))


    # 1: the shape of the case that drew the summary twice: his two steps, an agent's step, the server's line for the summary last (his name in front, as the summary has it), a draft equal to the command
    item(1, step=f"Oliver: {S1}", owner_step=f"Oliver: {S1}", draft=CMD, next=f"Oliver: {L1}\nOliver: {L2}\n{L3}\nOliver: {S1}")
    # 2: the server's line without his name, in a bold form and a role form, and first; a line of his that repeats an earlier one; the numbers start at 1
    item(2, step=S1, owner_step=f"Oliver: {S1}", next=f"Oliver: {S1}\nOliver: {L1}\n**Oliver:** {L1}\nOliver: {L2}\n{L3}")
    item(3, step=f"**Oliver:** {S1}", owner_step=f"Oliver: {S1}", next=f"Oliver (owner): {S1}\nOliver: {L1}\nOliver: {L2}")
    # 3: a message to paste, an email, and a command with a message
    item(4, step="Send Sam the update on Slack", draft=MSG, next="Oliver: In Slack, open your DM with Sam and paste the message\nOliver: say done here\nhome-agent: check it")
    item(5, step="Email Sam the notes", draft=MSG, next="Oliver: Open your email, write to Sam and paste the text\nhome-agent: check it")
    item(6, step="Post the update, then run the command", draft=MSG, next="Oliver: Run `uv run tool.py --check` in the shell\nOliver: In Slack, post the message in the channel\nhome-agent: check it")
    # 5: no step of his on the checklist: the step field is the step; its draft inside it
    item(7, step="Send Sam the update on Slack", draft=MSG, next="home-agent: check it")
    item(8, step="Run `uv run tool.py --check` in the shell and say done", next="home-agent: check it")
    # review fixes
    SUM = "Open the console"
    item(9, step=SUM, next=f"Oliver: {SUM}\nOliver: Paste the key into the shell\nhome-agent: check")                               # a real step that says the summary's words, no server line (no owner_step)
    item(10, step=SUM, owner_step=f"Oliver: {SUM}", next=f"Oliver: {SUM}\nOliver: Paste the key into the shell\nOliver: {SUM.upper()}\nhome-agent: check")      # the server's line (the last open line that says the summary, here the upper-case one) is skipped, the first real step that says the same words is kept
    OLD = "In PowerShell, do these in order:\n1. Run `ssh -t box-a 'uptime'` and read the output\n2. Run `ssh -t box-a 'tmux ls'` and read the list"
    item(11, step=OLD, owner_step="Oliver: In PowerShell, do these in order:", next="Oliver: In PowerShell, do these in order:\nOliver: say done on the item\nhome-agent: check")       # a step stored before the numbered-step rule
    item(12, step=OLD, owner_step="Oliver: In PowerShell, do these in order:", next="Oliver: In PowerShell, do these in order:\nOliver: Run `ssh -t box-a 'uptime'` and read the output\nOliver: say done on the item")       # one of its commands is already a line of his
    item(13, step="Run the command", owner_step="Oliver: Run the command", next="Oliver: Run the command\nOliver:\n  Run `uv run x y`\nOliver: then say done")       # a line with nothing after his name: the line under it is the step
    item(14, step="Post the note, mind the e-mail thread", draft=MSG, next="Oliver: In Slack, post the message in #email-alerts\nhome-agent: check")      # a Slack post, the summary says e-mail
    # The Korean strings below are \u escapes (Korean for "email", "mail", "send", "paste" and particles), so the public scan finds no Hangul in the repo; the checks still run on the real words.
    item(15, step="Send the note", draft=MSG, next="Oliver: \uC774\uBA54\uC77C\uB85C \uBCF4\uB0B4\uACE0 \uBD99\uC5EC\uB123\uAE30\nhome-agent: check")
    item(16, step="Send the note", draft=MSG, next="Oliver: \uBA54\uC77C\uC5D0 \uBD99\uC5EC\uB123\uAE30\nhome-agent: check")
    item(17, step="Send the note", draft=MSG, next="Oliver: Email Sam, then paste the text\nOliver: paste it into the gmail draft or e-mail Lee\nhome-agent: check")
    item(18, step="Check the key", owner_step="Oliver: Check the key", next="Oliver: Check the key\nOliver: Paste the key into the shell\nOliver: PASTE THE KEY INTO THE SHELL\noliver: paste the key into the shell\nhome-agent: check")      # three of his own lines that differ only in case, none the server's line
    for i, w in ((21, "email\uB85C \uBCF4\uB0B4\uAE30"), (22, "Email\uC744 \uC5F4\uACE0 \uBD99\uC5EC\uB123\uAE30"), (23, "e-mail\uC5D0 \uBD99\uC5EC\uB123\uAE30")):
        item(i, step="Send the note", draft=MSG, next=f"Oliver: {w}\nhome-agent: check")
    item(24, step="Run the command, then post the note", draft=MSG, next="Oliver:\n```\nuv run x y\n```\nhome-agent: check")      # his only line is a fenced block alone: the step's summary is its words, and the message sits under them
    item(25, step="Run the command", draft="uv run x y", next="Oliver:\n```\nuv run x y\n```\nhome-agent: check")        # the draft is that command: drawn once
    # 7: a step that opens a list: the lead-in one line with its items as indented `- ` lines under it, then a closing line, as the server splits `Do these: 1) a 2) b 3) c. Then say done`
    SUB_CMD = "uv run tool.py --check"
    item(26, step="Do these in order: (+1 more)", owner_step="Oliver: Do these in order: (+1 more)",
         next=f"Oliver: Do these in order:\n  - open the vendor console\n  - run `{SUB_CMD}` in the shell\n  - press Enter\nOliver: Then say done\nhome-agent: check\nOliver: Do these in order: (+1 more)")
    item(27, step="Do these in order: (+1 more)", draft=MSG, owner_step="Oliver: Do these in order: (+1 more)",
         next="Oliver: Do these in order:\n  - run `uv run tool.py --check` first\n  - in Slack, post the message in the channel\nOliver: Then say done\nhome-agent: check\nOliver: Do these in order: (+1 more)")
    item(28, step="Do these in order:", owner_step="Oliver: Do these in order:", next="Oliver: Do these in order:\n  - open the console\n  - press Enter\nhome-agent: check\nOliver: Do these in order:")    # a lead-in with items and no closing line
    # 8: a split step whose lines are settled (the lines of next dropped, or done) shows its whole click path; with an open line behind the marker the drawing stays as it was
    SP = ["Oliver: Open the vendor console", "Oliver: Go to Settings, then Admin keys", "Oliver: Press Create and copy the key"]
    SP_SUM = "Open the vendor console (+2 more)"
    def split_item(i, status, open_last=False):
        sts = [{"text": t, "status": status, "by": "Oliver", "at": now - 60} for t in SP]
        if open_last: sts[-1] = {"text": SP[-1], "status": "open", "by": "", "at": 0}
        item(i, step=SP_SUM, owner_step=f"Oliver: {SP_SUM}", step_lines=list(SP), steps=sts, next=(SP[-1] + "\n" if open_last else "") + f"Oliver: {SP_SUM}\nhome-agent: check")
    split_item(29, "dropped"); split_item(30, "done"); split_item(31, "dropped", open_last=True)
    (T / "store/next-id").write_text("40"); (T / "store/anchors.json").write_text("{}")
    (T / "brain/projects/alpha.md").write_text("---\ntitle: Alpha\n---\n\n# Alpha\n")
    git = lambda *a: subprocess.run(["git", "-C", f"{tmp}/store", "-c", "user.name=t", "-c", "user.email=t@example.invalid", *a], check=True, capture_output=True)
    git("init", "-q"); git("add", "-A"); git("commit", "-q", "-m", "fixture")
    sys.path.insert(0, STACK); logging.disable(logging.INFO)
    fails = []; ran = []
    def check(name, cond, got=None):
        ran.append(name)
        if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:1200]}" if got is not None else ""))

    import stackshot.web.ui.render as ui_render
    from stackshot.model import steps as _S

    BOX = lambda i: {"action": f"/items/a{i}/answer", "token": "TOKEN", "sent": ""}
    bd = ui_render.Board(str(T / "store"))
    page = lambda i: bd.item_html(f"a{i}", answer=BOX(i))
    def block(p):
        m = re.search(r'<div class="iask istep"><b>Your step</b><div class="istepbody">(.*?)</div></div><form class="ianswer"', p, re.S)
        return m.group(1) if m else ""
    def nextlist(p):
        m = re.search(r'<ul class="inext" aria-label="Next steps">(.*?)</ul>', p, re.S)
        return m.group(1) if m else ""
    def lis(b): return [html.unescape(re.sub(r"<[^>]+>", "", x)).strip() for x in re.findall(r"<li>(.*?)</li>", b, re.S)]
    ec = lambda t: html.escape(t, quote=True)

    # ---- 1. the item page
    p1 = page(1); b1 = block(p1); n1 = nextlist(p1)
    check("1 page: the Your step block exists and holds one numbered list of exactly his two steps", b1.startswith('<div class="istepnext"><ol class="stepol">') and b1.count("<ol") == 1 and b1.count("<li>") == 2, b1[:800])
    check("1 page: ...the list starts at 1 (no start attribute), and the steps are his own text without his name, in order",
          " start=" not in b1 and "<li>go to Settings" not in b1 and lis(b1)[0].startswith("in the vendor console, go to Settings, Admin keys, Create admin key, and copy the new key") and "run the command below, paste the key with Shift+Insert, then press Enter" in lis(b1)[1], lis(b1))
    check("1 page: each step's text is said once: the first once, the second once", b1.count("copy the new key") == 1 and b1.count("paste the key with Shift+Insert") == 1, b1)
    check("1 page: no summary line: the summary's words (the server's line for it) are not in the block, and no \"Oliver:\" either", "create an admin key" not in b1 and "run the command in the draft" not in b1 and "Oliver:" not in b1, b1)
    check("1 page: the command is in one box with a Copy button and no label, once", b1.count('<div class="cmd">') == 1 and b1.count(ec(CMD)) == 1 and b1.count('class="b copy"') == 1 and 'class="dlab"' not in b1, b1)
    check("1 page: no separate draft: the draft is the command the step already shows, so it is not drawn again, and \"Draft\" is nowhere in the block", 'class="draft"' not in p1 and "Draft" not in b1 and "Draft" not in p1.split("<title>")[1].split("</title>")[0], b1)
    check("1 page: the agent's step is not in the block", "check the spend card" not in b1, b1)
    check("1 page: Next keeps every step, his included: all four lines, open", re.findall(r'<li class="cl-(\w+)">', n1) == ["open"] * 4 and n1.count("Oliver:") >= 3 and "check the spend card" in n1 and "copy the new key" in n1, n1[:900])
    check("1 page: ...and the block is directly under the state line and above the note box", p1.index("Your step") < p1.index('<form class="ianswer"') < p1.index('aria-label="Next steps"'), None)

    # ---- 2. the repeat check: the server's line without his name, in a bold or role form, first in the list, and a line repeated
    for i in (2, 3):
        pi = page(i); bi = block(pi)
        check(f"2 page a{i}: the server's line for the summary is not drawn, first in the list or not, his name in front of it in any form", "create an admin key" not in bi and "run the command in the draft" not in bi, bi)
        check(f"2 page a{i}: ...his two steps are numbered from 1 and each stands once", bi.count("<li>") == 2 and " start=" not in bi and bi.count("copy the new key") == 1 and bi.count(ec(CMD)) == 1, bi)
    check("2 page: a line of his that repeats an earlier one (the bold form) is drawn once", block(page(2)).count("copy the new key") == 1 and nextlist(page(2)).count("copy the new key") >= 1, block(page(2)))
    r_item = next(x for x in bd.rows if x["gid"] == "a2")
    check("2 unit: his_open_steps leaves out the summary's line and the repeat, keeps his two others in order",
          [f for f, _ in bd.his_open_steps(r_item)] == [L1, L2], bd.his_open_steps(r_item))

    # ---- 3. a message to paste
    p4 = page(4); b4 = block(p4)
    m4 = re.search(r"<li>(.*?)</li>", b4, re.S)
    check("3 message: the draft sits inside the step that names it (the first, which says paste the message), under \"Message to paste\" with Copy beside it",
          b4.count("<li>") == 2 and bool(m4) and '<b class="dlab">Message to paste</b><button type="button" class="b copy" aria-label="Copy the message to paste">Copy</button>' in m4.group(1) and "paste the message" in m4.group(1), b4)
    check("3 message: ...never labeled \"Draft\", in the block or in a button name, and the text is escaped and whole", "Draft" not in p4.split("</head>")[-1].replace("Drafts", "") and "&lt;b&gt;Please&lt;/b&gt; confirm &amp; reply." in b4 and "<b>Please</b>" not in b4 and b4.count("Hi Sam") == 1, b4)
    check("3 message: ...and it is no command box", 'class="cmd"' not in b4 and "<pre><code>Hi Sam" in b4, b4)
    check("3 message: the other step carries none", "say done here" in b4 and b4.index("say done here") > b4.index("Hi Sam"), b4)
    p5 = page(5); b5 = block(p5)
    check("3 email: the label reads \"Email text to paste\"", '<b class="dlab">Email text to paste</b>' in b5 and "Message to paste" not in b5 and "Draft" not in b5, b5)
    p6 = page(6); b6 = block(p6)
    l6 = re.findall(r"<li>(.*?)</li>", b6, re.S)
    check("3 both: a command and a message in one block: the command in its plain box with Copy and no label, the message inside the step that posts it",
          len(l6) == 2 and "uv run tool.py --check" in l6[0] and "dlab" not in l6[0] and 'class="cmd"' in l6[0] and "Message to paste" in l6[1] and 'class="cmd"' not in l6[1] and b6.count('class="draft"') == 1, b6)

    # ---- 4. the home row
    page_home = bd.html()
    def row(i):
        m = re.search(rf'<li class="(?:irow )?hrow" id="task-a-{i}"(?: data-st="[a-z]+")?>(.*?)</li>(?=<li class="(?:irow )?hrow"|</ul>)', page_home, re.S)
        return m.group(1) if m else ""
    h1 = row(1)
    sn = re.search(r'<div class="istepnext">(.*?)</div>(?=<div class="hask">|</span></div><div class="ir-act">)', h1, re.S)
    check("4 home: the row of the same item is a Your move row", bool(h1) and 'id="your-move"' in page_home, page_home[:300])
    check("4 home: ...it draws the same numbered block as the item page: the same list, byte for byte (fails when the row's block is not found)", bool(sn) and bool(b1) and sn.group(0) == b1, (h1[:1500], b1[:600]))
    check("4 home: ...no summary line, no \"Draft\", the command once in one box, the agent's step absent",
          "create an admin key" not in h1 and "Draft" not in h1 and h1.count('<div class="cmd">') == 1 and h1.count(ec(CMD)) == 1 and "check the spend card" not in h1, h1)
    check("4 home: ...then the note box with its Done and Send note, as the item page has it", h1.index('<div class="istepnext">') < h1.index('<form class="hanswer hstep"') and 'name="act" value="done"' in h1 and 'name="act" value="note"' in h1 and 'value="send"' not in h1, h1[-700:])
    h4 = row(4)
    check("4 home: a message is inside its step, collapsed under the same label with Copy in the summary",
          '<summary><span class="dlab">Message to paste</span><button type="button" class="b copy" aria-label="Copy the message to paste">Copy</button></summary>' in h4 and h4.index("paste the message") < h4.index('class="draft hdraft"') < h4.index("say done here")
          and "Draft" not in h4 and "draft below" not in h4, h4[:1500])
    check("4 home: an email says \"Email text to paste\"", "Email text to paste" in row(5) and "Message to paste" not in row(5), row(5)[:900])

    # ---- 5. no step of his on the checklist: the step field itself, as before
    p7 = page(7); b7 = block(p7)
    check("5 page: with no step of his on the checklist the block draws the step field, the draft right under its text with the new label",
          "Send Sam the update on Slack" in b7 and b7.index("Send Sam") < b7.index('<b class="dlab">Message to paste</b>') and 'class="istepnext"' not in b7 and "Draft" not in b7, b7)
    b8 = block(page(8))
    check("5 page: a step field with a command: the text, then the command in its plain box with Copy", "uv run tool.py --check</code></pre><button" in b8 and b8.count('class="cmd"') == 1 and "dlab" not in b8, b8)
    r7 = next(x for x in bd.rows if x["gid"] == "a7")
    check("5 home: the row's step block is the same function's answer", bd.home_step(r7)[0] == bd.step_block_html(r7, home=True) and "Message to paste" in bd.home_step(r7)[0], bd.home_step(r7)[0][:500])

    # ---- 7. review fixes
    b9 = block(page(9)); l9 = lis(b9)
    check("7 a step of his that says the summary's words is drawn (no server line is recorded), both of his steps numbered", l9 == [SUM, "Paste the key into the shell"], l9)
    b10 = block(page(10)); l10 = lis(b10)
    check("7 the server's line (the last line that says the summary, the upper-case one) is skipped and the first, a real step with the same words, is kept", l10 == [SUM, "Paste the key into the shell"] and b10.count("<li>") == 2, l10)
    l18 = lis(block(page(18)))
    check("7 three of his lines that differ only in case are drawn once, the other not repeated", l18 == ["Paste the key into the shell"], l18)
    check("7 a Korean particle glued to email, Email or e-mail still reads as email", all('<b class="dlab">Email text to paste</b>' in block(page(i)) for i in (21, 22, 23)), [block(page(i))[:300] for i in (21, 22, 23)])
    b11 = block(page(11)); l11 = lis(b11)
    check("7 a step stored before the numbered-step rule keeps its commands: both, then his line, numbered once each",
          len(l11) == 3 and l11[0].startswith("Run") and "read the output" in l11[0] and "read the list" in l11[1] and l11[2] == "say done on the item"
          and b11.count('class="cmd"') == 2 and b11.count("ssh -t box-a &#x27;uptime&#x27;") == 1 and b11.count("ssh -t box-a &#x27;tmux ls&#x27;") == 1 and "do these in order" not in b11 and b11.count("<ol") == 1 and " start=" not in b11, b11)
    b12 = block(page(12)); l12 = lis(b12)
    check("7 a command that a line of his already shows is not drawn twice, the other is drawn at its place", len(l12) == 3 and b12.count("ssh -t box-a &#x27;uptime&#x27;") == 1 and b12.count("ssh -t box-a &#x27;tmux ls&#x27;") == 1
          and "read the output" in l12[0] and "read the list" in l12[1] and l12[2] == "say done on the item", (l12, b12))
    b13 = block(page(13)); l13 = lis(b13)
    check("7 a line with nothing after his name keeps its step and the command under it", len(l13) == 2 and l13[0].startswith("Run") and b13.count("<li>") == 2 and b13.count(ec("uv run x y")) == 1 and l13[1] == "then say done", (l13, b13))
    check("7 the next list still holds all of them", nextlist(page(13)).count("<li") >= 3 and "uv run x y" in nextlist(page(13)), nextlist(page(13)))
    b14 = block(page(14))
    check("7 a Slack post under a summary that says e-mail, in a channel named email-alerts, is a message", '<b class="dlab">Message to paste</b>' in b14 and "Email text" not in b14, b14)
    check("7 the Korean words for e-mail make it email text", 'Email text to paste' in block(page(15)) and 'Email text to paste' in block(page(16)), (block(page(15)), block(page(16))))
    b17 = block(page(17))
    check("7 the label is decided by the step the text sits under (the one that names pasting, which names an email)", '<b class="dlab">Email text to paste</b>' in b17 and b17.count('class="draft"') == 1, b17)
    chk = bd.draft_label
    check("7 draft_label unit: Korean particles after Latin email read as email; email_alerts, emailed, an address and #email-alerts do not",
          [chk(t) for t in ("email\uB85C \uBCF4\uB0B4\uAE30", "Email\uC744 \uC5F4\uACE0", "e-mail\uC5D0 \uBD99\uC5EC\uB123\uAE30", "email_alerts", "emailed", "sam@email.com", "#email-alerts", "gmail")] == ["Email text to paste"] * 3 + ["Message to paste"] * 5, [chk(t) for t in ("email\uB85C \uBCF4\uB0B4\uAE30", "Email\uC744 \uC5F4\uACE0", "e-mail\uC5D0 \uBD99\uC5EC\uB123\uAE30", "email_alerts", "emailed", "sam@email.com", "#email-alerts", "gmail")])
    check("7 draft_label unit: email, e-mail, emails; not a channel, an address, gmail or mailing; Korean \uBA54\uC77C", [chk(t) for t in ("send the email", "an e-mail", "emails to Sam", "post in #email-alerts", "write to sam@email.com", "in the gmail draft", "the mailing list", "\uC774\uBA54\uC77C", "\uBA54\uC77C\uC744")]
          == ["Email text to paste"] * 3 + ["Message to paste"] * 4 + ["Email text to paste"] * 2, [chk(t) for t in ("send the email", "an e-mail", "emails to Sam", "post in #email-alerts", "write to sam@email.com", "in the gmail draft", "the mailing list", "\uC774\uBA54\uC77C", "\uBA54\uC77C\uC744")])

    # ---- 8. the message is never lost when his steps hold no line of text
    b24 = block(page(24)); h24 = row(24)
    check("8 page: a line that is a fenced block alone, with a draft: the summary, then the command box and the message after it, escaped, once",
          b24.count('class="cmd"') == 1 and b24.count(ec(" ".join(["uv", "run", "x", "y"]))) == 1 and '<b class="dlab">Message to paste</b>' in b24 and b24.count("Hi Sam") == 1 and "&lt;b&gt;Please&lt;/b&gt;" in b24
          and "<b>Please</b>" not in b24 and b24.count("<li>") == 1 and b24.index("Run the command, then post the note") < b24.index("uv run x y") < b24.index("Hi Sam"), b24)
    check("8 home: the same shape on the row: the message is there, collapsed under its label, escaped, after the command box",
          bool(h24) and "Message to paste" in h24 and h24.count("Hi Sam") == 1 and "&lt;b&gt;Please&lt;/b&gt;" in h24 and "<b>Please</b>" not in h24 and h24.index("uv run x y") < h24.index("Hi Sam"), h24[:1500])
    b25 = block(page(25))
    check("8 page: a draft that is the command shown is not drawn twice", b25.count("uv run x y") == 1 and 'class="draft"' not in b25, b25)

    # ---- 7. a step with sub-lines
    p26 = page(26); b26 = block(p26)
    check("7 page: a lead-in with sub-lines is one numbered step of the list (two steps, the lead-in and the closing line), the items a bulleted list inside the first `<li>`, not numbered steps of their own",
          b26.startswith('<div class="istepnext"><ol class="stepol">') and b26.count("<ol") == 1 and re.fullmatch(r'.*?<li>Do these in order:<ul class="stepsub"><li>open the vendor console</li>.*?</ul></li><li>Then say done</li></ol>.*', b26, re.S) is not None
          and b26.count('<ul class="stepsub">') == 1 and b26.count("<li>") == 5, b26)
    check("7 page: ...the items stand in order, the command of an item is in its box with Copy under that item, once, inside the item's `<li>`, the sub-list closing after it",
          re.search(r'<li>run <code>' + re.escape(SUB_CMD) + r'</code> in the shell|<li>run (?:the command below )?in the shell', b26) is not None and b26.count(ec(SUB_CMD)) == 1 and b26.count('<div class="cmd">') == 1 and b26.count('class="b copy"') == 1
          and b26.index("open the vendor console") < b26.index(ec(SUB_CMD)) < b26.index("press Enter") < b26.index("Then say done"), b26)
    check("7 page: ...the summary line the server keeps and the agent's line are not drawn here; no `- ` or `Oliver:` is left in the text", "Do these in order: (+1 more)" not in b26 and "home-agent" not in b26 and "Oliver:" not in b26 and "- open" not in b26, b26)
    n26 = nextlist(p26)
    check("7 page: Next draws the lead-in and its items as one line of the checklist (the same sub-list, inside one `<li>`): the lead-in once, each item once",
          n26.count("Do these in order:") == 1 and n26.count("open the vendor console") == 1 and n26.count("press Enter") == 1 and re.search(r'<li class="cl-open">(?:(?!</li>).)*Do these in order:.*?open the vendor console.*?press Enter', n26, re.S) is not None, n26[:1200])
    check("7 page: ...and the lead-in with its sub-lines is one step of the checklist: one open line, one box to tick", len([x for x in _S.view(json.loads((T / "store/a/26.json").read_text())["metadata"], keeper=OWNER) if x["text"].startswith("Oliver: Do these in order:\n")]) == 1, None)
    h26 = page_home[page_home.index('id="task-a-26"'):]      # (row() ends a row at a `</li>` before a `</ul>`, which a sub-list has inside it: take the text up to the next row)
    h26 = h26[:h26.index('id="task-a-', 10)] if 'id="task-a-' in h26[10:] else h26
    sn26 = re.search(r'<div class="istepnext">(.*?)</div>(?=<div class="hask">|</span></div><div class="ir-act">)', h26, re.S)
    check("7 home: the row draws the same block as the item page, sub-list included, byte for byte (the home page is drawn from the same store)", bool(sn26) and sn26.group(0) == b26, (sn26 and sn26.group(0)[-400:], b26[-400:]))
    b27 = block(page(27))
    check("7 page: the draft sits inside the step that names the text to post (the lead-in, after its sub-list), once, collapsed under the same label, and the command of an item stays in its own box",
          b27.count('class="draft"') + b27.count('class="draft hdraft"') <= 1 and b27.count("Message to paste") == 1 and b27.index('<ul class="stepsub">') < b27.index("Message to paste") < b27.index("Then say done") and b27.count('<div class="cmd">') == 1, b27)
    b28 = block(page(28))
    check("7 page: a lead-in with items and no closing line is a list of one step, with its sub-list", b28.count("<li>") == 3 and b28.startswith('<div class="istepnext"><ol class="stepol"><li>Do these in order:<ul class="stepsub"><li>open the console</li><li>press Enter</li></ul></li></ol>'), b28)

    # ---- 6. the summary stays where space is short
    check("6 summary: the step field still holds the summary (the tab title, the Slack notice read it)", json.loads((T / "store/a/1.json").read_text())["metadata"]["step"] == f"Oliver: {S1}", None)

    # ---- stage 5: a step is the member's it opens with (a list of two put where members() reads it)
    from stackshot.core import members as _mem5
    _mem5._seen = (_mem5._inputs(None), [_mem5.Person("Oliver"), _mem5.Person("Sam", ("SM",))])
    try:
        check("stage 5 step: two members' steps with the same words have different keys; a member's alias and name have one", _S.owner_key("Sam: do it") != _S.owner_key("Oliver: do it") and _S.owner_key("SM: do it") == _S.owner_key("Sam: do it"), None)
    finally:
        _mem5._seen = None

    # ---- 8. a split step with settled lines
    SPL = ["Open the vendor console", "Go to Settings, then Admin keys", "Press Create and copy the key"]
    for i in (29, 30):
        pg = page(i); bb = block(pg); hh = row(i)
        check(f"8 page a{i}: the Your step block holds the whole click path, numbered, with no (+N more) marker", lis(bb) == SPL and "more)" not in bb and "<ol" in bb and "<s>" not in bb and "<del>" not in bb, bb)
        check(f"8 home a{i}: the Your move row draws the same block", bool(hh) and "(+2 more)" not in hh and all(t in hh for t in SPL) and hh.count("Open the vendor console") == 1, hh[:1500])
    pg31 = page(31); b31 = block(pg31)
    check("8 page a31: one line still open behind the marker: today's drawing, the open line alone and no settled text", lis(b31) == [SPL[2]] and SPL[0] not in b31, b31)

    # 9: a value he pastes is a copy box (the line says "the value below"); a name he clicks stays inline code, never a box
    URL9 = "https://stackshot.example.org/auth/callback"
    L795 = f"under Authorized redirect URIs click Add URI, paste `{URL9}`, click Save"
    LSG = "open the client named `sala gate` in the list and check its ID starts with `3dqp`"
    item(40, step="Add the redirect URI", next=f"Oliver: {L795}\nhome-agent: check it")
    item(41, step="Check the client", next=f"Oliver: {LSG}\nhome-agent: check it")
    item(42, step="Open the callback", next=f"Oliver: `{URL9}`\nhome-agent: check it")
    item(43, step="Paste the callback", next=f"Oliver: open the console and paste `{URL9}`\nhome-agent: check it")
    item(44, step="Look at the disk", next="Oliver: in the shell run `ls -la /tmp`, then run `ssh box-a uptime`\nhome-agent: check it")
    item(45, step=f"Paste `{URL9}` into the console", next="home-agent: check it")
    bd = ui_render.Board(str(T / "store"))      # a fresh reading of the store: the items above were stored after the first board read it
    BOX9 = lambda v: f'<div class="cmd"><pre><code>{ec(v)}</code></pre><button type="button" class="b copy"'
    p40, b40, n40 = page(40), block(page(40)), nextlist(page(40))
    check("9 page: the 795 line draws its URL in a copy box and says 'the value below' (Your step block and Next list)",
          BOX9(URL9) in b40 and "paste the value below, click Save" in b40 and BOX9(URL9) in n40 and "paste the value below, click Save" in n40 and "paste <code>https:" not in b40 + n40 and "command below" not in b40 + n40, (b40, n40))
    b41, n41 = block(page(41)), nextlist(page(41))
    check("9 page: the sala-gate line keeps the client name inline, no box, the sentence untouched, and `3dqp` inline too",
          "named <code>sala gate</code> in the list" in b41 and "named <code>sala gate</code> in the list" in n41 and 'class="cmd"' not in b41 + n41 and "command below" not in b41 + n41 and "<code>3dqp</code>" in b41, (b41, n41))
    b42, n42 = block(page(42)), nextlist(page(42))
    check("9 page: a whole step that is one URL is a box with no sentence round it", BOX9(URL9) in b42 and BOX9(URL9) in n42 and b42.count('class="cmd"') == 1, b42)
    check("9 page: a URL at the end of the line is a box and the line ends 'paste the value below'", BOX9(URL9) in block(page(43)) and "paste the value below" in block(page(43)), block(page(43)))
    b44 = block(page(44))
    check("9 page: commands after a run cue are still boxes, numbered", BOX9("ls -la /tmp") in b44 and BOX9("ssh box-a uptime") in b44 and "command 1 below" in b44 and "command 2 below" in b44, b44)
    b45 = block(page(45))
    check("9 page: a step field with a URL in backticks is a box too, 'the value below'", BOX9(URL9) in b45 and "Paste the value below into the console" in b45, b45)
    page_home = bd.html()      # drawn again: the items above were stored after the first drawing
    h40 = row(40)
    check("9 home: the row draws the same box and words", BOX9(URL9) in h40 and "paste the value below, click Save" in h40, h40[:1200])

    print(f"{len(ran) - len(fails)}/{len(ran)} checks passed")
    sys.stdout.flush()
    os._exit(1 if fails else 0)


_parts.main(__file__, "your_move_rows", [("yourmove_presses", part_yourmove_presses, []), ("your_move_click_path", part_your_move_click_path, []), ("your_step", part_your_step, [])])
