"""Scenario test for the `start` tool (stackshot/web/tools/start.py): what a member's own chat app reads first, and that it holds only that member's.

Offline and hermetic: made-up items, members and rules in a temp folder, no network. Two parts, each in processes of its own (the board reads its config and keeps module state at import):

Part `door`: two real board servers (`main` and `barn`), each a child process on 127.0.0.1 behind the real front door run in this process. Alice is on both, Carol on `main` alone, Bob on `barn` alone.
  * Carol gets her own waiting items and no other member's (a question of hers that stores no mover, which the home list also puts under the first member, is hers alone), nothing from the board she is not on, her own rules and nobody else's, never the board's rulebook; `barn` named by her is refused;
  * Alice calls once per board (with no board named she is asked which) and each answer holds that board's; an item with two members' steps shows each their own;
  * the list is capped and says how many there are, a long line and a long rules file are cut, a rules file that links out of its folder reads as none;
  * what the answer tells the app to do works: a write with the member's name as sender is taken;
  * the front door's instructions tell a member to call `start`, and do not tell an agent.

Part `alone`: a board of one member with no front door and sign-in off: the member's answer; a rules file that cannot be taken is said so and logged, and only a missing one reads as none;
an agent's and a stranger's identity are refused.

    tests/run-suite start        -> exit 0 / 1"""
import json, os, pathlib, re, subprocess, sys

SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
PARTS = ("door", "alone")
MEMBERS = {"Alice": ["main", "barn"], "Carol": ["main"], "Bob": ["barn"]}
SECRET = "identity-secret-0123456789"      # the one tests/_frontdoor_brains.py Door writes
FAILS, RAN = [], []


def check(name, cond, got=None):
    RAN.append(name)
    if not cond:
        FAILS.append(name); print(f"FAIL {name}" + (f": {str(got)[:700]}" if got is not None else ""))


def item(T, n, title, status="open", **meta):
    (T / f"store/a/{n}.json").write_text(json.dumps({"id": str(n), "subject": title, "description": "- A thing.\n- Done when done.", "status": status,
                                                     "metadata": {"owner": "sparrow", "project": "projects/alpha", **meta}}))


def decision(who, text):
    return {"needs": "decision", "ask": f"{who}: {text}", "options": [{"label": "A", "line": "the first", "recommended": True}, {"label": "B", "line": "the second"}]}


def instance(T, door_table="", own_members=None):
    """One board's instance under T: config, store folders, page and rulebook; sets the environment the board reads at import."""
    import _instance
    toml = _instance.apply(_instance.base_toml())
    toml = toml.replace('session_links = "~/.local/state/salamander/fleet"', 'session_links = ""', 1)
    for key, val in (("repo", f"{T}"), ("store", f"{T}/store"), ("markdown", f"{T}/board.md"), ("brain", f"{T}/brain"),
                     ("state", f"{T}/state"), ("secrets", f"{T}/secrets"), ("project_touch", f"{T}/touch"), ("rules", f"{T}/RULES.md"), ("timezone", "Asia/Dubai")):
        toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
    toml, n = re.subn(r'(?m)^prefixes = .*$', 'prefixes = ["[work] ", "[home] "]', toml); assert n == 1
    if own_members is None:
        toml = _instance.drop_members(toml) + door_table
    else:
        toml = _instance.drop_members(toml) + own_members
    for d in ("store/a", "fleet/a", "state", "brain/projects", "member-rules"): (T / d).mkdir(parents=True, exist_ok=True)
    (T / "stackshot.toml").write_text(toml, encoding="utf-8")
    (T / "RULES.md").write_text("# rules\n\nOWNER-RULEBOOK-MARKER\n" + "- a rule the connector serves, long enough to count as a rulebook.\n" * 20, encoding="utf-8")
    (T / "fleet/a/sessions.json").write_text("{}"); (T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "testbox", "claude": "1.0.0"}))
    (T / "store/projects.json").write_text(json.dumps({"pages": {"projects/alpha": {"title": "Alpha", "name": "Alpha", "org": "home", "tags": [], "type": "project", "session": "sparrow", "status": "active", "board": [], "board_row": False, "updated": 1, "mirror": ""}}}))
    (T / "store/next-id").write_text("100"); (T / "store/anchors.json").write_text("{}")
    (T / "brain/projects/alpha.md").write_text("---\ntitle: Alpha\n---\n\n# Alpha\n")
    os.environ.update(STACKSHOT_CONFIG=f"{T}/stackshot.toml", STACKSHOT_AUTH="off", STACKSHOT_FLEET_DIR=f"{T}/fleet"); os.environ.pop("STACKSHOT_URL", None)


