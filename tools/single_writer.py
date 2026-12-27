#!/usr/bin/env python3
"""tools/single_writer.py: a file one step writes is not edited by hand in a pull request.

Some files are generated from a source (tests/tool_text.snapshot/ from the tool texts, docs/item-model.md and three more pages from the parts in docs/<name>/, stackshot.example.toml from the fragments in stackshot.example.toml.d/). Two PRs that change the source both rewrite the generated file and
conflict on it, and a hand edit of it drifts from the source. `.github/single-writer-files` lists such files, one path per line (blank lines and lines starting
with `#` are ignored). A file is listed only when GENERATORS below knows the command that tells whether it is what its generator writes.
A line that ends in `/` is a folder one generator writes: every file under it is listed by it.

    python3 tools/single_writer.py --base SHA --head SHA [--repo DIR] [--list FILE]

For the change from the fork point of --base and --head to --head, in the checkout of --repo (the checkout is the tree the PR lands as, which is what CI has):
    - a listed file added or modified passes when its generator's check passes (the file is what the generator writes), and fails otherwise: a hand edit;
    - a listed file deleted, or renamed away, fails (the generator is its only writer, and a PR does not remove the file); a file under a listed folder may go when the folder's check passes (the generator removes it);
    - a listed file the PR does not touch is not looked at, and neither is any unlisted file.
Exit 0 passes, 1 fails (the output names the file and the command that refreshes it), 2 cannot judge or is misconfigured: a listed path with no generator, an
unreadable repository, a generator check that could not run (it timed out, was killed, or exited with a code other than 0 and 1), or a crash here. A file found
wrong beside one that could not be judged exits 1. CI fails on any code but 0; the pre-push hook stops a push on 1 only. A repository with no list file, or an empty
list, passes."""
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

    def verify(path: str) -> bool | None:
        cmd, _ = GENERATORS[path]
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
        print(f"single_writer: ok ({len(listed)} file(s) listed; none edited by hand).")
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
