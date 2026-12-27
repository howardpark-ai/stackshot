"""unit_freshness.py: `python -m stackshot.tools.unit_freshness [--dry-run]`, the check that no server unit runs older code than the last release.
Run every 10 minutes by units/stackshot-unit-freshness.timer on the server host.

For stackshot.service and every `stackshot-board-*` unit that is active or failed, it reads the unit's age (ActiveEnterTimestampMonotonic) and the commit the
running server reports at /healthz?format=json (`running_commit`, read once when the server started), and compares that with the last-good commit (the file
<paths.state>/releases/last-good, the commit release.sh recorded as live). One line a unit, to the journal (stdout):

    unit_stale unit=<name> running=<sha> live=<sha> since=<time>     running code that is not the live commit and is not ahead of it, for over 10 minutes
    unit_unreachable unit=<name> why=<reason> since=<time>           the unit's /healthz did not answer (refused, timed out, redirected, not JSON), for over 10 minutes
    unit_unchecked unit=<name> why=no_running_commit                 the unit answers but runs code from before this check (no running_commit): a journal line, once a day, no alarm, no message
    unit_missing unit=<name> board=<board> why=not_installed        a board's own minute runner or puller (core/boards.py board_units(): one of each per board of [board_create] boards_dir that asks for it) has no unit
    unit_down unit=<name> board=<board> state=<state>               that unit is installed but is not running (failed, inactive)
    unit_stale unit=<name> board=<board> why=older_than_stackshot.service   a board's minute runner entered "active" over 10 minutes before the main server unit did: a deploy restarts it with the server, so it was left behind
    unit_fresh n=<count>                                             every unit runs the live commit; at most once a day, and only then

A unit younger than 10 minutes is left alone (a deploy's restart window). A running commit AHEAD of last-good (a deploy whose main run has not passed yet) is
not stale. A running commit BEHIND last-good is stale only if a file that differs between the two (`git diff --name-only <running> <last-good>`) is one deploy.sh restarts
that unit for: `deploy.sh --restarts-for` (read-only; file names on stdin, the restart flags it sets on stdout) runs the deploy's own file rules, so a release of tests or docs, which
deploy.sh deliberately restarts nothing for, leaves the unit fresh. When git or deploy.sh cannot answer, the unit is stale as before. A board's minute runner is expected only where install.sh makes it: the main board's [runner] process is "unit" and the host is not a read-only standby (on any other host a board folder gets no runner unit and none is reported missing). A board's puller has no healthz and reloads its own code, so it is checked for being installed and running only. A stale, unreachable, missing or down unit also sends one message that asks nothing to [release] report_to, the place release.sh reports to, once per unit and
reason, again after 24 hours while it stays so. Exit 0 when every unit is fresh or in its window, 1 when one is stale or unreachable or last-good cannot be read.
`--dry-run` prints the lines and sends and records nothing.
"""
from __future__ import annotations

import datetime as dt
import json
import os
import re
import subprocess
import sys
import time
import tomllib
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Callable
from stackshot.core import atomic as _atomic

WINDOW_S = 600                    # a unit younger than this is inside a deploy's restart window
RESEND_S = 86400                  # a notice about the same unit and reason is sent again after a day
MAIN_UNIT = "stackshot.service"
SENDER = "unit freshness"


@dataclass(frozen=True)
class Unit:
    name: str
    age_s: float | None           # seconds since the unit entered "active"; None: never (or unreadable)
    port: int | None              # the port of the config the unit runs; None: unreadable
    socket: str = ""              # that config's [server] socket: the server answers there in place of the port


@dataclass(frozen=True)
class Finding:
    kind: str                     # "stale" | "unreachable" | "missing" | "down"
    unit: str
    line: str


def _since(age_s: float | None, now: float, tz: dt.tzinfo | None) -> str:
    return "unknown" if age_s is None else dt.datetime.fromtimestamp(now - age_s, tz).isoformat(timespec="seconds")


