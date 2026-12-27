"""tools/bare_board_id_report.py — list the open items and the canvases, on every board, whose text writes an item in the old single-board id form (the word for the board, a hash and a
number, with no board name before the hash: it does not say which board it means), and with --apply write each such id with the board's name. Stdlib only, Python 3.11+.

  python3 stackshot/tools/bare_board_id_report.py                 the dry run: counts and ids per board, nothing written
  python3 stackshot/tools/bare_board_id_report.py --json         the same as JSON
  python3 stackshot/tools/bare_board_id_report.py --apply --board NAME [--sender WORDS]

What is read: for each board of the board list (core/boards.listing) its open items' subject, description, ask, goal, brief, reason, wait texts and the words of each step, and the current page of
each canvas. A closed item is not read. A form inside a code span or a fenced block is literal text and does not count. The dry run prints, per board, the items and canvases (shown id, field names,
how many ids) and, of those, how many ids can be corrected: one that is the words of a link whose address names the board (`<board>/items/N` or the older `?item=<board>/N`, the same N), or one in an item of a board that has a
name (the item's own board). A board with no name of its own is named in a line and only its link-named ids count. The text of an item is never printed.

--apply posts, for the one board named by --board, one write per item or canvas to the live server (POST /client/bare-board-id with this machine's token; for another board, that board's token or
$STACKSHOT_CLIENT_PASS_<BOARD>, as for every client write). The server computes the corrected text itself from what it holds now, so a write never rests on a stale copy, and corrects only the ids
that have one answer; an item is a filing edit (its state clock and confirm stay), a canvas a new revision (the page it replaces stays as a version). The caller's token must be a machine in
[model] rebullet_machines. A board that is not the one the server answers for is never written. Exit 0 · 1 when --apply could not write something."""
from __future__ import annotations
import os as _os, sys as _sys
if not __package__:   # started as a script (python3 stackshot/<area>/<name>.py): the checkout must be importable
    _here = _os.path.dirname(_os.path.abspath(__file__))
    _sys.path[:] = [_os.path.dirname(_os.path.dirname(_here))] + [p for p in _sys.path if _os.path.abspath(p or ".") != _here]

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Callable

from stackshot.core import boards as _boards  # noqa: E402
from stackshot.model import bare_board_id as _bbi  # noqa: E402
from stackshot.tools import next_report as _nr  # noqa: E402


def _canvases(b: _boards.Board) -> list[tuple[int, str]]:
    """(number, the current page's text) of each canvas of the board's state folder that has a readable current page."""
    out: list[tuple[int, str]] = []
    root = Path(b.state) / "canvas" if b.state is not None else None
    if root is None or not root.is_dir():
        return out
    for d in sorted((p for p in root.iterdir() if p.name.isdigit()), key=lambda p: int(p.name)):
        try:
            rec = json.loads((d / "canvas.json").read_text(encoding="utf-8"))
            sha = rec["current"]["sha256"]
            if len(sha) == 64 and sha.isalnum():
                out.append((int(d.name), (d / f"{sha}.html").read_text(encoding="utf-8")))
        except (OSError, ValueError, KeyError, TypeError):
            continue
    return out


def _count(text: str, own: str) -> tuple[int, int, int]:
    """(ids written in the old form, ids a link names, ids that take `own`)."""
    _, via_link, via_own = _bbi.fix(text, own)
    return len(_bbi.RX.findall(_bbi._masked(text))), via_link, via_own


def board_row(b: _boards.Board) -> dict[str, Any]:
    name = _boards.board_name_of(b)
    own = "" if not name or name.lower() == _bbi.OLD_WORD else name
    row: dict[str, Any] = {"board": name, "named": bool(own), "items": [], "canvases": [], "ids": 0, "fixable": 0, "unreadable": 0}
    if b.store is not None:
        skipped: list[Path] = []
        for gid, it in sorted(_nr.load_all(b.store, skipped).items()):
            if it.get("status") == "completed":
                continue
            hits = _bbi.item_texts(it)
            if hits:
                ids = fix = 0
                for _, t in hits:
                    n, k, o = _count(t, own)
                    ids, fix = ids + n, fix + k + o
                row["items"].append({"id": gid, "fields": [k for k, _ in hits], "ids": ids, "fixable": fix})
                row["ids"], row["fixable"] = row["ids"] + ids, row["fixable"] + fix
        row["unreadable"] = len(skipped)
    for number, text in _canvases(b):
        if _bbi.found(text):
            n, k, o = _count(text, own)
            row["canvases"].append({"number": number, "ids": n, "fixable": k + o})
            row["ids"], row["fixable"] = row["ids"] + n, row["fixable"] + k + o
    return row


