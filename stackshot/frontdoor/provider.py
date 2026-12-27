"""provider.py: the one tool set of the front door, and the routing of a call to a board or the brain.

A FastMCP `Provider` lists the tools of the caller's own backends and hands out tools that carry each call to the backend it belongs to:

  * The tool list holds every tool any of the caller's boards offers (a tool several have is listed once, as the first of them in config order gives it), plus the brain's tools when the caller is a member
    of the brain. A call that lands on a board whose listing lacked the tool is refused (`not_on_board`) and goes to no other board. Every board
    tool has its schema as the board gives it with one more property, `board` (optional: left out, the call goes to the caller's only board). The list
    shows only the caller's own backends, each listed and health-checked at the time; a backend that does not answer is named in a warning to the client
    and left out, and the list fails (`none of your boards answered ...`) only when none answers.
  * A call names its board (`board`) or defaults to the caller's only one. The refusals are `ToolError` text a client shows as it is (REFUSALS below).
  * A brain tool also takes the optional `board`, which names the board whose brain the call is for (a brain's `board` in the config, else its name), whether
    one brain is configured or several. Left out, the call goes to the caller's only brain; a caller on several must name one. It is not passed on to the brain.
    A brain tool with a `board` property of its own is passed through as it is when one brain is configured, and is not offered when several are.
  * A personal brain (`personal = true`) has exactly one member in the members file and is reached by that member, and by an agent of the brain's board whose key is marked as that member's own
    (`core/frontdoor_identity.py`), and by nobody else, whatever the file says of others: with two members listed,
    nobody reaches it (and the front door does not start with the file so at its start). Every route to a brain is `Door.brain_for(caller, requested)`; a brain that is not the caller's gets
    the answer a name that does not exist gets, and a board of the caller's own with no brain for the caller is answered as that (`no_brain_here`), from the caller's boards and brains alone. A server-side call of a backend carries a caller (`Backends.client`); with none it reaches a shared brain only.
  * A tool that is not in the caller's list is not offered: a brain credential limited to read and write lists no admin tool, so the call is refused as one
    the connection does not have (`app.py` maps the NotFoundError FastMCP raises for it).
  * A marked agent is offered less than its member: only the brain tools in AGENT_BRAIN_TOOLS (a list of what is allowed, so a tool a brain gains later is refused), and no call with a switch in
    AGENT_REFUSED_ARGS set. Its member has to be on the board, joined and not removed (`core/invites.py` `agent_member_in`). On top of that it is held to its member's `[frontdoor.members]`
    rule (`withheld_tools`, and `only_backends` with no app that lifts it).

The backend of a call travels in a `ContextVar` that `DoorTool.run` sets for the length of the call; the client factory the proxy tool is built with reads it,
so two concurrent calls of one session, or of two, never share a backend or a caller.
"""
from __future__ import annotations

import asyncio
import contextvars
import copy
import re
import time
from typing import Any

from fastmcp.exceptions import NotFoundError, ToolError
from fastmcp.server.dependencies import get_context, get_http_headers
from fastmcp.server.providers import Provider
from fastmcp.server.providers.proxy import ProxyTool
from mcp.shared.exceptions import MCPError

from stackshot.core import access_log as _access, board_addresses as _addresses, board_names as _names
from stackshot.core import frontdoor_identity as _ident, invites as _invites
from stackshot.core.frontdoor_config import MemberRule, Settings, agent_backends
from stackshot.core.frontdoor_identity import NOT_MEMBER_CODE
from stackshot.frontdoor import config as _config, infer as _infer, page_notice as _notice
from stackshot.frontdoor.backend import Backends, NotMember, log
from stackshot.frontdoor.skills_area import SkillsArea

