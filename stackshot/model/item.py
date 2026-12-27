"""item.py — the three readings of an item that the whole package repeats: its metadata, and whether it is open or completed. The fields themselves are declared in schema.py."""
from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from stackshot.model.schema import COMPLETED, OPEN


def meta_of(item: Mapping[str, Any]) -> dict[str, Any]:
    """The item's metadata: the stored dict itself, so a write to it is a write to the item; a new empty one, not attached to the item, when it stores none (or an empty one)."""
    return item.get("metadata") or {}


def is_open(item: Mapping[str, Any]) -> bool:
    return item.get("status") == OPEN


def is_completed(item: Mapping[str, Any]) -> bool:
    """Not the opposite of is_open: an old file's "on_hold" is neither until service/store.py reads it as open."""
    return item.get("status") == COMPLETED
