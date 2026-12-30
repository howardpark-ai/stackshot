"""tests/_refusal_cases_gates.py: made-up inputs for the refusals worded in stackshot/service/gates.py, the write gates of create, update and complete, and for those of the options gate (service/wait_gates.py)
(tests/refusal_golden_scenario.py)."""
from __future__ import annotations

import json
import time

from _refusal_cases_model import ASK, setting

LINK = "https://github.com/example/repo/pull/1"


def raising(err):
    """The gates' helpers that build a refusal and return it."""
    raise err


def step(text, status="open", by="home-front"):
    return {"text": text, "status": status, "by": by, "at": 0.0}


def new_item(env, status="open", subject=None, desc=None, **meta):
    """A fresh made-up item in the store → (its id as a write names it, the item)."""
    i = env.new_id()
    return f"a{i}", env.item(i, status, subject, desc, **meta)


# ------------------------------------------------------------------------------------------------------------ who may be named
def _sessions(env) -> None:
    from stackshot.core import boards
    from stackshot.service import gates as g, member_scope
    case = env.case
    case("gates/front-mover-no-builder", lambda: raising(g._front_mover_refusal("mover", ("home-front", "projects/alpha", [], "home-stew"), "projects/alpha", "home-nobody")))
    case("gates/front-mover", lambda: raising(g._front_mover_refusal("mover", ("home-front", "projects/alpha", ["team-back"], "home-stew"), "projects/alpha", "home-other")))
    case("gates/front-mover-no-sender", lambda: raising(g._front_mover_refusal("then", ("home-beta-front", "projects/beta", [], "home-beta-front"), "projects/beta", "")))
    def door():
        from stackshot.service import front_turn as ft
        was = ft.door_back, ft._door_front
        ft.door_back, ft._door_front = lambda: "team-back", lambda: "home-front"
        try:
            g.refuse_door("needs", ["home-front"])
        finally:
            ft.door_back, ft._door_front = was

    case("gates/door-front", door)
    case("gates/needs-front-agent", lambda: g.gate_needs_session("home-front", "projects/alpha", ""))
    case("gates/needs-other-front-agent", lambda: g.gate_needs_session("home-beta-front", "projects/alpha", ""))
    case("gates/needs-unknown", lambda: g.gate_needs_session("home-nobody", "projects/alpha", ""))
    case("gates/needs-not-a-list", lambda: g.gate_needs(5, "projects/alpha", ""))

    def kind_not_allowed():
        with setting("metadata", "needs", {"enum": ["decision"]}):
            g.gate_needs(["external"], "projects/alpha", "")

    case("gates/needs-kind-not-allowed", kind_not_allowed)
    case("gates/observers-not-a-list", lambda: g.gate_observers(5))
    case("gates/observers-unknown", lambda: g.gate_observers(["home-nobody"], door=False))
    case("gates/tell-him-unrecorded", lambda: g.gate_tell_him(["home-front"], []))
    case("gates/work-writer", lambda: g.gate_work_writer("a1", "home-other", "home-front", {"needs": ["team-back"]}))
    case("gates/contact-unknown", lambda: g.gate_contact("home-nobody", "projects/alpha"))
    case("gates/contact-empty", lambda: g.gate_contact("", "projects/beta"))
    case("gates/transcript-unread", lambda: raising(g._box_refusal("said", "home-front", RuntimeError("the made-up reader gave no answer"))))

    def front_step(sender, mover, *before):
        gid, it = new_item(env, mover=mover, next="home-front: check the page")
        g.gate_front_step(gid, it, list(before), [step("home-front: check the page")], sender)

    case("gates/front-step-other-sender", lambda: front_step("home-other", "team-back"))
    case("gates/front-step-own-sender", lambda: front_step("team-back", "team-back"))

    def watch(reason):
        gid, it = new_item(env, mover="team-back", next="team-back: build it")
        g.gate_sender_watch(gid, it, "home-front", handed=["team-back"], watch_reason=reason)

    case("gates/watch-handed-off", lambda: watch(""))
    case("gates/watch-reason-short", lambda: watch("because"))

    def handed(to):
        gid, was = new_item(env, mover="home-front")
        g.gate_handoff(gid, was, {**was, "metadata": {**was["metadata"], "mover": to}}, "home-front")

    case("gates/handoff-no-pane", lambda: handed("home-beta-bg"))

    def not_ours():
        held, caller = member_scope.OWN_ONLY.set(True), member_scope.CALLER.set("someone@example.com")
        try:
            handed("home-lost")
        finally:
            member_scope.CALLER.reset(caller)
            member_scope.OWN_ONLY.reset(held)

    case("gates/session-of-another-board", not_ours)

    def other_board():
        was = boards.live_holder
        boards.live_holder = lambda keys, now=None: ("board-b", "projects/gamma")
        try:
            return g.other_board_refusal("gamma")
        finally:
            boards.live_holder = was

    case("gates/project-of-another-board", other_board)


