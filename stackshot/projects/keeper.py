"""keeper.py — a project's keeper as a mark on one of its agents (the readers, and the pure helpers the verbs and the audit's keeper debts use: nothing here writes a mark).

The keeper is the agent that keeps a project's pages current and hears the notices that fall to the project. It is a duty of one agent of the project, not
a separate name. Three places can mark it:

    the project record      an agent entry of a project's `agents` may carry `"keeper": true` (at most one per project: a second flag is ignored and reported)
    the page                one optional flat frontmatter line `keeper: <agent name>`, beside `display-name:` (a top-level line). It counts only when the record lists
                            the name for that page's project or the top-level project above it, or it is the board's front or back agent; otherwise it is ignored and reported
    a sub-page's own mark   the entry of the project the sub-page sits under may hold `"page_keepers": {<sub-page key>: <agent name>}` (project_registry.apply lays it). The agent need not be on
                            that project's map: any agent a project lists will do, and so will the board's front and back agents (a mark naming nobody else listed is ignored and reported). An empty name hands the page back to the keeper above it

With no mark, the keeper is derived by the rule the router already uses for a project's notices (router_live.stand_in): the project's builder (a background agent whose
mandate says it builds), else its -main agent (anchors.fallback_main). A page that lists no agent of its own, or of its hub, has no derived keeper, and so has none at all. The page's `display-name:` line
names the project (`name_line`) and keeps no one. A retired project (archived, done, closed ...) with no mark has no keeper at all: both fields are empty.

What a registry row gains (pages.cmd_registry; project_registry.apply lays the record over it):

    keeper_agent      the keeper agent: the marked agent, else the derived one ("" when none)
    keeper_source     "mark" | "derived" | "split" ("" when there is no keeper): split = a sub-page a split made, which follows the keeper of the page its `split_from:` line names (see below)
    keeper_problems   (only when there are some) one line for each mark that was ignored
    session, role     with a mark: the marked agent and the role "mark" (a sub-page under it: the same agent, role "inherited"); with none both are empty
    name_line         the page's `display-name:`, the project's name: it names the project and keeps no one

A sub-page a split made carries a `split_from: <page>` line (or a `parent: <page>` line) and no mark and no agents of its own: it takes the keeper of
the page that line names, whatever the page above it gives, a mark of that page included (a hub that is itself a sub-page with its own mark passes its keeper to the pages that were split off it).
The row carries the page in `split_from`, and `keeper_source` says "split". The named page is followed through the registry, a chain of splits up to SPLIT_HOPS
hops; a line that names no page of the registry, a chain that loops or is longer than the bound, or a target that has no keeper, leaves the page to the rules below as if the line were not there.
A value in another shape (another letter case than the page's key, a `#anchor`, a relative `../x`, a key without its pages dir that is not a bare slug, a YAML list) names no page and reads as no line, silently.
A page with no line of its own under a page that follows another takes that keeper from above (`reads_split` says which pages a change of the target moves; the project record asks it of the rows before a change as well as after it, because a change can end the split page's own reading, a mark laid on it or a hand-back, and the pages under it then hold a keeper nothing refreshes).
An unnamed sub-page inherits the keeper of the nearest page above it, as it always did. A sub-page with its own mark has the registry role "agent" (a page an agent keeps as its own working
document) and its row says `page_mark: true`, so `fields` answers "mark" for it; the sub-pages under it do not inherit from it.

The verbs (project_verbs.py) write the mark: `agent_add` marks a project's first agent, `agent_retire` and `agent_rename` move it, `keeper` moves it on purpose, and `page_keeper` sets or clears the own mark of sub-pages. `successor` names the agent a
retired keeper's mark moves to, and `problems_of` reads what is wrong with a mark (registry_report.keeper_debts turns it into the four debts the registry check carries).

The debt of a page update (telling.pilot_keeper, who a board write on an item of that page owes) takes this order: the page's own mark (its row's role "agent"); else, for a sub-page, the mark that reaches it (anchors.sub_mark: a sub-page that is a project of its own has role "mark"); else, only when the project is retired
and the page is a sub-page, the background agent that `named_lead` finds; else the project's keeper as above. `named_lead` reads the registry rows' background agents and their mandate lines, and
takes, first, the background agents the sub-page's own row lists (its own project entry), else the background agents whose mandate line names the page's own key or, failing that, the nearest page
above it (a key counts as named only as a whole path: `projects/alpha/cos` does not name `projects/alpha/cos2`; the top-level page itself is the last ancestor looked at); several agents at one
step: the builder (builder_in), else the first listed. When none is found the order above goes on unchanged, so a retired project's sub-page still ends at the front agent only after the project's
lead and main. A live project, a sub-page with a mark of its own or one it inherits, and a retired project with a mark, never reach this step; the keeper mark itself is not moved by it, the `page_keeper` verb still refuses a retired project.

Stdlib only at load; router_live and anchors (and projects, for the retired words) are imported lazily inside the functions that derive or read the status, never at load."""
from __future__ import annotations

