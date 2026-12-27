"""tools/slack_channel_dryrun.py — list the Slack channel anchors the shared-board rule (`[consent] slack_channels_from`) would take out of watching. Reads only; writes nothing.

    tools/slack_channel_dryrun.py [--anchors FILE]

Each line is one anchor on one item: `item  project  board  host` (tab separated), where item is the item id the anchor is scoped to or `project-wide`, project is the page that holds the anchor, board is
this board's name and host is the host of the anchor's URL (never its path, so no channel or message id, and no message text). A board that is personal is not affected by the rule: the list is then empty.
This instance's own board and every other board its boards folder lists ([board_create] boards_dir) are read, each by its anchors file; --anchors reads a copy of one anchors file instead (the instance named by STACKSHOT_CONFIG, the default config otherwise, judges its kind). The rule's state (live or not yet) goes to stderr.
Exit 0 · 1 for an anchors file that does not read · 2 for wrong arguments."""
from __future__ import annotations
import os as _os, sys as _sys
if not __package__:   # started as a script (python3 stackshot/<area>/<name>.py): the checkout must be importable
    _here = _os.path.dirname(_os.path.abspath(__file__))
    _sys.path[:] = [_os.path.dirname(_os.path.dirname(_here))] + [p for p in _sys.path if _os.path.abspath(p or ".") != _here]

import argparse
import json
import sys
from typing import Any
from urllib.parse import urlsplit

from stackshot.anchors import anchor_scope as _scope
from stackshot.anchors import anchors as _anc
from stackshot.core import boards as _boards
from stackshot.core import config as _cfg


def host_of(url: str) -> str:
    """The host of a URL, and only that; a raw `slack:<id>` anchor has none and reads `slack`."""
    u = str(url or "").strip()
    return (urlsplit(u).hostname or "") if "://" in u else u.split(":", 1)[0]


def affected(store: Any, board: str, kind: str) -> list[tuple[str, str, str, str]]:
    """[(item, project, board, host)] for every Slack channel anchor the rule would drop on a board of this kind, one row per item it is scoped to (`project-wide` when it names none); [] on a personal board."""
    if kind == "personal" or not isinstance(store, dict):
        return []
    rows: list[tuple[str, str, str, str]] = []
    for page in sorted(store):
        for e in _scope.clean_entries(store.get(page)):
            if not _anc.is_slack_channel(_anc.anchor_id(_anc.split_fragment(e["url"])[0]) or ""):
                continue
            for g in (e["items"] or ["project-wide"]):
                rows.append((g, page, board, host_of(e["url"])))
    return sorted(set(rows))


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    ap = argparse.ArgumentParser(description="List the Slack channel anchors the shared-board rule would affect. Reads only.")
    ap.add_argument("--anchors", metavar="FILE", help="a copy of the anchors file to read instead of this instance's own")
    a = ap.parse_args(argv)
    if not a.anchors:      # this instance's own anchors files; a file named with --anchors is read on purpose
        why = _cfg.record_host_refusal("python3 ~/stackshot/stackshot/tools/slack_channel_dryrun.py", argv)
        if why:
            print(f"slack-channel-dryrun: {why}", file=sys.stderr)
            return 1
    try:
        if a.anchors:
            with open(a.anchors, encoding="utf-8") as f:
                store = json.load(f)
        else:
            store = _anc.load()
    except (OSError, ValueError) as e:
        print(f"anchors not read: {str(e)[:160]}", file=sys.stderr)
        return 1
    kind = _cfg.board_kind()
    rows = affected(store, _boards.MAIN, kind)
    if not a.anchors:      # the other boards this machine's boards folder lists, each by its own anchors file (a read of the file, no process started)
        try: others = [b for b in _boards.listing()[0] if not b.main]
        except Exception as e:  # noqa: BLE001
            others = []; print(f"boards not listed: {str(e)[:160]}", file=sys.stderr)
        for b in others:
            try:
                with open(b.store / "anchors.json", encoding="utf-8") as f:
                    rows += affected(json.load(f), b.name, b.kind)
            except (OSError, ValueError, TypeError):
                print(f"board {b.name}: anchors not read", file=sys.stderr)
    for r in rows:
        print("\t".join(r))
    day = _anc.slack_channels_from()
    state = "live" if _anc.channel_rule_live() else ("not live until " + day.isoformat() if day else "not live: [consent] slack_channels_from is unset")
    print(f"{len(rows)} Slack channel anchor row(s) on a board that is not personal; the rule is {state}; nothing written", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
