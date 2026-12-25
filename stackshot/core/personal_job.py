"""personal_job.py: what `stackshot personal-boards` does beside making the boards (cli.py cmd_personal_boards), so that a new personal board needs no hand step.

    lacks(cfg, settings, mine)                    one line per setting or piece that is missing; the job makes nothing while there is one
    pending(boards_dir)                           {member's address: board} of the boards made and not finished: the job resumes these instead of making a second board
    no_addresses()                                a context in which nothing written to stdout, stderr or the access log's journal lines holds an email address (the job's unit logs all of it)
    shown(member)                                 a member's key as it may be written: an address is cut to the name before its @
    finish_all(config, settings, mine, checkout)  finish every board whose folder holds board_create.PENDING -> how many did not finish

Finishing a board: link, enable and start its three units; append its two front door entries to the config file; restart the front door (only one that runs) and, where the config has a
`[frontdoor_splitter]`, run `install.sh units` so the splitter serves the board's web address; write the brain record; remove PENDING. Every step can be run again, so a board that failed
part way is finished by the next run."""
from __future__ import annotations

import contextlib
import logging
import os
import re
import shutil
import subprocess
import sys
import tempfile
import tomllib
from pathlib import Path
from typing import Any, Callable

from stackshot.core import access_log
from stackshot.core import board_addresses as ba
from stackshot.core import board_create as bc
from stackshot.core import brain_records as br
from stackshot.core import config as _cfg
from stackshot.core import frontdoor_config as fc
from stackshot.core import frontdoor_files as files
from stackshot.core import local_socket

DESTINATION = re.compile(r"[a-z0-9][a-z0-9_-]*")
DOOR_UNIT = "stackshot-frontdoor.service"
ADDRESS = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)*\.[A-Za-z]{2,}")


def shown(member: str) -> str:
    return ba.slug_of(member) if "@" in member else member


class _NoAddresses:
    def __init__(self, stream):
        self.stream = stream

    def write(self, text: str) -> int:
        self.stream.write(ADDRESS.sub("(an address)", text))
        return len(text)

    def flush(self) -> None:
        self.stream.flush()


@contextlib.contextmanager
def no_addresses():
    """The access log's file keeps its addresses (core/access_log.py: it is the record of who changed what); its journal lines, written to stderr, lose them here."""
    out, err = _NoAddresses(sys.stdout), _NoAddresses(sys.stderr)
    had = [(h, h.setStream(err)) for h in access_log.LOG.handlers if isinstance(h, logging.StreamHandler)]
    try:
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            yield
    finally:
        for handler, stream in had:
            if stream is not None:
                handler.setStream(stream)


def pending(boards_dir: str) -> dict[str, str]:
    out = {}
    for marker in sorted(Path(os.path.expanduser(boards_dir)).glob(f"*/{bc.PENDING}")):
        address = marker.read_text(encoding="utf-8").strip()
        if address:
            out[address] = marker.parent.name
    return out


class JobError(Exception):
    pass


def lacks(cfg: dict[str, Any], s: bc.Settings, mine) -> list[str]:
    out = []
    for ok, what in (
        (mine.port_base, "[board_create] personal_port_base is not set"),
        (s.members_file, "no members file is named"),
        (s.server.usable(), "[board_create.brain_server] names no database server"),
        (shutil.which(s.gbrain_program), f"the gbrain program {s.gbrain_program!r} is not found"),
        (s.voyage_env_file, "[board_create] voyage_env_file is not set"),
        (s.google_env_file, "[board_create] google_env_file is not set"),
        (DESTINATION.fullmatch(mine.backup), "[board_create] personal_backup_destination is not set, or is no short name"),
        (mine.cap, "[board_create] personal_spend_cap_usd_per_day is not a number above zero"),
        (cfg.get("frontdoor"), "the config has no [frontdoor] table"),
    ):
        if not ok:
            out.append(what)
    try:
        br.open_registry().close()
    except br.Unavailable as e:
        out.append(str(e))
    return out


