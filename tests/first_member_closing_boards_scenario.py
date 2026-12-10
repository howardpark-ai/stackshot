"""The last first-member fallbacks, on a board of several members and on a board of one (one body, run twice: the second time with --one).

Each part below was a suite of its own; tests/_parts.py runs each in a child process of its own (a fresh interpreter, scratch folder and config), so no part sees another's state.

    tests/run-suite first_member_closing_boards  -> exit 0 / 1"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _parts


def part_several():
    # was tests/first_member_closing_scenario.py
    """Scenario test for the last first-member fallbacks, on a board of SEVERAL members (Oliver; Dana, whose front agent is `dana-main`; Eli) and on a board of one.

Covers, each on an item that is not the first member's:
  * the router's plain pass (no body, no hand-back) to Dana's front agent carries Dana's mark, not Oliver's;
  * an item moved only by Dana's front agent (no member named anywhere) is Dana's (model.item_person); so is one whose needs hold only that agent; the question asked on it is asked of Dana;
    an item no agent of a member holds is still the first member's;
  * a relay wait picked up by Dana's front agent is relayed to Dana (model.wait_owner, the migration's History words); a relay no member's agent picks up says "the item's member";
  * the relay picker: the word picked is the one the wait names, never dropped for the first member;
  * the item page's wait help line (the chases) and the wait-list subtitle name the member who relays the news;
  * on a board of one every sentence above names the one member, as before.

    tests/run-suite first_member_closing_boards  -> exit 0 / 1  (the board of several, then the board of one: the part runs a second time with --one)"""
    import os, sys, json, time, re, html
    SCR = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, SCR)
    import _messaging_names as N
    fails = []; n_checks = [0]
    def check(name, cond, got=None):
        n_checks[0] += 1
        if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:900]}" if got is not None else ""))

    SEVERAL = "--one" not in sys.argv
    T = N.setup(SEVERAL, "firstclosing-" if SEVERAL else "firstclosing1-")
    sys.path.insert(0, os.path.dirname(SCR))
    from stackshot.core import members as M
    from stackshot.model import model, member_gates as mg, migration as mig
    from stackshot.router import router_live as live
    from stackshot.web.ui import render as ui_render

    now = time.time(); H = 3600.0
    DANA = "Dana" if SEVERAL else "Oliver"          # the member Dana's front agent acts as: on a board of one, the one member
    FRONT = "dana-main"
    check("members", [p.name for p in M.members()] == (["Oliver", "Dana", "Eli"] if SEVERAL else ["Oliver"]), [p.name for p in M.members()])

    # 1. the router's plain pass
    plain = live.compose({"id": "n1", "label": "x", "who": "y", "text": "a notice"}, "projects/alpha", FRONT, "", True)
    check("router: a plain pass to a member's front agent carries that member's mark", plain.startswith(f"[for {DANA}] ") if SEVERAL else plain.startswith("[for Oliver] "), plain)
    other = live.compose({"id": "n1", "label": "x", "who": "y", "text": "a notice"}, "projects/alpha", "alpha-back", "", True)
    check("router: a plain pass to an agent no member lists carries the first member's mark", other.startswith("[for Oliver] "), other)

    # 2. item_person and the ask
    ASK = "Decide: ship it? · Recommend: yes · Stakes: none · By: no date"
    agent_only = {"mover": FRONT, "needs": ["decision"], "ask": ASK}
    check("item_person: an item moved only by a member's front agent is that member's", model.item_person(agent_only).name == DANA, model.item_person(agent_only).name)
    check("item_person: …and the question asked on it is asked of that member", mg.asked_member(agent_only) == DANA, mg.asked_member(agent_only))
    check("item_person: a session in needs that is a member's front agent names that member", model.item_person({"needs": ["decision", FRONT]}).name == DANA)
    check("item_person: an item no member's agent holds is the first member's", model.item_person({"mover": "alpha-back"}).name == "Oliver" and model.item_person({}).name == "Oliver")
    check("item_person: a line of next that names a member wins over the agent", model.item_person({"mover": FRONT, "next": "Eli: look"}).name == ("Eli" if SEVERAL else "Oliver"))

    # 3. the relay picker
    def relay(picker):
        return model.Model(model.WAITING, wait=model.Wait("relay", True, mover=picker))
    check("wait_owner: the picker is a member's front agent", model.wait_owner(relay(FRONT)) == DANA, model.wait_owner(relay(FRONT)))
    check("wait_owner: the picker is a member", model.wait_owner(relay("Eli" if SEVERAL else "Oliver")) == ("Eli" if SEVERAL else "Oliver"))
    check("wait_owner: the picker is an agent no member lists", model.wait_owner(relay("alpha-back")) == ("the item's member" if SEVERAL else "Oliver"), model.wait_owner(relay("alpha-back")))
    check("wait_owner: the picker is no one", model.wait_owner(relay("")) == ("the item's member" if SEVERAL else "Oliver"))
    check("migration: the relay's History words name the picker", mig._relay_owner({}, {}, FRONT) == DANA and mig._relay_owner({"mover": "Eli"}, {}, "") == ("Eli" if SEVERAL else "Oliver"), mig._relay_owner({}, {}, FRONT))

    # 4. the item page: the wait help (chases) and the wait-list subtitle
    def put(i, **meta):
        d = {"id": str(i), "subject": f"[home] item {i}", "description": "A thing.", "status": "open", "updated": now - 3 * H, "state_updated": now - 3 * H, "confirmed": now - 3 * H,
             "metadata": {"owner": "Oliver", "project": "projects/alpha", "needs": [], **meta}}
        (T / f"store/a/{i}.json").write_text(json.dumps(d))
    (T / "store/projects.json").write_text(json.dumps({"pages": {"projects/alpha": {"title": "Alpha", "name": "Alpha", "org": "home", "tags": [], "type": "project", "session": "oliver-front", "status": "active", "board": [], "board_open": 0}}}))
    CH = [{"at": now - 2 * H, "by": "alpha-back", "note": "asked in the PR"}]
    put(11, wait_kind="relay", wait_event="the lease", ask_by="2099-03-01", mover=FRONT, next=f"{FRONT}: read it", chases=CH)
    put(12, wait_kind="list", wait_mode="all", until="2099-03-09", mover=FRONT, next=f"{FRONT}: read it", hold=True,
        waits=[{"kind": "time", "until": "2099-03-05"}, {"kind": "relay", "event": "the lease"}])
    bd = ui_render.Board(f"{T}/store")
    plain_text = lambda h: html.unescape(re.sub(r"<[^>]+>", " ", h))
    p11, p12 = plain_text(bd.item_html("a11")), plain_text(bd.item_html("a12"))
    helps = bd.item_html("a11")
    check("page: the relay wait names who relays the news", f"news only {DANA} relays" in re.sub(r"\s+", " ", p11), p11[:600])
    check("page: the wait help line (chases) asks the member who relays", f"asks {DANA} whether to stop waiting" in helps, re.findall(r"[^<>]{0,60}whether to stop waiting", helps))
    sub = re.sub(r"\s+", " ", p12)
    check("page: the wait-list's relay line subtitle names who relays", f"news only {DANA} relays" in sub, sub[:900])
    if SEVERAL:
        check("page: no wait text names the first member", "Oliver relays" not in sub and "asks Oliver" not in helps)

    print(("FAIL " + ", ".join(fails)) if fails else f"ok first_member_closing ({n_checks[0]} checks)"); sys.exit(1 if fails else 0)


_parts.main(__file__, "first_member_closing_boards", [("several", part_several, []), ("one", part_several, ["--one"])])
