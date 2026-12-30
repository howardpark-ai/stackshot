"""A board's address, its one name and the wiring check of its routes.

Each part below was a suite of its own; tests/_parts.py runs each in a child process of its own (a fresh interpreter, scratch folder and config), so no part sees another's state.

    tests/run-suite board_routes  -> exit 0 / 1"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _parts


def part_board_addresses():
    """Scenario test for the board addresses (stackshot/core/board_addresses.py, the `address` key of core/frontdoor_config.py, core/behind_door_members.py boards_of, cli.py `board-rename`,
`board-addresses`, `doctor`, core/board_create.py choose_address) -- made-up members and boards, a temp folder, no network, no server process.

Covers:
  * the default from a person's name (`Pat Lee`, a name that starts with a digit, an address, a name that is reserved or too short) and `-2`, `-3` on a clash;
  * the rule: a clash that differs only in case, a reserved word, another board's id, a brain's name and a name the slug rule refuses are refused; a board's own id is free to it;
  * a rename: a free name takes effect in `boards_of` at the next call, the old file is whole until the one rename, a crash between write and rename leaves the old file and no part file,
    two boards renamed to one name at once leave exactly one holder, a member renames only a board they are on, a member is told only that a name is taken (the owner is told who holds it),
    a file that is not valid is never written over, and a read-only standby refuses;
  * the front door's `address` key: parsed, refused for a brain, for a bad name and for a name another backend holds, with a line in the config notes each;
  * the migration: dry run by default, a one-member board gets its member's name, a board with an usable id keeps it, one that has neither is reported and not guessed, a repeat writes nothing;
  * `board-create`: the plan names the address, refuses one in use naming the holder, prints it in the front door's entry;
  * the CLI: `board-rename`, `board-addresses` and `doctor` print each board with its address.

    tests/run-suite board_routes        -> exit 0 / 1"""
    import contextlib, io, json, os, pathlib, sys, threading

    SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
    sys.path.insert(0, SCR); sys.path.insert(0, STACK)
    import _scratch
    tmp = _scratch.mkdtemp(prefix="boardaddr-"); T = pathlib.Path(tmp)
    os.environ.pop("STACKSHOT_READ_ONLY", None)
    fails = []; ran = []


    def check(name, cond, got=None):
        ran.append(name)
        if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:700]}" if got is not None else ""))


    from stackshot.core import board_addresses as ba, behind_door_members, board_create as bc
    from stackshot.core import frontdoor_config as fc

    MEMBERS = T / "members.json"
    PAT, BEA = "pat@example.invalid", "bea@example.invalid"


    def write_members(d):
        MEMBERS.write_text(json.dumps(d), encoding="utf-8")


    write_members({"Pat Lee": {"boards": ["main", "team"], "emails": [PAT]}, "Bea": {"boards": ["barn", "team"], "emails": [BEA]}, "3d-user": {"boards": ["solo3"], "emails": ["u3@example.invalid"]}})
    MF = str(MEMBERS)
    BOARDS = ("main", "barn", "team", "solo3")
    FILE = pathlib.Path(ba.path_for(MF))

    # ---- 1. the default from a name
    r0 = ba.Roster(BOARDS)
    check("the file is beside the members file", FILE == MEMBERS.parent / "board-addresses.json", FILE)
    check("default of 'Pat Lee'", ba.default_for("Pat Lee", r0) == "pat-lee")
    check("default of a name that starts with a digit", ba.default_for("3d-user", r0) == "u3d-user", ba.default_for("3d-user", r0))
    check("default of an address is its local part", ba.default_for("Pat.Lee@example.invalid", r0) == "pat-lee")
    check("default of a name with nothing usable", ba.default_for("!!", r0) == "board-2" and ba.default_for("x", r0) == "board-2")
    check("default of a reserved word takes -2", ba.default_for("Admin", r0) == "admin-2", ba.default_for("Admin", r0))
    check("a long name is cut to 32", len(ba.default_for("a" * 80, r0)) == 32)
    r1 = ba.Roster(BOARDS, frozenset({"main-brain"}), {}, {"barn": "pat-lee", "team": "pat-lee-2"})
    check("a taken default takes the next number", ba.default_for("Pat Lee", r1) == "pat-lee-3", ba.default_for("Pat Lee", r1))
    long_name = "a" * 32
    r2 = ba.Roster(BOARDS, frozenset(), {}, {"barn": long_name})
    check("-2 on a 32-character name still fits 32", ba.default_for(long_name, r2) == "a" * 30 + "-2", ba.default_for(long_name, r2))

    # ---- 2. the rule
    r3 = ba.Roster(BOARDS, frozenset({"main-brain"}), {"team": "crew"}, {"barn": "bea"})
    check("refused: differs only in case from an address", (r3.refusal("Bea") or ("",))[0] and "bea" in r3.refusal("bea")[0] and r3.refusal("Bea") is not None)
    check("refused: the case clash names the holder", r3.refusal("bea")[1] == "barn", r3.refusal("bea"))
    check("refused: the declared address of another board", r3.refusal("crew") == (r3.refusal("crew")[0], "team"), r3.refusal("crew"))
    check("refused: a reserved word", r3.refusal("items") and "reserved" in r3.refusal("items")[0] and r3.refusal("Items") is not None)
    check("refused: another board's id", r3.refusal("solo3")[1] == "solo3")
    check("refused: a brain's name", r3.refusal("main-brain")[1] == "main-brain")
    check("refused: a name the slug rule refuses", all(r3.refusal(x) for x in ("a", "9lives", "x y", "a.b", "-x", "a" * 33)))
    check("free: a board's own id is its own to take", r3.refusal("main", "main") is None and r3.refusal("pat-lee", "main") is None)
    check("free: a board's own id is not free to another board", r3.refusal("main", "barn") is not None)
    check("resolve order: file, declared, id", ba.resolve("aa", "bb", "cc") == "cc" and ba.resolve("aa", "bb", "") == "bb" and ba.resolve("aa") == "aa" and ba.resolve("aa", "bad name", "X") == "aa")

    # ---- 3. rename
    def rn(board, new, **kw):
        kw.setdefault("boards", BOARDS); kw.setdefault("other_ids", frozenset({"main-brain"}))
        try:
            return ba.rename(MF, board, new, **kw), None
        except ba.AddressError as e:
            return None, e

    check("no file before a rename", not FILE.exists() and ba.stored(MF) == {})
    cfg = {"behind_frontdoor": {"members_file": MF, "board_name": "main"}, "frontdoor": {"backends": [
        {"name": "main", "kind": "board", "url": "http://127.0.0.1:1/mcp", "token_file": str(T / "t")},
        {"name": "main-brain", "kind": "brain", "board": "main", "url": "http://127.0.0.1:2/mcp", "token_file": str(T / "t")},
        {"name": "barn", "kind": "board", "url": "http://127.0.0.1:3/mcp", "token_file": str(T / "t"), "address": "sidekick"}]}}
    (T / "t").write_text("x", encoding="utf-8"); os.chmod(T / "t", 0o600)
    got = behind_door_members.boards_of(PAT, cfg)
    check("before: each board is listed by its id (the backend's address when it has one)", got == (("main", "main"), ("team", "team")), got)
    got, err = rn("main", "Pat-Lee", actor=PAT)
    check("a member renames their board; case is folded", got == "pat-lee" and err is None, (got, err))
    check("the file holds it", json.loads(FILE.read_text()) == {"main": "pat-lee"} and oct(FILE.stat().st_mode & 0o777) == "0o644", FILE.read_text())
    got = behind_door_members.boards_of(PAT, cfg)
    check("boards_of shows the new name at the next call, as the address and as the label", got == (("pat-lee", "pat-lee"), ("team", "team")), got)
    check("the old file is whole after a rename (no part file)", not list(T.glob(".board-addresses-*")), list(T.iterdir()))
    got, err = rn("team", "Pat-Lee", actor=PAT)
    check("a name that differs only in case from a held one is refused", got is None and "taken" in str(err) and err.holder == "", (got, err))
    got, err = rn("team", "pat-lee")
    check("the owner is told who holds it", err is not None and "'main'" in str(err) and err.holder == "main", (got, err))
    got, err = rn("team", "items", actor=PAT)
    check("a reserved word is refused", err is not None and "reserved" in str(err), err)
    got, err = rn("team", "solo3", actor=PAT)
    check("another board's id is refused", err is not None and "taken" in str(err), err)
    got, err = rn("team", "main-brain")
    check("a brain's name is refused", err is not None and "main-brain" in str(err), err)
    got, err = rn("barn", "sidekick2", actor=PAT)
    check("a member of another board cannot rename it, and is not told why it is different from an unknown board", err is not None and "not a member" in str(err), err)
    got, err = rn("nosuch", "x-board", actor=PAT)
    check("an unknown board is refused for a member in the same words", err is not None and "not a member" in str(err), err)
    got, err = rn("main", "other-name", actor="who@example.invalid")
    check("an address that is no member is refused", err is not None and "not a member" in str(err), err)
    got, err = rn("nosuch", "x-board")
    check("the owner is told the board does not exist", err is not None and "no board" in str(err), err)
    check("a refused rename leaves the file as it was", json.loads(FILE.read_text()) == {"main": "pat-lee"})
    got, err = rn("main", "main", actor=PAT)
    check("a board takes its own id back", got == "main" and json.loads(FILE.read_text()) == {"main": "main"}, (got, err))
    rn("main", "pat-lee", actor=PAT)

    # a crash between the write and the rename
    before = FILE.read_text()
    real_replace = os.replace
    def boom(*a, **k): raise OSError(5, "crash")
    ba.os.replace = boom
    try:
        got, err = rn("main", "pat-lee-2", actor=PAT)
    finally:
        ba.os.replace = real_replace
    check("a crash before the rename leaves the old file and no part file", err is not None and FILE.read_text() == before and not list(T.glob(".board-addresses-*")), (err, list(T.iterdir())))

    # two boards to one name, at once
    results = []
    barrier = threading.Barrier(2)
    def go(board):
        barrier.wait()
        results.append(rn(board, "shared")[1] is None)
    ts = [threading.Thread(target=go, args=(b,)) for b in ("barn", "team")]
    [t.start() for t in ts]; [t.join() for t in ts]
    doc = json.loads(FILE.read_text())
    check("two boards renamed to one name at once: exactly one wins", sorted(results) == [False, True] and sum(1 for v in doc.values() if v == "shared") == 1, (results, doc))
    FILE.unlink()

    # a file that is not valid is never written over
    FILE.write_text("{not json", encoding="utf-8")
    got, err = rn("main", "pat-lee")
    check("a file that is not valid is refused and left alone", err is not None and "not valid JSON" in str(err) and FILE.read_text() == "{not json", err)
    check("and reads as no address (the boards keep their ids)", ba.stored(MF) == {} and behind_door_members.boards_of(PAT, cfg)[0][0] == "main")
    FILE.write_text(json.dumps({"main": "items"}), encoding="utf-8")
    got, err = rn("main", "pat-lee")
    check("a reserved word in the file is not valid", err is not None and "not a usable" in str(err) and ba.stored(MF) == {}, err)
    FILE.unlink()
    from stackshot.core import readonly
    readonly._reload_for_test(True)
    try:
        got, err = rn("main", "pat-lee")
    finally:
        readonly._reload_for_test(False)
    check("a read-only standby refuses", err is not None and "read-only" in str(err) and not FILE.exists(), err)

    # ---- 4. the front door's address key
    def parse_backends(*rows):
        c = {"frontdoor": {"identity_header": "X-U", "identity_secret_file": str(T / "t"), "members_file": MF,
                           "backends": [{"url": "http://127.0.0.1:1/mcp", "token_file": str(T / "t"), **r} for r in rows]}}
        s, problems = fc.parse(c)
        return {b.name: b.address for b in s.backends}, problems

    got, problems = parse_backends({"name": "a1", "address": "alpha"}, {"name": "b1", "address": "Bad Name"}, {"name": "c1-brain", "kind": "brain", "address": "gamma"}, {"name": "d1"})
    check("the address key is read, a bad one is dropped with a line, a brain's is ignored",
          got == {"a1": "alpha", "b1": "", "c1-brain": "", "d1": ""} and any("b1" in p and "address" in p for p in problems) and any("brain" in p and "ignored" in p for p in problems), (got, problems))
    got, problems = parse_backends({"name": "a1", "address": "b1"}, {"name": "b1"})
    check("an address that is a later backend's name is not used", got["a1"] == "" and any("already the name or address of 'b1'" in p for p in problems), (got, problems))
    got, problems = parse_backends({"name": "a1"}, {"name": "b1", "address": "A1"})
    check("an address that is an earlier backend's name, in another case, is not used", got["b1"] == "" and problems, (got, problems))
    got, problems = parse_backends({"name": "a1", "address": "same"}, {"name": "b1", "address": "same"})
    check("two boards with one address: the first keeps it", got == {"a1": "same", "b1": ""} and problems, (got, problems))
    got, problems = parse_backends({"name": "a1", "address": "own-name"}, {"name": "b1"})
    check("a clean config has no address line", got == {"a1": "own-name", "b1": ""} and not [p for p in problems if "address" in p], problems)

    # ---- 5. the migration
    write_members({"Pat Lee": {"boards": ["main"], "emails": [PAT]}, "Bea": {"boards": ["barn", "team", "foo.bar"], "emails": [BEA]}, "Cy": {"boards": ["team", "barn", "foo.bar"], "emails": ["cy@example.invalid"]},
                   "Di": {"boards": ["solo.3"], "emails": ["di@example.invalid"]}})
    b5 = ("main", "barn", "team", "foo.bar", "solo.3")
    plan = ba.plan_defaults(MF, boards=b5, other_ids=frozenset({"main-brain"}))
    byb = {p.board: p for p in plan}
    check("a one-member board whose id cannot be a name gets its member's name", byb["solo.3"].address == "di", plan)
    check("a board with a usable id keeps it as its name, one value (not listed, even a personal board)", not {"main", "barn", "team"} & set(byb), plan)
    check("a board with neither is reported, not guessed", byb["foo.bar"].address == "" and "board-rename" in byb["foo.bar"].why, plan)
    check("the dry run writes nothing", not FILE.exists())
    wrote = ba.apply_defaults(MF, boards=b5, other_ids=frozenset({"main-brain"}))
    check("apply writes the proposals in one file", json.loads(FILE.read_text()) == {"solo.3": "di"} and len(wrote) == 2, FILE.read_text())
    again = ba.apply_defaults(MF, boards=b5, other_ids=frozenset({"main-brain"}))
    check("a repeat proposes only what is still open and writes nothing new", [p.board for p in again] == ["foo.bar"] and json.loads(FILE.read_text()) == {"solo.3": "di"}, again)
    check("the owner may then name the reported board", rn("foo.bar", "foo-bar", boards=b5)[0] == "foo-bar")
    FILE.unlink()
    check("a declared address stops a proposal", {p.board for p in ba.plan_defaults(MF, boards=b5, declared={"solo.3": "mine"})} == {"foo.bar"})

    # ---- 6. board-create: the board's name is its address, one value
    settings = bc.Settings(boards_dir=str(T / "bd"), members_file=MF, backends=fc.parse({"frontdoor": {"identity_header": "X-U", "members_file": MF, "backends": [
        {"name": "main", "url": "http://127.0.0.1:1/mcp", "token_file": str(T / "t")}]}})[0].backends)
    write_members({"Pat Lee": {"boards": ["main"], "emails": [PAT]}})
    req = bc.Request("lab", (PAT, "x@example.invalid"), 8051)
    check("the address of a new board is its name, not its first member's", bc.choose_address(settings, req) == "lab", bc.choose_address(settings, req))
    ba.rename(MF, "main", "lab", boards=("main",))
    try:
        bc.choose_address(settings, req); err = None
    except bc.CreateError as e:
        err = e
    check("a name another board holds as its address is refused naming the holder", err is not None and "'main'" in str(err), err)
    FILE.unlink()
    check("the Request has no address of its own", not hasattr(req, "address") and "address =" not in bc.edge_text("lab", 8051, T, 8052))

    # ---- 7. the CLI
    from stackshot import cli
    (T / "stackshot.toml").write_text(f'''[frontdoor]
identity_header = "X-U"
members_file = "{MF}"
[[frontdoor.backends]]
name = "main"
url = "http://127.0.0.1:1/mcp"
token_file = "{T / 't'}"
[[frontdoor.backends]]
name = "barn"
url = "http://127.0.0.1:3/mcp"
token_file = "{T / 't'}"
address = "sidekick"
''', encoding="utf-8")
    write_members({"Pat Lee": {"boards": ["main"], "emails": [PAT]}, "Bea": {"boards": ["barn", "main"], "emails": [BEA]}})
    os.environ["STACKSHOT_CONFIG"] = str(T / "stackshot.toml")


    def run(fn, **ns):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
            rc = fn(__import__("argparse").Namespace(**ns))
        return rc, buf.getvalue()

    rc, out = run(cli.cmd_board_addresses, yes=False)
    check("board-addresses lists each board with its address and writes nothing", rc == 0 and "main  name main" in out and "barn  name sidekick" in out and "dry run" in out and not FILE.exists(), (rc, out))
    rc, out = run(cli.cmd_board_rename, board="main", address="Pat-Lee")
    check("board-rename sets the address", rc == 0 and "'pat-lee'" in out and json.loads(FILE.read_text()) == {"main": "pat-lee"}, (rc, out))
    rc, out = run(cli.cmd_board_rename, board="barn", address="pat-lee")
    check("board-rename refuses a taken name and says who holds it", rc == 1 and "'main'" in out, (rc, out))
    rc, out = run(cli.cmd_board_addresses, yes=True)
    check("board-addresses --yes with nothing open writes nothing more", rc == 0 and "wrote 0" in out and json.loads(FILE.read_text()) == {"main": "pat-lee"}, (rc, out))
    check("the config's backend table is the one source of the board ids", cli._address_world()[1] == ("main", "barn"))

    rr = ba.Roster(("main", "barn"))
    for nm in ("howard", "howardpark"):
        got = rr.refusal(nm, "barn")
        check(f"{nm!r} is refused as the address of another board, as reserved for the first board", bool(got) and "reserved for the first board" in got[0], got)
        check(f"{nm!r} is free to the first board", rr.refusal(nm, "main") is None, rr.refusal(nm, "main"))
    check("a default address never lands on an owner's name", ba.default_for("Howard", rr, "barn") == "howard-2", ba.default_for("Howard", rr, "barn"))
    check("the first board's address howard is a usable stored address", ba.resolve("main", "", "howard") == "howard")

    print(f"{len(ran) - len(fails)}/{len(ran)} checks passed")
    sys.exit(1 if fails else 0)


def part_board_one_name():
    """Scenario test for the one name of a board: a board is defined by ONE value, its name, and everything that shows or routes a board derives from it (the web address, the label in the my-boards
list, the header and tab, the `board` argument of a tool and its refusal text). A name the board used to have is not kept: its path is an unknown path (a 404).

