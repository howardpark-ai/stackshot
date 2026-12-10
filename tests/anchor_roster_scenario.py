"""Scenario test: the contact and anchor lookups read the front, lead and builder of a project from the board roster, fixture data, no sala, no network, no server process.

  1  roster wins      the page lists and the roster disagree: main, contact, contact choices, builder, lead and background agent are the roster's, with no fallback line
  2  roster silent    the roster has no answer: the page lists and mandate wording answer, with one `roster fallback: <reader> <key>` line per lookup
  3  two boards       a project both boards hold is answered by its own board's agents; one the roster places on another board is not answered from the roster at hand
  4  sub-page         a page that reads through a hub keeps the page answer, the line ends `: hub`
  5  sub-page's list  a builder named only on a sub-page is not the project's when the project's entry stores one
  6  kept as before   a keeper mark still comes first for the lead; a stored builder that is a front agent somewhere is no builder; a lookup that is handed a registry answers from that registry
  7  off the map      the contact an item falls to when an agent retires is the roster's without that agent
  8  audit chase      the roster stores a builder whose mandate has no build wording: the audit chase goes to it, not to the configured audit builder
  9  address, router  the session a notice is addressed to and the router's test of it read one source: routes(), holds(), the stand-in, the page keeper
  10 orphan notice    the hand-over of an item left with a gone agent, end to end: the History line says a notice is sent exactly when one is
  11 the line, once   a fallback line is printed at most once an hour for each reader, project and reason
  12 item keeper      the keeper an item's notices fall to is the roster's, the stuck notice's recipient and words agree, and the test of "the writer is the keeper" counts the builder the router reads
  13 router           the router's front, contact, builder, background agent, lead and reroute target are the roster's; a sub-page and another board's project keep the page answer
  14 retired name     the prediction that the router can pass a retired name's message to someone else reads what the router reads
  15 one read         a router tick, its digest and the own-relay check each read the roster once
  16 retired holder   a stored or worded builder that is retired is passed over by the router's builder, the stand-in and the front gate, and a router tick delivers to the live agent
  17 one record       with the project record on disk, the registry and the roster name the same agents with the same front flags, so the router's registry tests agree with its roster targets

    tests/run-suite anchor_roster            → exit 0 / 1
    tests/run-suite anchor_roster --table    → also prints front, lead and builder of every fixture project"""
import contextlib, datetime, io, json, logging, os, pathlib, re, sys, time
SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _scratch, _instance
tmp = _scratch.mkdtemp(prefix="anchorroster-"); T = pathlib.Path(tmp)            # removed, and locked while this runs, by _scratch
toml = _instance.apply(_instance.base_toml())
toml = toml.replace('session_links = "~/.local/state/salamander/fleet"', 'session_links = ""', 1); assert 'session_links = ""' in toml
for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"),
                 ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"), ("project_touch", f"{tmp}/touch"), ("rules", f"{tmp}/RULES.md"), ("timezone", "Asia/Dubai")):
    toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
(T / "stackshot.toml").write_text(toml, encoding="utf-8")
(T / "RULES.md").write_text("# rules\n\n" + "- a rule the connector serves, long enough to count as a rulebook.\n" * 20, encoding="utf-8")
os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off", STACKSHOT_FLEET_DIR=f"{tmp}/fleet"); os.environ.pop("STACKSHOT_URL", None)
os.environ.pop("CLAUDE_CODE_SESSION_ID", None)
for d in ("store/a", "fleet/a", "state/anchor-hub", "brain/projects", "brain/infra", "secrets"): (T / d).mkdir(parents=True)
(T / "store/next-id").write_text("10"); (T / "store/anchors.json").write_text("{}")

def page(key, front=(), back=(), keeper="", name=""):
    """One fixture page: `front` agent names, `back` (name, mandate) pairs."""
    q = T / "brain" / (key + ".md"); q.parent.mkdir(parents=True, exist_ok=True)
    lines = ["type: project", f"title: {key}", "status: active"] + ([f"display-name: {name}"] if name else [])
    if front or back:
        lines.append("agents:")
        lines += [f"  {n}: talks to the member" for n in front]
        if back:
            lines.append("  background:")
            lines += [f"    {n}: {m}" for n, m in back]
    if keeper:
        lines.append(f"keeper: {keeper}")
    q.write_text("---\n" + "\n".join(lines) + "\n---\n\n# x\n", encoding="utf-8")

