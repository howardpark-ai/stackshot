"""Scenario test for the item model's write guards (model_guards.py, step 1, PR 2) — fixture data, no live store, no network, no server socket.

A create or update is refused, with what is wrong and the fix, when it would leave an item wrong by the model (PR 1: dead | alive | waiting):

  1  an alive item whose mover is not the owner, a live session or the project's background agent (the model's defaults fill an unnamed one)
  2  a wait without its input (a time its wake, an anchor the anchor and event, an item its after, a relay its event) or with a post-wake mover that is none of those
  3  a time wait (a hold with a wake) with neither the owner's words (a stored quote that parks, waits, says until or names a date) nor a real date (wait_basis)
  4  filler (TBD, TBC, "?", a dash) in goal, next, ask, wait_event
  5  a wait with no end (an anchor, item or relay wait with neither ask_by nor a backstop wake)
  6  needs decision together with a park
  6b his state makes him the mover (the agent in then); 6c the way back when his wait ends, the server's own saves, and the start-up migration
  6d the mirror: the owner as mover needs his step (your-step) or his ask (your-call, needs decision); doing or queued with him as mover is refused, a waiting item, a close and a bookkeeping write are not judged
  7  a second mover in needs (two sessions, or decision plus a session); switchable by [model] one_mover
  8  a next line with no `<name>: ` (the owner, a session, the background agent)
  9  a next line that reads as a wait on an alive item (the precise list), with a negation passing and the broad list flagged (read from next; nothing is stored)
 10  the re-park test compares the structured fields only (a next or description edit neither resets nor stands for a change)
 11  an alarming word (leak, breach, exposed, quota, credential, kill) in subject, ask or next, with the everyday word

and the rest of the rule: a guard on a field runs when the write sets that field, the state invariants when it creates the item or sets a field that defines the state or the wait
(an old item's untouched fields never block an unrelated update); a close is never refused; [model] guards = false turns it all off; the report on the existing items counts what the
guards would refuse (read only) and the brief carries one line of it.

An item's old state word (doing, your-step, outside …) is fixture data here: no call sets or clears one any more (tests/retired_inputs_scenario.py); `step=` stores his step (your-step) and
needs=["decision"] with an ask his call, and the guards read the item as stored.

    tests/run-suite model_guards        → exit 0 / 1"""
import asyncio, contextlib, datetime, importlib.util, io, json, os, re, subprocess, sys, pathlib, tempfile, time, logging, hashlib
BID_A = 9166
BID_B = 9167
SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _scratch, _instance, _env
tmp = _scratch.mkdtemp(prefix="mguardtest-"); T = pathlib.Path(tmp)
toml = _instance.apply(_instance.base_toml(), owner=True, keywords=True)
# never the host's transcripts
# this suite is about what the guards judge in the text written, its writes replace next wholesale; the checklist has its own suite: checklist
_env.write(tmp, toml, prefixes=True, transcripts=("no-such-root", "transcripts"), require_marks=False)
for d in ("store/a", "store/g", "fleet/a", "state/anchor-hub", "brain/projects", "transcripts/-home-x"): (T / d).mkdir(parents=True)
NAMES = ("home-owner", "home-stew", "team-back", "home-front", "home-other", "home-peer", "home-lost", "home-beta-front")
U = {n: f"00000000-0000-4000-8000-00000000000{i}" for i, n in enumerate(NAMES, 1)}
now0 = time.time()
ZONE_OFFSET = 4 * 3600.0                             # the instance timezone (the config's `timezone` above): UTC+4, no DST
DAY = 86400.0
(T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "testbox", "claude": "1.0.0"}))
(T / "fleet/a/sessions.json").write_text(json.dumps({u: {"name": n, "machine": "a", **({"gone": "2026-01-01T00:00:00Z"} if n == "home-lost" else {})} for n, u in U.items()}))
def proj(session, agents, back):
    return {"title": "x", "name": "x", "org": "home", "tags": [], "type": "project", "session": session, "status": "active", "board": [], "board_open": 0, "agents": agents, "back_agents": back}
# alpha: front home-front; background team-back, home-other and home-idle (listed, no pane running); beta: background home-beta-bg (listed, no pane running)
(T / "store/projects.json").write_text(json.dumps({"pages": {
    "projects/alpha": proj("home-stew", {"home-front": "the front", "team-back": "the back", "home-other": "the other", "home-idle": "listed, no pane"}, {"team-back": "the back", "home-other": "the other", "home-idle": "listed, no pane"}),
    "projects/beta": proj("home-beta-front", {"home-beta-front": "the front", "home-beta-bg": "listed, no pane"}, {"home-beta-bg": "listed, no pane"})}}))
(T / "brain/projects/alpha.md").write_text("---\ntitle: Alpha\ndisplay-name: home-stew\nagents:\n  home-front: the front\n  background:\n    team-back: the back\n    home-other: the other\n    home-idle: listed, no pane\n---\n\n# Alpha\n")
(T / "brain/projects/beta.md").write_text("---\ntitle: Beta\ndisplay-name: home-beta-front\nagents:\n  home-beta-front: the front\n  background:\n    home-beta-bg: listed, no pane\n---\n\n# Beta\n")
(T / "store/next-id").write_text("900"); (T / "store/anchors.json").write_text("{}")
DESC = "- A thing\n- It lives here\n- Done when done"
def item(i, owner=None, status="open", su=None, letter="a", subject=None, desc=None, **meta):
    su = now0 - 10 * DAY if su is None else su
    base = {"owner": owner or U["home-front"], "project": "projects/alpha", "next": "home-front: do the thing"}
    base.update(meta)
    (T / f"store/{letter}/{i}.json").write_text(json.dumps({"id": str(i), "subject": subject or f"[home] item {i}", "description": desc or DESC, "status": status,
                                                              "updated": su, "state_updated": su, "confirmed": su, "metadata": base}))
def rd(i, letter="a"): return json.loads((T / f"store/{letter}/{i}.json").read_text())
fails = []; ran = []
def check(name, cond, got=None):
    ran.append(name)
    if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:900]}" if got is not None else ""))
def refused(name, f, *want, none=()):
    try:
        out = f(); check(name, False, out)
    except Exception as e:
        check(name, all(w in str(e) for w in want) and not any(w in str(e) for w in none), str(e))
sys.path.insert(0, STACK); logging.disable(logging.INFO)
from stackshot.service import gates; from stackshot.web import server; from stackshot.service import owner_words as _owner_words; from stackshot.web.tools import anchors as _wt_anchors; from stackshot.web.tools import route as _wt_route; from stackshot.web.tools import brief as _wt_brief; from stackshot.web.tools import complete as _wt_complete; from stackshot.web.tools import create as _wt_create; from stackshot.web.tools import get as _wt_get; from stackshot.service import writes; from stackshot.waits import waiting as W; from stackshot.model import model; from stackshot.model import model_guards as mg
from stackshot.service import answer as answer_svc
from stackshot.web.tools import notes as _notes_tool
from stackshot.service import update as _update_svc
from stackshot.service import store as _service_store
from stackshot.github import ghsync as _gh
from stackshot.anchors import anchors as _anc
from stackshot.fleet import sessions_registry as _fleet_sessions_registry
from stackshot.core import config as _cfg
from stackshot.web import publish as _web_publish
from stackshot.web import page_debts as _web_page_debts
from stackshot.service import migrations as migsvc
from stackshot.service import telling
from stackshot.model import draft as _draft
from stackshot.model import ask_leaves as _askl
from stackshot.waits import waiting as _WT  # the wait is stored as one date, until: these read it as the old fields were read
hd_ = lambda m: bool(m.get("hold") or _WT.stored_until(m))
wk_ = lambda m: _WT.wake_value(m)
ab_ = lambda m: _WT.stored_until(m) or m.get("ask_by")
_env.no_publish()
_web_page_debts._owing_note = lambda debtor: ""
_env.notices()
telling.front_sender = lambda who: False      # kept stubbed: this suite sets a reminder wake on an alive item another session moves, as home-front, to touch a state field; the real front test would refuse it (suite watch covers the rule)
ST = T / "state/waiting.json"
ST.parent.mkdir(parents=True, exist_ok=True); ST.write_text(json.dumps({"baseline": now0 - 100 * DAY, "seen": {}, "reported": []}))
day = lambda n: time.strftime("%Y-%m-%d", time.gmtime(now0 + n * DAY + ZONE_OFFSET))
hrs = lambda n: time.strftime("%Y-%m-%d %H:%M", time.gmtime(now0 + n * 3600 + ZONE_OFFSET))      # an expected_by n hours after the suite started (a time of day)
BACK, OTHER, FRONT, IDLE = "team-back", "home-other", "home-front", "home-idle"
OWN = model.item_person().name
FUT = day(5)
ASK = "Decide: ship the thing now · Recommend: yes · Stakes: a week of delay · By: no date"
mt = lambda i, letter="a": rd(i, letter)["metadata"]
raw = lambda i, letter="a": (T / f"store/{letter}/{i}.json").read_text()
def upd(i, **kw): return _update_svc._update(f"a{i}", sender="home-front", **kw)
def refused_nw(name, i, f, *want, none=()):
    was = raw(i); refused(name, f, *want, none=none); check(name + " (nothing written)", raw(i) == was, None)
def set_cfg(**kw):
    _cfg.CFG["model"] = {"rebullet_machines": ["box-a"], "wait_alias_until": "2099-12-31", **kw}      # the example-owner instance lists box-a and holds the alias window open (tests/_instance.py); a suite that sets [model] whole keeps it
set_cfg()

# ================================================================ the words (pure)
check("filler: TBD, TBC, tba, a question mark, dashes, dots and \"to be determined\" are placeholders",
      all(mg.is_filler(x) for x in ("TBD", "tbc", "TBA.", "?", "??", "—", "-", "...", "…", "To be determined", "(TBD)")), None)
check("filler: …a sentence that only mentions one, a real word and an empty value are not", not any(mg.is_filler(x) for x in ("TBD by Robin's reply", "Ship it", "a?", "", "tbd-list is built")), None)
check("filler: a next line is judged after its `<name>:`, an ask by its parts, a goal as one value",
      mg.filler_in("next", "home-front: do x\n- Oliver: TBD") == "- Oliver: TBD" and mg.filler_in("next", "home-front: do x") == ""
      and mg.filler_in("ask", "Decide: TBD · Recommend: yes · Stakes: low · By: no date").startswith("Decide") and mg.filler_in("ask", ASK) == ""
      and mg.filler_in("goal", "TBC") == "TBC" and mg.filler_in("wait_event", "?") == "?", None)
check("alarm: each word and its everyday word, any case, word-bounded",
      mg.alarm_in("a leak in the cache") == ("leak", "leftover files") and mg.alarm_in("Credentials rotated") == ("Credentials", "sign-in") and mg.alarm_in("the port is exposed") == ("exposed", "visible")
      and mg.alarm_in("quota hit")[1] == "limit or disk space" and mg.alarm_in("a data breach")[1] == "access problem" and mg.alarm_in("kill the pane") == ("kill", "stop")
      and mg.alarm_in("killed it")[1] == "stopped" and mg.alarm_in("a killer feature") == ("", "") and mg.alarm_in("no problem") == ("", "") and mg.alarm_in("leakage") == ("", ""), None)
check("alarm: a code span and a link are not prose", mg.alarm_in("run `kill -9 12`") == ("", "") and mg.alarm_in("see https://x.example/quota/exposed") == ("", ""), None)
PRECISE = ["home-front: wait for the PR to merge", "home-front: waiting on Robin", "home-front: blocked on board#12", "home-front: blocked by the review", "home-front: do it until 2026-11-02",
           f"home-front: keep going until board#{BID_A}", "home-front: hold it until #12", "home-front: park until Monday", "home-front: once the PR lands, ship", "home-front: once it merges tell Robin",
           "home-front: once Robin replies", "home-front: on hold", "home-front: 返信待機中", "home-front: 返信を待つ予定", "home-front: Wait until the build is done", "home-front: until Nov 12th",
           "home-front: the item waits for the PR 12 release", "home-front: hold the merge until PR 12 merges", "home-front: ship after PR 12 releases", "home-front: deploy after the PR is released", "home-front: stay put until PR 12 has been merged", "home-front: waiting on PR 12 to merge", "home-front: after PR 12 merges", "home-front: blocked on the release", "home-front: waits for the PR", "home-front: once it lands"]
check("next wait: every line of the precise list is caught", all(mg.wait_lines(x)[0] for x in PRECISE), [x for x in PRECISE if not mg.wait_lines(x)[0]])
NEG = ["home-front: no waiting for a slot", "home-front: not blocked on anything", "home-front: never wait for it", "home-front: there is no need to wait for the build", "home-front: we are not waiting on Robin"]
check("next wait: a negation passes", not any(mg.wait_lines(x)[0] for x in NEG), [x for x in NEG if mg.wait_lines(x)[0]])
OWN_ = "Oliver: which address the form gives as current while the family stays put until Dec 6th"
check("next wait: the line the server made for the owner from an ask (own_step) is not read, however it ends; the same words with no record, a session's line, and a mover's wait line beside it are",
      mg.wait_lines(OWN_, OWN_) == ([], []) and mg.wait_lines(f"- {OWN_}", OWN_)[0] == [] and mg.wait_lines(OWN_)[0] and mg.wait_lines(OWN_, "Oliver: another step")[0]
      and [h[0] for h in mg.wait_lines(f"home-front: waiting until 09:00\n{OWN_}", OWN_)[0]] == ["home-front: waiting until 09:00"], (mg.wait_lines(OWN_, OWN_), mg.wait_lines(OWN_)))
h, b = mg.wait_lines("home-front: run it when ready\nhome-front: merge after the review\nhome-front: once done, ship\nhome-front: poll until it passes")
check("next wait: the broad list (when, once, after, until) is not a hit, and is named", not h and b == ["when", "after", "once", "until"], (h, b))
check("next wait: a plain action is neither; a code span and a server note are not read", mg.wait_lines("home-front: ship the fix\n(server: waiting for a recycle)\nhome-front: run `until true; do :; done`") == ([], []), mg.wait_lines("home-front: ship the fix\n(server: waiting for a recycle)\nhome-front: run `until true; do :; done`"))
check("next openers: the name before the colon; a list marker and bold marks are skipped; a sub-line and a note are not lines",
      mg.next_openers("home-front: do x\n- Oliver: run `cmd`\n**Oliver:** go\ndo the thing\n  - sub step\n(a note)\n\nRun the fix now: x") == [("home-front: do x", "home-front"), ("- Oliver: run `cmd`", "Oliver"), ("**Oliver:** go", "Oliver"),
                                                                                                                   ("do the thing", ""), ("Run the fix now: x", "")], mg.next_openers("home-front: do x\n- Oliver: run `cmd`\n**Oliver:** go\ndo the thing\n  - sub step\n(a note)\n\nRun the fix now: x"))
check("next openers: a role in parentheses after the name is not part of the name; a name that is only a label is no actor (write checks); the hint names the label or the missing space",
      mg.next_openers("home-agent (builder): do x\nKim (the vendor): send") == [("home-agent (builder): do x", "home-agent"), ("Kim (the vendor): send", "Kim")]
      and mg.not_actor("Status") and mg.not_actor(" NOTE ") and not mg.not_actor("Kim") and not mg.not_actor("Updates team") and not mg.not_actor("")
      and mg.line_hint("Status: ok").startswith("`Status:` is a label") and mg.line_hint("home-agent:do it").startswith("put a space after the colon") and mg.line_hint("see https://x.org/a") == "" and mg.line_hint("plain words") == "",
      (mg.line_hint("Status: ok"), mg.line_hint("home-agent:do it")))
check("words: a quote that parks, waits, says until or names a date has wait words; \"go ahead\" has none",
      all(mg.has_wait_words(x) for x in ("park it until next week", "wait for Robin", "Jan 9th 2099 is fine", "2026-11-03", "来週まで保留", "postpone it", "tomorrow", "on Mon")) and not any(mg.has_wait_words(x) for x in ("go ahead", "Approve", "yes", "")), None)

# ================================================================ 1. an alive item names a mover who can move it
item(60, needs=[])
refused_nw("1 mover: an unknown session is refused, with the fix", 60, lambda: upd(60, mover="home-nobody"), "Refused:", "a60", "is alive", "home-nobody", "no session the registry or the fleet knows", "mover=<that name>", "live session")
refused_nw("1 mover: a session whose pane is gone is refused", 60, lambda: upd(60, mover="home-lost"), "home-lost", "pane is gone")
upd(60, mover="home-peer")
check("1 mover: a live session that no page names is a mover", mt(60)["mover"] == "home-peer", mt(60))
upd(60, mover="Oliver", step="gh pr merge 241 --squash")
check("1 mover: the owner is a mover (stored as the instance names him), with his step", mt(60)["mover"] == OWN and mt(60)["state"] == "your-step", mt(60))
set_cfg(handoff=False)      # a listed background agent with no pane is a mover for the guards; the hand-off's send-time guard (handoff suite) would refuse it
item(59, needs=[])
upd(59, mover=IDLE)
set_cfg()
check("1 mover: a background agent the project's page lists is a mover though no pane of it runs", mt(59)["mover"] == IDLE, mt(59))
refused_nw("1 mover: …a background agent of another project, with no pane, is not", 60, lambda: upd(60, mover="home-beta-bg"), "home-beta-bg", "no session the registry or the fleet knows")
item(61, owner=U["home-lost"], needs=[])
upd(61, wake=FUT)
check("1 mover: an unnamed mover defaults to the project's builder (never the creator, whose pane is gone here), which passes", wk_(mt(61)) == FUT and "mover" not in mt(61), mt(61))
upd(61, mover=BACK, wake=FUT)
check("1 mover: …naming a valid mover in the same write stores it", mt(61)["mover"] == BACK and wk_(mt(61)) == FUT, mt(61))
item(62, owner=U["home-lost"], needs=[], mover="home-nobody")
refused_nw("1 mover: a stored mover that is no one is refused when a state field is set (a backstop wake)", 62, lambda: upd(62, wake=FUT), "home-nobody")
refused("1 mover: a create with a mover that is no one is refused and writes nothing",
        lambda: _wt_create._create(subject="[home] mover create", description=DESC, project="projects/alpha", owner="home-front", next="home-front: go", mover="home-nobody"), "this item is alive", "home-nobody")
