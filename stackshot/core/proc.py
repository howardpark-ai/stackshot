"""proc.py: a child process run with its output captured and a time limit that every caller has to name. Stdlib and core/timing.py only."""
from __future__ import annotations

import os
import subprocess
from pathlib import Path
from typing import Any

from stackshot.core import timing as _timing


def run(cmd: list[Any], *, timeout: float, **kw: Any) -> subprocess.CompletedProcess:
    """`subprocess.run(cmd, capture_output=True, timeout=timeout, **kw)`: it raises what that raises (`TimeoutExpired`, `OSError`), and a nonzero exit raises only with `check=True`."""
    with _timing.step("sub." + os.path.basename(str(cmd[0]))):
        return subprocess.run(cmd, capture_output=True, timeout=timeout, **kw)


def git(repo: str | Path, *args: str, timeout: float, **kw: Any) -> subprocess.CompletedProcess:
    """`git -C <repo> <args>` through `run`."""
    return run(["git", "-C", str(repo), *args], timeout=timeout, **kw)
