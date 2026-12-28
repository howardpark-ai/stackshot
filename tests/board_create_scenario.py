"""Scenario test for `stackshot board-create` (stackshot/core/board_create.py, cli.py cmd_board_create; docs/front-door.md, *Creating a board*). Offline and hermetic: fixture
files in a scratch folder, example.com addresses, a stand-in for the database server and, where PostgreSQL can be started, a throwaway server on a unix socket in the scratch folder.

Covers:
  * the name: the floor rule, and what board_names.validate says when that module is there;
  * the plan: every line, `new` on an empty tree, nothing written by planning, the text for the front door's config, an unset server marked `unknown`;
  * a run: the folder's files and modes, the id and the login named from it, the database made once with the board's name as its comment, the config parses and carries
    the board's port, name and members, the data repository has its first commit, the members land in the members file as invite entries;
  * a repeat changes nothing (every file, the members file and the server's calls are the same) and its plan says there is nothing to do; a new member is added alone;
  * a runnable board: the unit's ExecStart is the main unit's (uv run --locked --extra server), oauth.env and frontdoor.token are made once (0600, one token, none printed,
    none overwritten), and `frontdoor-token --board` copies a board-create board's token;
  * refusals: another port for an existing board, a held login without its password file, a server not set or not reached (nothing is made), a members file that is
    not there;
  * a failing database step and a failing file step leave nothing behind (no folder, no login, no members), and a second run then succeeds;
  * a personal board: its brain entry is marked `personal = true` with one member, a front door built from the printed entries refuses another member's read, and a brain
    that is not the one person's (listed for another member, or already served by the door) is refused;
  * the command through the CLI: the dry run writes nothing, `--yes` makes the board, the exit codes, and that no program that sends mail is touched;
  * PsqlServer against a real throwaway server when one can be started: state, create twice, the comment, connection rights, drop, and that an error never holds the password.

    tests/run-suite board_create         -> exit 0 / 1"""
import contextlib, hashlib, io, json, os, pathlib, re, shutil, socket, stat, subprocess, sys, time, tomllib, traceback

SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
sys.path.insert(0, SCR); sys.path.insert(0, STACK)
import _scratch, _instance

tmp = _scratch.mkdtemp(prefix="boardcreate-"); T = pathlib.Path(tmp)
for k in ("STACKSHOT_FLEET_DIR", "STACKSHOT_URL", "STACKSHOT_AUTH", "BOARD_MCP_AUTH"): os.environ.pop(k, None)
HOME = T / "home"; HOME.mkdir()
os.environ["HOME"] = str(HOME)
for k in ("GIT_CONFIG_GLOBAL", "GIT_CONFIG_SYSTEM"): os.environ[k] = os.devnull


def owner_toml(extra=""):
    toml = _instance.apply(_instance.base_toml())
    for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"), ("fleet_names", f"{tmp}/names.tsv"),
                     ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"), ("session_links", f"{tmp}/sala"), ("project_touch", f"{tmp}/touch"), ("timezone", "Asia/Dubai")):
        toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
    return toml + extra


MEMBERS = T / "members.json"
BOARDS = T / "boards"
OWNER_CFG = T / "owner.toml"
OWNER_CFG.write_text(owner_toml(f'\n[frontdoor]\nidentity_secret_file = "{T}/identity.key"\nmembers_file = "{MEMBERS}"\n'
                                f'[board_create]\nboards_dir = "{BOARDS}"\ngbrain_program = "{sys.executable}"\n'), encoding="utf-8")
os.environ["STACKSHOT_CONFIG"] = str(OWNER_CFG)


def reset_members():
    MEMBERS.write_text(json.dumps({"zed": {"boards": ["main"], "emails": ["zed@example.com"]}}), encoding="utf-8"); MEMBERS.chmod(0o640)


reset_members()

from stackshot.core import board_create as bc, invites
from stackshot import cli

fails, ran = [], []


def check(name, cond, got=None):
    ran.append(name)
    if not cond:
        fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:300]} ... {str(got)[-700:]}" if got is not None else ""), flush=True)


def raised(fn, *a, **kw):
    try:
        fn(*a, **kw)
    except Exception as e:      # noqa: BLE001
        return e
    return None


class Fake:
    """A stand-in BrainServer: logins and databases in a dict, every call kept, one step made to fail on request."""

    def __init__(self):
        self.roles, self.dbs, self.calls, self.fail_on, self.extras = {}, {}, [], None, {}

    def _maybe(self, op):
        self.calls.append(op)
        if self.fail_on == op:
            raise bc.BrainServerError(f"the stand-in refused {op}")

    def state(self, login, database):
        self._maybe("state")
        return login in self.roles, database in self.dbs

    def create(self, login, database, comment, password):
        self._maybe("create")
        self.roles.setdefault(login, password)
        self.dbs[database] = {"owner": login, "comment": comment, "public_connect": False}

    def drop(self, login, database):
        self._maybe("drop")
        self.dbs.pop(database, None); self.roles.pop(login, None)

    def address(self, login, database):
        return f"postgresql://{login}@127.0.0.1:5999/{database}"

    def admin_address(self, database):
        self._maybe("admin_address")
        return f"postgresql://admin:{'A' * 20}@127.0.0.1:5999/{database}"

    sock_env = None      # set to a dict to stand in for a socket server: what `env` / `admin_env` give

    def env(self, login, password=""):
        return {**self.sock_env, "PGUSER": login, "PGPASSWORD": password} if self.sock_env else {}

    def admin_env(self):
        return {**self.sock_env, "PGUSER": "admin", "PGPASSWORD": "A" * 20} if self.sock_env else {}

    def prepare(self, database):
        self._maybe("prepare")
        self.extras[database, "vector"] = True

    def hand_over(self, login, database):
        self._maybe("hand_over")
        self.extras[database, "handed_to"] = login


class FakeMinter:
    """A stand-in TokenMinter: a different token per call, every call kept (the database address it was given too), one failure on request."""

    def __init__(self):
        self.calls, self.fail, self.envs = [], None, []

    def mint(self, name, url, gbrain_home, env=None):
        self.calls.append((name, url, gbrain_home))
        self.envs.append(env)
        if self.fail:
            raise bc.CreateError(self.fail)
        return "gbrain_" + f"{len(self.calls):02d}" + "t" * 30


MINT = FakeMinter()
SERVER = bc.ServerSettings(host="127.0.0.1", port=5999, admin_user="admin")


def settings(server=SERVER):
    return bc.Settings(boards_dir=str(BOARDS), members_file=str(MEMBERS), server=server, gbrain_program="/opt/fake/gbrain")


def render(plan, req):
    return cli.board_files(plan, req, tomllib.loads(OWNER_CFG.read_text()), str(MEMBERS))


def tree(root):
    """Every path under root with its mode and content hash: what a repeat must leave as it is."""
    out = {}
    for p in sorted(pathlib.Path(root).rglob("*")):
        if ".git" in p.parts and p.name not in ("HEAD",) and p.is_dir():
            continue
        out[str(p.relative_to(root))] = (stat.S_IMODE(p.stat().st_mode), hashlib.sha256(p.read_bytes()).hexdigest() if p.is_file() else "dir", p.stat().st_mtime_ns if p.is_file() else 0)
    return out


def make(name="lab", members=("alice@example.com", "bob@example.com"), port=8051, fake=None, st=None, ident=lambda: "a" * 32, sink=None, minter=None, brain_port=0):
    st = st or settings()
    minter = minter or MINT
    req = bc.Request(name, tuple(members), port, "", brain_port)
    plan = bc.make_plan(st, req, fake, ident, minter)
    lines = []
    bc.apply(plan, st, req, fake, lambda p: render(p, req), pathlib.Path(STACK), sink if sink is not None else lines.append, minter)
    return plan


def plan_text(fake, name="lab", port=8051):
    return bc.render_plan(bc.make_plan(settings(), bc.Request(name, ("alice@example.com",), port), fake, minter=MINT))


def states(plan):
    return {ln.what: ln.state for ln in plan.lines}


def part_name():
    for good in ("lab", "ab", "a-1", "x" * 32):
        check(f"name: {good!r} is taken", bc.check_name(good) == good)
    for bad in ("", "a", "x" * 33, "Lab", "1lab", "-lab", "lab_x", "la b", "lab/..", "../x", "lab\n"):
        check(f"name: {bad!r} is refused", isinstance(raised(bc.check_name, bad), bc.CreateError))
    for reserved in ("items", "canvas", "Canvas", "admin", "api"):
        e = raised(bc.check_name, reserved)
        check(f"name: reserved {reserved!r} is refused with board_names' reason", isinstance(e, bc.CreateError) and "reserved" in str(e), e)
    for owner in ("howard", "howardpark"):
        e = raised(bc.check_name, owner)
        check(f"name: the owner's {owner!r} is refused as reserved for the first board", isinstance(e, bc.CreateError) and "reserved for the first board" in str(e), e)
    for name in ("second-brain", "lab-brain"):
        e = raised(bc.check_name, name)
        check(f"name: {name!r} is refused as the brain access ending", isinstance(e, bc.CreateError) and "brain access" in str(e), e)
    ba = bc.board_addresses
    roster = ba.Roster(("main", "lab", "old-brain"))
    r = roster.refusal("second-brain", "lab")
    check("name: a board cannot be renamed to a name ending -brain", r is not None and "brain access" in r[0], r)
    check("name: a board that already has such an id keeps it", roster.refusal("old-brain", "old-brain") is None, roster.refusal("old-brain", "old-brain"))
    check("name: the default name of a member who would end -brain is not one that does", ba.default_for("Second Brain", roster) == "second-brain-2", ba.default_for("Second Brain", roster))
    for name in ("lab", "main", "brain", "howard-2"):
        check(f"name: {name!r} passes board_names.valid", bc.board_names.valid(name) is None and bc.check_name(name) == name)


def part_plan():
    shutil.rmtree(BOARDS, ignore_errors=True); reset_members()
    fake = Fake()
    st = settings()
    req = bc.Request("lab", ("alice@example.com", "bob@example.com"), 8051)
    def tree(): return sorted(str(p) for p in T.rglob("*"))
    before = tree()
    plan = bc.make_plan(st, req, fake, lambda: "b" * 32, MINT)
    check("plan: planning writes nothing", before == tree() and not BOARDS.exists())
    check("plan: the login and database are brain_ plus the id", plan.login == "brain_" + "b" * 32 and plan.board_id == "b" * 32, plan.login)
    s = states(plan)
    check("plan: everything is new on an empty tree", all(s[k] == "new" for k in ("board id", "config", "data repository", "process", "secret", "brain process", "brain secret", "brain token", "brain database", "members")), s)
    check("plan: the web address is a stub line that is the board's name, one value: no address key in the entry", s["address"] == "stub" and plan.web_address == plan.name
          and "address" not in tomllib.loads(plan.edge)["frontdoor"]["backends"][0] and "address" not in tomllib.loads(plan.edge)["frontdoor"]["backends"][1], (s, plan.web_address))
    check("plan: the later stages are stubs", s["front door entry"] == s["front door brain entry"] == s["spend cap"] == "stub", s)
    text = bc.render_plan(plan)
    check("plan: the text names the login, the unit and the entry", plan.login in text and "stackshot-board-lab.service" in text and "[[frontdoor.backends]]" in text, text)
    check("plan: the text says the unit is not installed", "not installed, enabled or started" in text)
    entry = tomllib.loads(plan.edge)["frontdoor"]["backends"][0]
    check("plan: the front door entry parses", entry["name"] == "lab" and entry["kind"] == "board" and entry["url"] == "http://127.0.0.1:8051/mcp"
          and entry["health_url"] == "http://127.0.0.1:8051/healthz" and entry["token_file"].endswith("/secrets/frontdoor.token"), entry)
    check("plan: no server is asked to make anything", fake.calls and set(fake.calls) == {"state"}, fake.calls)
    check("plan: planning mints no token", not MINT.calls, MINT.calls)
    backends = tomllib.loads(plan.edge)["frontdoor"]["backends"]
    brain = backends[1]
    check("plan: the front door text has the brain backend, named for the board, on the brain's port, with the token file",
          len(backends) == 2 and brain["name"] == "lab-brain" and brain["kind"] == "brain" and brain["url"] == "http://127.0.0.1:8052/mcp"
          and brain["board"] == "lab" and brain["health_url"] == "http://127.0.0.1:8052/health" and brain["token_file"].endswith("/lab/secrets/brain.token"), backends)
    check("plan: the brain unit line names the loopback port and says it is not started", "127.0.0.1:8052" in text and "stackshot-brain-lab.service" in text and "never printed" in text, text)
    check("plan: --brain-port is taken", "http://127.0.0.1:8099/mcp" in bc.make_plan(st, bc.Request("lab", ("a@example.com",), 8051, "", 8099), fake, lambda: "b" * 32, MINT).edge)
    nogb = bc.make_plan(st, req, fake, lambda: "b" * 32, None)
    check("plan: no gbrain program makes the token unknown, and the plan is not done", states(nogb)["brain token"] == "unknown" and "gbrain_program" in bc.render_plan(nogb) and not nogb.done)
    for bad, word in ((8051, "own port"), (70000, "not a TCP port")):
        e = raised(bc.make_plan, st, bc.Request("lab", ("a@example.com",), 8051, "", bad), fake)
        check(f"plan: brain port {bad} is refused", isinstance(e, bc.CreateError) and word in str(e), e)
    none = bc.make_plan(settings(bc.ServerSettings()), req, None, lambda: "b" * 32)
    check("plan: a server that is not set is unknown, not done", states(none)["brain database"] == "unknown" and not none.server_reached and not none.done)
    down = Fake(); down.fail_on = "state"
    d = bc.make_plan(st, req, down, lambda: "b" * 32)
    check("plan: a server that is not reached is unknown and says why", states(d)["brain database"] == "unknown" and "stand-in refused state" in bc.render_plan(d))
    check("plan: a port out of range is refused", isinstance(raised(bc.make_plan, st, bc.Request("lab", ("a@example.com",), 70000), fake), bc.CreateError))
    check("plan: a members file that is not there is unknown", states(bc.make_plan(bc.Settings(str(BOARDS), str(T / "none.json"), SERVER), req, fake))["members"] == "unknown")


