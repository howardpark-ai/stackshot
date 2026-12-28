"""boards.py: the boards kept on this machine's disk, so a reader of the board store can look at every board and not only the one its config names.

The main board is the config the process already runs with (`MAIN`, its [paths] store and state). Every other board is a folder of
`[board_create] boards_dir` (`~/.config/stackshot/boards` by default, the folder `stackshot board-create` makes boards in) that holds a `stackshot.toml`:
its name is the folder's name, its store and state are that file's [paths] store and state. A folder that holds no `stackshot.toml` is no board.

`listing()` returns the boards and, beside them, one `(name, why)` for each folder that is a board by its file but cannot be read (an unreadable or broken toml, no
[paths] store, a store that is no readable folder): a reader logs the second list and goes on with the first, so one broken board never stops the others.

A box that only pulls a board's notices (the agents box) holds, for that board, a folder with `puller/stackshot.toml` and no `stackshot.toml`: no store or state to read, but the board's server can be asked. `listing(client_only=True)` also returns such a
folder, as a Board whose `store` and `state` are None; only the release lookup (fleet/client.py released) asks for it, since every other reader of `listing()` needs a store.

`client_config` is the file a call made AS A CLIENT of that board reads its address and token from: the board's `puller/stackshot.toml` when it has one (a box that only
pulls the board's notices, its [client] url and secrets), else its own `stackshot.toml`. The main board's is "" (the process's own config).
Stdlib and core/config.py only, except `address_of` (the roster's name for a board), which reads core/board_addresses.py and core/frontdoor_config.py at its call."""
from __future__ import annotations

import json
import os
import re
import sys
import time
import tomllib
from dataclasses import dataclass, replace
from pathlib import Path

from stackshot.core import board_fields as _bf
from stackshot.core import config as _cfg
from stackshot.core.text import text_or_empty

MAIN = "main"
DEFAULT_BOARDS_DIR = "~/.config/stackshot/boards"      # core/board_create.py DEFAULT_BOARDS_DIR (not imported: that module is the command's)


@dataclass(frozen=True)
class Board:
    name: str
    config: str            # the toml the board runs with; "" for the main board (the config of this process)
    store: Path | None     # [paths] store: items, anchors.json, projects.json (None for a client-only board, see the module text)
    state: Path | None     # [paths] state: the board's anchor-hub folder, inbox, routing log (None for a client-only board)
    client_config: str     # see the module text
    kind: str = "shared"   # [board] kind of its config: "personal" (one owner) or "shared"; a missing or bad value is "shared" (config.kind_of)

    @property
    def main(self) -> bool:
        return self.name == MAIN


def boards_dir_of(doc: dict) -> Path:
    """The boards folder a parsed config names ([board_create] boards_dir, else the default)."""
    bc = doc.get("board_create") if isinstance(doc.get("board_create"), dict) else {}
    return Path(os.path.expanduser(str(bc.get("boards_dir") or DEFAULT_BOARDS_DIR)))


def boards_dir() -> Path:
    return Path(os.path.expanduser(str(_cfg.get("board_create", "boards_dir") or DEFAULT_BOARDS_DIR)))


def main_board() -> Board:
    return Board(MAIN, "", _cfg.path("paths", "store"), _cfg.path("paths", "state"), "", _cfg.board_kind())


def _path(doc: dict, key: str) -> Path | None:
    v = (doc.get("paths") or {}).get(key) if isinstance(doc.get("paths"), dict) else None
    return Path(os.path.expanduser(str(v))) if v else None


def _read(folder: Path) -> Board:
    """The board a folder holds. Raises ValueError (or OSError) saying why it cannot be read."""
    conf = folder / "stackshot.toml"
    try:
        doc = _cfg.read(conf)
    except tomllib.TOMLDecodeError as e:
        raise ValueError(f"stackshot.toml does not parse ({e})") from None
    store, state = _path(doc, "store"), _path(doc, "state")
    if store is None:
        raise ValueError("no [paths] store in its stackshot.toml")
    if state is None:
        raise ValueError("no [paths] state in its stackshot.toml")
    if not store.is_dir() or not os.access(store, os.R_OK | os.X_OK):
        raise ValueError(f"its store {store} is no readable folder")
    pull = folder / "puller" / "stackshot.toml"
    return Board(folder.name, str(conf), store, state, str(pull if pull.is_file() else conf),
                 _cfg.board_kind(doc))      # the same rule as the main board's: a personal board with more than one member is shared


def home_beside() -> Board | None:
    """The home instance as another board's process reads it: the config beside the boards folder, when it has a [frontdoor] table and its store is not this process's. None otherwise."""
    folder = boards_dir().parent
    try:
        if not isinstance(_cfg.read(folder / "stackshot.toml").get("frontdoor"), dict):
            return None
        b = _read(folder)
    except (OSError, ValueError):
        return None
    return None if os.path.realpath(b.store) == os.path.realpath(main_board().store) else replace(b, name=MAIN)


def _client_only(folder: Path) -> Board | None:
    """The board of a folder that has `puller/stackshot.toml` and no `stackshot.toml`, else None."""
    pull = folder / "puller" / "stackshot.toml"
    if (folder / "stackshot.toml").is_file() or not pull.is_file():
        return None
    return Board(folder.name, "", None, None, str(pull))


def readable_in(folder: Path, client_only: bool = False) -> tuple[list[Board], list[tuple[str, str]]]:
    """(the boards of `folder` that can be read, by name; (name, why) of each that cannot). The main board is not among them.
    With `client_only`, a folder that holds only `puller/stackshot.toml` is listed too, as a board with no store or state (see the module text)."""
    out, skipped = [], []
    try:
        folders = sorted(folder.iterdir())
    except OSError:
        return out, skipped          # no boards folder
    for d in folders:
        if d.name == MAIN:
            continue
        try:                         # one folder that cannot be looked into is skipped by name; the others are still read
            if not d.is_dir():
                continue
            try:
                (d / "stackshot.toml").stat()      # raises for a folder with no search permission, on every Python
            except FileNotFoundError:
                pass
            if not ((d / "stackshot.toml").is_file() or (client_only and _client_only(d))):
                continue
            out.append(_client_only(d) or _read(d))
        except (OSError, ValueError) as e:
            skipped.append((d.name, str(e)[:160]))
    return out, skipped


def listing(client_only: bool = False) -> tuple[list[Board], list[tuple[str, str]]]:
    """(the main board and every other board of boards_dir, in that order and the others by name; (name, why) of each board folder that cannot be read). A board whose store is the main board's is the main board and is not listed twice.
    With `client_only`, a folder that holds only `puller/stackshot.toml` is listed too, as a board with no store or state (see the module text)."""
    main = main_board()
    found, skipped = readable_in(boards_dir(), client_only)
    return [main] + [b for b in found if b.store is None or os.path.realpath(b.store) != os.path.realpath(main.store)], skipped


def runner_unit_wanted(config: str) -> bool:
    """Whether a board's config asks for its minute runner as a unit: [runner] process is "unit", or not set (the default). Any other value reads as "inline" (config.runner_process), where the server runs the runner itself."""
    try:
        doc = _cfg.read(Path(config))
    except (OSError, ValueError):
        return False
    r = doc.get("runner")
    v = str((r.get("process") if isinstance(r, dict) else "") or "").strip().lower()
    return v in ("", "unit")


def board_units() -> tuple[list[tuple[str, str, str, str]], list[tuple[str, str]]]:
    """([(board, kind, unit file name, config the unit runs with)], skipped) for every board other than the main one that listing() finds: a board with a `stackshot.toml` that asks for its runner as a unit
    has `stackshot-minute-<board>.service` ("minute", its own config); a board with a `puller/stackshot.toml` has `stackshot-puller-<board>.service` ("puller", that file). install.sh renders exactly these, and
    tools/unit_freshness.py looks for exactly these, so a board added to the boards folder gets its units and a missing one is noticed. `skipped` is listing()'s (a board that cannot be read gets none)."""
    found, skipped = listing(client_only=True)
    rows: list[tuple[str, str, str, str]] = []
    for b in found:
        if b.main:
            continue
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]*", b.name):
            skipped.append((b.name, "its folder name cannot be part of a unit name"))
            continue
        if b.config and runner_unit_wanted(b.config):
            rows.append((b.name, "minute", f"stackshot-minute-{b.name}.service", b.config))
        if b.client_config and Path(b.client_config).parent.name == "puller":
            rows.append((b.name, "puller", f"stackshot-puller-{b.name}.service", b.client_config))
    return rows, skipped


RECORD_FILE = "project-record.json"     # projects/project_registry.py record_path(): not imported, that module is above this one
RECORD_SECTION = "projects"             # ...and its SECTION: {project key: entry}, an entry's "agents" a {agent name: record}


