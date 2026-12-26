"""atomic.py: a file replaced whole: the text goes to a temporary file, then `os.replace` moves it over the old one, so a reader sees the old text or the new, never half.

Neither writer fsyncs, makes a folder or asks the read-only guard (core/readonly.py): a caller that needs one does it itself. Stdlib only."""
from __future__ import annotations

import os
import tempfile
from pathlib import Path


def write_text(path: Path, text: str, *, tmp: Path, unlink_on_error: bool = False) -> None:
    """`text` (utf-8) written to `tmp`, then `tmp` moved over `path`. The mode is the umask's, as `Path.write_text` leaves it. The caller names the temporary file
    (readers and sweepers know some by name). With `unlink_on_error` a write or a move that fails removes it; without, it stays."""
    try:
        tmp.write_text(text, encoding="utf-8")
        os.replace(tmp, path)
    except BaseException:
        if unlink_on_error:
            tmp.unlink(missing_ok=True)
        raise


def write_fresh(path: Path, text: str, *, prefix: str, suffix: str = "") -> None:
    """`text` (utf-8) written to a new temporary file beside `path` (`mkstemp`: a name no other writer has, mode 0600, which `path` then has), then moved over `path`.
    A write or a move that fails removes the temporary file."""
    fd, tmp = tempfile.mkstemp(dir=str(path.parent), prefix=prefix, suffix=suffix)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(text)
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise
