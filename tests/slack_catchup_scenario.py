"""Scenario test for the Slack receiver's catch-ups (anchorhub/slack.py) on a fake Web API, a fake clock and a made-up journal: no
network, no thread of the receiver is run.

Covers: after a new connection, a missed message, a missed reply in an older thread and a missed edit are each reported once,
and one that arrived live is not reported again, a restart included; a rate-limit answer is waited out; a failed catch-up stays
owed; the gaps read from the journal, a restart with no stop line included; the one-time recovery, one count per gap, capped per
channel, and no message text in its log; a failed live report stays owed; a read cut at the page limit goes on and `synced`
waits; an unreadable or wrong-typed saved state; the retry backoff; an edit that changes nothing stays silent, one that adds a
file is told.

    tests/run-suite slack_catchup     → exit 0 / 1"""
import sys, os, re, types, logging, threading
SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _scratch, _instance, _env
tmp = _scratch.mkdtemp(prefix="slackcatch-")
_env.write(tmp, _instance.apply(_instance.base_toml()))
os.makedirs(f"{tmp}/state/anchor-hub"); sys.path.insert(0, STACK); logging.disable(logging.NOTSET)
from stackshot.anchors.anchorhub import core, slack

fails, ran = [], []
def check(name, cond, got=None):
    ran.append(name)
    if not cond: fails.append(name); print(f"FAIL {name}: {got!r}")

lines = []
class Grab(logging.Handler):
    def emit(self, record): lines.append(record.getMessage())
core.log.addHandler(Grab()); core.log.propagate = False

class NoThread:
    def __init__(self, *a, **k): pass
    def start(self): pass
NOW = 1_800_000_000.0
clock = types.SimpleNamespace(t=NOW)
slack.time = types.SimpleNamespace(time=lambda: clock.t)
slack.threading = types.SimpleNamespace(Thread=NoThread, Lock=threading.Lock)
CID, CH = "C1", "slack:C1"

def msg(at, text, who="U2", **more): return {"ts": f"{at:.6f}", "user": who, "text": text, **more}

class Limited(Exception):
    response = types.SimpleNamespace(status_code=429, headers={"Retry-After": "7"}, get=lambda k, d=None: "ratelimited" if k == "error" else d)

class Web:
    def __init__(self): self.top, self.threads, self.failures, self.per, self.by, self.broken = [], {}, [], 1000, {}, set()
    def page(self, messages, cursor):
        at = int(cursor or 0); more = at + self.per < len(messages)
        return {"messages": messages[at:at + self.per], "response_metadata": {"next_cursor": str(at + self.per) if more else ""}}
    def conversations_history(self, channel, oldest, limit, cursor=None):
        if self.failures: raise self.failures.pop(0)
        if channel in self.broken: raise OSError("this channel fails")
        return self.page([m for m in reversed(self.by.get(channel, self.top)) if float(m["ts"]) > float(oldest)], cursor)
    def conversations_replies(self, channel, ts, limit, cursor=None):
        return self.page([m for m in self.top if m["ts"] == ts] + self.threads[ts], cursor)
    def chat_getPermalink(self, channel, message_ts): return {"permalink": f"https://x.slack.com/archives/{channel}/p{message_ts.replace('.', '')}"}

class Stop:
    def __init__(self): self.waits = []
    def wait(self, s): self.waits.append(s); return False
    def is_set(self): return False

def receiver(web, saved):
    hub = core.Hub(); out = []
    hub.bindings = {CH: {"ops"}}; hub.saved = {"slack": saved} if saved is not None else {}
    hub.event = lambda anchor, summary, kind="slack": out.append((kind, summary["ts"], summary["text"]))
    hub.persist = lambda: "saved"; hub.stopping = Stop()
    r = slack.SlackReceiver(hub)
    r.web, r.me, r.names, r.gone = web, "U1", {CID: "#general", "U2": "Dana"}, set()
    r.client = types.SimpleNamespace(session_id=lambda: "s", is_connected=lambda: True)
    r.restore(hub.saved.get("slack") or {})
    return r, out

def event(r, m, **more):
    client = types.SimpleNamespace(send_socket_mode_response=lambda x: None)
    r.handle(client, types.SimpleNamespace(type="events_api", envelope_id="e", payload={"event": {"type": "message", "channel": CID, **m, **more}}))
sys.modules["slack_sdk.socket_mode.response"] = types.SimpleNamespace(SocketModeResponse=lambda **k: None)

def hello(r): r.hello(r.client, {"type": "hello"})

