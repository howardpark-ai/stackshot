"""Scenario tests for an install on the example config with no fleet tool, in two parts that each run in a process of their own (the second part was the suite sala_absent): a real server process on a free port the test picks (never 8010), a temp config made from stackshot.example.toml, a temp HOME and TMPDIR of the run's own. Nothing of the host is read or written.

Part `neutral_install`:

Scenario test: a fresh install on the example config: stackshot.example.toml
with its paths and port changed and `[instance] owner` set, plain pages (no gbrain) in a throwaway git repo, no fleet tool, auth in its local-test
mode (STACKSHOT_AUTH=off). A real server process on a random 127.0.0.1 port (never 8010) runs in the foreground of this test, in a temp HOME and
TMPDIR of the run's own; it is stopped in the `finally` and its port is free again after. Nothing of the host is read or written.

Covers: the board's main pages (/, an item, a project page, /runners, /landed, a search, the manifest), the client's reads (brief, projects) and the
MCP tool list (every tool's description and parameters, the instructions, the resources) name none of the made-up names (the owner "Alex", the made-up boxes box-a to box-d,
the made-up owner values below) and no fleet tool, and the tool text with `owner = "Alex"` is the tool text with the placeholder, "the owner", replaced; the example config
names no personal value;
a project is made on plain pages (the page file is written, a second make is a 409, not a 502); the gbrain-only tool (rename_page.py)
refuses with a message that says why; the router's timeline note and the page-debt store work on the markdown file (PlainIO: a stale revision is
refused, a path outside the checkout is refused, the same note twice is one line); the gbrain command line is a setting.

Part `sala_absent` (formerly the suite sala_absent):

Scenario test: stackshot runs with no fleet tool (an earlier release took sala's names out of the code; this shows the rest). A real
server process on a free port the test picks (never 8010), a temp config made from stackshot.example.toml, a temp state dir and a
temp HOME, and a PATH from which every directory holding a `sala` is taken out. Nothing of the host is read or written.

Covers: the example config names no fleet tool (every [fleet], [client], and [said] key that release added is empty,
and no value in the file says sala); the server comes up and answers /healthz 200; through the client, a board read (brief), an item
filed (post question), post state refusing as retired, and a recycle marked due, all work; a recycle-due call prints no fleet-tool hint
(its usage line and its refusal for a pull request no item covers); the item page and the project page give session names as plain
text, with no link, even beside a decoy fleet-tool store of links on disk (session_links is empty, so it is not read); nothing tries
to run `sala`: the whole run is done twice, once on a PATH with no sala at all and once on a PATH whose only `sala` is a tripwire
that records any call (it must record none). The server is stopped in the test's own teardown, and its port is free again after; its
TMPDIR is a folder of the run's own, so what a stopped server leaves (a router call's folder) goes with the test's, never to the system's /tmp.

    tests/run-suite neutral_install       -> exit 0 / 1"""
import json, os, pathlib, random, re, shutil, socket, subprocess, sys, tempfile, time, tomllib, urllib.error, urllib.request

SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _scratch, _instance
_made = []      # the scratch folder of the part this process runs, removed in the finally of _run_part (and by _scratch at exit, whatever ends the process)
EXAMPLE = pathlib.Path(STACK, "stackshot.example.toml").read_text(encoding="utf-8")


def _checker():
    fails = []; ran = []
    def check(name, cond, got=None):
        ran.append(name)
        if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:600]}" if got is not None else ""))
    return check, fails, ran


def seed_record(check, env, root, label):
    """Agents are read from the project record alone: the record lists what the fixture's pages list, made in the install's own environment."""
    code = "import sys; sys.path.insert(0, 'tests'); import _stored_roles; _stored_roles.backfill(sys.argv[1], brain=sys.argv[2])"
    r = subprocess.run([sys.executable, "-c", code, str(root / "store"), str(root / "brain")], capture_output=True, text=True, timeout=120, env=env, cwd=STACK)
    check(f"{label}: the project record lists the page's agents", r.returncode == 0, (r.returncode, r.stderr[-400:]))


_held: list = []      # the claims below, kept until this process ends (the kernel drops an abstract socket with its process)


def _below_ephemeral() -> int:
    """The first port of the OS's ephemeral range (32768 where the range cannot be read): the ports this test picks lie below it."""
    try: return int(pathlib.Path("/proc/sys/net/ipv4/ip_local_port_range").read_text().split()[0])
    except (OSError, ValueError, IndexError): return 32768


def free_port() -> int:
    """A port for a server this test starts in a process of its own, which binds it some time after the test chose it. A port the OS hands out for a bind to port 0 comes from the
    ephemeral range, which any other run's outgoing connection or free-port pick can take in that time ("Address already in use"). So the port comes from below that range
    (never 8010), is free now, and is claimed in a name only the kernel keeps (an abstract unix socket, held until the process ends), so a second run of this suite on the box cannot pick it."""
    top = _below_ephemeral()
    for _ in range(200):
        p = random.randrange(max(1025, top - 12000), top)
        if p == 8010: continue
        claim = socket.socket(socket.AF_UNIX)
        try: claim.bind(f"\0stackshot-test-port-{p}")
        except OSError: claim.close(); continue
        with socket.socket() as s:
            if s.connect_ex(("127.0.0.1", p)) == 0: claim.close(); continue
        _held.append(claim)
        return p
    raise RuntimeError(f"free_port: no free port below {top} found in 200 tries")

