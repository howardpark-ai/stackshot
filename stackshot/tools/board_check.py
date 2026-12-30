"""board_check.py: `stackshot board check NAME|CONFIG [--live]`, the check that a board added after the first one is wired as completely as the first (docs/front-door.md, *Checking a board*).

`board-create` makes a board that starts and answers, with the template's values for everything else. A second board went live that way: English pages, every machine shown as
`a`, no puller reaching it, no minute runner and no audit on its config, template names in [audit], a router that was not logged in, an anchor-hub nobody drained (a board the main instance's anchor-hub serves needs none: `served_by_main`), canvases that
could not be written, a home the all-boards view refused, and pages the main instance's brain read called not a git copy. Each piece below is one of those, found by a probe
afterwards; this reads the board's config as its server does (never a live board's, never writing) and says each missing piece in one line: `FAIL <where>: <what>. Fix: <what to do>`.

Two kinds of probe. The files and the config are read always: a unit check is "installed and pointing at this config" (a unit file, or a drop-in, that names this config), never "running".
The probes that need the running board (its route through the front door, the heartbeat of its machines, the all-boards read, the main instance's brain read, `systemctl --user
is-enabled` of its minute unit, and, when the main config has the sala app's or the sessions relay's table, whether this board takes the app's
answers and keeps /sessions/ for the main board's admin) run with `--live` and are printed `SKIP (needs a live board)` without it, so CI (no board) is told what it did not prove.
The exit status is 1 when any piece fails, else 0; a skipped probe never fails. Nothing here raises: a file that cannot be read is a FAIL line (or a SKIP line for a probe).
A board whose member runs no agent says `[board] agents = false` (`board-create --no-agent`): what only an agent machine supplies (AGENT_PIECES) is then not asked, and a NOTE line says so.
The audit is not checked here: one registry-level unit audits every board (audit/all_boards.py), so a board has none of its own to lack.
"""
from __future__ import annotations

import http.client
import importlib
import json
import os
import re
import shutil
import subprocess
import sys
import tomllib
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any, Callable

from stackshot import paths as _paths
from stackshot.core import board_fields as _bf
from stackshot.core import boards as _boards
from stackshot.core import config as _config
from stackshot.core import config_notes as _config_notes
from stackshot.core import local_socket
from stackshot.core import proc as _proc

EXAMPLE = _paths.ROOT / "stackshot.example.toml"
MAIN_CONFIG = "~/.config/stackshot/stackshot.toml"   # the main instance's config: read explicitly, never whichever STACKSHOT_CONFIG the process holds
SKIP = "SKIP (needs a live board)"
SKIP_HERE = "SKIP (cannot run here)"
NOTE = "NOTE"                 # a line among the SKIP lines that states an expected state: printed, counted as neither a missing piece nor a probe not run
PROBES = ("route /client/* through the front door", "heartbeat sessions", "all-boards view read", "main instance's brain read", "units enabled (systemctl --user is-enabled)",
          "app answers from each configured origin, and /sessions/ for the main board's admin alone", "the running board serves the instance's app tables")
# what the board's config must NOT still say: the template's own value of each (read from the shipped template, so a change to the template follows), nor leave empty
TEMPLATE_VALUES = (("audit", "agent"), ("audit", "builder"), ("audit", "project"), ("anchor_hub", "hook_url"), ("router", "command"))
BOARD_STORED = {("audit", "agent"): _bf.AUDIT_AGENT, ("audit", "builder"): _bf.BUILDER}      # an agent the board's record may name instead of the settings (core/board_fields.py): an empty setting is then no gap
MUST_BE_ON = (("anchor_hub", "enabled"),)       # false in the template: the board's units and its queue only run when true
LANE_FIX = 'a command that runs on a logged-in lane, e.g. ["salamander", "lane", "exec", "<lane>", "--", "claude"]'
# the units a board needs, each found by what its ExecStart runs (the forms units/*.service.in have): (name, ExecStart pattern, the template that makes it)
UNITS = (("minute", r"\bstackshot minute\b", "units/stackshot-minute.service.in"),
         ("anchor-hub", r"\bstackshot anchor-hub\b", "units/anchor-hub.service.in"))
AGENT_PIECES = "[paths] fleet_names, [audit] agent, builder and project, [anchor_hub] and its unit, machine token, state/inbox, and with --live the /client/* route, heartbeat sessions and main instance's brain read"
AGENT_PROBES = (0, 1, 3)     # the PROBES only a board with agents has: its machines' route and heartbeat, and the main instance's brain read of its pages
POINTING = "installed and pointing at this config"
HUB_PIECES = (("anchor_hub", "hook_url"), ("anchor_hub", "enabled"))     # a board the main instance's anchor-hub serves needs neither (it has no hub of its own to address or start)


