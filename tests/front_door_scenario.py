"""Scenario test for the front agent's single door - fixture data, no live store, no network, no server.

`[front] back` (empty by default) names the one back session that stands at the board's front agent's door: a message or notice for the front agent goes to it, and a new write that puts the front agent in observers, then, needs or mover is refused.

Covers:
  0. The key: empty by default, a value of the wrong kind reads as no door.
  1. Without the key nothing changes: a message and a notice reach the front agent.
  2. A message to the front agent goes to the back session (the reply says so); the person himself, the back session, and a marked message that names an open item of his go through to the front agent.
  3. A back session that is gone, or that cannot take the push, leaves the door open: the front agent gets it.
  4. A notice (tell_woken) for the front agent goes to the back session; the person's board answer goes to the front agent only when the item's tell_him names it.
  5. A new observers / then / needs / mover write naming the front agent is refused with the back session's name; a value already stored stays; any other name passes.

  6. The other direction: a marked message that names an open item of the owner's, from a session that is no member and not the back session, sent to the back session, to an old name of the front agent or to the front agent's project page, is
     delivered to the front agent and the reply says it was rerouted; plain text, an item-less mark, the back session's own message and a board with no key are not touched.

    tests/run-suite front_door   -> exit 0 / 1"""
import contextlib, datetime, json, logging, os, pathlib, re, sys, threading, time

SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _scratch, _instance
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
NAMES = ("my-front", "second-front", "my-builder", "my-docs", "other-front", "other-builder", "solo-front", "quiet-front", "outside-session")
ID = {name: f"{d}" * 8 + f"-{d * 4}-4{d * 3}-8{d * 3}-" + d * 12 for name, d in zip(NAMES, "123456789")}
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
    _cfg.CFG["front"] = {} if back is None else {"back": back, "agent": agent}
def alive(v):
    _front_turn.door_alive = lambda b: v
def lead(out): return out.startswith("Sent to my-builder, my-front's back session, instead of my-front")
HIS = f"{mark()}\na3: decide whether the export ships"

# ---- 0. the key
_cfg.CFG.pop("front", None)
check("0 no [front] table: no door", _front_turn.door_back() == "")
for bad in (True, 3, ["x"]):
    _cfg.CFG["front"] = {"back": bad}
    check(f"0 back = {bad!r} reads as no door", _front_turn.door_back() == "")
door(); alive(True)
check("0 a set key is the door", _front_turn.door_back() == "my-builder" and _front_turn.door_for("my-front") == "my-builder" and _front_turn.door_for("other-front") == "" and _front_turn.door_for("my-builder") == "")

# ---- 1. no key: unchanged
door(None); fresh(); out = msg("my-front", ASK, "my-docs"); settle()
check("1 no key: a message to the front agent reaches it (held for its turn)", (len(got("my-front")) == 1 or waiting("my-front") == 1) and got("my-builder") == [] and waiting("my-builder") == 0, out)
_cfg.CFG["front"] = {"agent": "my-front"}; fresh(); out = msg("my-front", ASK, "my-docs"); settle()
check("1 agent but no back: the same", (len(got("my-front")) == 1 or waiting("my-front") == 1) and got("my-builder") == [] and waiting("my-builder") == 0, out)

# ---- 2. a message to the front agent
door(); alive(True); fresh(); out = msg("my-front", ASK, "my-docs"); settle()
check("2 an unmarked message goes to the back session", lead(out) and len(got("my-builder")) == 1 and got("my-front") == [] and waiting("my-front") == 0, out)
fresh(); out = msg("my-front", ASK, "my-docs", fyi=True); settle()
check("2 an fyi goes to the back session too (held for its turn)", (len(got("my-builder")) == 1 or waiting("my-builder") == 1) and got("my-front") == [] and waiting("my-front") == 0, out)
fresh(); out = msg("my-front", HIS, "my-docs"); settle()
check("2 the mark with an open item of his passes to the front agent", not lead(out) and got("my-builder") == [] and (len(got("my-front")) == 1 or waiting("my-front") == 1), out)
fresh(); out = msg("my-front", f"{mark()}\nthe build is done, no action needed.", "my-docs"); settle()
check("2 the mark with no item named goes to the back session", lead(out) and len(got("my-builder")) == 1 and got("my-front") == [], out)
fresh(); out = msg("my-front", ASK, "my-builder"); settle()
check("2 the back session itself reaches the front agent", not lead(out) and got("my-builder") == [] and (len(got("my-front")) == 1 or waiting("my-front") == 1), out)
fresh(); out = msg("my-front", ASK, "Oliver"); settle()
check("2 the person himself reaches the front agent", not lead(out) and got("my-builder") == [], out)
fresh(); out = msg("other-front", ASK, "my-docs"); settle()
check("2 a message for another agent is not touched", not lead(out) and got("my-builder") == [], out)

