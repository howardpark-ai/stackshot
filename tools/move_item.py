#!/usr/bin/env python3
"""tools/move_item.py: move items from one board to another and leave a forwarding stub on each old number.

    python3 tools/move_item.py --from-board A --to-board B --item 12 --item 31            # a dry run: what would move, to which number; writes nothing
    python3 tools/move_item.py --from-board A --to-board B --all-open --done-within-days 14 --apply
    python3 tools/move_item.py --from-board A --to-board B --project projects/name                  # a whole project: its open items (the page and its sub-pages), one command, dry run by default

A board is a store of its own (its config's [paths] store) behind one front-door name. A board is named by `--from-board` / `--to-board` as the path of its stackshot.toml, as the name of a
folder of `[board_create] boards_dir` (`<boards_dir>/<name>/stackshot.toml`, `--boards-dir` to say another), or as the first board's own name (the one the config the tool runs under
holds: STACKSHOT_CONFIG or ~/.config/stackshot/stackshot.toml). Any board to any board; nothing here names one.

What a move does, per item:
  * the item is copied to the target board under a new number there (the next number of the target's own counter; a target whose ids are GitHub issue numbers needs `--create-issues`, which
    makes one issue in the target's issues repo per item). The copy keeps everything the file holds: subject, description, steps (their state, mover and time), needs, next, contact, observers,
    the owner's recorded words (`said`, `answers`), the wait (until, after, wake, a wait list, a hold), the times (`updated`, `state_updated`, `confirmed`), the page key. The copy's
    `metadata.moved_from` names the old board, the old number and the old item's creation time (from the old store's git); its History has one line saying so.
  * the anchors scoped to the item follow it: the target's anchors.json gets an entry for the new number (and the page's own entry for an anchor the item waits on); the old entry loses the old number.
    An anchor entry of the item that has no readable url cannot follow, and the old anchors file is written without it: the run counts these, prints each one (secrets left out: no password or
    query string in a link, no long token-like text, no value under a key that names a secret) under `dropped anchors:` after the counts, and the dry run prints them too.
  * the old item is never deleted: it becomes a stub, completed with outcome `moved`, `metadata.moved_to` {board, id, url} and the one line `moved to` followed by the new board, the new number and a link as its reason and outcome text; its
    open steps are dropped, as a close drops them. The board's item page and the `get` tool show the stub.
  * a mention of an old item in the copy's text (the old board name or `board`, a hash sign and a number) reads as the new board and number when that item moved in the same run, and stays the old board's name and number otherwise, so a number never names another board's item.
    The owner's own words (`said`, `answers`) are never rewritten.
  * an open item and a completed one that closed in the last `--done-within-days` days (default 14) move; an older completed one stays. A test item stays. An item that waits on, or is superseded by, an
    item that does not move in the same run is refused (its wait could not name it on the other board): move both, or end the wait first. A page key the target does not hold is refused too (`--page OLD=NEW` maps one).
  * a stub is never copied again: a second run says "already moved" and writes nothing. A run that stopped between the copy and the stub finds its copy by `moved_from` and finishes the stub.
  * each number the target gives (with `--create-issues`, each issue made) is written to the target's `<state>/move_item_ledger.json` at once, before the next step. A run that stopped after taking
    numbers and before writing the copies finds them in the ledger and uses them again: it never makes a second issue for an item (an issue made but not yet in the target's map is put there).
    The ledger is the tool's own file; leave it where it is.
  * the names an item holds are copied unchanged: `mover`, `needs`, `contact`, `observers` and the actor that opens each open step line. The preflight prints `unlisted names:`, the open items to move whose
    value in one of those fields is neither an agent of the target (its project record), nor one of its human members, nor a bare uuid-shaped value (always listed); a completed item is only counted there.
    The list never blocks a run. `--map OLD=NEW` (repeatable) rewrites OLD to NEW in those fields and in step-line actors of the open items' copies (never on the old board's stub, never on a completed
    item); NEW must be an agent or a member of the target, else the run is refused (exit 2) before anything is read or written.
  * the counts line (`counts (after the move, if applied)` on a dry run) gives, for each board, the open items, the completed items and the stubs apart: a stub (a completed item that only points to where it went) is never counted as a completed or moved item.

A project (`--project KEY`, a page key such as `projects/name`) selects every open item filed on KEY or on a sub-page of it (`KEY/...`; `KEY-x` is not one), the completed ones that closed within `--done-within-days`
(default 14) and the stubs of the project that already went to the target (a second run says "already moved"). It combines with `--item`. The page key is kept as it is on the target; `--page KEY=NEW` files the project
on NEW and its sub-pages on `NEW/...`. A project moves whole or not at all: when the preflight fails or an item is refused, `--apply` writes nothing and exits 1.

The preflight is read-only and printed on every run, a dry run too. It checks that the target holds each page key of the selection (the project's own too), that no selected item waits on, or is superseded by, an item
that is not selected (the message names the items to add with `--item`), and that the old board has no open item on the project (or, for a hand-picked run, on the page of the selection) that the selection missed
(`missed:`; a warning on a hand-picked run). The run ends with one report block, the same on a dry run and an apply (a dry run's counts are what the apply would give): the open, completed and stub counts of both boards
before and after, the table old number -> new number, the dropped anchors, the refused items, `still on the old board:` with the open items of the project the run left, and the last line `read-back: OK` or the differences
(`read-back: not run` on a dry run).

Dry run is the default. `--apply` writes, holding the item lock and the anchors lock of both boards, and then reads every copy back: the same steps, anchors and answers, the same wait, and the stub on the old
number; it prints each item's counts before and after and the open, completed and stub counts of both boards. Exit 0 when everything asked was moved, skipped as moved already, or only a dry run; 1 when an item was
refused or a check failed; 2 for a board or an argument that cannot be used.

Each run writes a `move_start` and a `move_end` line to the access log (the ledger class at the end of this file; docs/access-log.md, *Item moves*)."""
from __future__ import annotations

import argparse
import contextlib
import copy
import fcntl
import getpass
import json
import os
import re
import sys
import time
import tomllib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterator

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from stackshot.core import board_names as _bn          # noqa: E402
from stackshot.core import config as _cfg              # noqa: E402
from stackshot.core import store as _cstore            # noqa: E402
from stackshot.core import members as _members        # noqa: E402
from stackshot.model import canvas_field as _cfield   # noqa: E402
from stackshot.model import nextlines as _nl          # noqa: E402
from stackshot.model import steps as _steps           # noqa: E402

DEFAULT_BOARDS_DIR = "~/.config/stackshot/boards"
DONE_DAYS = 14
DAY_S = 86400.0
BY = "move_item"                                       # the writer named on the steps the stub drops
CLOSE_KEYS = ("next", "next_by", "owner_step", "ask", "needs", "options", "after", "check", "watch_reason", "waiting", "wait_failed", "undelivered", "cap_ok", "wait_basis", "model_flags",
              "state", "step", "party", "chase", "supplies", "proof", "end", "expected_by", "expected_reason", "next_stale", "repark", "draft", "draft_closed", "draft_retired", "draft_answered",
              "step_proof", "step_lines", "item_sync_step", "item_sync_lead", "mover", "then", "wait_kind", "wait_anchor", "wait_event", "ask_by", "until", "wake", "hold", "hold_set", "wait_mode", "waits",
              "chases", "woke", "watch", "outcome_server")      # what a close takes off an item (service/update.py, at `if closing`): the stub is closed the same way
KEEP_WORDS = ("said", "answers")                       # the owner's own recorded words: copied as they are, never rewritten
WAIT_KEYS = ("wait_kind", "wait_anchor", "wait_event", "ask_by", "until", "wake", "hold", "hold_set", "wait_mode", "waits", "after", "cap_ok", "wait_basis", "mover", "then", "needs", "contact",
             "observers", "ask", "options", "next", "next_by", "state")      # what the read-back compares beside the steps


class MoveError(Exception):
    """A board or an argument that cannot be used: the message is what the operator is told."""


