"""The item and row state helpers of ui/render.py: the fields an item stores (needs, after, holds, wakes, recycle, asks, options, outcome, freshness), the ids and links a row writes, the receiver and machine alerts.
Reads rows and their metadata; draws no page. render.py imports every name below back, so `render.needs_kind` and the rest keep working. This module imports render_text and never render.py."""
import contextlib, os, datetime, re
from stackshot.web.i18n import t as _t
from stackshot.core import filecache as _filecache
from stackshot.core import members as _members
from stackshot.core import passmemo as _passmemo
from stackshot.core import store as _cstore   # is_test: a test item is read by no list
from stackshot.core import config as _cfg  # stackshot.toml: paths, fleet, scopes, the Machines panel, branding
from stackshot.fleet import fleet as _fleet   # whether a machine has a name (machine_columns)
from stackshot.fleet import sessions_registry as _sr   # the permanent session id: a stored id is shown as the session's name now, and two forms of one session read as one
from stackshot.model import states as _states   # an open item's stored state, or the one derived from its fields (states.py)
from stackshot.model import consent_step as _cstep
from stackshot.web import consent_words as _cwords   # the consent step's question and options, drawn for a waiting item (consent_step.py)
from stackshot.model import option_labels as _ol   # the letter an option's label repeats from its badge, dropped on read (option_labels.py)
from stackshot.model import canvas_field as _cfield   # the canvas of a decision, drawn on one line under its question (canvas_field.py)
from stackshot.model import ref_links as _reflinks   # the reference links of a decision, drawn as chips beside its ask (ref_links.py)
from stackshot.model import draft_head as _dhead   # the header facts of a drafted email, drawn above the draft's box (draft_head.py)
from stackshot.model import item_project as _iproj   # an item's project by its permanent id: the page key read through the id (item_project.py)
from stackshot.waits import waiting as _wt   # what an item waits on and whose move it is (waiting.py)
from stackshot.waits import watchers as _watchers   # a relay or "stop waiting?" question may mark no option recommended (options_of)
from stackshot.anchors import anchor_scope as _ascope   # which anchors count for an item, from every project's page (anchor_scope.py)
from stackshot.web.ui import kit as _ui   # the one item system: the state words and tags, the one row every list draws, the type scale
from stackshot.web.ui import under
from stackshot.web.render import mockup_hit   # the one rule for what counts as a mockup link (render.py): server.py's write gate uses it too
from stackshot.github import ghsync as _gh   # how an id is written for a person (board-tmp-<machine>#3) and its page address (/items/<n>)
from pathlib import Path
from stackshot.web.ui.render_text import age_words, esc
from stackshot.service import translate as _translate
from stackshot.web.ui import item_words as _iw


RELEASE_LIST = "release"   # the home page's fourth list, beside home.py's three: the agents' items whose pull request is in the release queue (Board.home_lists)


@contextlib.contextmanager
def one_read():
    """What a draw asks for row by row and that no row changes (the members, the board roster, the session names) is read once for the whole of it. Every Board method that draws is wrapped in it
    (`@one_read()`); it ends with the draw, so a write by any process is seen by the next one."""
    with _passmemo.scope(), _passmemo.drawing(), _members.held():
        yield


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


# A receiver card never prints anchor-hub's raw error inline (a "drive …: [Errno …" string ran
# out of the google card across its neighbours): it shows a short state word, and the raw message sits in the tooltip.
# A network-shaped error reads "unreachable" (warn: usually a passing outage), anything else "error" (bad). The page script's
# rcv() takes the same pattern (injected from here), so the live update and the render agree.
_NET_ERR = (r"errno|timed? ?out|timeout|connect|resolv|name or service|temporary failure|unreachable|network|getaddrinfo"
            r"|ssl|eof occurred|refused|reset by peer|broken pipe|max retries|dns")
def receiver_state(v):
    """A receiver's status as (word, class): ("healthy ✓", "ok"), ("unreachable ✗", "warn") or ("error ✗", "bad")."""
    if v.get("ok"): return _t("js.rcv.ok"), "ok"
    return (_t("js.rcv.warn"), "warn") if re.search(_NET_ERR, str(v.get("error") or ""), re.I) else (_t("js.rcv.bad"), "bad")
