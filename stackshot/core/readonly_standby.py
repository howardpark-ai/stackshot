"""readonly_standby.py: what a warm standby copy shows and answers (split out of readonly.py).

  data_as_of / data_age   how old the copy is: now minus the newest mtime in the store's top level and its `.synced-at` marker
  healthz_line / healthz_json   what /healthz says on the standby
  banner / with_banner    the one-line notice every web page carries
  standby_hook_server     anchor-hub's whole life on the standby: a port that answers 503

readonly re-exports everything below, so `readonly.banner` and the rest still work. Standard library only; the switch is read
from readonly.py at the call.
"""
from __future__ import annotations

import html
import time
from pathlib import Path
from typing import Any

MARKER = ".synced-at"          # the copy job touches <store>/.synced-at after every successful copy; its mtime is "data as of"


# ----------------------------------------------------------------------------- how old the copy is
def data_as_of(store: Path | str) -> float | None:
    """The epoch the copy's data is as of: the newest mtime among the store's top level (its files, its letter directories and
    the directory itself) and the `.synced-at` marker the copy job touches. None when the store cannot be read."""
    s = Path(store)
    best: float | None = None
    try:
        cands = [s]
        cands.extend(s.iterdir())
    except OSError:
        return None
    for p in cands:
        try:
            m = p.stat().st_mtime
        except OSError:
            continue
        if best is None or m > best:
            best = m
    return best


def data_age(store: Path | str, now: float | None = None) -> int | None:
    """Seconds since data_as_of(store), None when unknown."""
    t = data_as_of(store)
    if t is None:
        return None
    return max(0, int((time.time() if now is None else now) - t))


def healthz_line(store: Path | str) -> str:
    """The extra line /healthz carries on the standby: `read-only: yes; data age: <seconds>s` ('unknown' when it cannot be read)."""
    age = data_age(store)
    return f"read-only: yes; data age: {age}s" if age is not None else "read-only: yes; data age: unknown"


def healthz_json(store: Path | str, commit: str | None = None, version: str | None = None) -> dict[str, Any]:
    """The body of /healthz?format=json: {ok, read_only, data_age_s (null on the live instance's store without a readable mtime), commit, version (the release version, null when unknown)}."""
    from stackshot.core import readonly as _ro      # at the call, not at load: readonly imports this module at its foot
    return {"ok": True, "read_only": _ro._RO, "data_age_s": data_age(store), "commit": commit, "version": version}


# ----------------------------------------------------------------------------- the notice on every page
def banner(store: Path | str, tz: Any = None) -> str:
    """One small line at the top of every web page on the standby: 'Read-only standby copy — data as of <time>'. Inline style on the
    board's own theme variables (with plain fallbacks for a page that defines none), so it needs no stylesheet of its own."""
    import datetime as dt
    t = data_as_of(store)
    if t is None:
        when = "unknown"
    else:
        d = dt.datetime.fromtimestamp(t, tz) if tz is not None else dt.datetime.fromtimestamp(t)
        # data from another year says which. core/datewords' rule, written out: this module imports the standard library only, so the few modules a deploy check reads stay a self-contained set
        year = f" {d.year}" if d.year != dt.datetime.fromtimestamp(time.time(), tz).year else ""
        when = d.strftime("%a %b %-d") + year + d.strftime(", %H:%M ") + (d.tzname() or "")
    return ('<div class="ro-banner" role="status" style="position:relative;z-index:50;margin:0;padding:.3rem .75rem;'
            'background:var(--card,#fff6df);color:var(--fg,#3a2d00);border-bottom:1px solid var(--warn,#c98a00);'
            'font:12px/1.4 system-ui,-apple-system,sans-serif;text-align:center">'
            f'Read-only standby copy &mdash; data as of {html.escape(when.strip())}</div>')


def with_banner(page: str, store: Path | str, tz: Any = None) -> str:
    """The page's HTML with the banner right after its <body ...> tag (at the very top when it has none)."""
    if "ro-banner" in page:
        return page
    b = banner(store, tz)
    low = page.lower()
    i = low.find("<body")
    if i < 0:
        return b + page
    j = page.find(">", i)
    if j < 0:
        return b + page
    return page[:j + 1] + b + page[j + 1:]


# ----------------------------------------------------------------------------- anchor-hub on the standby
STANDBY_HOOK_BODY = "standby (STACKSHOT_READ_ONLY)"


def standby_hook_server(port: int, host: str = "127.0.0.1"):
    """anchor-hub's whole life on the standby: bind its hook port and answer every request, any method and any path, with
    HTTP 503 and `standby (STACKSHOT_READ_ONLY)`; no receiver, no poller, no delivery, no state write. A per-minute port check gets
    its HTTP answer, and a vendor that posts a webhook here is told to try later (it retries), never that the hook does not exist.
    Returns the started server (daemon thread); `.shutdown()` stops it. Standard library only, so anchor-hub imports it before
    anything of its own."""
    import threading
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

    class H(BaseHTTPRequestHandler):
        def _any(self) -> None:
            n = int(self.headers.get("Content-Length") or 0)
            if n:
                self.rfile.read(n)                      # drain the body so the sender sees the answer, not a reset
            body = STANDBY_HOOK_BODY.encode()
            self.send_response(503)
            self.send_header("Content-Type", "text/plain")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Retry-After", "60")
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(body)

        do_GET = do_POST = do_PUT = do_DELETE = do_PATCH = do_HEAD = do_OPTIONS = _any

        def log_message(self, *a: Any) -> None:
            pass

    srv = ThreadingHTTPServer((host, int(port)), H)
    srv.daemon_threads = True
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv
