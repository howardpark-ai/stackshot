"""Creating an item and what the reply says.

Each part below was a suite of its own; tests/_parts.py runs each in a child process of its own (a fresh interpreter, scratch folder and config), so no part sees another's state.

    tests/run-suite create_replies  -> exit 0 / 1"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _parts


def part_create():
    """Scenario test for creating an item (stackshot/service/create.py, `create_item` with its `Hooks`, and the request map) — a scratch store, fake hooks, no server, no port, no network.

The create runs the write gates (service/gates.py) and the checks and notices of service/ and below (this suite replaces each on its module with a recorder) and what sits in web/ through `Hooks`, takes the item's id, saves it through the write path and tells the sessions it names, in an order that is part of what
a create means. This suite installs hooks that record each call and return what a gate that lets the write through returns, wraps the save in a recorder (which calls the real one) and holds:

  1  order          the whole sequence of a session's create, from the subject gate to the reply's last note; a create from a script (`by`) leaves out the checks of a session's own write
  2  flags          the three thread-local flags are read through the hooks: a session's write (goal, an open step, a front agent's step), a script's question (the open-question checks are skipped), the
                    terminal prompt's row (no owner-step check, no page debt, no pilot relay)
  3  the file       the item the save gets: id, clocks, who wrote it, `filed_by` for a script, the fixes recorded; the subject is stored as given, no tag added; the writer is `by` or the creator
  4  refusals       a gate that refuses stops the create before an id is taken or a file is written, and the request is remembered only after the save
  5  request map    a retry with the same request id returns the item the first call made and runs no gate; an entry whose item is gone files anew; the map is written whole and leaves no temporary file
  6  github ids     with the issue-number ids on, the id is the issue's; a GitHub that does not answer is a refusal without the queue and a temporary id with it (budget or outage), told in the reply
  7  hooks          a create without hooks installed is refused, and a hook table with a hook missing cannot be built
  8  the table      the table the server builds holds every hook, and looks each up when it is called: a patch of the owner (the nag's page_debts, a field or decision rule on its module) after the install reaches the create

    tests/run-suite create_replies        -> exit 0 / 1"""
    import dataclasses, json, os, pathlib, re, sys, threading
    SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
    import _scratch, _instance
    sys.path.insert(0, STACK); sys.path.insert(0, os.path.join(STACK, "tools"))
    tmp = _scratch.mkdtemp(prefix="wr3-create-"); T = pathlib.Path(tmp)
    toml = _instance.apply(pathlib.Path(STACK, "stackshot.example.toml").read_text(encoding="utf-8"))
    toml = toml.replace('session_links = "~/.local/state/salamander/fleet"', 'session_links = ""', 1); assert 'session_links = ""' in toml
    for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"),
                     ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"), ("project_touch", f"{tmp}/touch"), ("rules", f"{tmp}/RULES.md")):
        toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
    (T / "stackshot.toml").write_text(toml, encoding="utf-8")
    (T / "home").mkdir(); (T / "store/g").mkdir(parents=True); (T / "store/s").mkdir(parents=True); (T / "fleet").mkdir(); (T / "state").mkdir()
    os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off", HOME=str(T / "home"), STACKSHOT_FLEET_DIR=f"{tmp}/fleet"); os.environ.pop("STACKSHOT_URL", None)
    fails = []; ran = []
    def check(name, cond, got=None):
        ran.append(name)
        if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:1200]}" if got is not None else ""))

    from fastmcp.exceptions import ToolError
    from stackshot.core import store as cstore
    from stackshot.github import ghsync as gh
    from stackshot.service import answer as answer_svc, asks, create, gates, handoff as handoff_svc, mover_steps, stamp, telling, writes
    from stackshot.service import foryou_events as fyev
    cstore.STORE = T / "store"
    check("0 the module's request map sits in the instance's state folder", str(create.REQUESTS) == f"{tmp}/state/requests.json", create.REQUESTS)

    LOG = []                                                     # every hook and the save, in the order they were called: (name, args)
    class _Flags(dict):
        """The per-write marks the create reads (service/writes.py's `Marks`): `FLAGS.update(session_next=True)` turns one on there."""
        def update(self, **kw):
            writes.MARKS.now = dataclasses.replace(writes.marks(), **kw)
            super().update(**kw)
    FLAGS = _Flags(session_next=False, question=False, terminal_row=False)
    RET = {}                                                     # a hook's return value by name, where the default below is not what a case needs
    LISTY = ("gate_subject", "gate_description", "gate_goal", "gate_next", "gate_bare_urls")   # the form gates the create collects (field_gates' `*_faults`): each lists its faults
    RAISE = {}                                                   # a hook that refuses (ToolError) by name
    BORED = {"gate_options": [], "gate_needs": [], "gate_observers": [], "gate_after": [], "gate_said": [], "parse_check": "", "gate_model_args": ({}, {}), "contact_default": "",
             "gate_brief_args": ("", False), "gate_draft_args": ("", False), "gate_links_arg": None, "gate_draft_head_arg": None, "step_proof_set": "", "fallback_wait_date": ("", "", ""), "evwait_gate": "", "then_stands": "", "owner_then_default": "", "lift_ask": "", "ask_owed": "",
             "options_note": "", "actor_note": "", "gate_model": "", "after_open": False, "model_guards_on": True, "pilot_charge": ("", ""), "writer_owes": False, "pilot_relay": "",
             "tell_needed": "", "handoff_notify": "", "machine_note": "", "pr_anchor_note": "", "fmt": "<item>", "said_note": "", "form_notes": "", "similar_note": "", "nag": "", "session_id": None,
             "gate_ask": None, "gate_contact": "", "wait_alias_gate": None, "writer_charge": "", "owing_note": ""}
    def hook(name):
        def run(*a, **k):
            LOG.append((name, a, k))
            if name in LISTY:      # a form gate the create collects: it returns its faults as a list (a goal's as one text) instead of raising
                if name in RAISE: return [RAISE[name]] if name != "gate_goal" else RAISE[name]
                return RET.get(name, [] if name != "gate_goal" else "")
            if name in RAISE: raise ToolError(RAISE[name])
            if name in RET: return RET[name]
            if name == "session_id": return a[0]
            if name == "gate_ask": return a[0]
            if name == "next_put": a[0]["next"] = a[1]; return []
            if name == "pilot_charge": return ("", "")
            if name in ("wait_alias_gate",): return __import__("datetime").date(2000, 1, 1)
            return BORED.get(name)
        return run
    def flag(name):
        def run():
            LOG.append((name, (), {}))
            return FLAGS[name]
        return run
    # the write gates are service/gates.py's, not hooks: the create calls them on that module, so this suite replaces each there (the recorder above) and puts the real ones back before it imports the server
    REAL_GATES = {n: getattr(gates, n) for n in dir(gates) if n.startswith("gate_") and callable(getattr(gates, n))}
    for _n in REAL_GATES: setattr(gates, _n, hook(_n))
    # the field and decision rules are model/'s and the similar-items note is the create's, not a hook either: the create calls each on its owner, so this suite replaces each there
    # with the same recorder, under the name the order below lists it by (the owner's name without its leading underscore)
    from stackshot.model import decision_gates as _dg, field_gates as _fg
    MOVED = {"gate_subject": (_fg, "subject_faults"), "gate_recycle_item": (_fg, "_gate_recycle_item"), "gate_description": (_fg, "description_faults"), "gate_goal": (_fg, "goal_fault"),
             "gate_next": (_fg, "next_faults"), "gate_bare_urls": (_fg, "bare_url_faults"), "gate_one_decision": (_dg, "_gate_one_decision"), "gate_alternatives": (_dg, "_gate_alternatives"),
             "gate_open_question": (_dg, "_gate_open_question"), "gate_recommend_stance": (_dg, "_gate_recommend_stance"), "gate_mockup": (_dg, "_gate_mockup"),
             "gate_own_action": (_dg, "_gate_own_action"), "options_note": (_dg, "_options_note"), "actor_note": (_dg, "_actor_note"),
             "similar_note": (create, "similar_note")}
    # nor are the helpers that sit in service/: the create calls each on its owner, so the same recorder goes there
    from stackshot.service import asks, contacts, item_read, mover_steps, owner_words, wait_fixes, wait_gates, wakes
    for _m, _ns in ((item_read, ("after_open", "model_guards_on")), (wait_gates, ("anchor_wait_gate", "evwait_gate", "gate_options", "machine_note")), (asks, ("ask_owed", "gate_ask", "lift_ask", "next_put")),
                    (contacts, ("contact_default",)), (wait_fixes, ("fallback_wait_date", "record_fixes", "wait_alias_gate")), (mover_steps, ("owner_then_default", "then_stands")), (owner_words, ("said_note",))):
        MOVED.update({n: (_m, "_" + n) for n in _ns})
    MOVED.update({n: (wakes, n) for n in ("parse_wake", "wake_at")})
    REAL_MOVED = {n: getattr(m, a) for n, (m, a) in MOVED.items()}
    for _n, (_m, _a) in MOVED.items(): setattr(_m, _a, hook(_n))
    # the telling is service/telling.py's, not a hook either: the create calls each notice on that module, so this suite replaces the five it calls there with the same recorder
    REAL_TELLING = {n: getattr(telling, n) for n in ("handoff_notify", "pilot_charge", "pilot_relay", "tell_needed", "writer_charge")}
    for _n in REAL_TELLING: setattr(telling, _n, hook(_n))
    def make_hooks(**over):
        kw = {}
        for f in dataclasses.fields(create.Hooks):
            if f.name in FLAGS: kw[f.name] = flag(f.name)
            else: kw[f.name] = hook(f.name)
        kw.update(over)
        return create.Hooks(**kw)

    STEPS = ((mover_steps, "_settle_mover_on_save"), (mover_steps, "_owner_steps_on_save"), (asks, "_ask_stamp"), (handoff_svc, "handoff_on_save"), (handoff_svc, "handoff_his_over"),
             (handoff_svc, "handoff_follow"), (stamp, "_phase_stamp"), (telling, "handback_drop"), (answer_svc, "_answer_ack"))
    REAL_STEPS = [(_m, _n, getattr(_m, _n)) for _m, _n in STEPS]
    for _m, _n in STEPS: setattr(_m, _n, lambda *a, **k: None)
    writes.install(writes.Steps(search_touch=lambda gid: None))
    fyev._foryou_on_save = fyev._landed_on_save = lambda *a, **k: None      # the For you and Landed lists are service/foryou_events.py's: a save calls them there, so the stubs are set there
    real_save = writes.save
    def save(gid, item, **kw):
        LOG.append(("save", (gid,), dict(kw, subject=item.get("subject"), had_id=item.get("id"))))
        return real_save(gid, item, **kw)
    writes.save = save

    OWNER = "wr3-session"
    DESC = "- Goal: Done when the thing is done\n- A second bullet"
    def mk(**kw):
        base = dict(subject="[home] a thing to do", description=DESC, project="projects/alpha", owner=OWNER, next=f"{OWNER}: begin")
        base.update(kw)
        LOG.clear()
        return create.create_item(**base)
    def names(skip=()):
        return [n for n, _a, _k in LOG if n not in skip]
    def called(name): return [(a, k) for n, a, k in LOG if n == name]
    def rd(gid): return json.loads((T / "store" / gid[0] / f"{gid[1:]}.json").read_text(encoding="utf-8"))
    def files(): return sorted(f"{p.parent.name}{p.name}" for p in (T / "store").glob("*/*.json"))

    create.install(make_hooks())

    # ---------------------------------------------------------------- 1. order
    FLAGS.update(session_next=True)
    gid, reply = mk()
    FLAG_READS = ("session_next", "question", "terminal_row")
    got = names(skip=FLAG_READS)
    check("1 the whole order of a session's create, from the subject gate to the last note of the reply", got == [
        "gate_subject", "gate_recycle_item", "gate_description", "gate_goal", "gate_next", "gate_bare_urls", "gate_options", "session_id", "gate_said", "wait_alias_gate", "gate_model_args",
        "gate_waits", "contact_default", "gate_brief_args", "gate_happened_args", "gate_draft_args", "gate_links_arg", "gate_draft_head_arg", "owing_note", "next_put", "gate_step_gap", "evwait_gate", "then_stands", "owner_then_default", "gate_metadata", "lift_ask", "ask_owed", "gate_one_decision", "gate_alternatives",
        "gate_open_question", "gate_recommend_stance", "gate_mockup", "gate_own_action", "gate_brief_owed", "options_note", "actor_note", "gate_model", "anchor_wait_gate", "gate_owner_step", "model_guards_on",
        "gate_front_step", "gate_door_item", "record_fixes", "save", "pilot_charge", "owed_mark", "tell_needed", "handoff_notify", "publish", "pr_anchor_note", "machine_note", "fmt", "said_note", "form_notes",
        "similar_note", "nag"], got)
    check("1 …and the reply opens with the created line, then the item as get shows it", reply.startswith(f"created {gh.shown(gid)} — it is being published to the board (") and "<item>" in reply, reply[:200])
    check("1 a create that files the item takes the page debt: the creator is charged for it (the pilot gives no keeper)", called("owed_mark")[0][0] == ("projects/alpha", OWNER, gid), called("owed_mark"))
    gid_s, _ = mk(by="a script (a script on box-a)", subject="[home] a script's item")
    got_s = names(skip=FLAG_READS)
    check("1 a script's create (by=…) skips the goal, the front-agent step and the page-debt checks of a session's write", not {"gate_goal", "gate_front_step", "owing_note"} & set(got_s), got_s)
    check("1 …and still runs the gates every create runs, and the save", {"gate_subject", "gate_description", "gate_next", "gate_model", "gate_owner_step", "save"} <= set(got_s), got_s)
    check("1 …and the script's nag is the empty one (no creator to nag)", called("nag")[0][0] == ("",), called("nag"))
    check("1 a script's filing charges no one when the pilot names no keeper (no mark, no relay)", not called("owed_mark") and not called("pilot_relay"), got_s)
    FLAGS.update(session_next=False)
    gid_n, _ = mk()
    check("1 a write that is not a session's own (no flag) is not judged by the goal, the open step or the front-agent checks", not {"gate_goal", "gate_front_step"} & set(names()), names())

    # ---------------------------------------------------------------- 2. flags
    FLAGS.update(session_next=True)
    mk()
    check("2 a session's write is judged by the goal check once the flag (service/writes.py's) is on", "gate_goal" in names() and writes.session_next() is True, names())
    try: mk(next=""); RAISE_NO_STEP = None
    except ToolError as e: RAISE_NO_STEP = str(e)
    check("2 a session's create with no step in next is refused with the open-step text (N6)", RAISE_NO_STEP is not None and RAISE_NO_STEP.startswith("Refused: the new item has no open step in next"), RAISE_NO_STEP)
    FLAGS.update(session_next=False)
    mk(next="")
    check("2 …and the same create is not refused when the write is no session's", True)
    FLAGS.update(question=True)
    mk()
    check("2 a script's question skips the open-question and the stance checks", "gate_open_question" not in names() and "gate_recommend_stance" not in names() and "gate_mockup" in names(), names())
    FLAGS.update(question=False)
    FLAGS.update(terminal_row=True)
    RET["pilot_charge"] = ("stew-session", "name")
    RET["writer_owes"] = True
    RET["pilot_relay"] = "\n(relayed)"
    gid_t, rep_t = mk(by="a script (a script on box-a)")
    n_t = names(skip=FLAG_READS)
    check("2 the terminal prompt's row skips the owner-step check", "gate_owner_step" not in n_t, n_t)
    check("2 …owes no page: no one is charged, no mark, no pilot relay, no writer charge", not {"owed_mark", "pilot_relay", "writer_charge"} & set(n_t), n_t)
    check("2 …and the reply carries no relay line", "(relayed)" not in rep_t, rep_t)
    FLAGS.update(terminal_row=False)
    RET["writer_owes"] = False
    gid_p, rep_p = mk()
    n_p = names(skip=FLAG_READS)
    check("2 without the row flag, a keeper who must account for the page gets the relay", "pilot_relay" in n_p and "(relayed)" in rep_p, (n_p, rep_p))
    check("2 …and the page debt is marked on the keeper, not on the creator", called("owed_mark")[0][0] == ("projects/alpha", "stew-session", gid_p), called("owed_mark"))
    RET["writer_owes"] = True; RET["pilot_charge"] = ("stew-session", "name"); RET["writer_charge"] = "\n(charged)"
    gid_w, rep_w = mk()
    check("2 a keeper named by name, with the writer owing and no script: the writer is charged, not the keeper", "writer_charge" in names() and "owed_mark" not in names() and "(charged)" in rep_w, (names(), rep_w))
    RET.pop("pilot_charge"); RET.pop("writer_owes"); RET.pop("pilot_relay"); RET.pop("writer_charge")

    # ---------------------------------------------------------------- 3. the file
    FLAGS.update(session_next=True)
    import time
    t0 = time.time()
    gid, rep = mk(subject="[home] the item", priority="p2", due="2030-01-02", owner_name="Wr3 Title")
    it = rd(gid)
    sv = called("save")[0]
    check("3 the item's id is the next one in the store, without its letter", gid == gid[0] + it["id"] and it["id"].isdigit(), (gid, it["id"]))
    check("3 the save gets the new id and the creator as the writer", sv[0] == (gid,) and sv[1]["writer"] == OWNER and sv[1]["had_id"] == it["id"], sv)
    check("3 the clocks are set together: updated, state_updated and confirmed", t0 - 1 <= it["updated"] and it["updated"] == it["state_updated"] == it["confirmed"], it)
    check("3 the metadata holds the creator, the project and the fields given", it["metadata"].get("owner") == OWNER and it["metadata"]["project"] == "projects/alpha" and it["metadata"].get("priority") == "p2" and it["metadata"].get("due") == "2030-01-02" and it["metadata"].get("owner_name") == "Wr3 Title", it["metadata"])
    check("3 the item is open and has no filed_by", it["status"] == "open" and "filed_by" not in it, it)
    gid_b, _ = mk(by="a script (a script on box-a)", subject="[home] filed by a script", extra={"terminal_prompt": "wr3"})
    it_b = rd(gid_b); sv_b = called("save")[0]
    check("3 a script's item is saved under the script's name, records it as filed_by, and carries the route's own marks", sv_b[1]["writer"] == "a script (a script on box-a)" and it_b["filed_by"] == "a script (a script on box-a)" and it_b["metadata"].get("terminal_prompt") == "wr3" and it_b["metadata"]["owner"] == OWNER, (sv_b, it_b))
    gid_p, _ = mk(subject="no prefix at all")
    check("3 a subject with no tag is stored as given: no tag is put before it, and the project is not asked for one", rd(gid_p)["subject"] == "no prefix at all", rd(gid_p)["subject"])
    gid_q, _ = mk(subject="[home] already scoped")
    check("3 …and one that still opens with a tag of the instance's list is stored as written", rd(gid_q)["subject"] == "[home] already scoped", names())
    gid_r, _ = mk(subject="no prefix at all", by="a script (a script on box-a)")
    check("3 …a script's subject is left as given too", rd(gid_r)["subject"] == "no prefix at all", names())
    gid_f, _ = mk(fixes=[("front-mover", "tok", "line")])
    check("3 what a tool wrapper fixed is passed to the record before the save", names().index("record_fixes") < names().index("save") and called("record_fixes")[0][0][1] == [("front-mover", "tok", "line")], called("record_fixes"))
    RET["contact_default"] = "wr3-main"
    gid_c, _ = mk()
    check("3 the contact defaults to the hook's answer when none is named", rd(gid_c)["metadata"].get("contact") == "wr3-main", rd(gid_c)["metadata"])
    RET.pop("contact_default")
    RET["gate_contact"] = "wr3-named"
    gid_c2, _ = mk(contact="wr3-named")
    check("3 …and a named contact is checked by the gate and stored", rd(gid_c2)["metadata"].get("contact") == "wr3-named" and called("gate_contact") and not called("contact_default"), (called("gate_contact"), rd(gid_c2)["metadata"]))
    RET.pop("gate_contact")
    RET["gate_needs"] = ["decision"]
    gid_d, _ = mk(needs=["decision"], ask="Which one?")
    check("3 needs are gated and stored", rd(gid_d)["metadata"].get("needs") == ["decision"] and called("gate_needs")[0][0][0] == ["decision"], rd(gid_d)["metadata"])
    RET.pop("gate_needs")
    try: mk(anchors=["https://example.invalid/x"]); anc = None
    except ToolError as e: anc = str(e)
    check("3 anchors belong to the project: a create with them is refused before the item is made", anc is not None and anc.startswith("Refused: anchors belong to the project") and "save" not in names(), (anc, names()))
    import datetime as dt
    from stackshot.projects import pages as _pages
    def parse_wake(v):
        if not re.fullmatch(r"\d{4}-\d\d-\d\d(T\d\d:\d\d)?", v): raise ToolError("Refused: no date")
        return v
    def wake_at(v):
        d = dt.datetime.fromisoformat(v if "T" in v else v + "T09:00")
        return d.replace(tzinfo=_pages.zone_now().tzinfo)
    RET["parse_wake"] = None
    real_wakes = wakes.parse_wake, wakes.wake_at
    wakes.parse_wake = lambda v: (LOG.append(("parse_wake", (v,), {})), parse_wake(v))[1]
    wakes.wake_at = lambda v: (LOG.append(("wake_at", (v,), {})), wake_at(v))[1]
    past = "2000-01-01"
    try: mk(until=past); up = None
    except ToolError as e: up = str(e)
    check("3 an until in the past is refused with the zone's name", up is not None and up.startswith("Refused: until must be in the future ("), up)
    try: mk(until="next friday"); up2 = None
    except ToolError as e: up2 = str(e)
    check("3 …and one that is no date is refused with its form", up2 is not None and up2.startswith("Refused: until is YYYY-MM-DD or YYYY-MM-DDTHH:MM (") and "'next friday'" in up2, up2)
    far = (dt.date.today() + dt.timedelta(days=3)).isoformat()
    gid_u, _ = mk(until=far, wait_kind="")
    check("3 an until in the future is passed to the model's arguments as given and judged against the cap", called("gate_cap") and called("gate_model_args")[0][0][0]["until"] == far, (called("gate_cap"), called("gate_model_args")))
    wakes.parse_wake, wakes.wake_at = real_wakes
    # the writer is `by or owner`, and the writer charge is made without `loose` (the page debt of a create is the strict one)
    RET["pilot_charge"] = ("stew-session", "name"); RET["writer_owes"] = True; RET["writer_charge"] = "\n(charged)"
    RET["gate_model_args"] = ({"mover": "wr3-back"}, {})
    gid_lw, _ = mk()
    wc = called("writer_charge")
    check("3 a session's create charges its page debt with loose=False, to the creator, naming the item and the keeper", len(wc) == 1 and wc[0][1].get("loose") is False and wc[0][0] == ("projects/alpha", gid_lw, OWNER, "stew-session", "created"), wc)
    gh_o = called("gate_handoff")
    check("3 …and a hand-off at creation is gated for the creator as the writer when no script filed it", len(gh_o) == 1 and gh_o[0][0][3] == OWNER, gh_o)
    RET["writer_owes"] = False; RET["pilot_charge"] = ("stew-session", "name")
    gid_sw, _ = mk(by="a script (a script on box-a)")
    gh_s = called("gate_handoff")
    check("3 a script's create gates the hand-off for the script, not for the creator (by or owner)", len(gh_s) == 1 and gh_s[0][0][3] == "a script (a script on box-a)", gh_s)
    check("3 …and its save and its pilot charge name the script too, and no writer charge is made for a script", called("save")[0][1]["writer"] == "a script (a script on box-a)" and called("pilot_charge")[0][0][1] == "a script (a script on box-a)" and not called("writer_charge"), (called("save"), called("pilot_charge")))
    RET.pop("pilot_charge"); RET.pop("writer_owes"); RET.pop("writer_charge"); RET.pop("gate_model_args")

    # ---------------------------------------------------------------- 4. refusals
    before_files = files()
    for hook_name in ("gate_subject", "gate_description", "gate_next", "gate_model", "gate_front_step", "gate_handoff"):
        RAISE[hook_name] = f"Refused: {hook_name}"
        LOG.clear()
        try:
            if hook_name == "gate_handoff":
                RET["gate_model_args"] = ({"mover": "wr3-back"}, {})      # a hand-off at creation: the model's arguments name a mover
                mk(request_id=f"rid-{hook_name}")
            else:
                mk(request_id=f"rid-{hook_name}")
            out = None
        except ToolError as e: out = str(e)
        RAISE.pop(hook_name); RET.pop("gate_model_args", None)
        check(f"4 a refusal by {hook_name} reaches the caller as it is", out == f"Refused: {hook_name}", out)
        check(f"4 …writes no file, takes no id and remembers no request", files() == before_files and "save" not in names() and f"rid-{hook_name}" not in create._requests(), (files(), before_files, names()))
    check("4 the checks that come after a gate do not run once it refuses (the save, the telling, the publish)", not {"save", "tell_needed", "publish"} & set(names()), names())
    # a page debt never refuses a create: the hook's line goes into the reply, between the telling and the nag, and the item is made
    RET["owing_note"] = "\nThis write went through. Still owed by you: projects/alpha (since s1, 3 h ago); it stays owed until the page's Current state is edited."
    before_ids = set(files())
    gid_o, reply_o = mk(request_id="rid-owing")
    RET.pop("owing_note")
    check("4 a page debt refuses no create: the item is made and the reply carries the hook's line just before the nag", "save" in names() and set(files()) != before_ids and "\nThis write went through. Still owed by you: projects/alpha" in reply_o, reply_o[-300:])
    RAISE["gate_subject"] = "Refused: first"
    try: mk(); stop = None
    except ToolError: stop = names()
    RAISE.pop("gate_subject")
    check("4 the first gate is the subject's: nothing is called before it", [n for n in stop if n not in FLAG_READS][:1] == ["gate_subject"], stop)
    check("4 …the other form gates run on past it (one refusal holds them all), and the write is not saved", {"gate_description", "gate_next", "gate_said"} <= set(stop) and "save" not in stop, stop)

    # admission (service/admission.py): an item nothing names a mover for is stored with the project's least-loaded builder; a failed admission leaves the derived default and never refuses the create
    import io, contextlib
    real_fb, real_place = create._telling.fallback_mover, create._admission.place_new
    asked = []
    def fake_place(meta, now=None):
        asked.append(meta.get("project")); meta["mover"] = "wr3-aux"; return "wr3-aux"
    import types
    real_model_of = create._item_read._model_of
    create._item_read._model_of = lambda item: types.SimpleNamespace(state=create._model.ALIVE, mover="wr3-back")
    create._telling.fallback_mover = lambda project: "wr3-back"; create._admission.place_new = fake_place
    LOG.clear(); before_ids = set(files())
    gid_ad, _ = mk()
    check("4b a create that names no mover asks admission for the project's builder, once", asked == ["projects/alpha"], asked)
    create._admission.place_new = lambda meta, now=None: (_ for _ in ()).throw(OSError("store unreadable"))
    err = io.StringIO()
    with contextlib.redirect_stderr(err):
        LOG.clear(); gid_ad2, _ = mk()
    check("4b an admission that fails refuses nothing: the item is made and the line goes to stderr", "save" in names() and "admission not asked: OSError" in err.getvalue(), (names(), err.getvalue()))
    create._telling.fallback_mover, create._admission.place_new, create._item_read._model_of = real_fb, real_place, real_model_of

    # ---------------------------------------------------------------- 5. request map
    real_remember = create._remember_request
    def remember(rid, gid):
        LOG.append(("remember_request", (rid, gid), {}))
        return real_remember(rid, gid)
    create._remember_request = remember
    LOG.clear()
    gid1, rep1 = mk(request_id="rid-one")
    check("5 the first call files the item and remembers the request right after the save, before the page debt is charged", names().index("save") + 1 == names().index("remember_request") < names().index("pilot_charge") and create._requests().get("rid-one") == gid1, (names(), create._requests()))
    create._remember_request = real_remember
    n_before = len(files())
    gid2, rep2 = mk(request_id="rid-one", subject="[home] a different subject")
    check("5 a retry with the same request id returns the same item, files nothing and runs no gate", gid2 == gid1 and len(files()) == n_before and not {n for n in names()} - {"fmt", "nag"} , (gid2, names()))
    check("5 …and its reply says so, then shows the item", rep2.startswith(f"already created as {gh.shown(gid1)} (same request_id).\n<item>"), rep2)
    (T / "store" / gid1[0] / f"{gid1[1:]}.json").unlink()
    gid3, _ = mk(request_id="rid-one")
    check("5 an entry whose item is gone is no previous entry: the item is filed anew and the map is rewritten", gid3 != gid1 and create._requests().get("rid-one") == gid3, (gid3, create._requests()))
    errs = []
    def race(i):
        try: create._remember_request(f"map-race-{i}", f"s{9000 + i}")
        except Exception as e: errs.append(e)
    ths = [threading.Thread(target=race, args=(i,)) for i in range(12)]
    [t.start() for t in ths]; [t.join() for t in ths]
    mp = create._requests()
    check("5 twelve writers at once leave every entry in the map", not errs and all(mp.get(f"map-race-{i}") == f"s{9000 + i}" for i in range(12)), (errs, mp))
    check("5 …and no temporary file beside it", not [f for f in os.listdir(create.REQUESTS.parent) if f.startswith(".requests.json.")], os.listdir(create.REQUESTS.parent))
    create.REQUESTS.write_text("not json", encoding="utf-8")
    check("5 a map that does not read is an empty one", create._requests() == {}, create._requests())

    # ---------------------------------------------------------------- 6. github ids
    real = {n: getattr(gh, n) for n in ("issue_ids", "allocate", "allocate_local", "enabled", "letter")}
    GH = {"ids": True, "enabled": True, "alloc": None, "n": 700}
    gh.issue_ids = lambda: GH["ids"]; gh.enabled = lambda: GH["enabled"]
    def allocate(item, names=None, store=None, gh=None, max_wait=None):
        LOG.append(("allocate", (item.get("subject"), dict(names or {})), {"max_wait": max_wait}))
        if GH["alloc"]: raise GH["alloc"]
        GH["n"] += 1
        return GH["n"]
    gh.allocate = allocate; gh.allocate_local = lambda store=None: "a-tmp-1"
    try:
        gid_g, rep_g = mk()
        check("6 with the issue-number ids on, the item takes the issue's number, asked for before the file with a short wait", gid_g == f"{gh.letter()}701" and called("allocate")[0][1]["max_wait"] == gh.CREATE_WAIT and names().index("allocate") < names().index("save"), (gid_g, names()))
        check("6 …and the file is that item's", rd(gid_g)["id"] == "701", rd(gid_g))
        GH["alloc"] = gh.GitHubDown(503, "503")
        GH["enabled"] = False
        try: mk(); down = None
        except ToolError as e: down = str(e)
        check("6 GitHub not answering, with no queue to carry the create later, is a refusal that says to try again", down is not None and down.startswith("Refused: GitHub did not answer (HTTP 503: 503)") and "try again in a minute" in down, down)
        n_f = len(files())
        GH["enabled"] = True
        gid_l, rep_l = mk()
        check("6 …with the queue it takes a temporary id and the reply says so", gid_l == "a-tmp-1" and "is a temporary id: the item takes its issue number when GitHub is back" in rep_l and "GitHub did not answer (HTTP 503: 503)" in rep_l, rep_l)
        GH["alloc"] = gh.GitHubBudget(60, 120.0, "writes")
        gid_m, rep_m = mk()
        check("6 …and a spent hour's budget has its own words", "GitHub is taking no new write right now" in rep_m and "when GitHub has room" in rep_m, rep_m)
        GH["alloc"] = gh.GitHubError(422, "422")
        try: mk(); refused = None
        except ToolError as e: refused = str(e)
        check("6 GitHub refusing the issue is a refusal naming why", refused is not None and refused.startswith("Refused: GitHub refused the issue for this item (HTTP 422: 422)"), refused)
    finally:
        for n, f in real.items(): setattr(gh, n, f)

    # ---------------------------------------------------------------- 7. hooks
    create.install(None)
    try: mk(); bare = None
    except RuntimeError as e: bare = str(e)
    check("7 a create with no hooks installed is refused, naming the install", bare is not None and "no hooks installed" in bare, bare)
    try: create.Hooks(**{f.name: None for f in dataclasses.fields(create.Hooks)[:-1]}); short = None
    except TypeError as e: short = str(e)
    check("7 a hook table with a hook missing cannot be built", short is not None, short)
    check("7 the table holds neither a flag (service/writes.py's) nor a notice (service/telling.py's)", not (({"session_next", "question", "terminal_row"} | set(REAL_TELLING)) & {f.name for f in dataclasses.fields(create.Hooks)}), sorted(f.name for f in dataclasses.fields(create.Hooks)))

    # ---------------------------------------------------------------- 8. the table the server builds
    # The server's own table, not this suite's: a hook is looked up when it is called, so a suite that replaces the owner's function after the install still reaches the create.
    for _n, _f in REAL_GATES.items(): setattr(gates, _n, _f)      # the real write gates back, as the server imports them
    for _n, _f in REAL_MOVED.items(): setattr(MOVED[_n][0], MOVED[_n][1], _f)      # and the real field and decision rules, the similar-items note
    for _m, _n, _f in REAL_STEPS: setattr(_m, _n, _f)      # and the real steps of a save
    for _n, _f in REAL_TELLING.items(): setattr(telling, _n, _f)      # and the real notices
    from stackshot.web import server, page_debts
    tbl = create._hooks()
    check("8 no write gate is a hook of the create: the create calls each on service/gates.py, where a suite patches it", not ({f.name for f in dataclasses.fields(create.Hooks)} & set(REAL_GATES)) and len(REAL_GATES) >= 25, sorted(REAL_GATES))
    check("8 the server's table has every hook the create names", {f.name for f in dataclasses.fields(create.Hooks)} == {f.name for f in dataclasses.fields(tbl)}, None)
    real_nag = page_debts._nag
    page_debts._nag = lambda owner="": f"<nag for {owner!r}>"
    try: via_table = tbl.nag("wr3-owner")
    finally: page_debts._nag = real_nag
    check("8 the nag is page_debts' own function looked up at each call (a patch of its owner after the install reaches the create)", via_table == "<nag for 'wr3-owner'>", via_table)
    real_gate = _fg.subject_faults
    def _patched_gate(*a, **k): raise ToolError("<patched gate>")
    _fg.subject_faults = _patched_gate
    try: mk(); via_gate = None
    except ToolError as e: via_gate = str(e)
    finally: _fg.subject_faults = real_gate
    n_mv = len(MOVED)
    check("8 the field and decision rules and the helpers below web/ are called on their modules at each call (a suite's patch of the owner reaches the create), and none is a hook", via_gate == "<patched gate>" and not ({f.name for f in dataclasses.fields(create.Hooks)} & set(MOVED)) and n_mv >= 15, sorted(MOVED))

    writes.save = real_save
    print(f"create scenario: {len(ran) - len(fails)}/{len(ran)} checks")
    if fails: print(f"FAILED {len(fails)}"); sys.exit(1)
    print(f"ok: create scenario, {len(ran)} checks")


def part_create_job_alert():
    """A create that names a failing scheduled job says so: the create tool's reply gains one line when the title or description names a unit with a pending or open failure alert, on this board or on
another board of the machine that the caller is a member of.

    tests/run-suite create_replies"""
    from _create_env import T, attempt, check, created, finish, json, time      # its import puts the checkout on the path
    from stackshot.core import boards as _boards, config as _cfg
    from stackshot.web.tools import create as _wt_create
    from stackshot.service import job_alert as _job_alert

    WHO = "oliver@example.org"
    MARK = "(job alert: "
    _cfg.CFG.setdefault("job_alert", {})["intervals"] = {"night-report.service": "once"}      # this one's item opens at once; every other unit waits out its grace period, pending


    def make(subject, description="- Goal: the report is back\n- Done when it runs"):
        return _wt_create.stackshot_create(subject=subject, description=description, project="projects/alpha", sender="home-front", mover="team-back", next="team-back: read the journal")


    def line(reply):
        got = [ln for ln in reply.splitlines() if ln.startswith(MARK)]
        return got[0] if len(got) == 1 else ("" if not got else f"{len(got)} lines: {got}")


    def failed(unit, host="box-a"):
        return _job_alert._jobalert_failed_post("a", {"unit": unit, "host": host, "time": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "project": "projects/alpha"})


    check("nothing is failing: no line", line(make("Fix the disk-sweep job")) == "")

    # ---- this board, pending
    code, got = failed("disk-sweep.service")
    check("the failure is held pending", code == 200 and got["action"] == "pending", got)
    out = make("Fix disk-sweep.service on the build box")
    check("the create succeeds", created(out), out)
    check("a pending alert, named with .service in the title",
          line(out) == "(job alert: disk-sweep.service on box-a has failed and its alert item is about to be filed on this board: check that alert before working the same fix)", out)
    check("named without .service", "disk-sweep.service on box-a has failed" in line(make("Fix the disk-sweep job")))
    out = make("Fix the nightly cleanup", "- Goal: the cleanup is back\n- Done when disk-sweep.service passes")
    check("named in the description only", "disk-sweep.service on box-a" in line(out), out)
    check("a name before a colon", "disk-sweep.service" in line(make("Fix disk-sweep: it fails every night")))
    check("a name at the end of a sentence","disk-sweep.service" in line(make("Fix the cleanup", "- Goal: repair disk-sweep.\n- Done when it runs")))
    for other in ("disk-sweeper", "old-disk-sweep", "disk-sweep.timer", "disk-sweep-2.service", "disk sweep"):
        check(f"{other} is another name", line(make(f"Fix the {other} job")) == "", other)

    # ---- this board, an open item, then closed
    code, got = failed("night-report.service")
    check("the one-shot unit's item opens", code == 200 and got["action"] == "opened", got)
    alert, mover = got["item"], got["mover"]
    out = make("Fix night-report")
    check("an open alert names the item and its mover",
          line(out) == f"(job alert: night-report.service on box-a already has a failure alert, {alert} on this board, moved by {mover}: check that alert before working the same fix)", out)
    code, got = _job_alert._jobalert_ok_post("a", {"unit": "night-report.service", "host": "box-a", "time": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())})
    check("the good run closes it", code == 200 and got["closed"] == [alert], got)
    out = make("Fix night-report again")
    check("a closed alert adds no line", created(out) and line(out) == "", out)

    # ---- another board
    beta = T / "boards" / "beta"
    (beta / "store" / "g").mkdir(parents=True)
    (beta / "state" / "job_alert").mkdir(parents=True)
    (beta / "stackshot.toml").write_text(f'[paths]\nstore = "{beta}/store"\nstate = "{beta}/state"\n', encoding="utf-8")


    def other_item(n, unit, status="open"):
        (beta / "store" / "g" / f"{n}.json").write_text(json.dumps({"id": str(n), "subject": f"Fix {unit} on box-b", "description": "- private words of the other board", "status": status,
                                                                     "metadata": {"job_alert": f"{unit} on box-b", "job_alert_unit": unit, "job_alert_host": "box-b", "mover": "beta-builder"}}), encoding="utf-8")


    other_item(12, "mail-fetch.service")
    other_item(13, "old-export.service", status="completed")
    (beta / "state" / "job_alert" / "p.json").write_text(json.dumps({"unit": "index-build.service", "host": "box-b", "project": "projects/other", "machine": "b", "first": "2099-06-08T01:00:00Z",
                                                                     "last": "2099-06-08T01:00:00Z", "count": 1, "runs": ["2099-06-08T01:00:00Z"]}), encoding="utf-8")
    members = T / "members.json"
    _cfg.CFG["board_create"] = {"boards_dir": str(T / "boards")}
    _cfg.CFG["behind_frontdoor"] = {"members_file": str(members), "board_name": "alpha"}
    _wt_create._oauth._who = lambda: WHO


    def member_of(*boards):
        members.write_text(json.dumps({"oliver": {"boards": list(boards), "emails": [WHO]}}), encoding="utf-8")


    member_of("alpha", "beta")
    check("the other board is listed", [b.name for b in _boards.listing()[0]] == [_boards.MAIN, "beta"], _boards.listing())
    out = make("Fix mail-fetch")
    check("an open alert on another board names its item and mover",
          line(out) == "(job alert: mail-fetch.service on box-b already has a failure alert, beta#12 on board beta, moved by beta-builder: check that alert before working the same fix)", out)
    check("nothing else of the other board's item is shown", "private words" not in out, out)
    out = make("Fix index-build")
    check("a pending alert on another board names that board", "index-build.service on box-b has failed and its alert item is about to be filed on board beta" in line(out), out)
    out = make("Fix old-export")
    check("a closed alert on another board adds no line", created(out) and line(out) == "", out)
    out = make("Fix mail-fetch and index-build and disk-sweep")
    check("several alerts share the one line", all(u in line(out) for u in ("mail-fetch.service", "index-build.service", "disk-sweep.service")), out)

    # ---- a caller who is not on the other board
    member_of("alpha")
    for unit in ("mail-fetch", "index-build"):
        out = make(f"Fix {unit}")
        check(f"not on the board: nothing of its {unit} alert", created(out) and line(out) == "" and "beta" not in out, out)
    check("not on the board: this board's alert is still said", "disk-sweep.service" in line(make("Fix disk-sweep")))
    member_of("alpha", "beta")
    _wt_create._oauth._who = lambda: ""
    out = make("Fix mail-fetch")
    check("no signed-in caller: nothing of another board", created(out) and line(out) == "" and "beta" not in out, out)
    _wt_create._oauth._who = lambda: WHO

    # ---- the main board seen from another one: only its state folder is known (`[board_create] main_state`)
    main_state = T / "main-board" / "state"
    (main_state / "job_alert").mkdir(parents=True)
    (main_state / "job_alert" / "p.json").write_text(json.dumps({"unit": "feed-pull.service", "host": "box-c", "project": "projects/other", "machine": "c", "first": "2099-06-08T01:00:00Z",
                                                                  "last": "2099-06-08T01:00:00Z", "count": 1, "runs": ["2099-06-08T01:00:00Z"]}), encoding="utf-8")
    _cfg.CFG["board_create"]["main_state"] = str(main_state)
    member_of("alpha", "main")
    out = make("Fix feed-pull")
    check("a pending alert of the main board is named", "feed-pull.service on box-c has failed and its alert item is about to be filed on board main" in line(out), out)
    member_of("alpha", "beta")
    out = make("Fix feed-pull")
    check("not on the main board: nothing of its alert", created(out) and line(out) == "", out)

    # ---- the main board's filed item: its config sits beside the boards folder and names the same state folder as `main_state`
    main_dir = T / "main-board"
    (main_dir / "boards").mkdir()
    (main_dir / "store" / "g").mkdir(parents=True)
    (main_dir / "stackshot.toml").write_text(f'[paths]\nstore = "{main_dir}/store"\nstate = "{main_state}"\n[behind_frontdoor]\nboard_name = "hq"\n', encoding="utf-8")
    (main_dir / "store" / "g" / "21.json").write_text(json.dumps({"id": "21", "subject": "Fix photo-sync.service on box-c", "status": "open",
                                                                  "metadata": {"job_alert": "photo-sync.service on box-c", "job_alert_unit": "photo-sync.service", "job_alert_host": "box-c", "mover": "hq-builder"}}), encoding="utf-8")
    boards_dir_before = _cfg.CFG["board_create"]["boards_dir"]
    _cfg.CFG["board_create"]["boards_dir"] = str(main_dir / "boards")
    member_of("alpha", "hq")
    out = make("Fix photo-sync")
    check("an alert item the main board filed is named",
          line(out) == "(job alert: photo-sync.service on box-c already has a failure alert, hq#21 on board hq, moved by hq-builder: check that alert before working the same fix)", out)
    member_of("alpha")
    out = make("Fix photo-sync")
    check("not on the main board: nothing of its item", created(out) and line(out) == "" and "hq" not in out, out)
    _cfg.CFG["board_create"]["boards_dir"] = boards_dir_before

    # ---- a `main_state` under a folder that cannot be read hides nothing else
    locked = T / "locked"
    (locked / "state").mkdir(parents=True)
    _cfg.CFG["board_create"]["main_state"] = str(locked / "state")
    member_of("alpha", "beta")
    locked.chmod(0)
    try:
        out, err = attempt(lambda: make("Fix disk-sweep and mail-fetch"))
    finally:
        locked.chmod(0o700)
    check("an unreadable main_state leaves this board's alert", created(out) and "disk-sweep.service on box-a" in line(out), err or out)
    check("an unreadable main_state leaves the other board's alert", "beta#12" in line(out), err or out)
    del _cfg.CFG["board_create"]["main_state"]

    # ---- a broken lookup never fails the create
    real = _boards.listing
    _boards.listing = lambda *a, **k: (_ for _ in ()).throw(RuntimeError("boards cannot be listed"))
    out, err = attempt(lambda: make("Fix mail-fetch"))
    check("a lookup that raises leaves the create alone", created(out) and not err and line(out) == "", err or out)
    _boards.listing = real
    (beta / "store" / "g" / "14.json").write_text('{"job_alert": ', encoding="utf-8")
    (beta / "store" / "g" / "15.json").write_text('["job_alert"]', encoding="utf-8")
    (beta / "state" / "job_alert" / "broken.json").write_text("{", encoding="utf-8")
    out = make("Fix mail-fetch")
    check("a broken file is skipped and the rest is read", created(out) and "beta#12" in line(out), out)

    finish("a create naming a failing job")


_parts.main(__file__, "create_replies", [("create", part_create, []), ("create_job_alert", part_create_job_alert, [])])