# ----------------------------------------------------------------------------- boards
@dataclass
class Board:
    name: str
    config: Path
    cfg: dict[str, Any]
    store: Path
    state: Path
    issue_ids: bool
    issue_letter: str
    local_letter: str
    board_url: str
    words: tuple[str, ...]      # the words an id of this board may be written with before the #

    def shown(self, gid: str) -> str:
        """The item as a person writes it: the board name, a hash sign and the number of an issue-numbered id, the store id after the hash sign for any other."""
        return f"{self.name}#{gid[1:]}" if gid[:1] == self.issue_letter and gid[1:].isdigit() else f"{self.name}#{gid}"

    def link(self, gid: str) -> str:
        href = gid[1:] if gid[:1] == self.issue_letter and gid[1:].isdigit() else gid
        from stackshot.github import ghsync as _gh      # the one writer of an item's address (ghsync.item_link)
        return _gh.item_address(_gh.board_root(self.board_url)[0], self.name, href)

    def item_file(self, gid: str) -> Path:
        return self.store / gid[0] / f"{gid[1:]}.json"

    @property
    def anchors_file(self) -> Path:
        return self.store / "anchors.json"

    @property
    def projects_file(self) -> Path:
        return self.store / "projects.json"


def _str_or(v: Any, default: str) -> str:
    return str(v).strip() if isinstance(v, str) and v.strip() else default


def _board_from(name: str, config: Path) -> Board:
    try:
        cfg = _cfg.load(Path(config))
    except (OSError, ValueError) as e:      # ValueError: a TOML error or a base the file includes that cannot be read
        raise MoveError(f"board {name!r}: its config {config} cannot be read ({e})")
    paths = cfg.get("paths") if isinstance(cfg.get("paths"), dict) else {}
    if not paths.get("store"):
        raise MoveError(f"board {name!r}: its config {config} has no [paths] store")
    store = Path(os.path.expanduser(str(paths["store"])))
    if not store.is_dir():
        raise MoveError(f"board {name!r}: its store {store} does not exist")
    state = Path(os.path.expanduser(str(paths.get("state") or store.parent / "state")))
    gh = cfg.get("github") if isinstance(cfg.get("github"), dict) else {}
    ids = cfg.get("ids") if isinstance(cfg.get("ids"), dict) else {}
    inst = cfg.get("instance") if isinstance(cfg.get("instance"), dict) else {}
    words = {"board", name.lower()}
    if name.lower() in _bn.OWNER_NAMES:
        words |= set(_bn.OWNER_NAMES)
    return Board(name=name, config=config, cfg=cfg, store=store, state=state, issue_ids=str(gh.get("issue_ids")).strip().lower() in ("true", "1", "yes"),
                 issue_letter=_str_or(gh.get("issues_letter"), "g")[:1].lower(), local_letter=_str_or(ids.get("letter"), "s")[:1].lower(),
                 board_url=str(inst.get("board_url") or ""), words=tuple(sorted(words)))


def resolve_board(arg: str, boards_dir: str = "") -> Board:
    """A board named as the path of its config, as a folder of the boards folder, or as the first board's own name."""
    p = Path(os.path.expanduser(arg))
    if p.is_file():
        cfg = tomllib.loads(p.read_text(encoding="utf-8"))
        door = cfg.get("behind_frontdoor") if isinstance(cfg.get("behind_frontdoor"), dict) else {}
        return _board_from(_str_or(door.get("board_name"), p.parent.name), p)
    default = Path(_cfg.PATH)
    bdir = boards_dir
    if not bdir and default.is_file():
        try:
            bc = tomllib.loads(default.read_text(encoding="utf-8")).get("board_create")
            bdir = str(bc.get("boards_dir") or "") if isinstance(bc, dict) else ""
        except (OSError, tomllib.TOMLDecodeError):
            bdir = ""
    folder = Path(os.path.expanduser(bdir or DEFAULT_BOARDS_DIR)) / arg
    if _bn.SLUG.fullmatch(arg) and (folder / "stackshot.toml").is_file():
        return _board_from(arg, folder / "stackshot.toml")
    if default.is_file():
        door = tomllib.loads(default.read_text(encoding="utf-8")).get("behind_frontdoor")
        own = _str_or(door.get("board_name") if isinstance(door, dict) else "", "")
        if arg.lower() in _bn.OWNER_NAMES or (own and arg.lower() == own.lower()):
            return _board_from(arg.lower(), default)
    raise MoveError(f"no board {arg!r}: it is no config file, there is no {folder / 'stackshot.toml'}, and it is not the name of the first board")


# ----------------------------------------------------------------------------- the store
def read_item(path: Path) -> dict[str, Any] | None:
    try:
        it = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return it if isinstance(it, dict) else None


def item_files(board: Board) -> list[tuple[str, Path]]:
    out = []
    for d in sorted(board.store.iterdir()):
        if d.is_dir() and len(d.name) == 1 and d.name.isalpha():
            out += [(f"{d.name}{p.stem}", p) for p in d.glob("*.json") if p.stem.isdigit() and not p.name.startswith(".")]
    return sorted(out, key=lambda t: (t[0][0], int(t[0][1:])))


def meta_of(item: dict[str, Any]) -> dict[str, Any]:
    m = item.get("metadata")
    return m if isinstance(m, dict) else {}


def is_stub(item: dict[str, Any]) -> bool:
    return item.get("status") == "completed" and isinstance(meta_of(item).get("moved_to"), dict)


def counts_of(board: Board) -> tuple[int, int, int]:
    """(open, completed, stubs) items of the store, test items left out. A stub is a completed item that only points to where it went: it is counted as a stub and never as a completed item."""
    o = c = s = 0
    for _g, p in item_files(board):
        it = read_item(p)
        if it is None or _cstore.is_test(it):
            continue
        if is_stub(it):
            s += 1
        elif it.get("status") == "completed":
            c += 1
        elif it.get("status") in ("open", "on_hold"):
            o += 1
    return o, c, s


def load_json(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)
    os.replace(tmp, path)


def anchors_of(board: Board) -> dict[str, list[dict[str, Any]]]:
    d = load_json(board.anchors_file)
    return {k: [e for e in v if isinstance(e, dict) and isinstance(e.get("url"), str)] for k, v in d.items() if isinstance(v, list)} if isinstance(d, dict) else {}


def save_anchors(board: Board, d: dict[str, list[dict[str, Any]]]) -> None:
    write_json(board.anchors_file, {k: v for k, v in sorted(d.items()) if v})


def pages_of(board: Board) -> set[str]:
    d = load_json(board.projects_file)
    pages = d.get("pages") if isinstance(d, dict) else None
    return set(pages) if isinstance(pages, dict) else set()


@contextlib.contextmanager
def locked(boards: list[Board]) -> Iterator[None]:
    """The item lock and the anchors lock of each board (the files the server's XLock locks on, `<state>/<name>.lock`), item before anchors, boards in path order."""
    names = ("item", "anchors")
    files = sorted({(str(b.state / f"{n}.lock")) for b in boards for n in names}, key=lambda p: (names.index(Path(p).stem), p))
    fds: list[int] = []
    try:
        for p in files:
            Path(p).parent.mkdir(parents=True, exist_ok=True)
            fd = os.open(p, os.O_RDONLY | os.O_CREAT, 0o644)
            fds.append(fd)
            fcntl.flock(fd, fcntl.LOCK_EX)
        yield
    finally:
        for fd in reversed(fds):
            with contextlib.suppress(OSError):
                fcntl.flock(fd, fcntl.LOCK_UN)
            os.close(fd)


@contextlib.contextmanager
def counter_of(board: Board) -> Iterator[None]:
    """core/store.py's counter pointed at `board`'s store (the one place a suite or a script that works on another store sets it)."""
    old = (_cstore.STORE, _cstore.NEXT_ID, _cstore.LETTER)
    _cstore.STORE, _cstore.NEXT_ID, _cstore.LETTER = board.store, board.store / "next-id", board.local_letter
    try:
        yield
    finally:
        _cstore.STORE, _cstore.NEXT_ID, _cstore.LETTER = old


def peek_next(board: Board) -> int:
    """The number the target's counter gives next, without taking it."""
    raw = ""
    with contextlib.suppress(OSError):
        raw = (board.store / "next-id").read_text(encoding="utf-8").strip()
    cur = int(raw) if raw.isdigit() else 0
    if not cur:
        cur = max([int(g[1:]) for g, _ in item_files(board) if g[0] == board.local_letter] or [0])
    return cur + 1


LEDGER = "move_item_ledger.json"       # in the target's state folder: {"<old board>/<old id>": "<new id>"}, written the moment a number is taken


def ledger_of(tgt: Board) -> dict[str, str]:
    d = load_json(tgt.state / LEDGER)
    return {str(k): v for k, v in d.items() if isinstance(v, str) and v} if isinstance(d, dict) else {}


def ledger_note(tgt: Board, src: Board, gid: str, new_gid: str) -> None:
    """Record that `gid` of `src` took `new_gid` on the target, before the next step: a run that stops later finds the number (and its issue) again instead of taking a second one."""
    d = ledger_of(tgt)
    d[f"{src.name}/{gid}"] = new_gid
    write_json(tgt.state / LEDGER, d)


