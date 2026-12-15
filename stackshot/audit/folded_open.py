"""folded_open.py: an open item that says it was folded into another item, or that has an open step naming an item that has since been completed. Pure reads, no config key: the rule is the same on every board.

Two kinds, one finding each per item and named item:

  folded_open         the item is open, and a line of its own words says it was folded, merged or superseded into another item that exists: an open line of `next`, a step status line, or one
                      of the newest three timeline lines its own mover wrote. The same line must carry the other item's id. A negation before the phrase ("not folded into", "no longer",
                      "if", "instead of") reads nothing; a closed item is never read; a phrase in the description is not read.
  step_done_elsewhere an open step names another item that was completed with outcome done after the step was last touched, and the step is no wait ("waits on", "after", "until": the wait reading
                      of the board, `model_guards.wait_lines`, and a short word list of its own).

The time the step was written is not stored (an open step carries no time of its own, a done or dropped mark does). The proxy is the item's own last activity (`metadata.last_activity`, else the last
write): a completion later than that came after the step was last touched. A step written long ago on an item that has seen later writes is therefore read as written then; the rule errs toward
saying nothing.

`folded_findings(items, now, queue)` reads the open items and returns the findings, in id order; it writes nothing. The ten-minute tick (service/audit_ticks._folded_tick) tells the mover; the
daily run lists the still-open ones."""
from __future__ import annotations

import hashlib
import re
from typing import Any

from stackshot.audit import audit_checks as _ac
from stackshot.audit import silence as _silence
from stackshot.github import ghsync as _gh
from stackshot.model import last_activity as _act
from stackshot.model import model_guards as _mg
from stackshot.model import steps as _steps
from stackshot.model import timeline as _timeline
from stackshot.model import work as _work
from stackshot.waits import wait_end as _we
from stackshot.waits import waiting as _wt

FOLDED = "folded_open"
DONE_ELSEWHERE = "step_done_elsewhere"
KINDS = (FOLDED, DONE_ELSEWHERE)
TIMELINE_LINES = 3      # the newest timeline lines of the item's own mover that are read

_EN = (r"folded\s+in\s?to|merged\s+in\s?to|superseded\s+by|absorbed\s+in\s?to|duplicate\s+of|moved\s+in\s?to|now\s+tracked\s+in")
_KO = r"\ud569\ucce4|\ud569\uccd0|(?:\ud1b5\ud569|\ud761\uc218|\ub300\uccb4)(?:\ub428|\ub410|\ub418\uc5c8|\ud588)|\uc911\ubcf5(?:\ub428|\ub410|\ub418\uc5c8)|\ub85c\s*\uc62e\uacbc"      # verb forms only: joined / merged / absorbed / replaced / duplicated (done), moved to; the noun forms (integration, replacement, duplicate) name no fold
_PHRASE_EN = re.compile(r"(?<![\w-])(?:" + _EN + r")(?![\w-])", re.I)
_PHRASE_KO = re.compile(_KO)
_NEG_EN = re.compile(r"\b(?:not|never|no\s+longer|instead\s+of|rather\s+than|unless|if|whether)\b|n't\b", re.I)
_NEG_KO = re.compile(r"\uc54a|\uc544\ub2c8|\ubabb|\ub9d0\uace0|\uc548\s*(?:\ud569|\ud568|\ud55c)")
_FILLER = r"(?:(?:the|new|other|another|existing|ticket|card)\s+)*"
_WAIT_STEP = re.compile(r"\b(?:waits?\s+(?:on|for)|waiting|depends?\s+on|dependent|after|follows?|until|till|once|when|blocked|pending)\b", re.I)
_CODE = re.compile(r"```.*?```|`[^`\n]*`", re.S)
_PR_BEFORE = re.compile(r"(?:\bPRs?|\bpull\s+requests?)\s*$", re.I)
_WINDOW = 40      # the characters either side of a Korean phrase that are read for the id


_REF = _gh.NamedRx(r"(?<![\w/-])<B>\s*#\s*[a-z]?(\d+)(?![A-Za-z0-9_])|(?<![\w#/-])(?:item|issue)\s*#?(\d+)(?![A-Za-z0-9_])|(?<![\w#/-])#(\d+)(?![A-Za-z0-9_])|(?<![\w#/-])([a-z])(\d+)(?![A-Za-z0-9_])", re.I)
# an item id as a line writes it: <board>#N (any name of this board), `item N` / `issue N`, a bare #N (not a pull request), or the store form (g7, with this board's issues letter)


def _refs(text: str) -> "list[tuple[int, int, str]]":
    """[(start, end, store id)] of the item ids a text names, in order."""
    out = []
    for m in _REF.finditer(text):
        n = next((g for g in m.groups()[:3] if g), "")
        if not n and m.group(4) and m.group(4).lower() == _gh.letter():
            n = m.group(5)
        if m.group(3) and _PR_BEFORE.search(text[max(0, m.start() - 16):m.start()]):
            continue      # PR #12 and pull request #12 are no item
        if n and int(n) > 0:
            out.append((m.start(), m.end(), _gh.resolve(f"{_gh.letter()}{int(n)}")))
    return out


def _plain(text: str) -> str:
    return _CODE.sub(lambda m: " " * len(m.group(0)), str(text or ""))


def _negated(text: str, at: int, ko: bool) -> bool:
    """A negation in the clause before an English phrase (or just after a Korean one) reads nothing."""
    if ko:
        return bool(_NEG_KO.search(re.split(r"[.;\n]", text[at:at + 14])[0]))
    return bool(_NEG_EN.search(re.split(r"[.;\n]", text[max(0, at - 32):at])[-1]))


