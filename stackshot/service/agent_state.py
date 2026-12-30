"""agent_state.py: `POST /client/agent-state`, the fleet's session manager telling the server which registered agents are busy and which are idle.

The hourly audit and the busy-hold guard need to know whether an agent is at work: a pane in a turn, or a subagent running. Most agents run on another machine than the server, so the server cannot read
that from a registry or a transcript of its own box. Each machine that runs panes knows it, and tells: about every five minutes it pushes its agents in one body, which REPLACES that machine's previous snapshot.

    {"schema": 1, "written": <epoch s>,
     "agents": {"<registered agent name>": {"state": "busy" | "idle" | "unknown", "since": <epoch s>, "why": "<one line>", "pane": "turn" | "idle" | "shell" | "sleeping", "read": true | false,
                                            "subagents": [{"id", "description", "brief" (its first 2048 characters), "at": <epoch s>, "quiet"?: true, "unreadable"?: true}]}}}

The sender decides the state (busy: the pane is in a turn or any subagent is running; idle: the pane is idle, showing a shell or sleeping and no subagent runs; unknown: it could not tell, `read` false); the server
stores what it was told and reads nothing of the agents' box. Answers 200 `{"ok": true, "agents": N}`, 400 with one line for a wrong schema, a body that is no object, a malformed agent entry or a body over `MAX_BYTES`
(the previous snapshot stays), 503 on a read-only standby copy or when the file cannot be written. The authorization is the machine token of every `/client` write, checked by the route before this module is called.

ONE snapshot for each sending machine. The sender is the machine of the caller's token, never a field of the body (`validate` keeps none). A push replaces that machine's snapshot and no other's; an agent's
state is read from the snapshot of the machine it runs on (audit/agent_state.py). A push whose `written` is OLDER than the same machine's stored snapshot's is ignored (200 `{"ok": true, "ignored": "older"}`, the newer one kept: a slow or retried push cannot put that machine back in
time); an equal `written` is accepted. A stored `written` more than `AHEAD_S` ahead of the server's clock makes no push "older"; one 0 to `AHEAD_S` ahead does, until the true time reaches it (at most about `AHEAD_S` after the fast sender stops). A `written` of zero or less is refused with 400. A number that is
not finite or is past `NUMBER_MAX` (a huge integer too) and a string holding a lone surrogate are refused with 400, as any malformed body. A machine not heard from for `FORGET_S` is dropped by the next push of another.

The snapshots are ONE file, `<paths.state>/agent-state.json` (mode 0600: it holds the first part of each subagent's brief), written whole to a temporary file and renamed over the old one, so a reader sees the old snapshot or
the new one, never half of one. A temporary file a crashed write left behind (`.agent-state.json.<pid>.<thread>.tmp`, older than an hour) is removed by the next write; nothing else in the folder is touched. It lives in the state
folder beside the other server-written files, outside the store and the fleet folders whose file times the board's views and republish stand on, so a push every few minutes republishes nothing. The file carries what
was pushed (clipped and normalised), `received` (the server's own clock at the push) and `machine`: at the top the last accepted push, and under `others`, when there are more senders, each other machine's by its name (`by_machine`). Reading it, and deciding what a missing, stale or unreadable snapshot means, is audit/agent_state.py. `load_shared` reads the file `[agent_state] shared_path` names (another board's on the same box; empty = off) for the audit's reader when this board has none of its own; `post` never reads or writes it.

A BOARD-HELD TOKEN (a VM's: member_scope `_board_only`) may post too. The route passes `own`, the session names this server's records give that machine (`member_scope.state_names`, never a field of the body): only those
agents' entries are kept, one each under the recorded spelling, the rest are counted in one stderr line and in the answer's `dropped`, and the snapshot is stored marked `held`, so it speaks for no agent but one placed on
that machine and counts for nothing when the feed as a whole is judged (audit/agent_state.py). A held push never drops the snapshot of a sender that is not held. A held token with no such session is refused (403).
NONE OF A HELD PUSH'S TEXT is kept for another reader (`_held_agent`): `why` only when it is exactly `NO_PANE`, `pane` only as one of `HELD_PANES`, and of a subagent no id, and of its words only the item
and pull request references they name, which tie it to an item and are printed nowhere.

EVERY PUSH that is not stored leaves one stderr line with the reason (`refused`): a 400, a body over the cap, a 503, an older one.

A BOARD WITH ITS OWN MACHINE (`[agents_box.boards.<board_name>]`) can name that machine's token with `client = "<machine name>"` in its entry. On that board only that token's push is stored, a member's token
included; a push of any other token is answered 200 `{"ok": true, "ignored": ...}` and not stored (the instance owner's push to every board it keeps does not replace the board machine's snapshot), a member's
other token keeps its 403, and `[agent_state] shared_path` is not read. Each stored and each refused push leaves a line on stderr, with the machine name and never the token. With no `client` nothing differs.

A service module: it imports core and the standard library only. The route that calls it (`_client_post`) is the surface's."""
from __future__ import annotations

