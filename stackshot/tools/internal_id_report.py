"""tools/internal_id_report.py — the open items whose title, next line or description show an internal id (read only).

A message id (`m-` and eight hex digits) or a session id (a uuid) is for the server's own records; a person who reads the board should not meet one. This lists each OPEN item
(status `open`, held and parked ones included) whose subject, next (the stored text and each stored step), description or ask holds one, so its mover can reword it.
It writes nothing (there is no --apply: an item is reworded by its mover, with update), and makes no network or model call. The link an item keeps to its message is `metadata.request.message`;
that field is not text a person reads and is not looked at.

  tools/internal_id_report.py              `<id>: <field>: <line>` for every such line
  tools/internal_id_report.py --store DIR  read the items from DIR (a copy of the store) instead of [paths] store

Exit 0 when the store was read whole (no output when nothing matches); 2 when the store is no folder or cannot be read; 3 when some item file could not be read or parsed (what was found is still printed)."""
from __future__ import annotations
import os as _os, sys as _sys
if not __package__:   # started as a script (python3 stackshot/<area>/<name>.py): the checkout must be importable
    _here = _os.path.dirname(_os.path.abspath(__file__))
    _sys.path[:] = [_os.path.dirname(_os.path.dirname(_here))] + [p for p in _sys.path if _os.path.abspath(p or ".") != _here]

import argparse
import re
import sys
from pathlib import Path
from typing import Any

from stackshot.core import config as _cfg  # noqa: E402  ([paths] store)
from stackshot.tools import next_report as _nr  # noqa: E402  (its load_all and shown: the store reader the report tools share)

INTERNAL_ID = re.compile(r"\bm-[0-9a-f]{8}\b|\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b")


def fields(item: dict[str, Any]) -> list[tuple[str, str]]:
    """The (field, text) pairs of one item that a person reads: subject, next, each stored step, description, ask."""
    meta = item.get("metadata") if isinstance(item.get("metadata"), dict) else {}
    steps = meta.get("steps") if isinstance(meta.get("steps"), list) else []
    out = [("title", item.get("subject")), ("next", meta.get("next"))]
    out += [("next", s.get("text")) for s in steps if isinstance(s, dict)]
    out += [("description", item.get("description")), ("ask", meta.get("ask"))]
    return [(f, str(t)) for f, t in out if isinstance(t, str) and t.strip()]


def findings(items: dict[str, dict[str, Any]]) -> list[tuple[str, str, str]]:
    """[(shown id, field, line)] for the open items, in id order, one row per line that holds an id (a line repeated in next and its steps once)."""
    out: list[tuple[str, str, str]] = []
    for gid in sorted(items, key=_nr.num):
        if items[gid].get("status") != "open":
            continue
        seen: set[tuple[str, str]] = set()
        for field, text in fields(items[gid]):
            for ln in text.splitlines():
                ln = ln.strip()
                if ln and INTERNAL_ID.search(ln) and (field, ln) not in seen:
                    seen.add((field, ln))
                    out.append((_nr.shown(gid), field, ln))
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="The open items whose title, next line, description or ask show an internal message or session id (read only).")
    ap.add_argument("--store", help="read the items from this folder (a copy of the store) instead of [paths] store")
    a = ap.parse_args(argv)
    try:
        store = Path(a.store).expanduser() if a.store else _cfg.path("paths", "store")
    except Exception as e:  # noqa: BLE001
        print(f"store: cannot be found ({type(e).__name__}: {e})", file=sys.stderr)
        return 2
    if not store.is_dir():
        print(f"{'--store ' if a.store else '[paths] store '}{store}: not a folder", file=sys.stderr)
        return 2
    skipped: list[Path] = []
    items = _nr.load_all(store, skipped)
    for shown, field, ln in findings(items):
        print(f"{shown}: {field}: {ln}")
    if skipped:
        print(f"{len(skipped)} item file(s) of {store} could not be read or parsed; the output may miss text", file=sys.stderr)
        return 3
    return 0


if __name__ == "__main__":
    sys.exit(main())