This is also the CHECK that fails when a board's config or state holds a second name: `board_addresses.one_name_problems` over the front door's backends, the addresses file and the board's own
`[web] path_prefix` / `[instance] board_url`. Its failure line names the board and both values; the first board's the owner's two names is not a second name. The fixtures are made up; the real config is not read. No network, no server process.

Covers:
  * the check: a second name beside the id (id `stackshot-dev` with another address) fails and names both; the same board with the id as its name passes; a toml address
    and a different addresses-file entry fail; a path_prefix or a board_url path that is not the name fails; the first board (`main` named by the first owner name, with the second as its alias) passes; a brain is no board;
    the repo's example config passes;
  * `frontdoor_config`: `title` is ignored with a note;
  * the my-boards label is the name; the board's `path_prefix` is its stored name, a differing `[web] path_prefix` is a note, not a second name;
  * the front door splitter routes the name of a board to the board and no other address;
  * the board's own server answers no old address: the name's path is served, any other is not found;
  * the tool's `board` argument says the name (or the id) and the refusal text lists the names, never an id that is not one.

    tests/run-suite board_routes        -> exit 0 / 1"""
    import asyncio, json, os, pathlib, sys, tomllib

    SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
    sys.path.insert(0, SCR); sys.path.insert(0, STACK)
    import _scratch
    tmp = _scratch.mkdtemp(prefix="onename-"); T = pathlib.Path(tmp)
    os.environ["STACKSHOT_AUTH"] = "off"
    fails = []; ran = []


    def check(name, cond, got=None):
        ran.append(name)
        if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:700]}" if got is not None else ""))


    from stackshot.core import board_addresses as ba, board_names as bn, frontdoor_config as fc
    from stackshot.core import frontdoor_splitter_config as sp, behind_door_members as bdm
    OWN, ALIAS = bn.OWNER_NAMES      # the first board's two names, read from the one list: no literal of them here

    MEMBERS = T / "members.json"
    MEMBERS.write_text(json.dumps({"pat": {"boards": ["main", "stackshot-dev", "plain"], "emails": ["pat@example.invalid"]}}), encoding="utf-8")
    BASE = {"kind": "board", "url": "http://127.0.0.1:8010/mcp", "token_file": f"{tmp}/t"}


    def door(*backs, extra=None):
        return {"frontdoor": {"identity_header": "x-user", "members_file": str(MEMBERS), "backends": [dict(BASE, **b) for b in backs], **(extra or {})}}


    def backends_of(cfg):
        s, notes = fc.parse(cfg)
        return s.backends, notes


    # ---------------------------------------------------------------- the check
    b, _ = backends_of(door({"name": "stackshot-dev", "address": "dev-room"}))
    got = ba.one_name_problems(b)
    check("the second board with a name and a different address fails the check", len(got) == 1, got)
    check("the failure names the board and both values", got and "stackshot-dev" in got[0] and "dev-room" in got[0] and "two names" in got[0], got)
    b, _ = backends_of(door({"name": "stackshot-dev"}))
    check("the second board with its id as its one name passes", ba.one_name_problems(b) == [])
    b, _ = backends_of(door({"name": "main", "address": OWN}))
    check("the first board (id main, its owner name) passes", ba.one_name_problems(b) == [], ba.one_name_problems(b))
    b, _ = backends_of(door({"name": "main", "address": OWN}))
    check("the first board with a path_prefix of its alias passes (its built-in alias)", ba.one_name_problems(b, path_prefix="/" + ALIAS, own="main") == [])
    check("the first board with another path_prefix fails", len(ba.one_name_problems(b, path_prefix="/tom", own="main")) == 1)
    b, _ = backends_of(door({"name": "plain"}))
    check("a board with nothing but its id passes", ba.one_name_problems(b) == [])
    b, _ = backends_of(door({"name": "plain", "address": "plain"}))
    check("an address equal to the id is the one name, not two", ba.one_name_problems(b) == [])
    b, _ = backends_of(door({"name": "plain", "address": "plain-b"}))
    got = ba.one_name_problems(b, {"plain": "plain-c"})
    check("a toml address and a different file entry fail, both named", any("plain-b" in x and "plain-c" in x for x in got), got)
    got = ba.one_name_problems(b, {"plain": "plain-b"})
    check("the same value in the toml and in the file is one name, but still not the id", len(got) == 1 and "plain-b" in got[0] and "'plain'" in got[0], got)
    b, _ = backends_of(door({"name": "plain"}))
    got = ba.one_name_problems(b, {"plain": "plain-c"})
    check("a file entry that is not the id fails", len(got) == 1, got)
    got = ba.one_name_problems(b, {}, path_prefix="/other", own="plain")
    check("a [web] path_prefix that is not the name fails, naming it", len(got) == 1 and "[web] path_prefix" in got[0] and "other" in got[0], got)
    got = ba.one_name_problems(b, {}, board_url="https://x.example.invalid/other", own="plain")
    check("a board_url path that is not the name fails", len(got) == 1 and "board_url" in got[0], got)
    check("a board_url path that is the name passes", ba.one_name_problems(b, {}, board_url="https://x.example.invalid/plain", path_prefix="plain", own="plain") == [])
    b, _ = backends_of(door({"name": "plain"}, {"name": "brain-plain", "kind": "brain", "board": "plain", "address": "x-y"}))
    check("a brain is no board", ba.one_name_problems(b) == [])
    ex = tomllib.loads((pathlib.Path(STACK) / "stackshot.example.toml").read_text(encoding="utf-8"))
    b, _ = backends_of(ex)
    check("the repo's example config holds no second name", ba.one_name_problems(b) == [], ba.one_name_problems(b))

    # ---------------------------------------------------------------- the config
    b, notes = backends_of(door({"name": "a-board", "title": "Team room"}))
    check("a title is ignored with a note: a board has no second label", not hasattr(b[0], "title") and any("title" in n and "no longer" in n for n in notes), notes)
    # ---------------------------------------------------------------- the label and the prefix
    cfg = {**door({"name": "main", "address": OWN}, {"name": "stackshot-dev", "address": "dev-room"}), "behind_frontdoor": {"board_name": "stackshot-dev", "members_file": str(MEMBERS)},
           "web": {"path_prefix": "other-name"}, "instance": {"board_url": "https://x.example.invalid/other-name"}}
    MEMBERS.write_text(json.dumps({"pat": {"boards": ["main", "stackshot-dev"], "emails": ["pat@example.invalid"]}}), encoding="utf-8")
    from stackshot.core import config as _config
    rows = bdm.boards_of("pat@example.invalid", cfg)
    check("the my-boards list labels each board with its name, the id nowhere", rows == ((OWN, OWN), ("dev-room", "dev-room")), rows)
    check("the board's header and tab say its name", bdm.own_name(cfg) == "dev-room" and bdm.site_title(cfg) == "stackshot: dev-room", (bdm.own_name(cfg), bdm.site_title(cfg)))
    check("the board's path prefix is its stored name, whatever [web] path_prefix says", _config.path_prefix(cfg) == "/dev-room", _config.path_prefix(cfg))
    check("a [web] path_prefix that is not the name is a note, not a second name", any("second name" in n and "other-name" in n for n in _config.path_prefix_notes(cfg)), _config.path_prefix_notes(cfg))

    # ---------------------------------------------------------------- the splitter
    cfg2 = {**door({"name": "main", "address": OWN, "url": "http://127.0.0.1:8010/mcp"},
                   {"name": "stackshot-dev", "url": "http://127.0.0.1:8011/mcp"}), "server": {"port": 8010, "host": "127.0.0.1"}}
    routes, why = sp.board_routes(cfg2)
    check("the splitter routes the name of the board to the board and no other address", routes == [("stackshot-dev", "127.0.0.1:8011")] and not why, (routes, why))
    check("the Caddyfile text routes the name, bare and with a path, to the board", "@b_stackshot-dev path /stackshot-dev /stackshot-dev/*" in sp.board_routes_text(cfg2) and "reverse_proxy @b_stackshot-dev 127.0.0.1:8011" in sp.board_routes_text(cfg2))
    (T / ba.FILE).write_text(json.dumps({"stackshot-dev": "dev-board"}), encoding="utf-8")
    routes, _ = sp.board_routes(cfg2)
    check("the splitter routes the name stored for a board, the same one the board answers at", routes[0][0] == "dev-board", routes)
    (T / ba.FILE).unlink()

    # ---------------------------------------------------------------- the board's own server
    from stackshot.web import app as webapp
    seen: list[str] = []


    async def inner(scope, receive, send):
        seen.append(scope["path"])
        await send({"type": "http.response.start", "status": 200, "headers": [(b"content-type", b"text/plain")]})
        await send({"type": "http.response.body", "body": b"ok"})


    def call(wrapper, path, query=b""):
        out: list = []

        async def send(m):
            if m["type"] == "http.response.start": out.append((m["status"], dict((k.decode(), v.decode()) for k, v in m["headers"])))

        async def receive(): return {"type": "http.request", "body": b"", "more_body": False}
        scope = {"type": "http", "method": "GET", "path": path, "raw_path": path.encode(), "query_string": query, "headers": [], "scheme": "http", "server": ("x", 80)}
        seen.clear(); asyncio.run(wrapper(scope, receive, send))
        return out[0][0], out[0][1].get("location", ""), list(seen)


    dev = webapp.BoardAddress(inner, "/stackshot-dev")
    check("the name's path is answered", call(dev, "/stackshot-dev/items/4") == (200, "", ["/items/4"]))
    check("a name the board once had is not found", call(dev, "/dev-room/items/4")[0] == 404 and call(dev, "/dev-room/")[0] == 404)
    check("a machine route under the name is not found", call(dev, "/stackshot-dev/mcp")[0] == 404)
    first = webapp.BoardAddress(inner, "/" + OWN, bn.aliases(OWN, "main"))
    check("the first board's built-in alias is served as its name (as before)", call(first, "/" + ALIAS + "/items/1") == (200, "", ["/items/1"]), call(first, "/" + ALIAS + "/items/1"))

    # ---------------------------------------------------------------- the tool's board argument
    from stackshot.frontdoor import provider as prov, backend as fdback
    settings, _ = fc.parse(door({"name": "main", "address": OWN}, {"name": "stackshot-dev", "address": "dev-room"},
                                {"name": "main-brain", "kind": "brain", "board": "main"}, {"name": "dev-brain", "kind": "brain", "board": "stackshot-dev"}))
    d = prov.Door(settings, fdback.Backends(settings))
    MEMBERS.write_text(json.dumps({"pat": ["main", "stackshot-dev", "main-brain", "dev-brain"]}), encoding="utf-8")
    user = "pat"


    def refused(fn, *a):
        try:
            fn(*a); return ""
        except Exception as e:
            return str(e)


    check("the names are the first board's and dev-room", [d.name_of(n) for n in ("main", "stackshot-dev")] == [OWN, "dev-room"])
    check("board=<its name> reaches the first board", d.resolve(user, OWN) == "main")
    check("board='main' (the id) still reaches the first board", d.resolve(user, "main") == "main")
    check("board='DEV-ROOM' reaches the second, whatever the case", d.resolve(user, "DEV-ROOM") == "stackshot-dev")
    check("board='stackshot-dev' (the id) still reaches the second", d.resolve(user, "stackshot-dev") == "stackshot-dev")
    e = refused(d.resolve, user, "nobody")
    check("the not-your-board text lists the names", e == prov.not_your_board("nobody", [OWN, "dev-room"]) and "main" not in e and "stackshot-dev" not in e, e)
    e = refused(d.resolve, user, None)
    check("the board-required text lists the names", e == prov.board_required([OWN, "dev-room"]) and "main" not in e, e)
    check("a brain tool's board says the name too", d.brain_for(user, "dev-room", "t") == "dev-brain" and d.brain_for(user, OWN, "t") == "main-brain")
    e = refused(d.brain_for, user, "x-none", "t")
    check("a brain tool's refusal lists the names", e == prov.not_your_board("x-none", [OWN, "dev-room"]), e)
    check("the board parameter's text says it is the name", "name" in prov.BOARD_PARAM["description"] and "name" in prov.BRAIN_PARAM["description"])
    print(f"{len(ran) - len(fails)}/{len(ran)} checks passed")
    sys.exit(1 if fails else 0)


def part_board_wiring():
    """Scenario test for `stackshot board check` (stackshot/tools/board_check.py, cli.py cmd_board_check; docs/front-door.md, *Checking a board*). Offline and hermetic: a board config
