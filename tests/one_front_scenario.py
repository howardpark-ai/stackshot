"""Scenario test for moving to one front agent — fixture data, no live store, no network.

Covers: `project agent-background` (a listed front agent turned background: the keeper mark and the status stay, a dry run writes nothing, the refusals); a project left with a background agent alone
and `[front] agent` set (a question to it, a new item, an inbound notice, the configured front as contact); `client.py repoint FROM TO` (a dry run first, what moves on open items, what is left or
listed, the one notice, a second run; a reworded step's proof; a script route's own step; the notice with an issue-numbered item and a failed push; a save that fails part way; a front agent of
another project as the new session).

    tests/run-suite one_front        → exit 0 / 1"""
import contextlib, hashlib, io, json, logging, os, pathlib, re, subprocess, sys, time
SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _scratch, _instance, _stored_roles, _env
import _stored_roles
tmp = _scratch.mkdtemp(prefix="onefront-"); T = pathlib.Path(tmp)
toml = _instance.apply(_instance.base_toml())
_env.write(tmp, toml, prefixes=True, transcripts=("transcripts",))
os.environ.pop("CLAUDE_CODE_SESSION_ID", None)
for d in ("store/a", "fleet/a", "state/cache", "brain/projects", "secrets"): (T / d).mkdir(parents=True)
CHIEF, SOLO, SOLOB, MAIN, SIDE, BUILD = "team-chief", "home-golf-main", "home-golf-builder", "home-delta-main", "home-delta-desk", "home-delta-builder"
CLUB = "home-club-main"
(T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "testbox", "claude": "1.0.0"}))
(T / "fleet/a/sessions.json").write_text(json.dumps({f"00000000-0000-4000-8000-00000000000{i}": {"name": n, "machine": "a", "url": "", "seen": "x"} for i, n in enumerate((CHIEF, SOLO, SOLOB, MAIN, SIDE, BUILD, CLUB, "home-cos-back"), 1)}))
(T / "store/next-id").write_text("40"); (T / "store/anchors.json").write_text("{}")
def page(key, agents="", hub=""):
    (T / f"brain/{key}.md").parent.mkdir(parents=True, exist_ok=True)
    (T / f"brain/{key}.md").write_text(f"---\ntype: project\ntitle: {key[9:].title()}\n" + (f"agents:\n{agents}\n" if agents else "") + (f"hub: {hub}\n" if hub else "") + "status: active\n---\n\n# x\n", encoding="utf-8")
page("projects/chief", f"  {CHIEF}: talks to the owner about everything")
page("projects/golf", f"  {SOLO}: talks to the owner about golf\n  background:\n    {SOLOB}: builds golf")
page("projects/delta", f"  {MAIN}: talks to the owner\n  {SIDE}: answers at the side desk\n  background:\n    {BUILD}: builds delta")
page("projects/golf/club", f"  {CLUB}: talks to the owner about the club")          # a sub-page of golf (no front agent) that lists its own
page("projects/golf/range", hub="projects/delta")                                   # a sub-page whose hub lists fronts
page("projects/golf/shop")                                                          # a sub-page with neither
page("projects/void")                                                               # a page with neither a front agent nor a background agent
sys.path.insert(0, STACK); logging.disable(logging.INFO)
fails = []; ran = []
def check(name, cond, got=None):
    ran.append(name)
    if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:700]}" if got is not None else ""))

from stackshot.web import server, wiring  # noqa: F401  (installs the hooks)
from stackshot.web import publish as _web_publish, page_debts as _web_page_debts
from stackshot.web.tools import anchors as _wt_anchors, route as _wt_route, create as _wt_create
from stackshot.web.routes import client_api
from stackshot.projects import pages, project_registry as pr, project_verbs as pv, keeper as kp
from stackshot.router import page_debt, router
from stackshot.anchors import anchors
from stackshot.service import item_read, contacts, question, item_open, job_alert, telling, proofs, writes, update
from stackshot.model import steps as st
from stackshot.github import ghsync as _gh
from stackshot.fleet import client, sessions_registry as sr
from stackshot.core import config as cfg
import _door
from stackshot.core import members as _own_members
OWNER = _own_members.first_name()
_env.no_publish()
_web_page_debts._owing_note = lambda debtor: ""
told = []                                              # every notice the server would send: recorded, never sent
send = telling.tell_woken                              # the real sender, for the check of a push that fails
telling.tell_woken = lambda *a, **k: told.append((a, k))
_stored_roles.follow(pages, T / "store", T / "brain")
pages.cmd_registry(quiet=True)
_stored_roles.write(T / "store", {"projects/golf/club": {}}, rows={"projects/golf/club": {"agents": {CLUB: "talks to the owner about the club"}}})      # a sub-page's agents are on the record only when listed there
pages.cmd_registry(quiet=True)
IO = page_debt.PlainIO()
pid = lambda key: anchors.registry()[key]["id"]
GOLF = pid("projects/golf")
REC = T / "store/project-record.json"
sha = lambda: hashlib.sha256(REC.read_bytes()).hexdigest() if REC.exists() else ""
text = lambda: (T / "brain/projects/golf.md").read_text(encoding="utf-8")
def refused(fn):
    try:
        fn(); return None
    except Exception as e:  # noqa: BLE001
        return e

# ---- a listed front agent turned background
pv.keeper("projects/golf", SOLO, apply=True, io=IO, by="cli", run_dir=T / "undo")
was, page_was = sha(), text()
r = pv.agent_background("projects/golf", SOLO, io=IO, by="cli", dry=True)
check("agent-background, dry run: says the change and writes neither the record nor the page", r["dry"] and r["lines"][0] == f"{SOLO} on projects/golf: front -> background" and sha() == was and text() == page_was, r)
r = pv.agent_background("projects/golf", SOLO.upper(), io=IO, by="cli")
pages.cmd_registry(quiet=True)
ag = pr.entries()[GOLF]["agents"]
check("agent-background: the agent is background in the record, its mandate and keeper mark kept", r["result"] == "background" and "front" not in ag[SOLO] and "role" not in ag[SOLO] and ag[SOLO]["mandate_line"] == "talks to the owner about golf" and kp.record_mark(ag)[0] == SOLO, ag)
check("agent-background: the project keeps its status (not archived), and its page and roles list the agent as background", (pr.entries()[GOLF].get("status") or "active") == "active" and "status: active" in text()
      and SOLO in anchors.registry()["projects/golf"]["back_agents"] and anchors.session_roles()[SOLO]["role"] == "back", (text(), anchors.session_roles().get(SOLO)))
check("agent-background: the answer names the roles that change and warns that no front agent is left", any(x.startswith(f"roles.json {SOLO}: front") for x in r["lines"]) and "no front agent is left" in r.get("warning", "") and "its hub's, else the configured one ([front] agent)" in r["warning"], r)
was = sha(); r = pv.agent_background("projects/golf", SOLO, io=IO, by="cli")
check("agent-background again: already background, nothing written", r["result"] == "already background" and not r["changed"] and sha() == was, r)
# its mandate rewritten afterwards, with a condition written in another script: both existing commands, and the text read back from the record, the page and the registry
WORDS = "".join(map(chr, (0xD55C, 0xAD6D, 0xC5B4))) + " " + chr(0x65E5) + chr(0x672C) + " " + chr(0xE9) + "t" + chr(0xE9)
rest = lambda a: {k: v for k, v in a.items() if k != "mandate_line"}
before = rest(pr.entries()[GOLF]["agents"][SOLO])
for how in ("project.py agent-mandate", "client.py post project-agent-mandate"):
    line = f"works behind {CHIEF}, who relays to the owner ({how.split()[0]}); answers in {WORDS} when asked in it: never otherwise"
    if how.startswith("project.py"):
        run = subprocess.run([sys.executable, f"{STACK}/stackshot/tools/project.py", "agent-mandate", "projects/golf", SOLO, "--mandate", line], capture_output=True, text=True, encoding="utf-8", env=os.environ, cwd=tmp)
        done = (run.returncode == 0, run.stdout, run.stderr)
    else:
        s, d = client_api._client_post("a", "project-agent-mandate", {"project": "projects/golf", "name": SOLO, "mandate": line, "sender": "00000000-0000-4000-8000-000000000002"})
        done = (s == 200, s, d)
    pages.cmd_registry(quiet=True)
    now = pr.entries()[GOLF]["agents"][SOLO]
    check(f"{how}: a non-ASCII line reads back the same from the record and the registry, every other field kept, the page left as it was", done[0] and now["mandate_line"] == line and rest(now) == before and WORDS not in text()
          and anchors.registry()["projects/golf"]["agents"][SOLO] == line and SOLO in anchors.registry()["projects/golf"]["back_agents"], (done, now, text()))