import json
import os
import re
import sys
import threading
import time
from pathlib import Path
from typing import Any

from stackshot.core import agentbox as _ab
from stackshot.core import config as _cfg
from stackshot.core import readonly as _ro
from stackshot.core import nums as _nums

VERB = "agent-state"        # the /client/<verb> the sender calls
FILE = "agent-state.json"   # in <paths.state>
SCHEMA = 1
MAX_BYTES = 1_000_000       # a body over this is refused before it is parsed
STATES = ("busy", "idle", "unknown")
NAME_MAX, WHY_MAX, PANE_MAX, DESC_MAX, ID_MAX = 200, 300, 20, 300, 120
BRIEF_MAX = 2048            # characters of a subagent's brief that are kept
SUBAGENTS_MAX = 200         # subagents kept per agent
NUMBER_MAX = 1e12           # a time is epoch seconds: a number past this, or not finite, is no time (as service/caller_pass.py NUMBER_MAX); converting a huge integer raises OverflowError
AHEAD_S = 300.0             # a stored snapshot dated further than this ahead of the server's clock does not make an older push "older" (the reader's own skew allowance, audit/agent_state.py SKEW_S)
STALE_TMP_S = 3600.0        # a leftover temporary file older than this is removed by the next write
FORGET_S = 86400.0          # a machine's snapshot older than this is dropped by the next push of another: a retired sender does not stay one for ever
_TMP = re.compile(r"^\.agent-state\.json\.\d+\.\d+\.tmp$")      # the name `_write` gives its temporary file, and no other
NO_PANE = "no live pane of this session on this box"      # the sender's own `why` for a session it lists with no pane (salamander lib/agentstate.py): the pane runs a shell and claude is gone
HELD_PANES = ("turn", "idle", "shell", "sleeping", "")    # the pane words a held push may say
_REF = re.compile(r"https://github\.com/[\w.-]+/[\w.-]+/pull/\d+|(?<![\w./-])[\w.-]+/[\w.-]+#\d+|\bPRs?\s+#?\d+\b|(?<![\w#-])[a-z][\w-]*#\d+|(?<![\w/&#-])#\d+\b|(?<![\w#-])[a-z]\d+\b", re.I)      # a pull request or an item, as audit/subagent_tie.py reads them
_LOCK = threading.Lock()    # reading the stored `written` and replacing the file are one step


def path() -> Path:
    return _cfg.state(FILE)


def board_client() -> str:
    """[agents_box.boards.<board_name>] client: the token name of this board's own machine; "" for none, and on a board with no entry."""
    return str(_cfg.get("agents_box", "client") or "").strip() if _ab.own_board() else ""


def _log(what: str, machine: str) -> None:
    print(f"agent-state: board {_ab.own_board()}: {what} {machine!r}", file=sys.stderr, flush=True)


def refused(machine: str, status: int, why: str) -> None:
    """The stderr line of a push that is not stored: the status answered and why. `why` is the server's own words; a name of the body in it is quoted by `validate`."""
    _log(f"answered {status} ({why[:300]}), nothing stored, to a push of", machine)


