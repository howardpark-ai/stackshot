"""Scenario test for the folded-open rule (audit/folded_open.py, service/audit_ticks._folded_tell_tick, run from the ten-minute audit tick; the daily run lists what is still open): an open item whose own words
say it was folded into another item that exists (an open line of next, a step status line, the newest timeline lines of its own mover), or whose open step names an item completed with outcome done since, tells its
mover once. The rule has no key of its own and is the same on every board where `[audit] enabled` is true. Fixture items in a temporary store (numbers 7 and 9 are made up), a fake clock, no live store, no network,
no message really sent.

  1  a folded line is flagged once: the mover alone is told, the text names the other item and its state and the two ways out, one History line, the item is not edited; a second tick says nothing; a changed
     named item is told again
  2  the same with Korean wording
  3  a negation reads nothing (English and Korean)
  4  a completed item never fires
  5  a named item that does not exist, or the item itself, reads nothing
  6  a step that names an item completed (done) after it was written is flagged; a step that waits on it, an item completed another way or before the step reads nothing
  7  two boards (two names): the rule fires on both, with the same text
  8  an audit that is off does nothing; the ten-minute tick runs the rule
  9  words that only quote the phrase read nothing: the description, a timeline line another writer wrote, a code span, a pull request number
  10 a parked item with a folded phrase is flagged; a parked item with a step on a completed item is not
  12 review fixes (front agent, glued ids, Korean verb forms, English phrases, done-elsewhere wording)
  11 the daily run's summary lists the still-open ids

Every rule that a guard decides is a probe that returns whether the rule held, run twice: as the code is (it must hold) and with that one guard reverted (it must fail)."""
import io, json, os, re, sys, pathlib, time, logging
SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _scratch, _instance
tmp = _scratch.mkdtemp(prefix="foldedopen-"); T = pathlib.Path(tmp)
toml = _instance.apply(pathlib.Path(STACK, "stackshot.example.toml").read_text(encoding="utf-8"))
toml = toml.replace('session_links = "~/.local/state/salamander/fleet"', 'session_links = ""', 1); assert 'session_links = ""' in toml
for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"),
                 ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"), ("project_touch", f"{tmp}/touch"), ("rules", f"{tmp}/RULES.md"), ("timezone", "Asia/Dubai")):
    toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
toml, n = re.subn(r'(?m)^prefixes = .*$', 'prefixes = ["[work] ", "[home] "]', toml); assert n == 1
toml, n = re.subn(r'(?m)^transcripts = .*$', f'transcripts = ["{tmp}/no-such-root", "{tmp}/transcripts"]', toml); assert n == 1
toml = _instance.set_person(toml)
toml, n = re.subn(r"(?m)^require_marks = true", "require_marks = false", toml); assert n == 1
toml, n = re.subn(r'(?m)^(\[audit\][^\n]*\n)enabled = false', r'\g<1>enabled = true', toml); assert n == 1
(T / "stackshot.toml").write_text(toml, encoding="utf-8")
(T / "RULES.md").write_text("# rules\n\n" + "- a rule the connector serves, long enough to count as a rulebook.\n" * 20, encoding="utf-8")
(T / "home/.claude/sessions").mkdir(parents=True)
os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off", HOME=str(T / "home"), STACKSHOT_FLEET_DIR=f"{tmp}/fleet"); os.environ.pop("STACKSHOT_URL", None)
for d in ("store/g", "fleet/a", "state", "brain/projects", "transcripts/-home-x", "cli"): (T / d).mkdir(parents=True)
NAMES = ("home-main", "builder-a", "builder-b")
U = {n: f"00000000-0000-4000-8000-0000000000{i:02d}" for i, n in enumerate(NAMES, 1)}
now0 = float(int(time.time()))
(T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "testbox", "claude": "1.0.0", "online": {"ok": True, "since": "2026-01-01T00:00:00Z"}}))
(T / "fleet/a/sessions.json").write_text(json.dumps({u: {"name": n, "machine": "a"} for n, u in U.items()}))
AGENTS = {"home-main": "the front", "builder-a": "builds the code", "builder-b": "builds and releases the code"}
(T / "store/projects.json").write_text(json.dumps({"pages": {"projects/alpha": {"title": "x", "name": "x", "org": "home", "tags": [], "type": "project", "session": "home-main", "status": "active", "board": [], "board_open": 0,
                                                                                 "agents": AGENTS, "back_agents": {n: m for n, m in AGENTS.items() if not n.endswith("-main")}}}}))
