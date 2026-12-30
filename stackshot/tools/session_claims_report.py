"""tools/session_claims_report.py: every session claim the access log holds, counted by reason, session, holding machine and claiming machine (fleet/claims.py writes the lines),
and every takeover of an owner record, done or refused (POST /client/owner).

    session_claims_report.py [--since YYYY-MM-DD]      under the board's STACKSHOT_CONFIG, on the server

`would refuse` is what [client] session_claims = "enforce" would refuse; `refused` is what the server refuses now. A line's `count` is the claims it stands for; up to an hour of repeats
is still in the server's memory, and is lost if it restarts first. `overflow` counts claims past the hour's cap on distinct ones. It reads the log and writes nothing: the mode is
changed by a person in the config."""
from __future__ import annotations
import os as _os, sys as _sys
if not __package__:   # started as a script (python3 stackshot/<area>/<name>.py): the checkout must be importable
    _here = _os.path.dirname(_os.path.abspath(__file__))
    _sys.path[:] = [_os.path.dirname(_os.path.dirname(_here))] + [p for p in _sys.path if _os.path.abspath(p or ".") != _here]

import argparse
import collections
import json

from stackshot.core import config as _cfg  # noqa: E402

EVENTS = {"session_claim_would_refuse": "would refuse", "session_claim_refused": "refused", "session_takeover": "takeover"}


def counts(since: str = "") -> collections.Counter:
    """(verdict, reason, session, holder, claimant) -> claims, over the lines from the day `since` on (UTC)."""
    out: collections.Counter = collections.Counter()
    for path in sorted(_cfg.state("access").glob("*.jsonl")):
        with open(path, encoding="utf-8", errors="replace") as f:
            for text in f:
                try:
                    line = json.loads(text)
                    if line["event"] not in EVENTS or line["ts"][:10] < since:
                        continue
                    detail = line.get("detail") or {}
                    session = " ".join(x for x in (detail.get("name"), detail.get("id")) if x) or "-"
                    verdict = EVENTS[line["event"]] + (" refused" if line["event"] == "session_takeover" and line["outcome"] == "refused" else "")
                    out[(verdict, line["reason"] or "-", session, detail.get("holder") or "-", line["actor"])] += int(line.get("count") or 1)
                except (ValueError, KeyError, TypeError, AttributeError):
                    continue
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="session_claims_report.py", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--since", default="", help="the first day counted, YYYY-MM-DD (UTC)")
    args = ap.parse_args(argv)
    found = counts(args.since)
    print("count\tverdict\treason\tsession\tholder\tclaimant")
    for key, n in sorted(found.items(), key=lambda kv: (-kv[1], kv[0])):
        print("\t".join((str(n), *key)))
    print(f"total {sum(found.values())}")
    return 0


if __name__ == "__main__":
    _sys.exit(main())
