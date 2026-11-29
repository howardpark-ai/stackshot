#!/usr/bin/env python3
"""tools/title_check.py: say whether a pull request title is a Conventional Commits title and what it would mean for a release
(CONTRIBUTING.md, "Commit and PR text"). Advisory: the exit status never depends on the title. Stdlib only.

    python3 tools/title_check.py --title "feat(ui)!: drop the old card"        one line on stdout, exit 0
    python3 tools/title_check.py --title "$PR_TITLE" --github                 the same as a workflow warning, and nothing for a good title
    python3 tools/title_check.py --from-env                                   the title is read from PR_TITLE

Exit 0 always, exit 2 only for wrong usage. A title is Conventional when it is `type(scope)!: subject` (scope and `!` optional) with
`type` one of TYPES, lower case. A `!` marks a breaking change; a `BREAKING CHANGE:` line in the PR body does too, but only the title
is read here. What a title means for the next release, while the version is 0.x (SemVer 2.0): a breaking change bumps the minor,
anything else that reaches the code bumps the patch, and a quiet type (docs, test, chore, ci, style) makes no release by itself. A
title with no prefix cannot be shown to be quiet, so it counts as a patch. The output never repeats the title: a title is text a
stranger wrote, and a workflow command line must not carry it."""
import argparse, os, re, sys

RELEASABLE = ("feat", "fix", "perf", "refactor", "build", "revert")
QUIET = ("docs", "test", "chore", "ci", "style")
TYPES = RELEASABLE + QUIET
PATTERN = re.compile(r"(" + "|".join(TYPES) + r")(\([a-z0-9._/-]+\))?(!)?: \S")


def classify(title):
    """(kind, breaking): kind is 'releasable', 'quiet' or 'untyped'; breaking is True only for a Conventional title with `!`"""
    m = PATTERN.match(title or "")
    if not m:
        return "untyped", False
    return ("releasable" if m.group(1) in RELEASABLE else "quiet"), m.group(3) is not None


def bump(kind, breaking):
    """what the title adds to a 0.x version: 'minor', 'patch' or 'none'"""
    if breaking:
        return "minor"
    return "none" if kind == "quiet" else "patch"


def describe(title):
    """(level, text): level is 'ok' for a Conventional title and 'warn' for any other"""
    kind, breaking = classify(title)
    b = bump(kind, breaking)
    if kind == "untyped":
        return "warn", (f"no Conventional prefix, expected `type(scope): subject` with type one of {'|'.join(TYPES)} "
                        f"(lower case; add ! for a breaking change); counts as a {b} release while the version is 0.x")
    return "ok", f"{PATTERN.match(title).group(1)} ({kind}){', breaking' if breaking else ''}: bumps {b} while the version is 0.x"


def main(argv=None):
    ap = argparse.ArgumentParser(prog="tools/title_check.py", description=__doc__.split("\n")[0])
    src = ap.add_mutually_exclusive_group(required=True)
    src.add_argument("--title", help="the PR title")
    src.add_argument("--from-env", action="store_true", help="read the title from the environment variable PR_TITLE")
    ap.add_argument("--github", action="store_true", help="print a workflow annotation (::warning or ::notice) instead of a plain line")
    a = ap.parse_args(argv)
    title = os.environ.get("PR_TITLE", "") if a.from_env else a.title
    level, text = describe(title)
    if a.github:
        if level == "warn":    # a Conventional title leaves no annotation at all
            print(f"::warning title=PR title::{text}")
    else:
        print(f"{level} title: {text}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
