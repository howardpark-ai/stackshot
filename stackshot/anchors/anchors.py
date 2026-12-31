"""Project anchors (an anchor is a property of a project, never of an item).

An anchor is an external thing anchor-hub watches — a Slack channel or DM, a Drive file or folder, a Gmail thread or
gmail:q: query (optionally scoped to mailboxes: gmail:q@<mailbox>:; its terms: gmail_query.py), a Notion page or database, a GitHub issue/PR or a repo's releases feed. It belongs to a project (the gbrain page,
`projects/<slug>` or `infra/<slug>`), which keeps it, and carries a scope: project-wide, or a list of the items it is about. An anchor counts
for a scoped item from whichever project's page holds it (anchor_scope.py is the one reader of that: the server, the board and the model guards use it).
Sessions are derived, never stored on the anchor: the project's keeper (notice_name: its mark, else the agent its notices fall to) plus the movers of the open items in scope. Completing
an item changes that set, and an anchor scoped to items with none of them open any more is removed (anchor_sweep.py, which also ends
the anchors of merged or closed GitHub issues and pull requests after 14 days without activity, of archived or deleted repositories and of
closed or archived pages: each removal is logged with the call that puts it back).

Store: board-data/anchors.json  {"<project key>": [{"url": …, "items": [ids] | null, "added": ts, "by": who}, …]},
written only by the stackshot server (this module), read by the anchors service (bindings) and the board (render).
Stdlib only: imported by server.py and by the anchors service (anchorhub/core.py).
"""
from __future__ import annotations
import os as _os, sys as _sys
if not __package__:   # started as a script (python3 stackshot/<area>/<name>.py): the checkout must be importable
    _here = _os.path.dirname(_os.path.abspath(__file__))
    _sys.path[:] = [_os.path.dirname(_os.path.dirname(_here))] + [p for p in _sys.path if _os.path.abspath(p or ".") != _here]

import contextlib
import dataclasses as _dc
import glob
import json
import os
import re
import shutil
import signal
import subprocess
import tempfile
import threading
import time
from datetime import datetime
from typing import Any, Callable

from stackshot.core import agentbox as _ab  # noqa: E402  (the agents' box over ssh, when [agents_box] ssh names one)
from stackshot.core import config as _cfg  # noqa: E402  (stackshot.toml; next to this module)
from stackshot.core import vm_jobs as _vmjobs  # noqa: E402  ([vm_jobs] sala: the fleet tool is asked in the board's VM)
from stackshot.core import store as _cstore  # noqa: E402  (is_test: a test item is on no list)
from stackshot.core import timing as _timing
from stackshot.core import members as _members  # noqa: E402
from stackshot.core import filecache as _fc  # noqa: E402  (a file's stamp, and its parse kept while the file is as it was)
from stackshot.core import passmemo as _pm  # noqa: E402  (what one pass works out once)
from stackshot.core import front_pick as _fp  # noqa: E402  (pick_front: the one rule for which of a project's front agents is the front)
from stackshot.anchors import gmail_query as _gq  # noqa: E402  (the terms of a Gmail query anchor: the grammar an add checks)
from stackshot.projects import project_registry as _pr  # noqa: E402  (the project record's entries: read first, the page lines are the fallback)
from stackshot.projects import keeper as _kp  # noqa: E402  (the keeper as a mark on one agent: a marked page keeps its name line for the roles)
from stackshot.projects import roster_read as _roster_read  # noqa: E402  (the front, lead and builder of a project as the board's roster stores them)
from stackshot.model import item_project as _iproj  # noqa: E402  (an item's project by its permanent id: the page key it reads through the id)
from stackshot.core import readonly as _ro  # noqa: E402  (a warm standby copy writes nothing)
from stackshot.core import xlock as _xlock  # noqa: E402  (the lock that keeps a second process's read-change-save of the store apart from this one's)
from stackshot.fleet import sessions_registry as _sr  # noqa: E402  (the permanent session ids; every lookup is None while there is no registry)
from stackshot.model.schema import NEEDS_KINDS

STORE = _cfg.path("paths", "store")
FILE = STORE / "anchors.json"
REGISTRY = STORE / "projects.json"
_UUID = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")


# ---------- session identity ----------
class _Names(dict):
    """uuid → name of every session the view holds, the identity records of gone sessions included (a retired owner still
    has a name). `by_name` resolves a name the way every reader does (fleet.by_name, present sessions only): a running
    session first, then one gone for less than the grace; a name only a retired session carries resolves to nothing."""
    by_name: dict[str, str] = {}


def names() -> dict[str, str]:
    """transcript uuid → pane name, from the live fleet store of every machine (fleet.py, next to this module), and permanent id → current
    name for every session in the fleet tool's registry (retired ones too: an item still names its owner), so a stored permanent id reads like a
    stored transcript id does."""
    try:
        from stackshot.fleet import fleet
        view = fleet.view()       # the rows indexed once per change of the sessions files (fleet.SessionView), not once per question
        out = _Names(view.names)
        out.by_name = view.by_name(present_only=True)
    except Exception:
        out = _Names()
    try:
        out.update({i: n for i, n in _sr.all_names().items() if i not in out})
    except Exception:  # noqa: BLE001
        pass
    return out


def is_id(session: str) -> bool:
    """A session id rather than a name: a cloud session's cse_… id, a pane's transcript uuid or the permanent session id (also a uuid)."""
    s = str(session or "").strip()
    return s.startswith("cse_") or bool(_UUID.match(s))


def display(session: str, nm: dict[str, str] | None = None) -> str:
    """The name to show for a stored session reference: the registry's current name for the session it resolves to (a rename, an
    alias or an old transcript id all read as the name now in use), else what the fleet view calls it, else the value itself."""
    s = str(session or "").strip()
    if not s:
        return s
    n = _sr.display_name(s)
    if n:
        return n
    if nm is None and _UUID.match(s):
        nm = names()
    return str((nm or {}).get(s) or s)


def _via_fleet(u: str, nm: dict[str, str] | None) -> str | None:
    """A transcript id the registry does not list (a fresh start the registry has not recorded yet) that the fleet view knows as the present
    holder of a pane name the registry resolves: that session's permanent id. None when it is not so."""
    if not _sr.available():
        return None
    nm = names() if nm is None else nm
    bn = getattr(nm, "by_name", None)
    name = str(nm.get(u) or "")
    if not name or not bn or bn.get(name) != u:
        return None
    return _sr.resolve(name)


def canonical(session: str, nm: dict[str, str] | None = None) -> str:
    """One identity per session. Where the fleet tool's registry resolves the reference (a permanent id, a name or alias, a transcript id) it is that
    session's permanent id (step B of the permanent-id work): a rename, a fresh start or a name reused later changes no stored
    value. What the registry cannot tell (no registry, a name two sessions carry, an unknown id) falls to the rule that held before it:
    a pane name that exactly one live session carries becomes that session's transcript uuid.
    The server stores item owners as uuids while a page marks its keeper by name; without this a pane that is both
    that session and owner was two sessions to the hub and every notice on its project arrived twice.
    cse_ ids, uuids and names no live session carries pass through (a retired session's name included: its identity
    record names the owner of its old items, it binds nothing new)."""
    s = str(session or "").strip()
    if not s or s.startswith("cse_"):
        return s
    sid = _sr.resolve(s)
    if sid:
        return sid
    if is_id(s):
        return _via_fleet(s, nm) or s
    nm = names() if nm is None else nm
    bn = getattr(nm, "by_name", None)
    if bn is None:                                     # a plain uuid → name map (a test's): every entry counts as running
        hits = [u for u, n in nm.items() if n == s]
        return hits[0] if len(hits) == 1 else s
    return bn.get(s, s)

# ---------- anchor ids (the canonical form anchor-hub keys events by) ----------
_SLACK = re.compile(r"https?://[\w.-]+\.slack\.com/archives/([CDG][A-Z0-9]+)(?:/p\d+)?")
_DRIVE = re.compile(r"https?://(?:drive|docs)\.google\.com/(?:drive/(?:u/\d+/)?folders/|file/d/|document/d/|spreadsheets/d/|presentation/d/|open\?id=)([\w-]{20,})")
# A Gmail thread link: the account after /u/ is a number (the browser) or an address (what the Workspace connector returns): one local part (letters, digits, . _ - and a plus, raw or
# as %2B), then @ or %40, then a dotted domain; the view after # is any of all, inbox, sent, label/<name>, search/<terms>, none of its parts empty; the thread's 16 hex digits end it.
# Every form of one thread is the one anchor id gmail:<hex>.
_GMAIL = re.compile(r"https?://mail\.google\.com/mail/(?:u/(?:\d+|(?:[A-Za-z0-9._-]|\+|%2[Bb])+(?:@|%40)[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+)/)?#[\w%.+~-]+(?:/[\w%.+~-]+)*/([0-9a-f]{16})$")
_GITHUB = re.compile(r"https?://github\.com/([\w.-]+/[\w.-]+)/(?:issues|pull)/(\d+)")
_GHREL = re.compile(r"https?://github\.com/([\w.-]+/[\w.-]+)/releases(?:/latest)?/?$")
_GHREPO = re.compile(r"https?://github\.com/([\w.-]+/[\w.-]+?)/?(?:#notifications)?$")   # a repo root: what the owner's account is notified of there
_NOTION = re.compile(r"https?://(?:www\.|app\.)?notion\.(?:so|com)/(?:[\w-]+/)*(?:p/)?(?:[\w%-]*?-)?([0-9a-f]{32})(?:[?#].*)?$")


def same_session(a: Any, b: Any, nm: dict[str, str] | None = None) -> bool:
    """Do two references name the same session: the same name in any letter case, or a session's id and its name (canonical: one identity per session)? False when either is empty."""
    x, y = str(a or "").strip(), str(b or "").strip()
    return bool(x) and bool(y) and (x.lower() == y.lower() or canonical(x, nm) == canonical(y, nm))

def _canon_gh(a: str) -> str:
    """A github:<owner/repo>(#<n>|@releases|@notifications) id with its repo name through [github.moved] (config.canon_name), so an old and
    a new name of one repository are one anchor; any other id, and a name the table does not know, as given. Matching only: the
    stored URL of an anchor is never rewritten."""
    if not a.startswith("github:"):
        return a
    rest = a[7:]
    i = min((j for j in (rest.find("#"), rest.find("@")) if j >= 0), default=len(rest))
    return "github:" + _cfg.canon_name(rest[:i]) + rest[i:]


_GH_HOST = re.compile(r"(https?://github\.com/)([\w.-]+/[\w.-]+)", re.I)


def same_url_key(u: str) -> str:
    """A stored anchor URL as its identity check reads it: the GitHub repo in it through [github.moved] (config.canon_name), the rest as
    written. With an empty table this is the URL itself, so only an exact URL is "the same"; with a transfer listed, the old and the new
    URL of one repository are, and so are the links of one Gmail thread in any form (the browser's and the connector's). The stored text is never changed."""
    g = _GMAIL.match(str(u or "").strip())
    if g:
        return f"gmail:{g.group(1)}"
    return _GH_HOST.sub(lambda m: m.group(1) + _cfg.canon_name(m.group(2)), str(u or "").strip(), count=1)


def is_slack_channel(aid: str) -> bool:
    """Is the anchor id a Slack channel (`slack:C...`, a public or private channel, not a direct message or a group message)?"""
    return re.match(r"slack:C", str(aid or ""), re.I) is not None


def slack_channels_from(cfg: dict[str, Any] | None = None) -> Any:
    """The day `[consent] slack_channels_from` names (a datetime.date), None when it is unset or not YYYY-MM-DD."""
    raw = _cfg.get("consent", "slack_channels_from", default=None, cfg=cfg)
    if not isinstance(raw, str) or len(raw.strip()) != 10:
        return None
    try:
        return datetime.fromisoformat(raw.strip()).date()
    except ValueError:
        return None


def channel_rule_live() -> bool:
    """Has the day `[consent] slack_channels_from` come (the board's zone)? Before it, or with the key unset, a Slack channel anchor is still allowed on a shared board: the hub only logs what it would drop."""
    day = slack_channels_from()
    return day is not None and datetime.now(_cfg.tz()).date() >= day


def reads_own_account(aid: str) -> bool:
    """Does the anchor id (see anchor_id) make the hub read a person's own account: a Gmail thread or query, a Drive file, a Slack direct message (channel id `D...`) or a repo's notifications (read with a
    person's token), and, from the day `[consent] slack_channels_from` (channel_rule_live), a Slack channel (`C...`): no direct Slack link on a shared board. Only a personal board may hold one (`[board] kind`; core/config.py kind_of)."""
    a = str(aid or "")
    return a.startswith(("gmail:", "drive:")) or re.match(r"slack:[DG]", a, re.I) is not None or (a.startswith("github:") and a.endswith("@notifications")) or (is_slack_channel(a) and channel_rule_live())


NOT_SERVED = "the anchors service signs in as this instance's first member, who is not among this board's members"      # why a board's anchors are refused and not read


def hub_reads_board() -> bool:
    """Can a notice on an anchor ever reach this board? A board with agents: yes, `board check` asks it for an anchor-hub. A board marked `[board] agents = false` is asked for none, so only when its own
    [anchor_hub] or the instance's is enabled. What cannot be read counts as no."""
    if _cfg.get("board", "agents") is not False or _cfg.get("anchor_hub", "enabled") is True:
        return True
    try:
        operator = getattr(_cfg.CFG, "instance", None)      # as signins_serve_board reads it
        if operator is None:
            path = _cfg._other_instance_file(_cfg.PATH)
            operator = _cfg.read(path) if path else {}
        return (operator.get("anchor_hub") or {}).get("enabled") is True
    except Exception:  # noqa: BLE001
        return False


def signins_serve_board() -> bool:
    """May the anchors service's sign-ins be used for the board this process runs? They are one person's, the instance's first member: yes for the instance's own board, and for another board only
    when that person is among its members (core/members.py shares_member). The anchors service holds the same rule when it reads (anchorhub/core.py). What cannot be read counts as no."""
    try:
        operator = getattr(_cfg.CFG, "instance", None)      # set on a board behind the instance's front door
        if operator is None:
            path = _cfg._other_instance_file(_cfg.PATH)
            if path is None:
                return True                                 # this is the instance's own board
            operator = _cfg.read(path)
        return _members.shares_member(_cfg.CFG, operator)
    except Exception as e:  # noqa: BLE001  — fail closed
        print(f"anchors: the members cannot be compared ({e.__class__.__name__}), so this board's anchors are refused", file=_sys.stderr, flush=True)
        return False


