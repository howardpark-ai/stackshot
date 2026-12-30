"""Scenario test for session claims — fixture data, no live store, no network.

The rule: a session stays with the machine that first reported it, and moves on the server's own record (stackshot/fleet/claims.py). [client] session_claims "log", the default, changes no answer
and no row and writes a `session_claim_would_refuse` access-log line; "off" writes none; "enforce" does not load. In every mode: `seen` counts for the caller's own rows, a machine letter that
stored rows carry is not handed out again, and a state file that cannot be parsed is neither served nor written over. An owner record its owner has moved gives the session at once, and a sala
machine may take over the record of a machine that is not reporting.

    tests/run-suite session_claim        → exit 0 / 1"""
import json, os, re, sys, pathlib, threading, time
SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _scratch, _instance, _env
tmp = _scratch.mkdtemp(prefix="claims-"); T = pathlib.Path(tmp)
toml = _instance.apply(_instance.base_toml())
toml += '\n[[members]]\nname = "Pat Example"\nemails = ["owner@example.test"]\nadmin = true\n'
toml, n = re.subn(r'(?m)^sala_machines = \[\]', 'sala_machines = ["box-one", "box-two", "box-three"]', toml); assert n == 1
_env.write(tmp, toml, prefixes=True, rulebook=False, rules=False)
for k in ("STACKSHOT_URL", "ANCHOR_PUSH_MODE", "PUSH_FROM", "STACKSHOT_CLIENT_PASS"): os.environ.pop(k, None)
for d in ("store/a", "fleet/a", "state/anchor-hub", "brain/projects", "secrets"): (T / d).mkdir(parents=True)
(T / "fleet/a/sessions.json").write_text("{}"); (T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "testbox", "claude": "1.0.0"}))

ran, fails = [], []


def check(name, cond, got=None):
    ran.append(name)
    if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:700]}" if got is not None else ""))


from starlette.testclient import TestClient
from stackshot.core import config as _cfg
from stackshot.fleet import claims, client, clients, inbox, owners
from stackshot.service import claim_notice
from stackshot.tools import session_claims_report as report
from stackshot.web import server
_env.no_publish()

claims.STARTED = 0.0      # the start of this server frees nothing (checked on its own below)
U = lambda k: f"{k:08d}-0000-4000-8000-000000000000"
auth = lambda machine: {"Authorization": "Bearer " + open(client.mint(machine)).read().strip()}
ONE, TWO = auth("box-one"), auth("box-two")


def setting(**kw):
    _cfg.CFG["client"] = {**_cfg.CFG.get("client", {}), **kw}


def lines(event="session_claim_would_refuse"):
    out = []
    for f in sorted((T / "state/access").glob("*.jsonl")) if (T / "state/access").exists() else []:
        out += [r for r in map(json.loads, f.read_text(encoding="utf-8").splitlines()) if r["event"] == event]
    return out


def got(reason, actor, event="session_claim_would_refuse"):
    return [r for r in lines(event) if r["reason"] == reason and r["actor"] == actor]


def fresh():
    claims._seen.clear()
    for f in (T / "state/access").glob("*.jsonl"):
        f.unlink()


def rows(): return clients.load()["sessions"]


def offline(machine):
    st = clients.load(); st["machines"][machine]["puller"] = "2000-01-01T00:00:00Z"; clients._write(clients.STATE, st)


