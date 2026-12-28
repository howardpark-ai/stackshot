"""The item state helpers the two renderers share: the fields an item stores (needs, after, holds, wakes, recycle, the ask, outcome, freshness), and the ids and project keys a row writes.
web/render.py (board.md and the brief) and ui/render_state.py (the pages) both import these names back. A helper whose two forms differ, or that calls one that does (id_href, item_href), stays in each of them."""
import datetime, os
from stackshot.anchors import anchor_scope as _ascope   # which anchors count for an item, from every project's page (anchor_scope.py)
from stackshot.core import config as _cfg  # stackshot.toml: paths, fleet, scopes, the Machines panel, branding
from stackshot.core import machine_names as _mn
from stackshot.fleet import sessions_registry as _sr   # the permanent session id: a stored id is shown as the session's name now, and two forms of one session read as one
from stackshot.github import ghsync as _gh   # how an id is written for a person (board-tmp-<machine>#3) and its page address (/items/<n>)
from stackshot.model import item_project as _iproj   # an item's project by its permanent id: the page key read through the id (item_project.py)
from stackshot.model import option_labels as _ol   # the letter an option's label repeats from its badge, dropped on read (option_labels.py)
from stackshot.model import states as _states   # an open item's stored state, or the one derived from its fields (states.py)
from stackshot.model.ask_shape import options_of
from stackshot.model.item import is_completed, is_open, meta_of
from stackshot.model.schema import NEEDS_KINDS
from stackshot.core.text import one_line
from stackshot.waits import waiting as _wt   # what an item waits on and whose move it is (waiting.py)


def receiver_type(st, k):
    """How an anchor-hub receiver hears about changes: push (the vendor calls in) or poll (anchor-hub asks). Shared by the
    board and the server's live receivers.json."""
    pu = st.get("push") or {}
    if k == "slack": return "push" if (st.get("slack") or {}).get("connected") else "down"
    if k == "google":
        ms = [str(v.get("mode", "")) for src in ("drive", "gmail") for v in (pu.get(src) or {}).values() if isinstance(v, dict)]
        return "push" if ms and all(m == "push" for m in ms) else ("push + poll" if any(m == "push" for m in ms) else "poll")
    m = str((pu.get(k) or {}).get("mode") or "")
    return m.split(" (")[0] if m else "poll"
def num(r):
    try: return int(r["id"])
    except Exception: return 0
def due_of(r):
    try: return datetime.date.fromisoformat(str(r["metadata"].get("due","")).strip()[:10])
    except Exception: return None
def sort_key(r):  # due date first (dated before undated), then machine, then id — not priority
    d = due_of(r); return (0 if d else 1, d or datetime.date.max, r["L"], num(r))
def needs_of(r):
    """An item's needs as the list it is since an earlier change (decision, external and session names); a stored word (the form before) reads
    as a one-entry list. The one place here that knows the field's two shapes."""
    v = meta_of(r).get("needs")
    if isinstance(v, list): return [str(x).strip() for x in v if str(x).strip()]
    v = str(v or "").strip()
    return [v] if v else []
def needs_sessions(r): return [x for x in needs_of(r) if x.lower() not in NEEDS_KINDS]
def needs_kind(r):
    """The lane: "call" when needs holds decision, else "relay" when it holds external (or, in the old one-word form, any other
    word), else "" (on agent: the owner's move, or a session's named in needs). the first of decision, external, a session."""
    ns = [x.lower() for x in needs_of(r)]
    if not ns: return ""
    if "decision" in ns: return "call"
    if "external" in ns or isinstance(meta_of(r).get("needs"), str): return "relay"
    return ""
def shown_ref(x):
    """A stored session reference (a permanent id, an old name, a transcript id) as the page names it: the registry's current name, else as stored."""
    x = str(x or ""); return (_sr.display_name(x) or x) if x else x
def same_ref(a, b):
    """Do two stored session references name one session? Compared as permanent ids when both resolve, else as stored."""
    a, b = str(a or ""), str(b or ""); t = _sr.same(a, b)
    return t if t is not None else a == b
def after_of(r):
    """The items an item waits on (metadata.after): ids, in the stored order."""
    v = meta_of(r).get("after")
    return [str(x).strip() for x in v if str(x).strip()] if isinstance(v, list) else []
def state_words(r):
    """"state: doing" for an open item that stores a state; "" for a closed one and for one that stores none (states.py)."""
    return _states.words(r, after_open)
def observers_of(r):
    v = meta_of(r).get("observers")
    return [str(x).strip() for x in v if str(x).strip()] if isinstance(v, list) else []