check("1 mover: …nothing was written", not any(json.loads(p.read_text())["subject"] == "[home] mover create" for p in (T / "store").glob("*/*.json")), None)
# the registry: retired and live rows (a fake of sessions_registry, as the fleet tool writes it)
class FakeReg:
    rows = {"s-ret": {"id": "s-ret", "name": "home-ret", "state": "retired"}, "s-live": {"id": "s-live", "name": "home-reglive", "state": "live"}}
    def available(self): return True
    def resolve(self, x): return next((k for k, r in self.rows.items() if x in (k, r["name"])), None)
    def row(self, x): k = self.resolve(x); return dict(self.rows[k]) if k else None
    def display_name(self, x): r = self.row(x); return r["name"] if r else None
    def names_of(self, x): r = self.row(x); return [r["name"]] if r else []
    def all_names(self): return {k: r["name"] for k, r in self.rows.items()}
    def load(self): return type("L", (), {"rows": self.rows})()
real_sr = mg._sr; mg._sr = FakeReg()
c0 = mg.Ctx()
check("1 mover: the registry's retired row is no mover, its live row is (a fleet pane is not needed)", c0.session_state("home-ret") == "retired" and "retired session" in c0.mover_problem("home-ret", "projects/alpha")
      and c0.mover_problem("home-reglive", "projects/alpha") == "" and c0.session_state("home-nobody") == "unknown", (c0.session_state("home-ret"), c0.session_state("home-reglive")))
mg._sr = real_sr
check("1 mover: a cloud session (cse_ id) is accepted, and with no registry and no heartbeat at all nothing can be judged", mg.Ctx().session_state("cse_abc") == "cloud"
      and (lambda c: (setattr(c, "_rows", {}), c.session_state("home-x"))[1])(mg.Ctx()) == "blind", None)

# ================================================================ 2. a wait names its input and its post-wake mover
item(63, needs=[BACK])
refused_nw("2 wait: an anchor wait names its anchor and its event, and has an end", 63, lambda: upd(63, wait_kind="anchor"), "waits on an anchor event", "names its anchor", "wait_anchor=<url>", "the event it expects", "wait_event=")
refused_nw("2 wait: …the event is missing", 63, lambda: upd(63, wait_kind="anchor", wait_anchor="https://github.com/x/y/pull/1", ask_by=FUT), "the event it expects", none=("names its anchor",))
_anc.save({"projects/alpha": [{"url": "https://github.com/x/y/pull/1", "items": None, "added": now0, "by": "x"}]})      # the anchor is on the project's list (a wait on an unlisted one is refused: the anchor_lookups suite's anchor_wait_refusal part)
upd(63, wait_kind="anchor", wait_anchor="https://github.com/x/y/pull/1", wait_event="merged", ask_by=FUT)
check("2 wait: …anchor, event and an end pass; the item reads as waiting on the anchor", model.derive(_service_store._load("a63")).wait.kind == "anchor" and ab_(mt(63)) == FUT, mt(63))
item(64, needs=[BACK])
refused_nw("2 wait: an item wait names the items it waits after", 64, lambda: upd(64, wait_kind="item", ask_by=FUT), "another item's close", "after=[\"board#N\"]")
upd(64, wait_kind="item", after=["a63"], ask_by=FUT)
check("2 wait: …with its after and an end it passes", mt(64)["after"] == ["a63"], mt(64))
item(65, needs=[BACK])
refused_nw("2 wait: a relay wait names the party or event", 65, lambda: upd(65, wait_kind="relay", ask_by=FUT), "news only", "wait_event=<who or what>")
upd(65, wait_kind="relay", wait_event="Robin's reply on the contract", ask_by=FUT)
check("2 wait: …with its event and an ask-by day it passes (the post-wake mover defaults to the owner)", mt(65)["wait_kind"] == "relay" and model.derive(_service_store._load("a65")).wait.mover == OWN, mt(65))
item(66, needs=[BACK])
item(166, needs=[BACK])
out = upd(166, wait_kind="time")
check("2 wait: a time wait with no date is not refused: until is taken (tomorrow when nothing gives one) and the reply says so", W.stored_until(mt(166)) and "wait_kind=time came with no date" in out and "set to tomorrow" in out, (out[-300:], mt(166)))
refused_nw("2 post-wake mover: a post-wake mover that is no one is refused, with the fix", 66, lambda: upd(66, wait_kind="relay", wait_event="Robin", ask_by=FUT, mover="home-nobody"),
           "the mover who takes it then, home-nobody", "no session the registry or the fleet knows", "Set mover=<")
refused_nw("2 post-wake mover: …one whose pane is gone is refused too", 66, lambda: upd(66, wait_kind="relay", wait_event="Robin", ask_by=FUT, mover="home-lost"), "home-lost", "pane is gone")
upd(66, wait_kind="relay", wait_event="Robin", ask_by=FUT, mover="home-peer")
check("2 post-wake mover: …a live session passes", mt(66)["mover"] == "home-peer", mt(66))
item(67, owner=U["home-lost"], needs=[])
upd(67, wait_kind="item", after=["a63"], ask_by=FUT)
check("2 post-wake mover: an unnamed one defaults like a mover, to the project's builder, which passes", mt(67)["wait_kind"] == "item" and "mover" not in mt(67), mt(67))
upd(67, wait_kind="relay", wait_event="Robin", ask_by=FUT)
check("2 post-wake mover: …a relay's default is the owner, who always passes", mt(67)["wait_kind"] == "relay", mt(67))

# ================================================================ 3. a time wait carries his words or a real date
item(68, needs=[BACK])
refused_nw("3 snooze: a hold with a wake and no reason is refused, saying what counts", 68, lambda: upd(68, hold=True, wake=day(3)), "waits on a time (until", "no reason", "wait_basis=", "Acked-by", "set no date")
item(476, needs=[BACK])
try:
    upd(476, wait_kind="time", wake=day(3)); near_msg = ""
except Exception as e_:
    near_msg = str(e_)
check("3 snooze: a park stated by wait_kind within the cap says it needs his recorded words (a basis sent with such a date is dropped), and shows no call with a basis", "no reason" in near_msg and "needs Oliver's recorded words" in near_msg and "is dropped" in near_msg and "send the same call again" not in near_msg and "hold=true" not in near_msg, near_msg[-400:])
try:
    upd(68, hold=True, wake=day(3)); snooze_msg = ""
except Exception as e_:
    snooze_msg = str(e_)
snooze_call = re.search(r'send the same call again with (wait_basis="<what the window collects> ends [0-9-]+")\.', snooze_msg)
check("3 snooze: …the refusal shows the call with wait_basis added, ending on the wake's day", bool(snooze_call) and snooze_call.group(1).endswith(f'ends {day(3)}"'), snooze_msg[-300:])
upd(68, hold=True, wake=day(3), wait_basis=snooze_call.group(1).split('"')[1].replace("<what the window collects>", "the soak") if snooze_call else "")
check("3 snooze: …sent again as shown (the window's words filled in), the park goes through and stores the basis", hd_(mt(68)) is True and mt(68).get("wait_basis", {}).get("text", "").startswith("the soak ends"), mt(68))
upd(68, wait_basis=f"vendor visit booked for {day(4)}")
check("3 snooze: …a real date (wait_basis) stands for it, at any length (the cap is not what asks)", mt(68)["wait_basis"]["text"].startswith("vendor visit") and hd_(mt(68)) is True, mt(68))
item(69, needs=[BACK], answers=[{"ts": time.time(), "kind": "comment", "text": "park it until next week, nothing to do now", "via": "board"}])
upd(69, hold=True, wake=day(3))
check("3 snooze: …his words on the item (a board comment that parks) stand for it, and the quote is stored with the wake", mt(69)["cap_ok"]["wake"] == day(3) and "park it until next week" in mt(69)["cap_ok"]["quote"], mt(69))
item(70, needs=[BACK], answers=[{"ts": time.time(), "kind": "decision", "text": "go ahead", "via": "board"}])
refused_nw("3 snooze: …his words with no park, wait, until or date word do not", 70, lambda: upd(70, hold=True, wake=day(3)), "no reason")
item(71, needs=[BACK])
upd(71, wake=day(3))
check("3 snooze: a wake alone on an alive item is the mover's backstop, not a wait: not refused", wk_(mt(71)) == day(3) and "hold" not in mt(71), mt(71))
item(72, needs=[BACK], answers=[{"ts": time.time(), "kind": "comment", "text": "park it until Jan 9th 2099", "via": "board"}])
upd(72, hold=True, wake=day(20))
check("3 snooze: a wake past the cap on his words still works and now keeps his quote", mt(72)["cap_ok"]["wake"] == day(20) and "Jan 9th 2099" in mt(72)["cap_ok"]["quote"], mt(72))
item(73, needs=[BACK], hold=True, wake=day(4), cap_ok={"wake": day(4), "by": "a board answer", "quote": "ok", "source": "x"})
refused_nw("3 snooze: a stored quote with no wait words is no reason when the wake is set again", 73, lambda: upd(73, wake=day(5)), "no reason")
item(74, needs=[BACK], hold=True, wake=day(4), cap_ok={"wake": day(4), "by": "a board answer", "quote": "hold it until the 4th", "source": "x"})
upd(74, description="- A thing\n- It lives here, changed\n- Done when done")
check("3 snooze: …a stored reason stands: an unrelated update of the held item passes", wk_(mt(74)) == day(4), mt(74))
set_cfg(guards=False)
item(75, needs=[BACK])
upd(75, hold=True, wake=day(3))
check("3 snooze: with [model] guards = false the same write passes (the switch)", hd_(mt(75)) is True, mt(75))
set_cfg()

# a wake more than a year out: the hint to send the same call again with a basis must be a call the basis gate takes (it takes no wake further out than a year), so none is shown for it
_waiting_cfg = _cfg.CFG.setdefault("waiting", {}); _was_owner_cap = _waiting_cfg.get("cap_needs_owner")
try:
    _waiting_cfg["cap_needs_owner"] = False          # the cap is not what refuses a far wake first
    for n_, days_ in ((430, 400), (431, 300)):
        item(n_, needs=[BACK])
        try:
            upd(n_, hold=True, wake=day(days_)); far_msg = ""
        except Exception as e_:
            far_msg = str(e_)
        hint_ = re.search(r'send the same call again with wait_basis="(<what the window collects> ends [0-9-]+)"', far_msg)
        if days_ > 365:
            check("3 snooze: a wake more than a year out is refused for its reason and shows no call to send again that the basis gate would refuse", "no reason" in far_msg and not hint_ and "at most 365 days out" in far_msg, far_msg[-400:])
            try:
                upd(n_, hold=True, wake=day(days_), wait_basis=f"the soak ends {day(days_)}"); far_ok_ = True
            except Exception as e_:
                far_ok_ = False
            check("3 snooze: …a basis is indeed refused for such a wake", far_ok_ is False, None)
        else:
            check("3 snooze: a wake inside the year shows the call to send again", bool(hint_), far_msg[-400:])
            upd(n_, hold=True, wake=day(days_), wait_basis=hint_.group(1).replace("<what the window collects>", "the soak") if hint_ else "")
            check("3 snooze: …and the shown call, with the window's words filled in, goes through", hd_(mt(n_)) is True and mt(n_).get("wait_basis", {}).get("text", "").startswith("the soak ends"), mt(n_))
finally:
    if _was_owner_cap is None: _waiting_cfg.pop("cap_needs_owner", None)
    else: _waiting_cfg["cap_needs_owner"] = _was_owner_cap

# a wake sent with a wait_basis the update tool drops is parked by the write as the same wake sent alone is (the date-only park reads the call after the drop)
PARK_STEP = f"{BACK}: on {day(3)} rotate the key"          # the only open step waits for the wake's own day
item(432, needs=[BACK], next=""); item(433, needs=[BACK], next="")
out_alone = _update_svc._update("a432", sender=BACK, next=PARK_STEP, wake=day(3), wait_reason="the vendor replies after that date")
out_basis = _update_svc._update("a433", sender=BACK, next=PARK_STEP, wake=day(3), wait_basis=f"the vendor visits {day(3)}", wait_reason="the vendor replies after that date")
park_keys = ("hold", "wait_kind", "wake", "until", "phase", "waits_on")
check("3 snooze: a wake alone with a step that waits for it is parked by the write", out_alone.count("(parked: until") == 1 and hd_(mt(432)) is True and bool(W.basis_of(mt(432))), (out_alone[-300:], mt(432)))
check("3 snooze: …and the same call with a basis the tool drops is parked the same way, the basis the wake's own reason", out_basis.count("(parked: until") == 1 and {k: mt(432).get(k) for k in park_keys} == {k: mt(433).get(k) for k in park_keys} and "vendor visits" not in str(mt(433).get("wait_basis")), (out_basis[-300:], mt(433)))

# ================================================================ 4. filler
item(76, needs=[BACK])
refused_nw("4 filler: a next line that is TBD", 76, lambda: upd(76, next="home-front: TBD"), "next holds a placeholder", "write the real next")
refused_nw("4 filler: a goal that is TBC", 76, lambda: upd(76, goal="TBC"), "goal holds a placeholder")
refused_nw("4 filler: a wait_event that is a question mark", 76, lambda: upd(76, wait_kind="relay", wait_event="?", ask_by=FUT), "wait_event holds a placeholder")
refused_nw("4 filler: a next line that is a dash", 76, lambda: upd(76, next="home-front: —"), "placeholder")
upd(76, next="home-front: TBD is what the schema doc says, so read it", goal="The thing ships")
check("4 filler: …a sentence that mentions TBD is not a placeholder", mt(76)["goal"] == "The thing ships", mt(76))
refused("4 filler: a create with a placeholder next is refused", lambda: _wt_create._create(subject="[home] filler create", description=DESC, project="projects/alpha", owner="home-front", next="home-front: TBD"), "next holds a placeholder")

# ================================================================ 5. a wait has an end
item(77, needs=[BACK])
item(177, needs=[BACK])
out = upd(177, wait_kind="anchor", wait_anchor="https://github.com/x/y/pull/1", wait_event="merged")
check("5 end: an anchor wait with no date is not refused: until is taken and the reply says so", W.stored_until(mt(177)) and "wait_kind=anchor came with no date" in out and "wake" not in mt(177) and "ask_by" not in mt(177), (out[-300:], mt(177)))
upd(77, wait_kind="anchor", wait_anchor="https://github.com/x/y/pull/1", wait_event="merged", wake=FUT)
check("5 end: …a backstop wake is its end (it stays a wake beside an event wait)", wk_(mt(77)) == FUT and "hold" not in mt(77), mt(77))
item(78, needs=[BACK])
item(178, needs=[BACK])
out = upd(178, wait_kind="item", after=["a77"])
check("5 end: an item wait with no date is not refused: until is taken and the reply says so", W.stored_until(mt(178)) and "wait_kind=item came with no date" in out and mt(178)["after"] == ["a77"], (out[-300:], mt(178)))
item(188, needs=[BACK])
out = upd(188, wait_kind="relay", wait_event="Robin")
check("5 end: a relay wait with no date is not refused: until is its ask-by day and the reply says so", W.stored_until(mt(188)) and "wait_kind=relay came with no date" in out and "ask_by" not in mt(188), (out[-300:], mt(188)))
out = upd(188, wait_kind="item", after=["a77"])
check("5 end: …a date held for one kind moves with the wait to another kind", mt(188)["wait_kind"] == "item" and W.stored_until(mt(188)) and "came with no date" not in out, (out[-300:], mt(188)))
item(79, needs=[BACK], state="outside", wait_event="Acme legal", ask_by=day(6))
upd(79, wake=FUT)
check("5 end: a legacy outside item's ask_by is its end (a write that touches a state field passes)", wk_(mt(79)) == FUT, mt(79))

# ================================================================ 6. decision with a hold
item(80, needs=[BACK])
refused_nw("6 decision + hold: needs decision with a hold is refused, and the refusal says the way: hand the item to a session, hold with him as the mover, the ask and options come back", 80,
           lambda: upd(80, needs=["decision"], ask=ASK, hold=True, wake=day(3), wait_basis=f"visit on {day(4)}"),
           "needs holds decision together with a park", "needs=[<session>]", "mover=", "its ask, if it had one", "clear_hold=true", none=("an ask for later is a time wait",))
upd(80, needs=["decision"], ask=ASK)
check("6 decision + hold: …a decision without the hold passes", "decision" in mt(80)["needs"], mt(80))
item(81, needs=["decision"], ask=ASK, hold=True, wake=day(3))
refused_nw("6 decision + hold: an old item that has both is refused when a write touches a field of the state", 81, lambda: upd(81, wake=day(4)), "decision together with a park", "release the park (clear_hold=true)")
upd(81, clear_hold=True)
check("6 decision + hold: …clear_hold is the fix", "hold" not in mt(81), mt(81))
item(96, needs=["decision"], ask=ASK, hold=True, wake=day(3))
refused_nw("6 decision + hold: …a text update that does not touch them is refused too, the item judged whole", 96, lambda: upd(96, description="- A thing\n- It lives here, changed\n- Done when done"), "decision together with a park")
upd(96, priority="p2")
check("6 decision + hold: …a bookkeeping write (a priority) still passes", mt(96).get("priority") == "p2", mt(96))

