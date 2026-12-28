"""tools/translation_names_report.py — where a person's name may have been rewritten in an item's Korean text (read only, always exit 0).

For every OPEN item (status `open`, held and parked ones included) of every board this server knows (`stackshot.core.boards.listing()`: the main board and each board of the boards folder),
it looks in each translated string of the item (the strings the translator sends: subject, description, next, ask, ...) for words that look like a person's name, and shows beside each the
sentence of the Korean text that corresponds and whether the Latin name still stands in the Korean text. A name that is gone from the Korean was transliterated or replaced: those rows come
first. It reads the items and `<state>/translations/ko/<id>.json` of each board and nothing else; it writes nothing and calls no model or network.

The heuristic, on purpose simple (it lists candidates for a person to read, it decides nothing):
  * code spans, fenced blocks, links, URLs, paths, ids and the like are set aside the way the translator sets them aside (translate._PROTECT);
  * a candidate is a run of 1 to 3 capitalized words (`Alex`, `Alex Example`) in the English text; a word with a second capital (`GitHub`, `PR`), a digit or a hyphen is not part of one;
  * a one-word run that opens a sentence or a line is dropped (`Check`, `The`; so a lone first name at a sentence start is missed); a longer run there is kept, and words of the stoplist are trimmed off its ends;
  * stoplist: month and day names, common sentence words, product and tool words (translate._KEPT_WORDS and a few more), the names of the model's own prompt, and every word of the glossary
    file (`[glossary] terms`: each retired word and each term that replaces it);
  * `mapped` says whether the candidate is in the names file (`[translate] names_file`).
The Korean sentence: the one that holds the Latin name when it stands there; else, when the English and Korean text have as many sentences, the sentence at the same place; else the start of the Korean text.

  tools/translation_names_report.py            text: counts, then one block per row (board, item id, subject, the name, the English sentence and the Korean one)
  tools/translation_names_report.py --json     the same as one JSON object {"counts": ..., "rows": [...]}
  tools/translation_names_report.py --max N    at most N rows (default 200); the counts say how many there were

Output is counts, ids, subjects and snippets only. Exit 0 always: a board or file that cannot be read is counted under `unreadable` and the rest goes on; a failure of the tool itself is one line."""
from __future__ import annotations
import os as _os, sys as _sys
if not __package__:   # started as a script (python3 stackshot/<area>/<name>.py): the checkout must be importable
    _here = _os.path.dirname(_os.path.abspath(__file__))
    _sys.path[:] = [_os.path.dirname(_os.path.dirname(_here))] + [p for p in _sys.path if _os.path.abspath(p or ".") != _here]

import argparse
import json
import re
from pathlib import Path
from typing import Any

MAX_ROWS = 200
SNIPPET = 140       # the longest sentence shown
SUBJECT = 80

_CAP = r"[A-Z][a-z]{2,}"
_RUN = re.compile(rf"(?<![A-Za-z0-9_-]){_CAP}(?:[ \t]+{_CAP}){{0,2}}(?![A-Za-z0-9_-])")
_AFTER_END = re.compile(r"(?:[.!?:;\u3002]\s+|\n)[\s>*#\-\u2022\d.)]*$")      # what stands before a word that opens a sentence or a line (the text is given a line break in front, so its first word opens one)
_STOP = frozenset("""the this that these those there then than they them their what when where which while with without would will was were who whom whose why how and but for from into onto over under
 also any all each every both either neither some such not now new old one two three four five six seven eight nine ten first second third next last more most less least only just still yet very
 here again once ask asked check checked add added fix fixed see use used make made run ran open close closed done todo note notes please thanks thank yes sure let its our your his her she him
 monday tuesday wednesday thursday friday saturday sunday january february march april may june july august september october november december
 decide recommend stakes before after during because since until unless although though however therefore otherwise instead
 slack github gitlab google cloud gmail notion claude anthropic amazon aws bedrock linux ubuntu windows chrome firefox safari android python javascript typescript docker kubernetes postgres redis
 stackshot sala gbrain board item session agent canvas mockup korean english hangul""".split())


def _stoplist() -> set[str]:
    """Lowercase words that are no names: the fixed list, the translator's kept words, and the words of the glossary file."""
    from stackshot.model import glossary_words as _g
    from stackshot.service import translate as tr
    words = set(_STOP) | set(tr._KEPT_WORDS)
    try:
        ents, _ = _g.entries()
        for e in ents:
            words |= {w.lower() for w in re.findall(r"[A-Za-z]+", e["word"] + " " + " ".join(e["use"]))}
    except Exception:  # noqa: BLE001 - a glossary that cannot be read only makes the list shorter
        pass
    return words


def candidates(text: str, stop: set[str]) -> list[str]:
    """The person-name candidates of an English text, in order, each once."""
    from stackshot.service import translate as tr
    prose = tr._PROTECT.sub(lambda m: " " * len(m.group(0)), re.sub(r"```.*?(?:```|\Z)", lambda m: " " * len(m.group(0)), text, flags=re.S))
    found: dict[str, None] = {}
    for m in _RUN.finditer(prose):
        words = m.group(0).split()
        if len(words) == 1 and _AFTER_END.search(("\n" + prose[:m.start()])[-40:]):
            continue
        while words and words[0].lower() in stop:
            words = words[1:]
        while words and words[-1].lower() in stop:
            words = words[:-1]
        if words and not any(w.lower() in stop for w in words):
            found[" ".join(words)] = None
    return list(found)


