"""Scenario test for the item's brief (model/brief_text.py): the optional text a decision's mover writes so the owner can decide from the item's panel. Not the `brief` tool.
Fixture data, no live store, no network, no server socket.

  1  the field: create and update take `brief`, kept as written (many lines); get prints a `brief:` block; a later write that does not pass it keeps it; brief="none" and clear_brief=true
     remove it, an empty value does not; a clear does not go with a new text; over the cap is refused with the cap, nothing written
  2  the hint: a write of an open decision with no brief returns one hint line; with a brief, on an item that is no decision, and on a closed item it returns none; nothing is refused for lacking one
  3  the parts: the seven labeled lines are cut apart, other text is kept as one unlabeled piece
  4  the tool text: create and update name brief (and update clear_brief) in their parameters
  5  the refusal: a session's write that puts a decision to the owner with no brief is refused
  6  the same refusal for a step of his (your-step, he is the mover); an old step, a cleared one and other fields are not judged

    tests/run-suite item_brief   -> exit 0 / 1"""
import json, os, re, sys, pathlib, time, logging
SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _scratch, _instance
tmp = _scratch.mkdtemp(prefix="itembrief-"); T = pathlib.Path(tmp)
toml = _instance.apply(_instance.base_toml(), keywords=True)
toml = toml.replace('session_links = "~/.local/state/salamander/fleet"', 'session_links = ""', 1); assert 'session_links = ""' in toml
for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"),
                 ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"), ("project_touch", f"{tmp}/touch"), ("rules", f"{tmp}/RULES.md"), ("timezone", "Asia/Dubai")):
    toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
toml, n = re.subn(r'(?m)^prefixes = .*$', 'prefixes = ["[work] ", "[home] "]', toml); assert n == 1
toml = _instance.set_person(toml)
toml, n = re.subn(r'(?m)^transcripts = .*$', f'transcripts = ["{tmp}/no-such-root", "{tmp}/transcripts"]', toml); assert n == 1
toml, n = re.subn(r"(?m)^require_marks = true", "require_marks = false", toml); assert n == 1
(T / "stackshot.toml").write_text(toml, encoding="utf-8")
(T / "RULES.md").write_text("# rules\n\n" + "- a rule the connector serves, long enough to count as a rulebook.\n" * 20, encoding="utf-8")
os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off", STACKSHOT_FLEET_DIR=f"{tmp}/fleet"); os.environ.pop("STACKSHOT_URL", None)
for d in ("store/a", "store/s", "fleet/a", "state/anchor-hub", "brain/projects", "transcripts/-home-x"): (T / d).mkdir(parents=True)
NAMES = ("home-front", "team-back", "home-stew")
U = {n: f"00000000-0000-4000-8000-00000000000{i}" for i, n in enumerate(NAMES, 1)}
now0 = time.time()
(T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "testbox", "claude": "1.0.0"}))
(T / "fleet/a/sessions.json").write_text(json.dumps({u: {"name": n, "machine": "a", "seen": now0} for n, u in U.items()}))
(T / "store/projects.json").write_text(json.dumps({"pages": {"projects/alpha": {"title": "Alpha", "name": "Alpha", "org": "home", "tags": [], "type": "project", "session": "home-stew", "status": "active",
                                                                                "board": [], "board_open": 0, "agents": {"home-front": "the front", "team-back": "the back"}, "back_agents": {"team-back": "the back"}}}}))
(T / "brain/projects/alpha.md").write_text("---\ntitle: Alpha\ndisplay-name: home-stew\nagents:\n  home-front: the front\n  background:\n    team-back: the back\n---\n\n# Alpha\n")
(T / "store/next-id").write_text("900"); (T / "store/anchors.json").write_text("{}")
DESC = "- A thing\n- It lives here\n- Done when done"
def rd(i): return json.loads((T / f"store/{i[0]}/{i[1:]}.json").read_text())
raw = lambda i: (T / f"store/{i[0]}/{i[1:]}.json").read_text()
fails = []; ran = []
def check(name, cond, got=None):
    ran.append(name)
    if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:900]}" if got is not None else ""))
def refused(name, f, *want):
    try:
        out = f(); check(name, False, out)
    except Exception as e:
        check(name, all(w in str(e) for w in want), str(e))
