"""project_verbs.py — the verbs that write a project's identity: the record first, then the page mirror.

A project is defined by its entry in the project record (project_registry.py). Every write to what a project is goes through one of these verbs, so that the
record is always the one that is right and the page is a copy stackshot writes from it:

    create       a new project: name, scope, and optionally a page (made from the template only when asked to)
    adopt        a project from a page that never had one: the page is read once, the entry is written from it (`how: adopted`, with the page revision read), and from then on the page is only a pointer
    rename       the project's name: the id stays, the old name goes to `former_names`, the pending agents under the old name are dropped
    move_page    the project's page moves to another key (rename_page.py does the page half): the old key goes to `former_keys`
    set_page     points an existing project's entry at a page key (the entry's `page` and its id row only; no page is made or moved, no line written); another page already there needs `replace`, and the old key goes to `former_keys`
    archive      status archived, with who, when and how; reopen puts it back to active
    agent_move   an agent's entry from a project of one board to a project of another (the target first, then the source's retire; the target board's own tool writes its record)
    agent_add / agent_mandate / agent_background / agent_retire / agent_rename   the project's agents map, with its mandate lines (agent_mandate changes the line of an agent already listed;
                 agent_background turns a listed front agent into a background one, mark and status kept). The keeper is a mark
                 on one agent of the map (keeper.py): agent_add marks a project's first agent, agent_retire moves the mark of the agent that leaves (to the builder, else the -main agent, else nobody, said in
                 the answer), agent_rename makes it follow the new name, and the board's own fields (front, audit_agent, builder) that name the agent
    keeper       moves the mark to another listed agent: a dry run unless asked to apply, and the apply keeps an undo file (project_restore.py's, taken back with `restore --undo`)
    page_keeper  sets the own mark of sub-pages (`page_keepers` on the entry of the project above each page), or clears them so they follow the keeper above: the same dry run, undo file and record-only write as `keeper`
    restore      the record, or one project of it, put back from a past revision of the store's history in its repository (project_restore.py): a dry run unless asked to apply, with an undo file

Each verb is one atomic change of the record under the record's own lock (projects.locked: the same flock every writer of the file takes), then a write of the page mirror if
the project has a page in this instance's page store. The mirror is three lines of the page's frontmatter and nothing else: `display-name:` (the project's name), `agents:` (the
map, front agents first and a `background:` sub-map) and `status:`. It is computed from the record as it is when it is written, never from what an earlier step meant to write, so two
verbs at once leave the same page whichever writes last; a page edit by anyone else to one of the three lines is overwritten by the next mirror write. If the mirror cannot be
written the verb says so in its answer (`mirror.state` = "failed") and the record is already right: nothing is rolled back, and `mirror()` writes it again.

The copy is retired per page and everywhere: a page in a brain marked `shared` ([[brains]] shared = true, brains.shared_refusal) is never written, and `[pages] copy_project_lines = false` stops it on every brain; the
verb's answer then says `mirror.state` = "retired" with the reason, and the page store is not called. The switch retires the copied lines only: a page asked for with `make_page` is still made from the template on a brain not marked shared (`mirror.state` = "written", the template's own `display-name:` and `status:` lines, no `agents:` block), while a shared brain is never written, a new page included. The record is what readers use: `projects.fields` (python3 -m stackshot projects fields) reads it first and the page's lines
for a project the record does not hold yet.

A project with no entry yet (the migration has not run, or not reached it) gets its entry from the page lines the registry derives, with the migration's own function (`derive_entry`), at its
first verb; the project's pending agents (agents the form registered before this) are folded into the entry in the same write. A project with no page has no mirror and no page store call at all.

Every verb takes `dry=True`: the answer is what would be written (the new entry, the page text it would put as a diff summary), and nothing is written to the record or the page.
`restore` is the one verb that is a dry run unless `apply=True`, and the one that writes no page mirror: it puts the record back as it was saved, and `mirror` writes the page lines from it after.

Stdlib plus the repo's modules (config, projects, project_registry, pages, page_debt); no network, no gbrain call except through the page store the caller passes."""
from __future__ import annotations

import contextlib
import copy
import datetime as dt
import fcntl
import json
import os
import re
import shlex
import secrets
import subprocess
import sys
from pathlib import Path
from typing import Any, Callable

from stackshot import paths as _paths
from stackshot.core import board_fields as _bf
from stackshot.core import boards as _boards
from stackshot.core import config as _cfg
from stackshot.projects import keeper as _kp
from stackshot.projects import pages as _pg
from stackshot.projects import project_registry as pr
from stackshot.projects import projects as prj
from stackshot.registry import agents as _ra

NAME_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}")
MIRROR_TRIES = 3


class VerbError(Exception):
    """A verb that cannot go on: nothing was written. `status` is the HTTP-shaped code a caller (the server) answers with."""

    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status
        self.message = message


def now_iso() -> str:
    return dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _hub_page(row: Any) -> str:
    """The page a registry row's `hub:` line names ("" when it has none): a page with a hub line is a sub-page of that page."""
    return _norm_key(row.get("hub")) if isinstance(row, dict) and str(row.get("hub") or "").strip() else ""


def _norm_key(x: Any) -> str:
    return pr._norm_key(x)


# ----------------------------------------------------------------------------- the entry of a project that has none yet
def derive_entry(pid: str, key: str, row: dict, reg: dict, mark: dict | None, now: str, by: str = "migration", how: str = "migrated", former=()) -> dict:
    """The entry the registry's values for the page `key` come to: the page's title and type, the name (the page's own `display-name:` when it has one), the scope the registry derives
    (a mark set on purpose first), status `archived` when the page's status is a retired word, the agents in the order the page lists them (a `background:` agent is not front), the hub, the page key,
    `former_keys`, and `made` (and `retired` for an archived one). Reading the entry gives what reading the page gave. `agents` is left out when the page lists none (a map that was never there)."""
    mark = mark or {}
    scope = str(mark.get("scope") or "")
    if scope not in prj.scopes():
        scope = prj.derive_scope(key, row, reg)
    archived = prj.page_status(row) in prj.retired_statuses()
    ent: dict = {"title": str(row.get("title") or key), "type": str(row.get("type") or "project").strip(), "scope": scope, "status": "archived" if archived else "active", "page": key,
                 "hub": str(row.get("hub") or ""), "former_keys": list(former), "former_names": [], "made": {"at": now, "by": by, "how": how}}
    if row.get("agents"):
        ent["agents"] = seed_agents(row)
    nl = _kp.name_line(row)                             # the page's own name line (the mark names an agent, never the project)
    if nl:
        ent["name"] = nl
    if archived:
        ent["retired"] = {"at": now, "by": by, "how": how}
    return ent


def seed_agents(row: dict | None) -> dict:
    """A page registry row's agents as an entry's map: {name: {front, mandate_line}} in the page's order, a `background:` agent not front. {} for a row that lists none."""
    if not isinstance(row, dict) or not row.get("agents"):
        return {}
    back = set(row.get("back_agents") or {})
    return {str(n): {**({"role": pr.FRONT} if str(n) not in back else {}), "mandate_line": str(m)} for n, m in row["agents"].items()}


def fold_pending(ent: dict, pend: dict) -> list[str]:
    """Put the project's pending agents (`pend`: name → {front, mandate_line, by, at}) into the entry's agents after the ones it lists; a name the entry has already stays as it is. → the names added."""
    added = []
    for n, a in sorted(pend.items(), key=lambda kv: (str(kv[1].get("at") or ""), kv[0])):
        ag = ent.setdefault("agents", {})
        if any(x.casefold() == n.casefold() for x in ag):
            continue
        ag[n] = {**({"role": pr.FRONT} if a.get("front") else {}), "mandate_line": str(a.get("mandate_line") or ""),
                 **({"by": str(a["by"])} if a.get("by") else {}), **({"at": str(a["at"])} if a.get("at") else {})}
        added.append(n)
    return added


# ----------------------------------------------------------------------------- the transaction
class Ctx:
    """What a verb sees inside the lock: the record file's tables (`d`, as projects._read gives them), the entries (`ents`, a copy it may change), and the pages-only registry."""

    def __init__(self, d: dict, ents: dict, now: str, by: str, pages: dict | None = None):
        self.d, self.ents, self.now, self.by = d, ents, now, by
        self.pages = pages or {}                    # page key → its text as read BEFORE the lock was taken (None: the read failed); a verb never reads the page store inside the lock
        self.warn = ""
        self._raw: dict | None = None

    @property
    def raw(self) -> dict:
        if self._raw is None:
            self._raw = prj.registry_raw()
        return self._raw

    def key_ids(self) -> dict:
        out: dict = {}
        for i, k in sorted(self.d["ids"].items()):
            out.setdefault(k, i)
        return out

    def pid_of(self, x: Any) -> str:
        """The id of the project `x` names: an id, a page key (a current one, a bare slug through [registries.projects] match, a former key) or a former name. "" when it names none."""
        x = str(x or "").strip()
        if not x:
            return ""
        if prj.is_id(x):
            if x in self.ents:
                return x
            if x in self.d["ids"]:
                self.not_sub(self.d["ids"][x])         # a sub-page has an id in the table, but is no project
                return x
            return ""
        k = _norm_key(x)
        pats = (_cfg.CFG.get("registries", {}).get("projects", {}) or {}).get("match") or ["{value}"]
        cands = list(dict.fromkeys([k] + [p.format(value=k) for p in pats]))
        cur, old, ids = pr.by_page(self.ents), pr.by_former_key(self.ents), self.key_ids()
        for c in cands:
            if c in cur:
                return cur[c]
        for c in cands:
            if c in ids and ids[c] not in self.ents and not self.owner(c):
                return ids[c]                      # a project with no entry yet is known by the id table (a sub-page has an id there, but is no project)
        for c in cands:
            if c in old:
                return old[c]
        for pid, e in sorted(self.ents.items()):
            if x and str(e.get("name") or "").casefold() == x.casefold():
                return pid
        for pid, e in sorted(self.ents.items()):
            if k and k in (e.get("former_names") or []):
                return pid
        for c in cands:                            # a sub-page is no project: it names the top-level project that owns it
            up = self.owner(c)
            if up:
                return cur.get(up) or old.get(up) or ids.get(up) or ""
        return ""

    def owner(self, key: str) -> str:
        """The top-level page that owns the sub-page `key` (the nearest page above it, or the page its `hub:` line names, and so on up to a page that has none); "" for a key that is no sub-page."""
        pages = {**pr.by_page(self.ents), **pr.by_former_key(self.ents), **self.raw}
        up, seen = "", {key}
        while True:
            nxt = pr.top_page(up or key, pages, lambda x: _hub_page(self.raw.get(x)))
            if not nxt or nxt in seen:
                return up
            up = nxt; seen.add(nxt)

    def refuse_sub_key(self, project: Any) -> None:
        """VerbError 400 when `project` is a page key of a sub-page: a verb that acts on the whole project (archive, reopen, move-page) is not done through a sub-page's key."""
        x = str(project or "").strip()
        if x and not prj.is_id(x):
            self.not_sub(_norm_key(x))

    def not_sub(self, key: str) -> None:
        """VerbError 400 when `key` is a sub-page: it names the top-level page to use instead."""
        up = self.owner(key) if key else ""
        if up:
            raise VerbError(400, f"{key} is a sub-page of {up}: a sub-page is never a project; name {up}, the project's own page")

    def fresh_row(self, key: str, row: dict) -> dict:
        """The registry row of page `key` with its agents, status and name line taken from the page text `pages` holds (read before the lock, see `preread`): the registry follows the pages
        checkout minutes late, and an entry made from a stale row would have the mirror delete an agent a session has just listed on the page. Never reads the page store: this runs inside the
        record's lock. The row as it is when the page was not pre-read; when the read failed too, `warn` says so."""
        if key not in self.pages:
            return row
        content = self.pages[key]
        if content is None:
            self.warn = f"the page {key} could not be read before the record was written, so the entry was made from the registry's copy of its lines (minutes behind); the mirror will not write over an agent line the record lacks"
            return row
        fm = _pg.frontmatter_text(content)
        row = dict(row)
        agents, back = _pg.split_agents(fm.get("agents"))
        row.pop("agents", None); row.pop("back_agents", None)
        if agents:
            row["agents"] = agents
        if back:
            row["back_agents"] = back
        row["status"] = fm.get("status") or ""
        if str(fm.get("display-name") or "").strip():
            row["name_line"] = str(fm["display-name"]).strip()
        return row

    def entry(self, pid: str) -> dict:
        """The entry of project `pid`, made from the project's page as the page store has it now (its agents, status and name line; the registry's row for the rest) when it has none, and its pending agents
        folded in. VerbError when there is nothing to make it from, and 400 for a sub-page (it has an id in the table, but is no project)."""
        if pid in self.ents:
            return self.ents[pid]
        key = self.d["ids"].get(pid, "")
        row = self.raw.get(key) if key else None
        if not isinstance(row, dict):
            raise VerbError(404, f"{pid} is no project the record or the registry knows: nothing was changed")
        self.not_sub(key)
        row = self.fresh_row(key, row)
        ent = derive_entry(pid, key, row, self.raw, self.d["marks"].get(pid), self.now, by=self.by or "stackshot", how="migrated")
        if ent["status"] != "archived":
            fold_pending(ent, self.d["pending_agents"].get(pid) or {})
        self.d["pending_agents"].pop(pid, None)
        self.ents[pid] = ent
        return ent

    def agents(self, pid: str) -> dict:
        """The project's agents as the readers see them now: the entry's own map, else the page's lines (an entry that has no `agents` field)."""
        e = self.entry(pid)
        if "agents" in e:
            return e["agents"]
        key = pr.page_key(e)
        return seed_agents(self.raw.get(key) if key else None)


def _entryless_key(ctx: Ctx, project: Any) -> str:
    """The page key `project`'s entry would be made from, "" when it has an entry already (or none can be made)."""
    pid = ctx.pid_of(project)
    return "" if not pid or pid in ctx.ents else ctx.d["ids"].get(pid, "")


def preread(project: Any, io: Any = None) -> dict:
    """The page text a verb on `project` needs if the project has no entry yet, read here, BEFORE the record's lock (and any lock of the caller's) is taken: {page key: text}, or {key: None} when the
    read failed, or {} when the project has an entry or none can be made. The record's lock is held only for the look at the id table, never across the page store (a gbrain read can take a minute or
    two; every record writer and every client call waits on that lock). A caller that holds a lock of its own around a verb calls this first and passes the result as `pages`."""
    try:
        key = txn(lambda c: _entryless_key(c, project), dry=True)[0]
    except (VerbError, ValueError):
        return {}
    if not key:
        return {}
    try:
        if io is None:
            from stackshot.router import page_debt as _pd
            io = _pd.page_io()
        content, rev = io.get(key)
        return {key: content if (content is not None and rev) else None}
    except Exception:  # noqa: BLE001 — told in the answer's `warning`, the registry's row is the fallback
        return {key: None}


def _state(ctx: Ctx) -> str:
    return json.dumps([ctx.d["ids"], ctx.d["pending_agents"], ctx.d["marks"], ctx.ents, ctx.d["extra"].get(_bf.SECTION)], sort_keys=False, default=str)


def txn(fn: Callable[[Ctx], Any], by: str = "", now: str | None = None, dry: bool = False, pages: dict | None = None, undo: dict | None = None) -> tuple[Any, dict, bool]:
    """Run `fn(ctx)` on the record under its lock and write the result in one atomic write → (fn's answer, the entries now, whether anything changed). A dry run runs `fn` and writes nothing.
    ValueError (a damaged record) and VerbError leave the file as it was. `pages` = the page texts the verb read before this call (`preread`): nothing inside the lock reads the page store.
    `undo` = {"pid": the project's id, "run_dir": a folder or None}: when the record is written, project_restore's undo file for the project's entry is written first (the record file as it was, kept whole) and
    completed after the write; `undo["file"]` then names it (`restore --undo FILE --apply` takes the change back)."""
    with prj.locked():
        d = prj._read()
        cur = pr.parse({pr.SECTION: d["extra"].get(pr.SECTION, {}), pr.VERSION: d["extra"].get(pr.VERSION, pr.SCHEMA)})
        ctx = Ctx(d, copy.deepcopy(cur), now or now_iso(), by, pages)
        before = _state(ctx)
        out = fn(ctx)
        if ctx.warn and isinstance(out, dict):
            out = {**out, "warning": ctx.warn}
        pr.parse({pr.SECTION: ctx.ents})
        changed = _state(ctx) != before
        if changed and not dry:
            if ctx.ents:
                d["extra"][pr.SECTION] = ctx.ents; d["extra"][pr.VERSION] = pr.SCHEMA
            else:
                d["extra"].pop(pr.SECTION, None); d["extra"].pop(pr.VERSION, None)
            kept = None
            if undo is not None:
                from stackshot.projects import project_restore as _rs
                kept = _rs.keep_undo(d, cur, undo["pid"], by=by, now=ctx.now, run_dir=undo.get("run_dir"), mode=undo.get("mode", "project"))
                undo["file"] = str(kept.file)
            prj._write(d)
            if kept is not None:
                kept.finish()
        return out, ctx.ents, changed


# ----------------------------------------------------------------------------- the page mirror
def _read_strict(io: Any, key: str) -> tuple[str | None, str | None]:
    """The page store's read for a verb that must tell a page that is not there from a read that did not work: its `get_strict` (an OSError carries the real error), else its `get`
    (a store without one, such as a test's stand-in). (None, None) means the page is not there; a read that failed raises OSError, and is never told as "no page"."""
    return getattr(io, "get_strict", io.get)(key)


def _fm_end(lines: list[str]) -> int | None:
    if not lines or lines[0].strip() != "---":
        return None
    return next((i for i in range(1, len(lines)) if lines[i].strip() == "---"), None)


def _set_scalar(lines: list[str], key: str, value: str) -> str:
    """Set the frontmatter line `key: value` in place (the line is replaced; a page with none gets it just before the closing `---`). → "" or why not (a key twice, a value that goes on below)."""
    end = _fm_end(lines)
    if end is None:
        return "the page has no closed frontmatter"
    hits = [i for i in range(1, end) if re.match(rf"^{re.escape(key)}:(\s|$)", lines[i])]
    if len(hits) > 1:
        return f"the page has more than one {key}: line"
    text = f"{key}: {prj._yaml_scalar(value)}"
    if hits:
        j = hits[0] + 1
        if j < end and lines[j][:1] in (" ", "\t") and lines[j].strip():
            return f"the page's {key}: line continues on the lines below it"
        lines[hits[0]] = text
    else:
        lines.insert(end, text)
    return ""


def _agents_lines(agents: dict) -> list[str]:
    out = ["agents:"]
    front = [(n, a) for n, a in agents.items() if pr.agent_is_front(a)]
    back = [(n, a) for n, a in agents.items() if not pr.agent_is_front(a)]
    out += [f"  {n}: {prj._yaml_scalar(a.get('mandate_line', ''))}" for n, a in front]
    if back:
        out += ["  background:"] + [f"    {n}: {prj._yaml_scalar(a.get('mandate_line', ''))}" for n, a in back]
    return out


def _norm_m(s: Any) -> str:
    return " ".join(str(s).split())


def _page_agents(fm: dict) -> tuple[list, list]:
    flat, back = _pg.split_agents(fm.get("agents"))
    return [(n, _norm_m(m)) for n, m in flat.items() if n not in back], [(n, _norm_m(flat[n])) for n in back]


def _want_agents(agents: dict) -> tuple[list, list]:
    return ([(n, _norm_m(a.get("mandate_line", ""))) for n, a in agents.items() if pr.agent_is_front(a)],
            [(n, _norm_m(a.get("mandate_line", ""))) for n, a in agents.items() if not pr.agent_is_front(a)])


def mirror_text(content: str, e: dict, retired: set | None = None) -> tuple[str | None, str]:
    """The page's text with its three mirrored lines set from the entry `e` → (new_text, "") or (None, why). A line that already reads as the entry says is left byte for byte as it is; only
    `display-name:` (when the entry has a name), `status:` and the `agents:` block (when the entry has an `agents` field) are ever touched, and the edited page must read back with exactly
    those values and every other field as it was, else nothing is returned."""
    retired = prj.retired_statuses() if retired is None else retired
    lines = str(content).split("\n")
    if _fm_end(lines) is None:
        return None, "the page has no closed frontmatter"
    fm0 = _pg.frontmatter_text(content)
    want: dict = {}
    if e.get("name") and str(fm0.get("display-name") or "").strip() != e["name"]:
        want["display-name"] = e["name"]
    word = pr._status_word(fm0.get("status", ""), e.get("status") or "active", retired)
    if word and word.lower() != str(fm0.get("status") or "").strip().lower():
        want["status"] = word
    for k, v in want.items():
        why = _set_scalar(lines, k, v)
        if why:
            return None, why
    if "agents" in e and _page_agents(fm0) != _want_agents(e["agents"]):
        end = _fm_end(lines)
        heads = [i for i in range(1, end) if re.match(r"^agents:(\s|$)", lines[i])]
        if len(heads) > 1:
            return None, "the page has more than one agents: key"
        block = _agents_lines(e["agents"])
        if heads:
            a = heads[0]; b = a + 1
            while b < end and (not lines[b].strip() or lines[b][:1] in (" ", "\t")):
                b += 1
            while b > a + 1 and not lines[b - 1].strip():
                b -= 1                                      # blank lines after the block are not the block's
            lines[a:b] = block
        else:
            at = end
            while at > 1 and not lines[at - 1].strip():
                at -= 1
            lines[at:at] = block
    out = "\n".join(lines)
    if out == content:
        return content, ""
    fm1 = _pg.frontmatter_text(out)
    bad = []
    if e.get("name") and str(fm1.get("display-name") or "").strip() != e["name"]:
        bad.append("display-name")
    if "status" in want and str(fm1.get("status") or "").strip() != want["status"]:
        bad.append("status")
    if "agents" in e and _page_agents(fm1) != _want_agents(e["agents"]):
        bad.append("agents")
    if bad:
        return None, f"the edited page does not read back with the record's {', '.join(bad)}: edit the page by hand"
    mirrored = {"display-name", "status", "agents"}
    if {k: v for k, v in fm0.items() if k not in mirrored} != {k: v for k, v in fm1.items() if k not in mirrored}:
        return None, "the edited page's other fields would change: edit the page by hand"
    return out, ""


_NAME_EDGE = r"(?<![\w-])%s(?![\w-])"
_ENTRY = re.compile(r"""^(\s+)(['"]?)([^\s:'"][^:'"]*?)\2:(?:\s|$)""")


