"""readonly_backstop.py: the file-write backstop of a warm standby copy (split out of readonly.py).

On the standby, an audit hook refuses any file write under the instance's own directories (store, repo, brain, state ...) and every
git command that writes. install_backstop() is called once, by web/server.py. The switch itself lives in readonly.py and is read there
at each call (`readonly._RO`), so a test that sets it through readonly._reload_for_test() is honored here. readonly re-exports
everything below, so `readonly.install_backstop` still works; the one exception is `_HOOKED`, a flag that changes: read it here.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path
from typing import Any

_ROOTS: list[str] = []
_HOOKED = False
_WRITE_EVENTS = {
    "os.rename": (0, 1), "os.remove": (0,), "os.rmdir": (0,), "os.mkdir": (0,), "os.truncate": (0,), "os.chmod": (0,),
    "os.utime": (0,), "os.symlink": (1,), "os.link": (1,), "shutil.copyfile": (1,), "shutil.copymode": (1,),
    "shutil.copystat": (1,), "shutil.rmtree": (0,), "shutil.move": (0, 1),
}
_GIT_WRITE = {"commit", "push", "add", "merge", "pull", "fetch", "checkout", "reset", "rebase", "tag", "rm", "mv", "stash", "cherry-pick", "revert", "clean", "apply", "am", "gc"}


def _under(p: Any) -> bool:
    try:
        s = os.fsdecode(p)
    except Exception:                # an fd or something odd: not a path under a root
        return False
    if not s:
        return False
    s = os.path.abspath(s)
    return any(s == r or s.startswith(r + os.sep) for r in _ROOTS)


def _is_write_open(mode: Any, flags: Any) -> bool:
    if isinstance(flags, int):
        if flags & (os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC | os.O_APPEND):
            return True
        return False
    if isinstance(mode, str):
        return any(c in mode for c in "wax+")
    return False


def _hook(event: str, args: tuple) -> None:
    from stackshot.core import readonly as _ro      # at the call, not at load: readonly imports this module at its foot; the switch is read there, so a test that sets it is honored
    if not _ro._RO:
        return
    if event == "open":
        path, mode, flags = (args + (None, None, None))[:3]
        if isinstance(path, int) or not _is_write_open(mode, flags):
            return
        if _under(path):
            raise _ro.ReadOnlyError(f"open {os.fsdecode(path)} for writing")
        return
    idx = _WRITE_EVENTS.get(event)
    if idx is not None:
        for i in idx:
            if i < len(args) and args[i] is not None and _under(args[i]):
                raise _ro.ReadOnlyError(f"{event} {os.fsdecode(args[i])}")
        return
    if event == "subprocess.Popen" and len(args) >= 2:
        argv = args[1]
        try:
            names = [os.path.basename(os.fsdecode(a)) for a in argv]
        except Exception:
            return
        if names and names[0] == "git":
            # the sub-command is the first word that is not an option or an option's value
            raw = [os.fsdecode(a) for a in argv[1:]]
            sub = ""
            i = 0
            while i < len(raw):
                if raw[i] in ("-C", "-c", "--git-dir", "--work-tree"):
                    i += 2
                    continue
                if raw[i].startswith("-"):
                    i += 1
                    continue
                sub = raw[i]
                break
            if sub in _GIT_WRITE:
                raise _ro.ReadOnlyError(f"git {sub}")


def install_backstop(roots: list[Path | str]) -> None:
    """On the standby, refuse every file write under `roots` (the instance's own directories) and every git command that writes.
    An audit hook cannot be removed again, which suits a mode that lasts until the next restart; nothing is installed on the live
    instance. Safe to call more than once: the roots are added, the hook is installed once."""
    global _HOOKED
    from stackshot.core import readonly as _ro
    if not _ro._RO:
        return
    for r in roots:
        if r:
            s = os.path.abspath(os.path.expanduser(str(r)))
            if s not in _ROOTS:
                _ROOTS.append(s)
    if not _HOOKED:
        sys.addaudithook(_hook)
        _HOOKED = True
