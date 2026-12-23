"""tools/drop_front_flag.py — drop the `front` flag from every agent entry of this instance's project record, (stage S9c-2 of the board-roster work). An agent stores a role or none: a background agent with no role is legal, and its flag, when false, is just dropped.

  tools/drop_front_flag.py                DRY RUN (the default): reads the record, writes nothing; lists per project and agent whether `front` would be dropped, the totals, and every refusal.
  tools/drop_front_flag.py --apply        backs the record file up, drops `front` from every agent through the record's own save path (projects._write, under the record's flock), and reads the record back.
  tools/drop_front_flag.py --undo-dir DIR keep the undo copy in DIR (made when missing) instead of beside the record. The default copy lands beside the record, in the store's git checkout, which the publisher
                                          commits with `add -A`: the copy would be committed and published. Use --undo-dir outside the store (an undo copy beside the record is for a throwaway store only).

The record is the one of the instance's config (STACKSHOT_CONFIG, else the usual search: <store>/project-record.json), the same selection roles_migrate.py makes, so one run is one board.

Checked before anything is written; any failure refuses, exits 1, and writes nothing:
  - the record file parses as a project record (project_registry.parse);
  - an agent that stores a role stores a valid one (`front`, `lead` or `builder`); an agent with no role is a background agent, and its flag is dropped when it is false. A flag that is true with no role is listed
    as "no role stored" and refused: no role is ever invented here;
  - no agent's `front` flag disagrees with its role;
  - equivalence: for every agent, the side the record read before the drop (the rule of the time, flag_read: the stored role, else the flag) equals what agent_is_front (the role alone) answers after it.
After --apply writes, the record is read back: it parses, no agent holds `front`, every other field of every agent, project and top-level section equals the pre-image minus `front`, and the equivalence holds
again. If the read-back fails the tool says so and prints the command that puts the undo copy back; the write is one atomic replace, so the record is never half written.
A record with no `front` anywhere (or no record file) is a no-op that says so: running it again changes nothing. The agents waiting in `pending_agents` are not agent entries of a project and are left as they are.
Nothing runs it by itself. Exit codes: 0 done, a dry run, or nothing to do · 1 refused, or the equivalence check failed · 2 the read-back failed (the undo copy is named)."""
from __future__ import annotations
import os as _os, sys as _sys
if not __package__:   # started as a script (python3 stackshot/<area>/<name>.py): the checkout must be importable
    _here = _os.path.dirname(_os.path.abspath(__file__))
    _sys.path[:] = [_os.path.dirname(_os.path.dirname(_here))] + [p for p in _sys.path if _os.path.abspath(p or ".") != _here]

import argparse
import copy
import json
import shutil
import time
from pathlib import Path
from typing import Any

from stackshot.projects import project_registry as pr

FLAG = "front"


def _agents(ents: dict) -> list[tuple[str, str, dict]]:
    """(project id, agent name, agent entry) for every agent of every project entry, in the record's order."""
    return [(i, n, a) for i, e in ents.items() if isinstance(e, dict) and isinstance(e.get("agents"), dict) for n, a in e["agents"].items() if isinstance(a, dict)]


def role_problems(doc: Any) -> list[str]:
    """One line per agent the drop cannot be made for: a flag true with no role, a role the record does not know, or a flag that disagrees with the role. Reads the raw document, so every agent is listed, not the first."""
    sec = doc.get(pr.SECTION) if isinstance(doc, dict) else None
    out: list[str] = []
    for i, n, a in _agents(sec if isinstance(sec, dict) else {}):
        role = a.get("role")
        if "role" not in a:
            if a.get(FLAG) is True:
                out.append(f"{i} {n}: no role stored, and front is true (the tool never invents a role; set it first)")
        elif role not in pr.AGENT_ROLES:
            out.append(f"{i} {n}: role {role!r} is not one of {', '.join(pr.AGENT_ROLES)}")
        elif FLAG in a and a[FLAG] != (role == pr.FRONT):
            out.append(f"{i} {n}: front {a[FLAG]!r} conflicts with its role {role!r}")
    return out


