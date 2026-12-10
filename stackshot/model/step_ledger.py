"""step_ledger.py — which line of next each open step is, by the step's number, through one update.

A step's number is its slot in the stored checklist (steps.py), and its line of next is the one `steps.view` lines it up with: of the open steps that read the same, the k-th in slot order is the k-th
line that reads so. Two open steps may read the same (one line written by two sessions, or twice by one). A write that finds a step's line again by its words once it has changed next (the first line that
reads the same) may take the other one's: the step named keeps a line that is not its own, and the other loses its own, so it changes writer, place or state. The ledger keeps, through the update, for
each line of next the number of the step it is (None for a line the write adds), so a reword, a mark and the next the server builds reach the step's own line, and the checklist the write leaves is lined up
with next by number, never by words.

The one place lines are matched by their words is a line the write adds: a line of a next the caller sends (or one the server put back for it) is the open step of the sender's own whose line that write
replaced and that reads the same, the first such in line order; never a step of another session's, whose lines a write keeps, and never a step the call marks. A line that is none of them and reads as a step
of the sender's that the call marks is that step's line, sent again: it leaves with the step (`final`).

What steps.view reads back holds one pairing only: in each set of open steps that read the same, slot order is line order. `store` puts the lines of such a set in that order, each with its words and its
writer, so view reads every step with its own line; where the steps a write leaves do not follow that order (a next sent with the sender's copy before another session's), two copies trade places, never
writers. Each step checks that the lines it reads are the lines it kept (`fits`): a write it did not see (a hook that stands in for one, a write that knows nothing of it) ends the ledger, and the update
then lines the steps up by their words, as it did before the ledger. Pure functions on the metadata dict and steps.view's list."""
from __future__ import annotations

from typing import Any, Callable

from stackshot.model import nextlines as _nl
from stackshot.model import steps as _steps

Rows = list[tuple[str, str]]
Ids = list["int | None"]


