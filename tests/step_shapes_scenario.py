"""An item's steps: the plan steps of a project page, a long step put into the board's shape, the owner's steps on a checklist and the order every reader takes them in.

Each part below was a suite of its own; tests/_parts.py runs each in a child process of its own (a fresh interpreter, scratch folder and config), so no part sees another's state.

    tests/run-suite step_shapes  -> exit 0 / 1"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _parts, _env


def part_plan_steps():
    """Scenario test for the plan steps on a project's details page (web/plan_steps.py, ui/render_panel.py plan_html, routing_html) — made-up data, a temp folder, no live store, no network.

Covers:
  * the parser: a `Plan` heading's list items and sub-headings are steps, a step names its items as board#N, prose, nested details, fenced code and other sections are not steps;
  * the details page draws a Plan section, each step that links an item beside that item's live state (Your move / On agent / Waiting, Done / Dropped, and the mover), read from the store on every draw;
  * a state change on the item shows at the next draw with the page untouched; no status word is ever written to the page by the server;
  * a page with no plan draws no Plan section, and a step that names no item (or an id that is no item) draws plain.

    tests/run-suite step_shapes        -> exit 0 / 1"""
    import html as _html, json, logging, os, pathlib, re, shutil, subprocess, sys, time
    from urllib.parse import quote, urlsplit

    SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
    import _scratch
    tmp = _scratch.mkdtemp(prefix="boardtest-"); T = pathlib.Path(tmp)
    BOARD = "https://board.example.org"
    EMAIL = "user@example.org"
    toml = pathlib.Path(STACK, "stackshot.example.toml").read_text(encoding="utf-8")
    for pat, rep in ((r'(?m)^prefixes = .*$', 'prefixes = ["[work] ", "[home] "]'), (r'(?m)^board_url = "[^"]*"', f'board_url = "{BOARD}"'),
                     (r'(?m)^base_url = "[^"]*"', f'base_url = "{BOARD}"'),
                     (r'(?m)^emails = \[[^\]]*\]', f'emails = ["{EMAIL}"]'), (r'(?m)^ui_open = true', 'ui_open = false'), (r'(?m)^panel = true', 'panel = false')):
        toml, n = re.subn(pat, rep, toml); assert n == 1, pat
    _env.write(tmp, toml)      # never the host's sala store (session links off)
    os.environ.update(STACKSHOT_FLEET_DIR=f"{tmp}/fleet"); os.environ.pop("STACKSHOT_URL", None)
    for d in ("store/a", "fleet/a", "state/anchor-hub", "state/site", "secrets", "touch", "repo", "brain/projects"): (T / d).mkdir(parents=True)
    A, X, B, Y = ("22222222-2222-4222-8222-222222222222", "33333333-3333-4333-8333-333333333333", "44444444-4444-4444-8444-444444444444",
                  "55555555-5555-4555-8555-555555555555")
    (T / "state/site/favicon.svg").write_text('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64"/>')
    (T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "box-a", "claude": "1.0.0"}))
    (T / "fleet/a/sessions.json").write_text(json.dumps({u: {"name": n, "machine": "a", "url": "", "seen": "x"} for u, n in
                                                          ((A, "alpha-main"), (X, "alpha-x"), (B, "beta-main"), (Y, "beta-x"))}))
    def page_entry(name, agents): return {"title": name.title(), "name": name.title(), "org": "work", "tags": [], "type": "project", "session": agents[0], "status": "active", "board": [], "board_row": False,
                                          "updated": 1, "mirror": "https://example.invalid/" + name, "agents": {a: "builds" for a in agents}}
    (T / "store/projects.json").write_text(json.dumps({"pages": {"projects/alpha": page_entry("alpha", ["alpha-main", "alpha-x"]),
                                                                  "projects/beta": page_entry("beta", ["beta-main", "beta-x"])}}))
    for k, v in (("alpha", "ALPHA"), ("beta", "BETA")):
        (T / f"brain/projects/{k}.md").write_text(f"---\ntitle: {k.title()}\n---\n# {k.title()}\n\n## Current state\n\n{v}-STATE.\n\n<!-- timeline -->\n- 2026-10-01 | old\n")

    for d in ("store/g", "store/a", "fleet/a", "state/anchor-hub", "state/site", "secrets", "touch", "repo", "brain/projects"): (T / d).mkdir(parents=True, exist_ok=True)
    now0 = time.time()
    B = "board" + "#"      # the id form is built here, so no literal item id stays in this file
    def item(i, owner=A, status="open", **meta):
        su = now0 - 3600
        (T / f"store/g/{i}.json").write_text(json.dumps({"id": str(i), "subject": f"[work] step item {i}", "description": "- A thing\n- It lives here\n- Finished when it works", "status": status,
                                                           "updated": su, "state_updated": su, "confirmed": su,
                                                           "metadata": {"owner": owner, "project": "projects/alpha", "next": "alpha-main: do the step", "needs": ["alpha-main"], "state": "doing", "mover": "alpha-main", **meta}}))
    item(7); item(8, status="completed", outcome="done", reason="the change is live"); item(9, status="completed", outcome="dropped", reason="not wanted")
    (T / "store/next-id").write_text("100"); (T / "store/anchors.json").write_text("{}")
    PAGE = ("---\ntitle: Alpha\n---\n# Alpha\n\n## Current state\n\nALPHA-STATE, see " + B + "7 in prose.\n\n## Plan\n\nThe plan in prose names " + B + "9 and is no step.\n\n"
            "1. Stage one: the loader, " + B + "8\n2. Stage two: the switch, " + B + "7\n   - a detail of stage two\n3. Stage three: the wait, no item yet\n4. Stage four: an unknown item, " + B + "555\n"
            "- [ ] Stage five: two items, " + B + "7 and " + B + "9\n```\n- not a step " + B + "7\n```\n\n## Notes\n\n- a bullet of another section, " + B + "8\n\n<!-- timeline -->\n- 2026-10-01 | old\n")
    (T / "brain/projects/alpha.md").write_text(PAGE)
    sys.path.insert(0, STACK); logging.disable(logging.INFO)
    fails = []; ran = []
    def check(name, cond, got=None):
        ran.append(name)
        if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:900]}" if got is not None else ""))

    from stackshot.web import plan_steps
    ct = PAGE.split("<!-- timeline -->")[0]
    st = plan_steps.steps(ct)
    check("the parser reads the Plan section's five list steps and nothing else", [t.split(":")[0] for t, _ in st] == ["Stage one", "Stage two", "Stage three", "Stage four", "Stage five"], st)
    check("a step names its items as board#N, once each, in order", [r for _, r in st] == [["" + B + "8"], ["" + B + "7"], [], ["" + B + "555"], ["" + B + "7", "" + B + "9"]], st)
    check("no plan: no steps", plan_steps.steps("## Current state\n\n- a " + B + "7 line\n") == [] and plan_steps.steps(None) == [] and plan_steps.steps("") == [])
    check("a sub-heading that names an item is a step, one that names none is not; the section ends at the next heading of its level",
          plan_steps.steps("## Plan\n### Stage 1 " + B + "3\n### Details\n- a step\n## After\n- " + B + "4\n") == [("Stage 1 " + B + "3", ["" + B + "3"]), ("a step", [])])
    check("a step line is cut at the limit", len(plan_steps.steps("## Plan\n" + "- x\n" * 500)) == plan_steps.MAX_STEPS)

    from stackshot.web.ui import render as r2
    def draw():
        return r2.Board(str(T / "store")).routing_html("projects/alpha")
    html = draw()
    sec = html.split('data-fold="project.plan"', 1)[1].split("</details>", 1)[0] if 'data-fold="project.plan"' in html else ""
    check("the details page has a Plan section, before Items", bool(sec) and html.index('data-fold="project.plan"') < html.index('data-fold="project.items"'), html[:300])
    check("five steps are drawn", sec.count("<li>") == 5, sec)
    lis = [x.split("</li>")[0] for x in sec.split("<li>")[1:]]
    check("the done item's step reads Done", "Stage one" in lis[0] and "Done" in lis[0], lis[0])
    check("the open item's step reads its live state and its mover", "Stage two" in lis[1] and "pstate" in lis[1] and "alpha-main" in lis[1] and "Done" not in lis[1], lis[1])
    check("a step with no item is drawn plain", "Stage three" in lis[2] and "pstate" not in lis[2], lis[2])
    check("an id that is no item is drawn plain", "Stage four" in lis[3] and "pstate" not in lis[3], lis[3])
    check("a step with two items has a state for each", lis[4].count("pstate") >= 2 and "Done" not in lis[4].split("Dropped")[0] and "Dropped" in lis[4], lis[4])
    check("the details of a step, the prose and the other sections are no steps", "a detail of stage two" not in sec and "in prose" not in sec and "another section" not in sec and "not a step" not in sec, sec)
    # the live state follows the item, the page untouched
    before = (T / "brain/projects/alpha.md").read_text()
    item(7, status="completed", outcome="superseded", reason="replaced")
    html2 = draw(); sec2 = html2.split('data-fold="project.plan"', 1)[1].split("</details>", 1)[0]
    l2 = [x.split("</li>")[0] for x in sec2.split("<li>")[1:]]
    check("closing the item changes its step at the next draw (superseded), the page file untouched", "Superseded" in l2[1] and (T / "brain/projects/alpha.md").read_text() == before, l2[1])
    # a page with no plan draws no section
    (T / "brain/projects/alpha.md").write_text("---\ntitle: Alpha\n---\n# Alpha\n\n## Current state\n\nALPHA-STATE.\n\n<!-- timeline -->\n")
    check("a page with no plan draws no Plan section", 'data-fold="project.plan"' not in draw())

    print(f"\n{len(ran) - len(fails)}/{len(ran)} checks passed")
    sys.exit(1 if fails else 0)



def part_step_split():
    """Scenario test for a long step of the owner's put into the shape the board draws, and for a reword of his step done as drop plus add — fixture data, the tools called in-process, no live store, no network.

