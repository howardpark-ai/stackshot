"""atomic.py: a file replaced whole: the text goes to a temporary file, then `os.replace` moves it over the old one, so a reader sees the old text or the new, never half.

Each writer takes text (written as utf-8) or bytes, and `fsync=True` puts the file's bytes on disk before the move. Neither makes a folder, fsyncs one or asks the read-only guard (core/readonly.py): a caller that needs one does it itself. Stdlib only."""
from __future__ import annotations

import os
import tempfile
from pathlib import Path
from typing import IO, Any


def write_text(path: Path, data: str | bytes, *, tmp: Path, fsync: bool = False, unlink_on_error: bool = False, quiet_unlink: bool = False) -> None:
    """`data` written to `tmp`, then `tmp` moved over `path`. The mode is the umask's, as `Path.write_text` leaves it. The caller names the temporary file
    (readers and sweepers know some by name). With `unlink_on_error` a write or a move that fails removes it; without, it stays. With `quiet_unlink` a removal
    that fails too is passed over, so the first error is the one raised."""
    try:
        if fsync:
            with _open(tmp, data) as f:
                f.write(data)
                f.flush()
                os.fsync(f.fileno())
        elif isinstance(data, bytes):
            tmp.write_bytes(data)
        else:
            tmp.write_text(data, encoding="utf-8")
        os.replace(tmp, path)
    except BaseException:
        if unlink_on_error:
            try:
                tmp.unlink(missing_ok=True)
            except OSError:
                if not quiet_unlink:
                    raise
        raise


def write_fresh(path: Path, data: str | bytes, *, prefix: str, suffix: str = "", fsync: bool = False, mode: int | None = None) -> None:
    """`data` written to a new temporary file beside `path` (`mkstemp`: a name no other writer has, mode 0600, which `path` then has), then moved over `path`.
    `mode` is set on the temporary file, whatever the umask says. A write or a move that fails removes the temporary file."""
    fd, tmp = tempfile.mkstemp(dir=str(path.parent), prefix=prefix, suffix=suffix)
    try:
        if mode is not None:
            os.fchmod(fd, mode)
        with _open(fd, data) as f:
            f.write(data)
            if fsync:
                f.flush()
                os.fsync(f.fileno())
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def _open(file: Path | int, data: str | bytes) -> IO[Any]:
    return open(file, "wb") if isinstance(data, bytes) else open(file, "w", encoding="utf-8")