LIST_CACHE_SECONDS = 60.0        # how long a caller's tool objects are reused by the calls that follow a listing
MISS_RECHECK_SECONDS = 5.0       # a call to a tool the caller's last listing did not have lists again only when that listing is older than this
_ASKED = re.compile(r"[a-z0-9][a-z0-9-]{0,60}")      # the shape of a board name: the only text of a call's `board` that a log line keeps
LIST_CACHE_MAX = 256             # callers kept; the oldest are dropped past it
BOARD_PARAM = {"type": "string", "title": "Board",
               "description": "The board this call is for, by its name (the name in its web address, or one of its aliases). Optional when you are on only one board. When you are on several it is still optional if the call names its board itself: an item id written <board>#N, a bare id in one board's form, or a `to` that only one of your boards has; otherwise required (the refusal names the boards and the fix). A board that does not answer, or an item id and a `to` of different boards, make it required too. An item id written <board>#N of another of your boards wins over this on get and get_file; a write is refused."}
BRAIN_PARAM = {"type": "string", "title": "Board",
               "description": "The board whose brain this call is for, by its name (the name in its web address). Optional when you are on only one brain; required when you are on several (the refusal names them)."}


# What an agent key may do in its member's personal brain: read pages, and add to or edit them. Named one by one, so a delete, a secret or stored-file read, a setting, an admin or source tool and a tool the brain gains later
# are neither listed nor run for an agent.
AGENT_BRAIN_TOOLS = frozenset("get_page fetch list_pages search query search_exact resolve_slugs get_tags get_links get_backlinks get_timeline traverse_graph get_write_request "
                              "put_page edit_page append_page add_tag add_link add_timeline_entry".split())
# The switches of those tools that take content away, write past the revision check, or read what was deleted or set aside: refused from an agent when set.
AGENT_REFUSED_ARGS = ("force", "allow_empty", "allow_shrink", "drop_timeline", "rename_from", "include_deleted", "include_quarantined")


# The text a client shows for each refusal. A refusal is a ToolError: the connection stays usable and the other boards are unaffected.
def board_required(mine: list[str]) -> str:
    return f"board required: you are on {len(mine)} boards ({', '.join(mine)}); pass board={_infer.quoted(mine)} on this call."


def not_your_board(board: str, mine: list[str]) -> str:
    return f"board '{board}' is not one of your boards. You are on: {', '.join(mine)}."


def no_brain_here(board: str, mine: list[str]) -> str:
    """The refusal of a brain tool that names a board of the caller's for which the caller has no brain. It says nothing of whether that board has one for somebody else."""
    return (f"board '{board}' has no brain here for you. For its brain, use that brain's own connector, if you have one. "
            f"Brain tools here answer for: {', '.join(mine)}.")


NOT_A_MEMBER = "you are not a member of any board."
# The board tools that only read the item their `item_id` names: an id of another of the caller's boards takes them there. Any other tool with such an id is refused.
READS_BY_ID = frozenset({"get", "get_file"})


class BoardMismatch(ToolError):
    """A write whose item id names one of the caller's boards and whose `board` names another."""


def board_mismatch(item: str, right: str, asked: str) -> str:
    return f'item "{item}" is on board "{right}", not "{asked}": pass board="{right}" or leave board out.'


def actor_of(user: str | None) -> str:
    """The name an access-log line gives the caller: a member's key, `agent:<name>` for an agent signed in by its key, nothing for an identity that is an address (it is no member's key) or for none."""
    agent = _ident.agent_of(user)
    return f"agent:{agent[1]}" if agent else (user if user and "@" not in user else "")


def caller_of(user: str | None) -> str | None:
    """The caller as a log line of the front door names it: `agent:<name>` for an agent signed in by its key, else the identity as it is."""
    return actor_of(user) if _ident.agent_of(user) else user


def not_a_member(user: str | None) -> str:
    """The refusal of a caller who is on no backend: it names the address that signed in, and the reason where a registration refused the sign-in."""
    agent = _ident.agent_of(user)
    if agent:
        return f"this agent key is for board '{agent[0]}', which this front door does not serve."
    barred = _ident.barred_of(user)
    if barred:
        return f"{NOT_A_MEMBER} {barred[1]} signed in and is not let in. {_ident.REFUSALS[barred[0]]}"
    return f"{NOT_A_MEMBER} The address that signed in: {user}." if user and "@" in user else NOT_A_MEMBER


def none_answered(names: list[str]) -> str:
    return f"none of your boards answered ({', '.join(names)}). Check /healthz."


def refused_caller(e: object) -> bool:
    """True for a board's answer that the caller is none of its members (the board is up)."""
    return isinstance(e, MCPError) and e.code == NOT_MEMBER_CODE


