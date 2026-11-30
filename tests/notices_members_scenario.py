"""Scenario test for notices on a board of several members: each notice reaches the member it is for.

Covers: a notice told to a member's front agent (an answer, a decision that left the needs) names that member; a row whose member has no command and no shared command is skipped without a log; a due-date row of an item a second member moves is stored with that member's name (the first member's rows carry no name, so a
board of one writes the rows it always wrote) and is posted once, through that member's own `slack_command` (a member with none falls
back to the shared `[for_you] slack_command`), never through another member's; a second pass posts nothing again; the member a row is for
(a decision: the member it asks; else the item's mover; else the session a member's `agents` lists; else the item's member); the mark
of a notice (`[for <name>]`) is the member's, the held-wait reader knows every member's mark; a GitHub login belongs to one member (a
duplicate in any letter case, or a second member writing the first member's `[github] owner_login`, is a problem with a line of its own).

    tests/run-suite notices_members        → exit 0 / 1"""
import datetime as dt, json, logging, os, pathlib, re, sys, time
SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _scratch, _instance
tmp = _scratch.mkdtemp(prefix="noticesmembers-"); T = pathlib.Path(tmp)
REC = T / "recorded.jsonl"
for name in ("oliver", "dana", "shared"):
    (T / f"rec-{name}.py").write_text(f"import sys, json\nopen({str(REC)!r}, 'a').write(json.dumps({{'via': {name!r}, 'text': sys.stdin.read()}}) + '\\n')\n")
toml = _instance.apply(_instance.base_toml())
toml = toml.replace('session_links = "~/.local/state/salamander/fleet"', 'session_links = ""', 1)
for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"),
                 ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"), ("project_touch", f"{tmp}/touch"), ("rules", f"{tmp}/RULES.md"), ("timezone", "Asia/Dubai")):
    toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
for pat, rep in ((r'(?m)^prefixes = .*$', 'prefixes = ["[work] ", "[home] "]'), (r'(?m)^ui_open = true', 'ui_open = false'),
                 (r'(?m)^slack_command = ""', f'slack_command = "{sys.executable} {T}/rec-shared.py"'),
                 (r"(?m)^require_marks = true", "require_marks = false")):
    toml, n = re.subn(pat, rep, toml); assert n == 1, pat
MEMBERS = (f'\n[[members]]\nname = "Oliver"\nslack_command = "{sys.executable} {T}/rec-oliver.py"\n'
           f'\n[[members]]\nname = "Dana"\ngithub = "Dana-GH"\nagents = ["dana-main"]\nslack_command = "{sys.executable} {T}/rec-dana.py"\n'
           '\n[[members]]\nname = "Eli"\n')
(T / "stackshot.toml").write_text(_instance.drop_members(toml) + MEMBERS, encoding="utf-8")
os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off", STACKSHOT_FLEET_DIR=f"{tmp}/fleet"); os.environ.pop("STACKSHOT_URL", None)
for d in ("store/a", "fleet/a", "state", "secrets", "touch", "repo", "brain/projects"): (T / d).mkdir(parents=True)
(T / "store/next-id").write_text("100"); (T / "store/anchors.json").write_text("{}")
(T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "testbox", "claude": "1.0.0"}))
(T / "fleet/a/sessions.json").write_text("{}")
sys.path.insert(0, STACK); logging.disable(logging.INFO)
fails = []
def check(name, cond, got=None):
    if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:700]}" if got is not None else ""))
now0 = time.time()
DESC = "- A thing\n- It lives here\n- Finished when it works"
SAID = [{"tag": "Acked-by", "quote": "go ahead", "msg": "m1", "session": "s1", "ts": 1.0, "checked": True}]
ASK = "Decide: whether to ship · Recommend: yes · Stakes: none either way · By: no date"
ZONE = dt.timezone(dt.timedelta(hours=4))
def due(days=0): return (dt.datetime.fromtimestamp(now0, ZONE) + dt.timedelta(days=days)).strftime("%Y-%m-%d")
def item(i, **meta):
    (T / f"store/a/{i}.json").write_text(json.dumps({"id": str(i), "subject": f"[home] item {i}", "description": DESC, "status": "open", "updated": now0 - 3600,
                                                       "state_updated": now0 - 3600, "confirmed": now0 - 3600, "metadata": {"said": SAID, **meta}}))
item(1, owner="Oliver", mover="Oliver", due=due(), needs=["decision"], ask=ASK)
item(2, owner="Dana", mover="Dana", due=due(), needs=["decision"], ask=ASK, ask_by="Dana")
item(3, owner="Eli", mover="Eli", due=due(), needs=["decision"], ask=ASK, ask_by="Eli")
item(4, owner="Dana", mover="dana-main")
item(5, owner="Oliver", mover="Oliver")
item(8, owner="Oliver", mover="oliver-front")
item(9, owner="Dana", mover="dana-main")

