"""The front agent's single door, on a board, on project pages and on the other paths.

Each part below was a suite of its own; tests/_parts.py runs each in a child process of its own (a fresh interpreter, scratch folder and config), so no part sees another's state.

    tests/run-suite front_agent_door  -> exit 0 / 1"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _parts


def part_front_door():
    """Scenario test for the front agent's single door - fixture data, no live store, no network, no server.

the board's `back` field (empty by default) names the one back session that stands at the board's front agent's door: a message or notice for the front agent goes to it, and a new write that puts the front agent in observers, then, needs or mover is refused.

Covers:
  0. The key: empty by default, a value of the wrong kind reads as no door.
  1. Without the key nothing changes: a message and a notice reach the front agent.
  2. A message to the front agent goes to the back session (the reply says so); the person himself and the back session go through to the front agent, no other session does, not with a reply to a question the front agent put to it; a first-line mark or [answer] claims nothing.
  3. A back session that is gone, or that cannot take the push, leaves the door open: the front agent gets it.
  4. A notice (tell_woken) for the front agent goes to the back session; the person's board answer goes to the front agent only when the item's tell_him names it.
  5. A new observers / then / needs / mover write naming the front agent is refused with the back session's name; a value already stored stays; any other name passes.

  6. No way in the other direction: a marked message that names an open item of the owner's, sent to the back session, stays with it.
  7. A front agent no page of the board lists is behind the door all the same; the back session, a member and a turn_senders script still reach it.

    tests/run-suite front_agent_door   -> exit 0 / 1"""
    import contextlib, datetime, json, logging, os, pathlib, re, sys, threading, time

    SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
    import _scratch, _instance, _stored_roles
    tmp = _scratch.mkdtemp(prefix="frontreroute-"); T = pathlib.Path(tmp)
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

    # the sessions: alpha has two front agents and two background agents, beta one of each, solo and quiet a front agent alone
    NAMES = ("my-front", "second-front", "my-builder", "my-docs", "other-front", "other-builder", "solo-front", "quiet-front", "outside-session", "far-desk")      # far-desk: no page lists it
    ID = {name: f"{d}" * 8 + f"-{d * 4}-4{d * 3}-8{d * 3}-" + d * 12 for name, d in zip(NAMES, "123456789b")}
    (T / "state/site/favicon.svg").write_text('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64"/>')
    (T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "testbox", "claude": "1.0.0"}))
    (T / "fleet/a/sessions.json").write_text(json.dumps({u: {"name": n, "machine": "a", "url": "", "seen": "x"} for n, u in ID.items()}))
    def page(title, agents, back):
        return {"title": title, "name": title, "org": "home", "tags": [], "type": "project", "session": title.lower(), "status": "active", "board": [], "board_row": False,
                "updated": 1, "mirror": f"https://example.invalid/{title.lower()}", "agents": agents, "back_agents": {k: agents[k] for k in back}}
    DESK, BUILDS = "Oliver's point of contact", "builds, merges and releases the code"
    (T / "store/projects.json").write_text(json.dumps({"pages": {
        "projects/alpha": page("Alpha", {"my-front": DESK, "second-front": DESK, "my-builder": BUILDS, "my-docs": "keeps the pages"}, ("my-builder", "my-docs")),
        "projects/beta": page("Beta", {"other-front": DESK, "other-builder": BUILDS}, ("other-builder",)),
        "projects/solo": page("Solo", {"solo-front": DESK}, ()),
        "projects/quiet": page("Quiet", {"quiet-front": DESK}, ())}}))
    _stored_roles.backfill(T / "store")
    (T / "brain/projects/alpha.md").write_text("---\ntitle: Alpha\n---\n# Alpha\n\n## Current state\n\nALPHA-STATE.\n\n<!-- timeline -->\n- 2026-10-01 | old\n")
    now0 = time.time()
    def item(i, owner="my-builder", status="open", project="projects/beta", **meta):
        (T / f"store/a/{i}.json").write_text(json.dumps({"id": str(i), "subject": f"[home] item {i}", "description": "- A thing\n- It lives here\n- Finished when it works", "status": status,
                                                           "updated": now0 - 3600, "state_updated": now0 - 3600, "confirmed": now0 - 3600,
                                                           "metadata": {"owner": owner, "project": project, "next": "the next step", **({} if "needs" in meta else {"mover": owner}), **meta}}))
    item(1); item(2, status="completed"); item(3, owner="other-front", needs=["decision"]); item(4, owner="other-front")
    item(5, owner="other-builder", tell_him=["my-front"]); item(6, owner="other-builder", status="completed", tell_him=["other-front"]); item(7, owner="other-builder", status="completed", needs=["decision"])
    item(10, owner="quiet-front", project="projects/quiet", needs=["decision"]); item(11, owner="second-front", project="projects/alpha", needs=["decision"]); item(12, owner="solo-front", project="projects/solo", needs=["decision"])
    UNTOUCHED = {i: (T / f"store/a/{i}.json").read_text() for i in (3, 10)}      # as created: no History line yet
    (T / "store/next-id").write_text("100")
    push_log = T / "push.log"
    (T / "fakepush.py").write_text("import sys, json, os, pathlib\na = sys.argv[1:]\nif a[:1] == ['--from']: a = a[2:]\n"
                                   f"if (pathlib.Path({tmp!r}) / ('fail-' + a[0])).exists(): print('boom'); sys.exit(0)\n"
                                   f"g = pathlib.Path({tmp!r}) / ('gone-' + a[0])\n"
                                   "if g.exists(): print('queued (retired: ' + a[0] + ', retired in the test; ' + ('sent to projects/beta, where the router rules notice n1' if g.read_text() == 'sent' else 'no project takes its messages, so it was returned to my-front') + ') → ' + a[0]); sys.exit(0)\n"
                                   f"open({str(push_log)!r}, 'a').write(json.dumps(a) + '\\n')\nprint('delivered → ' + a[0])\n")
    def pushes(): return [json.loads(l) for l in push_log.read_text().splitlines()] if push_log.exists() else []
    def settle(until=30):
        end = time.time() + until
        while time.time() < end and any(t is not threading.main_thread() and t.is_alive() for t in threading.enumerate()):
            time.sleep(0.02)
    sys.path.insert(0, STACK); logging.disable(logging.INFO)
    fails = []; ran = []
    def check(name, cond, got=None):
        ran.append(name)
        if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:900]}" if got is not None else ""))

    from stackshot.core import config as _cfg; from stackshot.router import routing; from stackshot.waits import held
    import _door
    from stackshot.router import router as _router; from stackshot.router import router_live as _live
    from stackshot.web import server
    from stackshot.service import messaging as _messaging
    from stackshot.service import front_turn as _front_turn
    from stackshot.fleet import clients as _clients
    from fastmcp.exceptions import ToolError
    from stackshot.web import publish as _web_publish
    from stackshot.web import page_debts as _web_page_debts
    from stackshot.web.tools import anchors as _wt_anchors
    from stackshot.web.tools import route as _wt_route
    from stackshot.service import telling
    from stackshot.service import handoff as handoff_svc
    handoff_svc.CLI_SESSIONS = T / "cli"; (T / "cli").mkdir()
    def pane(who):
        """The CLI's own registry row of a pane on this box, which the presence test reads the session id from."""
        (T / f"cli/{os.getpid()}-{who}.json").write_text(json.dumps({"pid": os.getpid(), "kind": "interactive", "sessionId": ID[who], "name": who, "status": "idle", "startedAt": int((time.time() - 7200) * 1000),
                                                                      "statusUpdatedAt": int(time.time() * 1000), "updatedAt": int(time.time() * 1000)}))
    def stamp_file(who): return T / "state/prompts" / ID[who]
    def stamp(who, minutes_ago):
        p = stamp_file(who); p.parent.mkdir(parents=True, exist_ok=True); p.write_text(f"{time.time() - minutes_ago * 60:.0f}\n")
    def unstamp(who): stamp_file(who).unlink(missing_ok=True)
    _web_publish._publish = _wt_anchors._publish = _wt_route._publish = lambda: None; telling.PUSH = [sys.executable, str(T / "fakepush.py")]
    _web_page_debts._owing_note = lambda debtor: ""
    _cfg.CFG["router"] = {"command": [sys.executable, "-c", "pass"], "timeout_seconds": 20, "live": True}
    OWNER = _cfg.owner()
    for name in NAMES:
        _clients.register("home-test", {"uuid": ID[name], "name": name})
        pane(name)
        if name != "quiet-front": held.mark_client(ID[name], name)      # quiet-front's hook never fetched held lines: nothing can be held for it

    def switches(listed=None):
        """Set the `[front]` table to `to_background_senders` alone (None leaves the key out)."""
        _door.front({} if listed is None else {"to_background_senders": listed})
    def fresh():
        """Empty the held store, the push log, the message log, the failures and the stamps between checks, once the sends before are over."""
        settle()
        for p in held.dir_().glob("*.jsonl"): p.unlink()
        for p in [*T.glob("fail-*"), *T.glob("gone-*")]: p.unlink()
        push_log.unlink(missing_ok=True); _messaging.MSG_LOG.unlink(missing_ok=True)
        for name in NAMES: unstamp(name)
        stamp("outside-session", 600)          # the prompt hook has stamped some pane
    def msg(to, text, sender, **kw):
        try: return re.sub(r"\nmessage id m-[0-9a-f]{8} \(a reply to it passes reply_to='m-[0-9a-f]{8}'\)\Z", "", _messaging._message(to, text, sender, **kw))      # the reply without the id line every reply ends with: the two calls compared differ in it
        except ToolError as e: return str(e)
    def got(who): return [x for x in pushes() if x[0] in (who, ID[who])]
    def waiting(who): return held.count(ID[who])
    def failing(who):
        for ref in (who, ID[who]): (T / f"fail-{ref}").write_text("x")
    def mlog(): return [json.loads(l) for l in _messaging.MSG_LOG.read_text().splitlines()] if _messaging.MSG_LOG.exists() else []
    def asked(front, other, minutes=1, question=True):
        """A row of the message log: `front` put a question to `other` `minutes` ago (`question=False`: a message with no question mark set)."""
        _messaging.MSG_LOG.parent.mkdir(parents=True, exist_ok=True)
        t = (datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(minutes=minutes)).isoformat(timespec="seconds")
        with open(_messaging.MSG_LOG, "a", encoding="utf-8") as f:
            f.write(json.dumps({"t": t, "from": front, "auth": "", "to": other, "outcome": "delivered", "error": "", "text": "which one?", **({"question": True} if question else {})}) + "\n")
    def mark(): return _messaging._FOR_OWNER
    LINE = _messaging._NO_ITEM_LINE
    def rerouted(out, sender="my-front", back="other-builder", front="other-front", project="projects/beta"):
        """The reply and the effect of a reroute: the background agent's pane got the message, the front agent's neither a turn nor a held line."""
        return (out.startswith(f"Rerouted: {sender} sends nothing to front agents, so it went to {back}, the background agent of {project}, instead of {front}: ") and "Not for " not in out
                and got(front) == [] and waiting(front) == 0)
    def peer_held(out, sender="second-front", front="other-front"):
        return out.startswith(f"held for {front}'s next turn ({sender} is a front agent, so its message to {front} rides {front}'s next turn") and got(front) == [] and waiting(front) == 1
    def retired(*who):
        """Make these sessions read as retired to the address check; returns the call that undoes it."""
        real = _messaging._dead_recipient
        def check_(to, recs, idx):
            name = next((n for n in who if to in (n, ID[n])), "")
            if name:
                project = "projects/solo" if name == "solo-front" else "projects/beta"
                raise _messaging._Retired(f"Refused: {name} is retired", name, project, "retired in the test")
            return real(to, recs, idx)
        _messaging._dead_recipient = check_
        return lambda: setattr(_messaging, "_dead_recipient", real)
    @contextlib.contextmanager
    def hold_off():
        had = _cfg.CFG["router"].get("hold_notices")
        _cfg.CFG["router"]["hold_notices"] = False
        try: yield
        finally:
            if had is None: _cfg.CFG["router"].pop("hold_notices", None)
            else: _cfg.CFG["router"]["hold_notices"] = had

    @contextlib.contextmanager
    def cannot_fetch(who):
        """This session's hook cannot fetch held lines: nothing can be held for it."""
        real = held.can_fetch
        held.can_fetch = lambda x, *a, **k: False if x in (who, ID[who]) else real(x, *a, **k)
        try: yield
        finally: held.can_fetch = real
    def waiting_all(): return {w: waiting(w) for w in NAMES if waiting(w)}
    def reached(): return sorted(next((n for n in NAMES if x[0] in (n, ID[n])), x[0]) for x in pushes())
    def like_off(to, text, sender, table, prep=lambda: None, **kw):
        """The same send with the switch `table` and with it off, each from the same fresh state -> [(the reply less the item line, who got a turn, what is held for whom)] twice."""
        results = []
        for t in (table, None):
            switches(t); fresh(); prep(); out = msg(to, text, sender, **kw); settle()
            results.append((re.sub(r"notice \w+|item_id=\"\w+\"", "N", out.replace("\n" + LINE, "")), reached(), waiting_all()))
        switches(table)
        return results

    ASK = "please build the export for the weekly page"
    def door(back="my-builder", agent="my-front"):
        _door.front({} if back is None else {"back": back, "agent": agent})
    def lead(out): return out.startswith("Sent to my-builder, my-front's back session, instead of my-front")
    HIS = f"{mark()}\na3: decide whether the export ships"

    # ---- 0. the key
    _cfg.CFG.pop("front", None); _door.store("")
    check("0 no [front] table: no door", _front_turn.door_back() == "")
    for bad in (True, 3, ["x"]):
        _door.store(bad)
        check(f"0 back = {bad!r} reads as no door", _front_turn.door_back() == "")
    door()
    check("0 a set key is the door", _front_turn.door_back() == "my-builder" and _front_turn.door_for("my-front") == "my-builder" and _front_turn.door_for("other-front") == "" and _front_turn.door_for("my-builder") == "")

    # ---- 1. no key: unchanged
    door(None); fresh(); out = msg("my-front", ASK, "my-docs"); settle()
    check("1 no key: a message to the front agent reaches it (held for its turn)", (len(got("my-front")) == 1 or waiting("my-front") == 1) and got("my-builder") == [] and waiting("my-builder") == 0, out)
    _door.front({"agent": "my-front"}); fresh(); out = msg("my-front", ASK, "my-docs"); settle()
    check("1 agent but no back: the same", (len(got("my-front")) == 1 or waiting("my-front") == 1) and got("my-builder") == [] and waiting("my-builder") == 0, out)

    # ---- 2. a message to the front agent
    door(); fresh(); out = msg("my-front", ASK, "my-docs"); settle()
    check("2 an unmarked message goes to the back session", lead(out) and len(got("my-builder")) == 1 and got("my-front") == [] and waiting("my-front") == 0, out)
    fresh(); out = msg("my-front", ASK, "my-docs", fyi=True); settle()
    check("2 an fyi goes to the back session too (held for its turn)", (len(got("my-builder")) == 1 or waiting("my-builder") == 1) and got("my-front") == [] and waiting("my-front") == 0, out)
    fresh(); out = msg("my-front", HIS, "my-docs"); settle()
    check("2 the mark with an open item of his is a text claim, not proof of the sender: rerouted to the back session", lead(out) and len(got("my-builder")) == 1 and got("my-front") == [] and waiting("my-front") == 0, out)
    fresh(); out = msg("my-front", f"{mark()}\nthe build is done, no action needed.", "my-docs"); settle()
    check("2 the mark with no item named goes to the back session", lead(out) and len(got("my-builder")) == 1 and got("my-front") == [], out)
    fresh(); out = msg("my-front", ASK, "my-builder"); settle()
    check("2 the back session itself reaches the front agent", not lead(out) and got("my-builder") == [] and (len(got("my-front")) == 1 or waiting("my-front") == 1), out)
    fresh(); out = msg("my-front", ASK, "Oliver"); settle()
    check("2 the person himself reaches the front agent", not lead(out) and got("my-builder") == [], out)
    fresh(); out = msg("other-front", ASK, "my-docs"); settle()
    check("2 a message for another agent is not touched", not lead(out) and got("my-builder") == [], out)

    fresh(); out = msg("my-front", "[answer]\nthe export ships Friday.", "my-docs"); settle()
    check("2 a first line [answer] is a text claim: rerouted to the back session", lead(out) and len(got("my-builder")) == 1 and got("my-front") == [] and waiting("my-front") == 0, out)
    fresh(); asked("my-front", "my-docs"); out = msg("my-front", "the export ships Friday.", "my-docs"); settle()
    check("2 a reply to a question the front agent put to the sender a minute ago goes to the back session", lead(out) and len(got("my-builder")) == 1 and got("my-front") == [] and waiting("my-front") == 0, out)
    fresh(); out = msg("my-front", "the export ships Friday.", "my-docs"); settle()
    check("2 the same words with no question asked are redirected to the back session", lead(out) and len(got("my-builder")) == 1, out)

    for variant in ("[Answer] the export ships Friday.", "[answer]\tthe export ships Friday.", "\n\n  [answer] the export ships Friday."):
        fresh(); out = msg("my-front", variant, "my-docs"); settle()
        check(f"2 {variant.strip()[:20]!r} on the first line opens nothing: rerouted to the back session", lead(out) and len(got("my-builder")) == 1 and got("my-front") == [] and waiting("my-front") == 0, out)
    fresh(); out = msg("my-front", f"{mark()}\n[answer]\na3: decide whether the export ships", "my-docs"); settle()
    check("2 mark, item and [answer] together open nothing either", lead(out) and len(got("my-builder")) == 1 and got("my-front") == [] and waiting("my-front") == 0, out)
    fresh(); asked("my-front", "other-lead"); out = msg("my-front", "the export ships Friday.", "my-docs"); settle()
    check("2 a question the front agent put to another session is no answer from this one: rerouted", lead(out) and len(got("my-builder")) == 1 and got("my-front") == [] and waiting("my-front") == 0, out)
    fresh(); asked("my-front", "my-docs"); out = msg("my-front", f"{mark()}\n[answer]\nthe export ships Friday.", "my-docs"); settle()
    check("2 a reply to the front agent's question goes to the back session too, whatever its first line", lead(out) and len(got("my-builder")) == 1 and got("my-front") == [] and waiting("my-front") == 0, out)
    fresh(); out = msg("my-front", HIS, "my-docs", fyi=True); settle()
    check("2 an fyi with the mark and an item goes to the back session too", (len(got("my-builder")) == 1 or waiting("my-builder") == 1) and got("my-front") == [] and waiting("my-front") == 0, out)
    fresh(); out = msg("my-front", HIS, "Oliver"); settle()
    check("2 the person with the mark and an item still reaches the front agent", not lead(out) and got("my-builder") == [], out)
    fresh(); out = msg("my-front", HIS, "my-builder"); settle()
    check("2 the back session with the mark and an item still reaches the front agent", not lead(out) and got("my-builder") == [], out)
    fresh(); out = msg("my-front", ASK, "my-docs"); settle()
    check("2 the notice no longer tells the sender to put a mark on the first line", lead(out) and "put " not in out.split("\n")[0] and "first line" not in out.split("\n")[0], out)
    fresh(); asked("my-front", "my-docs", minutes=25 * 60); out = msg("my-front", "the export ships Friday.", "my-docs"); settle()
    check("2 a reply to a question put 25 hours ago is redirected to the back session", lead(out) and len(got("my-builder")) == 1 and got("my-front") == [], out)
    fresh(); asked("my-front", "my-docs", minutes=23 * 60); out = msg("my-front", "the export ships Friday.", "my-docs"); settle()
    check("2 a reply to a question put 23 hours ago goes to the back session", lead(out) and len(got("my-builder")) == 1 and got("my-front") == [] and waiting("my-front") == 0, out)
    fresh(); asked("my-front", "my-docs", question=False); out = msg("my-front", "the export ships Friday.", "my-docs"); settle()
    check("2 a reply to a message the front agent did not mark question=true is redirected to the back session", lead(out) and len(got("my-builder")) == 1 and got("my-front") == [], out)

    # ---- 3. the door stays shut when the back session cannot take the line
    door(); fresh(); failing("my-builder"); out = msg("my-front", ASK, "my-docs"); settle()
    check("3 a back session that cannot take the push: the line is held for it, not given to the front agent", got("my-front") == [] and waiting("my-front") == 0 and waiting("my-builder") == 1, out)

    # ---- 4. notices
    def notice(owner, gid, tag):
        th = telling.tell_woken(gid, owner, f"[stackshot] {gid} a notice", tag=tag); settle()
        return th
    door(); fresh(); notice("my-front", "a1", "wake")
    check("4 a notice for the front agent goes to the back session", len(got("my-builder")) == 1 and got("my-front") == [] and waiting("my-front") == 0, pushes())
    fresh(); notice("my-front", "a1", "answer")
    check("4 a board answer on an item not opened at the front agent goes to the back session", len(got("my-builder")) == 1 and got("my-front") == [], pushes())
    fresh(); notice("my-front", "a5", "answer")
    check("4 a board answer on an item that lists the front agent in tell_him stays with it", got("my-builder") == [], pushes())
    door(None); fresh(); notice("my-front", "a1", "wake")
    check("4 no key: the notice stays with the front agent", got("my-builder") == [], pushes())

    # ---- 5. refused writes
    from stackshot.service import gates
    def refused(fn, *a, **k):
        try: fn(*a, **k)
        except ToolError as e: return str(e)
        return ""
    door()
    for field, call in (("observers", lambda: gates.gate_observers(["my-front"])),
                        ("needs", lambda: gates.gate_needs_session("my-front", "projects/alpha", "my-builder")),
                        ("then", lambda: gates.fix_front_mover("then", "my-front", "my-docs", "projects/alpha", "", {})),
                        ("mover", lambda: gates.fix_front_mover("mover", "my-front", "my-docs", "projects/alpha", "my-builder", {}))):
        why = refused(call)
        check(f"5 a new {field} naming the front agent is refused, naming the back session", why.startswith("Refused: ") and "my-builder" in why and "my-front" in why, why)
    check("5 a value already stored stays: observers", refused(gates.gate_observers, ["my-front"], ["my-front"]) == "")
    check("5 another name passes: observers", "my-builder" in gates.gate_observers(["my-builder"]))
    check("5 the person's tell_him may name the front agent", "door" not in refused(gates.gate_tell_him, ["my-front"], []) and "back session" not in refused(gates.gate_tell_him, ["my-front"], []))
    door(None)
    check("5 no key: no refusal", _front_turn.door_refusal("observers", ["my-front"]) == "")

    # ---- 6. no way in the other direction: a marked message that names an open item, sent to the back session, stays with it
    def rer(out): return out.startswith("Rerouted: ")
    def stays(out): return not rer(out) and len(got("my-builder")) == 1 and got("my-front") == [] and waiting("my-front") == 0
    door()
    fresh(); out = msg("my-builder", HIS, "my-docs"); settle()
    check("6 a marked message naming an open item of his, sent to the back session, stays with it", stays(out), (out, pushes()))
    fresh(); out = msg("my-builder", HIS, "outside-session"); settle()
    check("6 the same from another session that is no member", stays(out), (out, pushes()))
    fresh(); out = msg("my-builder", ASK, "my-docs"); settle()
    check("6 plain work text to the back session stays with it", stays(out), out)
    fresh(); out = msg("my-builder", HIS, "Oliver"); settle()
    check("6 the person's own message to the back session stays with it", stays(out), out)


    # ---- 7. `[front] agent` names a session this board lists in no front role
    door(agent="far-desk")
    def redirected(out): return out.startswith("Sent to my-builder, far-desk's back session") and len(got("my-builder")) + waiting("my-builder") == 1 and got("far-desk") == [] and waiting("far-desk") == 0
    for label, sender, kw in (("a session", "my-docs", {}), ("a machine's script", "nightly", {"origin": "testbox"}), ("the audit's script label", "the-audit (a script on testbox)", {})):
        fresh(); out = msg("far-desk", ASK, sender, **kw); settle()
        check(f"7 {label}: the line goes to the back session", redirected(out), (out, pushes()))
    fresh(); out = msg("far-desk", ASK, "my-docs", fyi=True); settle()
    check("7 a session's fyi goes to the back session", len(got("my-builder")) + waiting("my-builder") == 1 and got("far-desk") == [] and waiting("far-desk") == 0, (out, pushes()))
    for label, sender in (("the back session", "my-builder"), ("a member", "Oliver")):
        fresh(); out = msg("far-desk", ASK, sender); settle()
        check(f"7 {label} reaches the front agent", len(got("far-desk")) == 1 and got("my-builder") == [] and waiting("my-builder") == 0, (out, pushes()))
    _cfg.CFG["front"]["turn_senders"] = ["nightly"]
    fresh(); out = msg("far-desk", ASK, "nightly", origin="testbox"); settle()
    check("7 a turn_senders script reaches the front agent", len(got("far-desk")) == 1 and got("my-builder") == [] and waiting("my-builder") == 0, (out, pushes()))

    print(f"{len(ran)-len(fails)}/{len(ran)} checks passed")
    sys.exit(1 if fails else 0)


