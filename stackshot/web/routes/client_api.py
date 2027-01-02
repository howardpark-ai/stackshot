"""client_api.py: the client API, /client/...: what a machine's puller and a session's hooks call (write, for-you seen and the read calls of /client/{what}).

`_client_post` is the POST dispatcher of /client/{what}: `_VERBS` is the table of the writes, one entry per `what`, each handing the body to the service that does the work (service/recycle.py, released.py, question.py, terminal_prompt.py, job_gap.py, jobs.py, job_alert.py, item_open.py, catches.py and the others) and answering (status, JSON).
It is the surface's: it names the services and the status codes, and writes nothing itself. A suite that replaces a function of one of those services sets it on that module and calls `_client_post` here.

A caller may hold a key of its own instead of a machine token (service/caller_pass.py): `POST /keys/enroll` and `POST /keys/pass` (no token) enroll a key and trade a signed claim for a pass, and the form's calls
(`_PASS_VERBS`, the For you list's two writes, the color tool's routes) take `Authorization: Bearer <pass>` where a machine token goes (`_client_caller`; the sign-in key's pass opens `may-sign-in` alone); docs/client-contract.md, *A caller's own key*.

`register(mcp, *, client_get, recycle_wanted_tokens)` adds the routes to the server's `mcp` in the order they were declared in server.py. The two callables are the server's own
(`_client_get` serves the read calls, `_recycle_wanted_tokens` the tokens a poll hands out) and are looked up when a call is made, never when the routes are added."""
from __future__ import annotations

import functools
import json
import math
import re
import sys
import time
from collections.abc import Callable
from dataclasses import dataclass
from itertools import accumulate
from pathlib import Path
from typing import Any

from fastmcp.exceptions import ToolError
from starlette.requests import ClientDisconnect, Request
from starlette.responses import JSONResponse, PlainTextResponse, Response

from stackshot.core import access_log as _access
from stackshot.core import behind_door_settings as _door
from stackshot.core import config as _cfg
from stackshot.core import lines as _lines
from stackshot.core import members as _members
from stackshot.core import passmemo as _passmemo
from stackshot.fleet import clients as _clients, inbox as _inbox, inbox_holds as _inbox_holds, owners as _owners
from stackshot.fleet.client import TOKEN_SHAPE as _TOKEN_SHAPE
from stackshot.fleet.clients import POLL_MAX as _POLL_MAX
from stackshot.github import ghsync as _gh
from stackshot.model import member_gates as _mgates
from stackshot.model.ids import _norm_id
from stackshot.projects import brains as _brains
from stackshot.router import page_debt as _page_debt
from stackshot.service import agent_names as _agent_names
from stackshot.service import agent_state as _agent_state_svc
from stackshot.service import background_want as _background_want
from stackshot.service import caller_pass as _caller_pass
from stackshot.service import said_vouch as _said_vouch
from stackshot.service import session_state as _session_state
from stackshot.service import sign_in_check as _sign_in_check
from stackshot.service import stale_wait_close as _stale_wait_close
from stackshot.service import canvas as _canvas_svc
from stackshot.service import client_words as _client_words
from stackshot.service import client_reads as _client_reads
from stackshot.service import catches as _catches
from stackshot.service import consent_cross as _consent_cross
from stackshot.service import consent_end as _consent_end
from stackshot.service import consent_twin as _consent_twin
from stackshot.service import decision_figure as _decision_figure
from stackshot.service import canvas_migrate as _canvas_migrate
from stackshot.service import contacts as _contacts
from stackshot.service import event_waits as _evwaits
from stackshot.web import member_reach as _reach, slots as _slots, stopping as _stopping
from stackshot.service import foryou as _fy
from stackshot.service import handoff as _handoff
from stackshot.service import item_open as _item_open
from stackshot.service import item_sync as _item_sync
from stackshot.service import job_alert as _job_alert
from stackshot.service import job_gap as _job_gap
from stackshot.service import jobs as _jobs_svc
from stackshot.service import machines_list as _machines_svc
from stackshot.service import member_scope as _scope
from stackshot.service import outside_agents as _outside_agents
from stackshot.service import outside_reads as _outside
from stackshot.service import member_sources as _member_sources
from stackshot.service import messaging as _messaging
from stackshot.service.client_reads import NO_SUCH_READ as _NO_SUCH_READ
from stackshot.service import migrations as _migrations
from stackshot.service import bare_id_write as _bare_id_write
from stackshot.service import owner_words as _owner_words
from stackshot.service import rebullet_write as _rebullet_svc
from stackshot.service import page_debt as _pdsvc
from stackshot.service import project_activity as _project_activity
from stackshot.service import proofs as _proofs
from stackshot.service import question as _question_svc
from stackshot.service import recycle as _recycle_svc
from stackshot.service import released as _relsvc
from stackshot.service import repoint as _repoint
from stackshot.service import terminal_prompt as _terminal_prompt_svc
from stackshot.service import update as _update_svc
from stackshot.service import release_state as _release
from stackshot.service import review_verdicts as _review
from stackshot.service import vm_github as _vm_github
from stackshot.core import vm_jobs as _vmjobs
from stackshot.web.routes import review_allow as _review_allow
from stackshot.service import vm_reads as _vm_reads
from stackshot.service.projects import _new_project, _project_agent, _project_agent_mandate, _project_agent_move, _project_agent_rename, _project_agent_retire, _project_list
from stackshot.waits import event_waits as _ew
from stackshot.waits import held as _held
from stackshot.web import i18n as _i18n
from stackshot.web import client_answer as _client_answer
from stackshot.web import client_item as _client_item
from stackshot.web import client_search as _client_search
from stackshot.web.routes import canvas as _rt_canvas
from stackshot.web import requestlog as _requestlog
from stackshot.web.publish import _publish
from stackshot.web.tools import anchors as _anchors_tool


_client_get, _recycle_wanted_tokens = None, None      # the server's own, set by register()

_Handler = Callable[[str, dict[str, Any]], tuple[int, dict[str, Any]]]


_CLIENTS = _cfg.secrets("clients.json")     # {machine: {"sha256": <hex of its token>, "created": <iso>}}, written by client.py mint


def _presented(authorization: str) -> str:
    """The client token a header presents, "" when it presents none: a `Bearer` value of at least 32 characters."""
    tok = authorization[7:].strip() if authorization[:7].lower() == "bearer " else ""
    return tok if len(tok) >= 32 else ""


def _client_machine(authorization: str, request: Any = None) -> str:
    """The machine a client token belongs to, "" when it belongs to none. The server keeps the token's SHA-256, never the token. With the request, the machine is also the caller of its line in the request log. A jobs-only token (`mint --jobs-only`) belongs to a machine only on `job`, `jobs` and `decision-time`: on every other route, and with no request, it is nobody's.
    A token that names a member (`mint --member`) is nobody's too while that member does not have this board (member_scope.has_board; a member registry that cannot be read refuses every such token), with a line in the access log."""
    import hashlib
    import hmac
    tok = _presented(authorization)
    if not tok:
        return ""
    h = hashlib.sha256(tok.encode()).hexdigest()
    try:
        d = json.loads(Path(_CLIENTS).read_text(encoding="utf-8"))
    except Exception:
        return ""
    if not isinstance(d, dict):     # valid JSON that is no object (`[]`, `"x"`, `null`, `1`) holds no client: the same refusal as a missing file
        return ""
    hit, jobs_only, member = "", False, ""
    for name, v in d.items():       # no early exit: the same work whichever entry matches
        if isinstance(v, dict) and hmac.compare_digest(str(v.get("sha256") or ""), h):
            hit, jobs_only, member = str(name), bool(v.get("jobs_only")), str(v.get("member") or "")
    if jobs_only and (request is None or request.path_params.get("what") not in ("job", "jobs", "decision-time")):
        return ""
    if member and not _scope.has_board(member):
        _access.refusal("client_token_refused", "refused", reason="member_not_on_board", account=member, actor=_scope.MACHINE + hit, board=_door.settings().board)
        return ""
    if hit and request is not None:
        _requestlog.note(request, caller=hit)
    return hit


def _token_gone(authorization: str) -> bool:
    """Whether a token of the shape `client.py mint` makes was presented and the token record was read and holds no such token. A header with no such token (a proxy dropped, cut, added to or replaced it), a record that cannot be read, or one that still holds a token this server refuses, says nothing about whether it ended."""
    import hashlib
    tok = _presented(authorization)
    if not _TOKEN_SHAPE.fullmatch(tok):
        return False
    h = hashlib.sha256(tok.encode()).hexdigest()
    try:
        return all(v["sha256"] != h for v in json.loads(Path(_CLIENTS).read_text(encoding="utf-8")).values())
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return False


def _page_token(machine: str) -> bool:
    """Whether `machine`, the name the presented token's own hash is filed under, is the page token on a call that came in at the board's own name. Nothing the caller sends names it."""
    return _scope.BY_NAME.get() and bool(machine) and machine == _cfg.web_page_token()


def _page_viewer(machine: str) -> str:
    """The member whose items and canvases alone the page token reads: the first one, on a board of several; "" for every other caller, who is not narrowed."""
    return _members.first_name() if _page_token(machine) and _mgates.many() else ""


def _client_caller(request: Any, verb_ok: bool = True, sign_in: bool = False) -> tuple[str, str]:
    """Who a /client call is from -> (the machine a token proves, else "pass:<fingerprint>" for a live pass of an approved key, else ""; why a pass was refused: "pass" for the verb, "sign_in" for the sign-in key on
    anything but its question). `verb_ok` False: a pass is not taken here. `sign_in` True: this is the sign-in question, the one call the sign-in key's pass opens (caller_pass.sign_in_only)."""
    auth = request.headers.get("authorization", "")
    machine = _client_machine(auth, request)
    if machine:
        return machine, ""
    pm = _caller_pass.pass_machine(auth)
    if not pm:
        return "", ""
    only_sign_in = not sign_in and _caller_pass.sign_in_only(pm)
    if not only_sign_in and not verb_ok:
        return "", "pass"
    _requestlog.note(request, caller="key " + pm[len(_caller_pass.MACHINE_PREFIX):][:16])      # a refused call of the sign-in key is named too
    return ("", "sign_in") if only_sign_in else (pm, "")


def _sign_in_refused() -> JSONResponse:
    return JSONResponse({"error": _caller_pass.SIGN_IN_ONLY}, status_code=403, headers={"Cache-Control": "no-store"})


def _owner_named() -> str:
    """The owner's name as the config writes it, "" when it names nobody (the client's own config then keeps no owner line)."""
    p = _members.first()
    return p.name if p.declared else ""


