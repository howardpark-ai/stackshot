"""Scenario tests for the writes the server fixes and says so, instead of refusing, in four parts that each run in a process of their own (the parts were the suites five_fixes, fix_and_tell_more, list_repair and linkless_step_note): fixture data, the tools called in-process, no network. The parts share the instance's config setup, the two fixture names with their fleet files, the page helper and the check function; each part keeps its own fixture items.

Part `five_fixes` (formerly the suite five_fixes):

Scenario test for the misshaped writes the server fixes with a default instead of refusing, and tells the writer how — fixture data, the tools called in-process, no live store, no network.

Each of these was a refusal because it has two reasonable fixes; the writer's choice is now the default below, the reply carries one plain line saying what was changed, the call log counts it under
fixes (the weekly report's "corrected by the server instead of refused"), and the History gets no line of its own (nothing the writer wrote is lost):

  1  step-kept     an update whose next no longer lists an open step of the writer's, with no done/dropped/reword for it: the step stays open, its line carried over unchanged into next
  2  (retired)     a subject over [subject] max_length was cut at a word with ` …`; a title is never cut now, so the write gate refuses a long or cut subject (section 2 below checks the refusal)
  3  work-cut      a status line (work) over 40 characters: cut the same way
  4  ask-by-day    an ask-by day given with a time of day (ask_by, until or wake on a relay or event wait): the day is kept, the time dropped
  5  description-url  a session's bare http(s) address in a description: written as a link to itself, [address](address)

and what stays as it was: a write that was fine is stored byte for byte (and no fix is counted), the refusals that remain (a line rewritten with words added, a subject or status line with no whole word
that fits, a bare address in next, a script's bare address left as written), each fix is one counted kind in the call log and the weekly report, a fix does not invite a
resend, and nothing is added to the item's History.

Part `fix_and_tell_more` (formerly the suite fix_and_tell_more):

Scenario test for three more writes the server fixes and says so instead of refusing (service/step_settle.py, gates._said_plain, said.plain_quote / find_by_quote, call_log.unfix) — fixture data, the
tools called in-process, no live store, no network. The transcripts are fixture files in a temporary directory, never the host's.

Covers:
  1  his step first in next while the write clears needs and hands the item to an agent: the write goes through; the step is marked done when the write carries said, else dropped; the reply says which, the
     call log counts `his-step-settled`, and the weekly report counts it; a write that does not clear needs, or hands the item to nobody, or whose step is not first, or that marks the step itself, or whose his-line
     is one this very write adds, is as it was (refused or untouched, no fix)
  2  said sent as plain text: recorded as his Acked-by with that quote, his latest typed message that holds the words found in the sender's transcript and checked; text that no message of his holds is refused; an
     unreadable transcript stores it unchecked; broken JSON and the structured form are as before; counted as `said-text`
  3  step="none": the refusal text names it as a way out and it now is one: it drops the step that stood first under the agent's state (counted as `step-none-applied`, the no-op line of the older reply is not
     told), and step="none" on an item that has no such line is as before
  4  the id forms the update tool accepts (g<n>, board#<n>, #<n>, the bare number) on issue-numbered items: kinds 1 and 3 settle the same item the update read
  5  done or dropped follows what the write stores as said: only a checked Acked-by marks his step done; an empty, null, unchecked or other-tagged said drops it, and the line says what was stored
  6  step="none" on an item that stores a step or the your-step state, with needs cleared and a mover: the retry keeps step="none" and goes through
  7  the branches of step_settle that no write above tells apart (called directly or by a write built for the branch)
  8  done only for his only open step; with several open steps of his, every one that leads next is dropped and his words stay stored
  9  each hand-off shape alone, and a stored step without the your-step state and the reverse
  10 a next line opened with a name no session has hands the item to no one; the quote search parses a line that spells a word in \\u escapes; the doc says the quote is not compared with the step
  3b step="none" beside a dropped or done of the write's own: the retry does not repeat or trip over those positions

Part `list_repair` (formerly the suite list_repair):

Scenario test for the two repairs the server makes to a messy list written on an item, with no refusal — fixture data, the tools called in-process, no live store, no network.

Covers: list_repair.repair (the pure part): a numbered run written on one bullet line (`- Do: 1) a 2) b 3) c`, with or without a lead-in) comes out as lines of their own, each bullet keeping its number and its words; a doubled
bullet mark (`- - x`, `- - - x`) is made one; a clean text, a number in a sentence, a `1.` run, a run inside a code span or a link, a fenced block, a quote and a lone `- - -` rule come back as the same string; nothing is
re-nested, reordered or reworded; a split that would pass the line cap is not made. step_split: a step written `- 1) … 2) …` is read as a list like one with no dash. Through create, update and a close: the repaired text is stored,
the reply says so (kind list-shape), a clean text writes no line, and the same text sent again changes nothing.

Part `linkless_step_note` (formerly the suite linkless_step_note):

Scenario test for the note on a step for the owner that asks him to open or check something but holds no link (stackshot/web/tools/notes.py `_linkless_open_note`) — fixture data, the tools called
in-process, no live store, no network.

A step is read alone: "open the mockup" with "the link above" or "an earlier message" in place of the link leaves the owner no page to open. When update (step=) or create/update (a next line that opens
with `<owner>:`) writes such a step, the reply carries one note saying so and to put the link in the step itself; the write goes through (never a refusal). The cases:

  1  a link in the step ([words](url) or a bare https URL): no note
  2  an open/check verb and "the link above" or "the mockup I sent" with no link: the note (a step=, a next line of the owner, a create)
  3  the same in another language, through [keywords.server] open_cues and back_refs (the test instance lists Japanese words; the repository holds no Hangul)
  4  a step that asks nothing of the kind (no verb, or no point-back phrase), and a session's own next line that says "the link above": no note

    tests/run-suite fix_and_tell       -> exit 0 / 1"""
import asyncio, contextlib, datetime as dt, io, json, logging, os, pathlib, re, shutil, subprocess, sys, tempfile, time, types

SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _scratch, _instance
_made = []      # the scratch folder of the part this process runs, removed in the finally of _run_part (and by _scratch at exit, whatever ends the process)
STD_DIRS = ("store/a", "fleet/a", "state/s1", "brain/projects", "brain/infra")


def _setup(prefix, *, person=False, keywords=False, extra=None, pop=(), dirs=STD_DIRS):
    """The part's scratch folder with its instance (every path inside it, the fixtures' timezone and prefixes, plus `extra(tmp)`: (pattern, replacement) pairs of config lines that each match once),
    RULES.md, and the environment the server reads (`pop`: variables to drop besides STACKSHOT_URL). person: the owner's name set; keywords: the instance with its keyword lists. Returns (tmp, T)."""
    tmp = _scratch.mkdtemp(prefix=prefix); T = pathlib.Path(tmp); _made.append(tmp)
    toml = _instance.apply(_instance.base_toml(), keywords=keywords)
    if person: toml = _instance.set_person(toml)
    toml = toml.replace('session_links = "~/.local/state/salamander/fleet"', 'session_links = ""', 1); assert 'session_links = ""' in toml   # never the host's sala store (session links off)
    for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"),
                     ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"), ("project_touch", f"{tmp}/touch"), ("rules", f"{tmp}/RULES.md"), ("timezone", "Asia/Dubai")):
        toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
    toml, n = re.subn(r'(?m)^prefixes = .*$', 'prefixes = ["[work] ", "[home] "]', toml); assert n == 1
    for pat, rep in (extra(tmp) if extra else ()):
        toml, n = re.subn(pat, rep, toml); assert n == 1, pat
    (T / "stackshot.toml").write_text(toml, encoding="utf-8")
    (T / "RULES.md").write_text("# rules\n\n" + "- a rule the connector serves, long enough to count as a rulebook.\n" * 20, encoding="utf-8")
    os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off", STACKSHOT_FLEET_DIR=f"{tmp}/fleet"); os.environ.pop("STACKSHOT_URL", None)
    for k in pop: os.environ.pop(k, None)
    for d in dirs: (T / d).mkdir(parents=True)
    return tmp, T


def _world(T, next_id):
    """The two fixture names and their session ids, the fleet files, the id counter and the anchors file, and page(rel, front), which writes a page of the brain folder. Returns (NAMES, U, page)."""
    NAMES = ("falcon-main", "home-other")
    U = {n: f"00000000-0000-4000-8000-00000000000{i}" for i, n in enumerate(NAMES, 1)}
    (T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "testbox", "claude": "1.0.0"}))
    (T / "fleet/a/sessions.json").write_text(json.dumps({u: {"name": n, "machine": "a"} for n, u in U.items()}))
    (T / "store/next-id").write_text(next_id); (T / "store/anchors.json").write_text("{}")
    def page(rel, front):
        q = T / "brain" / rel; q.parent.mkdir(parents=True, exist_ok=True); q.write_text("---\n" + front + "\n---\n\n# x\n", encoding="utf-8")
    return NAMES, U, page


def _checker(cut):
    """check(name, cond, got) counts the check and prints a failing one with up to `cut` characters of what it got."""
    fails = []; ran = []
    def check(name, cond, got=None):
        ran.append(name)
        if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:cut]}" if got is not None else ""))
    return check, fails, ran


