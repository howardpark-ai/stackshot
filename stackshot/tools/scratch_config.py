"""A dry run's config: find the instance's stackshot.toml, read its [paths], and write the same config with every folder moved into a scratch one."""
from __future__ import annotations

import os
import re
from pathlib import Path

PATH_KEYS = ("repo", "store", "markdown", "rules", "brain", "fleet_names", "state", "secrets", "claude_credentials", "project_touch")


def config_text(path: Path | None) -> tuple[str, Path]:
    cands = [path] if path else [Path(p).expanduser() for p in (os.environ.get("STACKSHOT_CONFIG"), os.environ.get("BOARD_MCP_CONFIG"), "~/.config/stackshot/stackshot.toml") if p]
    for c in cands:
        if c and c.exists():
            return c.read_text(encoding="utf-8"), c
    raise SystemExit("no stackshot.toml found: pass --config FILE")


def paths_of(toml: str) -> dict[str, str]:
    """The [paths] values of a config text, as written."""
    out: dict[str, str] = {}
    sect = ""
    for ln in toml.splitlines():
        m = re.match(r"^\[([^\]]+)\]", ln)
        if m:
            sect = m.group(1)
        elif sect == "paths":
            k = re.match(r'^(\w+)\s*=\s*"([^"]*)"', ln)
            if k:
                out[k.group(1)] = k.group(2)
    return out


def throwaway_config(toml: str, tmp: Path, store: Path) -> str:
    """The config text with every [paths] folder moved under `tmp` (the store to the copy `store`) and no registry database: the server imported on it can touch nothing of the instance's."""
    sect = ""
    out = []
    for ln in toml.splitlines():
        m = re.match(r"^\[([^\]]+)\]", ln)
        if m:
            sect = m.group(1)
        k = re.match(r'^(\w+)(\s*=\s*)"[^"]*"', ln) if sect == "paths" else None
        if k and k.group(1) in PATH_KEYS:
            val = str(store) if k.group(1) == "store" else str(tmp) if k.group(1) == "repo" else str(tmp / k.group(1))     # the store lies inside the repo folder, as publish.py requires
            ln = f'{k.group(1)} = "{val}"'
        out.append(ln)
    from stackshot.tools.compare_pair_reads import without_registry_database  # noqa: PLC0415
    return without_registry_database("\n".join(out) + "\n")
