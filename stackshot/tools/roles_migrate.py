"""tools/roles_migrate.py — the one-time fill of the stored `role` of every agent entry of the project record (S1c of the board-roster migration).

  tools/roles_migrate.py                 DRY RUN (the default): reads the record and the page registry of this instance's config, writes nothing, prints a table (project, agent, what the old lookups answered, the role
                                         that would be stored) and then lists every project the old lookups could not settle: they disagree with each other, or find no builder at all. Those agents are left unset.
  tools/roles_migrate.py --apply         writes the roles the table shows, one agent at a time through the record's own verb (project_verbs.agent_role: locked, atomic, the record only)
  tools/roles_migrate.py --json FILE     the rows as JSON too

What it fills, per project that is not archived and whose entry lists an agents map:
  front          no fill: the side is the stored role `front` alone (project_registry.agent_is_front), and the flag the first version of this tool turned into a role is gone from every record
  builder        the background agent that BOTH old lookups name: the lead lookup (anchors.builder_of, what service/autospawn.lead_of reads: the page registry's `background:` mandates read through the hub) and the
                 builder lookup (keeper.builder_in: the record's own map, mandate wording, in the map's order). Both lookups were one question asked of two stores; where they name one agent it gets `builder`
                 (a single role is stored per agent; `lead` is set by hand with `agent-role` where a project has a lead that is not its builder)
  left unset     any other background agent, and every agent of a project whose lookups name two different agents, one lookup only, or none (listed at the end)
A role already stored is never changed or removed, and a `builder` another agent holds is never taken: running it again changes nothing ("roles to write: 0"). Nothing runs it by itself.
Exit codes: 0 done (or nothing to change) · 1 a role could not be written."""
from __future__ import annotations
import os as _os, sys as _sys
if not __package__:   # started as a script (python3 stackshot/<area>/<name>.py): the checkout must be importable
    _here = _os.path.dirname(_os.path.abspath(__file__))
    _sys.path[:] = [_os.path.dirname(_os.path.dirname(_here))] + [p for p in _sys.path if _os.path.abspath(p or ".") != _here]

import argparse
import json
from typing import Any, Callable, Mapping

from stackshot.projects import keeper as _kp
from stackshot.projects import project_registry as pr

BY = "roles-migrate"
UNSET = "(unset)"


def plan(ents: Mapping[str, Mapping[str, Any]], reg: Mapping[str, Any], lead_lookup: Callable[[str, Any], list[str]]) -> tuple[list[dict[str, str]], list[dict[str, str]]]:
    """(rows, unsettled) for the record entries `ents` read against the page registry `reg`. A row is {project, id, agent, old_lead, old_builder, stored, role}: `stored` the role the entry holds now, `role` the one the
    migration writes ("" = none). `lead_lookup(project, reg)` is the old lead lookup (anchors.builder_of: a list of one name or none). `unsettled` has one {project, id, why} per project whose back agents are left unset
    because the old lookups name two agents, one, or none. Pure: nothing is read or written here."""
    rows: list[dict[str, str]] = []
    unsettled: list[dict[str, str]] = []
    for pid, e in sorted(ents.items()):
        ag = e.get("agents")
        if not isinstance(ag, dict) or str(e.get("status") or "active") == "archived":
            continue
        label = pr.page_key(e) or pid
        got = lead_lookup(label, reg)
        old_lead = got[0] if got else ""
        old_builder = _kp.builder_in(ag)
        back = [n for n, a in ag.items() if not pr.agent_is_front(a)]
        holder = next((n for n, a in ag.items() if a.get("role") == "builder"), "")
        pick = ""
        if back:
            if old_lead and old_lead == old_builder and old_lead in back:
                pick = old_lead
            elif holder:
                pass                                                   # a builder is stored already: nothing is asked of the lookups
            else:
                why = (f"the lead lookup names {old_lead or 'nobody'} and the builder lookup names {old_builder or 'nobody'}" if (old_lead or old_builder)
                       else "no lookup finds a builder (no background mandate says build, maintain, merge or engineer)")
                if old_lead and old_lead == old_builder:
                    why = f"both lookups name {old_lead}, which is not a background agent of this entry"
                unsettled.append({"project": label, "id": pid, "why": why})
        for n, a in ag.items():
            stored = str(a.get("role") or "")
            role = ""
            if not stored and n == pick and not holder:
                role = "builder"
            rows.append({"project": label, "id": pid, "agent": n, "old_lead": "lead" if n == old_lead else "-", "old_builder": "builder" if n == old_builder else "-",
                         "stored": stored or UNSET, "role": role})
    return rows, unsettled


def table(rows: list[dict[str, str]]) -> list[str]:
    head = ("project", "agent", "old lead", "old builder", "stored now", "role to store")
    body = [(r["project"], r["agent"], r["old_lead"], r["old_builder"], r["stored"], r["role"] or UNSET) for r in rows]
    w = [max(len(str(x)) for x in col) for col in zip(head, *body)] if body else [len(h) for h in head]
    fmt = lambda t: "  ".join(str(x).ljust(w[i]) for i, x in enumerate(t)).rstrip()
    return [fmt(head), *(fmt(t) for t in body)]


def apply(rows: list[dict[str, str]], write: Callable[..., Any] | None = None) -> list[str]:
    """Write every row's role through the record's own verb; → the problems (one line each), [] when all were written."""
    from stackshot.service import front_turn
    front_turn.install_door()   # agent_role refuses the front agent a lead or builder role while the board's `back` field is set, whoever the writer is
    if write is None:
        from stackshot.projects import project_verbs as pv
        write = pv.agent_role
    bad: list[str] = []
    for r in rows:
        if not r["role"]:
            continue
        try:
            write(r["id"], r["agent"], r["role"], by=BY)
        except Exception as ex:  # noqa: BLE001
            bad.append(f"{r['project']} {r['agent']}: {ex}")
    return bad


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description="Fill the stored role of every agent entry of the project record from today's lookups: a dry run by default.")
    ap.add_argument("--apply", action="store_true", help="write the roles the table shows")
    ap.add_argument("--json", default="", metavar="FILE", help="write the rows and the unsettled projects to this file")
    a = ap.parse_args(argv)
    from stackshot.core import config as _cfg  # noqa: PLC0415
    why = _cfg.record_host_refusal("python3 ~/stackshot/stackshot/tools/roles_migrate.py", argv)
    if why:
        print(f"roles-migrate: {why}", file=_sys.stderr)
        return 1
    from stackshot.anchors import anchors as _anc
    ents, reg = pr.entries(), _anc.registry()
    rows, unsettled = plan(ents, reg, _anc.builder_of)
    print("\n".join(table(rows)))
    todo = [r for r in rows if r["role"]]
    print(f"\nroles to write: {len(todo)}   agents left unset: {sum(1 for r in rows if r['stored'] == UNSET and not r['role'])}   projects the old lookups could not settle: {len(unsettled)}")
    for u in unsettled:
        print(f"  unsettled  {u['project']} ({u['id']}): {u['why']}")
    if a.json:
        with open(a.json, "w", encoding="utf-8") as f:
            json.dump({"rows": rows, "unsettled": unsettled}, f, indent=1, ensure_ascii=False)
    if not a.apply:
        return 0
    bad = apply(rows)
    for b in bad:
        print(f"  not written  {b}")
    print(f"written: {len(todo) - len(bad)} of {len(todo)}")
    return 1 if bad else 0


if __name__ == "__main__":
    _sys.exit(main(_sys.argv[1:]))