# ------------------------------------------------------------------------------------------------------------ the form of one argument
def _arguments(env) -> None:
    from stackshot.model import brief_text, draft
    from stackshot.service import gates as g
    case = env.case
    case("gates/draft-not-string", lambda: g.gate_draft_args(5, False))
    case("gates/draft-with-clear", lambda: g.gate_draft_args("the text", True))
    case("gates/draft-long", lambda: g.gate_draft_args("x" * (draft.MAX + 1), False))
    case("gates/draft-head-without-draft", lambda: g.draft_head_faults({"to": "the team"}, False, []))
    case("gates/draft-head-no-gmail-link", lambda: g.draft_head_faults({"in_gmail_draft": True}, True, []))
    case("gates/brief-not-string", lambda: g.gate_brief_args(5, False))
    case("gates/brief-with-clear", lambda: g.gate_brief_args("the text", True))
    case("gates/brief-long", lambda: g.gate_brief_args("x" * (brief_text.MAX + 1), False))
    case("gates/happened-not-string", lambda: g.gate_happened_args(5))
    case("gates/happened-long", lambda: g.gate_happened_args("word " * 100))
    case("gates/state-withdraw-with-supplies", lambda: g.gate_state_args({"step": "none", "supplies": "a file"}))
    case("gates/state-step-and-supplies", lambda: g.gate_state_args({"step": "press the button", "supplies": "a file"}))
    case("gates/state-supplies-long", lambda: g.gate_state_args({"supplies": "x" * 900}))
    case("gates/state-step-long", lambda: g.gate_state_args({"step": "x" * 900}))
    case("gates/state-step-long-unsplit", lambda: g.gate_state_args({"step": "x" * 900}, "a line names no one"))
    case("gates/model-clear-wait-with-kind", lambda: g.gate_model_args({"wait_kind": "time"}, {"wait": True}, {"wait_anchor": LINK, "wait_event": "the merge"}))
    case("gates/model-clear-wait-with-one-kept", lambda: g.gate_model_args({"wait_kind": "time"}, {"wait": True}, {"wait_anchor": LINK}))
    case("gates/model-clear-goal-with-value", lambda: g.gate_model_args({"goal": "a working export"}, {"goal": True}))
    case("gates/model-field-long", lambda: g.gate_model_args({"goal": "x" * 400}, {}))


