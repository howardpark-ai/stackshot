"""model_guards.py — the write guards of the item model (the design: docs/design, sections 1, 3, 4 and 6, layer 1).

model.py gave an item its model fields and a pure reading of them. This module judges a write by that reading: `check` says what a create or update would leave
wrong on an item, and the server refuses the write with those sentences (service/gates.py `gate_model`); `report` runs the same judgement over the items already in the store and
only counts, so the owner and the audit can see what the guards would refuse on today's board before the migration moves it. Pure of the server (it reads model.py, states.py and
waiting.py, and the session registry, the fleet heartbeats and the project registry through the same modules the server uses), so the server, tools/model_guard_report.py and
the tests share one copy.

The guards, each a key of GUARDS (a guard's finder and refusal sentences are its row of `rules`; next_defers, work_wait and the CALLED rows of the gates, rows too, are not in GUARDS: the report does not count them):
  mover          an alive item names a mover who is the owner, a live session or the project's background agent (model.derive's defaults fill an unnamed one)
  wait_input     a wait names its input: a time its wake, an anchor the anchor and the event, an item the items it waits after, a relay the event, an event wait the fleet event (event_waits.py)
  post_wake      …and a post-wake mover who passes the same test as a mover (defaults count)
  snooze         a time wait (a hold with a wake) carries the owner's words (cap_ok with a quote that parks, waits, says until or names a date) or a real date (wait_basis)
  filler         TBD, TBC, TBA, "?", dashes and "to be determined" are refused in goal, next, ask and wait_event
  no_end         a wait has an end: a relay's ask_by, an anchor's, an item's or an event's ask_by (or its backstop wake); a time wait's end is its wake. An ask_by stored with no wait_kind is no end (no watcher and
                 no wake pass reads it), except on an update that sets nothing of the wait (WAIT_SETTING): an old item's wait never blocks an unrelated write
  decision_hold  needs decision together with a hold (a call for later is parked as a hold with a session in needs and him as the mover: the ask and options stay and come back at the date)
  mover_state    an agent stored as mover on an item in the owner's state (your-step, your-call, needs decision): he is its mover; the agent goes in `then`
  owner_mover   an alive item whose mover is the owner but which is not in his state: not your-step with a step, not your-call or needs decision (the ask is the ask rule's: [ask] refuse_after); the mirror of mover_state
  second_mover   more than one mover in needs (two sessions, or decision plus a session): the post-answer mover goes in `then`   [config: [model] one_mover]
  next_unnamed   every next line starts `<name>: `: any name passes (the owner, a session, the background agent or an outside party); a bare `- ` or numbered line under a named step is its sub-line. Who may be named is next_rules.unnamed's (N1),
                 which a session's write through the create and update tools meets first, with its own refusal; this guard still judges what N1 does not: the writes of scripts and of the server, and the report
  next_windows   a next line that starts with the owner's name (`<owner>:`, `<alias>:`, `you:`, "the owner to …") and asks him to run something (a run cue such as run, type, execute, enter, or a place phrase such as
                 "In PowerShell:") passes the same command check as the step (step_commands.command_problem): a command is in backticks or a fence, a command bash for the host is written
                 `ssh -t <host> '<command>'`, a shell command says where it runs (PowerShell); with [steps] owner_shell = "sala-shell" a command is bash as typed in sala's Shell or `ssh <host> '<command>'`, no place is
                 asked for, and a PowerShell or Windows-only command outside ssh is refused; a `! ` line (pane form) is refused whatever the line says. A line that only mentions a command, and lines for other sessions, are not judged; only the lines a write sets are
  paste_unboxed  a next line that starts with the owner's name and tells him to paste, enter or type a value (a URL, an address, a path or an id) written bare, outside backticks: the board draws a value alone in backticks in a copy box
                 (step_commands.span_kind), so the line is refused with "put the value alone in backticks so it shows as a copy box". A value already in backticks, a line with no such verb, a name to click and lines for other
                 sessions are not judged; only the lines a write sets (`windows_text`), so a line already stored never holds up a read or an unrelated update (the report counts it)
  next_wait      on an alive item a next line that reads as a wait (the precise list: wait for/on/until, waits for, waiting, blocked on/by, until <date or item>, until X merges/releases,
                 after X merges/releases, once X lands/merges/replies, on hold, and the instance's own [keywords.model_guards] wait_words) is refused; a negation passes; the broad list (when, once, after, until) is accepted and flagged (nothing is stored: audit_checks.wait_words reads the words from next)
  work_wait      on an alive item a step status line (the update tool's `work`, not one marked done) that reads as a wait: the precise list of next_wait plus reads_as_wait ("waits for Tue records", "in the morning", "once the run finishes"); the same refusal and the same way out (set the wait, or write the line as what is done now). A builder waiting on its own CI or tests is work in hand. Only the line the write sets is judged; the audit's reads-as-wait finding reads a stored line, which is never rewritten
  next_defers    a next line that defers on another open item in words (once / after / when / until / before, then a board#N) while `after` does not name that item: nothing would wake the mover when it
                 closes. Only the lines the write sets are judged (`defers_text`); the report and the brief do not count it
  alarm          an alarming word (the words in `ALARM`) in subject, ask or next, with the everyday word to use
  description    a description that is one thick block (a paragraph over 300 characters, or over 400 characters with no bullet): short `- ` bullets, one line each. Fenced code and
                 `>` quotes do not count. The server notes it in the reply, or refuses it: [model] description_guard = "note" | "refuse"

When a guard runs: a guard on a field runs when the write sets that field or creates the item; the state invariants (mover, wait_input, post_wake, snooze, no_end,
decision_hold, second_mover) run when the write creates the item or sets any field that defines the state or the wait (STATE_FIELDS). An old item's untouched fields never block
an unrelated update. A close is never judged. `touched=None` means every field is judged: a create, and the report."""
from __future__ import annotations

import json
import re
import time
from dataclasses import dataclass, field
from typing import Any, Callable, Iterator, NamedTuple

from stackshot.anchors import anchors as _anc
from stackshot.anchors import anchor_scope as _ascope   # which anchors count for an item: from every project's page
from stackshot.waits import event_waits as _ew
from stackshot.core import config as _cfg
from stackshot.github import ghsync as _gh
from stackshot.core import members as _members
from stackshot.fleet import fleet as _fleet
from stackshot.model import line_forms as _forms
from stackshot.model import model as _model
from stackshot.fleet import sessions_registry as _sr
from stackshot.fleet import vm_sessions as _vm
from stackshot.model import states as _states
from stackshot.model import step_commands as _sc
from stackshot.waits import waiting as _wt
from stackshot.core.text import one_line as clean
from stackshot.model.item import is_completed, is_open, meta_of

GUARDS = ("mover", "wait_input", "post_wake", "snooze", "filler", "no_end", "decision_hold", "mover_state", "owner_mover", "second_mover", "next_unnamed", "next_wait", "next_windows", "paste_unboxed", "alarm", "description")
LABELS = {"mover": "mover", "wait_input": "wait input", "post_wake": "post-wake mover", "snooze": "snooze", "filler": "filler", "no_end": "wait with no end",
          "decision_hold": "decision that is parked", "mover_state": "agent mover on his state", "owner_mover": f"{_cfg.owner()} as mover with no step or ask", "second_mover": "second mover", "next_unnamed": "next line with no name", "next_wait": "wait in next", "next_windows": "his next line with a command that is not in backticks, does not say where it runs, runs on the wrong machine or is a `! ` line", "paste_unboxed": "his next line with a value to paste that is not alone in backticks", "alarm": "alarming word", "description": "description not in bullets"}
CLOSED_NO_OUTCOME = "closed_no_outcome"
STATE_FIELDS = frozenset({"needs", "hold", "wake", "after", "state", "mover", "then", "wait_kind", "wait_anchor", "wait_event", "ask_by", "cap_ok", "wait_basis", "waits", "wait_mode"})
WAIT_SETTING = STATE_FIELDS - {"mover", "then", "cap_ok"}      # the fields that make or restate a wait: an update that sets none of them leaves an old ask_by with no kind standing as the wait's end (no_end)
FIELD_GUARDS = frozenset({"subject", "goal", "next", "ask", "wait_event", "description"})       # the fields a text guard reads


@dataclass(frozen=True)
class Problem:
    """One thing a write would leave wrong: the guard that found it and its refusal sentence (what is wrong, and the fix)."""
    key: str
    text: str
    field: str = ""          # the field a text guard read (goal, next, ask, wait_event): one guard says it of several, and a filter drops it for one field


# ---------------------------------------------------------------------------------------------------------------- the words
_CODE_RX = re.compile(r"`[^`\n]*`|https?://\S+|\]\([^)\s]*\)")


def _plain(text: str) -> str:
    """The text with code spans and links blanked, so a command or a URL is not read as prose."""
    blank = lambda m: re.sub(r"[^\n]", " ", m.group(0))
    return _CODE_RX.sub(lambda m: " " * len(m.group(0)), _forms.BLOCK_RX.sub(blank, str(text or "")))


_FILLER_WORD_RX = re.compile(r"(?:tbd|tbc|tba|to be (?:determined|decided|confirmed|announced|defined))", re.I)


def is_filler(text: Any) -> bool:
    """Is this value only a placeholder: TBD, TBC, TBA, "to be determined", "?", "...", a dash. A sentence that merely contains one is not."""
    t = clean(text)
    if not t:
        return False
    if not re.search(r"\w", t):                       # only punctuation: "?", "—", "...", "…"
        return True
    return bool(_FILLER_WORD_RX.fullmatch(t.strip(" .!;:,()[]<>*_`\"'")))


def _line_content(line: str) -> str:
    """A next line without its list marker, its bold marks and its `<name>:` opener."""
    c = _forms.MARK_RX.sub("", line.strip().replace("**", ""))
    m = _forms.NAME_RX.match(c)
    return c[m.end():].strip() if m else c


_BARE_RX = re.compile(r"^\s*(?:[-*+•]|\d+[.)])\s+\S")      # a bullet or numbered line (a sub-line when a named step stands above it)
# Labels that open a line the way a name would but name nobody: a status or a note is not an actor. Used by the write checks only (next_rules.unnamed, the next_unnamed guard);
# a line already stored is read as it is (steps.opener), so no stored step changes hands.
NOT_ACTORS = frozenset({"status", "note", "notes", "result", "results", "progress", "update", "updates", "done", "summary", "fyi", "blocked", "todo", "to do", "tbd", "n/a"})
_NOSPACE_RX = re.compile("^" + _cfg.actor_name() + r":(?P<rest>[^\s/:]\S*)")


def not_actor(name: Any) -> bool:
    """Is the opener a label (`Status`, `Note`, `Result`) and no one who can take a step? Write checks only."""
    return str(name or "").strip().lower() in NOT_ACTORS


def line_hint(line: Any) -> str:
    """Why a next line that names no one was refused, in one clause the refusal can add ("" when the line is just bare): a label such as `Status:` is not an actor; a missing space after the colon
    (`my-agent:do`) hides the name. A `://` link is no opener."""
    c = _forms.MARK_RX.sub("", str(line or "").strip().replace("**", ""))
    m = _forms.NAME_RX.match(c)
    if m and not_actor(m.group("name")):
        return f"`{m.group('name')}:` is a label, not someone who takes the step: name the actor first (the step's result belongs on the project page)"
    m = _NOSPACE_RX.match(c)
    if m and not_actor(m.group("name")):
        return f"`{m.group('name')}:` is a label, not someone who takes the step: name the actor first (the step's result belongs on the project page)"
    if m:
        return f"put a space after the colon (`{m.group('name')}: {m.group('rest')} …`): the name is read only when a space follows it"
    return ""


def filler_in(field_name: str, text: Any) -> str:
    """The placeholder this field holds ("" when none). goal and wait_event are one value; a next line is judged after its `<name>:` opener; an ask by its `·` parts."""
    t = str(text or "")
    if field_name == "next":
        for ln in t.splitlines():
            if ln.strip() and is_filler(_line_content(ln)):
                return clean(ln)
        return ""
    if field_name == "ask":
        for part in clean(t).split("·"):
            body = re.sub(r"^\s*[A-Za-z][A-Za-z ]{0,14}:\s*", "", part)
            if is_filler(body):
                return clean(part)
        return ""
    return clean(t) if is_filler(t) else ""


ALARM = {"leak": "leftover files", "breach": "access problem", "exposed": "visible", "quota": "limit or disk space", "credential": "sign-in", "kill": "stop"}
_ALARM_RX = re.compile(r"\b(leak(?:s|ed|ing)?|breach(?:es|ed|ing)?|exposed|quotas?|credentials?|kill(?:s|ed|ing)?)\b", re.I)


def alarm_in(text: Any) -> tuple[str, str]:
    """(the alarming word, the everyday word to write instead) the text uses, ("", "") when none. Code spans and links are not prose and are left out."""
    m = _ALARM_RX.search(_plain(text))
    if not m:
        return "", ""
    w = m.group(1)
    low = w.lower()
    for stem, repl in ALARM.items():
        if low.startswith(stem):
            if stem == "kill" and low != "kill":
                repl = {"killed": "stopped", "killing": "stopping", "kills": "stops"}.get(low, repl)
            return w, repl
    return w, ""


_MONTH = r"(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|jul(?:y)?|aug(?:ust)?|sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)"
_WEEKDAY = r"(?:mon(?:day)?|tue(?:s(?:day)?)?|wed(?:nesday)?|thu(?:r(?:s(?:day)?)?)?|fri(?:day)?|sat(?:urday)?|sun(?:day)?)"      # the names and their abbreviations only: never monitor, thumbs, satisfied, money, thus
_DATE = (rf"(?:\d{{4}}-\d{{2}}-\d{{2}}|{_MONTH}\.?\s+\d{{1,2}}(?:st|nd|rd|th)?\b|\d{{1,2}}(?:st|nd|rd|th)?\s+{_MONTH}\b|\b{_WEEKDAY}\b|"
         rf"tomorrow|next\s+(?:week|month)|<B>#\d+|#\d+)")
_ONCE = r"(?<!\bat\s)\bonce\b"      # "at once" means immediately, so it waits for nothing
_PRECISE: tuple[tuple[str, Any], ...] = (
    ("wait for / on / until", re.compile(r"\bwait\s+(?:for|on|until|till)\b|\bwait(?:s|ed)\s+(?:on|until|till)\b", re.I)),      # "waits for" is below: a verb of code and tests as often as of a person, so it has an entry of its own
    ("waiting on / for / until / to hear", re.compile(r"\bwaiting\s+(?:on|for|until|till|to\s+hear)\b", re.I)),
    ("waits for", re.compile(r"(?:^|[.;:,]\s*|\b(?:(?:this|the|that)\s+(?:item|step|work|task|change|pr|pull request)|(?:pr|pull request)\s*#?\d+|[\w.-]+#\d+)\s+)waits\s+for\b", re.I)),      # the 3rd-person verb, only when an item, a step, a pull request or a named PR is its subject ("this item waits for PR 12", "PR 12 waits for the freeze") or it opens a clause ("worker: waits for the freeze"): a bare "it", "that", "this", "he" or "she" is not enough ("make sure it waits for the lock", "a test that waits for the timer" are code). "waits on / until" are above. A code span is not read (_plain)
    ("until X merges / releases", re.compile(r"\b(?:until|till)\s+(?:(?:the|this|that|its|our)\s+)?(?:(?:pr|pull request)\s*#?\d*|release|merge|item|step|change|[\w./-]*#\d+)\b[^.\n]{0,30}?\b(?:merges|releases|(?:is|are|gets?|has\s+been)\s+(?:merged|released))\b", re.I)),      # X is a PR, a release, a merge or an item ("until PR 12 merges", "until the release releases"), not any noun: "run the job until the lock releases" is code
    ("after X merges / releases", re.compile(r"\bafter\s+(?:(?:the|this|that|its|our)\s+)?(?:(?:pr|pull request)\s*#?\d*|release|merge|item|step|change|[\w./-]*#\d+)\b[^.\n]{0,30}?\b(?:merges|releases|(?:is|are|gets?|has\s+been)\s+(?:merged|released))\b", re.I)),
    ("blocked on / by", re.compile(r"\bblocked\s+(?:on|by)\b", re.I)),
    ("until a date or item", _gh.NamedRx(rf"\b(?:until|till)\s+{_DATE}", re.I)),
    ("once X lands / merges / replies", re.compile(_ONCE + r"[^.\n]{0,80}?\b(?:lands?|landed|merges?|merged|replies|replied|reply)\b", re.I)),
    ("\"on hold\" in next", re.compile(r"\bon\s+hold\b", re.I)),
)


def _precise() -> "tuple[tuple[str, re.Pattern[str]], ...]":
    """The precise wait patterns, with the instance's own wait words ([keywords.model_guards] wait_words) as one more."""
    extra = _cfg.kw_alt("model_guards", "wait_words")
    return _PRECISE + ((("wait word (configured)", _cfg.kw_rx("mg.wait", lambda a: a, (("model_guards", "wait_words"),), re.I)),) if extra else ())
_BROAD = (("when", re.compile(r"\bwhen\b", re.I)), ("once", re.compile(_ONCE, re.I)), ("after", re.compile(r"\bafter\b", re.I)), ("until", re.compile(r"\b(?:until|till)\b", re.I)))
_NEG_RX = re.compile(r"\b(?:no|not|never|without|nothing|none|nor|cannot)\b|n't\b|\b(?:can't|cant|don't|dont|doesn't|isn't|aren't|won't)\b", re.I)
_NEG_WINDOW = 4          # words before the match that may carry the negation ("no need to wait for", "not blocked on")
_CLAUSE_RX = re.compile(r"[,;:.]|\sbut\s", re.I)
_ASIDE_ONLY = ("until a date or item", "once X lands / merges / replies", "until X merges / releases", "after X merges / releases")      # the patterns a parenthesised aside does not trigger ("(the free trial keeps running until Mar 20th)")


