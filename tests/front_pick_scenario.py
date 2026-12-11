"""Scenario test: every lookup of "the front agent of a project" answers the record's front agent, whatever it is called; fixture data, no sala, no network, no server process.

  1  not named -main  a project whose one front agent is not `<project>-main`: the notice fallback, the item contact, has_front, the contact choices, the item keepers, the router's fallback agent, the
                      page-list reader and the keeper's successor all answer that agent, with no fallback line
  2  several fronts   no front is named -main: the one the page's `agents` list names first; one is named -main: it goes first, as before; the render order (front_sorted) agrees
  3  a rename         the agent is renamed (the roster's alias): each lookup answers the new name, and the old name resolves to the same agent
  4  no front named   the record names no front agent: the page lists answer, a -main one first, with the one fallback line, as before
  5  duplicate name   the page's list names an agent twice: a name the list does not hold never goes before a listed one, and the listed ones keep the list's order

    tests/run-suite front_pick            → exit 0 / 1"""
import json, logging, os, pathlib, re, sys
SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _scratch, _instance
tmp = _scratch.mkdtemp(prefix="frontpick-"); T = pathlib.Path(tmp)            # removed, and locked while this runs, by _scratch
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

def page(key, front=(), back=()):
    q = T / "brain" / (key + ".md"); q.parent.mkdir(parents=True, exist_ok=True)
    lines = ["type: project", f"title: {key}", "status: active", "agents:"] + [f"  {n}: talks to the member" for n in front]
    if back:
        lines += ["  background:"] + [f"    {n}: {m}" for n, m in back]
    q.write_text("---\n" + "\n".join(lines) + "\n---\n\n# x\n", encoding="utf-8")

page("projects/quartz", front=["lab-quartz-desk"], back=[("lab-quartz-hand", "builds it")])
page("projects/ridge", front=["lab-ridge-desk", "lab-ridge-aaa"])
page("projects/slate", front=["lab-slate-zed", "lab-slate-main"])
page("projects/tern", front=["lab-tern-desk", "lab-tern-main"])

sys.path.insert(0, STACK); logging.disable(logging.INFO)
fails = []; ran = []
def check(name, cond, got=None):
    ran.append(name)
    if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:700]}" if got is not None else ""))

from stackshot.projects import pages as p
p.cmd_registry(quiet=True)
from stackshot.web import server  # noqa: F401  — installs the item readers' hooks
from stackshot.anchors import anchors as A
from stackshot.core import front_pick as FP, roster as R
from stackshot.model import contact as C
from stackshot.projects import keeper as KP
from stackshot.projects import roster_read as RD
from stackshot.router import router as RT
from stackshot.service import item_read as IR

KEYS = ("projects/quartz", "projects/ridge", "projects/slate", "projects/tern")
def front(): return {"front": True, "mandate_line": "talks to the member", "role": "front"}
def back(role="builder"): return {"front": False, "mandate_line": "builds it", "role": role}
def entry(n, key, agents): return ("prj_%08x" % (0x2d000000 + n), {"name": key.split("/")[-1], "page": key, "agents": agents})
def record(quartz_front):
    return dict([entry(1, "projects/quartz", {quartz_front: front(), "lab-quartz-hand": back()}),
                 entry(2, "projects/ridge", {"lab-ridge-desk": front(), "lab-ridge-aaa": front()}),
                 entry(3, "projects/slate", {"lab-slate-zed": front(), "lab-slate-main": front()}),
                 entry(4, "projects/tern", {"lab-tern-hand": back()})])        # tern: the record names no front agent; its page lists one
def build(quartz_front, renames=None):
    return R.build_roster("lab-home", record(quartz_front), {k: {"agents": {}, "back_agents": {}} for k in KEYS}, {}, renames=renames)
lines = []
RD.emit = lines.append
def with_roster(ros): RD.load_roster = lambda: ros
def take(): got = list(lines); del lines[:]; return got

def lookups(key):
    """Every lookup of the front agent of a project that reads the roster, as {name of the lookup: its answer}."""
    cx = RT.Context()
    return {"fallback_main": A.fallback_main(key), "contact_main": A.contact_main(key), "has_front": A.has_front(key), "item keepers": next(iter(IR._front_keepers(key)), ""), "router main_agent": cx.main_agent(key)}