def refused_nw(name, i, f, *want):
    was = raw(i); refused(name, f, *want); check(name + " (nothing written)", raw(i) == was, None)
sys.path.insert(0, STACK); logging.disable(logging.INFO)
from stackshot.web import server; from stackshot.web.tools import anchors as _wt_anchors, route as _wt_route
from stackshot.model import brief_text as BT
from stackshot.service import update as _update_svc, telling
from stackshot.web import publish as _web_publish, page_debts as _web_page_debts
from stackshot.web.tools import create as _wt_create, get as _wt_get, update as _wt_update
_web_publish._publish = _wt_anchors._publish = _wt_route._publish = lambda: None
_web_page_debts._owing_note = lambda debtor: ""
telling.tell_woken = lambda *a, **k: None
upd = lambda i, sender="team-back", **kw: _update_svc._update(i, sender=sender, **kw)
ASK = "Decide: whether to ship it · Recommend: yes · Stakes: none · By: no date"
BRIEF = ("Question: whether to ship the export change\nRecommendation: yes, it is small\nNow: today the nightly run takes 9 minutes;\nAfter: it ends in 40 seconds.\n"
         "Risk: a slow first night\nHow to check: open the run page\nFirst said: in his message of Monday")
HINT = "this decision has no brief"
def made(out): return (re.match(r"created (\S+)", out) or [0, ""])[1]
def key(g): return g.rsplit("#", 1)[-1] if "#" in g else g
def create(**kw):
    return _wt_create._create(description=DESC, project="projects/alpha", owner="home-front", **kw)

# ================================================================ 1. the field
out = create(subject="[home] decide with a brief", needs=["decision"], ask=ASK, brief=BRIEF)
gid = made(out)
check("1 create: a decision with a brief is created and the reply carries no hint", out.startswith("created") and HINT not in out, out[:300])
check("1 create: the brief is stored as written in metadata.brief", bool(gid) and rd(key(gid))["metadata"].get("brief") == BRIEF, rd(key(gid))["metadata"] if gid else out)
g = _wt_get.stackshot_get(gid)
check("1 get: prints a `brief:` block, every line as written", "\nbrief:\n" + BRIEF + "\n" in "\n" + g + "\n", g[:600])
r = upd(gid, next="team-back: do the next thing")
check("1 update: a write that does not pass brief keeps it", rd(key(gid))["metadata"].get("brief") == BRIEF and HINT not in r, (rd(key(gid))["metadata"].get("brief"), r[-200:]))
NEW = "Question: another\nRisk: small"
upd(gid, brief=NEW + "\r\n\r\n")
check("1 update: brief= replaces it, line breaks made \\n and the blank lines at the end dropped", rd(key(gid))["metadata"].get("brief") == NEW, rd(key(gid))["metadata"].get("brief"))
upd(gid, brief="")
check("1 update: an empty brief is not passed, it does not clear", rd(key(gid))["metadata"].get("brief") == NEW, rd(key(gid))["metadata"].get("brief"))
upd(gid, brief="none")
check("1 update: brief=\"none\" clears it", "brief" not in rd(key(gid))["metadata"], rd(key(gid))["metadata"])
upd(gid, brief=BRIEF); upd(gid, clear_brief=True)
check("1 update: clear_brief=true clears it", "brief" not in rd(key(gid))["metadata"], rd(key(gid))["metadata"])
upd(gid, brief=BRIEF)
refused_nw("1 update: a clear beside a new text is refused", key(gid), lambda: upd(gid, brief="text", clear_brief=True), "clear_brief")
refused_nw("1 update: over the cap is refused with the cap, nothing written", key(gid), lambda: upd(gid, brief="x" * (BT.MAX + 1)), "at most 2000 characters", f"got {BT.MAX + 1}")
upd(gid, brief="y" * BT.MAX)
check("1 update: a brief of exactly the cap is kept", len(rd(key(gid))["metadata"].get("brief", "")) == BT.MAX)
refused("1 create: over the cap is refused", lambda: create(subject="[home] too long a brief", needs=["decision"], ask=ASK, brief="x" * (BT.MAX + 1)), "at most 2000 characters")
refused("1 create: not a string is refused", lambda: _wt_create._create(subject="[home] odd brief", description=DESC, project="projects/alpha", owner="home-front", needs=["decision"], ask=ASK, brief=5), "brief is a string")

