"""snapshot_dir.py: the tool-text snapshot on disk, one file per tool.

tests/tool_text.snapshot/ holds `_connector.json` (everything but the tools: format, instructions, resources) and `<tool>.json` (that tool's entry), so two
changes to two tools touch two files. tools/tool_text.py writes it (`update`); this is the one place that splits and joins it. Stdlib only."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

CONNECTOR = "_connector.json"       # no tool is named with a leading underscore


def render(data: Any) -> str:
    return json.dumps(data, indent=2, sort_keys=True, ensure_ascii=False) + "\n"


def parts(snap: dict[str, Any]) -> dict[str, str]:
    """{file name: text} of the folder that holds `snap`."""
    out = {CONNECTOR: render({k: v for k, v in snap.items() if k != "tools"})}
    out.update({f"{name}.json": render(tool) for name, tool in (snap.get("tools") or {}).items()})
    return out


def join(texts: dict[str, str]) -> dict[str, Any]:
    """The snapshot that {file name: text} holds; ValueError when a file is not JSON or the connector file is missing or not an object."""
    head = json.loads(texts.get(CONNECTOR, ""))
    if not isinstance(head, dict):
        raise ValueError(f"{CONNECTOR} is not an object")
    return {**head, "tools": {n[: -len(".json")]: json.loads(t) for n, t in texts.items() if n != CONNECTOR}}


def files(path: Path) -> dict[str, str]:
    """{file name: text} of the .json files of the folder."""
    return {p.name: p.read_text(encoding="utf-8") for p in sorted(path.glob("*.json"))}


def read(path: Path) -> Any:
    """The snapshot at `path`: the folder, or one JSON file that holds all of it. OSError or ValueError when it cannot be read."""
    if path.is_dir():
        return join(files(path))
    return json.loads(path.read_text(encoding="utf-8"))


def write(path: Path, snap: dict[str, Any]) -> None:
    """Make the folder hold `snap`: write each file and remove the .json files of tools that are gone."""
    want = parts(snap)
    path.mkdir(parents=True, exist_ok=True)
    for p in path.glob("*.json"):
        if p.name not in want:
            p.unlink()
    for name, text in want.items():
        (path / name).write_text(text, encoding="utf-8")
