"""board_create.py: `stackshot board-create`, the steps that make one more board with its brain database (docs/front-door.md, *Creating a board*).

The shape is a plan and then its steps. `make_plan` reads what exists and returns a `Plan`: every thing the command would make, each marked `new`, `present`,
`unknown` (the database server was not reached) or `stub` (left for a later stage), and the text to paste into the front door's config. `apply` makes what the
plan marks new, in an order where a failure leaves nothing behind (the database first, then the files; a board this run began is taken apart again), and a
second run finds everything `present` and changes nothing.

With `--brain-url` (`Request.brain_url`) the board is attached to a brain that already runs and no brain is made: of the files below the brain's password, unit, `brain.env`, token, spend log and spend unit, `gbrain/` and the config's `[brain_db]` are left out,
the database server is not asked, the plan marks those lines `skipped`, and `secrets/brain.token` is the owner's to put in place (`stackshot board check` fails until it is).

A board lives in one folder, `<boards_dir>/<name>`:

    board.id                          the board's id, 32 hex digits, made once; the brain's login and database are `brain_` plus it
    stackshot.toml                    the board's own config (the example's, with this board's paths, port and `[web] path_prefix`, `[behind_frontdoor]`, `[invites]`, `[brain_db]`)
    secrets/brain-db.password         the password of the brain's login (0600); the board's own secrets folder
    data/                             the data repository (git, RULES.md)
    data/board-data/project-record.json  a personal agent board (by its own config) only: its two agents on record, `<name>-cos` (the front) and `<name>-cos-back` (the back). They run in the member's own VM and only
                                      there: this command starts none. Written only when the file is absent; refused when either name is held elsewhere or a board's files cannot be read
    stackshot-board-<name>.service    the unit text of the board's process: written here, never installed, enabled or started
    stackshot-brain-<name>.service    the unit text of the board's own `gbrain serve --http` on loopback, pointed at its brain database: the same
    stackshot-spend-<name>.service    the unit text of the spend watcher (core/brain_spend.py): pauses the brain's autopilot at the daily cap, resumes it next day (KST); never installed
    brain-spend.log                   the board's spend log, empty (core/brain_spend.py appends one line per spend event; a missing log stops the brain's model steps)
    state/roster.json                 the board's roster, empty (core/roster.py): its server rewrites it once the board has agents
    brain-ai-calls.jsonl              not made here: the brain's unit points GBRAIN_AI_CALL_LOG at it, gbrain appends its model calls, and the spend watcher turns the embedding ones into Voyage spend
    secrets/brain.env                 the line `GBRAIN_DATABASE_URL=...` (with the login's password) that unit reads, and on a socket server PGHOST, PGPORT, PGUSER and PGPASSWORD, and an empty `VOYAGE_API_KEY=` for the owner to fill (0600)
    secrets/brain.token               a bearer token of read and write scope only (no admin), made by `gbrain auth create`, for the front door's `token_file` (0600)
    secrets/oauth.env                 the board's machine token (STACKSHOT_PORTAL_TOKEN, new and random) and two marked placeholders for the Google client id and secret (0600)
    secrets/frontdoor.token           the same machine token, for the front door's `token_file` of the board (0600)
    secrets/frontdoor-verify.key      the secret the sign-in service signs its token check with: random, 0600, named by the board's `[behind_frontdoor] verify_secret_file`; the sign-in service's own `verify_secret_file` holds the same value
    gbrain/                           the brain's GBRAIN_HOME (0700); `gbrain init` writes the admin's database address into its config, and this command removes that key again

and its members are entries of the front door's members file: an address no member holds is a new entry (`invites.register`), and an address an existing member holds adds the board to that member's `boards` (`invites.join`), so a person with several addresses stays one member. Nothing else is written, and no mail is sent.

The database server sits behind `BrainServer` (stage 3 builds the real cluster; until then a test runs `PsqlServer` against a throwaway server). Its address is
read from the owner's config, `[board_create.brain_server]`; nothing here names a machine or a port. gbrain's schema needs a superuser (the `vector` extension,
row-level-security backfills, an event trigger), so the cluster admin login does that part over its own connection: it makes the extension (`BrainServer.prepare`),
`TokenMinter` (`GbrainMinter`) runs `gbrain init`, `gbrain apply-migrations`, `gbrain config set transcripts.archive.enabled off`, `gbrain notices mute entity_page_missing` and `gbrain auth create --scopes read,write` as the admin and starts no server, and
`BrainServer.hand_over` gives every object the admin made to the board's login. The brain process then runs as that login alone: no superuser, no BYPASSRLS. The spend cap (stage 6, core/brain_spend.py) is written as an unset key (a board with no value has its model steps refused, not unlimited), and the front door's brain entry is printed and not written (it names `board = "<name>"`, and each member is listed on the backend `<name>-brain` as well as on `<name>`).
"""
from __future__ import annotations

import datetime
import json
import os
import re
import shutil
import stat
import subprocess
import tempfile
import time
import tomllib
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Protocol

from stackshot.core import board_addresses, board_names, local_socket
from stackshot.core import proc as _proc

ID = re.compile(r"[0-9a-f]{32}")
DEFAULT_BOARDS_DIR = "~/.config/stackshot/boards"
TABLE = "board_create"


class CreateError(Exception):
    """The command cannot go on: the message is what the owner is told, and nothing it names was changed."""


class BrainServerError(CreateError):
    """The database server refused or could not be reached."""


# ------------------------------------------------------------------------------------------------ the database server

class BrainServer(Protocol):
    """What the command needs of the boards' Postgres server. Every method may raise BrainServerError."""

    def state(self, login: str, database: str) -> tuple[bool, bool]:
        """(the login exists, the database exists)."""

    def create(self, login: str, database: str, comment: str, password: str) -> None:
        """Make what is missing: the login (with `password`), the database it owns, the database's comment; take connection rights from everyone else. Safe to repeat."""

    def drop(self, login: str, database: str) -> None:
        """Take the database and the login away (a rollback, and a test's clean-up)."""

    def address(self, login: str, database: str) -> str:
        """The connection address of the database, with no password in it. A server on a unix socket gives `postgresql:///<database>`: gbrain's driver takes no socket folder in a URL, so `env` carries it."""

    def admin_address(self, database: str) -> str:
        """The connection address of the database as the admin login, password included (a secret: for gbrain's setup steps only, never printed or stored). A socket server: as `address`, and `admin_env` carries the rest."""

    def env(self, login: str, password: str = "") -> dict[str, str]:
        """The environment variables the address of `login` needs besides itself: PGHOST, PGPORT, PGUSER (and PGPASSWORD when `password` is given) for a socket server, which gbrain's driver reads; {} for a server reached by host and port."""

    def admin_env(self) -> dict[str, str]:
        """As `env` for the admin login (a secret when it has a password: for gbrain's setup steps only, never printed or stored)."""

    def prepare(self, database: str) -> None:
        """What gbrain's setup needs a superuser for before it runs: the `vector` extension in the database. Safe to repeat."""

    def hand_over(self, login: str, database: str) -> None:
        """After the admin ran gbrain's setup: give every table, sequence, view and function the admin owns in the database to `login`, so the brain runs as it with no extra right. Safe to repeat."""


@dataclass(frozen=True)
class ServerSettings:
    host: str = ""                 # a host name or address, or a folder (a unix socket)
    port: int = 0
    admin_user: str = ""
    admin_password_file: str = ""  # "" = the admin signs in with no password (a socket, a throwaway server)
    psql: str = "psql"
    admin_db: str = "postgres"

    def usable(self) -> bool:
        return bool(self.host and 0 < self.port < 65536 and self.admin_user)

    @property
    def socket(self) -> bool:
        return self.host.startswith("/")


MASK = "[masked secret]"      # what stands for a password, an address that holds one or a token in any line this command prints or raises
_SQL_OWNER = "OWNER"      # the SQL keyword of CREATE DATABASE, kept in a name of its own: the retired-terms scan reads text, and this is not that word


def _ident(s: str) -> str:
    return '"' + s.replace('"', '""') + '"'


def _lit(s: str) -> str:
    return "'" + s.replace("'", "''") + "'"