def part_run():
    shutil.rmtree(BOARDS, ignore_errors=True); reset_members()
    fake = Fake()
    out = []
    plan = make(fake=fake, sink=out.append)
    home = BOARDS / "lab"
    login = "brain_" + "a" * 32
    check("run: the board's files are there", all((home / f).exists() for f in ("board.id", "stackshot.toml", "secrets/brain-db.password", "data/RULES.md", "data/.git", "stackshot-board-lab.service")),
          sorted(str(p.relative_to(home)) for p in home.rglob("*")))
    check("run: the id file holds the id", (home / "board.id").read_text().strip() == "a" * 32)
    check("run: the secrets are private", stat.S_IMODE((home / "secrets").stat().st_mode) == 0o700 and stat.S_IMODE((home / "secrets/brain-db.password").stat().st_mode) == 0o600
          and stat.S_IMODE(home.stat().st_mode) == 0o700)
    pw = (home / "secrets/brain-db.password").read_text().strip()
    check("run: the password is 32 hex digits and is the login's", re.fullmatch(r"[0-9a-f]{32}", pw) and fake.roles.get(login) == pw)
    check("run: one login and one database, the name as the comment, rights taken from the rest", list(fake.roles) == [login] and fake.dbs == {login: {"owner": login, "comment": "lab", "public_connect": False}}, fake.dbs)
    check("run: no output holds the password", pw not in "\n".join(out))
    cfg = tomllib.loads((home / "stackshot.toml").read_text())
    check("run: the config carries the port, the paths and the members", cfg["server"]["port"] == 8051 and cfg["paths"]["repo"] == str(home / "data") and cfg["paths"]["secrets"] == str(home / "secrets")
          and "allowed_emails" not in cfg["auth"] and "owner" not in cfg["instance"] and "owner_aliases" not in cfg["instance"] and "members" not in cfg, cfg.get("server"))
    check("run: the board has no Machines panel package row (the example's row reads this server's own programs onto the new members' pages)",
          not cfg.get("machines_panel", {}).get("packages"), cfg.get("machines_panel"))
    check("run: the board asks for its own sign-in, its pages are not served to whoever reaches them", cfg["auth"]["ui_open"] is False, cfg.get("auth"))
    check("run: the board writes its items <board name>#N (its issues letter is the [ids] letter, no GitHub mirror)", cfg["github"]["issues_letter"] == cfg["ids"]["letter"] == "s" and cfg["github"]["sync"] is False and cfg["github"]["issue_ids"] is False, cfg.get("github"))
    check("run: it is behind the front door as this board", cfg["behind_frontdoor"]["board_name"] == "lab" and cfg["behind_frontdoor"]["members_file"] == str(MEMBERS)
          and cfg["behind_frontdoor"]["identity_secret_file"] == f"{T}/identity.key" and cfg["invites"]["admins"] == ["alice@example.com"], cfg.get("behind_frontdoor"))
    check("run: the board's config names its own brain, the one name the members file lists that is no board", cfg["behind_frontdoor"]["brains"] == ["lab-brain"], cfg.get("behind_frontdoor"))
    own = tomllib.loads(OWNER_CFG.read_text()); own["frontdoor"]["backends"] = [{"name": "team-brain", "kind": "brain", "url": "http://127.0.0.1:8099/mcp", "token_file": f"{T}/tb", "board": "main"}]
    text, _rules = cli.board_files(plan, bc.Request("lab", ("alice@example.com",), 8051, "", 0), own, str(MEMBERS))
    check("run: the front door's other brains are named too, from its one backend list", tomllib.loads(text)["behind_frontdoor"]["brains"] == ["lab-brain", "team-brain"], text[-900:])
    check("run: the brain's address has no password and the cap is unset", cfg["brain_db"]["url"] == fake.address(login, login) and pw not in (home / "stackshot.toml").read_text()
          and "spend_cap_usd_per_day" not in cfg["brain_db"] and "# spend_cap_usd_per_day" in (home / "stackshot.toml").read_text(), cfg["brain_db"])
    from stackshot.core import config as _config
    from stackshot.tools import board_check as chk
    check("run: the config gives the board its address, /<name>: without it a signed-in member gets 404 on its pages", cfg.get("web") == {"path_prefix": "lab"} and _config.path_prefix(_config.read(home / "stackshot.toml")) == "/lab", cfg.get("web"))
    bare = bc.Request("lab", ("alice@example.com",), 8051, "", 0, "personal", no_agent=True)
    got = tomllib.loads(cli.board_files(plan, bare, tomllib.loads(OWNER_CFG.read_text()), str(MEMBERS))[0])
    check("run: a --no-agent board's config gives it its address too", got["board"]["agents"] is False and got.get("web") == {"path_prefix": "lab"}, got.get("web"))
    def address_lines():
        return [ln for ln in chk.check(home / "stackshot.toml", False, T / "no-units", main_config=T / "no-main.toml")[0] if "path_prefix" in ln]
    check("run: board check has nothing to say of a new board's address", address_lines() == [], address_lines())
    made = (home / "stackshot.toml").read_text()
    (home / "stackshot.toml").write_text(re.sub(r'(?m)^path_prefix = .*\n', "", made))
    lines = address_lines()
    check("run: board check fails a board behind the front door with no address: its pages under /<name> answer 404", len(lines) == 1 and lines[0].startswith("FAIL [web] path_prefix:") and "/lab/" in lines[0] and "404" in lines[0], lines)
    stored = MEMBERS.parent / "board-addresses.json"
    stored.write_text(json.dumps({"lab": "lab"}))
    check("run: board check passes a board whose address is stored beside the members file, with no [web] path_prefix", address_lines() == [], address_lines())
    stored.unlink()
    check("run: board check asks the first board, the instance config's own, for no address: it is served at the root", not any("path_prefix" in ln for ln in chk.check(home / "stackshot.toml", False, T / "no-units", main_config=home / "stackshot.toml")[0]))
    (home / "stackshot.toml").write_text(made)
    git = subprocess.run(["git", "-C", str(home / "data"), "log", "--format=%s"], capture_output=True, text=True)
    check("run: the data repository has its first commit", git.stdout.strip() == "stackshot board-create", git)
    unit = (home / "stackshot-board-lab.service").read_text()
    sec = home / "secrets"
    tok = (sec / "brain.token").read_text().strip()
    check("run: the token is in a 0600 file, minted once with the board's name and the database address with the login's password",
          tok == "gbrain_01" + "t" * 30 and stat.S_IMODE((sec / "brain.token").stat().st_mode) == 0o600 and len(MINT.calls) == 1
          and MINT.calls[0][0] == "lab" and MINT.calls[0][1] == f"postgresql://admin:{'A' * 20}@127.0.0.1:5999/{login}" and MINT.calls[0][2] == home / "gbrain", MINT.calls[0][0:1])
    check("run: the admin made the extension and the setup, then handed the database to the board's login, in that order",
          fake.extras.get((login, "vector")) and fake.extras.get((login, "handed_to")) == login
          and [c for c in fake.calls if c in ("create", "prepare", "admin_address", "hand_over")] == ["create", "prepare", "admin_address", "hand_over"], fake.calls)
    check("run: the database address with the password is in a 0600 env file only", (sec / "brain.env").read_text() == f"GBRAIN_DATABASE_URL=postgresql://{login}:{pw}@127.0.0.1:5999/{login}\n" + bc.VOYAGE_PLACEHOLDER
          and (sec / "brain.env").read_text().splitlines().count("VOYAGE_API_KEY=") == 1 and stat.S_IMODE((sec / "brain.env").stat().st_mode) == 0o600 and pw not in (home / "stackshot.toml").read_text())
    vk = sec / "frontdoor-verify.key"
    vsecret = vk.read_text().strip() if vk.exists() else ""
    check("run: the verify secret is a random 64 hex digit value in a 0600 file, the board's own, not the machine token or the password",
          re.fullmatch(r"[0-9a-f]{64}", vsecret) and stat.S_IMODE(vk.stat().st_mode) == 0o600 and vsecret not in (tok, pw, (sec / "oauth.env").read_text()), vk.exists())
    check("run: the config's [behind_frontdoor] names that file, and its value is in no output or config",
          cfg["behind_frontdoor"]["verify_secret_file"] == str(vk) and vsecret not in "\n".join(out) and vsecret not in (home / "stackshot.toml").read_text() and "verify secret" in bc.render_plan(plan))
    from stackshot.core import frontdoor_files as _ff
    from stackshot.core import behind_door_settings as _bds
    _set, _notes = _bds.parse(cfg, files=True)
    check("run: the board's own settings offer the token check and find nothing to note about the file", _set.verify and _set.verify_file == str(vk) and not any("verify_secret_file" in n for n in _notes)
          and _ff.read_secret(str(vk), "verify_secret_file") == vsecret, (_set, _notes))
    check("run: no output holds the token or the password", tok not in "\n".join(out) and pw not in "\n".join(out) and "  brain token (read and write): made" in out, out)
    bu = (home / "stackshot-brain-lab.service").read_text()
    check("run: the brain unit serves http on loopback, hides the bootstrap token, reads the env file and holds no secret",
          "gbrain serve --http --bind 127.0.0.1 --port 8052 --suppress-bootstrap-token" in bu and f"EnvironmentFile={sec / 'brain.env'}" in bu and f"GBRAIN_HOME={home / 'gbrain'}" in bu
          and "ExecStart=/opt/fake/gbrain " in bu and pw not in bu and tok not in bu and "[Install]" in bu, bu)
    check("run: the brain unit has a PATH with the program's folder first", "Environment=PATH=/opt/fake:/usr/local/bin:/usr/bin:/bin\n" in bu, bu)
    su = (home / "stackshot-spend-lab.service").read_text()
    check("run: the spend log is made empty (0600) and its unit text names it, the config and the board's gbrain home, with no secret",
          (home / "brain-spend.log").read_text() == "" and stat.S_IMODE((home / "brain-spend.log").stat().st_mode) == 0o600
          and f"--log {home / 'brain-spend.log'} --config {home / 'stackshot.toml'}" in su and f"--gbrain-home {home / 'gbrain'}" in su and pw not in su and tok not in su, su)
    check("run: the config records the brain's port", cfg["brain_db"]["serve_port"] == 8052, cfg["brain_db"])
    ro = json.loads((home / "state" / "roster.json").read_text())
    check("run: the new board starts with an empty roster in its state folder (core/roster.py)", ro["board"] == "lab" and ro["agents"] == {} and ro["projects"] == {} and ro["drift"] == [] and ro["schema"] == 1, ro)
    if True:
        t = _scratch.mkdtemp("brain-unit-")
        real = pathlib.Path(t) / "real dir"; real.mkdir(); link = pathlib.Path(t) / "links"; link.mkdir()
        prog = real / "gbrain"; prog.write_text("#!/usr/bin/env bun\n"); prog.chmod(0o755)
        (link / "gbrain").symlink_to(prog)
        std = ":/usr/local/bin:/usr/bin:/bin"
        text = bc.brain_unit_text("lab", str(prog), pathlib.Path("/e/brain.env"), pathlib.Path("/h/gbrain"), 8052)
        check("unit: a program given as a path puts its folder first in PATH", f'Environment="PATH={real}{std}"\n' in text, text)
        text = bc.brain_unit_text("lab", str(link / "gbrain"), pathlib.Path("/e/brain.env"), pathlib.Path("/h/gbrain"), 8052)
        check("unit: a symlinked program puts the link's folder, then the real file's, first", f'Environment="PATH={link}:{real}{std}"\n' in text, text)
        text = bc.brain_unit_text("lab", "/opt/a b/gbrain", pathlib.Path("/e/100%/brain.env"), pathlib.Path("/h/my home/gbrain"), 8052)
        check("unit: a space is quoted and a percent sign doubled in ExecStart, GBRAIN_HOME and EnvironmentFile",
              'ExecStart="/opt/a b/gbrain" serve --http --bind 127.0.0.1 --port 8052 --suppress-bootstrap-token\n' in text and 'Environment="GBRAIN_HOME=/h/my home/gbrain"\n' in text
              and "EnvironmentFile=/e/100%%/brain.env\n" in text, text)
        text = bc.brain_unit_text("lab", "/opt/50%/gbrain", pathlib.Path("/e/brain.env"), pathlib.Path("/h/gbrain"), 8052)
        check("unit: a percent sign in the program path is doubled and quoted", 'ExecStart="/opt/50%%/gbrain" serve' in text and 'Environment="PATH=/opt/50%%:' in text, text)
    check("run: the unit text points at the board's config", f"STACKSHOT_CONFIG={home / 'stackshot.toml'}" in unit and "ExecStart=" in unit and "[Install]" in unit)
    m = json.loads(MEMBERS.read_text())
    check("run: both members are on the board as invite entries, the first by the command", m["alice@example.com"]["boards"] == ["lab", "lab-brain"] and m["bob@example.com"]["boards"] == ["lab", "lab-brain"]
          and m["bob@example.com"]["invited"]["by"] == "alice@example.com" and m["alice@example.com"]["invited"]["by"] == "board-create" and m["zed"]["boards"] == ["main"], m)
    check("run: the registered entries have no mail sent (the command has no such step)", "smtplib" not in sys.modules and "stackshot.fleet.gmail" not in sys.modules)
    check("run: the plan was new throughout", plan.home_is_new)


def part_runnable():
    """A board this command makes can be started and reached: its unit runs the server where fastmcp is, and its token files are there."""
    shutil.rmtree(BOARDS, ignore_errors=True); reset_members()
    fake, out, home = Fake(), [], BOARDS / "lab"
    plan0 = bc.make_plan(settings(), bc.Request("lab", ("alice@example.com",), 8051), fake, lambda: "a" * 32, MINT)
    check("runnable: the plan names the machine token as new", states(plan0)["machine token"] == "new" and "oauth.env" in bc.render_plan(plan0) and "frontdoor.token" in bc.render_plan(plan0))
    make(members=("alice@example.com",), fake=fake, sink=out.append)
    unit = (home / "stackshot-board-lab.service").read_text()
    exec_line = next(ln for ln in unit.splitlines() if ln.startswith("ExecStart="))
    main = next(ln for ln in (pathlib.Path(STACK) / "units/stackshot.service.in").read_text().splitlines() if ln.startswith("ExecStart="))
    uv = exec_line.split()[0][len("ExecStart="):]
    check("runnable: the unit runs the server through uv with the server extra, as stackshot.service does", os.path.basename(uv) == "uv"
          and exec_line == main.replace("@UV@", uv).replace("@CHECKOUT@", STACK), (exec_line, main))
    check("runnable: the unit does not run bin/stackshot on the system python", "bin/stackshot" not in unit and "/usr/bin/python" not in exec_line, exec_line)
    check("runnable: no standby drop-in is generated, and the unit says why", not [p for p in home.rglob("*") if p.name.endswith(".conf") or p.name.endswith(".service.d")]
          and "No read-only standby drop-in" in unit, sorted(str(p.relative_to(home)) for p in home.rglob("*") if "conf" in p.name))
    env, door = home / "secrets/oauth.env", home / "secrets/frontdoor.token"
    check("runnable: oauth.env and frontdoor.token are there, both mode 600", env.is_file() and door.is_file() and stat.S_IMODE(env.stat().st_mode) == 0o600 and stat.S_IMODE(door.stat().st_mode) == 0o600)
    kv = dict(ln.split("=", 1) for ln in env.read_text().splitlines() if "=" in ln and not ln.startswith("#"))
    token = kv.get("STACKSHOT_PORTAL_TOKEN", "")
    check("runnable: the machine token is 64 hex digits, and frontdoor.token holds the same", re.fullmatch(r"[0-9a-f]{64}", token) and door.read_text() == token + "\n")
    check("runnable: the Google client id and secret are marked placeholders, and the file says why", kv["STACKSHOT_GOOGLE_CLIENT_ID"].startswith("REPLACE") and kv["STACKSHOT_GOOGLE_CLIENT_SECRET"].startswith("REPLACE")
          and "refuses to start without" in env.read_text())
    check("runnable: nothing printed holds the token", token not in "\n".join(out))
    from stackshot.frontdoor import boardtoken as bt
    check("runnable: the board reads that token as its machine token", bt.board_token(str(env)) == token)
    # never overwritten: a file there stays, and the other is made from it
    door.unlink(); env.write_text("STACKSHOT_PORTAL_TOKEN=" + "f" * 40 + "\n"); env.chmod(0o600)
    make(members=("alice@example.com",), fake=fake)
    check("runnable: an existing oauth.env is kept, and the missing frontdoor.token is made from its token", env.read_text() == "STACKSHOT_PORTAL_TOKEN=" + "f" * 40 + "\n" and door.read_text() == "f" * 40 + "\n")
    door.write_text("kept\n")
    make(members=("alice@example.com",), fake=fake)
    check("runnable: an existing frontdoor.token is kept", door.read_text() == "kept\n")
    check("runnable: with both there the plan has nothing new for it", states(bc.make_plan(settings(), bc.Request("lab", ("alice@example.com",), 8051), fake, minter=MINT))["machine token"] == "present")
    env.write_text("STACKSHOT_PORTAL_TOKEN=short\n"); door.unlink()
    lines = []
    make(members=("alice@example.com",), fake=fake, sink=lines.append)
    check("runnable: an oauth.env with no usable token is left as it is, frontdoor.token is not made, and the run says so", env.read_text() == "STACKSHOT_PORTAL_TOKEN=short\n" and not door.exists()
          and "no usable machine token" in plan_text(fake), lines)
    check("runnable: and the plan says present, not new, for it, since apply makes nothing", states(bc.make_plan(settings(), bc.Request("lab", ("alice@example.com",), 8051), fake, minter=MINT))["machine token"] == "present")
    # frontdoor.token only: a new oauth.env is seeded from it, and the two agree
    t1 = "a1" * 20
    env.unlink(); door.write_text(t1 + "\n"); door.chmod(0o600)
    plan1 = bc.make_plan(settings(), bc.Request("lab", ("alice@example.com",), 8051), fake, minter=MINT)
    lines = []
    make(members=("alice@example.com",), fake=fake, sink=lines.append)
    check("runnable: frontdoor.token alone seeds the new oauth.env, which then holds the same token, mode 600, and frontdoor.token is untouched",
          states(plan1)["machine token"] == "new" and env.is_file() and bt.board_token(str(env)) == t1 and door.read_text() == t1 + "\n" and stat.S_IMODE(env.stat().st_mode) == 0o600
          and not any(t1 in m for m in lines), lines)
    # both there with different usable tokens: nothing changes, the run says so, and no line holds a token
    t2 = "b2" * 20
    env.write_text(f"STACKSHOT_PORTAL_TOKEN={t2}\n"); before = (env.read_bytes(), door.read_bytes())
    lines = []
    make(members=("alice@example.com",), fake=fake, sink=lines.append)
    check("runnable: two files with different tokens are left as they are, the run names both paths and no token", (env.read_bytes(), door.read_bytes()) == before
          and any("hold different machine tokens" in m and str(env) in m and str(door) in m for m in plan_text(fake).splitlines()) and t1 not in plan_text(fake) and t2 not in plan_text(fake)
          and states(bc.make_plan(settings(), bc.Request("lab", ("alice@example.com",), 8051), fake, minter=MINT))["machine token"] == "present", lines)
    # frontdoor.token with no usable token and no oauth.env: nothing is made, and the run says so
    env.unlink(); door.write_text("short\n"); lines = []
    make(members=("alice@example.com",), fake=fake, sink=lines.append)
    check("runnable: an unusable frontdoor.token is not overwritten and no oauth.env is made beside it", door.read_text() == "short\n" and not env.exists()
          and "holds no usable machine token" in plan_text(fake), lines)
    door.unlink()
    make(members=("alice@example.com",), fake=fake)      # both new again: one token in both
    check("runnable: with neither file there both are made again with one token", bt.board_token(str(env)) == door.read_text().strip() and len(door.read_text().strip()) == 64)
    # `stackshot frontdoor-token --board lab` for a board on another port than this config's own
    env.write_text(f"STACKSHOT_PORTAL_TOKEN={token}\n")
    ident = T / "identity.key"; ident.write_text("i" * 40 + "\n"); ident.chmod(0o600)
    cfg = T / "door-cfg.toml"
    cfg.write_text(OWNER_CFG.read_text() + f'\n[[frontdoor.backends]]\nname = "lab"\nurl = "http://127.0.0.1:8051/mcp"\ntoken_file = "{door}"\n', encoding="utf-8")
    def tok(*args):
        return subprocess.run([sys.executable, "-m", "stackshot.frontdoor.boardtoken", *args], cwd=STACK, env={**os.environ, "STACKSHOT_CONFIG": str(cfg)}, capture_output=True, text=True, timeout=60)
    r = tok("--board", "lab")
    check("runnable: frontdoor-token --board lab copies that board's token to its token file", r.returncode == 0 and door.read_text() == token + "\n" and stat.S_IMODE(door.stat().st_mode) == 0o600
          and token not in r.stdout + r.stderr, (r.returncode, r.stdout, r.stderr))
    r = tok("--board", "lab", "--check")
    check("runnable: and --check says it holds", r.returncode == 0, (r.returncode, r.stdout, r.stderr))
    r = tok()
    check("runnable: with no --board a board on another port is still not this config's own", r.returncode == 2 and "name one with --board" in r.stderr, (r.returncode, r.stderr))


