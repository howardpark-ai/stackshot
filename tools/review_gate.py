#!/usr/bin/env python3
"""tools/review_gate.py: a change to the code that decides who reads a member's data is released only with a recorded second review.

    python3 tools/review_gate.py PR HEAD OWNER/REPO [--server] [--merged COMMIT] [--other]        in the checkout that is released

--server: ask the server's verdicts too; release.sh passes it where [release] review_verdicts is on. Without it the server is never asked.

Full notes: docs/tool-notes.md, "tools/review_gate.py".

Exit 0: may be released. 1: refused, with the reason on stdout; whatever cannot be read is refused. 3: refused, and somebody must be told (the server's verdicts gave no usable PASS).
"""
from __future__ import annotations

import fnmatch
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path
from typing import Iterator

LIST = ".github/second-review-paths"
MAIN = "refs/remotes/origin/main"
ENGINE = Path(__file__).resolve().parents[1]              # the verdicts command is run from here, never from the checkout being released
MERGES_MAX = 20                                           # how far back through merges of main a verdict is looked for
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


class Alarm(Refused):
    """Refused because the server's verdicts give no usable PASS: exit 3."""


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


def diff_spec(spec: str, *extra: str) -> bytes:
    return git("diff", "--no-ext-diff", "--no-textconv", "--no-color", "--full-index", *extra, spec, "--")


def diff(head: str, *extra: str, base: str = "refs/remotes/origin/main") -> bytes:
    return diff_spec(f"{base}...{head}", *extra)


def paths(spec: str) -> list[str]:
    return [n for n in diff_spec(spec, "--name-only", "--no-renames", "-z").decode("utf-8", "surrogateescape").split("\0") if n]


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


def patch_id(head: str, base: str = "refs/remotes/origin/main") -> str:
    return patch_id_of(f"{base}...{head}")


def patch_id_of(spec: str) -> str:
    ids = [line.split()[0] for line in git("patch-id", "--verbatim", stdin=diff_spec(spec)).decode().split("\n") if line.strip()]
    return ids[0] if len(ids) == 1 else ""


def merged_main_into(head: str, main: str = MAIN) -> str:
    """The first parent of `head` when `head` is a clean merge of `main` (a commit of it) into it, "" otherwise."""
    try:
        parents = git("rev-list", "--parents", "--max-count=1", head, "--").decode().split()[1:]
        if len(parents) != 2:
            return ""
        ours, theirs = parents
        git("merge-base", "--is-ancestor", theirs, main)
        clean = git("merge-tree", "--write-tree", ours, theirs).split()[0] == git("rev-parse", "--verify", head + "^{tree}").strip()
        return ours if clean else ""
    except Refused:
        return ""


def only_clean_merges_of_main(old: str, head: str) -> bool:
    """Whether `head` reaches `old` by first parents through clean merges of main alone."""
    while head := merged_main_into(head):
        if head == old:
            return True
    return False


def heads(head: str, main: str = MAIN) -> Iterator[str]:
    """`head`, then each commit it reaches by first parents through clean merges of main alone: where a verdict for it may sit."""
    for _ in range(MERGES_MAX):
        yield head
        head = merged_main_into(head, main)
        if not head:
            return


def listed(path: str, entries: list[str]) -> bool:
    return any(path.startswith(e) if e.endswith("/") else path == e or fnmatch.fnmatchcase(path, e) for e in entries)


def sensitive(names: list[str], at: str = MAIN, required: bool = True) -> list[str]:
    """The paths of `names` that the list in `at` names. Not `required`: a repository may have no list."""
    if not required and not git("ls-tree", "--name-only", at, "--", LIST).strip():
        return []
    text = git("show", f"{at}:{LIST}").decode("utf-8", "replace")
    entries = [e for e in (line.split("#", 1)[0].strip() for line in text.split("\n")) if e]
    if not entries:
        raise Refused(f"{LIST} in origin/main names no path")
    return [n for n in names if listed(n, entries)]