page("projects/alpha", front=["lab-alpha-docs"], back=[("lab-alpha-old", "builds it"), ("lab-alpha-new", "reads the logs")])
page("projects/bravo", front=["lab-bravo-desk", "lab-bravo-main"], back=[("lab-bravo-engineer", "builds it")])
page("projects/charlie", front=["lab-charlie-main"], back=[("lab-charlie-engineer", "builds it")])
page("projects/delta", front=["lab-delta-main"], back=[("lab-delta-engineer", "builds it")])
page("projects/echo", front=["lab-echo-main"], back=[("lab-echo-engineer", "builds it")])
page("projects/echo/tools", back=[("lab-echo-tools", "builds the tools")])
page("projects/foxtrot", back=[("lab-foxtrot-engineer", "maintains it")])
page("projects/foxtrot/part", back=[("lab-aaa-visitor", "builds the part")])
page("projects/golf", back=[("lab-golf-engineer", "builds it"), ("lab-golf-runner", "runs it")])
page("projects/hotel", back=[("lab-hotel-engineer", "builds it"), ("lab-hotel-keeper", "keeps the notes")], keeper="lab-hotel-keeper")
page("projects/india", front=["lab-india-main"], back=[("lab-india-hand", "reads the logs")])
page("projects/juliet", front=["lab-juliet-main"])
page("projects/kilo", front=["lab-kilo-main"])
page("projects/lima", name="lab-lima")
page("projects/mike", front=["lab-mike-main", "lab-mike-desk"])

sys.path.insert(0, STACK); logging.disable(logging.INFO)
fails = []; ran = []
def check(name, cond, got=None):
    ran.append(name)
    if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:700]}" if got is not None else ""))

from stackshot.projects import pages as p
p.cmd_registry(quiet=True)
from stackshot.web import server  # noqa: F401  — installs the item readers' hooks
from stackshot.anchors import anchors as A
from stackshot.core import roster as R
from stackshot.model import contact as C
from stackshot.projects import roster_read as RD
from stackshot.service import autospawn, contacts

KEYS = ("projects/alpha", "projects/bravo", "projects/charlie", "projects/delta", "projects/echo", "projects/echo/tools", "projects/foxtrot", "projects/foxtrot/part", "projects/golf", "projects/hotel", "projects/india", "projects/juliet", "projects/kilo", "projects/lima", "projects/mike")
def front(role="front"): return {"front": True, "mandate_line": "talks to the member", "role": role}
def back(role="", mandate="x"): return {"front": False, "mandate_line": mandate, **({"role": role} if role else {})}
def entry(n, key, agents): return ("prj_%08x" % (0x2c000000 + n), {"name": key.split("/")[-1], "page": key, "agents": agents})
RECORD = dict([
    entry(1, "projects/alpha", {"lab-alpha-main": front(), "lab-alpha-old": back(mandate="builds it"), "lab-alpha-new": back("builder")}),
    entry(3, "projects/charlie", {"lab-charlie-desk": front(), "lab-charlie-new": back("builder")}),
    entry(5, "projects/echo", {"lab-echo-main": front(), "lab-echo-engineer": back("builder")}),
    entry(6, "projects/foxtrot", {"lab-foxtrot-engineer": back("builder")}),
    entry(7, "projects/golf", {"lab-golf-engineer": back(), "lab-golf-runner": back("lead")}),
    entry(8, "projects/hotel", {"lab-hotel-engineer": back("builder"), "lab-hotel-keeper": back()}),
    entry(9, "projects/india", {"lab-india-main": front(), "lab-india-hand": back("builder", "reads the logs")}),
    entry(10, "projects/juliet", {"lab-juliet-main": front()}),
    entry(11, "projects/kilo", {"lab-kilo-main": front(), "lab-kilo-new": back("builder")}),
    entry(12, "projects/lima", {"lab-lima-new": back("builder")}),
    entry(13, "projects/mike", {"lab-mike-main": front()}),
])
OTHERS = {"lab-other": {"lab-other-front": {"role": "front", "project": "projects/charlie"},
                        "lab-far-front": {"role": "front", "project": "projects/delta"}}}
def build(record=RECORD, others=OTHERS):
    return R.build_roster("lab-home", record, {k: {"agents": {}, "back_agents": {}} for k in KEYS if k != "projects/delta"}, others)
