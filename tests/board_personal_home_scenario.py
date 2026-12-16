"""Scenario test: `stackshot board-personal` counts the home instance (the front door's own board, kind personal) as its one member's personal board (core/personal_boards.py, cli.py cmd_board_personal).
Offline and hermetic: real files in a scratch folder, example addresses, an isolated HOME. The boards folder holds no board: the member's personal board is the home instance.

Covers:
  * the dry run lists only the other member (no second board, no `pat-2`) and the member on the home instance is not due;
  * `missing` with the home pair counts that member as holding a board, a home of kind shared does not, and a home with two members on it does not;
  * a personal home instance that lists another member on it does not count (the config reads it as shared).

    tests/run-suite board_personal_home         -> exit 0 / 1"""
import contextlib, io, json, os, pathlib, re, sys, traceback

SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
sys.path.insert(0, SCR); sys.path.insert(0, STACK)
import _scratch, _instance

tmp = _scratch.mkdtemp(prefix="personalhome-"); T = pathlib.Path(tmp)
for k in ("STACKSHOT_FLEET_DIR", "STACKSHOT_URL", "STACKSHOT_AUTH", "BOARD_MCP_AUTH"): os.environ.pop(k, None)
HOME = T / "home"; HOME.mkdir()
os.environ["HOME"] = str(HOME)
for k in ("GIT_CONFIG_GLOBAL", "GIT_CONFIG_SYSTEM"): os.environ[k] = os.devnull

MEMBERS, BOARDS, OWNER_CFG = T / "members.json", T / "boards", T / "owner.toml"
BASE = 9100
PAT, QUE = "pat@one.example", "que@one.example"


def owner_toml(kind="personal"):
    toml = _instance.apply(_instance.base_toml())
    for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"), ("fleet_names", f"{tmp}/names.tsv"),
                     ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"), ("session_links", f"{tmp}/sala"), ("project_touch", f"{tmp}/touch"), ("timezone", "Asia/Dubai")):
        toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
    toml, n = re.subn(r'(?m)^kind = "shared"', f'kind = "{kind}"', toml, count=1); assert n == 1
    return (toml + f'\n[frontdoor]\nidentity_secret_file = "{T}/identity.key"\nmembers_file = "{MEMBERS}"\n'
            f'[behind_frontdoor]\nmembers_file = "{MEMBERS}"\nboard_name = "main"\n'
            f'[board_create]\nboards_dir = "{BOARDS}"\ngbrain_program = "{sys.executable}"\npersonal_port_base = {BASE}\n')


def person(address, boards):
    return {"boards": list(boards), "emails": [address], "invited": {"by": "zed", "at": "2027-01-02T10:00:00+09:00", "google_sub": "sub-" + address[:3]}}


def put(doc, kind="personal"):
    MEMBERS.write_text(json.dumps(doc), encoding="utf-8"); MEMBERS.chmod(0o640)
    OWNER_CFG.write_text(owner_toml(kind), encoding="utf-8")


os.environ["STACKSHOT_CONFIG"] = str(OWNER_CFG)
put({})

from stackshot.core import personal_boards as pb, frontdoor_files, board_create as bc
from stackshot import cli

fails, ran = [], []


def check(name, cond, got=None):
    ran.append(name)
    if not cond:
        fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:300]} ... {str(got)[-700:]}" if got is not None else ""), flush=True)


class FakeMinter:
    def mint(self, name, url, gbrain_home, env=None): return "gbrain_" + "t" * 30


def run(*argv):
    out = io.StringIO()
    real = bc.GbrainMinter
    bc.GbrainMinter = lambda program: FakeMinter()
    try:
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            try:
                code = cli.main(["board-personal", *argv])
            except SystemExit as e:
                code = e.code
    finally:
        bc.GbrainMinter = real
    return code, out.getvalue()


def part_dry_run():
    put({PAT: person(PAT, ["main"]), QUE: person(QUE, ["side"])})
    code, out = run()
    check("dry run: only the other member is planned, not a second board for the home instance's member", code == 0 and "1 member(s) are due" in out and "que" in out and "pat-2" not in out and "pat@" not in out
          and "port 9101" in out and not BOARDS.exists(), (code, out))
    code, out = run("--yes")
    check("--yes makes no board for the home instance's member", not (BOARDS / "pat").exists() and not (BOARDS / "pat-2").exists(), (code, out))


def part_missing():
    put({PAT: person(PAT, ["main"]), QUE: person(QUE, ["side"])})
    pairs = frontdoor_files.member_pairs(str(MEMBERS))
    cfg = {"board": {"kind": "personal"}, "behind_frontdoor": {"members_file": str(MEMBERS), "board_name": "main"}}
    got = pb.missing(pairs, pb.kinds_in(str(BOARDS), cfg))
    check("missing: the member on the personal home instance holds a board", [m for m, _a in got] == [QUE], got)
    check("missing: the home instance is listed with its kind", ("main", "personal") in pb.kinds_in(str(BOARDS), cfg), pb.kinds_in(str(BOARDS), cfg))
    check("missing: with no config given the list is the folder's alone", pb.kinds_in(str(BOARDS)) == [])
    shared = pb.missing(pairs, pb.kinds_in(str(BOARDS), {**cfg, "board": {"kind": "shared"}}))
    check("missing: a shared home instance holds nobody's personal board", [m for m, _a in shared] == [PAT, QUE], shared)
    put({PAT: person(PAT, ["main"]), QUE: person(QUE, ["main"])})
    code, out = run()
    check("two members on a personal home instance: it reads as shared and counts for neither", code == 0 and "2 member(s) are due" in out, (code, out))


try:
    for part in (part_dry_run, part_missing):
        try:
            part()
        except Exception:      # noqa: BLE001
            check(f"{part.__name__} ran to its end", False, traceback.format_exc()[-1500:])
finally:
    pass

print(f"{len(ran) - len(fails)}/{len(ran)} checks passed")
sys.exit(1 if fails else 0)