def admits_held(machine: str) -> bool:
    """May a member's token `machine`, otherwise held from this write, post here? Only the one this board's own entry names. The refusal of another on such a board is logged."""
    client = board_client()
    if client and machine != client:
        _log("refused a push of", machine)
    return bool(client) and machine == client


def too_large(length: Any) -> str:
    """The refusal (one line) for a body of `length` bytes (an int, or a Content-Length header's text), "" when it is within `MAX_BYTES` or cannot be read as a length."""
    try:
        n = int(length)
    except (TypeError, ValueError):
        return ""
    return f"the body is {n} bytes, over the {MAX_BYTES}-byte limit" if n > MAX_BYTES else ""


def _encodable(v: str) -> bool:
    """Can the string be written as UTF-8? A lone surrogate ("\\ud800" in JSON) parses but cannot be written: the body holding one is refused, never stored."""
    try:
        v.encode("utf-8")
    except UnicodeEncodeError:
        return False
    return True


def _text(v: Any, cap: int) -> str | None:
    """The string clipped to `cap` characters, None when it is no string or holds a lone surrogate (no text a file can keep)."""
    return v[:cap] if isinstance(v, str) and _encodable(v[:cap]) else None


def _subagent(name: str, i: int, s: Any) -> tuple[dict[str, Any] | None, str]:
    """(one subagent entry normalised, "") or (None, why it is refused)."""
    where = f"agent {name!r} subagent {i}"
    if not isinstance(s, dict):
        return None, f"{where} is no object"
    out: dict[str, Any] = {}
    for key, cap in (("id", ID_MAX), ("description", DESC_MAX), ("brief", BRIEF_MAX)):
        v = s.get(key, "")
        t = _text(v, cap)
        if t is None:
            return None, f"{where}: {key} is no text (a string with no lone surrogate)"
        out[key] = t
    at = _nums.finite_or_none(s.get("at", 0), NUMBER_MAX)
    if at is None:
        return None, f"{where}: at is a finite number of seconds"
    out["at"] = at
    for flag in ("quiet", "unreadable"):
        if flag in s:
            if not isinstance(s[flag], bool):
                return None, f"{where}: {flag} is no true or false"
            if s[flag]:
                out[flag] = True
    return out, ""


def _agent(name: str, a: Any) -> tuple[dict[str, Any] | None, str]:
    """(one agent entry normalised, "") or (None, why the body is refused)."""
    where = f"agent {name!r}"
    if not isinstance(a, dict):
        return None, f"{where} is no object"
    if a.get("state") not in STATES:
        return None, f"{where}: state = " + " | ".join(STATES)
    if not isinstance(a.get("read"), bool):
        return None, f"{where}: read = true or false"
    since = _nums.finite_or_none(a.get("since", 0), NUMBER_MAX)
    why, pane = _text(a.get("why", ""), WHY_MAX), _text(a.get("pane", ""), PANE_MAX)
    if since is None or why is None or pane is None:
        return None, f"{where}: since is a number, why and pane are text"
    subs = a.get("subagents", [])
    if not isinstance(subs, list):
        return None, f"{where}: subagents is a list"
    out_subs = []
    for i, s in enumerate(subs[:SUBAGENTS_MAX]):
        ns, bad = _subagent(name, i, s)
        if ns is None:
            return None, bad
        out_subs.append(ns)
    return {"state": a["state"], "since": since, "why": why, "pane": pane, "read": a["read"], "subagents": out_subs}, ""


