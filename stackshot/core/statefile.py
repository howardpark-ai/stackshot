"""statefile.py: reading a JSON state file that a program writes and reads back. A missing file and a broken one are not the same: a broken one is set aside and said,
so the next save does not destroy what stood there. Stdlib only; the caller holds whatever lock the file needs."""
from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path
from typing import Any


def read_json(path: Path, *, said: str) -> dict[str, Any] | None:
    """The object in `path`, or None when there is no file. A file that holds no JSON object is moved to `<name>.corrupt-<time>` (one such copy is kept), one stderr
    line starting with `said` names it, and the answer is None. A file that cannot be read, or is not utf-8, raises and stays as it is."""
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return None
    try:
        d = json.loads(text)
        if not isinstance(d, dict):
            raise ValueError("not an object")
    except ValueError:
        for old in path.parent.glob(path.name + ".corrupt-*"):
            old.unlink(missing_ok=True)
        os.replace(path, path.parent / f"{path.name}.corrupt-{int(time.time())}")
        print(f"{said}: {path} did not parse; kept as {path.name}.corrupt-*, starting empty", file=sys.stderr, flush=True)
        return None
    return d