# ================================================================ part five_fixes
def part_five_fixes():
    tmp, T = _setup("fivefixestest-")
    NAMES, U, page = _world(T, "100")
    check, fails, ran = _checker(900)
    page("projects/example.md", "type: project\ntitle: Stackshot\ndisplay-name: falcon\nagents:\n  falcon-main: builds it\nstatus: active")
    sys.path.insert(0, STACK); logging.disable(logging.INFO)
    from stackshot.projects import pages as p
    p.cmd_registry(quiet=True)
    from stackshot.web import server; from stackshot.web.tools import anchors as _wt_anchors; from stackshot.web.tools import route as _wt_route
    from stackshot.service import update as _update_svc
    from stackshot.service import store as _service_store
    from stackshot.service import gates as G
    from stackshot.core import config as _cfg
    from stackshot.core import call_log as CL
    from stackshot.tools import refusal_report as RR
    from stackshot.web import middleware as _wmw
    from stackshot.web import publish as _web_publish
    from stackshot.web import page_debts as _web_page_debts
    from stackshot.model import ids as _model_ids
    from stackshot.model import bullet_text as BT
    from stackshot.model import field_gates as _fg
    from stackshot.model import steps as S
    from stackshot.model import work as WK
    from stackshot.waits import waiting as W
    from stackshot.web.tools import create as _wt_create
    from stackshot.web.tools import update as _wt_update
    from fastmcp.exceptions import ToolError
    _cfg.CFG.setdefault("model", {})["guards"] = False      # fixture owners the fleet does not know; the write guards have their own suite
    _web_publish._publish = _wt_anchors._publish = _wt_route._publish = lambda: None
    _web_page_debts._owing_note = lambda debtor: ""

    MAIN = "falcon-main"; OTHER = "home-other"; STK = "projects/example"
    DESC = "- Goal: A thing\n- It lives here\n- Done when done"
    SUBJ_MAX = int(_cfg.CFG["subject"]["max_length"]); assert SUBJ_MAX == 80, SUBJ_MAX
    NOW = time.time()
    def item(i, next_="falcon-main: build it\nfalcon-main: test it", subject="[home] a thing", desc=DESC, **meta):
        (T / f"store/a/{i}.json").write_text(json.dumps({"id": str(i), "subject": subject, "description": desc, "status": "open", "updated": NOW - 3600, "state_updated": NOW - 3600, "confirmed": NOW - 3600,
                                                         "metadata": {"owner": U[MAIN], "project": STK, "needs": [MAIN], "next": next_, **meta}}))
    def digits(i): return re.sub(r"\D", "", str(i))
    def rd(i):
        """a seeded item by its number, or a created one by the gid its reply names"""
        if i == "" or i is None:
            return {"subject": "", "description": "", "metadata": {}}          # a refused create has no gid: the check that reads it then fails with its message, no crash
        return _service_store._load(i) if isinstance(i, str) and not i.isdigit() else json.loads((T / f"store/a/{i}.json").read_text())
    def mt(i): return rd(i)["metadata"]
    def fx(fn):
        """(the result or the ToolError, [(kind, note)] the call made)"""
        tok = CL.begin()
        try: res = fn()
        except ToolError as e: res = e
        finally: made = CL.end(tok)
        return res, made
    kinds = lambda made: [k for k, _ in made]
    def upd(i, **kw): return fx(lambda: _wt_update.stackshot_update(f"a{i}", sender=kw.pop("sender", MAIN), **kw))          # a session's write
    def script(i, **kw): return fx(lambda: _update_svc._update(f"a{i}", sender=MAIN, **kw))                                  # a script's write (not the tool's own call)
    def create(subject="[home] a thing", desc=DESC, **kw):
        kw.setdefault("next", f"{MAIN}: carry on")
        return fx(lambda: _wt_create.stackshot_create(subject=subject, description=desc, project=STK, owner=MAIN, **kw))
    def gid_of(res): return _model_ids._norm_id(res.split()[1]) if isinstance(res, str) else ""
    def subj(g): return rd(g)["subject"] if g else ""          # a refused create has no gid: the check then fails with its message, no crash
    def num(g): return re.sub(r"\D", "", g)
    def noise(i):
        """the History lines (metadata.stall.log) of the item that speak of one of the five fixes: none may"""
        log = [x.get("text") or "" for x in ((rd(i).get("metadata") or {}).get("stall") or {}).get("log") or []]
        return [t for t in log if re.search(r"step-kept|work-cut|ask-by-day|description-url|kept open|cut at|time of day|link to itself|dropped the time|carried", t)]
    def steps_of(i): return [(x["status"], S.first_line(x["text"])) for x in S.view(mt(i))]

    # ================================================================ 1. a step left out of next stays open
    item(1)
    res, made = upd(1, next="falcon-main: test it")
    check("1 a next that leaves out an open step of the writer's, with no mark, goes through", not isinstance(res, ToolError), res)
    check("1 …the step stays open, as written, back at its place: next lists both lines as before", mt(1)["next"] == "falcon-main: build it\nfalcon-main: test it", mt(1))
    check("1 …the checklist keeps both steps open, in order", steps_of(1) == [("open", "falcon-main: build it"), ("open", "falcon-main: test it")], steps_of(1))
    check("1 …one step-kept fix names the step and its position and how to end it", kinds(made) == ["step-kept"] and "1. falcon-main: build it" in made[0][1] and "done=[n]" in made[0][1] and "dropped=[n]" in made[0][1], made)
    check("1 …and the History has no line of its own for it", noise(1) == [], noise(1))
    item(2, "falcon-main: one\nfalcon-main: two\nfalcon-main: three")
    res, made = upd(2, next="falcon-main: two")
    check("1 two steps left out: both stay, each back in its place, both named, one fix", mt(2)["next"] == "falcon-main: one\nfalcon-main: two\nfalcon-main: three" and kinds(made) == ["step-kept"]
          and "1. falcon-main: one" in made[0][1] and "3. falcon-main: three" in made[0][1], (mt(2), made))
    item(3, "falcon-main: one\nfalcon-main: two\nfalcon-main: three")
    res, made = upd(3, next="falcon-main: three\nfalcon-main: a new step")
    check("1 a step left out beside a new line: the kept steps and the new line are all in next, nothing the writer wrote is lost", {"falcon-main: one", "falcon-main: two", "falcon-main: three", "falcon-main: a new step"} == set(mt(3)["next"].split("\n"))
          and len(mt(3)["next"].split("\n")) == 4 and kinds(made) == ["step-kept"], (mt(3), made))
    item(4)
    res, made = upd(4, next="none")
    check("1 next=none with no mark: both steps stay open", mt(4)["next"] == "falcon-main: build it\nfalcon-main: test it" and kinds(made) == ["step-kept"], (mt(4), made))
    item(5)
    res, made = upd(5, next="falcon-main: test it", done=[1])
    check("1 a step marked done in the same call is no case: it leaves, no fix", mt(5)["next"] == "falcon-main: test it" and kinds(made) == [] and steps_of(5)[0][0] == "done", (mt(5), made))
    item(6)
    res, made = upd(6, next="falcon-main: test it", dropped=[1])
    check("1 a step marked dropped in the same call is no case either", mt(6)["next"] == "falcon-main: test it" and kinds(made) == [], (mt(6), made))
    item(7)
    res, made = upd(7, next="falcon-main: compile it\nfalcon-main: test it", reword={1: "falcon-main: compile it"})
    check("1 a step reworded with reword in the same call is no case: it changes, no fix", mt(7)["next"] == "falcon-main: compile it\nfalcon-main: test it" and kinds(made) == [], (res, mt(7), made))
    item(8)
    res, made = upd(8, next="falcon-main: test it\nfalcon-main: build it")
    check("1 a next that lists every open step in another order is stored as written, no fix", mt(8)["next"] == "falcon-main: test it\nfalcon-main: build it" and kinds(made) == [], (mt(8), made))
    item(9)
    res, made = upd(9, next="falcon-main: build it\nfalcon-main: test it\nfalcon-main: open the PR")
    check("1 a next that only adds a step is stored as written, no fix", mt(9)["next"] == "falcon-main: build it\nfalcon-main: test it\nfalcon-main: open the PR" and kinds(made) == [], (mt(9), made))
    item(10, "falcon-main: build it")
    res, made = upd(10, sender=OTHER, next="home-other: wait for the build")
    check("1 setup: a second session puts its own line on the item", not isinstance(res, ToolError) and "home-other: wait for the build" in mt(10)["next"].split("\n"), (res, mt(10)))
    res, made = upd(10, next="falcon-main: build it\nfalcon-main: test it")
    check("1 another session's step is never the writer's to answer for: it stays, no fix", "home-other: wait for the build" in mt(10)["next"].split("\n") and kinds(made) == [], (res, mt(10), made))
    item(11)
    res, made = upd(11, next="falcon-main: build it (in progress)\nfalcon-main: test it")
    check("1 a step rewritten with words added (progress) is refused as ever, nothing written", isinstance(res, ToolError) and "with words added" in str(res) and mt(11)["next"] == "falcon-main: build it\nfalcon-main: test it", (res, mt(11)))
    item(12)
    res, made = upd(12, clear_next=True, next="falcon-main: start over")
    check("1 clear_next=true is a deliberate wipe: the lines become dropped steps, no fix", mt(12)["next"] == "falcon-main: start over" and kinds(made) == [] and [s for s, _ in steps_of(12)][:2] == ["dropped", "dropped"], (mt(12), made, steps_of(12)))
    item(13, "falcon-main: build it\nfalcon-main: test it", state="doing")
    res, made = upd(13, status="completed", outcome="done", reason="finished", outcome_text="- All done")
    check("1 a close is no case: the open steps are marked by the close, no fix", kinds(made) == [] and not isinstance(res, ToolError), (res, made))
    item(15)
    res, made = upd(15, next="falcon-main: test it", reword={1: "falcon-main: compile it"})
    check("1 a reword whose new text next does not list keeps its own refusal: nothing is carried over for it", isinstance(res, ToolError) and "does not list that text" in str(res) and kinds(made) == [] and mt(15)["next"] == "falcon-main: build it\nfalcon-main: test it", (res, made, mt(15)))
    item(16)
    res, made = upd(16, status="completed", outcome="done", reason="finished", outcome_text="- All done", next="falcon-main: test it")
    check("1 a close that names a shorter next is no case for the carry-over: the close marks the steps", "step-kept" not in kinds(made), (res, made))
    item(14, "falcon-main: only step")
    res, made = upd(14, description=DESC + "\n- one more fact")
    check("1 an update that leaves next out is no case: nothing in next changes, no fix", mt(14)["next"] == "falcon-main: only step" and kinds(made) == [], (mt(14), made))
    item(60)
    res, made = upd(60, next="falcon-main: test it\nfalcon-main: open the PR")
    check("1 a step finished and another added, none marked (one step out, one new line in): the new line is a new step and the old step stays open, never a reword of it", not isinstance(res, ToolError) and kinds(made) == ["step-kept"]
          and mt(60)["next"] == "falcon-main: build it\nfalcon-main: test it\nfalcon-main: open the PR" and [x for x, _ in steps_of(60)] == ["open"] * 3, (res if isinstance(res, ToolError) else "", mt(60), made))
    check("1 …the fix names the step by its position and says how to end it or give it new words (done, dropped or the reword parameter)", "1. falcon-main: build it" in made[0][1] and "done=[n]" in made[0][1] and "dropped=[n]" in made[0][1] and "reword=" in made[0][1], made)
    check("1 …no step is marked done by the server, and the History has no line of its own for it", not any(x == "done" for x, _ in steps_of(60)) and noise(60) == [], (steps_of(60), noise(60)))
    res, made = upd(60, next="falcon-main: test it\nfalcon-main: open the PR", done=[1])
    check("1 …the retry the reply names works: done=[1] with the same next ticks the step the writer meant", not isinstance(res, ToolError) and kinds(made) == [] and steps_of(60)[0] == ("done", "falcon-main: build it") and mt(60)["next"] == "falcon-main: test it\nfalcon-main: open the PR", (res if isinstance(res, ToolError) else "", steps_of(60), made))
    item(61)
    res, made = upd(61, next="falcon-main: build and test it")
    check("1 two steps written as one new line: both stay open beside it (step-kept), as the reply says", kinds(made) == ["step-kept"] and sorted(mt(61)["next"].split("\n")) == ["falcon-main: build and test it", "falcon-main: build it", "falcon-main: test it"], (mt(61), made))
    item(62, "falcon-main: one\nfalcon-main: two\nfalcon-main: three")
    res, made = upd(62, next="falcon-main: uno\nfalcon-main: two\nfalcon-main: tres")
    check("1 two steps out, two new lines of other words in: no new line takes an old step's place (no implied reword), both old steps stay open and the new lines are new steps", kinds(made) == ["step-kept"]
          and sorted(mt(62)["next"].split("\n")) == ["falcon-main: one", "falcon-main: three", "falcon-main: tres", "falcon-main: two", "falcon-main: uno"] and "1. falcon-main: one" in made[0][1] and "3. falcon-main: three" in made[0][1], (mt(62), made))
    item(63, "falcon-main: build it")
    res, made = upd(63, next="falcon-main: compile it\nfalcon-main: lint it")
    check("1 one step out beside two new lines: the step stays open beside them (step-kept)", kinds(made) == ["step-kept"] and sorted(mt(63)["next"].split("\n")) == ["falcon-main: build it", "falcon-main: compile it", "falcon-main: lint it"], (mt(63), made))
    item(64, "falcon-main: build it")
    res, made = upd(64, sender=OTHER, next="home-other: wait for the build")
    res, made = upd(64, next="falcon-main: compile it")
    check("1 a new line beside another session's line: the writer's old step stays open, the other line is as it was", not isinstance(res, ToolError) and sorted(mt(64)["next"].split("\n")) == ["falcon-main: build it", "falcon-main: compile it", "home-other: wait for the build"] and kinds(made) == ["step-kept"], (res if isinstance(res, ToolError) else "", mt(64), made))
    item(69)
    res, made = upd(69, next="falcon-main: compile it\nfalcon-main: test it", reword={1: "falcon-main: compile it"})
    check("1 the way to replace a step's words is the reword parameter: the step changes in place and is never left open beside its new words, no fix", not isinstance(res, ToolError) and kinds(made) == [] and steps_of(69) == [("open", "falcon-main: compile it"), ("open", "falcon-main: test it")], (res if isinstance(res, ToolError) else "", steps_of(69), made))
    item(65)
    res, made = upd(65, next="falcon-main: build it (in progress)\nfalcon-main: test it", dropped=[1])
    check("1 a step marked dropped beside a new line is no case: the mark says what became of it, no fix", kinds(made) == [] and mt(65)["next"] == "falcon-main: build it (in progress)\nfalcon-main: test it", (res if isinstance(res, ToolError) else "", mt(65), made))

    # ================================================================ 2. a subject over its limit, or one that ends cut, is refused (never cut by the server)
    WORDS = " ".join(["measure", "the", "export", "run", "before", "and", "after", "the", "queue", "change", "lands", "on", "every", "box"] * 2)
    LONG = "[home] " + WORDS
    assert len(LONG) > SUBJ_MAX and " " in LONG[8:]
    res, made = create(subject=LONG)
    check("2 create: a subject over the limit is refused with its length, the limit and the ask to reword it short; nothing is stored", isinstance(res, ToolError) and str(len(LONG)) in str(res) and f"limit is {SUBJ_MAX}" in str(res) and "Reword it short" in str(res), (res, made))
    check("2 create: …no cut fix is made (the call log has no fix of a cut subject)", kinds(made) == [], made)
    item(20)
    res, made = upd(20, subject=LONG)
    check("2 update: the same long subject is refused, and the stored subject stays as it was", isinstance(res, ToolError) and "Reword it short" in str(res) and rd(20)["subject"] == "[home] a thing" and kinds(made) == [], (res, rd(20)["subject"], made))
    for cut in ("[home] Measure the export run before and after the …", "[home] Measure the export run before and after the queue...", "[home] Measure the export run before and after the queue…", "[home] Measure the export run before and after the queue ...\""):
        res, made = upd(20, subject=cut)
        check(f"2 update: a subject that ends cut ({cut[-12:]!r}) is refused, with the ask to word it whole, and not stored", isinstance(res, ToolError) and "ellipsis" in str(res) and "whole short title" in str(res) and rd(20)["subject"] == "[home] a thing", (res, rd(20)["subject"]))
    res, made = create(subject="[home] Measure the export run before and after …")
    check("2 create: a cut subject within the limit is refused too (no item is filed with a clipped title)", isinstance(res, ToolError) and "ellipsis" in str(res), res)
    res, made = create(subject="[home] Measure the export run... later")
    check("2 create: dots in the middle of a title are no cut mark", not isinstance(res, ToolError), res)
    EXACT = "[home] " + " ".join(["word"] * 100)
    EXACT = EXACT[:SUBJ_MAX].rstrip()
    item(21)
    res, made = upd(21, subject=EXACT)
    check("2 a subject of exactly the limit is stored byte for byte, no fix", rd(21)["subject"] == EXACT and len(EXACT) <= SUBJ_MAX and kinds(made) == [], (rd(21)["subject"], made))
    exact80 = "[home] " + "w" * (SUBJ_MAX - 7)
    if len(exact80) == SUBJ_MAX:
        item(22)
        res, made = upd(22, subject=exact80)
        check("2 a subject of 80 characters is stored byte for byte, no fix", rd(22)["subject"] == exact80 and kinds(made) == [], (rd(22)["subject"], made))
    else:
        check("2 setup: an 80-character subject", False, exact80)
    SHORT = "[home] a short subject"
    item(23)
    res, made = upd(23, subject=SHORT)
    check("2 a short subject is stored byte for byte, no fix", rd(23)["subject"] == SHORT and kinds(made) == [], (rd(23)["subject"], made))
    STORED_LONG = "[home] " + " ".join(["stored"] * 30)
    item(24, subject=STORED_LONG)
    res, made = upd(24, description=DESC + "\n- one more fact")
    check("2 an update that leaves subject out on an item with a stored long subject: untouched, no fix", rd(24)["subject"] == STORED_LONG and kinds(made) == [], (rd(24)["subject"], made))
    res, made = upd(24, subject=STORED_LONG)
    check("2 …one that sets the very subject it has: untouched, no fix", rd(24)["subject"] == STORED_LONG and kinds(made) == [], (rd(24)["subject"], made))
    item(25)
    res, made = create(subject="[home] " + "s" * 81)
    check("2 a subject whose first word alone does not fit is refused, with its length and the limit", isinstance(res, ToolError) and "the subject is" in str(res) and "limit is 80" in str(res) and kinds(made) == [], (res, made))
    res, made = create(subject="[mine] " + WORDS)
    check("2 a long subject that opens with a tag of no list is refused like any other: no tag is asked for", isinstance(res, ToolError) and "Reword it short" in str(res) and "tag" not in str(res).lower(), res)
    STORED_CUT = "[home] " + " ".join(["stored"] * 8) + " …"
    item(26, subject=STORED_CUT)
    res, made = upd(26, description=DESC + "\n- one more fact")
    check("2 an update that leaves subject out on an item stored with a cut title: untouched, not refused (the title audit asks its mover)", not isinstance(res, ToolError) and rd(26)["subject"] == STORED_CUT, (res, rd(26)["subject"]))
    res, made = upd(26, subject=STORED_CUT)
    check("2 …one that sets the very subject it has: untouched, not refused", not isinstance(res, ToolError) and rd(26)["subject"] == STORED_CUT, (res, rd(26)["subject"]))
    res, made = upd(26, subject="[home] Stored words, said whole")
    check("2 …and one that words it whole is stored byte for byte", not isinstance(res, ToolError) and rd(26)["subject"] == "[home] Stored words, said whole", (res, rd(26)["subject"]))
    for name, text, limit, want in (
            ("a code span", "[work] Fix `the long code span that continues here` now", 40, "[work] Fix …"),
            ("link words", "[work] See [the long documentation page about things](https://example.com/x) more", 40, "[work] See …"),
            ("parentheses", "[work] Make the export work (when the queue is empty and the box is up) now", 50, "[work] Make the export work …"),
            ("a link's title", "[work] Read [docs](https://example.com/p \"a long title of it\") first", 50, "[work] Read …"),
            ("a closed span", "[work] Fix `the span` and then the rest of the very long text here", 40, "[work] Fix `the span` and then the …")):
        got = BT.cut_words(text, limit)
        check(f"2 cut_words: a cut never ends inside {name} (it falls before it)", got == want and len(got) <= limit, got)
    check("2 cut_words: no gap outside a code span or parentheses means no cut (the caller refuses)", BT.cut_words("`" + "word " * 30 + "`", 20) is None and BT.cut_words("(" + "word " * 30 + ")", 20) is None, None)


    # ================================================================ 3. a work line over its limit is cut at a word
    WL = "reading the export run before the queue change lands everywhere"
    assert len(WL) > WK.TEXT_MAX
    def work_text(i):
        return [ (S.tag_of(s) or {}).get("text") for s in S.view(mt(i)) if S.tag_of(s)]
    def expected_work(text):
        best = ""
        for n in range(1, len(text.split(" ")) + 1):
            cand = " ".join(text.split(" ")[:n])
            if len(cand) + 2 <= WK.TEXT_MAX: best = cand
        return best + " …"
    item(30)
    res, made = upd(30, work={"text": WL, "state": "in progress"})
    check("3 a status line over 40 characters is cut at the last word that fits, the mark counted in the limit", work_text(30) == [expected_work(WL)] and len(work_text(30)[0]) <= WK.TEXT_MAX, (res if isinstance(res, ToolError) else "", work_text(30)))
    check("3 …one work-cut fix, with the length it was and the limit", kinds(made) == ["work-cut"] and str(len(WL)) in made[0][1] and str(WK.TEXT_MAX) in made[0][1], made)
    check("3 …and the History has no line of its own for the cut", noise(30) == [], noise(30))
    item(31)
    res, made = upd(31, work={"text": "x" * WK.TEXT_MAX, "state": "in progress"})
    check("3 a status line of exactly 40 characters is stored as written, no fix", work_text(31) == ["x" * WK.TEXT_MAX] and kinds(made) == [], (work_text(31), made))
    item(32)
    res, made = upd(32, work={"text": "building the parser", "state": "in progress"})
    check("3 a short status line is stored as written, no fix", work_text(32) == ["building the parser"] and kinds(made) == [], (work_text(32), made))
    item(33)
    res, made = upd(33, work={"text": "x" * 45, "state": "in progress"})
    check("3 a status line whose first word alone is over the limit is still refused", isinstance(res, ToolError) and "a status line is a few words" in str(res) and kinds(made) == [], (res, made))
    check("3 work.parse: the text and the length it was", WK.parse({"text": WL})["text"] == expected_work(WL) and WK.parse({"text": WL})["cut"] == len(WL) and WK.parse({"text": "ok"})["cut"] == 0, (WK.parse({"text": WL}), WK.parse({"text": "ok"})))

    # ================================================================ 4. an ask-by day with a time of day keeps its day
    DAY = (dt.datetime.now(dt.timezone.utc) + dt.timedelta(days=3)).strftime("%Y-%m-%d")
    for form in (f"{DAY}T10:00", f"{DAY} 10:00", f"{DAY}T10:00:30", f"{DAY}T10:00:30Z", f"{DAY}T10:00+04:00", f"{DAY}T10:00:30.5+0400"):
        got, made = fx(lambda form=form: G.ask_by_day(form, "ask_by"))
        check(f"4 ask_by_day: {form} keeps its day and the fix is counted", got == DAY and kinds(made) == ["ask-by-day"] and form in made[0][1] and DAY in made[0][1], (got, made))
    for form in (DAY, "", "none", "soon", "2026-13-45T10:00", "tomorrow 10:00", f"{DAY}T25", f"{DAY}T10"):
        got, made = fx(lambda form=form: G.ask_by_day(form, "ask_by"))
        check(f"4 ask_by_day: {form!r} comes back as it was (the checks that judge it do), no fix", got == form and kinds(made) == [], (got, made))
    got, made = fx(lambda: G.until_in("a1", "open", f"{DAY}T09:30", "", "", False, "relay"))
    check("4 until_in: a timed until on a relay wait is the day alone, one ask-by-day fix naming until", got[1] == DAY and kinds(made) == ["ask-by-day"] and "until" in made[0][1], (got, made))
    got, made = fx(lambda: G.until_in("a1", "open", f"{DAY}T09:30", "", "", False, "event"))
    check("4 until_in: …and on an event wait", got[1] == DAY and kinds(made) == ["ask-by-day"], (got, made))
    got, made = fx(lambda: G.until_in("a1", "open", "", f"{DAY}T09:30", "", False, "relay"))
    check("4 until_in: a timed wake on a relay wait is the day alone, naming wake", got[1] == DAY and kinds(made) == ["ask-by-day"] and "wake" in made[0][1], (got, made))
    got, made = fx(lambda: G.until_in("a1", "open", f"{DAY}T09:30", "", "", False, "anchor"))
    check("4 until_in: a timed until on a wait that takes a time is kept as written, no fix", f"{DAY}T09:30" in json.dumps(got) and kinds(made) == [], (got, made))
    got, made = fx(lambda: G.until_in("a1", "open", DAY, "", "", False, "relay"))
    check("4 until_in: a day alone on a relay wait is unchanged, no fix", got[1] == DAY and kinds(made) == [], (got, made))
    got, made = fx(lambda: G.until_in("a1", "open", "", "", f"{DAY}T09:30", False, "relay"))
    check("4 until_in: a timed ask_by on a relay wait is the day alone, naming ask_by", got[1] == DAY and kinds(made) == ["ask-by-day"] and "ask_by" in made[0][1], (got, made))
    got, made = fx(lambda: G.until_in("a1", "open", "", "", f"{DAY}T09:30", False, ""))
    check("4 until_in: a timed ask_by beside no relay or event wait is no ask-by day's: it keeps its time (as until does), no fix", got[0] == f"{DAY}T09:30" and got[1] == "" and got[2] is True and kinds(made) == [], (got, made))

    # the writes themselves: update and create, the tool's own calls
    DAY2 = (dt.datetime.now(dt.timezone.utc) + dt.timedelta(days=5)).strftime("%Y-%m-%d")
    YESTERDAY = (dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=2)).strftime("%Y-%m-%d")
    def relay_item(i, **meta): item(i, wait_kind="relay", wait_event="vendor reply", until=DAY2, needs=["external"], **meta)
    def until_of(i): return W.stored_until(mt(i))
    REASON = "the vendor replies only after that date"
    for k, param in enumerate(("ask_by", "until", "wake")):
        i = 70 + k
        relay_item(i)
        res, made = upd(i, **{param: f"{DAY}T14:00", "wait_reason": REASON})
        check(f"4 update: {param} with a time of day on a relay wait keeps the day and drops the time, one ask-by-day fix naming {param}", not isinstance(res, ToolError) and until_of(i) == DAY and kinds(made) == ["ask-by-day"] and param in made[0][1] and "relay" in made[0][1], (res if isinstance(res, ToolError) else "", mt(i), made))
    relay_item(73)
    res, made = upd(73, ask_by=DAY, wait_reason=REASON)
    check("4 update: the day alone on a relay wait is stored as given, no fix", until_of(73) == DAY and kinds(made) == [], (mt(73), made))
    item(74)
    res, made = upd(74, wait_kind="relay", wait_event="vendor reply", needs=["external"], ask_by=f"{DAY}T14:00", wait_reason=REASON)
    check("4 update: a timed ask_by beside a wait_kind=relay given in the same call is cut to its day too", not isinstance(res, ToolError) and until_of(74) == DAY and kinds(made) == ["ask-by-day"], (res if isinstance(res, ToolError) else "", mt(74), made))
    item(75); item(76)
    res, made = upd(75, ask_by=f"{DAY}T08:00", wait_reason="back in the morning")
    res2, made2 = upd(76, until=f"{DAY}T08:00", wait_reason="back in the morning")
    check("4 update: a timed ask_by on an item with no relay or event wait keeps its time, as until does: the same wait is stored whichever name gave it", not isinstance(res, ToolError) and not isinstance(res2, ToolError) and until_of(75) == f"{DAY}T08:00" and until_of(76) == until_of(75), (res if isinstance(res, ToolError) else "", mt(75), mt(76)))
    check("4 update: …no ask-by-day fix, and no word of a relay or event wait's day in the reply", kinds(made) == [] and kinds(made2) == [] and "relay or event" not in str(res), (made, str(res)[-400:]))
    item(77, wait_kind="time", until=DAY2)
    res, made = upd(77, ask_by=f"{DAY}T08:00", wait_reason="back in the morning")
    check("4 update: …and on a plain time wait", not isinstance(res, ToolError) and until_of(77) == f"{DAY}T08:00" and kinds(made) == [], (res if isinstance(res, ToolError) else "", mt(77), made))
    res, made = create(wait_kind="relay", wait_event="vendor reply", needs=["external"], until=f"{DAY}T14:00")
    g = gid_of(res)
    check("4 create: until with a time of day on a relay wait keeps the day, one ask-by-day fix", g and until_of(g) == DAY and kinds(made) == ["ask-by-day"] and "until" in made[0][1], (res if isinstance(res, ToolError) else "", made))
    res, made = create(wait_kind="relay", wait_event="vendor reply", needs=["external"], ask_by=f"{DAY}T14:00")
    g = gid_of(res)
    check("4 create: ask_by (the old name of until) with a time of day on a relay wait is cut to its day the same way, naming ask_by", g and until_of(g) == DAY and kinds(made) == ["ask-by-day"] and "ask_by" in made[0][1], (res if isinstance(res, ToolError) else "", made))
    res, made = create(until=f"{DAY}T08:00", needs=["external"], wait_event="vendor reply", wait_kind="time")
    g = gid_of(res)
    check("4 create: until with a time on a time wait keeps its time", g and until_of(g) == f"{DAY}T08:00" and kinds(made) == [], (res if isinstance(res, ToolError) else "", made))
    res, made = create(ask_by=f"{DAY}T08:00", wait_kind="time")
    g = gid_of(res)
    check("4 create: …and ask_by on it keeps its time, as until does", g and until_of(g) == f"{DAY}T08:00" and kinds(made) == [], (res if isinstance(res, ToolError) else "", made))

    # a time later today is no day that can be kept: a day falls due at 00:00, so today is past
    NOWZ = p.zone_now()
    if NOWZ.hour < 23:
        LATE = f"{NOWZ.date().isoformat()}T23:59"
        TOMORROW = (NOWZ.date() + dt.timedelta(days=1)).isoformat()
        def past_refused(name, res, made, i=None):
            check(name, isinstance(res, ToolError) and "already past" in str(res) and TOMORROW in str(res) and "ask-by day" in str(res) and kinds(made) == [], (res, made))
            if i is not None:
                check(name + ": …nothing stored", until_of(i) == DAY2 and mt(i).get("wait_kind") == "relay", mt(i))
        for k, param in enumerate(("ask_by", "until", "wake")):
            i = 80 + k
            relay_item(i)
            res, made = upd(i, **{param: LATE, "wait_reason": REASON})
            past_refused(f"4 update: {param} later today on a relay wait is refused (today's day is already past), naming tomorrow", res, made, i)
        relay_item(83)
        res, made = upd(83, ask_by=f"{YESTERDAY}T10:00", wait_reason=REASON)
        past_refused("4 update: a time on a day gone by on a relay wait is refused the same way", res, made, 83)
        res, made = create(wait_kind="relay", wait_event="vendor reply", needs=["external"], until=LATE)
        past_refused("4 create: until later today on a relay wait is refused", res, made)
        res, made = create(wait_kind="relay", wait_event="vendor reply", needs=["external"], ask_by=LATE)
        past_refused("4 create: ask_by later today on a relay wait is refused", res, made)
        got, made = fx(lambda: G.ask_by_day(LATE))
        check("4 ask_by_day: a time later today raises, and counts no fix", isinstance(got, ToolError) and kinds(made) == [], (got, made))
        item(84); res, made = upd(84, ask_by=LATE, wait_reason="back this evening")
        check("4 update: a time later today beside no relay or event wait is a plain timed wait, as until is", not isinstance(res, ToolError) and until_of(84) == LATE and kinds(made) == [], (res if isinstance(res, ToolError) else "", mt(84), made))
    else:
        check("4 setup: it is too late in the day (board timezone) for the later-today checks; run again earlier", True, None)

    # a day alone that is not after now is refused on a relay or event wait like a timed one (a day falls due at 00:00 of that day)
    TODAY_ = NOWZ.date().isoformat(); TOMORROW_ = (NOWZ.date() + dt.timedelta(days=1)).isoformat()
    def day_refused(name, res, made, i=None):
        check(name, isinstance(res, ToolError) and "already past" in str(res) and TOMORROW_ in str(res) and kinds(made) == [], (res, made))
        if i is not None:
            check(name + ": ...nothing stored", until_of(i) == DAY2 and mt(i).get("wait_kind") == "relay", mt(i))
    for k, (param, day_) in enumerate((("ask_by", TODAY_), ("until", TODAY_), ("wake", YESTERDAY), ("ask_by", YESTERDAY))):
        relay_item(85 + k)
        res, made = upd(85 + k, **{param: day_, "wait_reason": REASON})
        day_refused(f"4 update: {param}={day_} (a day with no time, already past) on a relay wait is refused, naming tomorrow", res, made, 85 + k)
    res, made = create(wait_kind="relay", wait_event="vendor reply", needs=["external"], until=TODAY_)
    day_refused("4 create: until=today (no time) on a relay wait is refused", res, made)
    res, made = create(wait_kind="relay", wait_event="vendor reply", needs=["external"], ask_by=YESTERDAY)
    day_refused("4 create: ask_by=a day gone by on a relay wait is refused", res, made)
    got, made = fx(lambda: G.ask_by_day(TODAY_))
    check("4 ask_by_day: today alone raises, and counts no fix", isinstance(got, ToolError) and kinds(made) == [], (got, made))
    got, made = fx(lambda: G.ask_by_day(TOMORROW_))
    check("4 ask_by_day: tomorrow alone is unchanged, no fix", got == TOMORROW_ and kinds(made) == [], (got, made))

    # a time with an offset is read in the instance timezone first: its day there is the day kept, and one fix is logged
    OFF_DAY = (dt.date.fromisoformat(DAY2) - dt.timedelta(days=1)).isoformat()          # 02:00 at +09:00 is the evening before at the instance's +04:00
    for k, param in enumerate(("until", "ask_by", "wake")):
        relay_item(90 + k)
        res, made = upd(90 + k, **{param: f"{DAY2}T02:00+09:00", "wait_reason": REASON})
        check(f"4 update: {param} with an offset time on a relay wait keeps the day it falls on in the instance timezone, one ask-by-day fix and no wake fix", not isinstance(res, ToolError) and until_of(90 + k) == OFF_DAY
              and kinds(made) == ["ask-by-day"] and OFF_DAY in made[0][1], (res if isinstance(res, ToolError) else "", mt(90 + k), made))
        if param != "until":
            txt_ = res if isinstance(res, str) else ""
            check(f"4 update: {param} with an offset time: the alias note names the day stored, never the time the fix cut (one date in the whole reply)", f"stored as until={OFF_DAY} " in txt_ and f"{DAY2}T02:00+09:00" not in txt_.split("(note:")[-1], txt_)
    res, made = create(wait_kind="relay", wait_event="vendor reply", needs=["external"], until=f"{DAY2}T02:00+09:00")
    g = gid_of(res)
    check("4 create: an offset time on a relay wait: the instance-timezone day, one fix", g and until_of(g) == OFF_DAY and kinds(made) == ["ask-by-day"], (res if isinstance(res, ToolError) else "", made))
    got, made = fx(lambda: G.ask_by_day(f"{DAY2}T23:30Z", "ask_by"))
    check("4 ask_by_day: a Z time late in the day is the next day at the instance's offset", got == (dt.date.fromisoformat(DAY2) + dt.timedelta(days=1)).isoformat() and kinds(made) == ["ask-by-day"], (got, made))

    # the old name ask_by is read as a timed until only when wake is not given too
    got, made = fx(lambda: G.until_in("a1", "open", "", DAY, f"{DAY}T09:30", False, ""))
    check("4 until_in: ask_by with a time beside a wake in the same call is not read as until: both come back as given, no fix", got[0] == DAY and got[1] == f"{DAY}T09:30" and got[2] is False and kinds(made) == [], (got, made))

    # ================================================================ 5. a bare address in a description is written as a link to itself
    URL = "https://example.com/a/b?c=1"
    def desc_of(i): return rd(i)["description"] if i else ""
    res, made = create(desc=f"- Goal: A thing\n- Lives at {URL}")
    g = gid_of(res)
    check("5 create: a bare address in a description is written as a link to itself", desc_of(g) == f"- Goal: A thing\n- Lives at [{URL}]({URL})", desc_of(g) if g else res)
    check("5 create: …one description-url fix, and no naked-URL note after it", kinds(made) == ["description-url"] and "naked URL" not in str(res), (made, str(res)[-300:]))
    check("5 create: …and the History has no line for it", noise(g) == [], noise(g))
    check("5 create: …the note does not claim the page draws no bare address as a link (it links one by its own rule), and says how to give a link words", "does not draw" not in made[0][1] and "its own rule" in made[0][1] and "[words](address)" in made[0][1], made)
    item(40)
    res, made = upd(40, description=f"- Goal: A thing\n- See {URL}. And {URL}x, or (https://example.org/z).")
    check("5 update: a trailing full stop, a second address and one in parentheses: each written as a link to itself, the punctuation left outside", desc_of(40) == f"- Goal: A thing\n- See [{URL}]({URL}). And [{URL}x]({URL}x), or ([https://example.org/z](https://example.org/z)).", desc_of(40))
    check("5 update: …counted once", kinds(made) == ["description-url"], made)
    item(41)
    res, made = upd(41, description="- Goal: A thing\n- A link [the doc](https://example.com/doc) and a span `https://example.com/span`")
    check("5 unchanged: a Markdown link and a code span are stored as written, no fix", desc_of(41) == "- Goal: A thing\n- A link [the doc](https://example.com/doc) and a span `https://example.com/span`" and kinds(made) == [], (desc_of(41), made))
    item(42)
    res, made = upd(42, description="- Goal: A thing\n- A link [the doc](https://example.com/doc), a span `https://example.com/span`, and " + URL)
    check("5 mixed: only the bare address becomes a link, the link and the span stay byte for byte", desc_of(42) == f"- Goal: A thing\n- A link [the doc](https://example.com/doc), a span `https://example.com/span`, and [{URL}]({URL})" and kinds(made) == ["description-url"], (desc_of(42), made))
    item(43, desc=f"- Goal: A thing\n- Lives at [{URL}]({URL})")
    res, made = upd(43, description=f"- Goal: A thing\n- Lives at {URL}")
    check("5 the bare text sent again to an item that stores the link: nothing changes, no fix, no note", desc_of(43) == f"- Goal: A thing\n- Lives at [{URL}]({URL})" and kinds(made) == [] and "naked" not in str(res), (desc_of(43), made, str(res)[-200:]))
    item(46, desc=f"- Goal: A thing\n- Lives at {URL}")
    res, made = upd(46, description=f"- Goal: A thing\n- Lives at {URL}")
    check("5 a bare address the item already stores, sent again as it stands: left as it is, no fix", desc_of(46) == f"- Goal: A thing\n- Lives at {URL}" and kinds(made) == [], (desc_of(46), made))
    res, made = upd(46, description=f"- Goal: A thing\n- Lives at {URL}\n- And https://example.org/new")
    check("5 …a new bare address beside it becomes a link, the stored one is not touched, and the fix counts one address", desc_of(46) == f"- Goal: A thing\n- Lives at {URL}\n- And [https://example.org/new](https://example.org/new)" and kinds(made) == ["description-url"] and "1 bare address" in made[0][1], (desc_of(46), made))
    item(44)
    res, made = script(44, description=f"- Goal: A thing\n- Lives at {URL}")
    check("5 a script's write is no session's: its bare address is stored as written, no fix", not isinstance(res, ToolError) and desc_of(44) == f"- Goal: A thing\n- Lives at {URL}" and kinds(made) == [], (res if isinstance(res, ToolError) else "", desc_of(44), made))
    item(45)
    res, made = upd(45, next=f"falcon-main: read {URL}\nfalcon-main: test it")
    check("5 a bare address in next is still refused, nothing written", isinstance(res, ToolError) and "bare URL" in str(res) and mt(45)["next"] == "falcon-main: build it\nfalcon-main: test it" and kinds(made) == [], (res, mt(45), made))
    A_ = "https://a.example/x"
    check("5 bullet_text.link_bare_urls: links the bare ones only, and returns the addresses it linked", BT.link_bare_urls("- see https://a.example/x.") == ("- see [https://a.example/x](https://a.example/x).", [A_])
          and BT.link_bare_urls("- see [x](https://a.example/x)") == ("- see [x](https://a.example/x)", []) and BT.link_bare_urls("- a\n- b") == ("- a\n- b", []), BT.link_bare_urls("- see https://a.example/x."))
    PART = "\uc785\ub2c8\ub2e4"                 # a Korean particle, written as an escape (no Hangul in the file)
    LEAD = "\uc8fc\uc18c\ub294"
    def link_of(u): return f"[{u}]({u})"
    def linked(text, skip=()):
        return BT.link_bare_urls(text, skip)
    # the address ends at its last URL character
    got = linked(f"- {LEAD} https://example.com/a{PART} ok")
    check("5 link: an address followed by a Korean particle ends before the particle (the particle stays outside the link)", got == (f"- {LEAD} {link_of('https://example.com/a')}{PART} ok", ["https://example.com/a"]), got)
    got = linked("- see https://en.wikipedia.org/wiki/Foo_(bar) now")
    check("5 link: an address with a balanced parenthesis keeps its closing one", got == ("- see " + link_of("https://en.wikipedia.org/wiki/Foo_(bar)") + " now", ["https://en.wikipedia.org/wiki/Foo_(bar)"]), got)
    got = linked("- (see https://example.com/a) now")
    check("5 link: a closing parenthesis that closes one outside the address stays outside", got == ("- (see " + link_of("https://example.com/a") + ") now", ["https://example.com/a"]), got)
    got = linked("- see https://example.com/a_b_ and https://example.com/c*")
    check("5 link: a real trailing underscore or asterisk stays in the address", got == ("- see " + link_of("https://example.com/a_b_") + " and " + link_of("https://example.com/c*"), ["https://example.com/a_b_", "https://example.com/c*"]), got)
    for name, text in (("a link's title", '- [x](https://example.com/a "https://example.com/t")'), ("a code span", "- `https://example.com/a` and `https://example.com/b`")):
        got = linked(text)
        check(f"5 link: an address inside {name} is left as it is, nothing linked", got is not None and got[0] == text and got[1] == [], got)
    for name, text in (("an angle autolink", "- see <https://example.com/a> now"), ("a reference definition", "- x\n[1]: https://example.com/a\n- y"), ("an attribute", '- <a href="https://example.com/a">x</a>')):
        got = linked(text)
        check(f"5 link: an address inside {name} is never rewritten into a broken link: the text is left for the form's own refusal (None)", got is None, got)
        got = linked(text + " and https://example.com/b")
        check(f"5 link: ...also when a plain bare address is beside it (nothing is half-linked)", got is None, got)
    got = linked("- `https://example.com/a` and https://example.com/b")
    check("5 link: a code span and a bare address on the same line: only the bare one is linked", got == ("- `https://example.com/a` and " + link_of("https://example.com/b"), ["https://example.com/b"]), got)
    got = linked(f"- see https://example.com/a{PART} and `https://example.com/code` and https://example.com/z.")
    check("5 link: a particle, a code span and a plain address together are each treated by their own rule", got == (f"- see {link_of('https://example.com/a')}{PART} and `https://example.com/code` and {link_of('https://example.com/z')}.", ["https://example.com/a", "https://example.com/z"]), got)
    got = linked("- see https://a.example/held and https://a.example/new", skip={"https://a.example/held"})
    check("5 link: an address the item holds (skip) is left bare, the new one beside it is linked", got == ("- see https://a.example/held and " + link_of("https://a.example/new"), ["https://a.example/new"]), got)
    got = linked(f"- see https://a.example/held{PART} ok", skip={"https://a.example/held" + PART})
    check("5 link: ...and the same with a particle after a held address", got is not None and got[1] == [] and got[0] == f"- see https://a.example/held{PART} ok", got)
    big = "`a` https://e.com/x " * 10000
    t0 = time.time(); gotb = BT.link_bare_urls("- " + big); dtb = time.time() - t0
    check("5 link: a 200 kB line of many addresses is linked in well under a second (linear)", gotb is not None and len(gotb[1]) == 10000 and dtb < 2.0, (dtb, None if gotb is None else len(gotb[1])))
    t0 = time.time(); gotb = BT.link_bare_urls("- " + "https://e.com/x" * 20000, skip={"https://e.com/other"}); dtb = time.time() - t0
    check("5 link: one very long run of address text with a skip set is linked in well under a second too", dtb < 2.0, dtb)
    # an emphasis mark round an address is not the address's own (M2): the target never ends in the closing mark
    E = "https://example.com/a"
    for name, text, want in (("bold round the address", f"- see **{E}** now", f"- see **{link_of(E)}** now"), ("italic with underscores", f"- see _{E}_ now", f"- see _{link_of(E)}_ now"),
                             ("italic with asterisks", f"- see *{E}* now", f"- see *{link_of(E)}* now"), ("bold opened earlier in the bullet", f"- **see {E}** now", f"- **see {link_of(E)}** now"),
                             ("bold underscores", f"- __{E}__ now", f"- __{link_of(E)}__ now"), ("emphasis then a full stop", f"- see **{E}**.", f"- see **{link_of(E)}**.")):
        got = linked(text)
        check(f"5 link: {name}: the closing mark stays outside the link and the target is the address", got == (want, [E]), got)
    for name, text, addr in (("a lone trailing underscore with no emphasis before it", f"- see {E}_ now", E + "_"), ("a lone trailing asterisk", f"- see {E}* now", E + "*"),
                             ("an underscore inside and at the end", "- see https://example.com/a_b_ now", "https://example.com/a_b_")):
        got = linked(text)
        check(f"5 link: {name}: kept as the address's own", got == (text.replace(addr, link_of(addr)), [addr]), got)
    DUNDER = "https://docs.python.org/3/reference/datamodel.html#object.__init__"
    CALL = "https://docs.python.org/3/reference/datamodel.html#object.__call__"
    for name, text, addr, after in (("a dunder name ending the address", f"- {DUNDER}", DUNDER, ""), ("a dunder name then a full stop", f"- see {CALL}.", CALL, "."), ("an address ending in a double underscore", "- https://example.com/a__", "https://example.com/a__", ""),
                                    ("a glob ending in a double asterisk", "- files: https://example.com/src/**", "https://example.com/src/**", ""), ("a triple underscore ending the address", "- see https://example.com/a___ now", "https://example.com/a___", " now"),
                                    ("a double asterisk after an emphasis that closed already", "- *a* see https://example.com/a** now", "https://example.com/a**", " now"),
                                    ("a double asterisk after a bold of the same length that closed already", "- **a** see https://example.com/a** now", "https://example.com/a**", " now"), ("a double underscore after an underscore bold that closed already", "- __a__ see https://example.com/a__ now", "https://example.com/a__", " now"), ("a double underscore after an intraword underscore", "- snake_case see https://example.com/a__ now", "https://example.com/a__", " now"),
                                    ("a double underscore after an intraword double underscore", "- my__var see https://example.com/a__ now", "https://example.com/a__", " now"), ("a lone underscore after an intraword underscore", "- snake_case see https://example.com/a_ now", "https://example.com/a_", " now"), ("a double asterisk after a spaced operator", "- 2 ** 3 see https://example.com/a** now", "https://example.com/a**", " now")):
        got = linked(text)
        check(f"5 link: {name}: no emphasis opened it, so it stays in the address and its target", got is not None and got[1] == [addr] and link_of(addr) + after in got[0], got)
    for name, text, want, addr in (("a bold opened earlier in the line", f"- **see {E}** now", f"- **see {link_of(E)}** now", E), ("a bold with words between its opener and the address", f"- **see also {E}** now", f"- **see also {link_of(E)}** now", E),
                                   ("a bold opened with the mark before a parenthesis", f"- (**{E}**) now", f"- (**{link_of(E)}**) now", E), ("an underscore pair round the address", f"- _{E}_.", f"- _{link_of(E)}_.", E),
                                   ("a single asterisk emphasis opened earlier", f"- *see {E}* now", f"- *see {link_of(E)}* now", E)):
        got = linked(text)
        check(f"5 link: {name}: its closing run still stays outside the link", got == (want, [addr]), got)
    for k, (name, line, addr) in enumerate((("a dunder name", DUNDER, DUNDER), ("a double underscore", "https://example.com/a__", "https://example.com/a__"), ("a glob", "files: https://example.com/src/**", "https://example.com/src/**"))):
        item(100 + k)
        res, made = upd(100 + k, description=f"- Goal: A thing\n- {line}")
        check(f"5 update: {name} at the end of a bare address is stored whole in the link, the target the address as written", not isinstance(res, ToolError) and desc_of(100 + k) == f"- Goal: A thing\n- {line.replace(addr, link_of(addr))}" and kinds(made) == ["description-url"], (str(res)[:200], desc_of(100 + k), made))
    item(95)
    res, made = upd(95, description=f"- Goal: A thing\n- see **{E}** now")
    check("5 update: bold round a bare address: stored as a link with a live target, the bold outside it", desc_of(95) == f"- Goal: A thing\n- see **{link_of(E)}** now" and kinds(made) == ["description-url"], (desc_of(95), made))

    # a non-ASCII letter in the path cuts nowhere (M3): the text is left for the refusal, a short particle after the address still stays out
    HPATH = "\ud55c\uae00"                  # two Hangul syllables, written as escapes
    for name, text in (("a non-ASCII title after the path's slash", f"- https://ko.example.org/wiki/{HPATH} is the page"), ("a non-ASCII value after =", f"- see https://example.com/a?q={HPATH} ok"),
                       ("a non-ASCII letter between path letters", f"- see https://example.com/a{HPATH}b ok"), ("a non-ASCII word after a dot", f"- see https://example.com/a.{HPATH} ok")):
        got = linked(text)
        check(f"5 link: {name}: not rewritten at the first non-ASCII character, left as written for the main refusal (None)", got is None, got)
    got = linked(f"- see https://example.com/a?q=1{PART} ok")
    check("5 link: a particle after an address with a query still ends it before the particle", got == (f"- see {link_of('https://example.com/a?q=1')}{PART} ok", ["https://example.com/a?q=1"]), got)
    item(96)
    res, made = upd(96, description=f"- Goal: A thing\n- https://ko.example.org/wiki/{HPATH} is the page")
    check("5 update: a non-ASCII path in a bare address is refused as on main, nothing stored, no fix", isinstance(res, ToolError) and "bare URL" in str(res) and desc_of(96) == DESC and kinds(made) == [], (str(res)[:300], desc_of(96), made))

    # the other characters a URL cannot hold end an address only when nothing address-like follows (LOW 1)
    for name, text in (("a vertical bar", f"- see {E}|b ok"), ("a bracketed index", f"- see {E}[1] ok"), ("a brace", f"- see {E}{{x}} ok"), ("a backslash", f"- see {E}\\b ok"),
                       ("a caret", f"- see {E}^b ok"), ("a quote in the path", f'- see {E}"b" ok'), ("an unclosed parenthesis", f"- see {E}(b ok"), ("an unclosed parenthesis then more", "- see https://example.com/p(1 and 2")):
        got = linked(text)
        check(f"5 link: {name} inside an address: not linked at a wrong, shorter target, left for the main refusal (None)", got is None, got)
    for name, text, addr, after in (("a closing bracket", f"- [see {E}] ok", E, "]"), ("a closing quote", f'- say "{E}" ok', E, '"'), ("a closing brace", f"- {{see {E}}} ok", E, "}"),
                                    ("a closing parenthesis and a comma", f"- (see {E}), ok", E, "),")):
        got = linked(text)
        check(f"5 link: {name} after an address stays outside the link", got is not None and got[1] == [addr] and link_of(addr) + after in got[0], got)
    item(97)
    res, made = upd(97, description=f"- Goal: A thing\n- see {E}|b ok")
    check("5 update: an address with a vertical bar in it is refused as on main, nothing stored, no fix", isinstance(res, ToolError) and "bare URL" in str(res) and desc_of(97) == DESC and kinds(made) == [], (str(res)[:300], desc_of(97), made))

    # a code span of any backtick count is never rewritten inside (LOW 2)
    for name, text in (("a double-backtick span", f"- ``x {E} y`` ok"), ("a triple-backtick span", f"- ```{E}``` ok"), ("a double-backtick span holding a single backtick", f"- ``a ` {E}`` ok")):
        got = linked(text)
        check(f"5 link: {name}: no link markup lands inside it", got is None or (got[0] == text and got[1] == []), got)
    got = linked(f"- ``x {E} y`` and https://example.com/z")
    check("5 link: a double-backtick span beside a bare address: the span is byte for byte as written, never rewritten inside", got is None or (f"``x {E} y``" in got[0] and got[1] == ["https://example.com/z"]), got)

    # an unclosed parenthesis run is scanned once, not once per parenthesis (LOW 3): a generous bound, a quadratic scan takes many seconds
    for name, text in (("a run of 'https://a('", "- " + "https://a(" * 8000), ("a run of 'https://a(b '", "- " + "https://a(b " * 8000), ("one address and a long run of parentheses", "- https://a" + "(" * 80000),
                       ("a long run of closing parentheses", "- https://a" + ")" * 80000), ("a long run of underscores", "- https://a/" + "_" * 80000)):
        t0 = time.time(); gotb = linked(text); dtb = time.time() - t0
        check(f"5 link: {name} (about 80 kB) is scanned in linear time: well under the bound", dtb < 3.0, dtb)

    item(47)
    res, made = upd(47, description="- Goal: A thing\n" + "\n".join(f"- line {n} https://example.com/{n}" for n in range(30)))
    check("5 update: a description over the line cap is refused for its size, not scanned and not fixed", isinstance(res, ToolError) and kinds(made) == [], (str(res)[:300], made))
    item(48)
    res, made = upd(48, description=f"- Goal: A thing\n- Lives at {URL} and https://example.org/second and https://example.net/third and https://example.io/fourth")
    check("5 update: the reply note names the addresses (up to three) and counts the rest", kinds(made) == ["description-url"] and URL in made[0][1] and "4 bare addresses" in made[0][1] and "and 1 more" in made[0][1] and "https://example.io/fourth" not in made[0][1], made)
    item(49)
    res, made = upd(49, description=f"- Goal: A thing\n- Lives at {URL} and https://example.org/second")
    check("5 update: two addresses: the plural is counted ('2 bare addresses ... were written')", kinds(made) == ["description-url"] and "2 bare addresses" in made[0][1] and "were written" in made[0][1], made)
    item(66)
    res, made = upd(66, description=f"- Goal: A thing\n- see <https://example.com/a> and {URL}\n  not a bullet at all")
    check("5 update: a description whose form is refused for another reason than a long bullet is not rewritten: the form refusal comes first, no fix", isinstance(res, ToolError) and kinds(made) == [], (str(res)[:300], made))
    item(67)
    res, made = upd(67, description=f"- Goal: A thing\n- Lives at <https://example.com/a> and https://example.com/{PART}")
    check("5 update: an angle autolink in a description is never rewritten into a broken link: the main refusal stands, nothing stored, no fix", isinstance(res, ToolError) and "bare URL" in str(res) and desc_of(67) == DESC and kinds(made) == [], (str(res)[:300], desc_of(67), made))

    # ================================================================ 6. the call log and the weekly report count each fix, and no fix invites a resend
    def reply(text): return types.SimpleNamespace(content=[types.SimpleNamespace(type="text", text=text)], structured_content={"result": text})
    def run_mw(name, args, call):
        async def nxt(ctx): return call()
        ctx = types.SimpleNamespace(message=types.SimpleNamespace(name=name, arguments=args))
        buf = io.StringIO()
        with contextlib.redirect_stderr(buf):
            try: out = asyncio.run(_wmw._RefusalLog().on_call_tool(ctx, nxt))
            except ToolError as e: out = e
        return out, buf.getvalue()
    def txt(out): return str(out) if isinstance(out, ToolError) else out.content[0].text          # a refusal where a fix was due fails its check, it does not crash the run
    def mw_update(i, **kw): return run_mw("update", {"item_id": f"a{i}", "sender": MAIN}, lambda: reply(_wt_update.stackshot_update(f"a{i}", sender=MAIN, **kw)))
    def mw_ask(): return run_mw("update", {"item_id": "a1", "sender": MAIN}, lambda: reply(str(G.until_in("a1", "open", f"{DAY}T09:30", "", "", False, "relay"))))
    item(50); item(51); item(52); item(53)
    shown = {}
    out, err = mw_update(50, next="falcon-main: test it"); shown["step-kept"] = txt(out)
    out, err = mw_update(52, work={"text": WL, "state": "in progress"}); shown["work-cut"] = txt(out)
    out, err = mw_ask(); shown["ask-by-day"] = txt(out)
    out, err = mw_update(53, description=f"- Goal: A thing\n- Lives at {URL}"); shown["description-url"] = txt(out)
    for kind, text in shown.items():
        note = text.split("\n(fixed for you:", 1)[1] if "\n(fixed for you:" in text else ""
        check(f"6 reply: {kind} puts one plain '(fixed for you: …)' line on the reply, with no invitation to send it again", note.count("fixed for you") == 0 and note != "" and note.rstrip().endswith(".)") and "send it again" not in note and "write that field again" not in note, text[-400:])
    rows = list(CL.read(0, time.time() + 86400))
    mine = [r for r in rows if r.get("fix")]
    check("6 call log: each of the four calls is logged ok with its one fix kind", sorted(k for r in mine for k in r["fix"]) == sorted(["step-kept", "work-cut", "ask-by-day", "description-url"]) and all(r["ok"] is True for r in mine), mine)
    cur = RR.tally(rows)
    check("6 report: the tally counts each of the four kinds once under fixes", all(cur["fixes"][k] == 1 for k in ("step-kept", "work-cut", "ask-by-day", "description-url")), dict(cur["fixes"]))
    report = RR.build(dt.date(2026, 11, 16), cur, RR.tally([]))
    check("6 report: the text says each kind under 'corrected by the server instead of refused'", "corrected by the server instead of refused" in report and all(f"{k} 1" in report for k in ("step-kept", "work-cut", "ask-by-day", "description-url")), report)
    check("6 report: none of the four counts as a refusal", not cur["refused"], dict(cur["refused"]))
    check("6 call log: the four kinds are in NO_RESEND, and the send-back check knows the text fixes", {"step-kept", "work-cut", "ask-by-day", "description-url"} <= set(CL.NO_RESEND) and "description-url" in CL.CHECKED and "subject-cut" not in CL.NO_RESEND and "subject-cut" not in CL.CHECKED, (CL.NO_RESEND, CL.CHECKED))
    for kind, field, stored, sent, other in (("description-url", "description", f"- Goal: A\n- [{URL}]({URL})", f"- Goal: A\n- {URL}", "- Goal: A\n- the doc, not the link"),):
        d = {"fields": [field], "stored": CL._h(stored), "sent": CL._h(sent)}
        check(f"6 send-back: {kind}: a later write of the field with other words undoes the fix", CL.undone(kind, d, {field: other}) is True, None)
        check(f"6 send-back: {kind}: the stored text or the text first sent, written again, is no undoing", CL.undone(kind, d, {field: stored}) is False and CL.undone(kind, d, {field: sent}) is False and CL.undone(kind, d, {}) is False, None)
    # a refusal that remains is still counted as one
    out, err = run_mw("update", {"item_id": "a11", "sender": MAIN}, lambda: reply(_wt_update.stackshot_update("a11", sender=MAIN, next="falcon-main: build it (in progress)\nfalcon-main: test it")))
    check("6 a refusal that remains (words added to a step) is logged refused, with no fix", isinstance(out, ToolError) and [r for r in CL.read(0, time.time() + 86400) if r.get("ok") is False and "words added" in str(r.get("why"))] != [], str(out)[:200])

    # ================================================================ 7. the tool text says what the server does
    from stackshot.web.tools import text as _wt_text
    shared = (pathlib.Path(STACK) / "stackshot/web/tools/text/shared.md").read_text(encoding="utf-8")
    upd_md = (pathlib.Path(STACK) / "stackshot/web/tools/text/update.md").read_text(encoding="utf-8")
    check("7 tool text: it says a longer subject, or one ending in an ellipsis, is refused (never cut), a bare address in a description becomes a link, and a time of day on an ask-by is dropped", "is refused, so reword it, never clip it" in shared and "a longer one is cut at a word" not in shared and "in a description it becomes a link to itself" in shared and "a time of day is dropped" in shared, None)
    check("7 tool text: it says a step left out unmarked stays open and the reply names it, and no longer says it is refused", "keeps that step open as written and the reply names it" in upd_md and "the old one is refused" not in upd_md, None)
    app_src = (pathlib.Path(STACK) / "stackshot/web/app.py").read_text(encoding="utf-8")
    check("7 tool text: the server instructions no longer say a left-out line is marked done or dropped in that update", "is marked done or dropped in that update" not in app_src and "stays open unless marked done or dropped" in app_src, None)
    check("7 tool text: …and the work line is cut, not refused, over its limit (no 'refused' beside the limit)", "refused" not in re.search(r"## param WORK.*?(?=\n## )", upd_md, re.S).group(0), None)
    return ran, fails