# ---- 6d. a decision parked for a date: the ask and options wait on the item and come back as his call at the wake
from stackshot.web.tools import update as _wt_update
from stackshot.service import watching as _watching
from stackshot.service import wakes as _wakes
OPTS = [{"label": "Go", "line": "Ship it now.", "recommended": True}, {"label": "Wait", "line": "Hold it a week.", "recommended": False}]
PARK = dict(needs=[BACK], mover=OWN, hold=True, wait_basis=f"Oliver is away until {day(3)}")
_model_view_phase = lambda i: mt(i).get("phase")      # the phase the model stores beside the item: alive, waiting
def wake_all(days=6): return _watching.watch_pass(time.time() + days * DAY), _wakes.wake_pass()
item(110, needs=["decision"], ask=ASK, options=OPTS)
upd(110, wake=day(3), **PARK)
check("6d park: a decision is parked as a hold with a session in needs and him as the mover; its ask and options stay exactly as written", mt(110).get("ask") == ASK and mt(110).get("options") == OPTS and mt(110)["needs"] == [BACK], mt(110))
check("6d park: …it shows as waiting (not his move) until the date, with him as the one who picks it up", _model_view_phase(110) == "waiting" and mt(110)["mover"] == OWN, (mt(110), _model_view_phase(110)))
check("6d park: …and its page says he picks it up when the wait ends", f"mover: {OWN} (picks it up when the wait ends)" in _wt_get.stackshot_get("a110"), _wt_get.stackshot_get("a110")[:300])
woke_a = wake_all()
check("6d wake: at the date it is his call again, needs decision, with the same ask and the same options", mt(110)["needs"] == ["decision"] and mt(110)["ask"] == ASK and mt(110)["options"] == OPTS, (mt(110), woke_a))
check("6d wake: …alive, with him as the mover, and the page shows the ask and options", _model_view_phase(110) == "alive" and f"mover: {OWN}" in _wt_get.stackshot_get("a110") and ASK in _wt_get.stackshot_get("a110") and "Ship it now." in _wt_get.stackshot_get("a110"), _wt_get.stackshot_get("a110")[:400])
item(111, needs=["decision"], ask=ASK, options=OPTS)
upd(111, clear_needs=True)
upd(111, mover=OWN, hold=True, wake=day(3), wait_basis=f"Oliver is away until {day(3)}")
check("6d park: the ask and options also survive when the session is dropped from needs first (clear_needs), then the hold is set", mt(111).get("ask") == ASK and mt(111).get("options") == OPTS and _model_view_phase(111) == "waiting", mt(111))
wake_all()
check("6d wake: …and that route wakes the same way", mt(111)["needs"] == ["decision"] and mt(111)["ask"] == ASK and mt(111)["options"] == OPTS, mt(111))
item(119, needs=["decision"], ask=ASK)
upd(119, wake=day(3), **PARK)
wake_all()
check("6d wake: a parked ask stored with no options comes back as that ask, a yes/no (options are stored only when the item had them)", mt(119)["needs"] == ["decision"] and mt(119)["ask"] == ASK and not mt(119).get("options"), mt(119))
item(404, needs=["decision"], ask="not a valid ask", options=OPTS)
upd(404, wake=day(3), **PARK)
wake_all()
check("6d wake: a stored ask that does not parse still gets the generic question with its two buttons", mt(404)["needs"] == ["decision"] and "whose wait ended" in mt(404)["ask"] and len(mt(404)["options"]) == 2, mt(404))
# a decision open on an item that is parked and wakes again comes back as that decision, never as an unrelated question
SDRAFT = "Hi Sam,\n\nThursday works for me.\n\nOliver"
SOPTS = [{"label": "Send", "line": "Send the reply as written", "recommended": True}, {"label": "Change it", "line": "Change the wording first", "recommended": False},
         {"label": "Leave it unsent", "line": "Drop the reply", "recommended": False}]
item(501, needs=[OWN], mover=OWN, next=f"{OWN}: send the reply to Sam (the text is in the draft)", draft=SDRAFT)
upd(501, wake=day(3), **PARK, next=f"{BACK}: wait for Thursday")
check("6g park: a send step with its draft and no ask parks (setup)", not mt(501).get("ask") and mt(501).get("draft") == SDRAFT, mt(501))
wake_all()
w501 = rd(501)
check("6g wake: a send step closed by the park comes back as a decision that names the reply draft, not as the generic question about the item",
      mt(501)["needs"] == ["decision"] and "what to do with" not in mt(501)["ask"] and "draft" in mt(501)["ask"].lower(), mt(501))
check("6g wake: ...with Send, Change it and Leave it unsent, and the draft shown again (not retired)",
      [o["label"] for o in mt(501).get("options") or []] == ["Send", "Change it", "Leave it unsent"] and bool(_draft.of(w501)), mt(501))
item(504, needs=[OWN], mover=OWN, next=f"{OWN}: send the reply to Sam (the text is in the draft)", draft=SDRAFT)
upd(504, wake=day(3), **PARK, next=f"{BACK}: wait for Thursday")
r504 = rd(504); r504["metadata"]["draft_answered"] = True      # he picked Send and the session has not sent the text yet
(T / "store/a/504.json").write_text(json.dumps(r504))
wake_all()
check("6g wake: a draft he already answered Send on is not offered again (a second Send could send it twice) and stays retired",
      mt(504)["needs"] == ["decision"] and "drafted" not in mt(504)["ask"] and "already answered" in mt(504)["ask"] and not _draft.of(rd(504)) and _draft.to_send(rd(504)), mt(504))
item(502, needs=["decision"], ask=ASK, options=OPTS)
upd(502, wake=day(3), **PARK)
raw502 = rd(502); m502 = raw502["metadata"]
m502[_askl.LEFT] = {"at": now0, "ask": m502.pop("ask"), "how": "word", "why": "the ask is wrong", "by": "", "options": m502.pop("options")}
(T / "store/a/502.json").write_text(json.dumps(raw502))
wake_all()
check("6g wake: an ask the server took off (ask_left) comes back with its own words and options",
      mt(502)["needs"] == ["decision"] and mt(502)["ask"] == ASK and [o["label"] for o in mt(502)["options"]] == ["Go", "Wait"], mt(502))
item(503, needs=["decision"], ask="a question in an older shape", options=OPTS)
upd(503, wake=day(3), **PARK)
wake_all()
check("6g wake: an older stored ask that does not parse gets the generic question, with the original words in its Stakes",
      mt(503)["needs"] == ["decision"] and "whose wait ended" in mt(503)["ask"] and "a question in an older shape" in mt(503)["ask"], mt(503))
item(112, needs=[BACK])
refused_nw("6d no date: a decision with a hold and no wake time is still refused", 112, lambda: upd(112, needs=["decision"], ask=ASK, hold=True), "hold")

# ---- 6d, after the old parameters' window: a parked decision is a wait on a date (until with wait_kind "time" and a basis), never a hold; it keeps its ask and options and is his call again at the date
import datetime as _dt6
from stackshot.service import wait_fixes as _wf6
_window6 = _wf6._wait_alias_until
def upu(i, **kw): return _wt_update.stackshot_update(f"a{i}", sender="home-front", **kw)      # the tool itself: the until parameter is its own (the service call below it takes the working fields)
_wf6._wait_alias_until = lambda: _dt6.date(2020, 1, 1)
try:
    PARKU = dict(needs=[BACK], mover=OWN, wait_kind="time", wait_basis=f"Oliver is away until {day(10)}")
    NOKIND = {k: v for k, v in PARKU.items() if k != "wait_kind"}
    item(120, needs=["decision"], ask=ASK, options=OPTS)
    upu(120, until=day(10), **PARKU)
    check("6d park after the window: until with wait_kind time and a basis parks a decision, with no hold stored, a session in needs and him as the mover", mt(120).get("until") == day(10) and mt(120).get("wait_kind") == "time" and not mt(120).get("hold") and mt(120)["needs"] == [BACK] and mt(120)["mover"] == OWN, mt(120))
    check("6d park after the window: ...its ask and options stay as written and it shows as waiting", mt(120).get("ask") == ASK and mt(120).get("options") == OPTS and _model_view_phase(120) == "waiting", mt(120))
    wake_all(12)
    check("6d wake after the window: at the date it is his call again, needs decision, with the same ask and options", mt(120)["needs"] == ["decision"] and mt(120)["ask"] == ASK and mt(120)["options"] == OPTS and _model_view_phase(120) == "alive", mt(120))
    item(121, needs=["decision"], ask=ASK, options=OPTS)
    refused_nw("6d park after the window: hold is no parameter any more, and the refusal names until", 121, lambda: upu(121, hold=True, wake=day(10), **NOKIND), "hold", "until=")
    item(127, needs=["decision"], ask=ASK, options=OPTS)
    refused_nw("6d park after the window: a date and a basis with him as the mover but no kind is refused, and the refusal names wait_kind time", 127, lambda: upu(127, until=day(10), **NOKIND), "wait_kind")
finally:
    _wf6._wait_alias_until = _window6
# ---- 6f. the short-park refusal tells the truth about a basis: the update tool drops one sent with a date within the cap, unless the item already stores a time wait (gates.basis_held)
_wf6._wait_alias_until = lambda: _dt6.date(2020, 1, 1)
try:
    item(477, needs=[BACK], until=day(10), wait_kind="time", wait_basis=f"the soak ends {day(10)}")      # stores a time wait with its basis
    SOAK = f"the soak ends {day(3)}"
    def tried(f):      # defined again further down (6e): a refusal shows as its text
        try: return f()
        except Exception as e: return f"REFUSED {e}"
    out_k1 = tried(lambda: upu(477, until=day(3), wait_kind="time"))
    check("6f short park, item stores a time wait: the refusal advises the basis (send the same call again with wait_basis), never says it is dropped", out_k1.startswith("REFUSED") and "send the same call again with wait_basis=" in out_k1 and "does not help" not in out_k1 and "is dropped" not in out_k1, out_k1[-400:])
    out_k2 = tried(lambda: upu(477, until=day(3), wait_kind="time", wait_basis=SOAK))
    check("6f short park, item stores a time wait: …and the call with the basis is accepted, the basis stored", not out_k2.startswith("REFUSED") and mt(477).get("until") == day(3) and _WT.basis_of(mt(477)) == SOAK, (mt(477), out_k2[-300:]))
    item(478, needs=[BACK])      # stores no wait
    out_n1 = tried(lambda: upu(478, until=day(3), wait_kind="time"))
    check("6f short park, item stores no wait: the refusal says it needs his recorded words and that a basis is dropped, with no call to send again", out_n1.startswith("REFUSED") and "needs Oliver's recorded words" in out_n1 and "does not help" in out_n1 and "send the same call again" not in out_n1, out_n1[-400:])
    out_n2 = tried(lambda: upu(478, until=day(3), wait_kind="time", wait_basis=SOAK))
    check("6f short park, item stores no wait: …and the basis changes nothing (still refused, nothing stored)", out_n2.startswith("REFUSED") and "no reason" in out_n2 and not mt(478).get("until"), (mt(478), out_n2[-300:]))
    item(479, needs=[BACK], hold=True, wake=day(3), wait_kind="time")      # a stored hold with a time wait inside the cap and no basis: the call below sends no date
    out_l1 = tried(lambda: upu(479, mover=BACK))
    check("6f no date in the call, a stored hold with a time wait inside the cap and no basis: the refusal advises the basis, never says it is dropped", out_l1.startswith("REFUSED") and "no reason" in out_l1 and "send the same call again with wait_basis=" in out_l1 and "does not help" not in out_l1 and "is dropped" not in out_l1, out_l1[-400:])
    out_l2 = tried(lambda: upu(479, mover=BACK, wait_basis=SOAK))
    check("6f …and the same call with a wait_basis is accepted, the basis stored", not out_l2.startswith("REFUSED") and _WT.basis_of(mt(479)) == SOAK, (mt(479), out_l2[-300:]))
    item(480, needs=[BACK], hold=True, wake=day(3), wait_kind="time")
    out_h1 = tried(lambda: upu(480, hold=True))
    check("6f a bare hold=true on a stored time wait inside the cap with no basis: the refusal advises the basis, never says it is dropped", out_h1.startswith("REFUSED") and "send the same call again with wait_basis=" in out_h1 and "does not help" not in out_h1 and "is dropped" not in out_h1, out_h1[-400:])
    out_h2 = tried(lambda: upu(480, hold=True, wait_basis=SOAK))
    check("6f …and with a wait_basis it is accepted, the basis stored", not out_h2.startswith("REFUSED") and _WT.basis_of(mt(480)) == SOAK, (mt(480), out_h2[-300:]))
    def _snooze_text(**kw):      # the guard itself, on a stored hold with a time wait inside the cap and no basis, as a write that gives a date leaves it
        it_ = {"status": "open", "subject": "[home] x", "metadata": {"project": "projects/alpha", "owner": U["home-front"], "next": "home-front: do x", "needs": [BACK], "hold": True, "wake": day(3), "wait_kind": "time"}}
        return " ".join(p.text for p in mg.check(it_, mg.Ctx(now=now0), touched=None, gid="a1", date_given=True, **kw)[0] if p.key == "snooze")
    check("6f the guard on a hold given beside a date (hold_given) advises the basis, never says it is dropped: a hold's basis stands at any length", "send the same call again with wait_basis=" in _snooze_text(hold_given=True) and "does not help" not in _snooze_text(hold_given=True), _snooze_text(hold_given=True)[-300:])
    check("6f …a park stated by the kind alone on an item that stores no time wait says it is dropped, and a stored time wait (basis_kept) takes the advice instead", "does not help" in _snooze_text() and "send the same call again" not in _snooze_text() and "send the same call again with wait_basis=" in _snooze_text(basis_kept=True), _snooze_text()[-300:])
finally:
    _wf6._wait_alias_until = _window6
item(113, needs=[BACK], mover=BACK)
upd(113, hold=True, wake=day(3), wait_basis=f"the vendor ships on {day(3)}")
wake_all()
check("6d plain hold: a hold with no decision in it parks and wakes as before: no ask made up, no decision raised", "decision" not in mt(113).get("needs", []) and "ask" not in mt(113), mt(113))
item(114, needs=["decision"], ask=ASK, options=OPTS)
upd(114, wake=day(3), **PARK)
before_114 = raw(114)
check("6d early answer: his answer on the board while it is parked is answered as an answer to a question that moved: stale, nothing written", answer_svc._answer("a114", "Go", "", "answer") == "stale" and raw(114) == before_114, mt(114))

# ---- 6e. a relay wait parked with a basis: its date stands in ask_by (until), and the basis reads that day
RB = f"Robin replies by {day(4)}"
def tried(f):
    try: return f()
    except Exception as e: return f"REFUSED {e}"      # a refusal shows in the check below as its text, not as a crash of the suite
item(115, needs=[BACK])
out_r1 = tried(lambda: _wt_update.stackshot_update("a115", sender="home-front", wait_kind="relay", wait_event="Robin", hold=True, until=day(4), wait_basis=RB))
check("6e relay: wait_kind=relay, wait_event, hold=true, until=<day>, wait_basis is accepted (until is the relay's ask-by day; the basis reads it)", mt(115).get("wait_kind") == "relay" and mt(115).get("until") == day(4) and "updated" in out_r1, (mt(115), out_r1))
check("6e relay: …the basis is stored for that day", _WT.basis_of(mt(115)) == RB, mt(115))
item(116, needs=[BACK])
out_r3 = tried(lambda: upd(116, wait_kind="relay", wait_event="Robin", hold=True, ask_by=day(4), wait_basis=RB))
check("6e relay: the same with the old ask_by name passes too, and needs no wake beside it", mt(116).get("wait_kind") == "relay" and mt(116).get("until") == day(4) and _WT.basis_of(mt(116)) == RB and "wake" not in mt(116), (mt(116), out_r3))
item(117, needs=[BACK])
refused_nw("6e relay: a basis with no date at all is still refused", 117, lambda: upd(117, wait_kind="relay", wait_event="Robin", hold=True, wait_basis=RB), "no wake date")
item(118, needs=[BACK])
out_r2 = tried(lambda: _wt_update.stackshot_update("a118", sender="home-front", wait_kind="relay", wait_event="Robin", until=day(4)))
check("6e relay: a relay wait with until alone (no basis) still passes", mt(118).get("until") == day(4) and mt(118).get("wait_kind") == "relay", (mt(118), out_r2))
# the basis and the cap lift stay on a parked relay (waiting.wake_value reads its ask-by day) through the writes that touch nothing of the wait
def tool_(i, **kw):
    try: return _wt_update.stackshot_update(f"a{i}", sender="home-front", **kw)
    except Exception as e: return f"REFUSED {e}"
for kind_, who_, far_ in (("relay", "Robin", 30), ("event", "recycle", 30), ("relay", "Robin", 4)):
    n_ = {30: 420, 4: 424}[far_] + (1 if kind_ == "event" else 0)
    RBf = f"Robin replies by {day(far_)}"
    item(n_, needs=[BACK])
    o_ = tool_(n_, wait_kind=kind_, wait_event=who_, hold=True, until=day(far_), wait_basis=RBf)
    check(f"6e keep ({kind_}, {far_} days): a parked {kind_} wait with a basis is accepted, and the basis and its cap lift read from the stored date", "updated" in o_ and _WT.basis_of(mt(n_)) == RBf and _WT.cap_words(mt(n_)), (mt(n_), o_))
    for what_, kw_ in (("a next edit", dict(next=f"{BACK}: look again on {day(far_)}")), ("a description edit", dict(description="- Goal: the thing is done\n- It lives here, changed\n- Done when done")),
                       ("clear_hold", dict(clear_hold=True)), ("a repeated hold=true", dict(hold=True))):
        o_ = tool_(n_, **kw_)
        check(f"6e keep ({kind_}, {far_} days): {what_} keeps the stored basis", "REFUSED" not in o_ and _WT.basis_of(mt(n_)) == RBf, (what_, mt(n_), o_[:300]))
# the cap: a relay more than a week out needs its basis, and passes with one
item(428, needs=[BACK]); item(429, needs=[BACK])
o_far = tool_(428, wait_kind="relay", wait_event="Robin", hold=True, until=day(30), wait_basis=f"Robin replies by {day(30)}")
check("6e cap: a relay hold 30 days out passes with a basis that names that day", "updated" in o_far and mt(428).get("until") == day(30), (mt(428), o_far[:300]))
o_nb = tool_(429, wait_kind="relay", wait_event="Robin", hold=True, until=day(30))
check("6e cap: …and the same date with no basis is refused, nothing written", o_nb.startswith("REFUSED") and "until" not in mt(429) and "hold" not in mt(429), (mt(429), o_nb[:300]))

# ---- 6f. the parked call (a decision handed to the waiting session, him as mover) draws no note that it waits on him, and a wake keeps a yes/no ask
NOTEWORDS = ("never parked", "this park's next says it waits on", "the state is", "next names")
PARKT = dict(needs=[BACK], mover=OWN, hold=True, until=day(10), wait_basis=f"Oliver is away until {day(10)}", next=f"{OWN}: waiting on {OWN}'s call, decide it after {day(10)}")
item(410, needs=["decision"], ask=ASK, options=OPTS)
o_p = tool_(410, **PARKT)
check("6f park: the reply of the parked call carries no note that it waits on him", "updated" in o_p and not any(w in o_p for w in NOTEWORDS), o_p)
g_p = _wt_get.stackshot_get("a410")
check("6f park: …nor does its read say the state is an agent's while next names him", not any(w in g_p for w in NOTEWORDS), g_p[:600])
item(411, needs=["decision"], ask=ASK, options=OPTS, state="your-call")
o_p2 = tool_(411, **PARKT)
g_p2 = _wt_get.stackshot_get("a411")
check("6f park: …also for an item that stored a state before", "updated" in o_p2 and not any(w in o_p2 + g_p2 for w in NOTEWORDS), (o_p2[:300], g_p2[:600]))
item(412, needs=[BACK], mover=BACK)
o_n = tool_(412, hold=True, until=day(10), wait_basis=f"the vendor ships on {day(10)}", next=f"{BACK}: waiting on {OWN}'s call, then ship")
check("6f note: a plain hold whose next says it waits on him still draws the note, and it names the way to park his call", "this park's next says it waits on" in o_n and f"needs=[<session>] and mover={OWN}" in o_n, o_n)
item(413, needs=["decision"], ask=ASK)
upd(413, wake=day(3), **PARK)
wake_all()
check("6f wake: a parked yes/no ask (no options stored) comes back as the same ask, as a decision", mt(413)["needs"] == ["decision"] and mt(413)["ask"] == ASK and not mt(413).get("options"), mt(413))

