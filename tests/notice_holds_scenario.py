"""Notices a queue or a page holds back: a stale one dropped before delivery, one held while the registry cannot be read and a job alert for another board.

Each part below was a suite of its own; tests/_parts.py runs each in a child process of its own (a fresh interpreter, scratch folder and config), so no part sees another's state.

    tests/run-suite notice_holds  -> exit 0 / 1"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _parts


def part_stale_notice():
    """Scenario test for the screen a queued notice passes before delivery (stackshot/fleet/stale_notice.py) — fixture data, no live store, no network, no server.

The rule: a stall, wake, wait-ended or hand-off notice that waited in a queue is dropped when it is no longer true (its item closed, was parked again or has
another mover), when it is older than [client] stale_notice_hours, and when a newer one says the same; a notice that is still true is delivered, and a message
another session wrote is never touched.

Covers: 1. the shapes the screen recognizes (and the ones it leaves alone); 2. the screen itself: a closed item, a re-parked item, a moved item, a duplicate and an
over-age line each dropped, a still-true line kept, an unreadable item kept, the config key and its 0; 3. the per-session push queue (`push.flush`): stale lines
dropped before anything is sent, the rest sent as one turn, a queue of stale lines removed, and a queue for a session that is not live pruned; 4. the inbox
(`inbox.take`): stale lines dropped and their files removed, a line that waits past the cutoff for nobody removed, a session's message left waiting.

    tests/run-suite notice_holds        → exit 0 / 1"""
    import json, os, re, sys, pathlib, logging, time

    SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
    import _scratch, _instance, _stored_roles
    tmp = _scratch.mkdtemp(prefix="stalenotice-"); T = pathlib.Path(tmp)
    toml = _instance.apply(_instance.base_toml())
    for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"), ("fleet_names", f"{tmp}/names.tsv"),
                     ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"), ("session_links", f"{tmp}/sala"), ("project_touch", f"{tmp}/touch"), ("timezone", "Asia/Dubai"), ("base_url", "https://stackshot.test")):
        toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
    toml, n = re.subn(r'(?m)^prefixes = .*$', 'prefixes = ["[work] ", "[home] "]', toml); assert n == 1
    toml, n = re.subn(r"(?m)^ui_open = (true|false)", "ui_open = false", toml); assert n == 1
    toml, n = re.subn(r"(?m)^emails = .*$", 'emails = ["you@example.com"]', toml); assert n == 1
    (T / "stackshot.toml").write_text(toml, encoding="utf-8")
    os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", ANCHOR_PUSH_SOURCE="msg", PUSH_INBOX_WAIT="0")
    for k in ("STACKSHOT_FLEET_DIR", "STACKSHOT_URL", "STACKSHOT_AUTH", "BOARD_MCP_AUTH"): os.environ.pop(k, None)
    for d in ("store/g", "state", "secrets", "brain/projects"): (T / d).mkdir(parents=True)
    (T / "names.tsv").write_text("# hostname\tfleet\tletter\nbox-a\ttestbox\ta\n")
    sys.path.insert(0, STACK); logging.disable(logging.WARNING)
    fails = []; ran = []
    def check(name, cond, got=None):
        ran.append(name)
        if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:600]}" if got is not None else ""))

    from stackshot.core import config as cfg
    from stackshot.fleet import inbox, push, stale_notice as sn
    from stackshot.model import model as _model
    pathlib.Path(push.A).mkdir(parents=True, exist_ok=True)      # the hub state directory the push queue lives in

    NOW = 1_800_000_000.0
    H = 3600.0
    B = "board" + "#"                                                                     # the shown form of an item id, built so no literal id stands in this file
    def put_item(n, status="open", **meta):
        (T / "store/g" / f"{n}.json").write_text(json.dumps({"id": f"g{n}", "status": status, "subject": f"item {n}", "metadata": meta}), encoding="utf-8")
    BUILDER, MAIN = "box-a-builder", "box-a-main"
    put_item(1, phase="alive", mover=BUILDER, needs=[])                                  # open, the builder's: every "still yours" notice about it is true
    put_item(2, status="completed")                                                       # closed since
    put_item(3, phase="waiting", hold=True, mover=BUILDER, wake="2099-01-01")             # parked again since
    put_item(4, phase="alive", mover=MAIN, needs=[])                                      # another mover now
    put_item(5, phase="alive", mover=MAIN, needs=[BUILDER])                               # another mover, but the builder is named in its needs
    put_item(6, phase="alive")                                                            # no stored mover: the screen cannot tell, so it keeps the line
    put_item(7, phase="waiting", mover=BUILDER, after=["g1"])                             # waiting behind another item: "still after" is that wait's own wording
    put_item(8, phase="alive", mover=BUILDER, needs=[])
    put_item(9, phase="alive", mover=MAIN, then=BUILDER)                                  # the builder takes it after: still its notice
    put_item(10, phase="alive", mover="gone-session", needs=[])                          # the queue key of the pane that is not live below

    OWNER = _model.item_person().name
    put_item(11, phase="alive", mover=OWNER, needs=["decision"])                         # the owner moves it: its notices go to the project's builder, who is neither its mover, its then nor in its needs
    put_item(12, phase="alive", mover="none", needs=[])                                   # no one moves it
    put_item(13, phase="alive", mover="other-session", then=MAIN, needs=["decision"])     # a different session moves it, the builder is nowhere in it
    put_item(14, phase="alive", hold=True, mover=BUILDER, needs=[])                       # held, though its phase is not "waiting"

    def stall(n): return f"[stackshot] you have had no turn running for 10 minutes and this is still yours: {B}{n} item {n} (proj). Work it, hand it on or close it. → https://board.example/items/{n}"
    def woke(n): return f"[stackshot] {B}{n} woke (wake 2026-11-07T09:00), back in its lane (your call, by its needs): item {n} (proj). It comes to you as its mover: act on it"
    def yours(n): return f"[stackshot] {B}{n} is yours now: its wake 2026-11-09T10:00 came. item {n} → https://board.example/items/{n}"
    def ended(*ns): return "[stackshot] 2 items are yours now, their waits ended:\n" + "\n".join(f"- {B}{n}: its wait ended. item {n}" for n in ns)
    def untaken(n): return f"[stackshot] a hand-off of yours was not taken: {B}{n} item {n} (proj) was handed to a pane that has no turn running"
    def came(n): return f"[stackshot] it came to you: {B}{n} item {n} (proj): the session it was handed to did not take it"
    def row(text, age_h=0.1, **kw): return {"text": text, "ts": NOW - age_h * H, "from": "stackshot", **kw}

    # ================================================================= 1. what the screen recognizes
    kinds = {"stall": stall(1), "wake": woke(1), "wake ": yours(1), "wake  ": ended(1, 2), "handoff-sender": untaken(1), "handoff": came(1)}
    for k, t in kinds.items():
        check(f"classify: {k.strip()} notice", sn.classify(t)[0] == k.strip(), sn.classify(t))
    check("classify: a front agent's mark before the head is read", sn.classify("[for the owner] " + stall(1))[0] == "stall")
    check("classify: the items it names, once each, as shown", sn.classify(ended(1, 2)) == ("wake", [f"{B}1", f"{B}2"]), sn.classify(ended(1, 2)))
    check("classify: an item it is only queued behind is not what it is about", sn.classify(f"[stackshot] {B}7 woke (wake 2026-11-07): still after {B}1, {B}9, out of the queue until it closes")[1] == [f"{B}7"])
    check("classify: a message another session wrote is no notice (even with the same words)", sn.classify("[stackshot message] from box-a-main\n" + stall(1))[0] == "")
    check("classify: an anchor notice and plain text are no notice", sn.classify("[anchor] 2 queued earlier") == ("", []) and sn.classify("hello") == ("", []))

    # ================================================================= 2. the screen
    def screened(rows, rec=(BUILDER,), **kw):
        keep, dropped = sn.screen(rows, list(rec), now=NOW, **kw)
        return keep, {rows.index(r): w for r, w in dropped}
    rows = [row(stall(1)), row(stall(2)), row(woke(3)), row(stall(4)), row(stall(5)), row(stall(6)), row(woke(1), age_h=7), row(untaken(2)), row(yours(9))]
    keep, why = screened(rows)
    check("screen: a still-true stall notice is kept", rows[0] in keep and 0 not in why, why)
    check("screen: a closed item's notice is dropped", why.get(1) == "its item is closed", why)
    check("screen: a re-parked item's wake notice is dropped", why.get(2) == "its item was parked again", why)
    check("screen: a notice about an item another session moves is dropped", why.get(3) == "its item has another mover now", why)
    check("screen: …unless the recipient is named in its needs, or is its then", rows[4] in keep and rows[8] in keep, why)
    check("screen: an item with no stored mover keeps its notice (it cannot be told)", rows[5] in keep, why)
    check("screen: a notice past the cutoff is dropped, whatever its item says", why.get(6) == "older than 6 hours", why)
    check("screen: a hand-off that was not taken is dropped when its item closed", why.get(7) == "its item is closed", why)
    keep, why = screened([row(untaken(4))])
    check("screen: …but not for a mover that is not the recipient (it is the sender who is told)", len(keep) == 1 and not why, why)
    keep, why = screened([row(untaken(3))])
    check("screen: …nor for a parked item (the sender is still told the hand-off failed)", len(keep) == 1 and not why, why)
    keep, why = screened([row(f"[stackshot] {B}7 woke (wake 2026-11-07): still after {B}1, out of the queue until it closes")])
    check("screen: a wake that says the item is still queued behind another is true while it waits", len(keep) == 1 and not why, why)
    keep, why = screened([row(yours(7))])
    check("screen: …and the same item without that wording, parked again, is dropped", not keep and why.get(0) == "its item was parked again", why)
    keep, why = screened([row(ended(2, 3))])
    check("screen: a batch whose items have all gone stale is dropped", not keep and 0 in why, why)
    keep, why = screened([row(ended(2, 1))])
    check("screen: a batch with one item still true is delivered whole", len(keep) == 1 and not why, why)
    keep, why = screened([row(stall(99))])
    check("screen: an item the store does not hold keeps its notice", len(keep) == 1 and not why, why)

    keep, why = screened([row(woke(11)), row(stall(11)), row(woke(12)), row(stall(12))])
    check("screen: an item the owner moves, or no one, keeps its notices of every kind for the project's builder (the model sends them to it, the screen cannot tell)", len(keep) == 4 and not why, (keep, why))
    keep, why = screened([row(woke(13)), row(stall(13))])
    check("screen: an item a different session moves still drops its notices (the owner check is not a blanket keep)", not keep and set(why.values()) == {"its item has another mover now"}, (keep, why))
    keep, why = screened([row(woke(14))])
    check("screen: an item with a hold is parked again whatever its phase says", not keep and why.get(0) == "its item was parked again", (keep, why))
    x, y, z = row(stall(1), age_h=3), row(stall(1), age_h=2, **{"from": "x"}), row(stall(1), age_h=1)
    keep, why = screened([x, y, z])
    check("screen: of three notices that say the same only the newest is kept, the two older ones collapse into it", keep == [z] and why == {0: "a newer notice says the same", 1: "a newer notice says the same"}, (keep, why))
    bad = {"text": stall(1), "t": "x"}
    keep, why = screened([bad])
    check("screen: a line whose time is no number is kept (its age is unreadable)", keep == [bad] and not why, (keep, why))
    check("screen: …and is not expired", sn.expired(bad, now=NOW) is False and sn.expired({"text": stall(1), "ts": []}, now=NOW) is False)
    keep, why = sn.screen([row(stall(4)), row(woke(3)), row(stall(2))], [], now=NOW)
    check("screen: with no recipient named, a moved item's notice is kept (there is nothing to compare), a parked or closed one is still dropped", [r["text"] for r in keep] == [stall(4)] and len(why) == 2, (keep, why))

    a, b, c = row(stall(1), age_h=3), row(stall(8), age_h=2), row(stall(1), age_h=1)
    keep, why = screened([a, b, c])
    check("screen: of two notices about the same item the newest is kept, the older collapses into it", keep == [b, c] and why == {0: "a newer notice says the same"}, (keep, why))
    keep, why = screened([row(stall(1)), row(woke(1))])
    check("screen: a stall and a wake notice about one item are two different notices", len(keep) == 2 and not why, why)
    keep, why = screened([row(stall(1), age_h=5.9)])
    check("screen: just inside the cutoff is delivered", len(keep) == 1, why)
    keep, why = screened([row(stall(1), age_h=500)], hours_=0)
    check("screen: a cutoff of 0 turns the expiry off", len(keep) == 1 and not why, why)
    keep, why = screened([row(stall(2), age_h=500)], hours_=0)
    check("screen: …the state checks stay", not keep and why.get(0) == "its item is closed", why)
    old_msg = row(f"[stackshot message] from box-a-main · 2026-10-14 18:04\n{B}2 is done", age_h=900)
    keep, why = screened([old_msg])
    check("screen: a session's message is never dropped, however old or whatever it names", keep == [old_msg] and not why, why)
    cfg.CFG.setdefault("client", {})["stale_notice_hours"] = 1
    keep, why = screened([row(stall(1), age_h=2)], hours_=None)
    check("screen: [client] stale_notice_hours sets the cutoff", not keep and "older than 1 hours" in why.get(0, ""), why)
    cfg.CFG["client"]["stale_notice_hours"] = "soon"
    check("screen: a value that is no number is the default", sn.hours() == sn.DEFAULT_HOURS)
    cfg.CFG["client"]["stale_notice_hours"] = -3
    check("screen: a negative value is the default", sn.hours() == sn.DEFAULT_HOURS)
    cfg.CFG["client"].pop("stale_notice_hours"); check("screen: unset is the default, 6 hours", sn.hours() == 6.0)
    check("screen: a recipient is compared by name whatever the case, with no registry to read", sn.screen([row(stall(1))], [BUILDER.upper()], now=NOW)[0] != [])
    check("screen: the example config sets the key to the default", re.search(r"(?m)^stale_notice_hours = 6 ", pathlib.Path(STACK, "stackshot.example.toml").read_text(encoding="utf-8")) is not None)

    # ================================================================= 3. the push queue
    Q = pathlib.Path(push.Q)
    sent = []
    push.resolve = lambda name: "sock"; push.send = lambda sock, text: sent.append(text) or True
    def qrows(name, rows):
        Q.mkdir(parents=True, exist_ok=True)
        (Q / f"{name}.jsonl").write_text("".join(json.dumps({"t": time.time() - r[1] * H, "text": r[0], "from": "stackshot"}) + "\n" for r in rows), encoding="utf-8")
    qrows(BUILDER, [(stall(1), 3), (stall(2), 2), (woke(3), 2), (stall(1), 1), (yours(1), 8), (f"[stackshot message] from box-a-main\nplease look at {B}2", 900)])
    rc = push.flush(BUILDER)
    text = sent[-1] if sent else ""
    check("flush: the queue is delivered", rc == 0 and len(sent) == 1, (rc, sent))
    check("flush: …as one turn of what is still true: the newest stall notice and the session's message", text.startswith("[stackshot] 2 queued earlier:\n") and text.count(stall(1)) == 1 and f"please look at {B}2" in text, text)
    check("flush: …without the closed item's, the parked item's, the older duplicate's and the over-age line", f"{B}2 item" not in text and f"{B}3" not in text and "is yours now" not in text, text)
    check("flush: the queue file is gone once sent", not (Q / f"{BUILDER}.jsonl").exists())
    sent.clear()
    qrows(BUILDER, [(stall(2), 1), (woke(3), 1)])
    rc = push.flush(BUILDER)
    check("flush: a queue of stale lines sends nothing, and its file is removed", rc == 0 and sent == [] and not (Q / f"{BUILDER}.jsonl").exists(), (rc, sent))
    push.resolve = lambda name: ""
    qrows("gone-session", [(stall(2), 1), (stall(10), 30), (stall(10), 1)])
    rc = push.flush("gone-session")
    left = [json.loads(l)["text"] for l in (Q / "gone-session.jsonl").read_text().splitlines()] if (Q / "gone-session.jsonl").exists() else None
    check("flush: a session that is not live keeps the lines that are still true, and loses the others", rc == 3 and left == [stall(10)], (rc, left))
    push.enqueue("gone-session", stall(1))
    check("enqueue: a line is appended to a pruned queue", len((Q / "gone-session.jsonl").read_text().splitlines()) == 2)

    push.resolve = lambda name: "sock"; sent.clear()
    qrows(BUILDER, [(woke(11), 1), (stall(12), 1), (stall(13), 1)])
    rc = push.flush(BUILDER)
    text = sent[-1] if sent else ""
    check("flush: the owner's and no one's items keep their notices for the builder, a different session's item loses its own", rc == 0 and woke(11) in text and stall(12) in text and stall(13) not in text, (rc, text))
    sent.clear()
    qrows("", [(stall(4), 1), (stall(2), 1)])
    rc = push.flush("")
    check("flush: a queue with no session name keeps the moved item's notice (nothing to compare it with) and drops the closed one's", rc == 0 and len(sent) == 1 and stall(4) in sent[0] and stall(2) not in sent[0], (rc, sent))
    sent.clear()
    qrows(BUILDER, [(stall(1), 3), (stall(1), 2), (stall(1), 1)])
    push.flush(BUILDER)
    check("flush: three identical notices go out as one", len(sent) == 1 and sent[-1].count(stall(1)) == 1, sent)
    import contextlib, io
    qrows(BUILDER, [(stall(1), 1), (stall(2), 1)])
    out = io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
        push.flush(BUILDER)
    check("flush: the reason a line was dropped is printed on stdout, where the sender's retry logs it", f"dropped a stale notice for {BUILDER}: its item is closed" in out.getvalue(), out.getvalue())
    push.resolve = lambda name: ""

    # ================================================================= 4. the inbox
    LIVE = {"11111111-1111-4111-8111-111111111111": BUILDER}
    U = next(iter(LIVE))
    def waiting(): return sorted(p.name for p in (T / "state/inbox/msg").glob("*.json"))
    i_ok = inbox.put(BUILDER, stall(1), "msg", now=NOW - 600, sender="stackshot")
    i_closed = inbox.put(BUILDER, stall(2), "msg", now=NOW - 500, sender="stackshot")
    i_dup_old = inbox.put(BUILDER, woke(8), "msg", now=NOW - 400, sender="stackshot")
    i_dup_new = inbox.put(BUILDER, woke(8), "msg", now=NOW - 300, sender="stackshot")
    i_msg = inbox.put(BUILDER, f"[stackshot message] from box-a-main\n{B}2 is done", "msg", now=NOW - 900 * H, sender="box-a-main")
    i_old_away = inbox.put("box-a-away", stall(1), "msg", now=NOW - 30 * H, sender="stackshot")           # waits for a session that is not live, past the cutoff
    i_new_away = inbox.put("box-a-away", stall(1), "msg", now=NOW - 60, sender="stackshot")
    tk = inbox.take(LIVE, known={U}, only_src="msg", now=NOW)
    ids = tk[0]["ids"] if tk else []
    check("take: what is still true and the session's message are handed out together", len(tk) == 1 and set(ids) == {i_ok, i_dup_new, i_msg}, tk)
    check("take: the closed item's notice and the older duplicate are not in the text", f"{B}2 item" not in tk[0]["text"] and tk[0]["text"].count(f"{B}8") == 1, tk and tk[0]["text"])
    check("take: they are removed, not only skipped", not any(f"{i}.json" in waiting() for i in (i_closed, i_dup_old)), waiting())
    check("take: a notice that waited past the cutoff for a session that is not live is removed", f"{i_old_away}.json" not in waiting(), waiting())
    check("take: a fresh one for that session keeps waiting", f"{i_new_away}.json" in waiting(), waiting())
    inbox.ack(ids)
    check("take: the confirmed lines go, the one for the absent session stays", waiting() == [f"{i_new_away}.json"], waiting())
    i_msg_old = inbox.put("box-a-away", f"[stackshot message] from box-a-main\n{B}2 is done", "msg", now=NOW - 900 * H, sender="box-a-main")
    inbox.take(LIVE, known={U}, only_src="msg", now=NOW)
    check("take: a session's old message keeps waiting for its session (no expiry for it)", f"{i_msg_old}.json" in waiting(), waiting())
    i_all = inbox.put(BUILDER, stall(3), "msg", now=NOW - 60, sender="stackshot")
    check("take: a session whose every line is stale is handed nothing", inbox.take(LIVE, known={U}, only_src="msg", now=NOW) == [] and f"{i_all}.json" not in waiting(), waiting())

    U2 = "22222222-2222-4222-8222-222222222222"                                    # a live session with no name
    i_own = inbox.put(U2, woke(11), "msg", now=NOW - 60, sender="stackshot")
    i_mv = inbox.put(U2, stall(13), "msg", now=NOW - 50, sender="stackshot")
    tk = inbox.take({U2: ""}, known={U2}, only_src="msg", now=NOW)
    check("take: a session with no name is handed the owner-moved item's notice and loses the other session's", len(tk) == 1 and tk[0]["ids"] == [i_own] and f"{i_mv}.json" not in waiting(), (tk, waiting()))
    inbox.ack(tk[0]["ids"] if tk else [])

    print(f"{len(ran) - len(fails)}/{len(ran)} checks passed")
    sys.exit(1 if fails else 0)


def part_page_notice_held():
    """Scenario test for the hold decision of a page's notice when the session registry cannot be read for a moment — fixture data, no live store, no network, no server process
