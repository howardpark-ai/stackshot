"""tests/_refusal_cases_model.py: made-up inputs for the refusals worded in stackshot/model/ (tests/refusal_golden_scenario.py)."""
from __future__ import annotations

import contextlib
import itertools
import types

ASK = "Decide: ship the thing now · Recommend: yes · Stakes: a week of delay · By: no date"
REF = "board" + "#"     # an item reference as a write names one, put together here so the source holds no id-shaped text


@contextlib.contextmanager
def setting(table: str, key: str, value):
    """One setting of the made-up instance changed for one case, then put back."""
    from stackshot.core import config as _cfg
    had_table, had = table in _cfg.CFG, dict(_cfg.CFG.get(table) or {})
    _cfg.CFG[table] = {**had, key: value}
    try:
        yield
    finally:
        if had_table:
            _cfg.CFG[table] = had
        else:
            del _cfg.CFG[table]


@contextlib.contextmanager
def two_members():
    """A board of two members, for the refusals only such a board gives."""
    from stackshot.core import config as _cfg
    from stackshot.model import member_gates
    was = _cfg.CFG["members"]
    _cfg.CFG["members"] = [*was, {"name": "Pat Example"}]
    try:
        assert member_gates.many(), "the second member did not take"
        yield
    finally:
        _cfg.CFG["members"] = was


def run(env) -> None:
    for group in (_guards, _fields, _decisions, _members, _values, _steps, _commands, _drafts, _passes):
        try:
            group(env)
        except Exception as e:  # noqa: BLE001  — a case whose setup broke must not hide the others
            env.case(f"model/group{group.__name__}", lambda: None)
            print(f"FAIL group {group.__name__}: {type(e).__name__}: {e}")