fresh(); out = msg("my-front", "[answer]\nthe export ships Friday.", "my-docs"); settle()
check("2 a reply whose first line is [answer] is delivered to the front agent, not redirected", not lead(out) and got("my-builder") == [] and waiting("my-builder") == 0 and (len(got("my-front")) == 1 or waiting("my-front") == 1), out)
fresh(); asked("my-front", "my-docs"); out = msg("my-front", "the export ships Friday.", "my-docs"); settle()
check("2 a reply to a question the front agent put to the sender a minute ago is delivered to it", not lead(out) and got("my-builder") == [] and waiting("my-builder") == 0 and (len(got("my-front")) == 1 or waiting("my-front") == 1), out)
fresh(); out = msg("my-front", "the export ships Friday.", "my-docs"); settle()
check("2 the same words with no question asked are redirected to the back session", lead(out) and len(got("my-builder")) == 1, out)

fresh(); out = msg("my-front", "[answer]xyz\nthe export ships Friday.", "my-docs"); settle()
check("2 a first line that runs on after [answer] with no space is redirected like an unmarked message", lead(out) and len(got("my-builder")) == 1 and got("my-front") == [], out)
fresh(); out = msg("my-front", "[Answer] the export ships Friday.", "my-docs"); settle()
check("2 [Answer] and a space on the first line is delivered to the front agent", not lead(out) and got("my-builder") == [] and (len(got("my-front")) == 1 or waiting("my-front") == 1), out)
fresh(); out = msg("my-front", "[answer]\tthe export ships Friday.", "my-docs"); settle()
check("2 [answer] and a tab on the first line is delivered to the front agent", not lead(out) and got("my-builder") == [] and (len(got("my-front")) == 1 or waiting("my-front") == 1), out)
fresh(); out = msg("my-front", "[answer]: the export ships Friday.", "my-docs"); settle()
check("2 [answer]: (a colon after the bracket) is no marker: redirected to the back session", lead(out) and len(got("my-builder")) == 1 and got("my-front") == [], out)
fresh(); out = msg("my-front", "[answers] the export ships Friday.", "my-docs"); settle()
check("2 [answers] (a longer word in the brackets) is no marker: redirected to the back session", lead(out) and len(got("my-builder")) == 1 and got("my-front") == [], out)
fresh(); out = msg("my-front", "\n\n  [answer] the export ships Friday.", "my-docs"); settle()
check("2 blank lines and indent before [answer] still make it the first line: delivered to the front agent", not lead(out) and got("my-builder") == [] and (len(got("my-front")) == 1 or waiting("my-front") == 1), out)
fresh(); out = msg("my-front", "the export ships Friday.\n[answer] yes", "my-docs"); settle()
check("2 [answer] on a later line is no marker: redirected to the back session", lead(out) and len(got("my-builder")) == 1 and got("my-front") == [], out)
fresh(); asked("my-front", "my-docs", minutes=25 * 60); out = msg("my-front", "the export ships Friday.", "my-docs"); settle()
check("2 a reply to a question put 25 hours ago is redirected to the back session", lead(out) and len(got("my-builder")) == 1 and got("my-front") == [], out)
fresh(); asked("my-front", "my-docs", minutes=23 * 60); out = msg("my-front", "the export ships Friday.", "my-docs"); settle()
check("2 a reply to a question put 23 hours ago is delivered to the front agent", not lead(out) and got("my-builder") == [] and (len(got("my-front")) == 1 or waiting("my-front") == 1), out)
fresh(); asked("my-front", "my-docs", question=False); out = msg("my-front", "the export ships Friday.", "my-docs"); settle()
check("2 a reply to a message the front agent did not mark question=true is redirected to the back session", lead(out) and len(got("my-builder")) == 1 and got("my-front") == [], out)

# ---- 3. the door fails open
alive(False); fresh(); out = msg("my-front", ASK, "my-docs"); settle()
check("3 a back session that is gone: the front agent gets it", not lead(out) and got("my-builder") == [] and (len(got("my-front")) == 1 or waiting("my-front") == 1), out)
alive(True); fresh(); failing("my-builder"); out = msg("my-front", ASK, "my-docs"); settle()
check("3 a back session that cannot take the push: the front agent gets it", not lead(out) and (len(got("my-front")) == 1 or waiting("my-front") == 1), out)

# ---- 4. notices
def notice(owner, gid, tag):
    th = telling.tell_woken(gid, owner, f"[stackshot] {gid} a notice", tag=tag); settle()
    return th
