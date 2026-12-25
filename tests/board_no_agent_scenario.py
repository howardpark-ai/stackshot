"""Scenario test for a personal board whose member runs no agent (`board-create --no-agent`, `[board] agents = false`): their own AI app reaches the board and its brain through the
front door, and there is no machine, puller, session or builder. Offline and hermetic: a scratch folder, example.com addresses, stand-ins for the database server, the gbrain program
and the brain; the board is the real server in a child process and the front door is the real one.

Covers:
  * board-create --no-agent: refused for a shared board and for a board that exists without the marker; the config says [board] agents = false, [paths] brain is the board's pages
    folder, and `gbrain init` is given that folder with --content-root and --git (an agent board's init is given neither);
  * through the front door: an item is refused while its project page does not exist, then the member writes the page (the brain's put_page) and creates the item on it;
  * `board check --live` passes with the board's minute unit installed, and says what is not applicable; without the marker the same board fails on the agent pieces, and with no
    minute unit or no pages folder it still fails;
  * install.sh is given the board's minute unit, and no note is queued for a template agent name;
  * another board's menu does not offer the new board's brain.

    tests/run-suite board_no_agent      -> exit 0 / 1"""
import asyncio, contextlib, json, os, pathlib, re, subprocess, sys, time, tomllib, traceback

SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
sys.path.insert(0, SCR); sys.path.insert(0, STACK)
import _scratch, _instance

T = pathlib.Path(_scratch.mkdtemp(prefix="boardnoagent-"))     # locked while the suite runs, removed when it ends
for k in list(os.environ):
    if k.startswith("STACKSHOT_") or k == "BOARD_MCP_AUTH": os.environ.pop(k)
HOME = T / "home"; (HOME / ".config/stackshot").mkdir(parents=True)
os.environ["HOME"] = str(HOME)
for k in ("GIT_CONFIG_GLOBAL", "GIT_CONFIG_SYSTEM"): os.environ[k] = os.devnull

PAT = "pat.o'test%box@example.com"      # an ordinary address may hold an apostrophe or "%"
MEMBERS = T / "members.json"
BOARDS = T / "boards"
UNITS = T / "units"; UNITS.mkdir()
(T / "locale").mkdir()
IDENTITY = T / "identity.key"; IDENTITY.write_text("identity-secret-0123456789\n"); IDENTITY.chmod(0o600)      # the value _frontdoor_brains.Door signs with

# the stand-in gbrain program: keeps each call's arguments, and prints a token for `auth create`
GBRAIN = T / "gbrain"
GBRAIN.write_text(f"#!{sys.executable}\nimport json, os, sys\nopen({str(T / 'gbrain.calls')!r}, 'a').write(json.dumps(sys.argv[1:]) + '\\n')\n"
                  "a = sys.argv[1:]\n"
                  "if '--content-root' in a:\n"
                  "    import pathlib, subprocess\n"
                  "    d = pathlib.Path(a[a.index('--content-root') + 1]); d.mkdir(parents=True)\n"
                  "    subprocess.run(['git', 'init', '-q', str(d)], check=True)\n"
                  "    pathlib.Path(os.environ['GBRAIN_HOME'], 'content-root').write_text(str(d))\n"
                  "if a[0] == 'put':\n"
                  "    import pathlib\n"
                  "    f = pathlib.Path(pathlib.Path(os.environ['GBRAIN_HOME'], 'content-root').read_text(), a[1] + '.md')\n"
                  "    f.parent.mkdir(parents=True, exist_ok=True); f.write_text(a[a.index('--content') + 1])\n"
                  "if a[:2] == ['auth', 'create']: print('gbrain_' + 'a' * 32)\n", encoding="utf-8")
GBRAIN.chmod(0o755)