def _client_config() -> dict[str, Any]:
    """The instance's settings a client box's hooks need, and nothing secret: `stackshot client install --url` writes
    them into that box's config, so its nag speaks in the instance's timezone and page flavor. Values as the hooks read them."""
    def plain(v: Any) -> Any:           # what TOML may hold that JSON cannot (a bare date) goes as its text
        return v if isinstance(v, (str, int, float, bool)) else [plain(x) for x in v] if isinstance(v, list) else str(v)
    out: dict[str, Any] = {
        "instance": {k: _owner_named() if k == "owner" else str(_cfg.get("instance", k) or "") for k in ("name", "title", "owner", "timezone", "board_url")},
        "pages": {"flavor": _cfg.page_flavor(), "dirs": _cfg.page_dirs()},
        "paths": {"brain": str(_cfg.get("paths", "brain") or "")},
        "subject": {"prefixes": [str(p) for p in (_cfg.get("subject", "prefixes") or [])]},
        "page_gate": {str(k): plain(v) for k, v in (_cfg.get("page_gate") or {}).items()},
        "board_check": {"mode": _cfg.board_check_mode()},
        "gbrain": {"mirror_url": str(_cfg.get("gbrain", "mirror_url") or "")},
        "server": {"path": str(_cfg.get("server", "path") or "/mcp")},
    }
    if _brains.configured():    # each second brain's page rules and mirror, so a client box links its pages to the right mirror (no gbrain home: a client writes nothing)
        out["brains"] = _brains.client_entries()
    return out


_ANCHOR_ADD_SHAPE = ("project = the project's page key (projects/<slug>, infra/<slug> or the bare slug); add = a list of 1 to 10 pull request or issue URLs; items = a list of at most 20 item ids (optional: with none the anchor "
                     "is project-wide); sender = the session or script that adds, one line of at most 80 characters")
_ANCHOR_ADD_URL = re.compile(r"https://github\.com/(?!\.{1,2}/)[A-Za-z0-9._-]+/(?!\.{1,2}/)[A-Za-z0-9._-]+/(?:pull|issues)/[0-9]+")      # the one shape this route takes: no query, fragment, trailing text, whitespace or NUL, and no `.` or `..` as owner or repo (a path step, not a name; `.github` is a real repo name and stays)
_BLANK_LOOKING = frozenset(map(chr, (0x3164, 0x115F, 0x1160, 0x2800, 0xFFA0)))      # the Hangul fillers and the braille blank: they draw as nothing
_ANCHOR_ADD_URLS_MAX, _ANCHOR_ADD_URL_MAX, _ANCHOR_ADD_ITEMS_MAX = 10, 300, 20        # the most a call may carry, counted as received (a repeated entry counts each time)


def _plain_sender(text: str) -> str:
    """A sender as one plain line: whitespace runs collapsed to one space, then every control and format character (C0 and C1 controls, bidi and zero-width marks) taken out, and the blanks collapsed again."""
    import unicodedata
    one = " ".join(text.split())
    return " ".join("".join(ch for ch in one if unicodedata.category(ch)[0] != "C" and ch not in _BLANK_LOOKING).split())


def _client_anchor_add(machine: str, body: dict[str, Any]) -> tuple[int, dict[str, Any]]:
    """`POST /client/anchor-add` body {project, add: [urls], items?: [ids], sender} -> 200 {result: the anchors tool's own text}; 400 a body that does not fit, a URL that is not a GitHub pull request or issue
    (https://github.com/<owner>/<repo>/pull/<n> or /issues/<n>, nothing else: the machine token is no proof of the owner, so the tool's other shapes, which make the server read mail, chat or files, are not
    taken here), a call over its caps (10 URLs of at most 300 characters, 20 item ids), a `remove` key, or the tool's own refusal (no such project, an item that is completed or in another project, ...) as {error}.
    It is the anchors tool's add and nothing else: the tool's function runs with `remove` empty, so a client route can never take an anchor away. The anchor records who added it as
    "<sender> via a script on <machine>": the token proves the machine, the body names the session (the trust the other script routes give their sender)."""
    project, add, items, sender = body.get("project"), body.get("add"), body.get("items"), body.get("sender")
    if not isinstance(project, str) or not project.strip() or len(project) > 200:
        return 400, {"error": "project is required, at most 200 characters. " + _ANCHOR_ADD_SHAPE}
    if not (isinstance(add, list) and add and all(isinstance(u, str) and u.strip() for u in add)):
        return 400, {"error": "add must be a non-empty list of pull request or issue URLs. " + _ANCHOR_ADD_SHAPE}
    if len(add) > _ANCHOR_ADD_URLS_MAX or any(len(u) > _ANCHOR_ADD_URL_MAX for u in add):
        return 400, {"error": f"add takes at most {_ANCHOR_ADD_URLS_MAX} URLs of at most {_ANCHOR_ADD_URL_MAX} characters each"}
    if items is not None and not (isinstance(items, list) and all(isinstance(i, str) and i.strip() for i in items)):
        return 400, {"error": "items must be a list of item ids, or left out. " + _ANCHOR_ADD_SHAPE}
    if items is not None and len(items) > _ANCHOR_ADD_ITEMS_MAX:
        return 400, {"error": f"items takes at most {_ANCHOR_ADD_ITEMS_MAX} item ids"}
    if not isinstance(sender, str):
        return 400, {"error": "sender is required, as text. " + _ANCHOR_ADD_SHAPE}
    if not all(_ANCHOR_ADD_URL.fullmatch(u) for u in add):
        return 400, {"error": "only pull request and issue URLs are accepted here: https://github.com/<owner>/<repo>/pull/<number> or https://github.com/<owner>/<repo>/issues/<number>, with nothing before or after"}
    if body.get("remove"):
        return 400, {"error": "a client route only adds anchors; removing one is the anchors tool's, not this route's"}
    try:
        by = _owner_words._script_sender({"sender": _plain_sender(sender)}, machine)
        return 200, {"result": _anchors_tool._anchors(project, add, items or None, None, by)}
    except ToolError as e:
        return 400, {"error": str(e)}


_NO_SUCH_WRITE = "no such write"       # what the client API answers (404) to a verb _VERBS has no handler for; client_write reads it to tell a verb it handled from a guess


def _stale_wake_after_release(body: dict[str, Any]) -> None:
    """A release was recorded (items it settled may be what another item waited for): the stale-wait check is asked for on this board, not waited for, and wakes the movers it finds (health/stale_wait_wake.py). A dry run settled nothing."""
    if body.get("dry_run"):
        return
    from stackshot.health import stale_wait_wake as _stale_wake  # noqa: PLC0415  — health/ sits outside the layers
    _stale_wake.check_later("release")


@_passmemo.drawing()      # reads only: the roster is built once for every key named
def _not_their_keys(machine: str, body: dict[str, Any]) -> tuple[int, dict[str, Any]] | None:
    """(403, why) when the token is held to its own sessions (service/member_scope.py) and `keys` names one that is not theirs; None otherwise. The answer is the same whether or not a hold is there."""
    keys = body.get("keys")
    keys = [keys] if isinstance(keys, str) else keys if isinstance(keys, list) else []
    who = _scope.MACHINE + machine
    if all(_scope.may_hold(who, k.strip()) for k in keys if isinstance(k, str) and k.strip()):
        return None
    return 403, {"error": "keys = sessions of your own"}


@dataclass(frozen=True)
class _Verb:
    """One write of /client/{what}: its handler and what the route and the held-caller check ask of it."""
    run: _Handler | None                 # (machine, body) -> (status, JSON); None: client_write answers the verb itself
    pass_ok: bool = False                # a pass (a trade of the caller's own key, service/caller_pass.py) opens it, instead of a machine token: the New session form's agent calls, sala's vouch for a front agent's relay and its owner's answer from a tap on a card, and the fleet tool's web server's sign-in question. A pass opens nothing else of /client but the For you list's two writes and the color tool's, which have their own routes
    fleet_wide: bool = False             # the fleet's own scripts call it: it replaces a snapshot of the whole fleet, or acts on an item or a page whoever holds it, so no member's machine calls it
    own_host: bool = False               # a job's own machine calls it: `host` with the unit names the item, so a held caller's is its token's (the name before the first dot)
    sources: bool = False                # its fields name repositories and pages the server reads
    own_sender: bool = False             # it judges or replaces `sender` itself
    labels: tuple[str, ...] = ()         # fixed labels the fleet tool's scripts write under: no session's or member's name, taken from a held caller on this write alone
    capped: tuple[Any, int] | None = None    # (the module whose `too_large` caps the body, the status over it): refused before it is parsed


_NOT_SOURCES = ("sender", "text", "options", "action", "marker", "request_id")      # fields of a `sources` write that name no source, or are prose the server reads none out of
_PROMPT_LABEL = "sala-stuck"      # the one label a held caller's terminal prompt is written under
_QUESTION_LABEL = "sala"      # what a held caller's parked question is written under; the label it sends only finds the item again


def _holds_machine(machine: str) -> bool:
    """Whether this write's caller is held to what is its own: a member's machine token, or the pass of a key approved as a member's. A pass of a key with no member (the web server's, the
    fleet tool's) reads no clients file, so a file that cannot be read holds none."""
    return _scope.restricted(_scope.MACHINE + machine)


@_passmemo.drawing()      # reads only
def _held_refusal(who: str, machine: str, what: str, body: dict[str, Any]) -> tuple[int, dict[str, Any]] | None:
    """(status, why) when `who` is held to what is its own (service/member_scope.py) and this write reaches past it; None when it may go on. `message` is judged where the
    tool's messages are (service/messaging.py)."""
    if not _holds_machine(machine):
        return None
    if what == _agent_state_svc.VERB and _agent_state_svc.admits_held(machine):      # the one token a board's own machine entry names posts that board's agents
        return None
    verb = _VERBS.get(what) or _Verb(None)
    if verb.fleet_wide or (what == "orphan-handover" and body.get("apply") is True):      # the apply moves items whoever held them; its dry run writes nothing
        return 403, {"error": f"{what} is the whole fleet's to write"}
    if what in _VERBS and what not in _reach.CLIENT_WRITES:
        return 403, {"error": _reach.CLIENT_CLOSED}
    sender, pane = (str(body.get(k) or "").strip() for k in ("sender", "session"))
    if what == "catch":      # here `sender` is who started the turn that was caught; the writer is `pane`
        sender, pane = "", str(body.get("pane") or "").strip()
    if what == "terminal-prompt" and sender:     # the label is only written on the item, so whatever a held caller sends is replaced; its `session` is what is judged
        sender = body["sender"] = _PROMPT_LABEL
    if not verb.own_sender and sender and sender not in verb.labels and not _scope.may_send_as(who, sender):
        return 403, {"error": "sender = your own name, an agent listed as yours or a session this machine reports"}
    if what == "catch" and pane and (not _scope.may_send_as(who, pane) or pane.startswith("cse_")):      # a catch's pane is a terminal's, never a cloud id
        return 403, {"error": "pane = a session of your own"}
    if what == "terminal-prompt" and pane and not _scope.may_prompt(who, pane):
        return 403, {"error": "session = a session of your own"}
    if what == "register":
        uuid = str(body.get("uuid") or body.get("sessionId") or "").strip().lower()
        if not _scope.may_report(who, uuid, str(body.get("name") or "").strip()):
            return 403, {"error": "uuid and name = a session of your own"}
    if what == "event":
        if str(body.get("machine") or machine) != machine:
            return 403, {"error": "machine = the machine of this token"}
        body.pop("text", None)        # free words that the wake would hand the waiting session: the server's own line about the event goes instead
        body.pop("result", None)
    host = str(body.get("host") or "").strip()
    if verb.own_host and (host.split(".")[0].lower() != machine.split(".")[0].lower() or _scope._board_only(who) and host.lower() != machine.lower()):      # an alert item is marked with the host as written
        return 403, {"error": "host = the machine of this token"}
    if what == "seen" and str(body.get("uuid") or "").lower() not in _clients.sessions_on(machine):
        return 200, {"ok": False}      # as for a session the server does not know
    if verb.sources:
        if what == "anchor-add":
            tool, args = "anchors", {k: body.get(k) for k in ("project", "add")}
        else:
            tool, args = "create", {k: v for k, v in body.items() if k not in _NOT_SOURCES}
        if why := _member_sources.refusal(tool, args, who):
            return 403, {"error": why}
    return None