# ----------------------------------------------------------------------------- reading an id
def parse_item(src: Board, text: str) -> str:
    """A plain number, a number with a leading hash sign, a board name (or the word board) and a number joined by a hash sign, or the store's own short id (letter and number) → the store id of an item of `src`: a bare number is read as the issue letter's, else the local letter's, whichever the store holds."""
    t = str(text).strip().lower()
    m = re.fullmatch(r"(?:(?:" + "|".join(re.escape(w) for w in src.words) + r")?#)?(\d+)", t)
    if m:
        cands = [f"{src.issue_letter}{m.group(1)}", f"{src.local_letter}{m.group(1)}"]
        return next((g for g in cands if src.item_file(g).exists()), cands[0])
    m = re.fullmatch(r"([a-z])(\d+)", t)
    if m:
        return t
    raise MoveError(f"bad item {text!r}: write a number, the board name and a number joined by a hash sign, or the letter and number the store holds")


# ----------------------------------------------------------------------------- one item's plan
@dataclass
class Job:
    gid: str
    item: dict[str, Any]
    kind: str = "move"          # move | moved | refused
    why: str = ""
    new_gid: str = ""
    resumed: bool = False       # the copy is already on the target (an earlier run stopped before the stub)
    reused: bool = False        # the number (an issue, on an issue-numbered target) was taken by an earlier run that stopped before the copy: it is used again, not taken twice
    dropped: list[tuple[str, str]] = field(default_factory=list)      # (page, text) of each anchor of the item that cannot be read: not copied, and gone from the old anchors file
    created: float | None = None
    copy: dict[str, Any] = field(default_factory=dict)
    notes: list[str] = field(default_factory=list)
    mapping: dict[str, str] = field(default_factory=dict)
    names: dict[str, str] = field(default_factory=dict)   # the `--map` renames applied to this copy (open items whose copy this run writes), {old case-folded: new}
    missing: list[str] = field(default_factory=list)      # the items it waits on, or that superseded it, that are not in this run (the ones to add)


def id_regex(words: tuple[str, ...]) -> "re.Pattern[str]":
    return re.compile(r"(?<![\w/#.\-])(?:" + "|".join(re.escape(w) for w in words) + r")#([1-9]\d*)(?![0-9a-z_\-/])", re.I)      # ASCII after it: a particle of another language may stand against the number


def refs_of(item: dict[str, Any]) -> list[str]:
    """The items a stored item names by id in its own fields: what it waits on and what superseded it."""
    m = meta_of(item)
    out = [str(x) for x in (m.get("after") if isinstance(m.get("after"), list) else []) if str(x).strip()]
    for ln in m.get("waits") if isinstance(m.get("waits"), list) else []:
        if isinstance(ln, dict) and str(ln.get("after") or "").strip():
            out.append(str(ln["after"]).strip())
    if str(m.get("superseded_by") or "").strip():
        out.append(str(m["superseded_by"]).strip())
    return out


def page_of(item: dict[str, Any]) -> str:
    return str(meta_of(item).get("project") or "")


def on_project(item: dict[str, Any], key: str) -> bool:
    """The item is filed on page `key` or on a sub-page of it (`key/...`); `projects/ab` is not a sub-page of `projects/a`."""
    p = page_of(item)
    return p == key or p.startswith(key + "/")


def project_gids(src: Board, tgt: Board, key: str, days: int, now: float, have: dict[str, str] | None = None) -> list[str]:
    """Every open item filed on `key` or a sub-page, the completed ones that closed within `days` (or whose copy is already on `tgt`: a half-moved item is finished, however old), and the stubs of this
    project that went to `tgt` (a second run says "already moved" for them). Test items stay."""
    have = have or {}
    out = []
    for g, p in item_files(src):
        it = read_item(p)
        if not it or _cstore.is_test(it) or not on_project(it, key):
            continue
        mt = meta_of(it).get("moved_to")
        if is_stub(it):
            if isinstance(mt, dict) and mt.get("board") == tgt.name:
                out.append(g)
        elif it.get("status") in ("open", "on_hold") or (it.get("status") == "completed" and (g in have or now - closed_at(it) <= days * DAY_S)):
            out.append(g)
    return out


def project_pages(project: str, pages: dict[str, str], jobs: list[Job]) -> dict[str, str]:
    """`--page KEY=NEW` with `--project KEY` also files each sub-page `KEY/x` on `NEW/x` (unless `--page` named that sub-page itself)."""
    out = dict(pages)
    new = pages.get(project)
    if new:
        for j in jobs:
            p = page_of(j.item)
            if p.startswith(project + "/") and p not in out:
                out[p] = new + p[len(project):]
    return out


def select(src: Board, tgt: Board, items: list[str], all_open: bool, done_days: int | None, now: float, project: str = "") -> list[Job]:
    days = DONE_DAYS if done_days is None else done_days
    wanted = [parse_item(src, x) for x in items]
    gids = list(dict.fromkeys(wanted))
    have = existing_copies(tgt, src)                       # a completed item whose copy is already there is finished whatever its age
    if project:
        gids += [g for g in project_gids(src, tgt, project, days, now, have) if g not in gids]
    if all_open:
        for g, p in item_files(src):
            it = read_item(p)
            if it and not _cstore.is_test(it) and it.get("status") in ("open", "on_hold") and g not in gids:
                gids.append(g)
        if done_days is not None:
            for g, p in item_files(src):
                it = read_item(p)
                if it and not _cstore.is_test(it) and it.get("status") == "completed" and g not in gids and not is_stub(it) and (g in have or now - closed_at(it) <= days * DAY_S):
                    gids.append(g)
    jobs = []
    for g in gids:
        it = read_item(src.item_file(g))
        job = Job(g, it or {})
        if it is None:
            job.kind, job.why = "refused", f"{src.name} holds no item {g}"
        elif _cstore.is_test(it):
            job.kind, job.why = "refused", "a test item stays where it is"
        elif is_stub(it):
            mt = meta_of(it)["moved_to"]
            job.kind, job.why = "moved", f"already moved to {mt.get('board')}#{mt.get('id')}"
        elif it.get("status") == "completed" and g not in have and now - closed_at(it) > days * DAY_S:
            job.kind, job.why = "refused", f"completed more than {days} days ago: it stays"
        elif it.get("status") not in ("open", "on_hold", "completed"):
            job.kind, job.why = "refused", f"status {it.get('status')!r} does not move"
        jobs.append(job)
    return jobs


def closed_at(item: dict[str, Any]) -> float:
    try:
        return float(item.get("state_updated") or item.get("updated") or 0)
    except (TypeError, ValueError):
        return 0.0


def existing_copies(tgt: Board, src: Board) -> dict[str, str]:
    """{old gid: new gid} for the copies of this source already on the target (`metadata.moved_from`)."""
    out = {}
    for g, p in item_files(tgt):
        try:
            if b'"moved_from"' not in p.read_bytes():
                continue
        except OSError:
            continue
        it = read_item(p)
        mf = meta_of(it or {}).get("moved_from")
        if isinstance(mf, dict) and mf.get("board") == src.name and mf.get("gid"):
            out[str(mf["gid"])] = g
    return out


def plan(src: Board, tgt: Board, jobs: list[Job], pages: dict[str, str], now: float) -> dict[str, str]:
    """Judge each job against the target (its page, the items it names) and give the ones already copied their number. → {old gid: new gid} for every job that is or will be on the target."""
    have = existing_copies(tgt, src)
    taken = ledger_of(tgt)
    known = pages_of(tgt)
    batch = {j.gid for j in jobs if j.kind == "move"}
    mapping = {j.gid: have[j.gid] for j in jobs if j.kind == "move" and j.gid in have}
    for j in jobs:
        if j.kind != "move":
            continue
        j.new_gid = have.get(j.gid, "") or taken.get(f"{src.name}/{j.gid}", "")
        j.resumed = j.gid in have
        j.reused = bool(j.new_gid) and not j.resumed
        page = pages.get(str(meta_of(j.item).get("project") or ""), str(meta_of(j.item).get("project") or ""))
        if not page:
            j.kind, j.why = "refused", "it has no page key"
        elif page not in known:
            j.kind, j.why = "refused", f"{tgt.name} holds no page {page!r} (--page OLD=NEW maps one)"
        else:
            for r in refs_of(j.item):
                if r in have:
                    mapping.setdefault(r, have[r])
                if r in batch or r in have:
                    continue
                other = read_item(src.item_file(r)) if re.fullmatch(r"[a-z]\d+", r) else None
                mt = meta_of(other or {}).get("moved_to") if other and is_stub(other) else None
                if isinstance(mt, dict) and mt.get("board") == tgt.name and mt.get("gid"):
                    mapping[r] = str(mt["gid"])
                    continue
                if r not in j.missing:
                    j.missing.append(r)
            if j.missing:
                j.kind, j.why = "refused", f"it names {', '.join(j.missing)} (a wait or a replacement) that does not move in this run: add {' '.join('--item ' + m for m in j.missing)}, or end the wait first"
    # an item refused for its references takes with it the items of the batch that name it
    changed = True
    while changed:
        changed = False
        gone = {j.gid for j in jobs if j.kind == "refused"}
        for j in jobs:
            if j.kind == "move" and any(r in gone for r in refs_of(j.item)):
                j.kind, j.why = "refused", "it names an item of this run that is refused"
                changed = True
    for j in jobs:
        if j.kind == "move":
            mapping.setdefault(j.gid, j.new_gid)
    return mapping


