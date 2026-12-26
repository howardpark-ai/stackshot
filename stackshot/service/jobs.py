"""jobs.py: the calls of the jobs record: `post job put|remove` (POST /client/job) and `get jobs` (GET /client/jobs). The rules of a record are registry/jobs.py's; this answers them.

Also the sign-ins of the job walls (web/routes/signins.py): which walls a signed-in person registers, and putting one value in a wall's store. The store is on the machine that runs the job,
and `[job_walls.store] <machine>` names the command that writes it. It is run without a shell as `<command> --board <board> [--member <member>] <name>`, the value on stdin; exit 0 means
stored. No value is kept, logged or read back here, and the command's output is dropped.

A service module: imports point down only."""
from __future__ import annotations

import datetime as dt
import json
import subprocess
import sys
from pathlib import Path
from typing import Any

from stackshot.core import config as _cfg
from stackshot.core import members as _members
from stackshot.registry import connect as _connect
from stackshot.registry import jobs as _jobs
from stackshot.registry import store as _store

_CLIENTS = _cfg.secrets("clients.json")     # the client tokens' record; a token's `member` and `operations` are written there by client.py mint
NO_DATABASE = "this server has no registry database, so it keeps no jobs record"
NO_TABLE = "the registry database has no jobs table yet: run tools/registry_provision.py --migrate"
VALUE_MAX = 16384      # bytes of one sign-in value
STORE_TIMEOUT_S = 30


def _rights(machine: str) -> tuple[str, bool]:
    """(the member, holds the operations mark) of the token whose name is `machine`; ("", False) when its record says neither."""
    try:
        d = json.loads(Path(_CLIENTS).read_text(encoding="utf-8"))[machine]
        member = d.get("member")
        return (member, d.get("operations") is True) if isinstance(member, str) else ("", False)
    except Exception:      # noqa: BLE001  (no record, no rights)
        return "", False


def _who(machine: str) -> tuple[str, tuple[str, ...]]:
    """(the member of the token `machine`, the names of the instance's admins when its record holds the operations mark, else none)."""
    member, operations = _rights(machine)
    return member, tuple(n for p in _members.instance_admins() for n in (p.name, *p.aliases)) if operations else ()


def post(machine: str, body: dict[str, Any]) -> tuple[int, dict[str, Any]]:
    """`machine` is the name the caller's token proves; who may write what is registry/jobs.py."""
    action = body.get("action")
    if action not in ("put", "remove"):
        return 400, {"error": "action = put | remove"}
    s = _connect.settings()
    if s is None:
        return 503, {"error": NO_DATABASE}
    try:
        with _store.writing(s) as w:
            if not _jobs.has_table(w.conn):
                return 503, {"error": NO_TABLE}
            if action == "remove":
                return 200, {"removed": _jobs.remove(w.conn, body.get("name"), body.get("machine"), *_who(machine))}
            row, created, notes = _jobs.put(w.conn, body.get("name"), body, *_who(machine))
        return 200, {"job": row, "created": created, "notes": notes}
    except _jobs.Refused as e:
        return 400, {"error": str(e)}
    except _store.NotReady as e:
        return 503, {"error": str(e)}
    except Exception as e:      # noqa: BLE001  (a database that cannot be reached: its class only, never its text)
        return 503, {"error": f"the jobs record could not be written ({type(e).__name__})"}


def listing(params: dict[str, str], machine: str) -> tuple[int, str, str]:
    """`machine` is the name the caller's token proves; params["machine"] only narrows what that token reads."""
    s = _connect.settings()
    if s is None:
        return 503, "text/plain", NO_DATABASE
    try:
        with _connect.connect(s) as conn:
            if not _jobs.has_table(conn):
                return 503, "text/plain", NO_TABLE
            rows = _jobs.rows(conn, str(params.get("machine") or "").strip(), *_who(machine))
    except _jobs.Refused as e:
        return 400, "text/plain", str(e)
    except Exception as e:      # noqa: BLE001
        return 503, "text/plain", f"the jobs record could not be read ({type(e).__name__})"
    return 200, "application/json", json.dumps({"jobs": rows, "read": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")}, ensure_ascii=False)


def _store_command(machine: str) -> list[str]:
    argv = _cfg.get("job_walls", "store", machine)
    return [str(a) for a in argv] if isinstance(argv, list) else []


def storing() -> bool:
    """True when the config names a store command for some machine. With none there is nowhere to put a value, and the sign-in page is not served."""
    return bool(_cfg.get("job_walls", "store"))


def walls(address: str) -> list[dict[str, Any]] | None:
    """The walls the person at `address` registers (registry/jobs.py `walls`), each with `open`: its machine has a store command. None when the jobs record cannot be read."""
    s = _connect.settings()
    if s is None:
        return None
    try:
        with _connect.connect(s) as conn:
            if not _jobs.has_table(conn):
                return None
            found = _jobs.walls(conn, address)
    except Exception as e:      # noqa: BLE001  (a database that cannot be reached: its class only, never its text)
        print(f"signins: the jobs record could not be read ({type(e).__name__})", file=sys.stderr)
        return None
    return [{**w, "open": bool(_store_command(w["machine"]))} for w in found]


def register_sign_in(address: str, machine: str, board: str, member: str, name: str, value: str) -> str:
    """Put `value` in the store of the wall (machine, board, member; "" for the board's operations wall) under `name` -> "" when stored, else why not: "read" (the jobs record cannot be read),
    "wall" (the person at `address` registers no such name on such a wall), "value" (empty or too long), "store" (the machine has no store command, or the command failed)."""
    found = walls(address)
    if found is None:
        return "read"
    wall = next((w for w in found if (w["machine"], w["board"], w["member"] or "") == (machine, board, member)), None)
    if wall is None or name not in wall["sign_ins"]:
        return "wall"
    value = value.replace("\r\n", "\n").rstrip("\n")      # a form sends a text area's lines as CRLF; a key file of several lines ends in one newline, a one-line token in none
    data = (value + "\n" if "\n" in value else value).encode("utf-8")
    if not value.strip() or len(data) > VALUE_MAX:
        return "value"
    command = _store_command(wall["machine"])
    if not command:
        return "store"
    argv = [*command, "--board", wall["board"], *(["--member", wall["member"]] if wall["member"] else []), name]
    try:
        code: int | str = subprocess.run(argv, input=data, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=STORE_TIMEOUT_S, check=False).returncode
    except (OSError, subprocess.TimeoutExpired) as e:
        code = type(e).__name__
    if code != 0:
        print(f"signins: the store command of {wall['machine']} failed ({code})", file=sys.stderr)
        return "store"
    return ""