from stackshot.web import server    # noqa: F401  (its import installs the For you hooks)
from stackshot.core import members as M, members_problems as MP
from stackshot.service import foryou as fy, foryou_events as fyev, foryou_slack as fyslack, telling
from stackshot.waits import held, waiting
from stackshot.service.store import _load

check("three members are built", [p.name for p in M.members()] == ["Oliver", "Dana", "Eli"], [p.name for p in M.members()])
check("a member's github login and slack command are read", M.person_of("Dana").github == "Dana-GH" and M.person_of("Dana").slack_command.endswith("rec-dana.py"))
check("a login finds its member in any letter case", M.person_of_login("dana-gh").name == "Dana" and M.person_of_login("nobody") is None)
check("a mark is [for <name>]", M.for_mark(M.person_of("Dana")) == "[for Dana]" and M.mark_in("x\n[for Dana] hi") == "[for Dana]" and M.mark_in("hi") == "")
check("a session in `agents` is its member's", M.agent_member("dana-main").name == "Dana" and M.agent_member("osprey") is None)

check("item_member: the mover's member", fyev.item_member(_load("a2")).name == "Dana", fyev.item_member(_load("a2")).name)
check("item_member: a decision asks its member", fyev.item_member(_load("a3"), "decision").name == "Eli")
check("item_member: a session's member (`agents`)", fyev.item_member(_load("a4")).name == "Dana")
check("a first member's row is stored without a name", fyev._row_member(_load("a5"), "due") == "" and fyev._row_member(_load("a2"), "due") == "Dana")
check("a notice's mark is the member's", telling._mark_of(_load("a2")) == "[for Dana]" and telling._mark_of(_load("a5")) == "[for Oliver]", (telling._mark_of(_load("a2")), telling._mark_of(_load("a5"))))

end = waiting.due_epoch(due())
fyev._FORYOU_LAST[0] = 0.0
made = fyev._foryou_tick(end - 10 * 3600); fyslack._foryou_slack_wait()
rec = [json.loads(l) for l in REC.read_text().splitlines()] if REC.exists() else []
rows = [r for r in fy.rows() if r.get("kind") == "due"]
check("each due row is posted once, through its member's command (an Eli row falls back to the shared one)", sorted(r["via"] for r in rec) == ["dana", "oliver", "shared"], ([r["via"] for r in rec], made))
check("a row of the first member carries no member; the others do", len(rows) == 3 and all(("member" in r) == (r["gid"] != "a1") for r in rows), rows)
fyev._FORYOU_LAST[0] = 0.0; fyev._foryou_tick(end - 10 * 3600 + 3600); fyslack._foryou_slack_wait()
check("a second pass posts nothing again", len(REC.read_text().splitlines()) == len(rec), len(REC.read_text().splitlines()))

# a notice about an item names the member it is for, not the first member
import contextlib, io
from stackshot.service import answer as answer_svc
told: list[tuple[str, str]] = []
_kf, _tk, _tw = telling.front_keeper, telling.tell_kind, telling.tell_woken
telling.front_keeper = lambda who, project="": (True, "home-keeper")
telling.tell_kind = lambda kind, gid, sid, text, tag="", **kw: told.append((sid, text))
telling.tell_woken = lambda gid, sid, text, tag="", **kw: told.append((sid, text))
try:
    told.clear(); answer_svc._answer_deliver("a9", _load("a9"), {"kind": "decision", "choice": "Yes", "by": "Dana"})
    check("an answer told to a second member's front agent carries that member's mark", told and told[0][1].startswith("[for Dana] [stackshot] Dana answered "), told)
    told.clear(); answer_svc._answer_deliver("a8", _load("a8"), {"kind": "decision", "choice": "Yes", "by": "Oliver"})
    check("...and the first member's carries the first member's, as ever", told and told[0][1].startswith("[for Oliver] [stackshot] Oliver answered "), told)
    told.clear(); telling.tell_decided("a3", _load("a3"), ["builder-x"], "writer-w")
    check("a decision that left the needs names the member who was asked", told and "Eli has decided" in told[0][1] and "Oliver has decided" not in told[0][1], told)
    told.clear(); telling.tell_decided("a1", _load("a1"), ["builder-x"], "writer-w")
    check("...and the first member's item names the first member", told and "Oliver has decided" in told[0][1], told)
finally:
    telling.front_keeper, telling.tell_kind, telling.tell_woken = _kf, _tk, _tw

