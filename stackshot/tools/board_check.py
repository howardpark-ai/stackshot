"""board_check.py: `stackshot board check NAME|CONFIG [--live]`, the check that a board added after the first one is wired as completely as the first (docs/front-door.md, *Checking a board*).

`board-create` makes a board that starts and answers, with the template's values for everything else. A second board went live that way: English pages, every machine shown as
`a`, no puller reaching it, no minute runner and no audit on its config, template names in [audit], a router that was not logged in, an anchor-hub nobody drained, canvases that
could not be written, a home the all-boards view refused, and pages the main instance's brain read called not a git copy. Each piece below is one of those, found by a probe
afterwards; this reads the board's own config (never a live board's, never writing) and says each missing piece in one line: `FAIL <where>: <what>. Fix: <what to do>`.

Two kinds of probe. The files and the config are read always. The probes that need the running board (its route through the front door, the heartbeat of its machines, the
all-boards read, the main instance's brain read) run with `--live` and are printed `SKIP (needs a live board)` without it, so CI (no board) is told what it did not prove.
The exit status is 1 when any piece fails, else 0; a skipped probe never fails.
"""
from __future__ import annotations

import json
import os
import re
import tomllib
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, Callable

from stackshot import paths as _paths

EXAMPLE = _paths.ROOT / "stackshot.example.toml"
SKIP = "SKIP (needs a live board)"
# what the board's config must NOT still say: the template's own value of each (read from the shipped template, so a change to the template follows)
TEMPLATE_VALUES = (("audit", "agent"), ("audit", "builder"), ("audit", "project"), ("anchor_hub", "hook_url"), ("router", "command"))
MUST_BE_ON = (("audit", "enabled"), ("anchor_hub", "enabled"))       # false in the template: the board's units and its queue only run when true
LANE_FIX = 'a command that runs on a logged-in lane, e.g. ["salamander", "lane", "exec", "<lane>", "--", "claude"]'
# the units a board needs, each found by what its ExecStart runs: (name, ExecStart pattern, the template that makes it)
UNITS = (("minute", r"\bstackshot minute\b", "units/stackshot-minute.service.in"),
         ("audit", r"\bstackshot audit\b", "units/stackshot-audit.service.in (and its .timer.in)"),
         ("anchor-hub", r"\banchor-hub\b", "units/anchor-hub.service.in"))


def _get(cfg: dict[str, Any], *keys: str) -> Any:
    for k in keys:
        if not isinstance(cfg, dict) or k not in cfg:
            return None
        cfg = cfg[k]
    return cfg


def _path(v: Any) -> Path | None:
    return Path(os.path.expanduser(str(v))) if isinstance(v, str) and v.strip() else None


def _real(p: Path) -> str:
    return os.path.realpath(os.path.expanduser(str(p)))


def installed_units(unit_dir: Path, config: Path) -> dict[str, list[str]]:
    """{kind: the unit files} whose environment names this config: the unit file's own `Environment=STACKSHOT_CONFIG=` or a drop-in's, and whose ExecStart is the kind's."""
    found: dict[str, list[str]] = {k: [] for k, _, _ in UNITS}
    want = _real(config)
    for f in sorted(unit_dir.glob("*.service")) if unit_dir.is_dir() else []:
        text = f.read_text(encoding="utf-8", errors="replace")
        for d in sorted((unit_dir / (f.name + ".d")).glob("*.conf")) if (unit_dir / (f.name + ".d")).is_dir() else []:
            text += "\n" + d.read_text(encoding="utf-8", errors="replace")
        paths = [_real(Path(m.strip().strip('"\''))) for m in re.findall(r"(?m)^\s*Environment=.*?STACKSHOT_CONFIG=(\S+)", text)]
        if want not in paths:
            continue
        for kind, rx, _ in UNITS:
            if re.search(rf"(?m)^\s*ExecStart=.*{rx}", text):
                found[kind].append(f.name)
    return found