e = refused(lambda: pv.agent_background("projects/golf", "home-golf-nobody", io=IO, by="cli"))
check("agent-background: a name that is not listed is refused", getattr(e, "status", 0) == 404, e)
pv.agent_add("projects/delta", "delta-app", True, "answers the app", surface="slack", io=IO, by="cli")
e = refused(lambda: pv.agent_background("projects/delta", "delta-app", io=IO, by="cli"))
check("agent-background: an agent of another surface is refused", getattr(e, "status", 0) == 400, e)
run = subprocess.run([sys.executable, f"{STACK}/stackshot/tools/project.py", "--dry-run", "agent-background", "projects/delta", SIDE], capture_output=True, text=True, env=os.environ, cwd=tmp)
check("agent-background from the command line", run.returncode == 0 and f"{SIDE} on projects/delta: front -> background" in run.stdout, (run.returncode, run.stdout, run.stderr))

# ---- a project with a background agent alone
pages.cmd_registry(quiet=True)
def rd(g): return json.loads(next((T / "store").glob(f"?/{re.findall(r'[0-9]+', str(g))[-1]}.json")).read_text())   # a new item takes the instance's letter
def who(g, key="contact"): return sr._session_label(str(rd(g)["metadata"].get(key) or ""))
def ask(n, project="projects/golf"):
    return question._question("a", {"project": project, "ask": "Decide: which tee time · Recommend: the early one · Stakes: a lost slot · By: Friday", "subject": "[home] Pick the tee time",
                                    "text": "Two slots are open.", "request_id": f"q{n}", "options": [{"label": "Early", "line": "book the early slot", "recommended": True}, {"label": "Late", "line": "book the late slot"}]})
def opened(n, project="projects/golf"):
    return item_open._itemopen_post("a", {"marker": f"chore:{n}", "project": project, "subject": "[home] Mow the green", "step": f"{SOLOB}: mow it", "mover": SOLOB,
                                          "description": "- Goal: a mown green\n- It lives here\n- Done when mown"})
def mk(**kw):
    return _wt_create.stackshot_create(**{"subject": "[home] a golf item", "description": "- Goal: A thing\n- It lives here\n- Done when done", "project": "projects/golf",
                                          "sender": SOLOB, "mover": SOLOB, "next": f"{SOLOB}: build it", **kw})
def failed(unit="golf-mow.service"): return job_alert._jobalert_failed_post("a", {"unit": unit, "host": "testbox", "time": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "project": "projects/golf"})
cfg.CFG.setdefault("job_alert", {})["intervals"] = {"golf-mow.service": "once", "golf-water.service": "once"}      # a one-shot unit's item opens at once (the grace period has its own suite: script_post_kinds)
_stored_roles.write(T / "store", {"projects/golf": {SOLOB: "builder"}})
q0, o0, j0 = ask(0), opened("zero"), failed()
check("with no configured front such a project files a question under the project's lead (never a stand-in front agent), who is its owner and the next mover", q0[0] == 200 and anchors.sole_front() == "" and anchors.fallback_main("projects/golf") == ""
      and who(q0[1]["item"], "owner") == SOLO and who(q0[1]["item"], "then") == SOLO, q0)
qv = ask(7, "projects/void")
check("…while a page with neither a front nor a background agent still refuses a question", qv[0] == 409 and "lead" in qv[1]["error"], qv)
check("…but its item-open opens the item under the project's lead (never a stand-in front agent), moved by the builder, and says so", o0[0] == 200 and who(o0[1]["item"], "owner") == SOLO and who(o0[1]["item"], "mover") == SOLOB
      and f"- projects/golf lists no front agent, so this is kept by {SOLO}, its lead" in rd(o0[1]["item"])["description"].splitlines(), o0)
ov = opened("void", "projects/void")
check("with no configured front a page with neither a front nor a background agent still refuses item-open, and names no stand-in", ov[0] == 409 and anchors.fallback_main("projects/void") == "", ov)
check("…but a job alert is filed under the project's lead (its keeper mark's agent), moved by the builder", j0[0] == 200 and who(j0[1]["item"], "owner") == SOLO and who(j0[1]["item"], "mover") == SOLOB, j0)
cfg.CFG.setdefault("front", {})["agent"] = "home-golf-nobody"
s1, d1 = ask(1)
check("a configured name no page lists as front counts for nothing: the question goes to the lead", anchors.sole_front() == "" and s1 == 200 and who(d1["item"], "owner") == SOLO, (s1, d1))
cfg.CFG["front"]["agent"] = CHIEF
s, d = ask(2)
check("a question to the project is filed, taken after the answer by the configured front, who is its contact", s == 200 and who(d["item"], "then") == CHIEF and who(d["item"]) == CHIEF, (s, d, rd(d["item"])["metadata"] if s == 200 else ""))
s, d = opened("one")
check("item-open files an item on the project, kept by the configured front and moved by the background agent", s == 200 and who(d["item"], "owner") == CHIEF and who(d["item"], "mover") == SOLOB and who(d["item"]) == CHIEF, (s, d))
s, d = failed("golf-water.service")
check("a job alert on the project is filed there, kept by the configured front", s == 200 and d["project"] == "projects/golf" and who(d["item"], "owner") == CHIEF, (s, d))
r = mk(); g = r.split()[1] if r.startswith("created") else ""
check("a new item by the background agent has the configured front as contact", g and who(g) == CHIEF, r)
r = mk(subject="[home] a named contact", contact=CHIEF)
check("the configured front can be named as the contact", r.startswith("created") and who(r.split()[1]) == CHIEF, r)
e = refused(lambda: mk(subject="[home] a wrong contact", contact=MAIN))
check("another project's front agent still cannot be named", e is not None and "not a front agent" in str(e), e)
cx = router.Context()
note = {"id": "n1", "kind": "message", "from": "a-script", "target": "projects/golf", "text": "a report", "ts": time.time()}
line = router.fallback_line(note, "k1", "projects/golf", cx, "unknown")
check("an inbound notice nothing places is passed to the project's lead, unmarked: its keeper, a background agent, and no front", cx.main_agent("projects/golf") == CHIEF and line["ruling"] == "passed" and line["target"] == SOLO and not line["for_owner"], line)
person = {"id": "n2", "kind": "anchor", "anchor": "slack:C1", "author_kind": "person", "from": "someone", "text": "can you look?", "ts": time.time()}
line = router.person_hold_line(person, "k2", "projects/golf", cx, "unplaced")
check("a person's inbound message is held for the project's background agent", line["ruling"] == "passed" and line["target"] == SOLOB, line)
# ---- a notice nothing places ends at the project's lead, else the configured front, never at nobody
HOTEL, HOTELB, INN, LODGE = "home-hotel-main", "home-hotel-builder", "home-inn-main", "home-lodge-desk"
page("projects/hotel", f"  {HOTEL}: talks to the owner about the hotel\n  background:\n    {HOTELB}: builds the hotel")
page("projects/inn", f"  {INN}: talks to the owner about the inn")
page("projects/zz")
page("projects/lodge", f"  background:\n    {LODGE}: answers the front desk")
pages.cmd_registry(quiet=True)
RETIRED = set(); real_retired = sr.retired
sr.retired = lambda n: n in RETIRED or real_retired(n)
def land(project, **kw):
    cx = router.Context()
    return router.fallback_line({"id": "n9", "kind": "message", "from": "a-script", "target": project, "text": "a report", "ts": time.time()}, "k9", project, cx, "unknown")
