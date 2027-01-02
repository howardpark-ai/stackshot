"""middleware.py: the tool middleware of the server, in the order app.build adds them: the tool-set fingerprint (`_Fingerprint`), the board links (`_LinkIds`, with `_link_ids` and `_unlink_ids`: every item id in a tool's text reply is a link to its page, a write's text arguments are unlinked first), the refusal log (`_RefusalLog`: one stderr line for every ToolError a tool call ends in, the call count
and the one reply line for a correction the server made itself), the gate that answers lists, reads, calls and the instructions text to members only (`_MembersOnly`), the read-only refusal of a warm standby copy (`_ReadOnly`, with `_RO_WRITE_TOOLS` and `_ro_tool_changes`), and the refusal of the
retired item-state inputs (`_RetiredInputs`), and the shadow check of the board-boundary write rule (`_AgentKeys`, service/agent_keys.py), and the refusal of an outside source a member of a shared board may not name (`_MemberSources`, service/member_sources.py).

web/app.py makes the FastMCP instance and adds these to it; the order of the `mcp.add_middleware(...)` calls is there."""
from __future__ import annotations

import json
import re
import sys
import time
from typing import Any, Iterator

from fastmcp.exceptions import ToolError
from fastmcp.server.dependencies import get_http_headers, get_http_request
from fastmcp.server.middleware import Middleware as _MW
from mcp.shared.exceptions import MCPError

from stackshot.core import call_log as _calls
from stackshot.core import frontdoor_identity as _ident
from stackshot.core import instance as _inst
from stackshot.core import members as _members
from stackshot.core import readonly as _ro
from stackshot.core import retired_inputs as _retired
from stackshot.core.text import one_line
from stackshot.model import model as _model
from stackshot.github import ghsync as _gh
from stackshot.service import agent_keys as _agent_keys
from stackshot.service import outside_agents as _outside_agents
from stackshot.service import member_scope as _scope
from stackshot.service import member_sources as _member_sources
from stackshot.service import slack_post as _slack_post
from stackshot.model.ids import _item_url, item_head, _norm_id
from stackshot.service.store import _path
from stackshot.web import member_reach as _reach
from stackshot.web.auth import oauth as _oauth
from stackshot.service import tool_access as _tool_access
from stackshot.service import vm_held as _vm

REFUSAL_LOG_MAX = 300      # characters of a refusal's reason kept in the log line


def _refusal_line(tool: str, args: Any, err: BaseException) -> str:
    """the log line for a tool call the server refused: the tool, the item id and the sender as the call named them, and the reason (the ToolError's
    text, whitespace folded, clipped to REFUSAL_LOG_MAX). Only those four: never the call's other arguments, so a description, a draft or a said line stays out of the log."""
    a = args if isinstance(args, dict) else {}
    one = lambda v, n: one_line(v)[:n]
    item, sender = one(a.get("item_id"), 40), one(a.get("sender"), 80)
    reason = re.sub(r"\s+", " ", str(err)).strip()
    if len(reason) > REFUSAL_LOG_MAX:
        reason = reason[:REFUSAL_LOG_MAX - 1].rstrip() + "…"
    return f"refused: {tool} item={item or '-'} sender={sender or '-'}: {reason}"


ZERO_ID = "board" + "#" + "0"          # what the log keeps in place of an item id a refusal quotes
_ID_LIKE = _gh.NamedRx(r"(?:board(?:-tmp-[\w-]+)?|<B>)?#?\d+|[a-z]\d+", re.I, typed=True)


def _strings(v: Any) -> Iterator[str]:
    if isinstance(v, str):
        yield v
    elif isinstance(v, (list, tuple)):
        for x in v:
            yield from _strings(x)


_QUOTED = re.compile(r"'(?:[^'\\]|\\.)*'|\"(?:[^\"\\]|\\.)*\"")
_MAILBOX = re.compile(r"[\w.+-]+@[\w.-]+")


def _spellings(x: str) -> set[str]:
    """The ways a refusal can quote a string argument: as it is, and as repr() or JSON write it (newlines, tabs, backslashes and a quote of either kind escaped)."""
    return {x, repr(x)[1:-1], json.dumps(x, ensure_ascii=False)[1:-1]}


