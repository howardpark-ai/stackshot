"""nowindow.py: subprocess kwargs for a child started with no window. Stdlib only, so the puller, the version file and the server's own
git calls share one copy (the puller imports version.py, so version.py cannot import the puller)."""
from __future__ import annotations

import os
import subprocess

WINDOWS = os.name == "nt"


def quiet(windows: bool | None = None) -> dict:
    """subprocess kwargs for a child started with no window. pythonw has no console, so a console child (git.exe, claude.exe) gets a
    fresh one and Windows 11 opens its default terminal for it, which flashes on a desktop. Windows: creationflags CREATE_NO_WINDOW and
    stdin DEVNULL; elsewhere only stdin DEVNULL. `windows` overrides the platform (the puller passes its own WINDOWS, which a test sets)."""
    if WINDOWS if windows is None else windows:   # CREATE_NO_WINDOW is missing from subprocess off Windows, hence getattr
        return {"creationflags": getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000), "stdin": subprocess.DEVNULL}
    return {"stdin": subprocess.DEVNULL}
