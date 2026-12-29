"""home.py — the home page's three lists on the item model (the design: docs/design, section 8, and
its build plan, step 3).

Every open item is exactly one of alive or waiting (model.py), so it sits in exactly one of three lists:

  your-move   alive, and the owner is the mover: oldest first (the age is how long it has been his; the board paints it amber past two days and red past five)
  agents      alive, and a session or the project's background agent is the mover: oldest first by the age the row shows (the longest-running item leads); the mover's name is on the row and plays no part in the order
  waiting     waiting on a time, an anchor's event, another item's close or news only the owner relays: by end date

On a board of several members the home page is drawn for the member who is signed in (`viewer`, model.board_viewer): Your move holds only what names that member (the mover, an open step on
the checklist, or the question that stands on the item), and any other member's move is listed first under Waiting, oldest first, with no answer form (the row says who picks it up, or whose pick it
waits for). A member whose step stands beside a question asked of another member sees it wait too: its Done is not taken until that pick is in. With no viewer (one member, nobody signed in, board.md and the brief) any member's move is Your move.

This module is the pure half: which list an item is in, the row's immediate next step (the first `next` line, its `<mover>: ` prefix stripped), when its state began, the
age's colour, who watches a wait, the sorts. The HTML is ui/render_home.py's (Board.home_lists, Board.home_row). Pure functions of items, the model's reading and a clock: no server import, so the
board, the project pages and the tests share one copy."""
from __future__ import annotations

import re
from typing import Any, Callable

from stackshot.core import members as _members
from stackshot.web import i18n as _i18n
from stackshot.fleet import sessions_registry as _sr
from stackshot.waits import handoff as _ho
from stackshot.model import line_forms as _forms
from stackshot.model import actor_names as _actors
from stackshot.model import consent_step as _consent_step
from stackshot.model import member_gates as _mgates
from stackshot.model import last_activity as _lastact
from stackshot.model import model as _model
from stackshot.model import model_guards as _mg
from stackshot.model import queued as _queued
from stackshot.model import step_commands as _sc
from stackshot.model import steps as _steps
from stackshot.waits import waiting as _wt
from stackshot.core.nums import float_or_zero as _num
from stackshot.model.item import is_completed, meta_of

YOUR_MOVE, AGENTS, WAITING = "your-move", "agents", "waiting"
LISTS = (YOUR_MOVE, AGENTS, WAITING)
IDLE = "idle"        # "Nobody on it": the rows of AGENTS that nobody is working on (split_idle), drawn as their own list directly after it
AMBER_S = 2 * 86400.0          # Your move: the age turns amber past two days
RED_S = 5 * 86400.0
WATCHED_BY = {"time": "the scheduler", "relay": "the scheduler", "anchor": "the anchor module", "item": "the server", "event": "the server"}      # model section 4's table: who notices the wake event      # i18n: skip  (English keys of watcher_word, which routes them)
_FAR = float("inf")


def list_of(mod: "_model.Model", viewer: str = "", meta: dict[str, Any] | None = None) -> str:
    """Which list an open item is in, from the model's reading: waiting → Waiting; alive with a member as the mover → Your move; any other alive item → Agents at work. A dead item is in none ("").
    Drawn for the member `viewer` (`meta`: the item's metadata), an alive item of a member's is in Your move when its question is asked of the viewer (member_gates.pick_of), whoever moves it; in Waiting
    when the step asked of the viewer waits for another member's pick (member_gates.step_waits), or when the mover is another member and the checklist holds no open step of the viewer's (steps.open_members)."""
    if mod.state == _model.WAITING:
        return YOUR_MOVE if _consent_step.asks(meta, viewer) else WAITING      # the member's consent step (model/consent_step.py): the item keeps waiting, and the question is theirs
    if mod.state == _model.ALIVE:
        if not _members.is_member(mod.mover):
            return AGENTS
        if not viewer:
            return YOUR_MOVE
        m = meta or {}
        if _mgates.pick_of(m) == viewer:
            return YOUR_MOVE
        if _mgates.step_waits(m, viewer):
            return WAITING
        return YOUR_MOVE if _model.names_member(mod.mover, viewer) or viewer in _steps.open_members(m) else WAITING
    return ""


def wait_words(mod: "_model.Model") -> str:
    """The kind of a wait in words, as board.md and the brief say it ("a time", "an anchor event", "another item's close", "news only <owner> relays", "a fleet event"): the model's own KIND_WORDS. "" for an item that is not waiting."""
    if mod.state != _model.WAITING or mod.wait is None:
        return ""
    if mod.wait.said:
        return mod.wait.event      # an item whose next line says it waits (model/said_wait.py): the line is the wait's name
    return _model.KIND_WORDS.get(mod.wait.kind, "").format(owner=_model.wait_owner(mod))


