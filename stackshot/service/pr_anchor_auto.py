"""pr_anchor_auto.py: a pull request an open step or work line names gets its anchor, so the CI and merge notices reach the item's mover.

An item whose mover has an open step ("read https://github.com/o/r/pull/12's release log") or a work line about a pull request had no anchor for it, so nothing told the item when it merged or
failed. After a `create` or an `update` has written, the open item's own open-step text and work (tag) text are read for full GitHub pull URLs (https://github.com/<owner>/<repo>/pull/<n>; an issue URL
or any other link is left alone). One that is not already listed for the item (scoped to it on any page, or project-wide on its own project's page, the same URL by `watching.same_anchor`) is added
through the anchors tool's own add, scoped to this item, on the item's project page. One reply line says so per URL: `anchor added: <url> (scope: this item)`, or `no anchor added for <url>: <reason>`
when the add failed or the item has no project page. The bare shorthand `PR 1043` names no repository, so none is guessed: one line says to write the full pull URL.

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
from stackshot.service import watching as _watching

MAX_URLS = 5      # the most pull URLs one write registers
_PULL = re.compile(r"https://github\.com/([A-Za-z0-9._-]+)/([A-Za-z0-9._-]+)/pull/([0-9]+)(?![0-9A-Za-z])")
_SHORT = re.compile(r"(?<![A-Za-z0-9])PR\s*#?([0-9]+)(?![0-9A-Za-z])")


def open_texts(meta: dict[str, Any], keeper: str = "") -> list[str]:
    """The words of the item's open steps and of their work lines, in step order. A work line the step's own text holds is left out: one the system derived from the step's first words is cut at
    40 characters, which can leave a pull URL ending in fewer digits (a different pull request), and the step text is read whole anyway. A line a writer supplied is cut at whole words, so it is kept."""
    out: list[str] = []
    for s in _steps.view(meta, keeper=keeper or str(meta.get("owner") or "")):
        if s["status"] != _steps.OPEN:
            continue
        text = str(s.get("text") or "")
        out.append(text)
        tag = _steps.tag_of(s)
        line = str(tag.get("text") or "") if tag else ""
        if line and line not in text:
            out.append(line)
    return out


def pull_urls(texts: list[str]) -> list[str]:
    """The full pull URLs the texts name, each once, as https://github.com/<owner>/<repo>/pull/<n> (a path after the number, a query or a fragment left off)."""
    found: list[str] = []
    for t in texts:
        for m in _PULL.finditer(t):
            if m.group(1) in (".", "..") or m.group(2) in (".", ".."):
                continue
            url = f"https://github.com/{m.group(1)}/{m.group(2)}/pull/{m.group(3)}"
            if not any(_watching.same_anchor(url, u) for u in found):
                found.append(url)
    return found


def shorthands(texts: list[str], urls: list[str]) -> list[str]:
    """The numbers `PR <n>` names that no full pull URL in the texts has, each once, in the order written."""
    have = {u.rsplit("/", 1)[1] for u in urls}
    out: list[str] = []
    for t in texts:
        for m in _SHORT.finditer(_PULL.sub(" ", t)):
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
