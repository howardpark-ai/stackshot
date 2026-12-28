"""tools/translate_retranslate_plain.py — find the cached Korean strings that are in the plain register (they end in a plain verb form where the translator now asks for polite Korean) and mark them to be made again, so the next round of the translator translates them. The stored Korean stays until an accepted answer replaces it.

  tools/translate_retranslate_plain.py            DRY RUN (the default): reads the item caches, writes nothing; lists each string that fails the register check (the item, the start of its Korean) and the totals.
  tools/translate_retranslate_plain.py --apply    adds each such string to its item's `redo` list and clears its tries and parked mark, one item at a time under the cache's own lock (the one the server's thread takes), then reads the item back.

The instance is the one of the config (STACKSHOT_CONFIG, else the usual search), so one run is one board: the caches are `<state>/translations/ko/<id>.json`, `strings` mapping the sha256 of the stripped English text to its Korean. The check is the one the translator
applies to a new answer (translate._plain). A canvas's cache (`canvas-<n>.json`) is left alone: a canvas page's text is not held to the register. Nothing here calls a model or spends anything; the marked strings are translated again by the server's thread
(or `stackshot translate --backfill`) when it next looks at their items, under the daily cap, and an item the server does not touch again is picked up by the backfill. Running it again changes nothing.
Exit codes: 0 done, a dry run, or nothing to do · 1 the config cannot be read, the cache folder is not there, a cache file cannot be written, or the read-back found a plain string not marked."""
from __future__ import annotations
import os as _os, sys as _sys
if not __package__:   # started as a script (python3 stackshot/<area>/<name>.py): the checkout must be importable
    _here = _os.path.dirname(_os.path.abspath(__file__))
    _sys.path[:] = [_os.path.dirname(_os.path.dirname(_here))] + [p for p in _sys.path if _os.path.abspath(p or ".") != _here]

import argparse
from pathlib import Path

tr = None       # stackshot.service.translate, imported by main() once the config is known to load: importing it reads the config

SHOW = 60       # how much of a Korean string is shown


def files() -> list[Path]:
    """The item caches, in name order: not a canvas's, not the lock or the change stamp."""
    d = tr.cache_dir()
    return sorted(p for p in d.glob("*.json") if not p.name.startswith("canvas-")) if d.is_dir() else []


def plain_in(cache: dict) -> list[str]:
    """The keys whose Korean is in the plain register and that are not yet marked to be made again."""
    return [k for k, v in cache["strings"].items() if isinstance(v, str) and tr._plain(v) and k not in cache["redo"]]


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Mark the cached Korean strings in the plain register so that the translator makes them again: a dry run by default.")
    ap.add_argument("--apply", action="store_true", help="mark them in the caches (one item at a time, under the cache's lock)")
    a = ap.parse_args(argv)
    global tr
    try:
        from stackshot.service import translate as tr
    except (OSError, ValueError) as e:      # the config file is missing or not TOML (importing the translator reads it)
        print(f"the config cannot be read: {e}")
        return 1
    print(f"caches: {tr.cache_dir()}")
    if not tr.cache_dir().is_dir():
        print(f"the translation cache folder was not found: {tr.cache_dir()}")
        return 1
    found = marked = 0
    left = []
    for path in files():
        gid = path.stem
        hit = plain_in(tr._read(path))
        if not hit:
            continue
        found += len(hit)
        strings = tr._read(path)["strings"]
        for k in hit:
            print(f"{gid}  {k[:12]}  {strings[k][:SHOW]!r}")
        if not a.apply:
            continue
        try:
            with tr._cache(gid) as c:
                for k in plain_in(c):
                    c["redo"].append(k)
                    c["tries"].pop(k, None)
                    c["parked"].pop(k, None)
                    marked += 1
        except OSError as e:
            print(f"{gid}: cannot be written: {e}")
            return 1
        left += plain_in(tr._read(path))
    print(f"\nplain strings: {found}   marked: {marked}")
    if not found:
        print("nothing to do: no cached string in the plain register is unmarked")
        return 0
    if not a.apply:
        print("dry run: nothing written; --apply marks them")
        return 0
    if left:
        print(f"read-back: {len(left)} plain strings are not marked")
        return 1
    print("read-back: every plain string is marked")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