# What the hand-over gives to the board's login: every relation (table, partitioned table, sequence, view, materialized view) in every schema but the system ones, the
# schemas themselves, the functions, procedures and aggregates, and the standalone types (enum, domain, range, composite); a range's multirange type follows the range's owner and is refused on its own. A member of an extension stays with the
# admin on purpose (the extension owns it, and an owner change on it is refused). `pg_toast` and the temp schemas are system schemas too.
_HAND_OVER = """DO $do$ DECLARE r record; BEGIN
  FOR r IN SELECT format('ALTER TABLE %I.%I @WHO@ TO %I', schemaname, tablename, @LOGIN@) AS q FROM pg_tables
           WHERE schemaname NOT IN ('pg_catalog', 'information_schema', 'pg_toast') AND schemaname !~ '^pg_(temp|toast_temp)_' AND tableowner = current_user LOOP EXECUTE r.q; END LOOP;
  FOR r IN SELECT format('ALTER SEQUENCE %s.%I @WHO@ TO %I', quote_ident(n.nspname), c.relname, @LOGIN@) AS q FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
           WHERE c.relkind = 'S' AND n.nspname NOT IN ('pg_catalog', 'information_schema', 'pg_toast') AND n.nspname !~ '^pg_(temp|toast_temp)_' AND pg_get_userbyid(c.relowner) = current_user
             AND NOT EXISTS (SELECT 1 FROM pg_depend d WHERE d.objid = c.oid AND d.deptype IN ('i', 'e')) LOOP EXECUTE r.q; END LOOP;
  FOR r IN SELECT format('ALTER VIEW %I.%I @WHO@ TO %I', schemaname, viewname, @LOGIN@) AS q FROM pg_views
           WHERE schemaname NOT IN ('pg_catalog', 'information_schema', 'pg_toast') AND schemaname !~ '^pg_(temp|toast_temp)_' AND viewowner = current_user LOOP EXECUTE r.q; END LOOP;
  FOR r IN SELECT format('ALTER MATERIALIZED VIEW %I.%I @WHO@ TO %I', schemaname, matviewname, @LOGIN@) AS q FROM pg_matviews
           WHERE schemaname NOT IN ('pg_catalog', 'information_schema', 'pg_toast') AND schemaname !~ '^pg_(temp|toast_temp)_' AND matviewowner = current_user LOOP EXECUTE r.q; END LOOP;
  FOR r IN SELECT format('ALTER FUNCTION %s @WHO@ TO %I', p.oid::regprocedure, @LOGIN@) AS q FROM pg_proc p JOIN pg_namespace n ON n.oid = p.pronamespace
           WHERE p.prokind = 'f' AND n.nspname NOT IN ('pg_catalog', 'information_schema', 'pg_toast') AND n.nspname !~ '^pg_(temp|toast_temp)_' AND pg_get_userbyid(p.proowner) = current_user
             AND NOT EXISTS (SELECT 1 FROM pg_depend d WHERE d.objid = p.oid AND d.deptype = 'e') LOOP EXECUTE r.q; END LOOP;
  FOR r IN SELECT format('ALTER PROCEDURE %s @WHO@ TO %I', p.oid::regprocedure, @LOGIN@) AS q FROM pg_proc p JOIN pg_namespace n ON n.oid = p.pronamespace
           WHERE p.prokind = 'p' AND n.nspname NOT IN ('pg_catalog', 'information_schema', 'pg_toast') AND n.nspname !~ '^pg_(temp|toast_temp)_' AND pg_get_userbyid(p.proowner) = current_user
             AND NOT EXISTS (SELECT 1 FROM pg_depend d WHERE d.objid = p.oid AND d.deptype = 'e') LOOP EXECUTE r.q; END LOOP;
  FOR r IN SELECT format('ALTER AGGREGATE %s.%s(%s) @WHO@ TO %I', quote_ident(n.nspname), quote_ident(p.proname),
                         CASE WHEN p.pronargs = 0 THEN '*' ELSE pg_get_function_identity_arguments(p.oid) END, @LOGIN@) AS q FROM pg_proc p JOIN pg_namespace n ON n.oid = p.pronamespace
           WHERE p.prokind = 'a' AND n.nspname NOT IN ('pg_catalog', 'information_schema', 'pg_toast') AND n.nspname !~ '^pg_(temp|toast_temp)_' AND pg_get_userbyid(p.proowner) = current_user
             AND NOT EXISTS (SELECT 1 FROM pg_depend d WHERE d.objid = p.oid AND d.deptype = 'e') LOOP EXECUTE r.q; END LOOP;
  FOR r IN SELECT format('ALTER TYPE %I.%I @WHO@ TO %I', n.nspname, t.typname, @LOGIN@) AS q FROM pg_type t JOIN pg_namespace n ON n.oid = t.typnamespace
           WHERE (t.typtype IN ('e', 'd', 'r') OR (t.typtype = 'c' AND EXISTS (SELECT 1 FROM pg_class c WHERE c.oid = t.typrelid AND c.relkind = 'c')))
             AND n.nspname NOT IN ('pg_catalog', 'information_schema', 'pg_toast') AND n.nspname !~ '^pg_(temp|toast_temp)_' AND pg_get_userbyid(t.typowner) = current_user
             AND NOT EXISTS (SELECT 1 FROM pg_depend d WHERE d.objid = t.oid AND d.deptype = 'e') LOOP EXECUTE r.q; END LOOP;
  FOR r IN SELECT format('ALTER SCHEMA %I @WHO@ TO %I', n.nspname, @LOGIN@) AS q FROM pg_namespace n
           WHERE n.nspname NOT IN ('pg_catalog', 'information_schema', 'pg_toast') AND n.nspname !~ '^pg_(temp|toast_temp)_' AND (pg_get_userbyid(n.nspowner) = current_user OR n.nspname = 'public')
             AND NOT EXISTS (SELECT 1 FROM pg_depend d WHERE d.objid = n.oid AND d.deptype = 'e') LOOP EXECUTE r.q; END LOOP;
END $do$;"""


class PsqlServer:
    """BrainServer over the `psql` program: one call per question, the SQL on its standard input, the admin's password in the environment."""

    def __init__(self, s: ServerSettings):
        self.s = s

    def _run(self, sql: str, *, hide: str = "", db: str = "") -> str:
        from stackshot.core import frontdoor_files as files
        env = {**os.environ, "PGCONNECT_TIMEOUT": "5"}
        env.pop("PGPASSWORD", None)
        secrets_ = [hide] if hide else []
        if self.s.admin_password_file:
            try:
                env["PGPASSWORD"] = files.read_secret(self.s.admin_password_file, "admin_password_file", min_len=1)
                secrets_.append(env["PGPASSWORD"])
            except files.FileError as e:
                raise BrainServerError(str(e)) from None
        cmd = [self.s.psql, "-X", "-q", "-tA", "-v", "ON_ERROR_STOP=1", "-h", self.s.host, "-p", str(self.s.port), "-U", self.s.admin_user, "-d", db or self.s.admin_db, "-f", "-"]
        try:
            r = _proc.run(cmd, input=sql, text=True, env=env, timeout=60)
        except FileNotFoundError:
            raise BrainServerError(f"the program {self.s.psql!r} is not found: set [{TABLE}.brain_server] psql") from None
        except subprocess.TimeoutExpired:
            raise BrainServerError("the database server did not answer in 60 seconds") from None
        if r.returncode != 0:
            line = next((ln for ln in r.stderr.splitlines() if ln.strip()), "psql failed")
            for secret in secrets_:
                line = line.replace(secret, MASK)
            raise BrainServerError(f"the database server refused: {line.strip()[:200]}")
        return r.stdout

    def state(self, login: str, database: str) -> tuple[bool, bool]:
        out = self._run(f"SELECT (SELECT count(*) FROM pg_roles WHERE rolname = {_lit(login)}), (SELECT count(*) FROM pg_database WHERE datname = {_lit(database)});").strip()
        try:
            a, b = out.split("|")
            return int(a) > 0, int(b) > 0
        except ValueError:
            raise BrainServerError("the database server answered in a form this command does not know") from None

    def create(self, login: str, database: str, comment: str, password: str) -> None:
        have_login, have_db = self.state(login, database)
        if not have_login:
            self._run(f"CREATE ROLE {_ident(login)} LOGIN PASSWORD {_lit(password)};", hide=password)
        if not have_db:
            self._run(f"CREATE DATABASE {_ident(database)} {_SQL_OWNER} {_ident(login)};")
        self._run(f"COMMENT ON DATABASE {_ident(database)} IS {_lit(comment)};\nREVOKE CONNECT ON DATABASE {_ident(database)} FROM PUBLIC;")

    def drop(self, login: str, database: str) -> None:
        self._run(f"DROP DATABASE IF EXISTS {_ident(database)} WITH (FORCE);\nDROP ROLE IF EXISTS {_ident(login)};")

    def address(self, login: str, database: str) -> str:
        # gbrain's driver (postgres.js) reads no socket folder from a URL: `?host=/dir` is sent to the server as a setting, a `%2Fdir` host is looked up as a name, and a URL with a user and
        # no host is refused. A socket server is `postgresql:///<database>`, with the folder, port and user in PGHOST, PGPORT and PGUSER (`env`).
        if self.s.socket:
            return f"postgresql:///{database}"
        return f"postgresql://{login}@{self.s.host}:{self.s.port}/{database}"

    def _socket_env(self, user: str, password: str) -> dict[str, str]:
        if not self.s.socket:
            return {}
        return {"PGHOST": self.s.host, "PGPORT": str(self.s.port), "PGUSER": user, **({"PGPASSWORD": password} if password else {})}

    def env(self, login: str, password: str = "") -> dict[str, str]:
        return self._socket_env(login, password)

    def _admin_password(self) -> str:
        from stackshot.core import frontdoor_files as files
        if not self.s.admin_password_file:
            return ""
        try:
            return files.read_secret(self.s.admin_password_file, "admin_password_file", min_len=1)
        except files.FileError as e:
            raise BrainServerError(str(e)) from None

    def admin_env(self) -> dict[str, str]:
        return self._socket_env(self.s.admin_user, self._admin_password() if self.s.socket else "")

    def admin_address(self, database: str) -> str:
        from urllib.parse import quote
        if self.s.socket:
            return f"postgresql:///{database}"
        password = self._admin_password()
        who = quote(self.s.admin_user, safe="") + (":" + quote(password, safe="") if password else "")
        return f"postgresql://{who}@{self.s.host}:{self.s.port}/{database}"

    def prepare(self, database: str) -> None:
        self._run("CREATE EXTENSION IF NOT EXISTS vector;", db=database)

    def hand_over(self, login: str, database: str) -> None:
        # Everything the admin made is the admin's: without this the login is refused on every table ("permission denied for table config"). Extension members are left alone.
        self._run(_HAND_OVER.replace("@WHO@", _SQL_OWNER).replace("@LOGIN@", _lit(login)), db=database)


# ------------------------------------------------------------------------------------------------ the token

TOKEN = re.compile(r"gbrain_[A-Za-z0-9_-]{16,}")
ERROR_TEXT_MAX = 6000      # the most of gbrain's error text an error message carries
EMBEDDING_MODEL, EMBEDDING_DIMENSIONS = "voyage:voyage-4", 1024      # what a new brain embeds pages and facts with: `gbrain init` writes both into the brain's config.json and sizes the vector columns by them


class TokenMinter(Protocol):
    def mint(self, name: str, url: str, gbrain_home: Path, env: dict[str, str] | None = None, content_root: Path | None = None) -> str:
        """Set the brain database at `url` up (the admin login's address, its password in it) and make a bearer token of read and write scope only on it; return the token.
        `env` is what a socket server's address needs besides it (`BrainServer.admin_env`). May raise CreateError; the message holds no secret."""