# ================================================================ 2. the hint
out = create(subject="[home] decide without a brief", needs=["decision"], ask=ASK)
g2 = made(out)
check("2 create: a decision with no brief is created, and the reply carries the hint once", out.startswith("created") and out.count(HINT) == 1 and "not the `brief` tool" in out, out[-500:])
r = upd(g2, next="team-back: look again")
check("2 update: a decision with no brief carries the hint once on a later write too, and nothing is refused", r.startswith("updated") and r.count(HINT) == 1, r[-400:])
r = upd(g2, brief=BRIEF)
check("2 update: the write that gives the brief carries no hint", r.startswith("updated") and HINT not in r, r[-300:])
out = create(subject="[home] plain work item", mover="team-back", next="team-back: do it")
check("2 create: an item that is no decision has no hint", out.startswith("created") and HINT not in out, out[-300:])
out = create(subject="[home] plain work item with a brief", mover="team-back", next="team-back: do it", brief=BRIEF)
g3 = made(out)
check("2 create: an item that is no decision may carry a brief all the same, and get prints it", out.startswith("created") and HINT not in out and "\nbrief:\n" in "\n" + _wt_get.stackshot_get(g3), out[-300:])
upd(g2, brief="none")
r = upd(g2, status="completed", outcome="done", reason="finished the check by hand", outcome_text="- it shipped")
check("2 update: a closed decision has no hint", HINT not in r and rd(key(g2))["status"] == "completed", r[-300:])
check("2 hint(): only an open decision with no brief", BT.hint({"status": "open", "metadata": {"needs": ["decision"]}}) == BT.HINT and not BT.hint({"status": "open", "metadata": {"needs": ["decision"], "brief": "x"}})
      and not BT.hint({"status": "open", "metadata": {"needs": ["external"]}}) and not BT.hint({"status": "completed", "metadata": {"needs": ["decision"]}}) and not BT.hint({"status": "open", "metadata": {}}))

# ================================================================ 3. the parts
P = BT.parts(BRIEF)
check("3 parts: seven labeled parts in order, each with its own lines", [k for k, _ in P] == ["question", "recommendation", "now", "after", "risk", "check", "said"] and P[2][1] == "today the nightly run takes 9 minutes;" and P[3][1] == "it ends in 40 seconds.", P)
check("3 parts: text before the first label, and a brief with no label, is one piece with no key", BT.parts("some words\nmore words") == [("", "some words\nmore words")] and BT.parts("intro\nRisk: r")[0][0] == "" and BT.parts("intro\nRisk: r")[1] == ("risk", "r"))
check("3 parts: another word for a part is read as the part, and a colon in a sentence is no label", BT.parts("Recommend: yes\nNote that: x")[0] == ("recommendation", "yes\nNote that: x"), BT.parts("Recommend: yes\nNote that: x"))
check("3 parts: the old combined label is read as the Now part, and its text is kept", BT.parts("Now and after: a\nb") == [("now", "a\nb")] and BT.parts("Before and after: a") == [("now", "a")] and BT.parts("Now / after: a") == [("now", "a")])
check("3 parts: an empty brief has no parts", BT.parts("") == [] and BT.kept({"metadata": {"brief": "  "}}) == "" and BT.kept({}) == "")

# ================================================================ 4. the tool text
import inspect
check("4 text: the create tool takes brief and the update tool takes brief and clear_brief", "brief: Annotated" in inspect.getsource(_wt_create) and "brief: Annotated" in inspect.getsource(_wt_update) and "clear_brief" in inspect.getsource(_wt_update))

# ================================================================ 5. the refusal: a session's write that puts a decision carries its brief
from stackshot.service import writes as _writes
from stackshot.core import config as _cfg
_cfg.CFG.setdefault("model", {})["brief_required"] = True      # the suites' base config switches the rule off; this one is about it
SDESC = "- Goal: the export change ships\n- It lives here\n- Done when done"
def screate(**kw): return _wt_create._create(description=SDESC, project="projects/alpha", owner="home-front", **kw)
def sess(f):
    with _writes.session_write():
        return f()
