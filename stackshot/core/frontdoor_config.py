"""frontdoor_config.py: the `[frontdoor]` table, read and judged in one place.

See docs/core-modules.md, "frontdoor_config.py": what `parse` returns and which problems block a start.
"""
from __future__ import annotations

import dataclasses
import os
import re
from dataclasses import dataclass
from typing import Any, Callable
from urllib.parse import urlsplit

from stackshot.core import board_names as _board_names
from stackshot.core import config as _cfg
from stackshot.core import local_socket as _local
from stackshot.core import text as _textlib

DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 8020
DEFAULT_HEALTH_CACHE_SECONDS = 5.0
DEFAULT_BACKEND_TIMEOUT_SECONDS = 10.0
DEFAULT_PREFACE = ("FRONT DOOR: one connection to the boards and the brain you are a member of, with this connector's own credential. "
                   "Tools that are not in your tool list are not available to this connection.")
KINDS = ("board", "brain")
NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*")        # a backend's name: it is also the value of a call's `board` argument
HEADER = re.compile(r"[A-Za-z0-9][A-Za-z0-9-]*")        # an HTTP header name, as the proxy writes it
# The caller's own credentials and the hop-by-hop headers: the identity header can be none of them, or the front door would take a credential for a name.
NOT_AN_IDENTITY = frozenset({"authorization", "proxy-authorization", "cookie", "x-api-key", "host", "content-type", "content-length", "connection",
                             "transfer-encoding", "upgrade", "te", "keep-alive", "expect", "accept", "mcp-session-id"})
_LOOPBACK = ("127.0.0.1", "::1", "localhost")


# What a member who is no admin is not offered unless `[frontdoor] member_withheld_tools` says otherwise: the tools that overwrite or delete with no history, can plant standing
# instructions or approvals, or change settings others share.
MEMBER_WITHHELD = frozenset((
    "delete_page", "forget", "forget_fact", "learned_undo", "remove_link", "put_raw_data", "takes_update", "takes_resolve",
    "put_skill", "delete_skill", "set_skill_policy", "correct", "memory_write", "memory_propose", "confirm_memory", "propose_decide", "action_propose",
    "join_brain", "leave_brain", "sync_brain_skills", "household_add", "household_mark", "accept_wakeshift_terms", "onboarding_off", "set_memory_writeback",
    "log_ingest", "bump_versions",
))


@dataclass(frozen=True)
class Backend:
    name: str
    kind: str                     # "board" or "brain"
    url: str                      # the backend's MCP endpoint
    health_url: str               # the open route a health check reads (default: /healthz on the backend's own host)
    token_file: str = ""          # a static bearer, or ...
    client_id_file: str = ""      # ... OAuth client credentials (the three below), never both
    client_secret_file: str = ""
    scopes: str = ""              # the OAuth scopes, space separated ("" asks for none)
    board: str = ""               # a brain's: the board it belongs to (the value of a brain tool's `board` argument); "" = the brain's own name
    address: str = ""             # a board's: its name where that is not its id (core/board_addresses.py): the first board `main` has the owner's name. "" = its id. The one name of the board: its web address, its label, the `board` argument
    skills_owner: str = ""        # a brain's: the member who owns the shared skills area (the pages under `team-skills/`); "" = none named
    skills_editors: tuple[str, ...] = ()      # a brain's: the members who may change the skills area besides its owner
    skills: bool = False          # a brain's: the shared skills area is on (either key is set): only the owner and the editors write under `team-skills/`, a proposal goes under `skill-proposals/`
    personal: bool = False        # a brain's: one person's own brain: only its one member reaches it (frontdoor/provider.py `brain_for`); the members file lists exactly one member for it, else the front door does not start

    @property
    def oauth(self) -> bool:
        return bool(self.client_id_file)

    @property
    def label(self) -> str:
        """What a call's `board` argument says to reach this brain: the board it belongs to, else its own name."""
        return self.board or self.name