def provisional(tgt: Board, jobs: list[Job]) -> None:
    """A dry run's numbers: what the target's counter would give, in order (an issue-numbered target's come from GitHub at the apply)."""
    if tgt.issue_ids:
        return
    n = peek_next(tgt)
    for j in jobs:
        if j.kind == "move" and not j.new_gid:
            j.new_gid = f"{tgt.local_letter}{n}"
            n += 1


# ----------------------------------------------------------------------------- the copy
def rewrite(text: str, src: Board, tgt: Board, new_of: dict[str, str]) -> str:
    """A mention of an item by the old board name (or the word board), a hash sign and a number: the new board and number for an item that moved in this run, else the old board name and number, so no number names another board's item."""
    def one(m: "re.Match[str]") -> str:
        old = f"{src.issue_letter}{m.group(1)}"
        new = new_of.get(old)
        return tgt.shown(new) if new else f"{src.name}#{m.group(1)}"
    return id_regex(src.words).sub(one, text)


def walk(v: Any, fn) -> Any:
    if isinstance(v, str):
        return fn(v)
    if isinstance(v, list):
        return [walk(x, fn) for x in v]
    if isinstance(v, dict):
        return {k: walk(x, fn) for k, x in v.items()}
    return v


def build_copy(src: Board, tgt: Board, job: Job, mapping: dict[str, str], pages: dict[str, str], now: float) -> dict[str, Any]:
    """The target's item: the old file's content with its id, page key, references and text carried over, and the record of where it came from."""
    it = copy.deepcopy(job.item)
    if it.get("status") == "on_hold":
        it["status"] = "open"
        it.setdefault("metadata", {})["hold"] = True
    fn = lambda s: rewrite(s, src, tgt, mapping)
    meta = meta_of(it)
    kept = {k: meta[k] for k in KEEP_WORDS if k in meta}
    own = {k: meta.pop(k) for k in ("after", "waits", "superseded_by") if k in meta}
    for k in KEEP_WORDS:
        meta.pop(k, None)
    it["subject"], it["description"] = fn(str(it.get("subject") or "")), fn(str(it.get("description") or ""))
    meta = walk(meta, fn)
    meta.update(kept)
    rename_in(meta, job.names)
    if "after" in own:
        meta["after"] = [mapping[str(x)] for x in own["after"]]
    if "waits" in own:
        meta["waits"] = [({**{k: (fn(x) if isinstance(x, str) else x) for k, x in ln.items() if k != "after"}, "after": mapping[str(ln["after"])]} if isinstance(ln, dict) and ln.get("after") else walk(ln, fn))
                         for ln in own["waits"]]
    if "superseded_by" in own:
        meta["superseded_by"] = mapping[str(own["superseded_by"])]
    page = pages.get(str(meta.get("project") or ""), str(meta.get("project") or ""))
    meta["project"] = page
    meta.pop("project_id", None)               # the permanent id belongs to the old board's project record; the target stamps its own at the next write
    meta.pop(_cstore.TEST_KEY, None)
    meta.pop(_cfield.PAST, None)
    canvas = meta.pop("canvas", None)          # a canvas number names a canvas of its own board: the stub keeps it, the copy would point at another one
    meta["moved_from"] = {"board": src.name, "gid": job.gid, "id": src.shown(job.gid).split("#", 1)[1], "url": src.link(job.gid), "created": job.created, "moved": now}
    log = [x for x in (meta.get("stall") or {}).get("log", []) if isinstance(x, dict)] if isinstance(meta.get("stall"), dict) else []
    log.append({"at": now, "text": f"moved here from {src.shown(job.gid)} {src.link(job.gid)}" + (f"; canvas {canvas} stays on board {src.name}" if canvas else "")})
    meta["stall"] = {"log": log[-8:]}
    it["metadata"] = meta
    it["id"] = job.new_gid[1:]
    it.pop("gid", None)
    return it


def stub_of(src: Board, tgt: Board, job: Job, now: float) -> dict[str, Any]:
    """The old item as its stub: closed as a close closes it, `outcome` moved, the one line and the link to the new place."""
    it = copy.deepcopy(job.item)
    meta = meta_of(it)
    line = f"moved to {tgt.shown(job.new_gid)} {tgt.link(job.new_gid)}"
    if it.get("status") != "completed":
        if meta.get("steps") or meta.get("next"):
            meta["steps"] = _steps.stored(_steps.mark_open(_steps.view(meta, closed=False), "moved", BY, now))
    was = dict(meta)
    for k in CLOSE_KEYS:
        meta.pop(k, None)
    _cfield.settle(meta, was)      # the stub keeps its canvas: the record of the question it no longer asks
    meta["outcome"], meta["reason"], meta["outcome_text"] = "moved", line, line
    meta["moved_to"] = {"board": tgt.name, "gid": job.new_gid, "id": tgt.shown(job.new_gid).split("#", 1)[1], "url": tgt.link(job.new_gid), "moved": now}
    it["status"] = "completed"
    it["metadata"] = meta
    it["updated"] = it["state_updated"] = it["confirmed"] = now
    return it


def created_of(src: Board, gid: str, now: float) -> float | None:
    """When the item was created, from the old store's git History (None where that cannot be told)."""
    try:
        from stackshot.service import item_times as _it     # noqa: PLC0415  — heavy imports, only when a move is made
        return _it.of(gid, now, store=src.store).created
    except Exception:  # noqa: BLE001  — a time that cannot be read is left out
        return None


# ----------------------------------------------------------------------------- numbers
class _Noting:
    """The GitHub client with one addition: the moment an issue is made, `note(number)` is called, before ghsync records it in its own map (a stop between the two would orphan the issue)."""
    def __init__(self, gh: Any, note: Any, gh_mod: Any):
        self._gh, self._note, self._mod = gh, note, gh_mod

    def create_issue(self, *a: Any, **kw: Any) -> Any:
        r = self._gh.create_issue(*a, **kw)
        self._note(self._mod._issue_number(r))
        return r

    def __getattr__(self, name: str) -> Any:
        return getattr(self._gh, name)


def allocate(tgt: Board, item: dict[str, Any], create_issues: bool, gh: Any = None, note: Any = None) -> str:
    """The target's next id for `item`. `note(new id)` is called as soon as the number is taken (for an issue: as soon as GitHub has made it)."""
    note = note or (lambda _g: None)
    if tgt.issue_ids:
        from stackshot.github import ghsync as _gh     # noqa: PLC0415
        old = _cfg.CFG
        _cfg.CFG = tgt.cfg
        try:
            letter = _gh.letter()
            return f"{letter}{_gh.allocate(item, {}, store=tgt.store, gh=_Noting(gh or _gh.client(), lambda n: note(f'{letter}{n}'), _gh))}"
        finally:
            _cfg.CFG = old
    with counter_of(tgt):
        new = _cstore._next_id()
    note(new)
    return new


def record_taken(tgt: Board, gid: str) -> None:
    """An issue an earlier run made but did not get to record in the target's map: record it (the same line again where it is there already)."""
    if not (tgt.issue_ids and gid[1:].isdigit()):
        return
    from stackshot.github import ghsync as _gh     # noqa: PLC0415
    old = _cfg.CFG
    _cfg.CFG = tgt.cfg
    try:
        _gh.record_issue(gid, int(gid[1:]), tgt.store)
    finally:
        _cfg.CFG = old


# ----------------------------------------------------------------------------- names
UUID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}", re.I)
NEEDS_KINDS = ("decision", "external")                  # words of `needs` that are no session name
NAME_FIELDS = ("mover", "needs", "contact", "observers")


def _agent_keys(v: Any, out: set[str]) -> None:
    if isinstance(v, dict):
        out.update(str(k).casefold() for k in v)


