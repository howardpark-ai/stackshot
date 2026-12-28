"""Scenario test for a personal board for every account (core/personal_boards.py, cli.py cmd_board_personal, the `personal_board_due` line of core/invites.py; docs/front-door.md, *Creating a board*).
Offline and hermetic: real files in a scratch folder, example.com addresses, a stand-in for the database server and the token minter (as tests/board_create_scenario.py), an isolated HOME.

Covers:
  * `missing`: a signed-in member, one not signed in (and with the registered setting), a hand-written entry, a member holding a personal board (a shared board of two, a personal board listed for two, a board of another
    kind and a board that is gone do not count), an agent, a machine identity (no address), an entry on no board, an entry with only `former_subs`, an unreadable `invited`, two addresses of one member;
  * the verb: refuses with no port base and with a bad `personal_accounts`; a dry run lists the signed-in member and writes nothing; `--yes` makes one board (kind personal, one member who is its admin, the port above
    the base) and another member's entry is as it was; a repeat changes nothing; the member who signs in later gets the next port and the first board is byte for byte as it was; an existing personal board, a
    shared board, an agent, a non-member and two addresses of one member make nothing or one board; `--brain-url` attaches; no mail is reached and no other entry of the members file changes; a step that fails
    leaves nothing and the run after it succeeds; the front door's config and a shared board's are never written;
  * the sign-up: `invites.admit` still returns "" on a first sign-in and writes one `personal_board_due` line, writes none for a later one and reads no more files than it did; `invites.register` writes it for a new entry only.

    tests/run-suite personal_boards         -> exit 0 / 1"""
import contextlib, hashlib, io, json, os, pathlib, re, shutil, stat, sys, tomllib, traceback

SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
sys.path.insert(0, SCR); sys.path.insert(0, STACK)
import _scratch, _instance

tmp = _scratch.mkdtemp(prefix="personalboards-"); T = pathlib.Path(tmp)
for k in ("STACKSHOT_FLEET_DIR", "STACKSHOT_URL", "STACKSHOT_AUTH", "BOARD_MCP_AUTH"): os.environ.pop(k, None)
HOME = T / "home"; HOME.mkdir()
os.environ["HOME"] = str(HOME)
for k in ("GIT_CONFIG_GLOBAL", "GIT_CONFIG_SYSTEM"): os.environ[k] = os.devnull

MEMBERS, BOARDS, OWNER_CFG = T / "members.json", T / "boards", T / "owner.toml"
BASE = 9100
SERVED = '\n[board_create.brain_server]\nhost = "127.0.0.1"\nport = 5999\nadmin_user = "admin"\n'


def owner_toml(board_create_extra=""):
    toml = _instance.apply(_instance.base_toml())
    for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"), ("fleet_names", f"{tmp}/names.tsv"),
                     ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"), ("session_links", f"{tmp}/sala"), ("project_touch", f"{tmp}/touch"), ("timezone", "Asia/Dubai")):
        toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
    return (toml + f'\n[frontdoor]\nidentity_secret_file = "{T}/identity.key"\nmembers_file = "{MEMBERS}"\n'
            f'[behind_frontdoor]\nmembers_file = "{MEMBERS}"\nboard_name = "main"\n'
            f'[board_create]\nboards_dir = "{BOARDS}"\ngbrain_program = "{sys.executable}"\n{board_create_extra}' + SERVED)


def write_config(extra=f"personal_port_base = {BASE}\n"):
    OWNER_CFG.write_text(owner_toml(extra), encoding="utf-8")


os.environ["STACKSHOT_CONFIG"] = str(OWNER_CFG)
write_config()

from stackshot.core import board_create as bc, invites, personal_boards as pb, access_log
from stackshot import cli

fails, ran = [], []


def check(name, cond, got=None):
    ran.append(name)
    if not cond:
        fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:300]} ... {str(got)[-700:]}" if got is not None else ""), flush=True)