def read() -> dict[str, Any]:
    bs, skipped = _boards.listing()
    return {"boards": [board_row(b) for b in bs], "unreadable": [f"{n}: {w}" for n, w in skipped]}


def lines(res: dict[str, Any]) -> list[str]:
    out = []
    for r in res["boards"]:
        out.append(f"board {r['board'] or '(no name)'}: {len(r['items'])} open item(s) and {len(r['canvases'])} canvas(es) with the old form, {r['ids']} id(s), {r['fixable']} correctable"
                   + ("" if r["named"] else " (no board name: only a link's own board counts)") + (f", {r['unreadable']} item file(s) not read" if r["unreadable"] else ""))
        out += [f"  item {i['id']}: {', '.join(i['fields'])} ({i['ids']} id(s), {i['fixable']} correctable)" for i in r["items"]]
        out += [f"  canvas {c['number']} ({c['ids']} id(s), {c['fixable']} correctable)" for c in r["canvases"]]
    out += [f"not read: {u}" for u in res["unreadable"]]
    out.append("total: " + str(sum(r["ids"] for r in res["boards"])) + " id(s), " + str(sum(r["fixable"] for r in res["boards"])) + " correctable. DRY RUN: nothing was written; --apply --board NAME writes.")
    return out


def apply(row: dict[str, Any], sender: str, post: Callable[..., tuple[int, Any]]) -> tuple[int, list[str]]:
    """Post one write per item or canvas of the board's row that has an id to correct → (how many failed, the lines to print)."""
    bad, out = 0, []
    jobs = [({"item": i["id"]}, i["id"]) for i in row["items"] if i["fixable"]] + [({"canvas": c["number"]}, f"canvas {c['number']}") for c in row["canvases"] if c["fixable"]]
    for body, label in jobs:
        code, d = post("bare-board-id", {**body, "sender": sender}, 60.0)
        if code == 200 and isinstance(d, dict):
            out.append(f"{d.get('action')} {label}: {d.get('via_link', 0)} by link, {d.get('via_own', 0)} by the board's name")
        else:
            bad += 1
            out.append(f"left alone {label}: {d.get('error') if isinstance(d, dict) else d} (HTTP {code})")
    return bad, out


def main(argv: list[str] | None = None, post: Callable[..., tuple[int, Any]] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="bare_board_id_report.py", description="Open items and canvases whose text names an item in the old single-board id form (dry run; --apply writes).")
    ap.add_argument("--json", action="store_true", help="print the dry run as JSON")
    ap.add_argument("--apply", action="store_true", help="write the corrections of the board --board names through the live server")
    ap.add_argument("--board", default="", help="with --apply: the board whose texts are corrected (the board the server answers for)")
    ap.add_argument("--sender", default="bare-board-id", help="the name the record keeps of the script's writes")
    a = ap.parse_args(argv)
    try:
        res = read()
    except Exception as ex:  # noqa: BLE001 — a report first
        print(f"bare_board_id_report: not read ({type(ex).__name__}: {ex})", file=sys.stderr)
        return 1
    if not a.apply:
        print(json.dumps(res, ensure_ascii=False, indent=1) if a.json else "\n".join(lines(res)))
        return 0
    row = next((r for r in res["boards"] if a.board and r["board"].casefold() == a.board.casefold()), None)
    if row is None:
        print("--apply takes --board NAME, a board of the board list", file=sys.stderr)
        return 1
    if post is None:
        from stackshot.fleet import client as _client  # noqa: E402  — only an apply needs this machine's token and the server's address
        post = _client.post
    bad, out = apply(row, a.sender.strip() or "bare-board-id", post)
    print("\n".join(out) or "nothing to correct")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
