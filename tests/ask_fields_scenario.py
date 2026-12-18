"""The fields of an ask: the only-decision rule, the options audit, the page note and the stale fields.

Each part below was a suite of its own; tests/_parts.py runs each in a child process of its own (a fresh interpreter, scratch folder and config), so no part sees another's state.

    tests/run-suite ask_fields  -> exit 0 / 1"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _parts


def part_only_decision():
    # was tests/ask_only_decision_scenario.py
    """Scenario test for the `update` write that sets only an ask and its options on an item that is not yet on the owner's call — fixture data, no live store, no network, no server socket.

  1  an ask with options and no `needs` on an open item the session holds: the write is accepted, the server adds the decision need, the mover becomes the owner (the path
     needs=decision with an ask takes), the question is on the owner's move, and the reply says what the server did
  2  options alone beside a stored ask add the need too; with no ask anywhere they add none
  3  the same write on a parked item (a wait is set): the ask and its options are stored, the wait is untouched, no decision need is added, and the reply says he does not have the
     question and that it does not reach his move while the item is parked (unpark with clear_wait=true and needs=decision in one write, which this suite runs)
  4  what is left alone: an item already on his call, a write with no ask, a write that gives its own needs or state (needs, status, step); status=open beside an ask, and an item
     whose needs name a session, still gain the need (the session stays)
  5  an ask with a Recommend that is no yes or no and no options is refused, and the refusal says the ask needs options (or a yes/no Recommend)

    uv run tests/ask_fields_scenario.py        → exit 0 / 1"""
    import json, os, re, sys, pathlib, time, logging
    SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
    import _scratch, _instance
    tmp = _scratch.mkdtemp(prefix="askform-"); T = pathlib.Path(tmp)
    toml = _instance.apply(_instance.base_toml())
    toml = toml.replace('session_links = "~/.local/state/salamander/fleet"', 'session_links = ""', 1); assert 'session_links = ""' in toml
    for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"),
                     ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"), ("project_touch", f"{tmp}/touch"), ("rules", f"{tmp}/RULES.md"), ("timezone", "Asia/Dubai")):
        toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
    toml, n = re.subn(r'(?m)^prefixes = .*$', 'prefixes = ["[work] ", "[home] "]', toml); assert n == 1
    toml = _instance.set_person(toml)
    toml, n = re.subn(r'(?m)^transcripts = .*$', f'transcripts = ["{tmp}/no-such-root", "{tmp}/transcripts"]', toml); assert n == 1
    toml, n = re.subn(r"(?m)^require_marks = true", "require_marks = false", toml); assert n == 1   # this suite's writes replace next wholesale; the checklist has its own suite
    (T / "stackshot.toml").write_text(toml, encoding="utf-8")
    (T / "RULES.md").write_text("# rules\n\n" + "- a rule the connector serves, long enough to count as a rulebook.\n" * 20, encoding="utf-8")
    os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off", STACKSHOT_FLEET_DIR=f"{tmp}/fleet"); os.environ.pop("STACKSHOT_URL", None)
    for d in ("store/a", "fleet/a", "state/site", "brain/projects", "transcripts/-home-x"): (T / d).mkdir(parents=True)
    NAMES = ("home-front", "team-back", "home-stew")
    U = {n: f"00000000-0000-4000-8000-00000000000{i}" for i, n in enumerate(NAMES, 1)}
    now0 = time.time(); H = 3600.0
    (T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "testbox", "claude": "1.0.0"}))
    (T / "fleet/a/sessions.json").write_text(json.dumps({u: {"name": n, "machine": "a", "seen": now0} for n, u in U.items()}))
    (T / "store/projects.json").write_text(json.dumps({"pages": {"projects/alpha": {"title": "Alpha", "name": "Alpha", "org": "home", "tags": [], "type": "project", "session": "home-stew", "status": "active",
                                                                                    "board": [], "board_open": 0, "agents": {"home-front": "the front", "team-back": "the back"}, "back_agents": {"team-back": "the back"}}}}))
    (T / "brain/projects/alpha.md").write_text("---\ntitle: Alpha\ndisplay-name: home-stew\nagents:\n  home-front: the front\n  background:\n    team-back: the back\n---\n\n# Alpha\n")
    (T / "store/next-id").write_text("900"); (T / "store/anchors.json").write_text("{}")
    (T / "state/waiting.json").write_text(json.dumps({"baseline": now0 - 100 * 86400, "seen": {}, "reported": []}))

    DESC = "- A decision on the home-brain work\n- Done when decided"
    LINK = "https://example.test/projects/home-brain/design"
    MD = f"[design]({LINK})"
    fails = []; ran = []
    def check(name, cond, got=None):
        ran.append(name)
        if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:900]}" if got is not None else ""))
    def item(i, status="open", desc=None, **meta):
        (T / f"store/a/{i}.json").write_text(json.dumps({"id": str(i), "subject": f"[home] home-brain work {i}", "description": desc or DESC, "status": status, "updated": now0 - 3 * H,
                                                          "state_updated": now0 - 3 * H, "confirmed": now0 - 3 * H,
                                                          "metadata": {"owner": U["home-front"], "project": "projects/alpha", "next": "Oliver: answer the ask", **meta}}))
    def rd(i): return json.loads((T / f"store/a/{i}.json").read_text())
    raw = lambda i: (T / f"store/a/{i}.json").read_text()
    nfiles = lambda: len(list((T / "store/a").glob("*.json")))
    def refused(name, f, *want):
        try:
            out = f(); check(name, False, out)
        except Exception as e:
            check(name, all(w in str(e) for w in want), str(e))
    sys.path.insert(0, STACK); logging.disable(logging.INFO)
    from stackshot.web import server; from stackshot.web.tools import anchors as _wt_anchors; from stackshot.web.tools import route as _wt_route; from stackshot.web import home
    from stackshot.service import update as _update_svc
    from stackshot.core import config as _cfg
    from stackshot.core import call_log as _cl
    from stackshot.model import decision_gates as _dg
    from stackshot.web import publish as _web_publish
    from stackshot.web import page_debts as _web_page_debts
    from stackshot.web.tools import create as _wt_create
    from stackshot.service import telling
    from stackshot.web import render as _rmod
    _web_publish._publish = _wt_anchors._publish = _wt_route._publish = lambda: None
    _web_page_debts._owing_note = lambda debtor: ""
    telling.tell_woken = lambda *a, **k: None
    upd = lambda i, sender="home-front", **kw: _update_svc._update(f"a{i}", sender=sender, **kw)
    ask_of = lambda decide, rec="approve", stakes="a day either way": f"Decide: {decide} · Recommend: {rec} · Stakes: {stakes} · By: no date"



    OPTS = [{"label": "Fast rollout", "line": "Roll out in one week.", "recommended": True}, {"label": "Slow rollout", "line": "Roll out over a month.", "recommended": False}]
    ASK = ask_of("ship the fix", rec="Fast rollout")
    meta = lambda i: rd(i)["metadata"]
    needs_of = lambda i: [str(x).lower() for x in meta(i).get("needs") or []]

    # ================================================================ 1. an ask with options, written alone
    item(1, next="home-front: write the draft", mover="home-front")
    out = upd(1, ask=ASK, options=OPTS)
    check("1 the write is accepted", out.startswith("updated a1"), out)
    check("1 the decision need is added", needs_of(1) == ["decision"], meta(1).get("needs"))
    check("1 the ask and the options are stored", meta(1).get("ask") == ASK and [o["label"] for o in meta(1).get("options") or []] == ["Fast rollout", "Slow rollout"], meta(1))
    check("1 the mover is the owner, the session takes it back after his answer", meta(1).get("mover") == "Oliver" and meta(1).get("then") == "home-front", meta(1))
    check("1 the owner has a step of his own", "Oliver:" in str(meta(1).get("next") or ""), meta(1).get("next"))
    check("1 the reply says what the server did", "added the decision need" in out and "the question is on his move now" in out, out)

    # the same item through the older form, needs=decision beside the ask: the two end alike
    item(2, next="home-front: write the draft", mover="home-front")
    upd(2, needs=["decision"], ask=ASK, options=OPTS)
    same = lambda k: meta(1).get(k) == meta(2).get(k)
    check("1 the alone form and the needs form leave the same needs, mover, then and options", all(same(k) for k in ("needs", "mover", "then", "options", "ask")), (meta(1), meta(2)))

    # ================================================================ 2. options alone beside an ask the item already holds
    item(3, next="home-front: write the draft", mover="home-front", ask=ASK)
    out = upd(3, options=OPTS)
    check("2 options alone beside a stored ask add the decision need", needs_of(3) == ["decision"] and meta(3).get("mover") == "Oliver", meta(3))
    check("2 …and the reply says so", "added the decision need" in out, out)
    item(4, next="home-front: write the draft", mover="home-front")
    out = upd(4, options=OPTS)
    check("2 options with no ask anywhere add no decision need", "decision" not in needs_of(4), meta(4))

    # ================================================================ 3. a parked item keeps its wait
    item(5, next="home-front: wait for the run", mover="home-front", hold=True, wake="2099-01-01", wait_kind="time")
    before = {k: meta(5).get(k) for k in ("wake", "hold", "wait_kind", "until", "mover")}
    out = upd(5, ask=ASK, options=OPTS)
    after = {k: meta(5).get(k) for k in before}
    check("3 the ask and the options are stored on a parked item", meta(5).get("ask") == ASK and bool(meta(5).get("options")), meta(5))
    check("3 no decision need is added", "decision" not in needs_of(5), meta(5).get("needs"))
    check("3 the wait and the mover are untouched", before == after, (before, after))
    check("3 the reply says the question is not with him and does not reach his move while parked", "does not have the question" in out and "while it is parked" in out and "clear_wait=true (and clear_hold=true if it holds) and needs=decision" in out, out)
    check("3 …and does not claim the decision need", "added the decision need" not in out, out)
    out = upd(5, clear_wait=True, clear_hold=True, needs=["decision"])
    check("3 unparking with clear_wait=true and needs=decision, as the reply says, puts the stored ask on his move", needs_of(5) == ["decision"] and meta(5).get("mover") == "Oliver" and meta(5).get("ask") == ASK, (meta(5), out))

    # ================================================================ 4. what is left alone
    item(6, next="home-front: write the draft", mover="home-front", needs=["decision"], ask=ASK, options=OPTS)
    out = upd(6, ask=ask_of("ship the fix today", rec="Fast rollout"))
    check("4 an item already on his call gets no second need and no note", needs_of(6) == ["decision"] and "added the decision need" not in out, (meta(6).get("needs"), out))
    item(7, next="home-front: write the draft", mover="home-front")
    out = upd(7, priority="p3")
    check("4 a write with no ask adds no decision need", "decision" not in needs_of(7) and "added the decision need" not in out, out)
    item(8, next="home-front: write the draft", mover="home-front", needs=["team-back"])
    upd(8, needs=["team-back"], ask=ASK, options=OPTS)
    check("4 a write that gives its own needs is taken as given", "decision" not in needs_of(8), meta(8).get("needs"))

    item(9, next="home-front: write the draft", mover="home-front", needs=["team-back"])
    out = upd(9, ask=ASK, options=OPTS)
    check("4 an item whose needs name a session gains the decision need and keeps the session", needs_of(9) == ["decision", "team-back"], (meta(9).get("needs"), out))
    item(10, next="home-front: write the draft", mover="home-front")
    out = upd(10, status="open", ask=ASK, options=OPTS)
    check("4 status=open beside an ask changes no state, so the need is added", needs_of(10) == ["decision"] and "added the decision need" in out, (meta(10).get("needs"), out))
    item(11, next="home-front: write the draft", mover="home-front")
    out = upd(11, mover="home-front", ask=ASK, options=OPTS)
    check("4 a call that states a state of its own (mover) is taken as given: no need added", "decision" not in needs_of(11) and "added the decision need" not in out, (meta(11).get("needs"), out))

    # ================================================================ 5. an ask the page cannot draw
    item(12, next="home-front: write the draft", mover="home-front")
    refused("5 a Recommend that is no yes or no with no options is refused, and the refusal says the ask needs options", lambda: upd(12, ask=ask_of("pick a lane", rec="the east lane")), "Refused: this ask lists no options", "yes or no")
    check("5 …and nothing was added", "decision" not in needs_of(12) and not meta(12).get("ask"), meta(12))

    import shutil; shutil.rmtree(tmp, ignore_errors=True)
    print(("ok" if not fails else "FAILED") + f": ask-only decision scenario, {len(ran)} checks" + (f", {len(fails)} failed" if fails else "")); sys.stdout.flush(); os._exit(1 if fails else 0)


def part_options_audit():
    # was tests/ask_options_audit_scenario.py
    """Scenario test for the audit's ask-options check (audit_checks.check_ask_options through filing_findings and audit_run.filing_pass): an open item's ask the page cannot be answered from. Fixture items,