# ================================================================ part fix_and_tell_more
def part_fix_and_tell_more():
    BOARD = "https://board.example.org"
    MARK = "<!-- fleet -->"
    EXTRA = lambda tmp: ((r'(?m)^board_url = "[^"]*"', f'board_url = "{BOARD}"'),
             (r'(?m)^base_url = "[^"]*"', f'base_url = "{BOARD}"'),
             (r'(?m)^ui_open = true', 'ui_open = false'), (r'(?m)^sync = false', 'sync = true'), (r'(?m)^issues_repo = ""', 'issues_repo = "o/r"'),
             (r'(?m)^api_url = "[^"]*"', 'api_url = "http://127.0.0.1:9"'), (r'(?m)^token_file = ""', f'token_file = "{tmp}/github.token"'),
             (r'(?m)^transcripts = .*$', f'transcripts = ["{tmp}/no-such-root", "{tmp}/transcripts"]'), (r'(?m)^injected_marker = ""', f'injected_marker = "{MARK}"'))
    tmp, T = _setup("fixtellmore-", person=True, extra=EXTRA, pop=("CLAUDE_CODE_SESSION_ID",), dirs=("store/a", "store/g", "fleet/a", "state/s1", "brain/projects", "secrets", "transcripts/-home-x"))
    (T / "github.token").write_text("test-token\n")
    OWNER = "00000000-0000-4000-8000-000000000001"
    AGENT = "00000000-0000-4000-8000-000000000002"
    AWAY = "00000000-0000-4000-8000-000000000003"          # a session whose transcript is not on this box
    now = time.time()
    (T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "testbox", "claude": "1.0.0"}))
    (T / "fleet/a/sessions.json").write_text(json.dumps({OWNER: {"name": "home-here", "machine": "a", "seen": now}, AGENT: {"name": "home-agent", "machine": "a", "seen": now}, AWAY: {"name": "home-away", "machine": "a", "seen": now}}))
    (T / "store/projects.json").write_text(json.dumps({"pages": {"projects/alpha": {"title": "Alpha", "name": "Alpha", "org": "home", "tags": [], "type": "project",
                                                                                    "session": "home-agent", "status": "active", "board": [], "board_open": 0}}}))
    DESC = "- Goal: A thing, finished when it works"
    HIS = "Oliver: paste it into the form"
    AGENT_LINE = "home-agent: build it"


    def where(i):
        """The store file of item `i`: a number is an older item (letter a); "g<n>" is an issue-numbered one, the id shape a real board holds."""
        return T / (f"store/g/{i[1:]}.json" if isinstance(i, str) else f"store/a/{i}.json")


    def item(i, status="open", **meta):
        where(i).write_text(json.dumps({"id": str(i)[1:] if isinstance(i, str) else str(i), "subject": f"[home] item {i}", "description": DESC, "status": status,
                                                         "updated": now - 3600, "state_updated": now - 3600, "confirmed": now - 3600,
                                                         "metadata": {"owner": OWNER, "project": "projects/alpha", "needs": ["home-agent"], "next": f"{HIS}\n{AGENT_LINE}", **meta}}))
    for i in range(1, 40):
        item(i)                                                       # his step first, an agent's state under it: the shape the guard refuses
    item(30, next=f"{AGENT_LINE}\n{HIS}")                             # his step second: the guard is quiet
    item(31, next=AGENT_LINE)                                         # no step of his at all
    (T / "store/next-id").write_text("100"); (T / "store/anchors.json").write_text("{}")
    (T / "brain/projects/alpha.md").write_text("---\ntitle: Alpha\n---\n\n# Alpha\n")

    # his typed message, one the fleet tool typed (the marker), an assistant message that holds the same words, and a later message of his that holds them again
    def uid(n): return f"00000000-0000-4000-8000-{n:012d}"
    TS = lambda n: f"2026-11-01T01:{n:02d}:00Z"
    def u(n, text, kind="human", **kw): return {"type": "user", "uuid": uid(n), "origin": {"kind": kind}, "message": {"role": "user", "content": text}, "timestamp": TS(n), **kw}
    def asst(n, text): return {"type": "assistant", "uuid": uid(n), "message": {"role": "assistant", "content": [{"type": "text", "text": text}]}, "timestamp": TS(n)}
    rows = [u(10, "I pasted it into the form, go on with the build"), asst(11, "he said: I pasted it into the form"), u(12, MARK + " I pasted the thing typed by a tool"),
            u(13, "later: Ship it as it is,\nthen close the loop"), u(14, "Ship it as it is, and say so on the item"), u(15, "a peer note: ship it", kind="peer"), u(16, "pick option B please")]
    (T / "transcripts/-home-x" / f"{AGENT}.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")

    sys.path.insert(0, STACK); sys.path.insert(0, os.path.join(STACK, "tools")); logging.disable(logging.INFO)
    check, fails, ran = _checker(900)
    def rd(i): return json.loads(where(i).read_text())
    def mt(i): return rd(i)["metadata"]

    from stackshot.web import server; from stackshot.web.tools import anchors as _wt_anchors; from stackshot.web.tools import route as _wt_route; from stackshot.model import steps as S; from stackshot.model import said as SAID
    from stackshot.core import call_log as CL; from stackshot.tools import refusal_report as RR; from stackshot.web import middleware as _wmw; from stackshot.service import gates; from stackshot.service import step_settle as SS
    from fastmcp.exceptions import ToolError
    from stackshot.web import publish as _web_publish
    from stackshot.web import page_debts as _web_page_debts
    from stackshot.web.tools import update as _wt_update
    from stackshot.service import telling
    _web_publish._publish = _wt_anchors._publish = _wt_route._publish = lambda: None
    _web_page_debts._owing_note = lambda debtor: ""        # the page rule is not under test here
    told = []
    telling.tell_woken = lambda gid, owner, note, tag="wake": told.append((gid, owner, note, tag))
    def upd(i, **kw):
        """The update tool on item `i`: a number is item a<i>; a text is the id as the writer sends it (g<n>, board#<n>, #<n>, <n>)."""
        return _wt_update.stackshot_update(i if isinstance(i, str) else f"a{i}", **{"sender": "home-agent", **kw})
    def st(i): return [(x["status"], x["text"]) for x in S.view(mt(i), keeper=OWNER)]
    def his(i): return [s for s, t in st(i) if t == HIS]
    def attempt(i, **kw):
        """→ (reply or None, refusal text, the fixes the call noted [(kind, line)])."""
        tok = CL.begin()
        try:
            try: return upd(i, **kw), "", None
            except ToolError as e: return None, str(e), None
        finally:
            fx = CL.end(tok)
            globals()["_fx"] = fx
    def run(i, **kw):
        r, why, _ = attempt(i, **kw)
        return r, why, list(globals()["_fx"])
    kinds = lambda fx: [k for k, _ in fx]
    HAND = dict(next="home-agent: go on with the build", needs="none", mover="home-agent")

    # ---- 1. his step first, needs cleared, the item handed to an agent
    r, why, fx = run(1, **HAND)
    check("1 a write that clears needs and hands the item to an agent while his step is first in next goes through (it was refused)", r is not None and why == "", why)
    check("1 …his step is dropped (no said), the agent's lines stay open", his(1) == ["dropped"] and ("open", AGENT_LINE) in st(1), st(1))
    check("1 …the fix is counted as his-step-settled and the line says dropped, why, and how to put it back", kinds(fx) == ["his-step-settled"] and "dropped" in fx[0][1] and "no said" in fx[0][1] and "write it again" in fx[0][1] and "paste it into the form" in fx[0][1], fx)
    check("1 …the reply carries no refusal and his step is not first in next any more", HIS not in mt(1)["next"].splitlines()[:1] and not mt(1).get("needs"), mt(1))
    r, why, fx = run(2, said=[{"tag": "Acked-by", "quote": "I pasted it into the form", "msg": uid(10)}], **HAND)
    check("1 …with a checked Acked-by on the write his step is marked done, and the line says so", r is not None and his(2) == ["done"] and kinds(fx) == ["his-step-settled"] and "marked done" in fx[0][1] and "checked Acked-by" in fx[0][1], (why, st(2), fx))
    check("1 …the said entry is on the item, checked", [e.get("checked") for e in mt(2).get("said", [])] == [True], mt(2).get("said"))
    r, why, fx = run(3, **{**HAND, "agent": "home-agent"})
    check("1 an agent named with agent= and mover together: still settled (the same write)", r is not None and his(3) == ["dropped"], (why, st(3)))
    r, why, fx = run(19, next="home-agent: go on with the build", needs="none")
    check("1 an item handed on by a line of next that opens with another session (no mover) is settled too", r is not None and his(19) == ["dropped"] and kinds(fx) == ["his-step-settled"], (why, st(19), fx))
    r, why, fx = run(4, needs="none")
    check("1 clearing needs with no one handed the item is as it was: refused, nothing written", r is None and "his step would sit hidden" in why and his(4) == ["open"] and mt(4).get("needs") == ["home-agent"] and fx == [], (why, st(4), mt(4).get("needs"), fx))
    r, why, fx = run(5, next="home-agent: go on with the build", mover="home-agent")
    check("1 handing the item on without clearing needs is as it was: refused, nothing written", r is None and "his step would sit hidden" in why and his(5) == ["open"] and fx == [], (why, st(5), fx))
    r, why, fx = run(6, next=f"{HIS}\nhome-agent: go on", needs="none", mover="home-agent")
    check("1 a his-line this very write adds is not on the checklist: refused as before, nothing written", r is None and "his step would sit hidden" in why and fx == [] and mt(6).get("needs") == ["home-agent"], (why, fx))
    r, why, fx = run(7, done=[1], needs="none", mover="home-agent", said=[{"tag": "Acked-by", "quote": "I pasted it into the form", "msg": uid(10)}])
    check("1 a write that marks his step itself is as it was: done, no fix told", r is not None and his(7) == ["done"] and "his-step-settled" not in kinds(fx), (why, st(7), fx))
    r, why, fx = run(30, **HAND)
    check("1 his step second in next: the guard is quiet, the step stays open, no fix", r is not None and his(30) == ["open"] and fx == [], (why, st(30), fx))
    r, why, fx = run(31, **HAND)
    check("1 an item with no step of his: no fix", r is not None and fx == [] and kinds(fx) == [], (why, fx))

    # ---- the call log and the weekly report count it, through the middleware
    CALLS = T / "state/calls"
    def lines():
        out = []
        for p in sorted(CALLS.glob("*.jsonl")) if CALLS.exists() else []:
            out += [json.loads(l) for l in p.read_text(encoding="utf-8").splitlines() if l.strip()]
        return out
    def wipe():
        for p in list(CALLS.glob("*.jsonl")) if CALLS.exists() else []: p.unlink()
    def reply(text): return types.SimpleNamespace(content=[types.SimpleNamespace(type="text", text=text)], structured_content={"result": text})
    def mw(i, **kw):
        async def nxt(ctx): return reply(upd(i, **kw))
        ctx = types.SimpleNamespace(message=types.SimpleNamespace(name="update", arguments={"item_id": f"a{i}", "sender": "home-agent"}))
        buf = io.StringIO()
        with contextlib.redirect_stderr(buf):
            try: return asyncio.run(_wmw._RefusalLog().on_call_tool(ctx, nxt))
            except ToolError as e: return e
    wipe()
    for i in (8, 9): item(i)
    out = mw(8, **HAND)
    text = out.content[0].text if not isinstance(out, ToolError) else str(out)
    check("1 through the middleware: the reply carries one (fixed for you: …) line that says dropped, and no invitation to send the field again", "(fixed for you: " in text and "dropped" in text and "send it again" not in text and text.count("fixed for you") == 1, text[-400:])
    out2 = mw(9, said=[{"tag": "Acked-by", "quote": "I pasted it into the form", "msg": uid(10)}], **HAND)
    rowsl = lines()
    check("1 …and the call log holds the kind, once, on the item and the sender", [r.get("fix") for r in rowsl] == [["his-step-settled"], ["his-step-settled"]] and rowsl[0]["sender"] == "home-agent" and rowsl[0]["ok"] is True, rowsl)
    cur = RR.tally(rowsl); prev = RR.tally([])
    rep = RR.build(RR.week_start(dt.date.today()), cur, prev)
    check("1 the weekly report counts it among what the server corrected instead of refusing", cur["fixes"]["his-step-settled"] == 2 and "his-step-settled 2" in rep and "corrected by the server instead of refused: 2" in rep, rep)
    wipe()

    # ---- 2. said sent as plain text
    def sess_gate(said, sess=AGENT):
        tok = CL.begin()
        try:
            try: got, why = gates.gate_said(said, sess, "home-agent"), ""
            except ToolError as e: got, why = None, str(e)
        finally: fx = CL.end(tok)
        return got, why, fx
    got, why, fx = sess_gate("Ship it as it is")
    check("2 plain text is recorded as his Acked-by with that quote, his latest message that holds the words, checked", got and len(got) == 1 and got[0]["tag"] == "Acked-by" and got[0]["quote"] == "Ship it as it is" and got[0]["msg"] == uid(14) and got[0]["checked"] is True and got[0]["session"] == AGENT, (got, why))
    check("2 …counted as said-text, and the line names the message and how to give another tag", kinds(fx) == ["said-text"] and uid(14)[:8] in fx[0][1] and "Acked-by" in fx[0][1] and "list of objects" in fx[0][1], fx)
    got, why, fx = sess_gate("Ship it as it is,\n   then   close the loop")
    check("2 the words are found whitespace aside, in the one message that holds them", got and got[0]["msg"] == uid(13), (got, why))
    got, why, fx = sess_gate("\"I pasted it into the form\"")
    check("2 a JSON string holding text is text too", got and got[0]["quote"] == "I pasted it into the form" and got[0]["msg"] == uid(10), (got, why))
    got, why, fx = sess_gate("I pasted the thing typed by a tool")
    check("2 a message the fleet tool typed (the marker) is not his: the words are not found, refused", got is None and "no message of Oliver's own" in why and "said=[{tag" in why and fx == [], (got, why, fx))
    got, why, fx = sess_gate("a peer note: ship it")
    check("2 a message of peer origin is not his typed words: refused", got is None and "no message of Oliver's own" in why, (got, why))
    got, why, fx = sess_gate("this was never said by him")
    check("2 words no message of his holds are refused, and the refusal says how to pass the structured form", got is None and why.startswith("Refused: said: no message of Oliver's own") and "cut his sentences verbatim" in why, why)
    got, why, fx = sess_gate("Ship it as it is", sess=AWAY)
    check("2 a session whose transcript this box cannot read stores it unchecked, with no message, as the structured form does", got and got[0]["checked"] is False and got[0]["msg"] == "" and got[0]["tag"] == "Acked-by" and kinds(fx) == ["said-text"] and "unchecked" in fx[0][1], (got, why, fx))
    got, why, fx = sess_gate("[ok, acked-by it is")
    check("2 text that opens like JSON and is not is refused as before", got is None and "not valid JSON" in why and fx == [], why)
    got, why, fx = sess_gate([{"tag": "Acked-by", "quote": "Ship it as it is", "msg": uid(14)}])
    check("2 the structured form is as it was: checked, and no fix is told", got and got[0]["checked"] and got[0]["msg"] == uid(14) and fx == [], (got, why, fx))
    got, why, fx = sess_gate("")
    check("2 an empty said is as it was: nothing", got == [] and fx == [], (got, fx))
    PQ = getattr(SAID, "plain_quote", lambda s: None)
    check("2 plain_quote: text, a JSON string and nothing else", PQ("hello  there") == "hello  there" and PQ('"hi"') == "hi" and PQ("[a") == "" and PQ("{a") == "" and PQ("") == ""
          and PQ("123") == "" and PQ(["x"]) == "" and PQ(None) == "", None)
    wipe()
    item(10, next=AGENT_LINE); item(11)
    out = mw(10, said="Ship it as it is", next="home-agent: go on")
    text = out.content[0].text if not isinstance(out, ToolError) else str(out)
    check("2 through update: plain said lands as an Acked-by of his message, the reply says so once, and the old refusal is gone", not isinstance(out, ToolError) and [e["tag"] for e in mt(10).get("said", [])] == ["Acked-by"] and mt(10)["said"][0]["msg"] == uid(14) and mt(10)["said"][0]["checked"]
          and "(fixed for you: said was sent as text" in text and text.count("fixed for you") == 1 and "send it again" not in text, (text[-500:], mt(10).get("said")))
    rowsl = lines()
    rep = RR.build(RR.week_start(dt.date.today()), RR.tally(rowsl), RR.tally([]))
    check("2 the weekly report counts it", rowsl and rowsl[-1].get("fix") == ["said-text"] and "said-text 1" in rep, (rowsl, rep))
    wipe()

    # ---- 3. step="none": the way out the refusal names
    r, why, fx = run(12, next="home-agent: more")
    check("3 the refusal text names both ways out and no longer says what step='none' does for an item in his step", r is None and "dropped=[its number], or step='none'" in why and "releases an item" not in why and "was written by" in why, why)
    r, why, fx = run(13, next="home-agent: more", step="none")
    check("3 step='none', the way out that text names, now works: the write goes through and his step is dropped", r is not None and why == "" and his(13) == ["dropped"] and ("open", AGENT_LINE) in st(13), (why, st(13)))
    check("3 …it is counted as step-none-applied, the line says so, and the older no-op line (changed nothing) is not told", kinds(fx) == ["step-none-applied"] and "dropped" in fx[0][1] and "paste it into the form" in fx[0][1] and "changed nothing" not in json.dumps(fx), fx)
    check("3 …the item has no stored step or state to withdraw, and none is made", "step" not in mt(13) and mt(13).get("state") in (None, ""), mt(13))
    r, why, fx = run(14, next=f"{HIS}\nhome-agent: more", step="none")
    check("3 a his-line this very write adds is not on the checklist: step='none' leaves it refused, as the refusal said", r is None and "his step would sit hidden" in why and mt(14).get("needs") == ["home-agent"], (why, fx))
    r, why, fx = run(31, step="none")
    check("3 step='none' on an item that has no step of his is as before: nothing changes and the no-op line is told (step-none)", r is not None and kinds(fx) == ["step-none"] and "changed nothing" in fx[0][1], (why, fx))
    r, why, fx = run(15, step="none")
    check("3 step='none' alone (the guard not reached) is as before: no-op, his step stays open", r is not None and his(15) == ["open"] and kinds(fx) == ["step-none"], (why, st(15), fx))
    r, why, fx = run(16, next="home-agent: more", step="none", done=[1])
    check("3 step='none' beside a done of its own is as it was: the write's own mark stands", r is not None and his(16) == ["done"] and "step-none-applied" not in kinds(fx), (why, st(16), fx))
    item(110, next="Oliver: step A\nhome-agent: step B\nOliver: step C")
    r, why, fx = run(110, next="home-agent: more", step="none", dropped=[2])
    check("3 step='none' beside a dropped of its own for the agent's line between two steps of his: the write goes through, all three are dropped as written (the retry does not trip over step C)",
          r is not None and why == "" and [s for s, t in st(110)][:3] == ["dropped", "dropped", "dropped"] and kinds(fx) == ["step-none-applied"], (why, st(110), fx))
    check("3 …the line names the steps it dropped itself (A and C), not the one the write dropped", kinds(fx) == ["step-none-applied"] and "step A" in fx[0][1] and "step C" in fx[0][1] and "step B" not in fx[0][1], fx)
    item(111, next="Oliver: step A\nhome-agent: step B\nOliver: step C")
    r, why, fx = run(111, next="home-agent: more", step="none", done=[2])
    check("3 the same with a done of its own for the agent's line: the write's own mark stands and the steps of his are dropped", r is not None and [s for s, t in st(111)][:3] == ["dropped", "done", "dropped"], (why, st(111), fx))
    for i in (17, 18): item(i)
    wipe()
    out = mw(17, next="home-agent: more", step="none")
    text = out.content[0].text if not isinstance(out, ToolError) else str(out)
    check("3 through the middleware: the reply carries the line, once, with no invitation to send it again", "(fixed for you: step=\"none\" dropped" in text and text.count("fixed for you") == 1 and "send it again" not in text, text[-400:])
    rowsl = lines()
    rep = RR.build(RR.week_start(dt.date.today()), RR.tally(rowsl), RR.tally([]))
    check("3 the weekly report counts it", rowsl and rowsl[-1].get("fix") == ["step-none-applied"] and "step-none-applied 1" in rep, (rowsl, rep))
    wipe()

    # ---- 4. every id form the update tool accepts reaches the same item: the settle path reads the item the update read
    # A real board holds issue-numbered items (store/g/<n>.json, id g<n>); a writer sends g<n>, board#<n>, #<n> or the bare number. The first two groups above use the older letter-a items only.
    for k, form in enumerate(("g{n}", "board#{n}", "#{n}", "{n}", " Board#{n} ")):
        n = 9201 + k; ref = form.format(n=n); g = f"g{n}"
        item(g)
        r, why, fx = run(ref, **HAND)
        check(f"4 id sent as {ref!r}: his step first, needs cleared, item handed to an agent: the write goes through and his step is dropped", r is not None and his(g) == ["dropped"] and "his-step-settled" in kinds(fx), (why, st(g), fx))
        g2 = f"g{n + 10}"
        item(g2)
        r, why, fx = run(form.format(n=n + 10), next="home-agent: more", step="none")
        check(f"4 id sent as {ref!r}: step='none' drops his step, as the refusal text says", r is not None and his(g2) == ["dropped"] and "step-none-applied" in kinds(fx), (why, st(g2), fx))
    item("g9230")
    r, why, fx = run("board" + chr(35) + "9230", said=[{"tag": "Acked-by", "quote": "I pasted it into the form", "msg": uid(10)}], **HAND)
    check("4 id sent as board#<n> with a checked Acked-by: his step is marked done", r is not None and his("g9230") == ["done"] and "marked done" in fx[0][1], (why, st("g9230"), fx))

    # ---- 5. done or dropped is decided by what the write stores as said, never by the argument as sent
    def said_of(i): return mt(i).get("said") or []
    for k, (label, v) in enumerate((("null", "null"), ("an empty list", []), ("[ ]", "[ ]"), ("[\\n]", "[\n]"), ("an empty text", ""))):
        i = 40 + k; item(i)
        r, why, fx = run(i, said=v, **HAND)
        check(f"5 said={label}: no word of his is stored, so his step is dropped and the line says so (never 'on record')", r is not None and his(i) == ["dropped"] and said_of(i) == [] and kinds(fx) == ["his-step-settled"]
              and "stores no said" in fx[0][1] and "checked Acked-by" not in fx[0][1] and "on record" not in fx[0][1], (why, st(i), said_of(i), fx))
    item(46)
    tp = T / f"transcripts/-home-x/{AGENT}.jsonl"; hold = tp.with_suffix(".away")
    tp.rename(hold)
    try: r, why, fx = run(46, said="I never typed this", **HAND)
    finally: hold.rename(tp)
    check("5 plain-text said whose transcript cannot be read here is stored unchecked: his step is dropped, and the line says the Acked-by is unchecked", r is not None and his(46) == ["dropped"]
          and [(e["tag"], e["checked"]) for e in said_of(46)] == [("Acked-by", False)] and sorted(kinds(fx)) == ["his-step-settled", "said-text"]
          and "unchecked" in dict(fx)["his-step-settled"] and "checked Acked-by of his is stored" not in dict(fx)["his-step-settled"], (why, st(46), said_of(46), fx))
    item(47)
    r, why, fx = run(47, said=[{"tag": "Reported-by", "quote": "Ship it as it is", "msg": uid(14)}], **HAND)
    check("5 a checked Reported-by (about nothing the step says) is no proof that he did it: dropped, and the line names the tag", r is not None and his(47) == ["dropped"] and [(e["tag"], e["checked"]) for e in said_of(47)] == [("Reported-by", True)]
          and "Reported-by" in fx[0][1] and "checked Acked-by of his is stored" not in fx[0][1], (why, st(47), said_of(47), fx))
    item(48)
    r, why, fx = run(48, said="Ship it as it is", **HAND)
    check("5 plain-text said that finds his message is a checked Acked-by: his step is marked done", r is not None and his(48) == ["done"] and [(e["tag"], e["checked"]) for e in said_of(48)] == [("Acked-by", True)]
          and sorted(kinds(fx)) == ["his-step-settled", "said-text"] and "marked done" in dict(fx)["his-step-settled"], (why, st(48), said_of(48), fx))
    check("5 acked(): a checked Acked-by counts; unchecked, another tag, an acted Done-by and nothing do not",
          SS.acked([{"tag": "Acked-by", "checked": True}]) is True and SS.acked([{"tag": "Acked-by", "checked": False}]) is False and SS.acked([{"tag": "Suggested-by", "checked": True}]) is False
          and SS.acked([{"tag": "Done-by", "checked": True, "kind": "acted"}]) is False and SS.acked([{"tag": "Acked-by", "checked": True, "kind": "acted"}]) is False and SS.acked([]) is False and SS.acked(None) is False, None)

    # ---- 6. step='none' on an item that stores a step: the retry keeps step='none' (the refusal text names it), so the stored step and state go with the line
    item(50, needs=[], state="your-step", step="paste it into the form")
    r, why, fx = run(50, step="none", needs="none", mover="home-agent")
    check("6 step='none' with needs cleared and a mover on a your-step item: the write goes through (it was refused twice), his step dropped and the stored state and step gone", r is not None and his(50) == ["dropped"]
          and mt(50).get("state") != "your-step" and "step" not in mt(50) and kinds(fx) == ["step-none-applied"], (why, st(50), mt(50), fx))
    item(51)
    r, why, fx = run(51, step="none", needs="none", mover="home-agent")
    check("6 the same write on an item with no stored step: dropped, told as applied and not as a no-op", r is not None and his(51) == ["dropped"] and kinds(fx) == ["step-none-applied"], (why, st(51), fx))

    # ---- 7. the branches of step_settle that the writes above cannot tell apart, called as they are

    def refusal(line=HIS, gid="a1", said=()):
        e = gates.HisStepRefusal("refused"); e.line, e.gid, e.said = line, gid, tuple(said); return e
    item(60)
    plan = SS.settle(refusal(gid="a60"), dict(HAND))
    check("7 settle: the control, a refusal of his step on a checklist line gives the write again with the step dropped", plan is not None and plan[0]["dropped"] == [1] and plan[1] == "his-step-settled", plan)
    check("7 settle: a line that is not on the checklist gives nothing (it never falls back to the first step)", SS.settle(refusal(line="Oliver: a line the write adds", gid="a60"), dict(HAND)) is None, None)
    check("7 settle: a refusal that names no item gives nothing", SS.settle(refusal(gid=""), dict(HAND)) is None, None)
    check("7 settle: a write that carries its own done or dropped marks stays as it was", SS.settle(refusal(gid="a60"), {**HAND, "dropped": [2]}) is None and SS.settle(refusal(gid="a60"), {**HAND, "done": [2]}) is None, None)
    plan = SS.settle(refusal(gid="a60"), {"step": "none", "dropped": [3], "next": "home-agent: x"})
    check("7 settle on the step='none' path merges its marks with the dropped step and drops step (no stored step)", plan is not None and plan[0]["dropped"] == [3, 1] and "step" not in plan[0] and plan[1] == "step-none-applied", plan)
    item(61, needs=[], state="your-step", step="x")
    plan = SS.settle(refusal(gid="a61"), {"step": "none", "next": "home-agent: x"})
    check("7 settle on the step='none' path keeps step='none' where the item stores a step", plan is not None and plan[0].get("step") == "none" and plan[0]["dropped"] == [1], plan)
    item(62, status="completed")
    check("7 settle: a closed item gives nothing", SS.settle(refusal(gid="a62"), dict(HAND)) is None, None)
    item(63, steps=[{"text": HIS, "status": "done", "by": "home-here", "at": now - 7200}, {"text": HIS, "status": "open"}, {"text": AGENT_LINE, "status": "open"}], next=f"{HIS}\n{AGENT_LINE}")
    plan = SS.settle(refusal(gid="a63"), dict(HAND))
    check("7 settle: the position is that of the open step", plan is not None and plan[0]["dropped"] == [2], plan)
    r, why, fx = run(63, **HAND)
    check("7 a done step with the same text earlier on the checklist is left as it is: the open one is the one dropped", r is not None and his(63) == ["done", "dropped"], (why, st(63), fx))
    item(66, next=f"{HIS}\n{AGENT_LINE}\nhome-agent: third")
    r, why, fx = run(66, step="none", needs="none", dropped=[3])
    check("7 step='none' beside a dropped of its own: both marks stand (merged, not overwritten)", r is not None and [s for s, t in st(66)] == ["dropped", "open", "dropped"], (why, st(66), fx))
    item(64); item(65)
    r, why, fx = run(64, next="home-agent: go on", needs="clear")
    check("7 needs='clear' reads as clearing needs", r is not None and his(64) == ["dropped"] and "his-step-settled" in kinds(fx), (why, st(64), fx))
    r, why, fx = run(65, next="home-agent: go on", step="-")
    check("7 step='-' reads as step='none'", r is not None and his(65) == ["dropped"] and "step-none-applied" in kinds(fx), (why, st(65), fx))
    check("7 the no-value words: needs '-' and 'clear' clear needs; a mover or agent of '-', 'clear' or 'none' hands the item to nobody",
          SS.clears_needs({"needs": "-"}) and SS.clears_needs({"needs": "clear"}) and SS.clears_needs({"needs": "none"}) and not SS.clears_needs({"needs": "home-agent"})
          and not SS.hands_to_agent({"mover": "-"}) and not SS.hands_to_agent({"mover": "clear"}) and not SS.hands_to_agent({"agent": "none"}) and SS.hands_to_agent({"mover": "home-agent"}), None)
    _real = SAID.find_by_quote
    def _unreadable(*a, **k): raise PermissionError(13, "unreadable")
    _real_entry = SAID.find_entry
    SAID.find_by_quote = SAID.find_entry = _unreadable       # the file is found and cannot be read (a chmod 0 file reads fine for a test run as root, so it is the read that fails here)
    try: got, why, fx = sess_gate("Ship it as it is")
    finally: SAID.find_by_quote, SAID.find_entry = _real, _real_entry
    check("7 a transcript that is there but cannot be read stores the plain said unchecked, with no message, and says so", got and got[0]["checked"] is False and got[0]["msg"] == "" and kinds(fx) == ["said-text"] and "unchecked" in fx[0][1], (got, why, fx))
    def _unfix_detail():
        t = CL.begin(); CL.fixed("step-none", "n", fields=["x"]); CL.unfix("step-none"); CL.fixed("wake", "w", fields=["wake"]); fixes, detail = CL.end_detail(t); return fixes, detail
    check("7 call_log.unfix also takes back the detail the fix left", _unfix_detail() == ([("wake", "w")], {"wake": {"fields": ["wake"]}}), _unfix_detail())
    check("7 plain_quote: a JSON string holding spaces is trimmed", SAID.plain_quote('"  hi  "') == "hi", None)

    # ---- 8. done only for his only open step; with several, every step of his that leads next is dropped and his words stay stored
    SECOND = "Oliver: a second thing for the form"
    def ol(i): return [s for s, t in st(i) if t.startswith("Oliver:")]      # the statuses of his lines, in order
    ACK = [{"tag": "Acked-by", "quote": "Ship it as it is", "msg": uid(14)}]
    item(80)
    r, why, fx = run(80, said=[{"tag": "Acked-by", "quote": "pick option B please", "msg": uid(16)}], **HAND)
    check("8 one step of his open, a checked Acked-by about something else: still marked done (the accepted trade-off: the only open step is the one it can be about)", r is not None and his(80) == ["done"] and "only open step" in fx[0][1], (why, st(80), fx))
    item(81, next=f"{HIS}\n{SECOND}\n{AGENT_LINE}")
    r, why, fx = run(81, said=ACK, **HAND)
    check("8 two steps of his lead next and a checked Acked-by is stored: both are dropped, none is marked done, the line names both and says his words are stored on the item",
          r is not None and ol(81) == ["dropped", "dropped"] and kinds(fx) == ["his-step-settled"] and "paste it into the form" in fx[0][1] and "a second thing" in fx[0][1] and "2 open steps" in fx[0][1]
          and "stored on the item" in fx[0][1] and "marked done" not in fx[0][1] and [e["checked"] for e in said_of(81)] == [True], (why, st(81), fx))
    item(82, next=f"{HIS}\n{SECOND}\n{AGENT_LINE}")
    r, why, fx = run(82, **HAND)
    check("8 two steps of his and no said: both dropped, and the line says no said is stored", r is not None and ol(82) == ["dropped", "dropped"] and "stores no said" in fx[0][1] and "stored on the item" not in fx[0][1], (why, st(82), fx))
    item(83, next=f"{HIS}\n{AGENT_LINE}\n{SECOND}")
    r, why, fx = run(83, said=ACK, **HAND)
    check("8 a second step of his after the agent line counts: his step is dropped, not done, and the later one stays open", r is not None and ol(83) == ["dropped", "open"] and "marked done" not in fx[0][1], (why, st(83), fx))
    item(84, next=f"{HIS}\n{SECOND}\n{AGENT_LINE}")
    r, why, fx = run(84, next="home-agent: more", step="none")
    check("8 step='none' with two steps of his leading next: both dropped in the one retry (the refusal names it as a way out)", r is not None and ol(84) == ["dropped", "dropped"] and kinds(fx) == ["step-none-applied"] and "a second thing" in fx[0][1], (why, st(84), fx))
    item(85, next=f"{HIS}\n{SECOND}\n{AGENT_LINE}")
    r, why, fx = run(85, done=[1], said=ACK, **HAND)
    check("8 a write that names a step itself (done=[1]) is as it was: his second step is first, refused, nothing settled", r is None and "his step would sit hidden" in why and fx == [] and [s for s, t in st(85)] == ["open", "open", "open"], (why, st(85), fx))
    item(86, steps=[{"text": "Oliver: an earlier thing", "status": "done", "by": "home-here", "at": now - 7200}, {"text": HIS, "status": "open"}, {"text": AGENT_LINE, "status": "open"}], next=f"{HIS}\n{AGENT_LINE}")
    r, why, fx = run(86, said=ACK, **HAND)
    check("8 a done step of his earlier on the checklist does not count: with one open step of his it is marked done", r is not None and his(86) == ["done"], (why, st(86), fx))

    # ---- 9. the hand-off shapes, each alone, and a stored step without the your-step state and the reverse
    item(90)
    r, why, fx = run(90, clear_needs=True, mover="home-agent")
    check("9 clear_needs=true with a mover hands the item on: his step is settled", r is not None and his(90) == ["dropped"] and "his-step-settled" in kinds(fx), (why, st(90), fx))
    item(91)
    r, why, fx = run(91, needs="none", agent="home-agent")
    check("9 agent= alone (needs cleared) hands the item on: his step is settled", r is not None and his(91) == ["dropped"] and "his-step-settled" in kinds(fx), (why, st(91), fx))
    item(92)
    r, why, fx = run(92, needs="none", mover="home-agent")
    check("9 mover= alone (needs cleared) hands the item on: his step is settled", r is not None and his(92) == ["dropped"] and "his-step-settled" in kinds(fx), (why, st(92), fx))
    check("9 the hand-off and clearing tests: agent, the waiting mover, the clear_needs flag and an empty needs list each count by themselves",
          SS.hands_to_agent({"agent": "home-agent"}) and SS.hands_to_agent({"mover": "home-agent"}) and SS.clears_needs({"clear_needs": True}) and SS.clears_needs({"needs": []})
          and not SS.clears_needs({"clear_needs": True, "needs": ["home-agent"]}) and not SS.clears_needs({}) and not SS.hands_to_agent({}), None)
    item(94, needs=[], step="paste it into the form")
    r, why, fx = run(94, step="none", needs="none", mover="home-agent")
    check("9 a stored step without the your-step state is withdrawn with step='none' in one call", r is not None and his(94) == ["dropped"] and "step" not in mt(94) and kinds(fx) == ["step-none-applied"], (why, st(94), mt(94), fx))
    item(95, needs=[], state="your-step")
    r, why, fx = run(95, step="none", needs="none", mover="home-agent")
    check("9 the your-step state without a stored step is withdrawn with step='none' in one call", r is not None and his(95) == ["dropped"] and mt(95).get("state") != "your-step" and kinds(fx) == ["step-none-applied"], (why, st(95), mt(95), fx))
    item(97, needs=[], step="paste it into the form"); item(98, needs=[], state="your-step"); item(96)
    plan94 = SS.settle(refusal(gid="a97"), {"step": "none", "next": "home-agent: x"}); plan95 = SS.settle(refusal(gid="a98"), {"step": "none", "next": "home-agent: x"})
    plan96 = SS.settle(refusal(gid="a96"), {"step": "none", "next": "home-agent: x"})
    check("9 settle keeps step='none' for a stored step alone and for the state alone, and drops it for neither", plan94 is not None and plan94[0].get("step") == "none" and plan95 is not None and plan95[0].get("step") == "none" and plan96 is not None and "step" not in plan96[0], (plan94, plan95, plan96))

    # ---- 10. a mistyped opener hands the item to no one; the quote search reads a line that spells a word in \\u escapes; the doc says the quote is not compared
    item(120)
    r, why, fx = run(120, next="home-agnet: go on with the build", needs="none")
    check("10 his step first and a next line that opens with a name no session has (a mistyped one): refused as before, his step open, nothing settled", r is None and "his step would sit hidden" in why and his(120) == ["open"] and mt(120).get("needs") == ["home-agent"] and fx == [], (why, st(120), fx))
    item(121)
    r, why, fx = run(121, next="home-agent: go on with the build", needs="none")
    check("10 …the same write with the name of a real session settles", r is not None and his(121) == ["dropped"] and kinds(fx) == ["his-step-settled"], (why, st(121), fx))
    item(122)
    r, why, fx = run(122, next="Reminder: go on with the build", needs="none")
    check("10 …an opener that is no session at all (a word and a colon) is refused too", r is None and "his step would sit hidden" in why and his(122) == ["open"] and fx == [], (why, st(122), fx))
    asked = []
    class _Ctx:
        def mover_problem(self, who, project): asked.append((who, project)); return ""
    _real_ctx = SS._mg.Ctx; SS._mg.Ctx = _Ctx
    try: plan = SS.settle(refusal(gid="a60"), {"next": "home-agent: go on", "needs": "none"})
    finally: SS._mg.Ctx = _real_ctx
    check("10 the opener is judged by the mover guard against the project of the item the refusal names", asked == [("home-agent", "projects/alpha")] and plan is not None, (asked, plan))
    check("10 hands_to_agent: a mistyped opener hands nothing on, a real one does, and the mover and agent forms are as before", not SS.hands_to_agent({"next": "home-agnet: go on"}) and SS.hands_to_agent({"next": "home-agent: go on"}) and SS.hands_to_agent({"mover": "home-agnet"}), None)

    def jl(*rows): return "".join(json.dumps(r) + "\n" for r in rows)
    esc = lambda row, *words: "".join(json.dumps(row).replace(w, "\\u%04x" % ord(w[0]) + w[1:]) for w in words) + "\n"
    tp = T / "probe-said.jsonl"
    tp.write_text(esc(u(30, "Zephyrine Quokka go"), "Zephyrine"), encoding="utf-8")
    check("10 find_by_quote: a message whose longest word is spelled with a \\u escape in the raw line is found by its plain quote", SAID.find_by_quote(tp, "Zephyrine Quokka go") == uid(30), SAID.find_by_quote(tp, "Zephyrine Quokka go"))
    line_a = json.dumps(u(31, "Quasar Nebula is the plan")) + "\n"
    line_b = json.dumps(u(32, "Quasar Nebula is the plan")).replace("Quasar", "\\u0051uasar").replace("Nebula", "\\u004eebula") + "\n"
    tp.write_text(line_a + line_b, encoding="utf-8")
    check("10 find_by_quote: an older plain message and a later one spelled with escapes: the quote is attributed to the later one", SAID.find_by_quote(tp, "Quasar Nebula is the plan") == uid(32), SAID.find_by_quote(tp, "Quasar Nebula is the plan"))
    tp.write_text(line_a, encoding="utf-8")
    check("10 find_by_quote: a line with no escape and without the word is still skipped, and the plain one is found", SAID.find_by_quote(tp, "Quasar Nebula is the plan") == uid(31) and SAID.find_by_quote(tp, "Zephyrine Quokka go") == "", None)
    tp.unlink()
    doc = (pathlib.Path(STACK) / "docs/item-model.md").read_text(encoding="utf-8")
    check("10 the doc and the module say the server does not compare the quote with the step's words, and that it is the accepted trade-off", all("does not compare the quote with the step's words" in t and "accepted trade-off" in t for t in (doc, (pathlib.Path(STACK) / "stackshot/service/step_settle.py").read_text(encoding="utf-8"))), None)

    # ---- the plumbing
    def _unfix_probe():
        t = CL.begin(); CL.fixed("wake", "w"); CL.fixed("step-none", "n"); got = CL.unfix("step-none"); left = CL.end(t); return got, left
    check("call_log.unfix takes back a noted fix and gives its line, and leaves the others", getattr(CL, "unfix", None) is not None and _unfix_probe() == ("n", [("wake", "w")]) and CL.unfix("wake") == "", None)
    check("the new kinds invite no resend in the reply line", all(k in CL.NO_RESEND for k in ("his-step-settled", "step-none-applied", "said-text")) and "send it again" not in CL.reply_note([("said-text", "x")]), CL.NO_RESEND)

    return ran, fails


