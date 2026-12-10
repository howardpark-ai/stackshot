"""Scenario test: the contact and anchor lookups read the front, lead and builder of a project from the board roster, fixture data, no sala, no network, no server process.

  1  roster wins      the page lists and the roster disagree: main, contact, contact choices, builder, lead and background agent are the roster's, with no fallback line
  2  roster silent    the roster has no answer: the page lists and mandate wording answer, with one `roster fallback: <reader> <key>` line per lookup
  3  two boards       a project both boards hold is answered by its own board's agents; one the roster places on another board is not answered from the roster at hand
  4  sub-page         a page that reads through a hub keeps the page answer, the line ends `: hub`
  5  sub-page's list  a builder named only on a sub-page is not the project's when the project's entry stores one
  6  kept as before   a keeper mark still comes first for the lead; a stored builder that is a front agent somewhere is no builder; a caller that hands in its own registry gets that registry's answer
  7  off the map      the contact an item falls to when an agent retires is the roster's without that agent

    tests/run-suite anchor_roster            → exit 0 / 1
    tests/run-suite anchor_roster --table    → also prints front, lead and builder of every fixture project"""
import json, logging, os, pathlib, re, sys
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

def page(key, front=(), back=(), keeper=""):
    """One fixture page: `front` agent names, `back` (name, mandate) pairs."""
    q = T / "brain" / (key + ".md"); q.parent.mkdir(parents=True, exist_ok=True)
    lines = ["type: project", f"title: {key}", "status: active"]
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

KEYS = ("projects/alpha", "projects/bravo", "projects/charlie", "projects/delta", "projects/echo", "projects/echo/tools", "projects/foxtrot", "projects/foxtrot/part", "projects/golf", "projects/hotel")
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
])
OTHERS = {"lab-other": {"lab-other-front": {"role": "front", "project": "projects/charlie"},
                        "lab-far-front": {"role": "front", "project": "projects/delta"}}}
def build(record=RECORD, others=OTHERS):
    return R.build_roster("lab-home", record, {k: {"agents": {}, "back_agents": {}} for k in KEYS if k != "projects/delta"}, others)
lines = []
RD.emit = lines.append
def with_roster(ros): RD.load_roster = lambda: ros
def take(): got = list(lines); del lines[:]; return got
def ask(fn, *a, **k):
    """(the answer, the fallback lines it wrote)."""
    take(); got = fn(*a, **k); return got, take()
def fell(got_lines, reader, key, why=""):
    return f"roster fallback: {reader} {key}{why}" in got_lines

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

if "--table" in sys.argv:
    print("| project | front | lead | builder |")
    print("|---|---|---|---|")
    for k in KEYS:
        row = (A.fallback_main(k), A.background_lead(k) or "-", (A.builder_of(k) or ["-"])[0])
        print(f"| {k} | " + " | ".join(row) + " |")

print(f"{len(ran) - len(fails)}/{len(ran)} checks passed")
sys.exit(1 if fails else 0)