class Ledger:
    """The lines of next as the update has them (`rows`, as nextlines.resolve gives them) and for each the number of the step it is (`ids`), from the checklist `steps` (steps.view of the item before the
    write, each open step with its line). `live` is false once anything did not match: every method then says so (None, False, {}) and the caller does what it did before the ledger."""

    def __init__(self, meta: dict[str, Any] | None, steps: list[dict[str, Any]], keeper: str, live: bool = True) -> None:
        self.keeper = keeper
        self.rows: Rows = _nl.resolve(meta or {}, keeper)
        self.ids: Ids = [None] * len(self.rows)
        for i in _steps.open_order(steps):
            j = steps[i].get(_steps.LINE)
            if j is not None and 0 <= j < len(self.ids) and self.ids[j] is None:
                self.ids[j] = i
        self.live = live and all(i is not None for i in self.ids)      # view makes every line of next a step: one that is none is a list not made by view

    def fits(self, meta: dict[str, Any]) -> bool:
        """Are the lines of `meta` the ledger's? A ledger that once does not fit stays off."""
        if self.live and _nl.resolve(meta, self.keeper) != self.rows:
            self.live = False
        return self.live

    def row_of(self, i: int) -> int | None:
        return self.ids.index(i) if i in self.ids else None

    def reword(self, meta: dict[str, Any], i: int, text: str) -> bool:
        """Step `i`'s line of next takes the words `text`, where it stands, its writer kept. → False when the ledger cannot say which line it is (the caller finds it by its words)."""
        j = self.row_of(i) if self.fits(meta) else None
        if j is None or not _nl.reword_at(meta, j, text, self.keeper):
            self.live = False
            return False
        self.rows = _nl.resolve(meta, self.keeper)
        return True

    def anchors(self, steps: list[dict[str, Any]], text: str, own: Callable[[str], bool], marked: set[int], placed: dict[int, list[str]]) -> list[tuple[str, int] | None] | None:
        """Where each line of `text`, a next the server built from the open steps (steps.standing, with `placed` the lines put where a step stood, and the lines it adds after them), goes among the lines
        of next (nextlines.write's anchors): an open step of the sender's own (`own`) that the call does not mark is its own line, kept in its place; a line of `placed` goes where its step's line stands;
        any other line after the one before it. The text is read in order against those lines, each taken once. None when the ledger is off."""
        if not self.live:
            return None
        seq: list[tuple[str, tuple[str, int]]] = []
        for i in _steps.open_order(steps):
            j = self.row_of(i)
            if j is None:
                continue
            if i in placed:
                seq += [(ln, ("at", j)) for ln in placed[i]]
            elif own(str(steps[i].get("writer") or "")) and i not in marked:
                seq.append((steps[i]["text"], ("keep", j)))
        out: list[tuple[str, int] | None] = []
        p = 0
        for ln in _nl.split(text):
            q = next((q for q in range(p, len(seq)) if seq[q][0] == ln), None)
            out.append(None if q is None else seq[q][1])
            p = p if q is None else q + 1
        return out

    def put_kw(self, meta: dict[str, Any], anchors: list[tuple[str, int] | None] | None = None) -> dict[str, Any]:
        """The keyword arguments of a write of next to `meta` (nextlines.write): the anchors, and a `track` it fills. {} when the ledger is off."""
        if not self.fits(meta):
            return {}
        return {"track": {}, **({"anchors": anchors} if anchors is not None else {})}

    def after(self, meta: dict[str, Any], kw: dict[str, Any], steps: list[dict[str, Any]], marked: set[int], noop: bool) -> tuple[Rows, Ids] | None:
        """(the lines of `meta` once a write with `kw` (put_kw's) put next there, the number of the step each is), or None. A line the write kept is the step it was; a line it added is the open step of
        the sender's whose line it replaced (one the call does not mark) that reads the same, the first such in line order, else a new step. `noop`: the write had nothing to write."""
        if not self.live or "track" not in kw:
            return None
        rows = _nl.resolve(meta, self.keeper)
        trk = kw["track"]
        if "rows" not in trk:
            return (rows, list(self.ids)) if noop and rows == self.rows else None
        if trk["rows"] != rows or len(trk["from"]) != len(rows):
            return None
        ids: Ids = [None if f is None else self.ids[f] for f in trk["from"]]
        kept = set(ids)
        pool = [i for i in _steps.open_order(steps) if i in self.ids and i not in kept and i not in marked]      # the sender's steps whose lines the write replaced, in line order
        for j, i in enumerate(ids):
            if i is None:
                k = _steps.key(rows[j][0])
                hit = next((x for x in pool if _steps.key(steps[x]["text"]) == k), None)
                if hit is not None:
                    pool.remove(hit)
                    ids[j] = hit
        return rows, ids

    def wrote(self, meta: dict[str, Any], kw: dict[str, Any], steps: list[dict[str, Any]], marked: set[int], noop: bool) -> None:
        """The write of next with `kw` was made on `meta` itself: the ledger follows it (`after`), or is off."""
        got = self.after(meta, kw, steps, marked, noop)
        if got is None:
            self.live = False
        else:
            self.rows, self.ids = got

    def lifted(self, meta: dict[str, Any]) -> None:
        """The ask lifted out of next (nextlines.lift_first): the one line it took leaves the ledger with its step's number; anything else ends the ledger."""
        if not self.live:
            return
        rows = _nl.resolve(meta, self.keeper)
        if rows == self.rows:
            return
        k = next((k for k in range(len(self.rows)) if self.rows[:k] + self.rows[k + 1:] == rows), None) if len(rows) == len(self.rows) - 1 else None
        if k is None:
            self.live = False
            return
        del self.rows[k], self.ids[k]

    def final(self, meta: dict[str, Any], steps: list[dict[str, Any]], marked: list[int], again: list[int] | None = None) -> tuple[Rows, Ids] | None:
        """(the lines next keeps once the steps `marked` (done or dropped) leave it, the number of the step each is), or None when the ledger is off (_cut)."""
        return _cut((self.rows, self.ids), steps, marked, again) if self.fits(meta) else None

    def moved(self, meta: dict[str, Any], kw: dict[str, Any], steps: list[dict[str, Any]], done: list[int], dropped: list[int], noop: bool) -> tuple[list[tuple[int, str]], list[str]] | None:
        """`moves` of a dry run: the write with `kw` (put_kw's) put on `meta`, a copy, then the marked steps' lines taken out. None when the ledger cannot follow it. The ledger itself is left as it was."""
        got = self.after(meta, kw, steps, {*done, *dropped}, noop)
        return None if got is None else moves(steps, done, dropped, _cut(got, steps, [*done, *dropped]))