(the hub's send is called in-process, delivery is stubbed, the registry is a fixture file in a temporary directory, never the host's).

A page's notices are the router's to rule: the hub holds one for the router (`Hub.send`, router_live.holds) when the session the route names is the page's notice address.
The route names the session by its permanent id (anchors.routes puts every address through anchors.canonical), and `holds` puts the route's session and the page's
notice address through the same canonical form again. While the registry reads empty (the copy of it on a server box being replaced, a torn read) the two sides were
put through different rules: the route's permanent id stayed an id, the page's name became the name's transcript id, the two differed, and the notice went straight
to the session instead of being held.

Covers: a notice on a page whose route names the keeper by its permanent id is held for the router, with the registry readable and with it gone; the same notice through
a burst's follow-up and through the unreadable-anchor warning; a route that names another session (a builder) is delivered to it with the registry gone as with it
readable; a route whose keeper was replaced on the page since the routes were made (the page names another session now) is not held, with the registry gone as with it readable.

    tests/run-suite notice_holds        → exit 0 / 1"""
    import json, os, re, sys, pathlib, logging, types
    SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
    import _scratch, _instance, _stored_roles
    tmp = _scratch.mkdtemp(prefix="pnheld-"); T = pathlib.Path(tmp)
    toml = _instance.apply(_instance.base_toml())
    toml = toml.replace('session_links = ""', f'session_links = "{tmp}/sala"', 1); assert f'session_links = "{tmp}/sala"' in toml   # the fixture registry, never the host's store
    for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"),
                     ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"), ("project_touch", f"{tmp}/touch"), ("rules", f"{tmp}/RULES.md"), ("timezone", "Asia/Dubai")):
        toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
    toml, n = re.subn(r'(?m)^prefixes = .*$', 'prefixes = ["[work] ", "[home] "]', toml); assert n == 1
    (T / "stackshot.toml").write_text(toml, encoding="utf-8")
    (T / "RULES.md").write_text("# rules\n\n" + "- a rule the connector serves, long enough to count as a rulebook.\n" * 20, encoding="utf-8")
    os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off", STACKSHOT_FLEET_DIR=f"{tmp}/fleet"); os.environ.pop("STACKSHOT_URL", None)
    os.environ.pop("CLAUDE_CODE_SESSION_ID", None)
    for d in ("store/a", "fleet/a", "brain/projects", "sala/a"): (T / d).mkdir(parents=True)
    SALA = T / "sala/a/session-registry.json"

    def uid(n): return f"00000000-0000-4000-8000-{n:012d}"
    PERM = {"main": uid(101), "builder": uid(102), "other": uid(103)}          # the permanent ids
    TRANS = {"main": uid(201), "builder": uid(202), "other": uid(203)}         # the transcripts the panes run now
    NAME = {"main": "alpha-main", "builder": "alpha-builder", "other": "beta-main"}
    def row(k):
        return {"id": PERM[k], "name": NAME[k], "aliases": [], "project": None, "project_key": None, "role": None, "lane": "max", "model": "opus", "effort": "medium", "pane": NAME[k],
                "cwd": "/work/dir", "state": "live", "created": "2026-10-21T21:00:00Z", "retired_at": None, "transcripts": [{"id": TRANS[k], "machine": "a", "at": "2026-10-21T21:00:00Z", "why": "import"}]}
    def put_registry():
        tmp_ = SALA.with_name(".r.tmp"); tmp_.write_text(json.dumps({"schema": 1, "machine": "a", "written": "2026-10-22T07:00:00Z", "sessions": {PERM[k]: row(k) for k in PERM}}), encoding="utf-8"); os.replace(tmp_, SALA)
    def drop_registry(): SALA.unlink(missing_ok=True)      # what a reader sees while another process replaces the copy of it
    (T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "testbox", "claude": "1.0.0", "online": {"ok": True}}))
    (T / "fleet/a/sessions.json").write_text(json.dumps({TRANS[k]: {"name": NAME[k], "machine": "a", "url": "", "seen": "2026-10-22T07:00:00Z"} for k in TRANS}))
    (T / "store/next-id").write_text("10"); (T / "store/anchors.json").write_text("{}")
    def page(rel, front):
        q = T / "brain" / rel; q.parent.mkdir(parents=True, exist_ok=True); q.write_text("---\n" + front + "\n---\n\n# x\n", encoding="utf-8")
    page("projects/alpha.md", "type: project\ntitle: Alpha\ndisplay-name: alpha-main\nkeeper: alpha-main\nagents:\n  alpha-main: talks to the owner\n  background:\n    alpha-builder: builds and merges\nstatus: active")
    page("projects/beta.md", "type: project\ntitle: Beta\ndisplay-name: beta-main\nkeeper: beta-main\nagents:\n  beta-main: talks to the owner\nstatus: active")
    sys.path.insert(0, STACK); logging.disable(logging.INFO)
    fails = []; ran = []
    def check(name, cond, got=None):
        ran.append(name)
        if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:600]}" if got is not None else ""))

    from stackshot.projects import pages as p
    p.cmd_registry(quiet=True); _stored_roles.backfill(T / "store")
    from stackshot.fleet import sessions_registry as sr
    from stackshot.anchors import anchors as A
    from stackshot.router import routing
    from stackshot.router import router_live as live
    from stackshot.anchors.anchorhub import core
    sr.TTL = 0          # the directory is looked at on every call here: the test removes and rewrites the registry at once (production trusts a look for a second)
    put_registry(); sr.reset()

    hub = core.Hub(); out = []
    hub.deliver = lambda anchor, session, text: out.append((anchor, session, text)); hub.write_status = lambda: None
    ev = types.SimpleNamespace(label="Slack anchor", who="Dana", url="https://u/1", text="a notice", etype="", head="", author="")
    def route(session, project="projects/alpha"): return [{"project": project, "session": session, "target": "project-wide", "pilot": True, "filter": ""}]
    def sent(anchor, session, project="projects/alpha", routes=None):
        """One notice through Hub.send; (the deliveries it made, the routing line it wrote)."""
        out.clear(); core._ROUTES.clear(); core._ROUTES[anchor] = routes or route(session, project)
        hub.send(anchor, session, f"[anchor] a notice on {anchor}", ev, "a notice")
        return list(out), routing.read(project)[-1]

    check("the page's notice address is the name line, the route names it by its permanent id", A.notice_name("projects/alpha") == "alpha-main" and A.canonical("alpha-main") == PERM["main"], A.canonical("alpha-main"))
    d, n = sent("slack:C0000000001", PERM["main"])
    check("registry readable: the keeper's notice is held for the router, delivered to nobody", d == [] and n["live"] is True and n["to"] == "", (d, n))
    check("registry readable: holds() agrees", live.holds("projects/alpha", PERM["main"]) is True)

    drop_registry(); sr.reset()
    check("the registry reads empty now (no row resolves)", not sr.available() and sr.resolve("alpha-main") is None)
    check("registry gone: holds() still says the keeper's permanent id is the page's notice address", live.holds("projects/alpha", PERM["main"]) is True)
    d, n = sent("slack:C0000000002", PERM["main"])
    check("registry gone: the keeper's notice is held for the router, delivered to nobody", d == [] and n["live"] is True and n["to"] == "", (d, n))
    d, n = sent("slack:C0000000003", PERM["main"])
    check("registry gone: held again for the next notice (nothing is learned from the first)", d == [] and n["live"] is True and n["to"] == "", (d, n))

    # the follow-up of a burst and the warning that an anchor cannot be read take the same decision
    core._ROUTES.clear(); core._ROUTES["slack:C0000000004"] = route(PERM["main"]); out.clear()
    hub.send_burst("slack:C0000000004", PERM["main"], {"count": 2, "last": ev, "kind": "slack", "etypes": [], "whos": [], "texts": [], "label": "Slack anchor", "first": 0, "last_at": 0})
    n = routing.read("projects/alpha")[-1]
    check("registry gone: a burst's follow-up is held for the router too", out == [] and n["live"] is True and n["to"] == "", (out, n))

    # a session that is not the page's notice address is delivered to, as ever
    put_registry(); sr.reset(); live.holds("projects/alpha", PERM["main"]); live.holds("projects/alpha", PERM["builder"]); live.holds("projects/beta", PERM["other"])     # one good read: the registry's names are known
    check("registry readable: the builder is delivered to", sent("slack:C0000000005", PERM["builder"], routes=[{"project": "projects/alpha", "session": PERM["builder"], "target": "", "pilot": False, "filter": ""}])[0][0][1] == PERM["builder"])
    check("registry readable: a pilot route that names the builder is not held (the builder is not the notice address)", live.holds("projects/alpha", PERM["builder"]) is False)
    drop_registry(); sr.reset()
    d, n = sent("slack:C0000000006", PERM["builder"], routes=[{"project": "projects/alpha", "session": PERM["builder"], "target": "", "pilot": True, "filter": ""}])
    check("registry gone: a pilot route that names the builder is delivered to the builder, not held", [x[1] for x in d] == [PERM["builder"]] and not n.get("live"), (d, n))
    check("registry gone: another page's keeper is not this page's notice address", live.holds("projects/alpha", PERM["other"]) is False and live.holds("projects/beta", PERM["other"]) is True)

    # the page names another keeper than the one the routes were made for
    put_registry(); sr.reset(); live.holds("projects/alpha", PERM["main"])
    page("projects/alpha.md", "type: project\ntitle: Alpha\ndisplay-name: beta-main\nkeeper: beta-main\nagents:\n  beta-main: talks to the owner\n  background:\n    alpha-builder: builds and merges\nstatus: active"); p.cmd_registry(quiet=True); _stored_roles.backfill(T / "store")
    check("registry readable: a route made for the old keeper is no longer the notice address", A.notice_name("projects/alpha") == "beta-main" and live.holds("projects/alpha", PERM["main"]) is False)
    drop_registry(); sr.reset()
    check("registry gone: the same", live.holds("projects/alpha", PERM["main"]) is False and live.holds("projects/alpha", PERM["other"]) is True)

    print(("ok" if not fails else "FAILED") + f": page_notice_held scenario, {len(ran)} checks" + (f", {len(fails)} failed" if fails else "")); sys.stdout.flush(); os._exit(1 if fails else 0)


def part_job_alert_other_board():
    """A failing job whose project lives on another board (service/job_alert.py `_jobalert_project`, fleet/client.py `job-failed` and `job-ok`) — fixture data, no live store, no network.

