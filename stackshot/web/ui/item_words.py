"""item_words.py: an item's own words in the reader's language (Korean or English) on the item page, in the side panel, in the answer frame and in the lists (docs/item-translation.md).

The translator (service/translate.py) keeps each field's translation beside the item; this module only reads it. Inside `drawing(item)`, on a page drawn in a supported language, `tr(text)` gives that language's words for a piece of that
item's text, or the text itself when there is none, so a field not translated yet stands as written. It is asked at the last step, where a piece becomes HTML (Board.linkify, md_line, md_html and the few
places that escape by hand): everything that reads the text (who a step is for, what an option posts, the question's parts) reads the original. A page draws pieces of a field as often as whole fields (one
line, a step without its `<name>: ` opener, a line without its commands), so those forms of a translated field are looked up too.

`control(item)` is the one button that switches the whole item to the original and back. It keeps the ids of the items shown in the original in the cookie COOKIE, which the item's two routes and the answer frame's pass to `reading`; the lists do not read it."""
from __future__ import annotations

import contextlib
import contextvars
import functools
import re
from typing import Any, Iterator, Mapping

from stackshot.core.keep_span import unkeep
from stackshot.model import step_commands as _sc, steps as _steps
from stackshot.service import translate as _translate
from stackshot.web import home as _home, i18n as _i18n
from stackshot.web.ui.kit import esc
from stackshot.model.item import meta_of

COOKIE = "ss_orig"          # the ids of the items this browser reads in the original, joined by "|"
KEEP = 40                   # the newest ones kept, so the cookie stays small

_ORIGINALS: contextvars.ContextVar[frozenset[str]] = contextvars.ContextVar("stackshot_item_originals", default=frozenset())
_WORDS: contextvars.ContextVar[tuple[str, Mapping[str, str]]] = contextvars.ContextVar("stackshot_item_words", default=("", {}))      # (the language of the words, the words)

_PREFIX = re.compile(r"^(\s*(?:(?:#{1,6}|[-*+>]|" + chr(0x2022) + r"|\d{1,3}[.)])\s+)*(?:\[[ xX]\]\s+)?)(.*)$")      # a line's list or heading marker, and the rest
_OPENER = re.compile(r"^(\*{0,2}[^:*\n]{1,40}:\*{0,2}\s+)(.+)$")      # `<name>: ` in front of a line
_SOURCE_LETTERS = {_translate.LANG: re.compile(r"[A-Za-z]"), _translate.EN: re.compile(f"[{chr(0xAC00)}-{chr(0xD7A3)}]")}      # what a line holds that a translation into the language would change


@contextlib.contextmanager
def reading(cookies: Mapping[str, str]) -> Iterator[None]:
    """Draw for the browser that sent these cookies: the items it asked to read in the original are drawn so."""
    tok = _ORIGINALS.set(frozenset(x for x in str(cookies.get(COOKIE) or "").split("|") if x))
    try:
        yield
    finally:
        _ORIGINALS.reset(tok)


def _cached(item: dict[str, Any]) -> dict[str, str]:
    """{source string: its words in the page's language} of the item's fields that are translated."""
    lang = _i18n.current()
    if lang not in _translate.LANGS:
        return {}
    have = _translate.cached(str(item.get("gid") or ""), lang)
    if not have or _translate.held(str(item.get("gid") or ""), item, have, lang):      # an open decision whose translation is not all stored: the whole item as written, never a mix
        return {}
    return {s: said for s in _translate.item_strings(item) if (said := _translate.kept(have, s, lang)) is not None}


def _index(item: dict[str, Any]) -> Mapping[str, str]:
    """{a source string of the item, or a piece of one as a page draws it: its Korean}."""
    meta = meta_of(item)
    stepped = frozenset(str(s).strip() for s in [meta.get("next"), meta.get("step")] + [x.get("text") for x in meta.get("steps") or [] if isinstance(x, dict)] if s)
    return _forms(tuple(_cached(item).items()), stepped, _i18n.signature())


def _drawn(line: str, source: str = "") -> str:
    """`line` as a page draws it: its boxed spans out, the words left in their place in the line's own language. `source`: the line that `line` translates, whose boxes it keeps."""
    return _sc.split_spans(line, _home.box_words_for(line), source)[0]


@functools.lru_cache(maxsize=512)      # a list draws many items, and cutting their text into pieces is most of what a Korean draw adds
def _forms(translated: tuple[tuple[str, str], ...], stepped: frozenset[str], catalog: tuple) -> Mapping[str, str]:
    """{a source string, or a piece of one: its Korean}. `catalog` (i18n.signature) only keys the cache: the pieces hold the catalog's box words, so an edited catalog cuts them again."""
    whole: dict[str, str] = {}
    pieces: dict[str, str] = {}

    def add(a: str, b: str) -> None:
        a, b = a.strip(), b.strip()
        if a and b:
            pieces.setdefault(a, b)

    for source, out in translated:
        whole[source] = out
        add(" ".join(source.split()), " ".join(out.split()))      # as a page that joins its lines says it
        a, b = source.split("\n"), out.split("\n")
        if len(a) != len(b):
            continue
        for x, y in zip(a, b):
            bx, by = _PREFIX.match(x.strip()).group(2), _PREFIX.match(y.strip()).group(2)
            add(bx, by)
            add(_steps.key(x), _steps.key(y))
            if source in stepped:
                add(_steps.strip_owner(bx), _steps.strip_owner(by))
                add(_drawn(_steps.strip_owner(bx)), _drawn(_steps.strip_owner(by), _steps.strip_owner(bx)))
            add(_drawn(bx), _drawn(by, bx))
    return {**pieces, **whole}