back = "".join(f"    {n}: {m}\n" for n, m in AGENTS.items() if not n.endswith("-main")); front = "".join(f"  {n}: {m}\n" for n, m in AGENTS.items() if n.endswith("-main"))
(T / "brain/projects/alpha.md").write_text(f"---\ntitle: projects/alpha\ndisplay-name: home-main\nagents:\n{front}  background:\n{back}---\n\n# alpha\n\n## Current state\n\nx\n\n<!-- timeline -->\n\n## Timeline\n", encoding="utf-8")
(T / "store/next-id").write_text("1"); (T / "store/anchors.json").write_text("{}")
DESC = "- A thing\n- It lives here\n- Done when done"
MIN = 60.0
fails = []; ran = []
def check(name, cond, got=None):
    ran.append(name)
    if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:500]}" if got is not None else ""))
sys.path.insert(0, STACK); sys.path.insert(0, os.path.join(STACK, "tools")); logging.disable(logging.INFO)
from stackshot.web import server, wiring
from stackshot.service import audit_ticks as audit_ticks_svc, messaging as _messaging, fleet_events as fleetev
from stackshot.service import handoff as handoff_svc, telling
from stackshot.service import answer as answer_svc, event_activity as event_activity_svc, wait_fixes as _wait_fixes_svc
from stackshot.web import publish as _web_publish
from stackshot.web.tools import anchors as _wt_anchors, route as _wt_route
from stackshot.core import config as _cfg, board_names as _bn
from stackshot.github import ghsync as _gh
from stackshot.waits import stall as ST
from stackshot.audit import audit_run as AR
try:
    from stackshot.audit import folded_open as FO
except ImportError:
    FO = None
_web_publish._publish = _wt_anchors._publish = _wt_route._publish = lambda: None
telling.PUSH = [sys.executable, "-c", "pass"]
class _Clock:
    t = None
    def __getattr__(self, n): return getattr(time, n)
    def time(self): return time.time() if self.t is None else self.t
CLK = _Clock(); wiring.time = answer_svc.time = event_activity_svc.time = _wait_fixes_svc.time = audit_ticks_svc.time = CLK
_cfg.CFG["audit"]["pattern_review"] = "off"
_cfg.CFG["audit"]["mode"] = "script"
sent = []
def fake_tell(gid, owner, note, tag="wake", result=None): sent.append((gid, owner, note, tag)); return None
telling.tell_woken = fake_tell
_messaging._message = lambda to, text, sender, auth="", origin="", fyi=False: (sent.append(("message", to, text, "message")), "delivered to " + to)[1]
fleetev.inbox_flag_send = lambda *a, **k: sent.append(("flag", "", "", "flag"))
handoff_svc.handoff_status = lambda who, idx=None: ("idle", now0 - 3600)
handoff_svc.handoff_pane = lambda who, idx=None: ""

def put(i, mover="builder-a", status="open", act=90, description=DESC, **meta):
    """An item on `mover`; its last real activity was `act` minutes before now0 (a completed one: when it was completed)."""
    base = {"owner": U["home-main"], "project": "projects/alpha", "next": f"{mover}: do the thing", "state": "doing", "needs": [mover], "mover": mover}
    base.update(meta)
    at = now0 - act * MIN
    (T / f"store/g/{i}.json").write_text(json.dumps({"id": str(i), "subject": f"[home] item {i}", "description": description, "status": status, "updated": at, "state_updated": at, "confirmed": at,
                                                       "activity": at, "written_at": at, "written_by": mover, "metadata": base}))
def rd(i): return json.loads((T / f"store/g/{i}.json").read_text())
def mt(i): return rd(i)["metadata"]
def wipe():
    for p_ in (T / "store/g").glob("*.json"): p_.unlink()
    sent.clear()
def tick(at=None, env=None):
    """One pass of the folded-open tell at `at` (default now0) → the ids told ([] when the pass does not exist)."""
    at = now0 if at is None else at
    CLK.t = at
    try: return audit_ticks_svc._folded_tell_tick(now=at, env=env)
    except AttributeError: return None
    finally: CLK.t = None
def to(name): return [x for x in sent if x[1] == U[name]]
def history(i): return [e["text"] for e in ST.log_of(mt(i))]
def found(i=7, front=None):
    try: return [f for f in FO.folded_findings({f"g{p.stem}": json.loads(p.read_text()) for p in (T / "store/g").glob("*.json")}, now0, None, front) if f["gid"] == f"g{i}"]
    except Exception: return None
class _Err:
    def __enter__(self): self.old, self.buf = sys.stderr, io.StringIO(); sys.stderr = self.buf; return self
    def __exit__(self, *a): sys.stderr = self.old
    @property
    def text(self): return self.buf.getvalue()