Two boards in one scratch folder: this one (`main-board`, the process's own config: projects/alpha live, projects/moved an ARCHIVED stub) and `side-board` (a folder of boards_dir whose own
projects-own.json holds projects/moved live). A failing job whose project is the stub, by its key or through the instance's `[job_alert.projects]` label map, must not be held as pending here (no item
could ever open: the stub is archived and the live page is the other board's): the call is refused at once with the board's name in the body (`board`), so the client sends it there. A project that is
live on this board still files here; a project no board holds keeps its old refusal; a held record whose project is on another board is logged once and stays; the board to file on is not stored in
the record, so the sweep reads it again. The client sends a refused job-failed to the board the server names, and a job-ok to every other board it can call.

    tests/run-suite notice_holds        → exit 0 / 1"""
    from _create_env import T, check, finish, json, time      # its import puts the checkout on the path
    import contextlib, io
    from stackshot.core import config as _cfg
    from stackshot.service import job_alert as _ja

    SIDE = T / "boards" / "side-board"
    for d in ("store", "state"): (SIDE / d).mkdir(parents=True)
    (SIDE / "stackshot.toml").write_text(f'[paths]\nstore = "{SIDE}/store"\nstate = "{SIDE}/state"\n\n[behind_frontdoor]\nboard_name = "side-board"\n', encoding="utf-8")
    OWN = SIDE / "state" / "projects-own.json"
    OWN.write_text(json.dumps({"projects": {"p1": {"key": "projects/moved", "retired": False}}, "by_key": {}}), encoding="utf-8")
    _cfg.CFG.setdefault("board_create", {})["boards_dir"] = str(T / "boards")

    (T / "brain/projects/moved.md").write_text("---\ntitle: Moved\nstatus: archived\nagents:\n  home-front: the front\n---\n\n# Moved\n")
    pj = json.loads((T / "store/projects.json").read_text())
    pj["pages"]["projects/moved"] = {**pj["pages"]["projects/alpha"], "title": "Moved", "name": "Moved", "status": "archived"}
    (T / "store/projects.json").write_text(json.dumps(pj))
    import _stored_roles
    _stored_roles.backfill(T / "store")
    _cfg.CFG.setdefault("job_alert", {})["projects"] = {"sala/moved": "projects/moved", "sala/alpha": "projects/alpha"}
    _cfg.CFG["job_alert"]["intervals"] = {"once.service": "once"}      # this one's item opens at once; every other unit waits out its grace period, pending
    NOW = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    PENDING = _cfg.state("job_alert")
    held = lambda: sorted(PENDING.glob("*.json")) if PENDING.is_dir() else []
    is_held = lambda unit: _ja._jobalert_pending_path(f"{unit} on box-a").exists()


    def failed(unit, project, host="box-a"):
        return _ja._jobalert_failed_post("a", {"unit": unit, "host": host, "time": NOW, "project": project})


    for label in ("sala/moved", "projects/moved"):
        code, got = failed("sweep.service", label)
        check(f"{label}: the stub is archived and the board holds the live page: refused at once, naming the board and its page key there", code == 409 and got.get("board") == "side-board" and got.get("project") == "projects/moved" and 'is on board side-board' in got.get("error", ""), (code, got))
        check(f"{label}: nothing is held as pending (no item could ever open here)", not is_held("sweep.service"), held())
    code, got = failed("once.service", "sala/moved")
    check("a one-shot unit of that project: the same refusal, no item", code == 409 and got.get("board") == "side-board" and not _ja._jobalert_open_items("once.service on box-a"), (code, got))

    # this board's own live project files here, as ever
    code, got = failed("once.service", "sala/alpha")
    check("a project live on this board opens its item here", code == 200 and got["action"] == "opened", (code, got))
    code, done = _ja._jobalert_ok_post("a", {"unit": "once.service", "host": "box-a", "time": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())})
    check("and the next good run closes it", code == 200 and done["closed"] == [got["item"]], (code, done))
    code, got = failed("tick.service", "projects/alpha")
    check("a project live on this board is held pending as ever", code == 200 and got["action"] == "pending" and is_held("tick.service"), (code, got))
    _ja._jobalert_pending_clear("tick.service on box-a")

    # a project no board holds: the old refusal, no board named
    code, got = failed("tick.service", "projects/nowhere")
    check("a project no board holds: the old 'no general project' refusal, no board", code == 409 and "board" not in got and "no general project is set" in got["error"], (code, got))
    _cfg.CFG["job_alert"]["fallback_project"] = "projects/alpha"
    code, got = failed("tick.service", "projects/nowhere")
    check("…and with a fallback set it is filed under it, as before", code == 200 and got["action"] == "pending", (code, got))
    code, got = failed("tick2.service", "sala/moved")
    check("a project another board holds is not sent to the fallback", code == 409 and got.get("board") == "side-board", (code, got))
    _ja._jobalert_pending_clear("tick.service on box-a")
    del _cfg.CFG["job_alert"]["fallback_project"]

    # a record held before: the sweep logs the refusal once, keeps the record, and reads the board again at each sweep
    rec = {"unit": "old.service", "host": "box-a", "project": "sala/moved", "machine": "a", "first": "2020-01-01T00:00:00Z", "last": "2020-01-01T00:00:00Z", "count": 1, "runs": ["2020-01-01T00:00:00Z"]}
    PENDING.mkdir(parents=True, exist_ok=True)
    OLD = _ja._jobalert_pending_path("old.service on box-a")
    OLD.write_text(json.dumps(rec), encoding="utf-8")
    _ja._JOBALERT_REFUSED.clear()
    def sweep():
        err = io.StringIO()
        with contextlib.redirect_stderr(err), _ja._JOBALERT_LOCK:
            _ja._writes.QUESTION.on = _ja._writes.TERMINAL_ROW.on = True
            try: _ja._jobalert_sweep("")
            finally: _ja._writes.QUESTION.on = _ja._writes.TERMINAL_ROW.on = False
        return err.getvalue()
    first, second = sweep(), sweep()
    check("the sweep says once that it could not file, naming the board", first.count("old.service on box-a was not filed (409)") == 1 and "side-board" in first, first)
    check("a second sweep says nothing more", "old.service" not in second, second)
    check("the record stays, with the project as the unit named it (the board is not stored)", OLD.exists() and json.loads(OLD.read_text())["project"] == "sala/moved" and "board" not in json.loads(OLD.read_text()))
    OWN.unlink(); _cfg.CFG["job_alert"]["fallback_project"] = "projects/alpha"
    third = sweep()
    check("the other board no longer holds it: the next sweep reads that again, files under the general project here and drops the record", len(_ja._jobalert_open_items("old.service on box-a")) == 1 and not OLD.exists(), (held(), third))

    # the client: a refused job-failed goes to the board the server names, under the page key it names there; a job-ok goes to every other board too
    from stackshot.fleet import client as _cl
    calls, other = [], object()
    _cl._boards = lambda: ("main-board", [], {"side-board": other})
    _cl._activate = lambda name, board: (_cl._CALL.clear(), _cl._CALL.update(cli=True, board=name), "")[2]
    def fake_post(answers):
        def post(what, body, timeout=20.0, raw=None):
            calls.append((what, _cl._CALL.get("board", ""), body)); return answers.pop(0)
        return post
    _cl._CALL.clear(); _cl._CALL.update(cli=True, board="")
    _cl.post = fake_post([(409, {"error": 'project projects/moved is on board side-board: pass board="side-board"', "board": "side-board", "project": "projects/moved"}), (200, {"item": "side-item-seven", "action": "opened", "failures": 1, "fallback": False})])
    err, out = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        rc = _cl.job_failed(["sweep.service", "box-a", NOW, "sala/moved"])
    check("job-failed: sent again to the board the server names, the item printed", rc == 0 and out.getvalue().strip() == "side-item-seven" and [c[1] for c in calls] == ["", "side-board"], (rc, out.getvalue(), calls))
    check("…under the page key the refusing board mapped the label to (the other board has no such map)", [c[2]["project"] for c in calls] == ["sala/moved", "projects/moved"], calls)
    check("…and the call is back on this machine's own board after", _cl._CALL.get("board") == "", dict(_cl._CALL))
    calls.clear()
    _cl.post = fake_post([(409, {"error": "x", "board": "side-board"}), (409, {"error": "again", "board": "main-board"})])
    with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
        rc = _cl.job_failed(["sweep.service", "box-a", NOW, "sala/moved"])
    check("job-failed: one hop only, a second refusal is the answer", rc == 1 and len(calls) == 2, (rc, calls))
    calls.clear()
    _cl.post = fake_post([(200, {"closed": []}), (200, {"closed": ["side-item-seven"]})])
    out = io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
        rc = _cl.job_ok(["sweep.service", "box-a", NOW])
    check("job-ok: also sent to the other board, its closed item printed", rc == 0 and out.getvalue().split() == ["side-item-seven"] and [c[1] for c in calls] == ["", "side-board"], (rc, out.getvalue(), calls))
    calls.clear()
    _cl.post = fake_post([(200, {"closed": ["a1"]})])
    with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
        _cl.job_ok(["sweep.service", "box-a", NOW])
    check("job-ok: closed here, not asked of another board", len(calls) == 1, calls)
    calls.clear()
    _cl._CALL.update(board="side-board"); _cl.post = fake_post([(200, {"closed": []})])
    with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
        _cl.job_ok(["sweep.service", "box-a", NOW])
    check("job-ok: a call that named its board (--board) stays on it", len(calls) == 1, calls)

    finish("job alert, a project on another board")


_parts.main(__file__, "notice_holds", [("stale_notice", part_stale_notice, []), ("page_notice_held", part_page_notice_held, []), ("job_alert_other_board", part_job_alert_other_board, [])])
