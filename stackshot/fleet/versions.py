"""versions.py — installed vs latest for the Machines panel.

The packages come from stackshot.toml [machines_panel]: `installed = "fleet"` (one version per machine, from the machine.json
`claude` (or the key `fact` names, e.g. `fact = "gbrain"`: only the machines that report it get a row) of the session and machine state the server keeps of its clients (clients.py, fleet.py), the publisher's own from
`self_cmd`) or `"cmd:<command>"` (this box; the first version-shaped token the command prints); `latest = "npm:<package>"` or
`"github-release:<owner/repo>"`; `machines = [letters]` where a host-only package runs.
A machine is online while its puller checks in, within [client] online_minutes (machine.json `online`, written by clients.py),
else "offline since" its last check-in; a machine with no puller on record is offline since it was last seen. The publisher is
always live; it is the box the server runs on, [fleet] publisher_letter when set, else found from the hostname (fleet.publisher). (The ssh probe of the fleet-state writer, and `[client] liveness`, were removed.)
A machine with no sala fleet letter has no row here: the Machines panel draws it from the machine list a fleet manager posts (ui/render_panel.py, service/machines_panel.py).
Output: <state>/site/versions.json
{"checked", "packages": [{name, installed, latest, state, machines?, machine_state?}]}. The latest lookups (network) are cached CACHE_MIN minutes in versions.latest.json;
write(force=True) refreshes them. Installed versions are read on every call (cheap, no network)."""
from __future__ import annotations
import os as _os, sys as _sys
if not __package__:   # started as a script (python3 stackshot/<area>/<name>.py): the checkout must be importable
    _here = _os.path.dirname(_os.path.abspath(__file__))
    _sys.path[:] = [_os.path.dirname(_os.path.dirname(_here))] + [p for p in _sys.path if _os.path.abspath(p or ".") != _here]

import datetime as dt
import json
import os
import re
import shlex
import subprocess
import sys
import time
from pathlib import Path

from stackshot.core import config as _cfg
from stackshot.core.nowindow import quiet as _quiet
from stackshot.fleet import fleet as _fleet

OUT: Path = _cfg.state("site", "versions.json")
LATEST: Path = _cfg.state("site", "versions.latest.json")
CACHE_MIN = 15
ZONE = _cfg.tz()


def _pub() -> str:          # the publisher's key, read at use (a reload is live): [fleet] publisher_letter, else found from the hostname (fleet.publisher)
    return _fleet.publisher()


def _run(cmd: list[str], timeout: int = 20, env: dict | None = None) -> str:
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, env=env, **_quiet())
        return r.stdout.strip() if r.returncode == 0 else ""
    except Exception:
        return ""


def _norm(v: str | None) -> str:
    return (v or "").strip().lstrip("v")


def _vt(v: str) -> tuple:
    try:
        return tuple(int(x) for x in v.split("."))
    except Exception:
        return (0,)


def _latest(spec: str) -> str:
    kind, _, arg = str(spec).partition(":")
    if kind == "npm":
        out = _run(["/usr/bin/npm", "view", arg, "version"])
        return out.splitlines()[-1] if out else ""
    if kind == "github-release":
        return _run(["gh", "release", "view", "--repo", arg, "--json", "tagName", "-q", ".tagName"])
    return ""


def latest_all(force: bool = False) -> dict[str, str]:
    """name → latest version, from the cache unless it is older than CACHE_MIN or force; a failed lookup keeps the old value."""
    try:
        prev = json.load(open(LATEST, encoding="utf-8"))
    except Exception:
        prev = {}
    fresh = LATEST.exists() and time.time() - LATEST.stat().st_mtime < CACHE_MIN * 60
    if (fresh and not force) or not _cfg.get("machines_panel", "latest_lookups", default=True):
        return prev                              # latest_lookups = false: an instance that asks no outside service (a staging copy)
    out = dict(prev)
    for pk in _cfg.get("machines_panel", "packages") or []:
        if pk.get("latest"):
            v = _latest(pk["latest"])
            if v:
                out[pk["name"]] = v
    LATEST.parent.mkdir(parents=True, exist_ok=True)
    tmp = LATEST.with_suffix(".tmp"); json.dump(out, open(tmp, "w", encoding="utf-8")); os.replace(tmp, LATEST)
    return out