def static_problems(cfg: dict[str, Any], config: Path, template: dict[str, Any], unit_dir: Path) -> list[tuple[str, str, str]]:
    """(where, what, fix) for each piece the config and the files lack. Reads only."""
    out: list[tuple[str, str, str]] = []

    def bad(where: str, what: str, fix: str) -> None:
        out.append((where, what, fix))

    loc = _path(_get(cfg, "ui", "locale_dir"))
    if loc is None:
        bad("[ui] locale_dir", "unset, so the pages are English", "set it to the folder that holds the language files (ko.json ...)")
    elif not loc.is_dir():
        bad("[ui] locale_dir", f"{loc} is not a folder", "point it at the existing folder of language files")
    names = _path(_get(cfg, "paths", "fleet_names"))
    if names is None or not names.is_file():
        bad("[paths] fleet_names", f"{names or 'unset'} is not a file, so every machine is shown as `a`", "point it at the board's session-names.tsv and make the file")
    for sec, key in TEMPLATE_VALUES:
        have, tpl = _get(cfg, sec, key), _get(template, sec, key)
        if have is None or have == tpl:
            bad(f"[{sec}] {key}", "still the template value" if have is not None else "unset",
                LANE_FIX if (sec, key) == ("router", "command") else f"set this board's own {key}")
    for sec, key in MUST_BE_ON:
        if _get(cfg, sec, key) is not True:
            bad(f"[{sec}] {key}", "off (the template's value)", f"set {key} = true")
    if not _get(cfg, "agents_box", "ssh"):
        bad("[agents_box] ssh", "unset: the router's and the audit's calls run on the server's own box, which is not logged in", "set ssh to the agents' box (docs/agents-box.md)")
    state, secrets = _path(_get(cfg, "paths", "state")), _path(_get(cfg, "paths", "secrets"))
    canvases = state is not None and (state / "canvas").is_dir() and any((state / "canvas").iterdir())
    if canvases and _get(cfg, "canvas", "write") is not True:
        bad("[canvas] write", f"false while {state / 'canvas'} holds canvases, so the `canvas` tool refuses to save", "set write = true")
    found = installed_units(unit_dir, config)
    for kind, _, tpl in UNITS:
        if not found[kind]:
            bad(f"unit: {kind}", f"no unit in {unit_dir} runs it with STACKSHOT_CONFIG={config}", f"install one from {tpl} with this config")
    try:
        clients = json.loads((secrets / "clients.json").read_text(encoding="utf-8")) if secrets else {}
    except (OSError, ValueError):
        clients = {}
    if not clients:
        bad("token", f"no machine token in {secrets / 'clients.json' if secrets else '[paths] secrets'}, so no puller can poll this board",
            f"run STACKSHOT_CONFIG={config} stackshot client mint <machine>, and install the token on the machine")
    if state is not None and not (state / "inbox").is_dir():
        bad("inbox", f"{state / 'inbox'} does not exist, so a line pushed to a session of this board has nowhere to wait", "make the folder")
    pages = _path(_get(cfg, "paths", "brain"))
    if pages is None or not pages.is_dir():
        bad("[paths] brain", f"{pages or 'unset'} is not a folder", "point it at the board's pages checkout")
    elif not (pages / ".git").exists():
        bad("[paths] brain", f"{pages} is not a git copy (no .git), which is what the main instance's brain read says of it", "clone the board's pages into it")
    elif next(pages.rglob("*.md"), None) is None:
        bad("[paths] brain", f"{pages} holds no page yet", "check the clone out")
    return out


def probe_route(url: str, token: str, timeout: float = 5.0) -> str:
    """"" when `url`/client/whoami, asked with the board's own machine token, answers 200 with a JSON {"machine": ...}: only the board that minted the token knows it, so the front door sent
    the call to this board (a 302 to the sign-in, a 404, or the first board's 401 is a way that does not reach it). Else why not. Never raises."""
    class NoRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, *a: Any, **k: Any) -> None:
            return None
    req = urllib.request.Request(url.rstrip("/") + "/client/whoami", headers={"Authorization": f"Bearer {token}"})
    try:
        with urllib.request.build_opener(NoRedirect).open(req, timeout=timeout) as r:
            body = json.loads(r.read(4096).decode("utf-8", "replace"))
            return "" if isinstance(body, dict) and body.get("machine") else "answered 200 but not with a machine"
    except urllib.error.HTTPError as e:
        return f"answered {e.code} ({'a redirect: the front door sent it to the sign-in' if 300 <= e.code < 400 else 'the board did not take its own token' if e.code == 401 else 'no such route'})"
    except (OSError, ValueError) as e:
        return f"not reachable ({type(e).__name__})"


def heartbeat_sessions(cfg: dict[str, Any]) -> int:
    """The sessions the board holds as live from its machines' polls (<state>/clients/state.json); 0 when the file is missing."""
    state = _path(_get(cfg, "paths", "state"))
    try:
        sessions = json.loads((state / "clients" / "state.json").read_text(encoding="utf-8")).get("sessions") or {}
    except (OSError, ValueError, AttributeError, TypeError):
        return 0
    return sum(1 for r in sessions.values() if isinstance(r, dict) and not r.get("gone"))