def part_repeat():
    shutil.rmtree(BOARDS, ignore_errors=True); reset_members()
    fake = Fake()
    make(fake=fake)
    snap, mem, calls, minted = tree(BOARDS), MEMBERS.read_bytes(), list(fake.calls), len(MINT.calls)
    st = settings()
    req = bc.Request("lab", ("alice@example.com", "bob@example.com"), 8051)
    plan = bc.make_plan(st, req, fake, minter=MINT)
    check("repeat: the plan says there is nothing to do", plan.done and "nothing to do" in bc.render_plan(plan) and plan.board_id == "a" * 32, states(plan))
    check("repeat: it reads the id it made, not a new one", plan.login == "brain_" + "a" * 32)
    for _ in range(2):
        bc.apply(plan, st, req, fake, lambda p: render(p, req), pathlib.Path(STACK), lambda m: None, MINT)
    check("repeat: no file changed, none was added", tree(BOARDS) == snap)
    check("repeat: the token was not minted twice", len(MINT.calls) == minted and states(plan)["brain token"] == "present", (len(MINT.calls), minted))
    nomint = bc.make_plan(st, req, fake)
    check("repeat: with the gbrain program gone a board that has its token is still done", nomint.done)
    check("repeat: the members file is the same bytes", MEMBERS.read_bytes() == mem)
    check("repeat: the server was only asked, never told", all(c == "state" for c in fake.calls[len(calls):]), fake.calls[len(calls):])
    plan2 = bc.make_plan(st, bc.Request("lab", ("alice@example.com", "bob@example.com", "carol@example.com"), 8051), fake, minter=MINT)
    check("repeat: a member added later is the only thing new", states(plan2)["members"] == "new" and plan2.new_members == ("carol@example.com",) and
          all(v in ("present", "stub") for k, v in states(plan2).items() if k != "members"), (states(plan2), plan2.new_members))
    out = []
    bc.apply(plan2, st, bc.Request("lab", ("alice@example.com", "bob@example.com", "carol@example.com"), 8051), fake, lambda p: ("", ""), pathlib.Path(STACK), out.append, MINT)
    check("repeat: the new member is written and the others are left", json.loads(MEMBERS.read_text())["carol@example.com"]["boards"] == ["lab", "lab-brain"] and [m for m in out if "member" in m] == ["  member carol@example.com: written"], out)
    from stackshot.core import config as _acfg
    alog = [json.loads(ln) for f in sorted(_acfg.state("access").glob("*.jsonl")) for ln in f.read_text().splitlines()]
    bcl = [r for r in alog if r["event"] == "board_created" and r["board"] == "lab"]
    check("repeat: a board made leaves one board_created line with its board and members, and a new member one invite_created line each for the board and its brain",
          len(bcl) >= 1 and {c["member"] for c in bcl[0]["changes"]} >= {"alice@example.com", "bob@example.com"}
          and len([r for r in alog if r["event"] == "invite_created" and r["account"] == "carol@example.com"]) == 2, [r["event"] for r in alog])
    check("repeat: the access lines hold no secret file content", "BEGIN" not in json.dumps(alog) and "password" not in json.dumps(alog).lower())
    check("repeat: the board's own files stayed as they were", tree(BOARDS) == snap)
    benv = BOARDS / "lab" / "secrets" / "brain.env"
    placeholder = benv.read_text()
    filled = placeholder.replace("VOYAGE_API_KEY=\n", "VOYAGE_API_KEY=filled-in-by-hand\n")
    benv.write_text(filled)
    bc.apply(plan, st, req, fake, lambda p: render(p, req), pathlib.Path(STACK), lambda m: None, MINT)
    check("repeat: a filled VOYAGE_API_KEY stays, and the file stays 0600", benv.read_text() == filled and stat.S_IMODE(benv.stat().st_mode) == 0o600)
    # a second board beside the first
    make(name="lab-two", members=("alice@example.com",), port=8061, fake=fake, ident=lambda: "c" * 32)
    check("repeat: a second board has a login and a database of its own", sorted(fake.roles) == ["brain_" + "a" * 32, "brain_" + "c" * 32], sorted(fake.roles))
    check("repeat: and a person on both boards has one entry on both", json.loads(MEMBERS.read_text())["alice@example.com"]["boards"] == ["lab", "lab-brain", "lab-two", "lab-two-brain"])


def part_existing_member():
    """board-create with an address an existing member holds: the board joins that member, who stays one member."""
    PAT = {"boards": ["main"], "aliases": ["PJ"], "emails": ["pat@one.example", "pat@two.example", "pat@three.example"]}
    OTHER = {"boards": ["main"], "emails": ["quinn@example.com"]}

    def start(extra=None):
        shutil.rmtree(BOARDS, ignore_errors=True)
        MEMBERS.write_text(json.dumps({"pat": PAT, "quinn": OTHER, **(extra or {})}), encoding="utf-8"); MEMBERS.chmod(0o600)

    def members():
        return json.loads(MEMBERS.read_text())

    def admins_of(name="lab"):
        return tomllib.loads((BOARDS / name / "stackshot.toml").read_text())["invites"]["admins"]

    # (a) one address of a three-address member
    start(); fake = Fake()
    plan = make(members=("pat@two.example",), fake=fake)
    m = members()
    check("existing (a): the board and its brain are added to the member", m["pat"]["boards"] == ["main", "lab", "lab-brain"], m["pat"])
    check("existing (a): no new member, aliases and emails untouched", sorted(m) == ["pat", "quinn"] and m["pat"]["aliases"] == PAT["aliases"] and m["pat"]["emails"] == PAT["emails"], sorted(m))
    check("existing (a): admins is the member name, not the address", admins_of() == ["pat"], admins_of())
    check("existing (a): the file keeps its mode", stat.S_IMODE(MEMBERS.stat().st_mode) == 0o600)
    check("existing (a): the plan recorded no new member", plan.new_members == () and plan.admin == "pat", (plan.new_members, plan.admin))
    # (e) a rerun changes nothing and says so
    before, snap = MEMBERS.read_bytes(), tree(BOARDS)
    again = bc.make_plan(settings(), bc.Request("lab", ("pat@two.example",), 8051), fake, minter=MINT)
    out = []
    bc.apply(again, settings(), bc.Request("lab", ("pat@two.example",), 8051), fake, lambda p: ("", ""), pathlib.Path(STACK), out.append, MINT)
    check("existing (e): a rerun is done, writes nothing and the file is the same bytes", again.done and MEMBERS.read_bytes() == before and tree(BOARDS) == snap and "already on the board" in bc.render_plan(again), (states(again), out))
    # (b) all three addresses
    start()
    make(members=("pat@one.example", "pat@two.example", "pat@three.example"), fake=Fake())
    m = members()
    check("existing (b): three addresses of one member are still one member, the board listed once", sorted(m) == ["pat", "quinn"] and m["pat"]["boards"] == ["main", "lab", "lab-brain"], m)
    check("existing (b): admins is the one name", admins_of() == ["pat"], admins_of())
    # (c) a new address beside an existing member
    start()
    make(members=("pat@one.example", "new@example.com"), fake=Fake())
    m = members()
    check("existing (c): a new address is a new member as before", m["new@example.com"]["boards"] == ["lab", "lab-brain"] and m["new@example.com"]["emails"] == ["new@example.com"] and "invited" in m["new@example.com"], m.get("new@example.com"))
    check("existing (c): and the existing member joined", m["pat"]["boards"] == ["main", "lab", "lab-brain"] and sorted(m) == ["new@example.com", "pat", "quinn"], sorted(m))
    start()
    make(members=("new@example.com", "pat@one.example"), fake=Fake())
    check("existing (c): a new first address is its own admin by its name", admins_of() == ["new@example.com"], admins_of())
    # (d) two different existing members
    start()
    make(members=("quinn@example.com", "pat@three.example", "pat@one.example"), fake=Fake())
    m = members()
    check("existing (d): each existing member gets the board once, no member is added", sorted(m) == ["pat", "quinn"] and m["pat"]["boards"] == ["main", "lab", "lab-brain"] and m["quinn"]["boards"] == ["main", "lab", "lab-brain"], m)
    check("existing (d): admins is the first address's member", admins_of() == ["quinn"], admins_of())
    # an older-form entry (a list of boards) joins too; a member only missing the brain backend gets just that
    start({"old@example.com": ["main"], "half": {"boards": ["lab"], "emails": ["half@example.com"]}})
    make(members=("old@example.com", "half@example.com"), fake=Fake())
    m = members()
    check("existing: a list-form entry and a half-listed member are completed", m["old@example.com"] == ["main", "lab", "lab-brain"] and m["half"]["boards"] == ["lab", "lab-brain"], (m["old@example.com"], m["half"]))
    # (f) the plan text, per address, and a dry run writes nothing
    start()
    raw = MEMBERS.read_bytes()
    text = bc.render_plan(bc.make_plan(settings(), bc.Request("lab", ("pat@two.example", "pat@one.example", "fresh@example.com"), 8051), Fake(), minter=MINT))
    check("existing (f): the plan says per address which member it joins and which is new",
          "pat@two.example: joins existing member pat" in text and "pat@one.example: joins existing member pat" in text and "fresh@example.com: new member" in text, text)
    check("existing (f): planning wrote nothing", MEMBERS.read_bytes() == raw and not BOARDS.exists())
    start(); make(members=("pat@one.example",), fake=Fake())
    done = bc.render_plan(bc.make_plan(settings(), bc.Request("lab", ("pat@one.example",), 8051), Fake(), minter=MINT))
    check("existing (f): a member already on the board is marked so", "pat@one.example: joins existing member pat (already on the board)" in done, done)
    reset_members()


def part_voyage():
    """[board_create] voyage_env_file: the key it holds goes into the new brain.env and nowhere else; a file that gives none is refused before anything is made."""
    shutil.rmtree(BOARDS, ignore_errors=True); reset_members()
    key = "fake-voyage-key-" + "k" * 16
    env = T / "voyage.env"
    st = bc.settings_of({"board_create": {"voyage_env_file": str(env)}})
    check("voyage: the setting is read from [board_create]", st.voyage_env_file == str(env), st.voyage_env_file)
    st = bc.Settings(boards_dir=str(BOARDS), members_file=str(MEMBERS), server=SERVER, gbrain_program="/opt/fake/gbrain", voyage_env_file=str(env))
    for what, text, mode in (("missing", None, 0), ("without the key", "OTHER=1\n# VOYAGE_API_KEY=x\n", 0o600), ("with an empty key", "VOYAGE_API_KEY=\n", 0o600), ("open to others", f"VOYAGE_API_KEY={key}\n", 0o644)):
        env.unlink(missing_ok=True)
        if text is not None:
            env.write_text(text); env.chmod(mode)
        fake = Fake()
        e = raised(make, fake=fake, st=st)
        check(f"voyage: a file {what} is refused, naming it, and nothing is made", isinstance(e, bc.CreateError) and str(env) in str(e) and key not in str(e) and not BOARDS.exists() and "create" not in fake.calls, (e, fake.calls))
    env.write_text(f"OTHER=not-copied\nexport VOYAGE_API_KEY=\"{key}\"\n"); env.chmod(0o600)
    out = []
    plan = make(fake=Fake(), st=st, sink=out.append)
    benv = BOARDS / "lab" / "secrets" / "brain.env"
    lines = benv.read_text().splitlines()
    check("voyage: brain.env holds the key once, nothing else of that file, 0600", lines.count(f"VOYAGE_API_KEY={key}") == 1 and "OTHER" not in benv.read_text() and stat.S_IMODE(benv.stat().st_mode) == 0o600)
    said = "\n".join(out)
    check("voyage: the run says the key was copied and from which file", f"VOYAGE_API_KEY copied from {env}" in said, said)
    others = "".join(f.read_text(errors="replace") for f in (BOARDS / "lab").rglob("*") if f.is_file() and f != benv)
    check("voyage: the key is in no output, plan or other file", key not in said + bc.render_plan(plan) + others)
    env.unlink()
    again = raised(make, fake=Fake(), st=st)
    check("voyage: a repeat on a board that has its brain.env does not need the file", again is None and benv.read_text().splitlines() == lines, again)


