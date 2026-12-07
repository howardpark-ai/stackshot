#!/usr/bin/env python3
"""tools/scrub_step.py: replace the text of a dropped or done checklist line on an item, so a value typed into it by mistake (a password, a token) is gone from the item.

    python3 tools/scrub_step.py --board B --item 12 --line 3                          # a dry run (the default): what would change; writes nothing
    python3 tools/scrub_step.py --board B --item 12 --line 3 --dry-run                # the same, said out loud
    python3 tools/scrub_step.py --board B --item 12 --line 3 --line 5 --apply        # each named line's whole text becomes `[removed]`
    python3 tools/scrub_step.py --board B --item 12 --line 3 --replace "[scrubbed]" --apply
    python3 tools/scrub_step.py --board B --item 12 --line 3 --match "<literal text>" --apply     # only that text inside the line is replaced, the rest of the line stays

Why it exists: `update` refuses to reword, mark or drop a line that is already dropped, so a value that was written into a checklist (`next`) line and dropped later stays readable on the item. This is the tool for
that case. It is an operator tool run on the host that holds the board's data, not an MCP tool, and it takes no argument from an agent.

A board is named by `--board` as the path of its stackshot.toml, as the name of a folder of `[board_create] boards_dir` (`--boards-dir` to say another) or as the first board's own name (the same naming as
tools/move_item.py). `--item` is the item's number as the board shows it; `--line K` is the position in the checklist as `get` lists it (1-based; repeatable). `--replace` is the new text (default `[removed]`).
`--match` takes a literal substring, not a pattern, and replaces every occurrence of it inside each named line (it needs `--line`).

What it does, per named line:
  * only a DROPPED or DONE line is scrubbed. An open line is refused (it is edited through `update`), and so is a line the checklist does not have. One refused line stops the run: nothing is written.
  * only the line's text, and the text of its status tag when it has one (a tag says where the step's session is with it and may quote the line), change: the whole text becomes the replacement, or with `--match` the
    literal is replaced in both. Who marked it, its state, its time, the tag's own state and time, its place in the checklist and every other part of the item stay as they were; the item's `updated` time is not moved.
  * a line that already holds the new text (no `--match`) or holds no match (`--match`) is "nothing to do": a second run writes nothing.
  * the item gets one History line, `step scrubbed: line 3 (by <operating-system user>)`. The old text is never written there, and never printed or backed up by this tool; the tool writes no log of its own.
    The item keeps only its newest 8 History lines, so an older scrub note ages out as later lines come.

Dry run is the default and prints, per line, its number, state, its length before and after and (with `--match`) how many matches it holds: counts only, never the line. `--apply` writes, holding the item lock
(`<state>/item.lock`, the same flock the server's writes take; it holds nothing out when the server runs with `[locks] cross_process = false`, so stop writes to the board first in that case); it waits a few seconds
for it and, if it is still held, writes nothing and says how to retry. The item is read under the lock, never before it. After the write it reads the item back and prints `read-back: OK` or the number of
differences from what was meant (a count, never a text). With `--match` it also counts the literal in the stored file, the whole item over: `read-back: OK (literal left: 0)`. Anywhere left is a failure (exit 1;
the write has happened, and the run says so and does not call itself a scrub) and the places are named by field path (a field name the tool knows or a list index; any key that is data shows as `<key>`), never
by text. Without `--match` the old text of each line and tag is looked for the same way and a place left is reported, not failed. An empty `--match` is refused (exit 2).

Exit 0 when everything asked was scrubbed, was nothing to do, or only a dry run; 1 when a line was refused or the read-back found a difference or a literal left; 2 for a board, an item or an argument that cannot
be used, or an item lock that could not be taken.

Not done here: a secret already in the git history of a board's store is not touched (earlier versions of the item's file hold the old text). This tool does not rewrite git; the run prints a reminder."""
from __future__ import annotations

import argparse
import contextlib
import copy
import fcntl
import getpass
import json
import os
import sys
import time
from pathlib import Path
from typing import Any, Iterator

