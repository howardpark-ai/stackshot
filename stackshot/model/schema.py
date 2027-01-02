"""schema.py — the fields of a stored item, each declared once: its type, its generation and what it means.

An item is one JSON file. `Item` is its top level and `Metadata` is its `metadata`; every key of either is optional, and a key that is absent stays absent (nothing here
fills a default or rewrites a stored value). The declarations are `Annotated[type, Generation, description]`, read back by `fields()`, by tools/item_fields.py (the table in
docs/item-model.md) and by tests/item_schema_scenario.py, which fails on a metadata key that model/ or service/ reads or writes and that is not declared here.

The types say what the server writes. A file can hold anything, so readers go on checking a value before they trust it. Standard library only: every layer may import this."""
from __future__ import annotations

from enum import StrEnum
from typing import Annotated, Any, NamedTuple, TypedDict, get_args, get_type_hints

OPEN, COMPLETED = "open", "completed"           # the two statuses an item stores (the retired "on_hold" is neither)
NEEDS_KINDS = ("decision", "external")          # the words of `needs` that name a kind of need; every other entry names a session


class Generation(StrEnum):
    CURRENT = "current"       # written and read today
    LEGACY = "legacy"         # an older form: items still store it and the readers take it; no new write should lean on it
    RETIRED = "retired"       # dropped: a write removes a stored one, or a one-time pass does; nothing decides anything by it


_C, _L, _R = Generation.CURRENT, Generation.LEGACY, Generation.RETIRED

Dict = dict[str, Any]
Rows = list[Dict]


