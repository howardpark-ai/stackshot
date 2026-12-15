"""uiprefs.py — a signed-in person's settings for the board's pages at the root, kept on the server so every device they sign in on shows the same thing.

What is stored, in one small JSON file in the state dir (<state>/ui-prefs.json), written atomically (a temporary file, then os.replace), under a lock:

  {"users": {"<signed-in address>": {"panel_order": ["runners", "machines", ...], "panel_open": false, "lang": "ko"}}}

  panel_order  the order of the side panel's sections, as the person last left it. Only a section the person moved is stored; a person who never
               moved one has no entry, and the panel is in its default order (PANEL_SECTIONS).
  panel_open   whether the side panel is open (pinned beside the page) on a wide screen, as the person last left it: the same on every page. The default is open and is
               stored as no key; only a person who closed it has `"panel_open": false`, and opening it again removes the key. A key of any other value reads as open, so a file
               written before this key existed needs no migration. Under 800 px the panel is a drawer that starts closed whatever this says, and the drawer is never stored.
  frame_origins  the https origins of the person's own sites that may show the answer frame (GET /items/<key>/answer-frame) in a frame, at most MAX_FRAME_ORIGINS, each exactly as
               config.frame_origin writes one. A person with none has no key; saving an empty list removes it. The board's [ui] answer_frame_origins is the fallback for a person with none.
  lang         the language the person reads the pages in, a code of i18n.LANGS. A person who never picked has no key and reads the board's default language (i18n.board_default: its configured locale, else English); a pick, English included, is stored as `"lang": "<code>"` and wins over it.
               A value that is not one of LANGS counts as no pick. Whether that language has a catalog is the page renderer's question (i18n.available), not this file's.

A file that does not parse (or is not a JSON object) is moved aside to ui-prefs.json.bad-<epoch> and the settings start empty; nothing in it is worth
more than the person's next drag. A file that cannot be read at all (any error but "no such file") is a different matter: it may hold other people's orders, so a
save raises (OSError) rather than start empty and write over it, and a read answers the defaults (the default order, open) and writes nothing. Stdlib only; the server writes through
set_panel_order / reset_panel_order / set_panel_open and the page renderer (ui/render_chrome.py apply_panel_order and apply_panel_open) draws what the server reads through panel_order and panel_open (the server's page wrapper reads both in one go, panel_prefs).
Each setting leaves the other and the person's other keys as they are, and a person left with no setting has no entry.

Reading a saved order, `normalize`: names this version does not know and repeated names are dropped; a section the saved list leaves out (one added
since) goes back where it sits by default, right after the section that precedes it in the default order (at the front when none does). So a release that
adds or removes a panel section never needs this file migrated.

Saving, `merge`: the page sends the order of the sections it shows (one it does not draw, the Anchor hub before a receiver has reported, is not in it). Those names
take, in the order sent, the places the stored full order has them in; a section not sent keeps its stored place, so a hidden section's position is not lost."""
from __future__ import annotations

import json
import os
import tempfile
import threading
import time
from pathlib import Path
from typing import Any

from stackshot.core import config as _cfg
from stackshot.web import i18n as _i18n

# The side panel's sections, in their default order, by the ids the page gives them (Machines, Runners, Anchor hub, Audit, Projects).
PANEL_SECTIONS: tuple[str, ...] = ("machines", "runners", "anchorhub", "audit-panel", "projects-panel")
MAX_NAMES = 32          # a request carries at most this many names (the panel has five): more is refused as malformed
MAX_NAME_LEN = 40
MAX_FRAME_ORIGINS = 8   # a person's own list of frame origins holds at most this many (after repeats are dropped)
_LOCK = threading.RLock()


def path() -> Path:
    return _cfg.state("ui-prefs.json")


def normalize(order: Any, known: tuple[str, ...] = PANEL_SECTIONS) -> list[str]:
    """A saved order made whole: only known names, each once, in the saved order; a known name the list leaves out is put back after the name that precedes it
    in `known` (first when none does). Anything that is not a list gives the default order."""
    out: list[str] = []
    for n in order if isinstance(order, (list, tuple)) else []:
        if isinstance(n, str) and n in known and n not in out:
            out.append(n)
    for i, n in enumerate(known):
        if n in out:
            continue
        prev = next((p for p in reversed(known[:i]) if p in out), None)
        out.insert(out.index(prev) + 1 if prev is not None else 0, n)
    return out


def merge(stored: Any, sent: Any, known: tuple[str, ...] = PANEL_SECTIONS) -> list[str]:
    """The person's full order after the page sent `sent`, the order of the sections it shows. `stored` is made whole first (normalize). The sent names (known ones, each
    once) take, in the order sent, the places those same names have in the stored order; a section not sent keeps its place. Nothing usable sent leaves it as it is."""
    full = normalize(stored, known)
    names: list[str] = []
    for n in sent if isinstance(sent, (list, tuple)) else []:
        if isinstance(n, str) and n in known and n not in names:
            names.append(n)
    for i, n in zip([i for i, x in enumerate(full) if x in names], names):
        full[i] = n
    return full