def load_dir(d, test=False, skip_status=""):
    """Every item file of a letter folder by id; a test item (metadata.test) is left out unless `test` is True, so no board list, count or page of the board reads it. `skip_status`: items of that status are left out too."""
    out = {}
    for p, t in _filecache.read_json_dir(d, skip_status):     # parsed once per written file; each call gets its own dicts, which the Board writes into
        if not isinstance(t, dict) or "id" not in t: continue      # not a task file
        if not test and _cstore.is_test(t): continue
        t["_path"] = p; out[str(t.get("id"))] = t
    return out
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
    v = (r.get("metadata") or {}).get("needs")
    if isinstance(v, list): return [str(x).strip() for x in v if str(x).strip()]
    v = str(v or "").strip()
    return [v] if v else []
NEEDS_KINDS = ("decision", "external")
def needs_sessions(r): return [x for x in needs_of(r) if x.lower() not in NEEDS_KINDS]
def needs_kind(r):
    """The lane: "call" when needs holds decision, else "relay" when it holds external (or, in the old one-word form, any other
    word), else "" (on agent: the owner's move, or a session's named in needs). the first of decision, external, a session."""
    ns = [x.lower() for x in needs_of(r)]
    if not ns: return ""
    if "decision" in ns: return "call"
    if "external" in ns or isinstance((r.get("metadata") or {}).get("needs"), str): return "relay"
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
    v = (r.get("metadata") or {}).get("after")
    return [str(x).strip() for x in v if str(x).strip()] if isinstance(v, list) else []
def state_words(r):
    """"state: doing" for an open item that stores a state; "" for a closed one and for one that stores none (states.py)."""
    return _states.words(r, after_open)
def observers_of(r):
    v = (r.get("metadata") or {}).get("observers")
    return [str(x).strip() for x in v if str(x).strip()] if isinstance(v, list) else []
def answers_of(r):
    """The owner's answers on an item (metadata.answers): [{ts, kind: decision | comment | step-reply (his note on a step), choice?, text?, via, …}],
    in the stored order; a comment the owner wrote on the item's GitHub issue has via "github" with its url and comment_id."""
    v = (r.get("metadata") or {}).get("answers")
    return [x for x in v if isinstance(x, dict)] if isinstance(v, list) else []
def after_open(r):
    """The items in `after` still open, as the Board sets them on each row (`_after`); [] for a version without it."""
    return list(r.get("_after") or [])
def is_parked(r):
    """Out of the queue: on hold, or waiting on an open item (after). Drawn under on agent, after the active ones."""
    return is_held(r) or bool(after_open(r))
def is_verifying(r):
    """In the verifying state (stored: states.py never derives it). The board's totals count these apart from open, so "open" is the work still to do."""
    return _states.of(r, after_open)[0] == "verifying"
def n_apart(rs):
    """(the rows that are not verifying, how many are): a project's or the board's open count, and its verifying count beside it."""
    rest = [r for r in rs if not is_verifying(r)]
    return rest, len(rs) - len(rest)
def waits_on_end(r):
    """A verifying item whose wait is its end date (no wake of its own): held until then, like a parked item."""
    m = r.get("metadata") or {}
    return is_verifying(r) and not _wt.wake_value(m) and bool(m.get("end"))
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
    m = r.get("metadata") or {}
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
    md = r.get("metadata") or {}
    return _when_of(str(md.get("until") or "").strip() or str(md.get("wake", "")).strip())      # a stored `until` first, else the wake
def wait_date_of(r):
    """The date an item's wait ends on as History compares it between two versions: its wake as above, else the date the old fields give for its kind (a relay's ask_by), so that rewriting a stored wait as
    `until` (the data migration) reads as no change of date."""
    md = r.get("metadata") or {}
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
    v = (r.get("metadata") or {}).get("hold_set")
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
    return " ".join(str(v).split())[:80] if isinstance(v, str) else ""
def new_holds(rows, now, hours=24):
    """The items on hold whose hold was set in the last `hours` hours (`now` a datetime), newest first, for the briefings: the
    board.md head, the brief shown at the start of a session and the `brief` tool's head. A hold with no record (set before it) never counts as new."""
    cut = now.timestamp() - hours * 3600
    out = [r for r in rows if r.get("status") == "open" and is_held(r) and hold_at(r) >= cut > 0]
    return sorted(out, key=lambda r: -hold_at(r))