def _get(cfg: Any, *keys: str) -> Any:
    for k in keys:
        if not isinstance(cfg, dict) or k not in cfg:
            return None
        cfg = cfg[k]
    return cfg


def _path(v: Any) -> Path | None:
    return Path(os.path.expanduser(str(v))) if isinstance(v, str) and v.strip() else None


def _real(p: Path) -> str:
    return os.path.realpath(os.path.expanduser(str(p)))


def _isdir(p: Path) -> bool:
    try:
        return p.is_dir()
    except OSError:
        return False


def _isfile(p: Path) -> bool:
    try:
        return p.is_file()
    except OSError:
        return False


def _exists(p: Path) -> bool:
    try:
        return p.exists()
    except OSError:
        return False


def _why(e: BaseException) -> str:
    return (getattr(e, "strerror", None) or type(e).__name__).strip()


def _read(p: Path) -> str:
    return p.read_text(encoding="utf-8", errors="replace")


def _unit_text(unit_dir: Path, f: Path) -> list[str]:
    """The unit file's text, then each drop-in's (`<unit>.d/*.conf`, in name order), the order systemd applies them in."""
    texts = [_read(f)]
    d = unit_dir / (f.name + ".d")
    for c in sorted(d.glob("*.conf")) if _isdir(d) else []:
        texts.append(_read(c))
    return texts


def _effective(texts: list[str], key: str) -> list[str]:
    """The values of `key=` after the unit and its drop-ins: an empty `key=` clears what came before (as systemd reads it), so a drop-in that clears ExecStart= leaves none."""
    out: list[str] = []
    for t in texts:
        for m in re.finditer(rf"(?m)^\s*{key}=(.*)$", t):
            if m.group(1).strip():
                out.append(m.group(1).strip())
            else:
                out = []
    return out


def installed_units(unit_dir: Path, config: Path) -> dict[str, list[str]]:
    """{kind: the unit files} whose environment names this config (the unit file's own `Environment=STACKSHOT_CONFIG=` or a drop-in's) and whose ExecStart, after the drop-ins, is the kind's."""
    found: dict[str, list[str]] = {k: [] for k, _, _ in UNITS}
    want = _real(config)
    try:
        files = sorted(unit_dir.glob("*.service")) if _isdir(unit_dir) else []
    except OSError:
        files = []
    for f in files:
        try:
            texts = _unit_text(unit_dir, f)
        except OSError:
            continue
        envs = " ".join(_effective(texts, "Environment"))
        paths = [_real(Path(m.strip("\"'"))) for m in re.findall(r"STACKSHOT_CONFIG=(\S+)", envs)]
        if want not in paths:
            continue
        starts = _effective(texts, "ExecStart")
        for kind, rx, _ in UNITS:
            if any(re.search(rx, s) for s in starts):
                found[kind].append(f.name)
    return found


def _empty(v: Any) -> bool:
    return v is None or (isinstance(v, (str, list, tuple, dict)) and not v) or (isinstance(v, str) and not v.strip())


def served_by_main(config: Path, main: dict[str, Any] | None) -> bool:
    """Whether the main instance's anchor-hub reads this board's anchors (anchors/anchorhub/core.py load_board_routes): the main config has [anchor_hub] enabled and its [board_create]
    boards_dir holds this board (core/boards.py, the listing the hub itself uses) as a board it can read. Not known (no main config): False."""
    if main is None or _get(main, "anchor_hub", "enabled") is not True:
        return False
    try:
        found, _ = _boards.readable_in(_boards.boards_dir_of(main))
        mine = os.path.realpath(config)
        return any(b.config and os.path.realpath(b.config) == mine for b in found)
    except OSError:
        return False


def no_agent(cfg: dict[str, Any]) -> bool:
    """Is this a board whose member runs no agent? Only `[board] agents = false` (a TOML boolean, `board-create --no-agent`) says so: a piece that is merely absent never does."""
    return _get(cfg, "board", "agents") is False


def hub_fix(own: str, main_config: Path) -> str:
    return (f"either the board's own anchor-hub ({own}), or the main instance's, which serves this board with both [anchor_hub] pieces left as they are when the board is a folder of "
            f"[board_create] boards_dir in the main config ({main_config}; --main-config) and that config has [anchor_hub] enabled = true")