def part_front_door_board():
    """Scenario test for the front agent's door on a board that runs as its own server - fixture data, no live store, no network, no server.

Such a board sets the board's `back` field and `[front] agent` in its own settings file, and its roster files the front agent under another board (here `other-board`, kind `user`, front), because another board's front agent
is that board's. `[front] agent` is the operator's word that the agent is this board's front, so it resolves whatever board the roster files it under (a name found only by the roster or a page is still held to the board's
own roster board); without it the door never closed: observers, then, needs, mover and a message for the front agent went through.

Covers (the settings are read from a file with a `[front]` table, the roster from a roster.json in the roster's own shape):
  1. sole_front names the configured agent; with `agent` unset it names none, and a name that is not on the roster stays none.
  2. door_refusal refuses observers, then, needs and mover naming it, and exempts a name already stored in the field and tell_him.
  3. A create through stackshot_create with observers naming it is refused; one naming the back session is stored.
  4. door_for routes a message addressed to it to the back session, and the back session itself is left alone.
  5. A board with `agent` unset: no refusal, no routing.
  6. A fault swallowed by door_refusal or door_for is logged in one line.
  7. A board whose roster has no entry for the configured front agent: the door still guards the name (observers, then, needs, mover, create, message); the back session, members pass; an [answer] first line does not.
  8. No front at all: nothing refused or routed.
  9. sole_front's explicit-name rule: a stored front name another board owns is not resolved with `agent` empty; a copied registry skips the step.
  10. The door's log line names no agent.
  11. With `agent` empty and the board's record storing a front name the roster files under another board: door_refusal refuses it and door_for answers the back session.
  12. The replay of the founder-board case, a create by the front agent naming itself mover (and as the opener of its own step), on three board shapes: the roster lists the front on this board, files it under
      another board, has no entry for it. Each is refused, names the back session and stores nothing.
  13. Every slot and path: create, update and the request a message files refuse mover, then, needs, observers and a next line that opens with the front agent's name, whoever sends; a name the item holds stays;
      the front agent as sender, the back session and tell_him pass.
  15. The answer hand-over: a stored `then` naming the front agent, from before the door or any stored value, never makes it the mover (the back session or nobody takes the item); another session still does.
  16. A `next` line that names nobody, written by the front agent itself, is refused (it would be the front agent's own step); the same line from another session or the back session, and a line naming another session, pass.

    tests/run-suite front_agent_door   -> exit 0 / 1"""
    import contextlib, json, logging, os, pathlib, re, sys, time

    SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
    import _scratch, _instance, _stored_roles
    tmp = _scratch.mkdtemp(prefix="frontdoorboard-"); T = pathlib.Path(tmp)
    FRONT, BACK, BUILD = "other-front-agent", "dev-back-session", "stackshot-dev-builder"
    toml = _instance.apply(_instance.base_toml())
    toml = toml.replace('session_links = "~/.local/state/salamander/fleet"', 'session_links = ""', 1); assert 'session_links = ""' in toml   # never the host's fleet store
    for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"),
                     ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"), ("project_touch", f"{tmp}/touch"), ("rules", f"{tmp}/RULES.md"), ("timezone", "UTC")):
        toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
    toml, n = re.subn(r'(?m)^prefixes = .*$', 'prefixes = ["[work] ", "[home] "]', toml); assert n == 1
    toml, n = re.subn(r'(?m)^transcripts = .*$', f'transcripts = ["{tmp}/transcripts"]', toml); assert n == 1   # never the host's transcripts
    for key, val in (("agent", FRONT),):                          # this board's own settings file: the example's [front] table, its agent set
        toml, n = re.subn(rf'(?m)^{key} = ""', f'{key} = "{val}"', toml, count=1); assert n == 1, key
    (T / "stackshot.toml").write_text(toml, encoding="utf-8")
    (T / "RULES.md").write_text("# rules\n\n" + "- a rule the connector serves, long enough to count as a rulebook.\n" * 20, encoding="utf-8")
    os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off", STACKSHOT_FLEET_DIR=f"{tmp}/fleet"); os.environ.pop("STACKSHOT_URL", None)
    for d in ("store/a", "fleet/a", "state/anchor-hub", "brain/projects", "transcripts/-x"): (T / d).mkdir(parents=True)
    NAMES = (FRONT, BACK, BUILD)
    U = {n: f"00000000-0000-4000-8000-00000000000{i}" for i, n in enumerate(NAMES, 1)}
    (T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "testbox", "claude": "1.0.0"}))
    (T / "fleet/a/sessions.json").write_text(json.dumps({u: {"name": n, "machine": "a", "url": "", "seen": "x"} for n, u in U.items()}))
    page = lambda **kw: {"title": "T", "name": "T", "org": "home", "tags": [], "type": "project", "session": "", "status": "active", "board": [], "board_open": 0, **kw}
    # no page lists the front agent: only the roster and the setting know it
    (T / "store/projects.json").write_text(json.dumps({"pages": {
        "projects/delta": page(title="Delta", name="Delta", agents={BACK: "front", BUILD: "builds it"}, back_agents={BUILD: "builds it"})}}))
    _stored_roles.backfill(T / "store")
    (T / "store/next-id").write_text("40"); (T / "store/anchors.json").write_text("{}")
    # the roster as the board's own server holds it: the board is stackshot-dev, the front agent's entry is other-board's
    (T / "roster.json").write_text(json.dumps({"board": "stackshot-dev", "agents": {
        FRONT: {"board": "other-board", "kind": "user", "front": True, "projects": []},
        BACK: {"board": "stackshot-dev", "kind": "project", "front": False, "projects": []},
        BUILD: {"board": "stackshot-dev", "kind": "project", "front": False, "projects": []}}}))
    sys.path.insert(0, STACK)
    fails = []; ran = []
    def check(name, cond, got=None):
        ran.append(name)
        if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:600]}" if got is not None else ""))
    def rd(g):
        g = str(g); g = g if not g[:1].isdigit() else "a" + g
        return json.loads((T / f"store/{g[0]}/{g[1:]}.json").read_text())

    from stackshot.core import config as _cfg
    import _door
    _door.store(BACK)
    from stackshot.core import roster as _roster
    from stackshot.anchors import anchors as _anc
    from stackshot.projects import roster_read as _roster_read
    from stackshot.service import front_turn as _front_turn
    from stackshot.service import gates
    from stackshot.web import server  # noqa: F401  (installs the gates' hooks, as the real server does at its import)
    from stackshot.web import publish as _web_publish
    from stackshot.web import page_debts as _web_page_debts
    from stackshot.web.tools import anchors as _wt_anchors
    from stackshot.web.tools import route as _wt_route
    from stackshot.web.tools import create as _wt_create
    from stackshot.web.tools import update as _wt_update
    from stackshot.service import request_item as _ri
    from fastmcp.exceptions import ToolError
    _web_publish._publish = _wt_anchors._publish = _wt_route._publish = lambda: None
    _web_page_debts._owing_note = lambda debtor: ""

    def load_fixture_roster():
        """The roster of the fixture's roster.json, in the model's own types (what the roster build hands the readers on the real board)."""
        d = json.loads((T / "roster.json").read_text())
        return _roster.Roster(board=d["board"], entries={n: _roster.Entry(name=n, board=a["board"], kind=a["kind"], front=a["front"]) for n, a in d["agents"].items()})
    _roster_read.load_roster = load_fixture_roster      # the one input the real board builds from its record, its pages and the other boards' roles

    def refused(fn, *a, **k):
        try: fn(*a, **k)
        except ToolError as e: return str(e)
        return ""
    def refusal(fn):
        try:
            return fn() and ""
        except Exception as e:  # noqa: BLE001
            return str(e)
    from stackshot.fleet import liveness as _liveness
    @contextlib.contextmanager
    def back_dead():
        """The back session's pane is gone: nothing runs it that could take a line."""
        real = _liveness.pane_dead
        _liveness.pane_dead = lambda r, *a, **k: "its pane is gone" if str((r or {}).get("name") or "") == BACK else real(r, *a, **k)
        try: yield
        finally: _liveness.pane_dead = real

    # the settings file's own [front] table
    check("0 the settings file's table is read, and the record holds the back agent", _front_turn.door_back() == BACK and _cfg.get("front", "agent") == FRONT, _cfg.CFG.get("front"))
    check("0 the roster files the agent under another board", _anc._roster().board == "stackshot-dev" and _anc._roster().entries[FRONT].board == "other-board")

    # ---- 1. sole_front
    check("1 sole_front names the configured agent", _anc.sole_front() == FRONT, _anc.sole_front())
    check("1 front_agents-style lookups stay as they were: no page lists it", FRONT not in _anc.front_agents(_anc.registry().get("projects/delta") or {}))
    _door.front({"back": BACK, "agent": "no-such-agent"})
    check("1 a configured name the roster does not know stays none", _anc.sole_front() == "", _anc.sole_front())
    _door.front({"back": BACK, "agent": FRONT})

    # ---- 2. door_refusal and the gates
    for field in ("observers", "then", "needs", "mover"):
        why = _front_turn.door_refusal(field, [FRONT])
        check(f"2 door_refusal({field}) names the front agent and the back session", FRONT in why and BACK in why and field in why, why)
    for field, call in (("observers", lambda: gates.gate_observers([FRONT])),
                        ("needs", lambda: gates.gate_needs_session(FRONT, "projects/delta", BUILD)),
                        ("then", lambda: gates.fix_front_mover("then", FRONT, BUILD, "projects/delta", "", {})),
                        ("mover", lambda: gates.fix_front_mover("mover", FRONT, BUILD, "projects/delta", BUILD, {}))):
        why = refused(call)
        check(f"2 a new {field} naming the front agent is refused, naming the back session", why.startswith("Refused: ") and BACK in why and FRONT in why, why)
    check("2 a value already stored stays: observers", refused(gates.gate_observers, [FRONT], [FRONT]) == "")
    check("2 the person's tell_him may name the front agent", BACK not in refused(gates.gate_tell_him, [FRONT], []))
    check("2 another name passes: observers", refused(gates.gate_observers, [BUILD]) == "")

    # ---- 3. the real create path
    DESC = "- Goal: A thing\n- It lives here\n- Done when done"
    before = sorted(p.name for p in (T / "store/a").glob("*.json"))
    why = refusal(lambda: _wt_create.stackshot_create(subject="[home] observed by the front agent", description=DESC, project="projects/delta", sender=BUILD, mover=BUILD, next=f"{BUILD}: look at it", observers=[FRONT]))
    check("3 a create with observers naming the front agent is refused", "Refused" in why and BACK in why and FRONT in why, why)
    check("3 nothing was stored by the refused create", sorted(p.name for p in (T / "store/a").glob("*.json")) == before, sorted(p.name for p in (T / "store/a").glob("*.json")))
    r = _wt_create.stackshot_create(subject="[home] observed by the back session", description=DESC, project="projects/delta", sender=BUILD, mover=BUILD, next=f"{BUILD}: look at it", observers=[BACK])
    check("3 a create with observers naming the back session is stored", r.startswith("created") and BACK in json.dumps(rd(r.split()[1])["metadata"]), r)

    # ---- 4. routing
    check("4 a message for the front agent goes to the back session", _front_turn.door_for(FRONT) == BACK, _front_turn.door_for(FRONT))
    check("4 the back session itself and another agent are left alone", _front_turn.door_for(BACK) == "" and _front_turn.door_for(BUILD) == "")
    with back_dead():
        check("4 a back session that cannot take it keeps the door shut", _front_turn.door_for(FRONT) == BACK, _front_turn.door_for(FRONT))

    # ---- 5. agent unset: as today
    _door.front({"back": BACK})
    check("5 agent unset: sole_front names none", _anc.sole_front() == "", _anc.sole_front())
    check("5 agent unset: no refusal", _front_turn.door_refusal("observers", [FRONT]) == "" and refused(gates.gate_observers, [FRONT]) == "" and _front_turn.door_for(FRONT) == "")
    _door.front({"back": BACK, "agent": FRONT})

    # ---- 6. a swallowed fault is logged
    class Grab(logging.Handler):
        def __init__(self): super().__init__(); self.lines = []
        def emit(self, record): self.lines.append(record.getMessage())
    grab = Grab(); root = logging.getLogger(); root.addHandler(grab); old = root.level; root.setLevel(logging.DEBUG)
    real = _anc.sole_front
    def boom(*a, **k): raise RuntimeError("roster unreadable")
    _anc.sole_front = boom
    try:
        got = (_front_turn.door_refusal("observers", [FRONT]), _front_turn.door_for(FRONT))
    finally:
        _anc.sole_front = real; root.removeHandler(grab); root.setLevel(old)
    names = [l for l in grab.lines if "door_refusal" in l or "door_for" in l]
    check("6 the faults still answer empty", got == ("", ""), got)
    check("6 door_refusal's fault is logged in one line", sum("door_refusal" in l for l in names) == 1 and all("\n" not in l for l in names), grab.lines)
    check("6 door_for's fault is logged in one line", sum("door_for" in l for l in names) == 1, grab.lines)
    check("6 the line names the exception class, not its text", all("RuntimeError" in l and "roster unreadable" not in l for l in names), names)

    # ---- 7. a board whose roster has no entry for the configured front agent (a founder board: every roster entry is a member's or a project's, none is the front's)
    from stackshot.service import messaging as _msg
    from stackshot.core import members as _members
    OWNER = _cfg.owner()
    def founder_roster():
        ents = {n: _roster.Entry(name=n, board="founder-board", kind="project", front=False) for n in ("founder-a", "founder-b", BACK, BUILD)}
        return _roster.Roster(board="founder-board", entries=ents)
    _roster_read.load_roster = founder_roster
    _door.front({"back": BACK, "agent": FRONT})
    check("7 the roster holds no entry for the front name", FRONT not in _anc._roster().entries, list(_anc._roster().entries))
    check("7 sole_front stays empty (its other callers see no change)", _anc.sole_front() == "", _anc.sole_front())
    for field in ("observers", "then", "needs", "mover"):
        why = _front_turn.door_refusal(field, [FRONT])
        check(f"7 door_refusal({field}) guards the configured name with no roster entry", FRONT in why and BACK in why and field in why, why)
    for field, call in (("observers", lambda: gates.gate_observers([FRONT])),
                        ("needs", lambda: gates.gate_needs_session(FRONT, "projects/delta", BUILD)),
                        ("then", lambda: gates.fix_front_mover("then", FRONT, BUILD, "projects/delta", "", {})),
                        ("mover", lambda: gates.fix_front_mover("mover", FRONT, BUILD, "projects/delta", BUILD, {}))):
        why = refused(call)
        check(f"7 a new {field} naming the front agent is refused, naming the back session", why.startswith("Refused: ") and BACK in why and FRONT in why, why)
    check("7 a value already stored stays: observers", refused(gates.gate_observers, [FRONT], [FRONT]) == "")
    check("7 board members and the back session pass the gates", refused(gates.gate_observers, [BACK, BUILD]) == "", refused(gates.gate_observers, [BACK, BUILD]))
    check("7 no name in the field, no refusal", _front_turn.door_refusal("observers", ["founder-a", BACK]) == "")
    before = sorted(p.name for p in (T / "store/a").glob("*.json"))
    why = refusal(lambda: _wt_create.stackshot_create(subject="[home] founder observed by the front agent", description=DESC, project="projects/delta", sender=BUILD, mover=BUILD, next=f"{BUILD}: look at it", observers=[FRONT]))
    check("7 a create with observers naming the front agent is refused", "Refused" in why and BACK in why and FRONT in why, why)
    check("7 nothing was stored by the refused create", sorted(p.name for p in (T / "store/a").glob("*.json")) == before)
    r = _wt_create.stackshot_create(subject="[home] founder observed by the back session", description=DESC, project="projects/delta", sender=BUILD, mover=BUILD, next=f"{BUILD}: look at it", observers=[BACK])
    check("7 a create naming the back session is stored", r.startswith("created"), r)
    check("7 door_for routes a message for the front agent to the back session", _front_turn.door_for(FRONT) == BACK, _front_turn.door_for(FRONT))
    check("7 the back session and a member are left alone", _front_turn.door_for(BACK) == "" and _front_turn.door_for("founder-a") == "")
    check("7 an unmarked message for the front agent goes to the back session", _msg._door_back(FRONT, "the export ships Friday.", BUILD) == BACK)
    check("7 the back session's own message passes", _msg._door_back(FRONT, "the export ships Friday.", BACK) == "")
    check("7 the person's message passes", _msg._door_back(FRONT, "the export ships Friday.", OWNER) == "", OWNER)
    check("7 an [answer] first line is no pass: it goes to the back session", _msg._door_back(FRONT, "[answer]\nthe export ships Friday.", BUILD) == BACK)
    with back_dead():
        check("7 a back session that cannot take it keeps the door shut", _front_turn.door_for(FRONT) == BACK and _msg._door_back(FRONT, "x", BUILD) == BACK)
    _door.front({"agent": FRONT})
    check("7 no back session: nothing is refused or routed", _front_turn.door_refusal("observers", [FRONT]) == "" and _front_turn.door_for(FRONT) == "")

    # ---- 8. no front at all: agent empty, no stored front, no roster entry
    _door.front({"back": BACK})
    check("8 no front: sole_front and the door name none", _anc.sole_front() == "" and _anc.front_value() == "")
    check("8 no front: nothing is refused", _front_turn.door_refusal("observers", [FRONT]) == "" and refused(gates.gate_observers, [FRONT]) == "" and BACK not in refused(gates.gate_needs_session, FRONT, "projects/delta", BUILD))
    check("8 no front: nothing is routed", _front_turn.door_for(FRONT) == "" and _msg._door_back(FRONT, "x", BUILD) == "")

    # ---- 9. sole_front's explicit-name rule: only `[front] agent` stands across boards
    _roster_read.load_roster = load_fixture_roster      # FRONT is filed under another board here
    (T / "store/project-record.json").write_text(json.dumps({"board": {"front": FRONT}}))
    _door.front({"back": BACK})
    check("9 the stored front name is the board's record", _anc.front_value() == FRONT, _anc.front_value())
    check("9 agent empty: a stored front name the roster files under another board is not resolved", _anc.sole_front() == "", _anc.sole_front())
    _door.front({"back": BACK, "agent": FRONT})
    check("9 the explicit name resolves across boards", _anc.sole_front() == FRONT, _anc.sole_front())
    check("9 a copy of the registry does not take the explicit-name step", _anc.sole_front(dict(_anc.registry())) == "", _anc.sole_front(dict(_anc.registry())))
    (T / "store/project-record.json").unlink()
    _door.front({"back": BACK, "agent": FRONT})

    # ---- 10. the door's own log line does not name the agent
    check("10 door_for's logged line carries no agent name", all(FRONT not in l for l in names), names)

    # ---- 11. pinned from the review of the configured-name change: `agent` empty, the record stores the front name, the roster files it under another board
    _roster_read.load_roster = load_fixture_roster
    (T / "store/project-record.json").write_text(json.dumps({"board": {"front": FRONT}}))
    _door.front({"back": BACK})
    check("11 agent empty: sole_front does not resolve the other board's front", _anc.sole_front() == "", _anc.sole_front())
    why = _front_turn.door_refusal("observers", [FRONT])
    check("11 agent empty: the stored name is guarded (door_refusal answers a refusal naming the back session)", FRONT in why and BACK in why, why)
    check("11 agent empty: door_for answers the back session", _front_turn.door_for(FRONT) == BACK, _front_turn.door_for(FRONT))
    (T / "store/project-record.json").unlink()

    # ---- 12. the replay of the founder-board case on three board shapes
    def stored(): return sorted(f"{p.parent.name}{p.stem}" for p in (T / "store").glob("*/*.json") if p.parent.name.isalpha() and len(p.parent.name) == 1 and p.stem.isdigit())      # an item file is store/<letter>/<number>.json: its id is letter and number
    SEQ = [0]
    def subj(tag):
        SEQ[0] += 1
        return f"[home] {tag} number {SEQ[0]}"
    def mk(tag, **kw):
        """stackshot_create with the defaults of a plain item: -> (refusal text or "", the reply, the files it stored)."""
        before = stored()
        args = dict(subject=subj(tag), description=DESC, project="projects/delta", sender=BUILD, mover=BUILD, next=f"{BUILD}: look at it"); args.update(kw)
        try:
            r = _wt_create.stackshot_create(**args); why = ""
        except Exception as e:  # noqa: BLE001
            r, why = "", str(e)
        return why, r, [x for x in stored() if x not in before]
    def shape_roster(kind):
        if kind == "listed":      # the owner's main board: the roster lists the front on this board; `agent` empty, the record stores the name
            _roster_read.load_roster = lambda: _roster.Roster(board="stackshot-dev", entries={
                FRONT: _roster.Entry(name=FRONT, board="stackshot-dev", kind="user", front=True),
                BACK: _roster.Entry(name=BACK, board="stackshot-dev", kind="project", front=False), BUILD: _roster.Entry(name=BUILD, board="stackshot-dev", kind="project", front=False)})
            (T / "store/project-record.json").write_text(json.dumps({"board": {"front": FRONT}})); _door.front({"back": BACK})
        elif kind == "other board":      # the dev board: the roster files the front under another board; `agent` set
            _roster_read.load_roster = load_fixture_roster; _door.front({"back": BACK, "agent": FRONT})
        else:      # the founder board: the roster has no entry for the front; `agent` set
            _roster_read.load_roster = founder_roster; _door.front({"back": BACK, "agent": FRONT})
    def shape_off():
        p = T / "store/project-record.json"
        if p.exists(): p.unlink()
    for kind in ("listed", "other board", "no entry"):
        shape_roster(kind)
        check(f"12 [{kind}] the door names the front agent", _front_turn._door_front() == FRONT, _front_turn._door_front())
        why, r, new = mk("the front moves it itself", sender=FRONT, mover=FRONT, next=f"{FRONT}: do it")
        check(f"12 [{kind}] a create by the front agent naming itself mover is refused, naming the back session", "Refused" in why and BACK in why and FRONT in why and not new, (why, new))
        why, r, new = mk("the front opens its own step", sender=FRONT, mover="", next=f"{FRONT}: do it")
        check(f"12 [{kind}] a create by the front agent whose next opens with its name (no mover given) is refused", "Refused" in why and BACK in why and not new, (why, new))
        for slot, kw in (("mover", dict(mover=FRONT, next=f"{FRONT}: do it")), ("then", dict(then=FRONT)), ("needs", dict(needs=[FRONT])), ("observers", dict(observers=[FRONT])),
                         ("next", dict(next=f"{BUILD}: look at it\n{FRONT}: and then this"))):
            why, r, new = mk(f"{kind} {slot}", **kw)
            check(f"12 [{kind}] a create by another session with {slot} naming the front agent is refused", "Refused" in why and BACK in why and not new, (why, new))
        for who, kw in (("the back session as sender", dict(sender=BACK)), ("the front agent as the sender of an item another session moves", dict(sender=FRONT)),
                        ("the back session in observers", dict(observers=[BACK]))):
            why, r, new = mk(f"{kind} allowed", **kw)
            check(f"12 [{kind}] a create with {who} is stored", r.startswith("created") and not why, (why, r))
        shape_off()

    # ---- 13. every slot and path, on the dev board's shape
    shape_roster("other board")
    why, r, new = mk("kept item")
    check("13 the item the updates work on is stored", bool(new), (why, r))
    GID = new[0]
    def meta_of(): return rd(GID)["metadata"]
    def upd(sender, **kw):
        try: return "", _wt_update.stackshot_update(GID, sender=sender, **kw)
        except Exception as e: return str(e), ""  # noqa: BLE001
    why, r, new2 = mk("closing item"); CLOSER = new2[0]      # a next line that hands the item on needs a check that closes it
    was = json.dumps(rd(GID), sort_keys=True)
    for slot, kw in (("mover", dict(mover=FRONT)), ("then", dict(then=FRONT)), ("needs", dict(needs=[BUILD, FRONT])), ("observers", dict(observers=[FRONT])),
                     ("next", dict(next=f"{BUILD}: look at it\n{FRONT}: and then this", check=f"item_closed {CLOSER}")),
                     ("next, a line only the front's name opens", dict(next=f"{FRONT}: take it from here", check=f"item_closed {CLOSER}"))):
        for sender in (BUILD, FRONT):
            why, r = upd(sender, **kw)
            check(f"13 an update by {'the front agent' if sender == FRONT else 'another session'} with {slot} naming the front agent is refused", "Refused" in why and BACK in why and FRONT in why, (why[-400:], r))
    check("13 the refused updates changed nothing", json.dumps(rd(GID), sort_keys=True) == was)
    why, r = upd(BUILD, observers=[BACK])
    check("13 an update with observers naming the back session is stored", not why and BACK in meta_of().get("observers", []), (why, r))
    why, r = upd(FRONT, observers=[BACK, BUILD]); check("13 the front agent as sender may set observers that are not itself", "Refused" not in why, why)
    m = json.loads(was)
    item_held = {"status": "open", "metadata": {**m["metadata"], "observers": [FRONT], "needs": [FRONT], "then": FRONT, "mover": FRONT, "next": f"{FRONT}: held"}}
    check("13 gate_door_item: a name the item held before stays", refused(gates.gate_door_item, item_held, item_held) == "", refused(gates.gate_door_item, item_held, item_held))
    for slot in ("mover", "then", "needs", "observers", "next"):
        probe = {"status": "open", "metadata": {"project": "projects/delta", **({"needs": [FRONT]} if slot == "needs" else {}), **({"observers": [FRONT]} if slot == "observers" else {}),
                                                 **({"next": f"{FRONT}: x"} if slot == "next" else {}), **({"mover": FRONT} if slot == "mover" else {}), **({"then": FRONT} if slot == "then" else {})}}
        why = refused(gates.gate_door_item, probe, None)
        check(f"13 gate_door_item refuses a new {slot}, naming the back session", why.startswith("Refused: ") and BACK in why and slot in why, why)
    check("13 gate_door_item passes an item that names no front agent", refused(gates.gate_door_item, {"status": "open", "metadata": {"mover": BUILD, "next": f"{BUILD}: x", "observers": [BACK]}}, None) == "")
    _door.front({"agent": FRONT})
    check("13 no back session: gate_door_item refuses nothing", refused(gates.gate_door_item, {"status": "open", "metadata": {"mover": FRONT}}, None) == "")
    _door.front({"back": BACK, "agent": FRONT})
    # the request a message files
    before = stored()
    try: _ri._create(subj("request"), BUILD, FRONT, "projects/delta", "m-1", {"by": BUILD, "to": FRONT}); why = ""
    except ToolError as e: why = str(e)
    check("13 the request item a message would file for the front agent is refused", "Refused" in why and BACK in why and stored() == before, (why, stored()))
    check("13 for_handoff files none for the front agent and says nothing", _ri.for_handoff(FRONT, "please do this", BUILD, "m-2", {}) == ("", False) and stored() == before)
    rid = _ri._create(subj("request"), BUILD, BACK, "projects/delta", "m-3", {"by": BUILD, "to": BACK})
    check("13 the request item for the back session is filed", bool(rid) and stored() != before, rid)
    # the front agent as the sender of its own messages
    check("13 a message from the front agent to the back session is not rerouted", _front_turn.door_for(BACK) == "" and _msg._door_back(BACK, "the export ships Friday.", FRONT) == "")
    check("13 the person's tell_him may name the front agent", BACK not in refused(gates.gate_tell_him, [FRONT], []))
    shape_off()

    # ---- 15. the answer hand-over: a `then` stored before the door existed (or any stored value) never makes the front agent the mover; on the three board shapes
    from stackshot.service import answer_handover as ah
    for kind in ("listed", "other board", "no entry"):
        shape_roster(kind)
        meta = {"project": "projects/delta", "mover": OWNER, "then": FRONT, "needs": ["decision"]}
        got = ah._decision_hand_over(meta, OWNER, FRONT)
        check(f"15 [{kind}] the owner's answer on an item whose stored then is the front agent does not make it the mover", got != FRONT and meta.get("mover") != FRONT and meta.get("then") != FRONT, (got, meta))
        check(f"15 [{kind}] …and the front agent is not named first in needs", not any(_anc.same_session(x, FRONT) for x in (meta.get("needs") or [])[:1]), meta)
        meta = {"project": "projects/delta", "mover": OWNER, "then": FRONT, "needs": ["decision"]}
        ah._hand_to_mover(meta, FRONT)
        check(f"15 [{kind}] the one hand-over itself hands the back session the item, or nobody, never the front agent", meta.get("mover") != FRONT and meta.get("mover") in (BACK, OWNER, None), meta)
        check(f"15 [{kind}] …and the front agent is not in its needs", not any(_anc.same_session(x, FRONT) for x in (meta.get("needs") or [])), meta)
        meta = {"project": "projects/delta", "mover": BUILD, "then": BUILD, "needs": ["decision"]}
        got = ah._decision_hand_over(meta, OWNER, BUILD)
        check(f"15 [{kind}] another session as then still takes the item", got == BUILD and meta.get("mover") == BUILD and "then" not in meta, (got, meta))
        shape_off()
    shape_roster("other board"); _door.front({"agent": FRONT})
    meta = {"project": "projects/delta", "mover": OWNER, "then": FRONT, "needs": ["decision"]}
    check("15 no back session: a stored then naming the front agent takes the item as before", ah._decision_hand_over(meta, OWNER, FRONT) == FRONT and meta.get("mover") == FRONT, meta)
    shape_off()

    # ---- 16. a bare sub-line of `next` (`- ...`) written by the front agent itself is its own step: the same door
    for kind in ("listed", "other board", "no entry"):
        shape_roster(kind)
        why, r, new = mk(f"{kind} plain line", sender=FRONT, mover=BUILD, next=f"{BUILD}: look\n- do it")
        check(f"16 [{kind}] a create by the front agent with a bare sub-line (its own step, no actor) is refused, naming the back session", "Refused" in why and BACK in why and not new, (why, new))
        why, r, new = mk(f"{kind} plain line other", sender=BUILD, mover=BUILD, next=f"{BUILD}: look\n- do it")
        check(f"16 [{kind}] the same line from another session is stored", r.startswith("created") and not why, (why, r))
        why, r, new = mk(f"{kind} plain line, back", sender=BACK, mover=BUILD, next=f"{BUILD}: look\n- do it")
        check(f"16 [{kind}] the same line from the back session is stored", r.startswith("created") and not why, (why, r))
        why, r, new = mk(f"{kind} plain line to another", sender=FRONT, mover=BUILD, next=f"{BUILD}: do it")
        check(f"16 [{kind}] the front agent's line that names another session is stored", r.startswith("created") and not why, (why, r))
        shape_off()
    shape_roster("other board")
    why, r, new = mk("plain line updates"); GID2 = new[0]; why, r, new2 = mk("plain line closer"); CLOSER2 = new2[0]
    was2 = json.dumps(rd(GID2), sort_keys=True)
    try: r = _wt_update.stackshot_update(GID2, sender=FRONT, next=f"{BUILD}: look\n- do this too", check=f"item_closed {CLOSER2}"); why = ""
    except Exception as e: r, why = "", str(e)  # noqa: BLE001
    check("16 an update by the front agent that adds a next line naming nobody is refused, naming the back session", "Refused" in why and BACK in why, (why[-400:], r))
    check("16 …and the refused update changed nothing", json.dumps(rd(GID2), sort_keys=True) == was2)
    try: r = _wt_update.stackshot_update(GID2, sender=BUILD, next=f"{BUILD}: look at it\n- do this too", check=f"item_closed {CLOSER2}"); why = ""
    except Exception as e: r, why = "", str(e)  # noqa: BLE001
    check("16 the same update from another session is not refused by the door", BACK not in why, why[-400:])
    shape_off()

    # the tool texts: the new sentence sits at a sentence boundary and splits none of the old ones
    _TXT = pathlib.Path(__file__).resolve().parent.parent / "stackshot" / "web" / "tools" / "text"
    _NEW = "While the board's `back` field is set, the board's front agent takes no part in mover, then, needs, observers or a next line"
    for _f, _whole in (("create.md", ("by mover= or a step behind an open step.", "With no mover= an alive\nitem is moved by the project's builder")),
                       ("update.md", ("Every open item has a mover (the one party whose\nmove it is now:", "A list of waits still needs its until."))):
        _t = (_TXT / _f).read_text()
        _i = _t.find(_NEW)
        _before = _t[:_i].rstrip(" ")
        check(f"14 {_f}: the front-door sentence is there once", _t.count(_NEW) == 1, _t.count(_NEW))
        check(f"14 {_f}: it follows the end of a sentence or a line", _i > 0 and (_before.endswith((".", ")")) or _before.endswith("\n")), _before[-40:])
        check(f"14 {_f}: the old sentences it sits beside are whole", all(w in _t for w in _whole), _whole)
    check("14 message.md: the sentence ends its paragraph line", "The same door holds on items:" in (_TXT / "message.md").read_text())

    print(f"{len(ran)-len(fails)}/{len(ran)} checks passed")
    sys.exit(1 if fails else 0)