def rename_lines(content: str, old: str, new: str, known: set) -> tuple[str | None, str]:
    """The page text with ONLY the renamed agent's lines of its `agents:` block moved from `old` to `new` → (text, "") or (None, why): the entry's key (pages.rename_agent, the existing one-key edit), and
    `old` as a whole word (never inside a longer name: `work-x-eng` is not in `work-x-engineer`) in the mandate text of the agents the record does not list (`known`, the record's agent names casefolded,
    with `old` and `new`): their line is held by the page alone. The record's agents are not touched here (their lines are the record's, and their mandate text keeps the old name as history), and nothing
    outside the agents block is: no other frontmatter field, no body, no timeline. A page that lists neither is returned as it is. The edited page must read back as the same map with just those changes."""
    lines = str(content).split("\n")
    end = _fm_end(lines)
    if end is None:
        return None, "the page has no closed frontmatter"
    heads = [i for i in range(1, end) if re.match(r"^agents:(\s|$)", lines[i])]
    if not heads:
        return content, ""
    fm0 = _pg.frontmatter_text(content)
    flat0, back0 = _pg.split_agents(fm0.get("agents"))
    out = content
    if old in flat0:
        out, why = _pg.rename_agent(content, old, new)
        if out is None:
            return None, why
    lines = out.split("\n")
    a = heads[0]; b = a + 1
    while b < end and (not lines[b].strip() or lines[b][:1] in (" ", "\t")):
        b += 1
    word = re.compile(_NAME_EDGE % re.escape(old))
    skip = {x.casefold() for x in known} | {old.casefold(), new.casefold()}
    owner = None; owner_ind = -1; header = False; held = False
    if "{" not in lines[a]:
        for i in range(a + 1, b):
            m = _ENTRY.match(lines[i])
            ind = len(m.group(1).replace("\t", "    ")) if m else 0
            if m and (owner is None or header or ind <= owner_ind):
                owner, owner_ind = m.group(3), ind
                header = owner == "background" and not lines[i][m.end():].strip()
                held = not header and owner.casefold() not in skip
                if held:
                    lines[i] = lines[i][:m.end()] + word.sub(new, lines[i][m.end():])
            elif held and lines[i].strip():
                lines[i] = word.sub(new, lines[i])
    res = "\n".join(lines)
    if res == content:
        return content, ""
    fm1 = _pg.frontmatter_text(res)
    flat1, back1 = _pg.split_agents(fm1.get("agents"))
    want = [(new if k == old else k, _norm_m(word.sub(new, str(v))) if k.casefold() not in skip else _norm_m(v)) for k, v in flat0.items()]
    if [(k, _norm_m(v)) for k, v in flat1.items()] != want or list(back1) != [new if k == old else k for k in back0]:
        return None, "the edited page does not read back as the same agents map with the renamed agent's lines changed: edit the page by hand"
    if {k: v for k, v in fm0.items() if k != "agents"} != {k: v for k, v in fm1.items() if k != "agents"}:
        return None, "the edited page's other fields would change: edit the page by hand"
    return res, ""


def rename_sub_agent(content: str, old: str, new: str) -> tuple[str | None, str]:
    """A sub-page's text with its `agent:` frontmatter line moved from `old` to `new`, when the line names exactly `old` (the whole value, case aside) → (text, "") or (None, why). A page with no such line,
    or one that names another agent, is returned as it is. Only that line changes: the edited page must read back with every other field as it was."""
    lines = str(content).split("\n")
    end = _fm_end(lines)
    if end is None:
        return content, ""
    fm0 = _pg.frontmatter_text(content)
    v = fm0.get("agent")
    if not isinstance(v, str) or v.strip().strip("'\"").casefold() != old.casefold():
        return content, ""
    why = _set_scalar(lines, "agent", new)
    if why:
        return None, why
    out = "\n".join(lines)
    fm1 = _pg.frontmatter_text(out)
    if str(fm1.get("agent") or "").strip() != new or {k: x for k, x in fm0.items() if k != "agent"} != {k: x for k, x in fm1.items() if k != "agent"}:
        return None, "the edited page's other fields would change: edit the page by hand"
    return out, ""


def _rename_sub_pages(io: Any, subs: Any, old: str, new: str, dry: bool) -> tuple[list, list]:
    """The sub-pages `subs` whose `agent:` line names `old`, moved to `new` through the page store's revision-checked put → ([keys written, or that would be], [why not, one line each]). Never raises."""
    done: list = []; bad: list = []
    for k in subs:
        try:
            text, rev = _read_strict(io, k)
            if text is None or not rev:
                continue
            new_text, why = rename_sub_agent(text, old, new)
            if new_text is None:
                bad.append(f"{k}: {why}"); continue
            if new_text == text:
                continue
            if dry:
                done.append(k); continue
            from stackshot.router import page_debt as _pd
            st, msg = _pd.put_state(io.put(k, new_text, rev))
            seen, _r = io.get(k)
            if seen is not None and rename_sub_agent(seen, old, new)[0] == seen and seen != text:
                done.append(k)
            else:
                bad.append(f"{k}: the page store {'refused' if st == 'refused' else 'did not show'} the write ({str(msg)[:80]})")
        except Exception as ex:  # noqa: BLE001
            bad.append(f"{k}: {type(ex).__name__}: {str(ex)[:80]}")
    return done, bad


def mirror_drift(content: str, e: dict, retired: set | None = None) -> list[str]:
    """Which of the three mirrored lines of the page text `content` do not read as the entry `e` says: a subset of ["display-name", "status", "agents"], in that order ([] = the page mirrors the record).
    The same comparisons `mirror_text` makes before it writes, so a page this lists is one the next mirror write changes. Never raises."""
    try:
        retired = prj.retired_statuses() if retired is None else retired
        fm = _pg.frontmatter_text(content)
        out = []
        if e.get("name") and str(fm.get("display-name") or "").strip() != e["name"]:
            out.append("display-name")
        word = pr._status_word(fm.get("status", ""), e.get("status") or "active", retired)
        if word and word.lower() != str(fm.get("status") or "").strip().lower():
            out.append("status")
        if "agents" in e and _page_agents(fm) != _want_agents(e["agents"]):
            out.append("agents")
        return out
    except Exception:  # noqa: BLE001
        return []


def _entry_now(pid: str) -> dict | None:
    e = pr.entries().get(pid)
    return copy.deepcopy(e) if isinstance(e, dict) else None


def _expire_former(pid: str, content: str) -> None:
    """A mirror has just left `content` as the page (written, or already so): the names in the entry's `former_agents` that the page no longer lists are dropped from the entry, since the guard
    needs them only until the page is rewritten. Never raises."""
    try:
        names = {n.casefold() for n in _pg.split_agents(_pg.frontmatter_text(content).get("agents"))[0]}
        gone = [x for x in (_entry_now(pid) or {}).get("former_agents") or [] if x.casefold() not in names]
        if not gone:
            return

        def work(ctx: Ctx) -> None:
            en = ctx.ents.get(pid)
            if en and en.get("former_agents"):
                keep = [x for x in en["former_agents"] if x not in gone]
                if keep:
                    en["former_agents"] = keep
                else:
                    en.pop("former_agents", None)
        txn(work)
    except Exception:  # noqa: BLE001
        pass


def shared_off(key: str) -> str:
    """"" when the page `key` is in a brain stackshot may write; else the line that says the brain is marked `shared`: nothing at all is written to it, a new page included."""
    from stackshot.projects import brains as _brains
    why = _brains.shared_refusal(key)
    return f"the page was not written: {why}" if why else ""


def switch_off() -> str:
    """"" when `[pages] copy_project_lines` is on; else the line that says the copy of the record onto pages is retired on every brain. The switch stops the copied lines only: a
    new project's page is still made (mirror, `make_page`) on a brain that is not marked shared."""
    if not _cfg.copy_project_lines():
        return "the page was not written: the copy of the record onto pages is retired ([pages] copy_project_lines = false); the record holds the project's name, status and agents"
    return ""


def copy_off(key: str) -> str:
    """"" when the copy of the record onto the page `key` is written; else why it is retired: a brain marked `shared` never gets it, and `[pages] copy_project_lines = false`
    retires it on every brain. The record is the one place the fields live then, and `projects.fields` is how a script reads them."""
    return shared_off(key) or switch_off()


def _mirror_page(pid: str, io: Any = None, *, entry: dict | None = None, make_page: bool = False, dry: bool = False, tries: int = MIRROR_TRIES, now: float | None = None, exclusive: bool = False,
           drop: tuple = (), rename: tuple = ()) -> dict:
    """Write the project's page mirror from its entry → {"state", "key", "note"}. States: "none" (the project has no page in this instance's page store: a project with no page, or a pointer
    that is a link elsewhere), "unchanged" (the page reads as the record says), "written", "would-write" (a dry run), "no-page" (the pointer names a page the store does not have, and `make_page` was
    not asked), "failed" (the page could not be edited or written; `note` says why), "exists" (`exclusive` only: the page store says the page the verb meant to make is there already; nothing was written to it), "retired" (shared_off or switch_off says why: the page is in a brain marked `shared`, or `[pages] copy_project_lines = false`; `note` names the reason; a shared brain's page store is never called, and with the switch off the store is called only for `make_page`, to read the page and make it when it is not there: a page made that way is "written" with the template's lines only, an existing page is "retired" and untouched). Never raises. The entry is the one given on the first try; on every later try, and for a write (not a dry run) in the verbs' own answers, it is read from the record again, so the last writer of either leaves the page the record describes.
    A page that lists an agent the record lacks gets its `agents:` block left as it is ("failed", the names in `note`; the name and status lines are still written): the page was edited since the record
    last said, and the write would delete that line for good. `drop` = the names the verb has just taken off the record on purpose (a retire, a rename), which the page may still list; the entry's
    `former_agents` keeps them until a mirror has left the page without them.
    `rename` = (old, new, sub-page keys), from agent-rename: a page that lists agents the record lacks is not failed. Its `agents:` block is left as it is (as above) except the renamed agent's own lines
    (rename_lines: its key, and `old` as a whole word in the mandate text of the page-only agents), and the answer's `note` says which agents the page holds alone. The sub-pages' `agent: old` lines follow in `mirror`."""
    try:
        e = entry if entry is not None else _entry_now(pid)
        if not e:
            return {"state": "failed", "key": "", "note": f"{pid} has no entry in the record"}
        if not e.get("page"):
            return {"state": "none", "key": "", "note": "the project has no page"}
        key = pr.page_key(e)
        if not key:
            return {"state": "none", "key": "", "note": "its page is a link to another knowledge base: nothing is written there"}
        off = shared_off(key)                               # a shared brain gets nothing, a new page included
        if off:
            return {"state": "retired", "key": key, "note": off}
        off = switch_off()                                  # the switch retires the copied lines only: a page asked for with `make_page` is still made, with none of them written
        if off and not make_page:
            return {"state": "retired", "key": key, "note": off}
        from stackshot.router import page_debt as _pd
        if io is None:
            io = _pd.page_io()
        note = ""
        for attempt in range(1, max(1, tries) + 1):
            if attempt > 1 and not dry:
                e = _entry_now(pid) or e
            try:
                content, rev = _read_strict(io, key)
            except OSError as ex:
                return {"state": "failed", "key": key, "note": f"the page {key} could not be read, so nothing was written to it: {str(ex)[:300]}"}
            if content is None or not rev:
                if not make_page:
                    return {"state": "no-page", "key": key, "note": f"{key} is not in the page store: the record points at it and nothing was written there"}
                if dry:
                    return {"state": "would-write", "key": key, "note": f"would make {key} from the template"}
                st, msg = io.create(key, prj.new_page(key, e.get("title") or prj.slug_title(key), e.get("scope") or prj.default_scope(), now))
                if st == "exists":
                    if exclusive:
                        return {"state": "exists", "key": key, "note": f"the page store already has {key}"}
                    continue
                if st != "ok":
                    return {"state": "failed", "key": key, "note": f"the page store refused the new page {key} ({msg})" if st == "refused" else
                            f"the page store did not answer for the new page {key} ({msg}); the page may or may not have been written: ask again, and a 409 says it was"}
                if off:                                     # the switch is off: the page is the template's as made, and no copied line is written onto it
                    return {"state": "written", "key": key, "note": f"the page was made from the template; the copy of the record onto it is retired ([pages] copy_project_lines = false), so its display-name: and status: lines are the template's and no agents: block is written"}
                continue                                    # read it back and set the mirror lines on what was made
            if off:                                         # the page is there and the switch is off: nothing of the copy is written to it
                return {"state": "retired", "key": key, "note": off}
            guard = ""; ew = e; held = ""; only = False
            if "agents" in e:
                listed = {n.casefold() for n in e["agents"]} | {str(n).casefold() for n in drop} | {str(n).casefold() for n in e.get("former_agents") or []}
                extra = [n for n in _pg.split_agents(_pg.frontmatter_text(content).get("agents"))[0] if n.casefold() not in listed]
                if extra and rename:
                    only = True; ew = {k: v for k, v in e.items() if k != "agents"}     # a rename edits the renamed agent's lines and leaves the page-only agents as they are
                    held = f"the page lists {', '.join(extra)}, which the record does not: left as they are (agent-add lists them in the record, and the mirror then carries them)"
                elif extra:
                    guard = (f"the agents block of {key} was not written: the page lists {', '.join(extra)}, which the record does not: it was edited since the record last said, and the write would delete "
                             f"{'that line' if len(extra) == 1 else 'those lines'}; list {'it' if len(extra) == 1 else 'them'} with agent-add (the record first), then mirror again")
                    ew = {k: v for k, v in e.items() if k != "agents"}          # the name and status lines are still written
            new, why = mirror_text(content, ew)
            if new is not None and only:
                new, why = rename_lines(new, rename[0], rename[1], {n.casefold() for n in e["agents"]})
            if new is None:
                return {"state": "failed", "key": key, "note": why + ("; " + guard if guard else "")}
            if new == content:
                if guard:
                    return {"state": "failed", "key": key, "note": guard}
                if not dry:
                    _expire_former(pid, content)
                return {"state": "unchanged", "key": key, "note": held}
            if dry:
                return {"state": "would-write", "key": key, "note": f"{len(new.splitlines()) - len(content.splitlines()):+d} line(s) on {key}" + ("; " + (guard or held) if guard or held else "")}
            state, msg = _pd.put_state(io.put(key, new, rev))
            seen, _r = io.get(key)
            same = seen is not None and seen != content and mirror_text(seen, ew)[0] == seen and (not only or rename_lines(seen, rename[0], rename[1], {n.casefold() for n in e["agents"]})[0] == seen)
            if same:
                if guard:
                    return {"state": "failed", "key": key, "note": guard + " (the name and status lines were written)"}
                _expire_former(pid, seen)
                return {"state": "written", "key": key, "note": held}
            note = f"the page store {'refused' if state == 'refused' else 'got no answer to' if state == 'unknown' else 'accepted'} the page write for {key} ({msg})" + ("" if state != "ok" else " but a read back does not show it")
            if state != "refused":
                break                                       # accepted but not shown, or unknown: a second write could race the first
            e = _entry_now(pid) or e                        # the record may have moved on meanwhile: write what it says now
        return {"state": "failed", "key": key, "note": note or f"the page {key} could not be written"}
    except Exception as ex:  # noqa: BLE001 — the record is already right; the answer says the mirror is not
        return {"state": "failed", "key": "", "note": f"{type(ex).__name__}: {str(ex)[:160]}"}


def mirror(pid: str, io: Any = None, *, entry: dict | None = None, make_page: bool = False, dry: bool = False, tries: int = MIRROR_TRIES, now: float | None = None, exclusive: bool = False,
           drop: tuple = (), rename: tuple = ()) -> dict:
    """Write the project's page mirror from its entry → {"state", "key", "note"}: `_mirror_page`'s answer (its text holds the states and the guard on a page that lists agents the record lacks). `rename` =
    (old, new, the keys of the project's sub-pages), set by agent-rename only: the page's lines of the renamed agent follow it without the page-only agents being touched or failing the mirror, and
    each sub-page whose `agent:` line names `old` gets `new` through the page store's revision-checked put (rename_sub_agent). A sub-page that cannot be written fails the answer (the record is right), with
    its key and why in `note`. A repeat of the same rename finds nothing left to change. Never raises."""
    m = _mirror_page(pid, io, entry=entry, make_page=make_page, dry=dry, tries=tries, now=now, exclusive=exclusive, drop=drop, rename=rename)
    try:
        if not rename or not rename[2] or m["state"] not in ("written", "unchanged", "would-write"):
            return m
        if io is None:
            from stackshot.router import page_debt as _pd
            io = _pd.page_io()
        done, bad = _rename_sub_pages(io, rename[2], rename[0], rename[1], dry)
        note = "; ".join(x for x in [m["note"], (f"sub-page `agent:` line moved to {rename[1]} on {', '.join(done)}" if done else ""), ("; ".join(bad))] if x)
        state = "failed" if bad else ("written" if done and m["state"] == "unchanged" else m["state"])
        if dry and done and m["state"] == "unchanged":
            state = "would-write"
        return {**m, "state": state, "note": note}
    except Exception as ex:  # noqa: BLE001
        return {**m, "state": "failed", "note": f"{m['note']}; the sub-pages could not be read: {type(ex).__name__}: {str(ex)[:120]}"}


def _timeline(io: Any, key: str, today: str, summary: str, by: str, tag: str) -> str:
    """One dated line on the page's timeline → "" or why not. Never raises. The request id carries the summary and the second, so a second rename, or an archive, a
    reopen and an archive again, on one day are not dropped as a repeat by gbrain's dedupe of request ids (a plain-markdown store drops a line it already has word for word)."""
    try:
        import hashlib
        at = dt.datetime.now(_cfg.tz())
        rid = f"stackshot-{tag}-{key}-{today}-{hashlib.sha1(summary.encode('utf-8')).hexdigest()[:6]}-{at.strftime('%H%M%S')}"
        return io.add_timeline(key, today, summary, f"by {by}" if by else "", "stackshot", rid) or ""
    except Exception as ex:  # noqa: BLE001
        return f"{type(ex).__name__}: {str(ex)[:120]}"


def _today() -> str:
    return dt.datetime.now(_cfg.tz()).strftime("%Y-%m-%d")


def _finish(pid: str, ents: dict, changed: bool, dry: bool, io: Any, make_page: bool = False, extra: dict | None = None, timeline: str = "", by: str = "", tag: str = "",
            mirror_now: bool = True, exclusive: bool = False, drop: tuple = (), warn: str = "", rename: tuple = ()) -> dict:
    """The common end of a verb: the page mirror from the entry just written, then the timeline line (when the page was changed and the verb has one). `mirror_now` False leaves the mirror to the
    caller (state "deferred"; call `mirror(pid, io)` later): a server that holds a lock across the check and the record write does not hold it across the page store."""
    e = ents.get(pid) or {}
    if not mirror_now:
        return {"project": pid, "key": pr.page_key(e), "changed": changed, "dry": dry, "entry": copy.deepcopy(e), "mirror": {"state": "deferred", "key": pr.page_key(e), "note": ""}, **(extra or {}), **({"warning": warn} if warn else {})}
    if io is None and pr.page_key(e):
        from stackshot.router import page_debt as _pd
        io = _pd.page_io()
    if e and not dry:
        e = _entry_now(pid) or e                    # the record as it is now: a verb that finished later may have changed it since this one's transaction
    m = mirror(pid, io, entry=e, make_page=make_page, dry=dry, exclusive=exclusive, drop=drop, rename=rename) if e else {"state": "none", "key": "", "note": ""}
    if timeline and not dry and m["state"] == "written":
        why = _timeline(io, m["key"], _today(), timeline, by, tag)
        if why:
            m = {**m, "note": (m["note"] + "; " if m["note"] else "") + f"the timeline line was not written ({why})"}
    return {"project": pid, "key": pr.page_key(e), "changed": changed, "dry": dry, "entry": copy.deepcopy(e), "mirror": m, **(extra or {}), **({"warning": warn} if warn else {})}


# ----------------------------------------------------------------------------- the verbs
def _name_taken(ctx: Ctx, name: str, pid: str, own: str = "") -> str:
    """Why `name` cannot be the name of project `pid` ("" when it can): another project's name or former name, or the name line of another project's page. `own` = the page key the project is made
    from (adopt): that page and the pages that belong to it (a sub-page that carries its project's name line) are not another project's."""
    fold = name.casefold()
    for p2, e2 in ctx.ents.items():
        if p2 != pid and (str(e2.get("name") or "").casefold() == fold or any(str(x).casefold() == fold for x in e2.get("former_names") or [])):
            return f"{name} is the name of project {p2}"
    for k2, row in ctx.raw.items():
        if isinstance(row, dict) and _kp.name_line(row).casefold() == fold and row.get("id") != pid and k2 not in ctx.ents:
            if own and (k2 == own or ctx.owner(k2) == own):
                continue
            return f"{name} is the name line of {k2}"
    return ""


def create(name: str, scope: str, page: str = "", *, make_page: bool = False, title: str = "", by: str = "", how: str = "made", io: Any = None, now: str | None = None, dry: bool = False,
           mark: bool = True, hub: str = "") -> dict:
    """Make a project: its entry in the record (a new permanent id, the name, the scope, status active, `made` = who and when). `page` is the pointer: a page key of this instance's page store, or
    any link to another knowledge base, or nothing (the default: the project has no page and none is made). With a page key and `make_page` the page is made from the template (the mirror
    creates it); without `make_page` the key is only the pointer, whether or not the page exists. `mark` also writes the listed-on-purpose mark (the form's window for a first agent). A page some
    project already points at, or a name some project has, is a 409; a sub-page (a key under another page, or a page with a `hub:` line) is a 400: only a top-level page can be a project's; an existing page whose `agents:` lists an agent that another board's project lists is a 409 too (an agent belongs to exactly one board). → {project, key, changed, entry, mirror, created}."""
    name = " ".join(str(name or "").split())
    scope = str(scope or "").strip().lower()
    page = str(page or "").strip()
    if not NAME_RE.fullmatch(name):
        raise VerbError(400, "name = letters, digits, . _ - (at most 64), starting with a letter or digit: the prefix of the project's agents' names")
    if scope not in prj.scopes():
        raise VerbError(400, f"scope = {' | '.join(prj.scopes())}")
    key = ""
    if page:
        if "://" in page or re.search(r"\s", page):
            if make_page:
                raise VerbError(400, "a page can be made only for a page key of this instance's page store, not a link")
        else:
            key = _norm_key(page)
            top, _, slug = key.partition("/")
            if top not in _cfg.page_dirs() or not slug:
                raise VerbError(400, f"page = {' or '.join(d + '/<slug>' for d in _cfg.page_dirs())}, or a link to another knowledge base: got {page[:80]!r}")
            if make_page and (not prj.SLUG_RE.fullmatch(slug) or len(slug) > 60):
                raise VerbError(400, f"a page that is made is {' or '.join(d + '/<slug>' for d in _cfg.page_dirs())}, one level, the slug lowercase letters, digits and dashes (at most 60): got {key[:80]!r}")
            page = key
    elif make_page:
        raise VerbError(400, "make_page needs a page key")
    title = " ".join(str(title or "").split()) or (prj.slug_title(key) if key else name)
    if make_page and key:
        from stackshot.router import page_debt as _pd
        io = io if io is not None else _pd.page_io()
        try:
            made = _read_strict(io, key)[0] is not None
        except OSError as ex:
            raise VerbError(502, f"the page {key} could not be read, so it is not known whether it exists: {str(ex)[:300]}")
        if made:
            raise VerbError(409, f"{key} already exists as a page: point the project at it without make_page")
    if len(title) > 120 or any(ord(c) < 32 or c in '"\\' for c in title):
        raise VerbError(400, "title = one line of at most 120 characters, with no quotation marks or backslashes")

    def work(ctx: Ctx) -> dict:
        why = _name_taken(ctx, name, "")
        if why:
            raise VerbError(409, f"{why}: a name belongs to one project")
        pid = ""; fresh = True
        if key:
            up = ctx.owner(key)
            if up:
                raise VerbError(400, f"{key} is a sub-page of {up}: a sub-page is never a project; make the project on its top-level page ({up}), or on a page of its own")
            if "/" in key.partition("/")[2]:                     # below a page that is not in the registry (yet): still no top-level page
                raise VerbError(400, f"{key} is below another page: a project's page is {' or '.join(d + '/<slug>' for d in _cfg.page_dirs())}, one level (a page below a page is a sub-page, never a project)")
            if key in pr.by_page(ctx.ents):
                raise VerbError(409, f"{key} is already the page of a project ({pr.by_page(ctx.ents)[key]}): a page belongs to one project")
            if make_page and (key in ctx.raw or any(k.startswith(key + "/") for k in ctx.raw)):
                raise VerbError(409, f"{key} already exists as a page: point the project at it without make_page")
            row = ctx.raw.get(key)
            if isinstance(row, dict) and str(row.get("type") or "").strip().lower() == "project":
                raise VerbError(409, f"{key} is a project page that has no entry in the record yet: the migration makes its entry, a new project is not made over it")
            for n in (row.get("agents") or {}) if isinstance(row, dict) else ():       # an entry with no `agents` field reads the page's own map, so the agents of an existing page are listed on this board by the create
                clash = _board_clash(n)
                if clash:
                    raise VerbError(409, clash)
            pid = ctx.key_ids().get(key, "")                      # an id the table reserved for this key is reused: one id per key
            fresh = not pid
            if pid and pid in ctx.ents:
                raise VerbError(409, f"{key} is already the page of a project ({pid}): a page belongs to one project")
        if not pid:
            while True:
                pid = "prj_" + secrets.token_hex(4)
                if pid not in ctx.d["ids"] and pid not in ctx.ents:
                    break
        if key:
            ctx.d["ids"][pid] = key
        ent: dict = {"name": name, "title": title, "type": "project", "scope": scope, "status": "active", "former_keys": [], "former_names": [],
                     "made": {"at": ctx.now, "by": by or "stackshot", "how": how}}
        if page:
            ent["page"] = page
        if hub:
            ent["hub"] = hub
        ctx.ents[pid] = ent
        if mark and not dry:
            m = ctx.d["marks"].setdefault(pid, {})
            m.update({"scope": scope, "on_purpose": ctx.now, "at": ctx.now, "by": by or "stackshot"})
            if key:
                f = prj.page_front(key, title, scope)
                m["made"] = {"at": ctx.now, "title": title, "name": name, "org": f["org"], "tags": f["tags"], "display_name": name}
        return {"pid": pid, "fresh": fresh}

    out, ents, changed = txn(work, by=by, now=now, dry=dry)
    res = _finish(out["pid"], ents, changed, dry, io, make_page=make_page, extra={"created": True}, by=by, exclusive=True)
    m = res["mirror"]
    if make_page and key and not dry and m["state"] in ("failed", "exists"):
        _forget_created(out["pid"], ents[out["pid"]], out["fresh"])           # a project whose page was asked for and could not be made is not made: the same call can be said again
        if m["state"] == "exists":
            raise VerbError(409, f"{key} already exists as a page: point the project at it without make_page")
        raise VerbError(502, f"{m['note']}; nothing was recorded")
    return res


