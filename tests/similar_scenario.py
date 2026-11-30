"""Scenario test for the create reply's similar-items note (the board item duplicated an open item) — fixture data, no live store, no network.

Covers: a near-duplicate subject in the same project is listed, with its link form and its state; an unrelated subject lists
nothing; a completed item older than 14 days is not listed, one completed lately is, marked completed; the same hub page
(a sub-page) adds a smaller bonus than the same page, and a borderline subject in another hub is not listed; at most 3 are
listed, the closest first; the new item is never listed against itself; the line's form; and in every case the item is
still created (a note, never a block).

Goal words (a reworded twin of a parked item, on another project, was filed with nothing flagged): a new item whose Goal sentence shares most of its words with a parked item's goal on another
project is flagged although the titles share one word, and still created; a lone shared word, or three shared words in long unrelated goals, flags nothing; the daily pass (service/twin_pass.py, run by the
audit tick) tells each such pair once, to `[audit] summary_to`, names the newer item, changes nothing on the board, keeps a record so the pair is not told again, retries after a failed delivery, and the
audit tick runs it only with the audit on.

    tests/run-suite similar        → exit 0 / 1"""
import json, os, re, sys, pathlib, tempfile, logging, time
SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _scratch, _instance
tmp = _scratch.mkdtemp(prefix="similartest-"); T = pathlib.Path(tmp)
toml = _instance.apply(_instance.base_toml())
toml = toml.replace('session_links = "~/.local/state/salamander/fleet"', 'session_links = ""', 1); assert 'session_links = ""' in toml   # never the host's sala store (session links off)
for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"),
                 ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"), ("project_touch", f"{tmp}/touch"), ("rules", f"{tmp}/RULES.md"), ("timezone", "Asia/Dubai")):
    toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
toml, n = re.subn(r'(?m)^prefixes = .*$', 'prefixes = ["[work] ", "[home] "]', toml); assert n == 1
(T / "stackshot.toml").write_text(toml, encoding="utf-8")
(T / "RULES.md").write_text("# rules\n\n" + "- a rule the connector serves, long enough to count as a rulebook.\n" * 20, encoding="utf-8")
os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off", STACKSHOT_FLEET_DIR=f"{tmp}/fleet"); os.environ.pop("STACKSHOT_URL", None)
for d in ("store/a", "fleet/a", "state/anchor-hub", "brain/projects", "brain/infra"): (T / d).mkdir(parents=True)
NAMES = ("falcon-main", "home-other")
U = {n: f"00000000-0000-4000-8000-00000000000{i}" for i, n in enumerate(NAMES, 1)}
(T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "testbox", "claude": "1.0.0"}))
(T / "fleet/a/sessions.json").write_text(json.dumps({u: {"name": n, "machine": "a"} for n, u in U.items()}))
(T / "store/next-id").write_text("10"); (T / "store/anchors.json").write_text("{}")
def page(rel, front):
    q = T / "brain" / rel; q.parent.mkdir(parents=True, exist_ok=True); q.write_text("---\n" + front + "\n---\n\n# x\n", encoding="utf-8")
page("projects/example.md", "type: project\ntitle: Example\ndisplay-name: falcon\nagents:\n  falcon-main: builds it\nstatus: active")
page("projects/example/queue-notes.md", "type: project\ntitle: Queue notes")
page("projects/other.md", "type: project\ntitle: Other\ndisplay-name: home-other\nstatus: active")
sys.path.insert(0, STACK); logging.disable(logging.INFO)
fails = []; ran = []
def check(name, cond, got=None):
    ran.append(name)
    if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:700]}" if got is not None else ""))

from stackshot.projects import pages as p
p.cmd_registry(quiet=True)
from stackshot.web import server; from stackshot.web.tools import anchors as _wt_anchors; from stackshot.web.tools import route as _wt_route; from stackshot.service import writes; from stackshot.model import ids as _model_ids
from stackshot.service import store as _service_store
from stackshot.core import config as _cfg
from stackshot.github import ghsync as _gh
from stackshot.web import publish as _web_publish
from stackshot.model import similar as _sim
from stackshot.web.tools import create as _wt_create
_cfg.CFG.setdefault("model", {})["guards"] = False      # fixture owners the fleet does not know; the write guards have their own suite
_web_publish._publish = _wt_anchors._publish = _wt_route._publish = lambda: None
MAIN, OTHER = "falcon-main", "home-other"
STK, ATT, OTH = "projects/example", "projects/example/queue-notes", "projects/other"
def create(subject, project=STK, owner=MAIN, goal="A thing"):
    r = _wt_create.stackshot_create(subject=subject, description=f"- Goal: {goal}\n- It lives here\n- Done when done", project=project, owner=owner, next=f"{owner}: carry on")
    gid = r.split()[1]
    return r, _model_ids._norm_id(gid)