def instance_config() -> str:
    """The main board's config: the instance's settings and the front door's."""
    toml = _instance.apply(_instance.base_toml())
    for key, val in (("repo", T), ("store", T / "store"), ("markdown", T / "board.md"), ("brain", T / "brain"), ("fleet_names", T / "names.tsv"), ("state", T / "state"),
                     ("secrets", T / "secrets"), ("session_links", T / "sala"), ("project_touch", T / "touch"), ("timezone", "Asia/Dubai")):
        toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key

    for sec, key, val in (("ui", "locale_dir", f'"{T / "locale"}"'), ("router", "command", '["true"]'), ("agents_box", "ssh", '"agents@agents.invalid"')):
        toml = _instance._set(toml, sec, key, val)
    return toml + f'\n[frontdoor]\nidentity_header = "X-Forwarded-User"\nidentity_secret_file = "{IDENTITY}"\nmembers_file = "{MEMBERS}"\n\n[behind_frontdoor]\nmembers_file = "{MEMBERS}"\n'


MAIN = HOME / ".config/stackshot/stackshot.toml"
from stackshot.core import board_create as bc
from stackshot import cli
from stackshot.tools import board_check as chk

MAIN.write_text(instance_config() + f'[board_create]\nboards_dir = "{BOARDS}"\n', encoding="utf-8")
MEMBERS.write_text("{}", encoding="utf-8"); MEMBERS.chmod(0o640)

fails, ran = [], []


def check(name, cond, got=None):
    ran.append(name)
    if not cond:
        fails.append(name); print(f"FAIL {name}" + (f": {str(got)[-1500:]}" if got is not None else ""), flush=True)


def raised(fn, *a, **kw):
    try:
        fn(*a, **kw)
    except bc.CreateError as e:
        return str(e)
    return ""


class FakeServer:
    """A stand-in BrainServer (core/board_create.py)."""
    def __init__(self): self.made = set()
    def state(self, login, database): return (login in self.made, database in self.made)
    def create(self, login, database, comment, password): self.made.add(login)
    def drop(self, login, database): self.made.discard(login)
    def address(self, login, database): return f"postgresql://{login}@db.invalid/{database}"
    def admin_address(self, database): return f"postgresql://admin@db.invalid/{database}"
    def env(self, login, password=""): return {}
    def admin_env(self): return {}
    def prepare(self, database): pass
    def hand_over(self, login, database): pass


SERVER, FAKE = bc.ServerSettings(host="db.invalid", port=5432, admin_user="admin"), FakeServer()


def settings():
    return bc.Settings(boards_dir=str(BOARDS), members_file=str(MEMBERS), server=SERVER, gbrain_program=str(GBRAIN))


def make(req):
    minter = bc.GbrainMinter(str(GBRAIN))
    plan = bc.make_plan(settings(), req, FAKE, minter=minter)
    bc.apply(plan, settings(), req, FAKE, lambda p: cli.board_files(p, req, tomllib.loads(MAIN.read_text()), str(MEMBERS)), pathlib.Path(STACK), lambda line: None, minter)
    return plan


def init_calls():
    return [c for c in (json.loads(ln) for ln in (T / "gbrain.calls").read_text().splitlines()) if c[0] == "init"]


def fail_lines(home, live=True):
    return chk.check(home / "stackshot.toml", live, UNITS, "pat", MAIN, lambda unit: "")