def provision_lag(now) -> list[tuple[str, bool]]:
    """The boxes whose stackshot puller reports a VERSION behind this checkout's, as (hostname, online), sorted (the owner,
    shown at once, the way the recycle line is; the fleet tool's watchdog provisions them within a tick, so the line
    clears on its own unless a box is off). [] when the server's client state cannot be read (a fixture, another box)."""
    try:
        from stackshot.fleet import clients as _cl
        st = _cl.load(); ts = now.timestamp()
        on = {str(m.get("fleet") or k): _cl.online(m, ts) for k, m in st["machines"].items()}
        return [(h, on.get(h, False)) for h, _, _ in _cl.puller_lag(st)]
    except Exception:
        return []


def _fact_time(v):
    """A reported time (an ISO string, Z or offset, or an epoch) as an aware datetime in the board's zone; None when unreadable."""
    try:
        if isinstance(v, (int, float)) and not isinstance(v, bool): t = datetime.datetime.fromtimestamp(float(v), datetime.timezone.utc)
        else: t = datetime.datetime.fromisoformat(str(v).strip().replace("Z", "+00:00"))
        return (t if t.tzinfo else t.replace(tzinfo=datetime.timezone.utc)).astimezone(_cfg.tz())
    except Exception: return None


CHECKOUT_WHAT = "stackshot checkout"      # the puller's `what` for the box's own stackshot checkout (puller.py): the one update judged by where the box is
def server_commit():
    """The commit the boxes follow (clients.checkout_commit), "" when it cannot be told (a fixture, git away): machine_alerts then
    judges a checkout by its last attempt alone, as before."""
    try:
        from stackshot.fleet import clients as _cl
        return _cl.checkout_commit() or ""
    except Exception:
        return ""
def machine_alerts(m, server=""):
    """What a machine's view (machine.json) says went wrong, for its column in the Machines panel: the last setup run when it
    failed, and every package whose latest update attempt failed (facts.updates, ok false; the last one listed for a `what` wins, and
    an absent or malformed list is none). The box's own stackshot checkout is judged by where it is, not by its last attempt: when
    the box reports its checkout commit (`stackshot`) and the server's commit `server` is known, the failed attempt shows only while
    the two differ, and the card is clear again the moment they match (the box got there another way, a later attempt, a hand fix),
    except a failed reload of that very commit (reason "reload failed…", `to` the box's commit: the code there does not load);
    with either unknown the last attempt decides. → (setup or None, [failed updates]), each a dict as reported."""
    s = m.get("setup") if isinstance(m.get("setup"), dict) else None
    latest = {}
    for u in m.get("updates") if isinstance(m.get("updates"), list) else []:
        if isinstance(u, dict) and str(u.get("what") or "").strip(): latest[str(u["what"]).strip()] = u
    here, want = str(m.get("stackshot") or "").strip().lower(), str(server or "").strip().lower()
    ck = latest.get(CHECKOUT_WHAT)
    if here and want and here == want and ck is not None:
        reload_of_here = str(ck.get("reason") or "").startswith("reload failed") and str(ck.get("to") or "") == here[:12]
        if not reload_of_here: latest.pop(CHECKOUT_WHAT)    # a reload that failed on the code at the box's own commit is true there: the box is at the commit and not running it
    return (s if s and s.get("ok") is False else None), [u for u in latest.values() if u.get("ok") is False]


def machine_columns(pub, fleet, versions, packages, facts):
    """The machines this board has, in column order: the publisher, then the other fleet machines by letter. The publisher is left out when it has
    no name (fleet.has_name) and nothing to show: no row of `packages` in `versions`, and no failure in its view `facts` (machine_alerts). The one
    list the Machines panel and board.md's head line and table are drawn from."""
    others = sorted(x for x in fleet if x != pub)
    if not _fleet.has_name(pub, fleet):
        by_name = {v.get("name"): v for v in versions}
        row = any(v and (not isinstance(v.get("machines"), dict) or v["machines"].get(pub)) for v in (by_name.get(n) for n in packages))
        if not row and not any(machine_alerts(facts, server_commit())): return others
    return [pub] + others