def judge(units: list[Unit], live: str, fetch: Callable[[Unit], str], ancestor: Callable[[str, str], bool | None], *, now: float, tz: dt.tzinfo | None = None,
          unchecked: list[str] | None = None, restarts: Callable[[str, str, str], bool | None] | None = None) -> tuple[list[Finding], int]:
    """-> (what is wrong, how many units are fresh); the names of units that answer with no commit are appended to `unchecked`. `fetch(unit)` returns the commit the unit reports, "" when it
    answers with none (older code), or raises OSError/ValueError (no answer: unreachable);
    `ancestor(a, b)` says whether commit a is an ancestor of b (None: git cannot say). `restarts(unit, running, live)` says whether the files that differ between the two commits are
    ones deploy.sh restarts that unit for (False: none, so the release deliberately left the unit alone and it is fresh; None: cannot say; no `restarts` given: always None)."""
    out: list[Finding] = []
    fresh = 0
    unchecked = [] if unchecked is None else unchecked
    for u in units:
        young = u.age_s is not None and u.age_s < WINDOW_S
        since = _since(u.age_s, now, tz)
        try:
            running = fetch(u)
        except (OSError, ValueError) as e:
            if not young:
                why = re.sub(r"\s+", "_", str(e).strip())[:80] or e.__class__.__name__
                out.append(Finding("unreachable", u.name, f"unit_unreachable unit={u.name} why={why} since={since}"))
            continue
        if not running:      # a live server of older code: it cannot say, and a restart (the deploy's) gives it the field; never an alarm
            if not young:
                unchecked.append(u.name)
            continue
        if live.startswith(running) or running.startswith(live):
            fresh += 1
            continue
        if ancestor(live, running) is True:       # the unit runs a commit that has live in its history: ahead of last-good, not behind it
            fresh += 1
            continue
        if restarts is not None and restarts(u.name, running, live) is False:      # behind, but the release restarted nothing for this unit (a test-only or docs-only change): the unit runs all the code that is live
            fresh += 1
            continue
        if not young:
            out.append(Finding("stale", u.name, f"unit_stale unit={u.name} running={running[:12]} live={live[:12]} since={since}"))
    return out, fresh


# ----------------------------------------------------------------------------- the real world
def _systemctl(*args: str) -> str:
    try:
        return subprocess.run(["systemctl", "--user", *args], capture_output=True, text=True, timeout=20).stdout
    except (OSError, subprocess.SubprocessError):
        return ""


def _uptime() -> float:
    return float(Path("/proc/uptime").read_text().split()[0])


def _address(config: str | None, name: str) -> tuple[int | None, str]:
    if not config:
        config = str(Path.home() / ".config" / "stackshot" / "boards" / re.sub(r"^stackshot-board-|\.service$", "", name) / "stackshot.toml")
    try:
        server = tomllib.loads(Path(config).read_text(encoding="utf-8"))["server"]
        return int(server["port"]), os.path.expanduser(str(server.get("socket") or "").strip())
    except (OSError, KeyError, ValueError, TypeError, AttributeError):
        return None, ""


def real_units(main_port: int | None) -> list[Unit]:
    names = [MAIN_UNIT] + [w for line in _systemctl("list-units", "--type=service", "--state=active,failed", "--plain", "--no-legend", "stackshot-board-*.service").splitlines()
                           for w in line.split()[:1] if re.fullmatch(r"stackshot-board-.+\.service", w)]
    out = []
    for n in names:
        props = dict(l.split("=", 1) for l in _systemctl("show", "-p", "ActiveEnterTimestampMonotonic", "-p", "Environment", n).splitlines() if "=" in l)
        try:
            mono = int(props.get("ActiveEnterTimestampMonotonic", "0"))
        except ValueError:
            mono = 0
        age = max(0.0, _uptime() - mono / 1e6) if mono > 0 else None
        cfg = next((w[len("STACKSHOT_CONFIG="):] for w in props.get("Environment", "").split() if w.startswith("STACKSHOT_CONFIG=")), None)
        if n == MAIN_UNIT and not cfg:
            from stackshot.core import local_socket
            out.append(Unit(n, age, main_port, local_socket.own()))
        else:
            out.append(Unit(n, age, *_address(cfg, n)))
    return out