def part_refusals():
    shutil.rmtree(BOARDS, ignore_errors=True); reset_members()
    fake = Fake()
    make(fake=fake)
    st = settings()
    e = raised(bc.make_plan, st, bc.Request("lab", ("alice@example.com",), 8099), fake)
    check("refuse: another port for an existing board", isinstance(e, bc.CreateError) and "another port" in str(e), e)
    held = Fake(); held.roles["brain_" + "d" * 32] = "x"; held.dbs["brain_" + "d" * 32] = {}
    e = raised(bc.make_plan, st, bc.Request("held", ("a@example.com",), 8060), held, lambda: "d" * 32)
    check("refuse: a held login with no password file", isinstance(e, bc.CreateError) and "password" in str(e) and not (BOARDS / "held").exists(), e)
    plan = bc.make_plan(settings(bc.ServerSettings()), bc.Request("other", ("a@example.com",), 8070), None)
    e = raised(bc.apply, plan, settings(bc.ServerSettings()), bc.Request("other", ("a@example.com",), 8070), None, lambda p: ("", ""), pathlib.Path(STACK), lambda m: None, MINT)
    check("refuse: no server set, nothing is made", isinstance(e, bc.CreateError) and not (BOARDS / "other").exists(), e)
    down = Fake(); down.fail_on = "state"
    plan = bc.make_plan(st, bc.Request("other", ("a@example.com",), 8070), down)
    e = raised(bc.apply, plan, st, bc.Request("other", ("a@example.com",), 8070), down, lambda p: ("", ""), pathlib.Path(STACK), lambda m: None, MINT)
    check("refuse: a server not reached, nothing is made", isinstance(e, bc.CreateError) and not (BOARDS / "other").exists(), e)
    # a port another board holds is refused, in the plan, before anything is written
    snap = tree(BOARDS)
    e = raised(bc.make_plan, st, bc.Request("lab-two", ("alice@example.com",), 8051), fake)
    check("refuse: a port another board holds, naming that board", isinstance(e, bc.CreateError) and "'lab'" in str(e) and "8051" in str(e) and not (BOARDS / "lab-two").exists(), e)
    e = raised(make, name="lab-two", port=8051, fake=fake, ident=lambda: "c" * 32)
    check("refuse: that port with a run writes nothing and makes no login", isinstance(e, bc.CreateError) and tree(BOARDS) == snap and sorted(fake.roles) == ["brain_" + "a" * 32], e)
    e = raised(bc.make_plan, st, bc.Request("lab-two", ("alice@example.com",), 8070, "", 8052), fake)
    check("refuse: a brain port another board's brain holds, naming that board", isinstance(e, bc.CreateError) and "'lab'" in str(e) and "8052" in str(e), e)
    e = raised(bc.make_plan, st, bc.Request("lab-two", ("alice@example.com",), 8052), fake)
    check("refuse: a board port another board's brain holds", isinstance(e, bc.CreateError) and "'lab'" in str(e), e)
    e = raised(bc.make_plan, st, bc.Request("lab", ("alice@example.com",), 8051, "", 8098), fake)
    check("refuse: another brain port for an existing board", isinstance(e, bc.CreateError) and "another brain port" in str(e), e)
    (BOARDS / "stray").mkdir()
    (BOARDS / "stray" / "stackshot-brain-stray.service").write_text("[Service]\nExecStart=/x/gbrain serve --http --bind 127.0.0.1 --port 8077 --suppress-bootstrap-token\n")
    e = raised(bc.make_plan, st, bc.Request("lab-two", ("alice@example.com",), 8070, "", 8077), fake)
    check("refuse: a brain port a brain unit file of another board names, even with no config", isinstance(e, bc.CreateError) and "'stray'" in str(e) and "8077" in str(e), e)
    check("refuse: a port that only starts like that unit's port is taken", raised(bc.make_plan, st, bc.Request("lab-two", ("alice@example.com",), 8070, "", 807), fake) is None)
    shutil.rmtree(BOARDS / "stray")
    old = Fake(); old.roles["brain_" + "a" * 32] = "x"; old.dbs["brain_" + "a" * 32] = {}
    (BOARDS / "lab" / "secrets" / "brain.token").rename(BOARDS / "lab" / "secrets" / "brain.token.bak")
    nogb = bc.make_plan(st, bc.Request("lab", ("alice@example.com",), 8051), old)
    e = raised(bc.apply, nogb, st, bc.Request("lab", ("alice@example.com",), 8051), old, lambda p: ("", ""), pathlib.Path(STACK), lambda m: None)
    check("refuse: no gbrain program, a token still to make: nothing is made", isinstance(e, bc.CreateError) and "gbrain_program" in str(e) and not (BOARDS / "lab" / "secrets" / "brain.token").exists(), e)
    (BOARDS / "lab" / "secrets" / "brain.token.bak").rename(BOARDS / "lab" / "secrets" / "brain.token")
    check("refuse: a port no board holds is taken",raised(bc.make_plan, st, bc.Request("lab-two", ("alice@example.com",), 8062), fake) is None)
    (BOARDS / "lab" / "board.id").write_text("not an id\n")
    e = raised(bc.make_plan, st, bc.Request("lab", ("alice@example.com",), 8051), fake)
    check("refuse: a board.id that is no id", isinstance(e, bc.CreateError) and "board id" in str(e), e)


def part_failures():
    for where in ("create", "prepare", "hand_over", "render", "git", "unit", "mint"):
        shutil.rmtree(BOARDS, ignore_errors=True); reset_members()
        before = MEMBERS.read_bytes()
        fake = Fake()
        st = settings()
        req = bc.Request("lab", ("alice@example.com", "bob@example.com"), 8051)
        plan = bc.make_plan(st, req, fake, lambda: "e" * 32, MINT)
        if where in ("create", "prepare", "hand_over"):
            fake.fail_on = where
            r = lambda p: render(p, req)
        elif where == "render":
            def r(p): raise OSError(28, "No space left on device")
        else:
            r = lambda p: render(p, req)
        real_git, real_unit = bc._git_init, bc.unit_text
        if where == "git":
            bc._git_init = lambda *a, **k: (_ for _ in ()).throw(subprocess.CalledProcessError(1, "git"))
        if where == "unit":
            bc.unit_text = lambda *a, **k: (_ for _ in ()).throw(OSError(13, "Permission denied"))
        if where == "mint":
            MINT.fail = "gbrain auth create failed: the stand-in refused"
        try:
            e = raised(bc.apply, plan, st, req, fake, r, pathlib.Path(STACK), lambda m: None, MINT)
        finally:
            bc._git_init, bc.unit_text = real_git, real_unit
            MINT.fail = None
        fake.fail_on = None
        if where == "mint":
            check("fail mint: the database was made and dropped again, and the error says what the minter said", "the stand-in refused" in str(e) and "drop" in fake.calls, (fake.calls, e))
        check(f"fail {where}: the command says it failed and that it took its work away", isinstance(e, bc.CreateError) and "taken away" in str(e), e)
        check(f"fail {where}: no folder, no login, no database", not (BOARDS / "lab").exists() and not fake.roles and not fake.dbs, (fake.roles, fake.dbs))
        check(f"fail {where}: the members file is untouched", MEMBERS.read_bytes() == before)
        again = make(fake=fake, ident=lambda: "f" * 32)
        check(f"fail {where}: a run after it works", (BOARDS / "lab" / "stackshot.toml").exists() and list(fake.roles) == ["brain_" + "f" * 32] and again.home_is_new)
    # a drop that fails during the rollback: the rest is taken away, the error says what is left, the password file stays
    shutil.rmtree(BOARDS, ignore_errors=True); reset_members()
    fake = Fake(); st = settings(); req = bc.Request("lab", ("alice@example.com",), 8051)
    plan = bc.make_plan(st, req, fake, lambda: "e" * 32, MINT)
    fake.fail_on = "drop"
    def boom(p): raise OSError(28, "No space left on device")
    e = raised(bc.apply, plan, st, req, fake, boom, pathlib.Path(STACK), lambda m: None, MINT)
    home = BOARDS / "lab"; pwf = home / "secrets/brain-db.password"
    check("fail drop: the error names the database and login left and says to remove them by hand",
          isinstance(e, bc.CreateError) and plan.login in str(e) and "by hand" in str(e) and "taken away again" not in str(e) and "could not be dropped" in str(e), e)
    check("fail drop: the password file is kept, the folders are 0700, the rest is gone",
          pwf.is_file() and stat.S_IMODE(pwf.stat().st_mode) == 0o600 and stat.S_IMODE(home.stat().st_mode) == 0o700 and stat.S_IMODE((home / "secrets").stat().st_mode) == 0o700
          and sorted(str(x.relative_to(home)) for x in home.rglob("*")) == ["secrets", "secrets/brain-db.password"], sorted(str(x.relative_to(home)) for x in home.rglob("*")))
    check("fail drop: the database is still on the server and the password is the file's", plan.login in fake.dbs and fake.roles[plan.login] == pwf.read_text().strip())
    fake.fail_on = None
    # a rerun on an existing board that fails leaves what is there
    shutil.rmtree(BOARDS, ignore_errors=True); reset_members()
    fake = Fake(); make(fake=fake)
    (BOARDS / "lab" / "stackshot-board-lab.service").unlink()
    st = settings(); req = bc.Request("lab", ("alice@example.com", "bob@example.com"), 8051)
    plan = bc.make_plan(st, req, fake, minter=MINT)
    real = bc.unit_text
    bc.unit_text = lambda *a, **k: (_ for _ in ()).throw(OSError(13, "Permission denied"))
    try:
        e = raised(bc.apply, plan, st, req, fake, lambda p: render(p, req), pathlib.Path(STACK), lambda m: None, MINT)
    finally:
        bc.unit_text = real
    check("fail rerun: an existing board is not taken apart", isinstance(e, bc.CreateError) and "run it again" in str(e) and (BOARDS / "lab" / "stackshot.toml").exists() and fake.dbs, e)
    # a members entry that was written by hand
    shutil.rmtree(BOARDS, ignore_errors=True)
    MEMBERS.write_text(json.dumps({"bob@example.com": "main"}))
    fake = Fake()
    e = raised(make, fake=fake)
    check("fail members: a hand-written entry with no list of boards is refused by name, the board stays made", isinstance(e, bc.CreateError) and "no list of boards" in str(e) and "bob@example.com" in str(e)
          and (BOARDS / "lab" / "stackshot.toml").exists(), e)


def run_cli(*argv, server=None):
    out, err = io.StringIO(), io.StringIO()
    real, real_minter = bc.PsqlServer, bc.GbrainMinter
    bc.GbrainMinter = lambda program: MINT
    if server is not None:
        bc.PsqlServer = lambda s: server
    try:
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            try:
                code = cli.main(["board-create", *argv])
            except SystemExit as e:
                code = e.code
    finally:
        bc.PsqlServer, bc.GbrainMinter = real, real_minter
    return code, out.getvalue() + err.getvalue()


def part_cli():
    shutil.rmtree(BOARDS, ignore_errors=True); reset_members()
    served = f'\n[board_create.brain_server]\nhost = "127.0.0.1"\nport = 5999\nadmin_user = "admin"\n'
    OWNER_CFG.write_text(OWNER_CFG.read_text() + served)
    fake = Fake()
    code, out = run_cli("lab", "Alice@Example.com", "bob@example.com", "--port", "8051", server=fake)
    check("cli: the dry run exits 0, prints the plan and writes nothing", code == 0 and "[new" in out and "dry run: nothing was written" in out and not BOARDS.exists() and not fake.roles, (code, out))
    code, out = run_cli("lab", "alice@example.com", "bob@example.com", "--port", "8051", "--yes", server=fake)
    check("cli: --yes makes the board and says what is left to the owner", code == 0 and "is made" in out and "Nothing is started and nothing was sent" in out and (BOARDS / "lab/stackshot.toml").exists(), (code, out))
    tok = (BOARDS / "lab/secrets/brain.token").read_text().strip()
    check("cli: --yes made the brain's token and unit, and the output holds the token nowhere", tok.startswith("gbrain_") and tok not in out and (BOARDS / "lab/stackshot-brain-lab.service").exists()
          and "stackshot-brain-lab.service" in out and "[[frontdoor.backends]]" in out and 'kind = "brain"' in out, out)
    snap, mem = tree(BOARDS), MEMBERS.read_bytes()
    code, out = run_cli("lab", "alice@example.com", "bob@example.com", "--port", "8051", "--yes", server=fake)
    check("cli: a second run says there is nothing to do and changes nothing", code == 0 and "nothing to do" in out and tree(BOARDS) == snap and MEMBERS.read_bytes() == mem, (code, out))
    # the machine token note is in the plan, so it shows in the dry run, in "nothing to do" and in the apply run, and names paths only
    senv, sdoor = BOARDS / "lab/secrets/oauth.env", BOARDS / "lab/secrets/frontdoor.token"
    keep = (senv.read_bytes(), sdoor.read_bytes())
    ta, tb = "c3" * 20, "d4" * 20
    args = ("lab", "alice@example.com", "bob@example.com", "--port", "8051")
    def note_runs(want, tokens, label):
        for extra in ((), ("--yes",)):
            code, out = run_cli(*args, *extra, server=fake)
            check(f"cli: {label}{' with --yes' if extra else ' dry run'} exits 0 and prints the note on the machine token line", code == 0
                  and any(want in ln and str(senv) in ln and "machine token" in ln for ln in out.splitlines()), (code, out))
            check(f"cli: {label}{' with --yes' if extra else ' dry run'} prints no token", not any(t in ln for t in tokens for ln in out.splitlines()), out)
        check(f"cli: {label}: the --yes run still says there is nothing to do", "nothing to do" in out, out)
    senv.write_text(f"STACKSHOT_PORTAL_TOKEN={ta}\n"); sdoor.write_text(tb + "\n")
    note_runs("hold different machine tokens", (ta, tb), "two different tokens")
    check("cli: two different tokens: both files are as they were", senv.read_text() == f"STACKSHOT_PORTAL_TOKEN={ta}\n" and sdoor.read_text() == tb + "\n")
    senv.write_text("STACKSHOT_PORTAL_TOKEN=short\n")
    note_runs("no usable machine token", (ta, tb), "an unusable oauth.env")
    # a dangling link is there and unusable: never written through or replaced
    senv.write_bytes(keep[0]); sdoor.unlink(); gone = T / "no-such-target"
    os.symlink(gone, sdoor)
    note_runs("holds no usable machine token", (ta, tb), "a dangling frontdoor.token")
    check("cli: a dangling frontdoor.token is still a link and its target was not made", os.path.islink(sdoor) and not gone.exists() and senv.read_bytes() == keep[0])
    sdoor.unlink(); senv.unlink(); os.symlink(gone, senv)
    sdoor.write_bytes(keep[1])
    note_runs("no usable machine token", (ta, tb), "a dangling oauth.env")
    check("cli: a dangling oauth.env is still a link and its target was not made", os.path.islink(senv) and not gone.exists())
    senv.unlink(); senv.write_bytes(keep[0]); sdoor.write_bytes(keep[1])
    check("cli: with both files usable again the plan has no note", "[note:" not in run_cli(*args, server=fake)[1])
    code, out = run_cli("Bad_Name", "alice@example.com", "--port", "8052", server=fake)
    check("cli: a bad name exits 2", code == 2 and "is not allowed" in out and not (BOARDS / "Bad_Name").exists(), (code, out))
    # a reserved and an invalid name, with --yes: refused before the server is asked or anything is written
    quiet, before = Fake(), sorted(p.name for p in BOARDS.iterdir())
    for bad, word in (("items", "reserved"), ("Canvas", "reserved"), ("Bad_Name", "is not allowed")):
        code, out = run_cli(bad, "alice@example.com", "--port", "8060", "--yes", server=quiet)
        check(f"cli: {bad!r} with --yes exits 1 and says why", code == 1 and word in out, (code, out))
        check(f"cli: {bad!r} touched no server and wrote no folder", not quiet.calls and not quiet.roles and not quiet.dbs
              and sorted(p.name for p in BOARDS.iterdir()) == before and not (BOARDS / bad).exists(), (quiet.calls, before))
    code, out = run_cli("other", "not-an-address", "--port", "8052", server=fake)
    check("cli: a bad address exits 2", code == 2 and "not an address" in out, (code, out))
    code, out = run_cli("lab-two", "alice@example.com", "--port", "8051", "--yes", server=Fake())
    check("cli: a port another board holds is a failure naming that board", code == 1 and "'lab'" in out and not (BOARDS / "lab-two").exists(), (code, out))
    code, out = run_cli("lab-two", "alice@example.com", "--port", "8051", server=Fake())
    check("cli: a port another board holds is refused in a dry run, exit 2", code == 2 and "'lab'" in out and not (BOARDS / "lab-two").exists(), (code, out))
    code, out = run_cli("lab", "alice@example.com", "--port", "9000", "--yes", server=fake)
    check("cli: another port for an existing board is a failure", code == 1 and "another port" in out, (code, out))
    code, out = run_cli("other", "alice@example.com", "--port", "8062", "--yes", server=Fake())
    check("cli: a second board is made beside it", code == 0 and (BOARDS / "other/stackshot.toml").exists(), (code, out))
    code, out = run_cli("third", "alice@example.com")
    check("cli: --port is required", code == 2, (code, out))
    # no gbrain program
    good = OWNER_CFG.read_text()
    OWNER_CFG.write_text(good.replace(f'gbrain_program = "{sys.executable}"', 'gbrain_program = "/no/such/gbrain"'))
    code, out = run_cli("fifth", "alice@example.com", "--port", "8070", server=Fake())
    check("cli: with no gbrain program the dry run says the token is unknown and why", code == 0 and "brain token" in out and "[unknown" in out and "gbrain_program" in out, (code, out))
    nfake = Fake()
    code, out = run_cli("fifth", "alice@example.com", "--port", "8070", "--yes", server=nfake)
    check("cli: with no gbrain program --yes makes nothing and exits 1", code == 1 and "gbrain_program" in out and not (BOARDS / "fifth").exists() and not nfake.roles, (code, out))
    OWNER_CFG.write_text(good)
    # no server set
    OWNER_CFG.write_text(OWNER_CFG.read_text().replace(served, ""))
    code, out = run_cli("fourth", "alice@example.com", "--port", "8053")
    check("cli: with no server set the dry run says unknown and exits 0", code == 0 and "[unknown" in out and "no database server is set" in out, (code, out))
    check("cli: with no server set the dry run does not invite --yes and says what is missing", "Run again with --yes" not in out and "--yes would make nothing yet" in out and "brain_server" in out, (code, out))
    code, out = run_cli("fourth", "alice@example.com", "--port", "8053", "--yes")
    check("cli: with no server set --yes makes nothing and exits 1", code == 1 and not (BOARDS / "fourth").exists(), (code, out))
    # the config the command writes is the board's own, and the code reads it
    cfgfile = BOARDS / "lab/stackshot.toml"
    r = subprocess.run([sys.executable, "-m", "stackshot.core.config", "get", "behind_frontdoor.board_name"],
                       capture_output=True, text=True, env={**os.environ, "STACKSHOT_CONFIG": str(cfgfile)}, cwd=STACK)
    check("cli: the board's config is read by the code as this board's", r.returncode == 0 and r.stdout.strip() == "lab", (r.returncode, r.stdout, r.stderr[-400:]))