class Fake:
    """A stand-in BrainServer: logins and databases in a dict, every call kept, one step made to fail on request."""

    def __init__(self):
        self.roles, self.dbs, self.calls, self.fail_on = {}, {}, [], None

    def _maybe(self, op):
        self.calls.append(op)
        if self.fail_on == op:
            raise bc.BrainServerError(f"the stand-in refused {op}")

    def state(self, login, database):
        self._maybe("state"); return login in self.roles, database in self.dbs

    def create(self, login, database, comment, password):
        self._maybe("create"); self.roles.setdefault(login, password); self.dbs[database] = {"comment": comment}

    def drop(self, login, database):
        self._maybe("drop"); self.dbs.pop(database, None); self.roles.pop(login, None)

    def address(self, login, database):
        return f"postgresql://{login}@127.0.0.1:5999/{database}"

    def admin_address(self, database):
        return f"postgresql://admin:{'A' * 20}@127.0.0.1:5999/{database}"

    def env(self, login, password=""): return {}
    def admin_env(self): return {}
    def prepare(self, database): self._maybe("prepare")
    def hand_over(self, login, database): self._maybe("hand_over")


class FakeMinter:
    def __init__(self):
        self.calls = []

    def mint(self, name, url, gbrain_home, env=None):
        self.calls.append(name)
        return "gbrain_" + f"{len(self.calls):02d}" + "t" * 30


MINT = FakeMinter()


def tree(root):
    """Every path under root with its mode and content hash (not the git objects' times): what a repeat must leave as it is."""
    out = {}
    for p in sorted(pathlib.Path(root).rglob("*")):
        if ".git" in p.parts and p.is_dir():
            continue
        out[str(p.relative_to(root))] = (stat.S_IMODE(p.stat().st_mode), hashlib.sha256(p.read_bytes()).hexdigest() if p.is_file() else "dir")
    return out


def members():
    return json.loads(MEMBERS.read_text(encoding="utf-8"))


def put(doc):
    MEMBERS.write_text(json.dumps(doc), encoding="utf-8"); MEMBERS.chmod(0o640)


def person(address, pin="sub-" + "x", boards=("main",), **more):
    return {"boards": list(boards), "emails": [address], "invited": {"by": "zed", "at": "2027-01-02T10:00:00+09:00", "google_sub": pin, **more}}


ANN, BOB, CY = "ann@example.com", "bob@example.com", "cy@example.com"
OPS = {"boards": ["main"], "emails": ["ops@example.com"], "kind": "machine"}      # an entry that is no person: it is on the board and has an address


def fresh(doc=None):
    shutil.rmtree(BOARDS, ignore_errors=True)
    put(doc if doc is not None else {"ops": OPS, ANN: person(ANN, "sub-ann"), BOB: person(BOB, "")})


def run(*argv, server=None):
    out = io.StringIO()
    real, real_minter = bc.PsqlServer, bc.GbrainMinter
    bc.GbrainMinter = lambda program: MINT
    if server is not None:
        bc.PsqlServer = lambda s: server
    try:
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            try:
                code = cli.main(["board-personal", *argv])
            except SystemExit as e:
                code = e.code
    finally:
        bc.PsqlServer, bc.GbrainMinter = real, real_minter
    return code, out.getvalue()


def due(doc, boards=(), registered=False):
    return pb.missing(list(doc.items()), list(boards), registered)