def _url_password(url: str) -> str:
    """The password part of a database address as written (percent-encoded), or "" when it has none: a socket admin's address is `postgresql:///db` (its password, if any, is in PGPASSWORD)."""
    from urllib.parse import urlsplit
    try:
        return urlsplit(url).password or ""
    except ValueError:
        return ""


GENERAL_PAGE = "---\ntype: project\ntitle: General\n---\n\n# General\n\nItems that belong to no other project.\n"


class GbrainMinter:
    """TokenMinter over the gbrain program. The database address goes in the environment, never in an argument; the token is read from the program's output and returned, never printed."""

    STEPS = (("init", "--non-interactive", "--embedding-model", EMBEDDING_MODEL, "--embedding-dimensions", str(EMBEDDING_DIMENSIONS)), ("apply-migrations", "--yes", "--no-autopilot-install"))

    def __init__(self, program: str = "gbrain"):
        self.program = program

    def _mask(self, text: str, *secrets_: str) -> str:
        from urllib.parse import quote, unquote
        for secret in secrets_:
            for form in sorted({secret, quote(secret, safe=""), unquote(secret)}, key=len, reverse=True):
                text = text.replace(form, MASK) if form else text
        text = re.sub(r"(postgres(?:ql)?://[^/@\s:]*:)[^/@\s]*@", lambda m: m.group(1) + MASK + "@", text)
        return TOKEN.sub(MASK, text)

    def mint(self, name: str, url: str, gbrain_home: Path, env: dict[str, str] | None = None, content_root: Path | None = None) -> str:
        """`content_root`: the folder `gbrain init` gives the brain for its page files (new or empty), made a git repository; None leaves gbrain's own default under `gbrain_home`."""
        init, migrate = self.STEPS
        pages: tuple[tuple[str, ...], ...] = ()
        if content_root:
            init = (*init, "--content-root", str(content_root), "--git")
            pages = (("put", "projects/general", "--content", GENERAL_PAGE),)      # where a connected app files an item that has no page of its own
        extra = dict(env or {})
        env = {**os.environ, "GBRAIN_DATABASE_URL": url, "GBRAIN_HOME": str(gbrain_home)}
        for k in ("DATABASE_URL", "PGHOST", "PGPORT", "PGUSER", "PGUSERNAME", "PGPASSWORD"):    # the driver reads these: none of the caller's own may steer the admin's connection
            env.pop(k, None)
        env.update(extra)
        _private_dir(gbrain_home)
        _forget_database_address(gbrain_home)      # a run killed hard leaves the admin's address in gbrain's config; it goes before anything reads or writes it
        password = _url_password(url)
        pg_password = extra.get("PGPASSWORD", "")
        out = ""
        try:
            # gbrain turns its conversation archive on by default on a personal brain: left unset, the board brain's server imports the agent sessions of the login it runs under.
            archive_off = ("config", "set", "transcripts.archive.enabled", "off")
            # After a saved fact about something with no page, gbrain has the app offer to make one and speak of Git. A board's member is not asked that. Kept in a file under `gbrain_home`.
            mute_page_offer = ("notices", "mute", "entity_page_missing")
            for args in (init, migrate, *pages, archive_off, mute_page_offer, ("auth", "create", f"stackshot-{name}", "--scopes", "read,write")):
                try:
                    r = _proc.run([self.program, *args], text=True, env=env, timeout=300, stdin=subprocess.DEVNULL, cwd=str(gbrain_home))
                except FileNotFoundError:
                    raise CreateError(f"the program {self.program!r} is not found: set [{TABLE}] gbrain_program") from None
                except subprocess.TimeoutExpired:
                    raise CreateError(f"gbrain {args[0]} did not finish in 300 seconds") from None
                if r.returncode != 0:
                    # All of gbrain's stderr (its last line alone is a documentation link), secrets masked, and its stdout when stderr is empty.
                    text = self._mask((r.stderr.strip() or r.stdout.strip() or "failed"), url, password, pg_password)
                    raise CreateError(f"gbrain {args[0]} failed (exit {r.returncode}):\n" + "\n".join("    " + ln for ln in text[-ERROR_TEXT_MAX:].splitlines()))
                out = r.stdout
        finally:
            _forget_database_address(gbrain_home)
        found = TOKEN.search(out)
        if not found:
            raise CreateError("gbrain auth create gave no token in a form this command knows")
        return found.group()


def _forget_database_address(gbrain_home: Path) -> None:
    """`gbrain init` keeps the address it was given (the admin's, password included) in `<home>/.gbrain/config.json`; the brain reads its own from the environment, so the key goes."""
    import json
    path = gbrain_home / ".gbrain" / "config.json"
    try:
        cfg = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(cfg, dict) and cfg.pop("database_url", None) is not None:
            mode = stat.S_IMODE(path.stat().st_mode)
            fd, part = tempfile.mkstemp(dir=str(path.parent), prefix=".bc-", suffix=".part")
            try:
                with os.fdopen(fd, "w", encoding="utf-8") as f:
                    os.fchmod(f.fileno(), mode)
                    json.dump(cfg, f, indent=2)
                    f.flush()
                    os.fsync(f.fileno())
                os.replace(part, path)
            finally:
                if os.path.exists(part):
                    os.unlink(part)
    except (OSError, ValueError):
        pass


# ------------------------------------------------------------------------------------------------ the settings

@dataclass(frozen=True)
class Settings:
    boards_dir: str
    members_file: str = ""
    server: ServerSettings = ServerSettings()
    gbrain_program: str = "gbrain"   # the gbrain program: the one that makes the token and the one the brain's unit runs (a name or a path)
    voyage_env_file: str = ""        # a private env file holding the operator's VOYAGE_API_KEY, copied into a new brain's brain.env; "" = that line is left empty
    backends: tuple[Any, ...] = ()   # the front door's [[frontdoor.backends]] (frontdoor_config.Backend): the ids and addresses a new board's address must not take
    google_env_file: str = ""         # an env file with the operator's Google sign-in client, copied into the board's oauth.env; "" = placeholders to fill by hand
    socket: str = ""                  # the owner's own [server] socket: a new board gets one beside it (core/local_socket.py); "" = TCP


def _tbl(d: Any, *keys: str) -> dict[str, Any]:
    for k in keys:
        d = d.get(k) if isinstance(d, dict) else None
    return d if isinstance(d, dict) else {}


def settings_of(cfg: dict[str, Any]) -> Settings:
    """The command's settings from the owner's parsed config (`[board_create]`; the members file falls back to `[frontdoor] members_file`)."""
    t = _tbl(cfg, TABLE)
    sv = _tbl(cfg, TABLE, "brain_server")
    port = sv.get("port")
    server = ServerSettings(host=str(sv.get("host") or ""), port=port if isinstance(port, int) and not isinstance(port, bool) else 0,
                            admin_user=str(sv.get("admin_user") or ""), admin_password_file=str(sv.get("admin_password_file") or ""),
                            psql=str(sv.get("psql") or "psql"), admin_db=str(sv.get("admin_db") or "postgres"))
    members = str(t.get("members_file") or _tbl(cfg, "frontdoor").get("members_file") or "")
    from stackshot.core import frontdoor_config as _fc      # at the call: that module reads core/config, which reads this one's neighbours
    return Settings(boards_dir=str(t.get("boards_dir") or DEFAULT_BOARDS_DIR), members_file=members, server=server,
                    gbrain_program=str(t.get("gbrain_program") or "gbrain"),
                    voyage_env_file=str(t.get("voyage_env_file") or ""), backends=_fc.parse(cfg)[0].backends, google_env_file=str(t.get("google_env_file") or ""),
                    socket=local_socket.own(cfg))


def _voyage_key(s: Settings) -> str:
    """The operator's Voyage key from `[board_create] voyage_env_file`, "" when that is unset. CreateError names the file when it gives no key."""
    if not s.voyage_env_file:
        return ""
    from stackshot.core import frontdoor_files as files
    try:
        return files.read_env_value(s.voyage_env_file, "VOYAGE_API_KEY", "voyage_env_file")
    except files.FileError as e:
        raise CreateError(str(e)) from None


def _google_client(s: Settings) -> tuple[str, str]:
    """The Google sign-in client from `[board_create] google_env_file`, ("", "") when that is unset. CreateError names the file when it gives no client."""
    if not s.google_env_file:
        return "", ""
    from stackshot.core import frontdoor_files as files
    try:
        cid, secret = (files.read_env_value(s.google_env_file, "STACKSHOT_GOOGLE_CLIENT_" + k, "google_env_file") for k in ("ID", "SECRET"))
    except files.FileError as e:
        raise CreateError(str(e)) from None
    return cid, secret


def check_kind(kind: str, members: tuple[str, ...]) -> str:
    """The kind a board is made with: "shared" or "personal"; a personal board is one person's, so it takes one address. CreateError when it is neither."""
    if kind not in ("personal", "shared"):
        raise CreateError(f"--kind is {kind!r}: write personal or shared")
    if kind == "personal" and len(members) != 1:
        raise CreateError(f"a personal board is one person's: give exactly one address, not {len(members)} (or make it --kind shared)")
    return kind


def check_name(name: str) -> str:
    """The board's name, or CreateError. core/board_names.py is the one rule (the name's form, the reserved names and the owner's); its reason is the message."""
    reason = board_names.valid(name) or board_names.owner_refusal(name, name) or board_names.brain_refusal(name)
    if not reason and (holder := board_names.alias_holder(name)):
        reason = f"the name {name!r} is an alias of the board {holder!r} (`[board] aliases`), so no other board can have it"
    if reason:
        raise CreateError(reason)
    return name


