"""board_trial.py: the trial of the board database (docs/design/010-board-database.md). It changes nothing a running board does: nothing here is imported by the server.

    python -m stackshot.tools.board_trial init  --work W      make the work folder (mode 0700) and its empty copy/
    python -m stackshot.tools.board_trial shape --work W      print the copied board's counts and length distributions (JSON; no text)
    python -m stackshot.tools.board_trial synth --work W      make invented boards of a shape, at 1 and 5 times its size
    python -m stackshot.tools.board_trial check --work W      import the copy into a database and compare it item by item
    python -m stackshot.tools.board_trial speed --work W      time pages by part, from files and from the database; on a generated board also writes, alone and beside many readers
    python -m stackshot.tools.board_trial clean --work W      stop the database and remove the work folder with all it holds

A board is read only from inside the work folder. A copy of a board is laid out as `copy/data/` (its data repository, with `board-data/` in it), `copy/state/` and `copy/pages/`:
after `init`, the person who may read the live board copies those three in. `init`, `shape`, `synth` and `clean` need only Python and git; `check` and `speed` need the `server` extra and
PostgreSQL's server programs, and run as a plain user. Everything listens on 127.0.0.1 or a local socket; no network is used.

Exit codes: 0 done; 1 the database differs from the files, or a write was lost or half done; 2 refused (the line says why); 3 an error (its class and where, never its message: a message can quote a board)."""
from __future__ import annotations

import argparse
import json
import signal
import sys
import traceback
from pathlib import Path

from stackshot.tools import board_trial_speed as _speed
from stackshot.tools import board_trial_synth as _synth
from stackshot.tools import board_trial_work as _work


def _labelled(value: str) -> tuple[str, Path]:
    label, sep, folder = value.partition("=")
    if not sep or not label or not folder:
        raise argparse.ArgumentTypeError("--code is LABEL=CHECKOUT")
    return label, Path(folder).expanduser().resolve()


def _numbers(value: str) -> tuple[int, ...]:
    try:
        return tuple(int(v) for v in value.split(","))
    except ValueError:
        raise argparse.ArgumentTypeError("--clients is numbers with commas between, as 1,5,25") from None


def _parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="board_trial", description=__doc__.split("\n", 1)[0])
    sub = p.add_subparsers(dest="command", required=True)
    for name in ("init", "shape", "synth", "check", "speed", "clean"):
        c = sub.add_parser(name)
        c.add_argument("--work", type=Path, required=True, help="the trial's own folder")
        if name in ("shape", "check"):
            c.add_argument("--board", type=Path, help="a board inside the work folder (default: copy/)")
        if name == "synth":
            c.add_argument("--shape", type=Path, help="the file `shape` printed (default: the reported size of a live board, lengths assumed)")
            c.add_argument("--scale", type=int, action="append", help="times the shape's size (default: 1 and 5)")
        if name == "check":
            c.add_argument("--database", help="the database's name (default: from the board's folder)")
        if name in ("check", "speed"):
            c.add_argument("--member", default=_work.MEMBER, help="the name the board's items give its person (an invented board: %(default)s)")
        if name == "speed":
            c.add_argument("--board", type=Path, action="append", help="boards to measure (default: the generated ones, else copy/)")
            c.add_argument("--code", type=_labelled, action="append", help="LABEL=CHECKOUT, a checkout whose server is measured (default: today=this one)")
            c.add_argument("--runs", type=int, default=20, help="requests a page and state (default: %(default)s)")
            c.add_argument("--items", type=int, default=20, help="different item pages asked (default: %(default)s)")
            c.add_argument("--no-database", action="store_true", help="measure the checkouts only")
            c.add_argument("--no-load", action="store_true", help="page reads only: no writes and no concurrent load (both run on generated boards only)")
            c.add_argument("--writes", type=int, default=20, help="writes of each operation made alone (default: %(default)s)")
            c.add_argument("--clients", type=_numbers, default=(1, 5, 25), help="readers at once, by level, a writer for every five; then five times the most readers (default: 1,5,25)")
            c.add_argument("--seconds", type=float, default=60.0, help="how long each level of load runs (default: %(default)s)")
    return p


def _run(args: argparse.Namespace) -> int:
    if args.command == "init":
        work = _work.init(args.work)
        print(f"made {work}; a board is copied into {work / 'copy'} as data/, state/ and pages/")
        return 0
    if args.command == "clean":
        _work.clean(args.work)
        print(f"removed {args.work}")
        return 0
    with _work.opened(args.work) as work:
        if args.command == "shape":
            print(json.dumps(_synth.shape(_work.board_at(work, args.board or work / "copy")), indent=1))
            return 0
        if args.command == "synth":
            shape = json.loads(args.shape.read_text(encoding="utf-8")) if args.shape else _synth.today()
            for scale in args.scale or [1, 5]:
                out = work / f"synth-{scale}x"
                if scale < 1 or out.exists():
                    raise _work.Refused(f"--scale is 1 or more, and {out.name} must not be there yet")
                made = _synth.generate(shape, out, scale)
                print(f"made {out}: {made['items']} items, {made['versions']} versions")
            return 0
        if args.command == "check":
            board = _work.board_at(work, args.board or work / "copy")
            lines, differs = _work.check_board(work, board, args.database or _speed.database_name(board.root), args.member)
            print("\n".join(lines))
            return int(differs)
        boards = args.board or sorted(work.glob("synth-*x"), key=lambda p: (len(p.name), p.name)) or [work / "copy"]
        return _speed.run(work, boards, args.code or [("today", _speed.CHECKOUT)], runs=args.runs, items=args.items, member=args.member, database=not args.no_database,
                          load=not args.no_load, writes=args.writes, clients=args.clients, seconds=args.seconds, say=lambda line: print(line, flush=True))


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)

    def stop(*_) -> None:
        raise SystemExit(2)      # so that every `finally` runs: the cluster stops and private copies go

    for sig in (signal.SIGTERM, signal.SIGHUP, signal.SIGINT):
        signal.signal(sig, stop)
    try:
        return _run(args)
    except _work.Refused as e:
        print(f"refused: {e}", file=sys.stderr)
        return 2
    except Exception as e:  # noqa: BLE001  (never the message: a driver's or a parser's can quote a board)
        where = " <- ".join(f"{Path(f.filename).name}:{f.lineno}" for f in reversed(traceback.extract_tb(e.__traceback__)[-6:]))
        print(f"error: {e.__class__.__name__} at {where}", file=sys.stderr)
        return 3


if __name__ == "__main__":
    sys.exit(main())
