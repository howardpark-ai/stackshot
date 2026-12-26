"""all_boards.py: the board health check over every board of the registry, from the one registry-level unit (stackshot-health.timer, every 30 minutes).

One unit for the machine, as the audit has (audit/all_boards.py): each run reads `boards.listing()` (the main board, then every folder of `[board_create] boards_dir` that holds a readable stackshot.toml) and starts
`python -m stackshot.health.run` as a process of its own for each board, with STACKSHOT_CONFIG set to that board's toml (the main board keeps the environment's) and STACKSHOT_MAIN_CONFIG naming the main board's
config, which is where the main board's operator is read from. One board after the other; one board's failure, or a board that cannot be read, never stops the next. A board whose config says `[health] mode = "off"`
does nothing (its run says so); a board with no server of its own (a client-only copy) is not run.

  run(runner=None, boards=None, dry=False)   -> [(board name, exit code | None, text)]
  main(argv)                                 `health boards [--dry-run]` -> 0 once every board was run (a board that failed is named on stderr); 1 when the board list cannot be read or holds no board; 2 for usage"""
from __future__ import annotations

import os
import subprocess
import sys
from typing import Any, Callable

from stackshot.core import boards as _boards
from stackshot.core import proc as _proc

TIMEOUT = 25 * 60.0      # one board's run: the unit's own limit is 30 minutes for all of them; a board's model calls stop at [health] max_minutes


def _child(board: Any) -> tuple[list[str], dict[str, str]]:
    cmd = [sys.executable, "-m", "stackshot.health.run"]
    env = dict(os.environ)
    main_cfg = os.environ.get("STACKSHOT_MAIN_CONFIG") or os.environ.get("STACKSHOT_CONFIG", "")
    if main_cfg:
        env["STACKSHOT_MAIN_CONFIG"] = main_cfg
    if board.config:
        env["STACKSHOT_CONFIG"] = board.config
    return cmd, env


def _run_one(board: Any) -> tuple[int | None, str]:
    cmd, env = _child(board)
    try:
        p = _proc.run(cmd, env=env, text=True, timeout=TIMEOUT, check=False)
    except subprocess.TimeoutExpired:
        return None, f"no answer in {int(TIMEOUT)} seconds"
    except OSError as e:
        return None, f"could not start: {e}"
    if p.stderr.strip():
        print(p.stderr.rstrip(), file=sys.stderr)      # the board's journal lines (health: <gid> ...) stay in the unit's journal
    lines = (p.stdout or p.stderr or "").strip().splitlines()
    return p.returncode, lines[-1] if lines else ""


def run(runner: Callable[[Any], tuple[int | None, str]] | None = None, boards: list[Any] | None = None, dry: bool = False) -> list[tuple[str, int | None, str]]:
    """The check of every board in `boards` (default `boards.listing()[0]`), in order. `runner(board)` -> (exit code or None when it could not run, its last line); tests give their own."""
    runner = runner or _run_one
    todo = boards if boards is not None else _boards.listing()[0]
    out: list[tuple[str, int | None, str]] = []
    for b in todo:
        if dry:
            out.append((b.name, 0, f"would run with {b.config or 'the environment config'}"))
            continue
        if b.store is None or b.state is None:
            out.append((b.name, 0, "skipped: no server of its own on this machine"))
            continue
        try:
            code, text = runner(b)
        except Exception as e:  # noqa: BLE001  — one board never stops the others
            code, text = None, f"{e.__class__.__name__}: {e}"
        out.append((b.name, code, text))
    return out


def main(argv: list[str]) -> int:
    dry = "--dry-run" in argv
    if set(argv) - {"--dry-run"}:
        print("usage: stackshot health boards [--dry-run]", file=sys.stderr)
        return 2
    try:
        found, skipped = _boards.listing()
    except Exception as e:  # noqa: BLE001  — the registry cannot be read: nothing ran
        print(f"health: the board list cannot be read, no board was checked: {e.__class__.__name__}: {e}", file=sys.stderr)
        return 1
    for name, why in skipped:
        print(f"health: board {name} not checked, it cannot be read: {why}", file=sys.stderr)
    if not found:
        print("health: no board to check", file=sys.stderr)
        return 1
    failed: list[str] = []
    results = run(boards=found, dry=dry)
    for name, code, text in results:
        print(f"health: board {name}: {text or ('exit ' + str(code))}")
        if code != 0:
            failed.append(name)
            print(f"health: board {name} FAILED ({'did not finish' if code is None else 'exit ' + str(code)})", file=sys.stderr)
    print(f"health: {len(results)} boards run, {len(results) - len(failed)} ok, {len(failed)} failed" + (f" ({', '.join(failed)})" if failed else ""))
    return 0