def anchor_id(url: str) -> str | None:
    """URL (or raw id) → slack:<channel> | drive:<id> | gmail:<threadIdHex> | gmail:q:<terms> | gmail:q@<mailboxes>:<terms> | notion:<pageId32>
    | github:<owner/repo>#<n> | github:<owner/repo>@releases | github:<owner/repo>@notifications (a repo root URL). Unknown shapes → None. A #mention=<text> fragment is
    not part of the id (see split_fragment). A GitHub repo named in [github.moved] is given by its current name, so the id is the same
    for the old and the new URL of a transferred repository (the identity of an anchor; the stored URL is never rewritten)."""
    u = url.strip()
    if u.split(":", 1)[0] in ("slack", "drive", "gmail", "notion", "github"):
        return _canon_gh(u)
    m = _GITHUB.match(u)
    if m:
        return _canon_gh(f"github:{m.group(1)}#{m.group(2)}")
    m = _GHREL.match(u)
    if m:
        return _canon_gh(f"github:{m.group(1)}@releases")
    m = _GHREPO.match(u)
    if m:
        return _canon_gh(f"github:{m.group(1)}@notifications")
    for pat, kind in ((_SLACK, "slack"), (_DRIVE, "drive"), (_GMAIL, "gmail"), (_NOTION, "notion")):
        m = pat.match(u)
        if m:
            return f"{kind}:{m.group(1)}"
    return None


# ---------- Gmail query anchors and their mailboxes ----------
# `gmail:q:<query>` reads every mailbox the anchors service reads. A mailbox scope goes between `q` and the colon: `gmail:q@work:<query>`, or
# `gmail:q@work,home:<query>` for several. Why there: the query after `gmail:q:` is Gmail operator text in which `name:` is ordinary
# (`subject:`, a bare `work:` in a subject), so a mailbox written inside it (`gmail:q:work:<query>`) could not be told from a query word;
# and no stored id has a character after `q` but the colon, so no existing anchor changes meaning. A mailbox is named by the label the
# instance configures ([anchor_hub] gmail_names), or by its address when it has none.
_GMAIL_Q = re.compile(r"^gmail:q(?:@([^:\s]*))?:(.*)$", re.S)


def gmail_query(aid: str) -> tuple[list[str] | None, str] | None:
    """A `gmail:q:` id → (mailbox names or None, query): None for no scope (every mailbox), a list (possibly empty) for `gmail:q@a,b:`.
    Any other id (a thread, another type) → None."""
    m = _GMAIL_Q.match(str(aid or ""))
    if not m:
        return None
    names = None if m.group(1) is None else [x for x in (y.strip() for y in m.group(1).split(",")) if x]
    return names, m.group(2)


def gmail_resolve(names: list[str], boxes: dict[str, str]) -> tuple[list[str], list[str]]:
    """The mailbox names of a scope against `boxes` ({label: address} of the mailboxes the anchors service reads): → (the labels they mean, in order and
    without repeats, the names that mean none). A name is a label or an address. A label is matched as spelled first, then in any case; labels that differ
    only in case (a configuration the start warns about) are told apart by their exact spelling, and another case of them means the one that sorts first."""
    folded: dict[str, str] = {}
    for k in sorted(boxes):
        folded.setdefault(k.lower(), k)
    folded.update({v.lower(): k for k, v in boxes.items()})
    good: list[str] = []
    bad: list[str] = []
    for n in names:
        k = n if n in boxes else folded.get(n.lower())
        if k is None:
            if n not in bad:
                bad.append(n)
        elif k not in good:
            good.append(k)
    return good, bad


def gmail_mailboxes(aid: str, boxes: dict[str, str]) -> tuple[list[str], list[str]]:
    """The mailboxes a Gmail query anchor reads: → (labels, unknown names). An unscoped anchor reads all of `boxes`; a scoped one only the
    mailboxes it names, so a name that is no longer one of `boxes` reads nothing."""
    q = gmail_query(aid)
    if q is None:
        return [], []
    return (list(boxes), []) if q[0] is None else gmail_resolve(q[0], boxes)


def gmail_reads(aid: str, address: str, boxes: dict[str, str]) -> bool:
    """Whether the Gmail query anchor `aid` reads the mailbox at `address`."""
    labels, _bad = gmail_mailboxes(aid, boxes)
    return any(boxes.get(k, "").lower() == address.lower() for k in labels)


def gmail_title(aid: str, boxes: dict[str, str]) -> str:
    """`<query> · <mailboxes>` for a Gmail query anchor (a name that is no mailbox now is marked), else "". A mailbox is named by the label the
    instance gives it and by nothing else: an unscoped anchor, which reads every mailbox, is named with them only when every one has a label,
    so with no labels configured its title is the query alone, as it was before a scope existed (the title reaches item and project pages, and
    an address does not belong there). A scoped anchor names the mailboxes it was written with."""
    q = gmail_query(aid)
    if q is None:
        return ""
    labels, bad = gmail_mailboxes(aid, boxes)
    if q[0] is None and not all(k.lower() != boxes[k].lower() for k in labels):
        labels = []
    named = ", ".join(labels + [f"{b} (no such mailbox)" for b in bad])
    if q[0] is not None and not q[0]:
        named = "no mailbox named"           # a hand-made `gmail:q@:` reads nothing: never shown as the plain anchor that reads them all
    return f"{q[1]} · {named}" if named else q[1]


def gmail_canonical(aid: str, boxes: dict[str, str]) -> str:
    """A scoped Gmail query id with its mailbox names as the labels spell them, each once and in label order (a scope is a set of mailboxes: the same anchor is
    one entry however it was typed); any other id, an unscoped one and a name that means no mailbox as given."""
    q = gmail_query(aid)
    if q is None or q[0] is None:
        return aid
    labels, bad = gmail_resolve(q[0], boxes)
    return aid if bad or not labels else "gmail:q@" + ",".join(sorted(labels, key=lambda x: (x.lower(), x))) + ":" + q[1]


def gmail_query_problem(url: str) -> str:
    """"" unless `url` (an anchor URL or id, a #mention fragment allowed) is a Gmail query anchor whose terms the matcher cannot evaluate; then one line naming
    what is wrong (gmail_query.problem), so an add can refuse it instead of storing an anchor that never matches."""
    q = gmail_query(split_fragment(str(url or ""))[0].strip())
    return "" if q is None else _gq.problem(q[1])


def takes_link(url: str) -> bool:
    """Whether the anchors tool takes `url` as an anchor (a fragment allowed): the one accept test the wait-end rule proposes links by."""
    try:
        return bool(anchor_id(split_fragment(url)[0])) and not gmail_query_problem(url)
    except Exception:  # noqa: BLE001
        return False


def gmail_query_reading(url: str) -> str:
    """A Gmail query anchor's terms as the matcher reads them, one line (gmail_query.describe), "" for any other anchor or a query it cannot read."""
    q = gmail_query(split_fragment(str(url or ""))[0].strip())
    return "" if q is None else _gq.describe(q[1])


def split_fragment(url: str) -> tuple[str, str]:
    """→ (url, fragment) where only a trailing `#mention=<text>` counts as a fragment. Everything else stays part of the
    URL: a Gmail thread URL carries its id after `#` (…/mail/u/0/#all/<id>), and splitting on the first `#` would
    drop every Gmail anchor."""
    u = str(url)
    i = u.rfind("#mention=")
    return (u[:i], u[i + 1:]) if i >= 0 else (u, "")


def other_boards_anchors() -> set[str]:
    """The anchor ids every other board on this machine's disk holds, read from its anchors.json (as the hub reads them: a person's own account only for a personal board). A board that cannot be read adds none."""
    from stackshot.core import boards as _boards
    home = _boards.home_beside()      # another board's process: the home instance is beside the boards folder, not in it
    out: set[str] = set()
    for b in [b for b in _boards.listing()[0] if not b.main] + ([home] if home else []):
        try:
            store = json.loads((b.store / "anchors.json").read_text(encoding="utf-8"))
            ids = (anchor_id(split_fragment(str(e.get("url") or ""))[0]) for entries in store.values() for e in entries)
            out |= {a for a in ids if a and (b.kind == "personal" or not reads_own_account(a))}
        except FileNotFoundError:
            continue
        except Exception as e:  # noqa: BLE001  — one board that cannot be read never stops the read
            print(f"anchors of board {b.name} not read: {e.__class__.__name__}: {str(e)[:120]}", file=_sys.stderr, flush=True)
    return out


# ---------- store ----------
LOCK = _xlock.XLock("anchors")      # every read-change-save of anchors.json holds it, in the server (the anchors tool, an anchor wait, the sweep) and in `stackshot minute` (the sweep's tick): a thread lock with a flock behind it (core/xlock.py). Taken after the item lock where both are held, and never held across a publish


