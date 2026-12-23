"""job_drift.py: the timers installed on this machine held against the jobs record (`client.py job-drift`). Stdlib only: it runs on every box.

    installed(user_dir, system_dir, account)  -> {(account, name): sorted trigger lines} of the timers that are not a package's
    drift(records, timers, accounts)          -> [(kind, account, name, detail)], in a stable order
    windows_host()                            -> whether this is a Windows machine, WSL included

A timer file (or the file it links to) under /usr/ or /lib/ is a package's, as is one snapd writes (`snap.*`); a template (`@`) is not a job. A system timer's account is `root`. The trigger lines are the `On...=`
lines of [Timer], drop-ins applied in name order (an empty assignment clears the list, as systemd reads it). Kinds: unrecorded (a timer with no record: made by hand), missing (a repeating job with no timer),
schedule (the two differ), archived (an archived job's timer is still here), member-left and runs-as-gone (what the record itself says no longer holds).
A Windows machine's scheduled tasks are not read, so there a repeating job with no timer is `not-checked` instead of missing; it is not drift."""
from __future__ import annotations

import os
import platform
import sys
from pathlib import Path
from typing import Iterable

USER_DIR = "~/.config/systemd/user"
SYSTEM_DIR = "/etc/systemd/system"
PACKAGED = ("/usr/", "/lib/")
TRIGGERS = ("OnCalendar", "OnBootSec", "OnStartupSec", "OnActiveSec", "OnUnitActiveSec", "OnUnitInactiveSec")


def windows_host() -> bool:
    return sys.platform == "win32" or "microsoft" in platform.uname().release.lower()


def _triggers(timer: Path) -> list[str]:
    files = [timer, *sorted(timer.parent.glob(timer.name + ".d/*.conf"))]
    lines: list[str] = []
    for f in files:
        section = ""
        for raw in f.read_text(encoding="utf-8", errors="replace").splitlines():
            line = raw.strip()
            if line.startswith("["):
                section = line
            elif section == "[Timer]" and "=" in line and not line.startswith(("#", ";")):
                key, _, value = (p.strip() for p in line.partition("="))
                if key not in TRIGGERS:
                    continue
                if value:
                    lines.append(f"{key}={value}")
                else:
                    lines = []
    return sorted(lines)


def installed(user_dir: str, system_dir: str, account: str) -> dict[tuple[str, str], list[str]]:
    """A folder that does not exist holds no timer; one that cannot be read raises (a smaller answer would read as no drift)."""
    out: dict[tuple[str, str], list[str]] = {}
    for who, folder in ((account, user_dir), ("root", system_dir)):
        d = Path(os.path.expanduser(folder))
        try:
            names = sorted(n for n in os.listdir(d) if n.endswith(".timer"))
        except FileNotFoundError:
            continue
        for n in names:
            real = os.path.realpath(d / n)
            if "@" in n or n.startswith("snap.") or real.startswith(PACKAGED) or real == os.devnull:
                continue
            try:
                out[(who, n[:-len(".timer")])] = _triggers(d / n)
            except FileNotFoundError:      # a link to a file that is gone
                out[(who, n[:-len(".timer")])] = []
    return out


def drift(records: Iterable[dict], timers: dict[tuple[str, str], list[str]], accounts: Iterable[str]) -> list[tuple[str, str, str, str]]:
    """`records`: the machine's jobs as `get jobs` answers them, each with this machine's row in `machines`; only rows of `accounts` (the ones whose timers were read) are held against the timers."""
    seen = set(accounts)
    want = {(m["account"], r["name"]): r for r in records for m in r["machines"] if m["account"] in seen}
    out = [("unrecorded", a, n, "the timer has no record") for a, n in timers if (a, n) not in want]
    for key, r in want.items():
        if r.get("archived"):
            if key in timers:
                out.append(("archived", *key, "the job is archived and its timer is still here"))
            continue
        schedule = sorted(r.get("schedule") or [])
        if key not in timers:
            if r["trigger"] == "repeating":
                out.append(("not-checked", *key, "a Windows machine: its scheduled tasks are not read") if windows_host() else ("missing", *key, "the record has no timer here"))
        elif schedule != timers[key]:
            out.append(("schedule", *key, f"record {', '.join(schedule) or 'none'}; timer {', '.join(timers[key]) or 'none'}"))
        if r.get("member_left"):
            out.append(("member-left", *key, f"{r['member']} left the board {r['board']}; failures go to {r.get('member_now') or 'nobody'}"))
        if r.get("runs_as_gone"):
            out.append(("runs-as-gone", *key, f"{r['runs_as']} is no agent of the board {r['board']}"))
    return sorted(out, key=lambda x: (x[1], x[2], x[0]))