def static_problems(cfg: dict[str, Any], config: Path, template: dict[str, Any] | None, unit_dir: Path, main: dict[str, Any] | None = None,
                    main_config: Path | None = None) -> list[tuple[str, str, str]]:
    """(where, what, fix) for each piece the config and the files lack. Reads only. `template` None (the shipped template could not be read): the comparison with it is left out.
    `main`: the main instance's parsed config; a board its anchor-hub serves (served_by_main) is not asked for the two [anchor_hub] pieces."""
    out: list[tuple[str, str, str]] = []

    def bad(where: str, what: str, fix: str) -> None:
        out.append((where, what, fix))

    loc = _path(_get(cfg, "ui", "locale_dir"))
    if loc is None:
        bad("[ui] locale_dir", "unset, so the pages are English", "set it to the folder that holds the language files (ko.json ...)")
    elif not _isdir(loc):
        bad("[ui] locale_dir", f"{loc} is not a folder", "point it at the existing folder of language files")
    agents = not no_agent(cfg)
    names = _path(_get(cfg, "paths", "fleet_names"))
    if agents and (names is None or not _isfile(names)):
        bad("[paths] fleet_names", f"{names or 'unset'} is not a file, so every machine is shown as `a`", "point it at the board's session-names.tsv and make the file")
    mc = main_config or Path(os.path.expanduser(MAIN_CONFIG))
    by_main = served_by_main(config, main)
    for sec, key in TEMPLATE_VALUES:
        if not agents and sec in ("audit", "anchor_hub"):
            continue
        if by_main and (sec, key) in HUB_PIECES:
            continue
        have = _get(cfg, sec, key)
        tpl = _get(template, sec, key) if template is not None else None
        if _empty(have) and (sec, key) in BOARD_STORED:
            store = _path(_get(cfg, "paths", "store"))
            if store is not None and _bf.read_file(store / "project-record.json").get(BOARD_STORED[(sec, key)]):
                continue
        if _empty(have) or (tpl is not None and have == tpl):
            bad(f"[{sec}] {key}", "still the template value" if not _empty(have) else ("empty" if have is not None else "unset"),
                LANE_FIX if (sec, key) == ("router", "command") else
                hub_fix(f"set this board's own {key}", mc) if sec == "anchor_hub" else f"set this board's own {key}")
    for sec, key in MUST_BE_ON:
        if not agents and sec == "anchor_hub":
            continue
        if by_main and (sec, key) in HUB_PIECES:
            continue
        if _get(cfg, sec, key) is not True:
            bad(f"[{sec}] {key}", "off (the template's value)", hub_fix(f"set {key} = true", mc) if sec == "anchor_hub" else f"set {key} = true")
    if not _get(cfg, "agents_box", "ssh"):
        bad("[agents_box] ssh", "unset: the router's and the audit's calls run on the server's own box, which is not logged in", "set ssh to the agents' box (docs/agents-box.md)")
    state, secrets = _path(_get(cfg, "paths", "state")), _path(_get(cfg, "paths", "secrets"))
    canvases = False
    if state is not None and _isdir(state / "canvas"):
        try:
            canvases = any((state / "canvas").iterdir())
        except OSError as e:
            bad("[canvas] write", f"{state / 'canvas'} cannot be read ({_why(e)}), so whether it holds canvases is not known", "make the folder readable by the user that runs the board")
    if canvases and not _config.CANVAS_WRITE.read(_get(cfg, "canvas", "write"), False):
        bad("[canvas] write", f"false while {state / 'canvas'} holds canvases, so the `canvas` tool refuses to save", "set write = true")
    found = installed_units(unit_dir, config)
    for kind, _, tpl in UNITS:
        if not found[kind] and (agents or kind == "minute"):
            bad(f"unit: {kind}", f"no unit in {unit_dir} is {POINTING} (STACKSHOT_CONFIG={config}, ExecStart of the {kind} runner); a file check, not a check that it runs",
                f"install one from {tpl} with this config")
    try:
        clients = json.loads(_read(secrets / "clients.json")) if secrets else {}
    except (OSError, ValueError):
        clients = {}
    if agents and not clients:
        bad("token", f"no machine token in {secrets / 'clients.json' if secrets else '[paths] secrets'}, so no puller can poll this board",
            f"run STACKSHOT_CONFIG={config} stackshot client mint <machine>, and install the token on the machine")
    if agents and state is not None and not _isdir(state / "inbox"):
        bad("inbox", f"{state / 'inbox'} does not exist, so a line pushed to a session of this board has nowhere to wait", "make the folder")
    own = str(_get(cfg, "behind_frontdoor", "board_name") or "")
    if own and not _config.path_prefix(cfg) and (main_config is None or os.path.realpath(config) != os.path.realpath(main_config)):
        # the first board (the instance config's) is served at the root address and needs none
        bad("[web] path_prefix", f"this board is behind the front door and has no address, so its pages under /{own}/ (search, open, projects) answer a signed-in member 404",
            f'set path_prefix = "{own}" under [web] and restart the board')
    if own and f"{own}-brain" in (_get(cfg, "behind_frontdoor", "brains") or []) and not isinstance(cfg.get("brain_db"), dict):
        # a board attached to an existing brain (`board-create --brain-url`) has no [brain_db], brain unit or spend watcher, and none is asked of it; its token is the one piece it needs and board-create cannot make
        tok = secrets / "brain.token" if secrets else None
        try:
            held = tok is not None and _isfile(tok) and bool(_read(tok).strip())
        except OSError:
            held = False
        if not held:
            bad("brain token", f"{tok or '[paths] secrets'} is missing or empty: this board uses an existing brain (no [brain_db]), and board-create does not make that token",
                "on the brain's host mint one with gbrain's token command (`gbrain auth create <name> --scopes read,write`) and put it in the file, 0600")
    pages = _path(_get(cfg, "paths", "brain"))
    if pages is None or not _isdir(pages):
        bad("[paths] brain", f"{pages or 'unset'} is not a folder", "point it at the board's pages checkout")
    elif not _exists(pages / ".git"):
        bad("[paths] brain", f"{pages} is not a git copy (no .git), which is what the main instance's brain read says of it", "clone the board's pages into it")
    else:
        try:
            none = next(pages.rglob("*.md"), None) is None
        except OSError as e:
            bad("[paths] brain", f"{pages} cannot be read all through ({_why(e)})", "make the folder readable by the user that runs the board")
        else:
            if none and agents:          # a new member's brain holds no page until they write the first
                bad("[paths] brain", f"{pages} holds no page yet", "check the clone out")
    return out


