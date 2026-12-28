"""interp.py — start a stackshot script as a child process even when the interpreter this process runs on is gone.

See docs/core-modules.md, "interp.py": why the interpreter can be gone and what `resilient` returns.
"""
from __future__ import annotations

import os
import shutil
import sys

from stackshot.core import readonly as _ro  # noqa: E402

_warned: set[str] = set()


def _uv() -> str | None:
    for c in (shutil.which("uv"), os.path.expanduser("~/.local/bin/uv")):
        if c and os.path.isfile(c) and os.access(c, os.X_OK):
            return c
    return None


def _python3() -> str | None:
    for c in (shutil.which("python3"), "/usr/bin/python3"):
        if c and os.path.isfile(c) and os.access(c, os.X_OK):
            return c
    return None


def fallback_argv(argv: list[str]) -> list[str] | None:
    """The argv that runs the same script when argv[0] is gone → None when there is no way to (no script, no uv, no python3)."""
    if len(argv) < 2 or not os.path.isfile(argv[1]):
        return None
    uv = _uv()
    if uv:
        return [uv, "run", "--quiet", "--no-project", "--script", argv[1], *argv[2:]]
    py = _python3()
    return [py, *argv[1:]] if py else None


def resilient(argv: list[str], exists=os.path.exists) -> list[str]:
    """argv as given while its interpreter exists, else the fallback command (see the module doc). `exists` is for a test.
    every child the server starts through here delivers a message (push.py) or runs the audit, so a warm standby copy refuses it."""
    _ro.guard("start a child process")
    argv = list(argv)
    exe = argv[0] if argv else ""
    if not exe or not os.path.isabs(exe) or exists(exe):
        return argv
    fb = fallback_argv(argv)
    if fb is None:
        return argv
    if exe not in _warned:             # once per missing path: the journal says why children now start through uv
        _warned.add(exe)
        print(f"interp: interpreter {exe} is gone; starting children with {fb[0]}", file=sys.stderr, flush=True)
    return fb


def interpreter_status() -> dict:
    """{"path": sys.executable, "exists": bool, "fallback": the command that stands in for it, or None} — one stat, no process."""
    exe = sys.executable
    ok = bool(exe) and os.path.exists(exe)
    fb = None if ok else (_uv() or _python3())
    return {"path": exe, "exists": ok, "fallback": fb}
