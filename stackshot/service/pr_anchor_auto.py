"""pr_anchor_auto.py: a pull request an open step or work line names gets its anchor, so the CI and merge notices reach the item's mover.

An item whose mover has an open step ("read https://github.com/o/r/pull/12's release log") or a work line about a pull request had no anchor for it, so nothing told the item when it merged or
failed. After a `create` or an `update` has written, the open item's own open-step text and work (tag) text are read for full GitHub pull URLs (https://github.com/<owner>/<repo>/pull/<n>; an issue URL
or any other link is left alone). One that is not already listed for the item (scoped to it on any page, or project-wide on its own project's page, the same URL by `watching.same_anchor`) is added
through the anchors tool's own add, scoped to this item, on the item's project page. One reply line says so per URL: `anchor added: <url> (scope: this item)`, or `no anchor added for <url>: <reason>`
when the add failed or the item has no project page. The bare shorthand `PR 1043` names no repository, so none is guessed: one line says to write the full pull URL.
A work line the system derived from a step is cut at TEXT_MAX characters, which can leave a pull number short (a different pull request): a URL or `PR <n>` that ends a work line of that length is not read.

A note, never a refusal: the write is saved before this runs and nothing here fails it. A closed item registers nothing. An item-scoped anchor leaves with the item (the anchor sweep). No notification
is sent to anyone; an anchor only routes notices to the item's mover.

Imports point down only; the add itself is passed in (`add(project, urls, items) -> None`), so this module never reaches up to the tools."""
from __future__ import annotations

import re
import sys
from typing import Any, Callable

from stackshot.anchors import anchor_scope as _ascope
from stackshot.anchors import anchors as _anc
from stackshot.model import steps as _steps
from stackshot.model.work import TEXT_MAX
from stackshot.service import watching as _watching

MAX_URLS = 5      # the most pull URLs one write registers
_PULL = re.compile(r"https://github\.com/([A-Za-z0-9._-]+)/([A-Za-z0-9._-]+)/pull/([0-9]+)(?![0-9A-Za-z])")
_SHORT = re.compile(r"(?<![A-Za-z0-9])PR\s*#?([0-9]+)(?![0-9A-Za-z])")


def open_texts(meta: dict[str, Any], keeper: str = "") -> list[tuple[str, bool]]:
    """The words of the item's open steps and of their work lines, in step order, as (text, is_work_line) pairs."""
    out: list[tuple[str, bool]] = []
    for s in _steps.view(meta, keeper=keeper or str(meta.get("owner") or "")):
        if s["status"] != _steps.OPEN:
            continue
        out.append((str(s.get("text") or ""), False))
        tag = _steps.tag_of(s)
        if tag and tag.get("text"):
            out.append((str(tag["text"]), True))
    return out


def _read(pairs: list[tuple[str, bool]], rx: re.Pattern[str], sub: bool = False):
    """The matches of `rx` in the texts. A match that ends a work line of TEXT_MAX or more characters is skipped: the system cuts a derived line at TEXT_MAX, which can leave a number with
    fewer digits (a different pull request). A step's own text is read whole. With `sub`, full pull URLs are blanked first."""
    for t, is_line in pairs:
        cut_possible = is_line and len(t) >= TEXT_MAX
        scan = _PULL.sub(" ", t) if sub else t
        for m in rx.finditer(scan):
            if not (cut_possible and m.end() == len(scan)):
                yield m


def pull_urls(pairs: list[tuple[str, bool]]) -> list[str]:
    """The full pull URLs the texts name, each once, as https://github.com/<owner>/<repo>/pull/<n> (a path after the number, a query or a fragment left off). A URL at the end of a full-length work line is skipped (it may be cut)."""
    found: list[str] = []
    for m in _read(pairs, _PULL):
        if m.group(1) in (".", "..") or m.group(2) in (".", ".."):
            continue
        url = f"https://github.com/{m.group(1)}/{m.group(2)}/pull/{m.group(3)}"
        if not any(_watching.same_anchor(url, u) for u in found):
            found.append(url)
    return found


def shorthands(pairs: list[tuple[str, bool]], urls: list[str]) -> list[str]:
    """The numbers `PR <n>` names that no full pull URL in the texts has, each once, in the order written. A `PR <n>` at the end of a full-length work line is skipped (it may be cut)."""
    have = {u.rsplit("/", 1)[1] for u in urls}
    out: list[str] = []
    for m in _read(pairs, _SHORT, sub=True):
        n = str(int(m.group(1)))
        if n not in have and n not in out:
            out.append(n)
    return out


def note(gid: str, item: dict[str, Any], add: Callable[[str, list[str], list[str]], Any], keeper: str = "") -> str:
    """The reply lines (each led by a newline) of a write that leaves an open item whose open step or work line names a pull request; "" when there are none, the item is closed or nothing can be read."""
    if item.get("status") != "open" or not gid:
        return ""
    try:
        meta = item.get("metadata") or {}
        texts = open_texts(meta, keeper)
        urls = pull_urls(texts)
        lines = [f'no anchor for "PR {n}": write its full pull URL in the step to get one' for n in shorthands(texts, urls)]
        if not urls:
            return "".join("\n" + ln for ln in lines)
        project = str(meta.get("project") or "")
        store = _anc.load()
        listed = [e["url"] for e in _ascope.anchor_scope(store, gid, project)]
        listed += [e["url"] for e in _ascope.clean_entries(store.get(project)) if e["items"] is None]
        out: list[str] = []
        for url in [u for u in urls if not any(_watching.same_anchor(u, v) for v in listed)][:MAX_URLS]:
            if not project:
                out.append(f"no anchor added for {url}: the item has no project page")
                continue
            try:
                add(project, [url], [gid])
                out.append(f"anchor added: {url} (scope: this item)")
            except Exception as e:  # noqa: BLE001  — the write is saved: a failed add is said in the reply, never raised
                why = str(e).removeprefix("Refused: ").strip() or e.__class__.__name__
                out.append(f"no anchor added for {url}: {why}")
        return "".join("\n" + ln for ln in out + lines)
    except Exception as e:  # noqa: BLE001  — as above: a note that fails is a stderr line
        print(f"pr anchor: {gid} not made: {e.__class__.__name__}: {e}", file=sys.stderr, flush=True)
        return ""
