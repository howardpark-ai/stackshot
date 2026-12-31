"""vm_jobs.py (service): the runner's ten-minute look at the VM job queue (core/vm_jobs.py). While a job ran out of time without the VM taking it, and none has been taken since, the service's job
alert stands (service/job_alert.py, unit `vm-jobs`); the first look after a hand-out closes it."""
from __future__ import annotations

import datetime as dt
import os
import re
import sys

from stackshot.core import vm_jobs as _vmjobs

UNIT = "vm-jobs"
_TOLD: list[bool] = []      # the last state the alert took, so a change is reported once


def queue_tick() -> None:
    """A report that was not taken is tried again. Never raises."""
    try:
        _vmjobs.sweep()
        on = _vmjobs.enabled() or _vmjobs.sala_enabled()
        failing = on and _vmjobs.unfetched()
        if (_TOLD and _TOLD[0] == failing) or (not failing and not _TOLD and not on):
            return
        from stackshot.service import job_alert as _jobalert  # noqa: PLC0415  (as vm_github.alert_tick)
        body = {"unit": UNIT, "host": re.sub(r"[^A-Za-z0-9_.-]+", "-", os.uname().nodename)[:63], "time": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")}
        status, out = _jobalert._jobalert_failed_post("server", {**body, "project": "-"}) if failing else _jobalert._jobalert_ok_post("server", body)
        if status == 200:
            _TOLD[:] = [failing]
        else:
            print(f"vm-jobs: no alert: {out.get('error')}", file=sys.stderr, flush=True)
    except Exception as e:  # noqa: BLE001  — its text could quote an input, so only its type is said
        print(f"vm-jobs: tick not run: {type(e).__name__}", file=sys.stderr, flush=True)