def waits_recycle(r):
    """The item waits for the panes to be recycled: a truthy metadata.recycle, which the
    server's update tool sets. Set = true, 1, or the strings "true" / "yes" / "1" (any case); anything else (false, 0, "",
    "no", absent) is not. The one place here that knows the field."""
    v = (r.get("metadata") or {}).get("recycle")
    if isinstance(v, bool): return v
    if isinstance(v, (int, float)): return v == 1
    return isinstance(v, str) and v.strip().lower() in ("true", "yes", "1")
def held_only_for_recycle(r, open_after):
    """On hold, and the pane recycle is all the hold waits for: an open item with metadata.hold, no wake and no open
    after (`open_after`: the ids in its `after` still open, as the caller knows them; the server reads the files, the Board its
    rows). An anchor-scoped hold always carries a backstop wake (the rule in the server's update), so the wake test covers
    it. The one definition: the server's _recycled releases such a hold with the recycle, and recycle_due() counts the item."""
    m = r.get("metadata") or {}
    return r.get("status") == "open" and bool(m.get("hold")) and not _wt.wake_value(m) and not open_after
def recycle_due(r, open_after):
    """The item is one a pane recycle would serve now, as far as the item itself says: open, flagged
    (waits_recycle), and either not on hold or on hold for the recycle alone (held_only_for_recycle). Both the server's
    recycle-wanted (the fleet tool's watchdog, which adds its per-machine filters) and the board's "Pane recycle pending" line use it,
    so the two never disagree about which items wait."""
    if r.get("status") != "open" or not waits_recycle(r): return False
    return not is_held(r) or held_only_for_recycle(r, open_after)
_LANE_KINDS = {"call": _ui.YOUR_MOVE, "relay": _ui.WAITING, "": _ui.AGENT}      # needs_kind → the lists' state kind, for an item with no stored state
_STATE_KINDS = {"doing": _ui.AGENT, "your-call": _ui.YOUR_MOVE, "your-step": _ui.YOUR_MOVE,
                "outside": _ui.WAITING, "blocked": _ui.WAITING, "parked": _ui.WAITING, "verifying": _ui.WAITING}   # a stored state → the state kind whose word the lists use


def list_word(state, kind=None):
    """The word the lists use for a stored `state` (_STATE_KINDS), in the request's language; "" for a state this board does not know, a missing one or a value that is no string. With `kind` (needs_kind)
    given and no word for the state, the lane's word (_LANE_KINDS). The History says every move in these words ("moved to Your move")."""
    k = _STATE_KINDS.get(state) if isinstance(state, str) else None
    k = k or _LANE_KINDS.get(kind)
    return _ui.word(k) if k else ""
# The ask line: what a needs=decision item asks of him, in one line of four
# labelled parts in this order, separated by " · " (space, U+00B7, space). The shape lives here, importable; the server validates
# through parse_ask. The By part is free text by design: the rulebook's date form ("Thu Mar 12th") or "no date".
ASK_MAX = 240
ASK_RE = re.compile(r"Decide: (?P<decide>\S.*?) · Recommend: (?P<recommend>\S.*?) · Stakes: (?P<stakes>\S.*?) · By: (?P<by>\S.*)")
ASK_FORM = "Decide: … · Recommend: … · Stakes: … · By: …"
def parse_ask(text):
    """An ask line → {"decide", "recommend", "stakes", "by"}; None when it is misshaped (a part missing or out of order, a
    separator other than " · "), longer than ASK_MAX characters, or holds a line break. Surrounding spaces are not counted."""
    t = str(text or "")
    if any(c in t for c in "\r\n\v\f\x85\u2028\u2029"): return None   # one line: a break anywhere, even a trailing one, is refused
    t = t.strip()
    if not t or len(t) > ASK_MAX: return None
    m = ASK_RE.fullmatch(t)
    return {k: v.strip() for k, v in m.groupdict().items()} if m else None
# The options (the board shows them in a well-readable form for every item with choices):
# metadata.options on an item that asks him to
# pick, a list of OPTIONS_MIN to OPTIONS_MAX entries {label, line, recommended}, exactly one recommended (a relay or "stop waiting?" question the server writes itself marks none: only the owner knows whether the news came). The server validates
# (service/wait_gates.py `_gate_options`); the renderer draws what options_of returns, so a hand-edited list that broke the shape draws nothing.
OPTIONS_MIN, OPTIONS_MAX, OPTION_LABEL_MAX, OPTION_LINE_MAX = 2, 6, 40, 160
def _watcher_ask(r):
    """Is this item's question one the waits' watchers wrote (a relay or "stop waiting?" ask)? Those alone may carry no recommended option."""
    m = r.get("metadata") or {}
    return _watchers.asked_of(m) != ""