def asked(args: list[str]) -> tuple[int, bytes, str]:
    """(status, stdout, stderr) of `--answer args`, run as its own process from the engine, so a server module that is missing or broken is an answer not had. tools/deploy_timer.py puts its own way of asking here."""
    try:
        r = subprocess.run([sys.executable, str(ENGINE / "tools" / "review_gate.py"), "--answer", *args], cwd=ENGINE, capture_output=True, timeout=180)
    except (OSError, subprocess.TimeoutExpired) as e:
        raise Alarm(f"the server's verdicts could not be asked for ({e.__class__.__name__})") from None
    return r.returncode, r.stdout, r.stderr.decode("utf-8", "replace")


def verdicts(*args: str) -> dict:
    """What `--answer` says for `args`, checked to its form; Alarm when it cannot be had."""
    rc, out, err = asked(list(args))
    failed = Alarm(f"the server's verdicts could not be read (asking `{args[0]}` exited {rc}: {' '.join(err.split())[-200:]})")
    try:
        got = json.loads(out)
        if rc != 0 or type(got["on"]) is not bool:
            raise failed
        if args[0] != "on" and got["on"]:
            word, rows = got["verdict"], got["verdicts"]
            formed = isinstance(rows, list) and all(type(v["pr"]) is int and all(isinstance(v[k], str) and re.fullmatch(r"[0-9a-f]{40}", v[k]) for k in ("head", "base")) and v["result"] in ("PASS", "FAIL", "UNCLEAR") and v["run"] in (1, 2) for v in rows)
            if word not in ("", "PASS", "FAIL", "UNCLEAR") or not formed:
                raise failed
    except (ValueError, KeyError, TypeError):
        raise failed from None
    return got


def answer(args: list[str]) -> int:
    """`--answer [--here] on REPO | patch REPO PATCH_ID | head REPO PR HEAD`: one JSON line from the server's config and record, on this box or over ssh on the one [release] deploy_ssh names.
    `[review_verdicts] repos` is the only switch, and it is read where the server is. Whatever fails here exits non-zero."""
    here = args[:1] == ["--here"]
    args = args[1:] if here else args
    forms = {"on": (), "patch": (r"[0-9a-f]{40}",), "head": (r"[1-9][0-9]*", r"[0-9a-f]{40}")}
    verb, repo, *rest = args
    if not re.fullmatch(r"[A-Za-z0-9-]+/[A-Za-z0-9._-]+", repo) or len(rest) != len(forms[verb]) or not all(map(re.fullmatch, forms[verb], rest)):
        raise ValueError("not a question this answers")
    sys.path.insert(0, str(ENGINE))
    from stackshot.core import config  # noqa: PLC0415  (only this mode needs the engine's package)
    host = "" if here else config.release_deploy_ssh()
    if host:
        if not re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9._@:-]*", host):
            raise ValueError("[release] deploy_ssh is not an ssh host name")
        there = f"cd ~/stackshot && exec timeout -k 2 40 python3 tools/review_gate.py --answer --here {' '.join(args)}"
        return subprocess.run(["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=15", host, there], timeout=60).returncode
    repos = config.get("review_verdicts", "repos", default=[])
    if not isinstance(repos, list) or not all(isinstance(r, str) and "/" in r for r in repos):
        raise ValueError('[review_verdicts] repos is a list of "owner/name"')
    out = {"on": repo.lower() in [r.lower() for r in repos]}
    if verb != "on" and out["on"]:
        from stackshot.core import review_verdicts as record  # noqa: PLC0415  (needed only for a listed repository)
        if verb == "patch":
            out = record.lookup(repo, patch_id=rest[0], required=True)
        else:      # not `required`: a head with no verdict of its own may be covered by an older one
            out = record.lookup(repo, pr=int(rest[0]), head=rest[1])
    print(json.dumps(out))
    return 0


def switched_on(repo: str) -> bool:
    return verdicts("on", repo)["on"]


