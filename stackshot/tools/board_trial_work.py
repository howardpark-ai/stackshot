"""board_trial_work.py: what every part of the board database trial (tools/board_trial.py) stands on: the one folder it works in, the copy of a board it reads, and the throwaway PostgreSQL
cluster. Standard library only, and nothing here reads a board's text into a message.

The work folder is made by `init`: mode 0700 (what is in it is readable by its user alone), marked, and locked while a command runs. A board is read only from a copy inside that folder, so a live
board is never read in place and `clean` removes everything the trial made. Nothing here writes into a board's copy."""
from __future__ import annotations

import contextlib
import fcntl
import glob
import json
import os
import pwd
import re
import shlex
import shutil
import subprocess
import tomllib
import traceback
from dataclasses import dataclass
from pathlib import Path
from typing import Iterator

MARK = ".board-trial"
SOCKET_MAX = 90          # a unix socket's path is cut near 107 bytes, and the server appends its own file name


class Refused(Exception):
    """Why the trial will not go on. The message holds paths and counts only, never anything read from a board."""


def where(e: BaseException) -> str:
    """The places an error passed, innermost first. Never its message: a driver's or a parser's can quote a board."""
    return " <- ".join(f"{Path(f.filename).name}:{f.lineno}" for f in reversed(traceback.extract_tb(e.__traceback__)[-6:]))


# ---------------------------------------------------------------- what is live, and so never touched

def live_paths() -> list[Path]:
    """The folders of the instance on this machine: the usual ones, and the [paths] and boards folder of its config files. A config that is there and cannot be read refuses the run."""
    home = Path.home()
    out = [home / ".config/stackshot", home / ".local/state/stackshot", home / "stackshot-data", home / "brain"]
    names = [os.environ.get("STACKSHOT_CONFIG"), os.environ.get("BOARD_MCP_CONFIG"), str(home / ".config/stackshot/stackshot.toml")]
    for name in dict.fromkeys(n for n in names if n):
        path = Path(name).expanduser()
        if not path.exists():
            continue
        try:
            doc = tomllib.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            raise Refused(f"the config {path} cannot be read, so what is live on this machine cannot be told") from None
        paths = doc.get("paths") or {}
        out += [Path(str(paths[k])).expanduser() for k in ("repo", "store", "state", "brain", "secrets") if paths.get(k)]
        boards = (doc.get("board_create") or {}).get("boards_dir")
        if boards:
            out.append(Path(str(boards)).expanduser())
    return [p.resolve() for p in out]


def _refuse_live(path: Path) -> None:
    for live in live_paths():
        if path == live or live in path.parents or path in live.parents:
            raise Refused(f"{path} is, holds or lies inside a live board path ({live}); the trial works on a copy in a folder of its own")


# ---------------------------------------------------------------- the work folder

def init(work: Path) -> Path:
    """Make the work folder (and its empty `copy/`), mode 0700. A folder that already holds something is refused."""
    work = work.expanduser().resolve()
    _refuse_live(work)
    if work.exists() and (not work.is_dir() or any(work.iterdir())):
        raise Refused(f"{work} is there already and is not an empty folder")
    work.mkdir(mode=0o700, parents=True, exist_ok=True)
    work.chmod(0o700)
    (work / MARK).write_text("the work folder of the board database trial\n", encoding="utf-8")
    (work / "copy").mkdir(mode=0o700)
    return work


def checked(work: Path) -> Path:
    """The work folder `init` made, or Refused."""
    work = work.expanduser()
    if work.is_symlink() or not (work / MARK).is_file():
        raise Refused(f"{work} is not a work folder made by `init`")
    work = work.resolve()
    st = work.stat()
    if st.st_uid != os.geteuid() or st.st_mode & 0o077:
        raise Refused(f"{work} must belong to you and be closed to others (chmod 700)")
    _refuse_live(work)
    return work