def note(r):
    m = re.search(r"\n\(similar items, [^\n]*\)", r)
    return m.group(0) if m else ""
def age(gid, days, status="completed"):
    it = _service_store._load(gid); it["status"] = status
    it["state_updated"] = it["updated"] = time.time() - days * 86400
    writes.save(gid, it)
def created(r, gid):
    return r.startswith("created ") and _service_store._load(gid)["status"] == "open"

# ---- the words and the score
W = getattr(_sim, "_subject_words", lambda s: None)   # absent before the feature: the checks below then fail, they do not crash
check("words: the prefix, case, short and filler words dropped, a plural folded",
      W("[home] Add the Similar items to a Create reply") == frozenset({"similar", "create", "reply"}) and W("[work] Fix it") == frozenset(), W("[home] Add the Similar items to a Create reply"))
S = getattr(_sim, "_similar_score", lambda *a: None)
check("score: one shared word never matches, the same single word does, no overlap is 0",
      S(W("[home] backup"), W("[home] backup"), False, False) == 1.0 and S(W("[home] backup nightly"), W("[home] backup weekly"), True, True) == 0.0
      and S(W("[home] alpha beta"), W("[home] gamma delta"), True, True) == 0.0)

# ---- (a) a near-duplicate in the same project is listed; (d) the item is created
r, seed = create("[home] Add similar-items note to the create reply")
check("first create: nothing similar yet, a plain create", created(r, seed) and not note(r), r)
r, dup = create("[home] List similar items as a note in the create reply")
n = note(r)
check("(a) a near-duplicate subject in the same project is listed, open, in the reply's link form, its tag hidden",
      f'{_gh.shown(seed)} "home · Add similar-items note to the create reply" [open]' in n, r)
check("(a) the line has the asked form: the lead, the list, the supersede advice, one line",
      n.startswith("\n(similar items, check before working this one: ") and n.endswith("; if one already carries this, update it and close the new one as superseded)") and n.count("\n") == 1, n)
check("(d) the near-duplicate is still created, open", created(r, dup), r)
check("the new item is never listed against itself", _gh.shown(dup) not in n, n)

# ---- (b) an unrelated subject lists nothing
r, unrel = create("[home] Renew the TLS certificate for the mail relay")
check("(b) an unrelated subject in the same project lists nothing", not note(r), r)
check("(d) the unrelated item is created", created(r, unrel), r)
r, unrel2 = create("[home] Reply to the vendor invoice question")
check("(b) a lone shared common word lists nothing", not note(r) and created(r, unrel2), r)

# ---- (c) a completed item: older than 14 days is not listed, a recent one is
r, old = create("[home] Migrate nightly backup rotation schedule", project=OTH, owner=OTHER)
age(old, 20)
r, new = create("[home] Migrate nightly backup rotation schedule again", project=OTH, owner=OTHER)
check("(c) an item completed 20 days ago is not listed", not note(r), r)
check("(d) the item is created", created(r, new), r)
r, fresh = create("[home] Rotate signing keys every quarter", project=OTH, owner=OTHER)
age(fresh, 2)
r, new = create("[home] Rotate the signing keys quarterly", project=OTH, owner=OTHER)
check("(c) an item completed 2 days ago is listed, marked completed, its tag hidden", f'{_gh.shown(fresh)} "home · Rotate signing keys every quarter" [completed]' in note(r), r)
check("(d) the item is created", created(r, new), r)
r, dropped = create("[home] Archive stale vendor contracts folder", project=OTH, owner=OTHER)
age(dropped, 13.9)
r, new = create("[home] Archive stale vendor contracts folder again", project=OTH, owner=OTHER)
check("(c) 13.9 days ago is still inside the window", _gh.shown(dropped) in note(r), r)

# ---- the hub bonus: same page 0.10, same hub 0.05, another hub none
r, base = create("[home] Rebuild search index nightly", project=STK)
r, same_page = create("[home] Rebuild search cache weekly", project=STK)
check("bonus: two shared words of four, the same project page: listed", _gh.shown(base) in note(r), r)
r, same_hub = create("[home] Rebuild search cache weekly", project=ATT)
check("bonus: the same hub page (a sub-page of the project): listed", _gh.shown(base) in note(r) and created(r, same_hub), r)
r, other_hub = create("[home] Rebuild search cache weekly", project=OTH, owner=OTHER)
check("bonus: the same borderline subject in another hub: nothing, the item still created", _gh.shown(base) not in note(r) and created(r, other_hub), r)

