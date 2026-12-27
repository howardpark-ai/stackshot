"""Scenario test for the session owner record — fixture data, no live store, no network.

The rule: in a fleet whose sessions can run on more than one machine, the server keeps which machine owns each session name (stackshot/fleet/owners.py). A sala machine ([fleet] sala_machines) claims a name that has no record
(`POST /client/owner`, `client.py post owner claim`); after that only the owner changes the record, by compare-and-set on its epoch, and the epoch only rises. The machine is the token's, never the
body's. A session's waiting lines are handed to the owner alone, and to nobody while the record says "moving". A session with no record is served exactly as before. `GET /client/owners` reads the
records back. A member's machine reads and writes none of it. A records file that cannot be read refuses every change and holds the lines back: it is never taken for an empty one.

    tests/run-suite owners        → exit 0 / 1"""
import json, os, re, sys, pathlib, logging, io, contextlib
SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _scratch, _instance, _env
tmp = _scratch.mkdtemp(prefix="owners-"); T = pathlib.Path(tmp)
toml = _instance.apply(_instance.base_toml())
toml += '\n[[members]]\nname = "Pat Example"\nemails = ["owner@example.test"]\nadmin = true\n\n[[members]]\nname = "Sam Example"\nemails = ["second@example.test"]\n'
toml, n = re.subn(r'(?m)^sala_machines = \[\]', 'sala_machines = ["box-one", "box-two", "box-sam"]', toml); assert n == 1
_env.write(tmp, toml, prefixes=True, rulebook=False, rules=False)
for k in ("STACKSHOT_URL", "ANCHOR_PUSH_MODE", "PUSH_FROM", "STACKSHOT_CLIENT_PASS"): os.environ.pop(k, None)
for d in ("store/a", "fleet/a", "state/anchor-hub", "brain/projects", "secrets"): (T / d).mkdir(parents=True)
(T / "fleet/a/sessions.json").write_text("{}"); (T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "testbox", "claude": "1.0.0"}))
(T / "store/projects.json").write_text(json.dumps({"pages": {}})); (T / "store/next-id").write_text("10"); (T / "store/anchors.json").write_text("{}")
sys.path.insert(0, STACK); logging.disable(logging.CRITICAL)
fails = []; ran = []
def check(name, cond, got=None):
    ran.append(name)
    if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:500]}" if got is not None else ""))

from starlette.testclient import TestClient
from stackshot.fleet import client, inbox
from stackshot.web import server
from stackshot.web import publish as _web_publish
from stackshot.web.tools import anchors as _wt_anchors; from stackshot.web.tools import route as _wt_route
_web_publish._publish = _wt_anchors._publish = _wt_route._publish = lambda: None