def project_label(key: object, entry: dict) -> str:
    """What a reader calls a project: its `page` (a path such as `projects/alpha`, a trailing `.md` stripped; none when it is a link or holds a space), else its `name`, else the section key (a permanent id)."""
    page = entry.get("page")
    if isinstance(page, str):
        page = page.strip()
        if page and "://" not in page and not any(c.isspace() for c in page):
            return page.removesuffix(".md") or str(key)
    name = entry.get("name")
    return name.strip() if isinstance(name, str) and name.strip() else str(key)


def agent_boards(boards: list[Board], unreadable: list[tuple[str, str]] | None = None, pending: bool = False) -> dict[str, list[tuple[str, str]]]:
    """{agent name: [(board name, project label), ...]} (the label is `project_label`) for each agent on the `agents` map of a project of the record of any of `boards`, in the order of `boards`.
    An agent belongs to exactly one board, so a name with more than one distinct board is the case a reader reports. A board with no store or no record file holds no agents; a record that cannot be
    read (not JSON, not an object, a read error) is left out and added to `unreadable` as (board name, why) when that list is given. A project with no `agents` key is fine, and a project whose `status` is `archived` (any case) is skipped.
    `pending`: the record's pending agents (registered, their page line still owed) count too, except those of an archived entry: a pending row is folded into its project's agents later."""
    out: dict[str, list[tuple[str, str]]] = {}
    for b in boards:
        if b.store is None:
            continue
        try:
            doc = json.loads((b.store / RECORD_FILE).read_text(encoding="utf-8"))
            sec = doc.get(RECORD_SECTION, {})
            if not isinstance(sec, dict):
                raise ValueError(f"{RECORD_SECTION} is not an object")
        except FileNotFoundError:
            continue
        except (OSError, ValueError, AttributeError) as e:
            if unreadable is not None:
                unreadable.append((b.name, (getattr(e, "strerror", None) or str(e) or type(e).__name__)[:120]))
            continue
        for key, entry in sec.items():
            if isinstance(entry, dict) and str(entry.get("status", "")).strip().lower() == "archived":
                continue
            agents = entry.get("agents") if isinstance(entry, dict) else None
            for name in agents if isinstance(agents, dict) else []:
                if isinstance(name, str) and name:
                    out.setdefault(name, []).append((b.name, project_label(key, entry)))
        waiting, ids = (doc.get("pending_agents"), doc.get("ids")) if pending else (None, None)
        for pid, rows in waiting.items() if isinstance(waiting, dict) else []:
            entry = sec.get(pid)
            if not isinstance(rows, dict) or (isinstance(entry, dict) and str(entry.get("status", "")).strip().lower() == "archived"):
                continue
            label = project_label(pid, entry if isinstance(entry, dict) else {"page": ids.get(pid) if isinstance(ids, dict) else None})
            for name in rows:
                if name:
                    out.setdefault(name, []).append((b.name, label))
    return out


ROLES_FILE = "roles-own.json"   # projects/project_registry.py ROLES_OWN: not imported, that module is above this one. Each board's own entries, never the merged roles.json (a merged file read back would keep a dropped name alive across boards)
ROLES_MAX_AGE = 3600            # seconds: a board's file not rewritten for longer is a retired board's, and adds nothing (its server rewrites it at least every ROLES_EVERY)


def _runs_no_agent(config: str) -> bool:
    """Whether a board's config says `[board] agents = false` (`board-create --no-agent`): such a board publishes no per-agent file, so none is read and none is missed. A config that cannot be read says nothing."""
    try:
        t = _cfg.read(Path(config)).get("board") if config else None
    except (OSError, ValueError):
        return False
    return isinstance(t, dict) and t.get("agents") is False


def main_state_board() -> Board | None:
    """The board `[board_create] main_state` names (the state folder of a board this one has no folder for, read by path for its `roles-own.json` only), named by that folder's parent, or None when the key
    is unset, the folder is this process's own state folder, or it does not exist."""
    raw = _cfg.get("board_create", "main_state")
    if not isinstance(raw, str) or not raw.strip():
        return None
    folder = Path(os.path.expanduser(raw.strip()))
    own = main_board().state
    if not folder.is_dir() or (own is not None and os.path.realpath(folder) == os.path.realpath(own)):
        return None
    return Board(Path(os.path.realpath(folder)).parent.name or "state", "", None, folder, "")