def _negated(plain: str, start: int) -> bool:
    """A negation within four words before the match, in the same clause: a comma, semicolon, colon, full stop or " but " ends the reach of one ("no change needed, wait for CI")."""
    before = _CLAUSE_RX.split(plain[:start])[-1].split()[-_NEG_WINDOW:]
    return bool(_NEG_RX.search(" ".join(before)))


def _unaside(plain: str) -> str:
    """The text with every parenthesised span blanked (same length), for the patterns an aside does not trigger."""
    prev = None
    while prev != plain:
        prev = plain
        plain = re.sub(r"\([^()]*\)", lambda m: " " * len(m.group(0)), plain)
    return plain


def wait_lines(text: Any, own_step: Any = "") -> tuple[list[tuple[str, str]], list[str]]:
    """What a next text says about waiting: ([(the line, the precise pattern it matched)], the broad words found in lines the precise list did not catch). A negation before the
    match ("no waiting for a slot", "not blocked on") passes it; a code span or a link is not read. Lines the server appends in parentheses are not read. `own_step` is the item's
    `metadata.owner_step`, the line the server made from the ask or the step for the owner (owner_steps): that line is the owner's step on a question put to him, never a wait a mover
    parks, so it is not read ("Decide: which address to give until Dec 6th" makes the line `<owner>: which address to give until Dec 6th`). A `<owner>:` line a session wrote is read as any other."""
    hits: list[tuple[str, str]] = []
    broad: list[str] = []
    from stackshot.model import owner_steps as _os      # noqa: PLC0415  (owner_steps reaches this module through nextlines)
    for raw in _forms.BLOCK_RX.sub(lambda m: re.sub(r"[^\n]", " ", m.group(0)), str(text or "")).splitlines():      # a fenced block is code, not a line of next
        line = clean(raw)
        if not line or line.startswith("(") or _forms.MARK_RX.sub("", line).startswith("("):
            continue
        if own_step and _os.same_line(line, own_step):
            continue
        plain = _plain(line)
        hit = ""
        bare = _unaside(plain)
        for name, rx in _precise():
            for m in rx.finditer(bare if name in _ASIDE_ONLY else plain):
                if not _negated(bare if name in _ASIDE_ONLY else plain, m.start()):
                    hit = name
                    break
            if hit:
                break
        if hit:
            hits.append((line, hit))
            continue
        for name, rx in _BROAD:
            if any(not _negated(plain, m.start()) for m in rx.finditer(plain)) and name not in broad:
                broad.append(name)
    return hits, broad


# ---------------------------------------------------------------------------------------------------------------- a doing item whose words are a wait
# A valid reason to wait on an item does not warrant marking it as on agent and letting it sit there for hours: it should be marked waiting.
# The words of a wait on a time or an event, read in a line of next of an item that ends a write in the state doing. They are a note on the reply, never a refusal.
_WHEN = (rf"(?:\d{{1,2}}:\d{{2}}|\d{{1,2}}\s*(?:am|pm)\b|\d{{4}}-\d{{2}}-\d{{2}}|{_MONTH}\.?\s+\d|tomorrow|tonight|midnight|noon|(?:the\s+)?(?:morning|evening)\b|{_WEEKDAY}\b)")      # a time or a day: what makes until / waiting on a wait on a time (a builder's wait on its own CI or review is work in hand)
_RUN_NOUN = r"(?:run|runs|batch|job|timer|cron|tick)"
_DOING_WAIT: tuple[tuple[str, "re.Pattern[str]"], ...] = (
    ("overnight", re.compile(r"\bovernight\b", re.I)),
    ("in the morning", re.compile(r"\bin\s+the\s+(?:morning|evening)\b", re.I)),
    ("tomorrow / tonight", re.compile(r"\b(?:until|till|by)\s+(?:tomorrow|tonight)\b|\b(?:tomorrow|tonight)\s+(?:morning|evening|night|at\s+\d)|\b(?:ends?|ending|runs?|finish(?:es)?|lands?|completes?|due|ready)\s+(?:tomorrow|tonight)\b|\b(?:tomorrow|tonight)'s\s+" + _RUN_NOUN + r"\b", re.I)),
    ("nightly / next run", re.compile(r"\bnightly\b|\bnext\s+(?:run|runs|tick|cycle|night|batch)\b", re.I)),
    ("once / after the run", re.compile(r"\b(?:once|when|after)\s+(?:the|its|their|this|that)\s+(?:(?!(?:test|tests|ci|build|suite|review)\b)\w+\s+){0,2}?" + _RUN_NOUN + r"\b", re.I)),
    ("until a time or day", re.compile(rf"\b(?:until|till)\s+(?:the\s+|a\s+|an\s+|its\s+)?{_WHEN}", re.I)),
    ("waiting on a time or day", re.compile(rf"\bwait(?:s|ing|ed)?\s+(?:for|on)\s+(?:the\s+|a\s+|an\s+|its\s+)?{_WHEN}", re.I)),
)


def _doing_wait() -> "tuple[tuple[str, re.Pattern[str]], ...]":
    """_DOING_WAIT, with the instance's own words for overnight ([keywords.model_guards] overnight_words) added to its first pattern."""
    extra = _cfg.kw_alt("model_guards", "overnight_words")
    if not extra:
        return _DOING_WAIT
    return (("overnight", _cfg.kw_rx("mg.overnight", lambda a: r"\bovernight\b" + _cfg.kw_pipe(a), (("model_guards", "overnight_words"),), re.I)),) + _DOING_WAIT[1:]


def reads_as_wait(text: Any) -> str:
    """The name of the first pattern by which this text (a line of next) reads as a wait on a time or an event rather than work in hand ("ends overnight",
    "in the morning", "once the run finishes", "until 09:00", "waiting on the 09:00 timer", "nightly"), else "". until and waiting on count only with a time or a day after them. A negation
    before the match ("no need to wait for") passes it; a code span or a link is not read. The wording of work in hand matches none: building, running tests until green, reviewing, a release
    running, a builder waiting on its own CI or review, "preparing tomorrow's demo"."""
    for raw in _forms.BLOCK_RX.sub(lambda m: re.sub(r"[^\n]", " ", m.group(0)), str(text or "")).splitlines():
        plain = _plain(clean(raw))
        for name, rx in _doing_wait():
            if any(not _negated(plain, m.start()) for m in rx.finditer(plain)):
                return name
    return ""


def work_wait(text: Any) -> "tuple[str, str]":
    """(the line, the pattern) of the first line of a step status (`work`) that reads as a wait, else ("", ""). A status line says what is done now, as a line of next says the action taken now, so it is read with both
    wait readings: the precise list of next (wait_lines: wait for/on/until, blocked on, until a date, once X lands, and the instance's own wait words) and reads_as_wait (a wait on a time or an event: "in the morning",
    "once the run finishes", "waits for Tue records"). A builder waiting on its own CI, tests or review is work in hand under both (the precise list's hit is let go when the line names its own CI)."""
    for raw in _forms.BLOCK_RX.sub(lambda m: re.sub(r"[^\n]", " ", m.group(0)), str(text or "")).splitlines():
        line = clean(raw)
        if not line:
            continue
        hits, _broad = wait_lines(line)
        if hits and not _OWN_CI_RX.search(line):
            return hits[0]
        why = reads_as_wait(line)
        if why:
            return line, why
    return "", ""


# ---------------------------------------------------------------------------------------------------------------- a bare date whose next waits for that date
# "Work moving in real time is on agent, however long it takes. A wait-and-see window the work itself needs is waiting (parked)." A bare date is a wait until it outside a hand-off (the board lists the
# item as waiting); a wake the item still carries as one (a hand-off's backstop, or one stored before `until`) leaves it on agent, and when the item's next says the work waits for that date, the window
# is a park. A note on the reply, never a refusal.
_WINDOW_WORDS = r"(?:after|once|wait(?:s|ing|ed)?|until|till|collect(?:s|ing|ed)?|soak(?:s|ing|ed)?|then\s+review)"
_DURATION = r"for\s+\d+\s+(?:more\s+)?(?:hours?|days?|weeks?|nights?)"
_DAY_NAMES = ("mon(?:day)?", "tue(?:s(?:day)?)?", "wed(?:nesday)?", "thu(?:r(?:s(?:day)?)?)?", "fri(?:day)?", "sat(?:urday)?", "sun(?:day)?")
_MONTH_NAMES = ("jan(?:uary)?", "feb(?:ruary)?", "mar(?:ch)?", "apr(?:il)?", "may", "jun(?:e)?", "jul(?:y)?", "aug(?:ust)?", "sep(?:t(?:ember)?)?", "oct(?:ober)?", "nov(?:ember)?", "dec(?:ember)?")
_NOT_A_WAIT = r"(?!(?:due|by|before|deadline)\b)"      # "after review due 2099-03-02" is a deadline, not a wait for the day


def _wake_date_alts(d: Any) -> str:
    """The ways a line can write the day `d` (a date), as regex alternatives: 2099-03-02, Mar 2 / March 2nd, 2 Mar / 2nd of March, 3/2, each with a leading word boundary."""
    mon, day, ord_ = _MONTH_NAMES[d.month - 1], f"0?{d.day}", r"(?:st|nd|rd|th)?"
    return "|".join(f"(?:{f})" for f in (rf"\b{re.escape(d.isoformat())}(?!\d)", rf"\b{mon}\.?\s+{day}{ord_}\b", rf"\b{day}{ord_}\s+(?:of\s+)?{mon}\b", rf"\b0?{d.month}/{day}\b"))


def _wake_window_rx(wake: Any) -> "re.Pattern[str] | None":
    """The ways a line of next can say the work waits for a wake's day, as one regex whose groups w1-w3 are the waiting word. None for a wake that is not YYYY-MM-DD[THH:MM].
    The day is its date, a month-day form (Mar 2, March 2nd, 2 Mar, 2nd of March) or 3/2, each with a leading word boundary, and it counts when
    a waiting word reaches it in the same clause: at most three words between, no comma, semicolon, colon or bracket, and none of due / by / before / deadline ("ship after review,
    due 2099-03-02" is a deadline). A weekday counts only right after the waiting word ("wait until Monday"), never as "demo on Monday". After a duration ("collect logs for 2 days,
    then review on Mar 2") the day may follow a comma."""
    import datetime as _dt
    try:
        d = _dt.date.fromisoformat(str(wake or "")[:10])
    except ValueError:
        return None
    date = _wake_date_alts(d)
    gap = rf"(?:\s+{_NOT_A_WAIT}[\w'-]+){{0,3}}"
    near = rf"\b(?P<w1>{_WINDOW_WORDS}){gap}\s+(?:on\s+)?(?:{date})"
    weekday = rf"\b(?P<w2>{_WINDOW_WORDS})\s+(?:on\s+)?(?:the\s+)?(?:{_DAY_NAMES[d.weekday()]})\b"
    after_duration = rf"\b(?P<w3>{_DURATION})\b[^;:()\n]{{0,60}}?(?:{date})"
    return re.compile("|".join((near, weekday, after_duration)), re.I)


def _window_hit(text: Any, wake: Any) -> "tuple[str, str]":
    """(the first line of `text` that says the work waits for the wake's own day, its waiting word) or ("", "")."""
    rx = _wake_window_rx(wake)
    if rx is None:
        return "", ""
    for raw in _forms.BLOCK_RX.sub(lambda m: re.sub(r"[^\n]", " ", m.group(0)), str(text or "")).splitlines():
        line = clean(raw)
        if not line or line.startswith("(") or _forms.MARK_RX.sub("", line).startswith("("):
            continue
        plain = _plain(line)
        for m in rx.finditer(plain):
            k = next(k for k in ("w1", "w2", "w3") if m.group(k))
            if not _negated(plain, m.start(k)):
                return line, clean(m.group(k)).lower()
    return "", ""


def reads_as_window(text: Any, wake: Any) -> str:
    """The waiting word of the first line of next that says the work waits for the wake's own day ("collect logs until 2099-03-02, then review", "after Mon Mar 2nd", "soak for 3 days, check Mar 2",
    "wait until Monday"; the rules for how near the day must be are in _wake_window_rx), else "". A negation before the word ("no need to wait") passes it; a code span, a link, a fenced block
    and the lines the server appends in parentheses are not read."""
    return _window_hit(text, wake)[1]


def window_line(text: Any, wake: Any) -> str:
    """The first line of `text` that says the work waits for the wake's own day (reads_as_window's line, not its word), else "": the wait reason a hold with a wake already carries in its words."""
    return _window_hit(text, wake)[0]


# ---------------------------------------------------------------------------------------------------------------- a bare date whose own step is timed
# The window note above reads a next that waits "until / after" the wake's day. Two more ways a mover's step waits and the item sits on agent with a wake alone: the step OPENS with a time at the
# wake's own hour or day ("at 03:00 install the config", "on Mar 3rd ...", "tomorrow at 9 ..."), or it starts on an outside event ("when the next release lands, check ...", "once the vendor
# replies ..."). Same kind of note on the reply, never a refusal; the server decides who the mover is and whether another party's step is in flight (service/wait_fixes._wake_step_note). A time or day
# in the middle of a step ("the cron runs at 03:00 daily; fix the script now", "schedule the job at 03:00") is the step's content, not its trigger, so only the opening phrase (or the one after "then") counts.
_TZ_OTHER = r"(?!\s*(?:utc|gmt|z)\b)"        # a time said in another zone than the instance's is not the wake's hour
def _zone_label() -> str:
    """The instance zone's own abbreviation(s) after a clock time ("at 03:00 CET"), optional: the wake's zone is the instance's."""
    return r"(?:\s*(?:" + "|".join(re.escape(x) for x in _cfg.tz_labels()) + r")(?![A-Za-z0-9]))?"


def _clock_pattern() -> str:
    return rf"(?:(?:at|@)\s*(?:(?P<h1>\d{{1,2}}):(?P<m1>\d{{2}})\s*(?P<a1>am|pm)?|(?P<h2>\d{{1,2}})\s*(?P<a2>am|pm))\b{_TZ_OTHER}{_zone_label()})"
_EVENT_OPEN_RX = re.compile(r"^(?:then[,\s]+)?(?P<w>when|whenever|once|as\s+soon\s+as|upon|after)\b", re.I)
_EVENT_VERB_RX = re.compile(r"\b(?:lands?|landed|ships?|shipped|merges?|merged|released|replies|replied|reply|responds?|responded|arrives?|arrived|publish(?:es|ed)?|approves?|approved|"
                            r"answers?|answered|comes?\s+out|is\s+(?:out|live|available|published|released|cut)|goes?\s+(?:live|out)|appears?|appeared|rolls?\s+out|announces?|announced|"
                            r"opens?|opened|signs?|signed|confirms?|confirmed|posted|expires?|rotates?)\b", re.I)
_EVENT_NEXT_RX = re.compile(r"^(?:then[,\s]+)?after\s+(?:the\s+)?next\s+(?:(?:minor|major|patch|stable|beta|new)\s+)?(?:releases?|versions?|deploy(?:ment)?s?|windows?|rollouts?|patch(?:es)?|updates?|tags?|cycles?|runs?\s+of\s+\S+)\b", re.I)
_OWN_CI_RX = re.compile(r"\b(?:tests?|ci|builds?|suites?|checks?|pipeline|lint)\b", re.I)      # a builder waiting on its own CI is work in hand, as in reads_as_wait
_SELF_RX = re.compile(r"\b(?:i|we|you|me|us|my|our|your)\b|\b(?:i'm|we're|you're)\b", re.I)    # a clause whose subject is the writer's own side is the mover's own action, not an outside event
_REPLY_RX = re.compile(r"\b(?:repl(?:y|ies|ied)|respond\w*|approv\w*|answer\w*|confirm\w*|sign(?:s|ed)?)\b", re.I)
_QUOTED_RX = re.compile(r"(?<!\w)'[^'\n]+'(?!\w)")
_ANY_DATE_RX = re.compile(r"^(?:on|until|till)\s+(?:\d{4}-\d{2}-\d{2}|[a-z]{3,9}\.?\s+\d{1,2}|\d{1,2}(?:st|nd|rd|th)?\s+(?:of\s+)?[a-z]{3,9}|\d{1,2}/\d{1,2})", re.I)
_CLAUSE_SPLIT_RX = re.compile(r"[,;:]")


def is_reply_trigger(phrase: Any) -> bool:
    """Does a phrase reads_as_timed_step returned name a reply, approval, answer or confirmation (a named party outside answering) as the trigger?"""
    return bool(_REPLY_RX.search(str(phrase or "")))


def _wake_parts(wake: Any) -> "tuple[Any, str] | None":
    """(the wake's date, its "HH:MM" or "") for a wake of YYYY-MM-DD[THH:MM], else None."""
    import datetime as _dt
    m = re.fullmatch(r"(\d{4}-\d{2}-\d{2})(?:[T ](\d{2}:\d{2}))?", str(wake or "").strip())
    if not m:
        return None
    try:
        return _dt.date.fromisoformat(m.group(1)), m.group(2) or ""
    except ValueError:
        return None


def _clock_value(m: "re.Match[str]") -> str:
    """The "HH:MM" (24-hour) of a _CLOCK match, "" for an hour that is no hour."""
    h, mi, ap = (m.group("h1"), m.group("m1"), m.group("a1")) if m.group("h1") else (m.group("h2"), "00", m.group("a2"))
    hh = int(h)
    if ap:
        if not 1 <= hh <= 12:
            return ""
        hh = hh % 12 + (12 if ap.lower() == "pm" else 0)
    return f"{hh:02d}:{mi}" if hh <= 23 and int(mi) <= 59 else ""