def probe_route(url: str, token: str, timeout: float = 5.0, socket_path: str = "") -> str:
    """"" when `url`/client/whoami, asked with the board's own machine token, answers 200 with a JSON {"machine": ...}: only the board that minted the token knows it, so the front door sent
    the call to this board (a 302 to the sign-in, a 404, or the first board's 401 is a way that does not reach it). Else why not. Never raises."""
    class NoRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, *a: Any, **k: Any) -> None:
            return None
    try:
        req = urllib.request.Request(url.rstrip("/") + "/client/whoami", headers={"Authorization": f"Bearer {token}"})
        with (local_socket.urlopen(req, timeout, path=socket_path) if socket_path else urllib.request.build_opener(NoRedirect).open(req, timeout=timeout)) as r:
            body = json.loads(r.read(4096).decode("utf-8", "replace"))
            return "" if isinstance(body, dict) and body.get("machine") else "answered 200 but not with a machine"
    except urllib.error.HTTPError as e:
        return f"answered {e.code} ({'a redirect: the front door sent it to the sign-in' if 300 <= e.code < 400 else 'the board did not take its own token' if e.code == 401 else 'no such route'})"
    except (OSError, ValueError, http.client.HTTPException) as e:
        return f"not reachable ({type(e).__name__})"


def heartbeat_sessions(cfg: dict[str, Any]) -> int:
    """The sessions the board holds as live from its machines' polls (<state>/clients/state.json); 0 when the file is missing."""
    state = _path(_get(cfg, "paths", "state"))
    try:
        sessions = json.loads(_read(state / "clients" / "state.json")).get("sessions") or {}
        return sum(1 for r in sessions.values() if isinstance(r, dict) and not r.get("gone"))
    except (OSError, ValueError, AttributeError, TypeError):
        return 0


def read_main(main_config: Path) -> tuple[dict[str, Any] | None, str]:
    """(the main instance's config, "") read from `main_config` itself, or (None, why not)."""
    try:
        return tomllib.loads(_read(main_config)), ""
    except FileNotFoundError:
        return None, f"the main instance's config {main_config} does not exist here (pass --main-config)"
    except (OSError, ValueError) as e:
        return None, f"the main instance's config {main_config} cannot be read ({_why(e)})"


