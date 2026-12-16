"""tools/rename_session_refs.py: after a session was renamed, the open items of its board name the new name where they named the old one.

An agent rename (a project's agent entry renamed in place) moves the project record, the keeper mark, the board's fields and the page, and, when it runs on the board's server, the open items' references too
(service/session_refs.py). A rename made with `tools/project.py agent-rename` writes the record file directly and does not reach the items; this is the tool for that case, and for a board whose items were
left behind by an older rename:

  tools/rename_session_refs.py --board BOARD --old OLD --new NEW            dry run (the default): counts per field and the numbers of the open items that would change; no item text, nothing written
  tools/rename_session_refs.py --board BOARD --old OLD --new NEW --apply    write them: one filing write per item, as the author `migration`; no mover, hand-off, state or clock moves, nobody is told

What follows, on open items only: mover, then, needs, the next lines and steps that OLD wrote (the line keeps its number, text and done state; only the name changes), the open steps' `by`, the open hand-off's
from and to, and OLD as a whole word in an option line or the brief. A closed item, the timeline, the History and a longer name that starts with OLD (`OLD-extra`) stay as written. A second run finds nothing.

It asks the board's own server (`client.py --board BOARD rename-session-refs`, this machine's token), so the server must be running. Stdlib only. Exit 0 · 1 refused, not reached or misused."""
from __future__ import annotations
import os as _os, sys as _sys
if not __package__:   # started as a script (python3 stackshot/<area>/<name>.py): the checkout must be importable
    _here = _os.path.dirname(_os.path.abspath(__file__))
    _sys.path[:] = [_os.path.dirname(_os.path.dirname(_here))] + [p for p in _sys.path if _os.path.abspath(p or ".") != _here]

import argparse
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def command(board: str, old: str, new: str, apply: bool) -> list[str]:
    """The client call this tool makes."""
    return [sys.executable, str(ROOT / "stackshot" / "fleet" / "client.py"), "--board", board, "rename-session-refs", old, new] + (["--apply"] if apply else [])


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="rename_session_refs.py", description="open items follow a renamed session (dry run unless --apply)")
    ap.add_argument("--board", required=True, help="the board whose items are moved")
    ap.add_argument("--old", required=True, help="the session's old name")
    ap.add_argument("--new", required=True, help="the session's new name")
    ap.add_argument("--apply", action="store_true", help="write the changes (without it: a dry run)")
    a = ap.parse_args(argv)
    return subprocess.run(command(a.board.strip(), a.old.strip(), a.new.strip(), a.apply)).returncode


if __name__ == "__main__":
    raise SystemExit(main())