app = server.mcp.http_app()
with TestClient(app) as c:
    def poll(who, *sessions):
        r = c.post("/client/poll", json={"sessions": [{"uuid": U(k), "name": name} for k, name in sessions], "wait": 0}, headers=who)
        assert r.status_code == 200, r.text
        out = r.json()["deliveries"]
        inbox.ack([i for d in out for i in d["ids"]])
        return sorted(d["name"] for d in out)

    def line(name): return inbox.put(name, f"a line for {name}", "msg", sender="x")

    def clear(): inbox.ack([i["id"] for i in inbox._items()])

    # ============================================================ one machine: nothing is noted
    poll(ONE, (1, "work-a")); poll(ONE, (1, "work-renamed")); poll(ONE, (1, "work-a")); poll(ONE, (11, "work-a"))
    check("a rename and a new conversation on one machine: no line", lines() == [] and lines("session_claim_refused") == [], lines())

    # ============================================================ log mode: answers and rows as ever, one line
    line("work-a")
    check("log mode: the poll is answered as before", poll(TWO, (2, "work-a")) == ["work-a"])
    check("log mode: the row is recorded as before", rows()[U(2)]["name"] == "work-a", rows().get(U(2)))
    hit = got("held_name", "box-two")
    check("log mode: the line names the session, the holder and the claimant", hit and hit[0]["detail"]["holder"] == "box-one" and hit[0]["detail"]["id"] == U(2) and hit[0]["detail"]["name"] == "work-a", lines())
    k = len(lines()); poll(TWO, (2, "work-a"))
    check("log mode: the same claim again writes no second line", len(lines()) == k, lines())
    text = "".join(f.read_text() for f in (T / "state/access").glob("*.jsonl"))
    check("no line holds a token or a line's text", ONE["Authorization"].split()[1] not in text and TWO["Authorization"].split()[1] not in text and "a line for" not in text)
    for v in claims._seen.values():
        v[0] -= claims.WINDOW
    poll(TWO, (2, "work-a"))
    total = sum(v for key, v in report.counts().items() if key[1] == "held_name" and key[4] == "box-two" and key[0] == "would refuse")
    made = sum(r.get("count", 0) for r in got("held_name", "box-two"))
    check("the report sums each line's count, repeats included", total == made and total > len(got("held_name", "box-two")), (total, made, report.counts()))

    fresh()
    r = c.post("/client/owner", json={"op": "claim", "name": "work-a"}, headers=TWO)
    check("log mode: an owner claim of a held name is answered as before and noted", r.status_code == 200 and got("owner_claim", "box-two"), (r.text, lines()))
    owners._save({})
    fresh()
    r = c.post("/client/inbox-hold", json={"keys": ["work-a"], "minutes": 5}, headers=auth("box-other"))
    check("log mode: a hold on a held session is answered as before and noted", r.status_code == 200 and got("hold", "box-other"), (r.status_code, r.text, lines()))
    c.post("/client/inbox-release", json={"keys": ["work-a"]}, headers=auth("box-other"))
    fresh()
    r = c.post("/client/inbox-hold", json={"keys": ["work-a"], "minutes": 5}, headers=TWO)
    check("a sala machine's hold is exempt and not counted", r.status_code == 200 and not got("hold", "box-two"), lines())
    c.post("/client/inbox-release", json={"keys": ["work-a"]}, headers=TWO)

    fresh(); setting(session_claims="off")
    poll(TWO, (3, "work-a"))
    check("off: no line", lines() == [], lines())
    setting(session_claims="log")

    # ============================================================ the caller's own rows
    before = rows()[U(1)]
    fresh()
    r = c.post("/client/seen", json={"uuid": U(1)}, headers=TWO)
    check("seen for another machine's session changes nothing", r.json() == {"ok": False} and rows()[U(1)] == before and got("held_id", "box-two", "session_claim_refused"), (r.text, rows()[U(1)]))
    check("seen for one's own session", c.post("/client/seen", json={"uuid": U(1)}, headers=ONE).json() == {"ok": True})

    # ============================================================ a live transcript id: refused, and not silently
    fresh(); poll(TWO, (11, "work-a"))
    check("another machine's live transcript id is not recorded, with a line", rows()[U(11)]["machine"] == clients.load()["machines"]["box-one"]["letter"] and got("held_id", "box-two", "session_claim_refused"), lines("session_claim_refused"))

    # ============================================================ a move: at once
    clear()
    poll(ONE, (20, "move-on"))
    c.post("/client/owner", json={"op": "claim", "name": "move-on"}, headers=ONE)
    r = c.post("/client/owner", json={"op": "set", "name": "move-on", "epoch": 1, "to": "box-two"}, headers=ONE)
    assert r.status_code == 200, r.text
    fresh(); line("move-on")
    check("a move: the new machine gets the lines at its first poll, the old one online and the session still awake there", poll(TWO, (20, "move-on")) == ["move-on"]
          and rows()[U(20)]["machine"] == clients.load()["machines"]["box-two"]["letter"], rows()[U(20)])
    check("a move on the owner record is no claim to note", lines() == [] and lines("session_claim_refused") == [], lines() + lines("session_claim_refused"))
    line("move-on")
    check("a move: the old machine takes it back neither by its id nor its lines", poll(ONE, (20, "move-on")) == [] and rows()[U(20)]["machine"] == clients.load()["machines"]["box-two"]["letter"])
    clear()

    poll(ONE, (21, "move-off"))
    c.post("/client/owner", json={"op": "claim", "name": "move-off"}, headers=ONE)
    r = c.post("/client/owner", json={"op": "set", "name": "move-off", "epoch": 1, "to": "box-two"}, headers=ONE)
    assert r.status_code == 200, r.text
    offline("box-one"); line("move-off")
    check("a move, the old machine off since: the new one gets the lines at once", poll(TWO, (21, "move-off")) == ["move-off"], rows()[U(21)])

    poll(ONE, (22, "rescue"))
    c.post("/client/owner", json={"op": "claim", "name": "rescue"}, headers=ONE)
    offline("box-one"); line("rescue")
    check("an owner that is off keeps its record: another machine gets nothing", poll(TWO, (22, "rescue")) == [])
    clients.release("rescue", "box-two"); owners.reassign("rescue", "box-two")
    check("…until the server's operator releases it: at once, the owner still off", poll(TWO, (22, "rescue")) == ["rescue"], rows()[U(22)])
    clear()

    # ============================================================ a takeover
    take = lambda who, name, epoch, why="its machine is off": c.post("/client/owner", json={"op": "takeover", "name": name, "epoch": epoch, "reason": why}, headers=who)
    fresh(); poll(ONE, (23, "taken"))
    c.post("/client/owner", json={"op": "claim", "name": "taken"}, headers=ONE)
    r = take(TWO, "taken", 1)
    check("takeover: refused while the recorded machine reports", r.status_code == 409 and r.json()["record"]["machine"] == "box-one" and lines("session_takeover")[-1]["outcome"] == "refused", r.text)
    offline("box-one")
    st = clients.load(); st["machines"]["box-one"]["seen"] = "2000-01-01T00:00:00Z"; clients._write(clients.STATE, st)
    claims.STARTED = time.time()
    check("takeover: not right after this server's start", take(TWO, "taken", 1).status_code == 409)
    claims.STARTED = 0.0
    check("takeover: only a sala machine", take(auth("box-other"), "taken", 1).status_code == 403)
    check("takeover: at the epoch seen", take(TWO, "taken", 7).status_code == 409)
    check("takeover: a reason is required", take(TWO, "taken", 1, " ").status_code == 400 and lines("session_takeover")[-1]["outcome"] == "refused")
    line("taken")
    r = take(TWO, "taken", 1)
    check("takeover: the reason is on the log line", lines("session_takeover")[-1]["detail"]["why"] == "its machine is off", lines("session_takeover")[-1])
    check("takeover: a silent machine's record goes to the caller as a transfer", r.status_code == 200 and r.json()["record"]["machine"] == "box-two" and r.json()["record"]["epoch"] == 2
          and r.json()["record"]["by"] == "takeover" and r.json()["record"]["from"] == "box-one", r.text)
    check("takeover: the lines come at the first poll", poll(TWO, (23, "taken")) == ["taken"])
    line("taken")
    check("takeover: the machine that comes back reads it is not the holder and gets nothing", c.get("/client/owners", headers=ONE).json()["owners"]["taken"]["machine"] == "box-two"
          and poll(ONE, (23, "taken")) == [] and c.post("/client/owner", json={"op": "set", "name": "taken", "epoch": 1, "to": "box-one"}, headers=ONE).status_code == 409)
    k = len(lines("session_takeover"))
    check("takeover: a repeat changes nothing and writes no line", take(TWO, "taken", 2).status_code == 200 and len(lines("session_takeover")) == k)
    check("takeover: done and refused are counted", {"takeover", "takeover refused"} <= {key[0] for key in report.counts()}, report.counts())
    r = c.post("/client/owner", json={"op": "set", "name": "taken", "epoch": 2, "to": "box-two"}, headers=TWO)
    check("takeover: a later set keeps who it was taken from", r.json()["record"]["by"] == "takeover" and r.json()["record"]["from"] == "box-one", r.text)
    r = c.post("/client/owner", json={"op": "rename", "name": "taken", "epoch": 3, "new": "taken-renamed"}, headers=TWO)
    check("takeover: so does a rename, with the earlier name", r.json()["record"]["from"] == "box-one" and r.json()["record"]["lost"] == [{"machine": "box-one", "name": "taken"}], r.text)
    r = c.post("/client/owner", json={"op": "set", "name": "taken-renamed", "epoch": 4, "to": "box-one"}, headers=TWO)
    check("takeover: set back, the marks go", "by" not in r.json()["record"] and "lost" not in r.json()["record"], r.text)

    # ============================================================ a second takeover forgets nobody
    THREE = auth("box-three")

    def silent(machine):
        offline(machine)
        st = clients.load(); st["machines"][machine]["seen"] = "2000-01-01T00:00:00Z"; clients._write(clients.STATE, st)

    poll(ONE, (24, "twice")); poll(THREE)
    c.post("/client/owner", json={"op": "claim", "name": "twice"}, headers=ONE)
    silent("box-one")
    assert take(TWO, "twice", 1).status_code == 200
    silent("box-two")
    r = take(THREE, "twice", 2)
    check("a second takeover keeps the first loser", r.status_code == 200 and [e["machine"] for e in r.json()["record"]["lost"]] == ["box-one", "box-two"], r.text)
    r = c.post("/client/owner", json={"op": "set", "name": "twice", "epoch": 3, "to": "box-two"}, headers=THREE)
    check("a machine the record returns to leaves the list, the other stays", r.json()["record"]["lost"] == [{"machine": "box-one", "name": "twice"}], r.text)

    # ============================================================ a refusal is never silent
    for op, body in (("claim", {}), ("set", {"epoch": 5, "to": "box-two"}), ("rename", {"epoch": 5, "new": "taken-again"})):
        fresh()
        r = c.post("/client/owner", json={"op": op, "name": "taken-renamed", **body}, headers=TWO)
        hit = got("owner_claim", "box-two", "session_claim_refused")
        check(f"a refused owner {op} is logged with the session and its holder", r.status_code == 409 and hit and hit[0]["detail"]["holder"] == "box-one"
              and hit[0]["detail"]["name"] == "taken-renamed", (r.text, hit))
    clear(); fresh(); line("work-a")
    d = c.post("/client/poll", json={"sessions": [{"uuid": U(1), "name": "work-a"}], "wait": 0}, headers=ONE).json()["deliveries"]
    ids = [i for x in d for i in x["ids"]]
    r = c.post("/client/ack", json={"delivered": ids}, headers=TWO)
    hit = got("unmatched_ack", "box-two", "session_claim_refused")
    check("an ack of another machine's line removes nothing and is logged", r.json() == {"removed": 0} and hit and hit[0]["detail"]["holder"] == "box-one", (r.text, hit))
    clear()

    # ============================================================ who holds, over time
    poll(ONE, (30, "clock"))
    def held(at): return claims.holder(clients.load(), "box-two", name="clock", now=at)
    now = time.time()
    check("reported lately: held", held(now) == "box-one")
    offline("box-one")
    check("switched off while it listed it: held past the online window", held(now + 3600) == "box-one")
    check("…and free after the session's time to live", held(now + 13 * 3600) == "")
    claims.STARTED = now + 13 * 3600
    check("a server that was down ages nothing", held(now + 13 * 3600 + 60) == "box-one")
    claims.STARTED = 0.0
    poll(ONE); offline("box-one")
    check("ended, then switched off: free after the online window", held(time.time() + 700) == "")

    # ============================================================ machine letters
    poll(TWO, (40, "gone-box"))
    old = clients.load()["machines"]["box-two"]["letter"]
    assert clients.forget("box-two")
    poll(auth("box-new"), (41, "new-box"))
    check("a letter that stored rows carry is not handed out again", clients.load()["machines"]["box-new"]["letter"] != old, clients.load()["machines"])

    # ============================================================ a state file that cannot be parsed
    good = clients.STATE.read_text(encoding="utf-8")
    line("clock")
    for bad in ("not json", "[]", '{"sessions": []}', ""):
        clients.STATE.write_text(bad, encoding="utf-8")
        out = poll(ONE, (30, "clock"))
        r = c.post("/client/register", json={"uuid": U(30), "name": "clock"}, headers=ONE)
        s = c.post("/client/seen", json={"uuid": U(30)}, headers=ONE)
        clients.tick()
        check(f"unreadable ({bad[:12]!r}): nothing served, nothing written", out == [] and r.status_code == 400 and s.json() == {"ok": False} and clients.STATE.read_text(encoding="utf-8") == bad,
              (out, r.status_code, s.text))
    auth("box-revoked")
    check("unreadable: a revoke still removes the token", client.revoke("box-revoked") is True)
    clients.STATE.write_text(good, encoding="utf-8")
    check("readable again: the line that waited is handed out", poll(ONE, (30, "clock")) == ["clock"])