# ================================================================ part list_repair
def part_list_repair():
    tmp, T = _setup("listrepairtest-", dirs=("store/a", "fleet/a", "brain/projects", "brain/infra"))
    NAMES, U, page = _world(T, "10")
    check, fails, ran = _checker(700)
    page("projects/example.md", "type: project\ntitle: Stackshot\ndisplay-name: falcon\nagents:\n  falcon-main: builds it\nstatus: active")
    page("projects/other.md", "type: project\ntitle: Other\ndisplay-name: home-other\nstatus: active")
    sys.path.insert(0, STACK); logging.disable(logging.INFO)

    from stackshot.projects import pages as p
    p.cmd_registry(quiet=True)
    from stackshot.web import server; from stackshot.web.tools import anchors as _wt_anchors; from stackshot.web.tools import route as _wt_route; from stackshot.model import ids as _model_ids; from stackshot.service import question as question_svc
    from stackshot.web.tools import notes as _notes_tool
    from stackshot.service import wait_gates as wait_gates_svc
    from stackshot.service import update as _update_svc
    from stackshot.service import store as _service_store
    from stackshot.core import config as _cfg
    from stackshot.core import call_log as _CL
    from stackshot.core import instance as _core_instance
    from stackshot.web import render as _rmod
    from fastmcp.exceptions import ToolError
    from stackshot.web import publish as _web_publish
    from stackshot.model import field_gates as _fg
    from stackshot.service import checks as checks_svc
    from stackshot.service import wakes as wakes_svc
    from stackshot.web.tools import complete as _wt_complete
    from stackshot.web.tools import create as _wt_create
    from stackshot.service import telling
    from stackshot.service import writes
    _cfg.CFG.setdefault("model", {})["guards"] = False      # fixture owners the fleet does not know; the write guards have their own suite
    _web_publish._publish = _wt_anchors._publish = _wt_route._publish = lambda: None

    MAIN = "falcon-main"
    STK = "projects/example"
    def goaled(desc):
        """the goal gate reads the first bullet; these tests are about the other limits, so a first bullet that is not a Goal bullet gets the label (a text that is no bullet is left to the form gate)"""
        return re.sub(r"^(-[ \t]+)(?!Goal:)", r"\1Goal: ", desc, count=1)
    def create(desc="- Goal: A thing\n- It lives here\n- Done when done", **kw):
        desc = goaled(desc)
        if not kw.get("next") and "ask" not in kw:
            kw["next"] = f"{MAIN}: carry on"          # an open item has an open step (N6): a create with no next of its own gets a named one
        r = _wt_create.stackshot_create(subject=kw.pop("subject", "[home] a thing"), description=desc, project=STK, owner=MAIN, **kw)
        return r, _model_ids._norm_id(r.split()[1])
    def refused(name, f, *want):
        try:
            out = f(); check(name, False, out)
        except ToolError as e:
            check(name, all(w in str(e) for w in want), str(e))
    def passes(name, f):
        try:
            f(); check(name, True)
        except ToolError as e:
            check(name, False, str(e))

    from stackshot.model import list_repair as _lr
    from stackshot.model import step_split as _ss
    LINE = "- Goal: ok\n- It lives here"


    def with_fixes(f):
        tok = _CL.begin()
        try:
            out = f()
        except BaseException:
            _CL.end(tok)
            raise
        return out, _CL.end(tok)


    def rep(t, cap=8): return _lr.repair(t, cap)[0]


    # ---- 1. the pure repair
    check("1 a numbered run on a bullet line is put on lines of its own, the lead-in a bullet, each item with its number", rep("- Do: 1) open it 2) read it 3) close it") == "- Do:\n- 1) open it\n- 2) read it\n- 3) close it")
    check("1 …with a dash before the run, and with no lead-in", rep("- - 1) a 2) b") == "- 1) a\n- 2) b" and rep("- 1) a 2) b") == "- 1) a\n- 2) b")
    check("1 …the last item keeps what follows it, an indent stays on every line", rep("  - Steps. 1) a. 2) b. Then rest.") == "  - Steps.\n  - 1) a.\n  - 2) b. Then rest.")
    check("1 a doubled bullet mark is made one, however many", rep("- - x\n- - - y\n-  - z") == "- x\n- y\n- z")
    check("1 …and the counts are told", _lr.repair("- - x\n- 1) a 2) b", 8) == ("- x\n- 1) a\n- 2) b", 1, 1))
    CLEAN = ["- Goal: ok\n- It lives here\n  - sub one\n  - sub two", "- Pick plan 1) basic or 2) pro", "- Version 1. then 2. later", "- Use `1) a 2) b` as is", "- See [1) a 2) b](http://x.y/z)",
             "- Goal: ok\n```\n- - x\n- 1) a 2) b\n```", "> - - quoted 1) a 2) b", "- - -", "- 1) only one", "- Later 2) a 3) b", "- Do: 1) a 2) ", "", "- a - b\n- --flag", "- 1) a\n- 2) b"]
    check("1 clean text and look-alikes come back as the same string, byte for byte", all(rep(t) is t or rep(t) == t for t in CLEAN) and all(_lr.repair(t, 8) == (t, 0, 0) for t in CLEAN), [t for t in CLEAN if rep(t) != t])
    check("1 a split that would pass the line cap is not made, the doubled mark is still dropped", _lr.repair("- - Do: 1) a 2) b 3) c", 3) == ("- Do: 1) a 2) b 3) c", 1, 0), _lr.repair("- - Do: 1) a 2) b 3) c", 3))
    check("1 repairing the repaired text changes nothing", rep(rep("- - Do: 1) a 2) b")) == rep("- - Do: 1) a 2) b"))

    # ---- 2. a step with a dash before 1)
    STEP = "1) open the board page and read the whole item through 2) write the answer on the item in plain words 3) tick the step done and tell the owner"
    got = _ss.split_step("- " + STEP, 200); plain = _ss.split_step(STEP, 200)
    check("2 a step with a dash before `1)` is split into one line per item, as one with no dash is", got is not None and got == plain and len(got[1]) == 3, got)
    check("2 a dash before a sentence is no list, and a dash after a word is none", _ss.split_step("- open the board page and read the whole item through then write the answer on the item in plain words 1) tick it", 200) is None)

    # ---- 3. writes
    def create(desc, **kw):
        r = _wt_create.stackshot_create(subject="[home] a thing", description=desc, project=STK, owner=MAIN, next=f"{MAIN}: carry on", **kw)
        return r, _model_ids._norm_id(r.split()[1])
    def stored(g): return _service_store._load(g)["description"]
    r, fx = with_fixes(lambda: create("- Goal: ok\n- - Background: 1) the old way 2) the new way 3) the switch"))
    check("3 create: a doubled mark and a numbered run are stored repaired", stored(r[1]) == "- Goal: ok\n- Background:\n- 1) the old way\n- 2) the new way\n- 3) the switch", stored(r[1]))
    check("3 …counted once as list-shape, told with the words kept", [k for k, _ in fx] == ["list-shape"] and "no word changed" in fx[0][1] and "doubled bullet mark" in fx[0][1] and "numbered run" in fx[0][1], fx)
    r, fx = with_fixes(lambda: create(LINE))
    check("3 create: a clean description is stored as sent and says nothing", stored(r[1]) == LINE and fx == [], (stored(r[1]), fx))
    g = r[1]
    _, fx = with_fixes(lambda: _update_svc._update(g, description="- Goal: ok\n- - Why: 1) a 2) b", sender=MAIN))
    check("3 update: the same repair on an update, told", stored(g) == "- Goal: ok\n- Why:\n- 1) a\n- 2) b" and [k for k, _ in fx] == ["list-shape"], (stored(g), fx))
    _, fx = with_fixes(lambda: _update_svc._update(g, description=stored(g), sender=MAIN))
    check("3 update: the stored text sent back says nothing and changes nothing", fx == [] and stored(g) == "- Goal: ok\n- Why:\n- 1) a\n- 2) b", (stored(g), fx))
    _, fx = with_fixes(lambda: _update_svc._update(g, description="- Goal: ok\n- Why:\n- 1) a\n- 2) b", sender=MAIN))
    check("3 update: a clean list is not touched", fx == [] and stored(g) == "- Goal: ok\n- Why:\n- 1) a\n- 2) b")
    g2 = create(LINE)[1]
    _, fx = with_fixes(lambda: _wt_complete.stackshot_complete(g2, outcome="done", reason="finished", outcome_text="- - Result: 1) built 2) tested", sender=MAIN))
    check("3 close: the outcome text is repaired the same way", _service_store._load(g2)["metadata"].get("outcome_text") == "- Result:\n- 1) built\n- 2) tested" and "list-shape" in [k for k, _ in fx], (_service_store._load(g2)["metadata"].get("outcome_text"), fx))

    return ran, fails


