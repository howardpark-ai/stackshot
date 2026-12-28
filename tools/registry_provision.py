#!/usr/bin/env python3
"""tools/registry_provision.py: create the registry's database and role in a Postgres cluster, and (with --migrate) its tables.

    uv run --locked --extra server python tools/registry_provision.py --admin-dsn "host=/var/run/postgresql port=5434 dbname=postgres user=postgres" \\
        --password-file PATH [--migrate] [--dry-run]

Run again, it changes nothing. The password is never printed, never taken from the command line and never written anywhere.

Full notes: docs/tool-notes.md, "tools/registry_provision.py".
"""
from __future__ import annotations

import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from stackshot.registry import connect as _connect, db as _db  # noqa: E402  (import no driver)

NAME = "registry"
MIN_PASSWORD = _connect.MIN_PASSWORD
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
    """The password of a private regular file (`stackshot/registry/connect.py`, the one reader of it). ProvisionError, naming the path and the reason, never the content."""
    try:
        return _connect.read_password(path)
    except _connect.PasswordError as e:
        raise ProvisionError(str(e)) from None


def check_dsn(dsn: str) -> None:
    if "password" in dsn.lower():
        raise ProvisionError("--admin-dsn holds a password: give the superuser's by a socket, PGPASSFILE or the like, never on the command line")


def dry_run() -> str:
    lines = [f"-- registry_provision --dry-run: connects to nothing; the password stays {PLACEHOLDER}"]
    for what, guard, sql in PLAN:
        lines.append(f"-- {what}" + (f", only when this returns no row: {guard}" if guard else ", always"))
        lines.append(sql.format(password=PLACEHOLDER) + ";")
    return "\n".join(lines)


def migrate_plan(through: int | None = None) -> str:
    lines = [f"-- --migrate: connected as {NAME} to the {NAME} database, in one transaction, only the migrations not in schema_migrations"]
    for version, name, text in _db.migrations():
        if through is not None and version > through:
            break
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


def migrate(admin_dsn: str, password: str, through: int | None = None) -> list[int]:
    import psycopg
    from psycopg.conninfo import conninfo_to_dict, make_conninfo

    base = conninfo_to_dict(admin_dsn)
    base.pop("password", None)
    dsn = make_conninfo(**{**base, "dbname": NAME, "user": NAME, "password": password})
    with psycopg.connect(dsn, autocommit=True) as conn:
        return _db.apply_migrations(conn, through=through)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Create the registry database and role (and its tables with --migrate) in a Postgres cluster.")
    ap.add_argument("--admin-dsn", help="a superuser connection string, with no password in it")
    ap.add_argument("--password-file", help="a 0600 file whose first line is the registry role's password")
    ap.add_argument("--migrate", action="store_true", help="then apply the registry's migrations as the registry role")
    ap.add_argument("--through", type=int, metavar="N", help="with --migrate: apply only up to migration N (0003 then the boards backfill then 0004: stackshot/registry/migrations/0004_boards_constraints.sql)")
    ap.add_argument("--dry-run", action="store_true", help="print the SQL that would run, connect to nothing")
    a = ap.parse_args(argv)
    try:
        if a.dry_run:
            print(dry_run())
            if a.migrate:
                print(migrate_plan(a.through))
            return 0
        if a.through is not None and not a.migrate:
            ap.error("--through goes with --migrate")
        if not a.admin_dsn or not a.password_file:
            ap.error("--admin-dsn and --password-file are required (unless --dry-run)")
        check_dsn(a.admin_dsn)
        password = read_password(a.password_file)
        for line in provision(a.admin_dsn, password):
            print(line)
        if a.migrate:
            applied = migrate(a.admin_dsn, password, a.through)
            print(f"migrations applied: {', '.join(str(v) for v in applied)}" if applied else "migrations: already current")
    except ProvisionError as e:
        print(f"registry_provision: {e}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
