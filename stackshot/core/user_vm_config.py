"""user_vm_config.py: the `[user_vms]` table (which virtual machine a person's shell reaches), read and judged in one place.

One record per person, keyed by their sign-in address (web/routes/user_shell.py):

    [user_vms."person@example.com"]
    origin = "https://vm-person.example.net"      # the person's own web address for the shell; no other person's, and never the board's
    url = "https://192.0.2.20:24001"              # their machine's private HTTPS listener; the connection goes here
    host = "person-vm"                            # the name on that listener's certificate
    cert_file = "~/.config/stackshot/vms/person-vm.crt"      # that certificate: it is the only one accepted
    key_file = "~/.config/stackshot/vms/person-vm.key"       # that machine's own relay key

A person with no record has no shell. A record that is incomplete, shares a value with another record, has an origin on the board's host or under it, or points at the owner's sessions manager is not used, and no
other record stands in for it. The table is read at each request. This module opens no file and no network connection.
"""
from __future__ import annotations

import os
import re
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlsplit

from stackshot.core import config as _cfg
from stackshot.core import sessions_proxy_config as _sp

TABLE = "user_vms"
KEYS = ("origin", "url", "host", "cert_file", "key_file", "timeout_seconds")


@dataclass(frozen=True)
class VM:
    address: str      # the sign-in address the record is keyed by
    origin: str       # https://<host>[:port], lower case
    url: str          # https://<address>[:port]
    host: str         # the certificate name, also sent as Host
    cert_file: str
    key_file: str
    timeout_seconds: float = _sp.DEFAULT_TIMEOUT_SECONDS

    @property
    def web_host(self) -> str:
        """The `Host` a browser sends for `origin` (see `host_of`)."""
        return self.origin[len("https://"):]


@dataclass(frozen=True)
class Table:
    vms: dict[str, VM]              # by sign-in address, the usable records only
    origin_hosts: frozenset[str]    # every host a record names as an origin, usable or not: none of them is ever served the board


def _text(v: Any) -> str:
    return v.strip() if isinstance(v, str) else ""


def host_of(value: str) -> str:
    """A `Host` header (or a URL's netloc) in one spelling: lower case, no default https port, no trailing dot."""
    h = str(value or "").strip().lower().removesuffix(":443")
    name, colon, port = h.rpartition(":")
    if colon and port.isdigit():
        return name.removesuffix(".") + ":" + port
    return h.removesuffix(".")


def _https(value: Any) -> str:
    """The `host[:port]` of a plain https address (no user, path, query or fragment), else ""."""
    try:
        u = urlsplit(_text(value))
        ok = (u.scheme == "https" and bool(u.hostname) and not u.username and not u.password and u.path in ("", "/") and not u.query and not u.fragment
              and (u.port is None or u.port > 0))
    except ValueError:
        return ""
    return host_of(u.netloc) if ok else ""


def board_hosts(cfg: dict[str, Any] | None = None) -> frozenset[str]:
    """The hosts the board itself is reached at (`[auth] base_url`, `[instance] board_url`)."""
    found = set()
    for table, key in (("auth", "base_url"), ("instance", "board_url")):
        try:
            netloc = urlsplit(_text(_cfg.get(table, key, cfg=cfg))).netloc
        except ValueError:
            netloc = ""
        if netloc:
            found.add(host_of(netloc))
    return frozenset(found)


def _name_of(netloc: str) -> str:
    """The host of a `host_of` value without its port."""
    name, colon, port = netloc.rpartition(":")
    return name if colon and port.isdigit() else netloc


def _path(value: str) -> str:
    return os.path.normpath(os.path.expanduser(value))


def parse(cfg: dict[str, Any] | None = None) -> tuple[Table, list[str]]:
    """(the table, the problems) of the config `cfg` (the running one when None). Never raises. No table: an empty one."""
    t = _cfg.get(TABLE, cfg=cfg)
    if t is None:
        return Table({}, frozenset()), []
    if not isinstance(t, dict):
        return Table({}, frozenset()), [f"[{TABLE}] is not a table, so nobody has a shell: write one [{TABLE}.\"<sign-in address>\"] per person"]
    out: list[str] = []
    board = {_name_of(h) for h in board_hosts(cfg)}
    owner = _sp.settings(cfg)
    owner_url = host_of(urlsplit(owner.url).netloc) if owner.url else ""
    owner_name = owner.host.lower()
    owner_key = _path(owner.key_file)
    read: dict[str, VM] = {}
    origins: set[str] = set()
    seen: dict[tuple[str, str], list[str]] = {}
    for address, r in t.items():
        where = f"[{TABLE}.\"{str(address)[:80]}\"]"
        if not isinstance(r, dict):
            out.append(f"{where} is not a table, so it is not used")
            continue
        origin = _https(r.get("origin"))
        # cookies are not kept apart by port, and a sub-domain is one site with the board to a browser
        if _name_of(origin) in board:
            out.append(f"{where} origin is on the board's own host, so the record is not used: give the person's shell an address of its own")
            continue
        if origin:
            origins.add(origin)
        if any(_name_of(origin).endswith("." + name) for name in board):
            out.append(f"{where} origin is under the board's own host, so the record is not used: give the person's shell an address of its own")
            continue
        url = _https(r.get("url"))
        name = _text(r.get("host"))
        cert, key = _text(r.get("cert_file")), _text(r.get("key_file"))
        missing = [k for k, v in (("origin", origin), ("url", url), ("host", name and _sp._NAME.fullmatch(name) and not re.fullmatch(r"[0-9.]+", name)), ("cert_file", cert), ("key_file", key)) if not v]
        if "@" not in str(address) or missing:
            out.append(f"{where} is not used: " + (f"missing or unusable {', '.join(missing)}" if missing else "its name is not a sign-in address"))
            continue
        for k in r:
            if k not in KEYS:
                out.append(f"{where} {str(k)[:40]} is not a key of this table and is not read")
        secs = r.get("timeout_seconds", _sp.DEFAULT_TIMEOUT_SECONDS)
        if isinstance(secs, bool) or not isinstance(secs, (int, float)) or not 0 < secs <= _sp.MAX_TIMEOUT_SECONDS:
            out.append(f"{where} timeout_seconds is not a number above 0 and up to {_sp.MAX_TIMEOUT_SECONDS:g}, so {_sp.DEFAULT_TIMEOUT_SECONDS:g} is used")
            secs = _sp.DEFAULT_TIMEOUT_SECONDS
        if owner.present and (url == owner_url or name.lower() == owner_name or _path(key) == owner_key):
            out.append(f"{where} shares a url, host or key_file with [{_sp.TABLE}] (what serves /sessions/), so it is not used")
            continue
        read[address] = VM(address, "https://" + origin, "https://" + url, name, cert, key, float(secs))
        for field in (("address", address.lower()), ("origin", origin), ("url", url), ("host", name.lower()), ("cert_file", _path(cert)), ("key_file", _path(key))):
            seen.setdefault(field, []).append(address)
    for (field, _value), addresses in seen.items():
        if len(addresses) > 1:
            out.append(f"[{TABLE}] {len(addresses)} records have the same {field}, so none of them is used: each person has their own machine")
            for address in addresses:
                read.pop(address, None)
    return Table(read, frozenset(origins)), out


def table(cfg: dict[str, Any] | None = None) -> Table:
    return parse(cfg)[0]


def notes(cfg: dict[str, Any] | None = None) -> list[str]:
    """The lines for the config notes: [] when the config has no such table."""
    return parse(cfg)[1]
