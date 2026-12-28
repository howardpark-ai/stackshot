"""admission.py: the server's side of admission routing (the rule is waits/admission.py).

`admit(project, frm, tried)` reads the project's builders, the open items on an agent (their load), the agent-state snapshot, whether each builder has a pane, and the stamp of when each was last handed an item,
and returns the least-loaded eligible builder with the builders it skipped and why. It writes the stamp (`<paths.state>/admission.json`, one number per builder: `assigned_at`). Where a builder has no stamp (a
fresh install, a lost file) the newest open-item hand-off to it (`metadata.handoff.at`) stands in, so the first pass after a cold start still spreads.

The pick is made where an item is handed over, and the chosen mover is STORED there (`place_new` at a create, `pick_for` where a step or a wait names the project's builder), so the derived default (service/telling.py
`fallback_mover`, the project's first builder, cached for 20 s) never decides between two reads. `[handoff.builder_by_page]` is a hard override like an explicit mover: a page it maps goes to its builder and admission
is not asked. A mover stored at a create is that builder from then on; a later change of the map does not move the item (the balancer and a hand-over do).

A project with one builder is not admitted: nothing to choose, so nothing is stored and the derived default stands as before.

Capacity (`[handoff] builder_capacity`) never limits spreading. When every eligible builder holds that many open items or more, `request_spawn` is asked for one more builder; it is a stub here (the scoped-engineer
spawn is not part of this change) and says "not available", so the least-loaded builder takes the item and a History line says every builder is at capacity."""
from __future__ import annotations

import json
import os
import threading
import time
from dataclasses import dataclass, field
from typing import Any

from stackshot.anchors import anchors as _anc
from stackshot.core import config as _cfg
from stackshot.core import readonly as _ro
from stackshot.fleet import sessions_registry as _sr
from stackshot.service import agents as _agents
from stackshot.service import handoff as _handoff
from stackshot.service import telling as _telling
from stackshot.service.save_hooks import hooks as _hooks
from stackshot.waits import admission as _rule
from stackshot.waits import stall as _stall
from stackshot.core import atomic as _atomic
from stackshot.model.item import is_open, meta_of

FILE = "admission.json"
_LOCK = threading.Lock()
KEEP = 200      # builders kept in the stamp file


@dataclass
class Admission:
    name: str = ""
    skipped: list[tuple[str, str]] = field(default_factory=list)
    blind: bool = False
    full: bool = False
    spawn: str = ""              # why no builder was started when every one is at capacity ("" when none was asked)
    override: bool = False       # the page maps to its builder ([handoff.builder_by_page]): admission was not asked
    builders: int = 0            # how many builders the project has

    def line(self) -> str:
        """The History line's words ("" when there is nothing a reader needs: the item went where the load said, every builder readable)."""
        parts = [f"{n} skipped ({why})" for n, why in self.skipped]
        if self.blind:
            parts.append(_rule.BLIND_NOTE)
        if self.full:
            parts.append(f"every builder holds {_rule.capacity()} open items or more" + (f" and {self.spawn}" if self.spawn else ""))
        return ("handed to " + _sr._session_label(self.name) + " as the builder with the fewest open items: " + "; ".join(parts)) if parts and self.name else ""


@dataclass
class Spawn:
    ok: bool = False
    why: str = "no builder can be started here"


def request_spawn(gid: str, project: str, lead: str) -> Spawn:
    """Ask for one more builder for `project` (the scoped-engineer spawn). Not part of this change: it answers "not available", so the least-loaded builder takes the item."""
    return Spawn()


def path():
    return _cfg.state(FILE)


def _stamps() -> dict[str, float]:
    try:
        d = json.loads(path().read_text(encoding="utf-8"))
    except (OSError, ValueError, RecursionError):
        return {}
    a = d.get("assigned") if isinstance(d, dict) else None
    return {str(k): float(v) for k, v in a.items() if isinstance(v, (int, float)) and not isinstance(v, bool)} if isinstance(a, dict) else {}