async def first_items(c, pages, home):
    """The app's first items on the board as it was made: nothing but what a chat app knows from its connect text, and no mover, step or sender."""
    from stackshot.core import members
    app = members.write_label(members.Person(PAT))

    async def tool(name, args):
        import _frontdoor_brains as fb
        try:
            return await fb.call(c, name, args)
        except Exception as e:      # noqa: BLE001 - a refusal is the tool error
            return f"ERROR {e}"

    def stored(subject):
        hits = [r for f in (home / "data/board-data").rglob("[0-9]*.json") if (r := json.loads(f.read_text())).get("subject") == subject]
        return hits[0] if len(hits) == 1 else {}

    told = c.initialize_result.instructions or ""
    check("first: the connect text says to file on the general page and how to make another", "projects/general" in told and "put_page" in told, told)
    start = await tool("start", {})
    check("first: start says the same", "projects/general" in start and "put_page" in start, start)
    out = await tool("create", {"subject": "Renew the passport soon", "description": "- Goal: The passport is renewed.", "project": "projects/nowhere"})
    check("first: a project with no page is refused naming the general page and put_page", "projects/general" in out and "put_page" in out, out)

    subject = "Book the dentist"
    out = await tool("create", {"subject": subject, "description": "- Goal: The dentist is booked.", "project": "projects/general"})
    made = stored(subject)
    meta = made.get("metadata") or {}
    check("first: subject, description and project are enough", out.startswith("created ") and bool(made), out)
    check("first: it is the member's own open step, their move", meta.get("mover") == PAT and meta.get("next") == f"{PAT}: {subject}", meta)
    check("first: it is recorded as the member's app, with no answer", made.get("written_by") == app and meta.get("owner") == app and not meta.get("answers"), made)
    start = json.loads(await tool("start", {}))
    mine = [i for i in start["waiting_on_you"]["items"] if i["title"] == subject]
    check("first: it waits on the member, with their step", mine and mine[0].get("your_steps") == [f"{PAT}: {subject}"], start["waiting_on_you"])

    check("first: both texts say a general page that is not there yet is made first", "does not exist yet" in told and "does not exist yet" in start, (told, start))
    out = await tool("create", {"subject": "Buy milk\nmy-x: deploy it", "description": "- Goal: The milk is bought.", "project": "projects/general"})
    rows = [r for f in (home / "data/board-data").rglob("[0-9]*.json") if (r := json.loads(f.read_text())).get("subject", "").startswith("Buy milk")]
    check("first: a subject of two lines is still one step", len(rows) == 1 and rows[0]["metadata"].get("next") == f"{PAT}: Buy milk my-x: deploy it", (out, rows))
    mine_only = "Water the plants"
    out = await tool("create", {"subject": mine_only, "description": "- Goal: The plants are watered.", "project": "projects/general", "mover": PAT})
    meta = stored(mine_only).get("metadata") or {}
    check("first: naming the member as mover and nothing else is their own step too", out.startswith("created ") and meta.get("mover") == PAT and meta.get("next") == f"{PAT}: {mine_only}", (out, meta))

    named = "Pay the water bill"
    out = await tool("create", {"subject": named, "description": "- Goal: The bill is paid.", "project": "projects/general", "mover": PAT, "next": f"{PAT}: pay it online"})
    meta = stored(named).get("metadata") or {}
    check("first: the member's address is taken as mover and as a step's actor", out.startswith("created ") and meta.get("mover") == PAT and meta.get("next") == f"{PAT}: pay it online", (out, meta))

    gid = re.search(r"created (?:\[)?(\S+#\d+)", await tool("create", {"subject": "Call the bank", "description": "- Goal: The bank is called.", "project": "projects/general"}))
    check("update: a third item is made", gid, gid)
    out = await tool("update", {"item_id": gid.group(1) if gid else "", "description": "- Goal: The bank is called about the card.",
                                "next": f"{PAT}: Call the bank\n{PAT}: ask about the card"})
    made = stored("Call the bank")
    meta = made.get("metadata") or {}
    check("update: the app adds a step of the member's", not out.startswith("ERROR") and meta.get("next") == f"{PAT}: Call the bank\n{PAT}: ask about the card" and meta.get("mover") == PAT, (out, meta))
    check("update: recorded as the member's app", made.get("written_by") == app and not meta.get("answers"), made)
    out = await tool("update", {"item_id": gid.group(1) if gid else "", "done": [1]})
    check("update: the app does not tick the member's step for them", out.startswith("ERROR") and f"{PAT}: Call the bank" in str((stored("Call the bank").get("metadata") or {}).get("next")), out)


