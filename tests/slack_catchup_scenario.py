"""Scenario test for the Slack receiver's catch-ups (anchorhub/slack.py) on a fake Web API, a fake clock and a made-up journal: no
network, no thread of the receiver is run.

Covers: after a new connection, a missed message, a missed reply in an older thread and a missed edit are each reported once,
and one that arrived live is not reported again, a restart included; a rate-limit answer is waited out; a failed catch-up stays
owed; the gaps read from the journal; the one-time recovery, one count per gap and no message text in its log.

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
    def __init__(self): self.top, self.threads, self.failures = [], {}, []
    def conversations_history(self, channel, oldest, limit, cursor=None):
        if self.failures: raise self.failures.pop(0)
        return {"messages": [m for m in reversed(self.top) if float(m["ts"]) > float(oldest)]}
    def conversations_replies(self, channel, ts, limit, cursor=None):
        return {"messages": [m for m in self.top if m["ts"] == ts] + self.threads[ts]}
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
def j(at, text): return f"{at:.6f} host uv[1]: 2027-01-15 12:00:00,000 INFO {text}"
def new(at, sid): return j(at, f"A new session has been established (session id: {sid})")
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

print(("ok" if not fails else "FAILED") + f": slack catch-up scenario, {len(ran)} checks" + (f", {len(fails)} failed" if fails else ""))
sys.exit(1 if fails else 0)