def options_of(r, raw=False):
    """An item's options → [{"label", "line", "recommended"}], [] when it has none or they are misshaped. The labels are as the card shows them: with three or more options whose labels all open
    with their own place's letter, that letter is dropped (option_labels.strip_letters; the badge draws it). `raw=True` gives the labels as stored. Nothing is written."""
    v = (r.get("metadata") or {}).get("options")
    if not isinstance(v, list) or not OPTIONS_MIN <= len(v) <= OPTIONS_MAX: return []
    out = []
    for o in v:
        if not isinstance(o, dict) or not str(o.get("label") or "").strip() or not str(o.get("line") or "").strip(): return []
        out.append({"label": str(o["label"]).strip(), "line": str(o["line"]).strip(), "recommended": o.get("recommended") is True})
    n = sum(o["recommended"] for o in out)
    if n != 1 and not (n == 0 and _watcher_ask(r)): return []
    if not raw:
        for o, label in zip(out, _ol.strip_letters([o["label"] for o in out])): o["label"] = label
    return out
def answers_of(r):
    """The owner's answers from the board as stored (metadata.answers), oldest first; [] when none or misshaped."""
    v = (r.get("metadata") or {}).get("answers")
    return [a for a in v if isinstance(a, dict)] if isinstance(v, list) else []
def open_options(r, viewer=None):
    """The options while they are an open choice: an open item that still needs his decision (an
    item whose decision had left its needs still drew its options and read as waiting on him). [] otherwise; the item page
    keeps them in its History, on the line where the decision left the needs. The consent step's answers (model/consent_step.py) are the asked member's own, not an open decision: they come only for the
    `viewer` it asks (the signed-in member the page or frame is drawn for; "" on a board of one member), never for none (`get`, the client payload, the brief)."""
    if r.get("status") == "completed": return []
    if needs_kind(r) == "call": return options_of(r)
    return _cwords.options(_cstep.asking(r.get("metadata"))) if viewer is not None and _cstep.asks(r.get("metadata"), viewer) else []
YESNO_OPTIONS = ({"label": "Yes", "line": "Answer yes.", "recommended": True}, {"label": "No", "line": "Answer no.", "recommended": False})
def yesno_options(r):
    """(the owner): an open decision whose owner stored no options gets two choices of its own, Yes (recommended, first) and No, as
    choices with the box beside them. [] for any other item: one with stored options shows only those (never Yes/No, Approve or
    Decline added to them; nor to a hand-edited list that broke the shape), and so does one that asks no decision or is closed. The server takes the same two labels on the same test
    (`_answer` of service/answer.py), so an answer to an ask that has since gained options, or left the decision, reads as stale."""
    if r.get("status") == "completed" or "decision" not in [x.lower() for x in needs_of(r)] or (r.get("metadata") or {}).get("options"): return []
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
    item on hold, or after an open item, and a verifying item that waits on its end date, is "held", never stale: it is held
    until its own wake, its blocker's close or its end date (waiting.py); a completed one is never stale. Otherwise stale once
    the age reaches its lane's limit ([freshness] call_days for your call, agent_days for on agent, external_days for on others;
    config.freshness_days). now = an aware datetime or epoch seconds."""
    t = now.timestamp() if isinstance(now, datetime.datetime) else float(now)
    age = max(0.0, t - confirmed_at(r))
    if is_parked(r) or waits_on_end(r):     # held until its own wake, its blocker's close or its end date: no stale mark
        return "held", age
    if r.get("status") == "completed": return "fresh", age
    days = _cfg.freshness_days()[_FRESH_KEY[needs_kind({"metadata": r.get("metadata") or {}})]]
    return ("stale" if age >= days * 86400 else "fresh"), age
def ask_of(r):
    """An item's ask line as stored (metadata.ask, stripped), "" when it has none."""
    return str((r.get("metadata") or {}).get("ask") or "").strip()