def address_of(board_id: str) -> str:
    """The name a board goes by in its web address and in a call's `board` argument (core/board_addresses.py: the entry of the addresses file beside the members file, else the `address` of its
    `[[frontdoor.backends]]` table), "" when none is stored or the config names no members file. The members file is `[behind_frontdoor] members_file`, else `[board_create] members_file`: the
    one file every board of the machine reads. Never raises."""
    try:
        from stackshot.core import board_addresses as _addr
        from stackshot.core import board_names as _names
        mf = ""
        for table in ("behind_frontdoor", "board_create"):
            v = _cfg.get(table, "members_file")
            if isinstance(v, str) and v.strip():
                mf = v.strip()
                break
        got = _addr.stored(mf).get(board_id, "") if mf else ""
        if not got:
            from stackshot.core import frontdoor_config as _fc
            got = next((b.address for b in _fc.parse()[0].backends if b.name == board_id and b.kind == "board" and b.address), "")
        return got if got and not _names.valid(got) else ""
    except Exception:  # noqa: BLE001
        return ""


def roster_name_of(b: Board, home: Board | None = None) -> str:
    """The one name the roster (core/roster.py) gives a board: its address (`address_of`), else the name `board_name_of` gives (its `[behind_frontdoor] board_name`, else its folder). `home` is the
    `main_state_board()` of the caller: it is the main board (MAIN), so it takes the address of MAIN, and with none stored the name `board_name_of` gives it (as before). Only the roster reads this;
    `board_name_of` and `main_state_board` themselves are not changed, so what live_holder and the other readers see stays as it was."""
    if home is not None and b is home:
        return address_of(MAIN) or board_name_of(b)
    own = board_name_of(b)
    return address_of(own) or own


def other_roles(now: float | None = None) -> tuple[dict[str, dict], dict[str, str]]:
    """({session name: roles entry}, {session name: permanent id}) read from the `roles-own.json` of each other board of `listing()`, then the one `[board_create] main_state` names (the files their servers keep in their own state folders), the earlier board
    of the listing first where two hold a name. Only the `sessions` and `ids` maps are read, never an item or a record. A board with no state folder, no file, one last modified over `ROLES_MAX_AGE` before `now`, or one that is not JSON with an object
    `sessions` adds nothing, and an entry that is not an object with a string `role` is left out: this never raises, and one broken board never stops the others."""
    sessions: dict[str, dict] = {}
    ids: dict[str, str] = {}
    try:
        boards = listing()[0]
    except OSError:
        return sessions, ids
    now = time.time() if now is None else now
    extra = main_state_board()
    for b in [x for x in boards if not x.main] + ([extra] if extra else []):     # the extra board last: an earlier board wins a name, and this board's own entry wins over all
        if b.state is None:
            continue
        try:
            f = b.state / ROLES_FILE
            if now - f.stat().st_mtime > ROLES_MAX_AGE:
                continue
            doc = json.loads(f.read_text(encoding="utf-8"))
            got, gid = doc["sessions"], doc.get("ids") or {}
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            continue
        if not isinstance(got, dict):
            continue
        for name, entry in got.items():
            if name in sessions or not isinstance(name, str) or not isinstance(entry, dict) or not isinstance(entry.get("role"), str):
                continue
            sessions[name] = entry
            if isinstance(gid, dict) and isinstance(gid.get(name), str):
                ids[name] = gid[name]
    return sessions, ids


def other_roles_by_board(now: float | None = None, unreadable: list[tuple[str, str]] | None = None) -> dict[str, dict[str, dict]]:
    """{board name: {session name: roles entry}} read from the same `roles-own.json` files, under the same rules, as `other_roles`, but kept apart per board (the roster needs the board of each name; `other_roles`
    merges them and forgets it). Boards in the order of `other_roles` (the `[board_create] main_state` one named by its state folder's parent, last); a board whose file adds nothing has no key. Nothing reads this in S1
    but the roster's publisher and report; `other_roles` itself is untouched. A board is named as the roster names it (`roster_name_of`: its address, the main board's for the `main_state` one). Never raises.
    Each board whose agents could not be read (a broken board folder; a `main_state` folder that is not there; a file that is missing, over `ROLES_MAX_AGE` old, malformed or lists sessions of which none has a
    `role`) is added to `unreadable` as (board name, why) when that list is given. An empty `sessions` is what a board with no agents publishes, so it is not. A board marked `[board] agents = false` is not read."""
    out: dict[str, dict[str, dict]] = {}
    unread = [] if unreadable is None else unreadable
    try:
        boards, skipped = listing()
    except OSError as e:
        unread.append(("(all)", str(e)[:160]))
        return out
    unread.extend(skipped)
    now = time.time() if now is None else now
    extra = main_state_board()
    raw = _cfg.get("board_create", "main_state")
    if extra is None and isinstance(raw, str) and raw.strip():     # None also when it is this board's own folder, which is there
        folder = Path(os.path.expanduser(raw.strip()))
        if not folder.is_dir():
            unread.append((Path(os.path.realpath(folder)).parent.name or "state", "[board_create] main_state names no folder"))
    for b in [x for x in boards if not x.main] + ([extra] if extra else []):
        if b.state is None:
            continue
        if _runs_no_agent(b.config):
            continue
        try:
            f = b.state / ROLES_FILE
            if now - f.stat().st_mtime > ROLES_MAX_AGE:
                unread.append((b.name, f"{ROLES_FILE} is over {ROLES_MAX_AGE} s old"))
                continue
            got = json.loads(f.read_text(encoding="utf-8"))["sessions"]
            if not isinstance(got, dict):
                raise TypeError("sessions is not an object")
        except (OSError, ValueError, KeyError, TypeError, AttributeError) as e:
            unread.append((b.name, f"{ROLES_FILE}: {e!r}"[:160]))
            continue
        mine = {n: e for n, e in got.items() if isinstance(n, str) and isinstance(e, dict) and isinstance(e.get("role"), str)}
        if mine:
            out.setdefault(roster_name_of(b, extra), {}).update(mine)
        elif got:
            unread.append((b.name, f"{ROLES_FILE}: no session has a role"))
    return out