def _scrub(text: str, a: dict[str, Any], writes: bool, tool: str = "") -> str:
    """A refusal's text for the call log without the arguments it echoes: a refused read or write can quote the item it was given, a project or an anchor's text, and the log keeps the kind of refusal, never what the caller sent. Every string argument of a tool that is
    no counted write (`writes` false) is replaced where it stands in the text; for a counted write only an item_id that is no id at all is (a valid id stays: the weekly kinds fold it anyway). A real id is replaced by ZERO_ID (an item id of 0), anything else by `<arg>`."""
    out = text
    pairs = []
    for k, v in a.items():
        if k == "sender" or (writes and k != "item_id"):
            continue
        for x in _strings(v):
            x = x.strip()
            if len(x) >= 2 and not (k == "item_id" and writes and _ID_LIKE.fullmatch(x)):
                pairs += [(s, ZERO_ID if k == "item_id" and _ID_LIKE.fullmatch(x) else "<arg>") for s in _spellings(x) if len(s) >= 2]
    for x, to in sorted(set(pairs), key=lambda p: -len(p[0])):
        out = out.replace(x, to)
    if tool == "anchors":          # an anchors refusal quotes a part of an address (the mailbox of gmail:q@<mailbox>:<query>, a name): any quoted or mailbox-looking part goes, the kind stays
        out = _MAILBOX.sub("<arg>", _QUOTED.sub("'<arg>'", out))
    return out


def _read_target(a: dict[str, Any]) -> str:
    """What a call is about, for the call log: its item_id when that is an id ("" otherwise: a project, a session name or an item_id that is no id is the caller's text and is not kept). A retry is a repeat on this."""
    v = str(a.get("item_id") or "").strip()
    return v if _ID_LIKE.fullmatch(v) else ""


def _message_fields(args: dict[str, Any], err: BaseException) -> dict[str, str]:
    """call_log.record's `to`, `kind` and `text` for a refused message call (service/messaging.py `refusal_fields`); {} when they cannot be read, so the refusal is still counted."""
    try:
        from stackshot.service import messaging as _messaging  # noqa: PLC0415 — only a refused message needs it
        return _messaging.refusal_fields(args.get("to"), args.get("text"), err)
    except Exception:  # noqa: BLE001
        return {}


def _written_item(tool: str, args: dict[str, Any], result: Any) -> str:
    """The store id of the item a counted write was about: its item_id argument, or for a create the id the reply names ("created board#N …"); "" when there is none."""
    try:
        raw = str(args.get("item_id") or "")
        if not raw and tool == "create":
            text = next((c.text for c in getattr(result, "content", None) or [] if getattr(c, "type", "") == "text" and isinstance(getattr(c, "text", None), str)), "")
            m = re.match(r"created (\S+)", text)
            raw = m.group(1) if m else ""
        return _norm_id(raw, bare=True) if raw.strip() else ""
    except Exception:  # noqa: BLE001 — an id that does not read is no item
        return ""