def did_not_answer(kind: str, name: str, unreachable: bool, detail: str) -> str:
    how = "unreachable" if unreachable else "error: " + detail
    return (f"board '{name}' did not answer ({how}). Other boards you are on are unaffected." if kind == "board"
            else f"brain '{name}' did not answer ({how}). Your boards are unaffected.")


def not_offered(tool: str) -> str:
    return (f"tool '{tool}' is not offered to this connection (its credential is limited to what the tool list shows; "
            f"admin-scoped tools are not part of it).")


def agent_may_not(tool: str, switches: list[str]) -> str:
    return f"tool '{tool}' with {', '.join(switches)} is not offered to an agent key: an agent reads pages and adds to or edits them. Call it without."


def not_on_board(tool: str, board: str, others: list[str]) -> str:
    return (f"board '{board}' does not offer the tool '{tool}', so the call was not made. Of your boards, it is offered by: {', '.join(others)}. "
            f"To use it there, pass board={_infer.quoted(others)}.")


def with_board(schema: dict[str, Any], param: dict[str, Any] = BOARD_PARAM) -> dict[str, Any] | None:
    """`schema` (a tool's input schema) with the optional `board` property added; None when the tool already has a property of that name."""
    s = copy.deepcopy(schema)
    props = s.setdefault("properties", {})
    if "board" in props:
        return None
    props["board"] = dict(param)
    return s