def is_default(order: list[str], known: tuple[str, ...] = PANEL_SECTIONS) -> bool:
    return list(order) == list(known)


def _move_aside(p: Path, why: str) -> dict[str, Any]:
    import sys
    bad = p.with_name(f"{p.name}.bad-{int(time.time())}")
    n = 1
    while bad.exists():
        n += 1
        bad = p.with_name(f"{p.name}.bad-{int(time.time())}-{n}")
    try:
        os.replace(p, bad)
        kept = f"moved to {bad.name}"
    except OSError as e:
        kept = f"could not be moved aside ({e.__class__.__name__}: {e})"
    print(f"ui-prefs: {p} {why}; {kept}; starting empty", file=sys.stderr, flush=True)
    return {"users": {}}


def _load() -> dict[str, Any]:
    p = path()
    try:
        text = p.read_text(encoding="utf-8")
    except FileNotFoundError:
        return {"users": {}}
    except UnicodeDecodeError:
        return _move_aside(p, "is not UTF-8 text")
    # any other OSError (permission, I/O, a directory in the way) propagates: the file is there and may hold other people's orders, so it is never read as empty
    try:
        d = json.loads(text)
    except ValueError:
        return _move_aside(p, "does not parse")
    if not isinstance(d, dict):
        return _move_aside(p, "is not a JSON object")
    users = d.get("users")
    return {"users": {str(k): v for k, v in users.items() if isinstance(v, dict)} if isinstance(users, dict) else {}}


def _save(d: dict[str, Any]) -> None:
    """Write the file whole: a temporary file beside it, flushed to disk (fsync) before os.replace, so a crash leaves the old file or the new one and never a half-written
    one; the temporary file is removed when anything fails."""
    p = path()
    p.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=p.parent, prefix=f".{p.name}.", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(json.dumps(d, ensure_ascii=False, indent=1) + "\n")
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, p)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def _tidy(d: dict[str, Any], email: str) -> None:
    """A person left with no setting has no entry."""
    if isinstance(d["users"].get(email), dict) and not d["users"][email]:
        d["users"].pop(email, None)


def _put(d: dict[str, Any], email: str, order: list[str]) -> None:
    """Set the person's entry in the loaded settings; the default order is no entry."""
    if is_default(order):
        u = d["users"].get(email)
        if isinstance(u, dict):
            u.pop("panel_order", None)
            _tidy(d, email)
    else:
        d["users"].setdefault(email, {})["panel_order"] = order


def _put_open(d: dict[str, Any], email: str, is_open: bool) -> None:
    """Set the person's panel state in the loaded settings; open (the default) is no key, closed is `"panel_open": false`."""
    if is_open:
        u = d["users"].get(email)
        if isinstance(u, dict):
            u.pop("panel_open", None)
            _tidy(d, email)
    else:
        d["users"].setdefault(email, {})["panel_open"] = False


def _open_of(entry: Any) -> bool:
    """Open unless the entry says `false` (no key, or a value of any other kind, is the default)."""
    return not (isinstance(entry, dict) and entry.get("panel_open") is False)


def _put_lang(d: dict[str, Any], email: str, lang: str) -> None:
    """Set the person's language in the loaded settings. English is stored too (`"lang": "en"`), so a person who chose it is told apart from one who never chose."""
    d["users"].setdefault(email, {})["lang"] = lang


def _lang_of(entry: Any) -> str | None:
    """The language the entry saved when it is one of i18n.LANGS, else None (never chose, or a value this version does not know)."""
    v = entry.get("lang") if isinstance(entry, dict) else None
    return v if isinstance(v, str) and v in _i18n.LANGS else None


def lang_of(email: str) -> str:
    """The language the person reads the pages in: their saved choice (English included) when they made one, else the board's own default (i18n.board_default: its configured locale, else English).
    Nobody signed in reads English; a file that cannot be read gives English too."""
    if not email:
        return _i18n.DEFAULT
    try:
        with _LOCK:
            entry = _load()["users"].get(email, {})
    except OSError:
        return _i18n.DEFAULT
    return _lang_of(entry) or _i18n.board_default()


def set_lang(email: str, lang: Any) -> str:
    """Save the person's language and return it. `lang` must be one of i18n.LANGS (ValueError otherwise, nothing is changed). English is stored like any other code, so it wins over the board default; choosing the language already stored writes nothing.
    Raises OSError when the file cannot be read or written; nothing is changed then."""
    if not isinstance(lang, str) or lang not in _i18n.LANGS:
        raise ValueError(f"lang must be one of {', '.join(_i18n.LANGS)}")
    with _LOCK:
        d = _load()
        if _lang_of(d["users"].get(email, {})) == lang:   # the saved value, not the default: a person with no choice who picks the default still gets it written
            return lang
        _put_lang(d, email, lang)
        _save(d)
    return lang


