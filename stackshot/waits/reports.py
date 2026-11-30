"""reports.py — does a background agent's message to a front agent clearly only report?

the owner's rule: a front agent (a session he talks to) is woken by a message only when it has something to do or to tell him. A builder's
`[for <owner>]` message that only reports done work on a board item wakes the pane for nothing: the item already carries the state. So
the message tool (service/messaging.py `_builder_report`) writes such a message onto the item it names and delivers it to nobody.

A list of ask words always misses some ("awaits your merge", "Take X", a fact he must know that has no ask word in it), so the test
is turned around: **only what clearly reads as a status report is held back; everything else is delivered.** A text is a
report only when ALL of these hold, and `report_doubt` names the first that does not:

  1. no `?` anywhere (a URL's included) and no fenced block; a code span only when it is an id, sha, path or short command;
  2. no word of trouble, waiting, asking, deciding or negation (TROUBLE: fail, broke, rolled back, cost, $, blocked, wait*, await*, pending, need*, must,
     should, require*, review*, ready, approve*, decid*, confirm*, please, option, not, -n't, no longer, yet, still, never, nothing (but not "nothing changed", "nothing else to say"),
     no (but not "no change", "no changes", "no unit changed", and "no change(s) merged" is trouble), none, no one, zero, without, except, partly, partial*, half, in use, red, only, "3 of 5", "3/5", minus,
     "other than", "apart from", "in part", mostly, "for now", omitted, skipped, "timed out", errored, aborted, unreachable, degraded, unmerged, abandoned, superseded (a status that says what is missing:
     "nothing merged", "done except the docs"; the clean bills in CLEAN are no trouble: "no issues", "no conflicts", "no errors", "nothing to report", "closed without merging" ...), plus the configured
     [keywords.reports] ask_words …); a sentence that opens with an answer word ("yes, finished", "no, merged") is not a report either (see ANSWER);
  3. no word that puts the action on someone: the owner or one of his aliases, you, your, owner, keeper, a front agent's name (`avoid`);
  4. no future or conditional (will, once, when, if, then, until …): a plan is not a status;
  5. every sentence, once the mark, the `For <agent>,` address and the ids (items, PRs, shas, numbers) are taken out, is short and says one
     of the status shapes (STATUS): done, live, merged, released, deployed, closed, opened, fixed, passes, green, recorded, written, pushed,
     landed, unchanged, complete, finished, removed, retired, "is up", "no change". A sentence holds one of them anywhere ("the item is complete", "Done (<sha>)").
     Two words are status only in one form, because in another they are trouble: "taken" only as a sentence of its own ("Taken." is the claim of an
     item; "the port is taken" is a problem) and "stopped" only in the passive ("the watch is stopped"; "the runner stopped" is a crash). The words of
     trouble, negation, asking and planning above still stop it.

Anything else is delivered, and so is a failure in the check (the caller's). Stdlib only."""
from __future__ import annotations

import re

from stackshot.core import config as _cfg
from stackshot.github import ghsync as _gh

_MARK = re.compile(r"\[for [^\]\n]{1,40}\]", re.I)
_ADDRESS = re.compile(r"\A\s*for\s+[\w-]+\s*[,:]", re.I)
_FENCE = re.compile(r"```|~~~")
_SPAN = re.compile(r"`([^`\n]*)`")
_SPAN_OK = re.compile(r"[\w./#:@=~$+*-]+(?: [\w./#:@=~$+*\"'-]+){0,3}")           # an id, sha, path or short command: no prose
_IDS = _gh.NamedRx(r"(?<![\w/-])<B>#\d+|\b[a-z]\d+\b|#\d+|\b(?:pr|pull request)s? #?\d+|\b(?=[0-9a-f]*\d)[0-9a-f]{7,40}\b|\b\d[\d:.,/-]*\b", re.I)

# "no change(s)" is a status, but not when a status word follows it: "No changes were merged." and "No change landed." say that nothing happened.
_NO_CHANGE_DONE = (r"(?![ ]+(?:(?:were|was|is|are|got|been) )?(?:merged|deployed|landed|live|released|pushed|fixed|removed|retired|closed|opened|completed?|finished|done|shipped|applied)(?![\w-]))")

TROUBLE = (
    r"fail\w*", r"broke\w*", r"broken", r"errors?", r"roll(?:ed)?[ -]?back", r"costs?", r"cost\w+", r"blocked?\w*", r"wait\w*", r"await\w*", r"pending",
    r"need\w*", r"must", r"should", r"require\w*", r"review\w*", r"merge-ready", r"ready", r"approv\w*", r"decid\w*", r"decision\w*", r"confirm\w*",
    r"please", r"ask\w*", r"options?", r"recommend\w*", r"propos\w*", r"questions?", r"choose", r"choice", r"stuck", r"unable", r"cannot", r"can't",
    r"offline", r"down", r"problem\w*", r"urgent", r"risk\w*", r"warn\w*", r"crash\w*", r"denied", r"refus\w*", r"missing", r"revert\w*", r"regress\w*",
    r"not", r"\w+n't", r"no longer", r"yet", r"still", r"never", r"nor",            # negation: "it is not finished", "not removed yet" say the opposite of a status
    r"nothing(?! changed| else to (?:say|add|report))", r"no(?! changes?(?![\w-])" + _NO_CHANGE_DONE + r"| \w+ changed(?![\w-]))", r"none", r"no one", r"zero", r"without", r"except", r"partly", r"partial\w*", r"half", r"in use", r"red",      # "nothing merged", "done except the docs", "half merged": a status that says what is missing ("nothing changed" is a status)
    r"only", r"of \d+", r"\d+/\d+", r"minus", r"other than", r"apart from", r"in part", r"mostly", r"for now", r"omitted", r"skipped", r"timed out", r"errored", r"aborted",
    r"unreachable", r"degraded", r"unmerged", r"abandoned", r"superseded",          # "3 of 5 merged", "merged, only the docs", "skipped": a part of the work only, or a step that did not happen
)
PEOPLE = (r"you", r"you'?ll", r"your", r"yours", r"yourself", r"owner", r"keeper", r"front agents?", r"main agent", r"user")
FUTURE = (r"will", r"would", r"going to", r"once", r"when", r"if", r"unless", r"until", r"then", r"soon", r"later", r"next", r"follows?", r"after", r"before")
STATUS = (r"done", r"live", r"merged", r"released", r"deployed", r"closed", r"opened", r"fixed", r"pass", r"passes", r"passed", r"passing", r"green", r"recorded",
          r"written", r"unchanged", r"pushed", r"landed", r"is up", r"no changes?", r"nothing changed", r"no \w+ changed",
          r"completed?", r"finished", r"removed", r"retired")
# Two words are a status in one form only (see the docstring): "taken" as a whole sentence ("Taken."), "stopped" in the passive ("the watch is stopped").
_TAKEN = re.compile(r"taken", re.I)
_STOPPED = re.compile(r"(?<![\w-])(?:is|are|was|were|been|now|got) stopped(?![\w-])", re.I)
# A sentence that opens with an answer word ("yes, finished", "no, it is merged") is a reply to someone's question, and the gate cannot tell from the text alone whether
# it is a hand-back or an answer the asker is waiting for. DECISION: such a text is never a report, so it goes on to the answer rule and reaches the front agent when
# it answers a question that agent put (a genuine answer lost is worse than a report that rides one turn). "No change" and "no \w+ changed" are no answer: the comma tells.
_ANSWER = re.compile(r"\A\s*(?:(?:yes|yeah|yep|yup|nope|nah)\b|no\b(?!-)\s*[,:;!-])", re.I)      # "no" as a whole word: "no-op" and "no-change" are no answer
_EMPTY_BRACKETS = re.compile(r"[(\[{](?:[^\w()\[\]{}]|\band\b)*[)\]}]", re.I)          # what is left of "(#12)", "(PR 12, abc1234)" or "(a1 and b2)" once the ids are out
# Clean bills: a phrase that says nothing went wrong holds a word of trouble ("no", "nothing", "without") that is no trouble here. Taken out before the trouble words are
# looked for, so any other word of trouble in the sentence still stops it ("Done, no errors, but nothing is live" is no report). They are no status shape themselves.
CLEAN = (r"no (?:issues?|conflicts?|errors?|failures?|follow-ups?|incidents?|downtime|flakes?)", r"nothing to report", r"nothing left to do", r"nothing else open",
         r"nothing pending", r"none pending", r"without conflicts?")