def held(project):
    return router.person_hold_line({"id": "n8", "kind": "anchor", "anchor": "slack:C1", "author_kind": "person", "from": "someone", "text": "can you look?", "ts": time.time()}, "k8", project, router.Context(), "unplaced")
try:
    RETIRED.update({HOTEL})
    ln = land("projects/hotel")
    check("a project's front is retired and a live lead is left: the notice goes to the lead, not to the retired front, unmarked", ln["target"] == HOTELB and not ln["for_owner"], ln)
    RETIRED.update({HOTELB})
    ln = land("projects/hotel")
    check("front and lead both retired: the notice falls to the configured front, marked for the owner", ln["target"] == CHIEF and ln["for_owner"], ln)
    RETIRED.clear()
    ln = land("projects/hotel")
    check("a project with a live front keeps its notice for that front, as before", ln["target"] == HOTEL and ln["for_owner"], ln)
    RETIRED.update({SOLO, SOLOB})
    ln = land("projects/golf")
    check("a project with no front whose leads are all retired: the notice falls to the configured front", ln["target"] == CHIEF and ln["for_owner"], ln)
    RETIRED.clear()
    from stackshot.router import router_live as _rl
    check("the stand-in of a project whose only agent is a lead is never that lead: the -main chain (here the configured front), the same in both readers", _rl.stand_in("projects/lodge") == CHIEF == _rl.stand_in_of("projects/lodge", anchors.registry()),
          (_rl.stand_in("projects/lodge"), _rl.stand_in_of("projects/lodge", anchors.registry())))
    ln = land("projects/zz")
    check("a project with neither front nor lead: the configured front", ln["target"] == CHIEF, ln)
    # the act step: a pass with no target at all (a call that named none) ends at the same place, never archived while one can be named
    real_deliver = _rl._deliver; _rl._deliver = lambda target, text, kind="": "delivered"
    try:
        def act(project):
            nn = {"id": "n6", "kind": "message", "from": "a-script", "target": project, "text": "a report", "ts": time.time()}
            return _rl._act(nn, "k6", project, {"id": "n6", "ruling": "passed", "target": "", "reason": "x", "source": "call"}, router.Context(), {})
        cfg.CFG["front"]["agent"] = ""      # with a front configured the act step already falls to it (the page's main agent); the branch is the one that answers when none is
        a1 = act("projects/golf")
        check("the act step of a pass with no target at a lead-only project goes to its lead, as a fallback, not archived", a1["ruling"] == "passed" and a1["target"] == SOLO and a1["source"] == "fallback", a1)
        cfg.CFG["front"]["agent"] = ""
        a3 = act("projects/zz")
        check("…and with no agent that can be named, it is archived, with the reason", a3["ruling"] == "archived" and a3["target"] == "", a3)
        cfg.CFG["front"]["agent"] = CHIEF
    finally:
        _rl._deliver = real_deliver
    RETIRED.update({INN})
    check("a project whose only front is retired has the configured front as contact", router.Context().contact("projects/inn") == CHIEF, router.Context().contact("projects/inn"))
    ln = held("projects/inn")
    check("a person's message for a project with no live agent of its own is held for the configured front, ruled, not left with no target", ln["ruling"] == "passed" and ln["target"] == CHIEF, ln)
    RETIRED.update({CHIEF})
    check("with the configured front retired too there is still nobody, so the message stays unruled", router.Context().contact("projects/inn") == "" and held("projects/inn")["target"] == "", held("projects/inn"))
    RETIRED.clear()
    cfg.CFG["front"]["agent"] = ""
    ln = land("projects/golf")
    check("with no configured front a lead-only project's notice still goes to its lead", ln["target"] == SOLO, ln)
    check("with no configured front a project with neither has nobody, as before", land("projects/zz")["target"] == "" and router.Context().contact("projects/inn") == INN, land("projects/zz"))
    # ---- the lead step (router.Context.unplaced_to), the one place a notice nothing placed may end at a lead. It reads the need itself, once: the call's or the line's for_owner mark, the text ([for <owner>],
    # needs: decision), an open item the notice rests on that waits on his decision. Every route into it, in a project whose only agent is a lead (lodge), with a configured front and with none: a notice that
    # needs the owner is never the lead's (no front: archived for his digest, by the act step; a front: passed to it, marked); its twin that needs nothing still reaches the lead, unmarked.
    DEC, PLAIN = "901", "902"           # an item of lodge that waits on his decision, and one that does not; neither has a mover of its own (its mover is the project's stand-in)
    real_turn, real_deliver = _rl._HOOKS["front_turn"], _rl._deliver
    sent, TURN = [], [True]
    try:
        for i, nd in ((DEC, ["decision"]), (PLAIN, [])):
            (T / f"store/a/{i}.json").write_text(json.dumps({"id": i, "subject": f"[home] Menu {i}", "description": "- Goal: a menu\n- It lives here\n- Done when picked", "status": "open",
                                                             "metadata": {"owner": CHIEF, "project": "projects/lodge", **({"needs": nd} if nd else {})}, "updated": 1.0}))
        (T / "store/anchors.json").write_text(json.dumps({"projects/lodge": [{"url": "slack:C77", "items": [f"a{DEC}"]}]}))
        _rl._deliver = lambda target, text, kind="": (sent.append(target), "delivered")[1]
        _rl._HOOKS["front_turn"] = lambda target, subject, needs=True: TURN[0]      # is he with that front agent now: both answers are tried below
        seq = iter(range(100, 10000))

        def notice(route, kind):
            """kind: text (needs: decision in its words), item (it rests on the item that waits on his decision), mark (the call or the line marks it for_owner), plain (the twin: no need)."""
            nid = f"t{next(seq)}"
            if route == "item route":          # a message that names one board item with no mover: item_route's own reading of it
                words = {"text": f"needs: decision on a{DEC}", "item": f"a report on a{DEC}", "plain": f"a report on a{PLAIN}"}[kind]
                return {"id": nid, "kind": "message", "from": "a-script", "target": "projects/lodge", "text": words, "ts": time.time()}
            return {"id": nid, "kind": "anchor", "anchor": "slack:C77" if kind == "item" else "slack:C78", "bot": True, "who": "a-bot", "from": "a-bot", "target": "projects/lodge",
                    "text": "needs: decision on the menu" if kind == "text" else "the menu thread moved", "ts": time.time()}

        def call(a, n):
            return router.call_line({"id": n["id"], **a}, n, "projects/lodge", "projects/lodge", router.Context(), "t")

        def failed(n):
            return router.call_project("projects/lodge", [("projects/lodge", n)], router.Context(), runner=lambda prompt: {"status": "timeout", "note": "x"})[0][0]
        ALL, NO_MARK = ("text", "item", "mark", "plain"), ("text", "item", "plain")
        ROUTES = {          # route → (the kinds it carries: a route with no call has no call mark), (notice, mark) → its ruling line
            "bad ruling": (ALL, lambda n, m: call({"ruling": "kept", "target": "", "reason": "routine", "for_owner": m}, n)),
            "bad target": (ALL, lambda n, m: call({"ruling": "passed", "target": "nobody-here", "reason": "routine", "for_owner": m}, n)),
            "no reason": (ALL, lambda n, m: call({"ruling": "passed", "target": LODGE, "reason": "", "for_owner": m}, n)),
            "clamp": (("text", "item", "mark"), lambda n, m: call({"ruling": "archived", "target": "", "reason": "routine", "for_owner": m}, n)),      # a clamp needs a need: no twin
            "call left it out": (NO_MARK, lambda n, m: router.lines_from_answer([{"id": "other", "ruling": "archived", "reason": "x"}], [("projects/lodge", n)], "projects/lodge", router.Context(), "t")[0]),
            "call failed": (NO_MARK, lambda n, m: failed(n)),
            "fallback or hold": (NO_MARK, lambda n, m: _rl._fallback_or_hold(n, "projects/lodge", "projects/lodge", router.Context(), "the judging failed")),
            "act, no target": (ALL, lambda n, m: {"id": n["id"], "key": "projects/lodge", "ruling": "passed", "target": "", "reason": "x", "source": "code", "rule": "", "for_owner": m}),
            "item route": (NO_MARK, lambda n, m: router.code_rule("projects/lodge", n, "projects/lodge", router.Context(), []) or failed(n)),      # no rule places it (no front: no mover): the call, which fails
        }

        def act(n, ln, turn):
            sent.clear(); TURN[0] = turn
            res = _rl._act(n, "projects/lodge", "projects/lodge", ln, router.Context(), {})
            return res, list(sent)
        for route, (kinds, judge) in ROUTES.items():
            for front in (CHIEF, ""):
                cfg.CFG["front"]["agent"] = front
                for kind in kinds:
                    if kind == "plain" and front and route in ("act, no target", "item route"):
                        continue        # with a front the act step names the page's -main agent first, and item_route makes the front the item's mover: the twin is no lead's there, as before
                    n = notice(route, kind)
                    ln = judge(n, kind == "mark")
                    want = "lead" if kind == "plain" else "archived" if not front else "merged" if (route, kind) == ("item route", "item") else "front"
                    cell = f"[{route} / {kind} / {'front ' + front if front else 'no front'}]"
                    if want == "lead":
                        res, got = act(n, ln, True)
                        check(f"lead step {cell}: a notice that needs nothing reaches the lead, unmarked", ln["target"] == LODGE and not ln["for_owner"] if route != "act, no target" else True, ln)
                        check(f"lead step {cell}: …and the act step delivers it there, unmarked", res["ruling"] == "passed" and res["target"] == LODGE and not res["marked"] and got == [LODGE], (res, got))
                        continue
                    check(f"lead step {cell}: a notice that needs the owner is never ruled to the lead", ln["target"] != LODGE and (front == "" or want == "merged" or route == "act, no target" or (ln["target"] == CHIEF and ln["for_owner"])), ln)
                    for turn in (True, False) if front else (True,):
                        res, got = act(n, ln, turn)
                        ok = LODGE not in got and res.get("target") != LODGE and res.get("held_for") != LODGE
                        if want == "archived":
                            ok = ok and res["ruling"] == "archived" and got == []
                        elif want == "merged":
                            ok = ok and res["ruling"] == "merged" and got == []
                        elif turn:          # he is with the front agent: it is delivered there, marked
                            ok = ok and res["ruling"] == "passed" and res["target"] == CHIEF and res["marked"] and got == [CHIEF]
                        check(f"lead step {cell}{'' if turn else ' (he is not with the front agent)'}: …and the act step " + ("archives it for his digest, delivering nothing" if want == "archived" else "merges it onto the item" if want == "merged" else "never hands it to the lead"), ok, (ln, res, got))
        # the same need in a notice a script writes (a message), with no front: archived, never the lead's
        cfg.CFG["front"]["agent"] = ""

        def ruled(project, text, ruling="archived", for_owner=False):
            nn = {"id": f"t{next(seq)}", "kind": "message", "from": "a-script", "target": project, "text": text, "ts": time.time()}
            return nn, router.call_line({"id": nn["id"], "ruling": ruling, "target": "", "reason": "routine", "for_owner": for_owner}, nn, project, project, router.Context(), "t")
        for what, args in (("waits on a decision (clamp path)", ("needs: decision on the menu",)), ("the call marked for the owner", ("a report", "archived", True)), ("names an item that waits on his decision", (f"a report on a{DEC}", "passed"))):
            nn, ln = ruled("projects/lodge", *args)
            res, got = act(nn, ln, True)
            check(f"no front anywhere and a live lead: a script's message that {what} is not ruled to the lead, and the act step archives it with its reason", ln["target"] == "" and res["ruling"] == "archived" and res["reason"] and got == [], (ln, res, got))
        nn, ln = ruled("projects/lodge", "a report", ruling="passed")
        check("…while one that does not need the owner still reaches the lead", ln["ruling"] == "passed" and ln["target"] == LODGE and not ln["for_owner"], ln)
    finally:
        _rl._HOOKS["front_turn"], _rl._deliver = real_turn, real_deliver
        (T / "store/anchors.json").write_text("{}")
        for i in (DEC, PLAIN):
            (T / f"store/a/{i}.json").unlink(missing_ok=True)
    cfg.CFG["front"]["agent"] = CHIEF
    nn, ln = ruled("projects/hotel", "needs: decision on the menu")
    check("a project with a live front keeps an owner-needing notice for that front", ln["ruling"] == "passed" and ln["target"] == HOTEL and ln["for_owner"], ln)
    cfg.CFG["front"]["agent"] = ""
    RETIRED.update({INN})
    check("with no configured front a retired only front leaves no contact, as before", router.Context().contact("projects/inn") == "", router.Context().contact("projects/inn"))
    cfg.CFG["front"]["agent"] = CHIEF; RETIRED.clear()
    # general_<scope> may name a background agent (a lead) and still resolves; an owner-marked message never goes there
    cfg.CFG.setdefault("router", {})["general_home"] = HOTELB
    check("general_<scope> naming a background lead resolves for a notice's last place (the lead step's own reading)", anchors.general_main("projects/zz", back=True) == (HOTELB, "projects/hotel"), anchors.general_main("projects/zz", back=True))
    ln = land("projects/zz")
    check("…and a notice of a project with nothing of its own goes to that lead, unmarked", ln["target"] == HOTELB and not ln["for_owner"], ln)
    for front in (CHIEF, ""):
        cfg.CFG["front"]["agent"] = front
        for what, text, mark in (("says it needs a decision", "needs: decision on the menu", False), ("the call marked for the owner", "a report", True)):
            nn = {"id": f"t{next(seq)}", "kind": "message", "from": "a-script", "target": "projects/zz", "text": text, "ts": time.time()}
            ln = router.call_line({"id": nn["id"], "ruling": "passed", "target": "nobody-here", "reason": "routine", "for_owner": mark}, nn, "projects/zz", "projects/zz", router.Context(), "t")
            check(f"…but a notice that {what} never goes to that lead: {'passed to the configured front, marked' if front else 'with no front, to nobody, marked, which the act step archives'}",
                  ln["target"] == front and ln["for_owner"], ln)
    cfg.CFG["front"]["agent"] = CHIEF
    check("…but a message marked for the owner (fallback_main) goes to a front agent only, never to the lead", anchors.fallback_main("projects/zz") == CHIEF and anchors.general_main("projects/zz")[0] == "" and anchors.contact_main("projects/zz") == CHIEF, (anchors.fallback_main("projects/zz"), anchors.general_main("projects/zz")))
    # a lead named by general_<scope> takes a notice only: a line that needs the owner, and a person's message, never reach it as an owner line
    cxg = router.Context()
    check("a lead named by general_<scope> is no front agent of a project with nothing of its own", HOTELB not in cxg.agents("projects/zz")[0] and cxg.contact("projects/zz") == CHIEF, (cxg.agents("projects/zz"), cxg.contact("projects/zz")))
    needs = {"id": "n7", "kind": "anchor", "anchor": "slack:D1", "author_kind": "person", "from": "someone", "text": "needs: decision", "ts": time.time()}
    pl = router.person_place("k7", needs, "projects/zz", cxg)
    check("a person's message that needs the owner goes to the configured front, as a held line for the owner, not to that lead", pl is not None and pl["target"] == CHIEF and pl["for_owner"], pl)
    ln = held("projects/zz")
    check("a person's message nothing placed is held for the configured front, not for that lead", ln["target"] == CHIEF, ln)
    check("[front] agent naming a background agent resolves to nothing", (cfg.CFG["front"].__setitem__("agent", HOTELB), anchors.sole_front())[1] == "", anchors.sole_front())
