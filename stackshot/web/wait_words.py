"""wait_words.py: a question the server itself put on a waiting item (waits/watchers.py: a relay's ask-by day, "stop waiting?" and a wait that ended), drawn in the reader's language.

The item stores it in English: a session reads it, and a button's label is the identity of a pick. Only what a page draws is translated, from the string table (the wait_ask.* keys, whose English is the
stored wording). The event the question is about is the item's own text and is drawn as written, on a line of its own after the question. A wait-ended question also says why the wait ended: the server's
own sentences are translated and their dates drawn in the board's form, any other words as written. Anything that is not such a question comes back as it was, so a caller needs no test of its own.
Pure but for the language of the request (web/i18n.current) and the instance's timezone."""
from __future__ import annotations

import contextlib
import contextvars
import re
from typing import Any, Iterator

from stackshot.model import consent_step as _cstep
from stackshot.model import owner_steps as _owner_steps
from stackshot.model import steps as _steps
from stackshot.core import config as _cfg
from stackshot.core import members as _members
from stackshot.waits import waiting as _wt
from stackshot.waits import watchers as _watch
from stackshot.web import i18n as _i18n

# The words of an item of a project marked with a language (project_registry `language`) are drawn in that language, whoever reads the page: the page sets it for the item it draws (`in_language`), and a
# reader's own choice still draws everything else. A language whose file did not load falls back to English, as every string does (i18n.t).
_ITEM_LANG: contextvars.ContextVar[str] = contextvars.ContextVar("wait_words_item_lang", default="")


def _t(key: str, **fields: Any) -> str:
    return _i18n.t(key, _ITEM_LANG.get() or None, **fields)


@contextlib.contextmanager
def in_language(lang: str) -> Iterator[None]:
    """While it runs, this module draws the server's wait questions in `lang` ("" leaves the reader's language)."""
    tok = _ITEM_LANG.set(str(lang or ""))
    try:
        yield
    finally:
        _ITEM_LANG.reset(tok)

def item_language() -> str:
    """The language `in_language` set for the item being drawn ("" when none: the reader's own)."""
    return _ITEM_LANG.get()


_QUESTION = {"relay": "wait_ask.q.relay", "drop": "wait_ask.q.drop"}
_LINES = (_watch.LINE_ARRIVED, _watch.LINE_WEEK, _watch.LINE_DROP)      # the stored line of each button
_LABEL = {"arrived": "wait_ask.opt.arrived", "week": "wait_ask.opt.week", "drop": "wait_ask.opt.drop"}


_END_LABEL = {_watch.END_TAKE: "wait_ask.end.opt.take", _watch.END_DROP: "wait_ask.end.opt.drop"}
_END_LINE = {_watch.END_LINE_TAKE: "wait_ask.end.line.take", _watch.END_LINE_DROP: "wait_ask.end.line.drop"}
_STAKES = re.compile(r" · Stakes: (?P<why>.*) · By: ", re.S)

# why a wait ended, as the server words it (watchers.what_*, wait_list.outcome_text): pattern, key. A group named `when` is a stored date.
_WHY = tuple((re.compile(rx, re.S), key) for rx, key in (
    (re.escape(_watch.END_PLAIN), "wait_ask.end.why.plain"),
    (r"its (?:until|wake|end date|date) (?P<when>\S+) came", "wait_ask.end.why.date"),
    (r"(?P<item>\S+), the last item it waited on, closed \(done\)(?: by (?P<who>.+))?", "wait_ask.end.why.item_done"),
    (r"(?P<item>\S+), the last item it waited on, was dropped(?: by (?P<who>.+))?", "wait_ask.end.why.item_dropped"),
    (r"(?P<item>\S+), the last item it waited on, was superseded by (?P<other>\S+), which is closed too(?: by (?P<who>.+))?", "wait_ask.end.why.item_superseded"),
    (r"every item it waited on has closed \((?P<items>.*)\)", "wait_ask.end.why.items_closed"),
    (r"its backstop (?P<when>\S+) came and (?P<items>.*) (?:is|are) still open", "wait_ask.end.why.backstop"),
    (r"the anchor stayed silent: (?P<url>\S+) had no notice by (?P<when>\S+)", "wait_ask.end.why.anchor_silent"),
    (r"the event did not come: (?P<event>.*) was not reported by (?P<when>\S+)", "wait_ask.end.why.event_silent"),
    (r"a notice from (?P<url>\S+) [^:]+(?P<gist>: .*)?", "wait_ask.end.why.notice"),
    (r"all (?P<n>\d+) arrived: (?P<rest>.*)", "wait_ask.end.why.list_all"),
    (r"any of (?P<n>\d+) arrived: (?P<rest>.*)", "wait_ask.end.why.list_any"),
    (r"backstop day (?P<when>[^\s:]+): (?P<rest>.*)", "wait_ask.end.why.list_backstop"),
))
_LIST_DATE = re.compile(r"\b(the date|its date) (\d{4}-\d{2}-\d{2}(?:[T ]\d{2}:\d{2})?)")      # a date inside the lines of a wait on a list


def _when(stored: str) -> str:
    """A date as a wait stores it, in the board's form and timezone; text that is no date as it was."""
    ts = _wt.wake_epoch(stored)
    return stored if ts is None else _i18n.fmt_date(ts, _ITEM_LANG.get() or None, clock=len(stored) > 10, tz=_cfg.tz())


