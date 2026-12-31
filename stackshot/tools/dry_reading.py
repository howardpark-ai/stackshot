"""tools/dry_reading.py: `stackshot dry-reading`, what the balancer, the hourly audit and the board health check would do on this board now (STACKSHOT_CONFIG names it).

Read only: no item, record or state file is written, nothing is sent and no model is called. The passes are the server's own, run with their `dry` list, so it reads the same with the audit paused, the balancer off or
`[health] mode` off. Each pass reads a copy of the board: the hourly audit's would-be lines are put on that copy, so the hand-over and the mover's tell behind it are read as in one tick. Left out, as they read no
session's state: the stale wake, the busy-stretch tell, the folded-item tell and the daily passes.

    stackshot dry-reading        -> exit 0; 1 when a step could not be read"""
from __future__ import annotations

import argparse
import copy
import sys
import time
from typing import Any, Callable


def _sessions(at: Any, now: float, items: dict[str, dict[str, Any]], out: list[str]) -> None:
    """How many of the sessions the passes look at (the movers of the open items on an agent and their projects' background agents) read busy, idle or unknown, and each VM session's reading."""
    hi = at._hooks().audit_mod("hand_idle")
    names = list(hi.busy_movers(items, now))
    for project in sorted({str((it.get("metadata") or {}).get("project") or "") for it in items.values() if it.get("status") == "open"} - {""}):
        names += at._hand_idle_builders(project)
    seen: dict[str, str] = {}
    for n in names:
        seen.setdefault(n.casefold(), n)
    snap = at._hooks().audit_mod("agent_state").snapshot() or {}
    counts = {"busy": 0, "idle": 0, "unknown": 0}
    on_vm: list[str] = []
    for who in sorted(seen.values(), key=str.casefold):
        word = at._state_word(who, now, snap) or "unknown"
        counts[word] += 1
        if (vm := at._vm_read(who, now)) is not None:
            on_vm.append(f"on a VM: {who} reads {word}" + ("" if vm.known else f" ({vm.st.why}): " + ("retired" if vm.gone else "left alone")))
    out.append(f"{len(seen)} sessions: busy {counts['busy']}, idle {counts['idle']}, unknown {counts['unknown']}; {len(on_vm)} on a VM")
    out.extend(on_vm)


def read(now: float | None = None, items: "dict[str, dict[str, Any]] | None" = None) -> tuple[list[str], bool]:
    """(the report's lines, whether every step was read)."""
    from stackshot.health import run as health
    from stackshot.service import audit_ticks as at
    now = time.time() if now is None else now
    items = items if items is not None else at._hooks().next_report_all(None)
    out: list[str] = []
    whole = True

    def step(title: str, run: Callable[[list[str]], Any]) -> None:
        nonlocal whole
        out.append(f"== {title}")
        lines: list[str] = []
        try:
            run(lines)
        except Exception as e:  # noqa: BLE001  — one step that cannot be read never hides the others
            lines.append(f"not read: {e.__class__.__name__}: {e}")
            whole = False
        out.extend(lines or ["nothing"])

    def audit(lines: list[str]) -> None:
        board = copy.deepcopy(items)
        at._hourly_tick(now, board, dry=lines)
        moved = set(at._hand_idle_tick(now, board, dry=lines))
        acted: set[str] = set()
        left = lambda: {g: it for g, it in board.items() if g not in moved}      # noqa: E731  — a moved item has a new mover: the passes after leave it
        moved |= set(at._front_handon_tick(now, left(), acted=acted, dry=lines))
        at._front_pickup_tick(now, left(), skip=acted, dry=lines)
        at._mover_tell_tick(now, left(), skip=acted, dry=lines)

    def check(lines: list[str]) -> None:
        got = health.tick(now, opts=health.Opts(mode="on", judge="code", dry_run=True, any_state=True))
        if got["skipped"]:
            lines.append(f"skipped: {got['skipped']}")
        lines.extend(got["plan"])

    step("sessions", lambda lines: _sessions(at, now, items, lines))
    step("balancer", lambda lines: at._balance_tick(now, copy.deepcopy(items), dry=lines))
    step("hourly audit", audit)
    step("health check", check)
    return out, whole


def main(argv: list[str] | None = None) -> int:
    argparse.ArgumentParser(prog="stackshot dry-reading", description="What the balancer, the hourly audit and the health check would do on this board now. Writes and sends nothing.").parse_args(argv)
    from stackshot.web import server as _server      # noqa: F401, PLC0415  — the hook tables, as the minute runner installs them: nothing starts
    lines, whole = read()
    print("\n".join(lines))
    return 0 if whole else 1


if __name__ == "__main__":
    sys.exit(main())
