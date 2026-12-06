"""machine_names.py: the names of the fleet's machines, as the machine list a fleet manager posts holds them (service/machines_list.py stores it in <paths.state>/machines-list.json).

A reader of the model layer (a step's text that names a machine, step_commands) may not import the service that owns the list, so this is the one small read of the stored file: the `name` and the `hostname`
of each machine that is not retired, one group of names per machine. It trusts nothing in the file and never raises: no file, a pipe or a link at its path, a file over the size cap, text that is no list, an entry of the
wrong shape: those give no names (an empty list, or the entries that can be read). The file's format is machines_list's; a change there is a change here."""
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


def groups() -> list[tuple[str, ...]]:
    """The names of each machine of the stored list that is not retired: (name, hostname) with an empty one left out, one tuple per machine, in the list's order. [] when no list can be read."""
    raw = _read()
    if raw is None:
        return []
    try:
        d = json.loads(raw.decode("utf-8"))
        machines = d.get("machines") if isinstance(d, dict) else None
        out: list[tuple[str, ...]] = []
        for m in machines if isinstance(machines, list) else []:
            if not isinstance(m, dict) or m.get("retired") is True:
                continue
            names = tuple(dict.fromkeys(t.strip() for t in (m.get("name"), m.get("hostname")) if isinstance(t, str) and t.strip()))
            if names:
                out.append(names)
        return out
    except Exception:  # noqa: BLE001  — text that is no list gives no names
        return []
