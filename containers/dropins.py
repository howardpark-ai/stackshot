#!/usr/bin/env python3
"""Make the installed systemd user units run their service in a container, and undo it.

    python3 containers/dropins.py write  [--units DIR]   # one 50-container.conf per installed unit
    python3 containers/dropins.py remove [--units DIR]   # the way back

It writes and removes those files only. It never calls systemctl or docker: nothing changes until the
units are reloaded and restarted by hand (docs/containers.md). Standard library only.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

CHECKOUT = Path(__file__).resolve().parent.parent
FILE = "50-container.conf"
CLI = ["python", "-m", "stackshot.cli"]
# unit -> (compose service, takes HUP on reload)
SERVICES = {"stackshot.service": ("server", True), "stackshot-minute.service": ("minute", True),
            "stackshot-frontdoor.service": ("frontdoor", False), "stackshot-signin.service": ("signin", False),
            "stackshot-splitter.service": ("splitter", False), "anchor-hub.service": ("anchor-hub", True)}
# the units a second board adds (stackshot-board-<name>.service, stackshot-minute-<name>.service)
PER_BOARD = {"stackshot-board-*.service": "stackshot.service", "stackshot-minute-*.service": "stackshot-minute.service"}
# periodic jobs: unit -> command. Jobs that call systemctl, and the units that move the code, stay on the host (docs/containers.md).
JOBS = {"stackshot-audit.service": CLI + ["audit", "boards"],
        "stackshot-stale-waits.service": ["python", "-m", "stackshot.audit.stale_waits_boards"],
        "stackshot-memo-files-clean.service": CLI + ["memo-files-clean"],
        "stackshot-pages-mirror.service": CLI + ["pages-mirror"],
        "stackshot-standby-push.service": CLI + ["standby-push"]}
# a second command the unit runs after the first, its failure ignored
AFTER = {"stackshot-audit.service": CLI + ["audit", "boards", "--after-scans"]}


def dropin(unit: str, like: str, checkout: Path = CHECKOUT) -> str:
    """The drop-in of `unit`, which runs what `like` (the same unit, or the main board's) runs."""
    name = unit.removesuffix(".service")
    run = f"/bin/sh {checkout}/containers/run.sh {name}"
    # the daemon first: at a boot the units and the daemon start together
    lines = ["# written by containers/dropins.py; `dropins.py remove` takes it away",
             "[Unit]", "After=docker.service", "Wants=docker.service", "[Service]"]
    if like in JOBS:
        lines += ["ExecStart=", f"ExecStart={run} job {' '.join(JOBS[like])}"]
        if like in AFTER:
            lines += ["ExecStartPost=", f"ExecStartPost=-/usr/bin/timeout 1800 {run} job {' '.join(AFTER[like])}"]
    else:
        service, reload = SERVICES[like]
        if service == "splitter":
            lines += ["Type=exec"]      # Caddy's ready notice does not come out of the container
        lines += ["ExecStart=", f"ExecStart={run} {service}",
                  # a stop ends `compose run` with 143 (the container got SIGTERM) or 130 (compose got it first): no failure
                  "SuccessExitStatus=130 143",
                  # a daemon that restarts ends it the same way, and on-failure would leave the service stopped; `systemctl stop` still stops
                  "Restart=always"]
        if reload:
            lines += ["ExecReload=", f"ExecReload=/usr/bin/env docker -H unix://%t/docker.sock kill --signal HUP {name}"]
    lines += [f"ExecStop=-/usr/bin/env docker -H unix://%t/docker.sock stop -t 30 {name}"]
    return "\n".join(lines) + "\n"


def installed(units: Path) -> list[tuple[str, str]]:
    """(unit, the unit it runs like) for each unit of `units` that moves into a container."""
    found = [(u, u) for u in (*SERVICES, *JOBS) if (units / u).exists()]
    for pattern, like in PER_BOARD.items():
        found += [(p.name, like) for p in sorted(units.glob(pattern))]
    return found


def write(units: Path, checkout: Path = CHECKOUT) -> list[Path]:
    out = []
    for unit, like in installed(units):
        folder = units / f"{unit}.d"
        folder.mkdir(exist_ok=True)
        (folder / FILE).write_text(dropin(unit, like, checkout), encoding="utf-8")
        out.append(folder / FILE)
    return out


def remove(units: Path) -> list[Path]:
    """Every drop-in this made, one of a unit that is gone included."""
    out = sorted(units.glob(f"*.service.d/{FILE}"))
    for path in out:
        path.unlink()
        if not any(path.parent.iterdir()):
            path.parent.rmdir()
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("verb", choices=["write", "remove"])
    ap.add_argument("--units", type=Path, default=Path.home() / ".config" / "systemd" / "user")
    a = ap.parse_args(argv)
    done = write(a.units) if a.verb == "write" else remove(a.units)
    for path in done:
        print(f"{'wrote' if a.verb == 'write' else 'removed'} {path}")
    if not done:
        print(f"nothing to {a.verb} in {a.units}")
    print("next: systemctl --user daemon-reload, then restart the units (docs/containers.md)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