WANT = ("needs a brief", "brief=<text>", "Question", "How to check", "2000 characters", "Nothing was written")
refused("5 create: a decision with no brief is refused, naming what to add and how", lambda: sess(lambda: screate(subject="[home] refused with no brief", needs=["decision"], ask=ASK)), *WANT)
out = sess(lambda: screate(subject="[home] accepted with a brief", needs=["decision"], ask=ASK, brief=BRIEF))
g5 = made(out)
check("5 create: the same decision with a brief is created and stores it", out.startswith("created") and rd(key(g5))["metadata"].get("brief") == BRIEF, out[:300])
out = sess(lambda: screate(subject="[home] plain work, no decision", mover="team-back", next="team-back: do it"))
check("5 create: an item that puts no decision needs no brief", out.startswith("created"), out[:300])
# an old decision (stored before the rule, no brief): reads and writes that leave its ask alone keep working; only a write that sets the decision asks for the brief
old = made(create(subject="[home] old decision from before the rule", needs=["decision"], ask=ASK))
check("5 old decision: stored with no brief", bool(old) and "brief" not in rd(key(old))["metadata"], old)
check("5 old decision: get still reads it", "Decide: whether to ship it" in _wt_get.stackshot_get(old))
r = sess(lambda: upd(old, next="team-back: look again"))
check("5 old decision: a session's write that leaves its ask alone is not refused (hint only)", r.startswith("updated") and HINT in r, r[-300:])
ASK2 = "Decide: whether to ship it on Friday · Recommend: yes · Stakes: none · By: no date"
refused_nw("5 old decision: a write that changes its ask is refused without a brief", key(old), lambda: sess(lambda: upd(old, ask=ASK2)), *WANT)
r = sess(lambda: upd(old, ask=ASK2, brief=BRIEF))
check("5 old decision: the write that changes the ask with a brief is accepted", r.startswith("updated") and rd(key(old))["metadata"].get("brief") == BRIEF, r[-300:])
plain = made(create(subject="[home] plain item to turn into a decision", mover="team-back", next="team-back: do it"))
refused_nw("5 update: making an item a decision without a brief is refused", key(plain), lambda: sess(lambda: upd(plain, needs=["decision"], ask=ASK)), *WANT)
r = sess(lambda: upd(plain, needs=["decision"], ask=ASK, brief=BRIEF))
check("5 update: with a brief it is accepted", r.startswith("updated") and rd(key(plain))["metadata"].get("brief") == BRIEF, r[-300:])
# a write that is not a session's (a script, the server) is not judged
out = create(subject="[home] script write with no brief", needs=["decision"], ask=ASK)
check("5 not a session's write: a decision with no brief is created", out.startswith("created"), out[:200])
# clearing the ask of an old decision: the refusal says it is a clear and how to drop the decision
old2 = made(create(subject="[home] old decision whose ask is cleared", needs=["decision"], ask=ASK))
refused_nw("5 clear_ask: the refusal reads as a clear and names the way to drop the decision", key(old2), lambda: sess(lambda: upd(old2, clear_ask=True)), *WANT, "only clears the ask", "change needs")
try:
    sess(lambda: upd(old2, ask=ASK2)); msg = "not refused"
except Exception as e:
    msg = str(e)
check("5 changed ask: the refusal does not carry the clear wording", "needs a brief" in msg and "only clears the ask" not in msg, msg)
# a write labeled as a script's, coming through the tool, is not judged
r = sess(lambda: upd(old2, sender="a script on box-a", ask=ASK2))
check("5 script sender: a decision's changed ask with no brief is not refused", r.startswith("updated"), r[-300:])
# the config key: false switches the rule off, the default (key absent) is on
_cfg.CFG["model"]["brief_required"] = False
out = sess(lambda: screate(subject="[home] key false, no brief", needs=["decision"], ask=ASK))
check("5 config: brief_required=false lets a decision with no brief through", out.startswith("created"), out[:200])
del _cfg.CFG["model"]["brief_required"]
refused("5 config: with the key absent the rule is on", lambda: sess(lambda: screate(subject="[home] key absent, no brief", needs=["decision"], ask=ASK)), *WANT)
_cfg.CFG["model"]["brief_required"] = True
D = {"status": "open", "metadata": {"needs": ["decision"], "ask": "a"}}
check("5 owed(): a decision set by the write; not one left alone, one with a brief or a closed one",
      BT.owed(D) and not BT.owed(D, D) and BT.owed({"status": "open", "metadata": {"needs": ["decision"], "ask": "b"}}, D)
      and not BT.owed({"status": "open", "metadata": {"needs": ["decision"], "brief": "x"}}) and not BT.owed({"status": "completed", "metadata": {"needs": ["decision"]}}))