def after_open(r):
    """The items in `after` still open, as the Board sets them on each row (`_after`); [] for a version without it."""
    return list(r.get("_after") or [])
def is_parked(r):
    """Out of the queue: on hold, or waiting on an open item (after). Drawn under on agent, after the active ones."""
    return is_held(r) or bool(after_open(r))
def is_verifying(r):
    """In the verifying state (stored: states.py never derives it). The board's totals count these apart from open, so "open" is the work still to do."""
    return _states.of(r, after_open)[0] == "verifying"
def anchor(r): return f"task-{r['L']}-{r['id']}"
def is_held(r):
    """On hold: parked, out of the queue; drawn as a kind of on agent, never your call or on others. A
    property of an open item (its lane stays 'on agent' and a secondary property renders it as 'parked'):
    status open with a truthy metadata.hold; optional metadata.wake
    YYYY-MM-DD or YYYY-MM-DDTHH:MM in the instance timezone, at which the server itself releases the item (drops hold and wake) and it returns to
    the lane its needs give it, so the board only shows it; needs and due stay on the item meanwhile. A row with the retired
    status "on_hold" (a stale file, an old version in the store's git) reads as held. The one place here that knows the field.
    An item whose needs hold decision is never shown on hold, whatever
    its stored flag says; it is in the owner's queue (the server's _is_held, the same rule; its update drops such a flag). A
    wake an item still carries with no hold and no until (a hand-off's backstop, or one stored before until) is no wait and leaves it in its lane."""
    st = str(r.get("status") or "")
    return (st == "on_hold" and needs_kind(r) != "call") or _wt.is_parked(r)        # the retired status on_hold here; the hold flag and a wait on a date alone (an until with no kind, or the kind time) are waiting.is_parked, the one definition
def _when_of(v):
    v = str(v or "").strip().replace(" ", "T")
    try:
        if "T" in v: return datetime.datetime.fromisoformat(v[:16]).replace(tzinfo=_cfg.tz())
        return datetime.date.fromisoformat(v[:10])
    except Exception: return None
def wake_of(r):
    """An item's wake (on hold: when it is released; not on hold: a hand-off's backstop): a date ("YYYY-MM-DD", start of that day), a datetime in the instance timezone ("YYYY-MM-DDTHH:MM", the owner
    "until friday evening"), or None. Board.when() draws either: "Fri Mar 6th" or "Fri Mar 6th 12:00"."""
    md = meta_of(r)
    return _when_of(str(md.get("until") or "").strip() or str(md.get("wake", "")).strip())      # a stored `until` first, else the wake
def wait_date_of(r):
    """The date an item's wait ends on as History compares it between two versions: its wake as above, else the date the old fields give for its kind (a relay's ask_by), so that rewriting a stored wait as
    `until` (the data migration) reads as no change of date."""
    md = meta_of(r)
    if not _wt.stored_until(md) and str(md.get("ask_by") or "").strip():
        return _when_of(_wt.until_of(md)) or wake_of(r)        # old fields with both dates: the one date they give for the kind, as the rewrite stores it
    return wake_of(r) or _when_of(_wt.until_of(md))
def wake_key(r):
    """A wake as a datetime in the instance timezone for sorting (a date is its midnight; no wake sorts last)."""
    w = wake_of(r)
    if w is None: return datetime.datetime.max.replace(tzinfo=_cfg.tz())
    return w if isinstance(w, datetime.datetime) else datetime.datetime.combine(w, datetime.time(), _cfg.tz())
HOLD_WHY = {"after": "an open after item", "recycle": "a pane recycle", "external": "an outside party (needs external)", "anchor": "an anchor scoped to it"}
clean_anchor_entries = _ascope.clean_entries      # one page's anchors from the anchors file's list as clean dicts (anchor_scope.py): the one reader of a page's list, Board.anchor_entries
def hold_whys(r, item_anchors, after_words=""):
    """What holds a held item, as the words HOLD_WHY and `after_words` give ([] = nothing holds it now): an open after item, a pane recycle, needs external, an anchor scoped to it
    (`item_anchors`: the anchors that count for the item, from every project's page: anchor_scope.anchor_scope, or Board.scoped_urls(gid)). The one definition: Board.new_hold_words
    (the briefings' "nothing holds it now") and tools/board_report.py (the audit's arbitrary-hold check) read it."""
    why = []
    if after_open(r): why.append(after_words or "after " + ", ".join(after_open(r)))
    if waits_recycle(r): why.append(HOLD_WHY["recycle"])
    if "external" in [x.lower() for x in needs_of(r)]: why.append(HOLD_WHY["external"])
    if item_anchors: why.append(HOLD_WHY["anchor"])
    return why
