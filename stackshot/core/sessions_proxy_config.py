"""sessions_proxy_config.py: the `[sessions_proxy]` table, read and judged in one place.

The board's server can show the pages of the sessions manager (a separate program, usually on another machine) under `/sessions/` of its own address, for the board's
owner alone (web/routes/sessions_proxy.py). The manager's listener is a private HTTPS address that trusts one header pair from this server: the owner's address and a
shared key kept in a file. This table says where that listener is and where the key is.

    settings, problems = parse(cfg)       # settings.enabled is true when the table gives a usable address and certificate name

The table is read at each request (a change needs no restart). With no table nothing is served under `/sessions/` and no page carries the link. The values are text and
numbers only: this module opens no file and no network connection.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlsplit

from stackshot.core import config as _cfg
from stackshot.core import text as _textlib

TABLE = "sessions_proxy"
DEFAULT_KEY_FILE = "~/.config/stackshot/sala-proxy.key"
DEFAULT_TIMEOUT_SECONDS = 30.0
MAX_TIMEOUT_SECONDS = 300.0
_NAME = re.compile(r"[A-Za-z0-9]([A-Za-z0-9-]{0,61}[A-Za-z0-9])?(\.[A-Za-z0-9]([A-Za-z0-9-]{0,61}[A-Za-z0-9])?)*")


@dataclass(frozen=True)
class Settings:
    present: bool                                   # the config has a [sessions_proxy] table
    url: str = ""                                   # https://<address>[:port] of the listener, no path
    host: str = ""                                  # the name on the listener's certificate: sent as the TLS server name and as Host; the certificate is always checked against it
    key_file: str = DEFAULT_KEY_FILE                # the file that holds the shared key (read again when its modification time changes)
    timeout_seconds: float = DEFAULT_TIMEOUT_SECONDS
    chat_at_root: bool = False                      # serve the manager's pages at the root of this address (web/routes/sessions_proxy.py ROOT_PAGE), send their old `/sessions/...` addresses there with a 301 and open `/chat` from `/` for an owner; off: `/chat` and `/s/<name>` are sent to `/sessions/...`

    @property
    def enabled(self) -> bool:
        return bool(self.url and self.host)


def parse(cfg: dict[str, Any] | None = None) -> tuple[Settings, list[str]]:
    """(the settings, the problems) of the config `cfg` (the running one when None). Never raises. No table: (Settings(present=False), [])."""
    t = _cfg.get(TABLE, cfg=cfg)
    if t is None:
        return Settings(present=False), []
    if not isinstance(t, dict):
        return Settings(present=True), [f"[{TABLE}] is not a table, so nothing is served under /sessions/: write [{TABLE}] with url and, for an address that is not a name, host"]
    out: list[str] = []
    url = host = ""
    raw = t.get("url")
    if raw is None or raw == "":
        out.append(f"[{TABLE}] has no url, so nothing is served under /sessions/: write url = \"https://192.0.2.10:8445\"")
    else:
        try:
            u = urlsplit(_textlib.text_or_empty(raw))
            ok = (u.scheme == "https" and bool(u.hostname) and not u.username and not u.password and u.path in ("", "/") and not u.query and not u.fragment
                  and (u.port is None or u.port > 0))
        except ValueError:
            ok = False
        if not ok:
            out.append(f"[{TABLE}] url is not an https address with a host and an optional port (no user name, password, path, query or fragment), so nothing is served under /sessions/")
        else:
            url = f"https://{u.netloc}"
            host = _textlib.text_or_empty(t.get("host")) or (u.hostname or "")
            if not _NAME.fullmatch(host) or re.fullmatch(r"[0-9.]+", host) or ":" in host:
                out.append(f"[{TABLE}] host is not a name: the certificate of the listener is checked against it, so give the certificate's name (an address does not do), "
                           f"and nothing is served under /sessions/ until then")
                host = ""
    kf = t.get("key_file", DEFAULT_KEY_FILE)
    if not _textlib.text_or_empty(kf):
        out.append(f"[{TABLE}] key_file is not a path, so {DEFAULT_KEY_FILE} is used")
        kf = DEFAULT_KEY_FILE
    secs = t.get("timeout_seconds", DEFAULT_TIMEOUT_SECONDS)
    if isinstance(secs, bool) or not isinstance(secs, (int, float)) or not 0 < secs <= MAX_TIMEOUT_SECONDS:
        out.append(f"[{TABLE}] timeout_seconds = {str(secs)[:60]!r} is not a number above 0 and up to {MAX_TIMEOUT_SECONDS:g}, so {DEFAULT_TIMEOUT_SECONDS:g} is used")
        secs = DEFAULT_TIMEOUT_SECONDS
    root = t.get("chat_at_root", False)
    if not isinstance(root, bool):
        out.append(f"[{TABLE}] chat_at_root = {str(root)[:60]!r} is not true or false, so false is used")
        root = False
    for k in t:
        if k not in ("url", "host", "key_file", "timeout_seconds", "chat_at_root"):
            out.append(f"[{TABLE}] {str(k)[:40]} is not a key of this table and is not read")
    return Settings(True, url, host if url else "", _textlib.text_or_empty(kf), float(secs), root), out


def settings(cfg: dict[str, Any] | None = None) -> Settings:
    return parse(cfg)[0]


def notes(cfg: dict[str, Any] | None = None) -> list[str]:
    """The lines for the config notes: [] when the config has no such table."""
    return parse(cfg)[1]