# ================================================================ 6b. his state makes him the mover
STEP = "gh pr merge 241 --squash"
item(46, needs=[BACK], state="doing", mover=BACK, expected_by=day(2))
out_e = upd(46, step=STEP)
check("6b mover/state: an agent's update to your-step that names no mover makes him the mover and the stored agent the then-mover, with a note in the reply",
      mt(46)["mover"] == OWN and mt(46)["then"] == BACK and mt(46)["state"] == "your-step" and f"mover: {BACK} → {OWN}" in out_e and f"then {BACK} takes it" in out_e, (mt(46), out_e))
g_a = _wt_get.stackshot_get("a46")
check("6b mover/state: …and get reads clean: mover Oliver, then the agent, no model conflict", "model conflict" not in g_a and f"mover: {OWN}" in g_a and f"then: {BACK}" in g_a, g_a)
item(47, needs=[BACK], mover=BACK, then=FRONT)
out_f = upd(47, needs=["decision"], ask=ASK)
check("6b mover/state: needs decision added with no mover named: the same, and a stored then is kept (not replaced by the old mover)",
      mt(47)["mover"] == OWN and mt(47)["then"] == FRONT and "decision" in mt(47)["needs"] and "model conflict" not in _wt_get.stackshot_get("a47"), mt(47))
check("6b mover/state: …when the kept then is not the old mover the note says how to have it come back (then=<you>); when it is, no such hint",
      "set then=<you>" in out_f and "set then=<you>" not in out_e, (out_f, out_e))
item(130, needs=[BACK], state="your-step", step=STEP, mover=BACK, expected_by=day(2))
upd(130, priority="p2")
upd(130, subject="[home] item 130 renamed")
upd(130, project="projects/alpha")
check("6b mover/state: a bookkeeping write (priority, subject, project) on an item already in his state flips nothing", mt(130)["mover"] == BACK and "then" not in mt(130) and mt(130).get("priority") == "p2", mt(130))
upd(130, next="Oliver: run the step")
check("6b mover/state: …the next real write repairs it", mt(130)["mover"] == OWN and mt(130)["then"] == BACK, mt(130))
item(122, needs=[BACK], mover=BACK)
refused_nw("6b mover/state: an agent named as mover beside step=… (his step) is refused: the conflict line and the fix", 122, lambda: upd(122, step=STEP, mover=BACK),
           "Refused:", f"mover={BACK} on an item whose state is your-step, which is {OWN}'s move", f"leave mover out, or set mover={OWN}", f"then={BACK}")
refused_nw("6b mover/state: …and beside needs decision", 122, lambda: upd(122, needs=["decision"], ask=ASK, mover=BACK), f"mover={BACK} on an item whose state is your-call", "leave mover out")
upd(122, step=STEP, mover=OWN, then=BACK)
check("6b mover/state: …mover Oliver with the agent in then passes, as written", mt(122)["mover"] == OWN and mt(122)["then"] == BACK, mt(122))
item(48, needs=[BACK], state="your-step", step=STEP, mover=OWN, then=BACK)
upd(48, next="Oliver: run the step", step=STEP + "\ngh pr view 241")
upd(48, description="- A thing\n- It lives here, changed\n- Done when done")
check("6b mover/state: a step item whose then is an agent stays writable (next, step, description): mover Oliver and the then-mover untouched",
      mt(48)["mover"] == OWN and mt(48)["then"] == BACK and mt(48)["state"] == "your-step" and "model conflict" not in _wt_get.stackshot_get("a48"), mt(48))
item(124, needs=[BACK], state="doing", mover=BACK, expected_by=day(2))
upd(124, step=STEP, then=FRONT)
check("6b mover/state: a then the write names is kept too", mt(124)["mover"] == OWN and mt(124)["then"] == FRONT, mt(124))
item(25, needs=[BACK], state="doing", mover=BACK, expected_by=day(2))
upd(25, step=STEP, mover="none")
check("6b mover/state: mover=none (a dropped mover) is no agent mover: nothing stored, the item reads as his", "mover" not in mt(25) and "model conflict" not in _wt_get.stackshot_get("a25"), mt(25))
item(126, needs=[BACK], state="doing", mover=BACK, expected_by=day(2))
upd(126, next=f"{BACK}: keep going")
check("6b mover/state: an agent's item that stays the agent's is not touched", mt(126)["mover"] == BACK and "then" not in mt(126), mt(126))
item(26, needs=[BACK], state="doing", mover=OWN, expected_by=day(2))
refused_nw("6b mover/state: the reverse (mover Oliver on a doing item, stored before the 6d guard) is refused for a write that sets no state field too, the item judged whole", 26, lambda: upd(26, next=f"{BACK}: keep going"), f"{OWN} as its mover but nothing for him to do")
check("6b mover/state: …and get shows the conflict note", f"model conflict: mover={OWN} on an item whose state is doing, which is an agent's move" in _wt_get.stackshot_get("a26"), _wt_get.stackshot_get("a26"))
set_cfg(guards=False)
item(27, needs=[BACK], state="doing", mover=BACK, expected_by=day(2))
upd(27, step=STEP, mover=BACK)
check("6b mover/state: [model] guards = false skips the refusal (the conflict is stored and get shows it) and the fix",
      mt(27)["mover"] == BACK and f"model conflict: mover={BACK} on an item whose state is your-step" in _wt_get.stackshot_get("a27"), mt(27))
item(129, needs=[BACK], state="doing", mover=BACK, expected_by=day(2))
upd(129, step=STEP)
check("6b mover/state: …and with the guards off an unnamed mover is left as stored, as before", mt(129)["mover"] == BACK, mt(129))
set_cfg()
refused("6b mover/state: a create naming an agent as mover beside needs decision is refused", lambda: _wt_create._create(subject="[home] agent mover on his call", description=DESC, project="projects/alpha", owner="home-front",
        next="Oliver: decide", needs=["decision"], ask=ASK, mover=BACK), f"mover={BACK} on an item whose state is your-call", "leave mover out")
out_c = _wt_create._create(subject="[home] his call, agent in then", description=DESC, project="projects/alpha", owner="home-front", next="Oliver: decide", needs=["decision"], ask=ASK, mover=OWN, then=BACK)
check("6b mover/state: …mover Oliver with the agent in then creates", "created" in out_c and "model conflict" not in out_c, out_c)
for n in (*range(46, 131), 25, 26, 27): (T / f"store/a/{n}.json").unlink(missing_ok=True)          # the report below counts the fixtures of the sections before this one
for p in (T / "store").glob("*/*.json"):
    if p.name != "projects.json" and json.loads(p.read_text()).get("subject") == "[home] his call, agent in then": p.unlink()

# ================================================================ 6d. the mirror of 6b: the owner as mover needs his step or his ask (mover Oliver, state doing, no Your step, nothing to act on)
HM = ("Refused:", "would be left with", "as its mover but nothing for him to do", "no Your step and no ask", "step=<one line", "needs=[\"decision\"]", "ask=", "mover=<session>", "clear_mover=true", f"a next line that starts `{OWN}:`")
HMC = ("Refused:", "would be left with", "as its mover but nothing for him to do", "needs=[\"decision\"]", "ask=", "mover=<session>", f"a next line that starts `{OWN}:`")      # a create: no state, no clear_mover
item(170, needs=[BACK], state="doing", mover=BACK, expected_by=day(2))
refused_nw("6d owner mover: mover Oliver on a doing item is refused, with the three fixes", 170, lambda: upd(170, mover=OWN, next=f"{OWN}: look at it"), *HM, "its state is doing")
refused_nw("6d owner mover: …Oliver named in a mover with a next line that opens with him changes nothing: the state is still doing", 170, lambda: upd(170, mover="Oliver", next=f"{OWN}: review the PR"), *HM)
item(171, needs=[BACK])
refused_nw("6d owner mover: …an item with no stored state (it reads as doing) is the same", 171, lambda: upd(171, mover=OWN), *HM, "its state is doing")
refused("6d owner mover: a create with him as mover and no decision is refused", lambda: _wt_create._create(subject="[home] owner mover, nothing to do", description=DESC, project="projects/alpha", owner="home-front",
        next=f"{OWN}: do it", needs=[BACK], mover=OWN), *HMC)
refused("6d owner mover: …also with no needs at all", lambda: _wt_create._create(subject="[home] owner mover, no needs", description=DESC, project="projects/alpha", owner="home-front",
        next=f"{OWN}: do it", mover=OWN), *HMC)
def _cre(**kw):
    try:
        _wt_create._create(subject="[home] owner mover, wording", description=DESC, project="projects/alpha", owner="home-front", next=f"{OWN}: do it", needs=[BACK], mover=OWN, **kw); return ""
    except Exception as e: return str(e)
r_cre, r_upd = _cre(), ""
try: upd(171, mover=OWN)
except Exception as e: r_upd = str(e)
check("6d owner mover: a create's refusal offers only what a create can pass (needs=decision with ask, or mover=<session> with his next line): no state, no step, no clear_mover",
      "needs=[\"decision\"]" in r_cre and "ask=" in r_cre and "mover=<session>" in r_cre and f"a next line that starts `{OWN}:`" in r_cre
      and not any(w in r_cre for w in ("state=", "step=", "clear_mover", "your-call", "your-step")), r_cre)
check("6d owner mover: …an update's keeps the three fixes (step, needs=decision + ask, mover=<session> / clear_mover=true) and names no state to set",
      all(w in r_upd for w in ("step=<one line", "needs=[\"decision\"]", "ask=", "mover=<session>", "clear_mover=true")) and "state=" not in r_upd, r_upd)
with writes.row_write():
    out_t = _wt_create._create(subject="[home] terminal row, owner mover", description=DESC, project="projects/alpha", owner="home-front", next=f"{OWN}: answer in the pane", mover=OWN)
check("6d owner mover: the terminal-prompt route's own create (mover the owner, state your-step set in its second write) is not refused", "created" in out_t, out_t)
for pth in (T / "store").glob("*/*.json"):
    if pth.name != "projects.json" and json.loads(pth.read_text()).get("subject") == "[home] terminal row, owner mover": pth.unlink()
check("6d owner mover: the refusal is one of the guards' keys, counted by the report's labels", "owner_mover" in mg.GUARDS and mg.LABELS["owner_mover"], None)
# allowed: his three states
item(173, needs=[BACK], state="doing", mover=BACK, expected_by=day(2))
upd(173, mover=OWN, step=STEP, then=BACK)
check("6d owner mover: his step (step=…, stored as your-step) passes", mt(173)["mover"] == OWN and mt(173)["state"] == "your-step" and mt(173)["step"] == STEP, mt(173))
item(174, needs=[BACK], state="doing", mover=BACK, expected_by=day(2))
upd(174, mover=OWN, needs=["decision"], ask=ASK, then=BACK)
check("6d owner mover: needs decision with an ask passes on an item that stores doing: his ask wins over the stored word", mt(174)["mover"] == OWN and "decision" in mt(174)["needs"] and mt(174)["ask"] == ASK, mt(174))
item(175, needs=[BACK])
upd(175, mover=OWN, needs=["decision"], ask=ASK, then=BACK)
check("6d owner mover: needs decision with an ask passes (the state is derived)", mt(175)["mover"] == OWN and "decision" in mt(175)["needs"] and "state" not in mt(175), mt(175))
out_c = _wt_create._create(subject="[home] owner mover with an ask", description=DESC, project="projects/alpha", owner="home-front", next=f"{OWN}: decide", needs=["decision"], ask=ASK, mover=OWN, then=BACK)
check("6d owner mover: a create with him as mover and needs decision with an ask passes", "created" in out_c, out_c)
# the step carried by the state
item(176, needs=[BACK], state="your-step", mover=OWN, then=BACK)          # stored before the step was required: no step
refused_nw("6d owner mover: state your-step stored with no step and him as mover is refused when the write sets the state or the mover", 176, lambda: upd(176, then=FRONT), *HM[:3], "state your-step carries no step")
upd(176, step=STEP)
check("6d owner mover: …the step is the fix", mt(176)["step"] == STEP and mt(176)["mover"] == OWN, mt(176))
# an item already in the bad shape can still be fixed: with his state and a step, with his ask, or by handing it to a session
for i in range(177, 183):
    item(i, needs=[BACK], state="doing", mover=OWN, expected_by=day(2), next=f"{OWN}: take a look")
upd(177, step=STEP)
check("6d owner mover: fix 1: an item already in the bad shape takes step=… (his step, stored as your-step)", mt(177)["state"] == "your-step" and mt(177)["mover"] == OWN, mt(177))
upd(178, mover=BACK)
check("6d owner mover: fix 2: …or mover=<session>", mt(178)["mover"] == BACK, mt(178))
upd(179, clear_mover=True)
check("6d owner mover: fix 3: …or clear_mover=true (the session in needs moves it)", "mover" not in mt(179) and model.derive(rd(179)).mover == BACK, mt(179))
upd(180, needs=["decision"], ask=ASK)
check("6d owner mover: fix 4: …or needs=decision with an ask (on an item that stores doing)", mt(180)["mover"] == OWN and "decision" in mt(180)["needs"] and mt(180)["ask"] == ASK, mt(180))
upd(181, mover=FRONT, next=f"{FRONT}: look at the draft\n{OWN}: take a look")
check("6d owner mover: fix 5: …or mover=<session> with his part in a `Oliver:` next line", mt(181)["mover"] == FRONT and mt(181)["next"].endswith(f"{OWN}: take a look"), mt(181))
refused_nw("6d owner mover: a fix that leaves him as mover and adds no step or ask is no fix", 182, lambda: upd(182, expected_by=hrs(3), then=BACK), *HM)
check("6d owner mover: …(the refused fix wrote nothing)", mt(182)["expected_by"] == day(2), mt(182))
# a bookkeeping or filing write is judged by what it touches: the old item stays writable
item(183, needs=[BACK], state="doing", mover=OWN, expected_by=day(2), next=f"{BACK}: keep going")
upd(183, priority="p2"); upd(183, subject="[home] item 183 renamed"); upd(183, project="projects/alpha")
check("6d owner mover: bookkeeping writes (priority, subject, project) on such an item pass", mt(183).get("priority") == "p2" and rd(183)["subject"].endswith("renamed"), mt(183))
refused_nw("6d owner mover: …a next edit is judged whole, with the model on by its defaults", 183, lambda: upd(183, next=f"{BACK}: keep going, still"), *HM)
# exemptions: a waiting item, a close
item(184, needs=[BACK], hold=True, wake=day(3), mover=OWN, wait_basis={"text": f"visit on {day(4)}", "wake": day(3), "by": "x", "at": 1.0})
upd(184, then=BACK)
check("6d owner mover: a waiting item (parked) has no mover to judge: it passes even with a mover stored", mt(184)["then"] == BACK, mt(184))
check("6d owner mover: …the pure reading agrees: only an alive item with him as mover has a gap",
      mg.owner_mover_gap(mt(184), model.derive(rd(184))) == "" and mg.owner_mover_gap(mt(183), model.derive(rd(183))).startswith("its state is doing")
      and mg.owner_mover_gap(mt(173), model.derive(rd(173))) == "" and mg.owner_mover_gap(mt(175), model.derive(rd(175))) == "", None)
item(41, needs=[BACK], state="doing", mover=OWN, expected_by=day(2))
_update_svc._update("a41", sender="home-front", status="completed", outcome="done", reason="finished", description="- The thing is done and closed")
check("6d owner mover: a close is never judged", rd(41)["status"] == "completed" and "mover" not in mt(41), rd(41))
# [model] guards = false skips it
set_cfg(guards=False)
item(186, needs=[BACK], state="doing", mover=BACK, expected_by=day(2))
upd(186, mover=OWN)
check("6d owner mover: [model] guards = false skips it", mt(186)["mover"] == OWN, mt(186))
set_cfg()
# every write is judged whole, and a bookkeeping write still passes
set_cfg(handoff=False)
item(187, needs=[BACK], state="doing", mover=OWN, expected_by=day(2), next=f"{BACK}: keep going")
refused_nw("6d owner mover: any write that is not bookkeeping is judged whole (an unrelated next edit is refused until the item is fixed)", 187, lambda: upd(187, next=f"{BACK}: keep going, again"), *HM)
upd(187, priority="p2"); upd(187, subject="[home] item 187 renamed"); upd(187, project="projects/alpha")
check("6d owner mover: …a rename, a priority and a project write still pass", mt(187).get("priority") == "p2" and rd(187)["subject"].endswith("renamed"), mt(187))
item(42, needs=[BACK], state="doing", mover=OWN, expected_by=day(2), next=f"{BACK}: keep going", desc="- The thing is a long one with a long first line and another thing after it\n- It lives here and a lot more of it\n- Done when it is done")
d_rb = rd(42)["description"]
r_rb = _owner_words._rebullet_write({"item": "a42", "sender": "rebullet-pass", "old": d_rb, "description": "- The thing is a long one\n- It has a long first line and another thing after it\n- It lives here and a lot more of it\n- Done when it is done"}, "box-a")
check("6d owner mover: …and the re-bullet route (it sets no state)", r_rb["action"] == "set" and rd(42)["description"] != d_rb and mt(42)["mover"] == OWN, (r_rb, rd(42)["description"]))
upd(187, step=STEP)
check("6d owner mover: …and the fix still goes through", mt(187)["state"] == "your-step", mt(187))
set_cfg()
for n in range(170, 190):
    pth = T / f"store/a/{n}.json"
    if pth.exists(): pth.unlink()
for pth in (T / "store").glob("*/*.json"):
    if pth.name != "projects.json" and json.loads(pth.read_text()).get("subject") in ("[home] owner mover with an ask",): pth.unlink()

# ================================================================ 6c. the way back, the server's own saves, the migration
item(28, needs=[BACK], mover=BACK)
upd(28, needs=["decision"], ask=ASK)
check("6c mover: (setup) an item the agent moved is his now, the agent in then", mt(28)["mover"] == OWN and mt(28)["then"] == BACK, mt(28))
out_g = upd(28, needs=[BACK], next=f"{BACK}: carry on")
check("6c mover: his decision out of needs (a session relaying his answer): the mover he held goes back to then, and then goes; the reply says so",
      mt(28)["mover"] == BACK and "then" not in mt(28) and f"(mover: {OWN} → {BACK}" in out_g and "model conflict" not in _wt_get.stackshot_get("a28"), (mt(28), out_g))
