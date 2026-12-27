"""Handing an item on: the hand-off line of a closed item, a project with no builder, the take clock on a peer hand-off and the item a hand-off message files itself.

Each part below was a suite of its own; tests/_parts.py runs each in a child process of its own (a fresh interpreter, scratch folder and config), so no part sees another's state.

    tests/run-suite handover_rules  -> exit 0 / 1"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _parts, _env
import _stored_roles


def part_handoff_closed():
    """Scenario test for the hand-off line of a CLOSED item (waits/handoff.py: closed_words, last_record) — pure: dict fixtures, no store, no config, no network.

A closed item keeps the three times of its last hand-off, shown by get as one line:
  handoff: handed to X at 09:02, taken 09:05, live 10:40

  1  an open item's line is unchanged: handed to X, taken HH:MM | not yet taken (since HH:MM)
  2  a taken hand-off that the close leaves in place shows handed, taken and live
  3  an untaken hand-off the close ends (it moves into the history) shows "not taken", with the same handed and live times
  4  a second hand-off keeps the latest: the closed line names the newest record; the earlier one stays in the history
  5  a reopened item shows the open line again; its next close shows the new live time
  6  an old closed item with no hand-off on record shows nothing, and a record with no close time shows no live part; neither errors
  7  the times are in the instance's timezone (here UTC, passed in)
  8  a later write to a closed item moves the state clock but not the live time (handoff_scenario.py drives the real writes)

    python3 tests/handover_rules_scenario.py        → exit 0 / 1"""
    import datetime as dt, logging, os, sys

    SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
    sys.path.insert(0, STACK); logging.disable(logging.INFO)
    from stackshot.waits import handoff as H

    UTC = dt.timezone.utc
    DAY = dt.datetime(2026, 11, 27, tzinfo=UTC)


    def at(hh, mm):
        return (DAY + dt.timedelta(hours=hh, minutes=mm)).timestamp()


    NOW = at(23, 59)      # the same day as every time above, so the times read HH:MM
    FAILS, RAN = [], []


    def check(name, cond, got=None):
        RAN.append(name)
        if not cond:
            FAILS.append(name)
            print(f"FAIL {name}" + (f": {str(got)[:600]}" if got is not None else ""))


    def line(item):
        return H.words(item, NOW, UTC)


    def closed(status="completed", live=None, state_updated=None, **meta):
        """A closed item as stored: `live` is the close time on its hand-off record; the state clock, unless given, reads the same."""
        it = {"id": "fixture-1", "status": status, "metadata": dict(meta)}
        if live is not None and "handoff" in meta:
            meta["handoff"]["closed_at"] = live
        if state_updated is not None or live is not None:
            it["state_updated"] = live if state_updated is None else state_updated
        return it


    def close(item, when, mover):
        """What the closing save does to the record: follow, then the close time."""
        before = {"status": item["status"]}
        item["status"] = "completed"; item["state_updated"] = when
        out = H.follow(item, mover, "", when)
        H.stamp_close(item, before, when)
        return out


    def rec(to, handed, taken=None, **extra):
        r = H.new_record(to, "", "fixture-sender", handed, **extra)
        if taken is not None:
            r["taken_at"] = taken
        return r


    # 1  open: unchanged
    op = {"id": "fixture-1", "status": "open", "metadata": {"handoff": rec("alice-builder", at(9, 2), at(9, 5))}}
    check("1 open item: the line is unchanged (taken HH:MM)", line(op) == ["handoff: handed to alice-builder, taken 09:05"], line(op))
    op2 = {"id": "fixture-1", "status": "open", "metadata": {"handoff": rec("alice-builder", at(9, 2))}}
    check("1 open item not yet taken: the line is unchanged", line(op2) == ["handoff: handed to alice-builder, not yet taken (since 09:02)"], line(op2))

    # 2  taken, kept by the close
    c2 = closed(live=at(10, 40), handoff=rec("alice-builder", at(9, 2), at(9, 5)))
    check("2 taken then closed: handed, taken and live", line(c2) == ["handoff: handed to alice-builder at 09:02, taken 09:05, live 10:40"], line(c2))

    # 3  untaken, ended by the close: follow moves it to the history
    c3 = {"id": "fixture-1", "status": "open", "state_updated": at(9, 30), "metadata": {"handoff": rec("alice-builder", at(9, 2))}}
    out = close(c3, at(10, 40), "alice-builder")
    check("3 untaken then closed: the close ends the record into the history", out == "ended" and "handoff" not in c3["metadata"], (out, c3["metadata"].keys()))
    check("3 untaken then closed: the line says not taken, with handed and live", line(c3) == ["handoff: handed to alice-builder at 09:02, not taken, live 10:40"], line(c3))

    # 4  second hand-off: the first one moves to the history; the closed line names the latest
    item4 = {"id": "fixture-1", "status": "open", "metadata": {"handoff": rec("alice-builder", at(9, 2), at(9, 5))}}
    meta4 = item4["metadata"]
    H.push_history(meta4, meta4[H.KEY], at(11, 0), "handed on")
    meta4[H.KEY] = rec("bob-front", at(11, 0))
    close(item4, at(12, 0), "bob-front")
    check("4 second hand-off, then closed: the line names the latest hand-off, untaken", line(item4) == ["handoff: handed to bob-front at 11:00, not taken, live 12:00"], line(item4))
    check("4 second hand-off: the first record stays in the history (the latest one, ended by the close, follows it there)", [h.get("to") for h in meta4.get(H.HISTORY, [])] == ["alice-builder", "bob-front"], meta4.get(H.HISTORY))

    # 5  reopen, then close again
    c5 = closed(live=at(10, 40), handoff=rec("alice-builder", at(9, 2), at(9, 5)))
    c5["status"] = "open"
    check("5 reopened: the open line, not the closed one", line(c5) == ["handoff: handed to alice-builder, taken 09:05"], line(c5))
    close(c5, at(13, 0), "alice-builder")
    check("5 closed again: the live time is the newer close", line(c5) == ["handoff: handed to alice-builder at 09:02, taken 09:05, live 13:00"], line(c5))

    # 6  no data: nothing, no error
    check("6 old closed item with no hand-off: no line", line(closed(state_updated=at(10, 40))) == [], line(closed(state_updated=at(10, 40))))
    check("6 closed item with empty metadata and no clock: no line", line(closed()) == [], line(closed()))
    c6 = closed(handoff=rec("alice-builder", at(9, 2), at(9, 5)))
    check("6 closed item with no close time on the record: the handed and taken times, no live part", line(c6) == ["handoff: handed to alice-builder at 09:02, taken 09:05"], line(c6))
    c6b = closed(state_updated=at(10, 40), handoff_history=[{"to": "bob-front"}])
    check("6 a history entry with no time: no line and no error", line(c6b) == [], line(c6b))

    # 7  the instance's timezone: the same instants read in another zone
    DUBAI = dt.timezone(dt.timedelta(hours=4))
    c7 = closed(live=at(10, 40), handoff=rec("alice-builder", at(9, 2), at(9, 5)))
    check("7 the times are shown in the instance's zone", H.words(c7, at(12, 0), DUBAI) ==["handoff: handed to alice-builder at 13:02, taken 13:05, live 14:40"], H.words(c7, NOW, DUBAI))

    # 8  a later write to a closed item moves the state clock, not the live time; only the save that closes writes it
    for label, it in (("taken", closed(live=at(10, 40), handoff=rec("alice-builder", at(9, 2), at(9, 5)))), ("untaken", c3)):
        want = line(it)
        it["state_updated"] = at(15, 0)
        wrote = H.stamp_close(it, {"status": "completed"}, at(15, 0))
        check(f"8 {label}: a later write of the closed item leaves the live time", not wrote and line(it) == want and want[0].endswith("live 10:40"), (wrote, line(it)))
    c8 = closed(state_updated=at(15, 0), handoff=rec("alice-builder", at(9, 2), at(9, 5)))
    check("8 closed before the close time was stored: the state clock is not read as the live time", line(c8) == ["handoff: handed to alice-builder at 09:02, taken 09:05"], line(c8))

    print(f"{len(RAN) - len(FAILS)}/{len(RAN)} checks passed")
    sys.exit(1 if FAILS else 0)



def part_builderless_handover():
    """Scenario test for a project with no builder: an answered step of the owner goes to the session the item's next open step names, and any session some project page lists may hand an item of
that project to one of its front agents — fixture data (English stand-in text), no live store, no network.

