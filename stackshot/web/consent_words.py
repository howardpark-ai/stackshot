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
    """The question the member is asked, in the reader's language."""
    decide = _t("consent.q.decide", source=source(c["source"]), condition=_cstep.short_condition(c))
    return f"Decide: {decide} · Recommend: {_t('consent.q.recommend')} · Stakes: {_t('consent.q.stakes')} · By: {_t('consent.q.by')}"


def options() -> list[dict[str, Any]]:
    """The two answers as the board stores an item's options (the label a form posts is the English identity), each with the label and line to draw (`shown`, `shown_line`) in the reader's language."""
    return [{"label": _cstep.LABEL_B, "line": _t("consent.opt.b.line", lang="en"), "recommended": True, "shown": _t("consent.opt.b"), "shown_line": _t("consent.opt.b.line")},
            {"label": _cstep.LABEL_NO, "line": _t("consent.opt.no.line", lang="en"), "recommended": False, "shown": _t("consent.opt.no"), "shown_line": _t("consent.opt.no.line")}]