def fill(T, board):
    """The items and rules of one of the two boards behind the front door."""
    rules = T / "member-rules"
    if board == "main":
        item(T, 1, "[home] Sign the form", mover="Carol", next="Carol: CAROL-STEP sign the form")
        item(T, 2, "[home] Book the room", mover="Alice", next="Alice: ALICE-STEP book the room " + "x" * 400)
        item(T, 3, "[home] ALICE-TITLE venue", **decision("Alice", "ALICE-ASK which venue"))
        item(T, 4, "[home] Menu chosen", **decision("Carol", "CAROL-ASK which menu"))
        item(T, 5, "[home] AGENT-TITLE build", next="sparrow: AGENT-STEP build it")
        item(T, 6, "[home] Guest list", mover="Alice", next="Alice: ALICE-BOTH list hers\nCarol: CAROL-BOTH list hers")
        item(T, 7, "[home] CLOSED-TITLE old", status="completed", next="Carol: CLOSED-STEP done")
        (rules / "Alice.md").write_text("ALICE-RULE-MARKER answer in French.\n")
        (rules / "Carol.md").write_text("CAROL-RULE-MARKER keep answers short.\n")
    else:
        item(T, 1, "[home] BARN-ALICE title", mover="Alice", next="Alice: BARN-ALICE-STEP feed the goat")
        item(T, 2, "[home] BARN-OUTSIDER title", mover="Carol", next="Carol: BARN-CAROL-STEP not a member here")
        for n in range(10, 27):
            item(T, n, f"[home] BARN-BOB title {n}", mover="Bob", next=f"Bob: BARN-BOB-STEP {n}")
        (rules / "Alice.md").write_text("BARN-RULE-MARKER " + "y" * 9000)
        (rules / "Bob.md").symlink_to(T / "RULES.md")


def serve(board, root):
    """The child: one real board server behind the front door, on a free port it prints; it ends when its stdin closes."""
    sys.path.insert(0, SCR); sys.path.insert(0, STACK)
    import logging, socket, threading, uvicorn
    T = pathlib.Path(root) / board; T.mkdir()
    instance(T, door_table=(f'\n[behind_frontdoor]\nidentity_secret_file = "{root}/door-identity.key"\nidentity_max_age_seconds = 120\n'
                            f'members_file = "{root}/door-members.json"\nboard_name = "{board}"\n'))
    fill(T, board)
    logging.disable(logging.INFO)
    from stackshot.web import server
    sock = socket.socket(); sock.bind(("127.0.0.1", 0))
    srv = uvicorn.Server(uvicorn.Config(server.mcp.http_app(path="/mcp"), log_level="warning", lifespan="on", timeout_graceful_shutdown=3))
    th = threading.Thread(target=lambda: srv.run(sockets=[sock]), daemon=True); th.start()
    print(f"PORT {sock.getsockname()[1]}", flush=True)
    sys.stdin.read()
    srv.should_exit = True; th.join(15)