import re
import sys

from stackshot.core import front_pick as _fp      # pick_front: the one rule for which front agent is the project's front (stdlib only)

KEY = "keeper"                  # the page's flat line, and the record's flag on an agent entry
PAGES = "page_keepers"          # the record entry's map of the sub-pages under it that carry a mark of their own: {sub-page key: agent name, or "" for "follows the keeper above"}
PAGE_MARK = "page_mark"         # the registry row's flag: its keeper (`session`, role "agent") was named by such a mark
MARK = "mark"                   # the registry role of a row whose `session` is the agent its page (or its record entry) marks
SPLIT = "split"                 # keeper_source of a sub-page that follows the page its `split_from:` line names
SPLIT_FROM = "split_from"       # the registry row's field: the page key a `split_from:` (or `parent:`) line names
SPLIT_HOPS = 8                  # the most `split_from` hops one page follows (a chain of splits of splits); a longer chain is read as no line
SOURCES = ("mark", "derived", SPLIT)

SALA = "sala"                  # the surface of an agent entry that names none (project_registry.SURFACES): a session of sala's list


def off_sala(a) -> bool:
    """Is the agent entry `a` ({front, mandate_line, ...}) one that is not a sala session: it holds a surface other than "sala" (a Slack agent)? False for an entry with no surface, and for anything that is no entry."""
    return isinstance(a, dict) and str(a.get("surface") or SALA) != SALA


def record_mark(agents) -> tuple[str, list]:
    """(the marked agent, problems) of a project record entry's `agents` ({name: {front, mandate_line, keeper?}}). The first agent listed with `keeper: true` is the
    mark; a second flag, and a flag that is neither true nor false, are ignored and each gives one problem line. Never raises."""
    name, problems = "", []
    if not isinstance(agents, dict):
        return "", []
    for n, a in agents.items():
        if not isinstance(a, dict) or KEY not in a or a[KEY] is None or a[KEY] is False:      # `is`: 0, 0.0, "" and "no" equal False or are falsy, and are problems
            continue
        if a[KEY] is not True:
            problems.append(f"agent {n}: `keeper` is {a[KEY]!r}, not true or false; ignored")
        elif name:
            problems.append(f"agent {n} is also flagged keeper; only the first flagged agent, {name}, is the keeper, so this flag is ignored")
        else:
            name = str(n)
    return name, problems


def page_mark(fm, listed) -> tuple[str, list]:
    """(the marked agent, problems) of a page's frontmatter `fm`: its `keeper:` line, when the name is one of `listed` (the agents the project record lists for the page). A line that names
    no such agent, or is not one name, is ignored and gives one problem line; no line gives ("", []). Never raises."""
    v = fm.get(KEY) if isinstance(fm, dict) else None
    if v is None:
        return "", []
    if not isinstance(v, str):
        return "", ["`keeper:` is not one agent name; ignored"]
    v = v.strip()
    if not v:
        return "", []
    if v not in (listed or {}):
        return "", [f"`keeper: {v}` names no agent the project record lists; ignored"]
    return v, []


def row_mark(row) -> str:
    """The agent a registry row itself marks ("" when none): its `session` when its role is "mark" (the name was checked against the record's agents where the row was made). A sub-page that only inherits a mark has role "inherited" and marks nothing."""
    if not isinstance(row, dict) or row.get("role") != MARK:
        return ""
    return str(row.get("session") or "")


def marked(key: str, reg: dict, _seen: tuple = ()) -> str:
    """The agent the page `key` marks as its keeper, or inherits as a mark from the page above it ("" when no mark reaches it): a row whose role is "mark", or a sub-page that only inherits one.
    Reads the rows' own fields and nothing else, so it can run while the registry is being built (router_live.stand_in_of calls it)."""
    row = reg.get(key) if isinstance(reg, dict) else None
    if not isinstance(row, dict):
        return ""
    who = str(row.get("session") or "")
    if row.get("role") == MARK and who:
        return who
    if row.get("role") == "inherited" and key not in _seen:
        up = above(key, reg)
        if up:
            return marked(up, reg, _seen + (key,))
    return ""


