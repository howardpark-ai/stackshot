"""Scenario test for what the close notice to a named open item leaves out: a completed item, and an item the closed item's text only points at (a line that is nothing but a pointer: "duplicate of #N", a list of items, a link); an id in a sentence that states a changed fact still tells — fixture items made by the test, no live store, no network, no server socket, no model call.

  1  completed      a named item that is completed → nobody told
  2  pointer lines  an id only in lines that are nothing but a pointer ("duplicate of", "same as", "reworded my open items", an item list, a link) → nobody told
  3  fact           an id in any line with a word besides the pointer (a fact, or a fact that ends in a pointer phrase) → its mover hears one notice; an id in a pointer line and also in such a sentence tells too

    tests/run-suite close_names_lines        → exit 0 / 1"""
import json, logging, os, pathlib, re, subprocess, sys, time

SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _scratch, _instance
tmp = _scratch.mkdtemp(prefix="itemwaits-"); T = pathlib.Path(tmp)
toml = _instance.apply(_instance.base_toml(), keywords=True)
toml = toml.replace('session_links = "~/.local/state/salamander/fleet"', 'session_links = ""', 1); assert 'session_links = ""' in toml
for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"),
                 ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"), ("project_touch", f"{tmp}/touch"), ("rules", f"{tmp}/RULES.md"), ("timezone", "Asia/Dubai")):
    toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
toml, n = re.subn(r'(?m)^prefixes = .*$', 'prefixes = ["[work] ", "[home] "]', toml); assert n == 1
toml, n = re.subn(r'(?m)^transcripts = .*$', f'transcripts = ["{tmp}/no-such-root", "{tmp}/transcripts"]', toml); assert n == 1
toml, n = re.subn(r"(?m)^require_marks = true", "require_marks = false", toml); assert n == 1
(T / "stackshot.toml").write_text(toml, encoding="utf-8")
(T / "RULES.md").write_text("# rules\n\n" + "- a rule the connector serves, long enough to count as a rulebook.\n" * 20, encoding="utf-8")
os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off", STACKSHOT_FLEET_DIR=f"{tmp}/fleet"); os.environ.pop("STACKSHOT_URL", None)
for d in ("store/a", "store/g", "fleet/a", "state/anchor-hub", "brain/projects", "transcripts/-home-x"): (T / d).mkdir(parents=True)
NAMES = ("home-owner", "home-stew", "team-back", "home-front", "home-other", "home-peer", "home-lost", "home-beta-front")
U = {n: f"00000000-0000-4000-8000-00000000000{i}" for i, n in enumerate(NAMES, 1)}
now0 = time.time(); DAY = 86400.0
(T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "testbox", "claude": "1.0.0"}))
(T / "fleet/a/sessions.json").write_text(json.dumps({u: {"name": n, "machine": "a", **({"gone": "2026-01-01T00:00:00Z"} if n == "home-lost" else {})} for n, u in U.items()}))
def proj(session, agents, back):
    return {"title": "x", "name": "x", "org": "home", "tags": [], "type": "project", "session": session, **({"role": "mark"} if session else {}), "status": "active", "board": [], "board_open": 0, "agents": agents, "back_agents": back}
(T / "store/projects.json").write_text(json.dumps({"pages": {
    "projects/alpha": proj("home-front", {"home-front": "the front", "team-back": "the back", "home-other": "the other"}, {"team-back": "the back", "home-other": "the other"})}}))
(T / "brain/projects/alpha.md").write_text("---\ntitle: Alpha\ndisplay-name: home-stew\nkeeper: home-front\nagents:\n  home-front: the front\n  background:\n    team-back: the back\n    home-other: the other\n---\n\n# Alpha\n")
(T / "store/next-id").write_text("900"); (T / "store/anchors.json").write_text("{}")
DESC = "- A thing\n- It lives here\n- Done when done"
NEW = "- The thing works now\n- It lives here\n- Finished when it ships"
def item(i, owner=None, status="open", letter="g", subject=None, desc=None, **meta):
    base = {"owner": owner or U["home-front"], "project": "projects/alpha", "next": "home-front: do the thing"}
    base.update(meta)
    su = now0 - 10 * DAY
    (T / f"store/{letter}/{i}.json").write_text(json.dumps({"id": str(i), "subject": subject or f"[home] item {i}", "description": desc or DESC, "status": status,
                                                              "updated": su, "state_updated": su, "confirmed": su, "metadata": base}))