def wait_phrase(mod: "_model.Model", prefix: str, shown: Callable[[str], str] = str) -> str:
    """The wait as board.md and the brief say it: `<prefix> <wait_words>` ("on another item's close"), and for an item queued behind its mover's other item (`Wait.queued`, model/queued.py) `queued behind <item>`, the item as `shown` writes
    it, with no prefix. "" for an item that is not waiting."""
    w = mod.wait
    if mod.state == _model.WAITING and w is not None and w.kind == "item" and w.queued:
        return "queued behind " + (", ".join(shown(x) for x in w.after) or "an item")
    words = wait_words(mod)
    return f"{prefix} {words}" if words else ""


def is_mover_name(name: str, known: tuple = (), fleet: "Callable[[], frozenset[str]] | None" = None) -> bool:
    """Is the text before a next line's colon a mover (so the row drops it) and not part of the step ("Check the result: it works", "follow-up: call her", "Step 1: ...")? The owner,
    or a name the caller knows: the item's mover, owner and post-wake mover as stored and as the board names them, and the fleet's session names (`fleet`: them, cleaned and casefolded, asked only when nothing
    nearer answers: a set of thousands, so no row builds its own). No shape rule: a hyphenated word is not a session."""
    n = _model.clean(name)
    if not n:
        return False
    return _members.is_member(n) or n.casefold() in {_model.clean(k).casefold() for k in known if k} or (fleet is not None and n.casefold() in fleet())


def first_next(text: Any, known: tuple = (), fleet: "Callable[[], frozenset[str]] | None" = None) -> tuple[str, str]:
    """(the mover named before the colon, the step) of the first `next` line: the line without its list marker and its bold marks, and with a fenced block and a parenthesised server
    note left out. The `<name>: ` opener is stripped only when it names the owner or a known mover (is_mover_name); any other prefix stays in the step and the name is "". ("", "") when the item has no
    next line."""
    lines = _mg.next_openers(text)
    if not lines:
        return "", ""
    line, name = lines[0]
    if name and _actors.is_agent(name):      # a session's name never opens the step a member reads
        return "", _mg._line_content(line)
    if name and is_mover_name(name, known, fleet):
        return name, _mg._line_content(line)
    return "", _forms.MARK_RX.sub("", line.strip().replace("**", "")).strip()


def watched_by(kind: str) -> str:
    """Who notices the end of a wait of this kind: the scheduler (a time, a relay's ask-by day), the anchor module, the server (another item's close)."""
    return WATCHED_BY.get(kind, "the scheduler")


_WATCHERS = {"the scheduler": "home.watcher.scheduler", "the anchor module": "home.watcher.anchor", "the server": "home.watcher.server"}      # WATCHED_BY's English words → the string table's keys


def watcher_word(english: str) -> str:
    """Who watches a wait, in the request's language (the string table; the English word when it has no key)."""
    return _i18n.t(_WATCHERS[english]) if english in _WATCHERS else english


def age_class(seconds: float) -> str:
    """"red" past five days, "amber" past two, "" before: the nag of the Your move list, a colour and nothing else."""
    return "red" if seconds > RED_S else "amber" if seconds > AMBER_S else ""


def since(item: dict[str, Any], mod: "_model.Model", same: Callable[[Any, Any], bool] = lambda a, b: _model.clean(a).lower() == _model.clean(b).lower()) -> float:
    """When the row's state began (epoch seconds): the item's state clock (state_updated, else its last update, else the render's own `_updated`); and, for an alive item, when it
    was handed to its mover or woke into the mover's hands, if that is later (a hand-off to the owner is when it became his). 0 when nothing is known."""
    ts = _num(item.get("state_updated")) or _num(item.get("updated"))
    if not ts and item.get("_updated") is not None:
        try:
            ts = item["_updated"].timestamp()
        except AttributeError:
            ts = _num(item.get("_updated"))
    if mod.state == _model.ALIVE and mod.mover:
        meta = meta_of(item)
        ho = _ho.record_of(item)
        if ho and same(ho.get("to"), mod.mover):
            ts = max(ts, _num(ho.get("at")))
        w = meta.get("woke")
        if isinstance(w, dict) and w.get("what") and same(w.get("to"), mod.mover):
            ts = max(ts, _num(w.get("at")))
    return ts


