"""clients.py — what the server knows of machines and sessions from its own clients (the
design doc).

A session registers itself (its SessionStart hook → POST /client/register) and each machine's puller reports, with every
poll, the sessions that are live on that machine (POST /client/poll): that poll is also the machine's sign of life. The
server keeps both as its own state (<state>/clients/state.json) and materialises them in the shape every reader already
knows — <letter>/{machine,sessions}.json under <state>/clients/fleet/, the shape the fleet state had before it. config.fleet_dir()
points the readers there, so the server, the hub, the renderer, the version tracker and the pane gate read one view. The
view holds the server's own clients alone: the fleet-state store and the merge with it were removed in an earlier change (a session's
link excepted: it is the fleet tool's, see "Session links" below).

machine.json   {letter, fleet, claude, checked, master, master_session, online: {ok, since}, source[, setup, updates, stackshot]}   (below)
sessions.json  {uuid: {name, url, seen, machine[, previous_name, renamed_at, status, gone, sleeping]}}   (url: the fleet tool's link, below; sleeping: the mark of a sleeper, below)
The files are rewritten only when a fact changes (the times alone never do it), because a new mtime republishes the board.

Identity apart from presence (without it a pane relaunch would leave the board drawing owners as raw
transcript ids or the CLI's placeholder name, without their link). A session's
identity — name, machine, previous_name — stays on record and in the view with no time limit; only its presence
expires: a session its puller stopped reporting (or, on a machine with no puller checking in, one with no sign of life
for session_ttl_hours) is marked `gone` and stays as it was last seen. Readers tell the two apart through fleet.py
(running / present / by_name): for GRACE = online_minutes a gone session is still expected back under the same id (a pane
between its /exit and its resume); past that it is an identity record, never mistaken for a live one, and a live session
reusing its name wins. A record gone longer than session_horizon_days is forgotten, unless an open board item still
names it as owner (its uuid or its name), so the store cannot grow without bound while the board never loses an owner.
A sleeper is neither: the fleet tool puts a session that has been idle for a while to sleep (its process ends, its pane stays, a line addressed
to it wakes it) and marks its row in the links store below with `sleeping`, the ISO time it went to sleep. Such a session is in no puller's poll,
so a row with a non-empty `sleeping` is kept from `gone`, from the hook TTL and from the horizon for as long as the mark is there, and the view's row
carries `sleeping`; stackshot only reads the mark, never writes it and never wakes anyone. A machine whose store the server does not read says the same of its own sessions in its poll
(`sleeping`, puller 16): that mark is kept on the row of this state, for rows that machine holds alone, and also for a session released to it. A sleeper has no puller to report a rename either: the fleet tool's rename of a sleeping
session republishes its link row under the new name, so the view's row takes its name from that row (`sleeper_names`; the name it held before becomes `previous_name`). When the mark goes the normal rules start from that moment.
A sleeper last reported from a box that was later retired ([fleet] retired_letters) would keep that box's letter for ever, since no puller reports a sleeper: where the
agents' box ([agents_box] ssh) names a machine of the view that is not retired, such a row is read as that machine's (`sleeper_homes`: in the view, so in every reader, and in
`sessions_on`); the stored record keeps its letter, so a later report from a puller or a hook still moves it for good.
The CLI's own placeholder names (nameSource auto or collision, or a name of its shape "<os user>-<2 hex>" whatever nameSource
came with it, before a /rename) never displace a name on record.

Session links come from the fleet tool. A pane's `url` in the
view is the url the fleet tool writes for that transcript id in its own live store, [client] session_links (default "": no
links; <letter>/sessions.json for every letter there, the shape the stackshot–sala contracts fix): whatever link the tool
gives a pane, or nothing. stackshot builds no session link itself: a session with no row there, or a row with an empty url,
has no link and is named plainly, whatever its bridge does. This brings back a read of the fleet tool's store, the one an earlier change
removed with the fleet-state merge, for the links alone: names, machines and presence still come from the server's own
clients. A missing or unreadable store is logged once and gives no links.
Cloud and Cowork sessions (cse_…) are not in this view: cloud.py keeps their claude.ai links.
"""
from __future__ import annotations

import datetime as dt
try:
    import fcntl
except ModuleNotFoundError:      # Windows has no flock: the file lock below is then not taken (a module the puller's box may import must load there)
    fcntl = None  # type: ignore[assignment]
import json
import logging
import os
import socket
import subprocess
import sys
import re
import threading
import time
from pathlib import Path
from typing import Any

from stackshot import paths as _paths
from stackshot.core import access_log as _access
from stackshot.core import behind_door_log as _door
from stackshot.core.nowindow import quiet as _quiet
from stackshot.core import agentbox as _ab
from stackshot.core import config as _cfg
from stackshot.fleet import claims as _claims
from stackshot.fleet import fleet as _flt
from stackshot.fleet import liveness as _lv
from stackshot.fleet import owners as _owners
from stackshot.fleet import sessions_registry as _sr
from stackshot.model.item import meta_of

DIR: Path = _cfg.state("clients")
STATE: Path = DIR / "state.json"
VIEW: Path = DIR / "fleet"
LAG_FLAG: Path = DIR / "puller-lag"   # `client.py puller-lag`'s lines, rewritten only when they change; the fleet tool's path unit starts
                                     # its watchdog on that change, so a lagging box is provisioned at once, not at the next 2-min tick
# [client] windows and the answers built on them live in liveness.py (one clock, read at use so a config reload is live at once); these names stay for the readers and tests that name them through clients:
_online = _lv.online_window                                              # a machine is online while its puller checked in within this
SESSION_LINKS_DEFAULT = ""                                               # [client] session_links unset: no fleet tool's store, no session links
POLL_MAX = 55.0                                                          # s: the longest a poll is held open (a proxy in front gives up at about a minute)
PRUNE_EVERY = 3600.0                                                   # how often _expire looks for records past the horizon (it reads the items store to do it)
_OPEN = ("open", "on_hold")                                              # item statuses that count as open (on_hold: the retired status)
PROVISIONAL = ("auto", "collision", "derived")                           # the CLI's nameSource values for a name it made up itself: "derived" is <cwd basename>-<2 hex> ("cwd-0e", "demo-5a")
PLACEHOLDER_ANY = re.compile(r"^[a-z0-9._-]+-[0-9a-f]{2}$")              # the CLI's placeholder shape when the reporting machine's OS user is not known
UUID = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")
_LOCK = threading.RLock()
_REJECTED: dict[str, str] = {}                                           # uuid → the placeholder last refused for it, so a refusal is logged once, not every poll

ON_RENAME: list[Any] = []                                                # callbacks f(old, new) the server sets: a session the registry saw renamed, called once the state is written and the lock is let go (a failing one is logged, never raised)
ON_UNFOLLOWED: list[Any] = []                                            # callbacks f(transcript uuid) of a rename that is not followed (member_scope.as_reported), called as ON_RENAME is
log = logging.getLogger("stackshot.clients")                             # to the server's journal (stderr), at INFO, whatever the root logger is set to
if not log.handlers:
    _h = logging.StreamHandler(sys.stderr); _h.setFormatter(logging.Formatter("clients: %(message)s"))
    log.addHandler(_h); log.setLevel(logging.INFO); log.propagate = False