def names_of(row) -> set:
    """Every session name a registry row counts as its keeper: the `session`, which is the mark (a name line and a derived keeper keep nothing). What a session keeps (pages.keeper_pages, keepers_any) is read from this."""
    if not isinstance(row, dict):
        return set()
    return {s for s in (str(row.get("session") or ""),) if s}


def name_line(row) -> str:
    """The page's own `display-name:` line, as the registry row carries it ("" when none): the project's name, its agent-name prefix and its scope. It names the project and keeps no one."""
    return str(row.get("name_line") or "").strip() if isinstance(row, dict) else ""


def above(key: str, reg: dict) -> str:
    """The page an unnamed sub-page `key` inherits its keeper from: the nearest page above it in `reg` with a keeper that is not a sub-page's own mark (pages._mark_above's rule, read from the registry's rows)."""
    parts = key.split("/")
    for i in range(len(parts) - 1, 1, -1):
        p = "/".join(parts[:i])
        r = reg.get(p)
        if isinstance(r, dict) and str(r.get("session") or "") and r.get("role") != "agent":
            return p
    return ""


def split_target(key: str, reg: dict) -> str:
    """The page the row `key` follows by its `split_from:` line ("" when none): the row has the line, no mark and no name or `agent:` line of its own (its role is "inherited" or none), and lists no
    agent of its own, and the page the line names is another row of `reg`."""
    row = reg.get(key) if isinstance(reg, dict) else None
    if not isinstance(row, dict) or row.get(PAGE_MARK) is True or row.get("agents") or str(row.get("role") or "") not in ("", "inherited"):
        return ""
    t = str(row.get(SPLIT_FROM) or "").strip()
    return t if t and t != key and isinstance(reg.get(t), dict) else ""


def split_root(key: str, reg: dict) -> str:
    """The page the `split_from:` chain of the row `key` ends at ("" when it follows none: no line, a chain that loops, or one longer than SPLIT_HOPS hops). The end is the first page of the chain that
    follows no page itself, so a chain whose last link names no page of the registry ends at the page before it."""
    chain, cur = [key], key
    while True:
        t = split_target(cur, reg)
        if not t:
            return cur if cur != key else ""
        if t in chain or len(chain) > SPLIT_HOPS:
            return ""
        chain.append(t)
        cur = t


def reads_split(key: str, reg: dict) -> bool:
    """Does the keeper of the row `key` come through a page that follows another? True when the row follows one itself (split_target), or it is an unnamed sub-page (role "inherited") whose page above it
    (`above`, as `fields` reads it) does, through any number of unnamed pages: such a page takes the split keeper from above, so it is read again whenever a page that follows another is. Never loops: a page
    is looked at once, and a chain longer than the registry is cut by that."""
    seen: set = set()
    cur = key
    while cur and cur not in seen:
        seen.add(cur)
        if split_target(cur, reg):
            return True
        row = reg.get(cur) if isinstance(reg, dict) else None
        if not (isinstance(row, dict) and row.get("role") == "inherited"):
            return False
        cur = above(cur, reg)
    return False


def _lists_agents(key: str, reg: dict) -> bool:
    """Does the project's page, or its hub's, list an agent (router_live.agent_root: the page that serves this key)? A page that lists none has no derived keeper."""
    from stackshot.router import router_live as _rl
    root = "/".join(key.strip("/").split("/")[:2])
    r = reg.get(_rl.agent_root(root, reg)) or {}
    return bool(r.get("agents"))


def derive(key: str, reg: dict) -> str:
    """The project's derived keeper: its builder, else its -main agent (router_live.stand_in_of, the rule the router and telling use for its notices); "" when the project lists no agent
    or when no session can be named. Never raises."""
    try:
        if not _lists_agents(key, reg):
            return ""
        from stackshot.router import router_live as _rl
        return _rl.stand_in_of(key, reg)
    except Exception as e:  # noqa: BLE001 — the registry's rebuild never stops for a keeper it cannot derive
        print(f"keeper: no derived keeper for {key} ({type(e).__name__}: {e})", file=sys.stderr, flush=True)
        return ""


def retired(key: str, reg: dict) -> bool:
    """Is the project the page `key` belongs to retired (its top-level page's `status:` is one of [project_scopes] retired_statuses: archived, done, closed ...)?"""
    top = reg.get("/".join(key.split("/")[:2]))
    if not isinstance(top, dict):
        return False
    from stackshot.projects import projects as _p
    return _p.page_status(top) in _p.retired_statuses()