# a break: one message, one reply in an older thread and one edit are missed; one message arrived live
web = Web()
parent = msg(NOW - 5000, "old parent", reply_count=1, latest_reply=f"{NOW - 4000:.6f}")
edited = msg(NOW - 3000, "old text")
web.top = [parent, edited]; web.threads[parent["ts"]] = [msg(NOW - 4000, "old reply", thread_ts=parent["ts"])]
r, out = receiver(web, {"hw": {}, "synced": NOW - 10, "recovered": True})
live = msg(NOW + 1, "seen live"); web.top.append(live); event(r, live)
missed = msg(NOW + 2, "missed"); web.top.append(missed)
reply = msg(NOW + 3, "missed reply", thread_ts=parent["ts"]); web.threads[parent["ts"]].append(reply)
parent.update(reply_count=2, latest_reply=reply["ts"])
edited.update(text="new text", edited={"ts": f"{NOW + 4:.6f}"})
clock.t = NOW + 30; hello(r); why = r.resume()
check("reconnect: the missed edit, message and thread reply are reported, the live one once, nothing old",
      why is None and sorted((k, ts) for k, ts, _ in out) == sorted([("slack", live["ts"]), ("slack", missed["ts"]), ("slack", reply["ts"]), ("slack-edit", edited["ts"])]), (why, out))
check("reconnect: nothing stays owed", r.due is False and r.synced == NOW + 30, (r.due, r.synced))
n = len(out); event(r, reply); event(r, {"message": edited, "previous_message": {"text": "old text"}}, subtype="message_changed", ts=f"{NOW + 4:.6f}")
hello(r); r.resume()
check("no double notice: a late live copy and a second catch-up report nothing", len(out) == n, out[n:])
r2, out2 = receiver(web, r.position()); hello(r2); r2.resume()
check("no double notice after a restart: the reported ids are saved", out2 == [], out2)

# rate limit and failure
web.top.append(msg(NOW + 40, "later")); web.failures = [Limited()]
clock.t = NOW + 60; hello(r); why = r.resume()
check("a 429 is waited out for its Retry-After, then the read goes on", why is None and r.hub.stopping.waits == [7] and out[-1][1] == f"{NOW + 40:.6f}", (why, r.hub.stopping.waits))
web.top.append(msg(NOW + 70, "after an outage")); web.failures = [OSError("down")]; before = r.synced
clock.t = NOW + 90; hello(r); why = r.resume()
check("a failed catch-up stays owed and `synced` does not move", why and r.due and r.synced == before, (why, r.due, r.synced))
check("…and the next try reports it", r.resume() is None and out[-1][1] == f"{NOW + 70:.6f}" and not r.due, out[-1])

# the journal
def j(at, text, pid=1): return f"{at:.6f} host uv[{pid}]: 2027-01-15 12:00:00,000 INFO {text}"
def new(at, sid, pid=1): return j(at, f"A new session has been established (session id: {sid})", pid)
G = NOW - 100_000
journal = "\n".join([
    new(G, "a"),
    j(G + 100, "The connection has been closed (session id: a)"), new(G + 100.2, "b"),          # a planned refresh: no gap
    j(G + 200, "The connection seems to be stale. Disconnecting... (session id: b, reason: disconnected for 20+ seconds)"),
    j(G + 200.1, "The connection has been closed (session id: b)"), new(G + 201, "c"),
    j(G + 500, "stopping: 0 delivery(ies) in flight"), new(G + 521, "d"),
    j(G + 600, "delivered | [anchor] a message that says stopping: now"), new(G + 700, "e")])
seen, gaps = slack.gaps_from_journal(journal)
check("journal: a stale connection and a restart are gaps, a planned refresh is not", seen and gaps == [(G + 179, G + 201), (G + 499, G + 521)], gaps)

# the one-time recovery
web = Web(); clock.t = NOW; lines.clear()
web.top = [msg(G + 50, "before the gaps"), msg(G + 190, "private words one"), msg(G + 195, "private words two"), msg(G + 510, "private words three"),
           msg(G + 600, "between gaps")]
slack.journal = lambda: journal
r, out = receiver(web, {"hw": {CID: G}})
r.recover()
check("recovery: what was posted inside a gap, nothing else", [ts for _, ts, _ in out] == [f"{G + t:.6f}" for t in (190, 195, 510)], out)
counts = [int(m[1]) for line in lines if (m := re.search(r"recovered the gap .*: (\d+) message", line))]
check("recovery: one count per gap", counts == [2, 1], lines)
check("recovery: no message text in the log", not any("private words" in line for line in lines), lines)
r.recover()
check("recovery: once, and saved as done", len(out) == 3 and r.position()["recovered"] is True, out)
r, out = receiver(web, None); r.recover()
check("recovery: a hub with no saved state has no past to recover", out == [] and r.recovered, out)