def flag_read(a: Any) -> bool:
    """The side an agent entry was read to be on before the flag went: its stored role (front exactly when `front`), else, where it stores none, its flag. Kept here, apart from project_registry.agent_is_front (the role alone
    now), so the equivalence check compares the old rule on the pre-image with the new rule on the result: a flag true with no role answers True here and False there, and the drop is refused."""
    if not isinstance(a, dict):
        return False
    role = a.get("role")
    if isinstance(role, str) and role in pr.AGENT_ROLES:
        return role == pr.FRONT
    return a.get(FLAG) is True


def drop_front(ents: dict) -> dict:
    """A copy of the entries with `front` taken off every agent. Pure."""
    out = copy.deepcopy(ents)
    for _i, _n, a in _agents(out):
        a.pop(FLAG, None)
    return out


def equivalence(before: dict, after: dict) -> list[str]:
    """One line per agent whose side differs between `before` (read by the old rule, flag_read) and `after` (read by agent_is_front); [] when every agent answers the same."""
    b = {(i, n): a for i, n, a in _agents(before)}
    f = {(i, n): a for i, n, a in _agents(after)}
    bad = [f"{i} {n}: not in the record after the drop" for (i, n) in b if (i, n) not in f] + [f"{i} {n}: new after the drop" for (i, n) in f if (i, n) not in b]
    for k, a in b.items():
        if k in f:
            was, now = flag_read(a), pr.agent_is_front(f[k])
            if was != now:
                bad.append(f"{k[0]} {k[1]}: read as front {was} before the drop and agent_is_front answers {now} after")
    return bad


def _norm(doc: dict) -> dict:
    """A record document as the record's own writer would lay it down: an empty pending_agents or marks section, or an empty mark, is not stored, and the schema is always there."""
    d = copy.deepcopy(doc)
    d.setdefault("schema", 1)
    for k in ("pending_agents", "marks"):
        if k in d:
            d[k] = {i: m for i, m in d[k].items() if m} if isinstance(d[k], dict) else d[k]
            if d[k] == {}:
                del d[k]
    return d


def read_back(pre_doc: dict, path: Path) -> list[str]:
    """What is wrong with the record at `path` now, against the pre-image `pre_doc` minus `front`; [] when it is right."""
    try:
        post = json.loads(path.read_text(encoding="utf-8"))
        ents = pr.parse(post)
    except (OSError, ValueError) as ex:
        return [f"the record does not parse: {ex}"]
    bad = [f"{i} {n}: still holds front" for i, n, a in _agents(ents) if FLAG in a]
    want = copy.deepcopy(pre_doc)
    sec = want.get(pr.SECTION)
    if isinstance(sec, dict):
        want[pr.SECTION] = drop_front(sec)
    want, got = _norm(want), _norm(post)
    for k in sorted(set(want) | set(got)):
        if want.get(k) != got.get(k):
            if k == pr.SECTION:
                for i in sorted(set(want.get(k) or {}) | set(got.get(k) or {})):
                    if (want.get(k) or {}).get(i) != (got.get(k) or {}).get(i):
                        bad.append(f"project {i}: differs from the pre-image minus front")
            else:
                bad.append(f"top-level field {k!r}: differs from the pre-image")
    pre_ents = pr.parse(pre_doc)
    return bad + [f"equivalence: {x}" for x in equivalence(pre_ents, ents)]


def table(ents: dict) -> list[str]:
    head = ("project", "agent", "role", "front flag", "action")
    body = []
    for i, e in ents.items():
        for n, a in (e.get("agents") or {}).items() if isinstance(e, dict) and isinstance(e.get("agents"), dict) else ():
            has = FLAG in a
            body.append((pr.page_key(e) or i, n, str(a.get("role") or "(none)"), str(a[FLAG]).lower() if has else "-", "drop front" if has else "already without"))
    w = [max(len(str(x)) for x in col) for col in zip(head, *body)] if body else [len(h) for h in head]
    fmt = lambda t: "  ".join(str(x).ljust(w[k]) for k, x in enumerate(t)).rstrip()
    return [fmt(head), *(fmt(t) for t in body)]