def end_of(mod: "_model.Model") -> str | None:
    """The stored date (YYYY-MM-DD, or with THH:MM) a wait ends on: a time wait's `until` or wake, a relay's ask-by day, an item or anchor wait's backstop; None when it has none
    or the stored text is no date. The one reader of a wait's end: the Waiting sort (end_epoch) and the end date a Waiting row shows (ui/render_home.py home_row) both read it, so they cannot disagree."""
    w = mod.wait
    if not w:
        return None
    v = w.until if w.kind in ("time", "relay") and w.until else w.backstop if w.backstop else None
    return v if v and _wt.wake_epoch(v) is not None else None


def end_epoch(mod: "_model.Model") -> float:
    """When a wait ends, for the sort (end_of as an epoch); far away when it has none."""
    v = end_of(mod)
    return _FAR if v is None else _wt.wake_epoch(v)


def session_name(who: str) -> str:
    """The name of the session a stored mover refers to (a permanent id, an old name or a transcript id), else the value as stored: how the passes read a mover (tools/board_report.py), for the board's queue rule."""
    return _sr.display_name(who) or who


def front_test() -> Callable[[str, str], bool]:
    """Who is a front agent, for the board's queue rule (model/queued.py): the server's answer when it installed one, else the role map's (audit_run.Env.is_front_safe: an unreadable map counts as front)."""
    fn = _queued.front_hook()
    if fn is not None:
        return fn
    from stackshot.audit import audit_run as _ar  # noqa: PLC0415
    return _ar.Env().is_front_safe


def classify(rows: list[dict[str, Any]], derive: Callable[[dict[str, Any]], "_model.Model"], viewer: str = "") -> dict[str, list[tuple[dict[str, Any], "_model.Model"]]]:
    """The open rows split into the three lists, each row with its model reading: {your-move: [(row, model)], agents: […], waiting: […]}, in the rows' own order (the sorts are
    below). `viewer` is the member the lists are drawn for (list_of). Every open row lands in exactly one list; a row whose reading fails is read as an alive item of the agents (never dropped:
    an item that cannot be read is still one)."""
    out: dict[str, list[tuple[dict[str, Any], _model.Model]]] = {k: [] for k in LISTS}
    for r in rows:
        if is_completed(r):
            continue
        try:
            mod = derive(r)
            which = list_of(mod, viewer, meta_of(r))
        except Exception:  # noqa: BLE001
            mod, which = _model.Model(_model.ALIVE), ""
        if not which:
            mod, which = _model.Model(_model.ALIVE), AGENTS
        out[which].append((r, mod))
    return out


def unattended(item: dict[str, Any], now: float) -> bool:
    """Is nobody working on this agent's item? Its row reads "idle over 1 h" (model/last_activity.py `red`, the reading that paints the pill; a parked item draws none) and no step status in progress says a
    build subagent is on it (audit/silence.py `subagent_running`, what the idle hand-over asks). An item with no activity record carries no mark."""
    if item.get("status") != "open" or _wt.is_parked(item) or not _lastact.red(item, now):
        return False
    from stackshot.audit import silence as _silence  # noqa: PLC0415  (the audit's modules: not loaded for a row that is not red)
    return not _silence.subagent_running(item, now)


def split_idle(lists: dict[str, list], now: float, releasing: Callable[[], set]) -> dict[str, list]:
    """The sorted lists with the unattended rows of AGENTS in a list of their own, IDLE, which follows AGENTS; each keeps the order it came in. A row whose release is in the queue stays in AGENTS: a running
    release is work (Board.home_lists moves it on to Queued for release). `releasing()`: the ids of those rows, asked only when some row is unattended."""
    out: dict[str, list] = {}
    for name, pairs in lists.items():
        out[name] = pairs
        if name == AGENTS:
            flags = [unattended(r, now) for r, _m in pairs]
            if any(flags):
                queued = releasing()
                flags = [f and r["gid"] not in queued for (r, _m), f in zip(pairs, flags, strict=True)]
            out[AGENTS] = [p for p, f in zip(pairs, flags, strict=True) if not f]
            out[IDLE] = [p for p, f in zip(pairs, flags, strict=True) if f]
    return out


def sort_your_move(pairs: list[tuple[dict[str, Any], "_model.Model"]], tie: Callable[[dict[str, Any]], Any], same: Callable[[Any, Any], bool] | None = None) -> list[tuple[dict[str, Any], "_model.Model"]]:
    """Oldest first: the item that has been his longest leads. `tie` orders items of one age (the board's due-date order)."""
    kw = {"same": same} if same else {}
    return sorted(pairs, key=lambda p: (since(p[0], p[1], **kw), tie(p[0])))