item(142, needs=[BACK], mover=BACK)
upd(142, needs=["decision"], ask=ASK, then=FRONT)
upd(142, needs=[BACK], next=f"{BACK}: carry on")
check("6c mover: …the mover it goes back to is the then stored (a then the writer named), not the agent that held it", mt(142)["mover"] == FRONT and "then" not in mt(142), mt(142))
item(143, needs=[BACK], mover=OWN, then=BACK)
refused("6c mover: an item that never stood in his state keeps a mover Oliver a writer stored: a write that leaves it so is refused (no hand-back from nothing)", lambda: upd(143, next=f"{BACK}: carry on"),
        "as its mover but nothing for him to do")
check("6c mover: …and the stored mover stays", mt(143)["mover"] == OWN and mt(143)["then"] == BACK, mt(143))
# the server's own saves: an idle raise adds decision to needs and saves, with no update behind it
item(29, needs=[BACK], mover=BACK)
it_b = _service_store._load("a29"); it_b["metadata"]["needs"] = ["decision", BACK]; it_b["metadata"]["ask"] = ASK
writes.save("a29", it_b)
check("6c mover: a save the server makes itself on an item that waits on him settles it too: he is the mover, the agent in then", mt(29)["mover"] == OWN and mt(29)["then"] == BACK, mt(29))
it_b = _service_store._load("a29"); it_b["metadata"]["needs"] = [BACK]; it_b["metadata"].pop("ask")
writes.save("a29", it_b)
check("6c mover: …and when his wait ends in the server's own save, the agent has it back", mt(29)["mover"] == BACK and "then" not in mt(29), mt(29))
# his answer on the board
item(30, needs=[BACK], mover=BACK)
upd(30, needs=["decision"], ask=ASK)
check("6c mover: his decision on the board (a save with an author) is taken", answer_svc._answer("a30", "Yes", "", "answer") == "decision", mt(30))
check("6c mover: …and leaves the agent as the mover again, no stored then, no model conflict", mt(30)["mover"] == BACK and "then" not in mt(30) and "model conflict" not in _wt_get.stackshot_get("a30"), mt(30))
# a create
out_c2 = _wt_create._create(subject="[home] his call, no mover named", description=DESC, project="projects/alpha", owner="home-front", next="Oliver: decide", needs=["decision"], ask=ASK)
gc2 = out_c2
check("6c mover: a create that leaves an item waiting on him and names no mover has him as mover", "created" in out_c2 and f"mover: {OWN}" in gc2 and "model conflict" not in gc2, (out_c2, gc2))
# a wait that replaces his state: the agent he named in then picks it up
item(31, needs=[BACK], mover=BACK)
upd(31, needs=["decision"], ask=ASK)
upd(31, needs=[BACK], hold=True, wake=day(3), wait_basis="the vendor ships on " + day(3), next=f"{BACK}: waiting")
check("6c mover: a wait that replaces his state hands the agent in then the pick-up: mover := then, then gone, no model conflict", mt(31).get("mover") == BACK and "then" not in mt(31) and "model conflict" not in _wt_get.stackshot_get("a31"), (mt(31), _wt_get.stackshot_get("a31")))
# the guards off: nothing is flipped by the backstop
set_cfg(guards=False)
item(32, needs=[BACK], mover=BACK)
it_c = _service_store._load("a32"); it_c["metadata"]["needs"] = ["decision", BACK]; it_c["metadata"]["ask"] = ASK
writes.save("a32", it_c)
check("6c mover: [model] guards = false: the save leaves the stored mover as it is", mt(32)["mover"] == BACK and "then" not in mt(32), mt(32))
set_cfg()
item(33, needs=["decision", BACK], mover=BACK, ask=ASK)
_wt_complete.stackshot_confirm("a33", sender="home-front")
check("6c mover: a confirm changes nothing but its clock: a stored agent mover on a legacy item is not flipped by it", mt(33)["mover"] == BACK and "then" not in mt(33), mt(33))
upd(33, next="Oliver: decide")
check("6c mover: …the next real write settles it", mt(33)["mover"] == OWN and mt(33)["then"] == BACK, mt(33))
item(149, needs=["decision", BACK], mover=BACK, ask=ASK)
upd(149, status="completed", outcome="done", reason="finished", description="- A thing\n- It shipped\n- Done")
check("6c mover: a close settles no mover: the closed item keeps no mover and no then", "mover" not in mt(149) and "then" not in mt(149) and rd(149)["status"] == "completed", mt(149))
# the migration: items stored before the rules
HO = {"to": OWN, "from": BACK, "at": now0 - 7200, "delivered_at": None, "taken_at": None, "no_clock": True}
item(49, needs=["decision", BACK], mover=BACK, ask=ASK)                                   # waits on him, an agent stored as mover
item(50, needs=[BACK], mover=OWN, then=BACK, handoff=dict(HO), answers=[{"ts": now0 - 3600, "kind": "decision", "choice": "Yes", "via": "board"}])      # stored as his, in an agent's state, with the agent in then and his answer on it (a decision answered after the first rule)
item(152, needs=[BACK], mover=OWN)                                                         # mover Oliver a writer stored, no then: not a hand-back, left (the conflict note shows it)
item(34, needs=["decision", BACK], ask=ASK, handoff=dict(HO), answers=[{"ts": now0 - 3600, "kind": "decision", "choice": "Yes", "via": "board"}])    # he answered after the hand-off, the record still reads not taken
item(35, needs=[BACK], mover=BACK, handoff=dict(HO))                                      # the item is no longer his to move
item(155, needs=["decision", BACK], ask=ASK, handoff=dict(HO), answers=[{"ts": now0 - 9000, "kind": "comment", "text": "an older word", "via": "github"}])      # his comment is older than the hand-off, and the item is still his: stays
item(156, needs=[BACK], mover=BACK, status="completed", handoff=dict(HO))                  # closed: untouched
OLD = [{"ts": now0 - 3 * DAY, "kind": "decision", "choice": "Yes", "via": "board"}]
item(158, needs=[BACK], mover=OWN, then=BACK, handoff=dict(HO), answers=list(OLD))         # an old answer, then a later deliberate mover=Oliver with then set and no needs (a record newer than the answer): left
item(159, su=now0 - 3600, needs=[BACK], mover=OWN, then=BACK, answers=list(OLD))           # the same with no record: the item's last write is newer than the answer: left
item(36, needs=[BACK], mover=OWN, then=OWN, wait_kind="relay", wait_event="Robin relays the quote", ask_by=day(5), handoff=dict(HO),
     answers=[{"ts": now0 - 3600, "kind": "decision", "choice": "Yes", "via": "board"}])    # waiting on news only he relays: its then (the post-wake mover) is he and must stay
before_mig = {n: raw(n) for n in (143, 152, 155, 156, 158, 159)}
(T / "store/a/32.json").unlink()                                                           # the guards-off fixture above is an item the pass would rightly fix
GH_CALLS = []
real_enabled, real_on_change = _gh.enabled, _gh.on_change
_gh.enabled = lambda: True; _gh.on_change = lambda *a, **k: GH_CALLS.append(a[0])
try:
    item(37, needs=[BACK]); writes.save("a37", _service_store._load("a37"))
    check("6c migration: (probe) the mirror stub sees an ordinary save", GH_CALLS == ["a37"], GH_CALLS)
    GH_CALLS.clear()
    done = migsvc.migrate_owner_mover()
    mig_calls = list(GH_CALLS)
finally:
    _gh.enabled, _gh.on_change = real_enabled, real_on_change
check("6c migration: it posts nothing to GitHub (mirror off), though it rewrote items", len(done) >= 5 and mig_calls == [], (done, mig_calls))
check("6c migration: it rewrites the items that need it, and no other", sorted(g for g in done if g in {f"a{n}" for n in [*range(28, 37), 49, 50]}) == ["a34", "a35", "a36", "a49", "a50"], done)
check("6c migration: an old answer followed by a deliberate mover=Oliver (with a later record, or no record) is left byte for byte", all(raw(n) == before_mig[n] for n in (158, 159)), None)
check("6c migration: a waiting item keeps its stored mover=Oliver (where he picks it up when the wait ends is written) and its then, and the stale hand-off line ends",
      mt(36)["mover"] == OWN and mt(36)["then"] == OWN and isinstance(mt(36)["handoff"]["taken_at"], float), mt(36))
check("6c settle: …the same through model.settle (a waiting item: only the mover, no then key; a hand-back to an agent: the agent mover and then cleared as Done does)",
      model.settle(rd(36), True) is None and model.settle({**rd(36), "metadata": {**mt(36), "mover": OWN}}, True) is None
      and model.settle({**rd(36), "metadata": {**mt(36), "mover": OWN}}, True, waiting=True) == {"mover": ""}
      and model.settle({**rd(143), "metadata": {**mt(143), "mover": OWN, "then": BACK}}, True) == {"mover": BACK, "then": ""}, model.settle({**rd(36), "metadata": {**mt(36), "mover": OWN}}, True))
check("6c migration: an agent mover on an item that waits on him becomes he, the agent in then", mt(49)["mover"] == OWN and mt(49)["then"] == BACK, mt(49))
check("6c migration: the mover he held in an agent's state with a then goes back to the agent", mt(50)["mover"] == BACK and "then" not in mt(50), mt(50))
check("6c migration: a mover Oliver stored where he never held the item (no record, no answer), a hand-off still his with no answer after it, and a closed item are left byte for byte", all(raw(n) == before_mig[n] for n in (143, 152, 155, 156)), None)
check("6c migration: his answer made after the hand-off ends the record, taken at the answer", mt(34)["handoff"]["taken_at"] == now0 - 3600, mt(34)["handoff"])
check("6c migration: a record to him on an item that is no longer his ends too", isinstance(mt(35)["handoff"]["taken_at"], float), mt(35)["handoff"])
check("6c migration: the clocks stay (updated and confirmed unchanged)", all(rd(n)["updated"] == now0 - 10 * DAY and rd(n)["confirmed"] == now0 - 10 * DAY for n in (49, 50, 34, 35)), [rd(n)["updated"] for n in (49, 50)])
check("6c migration: it is idempotent: a second pass rewrites nothing", migsvc.migrate_owner_mover() == [], None)
AN = lambda ts: [{"ts": ts, "kind": "decision", "choice": "Yes", "via": "board"}]
item(51, su=now0 - 3600, needs=[BACK], mover=OWN, then=BACK, answers=AN(now0 - 3600.5))   # no record: his answer within a second of the item's last write counts as letting go
item(38, needs=[BACK], mover=OWN, then=OWN, handoff=dict(HO), answers=AN(now0 - 3600))    # alive, then holds he: the mover drops to the default, and the then with it
item(39, needs=[BACK], mover=OWN, handoff=dict(HO), answers=AN(now0 - 3600))              # alive, no then: the mover just drops
done2 = migsvc.migrate_owner_mover()
check("6c migration: with no record, an answer within a second of the last write moves the mover back (and then goes, as Done does)", "a51" in done2 and mt(51)["mover"] == BACK and "then" not in mt(51), mt(51))
check("6c migration: an alive hand-back where then holds he: the mover drops to the default and the then goes with it (it stands beside an agent now)", "a38" in done2 and "mover" not in mt(38) and "then" not in mt(38), mt(38))
check("6c migration: …and with no then at all the mover just drops", "a39" in done2 and "mover" not in mt(39) and "then" not in mt(39), mt(39))
item(160, needs=[BACK], mover=BACK, then=OTHER, handoff=dict(HO))                        # alive, a session mover with a stray then and a hand-off record nobody took
_mig_err = io.StringIO()
with contextlib.redirect_stderr(_mig_err):
    done3 = migsvc.migrate_owner_mover()
check("6c migration: a session mover with a stray then: the then is dropped (the mover stays), the stale hand-off record ends, and no error line is printed",
      "a160" in done3 and mt(160)["mover"] == BACK and "then" not in mt(160) and isinstance(mt(160)["handoff"]["taken_at"], float) and "not settled" not in _mig_err.getvalue(), (done3, mt(160), _mig_err.getvalue()))
item(161, needs=[BACK], mover=BACK, then=OTHER)                                           # the same with no hand-off record at all: the then alone is what the pass rewrites
_mig_err = io.StringIO()
with contextlib.redirect_stderr(_mig_err):
    done4 = migsvc.migrate_owner_mover()
check("6c migration: a session mover with a stray then and no hand-off record: the pass still drops the then and reports the item, with no error line",
      "a161" in done4 and mt(161)["mover"] == BACK and "then" not in mt(161) and "not settled" not in _mig_err.getvalue(), (done4, mt(161), _mig_err.getvalue()))
# a live save where a wait replaces his state: then survives, not only the mover
item(40, needs=[BACK], mover=BACK)
it_d = _service_store._load("a40"); it_d["metadata"]["needs"] = ["decision", BACK]; it_d["metadata"]["ask"] = ASK
writes.save("a40", it_d)
it_d = _service_store._load("a40"); it_d["metadata"].update(needs=[BACK], wait_kind="relay", wait_event="Robin relays the quote", ask_by=day(5)); it_d["metadata"].pop("ask")
writes.save("a40", it_d)
check("6c mover: a save where a wait replaces his state leaves his stored mover alone (the on-save backstop does not settle a waiting item: he picks it up when the wait ends), then beside him", mt(40).get("mover") == OWN and mt(40).get("then") == BACK, mt(40))
set_cfg(guards=False, handoff=False)
item(157, needs=["decision", BACK], mover=BACK, ask=ASK)
check("6c migration: [model] guards = false and handoff = false: nothing to do", migsvc.migrate_owner_mover() == [], None)
set_cfg()
for n in list(range(28, 49)) + list(range(49, 170)): (T / f"store/a/{n}.json").unlink(missing_ok=True)
for p in (T / "store").glob("*/*.json"):
    if p.name != "projects.json" and json.loads(p.read_text()).get("subject") == "[home] his call, no mover named": p.unlink()

# ================================================================ 7. one mover in needs
item(82, needs=[FRONT])
refused_nw("7 second mover: two sessions in needs", 82, lambda: upd(82, needs=[FRONT, "home-beta-bg"]), "needs names more than one mover", "then=<session>", "who takes it after")
refused_nw("7 second mover: decision plus a session", 82, lambda: upd(82, needs=["decision", FRONT], ask=ASK), "decision plus", "then=<session>", f'Here that is the same call with needs=["decision"] and then="{FRONT}".')
refused_nw("7 second mover: …with two sessions beside decision no call is given (which one takes it after is the writer's choice)", 82, lambda: upd(82, needs=["decision", FRONT, "home-beta-bg"], ask=ASK), "needs names more than one mover", none=("Here that is",))
refused_nw("7 second mover: …and none for two sessions with no decision", 82, lambda: upd(82, needs=[FRONT, "home-beta-bg"]), "needs names more than one mover", none=("Here that is",))
upd(82, needs=["decision"], ask=ASK, then=BACK)
check("7 second mover: …one mover (decision) and the session in then passes", mt(82)["needs"] == ["decision"] and mt(82)["then"] == BACK, mt(82))
set_cfg(one_mover=False)
upd(82, needs=["decision", BACK], ask=ASK)
check("7 second mover: [model] one_mover = false allows it again (only that guard)", mt(82)["needs"] == ["decision", BACK], mt(82))
set_cfg()
item(83, needs=["decision", FRONT], ask=ASK)
upd(83, priority="p2")
check("7 second mover: an old item with decision plus a session takes a bookkeeping write (a priority)", mt(83).get("priority") == "p2", mt(83))
refused_nw("7 second mover: an old item with decision plus a session is judged whole on an edit of its text", 83, lambda: upd(83, description="- A thing\n- It lives here, edited\n- Done when done"), "decision plus")
refused_nw("7 second mover: …a write that sets a field of the state meets the guard (a backstop wake)", 83, lambda: upd(83, wake=day(2)), "decision plus", "then=<session>")
upd(83, needs=["decision"], then=BACK, wake=day(2))
check("7 second mover: …and the fix is then=", mt(83)["needs"] == ["decision"] and mt(83)["then"] == BACK and wk_(mt(83)) == day(2), mt(83))
item(84, needs=["decision"], ask=ASK)
_update_svc._update("a84", sender=BACK, wake=day(2))
check("7 second mover: a background agent's write that the server names into needs (decision + the writer) is the server's naming, not a second mover the writer made", wk_(mt(84)) == day(2), mt(84))
# on his decision a background agent's plain write names nobody (beside the decision it would read as the one to take the item at his answer)
item(43, needs=["decision"], ask=ASK)
_update_svc._update("a43", sender=BACK, next="team-back: carry on")
check("7 second mover: …a background agent's plain write on an item waiting on his decision is stored and names nobody", mt(43)["needs"] == ["decision"] and "team-back: carry on" in mt(43)["next"].split("\n"), mt(43))
# a background agent an item already names beside the decision (named by an older server): a later write by anyone else is not refused for it (a background agent of the project is never a second mover)
item(43, needs=["decision", BACK], ask=ASK)
upd(43, wake=day(2))
check("7 second mover: …and a front agent's later wake on it passes (the background agent in needs is no second mover)", wk_(mt(43)) == day(2), mt(43))
item(45, needs=[FRONT])
_update_svc._update("a45", sender=BACK, next="team-back: carry on")
check("7 second mover: …the same for a front agent in needs and a background write", BACK in mt(45)["needs"] and FRONT in mt(45)["needs"], mt(45))
upd(45, wake=day(2))
check("7 second mover: …a later wake passes", wk_(mt(45)) == day(2), mt(45))
item(200, needs=[BACK, OTHER])
upd(200, wake=day(2))
check("7 second mover: two background agents of the project are no second mover either", wk_(mt(200)) == day(2), mt(200))
refused_nw("7 second mover: …but decision plus another project's background agent beside them is", 200, lambda: upd(200, needs=["decision", BACK, "home-beta-bg"], ask=ASK), "needs names more than one mover")

# a time wait with no words: the refusal of a near date gives the bare dated wait to send instead, and that call goes through the tool
item(960, needs=[BACK])
refused_nw("7 time wait: a near date with wait_kind=time and no words is refused with the call to send instead", 960, lambda: upu(960, wait_kind="time", until=day(3)), "with no reason", f'this call without wait_kind and wait_basis, with a bare until and a wait_reason: until="{day(3)}", wait_reason="<what you check then>"')
upu(960, until=day(3), wait_reason="the build still runs until that day")
check("7 time wait: …the same call without wait_kind, with wait_reason, goes through", W.stored_until(mt(960)) == day(3) and not mt(960).get("wait_kind"), mt(960))
item(961, needs=[BACK], until=day(2), next="team-back: one\nteam-back: two")
refused_nw("7 time wait: on an item that stores a date the refusal says what a later one takes beside it", 961, lambda: upu(961, wait_kind="time", until=day(3)), "with no reason",
           "where that moves a stored date later, also mark a step done or dropped or write the next step in it")