class Metadata(TypedDict, total=False):
    """`item["metadata"]`."""
    # what the item is
    project: Annotated[str, _C, "the item's project page key"]
    project_id: Annotated[str, _C, "the project's permanent id, beside its page key"]
    goal: Annotated[str, _C, "the end state in one sentence"]
    brief: Annotated[str, _C, "what a session needs to read before it takes the item"]
    priority: Annotated[str, _C, "how much it matters"]
    due: Annotated[str, _C, "YYYY-MM-DD, from a real deadline"]
    test: Annotated[bool, _C, "a test item: set at create only, kept out of counts"]
    refiled: Annotated[Dict, _C, "the record of the last move to another project"]
    moved_from: Annotated[str | Dict, _C, "on a copy made by a move to another board: where it came from"]
    moved_to: Annotated[Dict, _C, "on the closed pointer a move left behind: where the work lives now"]
    superseded_by: Annotated[str, _C, "the item that replaced this one"]
    request: Annotated[Dict, _C, "the request from another session or board that filed the item"]
    caller_key: Annotated[str, _C, "the fingerprint of the key the item asks about"]
    # who
    owner: Annotated[str, _C, "the session that keeps the item"]
    owner_name: Annotated[str, _C, "that session's readable name"]
    owner_step: Annotated[str, _C, "the person's own step, in the words the server made"]
    owner_step_own: Annotated[str, _C, "the words of owner_step when its line stands for a line the session that asked for it dropped in the same call"]
    mover: Annotated[str, _C, "who moves an alive item now; on a waiting item, who picks it up"]
    then: Annotated[str, _C, "who takes it after the person's answer or step"]
    observers: Annotated[list[str], _C, "sessions told about the item that do not move it"]
    needs: Annotated[list[str] | str, _C, "the kinds in NEEDS_KINDS and the sessions that owe something; an old item stores one word"]
    tell_him: Annotated[Dict, _C, "a front agent's ask to the person, with his words that allow it"]
    contact: Annotated[Dict | str, _C, "the outside party the item waits on"]
    agent: Annotated[str, _R, "the linked agent of an old item: read into needs and dropped"]
    party: Annotated[str, _R, "who an old wait was on: nothing reads it, see wait_event"]
    # the person's question and answer
    ask: Annotated[str, _C, "the question the person is asked, one line"]
    options: Annotated[list[Any], _C, "the answers offered with the ask"]
    links: Annotated[list[Any], _C, "reference links that stand beside the ask"]
    asked_at: Annotated[float | list[float], _C, "when the ask was put (epoch)"]
    decided_at: Annotated[float, _C, "when he answered (epoch)"]
    answers: Annotated[Rows, _C, "the records of his answers and comments"]
    said: Annotated[Rows, _C, "his words a write cites, checked against the message"]
    cap_ok: Annotated[Dict, _C, "his words that lift a cap on the item"]
    ask_rec: Annotated[Dict, _C, "the recommendation of the standing ask"]
    owner_ok: Annotated[Dict, _C, "a member's change held until the card's OK or Reject"]
    ask_left: Annotated[Dict, _C, "what the last ask left when it came off"]
    ask_withdrawn: Annotated[Dict, _C, "a question a VM-held key took down that nobody outside the VM has acted on"]
    draft: Annotated[str | Dict, _C, "a text for him to read, edit or post"]
    draft_head: Annotated[Dict, _C, "the heading of the draft"]
    draft_closed: Annotated[Any, _C, "the record of a draft whose step closed"]
    draft_retired: Annotated[Any, _C, "the record of a draft that no step serves any more"]
    draft_answered: Annotated[Any, _C, "the record of a draft his answer settled"]
    canvas: Annotated[Dict, _C, "the decision canvas page of the ask"]
    canvas_past: Annotated[bool, _C, "the question the canvas was written for is gone"]
    canvas_past_of: Annotated[Any, _C, "that question, so putting it back restores the canvas"]
    canvas_set: Annotated[Any, _C, "held for one save to carry the canvas just written, never stored"]
    canvas_rev: Annotated[str, _C, "the last change a VM-held key made to a canvas the item shows, part of the ask's reference"]
    consent: Annotated[Dict, _C, "a consent the item asks for"]
    consent_step: Annotated[str, _C, "the checklist line a consent made, while it is open"]
    consent_twin: Annotated[str, _C, "links a consent item to its twin"]
    consent_twin_anchor: Annotated[str, _C, "whether the twin added the anchor or the project had it"]
    # the checklist and its work
    next: Annotated[str, _C, "the checklist, one step per line, each opening with who takes it"]
    next_by: Annotated[list[Any], _C, "which writer wrote each line of next"]
    next_stale: Annotated[Dict, _C, "a change that may have left next out of date"]
    steps: Annotated[Rows, _C, "the record of each step: open, done or dropped"]
    step: Annotated[str, _C, "the person's step as a write passed it"]
    step_lines: Annotated[list[str], _C, "the lines a long step was split into"]
    step_proof: Annotated[Dict, _C, "what would prove a step done"]
    noted_step: Annotated[Dict, _C, "the step last noted on a parked item"]
    work: Annotated[Rows, _C, "work lines of the sessions on the item"]
    timeline: Annotated[Rows, _C, "the item's own log of events"]
    model_flags: Annotated[Any, _R, "a stored copy of words now read from next itself"]
    # the wait
    wait_kind: Annotated[str, _C, "time, anchor, item, relay, event or list"]
    wait_anchor: Annotated[str, _C, "the anchor an anchor wait watches"]
    wait_event: Annotated[str, _C, "the event or party waited for"]
    until: Annotated[str, _C, "the one date a wait ends on"]
    until_server: Annotated[str, _C, "the date the server set when the write gave none"]
    after: Annotated[list[str], _C, "items that must close first"]
    waits: Annotated[Rows, _C, "the lines of a list wait"]
    wait_mode: Annotated[str, _C, "all or any, of a list wait"]
    wait_basis: Annotated[Dict, _C, "why the date is what it is"]
    wait_reason: Annotated[Dict, _C, "a wait given only in words"]
    wait_failed: Annotated[Dict, _C, "a check or wait that failed, until it is waited on again"]
    check: Annotated[str, _C, "the check that closes the item when it passes"]
    delivered: Annotated[Dict, _C, "the close held until a delivered check passes"]
    watch: Annotated[Dict, _C, "the watchers' record of the wait"]
    watch_reason: Annotated[str, _C, "why a watched item may stay as it is"]
    woke: Annotated[Dict, _C, "what ended the last wait"]
    wake: Annotated[str, _L, "the older date of a time wait and backstop of others: read after until"]
    ask_by: Annotated[str, _L, "the older day a relay wait turns into a question: read after until"]
    hold: Annotated[bool, _L, "the older parked flag: stays stored only with no date"]
    hold_set: Annotated[Dict, _L, "who set the hold and when"]
    idle: Annotated[Dict, _R, "an idle mark: writes drop it"]
    waiting: Annotated[Dict, _R, "an earlier record of a wait: writes drop it"]
    chases: Annotated[Any, _R, "an earlier count of chases: writes drop it"]
    # alive or waiting, and the old states
    phase: Annotated[str, _C, "alive or waiting, stamped on every save of an open item"]
    waits_on: Annotated[str, _C, "the kind of wait the board shows, stamped beside phase"]
    state: Annotated[str, _L, "an old stored state word; a step stores your-step and supplies stores blocked"]
    chase: Annotated[str, _R, "the old day to chase: nothing reads it, see ask_by"]
    end: Annotated[str, _R, "the old end day of a verifying item: no date of a wait"]
    proof: Annotated[str, _R, "what an old verifying item waited to see: see wait_basis"]
    supplies: Annotated[str, _C, "what the person has to hand over"]
    expected_by: Annotated[str, _R, "an old expected time: nothing decides by it"]
    expected_reason: Annotated[str, _R, "the words beside expected_by"]
    anchors: Annotated[list[Any], _R, "anchors kept on the item before they moved to the project"]
    rank: Annotated[Any, _R, "the old per-builder work order: a pass removes it"]
    # the close
    outcome: Annotated[str, _C, "how it closed"]
    reason: Annotated[str, _C, "why it closed so"]
    outcome_text: Annotated[str, _C, "the end state in words"]
    outcome_server: Annotated[list[str], _C, "which of outcome, reason and outcome_text the server filled"]
    closed_by_ok_at: Annotated[str | float, _C, "a job alert: the success that settles it"]
    # progress seen from outside
    last_activity: Annotated[Dict, _C, "the newest real activity and its kind"]
    last_progress: Annotated[Dict, _C, "the newest real progress"]
    last_pr_event: Annotated[Dict, _C, "the newest event on a tied pull request"]
    merged_seen: Annotated[list[str], _C, "tied pull requests seen merged"]
    merged_at: Annotated[Dict, _C, "when each of them merged"]
    live_seen: Annotated[list[str], _C, "tied pull requests seen live"]
    live_at: Annotated[Dict, _C, "when each live line was written"]
    released_told: Annotated[list[str], _C, "what the mover was told is live or merged"]
    queue_seen: Annotated[Dict, _C, "the newest merge queue line written per pull request"]
    settled_prs: Annotated[list[str], _C, "pull requests whose event ticked a step or closed the item"]
    # what the server keeps to do its work
    repark: Annotated[int | Dict, _C, "re-parks in a row with nothing else changed"]
    clock_struct: Annotated[list[str], _C, "the last shapes of the wait, to see a flip back"]
    clock_struct_n: Annotated[int, _C, "clock pushes let through on a new shape alone"]
    undelivered: Annotated[Rows, _C, "notices that reached nobody"]
    recycle: Annotated[bool, _C, "a session recycle is asked for"]
    recycle_at: Annotated[float, _C, "when it was asked"]
    handoff: Annotated[Dict, _C, "a handoff to another session"]
    handoff_history: Annotated[Rows, _C, "earlier handoffs"]
    handover: Annotated[Dict, _C, "a handover of steps"]
    hand_idle: Annotated[Dict, _C, "the audit's record of work handed to an idle session"]
    balance: Annotated[Dict, _C, "the audit's record of balancing work between sessions"]
    busy_tell: Annotated[Dict, _C, "the audit's record of telling a busy session"]
    stale_wake: Annotated[Dict, _C, "the audit's record of a stale wake"]
    hourly_audit: Annotated[Dict, _C, "the hourly audit's log on the item"]
    folded_tell: Annotated[Dict, _C, "findings folded into one notice"]
    front_quiet: Annotated[Dict, _C, "the log of front-agent quiet times"]
    stall: Annotated[Dict, _C, "the stall ladder's log"]
    health: Annotated[Dict, _C, "what the board health check remembers about the item"]
    stuck_since: Annotated[str | float, _C, "since when the item has been stuck"]
    stuck_moved: Annotated[Any, _C, "when the audit moved a stuck item on"]
    stuck_landed: Annotated[Any, _C, "when that move landed"]
    fix_declined: Annotated[Any, _C, "a server fix a later write undid"]
    server_fixed: Annotated[Any, _C, "what the server fixed in a write"]
    after_sha256: Annotated[str, _C, "a project restore: the hash of the record it wrote"]
    terminal_prompt: Annotated[str, _C, "marks the row made for a terminal prompt"]
    # items a script's route files
    job_alert: Annotated[str, _C, "a failing job: its mark"]
    job_alert_unit: Annotated[str, _C, "the job's unit"]
    job_alert_host: Annotated[str, _C, "the job's host"]
    job_alert_count: Annotated[int, _C, "failures counted"]
    job_alert_runs: Annotated[list[str], _C, "when the failures were"]
    job_alert_note: Annotated[str, _C, "a note shown with the alert"]
    job_alert_recovered: Annotated[bool, _C, "the job succeeded since"]
    job_alert_fallback: Annotated[bool, _C, "filed with the fallback keeper"]
    job_gap: Annotated[str, _C, "a job that should run and does not: its mark"]
    job_gap_held: Annotated[bool, _C, "the fix step is held back"]
    job_gap_fallback: Annotated[bool, _C, "filed with the fallback keeper"]
    item_open: Annotated[str, _C, "an item a script opens once per mark"]
    item_open_fallback: Annotated[bool, _C, "filed with the fallback keeper"]
    item_sync: Annotated[str, _C, "an item a script keeps in step with its source: its mark"]
    item_sync_step: Annotated[str, _C, "the open step the route added"]
    item_sync_lead: Annotated[str, _C, "the step written on an item filed for the lead"]
    item_sync_sent: Annotated[str, _C, "the step the route last sent"]
    item_sync_answered: Annotated[bool, _C, "he answered the route's step"]