def _iso(ts: float | None = None) -> str:
    return dt.datetime.fromtimestamp(time.time() if ts is None else ts, dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


_ts = _lv.ts


def _read(p: Path) -> dict[str, Any]:
    try:
        d = json.load(open(p, encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except Exception:
        return {}


def _write(p: Path, d: dict[str, Any]) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name("." + p.name + ".tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False, indent=1, sort_keys=True)
    os.replace(tmp, p)


class _locked:
    """One writer of state.json at a time, across threads and processes."""
    def __enter__(self):
        _LOCK.acquire()
        DIR.mkdir(parents=True, exist_ok=True)
        self.f = open(DIR / "lock", "w")
        if fcntl is not None:
            fcntl.flock(self.f, fcntl.LOCK_EX)
        return self

    def __exit__(self, *a):
        if fcntl is not None:
            fcntl.flock(self.f, fcntl.LOCK_UN)
        self.f.close(); _LOCK.release()
        return False


class Unreadable(ValueError):
    """The state file is there and cannot be read as state: nothing is served from it and it is not written over."""


def load(strict: bool = False) -> dict[str, Any]:
    """The state. A file that is there but cannot be parsed reads as empty, or raises Unreadable for `strict` (every caller that goes on to write it)."""
    try:
        with open(STATE, encoding="utf-8") as f:
            d = json.load(f)
        if not (isinstance(d, dict) and all(isinstance(d.get(k, {}), dict) for k in ("machines", "sessions"))):
            raise ValueError("not the state's form")
    except FileNotFoundError:
        d = {}
    except (OSError, ValueError, RecursionError) as e:
        if _access.once("clients-state-unreadable"):
            log.error("%s cannot be read (%s): nothing is served from it and it is not written over", STATE, type(e).__name__)
        if strict:
            raise Unreadable("the server's client state cannot be read, so nothing was changed") from None
        d = {}
    d.setdefault("machines", {}); d.setdefault("sessions", {})
    return d


def puller_current() -> str:
    """puller.py's VERSION in this checkout: what every box's puller should report."""
    try:
        m = re.search(r'^VERSION\s*=\s*"([^"]+)"', open(_paths.program("fleet", "puller"), encoding="utf-8").read(), re.M)
        return m.group(1) if m else ""
    except OSError:
        return ""


_COMMIT = {"at": 0.0, "v": "", "good": "", "held": ""}
CHECKOUT = str(_paths.ROOT)     # the checkout whose commit is advertised (a test points it elsewhere)
_SHA = re.compile(r"[0-9a-f]{40}")


def _advertised_file() -> Path:
    return DIR / "advertised-commit"


def _git_out(*args: str) -> tuple[int, str]:
    try:
        r = subprocess.run(["git", "-C", CHECKOUT, *args], capture_output=True, text=True, timeout=10, **_quiet())
        return r.returncode, r.stdout.strip()
    except Exception:
        return 127, ""


def _advertise() -> str:
    """The commit every box's puller is told to follow: this checkout's HEAD only while origin/main (the ref as last fetched; no
    network call) contains it. A checkout switched to an unmerged branch for a minute would otherwise strand every box that
    followed it (their updates then refuse, diverged, once main moves on). Off main, the last commit that was advertised stays
    advertised (kept in memory and in <state>/clients/advertised-commit, so a restart does not forget it); with none, origin/main's
    own commit. One warning line per held-back HEAD. A checkout that has no origin/main ref (no remote) advertises HEAD as before."""
    rc, v = _git_out("rev-parse", "HEAD")
    if rc != 0 or not _SHA.fullmatch(v):
        return ""
    rc, _ = _git_out("rev-parse", "--verify", "--quiet", "refs/remotes/origin/main^{commit}")
    if rc == 1:                                # --verify --quiet: no such ref
        return v
    if rc != 0:                                # git could not say (a timeout is 127): the answer given so far stands
        return _COMMIT["v"] or v
    rc, _ = _git_out("merge-base", "--is-ancestor", v, "refs/remotes/origin/main")
    if rc not in (0, 1):                       # an error (128) or a timeout (127) is not "HEAD is off main": keep what was advertised, say nothing
        return _COMMIT["v"] or v
    if rc == 0:
        if _COMMIT["good"] != v:
            _COMMIT["good"] = v
            # the record is the server's memory: a command on another box (publish.py render, brief) only reads
            if _door.is_serving() or not _cfg.publish_host_refusal([]):
                try:
                    DIR.mkdir(parents=True, exist_ok=True)
                    _advertised_file().write_text(v + "\n", encoding="utf-8")
                except OSError:
                    pass
        _COMMIT["held"] = ""
        return v
    if not _COMMIT["good"]:
        try:
            g = _advertised_file().read_text(encoding="utf-8").strip()
        except OSError:
            g = ""
        if _SHA.fullmatch(g) and _git_out("cat-file", "-e", g + "^{commit}")[0] == 0:
            _COMMIT["good"] = g
    held = _COMMIT["good"]
    if not held:
        rc, m = _git_out("rev-parse", "refs/remotes/origin/main")
        held = m if rc == 0 and _SHA.fullmatch(m) else ""
    if _COMMIT["held"] != v:
        _COMMIT["held"] = v
        log.warning("checkout HEAD %s is not in origin/main: advertising %s instead", v[:12], held[:12] or "nothing")
    return held


def checkout_commit() -> str:
    """The commit boxes follow (_advertise: this checkout's HEAD while origin/main contains it; git asked at most every minute: a
    deploy that restarts the puller alone moves the checkout under a running server); "" when git cannot say."""
    if time.time() - _COMMIT["at"] > 60:
        try:
            v = _advertise()
        except Exception:
            v = ""
        _COMMIT.update(at=time.time(), v=v if _SHA.fullmatch(v) else "")
    return _COMMIT["v"]


_REPO = {"at": 0.0, "v": ""}
_SCP_URL = re.compile(r"(?:[^@/\\:\s]+@)?([A-Za-z0-9][A-Za-z0-9.-]*[A-Za-z0-9]):(?![:\\]|//)(\S+)")   # git@host:owner/repo (never a drive letter)


def canonical_url(u: str) -> str:
    """A repository address as the boxes are told it: https, with no user or password (the repository is fetched anonymously), whatever form
    this checkout's origin has (`git@host:owner/repo.git`, `ssh://git@host/owner/repo`, `https://user:token@host/owner/repo`). Another
    shape (a local path, a file:// URL) stays as it is; "" for an empty or unreadable address."""
    u = str(u or "").strip()
    if not u or any(c.isspace() for c in u) or u.startswith("-"):
        return ""
    m = re.match(r"(?P<scheme>[A-Za-z][A-Za-z0-9+.-]*)://(?P<rest>.+)", u)
    if m:
        scheme = m["scheme"].lower()
        if scheme not in ("http", "https", "ssh", "git"):
            return u if scheme == "file" else ""
        netloc, _, path = m["rest"].partition("/")
        host = netloc.rsplit("@", 1)[-1]
        if scheme in ("ssh", "git"):
            host = host.split(":", 1)[0]               # an ssh port is no https port
        return f"https://{host}/{path}" if host and path else ""
    m = _SCP_URL.fullmatch(u)
    return f"https://{m.group(1)}/{m.group(2).lstrip('/')}" if m else u


def repo_url() -> str:
    """The canonical address of the repository every box's checkout follows (puller 10): [client] repo_url when the server's config
    names one, else this checkout's origin as `canonical_url` writes it; "" when neither is known. Asked of git at most every minute."""
    cfg = str(_cfg.get("client", "repo_url", default="") or "").strip()
    if cfg:
        return canonical_url(cfg)
    if time.time() - _REPO["at"] > 60:
        rc, v = _git_out("remote", "get-url", "origin")
        _REPO.update(at=time.time(), v=canonical_url(v) if rc == 0 else "")
    return _REPO["v"]


def current(machine: str) -> dict[str, Any]:
    """What is current, in every poll's answer (puller 9, "keeping the box current"): the puller's VERSION in this checkout, this
    checkout's commit, and whether that machine's puller may update itself: [client] self_update (default true), and never the
    server box's own (its token is the hostname's, as client.py mint installs it: deploy.sh keeps that checkout). Since puller 10
    also `repo`, the repository's canonical address (repo_url; absent when unknown), which a clean, idle box takes for its origin.
    A machine whose token name is in [client] self_update_live (and may update itself) also gets `live: true`: its puller does a
    plain fast-forward without waiting for the box to be idle (puller 17); the key is absent for every other machine.
    The puller reports back with its poll's facts: `stackshot`, its checkout commit (kept on the machine's record like `claude`),
    and `updates`, its attempts [{what, from, to, ok, at, reason}], which the Machines panel keeps; the card judges the checkout
    from `stackshot` against this answer's commit, not from the attempts alone."""
    on = _cfg.get("client", "self_update", default=True) is not False and machine != socket.gethostname()
    out: dict[str, Any] = {"puller": puller_current(), "stackshot": checkout_commit(), "self_update": bool(on)}
    repo = repo_url()
    if repo:
        out["repo"] = repo
    listed = _cfg.get("client", "self_update_live", default=[])
    if on and isinstance(listed, list) and machine in listed:      # a string is no list: `in` would match a part of a name
        out["live"] = True
    return out


def _checked_in(m: dict[str, Any]) -> str:
    """When the record's puller last checked in, "" never: one format (_iso), so text order is time order. Of two records of one machine the later one speaks for it."""
    return str(m.get("puller") or "")


def reporting(st: dict[str, Any] | None = None) -> dict[str, dict[str, Any]]:
    """Current name -> the record that speaks for the box: among its records that report a puller VERSION, the one whose puller checked in last (a box minted again under
    a new name leaves its old record behind). A box whose letter is not drawn ([fleet] retired_letters) is left out."""
    gone, table = _flt.not_drawn(), _flt.renamed()
    out: dict[str, dict[str, Any]] = {}
    for name, m in (st or load())["machines"].items():
        if not m.get("puller_version") or m.get("letter") in gone: continue
        now = _flt.current_name(str(m.get("fleet") or name), table)
        if now not in out or _checked_in(m) > _checked_in(out[now]):
            out[now] = m
    return out


def puller_lag(st: dict[str, Any] | None = None) -> list[tuple[str, str, str]]:
    """(hostname, reported, current) for every box whose puller reports a VERSION behind this checkout's, sorted by hostname
    (a box can run version 2 while the host runs version 5, when nothing provisioned it after a bump; the fleet tool's
    watchdog asks through `client.py puller-lag` and provisions them). A box that never reported a version is left out: it runs no puller
    to compare. Versions compare as numbers when both are, else any difference counts. A box whose letter is not drawn
    ([fleet] retired_letters) is left out too: it is gone, and nothing will ever provision it."""
    cur = puller_current()
    if not cur: return []
    out = []
    for name, m in reporting(st).items():
        rep = str(m["puller_version"])
        if rep == cur: continue
        behind = int(rep) < int(cur) if rep.isdigit() and cur.isdigit() else True
        if behind: out.append((name, rep, cur))
    return sorted(out)


# ---------------------------------------------------------------------------- machines
def names_table() -> dict[str, tuple[str, str]]:
    """Lower-cased OS hostname and fleet name → (fleet name, letter), from paths.fleet_names (hostname ⇥ fleet name ⇥ letter ⇥ status ⇥ tags; a row with letter `-` or status `retired` is skipped)."""
    out: dict[str, tuple[str, str]] = {}
    try:
        for ln in open(_cfg.path("paths", "fleet_names"), encoding="utf-8"):
            c = [x.strip() for x in ln.rstrip("\n").split("\t")]
            if ln.strip() and not ln.startswith("#") and len(c) >= 3 and not _flt.row_skipped(c):
                out[c[0].lower()] = out[c[1].lower()] = (c[1], c[2])
    except Exception:
        pass
    for name, now in _flt.renamed().items():          # a former or coming name finds its machine's row
        if now.lower() in out:
            out[name] = out[now.lower()]
    return out


def _machine(st: dict[str, Any], machine: str) -> dict[str, Any]:
    """The machine's record, made on first sight. Its letter comes from the names table; the server box itself (the machine whose name is this box's own
    hostname) that the table does not list takes [fleet] publisher_letter when that is set and no other machine holds it, so the Machines panel shows one card
    for it; any other machine the table does not know takes the first letter nothing uses (c is the cloud's, the ids' own letter is the store's,
    and [fleet] publisher_letter is the server box's, so another machine registering first never takes it)."""
    m = st["machines"].get(machine)
    if m:
        return m
    fleet, letter = names_table().get(machine.lower(), (machine, ""))
    if not letter:
        pub = str(_cfg.get("fleet", "publisher_letter") or "").strip()
        taken = {x.get("letter") for x in st["machines"].values()} | {v[1] for v in names_table().values()}
        if pub and pub not in taken and _flt.is_own_host(machine):
            letter = pub
        else:
            used = taken | {"c", str(_cfg.get("ids", "letter") or "s"), pub}
            rows = [*st["sessions"].values(), *(r for pin in st.get("released", {}).values() for r in pin["rows"].values())]
            carried = {r.get("machine") for r in rows}
            free = [ch for ch in "abdefghijklmnopqrtuvwxyz" if ch not in used]
            # a letter that stored rows still carry is not handed out again; with no other left, one no machine has
            letter = next((ch for ch in free if ch not in carried), free[0] if free else "z")
    m = st["machines"][machine] = {"letter": letter, "fleet": fleet, "first": _iso()}
    return m


def forget(machine: str) -> bool:
    """Delete the machine's record from state.json (its letter, facts and puller version), under the file's lock and through its atomic
    write; the sessions stay as last known. Run when a machine is revoked, so a retired box leaves no stale record. → True when a record
    was removed, False when there was none (not an error: running it again is harmless). The view follows at the next `tick`."""
    with _locked():
        try:
            st = load(strict=True)
        except Unreadable:
            return False      # a revoke goes on to remove the token
        if st["machines"].pop(machine, None) is None:
            return False
        _write(STATE, st)
        return True


online = _lv.puller_online          # online(m, now): the machine's puller checked in within the online window


# ---------------------------------------------------------------------------- sessions
def placeholder(name: str, user: str = "", src: str = "") -> bool:
    """Whether `name` has the shape of the CLI's own placeholder: "<user>-<2 lowercase hex>" ("demo-3f"), user being the
    reporting machine's OS username (puller 4, client.py). With no user known, the generic shape counts only when the CLI
    did not call the name the user's (nameSource user), since then a real two-hex-suffixed name could not be told apart."""
    name = str(name or "").strip()
    if user:
        return re.fullmatch(re.escape(user) + r"-[0-9a-f]{2}", name) is not None
    return src != "user" and PLACEHOLDER_ANY.fullmatch(name) is not None


_BRIDGE = _claims.BRIDGE      # the CLI's session file (what a report carries) writes `session_X`, its transcript and the session itself `cse_X`


def bridged(cloud_id: str) -> list[str]:
    """The transcript ids whose reports named the cloud session `cloud_id` (either spelling) as their bridge; [] for any other string."""
    m = _BRIDGE.fullmatch(cloud_id)
    if not m:
        return []
    return [u for u, s in load()["sessions"].items() if (b := _BRIDGE.fullmatch(str(s.get("bridge") or ""))) and b[1] == m[1]]


def _log_bridge(uuid: str, name: str, old: str, new: str) -> None:
    """One `session_bridge` access-log line when a report moves a row to another cloud session: the sender check takes a `cse_` id for the agent of the row that holds it. The two spellings of one id are the same
    bridge; a value of another shape is written `?`, never as sent."""
    a, b = _BRIDGE.fullmatch(old), _BRIDGE.fullmatch(new)
    if (a[1] if a else old) == (b[1] if b else new):
        return
    shown = lambda v, m: f"cse_{m[1]}" if m else ("?" if v else "")
    agent = name.casefold()
    _access.event("session_bridge", actor=agent if re.fullmatch(r"[a-z0-9][a-z0-9-]{0,60}", agent) else "?", detail={"uuid": uuid, "from": shown(old, a), "to": shown(new, b)})


# ---------------------------------------------------------------------------- a session moved to another machine
# A session's id and name stay with the machine whose record holds them (service/member_scope.py), so a session moved to another one is refused there until an
# operator releases it (tools/release_session.py). state.json's `released` holds, per case-folded name: {name, to: the machine, ids: its transcript ids,
# rows: the rows as they were}. It stands until `restore`: meanwhile only the machine `to` is recorded for that name or those ids.

def _released_elsewhere(st: dict[str, Any], letter: str, uuid: str, name: str) -> bool:
    """Whether a release gives the id `uuid`, or the name reported or on record for it, to another machine than the one of `letter`."""
    names = {name.casefold(), str((st["sessions"].get(uuid) or {}).get("name") or "").casefold()}
    return any((uuid in pin["ids"] or key in names) and st["machines"].get(pin["to"], {}).get("letter") != letter for key, pin in st.get("released", {}).items())


def release(name: str, to: str, ids: list[str] | None = None, now: float | None = None) -> dict[str, Any]:
    """Give the one session named `name` to the machine `to`: its rows on every other machine become that machine's, and the rows as they were are saved. `ids`: more
    transcript ids of the session (the session registry's), held to the same machine. A moved row the old machine had stopped reporting counts as gone from now, not from that stop: one the new machine
    never reports is dead again only [client] dead_after_minutes later. → the release record. Raises ValueError, with nothing written."""
    now = time.time() if now is None else now
    key = name.strip().casefold()
    with _locked():
        st = load(strict=True)
        letter = st["machines"].get(to, {}).get("letter")
        if not letter:
            raise ValueError(f"the machine {to} has never checked in here")
        if key in st.get("released", {}):
            raise ValueError(f"{name} is already released to {st['released'][key]['to']}; restore it first")
        named = {u: s for u, s in st["sessions"].items() if str(s.get("name") or "").casefold() == key}
        rows = {u: dict(s) for u, s in named.items() if s.get("machine") != letter}
        if not rows:
            raise ValueError(f"no other machine holds a session named {name}")
        pin = {"name": name.strip(), "to": to, "at": _iso(now), "ids": sorted({*named, *(ids or [])}), "rows": rows}
        for u in rows:
            s = st["sessions"][u]
            s["machine"] = letter
            s.pop("sleeping", None)      # the old machine's word; the new one says it again if so
            s.pop("by", None)      # the last reporter's vouching does not move with the row
            if s.get("gone"):      # the old machine's word too: the time without a report counts from now on the new one, until its poll says more
                s["gone"] = _iso(now)
        st.setdefault("released", {})[key] = pin
        _write(STATE, st); _materialize(st, now)
    return pin


def restore(name: str, now: float | None = None) -> dict[str, Any]:
    """Undo `release`: the saved rows come back as they were and the name and ids are no longer held to one machine. → the release record that was removed."""
    now = time.time() if now is None else now
    with _locked():
        st = load(strict=True)
        pin = st.get("released", {}).pop(name.strip().casefold(), None)
        if pin is None:
            raise ValueError(f"{name} is not released")
        st["sessions"].update(pin["rows"])
        _write(STATE, st); _materialize(st, now)
    return pin


def note_owner(name: str, was: str) -> None:
    """Keep with the release of `name` the machine its ownership record (owners.py) named before, so a restore can name it again."""
    with _locked():
        st = load(strict=True)
        st["released"][name.casefold()]["owner"] = was
        _write(STATE, st)


def _yield_to(st: dict[str, Any], uuid: str, letter: str, rec: dict[str, Any]) -> None:
    """What a member's machine reported (`member`, set by member_scope.as_reported) gives way to a report that is no member's: another machine's record of the id `uuid` is dropped,
    and the member sessions that hold the cloud session id the report names lose it."""
    if rec.get("member"):
        return
    held = st["sessions"].get(uuid)
    if held and held.get("member") and held.get("machine") != letter:
        del st["sessions"][uuid]
    if m := _BRIDGE.fullmatch(str(rec.get("bridge") or "")):
        for s in st["sessions"].values():
            if s.get("member") and (b := _BRIDGE.fullmatch(str(s.get("bridge") or ""))) and b[1] == m[1]:
                del s["bridge"]


def _homes(st: dict[str, Any]) -> dict[str, str]:
    return sleeper_homes(st, sleeping_sessions(st)) if _flt.not_drawn() else {}


def _judge_claim(st: dict[str, Any], machine: str, uuid: str, rec: dict[str, Any], name: str, route: str) -> None:
    """Note a report that another machine's hold covers (claims.py); changes nothing."""
    if _claims.mode() == "off":
        return
    try:
        kw: dict[str, Any] = {"member": bool(rec.get("member")), "home": _homes(st)}
        if other := _claims.holder(st, machine, sid=uuid, **kw):
            _claims.note("held_id", route, machine, other, sid=uuid, name=name)
            return
        if name and (other := _claims.holder(st, machine, name=name, **kw)):
            _claims.note("held_name", route, machine, other, sid=uuid, name=name)
        if rec.get("bridge") and (other := _claims.holder(st, machine, bridge=str(rec["bridge"]), **kw)):
            _claims.note("held_bridge", route, machine, other, sid=uuid, name=name)
    except Exception as e:  # noqa: BLE001  — log only: the report is recorded as ever
        log.warning("session claim of %s not judged (%s: %s)", uuid, type(e).__name__, e)


def judge_serve(machine: str, live: dict[str, str], route: str, member: bool = False) -> None:
    """claims.judge_serve over the stored state; never raises."""
    if not live or _claims.mode() == "off":
        return
    try:
        st = load()
        _claims.judge_serve(st, machine, live, route, member=member, home=_homes(st))
    except Exception as e:  # noqa: BLE001
        log.warning("session claims of %s not judged (%s: %s)", machine, type(e).__name__, e)


def claim_holder(machine: str, key: str, member: bool = False) -> str:
    """The other machine that holds the session `key` (a name, a transcript id or a permanent id), "" for none; never raises."""
    if _claims.mode() == "off":
        return ""
    try:
        st = load()
        return _claims.holder(st, machine, **{"sid" if UUID.match(key.lower()) else "name": key}, member=member, home=_homes(st))
    except Exception as e:  # noqa: BLE001
        log.warning("session claim of %s not judged (%s: %s)", machine, type(e).__name__, e)
        return ""


def takeover_block(name: str, holder: str, claimant: str, now: float | None = None) -> str:
    """Why `claimant` may not take the owner record of `name` from `holder` now, "" when it may: `holder` is not reporting, i.e. neither its last check-in nor this server's start is within
    [client] online_minutes (session_ttl_hours for a machine with no puller, which reports only when a session does something)."""
    now = time.time() if now is None else now
    try:
        st = load(strict=True)
    except Unreadable as e:
        return str(e)
    pin = st.get("released", {}).get(name.casefold())
    if pin and pin["to"] != claimant:
        return f"the server's operator released it to {pin['to']}"
    m = st["machines"].get(holder) or {}
    window = _lv.online_window() if m.get("puller") or not m else _lv.session_ttl()
    if now - max(_ts(m.get("puller")), _ts(m.get("seen")), _claims.STARTED) <= window:
        return f"{holder} has not been silent for {int(window // 60)} minutes"
    return ""


def _upsert(st: dict[str, Any], letter: str, rec: dict[str, Any], via: str, now: float, renamed: list[tuple[str, str]] | None = None, unfollowed: list[str] | None = None,
            machine: str = "") -> dict[str, Any] | None:
    uuid = str(rec.get("uuid") or rec.get("sessionId") or "").strip().lower()
    if not UUID.match(uuid):
        return None
    route = "register" if via == "hook" else "poll"
    if _released_elsewhere(st, letter, uuid, str(rec.get("name") or "").strip()):      # before _yield_to, which would drop a member's row
        reported = str(rec.get("name") or "").strip()
        pins = [p for key, p in st.get("released", {}).items() if uuid in p["ids"] or key == reported.casefold()]
        _claims.note("held_id", route, machine, pins[0]["to"] if pins else "?", sid=uuid, name=reported, refused=True)
        return None
    _yield_to(st, uuid, letter, rec)
    held = st["sessions"].get(uuid)
    if held and _lv.running(held) and held.get("machine") not in (None, letter):
        # a transcript id lives on one machine. While the machine that holds it is online and reported it lately, another
        # machine's claim is not taken: its token must not be able to draw that session's lines to itself.
        other = max((m for m in st["machines"].values() if m.get("letter") == held["machine"]), key=_checked_in, default=None)
        # A sleep mark keeps `seen` fresh though nothing runs, so a sleeper the ownership record has given to the claimant goes to it.
        # A record its owner has moved since it was claimed gives the session to the claimant at once, awake or not.
        held_name = str(held.get("name") or "")
        given = st["machines"].get(_owners.owner(held_name), {}).get("letter") == letter and (_owners.moved(held_name) or uuid in sleeping_sessions(st))
        if other and _lv.puller_online(other, now) and _lv.reported_lately(held.get("seen"), now) and not given:
            _claims.note("held_id", route, machine, _claims.machine_name(st, held["machine"]), sid=uuid, name=held_name, refused=True)
            return None
    s = st["sessions"].get(uuid) or {"registered": _iso(now)}
    session_links()
    # `left`: the machines this session is no longer on, whose sleep mark on it is not read (sleeping_sessions)
    left = {*s.get("left", ()), s.get("machine"), *_LINKS["sleep_by"].get(uuid, ())} - {None, letter}
    if left:
        s["left"] = sorted(left)
    else:
        s.pop("left", None)
    name = str(rec.get("name") or "").strip()
    src = str(rec.get("name_source") or "").strip().lower()                  # the CLI's nameSource, when the client passes it on (puller 3, client.py)
    user = str(rec.get("user") or "").strip().lower()                        # the reporting machine's OS username (puller 4, client.py)
    old = str(s.get("name") or "")
    if name and old and (src in PROVISIONAL or (name != old and placeholder(name, user, src) and not placeholder(old, user, s.get("name_source") or ""))):
        # the CLI's placeholder on a relaunched pane, before the fleet tool's /rename ("demo-7a"; "demo-3f", sent with a
        # nameSource outside PROVISIONAL): the name on record stands
        if name != old and _REJECTED.get(uuid) != name:
            _REJECTED[uuid] = name
            log.info("placeholder refused: %s kept for %s, reported %r (name_source %r, user %r, via %s)", old, uuid, name, src, user, via)
        name = ""
    if name and old and name != old:
        if s.get("name_source") not in PROVISIONAL and not placeholder(old, user, s.get("name_source") or ""):
            s["previous_name"] = old; s["renamed_at"] = _iso(now)            # what the fleet tool records for a /rename (a placeholder was never the name)
            if renamed is not None and not rec.get("unfollowed"):      # member_scope.as_reported: the old name is not this caller's to move
                renamed.append((old, name))                                  # the places that store the name follow it (ON_RENAME), after the lock
            elif unfollowed is not None and rec.get("unfollowed"):
                unfollowed.append(uuid)                                      # what follows the session by its id lets go of it (ON_UNFOLLOWED)
        log.info("rename: %s → %s for %s (name_source %r, via %s)", old, name, uuid, src, via)
    elif name and not old:
        log.info("name: %s for %s (name_source %r, via %s)", name, uuid, src, via)
    if name:
        s["name"] = name; s["name_source"] = src
        _REJECTED.pop(uuid, None)
    s.pop("url", None); s.pop("bridged", None)                               # links come from the fleet tool's store (session_links), not the report
    if rec.get("bridge"):
        _log_bridge(uuid, str(s.get("name") or ""), str(s.get("bridge") or ""), str(rec["bridge"]))
    for k in ("bridge", "cli", "status"):       # a bridge the report no longer has is kept: the session's cloud id stays its own
        if rec.get(k):
            s[k] = str(rec[k])
    if "stopped" in rec:                                                     # puller 7: why the pane's last turn ended in an error, "" when it did not (a hook's record has no key: left as it was)
        why = " ".join(str(rec.get("stopped") or "").split())[:200]
        if why:
            s["stopped"] = why
        else:
            s.pop("stopped", None)
    _judge_claim(st, machine, uuid, rec, str(s.get("name") or ""), route)      # before the row is this machine's
    s["machine"] = letter; s["seen"] = _iso(now); s["via"] = via
    s.pop("sleeping", None)                                                  # it reports, so it is awake
    if rec.get("member"):
        s["member"] = True
    else:
        s.pop("member", None)
    s.pop("gone", None)                                                      # reported: live again
    st["sessions"][uuid] = s
    return s


def _tell_unfollowed(uuids: list[str]) -> None:
    for uuid in uuids:
        for fn in list(ON_UNFOLLOWED):
            try:
                fn(uuid)
            except Exception as e:  # noqa: BLE001
                log.warning("unfollowed rename of %s: not handled (%s: %s)", uuid, type(e).__name__, e)


def _follow_renames(renamed: list[tuple[str, str]]) -> None:
    """Tell ON_RENAME of each rename the registry took (outside the lock: a callback may write pages). A failing callback is one log line, the rename is kept."""
    for old, new in renamed:
        for fn in list(ON_RENAME):
            try:
                fn(old, new)
            except Exception as e:  # noqa: BLE001
                log.warning("rename %s → %s: not followed (%s: %s)", old, new, type(e).__name__, e)


def _vouch(s: dict[str, Any], machine: str, rec: dict[str, Any]) -> None:
    """`by`: who last sent the record `s`'s name in a member's report: the token `machine`, the member it named then (`reporter`, set by member_scope.as_reported) and the name
    (member_scope.reports_alone; the machine letter would not do, it is handed on when a box is revoked). A report that does not carry the name on record stamps nothing: it keeps
    its own sender's stamp and drops anyone else's."""
    who, name = {"token": machine, "member": str(rec.get("reporter") or "")}, str(rec.get("name") or "").strip()
    if who["member"] and name and name == s.get("name"):
        s["by"] = {**who, "name": name}
    elif (by := s.get("by")) and {k: by[k] for k in who} != who:
        del s["by"]


def register(machine: str, rec: dict[str, Any], now: float | None = None) -> dict[str, Any]:
    """One session says it exists (its hook). → its record; raises ValueError for a record with no transcript uuid."""
    now = time.time() if now is None else now
    renamed: list[tuple[str, str]] = []; unfollowed: list[str] = []
    with _locked():
        st = load(strict=True); m = _machine(st, machine)
        s = _upsert(st, m["letter"], rec, "hook", now, renamed, unfollowed, machine=machine)
        if s is None:
            raise ValueError("uuid = the session's transcript id (a UUID), and not one that is live on another machine")
        _vouch(s, machine, rec)
        m["seen"] = _iso(now)
        _write(STATE, st); _materialize(st, now)
        out = dict(s)
    _follow_renames(renamed)
    _tell_unfollowed(unfollowed)
    return out


def seen(machine: str, uuid: str, now: float | None = None) -> bool:
    """A sign of life from a registered session (its Stop hook). False when the server does not know the session as one of this machine's."""
    now = time.time() if now is None else now
    uuid = str(uuid).lower()
    with _locked():
        try:
            st = load(strict=True)
        except Unreadable:
            return False
        s = st["sessions"].get(uuid)
        if not s:
            return False
        letter = _machine(st, machine)["letter"]
        if _released_elsewhere(st, letter, uuid, ""):
            return False
        if _homes(st).get(uuid, s.get("machine")) != letter:
            _claims.note("held_id", "seen", machine, _claims.machine_name(st, s.get("machine")), sid=uuid, name=str(s.get("name") or ""), refused=True)
            return False
        s["seen"] = _iso(now); s.pop("gone", None); _machine(st, machine)["seen"] = _iso(now)
        if (by := s.get("by")) and by["token"] != machine:      # another box touched the record without sending its name (_vouch)
            del s["by"]
        _write(STATE, st)
        return True


def checkin(machine: str, sessions: list[dict[str, Any]], facts: dict[str, Any] | None = None, partial: bool = False,
            now: float | None = None, sleeping: Any = None) -> dict[str, Any]:
    """A puller's poll: the machine is alive, and these are the sessions live on it. The list replaces what the server knew
    of that machine unless `partial` (a puller told to serve only some): a session not on it is marked gone and stays as
    last known (its identity; a pane between its /exit and its resume during a recycle comes back under the same id). A session
    the fleet tool's store marks asleep (`sleeping`: no process, its pane stays) is in no poll and is not marked gone for it.
    `sleeping`: the puller's own {transcript uuid: time it went to sleep}. It is taken for rows this machine already holds and
    for no other, and stands until the machine reports the session live or a full poll no longer lists it."""
    now = time.time() if now is None else now
    slept = {str(u).strip().lower(): str(t)[:40] for u, t in sleeping.items() if _ts(t)} if isinstance(sleeping, dict) else {}
    with _locked():
        try:
            st = load(strict=True)
        except Unreadable:
            return {}
        m = _machine(st, machine)
        if not _lv.puller_online(m, now):
            m["online_since"] = _iso(now)
        m["seen"] = m["puller"] = _iso(now)
        for k in ("claude", "gbrain", "platform", "puller_version", "stackshot", "stackshot_version"):   # stackshot: the box's checkout commit (puller 9)
            if (facts or {}).get(k):
                m[k] = str(facts[k])
        if facts and "gbrain" in facts and not facts["gbrain"]:   # the puller says gbrain is not on the box (any more): the old version goes
            m.pop("gbrain", None)
        if isinstance((facts or {}).get("updates"), list):                   # the helper's update attempts (optional; absent leaves the last list)
            m["updates"] = clean_updates(facts["updates"])
        keep = set(); renamed: list[tuple[str, str]] = []; unfollowed: list[str] = []
        for rec in sessions or []:
            s = _upsert(st, m["letter"], rec, "puller", now, renamed, unfollowed, machine=machine)
            if s is not None:
                _vouch(s, machine, rec)
                keep.add(str(rec.get("uuid") or rec.get("sessionId")).lower())
        keep = {u for u in keep if (st["sessions"].get(u) or {}).get("machine") == m["letter"]}
        if not partial:
            for u, s in st["sessions"].items():
                if s.get("machine") == m["letter"] and u not in keep:
                    s.pop("sleeping", None)
                    s.setdefault("gone", _iso(now))      # (_expire, below, lifts it again from a sleeper: no process to poll is no sign it is gone)
        for u, since in slept.items():
            s = st["sessions"].get(u)
            if s and s.get("machine") == m["letter"] and u not in keep:
                s["sleeping"] = since
        _expire(st, now)
        _write(STATE, st); _materialize(st, now); flag_lag(st)
        out = dict(m)
    _follow_renames(renamed)
    _tell_unfollowed(unfollowed)
    return out


# ---------------------------------------------------------------------------- a machine's setup runs and update attempts
# A PC runs its own provisioning (at logon and daily) and reports how the run ended with `client.py setup-result` (POST
# /client/setup-result, the machine's token): the latest result is kept per machine as `setup` {at, ok, step, reason} and
# goes into the view's machine.json, so the board's Machines panel shows a failed run on that machine's column. The helper
# may also report its update attempts (its stackshot checkout's) in the poll's facts as `updates`, a list of {what, from, to, ok,
# at, reason}: kept as the last list reported, and drawn the same way when the latest attempt for a `what` failed.
STEP_MAX, REASON_MAX, UPDATES_MAX = 120, 500, 20


def _short(v: Any, n: int) -> str:
    return " ".join(str(v if v is not None else "").split())[:n]


def setup_result(machine: str, ok: bool, step: str = "", reason: str = "", now: float | None = None) -> dict[str, Any]:
    """A setup run on `machine` ended: ok, or failed at `step` for `reason`. Replaces the machine's last result. → the record.
    Raises ValueError for a failed run with no step: the board must be able to say which step failed."""
    now = time.time() if now is None else now
    step, reason = ("" if ok else _short(step, STEP_MAX)), _short(reason, REASON_MAX)   # a step names what failed: an ok run has none
    if not ok and not step:
        raise ValueError("a failed run names the step that failed (step)")
    rec = {"at": _iso(now), "ok": bool(ok), "step": step, "reason": reason}
    with _locked():
        st = load(strict=True); m = _machine(st, machine)
        m["setup"] = rec
        _write(STATE, st); _materialize(st, now)
    return dict(rec)


def clean_updates(rows: list[Any]) -> list[dict[str, Any]]:
    """The poll's facts.updates as the server keeps it: dicts only, the known fields, short strings, the last UPDATES_MAX."""
    out = []
    for r in rows:
        if not isinstance(r, dict) or not str(r.get("what") or "").strip():
            continue
        at = r.get("at")
        out.append({"what": _short(r.get("what"), 60), "from": _short(r.get("from"), 60), "to": _short(r.get("to"), 60),
                    "ok": r["ok"] if isinstance(r.get("ok"), bool) else None, "at": at if isinstance(at, (int, float)) and not isinstance(at, bool) else _short(at, 40),
                    "reason": _short(r.get("reason"), REASON_MAX)})
    return out[-UPDATES_MAX:]


def flag_lag(st: dict[str, Any] | None = None) -> bool:
    """Bring LAG_FLAG up to date with puller_lag(): rewritten only when its lines change (a poll that changes nothing leaves the
    file alone, so the path unit fires once per change), kept as an empty file when every box is current. True when it was
    written. Never raises: a flag that cannot be written leaves the fleet tool's own tick to find the box."""
    try:
        body = "".join(f"{h} {r} {c}\n" for h, r, c in puller_lag(st))
        try: old = LAG_FLAG.read_text()
        except OSError: old = None
        if old == body: return False
        tmp = LAG_FLAG.with_suffix(".tmp"); tmp.write_text(body); os.replace(tmp, LAG_FLAG)
        return True
    except Exception:
        return False


def _open_owners() -> set[str] | None:
    """The owners of the open board items, as stored (a transcript uuid or a pane name) and by owner_name, from the items
    store the server already keeps (anchors.items, imported here so this module stays free of the server side; anchors
    imports config alone). None when the store cannot be read: then nothing is pruned."""
    try:
        from stackshot.anchors import anchors
        out: set[str] = set()
        for t in anchors.items():
            if str(t.get("status") or "") not in _OPEN:
                continue
            m = meta_of(t)
            out.update(str(o) for o in (m.get("owner"), t.get("owner"), m.get("owner_name")) if o)
        from stackshot.fleet import sessions_registry as _sr                                   # an owner stored as a permanent id keeps the fleet rows of its transcripts and names
        for o in [x for x in out if _sr.is_perm_id(x)]:
            out.update(_sr.transcripts(o)); out.update(_sr.names_of(o))
        return out
    except Exception:
        return None


def _expire(st: dict[str, Any], now: float) -> None:
    """Presence expires, identity stays. A session on a machine with no puller behind it (hooks only) with no sign of life
    for TTL is marked gone, like one its puller stopped reporting (checkin). Once an hour, a record gone longer than
    HORIZON is forgotten — unless an open board item names it as owner, by uuid or by name, because the board must still
    draw that owner. A session the fleet tool's store marks asleep (`sleeping_sessions`) is neither marked gone nor forgotten: it
    stays present until the mark goes."""
    live = {m["letter"] for m in st["machines"].values() if _lv.puller_online(m, now)}
    asleep = sleeping_sessions(st)
    for u, s in st["sessions"].items():
        if u in asleep:                       # asleep, not gone: never expired while the store marks it, and a stamp set before the mark was read is lifted; when the mark goes, the normal rules start from that moment
            s.pop("gone", None); s["seen"] = _iso(now)      # its sign of life is the mark itself: `seen` follows it, so a hook-only sleeper that wakes or loses its mark starts its TTL from that moment
        elif s.get("machine") not in live and not s.get("gone") and _lv.hook_session_expired(s.get("seen"), now):
            s["gone"] = _iso(now)
    if now - _ts(st.get("pruned")) < PRUNE_EVERY:
        return
    st["pruned"] = _iso(now)
    old = [u for u, s in st["sessions"].items() if s.get("gone") and _lv.past_horizon(s["gone"], now)]
    owners = _open_owners() if old else set()
    if owners is None:
        return
    for u in old:
        s = st["sessions"][u]
        if u not in owners and not ({s.get("name"), s.get("previous_name")} & owners):
            del st["sessions"][u]


def sessions_on(machine: str) -> dict[str, dict[str, Any]]:
    """uuid → record of the sessions the server holds for that machine (the inbox asks which keys a puller may be handed)."""
    st = load(); m = st["machines"].get(machine)
    if not m:
        return {}
    home = sleeper_homes(st, sleeping_sessions(st))
    return {u: ({**s, "machine": home[u]} if u in home else s) for u, s in st["sessions"].items() if home.get(u, s.get("machine")) == m["letter"]}


_HOME_WARNED: set[str] = set()                                           # the reasons already logged by sleeper_homes: each once, not at every read


def _home_note(why: str) -> str:
    if why not in _HOME_WARNED:
        _HOME_WARNED.add(why); log.info("%s", why)
    return ""


def _agents_letter(st: dict[str, Any], gone: frozenset[str]) -> str:
    """The letter of the machine of the view that the agents run on: [agents_box] ssh (a host word is already resolved by config.get; `user@` and the domain are left off, as fleet.py compares names),
    matched against the machines' own names and fleet names and the fleet names table. "" (and one line in the log) when none is set, when it names no machine of the view, or when that machine is itself retired."""
    h = str(_cfg.get("agents_box", "ssh") or "").strip()
    if not h or h.startswith("-") or any(c.isspace() for c in h):
        return _home_note("sleepers on a retired box stay as they are: [agents_box] ssh names no machine to attribute them to")
    key = _flt._hkey(h.rsplit("@", 1)[-1])
    letters = {m["letter"] for m in st["machines"].values()}
    hit = {m["letter"] for name, m in st["machines"].items() if key in (_flt._hkey(name), _flt._hkey(m.get("fleet")))}
    hit |= {lt for k, (fl_name, lt) in names_table().items() if key in (_flt._hkey(k), _flt._hkey(fl_name))} & letters
    if len(hit) != 1:
        return _home_note(f"sleepers on a retired box stay as they are: [agents_box] ssh {h!r} names {'no' if not hit else 'more than one'} machine of the view")
    (letter,) = hit
    if letter in gone:
        return _home_note(f"sleepers on a retired box stay as they are: the machine [agents_box] ssh names ({letter}) is retired itself")
    return letter


def sleeper_homes(st: dict[str, Any], asleep: dict[str, str]) -> dict[str, str]:
    """uuid → the letter a session row is read under, for each row that must be read under another letter than the one it is stored with: the fleet tool marks it asleep (`asleep`, sleeping_sessions) while
    its stored machine is retired (`fleet.not_drawn`). No puller reports a sleeper, so it keeps the letter of the last box that did, for ever; the fleet tool says it sleeps where the agents are now, so it is read
    as the agents' machine's (`_agents_letter`). Read-time only: the stored record is not changed, so a report from a puller or a hook later still moves the row (`_upsert`) and a mark that goes ends
    the attribution at once. Nothing else moves: a running session on a retired letter, a row with no mark, a sleeper on a letter that is not retired; and with no agents' machine to name, nothing at all."""
    gone = _flt.not_drawn()
    if not gone or not asleep:
        return {}
    rows = [u for u, s in st["sessions"].items() if s.get("machine") in gone and u.strip().lower() in asleep and not _lv.sleeping(s)]
    if not rows:
        return {}
    to = _agents_letter(st, gone)
    return dict.fromkeys(rows, to) if to else {}


# ---------------------------------------------------------------------------- session links, from the fleet tool
_LINKS: dict[str, Any] = {"dir": None, "sig": None, "map": {}, "sleep": {}, "sleep_name": {}, "sleep_by": {}}           # the last read of the fleet tool's store, kept while no file in it changes
_LINKS_WARNED: list[str] = [""]                                          # the problem last logged, so it is logged once and again only when it changes


LINKS_FILES = ("*/sessions.json", "*/session-registry.json")           # what the store holds that is read here (and by sessions_registry.py)


def _links_path() -> Path | None:
    v = _cfg.get("client", "session_links")
    v = SESSION_LINKS_DEFAULT if v is None else str(v).strip()
    return Path(os.path.expanduser(v)) if v else None


def _links_dir() -> Path | None:
    """[client] session_links, read at use (a reload is live): None when it is set empty (no links at all). With [agents_box] ssh set the store is on that box and this is
    the local copy of its two files per machine (core/agentbox.py), one ssh call for both readers (this module's links and sessions_registry.py's registry). The copy is kept
    when the box stops answering (a name that stopped resolving would read as no session), and `require_links_copy` is the test of a check that must not go by an old one."""
    p = _links_path()
    return _ab.mirror_dir(p, LINKS_FILES, keep=True) if p is not None else None


def require_links_copy(answering: bool = False) -> None:
    """With [agents_box] ssh set: raise `agentbox.BoxError` when the copy of the session store and registry was never made, or is older than `[agents_box] registry_max_age` (a check of someone's words
    that resolves a session by name must refuse then, not go on with nothing). `answering`: the box must answer now as well (for a name that resolved to no transcript: a copy that stands in for a silent box
    may lack the session). Nothing without that setting, or with the store set empty."""
    p = _links_path()
    if p is not None:
        _ab.require_copy(p, LINKS_FILES, what="the session registry", answering=answering)


def _links_warn(msg: str) -> None:
    if msg and msg != _LINKS_WARNED[0]:
        log.info("session links: %s", msg)
    _LINKS_WARNED[0] = msg


def session_links() -> dict[str, str]:
    """transcript uuid → link, from the fleet tool's store (<session_links>/<letter>/sessions.json, {uuid: {name, url, …}}):
    only rows whose url is an http(s) address (it becomes an href on the board: anything else is skipped and logged once, so
    every reader gets clean links). Keys are lowercased; look one up lowercased. Read again only when a file there changes
    (path, inode, mtime, size); a missing or unreadable store, or file, is logged once and gives no links from it. Never
    raises."""
    d = _links_dir()
    if d is None:
        _LINKS.update(dir=None, sig=None, map={}, sleep={}, sleep_name={}, sleep_by={}); _links_warn(""); return {}
    try:
        files = sorted(p for p in d.glob("*/sessions.json") if len(p.parent.name) == 1)
        sig = tuple((str(p), st.st_ino, st.st_mtime_ns, st.st_size) for p, st in ((p, p.stat()) for p in files))
    except OSError as e:
        files, sig = [], None; _links_warn(f"{d} not readable ({type(e).__name__}); sessions are named without a link")
    if not sig:
        if sig is not None: _links_warn(f"no <letter>/sessions.json under {d}; sessions are named without a link")
        _LINKS.update(dir=str(d), sig=None, map={}, sleep={}, sleep_name={}, sleep_by={}); return {}
    if _LINKS["dir"] == str(d) and _LINKS["sig"] == sig:
        return _LINKS["map"]
    out: dict[str, str] = {}; zz: dict[str, str] = {}; zn: dict[str, str] = {}; zb: dict[str, set[str]] = {}; bad = []; junk = []
    for p in files:
        try:
            rows = json.load(open(p, encoding="utf-8"))
            if not isinstance(rows, dict): raise ValueError("not an object")
        except Exception:
            bad.append(p.parent.name); continue
        for u, row in rows.items():
            if _lv.sleeping(row):                                      # the fleet tool's mark of a session put to sleep (its process ended, its pane stays): read here, never written
                zz.setdefault(str(u).strip().lower(), _lv.sleeping(row))
                zb.setdefault(str(u).strip().lower(), set()).add(p.parent.name)
                nm = row.get("name") if isinstance(row, dict) else None
                if isinstance(nm, str) and nm.strip():           # the name the fleet tool has for the sleeper now (a rename while it sleeps republishes this row)
                    zn.setdefault(str(u).strip().lower(), nm.strip())
            url = row.get("url") if isinstance(row, dict) else None
            if not isinstance(url, str) or not url.strip():
                continue
            url = url.strip()
            if not url.lower().startswith(("https://", "http://")):   # it lands in an href: a javascript: value or other junk is no link
                junk.append(f"{p.parent.name}/{str(u)[:8]}"); continue
            out.setdefault(str(u).strip().lower(), url)
    _links_warn("; ".join(x for x in (f"unreadable sessions.json under {d} for {', '.join(bad)}, its sessions named without a link" if bad else "",
                                      f"skipped {len(junk)} url(s) that are not http(s) under {d} ({', '.join(junk[:5])}), named without a link" if junk else "") if x))
    _LINKS.update(dir=str(d), sig=sig, map=out, sleep=zz, sleep_name=zn, sleep_by=zb)
    return out


def sleeping_sessions(st: dict[str, Any] | None = None) -> dict[str, str]:
    """transcript uuid (lowercased) → the time it went to sleep (an ISO string), for every session asleep: its process has ended while its pane stays, and a line addressed to it wakes it.
    Two sources: the fleet tool's link store (one file read, never raises), and what the machine that holds a row said in its own poll (`checkin`), honored while that machine is on record.
    Only a non-empty string counts, and a session that wakes has no key. `st`: the state in hand, when it is newer than the file."""
    session_links()
    marks = dict(_LINKS.get("sleep") or {})
    st = load() if st is None else st
    for pin in st.get("released", {}).values():      # the mark the old machine still publishes speaks for a session that left it
        for u in pin["ids"]:
            marks.pop(u, None)
    for u, by in _LINKS["sleep_by"].items():      # likewise a session that moved without a release: only marks from machines it left
        if by <= set(st["sessions"].get(u, {}).get("left", ())):
            marks.pop(u, None)
    letters = {m.get("letter") for m in st["machines"].values()}
    marks.update({u: _lv.sleeping(s) for u, s in st["sessions"].items() if _lv.sleeping(s) and s.get("machine") in letters})
    return marks


def sleeper_names() -> dict[str, str]:
    """transcript uuid (lowercased) → the name the fleet tool's link row gives the session now, for every session `sleeping_sessions` lists (a row with no name has no key). A sleeper is in no puller's poll, so the server's own
    record keeps the name it had when it went to sleep; a rename made while it sleeps changes the link row only, and this is how the view learns it. Read with the links, never raises."""
    session_links()
    return dict(_LINKS.get("sleep_name") or {})


# ---------------------------------------------------------------------------- the view every reader uses
_VOLATILE = ("checked",)


def _same(old: dict[str, Any], new: dict[str, Any], rows: bool) -> bool:
    """Equal but for the times: a check-in alone must not look like a change of fact."""
    def strip(d):
        if rows:
            return {k: {x: y for x, y in v.items() if x != "seen"} for k, v in d.items() if isinstance(v, dict)}
        return {k: v for k, v in d.items() if k not in _VOLATILE}
    return strip(old) == strip(new)


def _view(st: dict[str, Any], now: float) -> dict[str, tuple[dict[str, Any], dict[str, Any]]]:
    operator = str(_cfg.get("fleet", "operator_session") or "")        # the one way to name the operator session
    out: dict[str, tuple[dict[str, Any], dict[str, Any]]] = {}
    links = session_links()
    asleep = sleeping_sessions(st); sleep_name = sleeper_names()
    home = sleeper_homes(st, asleep)                      # a sleeper stored under a retired box's letter is read under the agents' machine's
    for name, m in sorted(st["machines"].items(), key=lambda kv: _checked_in(kv[1])):      # one card per letter: the record that checked in last is written last
        L = m["letter"]; on = _lv.puller_online(m, now)
        rows = {}
        for u, s in st["sessions"].items():               # the puller's list, and what the hooks registered: the machine's truth
            if home.get(u, s.get("machine")) != L:
                continue
            r = {k: s[k] for k in ("name", "seen", "machine", "previous_name", "renamed_at", "status", "gone", "stopped") if s.get(k) is not None}
            r.setdefault("name", "")
            if u in home:
                r["machine"] = L
            if u.strip().lower() in asleep:                   # asleep: present, never gone (a stamp left from before the mark was read is not shown), with the time it went to sleep
                r.pop("gone", None); r["sleeping"] = asleep[u.strip().lower()]
                nm = None if _lv.sleeping(s) else sleep_name.get(u.strip().lower())        # renamed while it slept: the link row has the name it has now, the server's record the one it went to sleep under
                if nm and nm != r["name"]:
                    if r["name"]:
                        r["previous_name"] = r["name"]
                    r["name"] = nm
            r["url"] = links.get(u.strip().lower(), "")       # the fleet tool's link (the map's keys are lowercased) for this transcript id, whatever the bridge does; none → the plain name
            rows[u] = r
        mj: dict[str, Any] = {"letter": L, "fleet": _flt.current_name(m.get("fleet") or name), "claude": m.get("claude") or "", "master": "", "master_session": "",
                              "checked": m.get("seen") or _iso(now)}
        if m.get("puller"):
            mj["online"] = {"ok": on, "since": m.get("online_since") if on else m["puller"]}
        for k in ("setup", "updates", "stackshot", "stackshot_version", "gbrain"):       # the last setup run, update attempts (setup_result, checkin), the box's checkout commit and its gbrain version, when reported
            if m.get(k):
                mj[k] = m[k]
        if operator:                                      # the running session of that name first (or of its permanent id: a rename keeps the operator the same session)
            op_id = _sr.resolve(operator)
            is_op = lambda n, u: n == operator or bool(op_id and op_id in (_sr.resolve(n), _sr.resolve(u)))      # else the one gone most recently
            hit = next((u for u, s in sorted(rows.items(), key=lambda kv: (1 if kv[1].get("gone") else 0, -_ts(kv[1].get("gone")))) if is_op(s.get("name"), u)), "")
            if hit:
                mj["master"] = operator; mj["master_session"] = hit
        mj["source"] = "client"
        out[L] = (mj, rows)
    return out


def _materialize(st: dict[str, Any], now: float) -> bool:
    changed = False
    view = _view(st, now)
    for L, (mj, rows) in view.items():
        for fname, new, is_rows in (("machine.json", mj, False), ("sessions.json", rows, True)):
            p = VIEW / L / fname
            if p.exists() and _same(_read(p), new, is_rows):
                continue
            _write(p, new); changed = True
    if VIEW.is_dir():                                            # a machine that left the view (its record is gone)
        for d in VIEW.iterdir():
            if d.is_dir() and len(d.name) == 1 and d.name not in view:
                for f in d.glob("*.json"):
                    f.unlink()
                d.rmdir(); changed = True
    return changed


def tick(now: float | None = None) -> bool:
    """Bring the view up to date with time passing: a puller that stopped checking in makes its machine offline, a session
    with no sign of life for TTL is marked gone, a record past the horizon that no open item names is forgotten. Called by
    the server on its timer. → True when a fact changed."""
    now = time.time() if now is None else now
    with _locked():
        try:
            st = load(strict=True)
        except Unreadable:
            return False
        _expire(st, now)
        _write(STATE, st)
        return _materialize(st, now)