@dataclass(frozen=True)
class MemberRule:
    """What `[frontdoor.members."<member>"]` holds one member to."""
    withheld: frozenset[str] = frozenset()      # tool names the member is not offered, on any connection
    only: frozenset[str] | None = None          # the backends a connection reaches unless its app is in `full_apps`; None = no such hold
    full_apps: frozenset[str] = frozenset()     # hosts of the sign-in callback addresses whose connections reach every backend of the member


@dataclass(frozen=True)
class Settings:
    present: bool                 # the config has a [frontdoor] table
    host: str = DEFAULT_HOST
    port: int = DEFAULT_PORT
    identity_header: str = ""     # lower-case; "" = none named (the front door does not start)
    identity_secret_file: str = ""
    members_file: str = ""
    health_cache_seconds: float = DEFAULT_HEALTH_CACHE_SECONDS
    backend_timeout_seconds: float = DEFAULT_BACKEND_TIMEOUT_SECONDS      # how long one call to a backend waits for it (its handshake, its tool list, its instructions)
    preface: str = DEFAULT_PREFACE
    backends: tuple[Backend, ...] = ()
    socket: str = ""              # the Unix socket the front door listens on in place of its port, "" = TCP
    members: dict[str, MemberRule] = dataclasses.field(default_factory=dict)      # {member: what the member is held to}
    member_faults: tuple[str, ...] = ()      # why `[frontdoor.members]` cannot be applied as written: the front door does not start with any
    member_withheld: frozenset[str] = MEMBER_WITHHELD      # not offered to any member who is no admin, on top of their own table

    def boards(self) -> tuple[Backend, ...]:
        return tuple(b for b in self.backends if b.kind == "board")

    def brain(self) -> Backend | None:
        return next((b for b in self.backends if b.kind == "brain"), None)

    def brains(self) -> tuple[Backend, ...]:
        return tuple(b for b in self.backends if b.kind == "brain")


def is_own_board(url: str, cfg: dict[str, Any] | None = None) -> bool:
    """Whether `url` is the board of this config: on the loopback address, on the port `[server] port` names."""
    try:
        port = int(_cfg.get("server", "port", cfg=cfg))
        u = urlsplit(url)
        return (u.hostname or "").lower() in _LOOPBACK and (u.port or (443 if u.scheme == "https" else 80)) == port
    except (TypeError, ValueError):
        return False


def own_boards(settings: Settings, cfg: dict[str, Any] | None = None) -> list[Backend]:
    """The board backends that are this machine's own board (`is_own_board`), in the config's order."""
    return [b for b in settings.boards() if is_own_board(b.url, cfg)]


def agent_backends(settings: Settings, board: str, name_of: Callable[[str], str]) -> tuple[list[Backend], list[Backend]]:
    """(the board backends, the personal brain backends) of the one board an agent key is for, in the config's order. `board` is the board's name as the key holds it and `name_of` gives a board backend's
    one name. A brain counts only when it is `personal` and says `board = "<that board>"`: a shared brain, another board's, and one that names no board are none of an agent's. The front door serves such a brain
    to a key marked with the brain's one member (frontdoor/provider.py), and `tools/agent_keys.py issue --member` asks this before it marks a key."""
    want = board.casefold()
    boards = [b for b in settings.backends if b.kind == "board" and want in {b.name.casefold(), name_of(b.name).casefold()}]
    names = {n.casefold() for b in boards for n in (b.name, name_of(b.name))}
    return boards, [b for b in settings.backends if b.kind == "brain" and b.personal and b.board.casefold() in names]


def _table(cfg: dict[str, Any] | None) -> Any:
    return _cfg.get("frontdoor", cfg=cfg)


def _http_url(v: Any) -> bool:
    if not isinstance(v, str) or not v.strip():
        return False
    try:
        u = urlsplit(v.strip())
        return u.scheme in ("http", "https") and bool(u.hostname) and not u.username and not u.password and u.port != 0
    except ValueError:
        return False


def _default_health(url: str) -> str:
    u = urlsplit(url)
    return f"{u.scheme}://{u.netloc}/healthz"


