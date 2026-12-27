"""What an agent said: acted, vouched, answered on the board, left unverified in the log, and the waits it names.

Each part below was a suite of its own; tests/_parts.py runs each in a child process of its own (a fresh interpreter, scratch folder and config), so no part sees another's state.

    tests/run-suite said_lines  -> exit 0 / 1"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _parts, _env


def part_acted():
    # was tests/said_acted_scenario.py
    """Scenario test for said entries of kind acted (said.py, gates.gate_said, tools/next_report.py N4) — fixture data, no live store, no network, no server socket
(the server module is imported and called in-process, on a temporary config; the transcripts are fixture files in a temporary directory, never the host's).

A message the owner sends while a session is working (a reply he got elsewhere, pasted in) is recorded in the transcript as an attachment entry of type
queued_command, attachment.origin.kind human, chained after a tool result (or a meta user entry) inside the session's turn, not as a typed message.
Covers: the said gate refuses that entry as his words (and the refusal says how to cite it as acted); {kind: acted} accepts it wherever it sits (after a
tool result, after a meta entry), checked and stored as Done-by with kind acted, the quote read from attachment.prompt only and compared whitespace aside;
it refuses a queued_command of peer origin, one of task-notification origin, one with no origin, a hook_additional_context right after an owner prompt, a
hook_additional_context in the session's turn followed by the owner's next prompt (no entry counts by its position), an entry that is not in the
transcript, his typed message, a quote the prompt does not hold (even when another field of the attachment holds it); an acted entry with a words tag is
refused; an unreadable transcript stores it unchecked. A queued_command of human origin whose text a tool typed in (the marker, a configured prefix or phrase) is refused
with the injected code, as his typed words are. The check streams the transcript (a large file is never held in memory). An acted entry never counts as his words or decision
(owner_words_by, the server's cap words and close words). N4 stays quiet on his ticked step backed by a checked acted entry at or before the mark and within 24 hours before it,
and still flags one with no evidence, an acted entry after the mark, one longer than 24 hours before it, or an unchecked one.

    tests/run-suite said_lines        → exit 0 / 1"""
    import json, logging, os, pathlib, re, sys, time, tracemalloc
    SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
    import _scratch, _instance
    tmp = _scratch.mkdtemp(prefix="saidacted-"); T = pathlib.Path(tmp)
    MARK = "<!-- fleet -->"
    toml = _instance.apply(_instance.base_toml())
    for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"), ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"),
                     ("project_touch", f"{tmp}/touch"), ("rules", f"{tmp}/RULES.md"), ("timezone", "Asia/Dubai")):
        toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
    toml = _instance.set_person(toml)
    toml, n = re.subn(r'(?m)^transcripts = .*$', f'transcripts = ["{tmp}/transcripts"]', toml); assert n == 1      # never the host's transcripts
    toml, n = re.subn(r'(?m)^injected_marker = ""', f'injected_marker = "{MARK}"', toml); assert n == 1
    (T / "stackshot.toml").write_text(toml, encoding="utf-8")
    (T / "RULES.md").write_text("# rules\n\n" + "- a rule the connector serves, long enough to count as a rulebook.\n" * 20, encoding="utf-8")
    os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off", STACKSHOT_FLEET_DIR=f"{tmp}/fleet"); os.environ.pop("STACKSHOT_URL", None)
    os.environ.pop("CLAUDE_CODE_SESSION_ID", None)
    for d in ("store/a", "fleet/a", "state/anchor-hub", "brain/projects", "transcripts/-home-x"): (T / d).mkdir(parents=True)
    sys.path.insert(0, STACK); sys.path.insert(0, os.path.join(STACK, "tools")); logging.disable(logging.INFO)
    from stackshot.service import gates; from stackshot.web import server; from stackshot.service import owner_words as _owner_words; from stackshot.model import said; from stackshot.tools import next_report as NR

    fails = []; ran = []
    def check(name, cond, got=None):
        ran.append(name)
        if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:900]}" if got is not None else ""))

    def uid(n): return f"00000000-0000-4000-8000-{n:012d}"
    SESS, AWAY, BIG = uid(1), uid(2), uid(4)          # a session whose transcript is on this box, one whose is not, and one with a large transcript
    PASTE = "Thanks for writing in. Your refund of 12 dollars was sent today."
    TS = lambda n: f"2026-11-01T01:{n:02d}:00Z"
    def u(n, text, kind="human", parent=None, **kw): return {"type": "user", "uuid": uid(n), "parentUuid": parent and uid(parent), "origin": {"kind": kind}, "message": {"role": "user", "content": text}, "timestamp": TS(n), **kw}
    def tool_result(n, parent): return {"type": "user", "uuid": uid(n), "parentUuid": uid(parent), "toolUseResult": {"stdout": "ok"}, "message": {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "t1", "content": "ok"}]}, "timestamp": TS(n)}
    def meta(n, parent): return {"type": "user", "uuid": uid(n), "parentUuid": uid(parent), "isMeta": True, "message": {"role": "user", "content": "context the CLI added"}, "timestamp": TS(n)}
    def queued(n, parent, origin="human", text=PASTE, **extra):
        a = {"type": "queued_command", "prompt": text, "commandMode": "prompt", **extra}
        if origin is not None: a["origin"] = {"kind": origin}
        return {"type": "attachment", "uuid": uid(n), "parentUuid": uid(parent), "attachment": a, "timestamp": TS(n)}
    def hook(n, parent, text=PASTE): return {"type": "attachment", "uuid": uid(n), "parentUuid": uid(parent), "attachment": {"type": "hook_additional_context", "content": [text], "hookName": "UserPromptSubmit"}, "timestamp": TS(n)}
    def asst(n, parent, text="I will tick the step."): return {"type": "assistant", "uuid": uid(n), "parentUuid": uid(parent), "message": {"role": "assistant", "content": [{"type": "text", "text": text}]}, "timestamp": TS(n)}
    rows = [
        u(10, "chase the refund in the support chat"), asst(11, 10), tool_result(12, 11),
        queued(13, 12),                                                           # his message sent while the session worked: after a tool result, in the session's turn
        queued(14, 13, origin="peer"), queued(15, 14, origin="task-notification"), queued(16, 15, origin=None),
        asst(17, 16), meta(18, 17), queued(19, 18, text="second note: " + PASTE),   # his message after a meta user entry
        u(20, "here is what the support bot said", parent=19), hook(21, 20),     # hook context right after an owner prompt
        asst(22, 21), hook(23, 22), u(24, "and this is my next prompt", parent=23),   # hook context in the session's turn, then his next prompt
        queued(25, 24, text="nothing about money", note=PASTE),                  # his queued message; the quote sits in another field only
        queued(26, 25, text=MARK + " " + PASTE),                                  # human origin, but the text starts with the marker a fleet tool types
        queued(27, 26, text="relay text " + PASTE),                               # human origin; refused only through a configured prefix or phrase
    ]
    (T / "transcripts/-home-x" / f"{SESS}.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")

    def gate(*specs, sess=SESS):
        try: return gates.gate_said(list(specs), sess, "home-agent"), ""
        except Exception as e: return None, str(e)
    words = lambda msg, quote="refund of 12 dollars": {"tag": "Acked-by", "quote": quote, "msg": uid(msg)}
    acted = lambda msg, quote="refund of 12 dollars", **kw: {"kind": "acted", "quote": quote, "msg": uid(msg), **kw}

    # ---- the said gate
    got, why = gate(words(13))
    check("a queued message of his is refused as his words, and the refusal says to cite it with kind: acted", got is None and "Refused" in why and "attachment entry" in why and "kind: acted" in why, why)
    got, why = gate(acted(13))
    check("a human queued_command after a tool result is accepted as acted: checked, tag Done-by, kind acted, the entry's time",
          got and got[0]["checked"] and got[0]["tag"] == "Done-by" and got[0]["kind"] == "acted" and got[0]["ts"] == said.entry_ts(queued(13, 12)) and got[0]["session"] == SESS, (got, why))
    check("the reply line says it is proof he did a step, not his words", "kind acted" in _owner_words._said_note(got or []) and "not his words" in _owner_words._said_note(got or []), _owner_words._said_note(got or []))
    got, why = gate(acted(19, quote="second note:   Thanks for\nwriting   in."))
    check("a human queued_command after a meta user entry is accepted too (and the quote is compared whitespace aside)", got and got[0]["checked"], (got, why))
    for n, how, frag in ((14, "a queued_command of peer origin", "origin is peer"), (15, "a queued_command of task-notification origin", "origin is task-notification"),
                         (16, "a queued_command with no origin", "no origin"),
                         (21, "a hook_additional_context right after an owner prompt", "hook_additional_context attachment"),
                         (23, "a hook_additional_context in the session's turn followed by the owner's next prompt", "hook_additional_context attachment")):
        got, why = gate(acted(n))
        check(f"{how} is refused as acted: not a message Oliver sent", got is None and "is not a message Oliver sent" in why and frag in why, why)
    got, why = gate(acted(25))
    check("the quote is read from attachment.prompt only: one held by another field of the attachment is refused", got is None and "quote is not in the queued message's prompt" in why, why)
    got, why = gate(acted(99))
    check("a forged citation (no entry with that uuid in the transcript) is refused", got is None and "no message" in why, why)
    got, why = gate(acted(10, quote="support chat"))
    check("his typed message cannot be cited as acted (it is cited as his words)", got is None and "not an attachment entry" in why, why)
    got, why = gate(acted(13, quote="refund of 99 dollars"))
    check("a quote the prompt does not hold is refused", got is None and "quote is not in the queued message's prompt" in why, why)
    got, why = gate(acted(13, tag="Acked-by"))
    check("an acted entry with a words tag is refused: it is never his words", got is None and "never his words" in why, why)
    got, why = gate(acted(26))
    check("a marker-prefixed queued message of human origin is refused as acted: text a tool typed into the pane", got is None and "typed into the pane" in why and MARK in why, why)
    check("…with the injected code from verify_acted", said.verify_acted(SESS, uid(26), "refund of 12 dollars", [str(T / "transcripts")], marker=MARK)["code"] == "injected")
    check("…and the same message passes verify_acted when no marker is configured", said.verify_acted(SESS, uid(26), "refund of 12 dollars", [str(T / "transcripts")])["code"] == "ok")
    check("a configured prefix refuses a queued message too", said.check_acted(queued(27, 26, text="relay text " + PASTE), "refund of 12 dollars", prefixes=("relay text",))[0] == "injected")
    check("a configured phrase refuses a queued message too", said.check_acted(queued(27, 26, text="relay text " + PASTE), "refund of 12 dollars", phrases=("relay text",))[0] == "injected")
    check("a message that merely quotes the marker further down is his", said.check_acted(queued(27, 26, text=PASTE + " " + MARK), "refund of 12 dollars", marker=MARK)[0] == "ok")
    got, why = gate(acted(13), sess=AWAY)
    check("a transcript this box cannot read stores the acted entry unchecked", got and not got[0]["checked"] and got[0]["kind"] == "acted", (got, why))
    tpath = T / "transcripts/-home-x" / f"{SESS}.jsonl"
    check("check_acted tests the one entry find_entry returns, and a missing entry is missing", [said.check_acted(said.find_entry(tpath, uid(n)), "refund of 12 dollars")[0] for n in (13, 14, 21, 99)]
          == ["ok", "not_human", "not_queued", "missing"])

    # ---- a large transcript is streamed, never read into memory: 40 MB of lines, the cited entry at the end, peak Python memory held under a fraction of the file
    big = T / "transcripts/-home-x" / f"{BIG}.jsonl"
    filler = json.dumps({"type": "assistant", "uuid": uid(900), "message": {"role": "assistant", "content": [{"type": "text", "text": "x" * 8000}]}}) + "\n"
    with open(big, "w", encoding="utf-8") as f:
        for _ in range(5000): f.write(filler)
        f.write(json.dumps(queued(28, 27)) + "\n")
    size_mb = big.stat().st_size / 1e6
    tracemalloc.start()
    r = said.verify_acted(BIG, uid(28), "refund of 12 dollars", [str(T / "transcripts")])
    peak_mb = tracemalloc.get_traced_memory()[1] / 1e6; tracemalloc.stop()
    check("a large transcript is checked (the entry at its end is found)", r["code"] == "ok" and r["checked"], r)
    check(f"…and not read into memory: a {size_mb:.0f} MB transcript peaks at {peak_mb:.1f} MB", size_mb > 35 and peak_mb < 5, (size_mb, peak_mb))
    big.unlink()

    # ---- an acted entry is never his words or his decision
    ACT_TS = said.entry_ts(queued(13, 12))
    acted_rec = {"tag": "Done-by", "kind": "acted", "quote": "refund of 12 dollars", "session": SESS, "msg": uid(13), "ts": ACT_TS, "checked": True, "by": "home-agent"}
    check("owner_words_by (N4's words) does not read an acted entry", NR.owner_words_by({"said": [acted_rec]}, "Oliver") == "")
    check("…even one stored with a words tag beside kind acted: entries_of reads it as Done-by, kind acted",
          said.entries_of({"said": [{**acted_rec, "tag": "Acked-by"}]})[0]["tag"] == "Done-by" and NR.owner_words_by({"said": [{**acted_rec, "tag": "Acked-by"}]}, "Oliver") == "")
    check("the server's decision words (a wake past the cap) are not satisfied by an acted entry", _owner_words._owner_words_on({"metadata": {}}, [{**acted_rec, "ts": time.time() - 60}], 30.0) == "")
    check("the server's close words are not satisfied by an acted entry", said._owner_words({"metadata": {"said": [acted_rec]}}) == "")

    # ---- N4
    DONE_AT = NR.PART1_LIVE + 1000
    def item(**meta):
        return {"id": "1", "status": "open", "subject": "[home] chase the refund", "metadata": {"owner": uid(3), "project": "projects/alpha", "needs": ["home-agent"], "next": "home-agent: close it out",
                "steps": [{"text": "Oliver: send the chase message in the support chat", "status": "done", "by": "home-agent", "at": DONE_AT},
                          {"text": "home-agent: close it out", "status": "open"}], **meta}}
    n4 = lambda it: [r for r, _ in NR.check_item(it) if r == "N4"]
    check("N4 is quiet on his ticked step backed by a checked acted entry at or before the mark", n4(item(said=[{**acted_rec, "ts": DONE_AT - 60}])) == [], NR.check_item(item(said=[{**acted_rec, "ts": DONE_AT - 60}])))
    check("N4 still flags his ticked step with no evidence", n4(item()) == ["N4"], NR.check_item(item()))
    check("N4 still flags it when the acted entry comes after the mark", n4(item(said=[{**acted_rec, "ts": DONE_AT + 60}])) == ["N4"])
    H = 3600.0
    check("N4 is quiet when the acted entry is a little under 24 hours before the mark", n4(item(said=[{**acted_rec, "ts": DONE_AT - 24 * H + 60}])) == [], NR.check_item(item(said=[{**acted_rec, "ts": DONE_AT - 24 * H + 60}])))
    check("N4 flags the step when the acted entry is more than 24 hours before the mark", n4(item(said=[{**acted_rec, "ts": DONE_AT - 24 * H - 60}])) == ["N4"])
    check("the window is a constant of 24 hours", NR.ACTED_WINDOW == 24 * H)
    check("N4 still flags it when the acted entry is unchecked", n4(item(said=[{**acted_rec, "ts": DONE_AT - 60, "checked": False}])) == ["N4"])

    print(("ok" if not fails else "FAILED") + f": said_acted scenario, {len(ran)} checks" + (f", {len(fails)} failed" if fails else "")); sys.stdout.flush(); os._exit(1 if fails else 0)


def part_board_answer():
    # was tests/said_board_answer_scenario.py
    """Scenario test for the second basis of a plain-text `said` (service/gates.py `board_said`, `_said_plain`, `gate_said(item=…)`, service/update.py) — fixture data, no live store, no network, no
server socket (the server module is imported and called in-process, on a temporary config; the transcripts are fixture files in a temporary directory, never the host's).

A short park needs the owner's recorded words. When his words are his own board answer on the item (his entry, recorded by the server), no transcript holds them (a lead's box cannot read one, and a front
agent's transcript has only a relay of them), so a plain `said` is also checked against his answers and comments on THAT item. Covers: a quote that is a run of his board answer is stored as a checked
Acked-by with the answer's own time, with no readable transcript and with one that does not hold the words; the whitespace of the quote does not matter; a GitHub comment of his counts with its comment id and
url only; the entry counts for the wake rules (`_owner_quote_on`) while the answer is within cap_days and not after; another member's comment, an agent's comment (via mcp), a mail tick, and a quote his
answers do not hold are all refused when the transcript is readable and stored unchecked (no words) when it is not, never as his words; an answer of another item is none; a transcript message that holds the
text is used as before (its uuid, its time); the structured form is unchanged; an update parks an item on his answer, refuses the same park on another member's comment, and stores the entry.

    tests/run-suite said_lines        → exit 0 / 1"""
    import json, logging, os, pathlib, re, sys, time
    SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
    import _scratch, _instance, _midnight
    tmp = _scratch.mkdtemp(prefix="saidboard-"); T = pathlib.Path(tmp)
    toml = _instance.apply(_instance.base_toml())
    toml = _instance.set_person(toml)
    toml, n = re.subn(r'(?m)^prefixes = .*$', 'prefixes = ["[home] "]', toml); assert n == 1
    toml, n = re.subn(r'(?m)^transcripts = .*$', f'transcripts = ["{tmp}/transcripts"]', toml); assert n == 1      # never the host's transcripts
    toml += '\n[[members]]\nname = "Pat"\nemails = ["pat@example.org"]\n'                                          # a second member: his comment is not the owner's word
    _env.write(tmp, toml)
    os.environ.pop("CLAUDE_CODE_SESSION_ID", None)
    for d in ("store/a", "fleet/a", "state/anchor-hub", "brain/projects", "transcripts/-home-x"): (T / d).mkdir(parents=True)
    _midnight.wait_out("Asia/Dubai")
    now0 = time.time(); DAY = 86400.0
    U = {n: f"00000000-0000-4000-8000-00000000000{i}" for i, n in enumerate(("home-owner", "home-stew"), 1)}
    (T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "testbox", "claude": "1.0.0"}))
    (T / "fleet/a/sessions.json").write_text(json.dumps({u: {"name": n, "machine": "a"} for n, u in U.items()}))
    (T / "store/projects.json").write_text(json.dumps({"pages": {"projects/alpha": {"title": "Alpha", "name": "Alpha", "org": "home", "tags": [], "type": "project", "session": "home-stew",
                                                                                    "status": "active", "board": [], "board_open": 0, "agents": {"home-stew": "the front"}, "back_agents": {}}}}))
    (T / "brain/projects/alpha.md").write_text("---\ntitle: Alpha\ndisplay-name: home-stew\nagents:\n  home-stew: the front\n---\n\n# Alpha\n")
    (T / "store/next-id").write_text("500"); (T / "store/anchors.json").write_text("{}")

    fails = []; ran = []
    def check(name, cond, got=None):
        ran.append(name)
        if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:900]}" if got is not None else ""))
    sys.path.insert(0, STACK); logging.disable(logging.INFO)
    from stackshot.service import gates; from stackshot.web import server; from stackshot.service import owner_words as _owner_words; from stackshot.service import update as _update_svc
    from stackshot.waits import waiting as W; from stackshot.web import publish as _web_publish; from stackshot.web.tools import anchors as _wt_anchors; from stackshot.web.tools import route as _wt_route
    from stackshot.service import telling
    _env.no_publish()
    telling.tell_woken = lambda gid, owner, note, tag="wake": None
    (T / "state/waiting.json").write_text(json.dumps({"baseline": now0 - 100 * DAY, "seen": {}, "reported": []}))

    def uid(n): return f"00000000-0000-4000-8000-{n:012d}"
    SESS, AWAY = uid(1), uid(2)          # a session whose transcript is on this box and one whose is not (a lead's box)
    MSG = "I will look at it on Monday, parked until then"
    row = {"type": "user", "uuid": uid(10), "parentUuid": None, "origin": {"kind": "human"}, "message": {"role": "user", "content": MSG}, "timestamp": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(now0 - 3600))}
    (T / "transcripts/-home-x" / f"{SESS}.jsonl").write_text(json.dumps(row) + "\n", encoding="utf-8")

    ANS = "Done - park it until Thursday 2pm"
    TA = now0 - 2 * DAY
    ans = lambda **kw: {"ts": TA, "kind": "decision", "text": ANS, "via": "board", **kw}
    def item_of(*answers, i=1, **meta): return {"id": str(i), "subject": f"[home] item {i}", "status": "open", "metadata": {"owner": U["home-owner"], "project": "projects/alpha", "answers": list(answers), **meta}}
    def gate(quote, item, sess=AWAY, dry=False):
        try: return gates.gate_said(quote, sess, "home-agent", dry=dry, item=item), ""
        except Exception as e: return None, str(e)
    stored_as_his = lambda got: bool(got) and got[0]["checked"] and got[0]["tag"] == "Acked-by"

    # ---- his board answer is a basis
    got, why = gate("park it until Thursday 2pm", item_of(ans()))
    check("a run of his board answer is a checked Acked-by with the answer's own time (no transcript to read)",
          stored_as_his(got) and got[0]["ts"] == TA and got[0]["msg"].startswith("board-answer@") and got[0]["by"] == "home-agent" and got[0]["prompt_source"] == "board" and "board" not in got[0], (got, why))
    got, why = gate("park it until   Thursday\n2pm", item_of(ans()))
    check("the whitespace of the quote does not matter", stored_as_his(got), (got, why))
    got, why = gate("park it until Thursday 2pm", item_of(ans()), sess=SESS)
    check("a readable transcript that does not hold the text is no obstacle: his answer on the item stands", stored_as_his(got) and got[0]["ts"] == TA, (got, why))
    got, why = gate("park it until Thursday 2pm", item_of(ans()), dry=True)
    check("the dry preread of the update path returns without any lookup", stored_as_his(got), (got, why))
    got, why = gate(ANS, item_of({"ts": TA, "kind": "decision", "choice": "Park", "choice_line": "Park it until Thursday", "via": "board"}))
    check("a button he pressed is read as its option and line: a text that is not in it is not his", not stored_as_his(got), (got, why))
    got, why = gate("Park: Park it until Thursday", item_of({"ts": TA, "kind": "decision", "choice": "Park", "choice_line": "Park it until Thursday", "via": "board"}))
    check("…and a run of the option and its line is", stored_as_his(got), (got, why))
    got, why = gate("park it until Thursday 2pm", item_of({"ts": TA, "kind": "comment", "text": ANS, "via": "github", "comment_id": 7, "url": "https://github.com/x/y/issues/1#issuecomment-7"}))
    check("his GitHub comment counts with its comment id and url", stored_as_his(got), (got, why))
    got, why = gate("park it until Thursday 2pm", item_of({"ts": TA, "kind": "comment", "text": ANS, "via": "github"}), sess=SESS)
    check("a GitHub entry without its comment id and url is refused", got is None and "no answer or comment of his own on this item holds it" in why, (got, why))

    # ---- the entry counts for the wake rules like a transcript message, within cap_days
    got, _ = gate("park it until Thursday 2pm", item_of(ans()))
    check("the owner words behind a park read the entry (a checked said entry)", got and _owner_words._owner_words_on({}, got, W.cap_days()) == "a checked said entry", got)
    old, _ = gate("park it until Thursday 2pm", item_of(ans(ts=now0 - 20 * DAY)))
    check("an answer older than cap_days is stored with its own old time and counts for nothing", old and old[0]["ts"] == now0 - 20 * DAY and _owner_words._owner_words_on({}, old, W.cap_days()) == "", old)

    # ---- not his: refused when the transcript is readable, never stored as his words when it is not
    others = (("another member's comment", ans(by="Pat")), ("an agent's comment (via mcp)", ans(via="mcp")), ("the server settling a send step (via mail)", ans(via="mail")),
              ("an entry with no way (via) at all", {k: v for k, v in ans().items() if k != "via"}))
    for what, rec in others:
        got, why = gate("park it until Thursday 2pm", item_of(rec), sess=SESS)
        check(f"{what}: refused against a readable transcript", got is None and "holds that text" in why, (got, why))
        got, why = gate("park it until Thursday 2pm", item_of(rec))
        check(f"{what}: not his words when no transcript can be read (stored unchecked, as before)", got and not got[0]["checked"], (got, why))
    got, why = gate("park it until Friday", item_of(ans()), sess=SESS)
    check("a quote his answers do not hold is refused, and the refusal names both bases", got is None and "transcript" in why and "answer or comment of his own on this item" in why, why)
    # ---- the item shows a button answer as "<button> — <note>": the note alone and that whole line are both his words
    KO = "\ubaa9\uc694\uc77c \uc624\ud6c4 2\uc2dc\uae4c\uc9c0 \ud30c\ud0b9\ud574\uc918"      # a Korean note (as escapes: the public scan flags literal Hangul)
    btn = {"ts": TA, "kind": "decision", "choice": "Done", "choice_line": "Finished it", "text": KO, "via": "board"}
    got, why = gate(KO, item_of(btn))
    check("a button answer with a note: the note alone is his", stored_as_his(got) and got[0]["ts"] == TA, (got, why))
    got, why = gate("Done \u2014 " + KO, item_of(btn))
    check("…and so is the line the item shows, '<button> \u2014 <note>'", stored_as_his(got) and got[0]["ts"] == TA, (got, why))
    got, why = gate("Done  \u2014\n" + KO, item_of(btn))
    check("…whitespace aside", stored_as_his(got), (got, why))
    got, why = gate("Done: Finished it", item_of(btn))
    check("…and '<button>: <line>' of the button", stored_as_his(got), (got, why))
    got, why = gate("B \u00b7 Done \u2014 " + KO, item_of({**btn, "letter": "B"}))
    check("a lettered button is shown as 'B \u00b7 <label>'", stored_as_his(got), (got, why))
    got, why = gate("Done - " + KO, item_of(btn))
    check("…and its ASCII twin '<button> - <note>'", stored_as_his(got) and got[0]["ts"] == TA, (got, why))
    for q in ("Done", "Done \u2014", "Done -", "Done \u2014 ", "\u2014 " + KO):
        got, why = gate(q, item_of(btn), sess=SESS)
        check(f"the button's name alone ({q!r}) is refused when the answer has a note", got is None, (got, why))
    got, why = gate("Done", item_of({"ts": TA, "kind": "decision", "choice": "Done", "choice_line": "Finished it", "via": "board"}))
    check("a button answer with no note still holds its own name (as before)", stored_as_his(got), (got, why))
    got, why = gate("Skip \u2014 " + KO, item_of(btn), sess=SESS)
    check("a wrong button in front of his note is refused, and the refusal says how the item shows an answer", got is None and "<button> \u2014 <note>" in why and "not counted twice" in why, (got, why))
    got, why = gate("Done \u2014 " + KO + " and more", item_of(btn), sess=SESS)
    check("words added after his note are not his", got is None, (got, why))

    got, why = gate("park it until Friday", item_of(ans()))
    check("…and with no transcript is stored unchecked, never as his words", got and not got[0]["checked"], (got, why))
    got, why = gate("park it", {"id": "9", "metadata": {"answers": []}}, sess=SESS)
    check("an item with no answer of his (another item's answer is none) refuses the same text", got is None, (got, why))
    got, why = gate("park it until Thursday 2pm", None)
    check("a create has no item: the transcript alone, as before", got and not got[0]["checked"], (got, why))

    # ---- the transcript path is as it was
    got, why = gate("parked until then", item_of(ans()), sess=SESS)
    check("a transcript message that holds the text is used: its uuid and its time", stored_as_his(got) and got[0]["msg"] == uid(10) and got[0]["session"] == SESS and abs(got[0]["ts"] - (now0 - 3600)) < 5, (got, why))
    got, why = gate("parked until then", None, sess=SESS)
    check("…the same with no item", stored_as_his(got) and got[0]["msg"] == uid(10), (got, why))
    got, why = gate([{"tag": "Acked-by", "quote": "park it until Thursday 2pm", "msg": uid(99)}], item_of(ans()), sess=SESS)
    check("the structured form keeps the transcript only: a quote of his answer with a made-up msg is refused", got is None and "no message" in why, (got, why))

    # ---- an update: the park on his board answer
    def day(n): return time.strftime("%Y-%m-%d", time.gmtime(now0 + n * DAY + 4 * 3600))
    def put(i, *answers):
        p = T / f"store/a/{i}.json"
        p.write_text(json.dumps({"id": str(i), "subject": f"[home] item {i}", "description": "- A thing\n- It lives here\n- Done when done", "status": "open", "updated": now0 - 5 * DAY, "state_updated": now0 - 5 * DAY, "confirmed": now0 - 5 * DAY,
                                 "metadata": {"owner": U["home-owner"], "project": "projects/alpha", "next": "home-owner: check the thing", "answers": list(answers)}}))
    rd = lambda i: json.loads((T / f"store/a/{i}.json").read_text())
    def upd(i, said):
        try: return _update_svc._update(f"a{i}", wake=day(3), wait_kind="time", said=said, sender="home-owner"), ""
        except Exception as e: return None, str(e)
    put(31, ans(ts=now0 - 3600)); out, why = upd(31, "park it until Thursday 2pm")
    m = rd(31).get("metadata") or {}
    check("update: a park on a plain said that is his board answer is stored", out is not None and (m.get("said") or [{}])[0].get("checked") is True and (m.get("said") or [{}])[0].get("prompt_source") == "board" and bool(W.wake_value(m)), (out, why, m))
    put(32, ans(ts=now0 - 3600, by="Pat")); out, why = upd(32, "park it until Thursday 2pm")
    check("update: the same park on another member's comment is not stored as his words", not ((rd(32).get("metadata") or {}).get("said") or [{}])[0].get("checked"), (out, why, rd(32).get("metadata")))
    put(33, ans(ts=now0 - 3600)); out, why = upd(33, "park it until Friday")
    check("update: a quote his answers do not hold is not stored as his words", not ((rd(33).get("metadata") or {}).get("said") or [{}])[0].get("checked"), (out, why, rd(33).get("metadata")))

    # ---- the hint that his answer on the item needs no said entry: worded for a write on an item, absent on a create (item None), through gate_said itself
    HINT = "his answer on the item needs no said entry: send the call without it"
    got, why = gate("park it until Friday", item_of(ans()), sess=SESS)
    check("hint, plain quote refused on an existing item: the refusal ends with the no-said-entry line", got is None and why.endswith(". For a wait or a park, " + HINT), why[-200:])
    got, why = gate("park it until Friday", None, sess=SESS)
    check("hint, plain quote refused on a create (no item): the refusal is the form alone, no such line", got is None and "holds that text" in why and "needs no said entry" not in why, why[-200:])
    for what, spec in (("missing msg", [{"tag": "Acked-by", "quote": "go on"}]), ("malformed msg", [{"tag": "Acked-by", "quote": "go on", "msg": "nope"}])):
        got, why = gate(spec, item_of(ans()), sess=SESS)
        check(f"hint, structured entry with a {what} on an existing item: the refusal carries the no-said-entry line", got is None and why.endswith(". For a wait or a park, " + HINT), why[-200:])
        got, why = gate(spec, None, sess=SESS)
        check(f"hint, structured entry with a {what} on a create (no item): the refusal carries the form alone", got is None and "said[0]" in why and "needs no said entry" not in why, why[-200:])

    print(f"{len(ran) - len(fails)}/{len(ran)} ok")
    sys.exit(1 if fails else 0)


def part_unverified_log():
    # was tests/said_unverified_log_scenario.py
    """Scenario test for the unverified-`said` line of the access log (service/gates.note_unverified_said, called where update, complete and create store a write; docs/access-log.md): a write that stores a
`said` no transcript or board answer vouched for leaves one `said_unverified` line (tool, item, caller, `said_verified: false`, the length of the words, never the words); a verified `said` and no `said`
leave none; a refused write leaves none. Fixture data, no network, the transcripts a temporary folder.

    tests/run-suite said_lines        -> exit 0 / 1"""
    import json, logging, os, pathlib, re, sys, time
    SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
    import _scratch, _instance, _midnight
    tmp = _scratch.mkdtemp(prefix="saidboard-"); T = pathlib.Path(tmp)
    toml = _instance.apply(_instance.base_toml())
    toml = _instance.set_person(toml)
    toml, n = re.subn(r'(?m)^prefixes = .*$', 'prefixes = ["[home] "]', toml); assert n == 1
    toml, n = re.subn(r'(?m)^transcripts = .*$', f'transcripts = ["{tmp}/transcripts"]', toml); assert n == 1      # never the host's transcripts
    toml += '\n[[members]]\nname = "Pat"\nemails = ["pat@example.org"]\n'                                          # a second member: his comment is not the owner's word
    _env.write(tmp, toml)
    os.environ.pop("CLAUDE_CODE_SESSION_ID", None)
    for d in ("store/a", "fleet/a", "state/anchor-hub", "brain/projects", "transcripts/-home-x"): (T / d).mkdir(parents=True)
    _midnight.wait_out("Asia/Dubai")
    now0 = time.time(); DAY = 86400.0
    U = {n: f"00000000-0000-4000-8000-00000000000{i}" for i, n in enumerate(("home-owner", "home-stew"), 1)}
    (T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "testbox", "claude": "1.0.0"}))
    (T / "fleet/a/sessions.json").write_text(json.dumps({u: {"name": n, "machine": "a"} for n, u in U.items()}))
    (T / "store/projects.json").write_text(json.dumps({"pages": {"projects/alpha": {"title": "Alpha", "name": "Alpha", "org": "home", "tags": [], "type": "project", "session": "home-stew",
                                                                                    "status": "active", "board": [], "board_open": 0, "agents": {"home-stew": "the front"}, "back_agents": {}}}}))
    (T / "brain/projects/alpha.md").write_text("---\ntitle: Alpha\ndisplay-name: home-stew\nagents:\n  home-stew: the front\n---\n\n# Alpha\n")
    (T / "store/next-id").write_text("500"); (T / "store/anchors.json").write_text("{}")

    fails = []; ran = []
    def check(name, cond, got=None):
        ran.append(name)
        if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:900]}" if got is not None else ""))
    sys.path.insert(0, STACK); logging.disable(logging.INFO)
    from stackshot.service import gates; from stackshot.web import server; from stackshot.service import owner_words as _owner_words; from stackshot.service import update as _update_svc
    from stackshot.waits import waiting as W; from stackshot.web import publish as _web_publish; from stackshot.web.tools import anchors as _wt_anchors; from stackshot.web.tools import route as _wt_route
    from stackshot.service import telling
    _env.no_publish()
    telling.tell_woken = lambda gid, owner, note, tag="wake": None
    (T / "state/waiting.json").write_text(json.dumps({"baseline": now0 - 100 * DAY, "seen": {}, "reported": []}))

    def uid(n): return f"00000000-0000-4000-8000-{n:012d}"
    SESS, AWAY = uid(1), uid(2)          # a session whose transcript is on this box and one whose is not (a lead's box)
    MSG = "I will look at it on Monday, parked until then"
    row = {"type": "user", "uuid": uid(10), "parentUuid": None, "origin": {"kind": "human"}, "message": {"role": "user", "content": MSG}, "timestamp": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(now0 - 3600))}
    (T / "transcripts/-home-x" / f"{SESS}.jsonl").write_text(json.dumps(row) + "\n", encoding="utf-8")

    ANS = "Done - park it until Thursday 2pm"
    TA = now0 - 2 * DAY

    from stackshot.core import access_log
    from stackshot.fleet.sessions_registry import _session_label
    from stackshot.service import create as _create_svc
    ACC = lambda: [json.loads(l) for p in sorted((T / "state/access").glob("*.jsonl")) for l in p.read_text().splitlines()] if (T / "state/access").is_dir() else []
    LINES = lambda: [r for r in ACC() if r["event"] == "said_unverified"]
    UNKNOWN = "park it until Friday, he said so in a talk nobody can check"
    ANS = "Done - park it until Thursday 2pm"; TA = now0 - 3600
    ans = lambda: {"ts": TA, "kind": "decision", "text": ANS, "via": "board"}
    def day(n): return time.strftime("%Y-%m-%d", time.gmtime(now0 + n * DAY + 4 * 3600))
    def put(i, *answers):
        (T / f"store/a/{i}.json").write_text(json.dumps({"id": str(i), "subject": f"[home] item {i}", "description": "- A thing\n- It lives here\n- Done when done", "status": "open", "updated": now0 - 5 * DAY,
            "state_updated": now0 - 5 * DAY, "confirmed": now0 - 5 * DAY, "metadata": {"owner": U["home-owner"], "project": "projects/alpha", "next": "home-owner: check the thing", "answers": list(answers)}}))
    def upd(i, said, **kw):
        try: return _update_svc._update(f"a{i}", said=said, sender=AWAY, **kw), ""
        except Exception as e: return None, str(e)
    def stored_checked(i): return [e.get("checked") for e in (json.loads((T / f"store/a/{i}.json").read_text()).get("metadata") or {}).get("said") or []]

    put(1); n0 = len(LINES()); out, why = upd(1, UNKNOWN)
    rows = LINES()[n0:]
    check("update: an unchecked said is stored", out is not None and stored_checked(1) == [False], (out, why, stored_checked(1)))
    check("update: one said_unverified line", len(rows) == 1, rows)
    r = rows[0] if rows else {}; d = r.get("detail") or {}
    check("update: the line names the tool, the item, the caller and said_verified false", d.get("tool") == "update" and d.get("item") == "a1" and d.get("said_verified") is False and r.get("actor") == _session_label(AWAY), r)
    from stackshot.core.instance import NAME as _INSTANCE
    check("update: a single-board config's line names its board (the instance's name), not an empty field", bool(_INSTANCE) and r.get("board") == _INSTANCE, r)
    check("update: the line holds the length of the words, not the words", d.get("said_len") == len(UNKNOWN) and d.get("entries") == 1 and "Friday" not in json.dumps(r), r)

    put(2, ans()); n0 = len(LINES()); out, why = upd(2, "park it until Thursday 2pm", wake=day(3), wait_kind="time")
    check("update: a verified said is stored checked", out is not None and stored_checked(2) == [True], (out, why, stored_checked(2)))
    check("update: ...and writes no line", len(LINES()) == n0, LINES()[n0:])

    put(3); n0 = len(LINES()); out, why = upd(3, None, next="home-owner: check the thing again")
    check("update: no said, no line", out is not None and len(LINES()) == n0, (out, why, LINES()[n0:]))

    put(4); n0 = len(LINES()); out, why = upd(4, [{"tag": "Acked-by", "quote": "never said this", "msg": uid(99), "session": SESS}])
    check("update: a refused write (no such message in a readable transcript) leaves no line", out is None and len(LINES()) == n0, (out, why, LINES()[n0:]))

    put(5); n0 = len(LINES())
    try: out, why = _update_svc._update("a5", status="completed", outcome="done", reason="finished", outcome_text="- finished", dropped=[1], said=UNKNOWN, sender=AWAY), ""
    except Exception as e: out, why = None, str(e)
    rows = LINES()[n0:]
    check("complete: the close stores it and one line names tool complete", out is not None and len(rows) == 1 and (rows[0].get("detail") or {}).get("tool") == "complete", (out, why, rows))

    n0 = len(LINES())
    try: gid, reply = _create_svc.create_item("[home] a new thing to do", "- A thing\n- It lives here\n- Done when done", "projects/alpha", AWAY, next="home-owner: look", said=UNKNOWN); why = ""
    except Exception as e: gid, why = None, str(e)
    rows = LINES()[n0:]
    check("create: one line names tool create and the new item", gid is not None and len(rows) == 1 and (rows[0].get("detail") or {}).get("tool") == "create" and rows[0]["detail"]["item"] == gid, (gid, why, rows))

    st = (T / "state/access"); import stat
    check("the access folder exists", st.is_dir())
    check("the access folder is 0700 and the file 0600", stat.S_IMODE(st.stat().st_mode) == 0o700 and all(stat.S_IMODE(p.stat().st_mode) == 0o600 for p in st.glob("*.jsonl")))
    check("no line anywhere holds the words", UNKNOWN not in "".join(p.read_text() for p in st.glob("*.jsonl")))

    print(f"{len(ran) - len(fails)}/{len(ran)} ok")
    sys.exit(1 if fails else 0)


def part_vouch():
    # was tests/said_vouch_scenario.py
    """Scenario test for sala's vouch of a front agent's relay (service/said_vouch.py, core/vouches.py, gates.gate_said) — fixture data, no live store, no network, no server socket
(the server modules are imported and called in-process, on a temporary config; the transcript is a fixture file in a temporary directory, never the host's).

A front agent that relays the owner's typed words passes `said` as plain text. sala, which reads the pane's transcript, vouches over its own key's pass (`POST /client/said-vouch`) that the quote is in a
human-typed message of that agent's own transcript; the said gate then stores the entry checked, with relay=<agent>.
Covers: a vouch by sala's pass is accepted and its quote stored checked (relay, a time, a message id that is spent once stored, and it counts for a long wait); a plain connector token vouches for nothing (403, nothing kept);
a pass of another key is refused; a sender the key does not cover is refused; an agent no page lists as front, or a back agent, is refused; a quote the vouched text does not hold is not covered; an expired vouch is
not covered; another session's write is not covered by a front agent's vouch; a vouch is of one agent; a vouch's id names the message (the same message vouched again is one row with the same id, and a second park on it is refused as used), the cap drops only the oldest, a quote under 8 non-space characters is refused, the route over HTTP; a restart keeps the live vouches (one 0600 file in the state dir, rewritten as they expire, dropped when damaged); a refusal's reason is in the request log; the transcript path is unchanged (a readable transcript still checks a plain quote, and refuses one it does not hold).

    tests/run-suite said_lines        → exit 0 / 1"""
    import json, logging, os, pathlib, re, sys, time
    SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
    import datetime as dt
    import _scratch, _instance, _form_pass
    tmp = _scratch.mkdtemp(prefix="saidvouch-"); T = pathlib.Path(tmp)
    toml = _instance.apply(_instance.base_toml())
    for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"), ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"),
                     ("project_touch", f"{tmp}/touch"), ("rules", f"{tmp}/RULES.md"), ("timezone", "Asia/Dubai")):
        toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
    toml = _instance.set_person(toml)
    toml, n = re.subn(r'(?m)^transcripts = .*$', f'transcripts = ["{tmp}/transcripts"]', toml); assert n == 1      # never the host's transcripts
    (T / "stackshot.toml").write_text(toml, encoding="utf-8")
    (T / "RULES.md").write_text("# rules\n\n" + "- a rule the connector serves, long enough to count as a rulebook.\n" * 20, encoding="utf-8")
    os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off", STACKSHOT_FLEET_DIR=f"{tmp}/fleet"); os.environ.pop("STACKSHOT_URL", None)
    os.environ.pop("CLAUDE_CODE_SESSION_ID", None)
    for d in ("store/a", "fleet/a", "state/anchor-hub", "brain/projects", "transcripts/-home-x", "secrets"): (T / d).mkdir(parents=True)
    sys.path.insert(0, STACK); sys.path.insert(0, os.path.join(STACK, "tools")); logging.disable(logging.INFO)
    from stackshot.anchors import anchors as _anc
    from stackshot.core import vouches
    from stackshot.service import gates, said_vouch, owner_words as _owner_words
    from stackshot.web import server
    from stackshot.web.routes import client_api

    fails = []; ran = []
    def check(name, cond, got=None):
        ran.append(name)
        if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:900]}" if got is not None else ""))

    try:
        # two front agents and one back agent, as the project pages list them
        _anc.session_roles = lambda *a, **k: {"front-a": {"role": "front", "project": "projects/alpha"}, "front-b": {"role": "front", "project": "projects/alpha"}, "back-c": {"role": "back", "project": "projects/alpha"}}
        SALA, SALA_M = _form_pass.issue("sala", "sala key")
        OTHER, OTHER_M = _form_pass.issue("other-tool", "another key")
        PLAIN = "machine-token-of-a-box"                        # a plain connector or machine token: not a pass
        WORDS = "OK, park it until the 20th, I will look at it then. And leave the second item as it is."
        QUOTE = "park it until the 20th"
        call = lambda machine, **kw: client_api._client_post(machine, "said-vouch", {"sender": "sala", "agent": "front-a", "text": WORDS, **kw})
        said_for = lambda who, quote=QUOTE: gates.gate_said(quote, who, who)
        def checked(got): return bool(got) and bool(got[0].get("checked"))

        # ---- who may vouch
        st, out = call(PLAIN)
        check("a plain machine token vouches for nothing: 403 and nothing kept", st == 403 and "only sala's own key" in out.get("error", "") and vouches.covering("front-a", QUOTE) is None, (st, out))
        check("…and the text a refused caller reads says where the vouch comes from", "plain connector" in out.get("error", ""), out)
        st, out = call(OTHER_M, sender="other-tool")
        check("a pass of another key vouches for nothing: 403", st == 403 and vouches.covering("front-a", QUOTE) is None, (st, out))
        st, out = call(SALA_M, sender="some-session")
        check("a sender the sala key does not cover is 403", st == 403 and vouches.covering("front-a", QUOTE) is None, (st, out))
        st, out = call(SALA_M, agent="back-c")
        check("a back agent has no relay to vouch for: 400", st == 400 and "front agent" in out.get("error", "") and vouches.covering("back-c", QUOTE) is None, (st, out))
        st, out = call(SALA_M, agent="nobody-listed")
        check("a name no page lists as front is 400", st == 400, (st, out))
        for bad in ({"text": ""}, {"text": "x" * 4001}, {"ts": time.time() + 3600}, {"ts": "yesterday"}, {"agent": ""}):
            st, out = call(SALA_M, **bad)
            check(f"a body that is not well formed ({list(bad)[0]}) is 400", st == 400, (st, out))

        # ---- before any vouch a front agent's plain quote is checked against its transcript, which is not on this box: stored unchecked
        got = said_for("front-a")
        check("with no vouch the plain quote is not stored as checked", got and not checked(got) and "relay" not in got[0], got)

        # ---- a vouch by sala's pass
        t0 = time.time() - 120
        st, out = call(SALA_M, ts=t0)
        check("a vouch by sala's pass is accepted", st == 200 and out.get("ok") and out.get("agent") == "front-a" and out.get("life_seconds") == 900, (st, out))
        got = said_for("front-a")
        check("the quote the vouched text holds is stored checked, as an Acked-by with relay=<agent>, the message's time and a spent-once message id",
              checked(got) and got[0]["tag"] == "Acked-by" and got[0]["relay"] == "front-a" and abs(got[0]["ts"] - t0) < 1e-6 and got[0]["msg"] == "vouch:" + out["id"] and got[0]["by"] == "front-a", got)
        check("a quote cut across a line break and extra spaces is the same quote (whitespace aside)", checked(said_for("front-a", "park it   until\nthe 20th")))
        check("the entry counts as the owner's words behind a long wait", _owner_words._owner_words_on({"metadata": {}}, got, 30.0) == "a checked said entry")
        check("…but not once the message is older than the cap", _owner_words._owner_words_on({"metadata": {}}, [{**got[0], "ts": time.time() - 40 * 86400}], 30.0) == "")
        check("the reply line says sala vouched, not that a transcript was read", "sala vouched" in _owner_words._said_note(got) and "transcript was" not in _owner_words._said_note(got), _owner_words._said_note(got))
        dry = gates.gate_said(QUOTE, "front-a", "", dry=True)
        check("a dry look (the pre-read before the item lock) gives the same entry and spends nothing", checked(dry) and checked(said_for("front-a")), dry)

        # ---- what a vouch does not cover
        got = said_for("front-a", "park it until the 21st")
        check("a quote the vouched text does not hold is not covered", not checked(got) and "relay" not in (got or [{}])[0], got)
        got = said_for("front-b")
        check("another front agent's write is not covered by front-a's vouch", not checked(got), got)
        got = said_for("back-c")
        check("a back agent's write is not covered", not checked(got), got)
        got = said_for("a-session-no-page-lists")
        check("a session no page lists is not covered", not checked(got), got)
        got = gates.gate_said([{"tag": "Acked-by", "quote": QUOTE, "msg": "00000000-0000-4000-8000-000000000001"}], "front-a", "front-a")
        check("the structured form still goes to the transcript, whatever a vouch holds", not checked(got), got)

        # ---- an expired vouch
        row = vouches._ROWS[-1]; row["at"] -= vouches.LIFE + 1
        check("a vouch past its life covers nothing", vouches.covering("front-a", QUOTE) is None and not checked(said_for("front-a")), vouches._ROWS)
        check("…and the expired one is dropped from memory", not any(r["at"] < time.time() - vouches.LIFE for r in vouches._ROWS))
        st, out = call(SALA_M)
        check("a fresh vouch covers again", st == 200 and checked(said_for("front-a")), (st, out))
        for i in range(vouches.MAX + 20): vouches.put("front-a", f"filler {i}", time.time())
        check("at most MAX live vouches are held", len(vouches._ROWS) <= vouches.MAX, len(vouches._ROWS))

        # ---- the id names the message: vouching it again is the same id, one row, a renewed life
        vouches.reset()
        t1 = time.time() - 3 * 86400
        st1, o1 = call(SALA_M, ts=t1); rows1 = [dict(r) for r in vouches._ROWS]
        vouches._ROWS[-1]["at"] -= 600      # the first vouch is ten minutes old
        st2, o2 = call(SALA_M, ts=t1)
        check("the same message vouched twice gets the same id, kept once, its life renewed", st1 == st2 == 200 and o1["id"] == o2["id"] and len(vouches._ROWS) == 1 and vouches._ROWS[0]["at"] > rows1[0]["at"] and vouches._ROWS[0]["ts"] == t1, (o1, o2, vouches._ROWS))
        st3, o3 = call(SALA_M, ts=t1 + 1)
        check("the id depends on the message's clock: another ts is another message", o3["id"] != o1["id"], (o1, o3))
        st4, o4 = call(SALA_M, text=WORDS + " Also this.", ts=t1)
        check("the id depends on the text: another message of the same agent is another id", o4["id"] != o1["id"], (o1, o4))
        vouches.reset()
        sa, oa = call(SALA_M); first_ts = vouches._ROWS[0]["ts"]; time.sleep(0.02); sb, ob = call(SALA_M)
        check("with no ts the id is the agent and the text alone, and the first clock is kept", oa["id"] == ob["id"] and len(vouches._ROWS) == 1 and vouches._ROWS[0]["ts"] == first_ts, (oa, ob, vouches._ROWS))
        ws = call(SALA_M, agent="front-b")[1]
        check("the same text of another front agent is another id", ws["id"] != oa["id"], (oa, ws))

        # ---- one message, two parks: the second is refused as already used (the check runs under the item lock with the store, update.update_item)
        from stackshot.service import gates as _g
        vouches.reset()
        DAY = lambda n: (dt.date.today() + dt.timedelta(days=n)).isoformat()
        def renew(was_said, said_l):
            was = {"id": "1", "gid": "a1", "subject": "[home] item", "description": "- A thing", "status": "open", "updated": time.time() - 3600,
                   "metadata": {"project": "projects/alpha", "mover": "front-a", "next": "front-a: do it", "wake": DAY(2), **({"said": was_said} if was_said else {})}}
            meta = {**was["metadata"], "wake": DAY(9)}
            steps = []
            try:
                _g.gate_clock_renewal(was, meta, "a1", steps, steps, "- A thing", said_l, "front-a"); return "ok"
            except Exception as e: return str(e)
        t5 = time.time() - 3 * 86400
        call(SALA_M, ts=t5); e1 = said_for("front-a"); call(SALA_M, ts=t5); e2 = said_for("front-a")
        check("two vouches of one message give two entries naming the same message", checked(e1) and checked(e2) and e1[0]["msg"] == e2[0]["msg"] and e1[0]["ts"] == e2[0]["ts"], (e1, e2))
        r1 = renew([], e1)
        check("the first park on the message passes: it is new words", r1 == "ok", r1)
        r2 = renew(e1, e2)
        check("the second park on the same message, vouched again, is refused as no progress (the message is already used)", r2 != "ok" and "pushed out" in r2, r2)
        call(SALA_M, text="Fine, push the second item to the 30th as well.", ts=t5 + 5)
        e3 = said_for("front-a", "push the second item to the 30th")
        check("a different message of the same agent still counts as new words", checked(e3) and e3[0]["msg"] != e1[0]["msg"] and renew(e1, e3) == "ok", (e3, renew(e1, e3)))

        # ---- the cap evicts only the oldest, and a renewed vouch is not the oldest
        vouches.reset()
        now_ = time.time()
        for i in range(vouches.MAX + 5): vouches.put("front-a", f"message number {i:04d}", now_ - 100, now_ + i * 0.001)
        texts = [r["text"] for r in vouches._ROWS]
        check("at the cap only the oldest rows go: the newest MAX stay in order", len(texts) == vouches.MAX and texts[0] == "message number 0005" and texts[-1] == f"message number {vouches.MAX + 4:04d}" and vouches.covering("front-a", "message number 0004", now_ + 1) is None, (len(texts), texts[:2], texts[-1:]))
        vouches.put("front-a", "message number 0005", now_ - 100, now_ + 1.0)
        vouches.put("front-a", "one more message", now_ - 100, now_ + 1.001)
        check("a renewed vouch moves to the newest end, so the next eviction takes the oldest other row", vouches.covering("front-a", "message number 0005", now_ + 1.1) and vouches.covering("front-a", "message number 0006", now_ + 1.1) is None and len(vouches._ROWS) == vouches.MAX, len(vouches._ROWS))

        # ---- a short quote is refused
        vouches.reset()
        call(SALA_M)
        for short in ("park it", "it", "a", "I will"):
            try: _g.gate_said(short, "front-a", "front-a"); why = ""
            except Exception as e: why = str(e)
            check(f"a quote of fewer than {vouches.MIN_QUOTE} non-space characters ({short!r}) that a vouch holds is refused, and the text says so", "Refused" in why and f"at least {vouches.MIN_QUOTE} characters" in why, why)
        check("a quote of exactly the minimum is covered", checked(said_for("front-a", "park it un")), None)
        try: _g.gate_said("zq", "front-b", "front-b"); why = ""
        except Exception as e: why = str(e)
        check("a short quote no vouch holds is not this refusal (the transcript path decides, as before)", "at least" not in why, why)

        # ---- the real HTTP route, through the app the other client scenarios use
        from starlette.testclient import TestClient
        vouches.reset()
        with TestClient(server.mcp.http_app()) as c:
            body = {"sender": "sala", "agent": "front-a", "text": WORDS, "ts": time.time() - 60}
            r = c.post("/client/said-vouch", json=body, headers={"Authorization": "Bearer " + SALA})
            check("http: a pass of sala's key vouches: 200 with an id", r.status_code == 200 and r.json().get("ok") and len(r.json().get("id", "")) == 12, r.text[:200])
            r2 = c.post("/client/said-vouch", json=body, headers={"Authorization": "Bearer " + SALA})
            check("http: the same message again is the same id", r2.status_code == 200 and r2.json()["id"] == r.json()["id"] and len(vouches._ROWS) == 1, r2.text[:200])
            check("http: the route's vouch covers the quote", checked(said_for("front-a")), vouches._ROWS)
            r = c.post("/client/said-vouch", json=body)
            check("http: no token is 401", r.status_code == 401, r.status_code)
            r = c.post("/client/said-vouch", json=body, headers={"Authorization": "Bearer " + OTHER})
            check("http: a pass of another key is 403", r.status_code == 403, r.text[:200])
            r = c.post("/client/said-vouch", json={**body, "text": "x" * 4001}, headers={"Authorization": "Bearer " + SALA})
            check("http: a text over the limit is 400", r.status_code == 400, r.text[:200])
            r = c.post("/client/said-vouch", content="not json", headers={"Authorization": "Bearer " + SALA, "Content-Type": "application/json"})
            check("http: a body that is not JSON is 400", r.status_code == 400, r.text[:200])

        # ---- a server restart: an accepted vouch is still there (sala never sends an accepted one again)
        import importlib
        def restart(): importlib.reload(vouches)        # the module's state starts over, as in a new server process
        vouches.reset()
        t6 = time.time() - 3 * 86400
        st, o6 = call(SALA_M, ts=t6); before = said_for("front-a")
        restart()
        after = said_for("front-a")
        check("after a restart an accepted vouch still covers the quote, under the same id and clock", st == 200 and checked(after) and after[0]["msg"] == before[0]["msg"] and after[0]["ts"] == before[0]["ts"], (before, after))
        check("…so a message spent before the restart stays spent", checked(after) and renew(before, after) != "ok" and "pushed out" in renew(before, after), (before, after))

        # ---- what is on disk: one private file in the state dir, which never outlives a vouch and never stops the server
        kept = T / "state" / "said_vouches.json"
        stored = lambda: kept.read_text(encoding="utf-8") if kept.exists() else ""
        vouches.reset()
        call(SALA_M)
        check("the live vouch is in the state dir, mode 0600, with no temporary file left", QUOTE in stored() and kept.stat().st_mode & 0o777 == 0o600 and not list(kept.parent.glob(".said_vouches*")), (stored()[:80], list(kept.parent.iterdir())))
        rows_ = json.loads(stored()); rows_[0]["at"] -= vouches.LIFE + 1; kept.write_text(json.dumps(rows_), encoding="utf-8")
        restart(); vouches.load()
        check("a vouch whose life ended while the server was down is not read back, and the start removes it from disk", not vouches._ROWS and not kept.exists() and not checked(said_for("front-a")), vouches._ROWS)
        for label, junk in (("not JSON", "{half"), ("not a list", '{"id": 1}'), ("rows of another shape", '[1, {"id": "x"}, {"id": "a", "agent": "front-a", "text": "t", "ts": 1, "at": "now"}]')):
            kept.write_text(junk, encoding="utf-8"); restart()
            try: vouches.load(); got = said_for("front-a"); why = ""
            except Exception as e: got, why = None, repr(e)
            check(f"a stored file that is {label} is dropped and stops nothing", not why and not checked(got) and not vouches._ROWS and not kept.exists(), (why, vouches._ROWS))
        check("…and the next vouch is kept as usual", call(SALA_M)[0] == 200 and checked(said_for("front-a")) and QUOTE in stored())
        vouches.reset(); vouches.LIFE = 0.1
        call(SALA_M); was_kept = QUOTE in stored()
        for _ in range(100):
            if not kept.exists(): break
            time.sleep(0.05)
        check("at the end of its life a vouch leaves the disk though nobody asks for it", was_kept and not kept.exists(), stored()[:80])
        restart()       # LIFE back to its own value

        # ---- a refused vouch says which check in the request log, and nothing that was sent
        import types
        from starlette.applications import Starlette
        from starlette.routing import Route
        from stackshot.web import requestlog as _web_log
        lines: list = []
        logged = _web_log.RequestLogMiddleware(Starlette(routes=[Route("/client/{what}", client_api.client_write, methods=["POST"])]), requests=types.SimpleNamespace(write=lines.append))
        SECRET = "words nobody may log"
        base = {"sender": "sala", "agent": "front-a", "text": SECRET}
        cases = (("sender", {**base, "sender": ""}), ("agent", {**base, "agent": ""}), ("text", {**base, "text": SECRET * 400}), ("ts", {**base, "ts": "yesterday"}), ("not_front", {**base, "agent": "back-c"}), ("body", [SECRET]))
        with TestClient(logged) as c:
            for want, sent in cases:
                del lines[:]
                r = c.post("/client/said-vouch", json=sent, headers={"Authorization": "Bearer " + SALA})
                line = lines[-1] if lines else {}
                check(f"a 400 ({want}) is logged with its reason and none of the text", r.status_code == 400 and line.get("route") == "/client/said-vouch" and line.get("reason") == want and SECRET not in json.dumps(line), (r.status_code, line))
            del lines[:]
            c.post("/client/said-vouch", json=base, headers={"Authorization": "Bearer " + SALA})
            check("an accepted vouch's line has no reason", lines and lines[-1].get("status") == 200 and "reason" not in lines[-1], lines)

        # ---- the transcript path is unchanged
        SESS = "00000000-0000-4000-8000-000000000001"
        row_ = {"type": "user", "uuid": "00000000-0000-4000-8000-000000000011", "parentUuid": None, "origin": {"kind": "human"}, "message": {"role": "user", "content": "please park the second item until the 25th"}, "timestamp": "2026-11-01T01:01:00Z"}
        (T / "transcripts/-home-x" / f"{SESS}.jsonl").write_text(json.dumps(row_) + "\n", encoding="utf-8")
        vouches.reset()
        got = gates.gate_said("park the second item until the 25th", SESS, "x")
        check("a plain quote in a readable transcript is checked against it, as before (no relay, a real message id)", checked(got) and "relay" not in got[0] and got[0]["msg"] == row_["uuid"], got)
        try:
            gates.gate_said("park it until the 26th", SESS, "x"); why = ""
        except Exception as e: why = str(e)
        check("a quote a readable transcript does not hold is refused, as before", "Refused" in why and "holds that text" in why, why)
        vouches.put("front-a", "park it until the 26th", time.time())
        try:
            gates.gate_said("park it until the 26th", SESS, "x"); why = ""
        except Exception as e: why = str(e)
        check("a vouch of an agent does not change the check of a session that is not that agent", "Refused" in why, why)
    finally:
        vouches.reset()
        pass          # _scratch removes the temp folder when the process ends

    print(("ok" if not fails else "FAILED") + f": said_vouch scenario, {len(ran)} checks" + (f", {len(fails)} failed" if fails else "")); sys.stdout.flush(); os._exit(1 if fails else 0)


def part_wait():
    # was tests/said_wait_scenario.py
    """Scenario test for an item whose own next line says it waits (model/said_wait.py): the board counts it under Waiting, with the line as the wait's name, and never on an agent; and an item whose
release runs is under Queued for release whether it read on an agent or waiting (ui/render_home.py home_lists, state_kind). Fixture items in a temporary store, a fixed clock, no network, no message sent.

  1  the reading (said_wait.said / overlay): a next line that waits for, waits on, is waiting on or for, or is until a thing merges or after one releases reads as a wait and is named by the line (the `<name>: `
     opener cut, long lines shortened); a negation, a code span, a plain action and a line for the owner pass; the first next line decides
  2  the home page: such an item is under Waiting, not On agent, the wait is named on its row, the count follows; a plain item stays On agent; an item on the owner's move is not touched; nothing is written to the item
  3  the model line, board.md and the items sheet's list word (client_reads._item_list) say waiting for it too
  4  Queued for release: an item whose release runs and reads on an agent, or reads waiting (its next line says so), is in that list only, and its row names its mover; an item that is not in the queue stays where it was;
     the state kind of its row is the release's; an item on another member's move is not taken out of Waiting

    tests/run-suite said_lines        → exit 0 / 1"""
    import datetime, json, os, re, sys, pathlib, logging
    SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
    import _scratch, _instance
    sys.path.insert(0, STACK)
    tmp = _scratch.mkdtemp(prefix="saidwait-"); T = pathlib.Path(tmp)
    toml = _instance.apply(_instance.base_toml())
    toml = toml.replace('session_links = "~/.local/state/salamander/fleet"', 'session_links = ""', 1); assert 'session_links = ""' in toml
    for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"),
                     ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"), ("project_touch", f"{tmp}/touch"), ("rules", f"{tmp}/RULES.md"), ("timezone", "Asia/Seoul")):
        toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
    toml, n = re.subn(r'(?m)^prefixes = .*$', 'prefixes = ["[work] ", "[home] "]', toml); assert n == 1
    toml = _instance.set_person(toml)
    (T / "stackshot.toml").write_text(toml, encoding="utf-8")
    os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off", STACKSHOT_FLEET_DIR=f"{tmp}/fleet"); os.environ.pop("STACKSHOT_URL", None)
    for d in ("store/a", "fleet/a", "state/site", "brain/projects", "secrets", "touch"): (T / d).mkdir(parents=True)
    ZONE = datetime.timezone(datetime.timedelta(hours=9))
    NOW = datetime.datetime(2026, 11, 12, 11, 48, tzinfo=ZONE); now = NOW.timestamp()
    H = 3600.0
    S1, S2 = "00000000-0000-4000-8000-000000000001", "00000000-0000-4000-8000-000000000002"
    (T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "testbox", "claude": "1.0.0"}))
    (T / "fleet/a/sessions.json").write_text(json.dumps({S1: {"name": "front-a", "machine": "a", "seen": now, "url": ""}, S2: {"name": "worker-a", "machine": "a", "seen": now, "url": ""}}))
    PAGES = {"projects/demo": {"title": "Demo", "name": "Demo", "org": "work", "tags": [], "type": "project", "session": S1, "status": "active", "board": [], "board_open": 0, "agents": {"front-a": "builds"}}}
    (T / "store/projects.json").write_text(json.dumps({"pages": PAGES}))
    (T / "brain/projects/demo.md").write_text("---\ntitle: demo\n---\n\n# demo\n")
    (T / "store/next-id").write_text("900")
    ASK = "Decide: ship the thing? · Recommend: yes · Stakes: low · By: Fri"


    def item(i, nxt, **meta):
        """An open item on worker-a (the mover), idle for three hours."""
        meta = {"owner": S2, "next": nxt, "needs": ["worker-a"], "project": "projects/demo", **meta}
        (T / f"store/a/{i}.json").write_text(json.dumps({"id": str(i), "subject": f"[work] item {i}", "description": "A fixture item.", "status": "open", "updated": now - 3 * H,
                                                        "state_updated": now - 3 * H, "confirmed": now - 3 * H, "metadata": meta}))


    item(1, "worker-a: build the thing")                                                         # plain work: stays on an agent
    item(2, "worker-a: waiting for the release of PR 12")                                        # waits
    item(3, "worker-a: this item waits for the freeze to end")                                   # waits (waits for)
    item(4, "worker-a: merge it after PR 12 releases")                                         # waits (after … releases)
    item(5, "worker-a: hold it until the PR merges")                                             # waits (until … merges)
    item(6, "worker-a: no need to wait for CI, merge now")                                       # a negation: work
    item(7, "worker-a: run `waits for` in the test")                                             # a code span: work
    item(8, "Oliver: waiting for the vendor's answer", needs=["decision"], ask=ASK, owner=S1)    # the owner's move: not the board's reading to change
    item(9, "worker-a: waiting for the release of PR 12", wait_kind="event", wait_event="pr_released #12", until="2026-11-20", hold=True)      # a stored wait: as it was
    item(10, "worker-a: build the thing")                                                        # plain work, its release runs
    item(11, "worker-a: waiting for the release of PR 13")                                       # waits, and its release runs
    item(12, "worker-a: waiting for the release of PR 14, " + "a very long line " * 12)          # a long line: shortened
    item(14, "worker-a: waiting for the release of PR 16", owner="", needs=[], wait_kind="event", wait_event="pr_released #16", until="2026-11-20", hold=True)      # a stored wait with no mover, its release runs
    item(13, "worker-a: build the thing\nworker-a: waiting for the release of PR 15")      # the second line is not the immediate step
    BEFORE = {p.name: p.read_bytes() for p in (T / "store/a").glob("*.json")}

    fails, ran = [], []
    def check(name, cond, got=None):
        ran.append(name)
        if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:900]}" if got is not None else ""))
    logging.disable(logging.INFO)
    from stackshot.web import server, home, wiring, i18n      # noqa: F401  (the server installs the hooks the items sheet reads)
    from stackshot.web import render as MD
    from stackshot.web.ui import render as UI
    from stackshot.model import said_wait as SW, model as MODEL
    from stackshot.service import client_reads as client_reads_svc

    def rd(i): return json.loads((T / f"store/a/{i}.json").read_text())
    def board(md=False, rel=()):
        b = (MD if md else UI).Board(str(T / "store"), now=NOW)
        b.provision = [("home-box", True)]
        b._rel_ids = {f"a{i}" for i in rel}
        return b
    def lists_of(b): return {w: sorted(int(r["gid"][1:]) for r, _m in ps) for w, ps in (b.home_lists() if hasattr(b, "home_lists") else b.home_pairs()).items()}

    # ================================================================ 1. the reading
    def said(i): return SW.said({**rd(i), "gid": f"a{i}"})
    check("1 a next line that waits is read and named by the line without its `<name>: ` opener", said(2) == "waiting for the release of PR 12" and said(3) == "this item waits for the freeze to end", (said(2), said(3)))
    check("1 …until … merges and after … releases", said(4) == "merge it after PR 12 releases" and said(5) == "hold it until the PR merges", (said(4), said(5)))
    check("1 a negation, a code span and a plain action pass", said(1) == said(6) == said(7) == "", (said(1), said(6), said(7)))
    check("1 a long line is shortened", 0 < len(said(12)) <= SW.NAME_MAX and said(12).endswith("…") and said(12).startswith("waiting for the release of PR 14"), said(12))
    check("1 the first next line decides: a later line that waits does not", said(13) == "", said(13))
    check("1 an item with no next and no step is not read", SW.said({"gid": "a99", "metadata": {}}) == "" and SW.said({"gid": "a99"}) == "", None)
    LINES = ("waits for PR 12", "this item waits for the freeze", "PR 12 waits for the freeze", "waiting on Robin", "waiting for CI", "until the PR merges", "after PR 12 releases", "after the PR is released", "until the release releases", "after PR 12 merges", "until PR 12 merges", "blocked on the release", "waits for the PR", "waiting on PR 12 to merge", "once it lands", "until acme/widget#12 is merged")
    check("1 the phrases the board and the save check share", all(SW.said({"gid": "a99", "metadata": {"next": f"worker-a: {x}"}}) for x in LINES), [x for x in LINES if not SW.said({"gid": "a99", "metadata": {"next": f"worker-a: {x}"}})])
    NOT = ("ship the fix", "check whether the test waits for the lock", "the job waits for a lock", "merge it and release it", "run the release script", "no waiting for a slot", "after review, merge", "until true is a shell loop",
           "fix the loop that waits for input", "add a test that waits for the timer", "make sure it waits for the lock", "after the refactor make sure the mutex releases on error", "run the job until the lock releases")
    check("1 plain steps and look-alikes pass", not any(SW.said({"gid": "a99", "metadata": {"next": f"worker-a: {x}"}}) for x in NOT), [x for x in NOT if SW.said({"gid": "a99", "metadata": {"next": f"worker-a: {x}"}})])

    # ================================================================ 2. the home page
    b = board()
    L = lists_of(b)
    WAITS, PLAIN = {2, 3, 4, 5, 12}, {1, 6, 7, 10, 13}
    check("2 every item whose line waits is under Waiting and none is on an agent", WAITS <= set(L["waiting"]) and not (WAITS & set(L["agents"])), L)
    check("2 a plain item, a negation and a code span stay on an agent", PLAIN <= set(L["agents"]), L)
    check("2 an item on the owner's move is not moved, and a stored wait stays a wait", 8 in L["your-move"] and 9 in L["waiting"] and 9 not in L["agents"], L)
    pair = {int(r["gid"][1:]): (r, m) for ps in b.home_lists().values() for r, m in ps}
    r2, m2 = pair[2]
    check("2 the wait is named on the row", "waiting for the release of PR 12" in b.home_wait(r2, m2) and "waiting for the release of PR 12" in b.home_row(r2, m2, "waiting", named=True), b.home_wait(r2, m2))
    check("2 the mover is kept for when the wait ends", m2.state == MODEL.WAITING and m2.wait.said and m2.wait.mover == "worker-a" and m2.wait.event == "waiting for the release of PR 12", m2)
    check("2 the count cards follow", len(b.home_lists()["agents"]) == len(PLAIN) and len(b.home_lists()["waiting"]) == len(WAITS) + 3, {k: len(v) for k, v in b.home_lists().items()})
    check("2 nothing is written to an item", {p.name: p.read_bytes() for p in (T / "store/a").glob("*.json")} == BEFORE, None)

    # ================================================================ 3. the other readers
    check("3 the model line says it", MODEL.words(m2).startswith("model: waiting on what its next line says (waiting for the release of PR 12)") and "mover worker-a" in MODEL.words(m2), MODEL.words(m2))
    check("3 the wait's words (board.md, the brief) are the line", home.wait_words(m2) == "waiting for the release of PR 12" and home.wait_phrase(m2, "on") == "on waiting for the release of PR 12", (home.wait_words(m2), home.wait_phrase(m2, "on")))
    bm = board(md=True)
    Lm = lists_of(bm)
    check("3 board.md lists it under waiting too", WAITS <= set(Lm["waiting"]) and PLAIN <= set(Lm["agents"]), Lm)
    check("3 the items sheet's list word is waiting for it and agents for a plain item", client_reads_svc._item_list({**rd(2), "gid": "a2"}) == home.WAITING and client_reads_svc._item_list({**rd(1), "gid": "a1"}) == home.AGENTS
          and client_reads_svc._item_list({**rd(8), "gid": "a8"}) == home.YOUR_MOVE, (client_reads_svc._item_list({**rd(2), "gid": "a2"}),))

    # ================================================================ 4. Queued for release
    bq = board(rel=(10, 11, 8, 14))
    Lq = lists_of(bq)
    check("4 an item on an agent whose release runs is Queued for release only", 10 in Lq["release"] and 10 not in Lq["agents"] and 10 not in Lq["waiting"], Lq)
    check("4 an item that read waiting and whose release runs is Queued for release only, never Waiting nor On agent", 11 in Lq["release"] and 11 not in Lq["waiting"] and 11 not in Lq["agents"], Lq)
    check("4 an item that is not in the queue stays where it was", 2 in Lq["waiting"] and 1 in Lq["agents"] and 9 in Lq["waiting"], Lq)
    check("4 the owner's move is not taken into the queue", 8 in Lq["your-move"] and 8 not in Lq["release"], Lq)
    pq = {int(r["gid"][1:]): (r, m) for ps in bq.home_lists().values() for r, m in ps}
    r11, m11 = pq[11]
    html = bq.home_row(r11, m11, "release", named=True)
    check("4 the row of a waiting item in the queue names no session", "worker-a" not in html and "no mover" not in html.lower(), html[:600])
    r14, m14 = pq[14]
    h14 = bq.home_row(r14, m14, "release", named=True)
    check("4 an item with no mover in the queue is under Queued for release and its row names no session", 14 in Lq["release"] and 14 not in Lq["waiting"] and 'class="ir-who"' not in h14 and 'class="ir-link"' in h14, h14[:600])
    check("4 the state kind of such an item is the release's, of a plain waiting one the wait's", bq.state_kind(rd(11) | {"gid": "a11"}) == bq.state_kind(rd(10) | {"gid": "a10"}) and bq.state_kind(rd(2) | {"gid": "a2"}) != bq.state_kind(rd(11) | {"gid": "a11"}), (bq.state_kind(rd(11) | {"gid": "a11"}), bq.state_kind(rd(2) | {"gid": "a2"})))
    check("4 with no release running the lists are the same as without the rule", lists_of(board())["release"] == [], lists_of(board())["release"])

    print(f"{len(ran) - len(fails)}/{len(ran)} checks passed")
    sys.exit(1 if fails else 0)


def part_lock_reads():
    """A write's `said` reads the long transcript on this box BEFORE the item lock; under it only what was appended since."""
    import builtins, io, json, logging, os, pathlib, re, sys, threading
    SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
    import _scratch, _instance
    tmp = _scratch.mkdtemp(prefix="saidlock-"); T = pathlib.Path(tmp)
    toml = _instance.apply(_instance.base_toml())
    for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"), ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"),
                     ("project_touch", f"{tmp}/touch"), ("rules", f"{tmp}/RULES.md"), ("timezone", "Asia/Dubai")):
        toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
    toml = _instance.set_person(toml)
    toml, n = re.subn(r'(?m)^transcripts = .*$', f'transcripts = ["{tmp}/transcripts"]', toml); assert n == 1      # never the host's transcripts
    (T / "stackshot.toml").write_text(toml, encoding="utf-8")
    (T / "RULES.md").write_text("# rules\n\n" + "- a rule the connector serves, long enough to count as a rulebook.\n" * 20, encoding="utf-8")
    os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off", STACKSHOT_FLEET_DIR=f"{tmp}/fleet"); os.environ.pop("STACKSHOT_URL", None)
    os.environ.pop("CLAUDE_CODE_SESSION_ID", None)
    for d in ("store/a", "fleet/a", "state/anchor-hub", "brain/projects", "transcripts/-home-x"): (T / d).mkdir(parents=True)
    (T / "brain/projects/alpha.md").write_text("# alpha\n", encoding="utf-8")
    sys.path.insert(0, STACK); sys.path.insert(0, os.path.join(STACK, "tools")); logging.disable(logging.INFO)
    from stackshot.web import server  # noqa: F401  (wires the services)
    from stackshot.model import said
    from stackshot.service import create, update, writes

    fails = []; ran = []
    def check(name, cond, got=None):
        ran.append(name)
        if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:900]}" if got is not None else ""))

    def uid(n): return f"00000000-0000-4000-8000-{n:012d}"
    SESS, FILLER = uid(1), 3000
    WORDS = "yes, send the refund of 12 dollars"      # line uid(10) says it from the start; uid(11), the one the write cites, is appended later
    def user(n, text): return json.dumps({"type": "user", "uuid": uid(n), "origin": {"kind": "human"}, "message": {"role": "user", "content": text}, "timestamp": "2026-11-01T01:00:00Z"}) + "\n"
    def asst(n): return json.dumps({"type": "assistant", "uuid": uid(n), "message": {"role": "assistant", "content": [{"type": "text", "text": "working"}]}, "timestamp": "2026-11-01T01:00:00Z"}) + "\n"
    path = T / "transcripts/-home-x" / f"{SESS}.jsonl"
    path.write_text(user(10, WORDS) + "".join(asst(100 + i) for i in range(FILLER)), encoding="utf-8")

    gid, _ = create.create_item("[home] a new thing to do", "- A thing\n- It lives here\n- Done when done", "projects/alpha", SESS, next="home-owner: look", mover=SESS)

    read = []      # every line of the transcript any reader takes, in order
    class Counting:
        def __init__(self, f): self.f = f
        def __enter__(self): return self
        def __exit__(self, *a): self.f.close()
        def __getattr__(self, name): return getattr(self.f, name)
        def __iter__(self):
            for line in self.f:
                read.append(line); yield line
    real_open = builtins.open
    def counting_open(file, *a, **kw):
        f = real_open(file, *a, **kw)
        return Counting(f) if str(file) == str(path) else f

    preread_done = threading.Event(); real_preread = update.said_preread
    def preread(call):
        real_preread(call); preread_done.set()
    out = {}
    def write():
        try: out["reply"] = update.update_item(gid, said=[{"tag": "Acked-by", "quote": "refund of 12 dollars", "msg": uid(11), "session": SESS}], sender=SESS)
        except Exception as e: out["error"] = str(e)
        finally: preread_done.set()

    update.said_preread = preread; builtins.open = io.open = counting_open
    try:
        with writes.ITEM_LOCK:      # another write holds the lock for as long as this block runs
            t = threading.Thread(target=write, daemon=True); t.start()
            preread_done.wait(30)
            early = len(read)
            check("the whole transcript is read while another write holds the item lock", early > FILLER and not out, (early, out))
            with real_open(path, "a", encoding="utf-8") as f: f.write(user(11, "again: " + WORDS))     # the message the write cites lands after the first read
            read.clear()
        t.join(30)
    finally:
        update.said_preread = real_preread; builtins.open = io.open = real_open
    check("the write goes through", not t.is_alive() and "reply" in out, out)
    check("under the lock only the appended line is read", 0 < len(read) <= 2, len(read))
    stored = (update._load(gid).get("metadata") or {}).get("said") or []
    if isinstance(stored, str): stored = json.loads(stored)
    check("and the cited message, appended after the first read, is found and stored checked", [(e.get("msg"), e.get("checked")) for e in stored] == [(uid(11), True)], stored)

    with said.kept_scans():
        check("a kept scan: an entry not there yet is not found", said.find_entry(path, uid(12)) is None)
        with real_open(path, "a", encoding="utf-8") as f: f.write(user(12, "one more")[:40])
        check("a kept scan: a half-written last line is not an entry", said.find_entry(path, uid(12)) is None)
        with real_open(path, "a", encoding="utf-8") as f: f.write(user(12, "one more")[40:])
        check("a kept scan: once the line is whole it is found", (said.find_entry(path, uid(12)) or {}).get("uuid") == uid(12))
        check("a kept scan: the words are found", said.find_by_quote(path, "refund of 12 dollars") == uid(11))
        other = path.with_suffix(".new"); other.write_text(user(13, WORDS) + "x" * path.stat().st_size + "\n", encoding="utf-8"); os.replace(other, path)
        check("a kept scan: a file replaced by another is read from its start", said.find_by_quote(path, "refund of 12 dollars") == uid(13))
        path.write_text(user(14, WORDS), encoding="utf-8")
        check("a kept scan: a file cut shorter is read from its start", said.find_by_quote(path, "refund of 12 dollars") == uid(14))

    print(("ok" if not fails else "FAILED") + f": said_lock_reads scenario, {len(ran)} checks" + (f", {len(fails)} failed" if fails else "")); sys.stdout.flush(); os._exit(1 if fails else 0)


_parts.main(__file__, "said_lines", [("acted", part_acted, []), ("lock_reads", part_lock_reads, []), ("board_answer", part_board_answer, []), ("unverified_log", part_unverified_log, []), ("vouch", part_vouch, []), ("wait", part_wait, [])])