class _RefusalLog(_MW):
    """a write refused inside a Code Mode script shows its reason only if the script returns it, so the server keeps it too: one stderr line (the journal)
    for every ToolError a tool call ends in, innermost of the middleware so the reason is the tool's own text, before _LinkIds rewrites its ids. The same
    middleware counts the call (call_log.py: one line for every tool's call, went through or refused, a read that errors included, with the size of its arguments; the weekly refused count reads the five writes, the daily analysis all of them) and adds the one reply line
    for a correction the server made itself instead of refusing (call_log.fixed)."""
    async def on_call_tool(self, context, call_next):  # type: ignore[override]
        msg = context.message
        name = str(getattr(msg, "name", "") or "?")
        counted = name in _calls.COUNTED
        token = _calls.begin() if counted else None
        began = time.time()          # when this call began: a fix made after it is none this call could have read
        try:
            result = await call_next(context)
        except ToolError as e:
            if token is not None:
                _calls.end(token)             # a refused write stored nothing: no correction stands
            try:
                args = {} if name == _slack_post.TOOL else getattr(msg, "arguments", None)      # its arguments are a message to someone: nothing of them is logged
                print(_refusal_line(name, args, e), file=sys.stderr, flush=True)
                a = args if isinstance(args, dict) else {}
                item_ = a.get("item_id")
                more = _message_fields(a, e) if name == "message" else {}          # a refused message keeps its target, the refusal's kind and its text (the one call whose arguments are logged)
                _calls.record(name, False, item=_read_target({"item_id": item_}) if counted else _read_target(a), sender=a.get("sender"), why=_scrub(str(e), a, counted, name), call=_calls._h(a.get("subject"))[:8] if name == "create" and not str(item_ or "").strip() else "", req=_calls.size_of(a), rlen=len(str(e)), **more)
            except Exception as le:  # noqa: BLE001  — a log line is never worth losing the refusal
                print(f"mcp refusal log failed: {le}", file=sys.stderr, flush=True)
            raise
        except Exception as e:          # an error that is no ToolError: a counted write is left to its own path as before; any other tool's call is logged as refused (a read that errors counts as a refusal)
            if token is not None:
                _calls.end(token)
            else:
                try:
                    a = getattr(msg, "arguments", None)
                    a = a if isinstance(a, dict) else {}
                    _calls.record(name, False, item=_read_target(a), sender=a.get("sender"), why=type(e).__name__, req=_calls.size_of(a), rlen=len(str(e)))
                except Exception as le:  # noqa: BLE001
                    print(f"mcp call log failed: {le}", file=sys.stderr, flush=True)
            raise
        except BaseException:
            if token is not None:
                _calls.end(token)
            raise
        if token is None:          # a tool that is no counted write (get, brief, sessions, anchors, rules …): one line with the size of its arguments, and nothing else
            try:
                a = getattr(msg, "arguments", None)
                a = a if isinstance(a, dict) else {}
                _calls.record(name, True, item=_read_target(a), sender=a.get("sender"), req=_calls.size_of(a))
            except Exception as le:  # noqa: BLE001  — a log line is never worth a lost reply
                print(f"mcp call log failed: {le}", file=sys.stderr, flush=True)
        if token is not None:
            fixes, detail = _calls.end_detail(token)
            try:
                a = getattr(msg, "arguments", None)
                a = a if isinstance(a, dict) else {}
                gid, who = _written_item(name, a, result), one_line(a.get("sender"))[:80]
                made = {k for k, _ in fixes}
                back = dict.fromkeys(k for k in _calls.bounces(gid, who, a, since=began) if k not in made)          # a fix this writer left open on this item, made before this call began, that this write undoes or redoes: each kind once, even where the store holds two of it
                fixes = fixes + [(_calls.BOUNCE + k, "") for k in back if _calls.BOUNCE + k not in made]      # …and not again when the call already counted it itself
                _calls.remember(gid, who, detail)
                note = _calls.reply_note(fixes)
                if note:
                    for c in getattr(result, "content", None) or []:
                        if getattr(c, "type", "") == "text" and isinstance(getattr(c, "text", None), str):
                            c.text += note
                            break
                    sc = getattr(result, "structured_content", None)
                    if isinstance(sc, dict) and isinstance(sc.get("result"), str):
                        sc["result"] += note
                _calls.record(name, True, item=gid, sender=who, fixes=fixes, to=str(a.get("to") or "") if name == "message" else "", req=_calls.size_of(a))      # a message the relay handled where it once refused keeps its target with the kind
            except Exception as le:  # noqa: BLE001
                print(f"mcp call log failed: {le}", file=sys.stderr, flush=True)
        return result


# on a warm standby copy (STACKSHOT_READ_ONLY=1) every tool that changes anything is refused here, before the tool runs, with the one
# sentence readonly.REFUSAL; get, brief, sessions and rules (and `anchors` that only lists) keep working. The store layer refuses a write too
# (writes.save, _next_id, anchors.save, projects._write): this is the explicit refusal, that is the backstop.
_RO_WRITE_TOOLS = ("create", "update", "complete", "confirm", "message", "route", "bump_versions", "invite", "slack_post")


def _ro_tool_changes(name: str, args: Any) -> bool:
    """True for a tool call that would change something: every write tool, and `anchors` with add or remove."""
    if name in _RO_WRITE_TOOLS:
        return True
    if name == "anchors":
        a = args if isinstance(args, dict) else {}
        return bool(a.get("add") or a.get("remove"))
    return False


# the requests that are not refused up front to someone who is no member: the first two are answered without the instructions text, ping carries nothing,
# and a tool call is refused in `_MembersOnly.on_call_tool`
_ASKED_BY_ANYONE = ("initialize", "server/discover", "ping", "tools/call")


