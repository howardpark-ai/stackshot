"""ui/open_items.py: the Open items page's table of states, its counts and its tabs' look (docs/board-ui/09c-the-open-items-page.md).

The page (`GET /open`, drawn by Board.open_html) holds the home page's four lists as four tabs, each with an address of its own (`/open?state=<key>`) and its count. It classifies nothing: the lists are
Board.home_lists(), the home page's own, so a tab's count is the count card of the same list and a row is the home's row. `STATES` is the one table of the four tabs: the page, the counts feed
(`GET /open-counts.json`) and the tests read it and nothing else lists them."""
from __future__ import annotations

from typing import NamedTuple

from stackshot.web import home as _home
from stackshot.web.ui import asset, kit as _ui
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
IDLE = State("idle", _home.IDLE, _ui.IDLE, "")      # Nobody on it, after `active`: not one of STATES, because it is drawn only while its list holds something (`shown`, which never needs its empty line)


def shown(c: dict[str, int]) -> tuple[State, ...]:
    """The tabs of the counts `c`: STATES, with Nobody on it after On agent while it holds something."""
    return (*STATES[:2], IDLE, *STATES[2:]) if IDLE.key in c else STATES


def counts(lists: dict) -> dict[str, int]:
    """{mine, active, release, waiting, total} from the home's lists (Board.home_lists): the length of each list, `total` their sum, which is the number of open items (each is in exactly one list)."""
    out = {s.key: len(lists[s.which]) for s in (*STATES[:2], IDLE, *STATES[2:]) if s != IDLE or lists[s.which]}
    out["total"] = sum(out.values())
    return out


def default(c: dict[str, int]) -> str:
    """The tab shown when the address names none: Your move when it holds anything, else In progress."""
    return "mine" if c["mine"] else "active"


def pick(c: dict[str, int], asked: str) -> State:
    """The tab to draw: the one `asked` names, the default for no name or one that is none of the four."""
    key = asked if any(s.key == asked for s in shown(c)) else default(c)
    return next(s for s in shown(c) if s.key == key)


CSS = "\n" + asset("open-items.css")