def _forget_created(pid: str, made: dict, fresh: bool = True) -> None:
    """Take back the entry `create` just wrote (its id, its marks and the entry itself) when nothing has changed it since: the create's page could not be made, so there is no project."""
    def work(ctx: Ctx) -> None:
        if ctx.ents.get(pid) == made:
            del ctx.ents[pid]
            if fresh:
                ctx.d["ids"].pop(pid, None); ctx.d["marks"].pop(pid, None)
    txn(work)


def adopt(page: str, *, name: str = "", scope: str = "", by: str = "", io: Any = None, now: str | None = None, dry: bool = False) -> dict:
    """Make a project from a page that never had one: read the page once, from the page store, and write its entry from what it says (the name from its `display-name:` line, the scope the registry derives
    from it, the status, the agents map with the front and background split, the hub), with `made` = who, when, `how: adopted` and the `revision` of the page that was read. From then on the entry is
    the project and the page is only a copy the mirror writes: the page is not read for those fields again. The project's pending agents are folded into the entry, as at any first verb, and the project is listed on
    purpose (adopting is deliberate). `name` and `scope` override what the page says (a name the page gives that another project has, or none at all: the scope's name for the slug).
    Refused: a link or a key that is not a top-level page of this instance's page store (400), a sub-page, which is never a project (400), a page that is not `type: project` (400: set the type on the page first,
    then adopt), a page that does not exist (404), a page some project already points at or once had (409, naming the project), a name another project has (409). The page store is read before the record's
    lock is taken. → {project, key, changed, entry, mirror, adopted, revision}."""
    key = _norm_key(page)
    if not key or "://" in key or re.search(r"\s", key):
        raise VerbError(400, "adopt takes the key of a page of this instance's page store, not a link: " + (f"{page[:80]!r}" if page else "no page given"))
    top, _, slug = key.partition("/")
    if top not in _cfg.page_dirs() or not slug or "/" in slug:
        raise VerbError(400, f"page = {' or '.join(d + '/<slug>' for d in _cfg.page_dirs())}, one level: a page below another page is a sub-page, and a sub-page is never a project; got {key[:80]!r}")
    scope = str(scope or "").strip().lower()
    if scope and scope not in prj.scopes():
        raise VerbError(400, f"scope = {' | '.join(prj.scopes())}")
    name = " ".join(str(name or "").split())
    if name and not NAME_RE.fullmatch(name):
        raise VerbError(400, "name = letters, digits, . _ - (at most 64), starting with a letter or digit: the prefix of the project's agents' names")
    if io is None:
        from stackshot.router import page_debt as _pd
        io = _pd.page_io()
    try:
        content, rev = _read_strict(io, key)
    except OSError as ex:
        raise VerbError(502, f"the page {key} could not be read: {str(ex)[:300]}")
    if content is None or not rev:
        raise VerbError(404, f"{key} is not in the page store: there is no page to make a project from")
    fm = _pg.frontmatter_text(content)
    if str(fm.get("type") or "").strip().lower() != "project":
        raise VerbError(400, f"{key} is `type: {str(fm.get('type') or '').strip() or '(none)'}`, not `type: project`: set the page's type, then adopt it")
    own = str(fm.get("display-name") or "").strip()
    if not name and own and not NAME_RE.fullmatch(own):
        raise VerbError(400, f"the page's display-name: {own[:64]!r} is not a name an agent can be called after (letters, digits, . _ -, at most 64): change the line on the page, or give the name with --name")
    agents, back = _pg.split_agents(fm.get("agents"))
    base = {"title": str(fm.get("title") or key), "type": "project", "status": str(fm.get("status") or ""), "org": str(fm.get("org") or ""), "tags": fm.get("tags") or []}
    if own:
        base.update(name_line=own)
    if agents:
        base["agents"] = agents
    if back:
        base["back_agents"] = back

    def work(ctx: Ctx) -> dict:
        up = ctx.owner(key)
        if up:
            raise VerbError(400, f"{key} is a sub-page of {up}: a sub-page is never a project; adopt {up}, the project's own page")
        h = str(fm.get("hub") or "").strip().strip("'\"").strip("/")
        if h:
            h = "/".join((h if "/" in h else _cfg.page_dirs()[0] + "/" + h).split("/")[:2])
            if h != key and (h in ctx.raw or h in pr.by_page(ctx.ents)):
                raise VerbError(400, f"{key} has a `hub: {h}` line, which makes it a sub-page of {h}: a sub-page is never a project; adopt {h}")
        cur = pr.by_page(ctx.ents)
        if key in cur:
            raise VerbError(409, f"{key} is already the page of project {cur[key]}: a page belongs to one project")
        former = pr.by_former_key(ctx.ents)
        if key in former:
            raise VerbError(409, f"{key} is a former page of project {former[key]}: that project moved away from it; adopt the page it points at now")
        pid = ctx.key_ids().get(key, "")
        if pid and pid in ctx.ents:
            raise VerbError(409, f"{key} is already the page of project {pid}: a page belongs to one project")
        if not pid:
            while True:
                pid = "prj_" + secrets.token_hex(4)
                if pid not in ctx.d["ids"] and pid not in ctx.ents:
                    break
        row = base
        mark = dict(ctx.d["marks"].get(pid) or {})
        if scope:
            mark["scope"] = scope
        ent = derive_entry(pid, key, row, ctx.raw, mark, ctx.now, by=by or "stackshot", how="adopted")
        ent["made"]["revision"] = rev
        if name:
            ent["name"] = name
        elif not ent.get("name"):
            ent["name"] = prj.display_name_for(key, ent["scope"])
        why = _name_taken(ctx, ent["name"], pid, own=key)
        if why:
            raise VerbError(409, f"{why}: a name belongs to one project; give the project another with --name (the page's display-name: line follows it)")
        if ent["status"] != "archived":
            for n in ent.get("agents") or {}:                         # the page's agents are listed on this board now: one that another board lists refuses here, as agent_add does
                clash = _board_clash(n)
                if clash:
                    raise VerbError(409, clash)
        if ent["status"] != "archived":
            fold_pending(ent, ctx.d["pending_agents"].get(pid) or {})
        ctx.d["pending_agents"].pop(pid, None)
        ctx.d["ids"][pid] = key
        ctx.ents[pid] = ent
        if not dry:
            m = ctx.d["marks"].setdefault(pid, {})
            m.update({"on_purpose": ctx.now, "at": ctx.now, "by": by or "stackshot", **({"scope": scope} if scope else {})})
        return {"pid": pid}

    out, ents, changed = txn(work, by=by, now=now, dry=dry)
    return _finish(out["pid"], ents, changed, dry, io, extra={"adopted": True, "revision": rev}, by=by)


def rename(project: str, new_name: str, *, by: str = "", io: Any = None, now: str | None = None, dry: bool = False, pages: dict | None = None) -> dict:
    """Change the project's name: the id stays, the old name is appended to `former_names`, and the pending agents registered under the old name are dropped. The page's `display-name:` follows
    (mirror). → {project, key, changed, entry, mirror, old, new, dropped}."""
    new_name = " ".join(str(new_name or "").split())
    if not NAME_RE.fullmatch(new_name):
        raise VerbError(400, "name = letters, digits, . _ - (at most 64), starting with a letter or digit")

    def work(ctx: Ctx) -> dict:
        pid = ctx.pid_of(project)
        if not pid:
            raise VerbError(404, f"no project {project!r}: an id (prj_<8 hex>), a page key or a name")
        e = ctx.entry(pid)
        old = str(e.get("name") or "")
        if old == new_name:
            return {"pid": pid, "old": old, "dropped": []}
        why = _name_taken(ctx, new_name, pid)
        if why:
            raise VerbError(409, f"{why}: a name belongs to one project")
        fn = [x for x in e.get("former_names") or [] if x != new_name]
        if old and old not in fn:
            fn.append(old)
        e["name"] = new_name; e["former_names"] = fn
        dropped = []
        pend = ctx.d["pending_agents"].get(pid) or {}
        for n in [n for n in pend if old and str(n).casefold().startswith(old.casefold() + "-")]:
            del pend[n]; dropped.append(n)
        return {"pid": pid, "old": old, "dropped": dropped}

    pages = pages if pages is not None else preread(project, io)
    out, ents, changed = txn(work, by=by, now=now, dry=dry, pages=pages)
    old = out["old"]
    return _finish(out["pid"], ents, changed, dry, io, warn=out.get("warning", ""), extra={"old": old, "new": new_name, "dropped": out["dropped"]}, by=by,
                   timeline=f"renamed from {old} to {new_name}" if changed and old else "", tag="rename")


def language(project: str, lang: str, *, by: str = "", io: Any = None, now: str | None = None, dry: bool = False, pages: dict | None = None) -> dict:
    """Set the language the project's items are written in (`lang`: one of project_registry.LANGUAGES, or "" to take it off). The project's sub-pages follow it unless one sets its own. The page has no line for
    it, so nothing is mirrored. A save on one of its items then flags text in another language (field_gates.language_note), and the server's own lines on its items are drawn in it (web/wait_words.py).
    → {project, key, changed, entry, old, new}."""
    lang = str(lang or "").strip().lower()
    if lang and lang not in pr.LANGUAGES:
        raise VerbError(400, f"language = {' | '.join(pr.LANGUAGES)}, or empty to take it off")

    def work(ctx: Ctx) -> dict:
        pid = ctx.pid_of(project)
        if not pid:
            raise VerbError(404, f"no project {project!r}: an id (prj_<8 hex>), a page key or a name")
        e = ctx.entry(pid)
        old = str(e.get("language") or "")
        if lang:
            e["language"] = lang
        else:
            e.pop("language", None)
        return {"pid": pid, "old": old}

    pages = pages if pages is not None else preread(project, io)
    out, ents, changed = txn(work, by=by, now=now, dry=dry, pages=pages)
    return _finish(out["pid"], ents, changed, dry, io, warn=out.get("warning", ""), extra={"old": out["old"], "new": lang}, by=by)


def archive(project: str, *, by: str = "", how: str = "made", why: str = "", io: Any = None, now: str | None = None, dry: bool = False, today: str | None = None, pages: dict | None = None) -> dict:
    """Set the project's status to archived with `retired` = who (`by`), when and how (`how` is how the record entry came to say it: "made" by a verb, "migrated", "adopted"; `why` is the
    reason in words). The page's `status:` follows (mirror), with a timeline line when the page was changed. An archived project stays archived: said again, it changes nothing. → {project, key, changed, ...}."""
    if how not in pr.HOWS:
        raise VerbError(400, f"how = {' | '.join(pr.HOWS)}")

    def work(ctx: Ctx) -> dict:
        ctx.refuse_sub_key(project)
        pid = ctx.pid_of(project)
        if not pid:
            raise VerbError(404, f"no project {project!r}: an id (prj_<8 hex>), a page key or a name")
        e = ctx.entry(pid)
        if e.get("status") == "archived":
            return {"pid": pid, "already": True}
        try:
            fa = (_bf.fields().get(_bf.FRONT_AGENT) or {}) if _bf.served_project(ctx.ents, _bf.fields()) == pid else {}
        except Exception:  # noqa: BLE001 — a config without a store path stores no front agent
            fa = {}
        if fa:
            ctx.warn = (ctx.warn + "; " if ctx.warn else "") + f"the board's front agent {fa['name']} is laid on this project and the roster lays it on active projects only: its roster row names no project now (reopen the project, or store the front agent for another)"
        e["status"] = "archived"
        e["retired"] = {"at": ctx.now, "by": by or "stackshot", "how": how, **({"why": why} if why else {})}
        return {"pid": pid, "already": False}

    pages = pages if pages is not None else preread(project, io)
    out, ents, changed = txn(work, by=by, now=now, dry=dry, pages=pages)
    res = _finish(out["pid"], ents, changed, dry, io, warn=out.get("warning", ""), extra={"already": out["already"]}, by=by,
                  timeline=("archived" + (f"; {why}" if why else "")) if not out["already"] else "", tag="archive")
    if not dry and not out["already"]:
        from stackshot.anchors import anchor_sweep as _asweep       # the archived page's anchors go with it (rule 4 of anchor_sweep.py; logged, and never fails the verb)
        _asweep.on_page_change()
    return res


def reopen(project: str, *, by: str = "", io: Any = None, now: str | None = None, dry: bool = False, pages: dict | None = None) -> dict:
    """The reverse of archive: status active, `retired` removed, the page's `status:` follows. Said of an active project it changes nothing. An agent the project lists that another board's project lists too refuses it (409, naming the board): an agent belongs to exactly one board."""
    def work(ctx: Ctx) -> dict:
        ctx.refuse_sub_key(project)
        pid = ctx.pid_of(project)
        if not pid:
            raise VerbError(404, f"no project {project!r}: an id (prj_<8 hex>), a page key or a name")
        e = ctx.entry(pid)
        if e.get("status") != "archived":
            return {"pid": pid}
        for n in ctx.agents(pid):                                      # the project's agents are listed on this board again: one that another board lists refuses here, as agent_add does
            clash = _board_clash(n)
            if clash:
                raise VerbError(409, clash)
        e["status"] = "active"; e.pop("retired", None)
        return {"pid": pid}

    pages = pages if pages is not None else preread(project, io)
    out, ents, changed = txn(work, by=by, now=now, dry=dry, pages=pages)
    res = _finish(out["pid"], ents, changed, dry, io, warn=out.get("warning", ""), by=by, timeline="reopened" if changed else "", tag="reopen")
    if changed and not dry and res.get("key"):
        from stackshot.anchors import anchor_sweep as _asweep       # the anchors its archiving ended do not come back: the result names where their restore calls are (anchor_sweep.page_reopen_note)
        note = _asweep.page_reopen_note(res["key"])
        if note:
            res["anchors"] = note
    return res


# ---- the agents map
def _find(agents: dict, name: str) -> str | None:
    return next((n for n in agents if n.casefold() == name.casefold()), None)


def _former_agent(e: dict, name: str, add: bool) -> None:
    """Note on the entry that `name` was taken off its agents map (`add`) or is listed again (not `add`); the last 50 are kept."""
    fa = [x for x in e.get("former_agents") or [] if x.casefold() != name.casefold()]
    if add:
        fa.append(name)
    if fa:
        e["former_agents"] = fa[-50:]
    else:
        e.pop("former_agents", None)


def _page_row(ctx: Ctx, e: dict) -> dict | None:
    """The project's raw page row (the pages-only registry: a `keeper:` line on the page shows as role "mark"), None when it has no page."""
    k = pr.page_key(e)
    row = ctx.raw.get(k) if k else None
    return row if isinstance(row, dict) else None


def _set_mark(ag: dict, name: str | None) -> None:
    """The map `ag` (changed in place) marks `name` as the keeper and no one else (`name` None or "": no mark at all). Every other entry loses a flag it had: one mark per project."""
    for n in list(ag):
        a = {k: v for k, v in ag[n].items() if k != _kp.KEY}
        if name and n == name:
            a[_kp.KEY] = True
        ag[n] = a


_SRC_WORDS = {"mark": "the mark", "derived": "derived", "split": "the page it was split from"}


def _keeper_fields(ctx: Ctx, e: dict, ents: dict) -> dict:
    """{keeper_agent, keeper_source} of the project's page with the entries `ents` laid over the page registry ({} for a project with no page)."""
    key = pr.page_key(e)
    return _kp.fields(key, pr.apply(ctx.raw, ents)) if key else {}


def _move_lines(pid: str, old: str, old_src: str, new: str, new_src: str, roles: list[dict]) -> list[str]:
    """The lines a verb that moves a project's keeper prints, as the `keeper` verb prints them: the old keeper and the new one (with where each comes from), then each roles.json entry that moves."""
    shown = lambda who, src: f"{who} ({_SRC_WORDS.get(src, src)})" if who and src else (who or "none")
    return [f"keeper of {pid}: {shown(old, old_src)} -> {shown(new, new_src)}"] + ([f"roles.json: {m['session']}: {m['from']} -> {m['to']}" for m in roles] or ["roles.json: no session's entry moves"])


def _retired_line(key: str) -> str:
    """The line a verb answers with when the project is retired and its keeper mark is therefore left as it is (the `keeper` verb refuses the same project with this wording)."""
    return f"{key} is a retired project: its keeper is not moved (reopen it first)"


def _demoted_note(key: str, old: str, old_src: str, new: str, roles: list[dict]) -> str:
    """What a session loses when the mark takes the keeper's place over it (the derived keeper, the first agent being added): said in the answer of the verb that does it."""
    mine = next((m for m in roles if m["session"] == old), None)
    entry = (f"its roles.json entry goes from {mine['from']} to {mine['to'] or 'nothing'}" if mine else "its roles.json entry does not change")
    return (f"{old} stops being the keeper of {key} ({_SRC_WORDS.get(old_src, old_src)} was the keeper): {entry}; notices for the project are addressed to {new} from now on, not held for {old}; "
            f"and {old} is refused (403, the agent marked keeper: {new}) when it lists an agent or changes a mandate line on {key}, unless it is a front agent of the project. "
            f"To give it the standing back, list it as an agent and move the mark (`project.py keeper {key} {old}`)")


def surface_refusal(name: str, front: bool, surface: str) -> str:
    """Why an agent named `name` (`front` its side) cannot be listed with `surface`, in words; "" when it can. A surface that is not known is refused, and so is a non-sala agent that would be a background agent
    (a mover) or the -main agent. The project's first agent (its keeper) is checked by agent_add, which knows the map."""
    if surface not in pr.SURFACES:
        return f"surface {surface!r} is not known; {pr.SURFACE_REFUSAL}"
    if surface == pr.DEFAULT_SURFACE:
        return ""
    return pr.surface_problem(name, {**({"role": pr.FRONT} if front else {}), "surface": surface})


def role_refusal(front: bool, role: str) -> str:
    """Why an agent on the `front` side cannot hold the stored `role`, in words; "" when it can: a front agent holds `front`, a background agent `lead` or `builder`."""
    if role not in pr.AGENT_ROLES:
        return f"role {role!r} is not known (one of {', '.join(pr.AGENT_ROLES)})"
    if front and role != pr.FRONT:
        return f"a front agent holds the role front, not {role}: turn it into a background agent first (agent_background)"
    if not front and role == pr.FRONT:
        return "a background agent holds the role lead or builder, not front"
    return ""


def _role_taken(ag: dict, name: str, role: str) -> str:
    """The agent of the map `ag`, other than `name`, that already holds `role` (`lead` or `builder`: a project has one of each); "" when none does."""
    return next((n for n, a in ag.items() if n != name and role != pr.FRONT and isinstance(a, dict) and a.get("role") == role), "")


# The door's refusal text for a field and the names written to it ("" = none), installed by every entry point that writes a map (the server, tools/project.py, tools/roles_migrate.py) through front_turn.install_door(): this package does not import from service/. Until one does, nothing is refused.
DOOR_REFUSAL: "Callable[[str, list[str]], str]" = lambda field, names: ""


def _board_clash(name: str, skip: tuple = ()) -> str:
    """Why `name` cannot be listed on a project of this board: another board lists it, or holds it as a project-less agent; "" when neither."""
    return _boards.one_board_refusal(name, skip) or _ra.loose_refusal(name)


def _door_refuse(field: str, name: str) -> None:
    """While `[front] back` is set, the board's front agent takes no background place (a background entry of an agents map, its `lead` or `builder` role, the board's builder or audit agent): refused 400 with the way out, name the back session
    (front_turn.door_refusal, the text the item fields give). Its own front entry, its keeper mark and its `front` board field stand. A failed read lets the write through (front_turn answers "")."""
    why = DOOR_REFUSAL(field, [name])
    if why:
        raise VerbError(400, why)


