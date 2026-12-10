#!/usr/bin/env python3
"""tools/fastlane.py: the fast lane of CI. A change of small copy, colors or docs skips the six measure shards (CONTRIBUTING.md, "The fast lane").

    fastlane.py decide              read EVENT, REF, BASE_REF, PR_HEAD and MAP from the environment; print `key=value` lines for $GITHUB_OUTPUT
    fastlane.py css FILE...         the braces of each stylesheet balance (exit 1 when one does not)
    fastlane.py judge               read GATE_FAST, GATE_FAST_CHECK, GATE_SHARDS and GATE_MEASURE (job results); exit 1 when the lane was not kept

stdlib only, so the `changes` job needs no environment beyond python3.

decide prints  fast=true|false  catalog=true|false  css=true|false  suites=<names, space separated>  and the reason on stderr.
It FAILS CLOSED: any error (a missing commit, no merge base, git failing, output that does not parse, an unreadable map, an exception) prints
fast=false and exits 0, so the step never fails on its own and the full path is the only thing an error can lead to.

THE DIFF, per event (the merge base of the two revisions against the head):
  pull_request                         the head commit against the base branch as fetched now: what the PR changes
  merge_group, push to queue/**        the entry against the current tip of main, so every entry ahead of it counts and a large or off-list one ahead makes
                                       this entry a full run
  push to main, any other event        no diff: fast=false

THE RULES. A change is fast when, in its diff, ALL of these hold:
  - at least one file changed;
  - every file is added or modified as a plain file (mode 100644 before and after; a rename, copy, delete, type change, mode change or symlink is not
    fast) and none is binary;
  - every file is on the allow list: the copy catalog, the theme stylesheet, or a docs page (docs/**/*.md). Nothing else: not a file under tests/ or
    .github/, not pyproject.toml or uv.lock, not any .py, .sh or .html file. A path with a character outside letters, digits and `._/-` is not on it;
  - for the docs pages, fast-check can run every suite that reads them (THE READERS, below);
  - added plus deleted lines, over all files, are at most MAX_LINES (40).

THE READERS of the changed docs pages, computed for each change; fast-check runs exactly these:
  - every suite the suite map's `files` (what each suite opened, measured) names for a changed page, and for a NEW page every suite that listed its folder;
  - every suite whose own file names a changed page's path;
  - every suite of this commit the map has no clean measurement of (it failed in the map's run, or its file was added or edited since the map's
    commit): what it reads is not known.
Not fast when: the map is missing, unreadable, without a file measurement or without a commit this checkout has; a changed page has no reader in the map; a reader is not a suite of this
commit; a suite to run drives a browser (fast-check installs none) or has no recorded time; more than MAX_UNMEASURED suites lack a clean measurement;
or the recorded times of the readers, and of the suites edited since the map, add up to more than MAX_DOCS_SECONDS.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from typing import Callable, NamedTuple

MAX_LINES = 40
MAX_DOCS_SECONDS = 300       # the recorded (plain) seconds of the docs pages' readers, added up
MAX_UNMEASURED = 10          # suites with no clean measurement in the map that a docs change may add
SUITE_FILE = re.compile(r"^tests/([a-z0-9_]+)_scenario\.py$")
DRIVES_BROWSER = re.compile(r"""^[ \t]*(?:from|import)[ \t]+playwright\b|import_module\([ \t]*["']playwright""", re.M)
CATALOG = "stackshot/web/i18n_catalog.json"
THEME = "stackshot/core/theme.css"
SAFE_PATH = re.compile(r"^[A-Za-z0-9._/-]+$")
REGULAR = "100644"
ABSENT = "000000"
# the suites fast-check runs for these two files (tests/<name>_scenario.py each; a suite of its own checks that the files exist). A docs page's suites are computed (docs_readers).
SUITES = {
    "catalog": ("i18n_catalog", "locale", "locale_pages"),
    "css": ("theme_css", "color_trial", "ui_guards"),
}
Readers = Callable[["dict[str, str]"], "tuple[list[str] | None, str]"]   # {docs path: git status letter} -> (the suites to run, what they cost) or (None, why not fast)


class Tree(NamedTuple):
    """What the commit being judged says about its suites."""
    suites: "set[str]"                              # every tests/<name>_scenario.py
    naming: Callable[["list[str]"], "set[str]"]     # the suites whose own file names one of these paths
    source: Callable[[str], str]                    # a suite's own file
    changed: Callable[[str], "set[str]"]            # the suites whose own file was added or edited since this commit


def kind_of(path: str) -> str | None:
    """catalog, css or docs for an allow-listed path, else None."""
    if not SAFE_PATH.match(path) or path.startswith("/") or ".." in path.split("/"):
        return None
    if path == CATALOG:
        return "catalog"
    if path == THEME:
        return "css"
    if path.startswith("docs/") and path.endswith(".md") and len(path) > len("docs/.md"):
        return "docs"
    return None


def parse_raw(raw: bytes) -> dict[str, tuple[str, str, str]]:
    """`git diff --raw -z -M -C` output -> {path: (old mode, new mode, status)}. Raises ValueError on anything it does not understand."""
    fields = raw.split(b"\0")
    if fields and fields[-1] == b"":
        fields.pop()
    out: dict[str, tuple[str, str, str]] = {}
    i = 0
    while i < len(fields):
        head = fields[i].decode("utf-8", "strict")
        m = re.fullmatch(r":(\d{6}) (\d{6}) [0-9a-f]+ [0-9a-f]+ ([A-Z])(\d*)", head)
        if not m:
            raise ValueError(f"unreadable raw entry {head[:60]!r}")
        old, new, status, _score = m.groups()
        step = 3 if status in "RC" else 2   # a rename or copy names two paths; the new one is the one judged
        if i + step - 1 >= len(fields):
            raise ValueError("truncated entry")
        out[fields[i + step - 1].decode("utf-8", "strict")] = (old, new, status)
        i += step
    return out


def parse_numstat(numstat: bytes) -> dict[str, int | None]:
    """`git diff --numstat -z --no-renames` output -> {path: added + deleted, or None for a binary file}."""
    fields = numstat.split(b"\0")
    if fields and fields[-1] == b"":
        fields.pop()
    out: dict[str, int | None] = {}
    for f in fields:
        m = re.fullmatch(r"(\d+|-)\t(\d+|-)\t(.+)", f.decode("utf-8", "strict"), re.DOTALL)
        if not m:
            raise ValueError(f"unreadable numstat entry {f[:60]!r}")
        a, d, path = m.groups()
        out[path] = None if "-" in (a, d) else int(a) + int(d)
    return out


def judge_diff(raw: bytes, numstat: bytes, readers: Readers) -> tuple[bool, str, dict[str, object]]:
    """(fast?, reason, outputs) for the two git outputs. `readers` says why a docs page is read. No git here: the table of cases runs on bytes."""
    try:
        files = parse_raw(raw)
        counts = parse_numstat(numstat)
    except (ValueError, UnicodeDecodeError) as e:
        return False, f"cannot read the diff: {e}", {}
    if not files:
        return False, "no file changed", {}
    if set(files) != set(counts):
        return False, "the two views of the diff name different files", {}
    kinds: set[str] = set()
    docs: dict[str, str] = {}
    total = 0
    for path in sorted(files):
        old, new, status = files[path]
        if status not in ("A", "M"):
            return False, f"{path}: status {status} (a rename, copy, delete or type change)", {}
        if new != REGULAR or old not in (ABSENT, REGULAR):
            return False, f"{path}: mode {old} -> {new} (not a plain file, or its mode changed)", {}
        kind = kind_of(path)
        if kind is None:
            return False, f"{path}: not on the allow list", {}
        n = counts[path]
        if n is None:
            return False, f"{path}: binary", {}
        if kind == "docs":
            docs[path] = status
        total += n
        kinds.add(kind)
    if total > MAX_LINES:
        return False, f"{total} added plus deleted lines (the limit is {MAX_LINES})", {}
    names: list[str] = []
    for k in ("catalog", "css"):
        names += [s for s in SUITES[k] if k in kinds and s not in names]
    cost = ""
    if docs:
        found, cost = readers(docs)
        if found is None:
            return False, cost, {}
        names += [s for s in found if s not in names]
    outs = {"catalog": "catalog" in kinds, "css": "css" in kinds, "suites": " ".join(names)}
    return True, f"{len(files)} file(s), {total} line(s), all on the allow list" + (f"; {cost}" if cost else ""), outs


def load_map(path: str) -> dict | None:
    """The suite map when it can serve as the readers' list (a JSON object with a suites table, a file measurement and some suite that opened a file), else None."""
    try:
        with open(path, encoding="utf-8") as f:
            m = json.load(f)
    except (OSError, ValueError):
        return None
    suites = m.get("suites") if isinstance(m, dict) else None
    if not isinstance(suites, dict) or not suites or not m.get("strace"):
        return None
    if not all(isinstance(e, dict) and isinstance(e.get("files", []), list) and isinstance(e.get("dirs", []), list) for e in suites.values()):
        return None
    if not any(e.get("files") for e in suites.values()):
        return None
    return m


def docs_readers(m: dict | None, tree: Tree) -> Readers:
    """THE READERS (see the top of this file) of the changed docs pages."""
    def readers(docs: dict[str, str]) -> tuple[list[str] | None, str]:
        if m is None:
            return None, "the suite map cannot be read"
        S = m["suites"]
        found: set[str] = set()
        for path, status in sorted(docs.items()):
            by = {s for s, e in S.items() if path in e.get("files", ())}
            if status == "A":
                by |= {s for s, e in S.items() if os.path.dirname(path) in e.get("dirs", ())}
            if not by:
                return None, f"{path}: the map names no suite that reads it"
            found |= by
        found |= tree.naming(sorted(docs))
        gone = sorted(found - tree.suites)
        if gone:
            return None, f"suite {gone[0]} reads a changed page and is not a suite of this commit"
        measured_at = str(m.get("commit"))
        if not re.fullmatch(r"[0-9a-f]{40,64}", measured_at):
            return None, "the suite map names no commit, so which suites changed since it is not known"
        unclean = {s for s in tree.suites if s not in S or not S[s].get("ok")}
        edited = tree.changed(measured_at)
        unmeasured = unclean | edited
        if len(unmeasured) > MAX_UNMEASURED:
            return None, f"{len(unmeasured)} suites have no clean measurement of their current file in the map (the limit is {MAX_UNMEASURED})"
        seconds = 0.0
        for s in sorted((found | edited) - unclean):   # an edited suite's reads are not known, but its last recorded time still counts
            t = S[s].get("plain_seconds", S[s].get("seconds"))
            if not isinstance(t, (int, float)) or not t >= 0:
                return None, f"suite {s} has no recorded time"
            seconds += t
        if seconds > MAX_DOCS_SECONDS:
            return None, f"the suites to run for the changed pages take {seconds:.0f} recorded seconds (the limit is {MAX_DOCS_SECONDS})"
        run = sorted(found | unmeasured)
        for s in run:
            if DRIVES_BROWSER.search(tree.source(s)):
                return None, f"suite {s} drives a browser, which fast-check does not install"
        return run, f"{len(run)} suite(s) for the docs, {seconds:.0f} recorded seconds, {len(unmeasured)} not yet measured"
    return readers


def git(*args: str, ok: tuple[int, ...] = (0,)) -> bytes:
    r = subprocess.run(["git", *args], capture_output=True)
    if r.returncode not in ok:
        raise subprocess.CalledProcessError(r.returncode, args)
    return r.stdout


def revs(event: str, ref: str, base_ref: str, pr_head: str) -> tuple[str, str] | None:
    """(base, head) of the diff for an event, or None when the event has no fast lane (a push to main, a manual run, anything unknown)."""
    if event == "pull_request":
        if not SAFE_PATH.match(base_ref or "") or base_ref.startswith("-") or not re.fullmatch(r"[0-9a-f]{40,64}", pr_head or ""):
            return None
        return f"origin/{base_ref}", pr_head
    if event == "merge_group" or (event == "push" and (ref or "").startswith("refs/heads/queue/")):
        return "origin/main", "HEAD"
    return None


def decide(base: str, head: str, map_path: str) -> tuple[bool, str, dict[str, object]]:
    for rev in (base, head):
        if not rev or rev.startswith("-"):
            return False, f"not a revision: {rev!r}", {}
        git("rev-parse", "--verify", "--quiet", f"{rev}^{{commit}}")
    mb = git("merge-base", base, head).decode().strip()
    if not re.fullmatch(r"[0-9a-f]{40,64}", mb):
        return False, "no merge base", {}
    common = ["--no-ext-diff", "--no-textconv", "-z", mb, head]
    raw = git("diff", "--raw", "--no-abbrev", "-M", "-C", *common)
    numstat = git("diff", "--numstat", "--no-renames", *common)

    return judge_diff(raw, numstat, docs_readers(load_map(map_path), tree_at(head)))


def tree_at(rev: str) -> Tree:
    def suites_in(out: bytes) -> set[str]:
        return {m.group(1) for m in map(SUITE_FILE.match, out.decode().split("\0")) if m}

    def naming(paths: list[str]) -> set[str]:   # git grep exits 1 for no match; any other failure raises and the whole decision fails closed
        patterns = [a for p in paths for a in ("-e", p)]
        out = git("grep", "-l", "-z", "-F", *patterns, rev, "--", "tests/", ok=(0, 1))
        return suites_in(out.replace(f"{rev}:".encode(), b""))

    present = suites_in(git("ls-tree", "-r", "-z", "--name-only", rev, "tests/"))

    def changed(since: str) -> set[str]:   # a commit that is not here makes git fail, and the whole decision fails closed
        return present & suites_in(git("diff", "--name-only", "--no-renames", "-z", since, rev, "--", "tests/"))

    return Tree(present, naming, lambda s: git("show", f"{rev}:tests/{s}_scenario.py").decode("utf-8", "replace"), changed)


def cmd_decide() -> int:
    env = os.environ
    try:
        pair = revs(env.get("EVENT", ""), env.get("REF", ""), env.get("BASE_REF", ""), env.get("PR_HEAD", ""))
        if pair is None:
            fast, reason, outs = False, f"no fast lane for event {env.get('EVENT', '')!r} on {env.get('REF', '')!r}", {}
        else:
            fast, reason, outs = decide(*pair, env.get("MAP", ".suitemap/map.json"))
    except Exception as e:   # fail closed, whatever it was
        fast, reason, outs = False, f"error: {type(e).__name__}: {str(e)[:200]}", {}
    print(f"fastlane: {'fast' if fast else 'full path'}: {reason}", file=sys.stderr)
    print(f"fast={'true' if fast else 'false'}")
    print(f"catalog={'true' if outs.get('catalog') else 'false'}")
    print(f"css={'true' if outs.get('css') else 'false'}")
    print(f"suites={outs.get('suites', '')}")
    return 0


def css_problem(text: str) -> str | None:
    """Why the braces of a stylesheet do not balance (comments and quoted strings are skipped), or None."""
    depth, i, n, line = 0, 0, len(text), 1
    while i < n:
        c = text[i]
        if c == "\n":
            line += 1
        if text.startswith("/*", i):
            end = text.find("*/", i + 2)
            if end < 0:
                return f"line {line}: a comment is never closed"
            line += text.count("\n", i, end)
            i = end + 2
            continue
        if c in "\"'":
            j = i + 1
            while j < n and text[j] != c:
                if text[j] == "\\":
                    j += 1
                if j < n and text[j] == "\n":
                    return f"line {line}: a string is not closed at the end of its line"
                j += 1
            if j >= n:
                return f"line {line}: a string is never closed"
            i = j + 1
            continue
        if c == "{":
            depth += 1
        elif c == "}":
            depth -= 1
            if depth < 0:
                return f"line {line}: a `}}` with no `{{` before it"
        i += 1
    return f"{depth} `{{` never closed" if depth else None


def cmd_css(paths: list[str]) -> int:
    if not paths:
        print("usage: fastlane.py css FILE...", file=sys.stderr)
        return 2
    bad = 0
    for p in paths:
        try:
            with open(p, encoding="utf-8") as f:
                msg = css_problem(f.read())
        except (OSError, UnicodeDecodeError) as e:
            msg = f"unreadable: {e}"
        print(f"{p}: {msg or 'balanced'}")
        bad |= bool(msg)
    return bad


def judge(fast: str, fast_check: str, shards: str, measure: str) -> tuple[bool, str]:
    """Was the lane kept? `fast` is read as true only when it is exactly `true`; the rest are job results (success, failure, cancelled, skipped; empty when unknown)."""
    if fast == "true":
        if fast_check != "success":
            return False, f"fast=true but fast-check ended as {fast_check or 'no result'} (wanted success)"
        if shards != "skipped" or measure != "skipped":
            return False, f"fast=true but the plan ended as {shards or 'no result'} and the shards as {measure or 'no result'}: the lane and the full path both claimed the change"
        return True, "fast lane: fast-check passed and no shard ran"
    if fast_check != "skipped":
        return False, f"fast is not true but fast-check ended as {fast_check or 'no result'} (wanted skipped)"
    return True, "full path: fast-check did not run"


def cmd_judge() -> int:
    env = os.environ
    ok, why = judge(env.get("GATE_FAST", ""), env.get("GATE_FAST_CHECK", ""), env.get("GATE_SHARDS", ""), env.get("GATE_MEASURE", ""))
    print(("ok: " if ok else "::error::") + why)
    return 0 if ok else 1


def main(argv: list[str]) -> int:
    cmd = argv[1] if len(argv) > 1 else ""
    if cmd == "decide" and len(argv) == 2:
        return cmd_decide()
    if cmd == "css":
        return cmd_css(argv[2:])
    if cmd == "judge" and len(argv) == 2:
        return cmd_judge()
    print(__doc__, file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