# ================================================================ part linkless_step_note
def part_linkless_step_note():
    tmp, T = _setup("fivefixestest-", person=True, keywords=True)
    NAMES, U, page = _world(T, "100")
    check, fails, ran = _checker(900)
    page("projects/example.md", "type: project\ntitle: Stackshot\ndisplay-name: falcon\nagents:\n  falcon-main: builds it\nstatus: active")
    sys.path.insert(0, STACK); logging.disable(logging.INFO)
    from stackshot.projects import pages as p
    p.cmd_registry(quiet=True)
    from stackshot.web import server; from stackshot.web.tools import anchors as _wt_anchors; from stackshot.web.tools import route as _wt_route
    from stackshot.service import update as _update_svc
    from stackshot.service import store as _service_store
    from stackshot.service import gates as G
    from stackshot.core import config as _cfg
    from stackshot.core import call_log as CL
    from stackshot.tools import refusal_report as RR
    from stackshot.web import middleware as _wmw
    from stackshot.web import publish as _web_publish
    from stackshot.web import page_debts as _web_page_debts
    from stackshot.model import ids as _model_ids
    from stackshot.model import bullet_text as BT
    from stackshot.model import field_gates as _fg
    from stackshot.model import steps as S
    from stackshot.model import work as WK
    from stackshot.waits import waiting as W
    from stackshot.web.tools import create as _wt_create
    from stackshot.web.tools import update as _wt_update
    from stackshot.web.tools import notes as _wt_notes
    from fastmcp.exceptions import ToolError
    _cfg.CFG.setdefault("model", {})["guards"] = False      # fixture owners the fleet does not know; the write guards have their own suite
    _web_publish._publish = _wt_anchors._publish = _wt_route._publish = lambda: None
    _web_page_debts._owing_note = lambda debtor: ""

    MAIN = "falcon-main"; OTHER = "home-other"; STK = "projects/example"
    DESC = "- Goal: A thing\n- It lives here\n- Done when done"
    SUBJ_MAX = int(_cfg.CFG["subject"]["max_length"]); assert SUBJ_MAX == 80, SUBJ_MAX
    NOW = time.time()
    def item(i, next_="falcon-main: build it\nfalcon-main: test it", subject="[home] a thing", desc=DESC, **meta):
        (T / f"store/a/{i}.json").write_text(json.dumps({"id": str(i), "subject": subject, "description": desc, "status": "open", "updated": NOW - 3600, "state_updated": NOW - 3600, "confirmed": NOW - 3600,
                                                         "metadata": {"owner": U[MAIN], "project": STK, "needs": [MAIN], "next": next_, **meta}}))

    def digits(i): return re.sub(r"\D", "", str(i))
    def rd(i):
        """a seeded item by its number, or a created one by the gid its reply names"""
        if i == "" or i is None:
            return {"subject": "", "description": "", "metadata": {}}          # a refused create has no gid: the check that reads it then fails with its message, no crash
        return _service_store._load(i) if isinstance(i, str) and not i.isdigit() else json.loads((T / f"store/a/{i}.json").read_text())
    def mt(i): return rd(i)["metadata"]
    def fx(fn):
        """(the result or the ToolError, [(kind, note)] the call made)"""
        tok = CL.begin()
        try: res = fn()
        except ToolError as e: res = e
        finally: made = CL.end(tok)
        return res, made
    kinds = lambda made: [k for k, _ in made]
    def upd(i, **kw): return fx(lambda: _wt_update.stackshot_update(f"a{i}", sender=kw.pop("sender", MAIN), **kw))          # a session's write
    def script(i, **kw): return fx(lambda: _update_svc._update(f"a{i}", sender=MAIN, **kw))                                  # a script's write (not the tool's own call)
    def create(subject="[home] a thing", desc=DESC, **kw):
        kw.setdefault("next", f"{MAIN}: carry on")
        return fx(lambda: _wt_create.stackshot_create(subject=subject, description=desc, project=STK, owner=MAIN, **kw))
    def gid_of(res): return _model_ids._norm_id(res.split()[1]) if isinstance(res, str) else ""
    from stackshot.core import members as _own_members
    OWN = _own_members.first_name()
    NOTE = "holds no link"
    def noted(res): return isinstance(res, str) and NOTE in res
    def seed(i): item(i, next_=f"{MAIN}: build it")

    # ---------------------------------------------------------------- 1 a link in the step: no note
    for n, text in ((1, "Open [the mockup](https://example.com/m/1) and tell me if the header reads right"), (2, "Open https://example.com/m/2 and check the header above the fold"),
                    (3, "Check the link above: [mockup](https://example.com/m/3)")):
        seed(n); res, made = upd(n, step=text)
        check(f"1.{n} a step with a link: no note, the write went through", isinstance(res, str) and "updated" in res and not noted(res), res)

    # ---------------------------------------------------------------- 2 the link is pointed at, not given
    for n, text in ((4, "Open the mockup at the link above and tell me if the header reads right"), (5, "Check the mockup I sent earlier"), (6, "Try the page in an earlier message and say what is off")):
        seed(n); res, made = upd(n, step=text)
        check(f"2.{n} update step={text[:30]!r}: the note, and the write went through", noted(res) and "put the link in the step itself" in res and mt(n).get("step"), res)
    seed(7); res, made = upd(7, next=f"{MAIN}: build it\n{OWN}: open the page from the link above and check it")
    check("2.7 update next: a line of the owner's that points back: the note", noted(res), res)
    res, made = create(next=f"{MAIN}: carry on\n{OWN}: open the mockup from the link above")
    check("2.8 create: the same line of next: the note, the item made", noted(res) and "created" in res, res)
    res, made = create(next=f"{MAIN}: carry on\n{OWN}: open [the mockup](https://example.com/m/9) and check it")
    check("2.9 create: a link on the owner's line: no note", isinstance(res, str) and "created" in res and not noted(res), res)

    # ---------------------------------------------------------------- 3 another language, by the configured words
    seed(8); res, made = upd(8, step="上のリンクを開いてください")
    check("3.1 a step in another language (open cue + point-back words, no link): the note", noted(res), res)
    seed(9); res, made = upd(9, step="[目標](https://example.com/m/10) を開いてください")
    check("3.2 …the same with a link: no note", isinstance(res, str) and "updated" in res and not noted(res), res)
    cues_were = dict(_cfg.CFG.get("keywords", {}).get("server", {}))
    _cfg.CFG["keywords"]["server"] = {"command_cues": [], "open_cues": [], "back_refs": []}
    seed(10); res, made = upd(10, step="上のリンクを開いてください")
    check("3.3 with no configured words the other language draws no note", not noted(res), res)
    _cfg.CFG["keywords"]["server"] = cues_were

    # ---------------------------------------------------------------- 4 nothing asked, nothing noted
    for n, text in ((11, "Decide which of the two headers you prefer"), (12, "Reply to the link checker's email"), (13, "Open the mockup and tell me what is off")):
        seed(n); res, made = upd(n, step=text)
        check(f"4.{n} {text[:34]!r}: no note", isinstance(res, str) and "updated" in res and not noted(res), res)
    seed(14); res, made = upd(14, next=f"{MAIN}: build it\n{MAIN}: send the link above to the reviewer and check it landed")
    check("4.14 a session's own line that says 'the link above': no note", not noted(res), res)
    check("4.15 the helper, called with nothing: no note", _wt_notes._linkless_open_note() == "" and _wt_notes._linkless_open_note("", "") == "")

    return ran, fails

