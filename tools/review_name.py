"""review_name.py: the name `review` belongs to one commit status, posted from outside this repository. No workflow may take it.

A branch rule can require a status by that name. A job of that name would report a check of the same name, and a step that posts
it would answer for the review itself. This refuses, in a checkout:

  - a workflow job whose id or `name` is `review` (any case);
  - a workflow file that cannot be read as YAML (its job names are unknown);
  - a file that calls the commit status or check run API and names `review` as the context or the check name. Tracked files are
    read, except tests/, docs/ and Markdown.

It guards against an accident, not against a name put together at run time.

    python3 tools/review_name.py [--repo DIR]     -> exit 0 clean, 1 refused, 2 cannot check      (needs PyYAML)
"""
from __future__ import annotations

import argparse
import re
import subprocess
import sys
from pathlib import Path

import yaml

NAME = "review"
API = re.compile(r"/statuses\b|createCommitStatus|/check-runs\b|checks\.create\b|StatusCheck|createCheckRun")
POSTS = re.compile(r"""\b(?:context|name)\\?["']?\s*[:=]\s*\\?["']?""" + NAME + r"""(?![\w./-])""", re.IGNORECASE)
SKIP = ("tests/", "docs/")


def jobs_named(path: str, text: str) -> list[str]:
    try:
        doc = yaml.safe_load(text)
    except yaml.YAMLError as e:
        return [f"{path}: not readable as YAML, so its job names are unknown ({type(e).__name__})"]
    jobs = doc.get("jobs") if isinstance(doc, dict) else None
    out = []
    for key, job in (jobs.items() if isinstance(jobs, dict) else ()):
        name = job.get("name") if isinstance(job, dict) else None
        if NAME in (str(key).strip().lower(), str(name).strip().lower()):
            out.append(f"{path}: job `{key}` is named `{NAME}`; give it another id and name")
    return out


def problems(repo: Path) -> list[str]:
    listed = subprocess.run(["git", "-C", str(repo), "ls-files", "-z"], capture_output=True, check=True).stdout
    out = []
    for path in filter(None, listed.decode("utf-8", "surrogateescape").split("\0")):
        if path.startswith(SKIP) or path.endswith(".md"):
            continue
        file = repo / path
        if not file.is_file():
            continue
        text = file.read_bytes().decode("utf-8", "replace")
        if path.startswith(".github/workflows/") and path.endswith((".yml", ".yaml")):
            out += jobs_named(path, text)
        if API.search(text) and POSTS.search(text):
            out.append(f"{path}: posts a status or check named `{NAME}`; only the reviewer's tool outside this repository may")
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Refuse a workflow job named `review` and a step that posts that status.")
    ap.add_argument("--repo", default=".")
    args = ap.parse_args(argv)
    try:
        found = problems(Path(args.repo))
    except (OSError, subprocess.CalledProcessError) as e:
        print(f"review_name: cannot check: {e}", file=sys.stderr)
        return 2
    for line in found:
        print(f"review_name: {line}", file=sys.stderr)
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main())