class Item(TypedDict, total=False):
    """A stored item: the top level of its file."""
    id: Annotated[str, _C, "the number in the file's name, without the letter"]
    subject: Annotated[str, _C, "the finished outcome"]
    description: Annotated[str, _C, "the background, as bullets"]
    status: Annotated[str, _C, "OPEN or COMPLETED"]
    metadata: Annotated[Metadata, _C, "every other field"]
    created: Annotated[float, _C, "when it was made"]
    updated: Annotated[float, _C, "the last save that changed it"]
    state_updated: Annotated[float, _C, "the last change of state"]
    confirmed: Annotated[float, _C, "when it was last confirmed true"]
    activity: Annotated[float, _C, "when something real last happened on the work"]
    filed_by: Annotated[str, _C, "the script that filed it"]
    written_by: Annotated[str, _C, "who wrote this revision"]
    written_by_id: Annotated[str, _C, "that writer's permanent id"]
    written_by_verified: Annotated[str, _C, "the agent the call's key proves"]
    written_by_outside: Annotated[str, _C, "the outside agent the write came through"]
    written_by_for: Annotated[str, _C, "the member that outside agent acts for"]
    written_at: Annotated[float, _C, "when the writer stamp was written"]
    mover_wrote_at: Annotated[float, _C, "when the mover last wrote"]
    gid: Annotated[str, _C, "the store id, set in memory only"]


class Field(NamedTuple):
    name: str
    type: str
    generation: Generation
    about: str


def type_name(t: Any) -> str:
    args = get_args(t)
    if not args:
        return "Any" if t is Any else "Metadata" if t is Metadata else t.__name__
    origin = getattr(t, "__origin__", None)
    if origin is list:
        return f"list[{type_name(args[0])}]"
    if origin is dict:
        return "dict"
    return " | ".join(type_name(a) for a in args)


def fields(cls: type) -> list[Field]:
    """The fields of `Item` or `Metadata`, in the order they are declared."""
    out = []
    for name, hint in get_type_hints(cls, include_extras=True).items():
        t, generation, about = get_args(hint)
        out.append(Field(name, type_name(t), generation, about))
    return out