# ------------------------------------------------------------------------------------------------------------ model_guards
def _guards(env) -> None:
    from stackshot.model import model_guards as mg
    H, day = env.owner, env.day
    ids = itertools.count(100)

    def guard(name, key, *, near=False, subject=None, desc=None, kw=None, **meta):
        it = env.item(next(ids), "open", subject, desc, **meta)

        def fn():
            probs = mg.check(it, mg.Ctx(shown=lambda g: f"board#{g}"), gid="700", **(kw or {}))[0]
            said = mg.refusal(probs) if probs else ""
            assert key in [p.key for p in probs], f"wanted the guard {key}, got {[p.key for p in probs]}: {said}"
            return said

        env.case(name, fn, near=near)

    guard("alarm/subject", "alarm", subject="Killed job restarted")
    guard("alarm/next", "alarm", next="home-front: find the leak")
    guard("description/paragraph", "description", desc="word " * 70)
    guard("description/block", "description", desc=("word " * 44) + "\n\n" + ("word " * 44))
    guard("filler/next", "filler", next="home-front: TBD")
    guard("filler/ask", "filler", needs=["decision"], ask="Decide: TBD · Recommend: yes · Stakes: none · By: no date")
    guard("filler/goal", "filler", goal="tbd")
    guard("next-windows/pane-line", "next_windows", next=f"{H}: ! git pull")
    guard("next-windows/command", "next_windows", next=f"{H}: run `ls -la /srv/demo` in the terminal")
    guard("paste-unboxed", "paste_unboxed", next=f"{H}: paste demo@example.com into the sign-up form")
    guard("next-unnamed/plain", "next_unnamed", next="fix the thing")
    guard("next-unnamed/label", "next_unnamed", next="Status: the thing is half done")
    guard("next-unnamed/label-no-space", "next_unnamed", next="Status:done")
    guard("next-unnamed/no-space", "next_unnamed", next="home-front:fix the thing")

    named = {"named_open": lambda ref: "55"}
    guard("next-defers/session", "next_defers", next=f"home-front: merge it after {REF}55 lands", kw=named)
    guard("next-defers/creating-two", "next_defers", next=f"home-front: merge it after {REF}55 and {REF}56 land", kw={**named, "creating": True})
    guard("next-defers/decision", "next_defers", next=f"home-front: merge it after {REF}55 lands", needs=["decision"], ask=ASK, kw=named)
    guard("next-wait", "next_wait", next="home-front: wait until the vendor replies")
    guard("work-wait", "work_wait", kw={"work_text": "waiting for the vendor to reply"})

    guard("second-mover/two-sessions", "second_mover", needs=["home-front", "home-stew"])
    guard("second-mover/decision-and-session", "second_mover", needs=["decision", "home-front"], ask=ASK)
    guard("decision-hold", "decision_hold", needs=["decision"], ask=ASK, hold=True)
    guard("mover-state", "mover_state", needs=["decision"], ask=ASK, mover="home-front")
    guard("owner-mover/update", "owner_mover", mover=H)
    guard("owner-mover/create", "owner_mover", mover=H, kw={"creating": True})
    guard("owner-mover/date-beside", "owner_mover", mover=H, kw={"date_given": True})
    guard("owner-mover/step-state-no-step", "owner_mover", mover=H, state="your-step", next=f"{H}: press the button")

    guard("mover/gone", "mover", mover="home-lost")
    guard("mover/unknown", "mover", mover="home-nobody")
    guard("mover/none", "mover", owner="", project="", next="")
    env.case("mover-problem/no-one", lambda: mg.Ctx().mover_problem("", ""))
    env.case("mover-problem/gone", lambda: mg.Ctx().mover_problem("home-lost", "projects/alpha"))
    env.case("mover-problem/unknown", lambda: mg.Ctx().mover_problem("home-nobody", "projects/alpha"))

    guard("wait-input/time", "wait_input", wait_kind="time")
    guard("wait-input/anchor", "wait_input", wait_kind="anchor")
    guard("wait-input/anchor-no-event", "wait_input", wait_kind="anchor", wait_anchor="https://github.com/example/repo/pull/1")
    guard("wait-input/item", "wait_input", wait_kind="item")
    guard("wait-input/item-no-kind", "wait_input", state="blocked")
    guard("wait-input/event", "wait_input", wait_kind="event", wait_event="whenever it happens")
    guard("wait-input/relay", "wait_input", wait_kind="relay")
    guard("post-wake/gone", "post_wake", near=True, wait_kind="time", until=day(5), mover="home-lost")
    guard("post-wake/none", "post_wake", near=True, wait_kind="time", until=day(5), owner="", project="", next="")

    given = {"date_given": True}
    held = {"date_given": True, "hold_given": True}
    guard("snooze/near", "snooze", near=True, wait_kind="time", until=day(3), kw=given)
    guard("snooze/park", "snooze", near=True, wait_kind="time", until=day(10), hold=True, kw=held)
    guard("snooze/too-far-for-a-basis", "snooze", near=True, wait_kind="time", until=day(400), hold=True, kw=held)
    guard("snooze/quote-without-wait-words", "snooze", near=True, wait_kind="time", until=day(3), cap_ok={"wake": day(3), "quote": "please look into it"}, kw=given)
    said = [{"tag": "Acked-by", "checked": False}, {"tag": "Acked-by", "checked": True, "ts": 1}, {"tag": "Noted"}, {"kind": "acted"}, {"tag": "Acked-by", "checked": True, "ts": 4102444800}]
    guard("snooze/said-not-recorded", "snooze", near=True, wait_kind="time", until=day(3), kw={**given, "said_in": said})
    guard("no-end/anchor", "no_end", wait_kind="anchor", wait_anchor="https://github.com/example/repo/pull/1", wait_event="the merge")
    guard("no-end/relay", "no_end", wait_kind="relay", wait_event="the vendor")
    guard("refusal/two-problems", "filler", subject="Killed job restarted", goal="tbd")

    env.case("line-hint/label", lambda: mg.line_hint("Status: done"))
    env.case("line-hint/label-no-space", lambda: mg.line_hint("Status:done"))
    env.case("line-hint/no-space", lambda: mg.line_hint("home-front:do it"))