# ------------------------------------------------------------------------------------------------------------ waits
def _waits(env) -> None:
    from stackshot.service import gates as g
    case = env.case
    case("gates/waits-clash", lambda: raising(g.waits_clash(["wait_kind", "until"])))

    def waits(spec, mode="", *, others=None, backstop=None, stored=None, anchor=lambda m: None, event=lambda m: ""):
        gid, _it = new_item(env)
        g.gate_waits(spec, mode, gid=gid, project="projects/alpha", creating=False, stored=stored or {}, backstop=env.day(10) if backstop is None else backstop,
                     others=others or {}, anchor_gate=anchor, event_gate=event)

    def time_line(n):
        return {"kind": "time", "until": env.day(n)}

    def refuse(meta):
        from fastmcp.exceptions import ToolError
        raise ToolError("Refused: the made-up gate of this line says no")

    relay = {"kind": "relay", "event": "the vendor replies"}
    case("gates/waits-mode-without-list", lambda: waits(None, "all"))
    case("gates/waits-with-single-wait", lambda: waits([relay], others={"wait_kind": "time"}))
    case("gates/waits-not-json", lambda: waits("not a list"))
    case("gates/waits-mode-with-clear", lambda: waits([], "all"))
    case("gates/waits-mode-unknown", lambda: waits([relay, time_line(3)], "some"))
    case("gates/waits-time-shape", lambda: waits([{"kind": "time", "until": "soon"}, relay]), near=True)
    def past_the_parser():
        from stackshot.waits import wait_list_write as wlw
        was, wlw.parse = wlw.parse, lambda spec: [dict(line) for line in spec]      # the list's parser refuses a bad date first, so the gate's own words are reached only past it
        try:
            waits([{"kind": "time", "until": "soon"}, relay])
        finally:
            wlw.parse = was

    case("gates/waits-time-shape-at-gate", past_the_parser, near=True)
    case("gates/waits-time-past", lambda: waits([{"kind": "time", "until": "2020-01-01"}, relay]), near=True)
    case("gates/waits-repeat", lambda: waits([relay, dict(relay)]), near=True)
    case("gates/waits-one-line", lambda: waits([relay]), near=True)
    case("gates/waits-no-backstop", lambda: waits([relay, time_line(3)], backstop=""), near=True)
    case("gates/waits-date-after-backstop", lambda: waits([relay, time_line(9)], backstop=env.day(5)), near=True)
    case("gates/waits-line-refused", lambda: waits([relay, time_line(3)], event=refuse), near=True)
    case("gates/waits-item-missing", lambda: waits([{"kind": "item", "after": "a999"}, relay]), near=True)


# ------------------------------------------------------------------------------------------------------------ after, close
def _close(env) -> None:
    from stackshot.service import gates as g
    case = env.case
    case("gates/after-not-a-list", lambda: g.gate_after(5))
    case("gates/after-missing", lambda: g.gate_after(["a999"]))

    def after_self():
        gid, _it = new_item(env)
        g.gate_after([gid], gid)

    def after_done():
        other, _it = new_item(env, "completed", outcome="done")
        g.gate_after([other], "a1")

    def after_loop(line):
        first, _it = new_item(env)
        second, _it = new_item(env, after=[first])
        g.gate_after([second], first, line)

    case("gates/after-self", after_self)
    case("gates/after-closed", after_done)
    case("gates/after-loop", lambda: after_loop(0))
    case("gates/after-loop-in-list", lambda: after_loop(2))

    def close(outcome, reason, by="", text="- Shipped the thing", no_default="", **item):
        gid, it = new_item(env, **item)
        g.gate_close(gid, it, outcome, reason, gid if by == "self" else by, text, no_default)

    case("gates/close-nothing", lambda: close("", "", text=""))
    case("gates/close-nothing-no-default", lambda: close("", "", text="", no_default="The outcome has no default here"))
    case("gates/close-state-handling", lambda: close("done", "shipped", text="", desc="- Goal: a screen\n- State handling: it shows live data"))
    case("gates/close-unrecorded", lambda: close("unrecorded", "shipped"))
    case("gates/close-unknown-outcome", lambda: close("fixed", "shipped"))
    case("gates/close-reason-two-lines", lambda: close("done", "shipped\nand told"))
    case("gates/close-reason-long", lambda: close("done", "the thing shipped to every machine, " * 30))
    case("gates/close-superseded-by-with-done", lambda: close("done", "shipped", "a1"))
    case("gates/close-superseded-by-self", lambda: close("superseded", "replaced", "self"))
    case("gates/close-superseded-by-missing", lambda: close("superseded", "replaced", "a999"))
    steps = [step(f"home-front: step {n}", by="team-back") for n in range(1, 9)]
    case("gates/close-others-step", lambda: g.gate_close_steps("a1", steps, [0]))
    case("gates/close-others-steps", lambda: g.gate_close_steps("a1", steps, list(range(7))))


