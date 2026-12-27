"""send_recheck.py: the audit run's send-time recheck (docs/audit.md): just before a finding is told, is it already true of the item as the store holds it now?

audit_run.py calls `recheck_fresh`; `env` is its `Env`, of which only `item_of` and `clock` are read here. It imports nothing from audit_run.py."""
from __future__ import annotations

import datetime as dt
import json
import re
import sys
from pathlib import Path
from typing import Any

from stackshot.audit.audit_checks import _clip
from stackshot.core import config as _cfg
from stackshot.github import ghsync as _gh
from stackshot.model import steps as _steps
from stackshot.waits import waiting as _wt

_BOARD_RX = _gh.NamedRx(r"(?<![\w/-])<B>#(\d+)\b")      # board#N or <this board's name>#N

# A finding is decided from the item as the run read it, and a run's model calls take minutes: by the time it is told, the item may already hold what the finding asks for. So just before a finding of one of the
# kinds below is told, the item is read again, and a finding the live item already satisfies is dropped, not told (`recheck_fresh`). The kinds are the ones whose claim is a comparison of fields the audit can
# repeat; nothing is applied or written, and who a finding goes to is not touched.
RECHECK_KINDS = ("older-than-page", "next-done")
_MONTHS = {m: i for i, m in enumerate(("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"), 1)}
_DATE_ISO = re.compile(r"(?<!\d)(\d{4})-(\d{2})-(\d{2})(?!\d)")
_DATE_NAMED = re.compile(r"\b(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?\s+(\d{1,2})(?:st|nd|rd|th)?\b", re.I)
_DATE_SLASH = re.compile(r"(?<![\d/])(\d{1,2})/(\d{1,2})(?![\d/])")
_WAIT_WORDS = re.compile(r"\b(park(?:ed|s|ing)?|wait(?:s|ing|ed)?|until|wake|hold|held)\b", re.I)
_CHANGE_WORDS = re.compile(r"\b(done|finish\w*|complete\w*|clos\w*|merg\w*|ship\w*|releas\w*|land\w*|mover|moved|hand\w*|reassign\w*|cancel\w*|drop\w*|obsolete|overtaken|replac\w*|answer\w*|approv\w*|decid\w*|decision|unpark\w*|off|instead|not|no longer|remov\w*|chang\w*|wrong|stale|ends?|lift\w*|start\w*)\b", re.I)      # the words of a finding that is about something else, or says the stored wait is wrong


def dates_in(text: Any) -> set[tuple[int | None, int, int]]:
    """The calendar dates a text names, as (year or None, month, day): an ISO date, "Jan 5th", "1/5". A name that is no date (a month or day out of range) is left out."""
    t = str(text or "")
    out: set[tuple[int | None, int, int]] = set()
    for y, m, d in _DATE_ISO.findall(t):
        out.add((int(y), int(m), int(d)))
    for m, d in _DATE_NAMED.findall(t):
        out.add((None, _MONTHS[m.lower()[:3]], int(d)))
    for m, d in _DATE_SLASH.findall(t):
        out.add((None, int(m), int(d)))
    return {x for x in out if 1 <= x[1] <= 12 and 1 <= x[2] <= 31}


def _same_day(a: tuple[int | None, int, int], b: tuple[int | None, int, int]) -> bool:
    return a[1:] == b[1:] and (a[0] is None or b[0] is None or a[0] == b[0])


def _is_stored_day(d: tuple[int | None, int, int], stored: tuple[int | None, int, int], year: int) -> bool:
    """Does the date a finding names mean the stored day? One that names its year must match it. One that names none means the next time that day comes round, so it matches a stored day only in this year or the next."""
    if d[0] is not None:
        return d == stored
    return d[1:] == stored[1:] and stored[0] in (year, year + 1)