def agent_add(project: str, name: str, front: bool, mandate: str, *, surface: str = "", role: str = "", by: str = "", io: Any = None, now: str | None = None, dry: bool = False, mirror_now: bool = True, pages: dict | None = None, moving_from: str = "", default_builder: bool = False) -> dict:
    """List an agent on the project's agents map with its mandate line (`front` False = a background agent), at the end of the map. `surface` is where a front agent talks with him: "" or "sala" (the default, never stored) or "slack"
    (an agent that answers his Slack app messages, stored as `surface` on its entry); another value, a slack agent that is a background agent, the project's first agent (its keeper), or one named -main is refused (400). The record first, then the page's `agents:` block (mirror): there
    is no state in which the page owes a line. A name already listed with the same front flag and mandate changes nothing; with another, it is a 409; so is a name another board's project lists (409, naming the board: retire it there first or pick another name). A pending entry of the same name is dropped.
    `moving_from` (agent_move's own call, and `project.py agent-add --moving-from`): the stackshot.toml of the one board the agent is being moved off; that board's listing of the name is no clash for this call (it is gone once the move ends). Every other board still is.
    `role` is the agent's stored role: a front agent always gets `front` (a `role` given for it must be front); a background agent gets `lead` or `builder` when given one, else none (the roster then reports `role-missing` until `agent_role` sets
    it); a second holder of `lead` or of `builder` is a 409. `default_builder` (`post project-agent`): a new background agent given no role takes `builder` when the project has none. → {project, key, changed, entry, mirror, name, front, mandate}."""
    name = str(name or "").strip()
    mandate = " ".join(str(mandate or "").split())
    surface = str(surface or "").strip() or pr.DEFAULT_SURFACE
    bad = surface_refusal(name, front, surface)
    if bad:
        raise VerbError(400, bad)
    given = str(role or "").strip()
    role = given or (pr.FRONT if front else "")
    bad = role_refusal(bool(front), role) if role else ""
    if bad:
        raise VerbError(400, bad)
    off = surface != pr.DEFAULT_SURFACE                                         # only a surface other than sala is stored: an entry of a sala agent is what it always was

    src = _boards.store_of_config(moving_from) if moving_from else None
    skip = (src,) if src else ()

    def work(ctx: Ctx) -> dict:
        pid = ctx.pid_of(project)
        if not pid:
            raise VerbError(404, f"no project {project!r}: an id (prj_<8 hex>), a page key or a name")
        e = ctx.entry(pid)
        ag = copy.deepcopy(ctx.agents(pid))
        have = _find(ag, name)
        if have is not None:
            cur = ag[have]
            if pr.agent_is_front(cur) == bool(front) and _norm_m(cur.get("mandate_line", "")) == _norm_m(mandate) and pr.surface_of(cur) == surface and (not role or cur.get("role") == role or (not given and not cur.get("role"))):          # an entry that stores no role is the same listing when the role is only the default
                e["agents"] = ag
                return {"pid": pid, "name": have, "marked": ""}
            raise VerbError(409, f"{have} is already listed on the project as {'front' if pr.agent_is_front(cur) else 'background'}{' on ' + pr.surface_of(cur) if pr.off_sala(cur) else ''}: {str(cur.get('mandate_line', ''))[:120]!r}; "
                                 "to change its mandate line use agent_mandate; to change its side or its surface, retire it or rename it, then list it again")
        if not front:
            _door_refuse("background agents", name)
        clash = _board_clash(name, skip)                           # an agent belongs to exactly one board: another board's record that lists it refuses here, at write time
        if clash:
            raise VerbError(409, clash)
        held = _role_taken(ag, name, role)
        if held:
            raise VerbError(409, f"{held} is the {role} of the project already: a project has one {role}; give that agent another role first (agent_role)")
        stored = role or ("builder" if default_builder and not front and not any(isinstance(a, dict) and a.get("role") == "builder" for a in ag.values()) else "")
        first = not ag and not _kp.effective_mark(ag, _page_row(ctx, e))        # the project's first agent, and nobody marked: it is the keeper (a later agent never is, and a project with a mark never gets a second)
        if off and first:
            raise VerbError(400, f"{name} would be the first agent of the project, and the first agent is its keeper: the keeper is a sala session, never a {surface} agent; list the project's own agent first")
        retired = e.get("status") == "archived"                                 # a retired project's mark is not moved by a verb (the `keeper` verb refuses it): the agent is listed and nothing is marked
        mark = first and not retired
        before = copy.deepcopy(ctx.ents) if mark else {}
        f0 = _keeper_fields(ctx, e, before) if mark else {}
        ag[name] = {**({"role": stored} if stored else {}), "mandate_line": mandate, **({"surface": surface} if off else {}), **({"by": by} if by else {}), "at": ctx.now, **({_kp.KEY: True} if mark else {})}
        e["agents"] = ag
        _former_agent(e, name, False)
        pend = ctx.d["pending_agents"].get(pid) or {}
        for n in [n for n in pend if str(n).casefold() == name.casefold()]:
            del pend[n]
        res = {"pid": pid, "name": name, "marked": name if mark else ""}
        if first and retired:
            ctx.warn = (ctx.warn + "; " if ctx.warn else "") + _retired_line(pr.page_key(e) or pid)
        if mark:
            roles = _roles_moved(ctx.raw, before, ctx.ents)
            old, old_src = f0.get("keeper_agent", ""), f0.get("keeper_source", "")
            res["lines"] = _move_lines(pid, old, old_src, name, "mark", roles)
            if old and old.casefold() != name.casefold():
                note = _demoted_note(pr.page_key(e) or pid, old, old_src, name, roles)
                res["lines"].append(note)
                ctx.warn = (ctx.warn + "; " if ctx.warn else "") + note
        return res

    pages = pages if pages is not None else preread(project, io)
    out, ents, changed = txn(work, by=by, now=now, dry=dry, pages=pages)
    return _finish(out["pid"], ents, changed, dry, io, warn=out.get("warning", ""), extra={"name": out["name"], "front": bool(front), "mandate": mandate, **({"surface": surface} if off else {}), **({"keeper_marked": out["marked"], "lines": out["lines"]} if out.get("marked") else {})}, by=by,
                   mirror_now=mirror_now)


def agent_mandate(project: str, name: str, mandate: str, *, by: str = "", io: Any = None, now: str | None = None, dry: bool = False, mirror_now: bool = True, pages: dict | None = None) -> dict:
    """Change the mandate line of an agent already on the project's agents map: its side (front or background), its place in the map and who listed it stay as they are. The record first, then the
    page's `agents:` block (mirror), so the page cannot undo the change: a hand edit of the page is not read and the next mirror write restores the record's line. The same line again changes nothing.
    Refused: an empty line (400: the agent would have no mandate), a line with a backslash (400), a name that is not listed (404: list it with agent_add first; a pending entry only is not listed). → {project, key, changed, entry,
    mirror, name, front, mandate, previous}."""
    name = str(name or "").strip()
    mandate = " ".join(str(mandate or "").split())
    if "\\" in mandate:
        raise VerbError(400, "a mandate line cannot contain a backslash; write it without (the page's agents block could not be read back with one)")
    if not mandate:
        raise VerbError(400, "the mandate line is empty: give the agent's new line in words (what it does, in one line); to take the agent off the map use agent_retire")

    def work(ctx: Ctx) -> dict:
        pid = ctx.pid_of(project)
        if not pid:
            raise VerbError(404, f"no project {project!r}: an id (prj_<8 hex>), a page key or a name")
        e = ctx.entry(pid)
        ag = copy.deepcopy(ctx.agents(pid))
        have = _find(ag, name)
        if have is None:
            raise VerbError(404, f"{name} is not listed on {pr.page_key(e) or pid}: list it first with agent_add (this verb changes the line of an agent that is on the map)")
        previous = ag[have].get("mandate_line", "")
        ag[have] = {**ag[have], "mandate_line": mandate}
        e["agents"] = ag
        return {"pid": pid, "name": have, "front": pr.agent_is_front(ag[have]), "previous": previous}

    pages = pages if pages is not None else preread(project, io)
    out, ents, changed = txn(work, by=by, now=now, dry=dry, pages=pages)
    return _finish(out["pid"], ents, changed, dry, io, warn=out.get("warning", ""), extra={"name": out["name"], "front": out["front"], "mandate": mandate, "previous": out["previous"]}, by=by, mirror_now=mirror_now)


def agent_background(project: str, name: str, *, by: str = "", io: Any = None, now: str | None = None, dry: bool = False, pages: dict | None = None) -> dict:
    """Turn a listed front agent into a background agent in place: its name, place in the map, mandate line and keeper mark stay, and the project's status is not touched (the agent stays on the map, so
    no archive rule applies). The record first, then the page's `agents:` block (mirror). An agent already in the background changes nothing. Refused: a name that is not listed (404; a pending entry
    only is not listed), an agent of another surface than sala (400: it is never a background agent). The answer's `lines` name the sessions whose roles.json entry changes, and its warning says when
    no front agent or no keeper mark is left on the project. → {project, key, changed, entry, mirror, result: "background" | "already background", name, front, lines}."""
    def work(ctx: Ctx) -> dict:
        pid = ctx.pid_of(project)
        if not pid:
            raise VerbError(404, f"no project {project!r}: an id (prj_<8 hex>), a page key or a name")
        e = ctx.entry(pid)
        ag = copy.deepcopy(ctx.agents(pid))
        have = _find(ag, name)
        if have is None:
            raise VerbError(404, f"{name} is not listed on {pr.page_key(e) or pid}: this verb turns an agent that is on the map; list a new one with agent_add")
        if not pr.agent_is_front(ag[have]):
            e["agents"] = ag
            return {"pid": pid, "result": "already background", "name": have, "lines": []}
        if pr.off_sala(ag[have]):
            raise VerbError(400, f"{have} is a {pr.surface_of(ag[have])} agent: only a sala session can be a background agent")
        _door_refuse("background agents", have)
        before = copy.deepcopy(ctx.ents)
        ag[have] = {k: v for k, v in ag[have].items() if k not in ("role", "front")}      # a stored `front` role is no longer true; the entry is a plain background agent until `agent_role` sets its role (the role is not guessed)
        e["agents"] = ag
        where = pr.page_key(e) or pid
        roles = _roles_moved(ctx.raw, before, ctx.ents)
        lines = [f"{have} on {where}: front -> background"] + [f"roles.json {r['session']}: {_role_words(r['from'])} -> {_role_words(r['to'])}" for r in roles]
        left = []
        if not any(pr.agent_is_front(a) for a in ag.values()):
            left.append(f"no front agent is left on {where}: a call that files an item for a front agent takes one of its hub's, else the configured one ([front] agent), and is refused for this project when there is neither (item-sync takes a hub's only)")
        if not _kp.effective_mark(ag, _page_row(ctx, e)):
            left.append(f"{where} has no keeper mark (`project keeper {where} {have}` lays one)")
        if left:
            ctx.warn = "; ".join(w for w in (ctx.warn, *left) if w)
        return {"pid": pid, "result": "background", "name": have, "lines": lines}

    pages = pages if pages is not None else preread(project, io)
    out, ents, changed = txn(work, by=by, now=now, dry=dry, pages=pages)
    return _finish(out["pid"], ents, changed, dry, io, warn=out.get("warning", ""), extra={"result": out["result"], "name": out["name"], "front": False, "lines": out["lines"]}, by=by,
                   timeline=f"{out['name']} is a background agent now (it was a front agent)" if out["result"] == "background" else "", tag=f"background-{out['name']}")


def agent_role(project: str, name: str, role: str, *, by: str = "", io: Any = None, now: str | None = None, dry: bool = False, pages: dict | None = None) -> dict:
    """Set the stored role of an agent already on the project's agents map (`front`, `lead` or `builder`): its side, place in the map, mandate line and keeper mark stay. A front agent holds `front` only, a background agent `lead` or `builder`,
    and a project has one `lead` and one `builder`. The record only: the page's block carries no role, so no mirror is written. The same role again changes nothing. Refused: an unknown role or one the agent's side cannot hold (400), a name that is
    not listed (404), a `lead` or `builder` another agent holds (409). → {project, key, changed, entry, mirror, name, front, role, previous}."""
    name = str(name or "").strip()
    role = str(role or "").strip()
    if role not in pr.AGENT_ROLES:
        raise VerbError(400, f"role {role!r} is not known (one of {', '.join(pr.AGENT_ROLES)})")

    def work(ctx: Ctx) -> dict:
        pid = ctx.pid_of(project)
        if not pid:
            raise VerbError(404, f"no project {project!r}: an id (prj_<8 hex>), a page key or a name")
        e = ctx.entry(pid)
        ag = copy.deepcopy(ctx.agents(pid))
        have = _find(ag, name)
        if have is None:
            raise VerbError(404, f"{name} is not listed on {pr.page_key(e) or pid}: list it first with agent_add")
        why = role_refusal(pr.agent_is_front(ag[have]), role)
        if why:
            raise VerbError(400, f"{have}: {why}")
        if role != pr.FRONT:
            _door_refuse(role, have)
        held = _role_taken(ag, have, role)
        if held:
            raise VerbError(409, f"{held} is the {role} of {pr.page_key(e) or pid} already: a project has one {role}; give that agent another role first")
        previous = str(ag[have].get("role") or "")
        ag[have] = {**ag[have], "role": role}
        e["agents"] = ag
        return {"pid": pid, "name": have, "front": pr.agent_is_front(ag[have]), "previous": previous}

    pages = pages if pages is not None else preread(project, io)
    out, ents, changed = txn(work, by=by, now=now, dry=dry, pages=pages)
    return _finish(out["pid"], ents, changed, dry, io, warn=out.get("warning", ""), extra={"name": out["name"], "front": out["front"], "role": role, "previous": out["previous"]}, by=by, mirror_now=False)


def board_set(field: str, name: str, *, by: str = "", dry: bool = False, mandate_line: str = "", keeper: bool = False) -> dict:
    """Store which agent is the board's `field` (core/board_fields.py: front, audit_agent or builder) in the section `board` of the project record; an empty `name` takes the field off. The agent need not be on a project's
    map (the audit agent often is not). The field `front_agent` stores the front's own entry, {name, mandate_line, keeper}: `name` is the board's front (set it first) and `mandate_line` is required; it stands in for the
    front's line on the map of the project it serves (board_fields.lay_front_agent); taking the front off, or giving it another name, while `front_agent` is stored is refused (409). The record only, written under its lock in one atomic
    write, and the roster file follows at once. The same value again changes nothing. Refused: a field the board does not have, a name that is no agent name, a front_agent with no mandate line (400).
    → {field, name, previous, changed, fields}."""
    field = str(field or "").strip()
    name = str(name or "").strip()
    mandate_line = str(mandate_line or "").strip()
    if field not in (*_bf.FIELDS, _bf.FRONT_AGENT):
        raise VerbError(400, f"board field {field!r} is not known (one of {', '.join((*_bf.FIELDS, _bf.FRONT_AGENT))})")
    if name and not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}", name):
        raise VerbError(400, f"{name!r} is no agent name (letters, digits, dot, hyphen and underscore, at most 64)")
    if (mandate_line or keeper) and field != _bf.FRONT_AGENT:
        raise VerbError(400, f"a mandate line and a keeper flag belong to the field {_bf.FRONT_AGENT}")
    if field == _bf.FRONT_AGENT and name and not mandate_line:
        raise VerbError(400, f"{_bf.FRONT_AGENT} needs a mandate line (the front's line, as its project's map would hold it)")
    if name and field in (_bf.BUILDER, _bf.AUDIT_AGENT):
        _door_refuse(field, name)
    with prj.locked():
        d = prj._read()
        try:
            cur = _bf.parse(d["extra"].get(_bf.SECTION))
        except ValueError as e:
            raise VerbError(409, f"the record's board section is damaged ({e}): fix it by hand first") from None
        new = {k: v for k, v in cur.items() if k != field}
        if name:
            new[field] = {"name": name, "mandate_line": mandate_line, "keeper": bool(keeper)} if field == _bf.FRONT_AGENT else name
        try:
            new = _bf.parse(new)
        except ValueError as e:
            raise VerbError(409, f"{field} cannot be stored: {e}") from None
        changed = new != cur
        if changed and not dry:
            if new:
                d["extra"][_bf.SECTION] = new
            else:
                d["extra"].pop(_bf.SECTION, None)
            prj._write(d)
    if changed and not dry:
        pr._roster_sync_safe()
    prev = cur.get(field, "")
    return {"field": field, "name": name, "previous": prev["name"] if isinstance(prev, dict) else prev, "changed": changed, "fields": new, "by": by}


def _role_words(r: Any) -> str:
    return f"{r.get('role')} on {r.get('project')}" + (" (retired)" if r.get("retired") else "") if isinstance(r, dict) else "nothing"


def agent_retire(project: str, name: str, *, by: str = "", io: Any = None, now: str | None = None, dry: bool = False, pages: dict | None = None) -> dict:
    """Take an agent off the project's agents map (and any pending entry of the name). The page's block follows (mirror), with a timeline line when the page changed. The map stays present when it
    is emptied (the project was staffed once). A name that is not listed changes nothing, with one exception: the project's own name (the page's `display-name:`) on a project that has no agents map at all
    is a one-session project's session leaving, so the record gets an empty agents map (the project was staffed once, by that session) and the answer is "line removed" with `own` true.
    → {project, key, changed, entry, mirror, result, name, front, left, own}, with `result` "line removed", "dropped" (it was only a pending entry) or "not listed". The verb only takes the agent off; the callers (tools/project.py agent-retire,
    `post project-agent-retire`) then apply the archive rule (project_archive.after_retire), which archives a project with no agent and no open item and says so in their answers; it never archives a project the board's front agent is laid on."""
    name = str(name or "").strip()
    def work(ctx: Ctx) -> dict:
        pid = ctx.pid_of(project)
        if not pid:
            raise VerbError(404, f"no project {project!r}: an id (prj_<8 hex>), a page key or a name")
        e = ctx.entry(pid)
        ag = copy.deepcopy(ctx.agents(pid))
        have = _find(ag, name)
        pend = ctx.d["pending_agents"].get(pid) or {}
        gone = [(n, bool(pend[n].get("front", True))) for n in pend if str(n).casefold() == name.casefold()]
        for n, _f in gone:
            del pend[n]
        if have is None:
            if gone:
                return {"pid": pid, "result": "dropped", "name": gone[0][0], "front": gone[0][1], "left": len(ag)}
            if "agents" not in e and not ag and str(e.get("name") or "").casefold() == name.casefold():
                e["agents"] = {}            # a one-session project: its session is its agent, so its leaving empties the set, as the last agent of a staffed project does
                return {"pid": pid, "result": "line removed", "name": e["name"], "front": True, "left": 0, "own": True}
            return {"pid": pid, "result": "not listed", "name": name, "front": True, "left": len(ag), "own": False}
        front = pr.agent_is_front(ag[have])
        was = _kp.effective_mark(ag, _page_row(ctx, e))            # the mark as the readers see it (the record's flag, else the page's `keeper:` line), read before the agent leaves
        retired = e.get("status") == "archived"                    # a retired project's mark is not moved by a verb (the `keeper` verb refuses it): the agent leaves and the mark is left as it is
        try:
            fa = _bf.parse(ctx.d["extra"].get(_bf.SECTION)).get(_bf.FRONT_AGENT) or {}
        except ValueError:
            fa = {}
        stays = bool(fa.get("keeper")) and str(fa.get("name") or "").casefold() == have.casefold()      # the board's front agent keeps its roster row through front_agent (lay_front_agent), which lays the mark back: not leaving, so not moved
        moving = was == have and not retired and not stays
        before = copy.deepcopy(ctx.ents) if moving else {}
        f0 = _keeper_fields(ctx, e, before) if moving else {}
        del ag[have]
        keeper: dict = {}
        lines: list[str] = []
        if was == have and retired:
            ctx.warn = (ctx.warn + "; " if ctx.warn else "") + _retired_line(pr.page_key(e) or pid)
        if was == have and not retired and stays:
            lines = [f"keeper of {pid}: left on {have} (the board's front agent)"]
        if moving:                                                 # the keeper leaves: the mark goes to the builder, else the -main agent, else nobody (never left naming a retired agent)
            to = _kp.successor(ag)
            _set_mark(ag, to)
            keeper = {"from": have, "to": to}
            if _kp.row_mark(_page_row(ctx, e)) == have:
                ctx.warn = (ctx.warn + "; " if ctx.warn else "") + f"the page's own `keeper: {have}` line still names the retired agent; the record's mark rules, and the page line is for whoever edits the page to change"
        e["agents"] = ag
        _former_agent(e, have, True)
        page_marks: dict = {}
        if pr.page_marks_naming(ctx.ents, have) and pr.agent_gone(ctx.raw, ctx.ents, have):       # a sub-page mark is never left naming a retired agent: it goes where the project mark goes (the builder, else the -main agent), else it is removed
            to_p = _kp.successor(ag)
            named = [k for _p, k in pr.page_marks_naming(ctx.ents, have)]
            if to_p:
                pr.rename_page_marks(ctx.ents, have, to_p)
                page_marks = {"moved": named, "to": to_p}
            else:
                pr.clear_page_marks(ctx.ents, have)
                page_marks = {"cleared": named, "problem": f"{have} kept {len(named)} sub-page(s) by a mark and no agent is left to take them: the marks are removed, and each page follows the keeper above it again"}
        if moving:
            f1 = _keeper_fields(ctx, e, ctx.ents)
            lines = _move_lines(pid, f0.get("keeper_agent", ""), f0.get("keeper_source", ""), f1.get("keeper_agent", ""), f1.get("keeper_source", ""), _roles_moved(ctx.raw, before, ctx.ents))
            if not to:
                back = f1.get("keeper_agent", "")
                keeper["problem"] = (f"{have} was the keeper and no agent is left to take the mark (no builder and no front agent): "
                                     + (f"{back} is its keeper again by derivation, until an agent is listed and marked (`project keeper`)" if back
                                        else "the project has no keeper agent until one is listed and marked (`project keeper`)"))
        return {"pid": pid, "result": "line removed", "name": have, "front": front, "left": len(ag), "own": False, **({"keeper": keeper} if keeper else {}), **({"lines": lines} if lines else {}), **({"page_marks": page_marks} if page_marks else {})}

    pages = pages if pages is not None else preread(project, io)
    out, ents, changed = txn(work, by=by, now=now, dry=dry, pages=pages)
    removed = out["result"] == "line removed"
    kp = out.get("keeper") or {}
    pm = out.get("page_marks") or {}
    moved = (f"; the keeper mark moved to {kp['to']}" if kp.get("to") else "; the keeper mark was cleared: no agent is left to take it") if kp else ""
    moved += (f"; {len(pm.get('moved') or [])} sub-page mark(s) moved to {pm['to']}" if pm.get("to") else f"; {len(pm.get('cleared') or [])} sub-page mark(s) removed" if pm else "")
    warn = "; ".join(w for w in (out.get("warning", ""), kp.get("problem", ""), pm.get("problem", "")) if w)
    return _finish(out["pid"], ents, changed, dry, io, warn=warn, extra={k: out[k] for k in ("result", "name", "front", "left", "own", "keeper", "lines", "page_marks") if k in out}, by=by, drop=(out["name"],),
                   timeline=(f"{out['name']} retired; the project's own session, so its agents map is now empty" if out.get("own") else f"{out['name']} retired; its line removed from the agents map{moved}") if removed else "",
                   tag=f"retire-{out['name']}")


# ----------------------------------------------------------------------------- agent_move: an agent's entry from one board's project to another board's project
MOVE_STEP_TIMEOUT = 300          # s: one step on the other board (its child process reads, writes and reads back the page)
MOVE_UNDO_WORDS = "the target's add was taken off again"


def _same_config(a: str, b: str) -> bool:
    """Both name the same stackshot.toml ("" is this process's own)."""
    own = str(_cfg.PATH)
    return os.path.realpath(os.path.expanduser(a or own)) == os.path.realpath(os.path.expanduser(b or own))


def project_cli(config: str, argv: list[str]) -> tuple[int, str, str]:
    """Run `tools/project.py --board <config> --json <argv>` as a child process of that board's config → (exit code, stdout, stderr). A process holds ONE board's config, record lock and page store fixed at import, so a
    write on another board is a child of that board (as service/projects.py asks another board its name check); the child takes that board's record lock around its own write. Raises subprocess.TimeoutExpired / OSError."""
    from stackshot.core import interp as _interp
    r = subprocess.run(_interp.resilient([sys.executable, "-m", "stackshot.tools.project", "--board", config, "--json", *argv]), capture_output=True, text=True, timeout=MOVE_STEP_TIMEOUT, cwd=str(_paths.ROOT))
    return r.returncode, r.stdout, r.stderr


def _cli_answer(step: str, rc: int, out: str, err: str) -> dict:
    """The JSON answer of a child's step, or the VerbError it refused with (its `[status] text` line, else a 502 that says what the child printed)."""
    if rc == 0:
        try:
            got = json.loads(out)
        except ValueError:
            got = None
        if isinstance(got, dict):
            return got
        raise VerbError(502, f"{step}: the other board's tool answered with no JSON ({out.strip()[:160]!r})")
    m = re.search(r"\[(\d{3})\] (.*)", err or "")
    if m:
        raise VerbError(int(m.group(1)), m.group(2).strip())
    raise VerbError(502, f"{step}: the other board's tool failed (exit {rc}): {((err or '').strip().splitlines() or [''])[-1][:200]}")


def _record_agents(store: Path | None, pid: str) -> dict | None:
    """The `agents` map of project `pid` in the record file of `store`, read straight from the file (the read-back of a move); None when the file, the project or the map is not there or cannot be read."""
    try:
        sec = json.loads((Path(store) / _boards.RECORD_FILE).read_text(encoding="utf-8")).get(_boards.RECORD_SECTION, {})
        ag = sec[pid].get("agents")
        return ag if isinstance(ag, dict) else None
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return None