@contextlib.contextmanager
def opened(work: Path) -> Iterator[Path]:
    """The checked work folder, locked: one command at a time (and an ageing clean-up of a temporary folder leaves a locked one alone)."""
    work = checked(work)
    held = os.open(work, os.O_RDONLY | os.O_DIRECTORY)
    try:
        try:
            fcntl.flock(held, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            raise Refused(f"another command is running in {work}") from None
        yield work
    finally:
        os.close(held)


def clean(work: Path) -> None:
    """Stop the cluster if one is running and remove the work folder with all it holds: the copy, the database, the generated boards."""
    with opened(work) as work:
        stop_cluster(work)
        shutil.rmtree(work)


# ---------------------------------------------------------------- the copy of a board

@dataclass(frozen=True)
class Board:
    root: Path
    store: Path
    state: Path
    pages: Path | None


def board_at(work: Path, root: Path) -> Board:
    """The board copied to `root`, laid out as `data/board-data` (the store, inside the data repository), `state/` and `pages/`. Refused unless it is wholly inside the work folder:
    no link leads out of it, and each of its git repositories is its own."""
    if not root.is_dir():
        raise Refused(f"there is no board at {root}")
    root = root.resolve()
    if work not in root.parents:
        raise Refused(f"{root} is not inside the work folder {work}: the trial reads a copy there and nowhere else")
    for folder, dirs, files in os.walk(root):
        for name in (*dirs, *files):
            path = os.path.join(folder, name)
            if os.path.islink(path) and root not in Path(os.path.realpath(path)).parents:
                raise Refused(f"a link in the copy leads outside it: {os.path.relpath(path, root)}")
    store = root / "data" / "board-data"
    if not store.is_dir():
        raise Refused(f"{root} holds no data/board-data folder")
    for repo in (root / "data", root / "pages"):
        dot = repo / ".git"
        if not dot.exists():
            continue
        if not dot.is_dir() or (dot / "objects/info/alternates").exists() or (dot / "commondir").exists():
            raise Refused(f"{repo.name}/.git points at a repository outside the copy: copy a whole repository, not a worktree or a shared clone")
        if _git_rc(repo, "config", "--file", str(dot / "config"), "--get", "core.worktree") == 0:
            raise Refused(f"{repo.name}/.git sets core.worktree: unset it in the copy")
    pages = root / "pages"
    return Board(root, store, root / "state", pages if pages.is_dir() else None)


def _git_env() -> dict[str, str]:
    env = {k: v for k, v in os.environ.items() if k not in ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_OBJECT_DIRECTORY", "GIT_COMMON_DIR")}
    env["GIT_OPTIONAL_LOCKS"] = "0"      # a read writes nothing into the repository
    return env


def _git_rc(repo: Path, *args: str) -> int:
    return subprocess.run(["git", "-C", str(repo), *args], capture_output=True, env=_git_env(), timeout=60).returncode


def git(repo: Path, *args: str, data: bytes | None = None) -> bytes:
    """The output of one git command in `repo`; Refused when it fails (the message holds the sub-command and exit code only)."""
    r = subprocess.run(["git", "-C", str(repo), "-c", "core.quotepath=off", *args], input=data, capture_output=True, env=_git_env(), timeout=1800)
    if r.returncode:
        raise Refused(f"git {args[0]} failed in {repo} (exit {r.returncode})")
    return r.stdout


def item_files(store: Path) -> Iterator[tuple[str, Path]]:
    """(id, path) of every item file of the store, test items included."""
    for folder in sorted(store.glob("[a-z]")):
        for path in sorted(folder.glob("*.json")):
            if path.stem.isdigit():
                yield f"{folder.name}{path.stem}", path


def has_head(repo: Path) -> bool:
    return _git_rc(repo, "rev-parse", "--verify", "-q", "HEAD") == 0


def history(store: Path) -> tuple[str, list[tuple[str, int, list[str]]]]:
    """(the store's path inside its repository, ending in "/" or empty; [(commit, commit time, the .json files under the store it touched, relative to the store)] oldest first)."""
    if not has_head(store):
        return "", []
    prefix = git(store, "rev-parse", "--show-prefix").decode().strip()
    out = []
    log = git(store, "log", "--reverse", "--no-renames", "--name-only", "--format=%x01%H%x09%ct", "--", ".")
    for chunk in log.decode("utf-8", "replace").split("\x01")[1:]:
        head, _, rest = chunk.partition("\n")
        sha, _, ct = head.partition("\t")
        rels = [ln[len(prefix):] for ln in rest.splitlines() if ln.startswith(prefix) and ln.endswith(".json")]
        out.append((sha, int(ct or 0), rels))
    return prefix, out


def blobs(store: Path, wanted: list[str]) -> Iterator[bytes | None]:
    """The bytes of each `commit:path` of `wanted`, in order; None for one the commit does not hold (the commit removed the file)."""
    for at in range(0, len(wanted), 500):
        part = wanted[at:at + 500]
        buf = git(store, "cat-file", "--batch", data="".join(f"{w}\n" for w in part).encode())
        i = 0
        for _ in part:
            nl = buf.find(b"\n", i)
            if nl < 0:
                raise Refused("git gave fewer objects than asked")
            head = buf[i:nl].split()
            i = nl + 1
            if len(head) < 3 or head[1] != b"blob":
                yield None
                continue
            size = int(head[2])
            yield buf[i:i + size]
            i += size + 1


def parsed(text: str | bytes) -> object | None:
    """The JSON value of `text`, None when it is none (NaN and the infinities included: they are not JSON, and a database refuses them)."""
    try:
        return json.loads(text, parse_constant=_not_json)
    except (ValueError, RecursionError):
        return None


def _not_json(name: str):
    raise ValueError(name)


# ---------------------------------------------------------------- a scratch instance

EXAMPLE = Path(__file__).resolve().parents[2] / "stackshot.example.toml"
MEMBER, ADDRESS = "Sam", "trial@example.invalid"      # the invented board person of a generated board


def scratch_instance(folder: Path, repo: Path, store: Path, state: Path, brain: Path, port: int = 8020, extra: str = "", open_ui: bool = True, member: str = MEMBER,
                     example: Path = EXAMPLE, off: tuple[tuple[str, str, str], ...] = ()) -> dict[str, str]:
    """A config of its own under `folder` (made here) for code that reads one, with every path in it inside the work folder, and the environment that names it: the trial reads no config,
    session list, secret or page of the machine it runs on. `extra`: tables added at the end. `member`: the name the board's items give its person. `off`: (section, key, value) lines set besides."""
    for name in ("home", "secrets", "fleet/a", "touch", "state", "brain"):
        (folder / name).mkdir(parents=True, exist_ok=True)
    (folder / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "trial-box"}), encoding="utf-8")
    (folder / "fleet/a/sessions.json").write_text("{}", encoding="utf-8")
    (folder / "RULES.md").write_text("# rules\n\n" + "- a line so that the rulebook the server serves is not empty.\n" * 20, encoding="utf-8")
    key = folder / "secrets/ui-session.key"      # made here: a read-only server writes nothing, this file included
    if not key.exists():
        key.write_bytes(os.urandom(32))
        key.chmod(0o600)
    # the publisher names the store and the rendered board relative to the repository at import (web/publish.py), so both lie inside `repo`
    paths = {"repo": repo, "store": store, "markdown": repo / "board.md", "rules": folder / "RULES.md", "autonomy": folder / "autonomy.toml", "brain": brain,
             "fleet_names": folder / "session-names.tsv", "state": state, "secrets": folder / "secrets", "claude_credentials": folder / "home/none.json", "project_touch": folder / "touch"}
    text = example.read_text(encoding="utf-8")
    head = r'(\n\[\[members\]\][^\n]*\n'
    text, named = re.subn(head + r'name = )"[^"\n]*"', lambda m: m.group(1) + json.dumps(member), text, count=1)
    text, addressed = re.subn(head + r'[^\n]*\nemails = )\[[^\]\n]*\]', lambda m: m.group(1) + json.dumps([ADDRESS]), text, count=1)
    if not (named and addressed):
        raise Refused("the example config's members table is not as the trial expects it")
    for name, value in paths.items():
        text = _set_key(text, "paths", name, json.dumps(str(value)))
    text = _set_key(text, "server", "port", str(port))
    text = _set_key(text, "instance", "font_css", '""')      # a page asks nothing of another host
    text = _set_key(text, "auth", "ui_open", "true" if open_ui else "false")
    for section, key_name, literal in off:
        text = _set_key(text, section, key_name, literal)
    text = text.replace("\n[fleet]", '\n[fleet]\npublisher_letter = "a"', 1)
    text = "\n".join('session_links = ""' if ln.startswith("session_links") else ln for ln in text.split("\n"))
    (folder / "stackshot.toml").write_text(text + "\n" + extra, encoding="utf-8")
    return {"PATH": os.environ.get("PATH", os.defpath), "LANG": "C.UTF-8", "HOME": str(folder / "home"), "STACKSHOT_CONFIG": str(folder / "stackshot.toml"),
            "STACKSHOT_AUTH": "off", "STACKSHOT_FLEET_DIR": str(folder / "fleet"), "GIT_OPTIONAL_LOCKS": "0"}


