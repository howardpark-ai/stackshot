#!/usr/bin/env python3
"""tools/decision_time_report.py - per finished item, the minutes from the moment nothing waits on a member to the last live deploy it needed, with median and p90 (stackshot/service/decision_time.py holds the
definitions). Read only: nothing is written and nothing is sent.

    uv run --extra server python tools/decision_time_report.py [--config FILE] [--store DIR] [--days N] [--repo OWNER/REPO] [--all-boards] [--json]

`--config` is the board's stackshot.toml (default: the one the server would read, STACKSHOT_CONFIG first): it names the members, the instance and the item store. `--store` reads another item store (the
folder of the letter folders, a git repository) with that config. The window is the last `--days` days (default 14) by completion time.

Each repository an item has a live line for gets the figure ending at its own last line (`--repo` names the repository of a bare "PR #n" line, default: this checkout's origin). `--all-boards` reads every
board of this machine (core/boards.py: the config's own, the boards folder's and the home one), each with its own config in a run of its own, and prints one record over them all: a row per repository
with the median day's pull requests merged into its live checkout (PRs live per day), the repositories with merges and no live time, and each board's open items and their age. The CI runners page and the
weekly release report show that record; the page shows its last 24 hours alone (decision_time.recent), the report all --days. The record also holds `daily_merged`, the pull requests merged per day
into each repository of [runners] repos, which the page draws beside the items completed per day.

Exit status: 0 the report was printed, 2 the store or its git cannot be read."""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import subprocess
import sys
import time
from pathlib import Path

sys.dont_write_bytecode = True
_HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.dirname(_HERE), _HERE]
from release_speed_report import num, quantile  # noqa: E402
from test_trim_report import github_slug  # noqa: E402

BOARD_TIMEOUT = 900      # s: one board's run


def ages(seconds: list) -> dict:
    """The open items of one board: how many, the median age and the oldest, in days."""
    days = [s / 86400 for s in seconds if s is not None]
    mid, old = (quantile(days, 0.5), max(days)) if days else (None, None)
    return {"n": len(seconds), "median_days": mid, "oldest_days": old,
            "median_text": "n/a" if mid is None else f"{int(mid)}d", "oldest_text": "n/a" if old is None else f"{int(old)}d"}


def merge_times(repo: str, own: str) -> list[float] | None:
    """When each pull request was merged into the repository's live checkout; None where there is no checkout to read."""
    from stackshot.core import config as cfg  # noqa: PLC0415
    from stackshot.service import released_live as live  # noqa: PLC0415
    if repo == own:
        merged = live.merged_prs(live.last_good() or live.git_commit("HEAD"))
    else:
        merged = live.foreign_prs(repo)[1]
    return [at for _sha, at in merged.values()] if merged else None


def per_day(times: list[float] | None, days: int, now: float) -> float | None:
    """The median day's merges over the `days` whole days before today."""
    from stackshot.core import config as cfg  # noqa: PLC0415
    if times is None:
        return None
    today = dt.datetime.fromtimestamp(now, cfg.tz()).date()
    counts = {today - dt.timedelta(days=i): 0 for i in range(1, days + 1)}
    for at in times:
        day = dt.datetime.fromtimestamp(at, cfg.tz()).date()
        if day in counts:
            counts[day] += 1
    return quantile(list(counts.values()), 0.5)


def ci_repo_times(own: str, known: dict[str, list[float] | None]) -> dict[str, list[float] | None]:
    """{name in [runners] repos: its merge times}, the repositories the CI runners page serves; None where neither this checkout nor a [released.repos] one holds it. `known` saves a second read."""
    from stackshot.core import config as cfg  # noqa: PLC0415
    from stackshot.service import released_live as live  # noqa: PLC0415
    out: dict[str, list[float] | None] = {}
    for name in [str(r) for r in cfg.get("runners", "repos") or []]:
        full = next((s for s in [own, *live.released_named()] if s.split("/")[-1].lower() == name.lower()), None)
        out[name] = None if full is None else known[full] if full in known else merge_times(full, own)
    return out


def board_run(args: argparse.Namespace, config: str, own: str) -> dict:
    """The record of one board, from a run of this program with that board's config ("" the config of this process): a process reads one config."""
    cmd = [sys.executable, os.path.abspath(__file__), "--json", "--open", "--days", str(args.days), "--repo", own] + (["--config", config] if config else [])
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=BOARD_TIMEOUT)
    if r.returncode != 0:
        raise OSError((r.stderr.strip().splitlines() or [f"exit {r.returncode}"])[-1][:200])
    return json.loads(r.stdout)


def all_boards(args: argparse.Namespace, own: str, now: float) -> dict:
    """The record over every board, and beside it each board's own rows under its config file ("" this process's), so a reader is given only the boards they are on."""
    from stackshot.core import boards, instance  # noqa: PLC0415
    from stackshot.service import decision_time  # noqa: PLC0415
    listed, skipped = boards.listing()
    home = boards.home_beside()
    got: list[dict] = []
    unreadable = [{"config": str(boards.boards_dir() / name / "stackshot.toml"), "board": name, "why": why} for name, why in skipped]
    since = now - decision_time.PAGE_HOURS * 3600
    for b in listed + ([home] if home else []):
        try:
            rec = board_run(args, b.config, own)
        except (OSError, ValueError, subprocess.SubprocessError) as e:
            unreadable.append({"config": b.config, "board": b.name, "why": str(e)[:200]})
            continue
        got.append({"config": b.config, "board": rec["board"] or (instance.NAME if b.name == boards.MAIN else b.name), "open": ages(rec["open"]),
                    "items": [{"repos": r["repos"], "merged_repos": r["merged_repos"], "completed": r["completed"]} for r in rec["items"]],
                    "left_out": len({x["item"] for x in rec["left_out"]} | set(rec["unreadable_open"])),
                    "recent_left_out": len({x["item"] for x in rec["left_out"] if not 0 < x["at"] < since} | set(rec["unreadable_open"]))})
    found = sorted({repo for b in got for r in b["items"] for repo in r["repos"]})
    times = {repo: merge_times(repo, own) for repo in found}
    merges = {repo: per_day(t, int(args.days), now) for repo, t in times.items()}
    merged = {repo: None if t is None else sum(since <= at <= now for at in t) for repo, t in times.items()}
    daily = {name: None if t is None else decision_time.day_counts(t, now) for name, t in ci_repo_times(own, times).items()}
    return {"generated": now, "daily_merged": daily, "days": args.days, "boards": got, "unreadable": unreadable, "per_day": merges, "merged": merged, **decision_time.combine(got, unreadable, merges)}


def summary(rows: list[dict]) -> dict:
    from stackshot.service.decision_time import stats  # noqa: PLC0415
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
    out += [f"repository {repo}: n {v['n']}, median {num(v['median'])}, p90 {num(v['p90'])}" for repo, v in record["by_repo"].items()]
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
    ap.add_argument("--repo", help="OWNER/REPO of a bare \"PR #n\" live line (default: the origin remote of this checkout)")
    ap.add_argument("--all-boards", action="store_true", help="one record over every board of this machine, per repository (always JSON)")
    ap.add_argument("--open", action="store_true", help="with --json: add the board's name and the ages of its open items")
    args = ap.parse_args(argv)
    if args.config:
        if not os.path.isfile(args.config):
            print(f"decision_time_report: no config at {args.config}", file=sys.stderr)
            return 2
        os.environ["STACKSHOT_CONFIG"] = os.path.abspath(args.config)      # read at the first import of the package
    from stackshot.core import config as cfg  # noqa: PLC0415
    from stackshot.service import decision_time  # noqa: PLC0415
    own = (args.repo or github_slug(os.path.dirname(_HERE)) or "").lower()
    if args.all_boards:
        print(json.dumps(all_boards(args, own, time.time()), sort_keys=True))
        return 0
    store = Path(args.store or cfg.path("paths", "store")).expanduser()
    try:
        now = time.time()
        rows, left_out = decision_time.collect(store, now, args.days, own)
        opened, bad = decision_time.open_ages(store, now) if args.open else ([], [])
    except OSError as e:
        print(f"decision_time_report: cannot read {store}: {e}", file=sys.stderr)
        return 2
    record = {"days": args.days, "items": rows, "summary": summary(rows), "left_out": left_out, "by_repo": decision_time.by_repo(rows)}
    if args.open:
        record.update(open=opened, unreadable_open=bad, board=str(cfg.get("behind_frontdoor", "board_name") or ""))
    print(json.dumps(record, sort_keys=True) if args.json else render(record, lambda t: dt.datetime.fromtimestamp(t, cfg.tz()).strftime("%Y-%m-%d %H:%M")))
    return 0


if __name__ == "__main__":
    sys.exit(main())