ROSTER_FILE = "roster.json"     # projects/project_registry.py ROSTER: not imported, that module is above this one


def other_rosters(now: float | None = None) -> tuple[dict[str, dict], bool]:
    """({agent name: its entry}, whole) from the `roster.json` each other board's server keeps in its state folder, the boards and their order as in `other_roles`, the earlier one first where two hold a name.
    Only a board's own agents are taken (an entry whose `board` is the file's), and only those on a project. `whole` is False when some other board's roster could not be read (a broken board folder, a
    `main_state` folder that is not there, a file that is missing, over `ROLES_MAX_AGE` old or malformed): an agent found in none of them may be that board's. A board marked `[board] agents = false` is not read. Never raises."""
    out: dict[str, dict] = {}
    try:
        boards, skipped = listing()
        extra = main_state_board()
    except OSError:
        return out, False
    raw = _cfg.get("board_create", "main_state")
    whole = not skipped and not (extra is None and isinstance(raw, str) and raw.strip() and not Path(os.path.expanduser(raw.strip())).is_dir())
    now = time.time() if now is None else now
    for b in [x for x in boards if not x.main] + ([extra] if extra else []):
        if b.state is None or _runs_no_agent(b.config):
            continue
        try:
            f = b.state / ROSTER_FILE
            if now - f.stat().st_mtime > ROLES_MAX_AGE:
                whole = False
                continue
            doc = json.loads(f.read_text(encoding="utf-8"))
            for name, e in doc["agents"].items():
                if e["board"] == doc["board"] and e["projects"]:
                    out.setdefault(name, e)
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            whole = False
    return out, whole


def other_records_by_board(unreadable: list[tuple[str, str]] | None = None) -> dict[str, dict[str, dict]]:
    """{board name: {permanent id: {"page": page key, "status": word, "roles": {agent name: "lead" or "builder"}}}} read from the `project-record.json` of each other board of `listing()` and of the `[board_create] main_state` board (its state folder
    names it; its store is read from the config beside the boards folder when that config's [paths] state is the same folder, as the job alert's lookup does; else its records are not read). Only the `page`,
    the `status` and the stored lead and builder roles of each entry are kept (`roles` only where there is one): the roster needs which board holds a live record of which page and who leads and builds it, nothing else of the record. A board is named as the roster names it (`roster_name_of`). A board with no
    store or no record file adds nothing; one whose file cannot be read is added to `unreadable` as (board name, why) when that list is given. Never raises."""
    out: dict[str, dict[str, dict]] = {}
    try:
        boards = listing()[0]
        extra = main_state_board()
    except OSError:
        return out
    todo: list[tuple[str, Path | None]] = [(roster_name_of(b, extra), b.store) for b in boards if not b.main]
    if extra is not None:
        store = None
        try:
            beside = _read(boards_dir().parent)
            if beside.state is not None and extra.state is not None and os.path.realpath(beside.state) == os.path.realpath(extra.state):
                store = beside.store
        except (OSError, ValueError):
            pass
        todo.append((roster_name_of(extra, extra), store))
    for name, store in todo:
        if store is None:
            continue
        try:
            sec = json.loads((store / RECORD_FILE).read_text(encoding="utf-8")).get(RECORD_SECTION, {})
            if not isinstance(sec, dict):
                raise ValueError(f"{RECORD_SECTION} is not an object")
        except FileNotFoundError:
            continue
        except (OSError, ValueError, AttributeError) as e:
            if unreadable is not None:
                unreadable.append((name, f"{RECORD_FILE}: {getattr(e, 'strerror', None) or str(e) or type(e).__name__}"[:160]))
            continue
        got = {str(k): {"page": str(e.get("page") or ""), "status": str(e.get("status") or ""), **_stored_roles(e.get("agents"))} for k, e in sec.items() if isinstance(e, dict)}
        if got:
            out.setdefault(name, {}).update(got)
    return out