HOLD_AT_MAX = 4102444800                          # 2100-01-01: a hold's time beyond it is a malformed value, not a moment
def hold_set_of(r):
    """Who set a hold and when (metadata.hold_set {at: epoch, by: a session's name}, written by the server when a hold is set); {} for a hold stored before the record."""
    v = meta_of(r).get("hold_set")
    return v if isinstance(v, dict) else {}
def hold_at(r):
    """When a hold was set, epoch seconds; 0.0 when there is no record or its value is malformed (never an error)."""
    try:
        v = float(hold_set_of(r).get("at") or 0)
    except (TypeError, ValueError, OverflowError):
        return 0.0
    return v if 0 < v < HOLD_AT_MAX else 0.0       # a milliseconds epoch, 1e300, nan or inf is no record: fromtimestamp would raise on it
def hold_by(r):
    """Who set a hold, as one clean line for board.md, the brief and get: whitespace and newlines collapsed, at most 80 characters;
    "" when there is no record."""
    v = hold_set_of(r).get("by")
    return one_line(v)[:80] if isinstance(v, str) else ""
def new_holds(rows, now, hours=24):
    """The items on hold whose hold was set in the last `hours` hours (`now` a datetime), newest first, for the briefings: the
    board.md head, the brief shown at the start of a session and the `brief` tool's head. A hold with no record (set before it) never counts as new."""
    cut = now.timestamp() - hours * 3600
    out = [r for r in rows if is_open(r) and is_held(r) and hold_at(r) >= cut > 0]
    return sorted(out, key=lambda r: -hold_at(r))
def provision_lag(now) -> list[tuple[str, bool]]:
    """The boxes whose stackshot puller reports a VERSION behind this checkout's, as (hostname, online), sorted (the owner,
    shown at once, the way the recycle line is; the fleet tool's watchdog provisions them within a tick, so the line
    clears on its own unless a box is off). [] when the server's client state cannot be read (a fixture, another box)."""
    try:
        from stackshot.fleet import clients as _cl
        st = _cl.load(); ts = now.timestamp()
        on = {_mn.current_name(str(m.get("fleet") or k)): _cl.online(m, ts) for k, m in st["machines"].items()}
        return [(h, on.get(h, False)) for h, _, _ in _cl.puller_lag(st)]
    except Exception:
        return []
def waits_recycle(r):
    """The item waits for the panes to be recycled: a truthy metadata.recycle, which the
    server's update tool sets. Set = true, 1, or the strings "true" / "yes" / "1" (any case); anything else (false, 0, "",
    "no", absent) is not. The one place here that knows the field."""
    v = meta_of(r).get("recycle")
    if isinstance(v, bool): return v
    if isinstance(v, (int, float)): return v == 1
    return isinstance(v, str) and v.strip().lower() in ("true", "yes", "1")
def held_only_for_recycle(r, open_after):
    """On hold, and the pane recycle is all the hold waits for: an open item with metadata.hold, no wake and no open
    after (`open_after`: the ids in its `after` still open, as the caller knows them; the server reads the files, the Board its
    rows). An anchor-scoped hold always carries a backstop wake (the rule in the server's update), so the wake test covers
    it. The one definition: the server's _recycled releases such a hold with the recycle, and recycle_due() counts the item."""
    m = meta_of(r)
    return is_open(r) and bool(m.get("hold")) and not _wt.wake_value(m) and not open_after
def answers_of(r):
    """The owner's answers from the board as stored (metadata.answers), oldest first; [] when none or misshaped."""
    v = meta_of(r).get("answers")
    return [a for a in v if isinstance(a, dict)] if isinstance(v, list) else []
YESNO_OPTIONS = ({"label": "Yes", "line": "Answer yes.", "recommended": True}, {"label": "No", "line": "Answer no.", "recommended": False})
def yesno_options(r):
    """(the owner): an open decision whose owner stored no options gets two choices of its own, Yes (recommended, first) and No, as
    choices with the box beside them. [] for any other item: one with stored options shows only those (never Yes/No, Approve or
    Decline added to them; nor to a hand-edited list that broke the shape), and so does one that asks no decision or is closed. The server takes the same two labels on the same test
    (`_answer` of service/answer.py), so an answer to an ask that has since gained options, or left the decision, reads as stale."""
    if is_completed(r) or "decision" not in [x.lower() for x in needs_of(r)] or meta_of(r).get("options"): return []
    return [dict(o) for o in YESNO_OPTIONS]
