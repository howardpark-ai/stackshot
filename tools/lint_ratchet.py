#!/usr/bin/env python3
"""tools/lint_ratchet.py: CI fails on a new ruff finding. The findings already there stay until someone fixes them.

The rules are `[tool.ruff]` in pyproject.toml. No baseline is stored: ruff runs on the tree and on the base commit, both under the tree's pyproject.toml, and the
findings are counted per file and rule (a count, not a line number, so an edit elsewhere in the file changes nothing). A rule newly added to `select` therefore
counts what the base already had. A file git sees as renamed keeps the count it had under its old name.

    uv run --locked --only-group tests python tools/lint_ratchet.py check [--base REF]

`check` fails when a file has more findings of a rule than the base commit has, and lists every finding of that rule in that file (which of them is new is not
known from a count). The base commit is the merge base of REF (default origin/main) and HEAD. CI's step "no new lint finding" picks REF by the run: a pull request, HEAD^1 (the base
tip of its merge commit); a merge-queue entry, the queue's base commit; a push to main, the tip main had before the push (every commit of the push counts); a push
to a queue/** branch and a manual run, origin's main. A manual run on main therefore compares main with itself and can find nothing new. Code moved from one file
into another counts as new there. Exit 0 passes, 1 fails, anything else could not judge."""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
import tarfile
import tempfile
import tomllib
from collections import Counter
from fnmatch import fnmatch
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LINTED = (".py", ".pyi", ".ipynb", "pyproject.toml", "ruff.toml")   # what ruff reads of the base commit


def run(root: Path, *cmd: str) -> str:
    r = subprocess.run(cmd, cwd=root, capture_output=True, text=True, timeout=300)
    if r.returncode != 0:
        sys.stderr.write(f"lint ratchet: {' '.join(cmd[:4])} failed ({r.returncode}): {r.stderr.strip()}\n")
        sys.exit(2)
    return r.stdout


def findings(root: Path) -> list[dict]:
    out = run(root, sys.executable, "-m", "ruff", "check", "--no-cache", "--exit-zero", "--output-format", "json", ".")
    return [{"file": Path(f["filename"]).relative_to(root).as_posix(), "code": f["code"] or "syntax-error",
             "line": f["location"]["row"], "message": f["message"]} for f in json.loads(out)]


def counts(found: list[dict]) -> Counter:
    return Counter((f["file"], f["code"]) for f in found)


def renames(root: Path, base: str) -> dict[str, str]:
    """old path -> new path of the files git sees as renamed since `base`."""
    fields = iter(run(root, "git", "diff", "--name-status", "-z", "-M", base).split("\0"))
    moved = {}
    for status in fields:
        if status.startswith(("R", "C")):
            old, new = next(fields), next(fields)
            if status.startswith("R"):
                moved[old] = new
        elif status:
            next(fields)
    return moved


def base_counts(root: Path, base: str, find=findings) -> Counter:
    """the counts of the base commit's files under the tree's pyproject.toml, renamed files under their new names."""
    extra = tomllib.loads((root / "pyproject.toml").read_text(encoding="utf-8")).get("tool", {}).get("ruff", {}).get("extend-include", [])
    paths = [p for p in run(root, "git", "ls-tree", "-r", "-z", "--name-only", base).split("\0") if p.endswith(LINTED) or any(fnmatch(p, g) for g in extra)]
    with tempfile.TemporaryDirectory(prefix="lint-base-") as tmp:
        tree, tar = Path(tmp).resolve() / "tree", Path(tmp) / "base.tar"
        tree.mkdir()
        if paths:
            run(root, "git", "--literal-pathspecs", "archive", "-o", str(tar), base, "--", *paths)
            with tarfile.open(tar) as t:
                t.extractall(tree, filter="data")
        (tree / "pyproject.toml").write_bytes((root / "pyproject.toml").read_bytes())
        before = counts(find(tree))
    moved = renames(root, base)
    return Counter({(moved.get(file, file), code): n for (file, code), n in before.items()})


def check(root: Path, ref: str, find=findings, name: str = "lint ratchet") -> int:
    """the ratchet over what `find` reports of a tree; tools/type_ratchet.py passes its own."""
    base = run(root, "git", "merge-base", ref, "HEAD").strip()
    before = base_counts(root, base, find)
    found = find(root)
    now = counts(found)
    over = sorted(key for key, n in now.items() if n > before[key])
    for key in over:
        for f in found:
            if (f["file"], f["code"]) == key:
                print(f"{f['file']}:{f['line']}: {f['code']} {f['message']}")
        print(f"  {key[0]}: {key[1]} {before[key]} on the base, {now[key]} here")
    if over:
        print(f"{name}: {len(over)} file/rule pair(s) have more findings than {base[:12]}. Fix the new finding.")
        return 1
    print(f"{name}: no new finding ({sum(now.values())} here, {sum(before.values())} on {base[:12]})")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description="fail on a ruff finding the base commit does not have")
    ap.add_argument("command", choices=["check"])
    ap.add_argument("--base", default="origin/main", help="compare with the merge base of this commit and HEAD")
    ap.add_argument("--root", type=Path, default=ROOT)
    args = ap.parse_args()
    return check(args.root.resolve(), args.base)


if __name__ == "__main__":
    sys.exit(main())