@contextlib.contextmanager
def drawing(item: dict[str, Any]) -> Iterator[None]:
    """Draw this item: on a page in a supported language `tr` knows its translations, unless the reader asked for its original."""
    words: Mapping[str, str] = {}
    if translated(str(item.get("gid") or "")):
        words = _index(item)
    tok = _WORDS.set((_i18n.current(), words))
    try:
        yield
    finally:
        _WORDS.reset(tok)


@contextlib.contextmanager
def as_written() -> Iterator[None]:
    """Inside `drawing`, a part that shows the item's text as written (the History and the comments)."""
    tok = _WORDS.set(("", {}))
    try:
        yield
    finally:
        _WORDS.reset(tok)


def _line(line: str, words: Mapping[str, str]) -> str | None:
    prefix, body = _PREFIX.match(line).groups()
    body = body.strip()
    if body in words:
        return prefix + words[body]
    m = _OPENER.match(body)      # a mover the page put in front of a line that named none
    if m and m.group(2) in words:
        return prefix + m.group(1) + words[m.group(2)]
    return None


def active() -> bool:
    """Is the item being drawn read in a translation right now (inside `drawing`, with a translation to use)?"""
    lang, words = _WORDS.get()
    return bool(words) and _i18n.current() == lang


def tr(text: Any) -> Any:
    """`text` in the page's language where the item being drawn has it, else `text` itself. Of several lines, all or none: a piece is never half translated. What it gives is plain text, to be escaped as the original is."""
    lang, words = _WORDS.get()
    if not words or not isinstance(text, str) or _i18n.current() != lang:      # (the History is drawn in English inside a Korean page)
        return text
    t = text.strip()
    if not t:
        return text
    if t in words:
        return words[t]
    out, fenced = [], False
    for line in t.split("\n"):
        fence = line.lstrip().startswith(("```", "~~~"))
        if fence or fenced or not _SOURCE_LETTERS[lang].search(line):
            fenced ^= fence
            out.append(line)
            continue
        got = _line(line, words)
        if got is None:
            return text
        out.append(got)
    return "\n".join(out)


def translated(gid: str) -> bool:
    """Is item `gid` read in translation: a page in a supported language, and no switch of this browser to the item's original?"""
    return _i18n.current() in _translate.LANGS and str(gid or "") not in _ORIGINALS.get()


def options(opts: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The options as a page words them: what is shown in the page's language, `label` and `line` (what a pick posts and is matched on) as stored."""
    return [{**o, "shown": unkeep(tr(o.get("shown", o["label"]))), "shown_line": unkeep(tr(o.get("shown_line", o["line"])))} for o in opts]      # a `{keep}` marker is never drawn: the lookup above is on the stored text, the markers go after it


# the switch's mark: two scripts, for one text in its other language
_ICON = ('<svg viewBox="0 0 24 24" width="16" height="16" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">'
         '<path d="M4 5h9M8.5 3v2M11 5c-1 5-3.5 8-7 10M6 9c1.5 3 3.5 5 6 6M12 21l4.5-11L21 21M14 17.5h5"/></svg>')


def control(item: dict[str, Any]) -> str:
    """The switch at an item's title that flips the whole item to its original and back; "" for an item with nothing translated into the page's language."""
    if not _cached(item):
        return ""
    gid = str(item.get("gid") or "")
    original = gid in _ORIGINALS.get()
    script = ("var g=this.getAttribute('data-orig'),m=document.cookie.match(/(?:^|; )" + COOKIE + "=([^;]*)/),l=(m?m[1].split('|'):[]).filter(function(x){return x&&x!==g});"
              "if(this.getAttribute('data-to')==='original')l.push(g);"
              f"document.cookie='{COOKIE}='+l.slice(-{KEEP}).join('|')+'; path=/; SameSite=Lax';location.reload()")
    name = _i18n.t("item.show_original")      # a toggle keeps one name; `aria-pressed` says whether it is on, the tooltip what a press does
    tip = _i18n.t("item.show_translation") if original else name
    return (f'<button type="button" class="b ico iorig" aria-label="{esc(name)}" title="{esc(tip)}" aria-pressed="{"true" if original else "false"}" data-orig="{esc(gid)}" data-to="{"translation" if original else "original"}" '
            f'onclick="{esc(script)}">{_ICON}</button>')
