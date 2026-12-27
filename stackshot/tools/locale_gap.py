"""locale_gap.py: `python3 -m stackshot.tools.locale_gap [FOLDER]`, the language files of the instance against the English catalog of this tree (web/i18n.py).

A second language's file lives outside the repository (`[ui] locale_dir`), so a key added to the catalog shows in English on the Korean board until the file gives it. deploy.sh runs this on the tree it is about to deploy, before
the merge: a file that lacks a key (or refuses a value) stops the deploy with the keys named, and the checkout stays as it was.

Exit 0: every file gives every key, or no folder is set (an install with one language). Exit 1: a gap, the missing and refused keys printed. Exit 2: a folder or file that cannot be read (the deploy goes on and says so).
`FOLDER` overrides the config's `[ui] locale_dir`."""
from __future__ import annotations

import json
import sys
from pathlib import Path

from stackshot.web import i18n


def gaps(folder: Path) -> dict[str, dict[str, list[str]]]:
    """{code: {"missing": [keys the file lacks], "refused": [keys whose value fell back to English]}} for each second language whose file exists in `folder`; a file that cannot be read raises OSError or ValueError."""
    out: dict[str, dict[str, list[str]]] = {}
    for code in i18n.LANGS:
        if code == i18n.DEFAULT:
            continue
        p = folder / f"{code}.json"
        if not p.is_file():
            continue
        raw = json.loads(p.read_text(encoding="utf-8-sig"))
        if not isinstance(raw, dict):
            raise ValueError(f"{p} is not a JSON object")
        good, _ = i18n.validate(raw)
        refused = sorted(k for k in raw if k in i18n.EN and k not in good and not str(k).startswith("_"))
        out[code] = {"missing": sorted(k for k in i18n.EN if k not in raw), "refused": refused}
    return out


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    folder = Path(argv[0]).expanduser() if argv else i18n._folder()
    if folder is None:
        print("locale_gap: no [ui] locale_dir, one language")
        return 0
    try:
        found = gaps(folder)
    except (OSError, ValueError) as e:
        print(f"locale_gap: cannot read the language files in {folder}: {e.__class__.__name__}: {e}", file=sys.stderr)
        return 2
    bad = False
    for code, g in found.items():
        for what, keys in g.items():
            if keys:
                bad = True
                print(f"locale_gap: {folder / (code + '.json')} has {len(keys)} {what} key(s): {', '.join(keys[:12])}{' ...' if len(keys) > 12 else ''}", file=sys.stderr)
    if not bad:
        print(f"locale_gap: {', '.join(found) or 'no second language file'} give every one of {len(i18n.EN)} keys")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
