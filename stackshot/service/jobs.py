"""jobs.py: the calls of the jobs record: `post job put|remove` (POST /client/job) and `get jobs` (GET /client/jobs). The rules of a record are registry/jobs.py's; this answers them.

A service module: imports point down only."""
from __future__ import annotations

import datetime as dt
import json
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