def rd(i, letter="g"): return json.loads((T / f"store/{letter}/{i}.json").read_text())
def raw(i, letter="g"): return (T / f"store/{letter}/{i}.json").read_text()
fails = []; ran = []
def check(name, cond, got=None):
    ran.append(name)
    if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:1200]}" if got is not None else ""))
def refused(name, f, *want, none=()):
    try:
        out = f(); check(name, False, out)
    except Exception as e:
        check(name, all(w in str(e) for w in want) and not any(w in str(e) for w in none), str(e))
def passes(name, f, *want):
    try:
        out = f(); check(name, all(w in out for w in want), out)
    except Exception as e:
        check(name, False, str(e))
def refused_nw(name, i, f, *want, none=()):
    was = raw(i); refused(name, f, *want, none=none); check(name + " (nothing written)", raw(i) == was, None)
sys.path.insert(0, STACK); logging.disable(logging.INFO)
from stackshot.web import server; from stackshot.web.tools import anchors as _wt_anchors; from stackshot.web.tools import route as _wt_route; from stackshot.model import model_guards as mg
from stackshot.web.tools import get as _get_tool
from stackshot.service import update as _update_svc
from stackshot.router import router_live as _router_live
from stackshot.router import routing as _routing
from stackshot.model import model as _model
from stackshot.web import publish as _web_publish
from stackshot.web import page_debts as _web_page_debts
from stackshot.web.tools import complete as _wt_complete
from stackshot.web.tools import create as _wt_create
from stackshot.web.tools import get as _wt_get
from stackshot.web.tools import text as _wt_text
from stackshot.service import telling
_web_publish._publish = _wt_anchors._publish = _wt_route._publish = lambda: None
_web_page_debts._owing_note = lambda debtor: ""
told: list[tuple[str, str, str, str]] = []           # every notice the server sends: (gid(s), recipient, note, tag)
telling.tell_woken = lambda gid, owner, note, tag="wake", result=None: told.append((gid, owner, note, tag))
def close_told(since=0): return [t for t in told[since:] if t[3] == "close"]
OWN = _model.item_person().name
ZONE_HOURS = 4                                  # the instance timezone pinned above (Asia/Dubai, UTC+4, no DST)
FUT = time.strftime("%Y-%m-%d", time.gmtime(now0 + 5 * DAY + ZONE_HOURS * 3600))
FRONT, PEER, OTHER, BACK = U["home-front"], U["home-peer"], U["home-other"], U["team-back"]


from stackshot.github import ghsync as _gh
import contextlib, io
def SH(n): return _gh.shown(f"g{n}")            # an item id as a note shows it, from the item's number
TEXT = "- The thing works now\n- Finished when it ships"
def closes(i, by="home-front", **kw):
    return _wt_complete.stackshot_complete(SH(i), outcome="done", reason=kw.pop("reason", "all shipped"), outcome_text=kw.pop("outcome_text", TEXT), sender=by)
def named_told(since): return [t for t in close_told(since) if "is named by it" in t[2] or "are named in it" in t[2] or "is named in it" in t[2]]
def sink():
    buf = io.StringIO(); return buf, contextlib.redirect_stderr(buf)

def one(i, j, text, **kw):
    """Close item i with `text` as its outcome text, naming open item j (mover home-peer): → the named-item notices."""
    item(i, subject=f"[home] closed {i}"); item(j, needs=[PEER], mover="home-peer", subject=f"[home] open {j}", next="home-peer: do it")
    n0 = len(told); closes(i, outcome_text=text, **kw); return named_told(n0)

# ---- 1. completed
item(5001, subject="[home] closed names a completed one"); item(5002, status="completed", outcome="done", reason="x", needs=[PEER], mover="home-peer", next="", subject="[home] completed")
n0 = len(told); closes(5001, outcome_text=f"- Now {SH(5002)} behaves differently\n- Finished when it ships")
check("1 a completed named item is not told, though its id stands in a sentence that states a fact", named_told(n0) == [], named_told(n0))

# ---- 2. pointer lines
SKIPS = ("Duplicate of {}", "same as {}", "Superseded by {}.", "also reworded {}", "reworded my open items ({}, {})", "PRs: {}", "PRs: {}, {}",
         "{}, {} and {}", "[{}](https://x.invalid/a)", "https://x.invalid/a ({})", "Fixes {}", "Follow-up of {}", "Part of {}", "Closes {}", "Depends on {}", "Blocked by {}", "Related to {}", "Parent: {}", "Continues {}",
         "{}", "Tracking: {}", "See {}", "Refs {}", "Relates to {}", "\uc911\ubcf5: {}", "\uad00\ub828 \uc774\uc288 {}", "\uad00\ub828: {}", "\ucc38\uace0 {}", "\ucc38\uc870: {}", "\ub3d9\uc77c: {}", "\ub300\uccb4: {}",
         "{}\uc640 {}")