def open_ask(r, viewer=None):
    """The ask line while it is an open question, as open_options for the options: an open item that still needs his
    decision (an item whose decision had left its needs still showed its ask on its page and in
    get, and read as waiting on him). "" otherwise; the stored line stays (a decision put back brings it back), and the item
    page's History names it on the line where the decision left the needs. The consent step's question (model/consent_step.py) is no open decision but the asked member's own, drawn from its record in their language:
    it comes only for the `viewer` it asks (open_options), never for none."""
    if r.get("status") == "completed": return ""
    if needs_kind(r) == "call": return ask_of(r)
    c = _cstep.asking(r.get("metadata")) if viewer is not None and _cstep.asks(r.get("metadata"), viewer) else None      # a waiting item cannot hold a decision
    return _cwords.ask_line(c) if c else ""
def mockup_url(r):
    """The first mockup link (a claude.ai artifact page or a /mockup/<n> page) of an open decision item, looked for in the ask, then the options, then the description, then next; "" when it names
    none or is no open decision."""
    if r.get("status") == "completed" or needs_kind(r) != "call": return ""
    m = r.get("metadata") or {}
    opts = " ".join(f'{o.get("label") or ""} {o.get("line") or ""}' for o in (m.get("options") or []) if isinstance(o, dict))
    for text in (ask_of(r), opts, str(r.get("description") or ""), str(m.get("next") or "")):
        hit = mockup_hit(text)
        if hit: return hit
    return ""
def ref_links(r):
    """The reference links of an open decision (metadata.links, model/ref_links.py) as the one row of chips drawn beside its question, "" when it has none or is no open decision. Every place the ask is
    drawn (the home row, the item page, the brief) calls this and nothing else, so the links sit in one place in one style and never inside the draft. Each chip is an outside link (a new tab); label and url are escaped."""
    if r.get("status") == "completed" or needs_kind(r) != "call": return ""
    ls = _reflinks.of(r.get("metadata"))
    own = _cfield.current(r.get("metadata"))
    if own: ls = [x for x in ls if (_cfield.first_link(x["url"]) or ("", 0))[1] != own]      # a link to the item's own canvas is the canvas line (canvas_line) already: drawn once
    if not ls: return ""
    return ' <span class="reflinks">' + "".join(f'<a class="reflink" href="{esc(x["url"])}" target="_blank" rel="noopener">{esc(_iw.tr(x["label"]))} ↗</a>' for x in ls) + "</span>"
def canvas_line(r, record=False):
    """The item's canvas (metadata.canvas, model/canvas_field.py) as one line, under its question while it asks and on its page and brief afterwards: "Canvas <n> · <title>" in the reader's language, a link to the canvas. The words come from the catalog and
    the title from the canvas record (in Korean where the translator has it and the page is read so), never from the ask, so the line is the same on every page that draws the ask (the home row, the panel, the item page, the brief). "" when the item holds no canvas
    or the board has no record of that canvas (nothing to open). An earlier question's canvas (model/canvas_field.py PAST) is drawn only where `record` asks for the item's own record, and says which it is: never beside a question. Escaped."""
    n = _cfield.of(r.get("metadata"))
    old = bool(_cfield.past(r.get("metadata")))
    if not n or (old and not record): return ""
    from stackshot.service import canvas as _canvas_store
    from stackshot.web.ui import canvas as _ui_canvas      # at the call: that module reads the store and the sign-in
    try: rec = _canvas_store.read(n)
    except Exception: rec = None      # noqa: BLE001  (a record that cannot be read: nothing to open, the page is drawn without the line)
    if rec is None: return ""
    title = str(rec.get("title") or "")
    if _iw.translated(r.get("gid")): title = _translate.canvas_title(n, title)
    title = " ".join(title.split())
    if old: label = _t("item.canvas_past", n=n, title=title) if title else _t("item.canvas_past_untitled", n=n)
    else: label = _t("item.canvas", n=n, title=title) if title else _t("canvas.name", n=n)
    return f'<span class="askcanvas"><a class="askcanvas-link" href="{esc(_ui_canvas.link(n))}">{esc(label)}</a></span>'