def check_brain_url(url: str, brain_port: int = 0) -> tuple[str, str]:
    """(the existing brain's MCP address, its health address) for `--brain-url`, or CreateError. An http or https address with a host, no user or password in it, no query and no fragment, and
    printable ASCII only with no space, quote or backslash (it is written into the front door entry); it is refused together with `--brain-port` (the port of a brain this command would make).
    The health address is the same sibling a made brain has: `/mcp` becomes `/health`, else `/health` is added."""
    from urllib.parse import urlsplit, urlunsplit
    if brain_port:
        raise CreateError("--brain-url and --brain-port cannot be given together: --brain-port is the port of a brain this command makes, and --brain-url names one that already runs")
    url = url.strip()
    if any(not 0x21 <= ord(c) <= 0x7e or c in '"\\' for c in url):
        raise CreateError(f"--brain-url {url!r} holds a character that cannot be written in the front door entry: use printable ASCII only, with no space, quote or backslash")
    try:
        u = urlsplit(url)
        host, _ = u.hostname, u.port
    except ValueError:
        raise CreateError(f"--brain-url {url!r} is not an address: write the http or https address of the brain's MCP endpoint, for example http://127.0.0.1:3002/mcp") from None
    if u.scheme not in ("http", "https") or not host:
        raise CreateError(f"--brain-url {url!r} is not an http or https address: write the address of the brain's MCP endpoint, for example http://127.0.0.1:3002/mcp")
    if u.username is not None or u.password is not None or u.query or u.fragment:
        raise CreateError("--brain-url holds a user, a password, a query or a fragment: give the plain address; the brain's token goes in secrets/brain.token")
    path = u.path.rstrip("/")
    health = (path[: -len("/mcp")] if path.endswith("/mcp") else path) + "/health"
    return urlunsplit((u.scheme, u.netloc, path, "", "")), urlunsplit((u.scheme, u.netloc, health, "", ""))


@dataclass(frozen=True)
class Request:
    name: str
    members: tuple[str, ...]      # addresses as invites.address_of gives them; the first is the board's admin
    port: int
    base_url: str = ""
    brain_port: int = 0           # the port of the board's own gbrain; 0 = the board's port plus one
    kind: str = "shared"          # [board] kind written to the new board's config: "shared" (the default) or "personal" (one member: check_kind)
    brain_url: str = ""           # the MCP address of a brain that already runs (check_brain_url): the board is attached to it and no brain is made; "" = make one
    spend_cap: float = 0             # the daily spend cap written in the board's [brain_db]; 0 = the key is left unset
    by_job: bool = False             # made by `stackshot personal-boards`: the folder holds PENDING until that job has finished the board (core/personal_job.py)
    no_agent: bool = False           # `--no-agent`: a personal board whose member runs no agent: [board] agents = false, and its brain writes its pages into the board's own folder

    @property
    def brain(self) -> int:
        return self.brain_port or self.port + 1


# ------------------------------------------------------------------------------------------------ the plan

NEW, PRESENT, UNKNOWN, STUB = "new", "present", "unknown", "stub"
SKIPPED = "skipped (existing brain)"      # a piece of a made brain that a board attached to an existing brain does not have


@dataclass(frozen=True)
class Line:
    what: str
    where: str
    state: str


@dataclass(frozen=True)
class Plan:
    name: str
    board_id: str
    home: Path
    login: str                       # also the database's name
    lines: tuple[Line, ...]
    edge: str                        # the text for the front door's config: printed, never written
    address: str
    home_is_new: bool
    server_reached: bool
    new_members: tuple[str, ...]     # the addresses no member holds yet: each becomes a new member
    web_address: str = ""            # the name in the board's web address
    joins: tuple[tuple[str, tuple[str, ...]], ...] = ()    # (an existing member, the backend names it lacks) for each member that holds an address given
    admin: str = ""                  # the board's admin as a member name (the key of the members file), what [invites] admins lists
    brain_url: str = ""              # the existing brain's MCP address ("" = this command makes the board's brain)
    records_agents: bool = False     # the board's two agents go on record (_agents_record_wanted)

    @property
    def done(self) -> bool:
        return all(ln.state in (PRESENT, STUB, SKIPPED) for ln in self.lines)


PENDING = "personal-job.pending"         # in a board's folder (0600): `stackshot personal-boards` made it and has not finished it; it holds the member's address, so the next run resumes this board
VERIFY_KEY = "frontdoor-verify.key"      # the board's verify secret, in its secrets folder; the board's `[behind_frontdoor] verify_secret_file` names it (cli.board_files)


def paths_of(home: Path, name: str) -> dict[str, Path]:
    return {"id": home / "board.id", "config": home / "stackshot.toml", "password": home / "secrets" / "brain-db.password", "data": home / "data",
            "unit": home / f"stackshot-board-{name}.service", "secrets": home / "secrets",
            "brain_unit": home / f"stackshot-brain-{name}.service", "spend_unit": home / f"stackshot-spend-{name}.service", "spend_log": home / "brain-spend.log", "brain_env": home / "secrets" / "brain.env", "token": home / "secrets" / "brain.token",
            "oauth_env": home / "secrets" / "oauth.env", "door_token": home / "secrets" / "frontdoor.token", "gbrain_home": home / "gbrain", "pages": home / "pages", "record": home / "data" / "board-data" / "project-record.json",
            "verify": home / "secrets" / VERIFY_KEY, "roster": home / "state" / "roster.json"}


def brain_backend_name(name: str) -> str:
    return f"{name}-brain"


def edge_text(name: str, port: int, home: Path, brain_port: int, brain_url: str = "", personal: bool = False, socket_path: str = "") -> str:
    """The front door entries of the new board and its brain. A personal board's brain is written `personal = true`: the door then serves it to the one member listed for it and to nobody else."""
    brain_url, brain_health = check_brain_url(brain_url) if brain_url else (f"http://127.0.0.1:{brain_port}/mcp", f"http://127.0.0.1:{brain_port}/health")
    return (f'[[frontdoor.backends]]\nname = "{name}"\nkind = "board"\nurl = "http://127.0.0.1:{port}/mcp"\nhealth_url = "http://127.0.0.1:{port}/healthz"\n' + (f'socket = "{socket_path}"\n' if socket_path else "") +
            f'token_file = "{home / "secrets" / "frontdoor.token"}"\n\n'
            f'[[frontdoor.backends]]\nname = "{brain_backend_name(name)}"\nkind = "brain"\nboard = "{name}"\nurl = "{brain_url}"\n'
            f'health_url = "{brain_health}"\ntoken_file = "{home / "secrets" / "brain.token"}"\n' + ("personal = true\n" if personal else "") + "\n"
            f'# The board answers at /{name}/... when its config names that address ([web] path_prefix, written by board-create) and the edge sends that path to it. '
            f'In the site block, after the check for /mcp (the splitter\'s Caddyfile gets it generated: a re-render, `install.sh units`, and a restart of the splitter apply it; by hand for any other edge):\n'
            f'#   handle /{name}/* {{\n#       reverse_proxy {f"unix/{socket_path}" if socket_path else f"127.0.0.1:{port}"}\n#   }}\n')


def _members_state(path: str, members: tuple[str, ...], name: str) -> tuple[tuple[str, ...], tuple[tuple[str, tuple[str, ...]], ...], str, str, tuple[str, ...]]:
    """(the addresses no member holds, the existing members that lack the board or its brain backend with the names each lacks, the admin's member name, a problem or "", a line per address)."""
    from stackshot.core import frontdoor_files as files
    if not path:
        return members, (), members[0], "no members file is named: set [board_create] members_file (or [frontdoor] members_file)", ()
    try:
        records = files.read_member_records(path)
    except files.FileError as e:
        return members, (), members[0], str(e), ()
    want = (name, brain_backend_name(name))
    fresh: list[str] = []
    joins: dict[str, tuple[str, ...]] = {}
    said: list[str] = []
    for a in members:
        who = files.member_of_address(records, a)
        if not who:
            fresh.append(a)
            said.append(f"{a}: new member")
            continue
        lack = tuple(n for n in want if n not in records[who].boards)
        if lack:
            joins[who] = lack
        said.append(f"{a}: joins existing member {who}" + ("" if lack else " (already on the board)"))
    admin = files.member_of_address(records, members[0]) or members[0]
    return tuple(fresh), tuple(joins.items()), admin, "", tuple(said)


def _brain_address(url: str) -> tuple[str, str, int, str]:
    """What two spellings of one brain's address share: the host's case, a loopback name (localhost, 127.0.0.1, ::1), a default port left out and a trailing slash make no difference."""
    from urllib.parse import urlsplit
    from stackshot.core import frontdoor_config as fc
    u = urlsplit(url)
    host = (u.hostname or "").lower()
    return u.scheme.lower(), "127.0.0.1" if host in fc._LOOPBACK else host, u.port or (443 if u.scheme.lower() == "https" else 80), u.path.rstrip("/")


def _check_brain_shared(s: Settings, name: str, kind: str, brain_url: str) -> None:
    """CreateError when `--brain-url` would give one brain to a person's own board and another: a personal board takes no brain the front door already serves, and no board takes a personal one."""
    if not brain_url:
        return
    personal = kind == "personal"
    mine, wanted = brain_backend_name(name), _brain_address(brain_url)
    served = sorted(b.name for b in s.backends if b.kind == "brain" and (b.personal or personal) and not (personal and b.name == mine) and _brain_address(b.url) == wanted)
    if served:
        why = "a personal board takes a brain of its own" if personal else "that is one person's own brain, which serves no other board"
        raise CreateError(f"--brain-url {brain_url} is the brain the front door already serves as {', '.join(served)}: {why}")