# a restart with no stop line: another process id is a gap, from systemd's line of the end, else from the last line
crash = "\n".join([new(G, "a"), j(G + 50, "delivered"), f"{G + 300:.6f} host systemd[9]: anchor-hub.service: Main process exited, code=killed",
                   new(G + 320, "b", 2), j(G + 400, "delivered", 2), new(G + 450, "c", 3)])
seen, gaps = slack.gaps_from_journal(crash)
check("journal: a crash and a kill with no line at all are gaps", gaps == [(G + 300, G + 320), (G + 400, G + 450)], gaps)

# the recovery reaches 60 s before a gap, and is capped per channel
web = Web(); clock.t = NOW; lines.clear()
slack.journal = lambda: journal
web.top = [msg(G + 130, "in the margin")]
r, out = receiver(web, {"hw": {}}); r.recover()
check("recovery: the 60 s before a gap are read too", [ts for _, ts, _ in out] == [f"{G + 130:.6f}"], out)
web.top = [msg(G + 180 + i * 0.5, f"missed {i}") for i in range(25)]
r, out = receiver(web, {"hw": {}}); r.recover()
check("recovery: the newest RECOVER_CAP of a channel, and the first says how many were left out",
      len(out) == slack.RECOVER_CAP and out[0][1] == f"{G + 182.5:.6f}" and "5 earlier missed" in out[0][2] and "left out" not in out[1][2], (len(out), out[:2]))
n = len(out); r.catch_up(G)
check("recovery: what was left out is not reported later", len(out) == n, out[n:])

# a live report that fails leaves a catch-up owed, though a later message moved the newest seen
web = Web(); clock.t = NOW
r, out = receiver(web, {"hw": {}, "synced": NOW - 10, "recovered": True})
deliver = r.hub.event
def down(*a, **k): raise OSError("delivery down")
lost = msg(NOW - 500, "lost live"); web.top.append(lost); r.hub.event = down
try: event(r, lost)
except OSError: pass
r.hub.event = deliver
event(r, {"message": lost, "previous_message": {"text": "lost live"}}, subtype="message_changed", ts=f"{NOW - 499:.6f}")
check("a failed live report: owed from before it", r.due and r.synced == NOW - 500, (r.due, r.synced))
r.resume()
check("…and the catch-up reports it", [ts for _, ts, _ in out] == [lost["ts"]] and not r.due, (out, r.due))

# more than PAGES pages: the next pass goes on, `synced` waits
web = Web(); web.per = 1; clock.t = NOW; pages = slack.PAGES; slack.PAGES = 2
web.top = [msg(NOW - 50 + i, f"m{i}") for i in range(5)]
r, out = receiver(web, {"hw": {}, "synced": NOW - 100, "recovered": True}); lines.clear(); hello(r); r.resume()
check("a cut read: owed, `synced` not moved, and the warning names the end",
      len(out) == 2 and r.due and r.synced == NOW - 100 and any("older messages are not read yet" in line for line in lines), (len(out), r.due, r.synced, lines))
clock.t = NOW + 60; r.resume(); r.resume()
check("…the next passes read the rest, once each, and `synced` moves to the round's start",
      sorted(ts for _, ts, _ in out) == [m["ts"] for m in web.top] and not r.due and r.synced == NOW, (out, r.due, r.synced))
slack.PAGES = pages

# a saved state that cannot be read, or holds the wrong types
os.makedirs(os.path.dirname(core.CURSORS), exist_ok=True)
with open(core.CURSORS, "w") as f: f.write("{nope")
lines.clear(); hub = core.Hub()
check("an unreadable cursors.json is told and marked", hub.saved == {} and hub.saved_bad and any("could not be read" in line for line in lines), (hub.saved, lines))
os.unlink(core.CURSORS)
r = slack.SlackReceiver(hub); r.restore({})
check("…and the recovery still runs", r.recovered is False)
r, out = receiver(Web(), {"hw": {CID: "x", "C2": 5}, "sent": [1], "said": {"a": 3}, "synced": "soon", "recovered": "yes"})
check("wrong-typed values are left out, not fatal", r.hw == {"C2": 5.0} and r.sent == {} and r.said == {} and r.synced is None and r.recovered is False, r.position())

# a catch-up that keeps failing waits longer each time
web = Web(); clock.t = NOW
r, out = receiver(web, {"hw": {}, "synced": NOW - 10, "recovered": True})
r.hub.status["slack"] = {}; r.hub.health = lambda *a: None; r.times = core.PollSchedule(health_at=NOW + 10**6)
web.failures = [OSError("down")] * 10; hello(r); tries = []
for i in range(16):
    clock.t = NOW + i * slack.WATCH; left = len(web.failures); r.watch_pass()
    if len(web.failures) < left: tries.append(i)
check("a failing catch-up is tried after 1, 2, 4 and 8 passes", tries == [0, 1, 3, 7, 15], tries)

