"""panel_timeline.py — the item brief's timeline: what an item went through, from its sentences and its checklist. Pure: the item's rows in, the rows to draw out; the store's history is not read.

A row is one of the sentences the item's writers recorded (model/timeline.py) or one of the owner's answers: a decision (Board.decision_rows) or his Done on a step of his. A finished step is a row (its first line) only when it
was finished before the item's first sentence, so an item older than its sentences has no hole, and one with none shows every finished step, in the order the item page draws them (model/steps.py drawn_order). A dropped step and an
open one are not rows: the detail view keeps them. An answer that the step it ticked shows whole (`<question> → <answer>`) is that step's row alone."""
from __future__ import annotations

import datetime
from typing import Any

from stackshot.model import actor_names as _actors, owner_steps as _os, steps as _steps, timeline as _timeline
from stackshot.web import wait_words as _ww
from stackshot.model.answer_code import AnswerKind

LAST = 3      # a closed item shows its first row and this many at the end


def _shows(step: dict[str, Any], answer: dict[str, Any]) -> bool:
    """Is `step` the one `answer` ticked, with all of the answer after its arrow? Typed words the step cuts are not all there."""
    choice, text = _steps.clean(answer.get("choice")), _steps.clean(answer.get("text"))
    if not (choice or 0 < len(text) <= _os.WORDS_MAX) or not step.get("at") or abs(float(step["at"]) - float(answer.get("ts") or 0)) >= 1:
        return False
    return _steps.first_line(step["text"]).endswith(_steps.key(_os.ARROW + _os.answer_words(choice, text)))


def rows(checklist: list[dict[str, Any]], meta: dict[str, Any] | None = None, answers: list[dict[str, Any]] | None = None) -> list[tuple[str, float | None]]:
    """(the words, when) of each thing that happened, oldest first. `checklist` is steps.drawn_order's, `meta` the item's metadata (its sentences), `answers` the owner's recorded answers: his Done on
    a step of his is the step it finished, which carries the answer's time."""
    said = _timeline.entries(meta)
    decisions = [a for a in answers or [] if a.get("kind") == AnswerKind.DECISION and isinstance(a.get("ts"), (int, float))]
    ticked = [float(a["ts"]) for a in decisions if any(x["status"] == _steps.DONE and _shows(x, a) for x in checklist)]
    answered = ticked + [float(a["ts"]) for a in decisions if a.get("step")]
    first = min((e["at"] for e in said), default=None)
    out: list[tuple[str, float | None]] = []
    for x in checklist:
        at = float(x["at"]) if x.get("at") else None
        if x["status"] == _steps.DONE:
            if first is not None and at is not None and at >= first and not any(abs(at - t) < 1 for t in answered):
                continue      # the sentences tell what happened from the first of them on
        elif x["status"] != "decided" or any(abs((at or 0) - t) < 1 for t in ticked):
            continue
        if words := _actors.text(_steps.first_line(_ww.step(x["text"]))):      # the server's own wait step in the reader's language, as the item page words it
            out.append((words, at))
    for e in said:      # each sentence goes before the first row that is later than it
        i = next((i for i, (_, at) in enumerate(out) if at is not None and at > e["at"]), len(out))
        out.insert(i, (_actors.text(e["text"]), e["at"]))
    return out


class Raw(str):
    """A row's words that are drawn markup already (the files of a comment): the brief draws them as they are, not as a markdown line."""


def with_files(all_rows: list, extra: list[tuple[float, Raw]]) -> list:
    """`all_rows` with each (when, markup) of `extra` put before the first row that is later than it: a comment with files is a row, so its image is in the timeline."""
    out = list(all_rows)
    for at, words in sorted(extra, key=lambda x: x[0]):
        out.insert(next((i for i, (_, t) in enumerate(out) if t is not None and t > at), len(out)), (words, at))
    return out


def folded(all_rows: list, closed: bool) -> tuple[list, list, list]:
    """(rows shown above the fold, rows folded away, rows shown under it). An open item shows its newest row and folds the earlier ones; a closed one shows its first and its last three and folds the middle."""
    if not closed:
        return [], all_rows[:-1], all_rows[-1:]
    if len(all_rows) <= LAST + 1:
        return [], [], all_rows
    return all_rows[:1], all_rows[1:-LAST], all_rows[-LAST:]


def when(ts: float | None, now: datetime.datetime) -> str:
    """The time of a row of today, as 05:48; of any other day its date, as 3/2. "" when the row has no time."""
    if not ts:
        return ""
    t = datetime.datetime.fromtimestamp(ts, now.tzinfo)
    return t.strftime("%H:%M") if t.date() == now.date() else f"{t.month}/{t.day}"
