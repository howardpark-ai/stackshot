"""tools/board_leftover_report.py — the measures of the first two stages of the board-boundaries plan, read only.

    tools/board_leftover_report.py [--board NAME [--page KEY]... [--brain NAME]] [--json]

Stage 1 (every board `boards.listing()` finds), one line for each board and a total line:
  agents          the agents on the `agents` map of a project of the board's own record (`boards.agent_boards`; an archived project is skipped)
  off name        of those, the ones whose name does not start with `<board name>-` (`page_agent_report.off_names`, asked for that board: the same exemptions, `[board] name_exempt`, a personal board's user agent
                  and an agent another board's own roles hold). A board with no name of its own is not checked (shown as `-`)
  on two boards   of those, the ones another board lists too (`board_check.on_two_boards`: the check `stackshot board check` and the audit make)
  changed cells   the dry run of moving the agent lists into the board's own record: an agent entry the move would add. Two sources, both read from the board's own files and nothing written:
                  a pending agent of an active project that has an entry (`pending_agents` of the record file) the entry does not list yet, and a session of the board's own roles (`roles-own.json` of its
                  state folder, an entry that is not renamed away) that no project of its record lists and that is no personal board's user agent. Not a cell: a session whose project is an archived entry of
                  the record (the page of a retired project still names its agents; the move folds nothing into an archived entry), and a session that another board's record lists (it is that board's agent:
                  adding it here would put it on two boards). 0 when each board's own record already holds its agents.

Stage 2 (only with `--board`), what is left of some projects on one board: `--board` is a board of the listing by its folder name, its `[behind_frontdoor] board_name`, or the main board when that is its name; `--page` (repeatable) is a
project page key, and `--brain` the name of a `[[brains]]` entry:
  open items      items not completed whose project page is one of the `--page` keys or a page under one of them (an item filed by a project id reads through the board's record): count, then id and subject
  agents          the agents of those projects (active ones) in the board's record: count and names, and how many of them are still named `<board name>-...`
  brain routes    the `[[brains]]` entries of the board's config named `--brain`: count and the entry's number of slugs and prefixes. No path, home or secret file is read out.

Prints counts and ids, subjects and agent names only. Exit 0 always: a report, not a gate. A board or file that cannot be read is named in a line of its own and counts nothing. Writes nothing."""
from __future__ import annotations
import os as _os, sys as _sys
if not __package__:   # started as a script (python3 stackshot/<area>/<name>.py): the checkout must be importable
    _here = _os.path.dirname(_os.path.abspath(__file__))
    _sys.path[:] = [_os.path.dirname(_os.path.dirname(_here))] + [p for p in _sys.path if _os.path.abspath(p or ".") != _here]

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from stackshot.core import boards as _boards  # noqa: E402
from stackshot.core import config as _cfg  # noqa: E402
from stackshot.tools import board_check as _bc  # noqa: E402
from stackshot.tools import next_report as _nr  # noqa: E402
from stackshot.tools import page_agent_report as _par  # noqa: E402



