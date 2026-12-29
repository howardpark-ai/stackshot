"""Scenario: the sign-ins of a user VM (vm/keys.py), against three real throwaway boards of one instance (tests/_member_boards.py): the owner's `main`, the member's own `shop`, and `barn`, shared, where the
member has no seat. The keys are issued with the command the create step runs, on `shop`'s config, and every request below carries only what the bundle holds.
What `vm/create.py` asks this server about a bundle (is it this VM's and one member's own; is it ended) is held here against the real answers.

    tests/run-suite vm_keys        -> exit 0 / 1"""
import importlib.util, json, os, pathlib, re, shutil, socket, subprocess, sys, time

SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
sys.path.insert(0, SCR); sys.path.insert(0, STACK)
os.environ.update(STACKSHOT_TEST_BOARD_AUTH="google", STACKSHOT_GOOGLE_CLIENT_ID="client.example.test", STACKSHOT_GOOGLE_CLIENT_SECRET="x" * 8,
                  STACKSHOT_TEST_BOARD_AGENT_KEYS="enforce",
                  STACKSHOT_PORTAL_TOKEN="t" * 46)      # the front door's own credential on a board (_member_boards: secrets/token)
import _member_boards as mb

ran, fails = [], []


def check(name, cond, got=None):
    ran.append(name)
    if not cond:
        fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:600]}" if got is not None else ""))


FRONT, BACK, THEIRS, MATE = "shop-build", "shop-back", "owner-agent", "shop-mate"      # MATE: a session of this board that is not the VM member's
PIAS, ADAS, NEW = "shop-pia", ("shop-ada-build", "shop-ada-back"), "shop-new"      # another member's agent, the admin's two, a name the board has nowhere
URL = mb.BOARD + "/shop"