# ---------------------------------------------------------------- the gbrain program (a stand-in script)
FAKE_GBRAIN = """#!/bin/sh
# stand-in gbrain: init writes the database address into its config, apply-migrations can fail with a long stderr, auth create prints a token
mkdir -p "$GBRAIN_HOME"; echo "$*" >> "$GBRAIN_HOME/calls"
case "$1" in
  init) mkdir -p "$GBRAIN_HOME/.gbrain"; printf '%s ' "$@" > "$GBRAIN_HOME/init-args"; printf '%s|%s|%s|%s' "$PGHOST" "$PGPORT" "$PGUSER" "${PGPASSWORD:+set}" > "$GBRAIN_HOME/pg-seen"; if grep -q database_url "$GBRAIN_HOME/.gbrain/config.json" 2>/dev/null; then echo seen > "$GBRAIN_HOME/stale-seen"; fi
         if [ -n "$FAKE_GBRAIN_ROLE" ]; then echo "FATAL: role $FAKE_GBRAIN_ROLE does not exist" >&2; exit 4; fi
         printf '{"engine":"postgres","database_url":"%s","other":1}' "$GBRAIN_DATABASE_URL" > "$GBRAIN_HOME/.gbrain/config.json" ;;
  apply-migrations)
    if [ -n "$FAKE_GBRAIN_FAIL" ]; then
      echo "Migration v24 rls_backfill_missing_tables failed: must be superuser (url $GBRAIN_DATABASE_URL)" >&2
      echo "  detail: password is $FAKE_GBRAIN_SECRET and token gbrain_aaaaaaaaaaaaaaaaaaaaaaaa" >&2
      echo "Docs: https://example.invalid/error-codes.md#internal_error" >&2
      exit 3
    fi ;;
  auth) echo "created gbrain_zzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzz" ;;
esac
"""


def part_existing_brain():
    """`--brain-url`: a board attached to a brain that already runs. No brain database, login, password, unit, spend watcher, brain.env or [brain_db]; the front door entry and the board's
    `[behind_frontdoor] brains` as for a made brain; the brain token is the owner's to put in place, and `board check` says so while it is missing."""
    shutil.rmtree(BOARDS, ignore_errors=True); reset_members()
    URL = "http://127.0.0.1:3002/mcp"
    st = settings()
    fake = Fake()
    m0 = len(MINT.calls)
    req = bc.Request("ext", ("alice@example.com", "bob@example.com"), 8071, "", 0, "shared", URL)
    before = sorted(str(p) for p in T.rglob("*"))
    plan = bc.make_plan(st, req, fake, lambda: "e" * 32, MINT)
    check("existing: planning writes nothing and asks the database server nothing", before == sorted(str(p) for p in T.rglob("*")) and not fake.calls and len(MINT.calls) == m0, fake.calls)
    s = states(plan)
    skipped = ("secret", "brain process", "spend counter", "brain secret", "brain schema", "brain database", "spend cap")
    check("existing: the pieces of a made brain are marked `skipped (existing brain)`", all(s[k] == "skipped (existing brain)" for k in skipped), s)
    text = bc.render_plan(plan)
    check("existing: the plan text says skipped (existing brain) once per piece", text.count("[skipped (existing brain)]") == len(skipped), text)
    check("existing: the other lines are as for a made board", all(s[k] == "new" for k in ("board id", "config", "data repository", "process", "machine token", "verify secret", "members")), s)
    check("existing: the brain token is not made: the plan says the owner puts it there, with gbrain's token command, and a dry run is not `done`-blocked by it",
          s["brain token"] == "stub" and "NOT made" in text and "put a bearer token" in text and "gbrain auth create" in text and "board check" in text, text)
    backends = tomllib.loads(plan.edge)["frontdoor"]["backends"]
    brain = backends[1]
    check("existing: the front door brain entry has the given url, a derived health_url, the board and the token file", len(backends) == 2 and brain["name"] == "ext-brain" and brain["kind"] == "brain"
          and brain["board"] == "ext" and brain["url"] == URL and brain["health_url"] == "http://127.0.0.1:3002/health" and brain["token_file"].endswith("/ext/secrets/brain.token"), backends)
    check("existing: an https url with a path that is not /mcp gets /health beside it, a trailing slash is dropped",
          bc.check_brain_url("https://brain.example.org/v1/mcp/") == ("https://brain.example.org/v1/mcp", "https://brain.example.org/v1/health")
          and bc.check_brain_url("http://h:3002/api") == ("http://h:3002/api", "http://h:3002/api/health"))
    # refusals
    e = raised(bc.make_plan, st, bc.Request("ext", ("a@example.com",), 8071, "", 8099, "shared", URL), fake)
    check("existing: --brain-url and --brain-port together are refused", isinstance(e, bc.CreateError) and "--brain-url and --brain-port" in str(e), e)
    for bad in ("not-a-url", "ftp://127.0.0.1/mcp", "http://", "//127.0.0.1:3002/mcp", "http://u:pw@127.0.0.1:3002/mcp", "http://127.0.0.1:3002/mcp?token=x", "http://127.0.0.1:99999/mcp", "127.0.0.1:3002/mcp", 'http://h:1/a"b', "http://h:1/a b", "http://h:1/a\x1bb", "http://h:1/a\\b", "http://h:1/a\tb", "http://h:1/\u00e9"):
        e = raised(bc.make_plan, st, bc.Request("ext", ("a@example.com",), 8071, "", 0, "shared", bad), fake)
        check(f"existing: {bad!r} is refused", isinstance(e, bc.CreateError) and "--brain-url" in str(e) and "pw" not in str(e) and not (BOARDS / "ext").exists(), e)
    # a run
    out = []
    apply_run = lambda: bc.apply(bc.make_plan(st, req, fake, lambda: "e" * 32, MINT), st, req, fake, lambda p: render(p, req), pathlib.Path(STACK), out.append, MINT)
    apply_run()
    home = BOARDS / "ext"
    files = sorted(str(p.relative_to(home)) for p in home.rglob("*") if ".git" not in p.parts)
    check("existing: nothing of a made brain is written", not any(n in " ".join(files) for n in ("brain-db.password", "brain.env", "brain.token", "stackshot-brain-", "stackshot-spend-", "brain-spend.log", "gbrain")), files)
    check("existing: the board's own files are written", all((home / f).exists() for f in ("board.id", "stackshot.toml", "data/RULES.md", "data/.git", "stackshot-board-ext.service", "secrets/oauth.env",
                                                                                        "secrets/frontdoor.token", "secrets/frontdoor-verify.key", "state/roster.json")), files)
    check("existing: the database server was never called and no gbrain step ran", not fake.calls and not fake.roles and not fake.dbs and len(MINT.calls) == m0 and not fake.extras, (fake.calls, MINT.calls))
    cfg = tomllib.loads((home / "stackshot.toml").read_text())
    check("existing: the config has no [brain_db] and no brain port, and lists the board's brain backend", "brain_db" not in cfg and cfg["behind_frontdoor"]["board_name"] == "ext"
          and "ext-brain" in cfg["behind_frontdoor"]["brains"] and cfg["server"]["port"] == 8071 and "serve_port" not in (home / "stackshot.toml").read_text(), cfg.get("behind_frontdoor"))
    members = json.loads(MEMBERS.read_text())
    check("existing: the members are on the board and on its brain backend", all({"ext", "ext-brain"} <= set(m["boards"]) for k, m in members.items() if k != "zed") and len(members) == 3, members)
    # the repeat
    snap, mem = tree(BOARDS), MEMBERS.read_bytes()
    again = bc.make_plan(st, req, fake, lambda: "f" * 32, MINT)
    check("existing: a repeat's plan is done, though the token is not there", again.done and again.board_id == "e" * 32 and not (home / "secrets/brain.token").exists(), states(again))
    apply_run()
    check("existing: a repeat run changes nothing", tree(BOARDS) == snap and MEMBERS.read_bytes() == mem and not fake.calls, fake.calls)
    # a board is not changed from one kind of brain to the other
    e = raised(bc.make_plan, st, bc.Request("ext", ("alice@example.com",), 8071), fake)
    check("existing: the same board without --brain-url is refused", isinstance(e, bc.CreateError) and "existing brain" in str(e) and "--brain-url" in str(e), e)
    made = Fake(); make(name="mine", port=8081, fake=made, ident=lambda: "9" * 32)
    e = raised(bc.make_plan, st, bc.Request("mine", ("alice@example.com",), 8081, "", 0, "shared", URL), made)
    check("existing: a board made with its own brain is refused with --brain-url", isinstance(e, bc.CreateError) and "brain of its own" in str(e), e)
    # board check: the missing token is the one thing a board with an existing brain fails for, and a made board is not asked for it
    from stackshot.tools import board_check as chk
    def brain_lines(name):
        fails, _ = chk.check(BOARDS / name / "stackshot.toml", False, T / "no-units", main_config=T / "no-main.toml")
        return [ln for ln in fails if "brain" in ln.lower() and "[paths] brain" not in ln]
    lines = brain_lines("ext")
    check("existing: board check fails for the missing brain token, naming the file and gbrain's token command, and for no other brain piece", len(lines) == 1 and "brain token" in lines[0]
          and str(home / "secrets/brain.token") in lines[0] and "gbrain auth create" in lines[0], lines)
    for blank, label in (("", "empty"), ("  \n\t\n", "whitespace-only")):
        (home / "secrets/brain.token").write_text(blank); (home / "secrets/brain.token").chmod(0o600)
        lines = brain_lines("ext")
        check(f"existing: an {label} brain.token fails board check like a missing one", len(lines) == 1 and "brain token" in lines[0] and "missing or empty" in lines[0], lines)
    (home / "secrets/brain.token").write_text("gbrain_" + "t" * 30 + "\n"); (home / "secrets/brain.token").chmod(0o600)
    check("existing: with the token in place board check has nothing to say of the brain", brain_lines("ext") == [], brain_lines("ext"))
    check("existing: and a repeat run with the token there still changes nothing", bc.make_plan(st, req, fake, lambda: "f" * 32, MINT).done)
    check("existing: board check asks a board with its own brain for no brain token (it has [brain_db])", brain_lines("mine") == [], brain_lines("mine"))
    # the command
    code, out = run_cli("cliext", "carol@example.com", "--port", "8091", "--brain-url", URL, server=fake)
    check("existing cli: the dry run exits 0, lists the skipped pieces and the entry, and writes nothing", code == 0 and out.count("skipped (existing brain)") == len(skipped) and 'url = "http://127.0.0.1:3002/mcp"' in out
          and 'health_url = "http://127.0.0.1:3002/health"' in out and "dry run: nothing was written" in out and not (BOARDS / "cliext").exists(), (code, out))
    code, out = run_cli("cliext", "carol@example.com", "--port", "8091", "--brain-url", URL, "--brain-port", "8099", server=fake)
    check("existing cli: both options exit 2 with the reason and write nothing", code == 2 and "--brain-url and --brain-port" in out and not (BOARDS / "cliext").exists(), (code, out))
    code, out = run_cli("cliext", "carol@example.com", "--port", "8091", "--brain-url", "nonsense", "--yes", server=fake)
    check("existing cli: a url that is none exits 1 with --yes and writes nothing", code == 1 and "not an http or https address" in out and not (BOARDS / "cliext").exists(), (code, out))
    m1 = len(MINT.calls)
    code, out = run_cli("cliext", "carol@example.com", "--port", "8091", "--brain-url", URL, "--yes", server=fake)
    check("existing cli: --yes makes the board and says the token is the owner's to put in place", code == 0 and "is made, attached to the existing brain at " + URL in out and "brain.token" in out
          and "stackshot-brain-cliext.service" not in out.split("is made")[1] and (BOARDS / "cliext/stackshot.toml").exists() and not (BOARDS / "cliext/secrets/brain.token").exists(), (code, out))
    snap = tree(BOARDS)
    code, out = run_cli("cliext", "carol@example.com", "--port", "8091", "--brain-url", URL, "--yes", server=fake)
    check("existing cli: a repeat with --yes says there is nothing to do and changes nothing", code == 0 and "nothing to do" in out and tree(BOARDS) == snap, (code, out))
    check("existing cli: no brain step ran, and the database server was never asked", not fake.calls and len(MINT.calls) == m1, fake.calls)
    help_text = io.StringIO()
    with contextlib.redirect_stdout(help_text):
        try:
            cli.main(["board-create", "--help"])
        except SystemExit:
            pass
    check("existing cli: the help names --brain-url", "--brain-url" in help_text.getvalue() and "already runs" in help_text.getvalue(), help_text.getvalue()[:400])


