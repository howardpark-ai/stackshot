"""tests/_tracked.py: the files of the repository, for a suite that reads the whole checkout. A walk of the folder also reads what a tool left in it (a .venv, a cache, a
worktree), and none of that is the repository's."""
import os, subprocess

TOOL_MADE = {".git", ".venv", "__pycache__", "node_modules", ".suitemap", ".pytest_cache", ".ruff_cache", ".mypy_cache"}

def files(root):
    """The files of the repository at `root` that are on disk, as sorted paths relative to it with `/` separators. With a `.git` in `root` they are the tracked ones (`git ls-files`,
    run without the GIT_* variables that would point it elsewhere). Without one (a copy of the tree) they are every file of a walk, untracked ones included, except what tools make:
    .git, .venv, __pycache__, node_modules, .suitemap, .pytest_cache, .ruff_cache, .mypy_cache and .claude/worktrees. A git that fails, or an empty result, raises, never an empty
    list that would pass."""
    if os.path.exists(os.path.join(root, ".git")):
        env = {k: v for k, v in os.environ.items() if k not in ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_COMMON_DIR")}
        out = subprocess.run(["git", "ls-files", "-z"], cwd=root, env=env, capture_output=True, check=True).stdout
        names = [os.fsdecode(b) for b in out.split(b"\0") if b]
    else:
        names = []
        for top, dirs, found in os.walk(root):
            rel = os.path.relpath(top, root).replace(os.sep, "/")
            pre = "" if rel == "." else rel + "/"
            dirs[:] = [d for d in dirs if d not in TOOL_MADE and pre + d != ".claude/worktrees"]
            names += [pre + f for f in found if f not in TOOL_MADE]
    names = sorted(n for n in names if os.path.isfile(os.path.join(root, n)))
    if not names:
        raise RuntimeError(f"no files of the repository found under {root}")
    # the suite map (tests/suitemap.py) learns from a suite's folder opens which suites read a folder, and so still picks them when a file is added there
    for d in {""} | {os.path.dirname(n) for n in names}:
        os.listdir(os.path.join(root, d))
    return names