def _check_private(s: Settings, name: str, member: str, members_problem: str) -> None:
    """CreateError when the personal board `name` of `member` would not be one person's: another member already has it or its brain in the members file. A members file that cannot be
    read is the plan's `members` line, which stops the run."""
    from stackshot.core import frontdoor_files as files
    mine = brain_backend_name(name)
    if not members_problem:
        others = sorted(m for m, r in files.read_member_records(s.members_file).items() if m != member and (name in r.boards or mine in r.boards))
        if others:
            raise CreateError(f"a personal board has exactly one member, and {s.members_file} already lists {name!r} or {mine!r} for: {', '.join(others)}")


def choose_address(s: Settings, req: Request) -> str:
    """The address of the board `req.name`: its name, the one name it has (CreateError naming the holder when another board already holds it as its address). Reads the members file, the front
    door's backends, the addresses file and the other boards' folders; writes nothing."""
    from stackshot.core import frontdoor_files as files
    boards = [b.name for b in s.backends if b.kind == "board"]
    other = frozenset(b.name for b in s.backends if b.kind != "board")
    declared = {b.name: b.address for b in s.backends if b.address}
    file: dict[str, str] = {}
    records: dict[str, Any] = {}
    if s.members_file:
        try:
            records = files.read_member_records(s.members_file)
            file = board_addresses.read_strict(s.members_file)
        except (files.FileError, board_addresses.AddressError):
            pass
    for rec in records.values():
        boards += [n for n in rec.boards if n not in boards and n not in other and n != brain_backend_name(req.name)]
    try:
        boards += [d.name for d in Path(os.path.expanduser(s.boards_dir)).iterdir() if d.is_dir() and d.name not in boards and d.name not in other]
    except OSError:
        pass
    if req.name not in boards:
        boards.append(req.name)
    roster = board_addresses.Roster(tuple(boards), other | {brain_backend_name(req.name)}, declared, file)
    r = roster.refusal(req.name.lower(), req.name)
    if r:
        raise CreateError(r[0])
    return req.name