def add_entries(config: Path, name: str, entries: str) -> bool:
    """Append the board's two front door entries to the config file -> whether it was written (False: both are there). The file is replaced in one rename, and only by one that reads back with both
    entries and no new front door problem. JobError when it cannot be."""
    real = Path(os.path.realpath(config))
    want = {name, bc.brain_backend_name(name)}
    before, problems = fc.parse(_cfg.read(real))
    have = want & {b.name for b in before.backends}
    if have == want:
        return False
    if have:
        raise JobError(f"{real} holds {', '.join(sorted(have))} and not {', '.join(sorted(want - have))}: fix the entries by hand")
    text = real.read_text(encoding="utf-8")
    own = tomllib.loads(text)
    if "include" in own and before.backends and not own.get("frontdoor", {}).get("backends"):
        raise JobError(f"the front door's backends are in the file {real} includes, and a list written here would replace all of them: move the list into {real}")
    fd, part = tempfile.mkstemp(dir=str(real.parent), prefix=".pj-", suffix=".toml")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            os.fchmod(f.fileno(), real.stat().st_mode & 0o777)
            f.write(text.rstrip("\n") + "\n\n" + entries.rstrip("\n") + "\n")
        try:
            after, now = fc.parse(_cfg.read(Path(part)))
        except ValueError as e:
            raise JobError(f"{real} would not be valid with the new entries ({type(e).__name__}): nothing was written") from None
        if not want <= {b.name for b in after.backends} or set(now) - set(problems):
            raise JobError(f"the front door would not take the new entries: {'; '.join(sorted(set(now) - set(problems))) or 'not read back'}")
        os.replace(part, real)
    finally:
        if os.path.exists(part):
            os.unlink(part)
    return True


def _run(*argv: str) -> None:
    try:
        r = subprocess.run(argv, capture_output=True, text=True, timeout=600, stdin=subprocess.DEVNULL)
    except (OSError, subprocess.TimeoutExpired) as e:
        raise JobError(f"{' '.join(argv)}: {type(e).__name__}") from None
    if r.returncode:
        raise JobError(f"{' '.join(argv)} exited {r.returncode}: {(r.stderr or '').strip()[-300:]}")


def finish(config: Path, home: Path, s: bc.Settings, mine, checkout: Path, say: Callable[[str], None]) -> None:
    name = home.name
    p = bc.paths_of(home, name)
    doc = tomllib.loads(p["config"].read_text(encoding="utf-8"))
    port, brain_port = doc["server"]["port"], doc["brain_db"]["serve_port"]
    # the front door does not start on a personal brain entry whose member is not exactly one
    holders = [m for m, r in files.read_member_records(s.members_file).items() if bc.brain_backend_name(name) in r.boards]
    if len(holders) != 1:
        raise JobError(f"the members file lists {len(holders)} members for {bc.brain_backend_name(name)!r}, not one")
    units = [p["brain_unit"], p["spend_unit"], p["unit"]]
    _run("systemctl", "--user", "link", *map(str, units))
    for u in units:
        _run("systemctl", "--user", "enable", "--now", u.name)
    say(f"  units of {name}: linked, enabled and started")
    add_entries(config, name, bc.edge_text(name, port, home, brain_port, "", True, local_socket.path_of(doc["server"].get("socket"))))
    _run("systemctl", "--user", "try-restart", DOOR_UNIT)
    if "frontdoor_splitter" in _cfg.read(config):
        _run(str(checkout / "install.sh"), "units")
    say(f"  front door entry of {name}: in {config}, and the front door restarted where it runs")
    for _board, got in br.write([(name, "personal", {**(br.of_board(name, p["config"], s.backends) or {}), "backup_destination": mine.backup})], keep=True):
        if got not in ("written", "kept"):
            raise JobError(f"the brain record: {got}")
    os.unlink(home / bc.PENDING)


def finish_all(config: Path, s: bc.Settings, mine, checkout: Path, say: Callable[[str], None]) -> int:
    failed = 0
    base = Path(os.path.expanduser(s.boards_dir))
    for marker in sorted(base.glob(f"*/{bc.PENDING}")):
        try:
            finish(config, marker.parent, s, mine, checkout, say)
            say(f"personal-boards: {marker.parent.name} is finished")
        except (JobError, br.Unavailable, files.FileError, OSError, ValueError, KeyError) as e:
            failed += 1
            say(f"personal-boards: {marker.parent.name} is not finished (the next run tries again): {e}")
    return failed
