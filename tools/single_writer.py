#!/usr/bin/env python3
"""tools/single_writer.py: a file one step writes is not edited by hand in a pull request.

    python3 tools/single_writer.py --base SHA --head SHA [--repo DIR] [--list FILE] [--static]

`.github/single-writer-files` lists the generated files.
--static (the pre-push hook and tools/prepush): run no generator check, each being a script of the tree judged; CI judges the edits.

Full notes: docs/tool-notes.md, "tools/single_writer.py".

Exit 0: passes. 1: fails (the output names the file and the command that refreshes it). 2: cannot judge or is misconfigured.
"""
from __future__ import annotations

import argparse
import subprocess
import sys
import traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LIST_REL = ".github/single-writer-files"
SNAPSHOT = "tests/tool_text.snapshot/"
EXAMPLE_TOML = "stackshot.example.toml"   # TARGET in tools/example_toml_parts.py (a scenario checks they agree)
DOCS_SPLIT = ("board-ui", "front-door", "item-model", "stall-and-ladder")   # SPLIT in tools/docs_parts.py (a scenario checks they agree)
# path -> (the command whose exit 0 says the file is what its generator writes, the command that writes it). Run in the repository's root.
GENERATORS: dict[str, tuple[list[str], str]] = {
    SNAPSHOT: (["python3", "tools/tool_text.py", "check"], "python3 tools/tool_text.py update"),
    # the docs written in parts (docs/<name>/NN-<slug>.md): the page at the old path is the parts joined
    **{f"docs/{n}.md": (["python3", "tools/docs_parts.py", "--check", n], "python3 tools/docs_parts.py") for n in DOCS_SPLIT},
    # the example config written in fragments (stackshot.example.toml.d/NNN-<table>.toml): the file at the old path is the fragments joined
    EXAMPLE_TOML: (["python3", "tools/example_toml_parts.py", "--check"], "python3 tools/example_toml_parts.py"),
}


def read_list(text: str) -> list[str]:
    return [ln.strip() for ln in text.splitlines() if ln.strip() and not ln.strip().startswith("#")]


def git(repo: Path, *args: str) -> str:
    r = subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, timeout=120)
    if r.returncode != 0:
        print(f"single_writer: git {args[0]} failed: {(r.stderr or r.stdout).strip()[:300]}", file=sys.stderr)
        raise SystemExit(2)    # could not judge: not a refusal
    return r.stdout


def changes(repo: Path, base: str, head: str) -> list[tuple[str, str, str]]:
    """(status letter, old path, new path) for each change from the fork point of base and head to head, renames found."""
    fork = git(repo, "merge-base", base, head).strip() or base
    tok = git(repo, "diff", "--name-status", "-M", "-z", fork, head).split("\0")
    out, i = [], 0
    while i < len(tok) and tok[i]:
        st = tok[i][0]
        if st in "RC":
            out.append((st, tok[i + 1], tok[i + 2])); i += 3
        else:
            out.append((st, tok[i + 1], tok[i + 1])); i += 2
    return out


def listed_as(path: str, listed: list[str]) -> str | None:
    """The line of the list that covers `path`: the path itself, or a folder (a line ending in `/`) above it."""
    return next((e for e in listed if path == e or (e.endswith("/") and path.startswith(e))), None)


def judge(entries: list[tuple[str, str, str]], listed: list[str], verify) -> list[str]:
    """The failures: one line each. verify(line of the list) is False when what it names is not what its generator writes; True, or None (could not tell), adds none."""
    bad: list[str] = []
    verdicts: dict[str, bool | None] = {}

    def wrong(entry: str) -> bool:
        if entry not in verdicts:
            verdicts[entry] = verify(entry)
        return verdicts[entry] is False

    for st, old, new in entries:
        gone = listed_as(old, listed)
        if gone and (st == "D" or (st == "R" and new != old)):
            what = "deleted" if st == "D" else "renamed to " + new
            if not gone.endswith("/"):
                bad.append(f"{old}: {what}; its generator is its only writer and the file stays")
            elif wrong(gone):
                bad.append(f"{old}: {what}, and {gone} is not what its generator writes")
        here = listed_as(new, listed)
        if here and st != "D" and wrong(here):
            bad.append(f"{new}: edited, and it is not what its generator writes (a hand edit, or a source changed without regenerating it)")
    return bad


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="a file one step writes is not edited by hand (see this file's docstring)")
    ap.add_argument("--base", required=True)
    ap.add_argument("--head", required=True)
    ap.add_argument("--repo", type=Path, default=ROOT)
    ap.add_argument("--list", type=Path, help=f"the list (default {LIST_REL} in --repo)")
    ap.add_argument("--static", action="store_true", help="run no generator check: an edited generated file is not judged, only a deleted or renamed one. It keeps the branch's code "
                    "off a host only on a hook push, from a trusted checkout, of a commit that is not checked out; a host should not run "
                    "tools/prepush on a builder's branch at all")
    a = ap.parse_args(argv)
    lf = a.list or a.repo / LIST_REL
    listed = read_list(lf.read_text(encoding="utf-8")) if lf.is_file() else []
    unknown = [p for p in listed if p not in GENERATORS]
    if unknown:
        print(f"single_writer: {LIST_REL} lists a file no generator is known for (GENERATORS in tools/single_writer.py): " + ", ".join(unknown))
        print("A file without a generator cannot be single-writer: take it off the list, or add the generator first.")
        return 2
    if not listed:
        print("single_writer: no file is listed: nothing to check.")
        return 0

    unjudged: list[str] = []
    skipped: list[str] = []

    def verify(path: str) -> bool | None:
        cmd, _ = GENERATORS[path]
        if a.static:    # every generator check is a script of --repo, and may import its package
            skipped.append(path)
            return None
        try:
            r = subprocess.run(cmd, cwd=a.repo, capture_output=True, text=True, timeout=900)
        except (OSError, subprocess.SubprocessError) as e:
            unjudged.append(f"{path}: could not judge it: {e}")
            return None
        if r.returncode != 0:
            print(f"--- {' '.join(cmd)} (exit {r.returncode}) ---\n{(r.stdout + r.stderr).strip()[-1500:]}\n---")
        if r.returncode in (0, 1):
            return r.returncode == 0
        unjudged.append(f"{path}: could not judge it: `{' '.join(cmd)}` exited {r.returncode}")
        return None

    bad = judge(changes(a.repo, a.base, a.head), listed, verify)
    for u in unjudged:
        print(f"single_writer: {u}")
    if not bad:
        if unjudged:
            return 2
        said = "none edited by hand"
        if skipped:
            said = f"edits to {', '.join(skipped)} not judged here (a check runs the branch's code): CI's single-writer job does"
        print(f"single_writer: ok ({len(listed)} file(s) listed; {said}).")
        return 0
    print("single_writer: a file written by one step was changed by something else.\n")
    print("\n".join(f"  {b}" for b in bad))
    print("\nChange the source and run the generator, then commit what it wrote:")
    for p in listed:
        print(f"    {GENERATORS[p][1]}    # writes {p}")
    return 1


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception:    # a crash is no verdict; Python's own exit 1 would read as a refusal
        traceback.print_exc()
        sys.exit(2)