def part_personal():
    """A personal board as board-create makes it: its printed brain entry says `personal = true`, the members file lists exactly one member for that brain, and a front door built from
    those printed entries and that members file refuses every other member's read."""
    import asyncio
    import _frontdoor_brains as fb
    from stackshot.core import frontdoor_config as fc
    from stackshot.frontdoor import app as fdapp, config as fdconfig, provider as fdprov
    shutil.rmtree(BOARDS, ignore_errors=True); reset_members()
    st = settings()
    plans = {}
    for name, port, ident in (("alice", 8051, "a"), ("bob", 8061, "b")):
        req = bc.Request(name, (f"{name}@example.com",), port, "", 0, "personal")
        fake = Fake()
        plans[name] = bc.make_plan(st, req, fake, lambda i=ident: i * 32, MINT)
        bc.apply(plans[name], st, req, fake, lambda p, r=req: render(p, r), pathlib.Path(STACK), lambda m: None, MINT)
    entries = [e for p in plans.values() for e in tomllib.loads(p.edge)["frontdoor"]["backends"]]
    check("personal: each printed brain entry says personal = true, and no board entry does", [e.get("personal") for e in entries] == [None, True, None, True], entries)
    shared = bc.make_plan(st, bc.Request("lab", ("alice@example.com",), 8071), Fake(), lambda: "c" * 32, MINT)
    check("personal: a shared board's brain entry has no mark", all("personal" not in e for e in tomllib.loads(shared.edge)["frontdoor"]["backends"]), shared.edge)
    members = json.loads(MEMBERS.read_text())
    holders = {f"{n}-brain": [m for m, r in members.items() if f"{n}-brain" in r["boards"]] for n in plans}
    check("personal: the members file lists exactly one member for each personal brain", all(len(v) == 1 for v in holders.values()) and holders["alice-brain"] != holders["bob-brain"], holders)

    # another member already listed for the board or its brain: nothing is planned
    kept = MEMBERS.read_bytes()
    doc = json.loads(kept); doc["zed"]["boards"].append("carol-brain"); MEMBERS.write_text(json.dumps(doc))
    e = raised(bc.make_plan, st, bc.Request("carol", ("carol@example.com",), 8081, "", 0, "personal"), Fake(), lambda: "d" * 32, MINT)
    check("personal: a brain another member is listed for is refused", isinstance(e, bc.CreateError) and "exactly one member" in str(e) and "zed" in str(e), e)
    MEMBERS.write_bytes(kept)
    # a brain the door already serves to others: attaching a personal board to it is refused, a shared board may
    URL = "http://127.0.0.1:3002/mcp"
    served = bc.Settings(str(BOARDS), str(MEMBERS), SERVER, gbrain_program="/opt/fake/gbrain",
                         backends=fc.parse({"frontdoor": {"backends": [{"name": "team-brain", "kind": "brain", "url": URL + "/", "token_file": str(T / "team.token")}]}})[0].backends)
    e = raised(bc.make_plan, served, bc.Request("carol", ("carol@example.com",), 8081, "", 0, "personal", URL), Fake(), lambda: "d" * 32, MINT)
    check("personal: --brain-url naming a brain the door already serves is refused", isinstance(e, bc.CreateError) and "team-brain" in str(e), e)
    check("personal: a shared board may still be attached to that brain", raised(bc.make_plan, served, bc.Request("carol", ("carol@example.com",), 8081, "", 0, "shared", URL), Fake(), lambda: "d" * 32, MINT) is None)

    # one address in other spellings is the same brain, and a personal brain serves no other board
    def served_as(url, **mark):
        return bc.Settings(str(BOARDS), str(MEMBERS), SERVER, gbrain_program="/opt/fake/gbrain",
                           backends=fc.parse({"frontdoor": {"backends": [{"name": "other-brain", "kind": "brain", "url": url, "token_file": str(T / "team.token"), **mark}]}})[0].backends)

    def asked(st_, kind, url):
        return raised(bc.make_plan, st_, bc.Request("carol", ("carol@example.com",), 8081, "", 0, kind, url), Fake(), lambda: "d" * 32, MINT)

    for theirs, ours in (("http://localhost:3002/mcp", URL), ("http://Brain.Example.org/mcp", "http://brain.example.org:80/mcp"), ("https://brain.example.org:443/mcp", "https://BRAIN.example.org/mcp/")):
        e = asked(served_as(theirs), "personal", ours)
        check(f"personal: {ours} is the brain served at {theirs}", isinstance(e, bc.CreateError) and "other-brain" in str(e), e)
        e = asked(served_as(theirs, personal=True), "shared", ours)
        check(f"personal: a shared board is refused the personal brain at {theirs}", isinstance(e, bc.CreateError) and "one person's own brain" in str(e), e)
    check("personal: another port is another brain", asked(served_as("http://127.0.0.1:3003/mcp", personal=True), "personal", URL) is None)

    # the front door over the printed entries: the addresses and token files are the stand-ins', everything else is as printed
    brains = {f"{n}-brain": fb.Brain(n) for n in plans}
    doors = []
    try:
        for b in brains.values():
            b.start(); b.pages["notes/secret"] = f"MARK-{b.name}"
        served_entries = []
        for i, entry in enumerate(entries):
            entry = dict(entry)
            if entry["kind"] == "brain":
                b = brains[entry["name"]]
                token = T / f"door-{i}.token"; token.write_text(b.token + "\n"); token.chmod(0o600)
                entry.update(url=b.url, health_url=b.server.url + "/healthz", token_file=str(token))
            else:
                entry.update(url="http://127.0.0.1:1/mcp", health_url="http://127.0.0.1:1/healthz")
            served_entries.append(entry)
        secret = T / "door-identity.key"; secret.write_text("identity-secret-0123456789\n"); secret.chmod(0o600)
        settled, _notes = fc.parse({"frontdoor": {"listen_port": 8999, "identity_header": fb.IDENT_HEADER, "identity_secret_file": str(secret), "members_file": str(MEMBERS),
                                                  "health_cache_seconds": 0, "backends": served_entries}})
        check("personal: the door reads the printed entries as two personal brains with no fault", sorted(b.name for b in settled.brains() if b.personal) == ["alice-brain", "bob-brain"]
              and fdconfig.personal_faults(settled) == [], fdconfig.personal_faults(settled))
        front, door = fdapp.build(settled)
        srv = fb.Server(fdapp.asgi_app(front, door)).start(); doors.append(srv)
        fdprov.MISS_RECHECK_SECONDS = 0

        async def read(who, board):
            async with fb.Client(fb.StreamableHttpTransport(srv.url + "/mcp", headers={fb.IDENT_HEADER: f"{who}@example.com", "authorization": "Bearer CALLER"}), mode="legacy") as c:
                try:
                    return True, await fb.call(c, "get_page", {"slug": "notes/secret", "board": board})
                except Exception as err:      # noqa: BLE001
                    return False, str(err)

        for who, other in (("alice", "bob"), ("bob", "alice")):
            ok, text = asyncio.run(read(who, who))
            check(f"personal: {who} reads their own brain through the door", ok and f"MARK-{who}" in text, text)
            before = len(brains[f"{other}-brain"].calls)
            ok, text = asyncio.run(read(who, other))
            check(f"personal: {who}'s read of {other}'s brain is refused and never reaches it", not ok and f"MARK-{other}" not in text and len(brains[f"{other}-brain"].calls) == before, text)
        ok, text = asyncio.run(read("zed", "alice"))
        check("personal: a member with no personal board reads nobody's", not ok and "MARK-" not in text, text)
        doc = json.loads(MEMBERS.read_text()); doc[holders["bob-brain"][0]]["boards"].append("alice-brain"); MEMBERS.write_text(json.dumps(doc))
        before = len(brains["alice-brain"].calls)
        ok, text = asyncio.run(read("bob", "alice"))
        check("personal: a second member written into the file later is served nothing, for the mark", not ok and "MARK-alice" not in text and len(brains["alice-brain"].calls) == before, text)
    finally:
        for x in doors: x.stop()
        for b in brains.values(): b.stop()


def part_minter():
    prog = T / "fake-gbrain"
    prog.write_text(FAKE_GBRAIN); prog.chmod(0o755)
    secret = "S3cretAdminPw" + "x" * 8
    url = f"postgresql://admin:{secret}@127.0.0.1:5999/brain_x"
    home = T / "minter-home"
    os.environ["FAKE_GBRAIN_SECRET"] = secret
    try:
        os.environ.pop("FAKE_GBRAIN_FAIL", None)
        tok = bc.GbrainMinter(str(prog)).mint("lab", url, home)
        cfg = json.loads((home / ".gbrain" / "config.json").read_text())
        check("minter: a token is returned and the admin's address is gone from gbrain's config, its other keys kept", tok.startswith("gbrain_") and "database_url" not in cfg and cfg.get("other") == 1, cfg)
        calls = [c.split()[:4] for c in (home / "calls").read_text().splitlines()]
        check("minter: the conversation archive is set off, before the token is made", ["config", "set", "transcripts.archive.enabled", "off"] in calls[:-1] and calls[-1][:2] == ["auth", "create"], calls)
        check("minter: the new brain is told not to have the app offer a page after a saved fact", ["notices", "mute", "entity_page_missing"] in calls, calls)
        args = (home / "init-args").read_text()
        check("minter: the new brain is made with embedding on, voyage-4 at 1024 dimensions", "--embedding-model voyage:voyage-4 --embedding-dimensions 1024 " in args and "--no-embedding" not in args, args)
        check("minter: no file under the brain's home holds the admin's password", secret not in "".join(f.read_text() for f in home.rglob("*") if f.is_file()))
        os.environ["FAKE_GBRAIN_FAIL"] = "1"
        e = raised(bc.GbrainMinter(str(prog)).mint, "lab", url, T / "minter-home2")
        msg = str(e)
        check("minter: a failure carries every line of gbrain's stderr, not the last one only", isinstance(e, bc.CreateError) and "rls_backfill_missing_tables failed: must be superuser" in msg
              and "detail: password is" in msg and "#internal_error" in msg and "apply-migrations failed (exit 3)" in msg, msg)
        check("minter: the failure text holds no password, no address and no token", secret not in msg and url not in msg and "gbrain_aaaa" not in msg and bc.MASK in msg and "***" not in msg, msg)
        check("minter: the admin's address is gone from the config after a failure too", "database_url" not in (T / "minter-home2" / ".gbrain" / "config.json").read_text())
        # note 1: a password with characters that are percent-encoded in the address is masked in its decoded form too (gbrain echoes the decoded text)
        from urllib.parse import quote
        odd = "p@ss/w:rd%41 +x"
        os.environ["FAKE_GBRAIN_SECRET"] = odd
        e = raised(bc.GbrainMinter(str(prog)).mint, "lab", f"postgresql://admin:{quote(odd, safe='')}@127.0.0.1:5999/brain_x", T / "minter-home3")
        msg = str(e)
        check("minter: a decoded password is masked in the error text, which says [masked secret]", isinstance(e, bc.CreateError) and odd not in msg and quote(odd, safe="") not in msg and "detail: password is " + bc.MASK in msg, msg)
        # note 2: a socket admin's address has no password; nothing is mis-parsed as one (the user name stays readable in gbrain's text) and the run goes through
        sockurl = "postgresql://postgres@:5999/brain_x?host=/run/pg"
        check("minter: a socket address, a TCP address without a password and one with a password parse as none, none and the password",
              bc._url_password(sockurl) == "" and bc._url_password("postgresql://admin@127.0.0.1:5999/d") == "" and bc._url_password("postgresql://u:a%40b@h:1/d") == "a%40b" and bc._url_password("postgresql://[::1") == "")
        os.environ["FAKE_GBRAIN_ROLE"] = "postgres"
        e = raised(bc.GbrainMinter(str(prog)).mint, "lab", sockurl, T / "minter-home4")
        check("minter: a socket admin's failure text keeps the user name (no password to mask) and holds no mask", isinstance(e, bc.CreateError) and "role postgres does not exist" in str(e) and bc.MASK not in str(e), e)
        os.environ.pop("FAKE_GBRAIN_ROLE", None); os.environ.pop("FAKE_GBRAIN_FAIL", None)
        tok = bc.GbrainMinter(str(prog)).mint("lab", sockurl, T / "minter-home5")
        check("minter: a socket admin's run makes a token", tok.startswith("gbrain_"), tok)
        # note 5: a run killed hard left database_url in the config; the next start removes it before gbrain runs, keeps the other keys, and leaves no part file
        home6 = T / "minter-home6"; (home6 / ".gbrain").mkdir(parents=True)
        (home6 / ".gbrain" / "config.json").write_text(json.dumps({"engine": "postgres", "database_url": f"postgresql://admin:{secret}@h:1/d", "other": 2}))
        (home6 / ".gbrain" / "config.json").chmod(0o640)
        tok = bc.GbrainMinter(str(prog)).mint("lab", url, home6)
        cfg6 = json.loads((home6 / ".gbrain" / "config.json").read_text())
        check("minter: a database_url left by a killed run is gone before gbrain init starts", tok.startswith("gbrain_") and not (home6 / "stale-seen").exists(), sorted(x.name for x in home6.iterdir()))
        check("minter: and gbrain's other keys stay, with no part file and the file's own mode", "database_url" not in cfg6 and cfg6.get("other") == 1 and not list((home6 / ".gbrain").glob(".bc-*"))
              and stat.S_IMODE((home6 / ".gbrain" / "config.json").stat().st_mode) == 0o640, cfg6)
        home7 = T / "minter-home7"; (home7 / ".gbrain").mkdir(parents=True)
        (home7 / ".gbrain" / "config.json").write_text(json.dumps({"database_url": "postgresql://admin:zz@h:1/d", "keep": 3}))
        bc._forget_database_address(home7)
        check("minter: the removal alone is atomic: the file is whole JSON without the key", json.loads((home7 / ".gbrain" / "config.json").read_text()) == {"keep": 3})
        (home7 / ".gbrain" / "config.json").write_text("{broken")
        bc._forget_database_address(home7)
        check("minter: a config that is not JSON is left as it is, no error", (home7 / ".gbrain" / "config.json").read_text() == "{broken")
    finally:
        os.environ.pop("FAKE_GBRAIN_FAIL", None); os.environ.pop("FAKE_GBRAIN_SECRET", None); os.environ.pop("FAKE_GBRAIN_ROLE", None)


def part_socket():
    """A server on a unix socket: gbrain's driver takes no socket folder in a URL (`?host=/dir` is sent to the server as a setting, `%2Fdir` is looked up as a name, and a URL with a user and no
    host is refused as an invalid URL), so the address is `postgresql:///<db>` and the folder, port, user and password travel as PGHOST, PGPORT, PGUSER and PGPASSWORD."""
    sock = "/run/postgresql"
    srv = bc.PsqlServer(bc.ServerSettings(host=sock, port=5434, admin_user="boards_admin"))
    check("socket: the login's address holds no host, no user and no password; the environment holds the folder, port, user and the password given",
          srv.address("brain_x", "brain_x") == "postgresql:///brain_x" and srv.env("brain_x") == {"PGHOST": sock, "PGPORT": "5434", "PGUSER": "brain_x"}
          and srv.env("brain_x", "pw") == {"PGHOST": sock, "PGPORT": "5434", "PGUSER": "brain_x", "PGPASSWORD": "pw"}, (srv.address("brain_x", "brain_x"), srv.env("brain_x")))
    pwf = T / "sock-admin.pw"; pwf.write_text("adm-pw\n"); pwf.chmod(0o600)
    withpw = bc.PsqlServer(bc.ServerSettings(host=sock, port=5434, admin_user="boards_admin", admin_password_file=str(pwf)))
    check("socket: an admin with a password file passes it in PGPASSWORD, never in the address", withpw.admin_address("brain_x") == "postgresql:///brain_x" and withpw.admin_env()["PGPASSWORD"] == "adm-pw"
          and "adm-pw" not in withpw.admin_address("brain_x"))
    tcp = bc.PsqlServer(bc.ServerSettings(host="db.example", port=5434, admin_user="boards_admin"))
    check("socket: a server reached by host and port keeps its address and needs no environment", tcp.address("brain_x", "brain_x") == "postgresql://brain_x@db.example:5434/brain_x" and tcp.env("brain_x", "pw") == {}
          and tcp.admin_env() == {})
    # the minter hands the environment to gbrain and nothing of the caller's PG variables
    prog = T / "fake-gbrain-sock"
    prog.write_text(FAKE_GBRAIN); prog.chmod(0o755)
    os.environ["PGHOST"] = "caller-host"
    try:
        os.environ.pop("FAKE_GBRAIN_FAIL", None)
        home = T / "sock-home"
        tok = bc.GbrainMinter(str(prog)).mint("lab", "postgresql:///brain_x", home, {"PGHOST": sock, "PGPORT": "5434", "PGUSER": "boards_admin", "PGPASSWORD": "adm-pw"})
        check("socket: gbrain init sees the folder, port, user and a password, and not the caller's PGHOST", tok.startswith("gbrain_") and (home / "pg-seen").read_text() == f"{sock}|5434|boards_admin|set", (home / "pg-seen").read_text())
        tok = bc.GbrainMinter(str(prog)).mint("lab", "postgresql://admin:x@127.0.0.1:5999/d", T / "sock-home2")
        check("socket: with no environment given, gbrain sees no PG variable of the caller's", (T / "sock-home2" / "pg-seen").read_text() == "|||", (T / "sock-home2" / "pg-seen").read_text())
        os.environ["FAKE_GBRAIN_FAIL"] = "1"; os.environ["FAKE_GBRAIN_SECRET"] = "adm-pw"
        e = raised(bc.GbrainMinter(str(prog)).mint, "lab", "postgresql:///brain_x", T / "sock-home3", {"PGHOST": sock, "PGPORT": "5434", "PGUSER": "boards_admin", "PGPASSWORD": "adm-pw"})
        check("socket: a failure text holds no PGPASSWORD value", isinstance(e, bc.CreateError) and "adm-pw" not in str(e) and bc.MASK in str(e), e)
    finally:
        for k in ("PGHOST", "FAKE_GBRAIN_FAIL", "FAKE_GBRAIN_SECRET"):
            os.environ.pop(k, None)
    # the whole run against a socket stand-in: the brain's env file, the minter's environment
    shutil.rmtree(BOARDS, ignore_errors=True); reset_members()
    fake = Fake(); fake.sock_env = {"PGHOST": sock, "PGPORT": "5434"}
    minted = len(MINT.calls)
    make(fake=fake)
    home = BOARDS / "lab"; login = "brain_" + "a" * 32
    pw = (home / "secrets/brain-db.password").read_text().strip()
    envtext = (home / "secrets/brain.env").read_text()
    check("socket: brain.env holds the address and the socket's variables, 0600, with the login's password", envtext == f"GBRAIN_DATABASE_URL=postgresql://{login}:{pw}@127.0.0.1:5999/{login}\nPGHOST={sock}\nPGPORT=5434\nPGUSER={login}\nPGPASSWORD={pw}\n" + bc.VOYAGE_PLACEHOLDER
          and stat.S_IMODE((home / "secrets/brain.env").stat().st_mode) == 0o600, envtext.replace(pw, "<pw>"))
    check("socket: the minter was given the admin's environment", MINT.envs[minted] == {"PGHOST": sock, "PGPORT": "5434", "PGUSER": "admin", "PGPASSWORD": "A" * 20}, MINT.envs[minted:])
    check("socket: a value with a space or a quote is quoted for systemd", bc._env_file("u", {"PGHOST": '/a b/"c"'}) == 'GBRAIN_DATABASE_URL=u\nPGHOST="/a b/\\"c\\""\n' + bc.VOYAGE_PLACEHOLDER and bc._env_file("u", {}) == "GBRAIN_DATABASE_URL=u\n" + bc.VOYAGE_PLACEHOLDER)