def mutated(patches, probe):
    old = [(o, n, getattr(o, n)) for o, n, _v in patches]
    for o, n, v in patches: setattr(o, n, v)
    try: return probe()
    finally:
        for o, n, v in old: setattr(o, n, v)
def rule(name, probe, patches):
    """The rule holds as the code is, and fails once `patches` revert it (a check that cannot fail proves nothing)."""
    try: held = probe()
    except Exception as e_: held = f"raised {e_!r}"
    check(name, held is True, held)
    if FO is None: return
    for o_, n_, _v in patches: getattr(o_, n_)
    try: broke = mutated(patches, probe)
    except Exception as e_: broke = f"raised {e_!r}"
    check(name + " [reverted: the check fails]", broke is not True, broke)
def silent(text, other_status="open", **kw):
    """Item 7 says `text` in its next; item 9 stands as given → nothing is told and nothing is found."""
    wipe(); put(9, mover="builder-b", status=other_status, **kw); put(7, next=f"builder-a: {text}")
    return tick() == [] and sent == [] and found() == []

# ================================================================ 1. a folded line is flagged once
wipe(); put(9, mover="builder-b"); put(7, next="builder-a: folded into item 9, close once 9 ships")
before = mt(7)["next"]
got = tick()
told = to("builder-a")
check("1 item 7 is flagged", got == ["g7"], got)
check("1 the mover alone is told, once, as a stall notice", len(told) == 1 and len(sent) == 1 and told[0][3] == "stall", sent)
text = told[0][2] if told else ""
check("1 the tell says what was read, the other item and its state", _gh.shown("g9") in text and "folded into item 9" in text and "still open" in text, text)
check("1 the tell gives the two ways out", "complete this item as superseded by" in text and "reword the step" in text, text)
check("1 one History line says what the audit read", len([h for h in history(7) if "folded into" in h and _gh.shown("g9") in h]) == 1, history(7))
check("1 the item is not edited: open, its next as written", rd(7)["status"] == "open" and mt(7)["next"] == before, rd(7)["status"])
n_sent = len(sent)
check("1 the second tick says nothing", tick(now0 + 10 * MIN) == [] and len(sent) == n_sent and len(history(7)) == 1, (sent, history(7)))
put(8, mover="builder-b")
d = rd(7); d["metadata"]["next"] = "builder-a: folded into item 8, close once 8 ships"; (T / "store/g/7.json").write_text(json.dumps(d))
check("1 a changed named item is told again", tick(now0 + 20 * MIN) == ["g7"] and len(sent) == n_sent + 1, sent)
check("1 nobody but the mover is told", all(x[1] == U["builder-a"] for x in sent), sent)

# ================================================================ 2. Korean wording
wipe(); put(9, mover="builder-b"); put(7, next="builder-a: item 9 \ud56d\ubaa9\uc73c\ub85c \ud569\ucce4\uc74c, 9\uac00 \ub05d\ub098\uba74 \ub2eb\uae30")
got = tick()
check("2 a Korean folded line is flagged once and the mover is told", got == ["g7"] and len(to("builder-a")) == 1 and tick(now0 + 10 * MIN) == [] and len(sent) == 1, (got, sent))
wipe(); put(9, mover="builder-b"); put(7, next="builder-a: item 9 \ud56d\ubaa9\uc740 7\ubc88 \ud56d\ubaa9\uacfc \uc911\ubcf5\ub428 \ub2eb\uae30")
check("2 a Korean duplicate line is flagged", tick() == ["g7"], sent)
wipe(); put(9, mover="builder-b"); put(7, next="builder-a: do the thing", work=[{"agent": "builder-a", "text": "item 9 \uc5d0 \ud761\uc218\ub428", "state": "in progress", "ts": now0 - 30 * MIN}])
check("2 a status line is read too", tick() == ["g7"], (found(), mt(7)))

# ================================================================ 3. a negation reads nothing
check("3 'not folded into' reads nothing", silent("not folded into item 9, keep going"))
check("3 'no longer' reads nothing", silent("no longer merged into item 9, keep going"))
check("3 'instead of' reads nothing", silent("instead of superseded by item 9, ship it here"))
wipe(); put(9, mover="builder-b"); put(7, next="builder-a: item 9 \ud569\uccd0\uc9c0\uc9c0\u0020\uc54a\uc74c")
check("3 a Korean negation reads nothing", tick() == [] and sent == [], sent)
rule("3 the guard decides it", lambda: silent("not folded into item 9, keep going"), [(FO, "_negated", lambda *a, **k: False)] if FO else [])