# an edit that changes neither text nor files is silent in a catch-up too; a file added after an edit is told
web = Web(); clock.t = NOW
r, out = receiver(web, {"hw": {}, "synced": NOW - 100, "recovered": True})
same = msg(NOW - 50, "as before", edited={"ts": f"{NOW - 40:.6f}"}); web.top = [same]
event(r, {"message": same, "previous_message": {"text": "as before"}}, subtype="message_changed", ts=f"{NOW - 40:.6f}")
r.catch_up(NOW - 45)
check("an unchanged edit: silent live and caught up", out == [], out)
changed = {**same, "text": "new words"}
event(r, {"message": changed, "previous_message": {"text": "as before"}}, subtype="message_changed", ts=f"{NOW - 30:.6f}")
with_file = {**changed, "files": [{"id": "F1", "name": "a.txt"}]}
event(r, {"message": with_file, "previous_message": {"text": "new words"}}, subtype="message_changed", ts=f"{NOW - 20:.6f}")
check("a file added under the same edited.ts is told", [k for k, _, _ in out] == ["slack-edit", "slack-edit"], out)

# an unchanged event while a catch-up or the recovery is owed records nothing: the edit missed before it is still told
web = Web(); clock.t = NOW
r, out = receiver(web, {"hw": {}, "synced": NOW - 100, "recovered": True})
missed = msg(NOW - 500, "edited in the break", edited={"ts": f"{NOW - 40:.6f}"}); web.top = [missed]
def unfurl(r, m): event(r, {"message": m, "previous_message": {"text": m["text"]}}, subtype="message_changed", ts=f"{NOW - 5:.6f}")
hello(r); unfurl(r, missed); r.resume()
check("an unfurl before the catch-up does not silence the missed edit", [k for k, _, _ in out] == ["slack-edit"], out)
r, out = receiver(web, {"hw": {}}); unfurl(r, missed)
check("…nor is one recorded while the recovery is owed", r.said == {}, r.said)

# the recovery: a failing channel holds no other back, and only it stays owed
web = Web(); clock.t = NOW; slack.journal = lambda: journal
web.by = {CID: [msg(G + 190, "one")], "C2": [msg(G + 195, "two")]}; web.broken = {"C2"}
r, out = receiver(web, {"hw": {}}); r.hub.bindings["slack:C2"] = {"ops"}
try: r.recover()
except OSError: pass
check("recovery: the readable channel goes out while another fails", [ts for _, ts, _ in out] == [f"{G + 190:.6f}"] and not r.recovered, (out, r.recovered))
web.broken = set(); r.recover()
check("…the failed one follows, nothing twice", [ts for _, ts, _ in out] == [f"{G + 190:.6f}", f"{G + 195:.6f}"] and r.recovered, (out, r.recovered))

# two channels over the page limit: a finished one is not started again while the other pages
web = Web(); web.per = 1; clock.t = NOW; slack.PAGES = 2
web.by = {CID: [msg(NOW - 50 + i, "a") for i in range(3)], "C2": [msg(NOW - 40 + i, "b") for i in range(5)]}
r, out = receiver(web, {"hw": {}, "synced": NOW - 100, "recovered": True}); r.hub.bindings["slack:C2"] = {"ops"}
hello(r); r.resume(); r.resume(); r.resume()
check("two long channels: `synced` moves when the longer one is read", len(out) == 8 and not r.due and r.synced == NOW, (len(out), r.due, r.synced, r.rest))

# a channel unbound while it pages is dropped
web = Web(); web.per = 1; web.top = [msg(NOW - 50 + i, "m") for i in range(5)]
r, out = receiver(web, {"hw": {}, "synced": NOW - 100, "recovered": True}); hello(r); r.resume()
r.hub.bindings = {}; r.resume()
check("unbound while paging: the catch-up ends", r.rest == {} and not r.due and r.synced == NOW, (r.rest, r.due, r.synced))
web.top = [msg(G + 180 + i, "m") for i in range(5)]
r, out = receiver(web, {"hw": {}}); r.recover()
paging = list(r.recover_rest); r.hub.bindings = {}; r.recover()
check("…and so does the recovery", paging == [CID] and r.recover_rest == {} and r.recovered, (paging, r.recover_rest, r.recovered))
slack.PAGES = pages

# the content hash is kept for watched channels alone
r, out = receiver(Web(), {"hw": {}, "synced": NOW - 100, "recovered": True})
event(r, msg(NOW, "elsewhere"), channel="C9")
check("an unwatched channel leaves no record", len(out) == 1 and r.said == {} and r.sent == {}, (out, r.said, r.sent))

print(("ok" if not fails else "FAILED") + f": slack catch-up scenario, {len(ran)} checks" + (f", {len(fails)} failed" if fails else ""))
sys.exit(1 if fails else 0)