def part_door():
    sys.path.insert(0, SCR); sys.path.insert(0, STACK)
    import asyncio, logging, types
    import _scratch
    root = pathlib.Path(_scratch.mkdtemp(prefix="start-door-"))
    fd = os.open(root / "door-identity.key", os.O_WRONLY | os.O_CREAT, 0o600)
    with os.fdopen(fd, "w") as f: f.write(SECRET + "\n")
    (root / "door-members.json").write_text(json.dumps(MEMBERS))
    children = []
    door = None
    try:
        boards = {}
        for name in ("main", "barn"):
            p = subprocess.Popen([sys.executable, os.path.abspath(__file__), "serve", name, str(root)], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
            children.append(p)
            line = p.stdout.readline()
            while line and not line.startswith("PORT "):
                line = p.stdout.readline()
            assert line, f"board {name} did not start"
            boards[name] = types.SimpleNamespace(url=f"http://127.0.0.1:{int(line.split()[1])}/mcp", token=f"BOARDTOK-{name}-0123456789abcdef")
        logging.disable(logging.INFO)
        import _frontdoor_brains as fb
        from stackshot.core import frontdoor_identity as ident
        from stackshot.frontdoor import instructions as ins
        door = fb.Door(str(root), {}, MEMBERS, boards=boards)

        async def answer(c, board=None):
            return json.loads(await fb.call(c, "start", {"board": board} if board else {}))

        def titles(a):
            return sorted(i["title"] for i in a["waiting_on_you"]["items"])

        async def run():
            async with door.client("Carol") as c:
                tools = {t.name for t in await c.list_tools()}
                check("the front door lists start to a member", "start" in tools, sorted(tools))
                text = c.initialize_result.instructions or ""
                check("the connect instructions tell a member to call start, within the first 512 characters after the preface", ins.START_LINE in text and text.index(ins.START_LINE) < 512, text[:600])
                a = await answer(c)
                whole = json.dumps(a)
                check("the answer is for the signed-in member", a["you"] == "Carol" and 'sender="Carol"' in " ".join(a["how_to_use"]) and "Carol" in a["role"], a)
                check("Carol gets the items that wait on her and no other", titles(a) == ["Guest list", "Menu chosen", "Sign the form"] and a["waiting_on_you"]["total"] == 3, a["waiting_on_you"])
                steps = {i["title"]: i.get("your_steps", []) for i in a["waiting_on_you"]["items"]}
                check("an item with two members' steps shows her own step alone", steps.get("Guest list") == ["Carol: CAROL-BOTH list hers"] or steps.get("Guest list") == ["CAROL-BOTH list hers"], steps)
                check("her question comes with its item", any("CAROL-ASK" in i.get("ask", "") for i in a["waiting_on_you"]["items"]), a["waiting_on_you"])
                check("nothing of another member, of work that waits on nobody, or of a closed item", not re.search(r"ALICE-(STEP|ASK|TITLE|BOTH|RULE)|AGENT-|CLOSED-", whole), whole)
                check("nothing from the board she is not on", "BARN" not in whole, whole)
                check("her own rules, and never the board's rulebook", a["your_rules"] == "CAROL-RULE-MARKER keep answers short." and "OWNER-RULEBOOK-MARKER" not in whole, a.get("your_rules"))
                refused = await fb.refusal(c, "start", {"board": "barn"})
                check("naming the other board is refused", refused is not None and "BARN" not in refused, refused)
                wrote = await fb.refusal(c, "create", {"sender": "Carol", "subject": "Cake ordered", "description": "- Goal: the cake for the day is ordered.\n- Done when the baker confirms it.", "project": "projects/alpha", "mover": "Carol", "needs": ["decision"],
                                                     "ask": "Decide: Carol to order the lemon cake? · Recommend: yes · Stakes: low, a cake · By: 2030-01-01"})
                check("a write under her name, as the answer says, is taken", wrote is None, wrote)

            async with door.client("Alice") as c:
                unnamed = await fb.refusal(c, "start")
                check("a member of two boards who names none is asked which", unnamed is not None and "board" in unnamed, unnamed)
                m, b = await answer(c, "main"), await answer(c, "barn")
                check("her main answer holds her main items alone, not another member's question that stores no mover", titles(m) == ["ALICE-TITLE venue", "Book the room", "Guest list"] and "BARN" not in json.dumps(m) and "CAROL-" not in json.dumps(m), m["waiting_on_you"])
                check("her barn answer holds her barn item alone", titles(b) == ["BARN-ALICE title"] and not re.search(r"BARN-(BOB|CAROL|OUTSIDER)", json.dumps(b)), b["waiting_on_you"])
                check("a long step is cut", all(len(s) <= 200 for i in m["waiting_on_you"]["items"] for s in i.get("your_steps", [])), m["waiting_on_you"])
                check("a long rules file is cut and says so", len(b["your_rules"]) < 8100 and b["your_rules"].startswith("BARN-RULE-MARKER") and "[cut at 8000 characters]" in b["your_rules"], len(b["your_rules"]))

            async with door.client("Bob") as c:
                a = await answer(c)
                w = a["waiting_on_you"]
                check("the list is capped and says how many there are", w["total"] == 17 and len(w["items"]) == 15 and all(i["title"].startswith("BARN-BOB") for i in w["items"]), w)
                check("a rules file that links out of the folder is not read, and the answer says so", a["your_rules"] is None and "could not be read" in a["your_rules_note"] and "OWNER-RULEBOOK-MARKER" not in json.dumps(a), a)

            composed = await ins.Instructions(door.door).compose(ident.agent("main", "sparrow", "1700000000123"))
            check("an agent's instructions do not carry the start line", "You are on: board main." in composed and ins.START_LINE not in composed, composed[:600])
            person = await ins.Instructions(door.door).compose("Carol")
            check("a member's do", ins.START_LINE in person, person[:600])

        asyncio.run(run())
    finally:
        if door is not None: door.stop()
        for p in children:
            try:
                p.stdin.close(); p.wait(20)
            except (OSError, subprocess.TimeoutExpired):
                p.kill(); p.wait()


def part_alone():
    sys.path.insert(0, SCR); sys.path.insert(0, STACK)
    import logging
    import _scratch
    T = pathlib.Path(_scratch.mkdtemp(prefix="start-alone-"))
    instance(T, own_members='\n[[members]]\nname = "Sol"\nemails = ["sol@example.test"]\n')
    item(T, 1, "[home] Sign the form", mover="Sol", next="Sol: SOL-STEP sign it")
    (T / "member-rules/Sol.md").write_text("SOL-RULE-MARKER\n")
    logging.disable(logging.INFO)
    from stackshot.web import server      # noqa: F401  (the board as it is served: registers every tool)
    from stackshot.web.auth import oauth
    from stackshot.web.tools import start
    from fastmcp.exceptions import ToolError

    def refusal(who):
        real, oauth._who = oauth._who, (lambda: who)
        try:
            start.stackshot_start(); return None
        except ToolError as e:
            return str(e)
        finally:
            oauth._who = real

    a = json.loads(start.stackshot_start())
    check("sign-in off on a board of one is its member", a["you"] == "Sol" and a["your_rules"] == "SOL-RULE-MARKER" and [i["title"] for i in a["waiting_on_you"]["items"]] == ["Sign the form"], a)
    said = []
    catch = logging.Handler(); catch.emit = lambda r: said.append(r.getMessage())
    logging.getLogger("stackshot.start").addHandler(catch)
    rules = T / "member-rules/Sol.md"

    def unread(what):
        said.clear()
        b = json.loads(start.stackshot_start())
        whole = json.dumps(b)
        check(f"{what}: the member is told the saved rules could not be read, with no path or error text", b["your_rules"] is None and "could not be read" in b["your_rules_note"]
              and str(T) not in whole and not re.search(r"Errno|codec|Sol\.md", whole), b)
        check(f"{what}: it is logged", len(said) == 1 and str(rules) in said[0], said)

    rules.write_bytes(b"caf\xe9 only\n")
    unread("a rules file that is not UTF-8")
    rules.unlink(); rules.mkdir()
    unread("a folder where the rules file goes")
    rules.rmdir(); rules.symlink_to(T / "member-rules/gone.md")
    unread("a link to nothing")
    rules.unlink()
    if os.geteuid():      # root reads a file whatever its mode
        rules.write_text("SOL-RULE-MARKER\n"); rules.chmod(0)
        unread("a rules file with no read permission")
        rules.unlink()
    said.clear()
    b = json.loads(start.stackshot_start())
    check("a member with no file is told no rules are saved, and nothing is logged", b["your_rules"] is None and "No rules of their own are saved" in b["your_rules_note"] and not said, (b, said))

    got = refusal(oauth.AGENT_LABEL + "sparrow")
    check("an agent's key is refused and told to use rules", got is not None and "rules" in got and "SOL-" not in got, got)
    got = refusal("stranger@example.test")
    check("an identity that names no member is refused", got is not None and "SOL-" not in got, got)


def main():
    if len(sys.argv) > 1 and sys.argv[1] == "serve":
        serve(sys.argv[2], sys.argv[3]); return 0
    if len(sys.argv) > 1:
        {"door": part_door, "alone": part_alone}[sys.argv[1]]()
        print(f"{sys.argv[1]}: {len(RAN) - len(FAILS)}/{len(RAN)} checks passed")
        return 1 if FAILS or not RAN else 0
    codes = [subprocess.run([sys.executable, os.path.abspath(__file__), part], timeout=600).returncode for part in PARTS]
    return 1 if any(codes) else 0


if __name__ == "__main__":
    sys.exit(main())