# ---- at most 3, the closest first
for i in range(4):
    create(f"[home] Publish quarterly newsletter archive batch{i}")
r, last = create("[home] Publish quarterly newsletter archive batch9")
check("at most 3 items are listed", len(re.findall(r'\[open\]', note(r))) == 3, note(r))
listed = re.findall(r'(?:: |, )(\S+) "', note(r))
check("the closest first: equal scores go to the newer item", len(listed) == 3 and [int(_model_ids._norm_id(g)[1:]) for g in listed] == sorted((int(_model_ids._norm_id(g)[1:]) for g in listed), reverse=True), note(r))
check("(d) created", created(r, last), r)

# ---- Goal words: a reworded twin of a parked item on another project
HELD = "Hands-free talk with the assistant while driving, hearing a short listening brief"      # the older, parked item's goal (the 156-like one)
NEWER = "Talk hands-free with the assistant while driving, in Korean and English, at no cost"   # the newer item's goal (the 1646-like one): other words, six of its nine shared
GW = getattr(_sim, "_goal_words", lambda s: frozenset())
GS = getattr(_sim, "_goal_score", lambda *a: 0.0)
GMIN = getattr(_sim, "_GOAL_MIN", 9)
def desc(g): return f"- Goal: {g}\n- Done when done"
check("goal: the words of the Goal sentence, the label off, the same folding as a title's",
      GW(desc(HELD)) == frozenset({"hand", "free", "talk", "assistant", "while", "driving", "hearing", "short", "listening", "brief"}), GW(desc(HELD)))
check("goal: the staged pair scores at or above the bar; a lone shared word scores 0; three shared words in two long goals score under the bar",
      GS(GW(desc(HELD)), GW(desc(NEWER))) >= GMIN
      and GS(GW(desc(HELD)), GW(desc("Renew the driving licence insurance paperwork before March"))) == 0.0
      and 0 < GS(GW(desc(HELD)), GW(desc("Rebuild the hands page: a free layout, a talk schedule, a longer footer, the contact row, an archive and a search box"))) < GMIN, "")
r, held = create("[home] Build the driving conductor: listening brief and since-last-time read", project=OTH, owner=OTHER, goal=HELD)
check("goal: the first of the pair is a plain create", created(r, held) and not note(r), r)
it = _service_store._load(held); it["metadata"]["hold"] = True; writes.save(held, it)
r, lic = create("[home] Renew driving licence paperwork", project=STK, goal="Renew the driving licence insurance paperwork before March")
check("goal: a lone shared word flags nothing, the item is created", not note(r) and created(r, lic), r)
r, newer = create("[home] Talk with the assistant hands-free while driving", project=STK, goal=NEWER)
check("goal: the staged pair: the titles share one word, the goals most of theirs, and the parked item of another project is named", f'{_gh.shown(held)} "' in note(r), r)
check("goal: …the line is the one a subject match gives, one line, and the item is still created", note(r).startswith("\n(similar items, check before working this one: ") and note(r).count("\n") == 1 and created(r, newer), note(r))
r, far = create("[home] Plan the team offsite agenda", project=STK, goal="Agree the offsite agenda, venue and travel with the team")
check("goal: an unrelated goal on another subject flags nothing", not note(r) and created(r, far), r)
r, noted = create("[home] Quarterly tax filing review", project=STK, goal="A thing")
check("goal: the one-word goal of the older cases never matches (the same single word is no twin)", not note(r), r)
# a goal match passes at the goal bar (0.40), not the title bar (0.55): the pairs below score between the two, or just under 0.40
def ko(*n): return " ".join("".join(chr(0xAC00 + 97 * i + 13 * j) for j in range(2)) for i in n)
W = "river maple cedar lantern quartz willow pebble harbor meadow falcon".split()
G_A = " ".join(W[:4] + "ember frost glade hollow thistle orchid".split())      # 10 words
G_B = " ".join(W[:4] + "tundra prairie canyon bayou summit fjord".split())    # 10 words, 4 shared: 0.40
check("goal bar: the 0.40 pair scores 0.40, a pair of 4 shared in 10 and 11 words just under it",
      abs(GS(GW(desc(G_A)), GW(desc(G_B))) - 0.40) < 1e-9 and GS(GW(desc(G_A)), GW(desc(G_B + " delta"))) < GMIN, "")