def probe_all_boards(name: str, main: dict[str, Any]) -> tuple[str, str]:
    """("ok" | the state all_boards read it as | "skip", why) for the board `name`, read as the main instance's all-boards view reads it (with the front door settings of `main`, the main
    instance's config), for the first member that lists the board."""
    try:
        import asyncio
        from stackshot.core import frontdoor_config as fc
        from stackshot.web import all_boards as ab
    except ImportError as e:
        return "skip", f"the server extra is not installed here ({e.name}): run it as `uv run --extra server stackshot board check ... --live`"
    try:
        mf = fc.parse(main)[0].members_file
        from stackshot.registry import connect as regdb, store as regstore
        if regdb.configured(main):       # the main instance's registry is its database: the members file beside it is only the export of it
            s = regdb.settings(main)
            if s is None:
                return "skip", "the main config's [registry_database] needs host and password_file"
            with regdb.connect(s) as conn:
                members = dict(regstore.read(conn).members)
        else:
            try:
                members = json.loads(_read(Path(os.path.expanduser(mf)))) if mf else {}
            except (OSError, ValueError):
                members = {}
        for key, rec in members.items():
            if isinstance(rec, dict) and name in (rec.get("boards") or []) and rec.get("emails"):
                real = fc.parse
                fc.parse = lambda cfg=None: real(main if cfg is None else cfg)     # the read asks the running config; here that is the main instance's
                try:
                    got = asyncio.run(ab._one(name, name, rec["emails"][0], key, own=""))
                finally:
                    fc.parse = real
                return got.state, ""
    except Exception as e:      # a probe that cannot run is a SKIP, never a traceback
        return "skip", f"the read could not run here ({type(e).__name__}: {_why(e)})"
    return "away", "no member of the front door's members file lists this board, or the config has no board backend of this name"


def registered_brains(main: dict[str, Any]) -> list[tuple[str, Path]]:
    """(name, path) of each [[brains]] entry of the main instance's config that has both."""
    out: list[tuple[str, Path]] = []
    raw = main.get("brains")
    for b in raw if isinstance(raw, list) else []:
        p = _path(b.get("path")) if isinstance(b, dict) else None
        if p is not None and str(b.get("name") or "").strip():
            out.append((str(b["name"]).strip(), p))
    return out


def probe_main_brain(main: dict[str, Any], pages: Path) -> tuple[str, str]:
    """("ok" | "unregistered" | "unusable" | "skip", why): is `pages` one of the main instance's [[brains]] (read from `main`, its config), and can its second-brain read use the copy
    (projects/brains.py `unusable`)."""
    try:
        brains = importlib.import_module("stackshot.projects.brains")
    except ImportError as e:
        return "skip", f"the brain reader is not importable here ({e.name})"
    for name, path in registered_brains(main):
        if _real(path) == _real(pages):
            try:
                why = brains.unusable(brains.Brain(name=name, path=path))
            except OSError as e:
                return "unusable", f"its local copy {path} cannot be read ({_why(e)})"
            return ("unusable", why) if why else ("ok", "")
    return "unregistered", ""


def unit_enabled(unit: str) -> str | None:
    """"" when `systemctl --user is-enabled <unit>` says enabled (or static, linked, alias); else what it said; None when systemctl cannot be run."""
    exe = shutil.which("systemctl")
    if not exe:
        return None
    try:
        r = _proc.run([exe, "--user", "is-enabled", unit], text=True, timeout=10)
    except (OSError, subprocess.SubprocessError):
        return None
    if "connect" in r.stderr.lower() and not r.stdout.strip():
        return None                                   # no user bus here: not "disabled"
    return "" if r.returncode == 0 else (r.stdout.strip() or r.stderr.strip() or "not enabled")[:80]


def probe_app(config: Path, main_config: Path, origins: list[str]) -> dict[str, Any]:
    """The board's own rules about the sala app (tools/app_probe.py), asked in a process that reads `config`: {"refused": [...], "let_in": n, "own_admin": bool} or {"skip": why}. Never raises."""
    env = {**os.environ, "STACKSHOT_CONFIG": str(config), "PYTHONPATH": str(_paths.ROOT)}
    try:
        r = _proc.run([sys.executable, "-m", "stackshot.tools.app_probe", str(main_config), *origins], cwd=_paths.ROOT, env=env, text=True, timeout=60)
        got = json.loads(r.stdout.strip().splitlines()[-1])
    except (OSError, ValueError, IndexError, subprocess.SubprocessError) as e:
        return {"skip": f"the probe could not run here ({type(e).__name__})"}
    return got if isinstance(got, dict) else {"skip": "the probe gave no answer"}


def ask_board(port: int, method: str, path: str, socket_path: str = "") -> int | None:
    """The status the board on this machine's `port` (or its Unix socket) gives a script's request with no cookie and no token, or None when nothing answers there. `Sec-Fetch-Mode: cors` says it is a script's:
    without it the board takes a GET for a browser opening the page and sends it to the sign-in (a 302) instead of refusing it."""
    c = local_socket.Connection(socket_path, "127.0.0.1", port, timeout=5) if socket_path else http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    try:
        c.request(method, path, headers={"Accept": "application/json", "Sec-Fetch-Mode": "cors"})
        return c.getresponse().status
    except (OSError, http.client.HTTPException):
        return None
    finally:
        c.close()


