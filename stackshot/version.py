"""version.py: the release version of this checkout, for healthz, the MCP server info, `stackshot --version` and the puller's report.

One text file, `stackshot/_version.txt` (not tracked by git), holds one line: the output of
`git describe --tags --match 'v[0-9]*' --long --always`. `--long` keeps the commit in the line even on a tag
(`v0.1.0-0-g<sha>`), so the line can be checked against the checkout's HEAD. deploy.sh and the puller write it
after they move the checkout; the server, the CLI and the puller read it. Standard library only (the puller and the client import it on every box).

    read()          -> the version as shown ("v0.1.0", "v0.1.0-3-g<sha>", "untagged-<sha>"), or None
    write(root)     -> the same, after writing the file (temp file, rename); None when git cannot say
    python3 -m stackshot.version --write     the entry deploy.sh uses (exit 1 when nothing could be written)
"""
from __future__ import annotations

import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

from stackshot import paths as _paths
from stackshot.core.nowindow import quiet as _quiet

FILE = "_version.txt"
_LONG = re.compile(r"^(?P<tag>v[0-9].*)-(?P<n>[0-9]+)-g(?P<sha>[0-9a-f]{4,40})$")
_BARE = re.compile(r"^(?P<sha>[0-9a-f]{4,40})$")
_DESCRIBE = ["describe", "--tags", "--match", "v[0-9]*", "--long", "--always"]


def head_short(root: Path | str | None = None) -> str | None:
    """The short commit (12 hex) the checkout at `root` is at, read from its .git directory (file reads: no process, no lock); None when it cannot be read."""
    try:
        g = Path(root or _paths.ROOT) / ".git"
        if g.is_file():                                         # a worktree: `gitdir: <path>`
            g = Path(g.read_text().split("gitdir:", 1)[1].strip())
        head = (g / "HEAD").read_text().strip()
        if not head.startswith("ref:"):
            return head[:12]
        ref = head.split(None, 1)[1]
        common = g / "commondir"
        for base in (g, (g / common.read_text().strip()).resolve() if common.is_file() else g):
            if (base / ref).is_file():
                return (base / ref).read_text().strip()[:12]
            packed = base / "packed-refs"
            if packed.is_file():
                for line in packed.read_text().splitlines():
                    if line.endswith(" " + ref):
                        return line.split()[0][:12]
        return None
    except Exception:  # noqa: BLE001
        return None


def shown(line: str) -> tuple[str, str] | None:
    """(the version as shown, the commit the line names) for a describe line, None when it is neither shape.
    On the tag the shown form is the tag; ahead of it, the describe form; with no tag, `untagged-<sha>`."""
    line = line.strip()
    m = _LONG.match(line)
    if m:
        return (m["tag"] if m["n"] == "0" else f"{m['tag']}-{m['n']}-g{m['sha']}"), m["sha"]
    m = _BARE.match(line)
    return (f"untagged-{m['sha']}", m["sha"]) if m else None


def read(root: Path | str | None = None) -> str | None:
    """The version of the checkout at `root` (default: this one), None when the file is missing, unreadable, not a describe line,
    or names another commit than the checkout's HEAD (a rollback to a commit with no version step leaves the file of the newer one). Never starts a process."""
    root = Path(root or _paths.ROOT)
    try:
        got = shown((root / "stackshot" / FILE).read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return None
    head = head_short(root)
    if got is None or not head or not head.startswith(got[1][:12]) and not got[1].startswith(head):
        return None
    return got[0]


def write(root: Path | str | None = None) -> str | None:
    """Ask git for the describe line of the checkout at `root` and store it; return the version as shown, None when git could not say (the file is left as it was)."""
    root = Path(root or _paths.ROOT)
    try:
        r = subprocess.run(["git", "-C", str(root), *_DESCRIBE], capture_output=True, text=True, timeout=30, **_quiet())
        line = r.stdout.strip()
        got = shown(line) if r.returncode == 0 else None
        if got is None:
            return None
        d = root / "stackshot"
        fd, tmp = tempfile.mkstemp(dir=d, prefix=FILE + ".")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                f.write(line + "\n")
            os.replace(tmp, d / FILE)
        except BaseException:
            try:
                os.unlink(tmp)
            except OSError:
                pass
            raise
        return got[0]
    except Exception:  # noqa: BLE001  — a version file never blocks what called it
        return None


def line(root: Path | str | None = None) -> str:
    """The `--version` text: `stackshot <version> (commit <12 hex>)`, with what is unknown left out."""
    v, c = read(root), head_short(root)
    return " ".join(["stackshot"] + ([v] if v else []) + ([f"(commit {c})"] if c else []))


if __name__ == "__main__":
    if sys.argv[1:] == ["--write"]:
        v = write()
        print(v if v else "no version written", file=sys.stdout if v else sys.stderr)
        sys.exit(0 if v else 1)
    print(read() or "unknown")