r, ga = create("[home] Oak kiln inventory", project=OTH, owner=OTHER, goal=G_A)
r, gb = create("[home] Basalt ferry timetable", project=STK, goal=G_B)
check("goal bar: two goals sharing 4 of 10 words (Dice 0.40) name the older item at create", f'{_gh.shown(ga)} "' in note(r) and created(r, gb), r)
r, gc = create("[home] Zinc stable roster", project=STK, goal=G_B + " delta")
check("goal bar: a pair just under 0.40 (4 shared, 10 and 11 words) names nothing", f'{_gh.shown(ga)} "' not in note(r) and created(r, gc), r)
K_A = ko(*range(0, 7))        # 7 words
K_B = ko(0, 1, 2, 3, 20, 21, 22, 23)      # 8 words, 4 shared: 8/15 = 0.53
check("goal bar: the Korean pair scores between 0.40 and 0.55", 0.40 <= GS(GW(desc(K_A)), GW(desc(K_B))) < 0.55, GS(GW(desc(K_A)), GW(desc(K_B))))
r, ka = create("[home] Quay depot ledger", project=OTH, owner=OTHER, goal=K_A)
r, kb = create("[home] Mica relay schedule", project=STK, goal=K_B)
check("goal bar: a Korean-token pair at about 0.53 names the older item at create", f'{_gh.shown(ka)} "' in note(r) and created(r, kb), r)

# ---- the daily pass over parked items
from stackshot.service import twin_pass as _tp
from stackshot.service import audit_ticks as _at
T0 = 1_800_000_000.0; DAY = 86400.0
told_msgs = []
def deliver_ok(to, text): told_msgs.append((to, text)); return True, "ok"
def before(*gids): return {g: json.dumps(_service_store._load(g), sort_keys=True) for g in gids}
pairs_of = lambda o: [(a, b) for a, b, _s in o["told"]]
snap = before(held, newer, lic, far)
out = _tp.run(deliver_ok, T0)
check("daily: the pass finds the pair and tells it once, to the audit's summary page, as one message",
      out is not None and pairs_of(out) == [(held, newer)] and len(told_msgs) == 1 and told_msgs[0][0] == _cfg.audit_summary_to(), (out, told_msgs))
m = told_msgs[0][1] if told_msgs else ""
check("daily: …it names both items and says which is the newer, and no other item", _gh.shown(held) in m and _gh.shown(newer) in m and f"{_gh.shown(newer)} is the newer" in m
      and _gh.shown(lic) not in m and _gh.shown(far) not in m and "reworded twin" in m and "No reply is owed" in m and m.startswith("[stackshot] "), m)
check("daily: …nothing is closed, moved or changed on the board", before(held, newer, lic, far) == snap, "")
check("daily: a second tick the same day does nothing", _tp.run(deliver_ok, T0 + 3600) is None and len(told_msgs) == 1, told_msgs)
o = _tp.run(deliver_ok, T0 + DAY)
check("daily: the next day finds the pair in the record and tells nobody", o is not None and o["found"] == [] and len(told_msgs) == 1, (o, told_msgs))
r, third = create("[home] Hands-free voice chat while driving", project=OTH, owner=OTHER, goal="Hands-free talk with the assistant while driving, hearing a short brief of what moved")
out = _tp.run(deliver_ok, T0 + 2 * DAY)
check("daily: a later twin is told on its own, with its pair only (two unparked items are no pair)", out is not None and pairs_of(out) == [(held, third)]
      and len(told_msgs) == 2 and f"{_gh.shown(third)} is the newer" in told_msgs[1][1] and _gh.shown(newer) not in told_msgs[1][1], (out, told_msgs[-1:]))