class Door:
    """The runtime of one front door: its settings, its backends and who the caller of the request in hand is."""

    def __init__(self, settings: Settings, backends: Backends | None = None):
        self.settings = settings
        self.backends = backends or Backends(settings)
        self.backends.may_read = self.may_read
        self.backends.signed_as = self.signed_as
        self.skills = SkillsArea(settings)      # who writes the shared skills of a brain (skills_area.py); inert for a brain with no skills_owner or skills_editors
        self.backend: contextvars.ContextVar[str] = contextvars.ContextVar("frontdoor_backend")
        self.caller_var: contextvars.ContextVar[str] = contextvars.ContextVar("frontdoor_caller")
        self.instructions: Any = None      # set by app.build: the Instructions of this door
        self.probe: Any = None      # (board id, caller, item, recipient) -> a board's answer to `GET /frontdoor/owns`, or None; None here is the real question over HTTP (infer.py); a test puts its own
        self.board_tools: dict[str, frozenset[str]] = {}      # {board id: the names of the tools it last listed}
        self.notices: set[asyncio.Task] = set()      # the page-written calls to a board still running (page_notice.py); held so a task is not collected before it ends

    def page_written(self, brain: str, caller: str | None, tool: str, args: dict[str, Any]) -> None:
        """After a brain write that changed a page's file succeeded: tell the board in the background, so the reply to the client never waits on it or fails by it."""
        try:
            bodies = _notice.written(tool, args)
            if bodies and caller:
                t = asyncio.get_running_loop().create_task(_notice.notify(self.backends, brain, caller, bodies))
                self.notices.add(t)
                t.add_done_callback(self.notices.discard)
        except Exception as e:      # noqa: BLE001  (a note that cannot even start is a log line, never a failed call)
            log.warning("page-written %s: %s: %s", tool, type(e).__name__, str(e)[:120])

    def _identity_header(self) -> tuple[str, str]:
        """(the app, the identity) the identity header of the request in hand holds (`frontdoor_identity.app_of`); ("", "") with no request, or no such header."""
        v = get_http_headers(include={self.settings.identity_header}).get(self.settings.identity_header, "")
        return _ident.app_of(v.strip())

    def caller(self) -> str | None:
        """The caller of the request in hand: the identity the reverse proxy set; None with no request, or no such header."""
        return self._identity_header()[1] or None

    def held_to(self, user: str | None) -> frozenset[str] | None:
        """The backends the connection in hand is held to for the member `user` (`[frontdoor.members]` `only_backends`), None when it is not held. It is held unless the request says an app that
        `full_access_apps` names: the host of the callback address the sign-in was made with, which the sign-in service writes from the board's record of the grant. No request, no app: held.
        An agent marked as the member's own has no app, so it is held."""
        rule = self.rule_of(user)
        if rule is None or rule.only is None:
            return None
        app, who = self._identity_header()
        return None if not _ident.agent_of(user) and who == user and app in rule.full_apps else rule.only

    def rule_of(self, user: str | None) -> MemberRule | None:
        """The `[frontdoor.members]` rule `user` is held to: their own, or, for an agent whose key is marked as a member's own, that member's."""
        return self.settings.members.get(_ident.agent_member(user) or user or "")

    def withheld(self, user: str | None) -> frozenset[str]:
        """The tool names the member `user`, or an agent marked as theirs, is not offered."""
        rule = self.rule_of(user)
        return rule.withheld if rule else frozenset()

    def signed_as(self, user: str) -> str:
        """The identity signed to a board for `user`: a held connection is said so, and the board holds it to its own. An agent's identity goes as it is: the board reads no other shape of it."""
        return user if _ident.agent_of(user) or self.held_to(user) is None else _ident.own_only(user)

    def members(self) -> dict[str, list[str]]:
        """{member: [backend names]}, read now. A members file that cannot be read makes nobody a member (and is said in the log), never everybody."""
        try:
            return _config.read_members(self.settings.members_file)
        except _config.FileError as e:
            log.error("members: %s", e)
            return {}

    def backends_of(self, user: str | None) -> list[str]:
        """The backends `user` is a member of, in the order the config lists them; a name in the members file that no backend has is left out. A personal brain is one of them only for the one
        member the file lists for it: with none or two or more listed it is nobody's (said in the log), never everybody's."""
        agent = _ident.agent_of(user)
        if agent:      # an agent signed in by its key is on its one board and on no other; it is no member, so the members file is not read for it unless its key is marked
            boards, brains = agent_backends(self.settings, agent[0], self.name_of)
            on = [b.name for b in boards]
            member = _ident.agent_member(user)
            if member and on and brains:      # a key marked as a member's own agent: that board's personal brain too, while that member is in (on the board, joined, not removed) and the file lists them and nobody else for it (read at each call)
                members = self.members()
                if set(on) & set(members.get(member, [])) and _invites.agent_member_in(self.settings.members_file, member, int(agent[2]) / 1000):
                    on += [b.name for b in brains if self._sole(b.name, member, members)]
                else:
                    log.warning("agent %s of board %s: the member its key is marked for is not a joined member of the board, or the key is older than their removal: no personal brain", agent[1], agent[0])
            only = self.held_to(user)
            return [b.name for b in self.settings.backends if b.name in on and (only is None or b.name in only)]
        members = self.members()
        mine = members.get(user, []) if user and not _ident.barred_of(user) else []
        only = self.held_to(user)
        return [b.name for b in self.settings.backends if b.name in mine and (only is None or b.name in only) and (not b.personal or self._sole(b.name, user, members))]

    def _sole(self, brain: str, user: str | None, members: dict[str, list[str]]) -> bool:
        who = [m for m, names in members.items() if brain in names]
        if len(who) != 1:
            log.error("personal brain %s lists %d members (%s): it is served to nobody until the members file lists exactly one", brain, len(who), ", ".join(who) or "none")
        return who == [user]

    def may_read(self, backend: str, caller: str) -> bool:
        """Whether a call made for `caller` may open `backend` (`Backends.client` asks for a personal brain): the caller is on it by the rules above."""
        return backend in self.backends_of(caller)

    def boards_of(self, user: str | None) -> list[str]:
        return [n for n in self.backends_of(user) if self.backends.by_name[n].kind == "board"]

    def name_of(self, backend: str) -> str:
        """The one name a board goes by in this connection's text and in a call's `board` argument: its name in its web address (core/board_addresses.py: the addresses file, else the backend's `address`), else
        its id. A brain, and a name no backend has, is its own name."""
        b = self.backends.by_name.get(backend)
        if b is None or b.kind != "board":
            return backend
        file = _addresses.stored(self.settings.members_file).get(backend, "") if self.settings.members_file else ""
        return _addresses.resolve(backend, b.address, file)

    def pick(self, ids: list[str], board: str) -> str | None:
        """The one of `ids` (board ids) a call's `board` names: the id itself, else its name (compared lower-case, as names are); None when it names none."""
        if board in ids:
            return board
        low = board.lower()
        hit = next((n for n in ids if self.name_of(n).lower() == low), None)
        if hit is not None:
            return hit
        return next((n for n in ids if low in self.aliases_of(n)), None)      # an alias of this machine's own board (`[board] aliases`) names it too

    def aliases_of(self, backend: str) -> tuple[str, ...]:
        """The aliases (`[board] aliases`, core/board_names.py) of the board `backend`: those of the config for the board backend that is this machine's own board, none for any other."""
        b = self.backends.by_name.get(backend)
        if b is None or b.kind != "board" or b not in _config.own_boards(self.settings):
            return ()
        name = self.name_of(backend)
        return _names.aliases_of(name, own=name)

    def brains_of(self, user: str | None) -> list[str]:
        return [n for n in self.backends_of(user) if self.backends.by_name[n].kind == "brain"]

    def brain_of(self, user: str | None) -> str | None:
        return next(iter(self.brains_of(user)), None)

    @property
    def several_brains(self) -> bool:
        """True when the config has more than one brain: a brain tool with a `board` parameter of its own then cannot be offered."""
        return len(self.settings.brains()) > 1

    def brain_for(self, caller: str | None, requested: Any = None, tool: str = "") -> str:
        """The one function every route to a brain goes through: the brain a call of the brain tool `tool` made for `caller` goes to (`requested` is the call's `board` argument, None for none),
        or a ToolError whose text the client shows as it is. Only a brain the caller is a member of can come out: a brain that exists and is not the caller's gets the answer of a name
        that does not exist, so nothing tells a caller that another person's brain is there. A board the caller is on with no brain for them is told that (`no_brain_here`); the answer rests on
        the caller's own boards and brains alone."""
        user, board = caller, requested
        mine = self.brains_of(user)
        if not mine:
            raise ToolError(not_a_member(user) if not self.backends_of(user) else not_offered(tool))
        labels = {self.backends.by_name[n].label: n for n in mine}
        shown = [self.name_of(label) for label in labels]
        if board is None or board == "":
            if len(mine) == 1:
                return mine[0]
            raise ToolError(board_required(shown))
        label = self.pick(list(labels), board) if isinstance(board, str) else None
        if label is None:
            own = self.pick(self.boards_of(user), board) if isinstance(board, str) else None
            raise ToolError(no_brain_here(self.name_of(own), shown) if own else not_your_board(str(board)[:60], shown))
        return labels[label]

    def resolve(self, user: str | None, board: Any) -> str:
        """The board a call goes to, or a ToolError whose text the client shows as it is."""
        mine = self.boards_of(user)
        if not mine:
            raise ToolError(not_a_member(user))
        shown = [self.name_of(n) for n in mine]
        if board is None or board == "":
            if len(mine) == 1:
                return mine[0]
            raise ToolError(board_required([self.name_of(n) for n in mine]))
        name = self.pick(mine, board) if isinstance(board, str) else None
        if name is None:
            raise ToolError(not_your_board(str(board)[:60], [self.name_of(n) for n in mine]))
        return name

    async def route(self, user: str | None, args: dict[str, Any], tool: str = "") -> str:
        """The board a call of the board tool `tool` goes to; takes `board` out of `args`. An explicit `board` wins; a caller on one board needs none; a caller on several gets it from the call's own words
        (infer.py: a qualified item id, a bare id in one board's form, a recipient one board has), and is refused, the choices named, only when those leave it open. One exception to the first: an item id that
        names another of the caller's boards than `board` does takes a read (READS_BY_ID) to the id's board and refuses any other tool. Only the caller's own boards are compared, so an id of any other
        board goes where `board` says, like an id of no board."""
        board = args.pop("board", None)
        mine = self.boards_of(user)
        item = args.get(_infer.ITEM_ARG)
        word = _infer.split_id(item)[0] if isinstance(item, str) else ""
        if word and self.held_to(user) is not None and self.pick(mine, word) is None and self.pick([b.name for b in self.settings.boards()], word) is not None:
            raise ToolError(not_your_board(word[:60], [self.name_of(n) for n in mine]))      # a held connection reads and writes no id of a board outside its hold
        if board in (None, "") and len(mine) > 1:
            return await _infer.infer(self, user, mine, args)
        name = self.resolve(user, board)
        right = self.pick(mine, word) if word else None
        if right is None or right == name:
            return name
        if tool in READS_BY_ID:
            return right
        raise BoardMismatch(board_mismatch(item.strip()[:80], self.name_of(right), self.name_of(name)))

    def refused_call(self, user: str | None, tool: str, asked: Any, brain: bool, mismatch: bool = False, absent: bool = False) -> None:
        """One access-log line (rate-limited: `access_log.refusal`) for a call that could not be placed on a board: the member (or the address that signed in), the tool and the reason, never
        the board text the caller typed."""
        agent = _ident.agent_of(user)
        if agent and (asked not in (None, "") or not self.backends_of(user)):      # an agent that names a board that is not its own, or whose board this door does not serve: said in words (the same words as for any caller), and logged with the agent, its board and the tool
            seen = str(asked or "").casefold()
            _access.event(_ident.AGENT_REFUSED_EVENT, "refused", reason=_ident.AGENT_WRONG_BOARD, actor=agent[1].casefold(), board=agent[0], tool=tool, detail={"asked": seen if _ASKED.fullmatch(seen) else "?"})      # one line each time: a refusal of an agent is never held back
            return
        barred = _ident.barred_of(user)
        who = user or ""
        if agent:
            who = ""
        if barred:
            who, reason = "", "not_admitted"      # the address that signed in is never written: this is a refusal of a person who is no member
        else:
            reason = ("not_offered" if absent else "board_mismatch" if mismatch else "not_member" if not self.backends_of(user) else "not_offered" if brain and not self.brains_of(user)
                      else "unknown_board" if asked not in (None, "") else "board_required")
        if "@" in who:
            who = ""      # an identity that is an address, not a member's key: no actor
        _access.refusal("call", reason=reason, actor=actor_of(user) if agent else who, tool=tool)

    async def warn(self, msg: str) -> None:
        """Tell the client (a log message of the request in hand) and the log."""
        log.warning("%s", msg)
        try:
            await get_context().warning(msg)
        except Exception:      # noqa: BLE001  (no request in hand, or a client that takes no log messages: the log line is what is left)
            pass