refused_nw("7 time wait: …since the date alone, moved later, is refused", 961, lambda: upu(961, until=day(3), wait_reason="the build still runs until that day"), "clock pushed out")
upu(961, until=day(3), wait_reason="the build still runs until that day", done=[1])
check("7 time wait: …and with a step marked done it goes through", W.stored_until(mt(961)) == day(3) and not mt(961).get("wait_kind"), mt(961))

# ================================================================ 8. every next line names who takes it
item(85, needs=[BACK])
refused_nw("8 next: a line with no name is refused and quoted", 85, lambda: upd(85, next="look into the cache"), "next line 'look into the cache' does not say who takes it", "<name>:", "background agent")
refused_nw("8 next: …one bad line among good ones", 85, lambda: upd(85, next="home-front: look\nthen check it"), "'then check it'")
upd(85, next="Kim: send the contract")      # any `<name>:` opens a line (an outside party's too); next_rules.unnamed (N1) owns who may be named
check("8 next: …a name no one knows is a name (an outside party): it passes", "Kim: send the contract" in mt(85)["next"], mt(85))
refused_nw("8 next: …a name in the body is no name", 85, lambda: upd(85, next="Ask team-back to look into the cache"), "does not say who takes it")
upd(85, next="home-front: look into the cache\n  detail under it\n- Oliver: in PowerShell run `ssh -t box-a 'systemctl status x'`\n**team-back:** then check the log\n(rank dropped: noted by the server)")
check("8 next: …names, list markers, bold, an indented line and a server note pass", "Oliver: in PowerShell run" in mt(85)["next"], mt(85))
item(86, needs=[BACK], next="no name on this old line")
upd(86, priority="p2")
check("8 next: an old item whose next has no name takes an update that does not set next", mt(86)["priority"] == "p2" and mt(86)["next"] == "no name on this old line", mt(86))

# ================================================================ 9. a wait in next, on an alive item
item(87, needs=[BACK])
refused_nw("9 next wait: a line on the precise list is refused with the line, the fix named", 87, lambda: upd(87, next="home-front: wait for the PR to merge"), "next line 'home-front: wait for the PR to merge' reads as a wait (wait for / on / until)",
           "alive item", "set the wait itself", "write the action")
refused_nw("9 next wait: …\"waits for\", the fix named with the wait fields and a reword", 87, lambda: upd(87, next="home-front: this item waits for PR 12 to release"), "reads as a wait (waits for)", "until=YYYY-MM-DD", "wait_kind=event", "wait_event=", "reword the line")
refused_nw("9 next wait: …until a pull request merges", 87, lambda: upd(87, next="home-front: keep it until PR 12 merges"), "(until X merges / releases)")
refused_nw("9 next wait: …after a release", 87, lambda: upd(87, next="home-front: tell Robin after PR 12 releases"), "(after X merges / releases)")
upd(87, next="home-front: run `waits for` in the test, then merge it and release it after review")
check("9 next wait: a code span and plain actions that only share words pass", "then merge it" in mt(87)["next"], mt(87))
refused_nw("9 next wait: …until a date", 87, lambda: upd(87, next="home-front: park the work until 2026-11-02"), "until a date or item")
refused_nw("9 next wait: …an item id", 87, lambda: upd(87, next="home-front: blocked on board#12"), "blocked on / by")
refused_nw("9 next wait: …Japanese", 87, lambda: upd(87, next="home-front: 返信待機"), "wait word")
upd(87, next="home-front: no waiting for a slot, run it now")
check("9 next wait: a negation passes", "no waiting" in mt(87)["next"] and "model_flags" not in mt(87), mt(87))
upd(87, next="home-front: ship it when the build is green, after the review")
check("9 next wait: the broad list is accepted and nothing is stored for it", "when" in mt(87)["next"] and "model_flags" not in mt(87), mt(87))
check("9 next wait: …get shows the flag", "flag: next uses when, after" in _wt_get.stackshot_get("a87"), _wt_get.stackshot_get("a87"))
upd(87, next="home-front: ship it now")
check("9 next wait: …a next with none shows no flag", "model_flags" not in mt(87) and "flag: next uses" not in _wt_get.stackshot_get("a87"), mt(87))
item(97, needs=[BACK], next="home-front: ship it when the build is green")
writes.save("a97", {**rd(97), "metadata": {**mt(97), "model_flags": {"next_wait_words": ["when"]}}})      # an item stored before the flag was removed
upd(97, next="home-front: ship it after the review")
check("9 next wait: …a write that sets next drops a flag an older write stored", "model_flags" not in mt(97), mt(97))
upd(87, description="- A thing\n- It lives here, edited\n- Done when done")
item(88, needs=[BACK])
upd(88, wait_kind="relay", wait_event="Robin", ask_by=FUT, next="home-front: waiting for Robin's reply")
check("9 next wait: on a waiting item the line is the record of the wait and passes", "waiting for Robin" in mt(88)["next"], mt(88))
item(89, needs=[BACK], next="home-front: waiting for the build")
upd(89, description="- A thing\n- It lives here, edited\n- Done when done")
check("9 next wait: an old alive item with such a line is not blocked by an update that leaves next alone", rd(89)["description"].endswith("edited\n- Done when done"), rd(89))
item(90, needs=[BACK], next="home-front: waiting for the build", model_flags={"next_wait_words": ["when"]})
_update_svc._update("a90", sender="home-front", status="completed", outcome="done", reason="finished", description="- The thing is done and closed")
check("9 next wait: a close is never refused, and drops the flag", rd(90)["status"] == "completed" and "model_flags" not in mt(90), mt(90))

# ---- 9b. the same wait words in a step status line (`work`): refused on an alive item with no wait, the same way out
KO_WORK = "".join(map(chr, (0xC791, 0xC5C5, 0xC911)))      # a Korean "working" line, built from code points so no Hangul sits in the file
def upw(i, **kw): return _update_svc._update(f"a{i}", sender=BACK, **kw)      # the session that moves the item writes its step status
REAL_WORK = {"text": "23:58 after-count waits for Tue records", "state": "in progress"}
item(870, needs=[BACK], next="team-back: do the thing")
refused_nw("9b work wait: the real case (a work line that says the item waits) is refused on update, the line quoted and the fix named", 870, lambda: upw(870, work=REAL_WORK),
           "work line '23:58 after-count waits for Tue records' reads as a wait (waiting on a time or day) on an alive item", "a work line says what is done now", "set the wait itself", "until=YYYY-MM-DD", "write the work line as what is done now")
refused_nw("9b work wait: …also as a plain string and as a JSON string", 870, lambda: upw(870, work=json.dumps(REAL_WORK)), "reads as a wait")
for k, line in enumerate(("wait for the PR to merge", "waiting for Robin's reply", "blocked on the release", "park the work until 2026-11-02", "this item waits for PR 12 to release", "ends overnight", "in the morning",
                          "once the run finishes", "until 09:00", "waiting on the 09:00 timer"), 1):
    refused_nw(f"9b work wait: {line!r} is refused", 870, lambda line=line: upw(870, work={"text": line, "state": "in progress"}), "work line", "reads as a wait", "alive item")
for k, line in enumerate(("PR open, scan running", "builder writing the test", "waiting on own CI", "running tests until green", "reviewing the diff", "no need to wait for the 09:00 timer", "run `waits for` in the test", "会議資料を作成中", KO_WORK), 1):
    item(871 + k, needs=[BACK], next="team-back: do the thing")
    upw(871 + k, work={"text": line, "state": "in progress"})
    check(f"9b work wait: ordinary work line {line!r} is accepted and stored", line in json.dumps(rd(871 + k)["metadata"], ensure_ascii=False), rd(871 + k)["metadata"])
item(890, needs=[BACK], next="team-back: do the thing")
upw(890, work=REAL_WORK, wait_kind="relay", wait_event="Robin", ask_by=FUT)
check("9b work wait: the same text with the wait set in the same call is accepted and stored", "waits for Tue records" in json.dumps(rd(890)["metadata"]), rd(890)["metadata"])
item(891, needs=[BACK], next="team-back: do the thing", wait_kind="relay", wait_event="Robin", ask_by=FUT)
upw(891, work=REAL_WORK)
check("9b work wait: an item that already waits takes the line", "waits for Tue records" in json.dumps(rd(891)["metadata"]), rd(891)["metadata"])
item(892, needs=[BACK], next="team-back: do the thing")
upw(892, work={"text": "waits for Tue records", "state": "done"})
check("9b work wait: a line marked done is what happened, not a wait: it is not judged", rd(892)["status"] == "open", rd(892))
item(894, needs=[BACK], next="team-back: do the thing")
upw(894, priority="p2")
check("9b work wait: an update that sets no work line judges none", mt(894)["priority"] == "p2", mt(894))

# ================================================================ 10. the re-park test: structured fields only
item(91, needs=[BACK])
basis = lambda: f"vendor visit booked for {day(12)}"
upd(91, hold=True, wake=day(2), wait_basis=basis())
upd(91, wake=day(3), wait_basis=basis())
check("10 re-park: the first move of a parked item's wake is counted", mt(91).get("repark") == 1, mt(91))
upd(91, next="home-front: look at it once more")
check("10 re-park: …an edit of next changes nothing: the count stays", mt(91).get("repark") == 1 and wk_(mt(91)) == day(3), mt(91))
upd(91, description="- A thing\n- It lives somewhere else\n- Done when done")
check("10 re-park: …nor does the description", mt(91).get("repark") == 1, mt(91))
upd(91, wake=day(4), wait_basis=basis(), next="home-front: and once more")
check("10 re-park: …a re-park that also edits next is still a re-park: the second", mt(91).get("repark") == 2, mt(91))
refused_nw("10 re-park: …so the third, whose only other change is next and the description, is refused", 91, lambda: upd(91, wake=day(5), wait_basis=basis(), next="home-front: another line", description="- A thing\n- Reworded again\n- Done when done"),
           "re-parked 2 times in a row with nothing else changed", "third move of its wake")
upd(91, mover=OTHER, wake=day(5), wait_basis=basis())
check("10 re-park: a change of a structured field (the post-wake mover) is a real change: allowed, and the count starts again", "repark" not in mt(91) and wk_(mt(91)) == day(5), mt(91))
check("10 re-park: the compared fields are the structured ones", "wait_kind" in gates._REPARK_FIELDS and "needs" in gates._REPARK_FIELDS and "next" not in gates._REPARK_FIELDS and "description" not in gates._substance({"metadata": {}}), gates._REPARK_FIELDS)

# ================================================================ 11. an alarming word
item(92, needs=[BACK])
refused_nw("11 alarm: a next line with leak is refused with the everyday word", 92, lambda: upd(92, next="home-front: remove the leak in the cache"), "next uses \"leak\"", "leftover files", "everyday words")
refused_nw("11 alarm: …a subject with quota", 92, lambda: upd(92, subject="[home] raise the quota"), "subject uses \"quota\"", "limit or disk space")
refused_nw("11 alarm: …an ask with credentials", 92, lambda: upd(92, needs=["decision"], ask="Decide: rotate the Credentials · Recommend: yes · Stakes: low · By: no date"), "ask uses \"Credentials\"", "sign-in")
refused_nw("11 alarm: …kill", 92, lambda: upd(92, next="home-front: kill the old pane"), "kill", "stop")
refused("11 alarm: …a create with exposed in its subject", lambda: _wt_create._create(subject="[home] the port is exposed", description=DESC, project="projects/alpha", owner="home-front", next="home-front: close it"), "subject uses \"exposed\"", "visible")
upd(92, next="home-front: run `kill 4242` on the box, a killer feature stays")
check("11 alarm: a code span and a longer word are not the alarming word", "kill 4242" in mt(92)["next"], mt(92))

# ================================================================ the words
W_ = mg.wait_lines
check("words: monitor, thumbs, satisfied, money, thus are no weekday: no date word in a quote, no `until <date>` in next",
      not any(mg.has_wait_words(q) for q in ("monitor the thumbs", "satisfied with the money", "thus it works", "the sunny side", "a moneyed man")) and all(not W_(f"home-front: ship it until {w} lands")[0] for w in ("monitor", "thumbs", "satisfied", "money", "thus")),
      [W_(f"home-front: ship it until {w} lands") for w in ("monitor", "thumbs", "satisfied", "money", "thus")])
check("words: a weekday name or its abbreviation is a date word (Mon, Tues, Thur, Thursday, Sun)", all(mg.has_wait_words(f"until {d}") for d in ("Mon", "Tues", "Thur", "Thursday", "sun", "Wed")) and W_("home-front: ship it until Thursday")[0] and W_("home-front: ship it until Tues")[0], None)
check("words: a bare ordinal or a fraction is no date word (the 2nd, 2/3)", not mg.has_wait_words("the 2nd of three") and not mg.has_wait_words("2/3 done") and not W_("home-front: finish until 2/3 of the tests pass")[0] and mg.has_wait_words("Oct 3rd"), None)
check("words: a time wait whose quote only has such a word is still without a reason (the snooze guard)", not mg.has_wait_words("I like the monitor, thanks") and mg.has_wait_words("park it until Monday"), None)
for line in ("home-front: build the Waiting lane", "home-front: implement the waiting state", "home-front: fix the waiting.py bug", "home-front: check whether the test waits for the lock", "home-front: fix the loop that waits for input", "home-front: add a test that waits for the timer", "home-front: make sure it waits for the lock", "home-front: after the refactor make sure the mutex releases on error", "home-front: run the job until the lock releases"):
    check(f"words: {line!r} is no wait", not W_(line)[0], W_(line))
check("words: wait for, waiting on, waiting for, waiting to hear stay precise", all(W_(l)[0] for l in ("home-front: wait for CI", "home-front: waiting on Robin", "home-front: waiting for the build", "home-front: waiting to hear back", "home-front: waits on Robin")), None)
check('words: "at once" means immediately, so it is no wait word; a plain once still is',
      W_("home-front: restart it at once\nhome-front: At once, fix what the last merge broke") == ([], [])
      and W_("home-front: restart it once")[1] == ["once"] and W_("home-front: restart it once it lands")[0] and W_("home-front: look at the log once it lands")[0],
      [W_("home-front: restart it at once"), W_("home-front: At once, fix what the last merge broke")])
from stackshot.model import work as _work      # noqa: E402
ex_ = re.search(r'A PR past review is not "waiting for release": write "([^"]+)"', pathlib.Path(STACK, "stackshot/web/tools/text/update.md").read_text(encoding="utf-8"))
check("words: the update tool's example work line for a reviewed PR is stored whole and reads as no wait",
      ex_ and len(ex_.group(1)) <= _work.TEXT_MAX and mg.work_wait(ex_.group(1)) == ("", ""), ex_ and (len(ex_.group(1)), mg.work_wait(ex_.group(1))))
check("words: an aside in parentheses is not read by the until-date and once patterns (the cancel line passes)",
      not W_("Oliver: cancel the plan before Wed Jan 14th (a cancellation keeps the service until Jan 20th)")[0] and not W_("home-front: merge it (once it lands the site updates)")[0], None)
check("words: …but wait for / waiting on / blocked on / on hold stay precise inside parentheses", all(W_(l)[0] for l in ("home-front: ship it (waiting on Robin)", "home-front: ship it (wait for CI)", "home-front: ship it (blocked on board#5)", "home-front: ship it (on hold)")), None)
check("words: a negation ends at a clause boundary (a comma, semicolon, colon, full stop, but)",
      W_("home-front: no change needed, wait for CI")[0] and W_("home-front: nothing to do now; waiting on Robin")[0] and W_("home-front: not much left but wait for CI")[0] and not W_("home-front: no waiting for a slot")[0] and not W_("home-front: no need to wait for CI")[0], None)
check("words: a fenced block is code, not prose (guards 8, 9 and 11)", not W_("home-front: run\n```\nwait for it\n```")[0] and mg.alarm_in("home-front: run\n```\nkill -9 1\n```") == ("", "")
      and [n for _, n in mg.next_openers("home-front: run\n```\nfoo bar\nmake test\n```")] == ["home-front"], None)
check("words: the refusal texts of guards 8, 9 and 11 ask for backticks around file names, commands and code", all("backticks" in t for t in (
      [p.text for p in mg.check({"status": "open", "subject": "[home] x", "metadata": {"project": "projects/alpha", "owner": U["home-front"], "next": "look at it"}}, mg.Ctx(), touched={"next"})[0]]
      + [p.text for p in mg.check({"status": "open", "subject": "[home] x", "metadata": {"project": "projects/alpha", "owner": U["home-front"], "next": "home-front: waiting on Robin"}}, mg.Ctx(), touched={"next"})[0]]
      + [p.text for p in mg.check({"status": "open", "subject": "[home] x", "metadata": {"project": "projects/alpha", "owner": U["home-front"], "next": "home-front: the leak"}}, mg.Ctx(), touched={"next"})[0]])), None)
check("words: a ```y``` line is no fence: the wait line after it is judged", W_("home-front: x\n```y```\nwait for z")[0] and W_("home-front: x\n```y```\nwait for z")[0][0][0] == "wait for z", W_("home-front: x\n```y```\nwait for z"))
check("words: an unclosed fence is no fence: its lines are judged (a wait line, a line with no name)", bool(W_("home-front: x\n```\nwait for z")[0]) and [n for _, n in mg.next_openers("home-front: x\n```\nfoo bar")][-1] == "", None)
check("words: a proper fenced block (with an info string) still exempts its lines", not W_("home-front: x\n```bash\nwait for z\n```")[0] and not W_("home-front: x\n~~~\nwait for z\n~~~")[0] and mg.alarm_in("```\nkill 1\n```") == ("", ""), None)
check("words: …and the line after the closing fence is judged again", W_("home-front: x\n```\nfoo\n```\nwait for z")[0], None)
item(201, needs=[FRONT], next="home-front: start")
upd(201, next="cse_0123456789abcdef: carry on")
check("8 next: a cloud session's name (cse_…) opens a line", mt(201)["next"].startswith("cse_0123"), mt(201))