# ---- 1. a front agent that is not named -main
OLD, NEW = "lab-quartz-desk", "lab-quartz-lead"
with_roster(build(OLD)); take()
got = lookups("projects/quartz"); ln = take()
check("1: every roster lookup answers the project's one front agent, named nothing like -main", all(v == OLD for k, v in got.items() if k != "has_front") and got["has_front"] is True, got)
check("1: …and none of them wrote a fallback line", ln == [], ln)
entry_q = A.registry()["projects/quartz"]
check("1: the contact choices are that agent alone", list(C.fronts("projects/quartz")) == [OLD], list(C.fronts("projects/quartz")))
check("1: the page-list reader (anchors.main_of) answers the same agent", A.main_of(entry_q) == OLD, A.main_of(entry_q))
check("1: the keeper's successor, for a record whose only agents are front, is that agent", KP.successor({OLD: front()}) == OLD, KP.successor({OLD: front()}))
check("1: the shared pick is that agent", FP.pick_front([OLD]) == OLD and FP.pick_front([]) == "")

# ---- 2. several front agents
got = lookups("projects/ridge")
check("2: no front is named -main: every lookup picks the one the page's `agents` list names first (the roster's own order is by name, and does not decide)", all(v == "lab-ridge-desk" for k, v in got.items() if k != "has_front"), got)
check("2: …the page-list reader picks the first the page lists", A.main_of(A.registry()["projects/ridge"]) == "lab-ridge-desk", A.main_of(A.registry()["projects/ridge"]))
got = lookups("projects/slate")
check("2: one front is named -main: it goes first whatever the order", all(v == "lab-slate-main" for k, v in got.items() if k != "has_front"), got)
check("2: the render order puts the -main one first and keeps the rest in order", FP.front_sorted(["x", "lab-a-main", "y"]) == ["lab-a-main", "x", "y"]
      and FP.front_sorted([("x", 1), ("y", 2)], name=lambda t: t[0]) == [("x", 1), ("y", 2)])
check("2: …and a listed order breaks a tie", FP.pick_front(["b", "a"], order=["a", "b"]) == "a" and FP.pick_front(["b", "a"]) == "b")

# ---- 3. the agent is renamed: the roster's alias
ros_old = build(OLD)
ros_new = build(NEW, renames={OLD: NEW})
check("3: the old name is an alias of the renamed agent", ros_new.entries[NEW].aliases == (OLD,) and ros_new.board_of(OLD) == ros_new.board_of(NEW) == "lab-home", ros_new.entries[NEW].aliases)
with_roster(ros_old); take(); before = lookups("projects/quartz")
with_roster(ros_new); take(); after = lookups("projects/quartz"); ln = take()
check("3: under the old name every lookup answers the old name", all(v == OLD for k, v in before.items() if k != "has_front"), before)
check("3: after the rename every lookup answers the new name, the same answer in every lookup, with no line", all(v == NEW for k, v in after.items() if k != "has_front") and after["has_front"] is True and ln == [], (after, ln))
check("3: the lookups answer the same under both names but the name", {k: (v == NEW if isinstance(v, str) else v) for k, v in after.items()} == {k: (v == OLD if isinstance(v, str) else v) for k, v in before.items()})

# ---- 4. the record names no front agent: the page lists answer, a -main one first
with_roster(build(OLD)); take()
got, ln = A.fallback_main("projects/tern"), take()
check("4: with no front in the record the page lists answer, the -main agent first, with one fallback line", got == "lab-tern-main" and ln == ["roster fallback: fallback_main projects/tern"], (got, ln))
check("4: …a page that lists no -main agent answers its first", KP.successor({"lab-x-desk": front(), "lab-x-aaa": front()}) == "lab-x-desk")

# ---- 5. the page's list names the same agent twice: only the order of the list ranks, an unlisted name comes after every listed one
check("5: front_sorted ranks a name the list holds twice once: an unlisted name still comes after the listed ones", FP.front_sorted(["aa", "b"], order=["x", "x", "b"]) == ["b", "aa"] and FP.pick_front(["aa", "b"], order=["x", "x", "b"]) == "b")
check("5: …and the listed names keep the list's order", FP.front_sorted(["c", "b", "a"], order=["b", "b", "a", "c"]) == ["b", "a", "c"])
_real = (A.front_pages, A.front_agents, A.roster_fronts)
A.front_pages = lambda project, reg, roots=None: ["k1", "k1", "k2"]          # the same page twice, then another: the list reads [desk, desk, zed]
A.front_agents = lambda e: list(e.get("_f", []))
A.roster_fronts = lambda project, reg, pages, reader, without="": ["lab-q-aaa", "lab-q-zed"]      # aaa is no name the list holds
try:
    got = A._front_main("lab-q", {"k1": {"_f": ["lab-q-desk"]}, "k2": {"_f": ["lab-q-zed"]}}, "reader", without="lab-q-gone")
finally:
    A.front_pages, A.front_agents, A.roster_fronts = _real
check("5: _front_main with a duplicate in the page's list picks the listed name, not an unlisted one that sorts first", got == "lab-q-zed", got)

print(f"front_pick: {len(ran) - len(fails)}/{len(ran)} checks passed")
sys.exit(1 if fails else 0)