messages replaced by recorders, no live store, no network, no model call.

An open question ("which layout …") on an item that lists no options gets a bare Yes / No on the item page, which cannot answer it, and a Recommend that answers a different question reads as a mistake. The write gates
refuse such an ask now; this finds the ones written before them, or that got through (a Yes / No pair stored under an open Decide, a Recommend that does not match the options).

  1  found: an old ask still showing Yes / No on an open question (no options; a Yes / No pair stored; an Approve / Decline pair stored), an ask that names alternatives with no option listed; the detail says
     what the page shows, the fix is the one line that tells the mover to rewrite the ask with options
  2  found: a Recommend part that does not match, with options (it does not name the recommended one; it names another) and with Yes / No under an open Decide (it answers yes or no)
  3  not found: a yes/no Decide with a matching Recommend (no options; a Yes / No pair), an open question that lists its options with a Recommend naming the recommended one, a Decide that holds "what" only later,
     an item that needs no decision, a watcher's own ask, a closed item, an item with no ask (ask-missing's), and the same words in the description only
  3b a Recommend that names its option by label (any case, trailing punctuation), letter, number, place ("the second") or leading word, or says there is no pick, is no mismatch; one that plainly names another
     option, or none by any form, is; with two options (drawn without letters) any place counts
  3b2 a leading word shared with another option's label does not pass the recommended one ("Ship later" for "Ship now"); an option, letter or place right after not, avoid, never, skip, except or instead of is turned away
     ("Wide, not Narrow" names Wide)
  3b4 [keywords.ask_options] (invented stand-ins: particle "zz", refusal "nope"): a label followed by the particle names its option, and a label right after the refusal word is turned away, in the audit and the
     write-time note; with the settings empty nothing changes
  3b5 [keywords.ask_options] `refusals_after` (invented stand-ins: "nay", "instead"; particles "xa", "xo"): the label right before the word is turned away, with an optional particle and spaces between and no word boundary after it
  3c options the page cannot read (one option, no single recommended, a non-boolean recommended) count as Yes / No, so an open question over them is found and the detail says so
  3d an ask that cannot be split into Decide and Recommend is not read
  3e no options and a Recommend that is no yes or no (a person, a topic, a date; any language of the Decide part) is found, once, with the same fix line; not found: options listed, a Recommend of yes / no /
     approve / go ahead, a decision-less item, a watcher's ask, a closed item; the yes/no words are the English ones plus [keywords.ask_options] yes_no_words (stand-ins: Greek words, "vey") and a `particles` suffix
  4  the pass: the finding is a filing-pass finding, sent once to where the daily run's findings go (the project's -main agent, marked for the owner, for the owner's own item) with the fix line; sent again after a write
     only while it stands; quiet once the ask is rewritten with options (no message, gone from the record); the check is the write gates' own matchers (the server's names are ask_read's)

    tests/run-suite ask_fields        → exit 0 / 1"""
    import json, os, pathlib, re, sys, time, unicodedata

    SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
    import _scratch, _instance
    tmp = _scratch.mkdtemp(prefix="askopts-"); T = pathlib.Path(tmp)
    sys.path.insert(0, STACK); sys.path.insert(0, os.path.join(STACK, "tools"))

    toml = pathlib.Path(STACK, "stackshot.example.toml").read_text(encoding="utf-8")
    toml = toml.replace('session_links = "~/.local/state/salamander/fleet"', 'session_links = ""', 1); assert 'session_links = ""' in toml   # never the host's sala store
    for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"), ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"),
                     ("project_touch", f"{tmp}/touch"), ("rules", f"{tmp}/RULES.md"), ("timezone", "Asia/Dubai")):
        toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
    toml = _instance.set_person(toml)
    for key, val in (("agent", "falcon-audit"), ("builder", "falcon-engineer"), ("main", "falcon-main")):
        toml, n = re.subn(rf"(?m)^{key} = \"my-[a-z]+\"", f"{key} = \"{val}\"", toml); assert n == 1, key
    toml, n = re.subn(r'(?m)^(\[audit\][^\n]*\n)enabled = false', r'\g<1>enabled = true', toml); assert n == 1
    (T / "stackshot.toml").write_text(toml, encoding="utf-8")
    (T / "home/.claude/sessions").mkdir(parents=True)                                              # an isolated HOME: the pane registry is a folder of ours
    os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off", HOME=str(T / "home"), STACKSHOT_FLEET_DIR=f"{tmp}/fleet"); os.environ.pop("STACKSHOT_URL", None)
    for d in ("store/a", "brain/projects", "fleet/a", "state"): (T / d).mkdir(parents=True)
    (T / "store/anchors.json").write_text("{}"); (T / "store/projects.json").write_text(json.dumps({"pages": {}})); (T / "store/next-id").write_text("1")
    (T / "fleet/a/sessions.json").write_text("{}"); (T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "testbox", "claude": "1.0.0"}))

    from stackshot.audit import audit_checks as AC; from stackshot.audit import audit_run as AR; from stackshot.model import ask_read
    H = 3600; now = time.time()
    OWNER = "00000000-0000-4000-8000-000000000001"
    fails = []; ran = []
    def check(name, cond, got=None):
        ran.append(name)
        if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:700]}" if got is not None else ""))

    def item(i, status="open", wrote=None, description="- A thing, finished when it works", **meta):
        wrote = now - H if wrote is None else wrote
        d = {"id": str(i), "subject": f"[home] item a{i}", "description": description, "status": status, "updated": wrote, "state_updated": wrote, "confirmed": wrote,
             "written_at": wrote, "written_by": "home-agent", "metadata": {"owner": OWNER, "project": "projects/alpha", **meta}}
        return f"a{i}", d
    def asking(i, ask, options=None, **kw):
        """An item that needs the owner's decision (his move, as the audit sees it)."""
        return item(i, state="your-call", needs=["decision"], mover="Oliver", ask=ask, next="Oliver: decide", **({"options": options} if options else {}), **kw)
    def ask(decide, rec, stakes="a day either way", by="no date"): return f"Decide: {decide} · Recommend: {rec} · Stakes: {stakes} · By: {by}"
    def opts(*labels, rec=None):
        rec = labels[0] if rec is None else rec
        return [{"label": l, "line": f"Go with {l}.", "recommended": l == rec} for l in labels]
    def build(*pairs): return dict(pairs)
    ROLES = {"home-agent": {"role": "background"}, "alpha-main": {"role": "front"}, "alpha-builder": {"role": "background"}}
    sent = []
    def deliver(to, text, fyi=False): sent.append((to, text, fyi)); return True, "[200] ok"
    def env(**kw):
        kw.setdefault("pages", lambda run, deadline: {"enabled": False, "mode": "", "counts": {}})
        return AR.Env(roles=ROLES, fallback=lambda p: "alpha-main", builder=lambda p: "alpha-builder", page_of=lambda p: ("", None), deliver=kw.pop("deliver", deliver), sessions=lambda: None, **kw)
    def clear_state():
        for p in (T / "state/audit").glob("*.json"): p.unlink()
        sent.clear()
    def found(items):
        fs, _flags = AC.filing_findings(items, {}, now, env())
        return {f["id"]: f for f in fs if f["category"] == "ask-options"}, fs

    OPEN = ask("which layout the item page uses", "the narrow one")
    YESNO = ask("whether to ship the retry change", "yes")
    ALT = ask("the side panel's left line: A (full height, as now) or B (starts below the cards)", "A")
    OPT_PAIR = [{"label": "Yes", "line": "Answer yes.", "recommended": True}, {"label": "No", "line": "Answer no.", "recommended": False}]
    GO_PAIR = [{"label": "Approve", "line": "Go ahead.", "recommended": True}, {"label": "Decline", "line": "Hold it.", "recommended": False}]

    # ---- 1. found: Yes / No under a question it cannot answer
    cases = build(
        asking(1, OPEN),                                                           # the old ask: an open question, no options, so the page draws Yes / No
        asking(2, ask("how the nightly run should retry", "three tries"), OPT_PAIR),   # a Yes / No pair stored under an open question
        asking(3, ask("what to do about the stale cache", "drop it"), GO_PAIR),        # an Approve / Decline pair under one
        asking(4, ALT),                                                            # alternatives named, none listed
        asking(5, ask("“when” to cut the release", "friday")),                      # a quote does not hide the opening word
    )
    got, _all = found(cases)
    check("1 an old ask still on Yes / No under an open question is found, with what the page shows", set(got) == {"board" "#1", "board" "#2", "board" "#3", "board" "#4", "board" "#5"}
          and "open question" in got["board" "#1"]["detail"] and "only Yes / No under it" in got["board" "#1"]["detail"], got)
    check("1 …a stored Yes / No pair, and an Approve / Decline pair, count as the same buttons", "only Yes / No" in got["board" "#2"]["detail"] and "only Yes / No" in got["board" "#3"]["detail"], (got["board" "#2"], got["board" "#3"]))
    check("1 …alternatives with no option listed are found as such", "names alternatives" in got["board" "#4"]["detail"] and "lists no options" in got["board" "#4"]["detail"], got["board" "#4"])
    f1 = got["board" "#1"]
    check("1 the finding has the audit's shape: project, mover, category, source code, and the fix is the one line to rewrite the ask with options",
          f1["project"] == "projects/alpha" and f1["mover"] == "Oliver" and f1["source"] == "code" and f1["fix"] == AC.FIX["ask-options"] and "rewrite the ask with options" in f1["fix"]
          and "\n" not in f1["fix"] and "2 to 6" in f1["fix"], f1)
    check("1 the category is one the filing pass can raise, with a fix line", "ask-options" in AC.CHECKS_FILING and AC.FIX.get("ask-options"))

    # ---- 2. found: a Recommend that does not match
    miss = build(
        asking(9013, ask("which layout the item page uses", "Beta"), opts("Alpha", "Beta", "Gamma", rec="Gamma")),      # options listed; the Recommend names another option, not the recommended one
        asking(9082, ask("which layout the item page uses", "the slim one"), opts("Wide", "Narrow")),                  # the Recommend names none of the options
        asking(9071, ask("which layout the item page uses", "yes")),                                                    # no options, open Decide, Recommend answers yes
        asking(9011, ask("which layout the item page uses", "No, keep it"), OPT_PAIR),
    )
    got, _all = found(miss)
    check("2 options listed and the Recommend names another option: found, naming both", "board" "#9013" in got and "does not name the recommended option ('Gamma')" in got["board" "#9013"]["detail"]
          and "names another ('Beta')" in got["board" "#9013"]["detail"] and "Yes / No" not in got["board" "#9013"]["detail"], got.get("board" "#9013"))
    check("2 options listed and the Recommend names none: found", "board" "#9082" in got and "does not name the recommended option ('Wide')" in got["board" "#9082"]["detail"] and "names another" not in got["board" "#9082"]["detail"], got.get("board" "#9082"))
    check("2 Yes / No under an open Decide whose Recommend answers yes: both halves in one finding", "board" "#9071" in got and "open question" in got["board" "#9071"]["detail"]
          and "answers yes or no to a question that is not a yes/no" in got["board" "#9071"]["detail"] and got["board" "#9071"]["detail"].count("; ") == 1, got.get("board" "#9071"))
    check("2 …a stored Yes / No pair under an open Decide whose Recommend opens with no: the buttons and the yes/no answer, in one finding",
          "board" "#9011" in got and "only Yes / No under it" in got["board" "#9011"]["detail"] and "answers yes or no to a question that is not a yes/no" in got["board" "#9011"]["detail"], got.get("board" "#9011"))

    # ---- 3. not found
    fine = build(
        asking(20, YESNO),                                                                     # a yes/no Decide, a Recommend that answers it, the page's Yes / No
        asking(21, YESNO, OPT_PAIR),                                                           # …with the pair stored
        asking(22, ask("whether to ship the retry change", "yes, ship it")),                    # "yes" in a Recommend that answers a yes/no
        asking(23, ask("which layout the item page uses", "Narrow, the one that fits a phone"), opts("Wide", "Narrow", rec="Narrow")),      # an open question that lists its answers, Recommend names the recommended one
        asking(24, ask("whether what we shipped is enough", "yes")),                              # "what" only later in a yes/no frame
        asking(25, ask("should we ship A or hold", "yes")),                                      # a "should" frame passes the read the write gates use
        item(26, state="doing", needs=["home-agent"], ask=OPEN, mover="home-agent", next="home-agent: build it"),      # needs no decision
        item(27, state="your-call", needs=["decision"], mover="Oliver", ask="Decide: when does the vendor reply arrive? · Options: arrived / ask again in a week, two weeks or a month / not yet, ask again on <date> / drop", next="Oliver: decide", watch={"asked": "relay"}),      # a watcher's own ask
        asking(28, OPEN, status="completed", outcome="done"),                                     # closed
        item(29, state="your-call", needs=["decision"], mover="Oliver", next="Oliver: decide"),    # no ask at all: ask-missing's
        asking(30, YESNO, description="- Which of the two options is better?\n- Option A or option B"),   # the same words in the description only
    )
    got, allf = found(fine)
    check("2/3 a yes/no with a matching Recommend (no options, a stored pair, a Recommend that opens with yes), an open question that lists its options, a Decide holding 'what' only later,"
          " a 'should' frame, an item that needs no decision, a watcher's ask, a closed item, no ask and a description alone are none a finding", set(got) == set(), got)
    mm = ask_read.recommend_missing({"ask": ask("which", "Beta"), "options": opts("Alpha", "Beta", rec="Alpha")})
    check("3 the matcher is the write gates': the server's names are ask_read's own", mm == "Alpha", mm)
    from stackshot.web import server
    from stackshot.model import decision_gates as _dg
    check("3 …_dg._open_question, _recommend_missing, _alternatives and _yes_no_options are ask_read's functions", _dg._open_question is ask_read.open_question and _dg._recommend_missing is ask_read.recommend_missing
          and _dg._alternatives is ask_read.alternatives and _dg._yes_no_options is ask_read.yes_no_options and _dg._lettered_alternatives is ask_read.lettered_alternatives)

    # ---- 3b. a Recommend that names its option in another form is no mismatch
    LAYOUT = lambda rec, o: asking(0, ask("which layout the item page uses", rec), o)[1]["metadata"]
    O3 = opts("Wide", "Narrow", "Tall", rec="Narrow")                 # the recommended one is the second of three
    def mism(rec, o=O3): return ask_read.recommend_mismatch(LAYOUT(rec, o))
    for what, rec in (("its label, in any case and with trailing punctuation", "NARROW!"), ("its label in a longer sentence", "Narrow, the one that fits a phone"), ("its letter", "B"),
                      ("its letter and label", "B, Narrow"), ("its letter with a note", "B: fits a phone"), ("'option 2'", "option 2"), ("'#2'", "#2"), ("a number", "2"), ("'the second'", "the second one"),
                      ("'2nd'", "2nd"), ("'option B'", "go with option B"), ("no pick: 'none, your call'", "none, your call"), ("no pick: 'either'", "either works")):
        check(f"3b {what} names the recommended option: no mismatch", mism(rec) == "", (rec, mism(rec)))
    OLB = opts("Yes, ship", "Hold it", "Drop it", rec="Yes, ship")
    check("3b a Recommend whose leading word is one of the label's words ('ship' for 'Yes, ship') or the label's leading word is in it is none", mism("ship", OLB) == "" and mism("yes", OLB) == "" and mism("Ship it now", OLB) == "")
    OLB2 = opts("Cut it back", "Keep it", rec="Cut it back")
    check("3b …a leading word that is only an article or a preposition is not a match, so 'the slim one' names none", mism("the slim one", OLB2) == "none", mism("the slim one", OLB2))
    check("3b with two options, which the page draws with no letters and the recommended one first, any letter or place counts", mism("A", opts("Wide", "Narrow", rec="Narrow")) == "" and mism("the first", opts("Wide", "Narrow", rec="Narrow")) == "")
    check("3b a Recommend that plainly names another option by label, letter or place is a mismatch naming it", mism("Wide") == "Wide" and mism("A") == "Wide" and mism("option 3") == "Tall" and mism("the first") == "Wide" and mism("C, Tall") == "Tall", [mism(x) for x in ("Wide", "A", "option 3", "the first", "C, Tall")])
    check("3b a Recommend that names no option by any form is a mismatch of none; 'A new column' is no place", mism("the slim one") == "none" and mism("A new column would do") == "none", (mism("the slim one"), mism("A new column would do")))
    check("3b a place past the last option is not read as another option", mism("option 6") == "", mism("option 6"))
    got, _all = found(build(*[asking(60 + i, ask("which layout the item page uses", r), O3) for i, r in enumerate(("B", "option 2", "the second", "narrow.", "Narrow, fits a phone"))]))
    check("3b through the check: none of those forms is a finding", got == {}, got)
    got, _all = found(build(asking(9012, ask("which layout the item page uses", "A"), O3), asking(9010, ask("which layout the item page uses", "the slim one"), O3)))
    check("3b …and a plain wrong letter and a Recommend naming nothing each are", set(got) == {"board" "#9012", "board" "#9010"} and "names another ('Wide')" in got["board" "#9012"]["detail"] and "names another" not in got["board" "#9010"]["detail"], got)

    # ---- 3b2. a shared leading word does not pass the wrong option, and "not" turns an option away
    def mm(rec, labels, recommended): return ask_read.recommend_mismatch(LAYOUT(rec, opts(*labels, rec=recommended)))
    SHIP, USEDB, USEAB = ("Ship now", "Ship later", "Drop it"), ("Use cache", "Use db", "Skip it"), ("Use A", "Use B", "Use C")
    check("3b2 a shared leading word names the wrong option: 'Ship later' for 'Ship now', 'Use db' for 'Use cache', 'Use B' for 'Use A' are mismatches naming the other",
          (mm("Ship later", SHIP, "Ship now"), mm("Use db", USEDB, "Use cache"), mm("Use B", USEAB, "Use A")) == ("Ship later", "Use db", "Use B"),
          (mm("Ship later", SHIP, "Ship now"), mm("Use db", USEDB, "Use cache"), mm("Use B", USEAB, "Use A")))
    check("3b2 …while the whole recommended label still passes, and a leading word that picks the recommended label out alone passes ('ship' for 'Yes, ship', 'Rename' for 'Rename the field')",
          mm("Ship now", SHIP, "Ship now") == "" and mm("ship", ("Yes, ship", "Hold it", "Drop it"), "Yes, ship") == "" and mm("Rename", ("Rename the field", "Keep it", "Drop it"), "Rename the field") == ""
          and mm("Use A", USEAB, "Use A") == "" and mm("Yes, but later", ("Yes", "Later", "Drop it"), "Yes") == "")
    WNT = ("Wide", "Narrow", "Tall")
    neg = {"Wide, not Narrow": (WNT, "Narrow", "Wide"), "Narrow, not Wide": (WNT, "Wide", "Narrow"), "Not Wide": (WNT, "Wide", "none"), "Avoid Wait; Close": (("Wait", "Close", "Drop"), "Wait", "Close"),
           "Not B": (WNT, "Narrow", "none"), "Not the third": (WNT, "Tall", "none"), "instead of Narrow, take Wide": (WNT, "Narrow", "Wide"), "rather than Wide, Narrow": (WNT, "Wide", "Narrow"),
           "Don't pick Narrow, take Tall": (WNT, "Narrow", "Tall"), "Never Tall": (WNT, "Tall", "none"), "Skip Wide, go Narrow": (WNT, "Wide", "Narrow"), "Except Wide": (WNT, "Wide", "none")}
    got = {r: mm(r, labels, rec) for r, (labels, rec, _w) in neg.items()}
    check("3b2 an option, letter or place right after not / no / avoid / never / skip / except / don't / instead of / rather than is turned away: the Recommend names the other option if it names one, else none",
          got == {r: want for r, (_l, _r, want) in neg.items()}, {r: (got[r], neg[r][2]) for r in neg if got[r] != neg[r][2]})
    check("3b2 …a Recommend that names the recommended option and turns another away still passes, as does 'Narrow over Wide' with no 'not' between and 'B, not A' (a place for the recommended one)",
          mm("Narrow, not Wide", WNT, "Narrow") == "" and mm("Wide, not Narrow", WNT, "Wide") == "" and mm("Narrow over Wide", WNT, "Narrow") == "" and mm("B, not A", WNT, "Narrow") == "" and mm("Use A, not Use B", USEAB, "Use A") == "")
    check("3b2 …a 'not' with a comma after it does not reach the next option ('No, Narrow' names Narrow); the label of a 'no' option still names it ('No change, keep it')",
          mm("No, Narrow", WNT, "Narrow") == "" and mm("No change, keep it", ("No change", "Rework", "Drop it"), "No change") == "")
    got, _all = found(build(*[asking(100 + i, ask("which layout the item page uses", r), opts(*lb, rec=rc)) for i, (r, (lb, rc, _w)) in enumerate(neg.items())]))
    check("3b2 through the check every turned-away Recommend above is a finding", len(got) == len(neg), (len(got), len(neg)))

    # ---- 3b3. option labels in any script: a Greek label is read as words, so the same rules hold (label, other option, no match)
    GR = ("έγκριση", "άρνηση", "αναμονή")
    GRL = ("χρήση νέας διάταξης", "παλιά διάταξη", "αναμονή")
    check("3b3 a Recommend equal to a Greek recommended label (alone, in a sentence, with punctuation, spaced differently) is no mismatch",
          all(mm(r, GR, "έγκριση") == "" for r in ("έγκριση", "έγκριση!", "εγώ έγκριση, συνεχίζουμε αύριο"))
          and mm("Σύσταση: έγκριση.", GR, "έγκριση") == "" and mm("χρήση νέας διάταξης", GRL, "χρήση νέας διάταξης") == "" and mm("χρήση,  νέας  διάταξης", GRL, "χρήση νέας διάταξης") == "",
          [mm(r, GR, "έγκριση") for r in ("έγκριση", "έγκριση!", "εγώ έγκριση, συνεχίζουμε αύριο", "Σύσταση: έγκριση.")])
    check("3b3 …a Greek Recommend that names another option's label is a mismatch naming it; one that names no option is none",
          mm("άρνηση", GR, "έγκριση") == "άρνηση" and mm("παλιά διάταξη", GRL, "χρήση νέας διάταξης") == "παλιά διάταξη" and mm("άλλος τρόπος", GR, "έγκριση") == "none", (mm("άρνηση", GR, "έγκριση"), mm("παλιά διάταξη", GRL, "χρήση νέας διάταξης"), mm("άλλος τρόπος", GR, "έγκριση")))
    check("3b3 …a decomposed (base letter plus a separate accent mark) Greek Recommend matches the same label, and mixed Greek / English labels match whole",
          mm(unicodedata.normalize("NFD", "έγκριση"), GR, "έγκριση") == "" and mm("Ship έγκριση", ("Ship έγκριση", "Hold άρνηση", "Drop it"), "Ship έγκριση") == "", mm(unicodedata.normalize("NFD", "έγκριση"), GR, "έγκριση"))
    check("3b3 …an English label still matches as before, and an English Recommend that differs from the label is still a mismatch",
          mm("Narrow", WNT, "Narrow") == "" and mm("NARROW!", WNT, "Narrow") == "" and mm("Wide", WNT, "Narrow") == "Wide" and mm("the slim one", WNT, "Narrow") == "none")
    got, _all = found(build(asking(9179, ask("which layout the item page uses", "έγκριση"), opts(*GR, rec="έγκριση")), asking(9180, ask("which layout the item page uses", "χρήση νέας διάταξης, αύριο"), opts(*GRL, rec="χρήση νέας διάταξης"))))
    check("3b3 through the check a Greek Recommend equal to its label is no finding", got == {}, got)
    got, _all = found(build(asking(9012, ask("which layout the item page uses", "άρνηση"), opts(*GR, rec="έγκριση")), asking(9010, ask("which layout the item page uses", "άλλος τρόπος"), opts(*GR, rec="έγκριση"))))
    check("3b3 …and a Greek Recommend naming another option, or none, is found", set(got) == {"board" "#9012", "board" "#9010"} and "names another ('άρνηση')" in got["board" "#9012"]["detail"], got)
    check("3b3 the write-time note (_dg._options_note, which reads recommend_missing) is quiet for a Greek Recommend that names its label and speaks for one that does not",
          _dg._options_note(LAYOUT("έγκριση", opts(*GR, rec="έγκριση"))) == "" and "“έγκριση”" in _dg._options_note(LAYOUT("άρνηση", opts(*GR, rec="έγκριση"))), (_dg._options_note(LAYOUT("έγκριση", opts(*GR, rec="έγκριση"))), _dg._options_note(LAYOUT("άρνηση", opts(*GR, rec="έγκριση")))))

    NFD_GR = LAYOUT(unicodedata.normalize("NFD", "έγκριση"), opts(*GR, rec="έγκριση"))      # the Recommend typed as separate accent marks; the label is the composed letters
    check("3b3 the write gate and the audit agree on decomposed Greek: recommend_missing and _dg._options_note are quiet for it, as recommend_mismatch is",
          ask_read.recommend_missing(NFD_GR) == "" and _dg._options_note(NFD_GR) == "" and ask_read.recommend_mismatch(NFD_GR) == "",
          (ask_read.recommend_missing(NFD_GR), _dg._options_note(NFD_GR), ask_read.recommend_mismatch(NFD_GR)))
    check("3b3 …and the label stored decomposed against a composed Recommend, and an NFD Recommend naming another label, are read the same way",
          ask_read.recommend_missing(LAYOUT("έγκριση", opts(*(unicodedata.normalize("NFD", k) for k in GR), rec=unicodedata.normalize("NFD", "έγκριση")))) == ""
          and ask_read.recommend_missing(LAYOUT(unicodedata.normalize("NFD", "άρνηση"), opts(*GR, rec="έγκριση"))) == "έγκριση")

    # ---- 3b4. [keywords.ask_options]: a particle glued to a label, and a refusal word of another language (invented ASCII stand-ins: particle "zz", refusal "nope")
    from stackshot.core import config as _cfg
    def kw_set(particles=(), refusals=(), after=()):
        sec = _cfg.CFG.setdefault("keywords", {}).setdefault("ask_options", {}); sec["particles"] = list(particles); sec["refusals"] = list(refusals); sec["refusals_after"] = list(after)
    def kw_off(): _cfg.CFG.get("keywords", {}).pop("ask_options", None)
    PART = lambda rec, o=WNT, r="Narrow": ask_read.recommend_mismatch(LAYOUT(rec, opts(*o, rec=r)))
    def found_for(rec, labels=WNT, recommended="Narrow"):
        got, _all = found(build(asking(9300, ask("which layout the item page uses", rec), opts(*labels, rec=recommended))))
        return bool(got)
    try:
        kw_off()
        check("3b4 with the settings empty a particle glued to the label is no mention, and 'nope' turns nothing away (the English behavior)",
              PART("Narrowzz") == "none" and found_for("Narrowzz") and PART("nope Wide") == "Wide" and ask_read._mention("Wide", "nope Wide") == (True, False),
              (PART("Narrowzz"), PART("nope Wide"), ask_read._mention("Wide", "nope Wide")))
        kw_set(particles=["zz"])
        check("3b4 a particle setting: the label followed by the particle names the option, through recommend_mismatch and through the audit; without the particle nothing changes",
              PART("Narrowzz") == "" and not found_for("Narrowzz") and PART("Narrow") == "" and PART("Widezz") == "Wide" and PART("Narrowzzq") == "none" and ask_read._mention("Narrow", "Narrowzz") == (True, False),
              (PART("Narrowzz"), PART("Widezz"), PART("Narrowzzq")))
        check("3b4 …a multi-word label takes the particle after its last word; a Greek label takes a stand-in particle too",
              mm("Use Azz", USEAB, "Use A") == "" and mm("Use Bzz", USEAB, "Use A") == "Use B" and mm("έγκρισηzz", GR, "έγκριση") == "", (mm("Use Azz", USEAB, "Use A"), mm("Use Bzz", USEAB, "Use A"), mm("έγκρισηzz", GR, "έγκριση")))
        kw_set(refusals=["nope", "no way"])
        check("3b4 a refusal setting: a label, letter or place right after the word is turned away (the other option, or none), as 'not' does; the English words still work",
              PART("nope Wide, Narrow") == "" and PART("Wide, nope Narrow") == "Wide" and PART("nope Narrow") == "none" and PART("no way Narrow, Wide") == "Wide" and PART("nope B") == "none" and PART("nope the second") == "none"
              and PART("Wide, not Narrow") == "Wide" and PART("nope-ish Narrow") == "" and ask_read._mention("Narrow", "nope Narrow") == (True, True),
              [PART(x) for x in ("nope Wide, Narrow", "Wide, nope Narrow", "nope Narrow", "no way Narrow, Wide", "nope B", "nope the second", "Wide, not Narrow", "nope-ish Narrow")])
        check("3b4 …through the audit the same Recommend is a finding with the setting on and not with it off",
              found_for("nope Narrow") and found_for("Wide, nope Narrow"), (found_for("nope Narrow"), found_for("Wide, nope Narrow")))
        kw_off()
        check("3b4 …and with it off again 'nope Narrow' names the option as it always did", PART("nope Narrow") == "" and not found_for("nope Narrow"), (PART("nope Narrow"), found_for("nope Narrow")))
        # the write-time note: its substring read already finds a glued particle, and a configured refusal word before the only mention makes the label unnamed
        NOTE = lambda rec: _dg._options_note(LAYOUT(rec, opts(*WNT, rec="Narrow")))
        kw_set(particles=["zz"], refusals=["nope"])
        check("3b4 the write-time note (_dg._options_note): quiet for a label with its particle; speaks with the refusal word before the only mention, and not for 'nope Wide, Narrow' or without the word",
              NOTE("Narrowzz") == "" and "“Narrow”" in NOTE("nope Narrow") and NOTE("nope Wide, Narrow") == "" and NOTE("Narrow") == "" and NOTE("Narrow, nope Wide") == "" and NOTE("nope Narrow, Narrow") == "",
              [NOTE(x) for x in ("Narrowzz", "nope Narrow", "nope Wide, Narrow", "Narrow", "Narrow, nope Wide", "nope Narrow, Narrow")])
        kw_off()
        check("3b4 …with the settings off the note is quiet for 'nope Narrow' and 'Narrowzz' (nothing changes)", NOTE("nope Narrow") == "" and NOTE("Narrowzz") == "", (NOTE("nope Narrow"), NOTE("Narrowzz")))
        check("3b4 …the English refusals are not a note either way ('not Narrow' stays as it was)", NOTE("not Narrow") == "")
        kw_set(particles=["zz"], refusals=["nope"])
        check("3b4 …and with a setting on 'not Narrow' is still no note (only the configured words reach the note)", NOTE("not Narrow") == "", NOTE("not Narrow"))
    finally:
        kw_off()

    # ---- 3b5. [keywords.ask_options] `refusals_after`: a word that turns away the label right before it (invented stand-ins: "nay", "instead"; particles "xa", "xo"; labels Keep and Remove)
    KR = ("Keep", "Remove")
    KRM = lambda rec, r="Remove": ask_read.recommend_mismatch(LAYOUT(rec, opts(*KR, rec=r)))
    KRN = lambda rec, r="Remove": _dg._options_note(LAYOUT(rec, opts(*KR, rec=r)))
    def found_kr(rec, recommended="Remove"):
        got, _all = found(build(asking(9310, ask("which of the two the item page does", rec), opts(*KR, rec=recommended))))
        return bool(got)
    try:
        kw_off()
        check("3b5 with the setting empty 'nay' turns nothing away: 'Remove nay Keep' recommending Remove is no mismatch (a substring read, as before), and nothing changes",
              KRM("Keep nay Remove") == "" and KRM("Remove nay Keep") == "" and ask_read._mention("Remove", "Remove nay Keep") == (True, False) and KRN("Remove nay Keep") == "",
              (KRM("Keep nay Remove"), KRM("Remove nay Keep"), ask_read._mention("Remove", "Remove nay Keep")))
        kw_set(after=["nay", "instead"])
        check("3b5 the label before the word is turned away: 'Keep nay Remove' recommending Remove is no mismatch; 'Remove nay Keep' recommending Remove names Keep (mismatch)",
              KRM("Keep nay Remove") == "" and KRM("Remove nay Keep") == "Keep" and KRM("Keep instead Remove") == "" and KRM("Remove instead Keep") == "Keep"
              and ask_read._mention("Keep", "Keep nay Remove") == (True, True) and ask_read._mention("Remove", "Keep nay Remove") == (True, False),
              [KRM(x) for x in ("Keep nay Remove", "Remove nay Keep", "Keep instead Remove", "Remove instead Keep")])
        check("3b5 …the same through the audit: 'Remove nay Keep' is a finding for Remove, 'Keep nay Remove' is not, and the word is read case-insensitively",
              found_kr("Remove nay Keep") and not found_kr("Keep nay Remove") and found_kr("REMOVE NAY keep") and not found_kr("KEEP NAY remove"),
              (found_kr("Remove nay Keep"), found_kr("Keep nay Remove"), found_kr("REMOVE NAY keep"), found_kr("KEEP NAY remove")))
        check("3b5 no right word boundary after the word: 'Remove nayyy Keep' and 'Remove insteadof Keep' are turned away too; the word needs no space before it ('Removenay Keep') and any run of spaces will do",
              KRM("Remove nayyy Keep") == "Keep" and KRM("Keep nayyy Remove") == "" and KRM("Remove insteadof Keep") == "Keep" and KRM("Removenay Keep") == "Keep" and KRM("Remove   nay Keep") == "Keep",
              [KRM(x) for x in ("Remove nayyy Keep", "Keep nayyy Remove", "Remove insteadof Keep", "Removenay Keep", "Remove   nay Keep")])
        check("3b5 a word that merely contains the refusal word at its start is not enough on the left: 'Remove xnay Keep' turns nothing away, and the word must follow the label right away ('Remove, nay Keep' is not)",
              KRM("Remove xnay Keep") == "" and KRM("Remove, nay Keep") == "", (KRM("Remove xnay Keep"), KRM("Remove, nay Keep")))
        check("3b5 a label that stands in the text only where it is turned away names nothing: 'Remove nay' alone is 'none', and the write-time note speaks for it",
              KRM("Remove nay") == "none" and KRM("Keep nay") == "none" and "“Remove”" in KRN("Remove nay") and KRN("Keep nay Remove") == "" and KRN("Remove nay Keep") != "",
              (KRM("Remove nay"), KRM("Keep nay"), KRN("Remove nay"), KRN("Keep nay Remove"), KRN("Remove nay Keep")))
        check("3b5 both orders in one sentence: a place that is accepted still names the label ('Remove nay Keep, Remove' names Remove); every place turned away does not ('Keep nay Remove, Keep nay')",
              ask_read._mention("Remove", "Remove nay Keep, Remove") == (True, False) and KRM("Remove nay Keep, Remove") == "" and KRM("Keep nay Remove, Keep nay") == ""
              and ask_read._mention("Keep", "Keep nay Remove, Keep nay") == (True, True) and ask_read._mention("Keep", "Keep nay Remove, nay Keep") == (True, False) and KRN("Remove nay Keep, Remove") == "" and "“Remove”" in KRN("Remove nay Keep, Remove nay Keep"),
              (KRM("Remove nay Keep, Remove"), KRM("Keep nay Remove, Keep nay"), KRN("Remove nay Keep, Remove"), KRN("Remove nay Keep, Remove nay Keep")))
        check("3b5 …a refusal word before the label ('refusals') and one after it ('refusals_after') work together, and the English words still work: 'not Keep, Remove' names Remove, 'not Remove nay Keep' names Keep, 'Remove nay, not Keep' names none",
              KRM("not Keep, Remove") == "" and KRM("not Remove nay Keep") == "Keep" and KRM("Remove nay, not Keep") == "none", (KRM("not Keep, Remove"), KRM("not Remove nay Keep"), KRM("Remove nay, not Keep")))
        kw_set(particles=["xa", "xo"], after=["nay", "instead"])
        check("3b5 with particles set the label, an optional particle (glued or spaced), optional spaces and the word turn it away: 'Remove xo nay Keep', 'Removexo nay Keep', 'Remove xa instead Keep'",
              KRM("Remove xo nay Keep") == "Keep" and KRM("Removexo nay Keep") == "Keep" and KRM("Remove xa instead Keep") == "Keep" and KRM("Remove xonay Keep") == "Keep" and KRM("Keep xo nay Remove") == "" and KRM("Keep xa nayyy Remove") == "",
              [KRM(x) for x in ("Remove xo nay Keep", "Removexo nay Keep", "Remove xa instead Keep", "Remove xonay Keep", "Keep xo nay Remove", "Keep xa nayyy Remove")])
        check("3b5 …a particle alone turns nothing away ('Remove xo Keep' is a plain mention of both), and a word that is not a particle between the label and the word breaks the shape ('Remove xe nay Keep')",
              KRM("Remove xo, Keep") == "" and ask_read._mention("Remove", "Remove xo Keep") == (True, False) and KRM("Remove xe nay Keep") == "" , (KRM("Remove xo, Keep"), ask_read._mention("Remove", "Remove xo Keep"), KRM("Remove xe nay Keep")))
        kw_set(particles=["xa", "xo"], refusals=["nope"], after=["nay"])
        check("3b5 …it runs beside the particles and the before-words: 'nope Keep' and 'Remove xa nay' both turn a label away, and 'nope Keep nay Remove' names Remove",
              KRM("nope Keep, Remove") == "" and KRM("Keep nay Remove") == "" and KRM("nope Keep xa nay Remove") == "" and KRN("Remove xa nay") != "", [KRM(x) for x in ("nope Keep, Remove", "Keep nay Remove", "nope Keep xa nay Remove")])
        kw_off()
        check("3b5 …and with the setting off again nothing is turned away (the English behavior): the 'Remove nay Keep' read is the plain substring one",
              KRM("Remove nay Keep") == "" and KRN("Remove nay") == "" and ask_read._mention("Remove", "Remove nay Keep") == (True, False), (KRM("Remove nay Keep"), KRN("Remove nay")))
    finally:
        kw_off()

    # ---- 3c. options the page cannot read are Yes / No to it
    bad = build(
        asking(9070, OPEN, [{"label": "Only", "line": "The one.", "recommended": True}]),                                              # one option
        asking(9042, OPEN, [{"label": "Wide", "line": "Wide.", "recommended": False}, {"label": "Narrow", "line": "Narrow.", "recommended": False}]),   # no recommended one
        asking(9081, OPEN, [{"label": "Wide", "line": "Wide.", "recommended": "true"}, {"label": "Narrow", "line": "Narrow.", "recommended": False}]),   # a string, not a boolean
        asking(9080, ask("whether to ship the retry change", "ship"), [{"label": "Only", "line": "The one.", "recommended": True}]),     # a yes/no Decide: fine whatever is stored
    )
    got, _all = found(bad)
    check("3c options the page rejects (one option, no recommended one, a recommended that is not a boolean) are Yes / No to it: the open question is found and the detail says the options are misshaped",
          set(got) == {"board" "#9070", "board" "#9042", "board" "#9081"} and all("stored options are misshaped" in got[k]["detail"] for k in got), got)
    check("3c …a yes/no Decide over them is none", "board" "#9080" not in got)

    # ---- 3d. an ask whose Decide and Recommend cannot be told apart
    sep = build(asking(90, "which layout the item page uses?"), asking(91, "Decide: which layout - Recommend: narrow - Stakes: none"), asking(92, "which layout the item page uses?", opts("Wide", "Narrow")))
    got, _all = found(sep)
    check("3d an ask with no Decide / Recommend separators is not read (the shape gate's and ask-missing's): no finding, no open-question wording", got == {}, got)

    BID = lambda n: "board" + chr(35) + str(n)      # the shown id, built at run time
    # ---- 3e. no options and a Recommend that is no yes or no: the page's Yes / No cannot answer it, whatever words the Decide part is in (ask_read.recommend_not_stance)
    def stance_set(words=(), particles=()):
        sec = _cfg.CFG.setdefault("keywords", {}).setdefault("ask_options", {}); sec["yes_no_words"] = list(words); sec["particles"] = list(particles)
    GREEK_Q = "ποιος θα συμμετάσχει και ποιο θέμα"          # "who joins and which topic": no English question word
    GREEK_YES, GREEK_NO = "ναι", "όχι"                      # stand-in yes and no words of another language
    try:
        kw_off()
        cases = build(
            asking(9400, ask("the guest and the topic for Friday", "Elena, on pricing")),                 # a noun phrase, Recommend names a person and a topic
            asking(9401, ask(GREEK_Q, "η Ελένη και το θέμα των τιμών")),                                    # another language, Recommend names a person and a topic
            asking(9402, ask("whether the guest joins", "Friday at ten")),                                  # a yes/no Decide, Recommend a date
        )
        got, _all = found(cases)
        check("3e no options and a Recommend naming a person, a topic or a date is found, whatever the Decide part's words (an English noun phrase, a yes/no frame, Greek)",
              set(got) == {BID(9400), BID(9401), BID(9402)}, sorted(got))
        d = got[BID(9400)]["detail"]
        check("3e …the detail says it lists no options, quotes the Recommend and says the page shows only Yes / No; the fix is the ask-options fix line",
              "lists no options" in d and "'Elena, on pricing'" in d and "is not a yes or a no" in d and "only Yes / No under it" in d and got[BID(9400)]["fix"] == AC.FIX["ask-options"], got[BID(9400)])
        check("3e …it is one finding kind (ask-options) with the item id, and the shape of the others (project, mover, source code)",
              all(f["category"] == "ask-options" and f["project"] == "projects/alpha" and f["mover"] == "Oliver" and f["source"] == "code" for f in got.values()), got)
        got2, _all = found(build(asking(9410, ask("which layout the item page uses", "the narrow one"))))
        check("3e an open question already found for its Decide part is not found a second time for its Recommend: one finding, one sentence", BID(9410) in got2 and got2[BID(9410)]["detail"].count("; ") == 0
              and "open question" in got2[BID(9410)]["detail"], got2)
        fine = build(
            asking(9420, ask("the guest and the topic for Friday", "Elena, on pricing"), opts("Elena on pricing", "Nikos on pricing")),    # options listed: the Recommend names an option
            asking(9421, ask("whether the guest joins", "yes")),                                               # a yes
            asking(9422, ask("whether the guest joins", "No, not on Friday")),                                   # a no
            asking(9423, ask("whether to ship", "Yes, ship it now")),
            asking(9424, ask("whether to ship", "Approve")),
            asking(9425, ask("whether to ship", '"yes"')),                                                      # behind a quote
            asking(9426, ask("whether to ship", "Go ahead")),
            asking(9427, ask("whether to ship", "Go.")),
            item(9428, state="doing", needs=["home-agent"], ask=ask("the guest and the topic", "Elena"), mover="home-agent", next="home-agent: build it"),     # needs no decision
            item(9429, state="your-call", needs=["decision"], mover="Oliver", ask="Decide: who has arrived? · Options: arrived / not yet / drop", next="Oliver: decide", watch={"asked": "relay"}),   # a watcher's own ask
            asking(9430, ask("the guest and the topic", "Elena"), status="completed", outcome="done"),           # closed
        )
        got3, _all = found(fine)
        check("3e not found: options listed, a Recommend of yes, no, approve, go ahead (also behind a quote or a no with words), an item that needs no decision, a watcher's own ask, a closed item", got3 == {}, got3)
        nonyes = build(*[asking(9440 + i, ask("whether to ship", r)) for i, r in enumerate(("Yesterday", "Nothing yet", "Notion", "Go with Elena", "Hold the 12th", "Elena"))])
        got4, _all = found(nonyes)
        check("3e a Recommend that only starts with the letters of a yes/no word (Yesterday, Nothing, Notion), or with go / hold as the first word of a phrase that names something, is found", len(got4) == 6, sorted(got4))
        gk = lambda rec: bool(found(build(asking(9450, ask(GREEK_Q, rec))))[0])      # True when found: the Recommend is no yes or no
        check("3e with the settings empty a Greek yes or no is no yes or no (only the English words ship)", gk(GREEK_YES) and gk(GREEK_NO + ", αύριο"), (gk(GREEK_YES), gk(GREEK_NO)))
        stance_set(words=[GREEK_YES, GREEK_NO])
        check("3e [keywords.ask_options] yes_no_words: the configured words make a Recommend a yes or a no (alone, with a comma, behind a quote), through the audit; a Greek name is still not",
              not gk(GREEK_YES) and not gk(GREEK_NO + ", αύριο") and not gk("«" + GREEK_YES + "»") and gk("η Ελένη"), (gk(GREEK_YES), gk(GREEK_NO + ", αύριο"), gk("η Ελένη")))
        check("3e …the same words answer ask_read.recommend_stance, the English ones still work beside them, and a word that only starts with one is none",
              ask_read.recommend_stance(GREEK_YES) and ask_read.recommend_stance("Yes") and not ask_read.recommend_stance("Elena") and ask_read.recommend_stance(GREEK_NO.upper() + "!")
              and not ask_read.recommend_stance(GREEK_YES + "φ"))
        stance_set(words=["vey"], particles=["zz"])
        check("3e a `particles` suffix may follow a configured word ('veyzz' counts, 'veyq' does not)",
              ask_read.recommend_stance("veyzz, do it") and not ask_read.recommend_stance("veyq") and ask_read.recommend_stance("vey"), (ask_read.recommend_stance("veyzz"), ask_read.recommend_stance("veyq")))
        kw_off()
        check("3e …off again, 'vey' is no yes or no", not ask_read.recommend_stance("vey"))
    finally:
        kw_off()

    # ---- 4. the pass: delivery, once, quiet once rewritten
    clear_state()
    live = build(asking(9083, OPEN), asking(9040, YESNO), asking(9041, ask("which layout the item page uses", "Narrow"), opts("Wide", "Narrow", rec="Narrow")))
    r1 = AR.filing_pass(now=now, items=live, anchors={}, env=env())
    msg = [(to, t) for to, t, _f in sent if "ask-options" in t]
    check("4 the pass finds the one old ask, sends it once, to the project's builder, unmarked (the ask's wording is its writer's to fix: it asks nothing of the owner), with the fix line",
          r1["findings"] == 1 and r1["fresh"] == 1 and len(msg) == 1 and msg[0][0] == "alpha-builder" and "board" "#9083" in msg[0][1] and "[for Oliver]" not in msg[0][1]
          and "rewrite the ask with options" in msg[0][1] and "board" "#9040" not in msg[0][1] and "board" "#9041" not in msg[0][1], (r1, sent))
    sent.clear()
    r2 = AR.filing_pass(now=now + 600, items=live, anchors={}, env=env())
    check("4 a second pass sends nothing while the item is unwritten", r2["fresh"] == 0 and r2["repeats"] == 1 and not sent, (r2, sent))
    rec = json.loads((T / "state/audit/filing.json").read_text())
    check("4 …and the record keeps the finding with its send stamp", [f["category"] for f in rec["findings"]] == ["ask-options"] and rec["findings"][0].get("sent"), rec["findings"])
    written = dict(live); written["a9083"] = {**live["a9083"], "updated": now + 1200, "written_at": now + 1200}      # written, ask unchanged
    sent.clear()
    r3 = AR.filing_pass(now=now + 1800, items=written, anchors={}, env=env())
    check("4 a write that leaves the ask as it was sends the finding again", r3["fresh"] == 1 and any("board" "#9083" in t for _to, t, _f in sent), (r3, sent))
    rewritten = dict(live); rewritten["a9083"] = asking(9083, ask("which layout the item page uses", "Narrow, the one that fits a phone"), opts("Wide", "Narrow", rec="Narrow"), wrote=now + 2400)[1]
    sent.clear()
    r4 = AR.filing_pass(now=now + 3000, items=rewritten, anchors={}, env=env())
    rec = json.loads((T / "state/audit/filing.json").read_text())
    check("4 once the ask is rewritten with options the pass is quiet: no finding, no message, nothing on the record", r4["findings"] == 0 and r4["fresh"] == 0 and not sent and rec["findings"] == [], (r4, sent, rec["findings"]))
    sent.clear(); rd = AR.filing_pass(now=now + 4000, items=live, anchors={}, env=env(), dry=True)
    check("4 a dry run lists the finding and sends nothing", rd["dry"] is True and [f["category"] for f in rd["detail"]] == ["ask-options"] and not sent, (rd, sent))

    if fails:
        print(f"\n{len(fails)} of {len(ran)} checks failed"); sys.exit(1)
    print(f"ok: ask options audit scenario, {len(ran)} checks")