# ============================================================ enforce, and who is told
check("enforce does not load", any("session_claims" in x for x in _cfg.refused({"client": {"session_claims": "enforce"}})))
check("log and off load", not any("session_claims" in x for v in ("log", "off") for x in _cfg.refused({"client": {"session_claims": v}})))
sent = []
claim_notice._send = lambda to, text: sent.append((to, text))


def wait():
    for t in threading.enumerate():
        if t is not threading.current_thread() and t.daemon and not t.name.startswith("asyncio"):
            t.join(0.2)


fresh(); setting(session_claims="log", session_claims_tell="watcher-x")
claims.note("held_name", "poll", "box-two", "box-one", sid=U(1), name="work-a"); wait()
check("log mode tells no session", sent == [], sent)
fresh(); setting(session_claims="enforce")
for _ in range(3):
    claims.note("held_name", "poll", "box-two", "box-one", sid=U(1), name="work-a")
wait()
check("enforcing: one line to the configured session, with the session, the holder and the claimant", len(sent) == 1 and sent[0][0] == "watcher-x" and all(w in sent[0][1] for w in (U(1), "box-one", "box-two")), sent)

print(("ok" if not fails else "FAILED") + f": session claim scenario, {len(ran)} checks" + (f", {len(fails)} failed" if fails else ""))
sys.exit(1 if fails else 0)