# ================================================================ 6. the same rule for a step put to the owner
STEP = "check the export run page and say if the 40 seconds holds"
WANT6 = ("a step for him needs a brief", "brief=<text>", "Question", "How to check", "2000 characters", "Nothing was written")
s_plain = made(create(subject="[home] plain item that gets a step of his", mover="team-back", next="team-back: do it"))
refused_nw("6 update: a step for him with no brief is refused, naming what to add", key(s_plain), lambda: sess(lambda: upd(s_plain, step=STEP)), *WANT6)
r = sess(lambda: upd(s_plain, step=STEP, brief=BRIEF))
check("6 update: the step with a brief is accepted and stores it", r.startswith("updated") and rd(key(s_plain))["metadata"].get("brief") == BRIEF and rd(key(s_plain))["metadata"].get("state") == "your-step", (r[-300:], rd(key(s_plain))["metadata"]))
r = sess(lambda: upd(s_plain, next="team-back: a note"))
check("6 update: an item that has the brief is not refused on a later write", r.startswith("updated"), r[-300:])
# an old item of his step with no brief: a write that leaves the step alone is not refused; one that changes the step is
s_old = made(create(subject="[home] old step of his from before the rule", mover="team-back", next="team-back: do it")); upd(s_old, step=STEP)
check("6 old step: stored with no brief and in your-step", "brief" not in rd(key(s_old))["metadata"] and rd(key(s_old))["metadata"].get("state") == "your-step", rd(key(s_old))["metadata"])
r = sess(lambda: upd(s_old, description=SDESC + "\n- also this"))
check("6 old step: a write to another field is not refused", r.startswith("updated"), r[-300:])
refused_nw("6 old step: a write that changes the step is refused without a brief", key(s_old), lambda: sess(lambda: upd(s_old, step=STEP + " again")), *WANT6)
# the step handed back to an agent in the same write, or done, puts nothing to him
r = sess(lambda: upd(s_old, step="none", next="team-back: take it from here"))
check("6 cleared in the same write: step=\"none\" withdrawing the step is not refused", r.startswith("updated") and rd(key(s_old))["metadata"].get("state") != "your-step", (r[-300:], rd(key(s_old))["metadata"]))
# a decision and a step together name both
both = made(create(subject="[home] decision then step", mover="team-back", next="team-back: do it"))
refused_nw("6 both: a decision and a step set together are named together", key(both), lambda: sess(lambda: upd(both, needs=["decision"], ask=ASK, step=STEP)), "needs a brief")
# the model: only an open item that puts a step to him, and only when this write sets it
S = {"status": "open", "metadata": {"state": "your-step", "step": "a"}}
check("6 owed(): a step set by the write; not one left alone, one with a brief, a closed or agent's one, or a cleared one",
      BT.owed(S) and not BT.owed(S, S) and BT.owed({**S, "metadata": {**S["metadata"], "step": "b"}}, S) and not BT.owed({**S, "metadata": {**S["metadata"], "brief": "x"}})
      and not BT.owed({**S, "status": "completed"}) and not BT.owed({**S, "metadata": {"state": "doing", "step": "a"}}) and not BT.owed({**S, "metadata": {"state": "your-step", "step": ""}}, S)
      and not BT.owed({"status": "open", "metadata": {"state": "doing"}}, S), BT._put(S))

print(("ok" if not fails else "FAILED") + f": item brief scenario, {len(ran)} checks" + (f", {len(fails)} failed" if fails else "")); sys.stdout.flush(); os._exit(1 if fails else 0)