# ------------------------------------------------------------------------------------------------------------ field_gates, canvas, consent, holders, ids
def _fields(env) -> None:
    from stackshot.model import canvas_field, consent, field_gates as fg, holders, ids, live_read, model
    env.case("subject/empty", lambda: fg.subject_faults(""))
    env.case("subject/long", lambda: fg.subject_faults("a long title " * 30))
    env.case("subject/cut", lambda: fg.subject_faults("Fix the thing that..."))
    env.case("recycle-item", lambda: fg._gate_recycle_item("Recycle the session"))
    env.case("description/lines", lambda: fg.description_faults("\n".join(["- Goal: a thing"] + ["- a fact"] * 12)))
    env.case("description/marker", lambda: fg.description_faults("- Goal: a thing\nprose without a bullet"))
    env.case("description/bullet-splits-past-limit", lambda: fg.description_faults("\n".join(["- Goal: a thing"] + ["- a fact"] * 6 + ["- " + "one two three, " * 20])))
    env.case("description/bullet-unsplittable", lambda: fg.description_faults("- Goal: a thing\n- " + "x" * 200))
    env.case("description/forbidden-token", lambda: fg.description_faults("- Goal: a thing\n- resolved: the old fault"))
    env.case("goal/no-bullet", lambda: fg.goal_fault("It fails on the first run."))
    env.case("goal/symptom", lambda: fg.goal_fault("- Problem: the export fails on the first run"))
    env.case("goal/gate", lambda: fg._gate_goal("- Problem: the export fails on the first run"))
    env.case("bare-url", lambda: fg.bare_url_faults({"description": "- Goal: see https://example.com/page"}, None, True))
    def old_form():
        with setting("web", "path_prefix", "demo-board"):
            return fg.bare_board_id_faults({"description": f"- Goal: finish {REF}123 first"}, None, True, "demo-board" + "#7")

    env.case("bare-board-id", old_form)
    env.case("bare-command/one", lambda: fg.bare_command_faults(f"{env.owner}: `git pull`", set(), "update"))
    env.case("bare-command/two", lambda: fg.bare_command_faults(f"{env.owner}: `git pull`\n{env.owner}: `git push`", set(), "update"))
    env.case("next-faults/unnamed", lambda: fg.next_faults("fix it\nthen ship it", session=True))
    env.case("next-faults/label", lambda: fg.next_faults("Status: half done", session=True))
    env.case("next-faults/long-line", lambda: fg.next_faults("home-front: " + "check the thing " * 30))
    env.case("next-faults/long-in-all", lambda: fg.next_faults("home-front (" + "a very long role " * 20 + "): check the thing"))
    env.case("next-faults/many-long", lambda: fg.next_faults("\n".join(["home-front: " + "check the thing " * 30] * 6)))

    env.case("canvas/link", lambda: canvas_field.link_faults(description="- Goal: see https://stackshot.example.com/canvas/12"))
    env.case("consent/not-object", lambda: consent.parse("yes"))
    env.case("consent/wrong-fields", lambda: consent.parse({"extra": 1}))
    env.case("holders/completed", lambda: holders._model_apply({}, "completed", {"mover": "home-front"}, set()))
    env.case("ids/bad", lambda: ids._norm_id("not an id"))
    env.case("live-read/done-unproven", lambda: live_read.fault(f"{REF}7", {"description": "- Goal: a screen\n- State handling: it shows live data"}, "done", "shipped"))
    env.case("check-fields/long", lambda: model.check_fields({"goal": "x" * 400}))
    env.case("check-fields/wait-kind", lambda: model.check_fields({"wait_kind": "external"}))
    env.case("check-fields/until", lambda: model.check_fields({"until": "soon"}))
    env.case("check-fields/ask-by", lambda: model.check_fields({"ask_by": "2026-1-1"}))