class DoorTool(ProxyTool):
    """A backend's tool as the front door lists it: a call is routed by `board` (a board's tool) or goes to the brain (a brain's tool: by `board` too, unless the tool has a `board` of its own)."""
    _door: Any = None
    _brain: str | None = None        # the brain a brain tool was listed from; None for a board's tool
    _routed: bool = False            # a brain tool the door added `board` to: the call's `board` picks the brain and is taken out of the call
    _on: frozenset[str] = frozenset()          # a board's tool: the caller's boards that listed it
    _listed: frozenset[str] = frozenset()      # a board's tool: the caller's boards that answered that listing; one that did not is asked, and answers for itself

    async def run(self, arguments: dict[str, Any], context: Any = None) -> Any:
        door: Door = self._door
        user = door.caller()
        args = dict(arguments)
        asked = args.get("board")
        try:
            if self._brain is None:
                name = await door.route(user, args, self.name)
            elif self._routed:
                name = door.brain_for(user, args.pop("board", None), self.name)
            else:
                name = door.brain_for(user, None, self.name)      # the tool's `board` is its own and goes to the one brain configured
        except ToolError as e:
            door.refused_call(user, self.name, asked, self._brain is not None, isinstance(e, BoardMismatch))
            raise
        if self._brain is None and name in self._listed and name not in self._on:
            door.refused_call(user, self.name, asked, False, absent=True)
            others = [door.name_of(n) for n in door.boards_of(user) if n in self._on]
            raise ToolError(not_on_board(self.name, door.name_of(name), others))
        if self._brain is not None and _ident.agent_of(user) and (switches := [k for k in AGENT_REFUSED_ARGS if args.get(k)]):      # which tools an agent gets is decided at the listing; their switches here
            _access.call(actor_of(user), door.name_of(name), self.name, "refused", "agent_argument")
            raise ToolError(agent_may_not(self.name, switches))
        note = None
        if self._brain is not None:
            try:
                args, note = door.skills.gate(name, caller_of(user), self.name, args)      # a refusal is a ToolError; an allowed write under the skills area is logged when it ends
            except ToolError:
                _access.call(actor_of(user), door.name_of(name), self.name, "refused", "skills_gate")
                raise
        if self._brain is not None and door.backends.by_name[name].personal:
            log.info("personal brain call: caller=%s brain=%s tool=%s", caller_of(user), name, self.name)      # every use of a personal brain leaves a line: a use by anyone but its person would show
        outcome = "failed"
        seen = ("error", "backend_failed")      # what the access log says of this call unless a branch below says better
        who = actor_of(user)      # a member's key, or agent:<name>; an identity that is an address is not written
        done = False      # the backend answered: a later exception is not the call's
        t_b, t_c = door.backend.set(name), door.caller_var.set(user or "")
        try:
            res = await super().run(args, context)
            done = True
            outcome = "brain-error" if getattr(res, "is_error", False) else "written"
            seen = ("error", "tool_error") if getattr(res, "is_error", False) else ("ok", "")
            if self._brain is not None and not getattr(res, "is_error", False):      # a brain's error result passes through as it is: nothing was written
                door.page_written(name, user, self.name, args)
            return res
        except ToolError:
            if not done:
                seen = ("error", "tool_error")      # the backend's own tool error, or a refusal inside it
            raise
        except asyncio.CancelledError:
            seen = ("canceled", "")
            raise
        except NotMember:      # the members file changed between the check and the connection: the answer of a caller who is no member
            seen = ("refused", "not_member")
            raise ToolError(not_a_member(user)) from None
        except NotFoundError:
            seen = ("error", "no_such_tool")
            raise ToolError(f"board '{door.name_of(name)}' has no tool '{self.name}'." if self._brain is None else not_offered(self.name)) from None
        except Exception as e:      # noqa: BLE001  (a backend's own tool error is a ToolError above: this is the transport, the credential or the backend failing)
            h = await door.backends.health(name, force=True)
            log.warning("call %s backend=%s: %s: %s; health=%s", self.name, name, type(e).__name__, str(e)[:120], h)
            raise ToolError(did_not_answer(door.backends.by_name[name].kind, door.name_of(name), not h["ok"], str(e)[:160])) from e
        finally:
            door.backend.reset(t_b)
            door.caller_var.reset(t_c)
            _access.call(who, door.name_of(name), self.name, *seen)
            if note is not None:
                note.finish(outcome)


