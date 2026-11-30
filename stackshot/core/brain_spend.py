"""brain_spend.py: the daily spend cap of one board's brain (board-create's stage 6; docs/configuration-integrations.md, *Brain spend cap*).

One board's brain spends on two meters, Claude (its model steps) and Voyage (its embeddings). Each spend event is one line in the board's own log,
`<board folder>/brain-spend.log`:

    {"t": 1795000000.0, "kind": "claude", "usd": "0.0123"}

`status()` sums the lines of today (a day is a calendar day in KST, midnight to midnight) per kind. The brain RUNS its model and embedding steps while the sum of
both kinds is under the cap and STOPS them at the cap (9.99 of 10 runs, 10.00 stops); at midnight KST the new day starts at zero and they run again. Reads and
writes of pages are never stopped: only the brain's autopilot (its model and embedding cycles) is paused, with `gbrain autopilot pause`, and resumed by
`gbrain autopilot resume` only when this module paused it (a hold the owner put there is left alone).

The cap is `[brain_db] spend_cap_usd_per_day` of the board's config. A value that is not a number above zero, or no value, or a config that cannot be read, is
OFF, and off is not unlimited: the model steps are refused. A log that is missing, cannot be read or holds a line this module cannot parse STOPS the brain too,
because the spend is then unknown. Dormant by itself: nothing here runs until a board's `stackshot-spend-<name>.service` (board-create writes its text, never
installs it) is started.

    python -m stackshot.core.brain_spend record --log L claude 0.0123     add one event (a short flock'd append; no database connection)
    python -m stackshot.core.brain_spend status --log L --config C        print "claude $x, voyage $y of $10 today"; exit 0 = run, 3 = stop
    python -m stackshot.core.brain_spend watch  --log L --config C --gbrain G --gbrain-home H [--interval 60]   the unit's loop
"""
from __future__ import annotations

import argparse
import fcntl
import json
import math
import os
import subprocess
import sys
import time
import tomllib
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Callable

KST = timezone(timedelta(hours=9), "KST")
KINDS = ("claude", "voyage")
STOP_EXIT = 3
LOG_NAME = "brain-spend.log"
STATE_NAME = "brain-spend.state"      # beside the log: {"paused": true} while this module holds the brain's autopilot paused


def day_of(epoch: float) -> str:
    """The KST calendar day an instant falls in, `YYYY-MM-DD`."""
    return datetime.fromtimestamp(epoch, KST).strftime("%Y-%m-%d")


