#!/usr/bin/env python3
"""tools/sync_sala_composer.py — the pinned copy of sala's composer code, and the record that guards it. Stdlib only (Python 3.11+).

The reply box's attachment module (the paperclip, the chips, the uploads) is sala's code: sala is the source, stackshot keeps a pinned copy
(shared/attach.js, shared/attach.css) and the record shared/sala-composer.lock.json: for each copied file its path in sala, sala's commit, the sha256 of
sala's text and the sha256 of the copy, and the few marked blocks that are stackshot's own (the pin note at the top, a reworded comment). The copy may
differ from sala only in those blocks, which the record names with the text on both sides. docs/composer-pin.md says how to update and why CI never fetches sala.

    python3 tools/sync_sala_composer.py [--sala ~/salamander] [--apply] [--allow-dirty]

  dry run (the default): per file, whether the copy is what sala's working tree gives (sala's text with the own blocks applied); exit 0 when every file
                         matches, 1 when one differs or an own block no longer applies. Changes nothing.
  --apply:               rewrites the copy and the record from sala's working tree. Refused when sala has a changed tracked file (an untracked file does not count)
                         or its HEAD is not on its main line (an ancestor of main or origin/main), unless --allow-dirty.

`verify(root)` is the check CI runs (tests/sala_composer_scenario.py): the record against the copy only, no network, no sala checkout."""
from __future__ import annotations

import argparse
import hashlib
import json
import pathlib
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
LOCK = "shared/sala-composer.lock.json"


def sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def read(path: pathlib.Path) -> str:
    return path.read_bytes().decode("utf-8")


def apply_own(sala_text: str, own: list[dict]) -> str:
    """The copy's text from sala's: each own block applied. A block is {"name", "kind": "prepend", "text"} (text put at the very start) or
    {"name", "kind": "replace", "sala", "copy"} (sala's `sala` text, found exactly once, becomes `copy`). Raises ValueError when a block does not apply."""
    out = sala_text
    for b in own:
        if b["kind"] == "prepend":
            out = b["text"] + out
        elif b["kind"] == "replace":
            if out.count(b["sala"]) != 1:
                raise ValueError(f'own block {b["name"]!r}: sala\'s text is found {out.count(b["sala"])} times, not once')
            out = out.replace(b["sala"], b["copy"], 1)
        else:
            raise ValueError(f'own block {b.get("name")!r}: unknown kind {b["kind"]!r}')
    return out


def undo_own(copy_text: str, own: list[dict]) -> str:
    """sala's text from the copy's: each own block taken out, last first. Raises ValueError when the copy does not hold a block as the record says."""
    out = copy_text
    for b in reversed(own):
        if b["kind"] == "prepend":
            if not out.startswith(b["text"]):
                raise ValueError(f'own block {b["name"]!r}: the copy does not start with the recorded text')
            out = out[len(b["text"]):]
        elif b["kind"] == "replace":
            if out.count(b["copy"]) != 1:
                raise ValueError(f'own block {b["name"]!r}: the copy holds the recorded text {out.count(b["copy"])} times, not once')
            out = out.replace(b["copy"], b["sala"], 1)
        else:
            raise ValueError(f'own block {b.get("name")!r}: unknown kind {b["kind"]!r}')
    return out


def load_lock(root: pathlib.Path) -> dict:
    return json.loads(read(root / LOCK))


def verify(root: pathlib.Path) -> list[str]:
    """What is wrong between the copy and the record, from the two alone: [] when nothing. Names the file and both hashes."""
    try:
        lock = load_lock(root)
    except (OSError, ValueError) as e:
        return [f"{LOCK}: the record cannot be read: {e}"]
    problems: list[str] = []
    files = lock.get("files")
    if not isinstance(files, list) or not files:
        return [f"{LOCK}: the record lists no file"]
    for f in files:
        name = f.get("copy", "?")
        p = root / name
        if not p.is_file():
            problems.append(f"{name}: the pinned file is missing")
            continue
        try:
            text = read(p)
        except UnicodeDecodeError:
            problems.append(f"{name}: the file is not UTF-8 text")
            continue
        have = sha(text)
        if have != f.get("copy_sha256"):
            problems.append(f"{name}: the copy differs from the record: recorded sha256 {f.get('copy_sha256')}, the file's {have}")
            continue
        try:
            back = undo_own(text, f.get("own", []))
        except (ValueError, KeyError) as e:
            problems.append(f"{name}: {e}")
            continue
        if sha(back) != f.get("sala_sha256"):
            problems.append(f"{name}: outside its own blocks the copy is not sala's text: recorded sala sha256 {f.get('sala_sha256')}, the copy minus its own blocks {sha(back)}")
    return problems