finally:
    cfg.CFG["front"]["agent"] = CHIEF; cfg.CFG["router"]["general_home"] = ""; sr.retired = real_retired
cfg.CFG.setdefault("router", {})["general_home"] = cfg.CFG["router"]["general_ops"] = MAIN
check("with a general agent too, the contact is the configured front and notices keep the general one", anchors.contact_main("projects/golf") == CHIEF and contacts._contact_of({"project": "projects/golf", "contact": SOLO}) == CHIEF
      and anchors.contact_main("projects/delta") == MAIN, (anchors.contact_main("projects/golf"), anchors.fallback_main("projects/golf")))

# ---- a sub-page: its own front agent, else its hub's, else the configured one
pages.cmd_registry(quiet=True)
check("a sub-page's registry entries are read", all(k in anchors.registry() for k in ("projects/golf/club", "projects/golf/range", "projects/golf/shop")), sorted(anchors.registry()))
def sub(name, **kw): return mk(subject=f"[home] on {name}", project=f"projects/golf/{name}", **kw)
r = sub("club"); g = r.split()[1] if r.startswith("created") else ""
check("a sub-page that lists its own front agent: that agent is the default contact, not the configured one", g and who(g) == CLUB and anchors.contact_main("projects/golf/club") == CLUB and anchors.has_front("projects/golf/club"), (r, anchors.contact_main("projects/golf/club")))
r = sub("range"); g = r.split()[1] if r.startswith("created") else ""
check("a sub-page whose hub lists fronts: the hub's -main agent is the default contact", g and who(g) == MAIN and anchors.contact_main("projects/golf/range") == MAIN and anchors.has_front("projects/golf/range"), (r, anchors.contact_main("projects/golf/range")))
r = sub("shop"); g = r.split()[1] if r.startswith("created") else ""
check("a sub-page with neither: the configured front is the default contact", g and who(g) == CHIEF and anchors.contact_main("projects/golf/shop") == CHIEF and not anchors.has_front("projects/golf/shop"), (r, anchors.contact_main("projects/golf/shop")))
r = sub("club", contact=CLUB)
check("a sub-page's own front agent can be named as its contact", r.startswith("created") and who(r.split()[1]) == CLUB, r)
r = sub("range", contact=MAIN)
check("a sub-page's hub front agent can be named as its contact", r.startswith("created") and who(r.split()[1]) == MAIN, r)
r = sub("club", contact=CHIEF)
check("the configured front is accepted as the contact of a sub-page that lists its own front agent", r.startswith("created") and who(r.split()[1]) == CHIEF, r)
check("a sub-page's items are kept by its own front agent, else its hub's, else the configured one", (item_read._front_keepers("projects/golf/club"), item_read._front_keepers("projects/golf/range"), item_read._front_keepers("projects/golf/shop"))
      == ([CLUB], sorted([MAIN, SIDE], key=lambda n: (not n.endswith("-main"), n)), [CHIEF]), (item_read._front_keepers("projects/golf/club"), item_read._front_keepers("projects/golf/range"), item_read._front_keepers("projects/golf/shop")))