def probe_all_boards(name: str) -> tuple[str, str]:
    """("ok" | the state all_boards read it as | "skip", why) for the board `name`, read as the main instance's all-boards view reads it, for the first member that lists the board."""
    import asyncio
    try:
        from stackshot.core import frontdoor_config as fc
        from stackshot.web import all_boards as ab
    except ImportError as e:
        return "skip", f"the server extra is not installed here ({e.name}): run it as `uv run --extra server stackshot board check ... --live`"
    mf = fc.parse()[0].members_file
    try:
        members = json.loads(Path(os.path.expanduser(mf)).read_text(encoding="utf-8")) if mf else {}
    except (OSError, ValueError):
        members = {}
    for key, rec in members.items():
        if isinstance(rec, dict) and name in (rec.get("boards") or []) and rec.get("emails"):
            got = asyncio.run(ab._one(name, name, rec["emails"][0], key, own=""))
            return got.state, ""
    return "away", "no member of the front door's members file lists this board, or the config has no board backend of this name"


def probe_main_brain(pages: Path) -> str:
    """"" when the main instance's second-brain read can use `pages` (or does not list it); else its own reason (projects/brains.py `unusable`)."""
    from stackshot.projects import brains
    for b in brains.extra():
        if _real(b.path) == _real(pages):
            return brains.unusable(b)
    return ""


def live_problems(cfg: dict[str, Any], name: str, route: Callable[[str, str], str] = probe_route) -> tuple[list[tuple[str, str, str]], list[str]]:
    """((where, what, fix) of each live probe that fails, the SKIP lines of each that could not run for a reason of this box)."""
    out: list[tuple[str, str, str]] = []
    skips: list[str] = []
    url = str(_get(cfg, "client", "url") or "")
    secrets = _path(_get(cfg, "paths", "secrets"))
    tokens = sorted((secrets / "client-tokens").glob("*.token")) if secrets and (secrets / "client-tokens").is_dir() else []
    if not url:
        out.append(("route /client/*", "[client] url is empty, so the route through the front door cannot be probed (and no puller knows where to poll)", "set [client] url to the board's own address"))
    elif not tokens:
        out.append(("route /client/*", f"no client-tokens/*.token file under {secrets / 'client-tokens' if secrets else '[paths] secrets'}, so the route cannot be probed with the board's own token",
                    "run STACKSHOT_CONFIG=<this config> stackshot client mint <machine>"))
    elif why := route(url, tokens[0].read_text(encoding="utf-8").strip()):
        out.append(("route /client/*", f"{url}/client/whoami {why}", "route /client/* of this board's own address to its port at the front door (docs/front-door.md)"))
    if heartbeat_sessions(cfg) == 0:
        out.append(("heartbeat", "the board holds 0 sessions from its machines' polls", "start a puller on a machine with STACKSHOT_CONFIG pointing at this board's client url and token"))
    state, why = probe_all_boards(name)
    if state == "skip":
        skips.append(f"SKIP (cannot run here): all-boards view read: {why}")
    elif state != "ok":
        out.append(("all-boards view", f"the main instance reads this board as state={state} {why}".strip(),
                    "state=error: GET /frontdoor/home-rows of the board gave rows home_rows.valid refused (is the board on this release, is [web] path_prefix its name?); closed/refused/away: the backend, its token and the member"))
    pages = _path(_get(cfg, "paths", "brain"))
    if pages is not None and (why := probe_main_brain(pages)):
        out.append(("main brain read", why, "clone or mount the board's pages there"))
    return out, skips


def check(config: Path, live: bool, unit_dir: Path, name: str = "") -> tuple[list[str], list[str]]:
    """(the FAIL lines, the SKIP lines) for the board whose config is `config`."""
    cfg = tomllib.loads(config.read_text(encoding="utf-8"))
    template = tomllib.loads(EXAMPLE.read_text(encoding="utf-8"))
    name = name or str(_get(cfg, "behind_frontdoor", "board_name") or config.parent.name)
    problems = static_problems(cfg, config, template, unit_dir)
    skips: list[str] = []
    if live:
        more, skips = live_problems(cfg, name)
        problems += more
    else:
        skips = [f"{SKIP}: {w}" for w in ("route /client/* through the front door", "heartbeat sessions", "all-boards view read", "main instance's brain read")]
    return [f"FAIL {w}: {what}. Fix: {fix}" for w, what, fix in problems], skips
