"""flock.py: an exclusive lock on a lock file, held for a `with` block, so writers in separate processes take turns. Stdlib only.

Without `fcntl` (Windows) the file is opened and no lock is taken: a module a client machine imports loads there. A lock that must also hold without it,
or be taken again by the thread that has it, is core/xlock.py."""
from __future__ import annotations

try:
    import fcntl
except ModuleNotFoundError:
    fcntl = None  # type: ignore[assignment]
import contextlib
from collections.abc import Iterator
from pathlib import Path


@contextlib.contextmanager
def held(path: str | Path, *, mode: str = "w") -> Iterator[None]:
    """The lock on `path`, waited for with no time limit. The file's folder is made when it is missing, the file is opened with `mode`, and it stays after the block."""
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    with open(path, mode) as f:
        if fcntl is not None:
            fcntl.flock(f, fcntl.LOCK_EX)
        try:
            yield
        finally:
            if fcntl is not None:
                fcntl.flock(f, fcntl.LOCK_UN)
