#!/usr/bin/env python3
"""tools/decision_time_report.py - per finished item, the minutes from the moment nothing waits on a member to the last live deploy it needed, with median and p90 (stackshot/service/decision_time.py holds the
definitions). Read only: nothing is written and nothing is sent.

    uv run --extra server python tools/decision_time_report.py [--config FILE] [--store DIR] [--days N] [--json]

`--config` is the board's stackshot.toml (default: the one the server would read, STACKSHOT_CONFIG first): it names the members, the instance and the item store. `--store` reads another item store (the
folder of the letter folders, a git repository) with that config. The window is the last `--days` days (default 14) by completion time.

Exit status: 0 the report was printed, 2 the store or its git cannot be read."""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import sys
import time
from pathlib import Path

sys.dont_write_bytecode = True
_HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.dirname(_HERE), _HERE]
from release_speed_report import num, quantile  # noqa: E402


def stats(rows: list[dict], key: str = "minutes") -> dict:
    xs = [r[key] for r in rows]
    return {"n": len(xs), "median": quantile(xs, 0.5) if xs else None, "p90": quantile(xs, 0.9) if xs else None}


def summary(rows: list[dict]) -> dict:
    flags: dict[str, int] = {}
    for r in rows:
        for f in r["flags"]:
            flags[f] = flags.get(f, 0) + 1
    return {"all": stats(rows), "with_pr": stats([r for r in rows if r["has_pr"]]),
            "parked": stats([r for r in rows if r["parked_minutes"] > 0], "parked_minutes"), "outside": stats([r for r in rows if r["outside_minutes"] > 0], "outside_minutes"),
            "flagged": sum(1 for r in rows if r["flags"]), "flags": flags}


def render(record: dict, clock) -> str:
    out = [f"Decision to live: items done in the last {num(record['days'])} days (minutes)", "",
           f"{'item':<24}{'completed':<18}{'minutes':>10}{'member':>10}{'parked':>10}{'outside':>10}  {'pr':<4}{'end':<12}flags"]
    for r in record["items"]:
        out.append(f"{r['item']:<24}{clock(r['completed']):<18}{num(r['minutes']):>10}{num(r['on_member_minutes']):>10}{num(r['parked_minutes']):>10}{num(r['outside_minutes']):>10}  "
                   f"{'yes' if r['has_pr'] else '-':<4}{r['end_source']:<12}{', '.join(r['flags'])}".rstrip())
    s = record["summary"]
    out.append("")
    for key, label in (("all", "all items"), ("with_pr", "items with a PR"), ("parked", "parked stretch, items that had one"), ("outside", "outside stretch, items that had one")):
        out.append(f"{label}: n {s[key]['n']}, median {num(s[key]['median'])}, p90 {num(s[key]['p90'])}")
    out.append(f"flagged items: {s['flagged']}" + "".join(f", {k} {v}" for k, v in sorted(s["flags"].items())))
    out.append(f"left out, History not usable: {len(record['left_out'])}")
    out += [f"  {x['item']}: {x['why']}" for x in record["left_out"]]
    return "\n".join(out)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="decision_time_report.py", description="Per finished item, the minutes from the moment nothing waits on a member to the last live deploy. Read only.")
    ap.add_argument("--config", help="the board's stackshot.toml (default: the one the server would read)")
    ap.add_argument("--store", help="the item store to read (default: [paths] store of the config)")
    ap.add_argument("--days", type=float, default=14, help="the window on completion time (default: 14)")
    ap.add_argument("--json", action="store_true", help="print the record as JSON instead of the text")
    args = ap.parse_args(argv)
    if args.config:
        if not os.path.isfile(args.config):
            print(f"decision_time_report: no config at {args.config}", file=sys.stderr)
            return 2
        os.environ["STACKSHOT_CONFIG"] = os.path.abspath(args.config)      # read at the first import of the package
    from stackshot.core import config as cfg  # noqa: PLC0415
    from stackshot.service import decision_time  # noqa: PLC0415
    store = Path(args.store or cfg.path("paths", "store")).expanduser()
    try:
        rows, left_out = decision_time.collect(store, time.time(), args.days)
    except OSError as e:
        print(f"decision_time_report: cannot read {store}: {e}", file=sys.stderr)
        return 2
    record = {"days": args.days, "items": rows, "summary": summary(rows), "left_out": left_out}
    print(json.dumps(record, sort_keys=True) if args.json else render(record, lambda t: dt.datetime.fromtimestamp(t, cfg.tz()).strftime("%Y-%m-%d %H:%M")))
    return 0


if __name__ == "__main__":
    sys.exit(main())