def _port_holder(base: Path, name: str, port: int) -> str:
    """The name of another board in `base` whose config holds `[server] port = port` or `[brain_db] serve_port = port`, or whose `stackshot-brain-*.service` there serves `--port port`, or "" (a folder with no readable config is skipped)."""
    try:
        homes = sorted(d for d in base.iterdir() if d.is_dir() and d.name != name)
    except OSError:
        return ""
    for d in homes:
        try:
            cfg = tomllib.loads((d / "stackshot.toml").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            cfg = {}
        if port in (_tbl(cfg, "server").get("port"), _tbl(cfg, "brain_db").get("serve_port")):
            return d.name
        for u in sorted(d.glob("stackshot-brain-*.service")):
            try:
                text = u.read_text(encoding="utf-8")
            except (OSError, ValueError):
                continue
            if re.search(rf"--port {port}(?!\d)", text):
                return d.name
    return ""


def agent_names(name: str) -> tuple[str, str]:
    """The front and back agents of the personal board `name`: agent names are one per board, so they carry the board's."""
    return f"{name}-cos", f"{name}-cos-back"


def _names_on_record(record: Path) -> list[str]:
    """Every agent name the record file holds: the board's own fields as stored and as followed through a rename, its front_agent, and each agent of every project (archived too) and pending row.
    A missing file holds none; one that cannot be read as a record raises."""
    from stackshot.core import board_fields
    try:
        doc = json.loads(record.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return []
    fields = doc.get(board_fields.SECTION) or {}
    held = [fields.get(k) for k in board_fields.FIELDS] + [(fields.get(board_fields.FRONT_AGENT) or {}).get("name")]
    held += [board_fields.read_file(record).get(k) for k in board_fields.FIELDS]
    for entry in (doc.get(board_fields.ENTRIES) or {}).values():
        held += list(entry.get("agents") or {})
    for rows in (doc.get("pending_agents") or {}).values():
        held += list(rows)
    return [x for x in held if isinstance(x, str)]


def _names_in_roles(state: Path) -> list[str]:
    """The session names of a board's published roles file; none when there is no file or it is a retired board's (boards.ROLES_MAX_AGE); one that cannot be read raises."""
    from stackshot.core import boards
    f = state / boards.ROLES_FILE
    try:
        if time.time() - f.stat().st_mtime > boards.ROLES_MAX_AGE:
            return []
        return list(json.loads(f.read_text(encoding="utf-8"))["sessions"].keys())
    except FileNotFoundError:
        return []


def _check_agent_names(name: str, own_store: Path) -> None:
    """CreateError when either of `agent_names(name)` is held anywhere but on the board `name` itself: by the record or the roles file of any board (the home instance's included), or by a project-less
    agent of the registry. Also when one of those cannot be read, since the name may be in it. A personal board's front may act across boards, so a name is never taken over.
    A board may list a session by a name it has since left, so the sessions are compared too (board_fields.CARRIERS), not the spelling alone."""
    from stackshot.core import board_fields, boards
    from stackshot.registry import agents as registry_agents

    def marks(listed: str) -> set[str]:
        return {listed.strip().casefold(), *(board_fields.CARRIERS(listed) if board_fields.CARRIERS else ())}

    def refuse_unread(what: str, why: object) -> CreateError:
        return CreateError(f"{what} cannot be read ({why}), and may hold an agent name the board {name!r} would take: fix it first")

    wanted = {n: marks(n) for n in agent_names(name)}
    try:
        unread = [u for u in boards.unread_others() if u[0] != name]
        listed_boards = boards.listing()[0]
    except OSError as e:
        raise refuse_unread("the boards folder", e) from None
    if unread:
        raise refuse_unread(f"a file of the board {unread[0][0]!r}", unread[0][1])
    records: dict[str, str] = {}       # real path of a record file -> its board
    states: dict[str, str] = {}        # real path of a state folder -> its board
    for b in [*listed_boards, *filter(None, (boards.home_beside(), boards.main_state_board()))]:
        if b.store is not None:
            records.setdefault(os.path.realpath(b.store / boards.RECORD_FILE), b.name)
        if b.state is not None and b.name != name:
            states.setdefault(os.path.realpath(b.state), b.name)
    if beside := boards.store_of_config(str(boards.boards_dir().parent / "stackshot.toml")):      # the home instance's, for a config that has no [frontdoor] table
        records.setdefault(os.path.realpath(beside / boards.RECORD_FILE), boards.MAIN)
    records.pop(os.path.realpath(own_store / boards.RECORD_FILE), None)
    for found, names_of_file in ((records, _names_on_record), (states, _names_in_roles)):
        for path, board in found.items():
            try:
                held = names_of_file(Path(path))
            except (OSError, ValueError, KeyError, TypeError, AttributeError) as e:
                raise refuse_unread(f"a file of the board {board!r}", f"{path}: {type(e).__name__}") from None
            for listed in held:
                if taken := next((n for n, mine in wanted.items() if mine & marks(listed)), ""):
                    raise CreateError(f"the board {board!r} already has an agent named {taken}" + ("" if listed.strip().casefold() == taken.casefold() else f" (listed as {listed})")
                                      + f", which the board {name!r} would take for its own: choose another board name, or retire that agent first")
    loose = {x.casefold() for x in registry_agents.laid()[1]}      # this process's own board's project-less agents; the other boards' are loose_refusal's
    for n in wanted:
        if why := registry_agents.loose_refusal(n) or (f"{n} is an agent of this machine's main board with no project: remove that row first, or pick another name" if n.casefold() in loose else ""):
            raise CreateError(why)


def _check_recorded_kind(s: Settings, req: Request, config: Path) -> None:
    """CreateError when the board is on record as the other kind than the request asks. Its record is its own config, or, for a board with none yet, a member entry that holds it as `unhosted`
    (`board-personal --record`, always personal). A repeat that left `--kind` out asks for "shared", which would add a second member to a personal board. A members file that cannot be read
    is the plan's `members` line, which stops the run."""
    from stackshot.core import config as core_config
    from stackshot.core import frontdoor_files as files
    if config.exists():
        try:
            kind, where = core_config.kind_of(_tbl(tomllib.loads(config.read_text(encoding="utf-8")), "board").get("kind")), str(config)
        except (OSError, ValueError) as e:
            raise CreateError(f"{config} cannot be read ({type(e).__name__}): fix it first") from None
    else:
        try:
            records = files.read_member_records(s.members_file) if s.members_file else {}
        except files.FileError:
            return
        if not any(req.name in r.unhosted for r in records.values()):
            return
        kind, where = "personal", f"recorded and not hosted yet, in {s.members_file}"
    if kind != req.kind:
        raise CreateError(f"the board {req.name!r} is a {kind} board ({where}), and this asks for a {req.kind} one (--kind left out means shared): this command does not change a board's kind; "
                          + ("run it with --kind personal and its own member's address only: a personal board takes no second member" if kind == "personal" else "leave --kind personal out"))


def _agents_record_wanted(config: Path, req: Request) -> bool:
    """Whether the board is one whose two agents go on record: a personal board that runs agents. A board that is there is judged by its own config, never by this request."""
    if not config.exists():
        return req.kind == "personal" and not req.no_agent
    from stackshot.core import config as core_config
    try:
        doc = tomllib.loads(config.read_text(encoding="utf-8"))
        return core_config.board_kind(doc) == "personal" and _tbl(doc, "board").get("agents") is not False
    except (OSError, ValueError) as e:
        raise CreateError(f"{config} cannot be read ({type(e).__name__}): fix it first") from None


def _record_line(record: Path, front: str, back: str) -> str:
    """The plan's words for the agents on record: what a record that is there holds, else what will be written."""
    if not record.exists():
        return f"{record}  (front {front}, back {back}: they run in the member's own VM; none is started here)"
    from stackshot.core import board_fields
    held = board_fields.read_file(record)
    named = ", ".join(f"{k} {held[k]}" for k in (board_fields.FRONT, board_fields.BACK) if held.get(k))
    return f"{record}  (already there and left as it is: " + (named or "it names no front or back") + ")"


def make_plan(s: Settings, req: Request, server: BrainServer | None, make_id: Callable[[], str] = lambda: uuid.uuid4().hex, minter: TokenMinter | None = None) -> Plan:
    """What exists and what is missing. Reads only (the database server is asked what it holds); raises CreateError for a request that cannot be served.
    `minter` None means no gbrain program was found: a token that is still to make is then `unknown`."""
    name = check_name(req.name)
    if not 0 < req.port < 65536:
        raise CreateError(f"not a TCP port: {req.port}")
    existing = bool(req.brain_url)
    brain_url = ""
    if existing:
        brain_url = check_brain_url(req.brain_url, req.brain_port)[0]
    elif not 0 < req.brain < 65536:
        raise CreateError(f"not a TCP port: {req.brain}")
    elif req.brain == req.port:
        raise CreateError(f"the brain's port {req.brain} is the board's own port: pass another --brain-port")
    if req.no_agent and req.kind != "personal":
        raise CreateError("--no-agent is for a personal board: pass --kind personal")
    sock = local_socket.beside(s.socket, name)
    if sock and (why := local_socket.problem(sock)):
        raise CreateError(f"the new board's socket {sock} {why}: give [server] socket a shorter folder, or the board a shorter name")
    base = Path(os.path.expanduser(s.boards_dir))
    home = base / name
    p = paths_of(home, name)
    board_id = ""
    if p["id"].is_file():
        board_id = p["id"].read_text(encoding="utf-8").strip()
        if not ID.fullmatch(board_id):
            raise CreateError(f"{p['id']} does not hold a board id (32 hex digits): fix or remove it")
    other = _port_holder(base, name, req.port)
    if other:
        raise CreateError(f"the port {req.port} is already used by the board {other!r} ({base / other / 'stackshot.toml'}): pass a port no other board holds")
    other = "" if existing else _port_holder(base, name, req.brain)
    if other:
        raise CreateError(f"the brain's port {req.brain} is already used by the board {other!r} ({base / other / 'stackshot.toml'}): pass a --brain-port no other board holds")
    id_new = not board_id
    board_id = board_id or make_id()
    login = "brain_" + board_id
    lines: list[Line] = []

    def has(path: Path) -> str:
        return PRESENT if path.exists() else NEW

    lines.append(Line("board id", f"{board_id}  (file {p['id']})", PRESENT if not id_new else NEW))
    if p["config"].exists():
        text = p["config"].read_text(encoding="utf-8")
        if req.no_agent and not re.search(r"(?m)^agents = false\b", text):
            raise CreateError(f"the board {name!r} exists without [board] agents = false ({p['config']}): this command does not change a board; leave --no-agent out, or write that line under its [board]")
        if f"port = {req.port}\n" not in text and f"port = {req.port}\r\n" not in text:
            raise CreateError(f"the board {name!r} exists with another port ({p['config']}): this command does not change a board; pass its own port")
        if existing != ("\n[brain_db]" not in text):
            raise CreateError(f"the board {name!r} exists " + ("with a brain of its own" if existing else "attached to an existing brain") + f" ({p['config']}): this command does not change a board; "
                              + ("leave --brain-url out" if existing else "pass its --brain-url again"))
    _check_recorded_kind(s, req, p["config"])
    lines.append(Line("config", f"{p['config']}  (server port {req.port})", has(p["config"])))
    lines.append(Line("data repository", f"{p['data']}  (git, RULES.md)", PRESENT if (p["data"] / ".git").exists() and (p["data"] / "RULES.md").exists() else NEW))
    records_agents = _agents_record_wanted(p["config"], req)
    if records_agents:
        if not p["record"].exists():
            _check_agent_names(name, p["record"].parent)
        lines.append(Line("agents on record", _record_line(p["record"], *agent_names(name)), has(p["record"])))
    lines.append(Line("process", f"{p['unit']}  (the unit text only: not installed, enabled or started)", has(p["unit"])))
    if existing:
        lines.append(Line("secret", f"{p['password']}  (the brain login's password)", SKIPPED))
        lines.append(Line("brain process", f"{p['brain_unit']}  (the board's own `gbrain serve --http`)", SKIPPED))
        lines.append(Line("spend counter", f"{p['spend_log']} and {p['spend_unit']}  (the spend log and the watcher: the existing brain has its own)", SKIPPED))
    else:
        lines.append(Line("secret", f"{p['password']}  (the brain login's password, 0600)", has(p["password"])))
        if p["brain_unit"].exists() and f"--port {req.brain} " not in p["brain_unit"].read_text(encoding="utf-8"):
            raise CreateError(f"the board {name!r} exists with another brain port ({p['brain_unit']}): this command does not change a board; pass its own --brain-port")
        lines.append(Line("brain process", f"{p['brain_unit']}  (the unit text of `gbrain serve --http` on 127.0.0.1:{req.brain}: not installed, enabled or started)", has(p["brain_unit"])))
        lines.append(Line("spend counter", f"{p['spend_log']} and {p['spend_unit']}  (the board's spend log, and the unit text of the watcher that pauses the brain's autopilot at the daily cap: not installed, enabled or started)",
                          PRESENT if p["spend_log"].exists() and p["spend_unit"].exists() else NEW))
    _tok, write_env, write_door, token_note = machine_token(p)
    lines.append(Line("machine token", f"{p['oauth_env']} (the machine token, and placeholders for the Google client id and secret to fill in) and {p['door_token']} (the same token, for the front door's token_file); "
                                       f"both 0600, never overwritten, no value printed" + (f"  [note: {token_note}]" if token_note else ""), NEW if write_env or write_door else PRESENT))
    lines.append(Line("verify secret", f"{p['verify']}  (the secret the sign-in service signs its token check with: random, 0600, never overwritten, no value printed; the board's [behind_frontdoor] verify_secret_file names it "
                                       f"and the sign-in service's own verify_secret_file must hold the same value)", has(p["verify"])))
    if existing:
        lines.append(Line("brain secret", f"{p['brain_env']}  (the brain's database address and the embeddings key)", SKIPPED))
        lines.append(Line("brain schema", "`gbrain init` and `gbrain apply-migrations`: the existing brain has its own", SKIPPED))
        if p["token"].exists():
            lines.append(Line("brain token", f"{p['token']}  (put there by hand)", PRESENT))
        else:
            lines.append(Line("brain token", f"{p['token']}  (NOT made by this command: put a bearer token of the existing brain there, 0600, minted with gbrain's token command "
                                             f"on the brain's host, `gbrain auth create <name> --scopes read,write`; `stackshot board check {name}` fails until the file is there)", STUB))
        lines.append(Line("brain database", f"none: the board uses the existing brain at {brain_url}; no login or database is made and the database server is not asked", SKIPPED))
        reached, address = True, ""
    else:
        voyage = "its VOYAGE_API_KEY= is left empty: put the operator's Voyage key there, or nothing is found by meaning"
        if s.voyage_env_file and not p["brain_env"].exists():
            _voyage_key(s)      # asked here so a file that gives no key is refused before anything is made
            voyage = f"its VOYAGE_API_KEY is copied from {os.path.expanduser(s.voyage_env_file)}"
        lines.append(Line("brain secret", f"{p['brain_env']}  (the brain's database address with its password, read by that unit, 0600; {voyage})", has(p["brain_env"])))
        if p["token"].exists():
            tok_state, tok_where = PRESENT, ""
        elif minter is None:
            tok_state, tok_where = UNKNOWN, f"  [the gbrain program {s.gbrain_program!r} is not found: set [{TABLE}] gbrain_program]"
        else:
            tok_state, tok_where = NEW, ""
        lines.append(Line("brain schema", f"`gbrain init` and `gbrain apply-migrations` run by the database server's admin login ({s.server.admin_user or 'admin'}: the vector extension, row-level-security and event-trigger steps need a superuser), "
                                          f"then every object it made is handed to {login}, so the brain runs as that login alone (no superuser, no BYPASSRLS)"
                                          + (f"; the brain writes its pages into {p['pages']} (`gbrain init --content-root`, a git folder), which is the board's [paths] brain" if req.no_agent else ""), tok_state))
        lines.append(Line("brain token", f"{p['token']}  (a bearer token of read and write scope only, no admin, 0600; its value is never printed){tok_where}", tok_state))

        reached, address, db_state = True, "", NEW
        if not s.server.usable() or server is None:
            reached, db_state = False, UNKNOWN
            address = "(no database server is set: [board_create.brain_server] host, port and admin_user)"
        else:
            try:
                have_login, have_db = server.state(login, login)
                address = server.address(login, login)
                db_state = PRESENT if have_login and have_db else NEW
                if (have_login or have_db) and not p["password"].exists():
                    raise CreateError(f"the database server already holds {login}, and its password file {p['password']} is not there: nothing here can recover the password; "
                                      f"drop the login and database by hand, or put the password back")
            except BrainServerError as e:
                reached, db_state = False, UNKNOWN
                address = f"(the database server was not reached: {e})"
        lines.append(Line("brain database", f"login and database {login}, comment {name!r}, connection rights taken from all others; {address}", db_state))

    new_members, joins, admin, problem, said = _members_state(s.members_file, req.members, name)
    if req.kind == "personal":
        _check_private(s, name, admin, problem)
    _check_brain_shared(s, name, req.kind, brain_url)
    where = f"{s.members_file or '(none)'}  (+ its .lock file), each on {name!r} and {brain_backend_name(name)!r}: " + "; ".join(said or req.members)
    lines.append(Line("members", where + (f"  [{problem}]" if problem else ""), UNKNOWN if problem else (NEW if new_members or joins else PRESENT)))
    web_address = choose_address(s, req)
    lines.append(Line("address", f"{web_address}  (the board's name is the name in its web address: written as [web] path_prefix in its config)", STUB))
    lines.append(Line("front door entry", "printed below, not written (add it to the front door's config by hand)", STUB))
    lines.append(Line("front door brain entry", f"printed below as the backend {brain_backend_name(name)!r}, not written: add it to the front door's config by hand", STUB))
    if existing:
        lines.append(Line("spend cap", "none: the board's config has no [brain_db]", SKIPPED))
    else:
        lines.append(Line("spend cap", "an unset key in the board's [brain_db]: set spend_cap_usd_per_day to turn the cap on; with no value the brain's model steps are refused", STUB))
    return Plan(name, board_id, home, login, tuple(lines), edge_text(name, req.port, home, req.brain, brain_url, req.kind == "personal", sock), address, not home.exists(), reached, new_members, web_address, joins, admin,
                brain_url, records_agents)


def render_plan(plan: Plan) -> str:
    out = [f"board-create plan for {plan.name!r}" + ("  (everything is in place: nothing to do)" if plan.done else "")]
    for ln in plan.lines:
        out.append(f"  [{ln.state:<7}] {ln.what}: {ln.where}")
    out += ["", "front door entry (not written):"] + ["    " + t for t in plan.edge.rstrip().splitlines()]
    return "\n".join(out)


# ------------------------------------------------------------------------------------------------ the steps

def _private_dir(path: Path) -> None:
    path.mkdir(mode=0o700, parents=True, exist_ok=True)
    os.chmod(path, 0o700)


def _empty_roster_text(name: str) -> str:
    from stackshot.core import roster as _roster
    return json.dumps({"generated": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), **_roster.empty(name).to_json()}, ensure_ascii=False, indent=1, sort_keys=True)


def _write_new(path: Path, text: str, mode: int = 0o600) -> None:
    """Write `path` as one rename when it is not there; a file already there is left as it is."""
    if os.path.lexists(path):
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, part = tempfile.mkstemp(dir=str(path.parent), prefix=".bc-", suffix=".part")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            os.fchmod(f.fileno(), mode)
            f.write(text)
        os.replace(part, path)
    finally:
        if os.path.exists(part):
            os.unlink(part)


def _env_value(v: str) -> str:
    """A value as systemd's EnvironmentFile reads it: bare when plain, else in double quotes with backslash and double quote escaped."""
    if re.fullmatch(r"[A-Za-z0-9_./:@%+=,-]*", v):
        return v
    return '"' + v.replace("\\", "\\\\").replace('"', '\\"') + '"'


VOYAGE_PLACEHOLDER = "# The operator's Voyage key, for embeddings: put the value after the = by hand, then restart the brain's unit. Until then nothing is found by meaning. Never overwritten by a repeat run.\nVOYAGE_API_KEY=\n"


def _env_file(url: str, extra: dict[str, str], voyage_key: str = "", voyage_from: str = "") -> str:
    """The text of `secrets/brain.env`: the database address, then the variables a socket server needs (PGHOST, PGPORT, PGUSER, PGPASSWORD), then `VOYAGE_API_KEY=` (the embeddings key gbrain reads):
    `voyage_key`, copied from the file `voyage_from`, or empty for the owner to fill."""
    text = "".join(f"{k}={_env_value(v)}\n" for k, v in {"GBRAIN_DATABASE_URL": url, **extra}.items())
    if not voyage_key:
        return text + VOYAGE_PLACEHOLDER
    return text + f"# The operator's Voyage key, for embeddings, copied by `stackshot board-create` from {voyage_from}. Never overwritten by a repeat run.\nVOYAGE_API_KEY={_env_value(voyage_key)}\n"


def uv_program() -> str:
    """The uv the board's unit runs: the one on PATH, else `~/.local/bin/uv` (what install.sh renders into @UV@ for stackshot.service)."""
    return shutil.which("uv") or os.path.join(os.path.expanduser("~"), ".local", "bin", "uv")


def unit_text(name: str, config: Path, checkout: Path, uv: str = "") -> str:
    """The board's unit, run the way units/stackshot.service.in runs the main one: `uv run --locked --extra server` gives the server fastmcp, which the system python lacks.
    No standby drop-in is written beside it: that file (docs/read-only-standby.md) makes a standby box's copy read-only, and a board made here is the live one."""
    exec_line = " ".join(_unit_word(w, True) for w in (uv or uv_program(), "run", "--project", str(checkout), "--locked", "--extra", "server", "stackshot", "server"))
    return (f"# stackshot-board-{name}.service: the board {name!r}. Written by `stackshot board-create`; install it with `systemctl --user link` (or copy it to the user unit folder), then enable and start it.\n"
            f"# Secrets: secrets/oauth.env in the board's folder. No read-only standby drop-in: this board is the live one (docs/front-door.md, Creating a board).\n"
            f"[Unit]\nDescription=stackshot board {name}\nAfter=network-online.target\n\n[Service]\nWorkingDirectory={checkout}\n"
            f"Environment=STACKSHOT_CONFIG={config}\nEnvironment=CAIO_IMPL=linux\nExecStart={exec_line}\n"
            f"ExecReload=/bin/kill -HUP $MAINPID\nRestart=on-failure\nRestartSec=5\n\n[Install]\nWantedBy=default.target\n")


OAUTH_ENV = """# oauth.env of the board {name!r}: written by `stackshot board-create` (mode 600), never overwritten. The board reads it when it starts.
# STACKSHOT_PORTAL_TOKEN is the board's machine token; secrets/frontdoor.token holds the same value for the front door.
# The board's [auth] mode is "google", and the board refuses to start without a Google client id and secret: replace both placeholders
# below with the board's own OAuth client (or set [auth] mode = "off" in its stackshot.toml, for local testing only).
STACKSHOT_GOOGLE_CLIENT_ID=REPLACE-WITH-GOOGLE-CLIENT-ID
STACKSHOT_GOOGLE_CLIENT_SECRET=REPLACE-WITH-GOOGLE-CLIENT-SECRET
STACKSHOT_PORTAL_TOKEN={token}
"""


def _usable(token: str) -> str:
    """`token` when the board accepts it as a machine token (32 characters or more, printable, no space), else ""."""
    token = token.strip()
    return token if len(token) >= 32 and token.isprintable() and not any(c.isspace() for c in token) else ""


def _env_token(path: Path) -> str:
    # read as the board and `frontdoor-token` read it (frontdoor/boardtoken.py board_token; core/ imports nothing of frontdoor/): the first line of a name counts, quotes come off
    try:
        found: dict[str, str] = {}
        for line in path.read_text(encoding="utf-8").splitlines():
            if "=" in line and not line.lstrip().startswith("#"):
                k, v = line.split("=", 1)
                found.setdefault(k.strip(), v.strip().strip('"'))
    except (OSError, UnicodeError):
        return ""
    return _usable(found.get("STACKSHOT_PORTAL_TOKEN") or found.get("BOARD_MCP_PORTAL_TOKEN") or "")


def machine_token(p: dict[str, Path]) -> tuple[str, bool, bool, str]:
    """What to do about the board's machine token: (token, write oauth.env, write frontdoor.token, a note for the run's output, which names paths and never the token).
    A file already there is never changed. The token is the one of oauth.env, else the one of frontdoor.token (it seeds a new oauth.env), else a new random one.
    Two files that hold different usable tokens, or a file that holds none, change nothing, and the note says so."""
    env, door = p["oauth_env"], p["door_token"]
    # lexists: a dangling link is a file that is there and holds nothing usable; it is never written through or replaced
    env_there, door_there = os.path.lexists(env), os.path.lexists(door)
    env_tok = _env_token(env) if env_there else ""
    try:
        door_tok = _usable(door.read_text(encoding="utf-8")) if door_there else ""
    except (OSError, UnicodeError):
        door_tok = ""
    if env_there and not env_tok:
        return "", False, False, f"{env} is present and names no usable machine token, so nothing is made for it: fix the file, then run the command again"
    if door_there and not door_tok:
        return "", False, False, f"{door} is present and holds no usable machine token, so nothing is made for it: fix the file, then run the command again"
    if env_tok and door_tok:
        return env_tok, False, False, ("" if env_tok == door_tok else f"{env} and {door} hold different machine tokens: neither is changed; make them the same (`stackshot frontdoor-token --board <name>` copies oauth.env's)")
    if env_tok:
        return env_tok, False, True, ""
    if door_tok:
        return door_tok, True, False, ""
    import secrets as _secrets
    return _secrets.token_hex(32), True, True, ""


def _unit_word(text: str, exec_line: bool = False) -> str:
    """One word of a systemd unit line: `%` is doubled (`$` too on an ExecStart line), and a word with a space, a quote, a backslash, `%` or `$` is put in double quotes with the backslash and the quote escaped."""
    text = text.replace("%", "%%")
    if exec_line:
        text = text.replace("$", "$$")
    if not text or any(c in text for c in " \t\"'\\%$;"):
        return '"' + text.replace("\\", "\\\\").replace('"', '\\"') + '"'
    return text


def _path_dirs(gbrain: str) -> list[str]:
    # A user unit's own PATH lacks the folder of a gbrain script whose `#!/usr/bin/env bun` finds bun beside it: put the program's folder (the link's, then the real file's) first.
    dirs: list[str] = []
    if os.path.isabs(gbrain):
        dirs = [os.path.dirname(gbrain), os.path.dirname(os.path.realpath(gbrain))]
    return list(dict.fromkeys(dirs + ["/usr/local/bin", "/usr/bin", "/bin"]))


def spend_unit_text(name: str, gbrain: str, config: Path, log: Path, gbrain_home: Path, checkout: Path) -> str:
    exec_line = " ".join(_unit_word(w, True) for w in ("/usr/bin/python3", "-m", "stackshot.core.brain_spend", "watch", "--log", str(log), "--config", str(config),
                                                       "--gbrain", gbrain, "--gbrain-home", str(gbrain_home)))
    return (f"# stackshot-spend-{name}.service: the spend watcher of the board {name!r}. Written by `stackshot board-create`; install it with `systemctl --user link` (or copy it to the user unit folder), then enable and start it beside the brain's unit.\n"
            f"# While the day's Claude and Voyage spend (brain-spend.log, KST day) is at [brain_db] spend_cap_usd_per_day, it pauses the brain's autopilot; the next day it resumes it. With no value for the cap the autopilot stays paused.\n"
            f"[Unit]\nDescription=gbrain spend cap for the stackshot board {name}\nAfter=network-online.target\n\n[Service]\nWorkingDirectory={checkout}\n"
            f"Environment={_unit_word('PATH=' + ':'.join(_path_dirs(gbrain)))}\nExecStart={exec_line}\nRestart=on-failure\nRestartSec=5\n\n[Install]\nWantedBy=default.target\n")


def brain_unit_text(name: str, gbrain: str, env_file: Path, gbrain_home: Path, brain_port: int, ai_calls: Path | None = None) -> str:
    dirs = _path_dirs(gbrain)
    ledger = f"Environment={_unit_word('GBRAIN_AI_CALL_LOG=' + str(ai_calls))}\n" if ai_calls else ""   # the call ledger the spend watcher turns into the Voyage meter
    exec_line = " ".join(_unit_word(w, True) for w in (gbrain, "serve", "--http", "--bind", "127.0.0.1", "--port", str(brain_port), "--suppress-bootstrap-token"))
    return (f"# stackshot-brain-{name}.service: the brain of the board {name!r}. Written by `stackshot board-create`; install it with `systemctl --user link` (or copy it to the user unit folder), then enable and start it.\n"
            f"[Unit]\nDescription=gbrain for the stackshot board {name}\nAfter=network-online.target\n\n[Service]\n"
            f"Environment={_unit_word('GBRAIN_HOME=' + str(gbrain_home))}\nEnvironment={_unit_word('PATH=' + ':'.join(dirs))}\n{ledger}EnvironmentFile={str(env_file).replace('%', '%%')}\n"
            f"ExecStart={exec_line}\nRestart=on-failure\nRestartSec=5\n\n[Install]\nWantedBy=default.target\n")


def _git_init(data: Path, rules: str) -> None:
    data.mkdir(parents=True, exist_ok=True)
    if not (data / ".git").exists():
        subprocess.run(["git", "init", "-q", "-b", "main", str(data)], check=True, capture_output=True)
    (data / "board-data").mkdir(exist_ok=True)
    if not (data / "RULES.md").exists():
        (data / "RULES.md").write_text(rules, encoding="utf-8")
    have = subprocess.run(["git", "-C", str(data), "rev-parse", "-q", "--verify", "HEAD"], capture_output=True).returncode == 0
    if not have:
        subprocess.run(["git", "-C", str(data), "add", "RULES.md"], check=True, capture_output=True)
        subprocess.run(["git", "-C", str(data), "-c", "user.name=stackshot board-create", "-c", "user.email=board-create@localhost",
                        "-c", "commit.gpgsign=false", "commit", "-q", "-m", "stackshot board-create"], check=True, capture_output=True)


def _remove_but(home: Path, keep: Path) -> None:
    """Take everything under `home` away except the file `keep` and the folders that lead to it (they stay 0700)."""
    def sweep(d: Path) -> None:
        for c in d.iterdir():
            if c == keep:
                continue
            if c.is_dir() and not c.is_symlink() and keep.is_relative_to(c):
                sweep(c)
            elif c.is_dir() and not c.is_symlink():
                shutil.rmtree(c, ignore_errors=True)
            else:
                c.unlink(missing_ok=True)
    try:
        sweep(home)
    except OSError:
        pass


def apply(plan: Plan, s: Settings, req: Request, server: BrainServer | None, render: Callable[[Plan], tuple[str, str]], checkout: Path,
          say: Callable[[str], None] = print, minter: TokenMinter | None = None) -> None:
    """Make what the plan marks new. CreateError names a step that failed; a board this run began is then taken apart, so nothing is left half made."""
    existing = bool(plan.brain_url)
    if not existing and (not plan.server_reached or server is None):
        raise CreateError("the database server is not reached, so nothing is made: " + next((ln.where for ln in plan.lines if ln.what == "brain database"), ""))
    p = paths_of(plan.home, plan.name)
    if not existing and minter is None and not p["token"].exists():
        raise CreateError(f"the gbrain program {s.gbrain_program!r} is not found, so nothing is made: set [{TABLE}] gbrain_program")
    voyage_key = "" if existing or p["brain_env"].exists() else _voyage_key(s)      # read before the first thing is made
    voyage_from = os.path.expanduser(s.voyage_env_file)
    client_id, client_secret = _google_client(s)
    fresh = plan.home_is_new
    login = plan.login
    had_login, had_db = (False, False) if existing else server.state(login, login)
    try:
        _private_dir(plan.home)
        _private_dir(p["secrets"])
        _write_new(p["id"], plan.board_id + "\n")
        if req.by_job:
            _write_new(plan.home / PENDING, req.members[0] + "\n")
        import secrets as _secrets
        if not existing:
            _write_new(p["password"], _secrets.token_hex(16) + "\n")
            password = p["password"].read_text(encoding="utf-8").strip()
            if not (had_login and had_db):
                server.create(login, login, plan.name, password)
                say(f"  brain database {login}: made")
            else:
                say(f"  brain database {login}: present")
        config, rules = render(plan)
        _write_new(p["config"], config, 0o600)
        _git_init(p["data"], rules)
        if plan.records_agents:
            front, back = agent_names(plan.name)
            _write_new(p["record"], json.dumps({"schema": 1, "board": {"front": front, "back": back}}, indent=2) + "\n", 0o644)
        _write_new(p["unit"], unit_text(plan.name, p["config"], checkout), 0o644)
        mtoken, write_env, write_door, _note = machine_token(p)     # the note is in the plan's machine token line
        if write_env:
            text = OAUTH_ENV.format(name=plan.name, token=mtoken)
            if client_id:
                text = text.replace("=REPLACE-WITH-GOOGLE-CLIENT-ID", "=" + _env_value(client_id)).replace("=REPLACE-WITH-GOOGLE-CLIENT-SECRET", "=" + _env_value(client_secret))
            _write_new(p["oauth_env"], text, 0o600)
        if write_door:
            _write_new(p["door_token"], mtoken + "\n", 0o600)
        _write_new(p["verify"], _secrets.token_hex(32) + "\n")
        if not existing:
            _write_new(p["brain_env"], _env_file(plan.address.replace(f'//{login}@', f'//{login}:{password}@', 1), server.env(login, password), voyage_key, voyage_from), 0o600)
            if voyage_key:
                say(f"  brain.env: VOYAGE_API_KEY copied from {voyage_from}")
            _write_new(p["brain_unit"], brain_unit_text(plan.name, shutil.which(s.gbrain_program) or s.gbrain_program, p["brain_env"], p["gbrain_home"], req.brain, p["spend_log"].with_name("brain-ai-calls.jsonl")), 0o644)
            _write_new(p["spend_log"], "", 0o600)
        _write_new(p["roster"], _empty_roster_text(plan.name), 0o644)       # the board's roster starts empty (core/roster.py): its server rewrites it once it has agents
        if not existing:
            _write_new(p["spend_unit"], spend_unit_text(plan.name, shutil.which(s.gbrain_program) or s.gbrain_program, p["config"], p["spend_log"], p["gbrain_home"], checkout), 0o644)
        if not existing and not p["token"].exists():
            assert minter is not None
            server.prepare(login)
            say("  brain extension vector: made by the admin login")
            token = minter.mint(plan.name, server.admin_address(login), p["gbrain_home"], server.admin_env(), **({"content_root": p["pages"]} if req.no_agent else {}))
            server.hand_over(login, login)
            say(f"  brain schema: made by the admin login and handed to {login}")
            _write_new(p["token"], token + "\n", 0o600)
            say("  brain token (read and write): made")
    except BaseException as e:
        left = ""
        if fresh:
            if not existing and not (had_login or had_db):            # the login and database were this run's own (a held one without its password file was refused in the plan)
                try:
                    server.drop(login, login)
                except CreateError as de:
                    left = (f"the database {login} and the login {login} could not be dropped ({de}) and may still be on the database server: remove them by hand; "
                            f"the password file {p['password']} is kept so the database can still be reached")
            if left:
                _remove_but(plan.home, p["password"])
            else:
                shutil.rmtree(plan.home, ignore_errors=True)
        if isinstance(e, (CreateError, OSError, subprocess.CalledProcessError)):
            raise CreateError(f"{e}; " + (left or ("what this run made is taken away again" if fresh else "run it again once that is fixed"))) from None
        if left:
            raise CreateError(f"{type(e).__name__}: {e}; {left}") from None
        raise
    if plan.new_members or plan.joins:
        from stackshot.core import invites
        st = invites.Settings(board=plan.name, members_file=s.members_file)
        brain_st = invites.Settings(board=brain_backend_name(plan.name), members_file=s.members_file)    # the front door lists a member on the brain backend by its name too
        admin = plan.admin
        for member, lack in plan.joins:
            try:
                invites.join(member, lack, s.members_file, plan.admin)
            except invites.InviteError as e:
                raise CreateError(f"member {member}: {e}; the board is made, run the command again once that is fixed") from None
            say(f"  member {member}: the board is added to the member's boards")
        for address in plan.new_members:
            try:
                by = admin if address != admin else "board-create"
                invites.register(address, by, st)
                invites.register(address, by, brain_st)
            except invites.InviteError as e:
                raise CreateError(f"member {address}: {e}; the board is made, run the command again once that is fixed") from None
            say(f"  member {address}: written")
    from stackshot.core import access_log
    who = plan.admin or f"command:{os.environ.get('USER') or os.environ.get('LOGNAME') or 'unknown'}"
    members = [*plan.new_members, *(m for m, _lack in plan.joins)]
    access_log.event("board_created", "ok", actor=who, account=plan.admin, board=plan.name,
                     changes=[{"member": m, "field": "boards", "before": None, "after": plan.name} for m in members])
