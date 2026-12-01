"""Scenario tests for the retired inputs of update and create, in two parts that each run in a process of their own (the second part was the suite retire_ranks): the seven old state inputs, and the rank. Both build the same instance and the second adds a third background agent that the registry does not know.

Part `retired_inputs`:

Scenario test for the retired item-state inputs of update and create (state, clear_state, party, chase, end, proof, chase_note) — fixture data, no live store, no network, no server socket.

An item stores alive or waiting directly now (the item model), so no call sets or clears one of the seven old state words or writes a field a state carried. Covers:

  1  module            retired_inputs: what counts as passed (an empty, false or null value does not), one refusal naming what to pass instead for each input, the state's own word answered by what it said
  2  refused           update and create through the MCP layer: each retired input is refused with that message, several at once in one message, next to otherwise valid arguments, and nothing is written
  3  empty_ok          a client that fills every parameter with its default (state "", clear_state false, chase_note "") is no call to refuse: the write goes through
  4  gone_from_tools   the tools' signatures and schemas list none of the seven, the descriptions teach none of them as an input, and supplies and step are still listed
  5  step_supplies     update(step=...) stores his step (the your-step state) and update(supplies=...) with after the blocked one, each refused without what it needs; a close drops them
  6  stored_stays      an item that stores an old state word, party, chase, end or proof keeps them through an unrelated write; get and the board read the same before and after
  7  unseated_dropped  a write that leaves an item unable to stand in its stored state drops the word with a note (no call can clear one), and keeps party, chase, end and proof
  8  routes            POST /client/state answers 400 with the refusal and writes nothing; client.py post state prints it and exits 1 without contacting the server
  9  no_chase          watchers.add_chase and states.hint are gone; a stored chase still counts (watchers.chased_out)

Part `retire_ranks` (formerly the suite retire_ranks):

Scenario test for the retirement of ranks (the per-builder work order) — fixture data, no live store, no network, no server socket.

A rank is only a work order, never a wait: a builder starts every
item handed to it at its next turn, and releases go out in merge-queue order. Covers:

  * update(rank=N) and update(clear_rank=true) are refused with a short reason (never silently ignored) and nothing is written; state=queued is refused too, as a retired input of update (through the MCP layer; the part retired_inputs covers the others); the tool
    schema still lists the two parameters, with no text of their own; create takes no rank; POST /client/rank is gone;
  * get, brief, the client items read and the board's pages (item page, board.md, session-start brief) show no rank and no queue block, also for an item that
    still stores one;
  * an item stored with a rank and the state queued loads cleanly (as doing, an agent wait on the 3-hour rule), and the start-time cleanup clears both once: open
    items only, a History line for each, every clock (updated, state_updated, confirmed) unchanged, a second run changes nothing, a closed item is untouched.
    (That the stall ladder no longer skips such an item is checked in the stall suite.)

    tests/run-suite retired_inputs       -> exit 0 / 1"""
import asyncio, contextlib, datetime, hashlib, importlib.util, io, json, logging, os, pathlib, re, shutil, subprocess, sys, tempfile, time

SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _scratch, _instance
_made = []      # the scratch folder of the part this process runs, removed in the finally of _run_part (and by _scratch at exit, whatever ends the process)
NAMES = ("home-owner", "home-stew", "team-back", "home-front", "home-other")
DAY = 86400.0
DESC = "- A thing\n- It lives here\n- Done when done"


def _setup(prefix, *, gone=False, dirs=()):
    """The part's scratch folder with its instance (every path inside it, the fixtures' timezone and prefixes, transcripts inside the folder, the marks switch off), RULES.md, the environment the server reads, the fleet,
    the project page and the registry. gone: a third background agent, home-gone, that the registry does not know; dirs: folders to make besides the usual ones. Returns (tmp, T, U, now0)."""
    tmp = _scratch.mkdtemp(prefix=prefix); T = pathlib.Path(tmp); _made.append(tmp)
    toml = _instance.apply(_instance.base_toml())
    toml = toml.replace('session_links = "~/.local/state/salamander/fleet"', 'session_links = ""', 1); assert 'session_links = ""' in toml
    for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"),
                     ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"), ("project_touch", f"{tmp}/touch"), ("rules", f"{tmp}/RULES.md"), ("timezone", "Asia/Dubai")):
        toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
    toml, n = re.subn(r'(?m)^prefixes = .*$', 'prefixes = ["[work] ", "[home] "]', toml); assert n == 1
    toml, n = re.subn(r'(?m)^transcripts = .*$', f'transcripts = ["{tmp}/no-such-root", "{tmp}/transcripts"]', toml); assert n == 1   # never the host's transcripts
    toml, n = re.subn(r"(?m)^require_marks = true", "require_marks = false", toml); assert n == 1   # its writes replace next wholesale; the checklist has its own suite: checklist
    (T / "stackshot.toml").write_text(toml, encoding="utf-8")
    (T / "RULES.md").write_text("# rules\n\n" + "- a rule the connector serves, long enough to count as a rulebook.\n" * 20, encoding="utf-8")
    os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off", STACKSHOT_FLEET_DIR=f"{tmp}/fleet"); os.environ.pop("STACKSHOT_URL", None)
    for d in ("store/a", "store/g", "fleet/a", "state/anchor-hub", "brain/projects", "transcripts/-home-x", *dirs): (T / d).mkdir(parents=True)
    names = NAMES + (("home-gone",) if gone else ())
    U = {n: f"00000000-0000-4000-8000-00000000000{i}" for i, n in enumerate(names, 1)}
    now0 = time.time()
    agents = {"home-front": "the front", "team-back": "the back", "home-other": "the other"}; back = {"team-back": "the back", "home-other": "the other"}
    if gone: agents["home-gone"] = back["home-gone"] = "the third"
    (T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "testbox", "claude": "1.0.0"}))
    (T / "fleet/a/sessions.json").write_text(json.dumps({u: {"name": n, "machine": "a"} for n, u in U.items()}))
    (T / "store/projects.json").write_text(json.dumps({"pages": {"projects/alpha": {"title": "Alpha", "name": "Alpha", "org": "home", "tags": [], "type": "project",
                                                                                    "session": "home-stew", "status": "active", "board": [], "board_open": 0,
                                                                                    "agents": agents, "back_agents": back}}}))
    (T / "brain/projects/alpha.md").write_text("---\ntitle: Alpha\ndisplay-name: home-stew\nagents:\n  home-front: the front\n  background:\n    team-back: the back\n    home-other: the other\n"
                                               + ("    home-gone: the third\n" if gone else "") + "---\n\n# Alpha\n")
    (T / "store/next-id").write_text("900"); (T / "store/anchors.json").write_text("{}")
    return tmp, T, U, now0


