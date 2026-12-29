"""machine_names.py: the names of the fleet's machines, as the machine list a fleet manager posts holds them (service/machines_list.py stores it in <paths.state>/machines-list.json).

A reader of the model layer (a step's text that names a machine, step_commands) may not import the service that owns the list, so this is the one small read of the stored file: the `name` and the `hostname`
of each machine that is not retired, one group of names per machine. It trusts nothing in the file and never raises: no file, a pipe or a link at its path, a file over the size cap, text that is no list, an entry of the
wrong shape: those give no names (an empty list, or the entries that can be read). The file's format is machines_list's; a change there is a change here.

Also the one read of the ids in the names table (paths.fleet_names), so every layer compares a renamed machine's names the same way."""
from __future__ import annotations

import errno
import json
import os
import stat

from stackshot.core import config as _cfg

FILE = "machines-list.json"        # in <paths.state>, as service/machines_list.py FILE
READ_MAX = 1_000_000 + 65536       # as service/machines_list.py READ_MAX: the body cap and a margin for the fields the server adds


def _read() -> bytes | None:
    """The stored file's bytes: None when it is absent, no regular file (a pipe, a device, a folder, a link) or larger than READ_MAX. Opened without blocking and without following a link."""
    try:
        fd = os.open(_cfg.state(FILE), os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW | os.O_NOCTTY)
    except Exception:  # noqa: BLE001  — a path that cannot be built or opened: no names
        return None
    try:
        st = os.fstat(fd)
        if not stat.S_ISREG(st.st_mode) or st.st_size > READ_MAX:
            return None
        chunks, size = [], 0
        while size <= READ_MAX:
            try:
                chunk = os.read(fd, min(65536, READ_MAX + 1 - size))
            except OSError as e:
                if e.errno == errno.EINTR:
                    continue
                return None
            if not chunk:
                break
            chunks.append(chunk)
            size += len(chunk)
        return b"".join(chunks) if size <= READ_MAX else None
    finally:
        os.close(fd)


def renamed() -> dict[str, str]:
    """Every name a machine goes by, lower-cased -> its current name, from the rows of paths.fleet_names that carry an id (6th column): the current name is the 2nd column, and the
    1st, the 2nd and the comma-separated 7th column (former or coming names) all lead to it. Rows sharing an id are one machine. A retired row and a row with no id (`-` or empty)
    are left out, so a table without the column gives {}: nothing is renamed. A name that rows of two ids claim is left out too: it names neither."""
    rows: dict[str, list[list[str]]] = {}
    try:
        for ln in open(_cfg.path("paths", "fleet_names"), encoding="utf-8"):
            c = [x.strip() for x in ln.rstrip("\n").split("\t")]
            if len(c) >= 6 and not ln.startswith("#") and c[1] and c[3].lower() != "retired" and c[5] not in ("", "-"):
                rows.setdefault(c[5], []).append(c)
    except Exception:
        return {}
    out: dict[str, str] = {}
    claims: dict[str, set[str]] = {}
    for ident, same in rows.items():
        now = same[0][1]
        for c in same:
            for n in [c[0], c[1], *(c[6].split(",") if len(c) >= 7 else [])]:
                if n.strip() not in ("", "-"):
                    out[n.strip().lower()] = now
                    claims.setdefault(n.strip().lower(), set()).add(ident)
    return {n: now for n, now in out.items() if len(claims[n]) == 1}


def current_name(name: str, table: "dict[str, str] | None" = None) -> str:
    """A machine's current name for any name it goes by; a name no row with an id lists is returned as it is."""
    return (renamed() if table is None else table).get(str(name).strip().lower(), name)


def aliases(name: str) -> list[str]:
    """Every name, lower-cased, of the machine `name` goes by, `name` itself included."""
    table = renamed()
    now = current_name(name, table).lower()
    return sorted({str(name).strip().lower(), now} | {k for k, v in table.items() if v.lower() == now})


def groups() -> list[tuple[str, ...]]:
    """The names of each machine of the stored list that is not retired: (name, hostname) with an empty one left out, then its former or coming names (`renamed`), one tuple per machine, in the list's order. [] when no list can be read."""
    raw = _read()
    if raw is None:
        return []
    try:
        d = json.loads(raw.decode("utf-8"))
        machines = d.get("machines") if isinstance(d, dict) else None
        former = renamed()
        out: list[tuple[str, ...]] = []
        for m in machines if isinstance(machines, list) else []:
            if not isinstance(m, dict) or m.get("retired") is True:
                continue
            names = tuple(dict.fromkeys(t.strip() for t in (m.get("name"), m.get("hostname")) if isinstance(t, str) and t.strip()))
            if names:
                mine = {former.get(n.lower(), n).lower() for n in names}
                out.append(tuple(dict.fromkeys((*names, *(k for k, v in former.items() if v.lower() in mine and k not in {n.lower() for n in names})))))
        return out
    except Exception:  # noqa: BLE001  — text that is no list gives no names
        return []
