"""board_fields.py: the three agents a board itself names, stored in its project record and published in its roster.

The settings file used to name them (`[front] agent`, `[audit] agent`, `[audit] builder` and `main`). A board owns them now: the section `board` of `<store>/project-record.json`, written by
`project.py board-set` (projects/project_verbs.py `board_set`), read by the roster (core/roster.py `fields`, published as `fields` in roster.json) and by the readers that used to ask the settings.

    front          the board's one front agent: the contact of a project that lists no front, the agent a script's question or item is filed under
    audit_agent    the session that runs the board's audit and writes its run record
    builder        who the audit's build findings go to, and its unmoved findings for a project with no builder

A setting left in the file still wins (`[front] agent`, `[audit] agent`, `[audit] builder`, `[audit] main`) until it is deleted; with none, a reader asks here. Stdlib and core only: nothing here
imports a higher layer, so the settings readers of core/ can ask it. A record that is missing, does not parse or holds no such section answers "" for every field, never an error.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any, Mapping

SECTION = "board"
FRONT, AUDIT_AGENT, BUILDER = "front", "audit_agent", "builder"
FIELDS = (FRONT, AUDIT_AGENT, BUILDER)
_CACHE: dict[str, Any] = {"sig": None, "fields": {}}


def parse(section: Any) -> dict[str, str]:
    """The fields of a record's `board` section, validated: {field: agent name}. Raises ValueError for a section that is no object, a field this module does not know or a name that is not text."""
    if section is None:
        return {}
    if not isinstance(section, Mapping):
        raise ValueError("board is not an object")
    out: dict[str, str] = {}
    for k, v in section.items():
        if k not in FIELDS:
            raise ValueError(f"board field {k!r} (one of {', '.join(FIELDS)})")
        if not isinstance(v, str) or not v.strip() or v != v.strip():
            raise ValueError(f"board field {k} is not a name")
        out[k] = v
    return out


def read_file(path: Path) -> dict[str, str]:
    """The fields stored in the record file `path`; {} when it is missing, unreadable or holds none (a damaged section reads as none: the readers fall back as they always did)."""
    try:
        d = json.loads(Path(path).read_text(encoding="utf-8"))
        return parse(d.get(SECTION)) if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _record_path() -> Path:
    from stackshot.core import config as _c      # at the call: config imports the modules that import this one
    return _c.path("paths", "store") / "project-record.json"


def fields() -> dict[str, str]:
    """This board's stored fields, read again only when the record file changed."""
    p = _record_path()
    try:
        st = os.stat(p)
        sig: Any = (str(p), st.st_mtime_ns, st.st_size, st.st_ino)
    except OSError:
        sig = (str(p), None)
    if _CACHE["sig"] != sig:
        _CACHE.update(sig=sig, fields=read_file(p))
    return dict(_CACHE["fields"])


def get(name: str) -> str:
    """One stored field of this board, "" when it holds none (or the settings cannot name the store)."""
    try:
        return fields().get(name, "")
    except Exception:  # noqa: BLE001 — a config without a store path leaves every field unset
        return ""
