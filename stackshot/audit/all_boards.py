"""all_boards.py: the scheduled audit over every board of the registry, from the one registry-level unit (stackshot-audit.timer, hourly with `[audit] at = "hourly"`).

There is one unit for the machine, not one per board. Each run reads `boards.listing()` (the main board, then every folder of `[board_create] boards_dir` that holds a readable stackshot.toml), so a board
made by `stackshot board-create` is audited from its next hour with no step and no unit of its own. For each board the run starts `audit.py cue scheduled --registry` as a process of its own, with
STACKSHOT_CONFIG set to that board's toml (the main board keeps the environment's), one board after the other: the same checks and the same outputs (the run record under the board's own state, the
findings sent from its own server) as when the board had a unit, and one board's failure never stops the next. `--registry` makes a board with no [audit] table an audited board; a board that says
`[audit] enabled = false` is left out, and a run already in progress on a board is skipped (exit 0), as the cue's own guard says.

  run(runner=None, boards=None, dry=False)   -> [(board name, exit code | None, text)]
  main(argv)                                 `audit.py boards [--dry-run]` -> 0 once every board it was asked to run has run (a board whose run failed or timed out is named on stderr and counted in the last line, and does not
                                             fail the run, so the unit's scans after it still happen); 1 only when the runner cannot run (the board list cannot be read, or it holds no board); 2 for a usage error
"""
from __future__ import annotations

import os
import subprocess
import sys
from typing import Any, Callable

from stackshot.core import boards as _boards

TIMEOUT = 2 * 3600.0      # one board's run: the ceiling audit.py's running record also uses


def _child(board: Any) -> tuple[list[str], dict[str, str]]:
    cmd = [sys.executable, "-m", "stackshot.audit.audit", "cue", "scheduled", "--registry"]
    env = dict(os.environ)
    if board.config:
        env["STACKSHOT_CONFIG"] = board.config
    return cmd, env


def _run_one(board: Any) -> tuple[int | None, str]:
    cmd, env = _child(board)
    try:
        p = subprocess.run(cmd, env=env, capture_output=True, text=True, timeout=TIMEOUT, check=False)
    except subprocess.TimeoutExpired:
        return None, f"no answer in {int(TIMEOUT)} seconds"
    except OSError as e:
        return None, f"could not start: {e}"
    lines = (p.stdout or p.stderr or "").strip().splitlines()
    return p.returncode, lines[-1] if lines else ""


def run(runner: Callable[[Any], tuple[int | None, str]] | None = None, boards: list[Any] | None = None, dry: bool = False) -> list[tuple[str, int | None, str]]:
    """The audit of every board in `boards` (default `boards.listing()[0]`), in order. `runner(board)` -> (exit code or None when it could not run, its last line); tests give their own."""
    runner = runner or _run_one
    todo = boards if boards is not None else _boards.listing()[0]
    out: list[tuple[str, int | None, str]] = []
    for b in todo:
        if dry:
            out.append((b.name, 0, f"would run with {b.config or 'the environment config'}"))
            continue
        try:
            code, text = runner(b)
        except Exception as e:  # noqa: BLE001  — one board never stops the others
            code, text = None, f"{e.__class__.__name__}: {e}"
        out.append((b.name, code, text))
    return out


def main(argv: list[str]) -> int:
    dry = argv == ["--dry-run"]
    if argv and not dry:
        print("usage: audit.py boards [--dry-run]", file=sys.stderr)
        return 2
    try:
        found, skipped = _boards.listing()
    except Exception as e:  # noqa: BLE001  — the registry cannot be read: nothing ran
        print(f"audit: the board list cannot be read, no board was run: {e.__class__.__name__}: {e}", file=sys.stderr)
        return 1
    for name, why in skipped:
        print(f"audit: board {name} not audited, it cannot be read: {why}", file=sys.stderr)
    if not found:
        print("audit: no board to run", file=sys.stderr)
        return 1
    failed: list[str] = []
    results = run(boards=found, dry=dry)
    for name, code, text in results:
        print(f"audit: board {name}: {text or ('exit ' + str(code))}")
        if code != 0:
            failed.append(name)
            print(f"audit: board {name} FAILED ({'did not finish' if code is None else 'exit ' + str(code)})", file=sys.stderr)
    print(f"audit: {len(results)} boards run, {len(results) - len(failed)} ok, {len(failed)} failed" + (f" ({', '.join(failed)})" if failed else ""))
    return 0      # every board was run: a failed one is named above and never fails the unit, so the scans after the run still happen
