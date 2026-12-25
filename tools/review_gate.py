#!/usr/bin/env python3
"""tools/review_gate.py: a change to the code that decides who reads a member's data is released only with a recorded second review.

    python3 tools/review_gate.py PR HEAD OWNER/REPO        in the checkout that is released

The sensitive paths are `.github/second-review-paths` as origin/main has it. When the diff `origin/main...HEAD` changes one of them, the newest `verify:` comment on the
pull request by an allowed author must be a PASS for that diff:

    verify: PASS patch-id=<40 hex> head=<40 hex>           (or PASS+NOTES)

`patch-id` is `git diff --full-index origin/main...<head> | git patch-id --verbatim`. The verdict stands for HEAD when HEAD's patch id is the verdict's, or when HEAD reaches the
verdict's head through clean merges of main alone. A comment by the pull request's own author does not count, unless that author is the shared bot account: builders and
verifiers that are sessions post through that one account, so what this can require of them is that a verdict is recorded, not who wrote it.

Exit 0: no sensitive path, or a standing PASS. Exit 1: refused, with the reason on stdout. Whatever cannot be read is refused. release.sh runs it before it puts a pull
request into the merge queue, so it holds for a release by hand and for one a job starts. A merge made on GitHub itself does not pass through it. Standard library only."""
from __future__ import annotations

import fnmatch
import json
import os
import re
import subprocess
import sys
import time

LIST = ".github/second-review-paths"
BOT = ("Bot", 352082364)                                  # an author by account type and numeric id: a login string can be taken by another account
ALLOWED = frozenset({BOT, ("User", 73726398)})
VERDICT_RE = re.compile(r"verify: PASS(?:\+NOTES)? patch-id=([0-9a-f]{40}) head=([0-9a-f]{40})")
QUERY = """query($owner: String!, $name: String!, $number: Int!) {
  repository(owner: $owner, name: $name) {
    pullRequest(number: $number) {
      author { __typename ... on Bot { databaseId } ... on User { databaseId } }
      comments(last: 100) { nodes { databaseId createdAt body author { __typename ... on Bot { databaseId } ... on User { databaseId } } } }
    }
  }
}"""


class Refused(Exception):
    pass


def run(cmd: list[str], stdin: bytes | None = None, env: dict[str, str] | None = None) -> bytes:
    try:
        r = subprocess.run(cmd, input=stdin, capture_output=True, timeout=180, env=env)
    except (OSError, subprocess.TimeoutExpired) as e:
        raise Refused(f"{cmd[0]} could not be run ({e.__class__.__name__})") from None
    if r.returncode != 0:
        said = " ".join(r.stderr.decode("utf-8", "replace").split())[:200]
        raise Refused(f"`{' '.join(cmd[:4])}` exited {r.returncode}: {said}")
    return r.stdout


