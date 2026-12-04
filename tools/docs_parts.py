#!/usr/bin/env python3
"""tools/docs_parts.py: the docs that many pull requests edit are written in parts, and the page at the old path is generated from them.

docs/<name>/NN-<slug>.md are the parts of docs/<name>.md: `00-header.md` holds the H1 and the intro, every other part is one unit (one bullet of a list page, one
section of a headed page). The page is the parts joined in file-name order with nothing added or removed, so each part keeps its own trailing blank line, and a part
ends with a newline. Two pull requests that change two units change two files and no longer conflict. A new unit is a new file: the next number, or `NNa-<slug>.md`
to sit between NN and NN+1 (`-` sorts before a letter, so `15-x.md` < `15a-x.md` < `16-x.md`). The page's text and headings are the parts' text: a link, an anchor or
a test that reads docs/<name>.md reads the generated page.

    python3 tools/docs_parts.py [NAME ...]               write docs/<name>.md for each NAME (default: every split doc)
    python3 tools/docs_parts.py --check [NAME ...]       exit 1 when a page is not what its parts make (a part changed without regenerating, or the page edited by hand)
    python3 tools/docs_parts.py --out DIR [NAME ...]     write the pages into DIR instead of docs/ (a scenario compares them with the committed ones)

The pages are listed in `.github/single-writer-files`, so a pull request that edits one passes only when it is what this command writes (tools/single_writer.py).
Standard library only."""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DOCS = ROOT / "docs"
# the docs written in parts: docs/<name>.md is generated from docs/<name>/*.md
SPLIT = ("board-ui", "front-door", "item-model", "stall-and-ladder")


def part_files(name: str, docs: Path = DOCS) -> list[Path]:
    return sorted((docs / name).glob("*.md"), key=lambda p: p.name)


def build(name: str, docs: Path = DOCS) -> bytes:
    """The bytes of docs/<name>.md: its parts in file-name order, joined with nothing."""
    parts = part_files(name, docs)
    if not parts:
        raise SystemExit(f"docs_parts: docs/{name}/ holds no part")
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