# ------------------------------------------------------------------------------------------------------------ dates and waits of one item
def _dates(env) -> None:
    from stackshot.service import gates as g
    case = env.case
    case("gates/ask-by-past", lambda: g.ask_by_day(env.day(0)), near=True)
    case("gates/ask-by-past-timed", lambda: g.ask_by_day(env.day(-1) + "T09:00"), near=True)
    case("gates/until-shape", lambda: g.until_in("a1", "", "soon", "", "", False, "time"))
    case("gates/until-past", lambda: g.until_in("a1", "", "2020-01-01", "", "", False, "time"), near=True)
    case("gates/cap-past", lambda: g.gate_cap({"metadata": {}}, [], "until", env.day(400), time.time() + 400 * 86400), near=True)
    line = "the vendor ships the fix " + env.day(399)
    case("gates/basis-completed", lambda: g.gate_wait_basis({"status": "completed"}, line, env.day(40)), near=True)
    case("gates/basis-without-wake", lambda: g.gate_wait_basis({"status": "open"}, line, ""), near=True)
    case("gates/basis-not-needed", lambda: g.gate_wait_basis({"status": "open"}, line, env.day(3)), near=True)
    case("gates/basis-too-far", lambda: g.gate_wait_basis({"status": "open"}, line, env.day(400)), near=True)
    case("gates/basis-short", lambda: g.gate_wait_basis({"status": "open"}, "soon", env.day(40)), near=True)
    case("gates/basis-no-date", lambda: g.gate_wait_basis({"status": "open"}, "the vendor ships the fix", env.day(40)), near=True)
    case("gates/basis-wrong-date", lambda: g.gate_wait_basis({"status": "open"}, "the vendor ships the fix 2020-01-01", env.day(40)), near=True)
    case("gates/cap-past-wake", lambda: g.gate_cap({"metadata": {}}, [], "wake", env.day(45), time.time() + 45.4 * 86400), near=True)
    case("gates/basis-held-too-far", lambda: g.gate_wait_basis({"status": "open"}, line, env.day(400), held=True), near=True)
    case("gates/basis-long", lambda: g.gate_wait_basis({"status": "open"}, "x" * 301, env.day(40)), near=True)
    case("gates/basis-no-date-long", lambda: g.gate_wait_basis({"status": "open"}, "the vendor ships " + "x" * 280, env.day(40)), near=True)
    def cap_off():
        with setting("waiting", "cap_needs_owner", False):
            return g.gate_wait_basis({"status": "open"}, line, env.day(400))

    case("gates/basis-not-needed-cap-off", cap_off, near=True)

    def repark(state, key):
        meta = {"state": state, "repark": 9, "mover": "home-front"}
        was = env.item(env.new_id(), **meta, **{key: env.day(5)})
        now = {**was, "metadata": {**was["metadata"], key: env.day(10)}}
        g.gate_repark(was, now, now["metadata"], "a1", [])

    case("gates/repark-wake", lambda: repark("parked", "wake"), near=True)

    def renewal(list_end="", clock=None, **before):
        was = env.item(env.new_id(), mover="home-front", wake=env.day(5), **before)
        meta = {**was["metadata"], "wake": env.day(10), **({"wait_event": "pr_merged 9"} if clock else {})}
        if clock:
            was["metadata"]["clock_struct_n"] = 9
        g.gate_clock_renewal(was, meta, "a1", [], None, "", [], "home-front", list_end)

    case("gates/renewal-plain", lambda: renewal(), near=True)
    case("gates/renewal-parked", lambda: renewal(state="parked", hold=True), near=True)
    case("gates/renewal-event", lambda: renewal(wait_kind="event", wait_event="pr_merged 1"), near=True)
    case("gates/renewal-decision", lambda: renewal(needs=["decision"], ask=ASK, wait_kind="time"), near=True)
    case("gates/renewal-new-shape-again", lambda: renewal(clock=True, wait_kind="event", wait_event="pr_merged 1"), near=True)
    case("gates/renewal-list-end", lambda: renewal(list_end="Refused: the made-up list ends before its date"), near=True)