def read_item(gid: str, store: Path | None = None) -> dict[str, Any] | None:
    """One item as the store holds it now (its file), None when it cannot be read."""
    m = re.fullmatch(r"([a-z])(\d+)", str(gid or ""))
    if not m:
        return None
    try:
        d = json.loads(((store or _cfg.path("paths", "store")) / m[1] / f"{m[2]}.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return d if isinstance(d, dict) else None


def already_satisfied(f: dict[str, Any], live: dict[str, Any], seen: dict[str, Any] | None, year: int | None = None) -> str:
    """Why the live item already satisfies finding `f`, "" when it does not (or when the fields cannot tell). `seen` is the item as the run read it. For both kinds: the item is no longer open.
    next-done: no open step of the live item cites an item by number any more. older-than-page, a finding about a wait: the live item stores a wait that ends on the date the finding asks for. The
    finding is read as a wait finding when its words name a wait and none of the words of another change (done, moved to someone else, dropped, answered). The date it asks for is the one it names that the
    item, as the run read it, did not already say in its steps or description; when it names none such, the date it names is the stored one or there is no date, and nothing is dropped. A date named
    without a year is the stored day only when the stored year is `year` (default: this one) or the next. An item with no status key is neither open nor closed: its finding is kept."""
    status = live.get("status")
    if status is None:
        return ""
    if status != "open":
        return "the item is closed now"
    year = year or dt.datetime.now(dt.timezone.utc).year
    meta = live.get("metadata") if isinstance(live.get("metadata"), dict) else {}
    cat = f.get("category")
    if cat == "next-done":
        for s in _steps.view(meta):
            if s["status"] == _steps.OPEN and _BOARD_RX.search(_steps.first_line(s["text"])):
                return ""
        return "no open step cites an item any more"
    if cat == "older-than-page":
        text = f"{f.get('detail') or ''} {f.get('fix') or ''}"
        if not _WAIT_WORDS.search(text) or _CHANGE_WORDS.search(text):
            return ""
        stored = dates_in(_wt.until_of(meta))
        if not stored or not _wt.kind_of(meta):
            return ""
        old_meta = (seen or {}).get("metadata") if isinstance((seen or {}).get("metadata"), dict) else {}
        said = dates_in((seen or {}).get("description"))
        for s in _steps.view(old_meta):
            said |= dates_in(_steps.first_line(s["text"]))
        named = dates_in(text)
        asked = {d for d in named if not any(_same_day(d, x) for x in said)}
        if asked and all(any(_is_stored_day(d, x, year) for x in stored) for d in asked):
            return f"the item already stores a {_wt.kind_of(meta)} wait that ends on {_clip(_wt.until_of(meta), 40)}"
    return ""


def recheck_fresh(env: Any, items: dict[str, dict[str, Any]], by_shown: dict[str, str], fresh: list[dict[str, Any]], store: Path | None = None) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Just before `fresh` is told: each finding of a `RECHECK_KINDS` kind is checked against its item read again (`Env.item_of`, else the store's file). → (the findings still to tell, the dropped ones as
    {"id", "category", "why"}). An item that cannot be read leaves its finding to be told, as does any kind not listed; one finding's failure is no other's."""
    kept: list[dict[str, Any]] = []
    dropped: list[dict[str, Any]] = []
    for f in fresh:
        why = ""
        gid = by_shown.get(f.get("id") or "")
        if f.get("category") in RECHECK_KINDS and gid:
            try:
                live = env.item_of(gid) if env.item_of else read_item(gid, store)
                why = already_satisfied(f, live, items.get(gid), dt.datetime.fromtimestamp(env.clock(), dt.timezone.utc).year) if isinstance(live, dict) else ""
            except Exception as e:  # noqa: BLE001  — a recheck that fails tells the finding, as before
                print(f"audit run: recheck of {f.get('id')} failed ({type(e).__name__}: {e}); its finding is told", file=sys.stderr, flush=True)
                why = ""
        if why:
            dropped.append({"id": f["id"], "category": f["category"], "why": why})
        else:
            kept.append(f)
    return kept, dropped