def part_page_note():
    # was tests/ask_page_note_scenario.py
    """Scenario test for the ask-page-note notice (stackshot/service/ask_page_note.py; the line create and update replies end with) — fixture data, no live store, no network.

Covers: one `notice:` line (the ask rests on nothing to open, and what to link; never a refusal) when an open needs=decision item holds an ask with no link and no canvas names it; none when a canvas names the item, when the ask holds a link (a
document, an artifact), when the item needs no decision, holds no ask or is closed; none when the canvas store has no folder; a damaged record never fails the call.

    tests/run-suite ask_fields        -> exit 0 / 1"""
    import json, os, pathlib, re, sys, time

    SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
    import _scratch, _instance
    sys.path.insert(0, STACK)
    tmp = _scratch.mkdtemp(prefix="deccanvas-"); T = pathlib.Path(tmp)
    BOARD = "https://board.example.org"

    toml = _instance.apply(_instance.base_toml())
    toml = toml.replace('session_links = "~/.local/state/salamander/fleet"', 'session_links = ""', 1); assert 'session_links = ""' in toml
    for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"),
                     ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"), ("project_touch", f"{tmp}/touch"), ("rules", f"{tmp}/RULES.md"), ("timezone", "Asia/Dubai")):
        toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
    toml = _instance.set_person(toml)
    for pat, rep in ((r'(?m)^board_url = "[^"]*"', f'board_url = "{BOARD}"'), (r'(?m)^base_url = "[^"]*"', f'base_url = "{BOARD}"')):
        toml, n = re.subn(pat, rep, toml); assert n == 1, pat
    (T / "stackshot.toml").write_text(toml, encoding="utf-8")
    os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off", STACKSHOT_FLEET_DIR=f"{tmp}/fleet"); os.environ.pop("STACKSHOT_URL", None)
    for d in ("store/g", "fleet/a", "state", "brain/projects", "secrets"): (T / d).mkdir(parents=True)
    OWNER = "00000000-0000-4000-8000-000000000001"
    now = time.time()
    (T / "store/projects.json").write_text(json.dumps({"pages": {}}))
    ASK = "Decide: whether to approve the schema · Recommend: Approve · Stakes: a week · By: no date"
    ITEMS = {7: (["decision"], ASK, "open"), 8: (["decision"], ASK + " [doc](https://docs.example.org/d/1)", "open"), 9: ([], "", "open"),
             10: (["decision"], ASK, "closed"), 11: (["decision"], "", "open")}
    for n, (needs, ask, status) in ITEMS.items():
        (T / f"store/g/{n}.json").write_text(json.dumps({"id": str(n), "subject": f"[home] item {n}", "description": "A thing. It lives here.", "status": status, "updated": now, "state_updated": now,
                                                        "metadata": {"owner": OWNER, "project": "projects/alpha", "needs": needs, **({"ask": ask} if ask else {})}}))

    from stackshot.core import config as _cfg
    from stackshot.service import canvas as _canvas, ask_page_note as _dc
    from stackshot.web.tools import canvas as TOOL

    FAILS = []


    def check(name, ok, detail=""):
        print(("ok    " if ok else "FAIL  ") + name + ("" if ok else f"  :: {str(detail)[:500]}"), flush=True)
        if not ok:
            FAILS.append(name)


    def has(out):
        return out.startswith("\nnotice: ") and "rests on nothing to open" in out and "links this item in its opening part" in out and out.count("\n") == 1


    _cfg.CFG.setdefault("canvas", {})["write"] = True
    STORE = T / "state/canvas"
    check("no store folder: no canvas can name it, so the notice, and no failure", has(_dc.note("g7")), _dc.note("g7"))
    STORE.mkdir(parents=True)
    check("decision, ask without a link, no canvas: the notice", has(_dc.note("g7")), _dc.note("g7"))
    check("the notice reads from a passed item too", has(_dc.note("g7", json.loads((T / "store/g/7.json").read_text()))))
    check("ask holds a link: none", _dc.note("g8") == "")
    check("not a decision: none", _dc.note("g9") == "")
    check("closed: none", _dc.note("g10") == "")
    check("decision with no ask: none", _dc.note("g11") == "")
    for n, extra in ((12, {"draft": "The text to paste."}), (13, {"links": [{"label": "notes", "url": "https://docs.example.org/n"}]})):
        (T / f"store/g/{n}.json").write_text(json.dumps({"id": str(n), "subject": f"[home] item {n}", "description": "A thing.", "status": "open", "updated": now, "state_updated": now,
                                                        "metadata": {"owner": OWNER, "project": "projects/alpha", "needs": ["decision"], "ask": ASK, **extra}}))
    check("a draft on the item: none", _dc.note("g12") == "", _dc.note("g12"))
    check("reference links on the item: none", _dc.note("g13") == "", _dc.note("g13"))
    TOOL.stackshot_canvas(action="add", page=f'<html><body><a href="{BOARD}/items/7">item 7</a><p>page</p></body></html>', sender="my-x")
    check("a canvas names the item: none", _dc.note("g7") == "" and _canvas.for_item("g7") != [], _dc.note("g7"))
    (STORE / "1" / "canvas.json").write_text("{damaged")
    try:
        _dc.note("g7"); check("a damaged record never fails the call", True)
    except Exception as e:      # noqa: BLE001
        check("a damaged record never fails the call", False, repr(e))
    print(f"\n{len(FAILS)} failed")
    sys.exit(1 if FAILS else 0)