# a row whose member has no command, with no shared command set, is not posted and nothing is logged (another member's command must not turn the post on for it)
_cfg_get, _om = fyslack._cfg.get, fyev._owner_moves
fyev._owner_moves = lambda gid, it: True      # the new items are each their member's move
fyslack._cfg.get = lambda *a, **k: "" if a[:2] == ("for_you", "slack_command") else _cfg_get(*a, **k)
made2 = None
n0, errs = len(REC.read_text().splitlines()), io.StringIO()
try:
    item(6, owner="Eli", mover="Eli", due=due(), needs=["decision"], ask=ASK, ask_by="Eli")
    item(7, owner="Dana", mover="Dana", due=due(), needs=["decision"], ask=ASK, ask_by="Dana")
    with contextlib.redirect_stderr(errs):
        fyev._FORYOU_LAST[0] = 0.0; made2 = fyev._foryou_tick(end - 10 * 3600 + 7200); fyslack._foryou_slack_wait()
finally:
    fyslack._cfg.get, fyev._owner_moves = _cfg_get, _om
vias = [json.loads(l)["via"] for l in REC.read_text().splitlines()[n0:]]
check("no shared command: a member with none is not posted, a member with one is", vias == ["dana"], (vias, errs.getvalue(), made2, [r for r in fy.rows() if r["gid"] in ("a6", "a7")]))
check("...and the skipped row logs no failure", "NO_PATH" not in errs.getvalue() and "no Slack path" not in errs.getvalue() and not errs.getvalue().strip(), errs.getvalue())

# the audit's finding message: the mark is the item's member's, the first member's text is unchanged, a session in no member's `agents` falls back to the first member
from stackshot.audit import audit_run as AR
aenv = AR.Env(fallback=lambda project: "dana-main", roles={})
check("audit recipient: a finding on the second member's item is marked for her", AR.recipient("Dana", "projects/p", aenv, "Dana") == ("dana-main", "[for Dana]"), AR.recipient("Dana", "projects/p", aenv, "Dana"))
check("audit recipient: the first member's stays the plain True (one grouping key)", AR.recipient("Oliver", "projects/p", aenv, "Oliver") == ("dana-main", True))
check("audit compose: the second member's mark leads, the first member's text is as before", AR.compose(["l"], "h", "[for Dana]") == "[for Dana]\nh\nl" and AR.compose(["l"], "h", True) == "[for Oliver]\nh\nl" and AR.compose(["l"], "h", False) == "h\nl")
check("audit compose: a long list is cut with the same mark", AR.compose(["x" * 300] * 30, "h", "[for Dana]").startswith("[for Dana]\nh\n") and AR.compose(["x" * 300] * 30, "h", "[for Dana]").endswith("more"))
check("audit recipient: a session in no member's agents (no member named) falls back to the first member's mark", AR.recipient("osprey", "", AR.Env(fallback=lambda project: "dana-main", roles={"osprey": {"role": "front"}}), "osprey") == ("dana-main", True) and M.agent_member("osprey") is None)

# two members' findings for the same -main agent: two messages, each with its own mark, in a stable order; the chase, the second level and the fallback carry the finding's member's mark too
def afnd(i, to, mover, **kw): return {"id": f"board#{i}", "project": "projects/p", "to": to, "mover": mover, "category": "stale", "detail": "past its wake", "fix": "move the wake", "tries": 3, **kw}
def asent(env_args, findings, deliver_fails=()):
    out: list[tuple[str, str]] = []
    def d(to, text, fyi=False):
        out.append((to, text)); return (False, "[500] boom") if to in deliver_fails else (True, "[200] ok")
    e = AR.Env(fallback=lambda project: "dana-main", roles={"bg-x": {"role": "background"}}, deliver=d, **env_args)
    try: AR.deliver_findings(e, findings, "Board audit 2099-03-03"); err = ""
    except Exception as x: err = f"{type(x).__name__}: {x}"
    return out, err, e
two = [afnd(1, "Oliver", "Oliver"), afnd(2, "Dana", "Dana")]
o1, err1, _ = asent({}, two); o2, err2, _ = asent({}, list(reversed(two)))
check("audit send: findings of two members for the same -main agent go through the send loop", err1 == "" and err2 == "", (err1, err2))
check("...as two messages, each with its own mark, the first member's first", [(to, t.splitlines()[0] if t else "") for to, t in o1] == [("dana-main", "[for Oliver]"), ("dana-main", "[for Dana]")], o1)
check("...and in the same order whatever order the findings came in", o1 == o2 and len(o1) == 2, (o1, o2))
chase_env = AR.Env(fallback=lambda project: "dana-main", roles={})
chase_env.chase_of = lambda project: ("main-q", True)
check("chase_to: a front agent's chase is marked for the finding's member, True for the first member's",
      AR.chase_to(chase_env, "projects/p", "Dana") == ("main-q", "[for Dana]") and AR.chase_to(chase_env, "projects/p", "Oliver") == ("main-q", True), (AR.chase_to(chase_env, "projects/p", "Dana"), AR.chase_to(chase_env, "projects/p", "Oliver")))