U = lambda n: f"{n:08d}-0000-4000-8000-000000000000"
auth = lambda machine, **kw: {"Authorization": "Bearer " + open(client.mint(machine, **kw)).read().strip()}
ONE, TWO, SAM = auth("box-one"), auth("box-two"), auth("box-sam", member="Sam Example")
OTHER = auth("box-other")   # not listed in sala_machines
FILE = T / "state/owners.json"
app = server.mcp.http_app()
with TestClient(app) as c:
    post = lambda body, who=ONE: c.post("/client/owner", json=body, headers=who)
    read = lambda who=ONE: c.get("/client/owners", headers=who)
    rec = lambda name: (read().json().get("owners") or {}).get(name) or {}
    def poll(who, *sessions):
        r = c.post("/client/poll", json={"sessions": [{"uuid": U(n), "name": name} for n, name in sessions], "wait": 0}, headers=who)
        assert r.status_code == 200, r.text
        got = r.json()["deliveries"]
        inbox.ack([i for d in got for i in d["ids"]])
        return sorted(d["name"] for d in got)
    def line(name):
        return inbox.put(name, f"a line for {name}", "msg", sender="x")
    def clear():
        inbox.ack([i["id"] for i in inbox._items()])

    # ============================================================ no record: nothing changes
    r = read()
    check("read: no record yet → the caller's machine and no owners", r.status_code == 200 and r.json() == {"machine": "box-one", "owners": {}}, (r.status_code, r.text))
    check("read: no token → 401, and a write too", c.get("/client/owners").status_code == 401 and c.post("/client/owner", json={"op": "claim", "name": "work-a"}).status_code == 401)
    line("work-a"); line("work-z")
    check("no record: both machines are handed their lines as before", poll(TWO, (2, "work-a")) == ["work-a"] and poll(TWO, (3, "work-z")) == ["work-z"])
    check("no record: no file is made", not FILE.exists())

    # ============================================================ claim
    r = post({"op": "claim", "name": "work-a"}, OTHER)
    check("claim: from sala machines only", r.status_code == 403 and rec("work-a") == {}, (r.status_code, r.text))
    r = post({"op": "claim", "name": "work-a", "machine": "box-two"})
    check("claim: the record is the token's machine, whatever the body says, at epoch 1", r.status_code == 200 and r.json()["record"]["machine"] == "box-one" and r.json()["record"]["epoch"] == 1
          and r.json()["record"]["state"] == "owned", (r.status_code, r.text))
    r = post({"op": "claim", "name": "work-a"})
    check("claim: again by the owner → the same record, the epoch unchanged", r.status_code == 200 and r.json()["record"]["epoch"] == 1, r.text)
    r = post({"op": "claim", "name": "work-a"}, TWO)
    check("claim: another machine's claim of the name → 409 with the owner", r.status_code == 409 and r.json()["record"]["machine"] == "box-one" and "box-one" in r.json()["error"], (r.status_code, r.text))
    check("claim: a bad body → 400", all(post(b).status_code == 400 for b in ({}, {"op": "claim"}, {"op": "claim", "name": ""}, {"op": "claim", "name": "a\nb"}, {"op": "claim", "name": "x" * 129},
                                                                            {"op": "claim", "name": 7}, {"op": "take", "name": "work-b"})))

    # ============================================================ delivery: the owner alone
    line("work-a"); line("work-z")
    check("delivery: a machine that is not the owner is handed nothing of the session", poll(TWO, (2, "work-a")) == [])
    check("delivery: …and still what has no record", poll(TWO, (3, "work-z")) == ["work-z"])
    check("delivery: the owner is handed the line", poll(ONE, (1, "work-a")) == ["work-a"])
    line("work-a")
    r = c.post("/client/drain", json={"uuid": U(2), "name": "work-a"}, headers=TWO)
    check("drain: nothing for a machine that is not the owner", r.status_code == 200 and r.json() == {"deliveries": []}, r.text)
    r = c.post("/client/drain", json={"uuid": U(1), "name": "work-a"}, headers=ONE)
    check("drain: the owner is handed the line", r.status_code == 200 and len(r.json()["deliveries"]) == 1, r.text)
    clear()
    from stackshot.waits import held
    assert held.add(held.key_of("work-a"), "fyi", "a held notice", sender="x")
    r = c.post("/client/held", json={"uuid": U(2)}, headers=TWO)
    check("held: nothing for a machine that is not the owner", r.status_code == 200 and r.json() == {"text": "", "ids": []}, r.text)
    r = c.post("/client/held", json={"uuid": U(1)}, headers=ONE)
    check("held: the owner is handed the notice", r.status_code == 200 and "a held notice" in r.json()["text"] and r.json()["ids"], r.text)

    # ============================================================ set: compare-and-set by the owner
    r = post({"op": "set", "name": "work-a", "epoch": 1, "to": "box-two"}, TWO)
    check("set: a machine that is not the owner → 409", r.status_code == 409 and rec("work-a")["machine"] == "box-one", (r.status_code, r.text))
    check("set: the owner with another epoch → 409", all(post({"op": "set", "name": "work-a", "epoch": e, "to": "box-two"}).status_code == 409 for e in (0, 2, "1", True, None)) and rec("work-a")["epoch"] == 1)
    check("set: a name with no record → 409", post({"op": "set", "name": "work-none", "epoch": 1, "to": "box-two"}).status_code == 409)
    check("set: a machine with no token, or a state that is none → 400", post({"op": "set", "name": "work-a", "epoch": 1, "to": "box-none"}).status_code == 400
          and post({"op": "set", "name": "work-a", "epoch": 1, "to": "box-two", "state": "gone"}).status_code == 400 and rec("work-a")["epoch"] == 1)
    r = post({"op": "set", "name": "work-a", "epoch": 1, "to": "box-one", "state": "moving"})
    check("set: moving → epoch 2", r.status_code == 200 and r.json()["record"]["epoch"] == 2 and r.json()["record"]["state"] == "moving", r.text)
    line("work-a")
    check("moving: neither machine is handed the line", poll(ONE, (1, "work-a")) == [] and poll(TWO, (2, "work-a")) == [])
    check("moving: a claim by either is refused", post({"op": "claim", "name": "work-a"}).status_code == 409 and post({"op": "claim", "name": "work-a"}, TWO).status_code == 409)
    r = post({"op": "set", "name": "work-a", "epoch": 2, "to": "box-two", "state": "owned"})
    check("set: handed to the other machine → epoch 3", r.status_code == 200 and r.json()["record"]["machine"] == "box-two" and r.json()["record"]["epoch"] == 3, r.text)
    check("set: the former owner cannot set it back", post({"op": "set", "name": "work-a", "epoch": 3, "to": "box-one"}).status_code == 409)
    check("moved: the line that waited goes to the new owner alone", poll(ONE, (1, "work-a")) == [] and poll(TWO, (2, "work-a")) == ["work-a"])

    check("set: to sala machines only", post({"op": "set", "name": "work-a", "epoch": 3, "to": "box-other"}, TWO).status_code == 400 and rec("work-a")["epoch"] == 3)

    # ============================================================ rename
    post({"op": "claim", "name": "work-b"})
    check("rename: to a name with a record → 409", post({"op": "rename", "name": "work-b", "epoch": 1, "new": "work-a"}).status_code == 409 and rec("work-b")["epoch"] == 1)
    check("rename: not the owner → 409; no new name → 400", post({"op": "rename", "name": "work-b", "epoch": 1, "new": "work-c"}, TWO).status_code == 409
          and post({"op": "rename", "name": "work-b", "epoch": 1}).status_code == 400 and post({"op": "rename", "name": "work-b", "epoch": 1, "new": "work-b"}).status_code == 400)
    r = post({"op": "rename", "name": "work-b", "epoch": 1, "new": "work-c"})
    check("rename: the record moves to the new name at the next epoch", r.status_code == 200 and rec("work-c")["epoch"] == 2 and rec("work-c")["machine"] == "box-one" and rec("work-b") == {}, (r.text, read().text))
    # a record an unlisted machine already holds (it was listed when it claimed)
    held_owners = json.loads(FILE.read_text())["owners"]
    held_owners["work-o"] = {"machine": "box-other", "epoch": 1, "state": "owned", "at": 0}
    FILE.write_text(json.dumps({"owners": held_owners}))
    r = post({"op": "rename", "name": "work-o", "epoch": 1, "new": "work-p"}, OTHER)
    check("rename: from sala machines only, so an unlisted owner takes no new name", r.status_code == 403 and rec("work-p") == {} and rec("work-o")["epoch"] == 1, (r.status_code, r.text))

    # ============================================================ release: a claim whose session was never made
    post({"op": "claim", "name": "work-r"})
    check("release: not the owner → 409; no epoch → 409", post({"op": "release", "name": "work-r", "epoch": 1}, TWO).status_code == 409 and post({"op": "release", "name": "work-r"}).status_code == 409 and rec("work-r")["epoch"] == 1)
    r = post({"op": "release", "name": "work-r", "epoch": 1})
    check("release: the owner drops a record never moved or renamed", r.status_code == 200 and r.json()["record"] is None and rec("work-r") == {}, (r.text, read().text))
    check("release: a name with no record → 409", post({"op": "release", "name": "work-r", "epoch": 1}).status_code == 409)
    check("release: a record that moved or was renamed stays (409)", post({"op": "release", "name": "work-c", "epoch": 2}).status_code == 409 and rec("work-c")["epoch"] == 2)

    # ============================================================ a member's machine
    r = read(SAM)
    check("member: the records are not read", r.status_code == 403 and "work-a" not in r.text, (r.status_code, r.text))
    r = post({"op": "claim", "name": "work-s"}, SAM)
    check("member: nothing is written", r.status_code == 403 and rec("work-s") == {}, (r.status_code, r.text))

    # ============================================================ what `set` refuses as a target
    post({"op": "claim", "name": "work-t"})
    before = rec("work-t")
    for label, target in (("an empty list", []), ("an empty object", {}), ("a member's machine", "box-sam")):
        r = post({"op": "set", "name": "work-t", "epoch": 1, "to": target})
        check(f"set to {label}: refused (400), the record stays", r.status_code == 400 and rec("work-t") == before and before.get("machine") == "box-one", (r.status_code, r.text, rec("work-t")))

    # ============================================================ client.py
    def run(argv, who=None):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            rc = client.main(["client.py", *argv])
        return rc, out.getvalue(), err.getvalue()
    real_post = client.post
    sent = []
    def fake(status, answer):
        client.post = lambda what, body, timeout=20.0: sent.append((what, body)) or (status, answer)
    try:
        fake(200, {"ok": True, "record": {"epoch": 4}})
        rc, out, _ = run(["post", "owner", "claim", "work-a"])
        check("client.py: claim → the answer as JSON, exit 0", rc == 0 and json.loads(out)["record"]["epoch"] == 4 and sent[-1] == ("owner", {"op": "claim", "name": "work-a"}), (rc, out, sent))
        run(["post", "owner", "set", "work-a", "4", "box-two", "moving"]); a = sent[-1][1]
        run(["post", "owner", "rename", "work-a", "4", "work-d"]); b = sent[-1][1]
        check("client.py: set and rename send the epoch as a number", a == {"op": "set", "name": "work-a", "epoch": 4, "to": "box-two", "state": "moving"} and b == {"op": "rename", "name": "work-a", "epoch": 4, "new": "work-d"}, (a, b))
        run(["post", "owner", "release", "work-a", "1"])
        check("client.py: release sends the name and the epoch", sent[-1] == ("owner", {"op": "release", "name": "work-a", "epoch": 1}), sent[-1])
        fake(409, {"error": "'work-a' is owned by box-one"})
        rc, out, err = run(["post", "owner", "claim", "work-a"])
        check("client.py: a refusal → exit 3 with the reason", rc == 3 and "owned by box-one" in err and out == "", (rc, out, err))
        fake(0, "unreachable")
        rc, out, err = run(["post", "owner", "claim", "work-a"])
        check("client.py: no answer → exit 1", rc == 1 and out == "", (rc, out, err))
        n = len(sent)
        check("client.py: a form it does not know → usage, exit 2, nothing sent", all(run(["post", "owner", *a])[0] == 2 for a in ((), ("claim",), ("set", "w", "x", "box-two"), ("take", "w"))) and len(sent) == n)
    finally:
        client.post = real_post
    check("client.py: owners is a known read", "owners" in client.READS)
    check("http: the verbs are in the 404 lists", " | owner | " in c.post("/client/nope", json={}, headers=ONE).text and " | owners | " in c.get("/client/nope", headers=ONE).text)

    # ============================================================ a file that cannot be read
    good = FILE.read_text()
    for bad in ("not json", "[]", '{"owners": {"work-a": {"machine": "box-two"}}}'):
        FILE.write_text(bad)
        check(f"unreadable ({bad[:12]}): the read and a claim are refused (503)", read().status_code == 503 and post({"op": "claim", "name": "work-new"}).status_code == 503 and FILE.read_text() == bad)
    line("work-z")
    check("unreadable: no line is handed out", poll(TWO, (3, "work-z")) == [])
    FILE.write_text(good)
    check("readable again: the line that waited is handed out", poll(TWO, (3, "work-z")) == ["work-z"])
    check("the file is the owner's alone to read", FILE.stat().st_mode & 0o777 == 0o600, oct(FILE.stat().st_mode))

print(("ok" if not fails else "FAILED") + f": owners scenario, {len(ran)} checks" + (f", {len(fails)} failed" if fails else ""))
sys.exit(1 if fails else 0)