def app_problems(config: Path, main: dict[str, Any], main_config: Path, app: Callable[[Path, Path, list[str]], dict[str, Any]] = probe_app,
                 ask: Callable[[int, str, str], int | None] = ask_board) -> tuple[list[tuple[str, str, str]], list[str]]:
    """The two live probes of the sala app on this board, for the tables the main config has: its rules (origins accepted, /sessions/ closed to others) and the running server."""
    out: list[tuple[str, str, str]] = []
    skips: list[str] = []
    sala, sessions = isinstance(main.get("sala_app"), dict), isinstance(main.get("sessions_proxy"), dict)
    if not (sala or sessions):
        return out, skips
    fix = f"keep [sessions_proxy] and [sala_app] in the instance config ({MAIN_CONFIG}) alone, give the board the same [behind_frontdoor] members_file as that file, and reload the board's server"
    origins = [o for o in (_get(main, "sala_app", "origins") or []) if isinstance(o, str)]
    got = app(config, main_config, origins)
    if "skip" in got:
        skips.append(f"{SKIP_HERE}: {PROBES[5]}: {got['skip']}")
    else:
        if got.get("own_admin"):
            skips.append(f"{NOTE}: {PROBES[5]}: the main board's admin is not an admin of this board, so the app's answers were asked for this board's own admin")
        for origin in got.get("refused") or []:
            out.append(("app answers", f"an answer the app posts from {origin} is refused as not from the board's own page", fix))
        if got.get("let_in"):
            out.append(("/sessions/", f"{got['let_in']} sign-in addresses that are not the main board's admin's would pass the sessions relay's check", fix))
    try:
        board = _config.load(config)
        port, sock = int(_get(board, "server", "port") or 0), local_socket.path_of(_get(board, "server", "socket"))
    except (OSError, ValueError, TypeError):
        port, sock = 0, ""
    if not port:
        skips.append(f"{SKIP_HERE}: {PROBES[6]}: the board's config names no [server] port")
        return out, skips
    for on, method, path, table in ((sessions, "GET", "/sessions/", "[sessions_proxy]"), (sala, "POST", "/api/call-record", "[sala_app]")):
        if not on:
            continue
        status = ask(port, method, path, **({"socket_path": sock} if sock else {}))
        if status is None:
            skips.append(f"{SKIP_HERE}: {PROBES[6]}: nothing answers at {sock or f'127.0.0.1:{port}'}")
            break
        if status == 404:
            out.append((path, f"the running board answers 404, so it does not serve {table}", fix))
        elif status < 400:
            out.append((path, f"the running board answers {status} to a request with no sign-in", "take the board's server down and report it: this path is for the main board's admin alone"))
    return out, skips