# ------------------------------------------------------------------------------------------------------------ what a write leaves on the item
def _left(env) -> None:
    from stackshot.model import model_guards as mg, nextlines
    from stackshot.service import gates as g, writes
    case = env.case
    H = env.owner

    def self_wait(**kw):
        from stackshot.service.wait_call import WaitCall
        gid, _it = new_item(env, mover="home-front")
        g.gate_self_wait(gid, WaitCall("home-front", **kw))

    case("gates/self-wait-until", lambda: self_wait(wake=env.day(3)), near=True)
    case("gates/self-wait-dated-step", lambda: self_wait(next_text=f"home-front: look again on {env.day(3)}"), near=True)

    def busy(running):
        from stackshot.service.wait_call import WaitCall
        gid, _it = new_item(env, mover="home-front")
        g.gate_busy_hold(gid, WaitCall("home-front", hold=True), live=lambda _gid, _name: running, read_at=lambda: None)

    case("gates/busy-hold", lambda: busy("a subagent of home-front is running"))
    case("gates/busy-release", lambda: busy("a release of PR #7 is running"))

    def ask_on_wait(**wait):
        gid, it = new_item(env, needs=["decision"], ask=ASK, **wait)
        g.gate_ask_on_wait(gid, it, it["metadata"], [], False)

    for kind, more in (("time", {}), ("anchor", {"wait_anchor": LINK}), ("item", {}), ("relay", {"wait_event": "the vendor"}), ("event", {"wait_event": "pr_merged 1"}), ("list", {})):
        case(f"gates/ask-on-wait-{kind}", lambda kind=kind, more=more: ask_on_wait(wait_kind=kind, **more))

    def owner_step(create, sender, **more):
        gid, it = new_item(env, **{"next": f"{H}: press the button", "mover": "home-front", "state": "doing", **more})
        g.gate_owner_step(it, gid, create=create, sender=sender)

    case("gates/owner-step-create", lambda: owner_step(True, "home-front"))
    case("gates/owner-step-update", lambda: owner_step(False, "home-front"))
    case("gates/owner-step-other-writer", lambda: owner_step(False, "home-other", next_by=[["home-front", nextlines.key_of(f"{H}: press the button")]]))

    def step_ahead():
        when = f"{env.day(45)} 09:00 press the button"      # further off than a step is parked for by itself
        gid, it = new_item(env, state="your-step", mover=H, step=when, next=f"{H}: {when}")
        g.gate_step_ahead(it, gid)

    case("gates/step-ahead", step_ahead, near=True)

    def answered(**answer):
        gid, it = new_item(env)
        meta = {**it["metadata"], "needs": ["decision"], "ask": ASK}
        from stackshot.model import note_read
        it["metadata"]["answers"] = [{"ts": time.time() - 600, "kind": "decision", "ask": ASK, "by": H, "description_at": note_read._description_mark(it["description"]), **answer}]
        g.gate_decision_again(it, meta, [], ASK, gid)

    case("gates/decision-again-answered", lambda: answered(choice="Now"), near=True)
    case("gates/decision-again-question", lambda: answered(kind="comment", text="which one do you mean?", question=True), near=True)
    case("gates/draft-refused", lambda: g._refuse_draft({"status": "open"}, "a1", lambda: "the made-up draft rule says no"))

    def wrapped_step():
        it = {"status": "open", "description": "- Goal: a thing\n- ! git pull", "metadata": {"state": "your-step", "mover": H, "step": "press the button"}}
        g.gate_step(it, "a1", step_set=True)

    case("gates/step-command", wrapped_step)

    def model(**kw):
        gid, it = new_item(env, subject="Killed job restarted", goal="tbd", mover="home-front")
        g.gate_model(it, None, gid=gid, **kw)

    case("gates/model-problems", model)

    def guards_broken():
        def boom(*a, **k):
            raise RuntimeError("a made-up failure")

        was, mg.check = mg.check, boom
        try:
            model(strict=True)
        finally:
            mg.check = was

    case("gates/model-unjudged", guards_broken)

    def step_gap():
        with writes.session_write():
            first, then = "home-front: merge PR #7 and post the note", "team-back: release it"
            g.gate_step_gap({"next": f"{first}\n{then}"}, [step(first), step(then)], [])

    case("gates/step-gap", step_gap)


