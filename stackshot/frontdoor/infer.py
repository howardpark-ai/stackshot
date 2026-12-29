"""infer.py: the board of a call that names none, for a caller who is on several boards.

`Door.route` asks here only when the call has no `board` and the caller is on two boards or more; with one board, or a `board`, `route` decides without this module (its one exception, an item id of another of the caller's boards, is told there). The order, and the first step that decides wins:

  1. a qualified item id (`item_id` = `<board>#N` or `<board>#sN`) names the board by its name or alias. A name that is none of the caller's boards is the refusal of a board that is not theirs (the
     same text as for any name that does not exist, so nothing tells a caller that another person's board is there). `board#N` and `board-tmp-<machine>#N` fit every board and decide nothing;
  2. a bare id in a board's letter form (`s12`, `s#12`): the boards are asked (`GET /frontdoor/owns`, web/routes/door_owns.py) and exactly one that claims the shape is the board;
  3. the recipient (`to`: a session or a project page): the boards are asked, and exactly one that has it registered is the board;
  4. else the refusal that names the choices and the one-line fix (`board_required`).
A board that does not answer, or answers anything but yes, claims nothing: it never decides a call, and the call is then asked for its board as before. The question is read only, made with the front door's
credential and the caller's signed identity (`Backends.http_headers`), and bounded by `backend_timeout_seconds`.
"""
from __future__ import annotations

import asyncio
import sys
import urllib.parse
from typing import Any, Awaitable, Callable

from fastmcp.exceptions import ToolError

from stackshot.core import local_socket as _local

ITEM_ARG, RECIPIENT_ARG = "item_id", "to"      # the arguments of a board tool that carry an item id and a recipient
PATH = "/frontdoor/owns"      # web/routes/door_owns.py PATH (not imported: that module needs the server)
Probe = Callable[[str, str, "str | None", "str | None"], Awaitable["dict[str, Any] | None"]]      # (board id, caller, item, recipient) -> the board's answer, None when none


def split_id(item: str) -> tuple[str, str]:
    """(the word before the `#`, the number part) of an id written with a `#` and an optional letter before its digits; ("", "") for any other text. `sN` and `N` are both a number part."""
    word, sep, num = item.strip().partition("\x23")
    if not sep:
        return "", ""
    digits = num[1:] if num[:1].isalpha() else num
    return (word, num) if word and not any(c.isspace() for c in word) and digits.isascii() and digits.isdigit() else ("", "")


def is_bare(item: str) -> bool:
    """True for an id in a board's letter form (`s12`, or `s` + a hash + `12`: one letter, an optional hash, digits)."""
    t = item.strip().replace("\x23", "", 1)
    return len(t) > 1 and t[0].isalpha() and t[0].isascii() and t[1:].isascii() and t[1:].isdigit()


def qualified_name(item: str) -> str:
    """The board name an id `<board>#N` (or `<board>#sN`) is written with; "" for any other text, for a bare id, and for the words that fit every board (`board`, `board-tmp-<machine>`)."""
    name = split_id(item)[0]
    low = name.lower()
    return "" if not name or is_bare(item) or low == "board" or low.startswith("board-tmp-") else name


def quoted(names: list[str]) -> str:
    q = [f'"{n}"' for n in names]
    return q[0] if len(q) == 1 else ", ".join(q[:-1]) + " or " + q[-1]


def board_required(mine: list[str]) -> str:
    return f"board required: you are on {len(mine)} boards ({', '.join(mine)}); pass board={quoted(mine)} on this call."


def not_your_board(board: str, mine: list[str]) -> str:
    return f"board '{board}' is not one of your boards. You are on: {', '.join(mine)}."


