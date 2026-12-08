#!/usr/bin/env python3
"""tools/docs_parts.py: the docs that many pull requests edit are written in parts, and the page at the old path is generated from them.

docs/<name>/NN-<slug>.md are the parts of docs/<name>.md: the header part (number 0, `00-header.md`, or `000-header.md` where the numbers are three digits) holds the H1 and
the intro, every other part is one unit (one bullet of a list page, one section of a headed page). The page is the parts joined in file-name order with nothing added or
removed, so each part keeps its own trailing blank line, and a part ends with a newline. Two pull requests that change two units change two files and no longer conflict.

The number of a part is its place in the page, and it is the only thing two pull requests that each add a part could share. The rule for a new part's number:
- Take a free number between the two parts the unit goes between, never "the next number": two pull requests that both take the next one collide. `front-door/` is
  numbered in steps of 10 (`010`, `020`, ...), so a unit between `120` and `130` is `125-<slug>.md`, and a second one `127-<slug>.md`.
- A number is 2 or 3 digits, the same width for every part of a doc, optionally followed by one letter (`NNa-<slug>.md`, which sorts after `NN-` and before `NN+1`: `-`
  sorts before a letter). The slug is lowercase letters, digits and hyphens.
- Every doc has its header part (number 0, `00-header.md` or `000-header.md`): this tool refuses a doc with none (the check below, and `--check`).
- No two parts of a doc have the same number: this tool refuses a doc where they do (the check below, and `--check`), and so does the build.
The page's text and headings are the parts' text: a link, an anchor or a test that reads docs/<name>.md reads the generated page.

    python3 tools/docs_parts.py [NAME ...]               write docs/<name>.md for each NAME (default: every split doc)
    python3 tools/docs_parts.py --check [NAME ...]       exit 1 when a page is not what its parts make (a part changed without regenerating, or the page edited by hand)
    python3 tools/docs_parts.py --out DIR [NAME ...]     write the pages into DIR instead of docs/ (a scenario compares them with the committed ones)

The pages are listed in `.github/single-writer-files`, so a pull request that edits one passes only when it is what this command writes (tools/single_writer.py).
Standard library only."""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DOCS = ROOT / "docs"
# the docs written in parts: docs/<name>.md is generated from docs/<name>/*.md
SPLIT = ("board-ui", "front-door", "item-model", "stall-and-ladder")


def part_files(name: str, docs: Path = DOCS) -> list[Path]:
    return sorted((docs / name).glob("*.md"), key=lambda p: p.name)


PART_NAME = re.compile(r"(\d{2,3})([a-z]?)-[a-z0-9]+(?:-[a-z0-9]+)*\.md")


def check_names(name: str, docs: Path = DOCS) -> None:
    """Refuse a doc whose part names are not NN-slug.md of one width, that has no header part, or whose parts share a number (see this file's docstring for the rule)."""
    files = [p.name for p in part_files(name, docs)]
    bad = [f for f in files if not PART_NAME.fullmatch(f)]
    if bad:
        raise SystemExit(f"docs_parts: docs/{name}/: not a part name (NN-slug.md, 2 or 3 digits, an optional letter, then a lowercase slug): {', '.join(bad)}")
    widths = {len(PART_NAME.fullmatch(f).group(1)) for f in files}
    if len(widths) > 1:
        raise SystemExit(f"docs_parts: docs/{name}/: the numbers are not all of one width (2 or 3 digits): {', '.join(files)}")
    if not any(re.fullmatch(r"0+-header\.md", f) for f in files):
        raise SystemExit(f"docs_parts: docs/{name}/: no header part (number 0: 00-header.md, or 000-header.md in a three-digit doc)")
    seen: dict[str, str] = {}
    for f in files:
        num = f.split("-", 1)[0]
        if num in seen:
            raise SystemExit(f"docs_parts: docs/{name}/: {seen[num]} and {f} share the number {num}; give the new part a free number between its neighbours")
        seen[num] = f


def build(name: str, docs: Path = DOCS) -> bytes:
    """The bytes of docs/<name>.md: its parts in file-name order, joined with nothing."""
    parts = part_files(name, docs)
    if not parts:
        raise SystemExit(f"docs_parts: docs/{name}/ holds no part")
    check_names(name, docs)
    out = []
    for p in parts:
        b = p.read_bytes()
        if not b.strip():
            raise SystemExit(f"docs_parts: {p.relative_to(docs.parent)} is empty")
        if not b.endswith(b"\n"):
            raise SystemExit(f"docs_parts: {p.relative_to(docs.parent)} does not end with a newline")
        out.append(b)
    return b"".join(out)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="generate the docs pages written in parts (see this file's docstring)")
    ap.add_argument("names", nargs="*", help=f"docs to build (default: {', '.join(SPLIT)})")
    ap.add_argument("--check", action="store_true", help="write nothing; exit 1 when a page is not what its parts make")
    ap.add_argument("--out", type=Path, help="write the pages into this folder instead of docs/")
    a = ap.parse_args(argv)
    names = a.names or list(SPLIT)
    bad = [n for n in names if n not in SPLIT]
    if bad:
        print(f"docs_parts: not a split doc: {', '.join(bad)} (SPLIT in tools/docs_parts.py: {', '.join(SPLIT)})")
        return 2
    stale = []
    for n in names:
        want = build(n)
        dest = (a.out or DOCS) / f"{n}.md"
        if a.check:
            if not dest.is_file() or dest.read_bytes() != want:
                stale.append(f"docs/{n}.md")
        else:
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(want)
    if stale:
        print("docs_parts: not what the parts make: " + ", ".join(stale))
        print("Edit a part (docs/<name>/NN-<slug>.md), never the page, then run: python3 tools/docs_parts.py")
        return 1
    if a.check:
        print(f"docs_parts: ok ({len(names)} page(s) are what their parts make).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
