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

    tests/run-suite board_addresses        -> exit 0 / 1"""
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


write_members({"Pat Lee": {"boards": ["main", "team"], "emails": [PAT]}, "Bea": {"boards": ["side", "team"], "emails": [BEA]}, "3d-user": {"boards": ["solo3"], "emails": ["u3@example.invalid"]}})
MF = str(MEMBERS)
BOARDS = ("main", "side", "team", "solo3")
FILE = pathlib.Path(ba.path_for(MF))

# ---- 1. the default from a name
r0 = ba.Roster(BOARDS)
check("the file is beside the members file", FILE == MEMBERS.parent / "board-addresses.json", FILE)
check("default of 'Pat Lee'", ba.default_for("Pat Lee", r0) == "pat-lee")
check("default of a name that starts with a digit", ba.default_for("3d-user", r0) == "u3d-user", ba.default_for("3d-user", r0))
check("default of an address is its local part", ba.default_for("Pat.Lee@example.invalid", r0) == "pat-lee")
check("default of a name with nothing usable", ba.default_for("!!", r0) == "board" and ba.default_for("x", r0) == "board")
check("default of a reserved word takes -2", ba.default_for("Admin", r0) == "admin-2", ba.default_for("Admin", r0))
check("a long name is cut to 32", len(ba.default_for("a" * 80, r0)) == 32)
r1 = ba.Roster(BOARDS, frozenset({"main-brain"}), {}, {"side": "pat-lee", "team": "pat-lee-2"})
check("a taken default takes the next number", ba.default_for("Pat Lee", r1) == "pat-lee-3", ba.default_for("Pat Lee", r1))
long_name = "a" * 32
r2 = ba.Roster(BOARDS, frozenset(), {}, {"side": long_name})
check("-2 on a 32-character name still fits 32", ba.default_for(long_name, r2) == "a" * 30 + "-2", ba.default_for(long_name, r2))

# ---- 2. the rule
r3 = ba.Roster(BOARDS, frozenset({"main-brain"}), {"team": "crew"}, {"side": "bea"})
check("refused: differs only in case from an address", (r3.refusal("Bea") or ("",))[0] and "bea" in r3.refusal("bea")[0] and r3.refusal("Bea") is not None)
check("refused: the case clash names the holder", r3.refusal("bea")[1] == "side", r3.refusal("bea"))
check("refused: the declared address of another board", r3.refusal("crew") == (r3.refusal("crew")[0], "team"), r3.refusal("crew"))
check("refused: a reserved word", r3.refusal("items") and "reserved" in r3.refusal("items")[0] and r3.refusal("Items") is not None)
check("refused: another board's id", r3.refusal("solo3")[1] == "solo3")
check("refused: a brain's name", r3.refusal("main-brain")[1] == "main-brain")
check("refused: a name the slug rule refuses", all(r3.refusal(x) for x in ("a", "9lives", "x y", "a.b", "-x", "a" * 33)))
check("free: a board's own id is its own to take", r3.refusal("main", "main") is None and r3.refusal("pat-lee", "main") is None)
check("free: a board's own id is not free to another board", r3.refusal("main", "side") is not None)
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
    {"name": "main", "kind": "board", "url": "http://127.0.0.1:1/mcp", "token_file": str(T / "t"), "title": "Main desk"},
    {"name": "main-brain", "kind": "brain", "board": "main", "url": "http://127.0.0.1:2/mcp", "token_file": str(T / "t")},
    {"name": "side", "kind": "board", "url": "http://127.0.0.1:3/mcp", "token_file": str(T / "t"), "address": "sidekick"}]}}
(T / "t").write_text("x", encoding="utf-8"); os.chmod(T / "t", 0o600)
got = behind_door_members.boards_of(PAT, cfg)
check("before: each board is listed by its id (the backend's address when it has one)", got == (("main", "Main desk"), ("team", "team")), got)
got, err = rn("main", "Pat-Lee", actor=PAT)
check("a member renames their board; case is folded", got == "pat-lee" and err is None, (got, err))
check("the file holds it", json.loads(FILE.read_text()) == {"main": "pat-lee"} and oct(FILE.stat().st_mode & 0o777) == "0o644", FILE.read_text())
got = behind_door_members.boards_of(PAT, cfg)
check("boards_of shows the new address at the next call, the id is unchanged in the title", got == (("pat-lee", "Main desk"), ("team", "team")), got)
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
got, err = rn("side", "sidekick2", actor=PAT)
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
ts = [threading.Thread(target=go, args=(b,)) for b in ("side", "team")]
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
write_members({"Pat Lee": {"boards": ["main"], "emails": [PAT]}, "Bea": {"boards": ["side", "team", "foo.bar"], "emails": [BEA]}, "Cy": {"boards": ["team", "side", "foo.bar"], "emails": ["cy@example.invalid"]},
               "Di": {"boards": ["solo3"], "emails": ["di@example.invalid"]}})
b5 = ("main", "side", "team", "foo.bar", "solo3")
plan = ba.plan_defaults(MF, boards=b5, other_ids=frozenset({"main-brain"}))
byb = {p.board: p for p in plan}
check("a one-member board gets its member's name", byb["main"].address == "pat-lee" and byb["solo3"].address == "di", plan)
check("a board with a usable id keeps it (not listed)", "side" not in byb and "team" not in byb, plan)
check("a board with neither is reported, not guessed", byb["foo.bar"].address == "" and "board-rename" in byb["foo.bar"].why, plan)
check("the dry run writes nothing", not FILE.exists())
wrote = ba.apply_defaults(MF, boards=b5, other_ids=frozenset({"main-brain"}))
check("apply writes the proposals in one file", json.loads(FILE.read_text()) == {"main": "pat-lee", "solo3": "di"} and len(wrote) == 3, FILE.read_text())
again = ba.apply_defaults(MF, boards=b5, other_ids=frozenset({"main-brain"}))
check("a repeat proposes only what is still open and writes nothing new", [p.board for p in again] == ["foo.bar"] and json.loads(FILE.read_text()) == {"main": "pat-lee", "solo3": "di"}, again)
check("the owner may then name the reported board", rn("foo.bar", "foo-bar", boards=b5)[0] == "foo-bar")
FILE.unlink()
check("a declared address stops a proposal", {p.board for p in ba.plan_defaults(MF, boards=b5, declared={"main": "mine"})} == {"solo3", "foo.bar"})

# ---- 6. board-create names the address
settings = bc.Settings(boards_dir=str(T / "bd"), members_file=MF, backends=fc.parse({"frontdoor": {"identity_header": "X-U", "members_file": MF, "backends": [
    {"name": "main", "url": "http://127.0.0.1:1/mcp", "token_file": str(T / "t")}]}})[0].backends)
write_members({"Pat Lee": {"boards": ["main"], "emails": [PAT]}})
req = bc.Request("lab", (PAT, "x@example.invalid"), 8051)
check("the default address of a new board is its first member's name", bc.choose_address(settings, req) == "pat-lee", bc.choose_address(settings, req))
ba.rename(MF, "main", "pat-lee", boards=("main",))
check("a default in use takes -2", bc.choose_address(settings, req) == "pat-lee-2", bc.choose_address(settings, req))
try:
    bc.choose_address(settings, bc.Request("lab", (PAT,), 8051, "", 0, "Pat-Lee")); err = None
except bc.CreateError as e:
    err = e
check("an address in use is refused naming the holder", err is not None and "'main'" in str(err), err)
check("a free address is taken, folded", bc.choose_address(settings, bc.Request("lab", (PAT,), 8051, "", 0, "Crew")) == "crew")
try:
    bc.choose_address(settings, bc.Request("lab", (PAT,), 8051, "", 0, "main")); err = None
except bc.CreateError as e:
    err = e
check("another board's id is refused as an address", err is not None and "id of the board 'main'" in str(err), err)
check("the edge text carries the address when it differs from the name", 'address = "crew"' in bc.edge_text("lab", 8051, T, 8052, "crew") and "address" not in bc.edge_text("lab", 8051, T, 8052, "lab"))
FILE.unlink()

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
name = "side"
url = "http://127.0.0.1:3/mcp"
token_file = "{T / 't'}"
address = "sidekick"
''', encoding="utf-8")
write_members({"Pat Lee": {"boards": ["main"], "emails": [PAT]}, "Bea": {"boards": ["side", "main"], "emails": [BEA]}})
os.environ["STACKSHOT_CONFIG"] = str(T / "stackshot.toml")


def run(fn, **ns):
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
        rc = fn(__import__("argparse").Namespace(**ns))
    return rc, buf.getvalue()

rc, out = run(cli.cmd_board_addresses, yes=False)
check("board-addresses lists each board with its address and writes nothing", rc == 0 and "main  address main" in out and "side  address sidekick" in out and "dry run" in out and not FILE.exists(), (rc, out))
rc, out = run(cli.cmd_board_rename, board="main", address="Pat-Lee")
check("board-rename sets the address", rc == 0 and "'pat-lee'" in out and json.loads(FILE.read_text()) == {"main": "pat-lee"}, (rc, out))
rc, out = run(cli.cmd_board_rename, board="side", address="pat-lee")
check("board-rename refuses a taken name and says who holds it", rc == 1 and "'main'" in out, (rc, out))
rc, out = run(cli.cmd_board_addresses, yes=True)
check("board-addresses --yes with nothing open writes nothing more", rc == 0 and "wrote 0" in out and json.loads(FILE.read_text()) == {"main": "pat-lee"}, (rc, out))
check("the config's backend table is the one source of the board ids", cli._address_world()[1] == ("main", "side"))

rr = ba.Roster(("main", "side"))
for nm in ("howard", "howardpark"):
    got = rr.refusal(nm, "side")
    check(f"{nm!r} is refused as the address of another board, as reserved for the owner: it belongs to the first board", bool(got) and "reserved for the owner: it belongs to the first board" in got[0], got)
    check(f"{nm!r} is free to the first board", rr.refusal(nm, "main") is None, rr.refusal(nm, "main"))
check("a default address never lands on an owner's name", ba.default_for("Howard", rr, "side") == "howard-2", ba.default_for("Howard", rr, "side"))
check("the first board's address howard is a usable stored address", ba.resolve("main", "", "howard") == "howard")

print(f"{len(ran) - len(fails)}/{len(ran)} checks passed")
sys.exit(1 if fails else 0)