def _folded_in(line: str, gid: str, items: dict[str, dict[str, Any]]) -> "tuple[str, str] | None":
    """(the phrase, the other item's id) when the line says the item was folded into an existing other item, else None."""
    text = _plain(line)
    for m in _PHRASE_EN.finditer(text):
        if _negated(text, m.start(), False):
            continue
        tail = re.compile(r"\s*" + _FILLER, re.I).match(text, m.end())
        for s, _e, other in _refs(text[tail.end():tail.end() + 40] if tail else ""):
            if s == 0 and other != gid and other in items:
                return " ".join(m.group(0).lower().split()), other
            break
    for m in _PHRASE_KO.finditer(text):
        if _negated(text, m.end(), True):
            continue
        lo = max(0, m.start() - _WINDOW)
        for _s, _e, other in _refs(text[lo:m.end() + _WINDOW]):
            if other != gid and other in items:
                return m.group(0), other
    return None


def _lines(meta: dict[str, Any], mover: str, owner: str) -> "list[tuple[str, str]]":
    """[(where, line)] of the words that are read for a phrase: the open lines of next, the open step status lines, the newest timeline lines the item's own mover wrote."""
    out: list[tuple[str, str]] = []
    for st in _steps.open_in_line_order(_steps.view(meta, keeper=owner)):
        out += [("a step", ln) for ln in str(st.get("text") or "").splitlines() if ln.strip()]
    out += [("a work line", str(ln.get("text") or "")) for ln in _work.open_lines(meta) if str(ln.get("text") or "").strip()]
    mine = [e for e in _timeline.entries(meta) if _ac._norm(e["by"]) == _ac._norm(mover)]
    out += [("a timeline line", e["text"]) for e in mine[-TIMELINE_LINES:]]
    return out


def _is_wait(line: str) -> bool:
    try:
        hits, _broad = _mg.wait_lines(line)
    except Exception:  # noqa: BLE001
        hits = []
    return bool(hits or _WAIT_STEP.search(line) or _we._KO_WAIT.search(line))


def _closed_done(it: dict[str, Any]) -> float:
    """The time an item was completed with outcome done, 0 when it is open or closed another way."""
    meta = it.get("metadata") if isinstance(it.get("metadata"), dict) else {}
    if it.get("status") != "completed" or str(meta.get("outcome") or "done").lower() != "done":
        return 0.0
    try:
        return float(it.get("state_updated") or it.get("updated") or 0)
    except (TypeError, ValueError):
        return 0.0


def _state_of(it: dict[str, Any]) -> str:
    meta = it.get("metadata") if isinstance(it.get("metadata"), dict) else {}
    if it.get("status") == "completed":
        return f"completed ({str(meta.get('outcome') or 'done')}) {_ac._stamp(_closed_at(it))}"
    return "still open"


def _closed_at(it: dict[str, Any]) -> float:
    try:
        return float(it.get("state_updated") or it.get("updated") or 0)
    except (TypeError, ValueError):
        return 0.0


def _key(kind: str, other: str, phrase: str) -> str:
    return hashlib.sha1(f"{kind}|{other}|{phrase}".encode("utf-8")).hexdigest()[:10]


def _finding(kind: str, gid: str, it: dict[str, Any], mover: str, where: str, line: str, other: str, items: dict[str, dict[str, Any]], phrase: str) -> dict[str, Any]:
    oth = items[other]
    state = _state_of(oth)
    return {"kind": kind, "gid": gid, "id": _gh.shown(gid), "project": (it.get("metadata") or {}).get("project", ""), "mover": mover, "other": other, "other_id": _gh.shown(other),
            "other_state": state, "phrase": phrase, "where": where, "line": _ac._clip(line, 140), "key": _key(kind, other, phrase),
            "detail": f"{where} says \"{_ac._clip(line, 140)}\": {_gh.shown(other)} is {state}"}


def folded_findings(items: dict[str, dict[str, Any]], now: float, queue: "dict[str, str] | None" = None, front: Any = None) -> list[dict[str, Any]]:
    """The folded / done-elsewhere findings over the open items whose mover is a session, in id order (at most one per item and named item). An item that cannot be read is left out.
    `front(name, project)` says who is a front agent: such a mover is left alone. Gates as the idle mover's tell reads them: an item the board shows waiting, held or queued behind another is left alone, except that a parked item with a folded phrase is still read."""
    out: list[dict[str, Any]] = []
    for gid in sorted(items, key=_ac._num):
        if items[gid].get("status") != "open":
            continue
        try:
            it, meta, after_open, mover = _ac._item_view(items, gid)
            if _ac._no_session(mover) or (front is not None and front(mover, str(meta.get("project") or ""))):
                continue      # no tell to a front agent: the owner's own agent
            on_agent = _silence.reading(it, mover, after_open, now, (queue or {}).get(gid, "")) == "agent" and not _wt.is_parked(it)
            parked = _wt.is_parked(it)
            if not on_agent and not parked:
                continue
            lines = _lines(meta, mover, str(meta.get("owner") or ""))
            seen: set[str] = set()
            for where, line in lines:
                hit = _folded_in(line, gid, items)
                if hit and hit[1] not in seen:
                    seen.add(hit[1])
                    out.append(_finding(FOLDED, gid, it, mover, where, line, hit[1], items, hit[0]))
            if not on_agent:
                continue
            base = _act.at(it) or float(it.get("written_at") or 0)
            for where, line in lines:
                if where != "a step" or _is_wait(line):
                    continue
                for _s, _e, other in _refs(_plain(line)):
                    done = _closed_done(items.get(other) or {})
                    if other != gid and other not in seen and done and done > base:
                        seen.add(other)
                        out.append(_finding(DONE_ELSEWHERE, gid, it, mover, where, line, other, items, "step names " + _gh.shown(other)))
        except Exception:  # noqa: BLE001
            continue
    return out