def git(*args: str, stdin: bytes | None = None) -> bytes:
    """git with no settings of the user or the machine: a patch id must be the same wherever it is computed."""
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env.update(GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1", GIT_ATTR_NOSYSTEM="1")
    return run(["git", "-c", "core.attributesFile=" + os.devnull, *args], stdin, env)


def diff(head: str, *extra: str) -> bytes:
    return git("diff", "--no-ext-diff", "--no-textconv", "--no-color", "--full-index", *extra, f"refs/remotes/origin/main...{head}", "--")


def have(commit: str) -> bool:
    try:
        git("cat-file", "-e", commit + "^{commit}")
    except Refused:
        return False
    return True


def fetch(pr: int) -> None:
    """main and the pull request's head, three tries as release.sh `fetch_retry`: another run's fetch in this checkout can race the ref update ("incorrect old value provided")."""
    for left in (2, 1, 0):
        try:
            git("fetch", "--quiet", "--no-tags", "origin", "+refs/heads/main:refs/remotes/origin/main", f"refs/pull/{pr}/head")
            return
        except Refused:
            if not left:
                raise
            time.sleep(2)


def patch_id(head: str) -> str:
    ids = [line.split()[0] for line in git("patch-id", "--verbatim", stdin=diff(head)).decode().split("\n") if line.strip()]
    return ids[0] if len(ids) == 1 else ""


def only_clean_merges_of_main(old: str, head: str) -> bool:
    """Whether `head` reaches `old` by first parents through clean merges of main alone."""
    try:
        while True:
            parents = git("rev-list", "--parents", "--max-count=1", head, "--").decode().split()[1:]
            if len(parents) != 2:
                return False
            ours, theirs = parents
            git("merge-base", "--is-ancestor", theirs, "refs/remotes/origin/main")
            if git("merge-tree", "--write-tree", ours, theirs).split()[0] != git("rev-parse", "--verify", head + "^{tree}").strip():
                return False
            if ours == old:
                return True
            head = ours
    except Refused:
        return False


def listed(path: str, entries: list[str]) -> bool:
    return any(path.startswith(e) if e.endswith("/") else path == e or fnmatch.fnmatchcase(path, e) for e in entries)


def sensitive(head: str) -> list[str]:
    text = git("show", f"refs/remotes/origin/main:{LIST}").decode("utf-8", "replace")
    entries = [e for e in (line.split("#", 1)[0].strip() for line in text.split("\n")) if e]
    if not entries:
        raise Refused(f"{LIST} in origin/main names no path")
    names = diff(head, "--name-only", "--no-renames", "-z").decode("utf-8", "replace").split("\0")
    return [n for n in names if n and listed(n, entries)]


def who(node: dict | None) -> tuple[str, int | None]:
    node = node or {}
    return node.get("__typename"), node.get("databaseId")


def newest_verdict(pr: int, repo: str) -> tuple[str, str]:
    """(patch id, head) of the newest `verify:` comment that counts, when it is a PASS; Refused with why otherwise."""
    owner, _, name = repo.partition("/")
    raw = run(["gh", "api", "graphql", "-f", f"query={QUERY}", "-f", f"owner={owner}", "-f", f"name={name}", "-F", f"number={pr}"])
    try:
        node = json.loads(raw)["data"]["repository"]["pullRequest"]
        author, comments = who(node["author"]), node["comments"]["nodes"]
        said = []
        for c in comments:
            by = who(c.get("author"))
            first = (c.get("body") or "").split("\n", 1)[0].rstrip("\r")
            if by in ALLOWED and (by != author or by == BOT) and first.startswith("verify: "):
                said.append((c["createdAt"], c.get("databaseId") or 0, first))
    except (ValueError, KeyError, TypeError, AttributeError):
        raise Refused("the pull request's comments could not be read") from None
    if not said:
        raise Refused("no verify comment by an allowed verifier is on the pull request")
    first = max(said)[2]
    m = VERDICT_RE.fullmatch(first)
    if not m:
        raise Refused("the newest verify comment is a FAIL" if first.startswith("verify: FAIL") else "the newest verify comment is not in the exact PASS form")
    return m.group(1), m.group(2)


def judge(pr: int, head: str, repo: str) -> str:
    """The line that says why the pull request may be released; Refused when it may not."""
    fetch(pr)
    git("cat-file", "-e", head + "^{commit}")
    touched = sensitive(head)
    if not touched:
        return "no sensitive path is changed"
    what = f"it changes {len(touched)} sensitive path(s) ({', '.join(touched[:3])}{', ...' if len(touched) > 3 else ''})"
    try:
        passed, at = newest_verdict(pr, repo)
        now = patch_id(head)
        if now != passed and not (have(at) and patch_id(at) == passed and only_clean_merges_of_main(at, head)):
            raise Refused(f"the newest PASS is for another diff (patch-id {passed[:12]}, this head's is {now[:12]})")
    except Refused as e:
        raise Refused(f"{what} and {e}: a verifier other than the builder records `verify: PASS patch-id=<40 hex> head=<40 hex>` for this head") from None
    return f"{what}; a verifier's PASS stands for this head"


def main(argv: list[str]) -> int:
    if len(argv) != 3 or not argv[0].isdigit() or not re.fullmatch(r"[0-9a-f]{40}", argv[1]) or "/" not in argv[2]:
        print("usage: review_gate.py PR HEAD OWNER/REPO")
        return 2
    try:
        print(f"second review: PR #{argv[0]}: {judge(int(argv[0]), argv[1], argv[2])}")
    except Refused as e:
        print(f"PR #{argv[0]} is not released: {e}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