def part_missing():
    pairs = {"zed": {"boards": ["main"], "emails": ["zed@example.com"]}, ANN: person(ANN, "sub-ann"), BOB: person(BOB, "")}
    check("missing: a hand-written entry and a signed-in member, not the one who has not signed in", due(pairs) == [("zed", "zed@example.com"), (ANN, ANN)], due(pairs))
    check("missing: with the registered setting the one not signed in counts too", [m for m, _a in due(pairs, registered=True)] == ["zed", ANN, BOB])
    held = {**pairs, "mia": {"boards": ["mine", "mine-brain", "main"], "emails": ["mia@example.com"]}}
    check("missing: a member on a personal board alone holds one, whatever its name, and the shared board they are also on does not matter",
          [m for m, _a in due(held, [("mine", "personal"), ("main", "shared")])] == ["zed", ANN] and [m for m, _a in due(held)] == ["zed", ANN, "mia"], due(held, [("mine", "personal")]))
    two = {"p": {"boards": ["duo"], "emails": ["p@example.com"]}, "q": {"boards": ["duo"], "emails": ["q@example.com"]}}
    check("missing: a personal board that two members are on is nobody's (it reads as shared)", [m for m, _a in due(two, [("duo", "personal")])] == ["p", "q"])
    check("missing: a shared board of one member is not a personal board", [m for m, _a in due(two, [("duo", "shared")])] == ["p", "q"])
    solo = {"s": {"boards": ["solo"], "emails": ["s@example.com"]}}
    check("missing: a shared board of one member is not a personal board either", due(solo, [("solo", "shared")]) == [("s", "s@example.com")] and due(solo, [("solo", "personal")]) == [])
    check("missing: a personal board the file does not list, or one that is gone, holds nobody", [m for m, _a in due(two, [("elsewhere", "personal")])] == ["p", "q"])
    odd = {"bot": {"boards": ["main"], "emails": ["bot@example.com"], "agent": True}, "bot2": {"boards": ["main"], "emails": ["b2@example.com"], "kind": "machine"},
           "nobody": {"boards": ["main"]}, "idle": {"boards": [], "emails": ["idle@example.com"]},
           "gone": {"boards": ["main"], "emails": ["gone@example.com"], "invited": {"by": "zed", "google_sub": "", "former_subs": ["old"]}},
           "bad": {"boards": ["main"], "emails": ["bad@example.com"], "invited": "yes"}, "worse": {"boards": ["main"], "emails": ["w@example.com"], "invited": {"google_sub": 7}}}
    check("missing: never an agent, a machine identity, an entry on no board or with only former_subs, or an unreadable `invited`", due(odd) == [] and due(odd, registered=True) == [], (due(odd), due(odd, registered=True)))
    multi = {"pat": {"boards": ["main"], "emails": ["pat@one.example", "pat@two.example"]}}
    check("missing: two addresses of one member are one board, at the first address", due(multi) == [("pat", "pat@one.example")], due(multi))
    check("missing: the older list form is an entry written by hand", due({"old@example.com": ["main"]}) == [("old@example.com", "old@example.com")])
    p = set()
    taken = {9101, 9103}
    got = [pb.next_port(BASE + 0, lambda x: x in taken, p, True) for _ in range(2)]
    check("next_port: the first free port above the base with its brain's neighbour free, none given twice", got == [9104, 9106] and 9101 not in p, (got, p))


def part_cli():
    # refusals
    write_config("")
    fresh()
    before = MEMBERS.read_bytes()
    code, out = run(server=Fake())
    check("cli: with no port base it refuses, says so, and writes nothing", code == 2 and "personal_port_base" in out and not BOARDS.exists() and MEMBERS.read_bytes() == before, (code, out))
    write_config(f'personal_port_base = {BASE}\npersonal_accounts = "everyone"\n')
    code, out = run(server=Fake())
    check("cli: a personal_accounts it does not know is refused by its value", code == 2 and "everyone" in out and not BOARDS.exists(), (code, out))
    write_config()
    # the dry run
    fake = Fake()
    code, out = run(server=fake)
    check("cli: the dry run exits 0, lists the signed-in member and writes nothing", code == 0 and "ann" in out and "port 9101" in out and BOB not in out and "dry run: nothing was written" in out
          and not BOARDS.exists() and MEMBERS.read_bytes() == before and not fake.roles, (code, out))
    check("cli: it prints the line for a shared board's entry and does not write it", 'personal_board = "ann"' in out, out)
    ops_before = members()["ops"]
    # --yes
    code, out = run("--yes", server=fake)
    cfg = tomllib.loads((BOARDS / "ann/stackshot.toml").read_text()) if (BOARDS / "ann/stackshot.toml").exists() else {}
    m = members()
    check("cli: --yes makes one board for the signed-in member: kind personal, the port above the base, the member its admin", code == 0 and cfg.get("board", {}).get("kind") == "personal"
          and cfg.get("server", {}).get("port") == 9101 and cfg.get("invites", {}).get("admins") == [ANN] and sorted(p.name for p in BOARDS.iterdir()) == ["ann"], (code, out, cfg))
    check("cli: the member is on the new board and its brain, nobody else is, and the other entries are as they were", m[ANN]["boards"] == ["main", "ann", "ann-brain"] and m[BOB] == person(BOB, "")
          and m["ops"] == ops_before and "ann" not in json.dumps({k: v for k, v in m.items() if k != ANN}), m)
    rules = (BOARDS / "ann/data/RULES.md").read_text(encoding="utf-8") if (BOARDS / "ann/data/RULES.md").exists() else ""
    check("cli: the new board's rules name its own user, not the front door's first member", "The board is ann's coordination board." in rules, rules[:400])
    check("cli: what is left to the owner is said,and nothing was sent", "Nothing is started and nothing was sent" in out and "smtplib" not in sys.modules and "stackshot.fleet.gmail" not in sys.modules, out)
    # a repeat
    snap, mem = tree(BOARDS), MEMBERS.read_bytes()
    calls = len(fake.calls)
    code, out = run("--yes", server=fake)
    check("cli: a repeat finds the member holds a board and changes nothing: no folder, no port, no server call", code == 0 and "nothing to do" in out and tree(BOARDS) == snap and MEMBERS.read_bytes() == mem and len(fake.calls) == calls, (code, out))
    # the second member signs in
    m = members(); m[BOB]["invited"]["google_sub"] = "sub-bob"; put(m)
    ann_tree, mem = tree(BOARDS / "ann"), MEMBERS.read_bytes()
    code, out = run("--yes", server=fake)
    check("cli: the member who signed in later gets a board at the next free port, and the first board is byte for byte as it was", code == 0 and tree(BOARDS / "ann") == ann_tree
          and tomllib.loads((BOARDS / "bob/stackshot.toml").read_text())["server"]["port"] == 9103 and members()[BOB]["boards"] == ["main", "bob", "bob-brain"], (code, out, sorted(p.name for p in BOARDS.iterdir())))
    check("cli: only that member's entry changed", {k: v for k, v in members().items() if k != BOB} == {k: v for k, v in json.loads(mem).items() if k != BOB}, members())
    snap, mem = tree(BOARDS), MEMBERS.read_bytes()
    code, out = run("--yes", server=fake)
    check("cli: and a second repeat changes nothing", code == 0 and tree(BOARDS) == snap and MEMBERS.read_bytes() == mem, out)
    check("cli: the front door's config and the owner's are never written", OWNER_CFG.read_text() == owner_toml(f"personal_port_base = {BASE}\n"))


