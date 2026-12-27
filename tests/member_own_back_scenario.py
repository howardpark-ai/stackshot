"""Scenario: the one message a member's own sign-in sends to a session: to their own cos back (service/member_scope.py `own_back`). Real throwaway boards of one instance (tests/_member_boards.py): the
owner's `main` and the member's personal board `shop`, where `zed` is the one member and runs no instance. The VM's keys are issued with vm/keys.py, and the member signs in as the front door signs them.

    tests/run-suite member_own_back        -> exit 0 / 1"""
import json, os, pathlib, subprocess, sys

SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
sys.path.insert(0, SCR); sys.path.insert(0, STACK)
os.environ.update(STACKSHOT_TEST_BOARD_AUTH="google", STACKSHOT_GOOGLE_CLIENT_ID="client.example.test", STACKSHOT_GOOGLE_CLIENT_SECRET="x" * 8,
                  STACKSHOT_TEST_BOARD_AGENT_KEYS="enforce", STACKSHOT_PORTAL_TOKEN="t" * 46)
import _member_boards as mb

ran, fails = [], []


def check(name, cond, got=None):
    ran.append(name)
    if not cond:
        fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:600]}" if got is not None else ""))


FRONT, BACK, MATE = "shop-build", "shop-back", "shop-mate"      # MATE: a session of this board that is no agent of the member's VM
NO = "reaches no session but their own cos back"
URL = mb.BOARD + "/shop"
mb.ON["ada"], mb.ON["pia"] = ["main", "barn"], ["barn"]      # `shop` is one person's board