r, fourth = create("[home] Driving voice talk for the car", project=OTH, owner=OTHER, goal="Hands-free talk with the assistant while driving, hearing a short listening brief of news")
told_msgs.clear()
out = _tp.run(lambda to, text: (False, "relay down"), T0 + 3 * DAY)
check("daily: a delivery that fails records nothing and marks no day", out is not None and out["delivered"] is False and out["told"] == [] and _tp.marker() != _tp._day(T0 + 3 * DAY), out)
out = _tp.run(deliver_ok, T0 + 3 * DAY + 600)
check("daily: …so the next tick the same day tells it", out is not None and out["delivered"] and (held, fourth) in pairs_of(out) and len(told_msgs) == 1, (out, told_msgs))
def synth(desc_, status="open", hold=False, test=False): return {"status": status, "description": desc_, "metadata": {"hold": hold, **({"test": True} if test else {})}}
park = lambda it_: bool((it_.get("metadata") or {}).get("hold"))
G1, G2 = desc(HELD), desc(NEWER)
tp = lambda *rows: _sim.twin_pairs(list(rows), park)
check("rule: two items neither parked make no pair", tp(("g1", synth(G1)), ("g2", synth(G2))) == [], "")
check("rule: one parked makes the pair once, the lower number first, whichever is parked", [(a, b) for a, b, _s in tp(("g9", synth(G1, hold=True)), ("g3", synth(G2)))] == [("g3", "g9")]
      and [(a, b) for a, b, _s in tp(("g3", synth(G1)), ("g9", synth(G2, hold=True)))] == [("g3", "g9")], "")
check("rule: both parked is still one pair", len(tp(("g1", synth(G1, hold=True)), ("g2", synth(G2, hold=True)))) == 1, "")
check("rule: a closed item and a test item are no part of a pair", tp(("g1", synth(G1, hold=True)), ("g2", synth(G2, status="completed"))) == [] and tp(("g1", synth(G1, hold=True)), ("g2", synth(G2, test=True))) == [], "")
check("rule: a goal of fewer than three words and a lone shared word make no pair", tp(("g1", synth(desc("Talk driving"), hold=True)), ("g2", synth(desc("Talk driving")))) == []
      and tp(("g1", synth(G1, hold=True)), ("g2", synth(desc("Renew the driving licence insurance paperwork before March")))) == [], "")

# ---- the audit tick runs the pass only with the audit on, and a failure in it stops nothing
import io, contextlib
ticks = ("_hourly_tick", "_hand_idle_tick", "_mover_tell_tick", "_front_handon_tick", "_front_pickup_tick", "_busy_tell_tick", "_anchor_daily_tick")
real_t = {n: getattr(_at, n) for n in ticks}; real_run = _tp.run; real_cfg = dict(_cfg.CFG.get("audit") or {}); calls = []
for n in ticks: setattr(_at, n, lambda *a, **k: None)
try:
    _tp.run = lambda deliver, now=None: calls.append(deliver) or {"day": "x"}
    _cfg.CFG.setdefault("audit", {}).update(enabled=False, mode="script"); _at._silence_tick()
    check("tick: with the audit off the twin check stands still", calls == [], calls)
    _cfg.CFG["audit"].update(enabled=True, mode="agent"); _at._silence_tick()
    check("tick: …and in agent mode (the rollback)", calls == [], calls)
    _cfg.CFG["audit"].update(enabled=True, mode="script"); _at._silence_tick()
    check("tick: with the audit on in script mode the audit tick runs it, once", len(calls) == 1, calls)
    _tp.run = lambda deliver, now=None: (_ for _ in ()).throw(RuntimeError("twin bug"))
    err = io.StringIO()
    with contextlib.redirect_stderr(err): res = _at._silence_tick()
    check("tick: a failure in it is one stderr line and never escapes the tick", res is None and "the daily twin check not run: RuntimeError: twin bug" in err.getvalue(), err.getvalue())
    _tp.run = real_run
    sent_to = []; real_fd = _at._wait_gates._filing_deliver
    _at._wait_gates._filing_deliver = lambda to, text, fyi=False: sent_to.append((to, fyi)) or (True, "ok")
    r, fifth = create("[home] Car voice talk for driving", project=OTH, owner=OTHER, goal="Hands-free talk with the assistant while driving, hearing a short listening brief of roads")
    try: out = _at._twin_daily_tick(T0 + 4 * DAY)
    finally: _at._wait_gates._filing_deliver = real_fd
    check("tick: the pass sends through the audit's own delivery, to the summary page, as a message that asks nothing", out is not None and sent_to == [(_cfg.audit_summary_to(), True)], (out, sent_to))
finally:
    for n, f in real_t.items(): setattr(_at, n, f)
    _tp.run = real_run; _cfg.CFG["audit"].clear(); _cfg.CFG["audit"].update(real_cfg)

print(("ok" if not fails else "FAILED") + f": similar scenario, {len(ran)} checks" + (f", {len(fails)} failed" if fails else "")); sys.stdout.flush(); os._exit(1 if fails else 0)