def stamp(name: str, at: float) -> None:
    """`name` was handed an item at `at`. Never raises: a stamp that cannot be written costs only the tie-break."""
    if not name or _ro.is_read_only():
        return
    try:
        with _LOCK:
            cur = _stamps()
            cur[name] = float(at)
            keep = dict(sorted(cur.items(), key=lambda kv: kv[1])[-KEEP:])
            p = path()
            p.parent.mkdir(parents=True, exist_ok=True)
            tmp = p.with_name(f".{p.name}.{os.getpid()}.{threading.get_ident()}.tmp")
            _atomic.write_text(p, json.dumps({"assigned": keep}), tmp=tmp)
    except OSError:
        pass


def _renames() -> dict[str, str]:
    return {k.casefold(): v for k, v in _anc.roles_renamed().items()}


def builders(project: str) -> list[str]:
    """The project's own builders (mandate says build, maintain, merge or engineer), the lead first; a renamed builder under the name it answers to now. Own is anchors.own_listed: a builder only another
    page of the hub lists is another project's. A retired one is left out, a pane row of it that still reads as running or not."""
    ren = _renames()
    out: list[str] = []
    for c, _o, n in _handoff.handoff_ranked(project):
        cur = _anc.renamed_final(n, ren) or n
        if c < 2 and not any(cur.casefold() == o.casefold() for o in out):
            out.append(cur)
    return [n for n in _anc.own_listed(project, out)[0] if not _sr.retired(n)]


def _state(who: str, now: float, snap: Any) -> Any:
    """The agent-state snapshot's state of `who` (audit/agent_state.py `state_of`)."""
    _as = _hooks().audit_mod("agent_state")
    try:
        label = _sr._session_label(str(who or ""))
    except Exception:  # noqa: BLE001
        label = ""
    return _as.state_of(who, now, snap, (label,) if label else ())


def _front(who: str, project: str) -> bool:
    try:
        if not _telling.front_keeper(who, project)[0]:
            return False
        roles = _anc.session_roles()
        row = roles.get(_sr._role_name(roles, who) or "") or {}
        return row.get("role") == "front" and not row.get("retired") and bool(row.get("board_agent") or str(row.get("project") or "").strip("/") == str(project).strip("/"))
    except Exception:  # noqa: BLE001  — unreadable roles: not known to be front
        return False


def _loads(items: dict[str, dict[str, Any]], now: float, same) -> dict[str, int]:
    _hi = _hooks().audit_mod("hand_idle")
    return _hi.load_counts(_hi.busy_movers(items, now), same)


def _last_handed(items: dict[str, dict[str, Any]], name: str, same) -> float:
    best = 0.0
    for it in items.values():
        if not is_open(it):
            continue
        r = (meta_of(it)).get("handoff")
        if isinstance(r, dict) and isinstance(r.get("at"), (int, float)) and not isinstance(r.get("at"), bool) and same(r.get("to"), name):
            best = max(best, float(r["at"]))
    return best


def mapped(project: str) -> str:
    """The builder `[handoff.builder_by_page]` maps `project` to ("" when none): a hard override, never balanced."""
    return _agents._page_builder(project)