def _file_problems(label: str, path: str) -> list[str]:
    """The line for a secret file the mode of which lets group or others read it (the same check and words as a brain's secret_file)."""
    bad = _cfg.secret_file_mode_problem(os.path.expanduser(path))
    return [f"{label} {os.path.expanduser(path)} {bad}"] if bad else []


def _scopes(v: Any) -> tuple[str, bool]:
    """(the scopes as one space-separated string, whether the value was usable): a string, or a list of strings; anything else asks for none."""
    if v is None:
        return "", True
    if isinstance(v, str):
        return " ".join(v.split()), True
    if isinstance(v, list) and all(isinstance(x, str) and x.strip() and not any(c.isspace() for c in x) for x in v):
        return " ".join(x.strip() for x in v), True
    return "", False


def _backend(i: int, raw: Any, seen: set[str]) -> tuple[Backend | None, list[str]]:
    """One `[[frontdoor.backends]]` entry: the Backend, or None with the reason it is left out."""
    if not isinstance(raw, dict):
        return None, [f"[[frontdoor.backends]] entry {i} is not a table, so it is left out: write each backend as a [[frontdoor.backends]] table"]
    name = _textlib.text_or_empty(raw.get("name"))
    label = f"[[frontdoor.backends]] {name!r}" if name else f"[[frontdoor.backends]] entry {i}"
    if not NAME.fullmatch(name):
        return None, [f"{label} has no usable name (letters, digits, '.', '_' and '-', starting with a letter or digit), so it is left out: it is the value of a call's board argument"]
    if name in seen:
        return None, [f"{label} repeats the name of an earlier entry, so it is left out: give each backend its own name"]
    kind = raw.get("kind", "board")
    if kind not in KINDS:
        return None, [f"{label} kind = {str(kind)[:40]!r} is neither \"board\" nor \"brain\", so it is left out"]
    url = raw.get("url")
    if not _http_url(url):
        return None, [f"{label} url is not an http(s) URL with a host (no user name or password in it), so it is left out: write url = \"http://127.0.0.1:8010/mcp\""]
    out: list[str] = []
    belongs = ""
    if kind == "brain" and raw.get("board") is not None:
        belongs = _textlib.text_or_empty(raw.get("board"))
        if not NAME.fullmatch(belongs):
            return None, [f"{label} board = {str(raw.get('board'))[:40]!r} is not a usable board name (letters, digits, '.', '_' and '-', starting with a letter or digit), so it is left out: "
                          f"it is the value of a brain tool's board argument"]
    if kind == "brain" and raw.get("socket") is not None:
        out.append(f"{label} socket is for a board only, so it is ignored: a brain is reached on the port of its url")
    health = raw.get("health_url")
    if health is not None and not _http_url(health):
        out.append(f"{label} health_url is not an http(s) URL with a host, so {_default_health(url.strip())} is used")
        health = None
    token, oauth = raw.get("token_file"), raw.get("oauth")
    if token is not None and oauth is not None:
        return None, out + [f"{label} has both token_file and oauth, so it is left out: a backend gets one credential"]
    cid = csec = scopes = ""
    if token is not None:
        if not _textlib.text_or_empty(token):
            return None, out + [f"{label} token_file is not a path, so it is left out: write token_file = \"<path of the file holding the bearer token>\""]
        token = _textlib.text_or_empty(token)
        out += _file_problems(f"{label} token_file", token)
    elif oauth is not None:
        if not isinstance(oauth, dict) or not _textlib.text_or_empty(oauth.get("client_id_file")) or not _textlib.text_or_empty(oauth.get("client_secret_file")):
            return None, out + [f"{label} oauth needs client_id_file and client_secret_file (paths), so it is left out: "
                                f"write oauth = {{ client_id_file = \"...\", client_secret_file = \"...\", scopes = [\"read\", \"write\"] }}"]
        cid, csec = _textlib.text_or_empty(oauth["client_id_file"]), _textlib.text_or_empty(oauth["client_secret_file"])
        scopes, ok = _scopes(oauth.get("scopes"))
        if not ok:
            out.append(f"{label} oauth scopes is not a string or a list of words, so no scope is asked for")
        out += _file_problems(f"{label} oauth client_id_file", cid) + _file_problems(f"{label} oauth client_secret_file", csec)
        token = ""
    else:
        return None, out + [f"{label} has no token_file and no oauth, so it is left out: the front door calls a backend with its own credential"]
    if raw.get("title") is not None:
        out.append(f"{label} title is no longer used, so it is ignored: a board is shown under its one name, the one in its web address; remove the line")
    address = ""
    if raw.get("address") is not None:
        a = _textlib.text_or_empty(raw.get("address"))
        if kind != "board":
            out.append(f"{label} address is for a board, not a brain, so it is ignored")
        elif (why := _board_names.valid(a)):
            out.append(f"{label} address: {why}, so the name is used as the address")
        else:
            address = a
    owner, editors, skills = "", (), False
    if raw.get("skills_owner") is not None or raw.get("skills_editors") is not None:
        if kind != "brain":
            out.append(f"{label} skills_owner and skills_editors are for a brain, not a board, so they are ignored")
        else:
            skills = True
            if raw.get("skills_owner") is not None:
                owner = _textlib.text_or_empty(raw.get("skills_owner"))
                if not owner:
                    out.append(f"{label} skills_owner is not a member name, so the skills area has no one who owns it: write skills_owner = \"<the member's identity>\"")
            ed = raw.get("skills_editors")
            if ed is not None:
                if isinstance(ed, list) and all(isinstance(x, str) and x.strip() for x in ed):
                    editors = tuple(dict.fromkeys(x.strip() for x in ed))
                else:
                    out.append(f"{label} skills_editors is not a list of member names, so the skills area has no editors: write skills_editors = [\"<identity>\", ...]")
    personal = False
    if raw.get("personal") is not None:
        if kind != "brain":
            out.append(f"{label} personal is for a brain, not a board, so it is ignored")
        elif raw.get("personal") is True:
            personal = True
        elif raw.get("personal") is not False:
            return None, out + [f"{label} personal = {str(raw.get('personal'))[:40]!r} is not true or false, so it is left out: a brain that may be meant as one person's own is never served as a shared one"]
    return Backend(name, kind, url.strip(), _textlib.text_or_empty(health) or _default_health(url.strip()), token or "", cid, csec, scopes, belongs, address, owner, editors, skills, personal), out