def part_front_door_pages():
    """Scenario test for the front agent's door on the project pages and the board's own agents - fixture data, no live store, no network, no server.

While the board's `back` field is set, the board's front agent (`[front] agent`) takes no background place: not a background entry of a project's agents map, not its `lead` or `builder` role, not the board's builder or audit
agent. Its own front entry and the board's `front` field stand (that is what makes it the front). Each refusal is a 400 that names the back session, with the same text the item fields give.

Covers (the settings are read from a file with a `[front]` table; the record and the pages are the fixture's own):
  1. agent_add: the front agent as a background agent is refused, as a front agent it is listed, another name is listed as a background agent, and the back session too.
  2. agent_background: turning the listed front agent into a background agent is refused.
  3. agent_role: a background entry that already names the front agent (listed before `back` was set) is refused a `lead` or `builder` role; another agent takes one.
  4. board_set: the front agent as the board's builder or audit agent is refused, as its `front` it is stored, the back session is stored as builder.
  5. No `back`: none of it is refused.
  6. The command line installs the hook; every importer of the page verbs that names a guarded verb installs it too (agent_rename included), and roles_migrate installs it for a writer it is handed as well as for its own.
  7. agent_rename: a background entry renamed to the front agent's name is refused, and so is a rename that carries the board's builder or audit agent field onto it; any other rename, and a front entry, go through.
  8. A hand edit of a page's `agents:` block (a write through the brain tools, not through the verbs) is not read: the registry row, the entry derived from the page and the project's listing carry none of it.

    tests/run-suite front_agent_door   -> exit 0 / 1"""
    import json, logging, os, pathlib, re, sys
    SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
    import _scratch, _instance, _stored_roles
    tmp = _scratch.mkdtemp(prefix="frontdoorpages-"); T = pathlib.Path(tmp)
    FRONT, BACK, BUILD, OTHER = "other-front-agent", "dev-back-session", "dev-builder", "dev-helper"
    toml = _instance.apply(_instance.base_toml())
    toml = toml.replace('session_links = "~/.local/state/salamander/fleet"', 'session_links = ""', 1); assert 'session_links = ""' in toml   # never the host's fleet store
    for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"),
                     ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"), ("project_touch", f"{tmp}/touch"), ("rules", f"{tmp}/RULES.md"), ("timezone", "UTC")):
        toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
    toml, n = re.subn(r'(?m)^prefixes = .*$', 'prefixes = ["[work] ", "[home] "]', toml); assert n == 1
    toml, n = re.subn(r'(?m)^transcripts = .*$', f'transcripts = ["{tmp}/transcripts"]', toml); assert n == 1   # never the host's transcripts
    for key, val in (("agent", FRONT),):
        toml, n = re.subn(rf'(?m)^{key} = ""', f'{key} = "{val}"', toml, count=1); assert n == 1, key
    (T / "stackshot.toml").write_text(toml, encoding="utf-8")
    (T / "RULES.md").write_text("# rules\n\n" + "- a rule the connector serves, long enough to count as a rulebook.\n" * 20, encoding="utf-8")
    os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off", STACKSHOT_FLEET_DIR=f"{tmp}/fleet"); os.environ.pop("STACKSHOT_URL", None)
    os.environ.pop("CLAUDE_CODE_SESSION_ID", None)
    for d in ("store/a", "fleet/a", "state/cache", "brain/projects", "secrets"): (T / d).mkdir(parents=True)
    (T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "testbox", "claude": "1.0.0"}))
    NAMES = (FRONT, BACK, BUILD, OTHER, "dev-main")
    (T / "fleet/a/sessions.json").write_text(json.dumps({f"00000000-0000-4000-8000-0000000000{i:02d}": {"name": n, "machine": "a", "url": "", "seen": "x"} for i, n in enumerate(NAMES, 1)}))
    (T / "store/next-id").write_text("40"); (T / "store/anchors.json").write_text("{}")
    def page(key, agents=""):
        (T / f"brain/{key}.md").parent.mkdir(parents=True, exist_ok=True)
        (T / f"brain/{key}.md").write_text(f"---\ntype: project\ntitle: {key[9:].title()}\n" + (f"agents:\n{agents}\n" if agents else "") + "status: active\n---\n\n# x\n", encoding="utf-8")
    page("projects/one", "  dev-main: talks to the owner about one\n  background:\n    dev-helper: helps")
    page("projects/two", "  dev-main: talks to the owner about two\n  background:\n    dev-helper: helps")
    page("projects/three", "  dev-main: talks to the owner about three")
    page("projects/four", "  dev-main: talks to the owner about four")
    sys.path.insert(0, STACK); logging.disable(logging.INFO)
    fails = []; ran = []
    def check(name, cond, got=None):
        ran.append(name)
        if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:900]}" if got is not None else ""))

    from stackshot.web import server, wiring  # noqa: F401  (installs the hooks)
    from stackshot.projects import pages, project_verbs as pv
    from stackshot.core import board_fields as BF, config as C, config_notes
    import _door
    from stackshot.service import front_turn as _front_turn
    pages.cmd_registry(quiet=True)
    _stored_roles.backfill(T / "store")          # the pages' agents as the board's record holds them
    _door.store(BACK)
    def refused(fn):
        try:
            fn(); return None
        except pv.VerbError as e:
            return e
    def door_text(e): return e is not None and e.status == 400 and FRONT in str(e.message) and BACK in str(e.message) and "front agent" in str(e.message)
    def listed(project):
        return pv.one(project)["agents"]

    # ---- 1. agent_add
    e = refused(lambda: pv.agent_add("projects/one", FRONT, False, "helps", by="cli"))
    check("1: the front agent as a background agent is refused, naming the back session", door_text(e), e and e.message)
    check("1: nothing was listed", FRONT not in listed("projects/one"))
    r = pv.agent_add("projects/one", OTHER + "-2", False, "helps too", by="cli")
    check("1: another background agent is listed", r["changed"] and OTHER + "-2" in listed("projects/one"), r)
    r = pv.agent_add("projects/one", BACK, False, "stands at the door", by="cli")
    check("1: the back session is listed as a background agent", r["changed"] and BACK in listed("projects/one"), r)
    r = pv.agent_add("projects/three", FRONT, True, "talks to the owner", by="cli")
    check("1: the front agent is listed as a front agent", r["changed"] and listed("projects/three")[FRONT]["front"] is True, r)

    # ---- 2. agent_background
    e = refused(lambda: pv.agent_background("projects/three", FRONT, by="cli"))
    check("2: turning the listed front agent into a background agent is refused", door_text(e), e and e.message)
    check("2: it stays a front agent", listed("projects/three")[FRONT]["front"] is True)
    r = pv.agent_background("projects/three", "dev-main", by="cli")
    check("2: another front agent may still turn into a background agent", r["changed"] and listed("projects/three")["dev-main"]["front"] is False, r)

    # ---- 3. agent_role: an entry listed before `back` was set
    _door.store("")
    try:
        pv.agent_add("projects/two", FRONT, False, "listed before the door", by="cli")
    finally:
        _door.store(BACK)
    check("3: the entry was listed while no back session was set", FRONT in listed("projects/two") and listed("projects/two")[FRONT]["front"] is False)
    for role in ("lead", "builder"):
        e = refused(lambda: pv.agent_role("projects/two", FRONT, role, by="cli"))
        check(f"3: the front agent as {role} is refused, naming the back session", door_text(e), e and e.message)
    r = pv.agent_role("projects/two", "dev-helper", "builder", by="cli")
    check("3: another background agent takes the builder role", r["changed"] and listed("projects/two")["dev-helper"]["role"] == "builder", r)

    # ---- 4. board_set
    for field in ("builder", "audit_agent"):
        e = refused(lambda: pv.board_set(field, FRONT, by="cli"))
        check(f"4: the front agent as the board's {field} is refused, naming the back session", door_text(e), e and e.message)
    check("4: the record stored nothing", BF.fields() == {"back": BACK}, BF.fields())
    r = pv.board_set("front", FRONT, by="cli")
    check("4: the front agent is stored as the board's front", r["changed"] and BF.get("front") == FRONT, r)
    r = pv.board_set("builder", BACK, by="cli")
    check("4: the back session is stored as the board's builder", r["changed"] and BF.get("builder") == BACK, r)
    r = pv.board_set("builder", "", by="cli")
    check("4: a field is taken off as before", r["changed"] and BF.get("builder") == "", r)

    # ---- 5. no back session
    _door.store("")
    try:
        r = pv.board_set("builder", FRONT, by="cli")
        check("5: no back session: the front agent may be the board's builder", r["changed"] and BF.get("builder") == FRONT, r)
        r = pv.agent_add("projects/one", FRONT, False, "listed with no door", by="cli")
        check("5: no back session: the front agent may be listed as a background agent", r["changed"], r)
    finally:
        _door.store(BACK)

    # ---- 5b. the config line is read by nothing, and board_set keeps `front` and `back` apart
    _door.store("")
    was = C.CFG.get("front"); C.CFG["front"] = {**(was or {}), "back": BACK}
    check("5b: `back` under [front] in the settings opens no door", _front_turn.door_back() == "", _front_turn.door_back())
    check("5b: and the settings notes say it is read by nothing", any("[front] back is retired" in n for n in config_notes.notes(C.CFG)), config_notes.notes(C.CFG))
    C.CFG["front"] = was
    for name in ("dev-main", FRONT):
        if name in listed("projects/three") and listed("projects/three")[name]["front"]:
            e = refused(lambda: pv.board_set("back", name, by="cli"))
            check(f"5b: a listed front agent ({name}) is refused as the back agent", e is not None and e.status == 400 and "front agent" in str(e.message), e and e.message)
    r = pv.board_set("back", BACK, by="cli")
    check("5b: the record stores the back agent, and the door is it", r["changed"] and _front_turn.door_back() == BACK, r)
    e = refused(lambda: pv.board_set("front", BACK, by="cli"))
    check("5b: the back agent is refused as the board's front", e is not None and e.status in (400, 409), e and e.message)

    check("0 the page verbs reach the door text through the hook the server installs", pv.DOOR_REFUSAL == _front_turn.door_refusal)

    # ---- 6. the command line reaches the same refusal: an entry point that starts bare must install the hook itself
    import argparse
    from stackshot.tools import project as _cli
    def cli_ns(**kw):
        base = dict(cmd="agent-add", by="cli", dry_run=True, project="projects/four", name=FRONT, front=False, mandate="helps", surface="", role="", field="builder", mandate_line="", keeper="", moving_from=None)
        base.update(kw); return argparse.Namespace(**base)
    def bare():
        pv.DOOR_REFUSAL = lambda field, names: ""        # a process that never imported service/projects
    bare()
    e = refused(lambda: _cli.run(cli_ns()))
    check("6 tools/project.py agent-add of the front agent as a background agent is refused with the back session named, from a bare process", door_text(e), e and e.message)
    check("6 …and the CLI installed the hook it reached", pv.DOOR_REFUSAL == _front_turn.door_refusal)
    bare()
    e = refused(lambda: _cli.run(cli_ns(cmd="board-set", name=FRONT)))
    check("6 tools/project.py board-set builder = the front agent is refused from a bare process", door_text(e), e and e.message)
    bare()
    from stackshot.tools import roles_migrate as _rm
    _rm.apply([])                                   # no rows: it takes the default writer
    check("6 roles_migrate installs the hook when it takes its default writer", pv.DOOR_REFUSAL == _front_turn.door_refusal)
    bare()
    _rm.apply([], write=lambda *a, **k: None)       # a writer handed in: the verbs it calls (or a later default) still need the hook
    check("6 roles_migrate installs the hook when it is handed a writer", pv.DOOR_REFUSAL == _front_turn.door_refusal)

    # ---- 7. every module that imports project_verbs and names one of the four guarded verbs installs the hook (or is the server's service/projects.py, which does)
    PKG = pathlib.Path(STACK) / "stackshot"
    GUARDED = re.compile(r"\b(agent_add|agent_background|agent_role|agent_rename|board_set)\b")
    IMPORTS = re.compile(r"^\s*(from stackshot\.projects import [^\n]*\bproject_verbs\b|from stackshot\.projects\.project_verbs import|import stackshot\.projects\.project_verbs)", re.M)
    bare_ones = []; importers = []
    for f in sorted(PKG.rglob("*.py")):
        src = f.read_text(encoding="utf-8")
        if f.name == "project_verbs.py" or not IMPORTS.search(src): continue
        importers.append(f.relative_to(PKG).as_posix())
        if GUARDED.search(src) and "install_door()" not in src and f.name != "front_turn.py": bare_ones.append(f.relative_to(PKG).as_posix())
    check("7 every importer of project_verbs that names a guarded verb installs the door hook", not bare_ones, bare_ones)
    check("7 the scan found the command line and the server importers", {"tools/project.py", "tools/roles_migrate.py", "service/projects.py"} <= set(importers), importers)

    # ---- 8. agent_rename, on two board shapes: `[front] agent` set, and the front named only by the board's record
    def tried(fn):
        try: return fn()
        except pv.VerbError as e: return {"changed": False, "error": str(e.message)}      # a step that sets the next one up: the checks after it say what failed
    real = C.get
    def shape(kind):
        """The settings of a board: `agent` set (the board's own settings file), or empty with the front stored in the record (the owner's main board)."""
        C.get = real if kind == "agent set" else (lambda *k, **kw: "" if k == ("front", "agent") else real(*k, **kw))
    page("projects/six", "  dev-main: talks to the owner about six\n  background:\n    dev-helper: helps")
    page("projects/seven", "  dev-solo: talks to the owner about seven")
    pages.cmd_registry(quiet=True)
    _stored_roles.write(T / "store", {"projects/six": {}, "projects/seven": {}}, rows={**json.loads((T / "store/projects.json").read_text())["pages"],
                        **{k: {**json.loads((T / "store/projects.json").read_text())["pages"][k], "agents": a, "back_agents": b} for k, a, b in (
                            ("projects/six", {"dev-main": "talks to the owner about six", "dev-helper": "helps"}, {"dev-helper": "helps"}), ("projects/seven", {"dev-solo": "talks to the owner about seven"}, {}))}})
    pv.board_set("front", FRONT, by="cli")
    for kind in ("agent set", "record only"):
        shape(kind)
        try:
            e = refused(lambda: pv.agent_rename("projects/six", "dev-helper", FRONT, by="cli"))
            check(f"8 [{kind}] a background agent renamed to the front agent's name is refused, naming the back session", door_text(e), e and e.message)
            check(f"8 [{kind}] …and the entry keeps its old name", "dev-helper" in listed("projects/six") and FRONT not in listed("projects/six"), list(listed("projects/six")))
            r = tried(lambda: pv.agent_rename("projects/six", "dev-helper", "dev-helper-2", by="cli"))
            check(f"8 [{kind}] a background agent renamed to another name goes through", r["changed"] and "dev-helper-2" in listed("projects/six"), r)
            r = tried(lambda: pv.agent_rename("projects/six", "dev-helper-2", "dev-helper", by="cli"))
            check(f"8 [{kind}] …and back", r["changed"] and "dev-helper" in listed("projects/six"), r)
            r = tried(lambda: pv.agent_rename("projects/seven", "dev-solo", "dev-solo-2", by="cli"))
            check(f"8 [{kind}] a front entry renamed to another name goes through", r["changed"] and "dev-solo-2" in listed("projects/seven"), r)
            tried(lambda: pv.agent_rename("projects/seven", "dev-solo-2", "dev-solo", by="cli"))
            pv.board_set("builder", "dev-solo", by="cli")
            e = refused(lambda: pv.agent_rename("projects/seven", "dev-solo", FRONT, by="cli"))
            check(f"8 [{kind}] a rename that would carry the board's builder field onto the front agent is refused, naming the back session", door_text(e), e and e.message)
            check(f"8 [{kind}] …and the entry and the builder field stay", "dev-solo" in listed("projects/seven") and BF.get("builder") == "dev-solo", BF.fields())
            tried(lambda: pv.board_set("builder", "", by="cli"))
        finally:
            C.get = real

    # ---- 9. a hand edit of a page's `agents:` block (the brain tools write the page file, not the verbs) is not read: the record alone says who a project's agents are
    for kind in ("agent set", "record only"):
        shape(kind)
        try:
            key = "projects/eight-" + kind.split()[0]
            page(key, "  dev-main: talks to the owner\n  background:\n    " + FRONT + ": helps\n    dev-helper: helps")
            pages.cmd_registry(quiet=True)
            fms = pages.read_pages()[0]
            row = pages.page_row(key, fms[key], fms)
            check(f"9 [{kind}] the registry row of the edited page lists no agent from the page", not row.get("agents") and not row.get("back_agents"), row)
            ent = pv.derive_entry("", key, row, fms, None, "2026-01-01T00:00:00Z")
            check(f"9 [{kind}] the entry derived from it lists none", not ent.get("agents"), ent.get("agents"))
            check(f"9 [{kind}] the project's listing does not show them", not listed(key), list(listed(key)))
        finally:
            C.get = real

    print(f"front_door_pages: {len(ran) - len(fails)} of {len(ran)} checks passed")
    sys.exit(1 if fails else 0)