def _refusal() -> str:
    """"" for a caller who may read the board (`oauth._who` answers: a member, or anyone with auth off), else the sentence it refuses with."""
    try:
        _oauth._who()
    except ToolError as e:
        return str(e)
    return ""


def _within_a_call() -> bool:
    """True when the request in hand names itself a tool call (the `Mcp-Method` header). The MCP library lists the tools inside such a request, to read the called tool's schema, before the call."""
    try:
        return get_http_request().headers.get("mcp-method") == "tools/call"
    except RuntimeError:      # no HTTP request in hand
        return False


class _MembersOnly(_MW):
    """Lists and reads answer members only. Whoever `oauth._who` refuses is refused every list, every read and every other request (`_ASKED_BY_ANYONE` aside), and gets no instructions text from
    `initialize` and `server/discover`. A tool call of theirs ends in the ToolError `_who` raises, before the standby copy's and the retired inputs' refusals, and inside _RefusalLog, which logs it.
    The one listing the library makes inside a tool call (`_within_a_call`) gets an empty list instead of a refusal: the call is refused next, and a refused listing there would put a traceback in
    the log for every such call."""
    async def on_request(self, context, call_next):  # type: ignore[override]
        if context.method not in _ASKED_BY_ANYONE and (why := _refusal()):
            if context.method == "tools/list" and _within_a_call():
                return []
            raise MCPError(code=_ident.NOT_MEMBER_CODE, message=why)
        return await call_next(context)

    async def on_call_tool(self, context, call_next):  # type: ignore[override]
        token = _scope.CALLER.set(_oauth._who())      # refuses someone who is no member; the name is what service/member_scope.py asks about further down
        own = _scope.OWN_ONLY.set(_oauth._own_only())
        try:
            if (why := _reach.tool_refusal(str(getattr(context.message, "name", "") or ""))) and _scope.restricted(_scope.CALLER.get()):      # logged by _RefusalLog, outside this one
                raise ToolError(why)
            return await call_next(context)
        finally:
            _scope.OWN_ONLY.reset(own)
            _scope.CALLER.reset(token)

    async def on_initialize(self, context, call_next):  # type: ignore[override]
        result = await call_next(context)
        if result is None or not _refusal():
            return result
        return result.model_copy(update={"instructions": None})

    on_discover = on_initialize


class _ReadOnly(_MW):
    async def on_call_tool(self, context, call_next):  # type: ignore[override]
        if _ro.is_read_only():
            msg = context.message
            if _ro_tool_changes(str(getattr(msg, "name", "") or ""), getattr(msg, "arguments", None)):
                raise ToolError(_ro.REFUSAL)
        return await call_next(context)


class _RetiredInputs(_MW):
    """create and update no longer take the old item-state inputs (state, clear_state, chase, chase_note, party, end, proof; retired_inputs.py): a call that passes one is refused here, before the tool
    runs, with a ToolError naming what to pass instead (an unknown argument would only get a bare "unexpected argument"). One a client sends empty (a cached schema that fills every parameter
    with its default) is no call to refuse and is left out of the arguments. Nothing is written for a refused call."""
    async def on_call_tool(self, context, call_next):  # type: ignore[override]
        msg = context.message
        args = getattr(msg, "arguments", None)
        if str(getattr(msg, "name", "") or "") in _retired.TOOLS and isinstance(args, dict) and any(k in args for k in _retired.RETIRED):
            why = _retired.refusal(args, _model.member_word())
            if why:
                raise ToolError(why)
            msg.arguments = {k: v for k, v in args.items() if k not in _retired.RETIRED}
        return await call_next(context)


def _usable_sender(who: str, tool: str, args: Any) -> bool:
    """Whether the call names a writer the member `who` may write under as it stands: an agent listed as theirs, their label, a cloud session the board lets them name. Their name or an alias is none: only the board writes as that."""
    sender = str(args.get("sender") or "").strip() if isinstance(args, dict) else ""
    return bool(sender) and not _members.is_member(sender) and _scope.may_send_as(who, sender) and not _member_sources.refusal(tool, {"sender": sender}, who)