def _hand(config: str, *args: str, on_copy: bool = False) -> str:
    """A verb to run by hand on the board of `config`, in backticks, as a shell reads it from any folder. `on_copy` (the call names a copy with --store, --brain or --state): the step is named and no command is printed, since a copy option
    replaces only what it names (and none reaches the pages of a gbrain instance), so a command run from here could write a live page or the live roster."""
    if on_copy:
        return f"`{' '.join(a or chr(34) * 2 for a in args)}` (no command is printed on a copy)"
    return f"`{shlex.join(['project.py', '--board', os.path.abspath(os.path.expanduser(config)), *args])}`"


@contextlib.contextmanager
def _move_lock() -> Any:
    """One move of an agent off this board at a time (`<state>/agent-move.lock`, never waited for: a second move is refused 409). It is held across both boards' writes; the record locks are held only by each write, one board at a time,
    so two moves in opposite directions never wait on each other's record."""
    lk = _cfg.state("agent-move.lock")
    lk.parent.mkdir(parents=True, exist_ok=True)
    with open(lk, "w") as f:
        try:
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise VerbError(409, "another move of an agent off this board is running: try again when it has finished") from None
        try:
            yield
        finally:
            fcntl.flock(f, fcntl.LOCK_UN)


def agent_move(project: str, name: str, to_project: str, *, to_config: str = "", by: str = "", io: Any = None, now: str | None = None, dry: bool = False, pages: dict | None = None,
               runner: Callable[[str, list[str]], tuple[int, str, str]] | None = None, on_copy: bool = False) -> dict:
    """Move an agent's entry from `project` of this board to `to_project` of the board whose stackshot.toml is `to_config` ("" or this board's own: another project of this board): the same name, front flag, mandate line, role and surface,
    and no entry left on the source. The name is what the chat link, the history and the move lists key on, so none of them changes; only the board the roster answers for it does.
    The target is written first (agent_add, as the target board's own tool runs it, with this board's listing of the name no clash: `moving_from`), then the entry is taken off the source (agent_retire: the keeper mark and the sub-page marks
    follow as a retire moves them; the archive rule is NOT applied: a source left with no agent says so in `lines`). A step on another board runs as that board's `tools/project.py` child (`runner`, default project_cli: a process holds one board's
    config and record lock), which takes that board's record lock around its write; this board's record lock is taken by its own write; `_move_lock` serializes moves off this board. If the source step fails after the target was written, the target's add is
    taken off again (no archive rule) and the refusal says so; if that undo fails too the 502 names both boards and the exact command that finishes it. Both records are read back from their files. A dry run runs every refusal of both steps and writes nothing.
    `on_copy` (the CLI was given --store/--brain/--state): a step to finish by hand is named with no command (_hand).
    Refused: a move to the project the agent is on (409), an agent not listed on the source (404), a project that does not exist on either side (404), a name the target already lists (409), a name a third board lists (409), an agent a board field names (front, audit_agent, builder, front_agent: 409, take the field off first),
    the target's own refusals of agent_add (door, role, surface; 400/409).
    → {project, key, changed, dry, moved, name, front, mandate, role, surface, from: {project, key}, to: {project, key, config}, readback, lines}."""
    name = str(name or "").strip()
    to_project = str(to_project or "").strip()
    if not name or not to_project:
        raise VerbError(400, "the agent's name and the target project are required")
    local = _same_config(to_config, "")
    runner = runner or project_cli
    own_cfg = str(_cfg.PATH)

    def read(ctx: Ctx) -> dict:
        pid = ctx.pid_of(project)
        if not pid:
            raise VerbError(404, f"no project {project!r}: an id (prj_<8 hex>), a page key or a name")
        e = ctx.entry(pid)
        ag = ctx.agents(pid)
        have = _find(ag, name)
        if have is None:
            raise VerbError(404, f"{name} is not listed on {pr.page_key(e) or pid}: nothing to move")
        try:
            fields = _bf.parse(ctx.d["extra"].get(_bf.SECTION))
        except ValueError as ex:
            raise VerbError(409, f"the record's board section is damaged ({ex}): fix it by hand first") from None
        named = []
        for k in (*_bf.FIELDS, _bf.FRONT_AGENT):
            v = fields.get(k)
            if str((v.get("name") if isinstance(v, dict) else v) or "").casefold() == have.casefold():
                named.append(k)
        if named:          # front_agent first: the front cannot be taken off while it is stored
            offs = " then ".join(_hand(own_cfg, 'board-set', k, '', on_copy=on_copy) for k in sorted(named, key=lambda k: k != _bf.FRONT_AGENT))
            raise VerbError(409, f"{have} is named by the board's own {', '.join(named)}: take the field off first ({offs}), a board field stays with its board")
        cur = ag[have]
        return {"pid": pid, "key": pr.page_key(e) or pid, "name": have, "front": pr.agent_is_front(cur), "mandate": str(cur.get("mandate_line", "")), "role": str(cur.get("role") or ""),
                "surface": pr.surface_of(cur), "left": len(ag) - 1}

    pages = pages if pages is not None else preread(project, io)
    src = txn(read, dry=True, pages=pages)[0]
    front, mandate, surface = src["front"], src["mandate"], src["surface"]
    role = "" if front else src["role"]

    def target(verb: str, dry_run: bool) -> dict:
        """agent-add (verb "add") or agent-retire (verb "retire") on the target board → its answer."""
        if local:
            if verb == "add":
                return agent_add(to_project, src["name"], front, mandate, surface="" if surface == pr.DEFAULT_SURFACE else surface, role=role, by=by, io=io, now=now, dry=dry_run)
            return agent_retire(to_project, src["name"], by=by, io=io, now=now, dry=dry_run)
        args = ["--by", by or "cli"] + (["--dry-run"] if dry_run else [])
        if verb == "add":
            args += ["agent-add", to_project, src["name"], "--front" if front else "--back", f"--mandate={mandate}", "--moving-from", own_cfg]
            args += ([f"--surface={surface}"] if surface != pr.DEFAULT_SURFACE else []) + ([f"--role={role}"] if role else [])
        else:
            args += ["agent-retire", to_project, src["name"], "--no-archive"]
        try:
            rc, out, err = runner(to_config, args)
        except (subprocess.TimeoutExpired, OSError) as ex:
            raise VerbError(502, f"the target board did not answer ({type(ex).__name__}: {str(ex)[:120]}): {src['name']} may or may not be listed there now; see {_hand(to_config or own_cfg, 'show', to_project)}") from None
        return _cli_answer(f"agent-{verb} on the target board", rc, out, err)

    plan = target("add", True)                                   # every refusal of the target's add, before anything is written
    if local and plan.get("project") == src["pid"]:              # before the next refusal: its command would take the agent off the only project that lists it
        raise VerbError(409, f"{src['name']} is already on {src['key']}: the source and the target are one project, so there is nothing to move")
    if not plan.get("changed"):
        raise VerbError(409, f"{src['name']} is already listed on {plan.get('key') or to_project} with this front flag and mandate line: nothing to add there; if an earlier move stopped half way, take it off the source with {_hand(own_cfg, 'agent-retire', src['key'], src['name'], '--no-archive', on_copy=on_copy)}")
    to_where = {"project": plan.get("project", ""), "key": plan.get("key", ""), "config": to_config or own_cfg}
    retire_plan = agent_retire(project, name, by=by, io=io, now=now, dry=True, pages=pages)       # and of the source's retire
    lines = [f"{src['name']} ({'front' if front else 'background'}{', ' + role if role else ''}{', ' + surface if surface != pr.DEFAULT_SURFACE else ''}): {src['key']} -> {to_where['key'] or to_project}"] + list(retire_plan.get("lines") or [])
    if src["left"] == 0:
        lines.append(f"{src['key']} has no agent left: it stays as it is (the archive rule is not applied by a move); archive it with {_hand(own_cfg, 'archive', src['key'], on_copy=on_copy)} if it is done")
    result = {"project": src["pid"], "key": src["key"], "dry": dry, "moved": False, "changed": False, "name": src["name"], "front": front, "mandate": mandate, "role": role, "surface": surface,
              "from": {"project": src["pid"], "key": src["key"]}, "to": to_where, "readback": {}, "lines": lines}
    if dry:
        return {**result, "changed": True, "lines": ["dry run: nothing was written", *lines]}
    with _move_lock():
        added = target("add", False)                              # the first write: the target
        to_where.update({"project": added.get("project", to_where["project"]), "key": added.get("key", to_where["key"])})
        gone: dict = {}
        try:
            gone = agent_retire(project, name, by=by, io=io, now=now, pages=pages)                     # the second: the source
            failure: Exception | None = None
        except Exception as ex:  # noqa: BLE001 — whatever the second write did, the first is undone or the answer says what stands
            failure = ex
        listed = any(k.casefold() == src["name"].casefold() for k in (_record_agents(_cfg.path("paths", "store"), src["pid"]) or {}))
        if failure is not None and not listed:               # the source's record was written before the step failed (its page mirror, say): the move stands, and the answer says what failed
            gone = {"warning": f"the source step failed after its record was written ({failure.message if isinstance(failure, VerbError) else type(failure).__name__ + ': ' + str(failure)[:160]}); the record is right"}
            failure = None
        if failure is None and listed:
            failure = VerbError(409, f"{src['name']} is still listed on {src['key']} after its retire ({gone.get('result')})")
        if failure is not None:
            why = failure.message if isinstance(failure, VerbError) else f"{type(failure).__name__}: {str(failure)[:200]}"
            try:
                target("retire", False)
            except Exception as ux:  # noqa: BLE001
                uwhy = ux.message if isinstance(ux, VerbError) else f"{type(ux).__name__}: {str(ux)[:200]}"
                raise VerbError(502, f"{src['name']} is listed on BOTH boards: the target {to_where['key']} was written, the source {src['key']} was not changed ({why}), and taking the target's add off failed ({uwhy}); "
                                     f"finish by hand: {_hand(to_config or own_cfg, 'agent-retire', to_where['key'] or to_project, src['name'], '--no-archive', on_copy=on_copy)} (undo) or {_hand(own_cfg, 'agent-retire', src['key'], src['name'], '--no-archive', on_copy=on_copy)} (complete the move)") from None
            raise VerbError(failure.status if isinstance(failure, VerbError) else 500, f"{why}; {MOVE_UNDO_WORDS}: nothing changed on either board") from None
    tstore = _boards.store_of_config(to_config) if not local else _cfg.path("paths", "store")
    tag, sag = _record_agents(tstore, to_where["project"]) or {}, _record_agents(_cfg.path("paths", "store"), src["pid"]) or {}
    t = next((v for k, v in tag.items() if k.casefold() == src["name"].casefold()), None)
    tkey = next((k for k in tag if k.casefold() == src["name"].casefold()), "")
    tok = bool(t) and tkey == src["name"] and pr.agent_is_front(t) == front and _norm_m(t.get("mandate_line", "")) == _norm_m(mandate) and (front or str(t.get("role") or "") == src["role"]) and pr.surface_of(t) == surface
    sok = not any(k.casefold() == src["name"].casefold() for k in sag)
    readback = {"target": "ok" if tok else f"{src['name']} on {to_where['key']} reads back differently from what was written", "source": "ok" if sok else f"{src['name']} is still listed on {src['key']}"}
    if not (tok and sok):
        raise VerbError(502, f"the move was written but the read-back differs (target: {readback['target']}; source: {readback['source']}); look at both records before running anything again")
    warn = "; ".join(w for w in (added.get("warning", ""), gone.get("warning", "")) if w)
    return {**result, "changed": True, "moved": True, "readback": readback, "mirror": gone.get("mirror") or {}, **({"warning": warn} if warn else {}),
            "lines": [*lines, f"read back: target {readback['target']}, source {readback['source']}", f"pages: source {(gone.get('mirror') or {}).get('state', '-')}, target {(added.get('mirror') or {}).get('state', '-')}"]}


def _follow_board_fields(ctx: Ctx, old: str, new: str) -> list[str]:
    """The agent `old` is `new` now: the board's fields that name it (front, audit_agent, builder, and the name of front_agent, which is the front's own entry and moves with `front`) follow, in the
    record's `board` section, in place. → the fields changed, in the section's order. A name is compared without case; a field naming another agent is not touched. A damaged section is left as it is and told in
    the warning (board-set refuses it the same way): the rename itself goes on. The roster's `fields` and what reads them are rebuilt from this section by the sync that follows the verb."""
    sec = ctx.d["extra"].get(_bf.SECTION)
    if not sec:
        return []
    try:
        cur = _bf.parse(sec)
    except ValueError as e:
        ctx.warn = (ctx.warn + "; " if ctx.warn else "") + f"the record's board section is damaged ({e}): it was not changed, so a field naming {old} still names it"
        return []
    fold = old.casefold()
    new_sec = copy.deepcopy(cur); done: list[str] = []
    for k in (*_bf.FIELDS, _bf.FRONT_AGENT):
        v = cur.get(k)
        if k == _bf.FRONT_AGENT and isinstance(v, dict) and str(v.get("name") or "").casefold() == fold:
            new_sec[k] = {**v, "name": new}; done.append(k)
        elif k != _bf.FRONT_AGENT and isinstance(v, str) and v.casefold() == fold:
            if k != _bf.FRONT:
                _door_refuse(k, new)                  # the builder or audit field would carry the front agent's name: a background place
            new_sec[k] = new; done.append(k)
    if done:
        ctx.d["extra"][_bf.SECTION] = _bf.parse(new_sec)
    return done


CHECKED_RENAME = {"ok": True, "checked": True, "renamed": False}      # the answer of a check-only `post project-agent-rename` that passed every refusal


def check_only_flag(body: dict[str, Any]) -> tuple[bool, _Refusal | None]:
    """The optional `check_only` of `post project-agent-rename` → (flag, None), or (False, the 400) when it is present and no JSON bool."""
    v = body.get("check_only", False)
    if not isinstance(v, bool):
        return False, (400, {"error": "check_only must be true or false (a JSON bool)"})
    return v, None


def agent_rename(project: str, old: str, new: str, *, by: str = "", io: Any = None, now: str | None = None, dry: bool = False, pages: dict | None = None, check: bool = False) -> dict:
    """Rename an agent's entry in place: the same place in the map, front or background, the same mandate. The page follows by its own lines only (the mirror's `rename`): the renamed agent's `agents:` key, its name as a whole word in the mandate text of an agent the page lists and the record does not, and the `agent:` line of a sub-page that names it; a page that lists such agents is not failed, the answer's mirror note says which. Refused (404) when `old` is not listed and `new` is not either; `old` gone and `new`
    listed is "already renamed"; both listed is a 409. The board's fields that name `old` (front, audit_agent, builder, the name of front_agent) are written with it, in the same write, once no project lists `old` any more; a retry of a rename takes the ones a
    rename left behind. → {project, key, changed, entry, mirror, result, old, new, front, mandate, [keeper], [page_marks], [board: the fields that followed]}.
    `check`: runs the same transaction (every refusal of the verb, the same VerbError) on a dry run and stops there: nothing is written, the page is not read or mirrored → {"ok": True, "checked": True, "renamed": False}."""
    old, new = str(old or "").strip(), str(new or "").strip()

    def work(ctx: Ctx) -> dict:
        pid = ctx.pid_of(project)
        if not pid:
            raise VerbError(404, f"no project {project!r}: an id (prj_<8 hex>), a page key or a name")
        e = ctx.entry(pid)
        ag = ctx.agents(pid)
        o, n = _find(ag, old), _find(ag, new)
        top = pr.page_key(e)
        subs = sorted(k for k, r in ctx.raw.items() if top and k != top and (k.startswith(top + "/") or (isinstance(r, dict) and r.get("hub") == top)) and ctx.owner(k) == top)       # the sub-pages whose `agent:` line may name the old name: read by the mirror, after the record is written
        if o is None and n is not None:
            board = _follow_board_fields(ctx, old, n) if pr.agent_gone(ctx.raw, ctx.ents, old) else []      # a retry also takes a board field a rename left on the old name
            return {"pid": pid, "subs": subs, "result": "already renamed", "old": old, "new": n, "front": pr.agent_is_front(ag[n]), "mandate": ag[n].get("mandate_line", ""), **({"board": board} if board else {})}
        if o is None:
            raise VerbError(404, f"{old} is not listed on {pr.page_key(e) or pid}")
        if n is not None:
            raise VerbError(409, f"{new} is already listed on {pr.page_key(e) or pid}")
        why = pr.surface_problem(new, ag[o]) if pr.off_sala(ag[o]) else ""
        if why:
            raise VerbError(400, f"{o} cannot be renamed {new}: {why[len('agent ' + new + ' '):]}")
        was = _kp.effective_mark(ag, _page_row(ctx, e))            # the mark as the readers see it: a flag in the record, or only the page's `keeper:` line
        retired = e.get("status") == "archived"                    # a retired project's mark is not moved by a verb (the `keeper` verb refuses it): a flag on the entry stays with it, a page-only mark is not written
        clash = _board_clash(new)                     # the new name is a place on this board: another board's record that lists it refuses, as agent_add does
        if clash:
            raise VerbError(409, clash)
        if not pr.agent_is_front(ag[o]):
            _door_refuse("background agents", new)            # a background entry renamed to the front agent's name is a background place for it
        e["agents"] = {(new if k == o else k): v for k, v in ag.items()}
        if was == o and retired:
            ctx.warn = (ctx.warn + "; " if ctx.warn else "") + _retired_line(pr.page_key(e) or pid)
        if was == o and not retired:                               # the mark follows the new name (a record flag travels with the entry; a page-only mark is written into the record now)
            _set_mark(e["agents"], new)
            if _kp.row_mark(_page_row(ctx, e)) == o:
                ctx.warn = (ctx.warn + "; " if ctx.warn else "") + f"the page's own `keeper: {o}` line still names the old name; the record's mark rules, and the page line is for whoever edits the page to change to {new}"
        _former_agent(e, o, True); _former_agent(e, new, False)
        pend = ctx.d["pending_agents"].get(pid) or {}
        for x in [x for x in pend if str(x).casefold() == o.casefold()]:
            del pend[x]
        gone = pr.agent_gone(ctx.raw, ctx.ents, o)
        marks = pr.rename_page_marks(ctx.ents, o, new) if gone else []     # the sub-page marks that name the old name follow the agent, wherever they are held
        board = _follow_board_fields(ctx, o, new) if gone else []          # so do the board's own fields (front, audit_agent, builder): they point at the agent, and the old name is no agent now
        return {"pid": pid, "subs": subs, "result": "renamed", "old": o, "new": new, "front": pr.agent_is_front(ag[o]), "mandate": ag[o].get("mandate_line", ""), **({"keeper": {"from": o, "to": new}} if was == o and not retired else {}),
                **({"page_marks": {"renamed": marks}} if marks else {}), **({"board": board} if board else {})}

    pages = pages if pages is not None else preread(project, io)
    out, ents, changed = txn(work, by=by, now=now, dry=dry or check, pages=pages)
    if check:
        return CHECKED_RENAME
    return _finish(out["pid"], ents, changed, dry, io, warn=out.get("warning", ""), extra={k: out[k] for k in ("result", "old", "new", "front", "mandate", "keeper", "page_marks", "board") if k in out}, by=by, drop=(out["old"],), rename=(out["old"], out["new"], out.get("subs") or []))


def _roles_moved(reg: dict, before: dict, after: dict) -> list[dict]:
    """The sessions whose roles.json entry differs between the project entries `before` and `after` laid over the page registry `reg`: [{session, from, to}] (a missing entry is None), sorted by name.
    Reads the same function the roles file is written from (anchors.file_roles); [] when it cannot be read."""
    try:
        from stackshot.anchors import anchors as _anc
        a = _anc.file_roles(pr.apply(reg, before)); b = _anc.file_roles(pr.apply(reg, after))
        return [{"session": n, "from": a.get(n), "to": b.get(n)} for n in sorted(set(a) | set(b)) if a.get(n) != b.get(n)]
    except Exception:  # noqa: BLE001
        return []


def keeper(project: str, agent: str, *, apply: bool = False, by: str = "", io: Any = None, now: str | None = None, run_dir: Any = None, pages: dict | None = None) -> dict:
    """Move the project's keeper mark to the listed agent `agent`: the flag leaves the agent that has it and goes on this one (a project has one mark, so this moves it and never adds one; a record that
    holds two flags comes out with one). A dry run unless `apply`: it writes nothing and says the old mark, the new mark (and where each comes from: the record's flag, the page's `keeper:` line or the derivation),
    and the sessions whose roles.json entry would move. With `apply` the record is written, and an undo file is kept the way `restore` keeps one (`restore --undo FILE --apply` takes the change back). The record only: the page mirror is never run (the mark is no
    mirrored line, and a page whose mirrored lines drifted from the record is left as it is), so `mirror` answers state "skipped".
    Refused: 404 an agent the record does not list (or a project it does not know), 409 a retired project, 400 a sub-page's key. An agent that is the mark already changes nothing.
    → {project, key, changed, dry, entry, mirror, name, old, new, old_source, new_source, roles, undo, lines}."""
    undo = {"pid": "", "run_dir": run_dir}

    def work(ctx: Ctx) -> dict:
        ctx.refuse_sub_key(project)
        pid = ctx.pid_of(project)
        if not pid:
            raise VerbError(404, f"no project {project!r}: an id (prj_<8 hex>), a page key or a name")
        undo["pid"] = pid
        e = ctx.entry(pid)
        key = pr.page_key(e)
        if e.get("status") == "archived":
            raise VerbError(409, f"{key or pid} is a retired project: its keeper is not moved (reopen it first)")
        ag = ctx.agents(pid)
        have = _find(ag, agent)
        if have is None:
            raise VerbError(404, f"{agent} is not listed on {key or pid}: the keeper mark goes on an agent the record lists ({', '.join(ag) or 'none listed'})")
        if pr.off_sala(ag[have]):
            raise VerbError(400, f"{have} is a {pr.surface_of(ag[have])} agent of {key or pid}: the keeper is a sala session, so the mark does not go on it")
        row = _page_row(ctx, e)
        old = _kp.effective_mark(ag, row)
        before = copy.deepcopy(ctx.ents)
        reg0 = pr.apply(ctx.raw, before)
        f0 = _kp.fields(key, reg0) if key else {}
        flagged = [n for n, a in ag.items() if isinstance(a, dict) and a.get(_kp.KEY) is True]
        loose = [n for n, a in ag.items() if isinstance(a, dict) and _kp.KEY in a and a[_kp.KEY] is not None and a[_kp.KEY] is not False and a[_kp.KEY] is not True and n != have]   # a flag that is neither true nor false on another agent: ignored by the reader, still repaired here
        if old == have and flagged == [have] and not loose:
            return {"pid": pid, "name": have, "old": old, "new": have, "old_source": f0.get("keeper_source", ""), "new_source": f0.get("keeper_source", ""), "roles": [], "same": True}
        e["agents"] = copy.deepcopy(ag)
        _set_mark(e["agents"], have)
        reg1 = pr.apply(ctx.raw, ctx.ents)
        f1 = _kp.fields(key, reg1) if key else {}
        pm = _kp.row_mark(row)
        if pm and pm != have:
            ctx.warn = (ctx.warn + "; " if ctx.warn else "") + f"the page's own `keeper: {pm}` line still names another agent; the record's mark rules, and the page line is for whoever edits the page to change"
        cleared = [n for n in flagged if n != have] + loose
        return {"pid": pid, "name": have, "old": old, "new": have, "old_source": f0.get("keeper_source", ""), "new_source": f1.get("keeper_source", ""), "roles": _roles_moved(ctx.raw, before, ctx.ents), "same": False,
                "derived_old": f0.get("keeper_agent", ""), "repaired": len(flagged) > 1 or bool(loose), "kept": have if have in flagged else "", "cleared": cleared}

    pages = pages if pages is not None else preread(project, io)
    out, ents, changed = txn(work, by=by, now=now, dry=not apply, pages=pages, undo=undo if apply else None)
    old, new = out["old"], out["new"]
    shown = lambda who, src: f"{who} ({src})" if who and src else (who or "none")
    lines = [("" if apply else "dry run: ") + f"keeper of {out['pid']}: {shown(old or out.get('derived_old') or '', 'the mark' if old else ('derived' if out.get('derived_old') else ''))} -> {shown(new, 'the mark')}"]
    repaired = "" if out["same"] or not out.get("repaired") else (f"repaired {len(out['cleared']) + (1 if out['kept'] else 0)} marks to one ({'kept' if out['kept'] else 'marked'} {new}, cleared {', '.join(out['cleared'])})")
    if out["same"]:
        lines = [f"{new} is the keeper of {out['pid']} already; nothing to change"]
    else:
        if repaired:
            lines[0] = ("" if apply else "dry run: ") + f"keeper of {out['pid']}: {repaired}"
        lines += [f"roles.json: {m['session']}: {m['from']} -> {m['to']}" for m in out["roles"]] or ["roles.json: no session's entry moves"]
        lines.append(f"undo file {undo['file']}; to undo: project.py restore --undo {undo['file']} --apply" if undo.get("file") else "nothing written (add --apply)")
    extra = {k: out[k] for k in ("name", "old", "new", "old_source", "new_source", "roles", "same")} | {"undo": undo.get("file"), "lines": lines}
    res = _finish(out["pid"], ents, changed, not apply, io, warn=out.get("warning", ""), extra=extra, by=by, mirror_now=False)      # the record only: the mark is no mirrored line, so no page is read or written
    res["mirror"] = {"state": "skipped", "key": res["key"], "note": "the keeper verb writes the record only"}
    return res