PARTS = {"five_fixes": (part_five_fixes, "five fixes"), "fix_and_tell_more": (part_fix_and_tell_more, "fix_and_tell_more"), "list_repair": (part_list_repair, "list_repair"), "linkless_step_note": (part_linkless_step_note, "linkless step note")}


def _run_part(name):
    fn, label = PARTS[name]; code = 1
    try:
        ran, fails = fn()
        print(("ok" if not fails else "FAILED") + f": {label} scenario, {len(ran)} checks" + (f", {len(fails)} failed" if fails else "")); sys.stdout.flush()
        code = 1 if fails else 0
    finally:      # the folder goes whatever happened (a failing check, an exception); _scratch removes it at exit as well
        for d in _made: shutil.rmtree(d, ignore_errors=True)
    os._exit(code)      # as the suites always ended: nothing a thread of the part left behind holds the process


def _run_all():
    total = 0; failed = []
    for name in PARTS:
        r = subprocess.run([sys.executable, os.path.abspath(__file__), "--part", name], capture_output=True, text=True, timeout=1500)
        sys.stdout.write(r.stdout); sys.stdout.flush(); sys.stderr.write(r.stderr); sys.stderr.flush()
        m = re.search(r"^(ok|FAILED): .*? scenario, (\d+) checks", r.stdout, re.M)
        if m: total += int(m.group(2))
        if r.returncode != 0 or not m or m.group(1) != "ok":
            failed.append(name); print(f"FAIL part {name}: exit {r.returncode}, summary {m.group(0) if m else 'missing'}" + (f"\n{r.stderr[-600:]}" if not m else ""))
    print(("ok" if not failed else "FAILED") + f": fix-and-tell scenario, {total} checks in {len(PARTS)} parts" + (f", failed: {', '.join(failed)}" if failed else ""))
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    if sys.argv[1:2] == ["--part"]: _run_part(sys.argv[2])
    else: _run_all()