# ================================================================ when a guard runs
item(93, owner=U["home-lost"], needs=[], next="look into it, quota is low")
before = rd(93)
upd(93, description="- A thing\n- It lives here, edited\n- Done when done")
check("when: an old item that fails several guards takes a description edit", rd(93)["description"].endswith("edited\n- Done when done"), rd(93))
upd(93, priority="p2"); upd(93, goal="The thing is looked into")
check("when: …a priority, a goal (a guard on its own field)", mt(93)["priority"] == "p2" and mt(93)["goal"].startswith("The thing"), mt(93))
_wt_complete.stackshot_confirm("a93", sender="home-front")
check("when: …a confirm", rd(93)["confirmed"] > before["confirmed"], None)
refused_nw("when: …setting next brings the field's own guards back, and only those (no mover refusal)", 93, lambda: upd(93, next="still no name, a leak"), "next line", "does not say who takes it", "\"leak\"", none=("is alive", "mover"))
refused_nw("when: …a state field brings the invariants back, and only those (no next refusal)", 93, lambda: upd(93, needs=["decision", "home-beta-bg"], ask=ASK), "needs names more than one mover", none=("does not say who takes it",))
_update_svc._update("a93", sender="home-front", status="completed", outcome="done", reason="finished", description="- The thing is done and closed")
check("when: a close is never blocked, whatever the old item fails", rd(93)["status"] == "completed", rd(93))
refused_nw("when: a reopen is a create again: every guard judges it", 93, lambda: _update_svc._update("a93", sender="home-front", status="open", next="no name here, a leak"), "next line", "does not say who takes it")
_update_svc._update("a93", sender="home-front", status="open", next="home-front: back again", mover=BACK)
check("when: …with a mover it reopens", rd(93)["status"] == "open" and mt(93)["mover"] == BACK, mt(93))
item(94, needs=[BACK], mover="home-nobody")
_update_svc._update("a94", sender="home-front", status="completed", outcome="done", reason="finished", description="- The thing is done and closed")
check("when: a close passes with a mover that is no one", rd(94)["status"] == "completed", rd(94))

# ================================================================ the switch
item(95, needs=[BACK])
refused_nw("switch: on (the default, with no [model] section), a nameless next is refused", 95, lambda: upd(95, next="no name here"), "does not say who takes it")
set_cfg(guards=False, handoff=False)      # the guards are off and the mover is no one: the hand-off's send-time guard (handoff suite) would refuse it
upd(95, next="no name here, a leak, waiting for it", mover="home-nobody", needs=[BACK, OTHER])
check("switch: [model] guards = false: none of the guards refuses (and no flag is written)", mt(95)["next"].startswith("no name") and mt(95)["mover"] == "home-nobody" and "model_flags" not in mt(95), mt(95))
refused_nw("switch: …the form checks of PR 1 still do (a bad wait_kind)", 95, lambda: upd(95, wait_kind="soon"), "wait_kind is one of")
set_cfg()
_cfg.CFG.pop("model", None)
refused_nw("switch: removing the section leaves the default: on", 95, lambda: upd(95, next="no name again"), "does not say who takes it")
# [model] guards = false restores today's behaviour entirely: the re-park test and the wait_basis rule too
item(202, needs=[BACK], hold=True, wake=day(2), wait_basis={"text": f"visit on {day(9)}", "wake": day(2), "by": "x", "at": 1.0})
item(203, needs=[BACK], hold=True, wake=day(2))
upd(202, wake=day(3), wait_basis=f"visit on {day(9)}"); upd(202, next="home-front: look again")
check("switch: guards on: a next edit does not reset the re-park count", mt(202).get("repark") == 1, mt(202))
upd(203, wait_basis=f"visit on {day(9)}")
check("switch: guards on: a held wake within the cap takes a basis (a time wait carries a reason)", W.basis_of(mt(203)) if False else mt(203).get("wait_basis"), mt(203))
set_cfg(guards=False)
item(204, needs=[BACK], hold=True, wake=day(2))
upd(204, wake=day(3))
check("switch: guards off: a plain re-park counts as before", mt(204).get("repark") == 1, mt(204))
upd(204, next="home-front: look a third time")
check("switch: guards off: …and a next edit resets the count (today's test: every field but the wait's own)", "repark" not in mt(204), mt(204))
basis_203 = mt(203).get("wait_basis")
upd(203, wait_basis=f"visit on {day(8)}")
check("switch: guards off: a basis on a held wake within the cap is not needed again: it is dropped, the stored one stays", mt(203).get("wait_basis") == basis_203 and basis_203 is not None, mt(203))
set_cfg()

# ================================================================ a create that passes, and the multi-problem refusal
out = _wt_create._create(subject="[home] a good create", description=DESC, project="projects/alpha", owner="home-front", next="home-front: write it", needs=[BACK], goal="It is written")
check("create: a write that meets every guard passes", "created s" in out, out)
refused("create: several problems are listed in one refusal, each with its fix", lambda: _wt_create._create(subject="[home] bad create", description=DESC, project="projects/alpha", owner="home-front",
                                                                                                          next="look into the quota", mover="home-nobody", goal="TBD"),
        "Refused: 4 problems", "(1)", "(2)", "(3)", "(4)", "quota", "placeholder", "does not say who takes it", "home-nobody", none=("in this call", "no pane of it is in the heartbeat"))      # the guards' own list, as before: the hand-off says the unknown mover again and keeps no fault of its own
refused("create: the guards' own problems, with no other gate refusing, keep the guards' own list", lambda: _wt_create._create(subject="[home] bad create", description=DESC, project="projects/alpha", owner="home-front",
                                                                                                          next="look into the quota", goal="TBD"),
        "Refused: 3 problems. (1)", "(2)", "(3)", "quota", "placeholder", "does not say who takes it", none=("in this call",))

# ================================================================ the report on the existing items
for g in ("a60", "a61", "a62", "a63", "a64", "a65", "a66", "a67", "a68", "a69", "a70", "a71", "a72", "a73", "a74", "a75", "a76", "a77", "a78", "a79", "a80", "a81", "a82", "a83", "a84", "a85", "a86",
          "a87", "a88", "a89", "a91", "a92", "a93", "a95"):
    p = T / f"store/a/{g[1:]}.json"
    if p.exists(): p.unlink()
for p in (T / "store/s").glob("*.json"): p.unlink()
for p in (T / "store/a").glob("*.json"): p.unlink()
item(1, needs=[BACK])                                                                                   # passes everything
item(2, owner=U["home-lost"], needs=[], mover="home-lost")                                                    # a mover that is no one (its pane is gone)
item(3, needs=[BACK], mover="home-nobody")                                                                 # …stored
item(4, needs=[BACK], wait_kind="anchor", wait_event="merged")                                           # wait input + no end
item(5, needs=[BACK], wait_kind="relay", wait_event="Robin", mover="home-nobody", ask_by=FUT)    # post-wake mover
item(6, needs=[BACK], hold=True, wake=day(3))                                                            # snooze
item(7, needs=[BACK], next="home-front: TBD")                                                              # filler
item(8, needs=["decision", FRONT], ask=ASK, hold=True)                                                    # decision + hold, second mover
item(9, needs=[FRONT, "home-peer"])                                                                             # second mover
item(10, needs=[BACK], next="do it")                                                                     # next with no name
item(11, needs=[BACK], next="home-front: waiting for Robin")                                                # wait in next
item(12, needs=[BACK], subject="[home] the quota", next="home-front: when it is ready")                      # alarming word + a flag only
item(13, needs=[BACK], wait_kind="relay", wait_event="Robin")                                             # no end (post-wake: the owner default stands)
item(14, status="completed", needs=[], outcome="done", next="")                                          # closed with an outcome
item(15, status="completed", needs=[], next="")                                                          # closed without
item(16, status="completed", needs=[], next="")
item(17, needs=[BACK], hold=True, wake=day(3), wait_basis={"text": f"visit {day(4)}", "wake": day(3), "by": "x", "at": 1.0})   # waiting, a real date: fine, default post-wake
ctx = mg.Ctx(now=now0, label=_fleet_sessions_registry._session_label, shown=_gh.shown)
items = {f"a{i}": rd(i) for i in range(1, 18)}
rep = mg.report(items, ctx)
ids = lambda k: sorted(int(g[1:]) for g in rep.ids.get(k, []))
check("report: counts open and closed", rep.open == 14 and rep.closed == 3, (rep.open, rep.closed))
check("report: mover → 2 and 3", ids("mover") == [2, 3], rep.ids)
check("report: wait input → 4; post-wake mover → 5; snooze → 6", ids("wait_input") == [4] and ids("post_wake") == [5] and ids("snooze") == [6], rep.ids)
check("report: filler → 7; decision + hold → 8; second mover → 8 and 9", ids("filler") == [7] and ids("decision_hold") == [8] and ids("second_mover") == [8, 9], rep.ids)
check("report: next with no name → 10; a wait in next → 11; an alarming word → 12; no end → 4 and 13", ids("next_unnamed") == [10] and ids("next_wait") == [11] and ids("alarm") == [12] and ids("no_end") == [4, 13], rep.ids)
check("report: the closed items without an outcome → 15 and 16; the broad list flags 12", ids(mg.CLOSED_NO_OUTCOME) == [15, 16] and rep.flagged == ["a12"], (rep.ids, rep.flagged))
check("report: what rests on a default is counted (alive items with no stored mover, waiting ones with no mover)", rep.defaulted.get("mover", 0) >= 7 and rep.defaulted.get("picker", 0) >= 4, rep.defaulted)
line = mg.brief_line(rep)
check("report: the brief line is one line of counts", line.startswith("model guards would refuse on existing items: mover 2 · wait input 1 · post-wake mover 1 · snooze 1 · filler 1 · wait with no end 2 · decision that is parked 1 · second mover 2 · next line with no name 1 · wait in next 1 · alarming word 1 · closed without an outcome 2")
      and "\n" not in line, line)
text = mg.full_text(rep, _gh.shown)
check("report: the full text lists the ids per guard, an example refusal each, the flags and the defaults", "mover: 2: a2, a3" in text and "closed without an outcome: 2: a15, a16" in text and "e.g. a2:" in text and "flagged for broad wait words in next (when, once, after, until; accepted, not refused): 1: a12" in text and "resting on a default" in text, text)
check("report: a clean board says nothing", mg.brief_line(mg.report({"a1": rd(1), "a14": rd(14)}, ctx)) == "", None)
_notes_tool._GUARD_REPORT.update(at=0.0, rep=None)
brief = _wt_brief.stackshot_brief()
check("report: stackshot_brief carries the line (the store's items, read only)", "model guards would refuse on existing items: mover 2" in brief and brief.count("model guards would refuse") == 1, brief[:600])
set_cfg(guards=False); _notes_tool._GUARD_REPORT.update(at=0.0, rep=None)
check("report: …with the guards off it still reads, and says they are off", "(the guards are off: [model] guards = false)" in _wt_brief.stackshot_brief(), None)
set_cfg(); _notes_tool._GUARD_REPORT.update(at=0.0, rep=None)
snap = {p.name: p.read_text() for p in (T / "store/a").glob("*.json")}
_notes_tool._model_report(0)
check("report: existing items are only read: no file changed", snap == {p.name: p.read_text() for p in (T / "store/a").glob("*.json")}, None)
cli = subprocess.run([sys.executable, os.path.join(STACK, "stackshot/tools/model_guard_report.py")], capture_output=True, text=True, env={**os.environ, "STACKSHOT_CONFIG": f"{tmp}/stackshot.toml", "STACKSHOT_FLEET_DIR": f"{tmp}/fleet"})
check("report: tools/model_guard_report.py prints the full report", cli.returncode == 0 and "model guards on 14 open and 3 closed items" in cli.stdout and "mover: 2: board#2, board#3" in cli.stdout, (cli.returncode, cli.stdout[:500], cli.stderr[-500:]))
cl = subprocess.run([sys.executable, os.path.join(STACK, "stackshot/tools/model_guard_report.py"), "--line"], capture_output=True, text=True, env={**os.environ, "STACKSHOT_CONFIG": f"{tmp}/stackshot.toml", "STACKSHOT_FLEET_DIR": f"{tmp}/fleet"})
check("report: …--line the one line, --json the ids", cl.stdout.startswith("model guards would refuse on existing items: mover 2") and json.loads(subprocess.run([sys.executable, os.path.join(STACK, "stackshot/tools/model_guard_report.py"), "--json"], capture_output=True, text=True,
      env={**os.environ, "STACKSHOT_CONFIG": f"{tmp}/stackshot.toml", "STACKSHOT_FLEET_DIR": f"{tmp}/fleet"}).stdout)["guards"]["mover"] == ["a2", "a3"], cl.stdout[:300])

# ---- 6d, the dry run: the open items that already have the owner-as-mover mismatch (tools/model_guard_report.py --owner-mover [--store DIR])
item(18, needs=[BACK], state="doing", mover=OWN, expected_by=day(2), subject="[home] the owner moves a doing item")                 # the mismatch
item(19, needs=[BACK], state="your-step", mover=OWN, step=STEP, subject="[home] his step")                                          # fine: his step
item(20, needs=["decision"], ask=ASK, mover=OWN, subject="[home] his ask")                                                          # fine: his ask
item(21, needs=[BACK], mover=OWN, subject="[home] owner mover, no state stored")                                                     # the mismatch, derived state
item(22, needs=[BACK], hold=True, wake=day(3), mover=OWN, wait_basis={"text": f"visit {day(4)}", "wake": day(3), "by": "x", "at": 1.0}, subject="[home] waiting, mover stored")   # waiting: not judged
item(23, status="completed", needs=[], mover=OWN, outcome="done", next="", subject="[home] closed")
rows = mg.owner_mover_rows({f"a{i}": rd(i) for i in range(18, 24)}, ctx)
check("dry run: owner_mover_rows lists the open items with the owner as mover and no step or ask: id, subject, mover, state, creator", [r["id"] for r in rows] == ["a18", "a21"]
      and rows[0]["subject"] == "[home] the owner moves a doing item" and rows[0]["mover"] == OWN and rows[0]["state"] == "doing" and rows[1]["state"] == "doing (derived)" and rows[0]["creator"], rows)
check("dry run: …the report's guard count agrees", sorted(mg.report({f"a{i}": rd(i) for i in range(18, 24)}, ctx).ids.get("owner_mover", [])) == ["a18", "a21"], None)
env_ = {**os.environ, "STACKSHOT_CONFIG": f"{tmp}/stackshot.toml", "STACKSHOT_FLEET_DIR": f"{tmp}/fleet"}
cd = subprocess.run([sys.executable, os.path.join(STACK, "stackshot/tools/model_guard_report.py"), "--owner-mover", "--store", str(T / "store")], capture_output=True, text=True, env=env_)
check("dry run: tools/model_guard_report.py --owner-mover --store DIR prints a count and one line per item", cd.returncode == 0 and cd.stdout.startswith("2 open item(s) with the board's owner as mover and no step or ask")
      and "board#18 | [home] the owner moves a doing item | mover " + OWN + " | state doing | created by " in cd.stdout and "board#21 |" in cd.stdout and f"board#{BID_B}" not in cd.stdout and "board#22" not in cd.stdout, (cd.returncode, cd.stdout, cd.stderr[-300:]))
cj = subprocess.run([sys.executable, os.path.join(STACK, "stackshot/tools/model_guard_report.py"), "--owner-mover", "--json", "--store", str(T / "store")], capture_output=True, text=True, env=env_)
check("dry run: …--json is the list of records", cj.returncode == 0 and [r["id"] for r in json.loads(cj.stdout)] == ["a18", "a21"] and set(json.loads(cj.stdout)[0]) == {"id", "subject", "mover", "state", "creator", "gap"}, cj.stdout[:300])
snap2 = {pth.name: pth.read_text() for pth in (T / "store/a").glob("*.json")}
subprocess.run([sys.executable, os.path.join(STACK, "stackshot/tools/model_guard_report.py"), "--owner-mover", "--store", str(T / "store")], capture_output=True, text=True, env=env_)
check("dry run: read only: no file of the store changed", snap2 == {pth.name: pth.read_text() for pth in (T / "store/a").glob("*.json")}, None)
cn = subprocess.run([sys.executable, os.path.join(STACK, "stackshot/tools/model_guard_report.py"), "--owner-mover", "--store", str(T / "no-such-folder")], capture_output=True, text=True, env=env_)
check("dry run: --store with a missing folder is an error, not an empty report", cn.returncode == 2 and "not a folder" in cn.stderr, (cn.returncode, cn.stderr))

# ================================================================ 3b. a park stated by wait_kind=time on his checked words: they are its reason, read with the instance's own date words
def _ko(*points): return "".join(chr(p) for p in points)      # Korean text built from code points: the public repo keeps no Hangul run in its files
KO_QUOTE = _ko(50724, 45720, 51008, 32, 51068, 51060, 32, 47566, 50520, 45348, 46, 32, 45236, 51068, 32, 50724, 51204, 50640, 32, 48337, 50896, 50640, 32, 44032, 32, 48400, 50556, 44192, 45796, 46)      # "It was a busy day today. I should go to the hospital tomorrow morning."
KO_SHORT = _ko(45236, 51068, 32, 50724, 51204, 50640, 32, 48337, 50896, 50640, 32, 44032, 32, 48400, 50556, 44192, 45796, 46)      # "I should go to the hospital tomorrow morning."
KO_MSG = "bbbbbbbb-bbbb-4bbb-8bbb-000000000001"
EN_MSG = "bbbbbbbb-bbbb-4bbb-8bbb-000000000002"
_now_z = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z")
KO_THU = _ko(50724, 52992, 51060, 44, 32, 51060, 44148, 32, 51068, 45800, 32, 47785, 50836, 51068, 32, 50724, 54980, 32, 49, 49884, 50640, 32, 45796, 49884, 32, 45436, 51032, 54616, 51088)      # "ok, let us discuss this again Thursday at 1 pm": a weekday and an hour, no other date word
KO_WEEKDAY, KO_HOUR = _ko(50836, 51068), _ko(49884)      # the word ending of a weekday name, and the word after an hour number
KO_MSG2 = "bbbbbbbb-bbbb-4bbb-8bbb-000000000003"
KO_OLD = "bbbbbbbb-bbbb-4bbb-8bbb-000000000004"
_old_z = (datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(days=30)).strftime("%Y-%m-%dT%H:%M:%S.000Z")      # a message older than the cap's days
(T / f"transcripts/-home-x/{U['home-front']}.jsonl").write_text("\n".join(json.dumps({"type": "user", "uuid": u, "timestamp": z, "origin": {"kind": "human"}, "message": {"role": "user", "content": c}})
    for u, c, z in ((KO_MSG, KO_QUOTE, _now_z), (EN_MSG, "park it until tomorrow", _now_z), (KO_MSG2, KO_THU, _now_z), (KO_OLD, "park it until tomorrow", _old_z))) + "\n", encoding="utf-8")
