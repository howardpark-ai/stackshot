"""review_name.py: the name `review` belongs to one commit status, posted from outside this repository. No workflow may take it.

A branch rule can require a status by that name. A job of that name would report a check of the same name, and a step that posts
it would answer for the review itself. This refuses, in a checkout:

  - a workflow job whose id or `name` is `review` (any case), a `name` that quotes it inside an expression, and a `name` that a
    listed matrix value turns into it;
  - a workflow or action file that cannot be read as YAML (its names are unknown);
  - a step that hands an action `context: review`, or `name: review` when the action is a status or check one;
  - a file that calls the commit status API and sets a `context` (or `..._CONTEXT`) to `review`, directly or through a variable
    that file gives the word, or calls the check run API and names a run `review`. Tracked files are read, except docs/,
    Markdown and this file.

It guards against an accident. Not caught: a name built from pieces or read at run time (`format` of parts, a `fromJSON` matrix,
an input or repository variable, a variable filled in another file), a check run name held in a variable, an action that takes
the name under another input, and anything a reusable workflow or action of another repository does.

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
END = r"(?![\w./-])"
QUOTE = r"""\\?["'`]?"""
STATUS_API = re.compile(r"/statuses\b|createCommitStatus|create_status\b|StatusCheck")
CHECK_API = re.compile(r"/check-runs\b|checks\.create\b|createCheckRun|create_check_run\b")
CONTEXT = re.compile(r"""context\\?["']?\s*[:=]\s*""" + QUOTE + NAME + END, re.IGNORECASE)
HELD = re.compile(r"""(?<![\w$.-])([A-Za-z_]\w*)\s*[:=]\s*["'`]?(?i:""" + NAME + r")" + END)   # a variable given the word
CHECK_NAME = re.compile(
    r"(?:(?:-[fF]|--(?:raw-)?field)[\s=]*" + QUOTE + "name="            # gh api -f name=...
    r"""|\\?["']name\\?["']\s*:\s*"""                                   # a JSON body or a dict
    r"|(?:checks\.create|createCheckRun)\w*\s*\(\s*\{[^}]*?\bname\s*:\s*"    # github-script
    r"|create_check_run\s*\([^)]*?\bname\s*=\s*)"                            # PyGithub
    + QUOTE + NAME + END, re.IGNORECASE)
CONTINUED = re.compile(r"\\\r?\n[ \t]*")
STATUS_ACTION = re.compile(r"status|check(?!out)", re.IGNORECASE)
SKIP = ("docs/",)


def is_name(value: object) -> bool:
    return str(value).strip().lower() == NAME


def job_takes_it(key: object, job: object) -> bool:
    name = job.get("name") if isinstance(job, dict) else None
    if is_name(key) or is_name(name):
        return True
    if not isinstance(name, str) or "${{" not in name:
        return False
    if re.search(r"\$\{\{[^}]*?'" + NAME + "'", name, re.IGNORECASE) or re.search(r"\$\{\{.*\('[^)]*'" + NAME + "'", name, re.IGNORECASE):
        return True
    strategy = job.get("strategy")
    matrix = strategy.get("matrix") if isinstance(strategy, dict) else None
    if not isinstance(matrix, dict):
        return False
    include = matrix.get("include")
    names = [name]
    for field in re.findall(r"\$\{\{\s*matrix\.([\w-]+)\s*\}\}", name):
        values = list(matrix[field]) if isinstance(matrix.get(field), list) else []
        values += [row[field] for row in (include if isinstance(include, list) else []) if isinstance(row, dict) and field in row]
        hole = re.compile(r"\$\{\{\s*matrix\." + re.escape(field) + r"\s*\}\}")
        names = [str(v).join(hole.split(n)) for n in names for v in values[:50]][:500] or names
    return any(is_name(n) for n in names)


def step_takes_it(step: object) -> bool:
    if not isinstance(step, dict) or not isinstance(step.get("uses"), str) or not isinstance(step.get("with"), dict):
        return False
    given = step["with"]
    action = step["uses"].split("@")[0]
    return is_name(given.get("context")) or bool(STATUS_ACTION.search(action)) and is_name(given.get("name"))


def parsed(path: str, text: str) -> list[str]:
    """The job names of a workflow and the action inputs of a workflow's or a composite action's steps."""
    try:
        doc = yaml.safe_load(text)
    except yaml.YAMLError as e:
        return [f"{path}: not readable as YAML, so its names are unknown ({type(e).__name__})"]
    if not isinstance(doc, dict):
        return []
    jobs = doc.get("jobs") if isinstance(doc.get("jobs"), dict) else {}
    out = [f"{path}: job `{key}` is named `{NAME}`; give it another id and name" for key, job in jobs.items() if job_takes_it(key, job)]
    for body in [*jobs.values(), doc.get("runs")]:
        steps = body.get("steps") if isinstance(body, dict) else None
        if any(step_takes_it(s) for s in (steps if isinstance(steps, list) else [])):
            out.append(f"{path}: a step hands an action the status or check name `{NAME}`")
    return out


def posts_it(text: str) -> bool:
    text = CONTINUED.sub("", text)
    if CHECK_API.search(text) and CHECK_NAME.search(text):
        return True
    if not STATUS_API.search(text):
        return False
    return bool(CONTEXT.search(text)) or any(
        re.search(r"""context\\?["']?\s*[:=]\s*\\?["']?(?:\$(?:\{\{?\s*(?:env\.)?)?)?""" + re.escape(held) + r"(?!\w)", text, re.IGNORECASE)
        for held in set(HELD.findall(text)))


def problems(repo: Path) -> list[str]:
    listed = subprocess.run(["git", "-C", str(repo), "ls-files", "-z"], capture_output=True, check=True).stdout
    own = Path(__file__).resolve()
    out = []
    for path in filter(None, listed.decode("utf-8", "surrogateescape").split("\0")):
        file = repo / path
        if path.startswith(SKIP) or path.endswith(".md") or not file.is_file() or file.resolve() == own:
            continue
        text = file.read_bytes().decode("utf-8", "replace")
        if path.startswith((".github/workflows/", ".github/actions/")) and path.endswith((".yml", ".yaml")):
            out += parsed(path, text)
        if posts_it(text):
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