def live_problems(cfg: dict[str, Any], name: str, route: Callable[[str, str], str] = probe_route, main_config: Path | None = None,
                  units: list[str] | None = None, enabled: Callable[[str], str | None] = unit_enabled, config: Path | None = None,
                  app: Callable[[Path, Path, list[str]], dict[str, Any]] = probe_app, ask: Callable[[int, str, str], int | None] = ask_board) -> tuple[list[tuple[str, str, str]], list[str]]:
    """((where, what, fix) of each live probe that fails, the SKIP lines of each that could not run for a reason of this box). `name` "" (not known): the probes that need it are skipped."""
    out: list[tuple[str, str, str]] = []
    skips: list[str] = []
    agents = not no_agent(cfg)
    url = str(_get(cfg, "client", "url") or "")
    secrets = _path(_get(cfg, "paths", "secrets"))
    try:
        tokens = sorted((secrets / "client-tokens").glob("*.token")) if secrets and _isdir(secrets / "client-tokens") else []
    except OSError:
        tokens = []
    try:
        records = json.loads(_read(secrets / "clients.json")) if tokens else {}
        tokens = [t for t in tokens if not (records.get(t.stem) or {}).get("jobs_only") and not t.stem.endswith(("-deliver", "-verdict"))]   # a jobs-only token is refused on whoami (401), a delivery or reviewer key too (403)
    except (OSError, ValueError, AttributeError):
        pass                        # no readable record: probe with the first file, as for any token
    minted = bool(tokens)           # a machine token is there, so leaving it out below is no reason to ask for one
    # one the server holds as a VM's board token is refused on whoami too (403), so it can say nothing about the route
    prefix = _config.path_prefix(cfg)
    by_name = bool(prefix) and urllib.parse.urlsplit(url).path.rstrip("/") == prefix and _config.WEB_CLIENT_API_UNDER_NAME.read(_get(cfg, "web", "client_api_under_name"), False)
    tokens = [] if by_name else [t for t in tokens if not _config.vm_token_held(t.stem, cfg)]
    token = ""
    if tokens:
        try:
            token = _read(tokens[0]).strip()
        except OSError as e:
            out.append(("route /client/*", f"{tokens[0]} cannot be read ({_why(e)}), so the route cannot be probed with the board's own token", "make the token file readable by the user that runs this check"))
            tokens = []
    if not agents:
        pass                        # no machine polls this board: nothing to route or to hear from
    elif not url:
        out.append(("route /client/*", "[client] url is empty, so the route through the front door cannot be probed (and no puller knows where to poll)", "set [client] url to the board's own address"))
    elif by_name and minted:
        skips.append(f"{SKIP_HERE}: {PROBES[0]}: [client] url is the board's own name ({prefix}), where the server holds every machine token and refuses it /client/whoami, so the route was not probed")
    elif not tokens and minted:
        skips.append(f"{SKIP_HERE}: {PROBES[0]}: every machine token under client-tokens/ is a VM's board token ([vm_github] machine), which the server refuses on /client/whoami, so the route was not probed")
    elif not tokens:
        if not any(w == "route /client/*" for w, _, _ in out):
            out.append(("route /client/*", f"no client-tokens/*.token file under {secrets / 'client-tokens' if secrets else '[paths] secrets'}, so the route cannot be probed with the board's own token",
                        "run STACKSHOT_CONFIG=<this config> stackshot client mint <machine>"))
    elif why := (probe_route(url, token, socket_path=sock) if (sock := local_socket.of(url, cfg)) else route(url, token)):     # a loopback url of a server on a socket: the token never goes to the free port
        out.append(("route /client/*", f"{url}/client/whoami {why}", "route /client/* of this board's own address to its port at the front door (docs/front-door.md)"))
    if agents and heartbeat_sessions(cfg) == 0:
        out.append(("heartbeat", "the board holds 0 sessions from its machines' polls", "start a puller on a machine with STACKSHOT_CONFIG pointing at this board's client url and token"))
    main, main_why = read_main(main_config or Path(os.path.expanduser(MAIN_CONFIG)))
    named = PROBES[2:4] if agents else PROBES[2:3]
    if not name:
        for probe in named:
            skips.append(f"{SKIP_HERE}: {probe}: the board's name is not known (give the name instead of the path, or set [behind_frontdoor] board_name)")
    elif main is None:
        for probe in named:
            skips.append(f"{SKIP_HERE}: {probe}: {main_why}")
    else:
        state, why = probe_all_boards(name, main)
        if state == "skip":
            skips.append(f"{SKIP_HERE}: {PROBES[2]}: {why}")
        elif state != "ok":
            out.append(("all-boards view", f"the main instance reads this board as state={state} {why}".strip(),
                        "state=error: GET /frontdoor/home-rows of the board gave an answer home_rows.checked refused as a whole (is the board on this release, is [web] path_prefix its name?); closed/refused/away: the backend, its token and the member"))
        pages = _path(_get(cfg, "paths", "brain"))
        if agents and pages is not None:
            state, why = probe_main_brain(main, pages)
            if state == "skip":
                skips.append(f"{SKIP_HERE}: {PROBES[3]}: {why}")
            elif state == "unregistered":
                out.append((f"brain {name}", "not registered in the main instance", f"add a [[brains]] entry with name = \"{name}\" and path = \"{pages}\" to the main instance's config {main_config or MAIN_CONFIG}"))
            elif state == "unusable":
                out.append((f"brain {name}", f"the main instance's brain read: {why}", "clone or mount the board's pages there"))
    if config is not None and main is not None:
        more, sk = app_problems(config, main, main_config or Path(os.path.expanduser(MAIN_CONFIG)), app, ask)
        out += more
        skips += sk
    if units:
        for u in units:
            got = enabled(u)
            if got is None:
                skips.append(f"{SKIP_HERE}: {PROBES[4]}: systemctl --user could not be asked about {u} here (no systemctl, or no user session bus)")
                break
            if got:
                out.append((f"unit: {u}", f"systemctl --user is-enabled says `{got}`", f"systemctl --user enable --now {u}"))
    return out, skips


def skipped(skips: list[str]) -> list[str]:
    """The probe name of each SKIP line (`SKIP (...): <probe>[: <why>]`)."""
    return [s.split("): ", 1)[1].split(":")[0] if "): " in s else s for s in skips]


def on_two_boards(boards: list[_boards.Board], unreadable: list[tuple[str, str]] | None = None) -> dict[str, list[tuple[str, str]]]:
    """{agent name: [(board name, project label), ...]} for each agent on the `agents` map of more than one distinct board of `boards` (`boards.agent_boards`; `unreadable` as there). A personal board's
    user agent (`boards.user_agents`) acts across boards and is left out. Reads only."""
    two = {a: where for a, where in _boards.agent_boards(boards, unreadable).items() if len({b for b, _ in where}) > 1}
    users = _boards.user_agents(boards) if two else set()
    return {a: where for a, where in two.items() if a.casefold() not in users}