def _doc(b: _boards.Board) -> dict[str, Any]:
    """The board's project record file as a dict, {} when it has none or it does not read (agent_boards names an unreadable one)."""
    if b.store is None:
        return {}
    try:
        d = json.loads((b.store / _boards.RECORD_FILE).read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _entries(doc: dict[str, Any]) -> dict[str, dict[str, Any]]:
    sec = doc.get(_boards.RECORD_SECTION)
    return {str(k): v for k, v in sec.items() if isinstance(v, dict)} if isinstance(sec, dict) else {}


def _listed(entries: dict[str, dict[str, Any]]) -> dict[str, set[str]]:
    """{project id: agent names (case-folded)} of the active entries."""
    out: dict[str, set[str]] = {}
    for pid, e in entries.items():
        if str(e.get("status", "")).strip().lower() == "archived":
            continue
        ag = e.get("agents")
        out[pid] = {n.strip().casefold() for n in ag if isinstance(n, str)} if isinstance(ag, dict) else set()
    return out


def changed_cells(b: _boards.Board, users: set[str], elsewhere: frozenset[str] | set[str] = frozenset()) -> list[str]:
    """The agent entries a move of the agent lists into the record of `b` would add, as `<source>: <name>` (see the module text). `elsewhere`: the names (case-folded) another board's record lists. Reads only."""
    doc = _doc(b)
    ents = _entries(doc)
    archived = {str(e.get("page", "")).strip().strip("/") for e in ents.values() if str(e.get("status", "")).strip().lower() == "archived"}
    listed = _listed(ents)
    held = set().union(*listed.values()) if listed else set()
    out: list[str] = []
    pend = doc.get("pending_agents")
    for pid, m in sorted((pend if isinstance(pend, dict) else {}).items()):
        if pid not in listed or not isinstance(m, dict):
            continue                                            # no entry, or an archived one: nothing is folded
        for n in sorted(m):
            if isinstance(n, str) and n.strip().casefold() not in listed[pid]:
                out.append(f"pending of {pid}: {n}")
    if b.state is not None:
        try:
            got = json.loads((b.state / _boards.ROLES_FILE).read_text(encoding="utf-8")).get("sessions")
        except (OSError, ValueError, AttributeError):
            got = None
        for n, e in sorted((got if isinstance(got, dict) else {}).items()):
            if not isinstance(n, str) or not isinstance(e, dict) or not isinstance(e.get("role"), str) or e.get("renamed_to"):
                continue
            fold = n.strip().casefold()
            if str(e.get("project", "")).strip().strip("/") in archived:
                continue                                        # the page of a retired project still names it: the move folds nothing into an archived entry (as for a pending agent)
            if fold not in held and fold not in users and fold not in elsewhere:
                out.append(f"roles: {n}")
    return out


def stage1(boards: list[_boards.Board], skipped: list[tuple[str, str]]) -> dict[str, Any]:
    stored = [b for b in boards if b.store is not None]
    unreadable: list[tuple[str, str]] = []
    mine = _boards.agent_boards(stored, unreadable)
    two = _bc.on_two_boards(stored)
    users = _boards.user_agents(boards)
    rows = []
    for b in boards:
        held = sorted(n for n, where in mine.items() if any(w == b.name for w, _ in where))
        name = _boards.main_name() if b.main else _boards.board_name_of(b)
        off = sorted(f["name"] for f in _par.off_names(b, name)) if name else None
        cells = changed_cells(b, users, {n.strip().casefold() for n, where in mine.items() if any(w != b.name for w, _ in where)})
        rows.append({"board": b.name, "name": name, "agents": len(held), "off_name": None if off is None else len(off), "off_names": off or [],
                     "on_two_boards": sorted(n for n, where in two.items() if any(w == b.name for w, _ in where)), "changed_cells": cells})
    return {"boards": rows, "agents": sum(r["agents"] for r in rows), "changed_cells": sum(len(r["changed_cells"]) for r in rows),
            "unreadable": [f"{n}: {why}" for n, why in [*skipped, *unreadable]]}


def find_board(boards: list[_boards.Board], name: str) -> _boards.Board | None:
    for b in boards:
        if name in (b.name, _boards.board_name_of(b)) or (b.main and _boards.main_name() == name):
            return b
    return None


def _brains(b: _boards.Board) -> list[dict[str, Any]]:
    """The `[[brains]]` tables of the board's config, as the instance reads it (config.read lays an `include` base under it); the main board's are the process's own."""
    try:
        raw = _cfg.get("brains") if b.main else _cfg.read(Path(b.config)).get("brains")
    except (OSError, ValueError):
        return []
    return [e for e in raw if isinstance(e, dict)] if isinstance(raw, list) else []


def _page(v: Any, ids: dict[str, str]) -> str:
    v = str(v or "").strip().strip("/")
    v = v.removesuffix(".md")
    return ids.get(v, v)


def stage2(b: _boards.Board | None, name: str, pages: list[str], brain: str) -> dict[str, Any]:
    out: dict[str, Any] = {"board": name, "pages": pages, "brain": brain, "found": b is not None, "items": [], "agents": [], "named_for_board": [], "brain_routes": [], "notes": []}
    if b is None:
        out["notes"].append(f"no board named {name} in the listing")
        return out
    ents = _entries(_doc(b))
    ids = {pid: _boards.project_label(pid, e) for pid, e in ents.items()}
    mine = {pid for pid, label in ids.items() if any(label == p or label.startswith(p + "/") for p in pages)}
    out["agents"] = sorted({n for pid in mine if str(ents[pid].get("status", "")).strip().lower() != "archived"
                            for n in (ents[pid].get("agents") if isinstance(ents[pid].get("agents"), dict) else {}) if isinstance(n, str)})
    prefix = f"{_boards.board_name_of(b).casefold()}-"
    out["named_for_board"] = [n for n in out["agents"] if n.casefold().startswith(prefix)]
    if b.store is not None:
        skipped: list[Path] = []
        for gid, t in sorted(_nr.load_all(b.store, skipped).items()):
            meta = t.get("metadata") if isinstance(t.get("metadata"), dict) else {}
            page = _page(meta.get("project"), ids)
            if t.get("status") != "completed" and any(page == p or page.startswith(p + "/") for p in pages):
                out["items"].append({"id": gid, "subject": str(t.get("subject") or "")[:120], "page": page})
        if skipped:
            out["notes"].append(f"{len(skipped)} item file(s) could not be read")
    for e in _brains(b):
        if brain and str(e.get("name") or "").strip() == brain:
            out["brain_routes"].append({"name": brain, "slugs": len(e.get("slugs") or []), "prefixes": len(e.get("prefixes") or [])})
    return out


def read(board: str = "", pages: list[str] | None = None, brain: str = "") -> dict[str, Any]:
    boards, skipped = _boards.listing()
    keys = [str(p).strip().strip("/").removesuffix(".md") for p in pages or [] if str(p).strip()]
    return {"stage1": stage1(boards, skipped), "stage2": stage2(find_board(boards, board), board, keys, brain) if board else None}


def lines(res: dict[str, Any]) -> list[str]:
    s1, s2 = res["stage1"], res["stage2"]
    out = [f"stage 1: {len(s1['boards'])} board(s), {s1['agents']} agent(s)"]
    for r in s1["boards"]:
        off = "not checked (no name)" if r["off_name"] is None else f"{r['off_name']}" + (f" ({', '.join(r['off_names'])})" if r["off_names"] else "")
        two = f"{len(r['on_two_boards'])}" + (f" ({', '.join(r['on_two_boards'])})" if r["on_two_boards"] else "")
        out.append(f"board {r['board']}: agents {r['agents']}, off name {off}, on two boards {two}, changed cells {len(r['changed_cells'])}"
                   + (f" ({'; '.join(r['changed_cells'])})" if r["changed_cells"] else ""))
    out.append(f"changed cells: {s1['changed_cells']}")
    out += [f"not read: {u}" for u in s1["unreadable"]]
    if s2 is None:
        return out
    if not s2["found"]:
        return out + [f"stage 2: {s2['notes'][0]}"]
    items = s2["items"]
    out.append(f"stage 2 open items on {s2['board']}: {len(items)}" + "".join(f"\n  {i['id']} {i['subject']} ({i['page']})" for i in items))
    out.append(f"stage 2 agents still in the {s2['board']} record: {len(s2['agents'])}" + (f" ({', '.join(s2['agents'])})" if s2["agents"] else "")
               + f", named for the board: {len(s2['named_for_board'])}")
    routes = s2["brain_routes"]
    out.append(f"stage 2 brain routes to {s2['brain'] or '(none asked)'}: {len(routes)}" + "".join(f" (slugs {r['slugs']}, prefixes {r['prefixes']})" for r in routes))
    return out + [f"note: {n}" for n in s2["notes"]]


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(prog="board_leftover_report.py", description="Stage 1 and 2 measures of the board-boundaries plan (read only, always exit 0).")
    ap.add_argument("--board", default="", help="stage 2: the board whose leftovers are counted")
    ap.add_argument("--page", action="append", default=[], help="stage 2: a project page key whose items and agents are counted, with the pages under it (repeatable)")
    ap.add_argument("--brain", default="", help="stage 2: the name of a [[brains]] entry to look for in the board's config")
    ap.add_argument("--json", action="store_true", help="print the whole report as JSON")
    a = ap.parse_args(argv)
    try:
        res = read(a.board, a.page, a.brain)
    except Exception as ex:  # noqa: BLE001 — a report, not a gate
        print(f"board_leftover_report: not read ({type(ex).__name__}: {ex})", file=sys.stderr)
        return 0
    print(json.dumps(res, ensure_ascii=False, indent=1) if a.json else "\n".join(lines(res)))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
