#!/usr/bin/env python3
"""tools/item_fields.py: the table of an item's fields in docs/item-model.md, written from stackshot/model/schema.py, the one place that declares them.

    python3 tools/item_fields.py            write docs/item-model/06a-the-items-fields.md, then `python3 tools/docs_parts.py item-model` writes the page
    python3 tools/item_fields.py --check    exit 1 when the part is not what the schema makes

Standard library only."""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from stackshot.model import schema  # noqa: E402

PART = ROOT / "docs" / "item-model" / "06a-the-items-fields.md"
HEAD = ("- **The item's fields** (`stackshot/model/schema.py`; `tools/item_fields.py` writes this part, so edit the schema). Every key is optional. **current** is written and read today, "
        "**legacy** is an older form that items still store and readers still take, **retired** is one a write or a one-time pass drops.\n")


def table(title: str, cls: type) -> str:
    rows = "".join(f"  | `{f.name}` | {f.type.replace('|', chr(92) + '|')} | {f.generation} | {f.about.replace('|', chr(92) + '|')} |\n" for f in schema.fields(cls))
    return f"\n  {title}\n\n  | key | type | generation | what it is |\n  |---|---|---|---|\n{rows}"


def render() -> str:
    return HEAD + table("Top level of the item's file:", schema.Item) + table("Under `metadata`:", schema.Metadata)


def main(argv: list[str]) -> int:
    if argv == ["--check"]:
        if PART.read_text(encoding="utf-8") == render():
            return 0
        print(f"item_fields: {PART.relative_to(ROOT)} is stale: run python3 tools/item_fields.py and python3 tools/docs_parts.py item-model", file=sys.stderr)
        return 1
    PART.write_text(render(), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