def _set_key(text: str, section: str, key: str, literal: str) -> str:
    """`text` with the one `key = ...` line of [section] set to `literal`."""
    lines, inside, hits = text.split("\n"), False, []
    for i, line in enumerate(lines):
        if line.startswith("["):
            inside = line.split("#", 1)[0].strip() == f"[{section}]"
        elif inside and line.split("=", 1)[0].strip() == key and "=" in line:
            hits.append(i)
    if len(hits) != 1:
        raise Refused(f"the example config holds [{section}] {key} {len(hits)} times, not once")
    lines[hits[0]] = f"{key} = {literal}"
    return "\n".join(lines)


# ---------------------------------------------------------------- the throwaway cluster

def pg_bin(name: str) -> str | None:
    found = shutil.which(name)
    if found:
        return found
    hits = glob.glob(f"/usr/lib/postgresql/*/bin/{name}")
    return max(hits, key=lambda p: int(p.split("/")[4]) if p.split("/")[4].isdigit() else 0) if hits else None


def stop_cluster(work: Path) -> None:
    ctl = pg_bin("pg_ctl")
    data = work / "pg"
    if ctl and (data / "postmaster.pid").exists():
        subprocess.run([ctl, "-D", str(data), "-m", "immediate", "-w", "stop"], capture_output=True, timeout=120)