# ------------------------------------------------------------------------------------------------------------ decision_gates
def _decisions(env) -> None:
    from stackshot.model import decision_gates as dg

    def m(ask, **more):
        return {"needs": ["decision"], "ask": ask, **more}

    def ask(decide, recommend="yes"):
        return f"Decide: {decide} · Recommend: {recommend} · Stakes: a week of delay · By: no date"

    two = [{"label": "Now", "line": "Ship it now.", "recommended": True}, {"label": "Later", "line": "Ship it next week.", "recommended": False}]
    env.case("decision/alternatives", lambda: dg._gate_alternatives(m(ask("choose between shipping the export now and next week")), env.DESC))
    env.case("decision/open-question", lambda: dg._gate_open_question(m(ask("which vendor do we use"))))
    env.case("decision/recommend-not-stance", lambda: dg._gate_recommend_stance(m(ask("ship the export now", "the second vendor"))))
    env.case("decision/mockup-canvas-link", lambda: dg._gate_mockup(m(ask("ship the new page")), "- Goal: see https://stackshot.example.com/canvas/12"))
    env.case("decision/mockup-link", lambda: dg._gate_mockup(m(ask("ship the new page")), "- Goal: see https://claude.ai/artifact/abc123"))
    env.case("decision/canvas-in-words", lambda: dg._gate_mockup(m(ask("ship the new page")), "- Goal: see canvas 12"))
    env.case("decision/mockup-in-words", lambda: dg._gate_mockup(m(ask("ship mockup 12")), env.DESC))
    env.case("decision/long-link", lambda: dg.long_link_refusal("https://example.com/notes/a"))
    env.case("decision/long-link-option", lambda: dg.long_link_refusal("https://example.com/notes/a", "option A", True))

    def linked():
        with setting("ask", "refuse_link_prefixes", ["https://example.com/notes/"]):
            dg._gate_ask_links(ask("ship [the plan](https://example.com/notes/a)"))

    env.case("decision/ask-links", linked)
    env.case("decision/second-question", lambda: dg._gate_one_decision(m(ask("ship the export, and say whether to tell the team")), env.DESC))
    env.case("decision/second-question-lifted", lambda: dg._gate_one_decision(m(ask("ship it? and also who reviews it?")), env.DESC, True))
    env.case("decision/many", lambda: dg._gate_one_decision(m(ask("approve the launch and options 2 to 4"), options=two), env.DESC))
    env.case("decision/coded-choices", lambda: dg._gate_one_decision(m(ask("take option 2b")), env.DESC))
    env.case("decision/design-without-link", lambda: dg._gate_design_link(m(ask("approve the design"))))
    env.case("decision/rfc-without-link", lambda: dg._gate_design_link(m(ask("approve the RFC"))))
    env.case("decision/own-action-update", lambda: dg._gate_own_action(m(ask("have you run the setup script"))))
    env.case("decision/own-action-create", lambda: dg._gate_own_action(m(ask("have you run the setup script")), True))


# ------------------------------------------------------------------------------------------------------------ member_gates
def _members(env) -> None:
    from stackshot.model import member_gates as mgates
    H = env.owner

    def gate(name, meta):
        def fn():
            with two_members():
                mgates.gate_members(meta)

        env.case(name, fn)

    gate("members/you-line", {"next": "you: press the button"})
    gate("members/names-none", {"needs": ["decision"], "ask": ASK})
    gate("members/two-different", {"needs": ["decision"], "ask": ASK, "mover": H, "step": "Pat Example: press the button"})