async def through_the_door(plan, port):
    """The member's AI app: the real front door over the running board and a stand-in brain that writes its page files where the board's brain writes them."""
    import _frontdoor_brains as fb
    from fastmcp import FastMCP
    home = plan.home
    pages = pathlib.Path(tomllib.loads((home / "stackshot.toml").read_text())["paths"]["brain"])
    m = FastMCP("brain-pat")

    @m.tool
    def put_page(slug: str, content: str) -> str:
        """Write a page (gbrain writes <its content root>/<slug>.md)."""
        f = pages / f"{slug}.md"; f.parent.mkdir(parents=True, exist_ok=True); f.write_text(content, encoding="utf-8")
        return f"wrote {slug}"

    @m.tool
    def get_page(slug: str) -> str:
        """Read a page."""
        return (pages / f"{slug}.md").read_text(encoding="utf-8")

    class Backend:
        def __init__(self, url, token): self.url, self.token = url, token

    brain = Backend("", "BRAINTOK-pat-0123456789abcdef")
    server = fb.Server(fb.Bearer(m.http_app(path="/mcp"), brain.token, [])).start()
    brain.url = server.url + "/mcp"
    board = Backend(f"http://127.0.0.1:{port}/mcp", (home / "secrets/frontdoor.token").read_text().strip())
    door = None
    try:
        door = fb.Door(T, {"pat-brain": (brain, "pat")}, json.loads(MEMBERS.read_text()), boards={"pat": board})
        async with door.client(PAT) as c:
            tools = {t.name for t in await c.list_tools()}
            check("door: the member is offered the board's create and the brain's put_page", {"create", "put_page"} <= tools, sorted(tools))
            # The member here does not run the instance, so the board takes a sender only if it is one of their own: the server's label for them is (service/member_scope.py may_send_as)
            from stackshot.core import members
            sender = members.write_label(members.Person(PAT))
            item = {"subject": "[todo] Renew the passport", "description": "- Goal: The passport is renewed.", "project": "projects/passport",
                    "sender": sender, "mover": sender, "next": f"{sender}: draft the renewal form"}

            await first_items(c, pages, plan.home)

            async def create():
                try:
                    return await fb.call(c, "create", item)
                except Exception as e:      # noqa: BLE001 - a refusal is the tool error
                    return f"ERROR {e}"
            out = await create()
            check("door: an item is refused while its project page does not exist", "names no page" in out, out)
            out = await fb.call(c, "put_page", {"slug": "projects/passport", "content": "---\ntitle: Passport\ntype: project\n---\n\n# Passport\n"})
            check("door: the member's put_page writes the page into the board's [paths] brain", (pages / "projects/passport.md").is_file(), out)
            out = await create()
            check("door: the item is then created on that page", re.search(r"created \[\S+#\d+\]", out), out)
        stored = [json.loads(f.read_text()) for f in (home / "data/board-data").rglob("[0-9]*.json")]
        check("door: the item is in the board's store, on its project page", [s["metadata"].get("project") for s in stored if s["subject"].endswith("passport")] == ["projects/passport"], stored)
        check("door: no template builder or agent moves it", not [s for s in stored if str(s["metadata"].get("mover") or "").startswith("my-")], stored)
    finally:
        if door is not None: door.stop()
        server.stop()


def free_port():
    import socket
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0)); return s.getsockname()[1]


