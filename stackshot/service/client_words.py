"""client_words.py: the client API's item text in the language a caller asks for (`locale=ko`), taken from the translations service/translate.py keeps (docs/item-translation.md).

The one source of the Korean is that cache; a caller that shows Korean keeps no copy of its own. `asked(params)` reads the `locale` query parameter of a read: absent, empty or `en` is English (every answer is then
what it was before the parameter existed, byte for byte), `ko` is Korean, anything else is a refusal. `Words` gives the Korean of one stored text of an item, or the text itself when none is stored yet, so a
field not translated yet stands in English and no field is ever empty because of it. Nothing here writes. `localize_rows` does the same for the rows of the list reads (`items`, `involved`, `your-move`), `localize_for_you`
for the lines of the For you list, and `Words.within` for a line of the server's own words that has an item's text inside it (a For you row, a hold's line)."""
from __future__ import annotations

import json
from typing import Any, Mapping

from fastmcp.exceptions import ToolError

from stackshot.model import title_label as _tl
from stackshot.model.ids import _norm_id
from stackshot.service import translate as _translate
from stackshot.service.store import _load

LOCALES = ("en", _translate.LANG)
REFUSAL = "locale = en (the default) or " + _translate.LANG


def asked(params: Mapping[str, Any]) -> str | None:
    """The language a read asks for, "en" or "ko"; None for a value that names neither."""
    v = str(params.get("locale") or "en").strip().lower()
    return v if v in LOCALES else None


class Words:
    """The Korean of the stored texts of items, read from the cache once for each item. Built for a language: for "en" it gives every text back unchanged and reads nothing."""

    def __init__(self, locale: str = "en") -> None:
        self.on = locale == _translate.LANG
        self._have: dict[str, dict[str, str]] = {}

    def __call__(self, gid: str, text: Any) -> Any:
        """`text` (as the item stores it) in Korean when the item has it translated, else `text` itself."""
        if not self.on or not isinstance(text, str) or not text.strip():
            return text
        have = self._have.get(gid)
        if have is None:
            have = self._have[gid] = _translate.cached(gid)
        ko = have.get(_translate.key(text))
        return ko if isinstance(ko, str) and ko.strip() else text

    def title(self, gid: str, subject: Any) -> str:
        """The subject without its filing prefix, in Korean when translated."""
        return _tl.bare(self(gid, subject))

    def within(self, gid: str, line: Any) -> Any:
        """A line the server wrote around an item's own words ("closed by <who> (done): <title>", "needs your decision: <ask>"), with each stored text of the item that stands in it whole in Korean. The words the server wrote stay as they are,
        and so does a line the item has nothing translated for (or one with no item): the longest text goes first, and a text under 12 characters is left, as the translator sends none so short but a button's label."""
        if not self.on or not gid or not isinstance(line, str) or not line.strip():
            return line
        try:
            item = _load(gid)
        except (ToolError, ValueError, TypeError):
            return line
        subject = item.get("subject")
        pairs = {(_tl.bare(subject), self.title(gid, subject))}
        pairs |= {(s, self(gid, s)) for s in _translate.item_strings(item) if len(s) >= 12}
        for en, ko in sorted(pairs, key=lambda p: -len(p[0])):
            if en and ko != en and en in line:
                line = line.replace(en, ko)
        return line


def _gid_of(shown: Any) -> str | None:
    try:
        return _norm_id(str(shown))
    except (ToolError, ValueError, TypeError):
        return None


def localize_for_you(out: dict[str, Any], words: Words) -> dict[str, Any]:
    """The For you list's payload `{"generated", "rows"}` with each row's `what` in Korean where its item has the words stored (the row names its item by `item`, as a session reads it); a row with no item stays as it is."""
    if words.on:
        for row in out.get("rows") or []:
            gid = _gid_of(row.get("item")) if row.get("item") else None
            if gid and isinstance(row.get("what"), str):
                row["what"] = words.within(gid, row["what"])
    return out


def localize_rows(body: str, words: Words, fields: tuple[str, ...]) -> str:
    """The JSON `{"items": [...]}` of a list read with the rows' `subject` and each of `fields` ("next", "ask") in Korean where stored. A row names its item by `gid` or `shown`; one that cannot be read stays as it is."""
    if not words.on:
        return body
    out = json.loads(body)
    for row in out.get("items") or []:
        try:
            gid = str(row.get("gid") or _norm_id(str(row["shown"])))
            subject = (_load(gid) or {}).get("subject")
        except (ToolError, KeyError, ValueError, TypeError):
            continue
        if "subject" in row:
            row["subject"] = words.title(gid, subject)
        for f in fields:
            if isinstance(row.get(f), str):
                row[f] = words(gid, row[f])
    return json.dumps(out, ensure_ascii=False)