def _client_post(machine: str, what: str, body: dict[str, Any]) -> tuple[int, dict[str, Any]]:
    """One write of the client API → (status, JSON). `machine` is the token's, never the body's. The token is the caller of the whole write (member_scope.CALLER), as
    the signed-in identity is of a tool call, so the write gates judge what it names."""
    if _caller_pass.is_pass(machine) and not _caller_pass.held(machine):
        return _client_verb(machine, what, body)
    who = _scope.MACHINE + machine
    held_as = _scope.CALLER.set(who)
    try:
        refused = _held_refusal(who, machine, what, body)
        if refused and what in _outside.ACCESS:
            _outside.log_refused(machine, what, refused[0], "held_member")
        answer = refused or _client_verb(machine, what, body)
        if answer[0] == 403 and _holds_machine(machine):      # the refusal above, or the verb's own
            _reach.log_client_refusal(who, "post", what)
        return answer
    finally:
        _scope.CALLER.reset(held_as)


def _client_verb(machine: str, what: str, body: dict[str, Any]) -> tuple[int, dict[str, Any]]:
    """The write `what` names (`_VERBS`), for a caller `_client_post` let through."""
    verb = _VERBS.get(what)
    if verb is None or verb.run is None:
        return 404, {"error": _NO_SUCH_WRITE + ": " + " | ".join(_VERBS)}
    return verb.run(machine, body)


# ---- the handlers of _VERBS, each (machine, body) -> (status, JSON)

def _tool(call: Callable[[str, dict[str, Any]], dict[str, Any]]) -> _Handler:
    """A handler whose `call` answers the 200 body: what it refuses (ToolError) is a 400 naming why."""
    def run(machine: str, body: dict[str, Any]) -> tuple[int, dict[str, Any]]:
        try:
            return 200, call(machine, body)
        except ToolError as e:
            return 400, {"error": str(e)}
    return run


def _record(call: Callable[[str, dict[str, Any]], tuple[int, dict[str, Any]]], failed: str) -> _Handler:
    """A handler over the project record: a damaged id file (projects.py raises ValueError, mints nothing and writes nothing) is a 503 that says so."""
    def run(machine: str, body: dict[str, Any]) -> tuple[int, dict[str, Any]]:
        try:
            return call(machine, body)
        except ValueError as e:
            return 503, {"error": f"{failed}: {e}"}
    return run


_UNCHANGED = "the project record cannot be read right now, nothing was changed"


def _asked_as(machine: str) -> str:
    """The name a question shows in place of a held caller's label, "" for a caller that names itself."""
    return _QUESTION_LABEL if _holds_machine(machine) else ""


def _recycled(machine: str, body: dict[str, Any]) -> tuple[int, dict[str, Any]]:
    """The fleet tool's end-of-recycle hook: the waits-for-recycle field comes off what the recycle covered."""
    sk = body.get("skipped") or []
    sk = sk.split() if isinstance(sk, str) else sk
    if not isinstance(sk, list):
        return 400, {"error": "skipped is a list of session names (or one space-separated string)"}
    try:
        started = float(body.get("started") or 0)
    except (TypeError, ValueError):
        return 400, {"error": "started is an epoch in seconds"}
    kind = str(body.get("kind") or "recycle")
    if kind not in ("recycle", "reboot"):
        return 400, {"error": "kind = recycle | reboot"}
    try:
        flag_at = float(body.get("flag_at") or 0)
    except (TypeError, ValueError):
        return 400, {"error": "flag_at is an epoch in seconds"}
    return 200, _recycle_svc._recycled(machine, kind, started, str(body.get("result") or "ok"), [str(x) for x in sk], flag_at)


def _released(machine: str, body: dict[str, Any]) -> dict[str, Any]:
    """release.sh: main's tests passed on a released merge, so the items built for that PR are settled (client.py released; with `checked`, the live line of a release whose live check passed)."""
    res = _relsvc.released(str(body.get("pr") or ""), str(body.get("sha") or ""), bool(body.get("dry_run")), str(body.get("checked") or ""))
    _stale_wake_after_release(body)
    return res


def _sweep_released(machine: str, body: dict[str, Any]) -> dict[str, Any]:
    """The same rule for the PRs the running server already holds (client.py sweep-released [--dry-run])."""
    res = _relsvc.sweep_released(bool(body.get("dry_run")))
    _stale_wake_after_release(body)
    return res


def _event(machine: str, body: dict[str, Any]) -> tuple[int, dict[str, Any]]:
    """A machine reports a fleet event an event wait may wait on: a recycle, a fleet op's end, a job's run (client.py event)."""
    try:
        ev = _ew.event_from_report({**body, "machine": body.get("machine") or machine})
    except _ew.EventWaitError as e:
        return 400, {"error": str(e)}
    woken = _evwaits.evwait_report(ev)
    return 200, {"event": _ew.arrival(ev), "woken": [_gh.shown(g) for g in woken]}


def _page_debt_run(machine: str, body: dict[str, Any]) -> tuple[int, dict[str, Any]]:
    """The audit run's pages stage (audit_run.py): the page-debt pass for that run, made here because the debt ledger and the page writes are this process's."""
    run = body.get("run")
    if not isinstance(run, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}-\d{6}", run):     # the shape audit_run._stamp_of writes
        return 400, {"error": "run = the audit run's start stamp, YYYY-MM-DD-HHMMSS"}
    try:
        deadline = float(body["deadline"]) if body.get("deadline") not in (None, "") else None
        if deadline is not None and not math.isfinite(deadline):
            raise ValueError(deadline)
    except (TypeError, ValueError):
        return 400, {"error": "deadline = an epoch in seconds (the end of the run's time budget), or left out"}
    enabled = _page_debt.enabled()
    return 200, {"enabled": enabled, "mode": _page_debt.mode() if enabled else "", "counts": _pdsvc.page_debt_pass(run=run, deadline=deadline)}


def _message(machine: str, body: dict[str, Any]) -> tuple[int, dict[str, Any]]:
    """A script sends a message the way a session's `message` tool does."""
    to, text, sender = (str(body.get(k) or "") for k in ("to", "text", "sender"))
    if str(body.get("release") or "") == "green" and text.strip() and sender.strip() and not _holds_machine(machine):   # release.sh's green result: log-only (the turn rule's second build)
        try:
            res = _relsvc._release_green(to, text, sender.strip(), machine, str(body.get("pr") or ""))
        except Exception as e:  # noqa: BLE001  — what the log-only path cannot do is delivered as before, never lost
            print(f"release: log-only failed, delivering instead: {e}", file=sys.stderr, flush=True)
            res = None
        if res is not None:
            _messaging.count_client_call(to, text, sender)
            return 200, {"result": res}
    # No For you row for a failed release: release.sh's raw text told him nothing he could act on and stayed after the fix.
    # The builder gets the message below; he hears of a failure through the item it serves.
    tok = _messaging.begin_client_call()          # the tool middleware does not see this route: the call's handled mark (call_log.handled) is collected here, as the middleware does for the tool
    try:
        out = _messaging._message(to, text, sender, f"machine:{machine}", machine, **({"fyi": True} if body.get("fyi") is True else {}), **({"question": True} if body.get("question") is True else {}), **({"reply_to": body["reply_to"]} if isinstance(body.get("reply_to"), str) and body["reply_to"] else {}))
    except ToolError as e:
        _messaging.count_client_call(to, text, sender, e, token=tok)          # its refusal is logged here, as the tool's is
        if getattr(e, "kind", "") == "member-no-message":      # answered 400 as every refused message, so no 403 writes this line
            _reach.log_client_refusal(_scope.MACHINE + machine, "post", "message")
        return 400, {"error": str(e)}
    except BaseException:
        _messaging.end_client_call(tok)
        raise
    _messaging.count_client_call(to, text, sender, token=tok)
    return 200, {"result": out}


def _handover(machine: str, body: dict[str, Any]) -> tuple[int, dict[str, Any]]:
    """A box's PostToolUse hook saw a SendMessage to a background agent that names an item (pages.py touch)."""
    to, text, sender = (str(body.get(k) or "").strip() for k in ("to", "text", "sender"))
    if not (to and text and sender):
        return 400, {"error": "to, text and sender are required: the recipient, the message and the sending session"}
    text = _lines.cut_message(str(body.get("text"))).strip()      # as the hook cuts it (pages.py handover): no caller makes the server read more
    if _messaging._only_informs(text):      # a SendMessage that says in a fixed phrase that nothing is needed (and asks nothing) hands nothing over
        return 200, {"result": ""}
    try:
        return 200, {"result": _agent_names._name_on_handover(to, text, sender, via=f"SendMessage on {machine}").strip()}
    except ToolError as e:
        return 400, {"error": str(e)}


def _cap_words(machine: str, body: dict[str, Any]) -> dict[str, Any]:
    """tools/cap_words.py --apply: his park words already in the store, or a long wait's real-world date, recorded through the normal write path."""
    if "basis" in body:
        by = _owner_words._script_sender(body, machine)
        gid = _norm_id(str(body.get("item") or ""))
        out = _update_svc._update(gid, wait_basis=str(body.get("basis") or ""), sender=by)
        return {"item": _gh.shown(gid), "action": "set", "result": out.splitlines()[0] if out else ""}
    return _owner_words._record_cap_words(body, machine)


def _migrate(machine: str, body: dict[str, Any]) -> tuple[int, dict[str, Any]]:
    """tools/migrate_model.py: the migration onto the item model, planned by the script, applied here through the normal save path (begin | apply | end)."""
    gate = _migrations.migration_gate(machine, body)       # off by default ([model] migration), and only the named sessions on the named machines
    if gate is not None:
        return gate
    try:
        return 200, _migrations.migrate_write(body, machine)
    except ToolError as e:
        return 400, {"error": str(e)}


def _register(machine: str, body: dict[str, Any]) -> tuple[int, dict[str, Any]]:
    """A session says it exists (its SessionStart hook)."""
    try:
        s = _clients.register(machine, _scope.as_reported(_scope.MACHINE + machine, body))
    except ValueError as e:
        return 400, {"error": str(e)}
    return 200, {"ok": True, "name": s.get("name") or "", "machine": s.get("machine")}


def _setup_result(machine: str, body: dict[str, Any]) -> tuple[int, dict[str, Any]]:
    """A PC's own provisioning run ended (client.py setup-result): kept per machine, drawn on its Machines column."""
    ok = body.get("ok")
    if not isinstance(ok, bool):
        return 400, {"error": "ok = true (the run succeeded) or false (it failed at step, for reason)"}
    try:
        rec = _clients.setup_result(machine, ok, str(body.get("step") or ""), str(body.get("reason") or ""))
    except ValueError as e:
        return 400, {"error": str(e)}
    return 200, {"machine": machine, "setup": rec}


def _ack(machine: str, body: dict[str, Any]) -> tuple[int, dict[str, Any]]:
    """A puller confirms what it delivered and what it could not: lines that were handed to its machine."""
    d, f = body.get("delivered") or [], body.get("failed") or []
    if not (isinstance(d, list) and isinstance(f, list)):
        return 400, {"error": "delivered and failed are lists of line ids"}
    who = _scope.MACHINE + machine
    d, f = (_inbox.taken_by(machine, [str(x) for x in ids]) for ids in (d, f))
    if _holds_machine(machine):
        with _passmemo.drawing():      # reads only: one roster for both lists
            d, f = [_scope.own_lines(who, _inbox.peek(ids)) for ids in (d, f)]
    acked = _inbox.peek(d)           # step 2: the lines are gone once acked; a hand-off notice among them is the delivery of its hand-off
    removed = _inbox.ack(d, f)
    if acked:
        _handoff.handoff_acked(acked)
    return 200, {"removed": removed}


def _held_lines(machine: str, body: dict[str, Any]) -> tuple[int, dict[str, Any]]:
    """A session's UserPromptSubmit hook fetches the notices held for it while it was busy (held.py); handed over once."""
    uuid = str(body.get("uuid") or "").lower()
    if not _clients.UUID.match(uuid):
        return 400, {"error": "uuid = the session's transcript id"}
    rec = _clients.sessions_on(machine).get(uuid)       # as drain: only a session the server holds for THIS machine, and its name is the server's record, never the request's
    if rec is None:
        return 200, {"text": "", "ids": []}
    name = str(rec.get("name") or "")
    if not _scope.may_take(_scope.MACHINE + machine, uuid, name):
        return 200, {"text": "", "ids": []}
    if "ack" in body:       # the hook printed these lines: they go (until then they are leased, and offered again when the lease runs out)
        ids = body.get("ack")
        if not (isinstance(ids, list) and all(isinstance(x, str) for x in ids)):
            return 400, {"error": "ack = the list of line ids the hook printed"}
        return 200, {"removed": _held.ack(uuid, name, ids=ids, shown=True)}
    if not _owners.deliverable(machine, {uuid: name}):     # another machine owns this session, or it is moving: its lines wait
        return 200, {"text": "", "ids": []}
    _held.mark_client(uuid, name)       # this session's hook fetches held lines: from now on a notice that asks nothing of it is held (the rollout gate)
    text, ids = _held.lease(uuid, name)
    return 200, {"text": text, "ids": ids}


def _drain(machine: str, body: dict[str, Any]) -> tuple[int, dict[str, Any]]:
    """No puller on the machine: a session's own hook fetches what waits for it, at its next prompt."""
    uuid = str(body.get("uuid") or "").lower()
    if not _clients.UUID.match(uuid):
        return 400, {"error": "uuid = the session's transcript id"}
    rec = _clients.sessions_on(machine).get(uuid)
    claimed = str((rec or {}).get("name") or body.get("name") or "").strip()
    new: dict[str, Any] = {}
    with _passmemo.drawing():      # the checks only read: closed before the writes below
        if not _scope.may_take(_scope.MACHINE + machine, uuid, claimed):    # before the record below: a claimed name that is another's is not written down either
            return 200, {"deliveries": []}
        if rec is None:
            if not _scope.may_report(_scope.MACHINE + machine, uuid, claimed):
                return 200, {"deliveries": []}
            new = _scope.as_reported(_scope.MACHINE + machine, {"uuid": uuid, "name": str(body.get("name") or "")})
    if rec is None:
        try:
            rec = _clients.register(machine, new)
        except ValueError as e:
            return 400, {"error": str(e)}
    else:
        _clients.seen(machine, uuid)
    return 200, {"deliveries": _inbox.take(_owners.deliverable(machine, {uuid: str(rec.get("name") or "")}), digest=_messaging.digest_fyi, on_filed=_handoff.handoff_acked, taker=machine)}


def _token_machines() -> set[str]:
    """The sala machines ([fleet] sala_machines) that hold an ordinary token and are not held as a member's: the names that may claim a session's owner record or have one set to them. A member's machine may write no record, so one set to it could never leave it."""
    try:
        d = json.loads(Path(_CLIENTS).read_text(encoding="utf-8"))
        named = _cfg.get("fleet", "sala_machines")
        named = named if isinstance(named, list) else []
        return {str(n) for n, v in d.items() if str(n) in named and isinstance(v, dict) and not v.get("jobs_only") and not _holds_machine(str(n))}
    except Exception:       # no readable clients file: no name is one
        return set()


def _owner(machine: str, body: dict[str, Any]) -> tuple[int, dict[str, Any]]:
    """Which machine may run a session (fleet/owners.py): claim, set, rename or release one record; the machine is the token's."""
    return _owners.change(machine, body, _token_machines())


def _say(key: str, **fields: Any) -> str:
    """The English line a consent write records."""
    return _i18n.t(key, "en", **fields)