def _cut(got: tuple[Rows, Ids], steps: list[dict[str, Any]], marked: list[int], again: list[int] | None = None) -> tuple[Rows, Ids]:
    """`got` with the lines of the steps `marked` (done or dropped) taken out. A marked step's line leaves by its number. A line the write added that is no step's and reads as a step of the sender's the
    call marks (its line replaced by the write) is that step's line sent again: one such line leaves for each such step of `again` (default: all of `marked`; a next the server built from the open
    steps holds no marked step's line, so none of its lines is one sent again)."""
    rows, ids = list(got[0]), list(got[1])
    gone = set(marked)
    back = gone if again is None else set(again)
    for i in [i for i in _steps.open_order(steps) if i in back and i not in ids]:
        k = _steps.key(steps[i]["text"])
        j = next((j for j, x in enumerate(ids) if x is None and _steps.key(rows[j][0]) == k), None)
        if j is not None:
            del rows[j], ids[j]
    keep = [j for j, i in enumerate(ids) if i not in gone]
    return [rows[j] for j in keep], [ids[j] for j in keep]


def text_of(rows: Rows) -> str:
    return "\n".join(e for e, _w in rows)


def lined(got: tuple[Rows, Ids]) -> dict[int, int]:
    """{step number: the position of its line} of `final`'s lines: what steps.apply lines the open steps up with."""
    return {i: j for j, i in enumerate(got[1]) if i is not None}


def moves(steps: list[dict[str, Any]], done: list[int], dropped: list[int], got: tuple[Rows, Ids]) -> tuple[list[tuple[int, str]], list[str]]:
    """next_rules.moves by number: ([(number, text)] of the open steps that leave next, in line order, not counting the ones marked done; [the lines that are no step's]) for `final`'s lines."""
    has = set(got[1])
    leaving = [(i, steps[i]["text"]) for i in _steps.open_order(steps) if i not in done and (i in dropped or i not in has)]
    return leaving, [e for (e, _w), i in zip(*got) if i is None]


def store(meta: dict[str, Any], got: tuple[Rows, Ids], old: list[dict[str, Any]], new: list[dict[str, Any]], keeper: str) -> None:
    """Put `final`'s lines on `meta` once steps.apply made the checklist `new` of them (`old` the checklist it started from: a line that is no step's is a new step, at the end in the order of the lines).
    In each set of open steps that read the same, the lines are put in the steps' slot order, each with its words and writer, so steps.view reads each step with its own line; when view would still read
    another pairing (a member a bare step holds), the lines stay in the order the write left them. Next is left as it is when no line changed."""
    rows, ids = got
    place: dict[int, int] = {}
    add = iter(range(len(old), len(new)))
    for j, i in enumerate(ids):
        place[i if i is not None else next(add, -1)] = j
    canon = list(rows)
    if len(new) == len(old) + sum(1 for i in ids if i is None) and -1 not in place:
        groups: dict[str, list[int]] = {}
        for s in sorted(place):
            groups.setdefault(_steps.key(rows[place[s]][0]), []).append(s)
        want: dict[int, int] = {}
        for slots in groups.values():
            for s, j in zip(slots, sorted(place[s] for s in slots)):
                canon[j] = rows[place[s]]
                want[s] = j
        if canon != rows and not _reads(meta, keeper, new, canon, want):
            canon = list(rows)
    if canon != _nl.resolve(meta, keeper):
        _nl.set_rows(meta, canon)


def _reads(meta: dict[str, Any], keeper: str, steps: list[dict[str, Any]], rows: Rows, place: dict[int, int]) -> bool:
    """Does steps.view, of `meta` with the checklist `steps` and the lines `rows`, read each step of `place` with the line it names, and no line as a step beside them?"""
    probe = {**meta, "steps": _steps.stored(steps)}
    _nl.set_rows(probe, rows)
    v, at = _steps.view_rows(probe, keeper=keeper)
    return len(v) == len(steps) and all(at[s] == j for s, j in place.items())
