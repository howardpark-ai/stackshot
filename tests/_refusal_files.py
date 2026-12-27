"""tests/_refusal_files.py: the golden record of tests/refusal_golden_scenario.py as files, one for each source module, so two pull requests that change the refusals of two modules record two files.

What belongs to stackshot/<path>.py stands in tests/refusal_golden/<path>.json; a module with nothing recorded has no file. A place that words a refusal goes with the module it stands in, a rule's
verdicts with the write guards, and a text with the module that words most of it. A key stands in one file only, so the files put together are the whole record."""
from __future__ import annotations

import json
import pathlib
from typing import Any

FOLDER = pathlib.Path(__file__).resolve().parent / "refusal_golden"
GUARDS = "model/model_guards.py"
SECTIONS = ("rules", "sites", "texts")


def split(record: dict[str, Any], home: dict[str, str]) -> dict[str, str]:
    """The files that hold this record: name in FOLDER → text. `home`: case → the module its text goes with."""
    parts: dict[str, Any] = {}
    for section in SECTIONS:
        for key, value in record[section].items():
            module = {"rules": GUARDS, "sites": key.partition("::")[0], "texts": home.get(key, "")}[section]
            parts.setdefault(module.removesuffix(".py") + ".json", {}).setdefault(section, {})[key] = value
    return {name: json.dumps(part, indent=1, sort_keys=True, ensure_ascii=False) + "\n" for name, part in sorted(parts.items())}


def stored() -> dict[str, str]:
    """Every file under FOLDER, whatever its name: name → text."""
    return {p.relative_to(FOLDER).as_posix(): p.read_bytes().decode("utf-8", "replace") for p in sorted(FOLDER.rglob("*")) if not p.is_dir()}


def joined(files: dict[str, str]) -> dict[str, Any]:
    """The record these files hold together. A file that does not read as a part of it adds nothing."""
    record: dict[str, Any] = {s: {} for s in SECTIONS}
    for text in files.values():
        try:
            part = json.loads(text)
            found = {s: dict(part.get(s, {})) for s in SECTIONS}
        except (ValueError, TypeError, AttributeError):
            continue
        for s in SECTIONS:
            record[s].update(found[s])
    return record


def faults(want: dict[str, str], have: dict[str, str]) -> list[str]:
    """What is wrong with the files as they stand: one missing, one that no module has, one that `write` would write otherwise."""
    def shown(name: str) -> str:
        return f"tests/{FOLDER.name}/{name}"
    return ([f"no golden file for stackshot/{n.removesuffix('.json')}.py: {shown(n)}" for n in want if n not in have]
            + [f"a golden file for no module that has a refusal: {shown(n)}" for n in have if n not in want]
            + [f"a golden file is stale: {shown(n)}" for n in want if n in have and have[n] != want[n]])


def write(want: dict[str, str], have: dict[str, str]) -> list[str]:
    """Write the files that differ and delete those no module has; one line for each."""
    done = []
    for name in sorted({*want, *have}):
        path = FOLDER / name
        if name not in want:
            path.unlink()
            done.append(f"deleted tests/{FOLDER.name}/{name}")
        elif have.get(name) != want[name]:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(want[name].encode("utf-8"))
            done.append(f"wrote tests/{FOLDER.name}/{name}")
    return done