Covers: (1) the incident: in a project whose page lists only front agents (a general -main agent and a second front agent), an item on hold with a wake, whose mover is the -main agent,
whose contact and next open step are the second front agent's, waits on the owner's step; once he answers it the item lands on the second front agent (the step's owner line), not on -main; with no
such step the item's stored contact takes it; with neither, -main keeps it as before; a project that has a builder still hands the answer to its builder; a stored `then` still wins.
(2) one front agent's `mover=` to another front agent of the same builderless project is accepted, with a note, and the target is told by a notice; the refusal stays for a session no page lists,
for a target that is not a front agent of the item's own project, and (as a substitution by the builder) for a project that has one.
(3) the sender need not belong to the project: a front agent or a background agent of another project hands an item of the builderless project to its front agent through `mover=`, the target
is told, and the reply says so; a project with a builder still substitutes it; a target that is another project's front agent, a session no page lists as the sender, a retired sender or target,
and a project with a builder substitutes it for `then` / `mover` as before.
(4) `then=` and a waiting item's `mover=` take the same exception as `mover=`: a listed session names a front agent of a front-only project in them, nothing tells the target by a hand-off notice (the owner's answer or the wake
moves the item), and the refusals (an unlisted sender, another project's front agent) are the same as for `mover=`.
(5) one predicate: a project is front-only exactly when it has no builder, so a project whose only background agent does not build, and a sub-page with a map of its own under a hub that has a builder, take the
same path as the project they belong to; the refusals of a front-only project name the working path (the page key with `For <peer>,` on the first line; mover= for a hand-over), and the needs refusal says what to do instead.

    tests/run-suite handover_rules        → exit 0 / 1"""
    import json, os, re, sys, pathlib, time, logging
    SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
    import _scratch, _instance, _stored_roles
    tmp = _scratch.mkdtemp(prefix="builderless-"); T = pathlib.Path(tmp)
    toml = _instance.apply(_instance.base_toml())
    assert 'session_links = ""' in toml   # the example config names no fleet store of the host
    for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"),
                     ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"), ("project_touch", f"{tmp}/touch"), ("rules", f"{tmp}/RULES.md"), ("timezone", "Asia/Dubai")):
        toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
    toml, n = re.subn(r'(?m)^prefixes = .*$', 'prefixes = ["[work] ", "[home] "]', toml); assert n == 1
    toml, n = re.subn(r'(?m)^transcripts = .*$', f'transcripts = ["{tmp}/transcripts"]', toml); assert n == 1   # never the host's transcripts
    (T / "stackshot.toml").write_text(toml, encoding="utf-8")
    (T / "RULES.md").write_text("# rules\n\n" + "- a rule the connector serves, long enough to count as a rulebook.\n" * 20, encoding="utf-8")
    os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off", STACKSHOT_FLEET_DIR=f"{tmp}/fleet"); os.environ.pop("STACKSHOT_URL", None)
    for d in ("store/a", "fleet/a", "brain/projects"): (T / d).mkdir(parents=True)
    SMAIN, SDESK, DMAIN, DDESK, DBUILD, EMAIN, LONER = ("home-sigma-main", "home-sigma-desk", "home-delta-main", "home-delta-desk", "home-delta-builder", "home-echo-main", "home-loner")
    QMAIN, QDESK, QWATCH, DSIDE = ("home-quiet-main", "home-quiet-desk", "home-quiet-watch", "home-delta-side")
    TAMAIN, TADESK, TBMAIN, TBDESK, SHARED = ("home-twa-main", "home-twa-desk", "home-twb-main", "home-twb-desk", "home-shared-builder")
    U = {n: f"00000000-0000-4000-8000-00000000000{i}" for i, n in enumerate((SMAIN, SDESK, DMAIN, DDESK, DBUILD, EMAIN, LONER, QMAIN, QDESK, QWATCH, DSIDE, TAMAIN, TADESK, TBMAIN, TBDESK, SHARED), 1)}
    (T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "testbox", "claude": "1.0.0"}))
    (T / "fleet/a/sessions.json").write_text(json.dumps({u: {"name": n, "machine": "a", "url": "", "seen": "x"} for n, u in U.items()}))
    page = lambda **kw: {"title": "T", "name": "T", "org": "home", "tags": [], "type": "project", "session": "", "status": "active", "board": [], "board_open": 0, **kw}
    (T / "store/projects.json").write_text(json.dumps({"pages": {
        "projects/sigma": page(title="Sigma", name="Sigma", agents={SMAIN: "front", SDESK: "front, answers the owner's questions"}),
        "projects/delta": page(title="Delta", name="Delta", agents={DMAIN: "front", DDESK: "front, answers questions", DBUILD: "builds it"}, back_agents={DBUILD: "builds it"}),
        "projects/sigma/sub": page(title="Sigma sub", name="Sigma sub"),
        "projects/echo": page(title="Echo", name="Echo", agents={EMAIN: "front"}),
        "projects/quiet": page(title="Quiet", name="Quiet", agents={QMAIN: "front", QDESK: "front, answers questions", QWATCH: "watches the clock"}, back_agents={QWATCH: "watches the clock"}),
        "projects/delta/desk": page(title="Delta desk", name="Delta desk", agents={DSIDE: "front for the desk page"}),
        "projects/twa": page(title="Twa", name="Twa", agents={TAMAIN: "front", TADESK: "front, answers questions", SHARED: "builds things"}, back_agents={SHARED: "builds things"}),
        "projects/twb": page(title="Twb", name="Twb", agents={TBMAIN: "front", TBDESK: "front, answers questions", SHARED: "builds things"}, back_agents={SHARED: "builds things"})}}))
    _stored_roles.backfill((T / "store/projects.json").parent)
    (T / "store/next-id").write_text("40"); (T / "store/anchors.json").write_text("{}")
    sys.path.insert(0, STACK); logging.disable(logging.INFO)
    fails = []; ran = []
    def check(name, cond, got=None):
        ran.append(name)
        if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:700]}" if got is not None else ""))
    def rd(g):
        g = str(g); g = g if not g[:1].isdigit() else "a" + g
        return json.loads((T / f"store/{g[0]}/{g[1:]}.json").read_text())
    now0 = time.time()
    def put(i, project="projects/sigma", **meta):
        (T / f"store/a/{i}.json").write_text(json.dumps({"id": str(i), "subject": f"[home] item {i}", "description": "- A thing\n- It lives here\n- Done when done", "status": "open",
            "updated": now0 - 60, "state_updated": now0 - 60, "confirmed": now0 - 60, "metadata": {"owner": SMAIN, "project": project, **meta}}))

    from stackshot.web import server
    from stackshot.service import answer as answer_svc
    from stackshot.core import instance as _core_instance
    from stackshot.core import members as _own_members
    from stackshot.web import publish as _web_publish
    from stackshot.web import page_debts as _web_page_debts
    from stackshot.web.tools import anchors as _wt_anchors
    from stackshot.web.tools import route as _wt_route
    from stackshot.web.tools import create as _wt_create
    from stackshot.web.tools import update as _wt_update
    from stackshot.service import telling
    _env.no_publish()
    _web_page_debts._owing_note = lambda debtor: ""
    told = []
    telling.tell_woken = lambda gid, owner, note, tag="wake", **k: told.append((gid, owner, note, tag))
    OWNER = _own_members.first_name()
    DESC = "- Goal: A thing\n- It lives here\n- Done when done"
    STEP = "run the one line in a terminal"
    WAKE = time.strftime("%Y-%m-%d", time.gmtime(now0 + 5 * 86400))      # a few days out
    def call(fn):
        """the tool's reply, or the refusal's text when it refuses"""
        try:
            return fn()
        except Exception as e:  # noqa: BLE001
            return str(e)
    def refusal(fn):
        try:
            return fn() and ""
        except Exception as e:  # noqa: BLE001
            return str(e)
    def held(i):
        return telling.holder(rd(i))
    def put_step(i, project="projects/sigma", next_text=None, post=SMAIN, **meta):
        """the incident: on hold with a wake, mover = the general -main agent, waiting on the owner's step"""
        put(i, project=project, state="your-step", step=STEP, hold=True, wake=WAKE, wait_kind="time", mover=post,
            next=next_text if next_text is not None else f"{OWNER}: {STEP}\n{SDESK}: check the result and carry on", **meta)

    # ---- 1. the answer to the owner's step
    put_step(1, contact=SDESK)
    told.clear()
    res = answer_svc._answer("a1", "", "", "send"); m = rd(1)["metadata"]
    check("1.1 the incident: the answered step goes to the session the next open step names, not to -main", res == "done" and held(1) == SDESK and m.get("mover") == SDESK, (res, held(1), m.get("mover")))
    check("1.2 the wait and the owner's step are over, and the session is told it is its item now", "wait_kind" not in m and not m.get("hold") and "state" not in m and any(t[1] == U[SDESK] and "It goes to" not in t[2] and "yours now" in t[2] for t in told), (m, told))
    check("1.3 -main is not the mover", held(1) != SMAIN and SMAIN not in json.dumps(m.get("needs") or []), m.get("needs"))

    put_step(2, contact=SDESK, next_text=f"{OWNER}: {STEP}")      # no other step: the stored contact
    res = answer_svc._answer("a2", "", "", "send")
    check("1.4 with no further named step, the item's stored contact takes it", res == "done" and held(2) == SDESK, (res, held(2)))

    put_step(3, next_text=f"{OWNER}: {STEP}")      # neither a step nor a contact: -main keeps it as before
    res = answer_svc._answer("a3", "", "", "send")
    check("1.5 with neither a next step nor a contact, -main takes it as before", res == "done" and held(3) == SMAIN, (res, held(3)))

    put_step(4, contact=SDESK, next_text=f"{OWNER}: {STEP}\n{LONER}: unknown session step")
    res = answer_svc._answer("a4", "", "", "send")
    check("1.6 a next step that names no usable session falls to the contact", res == "done" and held(4) == SDESK, (res, held(4)))

    put_step(5, post=OWNER, then=SDESK, next_text=f"{OWNER}: {STEP}\n{SMAIN}: carry on", contact=SMAIN)
    res = answer_svc._answer("a5", "", "", "send")
    check("1.7 a stored `then` still wins over the step and the contact", res == "done" and held(5) == SDESK, (res, held(5)))

    put_step(6, project="projects/delta", post=DMAIN, contact=DDESK, next_text=f"{OWNER}: {STEP}\ncheck the result")
    res = answer_svc._answer("a6", "", "", "send")
    check("1.8 a project that has a builder hands the answer to its builder, as before (no step after his names a session)", res == "done" and held(6) == DBUILD, (res, held(6)))
    put_step(70, project="projects/delta", post=DMAIN, contact=DDESK, next_text=f"{OWNER}: {STEP}\n{DDESK}: check the result")
    res = answer_svc._answer("a70", "", "", "send")
    check("1.8b ...but a front agent that holds the next open named step takes it, builder or not: it is the one to act on his answer (the builder stays out)", res == "done" and held(70) == DDESK, (res, held(70)))

    put_step(7, next_text=f"{OWNER}: {STEP}\n{OWNER}: and then sign it\n{SDESK}: finish")      # the owner's own later line is skipped
    res = answer_svc._answer("a7", "", "", "send")
    check("1.9 another line of the owner's is not an owner of the answer: the first named session step is", res == "done" and held(7) == SDESK, (res, held(7)))

    put_step(8, contact=SDESK)
    res = answer_svc._answer("a8", "", "which box do I run it on?", "send")
    check("1.10 his note on the step (not a Done) goes the same way", res == "stepreply" and held(8) == SDESK, (res, held(8)))

    # a step line does no more than mover= would: only a live front agent of the item's own project is named
    put_step(20, contact=SDESK, next_text=f"{OWNER}: {STEP}\n{EMAIN}: review it")      # another project's front agent
    res = answer_svc._answer("a20", "", "", "send")
    check("1.11 a next step naming another project's front agent falls to the contact", res == "done" and held(20) == SDESK, (res, held(20)))
    put_step(21, next_text=f"{OWNER}: {STEP}\n{EMAIN}: review it")      # ... and with no contact, to the old fallback
    res = answer_svc._answer("a21", "", "", "send")
    check("1.12 with no contact it falls to -main, not to another project's front agent", res == "done" and held(21) == SMAIN, (res, held(21)))
    put_step(22, next_text=f"{OWNER}: {STEP}\n{DBUILD}: take it over")      # another project's builder
    res = answer_svc._answer("a22", "", "", "send")
    check("1.13 a next step naming another project's builder is not followed either", res == "done" and held(22) == SMAIN, (res, held(22)))
    put_step(23, contact=EMAIN, next_text=f"{OWNER}: {STEP}")      # a contact that is another project's front agent is not followed
    res = answer_svc._answer("a23", "", "", "send")
    check("1.14 a stored contact that is another project's front agent is not followed", res == "done" and held(23) == SMAIN, (res, held(23)))
    put_step(24, project="projects/sigma/sub", contact=SDESK, next_text=f"{OWNER}: {STEP}\n{SDESK}: finish")      # a page under the project counts as the project
    res = answer_svc._answer("a24", "", "", "send")
    check("1.15 an item filed under a page of the project follows its front agent's step", res == "done" and held(24) == SDESK, (res, held(24)))

    # ---- 2. one front agent hands an item to another front agent of the same project with no builder
    put(10, mover=SMAIN)
    told.clear()
    r = call(lambda: _wt_update.stackshot_update(item_id="a10", sender=SMAIN, mover=SDESK, next=f"{SDESK}: take it from here"))
    check("2.1 a front agent's mover= to another front agent of the same builderless project is accepted", "Refused" not in r and held(10) == SDESK and rd(10)["metadata"].get("mover") == SDESK, (r, held(10)))
    check("2.2 the reply says so, and the target is told by a notice", "no builder" in r and SDESK in r and any(t[1] == U[SDESK] and t[3] == "handoff" for t in told), (r, told))
    check("2.3 nothing is substituted: no server_fixed mark for the front-mover rule", "front_mover" not in json.dumps(rd(10)["metadata"].get("server_fixed") or ""), rd(10)["metadata"].get("server_fixed"))

    # the target can now hold and wake the item itself (it is the mover)
    r = refusal(lambda: _wt_update.stackshot_update(item_id="a10", sender=SDESK, hold=True, wake=WAKE))
    check("2.4 the target, now the mover, may hold the item with a wake", "front agent does not watch" not in r, r)

    told.clear()
    r = call(lambda: _wt_create.stackshot_create(subject="[home] handed to the other front agent", description=DESC, project="projects/sigma", sender=SMAIN, mover=SDESK, next=f"{SDESK}: take it from here"))
    check("2.5 a create does the same", r.startswith("created") and held(r.split()[1]) == SDESK, r)

    put(11, mover=SMAIN)
    told.clear()
    msg = refusal(lambda: _wt_update.stackshot_update(item_id="a11", sender=EMAIN, mover=SDESK, next=f"{SDESK}: take it"))
    check("2.6 a front agent of another project may hand it too (the sender need only be a session a page lists), and the target is told", msg == "" and held(11) == SDESK and any(t[1] == U[SDESK] and t[3] == "handoff" for t in told), (msg, held(11), told))

    put(12, mover=SMAIN)
    msg = refusal(lambda: _wt_update.stackshot_update(item_id="a12", sender=LONER, mover=SDESK, next=f"{SDESK}: take it"))
    check("2.7 a session no page lists is still refused", msg.startswith("Refused:") and "has no builder to hand it to" in msg and held(12) == SMAIN, (msg, held(12)))

    put(13, project="projects/delta", mover=DMAIN)
    r = call(lambda: _wt_update.stackshot_update(item_id="a13", sender=DMAIN, mover=DDESK, next=f"{DBUILD}: take it"))
    check("2.8 in a project with a builder the builder is substituted, as before", f"mover={DBUILD}, the project's builder, was used instead" in r and held(13) == DBUILD, (r, held(13)))

    put(14, project="projects/echo", mover=LONER)
    msg = refusal(lambda: _wt_update.stackshot_update(item_id="a14", sender=SMAIN, mover=EMAIN, next=f"{EMAIN}: take it"))
    check("2.9 a front agent of one project may hand an item of a builderless project to that project's front agent (the item's project decides)", msg == "" and held(14) == EMAIN, (msg, held(14)))

    put(15, mover=SMAIN)
    r = refusal(lambda: _wt_update.stackshot_update(item_id="a15", sender=SMAIN, mover=SMAIN, next=f"{SMAIN}: carry on"))
    check("2.10 a front agent naming itself stays accepted", r == "" and held(15) == SMAIN, (r, held(15)))

    put(16, project="projects/echo", mover=LONER)
    msg = refusal(lambda: _wt_update.stackshot_update(item_id="a16", sender=SMAIN, mover=SDESK, next=f"{SDESK}: take it"))
    check("2.11 two front agents of one project may not hand an item filed under another project", msg.startswith("Refused:") and held(16) == LONER, (msg, held(16)))
    put(17, project="projects/sigma/sub", mover=SMAIN)
    r = call(lambda: _wt_update.stackshot_update(item_id="a17", sender=SMAIN, mover=SDESK, next=f"{SDESK}: take it from here"))
    check("2.12 an item filed under a page of their project passes", "Refused" not in r and held(17) == SDESK, (r, held(17)))

    # ---- 3. the sender need not belong to the project: any session some project page lists
    put(40, mover=SMAIN)
    told.clear()
    r = call(lambda: _wt_update.stackshot_update(item_id="a40", sender=DMAIN, mover=SDESK, next=f"{SDESK}: take it from here"))
    check("3.1 a front agent of another project hands an item of a builderless project to its front agent", "Refused" not in r and held(40) == SDESK and rd(40)["metadata"].get("mover") == SDESK, (r, held(40)))
    check("3.2 the reply says there is no builder and the target is told by a hand-off notice", "no builder" in r and "is told it is handed" in r and any(t[1] == U[SDESK] and t[3] == "handoff" for t in told), (r, told))
    check("3.3 nothing is substituted: no server_fixed mark", "front_mover" not in json.dumps(rd(40)["metadata"].get("server_fixed") or ""), rd(40)["metadata"].get("server_fixed"))
    put(41, mover=SDESK)
    told.clear()
    r = call(lambda: _wt_update.stackshot_update(item_id="a41", sender=DBUILD, mover=SMAIN, next=f"{SMAIN}: take it from here", check="item_closed a1"))
    check("3.4 a background agent of another project does the same, and the target is told", "Refused" not in r and held(41) == SMAIN and any(t[1] == U[SMAIN] and t[3] == "handoff" for t in told), (r, held(41), told))
    told.clear()
    r = call(lambda: _wt_create.stackshot_create(subject="[home] handed from another project", description=DESC, project="projects/sigma", sender=DBUILD, mover=SDESK, next=f"{SDESK}: take it from here"))
    check("3.5 a create does the same", r.startswith("created") and held(r.split()[1]) == SDESK and any(t[1] == U[SDESK] and t[3] == "handoff" for t in told), (r, told))
    put(42, mover=DBUILD, project="projects/sigma/sub")
    r = call(lambda: _wt_update.stackshot_update(item_id="a42", sender=DBUILD, mover=SDESK, next=f"{SDESK}: take it", check="item_closed a1"))
    check("3.6 an item filed under a page of the project counts as the project's", "Refused" not in r and held(42) == SDESK, (r, held(42)))
    put(43, project="projects/delta", mover=DBUILD)
    told.clear()
    r = call(lambda: _wt_update.stackshot_update(item_id="a43", sender=SMAIN, mover=DDESK, next=f"{DBUILD}: take it"))
    check("3.7 the target of a project that has a builder is still substituted by the builder, whoever sends it", f"mover={DBUILD}, the project's builder, was used instead" in r and held(43) == DBUILD and not any(t[1] in (U[DMAIN], U[DDESK]) for t in told), (r, held(43), told))
    put(44, mover=SMAIN)
    msg = refusal(lambda: _wt_update.stackshot_update(item_id="a44", sender=DBUILD, mover=EMAIN, next=f"{EMAIN}: take it"))
    check("3.8 a front agent of another project than the item's is refused as the target, and the refusal names the rule", msg.startswith("Refused:") and "has no builder to hand it to" in msg and "this call was refused because home-echo-main is not a live front agent of projects/sigma." in msg
          and 'message(to=\'projects/echo\') with the first line "For home-echo-main, ..."' in msg
          and "no hand-off notice" not in msg and "gets no notice" not in msg and held(44) == SMAIN, (msg, held(44)))
    put(45, project="projects/echo", mover=EMAIN)
    msg = refusal(lambda: _wt_update.stackshot_update(item_id="a45", sender=DBUILD, mover=SDESK, next=f"{SDESK}: take it"))
    check("3.9 the same from the other side: an item of one project cannot be pointed at a front agent of another", msg.startswith("Refused:") and held(45) == EMAIN, (msg, held(45)))
    put(46, project="projects/echo", mover=SMAIN)
    msg = refusal(lambda: _wt_update.stackshot_update(item_id="a46", sender=LONER, mover=EMAIN, next=f"{EMAIN}: take it"))
    check("3.10 a sender no page lists is refused whatever the target", msg.startswith("Refused:") and "this call was refused because home-loner is not a session any project page lists." in msg
          and "no hand-off notice" not in msg and "gets no notice" not in msg and held(46) == SMAIN, (msg, held(46)))
    from stackshot.anchors import anchors as _anc_t
    _real_roles = _anc_t.session_roles
    _anc_t.session_roles = lambda *a, **k: {n: ({**r, "retired": True} if n == DDESK else r) for n, r in _real_roles(*a, **k).items()}
    try:
        put(50, mover=SMAIN)
        msg = refusal(lambda: _wt_update.stackshot_update(item_id="a50", sender=DDESK, mover=SDESK, next=f"{SDESK}: take it"))
    finally:
        _anc_t.session_roles = _real_roles
    check("3.10b a retired sender is named as retired, not as unlisted, and the refusal does not say the front agent gets no notice",
          msg.startswith("Refused:") and "this call was refused because home-delta-desk is retired." in msg and "not a session any project page lists" not in msg
          and "no hand-off notice" not in msg and "gets no notice" not in msg and held(50) == SMAIN, (msg, held(50)))
    put(47, mover=SMAIN)
    msg = refusal(lambda: _wt_update.stackshot_update(item_id="a47", sender=OWNER, mover=SDESK, next=f"{SDESK}: take it"))
    check("3.11 the owner's own name as sender is no session a page lists: refused", msg.startswith("Refused:") and held(47) == SMAIN, (msg, held(47)))
    ASK = "Decide: a or b - Recommend: a - Stakes: none - By: no date"
    # ---- 4. then= and a waiting item's mover= take the same exception as mover=
    put(48, mover=OWNER, needs=["decision"], ask=ASK, then=SMAIN, state="your-call")
    told.clear()
    r = call(lambda: _wt_update.stackshot_update(item_id="a48", sender=DBUILD, then=SDESK))
    check("4.1 then=<front agent> from a listed session of another project is accepted in a front-only project, and the note says nobody is told by this write", "Refused" not in r and rd(48)["metadata"].get("then") == SDESK
          and "then=home-sigma-desk is not replaced by one" in r and "if the item keeps it" in r and "stays as sent" not in r, (r, rd(48)["metadata"].get("then")))
    check("4.2 …no hand-off notice goes to the front agent and no hand-off is recorded for it", not any(t[3] == "handoff" for t in told) and "handoff" not in rd(48)["metadata"] and rd(48)["metadata"].get("mover") == OWNER, (told, rd(48)["metadata"]))
    put(51, mover=OWNER, needs=["decision"], ask=ASK, then=SMAIN, state="your-call")
    r = call(lambda: _wt_update.stackshot_update(item_id="a51", sender=SMAIN, then=SDESK))
    check("4.3 …the same from a front agent of the item's own project", "Refused" not in r and rd(51)["metadata"].get("then") == SDESK, (r, rd(51)["metadata"].get("then")))
    put(52, mover=OWNER, needs=["decision"], ask=ASK, then=SMAIN, state="your-call")
    msg = refusal(lambda: _wt_update.stackshot_update(item_id="a52", sender=LONER, then=SDESK))
    check("4.4 then=<front agent> from a session no page lists is refused, naming that half and the For <peer> path", msg.startswith("Refused:") and "this call was refused because home-loner is not a session any project page lists." in msg
          and "then=home-sigma-desk names" in msg and "For home-sigma-desk" in msg and rd(52)["metadata"].get("then") == SMAIN, (msg, rd(52)["metadata"].get("then")))
    put(53, mover=OWNER, needs=["decision"], ask=ASK, then=SMAIN, state="your-call")
    msg = refusal(lambda: _wt_update.stackshot_update(item_id="a53", sender=DBUILD, then=EMAIN))
    check("4.5 then=<another project's front agent> is refused, as mover= is", msg.startswith("Refused:") and "this call was refused because home-echo-main is not a live front agent of projects/sigma." in msg and rd(53)["metadata"].get("then") == SMAIN, (msg, rd(53)["metadata"].get("then")))
    put_step(54)
    told.clear()
    r = call(lambda: _wt_update.stackshot_update(item_id="a54", sender=DBUILD, mover=SDESK, wait_basis=f"the vendor's reply is due {WAKE}"))
    check("4.6 mover=<front agent> (the old name of mover) on a waiting item is accepted the same way and stored as the picker, with no hand-off notice", "Refused" not in r and "mover=home-sigma-desk is not replaced by one" in r and "stays as sent" not in r
          and rd(54)["metadata"].get("mover") == SDESK and not any(t[3] == "handoff" for t in told), (r, rd(54)["metadata"].get("mover"), told))
    put_step(55)
    msg = refusal(lambda: _wt_update.stackshot_update(item_id="a55", sender=LONER, mover=SDESK, wait_basis=f"the vendor's reply is due {WAKE}"))
    check("4.7 …and refused from a session no page lists, as mover= is", msg.startswith("Refused:") and "this call was refused because home-loner is not a session any project page lists." in msg and rd(55)["metadata"].get("mover") == SMAIN, (msg, rd(55)["metadata"]))
    put(57, mover=SMAIN)
    told.clear()
    r = call(lambda: _wt_create.stackshot_create(subject="[home] then names the other front agent", description=DESC, project="projects/sigma", sender=DBUILD, mover=DBUILD, then=SDESK, next=f"{DBUILD}: take it"))
    check("4.9 a create with an agent as mover takes then=<front agent> through the gate, and the item then drops it: the reply says it is dropped and never also that it stays as sent", r.startswith("created") and "then dropped" in r
          and "stays as sent" not in r and "Refused" not in r, r[-700:])
    r = call(lambda: _wt_create.stackshot_create(subject="[home] the owner moves it, then the other front agent", description=DESC, project="projects/sigma", sender=DBUILD, mover=OWNER, needs="decision", ask="Decide: whether to approve it · Recommend: yes · Stakes: none · By: no date", then=SDESK, next=f"{OWNER}: decide"))
    check("4.9b …with the owner as mover the then stands, and the note is the conditional one", r.startswith("created") and "then=home-sigma-desk is not replaced by one" in r and "then dropped" not in r and "stays as sent" not in r, r)
    put(58, project="projects/delta", mover=OWNER, needs=["decision"], ask=ASK, then=DBUILD, state="your-call")
    r = call(lambda: _wt_update.stackshot_update(item_id="a58", sender=SMAIN, then=DDESK))
    check("4.10 in a project that has a builder then=<front agent> is replaced by the builder, as before", f"then={DBUILD}, the project's builder, was used instead" in r and rd(58)["metadata"].get("then") == DBUILD, (r, rd(58)["metadata"].get("then")))
    put_step(59, project="projects/delta", post=DMAIN)
    r = call(lambda: _wt_update.stackshot_update(item_id="a59", sender=SMAIN, mover=DDESK, wait_basis=f"the vendor's reply is due {WAKE}"))
    check("4.11 …and so is mover=<front agent> on a waiting item", f"mover={DBUILD}, the project's builder, was used instead" in r and rd(59)["metadata"].get("mover") == DBUILD, (r, rd(59)["metadata"].get("mover")))

    # ---- 5. one predicate: front-only = no builder
    put(60, project="projects/quiet", mover=QMAIN)
    told.clear()
    r = call(lambda: _wt_update.stackshot_update(item_id="a60", sender=QMAIN, mover=QDESK, next=f"{QDESK}: take it from here"))
    check("5.1 a project whose only background agent does not build is front-only: a peer's mover= passes, with no builder substituted, and the peer is told", "Refused" not in r and held(60) == QDESK and "no builder" in r
          and "front_mover" not in json.dumps(rd(60)["metadata"].get("server_fixed") or "") and any(t[1] == U[QDESK] and t[3] == "handoff" for t in told), (r, held(60), told))
    put(61, project="projects/quiet", mover=OWNER, needs=["decision"], ask=ASK, then=QMAIN, state="your-call")
    r = call(lambda: _wt_update.stackshot_update(item_id="a61", sender=QMAIN, then=QDESK))
    check("5.2 …then= too", "Refused" not in r and rd(61)["metadata"].get("then") == QDESK, (r, rd(61)["metadata"].get("then")))
    from stackshot.anchors import anchors as _anc_p
    from stackshot.service import handoff as _handoff_p
    check("5.3 front_only is exactly 'no builder' on every project of the fixture (handoff_builder is the same answer)", all(_anc_p.front_only(k) == (not _handoff_p.handoff_builder(k)) for k in
          ("projects/sigma", "projects/delta", "projects/delta/desk", "projects/sigma/sub", "projects/echo", "projects/quiet", "projects/ghost", "")), None)
    check("5.4 …a background agent with another mandate is no builder; a sub-page with a map of its own under a hub that has a builder has one", _anc_p.front_only("projects/quiet") is True and _anc_p.front_only("projects/delta/desk") is False
          and _anc_p.front_only("projects/delta") is False and _anc_p.front_only("projects/sigma/sub") is True, None)
    put(62, project="projects/delta/desk", mover=DMAIN)
    r = call(lambda: _wt_update.stackshot_update(item_id="a62", sender=DMAIN, mover=DSIDE, next=f"{DBUILD}: take it"))
    check("5.5 an item under a sub-page with its own front map and a builder above it takes the builder's path: the front agent is replaced by the builder (the exception needs no builder)", f"mover={DBUILD}, the project's builder, was used instead" in r and held(62) == DBUILD, (r, held(62)))
    # a builder listed on the pages of two hubs is the builder of both: neither is front-only, and a peer's mover= on either is replaced by it, as before
    check("5.5b a builder shared by two hubs: front_only is False for both", _anc_p.front_only("projects/twa") is False and _anc_p.front_only("projects/twb") is False and _handoff_p.handoff_builder("projects/twb") == [SHARED], None)
    for n_, proj_, a_, b_ in ((65, "projects/twa", TAMAIN, TADESK), (66, "projects/twb", TBMAIN, TBDESK)):
        put(n_, project=proj_, mover=a_)
        r = call(lambda: _wt_update.stackshot_update(item_id=f"a{n_}", sender=a_, mover=b_, next=f"{SHARED}: take it"))
        check(f"5.5c a peer's mover= on {proj_} is replaced by the shared builder", f"mover={SHARED}, the project's builder, was used instead" in r and held(n_) == SHARED, (r, held(n_)))
    put(63, mover=SMAIN)
    msg = call(lambda: _wt_update.stackshot_update(item_id="a63", sender=SMAIN, needs=[SDESK]))
    check("5.6 needs=[<same-project front agent>] in a front-only project is refused with the working path: mover=<peer> to hand it over, or its own item with after=", msg.startswith("Refused:") and f"set mover={SDESK}" in msg
          and "after=" in msg and "no background agent named" not in msg, msg)
    put(64, project="projects/delta", mover=DBUILD)
    msg = call(lambda: _wt_update.stackshot_update(item_id="a64", sender=DBUILD, needs=[DDESK]))
    check("5.7 …in a project that has a builder the refusal is the old one, naming the builder", msg.startswith("Refused:") and f"For projects/delta: {DBUILD}" in msg and "set mover=" not in msg, msg)

    # the pure test (builderless.handover_allowed): rows of the session roles; a retired row is no session, a target must be a live front agent of the item's project
    from stackshot.waits import builderless as _bl
    front = lambda proj, **k: {"role": "front", "project": proj, **k}
    back = lambda proj, **k: {"role": "back", "project": proj, **k}
    keeper = lambda proj, **k: {"role": "keeper", "project": proj, **k}
    H = _bl.handover_allowed
    check("3.14 pure: a front or a background agent of any project hands an item of a front-only project to its front agent", H(front("projects/delta"), front("projects/sigma"), True, "projects/sigma") and H(back("projects/delta"), front("projects/sigma"), True, "projects/sigma"))
    check("3.15 pure: a one-session project's own session counts as a row; a retired row does not, as sender or as target", H(keeper("projects/lone"), front("projects/sigma"), True, "projects/sigma")
          and not H(keeper("projects/lone", retired=True), front("projects/sigma"), True, "projects/sigma") and not H(front("projects/delta"), front("projects/sigma", retired=True), True, "projects/sigma"))
    check("3.16 pure: no row for the sender, a project that is not front-only, a target that is not a front agent or is another project's: no", not H(None, front("projects/sigma"), True, "projects/sigma") and not H(front("projects/delta"), front("projects/sigma"), False, "projects/sigma")
          and not H(front("projects/delta"), back("projects/sigma"), True, "projects/sigma") and not H(front("projects/delta"), front("projects/echo"), True, "projects/sigma") and not H(front("projects/delta"), None, True, "projects/sigma"))

    print(f"{len(ran) - len(fails)}/{len(ran)} checks passed")
    sys.stdout.flush()
    os._exit(1 if fails else 0)



def part_peer_handoff_clock():
    """Scenario test for the take clock on a peer hand-off: in a front-only project (anchors.front_only: no builder) a session some page lists (a front agent, or a background agent of another project) hands an item to a front agent with `mover=`;
that hand-off is clocked like a builder's, and the item is the new mover's: only the new mover is reminded, the ladder ends at the project's -main agent, and the hander is told nothing at any point. A project with a
builder, a hand-off to another project's front agent and one to the -main agent itself keep the old exemption. Fixture data (English stand-in names) in a temporary store, the push replaced by a recorder, no network,
no model call.

  1  the clock, ladder off: the notice reaches the new mover once; before the take minutes nothing more (a turn that ended on the new mover's pane does not hurry it); after them ONE `handoff` reminder to the new mover
     alone; after another take minutes the last rung asks the project's -main agent (no owner mark); the hander and the fleet's builder get nothing at any step
  2  the clock, ladder on: the take minutes bring the item to the one ladder, its ask is the notice again to the new mover (a `handoff` push), the look after it likewise, then the -main agent is asked; the hander gets nothing
  3  a mover that starts work (a work line in progress) before the clock, or after the reminder, stops it
  4  exempt as before: a project with a builder (a front-to-front record), a hand-off to another project's front agent, a hand-off to the -main agent itself, a hand-off the server made (`from` is no front agent)
  5  the pieces on their own: handoff_exempt / handoff_peer for each shape, the reminder target of a peer (a front role) against a background agent's, `Env.peer` defaulting to the old rule
  6  the hander is the -main agent: the last rung still asks it (it is the project's escalation point), pinned; the request says so
  7  the rework: a peer's item is never put to the cold call (ladder off and on; a stub that would close the item proves it is not asked), a project with a background agent still is; a peer whose pane is busy gets the
     reminder but no request to the -main agent until the turn is over; the reminder says nothing of a subagent; the request says what was tried

  8  the hander is a session that is no front agent (another project's background agent): with the ladder off the item is never returned to it; the reminder, then the -main agent's request, and the hander is told nothing

    tests/run-suite handover_rules        -> exit 0 / 1"""
    import json, os, re, sys, pathlib, time, logging
    SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
    import _scratch, _instance, _stored_roles
    tmp = _scratch.mkdtemp(prefix="peerclock-"); T = pathlib.Path(tmp)
    toml = _instance.apply(_instance.base_toml())
    toml = toml.replace('session_links = "~/.local/state/salamander/fleet"', 'session_links = ""', 1); assert 'session_links = ""' in toml
    for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"),
                     ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"), ("project_touch", f"{tmp}/touch"), ("rules", f"{tmp}/RULES.md"), ("timezone", "Asia/Dubai")):
        toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
    toml, n = re.subn(r'(?m)^prefixes = .*$', 'prefixes = ["[work] ", "[home] "]', toml); assert n == 1
    toml, n = re.subn(r'(?m)^transcripts = .*$', f'transcripts = ["{tmp}/no-such-root", "{tmp}/transcripts"]', toml); assert n == 1   # never the host's transcripts
    toml = _instance.set_person(toml)
    toml, n = re.subn(r"(?m)^require_marks = true", "require_marks = false", toml); assert n == 1
    (T / "stackshot.toml").write_text(toml, encoding="utf-8")
    (T / "RULES.md").write_text("# rules\n\n" + "- a rule the connector serves, long enough to count as a rulebook.\n" * 20, encoding="utf-8")
    os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off", STACKSHOT_FLEET_DIR=f"{tmp}/fleet"); os.environ.pop("STACKSHOT_URL", None)
    for d in ("store/a", "fleet/a", "brain/projects", "transcripts/-home-x", "cli"): (T / d).mkdir(parents=True)
    NAMES = ("home-front", "team-back", "home-docs", "home-peer", "home-peer2", "home-alpha-desk", "home-beta-front", "home-delta-main", "home-delta-stew", "home-beta-stew", "home-stew", "home-fleet")
    U = {n: f"00000000-0000-4000-8000-0000000000{i:02d}" for i, n in enumerate(NAMES, 1)}
    now0 = time.time()
    ZONE_OFFSET = 4 * 3600                                                                  # the instance zone is Asia/Dubai: UTC+4, no daylight saving
    ZONE_ABBR = "+04"                                                                       # its strftime %Z abbreviation
    (T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "testbox", "claude": "1.0.0", "online": {"ok": True, "since": "2026-01-01T00:00:00Z"}}))
    (T / "fleet/a/sessions.json").write_text(json.dumps({u: {"name": n, "machine": "a"} for n, u in U.items()}))
    def proj(session, agents, back):
        return {"title": "x", "name": "x", "org": "home", "tags": [], "type": "project", "session": session, "status": "active", "board": [], "board_open": 0, "agents": agents, "back_agents": back}
    # alpha: a project with a builder (front home-front and home-alpha-desk; background home-docs and team-back); beta: one front agent, no background agent;
    # delta: front-only with three front agents (home-delta-main is its -main agent; home-peer and home-peer2 are the peers)
    ALPHA = {"home-front": "the front", "home-alpha-desk": "answers questions", "home-docs": "keeps the pages", "team-back": "builds, merges and releases the code"}
    DELTA = {"home-delta-main": "the front", "home-peer": "answers questions", "home-peer2": "answers other questions"}
    BETA = {"home-beta-front": "the front"}
    (T / "store/projects.json").write_text(json.dumps({"pages": {
        "projects/alpha": proj("home-stew", ALPHA, {k: ALPHA[k] for k in ("home-docs", "team-back")}),
        "projects/beta": proj("home-beta-stew", BETA, {}),
        "projects/delta": proj("home-delta-stew", DELTA, {})}}))
    _stored_roles.backfill((T / "store/projects.json").parent)
    for key, name, agents in (("alpha", "home-stew", ALPHA), ("beta", "home-beta-stew", BETA), ("delta", "home-delta-stew", DELTA)):
        back = [k for k in agents if k in ("home-docs", "team-back")]
        front = [k for k in agents if k not in back]
        (T / f"brain/projects/{key}.md").write_text(f"---\ntitle: {key}\ndisplay-name: {name}\nagents:\n" + "".join(f"  {k}: {agents[k]}\n" for k in front)
                                                     + ("  background:\n" + "".join(f"    {k}: {agents[k]}\n" for k in back) if back else "") + f"---\n\n# {key}\n\n## Current state\n\nSTATE-OF-{key.upper()}: the vendor call is open.\n\n<!-- timeline -->\n")
    (T / "store/next-id").write_text("97"); (T / "store/anchors.json").write_text("{}")
    DESC = "- A thing\n- It lives here\n- Done when done"
    B = now0 - 900.0          # the base of the item clocks: items last written then, and the first step is due 10 minutes after the pane went idle at B + 60
    def item(i, project="projects/alpha", mover="home-peer", status="open", updated=None, **meta):
        up = B if updated is None else updated
        base = {"owner": U["home-front"], "project": project, "next": f"{mover}: do the thing"}
        if mover: base["mover"] = mover
        base.update(meta)
        (T / f"store/a/{i}.json").write_text(json.dumps({"id": str(i), "subject": f"[home] item {i}", "description": DESC, "status": status,
                                                           "updated": up, "state_updated": up, "confirmed": up, "metadata": base}))
    def close(*ids):
        for i in ids:
            d = rd(i); d["status"] = "completed"; (T / f"store/a/{i}.json").write_text(json.dumps(d))
    def rd(i): return json.loads((T / f"store/a/{i}.json").read_text())
    def mt(i): return rd(i)["metadata"]
    def ho(i): return mt(i).get("handoff") or {}
    fails = []; ran = []
    def check(name, cond, got=None):
        ran.append(name)
        if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:1800]}" if got is not None else ""))
    sys.path.insert(0, STACK); logging.disable(logging.INFO)
    from stackshot.web import server; from stackshot.web.tools import anchors as _wt_anchors; from stackshot.web.tools import route as _wt_route; from stackshot.service import writes; from stackshot.waits import handoff as H; from stackshot.waits import stall as S
    from stackshot.service import pane_recovery as _pane_recovery
    from stackshot.core import instance as _core_instance
    from stackshot.core import members as _own_members
    from stackshot.anchors import anchors as _anc
    from stackshot.core import config as _cfg
    from stackshot.web import publish as _web_publish
    from stackshot.web import page_debts as _web_page_debts
    from stackshot.service import handoff as handoff_svc
    from stackshot.service import handoff_cold as hcold_svc
    from stackshot.service import stall as stall_svc, stall_tick as stalltick_svc
    from stackshot.web.tools import get as _wt_get
    from stackshot.service import telling
    _env.no_publish()
    # the record follows the mover (handoff.stale): checked after every save of the run, the stall pass's moves and raises included
    _real_save = writes.save
    INV_BAD = []; INV_SAVES = [0]
    NOTES = []
    def _save_inv(gid, item, *a, **kw):
        NOTES.append((gid, kw.get("note", "")))
        out = _real_save(gid, item, *a, **kw)
        INV_SAVES[0] += 1
        if H.stale(item, H.mover_of(item, lambda it: handoff_svc.ho_derive({**it, "gid": gid})), handoff_svc.ho_same): INV_BAD.append((gid, (item.get("metadata") or {}).get("handoff"), kw.get("note", "")))
        return out
    writes.save = _save_inv
    _web_page_debts._owing_note = lambda debtor: ""
    PUSHLOG = T / "push.log"
    (T / "fakepush.py").write_text(f"import sys, json\na = sys.argv[1:]\nif a[:1] == ['--from']: a = a[2:]\nopen({str(PUSHLOG)!r}, 'a').write(json.dumps(a) + '\\n')\nprint('delivered → ' + a[0])\n")
    telling.PUSH = [sys.executable, str(T / "fakepush.py")]
    THREADS = []
    _real_tell = telling.tell_woken
    TOLD = []      # every notice the server tells, as [session id, text], pushed or not: a request to a -main agent is a progress notice (telling.tell_own_move), held while nobody is there, so its checks read this
    def _tell(gid, owner, note, tag="wake"):
        TOLD.append([owner, note])
        th = _real_tell(gid, owner, note, tag)
        if th: THREADS.append(th)
        return th
    telling.tell_woken = _tell
    def drain():
        while THREADS: THREADS.pop(0).join(30)
        while hcold_svc.HO_COLD_THREADS: hcold_svc.HO_COLD_THREADS.pop(0).join(30)
        while THREADS: THREADS.pop(0).join(30)
    def pushes(): return [json.loads(l) for l in PUSHLOG.read_text().splitlines()] if PUSHLOG.exists() else []
    def pushes_to(who, gid=None): return [p for p in pushes() if p[0] == U[who] and (gid is None or gid in p[1])]
    def set_cfg(**kw): _cfg.CFG["model"] = dict(kw)
    def set_stall(**kw):
        """The [stall] section as given. A pause (enabled = false, a paused_until) names the item as its pause_item unless the call says otherwise: an item that carries Oliver's own answer,
    dated far ahead so it counts at any clock below; section 18 tests the refusals with answers of its own."""
        if (kw.get("enabled") is False or kw.get("paused_until")) and "pause_item" not in kw: kw["pause_item"] = "a97"
        _cfg.CFG["stall"] = dict(kw)
    set_cfg(); set_stall()
    _cfg.CFG.setdefault("fleet", {})["operator_session"] = "home-fleet"      # the fleet's builder: the ladders' last rung asks it, once per episode, to recover a quiet session
    def recovery_pushes(gid): return [p for p in pushes_to("home-fleet", gid) if "fleet recovery:" in p[1]]
    def told_to(who, gid=None): return [p for p in TOLD if p[0] == U[who] and (gid is None or gid in p[1])]
    def main_recovery_pushes(gid): return [p for p in told_to("home-delta-main", gid) if "has gone quiet" in p[1]]      # a project with no background agent (beta) ends at its -main agent, with no owner mark
    item(97, status="completed", answers=[{"ts": 9e9, "kind": "comment", "text": "Pause it for now.", "via": "board"}])      # Oliver's answer, the pause_item of every pause below
    stall_svc.stall_since(B)          # the pass first ran at B (before every clock below); test 12 starts from no file at all
    COLD_MSGS = []
    def cold(answer, status="ok"):
        def run(msg):
            COLD_MSGS.append(msg)
            return {"status": status, "text": json.dumps(answer) if isinstance(answer, dict) else str(answer), "duration_s": 0.1, "usage": {}, "note": "stub"}
        hcold_svc.COLD_RUNNER = run
    hcold_svc.COLD_RUNNER = lambda msg: {"status": "spawn", "note": "no call expected"}
    cold("no json at all here")            # a cold call that gives nothing
    def cli_row(who, status, at):
        """The CLI's own registry row of a pane on this box: an interactive pane, status busy | idle and when it changed (ms)."""
        (T / f"cli/{os.getpid()}-{who}.json").write_text(json.dumps({"pid": os.getpid(), "kind": "interactive", "sessionId": U[who], "name": who, "status": status, "statusUpdatedAt": int(at * 1000), "updatedAt": int(at * 1000)}))
    DEAD_ISO = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(now0 - 3 * 3600))      # gone three hours: past [client] dead_after_minutes
    def set_gone(who, on=True):
        """the heartbeat's row of `who` says its pane has been gone for hours (the message tool's dead-recipient rule), or is live again"""
        (T / "fleet/a/sessions.json").write_text(json.dumps({u: {"name": n, "machine": "a", **({"gone": DEAD_ISO} if on and n == who else {})} for n, u in U.items()}))
    def no_row(who): (T / f"cli/{os.getpid()}-{who}.json").unlink(missing_ok=True)
    handoff_svc.CLI_SESSIONS = T / "cli"
    OWN = _own_members.first_name()
    FUT = time.strftime("%Y-%m-%d", time.gmtime(now0 + 5 * 86400 + ZONE_OFFSET))
    ASK = "Decide: ship the thing now · Recommend: ship it · Stakes: a week of delay · By: no date"
    MIN = 60.0
    def stk(at):
        """One stall pass at `at` (the 20-second gate reset), the threads it started finished → the items it acted on."""
        stall_svc.STALL_LAST[0] = 0.0
        out = stalltick_svc.stall_tick(at); drain()
        return out
    def log_of(i): return S.log_of(mt(i))

    from stackshot.service import update as _update_svc
    def upd(i, sender, **kw): return _update_svc._update(f"a{i}", sender=sender, **kw)
    def tick(at, *ids): return handoff_svc.handoff_tick(now=at, only=[f"a{i}" for i in ids] or None)
    def texts(who, gid): return [p[1] for p in pushes_to(who, gid)]
    set_cfg(cold_call=False)            # the cold call is off: the rung after the take minutes is the project's -main agent
    def put(i, project="projects/delta", mover="home-peer", **meta):
        item(i, project=project, mover=mover, **meta)
    def hand(i, to, sender="home-peer"):
        """the sender hands a<i> to `to` with mover=: the notice goes to `to` (a `handoff` push) and the record is made"""
        upd(i, sender, mover=to, next=f"{to}: do the thing"); drain()
        return ho(i)
    for w in ("home-peer", "home-peer2", "home-delta-main", "home-alpha-desk", "home-beta-front", "home-front"): cli_row(w, "busy", now0)

    # ================================================================ 1. the clock, ladder off
    put(1)
    r = hand(1, "home-peer2")
    check("1 the hand-off is recorded for the new mover and its notice reached it once, a `handoff` text", r.get("to") == "home-peer2" and r.get("from") == "home-peer" and bool(r.get("delivered_at")) and len(texts("home-peer2", "a1")) == 1
          and "handed to you by home-peer" in texts("home-peer2", "a1")[0], (r, pushes()))
    d1 = float(r["delivered_at"])
    check("1 before the take minutes the pass does nothing", tick(d1 + 5 * MIN, 1) == [] and len(texts("home-peer2", "a1")) == 1, pushes())
    cli_row("home-peer2", "idle", d1 + 60)
    check("1 …and a turn that ended on the new mover's pane with no write does not hurry it (the take minutes alone count for a front agent)", tick(d1 + 5 * MIN, 1) == [] and not ho(1).get("reminded_at"), ho(1))
    check("1 …nor does the stall pass start on an untaken peer hand-off (the hand-off audit's alone, as a builder's is), however long the pane has been idle", stk(d1 + 40 * MIN) == [] and not log_of(1) and not ho(1).get("reminded_at"), (log_of(1), ho(1)))
    done = tick(d1 + 11 * MIN, 1); drain()
    check("1 take minutes later ONE reminder goes to the new mover alone, worded as a reminder, and the record says so", done == ["a1"] and len(texts("home-peer2", "a1")) == 2 and texts("home-peer2", "a1")[1].startswith("[stackshot] reminder: a1 ")
          and bool(ho(1).get("reminded_at")), (ho(1), pushes()))
    d1b = float(ho(1)["delivered_at"])
    check("1 …the reminder fits a front agent: no subagent to start, take it by a step marked done or a work line set to in progress or done, or hand it back to the hander", "subagent" not in texts("home-peer2", "a1")[1] and "marking a step done, or by writing a work line set to in progress or done (a note does not count)" in texts("home-peer2", "a1")[1]
          and "hand it back (sender='home-peer')" in texts("home-peer2", "a1")[1], texts("home-peer2", "a1"))
    check("1 …the hander, the project's -main agent and the fleet's builder are told nothing", not pushes_to("home-peer") and not pushes_to("home-delta-main") and not pushes_to("home-fleet"), pushes())
    check("1 …and nothing goes down the ladder before the next take minutes", tick(d1b + 5 * MIN, 1) == [] and not ho(1).get("recovery_at"), ho(1))
    done = tick(d1b + 11 * MIN, 1); drain()
    mp = main_recovery_pushes("a1")
    check("1 after another take minutes the last rung asks the project's -main agent, once, with no owner mark, naming the item and the quiet new mover", done == ["a1"] and len(mp) == 1 and mp[0][1].startswith("[stackshot] a1 ") and f"[for {OWN}]" not in mp[0][1]
          and "home-peer2" in mp[0][1] and bool(ho(1).get("recovery_at")) and ho(1).get("recovery_by") == "the project's lead", (done, mp, ho(1)))
    check("1 …and says what was tried (the notice and one reminder), not a fresh session's call and the sender, and does not call the -main agent the hander", "What the ladder tried: the hand-off notice went to home-peer2 and, with no work started after 10 min, one reminder." in mp[0][1]
          and "fresh session" not in mp[0][1] and "yourself" not in mp[0][1], mp)
    check("1 …the item stays with its mover, the hander has been told nothing at any step, and the fleet's builder neither", mt(1).get("mover") == "home-peer2" and not pushes_to("home-peer") and not pushes_to("home-fleet"), (mt(1), pushes()))
    check("1 …later passes send nothing more", tick(d1b + 5 * 3600, 1) == [] and len(main_recovery_pushes("a1")) == 1, pushes())
    close(1)

    # ================================================================ 3. a mover that starts work stops the clock
    cli_row("home-peer2", "busy", now0)
    put(2)
    r = hand(2, "home-peer2"); d2 = float(r["delivered_at"])
    upd(2, "home-peer2", work={"text": "doing it", "state": "in progress"})
    check("3 a work line in progress takes the hand-off", bool(ho(2).get("taken_at")), ho(2))
    check("3 …and no reminder or request follows, however late", tick(d2 + 30 * MIN, 2) == [] and tick(d2 + 5 * 3600, 2) == [] and len(texts("home-peer2", "a2")) == 1 and not main_recovery_pushes("a2"), pushes())
    close(2)
    put(3)
    r = hand(3, "home-peer2"); d3 = float(r["delivered_at"])
    tick(d3 + 11 * MIN, 3); drain()
    check("3 a mover that starts work after the reminder stops it too", bool(ho(3).get("reminded_at")), ho(3))
    upd(3, "home-peer2", work={"text": "doing it", "state": "in progress"})
    check("3 …taken: nothing is asked of -main", bool(ho(3).get("taken_at")) and tick(d3 + 5 * 3600, 3) == [] and not main_recovery_pushes("a3"), (ho(3), pushes()))
    close(3)

    # ================================================================ 2. the clock, ladder on
    _cfg.CFG["ladder"] = {"enabled": True}
    put(4)
    r = hand(4, "home-peer2"); d4 = float(r["delivered_at"]); cli_row("home-peer2", "idle", d4 + 60)
    check("2 ladder on: before the take minutes nothing happens, a turn that ended included", tick(d4 + 5 * MIN, 4) == [] and not stall_svc.stall_load().get("a4"), stall_svc.stall_load())
    done = tick(d4 + 11 * MIN, 4); drain()
    ent = stall_svc.stall_load().get("a4") or {}
    check("2 the take minutes bring the item to the one ladder (via handoff)", done == ["a4"] and ent.get("via") == "handoff" and ent.get("mover") == "home-peer2", (done, ent))
    check("2 …its ask is the hand-off's notice again to the new mover, a `handoff` push, and the History line says the notice was sent", len(texts("home-peer2", "a4")) == 2 and "handed to you by home-peer" in texts("home-peer2", "a4")[1]
          and any("has not taken it: the notice was sent to it again" in x["text"] for x in log_of(4)), (pushes(), log_of(4)))
    check("2 …the hander and the -main agent are told nothing so far", not pushes_to("home-peer") and not pushes_to("home-delta-main", "a4"), pushes())
    t = time.time() + 11 * MIN + 31 * MIN
    stk(t); stk(t + 11 * MIN + 1); stk(t + 22 * MIN + 2)
    check("2 the look and the last rung follow: the new mover is asked once more, then the -main agent is asked once (no owner mark)", len(main_recovery_pushes("a4")) == 1 and main_recovery_pushes("a4")[0][1].startswith("[stackshot] a4 ") and f"[for {OWN}]" not in main_recovery_pushes("a4")[0][1]
          and len(texts("home-peer2", "a4")) >= 3, (pushes(), ent, stall_svc.stall_load().get("a4")))
    check("2 …the request says what was tried with the ladder on: the notice sent again and the pane looked at", "What the ladder tried: the hand-off notice went to home-peer2, was sent again after 10 min with no work started, and its pane was looked at later." in main_recovery_pushes("a4")[0][1]
          and "fresh session" not in main_recovery_pushes("a4")[0][1], main_recovery_pushes("a4"))
    check("2 …the hander and the fleet's builder never heard of it", not pushes_to("home-peer") and not pushes_to("home-fleet"), pushes())
    close(4)
    _cfg.CFG["ladder"] = {}

    # ================================================================ 4. exempt as before
    # a front-to-front record the pair rule would refuse through update (a project with a builder), written as the machinery would have
    def rec_item(i, project, to, frm, **meta):
        item(i, project=project, mover=to, handoff=H.new_record(to, U[to], frm, now0 - 3600, **{"delivered_at": now0 - 3500}), **meta)
    def view(i): return {**rd(i), "gid": f"a{i}"}
    rec_item(10, "projects/alpha", "home-alpha-desk", "home-front")
    check("4 a project with a builder: a hand-off to a front agent is exempt, not a peer's, never clocked", handoff_svc.handoff_exempt(view(10), "home-alpha-desk") and not handoff_svc.handoff_peer(view(10), "home-alpha-desk")
          and tick(time.time() + 86400, 10) == [], (ho(10), pushes()))
    rec_item(11, "projects/delta", "home-beta-front", "home-peer")
    check("4 a hand-off to another project's front agent is exempt, never clocked", handoff_svc.handoff_exempt(view(11), "home-beta-front") and not handoff_svc.handoff_peer(view(11), "home-beta-front")
          and tick(time.time() + 86400, 11) == [], ho(11))
    rec_item(12, "projects/delta", "home-delta-main", "home-peer")
    check("4 a hand-off to the project's -main agent is exempt as before (nothing above it could be asked), never clocked", handoff_svc.handoff_exempt(view(12), "home-delta-main") and not handoff_svc.handoff_peer(view(12), "home-delta-main")
          and tick(time.time() + 86400, 12) == [] and not pushes_to("home-fleet"), (ho(12), pushes()))
    rec_item(13, "projects/delta", "home-peer2", H.SERVER)
    check("4 a record the server made (`from` is no front agent) is not a peer's: exempt as before", handoff_svc.handoff_exempt(view(13), "home-peer2") and tick(time.time() + 86400, 13) == [], ho(13))
    for i in (10, 11, 12, 13): close(i)

    # ================================================================ 5. the pieces
    rec_item(14, "projects/delta", "home-peer2", "home-peer")
    check("5 handoff_peer: the peer case, by id as well as by name, and it is not exempt", handoff_svc.handoff_peer(view(14), "home-peer2") and handoff_svc.handoff_peer(view(14), U["home-peer2"]) and not handoff_svc.handoff_exempt(view(14), "home-peer2"), None)
    check("5 …not for a session the record does not name, nor an item with no record", not handoff_svc.handoff_peer(view(14), "home-peer") and not handoff_svc.handoff_peer({**view(14), "metadata": {k: v for k, v in view(14)["metadata"].items() if k != "handoff"}}, "home-peer2"), None)
    roles = _anc.session_roles()
    check("5 the reminder target of a peer is its session id (a front role), a background agent's is the back role", handoff_svc.handoff_reminder_target("home-peer2", roles, front=True) == U["home-peer2"] and handoff_svc.handoff_reminder_target("home-peer2", roles) == ""
          and handoff_svc.handoff_reminder_target("team-back", roles) == U["team-back"] and handoff_svc.handoff_reminder_target("team-back", roles, front=True) == "", (roles.get("home-peer2"), roles.get("team-back")))
    env0 = H.Env(now=0.0, derive=lambda it: None)
    check("5 Env.peer and Env.exempt default to the old rule", env0.peer({}, "x") is False and env0.exempt({}, "x") is False, None)
    rec_item(27, "projects/delta", "home-peer2", "team-back")
    rec_item(28, "projects/delta", "home-peer2", "home-nobody")
    check("5 a session some page lists (here another project's background agent) may hand over to a front-only project's front agent: that hand-off is a peer's too; a sender no page lists is not (exempt as before)",
          handoff_svc.handoff_peer(view(27), "home-peer2") and not handoff_svc.handoff_exempt(view(27), "home-peer2") and not handoff_svc.handoff_peer(view(28), "home-peer2") and handoff_svc.handoff_exempt(view(28), "home-peer2"), (ho(27), ho(28)))
    close(27, 28)
    close(14)

    # ================================================================ 6. the hander is the -main agent
    put(15, mover="home-delta-main")
    cli_row("home-peer2", "busy", now0)
    r = hand(15, "home-peer2", sender="home-delta-main"); d15 = float(r["delivered_at"])
    tick(d15 + 11 * MIN, 15); drain(); d15b = float(ho(15)["delivered_at"])
    cli_row("home-peer2", "idle", d15b + 60)      # the turn is over: a busy pane is not asked about (section 7)
    tick(d15b + 11 * MIN, 15); drain()
    check("6 the hander is the -main agent: the reminder goes to the new mover, and the last rung still asks the -main agent (the project's escalation point: a request about a quiet session, no note to the hander)",
          len(texts("home-peer2", "a15")) == 2 and len(main_recovery_pushes("a15")) == 1 and "home-peer2" in main_recovery_pushes("a15")[0][1], pushes())
    check("6 …and the request says the -main agent handed the item over itself", "you, the project's -main agent, handed this item to home-peer2 yourself" in main_recovery_pushes("a15")[0][1], main_recovery_pushes("a15"))
    close(15)

    # ================================================================ 7. the rework
    COLD_CALLS = []
    def cold_close(msg):
        COLD_CALLS.append(msg)
        return {"status": "ok", "text": json.dumps({"action": "close", "outcome": "done", "reason": "it looks finished", "outcome_text": "- The thing is done\n- It lives here"}), "duration_s": 0.1, "usage": {}, "note": "stub"}
    hcold_svc.COLD_RUNNER = cold_close
    set_cfg(cold_call=True)             # the cold call is ON from here, answering `close`: a peer's item must never reach it
    def still_theirs(i, to): return rd(i)["status"] == "open" and mt(i).get("mover") == to and "decision" not in (mt(i).get("needs") or []) and not mt(i).get("ask")

    # 7a. ladder off: reminder, then the -main agent, never the cold call
    cli_row("home-peer2", "idle", now0)
    put(20)
    r = hand(20, "home-peer2"); d = float(r["delivered_at"])
    tick(d + 11 * MIN, 20); drain(); d = float(ho(20)["delivered_at"])
    tick(d + 11 * MIN, 20); drain()
    check("7 ladder off: the peer's item skips the cold call: the stub was never asked, nothing closed or put to the owner, the -main agent is asked", COLD_CALLS == [] and still_theirs(20, "home-peer2") and len(main_recovery_pushes("a20")) == 1, (COLD_CALLS, mt(20), pushes()))
    close(20)

    # 7b. ladder on: ask, look, then the -main agent, never the cold call
    _cfg.CFG["ladder"] = {"enabled": True}
    put(21)
    r = hand(21, "home-peer2"); d = float(r["delivered_at"]); cli_row("home-peer2", "idle", d + 60)
    tick(d + 11 * MIN, 21); drain()
    t = time.time() + 11 * MIN + 31 * MIN
    stk(t); stk(t + 11 * MIN + 1); stk(t + 22 * MIN + 2); stk(t + 33 * MIN + 3)
    check("7 ladder on: the peer's item skips the cold call too: never asked, nothing closed or put to the owner, the -main agent asked once", COLD_CALLS == [] and still_theirs(21, "home-peer2") and len(main_recovery_pushes("a21")) == 1, (COLD_CALLS, mt(21), pushes_to("home-delta-main", "a21")))
    close(21)
    _cfg.CFG["ladder"] = {}

    # 7c. ladder off, a busy pane: the reminder goes once, no request while the turn runs, the request when it is over
    cli_row("home-peer2", "busy", now0)
    put(22)
    r = hand(22, "home-peer2"); d = float(r["delivered_at"])
    tick(d + 11 * MIN, 22); drain(); d = float(ho(22)["delivered_at"])
    check("7 a busy peer: the reminder went once", len(texts("home-peer2", "a22")) == 2 and bool(ho(22).get("reminded_at")), pushes())
    check("7 …and a pane still busy hours later gets no request to the -main agent", tick(d + 11 * MIN, 22) == [] and tick(d + 3 * 3600, 22) == [] and not main_recovery_pushes("a22") and not ho(22).get("recovery_at") and len(texts("home-peer2", "a22")) == 2, (ho(22), pushes()))
    cli_row("home-peer2", "idle", d + 12 * MIN)
    done = tick(d + 12 * MIN + 60, 22); drain()
    check("7 …the pane's turn over with nothing written: the request goes to the -main agent, once", len(main_recovery_pushes("a22")) == 1 and bool(ho(22).get("recovery_at")), (done, ho(22), pushes()))
    close(22)

    # 7d. a project with a background agent keeps the cold rung exactly as before
    cli_row("team-back", "idle", now0)
    hcold_svc.COLD_RUNNER = lambda msg: (COLD_CALLS.append(msg), {"status": "ok", "text": "no json at all here", "duration_s": 0.1, "usage": {}, "note": "stub"})[1]
    before = len(COLD_CALLS)
    item(23, project="projects/alpha", mover="team-back", handoff=H.new_record("team-back", U["team-back"], "home-front", now0 - 3600, **{"delivered_at": now0 - 3500}))
    tick(time.time() + 86400, 23); drain()
    d = float(ho(23).get("delivered_at") or 0) or time.time()
    tick(max(d, time.time()) + 86400 * 2, 23); drain()
    check("7 a project with a background agent: the cold rung is taken as before (the stub was asked)", len(COLD_CALLS) > before, (len(COLD_CALLS), ho(23)))
    close(23)

    # what the reminder claims is what takes the item (H.started): a step marked done, a work line in progress or done; a note, or a work line only defined, does not
    bef = {"status": "open", "metadata": {"owner": "o", "next": "x: a", "steps": [{"text": "x: a", "status": "open"}]}}
    check("7 the reminder's claim is true: a work line set to in progress or to done takes the hand-off, a work line only defined and a note do not",
          bool(H.started(bef, {**bef, "metadata": {**bef["metadata"], "work": [{"id": "1", "text": "t", "state": "in progress"}]}})) and bool(H.started(bef, {**bef, "metadata": {**bef["metadata"], "work": [{"id": "1", "text": "t", "state": "done"}]}}))
          and not H.started(bef, {**bef, "metadata": {**bef["metadata"], "work": [{"id": "1", "text": "t", "state": "defined"}]}}) and not H.started(bef, {**bef, "metadata": {**bef["metadata"], "next": "x: queued"}}), None)

    # 7e. the request's "what the ladder tried" follows the record: a pane that is gone before the clock runs out was never reminded (ladder off) or asked (ladder on)
    set_cfg(cold_call=False)
    cli_row("home-peer2", "idle", now0)
    put(24)
    r = hand(24, "home-peer2"); d = float(r["delivered_at"])
    no_row("home-peer2"); set_gone("home-peer2")
    done = tick(d + 2 * MIN, 24); drain()
    mp = main_recovery_pushes("a24")
    check("7 ladder off, the pane gone 2 minutes after the delivery: the request says the pane is gone and claims no reminder", done == ["a24"] and len(mp) == 1 and "What the ladder tried: the hand-off notice went to home-peer2; home-peer2's pane is gone." in mp[0][1]
          and not ho(24).get("reminded_at"), (done, mp, ho(24)))
    close(24); set_gone("home-peer2", False)
    _cfg.CFG["ladder"] = {"enabled": True}
    cli_row("home-peer2", "idle", now0)
    put(25)
    r = hand(25, "home-peer2"); d = float(r["delivered_at"])
    no_row("home-peer2"); set_gone("home-peer2")
    done = tick(d + 2 * MIN, 25); drain()
    mp = main_recovery_pushes("a25")
    check("7 ladder on, the pane gone: the request says the pane is gone and claims neither the notice sent again nor a look", len(mp) == 1 and "What the ladder tried: the hand-off notice went to home-peer2; home-peer2's pane is gone." in mp[0][1]
          and "sent again" not in mp[0][1] and "looked at" not in mp[0][1], (done, mp))
    close(25); set_gone("home-peer2", False)
    _cfg.CFG["ladder"] = {}
    # a pane that was reminded and is gone afterwards: the reminder is claimed, and the pane too
    cli_row("home-peer2", "idle", now0)
    put(26)
    r = hand(26, "home-peer2"); d = float(r["delivered_at"])
    tick(d + 11 * MIN, 26); drain(); d = float(ho(26)["delivered_at"])
    no_row("home-peer2"); set_gone("home-peer2")
    tick(d + 2 * MIN, 26); drain()
    mp = main_recovery_pushes("a26")
    check("7 reminded first and gone after: both are said", len(mp) == 1 and "went to home-peer2 and, with no work started after 10 min, one reminder; home-peer2's pane is gone." in mp[0][1], mp)
    close(26); set_gone("home-peer2", False)
    cli_row("home-peer2", "idle", now0)

    # 7f. a notice that was only queued is not said to have gone
    cli_row("home-peer2", "idle", now0)
    item(29, project="projects/delta", mover="home-peer2", handoff=H.new_record("home-peer2", U["home-peer2"], "home-peer", now0 - 3600, queued="inbox", queued_at=now0 - 3500))
    set_gone("home-peer2")
    done = tick(time.time() + 3600, 29); drain()
    mp = main_recovery_pushes("a29")
    check("7 a notice that waited in the inbox and a pane that is gone: the request says the notice was queued, not that it went", len(mp) == 1 and "What the ladder tried: the hand-off notice was queued for home-peer2; home-peer2's pane is gone." in mp[0][1], (done, mp))
    close(29); set_gone("home-peer2", False)

    # ================================================================ 8. a hander that is no front agent (the front-only hand-over rule lets any listed session hand over): the item is never returned to it
    cli_row("home-peer2", "idle", now0); cli_row("team-back", "idle", now0)
    set_cfg(cold_call=False)
    item(30, project="projects/delta", mover="home-peer2", handoff=H.new_record("home-peer2", U["home-peer2"], "team-back", now0 - 3600, **{"delivered_at": now0 - 3500}))
    check("8 a background agent of another project handing over to the front-only project's front agent is a peer hand-off", handoff_svc.handoff_peer({**rd(30), "gid": "a30"}, "home-peer2"), ho(30))
    tick(now0 + 11 * MIN, 30); drain(); d = float(ho(30)["delivered_at"])
    check("8 ladder off, after the first clock: the new mover is reminded (once), the hander told nothing", bool(ho(30).get("reminded_at")) and len(texts("home-peer2", "a30")) == 1 and not pushes_to("team-back", "a30"), (ho(30), pushes()))
    done = tick(d + 11 * MIN, 30); drain()
    mp = main_recovery_pushes("a30")
    check("8 …after the second clock the request goes to the -main agent and the mover is unchanged: the item does not go back to the hander", len(mp) == 1 and mt(30).get("mover") == "home-peer2" and ho(30).get("to") == "home-peer2" and bool(ho(30).get("recovery_at")), (done, mt(30), ho(30), mp))
    check("8 …and the hander got nothing at any step: no 'it came to you', no 'comes back to you', no request", not pushes_to("team-back", "a30"), pushes_to("team-back", "a30"))
    close(30)

    print(f"{len(ran) - len(fails)}/{len(ran)} checks passed")
    sys.exit(1 if fails else 0)