def _lead_time(plain: str, day: Any, hhmm: str, today: Any) -> str:
    """The time phrase that OPENS `plain` (a step without its opener), if it is the wake's: any run of "at <clock>", "on|until|after|once <the wake's day>" and "tomorrow [at …|morning …]",
    in either order. Every clock in the run must be the wake's own time of day (a wake with none matches no clock); "tomorrow" needs `today` and a wake the day after it; a run that is followed by
    another day ("at 03:00 on Mar 5th") does not match. "" when the text does not open with one."""
    import datetime as _dt
    wk, mon = "(?:" + "|".join(_DAY_NAMES) + ")", "(?:" + "|".join(_MONTH_NAMES) + ")"
    date = _wake_date_alts(day)
    day_rx = re.compile(rf"(?:(?:on|until|till|after|once)\s+(?:(?P<wd>{wk})\.?,?\s+)?(?:{date}))"                       # "on Mar 6th", "on Fri Mar 6th"
                        rf"|(?:on\s+(?P<wd2>{wk})\b(?!\.?,?\s+(?:\d|{mon}\b)))"                                             # "on Fri" alone, not "on Fri Mar 13th"
                        rf"|(?:(?:(?P<wd3>{wk})\.?,?\s+)?(?:{date})\s*:)", re.I)                                                # "Mar 6: run ...", "Fri Mar 6: run ..."
    wake_wd = day.strftime("%a").lower()
    in_week = today is None or 0 <= (day - today).days <= 6

    def day_match(rest: str) -> "re.Match[str] | None":
        m = day_rx.match(rest)
        if not m:
            return None
        named = m.group("wd") or m.group("wd3") or m.group("wd2")
        if named and named[:3].lower() != wake_wd:
            return None                                   # a weekday that is not the wake's
        if m.group("wd2") and not in_week:
            return None                                   # a bare weekday names the wake's day only within the week ahead
        return m
    tom_rx = re.compile(r"tomorrow(?=\s+(?:at\b|@|morning|afternoon|evening|night|noon|midnight))(?:\s+(?:morning|afternoon|evening|night|noon|midnight))?", re.I)
    clock_rx = re.compile(_clock_pattern(), re.I)
    bare_rx = re.compile(rf"(?:at|@)\s*(\d{{1,2}})\b(?![:/]|\s*(?:am|pm|min|minutes?|hours?|h|files?|times?)\b){_TZ_OTHER}{_zone_label()}", re.I)
    pos, got_clock, got_day = 0, [], False
    while True:
        rest = plain[pos:]
        skip = len(rest) - len(rest.lstrip(" ,"))
        rest = rest[skip:]
        if m := clock_rx.match(rest):
            got_clock.append(_clock_value(m))
        elif m := day_match(rest):
            got_day = True
        elif got_day and (m := bare_rx.match(rest)):          # "tomorrow at 9": a bare hour counts after a day word
            got_clock.append(f"{int(m.group(1)):02d}:00" if int(m.group(1)) <= 23 else "")
        elif m := tom_rx.match(rest):
            if today is None or day != today + _dt.timedelta(days=1):
                return ""
            got_day = True
        else:
            break
        pos += skip + m.end()
    if not got_clock and not got_day:
        return ""
    if any(c != hhmm for c in got_clock):
        return ""                                  # a written time that is not the wake's hour (or a wake with no time of day)
    if got_day and not got_clock and today is not None and day == today:
        return ""                                  # "on <today> run it" with the wake later today: it can run now, a clock time on today still counts
    if _ANY_DATE_RX.match(plain[pos:].lstrip(" ,")):
        return ""                                  # ... then on another day
    return clean(plain[:pos]).lower()


def reads_as_timed_step(text: Any, wake: Any, today: Any = None, dated_only: bool = False) -> str:
    """What makes this step (one line of next, its `<name>: ` opener already off) wait, as a short phrase, else "". The step must OPEN with it (or the phrase follows "then"):
    a time at the wake's own hour ("at 03:00 …" on a wake of ...T03:00; the wake needs a time of day, and a time said in UTC / GMT is not read), the wake's day ("on Mar 3rd", "on 2099-03-03",
    "after Mar 3rd"; by / before / due are no wait), or "tomorrow at …" / "tomorrow morning" (when `today`, a date, is given and the wake is the day after it); a written time must be the wake's
    time, and a day the wake's day. Or the step starts on an outside event: a trigger word (when, once, whenever, as soon as, upon, after) that opens the line and an event verb within its first
    clause ("when the next release lands, check …", "once the vendor replies …", with or without the comma), or "after the next release / version / deploy / window / run of <job>". Not read: a clause whose
    subject is you, I or we, or that is only a bare verb-noun ("upon merge"); a clause about tests, a build or CI (the builder's own wait); a negation before the word ("no need to wait"); a code
    span, a single-quoted span, a link or a fenced block. `dated_only` reads the time half alone (the wake's own hour or day), never the outside event, and only at the line's start, never after a \"then\" (\"build it now, then at 08:00 verify\" opens with work to do now). The wake's day is also \"on Fri Mar 6th\", \"on Fri\" (the wake's weekday within the week ahead) and \"Mar 6: …\"; a day-only step on today itself (the wake later today) is work to do now, no wait."""
    parts = _wake_parts(wake)
    if parts is None:
        return ""
    day, hhmm = parts
    first = next((ln for ln in _forms.BLOCK_RX.sub(lambda m: re.sub(r"[^\n]", " ", m.group(0)), str(text or "")).splitlines() if ln.strip()), "")
    plain = _forms.MARK_RX.sub("", _QUOTED_RX.sub(lambda m: " " * len(m.group(0)), _plain(clean(first))).replace("**", "")).strip()
    if not plain:
        return ""
    for st in [0] + ([] if dated_only else [m.end() for m in re.finditer(r"\bthen[,\s]+", plain, re.I)]):      # the step's start, and (the note's reading only) the text after each "then"
        if st and _negated(plain, st - 1):
            continue
        if why := _lead_time(plain[st:], day, hhmm, today):
            return why
    if dated_only:
        return ""
    return _opening_event(plain)


def _opening_event(plain: str) -> str:
    """The phrase by which a step (plain, its opener off) STARTS on an outside event ("when the next release lands", "after the next deploy"), else ""."""
    m = _EVENT_OPEN_RX.match(plain)
    if m and not _negated(plain, m.start("w")):
        nx = _EVENT_NEXT_RX.match(plain)
        if nx:
            return clean(plain[:nx.end()]).lower()
        clause = " ".join(_CLAUSE_SPLIT_RX.split(plain[m.end():], 1)[0].split()[:9])      # the first clause, up to nine words (a comma is optional)
        v = _EVENT_VERB_RX.search(clause)
        if v:
            head = clause[:v.end()]
            if len(head.split()) >= 2 and not _SELF_RX.search(head) and not _OWN_CI_RX.search(head):
                return clean(f"{m.group('w')} {head}").lower()
    return ""


# ---------------------------------------------------------------------------------------------------------------- a step that opens with a stated time
# An item on an agent with NO wake whose every open step only waits: "after 22:00, check and close". The wake-less twin of reads_as_timed_step: the step must OPEN with the time (after / at / until /
# till / once / from <clock>, a bare clock, or a date after after / until / till / once / on), in English or Korean, and the time must still be ahead (a time that passed today is work to do now).
# A time later in the step, or one after an action ("check the diff at 22:00"), is the step's content, not its trigger. A missed wait is fine, a false one is not.
_OPEN_CLOCK = r"(?:(?P<h1>\d{1,2}):(?P<m1>\d{2})\s*(?P<a1>am|pm)?|(?P<h2>\d{1,2})\s*(?P<a2>am|pm))(?![\w:])"
_OPEN_END = r"(?:\s+(?:kst|seoul))?\s*(?:,|[-–—](?=\s)|$)"      # what may follow the time: the instance's own zone word, then a comma, a dash or the end: any word straight after the time makes it the step's subject, not its trigger
_OPEN_CLOCK_RX = re.compile(rf"^(?:then[,\s]+)?(?:(?P<w>after|at|until|till|once|from)\s+|@\s*)(?:the\s+)?{_OPEN_CLOCK}(?P<end>{_OPEN_END})", re.I)
_OPEN_BARE_CLOCK_RX = re.compile(rf"^{_OPEN_CLOCK}\s*,", re.I)      # a bare clock opens a wait only before a comma ("22:05, check and close")
_OPEN_DATE_RX = re.compile(r"^(?:then[,\s]+)?(?:after|until|till|once|on)\s+(?:the\s+)?(?:(?:mon|tue|wed|thu|fri|sat|sun)[a-z]*\.?,?\s+)?", re.I)
_KO_CLOCK = r"(?:(?P<ap>\uC624\uC804|\uC624\uD6C4)\s*)?(?:(?P<kh>\d{1,2})\s*\uC2DC(?!\uAC04)(?:\s*(?P<km>\d{1,2})\s*\uBD84)?|(?P<ch>\d{1,2}):(?P<cm>\d{2})(?![\d:]))"
_KO_OPEN_RX = re.compile(rf"^{_KO_CLOCK}\s*(?:[\uAC00\uC774\uB294\uC740\uB3C4])?\s*(?:(?:\uC774\uD6C4|\uC9C0\uB09C\s*\uB4A4|\uB4A4)|\uAE4C\uC9C0\s*(?:\uB300\uAE30|\uAE30\uB2E4|\uBCF4\uB958))")      # the wait-end words ("after", "once past") after the time and its subject particle; "until" only with a waiting verb
_KO_NEGATION_RX = re.compile(r"\uB9D0\uACE0|\uC9C0\s*(?:\uB9D0|\uC54A|\uB9C8)")      # "do not wait, check now": the step says to act, not to wait


def _ko_hours(m: "re.Match[str]") -> "list[int]":
    """The 24-hour hours a Korean clock match can mean: the a.m. / p.m. marker settles it, a bare hour of 12 or less is ambiguous and gives both, [] for no hour."""
    h = int(m.group("kh") or m.group("ch"))
    mi = int(m.group("km") or m.group("cm") or 0)
    if h > 24 or mi > 59:
        return []
    if m.group("ap"):
        return [h % 12 + (12 if m.group("ap") == "\uC624\uD6C4" else 0)] if h <= 12 else []
    return [h, h + 12] if 1 <= h < 12 else [h % 24]


def _until_is_work(sep: str, tail: str) -> bool:
    """Is the step "until <time>, <something>" work done DURING the time ("until 22:00, keep polling the queue")? `sep` is what closed the opener's time (a comma, a dash or nothing), `tail` the rest of the step.
    It waits only when the step ends there, a dash closes it, or the words after the comma start with "then" ("until 22:00, then check and close"); the comma form with any other words is work.
    "after|at|from <time>, <work>" is not asked: that step does not start before the time."""
    return "," in sep and bool(tail.strip()) and not re.match(r"then\b", tail.strip(), re.I)


def reads_as_opening_wait(text: Any, now: Any) -> str:
    """What makes this step (one line of next, its `<name>: ` opener already off) wait when it has no wake, as a short phrase, else "". `now` is a datetime in the instance's zone. The step must OPEN with
    a stated time and nothing else before its comma: "after|at|until|till|once|from <clock>[ KST]," or "after|until|till|once|on <date>," (a dash or the end of the text also closes it; a bare clock only
    before a comma), so "after 22:00, check and close" reads and "22:00 cron job is failing" or "after 22:00 build fails, bisect it" (a noun after the time) does not. Any other zone word or offset ("(UTC)", PST,
    +09:00) is no local time. "until|till <time>, <work>" is work done during the time and does not read, unless the step ends there, a dash follows or the words after the comma start with "then". The Korean forms: a time of day, with its subject particle, then the words for "after" or "once past", or the word for "until" followed by a waiting verb; a negation anywhere in the
    step ("do not wait, check now") makes it work. Or an outside event as reads_as_timed_step reads it. The time must still be ahead of `now` (a clock that passed today, a date that is today or earlier is work to do
    now); a time later in the step is not read. A negation, a code span, a link, a fenced block and a single-quoted span are not read. A miss is fine, a false flag is not."""
    first = next((ln for ln in _forms.BLOCK_RX.sub(lambda m: re.sub(r"[^\n]", " ", m.group(0)), str(text or "")).splitlines() if ln.strip()), "")
    plain = _forms.MARK_RX.sub("", _QUOTED_RX.sub(lambda m: " " * len(m.group(0)), _plain(clean(first))).replace("**", "")).strip()
    if not plain:
        return ""
    day, minute = now.date(), now.hour * 60 + now.minute
    if m := _OPEN_CLOCK_RX.match(plain) or _OPEN_BARE_CLOCK_RX.match(plain):
        v = _clock_value(m)
        if (m.groupdict().get("w") or "").lower() in ("until", "till") and _until_is_work(m.group("end") or "", plain[m.end():]):
            return ""
        return clean(plain[:m.start("end")] if "end" in m.groupdict() and m.group("end") is not None else plain[:m.end()]).rstrip(" ,").lower() if v and int(v[:2]) * 60 + int(v[3:]) > minute else ""
    if m := _KO_OPEN_RX.match(plain):
        mi = int(m.group("km") or m.group("cm") or 0)
        hs = _ko_hours(m)
        if _KO_NEGATION_RX.search(plain) or not hs or not all(h * 60 + mi > minute for h in hs):
            return ""
        return clean(plain[:m.end()])
    if d := _OPEN_DATE_RX.match(plain):
        rest = plain[d.end():]
        for word, when in _states.named_dates(rest, day):
            if rest.startswith(word):
                e = re.match(r"(?:\s+(?:kst|seoul))?\s*(?:,|[-–—](?=\s)|$)", rest[len(word):], re.I)
                if not e:
                    return ""
                if re.match(r"(?:then[,\s]+)?(?:until|till)\b", plain, re.I) and _until_is_work(e.group(0), rest[len(word) + e.end():]):
                    return ""
                return clean(plain[:d.end() + len(word)]).lower() if when > day else ""
    return _opening_event(plain)


_IF_CLAUSE_RX = re.compile(r"^if\s+[^,]{1,76},", re.I)
_KO_IF_RX = re.compile(r"(?:\uC73C\uBA74|\uD558\uBA74|\uC774\uBA74|\uB77C\uBA74|\uB418\uBA74|\uC558\uC73C\uBA74|\uC5C8\uC73C\uBA74|\uD588\uC73C\uBA74)(?=[\s,]|$)")


def reads_as_follow_up(text: Any) -> bool:
    """Is this step (one line of next, its opener off) a conditional follow-up, one that only applies once something else is known ("if both posts are up, announce them")? True only when its first clause
    (up to the first comma or sentence end, at most 80 characters) is a condition: English opens with "if " and has a comma; Korean has a conditional ending (the words for "if" / "when it is") closing a word of that clause. Anything else is work."""
    first = next((ln for ln in str(text or "").splitlines() if ln.strip()), "")
    plain = _forms.MARK_RX.sub("", _plain(clean(first))).replace("**", "").strip()
    if _IF_CLAUSE_RX.match(plain):
        return True
    clause = re.split(r"[,.;!?]", plain, 1)[0][:80]
    return bool(_KO_IF_RX.search(clause)) and not _IF_CLAUSE_RX.match(plain) and bool(re.search(r"[\uAC00-\uD7A3]", clause))


# ---------------------------------------------------------------------------------------------------------------- a next line that defers on another item in words
_DEFER_WORD_RX = re.compile(r"\b(?:once|after|when|until|till|before|as\s+soon\s+as)\b", re.I)
_BOARD_REF_RX = _gh.NamedRx(r"(?<![\w/-])<B>#([1-9]\d*)", re.I)      # board#N or <this board's name>#N
_SENTENCE_END_RX = re.compile(r"[.;:!?\n]")
_DEFER_REACH = 8         # words after the deferring word that may hold the id ("once the owner's steps are done", "when the review in an earlier change lands")
# Another language puts the trigger after the id ("board#N closes", "after board#N", in a language where the word comes last): the instance's own phrases ([keywords.model_guards] defer_after_id:
# closes, is done, after, until, before) are looked for right after the id. None configured: no such check.
_AFTER_ID_REACH = 30     # characters after the id in which such a trigger may stand (within the same sentence, no comma or bracket between)


def _enclosed(window: str, start: int, end: int) -> bool:
    """Is the id set off from the sentence, "" or ",": a bracket or a comma right before it and a bracket or a comma right after?"""
    before = window[:start].rstrip()[-1:]
    after = window[end:].lstrip()[:1]
    return before in ("(", ",") and after in (")", ",")


def deferral_refs(text: Any) -> list[tuple[str, list[str]]]:
    """The next lines that defer on an item in words → [(the line, [<id_prefix()>#N …])], the ids written with the board's own word whatever form the line has. English: a deferring word (once, after, when, until, till, before, as soon as) followed, in the same sentence
    (a full stop, semicolon, colon, ! or ? ends it) and within eight words, by a `board#N`; a comma or a bracket between the word and the id breaks it ("After the review, board#N is next" is
    not a deferral) unless the id is set off by brackets or commas ("once the review lands", "once the review, board#N, lands"). Another language: a `board#N` followed within thirty characters,
    in the same sentence and with no comma or bracket between, by one of the instance's own phrases ([keywords.model_guards] defer_after_id), for a language that puts the trigger after the id. Every id in that reach counts.
    A negation before the English word ("not until", "no need to wait until") passes it; a code span, a link target and a fenced block are not read, and neither are the lines the server appends in
    parentheses. An id before an English word ("board#N is the review before the release") is not deferred on."""
    out: list[tuple[str, list[str]]] = []
    after_id = _cfg.kw_rx("mg.afterid", lambda a: a, (("model_guards", "defer_after_id"),), re.I) if _cfg.kw_alt("model_guards", "defer_after_id") else None
    for raw in _forms.BLOCK_RX.sub(lambda m: re.sub(r"[^\n]", " ", m.group(0)), str(text or "")).splitlines():
        line = clean(raw)
        if not line or line.startswith("(") or _forms.MARK_RX.sub("", line).startswith("("):
            continue
        plain = _plain(line)
        refs: list[str] = []
        def add(r: str) -> None:
            ref = f"{_gh.id_prefix()}#{r}"
            if ref not in refs:
                refs.append(ref)
        for m in _DEFER_WORD_RX.finditer(plain):
            if _negated(plain, m.start()):
                continue
            tail = plain[m.end():]
            end = _SENTENCE_END_RX.search(tail)
            tail = tail[:end.start()] if end else tail
            cut, n = len(tail), 0                       # the reach: the first eight words
            for w in re.finditer(r"\S+", tail):
                n += 1
                if n > _DEFER_REACH:
                    cut = w.start(); break
            window = tail[:cut]
            for r in _BOARD_REF_RX.finditer(window):
                if not re.search(r"[,()]", window[:r.start()]) or _enclosed(window, r.start(), r.end()):
                    add(r.group(1))
        for r in _BOARD_REF_RX.finditer(plain):
            tail = plain[r.end():]
            end = re.search(r"[.;:!?\n,()、，。；：！？（）]", tail[:_AFTER_ID_REACH])      # the full-width marks of a language written without spaces end the phrase too
            seg = tail[:end.start()] if end else tail[:_AFTER_ID_REACH]
            if re.match(r"\d", seg[:1]):
                continue
            if after_id is not None and after_id.search(seg):
                add(r.group(1))
        if refs:
            out.append((line, refs))
    return out