def _clean_origins(v: Any) -> list[str]:
    """The valid origins of a stored list (config.frame_origin), once each, at most MAX_FRAME_ORIGINS; anything else in it, or a value that is not a list, is left out. Nothing a header would
    read as more than an origin comes out, whatever the file holds."""
    got = (_cfg.frame_origin(o) for o in v) if isinstance(v, list) else ()
    return list(dict.fromkeys(o for o in got if o))[:MAX_FRAME_ORIGINS]


def frame_origins_of(email: str) -> list[str]:
    """The origins the person allowed to frame the answer frame; [] for someone who set none, for nobody signed in and for a file that cannot be read (a read writes nothing)."""
    if not email:
        return []
    try:
        with _LOCK:
            entry = _load()["users"].get(email, {})
    except OSError:
        return []
    return _clean_origins(entry.get("frame_origins"))


def set_frame_origins(email: str, origins: Any) -> list[str]:
    """Save the person's frame origins and return them as stored: each written as config.frame_origin writes it, once each, in the order given. `origins` must be a list of at most MAX_FRAME_ORIGINS
    exactly-https origins (ValueError naming the first one that is not, or the count; nothing is changed). An empty list removes the key, and a person left with no setting has no entry.
    Raises OSError when the file cannot be read or written; nothing is changed then."""
    if not isinstance(origins, list):
        raise ValueError("origins must be a list of https origins")
    clean: list[str] = []
    for o in origins:
        got = _cfg.frame_origin(o)
        if not got:
            raise ValueError(f"{str(o)[:80]!r} is not an https origin: write https://<host> or https://<host>:<port>, with nothing after it")
        if got not in clean:
            clean.append(got)
    if len(clean) > MAX_FRAME_ORIGINS:
        raise ValueError(f"at most {MAX_FRAME_ORIGINS} origins ({len(clean)} given)")
    with _LOCK:
        d = _load()
        u = d["users"].get(email)
        if clean:
            if isinstance(u, dict) and u.get("frame_origins") == clean:
                return clean
            d["users"].setdefault(email, {})["frame_origins"] = clean
        else:
            if not isinstance(u, dict) or "frame_origins" not in u:
                return clean
            u.pop("frame_origins", None)
            _tidy(d, email)
        _save(d)
    return clean


def panel_order(email: str) -> list[str]:
    """The person's side-panel order, whole (see normalize); the default order for someone who never moved a section, for nobody signed in, and for a file that cannot be
    read (a read writes nothing, so the file is left as it is)."""
    if not email:
        return list(PANEL_SECTIONS)
    try:
        with _LOCK:
            saved = _load()["users"].get(email, {}).get("panel_order")
    except OSError:
        return list(PANEL_SECTIONS)
    return normalize(saved)


def set_panel_order(email: str, names: Any) -> list[str]:
    """Save the person's order and return the whole order. `names` is what the page sent, the order of the sections it shows; it is merged into the stored full order (see
    merge), so a section the page did not draw keeps its place. An order equal to the default is stored as no entry, so "differs from the default" is only ever a real
    choice. Raises OSError when the file cannot be read or written; nothing is changed then."""
    with _LOCK:
        d = _load()
        order = merge(d["users"].get(email, {}).get("panel_order"), names)
        _put(d, email, order)
        _save(d)
    return order


def reset_panel_order(email: str) -> list[str]:
    """Back to the default order for this person; returns it. Raises OSError like set_panel_order."""
    with _LOCK:
        d = _load()
        _put(d, email, list(PANEL_SECTIONS))
        _save(d)
    return list(PANEL_SECTIONS)


def panel_prefs(email: str) -> tuple[list[str], bool]:
    """The person's side-panel order (whole, see normalize) and whether the panel is open, from one read of the file. The defaults (default order, open) for nobody signed in and for
    a file that cannot be read (a read writes nothing, so the file is left as it is)."""
    if not email:
        return list(PANEL_SECTIONS), True
    try:
        with _LOCK:
            entry = _load()["users"].get(email, {})
    except OSError:
        return list(PANEL_SECTIONS), True
    return normalize(entry.get("panel_order")), _open_of(entry)


def panel_open(email: str) -> bool:
    """Whether the person's side panel is open on a wide screen: True for someone who never closed it, for nobody signed in, for a file with no such key (one written before the
    key existed) and for a file that cannot be read."""
    return panel_prefs(email)[1]


def set_panel_open(email: str, is_open: bool) -> bool:
    """Save whether the person's side panel is open and return it. Open is the default and is stored as no key, so only a real choice (closing it) is on file. Opening a panel that is not stored closed writes nothing. Raises OSError when
    the file cannot be read or written (a read is always needed); nothing is changed then."""
    is_open = bool(is_open)
    with _LOCK:
        d = _load()
        if is_open and _open_of(d["users"].get(email, {})):
            return is_open      # open is the default and nothing is stored: nothing to write (no fsync, and an unwritable file is no error for a no-op)
        _put_open(d, email, is_open)
        _save(d)
    return is_open