for k, line in enumerate(SKIPS, 1):
    ids = [SH(5100 + 4 * k)] + [SH(5101 + 4 * k + m) for m in range(line.count("{}") - 1)]
    got = one(5200 + k, 5100 + 4 * k, "- Shipped\n- " + line.format(*ids) + "\n- Finished when it ships")
    check(f"2 only in a pointer line, nobody told: {line}", got == [], got)
item(5190, subject="[home] closed names a fact line before a pointer line"); item(5191, needs=[PEER], mover="home-peer", subject="[home] open 5191", next="home-peer: do it")
n0 = len(told); closes(5190, outcome_text=f"- The cap was removed.\n- See {SH(5191)}\n- Finished when it ships")
check("2 a fact line, then a line that only points: the id stands only in the pointer line, nobody told", named_told(n0) == [], named_told(n0))

# ---- 3. a changed fact
TELLS = ("{} now behaves the same as before except the retry limit", "The retry in {} now stops after 3 tries, see https://x.invalid/a", "[{} now needs the new key](https://x.invalid/a)",
         "This supersedes the old plan, so {} must change", "We reworded the check; {} needs a new step", "Items: {} must now be redone", "PRs: the step of {} is now obsolete",
         "Fixes {} by removing the wait it rests on", "{} is obsolete, see https://x.invalid/a", "[{}](https://x.invalid/a) is obsolete", "Related: {} was dropped", "PRs: {} reverted", "blocked by {}, now cancelled",
         "depends on {} which was cancelled", "rides on {}, which was reverted", "Closes {} (limit now 10)", "Fixes {}: removes the cache", "Related: {} \ud55c\ub3c4\uac00 10\uc73c\ub85c \ubcc0\uacbd\ub428",
         "same as {}, but the limit is 10 now", "{} is obsolete", "made {} unnecessary", "The key door now passes /tty (groundwork for {})",
         # a pointer phrase at the end of a line that states a fact: stage 2 (the model check) judges these, the heuristic never skips them
         "the retired-mover case rides on {}", "the E3 fix waits at {}", "The release is now blocked by {}", "Will not do the export. Blocked by {}", "Dropped step 3; depends on {}",
         "Scope narrowed to mobile only, see {}", "Feature removed; closes {}", "Switched the default to 30s, fixes {}", "Limit raised to 10; related {}", "The step is now automatic, continues {}",
         "Premise false: the table is gone (closes {})", "\uc7ac\uc2dc\ub3c4\ub97c \uc81c\uac70\ud588\ub2e4 \ucc38\uace0 {}", "Migration cancelled \uc911\ubcf5 {}")
for k, line in enumerate(TELLS, 1):
    got = one(5400 + 2 * k, 5401 + 2 * k, "- " + line.format(SH(5401 + 2 * k)) + "\n- Finished when it ships")
    check(f"3 a line that states a changed fact tells: {line}", len(got) == 1 and got[0][0] == f"g{5401 + 2 * k}", got)
got = one(5300, 5301, f"- The key door and the relay now pass /tty and websocket live (groundwork for {SH(5301)})\n- Finished when it ships")
check("3 an id in a sentence that states a changed fact tells its mover", len(got) == 1 and got[0][0] == "g5301" and got[0][1] == PEER, got)
got = one(5310, 5311, f"- Duplicate of {SH(5311)}\n- The step of {SH(5311)} now runs first\n- Finished when it ships")
check("3 an id in a pointer line and in a fact sentence tells", len(got) == 1 and got[0][0] == "g5311", got)
item(5320, subject="[home] closed two texts"); item(5321, needs=[PEER], mover="home-peer", subject="[home] open 5321", next="home-peer: do it")
rw = rd(5320); rw["description"] = f"- Same as {SH(5321)}\n- Done when done"; (T / "store/g/5320.json").write_text(json.dumps(rw))
n0 = len(told); closes(5320, outcome_text=f"- {SH(5321)} must now be redone\n- Finished when it ships")
check("3 a pointer line in the description and a fact in the outcome text tells", len(named_told(n0)) == 1, named_told(n0))

print(("ok" if not fails else "FAILED") + f": close names lines scenario, {len(ran)} checks" + (f", {len(fails)} failed" if fails else "")); sys.stdout.flush(); os._exit(1 if fails else 0)
