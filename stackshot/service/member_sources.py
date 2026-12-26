"""member_sources.py: what a member who is no admin of the instance may name on a shared board.

The server reads outside sources (repositories, pages, cloud sessions) with its own sign-ins and puts what it reads on the board. On a shared board a write by a caller member_scope.restricted holds (a member who is no admin of
the instance, or an agent listed as theirs), therefore names only what the board already has:

- a GitHub repository the board's config names, or one in an anchor that no such member added (a public repository is no exception: it may turn private);
- a Notion page or a Slack, Drive or Gmail link only as an anchor that no such member added;
- a cloud session (cse_…) only one an item already holds.

An admin of the instance, the board's other agents, a caller with sign-in off and every caller of a personal board are not asked. web/middleware.py asks `refusal` for every call that writes. The prose arguments (PROSE) are read
by no pass of the server, so a link there stays a link."""
from __future__ import annotations

import json
import re
from typing import Any

from stackshot.anchors import anchors as _anc
from stackshot.core import agentbox as _ab
from stackshot.core import config as _cfg
from stackshot.core import members as _members
from stackshot.service import member_scope as _scope
from stackshot.service import released as _released

PROSE = ("description", "links", "draft", "draft_head", "said", "happened", "brief", "outcome_text")      # no server pass reads a source out of these
NAMES_SOURCES = ("create", "update", "anchors")      # the tools whose arguments the server reads repositories and pages from
_REPO = re.compile(r"(?:github\.com[:/]+|github:)([\w.-]+/[\w.-]+)|(?<![\w/.-])([\w.-]+/[\w.-]+?)(?=(?:#|/pull/|/issues/)\d)", re.I)
_LINK = re.compile(r"(?:https?://|(?<![\w/])(?:slack|drive|gmail|notion):)[^\s<>()\[\]\"'`,]+", re.I)
_CLOUD = re.compile(r"(?<![A-Za-z0-9])cse_\w+")


def restricted(who: str) -> bool:
    """Is `who` (a signed caller, or an anchor's `by`) held as member_scope holds a caller? A `by` that is neither a member nor an address (a session's name, say) is nobody's; an address no member has counts: a member who has since left."""
    if not who.startswith((_scope.AGENT, _scope.MACHINE)) and _scope.person(who) is None and ("@" not in who or " " in who):
        return False
    return _scope.restricted(who)


def _strings(value: Any) -> list[str]:
    """Every string in an argument, the keys of a table and the values inside a JSON text included."""
    if isinstance(value, dict):
        return [s for k, v in value.items() for s in _strings(k) + _strings(v)]
    if isinstance(value, (list, tuple)):
        return [s for v in value for s in _strings(v)]
    if not isinstance(value, str):
        return []
    if value.lstrip()[:1] in ("[", "{"):
        try:
            return [value, *_strings(json.loads(value))]
        except (ValueError, RecursionError):
            pass
    return [value]


def _repo(name: str) -> str:
    return _cfg.canon_repo(name.rstrip(".").removesuffix(".git"))


def _repos(text: str) -> set[str]:
    return {_repo(a or b) for a, b in _REPO.findall(text)}


def _ids(names: list[str]) -> set[str]:
    """The anchor ids of these names (a link or a raw id each), GitHub's left to _repos."""
    found = {_anc.anchor_id(_anc.split_fragment(n.strip())[0]) for n in names}
    return {a for a in found if a and not a.startswith("github:")}


def _held_sessions() -> set[str]:
    out: set[str] = set()
    for item in _anc.items():
        meta = item.get("metadata") or {}
        said = [e.get("session") for e in meta.get("said") or [] if isinstance(e, dict)]
        for v in [item.get("owner"), *(meta.get(k) for k in ("owner", "mover", "then", "agent", "observers", "contact")), *said]:
            out.update(m for s in _strings(v) for m in _CLOUD.findall(s))
    return out


def refusal(tool: str, args: Any, who: str) -> str:
    """Why this call of `who` is refused, "" when it is not."""
    if _cfg.board_kind() != "shared" or not restricted(who) or not isinstance(args, dict):
        return ""
    sessions = {m for s in _strings(args) for m in _CLOUD.findall(s)}
    if sessions and (new := sorted(sessions - _held_sessions())):
        return _say(f"the cloud session {new[0]}", "Name a session by its name")
    if tool not in NAMES_SOURCES:
        return ""
    keys = ("project", "add") if tool == "anchors" else [k for k in args if k not in PROSE]
    texts = [s for k in keys for s in _strings(args.get(k))]
    repos = set().union(*map(_repos, texts))
    ids = _ids(texts if tool == "anchors" else [t.rstrip(".;:!?") for s in texts for t in _LINK.findall(s)])
    if not repos and not ids:
        return ""
    held = [_anc.anchor_id(_anc.split_fragment(str(e.get("url") or ""))[0]) or "" for es in _anc.load().values() for e in es if not restricted(str(e.get("by") or ""))]
    released = [r for r, co in _cfg.released_repos().items() if not (isinstance(co, _cfg.RemoteCheckout) and _ab.withheld())]      # an ssh entry a withheld board does not use admits no name
    own = [str(_cfg.get("github", "issues_repo") or ""), _released._own_repo(), *released, *(str(r) for r in _cfg.get("green_pr", "repos") or [])]
    allowed = {_repo(r) for r in own if r} | {_repo(re.split(r"[#@]", a[len("github:"):])[0]) for a in held if a.startswith("github:")}
    if new := sorted(repos - allowed):
        return _say(f"the repository {new[0]}", "An admin of the instance can anchor it first")
    if new := sorted(ids - set(held)):
        return _say(new[0], "An admin of the instance can anchor it first")
    return ""


def _say(what: str, then: str) -> str:
    return f"Refused: {what} is not on this board. The server reads it with its own sign-ins, so on a shared board a member who is no admin of the instance names only what the board already has. {then}; nothing was written."