def part_made_by_hand():
    # a member with a personal board made by hand (listed for them alone) gets none, even under another name
    fresh({ANN: person(ANN, "sub-ann", boards=("mine", "mine-brain", "main")), BOB: person(BOB, "sub-bob", boards=("main", "duo")), CY: person(CY, "sub-cy", boards=("duo", "main"))})
    for name, kind in (("mine", "personal"), ("duo", "shared")):
        (BOARDS / name / "store").mkdir(parents=True)
        (BOARDS / name / "stackshot.toml").write_text(f'[board]\nkind = "{kind}"\n[server]\nport = {9300 if name == "mine" else 9301}\n[paths]\nstore = "{BOARDS / name}/store"\nstate = "{BOARDS / name}/state"\n')
    fake = Fake()
    code, out = run("--yes", server=fake)
    check("cli: a member who holds a personal board gets none; a shared board of two does not count; the other two get one each", code == 0 and sorted(p.name for p in BOARDS.iterdir()) == ["bob", "cy", "duo", "mine"]
          and members()[ANN]["boards"] == ["mine", "mine-brain", "main"], (code, out))
    # an agent and a non-member
    fresh({"bot": {"boards": ["main"], "emails": ["bot@example.com"], "agent": True}, "ops": OPS})
    before = MEMBERS.read_bytes()
    code, out = run("--yes", server=fake)
    check("cli: an agent, a machine identity and an address no entry holds get nothing", code == 0 and "nothing to do" in out and not BOARDS.exists() and MEMBERS.read_bytes() == before, (code, out))
    # two addresses of one member
    fresh({"pat": {"boards": ["main"], "emails": ["pat@one.example", "pat@two.example"], "invited": {"by": "zed", "at": "x", "google_sub": "sub-pat"}}})
    code, out = run("--yes", server=fake)
    check("cli: a member with two addresses has one board, at their first address", code == 0 and sorted(p.name for p in BOARDS.iterdir()) == ["pat"] and members()["pat"]["boards"] == ["main", "pat", "pat-brain"]
          and members()["pat"]["emails"] == ["pat@one.example", "pat@two.example"], (code, out))
    # the registered setting
    fresh()
    write_config(f'personal_port_base = {BASE}\npersonal_accounts = "registered"\n')
    code, out = run("--yes", server=Fake())
    check("cli: with personal_accounts = registered a member who has not signed in gets a board too", code == 0 and sorted(p.name for p in BOARDS.iterdir()) == ["ann", "bob"], (code, out))
    write_config()
    # a shared brain
    fresh()
    fake = Fake()
    code, out = run("--yes", "--brain-url", "http://127.0.0.1:3002/mcp", server=fake)
    cfg = tomllib.loads((BOARDS / "ann/stackshot.toml").read_text()) if (BOARDS / "ann/stackshot.toml").exists() else {}
    check("cli: --brain-url attaches the board to that brain: no login, no database, no brain of its own", code == 0 and not fake.roles and "brain_db" not in cfg and not (BOARDS / "ann/stackshot-brain-ann.service").exists(), (code, out))
    check("cli: the printed brain entry of a personal board is marked personal", "personal = true" in out, out)
    fresh({"ops": OPS, ANN: person(ANN, "sub-ann"), BOB: person(BOB, "sub-bob")})
    code, out = run("--yes", "--brain-url", "http://127.0.0.1:3002/mcp", server=Fake())
    check("cli: --brain-url with two members due is refused and makes nothing: they would share one brain", code == 2 and "one brain" in out and not BOARDS.exists(), (code, out))