def part_handover_text():
    # notes 3 and 4, without a server: the hand-over SQL names every kind of object, in any non-system schema, and skips extension members on purpose
    sql = bc._HAND_OVER
    for kind in ("ALTER TABLE", "ALTER SEQUENCE", "ALTER VIEW", "ALTER MATERIALIZED VIEW", "ALTER FUNCTION", "ALTER PROCEDURE", "ALTER AGGREGATE", "ALTER TYPE", "ALTER SCHEMA %I"):
        check(f"hand_over text: it hands over with {kind}", kind in sql, kind)
    check("hand_over text: no relation loop is limited to the public schema", "schemaname = 'public'" not in sql and "nspname = 'public'" in sql and sql.count("'pg_catalog', 'information_schema', 'pg_toast'") >= 8)
    for kind, anchor in (("function", "p.prokind = 'f'"), ("procedure", "p.prokind = 'p'"), ("aggregate", "p.prokind = 'a'"), ("type", "t.typtype IN"), ("sequence", "c.relkind = 'S'"), ("schema", "pg_get_userbyid(n.nspowner)")):
        loop = next(ln for ln in sql.split("\n  FOR ") if anchor in ln)
        check(f"hand_over text: the {kind} loop leaves extension members to the admin", "deptype" in loop and "'e'" in loop, loop)
    out = sql.replace("@WHO@", bc._SQL_OWNER).replace("@LOGIN@", bc._lit("brain_x"))
    check("hand_over text: both placeholders are filled", "@" not in out)


# ---------------------------------------------------------------- the real server, when one can be started
def find_pg():
    for d in [*(os.environ.get("PATH", "").split(":")), *sorted(pathlib.Path("/usr/lib/postgresql").glob("*/bin"), reverse=True)]:
        if d and os.path.exists(os.path.join(d, "initdb")) and os.path.exists(os.path.join(d, "pg_ctl")):
            return str(d)
    return None


def part_psql():
    bindir = find_pg()
    psql = shutil.which("psql") or (os.path.join(bindir, "psql") if bindir and os.path.exists(os.path.join(bindir, "psql")) else None)
    if not bindir or not psql or os.geteuid() == 0:
        print("skipped: no PostgreSQL server can be started here (initdb, pg_ctl and psql, not as root); PsqlServer is covered by the stand-in only")
        return
    data = T / "pgdata"
    sock = pathlib.Path(_scratch.mkdtemp("bcpg-", short=True))      # a unix socket path is limited to 107 bytes: a CI runner's TMPDIR is longer than that, so the socket folder is under /tmp
    port = 54000 + os.getpid() % 900
    run = lambda *a, **k: subprocess.run(a, capture_output=True, text=True, **k)
    r = run(os.path.join(bindir, "initdb"), "-D", str(data), "-U", "postgres", "-A", "trust", "--no-sync")
    check("psql: the throwaway server is initialised", r.returncode == 0, r.stderr[-400:])
    if r.returncode:
        return
    started = False
    try:
        r = run(os.path.join(bindir, "pg_ctl"), "-D", str(data), "-w", "-t", "60", "-l", str(T / "pg.log"), "-o", f"-c listen_addresses='' -c unix_socket_directories={sock} -p {port} -c fsync=off", "start")
        started = r.returncode == 0
        check("psql: the throwaway server starts", started, (r.stderr + r.stdout)[-400:] + (T / "pg.log").read_text()[-400:] if (T / "pg.log").exists() else "")
        if not started:
            return
        srv = bc.PsqlServer(bc.ServerSettings(host=str(sock), port=port, admin_user="postgres", psql=psql))
        a, b = "brain_" + "1" * 32, "brain_" + "2" * 32
        check("psql: nothing exists at first", srv.state(a, a) == (False, False))
        srv.create(a, a, "lab", "p" * 32)
        srv.create(a, a, "lab", "p" * 32)
        srv.create(b, b, "other", "q" * 32)
        check("psql: login and database are there after two creates", srv.state(a, a) == (True, True) and srv.state(b, b) == (True, True))

        def q(sql):
            return run(psql, "-X", "-tA", "-h", str(sock), "-p", str(port), "-U", "postgres", "-d", "postgres", "-c", sql).stdout.strip()
        check("psql: the board's name is the comment", q(f"SELECT shobj_description(oid, 'pg_database') FROM pg_database WHERE datname = '{a}'") == "lab")
        check("psql: the login owns its database", q(f"SELECT pg_get_userbyid(datdba) FROM pg_database WHERE datname = '{a}'") == a)
        check("psql: its own login may connect, the other board's may not", q(f"SELECT has_database_privilege('{a}', '{a}', 'CONNECT')") == "t"
              and q(f"SELECT has_database_privilege('{b}', '{a}', 'CONNECT')") == "f")
        check("psql: the address has no password", "p" * 32 not in srv.address(a, a) and srv.address(a, a) == f"postgresql:///{a}" and srv.env(a, "p" * 32) == {"PGHOST": str(sock), "PGPORT": str(port), "PGUSER": a, "PGPASSWORD": "p" * 32})
        srv.drop(a, a)
        check("psql: drop takes both away and the other board stays", srv.state(a, a) == (False, False) and srv.state(b, b) == (True, True))
        srv.drop(a, a)
        e = raised(bc.PsqlServer(bc.ServerSettings(host=str(sock), port=port, admin_user="nobody-here", psql=psql)).create, "x" + a, "x" + a, "lab", "s" * 32)
        check("psql: an error is a BrainServerError and never holds the password", isinstance(e, bc.BrainServerError) and "s" * 32 not in str(e), e)
        e = raised(bc.PsqlServer(bc.ServerSettings(host=str(sock), port=port + 1, admin_user="postgres", psql=psql)).state, a, a)
        check("psql: a port with no server is a BrainServerError", isinstance(e, bc.BrainServerError), e)
        e = raised(bc.PsqlServer(bc.ServerSettings(host=str(sock), port=port, admin_user="postgres", psql="/no/such/psql")).state, a, a)
        check("psql: a missing program is a BrainServerError", isinstance(e, bc.BrainServerError) and "not found" in str(e), e)
        # the admin's address: user and port in it, a password only when a file names one
        pwf = T / "admin.pw"; pwf.write_text("p@ss/word\n"); pwf.chmod(0o600)
        withpw = bc.PsqlServer(bc.ServerSettings(host="db.example", port=5434, admin_user="boards_admin", admin_password_file=str(pwf))).admin_address("brain_x")
        check("psql: the admin address carries the password, percent-encoded", withpw == "postgresql://boards_admin:p%40ss%2Fword@db.example:5434/brain_x", withpw)
        check("psql: a socket admin address is the form gbrain's driver takes (no host in it), the folder, port and user in the environment",
              srv.admin_address("d") == "postgresql:///d" and srv.admin_env() == {"PGHOST": str(sock), "PGPORT": str(port), "PGUSER": "postgres"}, (srv.admin_address("d"), srv.admin_env()))
        # hand_over: objects the admin made belong to the board's login after it, and the login can use them
        c = "brain_" + "3" * 32
        srv.create(c, c, "hand", "r" * 32)
        sup = lambda sql: run(psql, "-X", "-tA", "-v", "ON_ERROR_STOP=1", "-h", str(sock), "-p", str(port), "-U", "postgres", "-d", c, "-c", sql)
        made = sup("CREATE TABLE pages (id serial PRIMARY KEY, body text); CREATE TABLE notes (id int GENERATED ALWAYS AS IDENTITY PRIMARY KEY, t text); "
                   "CREATE VIEW page_view AS SELECT id FROM pages; CREATE FUNCTION f1() RETURNS int LANGUAGE sql AS 'select 1'; "
                   "CREATE MATERIALIZED VIEW mv AS SELECT id FROM pages;")
        check("psql: the admin made tables, a view, a function", made.returncode == 0, made.stderr)
        mine = lambda sql: run(psql, "-X", "-tA", "-h", str(sock), "-p", str(port), "-U", c, "-d", c, "-c", sql)
        check("psql: before hand_over the board's login is refused", mine("SELECT count(*) FROM pages").returncode != 0)
        srv.hand_over(c, c)
        srv.hand_over(c, c)
        owners = sup("SELECT DISTINCT pg_get_userbyid(relowner) FROM pg_class WHERE relnamespace = 'public'::regnamespace AND relkind IN ('r','S','v','m')").stdout.split()
        check("psql: after hand_over (twice) every table, sequence and view is the login's", owners == [c], owners)
        check("psql: and so is the function and the schema", sup("SELECT pg_get_userbyid(proowner) FROM pg_proc WHERE proname = 'f1'").stdout.strip() == c
              and sup("SELECT pg_get_userbyid(nspowner) FROM pg_namespace WHERE nspname = 'public'").stdout.strip() == c)
        use = mine("INSERT INTO pages (body) VALUES ('x'); INSERT INTO notes (t) VALUES ('y'); SELECT count(*) FROM page_view; REFRESH MATERIALIZED VIEW mv")
        check("psql: the login reads, writes and refreshes after hand_over, and is no superuser", use.returncode == 0
              and mine("SELECT rolsuper OR rolbypassrls FROM pg_roles WHERE rolname = current_user").stdout.strip() == "f", use.stderr)
        # notes 3 and 4: a schema the brain makes besides public, with every kind of object in it, goes to the login too; an extension's members stay with the admin
        d = "brain_" + "4" * 32
        srv.create(d, d, "kinds", "r" * 32)
        ext = next((x for x in ("pg_trgm", "hstore", "citext") if q(f"SELECT count(*) FROM pg_available_extensions WHERE name = '{x}'") == "1"), "")
        sup_d = lambda sql: run(psql, "-X", "-tA", "-v", "ON_ERROR_STOP=1", "-h", str(sock), "-p", str(port), "-U", "postgres", "-d", d, "-c", sql)
        made = sup_d("CREATE SCHEMA extra; CREATE TABLE extra.t1 (id serial PRIMARY KEY, c text); CREATE SEQUENCE extra.s1; CREATE VIEW extra.v1 AS SELECT id FROM extra.t1; "
                     "CREATE TYPE extra.mood AS ENUM ('a','b'); CREATE DOMAIN extra.posint AS int CHECK (VALUE > 0); CREATE TYPE extra.pair AS (x int, y int); CREATE TYPE extra.fr AS RANGE (subtype = float8); "
                     "CREATE FUNCTION extra.f2(int) RETURNS int LANGUAGE sql AS 'select $1'; CREATE PROCEDURE extra.p1() LANGUAGE sql AS 'select 1'; "
                     "CREATE AGGREGATE extra.agg1(int) (sfunc = int4pl, stype = int4, initcond = '0'); CREATE AGGREGATE extra.agg0(*) (sfunc = int8inc, stype = int8, initcond = '0'); "
                     + (f"CREATE EXTENSION {ext};" if ext else ""))
        check("psql: the admin made a second schema with a table, sequence, view, types, function, procedure and aggregates", made.returncode == 0, made.stderr)
        srv.hand_over(d, d)
        srv.hand_over(d, d)
        left = sup_d("SELECT 'rel ' || c.relname FROM pg_class c WHERE c.relnamespace = 'extra'::regnamespace AND c.relkind IN ('r','S','v','m','c') AND c.relowner <> (SELECT oid FROM pg_roles WHERE rolname = current_database()) "
                     "UNION ALL SELECT 'proc ' || proname FROM pg_proc WHERE pronamespace = 'extra'::regnamespace AND proowner <> (SELECT oid FROM pg_roles WHERE rolname = current_database()) "
                     "UNION ALL SELECT 'type ' || typname FROM pg_type WHERE typnamespace = 'extra'::regnamespace AND typtype IN ('e','d','r','m') AND typowner <> (SELECT oid FROM pg_roles WHERE rolname = current_database()) "
                     "UNION ALL SELECT 'schema extra' FROM pg_namespace WHERE nspname = 'extra' AND nspowner <> (SELECT oid FROM pg_roles WHERE rolname = current_database())")
        check("psql: after hand_over every object of the non-public schema, types and aggregates included, is the login's", left.returncode == 0 and left.stdout.strip() == "", left.stdout + left.stderr)
        if ext:
            kept = sup_d(f"SELECT count(*) FROM pg_proc p JOIN pg_depend dd ON dd.objid = p.oid AND dd.deptype = 'e' JOIN pg_extension e ON e.oid = dd.refobjid AND e.extname = '{ext}' WHERE pg_get_userbyid(p.proowner) = 'postgres'")
            check("psql: members of an extension stay with the admin on purpose, and hand_over did not fail on them", kept.returncode == 0 and int(kept.stdout.strip() or 0) > 0, kept.stdout + kept.stderr)
        else:
            print("note: this server has no pg_trgm, hstore or citext; the extension skip is pinned by the SQL text only")
        srv.drop(d, d)
        srv.drop(c, c)
        # prepare: the vector extension when this server has it
        has_vector = q("SELECT count(*) FROM pg_available_extensions WHERE name = 'vector'") == "1"
        if has_vector:
            srv.create(c, c, "ext", "r" * 32)
            srv.prepare(c); srv.prepare(c)
            check("psql: prepare makes the vector extension, twice", sup("SELECT extname FROM pg_extension WHERE extname = 'vector'").stdout.strip() == "vector")
            srv.drop(c, c)
        else:
            print("skipped: the pgvector prepare check (this server has no pgvector); the stand-in covers it")
            e = raised(srv.prepare, "no_such_db")
            check("psql: prepare on a missing database is a BrainServerError", isinstance(e, bc.BrainServerError), e)

        class NoVector(bc.PsqlServer):
            def prepare(self, database):
                if has_vector:
                    super().prepare(database)
        # the whole command on the real server
        shutil.rmtree(BOARDS, ignore_errors=True); reset_members()
        st = bc.Settings(str(BOARDS), str(MEMBERS), bc.ServerSettings(host=str(sock), port=port, admin_user="postgres", psql=psql))
        make(st=st, fake=NoVector(st.server), ident=lambda: "9" * 32)
        again = bc.make_plan(st, bc.Request("lab", ("alice@example.com", "bob@example.com"), 8051), bc.PsqlServer(st.server))
        check("psql: the command's run on the real server is complete and a repeat is done", again.done and again.login == "brain_" + "9" * 32, states(again))
        # a board attached to an existing brain, on the real server: the run and its repeat make no login or database, and the server's own are as they were
        held = bc.PsqlServer(st.server)
        ext_login = "brain_" + "8" * 32
        url_req = bc.Request("ext", ("alice@example.com", "bob@example.com"), 8071, "", 0, "shared", "http://127.0.0.1:3002/mcp")
        for _run in ("run", "repeat"):
            plan = bc.make_plan(st, url_req, held, lambda: "8" * 32, MINT)
            bc.apply(plan, st, url_req, held, lambda p: render(p, url_req), pathlib.Path(STACK), lambda m: None, MINT)
        check("psql: a board with --brain-url, run and repeated, makes no login or database, and the other board's stay", held.state(ext_login, ext_login) == (False, False)
              and held.state("brain_" + "9" * 32, "brain_" + "9" * 32) == (True, True) and bc.make_plan(st, url_req, held, lambda: "8" * 32, MINT).done
              and not (BOARDS / "ext/secrets/brain-db.password").exists(), states(plan))
    finally:
        if started:
            run(os.path.join(bindir, "pg_ctl"), "-D", str(data), "-m", "immediate", "-w", "stop")


