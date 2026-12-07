#!/usr/bin/env python3
"""tools/freeze.py: hold a set of items behind ONE freeze item, and wake them all in one pass when it closes.

    python3 tools/freeze.py create --board B --reason "release freeze" --items a12 a31 a40 --sender SESSION [--project projects/x] [--mover SESSION] [--skip-unfit]
    python3 tools/freeze.py status --board B [--freeze a900]

A freeze is a plain item (subject `Freeze: <reason>`) that the listed items wait after (`after`). Completing it releases every item that waits on it in one pass (service/wakes.py,
release_after): the same close that releases one waiter releases them all. An `after` cannot name an item of another board, so each board gets a freeze item of its own.

The recipe is narrow on purpose. The server holds an item behind `after` only when the item is alive and its mover is a session. These are refused, by name and state, and left as they
were (nothing is rewritten to make them fit):
  * missing, or not alive (completed, or already a moved stub);
  * awaiting the owner's decision (a decision need, an ask, the owner as the mover);
  * already parked (a hold, a wake or an `until`), or already waiting after another item;
  * in stored state `doing`;
  * on an external wait (a relay, an anchor, an event or a list of waits): the watchers end it, and the tool checks nothing about it;
  * carrying a hand-off wake, or an end in any other field (`ask_by` on a wait that is no relay, the legacy `chase` or `end`): the server makes no 14-day end for it;
  * with no session as its mover.
`create` with any such item changes nothing and exits 1, unless `--skip-unfit`: then the fit items freeze, and the run prints each item left out and why. A fit item is read back after
the write: one the server did not hold is reported and exits 1.

An `after` wait carries the server's 14-day backstop `until`: a freeze left open longer than that releases its items by that day. `create` prints the thaw instruction: the close of
the freeze item, with the `outcome_text` the close needs.

`status` lists each open freeze item of the board, the items that wait after it, and each one's state.

A board is named as `tools/move_item.py` names one (the path of its stackshot.toml, a folder of `[board_create] boards_dir`, or the first board's own name). Exit 0 done, 1 an item
refused or a check failed, 2 a board or an argument that cannot be used."""
from __future__ import annotations