def part_rollback():
    fresh()
    before = MEMBERS.read_bytes()
    fake = Fake(); fake.fail_on = "hand_over"
    code, out = run("--yes", server=fake)
    check("rollback: a step that fails exits 1, names the member, and leaves no folder, no login and no member change", code == 1 and ANN in out and not (BOARDS / "ann").exists() and not fake.roles and not fake.dbs
          and MEMBERS.read_bytes() == before, (code, out))
    fake.fail_on = None
    code, out = run("--yes", server=fake)
    check("rollback: the run after it makes the board", code == 0 and (BOARDS / "ann/stackshot.toml").exists(), (code, out))


def part_signup():
    fresh({"ops": OPS, ANN: person(ANN, "")})
    lines = []
    real_event = access_log.event
    access_log.event = lambda name, outcome="ok", **kw: (lines.append((name, kw)), real_event(name, outcome, **kw))[1]
    counts = {"_document": 0, "_document_file": 0}
    reals = {k: getattr(invites, k) for k in counts}
    for k in counts:
        def wrap(*a, _k=k, **kw):
            counts[_k] += 1
            return reals[_k](*a, **kw)
        setattr(invites, k, wrap)
    try:
        got = invites.admit(ANN, "sub-ann", True)
        first = [n for n, _k in lines]
        first_reads = dict(counts)
        for k in counts: counts[k] = 0
        lines.clear()
        again = invites.admit(ANN, "sub-ann", True)
        later_reads = dict(counts)
    finally:
        access_log.event = real_event
        for k, v in reals.items(): setattr(invites, k, v)
    check("signup: a first sign-in still returns the empty answer and records the account", got == "" and members()[ANN]["invited"]["google_sub"] == "sub-ann", got)
    check("signup: it writes the one personal_board_due line besides the one it wrote before, and no board is made", first == ["invite_accepted", "personal_board_due"] and not BOARDS.exists(), first)
    check("signup: it reads no file it did not read: the one read of the members and the one under the lock", first_reads == {"_document": 1, "_document_file": 2}, first_reads)
    check("signup: a later sign-in writes no line and reads the members once", again == "" and lines == [] and later_reads == {"_document": 1, "_document_file": 1}, (lines, later_reads))
    fresh({"ops": OPS, ANN: person(ANN, "")})

    blocker = T / "access-blocker"; blocker.write_text("a file where the log folder should be")
    real_file = access_log._file
    access_log._file = lambda _ts: blocker / "2026-01.jsonl"      # the log's folder cannot be made: the write fails for real
    try:
        got_broken = invites.admit(ANN, "sub-ann", True)
    finally:
        access_log._file = real_file
    check("signup: a failing access-log write cannot break a first sign-in, which still records the account", got_broken == "" and members()[ANN]["invited"]["google_sub"] == "sub-ann", got_broken)
    s = invites.Settings(board="main", members_file=str(MEMBERS))
    lines.clear()
    access_log.event = lambda name, outcome="ok", **kw: lines.append(name)
    try:
        invites.register(CY, "zed", s)
        invites.register(CY, "zed", s)
        invites.register(ANN, "zed", invites.Settings(board="side", members_file=str(MEMBERS)))
    finally:
        access_log.event = real_event
    check("signup: register writes personal_board_due for a new entry only (not for a repeat, not for a person already in the file)", lines == ["invite_created", "personal_board_due", "invite_created", "invite_created"], lines)


try:
    for part in (part_missing, part_cli, part_made_by_hand, part_rollback, part_signup):
        try:
            part()
        except Exception:      # noqa: BLE001
            check(f"{part.__name__} ran to its end", False, traceback.format_exc()[-1500:])
finally:
    pass

print(f"{len(ran) - len(fails)}/{len(ran)} checks passed")
sys.exit(1 if fails else 0)
