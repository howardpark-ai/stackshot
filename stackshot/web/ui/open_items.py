"""ui/open_items.py: the Open items page's table of states, its counts and its tabs' look (docs/board-ui/09c-the-open-items-page.md).

The page (`GET /open`, drawn by Board.open_html) holds the home page's four lists as four tabs, each with an address of its own (`/open?state=<key>`) and its count. It classifies nothing: the lists are
Board.home_lists(), the home page's own, so a tab's count is the count card of the same list and a row is the home's row. `STATES` is the one table of the four tabs: the page, the counts feed
(`GET /open-counts.json`) and the tests read it and nothing else lists them."""
from __future__ import annotations

from typing import NamedTuple

from stackshot.web import home as _home
from stackshot.web.ui import kit as _ui
from stackshot.web.ui.render_state import RELEASE_LIST

ROUTE = "/open"
COUNTS_PATH = "/open-counts.json"      # the count feed a shell reads (`counts`), served by web/routes/ui_api.py `open_counts`


class State(NamedTuple):
    """One tab: `key` is its address (`?state=<key>`), `which` the home list it shows (Board.home_lists), `kind` the state word of that list (ui/kit.py title: the tab's label is the home's own
    word for the list) and `empty` the catalog key of the home's empty line for it."""
    key: str
    which: str
    kind: str
    empty: str


STATES = (
    State("mine", _home.YOUR_MOVE, _ui.YOUR_MOVE, "home.empty.your_move"),
    State("active", _home.AGENTS, _ui.AGENT, "home.empty.agents"),
    State("release", RELEASE_LIST, _ui.RELEASE, "home.empty.release"),
    State("waiting", _home.WAITING, _ui.WAITING, "home.empty.waiting"),
)
KEYS = tuple(s.key for s in STATES)


def counts(lists: dict) -> dict[str, int]:
    """{mine, active, release, waiting, total} from the home's lists (Board.home_lists): the length of each list, `total` their sum, which is the number of open items (each is in exactly one list)."""
    out = {s.key: len(lists[s.which]) for s in STATES}
    out["total"] = sum(out[k] for k in KEYS)
    return out


def default(c: dict[str, int]) -> str:
    """The tab shown when the address names none: Your move when it holds anything, else In progress."""
    return "mine" if c["mine"] else "active"


def pick(c: dict[str, int], asked: str) -> State:
    """The tab to draw: the one `asked` names, the default for no name or one that is none of the four."""
    key = asked if asked in KEYS else default(c)
    return next(s for s in STATES if s.key == key)


CSS = """
nav.otabs{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:8px;margin:12px 0 4px}
a.otab{display:flex;align-items:baseline;justify-content:space-between;gap:6px;min-width:0;min-height:44px;padding:8px 12px;border:1px solid var(--line);border-radius:10px;background:var(--card);color:var(--fg);text-decoration:none}
a.otab:hover{text-decoration:none;border-color:var(--fg)}a.otab:focus-visible{outline:2px solid var(--acc);outline-offset:2px}
a.otab span{min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;font-size:14px}a.otab b{font-size:17px;font-variant-numeric:tabular-nums}
a.otab[aria-current=page]{border-color:var(--acc);border-width:2px;padding:7px 11px;font-weight:600}a.otab.zero b{color:var(--mut)}a.otab.call b{color:var(--call)}
@media(max-width:600px){nav.otabs{grid-template-columns:repeat(2,minmax(0,1fr));gap:6px}}
"""
