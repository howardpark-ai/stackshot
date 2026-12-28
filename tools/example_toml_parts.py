#!/usr/bin/env python3
"""tools/example_toml_parts.py: stackshot.example.toml is written in fragments (stackshot.example.toml.d/) and generated from them.

    python3 tools/example_toml_parts.py               write stackshot.example.toml
    python3 tools/example_toml_parts.py --check       exit 1 when the file is not what its fragments make
    python3 tools/example_toml_parts.py --out DIR     write the file into DIR instead of the repo root

Full notes: docs/tool-notes.md, "tools/example_toml_parts.py".
"""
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