def git(sala: pathlib.Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["git", "-C", str(sala), *args], capture_output=True, text=True)


def sala_state(sala: pathlib.Path) -> tuple[str, list[str]]:
    """(sala's HEAD, the reasons --apply would refuse): a changed tracked file, a HEAD that is not on the main line."""
    head = git(sala, "rev-parse", "HEAD")
    if head.returncode:
        raise SystemExit(f"{sala}: not a git checkout: {head.stderr.strip()}")
    sha_head = head.stdout.strip()
    why = []
    dirty = git(sala, "status", "--porcelain", "--untracked-files=no").stdout.strip()
    if dirty:
        why.append(f"sala's tree has changed tracked files ({len(dirty.splitlines())})")
    on_main = any(git(sala, "merge-base", "--is-ancestor", "HEAD", ref).returncode == 0 for ref in ("main", "origin/main"))
    if not on_main:
        why.append("sala's HEAD is not on its main line (not an ancestor of main or origin/main)")
    return sha_head, why


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Compare the pinned copy of sala's composer code with sala, or re-copy it.")
    ap.add_argument("--sala", default="~/salamander", help="sala's checkout (default ~/salamander)")
    ap.add_argument("--apply", action="store_true", help="rewrite the copy and the record from sala's working tree")
    ap.add_argument("--allow-dirty", action="store_true", help="with --apply: copy from a tree that is dirty or off the main line")
    ap.add_argument("--root", default=str(ROOT), help=argparse.SUPPRESS)
    a = ap.parse_args(argv)
    root = pathlib.Path(a.root)
    sala = pathlib.Path(a.sala).expanduser()
    lock = load_lock(root)
    head, why = sala_state(sala)
    print(f"sala {sala} at {head[:12]}" + ("" if not why else "  (" + "; ".join(why) + ")"))
    if a.apply and why and not a.allow_dirty:
        print("refused: " + "; ".join(why) + " (--allow-dirty copies anyway)", file=sys.stderr)
        return 2
    differs = 0
    plan = []
    for f in lock["files"]:
        src = sala / f["sala"]
        if not src.is_file():
            print(f"{f['copy']}: MISSING in sala ({f['sala']})")
            differs += 1
            continue
        sala_text = read(src)
        try:
            want = apply_own(sala_text, f.get("own", []))
        except ValueError as e:
            print(f"{f['copy']}: DIFFERS, {e} (sala changed the place; edit the own block in the record)")
            differs += 1
            continue
        dst = root / f["copy"]
        have = read(dst) if dst.is_file() else None
        if have == want:
            print(f"{f['copy']}: matches sala ({len(sala_text.splitlines())} lines, own blocks: {', '.join(b['name'] for b in f.get('own', [])) or 'none'})")
        else:
            differs += 1
            n = sum(1 for x, y in zip((have or "").splitlines(), want.splitlines()) if x != y) + abs(len((have or "").splitlines()) - len(want.splitlines()))
            print(f"{f['copy']}: DIFFERS from sala ({n} lines), copy {sha(have) if have is not None else 'absent'}, sala-with-own-blocks {sha(want)}")
        plan.append((f, sala_text, want))
    if not a.apply:
        print("dry run: nothing written" if differs else "dry run: the copy matches sala")
        return 1 if differs else 0
    if any(not (sala / f["sala"]).is_file() for f in lock["files"]):
        print("refused: a pinned file is missing in sala", file=sys.stderr)
        return 2
    for f, sala_text, want in plan:
        (root / f["copy"]).write_bytes(want.encode("utf-8"))
        f["sala_commit"] = head
        f["sala_last_change"] = git(sala, "log", "-1", "--format=%H", "--", f["sala"]).stdout.strip()
        f["sala_sha256"] = sha(sala_text)
        f["copy_sha256"] = sha(want)
    lock["sala_commit"] = head
    (root / LOCK).write_text(json.dumps(lock, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    bad = verify(root)
    print("applied; the record and the copy " + ("agree" if not bad else "DISAGREE: " + "; ".join(bad)))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