def unwaited_deferrals(text: Any, after: Any, named_open: Callable[[str], str], canon: Callable[[str], str] | None = None, gid: str = "") -> list[tuple[str, list[str]]]:
    """The next lines in `text` that defer on an open item `after` does not name → [(the line, [<id_prefix()>#N …])]. `named_open("<id_prefix()>#N")` → the store id of that item when it exists and is
    open, else "" (a closed or unknown item is nothing to wait for); `canon(id)` → an id as `after` stores it; `gid` = the item itself (never a deferral on itself). The one test of the
    next_defers guard."""
    norm = canon or str
    stored = {norm(str(x)) for x in after if str(x).strip()} if isinstance(after, list) else set()
    bad: list[tuple[str, list[str]]] = []
    for line, refs in deferral_refs(text):
        miss = []
        for r in refs:
            g = named_open(r)
            if g and g != gid and norm(g) not in stored:
                miss.append(r)
        if miss:
            bad.append((line, miss))
    return bad


# ---------------------------------------------------------------------------------------------------------------- the description's form
DESC_PARA_MAX = 300      # a paragraph or a bullet longer than this (characters, links counted as their words) is a thick block
DESC_BLOCK_MAX = 400     # a description longer than this with no bullet at all is one too
_BULLET_RX = re.compile(r"^[ \t]*(?:[-*+\u2022]|\d+[.)])[ \t]+\S")
_MARKER_RX = re.compile(r"^[ \t]*(?:[-*+\u2022]|\d+[.)])[ \t]+")
_QUOTE_LINE_RX = re.compile(r"^[ \t]*>")
_MDLINK_RX = re.compile(r"\[([^\]\n]*)\]\([^)\s]*\)")
_BARE_URL_RX = re.compile(r"https?://\S+")


def description_units(text: Any) -> tuple[list[str], bool]:
    """([the prose units of a description], whether any is a bullet). A unit is one bullet (its marker line and its indented continuation lines) or one run of plain lines
    between blank lines and bullets. Fenced code blocks and `>` quoted lines are not prose and make no unit. A link counts as its words and a bare URL as four characters,
    so a long address is not read as a long paragraph."""
    units: list[tuple[str, bool]] = []
    cur: list[str] = []
    cur_bullet = False

    def flush() -> None:
        nonlocal cur, cur_bullet
        if cur:
            units.append((clean(" ".join(cur)), cur_bullet))
        cur, cur_bullet = [], False

    for raw in _forms.BLOCK_RX.sub("\n", str(text or "")).splitlines():
        if _QUOTE_LINE_RX.match(raw) or not raw.strip():
            flush()
            continue
        if _BULLET_RX.match(raw):
            flush()
            cur, cur_bullet = [_MARKER_RX.sub("", raw, count=1)], True
        elif cur_bullet and raw[:1] in (" ", "\t"):
            cur.append(raw)
        else:
            if cur_bullet:
                flush()
            cur.append(raw)
    flush()
    prose = [(_BARE_URL_RX.sub("link", _MDLINK_RX.sub(r"\1", u)), b) for u, b in units]
    return [u for u, _ in prose if u], any(b for _, b in prose)


_SAY_DESCRIPTION = ("description {why}: {H} reads it on the item page, so write it as short `- ` bullets, one line each (what it is, the links, his words), never a paragraph. "
                    "A fenced code block or a `>` quote is not counted.")


def _description_fault(text: Any) -> str:
    """What is thick about a description, "" when nothing is: a paragraph or a bullet over DESC_PARA_MAX characters, or more than DESC_BLOCK_MAX characters in all with no bullet."""
    units, bulleted = description_units(text)
    if not units:
        return ""
    longest = max(len(u) for u in units)
    total = sum(len(u) for u in units)
    if longest > DESC_PARA_MAX:
        return f"has a paragraph of {longest} characters"
    if total > DESC_BLOCK_MAX and not bulleted:
        return f"is {total} characters with no bullet"
    return ""


def description_problem(text: Any, meta: "dict[str, Any] | None" = None) -> str:
    """"" when the description reads as short bullets (or is short); else the guidance: what is thick, and how to write it (the `description` row of rules)."""
    why = _description_fault(text)
    return _SAY_DESCRIPTION.format(why=why, H=_owner_display(meta)) if why else ""


def next_openers(text: Any) -> list[tuple[str, str]]:
    """[(line, name)] for every top-level next line: the name before its colon ("" when it opens with none). Server notes in parentheses, indented continuation lines and
    blank lines are not lines of the item's own next."""
    out: list[tuple[str, str]] = []
    for raw in _forms.BLOCK_RX.sub(lambda m: re.sub(r"[^\n]", " ", m.group(0)), str(text or "")).splitlines():      # a fenced block and its fence lines are code, not lines of next
        if not raw.strip() or raw[:1] in (" ", "\t"):
            continue
        c = _forms.MARK_RX.sub("", raw.strip().replace("**", ""))
        if not c or c.startswith("("):
            continue
        m = _forms.NAME_RX.match(c)
        out.append((clean(raw), m.group("name") if m else ""))
    return out


def owner_next_lines(text: Any, roster: "set[str] | None" = None) -> list[tuple[str, str]]:
    """[(line, text)] for every top-level next line that starts with the owner's name: the same lines that read as his in next_openers (`<owner>:` and the owner's aliases) and the
    opener states.next_names_owner knows (`you:`, "<owner> to …"). `line` is the opening line as written, `text` the line without its marker and opener plus its indented continuation lines and any
    closed fenced block under it (an unclosed fence is no fence, as in next_openers), the text the step's command check reads. An indented line that starts with another session's `<name>:` (`roster`,
    casefolded names) ends his line, and so does everything indented under it. Lines for other sessions, server notes in parentheses and the owner's name inside a line's body are not his lines."""
    owners = _members.names_cf()
    src = str(text or "")
    in_fence: set[int] = set()
    for fm in _forms.BLOCK_RX.finditer(src):
        first = src.count("\n", 0, fm.start())
        in_fence.update(range(first, first + fm.group(0).count("\n") + 1))
    out: list[tuple[str, list[str]]] = []
    cur: list[str] | None = None
    for idx, raw in enumerate(src.splitlines()):
        if idx in in_fence:                                   # a closed fenced block belongs to the line above, whoever's it is; its lines are no lines of next
            if cur is not None:
                cur.append(raw)
            continue
        if not raw.strip():
            continue
        if raw[:1] in (" ", "\t"):
            if cur is not None:
                nm = _forms.NAME_RX.match(_forms.MARK_RX.sub("", raw.strip().replace("**", "")))
                if nm and roster and nm.group("name").casefold() in roster and nm.group("name").casefold() not in owners:
                    cur = None                                # another session's line, indented under his: his line has ended
                else:
                    cur.append(raw)
            continue
        c = _forms.MARK_RX.sub("", raw.strip().replace("**", ""))
        cur = None
        if not c or c.startswith("("):
            continue
        m = _forms.NAME_RX.match(c)
        if m and m.group("name").casefold() in owners:
            body = c[m.end():].strip()
        elif _members.opener_rx().match(c):
            body = c
        else:
            continue
        cur = [body]
        out.append((clean(raw), cur))
    return [(line, "\n".join(parts)) for line, parts in out]


def ask_to_run(body: str, roster: "set[str] | None" = None) -> str:
    """The text of his next line the Windows check judges ("" when the line does not ask him to run anything): a line with an imperative run cue (run, type, execute, enter, and the instance's own run_commands; paste only beside a
    terminal or shell; not "I will run", "to run", "the run", or a session's name before it) or a line, its continuation lines included, that opens with a place phrase ("In PowerShell:"). A command named before the cue ("decide whether `x y` …, then run `z w`") is only mentioned: its backticks are taken off so
    the check reads the commands from the cue on. A line that only mentions a command (approve `x y`, the fix is `z w`, paste this reply:) is not judged."""
    pos = _sc.run_cue(body, roster)
    if pos is None:
        return ""
    return _sc.SPAN_RX.sub(lambda m: m.group(1), body[:pos]) + body[pos:]


_NUM_WORD = r"(?:a|an|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|a\s+few|a\s+couple\s+of)"


def _words_rx() -> "re.Pattern[str]":
    """The wait and date words of a stored quote; the instance's own ([keywords.dates]: tomorrow, the day after tomorrow, next week, next month, a number followed by a month, day or week word, a number followed by an hour word (hour_suffix),
    a word that ends with weekday_suffix; [keywords.waiting] park_words) add to the English ones."""
    def build(tomorrow: str, day_after: str, next_week: str, next_month: str, month: str, day: str, week: str, weekday: str, hour: str, park: str) -> str:
        num = "|".join(x for x in (month, day, week) if x)
        return (r"\bwait|\buntil\b|\btill\b|\bpark|postpone|defer|snooze|\bhold\b|put (?:it |this )?off|remind|\bresume\b|tomorrow|tonight|next\s+(?:week|month|year)|\bin\s+(?:\d+|" + _NUM_WORD + r")\s+(?:day|week|month)s?\b|"
                r"\b(?:\d+|" + _NUM_WORD + r")\s+(?:day|week|month)s?\s+from\s+(?:now|today)\b|"
                rf"\b{_MONTH}\.?\s+\d|\b{_WEEKDAY}\b|\d{{4}}-\d{{2}}-\d{{2}}" + _cfg.kw_pipe(tomorrow) + _cfg.kw_pipe(day_after) + _cfg.kw_pipe(next_week) + _cfg.kw_pipe(next_month) + _cfg.kw_pipe(park)
                + (rf"|\d(?:{num})" if num else "") + (rf"|\d\s*(?:{hour})" if hour else "") + (rf"|\w(?:{weekday})" if weekday else ""))
    return _cfg.kw_rx("mg.words", build, tuple(("dates", k) for k in ("tomorrow", "day_after_tomorrow", "next_week", "next_month", "month_suffix", "day_suffix", "week_suffix", "weekday_suffix", "hour_suffix")) + (("waiting", "park_words"),), re.I)


def _excerpt(text: str, n: int = 80) -> str:
    t = clean(text)
    return t if len(t) <= n else t[:n - 1] + "\u2026"


def _said_fault(e: dict[str, Any], cap: float) -> str:
    """Why one `said` entry of this write is not recorded as his words for a wait ("" when nothing in the entry itself stops it)."""
    if e.get("kind") == "acted":
        return "kind acted is proof that he did a step, not his words"
    if e.get("tag") != "Acked-by":
        return f"its tag is {e.get('tag')}, and only Acked-by records his words for a wait"
    if not e.get("checked"):
        return "it was stored unchecked (" + (str(e.get("why") or "").strip() or "the transcript could not be read") + "), and a wait needs words checked against a transcript"
    try:
        if float(e.get("ts") or 0) < time.time() - cap * 86400.0:
            return f"its message is older than {cap:g} days"
    except (TypeError, ValueError):
        pass
    return ""


def _no_words_cause(quote: str, said_in: "list[dict[str, Any]] | None") -> str:
    """The sentence that says which part failed, put after the snooze refusal's first two sentences: (ii) words were recorded and name no wait or date; (i) the write carried `said` and none was recorded as his words; "" for a call with no said at all."""
    if quote.strip():
        return (f"His recorded words ({json.dumps(_excerpt(quote), ensure_ascii=False)}) were found, but they name no wait or date: a quote counts when it parks, waits or says until, or names a date or a time "
                "(a weekday, a day or month, tomorrow, next week, in N days, N days from now, an hour, an ISO date, or the instance's own words for these in [keywords.dates] and [keywords.waiting]). Pass the sentence of his that says when. ")
    got = [e for e in (said_in or []) if isinstance(e, dict)]
    if not got:
        return ""
    why = "; ".join(f"said[{i}] ({e.get('tag')}): {_said_fault(e, _wt.cap_days()) or 'it was not recorded for this date'}" for i, e in enumerate(got))
    return ("The said entries of this call were not recorded as his words (" + why + "). Pass said=[{tag: Acked-by, quote: his sentence verbatim, msg: the uuid of his typed message (the `uuid` field of its transcript entry), "
            "session: the session he typed it in}] with a message from the last " + f"{_wt.cap_days():g}" + " days, or ask him to answer on the item. ")


def has_wait_words(quote: Any) -> bool:
    """Does the owner's stored quote park, wait, say until or name a date (waiting.park_words, plus the wait and date words)?"""
    q = str(quote or "")
    return bool(q.strip()) and (_wt.park_words(q) or bool(_words_rx().search(q)))


elsewhere: Callable[[str], str] = lambda _who: ""      # service/gates.py sets it: what a refusal says of a session that works on another board this server serves


# ---------------------------------------------------------------------------------------------------------------- who can move an item
class Ctx:
    """What a judgement reads that is not in the item: the clock, the shown form of an id and of a session, and a snapshot of the sessions and project pages (read once, on first
    use, and kept for this Ctx: a write or a whole report takes one)."""

    def __init__(self, now: float | None = None, label: Callable[[str], str] | None = None, shown: Callable[[str], str] | None = None) -> None:
        self.now = time.time() if now is None else now
        self.label = label or str
        self.shown = shown or str
        self._rows: dict[str, dict[str, Any]] | None = None
        self._roles: dict[str, dict[str, str]] | None = None
        self._reg: dict[str, dict[str, Any]] | None = None
        self._roster: set[str] | None = None

    def rows(self) -> dict[str, dict[str, Any]]:
        if self._rows is None:
            try:
                self._rows = _fleet.sessions()
            except Exception:  # noqa: BLE001
                self._rows = {}
        return self._rows

    def roles(self) -> dict[str, dict[str, str]]:
        if self._roles is None:
            try:
                self._roles = _anc.session_roles()
            except Exception:  # noqa: BLE001
                self._roles = {}
        return self._roles

    def reg(self) -> dict[str, dict[str, Any]]:
        if self._reg is None:
            try:
                self._reg = _anc.registry()
            except Exception:  # noqa: BLE001
                self._reg = {}
        return self._reg

    def roster(self) -> set[str]:
        """Every session name an item's next may start a line with (casefolded): the pages' agents, the fleet's names, the registry's names and aliases."""
        if self._roster is None:
            names = set(self.roles())
            names |= {str(r.get("name")) for r in self.rows().values() if isinstance(r, dict) and r.get("name")}
            try:
                names |= set(_sr.all_names().values())
                for sid in list(_sr.load().rows):
                    names |= set(_sr.names_of(sid))
            except Exception:  # noqa: BLE001
                pass
            self._roster = {n.casefold() for n in names if n}
        return self._roster

    def background_of(self, who: str, project: str) -> bool:
        """Is `who` a background agent of the project's hub (a `background:` entry of its page's agents map)?"""
        roles = self.roles()
        names = {who}
        try:
            names |= {_sr.display_name(who) or "", *_sr.names_of(who)}
        except Exception:  # noqa: BLE001
            pass
        key = next((n for n in names if n and n in roles and roles[n].get("role") == "back"), "")
        if not key or not project:
            return False
        reg = self.reg()
        try:
            return _anc.hub_of(roles[key].get("project", ""), reg) == _anc.hub_of(project, reg)
        except Exception:  # noqa: BLE001
            return False

    def session_state(self, who: str) -> str:
        """live | retired | gone | cloud | unknown | blind for a session reference. `live`: the session registry holds it and has not retired it, or a fleet heartbeat row
        carries its id or name and is present (running, or gone less than the grace). `cloud`: a cse_ id, which no registry holds and which is accepted. `blind`: there is no
        registry and no heartbeat at all, so nothing can be judged and nothing is refused. A session of an agents VM goes by that VM instead (fleet/vm_sessions.py)."""
        if vm := _vm.of(who, self.now):
            return "retired" if vm.state == "gone" else "live"
        try:
            sid = _sr.resolve(who)
            row = _sr.row(sid) if sid else None
        except Exception:  # noqa: BLE001
            row = None
        if row:
            return "live" if row.get("state") == "live" else "retired"
        rows = self.rows()
        mine = [r for k, r in rows.items() if isinstance(r, dict) and (k == who or str(r.get("name") or "") == who)]
        if mine:
            return "live" if any(_fleet.present(r, self.now) for r in mine) else "gone"
        if who.startswith("cse_"):
            return "cloud"
        try:
            registry_known = _sr.available()
        except Exception:  # noqa: BLE001
            registry_known = False
        return "unknown" if (rows or registry_known) else "blind"

    def mover_problem(self, who: Any, project: str) -> str:
        """"" when `who` can be a mover (or a post-wake mover): the owner, a background agent of the project, or a live session; else why not, in words."""
        w = clean(who)
        if not w:
            return "is no one"
        if _members.is_member(w) or self.background_of(w, project):
            return ""
        st = self.session_state(w)
        if st in ("live", "cloud", "blind"):
            return ""
        if there := elsewhere(w):
            return there
        return {"retired": "is a retired session", "gone": "is a session whose pane is gone", "unknown": "is no session the registry or the fleet knows"}.get(st, "is not a live session")