def part_request_item():
    """Scenario test for the item a handoff message files by itself - fixture data, no live store, no network, no server.

`[front] request_item_senders` (empty by default) lists agents whose handoff to another agent files one item: the first line is the title, the recipient moves it, its project is the one the board roster gives the recipient.

Covers:
  0. The key: nobody by default, a value of the wrong kind lists nobody and `config.notes` names it.
  1. The key empty: nothing is filed, and the envelope and the reply are as they were.
  2. A listed sender's handoff (sent to the agent, or passed on to it from its front agent): one item, its id in the sender's reply and in the envelope, one push in all, the record it keeps, the time the person last typed to the sender.
  3. The same handoff again: no second item, while it is open and for a day after it closed.
  4. No item for an fyi, a question, an answer, a report, a no-action note, a message naming an open item, an unlisted sender, a front recipient, a recipient of another board, a project address.
  5. A creation that fails: the message is delivered all the same, with a log line.
  6. A first line too long for a title is cut at a word; an item id and its separator are not part of the title, and a line of only an id gives way to the next line.
  7. `GET /client/requests`: exactly the fields, open and done, progress, done_hours.

    tests/run-suite handover_rules   -> exit 0 / 1"""
    import contextlib, dataclasses, io, json, logging, os, pathlib, re, sys, threading, time

    SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
    import _scratch, _instance, _stored_roles
    tmp = _scratch.mkdtemp(prefix="requestitem-"); T = pathlib.Path(tmp)
    BOARD = "https://board.example.org"
    toml = _instance.apply(_instance.base_toml())
    toml = toml.replace('session_links = "~/.local/state/salamander/fleet"', 'session_links = ""', 1); assert 'session_links = ""' in toml   # never the host's own session store
    for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"),
                     ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"), ("project_touch", f"{tmp}/touch"), ("rules", f"{tmp}/RULES.md"), ("timezone", "UTC")):
        toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
    toml = _instance.set_person(toml)
    for pat, rep in ((r'(?m)^prefixes = .*$', 'prefixes = ["[work] ", "[home] "]'), (r'(?m)^board_url = "[^"]*"', f'board_url = "{BOARD}"'),
                     (r'(?m)^base_url = "[^"]*"', f'base_url = "{BOARD}"'),
                     (r'(?m)^emails = \[[^\]]*\]', 'emails = ["oliver@example.org"]'), (r'(?m)^ui_open = true', 'ui_open = false')):
        toml, n = re.subn(pat, rep, toml); assert n == 1, pat
    toml, n = re.subn(r"(?m)^require_marks = true", "require_marks = false", toml); assert n == 1
    toml, n = re.subn(r'(?m)^transcripts = .*$', f'transcripts = ["{tmp}/transcripts"]', toml); assert n == 1   # never the host's transcripts
    (T / "stackshot.toml").write_text(toml, encoding="utf-8")
    (T / "RULES.md").write_text("# rules\n\n" + "- a rule the connector serves, long enough to count as a rulebook.\n" * 20, encoding="utf-8")
    os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off", STACKSHOT_FLEET_DIR=f"{tmp}/fleet"); os.environ.pop("STACKSHOT_URL", None)
    for d in ("store/a", "fleet/a", "state/site", "secrets", "touch", "repo", "brain/projects", "transcripts/-x"): (T / d).mkdir(parents=True)

    NAMES = ("my-front", "my-builder", "other-front", "other-builder", "plain-session")
    ID = {name: f"{d}" * 8 + f"-{d * 4}-4{d * 3}-8{d * 3}-" + d * 12 for name, d in zip(NAMES, "12345")}
    (T / "state/site/favicon.svg").write_text('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64"/>')
    (T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "testbox", "claude": "1.0.0"}))
    (T / "fleet/a/sessions.json").write_text(json.dumps({u: {"name": n, "machine": "a", "url": "", "seen": "x"} for n, u in ID.items()}))
    def page(title, agents, back):
        return {"title": title, "name": title, "org": "home", "tags": [], "type": "project", "session": title.lower(), "status": "active", "board": [], "board_row": False,
                "updated": 1, "mirror": f"https://example.invalid/{title.lower()}", "agents": agents, "back_agents": {k: agents[k] for k in back}}
    DESK, BUILDS = "Oliver's point of contact", "builds, merges and releases the code"
    (T / "store/projects.json").write_text(json.dumps({"pages": {
        "projects/alpha": page("Alpha", {"my-front": DESK, "my-builder": BUILDS}, ("my-builder",)),
        "projects/beta": page("Beta", {"other-front": DESK, "other-builder": BUILDS}, ("other-builder",))}}))
    _stored_roles.backfill((T / "store/projects.json").parent)
    now0 = time.time()
    (T / "store/a/1.json").write_text(json.dumps({"id": "1", "subject": "item one", "description": "- A thing\n- It lives here\n- Finished when it works", "status": "open",
                                                  "updated": now0 - 3600, "state_updated": now0 - 3600, "confirmed": now0 - 3600,
                                                  "metadata": {"owner": ID["other-builder"], "project": "projects/beta", "next": "other-builder: the next step", "mover": "other-builder"}}))
    (T / "store/next-id").write_text("100")
    push_log = T / "push.log"
    (T / "fakepush.py").write_text("import sys, json\na = sys.argv[1:]\nif a[:1] == ['--from']: a = a[2:]\n"
                                   f"open({str(push_log)!r}, 'a').write(json.dumps(a) + '\\n')\nprint('delivered → ' + a[0])\n")
    def pushes(): return [json.loads(l) for l in push_log.read_text().splitlines()] if push_log.exists() else []
    def settle(until=30):
        end = time.time() + until
        while time.time() < end and any(t is not threading.main_thread() and t.is_alive() and not t.daemon for t in threading.enumerate()):
            time.sleep(0.02)
    sys.path.insert(0, STACK); logging.disable(logging.INFO)
    fails = []; ran = []
    def check(name, cond, got=None):
        ran.append(name)
        if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:900]}" if got is not None else ""))

    from stackshot.core import config as _cfg
    from stackshot.web import server  # noqa: F401  — wires the hooks the services call
    from stackshot.service import messaging as _messaging
    from stackshot.service import front_turn as _front_turn
    from stackshot.service import client_reads as _client_reads
    from stackshot.service import handoff as handoff_svc
    from stackshot.service import telling
    from stackshot.fleet import clients as _clients
    from stackshot.projects import roster_read as _roster_read
    from stackshot.waits import held
    from stackshot.web import publish as _web_publish
    from stackshot.web import page_debts as _web_page_debts
    from fastmcp.exceptions import ToolError

    handoff_svc.CLI_SESSIONS = T / "cli"; (T / "cli").mkdir()
    for who in NAMES:
        _clients.register("home-test", {"uuid": ID[who], "name": who})
        (T / f"cli/{os.getpid()}-{who}.json").write_text(json.dumps({"pid": os.getpid(), "kind": "interactive", "sessionId": ID[who], "name": who, "status": "idle",
                                                                      "startedAt": int((time.time() - 7200) * 1000), "statusUpdatedAt": int(time.time() * 1000), "updatedAt": int(time.time() * 1000)}))
        held.mark_client(ID[who], who)
    _env.no_publish(); telling.PUSH = [sys.executable, str(T / "fakepush.py")]
    _web_page_debts._owing_note = lambda debtor: ""
    _cfg.CFG["router"] = {"command": [sys.executable, "-c", "pass"], "timeout_seconds": 20, "live": True}

    TYPED = int(time.time()) - 90          # when the person last typed to my-front
    (T / "state/prompts").mkdir(parents=True, exist_ok=True); (T / "state/prompts" / ID["my-front"]).write_text(f"{TYPED}\n")

    def listed(*names): _cfg.CFG["front"] = {"request_item_senders": list(names)} if names else {}
    def items():
        """The items filed since the start, by number."""
        return {int(p.stem): json.loads(p.read_text()) for p in (T / "store").glob("?/*.json") if p.stem.isdigit() and p.stem != "1"}
    def send(to, text, sender="my-front", **kw):
        """One send -> (the reply, the pushes it made, what it logged to stderr)."""
        settle(); push_log.unlink(missing_ok=True)
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            try: out = _messaging._message(to, text, sender, **kw)
            except ToolError as e: out = str(e)
            settle()
        return out, pushes(), err.getvalue()
    def same_reply(a, b): return re.sub(r"m-[0-9a-f]{8}", "M", a) == re.sub(r"m-[0-9a-f]{8}", "M", b)
    def body(pushed): return re.sub(r"m-[0-9a-f]{8}|\d{4}-\d\d-\d\d \d\d:\d\d \w+", "M", pushed[0][1]) if pushed else ""

    ASK = "Build the weekly export page\nIt needs the totals per team, as a table."

    # ---- 0. the key
    _cfg.CFG.pop("front", None)
    check("0 with no [front] table nobody is listed", _front_turn.request_item_senders() == [])
    _cfg.CFG["front"] = {"request_item_senders": "my-front"}
    check("0 a string is no list: nobody is listed and the config notes name it", _front_turn.request_item_senders() == [] and any("request_item_senders" in x for x in _cfg.notes()), _cfg.notes())
    listed("My-Front")
    check("0 names are read case-folded and a good list leaves no note", _front_turn.request_item_senders() == ["my-front"] and not any("request_item_senders" in x for x in _cfg.notes()), _cfg.notes())

    # ---- 0b. the empty key is one plain config note (a note, never a failure)
    NOFILE = "no hand-off request items are filed on this board"
    _cfg.CFG.pop("front", None)
    check("0b no line: one note says no hand-off items are filed", sum(NOFILE in x for x in _cfg.notes()) == 1, _cfg.notes())
    _cfg.CFG["front"] = {"request_item_senders": []}
    check("0b an empty list: the same one note", sum(NOFILE in x for x in _cfg.notes()) == 1, _cfg.notes())
    _cfg.CFG["front"] = {"request_item_senders": "my-front"}
    check("0b a string gets its own note and not this one", not any(NOFILE in x for x in _cfg.notes()), _cfg.notes())
    listed("my-front")
    check("0b a non-empty list: no such note", not any(NOFILE in x for x in _cfg.notes()), _cfg.notes())

    # ---- 1. the key empty
    listed()
    off_out, off_push, off_err = send("my-builder", ASK)
    check("1 nothing is filed", items() == {}, items())
    check("1 the reply and the envelope say nothing of an item", "request item" not in off_out + body(off_push) and len(off_push) == 1 and "request item" not in off_err, (off_out, off_push, off_err))

    # ---- 2. a listed sender's handoff
    listed("my-front")
    out, push, err = send("my-builder", ASK)
    new = items()
    check("2 exactly one item is filed", len(new) == 1, (out, err, list(new)))
    if len(new) != 1:
        print(f"{len(fails)} of {len(ran)} checks failed"); sys.exit(1)
    (num, item), = new.items()
    meta = item["metadata"]; rec = meta.get("request") or {}
    shown = re.search(r"request item (\S*\d+) filed for this request, moved by my-builder", out)
    check("2 the reply gives the item's id", bool(shown) and shown.group(1).endswith(str(num)), out)
    SHOWN = shown.group(1) if shown else f"s{num}"
    check("2 the envelope gives the same id", len(push) == 1 and f"[request item {SHOWN}]" in push[0][1] and ASK in push[0][1], push)
    check("2 one push in all: no notice besides the message", len(push) == 1, push)
    check("2 the title is the first line", item["subject"] == "Build the weekly export page", item["subject"])
    check("2 the recipient moves it, in the project the roster gives it", meta.get("mover") in ("my-builder", ID["my-builder"]) and meta.get("project") == "projects/alpha", meta)
    mid = re.search(r"message id (m-[0-9a-f]{8})", out).group(1)
    check("2 the record: who asked, when, which message, to whom", rec.get("by") == "my-front" and rec.get("message") == mid and rec.get("to") == "my-builder" and rec.get("hash") and set(rec) == {"by", "asked_at", "message", "to", "hash"}, rec)
    check("2 asked_at is when the person last typed to the sender", rec.get("asked_at") == TYPED, (rec.get("asked_at"), TYPED))
    check("2 a log line says it was filed", f"request item: {SHOWN} filed from message {mid}" in err, err)

    # ---- 3. the same handoff again
    out, push, err = send("my-builder", ASK)
    check("3 no second item", len(items()) == 1, list(items()))
    check("3 the reply and the envelope name the first", f"request item {SHOWN} already records this request" in out and len(push) == 1 and f"[request item {SHOWN}]" in push[0][1], (out, push))
    out, push, err = send("my-builder", "  Build the weekly   export page\n\nIt needs the totals per team, as a table.  ")
    check("3 other spacing is the same request", len(items()) == 1, list(items()))
    barrier, threads = threading.Barrier(4), []
    def race():
        barrier.wait(); _messaging._message("my-builder", "Add a dark theme to the page", "my-front")
    with contextlib.redirect_stderr(io.StringIO()):
        threads = [threading.Thread(target=race) for _ in range(4)]
        for t in threads: t.start()
        for t in threads: t.join()
        settle()
    check("3 four sends at once file one item", len(items()) == 2, [i["subject"] for i in items().values()])

    # ---- 4. messages that are no request
    before = len(items())
    def none_for(name, to, text, sender="my-front", **kw):
        out, push, err = send(to, text, sender, **kw)
        check(f"4 no item: {name}", len(items()) == before and "request item " not in out and all("[request item" not in p[1] for p in push), (out, push, err, len(items())))
    none_for("an fyi", "my-builder", "Rework the footer", fyi=True)
    none_for("a question", "my-builder", "Which colour should the header be?", question=True)
    none_for("an answer to a message", "my-builder", "Use the blue one", reply_to="m-0123abcd")
    none_for("a report", "my-builder", "Done: the export page is merged and live.")
    none_for("a no-action note", "my-builder", "FYI the build is green, no action needed")
    none_for("a message that names an open item", "other-builder", "Take over a1 and finish it")
    none_for("an unlisted sender", "my-builder", "Rework the header", sender="other-front")
    none_for("a front recipient", "other-front", "Rework the sidebar")
    none_for("a recipient the roster does not list", "plain-session", "Rework the menu")
    none_for("a project address", "projects/beta", "Rework the search box")
    _cfg.CFG["front"]["to_background_senders"] = ["my-front"]          # a message of the sender's to a front agent is passed to that project's background agent
    none_for("an answer passed on to a background agent", "other-front", "Use the green one", reply_to="m-0123abcd")
    none_for("a question passed on to a background agent", "other-front", "Which font should the page use?", question=True)
    out, push, err = send("other-front", "Rework the signup page")
    check("2 a handoff passed on to a background agent is filed for that agent, in one push", len(items()) == before + 1 and items()[max(items())]["metadata"]["request"]["to"] == "other-builder" and len(push) == 1
          and "request item " in out and _messaging._NO_ITEM_LINE not in out, (out, push, err))
    listed("my-front"); before = len(items())
    real_load = _roster_read.load_roster
    def elsewhere():
        ros = real_load()
        return dataclasses.replace(ros, entries={n: dataclasses.replace(e, board="elsewhere") if n == "other-builder" else e for n, e in ros.entries.items()})
    _roster_read.load_roster = elsewhere
    out, push, err = send("other-builder", "Rework the login page")
    _roster_read.load_roster = real_load
    check("4 no item: a recipient of another board, and the message goes, with a log line", len(items()) == before and len(push) == 1 and "of the elsewhere board" in err, (out, push, err))

    # ---- 5. a creation that fails
    from stackshot.service import create as _create_svc
    real_create = _create_svc.create_item
    def broken(**kw): raise RuntimeError("the disk is full")
    _create_svc.create_item = broken
    out, push, err = send("my-builder", "Rework the settings page")
    _create_svc.create_item = real_create
    check("5 the message is delivered all the same", out.startswith("delivered") and len(push) == 1 and "Rework the settings page" in push[0][1], (out, push))
    check("5 no item, no id, and a log line says why", len(items()) == before and "request item " not in out and "request item: FAILED" in err and "the disk is full" in err, (out, err))

    # ---- 6. a long first line
    long = "Rebuild the quarterly summary so that every team sees its own totals " * 4
    out, push, err = send("my-builder", long)
    filed = items()[max(items())]
    check("6 a long first line is cut at a word", len(items()) == before + 1 and long.startswith(filed["subject"] + " ") and len(filed["subject"]) <= 120, (filed["subject"], err))

    # ---- 6b. the title is a task title: no item id, cut at a word, a line of only an id gives way to the next
    from stackshot.service import request_item as _ri
    LIM = 80
    for name, text, want in (
            ("an id first", "proj#7 Rebuild the weekly export page\nbody", "Rebuild the weekly export page"),
            ("an id then a colon", "proj#7: Rebuild the weekly export page", "Rebuild the weekly export page"),
            ("an id then a dash", "proj#7 - Rebuild the weekly export page", "Rebuild the weekly export page"),
            ("a short id", "s12 Rebuild the weekly export page", "Rebuild the weekly export page"),
            ("a bracketed id", "[proj#7] Rebuild the weekly export page", "Rebuild the weekly export page"),
            ("a linked id", "[proj#7](https://board.example.org/?item=proj/7): Rebuild the weekly export page", "Rebuild the weekly export page"),
            ("a word that only starts like an id", "S3 buckets to rebuild the page", "S3 buckets to rebuild the page"),
            ("only an id", "proj#7\n\nRebuild the weekly export page\nmore", "Rebuild the weekly export page"),
            ("an id and a colon alone", "proj#7:\nRebuild the weekly export page", "Rebuild the weekly export page"),
            ("an empty first line", "\n\nRebuild the weekly export page", "Rebuild the weekly export page")):
        check(f"6b {name}", _ri._title(text) == want, _ri._title(text))
    longline = "proj#7: " + "Rebuild the quarterly summary so that every team sees its own totals " * 3
    got = _ri._title(longline)
    check("6b a long line after an id is cut at a word within the limit, with no id and no ellipsis",
          0 < len(got) <= LIM and "proj#7" not in got and not got.endswith(("...", "\u2026", ":", "-", ",", " ")) and longline.split(": ", 1)[1].startswith(got + " "), got)
    KO = " ".join("".join(chr(0xAC00 + 7 * i + j) for j in range(3 + i % 3)) for i in range(40))      # Korean-looking words (no Hangul in the repository)
    got = _ri._title("proj#7 " + KO)
    check("6b Korean text is cut at a word within the limit", 0 < len(got) <= LIM and KO.startswith(got + " ") and "proj" not in got, (len(got), got))
    check("6b a line with no id is as it was", _ri._title("Build the weekly export page") == "Build the weekly export page")
    check("6b an id taken out of a sentence leaves single spaces", _ri._title("Please reply to m-0123abcd about the deploy.") == "Please reply to about the deploy", _ri._title("Please reply to m-0123abcd about the deploy."))
    check("6b an upper-case id is taken out too", _ri._title("Please reply to M-0123ABCD about the deploy") == "Please reply to about the deploy", _ri._title("Please reply to M-0123ABCD about the deploy"))
    check("6b a word that only starts like an id stays", _ri._title("Rename m-0123abcdx and m-12 now") == "Rename m-0123abcdx and m-12 now", _ri._title("Rename m-0123abcdx and m-12 now"))

    # ---- 6c. a relayed message: the quoted time prefix, `Add to item N.` and a relay tag are no part of the title, and no message id is on any line a person reads
    ID_RX = re.compile(r"\bm-[0-9a-f]{8}\b|\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b")
    RELAYED = "[answer] Pat 14:39 KST original: Add to item 12. Build the monthly totals page for every team. Then tell me when it is up."
    seen_keys = set(items())
    out, push, err = send("my-builder", RELAYED)
    got = [v for k, v in items().items() if k not in seen_keys]
    check("6c the relayed message files one item", len(got) == 1, (out, err))
    if got:
        it = got[0]; m = it["metadata"]
        words = {"title": it["subject"], "next": m.get("next", ""), "description": it.get("description", "")}
        check("6c no message id or session id on the title, the next line or the description", not any(ID_RX.search(v) for v in words.values()), words)
        check("6c the title is the short request sentence", it["subject"] == "Build the monthly totals page for every team" and len(it["subject"]) <= LIM, it["subject"])
        check("6c the next line says what is asked and asks for a rewrite on the first write", "Build the monthly totals page for every team" in m["next"] and "rewrite the title and this line in one short sentence" in m["next"], m.get("next"))
        check("6c the link to the message stays in metadata.request.message", bool(ID_RX.fullmatch(str(m["request"].get("message") or ""))), m.get("request"))

    # ---- 6c2. the filed line is the mover's own: its first write rewrites it
    num6 = max(items())
    from stackshot.web.tools import update as _wt_update
    try: r = str(_wt_update.stackshot_update(item_id=re.search(r"request item (\S+) filed", out).group(1), sender="my-builder", subject="Build the monthly totals", reword={"1": "my-builder: build the totals page"}))
    except ToolError as e: r = str(e)
    check("6c2 the mover rewrites the title and the filed line", items()[num6]["subject"] == "Build the monthly totals" and items()[num6]["metadata"].get("next") == "my-builder: build the totals page", (r, items()[num6]["metadata"].get("next")))

    # ---- 6d. the report of open items that still show an id (read only)
    from stackshot.tools import internal_id_report as _iir
    fx = {"x#1": {"status": "open", "subject": "Quote of m-0123abcd", "description": "- fine\n- from message m-89abcdef", "metadata": {"next": "a: do what message m-0123abcd asks", "request": {"message": "m-0123abcd"}}},
          "x#2": {"status": "open", "subject": "Plain title", "description": "- fine", "metadata": {"next": "a: go", "ask": "Decide: session 0123abcd-0123-4abc-89ab-0123456789ab"}},
          "x#3": {"status": "completed", "subject": "Old m-0123abcd", "metadata": {}},
          "x#4": {"status": "open", "subject": "No id here", "description": "- the form m-1 is short", "metadata": {"request": {"message": "m-0123abcd"}}}}
    rows = _iir.findings(fx)
    check("6d the report lists the open items with an id on a line a person reads, by field", [(r[1]) for r in rows] == ["title", "next", "description", "ask"] and len({r[0] for r in rows}) == 2, rows)
    check("6d a closed item, a short m- word and metadata.request are left out", all(not r[0].endswith(("3", "4")) for r in rows), rows)

    # ---- 7. the list
    FIELDS = ["board", "number", "shown", "url", "title", "requested_by", "asked_at", "mover", "state", "done_at", "outcome", "progress", "progress_at", "message_id", "from_request"]
    def read(**params):
        status, _ctype, text = _client_reads._client_get("requests", params)
        return status, (json.loads(text) if status == 200 else text)
    status, got = read()
    check("7 the answer is items alone", status == 200 and list(got) == ["items"], (status, got))
    rows = {r["number"]: r for r in got["items"]}
    check("7 every item filed from a message, and no other", set(rows) == set(items()), (set(rows), set(items())))
    row = rows[num]
    check("7 exactly the fields", list(row) == FIELDS, list(row))
    check("7 an open row", row["shown"] == SHOWN and row["title"] == "Build the weekly export page" and row["requested_by"] == "my-front" and row["asked_at"] == TYPED and row["mover"] == "my-builder"
          and row["state"] == "open" and row["done_at"] is None and row["outcome"] == "" and row["progress"] == "" and row["progress_at"] is None and row["message_id"] == mid and row["from_request"] is True
          and row["url"].startswith(BOARD) and row["board"], row)
    path, = (T / "store").glob(f"?/{num}.json")
    doc = json.loads(path.read_text())
    doc["metadata"]["steps"] = [{"text": doc["metadata"]["next"], "status": "open", "by": "", "at": 0, "tag": {"text": "the table is drawn, totals next", "state": "in progress", "ts": TYPED + 30}}]
    path.write_text(json.dumps(doc))
    row = {r["number"]: r for r in read()[1]["items"]}[num]
    check("7 the latest progress line and its time", row["progress"] == "the table is drawn, totals next" and row["progress_at"] == TYPED + 30, row)
    def close(hours_ago):
        d = json.loads(path.read_text())
        d["status"] = "completed"; d["state_updated"] = d["updated"] = time.time() - hours_ago * 3600
        d["metadata"].update(outcome="done", reason="the page is live", outcome_text="The export page is live with totals per team")
        for k in ("next", "mover", "steps"): d["metadata"].pop(k, None)
        path.write_text(json.dumps(d))
    close(1)
    row = {r["number"]: r for r in read()[1]["items"]}[num]
    check("7 a done row", row["state"] == "done" and abs(row["done_at"] - (time.time() - 3600)) < 60 and row["outcome"] == "The export page is live with totals per team" and row["mover"] == "my-builder", row)
    n = len(items())
    out, push, err = send("my-builder", ASK)
    check("3 closed an hour ago: the repeat still names it", len(items()) == n and f"request item {SHOWN} already records" in out, out)
    close(30)
    check("7 closed 30 hours ago: not in the default day", num not in {r["number"] for r in read()[1]["items"]})
    check("7 done_hours widens it", num in {r["number"] for r in read(done_hours="48")[1]["items"]})
    close(200)
    check("7 done_hours stops at 168", num not in {r["number"] for r in read(done_hours="999")[1]["items"]})
    check("7 a done_hours that is no number is refused", read(done_hours="soon")[0] == 400)
    out, push, err = send("my-builder", ASK)
    check("3 closed over a day ago: a repeat files a new item", len(items()) == n + 1, (out, err))

    if fails:
        print(f"{len(fails)} of {len(ran)} checks failed"); sys.exit(1)
    print(f"all {len(ran)} checks passed")


_parts.main(__file__, "handover_rules", [("handoff_closed", part_handoff_closed, []), ("builderless_handover", part_builderless_handover, []), ("peer_handoff_clock", part_peer_handoff_clock, []), ("request_item", part_request_item, [])])