def part_stale_fields():
    # was tests/ask_stale_fields_scenario.py
    """Scenario test for an item on the owner's move that stays there under a question that changed (service/asks.py `_ask_moved`, `_ask_after_write`; model/ask_leaves.py `fields_changed`, `stamp`,
`stale_fields`; audit/audit_checks.py `check_ask_edited`). Fixture data, direct calls to the update tool, no live store, no network, no model call.

An item standing on his move (needs decision, an ask written) comes off it in the same call that changes its draft, options or ask, or that a session the item names takes over and marks in progress,
unless the same call writes a fresh ask. The take-down is the author's-word path (`_ask_leave`): the ask and options go, decision leaves needs, the item goes back to the writer with its name in needs.

  1  a draft change takes it down (with the line that says what and why); an options change; an ask change that arrives without the ask parameter (the first line of next, for a client with no ask parameter)
  2  a fresh ask in the same call keeps it, beside a changed draft and beside changed options, and the reply says so in one line; an ask passed with the same text is no fresh ask
  3  a change of description, next or a work status that is not in progress keeps it; a session that the item does not name changes nothing on it by taking part; an item that is not on his move is not touched
  4  a take-over: the named session marks its step in progress → down; an unrelated session's note → stays; a fresh ask in the same call → stays; another work state → stays
  5  the stamp: a save that changes the draft or options under the same ask keeps `fields_at` after the ask's `at`; a new ask makes a new record without it
  6  the audit: a stored item on his move with `fields_at` after `at` is found (category ask-edited, to the mover's route); a fresh one, one with no record, a watcher's ask, an item off his move are not

    tests/run-suite ask_fields        → exit 0 / 1"""
    import json, logging, os, pathlib, re, sys, time

    SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
    import _scratch, _instance
    sys.path.insert(0, STACK)
    tmp = _scratch.mkdtemp(prefix="askstale-"); T = pathlib.Path(tmp)
    BOARD = "https://board.example.org"

    toml = _instance.apply(pathlib.Path(STACK, "stackshot.example.toml").read_text(encoding="utf-8"))
    toml = toml.replace('session_links = "~/.local/state/salamander/fleet"', 'session_links = ""', 1); assert 'session_links = ""' in toml
    for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"),
                     ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"), ("project_touch", f"{tmp}/touch"), ("rules", f"{tmp}/RULES.md"), ("timezone", "Asia/Dubai")):
        toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
    toml = _instance.set_person(toml)
    for pat, rep in ((r'(?m)^prefixes = .*$', 'prefixes = ["[work] ", "[home] "]'), (r'(?m)^board_url = "[^"]*"', f'board_url = "{BOARD}"'), (r'(?m)^base_url = "[^"]*"', f'base_url = "{BOARD}"')):
        toml, n = re.subn(pat, rep, toml); assert n == 1, pat
    (T / "stackshot.toml").write_text(toml, encoding="utf-8")
    (T / "RULES.md").write_text("# rules\n\n" + "- a rule the connector serves, long enough to count as a rulebook.\n" * 20, encoding="utf-8")
    (T / "home/.claude/sessions").mkdir(parents=True)
    os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off", HOME=str(T / "home"), STACKSHOT_FLEET_DIR=f"{tmp}/fleet"); os.environ.pop("STACKSHOT_URL", None)
    for d in ("store/a", "store/g", "fleet/a", "state", "brain/projects", "secrets"): (T / d).mkdir(parents=True)
    OWNER_S = "00000000-0000-4000-8000-000000000001"
    AGENT = "00000000-0000-4000-8000-000000000002"
    OTHER = "00000000-0000-4000-8000-000000000003"
    now = time.time()
    (T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "testbox", "claude": "1.0.0"}))
    (T / "fleet/a/sessions.json").write_text(json.dumps({OWNER_S: {"name": "home-here", "machine": "a", "seen": now}, AGENT: {"name": "home-agent", "machine": "a", "seen": now},
                                                         OTHER: {"name": "home-other", "machine": "a", "seen": now}}))
    (T / "store/projects.json").write_text(json.dumps({"pages": {"projects/alpha": {"title": "Alpha", "name": "Alpha", "org": "home", "tags": [], "type": "project",
                                                                                    "session": "home-other", "agents": {"home-here": "builds it", "home-agent": "builds it too"},
                                                                                    "back_agents": {"home-here": "builds it", "home-agent": "builds it too"}, "status": "active", "board": [], "board_open": 0}}}))
    DESC = "- Goal: A thing\n- It lives here\n- Finished when it works"
    ASK = "Decide: whether to ship the export · Recommend: Ship · Stakes: none either way · By: no date"
    ASK2 = "Decide: whether to ship the report · Recommend: Ship · Stakes: none either way · By: no date"
    OPTS = [{"label": "Ship", "line": "Ship it now as it is", "recommended": True}, {"label": "Wait", "line": "Wait for the next release", "recommended": False}]
    OPTS2 = [{"label": "Ship", "line": "Ship it now with the change", "recommended": True}, {"label": "Wait", "line": "Wait for the next release", "recommended": False}]
    DRAFT = "Hello, here is the text to send."
    DRAFT2 = "Hello again, here is the changed text to send."
    IDS = list(range(1, 40))
    for i in IDS:
        (T / f"store/a/{i}.json").write_text(json.dumps({"id": str(i), "subject": f"[home] item a{i}", "description": DESC, "status": "open", "updated": now - 3600, "state_updated": now - 3600, "confirmed": now - 3600,
                                                        "metadata": {"project": "projects/alpha", "next": "home-agent: the next step", "mover": "home-agent"}}))
    (T / "store/next-id").write_text("90"); (T / "store/anchors.json").write_text("{}")
    (T / "brain/projects/alpha.md").write_text("---\ntitle: Alpha\n---\n\n# Alpha\n")
    import subprocess
    git = lambda *a: subprocess.run(["git", "-C", f"{tmp}/store", "-c", "user.name=t", "-c", "user.email=t@example.invalid", *a], check=True, capture_output=True)
    git("init", "-q"); git("add", "-A"); git("commit", "-q", "-m", "fixture")
    logging.disable(logging.INFO)
    fails = []; ran = []
    def check(name, cond, got=None):
        ran.append(name)
        if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:900]}" if got is not None else ""))
    def rd(i, L="a"): return json.loads((T / f"store/{L}/{i}.json").read_text())

    from stackshot.service import gates; from stackshot.web import server; from stackshot.web.tools import anchors as _wt_anchors; from stackshot.web.tools import route as _wt_route; from stackshot.web.tools import update as _wt_update
    from stackshot.model import ask_leaves as AL; from stackshot.model import needs as _model_needs
    from stackshot.service import telling
    from stackshot.web import publish as _web_publish
    from stackshot.web import page_debts as _web_page_debts
    from stackshot.audit import audit_checks as AC; from stackshot.audit import audit_run as AR
    _web_publish._publish = _wt_anchors._publish = _wt_route._publish = lambda: None
    _web_page_debts._owing_note = lambda debtor: ""
    told = []
    telling.tell_woken = lambda gid, owner, note, tag="wake": told.append((gid, owner, note, tag))
    upd = lambda i, sender="home-agent", **kw: _wt_update.stackshot_update(i, **{"sender": sender, **kw})
    meta = lambda i: rd(i)["metadata"]
    stood = lambda i: bool(meta(i).get("ask")) and "decision" in _model_needs._needs_kinds(meta(i))
    history = lambda i: [str(x.get("text") if isinstance(x, dict) else x) for x in (meta(i).get("stall") or {}).get("log", [])]


    def ask_item(i, draft=True, then="home-agent"):
        """Item a{i} on his move: its ask, options and (when `draft`) its draft written by home-agent."""
        r = upd(f"a{i}", ask=ASK, needs=["decision"], options=OPTS, **({"draft": DRAFT} if draft else {}))
        assert stood(i), (i, r)
        return r


    # ---- 1. a change of the draft, the options or the ask (with no ask parameter) takes it down in the same call
    ask_item(1)
    r = upd("a1", draft=DRAFT2)
    check("1 a draft change takes the item off his move in the same call", not stood(1) and "decision" not in _model_needs._needs_kinds(meta(1)), (r, meta(1)))
    check("1 …the reply says in one line what came down and why", "took the ask off" in r and "changed its draft" in r and r.count("took the ask off") == 1, r)
    check("1 …the item is back with the writer by name (needs and mover), the ask and options are gone, kept in ask_left for a late answer",
          ("home-agent" in [str(x) for x in _model_needs._needs_of(meta(1))] or meta(1).get("mover") == "home-agent")
          and not meta(1).get("ask") and not meta(1).get("options") and isinstance(meta(1).get("ask_left"), dict) and meta(1)["ask_left"].get("how") == "moved", meta(1))
    check("1 …History says what came down", any("taken off" in h and "changed its draft" in h for h in history(1)), history(1))
    check("1 …and the writer was not told twice (the writer is the sender)", not [t for t in told if t[0] == "a1"], told)

    ask_item(2)
    r = upd("a2", options=OPTS2)
    check("1 an options change takes it down, naming the options", not stood(2) and "changed its options" in r, (r, meta(2)))

    ask_item(3, draft=False)
    r = upd("a3", clear_next=True, next=ASK2)     # a client with no ask parameter writes the ask as the first line of next: the ask changes with no ask parameter
    check("1 an ask that changes without the ask parameter (the first line of next) takes it down", not stood(3) and "changed its ask" in r, (r, meta(3)))

    ask_item(4)
    r = upd("a4", clear_draft=True)
    check("1 clearing the draft is a draft change too", not stood(4) and "changed its draft" in r, (r, meta(4)))

    # ---- 2. a fresh ask in the same call keeps it
    ask_item(5)
    r = upd("a5", ask=ASK2, options=OPTS2, draft=DRAFT2)
    check("2 a fresh ask beside a changed draft and options keeps it on his move", stood(5) and meta(5)["ask"] == ASK2 and meta(5)["draft"] == DRAFT2, (r, meta(5)))
    check("2 …and the reply says in one line that it stayed", "stays on" in r and "fresh ask" in r and "took the ask off" not in r, r)
    check("2 …the new ask has its own record, with no stale field time", meta(5)["ask_rec"]["text"] == ASK2 and "fields_at" not in meta(5)["ask_rec"], meta(5).get("ask_rec"))

    ask_item(6)
    r = upd("a6", ask=ASK, draft=DRAFT2)
    check("2 the same ask text sent again beside a changed draft is the question asked again: it stays, its record is re-dated", stood(6) and meta(6)["draft"] == DRAFT2 and "took the ask off" not in r and "stays on" in r
          and AL.stale_fields(meta(6)) is None, (r, meta(6)))
    ask_item(39)
    r = upd("a39", draft=DRAFT2)
    check("2 a changed draft written with no ask takes it down", not stood(39) and "changed its draft" in r, (r, meta(39)))

    ask_item(7)
    r = upd("a7", ask=ASK2)
    check("2 a plain re-ask (new ask text, nothing else changed) stays and says nothing about it", stood(7) and meta(7)["ask"] == ASK2 and "stays on" not in r and "took the ask off" not in r, r)

    # ---- 3. other fields keep it; a session that is not named; an item that is not on his move
    ask_item(8)
    r = upd("a8", description=DESC + "\n- one more fact")
    check("3 a description change keeps it on his move", stood(8) and "took the ask off" not in r, (r, meta(8)))
    r = upd("a8", next="home-agent: a new next line")
    check("3 a change of next keeps it", stood(8) and "took the ask off" not in r, r)
    r = upd("a8", work={"text": "writing the report", "state": "defined"})
    check("3 a work status that is not in progress keeps it", stood(8) and "took the ask off" not in r, (r, meta(8)))
    r = upd("a8", sender="home-other", description=DESC + "\n- one more fact\n- and another")
    check("3 a session the item does not name, writing a note, leaves it", stood(8) and "took the ask off" not in r, (r, meta(8)))

    upd("a9", next="home-agent: just a step")       # an item on no one's decision: the rule has nothing to take down
    r = upd("a9", draft=DRAFT2)
    check("3 an item that is not on his move is not touched", "took the ask off" not in r and not meta(9).get("ask_left"), (r, meta(9)))

    # ---- 4. a take-over
    ask_item(10)
    r = upd("a10", work={"text": "building it", "state": "in progress"})
    check("4 the session the item names marks its step in progress: it comes off his move in the same call", not stood(10) and "took the ask off" in r and "in progress" in r, (r, meta(10)))
    check("4 …History says who took it over", any("taken off" in h and "in progress" in h for h in history(10)), history(10))

    ask_item(11)
    r = upd("a11", sender="home-other", next="home-other: a note about it")
    check("4 an unrelated session's note leaves it on his move", stood(11) and "took the ask off" not in r, (r, meta(11)))
    try:
        r = upd("a11", sender="home-other", work={"text": "poking at it", "state": "in progress"})
    except Exception as e:      # noqa: BLE001  (the write may be refused for a session the item does not name; either way the ask stands)
        r = f"refused: {e}"
    check("4 …nor does an unrelated session's in-progress mark", stood(11) and "took the ask off" not in r, (r, meta(11)))

    ask_item(12)
    r = upd("a12", work={"text": "building it", "state": "in progress"}, ask=ASK2, options=OPTS2)
    check("4 a take-over with a fresh ask in the same call keeps it", stood(12) and meta(12)["ask"] == ASK2 and "took the ask off" not in r and "stays on" in r, (r, meta(12)))

    ask_item(13)
    r = upd("a13", work={"text": "building it", "state": "in progress"}, ask=ASK)
    check("4 the same ask text with the take-over is no fresh ask: down", not stood(13) and "took the ask off" in r, (r, meta(13)))

    # ---- 5. the stamp
    ask_item(14)
    rec0 = dict(meta(14)["ask_rec"])
    check("5 an ask written with its draft has a record with no field time", rec0.get("at") and "fields_at" not in rec0, rec0)
    m0 = {"ask": ASK, "options": OPTS, "draft": DRAFT}; m1 = {"ask": ASK, "options": OPTS2, "draft": DRAFT}; m2 = {"ask": ASK, "options": OPTS, "draft": DRAFT + "  "}
    check("5 fields_changed reads the draft (white space aside) and the options", AL.fields_changed(m1, m0) == ["options"] and AL.fields_changed(m2, m0) == [] and AL.fields_changed({**m0, "draft": "x"}, m0) == ["draft"], None)
    mm = {"ask": ASK, "options": OPTS2, "draft": DRAFT, AL.REC: {"by": "home-agent", "at": 100.0, "text": ASK}}
    AL.stamp(mm, m0, "home-agent", 250.0)
    check("5 stamp keeps the later time beside the ask's own when only the fields changed", mm[AL.REC] == {"by": "home-agent", "at": 100.0, "text": ASK, "fields_at": 250.0, "moved_at": 250.0} and AL.stale_fields(mm) == (100.0, 250.0), mm)
    mn = {"ask": ASK2, "options": OPTS2, "draft": DRAFT, AL.REC: {"by": "home-agent", "at": 100.0, "text": ASK, "fields_at": 250.0}}
    AL.stamp(mn, m0, "home-agent", 300.0)
    check("5 a new ask is a new record: its own time, no field time", mn[AL.REC]["at"] == 300.0 and "fields_at" not in mn[AL.REC] and AL.stale_fields(mn) is None, mn)

    # ---- 5b. links-only add: the stale-page time is stamped, the ask-edited time is not moved
    def stamped(before, after, rec, t):
        m = {**after, AL.REC: dict(rec)}
        AL.stamp(m, before, "home-agent", t)
        return m
    R0 = {"by": "home-agent", "at": 100.0, "text": ASK}
    LK = [{"label": "Mockup", "url": "https://example.com/a"}]; LK2 = [{"label": "Other", "url": "https://example.com/b"}]
    ms = stamped(m0, {**m0, "links": LK}, R0, 250.0)
    check("5b a links-only add (no links before) stamps fields_at for the stale-page audit but leaves the ask-edited time at the ask's own", ms[AL.REC]["fields_at"] == 250.0 and ms[AL.REC]["moved_at"] == 100.0 and AL.stale_fields(ms) is None, ms[AL.REC])
    check("5b links replaced / removed, a changed draft or options move it", all(AL.stale_fields(stamped(b, a, R0, 250.0)) == (100.0, 250.0) for b, a in (({**m0, "links": LK}, {**m0, "links": LK2}), ({**m0, "links": LK}, m0), (m0, {**m0, "draft": "x"}), (m0, m1))), None)
    check("5b a later links-only add keeps an earlier move", AL.stale_fields(stamped(m0, {**m0, "links": LK}, {**R0, "fields_at": 200.0, "moved_at": 200.0}, 250.0)) == (100.0, 200.0), None)
    check("5b a record saved before moved_at (fields_at only) still counts, and a later links-only add keeps that time",
          AL.stale_fields({**m0, AL.REC: {**R0, "fields_at": 200.0}}) == (100.0, 200.0) and AL.stale_fields(stamped(m0, {**m0, "links": LK}, {**R0, "fields_at": 200.0}, 250.0)) == (100.0, 200.0), None)

    # ---- 6. the audit
    H = 3600
    OWNER_N = "Oliver"
    def stored(i, status="open", at=None, fields_at=None, moved_at=None, rec=True, ask=ASK, needs=("decision",), **kw):
        at = now - 5 * H if at is None else at
        m = {"owner": OWNER_S, "project": "projects/alpha", "state": "your-call", "needs": list(needs), "mover": OWNER_N, "ask": ask, "options": OPTS, "next": "Oliver: decide", **kw}
        if rec:
            m[AL.REC] = {"by": "home-agent", "at": at, "text": ask, **({"fields_at": fields_at} if fields_at is not None else {}), **({"moved_at": moved_at} if moved_at is not None else {})}
        d = {"id": str(i), "subject": f"[home] item a{i}", "description": DESC, "status": status, "updated": now - H, "state_updated": now - H, "confirmed": now - H,
             "written_at": now - H, "written_by": "home-agent", "metadata": m}
        return f"a{i}", d
    ROLES = {"home-agent": {"role": "background"}, "alpha-main": {"role": "front"}, "alpha-builder": {"role": "background"}}
    sent = []
    def env():
        return AR.Env(roles=ROLES, fallback=lambda p: "alpha-main", builder=lambda p: "alpha-builder", page_of=lambda p: ("", None), deliver=lambda to, text, fyi=False: (sent.append((to, text, fyi)), (True, "[200] ok"))[1],
                      sessions=lambda: None, pages=lambda run, deadline: {"enabled": False, "mode": "", "counts": {}})
    def found(*pairs):
        fs, _flags = AC.filing_findings(dict(pairs), {}, now, env())
        return {f["id"]: f for f in fs if f["category"] == "ask-edited"}

    got = found(stored(1, fields_at=now - 2 * H))
    f = got.get("board" + chr(35) + "1")
    check("6 an item on his move whose draft or options changed after the ask is found", bool(f), got)
    check("6 …it has the audit's shape: project, mover, source code, the category's fix, and no mark for him",
          bool(f) and f["project"] == "projects/alpha" and f["mover"] == OWNER_N and f["source"] == "code" and f["fix"] == AC.FIX["ask-edited"] and not AC.needs_person("ask-edited"), f)
    check("6 …the detail names both times", bool(f) and "was written" in f["detail"] and "were changed" in f["detail"], f)
    check("6 the category is one the filing pass raises, classed and listed", "ask-edited" in AC.CHECKS_FILING and "ask-edited" in AC.NO_PERSON_NEED
          and any(a[0] == "ask-edited" for g in __import__("stackshot.audit.audit_overview", fromlist=["x"]).GROUPS for a in g["audits"]), None)
    check("6 a fresh one (no field time) is not found", not found(stored(2)), None)
    only_links = stored(9, fields_at=now - 2 * H, moved_at=now - 5 * H)
    check("6 …nor one whose only change was links added to an ask that had none (fields_at set, moved_at not after the ask)", not found(only_links), None)
    check("6 …but one whose moved_at is after the ask's own is found", bool(found(stored(10, fields_at=now - 2 * H, moved_at=now - 2 * H))), None)
    check("6 …nor one whose field time is not after the ask's own", not found(stored(3, fields_at=now - 5 * H)) and not found(stored(4, fields_at=now - 6 * H)), None)
    check("6 …nor one with no record (an ask stored before the record)", not found(stored(5, rec=False)), None)
    check("6 …nor one off his move (no decision need)", not found(stored(6, fields_at=now - 2 * H, needs=())), None)
    check("6 …nor a closed item", not found(stored(7, status="completed", fields_at=now - 2 * H)), None)
    check("6 …nor a record that belongs to another ask text", not found(stored(8, rec=False, ask=ASK2, **{AL.REC: {"by": "home-agent", "at": now - 5 * H, "text": ASK, "fields_at": now - 2 * H}})), None)

    import _docs
    readme = _docs.page("asks-and-answers"); audit_doc = _docs.page("audit")
    check("the docs carry the rule and the audit check", "A question that changed leaves his move in the same call" in readme and "`ask-edited`" in readme and "ask-edited check" in audit_doc, None)

    print(f"{len(ran) - len(fails)}/{len(ran)} checks passed")
    sys.exit(1 if fails else 0)


_parts.main(__file__, "ask_fields", [("only_decision", part_only_decision, []), ("options_audit", part_options_audit, []), ("page_note", part_page_note, []), ("stale_fields", part_stale_fields, [])])
