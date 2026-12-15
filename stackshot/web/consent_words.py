"""consent_words.py: the consent question of a waiting item (model/consent_step.py) drawn in the reader's language, from the string table (the consent.* keys, whose English is the wording the answer record keeps).

The record stores the source in English ("the mail thread") and a button's label is the identity of a pick (consent_step.LABEL_B, LABEL_NO), so only what a page draws is translated. The question keeps
the board's ask form, `Decide: … · Recommend: … · Stakes: … · By: …`: those four words are what the page reads the parts by, and the text after each is the reader's language. The language is the item's
project's when the page sets one (wait_words.in_language), else the request's. Pure but for that language."""
from __future__ import annotations

from typing import Any

from stackshot.model import consent_step as _cstep
from stackshot.web import i18n as _i18n
from stackshot.web import wait_words as _ww

_SOURCE = {"the mail thread": "consent.source.mail", "the Drive file": "consent.source.drive", "the repo notifications": "consent.source.github", "the Slack direct message": "consent.source.slack"}


def _t(key: str, lang: str | None = None, **fields: Any) -> str:
    return _i18n.t(key, lang if lang is not None else (_ww.item_language() or None), **fields)


def source(stored: str) -> str:
    """A stored source name in the reader's language; a name that is none of the four as it was."""
    key = _SOURCE.get(str(stored or ""))
    return _t(key) if key else str(stored or "")


def ask_line(c: dict[str, str]) -> str:
    """The question the member is asked, in the reader's language: with state A offered (the record carries the offer) it names the personal board, else it says checking by hand is the only way."""
    if _cstep.offers_a(c):
        decide, rec = _t("consent.q.decide.a", source=source(c["source"]), condition=_cstep.short_condition(c)), _t("consent.q.recommend.a")
    else:
        decide, rec = _t("consent.q.decide", source=source(c["source"]), condition=_cstep.short_condition(c)), f"{_t('consent.q.recommend')} ({_t('consent.q.only')})"
    return f"Decide: {decide} · Recommend: {rec} · Stakes: {_t('consent.q.stakes')} · By: {_t('consent.q.by')}"


def options(c: dict[str, str] | None = None) -> list[dict[str, Any]]:
    """The answers as the board stores an item's options (the label a form posts is the English identity), each with the label and line to draw (`shown`, `shown_line`) in the reader's language: A first and recommended when the
    record offers it (`c`), then B, then Decline."""
    a = _cstep.offers_a(c)
    out = []
    if a:
        out.append({"label": _cstep.LABEL_A, "line": _t("consent.opt.a.line", lang="en"), "recommended": True, "shown": _t("consent.opt.a"), "shown_line": _t("consent.opt.a.line")})
    out += [{"label": _cstep.LABEL_B, "line": _t("consent.opt.b.line", lang="en"), "recommended": not a, "shown": _t("consent.opt.b"), "shown_line": _t("consent.opt.b.line")},
            {"label": _cstep.LABEL_NO, "line": _t("consent.opt.no.line", lang="en"), "recommended": False, "shown": _t("consent.opt.no"), "shown_line": _t("consent.opt.no.line")}]
    return out