with mb.Boards("vmkeys-", instance=True) as b:
    from stackshot.core import frontdoor_identity as ident, behind_door as _bd      # after the boards are up: an earlier import would read another config
    shop = b.root / "shop"
    # one instance has one fleet view: a session of the owner's is in it beside the member's
    sessions = shop / "fleet/a/sessions.json"
    held = json.loads(sessions.read_text())
    for i, name in enumerate((THEIRS, BACK, MATE)):
        held[f"00000000-0000-4000-8000-0000000000f{i}"] = {"name": name, "machine": "a", "seen": held[mb.BUILD_S]["seen"]}
    sessions.write_text(json.dumps(held))
    record = shop / "store/project-record.json"
    doc = json.loads(record.read_text())
    agents_of = next(e for e in doc["projects"].values() if e["page"] == "projects/shopproj")["agents"]
    agents_of.update({a: {"mandate_line": "helps"} for a in (BACK, MATE, PIAS, *ADAS, "shop-vm-builder")})
    for a, m in ((FRONT, "zed"), (BACK, "zed"), (PIAS, "pia"), *((x, "ada") for x in ADAS)):      # whose each agent is, as `post project-agent` from a member's machine writes it
        agents_of[a]["member"] = m
    doc.update(front=FRONT, back=BACK)      # the member board's cos front and cos back
    record.write_text(json.dumps(doc))

    def whose(agent, member):
        d = json.loads(record.read_text())
        next(e for e in d["projects"].values() if e["page"] == "projects/shopproj")["agents"][agent]["member"] = member
        record.write_text(json.dumps(d))
    env = {**os.environ, "STACKSHOT_CONFIG": str(shop / "stackshot.toml"), "STACKSHOT_FLEET_DIR": str(shop / "fleet")}

    def keys(*argv):
        r = subprocess.run([sys.executable, os.path.join(STACK, "vm/keys.py"), *argv], capture_output=True, text=True, env=env, timeout=120)
        return r.returncode, r.stdout + r.stderr

    def issue(bundle, machine="vm-one", member="zed", agents=(FRONT, BACK)):
        return keys("issue", "--machine", machine, "--member", member, "--front", agents[0], "--back", agents[1], "--url", URL, "--bundle", str(bundle))

    def files(folder):
        return sorted(str(p.relative_to(folder)) for p in folder.rglob("*") if p.is_file())

    def records():
        try: return json.loads((shop / "secrets/clients.json").read_text())
        except FileNotFoundError: return {}

    def key_holders():
        try: return sorted(json.loads((shop / "state/agent-keys.json").read_text())["keys"])
        except FileNotFoundError: return []

    # ---------------------------------------------------------------- refusals leave nothing behind
    for name, kw in (("no member of this board", {"member": "nobody"}), ("the instance's admin", {"member": "ada", "agents": ADAS}), ("one agent twice", {"agents": (FRONT, FRONT.upper())}),
                     ("another board's session", {"agents": (FRONT, THEIRS)}), ("this box's name", {"machine": socket.gethostname()}), ("a path as an agent", {"agents": (FRONT, "../x")}),
                     ("another person's agent of this board", {"agents": (FRONT, PIAS)}), ("another person's agent, named first", {"agents": (PIAS, FRONT)}),
                     ("an agent recorded with nobody", {"agents": (FRONT, MATE)}), ("a name the board has nowhere", {"agents": (FRONT, NEW)})):
        rc, out = issue(b.root / "refused", **kw)
        check(f"refused: {name}", rc == 1 and not (b.root / "refused").exists() and not records() and not key_holders(), (rc, out, list(records()), key_holders()))
        if records():      # a probe that got through: end it, so the next one is judged alone
            keys("revoke", "--machine", "vm-one"); shutil.rmtree(b.root / "refused", ignore_errors=True)
    (b.root / "there").mkdir()
    rc, out = issue(b.root / "there")
    check("refused: a bundle folder that exists, which is left alone", rc == 1 and (b.root / "there").is_dir() and not records(), (rc, out))
    check("revoke of a machine with no token from here", keys("revoke", "--machine", "vm-one")[0] == 1)
    cfg, names = shop / "stackshot.toml", shop / "renamed-names.tsv"
    had = cfg.read_text()
    changed, n = re.subn(r'(?m)^fleet_names = "[^"]*"', f'fleet_names = "{names}"', had)
    check("the test board's config names its names table", n == 1, n)
    names.write_text("lab-vm\tlab-vm\tv\t\t\tid-7\tvm-old\n")
    cfg.write_text(changed)
    rc, out = issue(b.root / "renamed", machine="vm-old")
    check("refused: a former name of a renamed machine", rc == 1 and "lab-vm" in out and not (b.root / "renamed").exists() and not records() and not key_holders(), (rc, out))
    lines = [x for f in (shop / "state/access").glob("*.jsonl") for x in map(json.loads, f.read_text().splitlines()) if x.get("reason") == "former_name"]
    check("...and logged once", len(lines) == 1, lines)
    cfg.write_text(had)

    # ---------------------------------------------------------------- the bundle
    def logged():
        return [(x["event"], x["detail"].get("rotated")) for f in (shop / "state/access").glob("*.jsonl") for x in map(json.loads, f.read_text().splitlines()) if x["event"].startswith("client_token_") and x["actor"] == "cli"]
    bundle = b.root / "bundle"
    seen = len(logged())
    began = time.monotonic()
    rc, out = issue(bundle)
    took = time.monotonic() - began
    print(f"bundle issue: {took:.1f} s")
    check("issue", rc == 0, (rc, out))
    check("issued within 30 seconds", took < 30, took)
    check("the bundle holds the token, the address and two keys, nothing else", files(bundle) == [f"agent-keys/{BACK}.key", f"agent-keys/{FRONT}.key", "client.token", "client.url"], files(bundle))
    check("folders 0700, files 0600", all((p.stat().st_mode & 0o777) == (0o700 if p.is_dir() else 0o600) for p in (bundle, *bundle.rglob("*"))), [(p.name, oct(p.stat().st_mode & 0o777)) for p in bundle.rglob("*")])
    token = (bundle / "client.token").read_text().strip()
    key = {a: (bundle / f"agent-keys/{a}.key").read_text().strip() for a in (FRONT, BACK)}
    check("nothing printed is a token or a key", not any(s in out for s in (token, *key.values())))
    check("the token carries the member mark", records()["vm-one"].get("member") == "zed")
    check("issue logs the mint", logged()[seen:] == [("client_token_minted", False)], logged())
    check("no readable copy of the token stays on the server", not list((shop / "secrets/client-tokens").glob("*")))
    owner = [p.read_text().strip() for p in (b.root / "main/secrets").iterdir() if p.is_file() and p.suffix != ".key"] + [(shop / "secrets/identity").read_text().strip()]
    everything = "".join(p.read_text() for p in bundle.rglob("*") if p.is_file())
    check("the bundle holds no secret of the owner's board or the server", not any(s and s in everything for s in owner))
    check("a second issue for the same machine replaces nothing", issue(b.root / "second")[0] == 1 and (shop / "secrets/clients.json").read_text().count("sha256") == 1)
    check("nor do the same agents under another machine", issue(b.root / "second", machine="vm-two")[0] == 1 and list(records()) == ["vm-one"])

    # ---------------------------------------------------------------- the machine token
    def bearer(secret, **more):
        return {"authorization": f"Bearer {secret}", **more}

    def http(board, method, path, headers, content=None):
        """One request as the proxy hands it to `board`'s server: the board's path prefix taken off."""
        if board == "main":
            return b.send(method, path, None, headers, content=content)
        return b._out.request(method, f"http://127.0.0.1:{b.ports[board]}{path}", headers={**headers, "host": "board.example.invalid"}, content=content)

    def read(board):
        return http(board, "GET", "/client/items/a1", bearer(token))

    r = read("shop")
    check("token: reads its own board", r.status_code == 200 and "SHOPWORD" in r.text, (r.status_code, r.text[:200]))
    for board in ("main", "barn"):
        r = read(board)
        check(f"token: refused on {board}", r.status_code in (401, 403) and "SECRET" not in r.text and "BARNWORD" not in r.text, (r.status_code, r.text[:200]))

    def post(body):
        return http("shop", "POST", "/client/message", bearer(token, **{"content-type": "application/json"}), json.dumps(body))

    r = post({"to": FRONT, "text": "hello", "sender": "main-build"})
    check("token: refused sending as an owner agent's name", r.status_code == 400 and "reaches no session" in r.text, (r.status_code, r.text[:300]))
    r = post({"to": THEIRS, "text": "hello", "sender": "zed"})
    check("token: refused writing to an owner session", r.status_code != 200 and "queued" not in r.text, (r.status_code, r.text[:300]))

    # ---------------------------------------------------------------- what vm/create.py asks this server before it puts a bundle into a VM, and before it ends one
    spec = importlib.util.spec_from_file_location("vm_create", os.path.join(STACK, "vm/create.py"))
    vm = importlib.util.module_from_spec(spec); sys.modules["vm_create"] = vm; spec.loader.exec_module(vm)

    def says(url, secret, read):      # its own transport is held in tests/vm_scenario.py
        r = http("shop", "GET", f"/client/{read}", {"authorization": f"Bearer {secret}"})
        return r.status_code, r.text
    vm.server_says = says

    def refusal(call, *a):
        try: call(*a)
        except vm.Refused as e: return str(e)
        return ""
    carried = vm.bundle_of(bundle)
    check("create.py reads the bundle as it is made", sorted(carried) == files(bundle), sorted(carried))
    check("create.py takes the VM's token: this machine's, and one member's own", not refusal(vm.takes_signins, "vm-one", carried), refusal(vm.takes_signins, "vm-one", carried))
    check("create.py refuses it for another VM's name", "as the machine vm-two" in refusal(vm.takes_signins, "vm-two", carried))
    check("create.py keeps the VM while the token is live", "has not refused" in refusal(vm.signins_ended, "vm-one", bundle, carried["client.token"]))
    mint = "import sys; sys.path.insert(0, sys.argv[1]); from stackshot.fleet import client; print(client.mint('vm-wide', ''))"
    r = subprocess.run([sys.executable, "-c", mint, STACK], capture_output=True, text=True, env=env, timeout=120)
    wide = {**carried, "client.token": pathlib.Path(r.stdout.strip()).read_text().strip()}
    check("create.py refuses a token that is held to no member", "one member's own" in refusal(vm.takes_signins, "vm-wide", wide), (r.stderr[-400:], refusal(vm.takes_signins, "vm-wide", wide)))
    subprocess.run([sys.executable, "-c", "import sys; sys.path.insert(0, sys.argv[1]); from stackshot.fleet import client; client.revoke('vm-wide')", STACK], check=True, capture_output=True, env=env, timeout=120)

    # ---------------------------------------------------------------- the agent keys
    def door(board, secret):
        """What the front door does with a bearer key (frontdoor/signin.py): it asks `board` whose it is and hands the board a signed identity, never the key. (status, identity)."""
        check_header = ident.sign(b"v" * 40, _bd.VERIFY_WHO)
        r = http(board, "GET", "/frontdoor/verify", bearer(secret, **{_bd.VERIFY_HEADER: check_header}))
        d = r.json() if r.status_code == 200 else {}
        return r.status_code, ident.agent(str(d.get("board") or ""), str(d.get("agent") or ""), str(d.get("sid") or ""))

    def rpc(board, identity, method, params, session=""):
        head = {"authorization": "Bearer " + os.environ["STACKSHOT_PORTAL_TOKEN"], ident.HEADER: ident.sign(mb.SECRET.encode(), identity), "content-type": "application/json", "accept": "application/json, text/event-stream", **({"mcp-session-id": session} if session else {})}
        r = http(board, "POST", "/mcp", head, json.dumps({"jsonrpc": "2.0", "method": method, "params": params, **({} if method.startswith("notifications/") else {"id": 1})}))
        data = [x[5:].strip() for x in r.text.splitlines() if x.startswith("data:")]
        return r, (json.loads(data[-1]) if data else {})

    def connect(board, secret):
        status, identity = door(board, secret)
        if status != 200:
            return status, "", ""
        r, _ = rpc(board, identity, "initialize", {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "guest", "version": "0"}})
        session = r.headers.get("mcp-session-id", "")
        rpc(board, identity, "notifications/initialized", {}, session)
        return r.status_code, session, identity

    def call(a, tool, args):
        session_id, identity = session[a]
        _, out = rpc("shop", identity, "tools/call", {"name": tool, "arguments": args}, session_id)
        result = out.get("result") or {}
        return bool(result.get("isError")) or "error" in out, " ".join(c.get("text", "") for c in result.get("content", [])) or json.dumps(out.get("error", ""))

    session = {}
    for a in (FRONT, BACK):
        status, *session[a] = connect("shop", key[a])
        check(f"key of {a}: signs in on its own board", status == 200 and session[a][1].startswith("!agent:shop:"), status)
        for board in ("main", "barn"):
            status = connect(board, key[a])[0]
            check(f"key of {a}: refused on {board}", status == 401, status)
    error, text = call(FRONT, "get", {"item_id": "a1"})
    check("key: reads its own board", not error and "SHOPWORD" in text, text[:300])
    error, text = call(FRONT, "message", {"to": FRONT, "text": "hello", "sender": "main-build"})
    check("key: refused sending as an owner agent's name", error and "signed in as the agent" in text, text[:300])

    # ---------------------------------------------------------------- an agent key reaches its member's own agents alone
    r = post({"to": MATE, "text": "hello", "sender": "zed"})
    check("token: a member's message reaches no session, this board's own included", r.status_code == 400 and "reaches no session" in r.text, (r.status_code, r.text[:300]))
    error, text = call(FRONT, "message", {"to": BACK, "text": "hello", "sender": FRONT})
    check("key: the pair writes to each other only when the other's session is on the VM, not another machine", error and "reaches no session" in text, text[:400])
    for other in (THEIRS, MATE, "00000000-0000-4000-8000-0000000000f0", "projects/mainsecret"):
        error, text = call(FRONT, "message", {"to": other, "text": "hello from the VM", "sender": FRONT})
        check(f"key: refused writing to {other}", error and "queued" not in text, text[:400])
    error, text = call(FRONT, "sessions", {})
    check("key: lists no session but the member's own", not error and BACK in text and MATE not in text and THEIRS not in text, text[:900])
    error, text = call(FRONT, "update", {"item_id": "a1", "mover": MATE, "sender": FRONT})
    check("key: refused handing an item to a session that is not the member's", error, text[:400])

    # ---------------------------------------------------------------- the one exception: the VM's cos front and cos back write to each other, by the side their keys record
    check("each key records its side", [json.loads((shop / "state/agent-keys.json").read_text())["keys"][a].get("side") for a in (FRONT, BACK)] == ["front", "back"])
    check("both keys of a VM are marked VM-held", [json.loads((shop / "state/agent-keys.json").read_text())["keys"][a].get("mark") for a in (FRONT, BACK)] == ["vm-held", "vm-held"])
    elsewhere = json.loads(sessions.read_text())
    sessions.write_text(json.dumps({k: v for k, v in elsewhere.items() if v["name"] not in (FRONT, BACK)}))      # the pair runs in the VM alone
    uuid_of = {FRONT: "11111111-0000-4000-8000-000000000001", BACK: "11111111-0000-4000-8000-000000000002"}
    for a in (FRONT, BACK):
        r = http("shop", "POST", "/client/register", bearer(token, **{"content-type": "application/json"}), json.dumps({"uuid": uuid_of[a], "name": a}))
        check(f"the VM reports the session of {a}", r.status_code == 200 and r.json().get("name") == a, (r.status_code, r.text[:300]))

    # the suite's server reads its fleet view from the fixture folder (STACKSHOT_FLEET_DIR), not the one a report materializes: the VM is written there as box `b`, as a live server's view has a client machine
    (shop / "fleet/b").mkdir()
    (shop / "fleet/b/machine.json").write_text(json.dumps({"letter": "b", "fleet": "vm-one", "claude": "1.0.0"}))
    (shop / "fleet/b/sessions.json").write_text(json.dumps({uuid_of[a]: {"name": a, "machine": "b", "seen": held[mb.BUILD_S]["seen"]} for a in (FRONT, BACK)}))

    def drain(a):
        r = http("shop", "POST", "/client/drain", bearer(token, **{"content-type": "application/json"}), json.dumps({"uuid": uuid_of[a]}))
        h = http("shop", "POST", "/client/held", bearer(token, **{"content-type": "application/json"}), json.dumps({"uuid": uuid_of[a]}))
        return r.text + h.text

    for a, to in ((FRONT, BACK), (BACK, FRONT)):
        word = f"PAIRWORD from {a}"
        error, text = call(a, "message", {"to": to, "text": word, "sender": a})
        check(f"pair: {a} writes to {to}", not error and "reaches no session" not in text, text[:600])
        got = drain(to)
        check(f"pair: the VM takes it for {to}", word in got, (text[:300], got[:600]))
    # an agent whose VM-held key records no member (`issue --mark vm-held`, a builder's): its message reaches another agent of the board, and that agent's reply reaches it
    BUILDER, uuid_of["shop-vm-builder"] = "shop-vm-builder", "11111111-0000-4000-8000-000000000003"
    def issued(agent, mark):
        r = subprocess.run([sys.executable, os.path.join(STACK, "stackshot/tools/agent_keys.py"), "issue", agent, "--mark", mark], capture_output=True, text=True, env=env, timeout=120)
        return r.stdout.strip()
    session[BUILDER] = connect("shop", issued(BUILDER, "vm-held"))[1:]
    session[MATE] = connect("shop", issued(MATE, "ordinary"))[1:]
    (shop / "fleet/b/sessions.json").write_text(json.dumps({uuid_of[a]: {"name": a, "machine": "b", "seen": held[mb.BUILD_S]["seen"]} for a in (FRONT, BACK, BUILDER)}))
    r = subprocess.run([sys.executable, "-c", "import sys; sys.path.insert(0, sys.argv[1]); from stackshot.fleet import client; client.mint('build-box')", STACK], capture_output=True, text=True, env=env, timeout=120)
    box = (shop / "secrets/client-tokens/build-box.token").read_text().strip()      # the builder's own machine: a token with no member
    r = http("shop", "POST", "/client/register", bearer(box, **{"content-type": "application/json"}), json.dumps({"uuid": uuid_of[BUILDER], "name": BUILDER}))
    check("builder: its session is reported", r.status_code == 200 and r.json().get("name") == BUILDER, (r.status_code, r.text[:300]))
    error, text = call(BUILDER, "message", {"to": MATE, "text": "BUILDWORD: is the branch ready?", "sender": BUILDER})
    check("builder: its message to another agent is queued", not error and "Refused" not in text, text[:600])
    error, text = call(MATE, "message", {"to": BUILDER, "text": "REPLYWORD: it is ready", "sender": MATE})
    check("builder: the other agent's reply is queued", not error and "Refused" not in text, text[:600])
    got = "".join(http("shop", "POST", f"/client/{verb}", bearer(box, **{"content-type": "application/json"}), json.dumps({"uuid": uuid_of[BUILDER]})).text for verb in ("drain", "held"))
    check("builder: the reply reaches it", "REPLYWORD" in got, (text[:300], got[:600]))
    for a in (BUILDER, MATE):
        subprocess.run([sys.executable, os.path.join(STACK, "stackshot/tools/agent_keys.py"), "revoke", a], capture_output=True, env=env, timeout=120)
    subprocess.run([sys.executable, "-c", "import sys; sys.path.insert(0, sys.argv[1]); from stackshot.fleet import client; client.revoke('build-box')", STACK], capture_output=True, env=env, timeout=120)
    for name, a, args in (("the other member's agent", FRONT, {"to": PIAS}), ("the other's transcript id, not its name", FRONT, {"to": uuid_of[BACK]}), ("itself", FRONT, {"to": FRONT}),
                          ("another session of the board", BACK, {"to": MATE}), ("a page", BACK, {"to": "projects/shopproj"})):
        error, text = call(a, "message", {"text": "hello", "sender": a, **args})
        check(f"pair: still no message to {name}", error and "queued" not in text, text[:400])
    r = post({"to": BACK, "text": "hello", "sender": FRONT})
    check("pair: the VM's token alone still sends nothing", r.status_code == 400 and "reaches no session" in r.text, (r.status_code, r.text[:300]))
    whose(BACK, "pia")
    error, text = call(FRONT, "message", {"to": BACK, "text": "hello", "sender": FRONT})
    check("pair: refused once the other is another person's", error and "reaches no session" in text, text[:400])
    whose(BACK, "zed")
    store = shop / "state/agent-keys.json"
    kept = store.read_text()
    for name, change in (("no side", {"side": None}), ("the same side", {"side": "front"}), ("another VM", {"machine": "vm-other", "vm_token": None}), ("another member", {"member": "pia"})):
        doc = json.loads(kept)
        doc["keys"][BACK] = {k: v for k, v in {**doc["keys"][BACK], **change}.items() if v is not None}
        store.write_text(json.dumps(doc))
        error, text = call(FRONT, "message", {"to": BACK, "text": "hello", "sender": FRONT})
        check(f"pair: refused where the other's key records {name}", error and "reaches no session" in text, text[:400])
    store.write_text(kept)
    sessions.write_text(json.dumps(elsewhere))
    shutil.rmtree(shop / "fleet/b")

    # ---------------------------------------------------------------- a record that says nothing is no end of the token
    clients = shop / "secrets/clients.json"
    good = clients.read_text()
    for what, text in (("cannot be read", "not json"), ("is no object", "[]"), ("has an entry that is no record", '{"vm-one": 1}'), ("is gone", None)):
        clients.unlink() if text is None else clients.write_text(text)
        said = refusal(vm.signins_ended, "vm-one", bundle, carried["client.token"])
        check(f"create.py keeps the VM while the token record {what}", "has not refused" in said, said)
        check(f"key: refused while the token record {what}", connect("shop", key[FRONT])[0] == 401)
    clients.write_text("not json")
    rc, out = keys("revoke", "--machine", "vm-none")
    check("revoke of a machine with no keys over such a record says it cannot be read", rc == 1 and "cannot be read" in out and clients.read_text() == "not json", (rc, out))
    rc, out = keys("revoke", "--machine", "vm-one")
    check("revoke over a record that cannot be read says the token is not confirmed ended", rc == 1 and "not confirmed ended" in out and clients.read_text() == "not json", (rc, out))
    rc, out = issue(b.root / "over-bad", machine="vm-two")
    check("issue over a record that cannot be read makes nothing and leaves it", rc == 1 and "cannot be read" in out and clients.read_text() == "not json" and not (b.root / "over-bad").exists(), (rc, out))
    clients.write_text(good)
    check("... and the keys it was asked to end are ended", not key_holders(), key_holders())
    lock = shop / "state/clients/lock"      # a folder in the lock file's place: `forget` fails over a record that reads well
    lock.unlink(missing_ok=True); lock.mkdir(parents=True)
    try: rc, out = keys("revoke", "--machine", "vm-one")
    finally: lock.rmdir()
    check("revoke that fails beside a readable record gives the real cause", rc == 1 and "not confirmed ended" in out and "IsADirectoryError" in out and "cannot be read" not in out and "vm-one" in records(), (rc, out))
    rc, out = keys("revoke", "--machine", "vm-one")
    check("... and run again over the record put right, it ends the token", rc == 0 and not records(), (rc, out, list(records())))

    def client(line, *a):
        return subprocess.run([sys.executable, "-c", f"import sys; sys.path.insert(0, sys.argv[1]); from stackshot.fleet import client; {line}", STACK, *a], capture_output=True, text=True, env=env, timeout=120)

    held_token = pathlib.Path(client("print(client.mint('vm-job', jobs_only=True))").stdout.strip()).read_text().strip()
    said = refusal(vm.signins_ended, "vm-job", bundle, held_token)
    check("create.py keeps the VM while the record still holds a token the board refuses", "has not refused" in said, said)
    client("client.revoke('vm-job')")

    # ---------------------------------------------------------------- the token ended or replaced by hand stops the keys too
    def keys_live(what):
        client("client.revoke('vm-one')")
        keys("revoke", "--machine", "vm-one")
        shutil.rmtree(bundle)
        check(f"issue, before {what}", issue(bundle)[0] == 0)
        new = {a: (bundle / f"agent-keys/{a}.key").read_text().strip() for a in (FRONT, BACK)}
        opened = {a: connect("shop", new[a]) for a in (FRONT, BACK)}
        check(f"both keys sign in, before {what}", all(v[0] == 200 for v in opened.values()), opened)
        return new, opened

    for what, line in (("a `client mint --rotate`", "client.mint('vm-one', 'zed')"), ("a `client revoke`", "client.command_revoke('vm-one')")):
        key, opened = keys_live(what)
        r = client(line)
        check(f"{what} by hand", r.returncode == 0, r.stderr[-400:])
        check(f"{what} leaves no record of the agents", "agents" not in records().get("vm-one", {}), records())
        for a in (FRONT, BACK):
            check(f"key of {a}: refused after {what}", connect("shop", key[a])[0] == 401)
            _, session_id, identity = opened[a]
            r, _ = rpc("shop", identity, "tools/call", {"name": "get", "arguments": {"item_id": "a1"}}, session_id)
            check(f"key of {a}: refused after {what}, the identity the door already holds", "SHOPWORD" not in r.text, (r.status_code, r.text[:200]))
        check(f"revoke after {what} finds the keys", keys("revoke", "--machine", "vm-one")[0] == 0 and not key_holders(), key_holders())

    key, opened = keys_live("revoke")
    session = {a: v[1:] for a, v in opened.items()}
    token = (bundle / "client.token").read_text().strip()
    carried = vm.bundle_of(bundle)

    # ---------------------------------------------------------------- the token is live, and a proxy on the way changed the header: no end of it
    for what, sent in (("dropped the header", {}), ("put its own sign-in in its place", {"authorization": "Basic " + "x" * 44}),
                       ("sent the token without Bearer", {"authorization": token}), ("cut the token short", {"authorization": f"Bearer {token[:31]}"}),
                       ("cut the token by one character", {"authorization": f"Bearer {token[:-1]}"}), ("appended a second value", bearer(f"{token}, Basic {'x' * 8}"))):
        def proxied(url, secret, read, sent=sent):
            r = http("shop", "GET", f"/client/{read}", sent)
            return r.status_code, r.text
        vm.server_says = proxied
        said = refusal(vm.signins_ended, "vm-one", bundle, carried["client.token"])
        check(f"create.py keeps the VM when a proxy {what}", "has not refused" in said, said)
    vm.server_says = says

    # ---------------------------------------------------------------- remove
    rc, out = keys("revoke", "--machine", "vm-one")
    check("revoke", rc == 0 and FRONT in out and BACK in out and not any(s in out for s in (token, *key.values())), (rc, out))
    check("no token and no key is left", not records() and not key_holders(), (list(records()), key_holders()))
    check("revoke logs the token's end", logged()[-1:] == [("client_token_revoked", None)], logged())
    check("token: refused after revoke", read("shop").status_code == 401, read("shop").status_code)
    check("create.py lets the VM go once the token is ended", not refusal(vm.signins_ended, "vm-one", bundle, carried["client.token"]), refusal(vm.signins_ended, "vm-one", bundle, carried["client.token"]))
    check("create.py puts an ended bundle into no VM", "as the machine vm-one" in refusal(vm.takes_signins, "vm-one", carried))
    for a in (FRONT, BACK):
        check(f"key of {a}: refused after revoke, a new connection", connect("shop", key[a])[0] == 401)
        session_id, identity = session[a]
        r, out = rpc("shop", identity, "tools/call", {"name": "get", "arguments": {"item_id": "a1"}}, session_id)
        check(f"key of {a}: refused after revoke, the identity the door already holds", "SHOPWORD" not in r.text, (r.status_code, r.text[:200]))


    # ---------------------------------------------------------------- a new key for an agent whose key records a member (`tools/agent_keys.py issue`)
    def reissue(agent):
        r = subprocess.run([sys.executable, os.path.join(STACK, "stackshot/tools/agent_keys.py"), "issue", agent, "--mark", "vm-held"], capture_output=True, text=True, env=env, timeout=120)
        return r.returncode, r.stdout.strip(), r.stderr

    def entry(agent):
        return json.loads((shop / "state/agent-keys.json").read_text())["keys"][agent]

    rc, out = issue(b.root / "again")
    check("issue again after revoke", rc == 0, (rc, out))
    before = entry(BACK)
    whose(BACK, "pia")
    rc, new, err = reissue(BACK)
    check("a new key is refused once the agent is another person's", rc == 1 and not new and entry(BACK) == before, (rc, err))
    whose(BACK, "zed")
    rc, new, err = reissue(BACK)
    check("control: a new key for the member's own agent keeps the member", rc == 0 and new and entry(BACK)["member"] == "zed" and entry(BACK)["sha256"] != before["sha256"], (rc, err))
    check("a new key from agent_keys.py records no side, and says so", "side" not in entry(BACK) and "no longer write to each other" in err, (entry(BACK).get("side"), err))
    check("a new key from agent_keys.py stays tied to the VM's token", entry(BACK).get("vm_token") == before["vm_token"] and entry(BACK)["machine"] == "vm-one", (entry(BACK).get("machine"), "vm_token" in entry(BACK)))
    check("... and signs in while that token is on record", connect("shop", new)[0] == 200)
    check("the VM's token is ended by hand", client("client.command_revoke('vm-one')").returncode == 0)
    check("... which stops the key issued again by hand", connect("shop", new)[0] == 401)
    tied = entry(BACK)
    rc, dead, err = reissue(BACK)
    check("no further key is issued for it while it records the ended token", rc == 1 and not dead and "revoke" in err and entry(BACK) == tied, (rc, err))
    check("revoke again", keys("revoke", "--machine", "vm-one")[0] == 0 and not key_holders(), key_holders())

print(f"{len(ran) - len(fails)}/{len(ran)} checks passed")
sys.exit(1 if fails else 0)