def fields(key: str, reg: dict, _seen: tuple = ()) -> dict:
    """{"keeper_agent", "keeper_source"} of the page `key` of the registry `reg` (rows as pages.cmd_registry and project_registry.apply leave them), by the order:
      1. a mark (the row's own, the one a sub-page inherits, or a sub-page's own mark of the record: `page_mark`): "mark";
      1b. a sub-page that follows another by a `split_from:` line (split_root) and has no mark of its own: the keeper of the page at the end of that chain, "split". In a retired project only a mark is
         followed; when that page has no keeper the line is ignored and the rules below read the page as if it had none;
      2. a retired project with no mark: no keeper, two empty strings (it has no agent to derive);
      3. an unnamed sub-page: the keeper of the page above it;
      4. otherwise the derived keeper of a project that lists agents (its own, or its hub's): "derived". A row with none has two empty strings."""
    row = reg.get(key) if isinstance(reg.get(key), dict) else {}
    role = str(row.get("role") or ""); who = str(row.get("session") or "")
    if (role == MARK or row.get(PAGE_MARK) is True) and who:
        return {"keeper_agent": who, "keeper_source": "mark"}
    root = split_root(key, reg) if key not in _seen else ""
    if root:
        got = fields(root, reg, _seen + (key,))
        if got["keeper_agent"] and (got["keeper_source"] == "mark" or not retired(key, reg)):
            return {"keeper_agent": got["keeper_agent"], "keeper_source": SPLIT}
    up = above(key, reg) if role == "inherited" and key not in _seen else ""
    above_got = fields(up, reg, _seen + (key,)) if up else None      # an unnamed sub-page takes the mark above it, in a retired project too (a mark is read even there)
    if above_got and above_got["keeper_source"] == "mark":
        return above_got
    if retired(key, reg):
        return {"keeper_agent": "", "keeper_source": ""}
    if above_got:
        return above_got
    got = derive(key, reg)
    if got:
        return {"keeper_agent": got, "keeper_source": "derived"}
    return {"keeper_agent": "", "keeper_source": ""}


# ----------------------------------------------------------------------------- what the verbs and the debts need
def _names(mandate: str, key: str) -> bool:
    """Does the mandate line name the page `key` as a whole path (not as the start of a longer key or word)?"""
    return bool(re.search(r"(?<![\w/.-])" + re.escape(key) + r"(?![\w-]|/\w)", mandate or ""))


def named_lead(key: str, reg: dict) -> str:
    """The background agent that owns the page-update debt of the sub-page `key` of a RETIRED project, when it has no mark of its own ("" when the project is live, `key` is a top-level page, or none is found; see the
    module text for the order): 1. the background agents the row of `key` itself lists; 2. the background agents of any row whose mandate line names `key`, else its nearest ancestor (the top-level page last). At one step the
    builder (builder_in), else the first listed. Reads only the registry's rows. Never raises."""
    try:
        parts = key.strip("/").split("/")
        if len(parts) < 3 or not retired(key, reg) or marked(key, reg) or marked("/".join(parts[:2]), reg):      # a mark, the page's, the one it inherits or its project's, always wins
            return ""
        from stackshot.anchors import anchors as _anc
        one = _anc.scoped_agents(reg)
        own = (reg.get(key) or {}).get("back_agents") or {}
        own = {n: m for n, m in own.items() if str(n) not in one} if isinstance(own, dict) else {}
        if own:
            return builder_in({n: {"mandate_line": m} for n, m in own.items()}) or str(next(iter(own)))
        for i in range(len(parts), 1, -1):
            page = "/".join(parts[:i])
            hits = {str(n): m for r in reg.values() if isinstance(r, dict) for n, m in (r.get("back_agents") or {}).items() if str(n) not in one and _names(str(m), page)}
            if hits:
                return builder_in({n: {"mandate_line": m} for n, m in hits.items()}) or next(iter(hits))
        return ""
    except Exception:  # noqa: BLE001
        return ""


def builder_in(agents) -> str:
    """The first background agent of `agents` ({name: {front, mandate_line}}) whose mandate says it builds (anchors.BUILDER, class 0 "build" before class 1), in the map's order, a scoped agent (anchors.scoped_entry) left out; "" when none. The record-side
    lookup of a project's builder, the first step of `successor`. Never raises."""
    try:
        if not isinstance(agents, dict):
            return ""
        from stackshot.anchors import anchors as _anc
        from stackshot.projects.project_registry import agent_is_front      # the registry imports this module: lazy
        back = {str(n): str(a.get("mandate_line") or "") for n, a in agents.items() if isinstance(a, dict) and not agent_is_front(a) and not _anc.scoped_entry(a)}
        hits = [(0 if re.search(r"\bbuild", m, re.I) else 1, i, k) for i, (k, m) in enumerate(back.items()) if _anc.BUILDER.search(m)]
        return min(hits)[2] if hits else ""
    except Exception:  # noqa: BLE001
        return ""