def db_user() -> str:
    return pwd.getpwuid(os.getuid()).pw_name


@contextlib.contextmanager
def cluster(work: Path) -> Iterator[str]:
    """The work folder's own PostgreSQL, started for the block and stopped after it: a local socket only (no network), sign-in by system user (`peer`), its data kept in `pg/` until `clean`.
    The server logs no statement, so no text of a board reaches its log. Yields the socket's folder."""
    if os.geteuid() == 0:
        raise Refused("PostgreSQL does not run as root: run this as a plain user")
    initdb, ctl = pg_bin("initdb"), pg_bin("pg_ctl")
    if not initdb or not ctl:
        raise Refused("PostgreSQL's server programs (initdb, pg_ctl) are not installed")
    data, sock = work / "pg", work / "s"
    if len(str(sock)) > SOCKET_MAX:
        raise Refused(f"the path of the work folder is too long for a socket: choose a shorter --work than {work}")
    sock.mkdir(mode=0o700, exist_ok=True)
    if not (data / "PG_VERSION").exists():
        r = subprocess.run([initdb, "-D", str(data), "-U", db_user(), "--auth-local=peer", "--auth-host=reject", "-E", "UTF8", "--locale=C"], capture_output=True, timeout=600)
        if r.returncode:
            raise Refused(f"initdb failed (exit {r.returncode})")
    stop_cluster(work)      # one a killed run left behind
    options = f"-c listen_addresses= -c unix_socket_directories={shlex.quote(str(sock))} -c port=5432 -c log_min_messages=fatal -c log_min_error_statement=panic"
    r = subprocess.run([ctl, "-D", str(data), "-o", options, "-l", str(work / "pg.log"), "-w", "-t", "120", "start"], capture_output=True, timeout=300)
    if r.returncode:
        raise Refused(f"PostgreSQL did not start (exit {r.returncode}; its log is {work / 'pg.log'})")
    try:
        yield str(sock)
    finally:
        stop_cluster(work)


def check_board(work: Path, board: Board, dbname: str, member: str = MEMBER) -> tuple[list[str], bool]:
    """Import the board into the database `dbname` and compare it, in this process: (the report's lines, whether anything differs). The environment names a scratch config first, since the
    dates come from the code that works them out today, which reads one; no path of that config points into the copy."""
    env = scratch_instance(work / "check", work / "check/repo", work / "check/repo/board-data", work / "check/state", work / "check/brain", member=member)
    kept = dict(os.environ)
    for name in [n for n in os.environ if n.startswith(("STACKSHOT_", "BOARD_MCP_"))]:
        del os.environ[name]
    os.environ.update(env)
    try:
        from stackshot.tools import board_trial_db      # here: it reads the config the environment now names
        with cluster(work) as sock:
            return board_trial_db.check(sock, board, dbname)
    finally:
        os.environ.clear()
        os.environ.update(kept)
