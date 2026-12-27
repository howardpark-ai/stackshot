"""tools/log_compact_report.py: the counted dry run of the router's log segments and compaction: what a monthly split and a one-time rewrite of old line forms would touch. READ ONLY.

The router's logs are only appended to: <state>/routing/<project>.jsonl (core of the routing log), <state>/router/live.jsonl and <state>/router/calls.jsonl. This tool counts, per log and
in all: lines and bytes; lines older than the routing log's KEEP_DAYS; lines of an earlier month (a monthly split would move them out of the file of today's name) and how many months they
span; lines a compaction would rewrite, by form; rulings written in a later month than their notice (a split by each line's own time would part the two); lines that do not parse (a line
being appended while it is read is one) or carry no usable time. The old forms are told by the readers themselves (routing.ruling_of, router_live._aliased), so the count follows what they read.
It writes, moves and deletes nothing, and it prints no line's text.

  python3 stackshot/tools/log_compact_report.py                  one line per log, then the total
  python3 stackshot/tools/log_compact_report.py --json           the same as JSON
  python3 stackshot/tools/log_compact_report.py --config FILE    the board of this stackshot.toml (another board, or a copy) instead of the instance's own

One board per run. Exit 0 · 1 when a log could not be read (its row says so, the total leaves it out) · 2 for a config or state folder that is not there."""
from __future__ import annotations
import os as _os, sys as _sys
if not __package__:   # started as a script (python3 stackshot/<area>/<name>.py): the checkout must be importable
    _here = _os.path.dirname(_os.path.abspath(__file__))
    _sys.path[:] = [_os.path.dirname(_os.path.dirname(_here))] + [p for p in _sys.path if _os.path.abspath(p or ".") != _here]

import argparse
import datetime as dt
import json
import os
import sys
import time
from pathlib import Path
from typing import Any

COUNTS = ("lines", "bytes", "older_than_keep", "earlier_months", "rewrite", "split_rulings", "unreadable", "no_time")


def _count(path: Path, kind: str, now: float) -> dict[str, Any]:
    """The counts of one log. `kind`: routing · live · calls. Raises OSError for a file that cannot be read."""
    from stackshot.core import config as _cfg  # noqa: PLC0415  (after --config has named the board)
    from stackshot.router import router_live as _live, routing as _routing  # noqa: PLC0415

    def month(ts: float) -> str:
        return dt.datetime.fromtimestamp(ts, _cfg.tz()).strftime("%Y-%m")

    row: dict[str, Any] = {k: 0 for k in COUNTS}
    forms: dict[str, int] = {}
    months: set[str] = set()
    notice_month: dict[str, str] = {}
    this_month, keep_from = month(now), now - _routing.KEEP_DAYS * 86400
    with open(path, "rb") as f:                      # line by line, cut at "\n" only, as core/lines.py reads
        for raw in f:
            row["lines"] += 1
            row["bytes"] += len(raw)
            try:
                d = json.loads(raw.decode("utf-8"))
            except ValueError:
                d = None
            if not isinstance(d, dict):
                row["unreadable"] += 1
                continue
            try:
                ts = float(d["ts"])
                m = month(ts)
            except (KeyError, TypeError, ValueError, OverflowError, OSError):
                row["no_time"] += 1
                ts, m = 0.0, ""
            if m:
                row["older_than_keep"] += ts < keep_from
                if m < this_month:
                    row["earlier_months"] += 1
                    months.add(m)
            form = ""
            if kind == "routing":
                nid, ruled = str(d.get("id") or ""), "ruling" in d and "kind" not in d
                if ruled:
                    row["split_rulings"] += bool(m and nid in notice_month and m > notice_month[nid])
                    if _routing.ruling_of(d["ruling"], d.get("next_turn"), d.get("reason")) != d["ruling"]:
                        form = "ruling reads as another word"
                elif "reminder" in d and "kind" not in d:
                    form = "reminder line"
                elif nid and m:
                    notice_month[nid] = m
            elif kind == "live":
                if _live._aliased(d) != d:
                    form = "ruling reads as another word"
                elif d.get("status") == "steward":
                    form = "status of the earlier rollback"
            if form:
                row["rewrite"] += 1
                forms[form] = forms.get(form, 0) + 1
    return {**row, "months": sorted(months), "forms": forms}


def report(now: float | None = None) -> dict[str, Any]:
    """{"logs": one row per log file that is there, "total": the sums over the rows that could be read}. A row that could not be read carries `error` and no counts."""
    from stackshot.router import router as _router, router_live as _live, routing as _routing  # noqa: PLC0415
    now = time.time() if now is None else now
    found = [(p, "routing") for p in sorted(_routing.DIR.glob("*.jsonl"))] + [(_live.live_path(), "live"), (_router.calls_path(), "calls")]
    logs: list[dict[str, Any]] = []
    for path, kind in found:
        name = f"{path.parent.name}/{path.name}"
        try:
            logs.append({"log": name, **_count(path, kind, now)})
        except FileNotFoundError:
            continue
        except OSError as e:
            logs.append({"log": name, "error": str(e.strerror or e)})
    return {"logs": logs, "total": {k: sum(r.get(k, 0) for r in logs) for k in COUNTS}}


def _line(name: str, r: dict[str, Any]) -> str:
    if "error" in r:
        return f"{name}: cannot be read: {r['error']}"
    forms = ", ".join(f"{n} {f}" for f, n in sorted(r.get("forms", {}).items()))
    span = f" in {len(r['months'])} month{'' if len(r['months']) == 1 else 's'}" if r.get("months") else ""
    return (f"{name}: {r['lines']} lines, {r['bytes']} bytes, {r['older_than_keep']} past the kept days, {r['earlier_months']} of an earlier month{span}, "
            f"{r['rewrite']} to rewrite{f' ({forms})' if forms else ''}, {r['split_rulings']} rulings in a later month than their notice, "
            f"{r['unreadable']} unreadable, {r['no_time']} with no time")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Count what a monthly split and a compaction of the router's logs would touch. Read only.")
    ap.add_argument("--json", action="store_true", help="the counts as JSON")
    ap.add_argument("--config", help="a stackshot.toml of another board or of a copy, instead of the instance's own")
    a = ap.parse_args(argv)
    if a.config:
        cfg = Path(a.config).expanduser()
        if not cfg.is_file():
            print(f"--config {cfg}: not a file", file=sys.stderr)
            return 2
        os.environ["STACKSHOT_CONFIG"] = str(cfg)
    from stackshot.core import config as _cfg  # noqa: PLC0415
    state = _cfg.state()
    if not state.is_dir():
        print(f"state {state}: not a folder", file=sys.stderr)
        return 2
    res = report()
    if a.json:
        print(json.dumps(res, indent=1, ensure_ascii=False))
    else:
        for r in res["logs"]:
            print(_line(r["log"], r))
        print(_line("total", {**res["total"], "forms": {}, "months": []}))
    print("dry run: nothing written", file=sys.stderr)
    return 1 if any("error" in r for r in res["logs"]) else 0


if __name__ == "__main__":
    sys.exit(main())