def values(o):
    if isinstance(o, dict):
        for v in o.values(): yield from values(v)
    elif isinstance(o, list):
        for v in o: yield from values(v)
    else: yield o

def edit(text, *subs):
    for pat, rep in subs:
        text, n = re.subn(pat, rep, text); assert n == 1, pat
    return text

# ================================================================ part neutral_install
def part_neutral_install():
    tmp = _scratch.mkdtemp(prefix="neutral-"); T = pathlib.Path(tmp); _made.append(tmp)
    check, fails, ran = _checker()
    OWNER = "Alex"
    # what the board must never say: the made-up names of this suite (word-bounded for the fleet tool: "salad" is no sala)
    MADE_UP_OWNER = ["Avery", "ak-orion", "averykline.example"]      # made-up owner, machine and domain
    PERSONAL = re.compile(r"box-[a-d]|" + "|".join(re.escape(x) for x in MADE_UP_OWNER))
    FLEET = re.compile(r"(?i)(?<![a-z0-9])sala(?:mander)?(?![a-z0-9])")
    def leaks(text: str, fleet: bool = True) -> list[str]:
        text = re.sub(r"data:[^\"')\s]{40,}", "data:", text)       # an inlined icon or font is bytes, not text
        text = text.replace(socket.gethostname(), "THISBOX")        # the name of the box the test runs on is the box's, not the install's
        pats = (PERSONAL, FLEET) if fleet else (PERSONAL,)
        return [text[max(0, m.start() - 40):m.end() + 40].replace("\n", " ") for p in pats for m in p.finditer(text)][:4]

    # ---- 0. the example config, as it ships
    ex = tomllib.loads(EXAMPLE)
    check("the example config: plain pages, no gbrain command, the owner a placeholder", ex["pages"]["flavor"] == "plain" and ex["gbrain"]["bin"] == "gbrain" and ex["members"][0]["name"] == "the owner", (ex["pages"], ex["gbrain"]))
    check("the example config: no value in it names the owner, its machines or a fleet tool", not [v for v in values(ex) if isinstance(v, str) and (PERSONAL.search(v) or FLEET.search(v))],
          [v for v in values(ex) if isinstance(v, str) and (PERSONAL.search(v) or FLEET.search(v))])
    check("the name check has teeth: it flags a planted box name and a planted made-up owner, machine and domain",
          bool(leaks("a box-a here", fleet=False)) and all(leaks(x, fleet=False) for x in MADE_UP_OWNER), [leaks(x, fleet=False) for x in MADE_UP_OWNER])
    check("the example config: no [project_agent] section (the key is the one gate of the form routes, no host list)", "project_agent" not in ex, ex.get("project_agent"))
    check("the example config: every machine and person setting is empty or generic",
          all(ex[s].get(k) in ("", [], {}) for s, k in (("runners", "owner"), ("runners", "boxes"), ("runners", "local_box"), ("steps", "owner_shell"), ("steps", "bash_host"), ("steps", "shell_name"), ("terminal", "fallback_project"),
                                                           ("model", "rebullet_machines"), ("model", "migration_machines"), ("model", "migration_senders"),
                                                           ("said", "injected_prefixes"), ("said", "injected_phrases"), ("pages", "template_page"), ("pages", "rules_line")))
          and ex["members"][0].get("aliases", []) == [] and ex["project_scopes"]["order"] == ["general"] and ex["project_scopes"]["default"] == "general", ex.get("project_scopes"))

    # ---- the fixture: a fresh install
    def sh(*cmd, cwd=None, env=None):
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=120, cwd=cwd, env=env)
        return r.returncode, r.stdout, r.stderr

    def build(label: str, owner: str | None, port: int) -> dict:
        """One install on a folder of its own: config, pages repo, store, fleet dir. → {root, conf, env, home}."""
        root = T / label; home = root / "home"
        for d in ("store/a", "state/anchor-hub", "secrets", "touch", "brain/projects", "home", "bin", "tmp", "fleet/a"): (root / d).mkdir(parents=True)
        toml = EXAMPLE
        for key, val in (("repo", str(root)), ("store", f"{root}/store"), ("markdown", f"{root}/board.md"), ("brain", f"{root}/brain"), ("state", f"{root}/state"),
                         ("secrets", f"{root}/secrets"), ("project_touch", f"{root}/touch"), ("fleet_names", f"{root}/session-names.tsv"), ("rules", f"{root}/RULES.md"),
                         ("claude_credentials", f"{root}/none.json"), ("timezone", "Asia/Dubai")):
            toml = edit(toml, (rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"'))
        toml = edit(toml, (r"(?m)^git = true", "git = false"), (r"(?m)^latest_lookups = true", "latest_lookups = false"), (r"(?m)^port = 8020", f"port = {port}"),
                    (r"(?m)^every_minutes = 10", "every_minutes = 1440"), (r"(?m)^panel = true", "panel = false"))   # the Runners panel never reads GitHub from this server
        if owner is not None: toml = _instance.set_person(toml, owner)
        conf = root / "stackshot.toml"; conf.write_text(toml, encoding="utf-8")
        (root / "RULES.md").write_text("# rules\n\n" + "- a rule the connector serves, long enough to count as a rulebook.\n" * 20, encoding="utf-8")
        agent = "general-alpha-main"
        (root / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "testbox", "claude": "1.0.0"}))
        (root / "fleet/a/sessions.json").write_text(json.dumps({"00000000-0000-4000-8000-000000000001": {"name": agent, "machine": "a", "url": "", "seen": "x"}}))
        (root / "store/next-id").write_text("10"); (root / "store/anchors.json").write_text("{}")
        (root / "store/a/1.json").write_text(json.dumps({"id": "1", "subject": "[work] item 1", "description": "A thing. It lives here. Done when done.", "status": "open",
                                                          "metadata": {"owner": agent, "mover": agent, "project": "projects/alpha"}}))
        (root / "brain/projects/alpha.md").write_text(f"---\ntype: project\ntitle: Alpha\ndisplay-name: general-alpha\nagents:\n  {agent}: talks to the owner\nstatus: active\n---\n\n# Alpha\n\n## Timeline\n\n- **2026-10-01** | someone — started\n", encoding="utf-8")
        env = {k: v for k, v in os.environ.items() if k not in ("STACKSHOT_URL", "BOARD_MCP_CONFIG", "CLAUDE_CODE_SESSION_ID")}
        # no gbrain and no fleet tool on the PATH: a directory holding either is taken out
        keep = [d for d in os.environ.get("PATH", "").split(os.pathsep) if d and not any(os.access(os.path.join(d, n), os.X_OK) and os.path.isfile(os.path.join(d, n)) for n in ("sala", "gbrain"))]
        env.update(PATH=os.pathsep.join(keep), HOME=str(home), TMPDIR=str(root / "tmp"), STACKSHOT_CONFIG=str(conf), STACKSHOT_AUTH="off", STACKSHOT_FLEET_DIR=str(root / "fleet"))
        # the pages repo: a plain git checkout, the way plain pages are kept
        rc, _o, err = sh("git", "init", "-q", cwd=str(root / "brain"), env=env)
        ok = rc == 0
        rc, _o, err2 = sh("git", "-c", "user.name=t", "-c", "user.email=t@example.invalid", "add", "-A", cwd=str(root / "brain"), env=env)
        rc2, _o, err3 = sh("git", "-c", "user.name=t", "-c", "user.email=t@example.invalid", "commit", "-q", "-m", "pages", cwd=str(root / "brain"), env=env)
        check(f"[{label}] setup: the pages are a git checkout with one commit", ok and rc == 0 and rc2 == 0, (err, err2, err3))
        return {"root": root, "conf": conf, "env": env, "home": home, "agent": agent}

    def py(inst: dict, code: str, timeout: int = 120):
        """A python -c in the install's environment, from the checkout. → (rc, stdout, stderr)."""
        return sh(sys.executable, "-c", code, cwd=STACK, env={**inst["env"], "PYTHONPATH": STACK})

    TOOLS = r'''
import asyncio, json, logging, sys
logging.disable(logging.WARNING)
from stackshot.web import server
tools = {t.name: {"description": t.description, "parameters": t.parameters} for t in asyncio.run(server.mcp.list_tools())}
res = {str(r.uri): [r.name, r.description] for r in asyncio.run(server.mcp.list_resources())}
print(json.dumps({"instructions": server.mcp.instructions, "tools": tools, "resources": res}, sort_keys=True, ensure_ascii=False))
'''

    # ---- 1. the MCP tool list: with the owner named, and with the placeholder
    port = free_port()
    inst = build("alex", OWNER, port)
    rc, out, err = py(inst, TOOLS)
    check("the MCP tool list renders on the neutral config (16 tools, instructions, resources)", rc == 0 and len(json.loads(out or "{}").get("tools", {})) == 16, (rc, out[:200], err[-500:]))
    text_alex = out
    check("the MCP tool list names none of the owner's names and no fleet tool", not leaks(text_alex), leaks(text_alex))
    check("the MCP tool list names the owner of the config", f"{OWNER}'s task board" in text_alex or f"{OWNER}" in text_alex, text_alex[:200])
    dflt = build("placeholder", None, free_port())
    rc, text_dflt, err = py(dflt, TOOLS)
    check("the same tool list on the placeholder owner renders", rc == 0 and text_dflt, (rc, err[-500:]))
    check("the owner's name is the only difference: the tool text with owner = Alex is the placeholder's with \"the owner\" replaced",
          text_alex.replace(OWNER, "the owner") == text_dflt or json.loads(text_alex.replace(OWNER, "the owner")) == json.loads(text_dflt),
          [(a, b) for a, b in zip(sorted(json.loads(text_alex.replace(OWNER, "the owner"))["tools"]), sorted(json.loads(text_dflt)["tools"])) if a != b])

    # ---- 2. the settings that were code defaults
    rc, out, err = py(inst, "from stackshot.core import config as c; from stackshot.projects import rename_page as r, projects as p; from stackshot.web import runners; from stackshot.model import step_commands as s; print(c.gbrain_bin(), r.G, c.page_flavor(), c.owner(), c.owner_names(), p.scopes(), p.default_scope(), s.shell_rule())")
    check("the neutral settings: gbrain on PATH, plain pages, the owner from [instance], scopes [general], no shell rule",
          rc == 0 and out.split()[:4] == ["gbrain", "gbrain", "plain", OWNER] and "['general'] general" in out and out.strip().endswith("False"), (rc, out, err[-300:]))
    rc, out, err = py(inst, "from stackshot.web import runners; runners.repos() if hasattr(runners, 'repos') else None; print(runners.DEFAULTS['owner'] == '', runners.DEFAULTS['boxes'] == [], runners.DEFAULTS['local_box'] == '')")
    check("the runners page names no owner, no box, no local box by default", rc == 0 and out.strip() == "True True True", (rc, out, err[-300:]))
    bin_toml = inst["conf"].read_text(encoding="utf-8").replace('bin = "gbrain"', 'bin = "~/tools/gbrain"', 1)
    (inst["root"] / "bin.toml").write_text(bin_toml, encoding="utf-8")
    rc, out, err = py({**inst, "env": {**inst["env"], "STACKSHOT_CONFIG": str(inst["root"] / "bin.toml")}}, "from stackshot.projects import rename_page as r; print(r.G)")
    check("[gbrain] bin is a setting: ~ is expanded to the home directory", rc == 0 and out.strip() == f"{inst['home']}/tools/gbrain", (rc, out, err[-300:]))

    # ---- 3. plain pages, with no server: the page store, the gbrain-only tools, the router's note
    PLAIN = r'''
import json, os, pathlib
from stackshot.router import page_debt as pd, router_live as rl
from stackshot.core import config as c
io = pd.page_io(); out = {"io": type(io).__name__}
body, rev = io.get("projects/alpha")
out["get"] = bool(body and rev and "# Alpha" in body)
out["stale"] = io.put("projects/alpha", body + "\nx\n", "0" * 64)[0]
out["escape_create"] = io.create("../outside", "x")[0]
out["escape_get"] = io.get("../outside")
out["create"] = io.create("projects/beta", "# Beta\n")[0]; out["again"] = io.create("projects/beta", "# Beta\n")[0]
out["put"] = io.put("projects/alpha", body + "\nedited\n", rev)[0]
out["note1"] = rl.add_timeline("projects/alpha", "2026-10-31", "the router ruled", "", "id-1")
out["note2"] = rl.add_timeline("projects/alpha", "2026-10-31", "the router ruled", "", "id-1")
out["missing"] = rl.add_timeline("projects/none", "2026-10-31", "x", "", "id-2")
page = pathlib.Path(c.path("paths", "brain"), "projects/alpha.md").read_text(encoding="utf-8")
out["lines"] = page.count("the router ruled"); out["has_timeline"] = "## Timeline" in page and "edited" in page
out["tmp_left"] = sorted(p.name for p in pathlib.Path(c.path("paths", "brain"), "projects").iterdir() if p.name.endswith(".tmp"))
print(json.dumps(out))
'''
    rc, out, err = py(inst, PLAIN)
    try: r = json.loads(out.strip().splitlines()[-1])
    except Exception: r = {}
    check("plain pages: the page store is the markdown files and reads a page with its revision", rc == 0 and r.get("io") == "PlainIO" and r.get("get") is True, (rc, out[-300:], err[-500:]))
    check("plain pages: a stale revision is refused, a path outside the checkout is refused", r.get("stale") == "refused" and r.get("escape_create") == "refused" and r.get("escape_get") == [None, None], r)
    check("plain pages: create makes a file, a second create says exists, a put with the right revision writes", r.get("create") == "ok" and r.get("again") == "exists" and r.get("put") == "ok", r)
    check("plain pages: the router's timeline note is one line on the page however often it is sent, a missing page is a message not an error", r.get("note1") == "" and r.get("note2") == "" and r.get("lines") == 1 and r.get("has_timeline") and r.get("missing"), r)
    check("plain pages: no temporary file is left in the checkout", r.get("tmp_left") == [], r)
    for name, args in (("stackshot/projects/rename_page.py", ["plan", "projects/alpha=projects/zeta"]),):
        rc, out, err = sh(sys.executable, os.path.join(STACK, name), *args, cwd=STACK, env=inst["env"])
        check(f"plain pages: {name} refuses with a message that says why, no traceback", rc == 1 and out.startswith("FAIL") and "plain" in out and "Traceback" not in err, (rc, out[:300], err[-300:]))
        check(f"plain pages: {name} prints exactly the refusal, one FAIL line and no note", len(out.strip().splitlines()) == 1 and "note:" not in out and not err.strip(), (rc, out[:400], err[-300:]))

    # ---- 4. the server
    errf = open(inst["root"] / "server.err", "w+")
    env = inst["env"]
    def cli(*args, stdin=None):
        r = subprocess.run([sys.executable, os.path.join(STACK, "stackshot/fleet/client.py"), *args], capture_output=True, text=True, timeout=120, env=env, cwd=str(inst["root"]), input=stdin)
        return r.returncode, r.stdout, r.stderr
    def get(url, timeout=10):
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{port}{url}", timeout=timeout) as r: return r.status, r.read().decode("utf-8", "replace")
        except urllib.error.HTTPError as e: return e.code, e.read().decode("utf-8", "replace")
        except Exception as e: return 0, f"{type(e).__name__}: {e}"
    r_ = subprocess.run([sys.executable, os.path.join(STACK, "stackshot/projects/pages.py"), "registry"], capture_output=True, text=True, timeout=120, env=env, cwd=str(inst["root"]))
    check("setup: the page registry is made from the markdown pages", r_.returncode == 0 and "projects/alpha" in (inst["root"] / "store/projects.json").read_text(), (r_.returncode, r_.stdout[-200:], r_.stderr[-300:]))
    seed_record(check, env, inst["root"], "setup")
    rc, out, err = cli("mint", socket.gethostname())
    check("setup: this box's client token is minted, pointing at the test's port", rc == 0 and (inst["root"] / "secrets/client.url").read_text().strip() == f"http://127.0.0.1:{port}", (rc, out, err))
    proc = subprocess.Popen([sys.executable, os.path.join(STACK, "stackshot/web/server.py")], stdout=subprocess.DEVNULL, stderr=errf, cwd=str(inst["root"]), env=env)
    try:
        st = 0; end = time.time() + 90
        while time.time() < end and proc.poll() is None:
            st, _ = get("/healthz", 2)
            if st == 200: break
            time.sleep(0.3)
        errf.flush(); errf.seek(0)
        check("the server is up on a random local port: /healthz answers 200", st == 200 and port != 8010, (st, proc.poll(), errf.read()[-800:]))
        if st == 200:
            # ---- the client
            rc, out, err = cli("get", "brief")
            check("client: get brief answers for a fresh board and names none of the owner's names", rc == 0 and out.startswith("Board: 1 open") and not leaks(out), (rc, out[:200], err[:200], leaks(out)))
            rc, out, err = cli("get", "projects", "--scope", "all")
            check("client: get projects lists the scope general", rc == 0 and "general" in out and not leaks(out), (rc, out[:300], err[:200]))
            rc, out, err = cli("help")
            check("client: the usage text names no author (it says the owner by the config's name)", not leaks(out + err, fleet=False), leaks(out + err, fleet=False))
            # ---- a project on plain pages
            rc, out, err = cli("post", "project", "--key", "projects/delta", "--scope", "general", "--title", "Delta", "--sender", "neutral-test")
            beta = inst["root"] / "brain/projects/delta.md"
            check("plain pages: post project makes the page file, the project is listed (no gbrain, no 502)", rc == 0 and beta.is_file() and "# Delta" in beta.read_text(encoding="utf-8") and "gbrain" not in out.lower(), (rc, out[:400], err[:300]))
            check("plain pages: the new page names no author and no fleet tool", beta.is_file() and not leaks(beta.read_text(encoding="utf-8")), leaks(beta.read_text(encoding="utf-8")) if beta.is_file() else "no file")
            rc, out, err = cli("post", "project", "--key", "projects/delta", "--scope", "general", "--title", "Delta", "--sender", "neutral-test")
            check("plain pages: making it again is refused as already there, not as a bad gateway", rc != 0 and "already exists" in (out + err) and "502" not in (out + err), (rc, out[:300], err[:300]))
            rc, out, err = cli("post", "project", "--key", "projects/gamma", "--scope", "work", "--title", "G", "--sender", "neutral-test")
            check("a scope the install does not have is refused with the ones it has", rc != 0 and "general" in (out + err), (rc, out[:300], err[:300]))
            # ---- an item filed and read back
            rc, out, err = cli("post", "question", "--project", "alpha", "--ask", "Decide: whether to ship it · Recommend: ship · Stakes: a day · By: no date", "--subject", "[work] Ship the thing?",
                               "--request-id", "neutral-1", "--sender", "neutral-test", stdin="Ship it now, or wait a day?\n")
            item = out.strip()
            check("client: an item is filed on the neutral board", rc == 0 and re.fullmatch(r"\S+", item) is not None, (rc, out, err))
            st, page = get(f"/items/{item}")
            check("the new item's page renders and names none of the owner's names or a fleet tool", st == 200 and not leaks(page) and OWNER in page, (st, leaks(page)))
            # ---- the main pages (a write publishes the board ~5 s later: the first render is waited for)
            end = time.time() + 60
            while time.time() < end and get("/")[0] == 503: time.sleep(0.5)
            for url in ("/", "/items/a1", "/projects/alpha", "/runners", "/landed", "/search?q=thing", "/manifest.webmanifest"):
                st, page = get(url)
                check(f"page {url}: renders (200) and names none of the owner's names or a fleet tool", st == 200 and not leaks(page), (st, leaks(page), page[:120]))
            # ---- the log
            errf.flush(); errf.seek(0); logtext = errf.read()
            check("the server's log: no traceback, no gbrain, no fleet tool, no author", "Traceback" not in logtext and "gbrain" not in logtext.lower() and not leaks(logtext), (logtext[-600:], leaks(logtext)))
            check("the server is still the same process, still serving", proc.poll() is None and get("/healthz", 5)[0] == 200)
    finally:
        proc.terminate()
        try: proc.wait(15)
        except subprocess.TimeoutExpired: proc.kill(); proc.wait(10)
        errf.close()
    time.sleep(0.2)
    with socket.socket() as s:
        free = s.connect_ex(("127.0.0.1", port)) != 0
    check("teardown: the server has exited and its port is free", proc.poll() is not None and free, (proc.poll(), free))
    return ran, fails