# The writes of /client/{what}, one entry per verb; the 404 for a verb that is none of them names them all, in this order.
# A handler names its service when it is called, never when the table is built (a suite that replaces a service's function sets it on that module).
_VERBS: dict[str, _Verb] = {
    "keys-approve": _Verb(lambda m, b: _outside.write("keys-approve", m, b)),       # access given over the API (service/outside_reads.py)
    "client-mint": _Verb(lambda m, b: _outside.write("client-mint", m, b)),
    "delivery-points": _Verb(lambda m, b: _outside.write("delivery-points", m, b)),      # the delivery export's second question
    "message": _Verb(_message, own_sender=True),
    "handover": _Verb(_handover),
    "held": _Verb(_held_lines),
    "inbox-hold": _Verb(lambda m, b: _not_their_keys(m, b) or _inbox_holds.api_hold(b)),      # a fleet tool on another box holds a pane's inbox across its relaunch (kept in the API's own held-api-<source>.txt, which the server's readers count with held-<source>.txt, with a time that expires)
    "inbox-release": _Verb(lambda m, b: _not_their_keys(m, b) or _inbox_holds.api_release(b)),     # ... and lifts it
    "project-agent": _Verb(_record(lambda m, b: _project_agent(m, b), "the project record cannot be read or written right now, nothing was recorded"), pass_ok=True),     # phase A: a front agent or the keeper lists a new agent of the project (client.py post project-agent)
    "project-agent-mandate": _Verb(_record(lambda m, b: _project_agent_mandate(m, b), _UNCHANGED)),     # the keeper or a front agent changes the mandate line of a listed agent (client.py post project-agent-mandate)
    "project-agent-rename": _Verb(_record(lambda m, b: _project_agent_rename(m, b), _UNCHANGED), pass_ok=True),      # the form renames an agent's entry on the project's page, in place (client.py post project-agent-rename)
    "project-agent-retire": _Verb(_record(lambda m, b: _project_agent_retire(m, b), _UNCHANGED), pass_ok=True),      # sala retired a session; the form removes its line from the page's agents map with a timeline line, or drops its pending agent (client.py post project-agent-retire)
    "project-agent-move": _Verb(_record(lambda m, b: _project_agent_move(m, b), _UNCHANGED), pass_ok=True),      # the form moves an agent's entry to a project of another board (client.py post project-agent-move)
    "project": _Verb(lambda m, b: _new_project(m, b), sources=True, labels=("sala-web",)),       # the fleet tool's New session form makes a project and its gbrain page (client.py post project)
    "project-list": _Verb(lambda m, b: _project_list(m, b), labels=("sala-web",)),      # ... and lists a hidden one again (client.py post project-list)
    "question": _Verb(lambda m, b: _question_svc._question(m, b, _asked_as(m)), sources=True, own_sender=True),      # a script files a question for the owner as a needs=decision item (client.py post question)
    "question-close": _Verb(lambda m, b: _question_svc._question_close(m, b, _asked_as(m)), own_sender=True),      # the script retires the question it filed (client.py post question-close)
    "terminal-prompt": _Verb(lambda m, b: _terminal_prompt_svc._terminal_prompt(m, b), labels=(_PROMPT_LABEL,)),   # sala: a pane waiting in its terminal is a row in the owner's Your move list (client.py post terminal-prompt open | clear)
    "job-gap": _Verb(lambda m, b: _job_gap._jobgap_post(m, b), labels=("sala-unit-gaps",)),       # sala: a gap in a scheduled job is one item per (timer, code), moved by the owning repo's builder (client.py post job-gap open | clear)
    "job": _Verb(lambda m, b: _jobs_svc.post(m, b)),           # the jobs record: one scheduled job created, changed or removed (client.py post job put | remove)
    "outside-agent": _Verb(lambda m, b: _outside_agents.post(m, b)),      # a member registers or ends an agent they bring from outside the instance (client.py post outside-agent put | end)
    "catch": _Verb(lambda m, b: _catches._catch_post(m, b)),         # a front agent's hook: a turn that signed off with a no-ask phrase after a trigger-started turn is one line of the catch log (client.py post catch)
    "anchor-add": _Verb(lambda m, b: _client_anchor_add(m, b), sources=True),    # a plugin hook adds the anchors of a PR or issue a session made, as the anchors tool's add does (client.py post anchor-add)
    "consent-verdict": _Verb(lambda m, b: _consent_cross.cross(m, b, _say)),     # a member's own check of a personal source found something: the verdict (and a ticked summary) crosses to the shared item, nothing else (client.py post consent-verdict)
    "consent-twin": _Verb(lambda m, b: _consent_twin.twin(m, b, lambda project, anchor, who: _anchors_tool._anchors(project, [anchor], None, None, who), _say)),     # a member's personal board keeps the twin of a shared item whose consent is state A: the anchor, then the item that waits on it (client.py post consent-twin)
    "consent-stop": _Verb(lambda m, b: _consent_end.stop(m, b, _say)),     # the member stops a consent that is given: the record goes to stopped, the item goes on (client.py post consent-stop)
    "consent-twin-end": _Verb(lambda m, b: _consent_end.end_twins(m, b, lambda project, anchor, who: _anchors_tool._anchors(project, None, None, [anchor], who), _say)),     # a member's personal board ends the twins whose shared consent is no longer given, log-only until [consent] end_twins_from (client.py post consent-twin-end)
    "item-open": _Verb(lambda m, b: _item_open._itemopen_post(m, b), sources=True),     # a script opens one board item for a background agent of a project, once per marker while it is open (client.py post item-open)
    "item-sync": _Verb(lambda m, b: _item_sync._itemsync_post(m, b), fleet_wide=True),     # a script keeps one item (the person's, or the project lead's) in step with a condition: open, refresh, close by its marker (client.py post item-sync)
    "job-failed": _Verb(lambda m, b: _job_alert._jobalert_failed_post(m, b), own_host=True),    # a scheduled job's run failed on a machine: one item per (unit, host) for the project's builder, a repeat adds the run's time (client.py job-failed)
    "job-ok": _Verb(lambda m, b: _job_alert._jobalert_ok_post(m, b), own_host=True),        # the job's next run succeeded: the item of (unit, host) closes, none open is a no-op (client.py job-ok)
    "stale-wait-close": _Verb(lambda m, b: _stale_wait_close.close_post(m, b), fleet_wide=True),      # the stale-waits check (audit/stale_waits.py): a waiting item judged defunct on two runs 12 hours apart closes, on a board whose mode is close and that names no keeper (client.py post stale-wait-close)
    "cap-words": _Verb(_tool(_cap_words), fleet_wide=True),
    "state": _Verb(_tool(lambda m, b: _owner_words._state_write(b, m))),         # retired: the route answers 400 with the refusal naming what update takes instead (client.py post state sends nothing any more)
    "rebullet": _Verb(_tool(lambda m, b: _rebullet_svc._rebullet_write(b, m))),      # tools/rebullet_descriptions.py: an open item's description rewritten as short bullets, checked for loss, through the normal write path
    "bare-board-id": _Verb(_tool(lambda m, b: _bare_id_write.write(b, m))),   # tools/bare_board_id_report.py --apply: an open item's or a canvas's old single-board ids written with the board's name
    "migrate": _Verb(_migrate),
    "register": _Verb(_register),
    "seen": _Verb(lambda m, b: (200, {"ok": _clients.seen(m, str(b.get("uuid") or ""))})),          # a sign of life from a registered session (its Stop hook)
    "poll": _Verb(None),        # the puller's long poll: client_write answers it itself
    "ack": _Verb(_ack),
    "drain": _Verb(_drain),
    "recycled": _Verb(_recycled),
    "recycle-due": _Verb(_tool(lambda m, b: _recycle_svc._recycle_due(m, str(b.get("item") or ""), str(b.get("pr") or "")))),   # a script marks a recycle as due on an item (client.py recycle-due)
    "released": _Verb(_tool(_released), fleet_wide=True),
    "sweep-released": _Verb(_tool(_sweep_released), fleet_wide=True),
    "sweep-step-proof": _Verb(_tool(lambda m, b: _proofs.sweep_proofs(bool(b.get("dry_run")))), fleet_wide=True),   # every open step whose proof (a PR merged or released) already happened is settled (client.py sweep-step-proof [--dry-run])
    "page-debt": _Verb(_page_debt_run, fleet_wide=True),
    "orphan-handover": _Verb(_tool(lambda m, b: _handoff.orphan_handover(apply=b.get("apply") is True))),   # the audit run's hand-over of open items whose mover is gone (audit_run.py); a dry run unless the body says apply
    "backfill-contact": _Verb(_tool(lambda m, b: _contacts._contact_backfill(dry=b.get("apply") is not True)), fleet_wide=True),   # every open item without a live contact gets one (client.py backfill-contact [--dry-run]); a dry run unless the body says apply
    "decision-canvas": _Verb(_tool(lambda m, b: _canvas_migrate.run(dry=b.get("apply") is not True)), fleet_wide=True),   # every open decision's canvas link moves from its ask to the canvas field (client.py decision-canvas [--apply]); a dry run unless the body says apply
    "repoint": _Verb(_tool(lambda m, b: _repoint.repoint(str(b.get("from") or ""), str(b.get("to") or ""), apply=b.get("apply") is True))),       # what open items hold under a leaving session's name goes to another (client.py repoint FROM TO); a dry run unless the body says apply
    "event": _Verb(_event),
    "setup-result": _Verb(_setup_result),
    _agent_state_svc.VERB: _Verb(lambda m, b: _agent_state_svc.post(m, b), fleet_wide=True, capped=(_agent_state_svc, 400)),   # the fleet's session manager pushes which registered agents are busy and which idle, one machine's in one body that replaces that machine's last snapshot (the audit reads it)
    _machines_svc.VERB: _Verb(lambda m, b: _machines_svc.post(m, b), fleet_wide=True, capped=(_machines_svc, 413)),      # the fleet manager posts its machine list; the last good one is kept in the state folder (client.py post machines)
    _owners.VERB: _Verb(_owner, fleet_wide=True),     # which machine may run a session, moved by the fleet's session manager (client.py post owner claim | set | rename | release)
    _canvas_svc.VERB: _Verb(lambda m, b: _canvas_svc.post(m, b), fleet_wide=True, capped=(_canvas_svc, 413)),      # one page of a canvas moved in, off unless [canvas] import is true (service/canvas.py)
    _said_vouch.VERB: _Verb(lambda m, b: _said_vouch.vouch(m, b), pass_ok=True),    # sala vouches that a front agent's quote is in a human-typed message of its own transcript (a pass of sala's key only: said_vouch.vouch refuses a machine token)
    _client_answer.VERB: _Verb(lambda m, b: _client_answer.post(m, b), pass_ok=True, capped=(_client_answer, 413)),      # the sala app's tap on a decision card: the owner's answer on an item, the board's own answer path (web/client_answer.py)
    _sign_in_check.VERB: _Verb(lambda m, b: _sign_in_check.check(m, b), pass_ok=True),    # the web server asks whether an address may sign in (its own key's pass only)
}
_PASS_VERBS = tuple(name for name, v in _VERBS.items() if v.pass_ok)
_BY_NAME_VERBS = (_client_answer.VERB, _said_vouch.VERB)      # all a pass minted at the board's own name opens, there alone
_PASS_ONLY_FORM = "a pass opens only the New session form's calls and sala's own: " + ", ".join(_PASS_VERBS)