def agent_problems(cfg: dict[str, Any], config: Path, name: str, main: dict[str, Any] | None) -> tuple[list[tuple[str, str, str]], list[str]]:
    """((where, what, fix) for each agent on the `agents` map of more than one board, the SKIP lines of each board whose record cannot be read here). The boards: the main board (the store of `main`,
    when it is known), each readable folder of its `[board_create] boards_dir` (the default one when `main` is not known) and this board itself. Reads only. The same agent twice inside one board is not this piece's concern."""
    boards: list[_boards.Board] = []
    if main is not None and (ms := _path(_get(main, "paths", "store"))) is not None:
        boards.append(_boards.Board(_boards.MAIN, "", ms, _path(_get(main, "paths", "state")), "", _config.board_kind(main)))
    found, _ = _boards.readable_in(_boards.boards_dir_of(main or {}))
    boards += found
    own = _path(_get(cfg, "paths", "store"))
    if own is not None and not any(b.store and _real(b.store) == _real(own) for b in boards):
        boards.append(_boards.Board(name or config.parent.name, str(config), own, _path(_get(cfg, "paths", "state")), str(config), _config.board_kind(cfg)))
    seen: set[str] = set()
    boards = [b for b in boards if b.store is not None and not (_real(b.store) in seen or seen.add(_real(b.store)))]
    unreadable: list[tuple[str, str]] = []
    out: list[tuple[str, str, str]] = []
    for agent, where in sorted(on_two_boards(boards, unreadable).items()):
        on = "; ".join(f"board {b}, project {k}" for b, k in where)
        out.append((f"agent {agent}", f"is on the agents map of more than one board ({on}), and an agent belongs to exactly one board",
                    "keep it on one board's record and remove it from the other with the project agent verbs (retire it on the board that should not have it); or give the second board its own session "
                    "under another name (spin-off runbook: an agent belongs to exactly one board)"))
    return out, [f"{SKIP_HERE}: agents on one board only: the record of board {b} cannot be read here ({why})" for b, why in unreadable]


def check(config: Path, live: bool, unit_dir: Path, name: str = "", main_config: Path | None = None, enabled: Callable[[str], str | None] = unit_enabled) -> tuple[list[str], list[str]]:
    """(the FAIL lines, the SKIP lines) for the board whose config is `config`. `name`: the board's name, as the front door knows it; when not given, `[behind_frontdoor] board_name` of the
    config (the same name goes to every probe), and when that is not set either the probes that need it are skipped. Never raises."""
    try:
        cfg = _config.read(config)                      # as the board's server reads it: its include and the instance's settings
    except (OSError, ValueError) as e:
        return [f"FAIL config {config}: cannot be read as TOML ({_why(e)}). Fix: repair the file, or point the check at the board's stackshot.toml"], []
    skips: list[str] = []
    if note := _config_notes.instance_note(cfg):
        skips.append(f"{NOTE}: {note}")
    try:
        template: dict[str, Any] | None = tomllib.loads(_read(EXAMPLE))
    except (OSError, ValueError):
        template = None
        skips.append(f"{SKIP_HERE}: comparison with the shipped template: {EXAMPLE} cannot be read here")
    name = name or str(_get(cfg, "behind_frontdoor", "board_name") or "")
    if no_agent(cfg):
        skips.append(f"{NOTE}: no agent on this board ([board] agents = false), so not applicable: {AGENT_PIECES}")
    try:
        main_path = main_config or Path(os.path.expanduser(MAIN_CONFIG))
        main, _ = read_main(main_path)
        problems = static_problems(cfg, config, template, unit_dir, main, main_path)
        more_agents, agent_skips = agent_problems(cfg, config, name, main)
        problems += more_agents
        skips += agent_skips
        found = installed_units(unit_dir, config)
        units = found["minute"]
    except OSError as e:
        return [f"FAIL config {config}: a file it names cannot be read ({_why(e)}). Fix: make the files and folders the config names readable by the user that runs this check"], skips
    if live:
        more, sk = live_problems(cfg, name, main_config=main_config, units=units, enabled=enabled, config=config)
        problems += more
        skips += sk
    else:
        skips += [f"{SKIP}: {w}" for i, w in enumerate(PROBES) if not (no_agent(cfg) and i in AGENT_PROBES)]
    return [f"FAIL {w}: {what}. Fix: {fix}" for w, what, fix in problems], skips