# ------------------------------------------------------------------------------------------------------------ links, draft headers, said, states
def _values(env) -> None:
    from stackshot.model import draft_head, draft_links, nextlines, owner_steps, ref_links, retire_fields, said, states, step_proof, steps
    H, today = env.owner, __import__("datetime").date.fromisoformat(env.day(0))

    def link(**over):
        return [{"label": "the page", "url": "https://example.com/a", **over}]

    for name, value in (("not-a-list", "see this"), ("not-pairs", 5), ("too-many", [{"label": "l", "url": "https://example.com/a"}] * 6), ("not-object", ["x"]), ("no-label", link(label="")),
                        ("label-two-lines", link(label="a\nb")), ("label-long", link(label="l" * 41)), ("no-url", link(url="")), ("url-space", link(url="https://example.com/a b")),
                        ("url-not-https", link(url="http://example.com/a")), ("url-long", link(url="https://example.com/" + "a" * 500)),
                        ("gmail-draft-id", link(url="https://mail.google.com/mail/u/0/#drafts?compose=r-123")), ("gmail-address-in-path", link(url="https://mail.google.com/mail/u/demo@example.com/#inbox"))):
        env.case(f"links/{name}", lambda value=value: ref_links.parse(value))

    for name, value in (("not-json", "to the team"), ("not-mapping", 5), ("unknown-key", {"subject": "x", "bcc": "y"}), ("two-lines", {"subject": "a\nb"}), ("attachments-many", {"attachments": ["a.txt"] * 50}),
                        ("attachment-two-lines", {"attachments": ["a\nb"]}), ("flag", {"subject": "x", "in_gmail_draft": "yes"}), ("no-fact", {"in_gmail_draft": False})):
        env.case(f"draft-head/{name}", lambda value=value: draft_head.parse(value))

    tail = "\n".join(["thanks"] * 7)
    env.case("draft-links/one", lambda: draft_links.faults(f"Hello\nhttps://example.com/a\n{tail}"))
    env.case("draft-links/four", lambda: draft_links.faults("Hello\n" + "\n".join(f"https://example.com/{c}" for c in "abcd") + f"\n{tail}"))

    env.case("retire-entry/empty", lambda: retire_fields.entry_problem({}))
    env.case("retire-entry/other-key", lambda: retire_fields.entry_problem({"colour": 1}))

    def queued(origin="human", prompt="please ship it"):
        return {"type": "attachment", "attachment": {"type": said.QUEUED, "prompt": prompt, **({"origin": {"kind": origin}} if origin else {})}}

    for name, entry, extra in (("missing", None, {}), ("typed-message", {"type": "user"}, {}), ("not-queued", {"type": "attachment", "attachment": {"type": "file"}}, {}), ("not-human", queued("peer"), {}),
                               ("no-origin", queued(""), {}), ("injected", queued(prompt="[relay] please ship it"), {"prefixes": ("[relay]",)}), ("quote-absent", queued(prompt="something else"), {})):
        env.case(f"said-acted/{name}", lambda entry=entry, extra=extra: said.check_acted(entry, "please ship it", **extra))

    env.case("states/step-line", lambda: states.step_problem("x" * 320))
    env.case("states/step-long", lambda: states.step_problem("1. open\n" + "word " * 700))
    env.case("states/step-lines", lambda: states.step_problem("\n".join(f"{i}. open the page" for i in range(1, 30))))
    env.case("states/step-wide-line", lambda: states.step_problem("1. open\n2. " + "word " * 120))
    env.case("states/date-shape", lambda: states._date_problem("chase", "soon", today, True))
    env.case("states/date-calendar", lambda: states._date_problem("chase", "2026-02-30", today, True))
    env.case("states/date-past", lambda: states._date_problem("chase", "2020-01-01", today, True), near=True)
    env.case("states/date-end-too-far", lambda: states._date_problem("end", env.day(400), today, True), near=True)
    for state in ("doing", "your-call", "your-step", "outside", "blocked", "parked", "verifying"):
        env.case(f"states/{state}-bare", lambda state=state: states.problems({}, state, today), near=True)
    env.case("states/long-party", lambda: states.problems({"needs": ["external"], "party": "p" * 320, "chase": env.day(3)}, "outside", today), near=True)

    env.case("step-proof/not-json", lambda: step_proof.parse_spec("merged"))
    env.case("step-proof/not-list", lambda: step_proof.parse_spec(5))
    env.case("step-proof/entry", lambda: step_proof.parse_spec([{"step": 1}]))
    env.case("step-proof/kind", lambda: step_proof.split_proof("it works"))

    env.case("nextlines/indented-first", lambda: nextlines.write({"next": "team-back: theirs"}, "  (a note)", "home-front", "team-back", lambda a, b: a == b))
    env.case("owner-steps/done-his-line", lambda: owner_steps.refuse_done([{"status": steps.OPEN, "text": f"{H}: press the button"}], [0], f"{H}: press the button"))