def _stored_roles(agents: object) -> dict[str, dict[str, str]]:
    """{"roles": {name: "lead" or "builder"}} of a record entry's `agents` map, {} when it stores neither."""
    got = {str(n): a["role"] for n, a in agents.items() if isinstance(a, dict) and a.get("role") in ("lead", "builder")} if isinstance(agents, dict) else {}
    return {"roles": got} if got else {}


PROJECTS_FILE = "projects-own.json"   # projects/projects.py sync(): this board's own published entries, none merged in (the same reason as ROLES_FILE)


def other_projects(now: float | None = None, unread: list[tuple[str, str]] | None = None) -> list[dict]:
    """The project entries ({id, key, ...} as `projects.json` holds them) read from the `projects-own.json` of each other board of `listing()`, then the one `[board_create] main_state` names,
    in that order (the caller lets an earlier entry win a key). Only the `projects` map is read. A board with no state folder, no file, one last modified over `ROLES_MAX_AGE` seconds ago
    (a retired board's), one that is not JSON or holds no `projects` object adds nothing (a line to stderr names the malformed ones), and an entry with no string `id` and `key` is left out:
    this never raises, and one broken board never stops the others.
    Each board whose projects could not be read (a broken board folder; a `main_state` folder that is not there; a file that is malformed, over that age, or missing where the board has a page
    registry to publish) is added to `unread` as (board name, why) when that list is given: a caller that says a project does not exist has to know."""
    out: list[dict] = []
    try:
        boards, skipped = listing()
    except OSError as e:
        if unread is not None:
            unread.append(("(all)", str(e)[:160]))
        return out
    now = time.time() if now is None else now
    extra = main_state_board()
    if unread is not None:
        unread.extend(skipped)
        if extra is None:
            raw, own = _cfg.get("board_create", "main_state"), main_board().state
            if isinstance(raw, str) and raw.strip() and not (own is not None and os.path.realpath(os.path.expanduser(raw.strip())) == os.path.realpath(own)):
                unread.append(("main", "the [board_create] main_state folder is not there"))
    others = [x for x in boards if not x.main] + ([extra] if extra else [])
    if not others:
        return out
    for b in others:
        out.extend(_read_projects_own(b, now, unread))
    return out


def _empty_pages(b: Board) -> bool:
    """Whether the board's page registry was read and lists no page. projects.sync writes nothing for such a list, so its published file is missing or stops being refreshed."""
    try:
        return b.store is not None and json.loads((b.store / "projects.json").read_text(encoding="utf-8"))["pages"] == {}
    except (OSError, ValueError, KeyError, TypeError):
        return False


def _read_projects_own(b: Board, now: float, unread: list[tuple[str, str]] | None = None) -> list[dict]:
    def no(why: str) -> list[dict]:
        if unread is not None:
            unread.append((b.name, f"{PROJECTS_FILE}: {why}"[:160]))
        return []
    if b.state is None:
        return []
    f = b.state / PROJECTS_FILE
    try:
        if now - f.stat().st_mtime > ROLES_MAX_AGE:
            return [] if _empty_pages(b) else no(f"over {ROLES_MAX_AGE} s old")
    except FileNotFoundError:      # a board with no page registry, or an empty page list, publishes nothing (projects.sync)
        return [] if b.store is not None and (not (b.store / "projects.json").exists() or _empty_pages(b)) else no("missing")
    except OSError as e:
        return no(e.strerror or type(e).__name__)
    try:
        got = json.loads(f.read_text(encoding="utf-8"))["projects"]
        if not isinstance(got, dict):
            raise TypeError("projects is not an object")
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as e:
        print(f"projects-own.json of board {b.name}: skipped ({e!r})", file=sys.stderr, flush=True)
        return no(type(e).__name__)
    return [e for e in got.values() if isinstance(e, dict) and isinstance(e.get("id"), str) and isinstance(e.get("key"), str)]