def set_page(project: str, page: str, *, replace: bool = False, by: str = "", io: Any = None, now: str | None = None, dry: bool = False, run_dir: Any = None, pages: dict | None = None) -> dict:
    """Point an EXISTING project's entry at the page `page` (a key of this instance's page store, `<dir>/<slug>`, one level): the entry's `page` and the id table's row for it, nothing else. No page is made,
    copied or moved, and no page line is written (run `mirror` after if the page should carry the lines); `create` and `adopt` answer 409 on an existing project, `move-page` needs an old page, and `mirror`
    reports `none` while no pointer exists, so this is the one way to give a project a pointer it never had (or, with `replace`, another one: the old key goes to `former_keys`, as in a move).
    Refused (nothing written): 400 an empty key, a `.` or `..` segment, a backslash, a control character, a link, a key not under the board's page dirs or below another page, a sub-page's key as the project; 404 no such project; 409 the entry has another page and
    `replace` is not set, or the key is the page (or a former page, or the reserved id row of a project that has an entry) of another project, compared without regard to letter case. An id row for the key whose id has NO project entry (an orphan, e.g. left by a page moved to another brain) is dropped, with its marks and pending agents, and the answer says so (`dropped_id_row`, a `warning`, a line, also in a dry run); items stamped with that id are repaired by the project-id pass, not here. The key the entry has already changes nothing. With no dry run an undo file is kept the way
    `restore` keeps one (`restore --undo FILE --apply`), and the server's history commit of the record is a revision `restore --from-git` can read. → {project, key, changed, dry, entry, old, new, undo, lines, dropped_id_row?, warning?}."""
    key = _norm_key(page)
    if not key:
        raise VerbError(400, "set-page needs a page key: " + " or ".join(d + "/<slug>" for d in _cfg.page_dirs()))
    top, _, slug = key.partition("/")
    if "://" in key or re.search(r"\s", key) or top not in _cfg.page_dirs() or not slug or "/" in slug:
        raise VerbError(400, f"page = {' or '.join(d + '/<slug>' for d in _cfg.page_dirs())}, one level (a key of this instance's page store, never a link or a page below another page): got {str(page)[:80]!r}")
    if "\\" in key or any(ord(c) < 32 or ord(c) == 127 for c in str(page)) or any(s in (".", "..") for s in key.split("/")):
        raise VerbError(400, f"a page key has no backslash, no control character and no `.` or `..` segment: got {str(page)[:80]!r}")
    undo = {"pid": "", "run_dir": run_dir}

    def work(ctx: Ctx) -> dict:
        ctx.refuse_sub_key(project)
        pid = ctx.pid_of(project)
        if not pid:
            raise VerbError(404, f"no project {project!r}: an id (prj_<8 hex>), a page key or a name")
        undo["pid"] = pid
        up = ctx.owner(key)
        if up:
            raise VerbError(400, f"{key} is a sub-page of {up}: a project's page is never a sub-page")
        e = ctx.entry(pid)
        raw_old = str(e.get("page") or "").strip()
        old = pr.page_key(e)
        if old == key:
            return {"pid": pid, "old": raw_old, "same": True}
        held = pr.by_page(ctx.ents).get(key)
        if held and held != pid:
            raise VerbError(409, f"{key} is already the page of project {held}: a page belongs to one project")
        former = pr.by_former_key(ctx.ents).get(key)
        if former and former != pid:
            raise VerbError(409, f"{key} is a former page of project {former}: that project moved away from it")
        reserved = next((i for i, k in sorted(ctx.d["ids"].items()) if k == key and i != pid), "")
        dropped = ""
        if reserved and reserved in ctx.ents:
            raise VerbError(409, f"{key} is the page of project {reserved} in the id table: a page belongs to one project")
        if reserved:                                            # an orphan row: no project entry holds this id, so nothing owns the page; drop it (and what hangs off it, as `adopt` and the sub-page drop do)
            dropped = reserved
        low = key.lower()
        clash = next((i for k, i in sorted(pr.by_page(ctx.ents).items()) if k.lower() == low and k != key and i != pid), "") \
            or next((i for k, i in sorted(pr.by_former_key(ctx.ents).items()) if k.lower() == low and k != key and i != pid), "") \
            or next((i for i, k in sorted(ctx.d["ids"].items()) if _norm_key(k).lower() == low and _norm_key(k) != key and i != pid), "")
        if clash:
            raise VerbError(409, f"{key} differs only in letter case from a page or former page of project {clash}: a page belongs to one project")
        if raw_old and not replace:
            raise VerbError(409, f"{pid} has the page {raw_old} already: --replace points it at {key} instead (the old key goes to former_keys)")
        e["page"] = key
        fk = [k for k in e.get("former_keys") or [] if _norm_key(k) != key]
        if old and old not in fk:
            fk.append(old)
        e["former_keys"] = fk
        if dropped:
            for slot in ("ids", "marks", "pending_agents"):
                ctx.d[slot].pop(dropped, None)
            ctx.warn = f"the id row {dropped} -> {key} had no project entry (an orphan row); it was dropped so {pid} could take the page. Items stamped with {dropped} are repaired by the project-id pass (tools/project_id_report.py)"
        ctx.d["ids"][pid] = key
        return {"pid": pid, "old": raw_old, "same": False, "dropped": dropped}

    pages = pages if pages is not None else preread(project, io)
    out, ents, changed = txn(work, by=by, now=now, dry=dry, pages=pages, undo=None if dry else undo)
    pid, old = out["pid"], out["old"]
    if out["same"]:
        lines = [f"{pid} points at {key} already; nothing to change"]
    else:
        lines = [("dry run: " if dry else "") + f"page of {pid}: {old or '(none)'} -> {key}"]
        if out.get("dropped"):
            lines.append(("would drop" if dry else "dropped") + f" the orphan id row {out['dropped']} -> {key} (no project entry holds that id)")
        lines.append("nothing written" if dry else (f"undo file {undo['file']}; to undo: project.py restore --undo {undo['file']} --apply" if undo.get("file") else "written"))
    e = ents.get(pid) or {}
    return {"project": pid, "key": key, "changed": changed, "dry": dry, "entry": copy.deepcopy(e), "old": old, "new": key, "undo": undo.get("file"), "lines": lines,
            **({"dropped_id_row": out["dropped"]} if out.get("dropped") else {}),
            **({"warning": out["warning"]} if out.get("warning") else {})}


def _page_holder(ctx: Ctx, key: str) -> str:
    """The id of the project whose entry holds the own mark of the sub-page `key`: the project of the nearest page above it in the key tree (the place `project_registry._lay_page_keepers` reads a mark
    from: the longest key of a project that is a whole-segment prefix of `key`), whether or not it has an entry yet (a project with none is known by the id table, and only a page that is no
    sub-page of another is one). "" when no page above it belongs to a project (a page that reaches its project only through a `hub:` line)."""
    cur, ids = pr.by_page(ctx.ents), ctx.key_ids()
    cands = {t: i for t, i in ids.items() if t not in cur and i not in ctx.ents and "/" in t and key.startswith(t + "/") and not ctx.owner(t)}
    cands.update({t: i for t, i in cur.items() if "/" in t and key.startswith(t + "/")})
    return cands[max(cands, key=len)] if cands else ""


def _page_target(ctx: Ctx, key: str) -> str:
    """The id of the project that holds the mark of the sub-page `key`, after the refusals that say why `key` cannot be marked: 400 a project's own page (its mark moves with `keeper`) and a page
    the layer would not read a mark for (a `keeper:` line of its own, a page reached only through `hub:`), 404 a key that is no page under any project."""
    up = ctx.owner(key) if key else ""
    if not up:
        if key and ctx.pid_of(key):
            raise VerbError(400, f"{key} is a project's own page, not a sub-page: its keeper mark is moved with `keeper`, never with `page-keeper`")
        raise VerbError(404, f"{key or 'an empty key'} is no sub-page of any project the record or the registry knows: nothing was changed")
    row = ctx.raw.get(key)
    if not isinstance(row, dict):
        raise VerbError(404, f"{key} is no page the registry knows (it would sit under {up}): nothing was changed")
    pid = _page_holder(ctx, key)
    if not pid:
        raise VerbError(400, f"{key} reaches {up} through a `hub:` line, not by its place in the key tree; a sub-page's mark is held for a page placed below its project's page, so it cannot be marked")
    if row.get("role") == _kp.MARK:
        raise VerbError(400, f"{key} has a `keeper:` line of its own, which rules; edit the page to change it")
    return pid


def page_holder(key: str) -> str:
    """The id of the project `page_keeper` would write for the sub-page `key`: "" when the record does not read; a VerbError when the verb refuses the key itself. Writes nothing."""
    try:
        return txn(lambda c: _page_target(c, _norm_key(key)), dry=True)[0]
    except ValueError:
        return ""


def _page_answer_problem(k: str, name: str, reg1: dict) -> str:
    """"" when the registry `reg1` (the page rows with the entries laid over them) answers for the sub-page `k` what the call asked for, else what it answers instead. A set asks for `name` as the page's
    keeper by its own mark; a hand-back asks that the page reads no mark of its own."""
    row = reg1.get(k) if isinstance(reg1.get(k), dict) else {}
    f1 = _kp.fields(k, reg1)
    who, src = f1.get("keeper_agent", ""), f1.get("keeper_source", "")
    shown = f"{who} ({_SRC_WORDS.get(src, src)})" if who and src else (who or "no keeper")
    if name:
        return "" if who == name and src == "mark" else f"would answer {shown} for it, not {name} (the mark)"
    if row.get(_kp.PAGE_MARK) is True:
        return f"would still read a mark of its own on it ({shown})"
    return ""


def _page_why(reg1: dict, top: str, k: str) -> str:
    """Why the layer does not read a mark of `k` held on the entry of the project whose page is `top`: the line it said on that project's row, else that the page is not in the registry. "" when it says nothing."""
    said = [str(x) for x in ((reg1.get(top) or {}).get("keeper_problems") or []) if str(x).startswith(f"page keeper of {k}:")]
    if said:
        return said[0]
    return "" if top in reg1 else f"{top} is no page the registry holds, so the marks on the entry of that project are not read"


def page_keeper(page_keys: list[str], agent: str, *, apply: bool = False, by: str = "", io: Any = None, now: str | None = None, run_dir: Any = None, pages: dict | None = None) -> dict:
    """Set the own keeper mark of each sub-page in `page_keys` to the agent `agent`: `page_keepers[<page key>] = <agent>` on the record entry of the project the page sits under (keeper.py,
    project_registry._lay_page_keepers). The agent is one some project lists as a sala session (its own map or another project's), spelled as it is listed; an empty `agent` clears each page's own mark, so it follows the keeper above it. A dry run unless `apply`: nothing is written, and the answer says each page's old and new keeper. With `apply` the record is written in one change, and an undo file is kept the way
    `restore` keeps one (`restore --undo FILE --apply` takes the change back). The record only: no page is read or written, so `mirror` answers state "skipped".
    The stored keys of an entry's marks are read the way the registry reads them (a key with a slash at its end, or `.md`, is the page it names): every stored key of a page is replaced by one under the page's key.
    All the keys are read before anything is written, and one bad key refuses the whole call: 400 a project's own page (`keeper` moves its mark), a page that has a `keeper:` line of
    its own, or one reached only through a `hub:` line; 404 a key that is no page under a project, or an agent no project lists as a sala session; 400 an agent that is not a sala session; 409 a
    retired project. The new record is read back before anything is written: when the registry would not answer for a page what the call asked (a mark it ignores, as when the page of the entry that holds the
    mark is not in the registry), the whole call is refused with 400 naming the page and what the registry would answer instead. A page that has the mark asked for, under its own key, changes nothing, and a
    call that changes nothing writes no file and makes no entry. The keys may sit under different projects: each is held on the entry of its own.
    → {project, key, changed, dry, entry, mirror, name, projects, pages, roles, same, undo, lines}, `project`, `key` and `entry` those of the first project (`projects` lists them all), and per page
    {key, project, holder, old, new, old_source, new_source, old_mark, new_mark, same}: `old` and `new` the page's keeper as a reader sees it, `old_mark` and `new_mark` the record's own mark of the page
    (None: none)."""
    keys = list(dict.fromkeys(_norm_key(k) for k in (page_keys or []) if str(k or "").strip()))
    if not keys:
        raise VerbError(400, "name at least one sub-page key")
    if not isinstance(agent, str):
        raise VerbError(400, "agent = the name of a listed agent, or an empty name to hand the pages back to the keeper above")
    agent = " ".join(agent.split())
    undo = {"pid": "", "run_dir": run_dir}

    def targets(ctx: Ctx) -> dict:
        return {k: _page_target(ctx, k) for k in keys}       # makes no entry: the holders that have none are the ones `_entryless_key` names, whose pages are read before the lock

    def work(ctx: Ctx) -> dict:
        held = targets(ctx)                                   # every key is read before any entry changes: one bad key refuses the whole call
        saved = copy.deepcopy((ctx.d["ids"], ctx.d["pending_agents"], ctx.d["marks"], ctx.ents))
        for pid in dict.fromkeys(held.values()):
            e = ctx.entry(pid)
            if e.get("status") == "archived":
                raise VerbError(409, f"{pr.page_key(e) or pid} is a retired project: the keeper of its pages is not moved (reopen it first)")
        name = ""
        if agent:
            ov = pr.apply(ctx.raw, ctx.ents)
            sala, anyone = pr._listed_agents(ov, ctx.ents, True), pr._listed_agents(ov, ctx.ents)
            name = agent if agent in sala else next((n for n in sorted(sala) if n.casefold() == agent.casefold()), "")
            if not name:
                have = next((n for n in sorted(anyone) if n.casefold() == agent.casefold()), "")
                if have:
                    raise VerbError(400, f"{have} is listed only as an agent that is not a sala session (a Slack agent): the keeper of a page is a sala session, so the mark does not go on it")
                shown = sorted(sala)
                raise VerbError(404, f"{agent} is not an agent any project lists: the mark of a page goes on an agent the record lists ({', '.join(shown[:30]) or 'none listed'}{f', and {len(shown) - 30} more' if len(shown) > 30 else ''})")
        before = copy.deepcopy(ctx.ents)
        reg0 = pr.apply(ctx.raw, before)
        rows, f0 = [], {k: _kp.fields(k, reg0) for k in keys}
        for k in keys:
            e = ctx.ents[held[k]]
            marks = e.get(_kp.PAGES) if isinstance(e.get(_kp.PAGES), dict) else {}
            stored = sorted(sk for sk in marks if _norm_key(sk) == k)         # the registry reads every stored key as the page it names: all of them are this page's
            was = marks[stored[0]] if stored else None                          # the first of them rules (the keys are read in order, and a second mark of a page is ignored)
            want = name if name else None                                       # no name: the page's own mark goes, and it follows the keeper above it
            same = [marks[sk] for sk in stored] == ([] if want is None else [want]) and stored in ([], [k])
            if not same:
                marks = dict(marks)
                if stored == [k] and want is not None:
                    marks[k] = want                                             # the one stored key is the page's own key: overwritten where it stands
                else:
                    for sk in stored:
                        del marks[sk]
                    if want is not None:
                        marks[k] = want
                if marks:
                    e[_kp.PAGES] = marks
                else:
                    e.pop(_kp.PAGES, None)
            rows.append({"key": k, "project": held[k], "holder": pr.page_key(e), "old_mark": was, "new_mark": want, "same": same})
        reg1 = pr.apply(ctx.raw, ctx.ents)
        for r in rows:
            k = r["key"]
            f1 = _kp.fields(k, reg1)
            r.update(old=f0[k].get("keeper_agent", ""), old_source=f0[k].get("keeper_source", ""), new=f1.get("keeper_agent", ""), new_source=f1.get("keeper_source", ""))
            bad = _page_answer_problem(k, name, reg1)
            if bad:
                why = _page_why(reg1, r["holder"], k)
                raise VerbError(400, f"{k}: the registry {bad}{f'; {why}' if why else ''}; nothing was changed")
        owners = sorted(dict.fromkeys(held.values()))
        shown_ents = {p: copy.deepcopy(ctx.ents[p]) for p in owners}
        roles = _roles_moved(ctx.raw, before, ctx.ents)
        same_all = all(r["same"] for r in rows)
        if same_all:                                          # nothing to change: not even an entry a holder had none of is kept, so nothing is written
            for slot, was_ in zip(("ids", "pending_agents", "marks"), saved[:3]):
                ctx.d[slot].clear(); ctx.d[slot].update(was_)
            ctx.ents.clear(); ctx.ents.update(saved[3])
        undo["pid"] = owners[0] if len(owners) == 1 else ""
        undo["mode"] = "project" if len(owners) == 1 else "record"           # a change to several entries is taken back whole, as a pass over the whole record is
        return {"pid": owners[0], "owners": owners, "name": name, "pages": rows, "roles": roles, "same": same_all, "shown": shown_ents}

    if pages is None:
        pages = {}
        try:
            for kk in dict.fromkeys(txn(lambda c: [_entryless_key(c, h) for h in dict.fromkeys(targets(c).values())], dry=True)[0]):
                pages.update(preread(kk, io) if kk else {})
        except (VerbError, ValueError):                       # the transaction below tells it: a bad key is refused there
            pages = {}
    out, ents, changed = txn(work, by=by, now=now, dry=not apply, pages=pages, undo=undo if apply else None)
    ents = {**ents, **{p: e for p, e in out["shown"].items() if p not in ents}}       # a call that changed nothing still names the entries of its projects
    shown = lambda who, src: f"{who} ({_SRC_WORDS.get(src, src)})" if who and src else (who or "none")
    head = "" if apply else "dry run: "
    lines = []
    for r in out["pages"]:
        if r["same"]:
            lines.append(f"{r['key']}: " + (f"{out['name']} is its keeper mark already" if out["name"] else "it follows the keeper above it already") + "; nothing to change")
        else:
            lines.append(head + f"keeper of {r['key']}: {shown(r['old'], r['old_source'])} -> {shown(r['new'], r['new_source'])}")
    if not out["same"]:
        lines += [f"roles.json: {m['session']}: {m['from']} -> {m['to']}" for m in out["roles"]] or ["roles.json: no session's entry moves"]
        lines.append(f"undo file {undo['file']}; to undo: project.py restore --undo {undo['file']} --apply" if undo.get("file") else "nothing written (add --apply)")
    extra = {"name": out["name"], "projects": [{"project": p, "key": pr.page_key(ents.get(p) or {})} for p in out["owners"]], "pages": out["pages"], "roles": out["roles"], "same": out["same"],
             "undo": undo.get("file"), "lines": lines}
    res = _finish(out["pid"], ents, changed, not apply, io, warn=out.get("warning", ""), extra=extra, by=by, mirror_now=False)      # the record only: no page is read or written
    res["mirror"] = {"state": "skipped", "key": res["key"], "note": "the page-keeper verb writes the record only"}
    return res


# ---- the page moves
def default_runner(args: list[str]) -> tuple[int, str]:
    """rename_page.py, run as the command it is (the gbrain CLI is on the server box) → (exit code, its output)."""
    r = subprocess.run([sys.executable, _paths.program("projects", "rename_page"), *args], capture_output=True, text=True, timeout=1800)
    return r.returncode, (r.stdout or "") + (r.stderr or "")


def _stubbed(out: str, old: str) -> list[str]:
    """The pages rename_page.py's output says are stubbed or were redirects already ("stub OLD → NEW" and "skip OLD: already a redirect" lines), limited to `old` and the pages under it."""
    got = [a or b for a, b in re.findall(r"(?m)^(?:stub (\S+) \S+ \S+|skip (\S+): already a redirect)\s*$", out)]
    return [x for x in got if x == old or x.startswith(old + "/")]


def _stub_done(out: str, old: str, fulls: list) -> bool:
    """True when a stub run that exited non-zero had done the whole stub: the top page is stubbed, every line that says FAIL is about the project id move (rename_page.py's last step, which the
    record here repairs), and every page the earlier plan or copy step listed is stubbed or was a redirect already."""
    done = set(_stubbed(out, old))
    if old not in done:
        return False
    if any(ln.strip().startswith("FAIL") and not ln.strip().startswith("FAIL project id of") for ln in out.splitlines()):
        return False
    listed = {m.group(1) for ph, o in fulls if ph in ("plan", "copy") for m in re.finditer(r"(?m)^(?:plan|copy) (\S+) \S+ \S+", o)}
    return listed <= done