def _checker():
    fails = []; ran = []
    def check(name, cond, got=None):
        ran.append(name)
        if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:900]}" if got is not None else ""))
    return check, fails, ran


# ================================================================ part retired_inputs
def part_retired_inputs():
    tmp, T, U, now0 = _setup("retiredin-", dirs=("secrets",))
    check, fails, ran = _checker()
    ZONE_HOURS = 4      # the instance timezone pinned above (Asia/Dubai, UTC+4, no DST)
    def item(i, owner=None, status="open", su=None, letter="a", subject=None, desc=None, **meta):
        su = now0 - 10 * DAY if su is None else su
        (T / f"store/{letter}/{i}.json").write_text(json.dumps({"id": str(i), "subject": subject or f"[home] item {i}", "description": desc or DESC, "status": status,
                                                                  "updated": su, "state_updated": su, "confirmed": su,
                                                                  "metadata": {"owner": owner or U["home-front"], "project": "projects/alpha", "next": "team-back: do the thing", **meta}}))
    def rd(i, letter="a"): return json.loads((T / f"store/{letter}/{i}.json").read_text())
    def mt(i): return rd(i)["metadata"]
    def raw(i): return (T / f"store/a/{i}.json").read_bytes()
    sys.path.insert(0, STACK); logging.disable(logging.INFO)
    from stackshot.web import server; from stackshot.web.tools import anchors as _wt_anchors; from stackshot.web.tools import route as _wt_route; from stackshot.core import retired_inputs as RI; from stackshot.model import states; from stackshot.waits import watchers; from stackshot.fleet import client as _client
    from stackshot.web.tools import get as _get_tool
    from stackshot.service import client_reads as client_reads_svc
    from stackshot.core import instance as _core_instance
    from stackshot.core import members as _own_members
    from stackshot.web import publish as _web_publish
    from stackshot.web import page_debts as _web_page_debts
    from stackshot.web.tools import create as _wt_create
    from stackshot.web.tools import update as _wt_update
    from stackshot.service import telling
    _web_publish._publish = _wt_anchors._publish = _wt_route._publish = lambda: None
    _web_page_debts._owing_note = lambda debtor: ""
    telling.tell_woken = lambda gid, owner, note, tag="wake": None
    (T / "state/waiting.json").write_text(json.dumps({"baseline": now0 - 100 * DAY, "seen": {}, "reported": []}))
    BACK, OTHER = "team-back", "home-other"
    day = lambda n: time.strftime("%Y-%m-%d", time.gmtime(now0 + n * DAY + ZONE_HOURS * 3600))
    OWN = _own_members.first_name()

    from fastmcp import Client
    async def _call(name, args):
        async with Client(server.mcp) as c:
            r = await c.session.call_tool(name, args)
            return bool(r.is_error), "".join(getattr(x, "text", "") for x in r.content)
    def call(name, **args): return asyncio.run(_call(name, args))
    def upd(i, **kw): return call("update", item_id=f"a{i}", sender="home-front", **kw)
    def refused(name, res, *want):
        err, text = res
        check(name, err and "Refused" in text and all(w in text for w in want), text)

    # ================================================================ 1 module
    check("module: an empty, false or null value is not passed", RI.passed({"state": "", "clear_state": False, "chase": None, "party": "  ", "proof": [], "end": {}}) == [], RI.passed({"state": ""}))
    check("module: a value is passed, in the refusal's order", RI.passed({"proof": "x", "state": "doing", "clear_state": True, "end": "2030-01-01"}) == ["state", "clear_state", "end", "proof"], RI.passed({"proof": "x", "state": "doing"}))
    check("module: not a dict is nothing to refuse", RI.passed(None) == [] and RI.refusal("x") == "" and RI.refusal({"next": "a"}) == "", None)
    WORD = {"doing": "mover=", "your-call": "needs=[\"decision\"]", "your-step": "step=", "outside": "wait_kind=\"relay\"", "blocked": "after=[", "parked": "wait_kind=\"time\"", "verifying": "wait_basis=", "queued": "mover=<the builder>", "none": "clear_wait=true", "waiting": "after=[\"<board name>#N\"], until=\"YYYY-MM-DD\""}
    for w, want in WORD.items():
        msg = RI.refusal({"state": w}, OWN)
        check(f"module: state={w} names its replacement ({want})", msg.startswith("Refused: state is a retired input") and want in msg and "Nothing was written" in msg, msg)
    wmsg = RI.refusal({"state": " Waiting "}, OWN)
    check("module: state=waiting (any case) is answered with the three exact forms of a wait, in one line", "state=waiting: waiting is stored from what the item waits on" in wmsg and "wait_kind=\"time\", wait_basis=\"<what the date is> YYYY-MM-DD\"" in wmsg
          and "wait_kind=\"relay\", wait_event=\"<who or what>\", until=\"YYYY-MM-DD\", mover=\"<who takes it then>\"" in wmsg and "\n" not in wmsg, wmsg)
    check("module: …the wait on another item says it holds only within 7 days of the item's last move, then needs wait_basis or the owner's words", "only within 7 days of the item's last move; later it needs wait_basis or " + OWN + "'s words" in wmsg, wmsg)
    check("module: …and the word an item has no state for still gets the generic answer", "alive or waiting is stored directly" in RI.refusal({"state": "sleeping"}, OWN), RI.refusal({"state": "sleeping"}, OWN))
    for f in ("clear_state", "chase", "chase_note", "party", "end", "proof"):
        msg = RI.refusal({f: "x" if f != "clear_state" else True}, OWN)
        check(f"module: {f} is named and answered", f.split("_")[0] in msg.split(":")[1] and "Instead:" in msg, msg)
    many = RI.refusal({"state": "outside", "party": "Acme", "chase": "2030-01-01"}, OWN)
    check("module: several inputs are one message listing each", many.startswith("Refused: state, chase, party are retired inputs") or "retired inputs" in many and many.count("\n") == 0, many)
    check("module: {owner} in a replacement is the instance's owner, never a placeholder", "{owner}" not in RI.refusal({"state": "your-step"}, OWN) and OWN in RI.refusal({"state": "your-step"}, OWN), RI.refusal({"state": "your-step"}, OWN))

    # ================================================================ 2 refused
    item(1, needs=[BACK], mover=BACK)
    item(2, needs=[BACK], mover=BACK)
    b1 = raw(1)
    CASES = (("state", {"state": "doing"}), ("state your-call", {"state": "your-call", "needs": ["decision"], "ask": "Decide: x · Recommend: y · Stakes: z · By: now"}),
             ("clear_state", {"clear_state": True}), ("chase", {"chase": day(3)}), ("chase_note", {"chase_note": "asked again"}), ("party", {"party": "Acme"}),
             ("end", {"end": day(3)}), ("proof", {"proof": "the dashboard is green"}))
    for name, args in CASES:
        res = upd(1, **args)
        keys = [k for k in args if k in RI.RETIRED]
        refused(f"update: {name} is refused as retired, naming {keys[0]}", res, "retired input", keys[0], "Instead:")
    check("update: …none of the refusals wrote anything", raw(1) == b1, None)
    refused("update: several retired inputs are one refusal", upd(1, state="outside", party="Acme", chase=day(3)), "state, chase, party are retired inputs")
    refused("update: …also next to arguments that would be fine alone", upd(1, priority="p2", next="team-back: carry on", state="doing"), "retired input", "state")
    check("update: …and the priority and next were not written either", raw(1) == b1, None)
    refused("update: a refusal names where the item model is", upd(1, state="parked"), "docs/design", "wait_kind=\"time\"")
    err, text = call("create", subject="[home] new thing", description=DESC, project="projects/alpha", sender="home-front", mover=BACK, next="team-back: go", state="doing")
    refused("create: state is refused the same way", (err, text), "retired input", "state")
    check("create: …and nothing was made", not (T / "store/a/900.json").exists() and not any(p.name not in ("1.json", "2.json") for p in (T / "store/a").iterdir()), sorted(p.name for p in (T / "store/a").iterdir()))

    # ================================================================ 3 empty_ok
    err, text = upd(2, priority="p2", state="", clear_state=False, chase_note="", party="", chase="", end="", proof="")
    check("empty_ok: a call that sends every retired input empty goes through", not err and mt(2).get("priority") in ("p2", None) and "etired" not in text, text)
    check("empty_ok: …and is stored without a state word", "state" not in mt(2), mt(2))

    # ================================================================ 4 gone_from_tools
    import inspect
    fn = lambda t: getattr(t, "fn", t)
    GONE = RI.RETIRED
    for tool in (_wt_update.stackshot_update, _wt_create.stackshot_create):
        params = inspect.signature(fn(tool)).parameters
        check(f"gone: {fn(tool).__name__} takes none of the retired inputs", not [k for k in GONE if k in params], [k for k in GONE if k in params])
    from stackshot.service import update as _upd_svc
    params = inspect.signature(_upd_svc.update_unlocked).parameters
    check("gone: the update's own update_unlocked (service/update.py) takes none", not [k for k in GONE if k in params], [k for k in GONE if k in params])
    check("gone: supplies and step stay", "supplies" in inspect.signature(fn(_wt_update.stackshot_update)).parameters and "step" in inspect.signature(fn(_wt_update.stackshot_update)).parameters, None)
    async def schemas():
        async with Client(server.mcp) as c:
            return {t.name: t for t in await c.list_tools()}
    tools = asyncio.run(schemas())
    for name in ("update", "create"):
        props = tools[name].input_schema["properties"]
        check(f"gone: {name}'s schema lists none of the seven", not [k for k in GONE if k in props], [k for k in GONE if k in props])
    check("gone: …and update's schema keeps supplies and step", "supplies" in tools["update"].input_schema["properties"] and "step" in tools["update"].input_schema["properties"], None)
    for name in ("update", "create", "get", "brief", "complete"):
        d = tools[name].description
        bad = re.findall(r"(?:state=(?:doing|your-call|your-step|outside|blocked|parked|verifying|<one)|clear_state=true|chase_note=<|party=<|chase=YYYY|proof=<|end=YYYY)", d)
        check(f"gone: the {name} description teaches none of them as an input", not bad, bad)

    # ================================================================ 5 step_supplies
    item(10, needs=[BACK], mover=BACK, next="team-back: build it")
    err, text = upd(10, step="Click the link and say done", mover=OWN, next=f"{OWN}: click the link")
    check("step: update(step=…) with his mover and a step line is stored as his step", not err and mt(10).get("step") == "Click the link and say done" and mt(10).get("state") == "your-step", (text, mt(10)))
    err, text = upd(10, step="Click it `rm -rf x` now")
    check("step: a step that carries a command is refused", err and "Refused" in text and "command" in text.lower(), text)
    item(11, needs=[BACK], mover=BACK, next="team-back: wait for it")
    item(12, needs=[BACK], mover=BACK)
    err, text = upd(11, supplies="the build artifact")
    check("supplies: without an after item it is refused with what to add", err and "Refused" in text and "after" in text, text)
    err, text = upd(11, after=["a12"], supplies="the build artifact", ask_by=day(5))
    check("supplies: with an after item it is stored (the blocked state)", not err and mt(11).get("supplies") == "the build artifact" and mt(11).get("state") == "blocked", (text, mt(11)))
    err, text = upd(10, status="completed", outcome="done", reason="finished", outcome_text="- done")
    check("step: a close drops the stored step and its state", not err and "step" not in mt(10) and "state" not in mt(10), (text, mt(10)))
    check("step: …(supplies the same on a close)", not upd(11, status="completed", outcome="done", reason="finished", outcome_text="- done")[0] and "supplies" not in mt(11) and "state" not in mt(11), mt(11))
    item(13, needs=[BACK], mover=BACK, next="team-back: build it")
    upd(13, step="Click the link and say done", mover=OWN, next=f"{OWN}: click the link")
    err, text = upd(13, step="none")
    check("withdraw: step=\"none\" drops his step and the your-step state, says so, and the mover is no longer him", not err and "step" not in mt(13) and "state" not in mt(13) and "step withdrawn" in text and mt(13).get("mover") != OWN, (text, mt(13)))
    check("withdraw: …and his open step line leaves the checklist", not any(ln.startswith(f"{OWN}:") for ln in str(mt(13).get("next") or "").splitlines()) or "dropped" in json.dumps(mt(13).get("steps")), mt(13))
    err, text = upd(13, step="none")
    check("withdraw: step=\"none\" on an item that stores no step goes through, changes nothing and says so in one line", not err and "(fixed for you: step=\"none\" changed nothing: this item stores no step" in text and "send it again" not in text, text)
    refused("withdraw: step=\"none\" with supplies is refused (one of them)", upd(13, step="none", supplies="x", after=["a12"]), "pass one of them")
    item(14, state="doing", needs=[BACK], mover=BACK)
    err, text = upd(14, after=["a12"], supplies="the build artifact", ask_by=day(5))
    check("supplies: on an item stored in doing it swaps the item to blocked", not err and mt(14).get("state") == "blocked" and "doing → blocked" in text, (text, mt(14)))
    item(15, state="verifying", party="Acme", chase=day(3), chases=[{"at": 1, "by": "x", "note": "a"}], end=day(4), proof="the dashboard is green", wake=day(4), wait_basis="the check ends " + day(4))
    err, text = upd(15, status="completed", outcome="done", reason="finished", outcome_text="- done")
    check("close: a close drops party, chase, chases, end, proof and the state word", not err and not any(k in mt(15) for k in ("party", "chase", "chases", "end", "proof", "state")), (text, mt(15)))

    # ================================================================ 6 stored_stays
    item(20, needs=[BACK, "external"], mover=BACK, state="outside", party="Acme legal", chase=day(4), next="team-back: wait for Acme")
    item(21, needs=[BACK], mover=BACK, state="verifying", proof="the dashboard is green", end=day(6), next="team-back: watch it")
    item(22, needs=[BACK], mover=BACK, state="doing", next="team-back: build it")
    item(23, needs=[BACK], mover=BACK, party="CI", chase=day(2), next="team-back: watch the PR")
    before = {i: (_get_tool._fmt({**rd(i), "gid": f"a{i}"}), client_reads_svc._item_list({**rd(i), "gid": f"a{i}"})) for i in (20, 21, 22, 23)}
    for i in (20, 21, 22, 23):
        m0 = dict(mt(i))
        err, text = upd(i, priority="p2")
        m1 = mt(i)
        keep = {k: m0[k] for k in ("state", "party", "chase", "end", "proof") if k in m0}
        check(f"stored: a{i} keeps {sorted(keep) or 'its fields'} through a priority write", not err and all(m1.get(k) == v for k, v in keep.items()), (text, {k: m1.get(k) for k in keep}))
        after = (_get_tool._fmt({**rd(i), "gid": f"a{i}"}), client_reads_svc._item_list({**rd(i), "gid": f"a{i}"}))
        pick = lambda t: [l for l in t.splitlines() if re.match(r"(model|state|wait|party|chase|mover|needs)", l)]
        check(f"stored: a{i} reads the same in get and the list after the write", pick(before[i][0]) == pick(after[0]) and before[i][1] == after[1], (pick(before[i][0]), pick(after[0])))
    check("stored: the readers still take the fields (a stored outside item reads as a wait on the party)", states.stored({**rd(20)}) == "outside" and "Acme legal" in _get_tool._fmt({**rd(20), "gid": "a20"}), None)

    # ================================================================ 7 unseated_dropped
    err, text = upd(22, clear_needs=True, mover=OTHER, next=f"{OTHER}: take over")
    check("unseated: a write that leaves a stored doing item with no session in needs drops the word and says so", not err and "state" not in mt(22) and "stored state doing dropped" in text, (text, mt(22)))
    err, text = upd(21, clear_needs=True, mover=OTHER, next=f"{OTHER}: take over")
    m = mt(21)
    check("unseated: …a stored verifying item loses the word too, but keeps its proof and end (the readers take them)", not err and "state" not in m and m.get("proof") == "the dashboard is green" and m.get("end") == day(6), (text[:80], m))
    item(24, needs=[BACK], mover=BACK, state="doing", next="team-back: build it")
    err, text = upd(24, priority="p3")
    check("unseated: a write that touches nothing the state stands on leaves it", not err and mt(24).get("state") == "doing", (text, mt(24)))

    # ================================================================ 8 routes
    from starlette.testclient import TestClient
    tok = open(_client.mint("home-test")).read().strip()
    item(30, needs=[BACK], mover=BACK)
    b30 = raw(30)
    with TestClient(server.mcp.http_app()) as c:
        r = c.post("/client/state", json={"sender": "home-test", "item": "a30", "state": "doing"}, headers={"Authorization": "Bearer " + tok})
        check("route: POST /client/state answers 400 with the refusal and the way out", r.status_code == 400 and "retired" in r.text and "mover=" in r.text, (r.status_code, r.text[:300]))
        r = c.post("/client/state", json={"sender": "home-test", "item": "a30", "clear_state": True}, headers={"Authorization": "Bearer " + tok})
        check("route: …clear_state and park_wake the same", r.status_code == 400 and "retired" in r.text, (r.status_code, r.text[:200]))
    check("route: …nothing was written", raw(30) == b30, None)
    err_buf = io.StringIO()
    with contextlib.redirect_stderr(err_buf):
        rc = _client.state_set(["--item", "board#30", "--state", "doing", "--sender", "home-test"])
    check("route: client.py post state prints the refusal, exits 1 and reached no server", rc == 1 and "retired" in err_buf.getvalue() and "update" in err_buf.getvalue(), err_buf.getvalue())
    check("route: …and its usage text no longer lists --state", "--state <doing" not in _client._usage_text() if hasattr(_client, "_usage_text") else "--state <doing" not in (_client.__doc__ or ""), None)

    # ================================================================ 9 no_chase
    check("no_chase: watchers.add_chase and states.hint are gone", not hasattr(watchers, "add_chase") and not hasattr(states, "hint"), None)
    check("no_chase: a chase an older write stored still counts (two of them, on a relay wait)", watchers.chased_out({"wait_kind": "relay", "chases": [{"at": 1, "by": "x", "note": "a"}, {"at": 2, "by": "x", "note": "b"}]})
          and not watchers.chased_out({"wait_kind": "relay", "chases": [{"at": 1, "by": "x", "note": "a"}]}), None)

    # ---- a fix the server made through the real tool path, and the writer's next write on the item undoing it: logged as a bounce-back (call_log.bounces), counted beside the fix
    item(41)
    long_desc = "- Goal: " + "a" * 55 + ". " + "b" * 60 + "."
    err, text = upd(41, description=long_desc)
    check("bounce: a description bullet over the limit is split, the write goes through, one line says so", not err and "description bullet over 120 characters was split" in text and "send it again" not in text, text)
    check("bounce: …stored as two bullets", rd(41)["description"] == "- Goal: " + "a" * 55 + ".\n- " + "b" * 60 + ".", rd(41)["description"])
    err, text = upd(41, description=long_desc)
    calls_rows = [json.loads(l) for p_ in sorted((T / "state/calls").glob("*.jsonl")) for l in p_.read_text(encoding="utf-8").splitlines() if l.strip()]
    check("resend: the same long description sent again is no new fix and no bounce-back: no reply line, one fix row of that kind, no bounce row, one History line, the text as stored",
          not err and "fixed for you" not in text and [r.get("fix") for r in calls_rows].count(["description-bullet"]) == 1 and not [r for r in calls_rows if r.get("bounce")]
          and len([x for x in ((rd(41).get("metadata") or {}).get("stall") or {}).get("log") or [] if "split by the server" in str(x.get("text"))]) == 1, (text, calls_rows[-3:]))
    err, text = upd(41, description="- Goal: something else entirely")
    calls_rows = [json.loads(l) for p_ in sorted((T / "state/calls").glob("*.jsonl")) for l in p_.read_text(encoding="utf-8").splitlines() if l.strip()]
    check("bounce: the same writer rewriting that description on that item is logged as a bounce-back of description-bullet, the fix before it as a fix of that kind, and the reply carries no extra line",
          not err and "fixed for you" not in text and ["description-bullet"] in [r.get("fix") for r in calls_rows] and [r.get("bounce") for r in calls_rows if r.get("bounce")] == [["description-bullet"]], (text, calls_rows[-3:]))

    return ran, fails