@_passmemo.drawing()      # reads only: the roster is looked at once for all the sessions
def _may_report(machine: str, sessions: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The sessions of a poll as the server records them (`member_scope.as_reported`): all of them, or for a token held to its own, those `member_scope.may_report` lets through."""
    who = _scope.MACHINE + machine
    held = _scope.restricted(who)
    if held:
        items = functools.cache(_scope.held_names)      # the open items are read once a poll, and only when a session needs them
        sessions = [x for x in sessions if _scope.may_report(who, str(x.get("uuid") or x.get("sessionId") or "").strip().lower(), str(x.get("name") or "").strip(), items)]
    return [_scope.as_reported(who, x, held) for x in sessions]


@_passmemo.drawing()      # reads only
def _may_sleep(machine: str, sleeping: Any) -> Any:
    """A poll's `sleeping` as the server takes it: all of it, or for a token held to its own, the marks on rows whose lines it may take (`member_scope.may_take`)."""
    who = _scope.MACHINE + machine
    if not isinstance(sleeping, dict) or not _scope.restricted(who):
        return sleeping
    rows = _clients.sessions_on(machine)
    marks = {str(u).strip().lower(): t for u, t in sleeping.items()}
    return {u: t for u, t in marks.items() if u in rows and _scope.may_take(who, u, str(rows[u].get("name") or ""))}


_BODY_CUT = "the body ended before it was complete"


_NEST_MAX, _DIGITS_MAX = 64, 64        # the most brackets open at once, and the most digits in a run, that a capped body may hold (a machine list nests at most 4 deep and an agent-state body 5, and neither holds a number of more than 20 digits)
_NEST_REASON, _DIGITS_REASON, _NOT_JSON = "the JSON nests too deeply to read", "a number in the JSON has too many digits", "the body is not valid JSON"
# A string, escapes honored, up to its closing quote, or, when it has none, to the end of the body (a lone backslash may end it). The tail always matches, so the engine never backs up into a string and
# retries at a later quote: the scan is linear (an unterminated string of `\"` pairs once cost time that grew with the square of the body).
_STRING = re.compile(rb'"[^"\\]*(?:\\.[^"\\]*)*(?:"|\\?\Z)', re.S)
_DIGIT_RUN = re.compile(rb"(?<![0-9])[0-9]{%d}" % (_DIGITS_MAX + 1))      # tried only where a run starts, so a run of 64 digits costs 64 steps once, not at every digit
_NOT_BRACKET = bytes(b for b in range(256) if b not in b"[]{}")
_STEP = {91: 1, 123: 1, 93: -1, 125: -1}      # [ { open, ] } close


def _too_deep_or_long(raw: bytes) -> str:
    """The refusal (one line) when `raw` nests brackets deeper than `_NEST_MAX` or holds a run of more than `_DIGITS_MAX` digits outside its strings, else "". Strings (an unterminated one runs to the end, so what is
    inside it counts for nothing and the parser then calls the body no JSON) are blanked, then the brackets are summed and the digit runs looked for: every step is a linear pass in C or a single `accumulate`, no
    recursion and no backtracking, so the answer depends neither on the interpreter's recursion, stack or integer-conversion limit nor on how the body is shaped. It runs before the parser does. A bracket that closes
    what was never opened is not counted below zero: such a body is no JSON and the parser stops at it before it can nest."""
    rest = _STRING.sub(b" ", raw)
    brackets = rest.translate(None, _NOT_BRACKET)
    if len(brackets) > _NEST_MAX and max(accumulate(map(_STEP.__getitem__, brackets))) > _NEST_MAX:
        return _NEST_REASON
    return _DIGITS_REASON if _DIGIT_RUN.search(rest) else ""


def _parse_body(raw: bytes) -> tuple[Any, str]:
    """(the JSON object in `raw`, "") or (None, a one-line reason): text that is no JSON, JSON that is no object, a nesting too deep to read, or a number with too many digits. The last two are judged by
    `_too_deep_or_long` before the parser runs; the parser's own limits (recursion, memory, integer digits) give the same two reasons."""
    if b"\x00" in raw or raw[:2] in (b"\xff\xfe", b"\xfe\xff"):      # UTF-16 and UTF-32 text (the parser would detect them): the scan reads bytes as UTF-8, so these are refused as no JSON
        return None, _NOT_JSON
    why = _too_deep_or_long(raw)
    if why:
        return None, why
    try:
        body = json.loads(raw)
    except (RecursionError, MemoryError):
        return None, _NEST_REASON
    except ValueError as e:      # JSONDecodeError and UnicodeDecodeError are the body's own faults; any other ValueError is the parser's limit on the digits of an integer
        if isinstance(e, (json.JSONDecodeError, UnicodeDecodeError)):
            return None, _NOT_JSON
        return None, _DIGITS_REASON
    if not isinstance(body, dict):
        return None, "the body is a JSON object, not a list, text, number, true, false or null"
    return body, ""


async def _capped_body(request: Request, svc: Any) -> tuple[bytes | None, str]:
    """(the body as far as it was read, "" or the refusal of `svc.too_large`); (None, "") when the sender went away mid-body: nothing was parsed or written, and nobody is left to read an answer."""
    over = svc.too_large(request.headers.get("content-length"))       # a declared length over the cap is refused before a byte is read
    chunks: list[bytes] = []      # joined once: a running `raw += chunk` copies the whole body at every chunk
    size = 0
    if not over:
        try:
            async for chunk in request.stream():      # whatever the header says, the body is read no further than one chunk past the cap
                chunks.append(chunk)
                size += len(chunk)
                over = svc.too_large(size)
                if over:
                    break
        except ClientDisconnect:
            return None, ""
    return b"".join(chunks), over


async def _session_state_write(request: Request, key: str) -> Response:
    """`POST /client/session-state` with an agent key: the VM is the one the server holds for that key (service/session_state.py `vm_of`)."""
    from starlette.concurrency import run_in_threadpool
    nocache = {"Cache-Control": "no-store"}
    machine = await run_in_threadpool(_session_state.vm_of, key)
    if not machine:
        return PlainTextResponse("unauthorized: a VM's agent key is required", status_code=401)
    _requestlog.note(request, caller=machine, route="/client/" + _session_state.VERB)
    raw, over = await _capped_body(request, _session_state)
    if raw is None:
        return JSONResponse({"error": _BODY_CUT}, status_code=400, headers=nocache)
    if over:
        return JSONResponse({"error": over}, status_code=413, headers=nocache)
    body, why = _parse_body(raw)
    if why:
        return JSONResponse({"error": why}, status_code=400, headers=nocache)
    status, out = await run_in_threadpool(_session_state.post, machine, body)
    return JSONResponse(out, status_code=status, headers=nocache)


async def client_write(request: Request):
    """The client API's writes: what a machine's hooks and its puller send, each proved by the machine's token.
    `poll` is the puller's long poll: it reports the sessions live on the machine (the machine's sign of life), and is held
    open until a line waits for one of them or `wait` seconds pass."""
    import asyncio
    from starlette.concurrency import run_in_threadpool
    what = str(request.path_params.get("what", ""))
    if what == _session_state.VERB and _session_state.offered(key := _presented(request.headers.get("authorization", ""))):      # the one /client call a VM's agent key opens
        return await _session_state_write(request, key)
    signed_in = None      # the addresses of a call made with a pass minted at the board's own name (web/client_answer.py); None for every other call
    tap = _caller_pass.by_name_pass(request.headers.get("authorization", "")) if _scope.BY_NAME.get() else ""
    if tap and what in _BY_NAME_VERBS:
        machine, refused, signed_in = tap, "", request.headers.getlist(_client_answer.SIGNED_IN)
        _requestlog.note(request, caller="key " + tap[len(_caller_pass.MACHINE_PREFIX):][:16])
    else:
        machine, refused = _client_caller(request, what in _PASS_VERBS, sign_in=what == _sign_in_check.VERB)
    if refused:
        if what in _outside.ACCESS:
            _outside.log_refused(_caller_pass.pass_machine(request.headers.get("authorization", ""))[:len(_caller_pass.MACHINE_PREFIX) + 16], what, 403, "pass")
        if _caller_pass.held(pm := _caller_pass.pass_machine(request.headers.get("authorization", ""))):
            _reach.log_client_refusal(_scope.MACHINE + pm[:len(_caller_pass.MACHINE_PREFIX) + 16], "post", what)
        return _sign_in_refused() if refused == "sign_in" else JSONResponse({"error": _PASS_ONLY_FORM}, status_code=403, headers={"Cache-Control": "no-store"})
    if not machine:
        return PlainTextResponse("unauthorized: a machine token is required (Authorization: Bearer …)", status_code=401)
    if what == _client_answer.VERB and (no := _client_answer.refusal(machine, signed_in)) is not None:      # sala's key first: a caller that may not answer is refused before its body is read, whatever the body or the item
        _client_answer.line(machine, "", no[0], "refused")
        return JSONResponse(no[1], status_code=no[0], headers={"Cache-Control": "no-store"})
    capped = _VERBS[what].capped if what in _VERBS else None     # a whole fleet's report or a whole page in one body
    if capped:
        svc, over_status = capped
        raw, over = await _capped_body(request, svc)
        if raw is None:
            return JSONResponse({"error": _BODY_CUT}, status_code=400, headers={"Cache-Control": "no-store"})
        if over:
            if what == _client_answer.VERB:
                _client_answer.line(machine, "", over_status, "toolong")
            return JSONResponse({"error": over}, status_code=over_status, headers={"Cache-Control": "no-store"})
        body, why = _parse_body(raw)
        if why:
            if what == _client_answer.VERB:
                _client_answer.line(machine, "", 400, "badbody")
            return JSONResponse({"error": why}, status_code=400, headers={"Cache-Control": "no-store"})
    else:
        try:
            body = await request.json()
        except Exception:
            body = None
    if not isinstance(body, dict):
        if what == _said_vouch.VERB:
            _requestlog.note(request, route="/client/" + what, reason="body")
        if what == _sign_in_check.VERB:
            _requestlog.note(request, route="/client/" + what, reason="body")
            _sign_in_check.bad_body()
        if what in _outside.ACCESS:
            _outside.log_refused(machine, what, 400, "bad_body")
        return JSONResponse({"error": "the body is a JSON object"}, status_code=400)
    nocache = {"Cache-Control": "no-store"}
    if what == "poll":
        _requestlog.note(request, route="/client/poll")
        sessions = [x for x in (body.get("sessions") or []) if isinstance(x, dict)]
        try:
            wait = min(_POLL_MAX, max(0.0, float(body.get("wait") or 0)))
        except Exception:
            wait = 0.0
        sessions = await run_in_threadpool(_may_report, machine, sessions)
        facts = body.get("facts") if isinstance(body.get("facts"), dict) else {}
        sleeping = await run_in_threadpool(_may_sleep, machine, body.get("sleeping"))
        await run_in_threadpool(_clients.checkin, machine, sessions, facts, bool(body.get("partial")), sleeping=sleeping)
        if "test_slots" in facts and not await run_in_threadpool(_scope.restricted, _scope.MACHINE + machine):     # a held token's word is not the board's
            _slots.receive(machine, facts["test_slots"])
        current = await run_in_threadpool(_clients.current, machine)        # what is current, so a box behind it updates itself when idle (puller 9)
        live = {str(x.get("uuid") or x.get("sessionId") or "").lower(): str(x.get("name") or "") for x in sessions}
        mine = await run_in_threadpool(_clients.sessions_on, machine)        # only what the server holds for THIS machine is served
        # the name a line is matched by is the one the server kept for the session (checkin has just applied the report), never the CLI's placeholder
        # a relaunched pane reports ("pane-x": its lines then matched nobody); the newest registration settles namesakes
        live = {u: str(mine[u].get("name") or n) for u, n in live.items() if u in mine}
        who = _scope.MACHINE + machine
        live = await run_in_threadpool(_passmemo.drawing()(lambda: {u: n for u, n in live.items() if _scope.may_take(who, u, n)}))
        rank = {u: _clients._ts(mine[u].get("registered")) for u in live}
        deadline = time.time() + wait
        seen, full_at = None, 0.0      # the stamp the last take stood on, and when the next one is due whatever the stamp says
        try:
            while True:
                deliveries = []
                if live:      # a take is costly (the session index): only when something it reads has moved, on the interval, and at the poll's end
                    stamp = await run_in_threadpool(lambda: (_inbox.stamp(), _owners.stamp()))      # before the take, so a write during it is seen next turn
                    if stamp != seen or time.time() >= min(full_at, deadline):
                        deliveries = await run_in_threadpool(lambda: _inbox.take(_owners.deliverable(machine, live), rank=rank, digest=_messaging.digest_fyi, on_filed=_handoff.handoff_acked, taker=machine))
                        seen, full_at = stamp, time.time() + _inbox.FULL_TAKE
                if deliveries or time.time() >= deadline or _stopping.stopping():      # the server was told to stop: the poll ends now with what it has, the puller polls again once the server is back
                    break
                await _stopping.pause(1.0)
        except asyncio.CancelledError:      # the server is stopping while it holds this poll: answer empty, no traceback, no 500;
            deliveries = []                 # a line taken in that moment is leased, and returns to the inbox when its lease runs out
        return JSONResponse({"deliveries": deliveries, "machine": machine, "current": current}, headers=nocache)
    if signed_in is None:
        status, out = await run_in_threadpool(_client_post, machine, what, body)      # delivery can take seconds: off the event loop
    elif what == _said_vouch.VERB:
        status, out = await run_in_threadpool(_client_answer.vouch, machine, body, signed_in)
    else:      # as sala's pass at the root: the write is the member's own, so no caller is set for the write gates to hold
        status, out = await run_in_threadpool(_client_answer.post, machine, body, signed_in)
    if not (status == 404 and str(out.get("error", "")).startswith(_NO_SUCH_WRITE)):
        _requestlog.note(request, route="/client/" + what)          # a verb the table took is a route of its own; a guess stays `/client/{other}` in the request log
    if what in (_said_vouch.VERB, _sign_in_check.VERB):
        _requestlog.note(request, reason=out.get("code"))          # a refused vouch or question says which check, as a fixed word: never what was sent
    return JSONResponse(out, status_code=status, headers=nocache)


# The For you list's write for the fleet tool's web server, which holds the machine token and has no board cookie or page token. A sub-path of
# /client, so its own route (the generic one takes a single segment). Only the New session form's caller may (a live pass of an approved key whose
# label covers `sender`, service/caller_pass.py form_pass_ok): a session that holds the machine token must not be able to clear his list.
# Any other caller: 403 with the reason.
_FORYOU_NOT_FORM = ("refused: only the web form may change the For you list: the call must carry a pass of an approved key, "
                    "and `sender` must be that key's label or start with it and a `-`")


def _foryou_form_gate(machine: str, body: dict[str, Any]) -> tuple[int, dict[str, Any]] | str:
    """The checks the route makes -> the sender label to log, or (status, JSON) to answer: 400 for a sender that is no label, 403 unless the call carries a pass of an approved key that covers `sender`."""
    sender = body.get("sender")
    if not isinstance(sender, str) or not sender.strip() or len(sender.strip()) > 80 or any(ord(c) < 32 or ord(c) == 127 for c in sender.strip()):
        return 400, {"error": "sender = the caller's own label: one line of at most 80 characters"}
    sender = sender.strip()
    if not _caller_pass.form_pass_ok(machine, sender):
        return 403, {"error": _FORYOU_NOT_FORM}
    return sender


def _client_foryou_seen(machine: str, body: dict[str, Any]) -> tuple[int, dict[str, Any]]:
    """`POST /client/for-you/seen` body {id: <row id int> | "all", sender} -> 200 {ok, seen: [ids marked], rows: the unseen rows as GET /client/for-you
    serves them}; 400 a bad body, 403 not the web form, 404 a row that is not on the list."""
    gate = _foryou_form_gate(machine, body)
    if not isinstance(gate, str):
        return gate
    rid = body.get("id")
    if not ((isinstance(rid, int) and not isinstance(rid, bool) and rid >= 1) or rid == "all"):
        return 400, {"error": 'id = a row\'s number (a whole number from 1), or "all"'}
    gone = _fy.mark_seen(rid)
    if gone is None:
        return 404, {"error": f"no row {rid} on the For you list (never made, or already seen)"}
    if gone:
        print(f"for-you: seen {'all rows' if rid == 'all' else 'row'} {gone} by {gate} (machine {machine})", file=sys.stderr, flush=True)
        _publish()
    return 200, {"ok": True, "seen": gone, "rows": _fy.payload()["rows"]}


async def _client_foryou_call(request: Request, fn: Any, *args: Any):
    from starlette.concurrency import run_in_threadpool
    machine, refused = _client_caller(request)
    if refused:
        return _sign_in_refused()
    if not machine:
        return PlainTextResponse("unauthorized: a machine token is required (Authorization: Bearer …)", status_code=401)
    try:
        body = await request.json()
        if not isinstance(body, dict):
            raise ValueError
    except Exception:
        return JSONResponse({"error": "the body is a JSON object"}, status_code=400)
    status, out = await run_in_threadpool(fn, machine, *args, body)
    return JSONResponse(out, status_code=status, headers={"Cache-Control": "no-store"})


async def client_foryou_seen(request: Request):
    return await _client_foryou_call(request, _client_foryou_seen)


async def client_item(request: Request):
    """`GET /client/items/{key}[?locale=ko]`: one item, read only (web/client_item.py). A machine's token or a live pass of an approved key opens it (`_client_caller`); the other `/client` reads take the token alone."""
    from starlette.concurrency import run_in_threadpool
    machine, refused = _client_caller(request)
    if refused:
        return _sign_in_refused()
    if not machine:
        return PlainTextResponse("unauthorized: a machine token or a pass is required (Authorization: Bearer …)", status_code=401)
    locale = _client_words.asked(request.query_params)
    if locale is None:
        return JSONResponse({"error": _client_words.REFUSAL}, status_code=400, headers={"Cache-Control": "no-store"})
    status, out = await run_in_threadpool(_client_item.payload, str(request.path_params.get("key", "")), locale, _page_viewer(machine))
    if _page_token(machine):
        out = _vm_reads.clean(out)
    return JSONResponse(out, status_code=status, headers={"Cache-Control": "no-store"})


async def client_canvas(request: Request):
    """`GET /client/canvases/{n}[?locale=ko]`: the current page of one canvas, read only (routes/canvas.py `client_payload`). The callers `client_item` lets in: a machine's token or a live pass of an approved key."""
    from starlette.concurrency import run_in_threadpool
    machine, refused = _client_caller(request)
    if refused:
        return _sign_in_refused()
    if not machine:
        return PlainTextResponse("unauthorized: a machine token or a pass is required (Authorization: Bearer …)", status_code=401)
    locale = _client_words.asked(request.query_params)
    if locale is None:
        return JSONResponse({"error": _client_words.REFUSAL}, status_code=400, headers={"Cache-Control": "no-store"})
    status, out = await run_in_threadpool(_rt_canvas.client_payload, str(request.path_params.get("n", "")), locale, _page_viewer(machine))
    if _page_token(machine):
        out = _vm_reads.clean(out)
    return JSONResponse(out, status_code=status, headers={"Cache-Control": "no-store"})


async def client_api(request: Request):
    machine = _client_machine(request.headers.get("authorization", ""), request)
    if not machine:
        # vm/create.py reads `unauthorized:` from whoami as "this token has ended" (`signins_ended`), so only a record that says so gets that word
        if request.path_params.get("what") == "whoami" and not _token_gone(request.headers.get("authorization", "")):
            return PlainTextResponse("not accepted: no token was presented, or the token record cannot be read or still holds it", status_code=401)
        return PlainTextResponse("unauthorized: a machine token is required (Authorization: Bearer …)", status_code=401)
    what = str(request.path_params.get("what", ""))
    caller = _scope.CALLER.set(_scope.MACHINE + machine)      # who service/member_scope.py asks about, for the reads further down
    try:
        if what not in _reach.CLIENT_READS and what not in _outside.READS and _scope.restricted(_scope.CALLER.get()):      # an outside read has its own list of who may (outside_reads._may_read)
            resp = PlainTextResponse(_reach.CLIENT_CLOSED, status_code=403, headers={"Cache-Control": "no-store"})
        else:
            resp = await _client_api_read(request, machine, what)
        if resp.status_code == 403 and _scope.restricted(_scope.CALLER.get()):
            _reach.log_client_refusal(_scope.CALLER.get(), "get", what)
    finally:
        _scope.CALLER.reset(caller)
    if not (resp.status_code == 404 and bytes(resp.body).startswith(_NO_SUCH_READ.encode())):
        _requestlog.note(request, route="/client/" + what)          # a verb a branch took is a route of its own; a guess stays `/client/{other}` in the request log
    return resp


def _client_read(what: str, params: dict[str, str]):
    """`_client_get` in a worker thread. A read asks the same of the same files for every item, session or name it goes over (`item-facts`: about 1800 stats for 20 items; a held token's: whether the roster's files changed, once per name), and in a thread each
    stat hands the interpreter to another read and waits for it back: it runs as a page draw does, looking at each of them once (core/passmemo.py `drawing`; a read writes nothing)."""
    with _passmemo.drawing():
        return _client_get(what, params)


async def _client_api_read(request: Request, machine: str, what: str):
    if what in _outside.READS:      # what jobs outside the server used to read from its folders (service/outside_reads.py)
        from starlette.concurrency import run_in_threadpool
        status, ctype, body = await run_in_threadpool(_outside.read, what, str(request.query_params.get("key") or ""), machine)
        return Response(body, status_code=status, media_type=ctype, headers={"Cache-Control": "no-store"})
    if what == "search":   # a script's search of the board's items by words (client.py get search <words>; web/client_search.py)
        from starlette.concurrency import run_in_threadpool
        status, out = await run_in_threadpool(_client_search.payload, dict(request.query_params))
        if status != 200:
            return PlainTextResponse(str(out), status_code=status, headers={"Cache-Control": "no-store"})
        return JSONResponse(out, headers={"Cache-Control": "no-store"})
    if what == "jobs":     # the jobs record (client.py get jobs and get job-drift); which jobs, by the token's member (registry/jobs.py)
        from starlette.concurrency import run_in_threadpool
        status, ctype, body = await run_in_threadpool(_jobs_svc.listing, dict(request.query_params), machine)
        return PlainTextResponse(body, status_code=status, media_type=ctype, headers={"Cache-Control": "no-store"})
    if what == "outside-agents":     # a member's agents from outside the instance (client.py get outside-agents); whose, by the token's member (registry/outside_agents.py)
        from starlette.concurrency import run_in_threadpool
        status, ctype, body = await run_in_threadpool(_outside_agents.listing, machine)
        return Response(body, status_code=status, media_type=ctype, headers={"Cache-Control": "no-store"})
    if what == "decision-time":    # the decision-to-live figure the server last counted (client.py get decision-time; the weekly release-speed report reads it)
        from starlette.concurrency import run_in_threadpool
        status, ctype, body = await run_in_threadpool(_decision_figure.client_read, machine)
        return PlainTextResponse(body, status_code=status, media_type=ctype, headers={"Cache-Control": "no-store"})
    if what == "whoami":
        return JSONResponse({"machine": machine}, headers={"Cache-Control": "no-store"})
    if what == _owners.READ:    # which machine owns each session name (fleet/owners.py); the whole fleet's, so no member's machine reads it
        if _holds_machine(machine):
            return JSONResponse({"error": "the session owners are the whole fleet's to read"}, status_code=403, headers={"Cache-Control": "no-store"})
        from starlette.concurrency import run_in_threadpool
        status, out = await run_in_threadpool(_owners.listing, machine)
        return JSONResponse(out, status_code=status, headers={"Cache-Control": "no-store"})
    if what == "config":
        return JSONResponse(_client_config(), headers={"Cache-Control": "no-store"})
    if what == "recycle-wanted":   # the fleet tool's watchdog: "<count> <id>[@<epoch>][~<repo>:pr<N>]…" of what a recycle of this machine would serve now
        from starlette.concurrency import run_in_threadpool
        ids = await run_in_threadpool(_recycle_wanted_tokens, machine)
        return PlainTextResponse(" ".join([str(len(ids)), *ids]), headers={"Cache-Control": "no-store"})
    if what == "puller-lag":       # the fleet tool's watchdog: "<hostname> <reported> <current>" per box whose puller is behind
        from starlette.concurrency import run_in_threadpool
        rows = await run_in_threadpool(_clients.puller_lag)
        if _scope.restricted(_scope.CALLER.get()):      # the other boxes are not known to be this board's
            rows = [r for r in rows if r[0] == machine]
        return PlainTextResponse("".join(f"{h} {r} {c}\n" for h, r, c in rows), headers={"Cache-Control": "no-store"})
    if what == "background-wanted":   # the fleet tool's timer: "<project key> <name prefix> <front agent>" per project that could use a background agent; nothing with [background_agent] enabled off
        from starlette.concurrency import run_in_threadpool
        return PlainTextResponse(await run_in_threadpool(_background_want.wanted_lines), headers={"Cache-Control": "no-store"})
    if what == "project-activity":   # a script's read: {"projects": {<project key>: {"anchor": <epoch | null>, "owner": <epoch | null>}}}, only the projects that have either time
        from starlette.concurrency import run_in_threadpool
        try:
            return JSONResponse(await run_in_threadpool(_project_activity.payload), headers={"Cache-Control": "no-store"})
        except _project_activity.Unreadable as e:   # a record it needs cannot be read: an error with the reason, never a smaller answer
            return PlainTextResponse(str(e), status_code=503, headers={"Cache-Control": "no-store"})
    from starlette.concurrency import run_in_threadpool
    if what == "item-facts" and _page_token(machine):      # one item, four fields, the first member's own or shared (service/client_reads.py)
        status, out = await run_in_threadpool(_client_reads._page_item_facts, request.query_params.getlist("ids"), _page_viewer(machine))
        if status != 200:
            return PlainTextResponse(str(out), status_code=status, headers={"Cache-Control": "no-store"})
        return JSONResponse(_vm_reads.clean(out), headers={"Cache-Control": "no-store"})
    # every one of these off the event loop: each reads files, several parse a large one, take a file lock or start a process (`agent-name` for another board), and on the loop one such read holds every other reply
    status, ctype, body = await run_in_threadpool(_client_read, what, dict(request.query_params))
    if _scope.board_held():      # a board-held token's answer is narrowed to named fields, with no address and no key (service/vm_reads.py)
        status, ctype, body = await run_in_threadpool(_vm_reads.answer, what, str(request.query_params.get("key") or ""), status, ctype, body)      # it builds the roster: off the loop too
    return PlainTextResponse(body, status_code=status, media_type=ctype, headers={"Cache-Control": "no-store"})


async def client_vm_github(request: Request):
    """`POST /client/vm-github-tokens`: the GitHub tokens for a VM, to its delivery key (service/vm_github.py). A client token alone: a pass is not taken, and nothing of the request but its Authorization header is read."""
    from starlette.concurrency import run_in_threadpool
    status, out = await run_in_threadpool(_vm_github.answer, _client_machine(request.headers.get("authorization", ""), request))
    return JSONResponse(out, status_code=status, headers={"Cache-Control": "no-store"})


_VERDICT_BODY_MAX = 4096


async def _vm_jobs_call(request: Request, most: int) -> tuple[dict[str, Any] | None, Response | None]:
    """A VM job route's caller and body -> (body, None), else (None, the refusal): 401 with no client token, 403 unless the token's machine and the address are [vm_jobs]'s, 413 and 400 for the body."""
    nocache = {"Cache-Control": "no-store"}
    machine = _client_machine(request.headers.get("authorization", ""), request)
    if not machine:
        return None, JSONResponse({"error": "a machine token is required"}, status_code=401, headers=nocache)
    if not _vmjobs.admits(machine, _peer(request)):
        print(f"vm-jobs: refused: {request.url.path.rsplit('/', 1)[-1]} by {machine}", file=sys.stderr, flush=True)
        return None, JSONResponse({"error": "not this board's job VM"}, status_code=403, headers=nocache)
    raw = b""
    async for chunk in request.stream():
        raw += chunk
        if len(raw) > most:
            return None, JSONResponse({"error": f"the body is at most {most} bytes"}, status_code=413, headers=nocache)
    try:
        body = json.loads(raw)
        if not isinstance(body, dict):
            raise ValueError
    except (ValueError, RecursionError):
        return None, JSONResponse({"error": "the body is a JSON object"}, status_code=400, headers=nocache)
    return body, None


async def client_jobs(request: Request):
    """`POST /client/jobs` {wait: 0..55} -> 200 {jobs: [{id, verb, args, expires}]}: held until a job waits or `wait` seconds pass; each job is handed out once (core/vm_jobs.py).
    Nothing here uses the thread pool: the callers that wait for these jobs may hold all of it."""
    body, refused = await _vm_jobs_call(request, _VERDICT_BODY_MAX)
    if refused:
        return refused
    wait = body.get("wait", 0)
    if not isinstance(wait, int) or isinstance(wait, bool) or not 0 <= wait <= _vmjobs.WAIT_MAX:
        return JSONResponse({"error": f"wait is a whole number of seconds, 0 to {_vmjobs.WAIT_MAX}"}, status_code=400, headers={"Cache-Control": "no-store"})
    deadline = time.monotonic() + wait
    jobs: list[dict[str, Any]] = []
    while not await request.is_disconnected():      # a job handed to a caller that has left would be lost
        jobs = _vmjobs.take()
        if jobs or time.monotonic() >= deadline or _stopping.stopping():
            break
        await _stopping.pause(0.25)
    return JSONResponse({"jobs": jobs}, headers={"Cache-Control": "no-store"})


async def client_job_result(request: Request):
    """`POST /client/job-result` {id, ok, result: {text, usage} | error} -> 200 {ok: true}; 410 for a job that is unknown, answered or past its time; error is timeout | failed | bad_args | unavailable."""
    body, refused = await _vm_jobs_call(request, _vmjobs.RESULT_BODY_MAX)
    if refused:
        return refused
    ok, result, error = body.get("ok"), body.get("result"), body.get("error")
    nocache = {"Cache-Control": "no-store"}
    reason = body.get("reason")
    if ok is True and isinstance(result, dict):
        payload: Any = result
    elif ok is False and isinstance(error, str) and error in _vmjobs.ERRORS:
        payload = error
    else:
        return JSONResponse({"error": "the body is {id, ok: true, result: {text, usage}} or {id, ok: false, error: " + " | ".join(_vmjobs.ERRORS) + "}"}, status_code=400, headers=nocache)
    if not _vmjobs.finish(body.get("id"), ok, payload, reason if isinstance(reason, str) else ""):
        return JSONResponse({"error": "no job of that id waits for an answer"}, status_code=410, headers=nocache)
    return JSONResponse({"ok": True}, headers=nocache)


async def _review_call(request: Request, fn: Any):
    """A verdict route: a client token alone (a pass, a session's key and a sign-in are nobody's here), and a small JSON body."""
    from starlette.concurrency import run_in_threadpool
    nocache = {"Cache-Control": "no-store"}
    raw = b""
    async for chunk in request.stream():
        raw += chunk
        if len(raw) > _VERDICT_BODY_MAX:
            return JSONResponse({"error": f"the body is at most {_VERDICT_BODY_MAX} bytes"}, status_code=413, headers=nocache)
    try:
        body = json.loads(raw)
    except (ValueError, RecursionError):
        body = None
    status, out = await run_in_threadpool(fn, _client_machine(request.headers.get("authorization", ""), request), body)
    return JSONResponse(out, status_code=status, headers=nocache)


async def client_review_verdict(request: Request):
    """`POST /client/review-verdict`: the reviewer records one verdict (service/review_verdicts.py)."""
    return await _review_call(request, _review.write)


async def client_review_verdicts(request: Request):
    """`POST /client/review-verdicts`: a delivery key reads the verdicts (service/review_verdicts.py)."""
    return await _review_call(request, _review.read)


async def client_release_state(request: Request):
    """`POST /client/release-state`: the deployer writes the release state record (service/release_state.py)."""
    return await _review_call(request, _release.write)


async def client_vm_release_state(request: Request):
    """`POST /client/vm-release-state`: a delivery key reads the release state (service/release_state.py). As `client_vm_release_autonomy`: nothing but the Authorization header is read."""
    from starlette.concurrency import run_in_threadpool
    status, out = await run_in_threadpool(_release.answer, _client_machine(request.headers.get("authorization", ""), request))
    return JSONResponse(out, status_code=status, headers={"Cache-Control": "no-store"})


async def client_vm_release_autonomy(request: Request):
    """`POST /client/vm-release-autonomy`: whether `release` is `auto`, to a VM's delivery key (service/vm_github.py). As `client_vm_github`: a client token alone, and nothing but its Authorization header is read."""
    from starlette.concurrency import run_in_threadpool
    status, out = await run_in_threadpool(_vm_github.release_autonomy, _client_machine(request.headers.get("authorization", ""), request))
    return JSONResponse(out, status_code=status, headers={"Cache-Control": "no-store"})


# The caller's own key: enroll it (no token, a rate limit for each source address, at most 5 keys waiting and 3 from one address) and trade a claim signed with it for a pass. What each takes and answers is service/caller_pass.py's text and docs/client-contract.md's.
_KEYS_BODY_MAX = 8192


def _peer(request: Request) -> str:
    """The address the connection comes from, as the server itself reads it: uvicorn's `client`, which is the peer, or the client named in X-Forwarded-For when the peer is the loopback proxy in front of the
    server (uvicorn trusts that header from 127.0.0.1 only). A header the caller sends itself is never read here."""
    c = request.client
    return str(c.host) if c and c.host else ""


async def _keys_call(request: Request, fn: Any):
    from starlette.concurrency import run_in_threadpool
    nocache = {"Cache-Control": "no-store"}
    try:
        declared = int(request.headers.get("content-length") or 0)
    except ValueError:
        declared = 0
    if declared > _KEYS_BODY_MAX:
        return JSONResponse({"error": f"the body is at most {_KEYS_BODY_MAX} bytes"}, status_code=413, headers=nocache)
    raw = b""
    async for chunk in request.stream():
        raw += chunk
        if len(raw) > _KEYS_BODY_MAX:
            return JSONResponse({"error": f"the body is at most {_KEYS_BODY_MAX} bytes"}, status_code=413, headers=nocache)
    try:
        body = json.loads(raw)
        if not isinstance(body, dict):
            raise ValueError
    except (ValueError, RecursionError):        # RecursionError: a body of arrays or objects nested deeper than the parser goes (8 KB of `[` is enough)
        return JSONResponse({"error": "the body is a JSON object"}, status_code=400, headers=nocache)
    status, out = await run_in_threadpool(fn, body, _peer(request))
    return JSONResponse(out, status_code=status, headers={**nocache, **({"Retry-After": str(out["retry_after"])} if status == 429 and "retry_after" in out else {})})


async def keys_enroll(request: Request):
    """`POST /keys/enroll` {public_key, label, sender}, no token: keep an Ed25519 public key as pending. See caller_pass.enroll."""
    return await _keys_call(request, _caller_pass.enroll)


async def keys_pass(request: Request):
    """`POST /keys/pass` {claim}, no token: trade a claim signed with an approved key for a pass. See caller_pass.claim_pass. At the board's own name (BoardAddress has asked for the page token there) the pass
    opens `POST /client/answer` and `POST /client/said-vouch` there, nothing else."""
    return await _keys_call(request, functools.partial(_caller_pass.claim_pass, by_name=_scope.BY_NAME.get()))


def register(mcp, *, client_get, recycle_wanted_tokens) -> None:
    """Add the routes to the server's `mcp`, in the order they were declared in server.py. Called once."""
    global _client_get, _recycle_wanted_tokens
    _client_get, _recycle_wanted_tokens = client_get, recycle_wanted_tokens
    mcp.custom_route("/client/vm-github-tokens", methods=["POST"])(client_vm_github)     # before the {what} route, which would take it
    mcp.custom_route("/client/vm-release-autonomy", methods=["POST"])(client_vm_release_autonomy)
    mcp.custom_route("/client/release-state", methods=["POST"])(client_release_state)
    mcp.custom_route("/client/vm-release-state", methods=["POST"])(client_vm_release_state)
    mcp.custom_route("/client/review-verdict", methods=["POST"])(client_review_verdict)
    mcp.custom_route("/client/review-verdicts", methods=["POST"])(client_review_verdicts)
    mcp.custom_route("/client/jobs", methods=["POST"])(client_jobs)
    mcp.custom_route("/client/job-result", methods=["POST"])(client_job_result)
    _review_allow.register(mcp)
    mcp.custom_route("/client/{what}", methods=["POST"])(client_write)
    mcp.custom_route("/client/for-you/seen", methods=["POST"])(client_foryou_seen)
    mcp.custom_route("/client/items/{key}", methods=["GET"])(client_item)
    mcp.custom_route("/client/canvases/{n}", methods=["GET"])(client_canvas)
    mcp.custom_route("/client/{what}", methods=["GET"])(client_api)
    mcp.custom_route("/keys/enroll", methods=["POST"])(keys_enroll)
    mcp.custom_route("/keys/pass", methods=["POST"])(keys_pass)