Covers: step_split (the pure part): a step of about 280 characters with seven actions written as a chain of sentences comes out as a summary of at most 90 characters (the first action and `(+6 more)`) and seven lines that
open with his name, each within the line limit, every word of the original in them, and the same again from the output (idempotent); a short step, one action, a numbered step and a step with a fenced block are left as they
are; an inline numbered list (`1) … 2) …`) is cut at its items; a clause over the line limit on its own is cut at a comma and every word stays; nothing is cut inside a code span or after an abbreviation.
Through update: step=<the long text> stores the summary as the step (your-step) and adds the seven lines to next, written by the sender, beside the server's own line for the summary, and the reply says "split into a summary and 7
lines"; the board's list for his step (render.your_steps) holds the seven actions; sent again, the same text changes nothing and adds no second set; a short step is untouched and says nothing; a long line of his in next
(`<owner>: …` with several actions) is split into one line per action and the reply says so, while a line that is an open step already, a line of another actor and one whole command in backticks are left as they are; a create
with a long line of his splits it. A reword of one of his lines (a line a session wrote) is done as drop plus add, whoever wrote it: the old line shows as dropped, the new words are an open line at the end, the reply says so,
and a reword whose new words are long and carry several actions splits them as well; a reword of the line the server keeps from step= is the new step text (the line is made again and the old one dropped); a reword of the line the server
keeps from an ask is refused, naming the ask; done and dropped keep their rules for his step (done is refused); a reword of a session's own line (not his) keeps its rules (another session's line, old words with progress added).

    tests/run-suite step_shapes        → exit 0 / 1"""
    import json, logging, os, pathlib, re, subprocess, sys, time

    SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
    import _scratch, _instance
    tmp = _scratch.mkdtemp(prefix="stepsplittest-"); T = pathlib.Path(tmp)
    BOARD = "https://board.example.org"


    def write_toml():
        toml = _instance.apply(_instance.base_toml())
        for pat, rep in ((r'(?m)^prefixes = .*$', 'prefixes = ["[work] ", "[home] "]'), (r'(?m)^board_url = "[^"]*"', f'board_url = "{BOARD}"'),
                         (r'(?m)^base_url = "[^"]*"', f'base_url = "{BOARD}"'),
                         (r'(?m)^ui_open = true', 'ui_open = false'), (r'(?m)^sync = false', 'sync = true'), (r'(?m)^issues_repo = ""', 'issues_repo = "o/r"'),
                         (r'(?m)^api_url = "[^"]*"', 'api_url = "http://127.0.0.1:9"'), (r'(?m)^token_file = ""', f'token_file = "{tmp}/github.token"')):
            toml, n = re.subn(pat, rep, toml); assert n == 1, pat
        _env.write(tmp, toml, person=True)      # never the host's session store (session links off)


    write_toml()
    (T / "github.token").write_text("test-token\n")
    os.environ.update(STACKSHOT_FLEET_DIR=f"{tmp}/fleet"); os.environ.pop("STACKSHOT_URL", None)
    for d in ("store/a", "fleet/a", "brain/projects", "secrets"): (T / d).mkdir(parents=True)
    OWNER = "00000000-0000-4000-8000-000000000001"
    AGENT = "00000000-0000-4000-8000-000000000002"
    OTHER = "00000000-0000-4000-8000-000000000003"
    now = time.time()
    (T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "testbox", "claude": "1.0.0"}))
    (T / "fleet/a/sessions.json").write_text(json.dumps({OWNER: {"name": "home-here", "machine": "a", "seen": now}, AGENT: {"name": "home-agent", "machine": "a", "seen": now}, OTHER: {"name": "home-other", "machine": "a", "seen": now}}))
    (T / "store/projects.json").write_text(json.dumps({"pages": {"projects/alpha": {"title": "Alpha", "name": "Alpha", "org": "home", "tags": [], "type": "project",
                                                                                    "session": "home-agent", "role": "mark", "agents": {"home-agent": "does the work"}, "back_agents": {"home-agent": "does the work"}, "status": "active", "board": [], "board_open": 0}}}))
    DESC = "- Goal: A thing, finished when it works"
    ASK = "Decide: whether to ship it now · Recommend: ship · Stakes: a day either way · By: no date"
    OPTS = [{"label": "Wait", "line": "Wait for the next release", "recommended": False}, {"label": "Ship", "line": "Ship it now as it is", "recommended": True}]
    def item(i, status="open", **meta):
        (T / f"store/a/{i}.json").write_text(json.dumps({"id": str(i), "subject": f"[home] item a{i}", "description": DESC, "status": status,
                                                         "updated": now - 3600, "state_updated": now - 3600, "confirmed": now - 3600,
                                                         "metadata": {"owner": OWNER, "project": "projects/alpha", "needs": ["home-agent"], "next": "home-agent: build it", **meta}}))
    for i in range(1, 40):
        item(i)                                                       # items in the agent's hands
    (T / "store/next-id").write_text("60"); (T / "store/anchors.json").write_text("{}")
    (T / "brain/projects/alpha.md").write_text("---\ntitle: Alpha\n---\n\n# Alpha\n")
    git = lambda *a: subprocess.run(["git", "-C", f"{tmp}/store", "-c", "user.name=t", "-c", "user.email=t@example.invalid", *a], check=True, capture_output=True)
    git("init", "-q"); git("add", "-A"); git("commit", "-q", "-m", "fixture")
    sys.path.insert(0, STACK); logging.disable(logging.INFO)
    fails = []; ran = []
    def check(name, cond, got=None):
        ran.append(name)
        if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:900]}" if got is not None else ""))
    def rd(i): return json.loads((T / f"store/a/{i}.json").read_text())
    def mt(i): return rd(i)["metadata"]

    from stackshot.web import server; from stackshot.web.tools import anchors as _wt_anchors; from stackshot.web.tools import route as _wt_route; from stackshot.model import steps as S; from stackshot.model import nextlines as NL; from stackshot.model import owner_steps as HS
    from stackshot.model import step_split as SS
    from stackshot.model import states as ST
    from stackshot.core import call_log as _CL
    from stackshot.core import config as _cfg
    from stackshot.anchors.anchorhub import core
    os.makedirs(core.ADIR, exist_ok=True)       # the hub's state folder, named by the code's own constant
    from fastmcp.exceptions import ToolError
    from stackshot.web import publish as _web_publish
    from stackshot.web import page_debts as _web_page_debts
    from stackshot.web.tools import create as _wt_create
    from stackshot.web.tools import update as _wt_update
    from stackshot.web.ui import render as ui_render
    from stackshot.service import store as _service_store
    _env.no_publish()
    _web_page_debts._refuse_if_owing = lambda debtor: None        # the page rule is not under test here
    told = []
    _env.notices(lambda gid, owner, note, tag="wake": told.append((gid, owner, note, tag)))
    def refused(name, f, *want, i=None):
        was = rd(i) if i is not None else None
        try:
            out = f(); check(name, False, out)
        except ToolError as e:
            check(name, all(w in str(e) for w in want) and (was is None or rd(i) == was), str(e))
    def send(call):
        """(the reply or the refusal, the fixes the call noted as (kind, line))."""
        tok = _CL.begin()
        try: out = call()
        except ToolError as e: out = e
        finally: fx = _CL.end(tok)
        return out, fx
    def upd(i, **kw): return _wt_update.stackshot_update(f"a{i}", sender="home-agent", **kw)
    def upo(i, **kw): return _wt_update.stackshot_update(f"a{i}", sender="home-other", **kw)
    def st(i): return [(x["status"], x["text"]) for x in S.view(mt(i), keeper=OWNER)]
    def his(i): return [(s, t) for s, t in st(i) if t.startswith("Oliver:")]
    def his_open(i): return [t for s, t in his(i) if s == "open"]
    def words(t): return re.findall(r"\w+", t)
    OPEN = lambda t: ("open", t)

    # seven actions, written as a chain of sentences: choose among models, compare sellers, pay, get a kit, open a link, meet a deadline, report back (neutral words)
    ACTS = ["Choose one of the three models listed on the item", "Compare the sellers of that model and note the best price", "Pay for it by card", "Order the starter kit from that seller",
            "Open the setup link that comes with the kit", "Finish the setup before the end of the month", "Tell the session how it went"]
    LONG = ". ".join(ACTS) + "."
    LINE_ROOM = 200

    # ---- 1. the pure part
    check("the fixture is the shape of the case: one line of about 280 characters, seven actions", 250 <= len(LONG) <= 300, len(LONG))
    got = SS.split_step(LONG, LINE_ROOM)
    check("1 a chain of seven sentences splits into a summary and seven lines", got is not None and len(got[1]) == 7, got)
    summary, lines = got
    check("1 …the summary is the first action and the count of the rest, within 90 characters, and is no copy of the first line",
          summary == f"{ACTS[0]} (+6 more)" and len(summary) <= SS.SUMMARY_MAX and summary != lines[0], summary)
    check("1 …each line opens with his name and holds one action, each within the line limit", lines == [f"Oliver: {a}" for a in ACTS] and all(len(x) <= LINE_ROOM + 20 for x in lines), lines)
    check("1 …every word of the original is in the lines, in order (the full stops are all that is gone)", words(LONG) == words(" ".join(S.without_owner(x) for x in lines)), (words(LONG), lines))
    again = SS.split_step(summary, LINE_ROOM)
    check("1 …idempotent: the summary and each line, fed back, split no further", again is None and all(SS.split_line(x, LINE_ROOM) is None for x in lines), (again, lines))
    check("1 a step of 110 characters or fewer is left as written, however many actions", SS.split_step("Do one thing. Do another. And a third.", LINE_ROOM) is None)
    check("1 one action in more than 110 characters is left as written (no sentence end to cut at)", SS.split_step("Open the page " + "and then keep going with the next part of it, " * 3 + "until it is over", LINE_ROOM) is None)
    NUM = "1. Choose one of the three models listed on the item\n2. Compare the sellers of that model and note the best price\n3. Pay for it by card, then order the starter kit from the same seller and finish the setup"
    check("1 a numbered step (the writer's own structure) is kept as it is", SS.split_step(NUM, LINE_ROOM) is None and SS.actions(NUM, LINE_ROOM) == [])
    check("1 a step with a fenced block is kept as it is", SS.split_step("Run this and read the output.\n```\nls -l\n```\nThen tell the session what it printed, and open the link in the kit leaflet. " * 2, LINE_ROOM) is None)
    INL = "Do these in order: 1) choose one of the three models listed on the item 2) compare the sellers of that model and note the best price 3) pay for it by card and order the starter kit from the same seller"
    inl = SS.actions(INL, LINE_ROOM)
    check("1 inline numbered items under a lead-in that ends with a colon are one action with the items as indented `- ` lines under it (the numbers are the list's own)",
          len(inl) == 1 and inl[0].splitlines()[0] == "Do these in order:" and [x for x in inl[0].splitlines()[1:]] == ["  - choose one of the three models listed on the item", "  - compare the sellers of that model and note the best price",
          "  - pay for it by card and order the starter kit from the same seller"], inl)
    CODE = "Run `ls -l. then cd ..` in the box terminal. Read what it prints, e.g. the file names, and tell the session whether the new build is there, as soon as the box answers at all"
    cd = SS.actions(CODE, LINE_ROOM)
    check("1 nothing is cut inside a code span or after an abbreviation (e.g.)", len(cd) == 2 and cd[0] == "Run `ls -l. then cd ..` in the box terminal" and cd[1].startswith("Read what it prints, e.g. the file names"), cd)
    BIG = ("First choose a model from the list on the item, and compare what each seller says about it on their own pages, and write down the price and the delivery time for each of them, "
           "then pay for the one you picked with a card that works abroad. Second tell the session what you paid.")
    bg = SS.actions(BIG, 100)
    check("1 a clause over the line limit on its own is cut at a comma, every word kept and every piece within the limit", len(bg) >= 4 and all(len(x) <= 100 for x in bg) and words(BIG) == words(" ".join(bg)), bg)
    check("1 one long sentence is one action: it is left as written, never cut mid-sentence", SS.actions("please read this and decide " * 10, LINE_ROOM) == [] and SS.actions(BIG.split(". ")[0], 100) == [], None)
    check("1 the summary of a long first action is cut at a word, with the count, within 90 characters", len(SS.summary_of("word " * 40, 6)) <= 90 and SS.summary_of("word " * 40, 6).endswith(" (+6 more)"), SS.summary_of("word " * 40, 6))

    # ---- 1b. the boundaries, the caps, the spans, the guards (each one a mutant of the code that must fail a check here)
    def two(n):
        """A text of exactly n characters with two sentences."""
        a = "Open the page and read it."
        return a + " " + "x" * (n - len(a) - 2) + "."
    check("1b the fixture is the length it says", all(len(two(n)) == n for n in (60, 100, 110, 111, 160)), [len(two(n)) for n in (60, 100, 110, 111, 160)])
    check("1b SPLIT_OVER is 110 and the cutoff is its own: a step of 110 characters, or of 60 or 100, is left as written even with two sentences",
          SS.SPLIT_OVER == 110 and all(SS.split_step(two(n), LINE_ROOM) is None for n in (60, 100, 110)), SS.SPLIT_OVER)
    check("1b …and a step of 111 or of 160 characters is split into its two sentences", all(len(SS.actions(two(n), LINE_ROOM)) == 2 for n in (111, 160)), [SS.actions(two(n), LINE_ROOM) for n in (111, 160)])
    sent = lambda k: " ".join(f"Do thing number {i} now." for i in range(1, k + 1))
    check("1b the fixture of the action cap is a text of many short sentences within SPLIT_MAX", len(sent(21)) < SS.SPLIT_MAX, len(sent(21)))
    check("1b a text of 20 actions is split, of 21 is left as written (MAX_ACTIONS)", SS.MAX_ACTIONS == 20 and len(SS.actions(sent(20), LINE_ROOM)) == 20 and SS.actions(sent(21), LINE_ROOM) == [], (SS.MAX_ACTIONS, len(SS.actions(sent(21), LINE_ROOM))))
    para = lambda n: " ".join(f"Read the part {i} of the long page and write down what it says about the plan, the price, the date and the name of the seller." for i in range(1, n + 1))
    check("1b a text over SPLIT_MAX characters is left as written however few actions it makes; the same text under it is split", SS.SPLIT_MAX == 2000 and len(para(15)) < SS.SPLIT_MAX < len(para(16))
          and SS.actions(para(16), LINE_ROOM) == [] and len(SS.actions(para(15), LINE_ROOM)) == 15, (len(para(15)), len(para(16))))
    t0 = time.time(); huge = SS.split_step(("Do the next thing there now. " * 2000), LINE_ROOM); el = time.time() - t0
    check("1b a text of 56 KB is left as written, at once (no thousands of lines, no work under the item lock)", huge is None and el < 2, (huge, el))
    BIGCL = "word " * 60000      # 300 KB in one clause with no comma: the space fallback of `_wrap`
    t0 = time.time(); pieces = SS._wrap(BIGCL.strip(), 200); el = time.time() - t0
    check("1b _wrap is linear: a clause of 300 KB is cut in well under 5 seconds, every piece within the limit, every word kept", el < 5 and all(len(x) <= 200 for x in pieces) and words(" ".join(pieces)) == words(BIGCL), (el, len(pieces)))
    LNK = "[the long title of that page](https://example.org/a/page)"
    CSP = "`run the tool with its args`"
    wrap_ok = True; wrap_bad = None
    for pad in range(0, 40):
        clause = ("a " * pad) + "Read " + LNK + " and then " + CSP + " " + "omega " * 12 + "end"
        got = SS._wrap(clause, 60)
        if not (any(LNK in p for p in got) and any(CSP in p for p in got) and words(" ".join(got)) == words(clause)):
            wrap_ok = False; wrap_bad = (pad, got); break
    check("1b _wrap never cuts inside a link or a code span (a space inside either is no place to cut), every word kept", wrap_ok, wrap_bad)
    check("1b _wrap leaves a link longer than the limit whole on a piece of its own", any("[a link with a very long title that goes past the limit by far](http://x.example/y)" in p for p in SS._wrap("Open this now and then " + "[a link with a very long title that goes past the limit by far](http://x.example/y) and then read what is there", 40)), None)
    PLAN = "Pick plan 1) basic or 2) pro on the pricing page and note what each one costs per month. Then tell the session which one you chose and why that one"
    pl = SS.actions(PLAN, LINE_ROOM)
    check("1b a number in a sentence (`plan 1) basic or 2) pro`) is no list: two sentences, the words of the first whole", len(pl) == 2 and pl[0].startswith("Pick plan 1) basic or 2) pro on the pricing page"), pl)
    AFTER = "Read the notice first. 1) choose one of the three models listed on the item 2) compare the sellers of that model and note the best price 3) pay for it by card"
    af = SS.actions(AFTER, LINE_ROOM)
    check("1b …but a list that starts after the end of a sentence is a list: the numbers dropped, the items cut", af[0] == "Read the notice first" and len(af) == 4 and af[1].startswith("choose one of the three models"), af)
    INCODE = "Run `note: 1) a 2) b` in the box terminal and read what it prints there. Then read [the page: 1) first 2) second](http://x.example/y) and tell the session what it said and when"
    ic = SS.actions(INCODE, LINE_ROOM)
    check("1b inline numbers inside a code span or a link are no list items: the span and the link stay whole in their actions", len(ic) == 2 and "`note: 1) a 2) b`" in ic[0] and "[the page: 1) first 2) second](http://x.example/y)" in ic[1], ic)
    JUNK = "Open the page and read the notice that is shown there at the top of it. ; Then tell the session what it said and wait for the answer to come back.; . Done now"
    jk = SS.actions(JUNK, LINE_ROOM)
    check("1b a clause of marks only (`;`, `.`) is no action: every action holds a word, none is dropped with one", len(jk) >= 2 and all(re.search(r"\w", x) for x in jk) and words(" ".join(jk)) == words(JUNK), jk)
    check("1b a line that is not his (another actor's, or none) is not split by split_line", SS.split_line("home-agent: " + LONG, LINE_ROOM) is None and SS.split_line(LONG, LINE_ROOM) is None and SS.split_line("Oliver: " + LONG, LINE_ROOM) is not None, None)
    check("1b the two kinds of fix invite no resend (call_log.NO_RESEND), and the reply line does not say to send again", {"step-split", "step-split-dropped", "step-reworded"} <= set(_CL.NO_RESEND) and "send it again" not in _CL.reply_note([("step-split", "x"), ("step-split-dropped", "z"), ("step-reworded", "y")]), _CL.NO_RESEND)

    UNB = "Open the page now. " + "x" * 215 + " is the code to copy there."
    check("1b L1: a text with a word longer than a line (and a second sentence) is left as written, and says why", 111 <= len(UNB) <= 300 and SS.actions(UNB, LINE_ROOM) == [] and "longer than a line" in SS.skipped(UNB, LINE_ROOM), (len(UNB), SS.skipped(UNB, LINE_ROOM)))
    LBL = "Read [" + "label " * 35 + "](http://x.example/p) at once. Then tell the session what it said there."
    check("1b L1: …a link whose words are longer than a line is no exception", 111 <= len(LBL) and SS.actions(LBL, LINE_ROOM) == [], (len(LBL), SS.actions(LBL, LINE_ROOM)))
    NUR = "Open the page now. Read http://x.example/" + "a" * 230 + " and say so to the session there."
    nu = SS.actions(NUR, LINE_ROOM)
    check("1b L1: …but a naked URL longer than a line is exempt (it counts for nothing): the text is split, every word kept", len(nu) >= 2 and all(len(x) <= LINE_ROOM or "http://" in x for x in nu) and words(" ".join(nu)) == words(NUR), nu)
    CSPAN = "Do it first. Run `" + "x" * 220 + "` and report back to the session."
    check("1b L2: a clause held up by a code span longer than a line is not cut at the spaces around it: the text is left as written, and says why", 111 <= len(CSPAN) <= 300 and SS.actions(CSPAN, LINE_ROOM) == [] and "code span" in SS.skipped(CSPAN, LINE_ROOM), (len(CSPAN), SS.actions(CSPAN, LINE_ROOM)))
    check("1b L3: skipped says nothing for a text that is split, a short one and a one-action one", SS.skipped(LONG, LINE_ROOM) == "" and SS.skipped("short one. and two.", LINE_ROOM) == "" and SS.skipped("please read this and decide " * 10, LINE_ROOM) == "", None)
    check("1b L3: …and names the size and the action count", "2000 characters" in SS.skipped(para(16), LINE_ROOM) and "at most 20 lines" in SS.skipped(sent(21), LINE_ROOM), (SS.skipped(para(16), LINE_ROOM), SS.skipped(sent(21), LINE_ROOM)))

    # ---- 1c. a list under a lead-in is one action with sub-lines
    def sub_of(line): return [x[len(SS.SUB):] for x in line.splitlines()[1:]]
    ITEMS3 = "1) open the setup page of the vendor 2) copy the key from the page into the form 3) press save and look for the green mark"
    N_END = "Please do these things in order: " + ITEMS3 + ". Then tell the session it went well."
    g = SS.split_step(N_END, LINE_ROOM)
    check("1c a lead-in with a colon, three items and a closing sentence: two lines (the lead-in with three sub-lines, then the closing sentence), the summary counts the lines at the top (+1 more), not the sub-lines",
          g is not None and g[0] == "Please do these things in order: (+1 more)" and len(g[1]) == 2 and g[1][0].splitlines()[0] == "Oliver: Please do these things in order:" and sub_of(g[1][0]) == [
          "open the setup page of the vendor", "copy the key from the page into the form", "press save and look for the green mark"] and g[1][1] == "Oliver: Then tell the session it went well", g)
    def kept(text, lines_):       # every word of the text, but the list's own numbers, is in the lines, in order
        return [w for w in words(text) if not w.isdigit()] == [w for w in words(" ".join(S.without_owner(x) for l in lines_ for x in l.splitlines())) if not w.isdigit()]
    check("1c …every word of the text is in the lines, in order (the numbers and full stops are all that is gone)", kept(N_END, g[1]), (words(N_END), g[1]))
    check("1c …the lines are idempotent: a line with sub-lines is the writer's own shape and is never split, the summary splits no further",
          all(SS.split_line(x, LINE_ROOM) is None for x in g[1]) and SS.split_step(g[0], LINE_ROOM) is None, g)
    N_NONE = "Please do these things in order: " + ITEMS3
    g = SS.split_step(N_NONE, LINE_ROOM)
    check("1c a lead-in with items and no closing sentence is one line with three sub-lines, the summary is the lead-in with no count (one top-level line)",
          g is not None and g[0] == "Please do these things in order:" and len(g[1]) == 1 and len(sub_of(g[1][0])) == 3, g)
    N_MANY = "Read the notice first. Then do these, in order: 1) choose one of the three models listed on the item 2) compare the sellers of that model and note the best price. Pay by card. Tell the session how it went."
    g = SS.split_step(N_MANY, LINE_ROOM)
    check("1c of a lead-in of several sentences only the last (the one with the colon) is the parent: the first stands alone, the items go under the second; (+3 more) counts the four top-level lines",
          g is not None and g[0] == "Read the notice first (+3 more)" and [x.splitlines()[0] for x in g[1]] == ["Oliver: Read the notice first", "Oliver: Then do these, in order:", "Oliver: Pay by card", "Oliver: Tell the session how it went"]
          and sub_of(g[1][1]) == ["choose one of the three models listed on the item", "compare the sellers of that model and note the best price"] and all("\n" not in g[1][i] for i in (0, 2, 3)), g)
    N_NOCOLON = "Do these in order. " + ITEMS3 + ". Then tell the session it went well"
    g = SS.split_step(N_NOCOLON, LINE_ROOM)
    check("1c a lead-in with no colon keeps its items at the top level, one line each (no sub-lines)", g is not None and len(g[1]) == 5 and not any("\n" in x for x in g[1]) and g[0] == "Do these in order (+4 more)", g)
    N_ONE = "Do these in order: 1) only one item in the list here and that is all of it. Then report back to the session about it"
    g = SS.split_step(N_ONE, LINE_ROOM)
    check("1c a list of one item is no list: no sub-lines", g is not None and not any("\n" in x for x in g[1]), g)
    N_TWO = "Do these in order: " + "1) alpha thing to do now 2) beta thing to do now" + ". Then tell the session it went well, and say thanks for all the help from the vendor"
    g = SS.split_step(N_TWO, LINE_ROOM)
    check("1c two items are a list", g is not None and len(g[1]) == 2 and sub_of(g[1][0]) == ["alpha thing to do now", "beta thing to do now"], g)
    items_n = lambda n: " ".join(f"{i}) do item number {i} of the list now" for i in range(1, n + 1))
    g19, g20 = SS.split_step("Do these in order: " + items_n(19), LINE_ROOM), SS.split_step("Do these in order: " + items_n(20), LINE_ROOM)
    check("1c the cap of 20 counts every line drawn, sub-lines too: a lead-in with 19 items is split (one line, 19 sub-lines), a lead-in with 20 is left as written", g19 is not None and len(g19[1]) == 1 and len(sub_of(g19[1][0])) == 19 and g20 is None, (g19 and len(g19[1]), g20))
    WRAPPED = "Do these: 1) first read the page that the vendor sent you and write down the code it shows at the top and the date next to it, and also the name 2) copy the key"
    wr = SS.split_step(WRAPPED, 80)
    check("1c an item longer than the line limit is cut at a comma or a space into more sub-lines, every word kept, none over the limit", wr is not None and len(wr[1]) == 1 and len(sub_of(wr[1][0])) >= 3 and all(len(x) <= 80 for x in sub_of(wr[1][0]))
          and kept(WRAPPED, wr[1]), wr)
    CODE_ITEM = "Do these things: 1) read it and note the plan 2) check what `echo a. echo b` prints 3) tell me the result. Then wait for the reply from the session, which comes later"
    g = SS.split_step(CODE_ITEM, LINE_ROOM)
    check("1c a code span with a full stop inside is kept whole in its sub-line", g is not None and sub_of(g[1][0])[1] == "check what `echo a. echo b` prints" and len(g[1]) == 2, g)
    LINEOF = SS.split_line("Oliver: " + N_MANY, LINE_ROOM)
    check("1c split_line (a long line of his in next) gives the same lines as a step does: the four top-level lines, the second with two sub-lines", LINEOF is not None and len(LINEOF) == 4 and sub_of(LINEOF[1]) == ["choose one of the three models listed on the item", "compare the sellers of that model and note the best price"], LINEOF)
    check("1c a line that already has sub-lines (the writer's own shape) is never split by split_line", SS.split_line("Oliver: " + N_MANY.replace(": 1)", ":\n  - x 1)"), LINE_ROOM) is None, None)
    check("1c the line of next a split makes for a lead-in is one step of next (nextlines.split), the sub-lines belong to it", NL.split("\n".join(["home-agent: build it", *SS.split_step(N_END, LINE_ROOM)[1]])) == ["home-agent: build it", SS.split_step(N_END, LINE_ROOM)[1][0], SS.split_step(N_END, LINE_ROOM)[1][1]], NL.split("\n".join(["home-agent: build it", *SS.split_step(N_END, LINE_ROOM)[1]])))

    # ---- 2. step= through update
    r, fx = send(lambda: upd(1, step=LONG))
    check("2 step= with the long chain is not refused", not isinstance(r, ToolError), r)
    check("2 …the stored step is the summary, the item reads your-step", mt(1).get("step") == summary and mt(1).get("state") == "your-step", mt(1))
    check("2 …the seven actions are open lines of next that open with his name, written by the sender, after its own line",
          [t for t in mt(1)["next"].splitlines() if t.startswith("Oliver:") and t != f"Oliver: {summary}"] == lines and mt(1)["next"].splitlines()[0] == "home-agent: build it", mt(1)["next"])
    check("2 …and the server's own line for the summary stands beside them (his step), recorded as the server's", his_open(1)[-1] == f"Oliver: {summary}" or f"Oliver: {summary}" in his_open(1), his(1))
    wr = dict(NL.resolve(mt(1), OWNER))
    check("2 …the lines are the sender's, none of them is the server's", all(wr.get(x) == AGENT for x in lines), wr)
    check("2 …the reply says what was done in one line: split into a summary and 7 lines", [k for k, _ in fx] == ["step-split"] and "split into a summary and 7 lines" in fx[0][1], fx)
    bd = ui_render.Board(str(T / "store"))
    shown = [first for first, _rest in bd.your_steps(bd.item("a1"))]
    check("2 …the board's list for his step is the seven actions, in order (the summary stays in the title)", shown == ACTS, shown)
    r, fx = send(lambda: upd(1, step=LONG))
    check("2 the same long step sent again changes nothing: no second set of lines, the summary's line not doubled", not isinstance(r, ToolError) and mt(1)["next"].count("Oliver:") == 8 and [k for k, _ in fx] == ["step-split"] and "nothing was added" in fx[0][1], (r, fx, mt(1)["next"]))
    check("2 …(sent again, its next stays the same text)", mt(1)["next"].count("Oliver: " + ACTS[3]) == 1, mt(1)["next"])
    r, fx = send(lambda: upd(2, step="check that the box answers and say so"))
    check("2 a short step is untouched: stored as written, no line added, no fix", mt(2).get("step") == "check that the box answers and say so" and mt(2)["next"].count("Oliver:") == 1 and not fx, (mt(2), fx))
    r, fx = send(lambda: upd(3, step=NUM))
    check("2 a numbered step is stored as written, with no fix", mt(3).get("step") == NUM and not fx, (mt(3).get("step"), fx))
    r, fx = send(lambda: upd(4, step=summary, next=f"home-agent: build it\n" + "\n".join(lines)))
    check("2 a step the writer already split (a summary and its lines in next) is stored as written, no fix, the lines once", mt(4).get("step") == summary and mt(4)["next"].count("Oliver:") == 8 and not fx, (mt(4)["next"], fx))
    r, fx = send(lambda: upd(5, step=LONG, next="home-agent: build it\nhome-agent: test it"))
    check("2 a long step beside a next of the writer's: the lines join that next, after the writer's own lines", mt(5)["next"].splitlines()[:2] == ["home-agent: build it", "home-agent: test it"] and [t for t in mt(5)["next"].splitlines() if t in lines] == lines, (r, mt(5)["next"]))
    r, fx = send(lambda: upd(6, step=LONG, clear_next=True))
    check("2 clear_next beside a long step: the old lines go (dropped), the split lines are the item's next", mt(6)["next"].count("home-agent:") == 0 and all(x in mt(6)["next"].splitlines() for x in lines), (r, mt(6)["next"]))
    item(41, next="home-agent: build it\nhome-agent: test it")
    r, fx = send(lambda: upd(41, step=LONG, next="none"))
    check("2 next=none beside a long step: the split lines are the item's next once each (the old lines the write leaves out are carried over as for any next=none)", not isinstance(r, ToolError) and all(mt(41)["next"].splitlines().count(x) == 1 for x in lines) and mt(41)["next"].count("Oliver:") == 8, (r, mt(41)["next"]))
    def own(i, text):       # an item whose lines of next were written by the sender (the record the server keeps of who wrote which line)
        item(i, next=text)
        (T / f"store/a/{i}.json").write_text(json.dumps({**rd(i), "metadata": {**mt(i), "next_by": [[AGENT, NL.key_of(x)] for x in text.splitlines()]}}))
    own(47, "home-agent: build it\nhome-agent: test it")
    r, fx = send(lambda: upd(47, step=LONG, clear_next=True))
    check("2 clear_next beside a long step, on lines the sender wrote: the old lines are gone (dropped), the split lines are the item's next",
          not isinstance(r, ToolError) and mt(47)["next"].count("home-agent:") == 0 and all(x in mt(47)["next"].splitlines() for x in lines), (r, mt(47)["next"]))
    own(48, "home-agent: build it\nhome-agent: test it")
    r, fx = send(lambda: upd(48, step=LONG, next="none"))
    check("2 next=none beside a long step, on lines the sender wrote: the split lines are in next once each", not isinstance(r, ToolError) and all(mt(48)["next"].splitlines().count(x) == 1 for x in lines), (r, mt(48)["next"]))
    check("2 the item's History says the step was split", "split by the server into a summary and 7 lines" in json.dumps(rd(1)), None)

    # a script's write (item sync, the terminal rows) is no session's: a step stays as it is made, no lines are added
    from stackshot.service import update as _update_svc
    item(42, next="home-agent: build it\nOliver: " + LONG)
    _update_svc._update("a42", step=LONG, sender="home-agent")
    check("2 a script's write of a long step (not a tool call) stores it whole and adds no line (the line it holds already stays one)", mt(42).get("step") == LONG and mt(42)["next"].count("Oliver:") == 1 and "(+" not in mt(42)["next"], (mt(42).get("step"), mt(42)["next"]))
    # an item that holds the long step as a line of his already: the split drops it, the actions replace it
    item(43, next="home-agent: build it\nOliver: " + LONG)
    r, fx = send(lambda: upd(43, step=LONG))
    check("2 a long step on an item that holds `<owner>: <the step>` as an open line: that line is dropped, the summary and the seven actions are open, no copy of the whole step stays open",
          ("dropped", "Oliver: " + LONG) in his(43) and OPEN("Oliver: " + LONG) not in his(43) and len(his_open(43)) == 8 and all(x in his_open(43) for x in lines), (r, st(43)))
    check("2 …and the reply says that line was dropped", any(k == "step-split-dropped" and "whole long step" in t for k, t in fx), fx)
    r, fx = send(lambda: upd(43, step=LONG))
    check("2 …sent again it adds nothing (still eight open lines of his) and says so", len(his_open(43)) == 8 and [k for k, _ in fx] == ["step-split"] and "nothing was added" in fx[0][1], (st(43), fx))
    # a step of more than a page: left as written, so the old refusal answers, at once
    item(44)
    t0 = time.time(); r, fx = send(lambda: upd(44, step=("Do the next thing there now. " * 2000)))
    check("2 a step of 56 KB is no split (no thousands of lines): the old limit refuses it, at once, and the item is as it was", isinstance(r, ToolError) and "step at most" in str(r) and mt(44)["next"] == "home-agent: build it" and time.time() - t0 < 5, (str(r)[:200], mt(44)["next"]))

    # a step over the limit that the server could not split is refused as ever, and the refusal says why
    item(49)
    BIGSTEP = para(16)
    r, fx = send(lambda: upd(49, step=BIGSTEP))
    check("2 L3: a step of more than 2000 characters is refused as before, and the refusal says the server did not split it, and why", isinstance(r, ToolError) and "step at most" in str(r) and "did not split it into lines of next" in str(r) and "2000 characters" in str(r), str(r)[:400])
    r, fx = send(lambda: upd(49, step=UNB))
    check("2 L1: a step of 111 to 300 characters with a word longer than a line is stored as written, no line added, the refusal of a long line of next is not made", mt(49).get("step") == UNB and mt(49)["next"].count("Oliver:") == 1 and not isinstance(r, ToolError), (r, mt(49)))

    # ---- 2b. the lines of a split belong to the step: replacing or withdrawing the step takes them
    ACTS_B = ["Read the notice on the main page", "Write down the code it shows there", "Send the code to the session in a note", "Check that the session confirms it works", "Open the second page from the list", "Tell the session what the second page says"]
    LONG_B = ". ".join(ACTS_B) + "."
    sum_b, lines_b = SS.split_step(LONG_B, LINE_ROOM)
    def opened(i): return his_open(i)
    item(50)
    upd(50, step=LONG)
    r, fx = send(lambda: upd(50, step=LONG_B))
    check("2b a second long step replaces the first as a whole: the old summary line and the old seven action lines are dropped, the new summary and its six lines are open (7 open lines of his)",
          sorted(opened(50)) == sorted([f"Oliver: {sum_b}", *lines_b]) and all(("dropped", x) in his(50) for x in lines), (r, st(50)))
    check("2b …and the reply says in one line that the old lines were dropped with it", any(k == "step-split-dropped" and "dropped with it (replaced)" in t for k, t in fx), fx)
    check("2b …the board's list for his step is the six actions of the new step", [first for first, _rest in ui_render.Board(str(T / "store")).your_steps(ui_render.Board(str(T / "store")).item("a50"))] == ACTS_B, None)
    item(51)
    upd(51, step=LONG)
    r, fx = send(lambda: upd(51, step="check that the box answers and say so"))
    check("2b a short step after a split replaces the whole group: only the short step's line is open", opened(51) == ["Oliver: check that the box answers and say so"] and mt(51).get("step") == "check that the box answers and say so" and "step_lines" not in mt(51), (r, st(51), mt(51)))
    item(52)
    upd(52, step=LONG)
    r, fx = send(lambda: upd(52, step="none"))
    check("2b step=none after a split withdraws the step and every open line of it: no line of his is open, the state is gone, the agent's own line stays",
          opened(52) == [] and mt(52).get("state") != "your-step" and not mt(52).get("step") and "home-agent: build it" in mt(52)["next"] and "step_lines" not in mt(52) and not any(x in mt(52)["next"] for x in ACTS), (r, st(52), mt(52)))
    check("2b …and the reply says the lines were dropped with the step (withdrawn)", any(k == "step-split-dropped" and "dropped with it (withdrawn)" in t for k, t in fx), fx)
    item(53)
    upd(53, step=LONG)
    d_ = rd(53); m_ = d_["metadata"]
    for e_ in m_["steps"]:
        if e_["text"] == lines[1]: e_["status"], e_["by"], e_["at"] = "done", "Oliver", now
    m_["next"] = "\n".join(x for x in m_["next"].splitlines() if x != lines[1])
    (T / "store/a/53.json").write_text(json.dumps(d_))
    r, fx = send(lambda: upd(53, step=LONG_B))
    check("2b a line of the old split that is done stays done when the step is replaced, the open ones go", ("done", lines[1]) in his(53) and ("dropped", lines[0]) in his(53) and ("dropped", lines[1]) not in his(53), st(53))
    item(62)
    upd(62, step=LONG)
    d_ = rd(62); m_ = d_["metadata"]
    for e_ in m_["steps"]:
        if e_["text"] == lines[1]: e_["status"], e_["by"], e_["at"] = "done", "Oliver", now
    m_["next"] = "\n".join(x for x in m_["next"].splitlines() if x != lines[1]) + "\n" + lines[1]      # the line done, and the same words written again as an open line
    (T / "store/a/62.json").write_text(json.dumps(d_))
    r, fx = send(lambda: upd(62, step=LONG_B))
    check("2b the done line stays done when an open line of the same words is dropped with the old step (a line is told apart by its status, not only by its words)", ("done", lines[1]) in his(62) and ("dropped", lines[1]) in his(62) and opened(62).count(lines[1]) == 0, (r, st(62)))
    item(54)
    upd(54, step=LONG)
    r, fx = send(lambda: upd(54, step=LONG))
    check("2b the same long step sent again drops nothing", len(opened(54)) == 8 and not any(k == "step-split-dropped" for k, t in fx), (st(54), fx))
    # the stored summary sent again is not a new step: nothing of the split goes, and the reply says nothing was changed
    def same_step_case(i, name, call):
        item(i)
        upd(i, step=LONG)
        keys_was = list(mt(i)["step_lines"])
        r, fx = send(lambda: call(i, mt(i)["step"]))
        check(f"2b {name}: the eight open lines of his stay open, nothing is dropped, the record of the split is as it was",
              not isinstance(r, ToolError) and len(opened(i)) == 8 and not any(k == "step-split-dropped" for k, t in fx) and mt(i).get("step_lines") == keys_was and len(keys_was) == 7, (r, st(i), fx, mt(i).get("step_lines")))
        check(f"2b {name}: …and the reply says nothing was changed", any(k == "step-split" and "nothing was changed" in t or k == "step-split" and "nothing was added" in t for k, t in fx), fx)
    same_step_case(70, "the stored summary sent again", lambda i, s: upd(i, step=s))
    same_step_case(71, "the stored summary sent again with trailing spaces", lambda i, s: upd(i, step=s + "   \n "))
    same_step_case(72, "the stored summary sent again with the whole next sent back", lambda i, s: upd(i, step=s, next=mt(i)["next"]))
    same_step_case(73, "the original long text sent again", lambda i, s: upd(i, step=LONG))
    item(74)
    upd(74, step=LONG)
    r, fx = send(lambda: upd(74, step="check that the box answers and say so", next=mt(74)["next"]))
    check("2b a different step still drops the old lines, also when next is sent back whole with them (their lines leave with the step, the call is not refused)",
          not isinstance(r, ToolError) and opened(74) == ["Oliver: check that the box answers and say so"] and any(k == "step-split-dropped" for k, t in fx), (r, st(74), fx))
    item(75)
    upd(75, step=LONG)
    r, fx = send(lambda: upd(75, step=LONG_B, next=mt(75)["next"]))
    check("2b a long step replaced by another long one, with next sent back whole (still listing the old lines), is not refused: the old lines are dropped and the new ones are open",
          not isinstance(r, ToolError) and sorted(opened(75)) == sorted([f"Oliver: {sum_b}", *lines_b]), (r, st(75), fx))
    # an action of the split that was ticked done stays done when the same long step is sent again
    item(76)
    upd(76, step=LONG)
    d_ = rd(76); m_ = d_["metadata"]
    for e_ in m_["steps"]:
        if e_["text"] == lines[1]: e_["status"], e_["by"], e_["at"] = "done", "Oliver", now
    m_["next"] = "\n".join(x for x in m_["next"].splitlines() if x != lines[1])
    (T / "store/a/76.json").write_text(json.dumps(d_))
    r, fx = send(lambda: upd(76, step=LONG))
    check("2b the same long step sent again after one action was ticked done does not open that action again", not isinstance(r, ToolError) and ("done", lines[1]) in his(76) and lines[1] not in opened(76) and len(opened(76)) == 7, (r, st(76)))
    # a different long step that holds the same words as an action that was ticked done opens every one of its own actions
    LONG_C = ". ".join([ACTS_B[0], ACTS[1], ACTS_B[2], ACTS_B[3]]) + "."
    sum_c, lines_c = SS.split_step(LONG_C, LINE_ROOM)
    def settle(i, line, how):       # the line of his marked done or dropped on the item (as a tick or a drop leaves it), and gone from next
        d_ = rd(i); m_ = d_["metadata"]
        for e_ in m_["steps"]:
            if e_["text"] == line: e_["status"], e_["by"], e_["at"] = how, "Oliver", now
        m_["next"] = "\n".join(x for x in m_["next"].splitlines() if x != line)
        (T / f"store/a/{i}.json").write_text(json.dumps(d_))
    item(80)
    upd(80, step=LONG)
    settle(80, lines[1], "done")
    r, fx = send(lambda: upd(80, step=LONG_C))
    check("2b a different long step that holds the same words as a done action opens all four of its own actions (the done line stays done, the record lists four keys, all four open)",
          not isinstance(r, ToolError) and len(lines_c) == 4 and lines[1] in lines_c and sorted(opened(80)) == sorted([f"Oliver: {sum_c}", *lines_c]) and ("done", lines[1]) in his(80) and len(mt(80)["step_lines"]) == 4, (r, st(80), fx))
    check("2b …and the reply does not say a line was on the item already", not any(k == "step-split" and "already" in t for k, t in fx), fx)
    # a dropped action stays dropped when the same long step is sent again, as a done one stays done
    item(81)
    upd(81, step=LONG)
    settle(81, lines[2], "dropped")
    r, fx = send(lambda: upd(81, step=LONG))
    check("2b the same long step sent again does not open an action that was dropped", not isinstance(r, ToolError) and ("dropped", lines[2]) in his(81) and lines[2] not in opened(81) and len(opened(81)) == 7, (r, st(81), fx))
    # the stored summary sent with clear_next=true: every line is wiped, the record goes, and the reply does not say nothing changed
    item(82)
    upd(82, step=LONG)
    r, fx = send(lambda: upd(82, step=mt(82)["step"], clear_next=True))
    check("2b the stored summary sent with clear_next=true wipes the lines, the record of the split goes, and the reply does not say nothing was changed",
          not isinstance(r, ToolError) and not any(x in mt(82).get("next", "").splitlines() for x in lines) and "step_lines" not in mt(82) and not any(k == "step-split" and "nothing was changed" in t for k, t in fx), (mt(82).get("next"), mt(82).get("step_lines"), fx))
    # clear_next wipes every open line: a long step sent with it makes all its lines again, never counts the lines it is about to wipe as there already
    item(84)
    upd(84, step=LONG)
    r, fx = send(lambda: upd(84, step=LONG, clear_next=True))
    check("2b the same long step sent with clear_next=true: the summary and all seven action lines are open after the wipe", not isinstance(r, ToolError) and len(opened(84)) == 8 and all(x in opened(84) for x in lines) and len(mt(84)["step_lines"]) == 7, (r, st(84), fx))
    check("2b …and the reply says the lines were added, never that they were on the item already", any(k == "step-split" and "so it was split" in t and "already" not in t for k, t in fx) and not any("nothing was added" in t for k, t in fx), fx)
    LONG_D = ". ".join([ACTS_B[0], ACTS[1], ACTS[2], ACTS[3]]) + "."
    sum_d, lines_d = SS.split_step(LONG_D, LINE_ROOM)
    item(85)
    upd(85, step=LONG)
    r, fx = send(lambda: upd(85, step=LONG_D, clear_next=True))
    check("2b a different long step that shares three actions with the stored one, sent with clear_next=true: its summary and all four action lines are open (the shared three are made again)",
          not isinstance(r, ToolError) and len(lines_d) == 4 and sorted(opened(85)) == sorted([f"Oliver: {sum_d}", *lines_d]) and len(mt(85)["step_lines"]) == 4, (r, st(85), fx))
    # a reword beside clear_next is refused (it would wipe the line it rewords), so the lines of a reword are never wiped after being counted as there
    item(86)
    r, fx = send(lambda: upd(86, reword={2: "Oliver: look at the page first"}, clear_next=True))
    check("2b a reword of his line beside clear_next=true is refused, naming clear_next", isinstance(r, ToolError) and "clear_next" in str(r), r)
    # a different long step that shares an action ticked done with the stored one opens it again, a second case (the third action)
    item(87)
    upd(87, step=LONG)
    settle(87, lines[2], "done")
    r, fx = send(lambda: upd(87, step=LONG_D))
    check("2b a different long step that shares a done action (the third of the stored one) opens every one of its four actions again, the done line stays done",
          not isinstance(r, ToolError) and sorted(opened(87)) == sorted([f"Oliver: {sum_d}", *lines_d]) and ("done", lines[2]) in his(87) and len(mt(87)["step_lines"]) == 4, (r, st(87), fx))
    # the reply does not call a done line one that is on the item already
    item(88)
    upd(88, step=LONG)
    settle(88, lines[1], "done")
    settle(88, lines[2], "dropped")
    r, fx = send(lambda: upd(88, step=LONG))
    check("2b the same long step sent again, with one action done and one dropped, is said to add nothing and to keep those two as they are, not to find all its lines on the item",
          any(k == "step-split" and "done or dropped before" in t and "nothing was added" in t and "are on the item already, so nothing" not in t for k, t in fx), fx)
    # a stored step_lines with a step and no state: any write that settles the state takes the record with the step
    item(83)
    upd(83, step=LONG)
    d_ = rd(83); d_["metadata"].pop("state", None)
    (T / "store/a/83.json").write_text(json.dumps(d_))
    r, fx = send(lambda: upd(83, next="home-agent: build it, then check it"))
    check("2b a write on an item whose step stands with no state stored takes the step away, and the record of its split with it", not isinstance(r, ToolError) and not mt(83).get("step") and "step_lines" not in mt(83), (r, mt(83)))
    # a record of a split with no step stored (an item as an older write left it) drops nothing
    item(77)
    upd(77, step=LONG)
    d_ = rd(77); m_ = d_["metadata"]
    m_.pop("step", None); m_.pop("state", None)
    (T / "store/a/77.json").write_text(json.dumps(d_))
    r, fx = send(lambda: upd(77, step="check that the box answers and say so"))
    check("2b a record of a split with no step stored belongs to no step: a step written then drops none of the open lines", not isinstance(r, ToolError) and all(x in opened(77) for x in lines) and not any(k == "step-split-dropped" for k, t in fx), (r, st(77), fx))
    # a state change that takes the step away takes the record of its lines with it
    item(78)
    upd(78, step=LONG)
    r, fx = send(lambda: upd(78, supplies="a kit from the seller", after=["a1"], ask_by=time.strftime("%Y-%m-%d", time.gmtime(now + 10 * 86400))))
    check("2b a write that moves the item to blocked takes the stored step away, and the record of its split with it", not isinstance(r, ToolError) and not mt(78).get("step") and "step_lines" not in mt(78), (r, mt(78)))
    # his answer, a close and a hand-over settle the whole group
    from stackshot.service import answer as answer_svc
    item(55)
    upd(55, step=LONG)
    r = answer_svc._answer("a55", "", "", "done")
    check("2b his Done ticks the summary line and every action line: none of his is open, all eight are done", opened(55) == [] and len([1 for s_, t_ in his(55) if s_ == "done"]) == 8, (r, st(55)))
    check("2b …and the record of the split goes with the step: no step_lines is left after his Done", "step_lines" not in mt(55) and not mt(55).get("step"), mt(55))
    item(56)
    upd(56, step=LONG)
    from stackshot.web.tools import complete as _wt_complete
    r = _wt_complete.stackshot_complete("a56", outcome="dropped", reason="no longer wanted", outcome_text="- It was dropped, nobody wants it", sender="home-agent")
    check("2b a close settles the group: none of his lines is open and the record of the split goes with the step", opened(56) == [] and "step_lines" not in mt(56) and not mt(56).get("step"), (r, st(56), mt(56)))
    item(57)
    upd(57, step=LONG)
    r, fx = send(lambda: upd(57, mover="home-agent", step="none"))
    check("2b a hand-over to the agent with the step withdrawn leaves no line of his open", not isinstance(r, ToolError) and opened(57) == [], (r, st(57)))

    # a script's create and update (item sync, the terminal rows) store a long line of his whole; a session's write splits it
    from stackshot.service import create as _create_svc
    LONG2 = "Open the page and read the notice. Copy the code it shows. Paste it into the form and send it. Then tell the session what happened there."
    check("2c the fixture is a long line of his of 135 characters or so with four actions", 120 <= len(LONG2) <= 180 and len(SS.actions(LONG2, LINE_ROOM)) == 4, len(LONG2))
    gid_s, _rs = _create_svc.create_item(subject="[home] script made", description=DESC, project="projects/alpha", owner=OWNER, next="home-agent: build it\nOliver: " + LONG2, needs="home-agent", by="home-agent")
    check("2c a create that is no session's (a script's) stores a long line of his as one line, whole", _service_store._load(gid_s)["metadata"]["next"].splitlines() == ["home-agent: build it", "Oliver: " + LONG2], _service_store._load(gid_s)["metadata"]["next"])
    gid_t = _wt_create.stackshot_create(subject="[home] session made", description=DESC, project="projects/alpha", needs="home-agent", next="home-agent: build it\nOliver: " + LONG2, sender="home-agent")
    check("2c …a session's create of the same line splits it", len(_service_store._load(re.match(r"created (\S+)", gid_t).group(1))["metadata"]["next"].splitlines()) == 5, gid_t)
    item(58)
    _update_svc._update("a58", next="home-agent: build it\nOliver: " + LONG2, sender="home-agent")
    check("2c an update that is no session's stores a long line of his as one line, whole", mt(58)["next"].splitlines() == ["home-agent: build it", "Oliver: " + LONG2], mt(58)["next"])
    item(61)
    r, fx = send(lambda: upd(61, next="home-agent: build it\nOliver: " + LONG2))
    check("2c …and a session's update of the same line splits it into its four actions", len(mt(61)["next"].splitlines()) == 5 and [k for k, _ in fx] == ["step-split"], (r, mt(61)["next"]))
    item(59, next="home-agent: build it\nOliver: look at the page first")
    _update_svc._update("a59", reword={2: "Oliver: " + LONG2}, sender="home-agent")
    check("2c …and so does the new words of a reword of his line from a script: one new line, whole", his_open(59) == ["Oliver: " + LONG2], st(59))
    # the server's own line for the stored step is remade, never dropped by hand: the step stored whole by a script, then sent by a session
    item(60)
    _update_svc._update("a60", step=LONG, sender="home-agent")
    r, fx = send(lambda: upd(60, step=LONG))
    check("2c a session sends the long step that the item stores already (the server's own line for it): that line is dropped once, by the remake, and the reply does not claim a line of his was dropped",
          sorted(his_open(60)) == sorted([f"Oliver: {summary}", *lines]) and sum(1 for k, t in fx if k == "step-split-dropped") == 0 and his(60).count(("dropped", "Oliver: " + LONG)) == 1, (st(60), fx))

    # ---- 2c. a list under a lead-in, through update: one line of next with sub-lines, one step of the checklist
    gN = SS.split_step(N_END, LINE_ROOM); sum_n, lines_n = gN
    item(90)
    r, fx = send(lambda: upd(90, step=N_END))
    check("2c step= with a lead-in, three items and a closing sentence is not refused; the stored step is the summary", not isinstance(r, ToolError) and mt(90).get("step") == sum_n == "Please do these things in order: (+1 more)", (r, mt(90)))
    check("2c …next holds the lead-in with its three sub-lines as one entry (the lines under it indented), the closing sentence as the next, the sender's own line first, and the server's line for the summary last",
          NL.split(mt(90)["next"]) == ["home-agent: build it", *lines_n, f"Oliver: {sum_n}"] and "\n  - copy the key from the page into the form\n" in mt(90)["next"], mt(90)["next"])
    check("2c …the checklist holds the lead-in and its items as ONE step (an open entry whose text has the sub-lines), the closing sentence, and the summary line: his open steps are three, not six",
          his_open(90) == [*lines_n, f"Oliver: {sum_n}"], st(90))
    check("2c …the record of the split lists the keys of the two lines (the lead-in with its sub-lines, the closing sentence), not of the items", mt(90).get("step_lines") == [S.key(x) for x in lines_n], mt(90).get("step_lines"))
    check("2c …the reply says so: split into a summary and 2 lines, and that the 3 items stand as sub-lines ticked with their lead-in", [k for k, _ in fx] == ["step-split"] and "split into a summary and 2 lines" in fx[0][1] and "the 3 items of a list stand as indented sub-lines" in fx[0][1], fx)
    wr = dict(NL.resolve(mt(90), OWNER))
    check("2c …the lead-in with its sub-lines is the sender's, as one line", wr.get(lines_n[0]) == AGENT and sum(1 for k in wr if "open the setup page" in k) == 1, wr)
    bd = ui_render.Board(str(T / "store"))
    ys = bd.your_steps(bd.item("a90"))
    check("2c …the board's list for his step is two entries: the lead-in with its three sub-lines under it, then the closing sentence", [f for f, _ in ys] == ["Please do these things in order:", "Then tell the session it went well"]
          and ys[0][1] == ["  - open the setup page of the vendor", "  - copy the key from the page into the form", "  - press save and look for the green mark"] and ys[1][1] == [], ys)
    r, fx = send(lambda: upd(90, step=N_END))
    check("2c sent again: no second set of lines (the same three open entries of his), the record unchanged, the reply says nothing was added", not isinstance(r, ToolError) and his_open(90) == [*lines_n, f"Oliver: {sum_n}"] and mt(90)["next"].count("open the setup page") == 1
          and mt(90).get("step_lines") == [S.key(x) for x in lines_n] and [k for k, _ in fx] == ["step-split"] and "nothing was added" in fx[0][1], (his_open(90), fx))
    r, fx = send(lambda: upd(90, step=sum_n, next=mt(90)["next"]))
    check("2c the stored summary sent back with the whole next (the lines with their sub-lines) changes nothing and drops nothing", not isinstance(r, ToolError) and his_open(90) == [*lines_n, f"Oliver: {sum_n}"] and not any(k == "step-split-dropped" for k, _ in fx), (his_open(90), fx))
    r, fx = send(lambda: upd(90, step=LONG_B))
    check("2c a different long step replaces the whole group: the lead-in with its sub-lines is dropped as one (its items are no lines to drop), the closing sentence with it, none of the old words stays open",
          ("dropped", lines_n[0]) in his(90) and ("dropped", lines_n[1]) in his(90) and not any("open the setup page" in t for t in his_open(90)) and sorted(his_open(90)) == sorted([f"Oliver: {sum_b}", *lines_b]), st(90))
    item(91)
    upd(91, step=N_END)
    r, fx = send(lambda: upd(91, step="none"))
    check("2c step=none after such a split withdraws the lead-in with its sub-lines and the closing line: nothing of his is open, no sub-line is left in next",
          his_open(91) == [] and "open the setup page" not in mt(91)["next"] and "step_lines" not in mt(91) and mt(91)["next"] == "home-agent: build it", (st(91), mt(91)))
    # the agent's own line with sub-lines is one step: done=[n] ticks the lead-in and its sub-lines together
    item(92, next="home-agent: build it\nhome-agent: Do these in order:\n  - open the page\n  - press save\nhome-agent: report back")
    own(92, mt(92)["next"])
    before = [(x["status"], x["text"]) for x in S.view(mt(92), keeper=OWNER)]
    r, fx = send(lambda: upd(92, done=[2]))
    after = [(x["status"], x["text"]) for x in S.view(mt(92), keeper=OWNER)]
    check("2c done=[2] on a line with sub-lines ticks the lead-in and its sub-lines as one step: one entry changes to done, the open lines left are the other two, and no sub-line is left in next",
          not isinstance(r, ToolError) and [t for s_, t in before].count("home-agent: Do these in order:\n  - open the page\n  - press save") == 1 and ("done", "home-agent: Do these in order:\n  - open the page\n  - press save") in after
          and [t for s_, t in after if s_ == "open"] == ["home-agent: build it", "home-agent: report back"] and "open the page" not in mt(92)["next"] and len(after) == 3, (before, after, mt(92)["next"]))

    item(93)
    sum_o, lines_o = SS.split_step(N_NONE, LINE_ROOM)
    r, fx = send(lambda: upd(93, step=N_NONE))
    check("2c a lead-in with items and no closing sentence: the step is the lead-in's words with no count, next holds the one line with its three sub-lines, and the reply says one line (not `1 lines`) and no `(+` tail",
          not isinstance(r, ToolError) and mt(93)["step"] == sum_o == "Please do these things in order:" and len(lines_o) == 1 and NL.split(mt(93)["next"])[1] == lines_o[0] and "(+" not in mt(93)["step"]
          and [k for k, _ in fx] == ["step-split"] and "a summary and 1 line of next" in fx[0][1] and "1 action," in fx[0][1] and "1 lines" not in fx[0][1], (mt(93), fx))
    check("2c …the server's own line for the summary (its words are the lead-in's) stands beside it as it does for every split, and the board's Your step block draws the lead-in once, with its sub-lines",
          his_open(93) == [lines_o[0], f"Oliver: {sum_o}"] and [f for f, _ in ui_render.Board(str(T / "store")).your_steps(ui_render.Board(str(T / "store")).item("a93"))] == ["Please do these things in order:"], st(93))
    r, fx = send(lambda: upd(93, step=N_NONE))
    check("2c …sent again: nothing is added, and the reply says `its 1 line of next is on the item already`", his_open(93) == [lines_o[0], f"Oliver: {sum_o}"] and any("its 1 line of next is on the item already" in t for _, t in fx), (st(93), fx))

    # ---- 3. long lines of his in next
    LONGLINE = "Oliver: " + LONG
    r, fx = send(lambda: upd(7, next="home-agent: build it\n" + LONGLINE))
    check("3 a long line of his in next with seven actions is stored as seven lines, one per action, the other lines as they were",
          mt(7)["next"].splitlines() == ["home-agent: build it", *lines], (r, mt(7)["next"]))
    check("3 …and the reply says so", [k for k, _ in fx] == ["step-split"] and "split into 7 lines" in fx[0][1], fx)
    r, fx = send(lambda: upd(7, next="home-agent: build it\n" + "\n".join(lines)))
    check("3 the lines fed back change nothing, no fix", mt(7)["next"].splitlines() == ["home-agent: build it", *lines] and not fx, (mt(7)["next"], fx))
    r, fx = send(lambda: upd(8, next="home-agent: build it. Then test it after that and open the pull request once it is green. Then wait for the review and fix what comes back of it"))
    check("3 a long line of the agent's own (not his) is not split here: the next-line rules judge it as before (stored as one line, or refused whole)", not [k for k, _ in fx if k == "step-split"] and (isinstance(r, ToolError) or mt(8)["next"].count("\n") == 0), (r, fx, mt(8)["next"]))
    item(95)
    r, fx = send(lambda: upd(95, next="home-agent: build it\nOliver: " + N_MANY))
    lm = SS.split_line("Oliver: " + N_MANY, LINE_ROOM)
    check("3 a long line of his that opens a list under a lead-in: four lines of next, the second with its two sub-lines, the others as they were, and the reply counts four lines", NL.split(mt(95)["next"]) == ["home-agent: build it", *lm] and len(lm) == 4
          and [k for k, _ in fx] == ["step-split"] and "into 4 lines" in fx[0][1], (r, mt(95)["next"], fx))
    r, fx = send(lambda: upd(95, next=mt(95)["next"]))
    check("3 …the stored lines sent back whole are left as they are (a line with sub-lines is the writer's own shape): no fix, the same next", NL.split(mt(95)["next"]) == ["home-agent: build it", *lm] and not fx, (mt(95)["next"], fx))
    item(45, next="home-agent: build it\nOliver: " + LONG)
    r, fx = send(lambda: upd(45, next="home-agent: build it\nOliver: " + LONG))
    check("3 a long line of his that is an open step already is left as it stands (its key is known): one line, no fix", mt(45)["next"].splitlines() == ["home-agent: build it", "Oliver: " + LONG] and not fx, (r, fx, mt(45)["next"]))
    BIGCMD = "Oliver: print the counters, `echo one. echo two; echo three. echo four; echo five. echo six; echo seven. echo eight; echo nine. echo ten; echo eleven. echo twelve; echo more`"
    item(46)
    r, fx = send(lambda: upd(46, next=f"home-agent: build it\n{BIGCMD}"))
    check("3 a long line that is one whole command in backticks is left as it is, whatever sentence marks are inside", mt(46)["next"].splitlines() == ["home-agent: build it", BIGCMD] and not fx, (r, fx, mt(46)["next"]))
    CMDLINE = "Oliver: list the two names, `for p in a b; do echo $p; done`"
    r, fx = send(lambda: upd(9, next=f"home-agent: build it\n{CMDLINE}"))
    check("3 a line that is one whole command in backticks is left as it is", f"{CMDLINE}" in mt(9)["next"].splitlines() and not fx, (r, fx))
    r = _wt_create.stackshot_create(subject="[home] do the thing", description=DESC, project="projects/alpha", needs="home-agent", next="home-agent: build it\n" + LONGLINE, sender="home-agent")
    cid = re.match(r"created (\S+)", r).group(1)
    cm = _service_store._load(cid)["metadata"]
    check("3 a create with a long line of his: stored as seven lines, one per action", cm["next"].splitlines() == ["home-agent: build it", *lines], (r, cm["next"]))

    # ---- 4. a reword of his step is drop plus add
    item(10, next="home-agent: build it\nOliver: look at the page first\nhome-agent: verify it")
    r, fx = send(lambda: upd(10, reword={2: "Oliver: look at the page and the logs first"}))
    check("4 a reword of a line of his is not refused", not isinstance(r, ToolError), r)
    check("4 …the old line shows as dropped (by the sender) and the new words are an open line at the end",
          st(10) == [OPEN("home-agent: build it"), ("dropped", "Oliver: look at the page first"), OPEN("home-agent: verify it"), OPEN("Oliver: look at the page and the logs first")], st(10))
    check("4 …next holds the open lines, the new words last", mt(10)["next"].splitlines() == ["home-agent: build it", "home-agent: verify it", "Oliver: look at the page and the logs first"], mt(10)["next"])
    check("4 …the reply says it was done as drop plus add", [k for k, _ in fx] == ["step-reworded"] and "drop plus add" in fx[0][1] and "dropped" in str(r), (fx, r))
    check("4 …the reply carries the dropped step's line too", "(step 2 dropped: Oliver: look at the page first)" in str(r), r)
    item(11, next="home-agent: build it\nOliver: look at the page first")
    (T / "store/a/11.json").write_text(json.dumps({**rd(11), "metadata": {**mt(11), "next_by": [[AGENT, NL.key_of("home-agent: build it")], [OTHER, NL.key_of("Oliver: look at the page first")]]}}))
    r, fx = send(lambda: upd(11, reword={"Oliver: look at the page first": "Oliver: look at the logs first"}))
    check("4 a line of his that another session wrote is reworded the same way (it is dropped and added, as dropped=[n] and a new line would)", not isinstance(r, ToolError) and his(11) == [("dropped", "Oliver: look at the page first"), OPEN("Oliver: look at the logs first")], (r, st(11)))
    item(12, next="home-agent: build it\nOliver: look at the page first")
    r, fx = send(lambda: upd(12, reword={2: "Oliver: look at the page first and then tell the session what you saw there"}))
    check("4 new words that are the old words with more added are no refusal for his line: drop plus add", not isinstance(r, ToolError) and his(12)[0] == ("dropped", "Oliver: look at the page first") and len(his_open(12)) == 1, (r, st(12)))
    item(13, next="home-agent: build it\nOliver: look at the page first")
    r, fx = send(lambda: upd(13, reword={2: "Oliver: " + LONG}))
    check("4 new words that carry seven actions are split into seven lines (drop plus add, then the split)", not isinstance(r, ToolError) and his(13)[0] == ("dropped", "Oliver: look at the page first") and his_open(13) == lines, (r, st(13)))
    check("4 …and the reply says the split and the drop plus add", {k for k, _ in fx} == {"step-split", "step-reworded"}, fx)
    item(14, next="home-agent: build it\nOliver: look at the page first")
    r, fx = send(lambda: upd(14, reword={2: "home-other: look at the page first"}))
    check("4 a reword that gives his line to a session is a hand-on like any new line for that session: the hand-on check still asks for what closes the item, and nothing is written", isinstance(r, ToolError) and "hands a14 to home-other" in str(r) and st(14)[1] == OPEN("Oliver: look at the page first"), (r, st(14)))
    item(15, next="home-agent: build it\nOliver: look at the page first")
    upd(15, step="check the box")
    refused("4 done on the line of his that the server keeps stays refused (only his answer ticks it)", lambda: upd(15, done=["Oliver: check the box"]), "Oliver's", i=15)
    r, fx = send(lambda: upd(15, reword={2: "Oliver: look at the page first"}))
    check("4 a reword to the very words it has changes nothing and says nothing", not isinstance(r, ToolError) and not fx and st(15)[1] == OPEN("Oliver: look at the page first"), (r, fx, st(15)))

    # the line the server keeps from step=
    r = upd(16, step="check that the box answers and say so")
    rec = HS.recorded(mt(16))
    check("4 the server's own step line is recorded (the fixture of the next checks)", rec == "Oliver: check that the box answers and say so", rec)
    r, fx = send(lambda: upd(16, reword={"Oliver: check that the box answers and say so": "Oliver: check that the box answers on its own address"}))
    check("4 a reword of the line the server keeps from step= is the new step text: the step reads the new words", not isinstance(r, ToolError) and mt(16).get("step") == "check that the box answers on its own address", (r, mt(16)))
    check("4 …the old line shows as dropped, the new line is open and recorded as the server's, and the reply says it was done as a new step text",
          ("dropped", "Oliver: check that the box answers and say so") in his(16) and OPEN("Oliver: check that the box answers on its own address") in his(16) and HS.recorded(mt(16)) == "Oliver: check that the box answers on its own address"
          and [k for k, _ in fx] == ["step-reworded"] and "new step text" in fx[0][1], (st(16), fx))
    r, fx = send(lambda: upd(17, step="check that the box answers and say so"))
    r, fx = send(lambda: upd(17, reword={2: "Oliver: " + LONG}))
    check("4 …a long new text for the server's own line is split like a long step: the step is the summary, the seven actions are lines", not isinstance(r, ToolError) and mt(17).get("step") == summary and all(x in his_open(17) for x in lines), (r, mt(17)))
    upd(18, step="check that the box answers and say so")
    r, fx = send(lambda: upd(18, step="check that the box answers at all", reword={2: "Oliver: other words"}))
    check("4 …a reword beside a step= in one call is refused (two new texts for one step), naming step=", isinstance(r, ToolError) and "step=" in str(r) and mt(18).get("step") == "check that the box answers and say so", r)
    item(19, needs=["decision", "home-agent"], ask=ASK, options=OPTS, next="home-agent: build it")
    upd(19, description=DESC + "\n- more")
    refused("4 a reword of the line the server keeps from an ask is refused, and the refusal names the ask", lambda: upd(19, reword={"Oliver: whether to ship it now": "Oliver: whether to ship it later"}), "own step", "ask=", i=19)
    item(20, next="home-agent: build it\nhome-other: second")
    (T / "store/a/20.json").write_text(json.dumps({**rd(20), "metadata": {**mt(20), "next_by": [[AGENT, NL.key_of("home-agent: build it")], [OTHER, NL.key_of("home-other: second")]]}}))
    refused("4 a reword of another session's line (not his) keeps its refusal", lambda: upd(20, reword={2: "home-other: second, later"}), "reword: step 2 is a line of", "only the session that wrote a step rewords it", i=20)
    item(21, next="home-agent: build it")
    (T / "store/a/21.json").write_text(json.dumps({**rd(21), "metadata": {**mt(21), "next_by": [[AGENT, NL.key_of("home-agent: build it")]]}}))
    refused("4 a reword of a session's own line to its old words with progress added keeps its refusal", lambda: upd(21, reword={1: "home-agent: build it, and it passed on the box"}), "old text with words added", i=21)

    # the 110 count reads a link as every line limit does: by its text, a bare address not at all
    MD, NAKED = "[trial screen](https://example.com/trial/page-0001?from=board&view=all)", "https://example.com/trial/page-0001?from=board&view=all&tab=2"
    TAIL = " and press 'Import' at the top left, pick last month's file and press 'Apply'. Nothing is lost."
    for i, txt, kept in ((30, MD + TAIL, MD + TAIL), (31, NAKED + TAIL, NAKED + TAIL), (32, MD + TAIL.replace(". Nothing", ".\nNothing"), MD + TAIL)):
        r, fx = send(lambda i=i, txt=txt: upd(i, step=txt, mover="Oliver"))
        check(f"5 a step= that is over 110 characters only by its link's address, two sentences, mover named: one open step of his with the whole text (a{i})",
              not isinstance(r, ToolError) and len(kept) > SS.SPLIT_OVER and mt(i).get("step") == kept and his_open(i) == ["Oliver: " + kept] and not mt(i).get("step_lines"), (r, fx, st(i)))
    FAR = MD + " and " + "check last month's files one by one and then " * 4 + "press 'Apply'. Nothing is lost."
    r, fx = send(lambda: upd(33, step=FAR, mover="Oliver"))
    check("5 …the same shape with words over 110 is still split, and the reply says so",
          not isinstance(r, ToolError) and len(mt(33).get("step_lines") or []) >= 2 and "step-split" in [k for k, _ in fx], (r, fx, st(33)))
    check("5 …a text over the step's own limit only by its address is still split, not refused",
          SS.split_step("https://example.com/" + "a" * 300 + " opens the page. Nothing is lost.", LINE_ROOM) is not None)

    print(("ok" if not fails else "FAILED") + f": step_split scenario, {len(ran)} checks" + (f", {len(fails)} failed" if fails else "")); sys.stdout.flush(); os._exit(1 if fails else 0)



def part_owner_steps():
    """Scenario test for the owner's steps on an item's checklist (rules N2, N4 and N5 of that design, for his part only) — fixture data, the tools called in-process, no live store, no network.