def undo_path(path: Path, undo_dir: str) -> Path:
    stamp = time.strftime("%Y%m%d-%H%M%S")
    base = Path(undo_dir) if undo_dir else path.parent
    _os.makedirs(base, exist_ok=True)
    p = base / f"{path.name}.undo-drop-front-{stamp}"
    n = 1
    while p.exists():
        p = base / f"{path.name}.undo-drop-front-{stamp}-{n}"; n += 1
    return p


def check(raw: str) -> tuple[dict | None, dict, dict, list[str]]:
    """(doc, entries, entries without front, refusals) for the record text `raw`: every precondition, the equivalence check included, nothing written. `doc` is None when the text is no record."""
    try:
        doc = json.loads(raw)
    except ValueError as ex:
        return None, {}, {}, [f"the record does not parse as JSON: {ex}"]
    if not isinstance(doc, dict):
        return None, {}, {}, ["the record does not parse: it is not an object"]
    bad = role_problems(doc)
    try:
        ents = pr.parse(doc)
    except ValueError as ex:
        return doc, {}, {}, bad + [f"the record does not parse as a project record: {ex}"]
    if bad:
        return doc, ents, {}, bad
    new = drop_front(ents)
    return doc, ents, new, [f"equivalence: {x}" for x in equivalence(ents, new)]


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description="Drop the `front` flag from every agent of this instance's project record once every agent stores a role: a dry run by default.")
    ap.add_argument("--apply", action="store_true", help="back the record up, drop the flag through the record's own save path, and read it back")
    ap.add_argument("--undo-dir", default="", metavar="DIR", help="keep the undo copy in this directory (made when missing) instead of beside the record; the default copy lands beside the record, in the store's git checkout, which the publisher commits with `add -A`, so a directory outside the store is advised")
    a = ap.parse_args(argv)
    from stackshot.core import config as _cfg  # noqa: PLC0415
    why = _cfg.record_host_refusal("python3 ~/stackshot/stackshot/tools/drop_front_flag.py", argv)
    if why:
        print(f"drop-front-flag: {why}", file=_sys.stderr)
        return 1
    from stackshot.projects import projects as prj
    path = pr.record_path()
    print(f"record: {path}")
    if not path.exists():
        print("no record file: nothing to do")
        return 0
    if not a.apply:
        return _run(path, None, "")
    with prj.locked():
        return _run(path, prj, a.undo_dir)


def _run(path: Path, prj: Any, undo_dir: str) -> int:
    raw = path.read_text(encoding="utf-8")
    doc, ents, new, refusals = check(raw)
    if refusals:
        print("refused, nothing written:")
        for r in refusals:
            print(f"  {r}")
        return 1
    rows = [(i, n) for i, n, a in _agents(ents) if FLAG in a]
    total = len(_agents(ents))
    print("\n".join(table(ents)))
    pend = sum(1 for m in (doc.get("pending_agents") or {}).values() if isinstance(m, dict) for _ in m)
    print(f"\nagents: {total}   hold front (dropped): {len(rows)}   already without: {total - len(rows)}   equivalence: every agent's side is the same before and after")
    if pend:
        print(f"pending agents ({pend}) are not project agent entries and are left as they are")
    if not rows:
        print("nothing to do: no agent holds front")
        return 0
    if prj is None:
        print("dry run: nothing written; --apply drops the flag")
        return 0
    undo = undo_path(path, undo_dir)
    shutil.copy2(path, undo)
    print(f"undo copy: {undo}")
    if not undo_dir:
        print(f"note: that copy sits beside the record, in the store's git checkout, which the publisher commits with `add -A`; move it out of the store (or run again with --undo-dir outside it) once the result is read back")
    try:
        d = prj._read()
        d["extra"][pr.SECTION] = new
        prj._write(d)
    except Exception as ex:  # noqa: BLE001
        print(f"write failed ({ex}); the record is as it was (one atomic replace). undo copy: {undo}")
        return 1
    bad = read_back(doc, path)
    if bad:
        print("read-back failed:")
        for b in bad:
            print(f"  {b}")
        print(f"put the undo copy back with: cp {undo} {path}")
        return 2
    print(f"read back: the record parses, 0 agents hold front, every other field of every agent and project equals the pre-image minus front, equivalence holds for all {total} agents")
    print(f"dropped front from {len(rows)} agents")
    return 0


if __name__ == "__main__":
    _sys.exit(main(_sys.argv[1:]))