def draft_head_html(r):
    """The header facts of an item's draft (metadata.draft_head, model/draft_head.py) as one small list above the draft's box: From, To, Cc, Subject, Attachments, in that order, each only when set; "" with none. It holds no <code> and
    sits outside the box, so the page's copy script (which reads the first <code> of the .draft block) takes the body alone. Escaped."""
    h = _dhead.of(r.get("metadata"))
    if not h: return ""
    rows = [(k, ", ".join(h[k]) if k == "attachments" else h[k]) for k in (*_dhead.LINES, "attachments") if h.get(k)]
    out = "".join(f'<div class="dmrow"><dt>{esc(_t("home.draft." + k))}</dt><dd>{esc(v)}</dd></div>' for k, v in rows)
    if _dhead.box_hidden(r.get("metadata"), _reflinks.of(r.get("metadata"))): out += f'<p class="dmnote">{esc(_t("home.draft.in_gmail"))}</p>'
    return f'<dl class="dmeta">{out}</dl>'
def mockup_link(r, shown=""):
    """The "Mockup ↗" link drawn beside an open decision's question (an outside link: a new tab), "" when the item names no mockup, or when `shown`, the question text
    the page draws, already carries that link (the refusal tells a session to put [mockup](url) in the ask, so the chip would sit beside the same link), or when a typed reference link
    (ref_links) already is that mockup: one chip for one link."""
    if _cfield.current(r.get("metadata")): return ""      # the canvas has its own line under the question (canvas_line): no second chip for it
    u = mockup_url(r)
    if u and u in shown: return ""
    if u and any(x["url"] == u for x in _reflinks.of(r.get("metadata"))): return ""
    return f' <a class="mockup" href="{esc(u)}" target="_blank" rel="noopener" title="{esc(_t("link.mockup_tip"))}">{esc(_t("link.mockup_chip"))}</a>' if u else ""
def stale_tip(r, label=str):
    """The tooltip of a stale item's ⚠: a your-call item's ask may be out of date; any other lane has gone unconfirmed (a parked item is never stale)."""
    a = age_words(r.get("_age") or 0)
    return _t("more.stale_tip_call", age=a) if needs_kind(r) == "call" else _t("more.stale_tip", age=a)
def _vtime(v):
    """A stored version's own time: the later of its `updated` and `confirmed` clocks, 0.0 when it has neither."""
    out = 0.0
    for k in ("updated", "confirmed"):
        try: out = max(out, float(v.get(k) or 0))
        except (TypeError, ValueError): pass
    return out
def id_href(g): return under(_gh.item_path(g))                 # an item's own page: /items/s5,
def item_href(r): return id_href(r["gid"])                         # an issue-numbered item's at /items/<n>, a temporary one's at /items/board-tmp-<machine>-3
def shown_full(g): return _gh.shown(g)                             # an id as a session reads it: board#N, board-tmp-<machine>#3, an older letter-and-number id as it is
def shown(g):                                                      # an id on the board itself: #7 ("board" crowds the UI), the rest as shown_full
    t = shown_full(g); return t[len("board"):] if t.startswith("board#") else t
def rid(r): return shown(r["gid"])
def issue_url(gid, store) -> str:
    """The item's GitHub issue, https://github.com/<[github] issues_repo>/issues/<n> (each item page links to its issue);
    "" with [github] sync off or no issues_repo, and for an item with no
    issue yet (a temporary id until it takes its number). The number is ghsync.issue_of's, a migrated item's old id resolved."""
    repo = _gh.repo()
    if not (_gh.enabled() and repo) or _gh.is_local(gid): return ""
    n = _gh.issue_of(str(gid), Path(store))
    return f"https://github.com/{repo}/issues/{n}" if n > 0 else ""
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
_OUTCOME_KEYS = {"done": "item.outcome_word.done", "dropped": "item.outcome_word.dropped", "superseded": "item.outcome_word.superseded", "unrecorded": "item.outcome_word.unrecorded"}
def outcome_ui(oc):
    """An outcome as the item page says it in the viewer's language (the History's completed line); outcome_word stays the English every other reader (tool text, the markdown) gets."""
    return _t(_OUTCOME_KEYS[oc]) if oc in _OUTCOME_KEYS else oc


def outcome_of(r):
    """How a completed item ended: (outcome, reason, superseded_by), or ("", "", "") for an open item or one closed before
    the close carried them (no backfill)."""
    if r.get("status") != "completed": return "", "", ""
    m = r.get("metadata") or {}
    return str(m.get("outcome") or ""), str(m.get("reason") or ""), str(m.get("superseded_by") or "")