built from the shipped template in a scratch folder, unit files in a scratch folder, a stub HTTP server on loopback for the route probe.

Covers:
  * a board that is still the template's (what `board-create` writes): the check fails with one line for each missing piece, each naming its config key or unit and a fix, the four
    live probes are printed `SKIP (needs a live board)`, and the exit status is 1;
  * the same board hand-completed: every piece set, files and units made: no FAIL line, the SKIP lines stay ("N probe(s) not run", never "complete"), exit 0;
  * an empty template key, the audit's missing timer, a drop-in that clears ExecStart=, a bad TOML, an unreadable folder or token file and a template that is missing: a line each, no traceback;
  * under --live: the main instance's [[brains]] read from its own config (not registered: FAIL brain <name>), `systemctl --user is-enabled` of the minute unit and the audit timer, the board's name;
  * a piece undone at a time from the complete board (a locale folder that is missing, an unwritable canvas, a unit of another config, no token, no .git in the pages) fails with that piece alone;
  * the route probe against a stub: a 200 with a machine passes; a 302, a 404, a 401 and a closed port each fail with their reason;
  * the heartbeat count (sessions that are not gone) and the CLI's exit codes (board by name, by path, and a board that is not there: 2).

    tests/run-suite board_routes        -> exit 0 / 1"""
    import contextlib, http.server, io, json, os, pathlib, re, shutil, sys, threading

    SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
    sys.path.insert(0, SCR); sys.path.insert(0, STACK)
    import _scratch, _instance

    tmp = _scratch.mkdtemp(prefix="boardcheck-"); T = pathlib.Path(tmp)
    HOME = T / "home"; HOME.mkdir()
    os.environ["HOME"] = str(HOME)
    for k in ("STACKSHOT_CONFIG", "BOARD_MCP_CONFIG"): os.environ.pop(k, None)

    from stackshot import cli
    from stackshot.tools import board_check as chk

    fails, ran = [], []


    def check(name, cond, got=None):
        ran.append(name)
        if not cond:
            fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:600]}" if got is not None else ""), flush=True)


    BOARD = HOME / ".config" / "stackshot" / "boards" / "demo-board"
    DATA, STATE, SECRETS = BOARD / "data", BOARD / "state", BOARD / "secrets"
    UNITS = T / "units"; UNITS.mkdir()
    CONFIG = BOARD / "stackshot.toml"


    def template_board() -> str:
        """What board-create writes: the template with this board's paths and nothing else changed."""
        t = _instance.base_toml()
        for key, val in (("repo", DATA), ("store", DATA / "board-data"), ("markdown", DATA / "board.md"), ("brain", DATA / "pages"), ("fleet_names", DATA / "session-names.tsv"),
                         ("state", STATE), ("secrets", SECRETS)):
            t = cli.patch(t, "paths", key, cli.toml_str(str(val)))
        return t


    def add_after_header(text: str, section: str, line: str) -> str:
        out, n = re.subn(rf"(?m)^(\[{re.escape(section)}\][^\n]*)$", lambda m: m.group(1) + "\n" + line, text, count=1)
        assert n == 1, section
        return out


    def complete(t: str) -> str:
        t = add_after_header(t, "ui", f'locale_dir = {cli.toml_str(str(BOARD / "locales"))}')
        t = add_after_header(t, "agents_box", 'ssh = "host-a"')
        for sec, key, val in (("audit", "enabled", "true"), ("audit", "agent", '"demo-audit"'), ("audit", "builder", '"demo-builder"'), ("audit", "project", '"ops/demo-board"'),
                              ("anchor_hub", "enabled", "true"), ("anchor_hub", "hook_url", '"https://hooks.demo-board.example"'),
                              ("router", "command", '["salamander", "lane", "exec", "demo-lane", "--", "claude"]'), ("canvas", "write", "true")):
            t = cli.patch(t, sec, key, val)
        return t


    def make_files():
        (BOARD / "locales").mkdir(parents=True, exist_ok=True); (BOARD / "locales" / "ko.json").write_text("{}")
        DATA.mkdir(parents=True, exist_ok=True); (DATA / "session-names.tsv").write_text("host-a\tdemo\ta\n")
        (DATA / "pages" / ".git").mkdir(parents=True, exist_ok=True); (DATA / "pages" / "projects").mkdir(exist_ok=True); (DATA / "pages" / "projects" / "x.md").write_text("# x\n")
        (STATE / "inbox").mkdir(parents=True, exist_ok=True); (STATE / "canvas").mkdir(exist_ok=True); (STATE / "canvas" / "1").write_text("c")
        SECRETS.mkdir(parents=True, exist_ok=True); (SECRETS / "clients.json").write_text(json.dumps({"host-a": {"sha256": "x"}}))
        (SECRETS / "client-tokens").mkdir(exist_ok=True); (SECRETS / "client-tokens" / "host-a.token").write_text("tok-demo\n")


    def write_units(config=CONFIG):
        shutil.rmtree(UNITS); UNITS.mkdir()
        for name, exe in (("stackshot-board-demo-board-minute.service", "--extra server stackshot minute"), ("stackshot-board-demo-board-audit.service", "stackshot audit cue scheduled"),
                          ("stackshot-board-demo-board-hub.service", "--extra anchor-hub stackshot anchor-hub")):
            (UNITS / name).write_text(f"[Service]\nEnvironment=STACKSHOT_CONFIG={config}\nExecStart=/usr/bin/uv run --project /x --locked {exe}\n"
                                      + ("ExecStartPost=-/usr/bin/uv run stackshot audit refusals\n" if "audit" in name else ""))
        (UNITS / "stackshot-board-demo-board-audit.timer").write_text("[Timer]\nOnCalendar=*-*-* 03:00:00\nUnit=stackshot-board-demo-board-audit.service\n")


    def run_check(live=False):
        return chk.check(CONFIG, live, UNITS)


    def run_cli(*args):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = cli.main(["board", "check", *args, "--unit-dir", str(UNITS)])
        return rc, buf.getvalue()


    # ---- 1. the template's board
    BOARD.mkdir(parents=True); CONFIG.write_text(template_board(), encoding="utf-8")
    DATA.mkdir(parents=True)
    bad, skips = run_check()
    text = "\n".join(bad)
    for piece in ("[ui] locale_dir", "[paths] fleet_names", "[audit] agent", "[audit] builder", "[audit] project", "[router] command", "[agents_box] ssh", "[anchor_hub] enabled",
                  "[anchor_hub] hook_url", "unit: minute", "unit: anchor-hub", "token", "inbox", "[paths] brain"):
        check(f"template board names {piece}", any(l.startswith(f"FAIL {piece}:") and ". Fix: " in l for l in bad), text)
    check("no canvas line while there are no canvases", not any("[canvas]" in l for l in bad), text)
    check("one line per piece, none doubled", len(bad) == len(set(bad)) and len(bad) == 14, len(bad))
    check("no audit unit, timer or [audit] enabled is asked of a board: one registry-level unit audits every board (audit/all_boards.py)", not any("unit: audit" in l or "[audit] enabled" in l for l in bad), text)
    check("the seven live probes are skipped by name", len(skips) == 7 and all(s.startswith("SKIP (needs a live board): ") for s in skips), skips)
    rc, out = run_cli("demo-board")
    check("template board exits 1 by name", rc == 1 and "14 piece(s) missing" in out, out[-300:])
    check("the plain output never holds a token", "tok-demo" not in out)

    # ---- 2. hand-completed
    make_files(); write_units()
    CONFIG.write_text(complete(template_board()), encoding="utf-8")
    bad, skips = run_check()
    check("a hand-completed board has no FAIL line", bad == [], bad)
    rc, out = run_cli(str(CONFIG))
    check("a hand-completed board exits 0 by path and says what it did not run, never `complete`", rc == 0 and "complete" not in out and "7 probe(s) not run" in out and "run with --live" in out, out[-300:])

    # ---- 3. one piece undone at a time
    def only(label, undo, want):
        base = CONFIG.read_text()
        undo()
        got, _ = run_check()
        check(f"undone: {label} fails with that piece alone", len(got) == 1 and got[0].startswith(f"FAIL {want}:"), got)
        CONFIG.write_text(base); make_files(); write_units()

    only("locale folder missing", lambda: shutil.rmtree(BOARD / "locales"), "[ui] locale_dir")
    only("canvas write off with canvases", lambda: CONFIG.write_text(cli.patch(CONFIG.read_text(), "canvas", "write", "false")), "[canvas] write")
    only("no token", lambda: (SECRETS / "clients.json").write_text("{}"), "token")
    only("no .git in the pages", lambda: shutil.rmtree(DATA / "pages" / ".git"), "[paths] brain")
    only("fleet names missing", lambda: (DATA / "session-names.tsv").unlink(), "[paths] fleet_names")
    write_units(BOARD / "other.toml")
    got, _ = run_check()
    check("units of another config count for none of the three", sorted(l.split(":")[1].strip() for l in got) == ["anchor-hub", "minute"], got)
    write_units()
    (UNITS / "stackshot-board-demo-board-minute.service").unlink()
    (UNITS / "stackshot-board-demo-board-minute.service.d").mkdir()
    (UNITS / "stackshot-board-demo-board-minute.service").write_text("[Service]\nExecStart=/usr/bin/uv run --extra server stackshot minute\n")
    (UNITS / "stackshot-board-demo-board-minute.service.d" / "c.conf").write_text(f"[Service]\nEnvironment=STACKSHOT_CONFIG={CONFIG}\n")
    check("a drop-in's STACKSHOT_CONFIG counts", run_check()[0] == [], run_check()[0])
    write_units()

    # ---- 4. the route probe against a stub
    class H(http.server.BaseHTTPRequestHandler):
        def log_message(self, *a): pass
        def do_GET(self):
            mode = self.path.split("/")[1]
            if mode == "board" and self.headers.get("Authorization") == "Bearer tok-demo":
                body = b'{"machine": "host-a"}'; self.send_response(200); self.send_header("Content-Type", "application/json"); self.send_header("Content-Length", str(len(body))); self.end_headers(); self.wfile.write(body)
            elif mode == "redirect":
                self.send_response(302); self.send_header("Location", "/ui/login"); self.send_header("Content-Length", "0"); self.end_headers()
            elif mode == "first":
                self.send_response(401); self.send_header("Content-Length", "0"); self.end_headers()
            else:
                self.send_response(404); self.send_header("Content-Length", "0"); self.end_headers()


    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        base = f"http://127.0.0.1:{srv.server_address[1]}"
        check("route: the board answers its own token", chk.probe_route(base + "/board", "tok-demo") == "", chk.probe_route(base + "/board", "tok-demo"))
        for mode, word in (("redirect", "302"), ("first", "401"), ("nowhere", "404")):
            why = chk.probe_route(f"{base}/{mode}", "tok-demo")
            check(f"route: {mode} fails and says {word}", word in why, why)
        check("route: a wrong token is refused", "401" in chk.probe_route(base + "/board", "other") or "404" in chk.probe_route(base + "/board", "other"))
    finally:
        srv.shutdown(); srv.server_close()
    check("route: a closed port fails, no raise", "not reachable" in chk.probe_route(base, "tok-demo", timeout=1))

    # the live part's own lines: the route, then the heartbeat, with the other two probes stood in
    cfg_text = CONFIG.read_text()
    import tomllib
    cfg = tomllib.loads(cfg_text)
    check("heartbeat is 0 with no state file", chk.heartbeat_sessions(cfg) == 0)
    (STATE / "clients").mkdir(exist_ok=True)
    (STATE / "clients" / "state.json").write_text(json.dumps({"sessions": {"u1": {"machine": "a"}, "u2": {"machine": "a", "gone": True}}}))
    check("heartbeat counts the sessions that are not gone", chk.heartbeat_sessions(cfg) == 1)
    for bad_sessions in ([1, 2], "x", 7, {"u1": 5}):
        (STATE / "clients" / "state.json").write_text(json.dumps({"sessions": bad_sessions}))
        try: n = chk.heartbeat_sessions(cfg)
        except Exception as e: n = repr(e)
        check(f"heartbeat: a malformed sessions value ({bad_sessions!r}) counts 0 and never raises", n == 0, n)
    (STATE / "clients" / "state.json").write_text(json.dumps({"sessions": {"u1": {"machine": "a"}, "u2": {"machine": "a", "gone": True}}}))
    MAIN = T / "main.toml"; PAGES = DATA / "pages"
    MAIN.write_text(f'[[brains]]\nname = "demo-board"\npath = {cli.toml_str(str(PAGES))}\n')
    seen = []
    chk.probe_all_boards = lambda name, main: (seen.append(name), ("error", ""))[1]
    URL = cfg | {"client": {"url": "http://127.0.0.1:1"}}
    live, live_skips = chk.live_problems(URL, "demo-board", main_config=MAIN)
    check("live: a route that does not reach and an all-boards error are each a line, a registered usable brain none",
          [w for w, _, _ in live] == ["route /client/*", "all-boards view"], live)
    check("live: nothing is skipped when the probes ran", live_skips == [], live_skips)
    tried: list[str] = []
    real_record = (SECRETS / "clients.json").read_text()
    (SECRETS / "clients.json").write_text(json.dumps({"host-a": {"sha256": "x"}, "host-a-jobs": {"sha256": "y", "jobs_only": True}}))
    (SECRETS / "client-tokens" / "host-a-jobs.token").write_text("tok-jobs\n")     # sorts before host-a.token
    chk.live_problems(URL, "demo-board", main_config=MAIN, route=lambda url, token: tried.append(token) or "")
    check("live: the route is probed with a machine's own token, never a jobs-only one", tried == ["tok-demo"], tried)
    (SECRETS / "client-tokens" / "host-a-jobs.token").unlink()
    (SECRETS / "clients.json").write_text(json.dumps({"host-a": {"sha256": "x"}, "host-a-vm": {"sha256": "z"}}))
    (SECRETS / "client-tokens" / "host-a-vm.token").write_text("tok-vm\n")     # sorts before host-a.token
    def probed(under: bool, named: list[str], url: str = "http://127.0.0.1:1") -> tuple[list[str], list, list[str]]:
        tried.clear()
        board = cfg | {"client": {"url": url}, "vm_github": {"machine": named}, "web": cfg.get("web", {}) | {"client_api_under_name": under, "path_prefix": "demo-board"}}
        got, sk = chk.live_problems(board, "demo-board", main_config=MAIN, route=lambda url, token: tried.append(token) or "")
        return tried[:], [g for g in got if g[0] == "route /client/*"], [s for s in sk if "route /client/*" in s]
    got = probed(True, ["host-a-vm"])
    check("live: the token of a machine [vm_github] names is left out where the server holds it", got == (["tok-demo"], [], []), got)
    got = probed(False, ["host-a-vm"])
    check("live: without client_api_under_name no named machine is held, so the first token is probed", got == (["tok-vm"], [], []), got)
    tried_, lines, sk = probed(True, ["host-a-vm", "host-a"])
    check("live: every token VM-held is a SKIP line, neither a broken route nor a silent pass", tried_ == [] and lines == [] and len(sk) == 1 and sk[0].startswith(chk.SKIP_HERE), (tried_, lines, sk))
    tried_, lines, sk = probed(True, [], url="http://127.0.0.1:1/demo-board")
    check("live: a [client] url at the board's name holds every token, so the route is a SKIP line", tried_ == [] and lines == [] and len(sk) == 1 and "board's own name" in sk[0], (tried_, lines, sk))
    got = probed(False, [], url="http://127.0.0.1:1/demo-board")
    check("live: the same url with client_api_under_name off is probed", got == (["tok-vm"], [], []), got)
    (SECRETS / "client-tokens" / "host-a-vm.token").unlink(); (SECRETS / "clients.json").write_text(real_record)
    def minting(what: tuple) -> bool:
        tried_, lines, sk = what
        return tried_ == [] and sk == [] and len(lines) == 1 and "no client-tokens" in lines[0][1] and "mint" in lines[0][2]
    (SECRETS / "client-tokens").rename(SECRETS / "client-tokens.aside"); (SECRETS / "client-tokens").mkdir()
    got = probed(True, [], url="http://127.0.0.1:1/demo-board")
    check("live: a [client] url at the board's name with no token file is still the FAIL that says to mint one", minting(got), got)
    (SECRETS / "clients.json").write_text(json.dumps({"host-a-jobs": {"sha256": "y", "jobs_only": True}}))
    (SECRETS / "client-tokens" / "host-a-jobs.token").write_text("tok-jobs\n")
    for under, url in ((False, "http://127.0.0.1:1"), (True, "http://127.0.0.1:1/demo-board")):
        got = probed(under, [], url=url)
        check(f"live: jobs-only tokens alone, client_api_under_name {under}, are the FAIL that says to mint one", minting(got), got)
    shutil.rmtree(SECRETS / "client-tokens"); (SECRETS / "client-tokens.aside").rename(SECRETS / "client-tokens"); (SECRETS / "clients.json").write_text(real_record)
    nourl, _ = chk.live_problems(cfg | {"client": {"url": ""}}, "demo-board", main_config=MAIN)
    check("live: an empty [client] url is a FAIL route line with a fix, not a skip",
          any(w == "route /client/*" and "[client] url is empty" in what and fix for w, what, fix in nourl), nourl)
    shutil.rmtree(SECRETS / "client-tokens")
    notok, _ = chk.live_problems(URL, "demo-board", main_config=MAIN)
    check("live: no client-tokens/*.token file is a FAIL route line with a fix, not a skip",
          any(w == "route /client/*" and "no client-tokens" in what and "mint" in fix for w, what, fix in notok), notok)
    make_files()
    chk.probe_all_boards = lambda name, main: ("skip", "the server extra is not installed here")
    _, sk = chk.live_problems(URL, "demo-board", main_config=MAIN)
    check("live: a missing server extra prints a SKIP line for the all-boards read", len(sk) == 1 and sk[0].startswith("SKIP") and "all-boards" in sk[0], sk)
    CONFIG.write_text(cli.patch(CONFIG.read_text(), "client", "url", cli.toml_str("http://127.0.0.1:1")))     # no test below may reach for the template's address

    # ---- 4b. the main instance's brain read
    chk.probe_all_boards = lambda name, main: ("ok", "")
    MAIN.write_text('[[brains]]\nname = "other"\npath = "/nowhere/else"\n')
    got, _ = chk.live_problems(URL, "demo-board", main_config=MAIN)
    check("brain: pages not registered in the main instance's [[brains]] is FAIL brain <name> with a fix",
          any(w == "brain demo-board" and what == "not registered in the main instance" and "[[brains]]" in fix for w, what, fix in got), got)
    MAIN.write_text(f'[[brains]]\nname = "demo-board"\npath = {cli.toml_str(str(PAGES))}\n')
    os.environ["STACKSHOT_CONFIG"] = str(CONFIG)         # a process holding another config: the main config is read from its own path
    got, _ = chk.live_problems(URL, "demo-board", main_config=MAIN)
    check("brain: registered in the main config read explicitly: no brain line", not any(w.startswith("brain") for w, _, _ in got), got)
    MAIN.write_text('[[brains]]\nname = "other"\npath = "/nowhere/else"\n')
    (T / "registers-it.toml").write_text(f'[[brains]]\nname = "demo-board"\npath = {cli.toml_str(str(PAGES))}\n')
    os.environ["STACKSHOT_CONFIG"] = str(T / "registers-it.toml")
    got, _ = chk.live_problems(URL, "demo-board", main_config=MAIN)
    check("brain: the process's STACKSHOT_CONFIG is never the main config", any(w == "brain demo-board" for w, _, _ in got), got)
    del os.environ["STACKSHOT_CONFIG"]
    got, sk = chk.live_problems(URL, "demo-board", main_config=T / "no-main.toml")
    check("brain: a main config that cannot be read is SKIP lines for the all-boards and the brain read, not a FAIL",
          not any(w.startswith("brain") for w, _, _ in got) and len(sk) == 2 and all(x.startswith("SKIP") and "no-main.toml" in x for x in sk), (got, sk))
    (T / "bad-main.toml").write_text("[[brains\n")
    _, sk = chk.live_problems(URL, "demo-board", main_config=T / "bad-main.toml")
    check("brain: a main config that is not TOML is SKIP lines", len(sk) == 2, sk)
    MAIN.write_text(f'[[brains]]\nname = "demo-board"\npath = {cli.toml_str(str(PAGES))}\n')
    real_brains = sys.modules.get("stackshot.projects.brains")
    sys.modules["stackshot.projects.brains"] = None      # an ImportError on import
    try:
        got, sk = chk.live_problems(URL, "demo-board", main_config=MAIN)
    finally:
        if real_brains is not None: sys.modules["stackshot.projects.brains"] = real_brains
        else: del sys.modules["stackshot.projects.brains"]
    check("brain: an ImportError is a SKIP line for the brain read", any("main instance's brain read" in x and x.startswith("SKIP") for x in sk) and not any(w.startswith("brain") for w, _, _ in got), (got, sk))
    shutil.rmtree(PAGES / ".git")
    got, _ = chk.live_problems(URL, "demo-board", main_config=MAIN)
    check("brain: registered but not a git copy is FAIL brain <name> with the reader's reason", any(w == "brain demo-board" and "not a git copy" in what for w, what, _ in got), got)
    make_files()

    # ---- 4c. the name: the same one reaches check and the probes; from a path it is [behind_frontdoor] board_name; unknown: SKIP lines
    seen.clear()
    chk.probe_all_boards = lambda name, main: (seen.append(name), ("ok", ""))[1]
    CONFIG.write_text(CONFIG.read_text() + '\n[behind_frontdoor]\nboard_name = "backend-demo"\n')
    chk.check(CONFIG, True, UNITS, main_config=MAIN, enabled=lambda u: "")
    chk.check(CONFIG, True, UNITS, name="given-name", main_config=MAIN, enabled=lambda u: "")
    check("name: a config path gives the front door backend name, a given name wins, both reach the probe", seen == ["backend-demo", "given-name"], seen)
    CONFIG.write_text(CONFIG.read_text().replace('board_name = "backend-demo"', 'board_name = ""'))
    seen.clear()
    _, sk = chk.check(CONFIG, True, UNITS, main_config=MAIN, enabled=lambda u: "")
    check("name: not known is SKIP lines for the two probes that need it, and no probe ran", seen == [] and sum("name is not known" in x for x in sk) == 2, (seen, sk))

    # ---- 4d. units enabled, under --live
    asked = []
    chk.check(CONFIG, True, UNITS, name="demo-board", main_config=MAIN, enabled=lambda u: (asked.append(u), "")[1])
    check("enabled: asks for the minute unit only (the audit has no unit of the board's own)", sorted(asked) == ["stackshot-board-demo-board-minute.service"], asked)
    _, sk = chk.check(CONFIG, True, UNITS, name="demo-board", main_config=MAIN, enabled=lambda u: None)
    check("enabled: no systemctl (or no user bus) is one SKIP line", sum("is-enabled" in x and x.startswith("SKIP") for x in sk) == 1, sk)

    # the summary line after --live: says which probe skipped, no hint, no `complete`
    rc, out = run_cli("demo-board", "--live", "--main-config", str(T / "no-main.toml"))
    last = out.strip().splitlines()[-1]
    check("summary after --live names the probes not run and gives no --live hint, never says complete",
          "probe(s) not run (" in last and "all-boards view read" in last and "run with --live" not in last and "complete" not in last, last)

    # ---- 4e. an empty value is as unset as the template's value
    for label, sec, key, val in (("empty [audit] agent", "audit", "agent", '""'), ("empty [audit] builder", "audit", "builder", '""'), ("empty [audit] project", "audit", "project", '""'),
                                 ("empty [anchor_hub] hook_url", "anchor_hub", "hook_url", '""'), ("empty [router] command", "router", "command", "[]")):
        only(label, lambda: CONFIG.write_text(cli.patch(CONFIG.read_text(), sec, key, val)), f"[{sec}] {key}")

    # ---- 4f. units: a drop-in that clears ExecStart=
    write_units()
    d = UNITS / "stackshot-board-demo-board-minute.service.d"; d.mkdir(); (d / "z.conf").write_text("[Service]\nExecStart=\n")
    got, _ = run_check()
    check("a drop-in that clears ExecStart= leaves the minute unit not counted", len(got) == 1 and got[0].startswith("FAIL unit: minute:") and "installed and pointing at this config" in got[0], got)
    (d / "z.conf").write_text("[Service]\nExecStart=\nExecStart=/usr/bin/uv run --extra server stackshot minute\n")
    check("a drop-in that clears and sets ExecStart= counts the new one", run_check()[0] == [], run_check()[0])
    write_units()

    # ---- 4g. no traceback
    base_text = CONFIG.read_text()
    CONFIG.write_text("[ui\nbroken")
    bad_toml, _ = run_check()
    check("bad TOML is one FAIL config line, no raise", len(bad_toml) == 1 and bad_toml[0].startswith(f"FAIL config {CONFIG}:") and ". Fix: " in bad_toml[0], bad_toml)
    rc, out = run_cli(str(CONFIG))
    check("bad TOML exits 1 by the CLI", rc == 1 and "Traceback" not in out and "FAIL config" in out, out)
    CONFIG.write_text(base_text)
    real_example = chk.EXAMPLE
    chk.EXAMPLE = T / "no-template.toml"
    got, sk = run_check()
    check("a missing template skips the comparison with a line, the rest still runs", got == [] and any("template" in x and x.startswith("SKIP") for x in sk), (got, sk))
    chk.EXAMPLE = real_example
    if os.geteuid() != 0:
        canvas, tokfile = STATE / "canvas", SECRETS / "client-tokens" / "host-a.token"
        try:
            canvas.chmod(0)
            got, _ = run_check()
            check("an unreadable canvas folder is a FAIL line, no raise", any(l.startswith("FAIL [canvas] write:") and "cannot be read" in l for l in got), got)
            canvas.chmod(0o755)
            tokfile.chmod(0)
            got, _ = chk.live_problems(URL, "demo-board", main_config=MAIN)
            check("an unreadable token file is a FAIL route line that never shows the token", any(w == "route /client/*" and "cannot be read" in what for w, what, _ in got) and "tok-demo" not in str(got), got)
            tokfile.chmod(0o644)
            PAGES.chmod(0)
            got, _ = run_check()
            check("an unreadable pages folder is a FAIL line, no raise", any(l.startswith("FAIL [paths] brain:") for l in got), got)
        finally:
            for p, m in ((canvas, 0o755), (tokfile, 0o644), (PAGES, 0o755)):
                with contextlib.suppress(OSError): p.chmod(m)
    # a reply that is not HTTP at all (http.client's own error, not an OSError)
    import socket
    raw = socket.socket(); raw.bind(("127.0.0.1", 0)); raw.listen(1)
    def _garbage():
        c, _ = raw.accept(); c.recv(4096); c.sendall(b"not http at all\r\n\r\n"); c.close()
    threading.Thread(target=_garbage, daemon=True).start()
    why = chk.probe_route(f"http://127.0.0.1:{raw.getsockname()[1]}", "tok-demo", timeout=3)
    raw.close()
    check("route: a reply that is not HTTP fails with a reason, no raise", why.startswith("not reachable"), why)

    # ---- 4h. a board the main instance's anchor-hub serves needs no hub of its own
    import tomllib as _toml
    tpl_hook = _toml.loads(chk.EXAMPLE.read_text())["anchor_hub"]["hook_url"]
    no_hub = cli.patch(cli.patch(base_text, "anchor_hub", "hook_url", cli.toml_str(tpl_hook)), "anchor_hub", "enabled", "false")
    CONFIG.write_text(no_hub); make_files(); write_units()
    SERVING = T / "main-serving.toml"
    SERVING.write_text(f'[anchor_hub]\nenabled = true\n[board_create]\nboards_dir = {cli.toml_str(str(BOARD.parent))}\n')
    (DATA / "board-data").mkdir(parents=True, exist_ok=True)
    hub_lines = lambda got: [l for l in got if l.startswith("FAIL [anchor_hub]")]
    got, _ = chk.check(CONFIG, False, UNITS, main_config=SERVING)
    check("a board in the main hub's boards_dir passes both [anchor_hub] pieces", got == [], got)
    rc, out = run_cli("demo-board", "--main-config", str(SERVING))
    check("the CLI passes it too (exit 0)", rc == 0 and "[anchor_hub]" not in out, out)
    got, _ = chk.check(CONFIG, False, UNITS, main_config=T / "no-main.toml")
    check("main config unreadable: both pieces still fail, each Fix names both options",
          len(hub_lines(got)) == 2 and all("own anchor-hub" in l and "the main instance's" in l for l in hub_lines(got)), got)
    for label, text in (("main hub off", f'[anchor_hub]\nenabled = false\n[board_create]\nboards_dir = {cli.toml_str(str(BOARD.parent))}\n'),
                        ("board not in main's boards_dir", f'[anchor_hub]\nenabled = true\n[board_create]\nboards_dir = {cli.toml_str(str(T / "elsewhere"))}\n')):
        SERVING.write_text(text)
        got, _ = chk.check(CONFIG, False, UNITS, main_config=SERVING)
        check(f"{label}: both pieces fail with a Fix naming both options", len(got) == 2 and len(hub_lines(got)) == 2
              and all("set this board's own hook_url" in l or "set enabled = true" in l for l in hub_lines(got))
              and all("own anchor-hub" in l and "the main instance's" in l and "[board_create] boards_dir" in l for l in hub_lines(got)), got)
    SERVING.write_text(f'[anchor_hub]\nenabled = true\n[board_create]\nboards_dir = {cli.toml_str(str(BOARD.parent))}\n')
    store = DATA / "board-data"; store.rename(DATA / "gone")
    got, _ = chk.check(CONFIG, False, UNITS, main_config=SERVING)
    check("a board the hub cannot read (its store is gone) is not served: both pieces fail", len(hub_lines(got)) == 2, got)
    (DATA / "gone").rename(store)
    CONFIG.write_text(base_text)

    # ---- 4i. an agent belongs to exactly one board
    CONFIG.write_text(base_text); make_files(); write_units()
    MAIN_STORE = T / "main-store"; MAIN_STORE.mkdir()
    OTHER = BOARD.parent / "dev-board"; OTHER_STORE = OTHER / "data" / "store"; OTHER_STORE.mkdir(parents=True)
    (OTHER / "stackshot.toml").write_text(f'[paths]\nstore = {cli.toml_str(str(OTHER_STORE))}\nstate = {cli.toml_str(str(OTHER / "state"))}\n')
    AGENT_MAIN = T / "main-agents.toml"
    AGENT_MAIN.write_text(f'[paths]\nstore = {cli.toml_str(str(MAIN_STORE))}\n[board_create]\nboards_dir = {cli.toml_str(str(BOARD.parent))}\n')
    OWN_STORE = DATA / "board-data"


    def record(store, **projects):
        (store / "project-record.json").write_text(json.dumps({"projects_schema": 1, "projects": {k: {"name": k, "agents": {a: {"role": "front"} for a in v}} for k, v in projects.items()}}))


    def agent_lines():
        got, sk = chk.check(CONFIG, False, UNITS, main_config=AGENT_MAIN)
        return [l for l in got if l.startswith("FAIL agent ")], got, sk


    record(MAIN_STORE, proj_1=["ops-main", "ops-build"]); record(OWN_STORE, proj_2=["demo-main"]); record(OTHER_STORE, proj_3=["dev-main"])
    lines, got, sk = agent_lines()
    check("agents on disjoint boards pass", got == [] and not any("agents on one board" in x for x in sk), (got, sk))
    record(OTHER_STORE, proj_3=["dev-main", "ops-build"])
    lines, got, sk = agent_lines()
    check("one agent on two boards is one FAIL line naming the agent, both boards and both project keys",
          len(lines) == 1 and got == lines and all(x in lines[0] for x in ("agent ops-build", "board main, project proj_1", "board dev-board, project proj_3")), got)
    check("its Fix names both ways out and the runbook rule", "remove it from the other with the project agent verbs" in lines[0] and "its own session" in lines[0] and "an agent belongs to exactly one board" in lines[0], lines)
    rc, out = run_cli("demo-board", "--main-config", str(AGENT_MAIN))
    check("the CLI exits 1 for it", rc == 1 and "FAIL agent ops-build:" in out, out)
    record(OTHER_STORE, proj_3=["dev-main"], proj_4=["dev-main"])
    lines, got, sk = agent_lines()
    check("the same agent twice inside one board is not reported", got == [], got)
    record(OWN_STORE, proj_2=["demo-main"], proj_5=["dev-main"])
    lines, got, sk = agent_lines()
    check("the checked board's own record counts against the folder's", len(lines) == 1 and "agent dev-main" in lines[0] and "board demo-board" in lines[0], got)
    def raw(store, **projects):
        (store / "project-record.json").write_text(json.dumps({"projects_schema": 1, "projects": projects}))


    ag = lambda *n: {a: {"role": "front"} for a in n}
    raw(MAIN_STORE, proj_a={"name": "Alpha", "page": "projects/alpha.md", "status": "active", "agents": ag("ops-build")})
    raw(OTHER_STORE, proj_b={"name": "Beta", "page": "projects/beta", "agents": ag("ops-build")})
    lines, got, sk = agent_lines()
    check("the line names each project's page (a trailing .md stripped), never the section key",
          len(lines) == 1 and "board main, project projects/alpha;" in lines[0] and "board dev-board, project projects/beta)" in lines[0] and "proj_a" not in lines[0] and "proj_b" not in lines[0], got)
    raw(MAIN_STORE, proj_a={"name": "Alpha", "page": "https://example.com/a b", "agents": ag("ops-build")})
    raw(OTHER_STORE, proj_b={"page": "two words", "agents": ag("ops-build")})
    lines, got, sk = agent_lines()
    check("a link-shaped page falls back to the name; with no name either, to the id",
          len(lines) == 1 and "board main, project Alpha;" in lines[0] and "board dev-board, project proj_b)" in lines[0], got)
    raw(MAIN_STORE, proj_a={"name": "Alpha", "page": "projects/alpha", "status": "Archived", "agents": ag("ops-build")})
    lines, got, sk = agent_lines()
    check("an archived project (any case) holds no agents", got == [], got)

    def as_user_agent(store, name):                      # name it as the `front` of that board's record: a personal board's user agent
        doc = json.loads((store / "project-record.json").read_text())
        (store / "project-record.json").write_text(json.dumps({**doc, "board": {"front": name}}))


    def only_fails(label, toml, agent):
        was = toml.read_text()
        toml.write_text(was + '[board]\nkind = "personal"\n')
        lines, got, sk = agent_lines()
        check(f"{label}: its user agent passes on two boards, an ordinary agent on two still fails", len(lines) == 1 and f"agent {agent}:" in lines[0], got)
        toml.write_text(was)
        lines, got, sk = agent_lines()
        check(f"{label}, shared again: both agents fail", len(lines) == 2, got)


    record(MAIN_STORE, proj_1=["ops-main", "ops-build"]); record(OWN_STORE, proj_2=["demo-main"]); record(OTHER_STORE, proj_3=["ops-main", "ops-build"])
    as_user_agent(OTHER_STORE, "OPS-BUILD")
    only_fails("another board is personal", OTHER / "stackshot.toml", "ops-main")
    record(MAIN_STORE, proj_1=["dev-main", "ops-build"]); record(OWN_STORE, proj_2=["demo-main", "ops-build"]); record(OTHER_STORE, proj_3=["dev-main"])
    as_user_agent(MAIN_STORE, "dev-main")
    only_fails("the main board is personal", AGENT_MAIN, "ops-build")

    record(MAIN_STORE, proj_1=["ops-main", "ops-build"]); record(OTHER_STORE, proj_3=["dev-main"])
    record(OWN_STORE, proj_2=["demo-main"])
    (OTHER_STORE / "project-record.json").write_text("{not json")
    lines, got, sk = agent_lines()
    check("a board whose record cannot be read is skipped with a note, never a FAIL", got == [] and any(x.startswith("SKIP") and "dev-board" in x for x in sk), (got, sk))
    (OTHER_STORE / "project-record.json").write_text(json.dumps({"projects_schema": 1, "projects": {"proj_3": {"name": "x"}}}))
    lines, got, sk = agent_lines()
    check("a project with no agents key is fine", got == [] and not any("agents on one board" in x for x in sk), (got, sk))
    shutil.rmtree(OTHER); (OWN_STORE / "project-record.json").unlink()
    lines, got, sk = agent_lines()
    check("the main board's record alone passes", got == [] and not any("agents on one board" in x for x in sk), (got, sk))
    got, sk = chk.check(CONFIG, False, UNITS, main_config=T / "no-main.toml")
    check("no main config and no other board: passes", got == [], got)
    shutil.rmtree(MAIN_STORE)
    CONFIG.write_text(base_text)

    # ---- 5. a board that is not there
    rc, out = run_cli("no-such-board")
    check("a board that is not there exits 2", rc == 2 and "no config at" in out, out)

    # a board by name with a main config that cannot be parsed: one line and exit 2, no traceback
    BADMAIN = T / "bad-main-by-name.toml"; BADMAIN.write_text("[board_create\nboards_dir = ")
    os.environ["STACKSHOT_CONFIG"] = str(BADMAIN)
    try:
        rc, out = run_cli("demo-board")
    except Exception as e:
        rc, out = None, repr(e)
    finally:
        del os.environ["STACKSHOT_CONFIG"]
    check("a board by name with a main config that cannot be read exits 2 with one line naming that config", rc == 2 and out.count("\n") == 1 and str(BADMAIN) in out, (rc, out))

    print(f"{len(ran)} checks, {len(fails)} failed")
    sys.exit(1 if fails else 0)


_parts.main(__file__, "board_routes", [("board_addresses", part_board_addresses, []), ("board_one_name", part_board_one_name, []), ("board_wiring", part_board_wiring, [])])
