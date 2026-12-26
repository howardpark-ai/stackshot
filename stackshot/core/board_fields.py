"""board_fields.py: the agents a board itself names, stored in its project record and published in its roster.

The settings file used to name them (`[front] agent`, `[audit] agent`, `[audit] builder` and `main`). A board owns them now: the section `board` of `<store>/project-record.json`, written by
`project.py board-set` (projects/project_verbs.py `board_set`), read by the roster (core/roster.py `fields`, published as `fields` in roster.json) and by the readers that used to ask the settings.

    front          the board's one front agent: the contact of a project that lists no front, the agent a script's question or item is filed under
    back           the front's own back agent: while set, the front takes no background work (fleet/front_door.py). A server from before this field reads a section that holds it as damaged, so take it
                   off (`board-set back ""`) before going back to one
    audit_agent    the session that runs the board's audit and writes its run record
    builder        who the audit's build findings go to, and its unmoved findings for a project with no builder

    front_agent    the front's own entry, one object {name, mandate_line, keeper} beside `front` (`name` is the front's name). It stands in for the front's line on the `agents` map of the project the front serves
                   (lay_front_agent) when that map does not list it, so the front's mandate text, keeper mark and membership of the project do not depend on a line of the project's entry

`front` and `back` each keep the session's permanent id beside the name (`front_id`, `back_id`; fleet/sessions_registry.py), where the fleet tool resolves the name at the write. A reader gets the name that session has
now, never the id (`current`, `named`): the board follows a renamed session with no alias and no write. With no id, no registry or an id it does not hold, the stored name stands. A server from before these keys reads a
section that holds one as damaged: take them out of the record by hand before going back to one.

A setting left in the file still wins (`[front] agent`, `[audit] agent`, `[audit] builder`, `[audit] main`) until it is deleted; with none, a reader asks here. Stdlib and core only: nothing here
imports a higher layer, so the settings readers of core/ can ask it. A record that is missing, does not parse or holds no such section answers "" for every field, never an error.
"""
from __future__ import annotations

import json
import logging
import os
from pathlib import Path
from typing import Any, Callable, Mapping

log = logging.getLogger(__name__)

SECTION = "board"
FRONT, BACK, AUDIT_AGENT, BUILDER = "front", "back", "audit_agent", "builder"
FRONT_AGENT = "front_agent"
ID_KEYS = {FRONT: "front_id", BACK: "back_id"}          # the key that keeps the field's permanent session id
NAME_OF: Callable[[str], str | None] | None = None      # permanent id -> the session's name now; fleet/sessions_registry.py sets it (core/ may not import it)
_TOLD: set[tuple[str, str, str]] = set()                 # the followed names already logged, one line each a process
FIELDS = (FRONT, BACK, AUDIT_AGENT, BUILDER)             # the fields that hold one agent name
_AGENT_KEYS = ("name", "mandate_line", "keeper")
_CACHE: dict[str, Any] = {"sig": None, "fields": {}}


def _name_ok(v: Any) -> bool:
    return isinstance(v, str) and bool(v.strip()) and v == v.strip()


def parse_front_agent(obj: Any, front: str) -> dict[str, Any]:
    """The `front_agent` object validated: {name, mandate_line, keeper}; `name` is `front` (the board's front, which must be set), `mandate_line` a non-empty line of text, `keeper` a boolean (default false). Raises ValueError."""
    if not isinstance(obj, Mapping):
        raise ValueError("board field front_agent is not an object")
    extra = [k for k in obj if k not in _AGENT_KEYS]
    if extra:
        raise ValueError(f"board field front_agent has {extra[0]!r} (one of {', '.join(_AGENT_KEYS)})")
    if not _name_ok(obj.get("name")) or obj["name"] != front:
        raise ValueError("board field front_agent.name is not the board's front" if front else "board field front_agent needs the board's front to be set")
    line = obj.get("mandate_line")
    if not isinstance(line, str) or not line.strip() or "\n" in line:
        raise ValueError("board field front_agent.mandate_line is not a line of text")
    keeper = obj.get("keeper", False)
    if not isinstance(keeper, bool):
        raise ValueError("board field front_agent.keeper is not true or false")
    return {"name": front, "mandate_line": line.strip(), "keeper": keeper}


def parse(section: Any) -> dict[str, Any]:
    """The fields of a record's `board` section, validated: {field: agent name}, and `front_agent` as its object. Raises ValueError for a section that is no object, a field this module does not know, a name that is not text or a front_agent that is not valid (parse_front_agent)."""
    if section is None:
        return {}
    if not isinstance(section, Mapping):
        raise ValueError("board is not an object")
    out: dict[str, Any] = {}
    for k, v in section.items():
        if k == FRONT_AGENT or k in ID_KEYS.values():
            continue
        if k not in FIELDS:
            raise ValueError(f"board field {k!r} (one of {', '.join((*FIELDS, FRONT_AGENT))})")
        if not isinstance(v, str) or not v.strip() or v != v.strip():
            raise ValueError(f"board field {k} is not a name")
        out[k] = v
    for k, key in ID_KEYS.items():
        if key in section:
            if k not in out or not _name_ok(section[key]):
                raise ValueError(f"board field {key} is not the session id of a stored {k}")
            out[key] = section[key]
    if FRONT_AGENT in section:
        out[FRONT_AGENT] = parse_front_agent(section[FRONT_AGENT], out.get(FRONT, ""))
    return out