def recorded(repo: str, *args: str) -> dict:
    """The verdicts for a patch id or for a pull request's head; a FAIL or an UNCLEAR among them refuses."""
    got = verdicts(args[0], repo, *args[1:])
    if not got["on"]:
        raise Alarm("the switch was on and then off while the verdicts were read: run the release again")
    if got["verdict"] in ("FAIL", "UNCLEAR"):
        raise Refused(f"the server holds a {got['verdict']} for this diff: the board's owner may allow a rerun")
    return got


def unmoved(base: str, main: str, names: list[str]) -> bool:
    """Whether `base` is a commit of `main` since which `main` changed none of `names`."""
    try:
        git("merge-base", "--is-ancestor", base, main)
        git("--literal-pathspecs", "diff", "--quiet", "--no-ext-diff", "--no-textconv", "--no-renames", base, main, "--", *names)
    except Refused:
        return False
    return True


def server_pass(pr: int, head: str, repo: str, main: str, spec: str, needed: set[int]) -> None:
    """Alarm (or Refused, for a FAIL or UNCLEAR) unless the server holds a PASS for this pull request, this head (or one it reaches by clean merges of main), that head's patch id and a base
    since which `main` changed none of the pull request's files. `needed`: the runs that must each have such a PASS; none named = any one."""
    names, now = paths(spec), patch_id_of(spec)
    if not names or not now:
        raise Alarm("the diff has no patch id, so no verdict can be bound to it")
    current = recorded(repo, "patch", now)
    runs: set[int] = set()
    moved = False
    for at in heads(head, main):
        bound = recorded(repo, "head", str(pr), at)
        if bound["verdict"] != "PASS":
            continue
        pid = now if at == head else patch_id(at, main)   # against main as it was before a merge: main now contains a merged head
        if not pid:
            continue
        same = current if pid == now else recorded(repo, "patch", pid)
        if main != MAIN and pid != now:
            continue   # merged: what was reviewed must be what was merged
        for row in bound["verdicts"]:
            if (row["pr"], row["head"], row["result"]) == (pr, at, "PASS") and row in same["verdicts"]:
                if unmoved(row["base"], main, names):
                    runs.add(row["run"])
                else:
                    moved = True
        if runs and needed <= runs:
            return
    if runs:
        raise Alarm(f"the server holds a PASS of run {', '.join(map(str, sorted(runs)))} only, and a change to a sensitive path needs runs 1 and 2")
    if moved:
        raise Alarm("main has changed the pull request's files since the base of the server's PASS: it needs a new verdict")
    raise Alarm(f"the server holds no PASS for PR #{pr} at head {head[:12]} (none recorded, the reviewer's cap, or an outage)")


def who(node: dict | None) -> tuple[str, int | None]:
    node = node or {}
    return node.get("__typename"), node.get("databaseId")


def read_pull(pr: int, repo: str) -> dict:
    """The pull request's author and its comments, shaped as QUERY answers. tools/deploy_timer.py puts its own reader here: it runs where no token is."""
    owner, _, name = repo.partition("/")
    raw = run(["gh", "api", "graphql", "-f", f"query={QUERY}", "-f", f"owner={owner}", "-f", f"name={name}", "-F", f"number={pr}"])
    try:
        return json.loads(raw)["data"]["repository"]["pullRequest"]
    except (ValueError, KeyError, TypeError):
        raise Refused("the pull request's comments could not be read") from None


def newest_verdict(pr: int, repo: str) -> tuple[str, str]:
    """(patch id, head) of the newest `verify:` comment that counts, when it is a PASS; Refused with why otherwise."""
    node = read_pull(pr, repo)
    try:
        author, comments = who(node["author"]), node["comments"]["nodes"]
        said = []
        for c in comments:
            by = who(c.get("author"))
            first = (c.get("body") or "").split("\n", 1)[0].rstrip("\r")
            if by in ALLOWED and (by != author or by == BOT) and first.startswith("verify: "):
                said.append((c["createdAt"], c.get("databaseId") or 0, first))
    except (KeyError, TypeError, AttributeError):
        raise Refused("the pull request's comments could not be read") from None
    if not said:
        raise Refused("no verify comment by an allowed verifier is on the pull request")
    first = max(said)[2]
    m = VERDICT_RE.fullmatch(first)
    if not m:
        raise Refused("the newest verify comment is a FAIL" if first.startswith("verify: FAIL") else "the newest verify comment is not in the exact PASS form")
    return m.group(1), m.group(2)


