"""The board-boundary write rule for a sender written as a session id (service/agent_keys.py `check`), against the live loader: a scratch board's project record and fleet registry.

`message` tells a caller it may pass its session id as `sender`. A pane's transcript id, or its permanent id, that the fleet registry maps to one session is judged as that session, by a name of it the roster
lists. An id nothing maps (a cse_ id, which no registry holds, or an unknown one), and an id whose session's name another session has now, stay `unknown-sender`. A signed-in agent's own id is its own name;
another session's id is still refused.

Run: tests/run-suite agent_key_session_id (a scratch instance; the live board is not touched)."""
import contextlib, io, json, os, pathlib, re, sys

SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
sys.path.insert(0, SCR); sys.path.insert(0, STACK)
import _scratch, _instance

tmp = _scratch.mkdtemp(prefix="agentkeyssid-"); T = pathlib.Path(tmp)
for k in ("STACKSHOT_FLEET_DIR", "STACKSHOT_URL", "STACKSHOT_AUTH", "BOARD_MCP_AUTH"): os.environ.pop(k, None)
toml = _instance.apply(_instance.base_toml())
for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"), ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"),
                 ("session_links", f"{tmp}/sala"), ("project_touch", f"{tmp}/touch"), ("timezone", "Asia/Dubai")):
    toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
(T / "stackshot.toml").write_text(toml, encoding="utf-8")
os.environ["STACKSHOT_CONFIG"] = str(T / "stackshot.toml")
from fastmcp.exceptions import ToolError
from stackshot.core import config as _cfg
from stackshot.fleet import sessions_registry as _sr
from stackshot.projects import project_registry as _pr
from stackshot.service import agent_keys as ak

ran, fails = [], []
def check(name, cond, got=None):
    ran.append(name)
    if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:600]}" if got is not None else ""))

def uid(n): return f"00000000-0000-4000-8000-{n:012d}"

def row(n, name, state="live", aliases=()):
    """A registry row: permanent id uid(n), one transcript uid(100 + n)."""
    return uid(n), {"id": uid(n), "name": name, "state": state, "aliases": list(aliases), "transcripts": [{"id": uid(100 + n), "at": "2026-01-01T00:00:00Z"}]}

# listed: on the board's record. renamed: listed under the name it had before. stranger: in the registry, on no roster. gone: retired, and its name is another session's now.
(T / "sala" / "a").mkdir(parents=True)
(T / "sala" / "a" / _sr.FILE).write_text(json.dumps({"schema": _sr.SCHEMA, "sessions": dict([
    row(1, "home-back"), row(2, "new-name", aliases=["old-listed"]), row(3, "stranger"), row(4, "taken", state="retired"), row(5, "taken")])}), encoding="utf-8")
p = _pr.record_path(); p.parent.mkdir(parents=True, exist_ok=True)
p.write_text(json.dumps({"schema": 1, "projects_schema": 1, "projects": {f"prj_{1:08x}": {"page": "projects/alpha", "status": "active",
                         "agents": {n: {"front": False} for n in ("home-back", "old-listed", "taken")}}}}), encoding="utf-8")

def judged(sender, mode="enforce", signed=""):
    """The ToolError text of one `message` call, "" when it goes through."""
    _cfg.CFG["agent_keys"] = {"mode": mode}
    args = {"sender": sender, "to": "x", "text": "x"}
    with contextlib.redirect_stderr(io.StringIO()), contextlib.redirect_stdout(io.StringIO()):
        try:
            if signed: args = ak.sign("message", args, signed)
            ak.check("message", args, signed=signed)
        except ToolError as e: return str(e)
    return ""

check("the name of a listed agent passes", judged("home-back") == "", judged("home-back"))
for label, sender in (("transcript id", uid(101)), ("permanent id", uid(1)), ("transcript id in capitals", uid(101).upper())):
    check(f"a listed agent's {label} passes", judged(sender) == "", judged(sender))
check("the id of an agent the roster lists by an old name passes", judged(uid(102)) == "", judged(uid(102)))
for label, sender in (("of a session on no roster", uid(103)), ("that nothing maps", uid(999)), ("of a cloud session", "cse_" + "0" * 8),
                      ("of a retired session whose name another has now", uid(104))):
    check(f"an id {label} is unknown-sender", "not a registered agent" in judged(sender), judged(sender))
check("signed in: the agent's own session id goes through", judged(uid(101), "observe", signed="home-back") == "", judged(uid(101), "observe", signed="home-back"))
got = judged(uid(102), "observe", signed="home-back")
check("signed in: another session's id is refused", "signed in as the agent home-back" in got, got)

print(("ok" if not fails else "FAILED") + f": agent keys session id scenario, {len(ran)} checks" + (f", {len(fails)} failed" if fails else "")); sys.stdout.flush()
os._exit(1 if fails else 0)