def part_front_door_routed():
    """Scenario test for the front agent's door on the paths that are not the message tool - fixture data, no live store, no network, no server.

A board with `[front] agent` and the board's `back` field sends what is for the front agent to its back session. The message tool did (front_door scenarios); these paths delivered to the front agent all the same:
  1. The router's pass to the front agent: placed there, or the fallback after the background agent could not be reached; the person there or away. The sender is told; the back session's own message passes.
     No other session reaches the front agent: its own question's answer and the result of work it handed over go to the back session too, by the message tool and the router.
  2. A batch line split by item mover, and a failed reroute filed for the front agent.
  3. A queue-place line of a woken item.
  4. The delivery script (fleet/push.py), which every other notice goes through (keeper relays, fleet flags, the audit, returns of undelivered lines).

    tests/run-suite front_agent_door   -> exit 0 / 1"""
    import io, contextlib, datetime, json, logging, os, pathlib, re, sys, threading, time

    SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
    import _scratch, _instance, _stored_roles
    tmp = _scratch.mkdtemp(prefix="frontdoorrouted-"); T = pathlib.Path(tmp)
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

    # the sessions: alpha has two front agents and two background agents, beta one of each, solo and quiet a front agent alone
    NAMES = ("my-front", "second-front", "my-builder", "my-docs", "other-front", "other-builder", "solo-front", "quiet-front", "outside-session", "my-back")
    ID = {name: f"{d}" * 8 + f"-{d * 4}-4{d * 3}-8{d * 3}-" + d * 12 for name, d in zip(NAMES, "123456789b")}
    (T / "state/site/favicon.svg").write_text('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64"/>')
    (T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "testbox", "claude": "1.0.0"}))
    (T / "fleet/a/sessions.json").write_text(json.dumps({u: {"name": n, "machine": "a", "url": "", "seen": "x"} for n, u in ID.items()}))
    def page(title, agents, back):
        return {"title": title, "name": title, "org": "home", "tags": [], "type": "project", "session": title.lower(), "status": "active", "board": [], "board_row": False,
                "updated": 1, "mirror": f"https://example.invalid/{title.lower()}", "agents": agents, "back_agents": {k: agents[k] for k in back}}
    DESK, BUILDS = "Oliver's point of contact", "builds, merges and releases the code"
    (T / "store/projects.json").write_text(json.dumps({"pages": {
        "projects/alpha": page("Alpha", {"my-front": DESK, "second-front": DESK, "my-builder": BUILDS, "my-docs": "keeps the pages"}, ("my-builder", "my-docs")),
        "projects/beta": page("Beta", {"other-front": DESK, "other-builder": BUILDS}, ("other-builder",)),
        "projects/solo": page("Solo", {"solo-front": DESK}, ()),
        "projects/quiet": page("Quiet", {"quiet-front": DESK}, ()),
        "projects/desk": page("Desk", {"my-back": BUILDS}, ("my-back",))}}))
    _stored_roles.backfill(T / "store")
    (T / "brain/projects/alpha.md").write_text("---\ntitle: Alpha\n---\n# Alpha\n\n## Current state\n\nALPHA-STATE.\n\n<!-- timeline -->\n- 2026-10-01 | old\n")
    now0 = time.time()
    def item(i, owner="my-builder", status="open", project="projects/beta", **meta):
        (T / f"store/a/{i}.json").write_text(json.dumps({"id": str(i), "subject": f"[home] item {i}", "description": "- A thing\n- It lives here\n- Finished when it works", "status": status,
                                                           "updated": now0 - 3600, "state_updated": now0 - 3600, "confirmed": now0 - 3600,
                                                           "metadata": {"owner": owner, "project": project, "next": "the next step", **({} if "needs" in meta else {"mover": owner}), **meta}}))
    item(1); item(2, status="completed"); item(3, owner="other-front", needs=["decision"]); item(4, owner="other-front")
    item(5, owner="other-builder", tell_him=["my-front"]); item(6, owner="other-builder", status="completed", tell_him=["other-front"]); item(7, owner="other-builder", status="completed", needs=["decision"])
    item(13, owner="other-builder", project="projects/solo", tell_him=["solo-front"])
    item(10, owner="quiet-front", project="projects/quiet", needs=["decision"]); item(11, owner="second-front", project="projects/alpha", needs=["decision"]); item(12, owner="solo-front", project="projects/solo", needs=["decision"])
    UNTOUCHED = {i: (T / f"store/a/{i}.json").read_text() for i in (3, 10)}      # as created: no History line yet
    (T / "store/next-id").write_text("100")
    push_log = T / "push.log"
    (T / "fakepush.py").write_text("import sys, json, os, pathlib\na = sys.argv[1:]\nif a[:1] == ['--from']: a = a[2:]\n"
                                   f"if (pathlib.Path({tmp!r}) / ('fail-' + a[0])).exists(): print('boom'); sys.exit(0)\n"
                                   f"g = pathlib.Path({tmp!r}) / ('gone-' + a[0])\n"
                                   "if g.exists(): print('queued (retired: ' + a[0] + ', retired in the test; ' + ('sent to projects/beta, where the router rules notice n1' if g.read_text() == 'sent' else 'no project takes its messages, so it was returned to my-front') + ') → ' + a[0]); sys.exit(0)\n"
                                   f"open({str(push_log)!r}, 'a').write(json.dumps(a) + '\\n')\nprint('delivered → ' + a[0])\n")
    def pushes(): return [json.loads(l) for l in push_log.read_text().splitlines()] if push_log.exists() else []
    def settle(until=30):
        end = time.time() + until
        while time.time() < end and any(t is not threading.main_thread() and t.is_alive() for t in threading.enumerate()):
            time.sleep(0.02)
    sys.path.insert(0, STACK); logging.disable(logging.INFO)
    fails = []; ran = []
    def check(name, cond, got=None):
        ran.append(name)
        if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:900]}" if got is not None else ""))

    from stackshot.core import config as _cfg; from stackshot.router import routing; from stackshot.waits import held
    import _door
    from stackshot.router import router as _router; from stackshot.router import router_live as _live
    from stackshot.web import server
    from stackshot.service import messaging as _messaging
    from stackshot.service import front_turn as _front_turn
    from stackshot.fleet import clients as _clients
    from stackshot.fleet import push
    from stackshot.service import wakes
    from fastmcp.exceptions import ToolError
    from stackshot.web import publish as _web_publish
    from stackshot.web import page_debts as _web_page_debts
    from stackshot.web.tools import anchors as _wt_anchors
    from stackshot.web.tools import route as _wt_route
    from stackshot.service import telling
    from stackshot.service import handoff as handoff_svc
    handoff_svc.CLI_SESSIONS = T / "cli"; (T / "cli").mkdir()
    def pane(who):
        """The CLI's own registry row of a pane on this box, which the presence test reads the session id from."""
        (T / f"cli/{os.getpid()}-{who}.json").write_text(json.dumps({"pid": os.getpid(), "kind": "interactive", "sessionId": ID[who], "name": who, "status": "idle", "startedAt": int((time.time() - 7200) * 1000),
                                                                      "statusUpdatedAt": int(time.time() * 1000), "updatedAt": int(time.time() * 1000)}))
    def stamp_file(who): return T / "state/prompts" / ID[who]
    def stamp(who, minutes_ago):
        p = stamp_file(who); p.parent.mkdir(parents=True, exist_ok=True); p.write_text(f"{time.time() - minutes_ago * 60:.0f}\n")
    def unstamp(who): stamp_file(who).unlink(missing_ok=True)
    _web_publish._publish = _wt_anchors._publish = _wt_route._publish = lambda: None; telling.PUSH = [sys.executable, str(T / "fakepush.py")]
    _web_page_debts._owing_note = lambda debtor: ""
    _cfg.CFG["router"] = {"command": [sys.executable, "-c", "pass"], "timeout_seconds": 20, "live": True}
    OWNER = _cfg.owner()
    for name in NAMES:
        _clients.register("home-test", {"uuid": ID[name], "name": name})
        pane(name)
        if name != "quiet-front": held.mark_client(ID[name], name)      # quiet-front's hook never fetched held lines: nothing can be held for it

    def switches(listed=None):
        """Set the `[front]` table to `to_background_senders` alone (None leaves the key out)."""
        _door.front({} if listed is None else {"to_background_senders": listed})
    def fresh():
        """Empty the held store, the push log, the message log, the failures and the stamps between checks, once the sends before are over."""
        settle()
        for p in held.dir_().glob("*.jsonl"): p.unlink()
        for p in [*T.glob("fail-*"), *T.glob("gone-*")]: p.unlink()
        push_log.unlink(missing_ok=True); _messaging.MSG_LOG.unlink(missing_ok=True)
        for name in NAMES: unstamp(name)
        stamp("outside-session", 600)          # the prompt hook has stamped some pane
    def msg(to, text, sender, **kw):
        try: return re.sub(r"\nmessage id m-[0-9a-f]{8} \(a reply to it passes reply_to='m-[0-9a-f]{8}'\)\Z", "", _messaging._message(to, text, sender, **kw))      # the reply without the id line every reply ends with: the two calls compared differ in it
        except ToolError as e: return str(e)
    def got(who): return [x for x in pushes() if x[0] in (who, ID[who])]
    def waiting(who): return held.count(ID[who])
    def failing(who):
        for ref in (who, ID[who]): (T / f"fail-{ref}").write_text("x")
    def mlog(): return [json.loads(l) for l in _messaging.MSG_LOG.read_text().splitlines()] if _messaging.MSG_LOG.exists() else []
    def asked(front, other, question=True):
        """A row of the message log: `front` put a question to `other` a minute ago."""
        _messaging.MSG_LOG.parent.mkdir(parents=True, exist_ok=True)
        t = (datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(minutes=1)).isoformat(timespec="seconds")
        with open(_messaging.MSG_LOG, "a", encoding="utf-8") as f:
            f.write(json.dumps({"t": t, "from": front, "auth": "", "to": other, "outcome": "delivered", "error": "", "text": "which one?", "question": question}) + "\n")
    def mark(): return _messaging._FOR_OWNER
    LINE = _messaging._NO_ITEM_LINE
    def rerouted(out, sender="my-front", back="other-builder", front="other-front", project="projects/beta"):
        """The reply and the effect of a reroute: the background agent's pane got the message, the front agent's neither a turn nor a held line."""
        return (out.startswith(f"Rerouted: {sender} sends nothing to front agents, so it went to {back}, the background agent of {project}, instead of {front}: ") and "Not for " not in out
                and got(front) == [] and waiting(front) == 0)
    def peer_held(out, sender="second-front", front="other-front"):
        return out.startswith(f"held for {front}'s next turn ({sender} is a front agent, so its message to {front} rides {front}'s next turn") and got(front) == [] and waiting(front) == 1
    def retired(*who):
        """Make these sessions read as retired to the address check; returns the call that undoes it."""
        real = _messaging._dead_recipient
        def check_(to, recs, idx):
            name = next((n for n in who if to in (n, ID[n])), "")
            if name:
                project = "projects/solo" if name == "solo-front" else "projects/beta"
                raise _messaging._Retired(f"Refused: {name} is retired", name, project, "retired in the test")
            return real(to, recs, idx)
        _messaging._dead_recipient = check_
        return lambda: setattr(_messaging, "_dead_recipient", real)
    @contextlib.contextmanager
    def hold_off():
        had = _cfg.CFG["router"].get("hold_notices")
        _cfg.CFG["router"]["hold_notices"] = False
        try: yield
        finally:
            if had is None: _cfg.CFG["router"].pop("hold_notices", None)
            else: _cfg.CFG["router"]["hold_notices"] = had

    @contextlib.contextmanager
    def cannot_fetch(who):
        """This session's hook cannot fetch held lines: nothing can be held for it."""
        real = held.can_fetch
        held.can_fetch = lambda x, *a, **k: False if x in (who, ID[who]) else real(x, *a, **k)
        try: yield
        finally: held.can_fetch = real
    def waiting_all(): return {w: waiting(w) for w in NAMES if waiting(w)}
    def reached(): return sorted(next((n for n in NAMES if x[0] in (n, ID[n])), x[0]) for x in pushes())

    FRONT, BACK = "solo-front", "my-back"
    ASK = "please build the export for the weekly page"
    _door.front({"back": BACK, "agent": FRONT})
    def sent(key, text, sender, **kw):
        """A real message to a project page with the switch off, so it is recorded and stashed as the relay does it -> the notice."""
        keep = _door.table(); switches()
        try:
            out = msg(key, text, sender, **kw); settle()
        finally: _door.front(keep)
        nid = re.search(r"router rules notice (\w+)", out).group(1)
        return next(n for n in routing.read(key) if n["id"] == nid)
    def act(n, target, key="projects/beta", prior=None, **ln):
        line = {"id": n["id"], "ruling": "passed", "target": target, "reason": "it fits", "for_owner": False, "source": "code", "rule": "for-agent", "item": "", **ln}
        return _live._act(n, key, key, line, _router.Context(), prior or {})
    HIS = f"{mark()}\na12: decide whether the export ships"      # his open item: the router gives the front agent a turn for it
    def door(listed=None):
        _door.front({"back": BACK, "agent": FRONT, **({} if listed is None else {"to_background_senders": listed})})
    def turns(who): return len(got(who))
    def nothing_to_front(): return got(FRONT) == [] and waiting(FRONT) == 0
    def at_back(): return turns(BACK) + waiting(BACK) >= 1

    door()
    check("0 the fixture's door is closed: the back session is alive", _front_turn.door_for(FRONT) == BACK, _front_turn.door_for(FRONT))

    # ---- 1. the router's pass
    for there in (True, False):
        label = "he is there" if there else "he is away"
        fresh(); n = sent("projects/solo", HIS, "my-builder")
        if there: stamp(FRONT, 1)
        res = act(n, FRONT, key="projects/solo"); settle()
        check(f"1 [{label}] a placement at the front agent goes to the back session", nothing_to_front() and at_back() and res.get("target") in (BACK, ""), (res, pushes(), waiting_all()))
        check(f"1 [{label}] the sender is told on its next turn, and gets no turn", waiting("my-builder") == 1 and got("my-builder") == [], (waiting_all(), pushes()))
    tried = {"status": "error", "target": "other-builder", "tries": _live.MAX_TRIES}
    fresh(); stamp("other-front", 1); n = sent("projects/beta", f"{mark()}\na3: decide whether the export ships", "my-builder")
    _door.front({"back": BACK, "agent": "other-front"})
    res = act(n, "other-builder", rule="anchor-item", prior=tried); settle()
    check("1 the fallback to the front agent after a background agent could not be reached goes to the back session", got("other-front") == [] and waiting("other-front") == 0 and at_back(), (res, pushes(), waiting_all()))
    door()
    fresh(); stamp(FRONT, 1); n = sent("projects/solo", HIS, BACK); res = act(n, FRONT, key="projects/solo"); settle()
    check("1 the back session's own message reaches the front agent", turns(FRONT) == 1 and turns(BACK) == 0, (res, pushes(), waiting_all()))

    # ---- 1b. no session reaches the front agent but the back session: the answer to its own question, and the result of work it handed over
    ANSWER = "the export ships Friday."
    def to_back_only(): return got(FRONT) == [] and waiting(FRONT) == 0 and turns(BACK) == 1
    door(); fresh(); asked(FRONT, "my-builder"); stamp(FRONT, 1); out = msg(FRONT, ANSWER, "my-builder"); settle()
    check("1b a reply to the front agent's own question goes to the back session, and the reply says so", to_back_only() and out.startswith(f"Sent to {BACK}, {FRONT}'s back session"), (out, pushes(), waiting_all()))
    fresh(); asked(FRONT, "my-builder"); stamp(FRONT, 1); n = sent("projects/solo", ANSWER, "my-builder"); asked(FRONT, "my-builder"); res = act(n, FRONT, key="projects/solo"); settle()
    check("1b the router's answer to the front agent's own question goes to the back session", to_back_only() and waiting("my-builder") == 1, (res, pushes(), waiting_all()))
    _door.front({"back": BACK, "agent": FRONT, "result_turn_agents": [FRONT]})
    fresh(); asked(FRONT, "my-builder", question=False); out = msg(FRONT, ANSWER, "my-builder"); settle()
    check("1b the result of work the front agent handed over goes to the back session", to_back_only(), (out, pushes(), waiting_all()))
    fresh(); n = sent("projects/solo", ANSWER, "my-builder"); asked(FRONT, "my-builder", question=False); res = act(n, FRONT, key="projects/solo"); settle()
    check("1b the router's result pass goes to the back session", to_back_only(), (res, pushes(), waiting_all()))
    _door.front({"agent": FRONT})
    fresh(); asked(FRONT, "my-builder"); stamp(FRONT, 1); out = msg(FRONT, ANSWER, "my-builder"); settle()
    check("1b with no back session the reply reaches the front agent, as before", turns(FRONT) == 1 and turns(BACK) == 0, (out, pushes(), waiting_all()))
    door()

    # ---- 2. the split batch, the failed reroute
    fresh(); stamp(FRONT, 1); n = sent("projects/solo", "[audit] a13: check it", "my-builder")
    res = act(n, FRONT, key="projects/solo", split={FRONT: ["a13"]}, rule="audit-owners"); settle()
    check("2 a batch's lines for the front agent go to the back session", nothing_to_front(), (res, pushes(), waiting_all()))
    door(["second-front"])
    failed = {"status": "error", "target": "other-builder", "reroute_from": FRONT, "tries": _live.MAX_TRIES}
    fresh(); n = sent("projects/solo", f"For solo-front, {ASK}", "second-front"); res = act(n, FRONT, key="projects/solo", prior=failed); settle()
    check("2 a failed reroute is held for the back session, not the front agent", nothing_to_front() and waiting(BACK) == 1 and waiting("second-front") == 1, (res, pushes(), waiting_all()))
    door()

    # ---- 3. a woken item's place in the queue
    row = ("a90", {"subject": "[home] after another", "status": "open", "metadata": {"project": "projects/beta", "after": ["a1"]}}, "still after a1", "", False)
    fresh(); check("3 the fixture row is a queue-place line", bool(wakes._queue_line(row)), row)
    wakes._front_queue_row(ID[FRONT], row); settle()
    check("3 the front agent's queue-place line is held for the back session", nothing_to_front() and waiting(BACK) == 1, waiting_all())

    # ---- 4. the delivery script
    dropped: list[tuple[str, str]] = []
    push.inbox_serves = lambda name: True
    push.deliver_inbox = lambda name, text, sender="", ref="": dropped.append((name, text)) or 0
    def pushed(to, sender="stackshot keeper"):
        dropped.clear()
        with contextlib.redirect_stdout(io.StringIO()): push.deliver(to, "a notice", sender)
        return dropped[0] if dropped else ("", "")
    check("4 a notice for the front agent goes to the back session, saying whom it was for", pushed(FRONT)[0] == BACK and FRONT in pushed(FRONT)[1], pushed(FRONT))
    check("4 the front agent's permanent id is the front agent", pushed(ID[FRONT])[0] == BACK, pushed(ID[FRONT]))
    check("4 the back session's own line and another agent's are left alone", pushed(FRONT, BACK)[0] == FRONT and pushed("my-builder")[0] == "my-builder")
    check("4 a member's own line is left alone", pushed(FRONT, OWNER)[0] == FRONT, pushed(FRONT, OWNER))
    os.environ["ANCHOR_PUSH_DOOR"] = "open"
    check("4 a caller that applied the door itself is left alone", pushed(FRONT)[0] == FRONT, pushed(FRONT))
    del os.environ["ANCHOR_PUSH_DOOR"]

    # ---- 5. a back session that cannot take lines: they wait for it, and the front agent gets none
    from stackshot.fleet import liveness as _liveness
    @contextlib.contextmanager
    def back_dead():
        """The back session's pane is gone: nothing runs it that could take a line."""
        real = _liveness.pane_dead
        _liveness.pane_dead = lambda r, *a, **k: "its pane is gone" if str((r or {}).get("name") or "") == BACK else real(r, *a, **k)
        try: yield
        finally: _liveness.pane_dead = real
    door(); fresh(); failing(BACK); out = msg(FRONT, ASK, "my-builder"); settle()
    check("5 a send the back session cannot take is held for it", nothing_to_front() and waiting(BACK) == 1, (out, pushes(), waiting_all()))
    with back_dead():
        fresh(); back_again = retired(BACK); out = msg(FRONT, ASK, "my-builder"); settle(); back_again()
        check("5 a message while the back session is dead or retired is not refused and not given to the front agent", nothing_to_front() and at_back() and "Refused" not in out, (out, pushes(), waiting_all()))
        fresh(); n = sent("projects/solo", HIS, "my-builder"); res = act(n, FRONT, key="projects/solo"); settle()
        check("5 the router's placement with the back session dead goes to it all the same", nothing_to_front() and at_back(), (res, pushes(), waiting_all()))
        fresh(); telling.tell_woken("a1", FRONT, "[stackshot] a1 a notice", tag="wake"); settle()
        check("5 a woken item's notice with the back session dead goes to it, not to the front agent or the fallback order", nothing_to_front() and reached() == [BACK], (pushes(), waiting_all()))
    door(["second-front"]); fresh(); failing(BACK); out = msg(FRONT, ASK, "second-front"); settle()
    check("5 a listed sender's reroute that cannot be sent is held for the back session", nothing_to_front() and waiting(BACK) == 1, (out, pushes(), waiting_all()))
    door()

    from stackshot.fleet import inbox as _inbox
    from stackshot.fleet import retired_recipient as _retired
    real_push = push.resolve, push.send, push.unflushable, _liveness.machine_online_ok, _retired.gone_why
    push.inbox_serves = lambda name: False
    _retired.gone_why = lambda name, *a, **k: "retired in the test"
    def script(text):
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()): rc = push.deliver(FRONT, text, "stackshot keeper")
        return rc, out.getvalue()
    took: list[str] = []
    with back_dead():
        push.resolve = lambda name: ""
        push.unflushable = lambda name: ""; _liveness.machine_online_ok = lambda m: False
        rc, out = script("queued notice")
        check("5 the delivery script queues the line for a back session that is not live, and says why", rc == 1 and out.startswith("queued (front door: held for the back session") and out.strip().endswith(BACK), (rc, out))
        push.resolve = lambda name: "sock" if name == BACK else ""; push.send = lambda sock, text: took.append(text) or True
        with contextlib.redirect_stdout(io.StringIO()): push.flush(BACK)
        check("5 the queued line is delivered once the back session takes lines", len(took) == 1 and "queued notice" in took[0], took)
        push.resolve = lambda name: ""
        push.unflushable = lambda name: "it runs on machine z and nothing there takes its lines"
        rc, out = script("inbox notice")
        check("5 a line this box's queue could never hand over waits in the server's inbox", rc == 1 and out.startswith("inbox (front door: held for the back session"), (rc, out))
        check("5 the retired-recipient sweep leaves the back session's lines alone", _retired.handle(BACK, "x", "my-builder", apply=False) is None)
        got_it = _inbox.take({ID[BACK]: BACK})
        check("5 the inbox hands the line over once the back session is reported live", any("inbox notice" in d["text"] and d["name"] == BACK for d in got_it), got_it)
    push.resolve, push.send, push.unflushable, _liveness.machine_online_ok, _retired.gone_why = real_push

    print(f"{len(ran)-len(fails)}/{len(ran)} checks passed")
    sys.exit(1 if fails else 0)


_parts.main(__file__, "front_agent_door", [("front_door", part_front_door, []), ("front_door_board", part_front_door_board, []), ("front_door_pages", part_front_door_pages, []), ("front_door_routed", part_front_door_routed, [])])