lines = []
print_line = RD.emit              # the writer a running process has, for section 11
RD.emit = lines.append
def with_roster(ros): RD.load_roster = lambda: ros
def take(): got = list(lines); del lines[:]; return got
def ask(fn, *a, **k):
    """(the answer, the fallback lines it wrote)."""
    take(); got = fn(*a, **k); return got, take()
def fell(got_lines, reader, key, why=""):
    return f"roster fallback: {reader} {key}{why}" in got_lines

REAL_LOAD = RD.load_roster         # the loader a running process has, for section 17
with_roster(build())

# ---- 1. the roster and the page lists disagree: the roster wins, with no line
K = "projects/alpha"
got, ln = ask(A.fallback_main, K)
check("1: the front a project's notices fall to is the roster's, not the page's", got == "lab-alpha-main" and not ln, (got, ln))
got, ln = ask(A.contact_main, K)
check("1: the contact an item falls to is the roster's", got == "lab-alpha-main" and not ln, (got, ln))
got, ln = ask(C.fronts, K)
check("1: the front agents a contact may name are the roster's", list(got) == ["lab-alpha-main"] and not ln, (got, ln))
got, ln = ask(A.builder_of, K)
check("1: the builder is the one the roster stores, not the one whose mandate says build", got == ["lab-alpha-new"] and not ln, (got, ln))
got, ln = ask(autospawn.lead_of, K)
check("1: the lead autospawn reads is the roster's", got == "lab-alpha-new" and not ln, (got, ln))
got, ln = ask(A.background_agent, K)
check("1: the background agent a message goes to is the roster's builder", got == "lab-alpha-new" and not ln, (got, ln))
got, ln = ask(A.background_lead, "projects/golf")
check("1: the lead of a project with no front agent is the roster's stored lead", got == "lab-golf-runner" and fell(ln, "has_front", "projects/golf"), (got, ln))

# ---- 2. the roster cannot answer: the old lookup, and a line
K = "projects/bravo"
for fn, reader, want in ((A.fallback_main, "fallback_main", "lab-bravo-main"), (A.has_front, "has_front", True), (A.builder_of, "builder_of", ["lab-bravo-engineer"]), (A.background_agent, "background_agent", "lab-bravo-engineer")):
    got, ln = ask(fn, K)
    check(f"2: {reader}: the old answer, with one line naming the reader", got == want and ln == [f"roster fallback: {reader} {K}"], (got, ln))
got, ln = ask(C.fronts, K)
check("2: contact_fronts: the page's front agents in the page's order, with the line", list(got) == ["lab-bravo-desk", "lab-bravo-main"] and ln == [f"roster fallback: contact_fronts {K}"], (got, ln))
def boom(): raise RuntimeError("no roster")
RD.load_roster = boom
got, ln = ask(A.builder_of, K)
check("2: a roster that cannot be read costs the caller nothing, and the line ends with the exception class", got == ["lab-bravo-engineer"] and ln == [f"roster fallback: builder_of {K}: RuntimeError"], (got, ln))
with_roster(build())

# ---- 3. a project both boards hold is answered by its own board
K = "projects/charlie"
ros = build()
check("3: the fixture's premise: the other board lists an agent on projects/charlie, the roster places the project on its own board", ros.board_of_project(K) == "lab-home" and ros.board_of("lab-other-front") == "lab-other", ros.board_of_project(K))
got, ln = ask(A.fallback_main, K)
check("3: the front is its own board's", got == "lab-charlie-desk" and not ln, (got, ln))
got, ln = ask(C.fronts, K)
check("3: the contact choices are its own board's", list(got) == ["lab-charlie-desk"] and not ln, (got, ln))
got, ln = ask(A.builder_of, K)
check("3: the builder is its own board's", got == ["lab-charlie-new"] and not ln, (got, ln))
K = "projects/delta"
check("3: the fixture's premise: the roster places projects/delta on the other board", build().board_of_project(K) == "lab-other", build().board_of_project(K))
got, ln = ask(A.fallback_main, K)
check("3: a project of another board is not answered from the roster at hand", got == "lab-delta-main" and ln == [f"roster fallback: fallback_main {K}: other-board"], (got, ln))
got, ln = ask(A.builder_of, K)
check("3: …nor is its builder", got == ["lab-delta-engineer"] and ln == [f"roster fallback: builder_of {K}: other-board"], (got, ln))