async def over_http(door: Any, board: str, user: str, item: str | None, to: str | None) -> dict[str, Any] | None:
    """The answer of `GET /frontdoor/owns` of the board `board` for `user`; None when there is none (a board down, slow or refusing, or an answer that is no JSON object holding a true or false for each key asked)."""
    import httpx2 as httpx      # installed with the `server` extra, as the front door needs it
    try:
        hdr, auth = door.backends.http_headers(board, user)
        u = urllib.parse.urlsplit(door.backends.by_name[board].url)
        params = {k: v for k, v in (("item", item), ("to", to)) if v is not None}
        limit = door.settings.backend_timeout_seconds
        async with httpx.AsyncClient(trust_env=False, follow_redirects=False, timeout=httpx.Timeout(limit), headers=hdr, auth=auth,
                                     mounts=_local.mounts([door.backends.by_name[board].url])) as c:
            r = await asyncio.wait_for(c.get(f"{u.scheme}://{u.netloc}{PATH}", params=params), limit)
        got = r.json() if r.status_code == 200 and len(r.content) < 10_000 else None
        asked = [k for k, v in (("item", item), ("to", to)) if v is not None]
        if isinstance(got, dict) and all(isinstance(got.get(k), bool) for k in asked):
            return got
        print(f"owns probe of board {board}: no usable answer (HTTP {r.status_code})", file=sys.stderr, flush=True)
        return None
    except Exception as e:      # noqa: BLE001  (a question that fails is a board that claims nothing; the log says how: a timeout, a refused connection, ...)
        print(f"owns probe of board {board} failed: {e.__class__.__name__}", file=sys.stderr, flush=True)
        return None


async def claims(door: Any, mine: list[str], user: str, item: str | None, to: str | None) -> dict[str, dict[str, Any]]:
    """{board id: its answer} for the boards that answered."""
    probe: Probe = door.probe or (lambda b, u, i, t: over_http(door, b, u, i, t))
    got = await asyncio.gather(*(probe(b, user, item, to) for b in mine))
    return {b: g for b, g in zip(mine, got) if g}


def silent_board(names: list[str], shown: list[str]) -> str:
    """The refusal of a call whose pick would rest on one board's yes while another of the caller's boards did not answer (that one may have said yes too)."""
    who = ", ".join(f'"{n}"' for n in names)
    return f"board {who} did not answer, so this call cannot be placed on one board from its item id or recipient; pass board={quoted(shown)} on this call."


def conflict(item_board: str, to_board: str, shown: list[str]) -> str:
    """The refusal of an item id that one board claims and a recipient that only another has."""
    return f'the item id belongs to board "{item_board}" but the recipient is on board "{to_board}"; pass board={quoted(shown)} on this call.'


async def infer(door: Any, user: str | None, mine: list[str], args: dict[str, Any]) -> str:
    """The board id of a call with no `board` whose caller is on the boards `mine` (two or more), or the ToolError a client shows as it is."""
    shown = [door.name_of(n) for n in mine]
    item = args.get(ITEM_ARG) if isinstance(args.get(ITEM_ARG), str) else ""
    to = args.get(RECIPIENT_ARG) if isinstance(args.get(RECIPIENT_ARG), str) else ""
    word = split_id(item)[0]
    if word:
        hit = door.pick(mine, word)      # a board's name or alias before the hash names it first, a one-letter name included (`a#12` is board a's item, not a bare id)
        if hit is not None:
            return hit
    name = qualified_name(item)
    if name:
        raise ToolError(not_your_board(name[:60], shown))
    ask_item = item.strip() if is_bare(item) else None
    ask_to = to.strip() or None
    if user and (ask_item or ask_to):
        seen = await claims(door, mine, user, ask_item, ask_to)
        picks: dict[str, str] = {}
        for key, asked in (("item", ask_item), ("to", ask_to)):
            if asked:
                yes = [b for b in mine if seen.get(b, {}).get(key) is True]
                if len(yes) == 1:
                    picks[key] = yes[0]
        if picks:
            silent = [door.name_of(b) for b in mine if b not in seen]      # a board that answered no is an answer; one that did not answer may have said yes
            if silent:
                raise ToolError(silent_board(silent, shown))
            if len(set(picks.values())) > 1:
                raise ToolError(conflict(door.name_of(picks["item"]), door.name_of(picks["to"]), shown))
            return next(iter(picks.values()))
    raise ToolError(board_required(shown))