# ----------------------------------------------------------------------------- a board's own minute runner and puller
def judge_board_units(expected: list[tuple[str, str, str]], state: Callable[[str], tuple[str, str, float | None]], main_age: float | None) -> tuple[list[Finding], int]:
    """-> (what is wrong, how many are fine) for `expected`, [(board, kind, unit)] from core/boards.py board_units(): every board of the boards folder is to have the units that list names. `state(unit)` is
    (LoadState, ActiveState, seconds since it entered active or None). A unit systemd does not know is missing; one that is not active (and not starting) is down; a board's minute runner that entered
    active more than WINDOW_S before the main server unit did is stale (deploy.sh restarts it with the server). A unit younger than WINDOW_S is left alone."""
    out: list[Finding] = []
    fresh = 0
    for board, kind, unit in expected:
        load, active, age = state(unit)
        if load == "not-found":
            out.append(Finding("missing", unit, f"unit_missing unit={unit} board={board} why=not_installed"))
        elif active in ("activating", "reloading"):
            fresh += 1
        elif active != "active":
            out.append(Finding("down", unit, f"unit_down unit={unit} board={board} state={active or 'unknown'}"))
        elif kind == "minute" and main_age is not None and age is not None and age > WINDOW_S and age > main_age + WINDOW_S:
            out.append(Finding("stale", unit, f"unit_stale unit={unit} board={board} why=older_than_{MAIN_UNIT}"))
        else:
            fresh += 1
    return out, fresh


def real_board_state(unit: str) -> tuple[str, str, float | None]:
    props = dict(l.split("=", 1) for l in _systemctl("show", "-p", "LoadState", "-p", "ActiveState", "-p", "ActiveEnterTimestampMonotonic", unit).splitlines() if "=" in l)
    try:
        mono = int(props.get("ActiveEnterTimestampMonotonic", "0"))
    except ValueError:
        mono = 0
    return props.get("LoadState", ""), props.get("ActiveState", ""), (max(0.0, _uptime() - mono / 1e6) if mono > 0 else None)


def read_only_standby(show=None) -> bool:
    """The question install.sh asks (units/scope.sh standby()): STACKSHOT_READ_ONLY is exactly 1 in this process's environment, or in the one the user manager gives stackshot.service (a token of its
    Environment=, or the last STACKSHOT_READ_ONLY= line of an EnvironmentFile it lists). `show` (name, property) -> text is the systemctl read, replaceable in a test."""
    if os.environ.get("STACKSHOT_READ_ONLY") == "1":
        return True
    show = show or (lambda n, prop: _systemctl("show", n, "-p", prop, "--value"))
    v = ""
    if "STACKSHOT_READ_ONLY=1" in show(MAIN_UNIT, "Environment").split():
        v = "1"
    for line in show(MAIN_UNIT, "EnvironmentFiles").splitlines():
        f = line.rsplit(" (ignore_errors=", 1)[0].strip()
        try:
            got = [l for l in Path(f).read_text(encoding="utf-8").splitlines() if re.match(r"\s*STACKSHOT_READ_ONLY=", l)] if f else []
        except OSError:
            continue
        if got:
            v = got[-1].split("=", 1)[1].strip().strip("\"'").strip()
    return v == "1"


def minute_units_wanted(runner_process: str, standby: bool) -> bool:
    """Whether install.sh makes the minute runner units at all on this host: the MAIN board's [runner] process is "unit" (the default when unset) and the host is not a read-only standby. At "inline"
    the server runs the runner itself and on a standby `stackshot minute` exits 4, so no unit is made there and none can be missing."""
    return runner_process == "unit" and not standby