alive(True); door(); fresh(); notice("my-front", "a1", "wake")
check("4 a notice for the front agent goes to the back session", len(got("my-builder")) == 1 and got("my-front") == [] and waiting("my-front") == 0, pushes())
fresh(); notice("my-front", "a1", "answer")
check("4 a board answer on an item not opened at the front agent goes to the back session", len(got("my-builder")) == 1 and got("my-front") == [], pushes())
fresh(); notice("my-front", "a5", "answer")
check("4 a board answer on an item that lists the front agent in tell_him stays with it", got("my-builder") == [], pushes())
fresh(); alive(False); notice("my-front", "a1", "wake")
check("4 back session gone: the notice stays with the front agent", got("my-builder") == [], pushes())
door(None); alive(True); fresh(); notice("my-front", "a1", "wake")
check("4 no key: the notice stays with the front agent", got("my-builder") == [], pushes())

# ---- 5. refused writes
from stackshot.service import gates
def refused(fn, *a, **k):
    try: fn(*a, **k)
    except ToolError as e: return str(e)
    return ""
door(); alive(True)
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

# ---- 6. the other direction: for the front agent, sent to the back session, an old name of the front agent or its project page
OLD = "my-front-old"
links = T / "links"; (links / "a").mkdir(parents=True)
def registry(aliases):
    rows = {ID[n]: {"id": ID[n], "name": n, "aliases": aliases.get(n, []), "state": "live", "transcripts": []} for n in NAMES}
    (links / "a/session-registry.json").write_text(json.dumps({"schema": 1, "machine": "a", "written": "2026-01-01T00:00:00Z", "sessions": rows}))
    from stackshot.fleet import sessions_registry as _sr_
    _sr_._CACHE.update(at=-1e9)          # read the file again, not the copy of the last call
_cfg.CFG["client"] = {**_cfg.CFG.get("client", {}), "session_links": str(links)}
registry({"my-front": [OLD]})
def rer(out): return out.startswith("Rerouted: ") and "my-front" in out
def at_front(): return len(got("my-front")) == 1 or waiting("my-front") == 1
door(); alive(True)
for label, to in (("the back session", "my-builder"), ("an old name of the front agent", OLD), ("the front agent's project page", "projects/alpha")):
    fresh(); out = msg(to, HIS, "my-docs"); settle()
    check(f"6 a marked message naming an open item of his, sent to {label}, is delivered to the front agent and says so", rer(out) and f"Rerouted: {to}" in out and at_front() and got("my-builder") == [] and waiting("my-builder") == 0, (out, pushes()))
fresh(); out = msg("my-builder", HIS, "outside-session"); settle()
check("6 the same from another session that is no member", rer(out) and at_front() and got("my-builder") == [], (out, pushes()))
fresh(); out = msg("my-builder", ASK, "my-docs"); settle()
check("6 plain work text to the back session stays with it", not rer(out) and len(got("my-builder")) == 1 and got("my-front") == [] and waiting("my-front") == 0, (out, pushes()))
fresh(); out = msg("my-builder", f"{mark()}\nthe build is done, no action needed.", "my-docs"); settle()
check("6 a mark with no open item named stays with the back session", not rer(out) and len(got("my-builder")) == 1 and got("my-front") == [], (out, pushes()))
fresh(); out = msg(OLD, ASK, "my-docs"); settle()
check("6 plain text to an old name does not take the new route", not rer(out), out)
fresh(); out = msg("my-builder", HIS, "Oliver"); settle()
check("6 the person's own message to the back session is untouched", not rer(out) and len(got("my-builder")) == 1 and got("my-front") == [], (out, pushes()))
fresh(); out = msg("my-front", HIS, "my-builder"); settle()
check("6 a message from the back session is untouched", not rer(out) and got("my-builder") == [], out)
fresh(); out = msg("my-front", HIS, "my-docs"); settle()
check("6 a message to the front agent by its own name goes the door's usual way", not rer(out) and at_front(), out)
alive(False); fresh(); out = msg("my-builder", HIS, "my-docs"); settle()
check("6 a back session that is gone: nothing is rerouted", not rer(out) and len(got("my-builder")) == 1, (out, pushes()))
door(None); alive(True); fresh(); out = msg("my-builder", HIS, "my-docs"); settle()
check("6 no [front] back key: nothing changes", not rer(out) and len(got("my-builder")) == 1 and got("my-front") == [], (out, pushes()))
door(); alive(True); registry({}); fresh(); out = msg(OLD, HIS, "my-docs"); settle()
check("6 a name the registry gives the front agent no more is not rerouted", not rer(out), out)

print(f"{len(ran)-len(fails)}/{len(ran)} checks passed")
sys.exit(1 if fails else 0)