with mb.Boards("ownback-", instance=True, personal=("shop",)) as b:
    from stackshot.core import frontdoor_identity as ident      # after the boards are up: an earlier import would read another config
    shop = b.root / "shop"
    sessions = shop / "fleet/a/sessions.json"
    held = json.loads(sessions.read_text())
    held["00000000-0000-4000-8000-000000000011"] = {**held[mb.BUILD_S], "name": MATE}
    held = {k: v for k, v in held.items() if v["name"] != FRONT}      # the pair runs in the VM alone
    sessions.write_text(json.dumps(held))
    record = shop / "store/project-record.json"
    doc = json.loads(record.read_text())
    agents = next(e for e in doc["projects"].values() if e["page"] == "projects/shopproj")["agents"]
    agents.update({x: {"mandate_line": "helps"} for x in (BACK, MATE)})
    for x in (FRONT, BACK):
        agents[x]["member"] = "zed"
    doc.update(front=FRONT, back=BACK)
    record.write_text(json.dumps(doc))
    env = {**os.environ, "STACKSHOT_CONFIG": str(shop / "stackshot.toml"), "STACKSHOT_FLEET_DIR": str(shop / "fleet")}
    bundle = b.root / "bundle"
    r = subprocess.run([sys.executable, os.path.join(STACK, "vm/keys.py"), "issue", "--machine", "vm-one", "--member", "zed", "--front", FRONT, "--back", BACK, "--url", URL, "--bundle", str(bundle)],
                       capture_output=True, text=True, env=env, timeout=120)
    check("the VM's keys are issued", r.returncode == 0, r.stdout + r.stderr)
    token = (bundle / "client.token").read_text().strip()
    for n, a in enumerate((FRONT, BACK)):
        r = b._out.post(f"http://127.0.0.1:{b.ports['shop']}/client/register", headers={"host": "board.example.invalid", "authorization": f"Bearer {token}"},
                        json={"uuid": f"11111111-0000-4000-8000-00000000000{n}", "name": a})
        check(f"the VM reports the session of {a}", r.status_code == 200, (r.status_code, r.text[:300]))

    # the suite's server reads its fleet view from the fixture folder, not the one a report materializes: the VM is written there as box `b` (as tests/vm_keys_scenario.py does)
    (shop / "fleet/b").mkdir()
    (shop / "fleet/b/machine.json").write_text(json.dumps({"letter": "b", "fleet": "vm-one", "claude": "1.0.0"}))
    (shop / "fleet/b/sessions.json").write_text(json.dumps({f"11111111-0000-4000-8000-00000000000{n}": {"name": x, "machine": "b", "seen": held["00000000-0000-4000-8000-000000000011"]["seen"]} for n, x in enumerate((FRONT, BACK))}))

    def rpc(method, params, session=""):
        head = {"host": "board.example.invalid", "authorization": "Bearer " + os.environ["STACKSHOT_PORTAL_TOKEN"], ident.HEADER: ident.sign(mb.SECRET.encode(), "zed"), "content-type": "application/json",
                "accept": "application/json, text/event-stream", **({"mcp-session-id": session} if session else {})}
        r = b._out.post(f"http://127.0.0.1:{b.ports['shop']}/mcp", headers=head, content=json.dumps({"jsonrpc": "2.0", "method": method, "params": params, **({} if method.startswith("notifications/") else {"id": 1})}))
        data = [x[5:].strip() for x in r.text.splitlines() if x.startswith("data:")]
        return r, (json.loads(data[-1]) if data else {})

    session = rpc("initialize", {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "guest", "version": "0"}})[0].headers.get("mcp-session-id", "")
    rpc("notifications/initialized", {}, session)

    def send(to, **more):
        """The member's message to `to` -> (refused, the reply, the log lines the board wrote for the exception)."""
        before = len((b.root / "shop.err").read_text(errors="replace"))
        _, out = rpc("tools/call", {"name": "message", "arguments": {"to": to, "text": "hello from the member", "sender": "zed", **more}}, session)
        result = out.get("result") or {}
        text = " ".join(c.get("text", "") for c in result.get("content", [])) or json.dumps(out.get("error", ""))
        logged = [x for x in (b.root / "shop.err").read_text(errors="replace")[before:].splitlines() if x.startswith("member scope: ") and " message " in x]
        return bool(result.get("isError")) or "error" in out, text, logged

    def refused(name, to=BACK, **more):
        error, text, logged = send(to, **more)
        check(f"refused: {name}", error and NO in text and len(logged) == 1 and " may not message " in logged[0], (text[:400], logged))

    def allowed(name, **more):
        error, text, logged = send(BACK, **more)
        check(f"allowed: {name}", not error and "message id m-" in text and len(logged) == 1 and " may message " in logged[0], (text[:600], logged))

    def fetched(n):
        """What the VM's session of agent `n` (0 the front, 1 the back) is handed."""
        head = {"host": "board.example.invalid", "authorization": f"Bearer {token}"}
        return "".join(b._out.post(f"http://127.0.0.1:{b.ports['shop']}/client/{what}", headers=head, json={"uuid": f"11111111-0000-4000-8000-00000000000{n}"}).text for what in ("drain", "held"))

    allowed("a member writes to their own cos back")
    got = fetched(1)
    check("the line reaches the cos back under the member's name", "hello from the member" in got and "from non-owner board-member zed" in got, got[:900])
    allowed("and under a sender the server replaces with their name", sender=MATE)
    refused("their own cos front", FRONT)
    refused("an agent of the board that holds no key", MATE)
    refused("a project page", "projects/shopproj")
    refused("a session id of the cos back, not its name", "11111111-0000-4000-8000-000000000001")

    store = shop / "state/agent-keys.json"
    kept = store.read_text()
    for name, change in (("no side", {"side": None}), ("the side front", {"side": "front"}), ("another member", {"member": "pia"}), ("another VM", {"machine": "vm-other"}), ("another board", {"board": "barn"})):
        keys = json.loads(kept)
        keys["keys"][BACK] = {k: v for k, v in {**keys["keys"][BACK], **change}.items() if v is not None}
        store.write_text(json.dumps(keys))
        refused(f"the key records {name}")
    store.write_text("{ not json")
    refused("the key store cannot be read")
    store.write_text(kept)

    doc = json.loads(record.read_text())
    next(e for e in doc["projects"].values() if e["page"] == "projects/shopproj")["agents"][BACK]["member"] = "pia"
    mine = record.read_text()
    record.write_text(json.dumps(doc))
    refused("another member's cos back, whatever its key says")
    record.write_text(mine)

    on_vm = shop / "fleet/a/sessions.json"
    on_vm.write_text(json.dumps({**held, "00000000-0000-4000-8000-000000000012": {**held["00000000-0000-4000-8000-000000000011"], "name": BACK}}))
    refused("a session of that name runs outside the VM")
    on_vm.write_text(json.dumps(held))

    people = b.members.read_text()
    shared = json.loads(people)
    shared["ada"]["boards"] = [*shared["ada"]["boards"], "shop"]
    b.members.write_text(json.dumps(shared))
    refused("a board of two members is shared")
    b.members.write_text(people)
    fetched(1)      # what the two other allowed sends left
    refused("once more, the front", FRONT)
    check("a refused send hands nobody a line", "hello from the member" not in fetched(0) + fetched(1))
    allowed("and again once everything reads as it did")

print(f"{len(ran) - len(fails)}/{len(ran)} checks passed")
sys.exit(1 if fails else 0)