def real_expected(runner_process: str | None = None, standby: bool | None = None) -> list[tuple[str, str, str]]:
    from stackshot.core import boards as _boards
    from stackshot.core import config as _config
    rows, _skipped = _boards.board_units()
    want = minute_units_wanted(_config.runner_process() if runner_process is None else runner_process, read_only_standby() if standby is None else standby)
    return [(b, kind, unit) for b, kind, unit, _cfg in rows if kind != "minute" or want]


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):      # follow nothing: the answer of the port asked is the answer
        return None


_OPENER = urllib.request.build_opener(_NoRedirect)


def real_fetch(u: Unit) -> str:
    if u.port is None:
        raise ValueError("port_unreadable")
    url = f"http://127.0.0.1:{u.port}/healthz?format=json"
    from stackshot.core import local_socket
    with (local_socket.urlopen(url, 5, path=u.socket) if u.socket else _OPENER.open(url, timeout=5)) as r:     # a 3xx is an HTTPError (an OSError): the unit did not answer as a server does
        body = json.loads(r.read().decode("utf-8"))
    if not isinstance(body, dict):
        raise ValueError("not_a_healthz_answer")
    return str(body.get("running_commit") or "")


COMMIT_RE = re.compile(r"[0-9a-fA-F]{4,64}")      # a commit read from a site is hex or it is nothing: it never reaches git, where a leading "-" would be an option


def is_commit(s: object) -> bool:
    return isinstance(s, str) and COMMIT_RE.fullmatch(s) is not None


def real_ancestor(root: Path) -> Callable[[str, str], bool | None]:
    def f(a: str, b: str) -> bool | None:
        if not (is_commit(a) and is_commit(b)):
            return None
        try:
            rc = subprocess.run(["git", "-C", str(root), "merge-base", "--is-ancestor", "--end-of-options", a, b], capture_output=True, timeout=20).returncode
        except (OSError, subprocess.SubprocessError):
            return None
        return True if rc == 0 else False if rc == 1 else None
    return f


def real_restarts(root: Path) -> Callable[[str, str, str], bool | None]:
    """Whether the files that differ between two commits restart a unit, by deploy.sh's own rules (`deploy.sh --restarts-for`, file names on stdin; read-only). Every server unit
    (stackshot.service, each stackshot-board-*) restarts for the `server` rules. None when git or deploy.sh cannot answer."""
    cache: dict[tuple[str, str], frozenset[str] | None] = {}

    def flags(running: str, live: str) -> frozenset[str] | None:
        if not (is_commit(running) and is_commit(live)):
            return None
        if (running, live) not in cache:
            try:
                d = subprocess.run(["git", "-C", str(root), "diff", "--name-only", "--end-of-options", running, live], capture_output=True, timeout=20)
                r = subprocess.run(["bash", str(root / "deploy.sh"), "--restarts-for"], input=d.stdout, capture_output=True, timeout=20) if d.returncode == 0 else None
                cache[(running, live)] = frozenset(r.stdout.decode("utf-8", "replace").split()) if r is not None and r.returncode == 0 else None
            except (OSError, subprocess.SubprocessError):
                cache[(running, live)] = None
        return cache[(running, live)]

    def f(unit: str, running: str, live: str) -> bool | None:
        got = flags(running, live)
        return None if got is None else "server" in got
    return f