def owner_mover_gap(m: dict[str, Any], mod: "_model.Model") -> str:
    """"" when an alive item whose mover is the owner has what the owner acts on; else what is missing, in words (the mirror of mover_state, which refuses an agent beside his state,
    this refuses him beside an agent's). Only an alive item with him as the mover is judged: a waiting item (outside, blocked, parked, verifying) has no mover, a closed one is never judged.
    He acts on a step (state your-step with its step), an ask (state your-call or needs decision; the ask line itself is the ask rule's, [ask] refuse_after) and nothing else: an item that
    is doing or queued (stored or derived) with him as the mover shows him no Your step and no ask on its page."""
    if mod.state != _model.ALIVE or not _members.is_member(mod.mover):
        return ""
    if not _model.owner_state(m, mod.today):
        return f"its state is {mod.today or 'doing'}, an agent's"
    if mod.today == "your-step" and not _states.carry_text("step", m.get("step")):
        return "state your-step carries no step"
    return ""


def _owner_display(meta: "dict[str, Any] | None" = None) -> str:
    """What a guard calls the member an item is for: that member's name (model.item_name); with no item in hand model.member_word. The first member's name on a board of one."""
    return _model.member_word(meta)


# ---------------------------------------------------------------------------------------------------------------- the write rules: one table
# `rules` is the one list of the rules, in the order a write meets them: each row holds the rule's key, the function that finds what breaks it and the sentence that refuses it. A finding
# names no wording of its own beyond the values the sentence's {slots} take. First the text rules, which judge the words a write sets; then the state rules, the invariants of the
# item as the write leaves it. Last the sentences of the gates a create or an update calls by name, which no `check` runs: their finders are in decision_gates, field_gates and member_gates, which raise each (gate_refusal). This module does not import them: the
# client reads this table with the standard library alone. The wait gates of the service (service/wait_gates.py and update_waits.py) have CALLED rows too, as has the options gate there. So have the cap on a wait's date and wait_basis (service/gates.py gate_cap and gate_wait_basis), the wait on a list (gate_waits and its helpers there, beside the update tool's own), and there the checks of what a create, update or complete call passes, the close and after. Rule.on says which items a state rule judges, and those run only when the write creates the item or sets a field of its state or wait, and the item's reading did not fail.
@dataclass
class Write:
    """One write as the rules read it: `check`'s arguments under the same meanings, the judged item's `meta`, `next_` (the lines of next this write is judged on), `needs`, `held`,
    `what` (how a refusal names the item), `who` (the member it is for) and `model` (the item's reading, None when it failed); and what one rule leaves for a later one."""
    item: dict[str, Any]
    meta: dict[str, Any]
    ctx: "Ctx"
    gid: str
    what: str
    who: str
    model: "_model.Model | None"
    needs: list[str]
    touched: "frozenset[str] | None"
    next_: Any
    windows_text: "str | None"
    defers_text: "str | None"
    work_text: str
    creating: bool
    named_open: "Callable[[str], str] | None"
    canon: "Callable[[str], str] | None"
    deferred: set[str] = field(default_factory=set)      # the lines next_defers refused: next_wait does not refuse them twice
    flags: list[str] = field(default_factory=list)       # the broad wait words next_wait met where it refused nothing
    held: bool = False
    one_mover: bool = True
    anchored: "Callable[[dict[str, Any]], Any] | None" = None
    until_wait: bool = False
    date_given: bool = False
    hold_given: bool = False
    basis_kept: bool = False
    old_end_ok: bool = False
    date_ends: bool = False
    said_in: "list[dict[str, Any]] | None" = None


class Found(NamedTuple):
    """One thing a rule found: the values of its sentence's slots, the Problem's field, and which sentence of a rule that has several."""
    slots: dict[str, Any]
    field: str = ""
    variant: str = ""


class Rule(NamedTuple):
    key: str
    find: "Callable[[Write], Iterator[Found]] | None"      # one Found per thing broken; None in a CALLED row, whose finder is its gate's
    say: "str | dict[str, str]"      # the refusal, a str.format template; a dict holds one per Found.variant
    on: str = ""                     # "" a text rule; CALLED a gate's row; else a state rule, which reads Write.model and judges "any" item, only an alive one or only a waiting one


CALLED = "called"


def _sentence(rule: Rule, slots: dict[str, Any], variant: str) -> str:
    return (rule.say[variant] if variant else rule.say).format(**slots)


def gate_words(key: str, slots: dict[str, Any], variant: str = "") -> str:
    """The sentence of the CALLED row `key`, filled with what the gate found."""
    return _sentence(next(r for r in rules() if r.key == key), slots, variant)


def gate_refusal(key: str, slots: dict[str, Any], variant: str = "") -> str:
    """The refusal of the CALLED row `key`: its sentence after "Refused: "."""
    return "Refused: " + gate_words(key, slots, variant)


def _sets(w: Write, *names: str) -> bool:
    """Does the write set one of these fields? A create and the report set every field."""
    return w.touched is None or bool(w.touched & set(names))


def _new_next(w: Write) -> Any:
    """The lines of next the write is judged on, "" when it sets no next."""
    return w.next_ if w.next_ and _sets(w, "next") else ""


def _cut(line: str) -> str:
    """A line as a refusal quotes it."""
    return line if len(line) <= 90 else line[:87] + "..."


def _alarm_words(w: Write) -> Iterator[Found]:
    for fname, text in (("subject", w.item.get("subject")), ("ask", w.meta.get("ask")), ("next", w.next_)):
        if text and _sets(w, fname):
            word, repl = alarm_in(text)
            if word:
                yield Found({"field": fname, "word": word, "H": w.who, "repl": repl or "a plainer word"})


def _thick_description(w: Write) -> Iterator[Found]:
    if w.item.get("description") and _sets(w, "description"):
        why = _description_fault(w.item.get("description"))
        if why:
            yield Found({"why": why, "H": w.who})


def _placeholders(w: Write) -> Iterator[Found]:
    for fname, text in (("goal", w.meta.get("goal")), ("next", w.next_), ("ask", w.meta.get("ask")), ("wait_event", w.meta.get("wait_event"))):
        if text and _sets(w, fname):
            held = filler_in(fname, text)
            if held:
                yield Found({"field": fname, "held": held}, field=fname)


def _set_lines(w: Write) -> str:
    """The lines of next the two rules on his lines read: those the write sets ("" when it sets none)."""
    text = w.meta.get("next") if w.windows_text is None else w.windows_text
    return text if text and _sets(w, "next") else ""


def _his_command_lines(w: Write) -> Iterator[Found]:
    """His lines that ask him to run something pass the step's Windows-command check: the same judgement, the same text, naming the next line. The first line that fails only."""
    text = _set_lines(w)
    if not text:
        return
    ctx = w.ctx
    for _line, body in owner_next_lines(text, ctx.roster()):
        scoped = ask_to_run(body, ctx.roster())
        who = _model.item_name(w.meta)
        why = _sc.pane_problem(body, "next line", who) or (_sc.command_problem(scoped, "next line", ctx.roster(), who) if scoped else "")      # a `! ` line is refused with no run cue needed
        if why:
            yield Found({"why": why})
            return


def _his_paste_lines(w: Write) -> Iterator[Found]:
    """A value he is told to paste stands alone in backticks, where the board draws it in a copy box. The first line that fails only."""
    text = _set_lines(w)
    if not text:
        return
    ctx = w.ctx
    for _line, body in owner_next_lines(text, ctx.roster()):
        why = _sc.paste_problem(body, "next line", _model.item_name(w.meta))
        if why:
            yield Found({"why": why})
            return


def _unnamed_line(w: Write) -> Iterator[Found]:
    stepped = False      # a line with a name stands above: a bare `- ` or numbered line under it is a sub-line of that step
    for line, name in next_openers(_new_next(w)):
        if name and not not_actor(name):
            stepped = True      # any `<name>:` opens a step: a session, the owner or an outside party (next_rules.unnamed, N1, is the rule on who may be named)
            continue
        if stepped and _BARE_RX.match(line):
            continue
        hint = line_hint(line)
        yield Found({"line": _cut(line), "hint": f" ({hint})" if hint else "", "H": w.who})
        return


def _unwaited_line(w: Write) -> Iterator[Found]:
    if not _new_next(w):
        return
    text = w.next_ if w.defers_text is None else w.defers_text
    if w.named_open is None or not text:
        return
    bad = unwaited_deferrals(text, w.meta.get("after"), w.named_open, w.canon, w.gid)
    if not bad:
        return
    w.deferred = {ln for ln, _r in bad}
    ids = list(dict.fromkeys(r for _l, rs in bad for r in rs))
    many = len(ids) > 1
    variant = "his_call" if "decision" in [str(x).lower() for x in w.needs] else "create" if w.creating else "update"      # his call is what the item waits on: it never waits after another item
    yield Found({"line": _cut(bad[0][0]), "ids": ", ".join(ids), "first": ids[0], "quoted": ", ".join(f'"{r}"' for r in ids), "what": w.what, "H": w.who,
                 "it": "them" if many else "it", "they_close": "they close" if many else "it closes", "they_are": "they are" if many else "it is", "their": "their" if many else "its"}, variant=variant)


def _next_wait_line(w: Write) -> Iterator[Found]:
    text = _new_next(w)
    if w.model is None or w.model.state != _model.ALIVE:
        return
    hits, broad = wait_lines(text, w.meta.get("owner_step"))
    hits = [h for h in hits if h[0] not in w.deferred]      # a line the new guard refuses is not refused twice
    if not hits:
        w.flags = broad
        return
    line, why = hits[0]
    yield Found({"line": _cut(line), "why": why, "owner": _cfg.owner()})


def _work_wait_line(w: Write) -> Iterator[Found]:
    """A step status line that says the item waits: the same refusal and the same way out as a line of next."""
    if w.work_text and w.model is not None and w.model.state == _model.ALIVE and _sets(w, "work"):
        line, why = work_wait(w.work_text)
        if line:
            yield Found({"line": _cut(line), "why": why, "owner": _cfg.owner()})


def _his_call_in(needs: list[str]) -> bool:
    return "decision" in [x.lower() for x in needs]


def _two_movers(w: Write) -> Iterator[Found]:
    project = clean(w.meta.get("project"))
    if w.one_mover and second_mover_in(w.needs, project, w.ctx):
        movers = counted_movers(w.needs, project, w.ctx)      # a background agent of the project is named into needs by the server itself: never a second mover
        variant = "sessions" if not _his_call_in(w.needs) else "one_beside_decision" if len(movers) == 1 else "beside_decision"
        yield Found({"who": ", ".join(w.ctx.label(x) for x in movers), "H": w.who}, variant=variant)


def _parked_call(w: Write) -> Iterator[Found]:
    if _his_call_in(w.needs) and w.held:
        yield Found({"H": w.who})


def _agent_on_his_state(w: Write) -> Iterator[Found]:
    mod = w.model
    clash = next((c for c in mod.conflicts if c.startswith("mover=")), "")
    if clash and mod.mover_explicit and not _members.is_member(mod.mover) and _model.owner_state(w.meta, mod.today):
        yield Found({"what": w.what, "clash": clash, "H": w.who, "who": w.ctx.label(mod.mover)})


def _owner_with_nothing(w: Write) -> Iterator[Found]:
    gap = owner_mover_gap(w.meta, w.model)
    if gap:
        variant = "create" if w.creating else "update"      # a create takes no state and no clear_mover: only his ask, or a session as mover
        if w.until_wait or w.date_given or _wt.wake_value(w.meta):      # a date beside him as the mover: the call is parked only as a time wait
            variant += "_dated"
        yield Found({"what": w.what, "H": w.who, "gap": gap, "cap": _wt.cap_days()}, variant=variant)


def _no_mover(w: Write) -> Iterator[Found]:
    mod = w.model
    why = w.ctx.mover_problem(mod.mover, clean(w.meta.get("project")))
    if why:
        named = {"label": w.ctx.label(mod.mover)} if mod.mover else {}
        yield Found({"what": w.what, "why": why, "H": w.who, **named}, variant="named" if named else "unnamed")


def _drop_hint(w: Write) -> str:
    return WAIT_DROP_HINT if clean(w.meta.get("wait_kind")) else ""      # a wait the item stores can be dropped with clear_wait=true; one the fields only read as is changed by the state


def _input_gap(w: Write, wait: "_model.Wait") -> "tuple[str, str]":
    """(which input the wait lacks, what the event list says of a wrong event), ("", "") when none."""
    m = w.meta
    if wait.kind == "time":
        return ("time" if not wait.until and not m.get("recycle") else ""), ""
    if wait.kind in ("anchor", "relay") and not wait.kind_explicit and (w.until_wait or _wt.stored_until(m)):
        return "", ""      # no stored kind beside a date: the saved item waits on that date alone (model.derive), though the working fields read as an anchor or relay wait
    if wait.kind == "anchor":
        no_anchor = not (wait.anchor or (w.anchored(w.item) if w.anchored else False))
        if no_anchor:
            return ("anchor_both" if not wait.event else "anchor"), ""
        return ("anchor_event" if not wait.event else ""), ""
    if wait.kind == "item":
        return ("item" if not wait.after else ""), ""
    if wait.kind == "event":
        why = _ew.problem(wait.event)
        return ("event" if why else ""), why
    if wait.kind == "list":
        return "", ""      # a list that does not hold is never read as one (model.derive), and one that does carries every input in its lines and its backstop day
    return ("relay" if not wait.event and not delivered_hold(m) else ""), ""


def _wait_without_input(w: Write) -> Iterator[Found]:
    wait = w.model.wait
    gap, why = _input_gap(w, wait)
    if gap:
        yield Found({"what": w.what, "wait": _wait_text(wait, w.meta), "why": why, "H": w.who, "drop": _drop_hint(w)}, variant=gap)


def _no_post_wake_mover(w: Write) -> Iterator[Found]:
    wait = w.model.wait
    why = w.ctx.mover_problem(wait.mover, clean(w.meta.get("project")))
    if why:
        named = {"label": w.ctx.label(wait.mover)} if wait.mover else {}
        yield Found({"what": w.what, "why": why, "H": w.who, "drop": _drop_hint(w), **named}, variant="named" if named else "unnamed")


def _unreasoned_time_wait(w: Write) -> Iterator[Found]:
    wait, m = w.model.wait, w.meta
    on_until = w.until_wait or bool(_wt.stored_until(m))
    stated_time = clean(m.get("wait_kind")).lower() == "time" or w.hold_given
    wake = "" if on_until and not (stated_time and w.date_given) else clean(_wt.wake_value(m))      # a wait on a date alone carries its reason as a bare wake did: wait_reason (the self-wait gate). A time wait stated as one (wait_kind=time, or hold=true in this write) carries the basis or his words when this write gives its date, as a hold's wake does, written as wake or as until; a date the server chose (a kind with no date) or one stored earlier is not rejudged
    if wait.kind != "time" or not wake:
        return
    quote = str(_wt.words_of(m).get("quote") or "")
    if wait.basis or (quote and has_wait_words(quote)):
        return
    at = _wt.wake_epoch(wake)
    days = None if at is None else (at - time.time()) / 86400.0
    far_ok = days is None or days <= _wt.BASIS_MAX_WAKE_DAYS      # the basis gate takes no date further out than this: a call to send again with one would be refused
    near = w.date_given and not w.hold_given and not w.basis_kept and days is not None and (not _wt.cap_needs_owner() or days <= _wt.cap_days())      # a park stated by wait_kind with a date this near, on an item that stores no time wait: the update tool drops a basis sent with it (gates.basis_unneeded), so only his words give it its reason (a hold's wake, the old form, and a stored time wait take the basis at any length)
    yield Found({"what": w.what, "wake": wake, "day": wake[:10], "H": w.who, "cause": _no_words_cause(quote, w.said_in), "cap": _wt.cap_days(), "most": _wt.BASIS_MAX_WAKE_DAYS},
                variant="near" if near else "far_ok" if far_ok else "too_far")


def _wait_without_end(w: Write) -> Iterator[Found]:
    wait, m = w.model.wait, w.meta
    if wait.kind not in ("anchor", "item", "relay", "event"):
        return
    unread = bool(clean(m.get("ask_by"))) and not clean(m.get("wait_kind")) and not w.old_end_ok      # an ask_by with no wait_kind is read by no watcher and by no wake pass
    relay_end = (_wt.stored_until(m) if unread else wait.until) or (clean(m.get("wake")) if w.date_ends else "")
    end = ("" if unread else clean(m.get("ask_by"))) or (wait.backstop if wait.kind != "relay" else "") or (relay_end if wait.kind == "relay" else "")
    if not end and not delivered_hold(m):
        yield Found({"what": w.what, "wait": _wait_text(wait, m), "drop": _drop_hint(w)}, variant="relay" if wait.kind == "relay" else "other")


_BACKTICKS = " Put file names, commands and code in backticks."
_SET_THE_WAIT = ('Either set the wait itself (until=YYYY-MM-DD with wait_kind="time" and its reason: {owner}\'s words, or for a window the work itself needs wait_basis="<what the window collects> ends <YYYY-MM-DD>"; '
                 'or after=[…], or wait_kind with its input; for an event the fleet reports (a release, a recycle, a sala op, a job) wait_kind=event with wait_event=<the event> and until=YYYY-MM-DD), ')
_DEFERS = "next line {line!r} defers on {ids} in words (once, after, when, until or before, or the instance's own defer_after_id phrases after the id), but {what} does not wait after {it}, so nothing wakes its mover when {they_close}. "
_SET_AFTER = ("Set the wait: after=[{quoted}] with until=YYYY-MM-DD, the day it comes back to someone if {they_are} still open "
              "(the item then waits for it and its mover, mover=<session> or else the one it has, is told when the last one closes")
_OR_A_DAY = ("). When it only needs a look on a day and not another item's close, until=YYYY-MM-DD makes the item wait until then (outside a hand-off the date parks the item, and the board lists it as waiting). "
             'If the item does not wait on {it}, write the line without the deferring word ahead of the id ("see {first}").' + _BACKTICKS)


_SECOND_MOVER = (": an item has one mover, and a second one in needs is a second mover. "
                 "Keep needs to the one who moves it now and name who takes it after {H}'s answer or step in then=<session>.")
_ASK_FORM = "ask=\"Decide: … · Recommend: … · Stakes: … · By: …\""
_OWNER_GAP = "{what} would be left with {H} as its mover but nothing for him to do: {gap}, so his item page shows no Your step and no ask. "
_OWNER_CREATE = (_OWNER_GAP + "Put it in his state: pass needs=[\"decision\"] with " + _ASK_FORM + ". "
                 "Or give the item to a session: mover=<session> (or name it in needs) and write {H}'s part in a next line that starts `{H}:`.")
_OWNER_UPDATE = (_OWNER_GAP + "Put it in his state: pass step=<one line, the single thing only he does>, or needs=[\"decision\"] with " + _ASK_FORM + ". "
                 "Or give the item to a session: mover=<session> (clear_mover=true, when the session in needs or the project's builder should move it) and write {H}'s part in a next line that starts `{H}:`.")
_OWNER_DATE = (" A date beside {H} as the mover parks his call only as a time wait: until=YYYY-MM-DD, wait_kind=\"time\", wait_basis=<what it waits for, with its date> and mover={H}, with the session that waits in needs "
               "(the ask and options stay on the item and come back as his call at the date; a park of {cap:g} days or less needs his recorded words).")
_ALIVE_MOVER = (". An alive item's mover is {H}, a live session or the project's "
                "background agent: set mover=<that name> (or name the session in needs), or, when nothing can move it now, put it in a wait.")
_INPUT = "{what} waits on {wait} but its input is missing: "
_NO_ANCHOR = "an anchor wait names its anchor: wait_anchor=<url>, or an anchor scoped to the item (anchors tool)"
_NO_EVENT = "the event it expects: wait_event=<what you expect there>"
_CHECK_BACK = " To check back on a date instead, send wait_kind=\"none\" with until=<YYYY-MM-DD> and wait_reason."
_PICKER = (". Set mover=<{H}, a live session or the project's background agent> "
           "(when it is unset, the first session in needs, else the project's builder or fallback agent, takes it).{drop}")
_SNOOZE = ("{what} waits on a time (until {wake}) with no reason: a time wait carries {H}'s words (his answer on the item, or said=[{{tag: Acked-by, quote, msg}}] with a quote that "
           "parks, waits, says until or names a date) or a real outside date (wait_basis=\"<what happens> YYYY-MM-DD\"). {cause}")
_NO_DATE = "a date with no park is a wait until it (outside a hand-off) and the item reads as waiting (a front agent's own date on work another session moves is refused: that result lands through stackshot)."
_SNOOZE_NEAR = (_SNOOZE + "A park of {cap:g} days or less needs {H}'s recorded words, and a wait_basis sent with a date this near is dropped, so adding one does not help. "
                "Four forms work, in this order: (1) to only check back on work you keep moving, this call without wait_kind and wait_basis, with a bare until and a wait_reason: until=\"{day}\", wait_reason=\"<what you check then>\", where that moves a stored date later, also mark a step done or dropped or write the next step in it; "
                "(2) {H}'s sentence verbatim as plain text, said=\"<his words>\", which the server finds in your own transcript (no message id), also from a front agent; (3) ask him to answer on the item, then send wait_kind=\"time\" with the until and no said; "
                "(4) said=[{{tag: Acked-by, quote: <his sentence verbatim>, msg: <the 36-character uuid of his typed message in your own transcript>}}]. "
                "Or set no date: " + _NO_DATE)
_SNOOZE_FAR = (_SNOOZE + "With neither, a park has no reason: when the work itself needs this window (a soak, a log or data collection, a trial week, a timer you started), "
               "add wait_basis=\"<what the window collects> ends <YYYY-MM-DD>\" (a verifying item's date takes it too, with no park); to only check back on work you keep moving, set no date: " + _NO_DATE + " ")
_NO_END = "{what}'s wait on {wait} has no end: set until=YYYY-MM-DD, the day it comes back to someone when nothing has arrived"


# ---------------------------------------------------------------------------------------------------------------- the decision gates' sentences
_SAY_ALTERNATIVES = (
    "this needs=decision item names alternatives (\u201c{hit}\u201d) in its ask or description but lists no options. "
    "Put each alternative in as one option so {H} reads them on the item and the page draws a card for each, not a bare Yes / No: {form}, and name the recommended one's label in the ask's Recommend part, or reword the ask so it names no alternatives (a yes/no: \u201cDecide: whether to \u2026\u201d). "
    "A yes/no decision lists two options, \u201cApprove\u201d and \u201cDecline\u201d (the one you recommend marked recommended), so {H} gets one-click buttons; an open question (what, which, how, who, when, where, why) lists its answers as options too, or is reworded as a yes/no.{relaunch}")
_SAY_OPEN_QUESTION = (
    "this ask lists no options and its Decide part is an open question (\u201c{decide}\u201d). "
    "The item page would show Yes / No under it, which cannot answer it. "
    "Give {least}\u2013{most} options, each an answer {H} could pick, exactly one recommended, and name the recommended option's label in the ask's Recommend part: {form}. "
    "Or reword the Decide part as a yes/no (pass ask=\u201cDecide: whether to \u2026 \u00b7 Recommend: yes or no \u00b7 Stakes: \u2026 \u00b7 By: \u2026\u201d on the update) with a Recommend part that answers yes or no.{relaunch}")
_SAY_RECOMMEND_STANCE = (
    "this ask lists no options and its Recommend part (\u201c{rec}\u201d) is not a yes or a no. "
    "With no options the item page draws only Yes / No under the ask, which cannot answer a question whose answer is a person, a topic, a date or anything else than a yes or no. "
    "Put the choices as options, {form}, each an answer {H} could pick, exactly one recommended, and name the recommended option's label in the ask's Recommend part. "
    "Or rephrase the Decide part as a yes/no question (\u201cDecide: whether to \u2026\u201d) with a Recommend part of yes or no.{relaunch}")
_SAY_MOCKUP = {
    "canvas_link": "this needs=decision item links canvas {num} in its {where}. Pass canvas={num} (the board draws it on its own line right under the question) and keep the link out of the ask.",
    "link": ("this needs=decision item links a mockup ({hit}) in its {where} but not in its ask. "
             "Put {mockup} in the ask's Decide part, so {H} opens the design from the question he answers: "
             "ask=\"Decide: <what to decide> {mockup} \u00b7 Recommend: \u2026 \u00b7 Stakes: \u2026 \u00b7 By: \u2026\" (\u2264 {most} chars; the link's address counts toward that limit, so keep the words short)."),
    "canvas_words": "this needs=decision item names canvas {num} in its {where} in words. Pass canvas={num} (the board draws \"Canvas {num} · <title>\" on its own line right under the question) and take the words out of the {where}.",
    "words": ("this needs=decision item names {kind} {num} in its {where} in words, with no link in its ask. {Who} cannot open a number: "
              "put the link itself in the ask's Decide part ({form}), {mockup}, so he opens the design from the question he answers: "
              "ask=\"Decide: <what to decide> {mockup} \u00b7 Recommend: \u2026 \u00b7 Stakes: \u2026 \u00b7 By: \u2026\" (\u2264 {most} chars; the link's address counts toward that limit, so keep the words short)."),
}
_LONG_LINK_PAGE = ("a short decision page made for this decision: an artifact, a document, or a mockup page from the web UI, with the decision, its choices and what is at stake on it. "
                   "The long page stays on the project page, not in the ask or its options.")
_LONG_LINK = "{where} links a long page ({hit}), not a decision page. {H} decides from the page the ask links, so "
_SAY_LONG_LINK = {
    "ask": _LONG_LINK + "link " + _LONG_LINK_PAGE,
    "option": _LONG_LINK + ("take the link out of the option and put the link to a short decision page in the ask's Decide part: an artifact, a document, or a mockup page from the web UI, made for this decision, "
                            "with the decision, its choices and what is at stake on it. The long page stays on the project page, not in the ask or its options. The option's line says in words what it is."),
}
_SAY_ONE_DECISION = {
    "second": ("this ask{src} {why}. A decision asks one question, and its answers are the options, so that {H} can decide from the item page alone: ask the first one now "
               "and put the other on its own item (or fold it into the options, one option per combined answer)."),
    "many": ("this ask{src} {why}. One decision per item, so that {H} can decide from the item page alone: split it into one item "
             "per decision, and write each option out in words in the ask or the description (or list them with options=[…])."),
    "code": ("this ask{src} {why}. {H} must be able to decide from the item page alone: write each option out in words in the ask or the "
             "description (or list them with options=[…]), or define each code in the ask or description, e.g. ‘A: …’ or ‘2b = …’."),
}
_SAY_DESIGN_LINK = (
    "this ask names {art} {noun} to approve or pick but carries no link to it. Link the {noun} in the ask: a page {H} can open, not a path on a machine or a summary "
    "(a page in the project's brain or a doc; a link only in the description does not count). Put {shape} in the Decide part, with a short link text so the whole ask stays "
    "within {most} characters: ask=\"Decide: whether to approve the {noun} {shape} · Recommend: … · Stakes: … · By: …\".")
_OWN_STEP = "this needs=decision item {why}. That is his step, not a decision: his Yes would be read as consent, not as the step done. For something {H} does, "
_OWN_STEP_END = ("; the board ticks the step when he says it is done. "
                 "A real choice between options stays a decision (options that name the alternatives, or an open question that lists its answers as options). A step and a real choice are two items, linked with after=.")
_SAY_OWN_ACTION = {
    "create": _OWN_STEP + "create the item without needs=decision, then set step=\"<his action>\" on it by update (a create has no step)" + _OWN_STEP_END,
    "update": _OWN_STEP + "use step=\"<his action>\" instead, and take decision out of needs" + _OWN_STEP_END,
}


# the shape of options=[...] (service/wait_gates.py _gate_options)
_SAY_OPTION_GAP = "option {i} has no {lacks}."
_SAY_OPTION_FORM = (" Each option is one object with a label and a line: {form}. An example that passes: "
                    'options=[{{"label": "Approve", "line": "Ship it now.", "recommended": true}}, {{"label": "Decline", "line": "Keep it as it is.", "recommended": false}}]')
_SAY_OPTIONS = {
    "not_list": "options must be a list: {form}",
    "count": "options takes {least} to {most} entries, got {n}: {form}",
    "not_object": "option {i} is not an object: {form}",
    "gap": _SAY_OPTION_GAP + _SAY_OPTION_FORM,
    "gap_keys": _SAY_OPTION_GAP + " It carries the key{s} {keys}; the form takes label, line and recommended only." + _SAY_OPTION_FORM,
    "link": ("option {i} ({label}) carries a link ({hit}). An option is a clickable card that selects or unselects, so a link in it shows as raw text and can take the select click: "
             "take the link out of the option and put it in the ask's Decide part, where a mockup goes as {mockup}; the option's line says in words what it is."),
    "two_lines": "option {i} ({label}): its label and line are one line each",
    "lone_letter": ("option {i} ({label}) opens with a lone letter ({lead}). The board letters the options itself (A, B, C by place in the list you give), so a letter in a label can cross its own: "
                    "the same option could read as A on the card and B in the label. Name each design of a mockup by name, and use the same words in the mockup and in the options: label=\"One-line strip\", not \"B: one-line strip\"."),
    "label_long": "option {i}'s label is longer than {most} characters; put the detail in its line",
    "line_long": "option {i} ({label}): its line is longer than {most} characters; one sentence",
    "same_label": "two options are labelled {label}",
    "recommended": "exactly one option is recommended (recommended: true), got {n}",
}


# ---------------------------------------------------------------------------------------------------------------- the field and member gates' sentences
_SAY_SUBJECT = {
    "empty": "the subject is empty (once any leading tag is taken off). Name the work that closes the item in a few words.",
    "long": ("the subject is {n} characters and the limit is {limit}. Reword it short (a title names the work in a few words, not a clipped sentence): "
             "the detail goes in the description bullets (and the project page's timeline)."),
    "cut": "the subject ends in \"...\" or an ellipsis, so it reads as cut. Reword it as a whole short title{at_most}; the rest of the thought goes in the description bullets.",
}
_SAY_RECYCLE_ITEM = ("a recycle is not an item. Flag the item whose change needs it: update(<item>, recycle=true), with the "
                     "after-recycle check as its next; when no item covers the change, {when_idle}")
_DESC_FIX = ("write short `- ` bullets, one fact each (at most {max_lines} lines of {line_max} characters; parallel bullets such as batches, steps or parts go under one parent bullet, indented two spaces); "
             "details go on the project page")
_DESC_LONG = "{field} bullet is {n} characters, the limit is {line_max} (a link's URL does not count): \"{line}\"; the server splits a long bullet "
_SAY_DESCRIPTION_FORM = {
    "lines": ("{field} has {n} lines, the limit is {max_lines}: cut {over} (merge related facts into one bullet, or move detail to the project page); "
              "accepted form: `- Goal: <the result you want>` then short `- ` bullets, one fact each, at most {line_max} characters, {max_lines} lines in all, nested ones counted"),
    "marker": "{field} line is not a `- ` bullet: \"{line}\"; " + _DESC_FIX,
    "long_past_cap": (_DESC_LONG + "by itself while the result stays within "
                      "{max_lines} lines, and here it would make {made}: cut {cut} line{s} (merge or drop facts, shorten the long bullets, or move detail to the project page) and send the call again; "
                      "the longest: {longest}: shorten, merge or cut these first; " + _DESC_FIX),
    "long": (_DESC_LONG + "at a sentence end or a space by itself, "
             "and could not split this one (no ordinary space to cut at within a line: a word or link longer than a line, or text spaced only with non-breaking or wide spaces; a bullet with lines indented under it, "
             "or more than {max_lines} lines once split); " + _DESC_FIX),
}
_SAY_DESCRIPTION_TOKEN = ("description contains {token!r} — a description is the live state, never a changelog, so {token!r} may not appear anywhere in it, in any case, even inside a longer word: \"{line}\". "
                          "Write the state instead, e.g. `- PR 12 is merged and live`, not `- Done: PR 12 merged`")
_GOAL = "the description must open with its goal, and {saw}."
_GOAL_FORM = (" The subject names the work that closes the item and the first bullet the finished outcome it reaches: `- Goal: <the result you want, in a sentence>`; "
              "a symptom, a cause or a trigger goes in a later bullet that opens `Problem:`. "
              "Example: the symptom title “X fails when Y” becomes the task title “Make X work when Y”, with `- Goal: X works when Y` as the first bullet "
              "and `- Problem: X fails when Y` as the second. `Goal:` is case-sensitive and sits right after the dash.{retry}")
_SAY_GOAL = {
    "plain": _GOAL + _GOAL_FORM,
    "example": (_GOAL + " Send the description again with that bullet as the goal:\n{example}\n"
                "If that bullet names a symptom, a cause or a trigger, write the finished outcome as the goal and move the bullet to a later bullet that opens `Problem:`." + _GOAL_FORM),
}
_SAY_BARE_URL = ("{field} has a bare URL ({url}) and the page may not draw it as a link. Write it as `[words](url)`, the words saying what the link opens "
                 "(a URL in a code span or a fenced block is fine)")
_SAY_BARE_BOARD_ID = ("{field} writes the item as {bad}, the old single-board id form, which does not say which board it means. Write {board}#{num} for an item of this board"
                      "{this_item}, or the other board's name and number for an item of another board, and send it again")
_SAY_NEXT_COMMAND = ("a next line is only a command: \"{line}\"{more}"
                     ". A command goes inside the line of the step that runs it, never on a line of its own (it would show as a separate step): `{name}: <what to do>, `<the command>`; good: <what {name} sees when it worked>`")
_SAY_NEXT_NAMELESS = ("a line of next names no one: \"{line}\"{more}{hint}. One step is one action with one named actor: {fix}. "
                      "A line under a step that belongs to it starts with `- `; results go on the project page (Current state or a timeline line), never into next")
_SAY_NEXT_HASH = ("a line of next carries the commit hash {hash}: \"{line}\"{more}. A step says what to do next, never where the work stands: put the hash and the results on the project page "
                  "(Current state or a timeline line) and write the action without them; a commit the step acts on follows its verb (`deliver <hash>`), and when the action needs that commit, make the words that name it a link ([that fix](<commit URL>)), which passes")
_SAY_NEXT_REPORT = ("a line of next reads like a report, {kind} (\"{words}\"): \"{line}\"{more}. A step says what to do next, never where the work stands: put the results on the project page "
                    "(Current state or a timeline line) and write the action only, e.g. `my-x: release PR 12`; a step that waits on a state says its condition first "
                    "(`my-x: tell the reviewer once PR 12 is live`)")
_SAY_NEXT_LONG = {
    "after_prefix": ("a line of next is {n} characters after its `<actor>: ` prefix, the limit is {limit} (a link's URL does not count): \"{line}\"; "
                     "cut it by {over} character{s}: next is one short line per next action, each naming who takes it, e.g. `my-x: merge PR 12 once CI is green`; "
                     "results and detail go on the project page (Current state or a timeline line)"),
    "whole": ("a line of next is {n} characters in all, the limit for the whole line is {cap} (the {limit} counts after its `<actor>: ` prefix, which has {room} characters of room; "
              "a link's URL does not count): \"{line}\"; next is one short line per next action, each naming who takes it, with a short name; results and detail go on the project page (Current state or a timeline line)"),
}
_SAY_MEMBER = {
    "you_line": "the line `{line}` opens with `you:`, which names no member, and this board has several ({names}). Open it with the member's name, `{name}: …`",
    "unnamed": ("this item waits on a member ({what}) and names none, and this board has several ({names}). Name the member: mover=<one of {names}>, or open the step's line "
                "or a line of next with the member's name (`<member>: …`)"),
    "two": ("the ask and the step of this item are for different members ({members}). An ask beside a step names the same member: "
            "set mover=<one member> and open the step's line with that name"),
}


