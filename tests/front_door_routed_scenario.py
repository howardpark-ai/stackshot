"""Scenario test for the front agent's door on the paths that are not the message tool - fixture data, no live store, no network, no server.

A board with `[front] agent` and `[front] back` sends what is for the front agent to its back session. The message tool did (front_door scenarios); these paths delivered to the front agent all the same:
  1. The router's pass to the front agent: placed there, or the fallback after the background agent could not be reached; the person there or away. The sender is told; the back session's own message passes.
     No other session reaches the front agent: its own question's answer and the result of work it handed over go to the back session too, by the message tool and the router.
  2. A batch line split by item mover, and a failed reroute filed for the front agent.
  3. A queue-place line of a woken item.
  4. The delivery script (fleet/push.py), which every other notice goes through (keeper relays, fleet flags, the audit, returns of undelivered lines).

    tests/run-suite front_door_routed   -> exit 0 / 1"""
import io, contextlib, datetime, json, logging, os, pathlib, re, sys, threading, time

SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _scratch, _instance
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
    _cfg.CFG["front"] = {} if listed is None else {"to_background_senders": listed}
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
_cfg.CFG["front"] = {"back": BACK, "agent": FRONT}
def sent(key, text, sender, **kw):
    """A real message to a project page with the switch off, so it is recorded and stashed as the relay does it -> the notice."""
    keep = _cfg.CFG.get("front"); switches()
    try:
        out = msg(key, text, sender, **kw); settle()
    finally: _cfg.CFG["front"] = keep
    nid = re.search(r"router rules notice (\w+)", out).group(1)
    return next(n for n in routing.read(key) if n["id"] == nid)
def act(n, target, key="projects/beta", prior=None, **ln):
    line = {"id": n["id"], "ruling": "passed", "target": target, "reason": "it fits", "for_owner": False, "source": "code", "rule": "for-agent", "item": "", **ln}
    return _live._act(n, key, key, line, _router.Context(), prior or {})
HIS = f"{mark()}\na12: decide whether the export ships"      # his open item: the router gives the front agent a turn for it
def door(listed=None):
    _cfg.CFG["front"] = {"back": BACK, "agent": FRONT, **({} if listed is None else {"to_background_senders": listed})}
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
_cfg.CFG["front"] = {"back": BACK, "agent": "other-front"}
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
_cfg.CFG["front"] = {"back": BACK, "agent": FRONT, "result_turn_agents": [FRONT]}
fresh(); asked(FRONT, "my-builder", question=False); out = msg(FRONT, ANSWER, "my-builder"); settle()
check("1b the result of work the front agent handed over goes to the back session", to_back_only(), (out, pushes(), waiting_all()))
fresh(); n = sent("projects/solo", ANSWER, "my-builder"); asked(FRONT, "my-builder", question=False); res = act(n, FRONT, key="projects/solo"); settle()
check("1b the router's result pass goes to the back session", to_back_only(), (res, pushes(), waiting_all()))
_cfg.CFG["front"] = {"agent": FRONT}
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