_TOOL = re.compile(r"[a-z][a-z0-9_]*")
_APP_HOST = re.compile(r"[a-z0-9.:-]{1,253}")
MEMBER_KEYS = ("withheld_tools", "only_backends", "full_access_apps")


def _members(raw: Any, backends: list[Backend]) -> tuple[dict[str, MemberRule], list[str]]:
    """(`[frontdoor.members]`, its faults). Any fault stops the front door: a hold that is read wrong must not serve the member without it."""
    if raw is None:
        return {}, []
    if not isinstance(raw, dict):
        return {}, ["[frontdoor] members is not a table: write [frontdoor.members.\"<member>\"]"]
    out: dict[str, MemberRule] = {}
    faults: list[str] = []
    names = {b.name for b in backends}
    for member, t in raw.items():
        label = f"[frontdoor.members.{member!r}]"
        if not isinstance(t, dict):
            faults.append(f"{label} is not a table")
            continue
        before = len(faults)
        if unknown := sorted(set(t) - set(MEMBER_KEYS)):
            faults.append(f"{label} has keys it does not know ({', '.join(unknown)}): the keys are {', '.join(MEMBER_KEYS)}")
        lists: dict[str, frozenset[str]] = {}
        for key, ok, what in (("withheld_tools", _TOOL.fullmatch, "tool names"), ("only_backends", names.__contains__, "names of configured backends"),
                              ("full_access_apps", _APP_HOST.fullmatch, "lower-case host names")):
            if key not in t:
                continue
            v = t[key]
            if isinstance(v, list) and all(isinstance(x, str) and ok(x) for x in v) and (v or key != "only_backends"):
                lists[key] = frozenset(v)
            else:
                faults.append(f"{label} {key} is not a list of {what}")
        if "full_access_apps" in t and "only_backends" not in t:
            faults.append(f"{label} has full_access_apps and no only_backends, so it holds nothing: name the backends the other apps reach")
        if len(faults) == before:
            out[member] = MemberRule(lists.get("withheld_tools", frozenset()), lists.get("only_backends"), lists.get("full_access_apps", frozenset()))
    return out, faults