Covers: an item that asks him for a decision gets the open step `Oliver: <the Decide part of the ask>` from the server, written by the server (a session's update leaves it); through
create with an ask and through an update that adds the ask; a step= (the your-step state) gets `Oliver: <the step>`; a `Oliver:` line a session wrote already is adopted (no second step beside it); a changed
ask drops the old step and adds the new; his answer on the board ticks the step, done by him at the answer's time, with the picked option after an arrow (his words quoted for a text
answer), once, and a second answer adds nothing; Done on a your-step ticks it; a note on a your-step ticks nothing, whatever its words, until the session that takes the item judges it (done, a close, a step handed back, a
time park, a drop), and no other write of that session does; an item stored before the server made his steps gets the step, done, with his answer; a session whose `done`
names his step while the item waits on him is refused and nothing is written, and may withdraw the ask, which drops his open step by that session (a stored your-step no call clears any more: step= sets it, a close drops it); a close settles it; the
wake pass and an idle write create and tick nothing wrongly; the stored fields stay what decides (the step follows needs, ask, the stored state and step on every save, N5).

    tests/run-suite step_shapes        → exit 0 / 1"""
    import json, logging, os, pathlib, re, subprocess, sys, time

    SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
    import _scratch, _instance
    tmp = _scratch.mkdtemp(prefix="oliverstepstest-"); T = pathlib.Path(tmp)
    BOARD = "https://board.example.org"


    def write_toml():
        toml = _instance.apply(_instance.base_toml())
        for pat, rep in ((r'(?m)^prefixes = .*$', 'prefixes = ["[work] ", "[home] "]'), (r'(?m)^board_url = "[^"]*"', f'board_url = "{BOARD}"'),
                         (r'(?m)^base_url = "[^"]*"', f'base_url = "{BOARD}"'),
                         (r'(?m)^ui_open = true', 'ui_open = false'), (r'(?m)^sync = false', 'sync = true'), (r'(?m)^issues_repo = ""', 'issues_repo = "o/r"'),
                         (r'(?m)^api_url = "[^"]*"', 'api_url = "http://127.0.0.1:9"'), (r'(?m)^token_file = ""', f'token_file = "{tmp}/github.token"')):
            toml, n = re.subn(pat, rep, toml); assert n == 1, pat
        _env.write(tmp, toml, person=True)      # never the host's sala store (session links off)


    write_toml()
    (T / "github.token").write_text("test-token\n")
    os.environ.update(STACKSHOT_FLEET_DIR=f"{tmp}/fleet"); os.environ.pop("STACKSHOT_URL", None)
    for d in ("store/a", "fleet/a", "state/anchor-hub", "brain/projects", "secrets"): (T / d).mkdir(parents=True)
    OWNER = "00000000-0000-4000-8000-000000000001"
    AGENT = "00000000-0000-4000-8000-000000000002"
    now = time.time()
    (T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "testbox", "claude": "1.0.0"}))
    (T / "fleet/a/sessions.json").write_text(json.dumps({OWNER: {"name": "home-here", "machine": "a", "seen": now}, AGENT: {"name": "home-agent", "machine": "a", "seen": now}}))
    (T / "store/projects.json").write_text(json.dumps({"pages": {"projects/alpha": {"title": "Alpha", "name": "Alpha", "org": "home", "tags": [], "type": "project",
                                                                                    "session": "home-agent", "status": "active", "board": [], "board_open": 0}}}))
    DESC = "- Goal: A thing, finished when it works"
    ASK = "Decide: whether to ship it now · Recommend: ship · Stakes: a day either way · By: no date"
    ASK2 = "Decide: whether to wait for the next release · Recommend: wait · Stakes: a week either way · By: no date"
    OPTS = [{"label": "Wait", "line": "Wait for the next release", "recommended": False}, {"label": "Ship", "line": "Ship it now as it is", "recommended": True}]
    STEP = "check that the box answers and say so"
    D1, D2 = "whether to ship it now", "whether to wait for the next release"
    def item(i, status="open", **meta):
        (T / f"store/a/{i}.json").write_text(json.dumps({"id": str(i), "subject": f"[home] item a{i}", "description": DESC, "status": status,
                                                         "updated": now - 3600, "state_updated": now - 3600, "confirmed": now - 3600,
                                                         "metadata": {"owner": OWNER, "project": "projects/alpha", "needs": ["home-agent"], "next": "home-agent: build it", **meta}}))
    for i in (*range(1, 20), 23, 24, 25, 26, 27, 28, 29, 30, 31, 32, *range(35, 40), *range(60, 74)):
        item(i)                                                       # items in the agent's hands
    item(20, needs=["decision"], ask=ASK, options=OPTS)               # asked before the server made his steps: the list holds no step of his
    item(21, needs=["decision"], ask=ASK, options=OPTS, next="home-agent: build it\nOliver: pick the release path")      # …with a `Oliver:` line a session wrote
    item(22, state="your-step", step=STEP, needs=["home-agent"], next="home-agent: prepare the box")                         # …a your-step stored without his step on the list
    CMD = "run `for p in a b; do echo $p; done` in a build-box terminal"
    for i in (33, 34): item(i, state="your-step", step=CMD, next="home-agent: build it")      # a your-step whose step carries a command
    item(75, state="your-step", step=STEP, needs=["home-agent"], next="home-agent: build it\nOliver: call the office\nOliver: bring the papers")      # a your-step whose next already holds two steps of his
    item(76, state="your-step", step=STEP, needs=["home-agent"], next="home-agent: build it\nOliver: call the office")      # as 75, for the clear_next case
    item(74, step=STEP)                                                                                    # a step stored with no your-step state (an older write): step="none" still has something to withdraw
    (T / "store/next-id").write_text("40"); (T / "store/anchors.json").write_text("{}")
    (T / "brain/projects/alpha.md").write_text("---\ntitle: Alpha\n---\n\n# Alpha\n")
    git = lambda *a: subprocess.run(["git", "-C", f"{tmp}/store", "-c", "user.name=t", "-c", "user.email=t@example.invalid", *a], check=True, capture_output=True)
    git("init", "-q"); git("add", "-A"); git("commit", "-q", "-m", "fixture")
    sys.path.insert(0, STACK); logging.disable(logging.INFO)
    fails = []; ran = []
    def check(name, cond, got=None):
        ran.append(name)
        if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:900]}" if got is not None else ""))
    def rd(i): return json.loads((T / f"store/a/{i}.json").read_text())
    def mt(i): return rd(i)["metadata"]

    from stackshot.web import server; from stackshot.web.tools import anchors as _wt_anchors; from stackshot.web.tools import route as _wt_route; from stackshot.model import steps as S; from stackshot.model import nextlines as NL; from stackshot.model import owner_steps as HS; from stackshot.web import itempage as IP; from stackshot.model import next_backfill as NB
    from stackshot.model import line_forms as _forms
    from stackshot.service import answer as answer_svc
    from stackshot.service import store as _service_store
    from stackshot.core import instance as _core_instance
    from fastmcp.exceptions import ToolError
    from stackshot.web import publish as _web_publish
    from stackshot.service import wakes as wakes_svc
    from stackshot.web.tools import complete as _wt_complete
    from stackshot.web.tools import create as _wt_create
    from stackshot.web.tools import update as _wt_update
    _env.no_publish()
    _env.no_owing_note()        # the page rule is not under test here
    told = []
    _env.notices(lambda gid, owner, note, tag="wake": told.append((gid, owner, note, tag)))
    def refused(name, f, *want, i=None):
        was = rd(i) if i is not None else None
        try:
            out = f(); check(name, False, out)
        except ToolError as e:
            check(name, all(w in str(e) for w in want) and (was is None or rd(i) == was), str(e))
    def upd(i, **kw): return _wt_update.stackshot_update(f"a{i}", sender="home-agent", **kw)
    def st(i): return [(x["status"], x["text"]) for x in S.view(mt(i), keeper=OWNER)]
    def his(i): return [(s, t) for s, t in st(i) if t.startswith("Oliver:")]
    def writers(i): return dict(NL.resolve(mt(i), OWNER))
    OPEN = lambda t: ("open", t)
    H1, H2 = f"Oliver: {D1}", f"Oliver: {D2}"

    # ---- 1. N2: an ask makes his step
    r = upd(1, needs="decision", ask=ASK, options=OPTS)
    check("an update that adds a decision ask: the server adds the open step `Oliver: <Decide part>` at the end of the list", his(1) == [OPEN(H1)] and st(1)[0] == OPEN("home-agent: build it"), st(1))
    check("…it is a line of next too, written by the server, not by the session (a session's update never replaces it)", H1 in mt(1)["next"].splitlines() and writers(1).get(H1) == _core_instance.NAME, (mt(1), writers(1)))
    check("…recorded as the server's step", mt(1).get("owner_step") == H1, mt(1))
    upd(1, next="home-agent: build it, then test it")
    check("a session's next write replaces its own lines and leaves his step", his(1) == [OPEN(H1)] and "home-agent: build it, then test it" in mt(1)["next"], st(1))
    upd(1, description="- Goal: A thing, finished when it works\n- one more fact")
    check("a write that touches neither the ask nor the next adds no second step", len(his(1)) == 1 and mt(1)["next"].count(H1) == 1, st(1))

    r = _wt_create.stackshot_create(subject="[home] decide the thing", description=DESC, project="projects/alpha", needs="decision", ask=ASK, options=OPTS, next="home-agent: build it", sender="home-agent")
    cid = re.match(r"created (\S+)", r).group(1)
    cm = _service_store._load(cid)["metadata"]
    check("a create with an ask: his step is on the list from the first save, written by the server", [(x["status"], x["text"]) for x in S.view(cm, keeper=OWNER) if x["text"].startswith("Oliver:")] == [OPEN(H1)]
          and dict(NL.resolve(cm, OWNER)).get(H1) == _core_instance.NAME, (r, cm))

    r = upd(2, step=STEP)
    check("a step= (the your-step state) gets `Oliver: <the step>`", his(2) == [OPEN(f"Oliver: {STEP}")], (st(2), r))

    # ---- 2. adoption: a `Oliver:` line that stands is not doubled
    r = upd(3, next="home-agent: build it\nOliver: pick the release path")
    r = upd(3, needs="decision", ask=ASK, options=OPTS)
    check("a `Oliver:` line a session wrote about something else stays the session's: the server adds its step beside it", his(3) == [OPEN("Oliver: pick the release path"), OPEN(H1)] and mt(3).get("owner_step") == H1, st(3))
    r = answer_svc._answer("a3", "Ship", "", "")
    check("…and his answer ticks the server's step only; the session's line stays open", r == "decision" and his(3) == [OPEN("Oliver: pick the release path"), ("done", f"{H1} → Ship")], his(3))

    # a session's line that says what the ask says is adopted: recorded as the server's step, none beside it
    r = upd(18, next="home-agent: build it\nOliver: whether to ship it now")
    r = upd(18, needs="decision", ask=ASK, options=OPTS)
    check("a `Oliver:` line that says the same as the ask is adopted: one step, recorded as the server's", his(18) == [OPEN(H1)] and mt(18)["next"].count("Oliver:") == 1 and mt(18).get("owner_step") == H1, (st(18), mt(18)))
    r = upd(18, clear_ask=True, clear_options=True, needs="home-agent")
    check("…and withdrawing the ask drops the adopted line like the server's own", [s for s, _ in his(18)] == ["dropped"] and "owner_step" not in mt(18), st(18))

    TQ = "Oliver: open [the pane](https://sala.example/#s=home-pane) and answer: `Run it now, or wait?`"
    r = upd(25, next=f"home-agent: build it\n{TQ}")
    r = upd(25, step="Answer home-pane's question in its terminal")
    check("the terminal prompt's own question line is his step itself: adopted, recorded, no second step beside it", his(25) == [OPEN(TQ)] and mt(25).get("owner_step") == TQ, (st(25), mt(25)))
    r = upd(25, priority="p1")
    check("…and a later save leaves it as it is (no reword to the step's summary)", his(25) == [OPEN(TQ)] and mt(25).get("owner_step") == TQ, st(25))

    # a session's `Oliver:` line about something else (a review request, a stale command) never blocks the server's step, is never ticked or dropped by it
    r = upd(16, next="home-agent: build it\nOliver: review PR 12 when you can")
    r = upd(16, needs="decision", ask=ASK, options=OPTS)
    check("a session's `Oliver: review PR 12` line then an ask: the server adds its own step beside it", his(16) == [OPEN("Oliver: review PR 12 when you can"), OPEN(H1)] and mt(16).get("owner_step") == H1, st(16))
    r = answer_svc._answer("a16", "Ship", "", "")
    check("…his answer ticks the server's step, never the PR 12 line", r == "decision" and his(16) == [OPEN("Oliver: review PR 12 when you can"), ("done", f"{H1} → Ship")], his(16))
    r = upd(17, next="home-agent: build it\nOliver: run uptime")
    r = upd(17, step=STEP)
    check("a stale `Oliver: run uptime` line stands: a new your-step still gets its own step beside it", his(17) == [OPEN("Oliver: run uptime"), OPEN(f"Oliver: {STEP}")] and mt(17).get("owner_step") == f"Oliver: {STEP}", st(17))
    r = upd(17, done=["Oliver: run uptime"])
    check("a session may tick its own `Oliver:` line while his step stands (it is not his step), and his step stays open", his(17) == [("done", "Oliver: run uptime"), OPEN(f"Oliver: {STEP}")], st(17))
    refused("…while done on the server's step is still refused", lambda: upd(17, done=[f"Oliver: {STEP}"]), "only his answer", i=17)

    # ---- 3. a changed ask rewords the step
    r = upd(4, needs="decision", ask=ASK, options=OPTS)
    check("(setup) item the item asks", his(4) == [OPEN(H1)], st(4))
    r = upd(4, ask=ASK2, options=OPTS)
    check("a changed ask: the old step is dropped and the new one added, in that order, once", [s for s, _ in his(4)] == ["dropped", "open"] and his(4)[0][1] == H1 and his(4)[1][1] == H2 and mt(4)["next"].count("Oliver:") == 1, st(4))
    check("…the drop is the server's, with a time", mt(4)["steps"][[x["text"] for x in mt(4)["steps"]].index(H1)]["by"] == _core_instance.NAME, mt(4)["steps"])

    # ---- 4. N4: his answer ticks, shown on the step
    t0 = time.time()
    r = answer_svc._answer("a1", "Ship", "", "")
    s1 = [x for x in mt(1)["steps"] if x["text"].startswith("Oliver:")]
    check("his option answer ticks his step: done by Oliver, at the answer's time, the picked label after an arrow", r == "decision" and len(s1) == 1 and s1[0]["status"] == "done" and s1[0]["by"] == "Oliver"
          and t0 - 1 <= s1[0]["at"] <= time.time() + 1 and s1[0]["text"] == f"{H1} → Ship", s1)
    check("…the step has left next (next holds the open lines only), the server's record of it is gone", H1 not in mt(1)["next"] and "owner_step" not in mt(1), mt(1))
    check("…and the item no longer waits on him", "decision" not in (mt(1).get("needs") or []) and "ask" not in mt(1), mt(1))
    r2 = answer_svc._answer("a1", "Ship", "", "")
    check("a second answer is stale and adds nothing", r2 == "stale" and rd(1) == rd(1) and len(his(1)) == 1, (r2, his(1)))
    b1 = rd(1)
    upd(1, next="home-agent: look at the result", dropped=["home-agent: build it, then test it"])
    check("a later session write adds no step of his (the item does not wait on him)", his(1) == [("done", f"{H1} → Ship")] and rd(1)["metadata"]["steps"][-1]["status"] in ("open",), his(1))

    r = upd(5, needs="decision", ask=ASK, options=OPTS)
    r = answer_svc._answer("a5", "", "ship it after lunch, not before the demo today and not on a Friday either, please keep that in mind", "answer")
    check("a text answer ticks the step with his words quoted after the arrow, cut at 60 characters", r == "decision" and his(5)[0][0] == "done" and re.fullmatch(rf'{re.escape(H1)} → "ship it after lunch.{{40,70}}…"', his(5)[0][1]), his(5))

    r = answer_svc._answer("a20", "Wait", "", "")
    check("an item that asked before the server made his steps gets the step now, done, with his answer", r == "decision" and his(20) == [("done", f"{H1} → Wait")] and mt(20)["steps"][-1]["by"] == "Oliver", (his(20), mt(20).get("steps")))

    r = answer_svc._answer("a21", "Ship", "", "")
    check("a `Oliver:` line a session wrote about something else, on a stored ask: his answer adds the server's step and ticks it, the session's line stays open", r == "decision" and his(21) == [OPEN("Oliver: pick the release path"), ("done", f"{H1} → Ship")], his(21))

    # ---- 5. Done on a your-step
    r = answer_svc._answer("a2", "", "", "done")
    check("Done on a your-step ticks his step (the path that is there): done by Oliver, no arrow", r == "done" and his(2) == [("done", f"Oliver: {STEP}")] and mt(2)["steps"][-1]["by"] == "Oliver", (r, his(2)))
    r = answer_svc._answer("a22", "", "", "done")
    check("Done on a your-step stored before the server made his steps leaves the list as it was (nothing to tick)", r == "done" and his(22) == [] , (r, st(22)))

    # ---- 5b. an answer to an ask ticks the ask's step, never the step of a your-step that stands beside it (only his Done or a note on the step does that)
    r = upd(33, needs="decision", ask=ASK, options=OPTS)
    HC = f"Oliver: {CMD}"
    check("(setup) a your-step with a command, then an ask beside it: his step is the command's, one line", (HC in [t for _, t in his(33)]) and [s for s, t in his(33) if t == HC] == ["open"], st(33))
    r = answer_svc._answer("a33", "Ship", "", "")
    check("his plain answer to the ask is recorded and the ask leaves", r == "decision" and "ask" not in mt(33) and "decision" not in (mt(33).get("needs") or []), (r, mt(33)))
    check("…but it does not tick the step that tells him to run the command: that line stays open, once, and the answer is its own done line",
          [(s, t) for s, t in his(33) if s == "open"] == [OPEN(HC)] and ("done", f"{H1} → Ship") in his(33) and HC not in [t for s, t in his(33) if s == "done"], his(33))
    check("…the your-step stands, the recorded step is still the command's, and nothing was added a second time", mt(33).get("state") == "your-step" and mt(33).get("owner_step") == HC and mt(33)["next"].count(HC) == 1, mt(33))
    upd(33, priority="p1")
    check("…a later session write adds no fresh copy of it", [t for s, t in his(33) if s == "open"] == [HC], st(33))
    r = answer_svc._answer("a33", "", "", "send")
    check("only his Done ticks the command's step (done by him, no arrow)", r == "done" and (("done", HC) in his(33)) and not [1 for s, _ in his(33) if s == "open"], (r, his(33)))
    upd(34, needs="decision", ask=ASK, options=OPTS)
    r = answer_svc._answer("a34", "", "yes please, go on", "answer")
    check("a free-text answer to the ask leaves the command's step open too", r == "decision" and [t for s, t in his(34) if s == "open"] == [HC], (r, his(34)))

    # ---- 6. N4: a session cannot tick his step; it may withdraw
    r = upd(6, needs="decision", ask=ASK, options=OPTS)
    refused("a session's done naming his step while the item waits on him is refused, naming his answer and the withdrawal", lambda: upd(6, done=[2]), "only his answer", "withdraw", i=6)
    refused("…by its exact text too", lambda: upd(6, done=[H1]), "only his answer", i=6)
    check("…the step is still open and the ask stands", his(6) == [OPEN(H1)] and mt(6)["needs"] == ["decision"] and mt(6)["ask"] == ASK, st(6))
    r = upd(6, clear_ask=True, clear_options=True, needs="home-agent")
    check("withdrawing the ask drops his open step, by the session that withdrew it", [s for s, _ in his(6)] == ["dropped"] and mt(6)["steps"][-1]["by"] == "home-agent" and H1 not in mt(6)["next"] and "owner_step" not in mt(6), (st(6), mt(6)))
    r = answer_svc._answer("a6", "Ship", "", "")
    check("…and an answer that comes after is stale: nothing ticks", r == "stale" and [s for s, _ in his(6)] == ["dropped"], (r, his(6)))

    # ---- 6b. withdrawing the ask with the clear flags (clear_ask, clear_options, clear_needs) leaves no open step of his; an answered step stays done; a replaced ask drops the old step and adds the new
    r = upd(26, needs="decision", ask=ASK, options=OPTS)
    r = upd(26, clear_ask=True, clear_options=True, clear_needs=True)
    check("clear_ask with clear_options and clear_needs drops his open step, by the session, and the record of it goes", "ask" not in mt(26) and [s for s, _ in his(26)] == ["dropped"] and mt(26)["steps"][-1]["by"] == "home-agent"
          and H1 not in mt(26).get("next", "") and "owner_step" not in mt(26) and all(s != "open" for s, _ in his(26)), (st(26), mt(26)))
    r = upd(27, needs="decision", ask=ASK, options=OPTS)
    r = answer_svc._answer("a27", "Ship", "", "")
    r = upd(27, clear_ask=True, clear_options=True, clear_needs=True)
    check("a step he answered stays done when a later update clears the ask", his(27) == [("done", f"{H1} → Ship")], (r, st(27)))
    r = upd(28, needs="decision", ask=ASK, options=OPTS)
    r = upd(28, ask=ASK2, options=OPTS)
    check("a replaced ask drops the old open step and adds the new one", [x for x in his(28)] == [("dropped", H1), OPEN(H2)] and mt(28).get("owner_step") == H2, st(28))
    r = upd(28, clear_ask=True, clear_options=True, clear_needs=True)
    check("…and clearing the ask afterwards drops the new step too", [s for s, _ in his(28)] == ["dropped", "dropped"] and "owner_step" not in mt(28), (st(28), mt(28)))
    r = upd(31, needs="decision", ask=ASK, options=OPTS)
    p31 = T / "store/a/31.json"; j31 = json.loads(p31.read_text()); j31["metadata"].update(after=["a2"], ask_by="2030-01-01", wait_kind="item"); p31.write_text(json.dumps(j31))      # the item now waits after another open item: it is no longer his move, yet its step of his stands open
    r = upd(31, clear_ask=True, clear_options=True, clear_needs=True)
    check("clearing the ask drops his open step also when the item had stopped waiting on him before (a wait on another item's close)", "ask" not in mt(31) and [s for s, _ in his(31)] == ["dropped"] and "owner_step" not in mt(31), (st(31), mt(31)))
    r = upd(32, needs="decision", ask=ASK, options=OPTS)
    p32 = T / "store/a/32.json"; j32 = json.loads(p32.read_text()); j32["metadata"].update(after=["a2"], ask_by="2030-01-01", wait_kind="item"); p32.write_text(json.dumps(j32))
    r = upd(32, description="- Goal: A thing, finished when it works\n- another fact")
    check("a stale open step of his on an item that does not wait on him is dropped by any session write, ask or no", [s for s, _ in his(32)] == ["dropped"] and "owner_step" not in mt(32), (st(32), mt(32)))
    r = upd(29, needs="decision", ask=ASK, options=OPTS)
    r = upd(29, clear_needs=True)
    check("clear_needs that removes the decision leaves no open step of his", all(s != "open" for s, _ in his(29)) and "owner_step" not in mt(29), (st(29), mt(29)))
    r = upd(30, needs="decision", ask=ASK, options=OPTS)
    r = upd(30, clear_ask=True, clear_options=True, clear_needs=True, next="home-agent: build it, then test it")
    check("the same withdrawal in a call that also writes next drops his step and keeps the session's line", [s for s, _ in his(30)] == ["dropped"] and "home-agent: build it, then test it" in mt(30)["next"], (st(30), mt(30)))


    r = upd(7, step=STEP)
    check("(setup) a your-step", his(7) == [OPEN(f"Oliver: {STEP}")], st(7))
    r = upd(7, step="none")
    check("withdrawing a your-step (step=\"none\": the state goes) drops his open step", [s for s, _ in his(7)] == ["dropped"] and "state" not in mt(7) and "step" not in mt(7), (his(7), mt(7)))
    check("…the reply says the step is withdrawn, and the mover is no longer him", "step withdrawn" in r and mt(7).get("mover") != OWNER, (r, mt(7)))
    from stackshot.core import call_log as _CL
    was7 = (st(7), mt(7).get("mover"))
    _tok = _CL.begin()
    r = upd(7, step="none")
    _fx = _CL.end(_tok)
    check("step=\"none\" on an item that stores no step is no refusal: nothing changes, and the server tells it (counted as a fix, told in its reply)",
          [k for k, _ in _fx] == ["step-none"] and "stores no step" in _fx[0][1] and (st(7), mt(7).get("mover")) == was7 and "step withdrawn" not in r, (_fx, r))
    _tok = _CL.begin()
    r = upd(74, step="none")
    _fx = _CL.end(_tok)
    check("step=\"none\" on an item that stores a step but no your-step state withdraws it: no step-none fix is told (the guard reads the stored step, not only the state)", "step" not in mt(74) and "step-none" not in [k for k, _ in _fx], (_fx, mt(74)))
    check("…and a step-none no-op changes no bookkeeping (no History line, no mover change), so it has no line of its own beyond the reply's", not any("step" in (x.get("text") or "").lower() for x in (mt(7).get("stall") or {}).get("log") or []), mt(7).get("stall"))

    r = upd(8, step=STEP)
    refused("a session's done on a your-step's Oliver line is refused as well", lambda: upd(8, done=[2]), "only his answer", i=8)

    r = upd(19, needs="decision", ask=ASK, options=OPTS)
    r = upd(19, done=[2], clear_ask=True, clear_options=True, needs="home-agent")
    check("a done on his step in the same call that withdraws the ask is no refusal: the ask goes, no step of his stays open", "ask" not in mt(19) and "decision" not in (mt(19).get("needs") or []) and all(s != "open" for s, _ in his(19)) and "owner_step" not in mt(19), (st(19), mt(19)))

    # ---- his note on a your-step (step-reply, waits/parked_step.py): the server applies the two notes it reads whole; any other ticks nothing, whatever its words, and the session that takes the item says by its act what the note was
    import datetime as _dtn
    from stackshot.service import watching as watching_svc
    from stackshot.web.tools import get as _wt_get
    NOTE, LINE, NEW = "the box answers, port 22 is open", f"Oliver: {STEP}", "turn the box off and on again"
    TICKED = lambda text: ("done", f'{LINE} → "{text}"')
    def note(i, text=NOTE):      # a step of his stands, then his note on it
        if i > 99: item(i)
        upd(i, step=STEP); told.clear()
        return answer_svc._answer(f"a{i}", "", text, "send")
    def num(i): return 1 + [t for _, t in st(i)].index(LINE)
    def waits_for_judgment(i): return his(i) == [OPEN(LINE)] and mt(i).get("owner_step") == LINE and "noted_step" in mt(i)
    r = note(23)
    check("his note on a your-step ticks nothing, a plain result included: the step stays open and the item is with the session that takes it", r == "stepreply" and waits_for_judgment(23) and "state" not in mt(23) and mt(23).get("mover") == "home-agent", (r, st(23), mt(23)))
    check("…the session is told which step to mark when the note finishes it, and get says that the note is not judged yet", any(f"mark it done (done=[{num(23)}])" in t[2] for t in told) and f"note on step {num(23)} is not judged yet" in _wt_get.stackshot_get("a23"), told)
    r = upd(23, done=[num(23)])
    check("…its done on that step ticks it: the step shows the note as his answer, done by him when he wrote it, and the server's records of it go", his(23) == [TICKED(NOTE)] and not {"owner_step", "noted_step"} & set(mt(23))
          and [(x["by"], x["at"]) for x in mt(23)["steps"] if x["text"].startswith("Oliver:")] == [("Oliver", mt(23)["answers"][-1]["ts"])], (st(23), mt(23)))
    check("…the lines the session wrote stay open, and get says no more about the note", ("open", "home-agent: build it") in st(23) and "not judged yet" not in _wt_get.stackshot_get("a23"), st(23))
    WORDS = ("done, what comes next?", "it works fine now, but why did it stop?", "it works from anywhere, so leave it",
             "\ud574\ub1a8\uc5b4, \uadf8\ub7fc \uc774\uc81c \ubb50 \ud574?", "\uc798 \ub3cc\uc544\uac00\ub294\ub370 \uc774\uac74 \uc65c \uc774\ub798?", "see the log in the thread")
    for i, text in enumerate(WORDS, 100):
        r = note(i, text)
        check(f"a note leaves his step open whatever its words ({ascii(text)})", r == "stepreply" and waits_for_judgment(i), (r, st(i), mt(i)))
    r = upd(100, step=STEP)
    check("a question answered and the same step handed back: the one line stays, open, and it is his your-step again", his(100) == [OPEN(LINE)] and mt(100).get("state") == "your-step" and mt(100).get("mover") == "Oliver" and "noted_step" not in mt(100), (st(100), mt(100)))
    refused("…and a session's done on it is refused again: the note was judged as no answer", lambda: upd(100, done=[num(100)]), "only his answer", i=100)
    r = upd(101, step=NEW)
    check("a new step handed back replaces the noted one: the old line dropped, the new one open", his(101) == [("dropped", LINE), OPEN(f"Oliver: {NEW}")] and "noted_step" not in mt(101), (st(101), mt(101)))
    r = upd(102, done=[num(102)], step=NEW)
    check("the noted step marked done in the call that hands him the next one: the first shows his note, the second is open", his(102) == [TICKED(WORDS[2]), OPEN(f"Oliver: {NEW}")] and mt(102).get("state") == "your-step", (st(102), mt(102)))
    upd(103, work={"text": "reading the log of the box"}); upd(103, next="home-agent: build it\nhome-agent: read the log of the box"); upd(103, description="- Goal: A thing, finished when it works\n- one more fact")
    check("a write about something else (a work line, the session's own next, the description) neither ticks, drops nor judges the noted step", waits_for_judgment(103), (st(103), mt(103)))
    r = upd(103, clear_next=True, next="home-agent: read the log again")
    check("…and a wipe of next, which names no step, leaves it open too", [s for s, _ in his(103)] == ["dropped", "open"] and his(103)[-1] == OPEN(LINE) and "noted_step" in mt(103) and mt(103)["next"].count(LINE) == 1, (st(103), mt(103)))
    r = upd(104, step="none")
    check("step=\"none\" withdraws the noted step and says so", his(104) == [("dropped", LINE)] and "step withdrawn" in r and not {"owner_step", "noted_step"} & set(mt(104)), (r, st(104), mt(104)))
    r = upd(105, dropped=[num(105)]); upd(105, priority="p1")
    check("dropped=[n] withdraws the noted step, and no later save brings it back", his(105) == [("dropped", LINE)] and not {"owner_step", "noted_step"} & set(mt(105)), (st(105), mt(105)))
    item(106); upd(106, done=[1], step=STEP); answer_svc._answer("a106", "", "which port is it?", "send")
    r = upd(106, next="home-agent: find the port")
    check("the noted step first in next does not keep the session that judges it from writing the item", waits_for_judgment(106) and OPEN("home-agent: find the port") in st(106), (r, st(106)))
    note(107, "after the trip"); _soon = (_dtn.datetime.now() + _dtn.timedelta(days=1)).strftime("%Y-%m-%dT19:00")
    r = upd(107, until=_soon, wait_reason="Oliver said he will do the step after the trip")
    check("a time park by the session keeps the step open while the item waits", his(107) == [OPEN(LINE)] and mt(107)["noted_step"]["armed"] and mt(107).get("until") == _soon, (r, st(107), mt(107)))
    watching_svc.watch_fire("a107", "time", time.time() + 400 * 86400, {})
    check("…and the step is his your-step again when the wait ends", his(107) == [OPEN(LINE)] and mt(107).get("state") == "your-step" and mt(107).get("step") == STEP and "noted_step" not in mt(107), (st(107), mt(107)))
    def closed(i, outcome): _wt_complete.stackshot_complete(f"a{i}", outcome=outcome, reason="the box is in use as asked", description="- Goal: A thing, shipped", sender="home-agent"); return [(x["status"], x["text"]) for x in S.view(mt(i), closed=True, keeper=OWNER) if x["text"].startswith("Oliver:")]
    note(108); note(109)
    check("a close as done judges the note as the answer: the step shows it", (got := closed(108, "done")) == [TICKED(NOTE)] and "noted_step" not in mt(108), got)
    check("…a close as dropped does not", (got := closed(109, "dropped")) == [("dropped", LINE)], got)
    r = note(110, "ran it")
    check("a note that is only his word that it is done still ticks the step by itself", r == "stepreply" and his(110) == [TICKED("ran it")] and "noted_step" not in mt(110), (st(110), mt(110)))
    note(111); r = upd(111, needs="decision", ask=ASK, options=OPTS)
    check("a decision asked in place of the noted step replaces it, and his pick ticks the decision only", his(111) == [("dropped", LINE), OPEN(H1)] and answer_svc._answer("a111", "Ship", "", "") == "decision" and his(111) == [("dropped", LINE), ("done", f"{H1} → Ship")], (st(111), mt(111)))

    r = upd(9, needs="decision", ask=ASK, options=OPTS)
    r = upd(9, dropped=[2])
    check("a session may drop his step (dropped is not a tick): while the ask stands the server puts a new open step back, the list and the item agree (N5)", [s for s, _ in his(9)] == ["dropped", "open"], st(9))

    # ---- 7. N5: the list follows the fields on every save, closes settle
    r = upd(10, needs="decision", ask=ASK, options=OPTS)
    p = T / "store/a/10.json"; j = json.loads(p.read_text()); j["metadata"].pop("steps", None); j["metadata"]["next"] = "home-agent: build it"; j["metadata"].pop("next_by", None); j["metadata"].pop("owner_step", None); p.write_text(json.dumps(j))
    upd(10, description="- Goal: A thing, finished when it works\n- a second fact")
    check("an item that waits on him with no step of his on its list gets one on any save (N5: the fields decide)", his(10) == [OPEN(H1)], st(10))
    r = _wt_complete.stackshot_complete("a10", outcome="done", reason="shipped as asked", description="- Goal: A thing, shipped", sender="home-agent")
    check("a close settles his open step (N8: done with the outcome), the server adds nothing", rd(10)["status"] == "completed" and all(x["status"] != "open" for x in S.view(mt(10), closed=True, keeper=OWNER)), S.view(mt(10), closed=True, keeper=OWNER))

    # ---- 8. the router and a hold's wake create and tick nothing wrongly
    import datetime as _dt
    # a decision item cannot be held (the model guard refuses it), so a hold is a wait of an item in an agent's hands: no step of his before or after its wake
    _w = (_dt.date.today() + _dt.timedelta(days=3)).isoformat()
    r = upd(11, hold=True, wake=_w, wait_basis=f"the vendor ships the part {_w}")
    b = rd(11)
    check("(setup) a held item in an agent's hands has no step of his", b["metadata"].get("until") and his(11) == [], st(11))
    wakes_svc.wake_pass(_dt.datetime.now(_dt.timezone.utc) + _dt.timedelta(days=10))
    a = rd(11)
    check("a wake pass over a held item makes no step of his and ticks none", not a["metadata"].get("hold") and his(11) == [], (his(11), told[-1:] if told else None))

    # ---- 10. his name once: a text written with his name at the front and one without read the same, and a line stored with it twice still matches
    SPELLINGS = [f"Oliver: {STEP}", f"oliver: {STEP}", f"OLIVER: {STEP}", f"Oliver (builder): {STEP}", f"**Oliver:** {STEP}", f"- Oliver: {STEP}", f"Oliver: Oliver: {STEP}", f"Oliver:  Oliver (lead): {STEP}", STEP]
    ONE = f"Oliver: {STEP}"
    check("line_of: every spelling is_named accepts (any case, a role, a marker, bold marks, the name twice) and the text without the name make one and the same line", all(HS.line_of(t) == ONE for t in SPELLINGS) and all(HS.is_named(t) for t in SPELLINGS[:-1]) and not HS.is_named(STEP), [HS.line_of(t) for t in SPELLINGS])
    check("line_of: another name stays in the text, and only a leading opener of his goes", HS.line_of("home-agent: build it") == "Oliver: home-agent: build it" and HS.line_of("Oliver: ask Oliver: now") == "Oliver: ask Oliver: now", (HS.line_of("home-agent: build it"), HS.line_of("Oliver: ask Oliver: now")))
    check("same_line: the name once, twice, in another case or with a role is one step; another action is not", HS.same_line(f"Oliver: Oliver: {STEP}", ONE) and HS.same_line(f"oliver (lead): {STEP}", ONE) and not HS.same_line(f"Oliver: {STEP} now", ONE) and not HS.same_line(f"home-agent: {STEP}", ONE))
    for n, spelling in zip((35, 36, 37, 38, 39, 72, 73), SPELLINGS[:7]):
        r = upd(n, step=spelling)
        check(f"a step= written as {spelling!r} makes the one line `{ONE}` (the stored line, its record and next hold his name once)", his(n) == [OPEN(ONE)] and mt(n).get("owner_step") == ONE and mt(n)["next"].count("Oliver:") == 1, (st(n), mt(n)))
    r = upd(60, step=STEP)
    check("(setup) a step= written without his name makes the same line", his(60) == [OPEN(ONE)] and mt(60).get("owner_step") == ONE, st(60))
    check("…so the shown line is the same for the text with the name and without it", [t for _, t in his(35)] == [t for _, t in his(60)], (his(35), his(60)))
    ASK_NAMED = "Decide: Oliver: whether to ship it now · Recommend: ship · Stakes: a day either way · By: no date"
    r = upd(61, needs="decision", ask=ASK_NAMED, options=OPTS)
    check("an ask whose Decide part opens with his name makes `Oliver: <the Decide part>` once, the same line as the ask without the name", his(61) == [OPEN(H1)] and mt(61).get("owner_step") == H1, (st(61), mt(61)))
    r = answer_svc._answer("a61", "Ship", "", "")
    check("…and his answer ticks it with the option after the arrow", r == "decision" and his(61) == [("done", f"{H1} → Ship")], his(61))

    # a step stored with his name twice (before the server stopped doubling it): later saves keep it as the one step, a session's done cannot tick it by any spelling, his answer ticks it
    DBL = f"Oliver: Oliver: {STEP}"
    def double(n):
        p = T / f"store/a/{n}.json"; j = json.loads(p.read_text()); m = j["metadata"]
        m["next"] = m["next"].replace(ONE, DBL); m["owner_step"] = DBL
        for x in m["steps"]: x["text"] = x["text"].replace(ONE, DBL)
        p.write_text(json.dumps(j))
    for n in (62, 63, 64):
        upd(n, step=STEP); double(n)
    check("(setup) the stored step reads with his name twice", his(62) == [OPEN(DBL)] and mt(62)["owner_step"] == DBL and DBL in mt(62)["next"], st(62))
    upd(62, description="- Goal: A thing, finished when it works\n- one more fact")
    check("a save over the step stored twice adds no second step and leaves the line as stored", his(62) == [OPEN(DBL)] and len([ln for ln in mt(62)["next"].splitlines() if ln.startswith("Oliver:")]) == 1 and mt(62)["owner_step"] == DBL, (st(62), mt(62)))
    for ref in (2, DBL, ONE, STEP, f"oliver: {STEP}"):
        refused(f"a session's done by {ref!r} on the step stored twice is refused (only his answer ticks it)", lambda ref=ref: upd(62, done=[ref]), "only his answer", i=62)
    r = upd(62, step=f"Oliver: {STEP}, then say so")
    check("a reworded step= drops the step stored twice and adds the new one with his name once", [s for s, _ in his(62)] == ["dropped", "open"] and his(62)[1][1] == f"{ONE}, then say so" and mt(62)["owner_step"] == f"{ONE}, then say so", st(62))
    r = upd(63, step="none")
    check("withdrawing the step stored twice drops it", [s for s, _ in his(63)] == ["dropped"] and "owner_step" not in mt(63), (st(63), mt(63)))
    r = answer_svc._answer("a64", "", "", "done")
    check("Done on the step stored twice ticks that step, once, and makes none beside it", r == "done" and his(64) == [("done", DBL)] and mt(64)["steps"][-1]["by"] == "Oliver", (r, st(64)))

    # a session's own line of his, stored with his name twice or once: done and dropped find it by position or exact first line, with the name, without it, or written twice
    for n, line in ((65, "Oliver: Oliver: review PR 12"), (66, "Oliver: Oliver: review PR 12"), (67, "Oliver: Oliver: review PR 12"), (68, "Oliver: review PR 12"), (69, "Oliver: review PR 12"), (70, "Oliver: Oliver: review PR 12"), (71, "Oliver: review PR 12")):
        upd(n, next=f"home-agent: build it\n{line}")
    check("(setup) a session's line of his is stored as it wrote it, twice or once", his(65) == [OPEN("Oliver: Oliver: review PR 12")] and his(68) == [OPEN("Oliver: review PR 12")], (his(65), his(68)))
    upd(65, done=["Oliver: review PR 12"])
    check("done by the line with his name once finds the line stored twice", his(65) == [("done", "Oliver: Oliver: review PR 12")] and "review PR 12" not in mt(65)["next"], (st(65), mt(65)["next"]))
    upd(66, done=["review PR 12"])
    check("done by the line without his name finds the line stored twice", his(66) == [("done", "Oliver: Oliver: review PR 12")], st(66))
    upd(67, done=["Oliver: Oliver: review PR 12"])
    check("done by the line written twice finds the line stored twice", his(67) == [("done", "Oliver: Oliver: review PR 12")], st(67))
    upd(70, dropped=[2])
    check("dropped by position finds the line stored twice", his(70) == [("dropped", "Oliver: Oliver: review PR 12")], st(70))
    upd(68, done=["Oliver: Oliver: review PR 12"])
    check("done by the line written twice finds the line stored once", his(68) == [("done", "Oliver: review PR 12")], st(68))
    upd(69, dropped=["review PR 12"])
    check("dropped by the line without his name finds the line stored once", his(69) == [("dropped", "Oliver: review PR 12")], st(69))
    upd(71, done=["oliver (lead): review PR 12"])
    check("done by the line with another case and a role finds the line stored once", his(71) == [("done", "Oliver: review PR 12")], st(71))

    steps_ = [{"text": "home-agent: build it", "status": "open", "by": "", "at": 0}, {"text": "Oliver: Oliver: review PR 12", "status": "open", "by": "", "at": 0}, {"text": "Oliver: review PR 13", "status": "open", "by": "", "at": 0}]
    check("steps.resolve: a ref with his name, without it, written twice, or by position finds his step", all(S.resolve(steps_, [r_], "done") == [1] for r_ in ("Oliver: review PR 12", "review PR 12", "Oliver: Oliver: review PR 12", 2, "oliver: review PR 12")) and S.resolve(steps_, ["review PR 13"], "done") == [2])
    try:
        S.resolve(steps_, ["build it"], "done"); check("steps.resolve: another session's step is not found by its words without its name", False)
    except S.StepError:
        check("steps.resolve: another session's step is not found by its words without its name", True)
    dup_ = steps_ + [{"text": "Oliver: review PR 12", "status": "open", "by": "", "at": 0}]
    try:
        S.resolve(dup_, ["review PR 12"], "done"); check("steps.resolve: a ref that fits two of his steps is refused and asks for the position", False)
    except S.StepError as e_:
        check("steps.resolve: a ref that fits two of his steps is refused and asks for the position", "matches steps 2, 4" in str(e_), str(e_))
    check("steps.resolve: the exact text wins over the looser reading", S.resolve(dup_, ["Oliver: review PR 12"], "done") == [3], S.resolve(dup_, ["Oliver: review PR 12"], "done"))

    # how it is shown: a line stored twice reads with his name once on the item page's lists
    check("the Next list's lines and the Your step block show his name once for a line stored twice", IP.next_lines("Oliver: Oliver: review PR 12", "home-agent")[0].text == "Oliver: review PR 12" and IP.next_lines("Oliver: review PR 12", "home-agent")[0].text == "Oliver: review PR 12"
          and S.strip_owner("Oliver: Oliver: review PR 12") == "review PR 12" and S.strip_owner("Oliver: review PR 12") == "review PR 12", IP.next_lines("Oliver: Oliver: review PR 12", "home-agent")[0].text)

    # the fill-in of his past decisions finds a done step stored with his name twice
    bf_meta = {"answers": [{"kind": "decision", "ts": 1000.0, "choice": "Ship", "text": "", "ask": ASK}],
               "steps": [{"text": f"Oliver: Oliver: {D1} → Ship", "status": "done", "by": "Oliver", "at": 9000.0}]}
    add_, have_ = NB.audit(bf_meta, "open", OWNER)
    bf_meta["steps"][0]["text"] = f"{H1} → Ship"
    add2_, have2_ = NB.audit(bf_meta, "open", OWNER)
    check("next_backfill finds a done step of his stored with his name twice or once, and adds none", add_ == [] and add2_ == [] and len(have_) == 1 and len(have2_) == 1 and have_[0]["why"].startswith("ticked by"), (add_, have_, add2_, have2_))

    # ---- 11. his step made from an ask is never read as a wait: an ask that ends "until Dec 6th" makes the line `Oliver: … until Dec 6th`, and no later write to the item is refused for it
    from stackshot.core import config as _cfg
    _model_cfg0 = dict(_cfg.CFG.get("model") or {}); _cfg.CFG["model"] = {**_model_cfg0, "switchover": True}      # the switchover judges every write whole, stored lines included: the live setting this section is about
    try:
        ASK_U = "Decide: which address the form gives as current while the family stays put until Dec 6th · Recommend: the old one · Stakes: a form · By: no date"
        U1 = "Oliver: which address the form gives as current while the family stays put until Dec 6th"
        item(80)
        upd(80, needs="decision", ask=ASK_U, options=OPTS)
        check("11 an ask whose Decide part ends 'until Dec 6th' makes his step, recorded as the server's line", his(80) == [OPEN(U1)] and mt(80).get("owner_step") == U1, (st(80), mt(80)))
        try:
            upd(80, description="- Goal: A thing, finished when it works\n- one more fact")
            check("11 …a write that touches neither next nor the ask passes: the server-made line is not judged as a wait", his(80) == [OPEN(U1)] and "one more fact" in rd(80)["description"], st(80))
        except ToolError as e_:
            check("11 …a write that touches neither next nor the ask passes: the server-made line is not judged as a wait", False, str(e_))
        try:
            upd(80, ask=ASK2, options=OPTS)
            check("11 …a reworded ask replaces the server-made line", [s_ for s_, _ in his(80)] == ["dropped", "open"] and his(80)[0][1] == U1 and his(80)[1][1] == H2 and mt(80).get("owner_step") == H2, st(80))
        except ToolError as e_:
            check("11 …a reworded ask replaces the server-made line", False, str(e_))
        try:
            upd(80, ask=ASK_U, options=OPTS, next="home-agent: build it, then test it")
            check("11 …an ask that ends 'until Dec 6th' set again beside a session's next write passes", his(80)[-1] == OPEN(U1) and "home-agent: build it, then test it" in mt(80)["next"], st(80))
        except ToolError as e_:
            check("11 …an ask that ends 'until Dec 6th' set again beside a session's next write passes", False, str(e_))
        # an item already stored in that state (his line from before the fix, the mark recorded) takes writes again
        item(81, needs=["decision"], ask=ASK_U, options=OPTS, next=f"home-agent: build it\n{U1}", owner_step=U1,
             steps=[{"text": "home-agent: build it", "status": "open", "by": "home-agent", "at": now - 7200}, {"text": U1, "status": "open", "by": _core_instance.NAME, "at": now - 7200}])
        try:
            upd(81, ask=ASK2, options=OPTS)
            check("11 an item stored with that line takes a plain ask reword, which replaces the line", his(81)[-1] == OPEN(H2) and mt(81).get("owner_step") == H2, st(81))
        except ToolError as e_:
            check("11 an item stored with that line takes a plain ask reword, which replaces the line", False, str(e_))
        # a session's own wait line is still a wait, beside his
        item(82, needs=["home-agent"], next="home-agent: waiting until 09:00 on the box")
        refused("11 a new session line 'x: waiting until 09:00' is still refused as a wait", lambda: upd(82, next="home-agent: waiting until 09:00 on the box"), "reads as a wait", i=82)
        item(83, needs=["decision"], ask=ASK_U, options=OPTS, next=f"{U1}\nhome-agent: waiting until 09:00 on the box", owner_step=U1,
             steps=[{"text": U1, "status": "open", "by": _core_instance.NAME, "at": now - 7200}, {"text": "home-agent: waiting until 09:00 on the box", "status": "open", "by": "home-agent", "at": now - 7200}])      # his line first: the first hit is his without the fix
        try:
            upd(83, description="- Goal: A thing, finished when it works\n- more"); check("11 a stored session wait line after his server-made line is still judged", False)
        except ToolError as e_:
            check("11 a stored session wait line after his server-made line is still judged, and the refusal names that line and none of his", "waiting until 09:00" in str(e_) and "stay put" not in str(e_) and "address" not in str(e_), str(e_))
            check("11 …and the refusal leaves the item as it was", rd(83)["metadata"]["next"].endswith("waiting until 09:00 on the box"), rd(83)["metadata"]["next"])
        # a `Oliver:` line a session wrote is no server line: the mark does not cover it
        item(84, needs=["home-agent"], next="home-agent: build it\nOliver: wait until Dec 6th for the form")
        refused("11 a `Oliver:` line a session wrote (no mark) is judged as any session's line", lambda: upd(84, description="- Goal: A thing, finished when it works\n- more"), "reads as a wait", i=84)
    finally:
        _cfg.CFG["model"] = _model_cfg0

    # ---- 8b. a summary the session dropped does not come back
    r = upd(75, step=STEP)
    check("(setup) step= on an item whose next holds two steps of his: the server's line for the summary is added beside them", [t for _, t in his(75)] == ["Oliver: call the office", "Oliver: bring the papers", f"Oliver: {STEP}"], st(75))
    n75 = [t for _, t in st(75)].index(f"Oliver: {STEP}") + 1
    r = upd(75, dropped=[n75])
    check("dropping the summary's line with dropped=[n] drops it and the server does not add it again", [s for s, _ in his(75)] == ["open", "open", "dropped"] and mt(75)["next"].count(f"Oliver: {STEP}") == 0, st(75))
    r = upd(75, priority="p1")
    check("…a later save leaves it dropped too", [s for s, _ in his(75)] == ["open", "open", "dropped"] and mt(75)["next"].count(f"Oliver: {STEP}") == 0, st(75))
    r = upd(75, step=f"{STEP}, then say so")
    check("…a new step text is a new step: its line is added", his(75)[-1] == OPEN(f"Oliver: {STEP}, then say so") and [s for s, _ in his(75)].count("dropped") == 1, st(75))

    upd(76, step=STEP)
    upd(76, dropped=[[t for _, t in st(76)].index(f"Oliver: {STEP}") + 1])
    r = upd(76, next="home-agent: build it", clear_next=True)
    check("a clear_next wipe resets what was dropped: the summary's line is made again while the step stands", his(76)[-1] == OPEN(f"Oliver: {STEP}") and mt(76)["next"].count(f"Oliver: {STEP}") == 1, st(76))

    # ---- 9. the pure helpers
    check("decide_of: the Decide part; a leading `Decide:` stripped; a watcher's ask cut at its first ` · `; plain words kept",
          _forms.decide_of(ASK) == D1 and _forms.decide_of("Decide:   x   · Recommend: y") == "x" and _forms.decide_of("is it there yet? · wake Fri") == "is it there yet?" and _forms.decide_of("") == "", _forms.decide_of(ASK))
    check("with_answer puts the arrow after the first line only, answer_words prefers the label", HS.with_answer("Oliver: a\n  more", "Ship") == "Oliver: a → Ship\n  more" and HS.answer_words("Ship", "x") == "Ship" and HS.answer_words("", "") == "")

    # ---- stage 5: the server's step is the item's member's (a list of two put where members() reads it)
    from stackshot.core import members as _mem5
    _mem5._seen = (_mem5._inputs(None), [_mem5.Person("Oliver"), _mem5.Person("Sam", ("SM",))])
    try:
        check("stage 5: line_of makes the step for the item's member; a text that opens with a member keeps that member; no item means the first member",
              HS.line_of("check it", {"mover": "SM"}) == "Sam: check it" and HS.line_of("check it") == "Oliver: check it" and HS.line_of("Sam: check it", {"mover": "Oliver"}) == "Sam: check it", HS.line_of("check it", {"mover": "SM"}))
        check("stage 5: two members' lines with the same words are two steps; a member's alias and name are one", not HS.same_line("Sam: x", "Oliver: x") and HS.same_line("SM: x", "Sam: x"), None)
    finally:
        _mem5._seen = None
    check("stage 5: with one member again the step is the first member's whoever the mover names", HS.line_of("check it", {"mover": "SM"}) == "Oliver: check it", None)

    print(("ok" if not fails else "FAILED") + f": owner_steps scenario,{len(ran)} checks" + (f", {len(fails)} failed" if fails else "")); sys.stdout.flush(); os._exit(1 if fails else 0)



def part_step_order_readers():
    """Scenario test: every reader of the open steps takes them in the order of their lines in next, or says why the order does not matter. Source only, no server.

