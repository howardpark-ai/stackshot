"""service/release_state.py: the release state record, written by whatever does the deploy (tools/deploy_timer.py) and read by a VM before it queues a change.

  `POST /client/release-state`     `Authorization: Bearer <the token [release_state] key names>`; {state, pr}, nothing else; the server stamps the time and the writer
  `POST /client/vm-release-state`  `Authorization: Bearer <a delivery key [vm_github] delivery names>`; nothing else is read → {"paused": bool, "last": {"result": "good"|"failed", "pr": n} | null}

The record is one append-only file in the state folder, a JSON object a line: {"state", "pr", "at", "by"}. Its last line is the state now. Only a `good` or `failed` last line is not paused: a missing or
unreadable file, a cut line, `unclear` and `running` all are. A `running` older than a deploy can take raises the service's job alert. web/delivery_gate.py holds both keys to their routes."""
from __future__ import annotations

import datetime as dt
import json
import os
import re
import sys
import time
from typing import Any

from stackshot.core import config as _cfg
from stackshot.core.xlock import XLock
from stackshot.service import vm_github as _vm_github

STATES = ("unclear", "running", "good", "failed")
RESULTS = ("good", "failed")
LIMIT_S = 7200      # units/stackshot-deploy-timer.service.in ends a tick after 2 h, so no deploy runs longer
UNIT = "release-state"
_TOLD: dict[str, bool] = {}


def deployer_key(name: str) -> bool:
    """Whether the client name `name` is a deployer's: by the name alone, so it is held to its route whatever the config says."""
    return name.endswith(_cfg.DEPLOYER_KEY_SUFFIX)


def key_name() -> str:
    """The deployer's client name, "" while none is configured or the one written does not end as a deployer key does."""
    table = _cfg.get("release_state", default=None)
    v = _cfg.RELEASE_STATE_KEY.of(table) if isinstance(table, dict) else ""
    return v if isinstance(v, str) and deployer_key(v) else ""


def record_file():
    return _cfg.state("release-state.jsonl")


def _row(line: bytes) -> "dict[str, Any] | None":
    try:
        r = json.loads(line)
    except (ValueError, RecursionError):
        return None
    ok = isinstance(r, dict) and r.get("state") in STATES and type(r.get("pr")) is int and type(r.get("at")) is int
    return r if ok else None


def read_record() -> "tuple[dict[str, Any] | None, dict[str, Any] | None]":
    """(the state now, the last result): None for what the record does not say or cannot be read."""
    try:
        rows = [_row(line) for line in record_file().read_bytes().split(b"\n") if line]
    except OSError:
        return None, None
    last = next((r for r in reversed(rows) if r and r["state"] in RESULTS), None)
    return rows[-1] if rows else None, last


def _append(row: dict[str, Any]) -> None:
    """One line, on disk before this returns. A cut line left by an earlier write is closed first."""
    p = record_file()
    p.parent.mkdir(parents=True, exist_ok=True)
    with XLock("release-state"):
        fd = os.open(p, os.O_RDWR | os.O_APPEND | os.O_CREAT, 0o600)
        try:
            size = os.fstat(fd).st_size
            lead = b"\n" if size and os.pread(fd, 1, size - 1) != b"\n" else b""
            data = lead + json.dumps(row, separators=(",", ":")).encode() + b"\n"
            while data:
                data = data[os.write(fd, data):]
            os.fsync(fd)
        finally:
            os.close(fd)


def _say(line: str) -> None:
    print(f"release state: {line}", file=sys.stderr, flush=True)


def write(who: str, body: Any) -> tuple[int, dict[str, Any]]:
    """(status, JSON) for the client name `who` whose token the request proved ("" = none)."""
    if not who:
        return 401, {"error": "unauthorized: the deployer's key is required"}
    key = key_name()
    if not key:
        return 404, {"error": "no such write"}
    if who != key:
        _say(f"caller={who} refused: not the deployer's key")
        return 403, {"error": "only the deployer's key may write the release state"}
    if not (isinstance(body, dict) and set(body) == {"state", "pr"} and body["state"] in STATES and type(body["pr"]) is int and 0 <= body["pr"] < 10 ** 9):
        return 400, {"error": "the fields are exactly state (unclear, running, good or failed) and pr (a pull request number, 0 for none)"}
    try:
        _append({"state": body["state"], "pr": body["pr"], "at": int(time.time()), "by": who})
    except OSError as e:
        _say(f"not written: {type(e).__name__}")
        return 503, {"error": "the release state record could not be written"}
    _say(f"caller={who} wrote {body['state']} for PR #{body['pr']}")
    return 200, {"ok": True}


def answer(who: str) -> tuple[int, dict[str, Any]]:
    """(status, JSON) of `vm-release-state` for the client name `who`. A caller takes anything but 200 with paused false as paused."""
    allowed = _vm_github.machines()
    if not allowed:
        return 404, {"error": "no such write"}
    if not who:
        return 401, {"error": "unauthorized: a machine token is required"}
    try:
        vm = _vm_github.delivery(_vm_github.table()).get(who, "")
    except _vm_github.Failed as e:
        _say(f"read by {who} failed: {e}")
        return 503, {"error": str(e)}
    if not vm:
        return 403, {"error": "only a VM's delivery key may read this"}
    if vm not in allowed:
        return 403, {"error": "this VM is given no token"}
    now, last = read_record()
    return 200, {"paused": now is None or now["state"] not in RESULTS, "last": {"result": last["state"], "pr": last["pr"]} if last else None}


def stale_tick() -> None:
    """The runner's ten-minute look: a `running` older than a deploy can take is the service's job alert (service/job_alert.py), closed by the first look that finds it gone. Never raises."""
    try:
        if not key_name():
            return
        now, _last = read_record()
        stale = bool(now and now["state"] == "running" and time.time() - now["at"] > LIMIT_S)
        if _TOLD.get(UNIT) == stale:
            return
        from stackshot.service import job_alert as _jobalert  # noqa: PLC0415  (as vm_github.alert_tick)
        body = {"unit": UNIT, "host": re.sub(r"[^A-Za-z0-9_.-]+", "-", os.uname().nodename)[:63], "time": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")}
        status, out = _jobalert._jobalert_failed_post("server", {**body, "project": "-"}) if stale else _jobalert._jobalert_ok_post("server", body)
        if status == 200:
            _TOLD[UNIT] = stale
        else:
            _say(f"no alert: {out.get('error')}")
    except Exception as e:  # noqa: BLE001  (its text could quote an input, so only its type is said)
        _say(f"tick not run: {type(e).__name__}")