# ---- 4. a page that reads through a hub keeps the page answer
K = "projects/echo/tools"
got, ln = ask(A.fallback_main, K)
check("4: a sub-page's front is its top-level page's, as the pages say", got == "lab-echo-main" and ln == [f"roster fallback: fallback_main {K}: hub"], (got, ln))
got, ln = ask(A.builder_of, K)
check("4: …and its builder is the hub-wide one by mandate", got == ["lab-echo-engineer"] and ln == [f"roster fallback: builder_of {K}: hub"], (got, ln))

# ---- 5. a builder named only on a sub-page is not the project's
K = "projects/foxtrot"
old = A.builder_of(K, A.registry())
check("5: the fixture's premise: by mandate wording the sub-page's agent is the builder", old == ["lab-aaa-visitor"], old)
got, ln = ask(A.builder_of, K)
check("5: the project's entry stores another: the roster's answer", got == ["lab-foxtrot-engineer"] and not ln, (got, ln))

# ---- 6. what stays as it was
got, ln = ask(A.background_lead, "projects/hotel")
check("6: a keeper mark still comes before the stored builder for the lead", got == "lab-hotel-keeper", (got, ln))
with_roster(build(record=dict([entry(1, "projects/alpha", {"lab-echo-main": back("builder")})])))
got, ln = ask(A.builder_of, "projects/alpha")
check("6: a stored builder that is a front agent of some project is no builder: the old answer, with the line", got == ["lab-alpha-old"] and ln == ["roster fallback: builder_of projects/alpha"], (got, ln))
with_roster(build())
reg = A.registry()
got, ln = ask(lambda: (A.fallback_main("projects/alpha", reg), A.builder_of("projects/alpha", reg), A.background_agent("projects/alpha", reg)))
check("6: a caller that hands in its own registry (router, audit) gets that registry's answer and no line", got == ("lab-alpha-docs", ["lab-alpha-old"], "lab-alpha-old") and not ln, (got, ln))

# ---- 7. the contact an item falls to when an agent leaves
with_roster(build(record=dict([entry(1, "projects/alpha", {"lab-alpha-main": front(), "lab-alpha-two": front()})])))
got, ln = ask(contacts._main_agent_without, "projects/alpha", "lab-alpha-main")
check("7: the roster's other front agent takes the contact, not the page's", got == "lab-alpha-two" and not ln, (got, ln))
with_roster(build())

# ---- 7a. no front agent to name: the contact is read as the project's lead, and a write stores nobody
shown = lambda project: contacts._contact_label({"status": "open", "metadata": {"project": project}})
got = shown("projects/golf")
check("7a: a project with no front agent anywhere: its contact reads as the lead the roster stores", got == "lab-golf-runner" and got == A.background_lead("projects/golf"), got)
got = shown("projects/hotel")
check("7a: …a keeper mark comes first, as the lead lookup has it", got == "lab-hotel-keeper", got)
got = shown("projects/alpha")
check("7a: …a project with a front agent keeps that front agent", got == "lab-alpha-main", got)
got = (A.contact_main("projects/golf"), contacts._main_agent_without("projects/golf", "lab-golf-runner"), contacts._main_agent_without("projects/india", "lab-india-main"))
check("7a: the contact a write stores is never a lead: with no front agent left it is nobody", got == ("", "", ""), got)

# ---- 8. the audit chase: the test of "has it a builder" and the name of that builder are one answer
from stackshot.audit import audit_run
from stackshot.core import config as CFG
K = "projects/india"
check("8: the fixture's premise: the roster stores a builder, the mandate wording finds none", A.builder_of(K) == ["lab-india-hand"] and A.builder_of(K, A.registry()) == [], (A.builder_of(K), A.builder_of(K, A.registry())))
got = audit_run.Env().chase_of(K)
check("8: the audit chases the project's stored builder, not the configured audit builder", got == ("lab-india-hand", False) and got[0] != CFG.audit_builder(), got)
got = audit_run.Env().chase_of("projects/juliet")
check("8: a project with no builder anywhere is still chased at its front agent, marked", got == ("lab-juliet-main", True), got)

# ---- 9. the address a notice is given and the router's test of that address read one source
from stackshot.router import router_live as RL
from stackshot.service import telling
K = "projects/alpha"
rows = [r for rs in A.routes({K: [{"url": "https://github.com/example-org/example-repo/pull/1"}]}, []).values() for r in rs]
check("9: the session routes() addresses an anchor notice to is one the router holds", len(rows) == 1 and RL.holds(K, rows[0]["session"]), (rows, A.notice_name(K)))
got = (RL.builder(K), RL.stand_in(K), telling.page_keeper(K))
check("9: the router's builder, the stand-in and the page keeper are the roster's builder", got == ("lab-alpha-new",) * 3, got)
check("9: the router holds a notice for that stand-in", RL.holds(K, "lab-alpha-new", stand_in_too=True), got)
reg = A.registry()
got = (RL.builder(K, reg), RL.stand_in(K, reg), telling.page_keeper(K, reg))
check("9: a caller that hands in its own registry gets that registry's answer", got == ("lab-alpha-old",) * 3, got)