def agents_of(board: Board) -> set[str]:
    """The agent names (case-folded) the board's project records hold: the page registry's `agents`, `back_agents` and `agent_records`, the project record's entries and its pending agents."""
    out: set[str] = set()
    d = load_json(board.projects_file)
    for e in (d.get("pages") if isinstance(d, dict) and isinstance(d.get("pages"), dict) else {}).values():
        for k in ("agents", "back_agents", "agent_records"):
            _agent_keys(e.get(k) if isinstance(e, dict) else None, out)
    rec = load_json(board.store / "project-record.json")
    if isinstance(rec, dict):
        for e in (rec.get("projects") if isinstance(rec.get("projects"), dict) else {}).values():
            _agent_keys(e.get("agents") if isinstance(e, dict) else None, out)
        for e in (rec.get("pending_agents") if isinstance(rec.get("pending_agents"), dict) else {}).values():
            _agent_keys(e, out)
    return out


def members_of(board: Board) -> set[str]:
    """The human member names of the board (case-folded): each member's name, aliases and the sessions that act as the member, from the board's own config."""
    try:
        people = _members.build(board.cfg)
    except Exception:  # noqa: BLE001  — a members list that cannot be read lists nobody
        return set()
    out = {_members.PLACEHOLDER.casefold()}
    for p in people:
        out |= {x.casefold() for x in (p.name, *p.aliases, *p.agents) if x}
    return out


def listed_on(board: Board) -> set[str]:
    return agents_of(board) | members_of(board)


def _needs_names(meta: dict[str, Any]) -> list[str]:
    v = meta.get("needs")
    raw = [str(x).strip() for x in v] if isinstance(v, list) else [str(v).strip()] if isinstance(v, str) else []
    return [x for x in raw if x and x.casefold() not in NEEDS_KINDS]


def step_lines(meta: dict[str, Any], keeper: str) -> list[tuple[str, str]]:
    return _nl.resolve(meta, keeper) if str(meta.get("next") or "").strip() else []


def name_values(item: dict[str, Any], src_agents: set[str]) -> list[tuple[str, str]]:
    """(field, value) of every name an item holds: mover, each of needs, contact, each of observers, and the actor that opens each open step line (a line's opener counts as an actor when it is one word and is
    a uuid, another name the item holds, a writer of its lines or an agent of the old board; `Note:` is no actor)."""
    meta = meta_of(item)
    out: list[tuple[str, str]] = []
    if str(meta.get("mover") or "").strip():
        out.append(("mover", str(meta["mover"]).strip()))
    out += [("needs", x) for x in _needs_names(meta)]
    if str(meta.get("contact") or "").strip():
        out.append(("contact", str(meta["contact"]).strip()))
    obs = meta.get("observers")
    out += [("observers", str(x).strip()) for x in (obs if isinstance(obs, list) else []) if str(x).strip()]
    rows = step_lines(meta, str(meta.get("owner") or ""))
    known = {v.casefold() for _f, v in out} | {w.casefold() for _l, w in rows} | src_agents
    for line, _w in rows:
        nm = _steps.opener(line)
        if nm and " " not in nm and (UUID.fullmatch(nm) or nm.casefold() in known):
            out.append(("step actor", nm))
    return out


def unlisted_in(item: dict[str, Any], listed: set[str], src_agents: set[str]) -> list[tuple[str, str]]:
    """The (field, value) pairs of `item` whose value is no agent or member of the target: a uuid-shaped value is always one."""
    seen: set[tuple[str, str]] = set()
    out = []
    for f, v in name_values(item, src_agents):
        if (UUID.fullmatch(v) or v.casefold() not in listed) and (f, v.casefold()) not in seen:
            seen.add((f, v.casefold()))
            out.append((f, v))
    return out


def rename_in(meta: dict[str, Any], names: dict[str, str]) -> int:
    """Rewrite the names of `names` ({old, case-folded: new}) in mover, needs, contact, observers and the openers of the open step lines of `meta`, in place. → how many values changed."""
    if not names:
        return 0
    n = 0
    def new_of(v: Any) -> str | None:
        v = str(v).strip()
        return names.get(v.casefold()) if v.casefold() not in NEEDS_KINDS else None
    for k in ("mover", "contact"):
        if isinstance(meta.get(k), str) and new_of(meta[k]):
            meta[k], n = names[meta[k].strip().casefold()], n + 1
    for k in ("needs", "observers"):
        v = meta.get(k)
        if isinstance(v, (list, str)) and any(new_of(x) for x in (v if isinstance(v, list) else [v])):
            out: list[str] = []
            for x in (v if isinstance(v, list) else [v]):
                x = new_of(x) or str(x).strip()
                if x and x.casefold() not in {y.casefold() for y in out}:
                    out.append(x)
            meta[k] = out if isinstance(v, list) else out[0]
            n += 1
    rows = step_lines(meta, str(meta.get("owner") or ""))
    reworded: dict[str, str] = {}
    for i, (line, writer) in enumerate(rows):
        nm = _steps.opener(line)
        new = names.get(nm.casefold()) if nm and nm.casefold() not in NEEDS_KINDS else None
        if new:
            line2 = line.replace(nm, new, 1)
            reworded[_nl.norm(line)] = line2
            rows[i] = (line2, names.get(writer.casefold(), writer))
            n += 1
    if reworded:
        _nl.set_rows(meta, rows)
        if isinstance(meta.get("steps"), list):
            meta["steps"] = [{**s, "text": reworded[_nl.norm(s.get("text"))]} if isinstance(s, dict) and s.get("status") == _steps.OPEN and _nl.norm(s.get("text")) in reworded else s for s in meta["steps"]]
        if isinstance(meta.get("step_proof"), dict):
            proofs = dict(meta["step_proof"])
            for old, new in reworded.items():
                if (pv := proofs.pop(_steps.key(old), None)) is not None:
                    proofs.setdefault(_steps.key(new), pv)
            meta["step_proof"] = proofs
    return n


def unlisted_report(src: Board, tgt: Board, jobs: list[Job], names: dict[str, str]) -> list[str]:
    """The `unlisted names:` section of the preflight (read-only; it never blocks a run)."""
    listed, src_agents = listed_on(tgt), agents_of(src)
    todo = [j for j in jobs if j.kind == "move"]
    rows, done_n = [], 0
    for j in todo:
        found = unlisted_in(j.item, listed, src_agents)
        if j.item.get("status") == "completed":
            done_n += bool(found)
        elif found:
            rows.append((j, found))
    total = sum(len(f) for _j, f in rows)
    out = [f"unlisted names: {total} value(s) on {len(rows)} open item(s) are neither an agent nor a member of {tgt.name}; they are copied unchanged unless --map OLD=NEW rewrites them on the copy" if rows
           else f"unlisted names: none among the open items to move (an agent or member of {tgt.name}, or no name held)"]
    for j, found in rows:
        parts = [f"{f} {v!r}" + (f" -> {names[v.casefold()]!r} (--map)" if v.casefold() in names and j.names else "") for f, v in found]
        out.append(f"  {src.shown(j.gid)}: " + "; ".join(parts))
    if done_n:
        out.append(f"  completed items with such names: {done_n} (copied unchanged, not listed)")
    for old, new in names.items():
        hit = sum(any(v.casefold() == old for _f, v in name_values(j.item, src_agents)) for j in todo if j.names)
        out.append(f"  --map {old} -> {new}: {hit} open item(s) rewritten on the copy" if hit else f"  --map {old} -> {new}: no open item to move holds {old!r}")
    return out


# ----------------------------------------------------------------------------- anchors
def scoped(anchors: dict[str, list[dict[str, Any]]], gid: str) -> list[tuple[str, dict[str, Any]]]:
    return [(page, e) for page, es in anchors.items() for e in es if gid in (e.get("items") or [])]


def wait_urls(item: dict[str, Any]) -> list[str]:
    m = meta_of(item)
    out = [str(m["wait_anchor"])] if str(m.get("wait_anchor") or "").strip() else []
    out += [str(ln["anchor"]) for ln in (m.get("waits") if isinstance(m.get("waits"), list) else []) if isinstance(ln, dict) and str(ln.get("anchor") or "").strip()]
    return out