# ---- then: a lead hands a decision step to the configured front
from stackshot.web.tools import update as _wt_update
from stackshot.service import answer_handover as ah
from stackshot.model import model_guards as mguards
ASK = "Decide: whether to book the early slot · Recommend: yes · Stakes: none · By: no date"
def decision(**kw): return mk(**{"subject": "[home] a decision to hand on", "mover": OWNER, "needs": ["decision"], "ask": ASK, "then": SOLOB, "next": "", **kw})
r = decision(then=CHIEF); g = r.split()[1] if r.startswith("created") else ""
check("then=<configured front> from the project's background agent is kept as sent on create, with no swap note", g and rd(g)["metadata"].get("then") == CHIEF and "fixed" not in r and not rd(g)["metadata"].get("server_fixed"), r)
r = decision(); g = r.split()[1] if r.startswith("created") else ""
r = _wt_update.stackshot_update(item_id=g, sender=SOLOB, then=CHIEF)
check("then=<configured front> from the project's background agent is kept as sent on update, with no swap note and no fix on the item", rd(g)["metadata"].get("then") == CHIEF and "fixed" not in r and "Refused" not in r and not rd(g)["metadata"].get("server_fixed"), (r, rd(g)["metadata"]))
r = _wt_update.stackshot_update(item_id=g, sender=SOLOB, then=MAIN)
check("then=<another project's front> from the background agent is still swapped for the builder", "fixed" in r and rd(g)["metadata"].get("then") == SOLOB, (r, rd(g)["metadata"].get("then")))
r = decision(); g = r.split()[1]
r = _wt_update.stackshot_update(item_id=g, sender=SIDE, then=CHIEF)
check("then=<configured front> from a session that is no background agent of the project is still swapped for the builder", "fixed" in r and rd(g)["metadata"].get("then") == SOLOB, (r, rd(g)["metadata"].get("then")))
r = mk(subject="[home] a mover to hand", mover=SOLOB, next=f"{SOLOB}: build it"); g = r.split()[1]
r = _wt_update.stackshot_update(item_id=g, sender=SOLOB, mover=CHIEF, next=f"{SOLOB}: build it")
check("mover=<configured front> from the background agent is still turned back to the builder", "fixed" in r and telling.holder(rd(g)) == SOLOB, (r, rd(g)["metadata"].get("mover")))
cfg.CFG["front"]["agent"] = ""
r = decision(); g = r.split()[1]
r = _wt_update.stackshot_update(item_id=g, sender=SOLOB, then=CHIEF)
check("with no configured front the same then is swapped as before", "fixed" in r and rd(g)["metadata"].get("then") == SOLOB, (r, rd(g)["metadata"].get("then")))
cfg.CFG["front"]["agent"] = CHIEF
meta = {"project": "projects/golf", "mover": OWNER, "then": CHIEF, "needs": ["decision"]}
check("the owner's answer hands the item to the configured front named as then, and clears then", ah._then_live(CHIEF, meta) and ah._decision_hand_over(meta, OWNER, CHIEF) == CHIEF and meta.get("mover") == CHIEF and "then" not in meta, meta)
check("a name no session lists is not live as then", not ah._then_live("home-golf-nobody", {"project": "projects/golf"}))
real_state = mguards.Ctx.session_state
mguards.Ctx.session_state = lambda self, who: "retired"
try:
    meta = {"project": "projects/golf", "mover": OWNER, "then": CHIEF, "needs": ["decision"]}
    check("the configured front, once retired, never becomes the mover", not ah._then_live(CHIEF, meta) and ah._decision_hand_over(meta, OWNER, CHIEF) != CHIEF and meta.get("mover") != CHIEF, meta)
finally:
    mguards.Ctx.session_state = real_state
for st_read in ("gone", "unknown"):      # the configured front counts as live for a stored then whatever its own row reads, short of retired: only the front branch of _then_live says so
    mguards.Ctx.session_state = lambda self, who, _s=st_read: _s
    try:
        meta = {"project": "projects/golf", "mover": OWNER, "then": CHIEF, "needs": ["decision"]}
        check(f"the configured front whose row reads {st_read} still takes the owner's answer as then", ah._then_live(CHIEF, meta) and ah._decision_hand_over(meta, OWNER, CHIEF) == CHIEF and meta.get("mover") == CHIEF and "then" not in meta, meta)
        check(f"a name that is not the configured front is not live as then when rows read {st_read}", not ah._then_live("home-golf-nobody", {"project": "projects/golf"}))
    finally:
        mguards.Ctx.session_state = real_state