# ---- 10. an item left with a gone agent: what the History line says about the notice is what happens
from stackshot.service import handoff as handoff_svc
from stackshot.web import publish, page_debts
from stackshot.waits import stall as ST
publish._publish = lambda: None
page_debts._owing_note = lambda debtor: ""
TOLD = []
telling.tell_woken = lambda gid, owner, note, tag="wake": TOLD.append((gid, owner, note)) and None      # no push leaves this suite: what would be told is recorded
NOW = time.time()
GONE_ISO = datetime.datetime.fromtimestamp(NOW - 3 * 3600, datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
LIVE, GONE = ["lab-india-main", "lab-juliet-main"], ["lab-india-hand", "lab-juliet-old"]
ID = {n: f"00000000-0000-4000-8000-0000000000{i:02d}" for i, n in enumerate(LIVE + GONE, 10)}
(T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "testbox", "claude": "1.0.0", "online": {"ok": True, "since": GONE_ISO}}))
(T / "fleet/a/sessions.json").write_text(json.dumps({ID[n]: {"name": n, "machine": "a", **({"gone": GONE_ISO} if n in GONE else {})} for n in ID}))
def item(i, project, mover):
    (T / f"store/a/{i}.json").write_text(json.dumps({"id": str(i), "subject": f"[home] item {i}", "description": "- A thing\n- It lives here\n- Done when done", "status": "open",
        "updated": NOW - 3600, "state_updated": NOW - 3600, "confirmed": NOW - 3600, "metadata": {"owner": ID["lab-india-main"], "project": project, "next": "do the thing", "mover": mover}}))
item(101, "projects/india", "lab-india-hand")
item(102, "projects/juliet", "lab-juliet-old")
for i in range(200, 212):
    item(i, "projects/india", "lab-india-main")          # live movers around the two orphans, so they are not read as a partial view of the fleet
CFG.CFG.setdefault("audit", {})["orphan_handover"] = "apply"
got = handoff_svc.orphan_handover(apply=True, now=NOW)
check("10: the fixture's premise: both items move to their project's front agent", got["applied"] and sorted(r["to"] for r in got["moved"]) == ["lab-india-main", "lab-juliet-main"], got)
def history(i): return ST.log_of(json.loads((T / f"store/a/{i}.json").read_text())["metadata"])[0]["text"]
def sent(i, who): return [t for t in TOLD if str(i) in t[0] and t[1] in (who, ID[who])]
said, did = "it is sent the one hand-off notice" in history(101), bool(sent(101, "lab-india-main"))
check("10: a project whose stored builder is gone: the History line says a notice is sent only when one is", said == did, (history(101), TOLD))
check("10: …and, as the project has a builder, the line says none is sent to its front agent", not said and "no notice is sent" in history(101), history(101))
check("10: a project with no builder: its front agent is sent the notice, once, and the History line says so", len(sent(102, "lab-juliet-main")) == 1 and "it is sent the one hand-off notice" in history(102), (history(102), TOLD))

# ---- 11. the fallback line is printed at most once an hour for each reader, project and reason
RD.emit = print_line
clock = [1000.0]
RD.clock = lambda: clock[0]
def printed(fn):
    buf = io.StringIO()
    with contextlib.redirect_stderr(buf):
        fn()
    return [ln for ln in buf.getvalue().splitlines() if ln.startswith("roster fallback: ")]
def thrice():
    for _ in range(3):
        RD.fell_back("reader_one", "projects/kilo")
got = printed(thrice)
check("11: three uses within the hour print one line", got == ["roster fallback: reader_one projects/kilo"], got)
got = printed(lambda: (RD.fell_back("reader_two", "projects/kilo"), RD.fell_back("reader_one", "projects/lima"), RD.fell_back("reader_one", "projects/kilo", "hub")))
check("11: another reader, another project and another reason each print their own", len(got) == 3, got)
clock[0] += 3599
got = printed(thrice)
check("11: …nothing more just before the hour is up", got == [], got)
clock[0] += 1
got = printed(thrice)
check("11: …and one more after it", got == ["roster fallback: reader_one projects/kilo"], got)
RD.emit = lines.append