import argparse
import os
import re
import shlex
import sys
import time
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
for _p in (str(ROOT), str(Path(__file__).resolve().parent)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import move_item as _mi                               # noqa: E402  (board resolution and store reads, shared with the move tool; it imports stackshot.core.config, which fixes its config file at import)
from stackshot.core import config as _cfg            # noqa: E402  (the config the server modules load: boot() holds it against the named board's)

SUBJECT = "Freeze: "
MARK = "freeze item (tools/freeze.py)"
BACKSTOP_DAYS = 14


class FreezeError(Exception):
    """A board or an argument that cannot be used: the message is what the operator is told."""


def boot(board: "_mi.Board") -> None:
    """Refuse (FreezeError, exit 2, nothing written) unless the config the server modules loaded is the named board's. stackshot.core.config fixes its file at import (STACKSHOT_CONFIG, else the
    default config), so a tool started on another config would classify one board and write the other. `main(reexec=True)` starts the tool again under the board's config before any write."""
    want = Path(board.config).resolve()
    have = Path(_cfg.PATH).resolve()
    if have != want:
        raise FreezeError(f"the server modules loaded {have}, not the config of board {board.name} ({want}): nothing was written; run the tool with STACKSHOT_CONFIG={want}")
    from stackshot.web import server                  # noqa: F401  (installs the hooks the write path reads)


def gid_of(board: "_mi.Board", raw: str) -> str:
    """`a12`, `#12` or a bare `12` as an id of the board."""
    t = raw.strip().lower()
    t = t.split("#", 1)[1] if "#" in t else t
    if t.isdigit():
        return f"{board.issue_letter if board.issue_ids else board.local_letter}{t}"
    if re.fullmatch(r"[a-z]\d+", t):
        return t
    raise FreezeError(f"{raw!r} is not an item id of board {board.name} (a12, #12 or 12)")


def read(board: "_mi.Board", gid: str) -> "dict[str, Any] | None":
    p = board.item_file(gid)
    return _mi.read_item(p) if p.is_file() else None


def verdict(board: "_mi.Board", item: dict[str, Any]) -> str:
    """"" when the server holds this item behind an `after`; else the state it is in, in words."""
    from stackshot.core import members as _members
    from stackshot.model import model as _model
    from stackshot.model import states as _states
    from stackshot.model import needs as _needs
    from stackshot.service import gates as _gates
    from stackshot.waits import waiting as _wt
    meta = _mi.meta_of(item)

    def open_after(it: dict[str, Any]) -> list[str]:
        return [g for g in _wt.after_of(_mi.meta_of(it)) if (read(board, g) or {}).get("status") == "open"]

    mod = _model.derive(item, time.time(), open_after)
    if item.get("status") == "completed" or mod.state == _model.DEAD:
        return "not alive (completed)"
    if any(x.lower() == "decision" for x in _needs._needs_of(meta)) or meta.get("ask") or (mod.state == _model.ALIVE and mod.today in _model.OWNER_STATES):
        return "awaiting the owner's decision"
    if mod.state == _model.WAITING:
        kind = _wt.kind_of(meta)
        if kind in ("relay", "anchor", "event", "list"):
            return f"on an external wait ({kind})"
        if open_after(item):
            return "already waiting after " + ", ".join(open_after(item))
        return "already parked (a hold, a wake or an until)"
    if _states.stored(item) == "doing":
        return "in stored state doing"
    if _wt.wake_value(meta):
        return "carrying a hand-off wake (it would release at its own date, not at the thaw)"
    if _gates.holds_end(meta):
        fields = [k for k in ("until", "wake", "ask_by", *_states.DATE_FIELDS) if _model.clean(meta.get(k))]
        return f"holding an end of its own ({', '.join(fields)}): the server makes no 14-day end for it"     # the server's own test (gates.holds_end), so the tool and the server never differ on it
    who = mod.mover or ""
    if not who or _members.is_member(who):
        return "awaiting the owner's decision" if who else "with no session as its mover"
    return ""


def sort_items(board: "_mi.Board", gids: list[str]) -> "tuple[list[str], list[tuple[str, str]]]":
    fit: list[str] = []
    unfit: list[tuple[str, str]] = []
    for g in dict.fromkeys(gids):
        it = read(board, g)
        if it is None:
            unfit.append((g, "no such item on this board"))
            continue
        why = verdict(board, it)
        (unfit.append((g, why)) if why else fit.append(g))
    return fit, unfit


def project_of(board: "_mi.Board", gids: list[str], given: str) -> str:
    if given:
        return given
    seen = {str(_mi.meta_of(read(board, g) or {}).get("project") or "") for g in gids}
    seen.discard("")
    if len(seen) != 1:
        raise FreezeError("the items sit in " + (f"{len(seen)} projects ({', '.join(sorted(seen))})" if seen else "no project") + ": say --project")
    return seen.pop()


def thaw_text(gid: str, reason: str) -> str:
    text = f"- thawed: {reason} is over"
    return f'stackshot_complete item_id={gid} sender=<session> outcome=done reason="thawed" outcome_text={shlex.quote(text)}'


def create(board: "_mi.Board", reason: str, items: list[str], sender: str, project: str = "", mover: str = "", skip_unfit: bool = False, out: Any = None) -> int:
    out = out or sys.stdout
    if re.search(r"[\r\n]", reason):
        raise FreezeError("the reason holds a newline: give it on one line (it is the freeze item's subject and part of the thaw line)")
    boot(board)
    gids = [gid_of(board, x) for x in items]
    fit, unfit = sort_items(board, gids)
    for g, why in unfit:
        print(f"unfit {g}: {why}", file=out)
    if unfit and not skip_unfit:
        print(f"nothing frozen: {len(unfit)} of {len(gids)} items cannot be held behind a freeze (--skip-unfit freezes the fit ones)", file=out)
        return 1
    if not fit:
        print("nothing frozen: no fit item", file=out)
        return 1
    mover = mover or sender
    from stackshot.web.tools import create as _wt_create
    from stackshot.service import update as _update_svc
    desc = f"- Goal: hold {len(fit)} items until this one closes\n- This is a {MARK}: the items below wait after it\n- Items: {', '.join(fit)}\n- Done when {reason} is over; close it to wake them all"
    proj = project_of(board, fit, project)              # before any write: items in more than one project need --project
    try:
        reply = _wt_create._create(subject=SUBJECT + reason, description=desc, project=proj, owner=sender, needs=[mover], mover=mover,
                                   next=f"{mover}: keep the freeze open until {reason} is over, then close it")
    except Exception as e:  # noqa: BLE001
        print(f"refused: the freeze item was not created, nothing is frozen: {e}", file=out)
        return 1
    m = re.search(r"created ([a-z]\d+)", reply or "")
    if not m:
        print(f"the freeze item was not created: {reply}", file=out)
        return 1
    fid = m.group(1)
    print(f"freeze item {fid}: {reply.strip().splitlines()[0] if reply else ''}", file=out)
    done: list[str] = []
    failed: list[str] = []
    for g in fit:
        try:
            _update_svc._update(g, sender=sender, after=[fid])
        except Exception as e:  # noqa: BLE001
            print(f"refused {g}: {e}", file=out)
            failed.append(g)
            continue
        now = read(board, g) or {}
        if _held(board, now, fid):
            print(f"frozen {g}", file=out)
            done.append(g)
        else:
            meta = _mi.meta_of(now)
            print(f"not held {g}: the write was accepted but the item does not wait after {fid} (stored wait kind {meta.get('wait_kind') or '-'}, until {meta.get('until') or '-'})", file=out)
            failed.append(g)
    print(f"{len(done)} frozen, {len(unfit)} skipped, {len(failed)} failed; the server's 14-day backstop wakes them by that day if the freeze stays open", file=out)
    if failed:
        print(f"partly frozen: freeze item {fid} holds {', '.join(done) or 'no item'}; failed: {', '.join(failed)}. Nothing is rolled back: completing {fid} thaws the frozen ones; look at the failed ones with `freeze status --board {board.name}` and their own state", file=out)
    print(f"thaw: {thaw_text(fid, reason)}", file=out)
    return 1 if failed else 0


def _held(board: "_mi.Board", item: dict[str, Any], fid: str) -> bool:
    """Read back from the store: the item is open and stores `after` the freeze item, which is open; its wait reads as one on an item, with the end day stored, and the model reads it as waiting."""
    from stackshot.model import model as _model
    from stackshot.waits import waiting as _wt
    meta = _mi.meta_of(item)
    if item.get("status") != "open" or (read(board, fid) or {}).get("status") != "open" or fid not in _wt.after_of(meta):
        return False
    if _wt.kind_of(meta) != "item" or not _wt.stored_until(meta):
        return False
    mod = _model.derive(item, time.time(), lambda it: [g for g in _wt.after_of(_mi.meta_of(it)) if (read(board, g) or {}).get("status") == "open"])
    return mod.state == _model.WAITING


def status(board: "_mi.Board", freeze: str = "", out: Any = None) -> int:
    out = out or sys.stdout
    boot(board)
    files = _mi.item_files(board)
    items = {g: _mi.read_item(p) for g, p in files}
    freezes = [g for g, it in items.items() if it and str(it.get("subject") or "").startswith(SUBJECT) and MARK in str(it.get("description") or "")]
    if freeze:
        freezes = [g for g in freezes if g == gid_of(board, freeze)]
    stuck = shown = 0
    for f in freezes:
        waiters = [g for g, it in items.items() if it and it.get("status") == "open" and f in (_mi.meta_of(it).get("after") or [])]
        closed = items[f].get("status") == "completed"
        if closed and not waiters:
            continue
        shown += 1
        if closed:
            stuck += len(waiters)
            print(f"{f}: {items[f]['subject']}  is closed, but {len(waiters)} item(s) still wait after it (the release did not reach them; each is released by its own end day, or by `update clear_after`)", file=out)
        else:
            print(f"{f}: {items[f]['subject']}  ({len(waiters)} waiting)", file=out)
        for g in waiters:
            meta = _mi.meta_of(items[g])
            print(f"  {g}: {items[g].get('subject')}  until {meta.get('until') or '-'}", file=out)
    if not shown:
        print(f"no open freeze item on board {board.name}", file=out)
    return 1 if stuck else 0


def _argv_of(a: argparse.Namespace) -> list[str]:
    """The parsed arguments as a command line again."""
    v = ["--board", a.board]
    if a.boards_dir:
        v += ["--boards-dir", a.boards_dir]
    if a.cmd == "status":
        return ["status", *v, *(["--freeze", a.freeze] if a.freeze else [])]
    return ["create", *v, "--reason", a.reason, "--items", *a.items, "--sender", a.sender, "--mover", a.mover, "--project", a.project, *(["--skip-unfit"] if a.skip_unfit else [])]


def main(argv: "list[str] | None" = None, reexec: bool = False) -> int:
    ap = argparse.ArgumentParser(prog="freeze", description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("create", help="make a freeze item and hold the fit items behind it")
    c.add_argument("--board", required=True)
    c.add_argument("--reason", required=True)
    c.add_argument("--items", nargs="+", required=True)
    c.add_argument("--sender", required=True, help="the session making the freeze: the freeze item's keeper (and its mover unless --mover)")
    c.add_argument("--mover", default="")
    c.add_argument("--project", default="")
    c.add_argument("--skip-unfit", action="store_true")
    c.add_argument("--boards-dir", default="")
    s = sub.add_parser("status", help="the open freeze items of a board and what waits behind them")
    s.add_argument("--board", required=True)
    s.add_argument("--freeze", default="")
    s.add_argument("--boards-dir", default="")
    a = ap.parse_args(argv)
    try:
        board = _mi.resolve_board(a.board, a.boards_dir)
        cfg = Path(board.config).resolve()
        if reexec and cfg != Path(_cfg.PATH).resolve() and not os.environ.get("FREEZE_REEXEC"):
            # the name is resolved this once: the new process gets the config path, so it never looks the name up again under the board's own config (which may know no boards folder)
            a.board, a.boards_dir = str(cfg), ""
            had = os.environ.get("STACKSHOT_CONFIG")
            os.environ["STACKSHOT_CONFIG"] = str(cfg)      # the server modules read it at import: start again under the board's own config, before any write
            os.environ["FREEZE_REEXEC"] = "1"
            try:
                os.execv(sys.executable, [sys.executable, str(Path(__file__).resolve()), *_argv_of(a)])
            except OSError as e:
                os.environ.pop("FREEZE_REEXEC", None)
                (os.environ.__setitem__("STACKSHOT_CONFIG", had) if had is not None else os.environ.pop("STACKSHOT_CONFIG", None))
                raise FreezeError(f"cannot start again under the config of board {board.name} ({cfg}): {e}; nothing was written") from e
        if a.cmd == "create":
            return create(board, a.reason.strip(), a.items, a.sender, a.project, a.mover, a.skip_unfit)
        return status(board, a.freeze)
    except (FreezeError, _mi.MoveError) as e:
        print(f"freeze: {e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main(reexec=True))
