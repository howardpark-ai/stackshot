"""pages_mirror.py: `stackshot pages-mirror`, one run that keeps a git mirror of the pages folder current (docs/pages-mirror.md describes it).

    stackshot pages-mirror [--allow-delete]

An instance that keeps its pages in a folder no git runs in (gbrain's managed content folder) copies that folder into a git checkout whose push remote is set, commits what changed and pushes it.
The settings are in `[pages]`: `mirror_source` (the folder), `mirror_checkout` (the checkout) and `mirror_branch` ("main"). With the source or the checkout empty the mirror is off: one line, exit 0.

One run, in order: take the lock (held by another run: exit 0, nothing said); refuse when the source is missing or has no file, or the checkout is not a git repository on the mirror branch; work out the copy
(every regular file of the source except under a `.git` folder and files named `.gbrain-managed` or `.gbrain-owner.json`; a file is written only when its bytes differ; a checkout file the source lacks is removed, a copy of `.gbrain-owner.json` included); refuse when
that removes more than the delete limit; apply it; with nothing for git to see print "no change"; else `git add -A`, commit "pages mirror: N files changed" with the checkout's own identity and push the branch to
its upstream remote (the only remote when none is set). A push the remote rejects is not forced: exit 1 with git's text, the commit stays and the next run tries it again.

The delete limit: a run that would remove more than max(20, 10% of the checkout's tracked files) files refuses (exit 1, nothing changed); `--allow-delete` lets it through.
Exit codes: 0 done, off, nothing to do, or another run holds the lock; 1 refused or failed, with one line on standard error. Every git call has a 120 s timeout and no line printed carries `user:pass@` of a URL."""
from __future__ import annotations

import argparse
import filecmp
import os
import re
import shutil
import subprocess
import sys

from stackshot.core import proc as _proc

try:
    import fcntl
except ModuleNotFoundError:      # Windows: no flock, and the server does not run there
    fcntl = None  # type: ignore[assignment]

GIT_TIMEOUT = 120
DELETE_FLOOR = 20                 # a run may always remove this many files ...
DELETE_SHARE = 0.10               # ... or this share of the checkout's tracked files, whichever is more
SKIP_FILES = (".gbrain-managed", ".git")
OWNER_FILES = (".gbrain-owner.json",)      # gbrain's ownership marker holds a token and local paths: never copied, and a copy in the checkout is removed
LOCK_NAME = "pages-mirror.lock"
_USERINFO = re.compile(r"([A-Za-z][A-Za-z0-9+.-]*://)[^/@\s]*@")


class Refused(Exception):
    """The run cannot go on: the message is the one line printed, exit 1."""


def clean(text: str) -> str:
    """Text with the user:pass@ part of every URL taken out, so a credential in a remote is never printed."""
    return _USERINFO.sub(r"\1", text)


def _say(text: str) -> None:
    print("pages mirror: " + clean(text).strip().replace("\n", " | "), file=sys.stderr, flush=True)


def git(checkout: str, *args: str, ok: tuple[int, ...] = (0,)) -> str:
    """`git -C <checkout> <args>`: its standard output; a status not in `ok`, a time-out or no git raises Refused with git's own text."""
    env = {**os.environ, "GIT_TERMINAL_PROMPT": "0", "LC_ALL": "C"}
    try:
        r = _proc.git(checkout, *args, text=True, timeout=GIT_TIMEOUT, env=env, stdin=subprocess.DEVNULL)
    except subprocess.TimeoutExpired:
        raise Refused(f"git {args[0]} did not end within {GIT_TIMEOUT} seconds")
    except OSError as e:
        raise Refused(f"git cannot be run: {e.__class__.__name__}")
    if r.returncode not in ok:
        raise Refused(f"git {args[0]} failed: {(r.stderr or r.stdout).strip()}")
    return r.stdout


def tree(root: str, owner: bool = False) -> set[str]:
    """The relative paths of the regular files under root, leaving out every `.git` folder and the files SKIP_FILES names (and OWNER_FILES unless `owner`: the checkout's tree lists them so the plan removes them). A link is not a regular file."""
    out: set[str] = set()
    for here, dirs, files in os.walk(root):
        dirs[:] = [d for d in dirs if d != ".git"]
        for f in files:
            p = os.path.join(here, f)
            if f in SKIP_FILES or (f in OWNER_FILES and not owner) or os.path.islink(p) or not os.path.isfile(p):
                continue
            out.add(os.path.relpath(p, root))
    return out


def plan(source: str, checkout: str) -> tuple[list[str], list[str]]:
    """(the files to write, the files to remove), relative paths: a file is written when the checkout lacks it or its bytes differ."""
    src = tree(source)
    dst = tree(checkout, owner=True)
    write = sorted(r for r in src if r not in dst or not filecmp.cmp(os.path.join(source, r), os.path.join(checkout, r), shallow=False))
    return write, sorted(dst - src)