def validate(body: Any) -> tuple[dict[str, Any] | None, str]:
    """(the snapshot to store, "") or (None, the one-line reason the body is refused)."""
    if not isinstance(body, dict):
        return None, "the body is a JSON object"
    if body.get("schema") != SCHEMA or isinstance(body.get("schema"), bool):
        return None, f"schema = {SCHEMA}"
    written = _nums.finite_or_none(body.get("written"), NUMBER_MAX)
    if written is None or written <= 0:
        return None, "written = the epoch second the snapshot was made, a finite number"
    agents = body.get("agents")
    if not isinstance(agents, dict):
        return None, "agents = an object of registered agent names"
    out: dict[str, Any] = {}
    for name, a in agents.items():
        if not isinstance(name, str) or not name.strip() or len(name) > NAME_MAX or not _encodable(name):
            return None, f"an agent name is text of 1 to {NAME_MAX} characters, with no lone surrogate"
        norm, why = _agent(name, a)
        if norm is None:
            return None, why
        out[name] = norm
    return {"schema": SCHEMA, "written": written, "received": time.time(), "agents": out}, ""


def _refs(text: str) -> str:
    """The item and pull request references `text` names, space-joined: all of a held subagent's words that are kept."""
    return " ".join(m.group(0) for m in _REF.finditer(text))


def _held_agent(a: dict[str, Any]) -> dict[str, Any]:
    """A held push's entry without the sender's text (the module doc). A subagent's `description` and `brief` each keep the references they name, so `subagent_tie.tied_to` still reads the brief's where the description's tie no item;
    it is marked `held`, so nothing quotes it."""
    subs = [{**s, "id": str(i), "description": _refs(s["description"]), "brief": _refs(s["brief"]), "held": True} for i, s in enumerate(a["subagents"])]
    return {**a, "why": a["why"] if a["why"] == NO_PANE else "", "pane": a["pane"] if a["pane"] in HELD_PANES else "", "subagents": subs}


def _sweep(folder: Path) -> None:
    """Remove the leftover temporary files of earlier writes in `folder` that are older than `STALE_TMP_S`: a regular file only (a link is never followed, nor removed), whose name is exactly the writer's temporary name (the writer's own temporary file does not exist yet when this runs).
    A failure on one file is no failure of the write."""
    try:
        entries = list(os.scandir(folder))
    except OSError:
        return
    cut = time.time() - STALE_TMP_S
    for e in entries:
        try:
            if _TMP.match(e.name) and e.is_file(follow_symlinks=False) and e.stat(follow_symlinks=False).st_mtime < cut:
                os.unlink(e.path)
        except OSError:
            continue


def _write(snap: dict[str, Any]) -> None:
    """The snapshot whole to a temporary file beside the file (mode 0600, created new and never through a link), then renamed over it (never half of one), the temporary file removed on a failure. A stale leftover temporary file of an earlier write is swept first."""
    p = path()
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(f".{p.name}.{os.getpid()}.{threading.get_ident()}.tmp")
    _sweep(p.parent)
    tmp.unlink(missing_ok=True)      # a leftover of this very name (a reused pid and thread): removed, never written through
    try:
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            os.fchmod(f.fileno(), 0o600)      # whatever the umask says
            f.write(json.dumps(snap, ensure_ascii=False, separators=(",", ":")))
        os.replace(tmp, p)
    finally:
        tmp.unlink(missing_ok=True)


def by_machine(snap: Any) -> dict[str, dict[str, Any]]:
    """Each sending machine's snapshot of a stored one, by the machine's name ("" for one that names none): the one at the top (the last accepted push) and those under `others`. {} for no snapshot."""
    if not isinstance(snap, dict):
        return {}
    others = snap.get("others")
    out = {str(m): s for m, s in others.items() if isinstance(s, dict)} if isinstance(others, dict) else {}
    out[str(snap.get("machine") or "")] = {k: v for k, v in snap.items() if k != "others"}
    return out


def _newer(cur: dict[str, Any] | None, written: float) -> bool:
    """Does the machine's stored snapshot `cur` carry a `written` later than `written` (and not further ahead of the server's clock than `AHEAD_S`)? Then a push of `written` is older than what is kept."""
    w = _nums.finite_or_none(cur.get("written"), NUMBER_MAX) if cur else None
    return w is not None and w > written and w <= time.time() + AHEAD_S


