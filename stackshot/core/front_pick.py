"""front_pick.py: which of a project's front agents is THE front agent, the one rule every reader of "the front agent of a project" shares (the notice fallback, the item contact, the item keepers, the router's
fallback agent, the keeper's successor, the render order).

The front agents of a project come from its record (the board roster's `front_of_project`; the page lists only for a caller that still reads them), so the answer is always an agent the record lists as front,
whatever it is called. Where there are several, an agent named `*-main` goes first (the old name for "the one the person talks to": it settles a tie and names nobody the record does not list), then the order
`order` lists them in (callers pass the page's `agents` list, so that is the page's order, not the record's), then the order they came in. A name `order` lacks comes after every name it lists. Pure, stdlib only."""
from __future__ import annotations

from typing import Any, Iterable

MAIN_SUFFIX = "-main"


def front_sorted(items: Iterable[Any], order: Iterable[str] = (), name: Any = str) -> list[Any]:
    """`items` (front agents, or rows `name(item)` names one of) in the order a reader takes them: a `*-main` one first, then the order of `order`, then the order they came in."""
    pos: dict[str, int] = {}
    for n in order:
        pos.setdefault(str(n), len(pos))      # a name listed twice ranks once, so the ranks stay 0..len-1 and a name the list lacks (rank len) comes after every listed one
    return sorted(items, key=lambda x: (not str(name(x)).endswith(MAIN_SUFFIX), pos.get(str(name(x)), len(pos))))


def pick_front(names: Iterable[str], order: Iterable[str] = ()) -> str:
    """The front agent among a project's front agents `names` (front_sorted's first), "" when it has none."""
    got = front_sorted(names, order)
    return str(got[0]) if got else ""