o3b: list[tuple[str, str]] = []
def d3(to, text, fyi=False): o3b.append((to, text)); return (True, "[200] ok")
e3 = AR.Env(fallback=lambda project: "dana-main", roles={}, deliver=d3); e3.chase_of = chase_env.chase_of
try: AR.deliver_findings(e3, [afnd(1, "Oliver", "Oliver", escalate=1), afnd(2, "Dana", "Dana", escalate=1)], "Board audit 2099-03-03"); err3 = ""
except Exception as x: err3 = f"{type(x).__name__}: {x}"
check("the chase (level 1) of two members' findings: two messages, each with its member's mark", err3 == "" and [(to, t.splitlines()[0]) for to, t in o3b] == [("main-q", "[for Oliver]"), ("main-q", "[for Dana]")], (err3, o3b))
o4: list[tuple[str, str]] = []
def d4(to, text, fyi=False): o4.append((to, text)); return (True, "[200] ok")
e4 = AR.Env(fallback=lambda project: "dana-main", roles={"bg-x": {"role": "background"}}, deliver=d4); e4.chase_of = lambda project: ("builder-b", False)
AR.deliver_findings(e4, [afnd(1, "Oliver", "bg-x", escalate=2), afnd(2, "Dana", "bg-x", escalate=2)], "Board audit 2099-03-03")
check("level 2 of two members' findings: two messages to the -main agent, each with its member's mark", [(to, t.splitlines()[0]) for to, t in o4] == [("dana-main", "[for Oliver]"), ("dana-main", "[for Dana]")], o4)
o5, err5, _ = asent({}, [afnd(1, "Oliver", "bg-x"), afnd(2, "Dana", "bg-x")], deliver_fails=("bg-x",))
check("the fallback of a mover that cannot be reached: one message to the -main agent for each member, with that member's mark", err5 == "" and [(to, t.splitlines()[0]) for to, t in o5 if to != "bg-x"] == [("dana-main", "[for Oliver]"), ("dana-main", "[for Dana]")], (err5, o5))

# the unmoved digest: one recipient reached with all three kinds of mark (False, True, a member's text) in one run is sorted without comparing a bool to a str
chase_env.chase_of = lambda project: {"projects/p": ("main-q", True), "projects/c": ("main-q", False)}.get(project, ("builder-b", False))
stuck = [{"id": f"board#{i}", "project": pr, "mover": mv, "category": "stale", "first_flagged": "2099-03-01", "detail": "d", "chased": False}
         for i, (pr, mv) in enumerate((("projects/p", "Dana"), ("projects/c", "Oliver"), ("projects/p", "Oliver"), ("projects/b", "Oliver")), start=1)]
o6: list[tuple[str, str]] = []
def d6(to, text, fyi=False): o6.append((to, text)); return (True, "[200] ok")
e6 = AR.Env(fallback=lambda project: "dana-main", roles={}, deliver=d6); e6.chase_of = chase_env.chase_of
sent6: list[dict] = []
try: AR.send_unmoved_digest(e6, AR.unmoved_jobs(e6, stuck), "2099-03-03", sent6); err6 = ""
except Exception as x: err6 = f"{type(x).__name__}: {x}"
heads6 = [t.splitlines()[0] for to, t in o6 if to == "main-q"]
check("the unmoved digest with False, True and a member's text for one recipient: no error, one message per mark, in that order, every item chased",
      err6 == "" and len(heads6) == 3 and heads6[0].startswith("[stackshot] Board audit") and heads6[1:] == ["[for Oliver]", "[for Dana]"] and len(o6) == 4 and all(s["chased"] for s in stuck) and len(sent6) == 4, (err6, o6))

check("held reads every member's mark", all(held._owner_mark().search(f"{m} please") for m in ("[for Oliver]", "[for Dana]", "[for Eli]")) and not held._owner_mark().search("please"))

for label, members, want in (("duplicate login", [{"name": "A", "github": "X"}, {"name": "B", "github": "x"}], "already entry 1"),
                             ("login not text", [{"name": "A", "github": 5}], "github is not text")):
    got = MP.problems({"members": members}); check(f"problems: {label}", any(want in p for p in got), got)
got = MP.problems({"members": [{"name": "A"}, {"name": "B", "github": "Owner-Login"}], "github": {"owner_login": "owner-login"}})
check("a second member cannot write the first member's [github] owner_login", len(got) == 1 and "owner_login" in got[0], got)
check("one member: a login is no problem", MP.problems({"members": [{"name": "A", "github": "x"}]}) == [])

print(("FAIL " + ", ".join(fails)) if fails else "ok notices_members"); sys.exit(1 if fails else 0)