def cap_of(value: object) -> Decimal | None:
    """The cap in dollars, or None (off) for no value, a string, a boolean, zero, a negative, NaN or infinity."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    if isinstance(value, float) and not math.isfinite(value):
        return None
    d = Decimal(str(value))
    return d if d > 0 else None


def read_cap(config: str | Path) -> Decimal | None:
    """`[brain_db] spend_cap_usd_per_day` of a board's config; an unreadable config is off."""
    try:
        cfg = tomllib.loads(Path(config).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    t = cfg.get("brain_db")
    return cap_of(t.get("spend_cap_usd_per_day")) if isinstance(t, dict) else None


@dataclass(frozen=True)
class Status:
    run: bool               # the brain's model and embedding steps may run
    why: str                # "" while they run; else the one reason they are stopped
    claude: Decimal
    voyage: Decimal
    cap: Decimal | None
    day: str

    @property
    def total(self) -> Decimal:
        return self.claude + self.voyage

    @property
    def line(self) -> str:
        of = f"${_usd(self.cap)}" if self.cap is not None else "no cap"
        text = f"claude ${_usd(self.claude)}, voyage ${_usd(self.voyage)} of {of} today ({self.day} KST)"
        return text if self.run else f"{text}: model and embedding steps stopped, {self.why}"


def _usd(d: Decimal) -> str:
    s = f"{d:.2f}" if d == d.quantize(Decimal("0.01")) else f"{d:.4f}".rstrip("0")
    return s


def status(log: str | Path, cap: Decimal | None, now: float | None = None) -> Status:
    """Today's totals and whether the steps may run. A log that is missing, unreadable or holds a bad line stops; so does a cap that is off."""
    now = time.time() if now is None else now
    day = day_of(now)
    sums = {k: Decimal(0) for k in KINDS}
    problem = ""
    try:
        with open(log, encoding="utf-8") as f:
            for n, raw in enumerate(f, 1):
                if not raw.strip():
                    continue
                try:
                    ev = json.loads(raw)
                    kind, usd, t = ev["kind"], Decimal(str(ev["usd"])), float(ev["t"])
                    if kind not in KINDS or not usd.is_finite() or usd < 0 or not math.isfinite(t):
                        raise ValueError(raw)
                except (ValueError, KeyError, TypeError, InvalidOperation):
                    problem = f"line {n} of the spend log cannot be read, so the spend is unknown"
                    break
                if day_of(t) == day:
                    sums[kind] += usd
    except OSError:
        problem = f"the spend log {log} is missing or unreadable, so the spend is unknown"
    if problem:
        return Status(False, problem, sums["claude"], sums["voyage"], cap, day)
    if cap is None:
        return Status(False, "no spend cap is set ([brain_db] spend_cap_usd_per_day): off means refused, not unlimited", sums["claude"], sums["voyage"], cap, day)
    if sums["claude"] + sums["voyage"] >= cap:
        return Status(False, f"the cap of ${_usd(cap)} a day is reached; the next day (midnight KST) resumes", sums["claude"], sums["voyage"], cap, day)
    return Status(True, "", sums["claude"], sums["voyage"], cap, day)


def record(log: str | Path, kind: str, usd: str | float | Decimal, now: float | None = None) -> None:
    """Append one spend event. flock'd so the brain's workers and the watcher share the file; one short write, no database."""
    if kind not in KINDS:
        raise ValueError(f"kind must be one of {KINDS}")
    d = Decimal(str(usd))
    if not d.is_finite() or d < 0:
        raise ValueError("usd must be a number of dollars, zero or more")
    line = json.dumps({"t": time.time() if now is None else now, "kind": kind, "usd": str(d)}, separators=(", ", ": ")) + "\n"
    fd = os.open(log, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        os.write(fd, line.encode())
    finally:
        os.close(fd)


Runner = Callable[[list[str], dict[str, str]], int]
Probe = Callable[[str, dict[str, str]], bool]


def _hand_paused(gbrain: str, env: dict[str, str]) -> bool:
    """True when the brain's autopilot already holds a pause (`gbrain autopilot --status --json` names a paused_reason). A status that cannot be read is False."""
    try:
        out = subprocess.run([gbrain, "autopilot", "--status", "--json"], env=env, capture_output=True, text=True, timeout=60).stdout
        for line in reversed(out.splitlines()):
            if line.startswith("{"):
                return bool(json.loads(line).get("paused_reason"))
    except (OSError, ValueError, subprocess.SubprocessError):
        pass
    return False


def _run(argv: list[str], env: dict[str, str]) -> int:
    return subprocess.run(argv, env=env, capture_output=True, timeout=60).returncode


def enforce(log: str | Path, config: str | Path, gbrain: str, gbrain_home: str | Path, now: float | None = None,
            run: Runner = _run, say: Callable[[str], None] = print, probe: Probe = _hand_paused) -> Status:
    """One pass: read the status and put the brain's autopilot where it says. Idempotent; only this module's own pause is ever lifted,
    and a pause already on the autopilot (the owner's) is never taken over: it is left unmarked, so the resume never lifts it."""
    st = status(log, read_cap(config), now)
    state = Path(log).with_name(STATE_NAME)
    paused = state.exists()
    env = {**os.environ, "GBRAIN_HOME": str(gbrain_home)}
    if not st.run and not paused:
        if probe(gbrain, env):
            say("autopilot already paused, left as it is: " + st.line)
        elif run([gbrain, "autopilot", "pause", "--reason", "spend cap: " + st.why], env) == 0:
            state.write_text('{"paused": true}\n', encoding="utf-8")
            say(st.line)
        else:
            say("could not pause the autopilot: " + st.line)
    elif st.run and paused:
        if run([gbrain, "autopilot", "resume"], env) == 0:
            state.unlink(missing_ok=True)
            say("resumed: " + st.line)
        else:
            say("could not resume the autopilot: " + st.line)
    return st


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="brain_spend")
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("record")
    r.add_argument("--log", required=True)
    r.add_argument("kind", choices=KINDS)
    r.add_argument("usd")
    s = sub.add_parser("status")
    s.add_argument("--log", required=True)
    s.add_argument("--config", required=True)
    w = sub.add_parser("watch")
    w.add_argument("--log", required=True)
    w.add_argument("--config", required=True)
    w.add_argument("--gbrain", required=True)
    w.add_argument("--gbrain-home", required=True)
    w.add_argument("--interval", type=float, default=60.0)
    a = ap.parse_args(argv)
    if a.cmd == "record":
        try:
            record(a.log, a.kind, a.usd)
        except (ValueError, OSError, InvalidOperation) as e:
            print(f"brain_spend: {e}", file=sys.stderr)
            return 2
        return 0
    if a.cmd == "status":
        st = status(a.log, read_cap(a.config))
        print(st.line)
        return 0 if st.run else STOP_EXIT
    while True:
        try:
            enforce(a.log, a.config, a.gbrain, a.gbrain_home)
        except (OSError, subprocess.SubprocessError) as e:
            print(f"brain_spend: {e}", file=sys.stderr)
        sys.stdout.flush()
        time.sleep(max(a.interval, 1.0))


if __name__ == "__main__":
    sys.exit(main())