# ================================================================ 4. a completed item never fires
wipe(); put(9, mover="builder-b"); put(7, status="completed", next="builder-a: folded into item 9", outcome="done")
check("4 a completed item with the phrase reads nothing", tick() == [] and sent == [] and found() == [], sent)

# ================================================================ 5. no such item, or itself
check("5 a named item that does not exist reads nothing", silent("folded into item 99, close once it ships"))
wipe(); put(7, next="builder-a: folded into item 7")
check("5 the item itself reads nothing", tick() == [] and sent == [])

# ================================================================ 6. a step on a completed item
wipe(); put(9, mover="builder-b", status="completed", act=30, outcome="done"); put(7, act=90, next="builder-a: verify the export on item 9")
got = tick(); text = to("builder-a")[0][2] if to("builder-a") else ""
check("6 a step naming an item completed (done) after it was written is flagged", got == ["g7"] and len(to("builder-a")) == 1, (got, sent))
check("6 the tell says which item, with what outcome, and when", _gh.shown("g9") in text and "completed (done)" in text and "tick or drop the step" in text, text)
check("6 the second tick says nothing", tick(now0 + 10 * MIN) == [], sent)
check("6 a step that waits on it reads nothing", silent("waits on item 9 to finish", other_status="completed", act=30, outcome="done"))
check("6 'after' reads as a wait", silent("after item 9, verify the export", other_status="completed", act=30, outcome="done"))
check("6 an item completed another way reads nothing", silent("verify the export on item 9", other_status="completed", act=30, outcome="dropped"))
check("6 an item completed before the step was written reads nothing", silent("verify the export on item 9", other_status="completed", act=200, outcome="done"))
rule("6 the wait words decide it", lambda: silent("waits on item 9 to finish", other_status="completed", act=30, outcome="done"), [(FO, "_is_wait", lambda line: False)] if FO else [])

# ================================================================ 7. two boards
texts = {}
for name in ("alpha", "beta"):
    _bn_old = _bn._own_name; _bn._own_name = lambda name=name: name
    try:
        wipe(); put(9, mover="builder-b"); put(7, next=f"builder-a: folded into {name}#9, close once 9 ships")
        got = tick(); texts[name] = to("builder-a")[0][2] if to("builder-a") else ""
        check(f"7 board {name}: flagged once", got == ["g7"] and len(sent) == 1, (got, sent))
    finally: _bn._own_name = _bn_old
check("7 the text is the same on both boards", texts.get("alpha", "x").replace("projects/alpha", "P").replace("alpha", "<b>") == texts.get("beta", "y").replace("projects/alpha", "P").replace("beta", "<b>") and bool(texts.get("alpha")), texts)

# ================================================================ 8. audit off; the tick runs it
wipe(); put(9, mover="builder-b"); put(7, next="builder-a: folded into item 9, close once 9 ships")
_cfg.CFG["audit"]["enabled"] = False
try: r = audit_ticks_svc._silence_tick()
finally: _cfg.CFG["audit"]["enabled"] = True
check("8 an audit that is off does nothing", r is None and sent == [] and "folded_tell" not in mt(7) and history(7) == [], (r, sent))
with _Err() as e8:
    try: audit_ticks_svc._silence_tick()
    except Exception as ex: print(ex)
check("8 the ten-minute tick tells the mover", any(x[1] == U["builder-a"] and "folded into item 9" in x[2] for x in sent), (sent, e8.text[-400:]))

# ================================================================ 9. quoting the phrase
wipe(); put(9, mover="builder-b"); put(7, description="- A thing\n- It was folded into item 9 once, then split again\n- Done when done")
check("9 a description that only quotes the phrase reads nothing", tick() == [] and sent == [])
wipe(); put(9, mover="builder-b"); put(7, timeline=[{"at": now0 - 60 * MIN, "by": "builder-b", "text": "folded into item 9"}])
check("9 a timeline line another writer wrote reads nothing", tick() == [] and sent == [])
wipe(); put(9, mover="builder-b"); put(7, timeline=[{"at": now0 - 60 * MIN, "by": "builder-a", "text": "folded into item 9"}])
check("9 a timeline line its own mover wrote is read", tick() == ["g7"], found())
wipe(); put(9, mover="builder-b"); put(7, timeline=[{"at": now0 - 90 * MIN, "by": "builder-a", "text": "folded into item 9"}] + [{"at": now0 - (50 - i) * MIN, "by": "builder-a", "text": f"worked on step {i}"} for i in range(3)])
check("9 only the newest three timeline lines are read", tick() == [] and sent == [])
check("9 a code span reads nothing", silent("see the `folded into item 9` note, keep going"))
check("9 a pull request number is no item", silent("merged into PR #9 by the release step"))
check("9 'merged into main' names no item", silent("merged into main (item 9 is the release)"))