def parse(cfg: dict[str, Any] | None = None) -> tuple[Settings, list[str]]:
    """(the settings, the problems) of the config `cfg` (the running one when None). Never raises. No `[frontdoor]` table: (Settings(present=False), [])."""
    t = _table(cfg)
    if t is None:
        return Settings(present=False), []
    if not isinstance(t, dict):
        return Settings(present=True), ["[frontdoor] is not a table, so the front door has no settings and does not start: write [frontdoor] and one [[frontdoor.backends]] per board or brain"]
    out: list[str] = []
    host = t.get("listen_host", DEFAULT_HOST)
    if not _textlib.text_or_empty(host):
        out.append(f"[frontdoor] listen_host = {str(host)[:60]!r} is not a host name or address, so {DEFAULT_HOST} is used")
        host = DEFAULT_HOST
    host = _textlib.text_or_empty(host)
    raw_socket = t.get("socket", "")
    if not isinstance(raw_socket, str):
        out.append(f"[frontdoor] socket = {str(raw_socket)[:60]!r} is not a path, so the front door listens on its port")
    if host not in _LOOPBACK and not _local.path_of(raw_socket):
        out.append(f"[frontdoor] listen_host = {host!r} is not the loopback address: a connection that did not come through the reverse proxy could send the identity header itself "
                   f"and be taken for any member; listen on {DEFAULT_HOST} and let the proxy connect to it")
    port = t.get("listen_port", DEFAULT_PORT)
    if isinstance(port, bool) or not isinstance(port, int) or not 1 <= port <= 65535:
        out.append(f"[frontdoor] listen_port = {str(port)[:60]!r} is not a whole number from 1 to 65535, so {DEFAULT_PORT} is used")
        port = DEFAULT_PORT
    ih = t.get("identity_header")
    ident_header = ""
    if ih is None:
        out.append("[frontdoor] has no identity_header, so the front door cannot tell who calls and does not start: "
                   "set identity_header = \"<the header the reverse proxy sets from its sign-in check>\"")
    elif not isinstance(ih, str) or not HEADER.fullmatch(ih.strip()) or ih.strip().lower() in NOT_AN_IDENTITY:
        out.append(f"[frontdoor] identity_header = {str(ih)[:60]!r} is not a header name the proxy can set for the caller's identity (letters, digits and '-'; "
                   f"never Authorization, Cookie, X-Api-Key or a transport header), so the front door does not start")
    else:
        ident_header = ih.strip().lower()
    isf = t.get("identity_secret_file")
    secret_file = ""
    if isf is None:
        out.append("[frontdoor] has no identity_secret_file, so the backends are sent no signed identity: set identity_secret_file = \"<path of the file holding the signing secret>\"")
    elif not _textlib.text_or_empty(isf):
        out.append("[frontdoor] identity_secret_file is not a path, so the backends are sent no signed identity: set identity_secret_file = \"<path of the file holding the signing secret>\"")
    else:
        secret_file = _textlib.text_or_empty(isf)
        out += _file_problems("[frontdoor] identity_secret_file", secret_file)
    mf = t.get("members_file")
    members_file = ""
    if not _textlib.text_or_empty(mf):
        out.append("[frontdoor] has no members_file (a path), so nobody is a member of anything and the front door does not start: "
                   "set members_file = \"<a JSON file of member -> [boards]>\"")
    else:
        members_file = _textlib.text_or_empty(mf)
    hc = t.get("health_cache_seconds", DEFAULT_HEALTH_CACHE_SECONDS)
    if isinstance(hc, bool) or not isinstance(hc, (int, float)) or not 0 <= hc <= 3600 or hc != hc:
        out.append(f"[frontdoor] health_cache_seconds = {str(hc)[:60]!r} is not a number from 0 to 3600, so {DEFAULT_HEALTH_CACHE_SECONDS:g} is used")
        hc = DEFAULT_HEALTH_CACHE_SECONDS
    bt = t.get("backend_timeout_seconds", DEFAULT_BACKEND_TIMEOUT_SECONDS)
    if isinstance(bt, bool) or not isinstance(bt, (int, float)) or not 0 < bt <= 300:
        out.append(f"[frontdoor] backend_timeout_seconds = {str(bt)[:60]!r} is not a number above 0 and up to 300, so {DEFAULT_BACKEND_TIMEOUT_SECONDS:g} is used")
        bt = DEFAULT_BACKEND_TIMEOUT_SECONDS
    pre = t.get("preface", DEFAULT_PREFACE)
    if not isinstance(pre, str) or not pre.strip():
        out.append("[frontdoor] preface is not text, so the built-in preface is used")
        pre = DEFAULT_PREFACE
    raw = t.get("backends")
    backends: list[Backend] = []
    if raw is None or raw == []:
        out.append("[frontdoor] lists no backends, so the front door has nothing to serve and does not start: add a [[frontdoor.backends]] table for each board or brain")
    elif not isinstance(raw, list):
        out.append("[frontdoor] backends is not a list of [[frontdoor.backends]] tables, so the front door has nothing to serve and does not start")
    else:
        seen: set[str] = set()
        for i, b in enumerate(raw, 1):
            be, why = _backend(i, b, seen)
            out += why
            if be is None:
                continue
            if be.kind == "brain" and any(x.kind == "brain" and x.label == be.label for x in backends):
                out.append(f"[[frontdoor.backends]] {be.name!r} is a brain of the board {be.label!r}, which an earlier brain already serves, so it is left out: "
                           f"a brain tool's board argument reaches one brain, so give each brain its own board = \"<board name>\"")
                continue
            if be.address:
                held = next((x for x in backends if x.name.lower() == be.address.lower() or x.address.lower() == be.address.lower()), None)
                later = next((r.get("name") for r in raw[i:] if isinstance(r, dict) and isinstance(r.get("name"), str) and r["name"].strip().lower() == be.address.lower()), None)
                if held is not None or (later is not None and later != be.name):
                    who = held.name if held is not None else later
                    out.append(f"[[frontdoor.backends]] {be.name!r} address = {be.address!r} is already the name or address of {who!r}, so the address is not used and {be.name!r} is its address: "
                               f"give each board its own address")
                    be = dataclasses.replace(be, address="")
            seen.add(be.name)
            backends.append(be)
        if raw and not backends:
            out.append("[frontdoor] has no usable backend, so the front door does not start")
    rules, faults = _members(t.get("members"), backends)
    held = t.get("member_withheld_tools")
    if held is None:
        held = MEMBER_WITHHELD
    elif not isinstance(held, list) or not all(isinstance(x, str) and _TOOL.fullmatch(x) for x in held):
        faults.append("[frontdoor] member_withheld_tools is not a list of tool names")
        held = MEMBER_WITHHELD
    return Settings(True, host, port, ident_header, secret_file, members_file, float(hc), float(bt), pre.strip(), tuple(backends), _local.path_of(raw_socket), rules, tuple(faults), frozenset(held)), out + faults


def blocking(settings: Settings) -> list[str]:
    """Why the front door will not start with these settings ([] when it can): what it cannot serve without."""
    if not settings.present:
        return ["the config has no [frontdoor] table"]
    out = []
    if not settings.identity_header:
        out.append("no usable identity_header")
    if not settings.members_file:
        out.append("no members_file")
    if not settings.backends:
        out.append("no usable backend")
    return out + list(settings.member_faults)


def notes(cfg: dict[str, Any] | None = None) -> list[str]:
    """The `[frontdoor]` lines of the config notes: [] when the config has no such table, else what `parse` found wrong."""
    return parse(cfg)[1]