def move_page(project: str, new_key: str, *, by: str = "", phases: tuple = ("copy", "stub"), why: str = "", parent: str = "", no_agents_ok: bool = False,
              runner: Callable[[list[str]], tuple[int, str]] | None = None, io: Any = None, now: str | None = None, dry: bool = False, pages: dict | None = None) -> dict:
    """Move the project's page to `new_key`: runs rename_page.py for each of `phases` (plan | copy | stub; the default is copy then stub, and a stub refuses while an open item or an anchor still
    names the old key: move those, then run `phases=("stub",)`; an item that stores the project's id (metadata.project_id) is read at the new key at once, and needs no move), and when the page has moved (the stub ran) writes the record: the pointer is the new key and the old key is appended to
    `former_keys`. rename_page.py's own stub step moves the id's key and the entry's pointer in the same way; this step makes the record right whatever that step did (it does nothing twice). The page
    mirror runs at the new key. A dry run runs only `plan`. → {project, key, changed, moved, steps, mirror}; a failed step is a VerbError(502) naming the step and its output.
    A page of a brain marked `shared` (the old key or the new one) is not moved: 403, with the refusal's line (brains.shared_refusal), before any step runs, a dry run included.
    Only a project's own page moves: `project` may not be a sub-page's key, and `new_key` may not be below another page or a sub-page's (400). A stub that was written but whose id move failed
    (rename_page.py exits 1 after printing "stub OLD → NEW") is not an error: the record is made right here and the answer carries a `warning`."""
    new_key = _norm_key(new_key)
    top, _, slug = new_key.partition("/")
    if top not in _cfg.page_dirs() or not slug or "/" in slug:
        raise VerbError(400, f"new page key = {' or '.join(d + '/<slug>' for d in _cfg.page_dirs())}, one level: a project's page is never below another page")
    bad = [ph for ph in phases if ph not in ("plan", "copy", "stub")]
    if bad or not phases:
        raise VerbError(400, "phases = plan | copy | stub")
    runner = runner or default_runner

    def read(ctx: Ctx) -> dict:
        ctx.refuse_sub_key(project)             # a sub-page's key would move its parent's page: decided here, in the transaction, before any entry exists
        pid = ctx.pid_of(project)
        if not pid:
            raise VerbError(404, f"no project {project!r}: an id (prj_<8 hex>), a page key or a name")
        up = ctx.owner(new_key)
        if up:
            raise VerbError(400, f"{new_key} is a sub-page of {up}: a project's page is never a sub-page")
        e = ctx.entry(pid)                      # the entry exists before the page moves, so the move has a record to change
        old = pr.page_key(e)
        if not old:
            raise VerbError(400, f"{pid} has no page of this instance's page store to move")
        other = ctx.pid_of(new_key)
        if other and other != pid and (other in ctx.ents and pr.page_key(ctx.ents[other]) == new_key):
            raise VerbError(409, f"{new_key} is already the page of project {other}")
        from stackshot.projects import brains as _brains
        for k in (old, new_key):                # rename_page.py puts and stubs through the notes CLI: a shared brain's page is moved by its own people, never by a project verb
            why = _brains.shared_refusal(k)
            if why:
                raise VerbError(403, f"the page {k} was not moved: {why}")
        return {"pid": pid, "old": old}

    pages = pages if pages is not None else preread(project, io)
    st, _e, _c = txn(read, by=by, now=now, dry=True, pages=pages) if dry else txn(read, by=by, now=now, pages=pages)
    pid, old = st["pid"], st["old"]
    if old == new_key:
        raise VerbError(400, f"{pid}'s page is {new_key} already")
    steps = []; fulls = []; warning = ""
    for ph in (("plan",) if dry else phases):
        args = [ph, f"{old}={new_key}"] + (["--why", why] if why else []) + (["--parent", parent] if parent and ph != "stub" else []) + (["--no-agents-ok"] if no_agents_ok else [])
        rc, out = runner(args)
        steps.append({"phase": ph, "rc": rc, "output": out[-2000:]}); fulls.append((ph, out))
        if rc != 0:
            last = out.strip().splitlines()[-1][:300] if out.strip() else ""
            if ph == "stub" and _stub_done(out, old, fulls):
                warning = (f"the page {old} was stubbed (it now points to {new_key}), but rename_page.py exited {rc} after that" + (f": {last}" if last else "") +
                           "; the project's record is made right by this step, and the stub step is not to be run again (the page has changed since its copy)")
                break
            top_done = old in _stubbed(out, old)
            hint = {"stub": (f"; the page {old} was stubbed, but not every page under it (see the output): run the stub step again, it skips the stubbed ones: `project move-page {project} {new_key} --phase stub`"
                             if top_done else f"; the page {old} was not stubbed. Once what the message names is fixed, run the stub step again: `project move-page {project} {new_key} --phase stub`"),
                    "copy": "; nothing was changed, so the same call can be said again"}.get(ph, "")
            raise VerbError(502, f"rename_page.py {ph} failed (exit {rc}); the record was not changed by it" + hint + (": " + last if last else ""))
    if dry or "stub" not in phases:
        return {"project": pid, "key": old, "changed": False, "dry": dry, "moved": False, "steps": steps, "mirror": {"state": "none", "key": "", "note": "the page has not moved yet"}}

    def fix(ctx: Ctx) -> dict:
        e = ctx.entry(pid)
        cur = pr.page_key(e)
        if cur != new_key:
            e["page"] = new_key
        fk = [k for k in e.get("former_keys") or [] if _norm_key(k) != new_key]
        if old not in fk:
            fk.append(old)
        e["former_keys"] = fk
        pr.rekey_page_marks(e, old, new_key)           # the sub-page marks of the entry follow the pages to their new keys
        if ctx.d["ids"].get(pid) != new_key:
            ctx.d["ids"][pid] = new_key
        return {"pid": pid}

    _o, ents, changed = txn(fix, by=by, now=now)
    warning = "; ".join(w for w in (st.get("warning"), warning) if w)
    res = _finish(pid, ents, changed, False, io, by=by, extra={"moved": True, "steps": steps, **({"warning": warning} if warning else {})})
    return res


# ----------------------------------------------------------------------------- restore from the store's history
def restore(project: str = "", *, rev: str = "", before: str = "", apply: bool = False, by: str = "", run_dir: Any = None, now: str | None = None) -> dict:
    """The record (or `project`'s entry, its id rows and its marks, merged into the current record) put back from a past revision `rev` of the store's repository, or the last one before the
    date `before`. A dry run unless `apply`: the answer says what would change and writes nothing. With `apply` the undo file is written first, then the record, through the save path and the lock
    every record writer uses. VerbError (404 no such revision or project, 409 a collision, a record being written or a store outside a repository, 422 a record that does not read), nothing written. See project_restore.py."""
    from stackshot.projects import project_restore as rs
    return rs.restore(project, rev=rev, before=before, apply=apply, by=by, run_dir=run_dir, now=now)


def restore_list(limit: int = 20, *, rev: str = "") -> dict:
    """The last `limit` revisions of the record file in the store's history, newest first, with the date and what changed in the project count."""
    from stackshot.projects import project_restore as rs
    return rs.restore_list(limit, rev=rev)


def restore_undo(path: Any, *, apply: bool = False) -> dict:
    """Take back a restore through the undo file it kept (a dry run unless `apply`)."""
    from stackshot.projects import project_restore as rs
    return rs.restore_undo(path, apply=apply)


# ----------------------------------------------------------------------------- what the server's gates read
def pageless_rec(x: Any) -> dict | None:
    """The record shape `projects.ref` gives (id, key, keeper, agents, listed, retired, ...) for a project the record says has no page, else None. `key` is "" and `pageless` is true."""
    v = pr.pageless(x)
    if not v:
        return None
    pre = [v["agent_prefix"] or v["name"]] if (v["agent_prefix"] or v["name"]) else []
    ag = {n: {"front": pr.agent_is_front(a), "role": prj.agent_role(n, a.get("role"), pre), "mandate_line": str(a.get("mandate_line") or ""), **({"surface": str(a["surface"])} if pr.off_sala(a) else {})} for n, a in v["agents"].items()}
    return {"id": v["id"], "key": "", "keeper": v["name"], "agents": ag, "title": v["title"] or v["name"], "type": v["type"], "hub": v["hub"], "scope": v["scope"] or prj.default_scope(),
            "listed": not v["archived"], "listed_by": "on_purpose", "sub_page": False, "items_30d": 0, "status": v["status"], "retired": v["archived"], "pageless": True, "agent_prefix": v["agent_prefix"]}


def pid_of(project: Any) -> str:
    """The id of the project `project` names, the way the verbs find it (an id, a page key, a bare slug, a former key, the project's name or a former name; a sub-page key names the top-level
    project that owns it): "" when it names none; the id of a sub-page is a VerbError 400. Reads the record under its lock and writes nothing."""
    try:
        return txn(lambda c: c.pid_of(project), dry=True)[0]
    except ValueError:
        return ""


def one(project: Any) -> dict | None:
    """The record shape of the project `project` (an id, a page key, a slug) names: a project with a page by projects.refs, one with none by pageless_rec; None when it names neither."""
    try:
        recs = prj.refs(project, prj.with_made(prj.registry()))
    except ValueError:
        recs = []
    if recs:
        return recs[0]
    return pageless_rec(project)


# ----------------------------------------------------------------------------- the New session form's checks
# What the form's calls (`post project`, `post project-list`, `post project-agent` and its mandate, rename and retire, `get projects`; service/projects.py) decide before and after
# they read or write: the shape of a body, who may ask, the name rules, and the words of each refusal and each answer. Nothing here reads the record, the clock, a session or
# a page: what a rule needs comes in as an argument, and a refusal is `(status, body)`, or None when the call goes on. The reads, the lock and the writes are service/projects.py's.
AGENT_ROLE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,31}")
MANDATE_CONTROL = re.compile("[\\u0000-\\u001f\\u007f-\\u009f\\ufffe\\uffff]")      # control characters: a YAML reader refuses or misreads them on the page
FIRST_AGENT_WINDOW = 3600       # seconds after a make or a re-list in which the label that did it may register the project's first agent
RENAME_NOT_FORM = ("refused: only the web form may rename an agent's entry on a page: the call must carry a pass of an approved key, "
                   "and `sender` must be that key's label or start with it and a `-`")
RETIRE_NOT_FORM = ("refused: only the web form may retire an agent: the call must carry a pass of an approved key, "
                   "and `sender` must be that key's label or start with it and a `-`")
_NAME_TEXT = "name = the session's name: letters, digits, . _ - (at most 64), starting with a letter or digit"
_MANDATE_TEXT = "mandate = one line of at most 600 characters, with no control characters"
_SENDER_TEXT = "sender = the caller's own label: one line of at most 80 characters"
_SESSION_ID_TEXT = ("refused: sender {sender!r} is a name, and a name proves nothing. Send the asking session's id: its transcript id "
                    "($CLAUDE_CODE_SESSION_ID, which Claude Code sets in every Bash command) or a cloud session's cse_ id")
_Refusal = tuple[int, dict[str, Any]]


def label_bad(s: str) -> bool:
    """A sender label that is not one line of at most 80 characters."""
    return len(s) > 80 or any(ord(c) < 32 or ord(c) == 127 for c in s)


def unwritable(e: Exception, done: str = "changed") -> str:
    """The text of a 503 when the project record cannot be read or written: `done` is what was not done ("changed", "made")."""
    return f"the project record cannot be read or written right now, nothing was {done}: {e}"


def pick_project(project: str, recs: list[dict[str, Any]]) -> tuple[dict[str, Any] | None, _Refusal | None]:
    """The one record a project reference names → (record, None), or (None, the refusal): unknown, or ambiguous between two pages."""
    if not recs:
        return None, (404, {"error": f"no project {project!r}: an id (prj_<8 hex>), a page key or a bare slug of a page in the registry"})
    if len(recs) > 1:
        return None, (400, {"error": f"{project!r} is ambiguous: it names {' and '.join(r['key'] for r in recs)}; write the full key or the id"})
    return recs[0], None


def holds_agent(rec_entry: dict[str, Any] | None, *names: str) -> bool:
    """The project record's own entry for this page lists one of `names` in its agents map (names compare case-folded)."""
    folds = {str(n).casefold() for n in names}
    return any(str(n).casefold() in folds for n in ((rec_entry or {}).get("agents") or {}))


def listing_page(key: str, entry: dict[str, Any]) -> str:
    """The page whose agents map lists the agents of the page `key` (`entry` its registry row): the page its `hub:` line names, else the top page of its key; `key` itself for a page that is no sub-page."""
    return pr._norm_key(entry.get("hub")) or "/".join(key.split("/")[:2])


def sub_page_prefixes(key: str, reg: dict[str, Any]) -> list[str]:
    """The name prefixes of the sub-pages listed on the page `key`: a name under one is a name of that page's project too, because that page's map is where it is listed."""
    return [q for k2, e2 in sorted(reg.items()) if k2 != key and isinstance(e2, dict) and listing_page(k2, e2) == key for q in prj._name_prefixes(k2, e2, reg)]


def hub_refusal(rec: dict[str, Any], entry: dict[str, Any], how: str, held: bool = False) -> _Refusal | None:
    """The agents map lives on a hub page: a sub-page, or a page with a `hub:` line, is refused with the page to use; `how` says what to do there.
    `held`: the page's own record entry lists an agent the call is about (`holds_agent`), so the map is on this page and there is nothing to send the caller to."""
    key = rec["key"]
    page = listing_page(key, entry)
    if page != key and not held:
        return 400, {"error": f"{key} is not a hub page: the agents map is kept on {page}; {how}"}
    return None


def project_prefixes(rec: dict[str, Any], entry: dict[str, Any], reg: dict[str, Any]) -> list[str]:
    """The names an agent of the project may start with, the preferred one first: the record's `agent_prefix`, else the keeper's name, for a project with no page, else the page's name, else the name of its front agents, then the page's
    slug, which stays accepted on purpose (an agent already named after it is not refused; an agent is <project>-<role>, or <board>-<role> by board_name). projects.agent_prefixes."""
    key = rec["key"]
    return [rec.get("agent_prefix") or rec["keeper"]] if rec.get("pageless") else prj.agent_prefixes(key, entry, reg, rec.get("agents"))


def board_name() -> str:
    """The name of the board that holds the projects of this record (the name the roster gives it: project_registry.own_board_name); "" when it cannot be told. An agent of any of its projects may be called after it."""
    try:
        return str(pr.own_board_name() or "").strip()
    except Exception:  # noqa: BLE001
        return ""


def legacy_board_named() -> set[str]:
    """The names (case-folded) a session may keep that are exactly its board's name: `[behind_frontdoor] legacy_board_named`, a list of text, read at each call; absent or not a list = none.
    A session that was named so before the rule `<board>-<project>` or `<board>-<role>` can still register and be renamed to itself; the list is emptied when those sessions are renamed."""
    v = _cfg.get("behind_frontdoor", "legacy_board_named")
    return {x.strip().casefold() for x in v if isinstance(x, str) and x.strip()} if isinstance(v, list) else set()


def board_form(name: str, board: str) -> bool:
    """`name` starts with `<board>-` and has at least one more character, or is exactly the board's name and on the `legacy_board_named` list."""
    if not board:
        return False
    if name.casefold() == board.casefold():
        return name.casefold() in legacy_board_named()
    return name.startswith(board + "-") and len(name) > len(board) + 1


def prefix_refusal(name: str, prefixes: list[str], where: str, board: str = "") -> _Refusal | None:
    """A name that starts with neither the project's name nor its board's name (`board`, "" for none): <project>-<role> or <board>-<role>. The board's name alone is refused, a name on `legacy_board_named` excepted. A name on `[board] name_exempt` (the recorded deviations from the rule) passes the prefix rule, as it passes the audit's."""
    if board and name.casefold() == board.casefold() and not board_form(name, board):
        return 400, {"error": f"{name!r} is the name of the board {board}, and a session is not named by its board alone: an agent of {where} is called {board}-<project> or {board}-<role> "
                              f"(or {prefixes[0]}-<role>)"}
    if not any(name.startswith(p + "-") and len(name) > len(p) + 1 for p in prefixes) and not board_form(name, board) and name.casefold() not in _boards.name_exempt():
        want = f"{prefixes[0]}-<role>" + (f" or {board}-<role> (the board's name, a dash and a project or role: {board} alone is no name)" if board else "")
        return 400, {"error": f"{name!r} does not start with the project's name or with its board's name: an agent of {where} is called {want}"}
    return None


def name_clash(name: str, key: str, pid: str, prefixes: list[str], reg: dict[str, Any], entries: dict[str, Any], pending: dict[str, Any], key_of: Callable[[str], str], board: str = "") -> str:
    """A name belongs to one project (every path, the form's too): the 409 text when another project's page map or pending list holds `name`, or when it
    starts with the longer name prefix of another project (team-alpha-docs-main under projects/alpha belongs to a project whose name is team-alpha-docs);
    "" when the name is free for the project `key` (id `pid`). The board's name (`board`) is no other project's prefix: a name that starts with it is the board's, whoever holds the project;
    a project whose own prefix is longer than the board's name still claims the names under that prefix. A sub-page listed on `key` is no other project, so its prefix claims nothing from `key`. `entries` is the project record's entries by id, `pending` the pending agents by id, `key_of` an id's page key."""
    fold = name.casefold()
    mine = [*prefixes, *([board] if board else [])]
    own_pre = {x.casefold() for x in mine}
    longest = max((len(x) for x in mine if fold.startswith(x.casefold() + "-")), default=0)
    for k2, e2 in sorted(reg.items()):
        if k2 == key or not isinstance(e2, dict): continue
        if any(str(n).casefold() == fold for n in (e2.get("agents") or {})):
            return f"{name} is already an agent of {k2}: a name belongs to one project"
        if listing_page(k2, e2) == key: continue
        for q in prj._name_prefixes(k2, e2, reg):
            if q.casefold() not in own_pre and len(q) > longest and fold.startswith(q.casefold() + "-"):
                return f"{name} starts with {q}-, the name of {k2}: an agent of {key} cannot take it; a name belongs to one project"
    for pid2, ent in entries.items():          # the record's lists: a project whose page is gone, or never was, still holds its agents
        if pid2 != pid and any(str(n).casefold() == fold for n in (ent.get("agents") or {})):
            return f"{name} is already an agent of {key_of(pid2) or pid2}: a name belongs to one project"
    for pid2, ag2 in pending.items():
        if pid2 != pid and any(str(n).casefold() == fold for n in ag2):
            return f"{name} is already registered for {key_of(pid2) or pid2}: a name belongs to one project"
    return ""


def agents_block_tail(m: dict[str, Any]) -> str:
    """What an answer adds when the page's agents block was not written (the record is right already): "" when the mirror is in a state that needs no word."""
    return ("" if m["state"] in ("none", "unchanged", "written", "would-write", "retired") else
            f" The page's agents block was not updated ({m['note']}); the record is right and the next change to this project writes the page again.")


# post project-agent ---------------------------------------------------------
def name_refusal(name: str) -> _Refusal | None:
    """A name that is not letters, digits and . _ - (at most 64), starting with a letter or digit."""
    if not NAME_RE.fullmatch(name):
        return 400, {"error": _NAME_TEXT}
    return None


def agent_fields(body: dict[str, Any]) -> tuple[tuple[str, str, str, str, str, bool] | None, _Refusal | None]:
    """The body of `post project-agent` → ((project, name, role, mandate, sender, front), None), or (None, the 400)."""
    project, name, role, mandate, sender = (str(body.get(k) or "").strip() for k in ("project", "name", "role", "mandate", "sender"))
    front = body.get("front")
    if not (project and name and role and mandate and sender) or not isinstance(front, bool):
        return None, (400, {"error": "project, name, role, mandate and sender are required, and front is true (a front agent) or false (a background agent)"})
    bad = name_refusal(name)
    if bad:
        return None, bad
    if not AGENT_ROLE.fullmatch(role):
        return None, (400, {"error": "role = the name's suffix after the project's name (main, engineer, sessions): letters, digits, . _ - (at most 32)"})
    if "\n" in mandate or "\r" in mandate or len(mandate) > 600 or MANDATE_CONTROL.search(mandate):
        return None, (400, {"error": _MANDATE_TEXT})
    return (project, name, role, mandate, sender, front), None


SLACK_ROLE = "slack"       # the role word of a Slack agent (`<project>-slack`): `post project-agent --role slack` lists a front agent with the surface slack


def agent_surface(body: dict[str, Any], role: str, front: bool) -> tuple[str, _Refusal | None]:
    """The surface of the agent `post project-agent` lists → (the surface, None), or ("", the 400). The body's `surface` is "" or absent (sala, the default), "sala" or "slack"; the role word `slack` stands for the surface
    slack when none is given, and conflicts with sala. A slack agent that is not a front agent is refused. The answer is "" for sala: a sala agent carries no surface, as before. Names and the first agent are agent_add's."""
    raw = body.get("surface")
    if raw is not None and not isinstance(raw, str):
        return "", (400, {"error": f"surface is text; {pr.SURFACE_REFUSAL}"})
    surface = (raw or "").strip()
    if role.casefold() == SLACK_ROLE:                       # `Slack` is the role word too (the name's suffix compares case-folded)
        if surface == pr.DEFAULT_SURFACE:
            return "", (400, {"error": f"the role {SLACK_ROLE} is an agent on the surface {SLACK_ROLE}, and the surface asked for is {surface}: leave the surface out, or use another role"})
        surface = surface or SLACK_ROLE
    if surface and surface not in pr.SURFACES:
        return "", (400, {"error": f"surface {surface!r} is not known; {pr.SURFACE_REFUSAL}"})
    if surface and surface != pr.DEFAULT_SURFACE and not front:
        return "", (400, {"error": f"a {surface} agent is a front agent: list it with front true (a background agent is a mover, which a {surface} agent never is)"})
    return ("" if surface == pr.DEFAULT_SURFACE else surface), None