def _sentences(text: str) -> list[str]:
    from stackshot.service import translate as tr
    return [s.strip() for s in tr._SENTENCE_END.split(text) if s.strip()]


def _clip(text: str, n: int = SNIPPET) -> str:
    t = " ".join(text.split())
    return t if len(t) <= n else t[: n - 1] + "\u2026"


def corresponding(name: str, source: str, ko: str) -> tuple[str, bool]:
    """(the Korean sentence that goes with the sentence of `source` that holds `name`, whether `name` stands in the Korean text)."""
    kos = _sentences(ko)
    here = [s for s in kos if name in s]
    if here:
        return here[0], True
    ens = _sentences(source)
    at = next((i for i, s in enumerate(ens) if name in s), None)
    if at is not None and len(ens) == len(kos):
        return kos[at], name in ko
    return ko, name in ko


def board_rows(board: Any, stop: set[str], mapped: dict[str, str], counts: dict[str, int]) -> list[dict[str, Any]]:
    """The rows of one board; `counts` is added to."""
    from stackshot.service import translate as tr
    from stackshot.tools import next_report as _nr
    skipped: list[Path] = []
    items = _nr.load_all(board.store, skipped)
    counts["unreadable"] += len(skipped)
    rows: list[dict[str, Any]] = []
    for gid in sorted(items, key=_nr.num):
        item = items[gid]
        if item.get("status") != "open":
            continue
        counts["open_items"] += 1
        have = tr._read(Path(board.state) / "translations" / tr.LANG / f"{gid}.json")["strings"]
        seen: set[str] = set()
        translated = False
        for source in tr.item_strings(item):
            ko = tr.kept(have, source)
            if ko is None:
                if tr.wants(source):
                    counts["strings_without_korean"] += 1
                continue
            translated = True
            for name in candidates(source, stop):
                if name in seen:
                    continue
                seen.add(name)
                sentence, there = corresponding(name, source, ko)
                en = next((s for s in _sentences(source) if name in s), source)
                rows.append({"board": board.name, "item": gid, "subject": _clip(str(item.get("subject") or ""), SUBJECT), "name": name, "mapped": name in mapped,
                             "latin_in_korean": there, "english": _clip(en), "korean": _clip(sentence)})
        counts["items_with_korean"] += translated
    return rows


def report(max_rows: int = MAX_ROWS) -> dict[str, Any]:
    """{"counts": {...}, "rows": [...]} of every readable board; never raises for a board or a file."""
    from stackshot.core import boards as _boards
    from stackshot.service import translate as tr
    counts = {"boards": 0, "boards_unreadable": 0, "open_items": 0, "items_with_korean": 0, "strings_without_korean": 0, "unreadable": 0, "candidates": 0, "latin_missing_in_korean": 0, "shown": 0}
    stop, mapped = _stoplist(), tr.names_map()
    found, skipped = _boards.listing()
    counts["boards_unreadable"] = len(skipped)
    rows: list[dict[str, Any]] = []
    for b in found:
        if b.store is None or b.state is None:
            continue
        try:
            rows += board_rows(b, stop, mapped, counts)
            counts["boards"] += 1
        except Exception:  # noqa: BLE001 - one board that cannot be read does not stop the others
            counts["boards_unreadable"] += 1
    rows.sort(key=lambda r: r["latin_in_korean"])       # a name gone from the Korean first (a stable sort keeps the board and id order)
    counts["candidates"] = len(rows)
    counts["latin_missing_in_korean"] = sum(not r["latin_in_korean"] for r in rows)
    rows = rows[:max_rows]
    counts["shown"] = len(rows)
    return {"counts": counts, "rows": rows}


def text_of(result: dict[str, Any]) -> str:
    out = ["counts: " + ", ".join(f"{k}={v}" for k, v in result["counts"].items()), ""]
    for r in result["rows"]:
        out += [f"{r['board']}:{r['item']}  {r['subject']}", f"  name: {r['name']}   mapped: {'yes' if r['mapped'] else 'no'}   latin still in the Korean: {'yes' if r['latin_in_korean'] else 'NO'}",
                f"  en: {r['english']}", f"  ko: {r['korean']}", ""]
    return "\n".join(out)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="List the person-name candidates of open items and what the Korean text has for them (read only; exit 0 always).")
    ap.add_argument("--json", action="store_true", help="one JSON object instead of text")
    ap.add_argument("--max", type=int, default=MAX_ROWS, help=f"the most rows shown (default {MAX_ROWS})")
    a = ap.parse_args(argv)
    try:
        result = report(max(0, a.max))
    except Exception as e:  # noqa: BLE001 - the report never fails the caller
        print(f"translation_names_report: cannot run ({e.__class__.__name__}: {e})")
        return 0
    print(json.dumps(result, ensure_ascii=False, indent=1) if a.json else text_of(result))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