def board_name_of(b: Board) -> str:
    """The name a board goes by in a call's `board` argument: its `[behind_frontdoor] board_name`, else its folder's name (also what a board with no such key is called)."""
    try:
        doc = _cfg.read(Path(b.config)) if b.config else {}
        v = (doc.get("behind_frontdoor") or {}).get("board_name")
        return v.strip() if isinstance(v, str) and v.strip() else b.name
    except (OSError, ValueError, AttributeError):
        return b.name


def live_holders(keys: list[str], now: float | None = None) -> list[tuple[Board, str]]:
    """[(board, project key)] of every OTHER board whose own, not retired project record (`projects-own.json`) holds one of the page keys `keys`, one row per board, in the order of `listing()`. Only the
    board's own record counts, never a page a board reads through from another (a `[[brains]]` read-through) and never a retired entry. A board whose file cannot be read is skipped with a line to stderr
    (it never refuses anything: a reader that finds nobody lets the call through). Never raises."""
    want = {k for k in keys if k}
    if not want:
        return []
    try:
        boards = listing()[0]
    except OSError:
        return []
    now = time.time() if now is None else now
    extra = main_state_board()
    out: list[tuple[Board, str]] = []
    for b in [x for x in boards if not x.main] + ([extra] if extra else []):
        if b.state is None:
            continue
        f = b.state / PROJECTS_FILE
        try:
            if now - f.stat().st_mtime > ROLES_MAX_AGE:
                continue
            got = json.loads(f.read_text(encoding="utf-8"))["projects"]
            if not isinstance(got, dict):
                raise TypeError("projects is not an object")
        except FileNotFoundError:
            continue
        except (OSError, ValueError, KeyError, TypeError, AttributeError) as e:
            print(f"projects-own.json of board {b.name}: not read for the project check, the call goes through ({e!r})", file=sys.stderr, flush=True)
            continue
        for e in got.values():
            if isinstance(e, dict) and isinstance(e.get("key"), str) and e["key"] in want and not e.get("retired"):
                out.append((b, e["key"]))
                break
    return out


def live_holder(keys: list[str], now: float | None = None) -> tuple[str, str] | None:
    """(board name, project key) of the first OTHER board that holds one of the page keys `keys` on its own live record (see `live_holders`), else None. Never raises."""
    got = live_holders(keys, now)
    return (board_name_of(got[0][0]), got[0][1]) if got else None


def store_of_config(config: str) -> Path | None:
    """The `[paths] store` of the board whose stackshot.toml is `config`, or None when the file cannot be read or names none. Never raises."""
    try:
        v = (_cfg.read(Path(config)).get("paths") or {}).get("store")
        return Path(os.path.expanduser(str(v))) if v else None
    except (OSError, ValueError, AttributeError):
        return None


def other_board_of(name: str, skip_stores: tuple[Path, ...] = ()) -> tuple[str, str] | None:
    """(board name, project label) of the project of another board that lists the agent `name` (matched without case), as an agent or a pending one, or None. One board per agent: a verb that lists an agent calls this and refuses on a hit.
    The main board (this process's) is not looked at; the home instance is where this process is another board's (`home_beside`). Neither is a board whose store is one of `skip_stores` (the board an agent is being moved off: it still lists the agent until the move's last step). An archived project and an agent retired from its map are not listed (see `agent_boards`), and a name that board's roles-own.json keeps only as the old name of
    a renamed session (`renamed_to`) is none either. Never raises: a board that cannot be read lists nobody."""
    try:
        others = [b for b in listing()[0] if not b.main]
    except OSError:
        return None
    home = home_beside()                        # another board's process: the home instance's agents are on a board too
    others += [home] if home else []
    want = name.casefold()
    skip = {os.path.realpath(p) for p in skip_stores}
    for b in others:
        if b.store is not None and os.path.realpath(b.store) in skip:
            continue
        for agent, where in agent_boards([b], pending=True).items():
            if agent.casefold() != want:
                continue
            try:
                ent = json.loads((b.state / ROLES_FILE).read_text(encoding="utf-8"))["sessions"].get(agent) if b.state else None
            except (OSError, ValueError, KeyError, TypeError, AttributeError):
                ent = None
            if isinstance(ent, dict) and ent.get("renamed_to"):
                continue
            return b.name, where[0][1]
    return None


