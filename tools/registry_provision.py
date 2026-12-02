#!/usr/bin/env python3
"""tools/registry_provision.py: create the registry's database and role in a Postgres cluster, and (with --migrate) its tables.

    uv run --locked --extra server python tools/registry_provision.py --admin-dsn "host=/var/run/postgresql port=5434 dbname=postgres user=postgres" \\
        --password-file PATH [--migrate] [--dry-run]

--admin-dsn is a superuser connection (libpq connection string; it may not hold a password: use a socket, a PGPASSFILE or the like). It makes
  * the role `registry`: LOGIN, no superuser, no create-database, no create-role, no replication, no row-security bypass; it gets the password of --password-file when it is created;
  * the database `registry`, owned by that role, and nobody else's CONNECT on it (PUBLIC's is revoked).
The role owns that one database and nothing else, and has no grant on any other. (Whether it can connect to another database is the cluster's own rule: PUBLIC's CONNECT and pg_hba.conf; what it
can read or make there is nothing.) Run again, it changes nothing: each statement is guarded or says what is already so.

--password-file is a regular file only its owner can read (a mode with any group or other bit is refused), whose first line is the password (at least 16 characters, no control
character). The password is never printed, never taken from the command line and never written anywhere.

--migrate then connects as the role to the `registry` database and applies the numbered migrations (stackshot/registry/db.py); the tables are empty and nothing reads them yet.

--dry-run connects to nothing, reads no password and prints exactly the statements that would run (the password appears as a placeholder).
"""
from __future__ import annotations

import argparse
import os
import stat
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from stackshot.registry import db as _db  # noqa: E402  (imports no driver)

NAME = "registry"
MIN_PASSWORD = 16
PLACEHOLDER = "'<the password in the password file>'"
ATTRS = "LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS"

# (what it does, SQL that must return no row for the statement to run (None: always runs), the statement with {password} where the password goes)
PLAN: list[tuple[str, str | None, str]] = [
    ("create the role", f"SELECT 1 FROM pg_roles WHERE rolname = '{NAME}'", f"CREATE ROLE {NAME} {ATTRS} PASSWORD {{password}}"),
    ("keep the role's attributes", None, f"ALTER ROLE {NAME} WITH {ATTRS}"),
    ("create the database", f"SELECT 1 FROM pg_database WHERE datname = '{NAME}'", f"CREATE DATABASE {NAME} OWNER {NAME}"),
    ("keep the database's owner", f"SELECT 1 FROM pg_database WHERE datname = '{NAME}' AND datdba = (SELECT oid FROM pg_roles WHERE rolname = '{NAME}')",
     f"ALTER DATABASE {NAME} OWNER TO {NAME}"),
    ("close the database to every other role", None, f"REVOKE ALL ON DATABASE {NAME} FROM PUBLIC"),
]


class ProvisionError(Exception):
    pass


def read_password(path: str) -> str:
    """The password of a private regular file (one opened descriptor, so what is checked is what is read). ProvisionError, naming the path and the reason, never the content."""
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except OSError as e:
        raise ProvisionError(f"password file {path}: cannot be opened ({e.strerror})") from None
    try:
        st = os.fstat(fd)
        if not stat.S_ISREG(st.st_mode):
            raise ProvisionError(f"password file {path}: not a regular file")
        if st.st_mode & 0o077:
            raise ProvisionError(f"password file {path}: mode {st.st_mode & 0o777:04o} lets a group or others read it; chmod 600 it")
        if st.st_uid != os.geteuid():
            raise ProvisionError(f"password file {path}: not owned by the user running this")
        raw = os.read(fd, 4097)
    finally:
        os.close(fd)
    if len(raw) > 4096:
        raise ProvisionError(f"password file {path}: larger than 4096 bytes")
    try:
        first = raw.decode("utf-8").split("\n", 1)[0].strip()
    except UnicodeError:
        raise ProvisionError(f"password file {path}: not UTF-8 text") from None
    if len(first) < MIN_PASSWORD:
        raise ProvisionError(f"password file {path}: the first line is shorter than {MIN_PASSWORD} characters")
    if any(ord(c) < 32 or ord(c) == 127 for c in first):
        raise ProvisionError(f"password file {path}: the password has a control character")
    return first


def check_dsn(dsn: str) -> None:
    if "password" in dsn.lower():
        raise ProvisionError("--admin-dsn holds a password: give the superuser's by a socket, PGPASSFILE or the like, never on the command line")


def dry_run() -> str:
    lines = [f"-- registry_provision --dry-run: connects to nothing; the password stays {PLACEHOLDER}"]
    for what, guard, sql in PLAN:
        lines.append(f"-- {what}" + (f", only when this returns no row: {guard}" if guard else ", always"))
        lines.append(sql.format(password=PLACEHOLDER) + ";")
    return "\n".join(lines)


def migrate_plan() -> str:
    lines = [f"-- --migrate: connected as {NAME} to the {NAME} database, in one transaction, only the migrations not in schema_migrations"]
    for version, name, text in _db.migrations():
        lines.append(f"-- migration {version} ({name}), then INSERT INTO schema_migrations (version, name) VALUES ({version}, '{name}')")
        lines.append(text.rstrip())
    return "\n".join(lines)


def provision(admin_dsn: str, password: str) -> list[str]:
    import psycopg
    from psycopg import sql as _sql

    said: list[str] = []
    with psycopg.connect(admin_dsn, autocommit=True) as conn:
        for what, guard, stmt in PLAN:
            if guard is not None and conn.execute(guard).fetchone() is not None:
                said.append(f"{what}: already so")
                continue
            conn.execute(_sql.SQL(stmt).format(password=_sql.Literal(password)))
            said.append(f"{what}: " + ("done" if guard is not None else "set (the same each run)"))
    return said


def migrate(admin_dsn: str, password: str) -> list[int]:
    import psycopg
    from psycopg.conninfo import conninfo_to_dict, make_conninfo

    base = conninfo_to_dict(admin_dsn)
    base.pop("password", None)
    dsn = make_conninfo(**{**base, "dbname": NAME, "user": NAME, "password": password})
    with psycopg.connect(dsn, autocommit=True) as conn:
        return _db.apply_migrations(conn)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Create the registry database and role (and its tables with --migrate) in a Postgres cluster.")
    ap.add_argument("--admin-dsn", help="a superuser connection string, with no password in it")
    ap.add_argument("--password-file", help="a 0600 file whose first line is the registry role's password")
    ap.add_argument("--migrate", action="store_true", help="then apply the registry's migrations as the registry role")
    ap.add_argument("--dry-run", action="store_true", help="print the SQL that would run, connect to nothing")
    a = ap.parse_args(argv)
    try:
        if a.dry_run:
            print(dry_run())
            if a.migrate:
                print(migrate_plan())
            return 0
        if not a.admin_dsn or not a.password_file:
            ap.error("--admin-dsn and --password-file are required (unless --dry-run)")
        check_dsn(a.admin_dsn)
        password = read_password(a.password_file)
        for line in provision(a.admin_dsn, password):
            print(line)
        if a.migrate:
            applied = migrate(a.admin_dsn, password)
            print(f"migrations applied: {', '.join(str(v) for v in applied)}" if applied else "migrations: already current")
    except ProvisionError as e:
        print(f"registry_provision: {e}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