class DoorProvider(Provider):
    def __init__(self, door: Door):
        super().__init__()
        self.door = door
        self._cache: dict[tuple[str, bool], tuple[float, dict[str, DoorTool]]] = {}      # keyed by (member, whether the connection is held)

    def _factory(self) -> Any:
        d = self.door
        return lambda: d.backends.client(d.backend.get(), d.caller_var.get(), bound_handshake=True)

    async def _tools(self, warn: bool) -> dict[str, DoorTool]:
        d = self.door
        user = d.caller()
        if user is None:      # the server's own start-up listing has no caller: nothing to list
            return {}
        mine = d.backends_of(user)
        if not mine:
            d.refused_call(user, "", None, False)      # a caller on no board is refused at the listing and at the lookup of a tool alike
            raise ToolError(not_a_member(user))

        limit = d.settings.backend_timeout_seconds

        async def listing(n: str) -> Any:
            if d.backends.by_name[n].personal:
                log.info("personal brain call: caller=%s brain=%s tool=%s", caller_of(user), n, "tools/list")
            async with d.backends.client(n, user) as c:
                return await c.list_tools()

        async def one(n: str) -> Any:
            # A backend that accepts a connection and never answers must not hold the caller's other boards: the wait is bounded, and a timeout is the
            # backend not answering, like a refused connection (it is skipped for this request and asked again at the next).
            try:
                return await asyncio.wait_for(listing(n), limit)
            except asyncio.TimeoutError:
                raise TimeoutError(f"no answer in {limit:g} s") from None
        res, health = await asyncio.gather(asyncio.gather(*(one(n) for n in mine), return_exceptions=True), asyncio.gather(*(d.backends.health(n) for n in mine)))
        ok = {n: r for n, r in zip(mine, res) if not isinstance(r, BaseException)}
        refused = {n for n, r in zip(mine, res) if d.backends.by_name[n].kind == "board" and refused_caller(r)}
        for n, r, h in zip(mine, res, health):
            if isinstance(r, BaseException):
                msg = (f"board '{d.name_of(n)}' refused this caller: {str(r)[:200]}" if n in refused else
                       f"{d.backends.by_name[n].kind} '{d.name_of(n)}' did not list its tools ({type(r).__name__}: {str(r)[:200]}); health={h}. "
                       f"Its tools are not missing, the {d.backends.by_name[n].kind} is down.")
                if warn:
                    await d.warn(msg)
                else:
                    log.warning("%s", msg)
        if not ok:
            raise ToolError(str(res[0]) if len(refused) == len(mine) else none_answered([d.name_of(n) for n in mine]))      # every board refused the caller: the first one's own sentence, as for a refused call
        out: dict[str, DoorTool] = {}
        boards = [n for n in ok if d.backends.by_name[n].kind == "board"]
        if boards:
            sets = {n: frozenset(t.name for t in ok[n]) for n in boards}
            if len(set(sets.values())) > 1:
                log.warning("the tool sets of the boards differ: %s; the list holds every tool any of them has", {n: sorted(v) for n, v in sets.items()})
            d.board_tools.update(sets)
            tools: dict[str, Any] = {}
            for n in boards:
                for t in ok[n]:
                    tools.setdefault(t.name, t)
            for t in tools.values():
                pt = DoorTool.from_mcp_tool(self._factory(), t)
                schema = with_board(pt.parameters)
                if schema is None:
                    log.error("board tool %s has a `board` parameter of its own, so it is not offered: the front door routes by that name", t.name)
                    continue
                pt._door, pt._brain = d, None
                pt._on, pt._listed = frozenset(n for n in boards if t.name in sets[n]), frozenset(boards)
                out[pt.name] = pt.model_copy(update={"parameters": schema})
        brains = [n for n in d.brains_of(user) if n in ok]
        if brains:
            brain = brains[0]
            if len({tuple(sorted(t.name for t in ok[n])) for n in brains}) > 1:
                log.warning("the tool sets of the brains differ: %s; the list is the first answering brain's", {n: sorted(t.name for t in ok[n]) for n in brains})
            for t in ok[brain]:
                if _ident.agent_of(user) and t.name not in AGENT_BRAIN_TOOLS:
                    continue
                if t.name in out:
                    log.warning("brain tool %s has the name of a board tool, so it is not offered", t.name)
                    continue
                pt = DoorTool.from_mcp_tool(self._factory(), t)
                schema = with_board(pt.parameters, BRAIN_PARAM)
                if schema is not None:
                    pt = pt.model_copy(update={"parameters": schema})
                elif d.several_brains:
                    log.error("brain tool %s has a `board` parameter of its own, so it is not offered: the front door routes by that name", t.name)
                    continue
                pt._door, pt._brain, pt._routed = d, brain, schema is not None
                out[pt.name] = pt
        for name in d.withheld(user):
            out.pop(name, None)      # not listed, so a call of it finds no tool either
        key = (user, d.held_to(user) is not None)
        self._cache[key] = (time.monotonic(), out)
        if len(self._cache) > LIST_CACHE_MAX:
            for k, _ in sorted(self._cache.items(), key=lambda kv: kv[1][0])[:len(self._cache) - LIST_CACHE_MAX]:
                del self._cache[k]
        return out

    async def _list_tools(self) -> list[DoorTool]:
        return list((await self._tools(warn=True)).values())

    async def _get_tool(self, name: str, version: Any = None) -> DoorTool | None:
        user = self.door.caller()
        have = self._cache.get((user or "", self.door.held_to(user) is not None))
        age = time.monotonic() - have[0] if have else LIST_CACHE_SECONDS + 1
        if have is None or age > LIST_CACHE_SECONDS or (name not in have[1] and age > MISS_RECHECK_SECONDS):
            tools = await self._tools(warn=False)
        else:
            tools = have[1]
        return tools.get(name)