def _member_label(tool: str, args: Any) -> str:
    """The label a signed-in member's write goes under (`members.write_label`): always for a member who does not run the board, and for an admin of this board who does not run the instance (the one member of a
    board of their own) when the call names no writer they may use (`_usable_sender`). "" for every other caller: the instance's admin, an agent signed in by its key, a board with sign-in off."""
    try:
        who = _oauth._who()
    except ToolError:
        return ""      # a caller `_who` refuses gets no further than `_MembersOnly`, which runs outside this and has refused the call
    if not who or who.startswith(_oauth.AGENT_LABEL):
        return ""
    p = _members.person_of_email(who) or _members.person_of(who)      # a front door signs a member who has no address by name
    if p is None or (p in _members.admins() and (not _scope.restricted(who) or _usable_sender(who, tool, args))):
        return ""
    return _members.write_label(p)


def _signed_in() -> str:
    """`oauth._who`, "" for a caller it refuses: one of those gets no further than `_MembersOnly`, which runs outside this and has refused the call."""
    try:
        return _oauth._who()
    except ToolError:
        return ""


class _AgentKeys(_MW):
    """The one call of the shadow check (service/agent_keys.py `check`): `[agent_keys] mode` off does nothing, observe logs a write the board-boundary rule would refuse for the sender the call claims, enforce refuses it. An agent signed in by
    its key (`oauth._agent`) is the one `VERIFIED` holds and the writer of its call (`sign`: an argument that names another writer refuses the call), and the rule refuses its write in observe as in enforce. It also
    reads the agent key header (`verify`): the agent it proves is held in `agent_keys.VERIFIED` for the call and a mismatch with the claimed sender is logged; `verify` refuses nothing, and `check` refuses for a key only past the days a dated key rule logs. After _ArgShape, so
    the call's arguments are the ones the tool gets; inside _RefusalLog, which logs a refusal.
    A write `_member_label` gives a label (a signed-in member who does not run the board, or one who runs their own board but not the instance and names no writer they may use) goes on under it (`sign_member`), and the board-boundary and key rules have nothing to judge there. For every other caller a writer's name
    only loses its line breaks and control characters (`one_line`).
    A write by (as `sender`, or with none in another argument that names the writer) an agent the signed-in member brought from outside the instance (service/outside_agents.py `writer`, which refuses one that is another member's or was ended) is proven by that sign-in: the rules have
    nothing to judge there either, and the agent is held in `outside_agents.VIA` for the call, beside a member's label too. Apart from a write under such a label, a call that carries an agent key is the key's, never an outside agent's."""
    async def on_call_tool(self, context, call_next):  # type: ignore[override]
        msg = context.message
        name, args = str(getattr(msg, "name", "") or ""), getattr(msg, "arguments", None)
        agent = signed = ""
        outside = None
        if _tool_access.is_write(name, args if isinstance(args, dict) else {}):
            clean = _agent_keys.one_line(name, args)      # first: a name is judged as it will be stored, so no invisible character makes a registered name look like another
            if clean is not args:
                args = msg.arguments = clean
            label = _member_label(name, args)
            outside = _outside_agents.writer(name, args, _signed_in(), labelled=bool(label))
            if label:
                msg.arguments = _agent_keys.sign_member(name, args, label)
                with _outside_agents.written_by(outside):
                    return await call_next(context)
        written = args      # as the caller wrote them (on one line): `sign` puts the agent's name over a session id
        if _agent_keys.mode() != _agent_keys.OFF:
            signed = _oauth._agent()      # an agent that signed in by its key (the bearer, or the identity the front door signed): that key is the proof, and what it writes is written as that agent
            if signed:
                args = msg.arguments = _agent_keys.sign(name, args, signed)
            agent = signed or _agent_keys.verify(name, args, get_http_headers(include={_agent_keys.HEADER}))
        if outside is not None and not agent and agent is not _agent_keys.UNCHECKED:
            msg.arguments = {**args, "sender": outside.name}
            with _outside_agents.written_by(outside):
                return await call_next(context)
        _agent_keys.check(name, args, signed=signed, proven=agent)
        _agent_keys.log_bridged(name, written, signed=signed, proven=agent)
        held = None      # set for a key the issuing side marked VM-held (service/vm_held.py): refused here, or limited by what the write finds
        if agent and agent is not _agent_keys.UNCHECKED and _agent_keys.vm_held(agent):
            held = _vm.limit(agent, name, written)
            if not signed:
                msg.arguments = _agent_keys.sign(name, args, agent)      # and it writes as itself
        token = _agent_keys.VERIFIED.set(agent)
        try:
            return await call_next(context)
        finally:
            _agent_keys.VERIFIED.reset(token)
            if held is not None:
                _vm.HELD.reset(held)