# the gates of a wait (service/wait_gates.py, update_waits.py): one row for each, a variant for each refusal
_SAY_BOX_ONLINE = {
    "restricted": "a box_online wait reads the state of a machine, which only a caller who runs the instance is given. Wait on a date or on another event",
    "unknown": "box_online names a machine of the fleet and {machine!r} is not one; the machines are {known}",
    "none_known": "box_online names a machine of the fleet and {machine!r} is not one; the server knows no machine yet",
    "online": ("{fleet} is online now (its puller last checked in at {seen}), so there is nothing to wait for. If it is really down, the same write is accepted once {mins:g} minutes have passed since that "
               "check-in, that is after {until}; otherwise hand the item to the step that follows, or wait for something that has not happened"),
}

# The argument gates of create, update and complete, and the close and after gates (service/gates.py): a variant that does not stand alone is a part another variant of its row takes in a slot.
_SAY_NEEDS = {
    "not_list": "needs is a list of decision, external and session names (or one comma-separated string)",
    "kind": "needs {name!r} is not allowed here; the kinds are {kinds}",
}

_SAY_OBSERVERS = {
    "not_list": "observers is a list of session names (or one comma-separated string)",
    "unknown": "observer {name!r} names no session: a pane's name, a transcript id, a cse_… id, or a session a project page lists",
}

_SAY_TELL_HIM = (
    "tell_him records that {member} asked a front agent to tell him about this item, so the write carries his own words: said=[{{tag: Acked-by, quote: his sentence verbatim, msg: the uuid of his message}}], "
    "checked against the transcript (an unchecked one is not enough). Without it nothing is recorded; tell_him=\"none\" takes an ask back without it.")

_SAY_WORK_WRITER = (
    "the status of a step on {item} is written by its mover ({owner}) or a session named in its needs ({named}); "
    "{writer} is neither. Have its mover name you in needs (needs=[…, {writer!r}]), or pass the step to it.")

_SAY_DRAFT_ARGS = {
    "not_string": "draft is a string, the text exactly as {member} is to paste it",
    "with_clear": "clear_draft drops the draft; it does not go with a new one",
    "long": "draft is at most {max} characters (got {got}); a longer text goes in a document, and the step links it",
}

_SAY_DRAFT_HEAD = {
    "no_draft": "draft_head describes the draft's header; pass the draft too (the body text to paste), or leave draft_head out",
    "no_gmail_link": "draft_head in_gmail_draft says the text is in the Gmail draft, so the box is not drawn; links must then hold that Gmail draft (https://mail.google.com/...) to open it",
}

_SAY_BRIEF_ARGS = {
    "not_string": "brief is a string, the item's brief written as lines: Question, Recommendation, Next, Risk when there is a real one",
    "with_clear": "clear_brief drops the item's brief; it does not go with a new one",
    "long": "brief is at most {max} characters (got {got}); say less, and link a document for the rest",
}

_SAY_HAPPENED_ARGS = {
    "not_string": "happened is a string, one sentence on what happened and why",
    "long": "happened is one sentence of at most {max} characters (got {got}); say what happened and why in fewer words",
}

_SAY_STATE_ARGS = {
    "withdraw_with_supplies": 'step="none" withdraws the step and supplies sets a wait on another item: pass one of them',
    "step_form": "{why}{unsplit}",      # why is states.step_problem's
    "unsplit": " (the server did not split it into lines of next: {note})",
    "long": "{field} is one line of at most {max} characters — got {got}",
    "step_and_supplies": "step is a step for the person it names and supplies says what another item gives this one (a wait on that item): pass one of them",
}

_SAY_MODEL_ARGS = {
    "clear_clash": "clear_{flag} drops {dropped}; it does not go with a new {given}{instead}",
    "kind_replaces": ". The new wait_kind takes the place of the stored kind: send this call again without clear_wait",
    "kept": ", and for {stays}, which the item stores and would keep beside the new kind, send the new wait's own value or {nones} to drop {them}",
}

_SAY_AFTER = {
    "not_list": "after is a list of item ids (or one comma-separated string)",
    "missing": "after names {name}, which does not exist",
    "self": "{item} cannot wait on itself",
    "closed": "{other} is already {status}{outcome}; after names open items that must close first",
    "loop": "a loop: {other} itself waits on {item}{after}, so {item} cannot wait on {other}{take}",
    "loop_take": "; take {other} out of waits[{line}] or end its wait on {item} first",
}

_SAY_UNTIL = {
    "ask_by_past": ("on a relay or event wait {param} is its ask-by day, YYYY-MM-DD with no time of day, and a day falls due at 00:00 of that day: {final} is already past (got {got!r}); "
                    "give tomorrow at the earliest, {param}={tomorrow}"),
    "shape": "until is YYYY-MM-DD or YYYY-MM-DDTHH:MM ({tz}), a real date (got {got!r})",
    "past": "until must be in the future ({tz})",
}

_SAY_CLOSE = {
    "missing": "closing {item} needs {missing}; {form}.{tail}",
    "form": ('accepted form: complete(item_id="{item}", sender="my-x", outcome="done", reason="<one line: the end state and why it closes>", outcome_text="- <how it ended>"); '
             'outcome is done | dropped | superseded, and superseded takes superseded_by="<board name>#M" too'),
    "no_default": " {text}.",
    "state_marked": " {item} is marked `State handling:`, so its outcome_text also needs the live data read: {hint}.",
    "unrecorded": "outcome unrecorded means the item closed before the model with no outcome in its record; only the migration writes it. A close says how it ended: {outcomes}",
    "outcome": "outcome must be one of {outcomes} — got {got!r}",
    "reason_lines": "reason is one line: the end state reached and why the item closed",
    "reason_long": ("the reason is {got} characters and the limit is {max}. Shorten it to the end state reached and why the item closed; "
                    "the detail goes in the outcome_text bullets (and the project page's timeline).{cut}"),
    "superseded_outcome": "superseded_by goes with outcome=superseded, not {outcome}",
    "superseded_self": "{item} cannot be superseded by itself",
    "superseded_missing": "superseded_by names {name}, which does not exist; name the item that replaces {item}",
}

_SAY_CLOSE_STEPS = (
    "{item} is not closed and nothing is ticked. To close it now, mark {those} in the closing call itself: "
    "update(item_id=..., status=\"completed\", outcome=..., reason=..., outcome_text=..., sender=..., dropped={n}) "
    "(done={n} when {their} work was done; the complete tool takes no marks). Otherwise leave the item open: ask the session that owes {them} to finish, or mark your own steps with update (done=[n]). "
    "A close ticks only the steps you wrote or that open with your name, and a step another session still owes stays open. Still open and not yours: {lines}{more}.")

_SAY_WAIT_CAP = (
    "a wait runs at most {cap:g} days from the item's last move ([waiting] cap_days), and this {what} ({shown}) is {days:.0f} days out. "
    "A longer one needs {member}'s words behind it: ask {member} to answer on the item (his answer there counts until the item moves again); "
    "or, when his words are in your own transcript on this box, pass said=[{{tag: Acked-by, quote: his sentence verbatim, msg: the uuid of his message}}] "
    "(checked against the transcript, a message from the last {cap:g} days); or, as a front agent relaying his typed words, pass said=\"<his sentence verbatim>\" once sala has vouched for it (sala makes that call over its own key; a plain connector vouches for nothing); or, when the item waits for a date outside the board (a vendor's reply date, a release freeze), "
    "pass wait_basis=\"<what happens> YYYY-MM-DD\" with it; or set a {what} within {cap:g} days and set it again then.")

_SAY_WAIT_BASIS = {
    "completed": "a completed item waits for nothing; wait_basis goes with an open item's wake",
    "no_wake": ("wait_basis explains the wake of a time wait (a park's or a verifying item's), or a wake past the cap, by the real-world date it waits for, and this item has no wake date. A park with no date is refused too: "
                "give the date (until=YYYY-MM-DD with wait_kind=\"time\", the date the outside event or {member}'s words give) and the basis with it"),
    "not_needed": ("wait_basis is not needed: this wake ({wake}) is {days:.0f} days out, within the {cap:g} days a wait may run "
                   "([waiting] cap_days). It is for the wake of a time wait (a park, or a verifying item), which carries a reason at any length, and for a wake past the cap; a date alone within the cap is a wait on its own and needs none"),
    "too_far": ("wait_basis stands for a wake at most {most} days from now, and this wake ({wake}) is {days:.0f} days out. "
                "A wait that long is not a basis for the cap but a date to set again nearer the time"),
    "length": "wait_basis is one line of 12 to 300 characters, what the wait stands on and its date (\"The API token expires 2099-09-19\") — got {got}",
    "date": ("wait_basis must name the real-world date the wait stands on as a real YYYY-MM-DD, from the wake or ask-by day ({day}) to "
             "{window} days after it: {why}. \"The vendor visits Tue 2099-03-10 14:00\" on a wake of 2099-03-10 is a basis; "
             "a date years off, or one that is not on the calendar, is a way around the rule. "
             "The forms it takes are \"<what happens> YYYY-MM-DD\" and, for a window the work itself needs, \"<what the window collects> ends YYYY-MM-DD\". "
             "Send the same call again with wait_basis={example}, the date being the day the wait ends"),
}

_SAY_ITEM_ANSWERED = {
    "missing": "item_answered names {item}, which does not exist",
    "own": "{item} cannot wait on its own answer (item_answered names the decision item whose answer wakes this one)",
    "closed": "{item} is already {status}, so no answer will come; nothing to wait for",
    "no_decision": "item_answered names {item}, which asks no decision now (needs is {needs}), so no answer would come. Wait on its close with after=[{shown}], or name the item that asks it",
}

_SAY_EVENT_WAIT = {
    "past_backstop": ("{field} {value} is not after now, so the event wait would end the moment it is stored. A day falls due at 00:00 of that day in the instance timezone, so today's date is already past: "
                      "give a later day (tomorrow at the earliest) or a time later today"),
    "foreign_release": "pr_released is release.sh's event and release.sh releases only {own}'s pull requests and those of [released.repos] ({why}); wait for {repo}#{n} with pr_merged {repo}#{n}",
    "live": "PR #{n} is already merged and live, so there is nothing to wait for. Hand the item to the step that follows it, or wait for something that has not happened",
    "merged": "{pr} is already merged, so there is nothing to wait for. Hand the item to the step that follows it",
    "dead": "{pr} {dead}, so it will never merge",
}

_UNLISTED = "wait_anchor {url} is not on {whose}'s anchors list, so nothing watches it and the wait would end only at its backstop. Add the anchor first: "
_SAY_ANCHOR_WAIT = {
    "not_served": "wait_anchor {url} is never read for this board: {why}. {way}",
    "no_hub": "wait_anchor {url} would never end this wait: this board runs no agent and no anchor-hub reads it. Set wait_kind to time with a date to look again.",
    "shape": ("wait_anchor {url!r} is not an anchor shape the anchors tool accepts, so it can never be on the list ({shapes}). "
              "Set wait_anchor to a link of one of those shapes, add it to the anchors list, then set the wait"),
    "gmail": "wait_anchor {url!r} is a Gmail query the matcher cannot evaluate ({problem}), so it can never be on the list. {terms}",
    "own_account": "wait_anchor {url} reads a person's own account or a channel directly, which a shared board never watches. {way}",
    "unlisted_create": _UNLISTED + ("add it project-wide first: anchors(project=\"{project}\", add=[\"{url}\"]); or create the item without the wait, "
                                    "then anchors(project=\"{project}\", add=[\"{url}\"], items=[<its id>]), then set the wait"),
    "unlisted_update": _UNLISTED + "anchors(project=\"{project}\", add=[\"{url}\"], items=[\"{shown}\"]), then set the wait again",
}

_SAY_WAIT_LIST = {
    "completed": "a completed item waits on nothing; waits goes with an open item",
    "no_backstop": "a list needs its backstop day, so until cannot be none beside waits: pass until=<date>, or clear_wait=true to end the wait",
    "later_day": ("waits=[] ends the list, and until={new} beside it would be a later day than the list's backstop day {old}: moving a date out is not progress. Send waits=[] alone to end the wait "
                  "(or until={old} or earlier to wait on that date alone)"),
    "single_waits": ("waits is a wait on a list and does not go with {names}: put each thing waited on in a line of waits and the backstop day in until ({form}); "
                     "clear_wait=true ends a wait on its own"),
    "mode_without_waits": "wait_mode is the mode of a list and goes with waits; to change the mode of a list the item stores, send its lines again with the new wait_mode (what has arrived is kept)",
    "mode_with_clear": "wait_mode does not go with a clear of the list (waits=[])",
    "line": "waits[{i}]: {why}",
    "time_form": "waits[{i}]: a time line's until is YYYY-MM-DD or YYYY-MM-DDTHH:MM ({tz}), a real date (got {got!r})",
    "time_past": "waits[{i}]: a time line's until must be in the future ({tz})",
    "repeat": "waits[{again}] repeats waits[{first}] (the same {kind} line twice); give each wait once",
    "no_backstop_day": "a list needs its backstop day, the day the item comes back at the latest whatever has arrived: pass until=YYYY-MM-DD (or YYYY-MM-DDTHH:MM) beside waits",
    "after_backstop": "waits[{i}] is a date ({until}) later than the backstop day {backstop}, so it could never arrive before the item comes back: give an earlier date or a later until",
}


