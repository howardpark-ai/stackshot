"""memo_files_clean.py: `stackshot memo-files-clean [--dry-run]`, the daily pass over the memo-box files (docs/memo-files.md): the files of an item are removed 30 days after the item closed
(and when the newest of them is 30 days old too, so a note put on an old closed item is not removed the day it is sent), and an upload that was never sent with a note is removed after 24 hours.

The pass covers every board of the machine (`boards.listing()`: the main board, then each folder of `[board_create] boards_dir`), so a board made later is covered at the next run with no change. Each board is swept by a process of its own
that runs under that board's own config (STACKSHOT_CONFIG, as the audit of every board does, audit/all_boards.py): the memo files and the items are that board's. The `--this-board` argument is that process's; it prints one JSON line and is not for a person.
One board failing never stops the next: a board whose run failed, and a board folder that cannot be read, is named on stderr, keeps its files, and the exit is 1.

The close time of an item is its `state_updated` stamp (the time of its last state change, which the closing write sets), else `updated`; an open item, an item that cannot be read and an item that is not in the store keep their
files (a file is never removed on a doubt). It prints one line, `memo files: removed N items, M pending uploads; K items keep files; <size> in use` (the totals of all boards; an item or upload of a board other than the main one is listed as `<board>/<id>`),
and exits 0, and 1 when a board's sweep failed or a board could not be read. A read-only standby (STACKSHOT_READ_ONLY=1, or a `.synced-at` marker in a board's store) changes nothing and exits 0: the standby's copy of the data is the server's to change;
the marker is read for each board, so a standby board keeps its files while the others are cleaned. `--dry-run` says what it would remove and removes nothing. Run daily by units/stackshot-memo-files-clean.timer."""
from __future__ import annotations

import json
import os
import subprocess
import sys
from typing import Any, Callable

from stackshot.core import boards as _boards
from stackshot.service import memo_files as _memo
from stackshot.service import store as _svcstore
from stackshot.core import proc as _proc

TIMEOUT = 600.0      # one board's run (the unit's own limit is 10 minutes in all)
THIS_BOARD = "--this-board"


def closed_at(gid: str) -> float:
    """When item `gid` closed (epoch seconds); 0 while it is open, and for an item that cannot be read."""
    try:
        item: dict[str, Any] = _svcstore._load(gid)
    except Exception:       # noqa: BLE001 — a doubt keeps the files
        return 0.0
    if item.get("status") != "completed":
        return 0.0
    try:
        return float(item.get("state_updated") or item.get("updated") or 0)
    except (TypeError, ValueError):
        return 0.0


def _standby() -> bool:
    """Whether this process's board is a read-only standby (its environment says so, or its store carries the copy job's marker)."""
    from stackshot.core import config as _cfg
    from stackshot.core import readonly_standby as _standby
    return os.environ.get("STACKSHOT_READ_ONLY") == "1" or os.path.exists(os.path.join(str(_cfg.path("paths", "store")), _standby.MARKER))


def _this_board(dry: bool) -> int:
    """The child's run: sweep the board this process's config names; print one JSON line (`{"standby": true}`, or the sweep's result)."""
    if _standby():
        print(json.dumps({"standby": True}))
        return 0
    try:
        print(json.dumps(_memo.sweep(closed_at, dry_run=dry)))
    except Exception as e:      # noqa: BLE001 — said, and the board counts as failed
        print(f"memo files: the sweep failed: {e.__class__.__name__}: {e}", file=sys.stderr)
        return 1
    return 0


def _run_one(board: Any, dry: bool) -> tuple[int | None, str]:
    cmd = [sys.executable, "-m", "stackshot.tools.memo_files_clean", THIS_BOARD, *(["--dry-run"] if dry else [])]
    env = dict(os.environ)
    if board.config:
        env["STACKSHOT_CONFIG"] = board.config
    try:
        p = _proc.run(cmd, env=env, text=True, timeout=TIMEOUT, check=False)
    except subprocess.TimeoutExpired:
        return None, f"no answer in {int(TIMEOUT)} seconds"
    except OSError as e:
        return None, f"could not start: {e}"
    lines = (p.stdout or "").strip().splitlines()
    if p.returncode != 0:
        err = (p.stderr or "").strip().splitlines()
        return p.returncode, err[-1] if err else ""
    return 0, lines[-1] if lines else ""


def run(dry_run: bool, runner: Callable[[Any], tuple[int | None, str]] | None = None, boards: list[Any] | None = None, plan: bool = False) -> list[tuple[str, int | None, str]]:
    """The sweep of every board in `boards` (default `boards.listing()[0]`), one after the other: [(board name, exit code | None when it could not run, the child's JSON line or its error line)].
    `runner(board)` is the one board's run; tests give their own. With `plan` nothing runs: each board is listed as `would run with <its config>`."""
    runner = runner or (lambda b: _run_one(b, dry_run))
    todo = boards if boards is not None else _boards.listing()[0]
    out: list[tuple[str, int | None, str]] = []
    for b in todo:
        if plan:
            out.append((b.name, 0, f"would run with {b.config or 'the environment config'}"))
            continue
        try:
            code, text = runner(b)
        except Exception as e:  # noqa: BLE001 — one board never stops the others
            code, text = None, f"{e.__class__.__name__}: {e}"
        out.append((b.name, code, text))
    return out


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    dry = "--dry-run" in args
    own = THIS_BOARD in args
    if any(a not in ("--dry-run", THIS_BOARD) for a in args):
        print("usage: stackshot memo-files-clean [--dry-run]", file=sys.stderr)
        return 2
    if own:
        return _this_board(dry)
    if os.environ.get("STACKSHOT_READ_ONLY") == "1":      # a read-only standby: its environment says so
        print("memo files: a read-only standby changes nothing")
        return 0
    try:
        found, skipped = _boards.listing()
    except Exception as e:  # noqa: BLE001 — the board list cannot be read: nothing ran, nothing was removed
        print(f"memo files: the board list cannot be read, no board was swept: {e.__class__.__name__}: {e}", file=sys.stderr)
        return 1
    bad = [name for name, _why in skipped]
    for name, why in skipped:
        print(f"memo files: board {name} not swept, it cannot be read (its files stay): {why}", file=sys.stderr)
    items: list[str] = []
    pending: list[str] = []
    kept = size = swept = 0
    for name, code, text in run(dry, boards=found):
        try:
            if code != 0:
                raise ValueError(text or "no reason given")
            res = json.loads(text)
            if res.get("standby"):
                print(f"memo files: board {name} is a read-only standby, left alone", file=sys.stderr)
                continue
            pre = "" if name == _boards.MAIN else f"{name}/"
            items += [pre + g for g in res["items"]]
            pending += [pre + p for p in res["pending"]]
            kept += int(res["kept"]); size += int(res["bytes"]); swept += 1
        except Exception as e:  # noqa: BLE001 — this board's files stay, the next board is swept
            bad.append(name)
            print(f"memo files: board {name} failed ({'did not finish' if code is None else 'exit ' + str(code)}): {text or e}", file=sys.stderr)
    if not swept and not bad:
        print("memo files: a read-only standby changes nothing")
        return 0
    verb = "would remove" if dry else "removed"
    print(f"memo files: {verb} {len(items)} items, {len(pending)} pending uploads; {kept} items keep files; {_memo.size_words(size)} in use")
    for g in items:
        print(f"  items: {g}")
    for p in pending:
        print(f"  pending: {p}")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
