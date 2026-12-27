"""route.py: the `route` tool: a ruling on a notice delivered for a project."""
from __future__ import annotations

import time

from fastmcp.exceptions import ToolError

from stackshot.fleet.sessions_registry import _session_label
from stackshot.router import router as _router
from stackshot.router import router_live as _router_live
from stackshot.router import routing as _routing
from stackshot.service import member_scope as _scope
from stackshot.service.store import _load
from stackshot.web.auth import oauth as _oauth
from stackshot.web.page_debts import _session_id
from stackshot.web.publish import _publish
from stackshot.web.tools.text import _lead, load_text, _CHANGES
from stackshot.model.item import meta_of

_T = load_text("route")

_anchor_release = None      # set by register: the server's own, looked up at each call
_watch_label = None      # set by register: the server's own, looked up at each call


def _route_released(rel: list[str]) -> str:
    """The `route` reply's line about the items a ruling released: a held item is released from hold; an item whose stored wait the notice ended turned to its post-wake mover."""
    held, turned = [], []
    for g in rel:
        try:
            w = meta_of(_load(g)).get("woke")
        except Exception:  # noqa: BLE001
            w = None
        if isinstance(w, dict) and time.time() - float(w.get("at") or 0) < 120:
            turned.append(f"{g} turned to {_watch_label(str(w.get('to') or ''))}")
        else:
            held.append(g)
    out = f"\n({', '.join(held)} waited on this anchor and {'is' if len(held) == 1 else 'are'} unparked)" if held else ""
    return out + (f"\n({'; '.join(turned)}: its wait on this anchor ended)" if turned else "")


def _route(notice: str, ruling: str, to: str = "", reason: str = "", sender: str = "", member: str = "") -> str:
    ruling = ruling.strip().lower()
    if ruling == "passed" and not to.strip():
        raise ToolError("Refused: a notice that was passed names the agent it went to — to=<agent's session name>")
    try:
        project, n = _routing.rule(notice, ruling, to, reason, by=_session_label(_session_id(sender)) if sender.strip() else "", member=member)
    except KeyError:
        raise ToolError(f"Refused: no notice {notice!r} in the routing log — the id is the last word of the notice you received (\"notice a1b2c3d4e5f6\")")
    except ValueError as e:
        raise ToolError(f"Refused: {e}")
    wakes = _router.person_wakes(n) or (_router.person_wakes(n, True) and _router._anchor_busy(project, n, _router.Context()))      # a person's message wakes an item that waits on its anchor on any ruling, a bare laugh or ack only where an open item hangs on the anchor
    rel = _anchor_release(project, {**n, "person_wake": True} if wakes else n, by=sender) if ruling in ("passed", "merged") or wakes else []   # a held item that waited on this anchor comes back
    _publish()
    return (f"ruled {n['id']} ({project}): {n.get('ruling') or ruling}" + (f" to {to.strip()}" if to.strip() else "") + (f" — {n.get('reason')}" if n.get("reason") else "") + f".\n{n.get('label', '')}: {n.get('text', '')}"
            + _route_released(rel))


def _check_target(notice: str, to: str) -> None:
    """ToolError when `to` is neither one of this board's own sessions nor an agent that serves the notice's project. An unknown notice is left to `_route` to refuse."""
    hit = _routing.find(notice)
    if hit is None or _scope.own(to) or (_scope.reach(_scope.CALLER.get()) is None and to.casefold() in {a.casefold() for a in _router_live.agents_serving(hit[0])}):
        return
    raise ToolError(f"Refused: {to} is no agent of this board — to=<the session name of an agent of {hit[0]}>")


def _check_ruler(who: str, notice: str) -> None:
    """ToolError when the held caller `who` rules a notice that was not delivered to a session of their own: neither where it was first sent nor where a ruling passed it. An unknown
    notice is left to `_route` to refuse."""
    hit = _routing.find(notice)
    if hit is None:
        return
    n = hit[1]
    delivered = [str(n.get("to") or ""), str(n.get("ruled_to") or "") if n.get("ruling") == "passed" else ""]
    if not any(_scope.may_rule(who, to) for to in delivered if to):
        raise ToolError("Refused: you rule only a notice delivered to a session of yours — this one was not; its own recipient or an admin of the instance rules it")


def stackshot_route(notice: str, ruling: str, to: str = "", reason: str = "", sender: str = "") -> str:
    who = _oauth._who()
    member = ""
    if _scope.restricted(who):      # an admin rules any notice, to any target
        if _scope.held_member(who) and (to.strip() or ruling.strip().lower() == "passed"):      # passing a notice on starts a turn in the session named
            raise ToolError("Refused: a member passes no notice to a session. Put it on a board item instead: the one it concerns, or a new one.")
        _check_ruler(who, notice)
        if to.strip():      # an admin on a held connection: to this board's own alone
            _check_target(notice, to.strip())
        p = _scope.person(who)
        member = p.name if p else who
    return _route(notice, ruling, to, reason, sender, member)


def register(mcp, *, anchor_release, watch_label) -> None:
    """Adds the tool of this module to `mcp`, and takes the server's callables the bodies use."""
    global _anchor_release, _watch_label
    _anchor_release = anchor_release
    _watch_label = watch_label
    mcp.tool(name="route", description=_lead(_T.description("route")), annotations=_CHANGES)(stackshot_route)