# ================================================================ part sala_absent
def part_sala_absent():
    tmp = _scratch.mkdtemp(prefix="salaabsent-"); T = pathlib.Path(tmp); _made.append(tmp)
    check, fails, ran = _checker()
    # ---- 0. the example config names no fleet tool
    ex = tomllib.loads(EXAMPLE)
    KEYS = (("fleet", "tool_name"), ("fleet", "recycle_when_idle"), ("fleet", "operator_session"), ("client", "session_view"), ("client", "session_links"),
            ("client", "lanes_file"), ("client", "limit_file"), ("client", "recycle_env_prefix"), ("said", "injected_marker"))
    check("the example config: every fleet-tool key is empty", all(ex[s][k] in ("", []) for s, k in KEYS), {f"{s}.{k}": ex[s][k] for s, k in KEYS if ex[s][k] not in ("", [])})
    check("the example config: no value in it says sala", not [v for v in values(ex) if "sala" in str(v).lower()], [v for v in values(ex) if "sala" in str(v).lower()])

    # ---- the PATH: every directory holding a sala is taken out
    def has_sala(d): return os.access(os.path.join(d, "sala"), os.X_OK) and os.path.isfile(os.path.join(d, "sala"))
    CLEAN_PATH = os.pathsep.join(d for d in os.environ.get("PATH", "").split(os.pathsep) if d and not has_sala(d))
    check("the test's PATH has no sala", shutil.which("sala", path=CLEAN_PATH) is None, shutil.which("sala", path=CLEAN_PATH))


    def run_pass(label: str, tripwire: bool) -> None:
        """One whole run on a fixture of its own. tripwire: a `sala` that records its calls is the only one on the PATH."""
        root = T / label; port = free_port(); home = root / "home"
        for d in ("store/a", "fleet/a", "state/anchor-hub", "secrets", "touch", "brain/projects", "home", "decoy/a", "bin", "tmp"): (root / d).mkdir(parents=True)
        log = root / "sala-calls.log"
        path = CLEAN_PATH
        if tripwire:
            w = root / "bin/sala"; w.write_text(f"#!/bin/sh\necho \"$0 $*\" >> '{log}'\nexit 0\n"); w.chmod(0o755)
            path = f"{root / 'bin'}{os.pathsep}{CLEAN_PATH}"
            check(f"[{label}] the only sala on the PATH is the tripwire", shutil.which("sala", path=path) == str(w), shutil.which("sala", path=path))
        else:
            check(f"[{label}] no sala on the PATH", shutil.which("sala", path=path) is None)
        toml = EXAMPLE
        for key, val in (("repo", str(root)), ("store", f"{root}/store"), ("markdown", f"{root}/board.md"), ("brain", f"{root}/brain"), ("state", f"{root}/state"),
                         ("secrets", f"{root}/secrets"), ("project_touch", f"{root}/touch"), ("fleet_names", f"{root}/session-names.tsv"), ("rules", f"{root}/RULES.md"),
                         ("claude_credentials", f"{root}/none.json"), ("timezone", "Asia/Dubai")):
            toml = edit(toml, (rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"'))
        toml = edit(toml, (r"(?m)^prefixes = .*$", 'prefixes = ["[work] ", "[home] "]'), (r"(?m)^git = true", "git = false"), (r"(?m)^latest_lookups = true", "latest_lookups = false"),
                    (r"(?m)^port = 8020", f"port = {port}"), (r"(?m)^every_minutes = 10", "every_minutes = 1440"), (r"(?m)^panel = true", "panel = false"))   # the Runners panel never reads GitHub from this server. Only the paths and the port: the fleet and client keys stay as the example has them
        conf = root / "stackshot.toml"; conf.write_text(toml, encoding="utf-8")
        cfg = tomllib.loads(toml)
        check(f"[{label}] the config under test: fleet and client keys empty, port {port}", all(cfg[s][k] in ("", []) for s, k in KEYS) and cfg["server"]["port"] == port and port != 8010)
        (root / "RULES.md").write_text("# rules\n\n" + "- a rule the connector serves, long enough to count as a rulebook.\n" * 20, encoding="utf-8")
        OWNER = "home-sparrow-main"; UUID = "00000000-0000-4000-8000-000000000001"
        (root / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "testbox", "claude": "1.0.0"}))
        (root / "fleet/a/sessions.json").write_text(json.dumps({UUID: {"name": OWNER, "machine": "a", "url": "", "seen": "x"}}))
        # a fleet tool's store of links on disk, which an instance with session_links = "" must not read
        (root / "decoy/a/sessions.json").write_text(json.dumps({UUID: {"name": OWNER, "machine": "a", "url": f"https://fleet-tool.invalid/#s={OWNER}", "seen": "x"}}))
        (root / "store/next-id").write_text("10"); (root / "store/anchors.json").write_text("{}")
        (root / "store/a/1.json").write_text(json.dumps({"id": "1", "subject": "[home] item 1", "description": "A thing. It lives here. Done when done.", "status": "open",
                                                          "metadata": {"owner": OWNER, "mover": OWNER, "project": "projects/alpha"}}))
        (root / "brain/projects/alpha.md").write_text("---\ntype: project\ntitle: Alpha\ndisplay-name: home-sparrow\nagents:\n  home-sparrow-main: talks to Oliver\nstatus: active\n---\n\n# Alpha\n", encoding="utf-8")
        # TMPDIR is the run's own folder, never dropped: with none, the server's router call made its stackshot-router-* folder in the system /tmp, and the
        # teardown's terminate during a call left it there (box-c, a measured run on a main commit)
        env = {k: v for k, v in os.environ.items() if k not in ("STACKSHOT_URL", "BOARD_MCP_CONFIG", "CLAUDE_CODE_SESSION_ID")}
        env.update(PATH=path, HOME=str(home), TMPDIR=str(root / "tmp"), STACKSHOT_CONFIG=str(conf), STACKSHOT_AUTH="off", STACKSHOT_FLEET_DIR=str(root / "fleet"))
        errf = open(root / "server.err", "w+")
        def cli(*args, stdin=None):
            r = subprocess.run([sys.executable, os.path.join(STACK, "stackshot/fleet/client.py"), *args], capture_output=True, text=True, timeout=120, env=env, cwd=str(root), input=stdin)
            return r.returncode, r.stdout, r.stderr
        def get(url, timeout=10):
            try:
                with urllib.request.urlopen(f"http://127.0.0.1:{port}{url}", timeout=timeout) as r: return r.status, r.read().decode("utf-8", "replace")
            except urllib.error.HTTPError as e: return e.code, e.read().decode("utf-8", "replace")
            except Exception as e: return 0, f"{type(e).__name__}: {e}"
        # the page registry the server reads, made the way the pane gate makes it (pages.py registry, on this config); the client's token, minted for this box
        r = subprocess.run([sys.executable, os.path.join(STACK, "stackshot/projects/pages.py"), "registry"], capture_output=True, text=True, timeout=120, env=env, cwd=str(root))
        check(f"[{label}] setup: the page registry is made", r.returncode == 0 and "projects/alpha" in (root / "store/projects.json").read_text(), (r.returncode, r.stdout[-200:], r.stderr[-300:]))
        seed_record(check, env, root, f"[{label}] setup")
        rc, out, err = cli("mint", socket.gethostname())
        check(f"[{label}] setup: this box's client token is minted, pointing at the test's port", rc == 0 and (root / "secrets/client.url").read_text().strip() == f"http://127.0.0.1:{port}", (rc, out, err, (root / "secrets/client.url").read_text()))
        proc = subprocess.Popen([sys.executable, os.path.join(STACK, "stackshot/web/server.py")], stdout=subprocess.DEVNULL, stderr=errf, cwd=str(root), env=env)
        try:
            # ---- 1. up
            st = 0; end = time.time() + 90
            while time.time() < end and proc.poll() is None:
                st, _ = get("/healthz", 2)
                if st == 200: break
                time.sleep(0.3)
            errf.flush(); errf.seek(0)
            check(f"[{label}] the server is up: /healthz answers 200", st == 200, (st, proc.poll(), errf.read()[-800:]))
            if st != 200: return
            if os.path.isdir("/proc"):   # its temporary folders (the router's call runs in one) go with the run's folder, never to the system's /tmp
                try: senv = dict(x.split("=", 1) for x in pathlib.Path(f"/proc/{proc.pid}/environ").read_bytes().decode("utf-8", "replace").split("\0") if "=" in x)
                except OSError: senv = {}
                check(f"[{label}] the server's TMPDIR is the run's own folder", senv.get("TMPDIR") == str(root / "tmp"), senv.get("TMPDIR"))
            # ---- 2. the client: a board read, an item filed and updated
            rc, out, err = cli("get", "brief")
            check(f"[{label}] client: a board read (brief) answers", rc == 0 and out.startswith("Board: 1 open"), (rc, out[:200], err[:200]))
            rc, out, err = cli("post", "question", "--project", "alpha", "--ask", "Decide: whether to ship it · Recommend: ship · Stakes: a day · By: no date", "--subject", "[home] Ship the thing?",
                               "--request-id", f"{label}-1", "--sender", "absent-test", stdin="Ship it now, or wait a day?\n")
            item = out.strip()
            check(f"[{label}] client: an item is filed (post question prints its id)", rc == 0 and re.fullmatch(r"\S+", item) is not None, (rc, out, err))
            rc, out, err = cli("get", "brief")
            check(f"[{label}] client: the board now holds two open items", rc == 0 and out.startswith("Board: 2 open"), (rc, out[:200], err[:200]))
            rc, out, err = cli("post", "state", "--item", item, "--state", "your-step", "--step", "run the thing", "--sender", "absent-test")
            check(f"[{label}] client: post state is retired: it exits 1 and names what to pass through update instead, without a fleet tool", rc == 1 and "retired" in err and "mover=" in err and "sala" not in (out + err).lower(), (rc, out[:300], err[:300]))
            rc, out, err = cli("get", "items", OWNER)
            check(f"[{label}] client: the owner's items read back, the new one among them", rc == 0 and item in out, (rc, out[:500], err[:200]))
            # ---- 3. recycle-due prints no fleet-tool hint
            rc, out, err = cli("recycle-due")
            check(f"[{label}] recycle-due with no argument: its usage line, no fleet-tool hint", rc == 1 and out.startswith("usage: client.py recycle-due --item <id> | --pr <PR url>")
                  and "with no item to flag" not in out and "sala" not in (out + err).lower(), (rc, out, err))
            rc, out, err = cli("recycle-due", "--pr", "https://github.com/example/none/pull/1")
            check(f"[{label}] recycle-due for a pull request no item covers: refused, 'next recycle', no fleet command named", rc == 1 and "next recycle" in out
                  and "sala" not in (out + err).lower() and "--when-idle" not in out, (rc, out, err))
            rc, out, err = cli("recycle-due", "--item", item)
            check(f"[{label}] recycle-due --item marks the item: it waits for a recycle, no fleet tool named", rc == 0 and "now waits for a recycle" in out and "sala" not in (out + err).lower(), (rc, out, err))
            # ---- 4. a page render names no session and links to no fleet tool
            st, page = get(f"/items/{item}")
            check(f"[{label}] the item page renders and names no session (a member reads none)", st == 200 and OWNER not in re.sub(r"<(script|style)\b.*?</\1>", "", page, flags=re.S) and UUID not in page, (st, [m.group(0) for m in re.finditer(r".{60}(?:%s|%s).{40}" % (OWNER, UUID), page)][:4]))
            check(f"[{label}] the item page: no link to a fleet tool, no sala, no decoy link", "fleet-tool.invalid" not in page and "sala" not in page.replace(socket.gethostname(), "").lower(), [m.group(0) for m in re.finditer(r".{30}sala.{30}", page, re.I)][:3])   # the item names the host it was filed on, whose own name is not a fleet tool's
            st, page = get("/projects/alpha")
            page = page.replace("SalaAttach", "")        # the attach module the project page inlines names its own script object SalaAttach; that is not a fleet tool
            check(f"[{label}] the project page renders; its session names carry no link", st == 200 and OWNER in page and not re.search(rf'<a [^>]*>\s*{re.escape(OWNER)}', page)
                  and "fleet-tool.invalid" not in page and "sala" not in page.lower(), (st, [m.group(0) for m in re.finditer(r".{30}sala.{30}", page, re.I)][:3]))
            # ---- 5. nothing tried to run sala
            errf.flush(); errf.seek(0); logtext = errf.read()
            check(f"[{label}] the server's log: no sala, no traceback", "sala" not in logtext.lower() and "Traceback" not in logtext, logtext[-800:])
            check(f"[{label}] nothing ran sala" + (": the tripwire has no record of a call" if tripwire else ""), not log.exists() or log.read_text() == "", log.read_text() if log.exists() else "")
            check(f"[{label}] the server is still the same process, still serving", proc.poll() is None and get("/healthz", 5)[0] == 200)
        finally:
            proc.terminate()
            try: proc.wait(15)
            except subprocess.TimeoutExpired: proc.kill(); proc.wait(10)
            errf.close()
        time.sleep(0.2)
        with socket.socket() as s:
            free = s.connect_ex(("127.0.0.1", port)) != 0
        check(f"[{label}] teardown: the server has exited and its port is free", proc.poll() is not None and free, (proc.poll(), free))

    run_pass("nosala", tripwire=False)
    run_pass("tripwire", tripwire=True)
    return ran, fails

