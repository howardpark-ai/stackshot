"""config_drift.py: the report-only drift check of the layered config (core/config.py `include`), a part of the audit run.

Boards may include one base file of the settings every board shares. This check reads each board's own file and the base it includes (the loader's own include rule, config._include_path) and says:
  1. a key a board's own file sets to the same value as the base (the board file need not say it);
  2. a key set in two or more of the files (the base and the board files) to different values, that matches no pattern of the base's `[config_layering] per_board` list
     (glob patterns over "table.key", e.g. `paths.*`, `board.kind`; a key of no table is just its name).
It is a report: nothing is refused, changed or gated, and a reload never looks at it. A board whose file cannot be read is named, never fatal. A value is NEVER printed (it may be a secret):
a line holds a key name and, for 2, the names of the files that hold it. With no board including a base the answer is empty: no line, no cost beyond reading the board files.

    from stackshot.audit import config_drift
    config_drift.read()   → {"checked": bool, "note": str, "lines": [str, ...]}
"""
from __future__ import annotations

import fnmatch
import tomllib
from pathlib import Path
from typing import Any

from stackshot.core import boards as _boards
from stackshot.core import config as _cfg

HEAD = "config drift (a report only: nothing is refused, changed or gated)"


def _flat(doc: dict[str, Any]) -> dict[str, Any]:
    return {k: v for k, v in _cfg._flat(doc).items() if v != {}}      # the loader's own flattening; an empty table is no setting


def _layers(p: Path) -> tuple[dict[str, Any], Path | None, dict[str, Any]]:
    """(the file's own tables, the base it includes or None, the base's tables): the two layers config.read() merges, read apart with the loader's own include rule (config._include_path).
    Raises OSError or ValueError for a file, an include or a base that cannot be read (no merge here: the layers stay apart)."""
    with open(p, "rb") as f:
        own = tomllib.load(f)
    if "include" not in own:
        return own, None, {}
    inc = own.pop("include")
    if not isinstance(inc, str) or not inc.strip():
        raise _cfg.IncludeError("include is no path")
    bp = _cfg._include_path(p, inc)
    with open(bp, "rb") as f:
        base = tomllib.load(f)
    if "include" in base:
        raise _cfg.IncludeError("the base has an include of its own")
    return own, bp, base


def _same(a: Any, b: Any) -> bool:
    return type(a) is type(b) and a == b


def _patterns(bases: dict[Path, dict[str, Any]]) -> list[str]:
    """The `[config_layering] per_board` patterns of every base read, in order, once each."""
    out: list[str] = []
    for doc in bases.values():
        sec = doc.get("config_layering")
        v = sec.get("per_board") if isinstance(sec, dict) else None
        out += [x.strip() for x in v if isinstance(x, str) and x.strip() and x.strip() not in out] if isinstance(v, list) else []
    return out


def lines_of(boards: list[tuple[str, Path]], skipped: list[str] | None = None) -> list[str]:
    """The finding lines for `boards` ((name, config file) of each board; `skipped`: names of boards the registry could not read). [] when no board includes a base."""
    bases: dict[Path, dict[str, Any]] = {}
    own: dict[str, dict[str, Any]] = {}                  # board name -> its own flat keys
    base_of: dict[str, Path | None] = {}
    unread: list[str] = [str(n) for n in (skipped or [])]
    seen: dict[str, str] = {}                            # real path of a board file -> the first board that has it (a file shared by two boards is one file)
    for name, conf in boards:
        real = str(Path(conf).resolve())
        if real in seen:
            continue
        try:
            doc, bp, base = _layers(Path(conf))
        except (OSError, ValueError) as e:
            unread.append(f"{name} ({type(e).__name__})")
            continue
        seen[real] = name
        own[name], base_of[name] = _flat(doc), bp
        if bp is not None:
            bases[bp.resolve()] = base
    if not bases:
        return []
    per_board = _patterns(bases)
    out: list[str] = []
    for name in sorted(own):                                      # 1: a board key equal to its base's
        bp = base_of[name]
        if bp is None:
            continue
        flat_base = _flat(bases[bp.resolve()])
        for k in sorted(own[name]):
            if k in flat_base and _same(own[name][k], flat_base[k]):
                out.append(f"{HEAD}: board {name} sets {k} to the base's own value; the board file can leave it out")
    files: dict[str, dict[str, Any]] = {f"board {n}": own[n] for n in own}
    for bp, doc in bases.items():
        files[f"base {bp.name}" if sum(1 for q in bases if q.name == bp.name) == 1 else f"base {bp}"] = _flat(doc)
    keys = sorted({k for f in files.values() for k in f})
    for k in keys:                                                # 2: a key in two or more files with different values, and no per_board pattern
        held = {n: f[k] for n, f in files.items() if k in f}
        if len(held) < 2 or any(fnmatch.fnmatchcase(k, p) for p in per_board):
            continue
        vals = list(held.values())
        if all(_same(vals[0], v) for v in vals[1:]):
            continue
        out.append(f"{HEAD}: {k} differs between {', '.join(sorted(held))} and is on no per_board pattern")
    out += [f"{HEAD}: board {u} not read" for u in sorted(unread)]
    return out


def read() -> dict[str, Any]:
    """The check on this process's boards (boards.listing(): the main board's file is the process's own, each other board's its stackshot.toml). Never raises: a check that fails is a check not made."""
    try:
        found, skipped = _boards.listing()
        lines = lines_of([(b.name, Path(b.config) if b.config else _cfg.PATH) for b in found], [n for n, _why in skipped])
    except Exception as e:  # noqa: BLE001
        return {"checked": False, "note": f"the check failed: {type(e).__name__}", "lines": []}
    return {"checked": True, "note": "", "lines": lines}


def main(argv: list[str] | None = None) -> int:
    for ln in read()["lines"]:
        print(ln)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