# ------------------------------------------------------------------------------------------------------------ the checklist
def _steps(env) -> None:
    from stackshot.model import steps

    def st(text, status=steps.OPEN, by="home-front"):
        return {"text": text, "status": status, "by": by, "at": 0.0}

    two = [st("home-front: build it"), st("home-front: ship it")]
    done = [st("home-front: build it", steps.DONE), st("home-front: ship it")]
    twins = [st("home-front: build it"), st("home-front: build it")]
    for name, have, ref in (("bool", two, True), ("no-such-position", two, 5), ("no-steps", [], 1), ("empty-entry", two, [""]), ("no-such-text", two, ["home-front: test it"]),
                            ("none-open", [], ["home-front: test it"]), ("two-match", twins, ["home-front: build it"]), ("already-done", done, 1)):
        env.case(f"steps/resolve-{name}", lambda have=have, ref=ref: steps.resolve(have, ref, "done"))
    for name, spec in (("not-json", "the first one"), ("not-mapping", [1]), ("empty-text", {1: ""}), ("two-steps", {1: "home-front: a\nhome-front: b"}), ("named-twice", {1: "home-front: a", "1": "home-front: b"}),
                       ("two-read-alike", {1: "home-front: same", 2: "home-front: same"}), ("reads-as-another", {1: "home-front: ship it"}),
                       ("swap", {1: "home-front: ship it", 2: "home-front: test it"})):
        env.case(f"steps/reword-{name}", lambda spec=spec: steps.resolve_reword(two, spec))
    env.case("steps/done-and-dropped", lambda: steps.apply(two, None, [0], [0], "home-front", 1.0))
    env.case("steps/next-lists-done", lambda: steps.apply(two, "home-front: build it\nhome-front: ship it", [0], [], "home-front", 1.0, written="home-front: build it"))
    env.case("steps/reword-not-in-next", lambda: steps.apply(two, "home-front: ship it", [], [], "home-front", 1.0, reworded={0: "home-front: build it again"}))
    env.case("steps/one-line-dropped-unsaid", lambda: steps.apply(two, "home-front: ship it", [], [], "home-front", 1.0))
    env.case("steps/two-lines-dropped-unsaid", lambda: steps.apply(two, "home-front: something else entirely", [], [], "home-front", 1.0, lined={}))


