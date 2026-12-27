"""merge_tie.py: which open items a merged pull request is tied to, for the merge pass (`_merge_progress_tick` of service/merge_progress.py reads the hub's merge log and asks here; what it records feeds the last-activity record).

The pure half: no server import, no file, no clock. A pull request is tied to an item when one of three things says so:

  anchored   an anchor scoped to the item names the pull request (a project-wide anchor names no item: every item of a project would be tied to every merge, and no clock would run)
  body       the pull request's body names the item (`board#N`; the hub reads it with the event, merge_log.refs)
  words      the item's own words (its description, its steps, the status tags of its open steps and the lines of its next) name the pull request: its URL in any repository, or its number written `#n`, `PR n` or `PR #n` only for an item that speaks of
             that repository without a URL: one whose project page holds an anchor in the repository (its project is the repository's), or one that already has a pull request of the repository
             anchored to it. A bare number in any other item may be another repository's ("see #116" in an item of another project), so it ties nothing.
             A bare `#n` that is an item number of this board is that item, never a pull request.

The first reason found is the one a History line gives (anchored, then body, then words)."""
from __future__ import annotations

import re
from typing import Any, Callable, Container, Iterable

PR_URL = re.compile(r"https?://github\.com/([\w.-]+/[\w.-]+)/pull/(\d+)", re.I)
BARE = re.compile(r"(?<![\w/&#-])#(\d+)\b|\bPRs?\s+#?(\d+)\b", re.I)
# where one line calls its numbers pull requests: a PR word before them (`PR #n`, `PR n`, `**PR** #n`, `PR (#n)`, `PR no. #n`, `PRs #n, #m, and #k`) or after them (`#n PR is in review`), English or Korean (the \u escapes).
# It only picks among the numbers BARE found (names), so a wording it misses or takes too widely never ties a number that BARE does not.
_PR_WORD = r"(?<![A-Za-z0-9_])(?:PRs?(?![A-Za-z0-9_])|pull[ -]requests?(?![A-Za-z0-9_])|\uD480 ?\uB9AC\uD018\uC2A4\uD2B8|\uD53C\uC54C)"
_PR_PARTICLE = r"(?:\uC740|\uB294|\uC774|\uAC00|\uC744|\uB97C|\uB3C4|\uC778)"
_PR_NOUN = r"(?:number|no\.|link|is|\uBC88\uD638|\uB9C1\uD06C)"
_PR_GLUE = rf"(?:[ \t]+|(?:\*\*)?{_PR_PARTICLE}?(?:[ \t]+{_PR_NOUN})?(?:[ \t]*:)?(?:\*\*)?[ \t]*(?:\*\*|[(\[`])?#)"      # between the word and its first number; anything but plain space needs the `#`
_PR_AND = r"(?:and\b|or\b|&|\uC640|\uACFC|\uB791|\uBC0F|\uADF8\uB9AC\uACE0)"
_PR_MORE = rf"(?:[ \t]*(?:,(?:[ \t]*{_PR_AND})?|\+|{_PR_AND})[ \t]*#\d+)*"
_CALLED_PR = re.compile(rf"{_PR_WORD}{_PR_GLUE}\d+{_PR_MORE}|(?<![\w/&#-])#\d+{_PR_MORE}[ \t]+{_PR_WORD}(?!{_PR_GLUE}\d)", re.I)
ANCHORED, BODY, WORDS = "anchored", "body", "words"
HOW = {ANCHORED: "an anchor of the item names it", BODY: "the pull request's description names the item", WORDS: "the item's own words name it"}


def names(text: str, key: str, bare_repos: Iterable[str] = (), canon: Callable[[str], str] = str.lower, items: Container[int] = ()) -> bool:
    """Does `text` name the pull request `key` ("owner/repo#n", lower-case, already in its current name)? By its URL always, by its number only when `key`'s repository is one of `bare_repos`.
    A bare `#n` whose n is one of `items` (the item numbers of this board) is that item: then only words that call it a pull request count."""
    repo, _, n = str(key).rpartition("#")
    for m in PR_URL.finditer(text or ""):
        if m.group(2) == n and canon(m.group(1)).lower() == repo:
            return True
    if repo in {canon(r).lower() for r in bare_repos if r}:
        at = [m.start(m.lastindex or 0) for m in BARE.finditer(text or "") if (m.group(1) or m.group(2)) == n]
        if int(n) in items:
            called = [m.span() for m in _CALLED_PR.finditer(text or "")]
            at = [i for i in at if any(a <= i < b for a, b in called)]
        return bool(at)
    return False


def repo_of(key: str) -> str:
    return str(key).rpartition("#")[0]


def repo_pages(store: Any, repo_of_url: Callable[[str], str]) -> dict[str, set[str]]:
    """{repository ("owner/repo", lower-case): the project pages that hold an anchor in it} from the anchors store ({page: [entry, ...]}, an entry a dict with a `url`, in any scope).
    `repo_of_url` gives the repository an anchor URL is in, "" for an anchor that is in none (Slack, Drive...)."""
    out: dict[str, set[str]] = {}
    for page, entries in (store.items() if isinstance(store, dict) else []):
        for e in (entries if isinstance(entries, list) else []):
            repo = repo_of_url(str(e.get("url") or "")) if isinstance(e, dict) else ""
            if repo:
                out.setdefault(repo.lower(), set()).add(str(page))
    return out


def tied(key: str, body_items: Iterable[str], scoped: dict[str, set[str]], texts: dict[str, str], projects: dict[str, str] | None = None, pages: dict[str, set[str]] | None = None,
         canon: Callable[[str], str] = str.lower, items: Container[int] = ()) -> dict[str, str]:
    """→ {item id: why} for the pull request `key`: `body_items` the ids its body names (already resolved to the store's), `scoped` {item id: the pull requests anchored to it}, `texts` {item id: its
    description, steps, the status tags of its open steps and the lines of its next, one string} of the items to search, `projects` {item id: its project page}, `pages` (repo_pages) {repository: the project pages that hold an anchor in it}: a number written
    without a URL ties only an item of one of those pages or one with a pull request of the repository anchored to it. The caller passes open items only."""
    projects, pages = projects or {}, pages or {}
    repo = repo_of(key)
    out: dict[str, str] = {}
    for gid, keys in scoped.items():
        if key in keys:
            out[gid] = ANCHORED
    for gid in body_items:
        out.setdefault(gid, BODY)
    for gid, text in texts.items():
        if gid in out:
            continue
        speaks = repo in {repo_of(k) for k in scoped.get(gid, ())} or projects.get(gid, "") in pages.get(repo, ())      # a project's own repository, or one the item has a pull request in
        if names(text, key, [repo] if speaks else (), canon, items):
            out[gid] = WORDS
    return out