def stored_fronts() -> set[str]:
    """The front each other board's record writes (board_fields.stored_front), case-folded. Never raises: a board that cannot be read names none."""
    try:
        others = [b for b in listing()[0] if not b.main]
    except OSError:
        return set()
    home = home_beside()
    return {_bf.stored_front(b.store / RECORD_FILE).casefold() for b in (*others, *([home] if home else [])) if b.store is not None} - {""}


def unread_others(now: float | None = None) -> list[tuple[str, str]]:
    """[(what, why)] of each file of another board that is there and cannot be read: a board's folder or config, the home instance's, a project record, a `roles-own.json`. The
    readers above pass over such a file, which a caller that hands out a name may not. A missing file is none, and so is the `roles-own.json` a retired board left (over
    ROLES_MAX_AGE). Raises OSError when the boards folder cannot be listed."""
    out: list[tuple[str, str]] = []
    folder = boards_dir()
    try:
        folders = sorted(folder.iterdir())
    except FileNotFoundError:
        folders = []
    for d in folders:
        try:
            os.stat(d / "stackshot.toml")
        except (FileNotFoundError, NotADirectoryError):
            pass
        except OSError as e:
            out.append((d.name, str(e)[:160]))
    boards, skipped = listing()
    out += skipped
    try:
        if isinstance(_cfg.read(folder.parent / "stackshot.toml").get("frontdoor"), dict):
            _read(folder.parent)
    except FileNotFoundError:
        pass
    except (OSError, ValueError) as e:
        out.append((MAIN, str(e)[:160]))
    if home := home_beside():
        agent_boards([home], out)
    other_records_by_board(out)
    now = time.time() if now is None else now
    extra = main_state_board()
    for b in [x for x in boards if not x.main] + ([extra] if extra else []):
        if b.state is None:
            continue
        f = b.state / ROLES_FILE
        try:
            if now - f.stat().st_mtime <= ROLES_MAX_AGE and not isinstance(json.loads(f.read_text(encoding="utf-8"))["sessions"], dict):
                raise TypeError("sessions is not an object")
        except FileNotFoundError:
            continue
        except (OSError, ValueError, KeyError, TypeError) as e:
            out.append((b.name, f"{ROLES_FILE}: {e!r}"[:160]))
    return out


def main_name() -> str:
    """The name this process's board goes by: its own `[behind_frontdoor] board_name` when that is set and is not `main`, else the address of the id `main`. "" when it has neither: the first board's id `main` is no name an agent's name starts with.
    The own name comes first because the boards of one host can share one members file, in which `main` is the first board's address."""
    own = _cfg.get("behind_frontdoor", "board_name")
    own = text_or_empty(own)
    v = own if own not in ("", MAIN) else address_of(MAIN)
    return "" if v in ("", MAIN) else v


def name_exempt() -> set[str]:
    """The agent names (case-folded) that `[board] name_exempt` lists: agents the audit's name convention check leaves out. No key, or a value that is no list of words, is none."""
    v = _cfg.get("board", "name_exempt", default=[])
    return {x.strip().casefold() for x in v if isinstance(x, str) and x.strip()} if isinstance(v, list) else set()


def user_agents(boards: list[Board] | None = None) -> set[str]:
    """The names (case-folded) of the user agents: the `front` field of the record of each personal board (`[board] kind = "personal"`, one owner). Only a personal board's user agent may act across boards;
    every other agent belongs to exactly one. The home instance counts too where `listing()` does not hold it (`home_beside`: another board's own process). A board with no store, no record or no such field gives none. Never raises."""
    try:
        found = listing()[0] if boards is None else boards
    except OSError:
        return set()
    home = home_beside()
    out: set[str] = set()
    for b in [*found, *([home] if home else [])]:
        if b.kind != "personal" or b.store is None:
            continue
        v = _bf.read_file(b.store / RECORD_FILE).get(_bf.FRONT)
        if isinstance(v, str) and v.strip():
            out.add(v.strip().casefold())
    return out


def one_board_refusal(name: str, skip_stores: tuple[Path, ...] = ()) -> str:
    """The refusal text for listing `name` when another board already has it, or "" when it is free. A personal board's user agent (`user_agents`) is never refused: it acts across boards.
    `skip_stores`: see `other_board_of` (only the move of an agent between boards passes it)."""
    hit = other_board_of(name, skip_stores)
    if hit is None or name.strip().casefold() in user_agents():
        return ""
    board, label = hit
    return (f"{name} is already listed on {label} of the board {board}, and an agent belongs to exactly one board (only a personal board's user agent acts across boards): retire it there first "
            f"(`agent-retire` on that board), or pick another name")
