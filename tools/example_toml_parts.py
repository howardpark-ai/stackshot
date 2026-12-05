#!/usr/bin/env python3
"""tools/example_toml_parts.py: stackshot.example.toml is the most edited file of the repo, so it is written in fragments and the file at the old path is generated from them.

stackshot.example.toml.d/NNN-<table>.toml are the fragments of stackshot.example.toml: `000-header.toml` holds the comment header, every other fragment is one top-level
table in reading order, with its sub-tables ([github.moved], [runners.labels]) and its rows ([[members]], [[machines_panel.packages]]), the comment lines that go with a key
and the blank line that ends the table. The file is the fragments joined in file-name order with nothing added or removed, so each fragment keeps its own trailing blank
line, and a fragment ends with a newline. The numbers have three digits and run in steps of 10: a new table takes a free number between two (`015-x.toml` sits between
`010-` and `020-`), and the three digits keep the file-name order the numeric order. Two pull requests that change two tables change two fragments and no longer conflict.
The file's text is the fragments' text: a test, a regex patch or a reader of stackshot.example.toml (and the link tests/example_base.toml) reads the generated file.

    python3 tools/example_toml_parts.py               write stackshot.example.toml
    python3 tools/example_toml_parts.py --check       exit 1 when the file is not what its fragments make (a fragment changed without regenerating, or the file edited by hand)
    python3 tools/example_toml_parts.py --out DIR     write the file into DIR instead of the repo root (a scenario compares it with the committed one)

The file is listed in `.github/single-writer-files`, so a pull request that edits it passes only when it is what this command writes (tools/single_writer.py).
Standard library only."""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TARGET = "stackshot.example.toml"
PARTS = TARGET + ".d"


def part_files(root: Path = ROOT) -> list[Path]:
    return sorted((root / PARTS).glob("*.toml"), key=lambda p: p.name)


def build(root: Path = ROOT) -> bytes:
    """The bytes of stackshot.example.toml: its fragments in file-name order, joined with nothing."""
    parts = part_files(root)
    if not parts:
        raise SystemExit(f"example_toml_parts: {PARTS}/ holds no fragment")
    out = []
    for p in parts:
        b = p.read_bytes()
        if not b.strip():
            raise SystemExit(f"example_toml_parts: {PARTS}/{p.name} is empty")
        if not b.endswith(b"\n"):
            raise SystemExit(f"example_toml_parts: {PARTS}/{p.name} does not end with a newline")
        out.append(b)
    return b"".join(out)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="generate stackshot.example.toml from its fragments (see this file's docstring)")
    ap.add_argument("--check", action="store_true", help="write nothing; exit 1 when the file is not what its fragments make")
    ap.add_argument("--out", type=Path, help="write the file into this folder instead of the repo root")
    a = ap.parse_args(argv)
    want = build()
    dest = (a.out or ROOT) / TARGET
    if a.check:
        if not dest.is_file() or dest.read_bytes() != want:
            print(f"example_toml_parts: not what the fragments make: {TARGET}")
            print(f"Edit a fragment ({PARTS}/NNN-<table>.toml), never the file, then run: python3 tools/example_toml_parts.py")
            return 1
        print(f"example_toml_parts: ok ({TARGET} is what its {len(part_files())} fragment(s) make).")
        return 0
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_bytes(want)
    return 0


if __name__ == "__main__":
    sys.exit(main())