# ---- 12. the keeper an item's notices fall to
got, ln = ask(telling.project_keeper, "projects/alpha")
check("12: an item's keeper is the builder the roster stores, with no line", got == "lab-alpha-new" and not ln, (got, ln))
got = telling.project_keeper("projects/india")
check("12: …also when no mandate says build, where the page lists gave the front agent", got == "lab-india-hand", got)
got = telling.project_keeper("projects/hotel")
check("12: a keeper mark still comes first", got == "lab-hotel-keeper", got)
got, ln = ask(telling.project_keeper, "projects/bravo")
check("12: a project the roster cannot answer: the page's builder, with a line", got == "lab-bravo-engineer" and any(" projects/bravo" in x for x in ln), (got, ln))
del TOLD[:]
who = telling.tell_wait_failed("a101", {"subject": "[home] item", "metadata": {"project": "projects/alpha"}}, "check pr_merged x", "closed unmerged")
check("12: the notice of a wait that cannot end goes to the stored builder", who == "lab-alpha-new" and [t[1] for t in TOLD] == ["lab-alpha-new"], (who, TOLD))
check("12: …and its own words call that session the project's keeper", len(TOLD) == 1 and "As the keeper of projects/alpha:" in TOLD[0][2], TOLD)
RECORDED = []
real_record, real_stash = telling._routing.record, telling._router_live.stash
telling._routing.record = lambda key, **k: RECORDED.append((key, k)) or "n1"
telling._router_live.stash = lambda nid, text: None
def changed_by(gid, writer):
    """Another session sets next on an item a front agent moves. → how many notices went to the project's page key."""
    del RECORDED[:]
    it = {"subject": "[home] item", "status": "open", "metadata": {"project": "projects/alpha", "owner": "lab-alpha-docs", "mover": "lab-alpha-docs", "next": "the new step"}}
    telling.tell_owner_change(gid, it, {"next": "the old step"}, writer, closing=False, handled=False)
    return len(RECORDED)
try:
    got = changed_by("a102", "lab-juliet-main")
    check("12: the fixture's premise: another session's change goes to the project's page key", got == 1, got)
    got = changed_by("a103", "lab-alpha-new")
    check("12: the stored builder's own change sends nothing", got == 0, got)
    got = changed_by("a104", "lab-alpha-old")
    check("12: a change by the agent only the page's wording calls the builder goes to the page key, as the router passes it to the stored one", got == 1, got)
finally:
    telling._routing.record, telling._router_live.stash = real_record, real_stash