def successor(agents) -> str:
    """The agent a keeper mark moves to when its agent leaves `agents` ({name: {front, mandate_line}}, the record's map as it is without the leaver): the project's builder (the first background agent whose mandate says
    it builds, anchors.BUILDER, class 0 "build" before class 1), else its -main agent (the front agent whose name ends in -main, else the first front agent: anchors.main_of); "" when neither exists (no agent, or
    background agents that build nothing). The same two steps, in the same order, as the derivation of an unmarked project (derive), read from the entry's own map. Never raises."""
    try:
        if not isinstance(agents, dict):
            return ""
        b = builder_in(agents)
        if b:
            return b
        from stackshot.projects.project_registry import agent_is_front      # the registry imports this module: lazy
        front = [str(n) for n, a in agents.items() if isinstance(a, dict) and agent_is_front(a) and not off_sala(a)]      # an agent that is not a sala session never takes the mark
        return _fp.pick_front(front)
    except Exception:  # noqa: BLE001
        return ""


def effective_mark(agents, page_row=None) -> str:
    """The agent a project marks as its keeper, as the overlay lays it: the record's flagged agent, else the agent the page's own `keeper:` line names when that agent is on `agents` ("" when none). `page_row` = the
    project's raw page row (a page-only registry row, with role "mark" when the line names a listed agent of the page)."""
    got, _p = record_mark(agents)
    if got:
        return got
    pm = row_mark(page_row)
    return pm if pm and isinstance(agents, dict) and pm in agents and not off_sala(agents[pm]) else ""


def unlisted_lines(problems) -> list:
    """The lines of a page row's `keeper_problems` that say a `keeper:` line names an agent the page does not list (page_mark's own words)."""
    return [str(x) for x in (problems or []) if "names no agent" in str(x)]


def problems_of(agents, page_row=None, former=()) -> list:
    """(kind, text) for each way the mark of one project is wrong, kinds as registry_report names them:
      keeper-not-listed   a mark names an agent the record does not list (a page `keeper:` line the record's map lacks, or the page's own map lacks), or a flag that is neither true nor false
      keeper-two-marks    two agents flagged in the record, or the page's `keeper:` line and the record's flag name different agents
      keeper-retired      the mark (a page's line the record no longer lists, or a flag) names an agent in the entry's `former_agents`: it was taken off the map on purpose, and the mark still names it
    `agents` = the record's map, `page_row` = the project's raw page row, `former` = the entry's `former_agents`. [] for a project with no mark and no problem. Never raises."""
    out: list = []
    try:
        former_l = {str(x).casefold() for x in (former or ())}
        got, probs = record_mark(agents)
        for t in probs:
            out.append(("keeper-two-marks" if "also flagged" in t else "keeper-not-listed", t))
        pm = row_mark(page_row)
        listed = agents if isinstance(agents, dict) else {}
        if pm and pm not in listed:
            kind = "keeper-retired" if pm.casefold() in former_l else "keeper-not-listed"
            out.append((kind, f"the page's `keeper: {pm}` names an agent the project record does not list"))
        elif pm and off_sala(listed.get(pm)):
            out.append(("keeper-not-listed", f"the page's `keeper: {pm}` names a {listed[pm].get('surface')} agent, and the keeper is a sala session; the line is ignored"))
        for t in unlisted_lines((page_row or {}).get("keeper_problems") if isinstance(page_row, dict) else None):
            m = re.search(r"`keeper: (.+?)` names no agent", t)
            out.append(("keeper-retired" if m and m.group(1).strip().casefold() in former_l else "keeper-not-listed", t))
        if got and pm and pm in listed and pm != got and not off_sala(listed.get(pm)):
            out.append(("keeper-two-marks", f"the record flags {got} as the keeper, and the page's `keeper:` line names {pm}; the record's flag rules"))
        if got and got.casefold() in former_l:
            out.append(("keeper-retired", f"{got} is flagged as the keeper, and the record says it was retired from the project's agents"))
    except Exception:  # noqa: BLE001
        pass
    return out