def load() -> dict[str, list[dict[str, Any]]]:
    try:
        d = json.load(open(FILE, encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except Exception:
        return {}


def save(d: dict[str, list[dict[str, Any]]]) -> None:
    _ro.guard("anchors write")
    FILE.parent.mkdir(parents=True, exist_ok=True)
    tmp = FILE.with_name(".anchors.json.tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump({k: v for k, v in sorted(d.items()) if v}, f, ensure_ascii=False, indent=1)
    os.replace(tmp, FILE)
    _fc.drop()


OTHER_BOARDS_EVERY = 30      # seconds: how long the registry kept is trusted for what the other boards' own files add (their files are not among the stamps it is kept by)


@_timing.timed("registry")
def _registry_built() -> dict[str, dict[str, Any]]:
    with open(REGISTRY, encoding="utf-8") as f:
        return _lay_other_boards(_pr.apply(json.load(f).get("pages", {}) or {}))


LAID = "agents_of_other_board"      # set on a page whose agents _lay_other_boards laid: they are the other board's record, not a list of this board's page (laid_from_other_board)


def _lay_other_boards(reg: dict[str, dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """`reg` with the agents of the projects another board holds laid over their stub pages here. A page of this board that lists no agent and that no entry of this board's record points at, while another
    board's own file (`projects-own.json`, core/boards.other_projects) holds a live entry of that page key, reads that entry's agents (front or background as the entry says, surface agents marked, an agent
    whose page line is still owed left out): the stub says "moved to the other board" and the agents are on the other board's record, so a lookup that reads the page alone (the router's) found a project with
    no agent. The page is marked (LAID); nothing else of it changes. `reg` is returned as it is when no board adds one; never raises."""
    try:
        from stackshot.core import boards as _boards
        others = [e for e in _boards.other_projects() if isinstance(e.get("agents"), dict) and e["agents"] and not e.get("retired")]
        if not others:
            return reg
        mine = {v["page_key"] for v in (_pr.view(i, e) for i, e in _pr.entries().items()) if not (v["archived"] or v["retired"])}     # a retired or archived entry is no longer this board's project: its page is a stub
        out = reg
        for e in others:
            key = _pr.page_key({"page": e["key"]})
            cur = out.get(key)                      # `out`, not `reg`: the earlier board's entry of a key rules, as merge_others has it (the page then lists agents)
            if not isinstance(cur, dict) or cur.get("agents") or key in mine:
                continue
            got = {str(n): a for n, a in e["agents"].items() if isinstance(a, dict) and not a.get("page_owed")}
            if not got:
                continue
            if out is reg:
                out = dict(reg)
            new = dict(cur)
            new[LAID] = True
            new["agents"] = {n: str(a.get("mandate_line") or "") for n, a in got.items()}
            new["back_agents"] = {n: new["agents"][n] for n, a in got.items() if not a.get("front")}
            off = {n: str(a["surface"]) for n, a in got.items() if a.get("surface")}
            if off:
                new["surface_agents"] = off
            one = {n: True for n, a in got.items() if a.get("scoped") is True}
            if one:
                new["scoped_agents"] = one
            out[key] = new
        return out
    except Exception:  # noqa: BLE001 — another board's file never stops this board's registry
        return reg


def _registry_token() -> Any:
    """What `registry()` reads besides its two files: where they are, and the settings and defaults `project_registry.apply` reaches ([project_scopes] and its built-in defaults, [router] general_<scope>, [pages], this module's
    GENERAL_DEFAULTS). A setting is read by value, so a reload and a changed setting alike build the registry again."""
    from stackshot.projects import projects as _prj
    router = _cfg.get("router")
    general = {k: v for k, v in router.items() if str(k).startswith("general_")} if isinstance(router, dict) else router
    return (int(time.time() // OTHER_BOARDS_EVERY), str(REGISTRY), str(_pr.record_path()), repr((_cfg.get("project_scopes"), general, _cfg.get("pages"), sorted(GENERAL_DEFAULTS.items()), _prj._SCOPES, _prj._BY_PREFIX, _prj._BY_TAG, _prj._RETIRED)))


class LiveRegistry(dict):
    """The registry `registry()` returns: a dict that says it is the live one. A front lookup that is handed one asks the roster as one handed None does (_front_main); a copy, a registry with a pending
    change (`with_pending`, `project_registry.apply` of other entries), a fixture and a registry with an agent `without` are plain dicts, and keep the answer of their own pages."""


def registry() -> dict[str, dict[str, Any]]:
    """The page registry with the project record's entries laid over it (project_registry.apply); {} when the file cannot be read. Built again only when projects.json or project-record.json was written or a setting
    it reads changed (core/filecache.py `derived`, which does not keep a file written a moment ago and which a writer here `drop`s). Each caller gets its own dict (a key added or replaced in it is no other caller's),
    but the entries are shared by every caller: one that changes an entry takes a copy of it first. A page draw reads the settings once while the two files are as they were (passmemo.drawn)."""
    try:
        record = _pr.record_path()
        build = lambda: _fc.derived("anchors.registry", (REGISTRY, record), _registry_token(), _registry_built)      # noqa: E731
        return LiveRegistry(_pm.drawn(("anchors.registry", str(REGISTRY), _fc.stamp(REGISTRY), _fc.stamp(record)), build))
    except Exception:
        return {}


def items_read() -> tuple[list[dict[str, Any]], list[str]]:
    """(every board item with its gid (letter + id), open and completed; the item files that could not be read or parsed, each as `<letter>/<file>`). `items()` is the first part alone: a caller that must know an
    item was left out (the anchor sweep, which would otherwise take an unreadable item's wait for no wait) asks for both."""
    out: list[dict[str, Any]] = []
    failed: list[str] = []
    skip = ("machine.json", "sessions.json")
    for folder in glob.glob(str(STORE / "?")):
        letter = os.path.basename(folder)
        bad: list[str] = []
        for f, t in _fc.read_json_dir(folder, failed=bad):      # a file not written since the last read is not opened again; each call gets its own dicts
            if os.path.basename(f) in skip or not isinstance(t, dict) or "id" not in t:
                continue
            if _cstore.is_test(t):
                continue          # a test item is on no list of the router, the sessions page or a project's rename check
            t["gid"] = f"{letter}{t['id']}"
            out.append(t)
        failed += [f"{letter}/{os.path.basename(f)}" for f in bad if os.path.basename(f) not in skip]
    return out, sorted(failed)


def items() -> list[dict[str, Any]]:
    """Every board item with its gid (letter + id) — open and completed. An item file that cannot be read is left out (`items_read` names those)."""
    return items_read()[0]


def mover_of(t: dict[str, Any]) -> str:
    """the session an item's notices and anchors go to, the item's mover: the first session its needs name, else its stored mover; when the owner is the mover, its `then`; when it
    names none, the project's stand-in (its builder, else its -main agent). Never the creator (metadata.owner stays a fact of the History, "created by"). "" when no session can be named.
    Reads the stored fields only (no model, no clock): the model's own default for an item with no mover is this same stand-in."""
    m = t.get("metadata") or {}

    def named(w: Any) -> str:
        w = str(w or "").strip()
        return "" if (not w or _members.person_of(w)) else w

    needs = m.get("needs")
    parts = needs if isinstance(needs, (list, tuple)) else re.split(r"[,\n]", str(needs or ""))
    for x in parts:
        x = str(x or "").strip()
        if x and x.lower() not in NEEDS_KINDS:
            return x
    for w in (m.get("mover"), m.get("then")):
        if named(w):
            return named(w)
    try:
        from stackshot.router import router_live as _rl                  # lazy: router_live imports this module; anchor-hub, which has no router_live, falls through to the -main agent
        return _rl.stand_in(project_of(t))
    except Exception:  # noqa: BLE001
        try:
            return fallback_main(project_of(t))
        except Exception:  # noqa: BLE001
            return ""


def project_of(t: dict[str, Any]) -> str:
    v = str(_iproj.key_of(t.get("metadata") or {}) or "").strip().strip("/")      # read through the item's project id: a page that moved or was renamed keeps its items
    return v if not v or "/" in v or _pr.is_id(v) else _cfg.page_dirs()[0] + "/" + v   # a bare slug names a page in the first [pages] dir; a project's id (a project with no page) is no slug


def keeper_session(project: str, reg: dict[str, dict[str, Any]] | None = None) -> str:
    """The agent a page's own registry row names as its keeper (the mark on it, or the one it inherits or follows; keeper.fields): "" when the row has none. The `display-name:` line is not read here: it names the project."""
    reg = registry() if reg is None else reg
    return str((reg.get(project) or {}).get("session") or "")


def hub_of(project: str, reg: dict[str, dict[str, Any]] | None = None) -> str:
    """The hub page a key belongs to: the page named by the `hub:` line of the nearest page in
    its chain that has one (infra/hub → projects/hub: a component that keeps its own key but is part of another
    project), else its top-level page. One hop: the hub's own `hub:` line is not followed, so no chain or loop can form."""
    reg = registry() if reg is None else reg
    parts = str(project or "").strip().strip("/").split("/")
    for n in range(len(parts), 1, -1):
        h = str((reg.get("/".join(parts[:n])) or {}).get("hub") or "")
        if h:
            return h
    return "/".join(parts[:2])


def board_row_of(key: str, reg: dict[str, dict[str, Any]] | None = None) -> str:
    """The board row a page key rolls up to: itself or the nearest ancestor with `board_row: true`, else its hub page (hub_of: a `hub:` line in its chain, else the top-level page). "" for no key.
    The home page's project rows and an item's group both read it, so a page cannot sit on one row in one and another in the other."""
    if not key:
        return ""
    reg = registry() if reg is None else reg
    parts = key.split("/")
    for n in range(len(parts), 2, -1):
        cand = "/".join(parts[:n])
        if (reg.get(cand) or {}).get("board_row"):
            return cand
    return hub_of(key, reg)


def page_key(v: Any) -> str:
    """A page key as the board reads it from an item's stored project: slashes and `.md` dropped, a bare value (legacy) read as `<first [pages] dir>/<slug>`."""
    v = str(v or "").strip().strip("/")
    if not v:
        return ""
    if v.endswith(".md"):
        v = v[:-3]
    return v if "/" in v else _cfg.page_dirs()[0] + "/" + v


def item_scope(meta: Any, reg: dict[str, dict[str, Any]] | None = None, ids: dict | None = None, marks_: dict | None = None) -> str:
    """The group an item is listed in, from its project: the scope (projects.scope_of, one of the names in [project_scopes] order) of the board row the item's page rolls up to, the default scope
    for an item with no project. This is the one reading of an item's group for the text renderer (Board.item_scope, the your-move read) and the client reads (items, involved, item-facts). The home page (web/ui/render_home.py Board.item_group) keeps its own copy of the rule; tests/client_items_scenario.py (part your_move) compares the two against the real home page HTML. `ids`/`marks_` are
    the id file's, read once by a caller that asks for many items."""
    from stackshot.projects import projects as _prj  # noqa: PLC0415
    reg = registry() if reg is None else reg
    k = board_row_of(page_key(_iproj.key_of(meta)), reg)
    entry = reg.get(k)
    return _prj.scope_of(k, entry if isinstance(entry, dict) else {}, reg, ids, marks_)


def _pending_registry(marks_: dict | None = None) -> dict[str, dict[str, Any]]:
    """The page registry with with_pending(made=True) applied, the one build session_roles, file_roles, scope_ctx and background_ranked all want. Inside a pass (core/passmemo.py) it is worked out
    once for the pass, by the same files session_roles reads (the page registry and the project record), and shared by every caller that asks for it in the same pass — so a loop over many items
    (a stall pass, the for-you rows it writes) does not rebuild it once per item. Outside a pass it is built fresh on every call, as before. `marks_` is `with_made`'s own read of the marks (scope_ctx's,
    which wants a copy of them itself): None has it read there."""
    from stackshot.projects import projects as _prj  # noqa: PLC0415
    build = lambda: _prj.with_pending(registry(), made=True, marks_=marks_)
    return _pm.once("reg_with_pending", build, _roles_stamp) if _pm.active() else build()


def scope_ctx() -> tuple[dict, dict, dict]:
    """(the page registry as the home page holds it (the record laid over the pages, then the agents only the record holds: with_pending), key -> id, the marks by id) that an item's group is read from, taken once for a read or a view.
    Reads the same pass-shared registry build (_pending_registry) session_roles reads, so a loop over many items in one pass asks for it once, not per item; the marks are read once here and handed to
    with_made too, so a read of this costs one id-file parse, not two."""
    from stackshot.projects import projects as _prj  # noqa: PLC0415
    try:
        ids = _prj.ids_by_key()
    except ValueError:
        ids = {}                                   # a damaged id file: the registry's own copy of the id answers
    mk = _prj.marks()
    return _pending_registry(mk), ids, mk


def item_group(it: dict[str, Any], sc: tuple[dict, dict, dict] | None = None) -> str:
    """An item's group alone, from its project (item_scope); "" for an item with no group to show, and "" on a single-scope instance too (projects.scopes() < 2: there is nothing to tell one
    group from another, the same rule projects.label_scope and web/ui/render_home.py's item_group use for their own surfaces). `sc` is scope_ctx(), read once by a caller that lists many items.
    group_title puts this beside the title; a caller that shows its own line about the item (not the bare title) and still wants the group beside it (a decision row's own decide text) reads
    this directly. A client row (service/client_reads.py's items/involved/item-facts rows, and the board-hook rows built from them) carries its group ready-made as `scope` and no `metadata`
    at all (the project is not sent to a hook or a client): read that straight off, rather than falling to item_scope's no-project default, which is a different project's group, not "no group"."""
    from stackshot.projects import projects as _prj  # noqa: PLC0415
    if len(_prj.scopes()) < 2:
        return ""
    if "metadata" not in it and "scope" in it:
        return str(it.get("scope") or "")
    return item_scope(it.get("metadata") or {}, *(sc or scope_ctx()))


def group_title(it: dict[str, Any], sc: tuple[dict, dict, dict] | None = None) -> str:
    """An item's title as a text rendering shows it, `<group> · <title>`: the group once, from the item's project (item_scope), then the stored subject with any leading tag an older title carries
    hidden (title_label.bare). The one place a text line (get, the brief, the holds list, a project page's notice) puts a group beside a title. `sc` is scope_ctx(), read once by a caller that
    lists many items."""
    from stackshot.model import title_label as _tl  # noqa: PLC0415
    scope = item_group(it, sc)
    return f"{scope} · {_tl.bare(it.get('subject'))}" if scope else _tl.bare(it.get("subject"))


def notice_title(it: dict[str, Any], sc: tuple[dict, dict, dict] | None = None) -> str:
    """group_title, made safe for a notice: a notice is sent whether or not the registry can be read, so a failure (a damaged page, an id file mid-write) falls back to the bare stored
    title (title_label.bare), with no group, rather than stop the notice. The one helper every notice and message line reads an item's title through, so a title shown in a notice is
    never the raw stored subject with its tag still on."""
    try:
        return group_title(it, sc)
    except Exception:  # noqa: BLE001
        from stackshot.model import title_label as _tl  # noqa: PLC0415
        return _tl.bare(it.get("subject"))


def session_hubs(name: str, reg: dict[str, dict[str, Any]] | None = None, nm: dict[str, str] | None = None) -> list[str]:
    """The hubs a session belongs to: hub_of() of every page that names it as its keeper (a mark) or lists it
    under `agents:`. The session a page's row names as its keeper is matched by name or by id (canonical); an `agents:` entry is matched by name only (the map lists names), so an agent given by id resolves through a mark alone."""
    reg = registry() if reg is None else reg
    nm = names() if nm is None else nm
    me = canonical(name, nm)
    sid = _sr.resolve(name)
    mine = list(dict.fromkeys([name, *[n for n in _sr.names_of(name) if n == _sr.names_of(name)[0] or _sr.resolve(n) == sid]]))      # a page may still list a renamed agent under an old name (none when the registry cannot tell: the name alone)
    out = set()
    for k, e in reg.items():
        s = str(e.get("session") or "")
        if (s and (s == name or canonical(s, nm) == me)) or any(n in (e.get("agents") or {}) for n in mine):
            out.add(hub_of(k, reg))
    return sorted(out)


def off_map(session: str, project: str, nm: dict[str, str] | None = None, live: set[str] | None = None, roster: Any = None) -> str:
    """The session's name when it works on `project` and no board's roster lists it, else "": one rule for the note a write carries (web/tools/notes.py) and the audit's finding (audit/page_agents.py).
    An agent belongs to one board, so `roster` (core/roster.py: this board's agents and every other board's; None builds it) is asked under the session's name and old names, and a session it lists on any
    project of any board is left alone. Never off the map: the owner, a server or audit label (`stackshot…`), a cloud session, and a label that is no session the fleet knows (a script). `live` = the names
    sala lists now (None: a session the fleet tool's registry or the fleet view holds counts as one)."""
    s = str(session or "").strip()
    key = str(project or "").strip().strip("/")
    if not s or not key or s.startswith("cse_") or s.lower().startswith("stackshot") or _members.person_of(s):
        return ""
    nm = names() if nm is None else nm
    name = display(s, nm)
    if live is not None:
        if name not in live and s not in live:
            return ""
    elif not (_sr.resolve(s) or s in nm or s in nm.values()):
        return ""
    roster = _roster() if roster is None else roster
    return "" if any(roster.board_of(n) for n in dict.fromkeys([name, s, *_sr.names_of(s)])) else name       # a roster may still list an old name of the session


_ROLE_RANK = {"front": 0, "back": 1}


SALA_TIMEOUT = 4.0      # s: how long one read of `sala sessions --json` may take; a slower or failing read leaves the roles without the `live` field


def sala_rows(timeout: float | None = None) -> list[dict[str, Any]] | None:
    """The rows of `sala sessions --json` (the live sessions; its --all adds the retired ones), or None when sala cannot be read: no fleet store configured
    ([client] session_links empty: an instance with no sala fleet, and every test), no `sala` on PATH (STACKSHOT_SALA names another executable), a read over
    `timeout`, a non-zero exit or output that is not the sessions list. Never raises. With [agents_box] ssh set the same command runs on that box over ssh (core/agentbox.py; an ssh that cannot reach it is a non-zero exit, and logged). The read runs in its own process group with its output in a temp file,
    so a timeout kills sala and everything it started, and a child that kept the output open cannot hold the read past `timeout`. A caller that needs the
    names, the aliases and the renames reads sala once here and derives each from the rows (live_of, renames_of). `timeout` None: SALA_TIMEOUT, or with [agents_box] ssh set that setting's `timeout` (the
    ssh handshake and the command, which the short local limit would cut)."""
    try:
        if _vmjobs.sala_enabled():      # the VM's answer, its last copy, or None: unknown, never "no session is live"
            return None if _sr._dir() is None else _vmjobs.sessions(not _xlock.holds("item"), float(timeout) if timeout is not None else _vmjobs.SESSIONS_WAIT)
        timeout = float(timeout) if timeout is not None else (_ab.call_limit() if _ab.enabled() else SALA_TIMEOUT)
        if _sr._dir() is None or _ab.down():      # (down: the agents' box did not answer a moment ago; the roles go without `live` rather than wait for it again)
            return None
        exe = os.environ.get("STACKSHOT_SALA") or ("sala" if _ab.enabled() else shutil.which("sala") or os.path.expanduser("~/.local/bin/sala"))    # with [agents_box] ssh set, sala is looked for on that box's PATH
        with tempfile.TemporaryFile() as out:
            p = subprocess.Popen(_ab.argv([exe, "sessions", "--json"], remote_timeout=timeout), stdout=out, stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL, start_new_session=True)
            try:
                p.wait(timeout=timeout)
            except subprocess.TimeoutExpired:
                try:
                    os.killpg(p.pid, signal.SIGKILL)
                except OSError:
                    p.kill()
                p.wait()
                _ab.failed("sala sessions --json", f"no answer within {timeout:g} s")
                return None
            if p.returncode != 0:
                _ab.unreachable(p.returncode)
                return None
            _ab.answered()
            out.seek(0)
            rows = json.loads(out.read().decode("utf-8")).get("sessions")
        return [x for x in rows if isinstance(x, dict)] if isinstance(rows, list) else None
    except Exception:  # noqa: BLE001
        return None


def sala_on() -> bool:
    """Is there a sala fleet this server can ask: the fleet store is configured ([client] session_links; sala_rows answers None without it)."""
    try:
        return _sr._dir() is not None
    except Exception:  # noqa: BLE001
        return False


def sala_delivered(session: str, ids: list[str], timeout: float | None = None) -> tuple[dict[str, dict[str, Any]] | None, str]:
    """`sala chat delivered --session <session> --json <id>...` (read-only; at most 50 ids): → ({id: {state, reply, drawn_at}}, "") or (None, why it could not be read). The state is
    unknown, waiting, answered, held (kept back on purpose) or drawn; only `drawn` says the reply that carried the result is on the person's screen. The same route as sala_rows (the agents' box over ssh when [agents_box] ssh is set, the same
    process group, temp file and timeout); exit 0 is the answer, any other exit (2 is a wrong call) or output that is not an object of the ids asked is an error. Never raises."""
    try:
        if _vmjobs.sala_enabled():
            timeout = float(timeout) if timeout is not None else _vmjobs.SESSIONS_WAIT
        timeout = float(timeout) if timeout is not None else (_ab.call_limit() if _ab.enabled() else SALA_TIMEOUT)
        if not ids or len(ids) > 50:
            return None, "sala chat delivered takes one to 50 message ids"
        if _vmjobs.sala_enabled():
            return _vm_delivered(session, ids, timeout if _sr._dir() is not None and not _xlock.holds("item") else 0.0)
        if _sr._dir() is None or _ab.down():
            return None, "sala cannot be read (no fleet store configured, or the agents' box did not answer a moment ago)"
        exe = os.environ.get("STACKSHOT_SALA") or ("sala" if _ab.enabled() else shutil.which("sala") or os.path.expanduser("~/.local/bin/sala"))
        with tempfile.TemporaryFile() as out:
            p = subprocess.Popen(_ab.argv([exe, "chat", "delivered", "--session", session, "--json", *ids], remote_timeout=timeout), stdout=out, stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL, start_new_session=True)
            try:
                p.wait(timeout=timeout)
            except subprocess.TimeoutExpired:
                try:
                    os.killpg(p.pid, signal.SIGKILL)
                except OSError:
                    p.kill()
                p.wait()
                _ab.failed("sala chat delivered", f"no answer within {timeout:g} s")
                return None, f"sala chat delivered gave no answer within {timeout:g} s"
            if p.returncode != 0:
                _ab.unreachable(p.returncode)
                return None, f"sala chat delivered exited {p.returncode}"
            _ab.answered()
            out.seek(0)
            got = json.loads(out.read().decode("utf-8"))
        if not isinstance(got, dict) or not all(isinstance(got.get(i), dict) for i in ids):
            return None, "sala chat delivered gave no state for every id"
        return {i: got[i] for i in ids}, ""
    except Exception as e:  # noqa: BLE001
        return None, f"sala chat delivered: {e.__class__.__name__}"


VM_BACK_OFF = 60.0          # seconds `delivered` is not asked after the VM did not answer, so one pass does not wait for every item
_VM_SILENT = [-1e9]         # monotonic time of that


def _vm_delivered(session: str, ids: list[str], timeout: float) -> tuple[dict[str, dict[str, Any]] | None, str]:
    """sala_delivered as jobs of the VM, one an id, all within `timeout`. No answer is (None, why), so the item stays open and is asked again."""
    if time.monotonic() - _VM_SILENT[0] < VM_BACK_OFF:
        return None, "sala chat delivered: not asked, the VM did not answer a moment ago"
    end, got = time.monotonic() + timeout, {}
    for i in ids:
        left = end - time.monotonic()
        if left <= 0:
            return None, "sala chat delivered: the VM was not asked (no time, no fleet store, or a write under way)"
        status, result, note = _vmjobs.ask("delivered", {"session": session, "id": i}, left)
        if note in ("vm job: not fetched", "vm job: no answer"):      # silent; a `timeout` the VM reported is one slow session
            _VM_SILENT[0] = time.monotonic()
        if status != "ok" or not isinstance(result.get("state"), str):
            return None, f"sala chat delivered: {note or 'no state in the answer'}"
        got[i] = {"state": result["state"], "reply": None, "drawn_at": None}
    return got, ""


def sala_rows_later(timeout: float | None = None) -> Any:
    """Start the read of `sala sessions --json` (sala_rows) in a thread now → a function that waits for it and gives its rows (None when sala cannot be read). The start uses it so the read, which is
    mostly waiting (over ssh to the agents' box), runs beside the imports, the app build and the start passes, and the roles build that needs it finds it done."""
    box: list[Any] = []
    t = threading.Thread(target=lambda: box.append(sala_rows(timeout)), name="sala-rows", daemon=True)
    t.start()

    def rows() -> list[dict[str, Any]] | None:
        t.join()
        return box[0] if box else None
    return rows


def sessions_of(rows: list[dict[str, Any]]) -> tuple[set[str], set[str]]:
    """(names, aliases) of the rows sala_rows gave: the sessions' names, and the names they had before a rename."""
    names: set[str] = set()
    aliases: set[str] = set()
    for x in rows:
        if x.get("name"):
            names.add(str(x["name"]))
            aliases.update(str(a) for a in (x.get("aliases") or []) if a and isinstance(a, str))
    return names, aliases


def sala_sessions(timeout: float | None = None) -> tuple[set[str], set[str]] | None:
    """The sessions sala lists now (`sala sessions --json`, which lists the live ones; its --all adds the retired rows) as (their names, their aliases), two sets (an alias is the name a live
    session had before a rename; a roles.json key is often one), or None when sala cannot be read (sala_rows has the cases). Never raises. One call reads sala once; a roles build calls it once
    and hands the set to session_roles / file_roles."""
    rows = sala_rows(timeout)
    return None if rows is None else sessions_of(rows)


def ids_of(rows: list[dict[str, Any]] | None) -> dict[str, str] | None:
    """{name or alias: the conversation id} of the rows sala_rows gave, or None when `rows` is None (sala unreadable: no id is invented). A row with no id adds nothing; a name two rows hold keeps
    the row that is not retired (the first such row when both are). A row's own name always beats an alias of another row; among aliases alone the same rule holds. Never raises."""
    if rows is None:
        return None
    names: dict[str, str] = {}; aliases: dict[str, str] = {}
    n_gone: dict[str, bool] = {}; a_gone: dict[str, bool] = {}          # key → whether the row it came from is retired
    for x in rows:
        try:
            i = x.get("id")
            if not isinstance(i, str) or not i or not x.get("name"):
                continue
            gone = bool(x.get("retired")) or str(x.get("state") or "").casefold() == "retired"
            n = str(x["name"])
            if n not in names or (n_gone[n] and not gone):
                names[n] = i; n_gone[n] = gone
            for a in [a for a in (x.get("aliases") if isinstance(x.get("aliases"), list) else []) if a and isinstance(a, str)]:
                if a not in aliases or (a_gone[a] and not gone):
                    aliases[a] = i; a_gone[a] = gone
        except Exception:  # noqa: BLE001
            continue
    return {**aliases, **names}


def sala_live(timeout: float | None = None) -> set[str] | None:
    """The names of the sessions sala lists now and every alias of them, as one set (a roles.json key is often an alias of a live session), or None when sala cannot be read (sala_sessions has the
    cases). The caller reads sala once per build and hands the set to session_roles / file_roles."""
    got = sala_sessions(timeout)
    return None if got is None else got[0] | got[1]


def _roles_stamp() -> Any:
    """What session_roles reads, as one comparable value: the stamps of the page registry and of the project record (its entries, ids, marks and owed agents) and the two settings that shape the result.
    A page draw looks once: a lookup made for each project of the draw does not stat the files again."""
    return _pm.drawn("roles_stamp", _roles_stamp_now)


def _roles_stamp_now() -> Any:
    from stackshot.projects import projects as _prj
    return (_fc.stamp(REGISTRY), _fc.stamp(_pr.record_path()), _fc.stamp(_prj.record_path()), tuple(_cfg.page_dirs()), frozenset(_prj.retired_statuses()))


def session_roles(reg: dict[str, dict[str, Any]] | None = None, live: set[str] | None = None, renames: dict[str, str] | None = None, ids: dict[str, str] | None = None) -> dict[str, dict[str, Any]]:
    """Every named session's role (a front agent is given a turn only by what needs the person, a message marked [for <owner>] on its first line, so the
    server and every box must know who is front) → {name: {"role": "front" | "back", "project": <hub key>}}, plus
    `"surface": "slack"` on a front agent the project's record lists as a Slack agent (it stays `front`; no field = a sala session), plus `"keeper": True` on an agent a page or the project record marks as its keeper (its best role may be on another project); no entry is retired by a name line now: a name line holds no role.
    front = an `agents:`
    entry outside `background:`; back = a `background:` entry (`back_agents`). A name held in several places keeps the more
    restricted role, front over back, and `project` is the page where that role is held; among equal roles, a
    page that is not finished (a page whose status retires it never outranks an active one), then a page with an `agents:` map, then one with no `hub:` line, then the shallower key, then a page in the first [pages] dir
    (projects/ before infra/, as pages.py places an agent's line), then the key.
    An agent only the project record holds (made through sala's New session form, its page line still owed)
    counts as its project's agent too, front or back by its flag, and its entry carries `"page_owed": True` (additive: a reader that
    wants the page's own agents checks it). A page that lists the name wins over an owed claim, whatever the roles, unless that page is a
    retired project's (its `status`): the claim is on a live project, so it outranks a listing on an archived one.
    `live` = the names and aliases `sala sessions --json` lists (sala_live; the caller reads sala once per build): every entry then carries `"live": true | false`, whether
    sala lists that name as a session, or as an alias of one. None (not given, or sala could not be read) adds no field, never a false for everyone.
    `renames` = {old name: the name the session has now} (renamed_agents.renames_of): an entry whose name is such an old name also carries `"renamed_to": <new name>`, so a
    reader that draws agents (the Projects page) can leave it out although `live` is true for it (an alias reads live). Additive: omitted when not given or empty.
    Called with no argument inside a pass (core/passmemo.py) the roles are worked out once for the pass and each caller gets its own copy; the memo is stamped with the files the roles read (the page registry and
    the project record) and the settings that shape them, so a file written in the middle of the pass is read at the next call.
    `ids` = {name or alias: conversation id} (ids_of, from the same sala rows as `live`): an entry whose name is in it also carries `"id"`, the renamed-by-hand copy too. Additive: None adds nothing."""
    if reg is None and live is None and renames is None and ids is None and _pm.active():
        got = _pm.once("session_roles", lambda: _session_roles_body(_pending_registry(), None, None), _roles_stamp)
        return {n: dict(r) for n, r in got.items()}
    from stackshot.projects import projects as _prj
    reg = _pending_registry() if reg is None else _prj.with_pending(reg, made=True)
    return _session_roles_body(reg, live, renames, None, ids)


def _session_roles_body(reg: dict[str, dict[str, Any]], live: set[str] | None, renames: dict[str, str] | None, roster: Any = None, ids: dict[str, str] | None = None,
                        others: tuple[dict[str, dict], bool] = ({}, True)) -> dict[str, dict[str, Any]]:
    """The body of session_roles once `reg` already carries with_pending(made=True); split out so the public function builds that once per pass (_pending_registry) and this never does it again.
    `roster` (core/roster.py Roster; file_roles hands it on): an agent it lists on its own board, by its name or an old one, takes front or back and the project from its memberships there, the same
    order choosing among several. `others` (core/boards.py other_rosters) does the same for an agent of another board that `reg` offers. An agent in none of those rosters is left out, unless its claim is
    an owed one (the record's, which the roster does not read), some other board's roster could not be read, or `roster` lists no agent of its own board at all: it then stays as `reg` offers it."""
    from stackshot.projects import projects as _prj
    ren = {str(k).casefold(): v for k, v in (renames or {}).items()}      # old names compare case-folded
    first = _cfg.page_dirs()[0] + "/"
    best: dict[str, tuple[tuple, str, str]] = {}
    marked: set[str] = set()                            # the agents a page or record marks as a keeper: each carries the flag, though its best role may be on another project (the project stays the best one)
    claims: dict[str, tuple[tuple, str, str]] = {}      # the owed claims, ranked among themselves the same way
    retired = _prj.retired_statuses()                   # once per build, not once per offer
    dead = lambda k: _prj.page_status(reg.get(k) or {}) in retired
    def ranked(role: str, key: str, e: dict[str, Any]) -> tuple:
        return (_ROLE_RANK[role], dead(key), not e.get("agents"), bool(e.get("hub")), key.count("/"), not key.startswith(first), key)
    def offer(name: str, role: str, key: str, e: dict[str, Any], owed: bool = False) -> None:
        rank = ranked(role, key, e)
        into = claims if owed else best
        if name and (name not in into or rank < into[name][0]):
            into[name] = (rank, role, key)
    for key, e in reg.items():
        back = {str(x) for x in (e.get("back_agents") or {})}
        owed = {str(x) for x in (e.get("owed_agents") or {})}
        for n in [str(x) for x in (e.get("agents") or {})] + sorted(back):
            offer(n, "back" if n in back else "front", key, e, n in owed)
        if e.get("role") == _kp.MARK:            # a marked page: the keeper is an agent of its map (front or back above)
            marked.add(str(e.get("session") or ""))
    owed_won = {n for n, c in claims.items() if n not in best or dead(best[n][2])}
    best.update({n: claims[n] for n in owed_won})
    surfaces: dict[str, str] = {}      # the surface of an agent the roster places on a project with no registry row, where only the record names it
    if roster is not None:
        listed = {n: e for n, e in roster.entries.items() if e.board == roster.board and e.projects}
        old_names = {a: e for e in listed.values() for a in e.aliases}
        theirs, whole = others
        their_old = {a: e for e in theirs.values() for a in e.get("aliases") or ()}
        for n in sorted(set(best) | set(listed)):
            entry = listed.get(n) or old_names.get(n)
            if entry is not None:
                name, places = entry.name, [("front" if m.front else "back", m.project, m.id) for m in entry.projects]
            elif (got := theirs.get(n) or their_old.get(n)) is not None:
                name, places = n, [("front" if m["front"] else "back", m["project"], m["id"]) for m in got["projects"]]
            else:
                if whole and listed and n not in claims:
                    del best[n]
                continue
            rank, role, key, pid = min((ranked(r, k, reg.get(k) or {}), r, k, i) for r, k, i in places)
            if n not in best or best[n][1:] != (role, key):
                owed_won.discard(n)                          # the page's claim was for another place
            best[n] = (rank, role, key)
            if key not in reg:
                a = ((_pr.entries().get(pid) or {}).get("agents") or {}).get(name)
                if _kp.off_sala(a):
                    surfaces[n] = _pr.surface_of(a)
    def surface(n: str, k: str) -> str:
        return surface_agents(reg.get(k) or {}).get(n) or surfaces.get(n, "")
    out = {n: {"role": r, "project": k}
               | ({"keeper": True} if n in marked else {})
               | ({"surface": surface(n, k)} if r == "front" and surface(n, k) else {})
               | ({"page_owed": True} if n in owed_won else {})
               | ({"live": n in live} if live is not None else {})
               | ({"renamed_to": ren[n.casefold()]} if n.casefold() in ren else {})
               | ({"id": ids[n]} if ids and n in ids else {})
            for n, (_rank, r, k) in sorted(best.items())}
    have = {n.casefold() for n in out}
    for role, n in _board_pair():       # the board's front and back agents answer with no project where no page or record lists them
        final = renamed_final(n, ren)
        if n and n.casefold() not in have and not (final and final.casefold() in have):
            out[n] = ({"role": role, "project": "", "board_agent": True}
                      | ({"keeper": True} if n in marked else {})
                      | ({"live": n in live} if live is not None else {})
                      | ({"renamed_to": ren[n.casefold()]} if n.casefold() in ren else {})
                      | ({"id": ids[n]} if ids and n in ids else {}))
            have.add(n.casefold())
    for old, e in sorted(out.items()):          # a session renamed by hand: the page or record still lists the old name, so the new name gets the old entry's role (never over an entry of its own)
        new = renamed_final(old, ren)
        if new and new.casefold() not in have:
            out[new] = {k: v for k, v in e.items() if k not in ("renamed_to", "id")} | ({"live": new in live} if live is not None else {}) | ({"id": ids[new]} if ids and new in ids else {})
            have.add(new.casefold())
    return out


def _board_pair() -> "tuple[tuple[str, str], ...]":
    """((role, name), …) of the board's own front and back agents (core/board_fields.py `front` and `back`); an unset one has the name ""."""
    from stackshot.core import board_fields as _bf
    return tuple(zip(("front", "back"), _bf.pair(), strict=True))


def renamed_final(name: str, ren: dict[str, str], limit: int = 8) -> str:
    """The name a rename chain ends at, from `name` through `ren` ({old name casefolded: new name}); "" when `name` was not renamed. At most `limit` steps, so a cycle ends; one that comes back to `name` gives ""."""
    cur, seen = name, {name.casefold()}
    for _ in range(limit):
        nxt = ren.get(cur.casefold())
        if not nxt or nxt.casefold() in seen:
            break
        cur = nxt; seen.add(nxt.casefold())
    return cur if cur != name else ""


def keeper_pages(name: str, reg: dict[str, dict[str, Any]] | None = None) -> list[str]:
    """The pages that mark the agent `name` as their keeper (a row whose role is "mark" and whose `session` is the agent), sorted: the project(s) it keeps, which are not always the one its roles entry names
    (that entry's `project` is the one it has its best role on). [] when nothing marks it. Never raises."""
    try:
        reg = registry() if reg is None else reg
        return sorted(k for k, e in reg.items() if isinstance(e, dict) and e.get("role") == _kp.MARK and str(e.get("session") or "") == name)
    except Exception:  # noqa: BLE001
        return []


def file_roles(reg: dict[str, dict[str, Any]] | None = None, live: set[str] | None = None, renames: dict[str, str] | None = None, roster: Any = None, ids: dict[str, str] | None = None,
               others: tuple[dict[str, dict], bool] = ({}, True)) -> dict[str, dict[str, Any]]:
    """session_roles() on the registry with the project record's owed agents laid in (an owed agent is a user-facing agent of its page too). `live` and `renames`: as in session_roles (sala_live's set; the fields are additive); `ids`: as in session_roles (ids_of, from the same rows).
    `roster` and `others`: what the writer of roles.json hands in, so that the file's front, back and project are the board rosters' (_session_roles_body). With no `roster` the answer is the pages'."""
    from stackshot.projects import projects as _prj
    reg = _prj.with_pending(registry() if reg is None else reg, made=True)
    return session_roles(reg, live, renames, ids) if roster is None else _session_roles_body(reg, live, renames, roster, ids, others)


# ---------- the pilot ----------
KINDS = {"slack": "Slack", "notion": "Notion", "gmail": "Gmail", "drive": "Drive", "github": "GitHub"}   # an anchor id's prefix → its type, as shown


def kind_of(anchor: str) -> str:
    """The type of an anchor, from its id ("slack:C…" → "Slack"). The title is the receiver's; the two meet only where a
    notice names the anchor ("Slack #team-news") — never by cutting one out of the other."""
    return KINDS.get(str(anchor or "").split(":", 1)[0], "Link")


_PILOT: dict = {"sig": None, "roots": [], "top": frozenset()}


def pilot_roots() -> list[str]:
    """The top-level page keys the router rules: every page of the registry (the
    [pilot] projects list is gone, a key left in a config is ignored), a sub-page counting for its top-level page. Read from the registry
    file whenever it changed."""
    return list(_pilot()[0])


def _pilot() -> tuple[list[str], frozenset[str]]:
    """_pilot_read, not copied; in a page draw, read once while the registry file is as it was."""
    return _pm.drawn(("anchors.pilot_roots", str(REGISTRY), _fc.stamp(REGISTRY)), _pilot_read)


def _pilot_read() -> tuple[list[str], frozenset[str]]:
    """(pilot_roots' list, the same keys as a set)."""
    try:
        st = os.stat(REGISTRY)
        sig: Any = (st.st_mtime_ns, st.st_size, st.st_ino)
    except OSError:
        sig = None
    if sig is None or sig != _PILOT["sig"]:
        dirs = set(_cfg.page_dirs())
        tops = {"/".join(k.split("/")[:2]) for k in registry() if k.count("/") >= 1 and k.split("/")[0] in dirs}
        _PILOT.update(sig=sig, roots=sorted(tops), top=frozenset(tops))
    return _PILOT["roots"], _PILOT["top"]


def pilot_root(project: str, roots: list[str] | None = None) -> str:
    """The top-level page this key is, or sits under ("projects/parent/sub" → "projects/parent"); "" for a key that names no page
    of the registry. Every page is the router's now, so this is a page's top-level key (it was a [pilot] projects match)."""
    parts = str(project or "").strip().strip("/").split("/")
    if len(parts) < 2:
        return ""
    top = "/".join(parts[:2])
    return top if top in (_pilot()[1] if roots is None else roots) else ""


def marked_for(root: str, reg: dict[str, dict[str, Any]]) -> str:
    """The agent the project at pilot root `root` marks as its keeper, "" with no mark: the mark of the page whose agents serve the root (the root itself, or, for a root that lists no agent of its
    own, the hub page its `hub:` line names when that lists agents: router_live.agent_root's rule). notice_name, stand_in and page_keeper all read the mark here. A mark on the board's front agent
    reads as its back session while the board's `back` field is set (past_door): the mark says who hears of the page, and that front agent is told nothing."""
    page = reg.get(root) or {}
    if page.get("agents"):
        return past_door(_kp.marked(root, reg), reg)
    hub = hub_of(root, reg)
    return past_door(_kp.marked(hub, reg), reg) if hub and hub != root and (reg.get(hub) or {}).get("agents") else ""


def sub_mark(project: str, reg: dict[str, dict[str, Any]]) -> str:
    """The keeper mark that reaches a sub-page (its own, else the nearest above it: keeper.marked), "" for a top-level page and with no mark. A sub-page that is a project of its own carries its mark on its
    row, while marked_for reads the top-level page's only. Read through past_door, as marked_for is."""
    key = str(project or "").strip().strip("/")
    return past_door(_kp.marked(key, reg), reg) if key.count("/") >= 2 else ""


def notice_name(project: str, reg: dict[str, dict[str, Any]] | None = None, roots: list[str] | None = None) -> str:
    """The name a project's notices are addressed to: the agent its top-level page marks as its keeper, else the session its notices fall to (fallback_main). The `display-name:` line names the project and keeps no one. "" for a key that names no page, or when no session can be named."""
    r = pilot_root(project, roots)
    if not r:
        return ""
    return marked_for(r, registry() if reg is None else reg) or fallback_main(r, reg)


# ---------- the keeper of a page with no agents of its own ----------
# A page that lists no user-facing agent has its notices go to: (1) its hub page's -main agent (the `hub:` line), else (2) the general -main
# agent of its scope (derive_scope): [router] general_<scope> for each scope of [project_scopes] (an instance names its own, e.g. general_team = "team-hub-main",
# general_infra = "projects/alpha"; the default scope's agent when the scope's page or agent does not exist). A value with
# a "/" names a page (its -main agent), any other value is an agent's name (found on the page that lists it as a user-facing agent).
# No scope has one by default: an instance that names none has no stand-in, and a notice for such a page is held.
GENERAL_DEFAULTS: dict[str, str] = {}


def surface_agents(e: dict[str, Any]) -> dict[str, str]:
    """The agents of a registry entry that are not sala sessions, {name: surface} (`slack`: an agent that answers his Slack app messages); {} for an entry that lists none, which is every entry
    of a record that never named a surface. A page has no such field: only the project record lays it (project_registry._overlay)."""
    got = e.get("surface_agents") if isinstance(e, dict) else None
    return {str(k): str(v) for k, v in got.items()} if isinstance(got, dict) else {}


def front_agents(e: dict[str, Any]) -> list[str]:
    """The user-facing agents a registry entry lists: its `agents:` map minus the `background:` ones, and minus the agents that are not sala sessions (surface_agents): a Slack agent is a front agent
    for the gates that guard one (session_roles), but never the project's -main agent, keeper, successor or the recipient of a router or audit notice, and every picker of "the front agent" reads this list."""
    back = {str(k) for k in (e.get("back_agents") or {})} | set(surface_agents(e))
    return [str(k) for k in (e.get("agents") or {}) if str(k) not in back]


def main_of(e: dict[str, Any]) -> str:
    """The front agent of a registry entry (front_pick.pick_front of its front_agents: with several, a -main one first, else the first listed), else ""."""
    return _fp.pick_front(front_agents(e))


# ---------- the front, lead and builder of a project, from the board roster ----------
# A lookup that reads the live registry (its `reg` is None) asks the roster first (core/roster.py, built from this board's own record; a project the roster places on another board is not answered
# from it). A front lookup answers from the roster alone (roster_fronts, with its exceptions), and so do the builder and the lead (_role_holder), whichever board holds the hub they read through. A retired project is on no board of the roster: its
# answer is the page's and, for the builder and the lead, the mandate wording's.
# A caller that hands in its own registry gets that registry's answer: the roster is not asked. The live registry (registry(), a LiveRegistry) is no caller's own: a front lookup handed it asks the roster
# as one handed None does (_front_main).
def _roster() -> Any:
    """The roster of this board, built once per pass (core/passmemo.py)."""
    return _pm.once("roster", _roster_read.load_roster, _roles_stamp)


def laid_from_other_board(project: str, reg: dict[str, dict[str, Any]]) -> bool:
    """Does a page this project's front agents are read from (front_pages) hold agents laid over from another board's record (_lay_other_boards)? Such a project's front lookups still answer from the pages
    where the roster here does not: the other board's record is what lists its agents."""
    return any((reg.get(p) or {}).get(LAID) for p in front_pages(project, reg))


def front_then(key: str, reg: dict[str, dict[str, Any]]) -> list[str]:
    """The keys the roster is asked for after `key`'s own (roster_read.front_of's `then`): its hub's, then the rest of front_pages, so a project with a `hub:` line still answers for its sub-pages where the hub lists none."""
    return [hub_of(key, reg), *front_pages(key, reg)]


def roster_fronts(project: str, reg: dict[str, dict[str, Any]], pages: Callable[[], list[str]], reader: str, without: str = "", or_pages: bool = False) -> list[str]:
    """The front agents of `project` the roster lists, sessions only and `without` (an agent leaving the map) taken out; [] where it lists none (roster_read.front_of). A page that reads through another
    (front_pages: a sub-page or a `hub:` line) asks for its own key first, then its hub's, then its top-level page's and that page's hub (front_then; with `or_pages`, the hub's only, as the page lists then cover the rest). `pages()`, the page lists' answer, stands for no project key, for a retired project, which the roster does not
    list, and, where the roster does not answer, for a project whose agents are another board's (laid_from_other_board). `or_pages` (the reader not moved off the page lists yet, router_live.agents_serving): `pages()` also where the roster lists none, with the `roster fallback:` line."""
    key = str(project or "").strip().strip("/")
    if not key:
        return pages()
    if _kp.retired(key, reg):                  # a retired project is on no board of the roster: its answer is the page's
        return pages()
    hub = hub_of(key, reg) if front_pages(key, reg) != [key] else ""      # a page that reads through a hub asks the roster for its own key, then the hub's
    def load() -> Any:
        ros, gone = _roster(), without.casefold()
        return _dc.replace(ros, entries={n: e for n, e in ros.entries.items() if n.casefold() != gone}) if gone else ros
    if or_pages:
        return _roster_read.front_with_fallback(key, pages, reader, load=load, sessions_only=True, then=hub)
    return _roster_read.front_of(key, pages, reader, load=load, then=front_then(key, reg), other_board=laid_from_other_board(key, reg))


def _front_main(project: str, reg: dict[str, dict[str, Any]] | None, reader: str, roots: list[str] | None = None, without: str = "") -> str:
    """The -main agent among a project's own front agents, "" when it has none. With `reg` None or the live registry itself (a LiveRegistry), or with `without` (then `reg` is the live registry with that agent taken off), among the roster's
    (roster_fronts): the one whose name ends in -main, else the first in the order the pages list them. Else the main_of of the first front_pages page that has one."""
    live = reg is None or bool(without) or isinstance(reg, LiveRegistry)
    reg = registry() if reg is None else reg
    keys = front_pages(project, reg, roots)
    def pages() -> list[str]:
        m = next((m for m in (main_of(reg.get(k) or {}) for k in keys) if m), "")
        return [m] if m else []
    names = roster_fronts(project, reg, pages, reader, without) if live else pages()
    listed = [n for k in keys for n in front_agents(reg.get(k) or {})]
    return _fp.pick_front(sorted(names), listed)


def _held_here(key: str, hub: str) -> bool:
    """Does this board hold the project of `key`: the key or its hub is listed with this board, or the key is listed with none. A lookup names no agent for another board's project: no item, anchor or
    message of it is this board's. True when the roster cannot be read, which the read that follows reports."""
    try:
        ros = _roster()
        return ros.board_of_project(key) in (None, ros.board) or bool(hub) and ros.board_of_project(hub) == ros.board
    except Exception:  # noqa: BLE001
        return True


class _Unread(Exception):
    """registry() could not read: raised out of a pass memo's build, so that the memo keeps nothing."""


def of_live_registry(name: str, work: Callable[[dict[str, dict[str, Any]]], Any]) -> Any:
    """`work(registry())`, which reads every page of the registry: worked out once per pass (core/passmemo.py: a draw, a tick) while the two files registry() reads are as they were. The registry is read
    after the files' stamps are taken, so a write in between is read again by the next call, and a read that failed gives `work({})` and is not kept. The value is shared by the pass: a caller that
    changes it copies it first."""
    def build() -> Any:
        reg = registry()
        if not isinstance(reg, LiveRegistry):      # registry() gives a plain {} for a read that failed
            raise _Unread
        return work(reg)
    try:
        return _pm.once(name, build, stamp=lambda: (str(REGISTRY), _fc.stamp(REGISTRY), _fc.stamp(_pr.record_path())))
    except _Unread:
        return work({})


def _front_names() -> "frozenset[str]":
    """The names session_roles() gives the role front. Inside a pass they are worked out once, so a lookup made for each project copies no role map."""
    return _pm.once("front_names", lambda: frozenset(n for n, r in session_roles().items() if r.get("role") == "front"), _roles_stamp)


def _role_holder(project: str, role: str, worded: Callable[[], list[str]], reader: str, gone: Callable[[str], bool] | None = None, retired_too: bool = False) -> list[str]:
    """[the roster's lead or builder of `project`], [] where it stores none. A page that reads through a hub asks the roster for its own key, then its hub's,
    and a stored holder is passed over when it is a retired session (unless `retired_too`) or `gone`, or is a front agent of some project, as background_ranked passes one over: a front agent gets no hand-off notice.
    `worded()`, the mandate wording's answer, stands only for no project key and for a retired project, which the roster does not list. A project that lists no agent at all answers the board's back agent (_board_stand_in)."""
    key = str(project or "").strip().strip("/")
    if not key:
        return worded()
    reg = registry()
    if _kp.retired(key, reg):           # as roster_fronts: a retired project is on no board of the roster
        return worded()
    hub = hub_of(key, reg)
    if not _held_here(key, hub):
        return []
    scoped = of_live_registry("anchors.scoped_agents", scoped_agents)
    def usable(n: str) -> bool:
        return n not in scoped and not (gone and gone(n)) and (retired_too or not _sr.retired(n)) and n not in _front_names()
    got = _roster_read.role_of(key, role, reader, usable=usable, load=_roster, then=hub if hub != key else "")
    got = got or [n for n in _board_stand_in(key, hub, reg) if usable(n)]
    return got if got or not laid_from_other_board(key, reg) else worded()      # as roster_fronts: where the roster does not answer for agents laid from another board's record, that record's page answers


def _board_stand_in(key: str, hub: str, reg: dict[str, dict[str, Any]]) -> list[str]:
    """[the board's back agent] for a project with a page that lists no agent at all: none on the pages whose hub is its hub (the roster's memberships), none on its own page, its top-level page or their hubs. [] for a key with no page, with no
    `back` field, or when the roster cannot be read."""
    from stackshot.core import board_fields as _bf
    back = _bf.get(_bf.BACK)
    if not back or key not in reg or any((reg.get(p) or {}).get("agents") for p in front_pages(key, reg)):
        return []
    try:
        listed = _pm.once("hubs_with_agents", lambda: frozenset(hub_of(m.project, reg) for e in _roster().entries.values() for m in e.projects), _roles_stamp)
    except Exception as exc:  # noqa: BLE001
        _roster_read.emit(f"roster unread: board back {key}: {type(exc).__name__}")
        return []
    return [] if hub in listed else [back]


def stood_in(project: str) -> bool:
    """Is the project's only builder the board's back agent standing in for it (_board_stand_in): it lists no agent of its own? A caller that checks a name against the page's own lists asks this."""
    key = str(project or "").strip().strip("/")
    reg = registry()
    return bool(key) and bool(_board_stand_in(key, hub_of(key, reg), reg))


def _roster_background(project: str, reader: str, gone: Callable[[str], bool] | None = None) -> list[str]:
    """The background agents the roster lists on the pages whose hub is the project's hub: those of the project's own key first, then of its hub, then of the hub's other pages; in each, a keeper first, then by name.
    A surface agent, a scoped agent, a retired session, one `gone` and a front agent of any project are left out. [] when the roster cannot be read."""
    key = str(project or "").strip().strip("/")
    try:
        ros, reg = _roster(), registry()
        hub = hub_of(key, reg)
        if not _held_here(key, hub):
            return []
        front = _front_names() | scoped_agents(reg)
        hits = []
        for n, e in ros.entries.items():
            mine = [m for m in e.projects if not m.front and hub_of(m.project, reg) == hub] if key else []
            if mine and e.kind != "surface" and not e.front and n not in front and not (_sr.retired(n) or (gone and gone(n))):
                hits.append((min((0 if m.project == key else 1 if m.project == hub else 2, "keeper" not in m.roles) for m in mine), n))
        return [n for _rank, n in sorted(hits)]
    except Exception as exc:  # noqa: BLE001
        _roster_read.emit(f"roster unread: {reader} {key}: {type(exc).__name__}")
        return []


# The words of a mandate that make a background agent a builder (router._BUILDER is this pattern).
BUILDER = re.compile(r"\b(?:build|builds|builder|building|maintain\w*|merg\w*|engineer\w*)\b", re.I)


# What the fleet tool writes at the end of the mandate line of an agent it spawns for one item.
SCOPED_SUFFIX = "(scoped to one item)"


def scoped_entry(a: Any) -> bool:
    """Is the agent of this record entry scoped to its own item(s): `scoped: true`, or a mandate line that ends SCOPED_SUFFIX? Such an agent is never picked as the builder, a fallback or a successor for another item;
    it stays a background agent of its project, so an item that names it keeps it."""
    return isinstance(a, dict) and (a.get("scoped") is True or str(a.get("mandate_line") or "").rstrip(" .").endswith(SCOPED_SUFFIX))


_SCOPED_HELD = threading.local()


@contextlib.contextmanager
def scoped_held(reg: dict[str, dict[str, Any]]):
    """Until the block ends, scoped_agents() of this very `reg` in this thread is read once. For a loop that asks it row by row and changes no row's `agents` or `scoped_agents`
    (the keeper fields of project_registry): each ask reads every row, so over 1,250 projects the loop's time grew with the square of their number."""
    was = getattr(_SCOPED_HELD, "held", None)
    _SCOPED_HELD.held = (reg, scoped_agents(reg))
    try:
        yield
    finally:
        _SCOPED_HELD.held = was


def scoped_agents(reg: dict[str, dict[str, Any]]) -> set[str]:
    """The names of the scoped agents (scoped_entry) of a page registry: those a row's `scoped_agents` names (laid from the record) and those whose mandate line says it. A caller does not change the set (scoped_held shares it)."""
    held = getattr(_SCOPED_HELD, "held", None)
    if held is not None and held[0] is reg:
        return held[1]
    out: set[str] = set()
    for e in reg.values():
        if isinstance(e, dict):
            out.update(str(n) for n in (e.get("scoped_agents") or {}))
            out.update(str(n) for n, m in (e.get("agents") or {}).items() if scoped_entry({"mandate_line": m}))
    return out


def background_ranked(project: str, reg: dict[str, dict[str, Any]] | None = None) -> list[tuple[int, int, str]]:
    """(class, order, name) of the project's background agents, best first: the `back_agents` of every page whose hub (hub_of) is the project's hub, each page read as it lists them, so an agent listed on
    the pages of two hubs counts for both, except a name session_roles marks front (front on any page: a front agent gets no hand-off notice) and a scoped agent (scoped_agents: it takes no other item); class 0 a mandate that says build, 1 one that says maintain, merge or engineer (BUILDER), 2 the rest; the order is the names' alphabetical order. The mandate is
    the page's own line, so an agent only the project record holds (its page line still owed, `owed_agents`) ranks in class 2 until the page lists it. `reg` = the page registry (default: the live one).
    [] when it cannot be read. The one ranking behind the hand-off machinery (service/handoff.py) and front_only."""
    from stackshot.projects import projects as _prj
    try:
        live = reg is None       # the live registry: a pass shares its two readings (_pending_registry, session_roles), so asking for many projects builds them once
        reg = _pending_registry() if live else _prj.with_pending(reg, made=True)
        hub = hub_of(project, reg)
        front = {n for n, r in session_roles(None if live else reg).items() if r.get("role") == "front"}      # front over back, as session_roles keeps one role per name
        front |= scoped_agents(reg)
        mand: dict[str, str] = {}
        for key, e in reg.items():
            if not isinstance(e, dict) or hub_of(key, reg) != hub:
                continue
            for n in (e.get("back_agents") or {}):
                n = str(n)
                if n in front:
                    continue
                m = "" if n in (e.get("owed_agents") or {}) else str((e.get("agents") or {}).get(n) or (e.get("back_agents") or {}).get(n) or "")
                if n not in mand or (not mand[n] and m):
                    mand[n] = m
        return sorted((0 if re.search(r"\bbuild", m, re.I) else 1 if BUILDER.search(m) else 2, i, n) for i, (n, m) in enumerate(sorted(mand.items())))
    except Exception:  # noqa: BLE001
        return []


def own_listed(project: str, names: list[str]) -> tuple[list[str], str]:
    """Which of `names` (background agents of the project's hub, under the names they answer to now) are the project's OWN: those the nearest page that lists any of them does, looking at the project's key, the
    pages above it and then its hub. A sub-page with agents of its own is a project of its own, so its agents are not the page above's. → (those names, that page's key when it is a sub-page, else "");
    (`names`, "") when none of those pages lists one."""
    reg = _pending_registry()
    renamed = {k.casefold(): v for k, v in roles_renamed().items()}
    parts = str(project or "").strip().strip("/").split("/")
    for key in [*("/".join(parts[:n]) for n in range(len(parts), 1, -1)), hub_of(project, reg)]:
        listed = {(renamed_final(str(n), renamed) or str(n)).casefold() for n in (reg.get(key) or {}).get("back_agents") or {}}
        own = [n for n in names if n.casefold() in listed]
        if own:
            return own, key if key.count("/") > 1 else ""
    return names, ""


def background_agent(project: str, reg: dict[str, dict[str, Any]] | None = None) -> str:
    """The one background agent a message that is no need of the person goes to: the builder the roster stores (`reg` None, as the message tool and the router's front gate ask), else the first background agent the
    roster lists on the project's hub (stored_background), so a component page with no background agent of its own has its hub's. "" when the project has none. A caller that passes a registry gets the mandate
    wording's ranking (background_ranked) alone."""
    def worded() -> list[str]:
        return [n for _c, _i, n in background_ranked(project, reg)[:1]]
    got = stored_background(project, worded, "background_agent") if reg is None else worded()
    return got[0] if got else ""


def builder_of(project: str, reg: dict[str, dict[str, Any]] | None = None) -> list[str]:
    """The project's BUILDER: the one the roster stores (`reg` None; where that one is retired, builder_stand_in's); for a registry passed in, the first background agent of background_ranked of class 0 or 1. A list of one, or none."""
    def worded() -> list[str]:
        ranked = background_ranked(project, reg)
        return [ranked[0][2]] if ranked and ranked[0][0] < 2 else []
    if reg is not None:
        return worded()
    got, passed = _stored_past_retired(project, worded, "builder_of")
    return got or (_roster_background(project, "builder_of")[:1] if passed else [])


def builder_stand_in(project: str, reader: str) -> list[str]:
    """Who builds for a project whose stored builder is retired: the first live background agent the roster lists (_roster_background). [] when a stored builder can be named, or none retired was passed over."""
    got, passed = _stored_past_retired(project, lambda: [], reader)
    return _roster_background(project, reader)[:1] if passed and not got else []


def _stored_past_retired(project: str, worded: Callable[[], list[str]], reader: str) -> tuple[list[str], bool]:
    """(_role_holder's stored builder, whether it passed over a retired one to get there), in one reading of the roster."""
    passed: list[str] = []
    def seen(n: str) -> bool:
        if _sr.retired(n):
            passed.append(n)
        return False
    return _role_holder(project, "builder", worded, reader, gone=seen), bool(passed)


def own_background(project: str, reg: dict[str, dict[str, Any]]) -> list[str]:
    """The background agents the page `project` itself answers with when it is a sub-page of its hub (hub_of) that lists background agents of its own, else []: the keeper its page marks itself when that is one of
    background_ranked's agents of the hub, then the page's own agents in that ranking's order. A project's notice goes to these before the hub's builder: the agents of a sub-page that keeps its own are
    its own, as own_listed has it, and the hub's builder is no one's stand-in for them. A page the hub is (or one that lists none) answers [] and keeps the hub-wide ranking."""
    try:
        key = str(project or "").strip().strip("/")
        if not key or hub_of(key, reg) == key:
            return []
        own = {str(n).casefold() for n in ((reg.get(key) or {}).get("back_agents") or {})}
        if not own:
            return []
        ranked = [n for _c, _o, n in background_ranked(key, reg)]
        mark = _kp.marked(key, reg) if (reg.get(key) or {}).get("role") == _kp.MARK else ""      # the page's own mark, not one it inherits from the page above (that is the hub's)
        first = [n for n in ranked if mark and n.casefold() == mark.casefold()]
        return [*first, *(n for n in ranked if n.casefold() in own and n not in first)]
    except Exception:  # noqa: BLE001
        return []


def stored_builder(project: str, worded: Callable[[], list[str]], reader: str, gone: Callable[[str], bool] | None = None, retired_too: bool = False) -> list[str]:
    """[the builder the roster stores for `project`], [] where it stores none or the one it stores is a retired session or `gone` (_role_holder, which `worded` is for). `retired_too`: a retired one is
    named as well, for a caller that delivers nothing to the name."""
    return _role_holder(project, "builder", worded, reader, gone=gone, retired_too=retired_too)


def stored_lead(project: str, worded: Callable[[], list[str]], reader: str, gone: Callable[[str], bool] | None = None) -> list[str]:
    """[the lead the roster stores for `project` (Roster.lead_of)], as stored_builder."""
    return _role_holder(project, "lead", worded, reader, gone=gone)


def stored_background(project: str, worded: Callable[[], list[str]], reader: str, gone: Callable[[str], bool] | None = None) -> list[str]:
    """[the background agent of `project` that stands for it]: the stored builder (stored_builder), else the first of the background agents the roster lists on its hub (_roster_background). A list of one, or none."""
    return stored_builder(project, worded, reader, gone=gone) or _roster_background(project, reader, gone)[:1]


def front_only(project: str, reg: dict[str, dict[str, Any]] | None = None) -> bool:
    """Is the project front-only: it has no builder (builder_of: none stored in the roster for its own key or its hub's)? The one test of "has this project a builder", the
    hand-off machinery's too (service/handoff.handoff_builder). An unknown or empty key is front-only. A registry passed in is judged by mandate wording alone."""
    return not builder_of(project, reg)


def front_value() -> str:
    """The board's one front agent as sole_front reads it: `[front] agent` while the settings still name one, else the front the board's record stores (core/board_fields.py, `project.py board-set front NAME`). "" when neither."""
    from stackshot.core import board_fields as _bf
    return str(_cfg.FRONT_AGENT.raw() or "").strip() or _bf.get(_bf.FRONT)


def _general_value(scope: str) -> str:
    """`[router] general_<scope>`, else the scope's default. A value is a page key where the settings name no agent (its -main agent, or with `back` its lead), or an agent's name as before."""
    v = str(_cfg.get("router", f"general_{scope}") or "").strip()
    return v or GENERAL_DEFAULTS.get(scope, "")


def _general_resolve(value: str, reg: dict[str, dict[str, Any]], back: bool = False) -> tuple[str, str]:
    """A general_<scope> value → (the agent, the page that lists it, "" when none does); ("", "") when it names no such agent. An agent's name counts when a page lists it as a front agent. Where `reg` is the live registry
    (a LiveRegistry) it also counts when the roster has an entry for it on this board marked front (not a surface agent), with the project the roster lists it on as the page; a name the roster has no entry for does not.
    With `back`, a page key whose page lists no front agent gives its lead (background_lead), and an agent only listed as a background agent resolves too (a general_<scope> may name a project's lead: general_main);
    `[front] agent` never does. A page key whose page lists no front agent resolves to nothing: a name line keeps no one."""
    if not value:
        return "", ""
    if "/" in value:
        value = value.strip("/")
        e = reg.get(value) or {}
        main = main_of(e)
        if not main and back and e:
            main = background_lead(value)      # the lead step names a page where it used to name the lead: the page's keeper, else the lead the roster stores, else its builder by wording
        return (main, value) if main else ("", "")
    hits = sorted((bool(e.get("hub")), k.count("/"), k) for k, e in reg.items() if value in (e.get("agents") or ()) and value in front_agents(e))      # the first test spares 1,000+ pages a list each
    if not hits and back:
        hits = sorted((bool(e.get("hub")), k.count("/"), k) for k, e in reg.items() if value in (e.get("back_agents") or {}) and value not in surface_agents(e))
    if hits:
        return value, hits[0][2]
    if isinstance(reg, LiveRegistry):
        return _board_agent(value, reg, back)
    return "", ""


def _board_agent(name: str, reg: dict[str, dict[str, Any]], back: bool, any_board: bool = False) -> tuple[str, str]:
    """(the agent, the project the roster lists it on or "") for an agent that belongs to this board and that no page lists: an entry of this board the roster marks front, and with `back` any session of this board it lists. A
    name the roster has no entry for (a setting's misspelling), an agent of another board (unless `any_board`: the name is this board's own `[front] agent` setting, the operator's word that it is this board's front) and a surface agent (a Slack agent is never the main agent nor a notice's recipient, as front_agents has it) give ("", ""),
    and so does a roster that cannot be read: a fault of the roster never costs the caller its answer."""
    try:
        ros = _roster()
        e = ros.entries.get(name)
        if e is None or (e.board != ros.board and not any_board) or e.kind == "surface" or not (e.front or back):
            return "", ""
        keys = sorted((bool((reg.get(m.project) or {}).get("hub")), m.project.count("/"), m.project) for m in e.projects if m.front or back)
        return name, keys[0][2] if keys else ""
    except Exception as exc:  # noqa: BLE001
        _roster_read.fell_back("general_main", name, type(exc).__name__)
        return "", ""


def general_main(project: str, reg: dict[str, dict[str, Any]] | None = None, roots: list[str] | None = None, back: bool = False) -> tuple[str, str]:
    """The general -main agent a page with no agent of its own falls to, and the page that lists it → (agent, page), ("", "") when the scope
    has none. With `back`, the value may name a background agent, a project's lead: only the lead step reads it so (router.Context.unplaced_to, for a notice that does not need the owner); every other reader takes front agents only. The scope is the one the project picker shows (projects.derive_scope: the key's prefix, the page's org and tags, the names of
    its agents); a scope with no general agent falls back to the default scope's. `roots`: the pilot roots to read the page's root from (pilot_root's argument; given, the registry file is not read for them)."""
    from stackshot.projects import projects as _prj
    reg = registry() if reg is None else reg
    root = pilot_root(project, roots) or "/".join(str(project or "").strip("/").split("/")[:2])
    scope = _prj.derive_scope(root, reg.get(root) or {}, reg)
    for sc in dict.fromkeys([scope, _prj.default_scope()]):
        got = _general_resolve(_general_value(sc), reg, back=back)
        if got[0]:
            return got
    return "", ""


def front_pages(project: str, reg: dict[str, dict[str, Any]], roots: list[str] | None = None) -> list[str]:
    """The pages whose front agents a project has: its own page (a sub-page lists its own), its top-level page, and the hub each of those names (hub_of: a `hub:` line in the chain, else the top-level page)."""
    key = str(project or "").strip().strip("/")
    root = pilot_root(project, roots) or "/".join(key.split("/")[:2])
    return [k for k in dict.fromkeys([key, root, hub_of(key, reg), hub_of(root, reg)]) if k]


def has_front(project: str, reg: dict[str, dict[str, Any]] | None = None) -> bool:
    """Has the project a user-facing agent: one the roster lists (`reg` None), else one its page, its top-level page or a hub of theirs lists? False for a one-session page (a name line and no agents map) and for a
    page with background agents only: only the router's passes use the general -main agent."""
    return bool(_front_main(project, reg, "has_front"))


def past_door(agent: str, reg: dict[str, dict[str, Any]] | None = None) -> str:
    """Who stands in for `agent` where a session is picked to be told or to move something: its back session where the board's front agent has a door (fleet/front_door.py door_for, the one rule of it), else `agent` itself.
    Every pick that can end at the front agent (fallback_main, marked_for, the router's contact, the hand-over's candidates) passes here, so none hands out a session that takes no notice and moves nothing.
    A pick made from a registry passes it as `reg`: the registry build asks these picks for each page's keeper, and a door that built the registry again from in there would not end."""
    from stackshot.fleet import front_door as _fd      # it asks this module who the front agent is
    return _fd.door_for(agent, reg) or agent


def fallback_main(project: str, reg: dict[str, dict[str, Any]] | None = None, roots: list[str] | None = None) -> str:
    """The session a project's notices fall to when its page names none: its -main agent (own_main), or that agent's back session when it is the board's front agent and the board's `back` field is set (past_door). "" when none can be named.
    `roots`: as in general_main."""
    return past_door(own_main(project, reg, roots), reg)


def own_main(project: str, reg: dict[str, dict[str, Any]] | None = None, roots: list[str] | None = None) -> str:
    """The -main agent that stands for a project: the project's own (_front_main: the roster's, else its page's or hub's), else the scope's general one (general_main), else the configured one front (sole_front). "" when none can be named.
    It says who the agent is, the board's front agent included; who is told or moves something is fallback_main."""
    main = _front_main(project, reg, "fallback_main", roots)
    if main:
        return main
    reg = registry() if reg is None else reg
    root = pilot_root(project, roots) or "/".join(str(project or "").strip("/").split("/")[:2])
    return general_main(root, reg, roots)[0] or sole_front(reg)


def background_lead(project: str, reg: dict[str, dict[str, Any]] | None = None, roots: list[str] | None = None, retired: Any = None) -> str:
    """The lead of a project that has a background agent and no front agent (has_front is False): the agent its page marks as its keeper, else the lead the roster stores (`reg` None; Roster.lead_of), else the first
    background agent the roster lists on its hub (_roster_background; for a registry passed in, background_ranked's first), skipping a retired one (`retired(name)`, default: session_roles marks it retired), so a project whose lead is gone falls to the next
    background agent, and with none left to fallback_main's pick. "" for a project with a front, and for one with no background agent. The lead takes the chores that ask nothing of the owner; a message marked
    `[for <owner>]` never goes to it (a front agent takes those)."""
    live = reg is None
    if has_front(project, reg):
        return ""
    given = reg              # None goes on to session_roles and background_ranked as it came, so a pass shares what they build
    reg = registry() if reg is None else reg
    if retired is None:
        try:
            roles = session_roles(given)
        except Exception:  # noqa: BLE001
            roles = {}
        retired = lambda n: bool((roles.get(n) or {}).get("retired"))
    root = pilot_root(project, roots) or "/".join(str(project or "").strip("/").split("/")[:2])
    mark = marked_for(root, reg)
    if mark and not retired(mark):
        return mark
    def worded() -> list[str]:
        return [n for _c, _i, n in background_ranked(project, given) if not retired(n)][:1]
    got = (stored_lead(project, worded, "background_lead", gone=retired) or _roster_background(project, "background_lead", retired)[:1]) if live else worded()
    return got[0] if got else ""


def chore_main(project: str, reg: dict[str, dict[str, Any]] | None = None, roots: list[str] | None = None, retired: Any = None) -> str:
    """Where a project's chores (the audit's tells and chases, a page's debts, a hand-off's last rung) go when they ask nothing of the owner: the lead of a project with a background agent and no front
    (background_lead), else fallback_main. A message marked `[for <owner>]` goes to fallback_main, never here."""
    return background_lead(project, reg, roots, retired) or fallback_main(project, reg, roots)


def sole_front(reg: dict[str, dict[str, Any]] | None = None) -> str:
    """The board's one front agent (front_value: `[front] agent`, else the front the board's record stores): the one front agent that stands for a project whose page, top-level page and hub (front_pages) list no front agent of their own: a question or a script's item is filed under it, it is the contact of such a
    project's items, it can be named as one, and it ends the fallback chain of fallback_main. An agent's name or a page key (as general_<scope>); it counts while the board's record names it as the front or some page lists it as a front
    agent (a lookup handed a copy of the registry keeps the page answer), and, with the board's `back` field set, an agent of another board that the session registry knows (_door_front_elsewhere). "" when the key is not set or names none: nothing changes for the instance."""
    value = front_value()
    if not value:
        return ""
    reg = registry() if reg is None else reg
    got = _general_resolve(value, reg)[0]
    if not got and isinstance(reg, LiveRegistry) and value == str(_cfg.FRONT_AGENT.raw() or "").strip():
        got = _board_agent(value, reg, False, any_board=True)[0]      # the explicit setting stands though the roster files the agent under another board (a board run as its own server)
        got = got or _door_front_elsewhere(value)
    return got


def _door_front_elsewhere(name: str) -> str:
    """`name`, the `[front] agent` setting that no page and no roster entry resolves, when the board's `back` field is set (the door then guards the name as it stands), the session registry knows it as a session that is not retired, and
    it is no agent of this board (no entry, or another board's) and no surface agent; else "". An agent of another board works as the front this way; a misspelled or gone name, and a background agent of this board, do not."""
    from stackshot.core import board_fields as _bf
    if not _bf.get(_bf.BACK) or not _sr.resolve(name) or _sr.retired(name):
        return ""
    try:
        ros = _roster()
        e = ros.entries.get(name)
        return name if e is None or (e.board != ros.board and e.kind != "surface") else ""
    except Exception as exc:  # noqa: BLE001
        _roster_read.fell_back("sole_front", name, type(exc).__name__)
        return ""


def contact_main(project: str, reg: dict[str, dict[str, Any]] | None = None, without: str = "") -> str:
    """The agent an item's contact falls to: the project's own -main agent (_front_main), else the configured one front (sole_front), else the scope's general one (general_main).
    `without`: `reg` is the live registry with that agent taken off (a retire the registry has not followed yet), so the roster is asked all the same, without it."""
    own = _front_main(project, reg, "contact_main", without=without)
    if own:
        return own
    reg = registry() if reg is None else reg
    root = pilot_root(project) or "/".join(str(project or "").strip("/").split("/")[:2])
    return sole_front(reg) or general_main(root, reg)[0]


def contact_lead(project: str) -> str:
    """What an item's contact reads as where there is no front agent to name (contact_main is ""): the project's lead (background_lead), passing over one that is a front agent on another page.
    Only for showing it: worked out at each read and never stored, since a stored name counts as a front agent's as soon as any page lists it as one, and then it is sent things. "" when there is none."""
    def lead() -> str:
        try:
            roles = session_roles()
        except Exception:  # noqa: BLE001  — with no roles nobody can be told from a front agent, so nobody is named
            return ""
        def passed_over(n: str) -> bool:      # retired, or front on any page
            held = _sr._role_name(roles, _sr._store_ref(n))
            return bool((roles.get(n) or {}).get("retired")) or (roles.get(held) or {}).get("role") == "front"
        return background_lead(project, retired=passed_over)
    return _pm.once(("contact_lead", project), lead, _roles_stamp)      # a read of every open item asks once per project


# ---------- derived sessions + bindings ----------
def counts_for(entry: dict[str, Any], project: str, t: dict[str, Any]) -> bool:
    """Does the anchor `entry` of page `project` count for item `t` when the receivers are chosen: an anchor scoped to items counts for every one of them, an item
    of any project (an anchor held by one page can be about items of several: a Slack DM has receivers in more than one project); a project-wide anchor counts for
    the open items of its own page's project. The same rule as anchor_scope.py, which reads it for one item from every page; this module cannot import that one."""
    scope = entry.get("items")
    return t["gid"] in scope if scope else project_of(t) == project


def sessions_for(project: str, entry: dict[str, Any], all_items: list[dict[str, Any]], reg: dict[str, dict[str, Any]], nm: dict[str, str] | None = None) -> set[str]:
    """The keeper session plus the movers of the open items the anchor counts for (counts_for: the items in its scope, of any project; all of the page's project's
    open items when it is project-wide), each pane under one identity (canonical)."""
    nm = names() if nm is None else nm
    s = {canonical(x, nm) for x in [keeper_session(project, reg)] if x}
    for t in all_items:
        if t.get("status") == "completed" or not counts_for(entry, project, t):
            continue
        o = mover_of(t)
        if o:
            s.add(canonical(o, nm))
    return s


def routes(store: dict | None = None, all_items: list | None = None, reg: dict | None = None) -> dict[str, list[dict[str, Any]]]:
    """anchor id → [{project, session, target, pilot, filter}]: who gets a notice on that anchor, and for which project (the page that holds it).
    Outside the pilot: the page's keeper session plus the movers of the open items in scope, of any project (target ""). In the pilot: the
    keeper session alone, and `target` says whom the notice is for — "for <agent>, …" when the anchor is scoped to items of the page's own project (their
    movers), else "project-wide" (every notice goes to that session with its target noted); the movers of scoped items of other projects are not named there."""
    store = load() if store is None else store
    all_items = items() if all_items is None else all_items
    live = reg      # None = the live registry: the keeper's address is then asked of the roster too, as router_live.holds asks it
    reg = registry() if reg is None else reg
    nm = names(); roots = pilot_roots()
    out: dict[str, list[dict[str, Any]]] = {}
    for project, entries in store.items():
        stew = notice_name(project, live, roots)
        for e in entries:
            base, frag = split_fragment(e.get("url", ""))
            a = anchor_id(base)
            if not a:
                continue
            flt = frag[8:].strip() if frag.startswith("mention=") else ""
            if stew:
                # `target` names the movers of the scoped items of the holding page's own project only (the router's anchor-item rule reads it and looks the mover up in this page's roster: an item
                # of another project has its mover in another roster, and a notice would reach that project's front agent unmarked); the keeper of the page gets the notice either way
                owners = sorted({nm.get(o, o) for o in (canonical(mover_of(t), nm) for t in all_items
                                 if t.get("status") != "completed" and e.get("items") and counts_for(e, project, t) and project_of(t) == project) if o})
                sess, target = {canonical(stew, nm)}, ("for " + ", ".join(owners)) if owners else "project-wide"
            else:
                sess, target = sessions_for(project, e, all_items, reg, nm), ""
            for s in sorted(sess):
                r = {"project": project, "session": s, "target": target, "pilot": bool(stew), "filter": flt}
                if r not in out.setdefault(a, []):           # two entries of one anchor (an old and a new name of a transferred repo, [github.moved]) route once
                    out[a].append(r)
    return out


def bindings(store: dict | None = None, all_items: list | None = None, reg: dict | None = None) -> tuple[dict[str, set[str]], dict[tuple[str, str], str]]:
    """→ ({anchor id: sessions}, {(anchor id, session): mention filter}) — what anchor-hub delivers on (derived from routes())."""
    b: dict[str, set[str]] = {}
    filters: dict[tuple[str, str], str] = {}
    for a, rs in routes(store, all_items, reg).items():
        for r in rs:
            b.setdefault(a, set()).add(r["session"])
            if r["filter"]:
                filters[(a, r["session"])] = r["filter"]
    return b, filters


# ---------- edits (the server's tool) ----------
def add(store: dict, project: str, urls: list[str], scope: list[str] | None, by: str, account_ok: bool = False) -> list[dict[str, Any]]:
    """Add URLs (or widen an existing anchor's scope: adding a URL already present with new items unions the items;
    adding it project-wide makes it project-wide). A URL that is already there is put on again, so its `added` time is now: the anchor sweep's quiet rule counts its 14 days from the later of the
    issue's last activity and `added`, and an anchor someone has just added again must not go on the next tick. Returns the project's list.
    The one place an anchor is stored, so the one place the board's kind is kept: an anchor that reads a person's own account (reads_own_account) is stored only with `account_ok` (the caller has
    checked the signed caller is the personal board's owner, config.personal_owner_ok, or an agent of that board signed in by its key) and only on a personal board; any other is skipped with one line, never raised.
    No anchor is stored on a board the anchors service's sign-ins do not serve (signins_serve_board)."""
    lst = store.setdefault(project, [])
    now = time.time()
    served = signins_serve_board()
    for u in urls:
        u = u.strip()
        if not served:
            print(f"anchors: not stored on {project}: {u[:60]!r}: {NOT_SERVED}", file=_sys.stderr, flush=True)
            continue
        if reads_own_account(anchor_id(split_fragment(u)[0]) or "") and not (account_ok and _cfg.board_kind() == "personal"):
            print(f"anchors: not stored on {project}: {u[:60]!r} reads a person's own account and this board is not personal, or the caller is neither its owner nor one of its agents", file=_sys.stderr, flush=True)
            continue
        cur = next((e for e in lst if e.get("url") == u), None) or next((e for e in lst if same_url_key(e.get("url", "")) == same_url_key(u)), None)   # [github.moved]: the old-name entry of the same PR is the one
        if cur is None:
            lst.append({"url": u, "items": sorted(set(scope)) if scope else None, "added": now, "by": by})
        else:
            if scope and cur.get("items") is not None:
                cur["items"] = sorted(set(cur["items"]) | set(scope))
            elif not scope:
                cur["items"] = None
            cur["added"] = now
    return lst


def remove(store: dict, project: str, urls: list[str]) -> list[dict[str, Any]]:
    gone = {same_url_key(u) for u in urls}
    lst = [e for e in store.get(project, []) if e.get("url") not in {u.strip() for u in urls} and same_url_key(e.get("url", "")) not in gone]
    if lst:
        store[project] = lst
    else:
        store.pop(project, None)
    return lst


UNREADABLE_DAYS_MAX = 3650           # the most [anchor_hub] unreadable_days counts: a larger number would only push the removal day beyond what a date can show
UNREADABLE_DAYS = 7                  # an anchor the anchors service has not been able to read for this many days is removed by the anchor sweep ([anchor_hub] unreadable_days)


def unreadable_days() -> int:
    """[anchor_hub] unreadable_days: how many days an anchor stays on its page while the anchors service cannot read it; 7 when the setting is absent, no whole number or below 1; at most 3650."""
    v = _cfg.get("anchor_hub", "unreadable_days", default=UNREADABLE_DAYS)
    return min(v, UNREADABLE_DAYS_MAX) if isinstance(v, int) and not isinstance(v, bool) and v >= 1 else UNREADABLE_DAYS


def _removal_note(u: dict[str, Any]) -> str:
    """The end of an unreadable anchor's line once its removal clock runs (`at`, the epoch the anchors service confirmed it could not read it): the day it is removed if it still cannot be read."""
    at = u.get("at")
    if isinstance(at, bool) or not isinstance(at, (int, float)) or at <= 0:
        return ""
    try:
        day = datetime.fromtimestamp(at + unreadable_days() * 86400, _cfg.tz()).strftime('%Y-%m-%d')
    except (ValueError, OverflowError, OSError):      # a clock too far out for a date: the listing goes on without it
        return ""
    return f" (removed on {day} if it still cannot be read)"


def fmt(entries: list[dict[str, Any]], status: dict[str, dict[str, Any]] | None = None, boxes: dict[str, str] | None = None) -> str:
    """A project's anchors, one per line. With anchor-hub's per-anchor status (status.json "anchors") each line also says
    what the anchors service made of it: its name there, or that the anchors service cannot read it and why. With `boxes` ({label: address} of the mailboxes the
    anchors service reads) a Gmail query line names the mailboxes it reads (`Gmail from:x · work, home`), also before the anchors service has named it."""
    def hub(e: dict[str, Any]) -> str:
        aid = anchor_id(split_fragment(e.get("url", ""))[0]) or ""
        st = (status or {}).get(aid) or {}
        u = st.get("unreadable")
        if u:
            return f" — UNREADABLE by the anchors service since {u.get('since')} {_cfg.tz_abbr()}: {u.get('why')}" + (_removal_note(u) if u.get("warned") else " (being asked once more before the keeper is warned)")
        if boxes and gmail_query(aid) is not None:
            return f" — Gmail {gmail_title(aid, boxes)}"
        return f" — {st['label']}" if st.get("title") else ""
    return "\n".join(f"- {e.get('url')}  [{'project-wide' if not e.get('items') else 'items: ' + ', '.join(e['items'])}]{hub(e)}" for e in entries) or "(none)"


# ---------- one-time migration from item anchors ----------
def migrate() -> str:
    """Move every open item's metadata.anchors to its project, scoped to that item; strip the field from all items."""
    store = load()
    moved = stripped = 0
    served = signins_serve_board()
    for f in glob.glob(str(STORE / "?" / "*.json")):
        if os.path.basename(f) in ("machine.json", "sessions.json"):
            continue
        try:
            t = json.load(open(f, encoding="utf-8"))
        except Exception:
            continue
        md = t.get("metadata") or {}
        if "anchors" not in md:
            continue
        gid = f"{os.path.basename(os.path.dirname(f))}{t['id']}"
        project = project_of(t)
        if t.get("status") != "completed" and project:
            kept = []
            for u in md.get("anchors") or []:
                if not served or (reads_own_account(anchor_id(split_fragment(str(u))[0]) or "") and _cfg.board_kind() != "personal"):
                    kept.append(u)       # what `add` would not store stays on the item, not deleted
                    continue
                add(store, project, [str(u)], [gid], by="migration", account_ok=True)      # on a personal board the legacy anchor is the board's own person's
                moved += 1
            md["anchors"] = kept
        else:
            md["anchors"] = []
        if not md["anchors"]:
            md.pop("anchors", None)
        t["metadata"] = md
        st = os.stat(f)
        tmp = f + ".tmp"
        with open(tmp, "w", encoding="utf-8") as out:
            json.dump(t, out, ensure_ascii=False, indent=1)
        os.replace(tmp, f)
        os.utime(f, (st.st_atime, st.st_mtime))   # a migration is not a change of the item
        stripped += 1
    save(store)
    return f"moved {moved} anchors from {stripped} items into {FILE}"


if __name__ == "__main__":
    import sys
    cmd = sys.argv[1] if len(sys.argv) > 1 else "bindings"
    # every subcommand but `routes-json` reads or writes anchors.json: off the server box that is an old copy.
    # `routes-json` prints the routes of whatever config it is given (another board's server calls it that way).
    if cmd != "routes-json":
        why = _cfg.record_host_refusal("~/stackshot/bin/stackshot anchors", sys.argv[1:])
        if why:
            print(f"anchors: {why}", file=sys.stderr)
            sys.exit(1)
    if cmd == "migrate":
        print(migrate())
    elif cmd == "list":
        for p, es in load().items():
            print(p); print(fmt(es))
    elif cmd == "routes-json":
        # `routes()` of the config this process runs with, as one JSON object {anchor id: [route]}: how anchor-hub reads another board's bindings (STACKSHOT_CONFIG=<that board's toml>)
        print(json.dumps(routes(), ensure_ascii=False))
    else:
        b, fl = bindings()
        for a, s in sorted(b.items()):
            print(f"{a:24} → {', '.join(sorted(s))}")


def roles_live(path: str | os.PathLike[str] | None = None) -> dict[str, bool]:
    """The `live` flag of every session in roles.json (the file the server keeps from sala_live) as {name: bool}; a name whose entry carries no flag is left
    out, and so is every name when the file is missing, unreadable or was written while sala could not be read (no entry has the field). A reader that hides
    what is not live asks `flags.get(name, True)`: an unknown is shown, never hidden. Never raises."""
    try:
        d = json.load(open(path if path is not None else _cfg.state("roles.json"), encoding="utf-8"))
        return {str(n): r["live"] for n, r in (d.get("sessions") or {}).items() if isinstance(r, dict) and isinstance(r.get("live"), bool)}
    except Exception:  # noqa: BLE001
        return {}


def roles_renamed(path: str | os.PathLike[str] | None = None) -> dict[str, str]:
    """The `renamed_to` of every session in roles.json as {old name: new name}: a name sala keeps only as an alias of a renamed session. A reader that draws agents leaves such
    a name out (it reads live, being an alias, but it names nobody now). {} when the file is missing, unreadable or carries none. Never raises."""
    try:
        d = json.load(open(path if path is not None else _cfg.state("roles.json"), encoding="utf-8"))
        return {str(n): r["renamed_to"] for n, r in (d.get("sessions") or {}).items() if isinstance(r, dict) and isinstance(r.get("renamed_to"), str) and r["renamed_to"]}
    except Exception:  # noqa: BLE001
        return {}


def role_ids(sessions: dict[str, Any]) -> dict[str, str]:
    """roles.json's `ids` (step B): the permanent id of each named session in `sessions` (the file's name-keyed map) that the fleet tool's registry
    resolves to one session. Names stay the keys, since hooks on every box read the file by name; a reader that wants the permanent
    id takes it from here. {} while there is no registry or nothing resolves."""
    out = {}
    for n in sorted(sessions):
        sid = _sr.resolve(n)
        if sid:
            out[n] = sid
    return out