# ================================================================ part retire_ranks
def part_retire_ranks():
    tmp, T, U, now0 = _setup("retiretest-", gone=True)
    check, fails, ran = _checker()
    def item(i, owner=None, status="open", su=None, letter="a", subject=None, desc=None, **meta):
        su = now0 - 10 * DAY if su is None else su
        (T / f"store/{letter}/{i}.json").write_text(json.dumps({"id": str(i), "subject": subject or f"[home] item {i}", "description": desc or DESC, "status": status,
                                                                  "updated": su, "state_updated": su, "confirmed": su,
                                                                  "metadata": {"owner": owner or U["home-front"], "project": "projects/alpha", "next": "do the thing", **meta}}))
    def rd(i, letter="a"): return json.loads((T / f"store/{letter}/{i}.json").read_text())
    sys.path.insert(0, STACK); logging.disable(logging.INFO)
    from stackshot.web import server; from stackshot.web.tools import anchors as _wt_anchors; from stackshot.web.tools import route as _wt_route; from stackshot.waits import waiting as W; from stackshot.web import render; from stackshot.github import ghsync
    from stackshot.web.tools import get as _get_tool
    from stackshot.service import client_reads as client_reads_svc
    from stackshot.service import migrations as migsvc
    from stackshot.model import holders as _holders
    from stackshot.service import item_read as _item_read
    from stackshot.service import update as _update_svc
    from stackshot.model import states as _states
    from stackshot.web import publish as _web_publish
    from stackshot.web import page_debts as _web_page_debts
    from stackshot.web.tools import brief as _wt_brief
    from stackshot.web.tools import create as _wt_create
    from stackshot.web.tools import update as _wt_update
    from stackshot.service import telling
    _web_publish._publish = _wt_anchors._publish = _wt_route._publish = lambda: None
    _web_page_debts._owing_note = lambda debtor: ""
    telling.tell_woken = lambda gid, owner, note, tag="wake": None
    ST = T / "state/waiting.json"
    ST.parent.mkdir(parents=True, exist_ok=True); ST.write_text(json.dumps({"baseline": now0 - 100 * DAY, "seen": {}, "reported": []}))
    ZONE_OFFSET = 4 * 3600      # the pinned instance timezone, Asia/Dubai: UTC+4, no DST
    day = lambda n: time.strftime("%Y-%m-%d", time.gmtime(now0 + n * DAY + ZONE_OFFSET))
    BACK, OTHER, GONE = "team-back", "home-other", "home-gone"      # as the update path stores a name the registry does not know
    UB, UO = U["team-back"], U["home-other"]
    def upd(i, **kw):
        return _update_svc._update(f"a{i}", sender="home-front", **kw)


    def refused(name, f, *want):
        try:
            out = f(); check(name, False, out)
        except Exception as e:
            check(name, all(w in str(e) for w in want), str(e))
    git = lambda *a: subprocess.run(["git", "-C", f"{tmp}/store", "-c", "user.name=t", "-c", "user.email=t@example.invalid", *a], check=True, capture_output=True)
    def snapshot():
        """Commit the store as it is now: the next version of every item, which the History is derived from."""
        git("add", "-A"); git("commit", "-q", "--allow-empty", "-m", "v")
    plain = lambda t: re.sub(r"<[^>]+>", " ", t)

    # ================================================================ the stored shapes before the cleanup
    item(1, needs=[BACK], su=now0 - 3 * DAY, rank=2, state="queued", subject="[home] old fields, both")
    item(2, needs=[BACK], su=now0 - 3 * DAY, rank=1, subject="[home] old fields B")
    item(3, needs=[OTHER], su=now0 - 3 * DAY, state="queued", subject="[home] old fields C")
    item(4, needs=[BACK], su=now0 - 3 * DAY, subject="[home] clean item")
    item(5, status="completed", needs=[BACK], su=now0 - 3 * DAY, rank=3, state="queued", outcome="done", subject="[home] closed, keeps its old fields")
    item(6, needs=[BACK], su=now0 - 3 * DAY, rank=4, state="doing", expected_by=day(1), subject="[home] old fields D")
    git("init", "-q"); snapshot()
    before = {i: rd(i) for i in range(1, 7)}
    orig_bytes = {i: (T / f"store/a/{i}.json").read_bytes() for i in range(1, 7)}

    # ================================================================ loads cleanly
    check("load: a stored queued reads as the state shown (doing), not as an unknown value", _states.stored(rd(1)) == "doing" and _states.stored(rd(3)) == "doing"
          and "queued" not in _states.STATES and _states.LEGACY_STATES == {"queued": "doing"}, _states.LEGACY_STATES)
    check("load: …it is an agent's state: not held, not after anything", _states.of(rd(1))[0] == "doing" and not _holders._is_held(rd(1)) and not _item_read._after_open(rd(1)["metadata"]), _states.of(rd(1)))
    probs = _states.problems(rd(1)["metadata"], _states.stored(rd(1)), datetime.date.today(), check_dates=False)
    check("load: …problems() asks nothing of it about a rank", not any("rank" in p for p in probs), probs)
    g1 = _get_tool._fmt({**rd(1), "gid": "a1"})
    check("load: get of an item that still stores a rank shows no rank line, no queue and no work order", not re.search(r"rank|queue|work order", g1, re.I), g1[-500:])
    check("load: …and no `queued` state", "state: queued" not in g1 and "queued" not in g1, g1[-500:])

    # ================================================================ update refuses rank
    refused("update: rank=2 is refused, saying ranks are retired", lambda: _wt_update.stackshot_update("a4", sender="home-front", rank=2), "Refused", "ranks are retired", "starts every item handed to it")
    refused("update: clear_rank=true is refused the same way", lambda: _wt_update.stackshot_update("a4", sender="home-front", clear_rank=True), "Refused", "ranks are retired")
    refused("update: …also next to arguments that would be fine alone", lambda: _wt_update.stackshot_update("a4", sender="home-front", next="team-back: go", rank=1), "ranks are retired")
    check("update: …none of the refusals wrote anything", rd(4) == before[4] and (T / "store/a/4.json").read_bytes() == orig_bytes[4], rd(4))
    import inspect
    check("update: create takes no rank, and the server's own _update takes none", "rank" not in inspect.signature(_wt_create.stackshot_create.fn if hasattr(_wt_create.stackshot_create, "fn") else _wt_create.stackshot_create).parameters
          and "rank" not in inspect.signature(__import__("stackshot.service.update", fromlist=["update_unlocked"]).update_unlocked).parameters, None)

    async def mcp_checks():
        from fastmcp import Client
        async with Client(server.mcp) as c:
            tools = {t.name: t for t in await c.list_tools()}
            props = tools["update"].input_schema["properties"]
            check("mcp: update still lists rank and clear_rank (so a stale caller is told, not ignored), with no text of their own",
                  "rank" in props and "clear_rank" in props and not props["rank"].get("description") and not props["clear_rank"].get("description"), {k: props.get(k) for k in ("rank", "clear_rank")})
            check("mcp: create lists no rank", "rank" not in tools["create"].input_schema["properties"], None)
            try:
                await c.call_tool("update", {"item_id": "a4", "sender": "home-front", "state": "queued"})
                check("mcp: state=queued is refused as a retired input, naming the builder as the way out (nothing is written)", False)
            except Exception as e:
                check("mcp: state=queued is refused as a retired input, naming the builder as the way out (nothing is written)", all(w in str(e) for w in ("Refused", "state is a retired input", "mover=<the builder>")) and (T / "store/a/4.json").read_bytes() == orig_bytes[4], str(e)[:300])
            check("mcp: no tool text still teaches rank=N as a work order", not any("work order" in (t.description or "") or "rank=N" in (t.description or "") for t in tools.values()), None)
    asyncio.run(mcp_checks())

    from stackshot.fleet import client as _client
    from starlette.testclient import TestClient
    (T / "secrets").mkdir(exist_ok=True)
    tok = open(_client.mint("home-test")).read().strip()
    with TestClient(server.mcp.http_app()) as c:
        r = c.post("/client/rank", json={"sender": "home-test", "item": "a4", "rank": 1}, headers={"Authorization": "Bearer " + tok})
        check("http: POST /client/rank is gone: not a 200, and nothing written", r.status_code in (404, 405) and rd(4) == before[4], (r.status_code, r.text[:120]))

    # ================================================================ reading shows no rank, before and after the cleanup
    from stackshot.web.ui import render as r2
    def reads():
        """Every surface that used to show the rank → {name: text}"""
        out = {}
        out["get"] = "\n".join(_get_tool._fmt({**rd(i), "gid": f"a{i}"}) for i in (1, 2, 3, 4, 6))
        out["brief"] = _wt_brief.stackshot_brief()
        out["client"] = json.dumps(json.loads(client_reads_svc._client_items(UB)[2])["items"]) + json.dumps(json.loads(client_reads_svc._client_items(UO)[2])["items"])
        B_ = r2.Board(str(T / "store"))
        out["page"] = "\n".join(B_.item_html(f"a{i}") for i in (1, 2, 3, 4, 6))
        for tag, mod in (("render.py", render), ("ui/render.py", r2)):
            B_ = mod.Board(str(T / "store"))
            out[tag + " md"] = B_.markdown()
            out[tag + " brief"] = B_.brief()
        return out
    WORDS = re.compile(r"rank(?!s after)|work order|queue of |Builder queues|\bqueued\b(?!\s+for release|-release\b)", re.I)   # the "Queued for release" heading and its section id queued-release are the release queue, not the state
    def seen(txt): return WORDS.findall(plain(txt))
    for name, txt in reads().items():
        check(f"read: {name} shows no rank, work order, builder queue or queued state for items that still store them", not seen(txt), [m.group(0) for m in re.finditer(r".{0,40}(?:rank|queued|work order).{0,40}", plain(txt), re.I)][:3])
    cl = json.loads(client_reads_svc._client_items(UB)[2])["items"]
    check("read: the client items carry no rank key", cl and all("rank" not in x for x in cl), cl[:1])
    check("read: render keeps no rank helpers", not any(hasattr(render, n) or hasattr(r2, n) for n in ("rank_of", "builder_of", "queue_key", "queues", "rank_words", "rank_badge")) and not hasattr(server, "_rank_queues"), None)

    # ================================================================ the cleanup
    dry = migsvc._retire_rank_pass(apply=False)
    check("cleanup: a dry run lists the open items that store a rank or a queued state, in id order, and writes nothing",
          [x["item"] for x in dry] == ["a1", "a2", "a3", "a6"] and [x["rank"] for x in dry] == [2, 1, None, 4] and [x["queued"] for x in dry] == [True, False, True, False]
          and all((T / f"store/a/{i}.json").read_bytes() == orig_bytes[i] for i in range(1, 7)), dry)
    done = migsvc._retire_rank_pass()
    check("cleanup: the pass reports the same four items", [x["item"] for x in done] == ["a1", "a2", "a3", "a6"], done)
    for i in (1, 2, 3, 6):
        m = rd(i)["metadata"]
        keep = lambda d: {k: v for k, v in d.items() if k not in ("rank", "state", "phase")}      # the stored phase apart: every save of an open item writes it
        check(f"cleanup: a{i} lost its rank and its queued state, nothing else", "rank" not in m and m.get("state") != "queued" and keep(m) == keep(before[i]["metadata"]), m)
    check("cleanup: …and no item got an agent_from stamp (nothing reads one any more)", all("agent_from" not in rd(i)["metadata"] for i in range(1, 7)), [(i, rd(i)["metadata"].get("agent_from")) for i in range(1, 7)])
    check("cleanup: …a state doing next to a rank stays doing", rd(6)["metadata"].get("state") == "doing", rd(6)["metadata"])
    check("cleanup: …no clock moved: updated, state_updated and confirmed are as they were", all(rd(i)[k] == before[i][k] for i in (1, 2, 3, 6) for k in ("updated", "state_updated", "confirmed")),
          [(i, rd(i)["updated"], before[i]["updated"]) for i in (1, 2, 3, 6)])
    check("cleanup: …a clean item and a closed one are not written (the closed one keeps its old fields)", all((T / f"store/a/{i}.json").read_bytes() == orig_bytes[i] for i in (4, 5)) and rd(5)["metadata"].get("rank") == 3, rd(5)["metadata"])
    snapshot()
    bytes_after = {i: (T / f"store/a/{i}.json").read_bytes() for i in range(1, 7)}
    again = migsvc._retire_rank_pass()
    check("cleanup: a second run finds nothing and writes nothing (idempotent)", again == [] and all((T / f"store/a/{i}.json").read_bytes() == bytes_after[i] for i in range(1, 7)), again)
    check("cleanup: …no mover was settled and no hand-off ended by it", all(rd(i)["metadata"].get("mover") == before[i]["metadata"].get("mover") and rd(i)["metadata"].get("handoff") == before[i]["metadata"].get("handoff") for i in (1, 2, 3, 6)), None)
    for tag, mod in (("render.py", render), ("ui/render.py", r2)):
        B_ = mod.Board(str(T / "store"))
        log = plain(" ".join(str(x) for x in B_.item_log(next(r for r in B_.rows if r["gid"] == "a1"))[0]))
        check(f"cleanup: {tag} History says the rank was cleared and the state too", "rank cleared (was 2)" in log and "state cleared" in log, log[:400])
        log2 = plain(" ".join(str(x) for x in B_.item_log(next(r for r in B_.rows if r["gid"] == "a2"))[0]))
        check(f"cleanup: …{tag} a rank alone says just the rank", "rank cleared (was 1)" in log2 and "state cleared" not in log2, log2[:300])
    for name, txt in reads().items():
        if "page" in name: continue            # the History on an item page keeps the cleanup's own line ("rank cleared (was N)")
        check(f"after: {name} still shows no rank", not seen(txt), [m.group(0) for m in re.finditer(r".{0,40}(?:rank|queued|work order).{0,40}", plain(txt), re.I)][:3])

    return ran, fails