def option_lines(r):
    """The options as plain lines, "label (recommended): line", for a tool reply or a tooltip."""
    return [f'{_ol.listed(o["label"], i)}{" (recommended)" if o["recommended"] else ""}: {o["line"]}' for i, o in enumerate(options_of(r))]
def confirmed_at(r, path=None):
    """When an item was last confirmed true (epoch seconds): its top-level `confirmed` (set on create, on every state
    change and by the confirm tool); an item without one reads as confirmed at its state_updated, else updated, else the
    file's mtime (`path`, or the row's _path), else 0. The one place that knows the fallbacks: the server and the renderer both use it."""
    for k in ("confirmed", "state_updated", "updated"):
        try:
            v = float(r.get(k) or 0)
            if v > 0: return v
        except (TypeError, ValueError): pass
    try: return os.path.getmtime(path or r["_path"])
    except Exception: return 0.0
_FRESH_KEY = {"call": "call_days", "": "agent_days", "relay": "external_days"}
def freshness(r, now):
    """("fresh" | "stale" | "held", age in seconds) of an item; computed only, never sent. age = now − confirmed_at(r)
    (the wake pass moves state_updated but never `confirmed`, so a woken item reads stale until its owner refreshes it). An
    item on hold, or after an open item, is "held", never stale: it is held
    until its own wake or its blocker's close (waiting.py); a completed one is never stale. Otherwise stale once
    the age reaches its lane's limit ([freshness] call_days for your call, agent_days for on agent, external_days for on others;
    config.freshness_days). now = an aware datetime or epoch seconds."""
    t = now.timestamp() if isinstance(now, datetime.datetime) else float(now)
    age = max(0.0, t - confirmed_at(r))
    if is_parked(r):     # held until its own wake or its blocker's close: no stale mark
        return "held", age
    if is_completed(r): return "fresh", age
    days = _cfg.freshness_days()[_FRESH_KEY[needs_kind({"metadata": meta_of(r)})]]
    return ("stale" if age >= days * 86400 else "fresh"), age
def ask_of(r):
    """An item's ask line as stored (metadata.ask, stripped), "" when it has none."""
    return str(meta_of(r).get("ask") or "").strip()
def _vtime(v):
    """A stored version's own time: the later of its `updated` and `confirmed` clocks, 0.0 when it has neither."""
    out = 0.0
    for k in ("updated", "confirmed"):
        try: out = max(out, float(v.get(k) or 0))
        except (TypeError, ValueError): pass
    return out
def shown_full(g): return _gh.shown(g)                             # an id as a session reads it: board#N, board-tmp-<machine>#3, an older letter-and-number id as it is
def shown(g):                                                      # an id on the board itself: #7 ("board" crowds the UI), the rest as shown_full
    t = shown_full(g); return t[len("board"):] if t.startswith("board#") else t
def rid_full(r): return shown_full(r["gid"])                       # board.md and the brief, which sessions read and quote: board#N
def _page_key(v):
    v = str(v or "").strip().strip("/")
    if not v: return ""
    if v.endswith(".md"): v = v[:-3]
    return v if "/" in v else _cfg.page_dirs()[0] + "/" + v   # items store the full page key; a bare value is legacy and means <first [pages] dir>/<slug>
def proj_key(r):
    """The PAGE the item is filed on (its plain detail link): the key every reader that needs the page reads (the board row, the keeper, the anchors, the project page's items and sub-page badge)."""
    return _page_key(_iproj.key_of(r["metadata"]))
def proj_top(r):
    """The item's PROJECT: the page key of the top-level project that owns the page it is filed on (item_project.project_of). What a reader that shows the item's project writes; proj_key is the page."""
    return _page_key(_iproj.project_of(r["metadata"]))
NO_OUTCOME = "closed (no outcome recorded)"      # what an item the migration back-filled as `unrecorded` is called wherever the outcome is shown
def outcome_word(oc):
    """An outcome as a person reads it: `unrecorded` (closed before the item model with no outcome in its record, written by the migration only) is "closed (no outcome recorded)"."""
    return NO_OUTCOME if oc == "unrecorded" else oc
def outcome_of(r):
    """How a completed item ended: (outcome, reason, superseded_by), or ("", "", "") for an open item or one closed before
    the close carried them (no backfill)."""
    if not is_completed(r): return "", "", ""
    m = meta_of(r)
    return str(m.get("outcome") or ""), str(m.get("reason") or ""), str(m.get("superseded_by") or "")