def move_anchors(src: Board, tgt: Board, job: Job, page: str, sa: dict, ta: dict) -> int:
    """The item's anchors on the target: an entry scoped to the new number for each the old number had, and the page's own entry for an anchor the item waits on. → how many scoped entries."""
    n = 0
    for _pg, e in scoped(sa, job.gid):
        if not any(x.get("url") == e["url"] and job.new_gid in (x.get("items") or []) for x in ta.get(page, [])):
            ta.setdefault(page, []).append({**{k: v for k, v in e.items() if k != "items"}, "items": [job.new_gid]})
        n += 1
    for url in wait_urls(job.item):
        if not any(x.get("url") == url for x in ta.get(page, [])):
            held = next((x for es in sa.values() for x in es if x.get("url") == url), None)
            if held is not None:
                ta.setdefault(page, []).append({**{k: v for k, v in held.items() if k != "items"}, "items": None})
    return n


def release_anchors(job: Job, sa: dict) -> None:
    """The old number leaves every anchor's item list; an entry left with no item goes (the anchor sweep would end it: its items are closed)."""
    for pg_, es in list(sa.items()):
        keep = []
        for e in es:
            if job.gid in (e.get("items") or []):
                left = [g for g in e["items"] if g != job.gid]
                if not left:
                    continue
                e = {**e, "items": left}
            keep.append(e)
        sa[pg_] = keep


SECRET_KEY = re.compile(r"token|secret|passw|pwd|key|auth|cookie|cred|bearer|sig", re.I)
LONG_RUN = re.compile(r"[A-Za-z0-9_+/=\-]{24,}")


def safe_text(v: Any) -> Any:
    """A value of a dropped anchor as it may be printed: no password in a link, no query string or fragment, no long token-like run."""
    if isinstance(v, str):
        v = re.sub(r"(?<=://)[^/\s@]*@", "", v)
        v = re.sub(r"\?\S*", "?...", v)
        v = re.sub(r"#\S*", "#...", v)
        return LONG_RUN.sub("[redacted]", v)[:160]
    if isinstance(v, list):
        return [safe_text(x) for x in v][:20]
    if isinstance(v, dict):
        return {str(k): ("[redacted]" if SECRET_KEY.search(str(k)) else safe_text(x)) for k, x in v.items()}
    return v


def unreadable_of(board: Board, gid: str) -> list[tuple[str, str]]:
    """(page, text without secrets) of each anchor entry scoped to `gid` that `anchors_of` cannot read (no url): it is not copied, and the old file is rewritten without it. An entry that names no item cannot be tied to one and is not listed."""
    d = load_json(board.anchors_file)
    out = []
    for page, es in (d.items() if isinstance(d, dict) else []):
        for e in es if isinstance(es, list) else []:
            if isinstance(e, dict) and not isinstance(e.get("url"), str) and isinstance(e.get("items"), list) and gid in e["items"]:
                out.append((str(page), json.dumps(safe_text(e), ensure_ascii=False, sort_keys=True)))
    return out


# ----------------------------------------------------------------------------- counts and the read-back
def tally(board: Board, gid: str, item: dict[str, Any], anchors: dict) -> dict[str, Any]:
    m = meta_of(item)
    o, d, x = _steps.counts(_steps.view(m, closed=item.get("status") == "completed"))
    return {"steps": f"{o} open, {d} done, {x} dropped", "anchors": len(scoped(anchors, gid)), "answers": len(m.get("answers") or []), "said": len(m.get("said") or [])}


def check_copy(src: Board, tgt: Board, job: Job, sa0: dict, ta: dict) -> list[str]:
    """What is wrong with the copy as the target's disk holds it now: the file is what was built, and its steps, anchors, answers and wait are the old item's."""
    bad = []
    got = read_item(tgt.item_file(job.new_gid))
    if got is None:
        return [f"{tgt.shown(job.new_gid)}: the copy is not on the target"]
    if got != job.copy:
        bad.append(f"{tgt.shown(job.new_gid)}: the file is not what was written")
    gm, om = meta_of(got), copy.deepcopy(meta_of(job.item))
    rename_in(om, job.names)
    if (gm.get("steps") or []) != walk(om.get("steps") or [], lambda s: rewrite(s, src, tgt, job.mapping)):
        bad.append("steps differ")
    if tally(src, job.gid, job.item, sa0)["steps"] != tally(tgt, job.new_gid, got, ta)["steps"]:
        bad.append("step counts differ")
    if (gm.get("answers") or []) != (om.get("answers") or []) or (gm.get("said") or []) != (om.get("said") or []):
        bad.append("answers differ")
    if sorted(e["url"] for _p, e in scoped(sa0, job.gid)) != sorted(e["url"] for _p, e in scoped(ta, job.new_gid)):
        bad.append("anchors differ")
    for k in ("wait_kind", "wait_anchor", "wait_event", "until", "wake", "hold", "wait_mode", "mover", "then", "needs", "contact", "observers", "ask_by"):
        if gm.get(k) != om.get(k):
            bad.append(f"{k} differs")
    for k in ("updated", "state_updated", "confirmed", "status"):
        if got.get(k) != job.item.get(k):
            bad.append(f"{k} differs")
    stub = read_item(src.item_file(job.gid))
    if not stub or not is_stub(stub) or meta_of(stub).get("outcome") != "moved" or meta_of(stub)["moved_to"].get("gid") != job.new_gid:
        bad.append(f"{src.shown(job.gid)}: the stub is not on the old number")
    return bad


# ----------------------------------------------------------------------------- the run
def leftovers(src: Board, jobs: list[Job], project: str) -> list[tuple[str, str]]:
    """(gid, subject) of each open item still on the old board that the run does not move, filed on the project (its page or a sub-page), or, with no project, on a page of one of the selected items."""
    keys = {page_of(j.item) for j in jobs if page_of(j.item)}
    going = {j.gid for j in jobs if j.kind == "move"}
    out = []
    for g, p in item_files(src):
        it = read_item(p)
        if not it or _cstore.is_test(it) or is_stub(it) or it.get("status") not in ("open", "on_hold") or g in going:
            continue
        if on_project(it, project) if project else page_of(it) in keys:
            out.append((g, str(it.get("subject") or "")[:70]))
    return out


def preflight(src: Board, tgt: Board, jobs: list[Job], pages: dict[str, str], project: str) -> tuple[list[str], int]:
    """The checks before a move, read-only: the target holds each page key the selection is filed on (the project's own included), no selected item waits on or is superseded by one that is not selected, and
    the old board has no open item on the project that the selection missed. → (lines to print, how many checks failed: a missed item is a warning, not a failure, unless it is also refused)."""
    known = pages_of(tgt)
    keys = sorted(({project} if project else set()) | {page_of(j.item) for j in jobs if j.kind != "moved" and page_of(j.item)})
    lines, bad = ["preflight (read-only):"], 0
    for k in keys:
        new = pages.get(k, k)
        held = new in known
        bad += not held
        lines.append(f"  page {k}{' -> ' + new if new != k else ''}: {tgt.name} holds it" if held else f"  page {k}: {tgt.name} holds no page {new!r} (--page {k}=NEW maps one)")
    waits = [j for j in jobs if j.missing]
    for j in waits:
        lines.append(f"  {src.shown(j.gid)} waits on, or is superseded by, {', '.join(src.shown(m) for m in j.missing)}, not selected: add {' '.join('--item ' + m for m in j.missing)}, or end the wait first")
    bad += len(waits)
    if not waits:
        lines.append("  no selected item waits on, or is superseded by, an item that is not selected")
    left = leftovers(src, jobs, project)
    if left:
        lines.append(f"  missed: {len(left)} open item(s) on {src.name} filed on {project or 'the page of the selection'} are not selected: {', '.join(src.shown(g) for g, _s in left)} (add --project or --item)")
    else:
        lines.append(f"  missed: none, {src.name} has no open item on {project or 'the page of the selection'} outside the selection")
    return lines, bad


def _kind_counts(jobs: list[Job]) -> tuple[int, int]:
    """(open, completed) of the items to move, by the status they have on the old board."""
    todo = [j for j in jobs if j.kind == "move"]
    return sum(j.item.get("status") != "completed" for j in todo), sum(j.item.get("status") == "completed" for j in todo)


