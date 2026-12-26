"""create.py: creating an item: every gate and every write of the create tool, in the order they ran in server.py.

`create_item` is the one place an item is created: the create tool (`stackshot_create`, which stays on the surface and only parses its input and shapes the reply) and the three scripts' routes of
the client API (a pane's question, the terminal prompt's row, a watcher's job-gap item) all come through it, so a script cannot file what the tool would refuse. It runs the gates, takes the item's
id (the issue's number when the GitHub id switch is on, else the next local one), saves the item through the write path (`writes.save`), remembers the request id, charges the page debt, tells the
sessions the item names, publishes, and builds the reply. The order of those steps is part of what a create means and is kept as it was in server.py.

The request map (`requests.json`: a request id and the item it filed) is this module's: a retry with the same request id returns the item the first call made (`_requests`, `_remember_request`).

The write gates a create runs are service/gates.py's (`_gates.gate_*`, in the order they ran in server.py), the field and decision rules model/'s (`field_gates.py`, `decision_gates.py`, the similar-items rule `similar.py`), each called on its
module. The notices a create runs and the helpers of the areas that still sit in server.py are reached through `Hooks`, which web/wiring.py fills once with `install` (web/server.py calls it at its import) (this module cannot import server.py: the surface sits above it), and each of them leaves
`Hooks` when its area moves under service/. A hook is looked up on its owner module (by web/wiring.py) when a create runs, so a suite that replaces one there still reaches the create; a suite that replaces a gate or a rule patches it on its owner. Three thread-local flags of server.py are read by a create and also by the gates, the update tool and the telling, so they
stay thread-locals there until those areas move and a create reads them through `Hooks`: `session_next` (the create or update tool's own call, set by `session_write`), `question` (a script's
question: set by the question, terminal-prompt and watcher routes around their create) and `terminal_row` (the terminal prompt's and the job-gap routes' row).

Imports point down only: this module imports the domain and core and the store's readers beside it (service/store.py), never web/."""
from __future__ import annotations

import json
import os
import sys
import tempfile
import threading
import time
from dataclasses import dataclass
from typing import Any, Callable

from fastmcp.exceptions import ToolError

from stackshot.anchors import anchors as _anc
from stackshot.core import call_log as _calls
from stackshot.core import config as _cfg
from stackshot.core import instance as _inst
from stackshot.core import members as _members
from stackshot.core.store import _item_files, _next_id
from stackshot.fleet.sessions_registry import _session_label
from stackshot.github import ghsync as _gh
from stackshot.model import brief_text as _brief_text
from stackshot.model import decision_gates as _dg
from stackshot.model import item_project as _iproj
from stackshot.model import member_gates as _mgates
from stackshot.model import faults as _faults
from stackshot.model import field_gates as _fg
from stackshot.model import model as _model
from stackshot.model import similar as _sim
from stackshot.model import nextlines as _nl
from stackshot.model import next_rules as _nr
from stackshot.model import owner_steps as _owner_steps
from stackshot.model import steps as _steps
from stackshot.model import title_label as _tl
from stackshot.service import shell_links as _shell_links
from stackshot.service import canvas_arg as _canvas_arg
from stackshot.service import row_text as _row_text
from stackshot.model import timeline as _timeline
from stackshot.model.needs import _canon_needs, _needs_kinds, _needs_sessions
from stackshot.projects import pages as _pages
from stackshot.service import admission as _admission
from stackshot.service import anchor_offers as _anchor_offers
from stackshot.service import checks as _checks
from stackshot.service import ask_page_note as _ask_page_note
from stackshot.service import page_marks_note as _page_marks_note
from stackshot.service import canvas_words_note as _canvas_words_note
from stackshot.service import elsewhere_address_note as _elsewhere_address_note
from stackshot.service import size_notice as _size_notice
from stackshot.service import gates as _gates
from stackshot.service import item_read as _item_read
from stackshot.service import proofs as _proofs
from stackshot.service import telling as _telling
from stackshot.service import writes as _writes
from stackshot.service.store import _load, _path, _shown_ids
from stackshot.waits import stall as _stall
from stackshot.waits import until_write as _uw
from stackshot.waits import wait_list as _wl
from stackshot.waits import waiting as _wt

REQUESTS = _cfg.state("requests.json")      # the request map: a request id -> the item it filed (server.py makes its folder at start)
_REQ_LOCK = threading.RLock()      # the request map is read and rewritten whole: one thread at a time (the tool's creates and the client API's questions share it)