_CLEAN_CLOSED = re.compile(r"(?<![\w-])(closed) without merging(?![\w-])", re.I)       # keeps "closed", which is the status

_word = lambda alts: re.compile(r"(?<![\w-])(?:" + "|".join(alts) + r")(?![\w-])", re.I)
_TROUBLE, _PEOPLE, _FUTURE, _STATUS, _CLEAN = _word(TROUBLE), _word(PEOPLE), _word(FUTURE), _word(STATUS), _word(CLEAN)


def _people():
    """The people and roles a report must not name: the fixed words and the owner's own names (his name and aliases from the config)."""
    names = [re.escape(n) for n in _cfg.owner_names() if n]
    return _word(list(PEOPLE) + names) if names else _PEOPLE


SENTENCE_WORDS = 30                      # a status sentence is short; a longer one is prose


def _status_shape(s: str) -> bool:
    """Does one sentence (marks and ids taken out) say a status shape: a STATUS word anywhere, "taken" as the whole sentence, "stopped" in the passive."""
    return bool(_STATUS.search(s) or _STOPPED.search(s) or _TAKEN.fullmatch(s.strip()))


def report_doubt(text: str, avoid: tuple[str, ...] | list[str] = (), noted: bool = False) -> str:
    """"" when the text clearly only reports; else the first reason it is not taken for a report (a phrase for the log and the tests).
    `avoid` = names that must not appear (every front agent's name). `noted` = the text says in a fixed phrase that nothing is needed from him (the caller has
    taken that phrase out of `text`, since "needed" is itself a word of waiting): only the status-shape test is skipped (an opening yes or no is still an answer), so a note that asks a question, holds a
    fenced block or an ask or trouble word is no report, and the caller goes on to the answer rule. Pure: the same text always gives the same answer."""
    t = str(text or "")
    if "?" in t or "？" in t:
        return "a question mark"
    if _FENCE.search(t):
        return "a fenced block"
    for m in _SPAN.finditer(t):
        if not _SPAN_OK.fullmatch(m.group(1).strip()):
            return "a code span with prose"
    t = _SPAN.sub(" X ", _ADDRESS.sub(" ", _MARK.sub(" ", t)))
    if "$" in t:
        return "a cost"
    for n in avoid:
        if n and n.lower() in t.lower():
            return f"the name {n}"
    t = _CLEAN.sub(" ", _CLEAN_CLOSED.sub(r"\1", t))
    for rx, what in ((_TROUBLE, "a word of trouble or waiting"), (_people(), "a person or role named"), (_FUTURE, "a plan, not a status")):
        m = rx.search(t)
        if m:
            return f"{what} ({m.group(0)!r})"
    if any(w in t for w in _cfg.keywords("reports", "ask_words")):
        return "a configured word of asking or waiting"
    sentences = [s.strip(" :,-*•\t") for s in re.split(r"[.!;\n]+", _EMPTY_BRACKETS.sub(" ", _IDS.sub(" ", t)))]
    sentences = [s for s in sentences if re.search(r"[^\W\d_]", s)]
    if noted:               # the status shape and the length are not tested, but an opening yes or no is an answer all the same ("Yes, finished. FYI.")
        return next((f"an answer, not a report ({s[:40]!r})" for s in sentences if _ANSWER.match(s)), "")
    if not sentences:
        return "nothing said"
    for s in sentences:
        if len(s.split()) > SENTENCE_WORDS:
            return "a long sentence"
        if _ANSWER.match(s):
            return f"an answer, not a report ({s[:40]!r})"
        if not _status_shape(s):
            return f"a sentence that is no status shape ({s[:40]!r})"
    return ""


def is_report(text: str, avoid: tuple[str, ...] | list[str] = (), noted: bool = False) -> bool:
    """True when the text clearly only reports (report_doubt finds nothing)."""
    return not report_doubt(text, avoid, noted)