_VER = re.compile(r"\d+\.\d+(?:\.[\w-]+)*")


def _installed_cmd(cmd: str) -> str:
    """The first version-shaped token the command prints ("1.2.3 (Tool)" → 1.2.3; "mytool 0.1.2.3" → 0.1.2.3)."""
    parts = [os.path.expanduser(x) for x in shlex.split(cmd)]
    env = dict(os.environ); d = os.path.dirname(parts[0])
    if d: env["PATH"] = d + os.pathsep + env.get("PATH", "")   # a `#!/usr/bin/env bun` script finds its runtime next to it, whatever PATH the unit has
    out = _run(parts, env=env)                                 # (the gbrain card read "?" under the service's PATH)
    m = _VER.search(out or "")
    return _norm(m.group(0)) if m else ""


def _local(iso: str) -> str:
    return dt.datetime.fromisoformat(str(iso).replace("Z", "+00:00")).astimezone(ZONE).strftime("%m-%d %H:%M %Z")


def machines_state(fact: str = "claude") -> tuple[dict[str, str], dict[str, str]]:
    """(letter → the version in machine.json `fact` (the CLI's `claude` unless a package names another), letter → "live" | "offline since …") from the session and machine state: a machine is online
    while its puller checks in (machine.json `online`, written by clients.py), the publisher always; a machine with no puller
    on record is offline since it was last seen."""
    machines: dict[str, str] = {}; state: dict[str, str] = {}
    for L in _fleet.drawn_letters():                         # a retired box (its row in paths.fleet_names commented out) is no card, whatever folder it left
        d = _fleet.read(L, "machine")
        if not d:
            continue
        machines[L] = _norm(d.get(fact, ""))
        if L == _pub():
            state[L] = "live"; continue
        on = d.get("online") if isinstance(d.get("online"), dict) else None
        if on and on.get("ok"):
            state[L] = "live"
        elif on and on.get("since"):
            state[L] = "offline since " + _local(str(on["since"]))
        else:                                                # no puller vouches for it: its last sign of life says since when
            try:
                state[L] = "offline since " + _local(d.get("checked", ""))
            except Exception:
                state[L] = "offline"
    return machines, state


def write(force: bool = False) -> dict:
    latest = latest_all(force)
    rows = []
    for pk in _cfg.get("machines_panel", "packages") or []:
        name = pk["name"]; inst_spec = str(pk.get("installed") or "")
        extra: dict = {}
        if inst_spec == "fleet":
            machines, state = machines_state(str(pk.get("fact") or "claude"))
            own = _installed_cmd(pk["self_cmd"]) if pk.get("self_cmd") else ""
            if own:
                machines[_pub()] = own; state[_pub()] = "live"          # this box: the binary itself, not its fleet file
            inst = min((v for v in machines.values() if v), key=_vt, default="")   # the fleet's oldest = the version the fleet is "on"
            extra = {"machines": machines, "machine_state": state}
        elif inst_spec.startswith("cmd:"):
            inst = _installed_cmd(inst_spec[4:])
        else:
            inst = ""
        if pk.get("machines"):
            extra["hosts"] = list(pk["machines"])
        i, l = _norm(inst), _norm(latest.get(name, ""))
        st = "unknown" if not i or not l else ("latest" if i == l else "update")
        rows.append({"name": name, "installed": i or "?", "latest": l or "?", "state": st, **extra})
    doc = {"checked": dt.datetime.now(ZONE).strftime("%Y-%m-%d %H:%M %Z"), "packages": rows}
    OUT.parent.mkdir(parents=True, exist_ok=True)
    tmp = OUT.with_suffix(".tmp"); json.dump(doc, open(tmp, "w", encoding="utf-8"), indent=1); os.replace(tmp, OUT)
    return doc


if __name__ == "__main__":
    print(json.dumps(write(force="--force" in sys.argv)))