# ------------------------------------------------------------------------------------------------------------ commands in steps
def _commands(env) -> None:
    from stackshot.model import step_commands as sc
    H = env.owner

    def case(name, fn, shell=None):
        def go():
            if shell is None:
                return fn()
            with setting("steps", "owner_shell", shell):
                return fn()

        env.case(name, go)

    case("commands/pane-line-powershell", lambda: sc.pane_problem("! git pull"))
    case("commands/pane-line-unix", lambda: sc.pane_problem("! git pull"), "sala-shell")
    case("commands/pane-line-no-shell-rule", lambda: sc.pane_problem("! git pull"), "any")
    case("commands/not-in-backticks", lambda: sc.command_problem("In PowerShell: run git pull --rebase", who=H))
    case("commands/bash-for-host", lambda: sc.command_problem("In PowerShell: run `sudo systemctl restart demo`", who=H))
    case("commands/no-place", lambda: sc.command_problem("Run `git pull --rebase`", who=H), "powershell")
    case("commands/no-place-next-line", lambda: sc.command_problem("run `git pull --rebase`", "next line", None, H), "powershell")
    case("commands/windows-on-unix", lambda: sc.command_problem("Run `Get-Process | Stop-Process`", who=H), "sala-shell")
    def other_machine():      # the machines a text may name come from the list a fleet manager posts
        listed = env.T / "state/machines-list.json"
        listed.write_text('{"machines": [{"name": "box-b"}]}', encoding="utf-8")
        try:
            return sc.command_problem("The service of box-b is down: run `ls -la /srv/demo`", who=H)
        finally:
            listed.unlink()

    case("commands/other-machine", other_machine, "sala-shell")
    case("commands/paste-unboxed", lambda: sc.paste_problem("paste demo@example.com into the form", who=H))

    def item(desc="- Goal: a thing", step="press the button"):
        return {"status": "open", "description": desc, "metadata": {"state": "your-step", "mover": H, "step": step}}

    case("commands/description-command", lambda: sc.problem(item("- Goal: a thing\n```bash\ngit pull\n```")))
    case("commands/description-numbered", lambda: sc.problem(item("- Goal: a thing\n1. open the page\n2. press the button")))
    case("commands/description-pane-line", lambda: sc.problem(item("- Goal: a thing\n- ! git pull")))
    case("commands/step-points-elsewhere", lambda: sc.problem(item(step="do what is described below")))


# ------------------------------------------------------------------------------------------------------------ drafts
def _drafts(env) -> None:
    from stackshot.model import draft
    H = env.owner

    def item(**meta):
        return {"status": "open", "description": env.DESC, "metadata": {"mover": H, **meta}}

    env.case("draft/step-asks-to-post", lambda: draft.problem(item(state="your-step", step="post the announcement in the team channel")))
    env.case("draft/offer-after-closed", lambda: draft.offer_problem(item(needs=["decision"], ask=ASK, options=[{"label": "post the announcement", "line": "Post it today.", "recommended": True}]),
                                                                    item(needs=["decision"], draft="the announcement", draft_closed=[], draft_retired=True)))


# ------------------------------------------------------------------------------------------------------------ the one-time passes
def _passes(env) -> None:
    from stackshot.model import item_project_pass as ipp, last_activity_pass as lap, migration, model_guards as mg
    from stackshot.service import stamp

    for tag, mod, op, other in (("project-pass", ipp, "project_id", "unproject_id"), ("activity-pass", lap, "lastact", "unlastact")):
        for name, spec, op_ in (("extra-key", {"extra": 1}, op), ("no-items", {"items": []}, op), ("no-entries", {"items": []}, other), ("pass-id", {"items": ["a1"], "pass_id": "x"}, op),
                                ("dry-on-undo", {"items": [{}], "dry": True}, other)):
            env.case(f"{tag}/{name}", lambda mod=mod, spec=spec, op_=op_: mod.write_op(stamp, spec, op_, "home-front"))

    def unreadable():
        was, lap.ties = lap.ties, lambda S, now: ({}, "no log to read")
        try:
            lap.write_op(stamp, {"items": ["a1"]}, "lastact", "home-front")
        finally:
            lap.ties = was

    env.case("activity-pass/logs-unreadable", unreadable)
    env.case("activity-pass/entry-empty", lambda: lap.entry_problem({}))
    env.case("activity-pass/entry-other-key", lambda: lap.entry_problem({"colour": 1}))

    def guards_broken():
        def boom(_gid):
            raise RuntimeError("a made-up failure")

        fake = types.SimpleNamespace(ctx=mg.Ctx(shown=boom), after_open=lambda i: [], anchored=lambda g, p: None, one_mover=True)
        return migration.problems(fake, "7", {"status": "open", "metadata": {}})

    env.case("migration/guards-unreadable", guards_broken)
