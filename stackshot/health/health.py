"""health.py: `stackshot health <verb>`, the board health check.

  stackshot health boards [--dry-run]     the check over every board of the registry (what stackshot-health.timer runs)
  stackshot health run [--item gid] [--minutes-a N] [--minutes-b N] [--raise-after N] [--include-test]      one run on this board (STACKSHOT_CONFIG names it)
  stackshot health forget <gid>           forget the check's record of an item (its episode starts over)"""
from __future__ import annotations

import sys


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    if not argv or argv[0] in ("-h", "--help"):
        print(__doc__)
        return 0 if argv else 2
    verb, rest = argv[0], argv[1:]
    if verb == "boards":
        from stackshot.health import all_boards
        return all_boards.main(rest)
    if verb == "run":
        from stackshot.health import run
        return run.main(rest)
    if verb == "forget" and len(rest) == 1:
        from stackshot.health import run
        return run.main(["--forget", rest[0]])
    print("usage: stackshot health boards [--dry-run] | run [--item GID] [--minutes-a N] [--minutes-b N] [--raise-after N] [--include-test] | forget GID", file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
