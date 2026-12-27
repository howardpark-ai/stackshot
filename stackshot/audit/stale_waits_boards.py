"""stale_waits_boards.py: the stale-waits check (audit/stale_waits.py) over every board of the registry, from one registry-level job.

The way health/all_boards.py runs the health check: each run reads `boards.listing()` and starts `python -m stackshot.audit.stale_waits` as a process of its own for each board, with STACKSHOT_CONFIG
set to that board's toml (the main board keeps the environment's), one board after the other. A board with no store of its own is skipped; one board's failure never stops the next. Each board's own
`[stale_waits] mode` decides what its run does (the default "report" closes nothing).

  python -m stackshot.audit.stale_waits_boards [--dry-run]     -> 0 when every board was run and exited 0; 1 when a board failed or could not be read (named on stderr, after every other board was run), or the board list cannot be read or holds no board; 2 for usage
"""
from __future__ import annotations

import os
import subprocess
import sys
from typing import Any, Callable

from stackshot.core import boards as _boards
from stackshot.core import proc as _proc

TIMEOUT = 30 * 60.0      # one board's run (at most max_calls model calls of 2 minutes)


def _child(board: Any, dry: bool) -> tuple[list[str], dict[str, str]]:
    cmd = [sys.executable, "-m", "stackshot.audit.stale_waits"] + (["--dry-run"] if dry else [])
    env = dict(os.environ)
    main_cfg = os.environ.get("STACKSHOT_MAIN_CONFIG") or os.environ.get("STACKSHOT_CONFIG", "")
    if main_cfg:
        env["STACKSHOT_MAIN_CONFIG"] = main_cfg
    if board.config:
        env["STACKSHOT_CONFIG"] = board.config
    return cmd, env


def _run_one(board: Any, dry: bool = False) -> tuple[int | None, str]:
    cmd, env = _child(board, dry)
    try:
        p = _proc.run(cmd, env=env, text=True, timeout=TIMEOUT, check=False)
    except subprocess.TimeoutExpired:
        return None, f"no answer in {int(TIMEOUT)} seconds"
    except OSError as e:
        return None, f"could not start: {e}"
    if p.stderr.strip():
        print(p.stderr.rstrip(), file=sys.stderr)
    lines = (p.stdout or p.stderr or "").strip().splitlines()
    return p.returncode, lines[-1] if lines else ""


def run(runner: Callable[[Any], tuple[int | None, str]] | None = None, boards: list[Any] | None = None, dry: bool = False) -> list[tuple[str, int | None, str]]:
    runner = runner or (lambda b: _run_one(b, dry))
    todo = boards if boards is not None else _boards.listing()[0]
    out: list[tuple[str, int | None, str]] = []
    for b in todo:
        if b.store is None or b.state is None:
            out.append((b.name, 0, "skipped: no server of its own on this machine"))
            continue
        try:
            code, text = runner(b)
        except Exception as e:  # noqa: BLE001  — one board never stops the others
            code, text = None, f"{e.__class__.__name__}: {e}"
        out.append((b.name, code, text))
    return out


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    dry = "--dry-run" in argv
    if set(argv) - {"--dry-run"}:
        print("usage: python -m stackshot.audit.stale_waits_boards [--dry-run]", file=sys.stderr)
        return 2
    try:
        found, skipped = _boards.listing()
    except Exception as e:  # noqa: BLE001
        print(f"stale waits: the board list cannot be read, no board was checked: {e.__class__.__name__}: {e}", file=sys.stderr)
        return 1
    for name, why in skipped:
        print(f"stale waits: board {name} not checked, it cannot be read: {why}", file=sys.stderr)
    if not found:
        print("stale waits: no board to check", file=sys.stderr)
        return 1
    results = run(boards=found, dry=dry)
    failed = []
    for name, code, text in results:
        print(f"stale waits: board {name}: {text or ('exit ' + str(code))}")
        if code != 0:
            failed.append(name)
            print(f"stale waits: board {name} FAILED ({'did not finish' if code is None else 'exit ' + str(code)})", file=sys.stderr)
    print(f"stale waits: {len(results)} boards run, {len(results) - len(failed)} ok, {len(failed)} failed" + (f" ({', '.join(failed)})" if failed else ""))
    return 1 if failed or skipped else 0


if __name__ == "__main__":
    sys.exit(main())