def stands(pr: int, head: str, repo: str, base: str = "refs/remotes/origin/main") -> None:
    """Refused unless the newest verdict is a PASS for `head`'s diff from `base` (after a merge: the merge commit's first parent)."""
    passed, at = newest_verdict(pr, repo)
    now = patch_id(head, base)
    if now != passed and not (have(at) and patch_id(at, base) == passed and only_clean_merges_of_main(at, head)):
        raise Refused(f"the newest PASS is for another diff (patch-id {passed[:12]}, this head's is {now[:12]})")


def judge(pr: int, head: str, repo: str, other: bool = False, server: bool = False) -> str:
    """The line that says why the pull request may be released; Refused when it may not. `other`: a repository released through --repo, which is asked for the server's verdicts alone."""
    on = server and switched_on(repo)
    if other and not on:
        return ""
    fetch(pr)
    git("cat-file", "-e", head + "^{commit}")
    spec = f"{MAIN}...{head}"
    touched = sensitive(paths(spec), required=not other)
    if on:
        server_pass(pr, head, repo, MAIN, spec, {1, 2} if touched else set())
    said = "the server's PASS stands for this head" if on else ""
    if other or not touched:
        return "; ".join(filter(None, ("" if touched else "no sensitive path is changed", said)))
    what = f"it changes {len(touched)} sensitive path(s) ({', '.join(touched[:3])}{', ...' if len(touched) > 3 else ''})"
    try:
        stands(pr, head, repo)
    except Refused as e:
        raise Refused(f"{what} and {e}: a verifier other than the builder records `verify: PASS patch-id=<40 hex> head=<40 hex>` for this head") from None
    return "; ".join(filter(None, (f"{what}; a verifier's PASS stands for this head", said)))


def judge_merged(pr: int, head: str, repo: str, commit: str) -> str:
    """For a pull request merged already, before it is deployed: nothing for a repository the server does not list; for one it lists, the server's PASS, judged on the merge commit against its first parent."""
    if not switched_on(repo):
        return ""
    if not (re.fullmatch(r"[0-9a-f]{40}", head) and re.fullmatch(r"[0-9a-f]{40}", commit)):
        raise Alarm("the head or the merge commit is not known, so no verdict can be bound to it")
    fetch(pr)
    before = git("rev-parse", "--verify", commit + "^1^{commit}").decode().strip()
    spec = f"{before}..{commit}"
    server_pass(pr, head, repo, before, spec, {1, 2} if sensitive(paths(spec), at=before, required=False) else set())
    return "the server's PASS stands for the merged change"


def main(argv: list[str]) -> int:
    if argv[:1] == ["--answer"]:
        return answer(argv[1:])
    other, server, merged = "--other" in argv, "--server" in argv, None
    argv = [a for a in argv if a not in ("--other", "--server")]
    if len(argv) == 5 and argv[3] == "--merged":
        argv, merged = argv[:3], argv[4]
    if len(argv) != 3 or not argv[0].isdigit() or merged is None and not re.fullmatch(r"[0-9a-f]{40}", argv[1]) or "/" not in argv[2]:
        print("usage: review_gate.py PR HEAD OWNER/REPO [--server] [--merged COMMIT] [--other]")
        return 2
    try:
        pr = int(argv[0])
        said = judge(pr, argv[1], argv[2], other, server) if merged is None else judge_merged(pr, argv[1], argv[2], merged)
        if said:
            print(f"second review: PR #{pr}: {said}")
    except Refused as e:
        print(f"PR #{argv[0]} is not released: {e}")
        return 3 if isinstance(e, Alarm) else 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