A step's number is its slot in the stored list and never moves (done=[n] depends on it), so an open step that an update lists again keeps its slot while a line written after it in next may hold a
lower one: the stored list is not the order the steps were written. `steps.view` returns the list as stored; a reader that takes "the first open step", draws the open steps one by one, or asks which open
steps stand before another by stored position reads them in slot order and shows or acts on a different step than next, the page and `get` show first (the real case: an update sent A B C D, D already open
in an old slot, and the home page's Your step block, the audit and the pickup read D first). The one way to read the open steps in order is `steps.open_in_line_order` (or `steps.open_order` when the
position is needed too).

This test reads the code of the server (stackshot/**/*.py and tools/*.py) and finds, in every function, what reads a checklist by stored position:
  * a comprehension, loop or filter(lambda ...) over a checklist (the result of view, view_rows, member_rows, with_lines; a name or an attribute such as self.cl bound from one; a parameter named like one (view, steps, cl,
    checklist); or, whatever the parameter is called, one whose elements the function reads the status of and tests against OPEN / DONE / DROPPED, or hands to a steps function (open_order, apply, carry ...)) that tests the status of each step (== OPEN, != DONE and
    != DROPPED, `in` a set: any test that is not `== DONE` or `== DROPPED` alone) or compares the index it gets from enumerate;
  * a slice or an index of a checklist by a position that did not come from open_order (steps[:i], steps[i], steps[0], steps_old[j], self.cl[0], _steps.view(meta)[0]);
  * and the same inside any / all / sum / len / set / min / max / sorted when the walk carries a position (a slice, or the index of enumerate used); `next(...)` over open steps is always a "first open step".
A walk through open_in_line_order / open_order, and an index that came from open_order, is the answer. Anything else is a decision: use the helper, or list it in ORDER_FREE with how many such places the
function holds and why the order does not change what it does. A function whose count differs (a second walk added to a listed function) fails.

    tests/run-suite step_shapes      → exit 0 / 1"""
    import ast, os, sys, tempfile

    ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    SRC = ("stackshot", "tools")
    WALKERS = {"view", "view_rows", "member_rows", "with_lines"}      # calls that give a checklist as stored (view's open steps also carry their line)
    ORDERED = {"open_in_line_order", "open_order"}
    POSITIONS = ORDERED | {"_open", "_same"}      # calls whose result is positions in line order (owner_steps: the open lines of his, found through open_order)
    PARAMS = {"view", "steps", "cl", "checklist"}      # a parameter named like one is a checklist
    STEP_FUNCS = ORDERED | {"with_lines", "carry", "drawn_order"}      # a parameter handed to one of these is a checklist, whatever it is called
    STEP_FUNCS_OF_MODULE = {"resolve", "apply", "changes"}      # …and to these when they are called as the steps module's (steps.resolve), their names being common
    STEPS_NAMES: set[str] = set()      # the names the file being read gives the steps module (import ... steps as _steps); set by sites() for each file
    STEPS_FILE = [False]      # the file being read is the steps module itself
    STEP_CONSTS = {"OPEN", "DONE", "DROPPED"}
    # Consumers that do not depend on the order of what they are given (a test for any/all, a count, a set, a sort of their own), unless the walk carries a position.
    FREE_CALLS = {"any", "all", "sum", "len", "set", "frozenset", "min", "max", "sorted", "Counter"}
    # file:function -> (how many places in it read a checklist by stored position, why the order does not matter there). Everything else uses the helper.
    ORDER_FREE: dict[str, tuple[int, str]] = {
        "stackshot/web/ui/panel_timeline.py:rows": (1, "takes the finished steps and the decisions only, from the list drawn_order sorted by when they were marked; an open step is never a row"),
        # a bag, a set, a count or a lookup by text: what is found does not depend on which open step comes first
        "stackshot/service/measure_stamps.py:_member_steps": (1, "a set of the open member steps, compared with the set before the save"),
        "stackshot/service/vm_held.py:_member_record": (1, "the members' finished steps as stored, compared with the same list after the save: a difference refuses the save"),
        "stackshot/service/merge_progress.py:_merge_tied": (1, "the words of the open steps' tags joined as a bag to search for a pull request number"),
        "stackshot/service/item_sync.py:_itemsync_step_write": (1, "(position, key) pairs looked up by key, and counted"),
        "stackshot/service/wait_gates.py:_machine_note": (1, "the open steps' words searched as a bag for a machine name"),
        "stackshot/service/wait_gates.py:_front_step_move": (1, "checks that no other open step reads the same as the new words (any): the step itself is found through open_order"),
        "stackshot/model/step_ledger.py:_reads": (1, "checks with all() that view reads each step with the line it names: every step is tested, in no order"),
        "stackshot/service/step_settle.py:settle": (1, "finds one step by its first line"),
        "stackshot/service/terminal_prompt.py:_terminal_open": (1, "marks every open line that is a terminal question"),
        "stackshot/service/released.py:named_prs": (1, "the open steps' text scanned as a bag for references"),
        "stackshot/service/proofs.py:proof_events": (1, "builds a set of (kind, number, key) the open steps wait on"),
        "stackshot/audit/send_recheck.py:already_satisfied": (1, "a test that some step cites an item"),
        "stackshot/audit/busy_hold.py:work_prs": (1, "a set of numbers"),
        "stackshot/web/ui/releasing.py:step_prs": (1, "a set of numbers"),
        "stackshot/audit/page_agents.py:workers": (1, "a set of names"),
        "stackshot/service/gates.py:_open_step_keys": (1, "the keys of the open steps of the old and the new list are compared as stored: the slots of a list never reorder, so a different list means a step was done, dropped or added"),
        # a step taken by the number a caller gave: the number is the stored slot, which is what it names
        "stackshot/service/update.py:update_unlocked": (20, "each place indexes the stored list by a number the call gave (done, dropped, reword, a resolved reference) or by a key, or collects keys and marks as a set"),
        "stackshot/service/update_notes.py:_server_step_reworded": (2, "the step of a `reword` reference, resolved by its number"),
        "stackshot/service/proofs.py:step_proof_set": (2, "the steps of a step_proof reference, resolved by number or first line"),
        "stackshot/audit/audit_checks.py:check_step_handover": (1, "the number proof_gaps gave, which is the slot the message prints"),
        "stackshot/audit/audit_checks.py:covered_lines": (1, "the number a gap holds (its slot)"),
        "stackshot/service/migrations.py:_close_marks_pass": (2, "a closed item's list as stored: the positions it marks are all of them, and the slot is what is printed"),
        "stackshot/service/gates.py:gate_close_steps": (2, "the positions others_open gave, which are in the order of the lines in next, printed with their slots"),
        "tools/scrub_step.py:line_table": (1, "aligned with the stored list by position, on purpose"),
        # positions in a caller's order: the caller passes them in line order, and the callee marks, joins or stores each one
        "stackshot/model/owner_steps.py:_mark": (3, "marks the positions it is given, each in place: the order of marking changes nothing"),
        "stackshot/service/proofs.py:proof_hits": (3, "walks the positions the caller gives (proof_item: open_order) and fills a dict keyed by position"),
        "stackshot/service/step_settle.py:_quoted": (1, "quotes the positions it is given, which _leading took in line order"),
        # the first step the route filed, on purpose: the oldest stored line, written before the item kept records
        "stackshot/model/owner_steps.py:route_line": (1, "the first line stored, filed by the route before the item kept records of it: the oldest step on purpose"),
        "stackshot/service/item_sync.py:_itemsync_record": (1, "the first line stored, filed by the route before the item kept records of it: the oldest step on purpose"),
        # the enumerate index is the stored position open_before takes (it reads the line order itself)
        "stackshot/audit/front_step.py:month_count": (1, "i is the stored position open_before takes; it counts the steps before it in line order itself"),
        "stackshot/service/gates.py:gate_step_gap": (2, "proof_gaps reads the open steps in line order and gives the numbers (slots) of the steps it names; the step at a number is looked up by it"),
        # steps.py itself: the helpers that make the order, and the walks that map or look up every step in place
        "stackshot/model/steps.py:open_order": (3, "the helper itself: picks the open positions of the list given and sorts them by their lines"),
        "stackshot/model/steps.py:drawn_order": (2, "the order the page draws is made here: done and dropped by when they were marked, the open ones sorted by their lines"),
        "stackshot/model/steps.py:_line_up": (1, "makes the line positions: matches the open steps it is given (view_rows passes them as stored, the lines not yet known; apply passes them in line order) to the lines of next by their words, each line once"),
        "stackshot/model/steps.py:mark_open": (1, "marks every open step in place; the list keeps its order"),
        "stackshot/model/steps.py:stored": (1, "writes every step in its stored form in place; the list keeps its order"),
        "stackshot/model/steps.py:numbered": (1, "the done or dropped steps (only != open) in stored order as `get` lists them; the open ones take open_order on the line above"),
        "stackshot/model/steps.py:relisted": (2, "counts the open copies of a marked step's words and reads the marked steps by the numbers given: a lookup by words and slot"),
        "stackshot/model/steps.py:resolve_reword": (1, "the step at the number resolve gave, which is its slot"),
        "stackshot/model/steps.py:apply": (1, "the status lines of the open steps, kept by the step's words: a lookup, not a first or a next"),
        "stackshot/model/steps.py:changes": (3, "pairs each step before and after the write by its slot (a stored list never reorders) and lists the marks the way History does, in stored order"),
        "stackshot/model/steps.py:_by_place": (1, "`lines` is the positions of the steps that have a line, already sorted by their lines: the steps are read in line order there"),
        "stackshot/model/steps.py:_said": (4, "the steps with a line are read sorted by their lines; the walk back over the steps above is over the closed ones, which have no line and stand where they were stored"),
        "stackshot/model/steps.py:settle_members": (8, "settles each bare step in place by its own position, and finds what stood before by the step's words and status: nothing picks a first or a next"),
        "stackshot/model/steps.py:take": (1, "finds what stood before by the step's words: a lookup by words"),
        # a step taken by the number the plan or the call holds
        "stackshot/model/owner_steps.py:refuse_done": (5, "indexes the list by the numbers `done` gave, in the order the call gave them, and prints the number the call used"),
        "stackshot/service/wait_fixes.py:_wait_end_fix": (1, "the step at the number the plan holds (its slot), checked against the hash of its text"),
        "stackshot/waits/parked_step.py:beside_note": (1, "the one step with a member's note, at the position `unjudged` found by its words in the order of the lines"),
        "stackshot/waits/parked_step.py:judge": (4, "reads and rewrites that one step in place, at the position `unjudged` found"),
        # not a checklist
        "stackshot/audit/audit_run.py:prompt": (1, "the last 14 stored steps of any status as history for a prompt, not the open steps"),
        "stackshot/web/ui/render_panel.py:panel_blocks": (2, "`view` there is the machine list, not a checklist"),
        "stackshot/fleet/retired_recipient.py:_sender_session": (1, "`view` there is the session index, not a checklist"),
        "stackshot/projects/pages.py:agent_listed": (2, "`view` there is a project's registry record, not a checklist"),
        "stackshot/projects/project_archive.py:verdict_record": (6, "`view` there is a project's registry record, not a checklist"),
    }

    fails: list[str] = []
    ran: list[str] = []


    def check(name: str, ok: bool, got: object = None) -> None:
        ran.append(name)
        if not ok:
            fails.append(name)
            print(f"FAIL {name}" + (f": {str(got)[:30000]}" if got is not None else ""))


    def fname_of(f: ast.AST) -> str:
        return getattr(f, "attr", None) or getattr(f, "id", None) or ""


    def calls_named(node: ast.AST, names: set[str]) -> bool:
        return any(isinstance(n, ast.Call) and fname_of(n.func) in names for n in ast.walk(node))


    def names_in(node: ast.AST) -> set[str]:
        return {n.id for n in ast.walk(node) if isinstance(n, ast.Name)}


    def key_of(n: ast.AST) -> str:
        """The name of a Name, or the dotted name of an attribute of one (self.cl); "" for anything else."""
        if isinstance(n, ast.Name):
            return n.id
        if isinstance(n, ast.Attribute) and isinstance(n.value, (ast.Name, ast.Attribute)):
            base = key_of(n.value)
            return f"{base}.{n.attr}" if base else ""
        return ""


    def refs_in(node: ast.AST) -> set[str]:
        """The names and dotted attribute names a node reads (names_in, with self.cl as one name)."""
        return {k for n in ast.walk(node) if (k := key_of(n))}


    def is_steps_call(n: ast.AST) -> bool:
        """A call of a function that takes a checklist: the helpers of this test's list, or resolve / apply / changes of the steps module."""
        if not isinstance(n, ast.Call):
            return False
        name = fname_of(n.func)
        if name in STEP_FUNCS:
            return True
        return name in STEP_FUNCS_OF_MODULE and ((isinstance(n.func, ast.Attribute) and key_of(n.func.value) in STEPS_NAMES) or (STEPS_FILE[0] and isinstance(n.func, ast.Name)))


    def iter_roots(it: ast.AST) -> set[str]:
        """The names a loop or comprehension walks as the thing itself: `p`, `self.p`, `enumerate(p)`, `reversed(p)`, `zip(p, q)`, `p[1:]`; not `p.get(...)`, `p["steps"]` or `f(p)`."""
        if isinstance(it, ast.Call) and fname_of(it.func) in ("enumerate", "reversed", "list", "tuple", "sorted", "zip", "iter", "filter", "map"):
            return set().union(*[iter_roots(a) for a in it.args]) if it.args else set()
        if isinstance(it, ast.Subscript) and isinstance(it.slice, ast.Slice):
            return iter_roots(it.value)
        k = key_of(it)
        return {k} if k else set()


    def strong_status(node: ast.AST) -> bool:
        """A status test against the constants of steps (OPEN, DONE, DROPPED, "done", "dropped"): what a step is tested with, an item's own status is not."""
        return any((isinstance(n, ast.Name) and n.id in STEP_CONSTS) or (isinstance(n, ast.Attribute) and n.attr in STEP_CONSTS) or (isinstance(n, ast.Constant) and n.value in ("done", "dropped")) for n in ast.walk(node))


    def values_in(node: ast.AST) -> set[str]:
        """The names a node reads as values (not the names of the functions it calls)."""
        funcs = {id(n.func) for n in ast.walk(node) if isinstance(n, ast.Call)}
        return {n.id for n in ast.walk(node) if isinstance(n, ast.Name) and id(n) not in funcs}


    def is_status(n: ast.AST) -> bool:
        """x["status"] or x.get("status")."""
        if isinstance(n, ast.Subscript):
            return isinstance(n.slice, ast.Constant) and n.slice.value == "status"
        return isinstance(n, ast.Call) and fname_of(n.func) == "get" and bool(n.args) and isinstance(n.args[0], ast.Constant) and n.args[0].value == "status"


    def is_closed_const(n: ast.AST) -> bool:
        return (isinstance(n, ast.Name) and n.id in ("DONE", "DROPPED")) or (isinstance(n, ast.Attribute) and n.attr in ("DONE", "DROPPED")) or (isinstance(n, ast.Constant) and n.value in ("done", "dropped"))


    def tests_status(node: ast.AST) -> bool:
        """Does the code test the status of a step as a way to pick the open ones: a mention of OPEN or "open", `!=` / `not in` a closed status, `in` anything, a comparison with a name or a set. `== DONE` alone picks done steps."""
        for n in ast.walk(node):
            if isinstance(n, ast.Name) and n.id == "OPEN":
                return True
            if isinstance(n, ast.Attribute) and n.attr == "OPEN":
                return True
            if isinstance(n, ast.Constant) and n.value == "open":
                return True
            if isinstance(n, ast.Compare) and (is_status(n.left) or any(is_status(c) for c in n.comparators)):
                for op, right in zip(n.ops, n.comparators):
                    if isinstance(op, ast.Eq) and (is_closed_const(right) or is_closed_const(n.left)):
                        continue
                    return True
        return False


    def source_node(n: ast.AST) -> bool:
        """A node that gives a checklist: a call of view / view_rows / member_rows."""
        return isinstance(n, ast.Call) and fname_of(n.func) in WALKERS


    def has_source(node: ast.AST) -> bool:
        return any(source_node(n) for n in ast.walk(node)) and not calls_named(node, ORDERED)


    def own_nodes(fn: ast.AST):
        """The nodes of a function, not those of the functions defined inside it (they are read on their own)."""
        todo = list(ast.iter_child_nodes(fn))
        while todo:
            n = todo.pop()
            yield n
            if not isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)):
                todo.extend(ast.iter_child_nodes(n))


    def targets_of(t: ast.AST) -> set[str]:
        return names_in(t) if isinstance(t, (ast.Tuple, ast.List)) else ({t.id} if isinstance(t, ast.Name) else set())


    def status_base(n: ast.AST) -> ast.AST | None:
        """For x["status"] / x.get("status"): x."""
        if not is_status(n):
            return None
        return n.value if isinstance(n, ast.Subscript) else n.func.value      # type: ignore[attr-defined]


    def evidenced_params(fn: ast.AST, nodes: list[ast.AST]) -> set[str]:
        """The parameters of a function, whatever they are called, that it treats as a checklist: it reads the status of their elements (a loop variable of a walk over one, or one[i]["status"]) in a function that tests against OPEN / DONE / DROPPED,
    or hands one to a steps function (open_order, apply, carry ...)."""
        a = fn.args      # type: ignore[attr-defined]
        params = [x.arg for x in [*a.posonlyargs, *a.args, *a.kwonlyargs] if x.arg not in PARAMS and x.arg not in ("self", "cls")]
        out: set[str] = set()
        stepped = any(strong_status(n) for n in nodes if isinstance(n, (ast.Compare, ast.Name, ast.Attribute)))
        bases = [b for n in nodes if (b := status_base(n)) is not None]
        for p in params:
            if any(is_steps_call(n) and any(p in iter_roots(x) for x in [*n.args, *[k.value for k in n.keywords]]) for n in nodes):
                out.add(p)
                continue
            walked: set[str] = set()
            for n in nodes:
                if isinstance(n, ast.For) and p in iter_roots(n.iter):
                    walked |= targets_of(n.target)
                elif isinstance(n, (ast.ListComp, ast.GeneratorExp, ast.SetComp, ast.DictComp)):
                    for g in n.generators:
                        if p in iter_roots(g.iter):
                            walked |= targets_of(g.target)
                elif isinstance(n, ast.Call) and fname_of(n.func) == "filter" and len(n.args) == 2 and isinstance(n.args[0], ast.Lambda) and p in iter_roots(n.args[1]):
                    walked |= {x.arg for x in n.args[0].args.args}
            if stepped and any((isinstance(b, ast.Name) and b.id in walked) or (isinstance(b, ast.Subscript) and key_of(b.value) == p) for b in bases):
                out.add(p)
        return out


    def analyse(fn: ast.AST, inherited_lists: set[str], inherited_ordered: set[str]) -> tuple[list[int], set[str], set[str]]:
        """(the lines of the places of this function that read a checklist by stored position, its checklist names, its ordered-position names). The names a function inherits from the one it sits in count here."""
        nodes = list(own_nodes(fn))
        lists = set(inherited_lists)
        if isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)):
            a = fn.args
            lists |= {x.arg for x in [*a.posonlyargs, *a.args, *a.kwonlyargs] if x.arg in PARAMS}
            inferred = evidenced_params(fn, nodes)
            lists |= inferred
        else:
            inferred = set()
        ordered = set(inherited_ordered)
        for _ in range(4):      # a name bound from a checklist, or from open_order / a name that holds positions in line order, through any chain of assignments and loops
            for n in nodes:
                if isinstance(n, ast.Assign):
                    if has_source(n.value) and not isinstance(n.value, ast.Subscript) and not (isinstance(n.value, ast.Call) and fname_of(n.value.func) == "next"):      # one step taken from a checklist is no checklist
                        for t in n.targets:
                            lists |= targets_of(t)
                    if calls_named(n.value, POSITIONS) or names_in(n.value) & ordered:
                        for t in n.targets:
                            ordered |= targets_of(t)
                elif isinstance(n, ast.For):
                    if calls_named(n.iter, POSITIONS) or names_in(n.iter) & ordered:
                        ordered |= targets_of(n.target)
                elif isinstance(n, (ast.ListComp, ast.GeneratorExp, ast.SetComp, ast.DictComp)):
                    for g in n.generators:
                        if calls_named(g.iter, POSITIONS) or names_in(g.iter) & ordered:
                            ordered |= targets_of(g.target)
        ordered -= lists
        parents: dict[int, ast.AST] = {}
        for p in [fn, *nodes]:
            for c in ast.iter_child_nodes(p):
                parents[id(c)] = p
        found: list[int] = []
        for n in nodes:
            if isinstance(n, (ast.ListComp, ast.GeneratorExp, ast.SetComp, ast.DictComp)):
                gens: list = [(g.iter, g.target) for g in n.generators]
                body = [n.elt if not isinstance(n, ast.DictComp) else n.value, *[i for g in n.generators for i in g.ifs]]
                whole = n
            elif isinstance(n, ast.For):
                gens = [(n.iter, n.target)]
                body = [*n.body]
                whole = n
            elif isinstance(n, ast.Call) and fname_of(n.func) == "filter" and len(n.args) == 2 and isinstance(n.args[0], ast.Lambda):      # filter(lambda s: ..., steps)
                lam = n.args[0]
                gens = [(n.args[1], ast.Name(id=lam.args.args[0].arg if lam.args.args else "_"))]
                body = [lam.body]
                whole = n
            elif isinstance(n, ast.Subscript) and isinstance(n.ctx, ast.Load) and (key_of(n.value) in lists or (isinstance(n.value, ast.Call) and fname_of(n.value.func) in ("view", "with_lines") and not calls_named(n.value, ORDERED))):
                if isinstance(n.slice, ast.Slice) or not (calls_named(n.slice, POSITIONS) or (values_in(n.slice) and values_in(n.slice) <= ordered)):
                    found.append(n.lineno)      # a slice or an index of the stored list by a position that did not come from open_order
                continue
            else:
                continue
            for it, target in gens:
                if calls_named(it, ORDERED):
                    continue
                walks = has_source(it) or bool(refs_in(it) & (lists - inferred)) or bool(iter_roots(it) & inferred)
                if not walks:
                    continue
                idx = ""
                if isinstance(it, ast.Call) and fname_of(it.func) == "enumerate" and isinstance(target, ast.Tuple) and target.elts and isinstance(target.elts[0], ast.Name):
                    idx = target.elts[0].id
                used = bool(idx) and any(idx in names_in(b) for b in body)      # the index of enumerate is read
                compared = bool(idx) and any(isinstance(c, (ast.Compare, ast.Subscript)) and idx in names_in(c) for b in body for c in ast.walk(b))
                open_test = any(tests_status(b) for b in body) or (isinstance(n, ast.For) and tests_status(n))
                if open_test and not has_source(it) and not (refs_in(it) & (lists - inferred)):      # a walk over a parameter found by what the function does with it: a test against the step constants decides, not an item's own "open"
                    open_test = any(strong_status(b) for b in body) or (isinstance(n, ast.For) and strong_status(n))
                par = parents.get(id(whole))
                free = (isinstance(whole, ast.SetComp) or (isinstance(whole, (ast.GeneratorExp, ast.ListComp)) and isinstance(par, ast.Call) and fname_of(par.func) in FREE_CALLS)) and not used      # a set, or what is handed to a consumer of any order
                if (open_test and not free) or compared or (open_test and used):
                    found.append(n.lineno)
                    break
        return found, lists, ordered


    def sites(path: str) -> dict[str, list[int]]:
        """{function name: how many places in it read a checklist by stored position} for one file (a nested function counts for itself)."""
        try:
            tree = ast.parse(open(path, encoding="utf-8").read())
        except SyntaxError:
            return {}
        out: dict[str, list[int]] = {}
        STEPS_NAMES.clear()
        STEPS_FILE[0] = os.path.basename(path) == "steps.py" and os.path.basename(os.path.dirname(path)) == "model"
        for n in ast.walk(tree):
            if isinstance(n, (ast.Import, ast.ImportFrom)):
                for a in n.names:
                    if a.name.split(".")[-1] == "steps":
                        STEPS_NAMES.add(a.asname or a.name.split(".")[-1])
        attrs: set[str] = set()      # self.cl: an attribute bound from a checklist, or named like one, anywhere in the file
        for n in ast.walk(tree):
            if isinstance(n, (ast.Assign, ast.AnnAssign)) and n.value is not None:
                for t in n.targets if isinstance(n, ast.Assign) else [n.target]:
                    if isinstance(t, ast.Attribute) and key_of(t) and (t.attr in PARAMS or (has_source(n.value) and not isinstance(n.value, ast.Subscript))):
                        attrs.add(key_of(t))

        def visit(node: ast.AST, lists: set[str], ordered: set[str]) -> None:
            for child in ast.iter_child_nodes(node):
                if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    n, ls, od = analyse(child, lists, ordered)
                    if n:
                        out[child.name] = out.get(child.name, []) + n
                    visit(child, ls, od)
                elif isinstance(child, ast.Lambda):
                    visit(child, lists, ordered)
                else:
                    visit(child, lists, ordered)
        visit(tree, attrs, set())
        return out


    def scan_tree() -> tuple[list[str], dict[str, list[int]]]:
        """(the findings not covered by ORDER_FREE, {key: count} of what was found)."""
        unlisted: list[str] = []
        seen: dict[str, list[int]] = {}
        for top in SRC:
            for dp, _dn, fns in os.walk(os.path.join(ROOT, top)):
                for f in fns:
                    if not f.endswith(".py"):
                        continue
                    path = os.path.join(dp, f)
                    rel = os.path.relpath(path, ROOT)
                    for fname, n in sites(path).items():
                        k = f"{rel}:{fname}"
                        seen[k] = n
                        if k not in ORDER_FREE or ORDER_FREE[k][0] != len(n):
                            unlisted.append(f"{rel} in {fname}: {len(n)} place(s), lines {n}" + (f", listed for {ORDER_FREE[k][0]}" if k in ORDER_FREE else ""))
        return unlisted, seen


    unlisted, seen = scan_tree()
    check("every place that reads the open steps of a checklist by stored position is in the order of their lines (steps.open_in_line_order, open_order) or listed as order-free with its count and its reason",
          not unlisted, "\n  " + "\n  ".join(unlisted))
    check("every order-free entry still names what it covers (a stale entry is removed)", set(ORDER_FREE) <= set(seen), sorted(set(ORDER_FREE) - set(seen)))

    # the scan itself: shapes it must find (each fails the scan) and shapes it must pass. A mutant is the source of a function as a careless change would leave it.
    MUTANTS = {
        "a comprehension over view that tests for open": "def f(meta):\n    return [s for s in _steps.view(meta) if s['status'] == _steps.OPEN][0]\n",
        "a loop over a name bound to view": "def f(meta):\n    cl = _steps.view(meta)\n    for s in cl:\n        if s['status'] == _steps.OPEN:\n            return s\n",
        "verifier mutant 1: a walk over a function parameter": "def f(steps):\n    return [s for s in steps if s['status'] == _steps.OPEN][0]\n",
        "verifier mutant 2: status != DONE and != DROPPED over enumerate(view)": ("def f(meta):\n    view = _steps.view(meta)\n"
            "    return [(i, s) for i, s in enumerate(view) if s['status'] != _steps.DONE and s['status'] != _steps.DROPPED][0]\n"),
        "verifier mutant 3: status in a constant over view": "OPENISH = {'open'}\ndef f(meta):\n    view = _steps.view(meta)\n    return [s for s in view if s['status'] in OPENISH][0]\n",
        "positional 1: the open_before of the first fix, a slice by stored position": ("def open_before(steps, i):\n"
            "    return any(s['status'] == _steps.OPEN and not _steps.is_bare(s['text']) for s in steps[:i])\n"),
        "positional 2: the other_after of the first fix, enumerate compared with a stored number": ("def f(view, pos, mover):\n"
            "    return any(i + 1 > pos and s['status'] == _steps.OPEN for i, s in enumerate(view))\n"),
        "an index by stored position": "def f(steps, i):\n    return steps[i]['text']\n",
        "the first element of a stored list": "def f(meta):\n    cl = _steps.view(meta)\n    return cl[0]\n",
        "next(...) over open steps": "def f(meta):\n    return next(s for s in _steps.view(meta) if s['status'] == _steps.OPEN)\n",
        "any(...) over open steps that carries the index of enumerate": "def f(view, k):\n    return any(i < k and s['status'] == _steps.OPEN for i, s in enumerate(view))\n",
        "enumerate compared with an index, no status test": "def f(view, k):\n    for i, s in enumerate(view):\n        if i == k:\n            return s\n",
        "blind spot: a parameter not named like a checklist (steps_old), slice by stored position": ("def f(steps_old, i):\n"
            "    return any(s['status'] == _steps.OPEN for s in steps_old[:i])\n"),
        "blind spot: a parameter not named like a checklist (steps_new), enumerate compared with a position": ("def f(steps_new, k):\n"
            "    return any(i < k and s['status'] == _steps.OPEN for i, s in enumerate(steps_new))\n"),
        "blind spot: a parameter not named like a checklist (rows), first open step": "def f(rows):\n    return [s for s in rows if s['status'] == _steps.OPEN][0]\n",
        "blind spot: a parameter not named like a checklist (old), walked back by index like carry": ("def f(old, i):\n"
            "    for j in range(i - 1, -1, -1):\n        if old[j]['status'] == _steps.OPEN:\n            return j\n"),
        "blind spot: a parameter not named like a checklist, handed to a steps function, then indexed": "def f(rows):\n    ix = _steps.open_order(rows)\n    return rows[0], ix\n",
        "blind spot: filter(lambda ...) over view": "def f(meta):\n    return next(iter(filter(lambda s: s['status'] == _steps.OPEN, _steps.view(meta))))\n",
        "blind spot: filter(lambda ...) over a parameter named steps": "def f(steps):\n    return list(filter(lambda s: s['status'] != _steps.DONE and s['status'] != _steps.DROPPED, steps))[0]\n",
        "blind spot: filter(lambda ...) over a parameter not named like a checklist (rows)": "def f(rows):\n    return list(filter(lambda s: s['status'] == _steps.OPEN, rows))[0]\n",
        "blind spot: a checklist kept on an attribute (self.cl)": ("class C:\n    def __init__(self, meta):\n        self.cl = _steps.view(meta)\n"
            "    def first(self):\n        return [s for s in self.cl if s['status'] == _steps.OPEN][0]\n"),
        "blind spot: an attribute (self.cl) indexed": "class C:\n    def __init__(self, meta):\n        self.cl = _steps.view(meta)\n    def first(self):\n        return self.cl[0]\n",
        "blind spot: direct index of the call, _steps.view(meta)[0]": "def f(meta):\n    return _steps.view(meta)[0]\n",
        "blind spot: direct slice of the call, _steps.view(meta)[:2]": "def f(meta):\n    return _steps.view(meta)[:2]\n",
        "a second walk in a function": "def f(meta):\n    a = [s for s in _steps.view(meta) if s['status'] == _steps.OPEN]\n    b = [s for s in _steps.view(meta) if s['status'] == _steps.OPEN]\n    return a, b\n",
        }
    GOOD = {
        "a walk through open_in_line_order": "def f(meta):\n    return [s for s in _steps.open_in_line_order(_steps.view(meta))][0]\n",
        "any(...) over view": "def f(meta):\n    return any(s['status'] == _steps.OPEN for s in _steps.view(meta))\n",
        "len(...) of the open steps": "def f(view):\n    return len([s for s in view if s['status'] == _steps.OPEN])\n",
        "sum(...) over the open steps": "def f(view):\n    return sum(1 for s in view if s['status'] == _steps.OPEN)\n",
        "the done steps (== DONE alone)": "def f(view):\n    return [s for s in view if s['status'] == _steps.DONE]\n",
        "an index that came from open_order": "def f(view):\n    for i in _steps.open_order(view):\n        return view[i]\n",
        "an index kept through names from open_order": "def f(view):\n    order = _steps.open_order(view)\n    before = [n for n in order if n > 2]\n    return [view[n] for n in before]\n",
        "a parameter handed to open_order and indexed by what it gave": "def f(rows):\n    return [rows[i] for i in _steps.open_order(rows)]\n",
        "a parameter named like no checklist that holds items (an item's own open)": "def f(rows):\n    return [r for r in rows if r['status'] == 'open'][0]\n",
        "an attribute checklist through open_in_line_order": ("class C:\n    def __init__(self, meta):\n        self.cl = _steps.view(meta)\n"
            "    def first(self):\n        return _steps.open_in_line_order(self.cl)[0]\n"),
        "filter(lambda ...) over open_in_line_order": "def f(meta):\n    return list(filter(lambda s: s['status'] == _steps.OPEN, _steps.open_in_line_order(_steps.view(meta))))\n",
        "a list that is no checklist": "def f(items):\n    return [i for i in items if i['status'] == 'open'][0]\n",
    }
    with tempfile.TemporaryDirectory(prefix="steporder-") as d:
        def count_of(src: str) -> int:
            p = os.path.join(d, "probe.py")
            with open(p, "w", encoding="utf-8") as fh:
                fh.write(src)
            return sum(len(v) for v in sites(p).values())
        for name, src in MUTANTS.items():
            n = count_of(src)
            check(f"the scan finds {name}", n >= 1 if "second walk" not in name else n == 2, n)
        for name, src in GOOD.items():
            check(f"the scan passes {name}", count_of(src) == 0, count_of(src))
        # a second walk in a listed function does not hide behind the entry: the count is part of it
        two = "def f(meta):\n    a = [s for s in _steps.view(meta) if s['status'] == _steps.OPEN]\n    b = [s for s in _steps.view(meta) if s['status'] == _steps.OPEN]\n    return a, b\n"
        one = two.replace("    b = [s for s in _steps.view(meta) if s['status'] == _steps.OPEN]\n", "").replace("a, b", "a")
        check("an entry for one place does not cover a function that now holds two", count_of(one) == 1 and count_of(two) == 2 and count_of(one) != count_of(two))

    print(("ok" if not fails else "FAILED") + f": step order readers scenario, {len(ran)} checks" + (f", {len(fails)} failed" if fails else ""))
    sys.stdout.flush()
    os._exit(1 if fails else 0)


_parts.main(__file__, "step_shapes", [("plan_steps", part_plan_steps, []), ("step_split", part_step_split, []), ("owner_steps", part_owner_steps, []), ("step_order_readers", part_step_order_readers, [])])
