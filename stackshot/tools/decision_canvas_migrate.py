"""tools/decision_canvas_migrate.py — move the canvas link of every open decision out of its ask and into its canvas field; a dry run unless --apply.

A decision made before the field existed names its canvas with a link typed into the ask ("Decide: ... [mockup](.../canvas/96) · Recommend: ..."). The ask now holds no canvas link (the save check
refuses one) and the board draws the canvas on one line under the question from `metadata.canvas`. This finds each open decision's canvas link, sets the field and takes the link text out of the
ask, the Decide part staying (service/canvas_migrate.py has the rules):

  tools/decision_canvas_migrate.py                     every board (this one and the other boards of [board_create] boards_dir): per item the ask before and after, then the counts; writes nothing
  tools/decision_canvas_migrate.py --board NAME        one board only (`main` is this machine's own config; any other name is a folder of the boards folder)
  tools/decision_canvas_migrate.py --apply             write: asks that board's running server (`client.py decision-canvas --apply`), one filing write per item as the author `migration`; no state,
                                                       clock, mover or options change, so an ask on his move stays there
  tools/decision_canvas_migrate.py --json              the result as one JSON object

An item whose ask is no ask once the link is gone, whose canvas is not on the board, that links two canvases or already holds another canvas is `manual`: listed with the reason and left. Idempotent:
a second run finds no link. The dry run reads the board's store and writes nothing. Exit 0 · 1 when a board could not be run or an apply failed · 2 for a bad argument."""
from __future__ import annotations
import os as _os, sys as _sys
if not __package__:   # started as a script (python3 stackshot/<area>/<name>.py): the checkout must be importable
    _here = _os.path.dirname(_os.path.abspath(__file__))
    _sys.path[:] = [_os.path.dirname(_os.path.dirname(_here))] + [p for p in _sys.path if _os.path.abspath(p or ".") != _here]

import argparse
import json
import subprocess
import sys
from typing import Any

from stackshot.core import boards as _boards  # noqa: E402

CLIENT = _os.path.join(_os.path.dirname(_os.path.dirname(_os.path.abspath(__file__))), "fleet", "client.py")


def run_here(apply: bool) -> dict[str, Any]:
    """This process's own board: the dry run reads the store; --apply asks the board's server (the item write path lives there)."""
    if not apply:
        from stackshot.service import canvas_migrate as _cm  # noqa: PLC0415  — at the call: the config is read at import
        from stackshot.web import render as _render  # noqa: PLC0415  — the ask parser; this script runs outside the server, which has not installed its hooks
        return _cm.run(dry=True, parse=_render.parse_ask)
    r = subprocess.run([sys.executable, CLIENT, "decision-canvas", "--apply"], capture_output=True, text=True, timeout=600)
    return {"dry_run": False, "counts": {}, "items": [], "written": 0, "client": (r.stdout + r.stderr).strip(), "failed": r.returncode != 0}


def run_board(b: _boards.Board, apply: bool) -> dict[str, Any]:
    """One board in a child process on its own config (the store and the server address are the config's)."""
    argv = [sys.executable, _os.path.abspath(__file__), "--here", "--json"] + (["--apply"] if apply else [])
    env = {**_os.environ, **({"STACKSHOT_CONFIG": b.config} if b.config else {})}
    r = subprocess.run(argv, capture_output=True, text=True, env=env, timeout=3600)
    try:
        res = json.loads(r.stdout)
        res["board"] = b.name
        return res
    except ValueError:
        tail = (r.stderr.strip().splitlines() or [""])[-1][:300]
        return {"board": b.name, "dry_run": not apply, "counts": {}, "items": [], "written": 0, "error": f"exit {r.returncode}: {tail}"}


def lines_of(res: dict[str, Any]) -> list[str]:
    out: list[str] = []
    for r in res.get("items") or []:
        out.append(f"{r['item']}  {r['state']}  canvas {r['canvas']}" + (f"  ({r['why']})" if r.get("why") else ""))
        out += [f"  before: {r['before']}", f"  after:  {r['after']}"]
    if res.get("client"):
        out.append(res["client"])
    c = res.get("counts") or {}
    out.append(("applied" if not res.get("dry_run") else "dry run (nothing written)") + ": " + (", ".join(f"{k} {v}" for k, v in c.items()) or "-"))
    return out


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--board", default="", metavar="NAME", help="one board only (`main` is this config's own); default: every board")
    ap.add_argument("--apply", action="store_true", help="write through the board's running server (default: list only)")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--here", action="store_true", help="the board of this process's own config only (what each board's child process runs)")
    a = ap.parse_args(argv)
    if a.here:
        res = run_here(a.apply)
        print(json.dumps(res) if a.json else "\n".join(lines_of(res)))
        return 1 if res.get("failed") else 0
    listed, unreadable = _boards.listing()
    boards = [b for b in listed if not a.board or b.name.casefold() == a.board.casefold()]
    if a.board and not boards:
        print(f"decision_canvas_migrate: no board {a.board!r}; the boards are: {', '.join(b.name for b in listed)}", file=sys.stderr)
        return 2
    for name, why in unreadable:
        if not a.board or name.casefold() == a.board.casefold():
            print(f"decision_canvas_migrate: board {name} cannot be read ({why})", file=sys.stderr)
    results = [run_board(b, a.apply) for b in boards]
    broken = [r["board"] for r in results if r.get("error") or r.get("failed")]
    if a.json:
        print(json.dumps({"boards": results}, indent=1))
    else:
        for r in results:
            print(f"== board {r['board']} ==")
            print(r["error"] if r.get("error") else "\n".join(lines_of(r)))
        if broken:
            print(f"{len(broken)} board(s) could not be run: {', '.join(broken)}")
    return 1 if broken else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