# ----------------------------------------------------------------------------- the record of what was said
def _load(p: Path) -> dict:
    try:
        d = json.loads(p.read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _save(p: Path, d: dict) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(p.name + f".{os.getpid()}.tmp")
    _atomic.write_text(p, json.dumps(d, indent=1), tmp=tmp)


def run(*, live: str, units: list[Unit], fetch: Callable[[Unit], str], ancestor: Callable[[str, str], bool | None], state: Path,
        notify: Callable[[str], None], say: Callable[[str], None], now: float, tz: dt.tzinfo | None = None, dry: bool = False,
        restarts: Callable[[str, str, str], bool | None] | None = None, board_findings: tuple[list[Finding], int] | None = None) -> int:
    unchecked: list[str] = []
    findings, fresh = judge(units, live, fetch, ancestor, now=now, tz=tz, unchecked=unchecked, restarts=restarts)
    if board_findings is not None:      # the boards' own runners and pullers (judge_board_units), judged by the caller
        findings = findings + board_findings[0]; fresh += board_findings[1]
    rec = _load(state)
    sent: dict = rec.get("sent") if isinstance(rec.get("sent"), dict) else {}
    for f in findings:
        say(f.line)
        key = f"{f.unit} {f.kind} {re.sub(r' since=.*$', '', f.line.split(' ', 2)[2])}"      # the unit, the reason and the commits, never the time
        if dry or now - float(sent.get(key, 0) or 0) < RESEND_S:
            continue
        notify(f.line)
        sent[key] = now
    sent = {k: t for k, t in sent.items() if now - float(t or 0) < RESEND_S}      # an entry lives 24 hours whether or not the unit is wrong now: a unit that flaps is not told twice in a day
    day = dt.datetime.fromtimestamp(now, tz).date().isoformat()
    if unchecked and rec.get("unchecked_day") != day:
        for n in unchecked:
            say(f"unit_unchecked unit={n} why=no_running_commit")
        rec["unchecked_day"] = day
    if not findings and fresh and rec.get("fresh_day") != day:
        say(f"unit_fresh n={fresh}")
        rec["fresh_day"] = day
    if not dry:
        rec["sent"] = sent
        _save(state, rec)
    return 1 if findings else 0


def read_live(rec: Path) -> str | None:
    """The commit in the last-good record (one sha, a trailing newline allowed); None when the file is missing, empty or holds anything else."""
    try:
        words = rec.read_text(encoding="utf-8").split()
    except (OSError, UnicodeError):
        return None
    return words[0] if len(words) == 1 and re.fullmatch(r"[0-9a-f]{7,40}", words[0]) else None


def main(argv: list[str] | None = None, *, record: Path | None = None, notify: Callable[[str], None] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if any(a != "--dry-run" for a in args):
        print("usage: python -m stackshot.tools.unit_freshness [--dry-run]", file=sys.stderr)
        return 2
    rec = record
    if rec is None:
        from stackshot.core import config as _cfg
        rec = _cfg.state("releases", "last-good")
    live = read_live(rec)
    if live is None:      # no sound record: nothing to compare with, so nothing is judged and nothing is sent
        print(f"unit_unchecked why=no_readable_last-good_record path={rec}")
        return 1
    from stackshot import paths as _paths
    from stackshot.core import config as _cfg
    if notify is None:
        def notify(text: str) -> None:
            from stackshot.fleet import client as _client
            try:
                status, _said = _client.message(_cfg.release_report_to(), text, SENDER, fyi=True)
            except Exception as e:      # noqa: BLE001 — the journal line stands; a failed send never hides it. Only the class is written: a message's text can carry what it should not
                print(f"unit_notice_failed class={e.__class__.__name__}")
                return
            if status != 200:
                print(f"unit_notice_failed status={status}")

    port = _cfg.get("server", "port")
    units = real_units(int(port) if port else None)
    try:
        boards = judge_board_units(real_expected(), real_board_state, units[0].age_s if units and units[0].name == MAIN_UNIT else None)
    except Exception as e:      # noqa: BLE001 — the boards cannot be listed: say so in the journal, the servers are still judged
        print(f"unit_unchecked why=boards_not_read class={e.__class__.__name__}")
        boards = None
    return run(live=live, units=units, fetch=real_fetch, board_findings=boards, ancestor=real_ancestor(_paths.ROOT), restarts=real_restarts(_paths.ROOT),
               state=_cfg.state("unit-freshness", "state.json"), notify=notify, say=lambda l: print(l, flush=True), now=time.time(), tz=_cfg.tz(), dry="--dry-run" in args)


if __name__ == "__main__":
    sys.exit(main())