def sort_agents(pairs: list[tuple[dict[str, Any], "_model.Model"]], tie: Callable[[dict[str, Any]], Any],
                same: Callable[[Any, Any], bool] | None = None) -> list[tuple[dict[str, Any], "_model.Model"]]:
    """Oldest first by the time the row shows (`since`, the same call the row's age is drawn from, so a bare confirm, which moves `confirmed` and leaves the state clock and a hand-off alone, never moves a row):
    the item that has been in its state longest leads. The mover is on the row and does not sort. `tie` orders items of one age (the board's due-date order, then machine and number)."""
    kw = {"same": same} if same else {}
    return sorted(pairs, key=lambda p: (since(p[0], p[1], **kw), tie(p[0])))


def sort_waiting(pairs: list[tuple[dict[str, Any], "_model.Model"]], tie: Callable[[dict[str, Any]], Any],
                 same: Callable[[Any, Any], bool] | None = None) -> list[tuple[dict[str, Any], "_model.Model"]]:
    """By end date, the soonest first; a wait with no date last. Ahead of them, on a member's Home, the other members' moves (the alive rows classify put here), oldest first as their own Your
    move lists them."""
    theirs = sort_your_move([p for p in pairs if p[1].state == _model.ALIVE], tie, same)
    return theirs + sorted((p for p in pairs if p[1].state != _model.ALIVE), key=lambda p: (end_epoch(p[1]), tie(p[0])))


_NOT_OWN_WORDS = re.compile(r'`[^`\n]*`|\]\([^)\s]*\)|https?://\S+|"[^"\n]*"|\u201c[^\u201d\n]*\u201d')      # code, a link's address and quoted words say nothing about a sentence's language
_HANGUL = re.compile("[%s-%s]" % (chr(0xAC00), chr(0xD7A3)))


def sentence_language(line: str) -> str | None:
    """The language of the step line's own words, "ko" or "en"; None when it has none once the code, links and quoted words are out (commands alone, or joined by "and" / "then"). A `<name>: ` opener that names a member or a session is not part of the sentence."""
    line = _actors.drop_opener(line)
    if _members.is_member(_steps.opener(line)):
        line = _steps.strip_owner(line)
    own = _NOT_OWN_WORDS.sub(" ", line)
    if _sc._SEP_ONLY.match(own):
        return None
    if _HANGUL.search(own):
        return "ko"
    return "en" if re.search(r"[A-Za-z]", own) else None


def box_words_for(line: str) -> Callable[[str, int, int], str]:
    """What `line` says where a command or a paste value was lifted into a copy box, for _sc.split_spans and copyables: "the command below" for the only box of the line, "command 2 below" for the second of several. The words
    are the catalog's in the sentence's own language, so the line reads in one language; a line with no words of its own takes the page's. Drawn, never stored. Buttons and box labels stay in the page's language."""
    lang = sentence_language(line)

    def words(kind: str, n: int, total: int) -> str:
        one = total == 1
        with _i18n.use(lang or _i18n.current()):
            if kind == "value":
                return _i18n.t("home.value_below") if one else _i18n.t("home.value_n_below", n=n)
            return _i18n.t("home.cmd_below") if one else _i18n.t("home.cmd_n_below", n=n)
    return words


def copyables(step: str) -> tuple[str, list[str]]:
    """(the step's text, the blocks to copy) for a step only the owner takes: each backticked box (a span _sc.span_kind reads as a command, a flag, an assignment, a path separator, a cmdlet or a known command name, or as a value to paste, a URL,
    an address, a path, an id he is told to paste; a label, a name to click or a lone word stays inline) leaves the line for a block of its own, the text saying "the command below" or "the value below".
    With no box the text comes back whole and no block: a link stays in the line, drawn as a link like any other. The text is returned with its markdown as written."""
    boxes = [(m, k) for m in re.finditer(r"`([^`\n]+)`", step) if (k := _sc.span_kind(m.group(1), step[:m.start()], step[m.end():])) in ("command", "value")]
    if not boxes:
        return step, []
    marks = {m.start(): (k, n) for n, (m, k) in enumerate(boxes, 1)}
    word = box_words_for(step)
    text = re.sub(r"`([^`\n]+)`", lambda m: word(*marks[m.start()], len(boxes)) if m.start() in marks else m.group(0), step)
    return text, [_sc.boxed(m.group(1), k) for m, k in boxes]
