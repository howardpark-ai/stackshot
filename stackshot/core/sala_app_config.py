"""sala_app_config.py: the `[sala_app]` table, read and judged in one place.

The relay in web/sala_relay.py passes a request to the same private listener the sessions page uses. That listener has no second address here: its url, its certificate name and its
key file are the ones of `[sessions_proxy]` (core/sessions_proxy_config.py), so a table that repeats them is told they are not read. This table only turns the relay on and sets the
limits that belong to it.

    settings, problems = parse(cfg)       # settings.enabled is true when [sala_app] is a table AND [sessions_proxy] gives a usable address and certificate name

With no `[sala_app]` table the relay is off: every path that would use it answers 404. The table is read at each request (a change needs no restart). The values are text and numbers
only: this module opens no file and no network connection.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from stackshot.core import config as _cfg
from stackshot.core import sessions_proxy_config as _sp

TABLE = "sala_app"
DEFAULT_MAX_BODY_BYTES = 100_000_000      # a request body above this is refused (413); the edge in front of the board refuses about the same
MAX_MAX_BODY_BYTES = 1 << 32
DEFAULT_CONNECT_SECONDS = 5.0
DEFAULT_READ_SECONDS = 60.0
MAX_SECONDS = 600.0
_KEYS = ("max_body_bytes", "connect_timeout_seconds", "read_timeout_seconds", "origins")
_BORROWED = ("url", "host", "key_file")


@dataclass(frozen=True)
class Settings:
    present: bool                                   # the config has a [sala_app] table
    url: str = ""                                   # from [sessions_proxy]
    host: str = ""                                  # from [sessions_proxy]: the certificate name, the TLS server name and the Host
    key_file: str = _sp.DEFAULT_KEY_FILE            # from [sessions_proxy]
    max_body_bytes: int = DEFAULT_MAX_BODY_BYTES
    connect_timeout_seconds: float = DEFAULT_CONNECT_SECONDS
    read_timeout_seconds: float = DEFAULT_READ_SECONDS
    origins: tuple[str, ...] = ()                   # the full origins (https://<host>[:port]) the app's pages post from; none by default

    @property
    def enabled(self) -> bool:
        return self.present and bool(self.url and self.host)


def _number(t: dict[str, Any], key: str, default: float, lo: float, hi: float, out: list[str], whole: bool = False) -> float:
    v = t.get(key, default)
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not lo < v <= hi or (whole and v != int(v)):
        out.append(f"[{TABLE}] {key} = {str(v)[:60]!r} is not {'a whole ' if whole else 'a '}number above {lo:g} and up to {hi:g}, so {default:g} is used")
        return default
    return v


def _origins(t: dict[str, Any], out: list[str]) -> tuple[str, ...]:
    """The `origins` list: each a full https origin (scheme, host, optional port, no path), lower-cased; an entry that is not is named and left out."""
    from urllib.parse import urlsplit
    raw = t.get("origins", [])
    if not isinstance(raw, list):
        out.append(f"[{TABLE}] origins is not a list of origins, so none is read")
        return ()
    keep: list[str] = []
    for v in raw:
        try:
            u = urlsplit(v.strip()) if isinstance(v, str) else None
            ok = bool(u and u.scheme == "https" and u.netloc and u.hostname and not u.path and not u.query and not u.fragment and not u.username and u.port != 0)
        except ValueError:
            ok = False
        if ok:
            keep.append(f"https://{u.netloc.lower()}")
        else:
            out.append(f"[{TABLE}] origins: {str(v)[:60]!r} is not a full https origin (https://host or https://host:port), so it is not read")
    return tuple(dict.fromkeys(keep))


def parse(cfg: dict[str, Any] | None = None) -> tuple[Settings, list[str]]:
    """(the settings, the problems) of the config `cfg` (the running one when None). Never raises. No table: (Settings(present=False), [])."""
    t = _cfg.get(TABLE, cfg=cfg)
    if t is None:
        return Settings(present=False), []
    if not isinstance(t, dict):
        return Settings(present=True), [f"[{TABLE}] is not a table, so the relay is off: write [{TABLE}] (its address is the one of [{_sp.TABLE}])"]
    out: list[str] = []
    base, _ = _sp.parse(cfg)
    if not base.enabled:
        out.append(f"[{TABLE}] reuses the address of [{_sp.TABLE}], which names no usable listener, so the relay is off")
    for k in t:
        if k in _BORROWED:
            out.append(f"[{TABLE}] {k} is not read: the address, the certificate name and the key file are the ones of [{_sp.TABLE}]")
        elif k not in _KEYS:
            out.append(f"[{TABLE}] {str(k)[:40]} is not a key of this table and is not read")
    cap = int(_number(t, "max_body_bytes", DEFAULT_MAX_BODY_BYTES, 0, MAX_MAX_BODY_BYTES, out, whole=True))
    connect = float(_number(t, "connect_timeout_seconds", DEFAULT_CONNECT_SECONDS, 0, MAX_SECONDS, out))
    read = float(_number(t, "read_timeout_seconds", DEFAULT_READ_SECONDS, 0, MAX_SECONDS, out))
    origins = _origins(t, out)
    if not base.enabled:
        return Settings(True, max_body_bytes=cap, connect_timeout_seconds=connect, read_timeout_seconds=read, origins=origins), out
    return Settings(True, base.url, base.host, base.key_file, cap, connect, read, origins), out


def settings(cfg: dict[str, Any] | None = None) -> Settings:
    return parse(cfg)[0]


def notes(cfg: dict[str, Any] | None = None) -> list[str]:
    """The lines for the config notes: [] when the config has no such table."""
    return parse(cfg)[1]