def why(what: str) -> str:
    """Why a wait ended, in the reader's language when it is one of the server's own sentences; any other words (an event's own) as they were."""
    for rx, key in _WHY:
        m = rx.fullmatch(what)
        if not m:
            continue
        f = {k: v or "" for k, v in m.groupdict().items()}
        who = f.pop("who", "")
        if "when" in f:
            f["when"] = _when(f["when"])
        if "rest" in f:
            f["rest"] = _LIST_DATE.sub(lambda d: f"{d[1]} {_when(d[2])}", f["rest"])
        said = _t(key, **f)
        return _t("wait_ask.end.why.by", why=said, who=who) if who else said
    return what


def woke(ask: Any, what: str) -> str:
    """What ended the wait, as the item's row says it: `why` while the item asks the wait-ended question, as stored otherwise."""
    return why(what) if _watch.read_ended(ask) else what


def parts(ask: Any, pa: dict[str, str] | None, what: Any = "") -> dict[str, str] | None:
    """The four parts of an ask (render.parse_ask) as a page draws them: a wait-ended question in the reader's language, any other ask as it was. In both, By is empty when it only says there is no date.
    `what` is the whole reason the item keeps (metadata.woke), used when the ask had to cut it."""
    item = _watch.read_ended(ask)
    if pa and pa["by"].rstrip(".").lower() == _watch.END_NO_DATE:
        pa = {**pa, "by": ""}
    if not (item and pa):
        return pa
    stakes, whole = pa["stakes"], str(what or "")
    if stakes.endswith(" …") and whole.startswith(stakes[:-2]):
        stakes = whole
    return {"decide": _t("wait_ask.end.q", item=item), "recommend": label(ask, pa["recommend"]), "stakes": why(stakes), "by": pa["by"]}


def question(ask: Any) -> tuple[str, str] | None:
    """(the question, the line under it) of a server's wait question, from its ask line or its Decide part; None for any other text. The line under it says what is waited for, or why the wait ended; it is "" when there is nothing to say."""
    item = _watch.read_ended(ask)
    if item:
        m = _STAKES.search(str(ask))
        return _t("wait_ask.end.q", item=item), why(m["why"]) if m else ""
    q = _watch.read_question(ask)
    if not q:
        return None
    return _t(_QUESTION[q["kind"]], n=q["n"]), _t("wait_ask.event", event=q["event"]) if q["event"] else ""


def one_line(ask: Any) -> str:
    """The question and what is waited for as one line of text (a History line, the owner's step); any other text as it was."""
    got = question(ask)
    return " ".join(x for x in got if x) if got else str(ask or "")


def label(ask: Any, text: str) -> str:
    """A button's label of the server's wait question `ask` (or the pick an answer stored) in the reader's language; any other label, and any label of any other question, as it was."""
    if _cstep.is_ask(ask):      # the consent question (model/consent_step.py): its answers
        return _t("consent.opt.a") if text == _cstep.LABEL_A else _t("consent.opt.b") if text == _cstep.LABEL_B else _t("consent.opt.no") if text == _cstep.LABEL_NO else text
    if _watch.read_ended(ask):
        return _t(_END_LABEL[text]) if text in _END_LABEL else text
    kind = _watch.option_kind(text) if _watch.read_question(ask) else ""
    return _t(_LABEL[kind]) if kind else text


def line(ask: Any, text: str) -> str:
    """A button's one-line explanation. The wait-ended question's is translated. A relay or "stop waiting?" question draws none: its label says what a pick does. Any other line comes back as it was."""
    if _cstep.is_ask(ask):
        return _t("consent.opt.b.line") if text == _i18n.t("consent.opt.b.line", "en") else _t("consent.opt.no.line") if text == _i18n.t("consent.opt.no.line", "en") else text
    if _watch.read_ended(ask):
        return _t(_END_LINE[text]) if text in _END_LINE else text
    return "" if _watch.read_question(ask) and text in _LINES else text


def options(ask: Any, opts: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The options of `ask` as a page shows them: each with "shown" and "shown_line", the label and line to draw; "label" stays the stored one, which a form posts."""
    return [{"shown": label(ask, o["label"]), "shown_line": line(ask, o["line"]), **o} for o in opts]      # an option that carries its own `shown` (the consent question's, consent_words.options) keeps it


def worded(ask: Any, opts: Any) -> Any:
    """The stored options of `ask` with each label and line as the reader reads them, for a text that only says what they were (a History fold); anything that is no list of options as it was."""
    if not isinstance(opts, list):
        return opts
    return [{**o, "label": label(ask, str(o.get("label") or "")), "line": line(ask, str(o.get("line") or ""))} if isinstance(o, dict) else o for o in opts]


def steps(text: Any) -> str:
    """Every line of a text of checklist steps (an item's next), each as `step` reads it."""
    return "\n".join(step(x) for x in str(text or "").split("\n"))


def step(text: str) -> str:
    """The line of a checklist step: the step the server made for its wait question (`<owner>: <question> ...`, `→ <the pick>` once answered) in the reader's language, any other line as it was."""
    first, sep, rest = str(text).partition("\n")
    who = _steps.opener(first)
    if not who or not _members.is_member(who):
        return text
    body = _steps.without_owner(first)
    body, arrow, pick = body.rpartition(_owner_steps.ARROW) if _owner_steps.ARROW in body else (body, "", "")
    if question(body) is None:
        return text
    return f"{first.split(':', 1)[0]}: {one_line(body)}" + (arrow + label(body, pick) if arrow else "") + sep + rest
