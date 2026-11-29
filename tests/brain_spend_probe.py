#!/usr/bin/env python3
"""tests/brain_spend_probe.py: the perf probe of the brain spend cap (board-create stage 6). NOT a suite (no `_scratch`-run `_scenario` name: CI never runs it); the owner or a session runs it by hand:

    python3 tests/brain_spend_probe.py [--events 5000] [--budget-ms 50] [--baseline-cmd '<the old budget-watch command>']

It measures what the plan asks of the counter: the cost per spend event. Over a log that already holds a day of events it times `record()` (one flock'd append) and `status()` (one read of the
log), and checks that the module opens no network or database connection (it imports no database client and no socket). PASS when the median and the slowest 1 % of `record()` and the per-event share
of one `status()` are under --budget-ms (default 50 ms). With --baseline-cmd it also times that command once, so the existing budget-watch run time is printed beside the numbers (not a pass line).
Exit 0 PASS, 1 FAIL. Everything it makes is in one scratch folder removed when it ends."""
import argparse, os, pathlib, shlex, statistics, subprocess, sys, time

SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
sys.path.insert(0, SCR); sys.path.insert(0, STACK)
import _scratch
from decimal import Decimal
from stackshot.core import brain_spend as bs


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--events", type=int, default=5000)
    ap.add_argument("--budget-ms", type=float, default=50.0)
    ap.add_argument("--baseline-cmd", default="")
    a = ap.parse_args()
    log = pathlib.Path(_scratch.mkdtemp(prefix="brainspendprobe-")) / "brain-spend.log"
    now = time.time()
    for i in range(a.events):
        bs.record(log, "claude" if i % 2 else "voyage", "0.0001", now=now)
    rec = []
    for _ in range(200):
        t = time.perf_counter(); bs.record(log, "claude", "0.0001", now=now); rec.append((time.perf_counter() - t) * 1000)
    st = []
    for _ in range(20):
        t = time.perf_counter(); bs.status(log, Decimal(10_000), now); st.append((time.perf_counter() - t) * 1000)
    per_event_status = statistics.median(st) / max(a.events, 1)
    rec.sort()
    med, p99 = statistics.median(rec), rec[int(len(rec) * 0.99) - 1]
    print(f"record: median {med:.3f} ms, p99 {p99:.3f} ms over 200 appends to a log of {a.events} events")
    print(f"status: median {statistics.median(st):.3f} ms for the whole log ({per_event_status * 1000:.3f} us per event)")
    sockets = [m for m in ("socket", "psycopg", "psycopg2", "asyncpg", "sqlite3") if m in sys.modules and m in bs.__dict__]
    print(f"database or network client imported by the module: {sockets or 'none'}")
    if a.baseline_cmd:
        t = time.perf_counter(); subprocess.run(shlex.split(a.baseline_cmd), capture_output=True, timeout=600)
        print(f"baseline command: {(time.perf_counter() - t) * 1000:.0f} ms ({a.baseline_cmd})")
    ok = med < a.budget_ms and p99 < a.budget_ms and statistics.median(st) < a.budget_ms and not sockets
    print(("PASS" if ok else "FAIL") + f": threshold {a.budget_ms:.0f} ms per event, no database connection")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