def rules() -> tuple[Rule, ...]:
    """The table. A function and not a constant, so that the mutation run (tests/_refusal_mutants.py) follows the call from `check` into each rule."""
    return (
        Rule("alarm", _alarm_words,
             '{field} uses "{word}": {H} reads this, so say what happened in everyday words ({repl}), and write the line again.' + _BACKTICKS),
        Rule("description", _thick_description, _SAY_DESCRIPTION),
        Rule("filler", _placeholders,
             "{field} holds a placeholder ({held!r}): write the real {field}, or leave it out until it is known."),
        Rule("next_windows", _his_command_lines, "{why}"),      # the sentences are step_commands', which the step's own check gives too
        Rule("paste_unboxed", _his_paste_lines, "{why}"),
        Rule("next_unnamed", _unnamed_line,
             "next line {line!r} does not say who takes it{hint}: start every line with `<name>: ` where name is {H}, a session, the project's background agent or the outside party who takes the step "
             "(for example `{H}: run …`, `<session>: …` or `Kim: …`); a name in the line's body is not enough." + _BACKTICKS),
        Rule("next_defers", _unwaited_line, {
            "his_call": _DEFERS + ("{what} is on {H}'s call (needs decision), and an item on his call does not wait after another item (after=… with until=… is not for it): write the line without the deferring word ahead of the id (\"see {first}\"), "
                                   "or, when the other item carries the question, move the ask there.") + _BACKTICKS,
            "create": _DEFERS + _SET_AFTER + _OR_A_DAY,
            "update": _DEFERS + _SET_AFTER + "; add supplies=<one line: what {their} output gives this item> to say what it takes from {it}" + _OR_A_DAY}),
        Rule("next_wait", _next_wait_line,
             "next line {line!r} reads as a wait ({why}) on an alive item, and next is only the action someone takes now. " + _SET_THE_WAIT
             + "or reword the line as the action someone takes now, or write the action; what happened goes on the page." + _BACKTICKS),
        Rule("work_wait", _work_wait_line,
             "work line {line!r} reads as a wait ({why}) on an alive item, and a work line says what is done now. " + _SET_THE_WAIT
             + "or write the work line as what is done now; what happened goes on the page." + _BACKTICKS),
        Rule("second_mover", _two_movers, {
            "sessions": "needs names more than one mover ({who})" + _SECOND_MOVER,
            "beside_decision": "needs names more than one mover (decision plus {who})" + _SECOND_MOVER,
            "one_beside_decision": "needs names more than one mover (decision plus {who})" + _SECOND_MOVER + " Here that is the same call with needs=[\"decision\"] and then=\"{who}\"."}, on="any"),
        Rule("decision_hold", _parked_call,
             "needs holds decision together with a park: an item on {H}'s call is on his move, and a park is not. To park the call for a date, hand the item to the session that waits "
             "(needs=[<session>]; the ask and options stay on the item as written) and park it with until=YYYY-MM-DD, wait_kind=\"time\", wait_basis=<what it waits for, with its date> and mover={H}: it shows as waiting until the date, "
             "and at the date it is his call again, needs decision with its ask, if it had one, and its options, no rewrite. Or keep the item on his move and release the park (clear_hold=true).", on="any"),
        Rule("mover_state", _agent_on_his_state,
             "{what} has {clash}. An item that is {H}'s makes him the mover: leave mover out, or set mover={H}, and name {who} in then={who} "
             "(his answer or Done hands the item to them). To give the item to {who} now, take decision out of needs and name a session as mover instead.", on=_model.ALIVE),
        Rule("owner_mover", _owner_with_nothing,
             {"create": _OWNER_CREATE, "create_dated": _OWNER_CREATE + _OWNER_DATE, "update": _OWNER_UPDATE, "update_dated": _OWNER_UPDATE + _OWNER_DATE}, on=_model.ALIVE),
        Rule("mover", _no_mover, {
            "named": "{what} is alive and its mover, {label}, {why}" + _ALIVE_MOVER,
            "unnamed": "{what} is alive and it names no mover (no session in needs, and no project builder or fallback agent)" + _ALIVE_MOVER}, on=_model.ALIVE),
        Rule("wait_input", _wait_without_input, {
            "time": _INPUT + "a time wait needs its date: until=YYYY-MM-DD with wait_kind=\"time\" (a verifying state's end date is its until).{drop}",
            "anchor": _INPUT + _NO_ANCHOR + "." + _CHECK_BACK + "{drop}",
            "anchor_event": _INPUT + _NO_EVENT + "." + _CHECK_BACK + "{drop}",
            "anchor_both": _INPUT + _NO_ANCHOR + " and " + _NO_EVENT + "." + _CHECK_BACK + "{drop}",
            "item": _INPUT + "an item wait names the items it waits after: after=[\"board#N\"].{drop}",
            "event": _INPUT + "{why} (wait_event=<the event>).{drop}",
            "relay": _INPUT + "a relay wait names the party or event {H} relays: wait_event=<who or what>.{drop}"}, on=_model.WAITING),
        Rule("post_wake", _no_post_wake_mover, {
            "named": "{what}'s wait: the mover who takes it then, {label}, {why}" + _PICKER,
            "unnamed": "{what}'s wait: it names no mover to take it then (no session in needs, and no project builder or fallback agent)" + _PICKER}, on=_model.WAITING),
        Rule("snooze", _unreasoned_time_wait, {
            "near": _SNOOZE_NEAR,
            "far_ok": _SNOOZE_FAR + "To keep the park, send the same call again with wait_basis=\"<what the window collects> ends {day}\".",
            "too_far": _SNOOZE_FAR + "A basis stands for a date at most {most} days out, and this date ({day}) is further: set a nearer one."}, on=_model.WAITING),
        Rule("no_end", _wait_without_end, {
            "relay": _NO_END + ".{drop}",
            "other": _NO_END + " (a backstop date does the same).{drop}"}, on=_model.WAITING),
        Rule("alternatives", None, _SAY_ALTERNATIVES, on=CALLED),
        Rule("open_question", None, _SAY_OPEN_QUESTION, on=CALLED),
        Rule("recommend_stance", None, _SAY_RECOMMEND_STANCE, on=CALLED),
        Rule("mockup", None, _SAY_MOCKUP, on=CALLED),
        Rule("long_link", None, _SAY_LONG_LINK, on=CALLED),
        Rule("one_decision", None, _SAY_ONE_DECISION, on=CALLED),
        Rule("design_link", None, _SAY_DESIGN_LINK, on=CALLED),
        Rule("own_action", None, _SAY_OWN_ACTION, on=CALLED),
        Rule("options", None, _SAY_OPTIONS, on=CALLED),
        Rule("subject", None, _SAY_SUBJECT, on=CALLED),
        Rule("recycle_item", None, _SAY_RECYCLE_ITEM, on=CALLED),
        Rule("description_form", None, _SAY_DESCRIPTION_FORM, on=CALLED),
        Rule("description_token", None, _SAY_DESCRIPTION_TOKEN, on=CALLED),
        Rule("goal", None, _SAY_GOAL, on=CALLED),
        Rule("bare_url", None, _SAY_BARE_URL, on=CALLED),
        Rule("bare_board_id", None, _SAY_BARE_BOARD_ID, on=CALLED),
        Rule("next_command", None, _SAY_NEXT_COMMAND, on=CALLED),
        Rule("next_nameless", None, _SAY_NEXT_NAMELESS, on=CALLED),
        Rule("next_long", None, _SAY_NEXT_LONG, on=CALLED),
        Rule("next_hash", None, _SAY_NEXT_HASH, on=CALLED),
        Rule("next_report", None, _SAY_NEXT_REPORT, on=CALLED),
        Rule("member", None, _SAY_MEMBER, on=CALLED),
        Rule("box_online", None, _SAY_BOX_ONLINE, on=CALLED),
        Rule("item_answered", None, _SAY_ITEM_ANSWERED, on=CALLED),
        Rule("event_wait", None, _SAY_EVENT_WAIT, on=CALLED),
        Rule("anchor_wait", None, _SAY_ANCHOR_WAIT, on=CALLED),
        Rule("wait_list", None, _SAY_WAIT_LIST, on=CALLED),
        Rule("wait_cap", None, _SAY_WAIT_CAP, on=CALLED),
        Rule("wait_basis", None, _SAY_WAIT_BASIS, on=CALLED),
        Rule("needs", None, _SAY_NEEDS, on=CALLED),
        Rule("observers", None, _SAY_OBSERVERS, on=CALLED),
        Rule("tell_him", None, _SAY_TELL_HIM, on=CALLED),
        Rule("work_writer", None, _SAY_WORK_WRITER, on=CALLED),
        Rule("draft_args", None, _SAY_DRAFT_ARGS, on=CALLED),
        Rule("draft_head", None, _SAY_DRAFT_HEAD, on=CALLED),
        Rule("brief_args", None, _SAY_BRIEF_ARGS, on=CALLED),
        Rule("happened_args", None, _SAY_HAPPENED_ARGS, on=CALLED),
        Rule("state_args", None, _SAY_STATE_ARGS, on=CALLED),
        Rule("model_args", None, _SAY_MODEL_ARGS, on=CALLED),
        Rule("after", None, _SAY_AFTER, on=CALLED),
        Rule("until", None, _SAY_UNTIL, on=CALLED),
        Rule("close", None, _SAY_CLOSE, on=CALLED),
        Rule("close_steps", None, _SAY_CLOSE_STEPS, on=CALLED),
    )


# ---------------------------------------------------------------------------------------------------------------- the judgement
WAIT_DROP_HINT = " If the item should not wait, drop the wait with update clear_wait=true (wait_kind, wait_anchor, wait_event and until go together)."


def counted_movers(needs: list[str], project: str, ctx: Ctx) -> list[str]:
    """The sessions in a needs list that the second_mover guard counts as movers: every session that is not a background agent of the project (a background agent of the project is named
    into needs by the server itself and is never a second mover)."""
    return [x for x in needs if x.lower() not in _states._KINDS and not ctx.background_of(x, project)]


def second_mover_in(needs: list[str], project: str, ctx: Ctx) -> bool:
    """Would a needs list be refused as naming more than one mover: more than one counted mover, or decision beside one? The guard's own test, so a writer that edits needs (the server's naming of an agent included) reads it the same way."""
    movers = counted_movers(needs, project, ctx)
    return len(movers) > 1 or ("decision" in [x.lower() for x in needs] and bool(movers))


def _wait_text(w: "_model.Wait", meta: "dict[str, Any] | None" = None) -> str:
    return {"time": "a time", "anchor": "an anchor event", "item": "another item's close", "relay": f"news only {_owner_display(meta)} relays", "event": "a fleet event", "list": "several things"}.get(w.kind, w.kind)


def check(item: dict[str, Any], ctx: Ctx, *, touched: "frozenset[str] | set[str] | None" = None, gid: str = "", after_open: Callable[[dict[str, Any]], Any] | None = None,
          anchored: Callable[[dict[str, Any]], Any] | None = None, needs: list[str] | None = None, hold: bool | None = None, one_mover: bool = True, until_wait: bool = False, date_given: bool = False, hold_given: bool = False, basis_kept: bool = False,
          next_text: str | None = None, windows_text: str | None = None, creating: bool = False, defers_text: str | None = None, work_text: str = "",
          named_open: Callable[[str], str] | None = None, canon: Callable[[str], str] | None = None, old_end_ok: bool = False, date_ends: bool = False, said_in: "list[dict[str, Any]] | None" = None) -> tuple[list[Problem], list[str]]:
    """(what the item, as the write leaves it, has wrong, the broad wait words its next uses). `item` is the open item after the write (a dict with status, subject, metadata);
    `touched` the fields the write sets (None: all of them: a create, a report); `needs` and `hold` override what the metadata says (the server's own naming of the writer in
    needs is not a mover the writer made; a hold the old rule drops silently is still a hold the write set). `next_text`: the lines of next the write itself set, when next is kept by writer and the write left
    other sessions' lines in place: the text guards on next judge these, not lines another session wrote and this write did not touch (None: all of next). `windows_text`: the same for the Windows-command guard on his next lines, which
    never rejudges a stored line: an update passes the lines it sets ("" when it leaves next alone, whatever else it judges whole), a create or the report None (all of next). `until_wait`: the wait stands on a stored `until` (a wait on the date alone carries no snooze reason: that guard judges a time wait stated as one). `date_given`, `hold_given`: this write gives the date, and hold=true beside it (the snooze guard judges only a date a write gives to a time wait stated as one). `basis_kept`: the item as stored already holds a time wait (gates.basis_held), whose update keeps a wait_basis sent with a date within the cap instead of dropping it: the snooze refusal then advises the basis. `said_in`: the `said` entries this write carried (gate_said's result), so the snooze refusal can say why none of them is his recorded words; None when the caller does not know. `creating`: the write is a create, whose refusals offer only the fixes a create can make (it takes no state and no clear_mover). `defers_text`, `named_open`, `canon`: the next_defers guard. `defers_text` = the lines of next the write sets ("" when it leaves next alone: a stored line is never rejudged; None, a create or the report, judges all of next);
    `work_text`: the step status line this write sets (the update tool's `work`, not a done or cleared one), judged with work_wait on an alive item; "" judges none (a create, the report, a write that sets no status line).
    `named_open("board#N")` → the store id of that item when it exists and is open, else "" (the guard is off without it); `canon(id)` → an id as `after` stores it. A closed item is never judged. `old_end_ok`: an ask_by with no wait_kind counts as the wait's end: the update sets nothing of the wait (the audit's wait-end rule asks the mover for the repair), or it gives the ask_by itself (stored as a date that is read). `date_ends`: this write gives a date that replaces such an old ask_by, and that date is the end."""
    if is_completed(item):
        return [], []
    m = meta_of(item)
    full = touched is None
    tch = frozenset(touched or ())
    state_run = full or bool(tch & STATE_FIELDS)
    what = ctx.shown(gid) if gid else "this item"
    H = _owner_display(m)
    nds = _wt.needs_of(m) if needs is None else list(needs)
    held = bool(m.get("hold")) if hold is None else hold
    mod = None
    try:
        mod = _model.derive(item, ctx.now, after_open, anchored)
    except Exception:  # noqa: BLE001  — a reading that fails judges nothing
        mod = None
    write = Write(item=item, meta=m, ctx=ctx, gid=gid, what=what, who=H, model=mod, needs=nds, touched=None if full else tch, next_=m.get("next") if next_text is None else next_text,
                  windows_text=windows_text, defers_text=defers_text, work_text=work_text, creating=creating, named_open=named_open, canon=canon, held=held, one_mover=one_mover,
                  anchored=anchored, until_wait=until_wait, date_given=date_given, hold_given=hold_given, basis_kept=basis_kept, old_end_ok=old_end_ok, date_ends=date_ends, said_in=said_in)
    judged: set[str] = set()      # the Rule.on of the state rules that run
    if state_run and mod is not None:
        judged.add("any")
        if mod.state == _model.ALIVE:
            judged.add(_model.ALIVE)
        elif mod.state == _model.WAITING and mod.wait is not None:
            judged.add(_model.WAITING)
    out: list[Problem] = []
    for rule in rules():
        if rule.find is None or (rule.on and rule.on not in judged):      # a CALLED row has no finder
            continue
        for found in rule.find(write):
            out.append(Problem(rule.key, _sentence(rule, found.slots, found.variant), found.field))
    return out, write.flags


def delivered_hold(m: dict[str, Any]) -> bool:
    """Is the item held by the server's own close of a request item (service/checks.py delivered_hold): needs external, the check `delivered <session> <message id>` and the mover's kept close in `delivered`.
    It waits for the reply to be drawn, which the check ends: a relay's event and end day are not its input, so the wait guards do not judge it."""
    return clean(m.get("check")).startswith("delivered ") and isinstance(m.get("delivered"), dict)


def refusal(problems: list[Problem]) -> str:
    """The ToolError text for a write's problems: one sentence each."""
    if len(problems) == 1:
        return "Refused: " + problems[0].text
    return f"Refused: {len(problems)} problems. " + " ".join(f"({i}) {p.text}" for i, p in enumerate(problems, 1))


# ---------------------------------------------------------------------------------------------------------------- the report on the items already there
@dataclass
class Report:
    """What the guards would refuse on the items in the store: per guard the ids; the closed items without an outcome; the next lines that carry broad wait words; and how many
    open items rest on a default (a mover or a post-wake mover the model filled in), which a write does not refuse."""
    open: int = 0
    closed: int = 0
    ids: dict[str, list[str]] = field(default_factory=dict)
    flagged: list[str] = field(default_factory=list)
    defaulted: dict[str, int] = field(default_factory=dict)
    examples: dict[str, str] = field(default_factory=dict)

    def count(self, key: str) -> int:
        return len(self.ids.get(key, ()))


def report(items: dict[str, dict[str, Any]], ctx: Ctx | None = None, *, anchors: dict[str, list[dict[str, Any]]] | None = None, one_mover: bool = True) -> Report:
    """Run every guard over every open item, as a create would (all fields), and list the closed items that lack an outcome. `items` is {gid: item}. Existing items are
    only read."""
    ctx = ctx or Ctx()
    rep = Report()
    scoped = _ascope.scoped_map(anchors if anchors is not None else _anc.load())      # the anchors that count for each item, from every project's page, read once
    def after_open(it: dict[str, Any]) -> list[str]:
        return [g for g in _wt.after_of(meta_of(it)) if is_open(items.get(g) or {})]
    for gid, it in sorted(items.items(), key=lambda t: (t[0][:1], int("".join(c for c in t[0] if c.isdigit()) or 0))):
        if is_completed(it):
            rep.closed += 1
            if not clean((meta_of(it)).get("outcome")):
                rep.ids.setdefault(CLOSED_NO_OUTCOME, []).append(gid)
            continue
        if not is_open(it):
            continue
        rep.open += 1
        m = meta_of(it)
        anchored = (lambda _it, _g=gid: bool(scoped.get(_g)))
        try:
            probs, flags = check(it, ctx, touched=None, gid=gid, after_open=after_open, anchored=anchored, one_mover=one_mover)
            mod = _model.derive(it, ctx.now, after_open, anchored)
        except Exception:  # noqa: BLE001  — one unreadable item never stops the report
            continue
        for p in probs:
            rep.ids.setdefault(p.key, [])
            if gid not in rep.ids[p.key]:
                rep.ids[p.key].append(gid)
                rep.examples.setdefault(p.key, f"{gid}: {p.text}")
        if flags:
            rep.flagged.append(gid)
        if mod.state == _model.ALIVE and not mod.mover_explicit:
            rep.defaulted["mover"] = rep.defaulted.get("mover", 0) + 1
        if mod.state == _model.WAITING and mod.wait is not None and not mod.wait.mover_explicit:
            rep.defaulted["picker"] = rep.defaulted.get("picker", 0) + 1
    return rep


def owner_mover_rows(items: dict[str, dict[str, Any]], ctx: Ctx | None = None, *, anchors: dict[str, list[dict[str, Any]]] | None = None) -> list[dict[str, str]]:
    """The open items that already have the owner_mover mismatch (the owner is the mover but the item is in no state of his): per item its id, subject, mover, state and creator
    (metadata.owner as the session is named now: `ctx.label`), plus what is missing. The dry run of the guard, read only: tools/model_guard_report.py --owner-mover."""
    ctx = ctx or Ctx()
    scoped = _ascope.scoped_map(anchors if anchors is not None else _anc.load())      # the anchors that count for each item, from every project's page, read once
    after_open = lambda it: [g for g in _wt.after_of(meta_of(it)) if is_open(items.get(g) or {})]
    rows: list[dict[str, str]] = []
    for gid, it in sorted(items.items(), key=lambda t: (t[0][:1], int("".join(c for c in t[0] if c.isdigit()) or 0))):
        if not is_open(it):
            continue
        m = meta_of(it)
        anchored = (lambda _it, _g=gid: bool(scoped.get(_g)))
        try:
            mod = _model.derive(it, ctx.now, after_open, anchored)
            gap = owner_mover_gap(m, mod)
        except Exception:  # noqa: BLE001  — one unreadable item never stops the dry run
            continue
        if gap:
            owner = clean(m.get("owner"))
            rows.append({"id": gid, "subject": clean(it.get("subject")), "mover": mod.mover, "state": mod.today + (" (derived)" if mod.today_derived else ""),
                         "creator": ctx.label(owner) if owner else "none", "gap": gap})
    return rows


def brief_line(rep: Report) -> str:
    """One short line for the brief: `model guards would refuse on existing items: mover 3 · wait input 12 · …` ("" when nothing would be refused)."""
    parts = [f"{LABELS[k]} {rep.count(k)}" for k in GUARDS if rep.count(k)]
    if rep.count(CLOSED_NO_OUTCOME):
        parts.append(f"closed without an outcome {rep.count(CLOSED_NO_OUTCOME)}")
    return ("model guards would refuse on existing items: " + " · ".join(parts)) if parts else ""


def full_text(rep: Report, shown: Callable[[str], str] = str, with_examples: bool = True) -> str:
    """The whole report for the audit: the counts and the ids per guard, an example refusal each, what is flagged and what rests on a default."""
    lines = [f"model guards on {rep.open} open and {rep.closed} closed items (read only; nothing was refused or changed)"]
    for k in (*GUARDS, CLOSED_NO_OUTCOME):
        ids = rep.ids.get(k, [])
        label = LABELS.get(k, "closed without an outcome")
        lines.append(f"{label}: {len(ids)}" + (": " + ", ".join(shown(g) for g in ids) if ids else ""))
        if with_examples and ids and k in rep.examples:
            lines.append("  e.g. " + rep.examples[k][:300])
    lines.append(f"flagged for broad wait words in next (when, once, after, until; accepted, not refused): {len(rep.flagged)}" + (": " + ", ".join(shown(g) for g in rep.flagged) if rep.flagged else ""))
    lines.append("resting on a default (the model filled it in; a write does not refuse it): " + (", ".join(f"{k} {v}" for k, v in sorted(rep.defaulted.items())) or "none"))
    return "\n".join(lines)
