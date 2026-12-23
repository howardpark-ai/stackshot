"""The stored lead and builder roles of a fixture's projects, written to its project record: the lead and builder lookups answer from the roster, which takes both roles from the record and none from a page's mandate lines."""
import contextlib
import json
import sys
from pathlib import Path


_SEEDED = {}             # (record path, page key) -> the agents this module last gave that entry, so a later call follows a fixture's edit and leaves what a verb wrote
_MADE = {}               # (record path, project id) -> page key, of each entry this module added to a record


def write(store, roles, rows=None):
    """`store`: the fixture's store folder, its projects.json already written. `roles`: {page key: {agent name: "lead" | "builder"}}. Each page named gets a record entry that lists the page's agents: the named roles
    as given, and "front" for an agent the page lists outside `back_agents`. A record already there keeps its other entries, and an entry of one of these pages only gains the roles.
    `rows`: the page rows to take the agents from, projects.json's by default."""
    store = Path(store)
    pages = rows if rows is not None else json.loads((store / "projects.json").read_text(encoding="utf-8"))["pages"]
    path = store / "project-record.json"
    doc = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {"projects": {}}
    doc.setdefault("projects", {})
    for i, (key, named) in enumerate(sorted(roles.items())):
        row = pages.get(key) or {}
        pid = next((p for p, e in doc["projects"].items() if e.get("page") == key), "")
        if not pid:                  # the id the board already holds for the page (its id map, else its registry row), else a made-up one
            pid = next((p for p, k in sorted((doc.get("ids") or {}).items()) if k == key), "") or str(row.get("id") or "")
            if not pid or pid in doc["projects"]:
                pid = next(c for c in (f"prj_{0x7e000000 + j:08x}" for j in range(i, i + 100000)) if c not in doc["projects"] and c not in (doc.get("ids") or {}))
            _MADE[(str(path), pid)] = key
        doc.setdefault("ids", {}).setdefault(pid, key)          # the id table names it too, so a later lookup of the page answers this id and mints no second one
        entry = doc["projects"].setdefault(pid, {"page": key, "status": "active" if str(row.get("status") or "active") == "active" else "archived"})
        back = row.get("back_agents") or {}
        listed = {n: {"mandate_line": m, **({} if n in back else {"role": "front"})} for n, m in {**(row.get("agents") or {}), **back}.items()}
        for name, surface in (row.get("surface_agents") or {}).items():      # the record alone says which agent is no sala session
            listed.get(name, {})["surface"] = surface
        for name, role in named.items():
            listed.setdefault(name, {"mandate_line": ""})["role"] = role
        if "agents" not in entry or entry["agents"] == _SEEDED.get((str(path), key)):
            entry["agents"] = listed
            _SEEDED[(str(path), key)] = json.loads(json.dumps(listed))
        else:                                   # something else wrote this entry: it is never ours to make again, so _SEEDED stays
            for name, role in named.items():
                if name not in (entry.get("former_agents") or ()):      # a retired agent a page still lists is not put back
                    entry["agents"].setdefault(name, {"mandate_line": ""})["role"] = role
    path.write_text(json.dumps(doc), encoding="utf-8")


def forget(store, keep_changed=False):
    """Take the entries write() and backfill() made out of the record, for a part of a scenario that reads another page file. keep_changed: an entry whose agents something else has
    written since stays, as a verb's write would on a live board."""
    path = Path(store) / "project-record.json"
    if path.exists():
        doc = json.loads(path.read_text(encoding="utf-8"))
        def ours(pid, e):
            key = _MADE.get((str(path), pid))
            if key is None:            # not made here. Never judged by the id: a real one is random and can start like the made-up ones
                return False
            if keep_changed and key.count("/") != 1:       # backfill() never makes a sub-page's entry, so it never takes one away
                return False
            return not keep_changed or (set(e) <= {"page", "status", "agents"} and e.get("agents") == _SEEDED.get((str(path), key)))     # any other field is a verb's or the fixture's
        doc["projects"] = {p: e for p, e in doc.get("projects", {}).items() if not ours(p, e)}
        path.write_text(json.dumps(doc), encoding="utf-8")


def backfill(store, brain=None, recorded_only=False):
    """The record a fixture's pages would be stored as: each project page that lists agents gets a record entry listing them, and each page with a background agent whose mandate builds gets the first of them by
    anchors.background_ranked (the rule the live records were filled by) as its stored builder. Call it once stackshot can be imported (the config is set), after the pages are written. The agents are read from
    projects.json's rows and, for a row that holds none (the publisher builds rows with no agents), from the front matter of the page under `brain`: that folder, by default `brain` beside `store`.
    `recorded_only`: only the pages the record already has an entry for, so a page the fixture left unadopted stays unadopted."""
    store = Path(store)
    try:
        pages = json.loads((store / "projects.json").read_text(encoding="utf-8"))["pages"]
    except (ValueError, OSError):            # a fixture that writes a broken page file on purpose, or none yet
        return
    root = str(Path(__file__).resolve().parent.parent)
    if root not in sys.path:
        sys.path.insert(0, root)
    record = store / "project-record.json"
    before = record.read_bytes() if record.exists() else None
    forget(store, keep_changed=True)         # the entries an earlier call made are made again from the pages as they are now
    brain = Path(brain) if brain is not None else store.parent / "brain"
    if brain.is_dir():
        for key in list(pages):
            file = brain / f"{key}.md"
            if file.is_file() and not (pages[key].get("agents") or pages[key].get("back_agents")):
                from stackshot.projects import pages as page_files       # imported only here: the import reads the config, which a fixture still writing its files has not set yet
                flat, back = page_files.split_agents(page_files.frontmatter(str(file)).get("agents"))
                if flat:
                    pages[key] = {**pages[key], "agents": dict(flat), "back_agents": {n: flat[n] for n in back}}
    roles = {}
    for key, row in pages.items():
        own = row.get("back_agents") or {}
        active = str(row.get("status") or "active") == "active"
        first = ""
        if own and active:                  # imported only here: the import reads the config, which a fixture of plain front agents has not set yet
            from stackshot.anchors import anchors
            first = next((n for c, _o, n in anchors.background_ranked(key, pages) if c < 2 and n in own), "")
        if first:
            roles[key] = {first: "builder"}
        elif (row.get("agents") or own) and key.count("/") == 1:      # agents come from the record alone: every project whose fixture row lists some gets its entry
            roles[key] = {}
    if recorded_only:
        path = store / "project-record.json"
        have = {e.get("page") for e in json.loads(path.read_text(encoding="utf-8")).get("projects", {}).values()} if path.exists() else set()
        roles = {k: v for k, v in roles.items() if k in have}
    write(store, roles, rows=pages)
    if before is not None and json.loads(before) == json.loads(record.read_bytes()):
        record.write_bytes(before)      # nothing moved: the file stays byte for byte as a verb left it


def follow(pages_module, store, brain):
    """Wrap pages_module.cmd_registry so that each later run of it also records the brain pages' agents (backfill) and publishes again from that record. Call once, after the config is set."""
    real = pages_module.cmd_registry
    if getattr(real, "_records", False):
        return

    def cmd_registry(*a, **kw):
        real(*a, **kw)
        backfill(store, brain)
        return real(*a, **kw)          # again: the rows' agents and marks are worked out from the record

    cmd_registry._records = True
    pages_module.cmd_registry = cmd_registry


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
