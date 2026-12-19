#!/usr/bin/env python3
"""premise_check_report.py: read-only report of the premise-change check's log (stackshot/service/premise_check.py, stage 2, log only).

  premise_check_report.py                 the verdicts by day, the model calls by hour, the `yes` pairs with their reasons
  premise_check_report.py --log FILE      read FILE instead of <state>/premise-check.jsonl
  premise_check_report.py --days N        only the last N days (default: all)

A day and an hour are in the board's own time zone. A call is a line whose verdict is not `capped`. The `yes` pairs are the ones to read: each is the closed item, the open item it said a step or
decision of changed, the identifiers they share and the model's one sentence, so a reader can sort the real ones from the false. Nothing is written; exit 0, or 1 when the log cannot be read.
Standard library only (the config is read for the state folder and the time zone)."""
from __future__ import annotations
import os as _os, sys as _sys
if not __package__:   # started as a script: the checkout must be importable
    _here = _os.path.dirname(_os.path.abspath(__file__))
    _sys.path[:] = [_os.path.dirname(_os.path.dirname(_here))] + [p for p in _sys.path if _os.path.abspath(p or ".") != _here]

import argparse
import datetime as dt
import json
import sys
from collections import Counter
from pathlib import Path
from typing import Any

VERDICTS = ("yes", "no", "badjson", "capped", "error", "timeout")


def read(path: Path) -> list[dict[str, Any]]:
    out = []
    for ln in path.read_text(encoding="utf-8").splitlines():
        try:
            d = json.loads(ln)
        except ValueError:
            continue
        if isinstance(d, dict) and isinstance(d.get("ts"), (int, float)):
            out.append(d)
    return out


def report(rows: list[dict[str, Any]], tz: dt.tzinfo | None = None, days: int = 0, now: float | None = None) -> str:
    def at(r: dict[str, Any]) -> dt.datetime:
        return dt.datetime.fromtimestamp(float(r["ts"]), tz)
    if days > 0:
        edge = (dt.datetime.now(tz) if now is None else dt.datetime.fromtimestamp(now, tz)) - dt.timedelta(days=days)
        rows = [r for r in rows if at(r) >= edge]
    by_day: dict[str, Counter] = {}
    by_hour: Counter = Counter()
    for r in rows:
        t = at(r)
        by_day.setdefault(t.strftime("%Y-%m-%d"), Counter())[str(r.get("verdict"))] += 1
        if r.get("verdict") != "capped":
            by_hour[t.strftime("%Y-%m-%d %H:00")] += 1
    out = [f"premise check log: {len(rows)} lines"]
    out += ["", "Verdicts by day", "day         " + " ".join(f"{v:>8}" for v in VERDICTS)]
    for d in sorted(by_day):
        out.append(f"{d}  " + " ".join(f"{by_day[d].get(v, 0):>8}" for v in VERDICTS))
    out += ["", "Model calls by hour"] + [f"{h}  {n}" for h, n in sorted(by_hour.items())]
    if by_hour:
        out.append(f"most in one hour: {max(by_hour.values())}")
    yes = [r for r in rows if r.get("verdict") == "yes"]
    out += ["", f"`yes` pairs ({len(yes)})"]
    for r in sorted(yes, key=lambda r: r["ts"]):
        out.append(f"{at(r).strftime('%Y-%m-%d %H:%M')}  closed {r.get('closed')} -> open {r.get('candidate')}  shared: {', '.join(map(str, r.get('shared') or []))}")
        out.append(f"    {r.get('reason') or ''}")
    judged = sum(1 for r in rows if r.get("verdict") in ("yes", "no"))
    out += ["", f"judged {judged}, yes {len(yes)}" + (f" ({100 * len(yes) // judged}% of the judged)" if judged else "")]
    return "\n".join(out) + "\n"


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description="Report of the premise-change check's log: verdicts by day, calls by hour, the `yes` pairs with their reasons. Read only.")
    ap.add_argument("--log", default="", help="the log file (default: <state>/premise-check.jsonl of the configured board)")
    ap.add_argument("--days", type=int, default=0, metavar="N", help="only the last N days (default: all)")
    a = ap.parse_args(argv)
    tz: dt.tzinfo | None = None
    try:
        if a.log:
            path = Path(a.log).expanduser()
        else:
            from stackshot.service import premise_check as _pc
            path = _pc.log_path()
        try:
            from stackshot.core import config as _cfg
            tz = _cfg.tz()
        except Exception:  # noqa: BLE001  — no usable config: local time
            tz = None
    except Exception as e:  # noqa: BLE001
        print(f"premise_check_report: {e}", file=sys.stderr)
        return 1
    try:
        rows = read(path)
    except OSError as e:
        print(f"premise_check_report: cannot read {path}: {e}", file=sys.stderr)
        return 1
    sys.stdout.write(report(rows, tz, a.days))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
