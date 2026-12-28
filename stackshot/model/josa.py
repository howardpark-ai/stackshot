"""model/josa.py — the Korean particle that follows a phrase or name the server or the model put there: eul/reul, i/ga, eun/neun, gwa/wa, euro/ro."""
from __future__ import annotations
import re

# (after a final consonant, after a vowel). The first is also the form a final rieul does not take for "euro / ro".
_PAIRS = (("\uC744", "\uB97C"), ("\uC774", "\uAC00"), ("\uC740", "\uB294"), ("\uACFC", "\uC640"), ("\uC73C\uB85C", "\uB85C"))
_RIEUL = 8
_DIGIT_FINAL = (21, _RIEUL, 0, 16, 0, 0, 1, _RIEUL, _RIEUL, 0)      # 0..9 by the Korean sound: yeong, il, i, sam, sa, o, yuk, chil, pal, gu
# The particle right after the phrase: closing marks may stand between, and only another particle may follow, so a copula or a longer word stays as written.
_AFTER = re.compile("(?P<close>[*_)\\]\"']*)(?P<p>\uC73C\uB85C|[\uC744\uB97C\uC774\uAC00\uC740\uB294\uACFC\uC640\uB85C])"
                    "(?=$|[^\uAC00-\uD7A3]|[\uB3C4\uB294\uB9CC\uC758]|\uBD80\uD130|\uC11C|\uC368)")


def final_of(word: str) -> int | None:
    """The final consonant of the last sound of `word` (0: none), for a Hangul syllable or a digit. None: not known."""
    c = word.rstrip("*_)]\"'")[-1:]
    if "\uAC00" <= c <= "\uD7A3":
        return (ord(c) - 0xAC00) % 28
    return _DIGIT_FINAL[int(c)] if c and c in "0123456789" else None


def name_final(name: str) -> int | None:
    """`final_of` for a Latin name such as a session's, by how Korean says its end (the loanword spelling rules): 0 a vowel sound, else the final consonant. None: a digit (`final_of` knows it) or an ending said either way, which stays as written.
    A stop (p, t, k) closes the syllable only after one short vowel (bot, app, deck); after another consonant it takes a vowel of its own (shift, desk, jump)."""
    low = name.lower()
    if not low or not ("a" <= low[-1] <= "z"):
        return None
    if low.endswith("check") or re.split("[-_]", low)[-1] in ("set", "kit", "net", "bit", "hit"):      # said with a vowel after the stop: che-keu, se-teu
        return 0
    if low.endswith("ng"):
        return 21
    if low.endswith(("le", "me", "ne")):                      # a silent e: pipeline, console, home
        low = low[:-1]
    if low.endswith("pp"):                                    # a doubled p is one sound: app
        low = low[:-1]
    last, before = low[-1], low[-2:-1]
    if last in "lmn":
        return {"l": _RIEUL, "m": 16, "n": 4}[last]
    if low.endswith("ck"):
        return 1
    if last in "ptkbc":
        if before and before not in "aeiou":
            return 0
        short = len(low) > 1 and before != "" and (len(low) < 3 or low[-3] not in "aeiou")
        return {"p": 17, "t": 19, "k": 1}.get(last) if short else None
    return 0


def fit(word: str, rest: str, final: int | None = None) -> str:
    """`rest`, the text that follows `word`, with the particle it opens with in the form `word` takes. Unchanged when it opens with none or the sound of `word` is not known."""
    final = final_of(word) if final is None else final
    m = _AFTER.match(rest)
    if final is None or not m:
        return rest
    for closed, open_ in _PAIRS:
        if m["p"] in (closed, open_):
            vowel = not final or (open_ == "\uB85C" and final == _RIEUL)
            return m["close"] + (open_ if vowel else closed) + rest[m.end():]
    return rest


def replace(text: str, spans: list[tuple[int, int, str]]) -> str:
    """`text` with each (start, end, phrase) of `spans`, in order, replaced by its phrase, and the particle after each made to fit it."""
    out, pos, placed = [], 0, ""
    for start, end, phrase in spans:
        out += [fit(placed, text[pos:start]), phrase]
        pos, placed = end, phrase
    return "".join(out) + fit(placed, text[pos:])
