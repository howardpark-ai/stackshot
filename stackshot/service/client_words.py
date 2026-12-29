"""client_words.py: the client API's item text in the language a caller asks for (`locale=en|ko`), taken from the translations service/translate.py keeps (docs/item-translation.md).

The one source of the Korean is that cache; a caller that shows Korean keeps no copy of its own. `asked(params)` reads the `locale` query parameter of a read: absent or empty is the text as stored (every answer is then
what it was before the parameter existed, byte for byte), `en` is English and `ko` is Korean, anything else is a refusal. `Words` gives one stored text of an item in that language, or the text itself when none is stored, so a
field not translated yet stands as written and no field is ever empty because of it. Nothing here writes. `localize_rows` does the same for the rows of the list reads (`items`, `involved`, `your-move`), `localize_for_you`
for the lines of the For you list, and `Words.within` for a line of the server's own words that has an item's text inside it (a For you row, a hold's line)."""
from __future__ import annotations

import json
from typing import Any, Mapping

from fastmcp.exceptions import ToolError

from stackshot.model import title_label as _tl
from stackshot.model.ids import _norm_id
from stackshot.service import translate as _translate
from stackshot.service.store import _load

LOCALES = (_translate.EN, _translate.LANG)
REFUSAL = "locale = en or ko (absent: the text as stored)"


def asked(params: Mapping[str, Any]) -> str | None:
    """The language a read asks for, "en" or "ko", or "" when it names none; None for a value that is neither."""
    v = str(params.get("locale") or "").strip().lower()
    return v if not v or v in LOCALES else None


class Words:
    """The stored texts of items in one language, read from the cache once for each item. Built for no language (""), it gives every text back unchanged and reads nothing."""

    def __init__(self, locale: str = "") -> None:
        self.locale = locale
        self.on = locale in LOCALES
        self._have: dict[str, dict[str, str]] = {}

    def __call__(self, gid: str, text: Any) -> Any:
        """`text` (as the item stores it) in the language asked when the item has it translated, else `text` itself."""
        if not self.on or not isinstance(text, str) or not text.strip():
            return text
        have = self._have.get(gid)
        if have is None:
            have = self._have[gid] = self._stored(gid)
        return _translate.kept(have, text, self.locale) or text

    def _stored(self, gid: str) -> dict[str, str]:
        """The item's cache, or nothing while it is an open decision whose Korean is not all stored (translate.held): the whole item stands as written, never a mix."""
        have = _translate.cached(gid, self.locale)
        if not have:
            return have
        try:
            item = _load(gid)
        except (ToolError, ValueError, TypeError):
            return have
        return {} if _translate.held(gid, item, have, self.locale) else have

    def title(self, gid: str, subject: Any) -> str:
        """The subject without its filing prefix, in Korean when translated."""
        return _tl.bare(self(gid, subject))

    def within(self, gid: str, line: Any) -> Any:
        """A line the server wrote around an item's own words ("closed by <who> (done): <title>", "needs your decision: <ask>"), with each stored text of the item that stands in it whole in Korean. The words the server wrote stay as they are,
        and so does a line the item has nothing translated for (or one with no item): the longest text goes first, and a text under 12 characters (the translator sends none so short but a button's label) is swapped only where the line shows it as the title (`_shown_at`)."""
        if not self.on or not gid or not isinstance(line, str) or not line.strip():
            return line
        try:
            item = _load(gid)
        except (ToolError, ValueError, TypeError):
            return line
        subject = item.get("subject")
        pairs = {(_tl.bare(subject), self.title(gid, subject))}
        pairs |= {(s, self(gid, s)) for s in _translate.item_strings(item) if len(s) >= _SHORT}
        for en, ko in sorted(pairs, key=lambda p: -len(p[0])):
            if not en or ko == en:
                continue
            if len(en) >= _SHORT:
                line = line.replace(en, ko)
            elif (at := _shown_at(line, en)) >= 0:
                line = line[:at] + ko + line[at + len(en):]
        return line


_SHORT = 12


def _shown_at(line: str, en: str) -> int:
    """Where `line` shows the short title `en`: the whole line, or its first whole-word match right after one of the lead-ins the server's lines use (": <title>", "<group> \u00b7 <title>", or "(<title>)" closing the line). A match inside another word ("Fix" in "Fixer-main") or past the first one
    ("Done" again in a reason) is the server's wording or the item's other text, not the title. -1 when it is not shown."""
    if line == en:
        return 0
    at = line.find(en)
    while at >= 0:
        end = at + len(en)
        head = line[:at]
        if (head.endswith((": ", " \u00b7 ")) and not line[end:end + 1].isalnum()) or (head.endswith("(") and line[end:] == ")"):
            return at
        at = line.find(en, at + 1)
    return -1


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