# ================================================================ 10. parked
wipe(); put(9, mover="builder-b"); put(7, next="builder-a: folded into item 9, close once 9 ships", hold=True)
check("10 a parked item with a folded phrase is flagged", tick() == ["g7"], (mt(7).get("hold"), found()))
wipe(); put(9, mover="builder-b", status="completed", act=30, outcome="done"); put(7, act=90, next="builder-a: verify the export on item 9", hold=True)
check("10 a parked item with a step on a completed item is not flagged", tick() == [] and sent == [])

# ================================================================ 12. review fixes: a front agent, an id glued to a particle, Korean verb forms only, the English phrases, the done-elsewhere wording
def flagged(text, **kw):
    """Item 7 says `text` in its next, item 9 is open → was it told (once)?"""
    wipe(); put(9, mover="builder-b"); put(7, next=f"builder-a: {text}", **kw)
    return tick() == ["g7"] and len(to("builder-a")) == 1
wipe(); put(9, mover="builder-b"); put(7, mover="home-main", next="home-main: folded into #9, close once 9 ships")
import stackshot.audit.audit_run as _arun
check("12 a front agent's item is not told", tick(env=_arun.Env(front=lambda who, project: who == "home-main")) == [] and sent == [], sent)
check("12 ...the pure rule skips a mover the front test names", found(front=lambda who, project: who == "home-main") == [] and len(found()) == 1, found())
wipe(); put(9, mover="builder-b"); put(7, next="builder-a: folded into #9, close once 9 ships")
check("12 ...and an item of a builder still is", tick() == ["g7"], sent)
check("12 an id glued to the Korean 'into' particle is flagged", flagged("#9\uc73c\ub85c\u0020\ud569\uccd0\uc84c\uc74c, close it"))
check("12 ...and with a space", flagged("#9 \uc73c\ub85c\u0020\ud569\uccd0\uc84c\uc74c, close it"))
check("12 a Korean noun phrase reads nothing: integration tests", silent("item 9 \ud1b5\ud569\u0020\ud14c\uc2a4\ud2b8 " + "\ub9c8\ubb34\ub9ac"))
check("12 ...replacement plan", silent("item 9 \ub300\uccb4\u0020\ubc29\uc548 " + "\uac80\ud1a0"))
check("12 ...duplicate check", silent("item 9 \uc911\ubcf5\u0020\uac80\uc0ac " + "\ud558\uae30"))
check("12 a Korean verb form is flagged: integrated", flagged("item 9 \ud1b5\ud569\ub428"))
check("12 ...replaced", flagged("item 9 \ub300\uccb4\ub428"))
check("12 ...duplicated", flagged("item 9 \uc911\ubcf5\ub428"))
check("12 'continued from' is no fold", silent("item 9 \uc5d0\uc11c\u0020\uc774\uc5b4 " + "\uc791\uc5c5"))
check("12 'covered by #9 tests' reads nothing", silent("covered by #9 tests, ship it"))
check("12 'replaced by item 9' reads nothing", silent("replaced by item 9 in the next release"))
check("12 'duplicate of' and 'superseded by' still read", flagged("duplicate of item 9, close it") and flagged("superseded by item 9, close it"))
wipe(); put(9, mover="builder-b", status="completed", act=30, outcome="done"); put(7, act=90, next="builder-a: verify the export on item 9")
tick(); text = to("builder-a")[0][2] if to("builder-a") else ""; hist = " ".join(history(7))
check("12 the done-elsewhere tell says the step may already be done, never 'folded' or 'superseded'", "may already be done" in text and "tick or drop" in text and "folded" not in text and "superseded" not in text, text)
check("12 ...and so does its History line", "may already be done" in hist and "tick or drop" in hist and "folded" not in hist and "superseded" not in hist, hist)

# ================================================================ 11. the daily listing
wipe(); put(9, mover="builder-b"); put(7, next="builder-a: folded into item 9, close once 9 ships")
fs = found(); line = AR.folded_text(fs) if hasattr(AR, "folded_text") else ""
check("11 the summary segment lists the still-open ids", _gh.shown("g7") in line and AR.folded_text([]) == "" if hasattr(AR, "folded_text") else False, line)

print(f"{len(ran) - len(fails)}/{len(ran)} checks passed")
sys.exit(1 if fails else 0)
