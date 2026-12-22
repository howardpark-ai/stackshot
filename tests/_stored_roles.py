"""The stored lead and builder roles of a fixture's projects, written to its project record: the lead and builder lookups answer from the roster, which takes both roles from the record and none from a page's mandate lines."""
import contextlib
import json
import sys
from pathlib import Path


def write(store, roles):
    """`store`: the fixture's store folder, its projects.json already written. `roles`: {page key: {agent name: "lead" | "builder"}}. Each page named gets a record entry that lists the page's agents: the named roles
    as given, and "front" for an agent the page lists outside `back_agents`. A record already there keeps its other entries, and an entry of one of these pages only gains the roles."""
    store = Path(store)
    pages = json.loads((store / "projects.json").read_text(encoding="utf-8"))["pages"]
    path = store / "project-record.json"
    doc = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {"projects": {}}
    doc.setdefault("projects", {})
    for i, (key, named) in enumerate(sorted(roles.items())):
        pid = next((p for p, e in doc["projects"].items() if e.get("page") == key), next(c for c in (f"prj_{0x7e000000 + j:08x}" for j in range(i, i + 100000)) if c not in doc["projects"]))
        entry = doc["projects"].setdefault(pid, {"page": key, "status": "active"})
        row = pages.get(key) or {}
        back = row.get("back_agents") or {}
        agents = entry.setdefault("agents", {n: {"mandate_line": m, **({} if n in back else {"role": "front"})} for n, m in {**(row.get("agents") or {}), **back}.items()})
        for name, role in named.items():
            agents.setdefault(name, {"mandate_line": ""})["role"] = role
    path.write_text(json.dumps(doc), encoding="utf-8")


def forget(store):
    """Take the entries write() and backfill() made out of the record, for a part of a scenario that reads another page file."""
    path = Path(store) / "project-record.json"
    if path.exists():
        doc = json.loads(path.read_text(encoding="utf-8"))
        doc["projects"] = {p: e for p, e in doc.get("projects", {}).items() if not p.startswith("prj_7e")}
        path.write_text(json.dumps(doc), encoding="utf-8")


def backfill(store):
    """The roles a fixture's mandate lines would be stored as: each page with a background agent whose mandate builds gets the first of them by anchors.background_ranked (the rule the live records were filled by) as its
    stored builder. Call it once stackshot can be imported (the config is set), after the pages are written."""
    store = Path(store)
    try:
        pages = json.loads((store / "projects.json").read_text(encoding="utf-8"))["pages"]
    except ValueError:                       # a fixture that writes a broken page file on purpose
        return
    root = str(Path(__file__).resolve().parent.parent)
    if root not in sys.path:
        sys.path.insert(0, root)
    from stackshot.anchors import anchors
    forget(store)                            # the entries an earlier call made are made again from the pages as they are now
    roles = {}
    for key, row in pages.items():
        if str(row.get("status") or "active") != "active":      # the roster lists no retired project, and a record entry's status would override the page's
            continue
        own = row.get("back_agents") or {}
        first = next((n for c, _o, n in anchors.background_ranked(key, pages) if c < 2 and n in own), "") if own else ""
        if first:
            roles[key] = {first: "builder"}
    write(store, roles)


@contextlib.contextmanager
def no_builder(store):
    """For the block, the record stores no builder for any project: the case of a project with none, which a page or a Context's registry edited alone no longer makes."""
    path = Path(store) / "project-record.json"
    kept = path.read_text(encoding="utf-8")
    doc = json.loads(kept)
    for entry in doc["projects"].values():
        for agent in (entry.get("agents") or {}).values():
            if agent.get("role") == "builder":
                del agent["role"]
    path.write_text(json.dumps(doc), encoding="utf-8")
    try:
        yield
    finally:
        path.write_text(kept, encoding="utf-8")