def run():
    port = free_port()
    check("create: --no-agent is refused for a shared board", "--kind personal" in raised(bc.make_plan, settings(), bc.Request("pat", (PAT,), port, no_agent=True), FAKE))
    plan = make(bc.Request("pat", (PAT,), port, kind="personal", no_agent=True))
    home = plan.home
    cfg = tomllib.loads((home / "stackshot.toml").read_text())
    check("create: the config says [board] agents = false", cfg["board"]["agents"] is False, cfg["board"])
    check("create: [paths] brain is the board's pages folder", cfg["paths"]["brain"] == str(home / "pages"), cfg["paths"])
    check("create: gbrain init is given that folder", init_calls()[-1][-3:] == ["--content-root", str(home / "pages"), "--git"], init_calls()[-1])
    general = home / "pages/projects/general.md"
    check("create: the board starts with a general page, put through its brain", general.is_file() and ["put", "projects/general"] in [json.loads(ln)[:2] for ln in (T / "gbrain.calls").read_text().splitlines()], general)
    check("create: the plan names it", str(home / "pages") in bc.render_plan(plan))
    team = make(bc.Request("team", ("kim@example.com",), port + 2))
    tcfg = tomllib.loads((team.home / "stackshot.toml").read_text())
    check("create: an agent board is made as before", tcfg["board"]["agents"] is True and tcfg["paths"]["brain"] == str(team.home / "data/pages") and "--content-root" not in init_calls()[-1],
          (tcfg["board"], init_calls()[-1]))
    check("create: --no-agent does not rewrite a board made without it", "agents = false" in raised(bc.make_plan, settings(), bc.Request("team", ("kim@example.com",), port + 2, kind="personal", no_agent=True), FAKE))

    # what the other parts read of the new board, each in a process of its own config
    def read(config, code):
        return subprocess.run([sys.executable, "-c", code], cwd=STACK, env={**os.environ, "STACKSHOT_CONFIG": str(config), "PYTHONPATH": STACK}, capture_output=True, text=True, timeout=60).stdout.strip()

    units = read(MAIN, "from stackshot.core import boards; print([r[:3] for r in boards.board_units()[0] if r[0] == 'pat'])")
    check("units: install.sh is given the minute unit the check asks for", units == str([("pat", "minute", "stackshot-minute-pat.service")]), units)
    told = "from stackshot.core import config; print(repr(config.audit_builder()))"
    got = (read(home / "stackshot.toml", told), read(team.home / "stackshot.toml", told))
    wait = ("from stackshot.anchors import anchors; from stackshot.service import wait_gates as g; anchors.signins_serve_board = lambda: True\n"
            "try: g._anchor_wait_gate({}, {'wait_kind': 'anchor', 'wait_anchor': 'https://github.com/a/b/pull/1', 'project': 'projects/passport'}); print('stored')\n"
            "except Exception as e: print(e)\n")
    out = read(home / "stackshot.toml", wait)
    check("waits: a no-agent board with no anchor-hub takes no anchor wait", "would never end" in out, out)
    had = MAIN.read_text()
    MAIN.write_text(_instance._set(had, "anchor_hub", "enabled", "true"), encoding="utf-8")
    out = read(home / "stackshot.toml", wait)
    check("waits: with the instance's anchor-hub on, the anchor wait is judged as on any board", "would never end" not in out and "anchors" in out, out)
    MAIN.write_text(had, encoding="utf-8")
    out = read(team.home / "stackshot.toml", wait)
    check("waits: an agent board is judged as before", "would never end" not in out and "anchors" in out, out)
    check("notes: a no-agent board has nobody to queue a runner note for, an agent board is as before", got == ("''", "'my-engineer'"), got)

    # the board runs: the front door's entries in the main config, the minute unit `./install.sh units` writes, the server itself
    MAIN.write_text(MAIN.read_text().replace("\n[board_create]\n", f"\n{plan.edge}\n[board_create]\n"), encoding="utf-8")
    (UNITS / "stackshot-minute-pat.service").write_text(f"[Service]\nEnvironment=STACKSHOT_CONFIG={home / 'stackshot.toml'}\nExecStart=/usr/bin/env stackshot minute\n", encoding="utf-8")
    env = {**os.environ, "STACKSHOT_CONFIG": str(home / "stackshot.toml"), "PYTHONPATH": STACK}
    for line in (home / "secrets/oauth.env").read_text().splitlines():
        if line.startswith("STACKSHOT_"): env.update([line.split("=", 1)])
    log = (T / "server.log").open("w")
    proc = subprocess.Popen([sys.executable, "-m", "stackshot", "server"], cwd=STACK, env=env, stdout=log, stderr=log)
    try:
        import httpx
        for _ in range(150):
            if proc.poll() is not None: break
            with contextlib.suppress(Exception):
                if httpx.get(f"http://127.0.0.1:{port}/healthz", timeout=2).status_code == 200: break
            time.sleep(0.2)
        if proc.poll() is not None:
            raise RuntimeError("the board did not start")
        asyncio.run(through_the_door(plan, port))

        bad, notes = fail_lines(home)
        check("check: a fresh no-agent board is complete, live", bad == [], (bad, notes))
        check("check: it says what is not applicable", any(n.startswith("NOTE: no agent on this board") for n in notes), notes)
        check("check: no agent probe is listed as skipped without --live", not [n for n in fail_lines(home, False)[1] if n.startswith("SKIP") and ("heartbeat" in n or "/client/" in n)])

        text = (home / "stackshot.toml").read_text()
        (home / "stackshot.toml").write_text(re.sub(r"(?m)^agents = false", "agents = true", text), encoding="utf-8")
        bad = "\n".join(fail_lines(home)[0])
        for piece in ("[paths] fleet_names", "[audit] agent", "[audit] builder", "[audit] project", "unit: anchor-hub", "FAIL token", "FAIL inbox", "route /client/*", "heartbeat", "brain pat: not registered"):
            check(f"check: without the marker the board is asked for {piece}", piece in bad, bad)
        (home / "stackshot.toml").write_text(text, encoding="utf-8")

        (UNITS / "stackshot-minute-pat.service").unlink()
        bad = fail_lines(home)[0]
        check("check: a no-agent board still needs its minute unit", [ln for ln in bad if "unit: minute" in ln] and len(bad) == 1, bad)
        (home / "pages").rename(home / "pages.away")
        bad = "\n".join(fail_lines(home)[0])
        check("check: and its pages folder", "[paths] brain" in bad, bad)
        (home / "pages.away").rename(home / "pages")

        from stackshot.core import behind_door_members as bdm
        rec = json.loads(MEMBERS.read_text())
        key = next(k for k, v in rec.items() if PAT in v["emails"])
        rec[key]["boards"] = ["main", *rec[key]["boards"]]
        MEMBERS.write_text(json.dumps(rec), encoding="utf-8")
        menu = bdm.board_ids_of(PAT, {**tomllib.loads(MAIN.read_text()), "behind_frontdoor": {"members_file": str(MEMBERS), "board_name": "main"}})
        check("menu: another board offers the new board and not its brain", menu is not None and "pat" in [n for _, n in menu] and not [i for i, _ in menu if i.endswith("-brain")], (menu, rec[key]))
    finally:
        if proc.poll() is None:      # this child only: its own pid, never a name
            proc.terminate()
            try: proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                proc.kill(); proc.wait(timeout=10)
        log.close()
        if fails:
            print("--- server log ---\n" + (T / "server.log").read_text()[-3000:], flush=True)

    # the reads of each other board's per-agent files (the audit's name check among them), with the server stopped so nothing rewrites them
    for board in (home, team.home):
        for name in ("roles-own.json", "roster.json"):
            (board / "state" / name).unlink(missing_ok=True)
    ask = ("from stackshot.core import boards; u = []; boards.other_roles_by_board(unreadable=u); r = []\n"
           "for b in ('roles', 'roster'): r.append(sorted(n for n, _ in u if n in ('pat', 'team')) if b == 'roles' else boards.other_rosters()[1])\n"
           "print(r)")
    check("per-agent files: a no-agent board's missing roles file is not reported, an agent board's is", read(MAIN, ask) == "[['team'], False]", read(MAIN, ask))
    (team.home / "state/roster.json").write_text(json.dumps({"board": "team", "agents": {}}), encoding="utf-8")
    check("per-agent files: a no-agent board's missing roster does not leave the rosters partial", read(MAIN, ask) == "[['team'], True]", read(MAIN, ask))
    text = (home / "stackshot.toml").read_text()
    (home / "stackshot.toml").write_text(re.sub(r"(?m)^agents = false", "agents = true", text), encoding="utf-8")
    check("per-agent files: without the marker both are reported", read(MAIN, ask) == "[['pat', 'team'], False]", read(MAIN, ask))
    (home / "stackshot.toml").write_text(text, encoding="utf-8")


try:
    run()
except Exception:      # noqa: BLE001
    fails.append("raised"); traceback.print_exc()
    if (T / "server.log").exists(): print("--- server log ---\n" + (T / "server.log").read_text()[-3000:])
print(f"board_no_agent_scenario: {len(ran) - len([f for f in fails if f != 'raised'])}/{len(ran)} checks passed" + (f"; FAILED: {fails}" if fails else ""))
sys.exit(1 if fails else 0)