PARTS = {"retired_inputs": (part_retired_inputs, "retired inputs"), "retire_ranks": (part_retire_ranks, "retire ranks")}


def _run_part(name):
    fn, label = PARTS[name]; code = 1
    try:
        ran, fails = fn()
        print(("ok" if not fails else "FAILED") + f": {label} scenario, {len(ran)} checks" + (f", {len(fails)} failed" if fails else "")); sys.stdout.flush()
        code = 1 if fails else 0
    finally:      # the folder goes whatever happened (a failing check, an exception); _scratch removes it at exit as well
        for d in _made: shutil.rmtree(d, ignore_errors=True)
    os._exit(code)      # as the suites always ended: nothing a thread of the part left behind holds the process


def _run_all():
    total = 0; failed = []
    for name in PARTS:
        r = subprocess.run([sys.executable, os.path.abspath(__file__), "--part", name], capture_output=True, text=True, timeout=1500)
        sys.stdout.write(r.stdout); sys.stdout.flush(); sys.stderr.write(r.stderr); sys.stderr.flush()
        m = re.search(r"^(ok|FAILED): .*? scenario, (\d+) checks", r.stdout, re.M)
        if m: total += int(m.group(2))
        if r.returncode != 0 or not m or m.group(1) != "ok":
            failed.append(name); print(f"FAIL part {name}: exit {r.returncode}, summary {m.group(0) if m else 'missing'}" + (f"\n{r.stderr[-600:]}" if not m else ""))
    print(("ok" if not failed else "FAILED") + f": retired inputs scenario, {total} checks in {len(PARTS)} parts" + (f", failed: {', '.join(failed)}" if failed else ""))
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    if sys.argv[1:2] == ["--part"]: _run_part(sys.argv[2])
    else: _run_all()
