"""tests/_tracked.py: the files of the repository, for a suite that reads the whole checkout. A walk of the folder also reads what a tool left in it (a .venv, a cache, a
worktree), and none of that is the repository's."""
import os, subprocess


def files(root):
    """The tracked files under `root` that are on disk, as sorted paths relative to it with `/` separators. A git that fails raises, never an empty list that would pass."""
    out = subprocess.run(["git", "ls-files", "-z"], cwd=root, capture_output=True, check=True).stdout
    return sorted(n for n in (os.fsdecode(b) for b in out.split(b"\0") if b) if os.path.isfile(os.path.join(root, n)))