def report(src: Board, tgt: Board, jobs: list[Job], project: str, before: tuple[tuple[int, int, int], tuple[int, int, int]], after: tuple[tuple[int, int, int], tuple[int, int, int]],
           state: str, readback: list[str] | None, dropped: list[tuple[Job, str, str]]) -> list[str]:
    """The closing block, the same on a dry run and an apply (a dry run's `after` is what the apply would give): counts of both boards, old number -> new number, what was dropped or refused, what is still on
    the old board and the read-back result. Plain text, to paste."""
    (so, sc, ss), (to, tc, ts), (ao, ac, as_), (bo, bc, bs) = before[0], before[1], after[0], after[1]
    todo = [j for j in jobs if j.kind == "move"]
    label = "after the move" if state == "applied" else "nothing was written, so unchanged" if state.startswith("apply blocked") else "after the move, if applied"
    out = [f"report: {src.name} -> {tgt.name}{', project ' + project if project else ''} ({state})",
           f"counts ({label})   {src.name}: open {so} -> {ao}, completed {sc} -> {ac}, stubs {ss} -> {as_}   |   {tgt.name}: open {to} -> {bo}, completed {tc} -> {bc}, stubs {ts} -> {bs}",
           "old -> new:"]
    rows = [f"  {src.shown(j.gid)} -> {tgt.shown(j.new_gid) if j.new_gid else 'a new issue number on ' + tgt.name}" for j in todo]
    for j in jobs:
        mt = meta_of(j.item).get("moved_to")
        if j.kind == "moved" and isinstance(mt, dict):
            rows.append(f"  {src.shown(j.gid)} -> {mt.get('board')}#{mt.get('id')} (moved in an earlier run)")
    out += rows or ["  none"]
    lost = dropped
    if lost:
        out.append(f"dropped anchors: {len(lost)} (an anchor with no readable url is not copied, and the old anchors file is written without it)")
        out += [f"  {src.shown(j.gid)}: {pg} {tx}" for j, pg, tx in lost]
    else:
        out.append("dropped: nothing")
    refused = [j for j in jobs if j.kind == "refused"]
    out.append(f"refused: {len(refused)}" if refused else "refused: none")
    out += [f"  {src.shown(j.gid)}: {j.why}" for j in refused]
    left = leftovers(src, jobs, project)
    out.append("still on the old board:" if left else f"still on the old board: nothing filed on {project or 'the page of the selection'}")
    out += [f"  {src.shown(g)} {s!r}" for g, s in left]
    if readback is None:
        out.append("read-back: not run (" + ("a dry run writes nothing" if state == "dry run" else "nothing was written") + ")")
    elif readback:
        out.append("read-back: DIFFERENCES")
        out += [f"  {x}" for x in readback]
    else:
        out.append(f"read-back: OK ({len(todo)} item(s): the same steps, anchors, answers and wait, and the stub on each old number)" if todo else "read-back: OK (nothing to read back)")
    return out


def run(src: Board, tgt: Board, items: list[str], all_open: bool, done_days: int | None, pages: dict[str, str], apply: bool, create_issues: bool = False, gh: Any = None,
        out=print, now: float | None = None, stats: dict[str, int] | None = None, project: str = "", names: dict[str, str] | None = None) -> int:
    """`stats`, when given, is filled as the run goes (the run ledger reads it, also after a crash): items (stubbed), files (item files written), refused, failed (copies that did not read back).
    `names` ({old: new}, `--map OLD=NEW`) rewrites those names on the open items' copies; each new name must be an agent or a member of the target.
    `project`, a page key, selects every open item filed on it or a sub-page too; a project moves whole or not at all: when the preflight fails or an item is refused, an apply writes nothing."""
    stats = stats if stats is not None else {}
    stats.update(items=0, files=0, refused=0, failed=0)
    now = time.time() if now is None else now
    if src.store.resolve() == tgt.store.resolve():
        raise MoveError("the two boards are one store")
    if not items and not all_open and not project:
        raise MoveError("name the items: --item N (repeatable), --project KEY or --all-open")
    if apply and tgt.issue_ids and not create_issues:
        raise MoveError(f"{tgt.name} numbers its items by GitHub issue: a move makes one issue per item in its issues repo, which --create-issues allows")
    names = {str(o).strip().casefold(): str(n).strip() for o, n in (names or {}).items()}
    if names:
        listed = listed_on(tgt)
        for o, n in names.items():
            if n.casefold() not in listed:
                raise MoveError(f"--map {o}={n}: {n!r} is neither an agent nor a member of {tgt.name}, so a name cannot be rewritten to it")
    jobs = select(src, tgt, items, all_open, done_days, now, project)
    pages = project_pages(project, pages, jobs) if project else pages
    mapping = plan(src, tgt, jobs, pages, now)
    todo = [j for j in jobs if j.kind == "move"]
    for j in todo:
        j.names = dict(names) if j.item.get("status") != "completed" and not j.resumed else {}
        j.created = created_of(src, j.gid, now) if not j.resumed else None
        j.dropped = unreadable_of(src, j.gid)              # read before the apply rewrites the old file
    if not apply:
        provisional(tgt, jobs)
        for j in todo:
            mapping[j.gid] = j.new_gid or "?"
    before = (counts_of(src), counts_of(tgt))
    out(f"{'APPLY' if apply else 'DRY RUN'}: {src.name} -> {tgt.name}{' (project ' + project + ')' if project else ''}: {len(todo)} to move, {sum(j.kind == 'moved' for j in jobs)} moved already, {sum(j.kind == 'refused' for j in jobs)} refused")
    pre, pre_bad = preflight(src, tgt, jobs, pages, project)
    for ln in pre:
        out(ln)
    for ln in unlisted_report(src, tgt, jobs, names):
        out(ln)
    if not apply and tgt.issue_ids and not create_issues:
        out(f"the apply will need --create-issues: {tgt.name} numbers its items by GitHub issue, and a move makes one issue per moved item")
    refused_n = sum(j.kind == "refused" for j in jobs)
    blocked = bool(project) and apply and bool(pre_bad or refused_n)
    bad, readback = 0, None
    if apply and todo and not blocked:
        with locked([src, tgt]):
            b, readback = _apply(src, tgt, jobs, mapping, pages, create_issues, gh, now, out, stats)
        bad += b
    else:
        sa = anchors_of(src)
        for j in jobs:
            _say(src, tgt, j, sa, out, dry=True, mapping=mapping)
    stats["refused"] = refused_n
    bad += refused_n + (pre_bad if project else 0)
    if apply and not blocked:
        after = (counts_of(src), counts_of(tgt))
    else:                                                   # what the apply would give
        (so, sc, ss), (to, tc, ts) = before
        mo, mc = _kind_counts(jobs)
        resumed = sum(j.resumed for j in todo if j.item.get("status") != "completed"), sum(j.resumed for j in todo if j.item.get("status") == "completed")
        after = ((so - mo, sc - mc, ss + mo + mc), (to + mo - resumed[0], tc + mc - resumed[1], ts)) if not blocked else before
    state = "applied" if apply and not blocked else "apply blocked: nothing was written" if blocked else "dry run"
    for ln in report(src, tgt, jobs, project, before, after, state, readback if not blocked else None, [(j, pg, tx) for j in todo for pg, tx in j.dropped]):
        out(ln)
    if blocked:
        out(f"apply blocked by the preflight ({pre_bad} failed check(s), {refused_n} refused item(s)): a project moves whole or not at all; fix them and run again")
    elif not apply:
        out("dry run: nothing was written; --apply moves them")
    return 1 if bad else 0


def _say(src: Board, tgt: Board, j: Job, sa: dict, out, dry: bool, mapping: dict[str, str]) -> None:
    head = f"  {src.shown(j.gid)} {str(j.item.get('subject') or '')[:70]!r}"
    if j.kind != "move":
        out(f"{head}: {'skipped' if j.kind == 'moved' else 'REFUSED'}, {j.why}")
        return
    m = meta_of(j.item)
    t = tally(src, j.gid, j.item, sa)
    new = tgt.shown(j.new_gid) if j.new_gid else f"a new issue number on {tgt.name}"
    wait = m.get("wait_kind") or ("until" if m.get("until") else "none")
    out(f"{head}: would become {new}{' (its copy is already there: only the stub is left)' if j.resumed else ' (a number an earlier run took is used again)' if j.reused else ''} | steps {t['steps']}, anchors {t['anchors']}, answers {t['answers']}, wait {wait}, page {m.get('project')}")


