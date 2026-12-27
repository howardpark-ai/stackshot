#!/usr/bin/env python3
"""tools/type_ratchet.py: CI fails on a new pyright error in stackshot/model. The errors already there stay until someone fixes them.

The settings are `[tool.pyright]` in pyproject.toml and the version is the one uv.lock pins. As in tools/lint_ratchet.py, whose base and counting it uses, no
baseline is stored: pyright runs on the tree and on the base commit, both under the tree's pyproject.toml, and the errors are counted per file and rule.

    uv run --locked --only-group tests python tools/type_ratchet.py check [--base REF]

`check` fails when a file of stackshot/model has more errors of a rule than the base commit has, and lists every error of that rule in that file. An error that
code outside stackshot/model causes in it (a changed signature) counts too. Exit 0 passes, 1 fails, anything else could not judge."""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

import lint_ratchet

CHECKED = "stackshot/model"


def findings(root: Path) -> list[dict]:
    r = subprocess.run([sys.executable, "-m", "pyright", "--pythonpath", sys.executable, "--outputjson", CHECKED], cwd=root, capture_output=True, text=True, timeout=600)
    try:
        report = json.loads(r.stdout) if r.returncode in (0, 1) else None
    except ValueError:
        report = None
    if not report or not report["summary"]["filesAnalyzed"]:      # no file read is no pass: a moved folder or an exclude must not turn the check off
        sys.stderr.write(f"type ratchet: pyright could not judge {CHECKED} ({r.returncode}): {(r.stderr or r.stdout).strip()[-2000:]}\n")
        sys.exit(2)
    return [{"file": Path(d["file"]).resolve().relative_to(root).as_posix(), "code": d.get("rule") or "syntax-error",
             "line": d["range"]["start"]["line"] + 1, "message": " ".join(d["message"].split())} for d in report["generalDiagnostics"] if d["severity"] == "error"]


def main() -> int:
    ap = argparse.ArgumentParser(description=f"fail on a pyright error in {CHECKED} the base commit does not have")
    ap.add_argument("command", choices=["check"])
    ap.add_argument("--base", default="origin/main", help="compare with the merge base of this commit and HEAD")
    ap.add_argument("--root", type=Path, default=lint_ratchet.ROOT)
    args = ap.parse_args()
    return lint_ratchet.check(args.root.resolve(), args.base, find=findings, name="type ratchet")


if __name__ == "__main__":
    sys.exit(main())