def _kept(s: dict[str, Any], now: float) -> bool:
    t = _nums.finite_or_none(s.get("received", s.get("written")), NUMBER_MAX)
    return t is not None and now - t <= FORGET_S


def post(machine: str, body: Any, own: frozenset[str] | None = None) -> tuple[int, dict[str, Any]]:
    """`POST /client/agent-state` -> (status, JSON): 200 `{ok, agents}` when the snapshot replaced the machine's last one, 200 `{ok, ignored: "older"}` when its `written` is older than that machine's stored snapshot's (the newer stays; an equal one is accepted),
    400 `{error}` for a body it refuses (the stored snapshots stay), 503 on a standby copy or a file that cannot be written. `own` (the recorded names) is given for a board-held token: entries of other names, and a second
    spelling of one name, are left out and counted in the answer's `dropped`, and no text of the sender's is kept."""
    if _ro.is_read_only():
        refused(machine, 503, _ro.REFUSAL)
        return 503, {"error": _ro.REFUSAL}
    client = board_client()
    if client and machine != client:
        _log("not stored, a push of a token that is not the board's machine:", machine)
        return 200, {"ok": True, "ignored": "this board takes the agent state of its own machine alone"}
    snap, why = validate(body)
    if snap is None:
        refused(machine, 400, why)
        return 400, {"error": why}
    snap["machine"] = machine      # who said it: its word on a pane covers that machine alone (fleet_events.awake)
    dropped = 0
    if own is not None:
        spelled = {n.strip().casefold(): n for n in sorted(own)}
        kept: dict[str, Any] = {}
        for name, a in sorted(snap["agents"].items(), key=lambda kv: kv[0] != spelled.get(kv[0].strip().casefold())):      # the recorded spelling itself first, where the body holds two of one name
            recorded = spelled.get(name.strip().casefold())
            if recorded is not None and recorded not in kept:
                kept[recorded] = _held_agent(a)
        dropped = len(snap["agents"]) - len(kept)
        snap["agents"], snap["held"] = kept, True
        if dropped:
            _log(f"left out {dropped} agent(s) that are no session of the sender's own, in a push of", machine)      # a count: a name in the body is the sender's text
    with _LOCK:
        stored = by_machine(load())
        if _newer(stored.get(machine), snap["written"]):
            _log("answered 200 ignored (older than the snapshot stored for it) to a push of", machine)
            return 200, {"ok": True, "ignored": "older"}
        now = time.time()
        others = {m: s for m, s in stored.items() if m and m != machine and not client and (_kept(s, now) or (own is not None and not s.get("held")))}      # a board with its own machine holds that one's alone; a held push drops no other kind
        if others:
            snap["others"] = others
        try:
            _write(snap)
        except OSError as e:
            refused(machine, 503, f"the file could not be written, {e.__class__.__name__}")
            return 503, {"error": f"the snapshot could not be written ({e.__class__.__name__}); the last one stays"}
    if client:
        _log("stored the push of the board's machine", machine)
    return 200, {"ok": True, "agents": len(snap["agents"]), **({"dropped": dropped} if dropped else {})}


def _read(p: Path) -> dict[str, Any] | None:
    try:
        d = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError, RecursionError):
        return None
    return d if isinstance(d, dict) and d.get("schema") == SCHEMA and isinstance(d.get("agents"), dict) else None


def load() -> dict[str, Any] | None:
    """The stored snapshot, None when there is none or it cannot be read as one (absent, torn, not an object, another schema). The caller decides what that means; it is never an empty fleet."""
    return _read(path())


def load_shared() -> dict[str, Any] | None:
    """The snapshot of the file `[agent_state] shared_path` names (another board's `agent-state.json` on this box), None when none is set or it cannot be read as one. None on a board whose entry names its own machine's `client`. Read only: this board never writes it, and `post` never reads it (a push is judged against this board's own file)."""
    p = "" if board_client() else _cfg.agent_state_shared_path()      # another machine's agents, maybe under the same names
    return _read(Path(p).expanduser()) if p else None