# ------------------------------------------------------------------------------------------------------------ the brief
def _brief(env) -> None:
    from stackshot.service import gates as g, writes
    case = env.case
    brief = "- The made-up export fails on the first run.\n- Shipping it now costs one day."
    asks = {"needs": ["decision"], "ask": ASK, "mover": "home-front"}

    def owed(meta, happened=False, was_meta=None):
        was = env.item(env.new_id(), **(was_meta or {}))
        now = {**was, "metadata": {**was["metadata"], **meta}}
        with writes.session_write(), setting("model", "brief_required", True):
            g.gate_brief_owed(now, was, "home-front", happened)

    case("gates/brief-owed", lambda: owed(asks))
    case("gates/brief-owed-happened", lambda: owed(asks, True))
    case("gates/brief-timeline-owed", lambda: owed({**asks, "brief": brief}))
    case("gates/brief-searched-owed", lambda: owed({**asks, "brief": brief}, True))

    def stale():
        was = env.item(env.new_id(), state="your-step", mover=env.owner, step="press the button", brief=brief)
        now = {**was, "metadata": {**was["metadata"], "step": "press the other button"}}
        with writes.session_write(), setting("model", "brief_required", True):
            g.gate_brief_stale(now, was, "home-front")

    case("gates/brief-stale", stale)


# ------------------------------------------------------------------------------------------------------------ metadata
def _metadata(env) -> None:
    from stackshot.core import config as _cfg
    from stackshot.service import gates as g
    case = env.case

    def meta(rule, value, key="flavor", **more):
        with setting("metadata", key, rule):
            g.gate_metadata({"owner": env.U["home-front"], "project": "projects/alpha", **more, **({} if value is None else {key: value})}, creating=True)

    case("gates/metadata-required", lambda: meta({"required": True}, None))
    case("gates/metadata-needs-not-list", lambda: meta({}, "decision", "needs"))
    case("gates/metadata-enum", lambda: meta({"enum": ["sweet", "sour"]}, "bitter"))
    case("gates/metadata-date", lambda: meta({"format": "YYYY-MM-DD"}, "soon"))
    case("gates/metadata-list", lambda: meta({"type": "list"}, "one"))
    case("gates/metadata-string", lambda: meta({"type": "string"}, 5))
    case("gates/metadata-unknown-project", lambda: g.gate_metadata({"owner": env.U["home-front"], "project": "projects/no-such-page"}, creating=True))

    def ambiguous():
        with setting("registries", "projects", {**_cfg.CFG["registries"]["projects"], "match": ["projects/{value}", "projects/beta"]}):
            g.gate_metadata({"owner": env.U["home-front"], "project": "alpha"}, creating=True)

    case("gates/metadata-ambiguous-project", ambiguous)