def _requests() -> dict[str, str]:
    with _REQ_LOCK:
        try:
            with open(REQUESTS, encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            return {}


def _remember_request(rid: str, gid: str) -> None:
    with _REQ_LOCK:
        d = _requests(); d[rid] = gid
        fd, tmp = tempfile.mkstemp(prefix=f".{REQUESTS.name}.", suffix=".tmp", dir=str(REQUESTS.parent))     # a name of its own, so no writer in another process shares one
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump(d, f)
            os.replace(tmp, REQUESTS)
        except BaseException:
            try:
                os.unlink(tmp)
            except OSError:
                pass
            raise


def similar_note(gid: str, subject: str, project: str, description: str = "") -> str:
    """The create reply's similar-items note (`model/similar.py` makes it, from the subject's words and the Goal sentence's of `description`): the stored items, the anchors registry's parent of a project and the clock are read here. A note only: any failure gives "" and the create stands."""
    try:
        if not _sim._subject_words(subject) and not _sim._goal_words(description):
            return ""

        def stored():
            for g, p in _item_files():
                try:
                    with open(p, encoding="utf-8") as f:
                        it = json.load(f)
                except Exception:
                    continue
                if isinstance(it, dict):
                    yield g, it

        try:
            reg = _anc.registry()
            parent_of = lambda p: _anc.hub_of(p, reg)
            sc = _anc.scope_ctx()
            grp = lambda it_: _anc.group_title(it_, sc)
        except Exception:
            parent_of = lambda p: p
            grp = None
        return _sim._similar_note(gid, subject, project, stored(), parent_of, time.time(), grp=grp, goal=description)
    except Exception:
        return ""


@dataclass(frozen=True)
class Hooks:
    """What a create still reaches in server.py (the notices and helpers it shares with the update tool, the close and the telling, the thread-local flags, a constant), in the names
    they have there without the leading underscore; web/wiring.py builds one and gives it to `install`. A gate raises `ToolError` itself; a flag is a function that reads the thread-local."""
    after_open: Callable[..., Any]
    anchor_wait_gate: Callable[..., Any]
    ask_owed: Callable[..., Any]
    contact_default: Callable[..., Any]
    evwait_gate: Callable[..., Any]
    fallback_wait_date: Callable[..., Any]
    fmt: Callable[..., Any]
    form_notes: Callable[..., Any]
    gate_ask: Callable[..., Any]
    gate_options: Callable[..., Any]
    lift_ask: Callable[..., Any]
    machine_note: Callable[..., Any]
    pr_anchor_note: Callable[..., Any]
    model_guards_on: Callable[..., Any]
    nag: Callable[..., Any]
    next_put: Callable[..., Any]
    owed_mark: Callable[..., Any]
    owner_then_default: Callable[..., Any]
    then_stands: Callable[..., Any]
    parse_wake: Callable[..., Any]
    publish: Callable[..., Any]
    record_fixes: Callable[..., Any]
    owing_note: Callable[..., Any]
    said_note: Callable[..., Any]
    session_id: Callable[..., Any]
    wait_alias_gate: Callable[..., Any]
    wake_at: Callable[..., Any]
    writer_owes: Callable[..., Any]
    ask_none: tuple[str, ...]             # the words that mean no ask, no observers, no check (server._ASK_NONE)


_hooks_: Hooks | None = None


def install(hooks: Hooks) -> None:
    """Give the create the gates and notices that are still server.py's (once, at its import)."""
    global _hooks_
    _hooks_ = hooks


def _hooks() -> Hooks:
    if _hooks_ is None:
        raise RuntimeError("the create has no hooks installed (web/wiring.py installs them, called from web/server.py at its import)")
    return _hooks_


def _language_mix_note(item: dict[str, Any], session: bool, gid: str) -> str:
    """The reply line of a session's create whose step, his next lines and brief are not in one language (brief_text.language_note): a note, never a refusal; a failed note is a stderr line."""
    try:
        return _brief_text.language_note(item) if session else ""
    except Exception as e:  # noqa: BLE001  — the item is filed
        print(f"create: {gid} language mix note not made: {e.__class__.__name__}: {e}", file=sys.stderr, flush=True)
        return ""


def _own_step(mover: str, needs_l: list[str], next_: str, agent: str, ask: str, none: Any) -> str:
    """On a board with no agents, the member whose own step a create is when it names no needs or next and no mover but the member: nothing else can move it. "" for any other call."""
    if _cfg.get("board", "agents") is not False or needs_l or len(_members.members()) != 1:
        return ""
    name = _members.first().name
    given = [str(v).strip().lower() for v in (mover, next_, agent, ask)]
    if given[0] == name.lower():
        given[0] = ""
    return "" if any(v and v not in none for v in given) else name


@_shell_links.on_write
@_faults.collected
def create_item(
    subject: str,
    description: str,
    project: str,
    owner: str,
    next: str = "",
    needs: list[str] | str = "",
    priority: str = "",
    due: str = "",
    anchors: list[str] | None = None,
    request_id: str = "",
    owner_name: str = "",
    ask: str = "",
    options: list[dict[str, Any]] | str | None = None,
    agent: str = "",
    observers: list[str] | str = "",
    after: list[str] | str = "",
    said: list[dict[str, Any]] | str | None = None,
    check: str = "",
    by: str = "",
    goal: str = "",
    mover: str = "",
    then: str = "",
    wait_kind: str = "",
    wait_anchor: str = "",
    wait_event: str = "",
    ask_by: str = "",
    draft: str = "",
    links: Any = None,
    canvas: Any = None,
    draft_head: Any = None,
    brief: str = "",
    happened: str = "",
    step_proof: list[dict[str, Any]] | str | None = None,
    contact: str = "",
    extra: dict[str, Any] | None = None,
    fixes: "list[tuple[str, str, str]] | None" = None,
    until: str = "",
    waits: list[dict[str, Any]] | str | None = None,
    wait_mode: str = "",
    test: bool = False,
    line_writer: str = "",
    told_by_caller: bool = False,
    wait_reason: str = "",
) -> tuple[str, str]:
    """Every gate and every write of the create tool, without its identity check (_who: the tool checks it, the client API's
    question write is proved by its machine token instead) -> (the new item's id, the tool's reply). The one place an item is
    created: the tool and `client.py post question` both come through here, so a script cannot file what the tool would refuse.
    `by` = the writer when it is a script and not the creating session ("<label> (a script on <machine>)"): the item is saved and
    mirrored under that name and records it as `filed_by`. The script owes no page, and nobody else is made to answer for its write
    except the page's keeper: the page debt is charged to the keeper of a pilot project's page (the keeper, or a page's own agent that
    is not a front agent) and told to it through the pilot relay, and to no one when the project has none; never to the creator, so a
    burst of filings leaves the creator's own page debts as they were (_owing_note is skipped for the script, so the filing's reply says nothing of the creator's debts either). The mover is told nothing (a front agent mover is never messaged about its item, and no session is named in needs here);
    each session the caller names in needs is told once, as for the tool.
    `line_writer` = the session the lines of `next` are recorded as written by, when not the creator (a filed request's step is its mover's, so the mover can reword it). `test` True: the item is one a proof or a live check makes (metadata.test, set here and never by an update); no list, count, notice or Slack post of a person's shows it (core/store.is_test)."""
    h = _hooks()
    fc = _faults.current()          # the faults of the form this create finds are kept and refused together (model/faults.py)
    if request_id:
        prev = _gh.resolve(_requests().get(request_id) or "")   # an id the worker re-keyed since → the item's id now
        if prev and _path(prev).exists():      # an entry whose item is gone is no previous entry: file anew (the map is rewritten below)
            it = _load(prev); it["gid"] = prev
            return prev, f"already created as {_gh.shown(prev)} (same request_id).\n" + h.fmt(it) + h.nag()
    subject, description, next, ask = (_shown_ids(x) for x in (subject, description, next, ask))   # g7 →
    subject_sent = subject       # all its words, for the title note
    for f_ in _fg.subject_faults(subject):
        fc.add(f_, text=True)
    fc.call(_fg._gate_recycle_item, subject)
    description = _fg.fix_bare_urls(description, None, session=_writes.session_next())       # a bare address in a description becomes a link to itself (the reply says so); next and ask keep the refusal
    goal_judged = _writes.session_next() and not by      # the create tool's own call: a script's item (the question route, a watcher, the terminal prompt) is filed whatever its first bullet
    if goal_judged:
        description = _fg.fix_goal_label(description)       # a goal word in another form opening the first bullet is written `Goal:` (a pure form fix; the reply says so)
    description, list_note = _fg.fix_list_shape(description)       # a numbered run on one line is put on lines of its own and a doubled bullet mark made one (a pure form fix; the reply says so, and History)
    description, split_note = _fg.fix_long_bullets(description)       # a bullet over the limit is split at its sentences (a pure form fix; the reply says so, and History)
    form_f = _fg.description_faults(description)
    for f_ in form_f:
        fc.add(f_, text=True)
    if goal_judged and form_f:
        fc.skip("the check that the description opens with its goal", "it reads the first bullet, which the faults of the description's form above leave unread")
    elif goal_judged and (f_ := _fg.goal_fault(description)):
        fc.add(f_, text=True)
    next = _steps.store_openers(next)      # the name that opens a line is the session's permanent id when the registry resolves it to one session; a person and every name it cannot place stay as written
    if next.strip() and _writes.session_next() and not by:      # judged as given, before the server splits or adds a line
        for f_ in _fg.bare_command_faults(next, set(), "a create", standing=f"{_members.first().name}: {ask}" if ask.strip() and ask.strip().lower() not in h.ask_none else ""):
            fc.add(f_, text=True)
    if next.strip() and _writes.session_next():
        next = _fg.fix_long_owner_lines(next, set())       # a line of his that runs long with several actions: one line per action (the reply says so)
    for f_ in _fg.next_faults(next, has_ask=bool(ask.strip()) and ask.strip().lower() not in h.ask_none, session=_writes.session_next()):
        fc.add(f_, text=True)
    ask = "" if ask.strip().lower() in h.ask_none else ask
    ask_bad = False
    if ask:
        ask_sent, n_ask = ask, fc.count
        ask = fc.call_text(h.gate_ask, ask, links=not _writes.question(), default="")      # a script's question links what it links: a script cannot make a decision page
        ask_bad = fc.count > n_ask
        if ask_bad:
            ask = ask_sent.strip()      # an ask that is not in the form is words, not state: the checks of the decision below read it as sent (they read a misshaped ask up to its first " · ") and its fault is listed with theirs
    for f_ in _fg.bare_url_faults({"description": description, "next": next, "ask": ask}, session=_writes.session_next()):
        fc.add(f_, text=True)
    for f_ in _fg.bare_board_id_faults({"subject": subject, "description": description, "next": next, "ask": ask, "goal": goal, "brief": brief, "wait_event": wait_event, "happened": happened, "wait_reason": wait_reason}, session=_writes.session_next()):
        fc.add(f_, text=True)      # the old single-board id form does not say which board: a session writes `<board name>#N`
    n_opts = fc.count
    opts = fc.call_text(h.gate_options, options, links=not _writes.question())
    opts_bad = fc.count > n_opts      # the options are refused and not stored here: the checks that read them (alternatives, an open question, the Recommend part) are named as not made, never kept as the same mistake again
    _row_text.check({"description": description, "ask": ask, "options": opts, "next": next})      # the words the card draws: kept as written; where the card repairs them the reply says so
    needs_l = fc.call(_gates.gate_needs, needs, project, owner, default=[]) if (needs if isinstance(needs, list) else needs.strip()) and str(needs).strip().lower() not in h.ask_none else []
    if agent.strip() and agent.strip().lower() not in h.ask_none:    # the older form writes the session into needs
        if (got_agent := fc.call(_gates.gate_needs_session, agent, project, owner, "", owner, _gates.lazy_said(said, owner), "create")) is not None:      # `by` the creator: a live front agent of the project handing the item to a sibling on his words in `said` (as update does)
            needs_l = _canon_needs([*_needs_kinds({"needs": needs_l}), got_agent], _anc.names())
    obs = fc.call(_gates.gate_observers, observers, default=[]) if (observers if isinstance(observers, list) else observers.strip()) and str(observers).strip().lower() not in h.ask_none else []
    aft = fc.call(_gates.gate_after, after, default=[]) if (after if isinstance(after, list) else after.strip()) and str(after).strip().lower() not in h.ask_none else []
    own_step = _own_step(mover, needs_l, next, agent, ask, h.ask_none) if _writes.session_next() and not by else ""
    mover = own_step or mover
    owner = h.session_id(owner)                                 # a pane name becomes its transcript id when the heartbeat knows it
    n_said = fc.count
    said_l = fc.call(_gates.gate_said, said, owner, owner, default=[])                    # the trailers: his words checked against the transcript; a failed check refuses the create
    said_bad = fc.count > n_said                                # his words are not known: the cap on a wait, which they lift, is not judged beside it
    chk = fc.call(_checks.parse_check, check, default="") if check.strip() and check.strip().lower() not in h.ask_none else ""   # the done check: gated on its form; a create is never refused for a hand-off
    meta: dict[str, Any] = {"owner": owner, "project": project, **(extra or {})}     # extra = a script route's own marks (the terminal prompt's), written with the item
    if test is True:
        meta["test"] = True            # settable only here: an update keeps what the file holds (the key is not an update parameter)
    until_v = _model.clean(until)
    if until_v.lower() in h.ask_none:
        until_v = ""                   # a "none" on a create is nothing to clear
    alias_used = ["ask_by"] if _model.clean(ask_by) and _model.clean(ask_by).lower() not in h.ask_none else []
    alias_ends = h.wait_alias_gate(alias_used)
    by_day = _uw.slot_of(_model.clean(wait_kind).lower()) == "ask_by"      # a relay or event wait: its date is a day
    n_until = fc.count
    if until_v:
        if by_day:
            until_v = fc.call(_gates.ask_by_day, until_v, "until", default="")       # a relay or event wait's date is a day, judged as one: a time of day is dropped (the reply says so), a day that is not ahead is refused naming tomorrow
        if until_v:
            try:
                until_at = h.wake_at(h.parse_wake(until_v))
            except ToolError:
                fc.add(f"Refused: until is YYYY-MM-DD or YYYY-MM-DDTHH:MM ({_cfg.tz_abbr()}), a real date (got {until_v!r})")
                until_v = ""                # the date is not read: what reads it as stored is not judged
            else:
                if until_at <= _pages.zone_now():
                    fc.add(f"Refused: until must be in the future ({_cfg.tz_abbr()})")
                    until_v = ""
                elif not by_day:      # the cap judges a wait on a date as an update's wake is judged (a relay's or event's ask-by day is no wake)
                    fc.call_depending("the cap on how far out a wait may be", "it reads his words in said, which is refused above", said_bad,
                                      _gates.gate_cap, {}, said_l, "until", h.parse_wake(until_v), until_at.timestamp())
    elif alias_used:
        until_v = _model.clean(ask_by)          # ask_by is the old name of the date (an until beside it wins)
        if by_day:
            until_v = fc.call(_gates.ask_by_day, until_v, default="")
    if fc.count > n_until and not until_v:
        fc.mark(_faults.UNTIL)          # the date was refused and blanked above: a list's backstop day is that date, so the list is not judged on its absence
    n_args = fc.count
    model_set, _ = fc.call(_gates.gate_model_args, {"goal": goal, "mover": mover, "then": then, "wait_kind": wait_kind, "wait_anchor": wait_anchor, "wait_event": wait_event,
                                                 "until": until_v}, {}, default=({}, set()))   # a "none" on a create is nothing to clear
    args_bad = fc.count > n_args      # the model's arguments are refused (an until that is no date, a wait_kind that is none): the date is not read again for the waits list
    if args_bad and until_v:
        fc.mark(_faults.UNTIL)          # the date is kept but not trusted beside refused arguments: the list is not judged on its absence either
    list_plan = fc.call(_gates.gate_waits, waits, wait_mode, gid="", project=project, creating=True, stored={}, backstop=str(h.parse_wake(until_v)) if until_v and not args_bad else "",
                        others={"wait_kind": _model.clean(wait_kind), "wait_anchor": _model.clean(wait_anchor), "wait_event": _model.clean(wait_event), "ask_by": _model.clean(ask_by),
                                "after": after if isinstance(after, list) and after or isinstance(after, str) and after.strip().lower() not in ("", *h.ask_none) else ""},
                        anchor_gate=lambda tmp: h.anchor_wait_gate({}, tmp, "", creating=True), event_gate=lambda tmp: h.evwait_gate({}, tmp, creating=True))
    if list_plan is not None:           # a list is 2 to 8 lines (a clear of a list that is not there is None; one line on a create is refused by the gate)
        model_set["wait_kind"], model_set["wait_mode"] = "list", list_plan.mode
    if owner_name:
        meta["owner_name"] = owner_name
    contact_v = fc.call(_gates.gate_contact, contact, project, (owner,), default="") if contact.strip() else h.contact_default(owner, project)     # a named contact is checked against the project's front agents; else the creator when it is one, else the project's -main
    if contact_v:
        meta["contact"] = contact_v
    brief_txt, _ = fc.call(_gates.gate_brief_args, brief, False, default=("", False))             # the item's brief (brief_text.py): a decision's mover writes it, a create stores it as written
    happened_txt = fc.call(_gates.gate_happened_args, happened, default="")      # the create's timeline sentence (timeline.py)
    draft_txt, _ = fc.call(_gates.gate_draft_args, draft, False, default=("", False))             # the verbatim text the owner pastes elsewhere; a create has no state to guard it by (the guard runs when an update sets your-step)
    canvas_txt = fc.call(_canvas_arg.gate, canvas, default=None)      # the decision's canvas (canvas_field.py): the number of a canvas of this board, never a link in the ask
    links_txt = fc.call(_gates.gate_links_arg, links, default=None)                               # the reference links (ref_links.py), drawn beside the ask; never in the draft
    head_txt = fc.call(_gates.gate_draft_head_arg, draft_head, default=None)                      # the draft's header facts (draft_head.py), drawn above the box; never in the draft
    for why in _gates.draft_head_faults(head_txt, bool(draft_txt), links_txt or []):
        fc.add(why)
    for why in _gates.draft_link_faults(draft_txt, "", links_txt or []):      # a link line in the draft: the link goes in links (draft_links.py)
        fc.add(why)
    if anchors:
        fc.add("Refused: anchors belong to the project, not the item — create the item, then anchors(project=<its project>, add=[url…], items=[<its id>]) for a thread about this item, or without items for a project-wide one", text=True)
    owing = h.owing_note(owner) if not by else ""      # a script owes no page; a session's create is never refused or held for a page debt: the reply says it went through and the page is still owed
    if fc.state_bad:         # the checkpoint: a fault that leaves the stored state open ends the form's checks here; the ones below read the item as this create would store it
        fc.skip("the checks of the item as this create would store it (its mover, the wait's reason and end, the decision, the open step, the hand-off)", "they read what the faults above leave open")
        fc.raise_now()
    for k, v in (("needs", needs_l), ("ask", ask), ("priority", priority), ("due", due), ("options", opts), ("observers", obs), ("after", aft), ("said", said_l), ("check", chk)):
        if v:
            meta[k] = v
    if own_step:      # made by the server after the checks of a session's lines: its words are the subject, judged above
        next = f"{own_step}: {' '.join(_tl.bare(subject).split())}"      # one line: a second would be a step the checks never read
    n_next = fc.count
    if next:
        fc.call(h.next_put, meta, next, h.session_id(line_writer) if line_writer else owner, owner)     # the writer of a create's lines is its creator (a script's filing included: its label is no session), unless the caller names `line_writer`
    next_bad = fc.count > n_next          # the lines were not stored: the check that an open step is left is not judged on their absence
    # With no agent to hold it, an item that opens with a member's step is in their step, as update(step=) would leave it (a create takes no step parameter).
    if not next_bad and _cfg.get("board", "agents") is False and _writes.session_next() and not by and not needs_l and not ask and _members.is_member(_steps.opener(next)):
        meta["state"], meta["step"] = "your-step", _steps.strip_owner(next.strip().splitlines()[0])
    proof_note = fc.call(_proofs.step_proof_set, meta, _steps.view(meta, keeper=owner), step_proof, default="") if step_proof is not None else ""     # a step's proof: the event that finishes it
    fc.call(_gates.gate_step_gap, meta, _steps.view(meta, keeper=owner), [])
    dup_step_note = fc.call(_owner_steps.second_open_note, [], _steps.view(meta, keeper=owner), default="")      # two steps of his in one create: a note, never a refusal      # a step that delivers a pull request, followed by another session's step, needs its proof
    meta.update(model_set)
    if list_plan is not None:
        meta["waits"] = [dict(ln) for ln in list_plan.lines]
    wait_note = (_uw.alias_note(alias_used, model_set.get("until", ""), alias_ends) if alias_used else "")
    if list_plan is not None:
        wait_note += list_plan.note + "\n(wait list: " + _wl.summary(meta, _gh.shown) + ")"
    if _uw.needs_date(meta):                                     # a kind with no date is never refused: the item's own words, else a suggestion, else tomorrow
        fb_d, _fb_how, fb_note = h.fallback_wait_date(meta, next, description, due)
        meta["until"] = fb_d
        wait_note += fb_note
    if _wt.stored_until(meta) and not _uw.kind_of(meta) and _wt.after_of(meta):
        meta["wait_kind"] = "item"         # a date beside an after link is that wait's backstop (as ask_by was): the wait stays on the item
    evw_note = fc.call(h.evwait_gate, {}, meta, creating=True, default="")            # an event wait: its phrase in the canonical form, and refused when the event already happened
    then_note = h.then_stands({"status": "open", "metadata": meta}, meta)      # `then` stands only while the user moves the item: one stored beside an agent is dropped with a note
    then_note += h.owner_then_default(None, meta, "open", _session_label(owner) or owner, "then" in model_set, mover.strip())      # D9: an item created for his call has the agent doing the work as its then (a builder that files its own decision item is its own then), not the front agent that relayed it
    if draft_txt:
        meta["draft"] = draft_txt
    if links_txt:
        meta["links"] = links_txt
    if canvas_txt:
        meta["canvas"] = canvas_txt
    if head_txt:
        meta["draft_head"] = head_txt
    if brief_txt:
        meta["brief"] = brief_txt
    _timeline.add(meta, _shown_ids(happened_txt), _session_label(by or owner) or by or owner, time.time())
    fc.call(_gates.gate_metadata, meta, creating=True, sender=by or owner)
    lifted = "" if ask else h.lift_ask(meta, writer=owner, keeper=owner)   # a client without the ask parameter: the ask's form as next's first line
    if lifted and not _writes.question():                  # the ask taken from the first line of next is judged as an ask given as a parameter is (a script's question is not)
        fc.call(_dg._gate_ask_links, meta.get("ask"), meta)
    asked = lifted + ("" if ask_bad else h.ask_owed(meta))       # needs=decision without an ask: a nag line, or refused from [ask] refuse_after (an ask that was sent but is not in the form is that fault already)
    if ask_bad:           # the checks that read the ask's parts (one decision, an open question, the Recommend part, his own action) cannot be judged on an ask that is not in the form: the alternatives, the design link and the mockup read its words and still run
        fc.skip("the checks of the ask's parts (one decision, an open question, the Recommend part, his own action)", "they read the parts of the ask, which is not in the form (above)")
    else:
        fc.call_family(*_faults.DECISION, _dg._gate_one_decision, meta, description, bool(lifted))  # one decision per item, options in words: the ask is being written
    if opts_bad:          # the checks that read the options cannot be judged: the list they would read is refused above (the ones that read the ask and the text still run)
        fc.skip("the checks that the decision's wording fits its options (alternatives named, an open question, the Recommend part)", "they read the options, which are refused above")
    else:
        fc.call_family(*_faults.DECISION, _dg._gate_alternatives, meta, description)  # alternatives named, none listed
    if not _writes.question():    # a script's question is never lost on its wording: its Decide is the question as written, and the board may take no options
        if not opts_bad and not ask_bad:
            fc.call_family(*_faults.DECISION, _dg._gate_open_question, meta)         # an open question with no options: the page would draw Yes / No under it
            fc.call_family(*_faults.DECISION, _dg._gate_recommend_stance, meta)       # no options and a Recommend that is no yes or no: the same Yes / No under a question it cannot answer
        fc.call(_dg._gate_design_link, meta)                                      # a design, plan or proposal asked about is linked in the ask (its own fault; a script cannot add a link, so not on its question)
    fc.call(_dg._gate_mockup, meta, description)        # a mockup named or linked in the text rides on the ask too (its own fault, like the design link: no other fix of the wording changes it, so it is not held back by theirs)
    if not ask_bad:
        fc.call_family(*_faults.DECISION, _dg._gate_own_action, meta, create=True)   # his own action asked as a decision: it is a your-step
    fc.call(_gates.gate_brief_owed, {"status": "open", "metadata": meta}, happened=bool(str(happened or "").strip()))          # a decision put by a session carries its brief and a timeline sentence
    fc.call(_mgates.gate_members, meta)                                           # several members: a decision or a `you:` line names which member (no check with one)
    asked += _dg._options_note(meta) + _dg._actor_note(meta)
    desc_note = fc.call(_gates.gate_model, {"status": "open", "subject": subject, "description": description, "metadata": meta}, None, creating=True, date_given=bool(until_v), end_default=not until_v, said_in=said_l, default="")    # the write guards of the item model, every field judged on a create
    fc.call(h.anchor_wait_gate, {}, meta, creating=True)                  # an anchor wait: its anchor must be on the project's list already (after the model guards, whose refusals are more specific)
    if _writes.session_next() and not by and not next_bad and not fc.marked(_faults.NEXT) and (not _nl.split(meta.get("next")) or str(meta.get("next")).strip().lower() in _nl.NONE_WORDS) \
            and not _model.stood_his({"status": "open", "metadata": meta}, lambda i_: h.after_open(i_.get("metadata") or {})):      # N6: a session's create leaves the item with an open step (his server-made step, from needs=decision with an ask or a your-step, counts)
        fc.add(f"Refused: the new item has no open step in next: {_nr.NO_STEP_FIX_HELD if meta.get('hold') else _nr.NO_STEP_FIX}")
    if not _writes.terminal_row():      # the terminal prompt's row files "<owner>: open … and answer" and sets its state your-step in the next call (service/terminal_prompt.py `_terminal_state`; a create sets no step): its own script, not a session hiding a step
        fc.call(_gates.gate_owner_step, {"status": "open", "subject": subject, "description": description, "metadata": meta}, create=True)     # The owner's step under an agent's state is refused, as on an update
    if _writes.session_next() and not by and h.model_guards_on():
        fc.call_depending(*_faults.MOVER_FRONT_STEP, fc.marked(_faults.MOVER), _gates.gate_front_step, "", {"status": "open", "subject": subject, "metadata": meta}, [], _steps.view(meta, keeper=owner), owner)     # a step that opens with a front agent on an item another session moves: nothing could wake it for the step
    if not meta.get("mover") and not meta.get("then") and not _needs_sessions(meta) and meta.get("project"):      # admission: an item nothing names a mover for goes to the project's least-loaded builder, stored (service/admission.py)
        try:
            mod_ = _item_read._model_of({"status": "open", "metadata": meta})
            if mod_.state == _model.ALIVE and mod_.mover and _anc.same_session(mod_.mover, _telling.fallback_mover(str(meta.get("project") or ""))):      # the derived default would take it: not the owner's, not a wait's
                _admission.place_new(meta)
        except Exception as e:  # noqa: BLE001  — the derived default stands
            print(f"create: admission not asked: {e.__class__.__name__}: {e}", file=sys.stderr, flush=True)
    if meta.get("mover") or meta.get("then") or _needs_sessions(meta):     # step 2: a hand-off at creation to a session with no pane is refused: an item created with no mover is nobody's hand-off, the project's builder or -main agent takes it (D1)
        fc.call_depending(*_faults.MOVER_HANDOFF, fc.marked(_faults.MOVER), _gates.gate_handoff, "", None, {"status": "open", "subject": subject, "metadata": meta}, by or owner)
    fc.call(_gates.gate_door_item, {"status": "open", "metadata": meta})      # the board's `back` field: the front agent is no mover, then, needs, observer or step opener of the new item, by default or by name
    if not by:      # a wait on a member's own account is filed by that member or their agent (service/consent_ask.py; nothing while `[consent] enforce_from` is unset or the board has one member)
        from stackshot.service import consent_ask as _consent_ask      # at the call: that module reads the watchers, which read this one
        if line_ := _consent_ask.refusal({"status": "open", "created": time.time(), "metadata": meta}, None, owner):
            fc.add(line_)
    fc.raise_now()                         # every gate has run: what was found is refused together, nothing is stored
    if wait_reason.strip():
        _model.keep_wait_reason({"status": "open", "metadata": meta}, wait_reason, h.after_open)
    h.record_fixes(meta, fixes)             # what the server fixed in this create (server_fixes.py): the mark and a History line
    if list_note:
        _stall.note(meta, time.time(), list_note)
    if split_note:
        _stall.note(meta, time.time(), split_note)          # the server split long description bullets: a History line says the stored text is not as sent
    item = {
        "id": "",
        "subject": subject,
        "description": description,
        "status": "open",
        "metadata": meta,
    }
    if by:
        item["filed_by"] = by              # the script that filed it (the creator is the session that answers for it)
    local, local_held = "", False          # phase 2 prep: why the item got a local id (GitHub down, or the write budget spent), "" when it got its issue number
    if _gh.issue_ids():                    # the id is the issue's number, so the issue comes first (the one write that waits for GitHub)
        try:
            n = _gh.allocate(item, {owner: _session_label(owner)}, max_wait=_gh.CREATE_WAIT)     # a create never waits out the hour's write budget: over a few seconds it takes a temporary id
            gid = f"{_gh.letter()}{n}"
        except _gh.GitHubDown as e:
            if not _gh.enabled():          # no queue to carry the create later: the refusal of phase 1
                raise ToolError(f"Refused: {e if isinstance(e, _gh.GitHubBudget) else f'GitHub did not answer ({e})'} — with [github] issue_ids on a new item's id is its issue number, so a create "
                                "waits for GitHub; try again in a minute (an update or a close never waits: those are queued)")
            gid, local = _gh.allocate_local(), str(e)   # the outage fallback (GitHub down, or the hour's write budget spent): a temporary id, the create queued ahead of the other jobs, re-keyed when the issue is made
            local_held = isinstance(e, _gh.GitHubBudget)
        except _gh.GitHubError as e:
            raise ToolError(f"Refused: GitHub refused the issue for this item ({e})")
    else:
        gid = _next_id()
    item["id"] = gid[1:]
    item["updated"] = time.time()          # the item's own clock (the renderer used to trust the file's mtime, which a migration rewrites)
    item["state_updated"] = item["updated"]  # state clock: only a state change moves it (the page-owed badge reads it)
    item["created"] = item["updated"]        # when the item was made: it never moves (the consent step asks only for items made on or after `[consent] enforce_from`)
    item["confirmed"] = item["updated"]      # last confirmed true: a create, a state change or the confirm tool
    writer = by or owner
    _writes.save(gid, item, writer=writer)
    _gates.note_unverified_said("create", gid, said_l, owner)
    if request_id:
        _remember_request(request_id, gid)
    stew, role = _telling.pilot_charge(meta.get("project", ""), writer)
    if _writes.terminal_row():
        stew, role = "", ""                # a terminal-prompt row owes the page nothing: no one is charged, the router and the keeper are told nothing
    if stew and role == "name" and h.writer_owes() and not by:   # the writer owes it; the keeper only past the grace (a script owes none)
        told = _telling.writer_charge(meta.get("project", ""), gid, owner, stew, "created", loose=False)
    else:
        if by and stew and h.session_id(stew) == h.session_id(owner):
            stew = ""                  # a script's filing is never charged to the creator, even when it is also the keeper
        charged = stew if by else (stew or owner)
        if charged:
            h.owed_mark(meta.get("project", ""), charged, gid)  # a new item is a state change; in the pilot the page's keeper accounts for another session's (a script's filing: the keeper's alone)
        told = _telling.pilot_relay(meta.get("project", ""), gid, item, "created", writer, stew, role) if stew else ""
    if told_by_caller:      # the caller sends the mover its own message about this item (service/request_item.py): no notice besides it
        (getattr(_telling.HO_STATE, "fresh", None) or {}).pop(gid, None)
    else:
        told += _telling.tell_needed(gid, item, _needs_sessions(meta), writer)   # a session named in needs gets one notice
        told += _telling.handoff_notify(gid, item)     # step 2: the hand-off at creation is told, unless the notice above did
    h.publish()
    item["gid"] = gid
    pr_note = h.pr_anchor_note(gid, item, owner)      # a pull URL an open step or work line names that no anchor lists is added scoped to this item, and said: a note, never a refusal
    machine_note = h.machine_note(gid, item, owner)      # an open step names an offline machine and no machine anchor tells the mover when it is back: a note, never a refusal
    offer_note = _anchor_offers.item_line(gid, item)      # a relay wait or a source link in the description that no anchor watches: one line with the ready anchors call, never a refusal
    title_note = ""
    if goal_judged:      # a title that does not read as work: a note, never a refusal; the writes the goal gate judges
        try:
            title_note = _fg.subject_form_note(subject, subject_sent)
        except Exception as e:  # noqa: BLE001  — the item is filed; a note that fails is a stderr line, never a failed write
            print(f"create: {gid} title note not made: {e.__class__.__name__}: {e}", file=sys.stderr, flush=True)
    try:      # an item of a project marked with a language, with text in another: a note, never a refusal
        if goal_judged:
            title_note += _fg.language_note(_iproj.language_of(meta), {"subject": item.get("subject"), "description": item.get("description"), "next": meta.get("next")})
    except Exception as e:  # noqa: BLE001  — as above
        print(f"create: {gid} language note not made: {e.__class__.__name__}: {e}", file=sys.stderr, flush=True)
    if local:
        why_ = f"GitHub is taking no new write right now ({local[:120]})" if local_held else f"GitHub did not answer ({local[:120]})"
        told += (f"\n({why_}, so {_gh.shown(gid)} is a temporary id: the item takes its issue number when {'GitHub has room' if local_held else 'GitHub is back'}, "
                 f"{_gh.shown(gid)} stays as an alias for it, and {_session_label(owner) or 'its mover'} is told the new id)")
    return gid, (f"created {_gh.shown(gid)} — it is being published to the board ({_inst.BOARD_URL}) now.\n" + h.fmt(item) + h.said_note(said_l) + proof_note + asked + h.form_notes(description, next, meta=meta, gid=gid, cmd=True, ext="external" in _needs_kinds(meta)) + desc_note + evw_note + wait_note + machine_note + pr_note + offer_note + title_note
                 + _brief_text.hint(item) + (_brief_text.folded_note(brief_txt) if brief_txt else "") + _language_mix_note(item, goal_judged, gid) + dup_step_note + then_note + similar_note(gid, subject, str(meta.get("project") or ""), description) + told + owing + h.nag("" if by else owner) + _ask_page_note.note(gid, item) + _canvas_words_note.note(gid, item) + _elsewhere_address_note.note(gid, item) + _page_marks_note.for_item(gid, item) + _size_notice.note(gid, item, owner))