# ---- repoint
now0 = time.time()
def put(i, status="open", **meta):
    (T / f"store/a/{i}.json").write_text(json.dumps({"id": str(i), "subject": f"[home] item {i}", "description": "- A thing\n- It lives here\n- Done when done", "status": status,
        "updated": now0 - 60, "state_updated": now0 - 60, "confirmed": now0 - 60, "metadata": {"owner": SIDE, "project": "projects/delta", **meta}}))
for p in (T / "store/a").glob("*.json"): p.unlink()
line1, line2 = f"{SIDE}: draft the note", f"{BUILD}: send it"
full = dict(mover=SIDE, needs=["external", SIDE], observers=[SIDE, BUILD], contact=SIDE, tell_him=[SIDE], next=f"{line1}\n{line2}",
            steps=[{"text": line1, "status": "open", "tag": {"text": "D1", "state": "assigned", "ts": 1}}, {"text": line2, "status": "open"}])
put(1, **full); put(2, "completed", mover=SIDE); put(3, mover=MAIN, owner=MAIN)
put(5, mover=OWNER, then=SIDE, needs=[OWNER], owner=MAIN)          # waits on the owner, taken after him by the old session
told.clear()                                           # the notices of the creates above are not repoint's
cfg.CFG.setdefault("audit", {})["builder"] = SIDE
snap = {i: (T / f"store/a/{i}.json").read_bytes() for i in (1, 2, 3, 5)}
s, out = client_api._client_post("a", "repoint", {"from": SIDE, "to": BUILD})
rows = {r["item"][-1]: r for r in out.get("items") or []}; row = rows.get("1") or {}
check("repoint, dry run: lists the open item and its fields, writes and tells nothing", s == 200 and out["dry_run"] and set(rows) == {"1", "5"} and set(row["changed"]) == {"mover", "needs", "observers", "next", "contact"} and rows["5"]["changed"] == ["then"]
      and row["left"] and all((T / f"store/a/{i}.json").read_bytes() == b for i, b in snap.items()) and told == [], (s, out))
check("repoint: lists the settings that name the old session, by key and not changed", "setting audit.builder" in out["settings"] and cfg.CFG["audit"]["builder"] == SIDE and out["created"] == 1, out)
s, out = client_api._client_post("a", "repoint", {"from": SIDE, "to": BUILD, "apply": True})
m = rd(1)["metadata"]
check("repoint to a background agent: mover, then, needs and observers move, each session once", s == 200 and out["written"] == 2 and who(1, "mover") == BUILD and who(5, "then") == BUILD
      and [sr._session_label(x) for x in m["needs"]] == ["external", BUILD] and [sr._session_label(x) for x in m["observers"]] == [BUILD], (out, m))
check("repoint: the next line and its step name the new session, the step keeping its tag", m["next"] == f"{BUILD}: draft the note\n{line2}" and m["steps"][0]["text"] == f"{BUILD}: draft the note" and m["steps"][0]["tag"]["text"] == "D1", m)
check("repoint: the contact falls to the project's -main agent, tell_him stays and is reported, the creator stays", who(1) == MAIN and m["tell_him"] == [SIDE] and m["owner"] == SIDE and any("tell_him" in x for r in out["items"] for x in r["left"]), m)
check("repoint: one notice names every item the new holder got, the closed item untouched", len(told) == 1 and told[0][0][:2] == ("a1,a5", sr._store_ref(BUILD)) and (T / "store/a/2.json").read_bytes() == snap[2], told)
s, out = client_api._client_post("a", "repoint", {"from": SIDE, "to": BUILD, "apply": True})
check("repoint again: nothing more to write", s == 200 and out["written"] == 0 and len(told) == 1, out)
told.clear(); put(4, mover=SIDE, contact=SIDE, tell_him=[SIDE], next=f"{SIDE}: carry on")
client.post = lambda what, body, timeout=0: client_api._client_post("a", what, body)
buf = io.StringIO()
with contextlib.redirect_stdout(buf): rc = client.main(["client.py", "repoint", SIDE, MAIN, "--apply"])
check("repoint to a front agent from the command line: contact and tell_him follow, no notice", rc == 0 and who(4) == MAIN and rd(4)["metadata"]["tell_him"] == [MAIN] and told == [] and "applied" in buf.getvalue(), (rc, buf.getvalue(), rd(4)["metadata"]))
for what, a, b in (("a name no page lists", SIDE, "home-delta-nobody"), ("one session twice", SIDE, SIDE), ("the owner", SIDE, "owner"), ("no name", "", BUILD)):
    s, out = client_api._client_post("a", "repoint", {"from": a, "to": b, "apply": True})
    check(f"repoint refuses {what}", s == 400 and out.get("error"), (s, out))


def clear():
    told.clear()
    for q in (T / "store").glob("?/*.json"): q.unlink()
def move(a, b): return client_api._client_post("a", "repoint", {"from": a, "to": b, "apply": True})
def opens(g): return [x["text"] for x in st.view(rd(g)["metadata"], keeper=rd(g)["metadata"]["owner"]) if x["status"] == st.OPEN]

# a step with an explicit proof keeps it under its new words, through a later write too
clear()
old, new, pr5 = f"{SIDE}: merge the change", f"{BUILD}: merge the change", "pr_merged example/repo#5"
put(6, mover=SIDE, next=old, steps=[{"text": old, "status": "open"}], step_proof={st.key(old): pr5})
move(SIDE, BUILD)
m = rd(6)["metadata"]
check("repoint: a reworded step keeps its proof, and the event still ticks it", m.get("step_proof") == {st.key(new): pr5}
      and proofs.proof_hits(st.view(m), [0], m, "pr_merged", 5, "example/repo#5", set(), False) == {0: True}, m)
report = f"{BUILD}: report it"
out = update._update("a6", next=f"{new}\n{report}", sender=BUILD)
m = rd(6)["metadata"]
check("repoint: a later write of the list keeps the moved proof and adds no second step", m.get("step_proof") == {st.key(new): pr5} and opens(6) == [new, report] and "proof dropped" not in out, (out, m))

# a script route's own step on an item whose other lines move
clear()
sync = {"action": "open", "marker": "chore:box", "project": "projects/delta", "subject": "Restart the box", "description": ["The box is stuck"], "mover": OWNER, "then": SIDE, "step": "restart the box"}
s, d = client_api._client_post("a", "item-sync", sync)
g = d.get("item", "")
mine, extra = f"{OWNER}: restart the box", f"{SIDE}: check the box after"
if g:
    it = rd(g); gm = it["metadata"]
    gm["steps"] = st.stored([*st.view(gm, keeper=gm["owner"]), {"text": extra, "status": "open"}]); gm["next"] += "\n" + extra
    next((T / "store").glob(f"?/{re.findall(r'[0-9]+', g)[-1]}.json")).write_text(json.dumps(it))
s2, d2 = move(SIDE, BUILD)
m = rd(g)["metadata"] if g else {}
moved = f"{BUILD}: check the box after"
check("repoint: a script route's own step stays recorded as its own beside the moved line", s == 200 and s2 == 200 and d2["written"] == 1 and m.get("item_sync_step") == "restart the box" and m.get("item_sync_sent") == "restart the box"
      and opens(g) == [mine, moved] and who(g, "then") == BUILD, (d, d2, m))
s, d = client_api._client_post("a", "item-sync", {**sync, "then": BUILD})
check("repoint: the route's repeat open adds no second step", s == 200 and d["action"] == "refreshed" and opens(g) == [mine, moved], (d, rd(g)["metadata"]))
s, d = client_api._client_post("a", "item-sync", {**sync, "then": BUILD, "step": "restart the box twice"})
check("repoint: the route's next step replaces its own and leaves the moved line once", s == 200 and sorted(opens(g)) == sorted([moved, f"{OWNER}: restart the box twice"]), (d, rd(g)["metadata"]))