def admit(project: str, frm: str = "", tried: "tuple[str, ...] | list[str]" = (), items: "dict[str, dict[str, Any]] | None" = None, now: float | None = None,
          gid: str = "", write: bool = True) -> Admission:
    """The builder of `project` that takes an item handed over now. `frm`: the item's present mover (never picked), `tried`: builders it was already moved off (never picked). `items` and `now` are a pass's own read
    (None reads them). `write` False picks without stamping. → an Admission whose name is "" when the project has no usable builder."""
    now = time.time() if now is None else now
    out = Admission()
    names = builders(project) if _agents._builder_for(project) else []      # a project whose router is not live has no builder to hand to (agents._builder_agent)
    out.builders = len(names)
    if not names:
        return out
    m = mapped(project)
    if m:
        out.name, out.override = m, True
        return out
    same = _handoff.ho_same
    items = items if items is not None else _hooks().next_report_all(None, cached=False)      # the pick decides who a write gives the item to: every file is read
    load = _loads(items, now, same)
    stamps = _stamps()
    snap = _hooks().audit_mod("agent_state").snapshot() or {}
    try:
        idx = _sr._sessions_index()
    except Exception:  # noqa: BLE001
        idx = None
    cands = []
    for i, n in enumerate(names):
        st = _state(n, now, snap)
        try:
            dead = _handoff.handoff_pane(n, idx) if idx is not None else "the fleet's index was not read"
        except Exception as e:  # noqa: BLE001
            dead = f"its pane could not be checked ({e.__class__.__name__})"
        at = max([v for k, v in stamps.items() if same(k, n)] + [_last_handed(items, n, same)])
        cands.append(_rule.Cand(n, i, sum(c for k, c in load.items() if same(k, n)), i == 0, at, dead, _front(n, project), st.state, getattr(st, "why", "")))
    skip = [t for t in (*tried, frm) if t]
    pick = _rule.pick_builder(cands, skip, same=same)
    out.name, out.skipped, out.blind, out.full = pick.name, pick.skipped, pick.blind, pick.full
    if out.name and out.full:
        sp = request_spawn(gid, project, names[0])
        out.spawn = "" if sp.ok else f"none could be started ({sp.why})"
    if out.name and write:
        stamp(out.name, now)
    return out


def order(project: str, names: "list[str]", items: "dict[str, dict[str, Any]] | None" = None, now: float | None = None) -> list[str]:
    """`names` (the project's background agents, the builder before the rest) with the builders put in admission order (fewest open items, the lead after an equal non-lead, the longest since handed an item), the
    other background agents after them in their own order. For a picker with its own eligibility test (the idle hand-over's free builder, the orphan hand-over's live one) that takes the first fit. Never raises:
    a failed read gives `names` as they were."""
    try:
        now = time.time() if now is None else now
        bl = builders(project)
        same = _handoff.ho_same
        items = items if items is not None else _hooks().next_report_all(None, cached=False)      # the pick decides who a write gives the item to: every file is read
        load, stamps = _loads(items, now, same), _stamps()
        pos = {n: i for i, n in enumerate(names)}

        def k(n: str) -> tuple:
            i = next((j for j, b in enumerate(bl) if same(b, n)), -1)
            if i < 0:
                return (1, 0, 0, 0.0, pos[n])
            at = max([v for kk, v in stamps.items() if same(kk, n)] + [_last_handed(items, n, same)])
            return (0, sum(c for kk, c in load.items() if same(kk, n)), 1 if i == 0 else 0, at, pos[n])
        return sorted(names, key=k)
    except Exception:  # noqa: BLE001
        return list(names)


def place_new(meta: dict[str, Any], now: float | None = None) -> str:
    """A create that names no mover and no one else to take it (the caller has judged that the item stands on an agent): store the admitted builder as `metadata.mover` and a History line when the pick has
    something to say. A page the map names is stored the same way (a hard override, no History line). One builder is stored only when a sub-page lists it as its own: the derived default reads the top-level
    page, so it would name that page's builder. → the stored mover, "" when nothing was stored (no project, one builder, nobody usable)."""
    project = str(meta.get("project") or "").strip()
    if not project or meta.get("mover"):
        return ""
    now = time.time() if now is None else now
    try:
        a = admit(project, now=now)
    except Exception:  # noqa: BLE001  — a failed read leaves the derived default, as before
        return ""
    if not a.name or (a.builders < 2 and not _anc.own_listed(project, [a.name])[1]):
        return ""
    meta["mover"] = a.name
    if a.line():
        _stall.note(meta, now, a.line())
    return a.name


def pick_for(project: str, now: float | None = None, frm: str = "", tried: "tuple[str, ...]" = (), write: bool = True) -> str:
    """The builder a step or a wait names for `project` where it used to name the first one: the admitted builder, else the project's first (`agents._builder_agent`); "" when it has none. Never raises."""
    try:
        a = admit(project, frm=frm, tried=tried, now=now, write=write)
        if a.name:
            return a.name
    except Exception:  # noqa: BLE001
        pass
    return _agents._builder_agent(project)