# ------------------------------------------------------------------------------------------------------------ said: his words, checked against a made-up transcript
def _quotes(env) -> None:
    from stackshot.service import gates as g
    case = env.case
    talk = "00000000-0000-4000-8000-0000000000aa"
    human = {"origin": {"kind": "human"}}
    entries = {"typed": {"type": "user", **human, "message": {"role": "user", "content": "ship the export today"}},
               "tool": {"type": "user", "message": {"role": "user", "content": [{"type": "tool_result", "content": "ship the export today"}]}},
               "agent": {"type": "assistant", "message": {"role": "assistant", "content": "ship the export today"}},
               "peer": {"type": "user", "origin": {"kind": "peer"}, "message": {"role": "user", "content": "ship the export today"}},
               "meta": {"type": "user", **human, "isMeta": True, "message": {"role": "user", "content": "ship the export today"}},
               "injected": {"type": "user", **human, "message": {"role": "user", "content": "[auto-note] ship the export today"}},
               "queued": {"type": "attachment", "attachment": {"type": "queued_command", **human, "prompt": "I pressed the button"}},
               "queued-peer": {"type": "attachment", "attachment": {"type": "queued_command", "origin": {"kind": "peer"}, "prompt": "I pressed the button"}},
               "hook": {"type": "attachment", "attachment": {"type": "hook_additional_context", "content": "I pressed the button"}}}
    ids = {name: f"00000000-0000-4000-8000-0000000001{n:02d}" for n, name in enumerate((*entries, "absent"))}
    (env.T / f"transcripts/-srv-demo/{talk}.jsonl").write_text("".join(json.dumps({"uuid": ids[name], "timestamp": "2026-01-01T00:00:00Z", **e}) + "\n" for name, e in entries.items()))

    def said(entry, quote, **more):
        with setting("said", "injected_prefixes", ["[auto-note]"]):
            g.gate_said([{"quote": quote, "msg": ids[entry], "session": talk, **more}], "home-front", "home-front", dry=True)

    words = {"tag": "Acked-by"}
    for entry in ("absent", "tool", "agent", "peer", "meta", "injected"):
        case(f"gates/said-words-{entry}", lambda entry=entry: said(entry, "ship the export", **words))
    case("gates/said-words-other-text", lambda: said("typed", "ship the import", **words))
    for entry in ("absent", "typed", "queued-peer", "hook"):
        case(f"gates/said-acted-{entry}", lambda entry=entry: said(entry, "I pressed the button", kind="acted"))
    case("gates/said-acted-other-text", lambda: said("queued", "I pressed the switch", kind="acted"))
    case("gates/said-text-not-found", lambda: g.gate_said("ship the import", talk, "home-front", dry=True))
    case("gates/said-unknown-shape", lambda: g.gate_said([{"tag": "Nope"}], "home-front", "home-front", dry=True))
    case("gates/said-not-a-list", lambda: g.gate_said(5, "home-front", "home-front", dry=True))


# ------------------------------------------------------------------------------------------------------------ the options of a decision (service/wait_gates.py)
def _options(env) -> None:
    from stackshot.service import wait_gates as w
    case = env.case

    def option(label="Now", line="Ship it now.", recommended=True, **more):
        return {"label": label, "line": line, "recommended": recommended, **more}

    def later(**more):
        return option(**{"label": "Later", "line": "Wait a week.", "recommended": False, **more})

    case("gates/options-not-json", lambda: w._gate_options("two ways"))
    case("gates/options-not-a-list", lambda: w._gate_options(5))
    case("gates/options-one-entry", lambda: w._gate_options([option()]))
    case("gates/options-too-many", lambda: w._gate_options([option(f"Way {n}", recommended=n == 0) for n in range(9)]))
    case("gates/options-not-an-object", lambda: w._gate_options([option(), "later"]))
    case("gates/options-no-label", lambda: w._gate_options([option(), later(label="")]))
    case("gates/options-no-line-one-other-key", lambda: w._gate_options([option(), later(line="", note="x")]))
    case("gates/options-empty-other-keys", lambda: w._gate_options([option(), {"a": 1, "b": 2, "c": 3, "d": 4, "e": 5, "a-key-longer-than-thirty-characters": 6}]))
    case("gates/options-link", lambda: w._gate_options([option(), later(line=f"Wait for {LINK}")]))
    case("gates/options-two-lines", lambda: w._gate_options([option(), later(line="Wait.\nThen ship.")]))
    case("gates/options-lone-letter", lambda: w._gate_options([option(), later(label="B: later")]))
    case("gates/options-label-long", lambda: w._gate_options([option(), later(label="x" * 200)]))
    case("gates/options-line-long", lambda: w._gate_options([option(), later(line="x" * 400)]))
    case("gates/options-same-label", lambda: w._gate_options([option(), later(label="now")]))
    case("gates/options-none-recommended", lambda: w._gate_options([option(recommended=False), later()]))
    case("gates/options-two-recommended", lambda: w._gate_options([option(), later(recommended="yes")]))
    case("gates/options-several-faults", lambda: w._gate_options([later(label=""), "later"]))


def run(env) -> None:
    for group in (_sessions, _arguments, _waits, _close, _dates, _left, _brief, _metadata, _quotes, _options):
        try:
            group(env)
        except Exception as e:  # noqa: BLE001  — a case whose setup broke must not hide the others
            env.case(f"gates/group{group.__name__}", lambda e=e: None)
            print(f"FAIL group {group.__name__}: {type(e).__name__}: {e}")