def apply(source: str, checkout: str, write: list[str], remove: list[str]) -> None:
    for r in remove:
        os.unlink(os.path.join(checkout, r))
    for r in write:
        to = os.path.join(checkout, r)
        parent = os.path.dirname(to)
        while parent != checkout and not os.path.isdir(parent):      # a file where a folder is needed goes
            if os.path.lexists(parent):
                os.unlink(parent)
            parent = os.path.dirname(parent)
        os.makedirs(os.path.dirname(to), exist_ok=True)
        if os.path.isdir(to) and not os.path.islink(to):
            shutil.rmtree(to)
        elif os.path.lexists(to):
            os.unlink(to)
        shutil.copyfile(os.path.join(source, r), to)
        os.chmod(to, os.stat(os.path.join(source, r)).st_mode & 0o777)
    for r in remove:      # folders the removals emptied
        d = os.path.dirname(os.path.join(checkout, r))
        while d != checkout and os.path.isdir(d) and not os.listdir(d):
            os.rmdir(d)
            d = os.path.dirname(d)


def remote_for(checkout: str, branch: str) -> str:
    r = git(checkout, "config", "--get", f"branch.{branch}.remote", ok=(0, 1)).strip()
    if r and r != ".":
        return r
    remotes = git(checkout, "remote").split()
    if len(remotes) == 1:
        return remotes[0]
    raise Refused(f"the checkout has {'no remote' if not remotes else 'several remotes and no upstream for ' + branch}: set the push remote")


def unpushed(checkout: str, remote: str, branch: str) -> bool:
    """True when HEAD holds commits the remote-tracking branch lacks (an earlier push that did not go through)."""
    ref = f"refs/remotes/{remote}/{branch}"
    if git(checkout, "rev-parse", "--verify", "--quiet", ref, ok=(0, 1)).strip() == "":
        return False
    return int(git(checkout, "rev-list", "--count", f"{ref}..HEAD").strip() or 0) > 0


def run(source: str, checkout: str, branch: str, allow_delete: bool) -> int:
    if not os.path.isdir(source) or not tree(source):
        raise Refused(f"refused: the source folder {source} is missing or has no file; nothing changed")
    if not os.path.isdir(checkout) or git(checkout, "rev-parse", "--is-inside-work-tree", ok=(0, 128)).strip() != "true":
        raise Refused(f"refused: {checkout} is not a git checkout; nothing changed")
    here = git(checkout, "symbolic-ref", "--short", "HEAD", ok=(0, 128)).strip()
    if here != branch:
        raise Refused(f"refused: the checkout is on {here or 'no branch'}, not {branch}; nothing changed")
    remote = remote_for(checkout, branch)
    write, remove = plan(source, checkout)
    tracked = len(git(checkout, "ls-files").splitlines())
    limit = max(DELETE_FLOOR, int(tracked * DELETE_SHARE))
    if len(remove) > limit and not allow_delete:
        raise Refused(f"refused: this run would delete {len(remove)} of {tracked} tracked files (the limit is {limit}); nothing changed. Run with --allow-delete if that is meant")
    apply(source, checkout, write, remove)
    git(checkout, "add", "-A")
    changed = len(git(checkout, "diff", "--cached", "--name-only").splitlines())
    if changed:
        git(checkout, "commit", "--quiet", "-m", f"pages mirror: {changed} files changed")
    elif not unpushed(checkout, remote, branch):
        print("pages mirror: no change")
        return 0
    git(checkout, "push", remote, branch)
    print(f"pages mirror: pushed {git(checkout, 'rev-parse', '--short', 'HEAD').strip()}, {changed} files changed")
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Keep a git mirror of the pages folder current: copy [pages] mirror_source into the checkout [pages] mirror_checkout, commit what changed and push it. "
                                 "Off (one line, exit 0) unless both are set. See docs/pages-mirror.md.")
    ap.add_argument("--allow-delete", action="store_true", help="let a run remove more files than the delete limit (the larger of 20 and 10%% of the tracked files)")
    a = ap.parse_args(argv)
    try:
        from stackshot.core import config as cfg
        source, checkout, branch = cfg.pages_mirror()
    except (OSError, KeyError, ValueError) as e:
        _say(f"refused: the config cannot be read: {e.__class__.__name__}")
        return 1
    if not source or not checkout:
        print("pages mirror: off")
        return 0
    source, checkout = os.path.abspath(source), os.path.abspath(checkout)
    lock = None
    try:
        gitdir = git(checkout, "rev-parse", "--absolute-git-dir", ok=(0, 128)).strip() if os.path.isdir(checkout) else ""
        if gitdir and fcntl is not None:
            lock = os.open(os.path.join(gitdir, LOCK_NAME), os.O_RDWR | os.O_CREAT, 0o600)
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except OSError:
                return 0      # another run holds it
        return run(source, checkout, branch, a.allow_delete)
    except Refused as e:
        _say(str(e))
        return 1
    except OSError as e:
        _say(f"failed: {e.__class__.__name__}: {e.strerror or e}")
        return 1
    finally:
        if lock is not None:
            os.close(lock)


if __name__ == "__main__":
    sys.exit(main())
