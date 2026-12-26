"""wake_event.py: the event that wakes the minute loop, set by a write that changes a wake or a hold.

A leaf, because service/runner.py imports the passes that call `wake()` (service/answer.py, and service/migrations.py through service/stamp.py): the call cannot live on the runner without a cycle."""
from __future__ import annotations

import threading

from stackshot.core import runner_files as _files

WAKE_EVENT = threading.Event()     # the server's runner waits on it (service/runner.py): the minute loop recomputes its next wake at once


def wake() -> None:
    """Wake the minute loop at once: the event (this process's runner) and the wake file (a runner in another process). The file is written first, so a runner that takes the line as it wakes on the event does not find a newer one."""
    _files.wake()
    WAKE_EVENT.set()
