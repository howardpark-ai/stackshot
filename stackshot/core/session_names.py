"""session_names.py — session names: the one rule a newly given name is held to, and the one way a name becomes a file name.

A name is any text: a pane name or a title in any language (a slash, a backslash or a leading dot included), a transcript or cloud id, a member, an outside party, "a script on <host>". `why_refused` refuses
only what is never a name: a control or line-separator character, and more than MAX_BYTES bytes of UTF-8. Every place that names a file after a session takes its path from `path_in` (or `read_path`, `moved`);
`name_of` reads a queue file's name back. Stdlib only."""
from __future__ import annotations

import hashlib
import json
import os
import re
import unicodedata
from pathlib import Path

MAX_BYTES = 1000      # no name in use comes near it
FILE_MAX = 220        # a file name holds 255 bytes, and the longest a caller builds around a stem adds 32
_MARK = "~"           # opens every encoded stem
_ENCODED = re.compile(r"~[A-Za-z0-9._-]{0,80}~[0-9a-f]{64}")


def _control(s: str) -> bool:
    return any(unicodedata.category(c) in ("Cc", "Cs", "Zl", "Zp") for c in s)


def why_refused(name: str) -> str:
    """Why `name` is not taken as a session name, in words; "" when it is (an empty name too: whether one is needed is the caller's)."""
    s = str(name)
    if _control(s):
        return "it has a control character"
    if len(s.encode("utf-8")) > MAX_BYTES:
        return f"it is longer than {MAX_BYTES} bytes"
    return ""


def refusal(field: str, name: str) -> str:
    """The refusal a door answers with for `field`, "" when the name is accepted."""
    why = why_refused(name)
    return f"Refused: {field}: session names have one accepted form, and {why}" if why else ""


def file_stem(name: str) -> str:
    """The name's file name, without a suffix: the name itself when it can stand as one (no slash, no leading dot, no control character, at most FILE_MAX bytes, not in the encoded form), else "~", its plain
    characters and the SHA-256 of the whole name. A plain stem never has the encoded form and an encoded one always does; a stem is one path component of at most FILE_MAX bytes, whatever the name."""
    s = str(name)
    if s and "/" not in s and not s.startswith(".") and not _control(s) and len(s.encode("utf-8")) <= FILE_MAX and not _ENCODED.fullmatch(s):
        return s
    return f"{_MARK}{re.sub(r'[^A-Za-z0-9._-]', '_', s)[:80]}{_MARK}{hashlib.sha256(s.encode('utf-8', 'surrogatepass')).hexdigest()}"


def path_in(folder: str | Path, name: str, suffix: str = "") -> Path:
    """The name's file in `folder` (file_stem and `suffix`, at most 32 bytes). Raises ValueError when the finished path is not directly inside the folder."""
    path = Path(folder) / (file_stem(name) + suffix)
    if os.path.dirname(os.path.abspath(path)) != os.path.abspath(folder):
        raise ValueError(f"not a file of {folder}: {name!r}")
    return path


def earlier(folder: str | Path, stem: str, suffix: str = "") -> Path | None:
    """The file `stem` + `suffix` of an earlier naming, when it is a file directly in `folder`; None otherwise. An encoded stem is never an earlier one."""
    leaf = stem + suffix
    if leaf in ("", ".", "..") or "/" in leaf or _ENCODED.fullmatch(stem):
        return None
    path = Path(folder) / leaf
    return path if os.path.isfile(path) else None      # False for a name no file system takes


def read_path(folder: str | Path, name: str, suffix: str = "") -> Path:
    """Where to read a file another program writes: the name's own file, else the one under the name as written."""
    path = path_in(folder, name, suffix)
    return path if path.is_file() else earlier(folder, str(name), suffix) or path


def moved(folder: str | Path, name: str, suffix: str = "") -> Path:
    """The name's own file of a kind this program writes; one under the name as written is renamed to it first."""
    path = path_in(folder, name, suffix)
    old = earlier(folder, str(name), suffix)
    if old is not None and old != path and not path.exists():
        try:
            os.replace(old, path)
        except FileNotFoundError:      # another process moved it
            pass
    return path


def name_of(path: str | Path) -> str:
    """The name a queue file is for: its stem, or, for an encoded stem, the `to` its first line records ("" when that cannot be read or is another name's)."""
    stem = Path(path).name.removesuffix(".jsonl")
    if not _ENCODED.fullmatch(stem):
        return stem
    try:
        with open(path, encoding="utf-8") as f:
            to = str(json.loads(f.readline()).get("to") or "")
    except (OSError, ValueError, AttributeError):
        return ""
    return to if to and file_stem(to) == stem else ""