# the board record's back agent is on no project's list, and then may name it on any project of the board
clear()
mine_back = {**sync, "marker": "chore:cos", "project": "projects/golf", "then": "home-cos-back"}
s0, d0 = client_api._client_post("a", "item-sync", mine_back)
check("item-sync: an agent no project lists is refused as then while the board records no back agent", s0 == 400 and "is not an agent listed" in d0["error"], (s0, d0))
was_table = _door.table()
_door.store("home-cos-back")
try:
    s, d = client_api._client_post("a", "item-sync", mine_back)
    check("item-sync: then may be the board record's back agent, on a project that does not list it", s == 200 and d["action"] == "opened" and who(d["item"], "then") == "home-cos-back", (s, d))
    s1, d1 = client_api._client_post("a", "item-sync", {**mine_back, "marker": "chore:cos2", "then": MAIN})
    check("item-sync: …and another project's agent is still refused, the board's back agent named among the allowed", s1 == 400 and "home-cos-back" in d1["error"], (s1, d1))
finally:
    _door.front(was_table)

# an issue-numbered item (its shown id is not its stored one) and a push that fails: the real sender records it
clear()
(T / "store/g").mkdir(exist_ok=True)
(T / "store/g/7.json").write_text(json.dumps({"id": "7", "subject": "[home] item 7", "description": "- A thing\n- It lives here\n- Done when done", "status": "open", "updated": now0, "metadata": {"owner": MAIN, "project": "projects/delta", "mover": SIDE}}))
(T / "push_fails.py").write_text("print('failed: no live pane')\n")
threads = []
real_push, telling.PUSH = telling.PUSH, [sys.executable, str(T / "push_fails.py")]
telling.tell_woken = lambda *a, **k: threads.append((a, send(*a, **k)))
s, d = move(SIDE, BUILD)
for _a, th in threads:
    if th: th.join(60)
telling.PUSH, telling.tell_woken = real_push, lambda *a, **k: told.append((a, k))
u = rd(7)["metadata"].get("undelivered") or []
shown = _gh.shown("g7")
check("repoint: a notice that cannot be delivered is recorded on an item whose shown id is not its stored one", s == 200 and shown != "g7" and d["told"] == [shown] and len(threads) == 1 and shown in threads[0][0][2]
      and [(x.get("tag"), x.get("to")) for x in u] == [("repoint", BUILD)], (d, threads, u))

# a save that fails part way: what had moved is still told
clear()
put(8, mover=SIDE, owner=MAIN); put(9, mover=SIDE, owner=MAIN)
real_save, saved = writes.save, []
def one_save(gid, *a, **k):
    if saved: raise OSError("no space left")
    saved.append(gid); return real_save(gid, *a, **k)
writes.save = one_save
e = refused(lambda: move(SIDE, BUILD))
writes.save = real_save
check("repoint: a save that fails still sends the notice for the items already moved", isinstance(e, OSError) and len(saved) == 1 and len(told) == 1 and told[0][0][:2] == (saved[0], sr._store_ref(BUILD)), (e, saved, told))

# FROM typed in another letter case moves what the right case moves
clear()
put(13, mover=SIDE, needs=["external", SIDE], observers=[SIDE], contact=SIDE, next=f"{SIDE}: draft the note", steps=[{"text": f"{SIDE}: draft the note", "status": "open"}], then=SIDE)
s, d = move(SIDE.upper(), BUILD); m = rd(13)["metadata"]
check("repoint: FROM typed in capitals moves every field the lower-case name moves", s == 200 and set(d["items"][0]["changed"]) == {"mover", "then", "needs", "observers", "next", "contact"} and who(13) == MAIN
      and who(13, "mover") == BUILD and m["next"] == f"{BUILD}: draft the note" and not d["items"][0]["left"], (s, d, m))

# two lines that read alike once reworded keep a proof
clear()
a1, a2 = f"{SIDE}: merge the change", f"{BUILD}: merge the change"
put(14, mover=SIDE, next=f"{a1}\n{a2}", steps=[{"text": a1, "status": "open"}, {"text": a2, "status": "open"}], step_proof={st.key(a1): "pr_merged example/repo#5", st.key(a2): "pr_merged example/repo#6"})
move(SIDE, BUILD); m = rd(14)["metadata"]
check("repoint: a step already worded as the new one keeps its own proof, none is dropped", m.get("step_proof") == {st.key(a2): "pr_merged example/repo#6"}, m)
clear()
put(15, mover=SIDE, next=f"{a1}\n{a2}", steps=[{"text": a1, "status": "open"}, {"text": a2, "status": "open"}], step_proof={st.key(a1): "pr_merged example/repo#5"})
move(SIDE, BUILD); m = rd(15)["metadata"]
check("repoint: the old step's proof goes to the step already worded as the new one when that has none", m.get("step_proof") == {st.key(a2): "pr_merged example/repo#5"}, m)

# a save that fails part way: the command line does not say nothing moved
real_post = client.post
client.post = lambda what, body, timeout=0: (500, {"error": "OSError: no space left"})
buf = io.StringIO()
with contextlib.redirect_stdout(buf): rc = client.main(["client.py", "repoint", SIDE, BUILD, "--apply"])
client.post = lambda what, body, timeout=0: (400, {"error": "from and to = two session names"})
buf2 = io.StringIO()
with contextlib.redirect_stdout(buf2): rc2 = client.main(["client.py", "repoint", SIDE, BUILD, "--apply"])
client.post = real_post
check("repoint on the command line: a failure part way says what stays moved, a refusal says nothing moved", rc == 1 and "stay moved" in buf.getvalue() and "items not moved" not in buf.getvalue() and rc2 == 1 and "items not moved" in buf2.getvalue(), (buf.getvalue(), buf2.getvalue()))

# the new session is a front agent of another project: contact only where an update would take it
clear()
put(10, contact=SIDE, owner=MAIN); put(11, contact=SIDE, owner=CHIEF); put(12, contact=SOLO, owner=SOLOB, project="projects/golf")
move(SIDE, CHIEF); move(SOLO, CHIEF)
check("repoint to another project's front agent: the contact follows where an update would take it: the configured front is taken in any project",
      (who(10), who(11), who(12)) == (CHIEF, CHIEF, CHIEF), (who(10), who(11), who(12)))

# a name line makes no session, with or without a configured front
for key, lines in (("projects/lone", "display-name: home-lone-main\n"), ("projects/lead", "display-name: home-lead-main\nagents:\n  background:\n    home-lead-builder: builds the lead's work\n")):
    (T / f"brain/{key}.md").write_text(f"---\ntype: project\ntitle: {key[9:].title()}\n{lines}status: active\n---\n\n# x\n", encoding="utf-8")
pages.cmd_registry(quiet=True)
configured = cfg.CFG["front"]["agent"]
cfg.CFG["front"]["agent"] = ""
free = {n: anchors.file_roles().get(n, {}).get("role") for n in ("home-lone-main", "home-lead-main", "home-lead-builder", "home-golf-main")}
check("a lone name-line session is no session when no front is configured: the line names the project and holds no role", free == {"home-lone-main": None, "home-lead-main": None, "home-lead-builder": "back", "home-golf-main": "back"}, free)
cfg.CFG["front"]["agent"] = configured
FR = anchors.file_roles()
check("a lone name-line session is no session while a front is configured either", "home-lone-main" not in FR and "home-lead-main" not in FR, (FR.get("home-lone-main"), FR.get("home-lead-main")))
check("…a background agent stays back, the configured front stays front, and no session of those projects is listed as front",
      FR["home-lead-builder"]["role"] == "back" and FR[CHIEF]["role"] == "front" and FR[SOLO]["role"] == "back" and not [n for n, r in FR.items() if r["role"] == "front" and r["project"] in ("projects/lone", "projects/lead")], FR)