def _apply(src: Board, tgt: Board, jobs: list[Job], mapping: dict[str, str], pages: dict[str, str], create_issues: bool, gh: Any, now: float, out, stats: dict[str, int]) -> tuple[int, list[str]]:
    """Write every move, then read each copy back. → (how many copies failed the read-back, the differences found, one line each)."""
    bad, diffs = 0, []
    todo = [j for j in jobs if j.kind == "move"]
    for j in todo:                                         # every number first, so a reference between the items of the run names the new one; each is written to the ledger as it is taken
        if not j.new_gid:
            j.new_gid = allocate(tgt, j.item, create_issues, gh, note=lambda g, j=j: ledger_note(tgt, src, j.gid, g))
        elif j.reused:
            record_taken(tgt, j.new_gid)
        mapping[j.gid] = j.new_gid
    sa0 = anchors_of(src)
    sa, ta = copy.deepcopy(sa0), anchors_of(tgt)
    for j in jobs:
        if j.kind != "move":
            _say(src, tgt, j, sa0, out, dry=False, mapping=mapping)
    for j in todo:
        j.mapping = mapping
        page = pages.get(str(meta_of(j.item).get("project") or ""), str(meta_of(j.item).get("project") or ""))
        if j.resumed:
            j.copy = read_item(tgt.item_file(j.new_gid)) or {}
        else:
            j.copy = build_copy(src, tgt, j, mapping, pages, now)
            tgt.item_file(j.new_gid).parent.mkdir(parents=True, exist_ok=True)
            _cstore._write_item(tgt.item_file(j.new_gid), j.copy)
            stats["files"] += 1
        move_anchors(src, tgt, j, page, sa0, ta)
        save_anchors(tgt, ta)
        _cstore._write_item(src.item_file(j.gid), stub_of(src, tgt, j, now))
        stats["files"] += 1
        stats["items"] += 1
        release_anchors(j, sa)
        save_anchors(src, sa)
    ta_now = anchors_of(tgt)
    for j in todo:                                         # the read-back, after every write
        problems = check_copy(src, tgt, j, sa0, ta_now)
        got = read_item(tgt.item_file(j.new_gid)) or {}
        before, after = tally(src, j.gid, j.item, sa0), tally(tgt, j.new_gid, got, ta_now)
        out(f"  {src.shown(j.gid)} -> {tgt.shown(j.new_gid)}: {'ok' if not problems else 'FAILED: ' + '; '.join(problems)}")
        out(f"      steps {before['steps']} -> {after['steps']}; anchors {before['anchors']} -> {after['anchors']}; answers {before['answers']} -> {after['answers']}; said {before['said']} -> {after['said']}")
        bad += bool(problems)
        diffs += [f"{src.shown(j.gid)} -> {tgt.shown(j.new_gid)}: {x}" for x in problems]
        stats["failed"] += bool(problems)
    return bad, diffs


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Move items from one board to another and leave a stub on each old number (docs/front-door.md, *Moving items to another board*).")
    ap.add_argument("--from-board", required=True, help="the board the items leave: its config's path, a folder of the boards folder, or the first board's name")
    ap.add_argument("--to-board", required=True, help="the board they go to")
    ap.add_argument("--item", action="append", default=[], metavar="N", help="an item to move (repeatable): a plain number, a number with a leading hash sign, the board name and a number joined by a hash sign, or the store's letter and number")
    ap.add_argument("--project", default=None, metavar="KEY", help="a project: every open item filed on page key KEY or a sub-page of it, and the completed ones within --done-within-days (default %d); combinable with --item. "
                    "The page key is kept on the target (--page KEY=NEW files it elsewhere); a project moves whole or not at all" % DONE_DAYS)
    ap.add_argument("--all-open", action="store_true", help="every open item of the old board")
    ap.add_argument("--done-within-days", type=int, default=None, metavar="N", help=f"also the completed items that closed within N days (default {DONE_DAYS} for an item named with --item; with --all-open they are added only when this is given)")
    ap.add_argument("--page", action="append", default=[], metavar="OLD=NEW", help="file the items of page key OLD on page NEW of the target (repeatable)")
    ap.add_argument("--map", action="append", default=[], metavar="OLD=NEW", help="rewrite the name OLD to NEW (an agent or a member of the target board) in the mover, needs, contact, observers and open step-line actors of each open item's copy "
                    "(repeatable; never on the old board's stub, never on a completed item). Without it the names are copied unchanged; the `unlisted names:` section of the dry run lists the ones the target does not know")
    ap.add_argument("--boards-dir", default="", help="the folder of the boards (default: [board_create] boards_dir)")
    ap.add_argument("--create-issues", action="store_true", help="the target numbers its items by GitHub issue: allow one issue per item (an issue an earlier, stopped run made is used again, never made twice)")
    mode = ap.add_mutually_exclusive_group()
    mode.add_argument("--dry-run", action="store_true", help="print what would move and write nothing (the default)")
    mode.add_argument("--apply", action="store_true", help="move them")
    a = ap.parse_args(argv)
    # off the server box the boards here are an old copy, so refuse before the access log line and the first read
    why = _cfg.record_host_refusal("uv run --project ~/stackshot --extra server python ~/stackshot/tools/move_item.py", sys.argv[1:] if argv is None else argv)
    if why:
        print(f"move_item: {why}", file=sys.stderr)
        return 1
    stats: dict[str, int] = {}
    ledger = _Ledger(a, stats)
    try:
        pages = {}
        for p in a.page:
            old, sep, new = p.partition("=")
            if not sep or not old.strip() or not new.strip():
                raise MoveError(f"--page takes OLD=NEW, got {p!r}")
            pages[old.strip()] = new.strip()
        names = {}
        for p in a.map:
            old, sep, new = p.partition("=")
            if not sep or not old.strip() or not new.strip():
                raise MoveError(f"--map takes OLD=NEW, got {p!r}")
            names[old.strip()] = new.strip()
        project = (a.project or "").strip().strip("/")
        if a.project is not None and not project:
            raise MoveError("--project takes a page key such as projects/name")
        src, tgt = resolve_board(a.from_board, a.boards_dir), resolve_board(a.to_board, a.boards_dir)
        ledger.boards(src, tgt)
        rc = run(src, tgt, a.item, a.all_open, a.done_within_days, pages, a.apply, a.create_issues, stats=stats, project=project, names=names)
        ledger.end(("done" if not (stats.get("refused") or stats.get("failed")) else "failed" if stats.get("failed") else "refused") if rc in (0, 1) else "failed", rc)
        return rc
    except MoveError as e:
        print(f"move_item: {e}", file=sys.stderr)
        ledger.end("failed" if stats.get("files") else "refused", 2, error=e)
        return 2
    except BaseException as e:      # a crash (also an interrupt): the start line is written already, this is its failed line
        ledger.end("failed", 1, error=e)
        raise


class _Ledger:
    """The run ledger: one `move_start` and one `move_end` line in the access log (core/access_log.py, docs/access-log.md) for each run of this tool, the dry run included. The start line holds who ran it (the
    operating-system user), the two boards (a name, never a path), how many items were named (or that all open ones were) and whether it is a dry run; the end line holds the outcome (done, refused, failed),
    the items stubbed and item files written, the exit code and, on a refusal or a failure, the class of the error. Never an item's text, never a path. A log that cannot be written never stops a move."""

    def __init__(self, a: argparse.Namespace, stats: dict[str, int]):
        self.stats, self.ended = stats, False
        self.dry = not a.apply
        self.src, self.tgt = self._label(a.from_board), self._label(a.to_board)
        self.named = len(a.item)
        self.all_open = bool(a.all_open)
        try:
            self.who = getpass.getuser()
        except Exception:  # noqa: BLE001
            self.who = os.environ.get("USER", "")
        self._write("move_start", "ok", {"from": self.src, "to": self.tgt, "items_named": self.named, "all_open": self.all_open, "dry_run": self.dry})

    @staticmethod
    def _label(arg: str) -> str:
        """A board as the line shows it: its name when the argument is one, else (a path) the folder's own name, never the path."""
        return Path(str(arg).rstrip("/")).name if "/" in str(arg) and not str(arg).endswith(".toml") else ("(config file)" if str(arg).endswith(".toml") else str(arg))

    def boards(self, src: Board, tgt: Board) -> None:
        self.src, self.tgt = src.name, tgt.name

    def _write(self, name: str, outcome: str, detail: dict[str, Any], reason: str = "") -> None:
        try:
            from stackshot.core import access_log
            access_log.event(name, outcome, actor=self.who, board=self.src, reason=reason, detail=detail)
        except BaseException:  # noqa: BLE001  — the move is never stopped by its record
            pass

    def end(self, outcome: str, rc: int, error: BaseException | None = None) -> None:
        if self.ended:
            return
        self.ended = True
        detail = {"from": self.src, "to": self.tgt, "dry_run": self.dry, "outcome": outcome, "exit": rc, "items_moved": self.stats.get("items", 0), "files_written": self.stats.get("files", 0),
                  "items_refused": self.stats.get("refused", 0), "items_failed": self.stats.get("failed", 0)}
        if error is not None:
            detail["error_class"] = error.__class__.__name__
        self._write("move_end", {"done": "ok", "refused": "refused", "failed": "error"}[outcome], detail, reason=outcome if outcome != "done" else "")


if __name__ == "__main__":
    sys.exit(main())