def current(flds: Mapping[str, Any]) -> dict[str, Any]:
    """`flds` (a section as `parse` answers it) with each name that has a session id beside it brought up to the name that session has now; `front_agent.name` follows `front`. The ids stay."""
    out = dict(flds)
    for field, key in ID_KEYS.items():
        sid, was = out.get(key), out.get(field)
        now = NAME_OF(sid) if NAME_OF and sid else None
        if not now or now == was:
            continue
        if (field, str(was), now) not in _TOLD:
            _TOLD.add((field, str(was), now))
            log.info("board field %s: the session stored as %s is now %s", field, was, now)
        out[field] = now
        if field == FRONT and isinstance(out.get(FRONT_AGENT), Mapping):
            out[FRONT_AGENT] = {**out[FRONT_AGENT], "name": now}
    return out


def named(flds: Mapping[str, Any]) -> dict[str, Any]:
    """What a reader is given: `current` without the id keys, so names only (the roster publishes it)."""
    return {k: v for k, v in current(flds).items() if k not in ID_KEYS.values()}


def served_project(ents: Mapping[str, Any], flds: Mapping[str, Any]) -> str:
    """The id of the project the board's stored `front_agent` is laid on (lay_front_agent), "" when it is laid on none: no front_agent stored, a record entry that lists the front already, or no active project that has an
    `agents` map and a prefix (its `agent_prefix`, its `name`, its page key with `/` read as `-`) the front's name starts with (`<prefix>-`). The longest prefix first, then the lower page key, then the lower id."""
    fa = flds.get(FRONT_AGENT) if isinstance(flds, Mapping) else None
    if not isinstance(fa, Mapping) or not _name_ok(fa.get("name")):
        return ""
    fold = fa["name"].casefold()
    if any(isinstance(e, Mapping) and isinstance(e.get("agents"), Mapping) and any(str(n).casefold() == fold for n in e["agents"]) for e in ents.values()):
        return ""                                         # the record lists the front already: nothing is laid
    best: tuple[int, str, str] | None = None
    for pid, e in sorted(ents.items()):
        ag = e.get("agents") if isinstance(e, Mapping) else None
        if not isinstance(ag, Mapping) or str(e.get("status") or "active").casefold() == "archived":
            continue
        page = str(e.get("page") or "").strip().strip("/")
        for pre in {str(e.get("agent_prefix") or "").strip(), str(e.get("name") or "").strip(), page.replace("/", "-")}:
            if pre and fold.startswith(pre.casefold() + "-"):
                cand = (-len(pre), page, pid)
                if best is None or cand < best:
                    best = cand
    return best[2] if best else ""


def lay_front_agent(ents: Mapping[str, Any], flds: Mapping[str, Any]) -> Mapping[str, Any]:
    """The record's entries (id -> entry) with the board's `front_agent` laid as the front's row on the `agents` map of the project it serves (served_project), when no entry lists the front: {front: true, role: front,
    mandate_line, keeper?}. No such project lays nothing. `keeper` is laid only where no agent of the map is flagged keeper already. `ents` itself is not changed: the answer is the same object when nothing is laid."""
    pid = served_project(ents, flds)
    if not pid:
        return ents
    fa = flds[FRONT_AGENT]; name = fa["name"]
    e = ents[pid]; ag = dict(e["agents"])
    row: dict[str, Any] = {"role": "front", "mandate_line": str(fa.get("mandate_line") or "")}
    if fa.get("keeper") is True and not any(isinstance(a, Mapping) and a.get("keeper") for a in ag.values()):
        row["keeper"] = True
    ag[name] = row
    return {**ents, pid: {**e, "agents": ag}}


def read_file(path: Path) -> dict[str, Any]:
    """`named` of the fields stored in the record file `path` (`_stored`)."""
    return named(_stored(path))


def _stored(path: Path) -> dict[str, Any]:
    """The fields stored in the record file `path`; {} when it is missing, unreadable or holds none (a damaged section reads as none: the readers fall back as they always did)."""
    try:
        d = json.loads(Path(path).read_text(encoding="utf-8"))
        return parse(d.get(SECTION)) if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _record_path() -> Path:
    from stackshot.core import config as _c      # at the call: config imports the modules that import this one
    return _c.path("paths", "store") / "project-record.json"


def fields() -> dict[str, Any]:
    """This board's stored fields, read again only when the record file changed."""
    p = _record_path()
    try:
        st = os.stat(p)
        sig: Any = (str(p), st.st_mtime_ns, st.st_size, st.st_ino)
    except OSError:
        sig = (str(p), None)
    if _CACHE["sig"] != sig:
        _CACHE.update(sig=sig, fields=_stored(p))
    return named(_CACHE["fields"])


def get(name: str) -> str:
    """One stored field of this board, "" when it holds none (or the settings cannot name the store)."""
    try:
        return fields().get(name, "")
    except Exception:  # noqa: BLE001 — a config without a store path leaves every field unset
        return ""


def laid(ents: Mapping[str, Any]) -> Mapping[str, Any]:
    """`ents` with this board's stored front_agent laid (lay_front_agent); `ents` itself when the board stores none or its fields cannot be read."""
    try:
        return lay_front_agent(ents, fields())
    except Exception:  # noqa: BLE001 — a config without a store path leaves every entry as it is
        return ents