class _MemberSources(_MW):
    """A write by a member who is no admin of a shared board, or by an agent listed as theirs, that names a repository, a page or a cloud session the board does not have is refused before the tool runs
    (service/member_sources.py): the server reads those with its own sign-ins. After _AgentKeys, so the arguments are the ones the tool gets."""
    async def on_call_tool(self, context, call_next):  # type: ignore[override]
        msg = context.message
        name, args = str(getattr(msg, "name", "") or ""), getattr(msg, "arguments", None)
        if (_ro_tool_changes(name, args) or name == "canvas") and name != _slack_post.TOOL:      # slack_post reads nothing with the server's sign-ins, and a message may name any link
            who = _oauth._who()
            sender = str(args.get("sender") or "").strip() if isinstance(args, dict) else ""
            # `message` says this itself (service/messaging.py); a signed-in member's `sender` is their label by now (_AgentKeys), an agent key's is as it wrote it
            if name != "message" and sender and not _scope.may_send_as(who, sender):
                mine = _scope.own_name_of(who)
                raise ToolError("Refused: you write under your own name" + (f" (sender={mine!r})" if mine else "") + " or an agent listed as yours")
            if why := _member_sources.refusal(name, args, who):
                raise ToolError(why)
        return await call_next(context)


_NEAR_ARG = {"id": "item_id", "title": "subject", "canvas_id": "number", "step": "next"}      # a name writers send for a parameter that has another name; offered only when the tool takes the right one and not the name sent (update takes step, so it is no near miss there)


_ARG_HINT = {("create", "work"): "A new item has no status line yet: create without work, then set it with update(work=).",      # (tool, argument it does not take) → where that intent goes
             ("create", "wait_basis"): "To park a new item on a basis, create it, then send update(until=, wait_kind=\"time\", wait_basis=).",
             ("complete", "done"): "complete takes no done marks: mark steps with update(done=[n]), or drop them here with dropped=[n].",
             ("update", "clear_step"): "To withdraw the step send step=\"none\"."}


_NEXT_LIST_NOTE = "\n(next takes one string, one step per line; the list was joined)"


def _append_note(result: Any, note: str) -> None:
    """Add `note` to the first text of a tool result and to its structured text, as the fix note is added."""
    for c in getattr(result, "content", None) or []:
        if getattr(c, "type", "") == "text" and isinstance(getattr(c, "text", None), str):
            c.text += note
            break
    sc = getattr(result, "structured_content", None)
    if isinstance(sc, dict) and isinstance(sc.get("result"), str):
        sc["result"] += note


class _ArgShape(_MW):
    """A call whose arguments are the wrong shape is refused here, before the tool runs, with a ToolError that says the shape in plain words (the schema check alone answers with a pydantic type error that
    names no fix): `next` sent as an empty list or a list of anything but strings (a list of strings is joined with newlines and the reply says so), `items` of the anchors tool sent as anything but strings, and a keyword the tool does not take (the
    refusal names the ones it takes). Runs after _RetiredInputs, so a retired input keeps its own refusal. Nothing is written for a refused call."""
    def __init__(self, mcp) -> None:
        self._mcp = mcp

    async def on_call_tool(self, context, call_next):  # type: ignore[override]
        msg = context.message
        args = getattr(msg, "arguments", None)
        name = str(getattr(msg, "name", "") or "")
        listed = False
        if name == _slack_post.TOOL:
            _slack_post.check_shape(_oauth._agent(), args)
        if isinstance(args, dict) and args:
            if isinstance(args.get("next"), (list, tuple)):
                if not args["next"] or any(not isinstance(i, str) for i in args["next"]):
                    raise ToolError('Refused: next is one string, one step per line, the lines separated by a newline (\\n), not a list. Right: next="my-x: test it\\nmy-x: open the PR".')
                args = msg.arguments = {**args, "next": "\n".join(args["next"])}
                listed = True
            if name == "anchors" and "items" in args and (not isinstance(args["items"], (list, tuple)) or any(not isinstance(i, str) for i in args["items"])):
                raise ToolError('Refused: items must be a list of strings such as ["123"] or ["board#N"], not numbers.')
            try:
                tool = next((t for t in await self._mcp.list_tools(run_middleware=False) if t.name == name), None)
                known = list((getattr(tool, "parameters", None) or {}).get("properties") or {})
            except Exception:  # noqa: BLE001  — no schema to compare with: the call goes on to the tool's own check
                known = []
            extra = [k for k in args if known and k not in known]
            if extra:
                near = [f"{k!r} is {_NEAR_ARG[k]!r}" for k in extra if _NEAR_ARG.get(k) in known]
                hint = f" Did you mean: {'; '.join(near)}?" if near else ""
                hint += "".join(f" {_ARG_HINT[name, k]}" for k in extra if (name, k) in _ARG_HINT)
                raise ToolError(f"Refused: {name} takes no {', '.join(repr(k) for k in extra)}; it takes only: {', '.join(known)}.{hint}")
        result = await call_next(context)
        if listed:
            _append_note(result, _NEXT_LIST_NOTE)
        return result


