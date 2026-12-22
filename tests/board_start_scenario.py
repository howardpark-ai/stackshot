"""Scenario test: each kind of board starts. A board's server imports stackshot.web.server, and with it core/config.py, which loads the board's file at import, so anything the
load cannot do there is a server that never starts. The files have the shapes of a real box: the instance config (the main board's ~/.config/stackshot/stackshot.toml) behind the
front door, and boards rendered by board-create's own renderer (cli.board_files), each opening with the include line of a shared base. HOME is a scratch folder that holds the
instance config and nothing else, invented people, and every board is imported in a fresh interpreter.

  1  the main board starts
  2  a shared and a personal board behind the front door, each with an include line, start, with the base's keys and the instance config's tables read

    tests/run-suite board_start          → exit 0 / 1"""
import json, os, pathlib, subprocess, sys, tomllib, types

SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
sys.path.insert(0, SCR); sys.path.insert(0, STACK)
import _scratch, _instance

T = pathlib.Path(_scratch.mkdtemp(prefix="board-start-"))
HOME = T / "home"; (HOME / ".config/stackshot").mkdir(parents=True)
os.environ["HOME"] = str(HOME)
for k in ("STACKSHOT_CONFIG", "BOARD_MCP_CONFIG", "STACKSHOT_FLEET_DIR", "STACKSHOT_URL", "STACKSHOT_AUTH", "BOARD_MCP_AUTH"):
    os.environ.pop(k, None)

MAIN = HOME / ".config/stackshot/stackshot.toml"
MEMBERS = T / "members.json"
MEMBERS.write_text(json.dumps({"ada": {"boards": ["main", "den", "solo"], "emails": ["ada@example.invalid"]}}), encoding="utf-8")
MAIN.write_text(_instance.apply(_instance.base_toml()) + f'\n[behind_frontdoor]\nmembers_file = "{MEMBERS}"\nboard_name = "main"\n'
                '\n[sessions_proxy]\nurl = "https://192.0.2.10:8445"\nhost = "sessions.example.test"\n', encoding="utf-8")
BASE = T / "base.toml"
BASE.write_text('[board]\nonly_in_base = "from-the-base"\n', encoding="utf-8")

from stackshot import cli
from stackshot.core import board_create as bc

fails, ran = [], []


def check(name, cond, got=None):
    ran.append(name)
    if not cond:
        fails.append(name); print(f"FAIL {name}" + (f": {str(got)[-1500:]}" if got is not None else ""), flush=True)


def board(name, port, kind):
    """A board as board-create writes it from the instance config, with the include line at the top."""
    home = T / "boards" / name
    home.mkdir(parents=True)
    plan = types.SimpleNamespace(name=name, home=home, admin="ada", address="postgresql://example.invalid/x")
    req = bc.Request(name, ("ada@example.invalid",), port, kind=kind)
    text, _ = cli.board_files(plan, req, tomllib.loads(MAIN.read_text()), str(MEMBERS))
    path = home / "stackshot.toml"
    path.write_text(f'include = "{BASE}"\n' + text, encoding="utf-8")
    return path


START = """
import json
import stackshot.web.server
from stackshot.core import config
print(json.dumps({"board": config.CFG.get("board") or {}, "sessions": "sessions_proxy" in config.CFG}))
"""


def start(path):
    """The server's imports in an interpreter of its own, on the board file `path`: (what it read, None), or (None, its stderr)."""
    env = {**os.environ, "STACKSHOT_CONFIG": str(path), "PYTHONPATH": STACK, "STACKSHOT_AUTH": "off"}      # no sign-in client in the scratch HOME
    r = subprocess.run([sys.executable, "-c", START], capture_output=True, text=True, env=env, cwd=STACK, timeout=120)
    return (json.loads(r.stdout.strip().splitlines()[-1]), None) if r.returncode == 0 else (None, r.stderr)


got, err = start(MAIN)
check("1 the main board starts", got and got["sessions"], err or got)
for name, port, kind in (("den", 8061, "shared"), ("solo", 8071, "personal")):
    got, err = start(board(name, port, kind))
    check(f"2 a {kind} board behind the front door with an include line starts", got is not None, err)
    check(f"2 ...the {kind} board reads the base's key, its own kind and the instance config's table",
          got and got["board"].get("only_in_base") == "from-the-base" and got["board"].get("kind") == kind and got["sessions"], err or got)

print(f"\n{len(ran) - len(fails)}/{len(ran)} checks passed")
sys.exit(1 if fails else 0)