ROOT = Path(__file__).resolve().parent.parent
for _p in (str(ROOT), str(ROOT / "tools")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import move_item as M                                  # noqa: E402  (board naming, item numbers, the item reader: one copy of each)
from stackshot.core import store as _cstore            # noqa: E402
from stackshot.model import steps as _steps            # noqa: E402
from stackshot.waits import quiet as _quiet            # noqa: E402

DEFAULT_REPLACE = "[removed]"
LOCK_WAIT_S = 10.0


class ScrubError(Exception):
    """A board, an item or an argument that cannot be used: the message is what the operator is told."""


# ----------------------------------------------------------------------------- the lock
@contextlib.contextmanager
def item_lock(board: M.Board, wait_s: float = LOCK_WAIT_S, retry: str = "") -> Iterator[None]:
    """The board's item lock (`<state>/item.lock`, the file the server's writes lock on), taken without blocking for ever: held by another process past `wait_s` → ScrubError saying how to retry."""
    path = board.state / "item.lock"
    path.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(path, os.O_RDONLY | os.O_CREAT, 0o644)
    try:
        end = time.monotonic() + wait_s
        while True:
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except OSError:
                if time.monotonic() >= end:
                    raise ScrubError(f"the item lock of {board.name} is held by another process (a write of the board in progress): nothing was written; run the same command again in a minute" + (f": {retry}" if retry else ""))
                time.sleep(0.1)
        try:
            yield
        finally:
            with contextlib.suppress(OSError):
                fcntl.flock(fd, fcntl.LOCK_UN)
    finally:
        os.close(fd)


# ----------------------------------------------------------------------------- the checklist
def raw_steps(item: dict[str, Any]) -> list[dict[str, Any]]:
    m = item.get("metadata")
    s = m.get("steps") if isinstance(m, dict) else None
    return s if isinstance(s, list) else []


def line_table(item: dict[str, Any]) -> list[tuple[str, int | None]]:
    """The checklist as `get` lists it: (state as stored, index in metadata.steps) per line, 1-based by position. A line `get` shows that has no stored step of its own (a line of next no stored step reads
    as) has no index, and a stored open step whose line is gone from next, which `get` shows as dropped, keeps its stored state `open`: neither is scrubbed here."""
    meta = M.meta_of(item)
    raw = raw_steps(item)
    valid_ix = [k for k, s in enumerate(raw) if _steps._valid([s])]
    shown = _steps.view(meta, closed=item.get("status") == "completed")
    out: list[tuple[str, int | None]] = []
    for i, _x in enumerate(shown):
        if i < len(valid_ix):
            out.append((str(raw[valid_ix[i]].get("status")), valid_ix[i]))
        else:
            out.append((_steps.OPEN, None))
    return out


# ----------------------------------------------------------------------------- counting, never showing
KNOWN = frozenset("""id gid subject description status updated state_updated confirmed activity metadata steps text by at tag state ts of next next_by mover project owner said answers q a
front_quiet log outcome reason outcome_text needs contact observers ask options until wake hold after wait_kind wait_anchor wait_event waits check watch step_proof step_lines draft moved_to moved_from
comments links files anchors parties""".split())      # the field names of an item the tool itself knows: any other key is data and is never named


def walk(node: Any, path: str = "", hide: tuple[str, ...] = ()) -> Iterator[tuple[str, str]]:
    """(field path, string) of every string value and key of the item. A path segment is a list index or a field name from KNOWN; a key that is data (any other, or one holding a text in `hide`) is `<key>`."""
    if isinstance(node, dict):
        for k, v in node.items():
            sub = f"{path}.{k}" if isinstance(k, str) and k in KNOWN and not any(h in k for h in hide) else f"{path}.<key>"
            if isinstance(k, str):
                yield sub + "(key)", k
            yield from walk(v, sub, hide)
    elif isinstance(node, list):
        for i, v in enumerate(node):
            yield from walk(v, f"{path}[{i}]", hide)
    elif isinstance(node, str):
        yield path, node


def places_of(item: dict[str, Any], literal: str, raw_text: str) -> list[str]:
    """The field paths of the item in which `literal` still occurs (one entry per place, so the count is the number of places), and `raw file` when it occurs in the stored file but in no value (an escaped form)."""
    hits = sorted(p for p, s in walk(item, hide=(literal,)) if literal in s)
    if not hits and (raw_text.count(literal) or raw_text.count(json.dumps(literal, ensure_ascii=False)[1:-1])):
        hits = ["raw file"]
    return hits


def diff_count(a: Any, b: Any) -> int:
    """How many places differ between two JSON values (a count, never a value)."""
    if isinstance(a, dict) and isinstance(b, dict):
        return sum(diff_count(a.get(k), b.get(k)) for k in set(a) | set(b))
    if isinstance(a, list) and isinstance(b, list):
        return sum(diff_count(x, y) for x, y in zip(a, b)) + abs(len(a) - len(b))
    return 0 if a == b and type(a) is type(b) else 1


# ----------------------------------------------------------------------------- the plan
class Row:
    def __init__(self, n: int, state: str, ix: int | None):
        self.n, self.state, self.ix = n, state, ix
        self.kind = "scrub"          # scrub | nothing | refused
        self.why = ""
        self.before = self.after = 0
        self.matches = 0
        self.new_text = ""
        self.old_text = ""
        self.tag_old: str | None = None      # the text of the line's status tag, when it has one
        self.tag_new = ""


def plan(item: dict[str, Any], lines: list[int], replace: str, match: str) -> list[Row]:
    table = line_table(item)
    raw = raw_steps(item)
    rows: list[Row] = []
    for n in sorted(set(lines)):
        if not 1 <= n <= len(table):
            r = Row(n, "-", None)
            r.kind, r.why = "refused", f"there is no line {n}; the checklist has {len(table)}"
            rows.append(r)
            continue
        state, ix = table[n - 1]
        r = Row(n, state, ix)
        rows.append(r)
        if state == _steps.OPEN or ix is None:
            r.kind, r.why = "refused", "an open line is edited through update, not scrubbed here" if ix is not None else "this line has no stored step of its own (it is a line of next that no step is stored for): edit it through update"
            continue
        r.old_text = str(raw[ix].get("text") or "")
        r.before = len(r.old_text)
        tag = raw[ix].get("tag")
        if isinstance(tag, dict) and isinstance(tag.get("text"), str):
            r.tag_old = tag["text"]
        if match:
            r.matches = r.old_text.count(match) + (r.tag_old.count(match) if r.tag_old is not None else 0)
            r.new_text = r.old_text.replace(match, replace)
            r.tag_new = r.tag_old.replace(match, replace) if r.tag_old is not None else ""
            if not r.matches:
                r.kind, r.why = "nothing", "the text is not in this line or its status tag (already scrubbed?)"
        else:
            r.new_text, r.tag_new = replace, replace
            if r.old_text == replace and (r.tag_old is None or r.tag_old == replace):
                r.kind, r.why = "nothing", "the line already holds the new text"
        r.after = len(r.new_text)
    return rows


def say(item_name: str, rows: list[Row], match: str, out, apply: bool = False) -> None:
    for r in rows:
        head = f"  {item_name} line {r.n} ({r.state})"
        if r.kind == "refused":
            out(f"{head}: REFUSED, {r.why}")
        elif r.kind == "nothing":
            out(f"{head}: nothing to do, {r.why}" + (f"; matches 0, length {r.before}" if match else ""))
        else:
            out(f"{head}: {'scrubbing' if apply else 'would scrub'}, length {r.before} -> {r.after}" + (f", matches {r.matches}" if match else ", the whole line") + (", its status tag too" if r.tag_old is not None else ""))


def history_line(rows: list[Row], who: str) -> str:
    nums = ", ".join(str(r.n) for r in rows)
    return f"step scrubbed: line{'s' if len(rows) > 1 else ''} {nums} (by {who or 'an operator'})"


def run(board: M.Board, item_arg: str, lines: list[int], replace: str, match: str, apply: bool, out=print, wait_s: float = LOCK_WAIT_S, who: str | None = None) -> int:
    if not lines:
        raise ScrubError("name the lines: --line K (repeatable; K is the position `get` lists in the checklist, 1-based)")
    if any(n < 1 for n in lines):
        raise ScrubError("--line takes positions from 1")
    if not replace.strip():
        raise ScrubError("--replace must not be empty")
    if match and match in replace:
        raise ScrubError("--replace holds the --match text: the text would stay in the item")
    gid = M.parse_item(board, item_arg)
    path = board.item_file(gid)
    shown = board.shown(gid)
    item = M.read_item(path)
    if item is None:
        raise ScrubError(f"no item {item_arg!r} on {board.name} (there is no readable {gid} in its store)")
    if who is None:
        try:
            who = getpass.getuser()
        except Exception:  # noqa: BLE001
            who = os.environ.get("USER", "")
    mode = "whole line" if not match else "match"
    out(f"{'APPLY' if apply else 'DRY RUN'}: {board.name} {shown}: {len(set(lines))} line(s), {mode}")
    cmd = f"python3 tools/scrub_step.py --board {board.name} --item {item_arg} " + " ".join(f"--line {n}" for n in sorted(set(lines))) + (" --match <the text>" if match else "") + " --apply"
    if not apply:
        rows = plan(item, lines, replace, match)
        say(shown, rows, match, out)
        out("dry run: nothing was written; --apply scrubs the lines that say would scrub" if any(r.kind == "scrub" for r in rows) else "dry run: nothing was written")
        return 1 if any(r.kind == "refused" for r in rows) else 0
    with item_lock(board, wait_s, retry=cmd):
        item = M.read_item(path)                      # read again under the lock: a write before it is not lost
        if item is None:
            raise ScrubError(f"{shown} could not be read under the lock")
        rows = plan(item, lines, replace, match)
        say(shown, rows, match, out, apply=True)
        todo = [r for r in rows if r.kind == "scrub"]
        if any(r.kind == "refused" for r in rows):
            out("refused: one line cannot be scrubbed, so nothing was written")
            return 1
        if not todo:
            out("nothing to do: nothing was written")
            return 0
        new = copy.deepcopy(item)
        nraw = raw_steps(new)
        for r in todo:
            assert r.ix is not None
            nraw[r.ix]["text"] = r.new_text
            if r.tag_old is not None:
                nraw[r.ix]["tag"]["text"] = r.tag_new           # the tag's state and time stay
        meta = new.setdefault("metadata", {})
        _quiet.note(meta, time.time(), history_line(todo, who))
        _cstore._write_item(path, new)
        raw_text = path.read_text(encoding="utf-8")
        back = M.read_item(path) or {}
        bad = diff_count(new, back)
        left: list[str] = []
        if match:
            left = places_of(back, match, raw_text)
        olds = {t for r in todo if not match for t in (r.old_text, r.tag_old or "") if t and t != replace}
        elsewhere = sorted(p for o in olds for p in places_of(back, o, raw_text))
        bits = [f"{bad} difference(s) from what was meant"] if bad else []
        if match:
            bits.append(f"literal left: {len(left)}" + (f" ({', '.join(left)})" if left else ""))
        if bad or left:
            out("read-back: FAILED: " + "; ".join(bits))
            out("the write happened (the lines were replaced) but the read-back FAILED: look at the item before anything else; this run is not a clean scrub")
            return 1
        out("read-back: OK" + (" (literal left: 0)" if match else ""))
        if elsewhere:
            out(f"note: the old text of a line or its tag also occurs in {len(elsewhere)} other place(s) of the item ({', '.join(elsewhere)}); rerun with --match to remove it there")
        out(f"scrubbed {len(todo)} line(s); a History line says so and never holds the old text")
        out("reminder: the store's own git history may still hold earlier versions of this item's file; this tool does not rewrite it")
        return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Replace the text of a dropped or done checklist line on an item (docs/front-door.md, *Scrubbing a checklist line*).")
    ap.add_argument("--board", required=True, help="the board: its config's path, a folder of the boards folder, or the first board's name")
    ap.add_argument("--item", required=True, metavar="N", help="the item: a plain number, a number with a leading hash sign, the board name and a number joined by a hash sign, or the store's letter and number")
    ap.add_argument("--line", action="append", type=int, default=[], metavar="K", help="a line of the checklist as `get` lists it, 1-based (repeatable)")
    ap.add_argument("--replace", default=DEFAULT_REPLACE, help=f"the new text (default {DEFAULT_REPLACE})")
    ap.add_argument("--match", default=None, help="a literal substring: replace only it, inside each named line, not the whole line")
    ap.add_argument("--boards-dir", default="", help="the folder of the boards (default: [board_create] boards_dir)")
    mode = ap.add_mutually_exclusive_group()
    mode.add_argument("--dry-run", action="store_true", help="print what would change and write nothing (the default)")
    mode.add_argument("--apply", action="store_true", help="scrub them")
    try:
        a = ap.parse_args(argv)
    except SystemExit as e:
        return 2 if e.code else 0
    try:
        board = M.resolve_board(a.board, a.boards_dir)
        if a.match is not None and not a.match:
            raise ScrubError("--match is empty: an empty text matches everywhere; name the text, or leave --match off to replace the whole line")
        return run(board, a.item, a.line, a.replace, a.match or "", a.apply)
    except (ScrubError, M.MoveError) as e:
        print(f"scrub_step: {e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