class _Fingerprint(_MW):
    """The server/discover reply carries a tool-set fingerprint `[tools: <n> · <hash>]` in its instructions. Tested: a cloud/Cowork session's "Refresh mcp tools" DOES take the new instructions but still does not
    re-list tools (it showed "tools: 9" in the text next to its cached list of 8) — so the fingerprint is kept as a
    tell-tale: a session whose tool count differs from the fingerprint knows its list is stale and can say so."""
    def __init__(self, mcp) -> None:
        self._mcp = mcp      # the instance whose tools are counted (app.build makes it, then adds this)

    async def on_discover(self, context, call_next):  # type: ignore[override]
        result = await call_next(context)
        if not (result.get("instructions") if isinstance(result, dict) else getattr(result, "instructions", None)):
            return result      # a caller who is no member gets no instructions (_MembersOnly): nothing is added to none
        try:
            import hashlib
            names = sorted(t.name for t in await self._mcp.list_tools(run_middleware=False))
            fp = f"{len(names)} · {hashlib.sha1(','.join(names).encode()).hexdigest()[:8]}"
            if isinstance(result, dict):
                result["instructions"] = (result.get("instructions") or "") + f"\n[tools: {fp}]"
            else:
                result.instructions = (result.instructions or "") + f"\n[tools: {fp}]"
            print(f"mcp discover fingerprint {fp}", file=sys.stderr, flush=True)
        except Exception as e:  # noqa: BLE001
            print(f"mcp discover fingerprint failed: {e}", file=sys.stderr, flush=True)
        return result


# For all sessions, ever:
# every board id in a tool's text reply is written as a markdown link to its item page, so a cloud or Cowork
# session, which runs no pane mod, shows it linked too. Skipped: an id already inside a markdown link, a URL, an email
# address or inline code; an id-shaped token glued to a word, a hyphen, a slash or a dot-number (p1-x, /items/s1); and a
# token that is no item in the store (p1 is a priority, not an item). A reply that is JSON is left as it is.
_LINK_SKIP = (r"\[[^\]\n]*\]\([^)\s]*\)|https?://[^\s)>\]]+|`[^`\n]*`"
              r"|(?<![A-Za-z0-9._%+'\-])[A-Za-z0-9._%+'\-]+@[A-Za-z0-9\-]+(?:\.[A-Za-z0-9\-]+)+")      # tried at the start of a name only: one pass over a long word


_LINK_RX = _gh.NamedRx(_LINK_SKIP + r"|(?<![\w\-/#.:@])(?P<tid>board-tmp-[a-z0-9-]*[a-z0-9]#[1-9]\d*)(?![\w\-/]|\.\d)"
                      r"|(?<![\w\-/#.:@])(?P<bid><B>#[1-9]\d*)(?![\w\-/]|\.\d)|(?<![\w\-/#.:@])(?P<id>[a-z][1-9]\d*)(?![\w\-/]|\.\d)")


