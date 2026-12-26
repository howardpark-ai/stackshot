#!/usr/bin/env python3
"""tools/lint_ratchet.py: CI fails on a new ruff finding, and the findings already there can only go down.

The rules are `[tool.ruff]` in pyproject.toml. tools/lint_baseline.json records the findings already in the tree as a count per file and rule (a count, not a
line number, so an edit elsewhere in the file changes nothing).

    uv run --locked --only-group tests python tools/lint_ratchet.py check [--base REF]
    uv run --locked --only-group tests python tools/lint_ratchet.py update

`check` fails when a file has more findings of a rule than the baseline records, and lists every finding of that rule in that file (which of them is new is not
known from a count). With --base it also fails when the baseline records more of a rule, over all files, than REF's baseline does, so it cannot be grown by hand.
`update` rewrites the baseline from the tree: after a fix (the counts go down) or after code moved to another file (a rule's total is unchanged). It refuses to
raise a rule's total. A rule newly added to `select` is the one exception, for both: its existing findings are recorded then.
Exit 0 passes, 1 fails, anything else could not judge."""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
import tomllib
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BASELINE = "tools/lint_baseline.json"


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


def selected(root: Path) -> list[str]:
    return tomllib.loads((root / "pyproject.toml").read_text(encoding="utf-8"))["tool"]["ruff"]["lint"]["select"]


def totals(files: dict) -> Counter:
    total: Counter = Counter()
    for codes in files.values():
        total.update(codes)
    return total


def grown(old: dict, new: dict) -> list[str]:
    """the rules `new` records more of than `old`, leaving out the rules `new` selects and `old` did not."""
    added = tuple(set(new["select"]) - set(old["select"]))
    before = totals(old["findings"])
    return [f"{code}: {before[code]} -> {n}" for code, n in sorted(totals(new["findings"]).items()) if n > before[code] and not code.startswith(added)]


def snapshot(root: Path, found: list[dict]) -> dict:
    files: dict = {}
    for (file, code), n in sorted(Counter((f["file"], f["code"]) for f in found).items()):
        files.setdefault(file, {})[code] = n
    return {"select": selected(root), "findings": files}


def check(root: Path, base: str | None) -> int:
    recorded = json.loads((root / BASELINE).read_text(encoding="utf-8"))
    found = findings(root)
    now = snapshot(root, found)["findings"]
    over = {(file, code) for file, codes in now.items() for code, n in codes.items() if n > recorded["findings"].get(file, {}).get(code, 0)}
    for f in found:
        if (f["file"], f["code"]) in over:
            print(f"{f['file']}:{f['line']}: {f['code']} {f['message']}")
    failed = bool(over)
    if over:
        print(f"lint ratchet: {len(over)} file/rule pair(s) above {BASELINE}. Fix the new finding. If code only moved between files, run `tools/lint_ratchet.py update`.")
    if base:
        run(root, "git", "rev-parse", "--verify", f"{base}^{{commit}}")
        if run(root, "git", "ls-tree", "--name-only", base, "--", BASELINE).strip():   # the change that adds the baseline has none to compare with
            more = grown(json.loads(run(root, "git", "show", f"{base}:{BASELINE}")), recorded)
            if more:
                failed = True
                print(f"lint ratchet: {BASELINE} records more than {base} does ({', '.join(more)}). The baseline can only shrink.")
    if failed:
        return 1
    gone = sum((totals(recorded["findings"]) - totals(now)).values())
    print(f"lint ratchet: no new finding ({len(found)} recorded ones remain)")
    if gone:
        print(f"lint ratchet: {gone} recorded finding(s) are gone; `tools/lint_ratchet.py update` removes them from the baseline")
    return 0


def update(root: Path) -> int:
    new = snapshot(root, findings(root))
    path = root / BASELINE
    if path.exists():
        more = grown(json.loads(path.read_text(encoding="utf-8")), new)
        if more:
            print(f"lint ratchet: not written, the baseline can only shrink ({', '.join(more)}). Fix the new findings (`check` lists them).")
            return 1
    path.write_text(json.dumps(new, indent=1) + "\n", encoding="utf-8")
    print(f"lint ratchet: {BASELINE} records {sum(totals(new['findings']).values())} finding(s)")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description="fail on new ruff findings; the baseline only shrinks")
    ap.add_argument("command", choices=["check", "update"])
    ap.add_argument("--base", help="check: also refuse a baseline that records more than this commit's")
    ap.add_argument("--root", type=Path, default=ROOT)
    args = ap.parse_args()
    root = args.root.resolve()
    return check(root, args.base) if args.command == "check" else update(root)


if __name__ == "__main__":
    sys.exit(main())