PARTS = {"neutral_install": (part_neutral_install, "neutral-install"), "sala_absent": (part_sala_absent, "sala-absent")}


def _run_part(name):
    fn, label = PARTS[name]; code = 1
    try:
        ran, fails = fn()
        print(("ok" if not fails else "FAILED") + f": {label} scenario, {len(ran)} checks" + (f", {len(fails)} failed" if fails else "")); sys.stdout.flush()
        code = 1 if fails else 0
    finally:      # the folder goes whatever happened (a failing check, an exception); _scratch removes it at exit as well
        for d in _made: shutil.rmtree(d, ignore_errors=True)
    os._exit(code)      # as the suites always ended: nothing a thread of the part left behind holds the process


def _run_all():
    total = 0; failed = []
    for name in PARTS:
        r = subprocess.run([sys.executable, os.path.abspath(__file__), "--part", name], capture_output=True, text=True, timeout=1500)
        sys.stdout.write(r.stdout); sys.stdout.flush(); sys.stderr.write(r.stderr); sys.stderr.flush()
        m = re.search(r"^(ok|FAILED): .*? scenario, (\d+) checks", r.stdout, re.M)
        if m: total += int(m.group(2))
        if r.returncode != 0 or not m or m.group(1) != "ok":
            failed.append(name); print(f"FAIL part {name}: exit {r.returncode}, summary {m.group(0) if m else 'missing'}" + (f"\n{r.stderr[-600:]}" if not m else ""))
    print(("ok" if not failed else "FAILED") + f": neutral-install scenario, {total} checks in {len(PARTS)} parts" + (f", failed: {', '.join(failed)}" if failed else ""))
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    if sys.argv[1:2] == ["--part"]: _run_part(sys.argv[2])
    else: _run_all()