# ---- the configured front is accepted as an item's contact in any project
r = mk(subject="[home] aaron on a project with its own fronts", project="projects/delta", contact=CHIEF)
check("the configured front can be named as the contact of an item of a project that lists its own front agents", r.startswith("created") and who(r.split()[1]) == CHIEF, r)
r = mk(subject="[home] its own front", project="projects/delta", contact=MAIN)
check("…and the project's own front agent still can", r.startswith("created") and who(r.split()[1]) == MAIN, r)
for what, name in (("a background agent of the project", BUILD), ("a session no page lists", "home-nobody-here"), ("the person himself", OWNER)):
    e = refused(lambda: mk(subject="[home] refused", project="projects/delta", contact=name))
    check(f"{what} is still refused as a contact", e is not None and "not a front agent" in str(e) and CHIEF in str(e), e)
cfg.CFG["front"]["agent"] = ""
e = refused(lambda: mk(subject="[home] refused", project="projects/delta", contact=CHIEF))
check("with no front configured, a front agent of another project is refused as before, and the refusal names none configured", e is not None and "not a front agent" in str(e) and "configured" not in str(e), e)
cfg.CFG["front"]["agent"] = CHIEF

# ---- a contact that turns background moves as a retire moves it: to the project's other front, else the configured front
DUO, DM, DS, DB = "projects/duo", "home-duo-main", "home-duo-side", "home-duo-builder"
(T / f"brain/{DUO}.md").parent.mkdir(parents=True, exist_ok=True)
(T / f"brain/{DUO}.md").write_text(f"---\ntype: project\ntitle: Duo\nagents:\n  {DM}: talks to the owner\n  {DS}: answers at the side desk\n  background:\n    {DB}: builds duo\nstatus: active\n---\n\n# x\n", encoding="utf-8")
pages.cmd_registry(quiet=True)
clear()
put(20, project=DUO, contact=DM, owner=DB); put(21, project=DUO, contact=DS, owner=DB); put(22, project=DUO, contact=CHIEF, owner=DB); put(23, "completed", project=DUO, contact=DM, owner=DB)
check("before: the contacts read as stored", (who(20), who(21), who(22)) == (DM, DS, CHIEF), (who(20), who(21), who(22)))
pv.agent_background(DUO, DM, io=IO, by="cli"); pages.cmd_registry(quiet=True)
check("a front turned background reads at once as the project's other front agent", contacts._contact_of(rd(20)["metadata"]) == DS, contacts._contact_of(rd(20)["metadata"]))
s, d = contacts._contact_after_agent((200, {"result": "background"}), "background", DM)
check("the pass after a front turned background moves its open items' contacts to the project's other front, names them, and leaves a closed item and another contact",
      s == 200 and d.get("contact_moved") == ["a20"] and who(20) == DS and who(21) == DS and who(22) == CHIEF and who(23) == DM, (d, [who(g) for g in (20, 21, 22, 23)]))
pv.agent_background(DUO, DS, io=IO, by="cli"); pages.cmd_registry(quiet=True)
check("with no front agent left the contact reads as the configured front, not the project's background agent", not anchors.has_front(DUO) and contacts._contact_of(rd(20)["metadata"]) == CHIEF and anchors.contact_main(DUO) == CHIEF, anchors.contact_main(DUO))
s, d = contacts._contact_after_agent((200, {"result": "background"}), "background", DS)
check("…and the pass moves the contact there", d.get("contact_moved") == ["a20", "a21"] and who(20) == CHIEF and who(21) == CHIEF, (d, who(20), who(21)))
s, d = contacts._contact_after_agent((200, {"result": "background"}), "background", CHIEF)
check("a pass for a session that is still a front agent moves nothing", s == 200 and "contact_moved" not in d and who(22) == CHIEF, d)

# ---- the board's `back` field set and `[front] agent` an agent of another board: no page and no roster entry here names it, the session registry knows it, so it is the front of a project with none
from stackshot.audit import page_agents
FAR, GONE = "far-desk", "far-old-desk"
reg_file = T / "fleet/a/session-registry.json"
reg_file.write_text(json.dumps({"schema": 1, "machine": "a", "written": "2026-01-01T00:00:00Z", "sessions": {
    f"00000000-0000-4000-9000-00000000000{i}": {"id": f"00000000-0000-4000-9000-00000000000{i}", "name": n, "aliases": [], "state": st_, "created": "2026-01-01T00:00:00Z", "transcripts": []}
    for i, (n, st_) in enumerate(((FAR, "live"), (GONE, "retired")), 1)}}))
was_links = cfg.CFG["client"].get("session_links"); cfg.CFG["client"]["session_links"] = str(T / "fleet"); sr.reset()
was_front = dict(cfg.CFG.get("front") or {})
def void(n, name, back=SOLOB):
    _door.front({**was_front, "agent": name, **({"back": back} if back else {})})
    flagged = [f for f in page_agents.scan(anchors.registry(), ({FAR, *(n for e in anchors.registry().values() for n in (e.get("agents") or {}))}, set()))["findings"] if f["line"] == "configured front"]
    return ask(f"far{n}", "projects/void"), opened(f"far{n}", "projects/void"), flagged
try:
    for n, (label, name, back) in enumerate((("without `back`", FAR, ""), ("a misspelled name", "far-dsk", SOLOB), ("a retired session", GONE, SOLOB), ("a background agent of this board", SOLOB, SOLO)), 1):
        q, o, flagged = void(n, name, back)
        if back:      # the board's `back` field is set: a project that lists no agent falls back to that agent, which keeps what is filed on it
            check(f"{label}: a question and item-open on a project that lists no agent go to the board's back agent, and the audit flags the name", q[0] == 200 and o[0] == 200 and who(q[1]["item"], "owner") == back and who(o[1]["item"], "owner") == back and len(flagged) == 1, (q, o, flagged))
        else:
            check(f"{label}: a question and item-open on a project with no front and no lead stay refused, and the audit flags the name", q[0] == 409 and o[0] == 409 and len(flagged) == 1, (q, o, flagged))
    q, o, flagged = void(9, FAR)
    check("another board's agent as the configured front: a question is filed under it", q[0] == 200 and who(q[1]["item"], "owner") == FAR, q)
    check("…so is item-open: it is filed under it, and the `back` session moves it, since the door refuses the front as mover", o[0] == 200 and o[1]["fallback"] and who(o[1]["item"], "owner") == FAR
          and who(o[1]["item"], "mover") == SOLOB and f"{SOLOB}: mow it" in json.dumps(rd(o[1]["item"])), (o, rd(o[1]["item"]) if o[0] == 200 else ""))
    _door.front({**was_front, "agent": CHIEF, "back": MAIN})
    o = opened("page-front", "projects/void")
    check("a front agent a page lists, with `back` set: the same item-open is filed and the back session moves it", o[0] == 200 and who(o[1]["item"], "owner") == CHIEF and who(o[1]["item"], "mover") == MAIN, o)
    _door.front({**was_front, "agent": CHIEF})
    o = opened("no-back", "projects/void")
    check("…without `back` the front agent moves it, as before", o[0] == 200 and who(o[1]["item"], "owner") == CHIEF and who(o[1]["item"], "mover") == CHIEF, o)
    _door.front({**was_front, "agent": FAR, "back": SOLOB})
    check("…it is the contact, and the audit makes no finding", anchors.contact_main("projects/void") == FAR and not flagged, (anchors.contact_main("projects/void"), flagged))
finally:
    _door.front(was_front); cfg.CFG["client"]["session_links"] = was_links; reg_file.unlink(); sr.reset()

print(f"{len(ran) - len(fails)}/{len(ran)} checks passed")
sys.stdout.flush()
os._exit(1 if fails else 0)