def mark_age(mark: dict[str, Any], now: dt.datetime) -> float:
    """Seconds since the project's mark was made or renewed (`at`, else `on_purpose`) as of `now` (aware, UTC); infinite when the mark has no readable time."""
    try:
        return (now - dt.datetime.strptime(str(mark.get("at") or mark.get("on_purpose") or ""), "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=dt.timezone.utc)).total_seconds()
    except ValueError:
        return float("inf")


def label_paths(rec: dict[str, Any], mark: dict[str, Any], owed: dict[str, Any], listed_by: dict[str, Any], keeper_live: bool, sender: str, age: float) -> tuple[bool, bool]:
    """The two paths of a label as sender (see service/projects.py `_project_agent_locked`) → (first, more). `owed` is the project's pending agents, `listed_by` the agents the record
    lists with who listed each, `keeper_live` whether the fleet holds a present session of the keeper's name."""
    on_page = [n for n, a in rec["agents"].items() if not a.get("page_owed")]
    first = not rec["agents"] and not keeper_live and 0 <= age <= FIRST_AGENT_WINDOW and bool(mark.get("by")) and mark.get("by") == sender
    more = not first and bool(sender) and (bool(listed_by) and all(a.get("by") == sender for a in listed_by.values()) or (not on_page and bool(owed) and all(a.get("by") == sender for a in owed.values())))
    return first, more


def front_caller_refusal(sender: str, is_id: bool, names_get: Callable[[str, str], str], rec: dict[str, Any], named: str, action: str) -> _Refusal | None:
    """A caller that is a session, not a label: `sender` must be a session id that resolves (`names_get`, the fleet's heartbeat names) to the project's keeper (the agent it marks as its keeper, else the
    keeper its page names) or a listed front agent of the project (`named` is how an answer names it); `action` is what only they may do ("lists a new agent")."""
    if not is_id:
        return 403, {"error": _SESSION_ID_TEXT.format(sender=sender)}
    sname = names_get(sender, "")
    listed_front = sorted(n for n, a in rec["agents"].items() if a["front"] and not a.get("page_owed"))
    allowed = {rec["keeper"], *listed_front}
    allowed.discard("")
    if not sname and sender not in allowed:
        return 403, {"error": f"refused: {sender!r} is not a session in the fleet's heartbeat, so it names nobody; run this from the keeper's or a front agent's own session"}
    if not ({sender, sname} & allowed):
        shown = (rec.get("keeper_agent") or rec["keeper"]) if rec.get("keeper_source") == "split" else rec["keeper"]      # a page that follows another reads the keeper of the page it was split from; `keeper` is its own old line
        kp = f"the agent marked keeper: {rec['keeper']}" if rec.get("keeper_source") == "mark" and rec["keeper"] else (shown or "none")
        return 403, {"error": f"refused: session {sname or sender!r} is neither the keeper ({kp}) nor a front agent of {named} "
                              f"({', '.join(listed_front) or 'none'}); one of them {action}"}
    return None


def retired_refusal(rec: dict[str, Any], key: str) -> _Refusal:
    """A retired project (its page status is one of the retired words) takes no agent from a label."""
    return 403, {"error": f"{key} is retired (page status: {rec['status']}): change the page's status first"}


def hidden_refusal(key: str) -> _Refusal:
    """A hidden project (not listed) takes no agent from the New session form until it is listed again."""
    return 403, {"error": f"refused: {key} is hidden, not listed. List it again first with `client.py post project-list --key {key}`, then add the agent"}


def agent_caller_refusal(rec: dict[str, Any], key: str, form: bool, first: bool, more: bool, sender: str, is_id: bool, names_get: Callable[[str, str], str]) -> _Refusal | None:
    """Who may register an agent: a label on the first-agent or further-agents path, or the New session form (`form`, a live pass of an approved key),
    or the keeper or a front agent as a session id."""
    if (first or more or form) and rec["retired"]:        # a label is the form's word: a retired project takes no agent from it (the keeper's and a front agent's session ids still may)
        return retired_refusal(rec, key)
    if form and not rec["listed"]:
        return hidden_refusal(key)
    if first or more or form:
        if label_bad(sender):
            return 400, {"error": _SENDER_TEXT}
        return None
    return front_caller_refusal(sender, is_id, names_get, rec, key, "lists a new agent")


def listed_name_of(rec: dict[str, Any], name: str) -> str | None:
    """The name as the project's record lists it when `name` is listed there (case-folded; an agent whose page line is still owed is not listed), else None."""
    fold = name.casefold()
    return next((n for n, a in rec["agents"].items() if n.casefold() == fold and not a.get("page_owed")), None)


def listed_answer(rec: dict[str, Any], key: str, where: str, name: str, front: bool, mandate: str, surface: str = "") -> tuple[str, _Refusal | None]:
    """A name the page already lists (case-folded) → (the name as listed, the answer): the same side, mandate and surface (`surface` "" = sala) changes nothing (200), another is a 409; (name, None) when it is not listed."""
    listed_name = listed_name_of(rec, name)
    if listed_name is None:
        return name, None
    name = str(listed_name)
    cur = rec["agents"][name]
    if (cur["front"], cur["mandate_line"], str(cur.get("surface") or "")) == (front, mandate, surface):          # the role is read from the name: the one asked for is no part of "the same"
        return name, (200, {"project": rec["id"], "key": key, "agent": {name: cur}, "page_owed": False, "page_yaml": "", "note": f"{name} is already listed on {where}: nothing changed"})
    return name, (409, {"error": listed_conflict_text(name, cur, where)})


def listed_conflict_text(name: str, cur: dict[str, Any], where: str) -> str:
    """The text of a 409 for a name the page already lists (`cur` is its entry on the record, `name` as listed)."""
    return (f"{name} is already listed on {where} as {'front' if cur['front'] else 'background'}{' on ' + cur['surface'] if cur.get('surface') else ''} ({cur['role']}): {cur['mandate_line'][:120]!r}; "
            "to change its mandate line use `client.py post project-agent-mandate`; to change its side or its surface, retire it, or rename it, then list it again")


def pending_name(pending: dict[str, Any], name: str) -> str:
    """A pending entry under another spelling is the same agent: the name as the pending list spells it, else `name`."""
    fold = name.casefold()
    return next((n for n in pending if str(n).casefold() == fold), name)


def pending_refusal(pend: dict[str, Any], sender: str, name: str, where: str, front: bool, role: str, mandate: str) -> _Refusal | None:
    """A pending entry another session registered, as something else: only that session changes it."""
    if pend and pend.get("by") != sender and (pend.get("front"), pend.get("role"), pend.get("mandate_line")) != (front, role, mandate):
        return 409, {"error": pending_conflict_text(pend, name, where)}
    return None


def pending_conflict_text(pend: dict[str, Any], name: str, where: str) -> str:
    """The text of a 409 for a name a pending entry holds (`pend` is that entry): another session registered it."""
    return (f"{name} was already registered for {where} by another session ({pend.get('by') or 'unknown'}) as "
            f"{'front' if pend.get('front') else 'background'} ({pend.get('role')}): {str(pend.get('mandate_line'))[:120]!r}; "
            "only that session changes it")


# get agent-name ---------------------------------------------------------------
NAME_CODES = ("ok", "format", "prefix", "clash", "listed", "pending", "hub", "hidden", "retired")      # what `get agent-name` tells for a name: ok, or the check that refuses it
NAME_LIMIT = 20                                                                                          # the names one `get agent-name` call may ask about


def name_params(params: dict[str, str]) -> tuple[tuple[str, list[str]] | None, tuple[int, str, str] | None]:
    """The query of `get agent-name?key=<project>&names=<a,b,c>` (a single `name=` too) → ((project, names), None), or (None, the 400 as (status, type, text)).
    `names` is comma separated, each name stripped and an empty one dropped; at most NAME_LIMIT, at least one."""
    project = str(params.get("key") or "").strip()
    if not project or len(project) > 200:
        return None, (400, "text/plain", "key = a project: its id (prj_<8 hex>), its page key or its bare slug")
    raw = [x.strip() for x in str(params.get("names") or "").split(",")] + [str(params.get("name") or "").strip()]
    names = [x for x in raw if x]
    if not names:
        return None, (400, "text/plain", "names = the agent names to check, comma separated (or name = one)")
    if len(names) > NAME_LIMIT:
        return None, (400, "text/plain", f"names = at most {NAME_LIMIT} names; {len(names)} were asked")
    return (project, names), None


def name_verdict(name: str, rec: dict[str, Any], entry: dict[str, Any], reg: dict[str, Any], entries: dict[str, Any], pending: dict[str, Any], key_of: Callable[[str], str]) -> tuple[str, str]:
    """Would `post project-agent` take `name` as a new agent of the project `rec` → (code, reason): ("ok", "") or the code of the first check that refuses it, with that check's own text.
    The checks are the ones the register runs, in its order (the project's own state first: a hub page, a retired project, a hidden one: the same code for every name): the name's shape,
    the project's name as its start, a name that belongs to another project, a name the page already lists, a name a pending entry holds. Reads nothing and writes nothing: `entry` is the registry's
    row of the project, `reg` the registry, `entries` the project record's entries by id, `pending` the pending agents by id, `key_of` an id's page key. Who registers is not known here, so a name a pending
    entry holds is told held, as it is to any other session."""
    key = rec["key"]; where = key or rec["id"]
    for code, bad in (("hub", hub_refusal(rec, entry, "list the agent there")), ("retired", retired_refusal(rec, key) if rec["retired"] else None),
                      ("hidden", hidden_refusal(key) if not rec["listed"] else None), ("format", name_refusal(name))):
        if bad:
            return code, bad[1]["error"]
    prefixes = project_prefixes(rec, entry, reg); board = board_name()
    bad = prefix_refusal(name, prefixes + sub_page_prefixes(key, reg), where, board)
    if bad:
        return "prefix", bad[1]["error"]
    clash = name_clash(name, key, rec["id"], prefixes, reg, entries, pending, key_of, board)
    if clash:
        return "clash", clash
    listed = listed_name_of(rec, name)
    if listed is not None:
        return "listed", listed_conflict_text(listed, rec["agents"][listed], where)
    owed = pending.get(rec["id"], {})
    spelled = pending_name(owed, name)
    if owed.get(spelled):
        return "pending", pending_conflict_text(owed[spelled], spelled, where)
    return "ok", ""


def name_verdicts(names: list[str], rec: dict[str, Any], entry: dict[str, Any], reg: dict[str, Any], entries: dict[str, Any], pending: dict[str, Any], key_of: Callable[[str], str]) -> dict[str, Any]:
    """The answer of `get agent-name`: {project, key, results: [{name, valid, code, reason}] in the order asked, first_free: the first name that is valid (None when none is), prefixes: what the project's names start with}."""
    results = []
    for n in names:
        code, reason = name_verdict(n, rec, entry, reg, entries, pending, key_of)
        results.append({"name": n, "valid": code == "ok", "code": code, "reason": reason})
    return {"project": rec["id"], "key": rec["key"], "results": results, "first_free": next((r["name"] for r in results if r["valid"]), None), "prefixes": project_prefixes(rec, entry, reg)}


def agent_added(rec: dict[str, Any], key: str, where: str, res: dict[str, Any], new: dict[str, Any]) -> _Refusal:
    """The 200 of a listed agent; `_mirror` is the project's id when its page is to get the agents line (the caller writes it after the lock and pops the key)."""
    has_page = bool(res["key"])
    return 200, {"project": rec["id"], "key": key, "agent": {res["name"]: new}, "page_owed": False, "page_yaml": "", "_mirror": rec["id"] if has_page else "",
                 "note": f"Listed {res['name']} on {where} in the project record" + (f" on the surface {new['surface']}" if new.get("surface") else "") + (f"; its page {key} gets the agents line from the record." if has_page else " (the project has no page).")
                 + (f" Note: {res['warning']}." if res.get("warning") else "")}


def agent_mirror_tail(m: dict[str, Any]) -> str:
    """What the answer of `post project-agent` adds for a mirror that failed or has no page."""
    if m["state"] == "failed":
        return f" The page's agents block was not updated ({m['note']}); the record holds the agent, and the next change to this project writes the page again."
    if m["state"] == "no-page":
        return f" Its page {m['key']} is not in the page store, so no page was written."
    return ""


# post project-agent-mandate -------------------------------------------------
def mandate_fields(body: dict[str, Any]) -> tuple[tuple[str, str, str, str] | None, _Refusal | None]:
    """The body of `post project-agent-mandate` → ((project, name, mandate, sender), None), or (None, the 400)."""
    project, name, mandate, sender = (str(body.get(k) or "").strip() for k in ("project", "name", "mandate", "sender"))
    if not (project and name and sender):
        return None, (400, {"error": "project, name and sender are required: the project, the listed agent's name and the asking session's id; the new line goes in `mandate`"})
    if not NAME_RE.fullmatch(name):
        return None, (400, {"error": _NAME_TEXT})
    if not mandate:
        return None, (400, {"error": "mandate is empty: give the agent's new line (one line of at most 600 characters, what it does); to take the agent off the map use `post project-agent-retire`"})
    if "\n" in mandate or "\r" in mandate or len(mandate) > 600 or MANDATE_CONTROL.search(mandate):
        return None, (400, {"error": _MANDATE_TEXT})
    if "\\" in mandate:
        return None, (400, {"error": "a mandate line cannot contain a backslash; write it without (the page's agents block could not be read back with one)"})
    return (project, name, mandate, sender), None


def mandate_answer(rec: dict[str, Any], key: str, where: str, res: dict[str, Any], m: dict[str, Any], role: str) -> _Refusal:
    """The 200 of a changed (or unchanged) mandate line; `m` is the page mirror's state, `role` the agent's role (prj.agent_role)."""
    tail = (f" The page's agents block was not updated ({m['note']}); the record holds the new line, and the next change to this project writes the page again." if m["state"] == "failed" else "")
    return 200, {"project": rec["id"], "key": key, "agent": {res["name"]: {"front": res["front"], "role": role, "mandate_line": res["mandate"]}}, "previous": res["previous"], "mirror": m,
                 "note": (f"{res['name']} on {where} already has this mandate line: nothing changed." if not res["changed"] and m["state"] in ("none", "unchanged") else
                          f"{res['name']} on {where} already had this mandate line in the project record; the page {key} was written from the record." if not res["changed"] and m["state"] == "written" else
                          f"{res['name']} on {where} already has this mandate line in the project record." if not res["changed"] else
                          f"Changed the mandate line of {res['name']} on {where} in the project record" + (f"; the page {key} gets it from the record." if key else " (the project has no page).")) + tail}


# post project-agent-rename and -retire -------------------------------------
def rename_fields(machine: str, body: dict[str, Any], is_form: Callable[[str, str], bool]) -> tuple[tuple[str, str, str, str] | None, _Refusal | None]:
    """The gate and the names of `post project-agent-rename` → ((project, old, new, sender), None), or (None, the refusal). `is_form` is the form-call test of the instance's config."""
    project, old, new = (str(body.get(k) or "").strip() for k in ("project", "old", "new"))
    sender = str(body.get("sender") or "").strip() or machine
    if not (project and old and new):
        return None, (400, {"error": "project, old and new are required: the project, the agent's name now and its new name"})
    if label_bad(sender):
        return None, (400, {"error": _SENDER_TEXT})
    if not is_form(machine, sender):
        return None, (403, {"error": RENAME_NOT_FORM})
    for nm in (old, new):
        if not NAME_RE.fullmatch(nm):
            return None, (400, {"error": "old and new = the session's name: letters, digits, . _ - (at most 64), starting with a letter or digit"})
    if old.casefold() == new.casefold():
        return None, (400, {"error": "old and new are the same name (names compare case-folded): nothing to rename"})
    return (project, old, new, sender), None


def rename_pending_refusal(pending: dict[str, Any], rec: dict[str, Any], where: str, old: str, new: str) -> _Refusal | None:
    """NEW is registered for the project as a pending agent whose page line is owed, and OLD is not listed: that entry is not this call's to change."""
    pend = next(((n, a) for n, a in pending.items() if str(n).casefold() == new.casefold()), None)
    if pend and not any(str(n).casefold() == old.casefold() for n in rec["agents"]):
        return 409, {"error": f"{new} is already registered for {where} as a pending agent (by {pend[1].get('by') or 'unknown'}), its page line still owed: nothing was changed; "
                              "that entry is not this call's to change"}
    return None


def rename_answer(rec: dict[str, Any], key: str, where: str, res: dict[str, Any], old: str, new: str, prefixes: list[str]) -> _Refusal:
    """The 200 of `post project-agent-rename` (renamed, or already renamed: a retry after a lost reply). The role is the agent's (prj.agent_role): the one the record stores for it, else the name's."""
    m = res["mirror"]
    tail = agents_block_tail(m) or (f" Page note: {m['note']}." if m.get("note") and m["state"] in ("written", "unchanged", "would-write") else "")      # a page-only agent the rename left as it was is said, not failed
    bd = {"board": res["board"]} if res.get("board") else {}        # the board's fields (front, audit_agent, builder) that followed the new name
    if res["result"] == "already renamed":
        return 200, {"project": rec["id"], "key": key, "result": "already renamed", "old": old, "new": res["new"], "front": res["front"],
                     "role": prj.agent_role(res["new"], prj.stored_role(pr.entries().get(rec["id"]), res["new"]), prefixes), "mandate": res["mandate"], "mirror": m, "note": "already renamed", **bd}
    return 200, {"project": rec["id"], "key": key, "result": "renamed", "old": res["old"], "new": new, "front": res["front"], "role": prj.agent_role(new, prj.stored_role(pr.entries().get(rec["id"]), new), prefixes), "mandate": res["mandate"], "mirror": m,
                 "note": f"Renamed {res['old']} to {new} on {where}: the entry in the project's agents map is renamed in place (same place in the map, same mandate)"
                         + (f", and the page {key} follows from the record." if key else " (the project has no page).") + (f" The board's {', '.join(bd['board'])} now name{'s' if len(bd['board']) == 1 else ''} {new}." if bd else "") + tail, **bd}


def retire_fields(machine: str, body: dict[str, Any], is_form: Callable[[str, str], bool]) -> tuple[tuple[str, str, str] | None, _Refusal | None]:
    """The gate and the names of `post project-agent-retire` → ((project, name, sender), None), or (None, the refusal)."""
    project, name = (str(body.get(k) or "").strip() for k in ("project", "name"))
    sender = str(body.get("sender") or "").strip() or machine
    if not (project and name):
        return None, (400, {"error": "project and name are required: the project and the retired agent's name"})
    if label_bad(sender):
        return None, (400, {"error": _SENDER_TEXT})
    if not is_form(machine, sender):
        return None, (403, {"error": RETIRE_NOT_FORM})
    if not NAME_RE.fullmatch(name):
        return None, (400, {"error": _NAME_TEXT})
    return (project, name, sender), None


MOVE_NOT_FORM = ("refused: only the web form may move an agent to another board: the call must carry a pass of an approved key, "
                 "and `sender` must be that key's label or start with it and a `-`")


def move_fields(machine: str, body: dict[str, Any], is_form: Callable[[str, str], bool]) -> tuple[tuple[str, str, str, str, str] | None, _Refusal | None]:
    """The gate and the names of `post project-agent-move` → ((project, name, to_project, to_board, sender), None), or (None, the refusal). The gate is the retire's: a pass of an approved key and a sender its label covers."""
    project, name, to_project = (str(body.get(k) or "").strip() for k in ("project", "name", "to_project"))
    to_board = str(body.get("to_board") or "").strip()
    sender = str(body.get("sender") or "").strip() or machine
    if not (project and name and to_project):
        return None, (400, {"error": "project, name and to_project are required: the project that lists the agent, its name and the project that takes it (to_board names the board of that project; leave it out for this board)"})
    if label_bad(sender):
        return None, (400, {"error": _SENDER_TEXT})
    if not is_form(machine, sender):
        return None, (403, {"error": MOVE_NOT_FORM})
    if not NAME_RE.fullmatch(name):
        return None, (400, {"error": _NAME_TEXT})
    return (project, name, to_project, to_board, sender), None


def retire_answer(rec: dict[str, Any], key: str, where: str, res: dict[str, Any], name: str, extra: dict[str, Any]) -> _Refusal:
    """The 200 of `post project-agent-retire`: nothing to remove, a pending entry dropped, or the line removed. `extra` is the archive step's answer (`{}` where none ran)."""
    m = res["mirror"]
    tail = agents_block_tail(m)
    if res["result"] == "not listed":
        return 200, {"project": rec["id"], "key": key, "result": "not listed", "agent": name, "page_owed": False, "mirror": m,
                     "reason": f"{name} is not on {where}'s agents map and not pending in the record: nothing to remove.", "note": f"{name} is not listed on {where}: nothing to do."}
    if res["result"] == "dropped":
        return 200, {"project": rec["id"], "key": key, "result": "dropped", "agent": res["name"], "page_owed": False, "mirror": m,
                     "note": f"{res['name']} was only pending for {where}: dropped from the record, so no page update is owed for it.", **extra}
    return 200, {"project": rec["id"], "key": key, "result": "line removed", "agent": res["name"], "front": res["front"], "page_owed": False, "mirror": m,
                 "note": (f"{res['name']} is the project's own session and {where} had no agents map: its agents map in the project record is now empty" if res.get("own") else f"Took {res['name']} off {where}'s agents map in the project record")
                         + (f"; the page {key} follows from the record, with a timeline line." if key else " (the project has no page).") + tail,
                 **extra}


# get projects, post project and post project-list ---------------------------
def list_params(params: dict[str, str], scopes: list[str]) -> tuple[tuple[str, str] | None, tuple[int, str, str] | None]:
    """The query of `get projects` → ((scope, q), None), or (None, the 400 as (status, type, text)). `scopes` are the instance's scope names."""
    scope = str(params.get("scope") or "").strip().lower()
    q = str(params.get("q") or "").strip()
    if scope and scope != "all" and scope not in scopes:
        return None, (400, "text/plain", f"scope = {' | '.join(scopes)} | all")
    if len(q) > 200 or any(ord(c) < 32 for c in q):
        return None, (400, "text/plain", "q = a search text of one line, at most 200 characters")
    return (scope, q), None


def new_project_fields(machine: str, body: dict[str, Any], scopes: list[str], dirs: list[str]) -> tuple[dict[str, Any] | None, _Refusal | None]:
    """The body of `post project` → ({legacy, page, make_page, scope, title, name, sender, key}, None), or (None, the 400). `scopes` are the instance's scope names, `dirs` its page dirs."""
    legacy = str(body.get("key") or "").strip().strip("/")
    page = legacy or str(body.get("page") or "").strip()
    if page.endswith(".md"): page = page[:-3]
    mp = body.get("make_page")
    make_page = bool(legacy) if mp is None else bool(mp)          # the form's `key` makes its page, as it always did; a `page` pointer makes one only on request
    scope = str(body.get("scope") or "").strip().lower()
    title = " ".join(str(body.get("title") or "").split())
    name = " ".join(str(body.get("name") or "").split())
    sender = str(body.get("sender") or "").strip() or machine
    if not scope or not (page or name):
        return None, (400, {"error": "scope and a name or a page key (projects/<slug> or infra/<slug>) are required"})
    if scope not in scopes:
        return None, (400, {"error": f"scope = {' | '.join(scopes)}"})
    key = ""
    if page and (legacy or ("://" not in page and not re.search(r"\s", page))):          # `key` is always a page key; `page` may be a link to another knowledge base
        key = page
        top, _, slug = key.partition("/")
        if top not in dirs or not slug or (make_page and (not prj.SLUG_RE.fullmatch(slug) or len(slug) > 60)):
            return None, (400, {"error": f"key = {' or '.join(d + '/<slug>' for d in dirs)}, one level, the slug lowercase letters, digits and dashes (at most 60): got {key[:80]!r}"})
    if len(title) > 120 or any(ord(c) < 32 or c in '"\\' for c in title):
        return None, (400, {"error": "title = one line of at most 120 characters, with no quotation marks or backslashes (the pages checkout's reader takes the frontmatter as it stands)"})
    if label_bad(sender):
        return None, (400, {"error": _SENDER_TEXT})
    return {"legacy": legacy, "page": page, "make_page": make_page, "scope": scope, "title": title, "name": name, "sender": sender, "key": key}, None


def exists_text(key: str) -> str:
    """The 409 for a page that exists already (or has sub-pages, or some project points at it)."""
    return f"{key} already exists: list it again with `client.py post project-list --key {key}` (a hidden project keeps its page, agents and history)"


def create_refusal(status: int, message: str, key: str, exists: str, store: str) -> str:
    """The text of a refused `create` verb: a 409 on a page names `post project-list`; the page store is named as this instance calls it (`store`)."""
    return (message if status != 409 or not key else f"{message}; {exists}").replace("the page store", store)


def new_project_answer(rec: dict[str, Any], name: str, scope: str, pid: str, key: str, make_page: bool, m: dict[str, Any], store: str) -> _Refusal:
    """The 200 of `post project`: `m` is the page mirror's state, `store` what a note names as the page store."""
    state = "ok" if m["state"] in ("written", "unchanged") else m["state"]
    note = (f"Made {name} ({pid}) in scope {scope}: its entry is in the project record and the project is listed" + (f"; its page {key} is written through {store}." if make_page and state == "ok" else
            f"; its page is {key}." if key else "; it has no page.") + f" Add the first agent with `client.py post project-agent {pid} {name}-main --role main --front --mandate \"…\"`.")
    if make_page and state != "ok":
        note += (f" The page {key} was not made ({m['note']}); the record holds the project." if state == "retired" else
                 f" The page {key} was not made ({m['note']}); the record is right, and the next change to the project makes it.")
    return 200, {"project": rec, "created": True, "page": {"key": key, "state": state, "display_name": name}, "page_yaml": "", "mirror": m, "note": note}


def list_fields(machine: str, body: dict[str, Any], scopes: list[str]) -> tuple[tuple[str, str, str] | None, _Refusal | None]:
    """The body of `post project-list` → ((project, scope, sender), None), or (None, the 400)."""
    project = str(body.get("key") or body.get("project") or "").strip()
    scope = str(body.get("scope") or "").strip().lower()
    sender = str(body.get("sender") or "").strip() or machine
    if not project:
        return None, (400, {"error": "key = the project: its id (prj_<8 hex>), its page key or its bare slug"})
    if scope and scope not in scopes:
        return None, (400, {"error": f"scope = {' | '.join(scopes)}"})
    if label_bad(sender):
        return None, (400, {"error": _SENDER_TEXT})
    return (project, scope, sender), None


def list_refusal(rec: dict[str, Any], up: str) -> _Refusal | None:
    """A project that cannot be listed: a sub-page (`up` is the page above it, "" when none is found), a retired project, a note page."""
    if rec["sub_page"]:
        return 400, {"error": f"{rec['key']} is a sub-page of {up or 'a project'} (or has a hub: line), and a sub-page is never listed: list {up or 'the project above it'}"}
    if rec["retired"]:
        return 400, {"error": f"{rec['key']} is retired (page status: {rec['status']}): change the page's status first"}
    if rec["type"] == "note":
        return 400, {"error": f"{rec['key']} is a `type: note` page, and a note is never listed; a project page has `type: project`"}
    return None


def list_answer(rec: dict[str, Any], changed: bool) -> _Refusal:
    """The 200 of `post project-list`."""
    return 200, {"project": rec, "changed": changed, "note": f"{rec['key']} is listed on purpose from now on." if changed else f"{rec['key']} was already listed on purpose: nothing changed (its first-agent window is renewed)."}