# ---- 13. the router
from stackshot.router import router as RT
from stackshot.service import messaging
with_roster(build())
cx = RT.Context()
K = "projects/alpha"
front_, back_ = cx.agents(K)
check("13: the front agents the router lists are the roster's", list(front_) == ["lab-alpha-main"], front_)
check("13: …and its background agents are still the page's", {"lab-alpha-old", "lab-alpha-new"} <= set(back_), back_)
check("13: the router's fallback agent is the roster's front", cx.main_agent(K) == "lab-alpha-main", cx.main_agent(K))
check("13: the router's contact is the roster's front", cx.contact(K) == "lab-alpha-main", cx.contact(K))
check("13: the builder a router pass goes to is the stored one", cx.builder(K) == "lab-alpha-new", cx.builder(K))
check("13: the background agent a held message goes to is the stored builder", cx.live_background(K) == "lab-alpha-new", cx.live_background(K))
check("13: the first place a held line may go is that agent", cx.live_places(K)[:1] == ["lab-alpha-new"] and "lab-alpha-main" in cx.live_places(K), cx.live_places(K))
ln_ = RT.person_hold_line({"id": "n13", "kind": "message", "text": "hello"}, K, K, cx, "nothing placed it")
check("13: a person's message nothing placed is held for it", ln_["target"] == "lab-alpha-new", ln_)
check("13: the reroute switch sends to it", cx.reroute_background(K) == "lab-alpha-new", cx.reroute_background(K))
check("13: …and so does the message tool's", messaging._live_background(K) == "lab-alpha-new", messaging._live_background(K))
check("13: the prompt of the router's call offers it as the background agent", "for a person's message nobody else fits: lab-alpha-new" in RT.prompt_for(K, [], cx), RT.prompt_for(K, [], cx))
G = "projects/golf"
check("13: the lead of a project with no front agent is the stored lead", cx.lead(G) == "lab-golf-runner", cx.lead(G))
got = cx.unplaced_to(G, {"text": "the build is green"}, G, None)
check("13: …and a notice nothing placed goes to it, unmarked", got == ("lab-golf-runner", False), got)
check("13: a keeper mark still comes before the stored builder", cx.lead("projects/hotel") == "lab-hotel-keeper", cx.lead("projects/hotel"))
got = (list(cx.agents("projects/kilo")[1]), cx.builder("projects/kilo"))
check("13: a stored builder the page does not list is one of the project's background agents, so a pass to it is a pass to an agent of the project", got == (["lab-kilo-new"], "lab-kilo-new"), got)
check("13: a sub-page keeps the page's builder", cx.builder("projects/echo/tools") == "lab-echo-tools", cx.builder("projects/echo/tools"))
check("13: a project the roster places on another board keeps the page's front", cx.main_agent("projects/delta") == "lab-delta-main", cx.main_agent("projects/delta"))
got = (cx.builder("projects/bravo"), cx.main_agent("projects/bravo"), cx.contact("projects/bravo"))
check("13: a project the roster cannot answer keeps the page's builder and front", got == ("lab-bravo-engineer", "lab-bravo-main", "lab-bravo-main"), got)
left = RT.Context()
left.gone = lambda n: n in ("lab-alpha-new", "lab-golf-runner")
got = (left.live_background(K), left.lead(G))
check("13: a stored builder or lead that is gone is passed over for the next agent by mandate", got == ("lab-alpha-old", "lab-golf-engineer"), got)
from stackshot.waits import held as H
fetch, H.can_fetch = H.can_fetch, lambda d: True
H.add(H.key_of("lab-alpha-docs"), "person", "a line for the former front", sender="a member")
leaving = RT.Context()
leaving.gone = lambda n: n == "lab-alpha-docs"
got = (RL.rehome_person(leaving, {}), [r["text"] for r in H._read(H._file(H.key_of("lab-alpha-new")))])
check("13: a line held by a gone agent the page still names, and the roster no longer does, is moved to the stored builder", got == (1, ["a line for the former front"]), got)
H.can_fetch = fetch

# ---- 14. a retired name
from stackshot.fleet import retired_recipient as RR
got = RR.takes_other("projects/kilo", "lab-kilo-main")
check("14: the router can pass it on when the roster stores a builder the page does not list", got is True, got)
got = RR.takes_other("projects/mike", "lab-mike-main")
check("14: …and cannot when the only other agent is one the roster no longer lists as front", got is False, got)
got = (RR.project_of_name("lab-lima-worker", {}), messaging._project_of_name("lab-lima-worker", {}, {}))
check("14: a page that lists nobody still takes the message when the roster stores its builder", got == ("projects/lima",) * 2, got)

# ---- 15. one read of the roster for each pass
reads = []
def counted(ros=build()):
    reads.append(1)
    return ros
RD.load_roster = counted
RL.tick()
check("15: a router tick with nothing to move and no notice reads no roster", not reads, len(reads))
H.add(H.key_of("lab-india-hand"), "person", "a line of a retired agent", sender="a member")      # a gone agent's line: the tick walks every project's agents
gone, RT.agent_gone = RT.agent_gone, lambda n, surface: n == "lab-india-hand"
RL.tick()
RT.agent_gone = gone
check("15: a router tick that has a gone agent's line to place reads the roster once", len(reads) == 1, len(reads))
del reads[:]
RT.own_relay("lab-alpha-new", "a101 is ready for review", "projects/alpha")
check("15: the own-relay check reads it at most once", len(reads) <= 1, len(reads))
del reads[:]
RR.project_of_name("lab-lima-worker", {})
check("15: the search for a retired name's project reads it once", len(reads) == 1, len(reads))
with_roster(build())

# ---- 16. a retired builder
from stackshot.router import routing
@contextlib.contextmanager
def retired(*names):
    """The fleet's registry reads these sessions as retired."""
    real, RT.agent_gone = RT.agent_gone, lambda n, surface: n in names
    try:
        yield
    finally:
        RT.agent_gone = real
K, B = "projects/alpha", "projects/bravo"
with retired("lab-alpha-new"):
    got = RT.Context().builder(K)
    check("16: the router's builder passes over a retired stored builder for the live one by mandate", got == "lab-alpha-old", got)
    got = (RL.builder(K), RL.stand_in(K))
    check("16: …and so do the builder and the stand-in asked for with no Context", got == ("lab-alpha-old",) * 2, got)