def part_rules_owner():
    """The new board's RULES.md names the board's own user (its admin, the first --member), never the front door's first member."""
    door_first = cli.board_files.__globals__["load_config"](OWNER_CFG)
    from stackshot.core import members as _members
    other = _members.build(door_first)[0].name
    cases = (("a display_name", {"pat@one.example": {"boards": ["main"], "emails": ["pat@one.example"], "display_name": "Pat Quill"}}, "pat@one.example", "Pat Quill"),
             ("a member key that is a name", {"pat": {"boards": ["main"], "emails": ["pat@one.example"]}}, "pat@one.example", "pat"),
             ("a member keyed by address", {"sam.lee@example.com": {"boards": ["main"], "emails": ["sam.lee@example.com"]}}, "sam.lee@example.com", "sam-lee"),
             ("an address no member holds yet", {}, "new.one@example.com", "new-one"),
             ("a key with line breaks", {"pat\n## Extra\n- line": {"boards": ["main"], "emails": ["pat@one.example"]}}, "pat@one.example", "pat ## Extra - line"),
             ("a display_name with control characters", {"pat": {"boards": ["main"], "emails": ["pat@one.example"], "display_name": "Pat\x1b\x00Quill"}}, "pat@one.example", "Pat Quill"),
             ("a one-letter address", {}, "a@example.com", "the owner"),
             ("a punctuation-only address", {}, "_+_@example.com", "the owner"),
             ("a non-Latin address key", {"\uae40@example.com": {"boards": ["main"], "emails": ["kim@example.com"]}}, "kim@example.com", "the owner"))
    for label, extra, address, want in cases:
        shutil.rmtree(BOARDS, ignore_errors=True)
        MEMBERS.write_text(json.dumps({"zed": {"boards": ["main"], "emails": ["zed@example.com"]}, **extra}), encoding="utf-8"); MEMBERS.chmod(0o640)
        make(members=(address,), fake=Fake())
        rules = (BOARDS / "lab/data/RULES.md").read_text()
        check(f"rules: {label}: the board is the own user's", f"The board is {want}'s coordination board." in rules and f"a decision {want} must make" in rules, (other, rules[:400]))
        check(f"rules: {label}: no address is written", "@" not in rules, rules[:400])
    # a members file that cannot be used does not stop the board being made: the command says so at the member step and the board stays
    for label, broken in (("missing", None), ("invalid", "{")):
        shutil.rmtree(BOARDS, ignore_errors=True); MEMBERS.unlink(missing_ok=True)
        if broken:
            MEMBERS.write_text(broken, encoding="utf-8"); MEMBERS.chmod(0o640)
        try:
            code, out = run_cli("ext", "alice@example.com", "--port", "8071", "--brain-url", "http://127.0.0.1:3002/mcp", "--yes", server=Fake())
        except Exception as e:      # noqa: BLE001
            code, out = None, f"{type(e).__name__}: {e}"
        check(f"rules: {label} members file: a clean refusal that keeps the board", code == 1 and "the board is made, run the command again" in out and (BOARDS / "ext/data/RULES.md").exists(), (code, out))
    reset_members()


def part_personal_rerun():
    """A repeat never changes a board's kind: a personal board (by its config, or recorded and not hosted) takes no second member from a request that says shared, and a refusal writes nothing."""
    shutil.rmtree(BOARDS, ignore_errors=True); shutil.rmtree(T / "store", ignore_errors=True); reset_members()
    owner = OWNER_CFG.read_text()
    served = '\n[board_create.brain_server]\nhost = "127.0.0.1"\nport = 5999\nadmin_user = "admin"\n'
    if served not in owner:
        OWNER_CFG.write_text(owner + served)
    fake = Fake()
    record = BOARDS / "solo/data/board-data/project-record.json"

    def refused(label, want, *argv):
        for extra in ((), ("--yes",)):
            snap, mem = tree(BOARDS), MEMBERS.read_bytes()
            code, out = run_cli(*argv, *extra, server=fake)
            check(f"rerun: {label}{' with --yes' if extra else ' dry run'} is refused, says what to do and writes nothing",
                  code == (1 if extra else 2) and want in out and tree(BOARDS) == snap and MEMBERS.read_bytes() == mem, (code, out))

    try:
        mine = ("solo", "alice@example.com", "--port", "8051")
        code, out = run_cli(*mine, "--kind", "personal", "--yes", server=fake)
        check("rerun: the personal board is made", code == 0 and record.exists(), (code, out))
        record.unlink()      # a board from before its agents went on record: a refused run must not write them
        theirs = ("solo", "mallory@example.com", "--port", "8051")
        refused("another address with no --kind", "--kind personal", *theirs)
        refused("another address with --kind shared", "--kind personal", *theirs, "--kind", "shared")
        refused("another address with --kind personal", "exactly one member", *theirs, "--kind", "personal")
        refused("both addresses with no --kind", "--kind personal", "solo", "alice@example.com", "mallory@example.com", "--port", "8051")
        refused("its own member with no --kind", "--kind personal", *mine)
        code, out = run_cli(*mine, "--kind", "personal", "--yes", server=fake)
        check("rerun: its own member with --kind personal goes on as before", code == 0 and record.exists(), (code, out))

        team = ("team", "bob@example.com", "--port", "8061")
        code, out = run_cli(*team, "--yes", server=fake)
        check("rerun: the shared board is made", code == 0, (code, out))
        refused("a shared board asked for as personal", "leave --kind personal out", *team, "--kind", "personal")
        code, out = run_cli("team", "bob@example.com", "carol@example.com", "--port", "8061", "--yes", server=fake)
        held = json.loads(MEMBERS.read_text())
        check("rerun: a shared board still takes another member", code == 0 and "team" in held.get("carol@example.com", {}).get("boards", []), (code, out))

        MEMBERS.write_text(json.dumps({"dana": {"boards": ["later"], "emails": ["dana@example.com"], "unhosted": ["later"]}}), encoding="utf-8")
        refused("a recorded, not hosted personal board for another address with no --kind", "--kind personal", "later", "mallory@example.com", "--port", "8071")
        code, out = run_cli("later", "dana@example.com", "--port", "8071", "--kind", "personal", "--yes", server=fake)
        check("rerun: a recorded personal board is made for its own member", code == 0 and (BOARDS / "later/stackshot.toml").exists(), (code, out))
    finally:
        OWNER_CFG.write_text(owner)
        reset_members()


def part_agents():
    """A new personal board has its two agents on record; a shared or a no-agent board has none; a repeat or a record already there changes nothing; a name another board holds is refused."""
    from stackshot.core import board_fields as bf
    from stackshot.fleet import sessions_registry as bc_registry
    shutil.rmtree(BOARDS, ignore_errors=True); shutil.rmtree(T / "store", ignore_errors=True); reset_members()
    st = settings()

    fake = Fake()      # one database server for every board here, so a repeat finds its login

    def made(name, port, ident, kind="personal"):
        req = bc.Request(name, (f"{name}@example.com",), port, "", 0, kind)
        plan = bc.make_plan(st, req, fake, lambda: ident * 32, MINT)
        bc.apply(plan, st, req, fake, lambda p: render(p, req), pathlib.Path(STACK), lambda m: None, MINT)
        return plan

    def record(name):
        return BOARDS / name / "data/board-data/project-record.json"

    plan = made("alice", 8051, "a")
    got = bf.read_file(record("alice"))
    check("agents: a new personal board has its front and back on record", (got.get("front"), got.get("back")) == ("alice-cos", "alice-cos-back"), got)
    check("agents: the plan names them", "alice-cos-back" in bc.render_plan(plan), bc.render_plan(plan))
    # the board's own server reads them: what is for the front goes to the back, and the member's first item (filed by their app, with no agent running) is accepted
    pages = BOARDS / "alice/data/pages/projects"
    pages.mkdir(parents=True, exist_ok=True)
    (pages / "passport.md").write_text("---\ntitle: Passport\ntype: project\n---\n\n# Passport\n", encoding="utf-8")
    code = ("from stackshot.fleet import front_door as f; print(f.door_for('alice-cos'))\n"
            "from stackshot.web import server\n"      # installs the create's hooks
            "from stackshot.service import create\n"
            "print(create.create_item(subject='[todo] Renew the passport', description='- Goal: The passport is renewed.', project='projects/passport', owner='alice', mover='alice', next='alice: draft the renewal form'))\n")
    r = subprocess.run([sys.executable, "-c", code], cwd=STACK, env={**os.environ, "STACKSHOT_CONFIG": str(BOARDS / "alice/stackshot.toml"), "PYTHONPATH": STACK}, capture_output=True, text=True, timeout=120)
    check("agents: on the board's own config a line for the front goes to the back", r.stdout.splitlines()[:1] == ["alice-cos-back"], r.stdout + r.stderr)
    check("agents: an item is still accepted while neither runs", r.returncode == 0 and "alice#" in r.stdout, r.stdout + r.stderr)

    before = record("alice").read_bytes()
    again = made("alice", 8051, "a")
    check("agents: a repeat changes nothing and has nothing to do", again.done and record("alice").read_bytes() == before, bc.render_plan(again))
    own = json.dumps({"schema": 1, "board": {"front": "mine", "back": "mine-back"}})
    record("alice").write_text(own, encoding="utf-8")
    made("alice", 8051, "a")
    check("agents: a record already there is left as it is", record("alice").read_text() == own)

    made("lab", 8061, "b", "shared")
    check("agents: a shared board has none", not record("lab").exists())
    quiet = bc.make_plan(st, bc.Request("pat", ("pat@example.com",), 8071, "", 0, "personal", no_agent=True), fake, lambda: "c" * 32, MINT)
    check("agents: a no-agent board has none", "agents on record" not in [ln.what for ln in quiet.lines], bc.render_plan(quiet))

    # the board's own config decides, not the request: a no-agent or a shared board that is there never gets the two agents
    def rerun(name, port, ident, kind):
        plan = made(name, port, ident, kind)
        return "agents on record" in [ln.what for ln in plan.lines], record(name).exists()

    made("pat", 8071, "c")      # then made a no-agent board by its config, as `--no-agent` writes it
    record("pat").unlink()
    cfg = BOARDS / "pat/stackshot.toml"
    cfg.write_text(re.sub(r"(?m)^agents = true\b", "agents = false", cfg.read_text(), count=1), encoding="utf-8")
    check("agents: the test's board says it runs no agent", tomllib.loads(cfg.read_text())["board"]["agents"] is False)
    got = rerun("pat", 8071, "c", "personal")
    check("agents: a no-agent board rerun without --no-agent gets none", got == (False, False), got)
    e = raised(made, "lab", 8061, "b", "personal")
    check("agents: a shared board rerun as personal is refused and gets none", isinstance(e, bc.CreateError) and not record("lab").exists(), e)

    # a record that is there is shown as it is
    for label, text in (("an empty file", ""), ("a record with no front", '{"schema": 1, "projects": {}}')):
        record("alice").write_text(text, encoding="utf-8")
        line = next(ln.where for ln in made("alice", 8051, "a").lines if ln.what == "agents on record")
        check(f"agents: the plan says {label} names no front or back", "it names no front or back" in line and "alice-cos" not in line and record("alice").read_text() == text, line)

    # a name another board holds: on the home instance, or on another board of the folder
    main_record = T / "store/project-record.json"
    for label, path, doc in (("the home instance lists it as an agent", main_record, {"schema": 1, "projects": {"projects/x": {"agents": {"Carol-cos": {}}}}, "pending_agents": {"Carol-cos": {"project": "projects/x"}}}),
                             ("another board's record names it as its back", record("lab"), {"schema": 1, "board": {"back": "carol-cos-back"}})):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(doc), encoding="utf-8")
        e = raised(made, "carol", 8081, "d")
        check(f"agents: refused when {label}, and nothing is made", isinstance(e, bc.CreateError) and "already has an agent named" in str(e) and not (BOARDS / "carol").exists(), e)
        path.unlink()

    def refused(label, path, text, say):
        path.parent.mkdir(parents=True, exist_ok=True)
        before = path.read_bytes() if path.exists() else None
        path.write_text(text, encoding="utf-8")
        e = raised(made, "carol", 8081, "d")
        check(f"agents: refused when {label}, and nothing is made", isinstance(e, bc.CreateError) and say in str(e) and not (BOARDS / "carol").exists(), e)
        if before is None:
            path.unlink()
        else:
            path.write_bytes(before)

    roles = json.dumps({"sessions": {"carol-cos": {"role": "worker"}}})
    refused("another board's roles file holds it", BOARDS / "lab/state/roles-own.json", roles, "already has an agent named")
    refused("the home instance's roles file holds it", T / "state/roles-own.json", roles, "already has an agent named")
    refused("another board's roles file cannot be read", BOARDS / "lab/state/roles-own.json", "{", "cannot be read")
    refused("another board's record is half written", record("lab"), '{"schema": 1, "bo', "cannot be read")
    refused("the home instance's record is half written", main_record, '{"schema": 1, "bo', "cannot be read")
    refused("another board's config does not parse", BOARDS / "lab/stackshot.toml", "[paths\n", "cannot be read")
    for key in ("audit_agent", "builder"):
        refused(f"another board holds it as its {key} only", record("lab"), json.dumps({"schema": 1, "board": {key: "carol-cos"}}), "already has an agent named")
    refused("an archived project lists it", record("lab"), json.dumps({"schema": 1, "projects": {"projects/y": {"status": "archived", "agents": {"carol-cos-back": {}}}}}), "already has an agent named")

    # a project-less agent of the registry, another board's row and the main board's own (the local copy of the table)
    from stackshot.registry import agents as ra, connect
    real = connect.settings, ra.own_board
    connect.settings, ra.own_board = (lambda: object()), (lambda: "main")
    try:
        for label, doc in (("another board holds it with no project", {"agents": [], "far": {"carol-cos": "lab"}}), ("the main board holds it with no project", {"agents": ["carol-cos"], "far": {}})):
            refused(label, T / "state" / ra.COPY_FILE, json.dumps({"board": "main", "rows": {}, "saved_at": time.time(), **doc}), "with no project")
    finally:
        connect.settings, ra.own_board = real

    # a session renamed to the name, which a board still lists under its old one: the command itself asks the session registry (a process of its own, so only the command's imports count)
    registry = T / "sala/a/session-registry.json"
    registry.parent.mkdir(parents=True, exist_ok=True)
    sid = "0f0f0f0f-1111-2222-3333-444444444444"
    registry.write_text(json.dumps({"schema": 1, "sessions": {sid: {"id": sid, "name": "Carol-cos", "aliases": ["earlier"], "state": "live"}}}), encoding="utf-8")
    main_record.write_text(json.dumps({"schema": 1, "projects": {"projects/x": {"agents": {"earlier": {}}}}}), encoding="utf-8")
    command = ["board-create", "carol", "carol@example.com", "--port", "8081", "--brain-port", "8082", "--kind", "personal"]
    r = subprocess.run([sys.executable, "-m", "stackshot", *command], cwd=STACK, env={**os.environ, "PYTHONPATH": STACK}, capture_output=True, text=True, timeout=120)
    out = r.stdout + r.stderr
    check("agents: refused when a board lists the session under its earlier name", r.returncode != 0 and "already has an agent named carol-cos (listed as earlier)" in out and not (BOARDS / "carol").exists(), out)
    main_record.unlink()

    # a front another board stores, whose session has been renamed since
    record("lab").write_text(json.dumps({"schema": 1, "board": {"front": "carol-cos"}, "board_ids": {"front": {"id": sid, "name": "carol-cos"}}}), encoding="utf-8")
    registry.write_text(json.dumps({"schema": 1, "sessions": {sid: {"id": sid, "name": "renamed", "aliases": ["carol-cos"], "state": "live"}}}), encoding="utf-8")
    bc_registry.reset()
    e = raised(made, "carol", 8081, "d")
    check("agents: refused when a stored front has been renamed since", isinstance(e, bc.CreateError) and "already has an agent named" in str(e) and not (BOARDS / "carol").exists(), e)
    record("lab").unlink()
    registry.unlink()


try:
    for part in (part_name, part_plan, part_run, part_runnable, part_repeat, part_existing_member, part_voyage, part_refusals, part_failures, part_cli, part_existing_brain, part_personal, part_agents, part_personal_rerun, part_minter, part_socket, part_handover_text, part_psql, part_rules_owner):
        try:
            part()
        except Exception:      # noqa: BLE001
            check(f"{part.__name__} ran to its end", False, traceback.format_exc()[-1500:])
finally:
    pass

print(f"{len(ran) - len(fails)}/{len(ran)} checks passed")
sys.exit(1 if fails else 0)