from stackshot.web.tools import update as _wt_update_
def said_park(i, quote, msg):
    item(i, needs=[BACK])
    try:
        _wt_update_.stackshot_update(f"a{i}", sender="home-front", wait_kind="time", until=day(1) + "T09:00", said=[{"tag": "Acked-by", "quote": quote, "msg": msg, "session": U["home-front"]}]); return ""
    except Exception as e_:
        return str(e_)
_was_kw = _cfg.CFG.get("keywords")
try:
    _cfg.CFG["keywords"] = {}
    check("3b snooze: a park by wait_kind=time and until, on his checked English words that park, is accepted and records them (it was refused as having no reason)", said_park(901, "park it until tomorrow", EN_MSG) == ""
          and mt(901)["cap_ok"]["quote"] == "park it until tomorrow" and _WT.words_of(mt(901))["quote"] == "park it until tomorrow", mt(901))
    ko_none = said_park(902, KO_QUOTE, KO_MSG)
    check("3b snooze: …his Korean words read as no date while the instance lists no Korean date word (the keywords add them, as for every other language)", "no reason" in ko_none, ko_none[:200])
    _cfg.CFG["keywords"] = {"dates": {"tomorrow": [_ko(45236, 51068)]}}      # the Korean word for tomorrow
    check("3b snooze: ...with the instance's date words listing the word for tomorrow, his Korean sentence containing it is the park's reason", said_park(903, KO_QUOTE, KO_MSG) == "" and mt(903)["cap_ok"]["quote"] == KO_QUOTE, mt(903))
    check("3b snooze: …and the shorter quote of the same sentence too", said_park(904, KO_SHORT, KO_MSG) == "" and mt(904)["cap_ok"]["quote"] == KO_SHORT, mt(904))
    item(906, needs=[BACK])
    refused_nw("3b snooze: …a park by wait_kind=time and until with no words of his is still refused", 906, lambda: _wt_update_.stackshot_update("a906", sender="home-front", wait_kind="time", until=day(1) + "T09:00"), "no reason")
    # the park of "ok, let us discuss this again Thursday at 1 pm" (a weekday and an hour: no date, no word of tomorrow), until three days out, on his checked words
    def thu_park(i, msg=KO_MSG2, quote=KO_THU, until=3):
        item(i, needs=[BACK])
        try:
            _wt_update_.stackshot_update(f"a{i}", sender="home-front", wait_kind="time", until=day(until) + "T13:00", wait_basis=f"he said so, {day(until)}", said=[{"tag": "Acked-by", "quote": quote, "msg": msg, "session": U["home-front"]}]); return ""
        except Exception as e_:
            return str(e_)
    _cfg.CFG["keywords"] = {}
    thu0 = thu_park(910)
    check("3b snooze: a Korean weekday-and-hour quote with no [keywords.dates] weekday_suffix or hour_suffix is refused, and says his words were recorded but name no wait or date, with an excerpt of them",
          "with no reason" in thu0 and "were found, but they name no wait or date" in thu0 and KO_THU[:20] in thu0 and "weekday" in thu0 and "were not recorded" not in thu0, thu0[:700])
    _cfg.CFG["keywords"] = {"dates": {"weekday_suffix": [KO_WEEKDAY]}}
    check("3b snooze: ...with weekday_suffix set, a word that ends with it is a date word: the park goes through and records the quote", thu_park(911) == "" and mt(911)["cap_ok"]["quote"] == KO_THU, mt(911))
    _cfg.CFG["keywords"] = {"dates": {"hour_suffix": [KO_HOUR]}}
    check("3b snooze: ...and hour_suffix alone does too (a number then the hour word)", thu_park(912) == "" and mt(912)["cap_ok"]["quote"] == KO_THU, mt(912))
    check("3b snooze: ...the hour word with no number before it is no date word, nor a weekday ending with nothing before it",
          not mg.has_wait_words(KO_HOUR + " " + _ko(45796, 49884)) and not mg.has_wait_words(KO_WEEKDAY) and mg.has_wait_words("3 " + KO_HOUR), None)
    _cfg.CFG["keywords"] = {"dates": {"weekday_suffix": [KO_WEEKDAY], "hour_suffix": [KO_HOUR], "week_suffix": ["zzw"], "day_after_tomorrow": ["zzdat"]}}
    check("3b snooze: ...week_suffix after a number and day_after_tomorrow reach the quote check as parse_date reads them", mg.has_wait_words("in 2zzw") and mg.has_wait_words("let us see zzdat") and not mg.has_wait_words("zzw"), None)
    old_msg = thu_park(913, msg=KO_OLD, quote="park it until tomorrow")
    check("3b snooze: a said entry whose message is older than the cap's days is not recorded: the refusal says the entry was not recorded as his words and why, and what to pass",
          "with no reason" in old_msg and "were not recorded as his words" in old_msg and "older than" in old_msg and "msg: the uuid of his typed message" in old_msg and "were found, but" not in old_msg, old_msg[:700])
    check("3b snooze: ...an entry stored unchecked, one with another tag and one of kind acted each get their own reason",
          all(w in mg._no_words_cause("", [e]) for e, w in (({"tag": "Acked-by", "checked": False, "why": "no such box"}, "stored unchecked (no such box)"), ({"tag": "Done-by", "checked": True}, "only Acked-by records"), ({"tag": "Acked-by", "kind": "acted", "checked": True}, "kind acted"))), None)
    item(914, needs=[BACK])
    no_said = ""
    try: _wt_update_.stackshot_update("a914", sender="home-front", wait_kind="time", until=day(3) + "T13:00")
    except Exception as e_: no_said = str(e_)
    check("3b snooze: ...a call with no said at all keeps the refusal as it was, with neither of the two new sentences", "with no reason" in no_said and "were found, but" not in no_said and "were not recorded" not in no_said, no_said[:500])
    _cfg.CFG["keywords"] = {}
    en_ok = ("park it until Thursday at 1 pm", "Thursday at 1 pm", "tomorrow at 3", "next Tuesday", "in two days", "in 2 days", "in a few days", "a week from now", "3 days from now", "the day after tomorrow", "in a week")
    check("3b snooze: the English forms of the same words are date words without any configured key (" + ", ".join(en_ok[1:]) + ")", all(mg.has_wait_words(x) for x in en_ok), [x for x in en_ok if not mg.has_wait_words(x)])
    en_no = ("ok, sounds good", "I looked at 3 of them", "a day like any other", "from now on it works")
    check("3b snooze: ...and a quote with no wait or date in it is still none", not any(mg.has_wait_words(x) for x in en_no), [x for x in en_no if mg.has_wait_words(x)])
finally:
    if _was_kw is None: _cfg.CFG.pop("keywords", None)
    else: _cfg.CFG["keywords"] = _was_kw

# ---- a step that OPENS with a stated time or an outside event, for an item with no wake (reads_as_opening_wait): the opener must be the whole trigger, closed by a comma, a dash or the end
_at9 = datetime.datetime(2026, 11, 5, 9, 0)
rw = lambda t, at=_at9: mg.reads_as_opening_wait(t, at)
K1 = "\uC624\uD6C4 10\uC2DC\uAC00 \uC9C0\uB09C \uB4A4 \uD68C\uC0AC \uD398\uC774\uC9C0\uC5D0\uC11C \uB450 \uAC8C\uC2DC\uBB3C\uC774 \uC62C\uB77C\uAC14\uB294\uC9C0 \uC77D\uC5B4 \uD655\uC778\uD558\uACE0, \uD504\uB85C\uC81D\uD2B8 \uD398\uC774\uC9C0\uC5D0 \uC801\uACE0 \uD56D\uBAA9\uC744 \uB2EB\uB294\uB2E4"
K2 = "\uB450 \uAC8C\uC2DC\uBB3C\uC774 \uC62C\uB77C\uAC14\uC73C\uBA74 #news\uC5D0 \uC9C0\uB09C\uBC88 1·2\uD3B8\uCC98\uB7FC \uACF5\uC9C0\uD558\uACE0 \uC2AC\uB799 \uAE00 \uB9C1\uD06C\uB97C \uB2E4\uB978 \uC138\uC158\uC5D0\uAC8C \uC54C\uB9B0\uB2E4"
for _t in ("after 22:00, check and close", "at 22:00 KST, check and close", "at 22:05, check the report", "after 10pm, close the item", "until 22:00 - then close", "22:05, check and close", "after 22:00",
           "then at 22:00, close it", "until 2026-12-08, then check", "after Nov 9th, close it", "on Mon Nov 9th, check it", "from 22:00, close it", "until 22:00 Seoul, then close it", "until 22:00, then check and close", "until 22:00,", "till 22:00 - close it", "after 22:00, write the report", "at 22:00, fix the cron job", "from 22:00, analyze the logs",
           "when the next release lands, check the fleet reaches it", "once the vendor replies, send the file", K1, K1.replace("\uAC00 \uC9C0\uB09C", " \uC9C0\uB09C"), "\uC624\uD6C4 10\uC2DC \uC774\uD6C4 \uD655\uC778\uD558\uACE0 \uB2EB\uAE30", "22:00 \uB4A4\uC5D0 \uD655\uC778", "22:00 \uC774\uD6C4 \uB2EB\uAE30", "22\uC2DC \uC9C0\uB09C \uB4A4 \uB2EB\uAE30", "22:00\uAE4C\uC9C0 \uB300\uAE30"):
    check(f"reads_as_opening_wait reads {_t[:50]!r}", bool(rw(_t)), rw(_t))
for _t in ("write the report after reviewing the diff", "check the diff at 22:00 sharp", "fix the retry loop and mention 22:00 in the log", "after reviewing the diff, wait", "run the build, then at 22:00 verify",
           "after 10 minutes, check the log", "before 22:00, write the report", "by 22:00, write the report", "after 2026-11-05, close it", "after Nov 4th, close it", "when I finish the draft, send it", "once the tests pass, merge",
           "`after 22:00` is the time the cron runs", "22:00\uAE4C\uC9C0 \uBCF4\uACE0\uC11C \uC791\uC131", "3\uC2DC\uAC04 \uB4A4\uC5D0 \uD655\uC778", "\uC624\uC804 8\uC2DC \uC774\uD6C4 \uD655\uC778", "10\uC2DC \uD68C\uC758 \uC790\uB8CC \uC791\uC131", "after 08:30, check it", "at 08:59, check it",
           "22:00 cron job is failing: fix it", "14:00 standup notes: write them up", "2pm standup notes need a rewrite", "10pm deploy script: fix the rollback", "22:05 check and close",
           "until 22:00, keep polling the queue", "until 22:00, fix the queue", "till 22:00 KST, keep triaging", "until 2026-11-20, keep triaging the bugs",
           "until 22:00 keep polling the queue and fix failures", "until 2026-11-20 keep triaging the bugs", "at 22:00 the cron fires and fails; investigate the log now", "from 22:00 logs, find the error",
           "from 22:00 onward the logs show errors; fix them", "once 22:00 logs are read, fix it", "at 22:00 logs show the crash; diagnose", "after 22:00 incident, write a postmortem", "after 22:00 build fails, bisect it",
           "after 22:00 (UTC), close it", "after 22:00 UTC, close it", "after 22:00 PST, close it", "after 22:00 JST, close it", "after 22:00 +09:00, close it", "at 22:00 Z, close it", "at 22:00 CET, close it",
           "22:00\uAE4C\uC9C0 \uB300\uAE30\uD558\uC9C0 \uB9D0\uACE0 \uBC14\uB85C \uD655\uC778", "\uC624\uD6C4 10\uC2DC \uC774\uD6C4 \uB300\uAE30\uD558\uC9C0 \uB9D0\uACE0 \uD655\uC778", "\uC624\uD6C4 10\uC2DC\uAC00 \uC9C0\uB09C \uB4A4 \uAE30\uB2E4\uB9AC\uC9C0 \uC54A\uACE0 \uD655\uC778", "22:00\uC5D0 cron\uC774 \uC2E4\uD328\uD55C\uB2E4"):
    check(f"reads_as_opening_wait does not read {_t[:50]!r}", not rw(_t), rw(_t))
check("reads_as_opening_wait: the real Korean step (after 10 p.m., read the page and close) reads at 20:00 and not at 23:00, with the subject particle or without", bool(rw(K1, datetime.datetime(2026, 11, 5, 20, 0))) and not rw(K1, datetime.datetime(2026, 11, 5, 23, 0)) and bool(rw(K1.replace("\uAC00 \uC9C0\uB09C", " \uC9C0\uB09C"), datetime.datetime(2026, 11, 5, 20, 0))), None)
check("reads_as_opening_wait: a clock that is still ahead reads, one that passed does not (the same words at 23:00)", bool(rw("after 22:00, close it")) and not rw("after 22:00, close it", datetime.datetime(2026, 11, 5, 23, 0)), None)
check("reads_as_timed_step is unchanged by the split (the event half): the same event opener reads", mg.reads_as_timed_step("once the vendor replies, send it", "2026-11-06T08:00") != "", None)
for _t in ("if both posts are up, announce them in the channel", "if tests pass, merge it", K2, "\uC624\uB958\uAC00 \uC5C6\uC73C\uBA74, \uBC30\uD3EC\uD55C\uB2E4"):
    check(f"reads_as_follow_up reads {_t[:40]!r}", mg.reads_as_follow_up(_t) is True, mg.reads_as_follow_up(_t))
for _t in ("merge the PR if tests pass", "announce the posts", "if tests pass", "fix the retry loop", "\uC624\uB958\uB97C \uACE0\uCE5C\uB2E4", "write the report, if you can"):
    check(f"reads_as_follow_up does not read {_t[:40]!r}", mg.reads_as_follow_up(_t) is False, mg.reads_as_follow_up(_t))

# ---- paste_unboxed: a value he is told to paste, enter or type stands alone in backticks (a copy box); the guard refuses a bare one in the lines this write sets
_OWN = _cfg.owner(); _PU_URL = "https://stackshot.example.org/auth/callback"
def _pu(body, windows=None):
    it_ = {"status": "open", "subject": "[home] x", "metadata": {"project": "projects/alpha", "owner": U["home-front"], "next": body}}
    kw = {} if windows is None else {"windows_text": windows}
    return [p for p in mg.check(it_, mg.Ctx(), touched={"next"}, **kw)[0] if p.key == "paste_unboxed"]
check("14 paste_unboxed: it is a guard key with a label", "paste_unboxed" in mg.GUARDS and mg.LABELS.get("paste_unboxed"), mg.LABELS.get("paste_unboxed"))
_bad = _pu(f"{_OWN}: click Add URI, paste {_PU_URL}, click Save")
check("14 paste_unboxed: a bare URL after paste is refused, the text names the fix", len(_bad) == 1 and "put the value alone in backticks so it shows as a copy box" in _bad[0].text and _PU_URL in _bad[0].text, _bad)
check("14 paste_unboxed: the URL alone in backticks passes", _pu(f"{_OWN}: click Add URI, paste `{_PU_URL}`, click Save") == [], _pu(f"{_OWN}: click Add URI, paste `{_PU_URL}`, click Save"))
check("14 paste_unboxed: no paste cue passes (a link to open, a name to click)", _pu(f"{_OWN}: open {_PU_URL} and say done") == [] and _pu(f"{_OWN}: open the client named `sala gate` in the list") == [], None)
check("14 paste_unboxed: a bare path after enter and a bare id after type are refused; a plain word is not",
      len(_pu(f"{_OWN}: enter ~/.config/tool/key.txt in the field")) == 1 and len(_pu(f"{_OWN}: type 3dqp7x9a2b in the field")) == 1 and _pu(f"{_OWN}: paste the key into the field") == [] and _pu(f"{_OWN}: press Enter to save {_PU_URL}") == [], None)
check("14 paste_unboxed: another session's line is not judged", _pu(f"team-back: paste {_PU_URL}") == [], None)
check("14 paste_unboxed: only the lines this write sets: windows_text '' (a write that leaves next alone) judges none, the lines it sets are judged",
      _pu(f"{_OWN}: paste {_PU_URL}", windows="") == [] and len(_pu("team-back: x", windows=f"{_OWN}: paste {_PU_URL}")) == 1, None)

# ---- the order of the text rules: one write that breaks every one of them gets them in this order, ahead of the state rules, and a line next_defers refused is not the line next_wait names
def _all(next_, **extra):
    it_ = {"status": "open", "subject": "[home] the leak", "description": "word " * 70,
           "metadata": {"project": "projects/alpha", "owner": U["home-front"], "goal": "TBD", "ask": "Decide: TBD · Recommend: stop the leak · Stakes: low · By: no date", "next": next_, **extra}}
    return mg.check(it_, mg.Ctx(), gid="a1", named_open=lambda r: "a5" if r.endswith("#5") else "", work_text="waiting on Robin")
_probs, _flags = _all(f"home-front: ship it once board#5 lands\nhome-front: waiting on Robin about the leak\nhome-front: TBD\n{_OWN}: ! gh pr merge 1\n{_OWN}: paste {_PU_URL}\ndo the thing", wait_event="?")
_got = [(p.key, p.field) for p in _probs]
_WANT = [("alarm", ""), ("alarm", ""), ("alarm", ""), ("description", ""), ("filler", "goal"), ("filler", "next"), ("filler", "ask"), ("filler", "wait_event"), ("next_windows", ""), ("paste_unboxed", ""),
         ("next_unnamed", ""), ("next_defers", ""), ("next_wait", ""), ("work_wait", "")]
check("15 text rules: every one of them, in this order, before any state rule", _got[:len(_WANT)] == _WANT, _got)
check("15 text rules: alarm reads subject, then ask, then next", [p.text.split()[0] for p in _probs if p.key == "alarm"] == ["subject", "ask", "next"], [p.text[:40] for p in _probs if p.key == "alarm"])
check("15 text rules: next_wait names the line next_defers did not take", any(p.key == "next_wait" and "waiting on Robin about" in p.text and "board#5" not in p.text for p in _probs), [p.text for p in _probs if p.key == "next_wait"])
check("15 text rules: the broad words are flagged only where no line is refused as a wait", _flags == [] and _all("home-front: run it when ready")[1] == ["when"], (_flags, _all("home-front: run it when ready")[1]))

import shutil; shutil.rmtree(tmp, ignore_errors=True)
print(("ok" if not fails else "FAILED") + f": model guards scenario, {len(ran)} checks" + (f", {len(fails)} failed" if fails else "")); sys.stdout.flush(); os._exit(1 if fails else 0)