with retired("lab-bravo-engineer"):
    got = RT.Context().builder(B)
    check("16: the page-wording answer skips a retired agent too", got == "", got)
    got = (RL.builder(B), RL.stand_in(B))
    check("16: …and the stand-in of a project with no live builder is its front agent", got == ("", "lab-bravo-main"), got)
hooks = dict(RL._HOOKS)
SENT = []
try:
    RL.configure(is_front=None, front_answer=None, deliver=lambda target, text, kind="": SENT.append(target) or "delivered")
    word = {"id": "n16", "kind": "message", "who": "lab-visitor", "text": "the notes moved to another folder"}
    with retired("lab-alpha-new"):
        got = RL._front_route(word, {}, "lab-alpha-main", K, RT.Context())
        check("16: a word the front gate sends to the background agent goes to the live one", got == ("background", "lab-alpha-old"), got)
        nid = routing.record(K, kind="anchor", to="", who="CI", text="CI failed on a pull request", url="https://github.com/example-org/example-repo/pull/1",
                             anchor="github:example-org/example-repo#1", target="project-wide", etype="ci_failed", pilot=True, live=True)
        RL.stash(nid, "CI failed on a pull request")
        def no_call(*a, **k): raise AssertionError("a CI result is ruled in code")
        res = RL.tick(runner=no_call)
    check("16: a router tick delivers a CI result to the live builder, never to the retired one", SENT == ["lab-alpha-old"], (SENT, res))
finally:
    RL.configure(**hooks)

# ---- 17. one record on disk: the registry the router tests against and the roster it takes targets from
from stackshot.projects import project_registry as PR
with open(PR.record_path(), "w", encoding="utf-8") as f:
    json.dump({PR.VERSION: PR.SCHEMA, PR.SECTION: RECORD}, f)
try:
    RD.load_roster = REAL_LOAD
    ros, cx = REAL_LOAD(), RT.Context()
    check("17: the fixture's premise: the roster stores builders the pages do not list", ros.builder_of("projects/kilo") == "lab-kilo-new" and ros.builder_of("projects/lima") == "lab-lima-new"
          and "lab-kilo-new" not in (T / "brain/projects/kilo.md").read_text(), (ros.builder_of("projects/kilo"), ros.builder_of("projects/lima")))
    got = [(n, cx.background(n)) for n in ("lab-kilo-new", "lab-lima-new")]
    check("17: a stored builder only the record lists is a background agent to the router", all(n == b for n, b in got), got)
    fronts = [(k, n) for k in KEYS for n in ros.front_of_project(k)]
    got = [(k, n) for k, n in fronts if not (telling.front_keeper(n, k, strict=True)[0] and n in cx.agents(k)[0])]
    check("17: every front agent the roster names passes the router's front test", ("projects/alpha", "lab-alpha-main") in fronts and not got, (fronts, got))
    H.add(H.key_of("lab-kilo-new"), "person", "a line for the builder only the record lists", sender="a member")
    fetch, H.can_fetch = H.can_fetch, lambda d: True
    try:
        with retired("lab-kilo-new"):
            RL.rehome_person(RT.Context(), {})
    finally:
        H.can_fetch = fetch
    got = [r["text"] for r in H._read(H._file(H.key_of("lab-kilo-main")))]
    check("17: a line held by that builder is moved when it retires", got == ["a line for the builder only the record lists"], got)
finally:
    os.unlink(PR.record_path())
    with_roster(build())

if "--table" in sys.argv:
    cx = RT.Context()
    print("| project | router front | router contact | router builder | router background | router lead | reroute |")
    print("|---|---|---|---|---|---|---|")
    for k in KEYS:
        row = (cx.main_agent(k), cx.contact(k), cx.builder(k), cx.live_background(k), cx.lead(k), cx.reroute_background(k))
        print(f"| {k} | " + " | ".join(x or "-" for x in row) + " |")
    print("| project | front | lead | builder |")
    print("|---|---|---|---|")
    for k in KEYS:
        row = (A.fallback_main(k), A.background_lead(k) or "-", (A.builder_of(k) or ["-"])[0])
        print(f"| {k} | " + " | ".join(row) + " |")

print(f"{len(ran) - len(fails)}/{len(ran)} checks passed")
sys.exit(1 if fails else 0)