def _link_ids(text: str) -> str:
    """Tool text → the same, each item id that names an item in the store written as it is shown, linked to its page:
    [board#N](<site root>/<board name>/items/<n>) for g7 or board#N (or <this board's name>#N, read the same), [board-tmp-<machine>#3](<site root>/<board name>/items/board-tmp-<machine>-3) for a
    temporary id (l3), [s5](<site root>/<board name>/items/s5) for a letter id (a session copied the store id g7 to the owner)."""
    if not text or not _inst.BOARD_URL:
        return text
    if text.lstrip()[:1] in "{[":
        try:
            json.loads(text); return text
        except Exception:
            pass
    def sub(m: re.Match) -> str:
        gid, shown = m.group("id"), m.group("bid") or m.group("tid")
        if shown:                        # → the issue-numbered item's page; board-tmp-<machine>#3 → the temporary item's
            gid = _gh.norm(shown)
        if not gid:
            return m.group(0)
        try:
            ok = _path(gid).exists()
        except Exception:
            ok = False
        label = shown or _gh.shown(gid)      # the id as it is shown (g7 → board#N), never the store id
        return f"[{label}]({_item_url(gid)})" if ok else m.group(0)
    return _LINK_RX.sub(sub, text)


def _unlink_ids(text: str) -> str:
    """The reverse, for what a write stores: [s1](<site root>/<board name>/items/s1) or the old [s1](<board_url>/items/s1) → s1, so a reply copied back into a subject,
    description, next or reason keeps the store plain (the board links ids itself). The link may start at the board's
    address ([instance] board_url, with its name in the path when it has one) or at the bare origin (the old form)."""
    base = _inst.BOARD_URL.rstrip("/")
    if not base or "](" not in text:
        return text
    at = item_head(base)
    text = re.sub(r"\[([a-z][1-9]\d*)\]\(" + at + r"\1\)", r"\1", text)
    text = re.sub(r"\[(board-tmp-([a-z0-9-]*[a-z0-9])#([1-9]\d*))\]\(" + at + r"board-tmp-\2-\3\)", r"\1", text)
    return re.sub(r"\[(" + _gh.id_word() + r"#([1-9]\d*))\]\(" + at + r"[a-z]?\2\)", r"\1", text)   # /items/<n>, and the older /items/g<n>


_STORE_WRITES = ("create", "update", "complete")
_CANVAS = ("canvas", "stackshot_canvas")
_CANVAS_PAGE_WRITES = ("add", "update")


def _is_canvas_read(msg) -> bool:
    """A canvas `read` answers the page's source as stored: it is not prose, so its ids are left as they are."""
    args = getattr(msg, "arguments", None)
    return getattr(msg, "name", "") in _CANVAS and isinstance(args, dict) and str(args.get("action") or "").strip().lower() == "read"


class _LinkIds(_MW):
    """board ids in every tool's text reply are links to their item pages (_link_ids); a write's text arguments are
    unlinked first (_unlink_ids)."""
    async def on_call_tool(self, context, call_next):  # type: ignore[override]
        try:
            msg = context.message
            if getattr(msg, "name", "") in _STORE_WRITES and isinstance(getattr(msg, "arguments", None), dict):
                msg.arguments = {k: _unlink_ids(v) if isinstance(v, str) else v for k, v in msg.arguments.items()}
            elif (getattr(msg, "name", "") in _CANVAS and isinstance(getattr(msg, "arguments", None), dict)
                  and str(msg.arguments.get("action") or "").strip().lower() in _CANVAS_PAGE_WRITES and isinstance(msg.arguments.get("page"), str)):
                msg.arguments = {**msg.arguments, "page": _unlink_ids(msg.arguments["page"])}      # a page copied from an older linked reply is stored plain
        except Exception as e:  # noqa: BLE001
            print(f"mcp unlink ids failed: {e}", file=sys.stderr, flush=True)
        try:
            result = await call_next(context)
        except ToolError as e:           # a refusal names items too ("closing a1 needs …")
            raise ToolError(_link_ids(str(e))) from e
        if _is_canvas_read(getattr(context, "message", None)):
            return result
        try:
            for c in getattr(result, "content", None) or []:
                if getattr(c, "type", "") == "text" and isinstance(getattr(c, "text", None), str):
                    c.text = _link_ids(c.text)
            sc = getattr(result, "structured_content", None)   # a `-> str` tool also sends {"result": <text>}, and claude.ai shows that copy
            if isinstance(sc, dict) and isinstance(sc.get("result"), str):
                sc["result"] = _link_ids(sc["result"])
        except Exception as e:  # noqa: BLE001  — a reply is never lost over its links
            print(f"mcp link ids failed: {e}", file=sys.stderr, flush=True)
        return result
