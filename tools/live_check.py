#!/usr/bin/env python3
"""tools/live_check.py: the no-sign-in check of the public site, for after a release. Requests with no cookie, no redirect followed; one attempt takes under 30 s.

    python3 tools/live_check.py --url https://board.example.org [--expect-sha SHA [--repo DIR]] [--auth-base https://auth.example.org] [--ui-open] [--retry-seconds 90] [--json]

    --url            the public base address (required)
    --expect-sha     /healthz?format=json must report this commit as running_commit (a short sha and the full one match when one starts with the other)
    --repo           a checkout of the project (with --expect-sha): a running_commit that is not --expect-sha is then judged by the rule of stackshot/tools/unit_freshness.py, not by equality. Behind --expect-sha it
                     fails only if a file that differs between the two is one deploy.sh restarts stackshot.service for (a release of docs or tests restarts nothing, so the server still runs the older commit);
                     ahead of it (a later release deployed past it) it passes. When git or deploy.sh cannot answer, or the two commits are not in one line of history, it fails and the line says why. Without --repo: equality only.
                     A running_commit (or --expect-sha) that is not hex of 4 to 64 characters is never given to git: the line says it is not a commit. --repo without --expect-sha is ignored: one
                     `note:` line says so (on stdout; on stderr with --json, so stdout stays one object) and the exit status is the checks' as usual
    --auth-base      the address of the sign-in's host ([auth] base_url): the Location of /ui/login must start with <it>/authorize; without it only the path (ends /authorize) and S256 are read
    --ui-open        the site's config says [auth] ui_open: nothing asks for a sign-in, so checks 2, 3, 4 and 6 expect no sign-in wall
    --retry-seconds  a slow first answer (a server still starting) must not fail the check: the whole run is repeated every 5 s until it passes or this many seconds
                     have passed (default 90, 0 = one attempt); only the last attempt is judged and printed
    --json           one JSON object instead of one line per check

One line per check: `ok` or `FAIL`, `HARD` or `SOFT`, the check's number, what it saw; then `live_check: PASS|SOFT|HARD`. The seven checks:
    1 health (HARD)   /healthz is 200 and ok; /healthz?format=json reports --expect-sha as running_commit (with --repo: or an older commit that no restart-worthy file separates from it, or a newer one)
    2 home (SOFT)     / opened as a page, signed out: 302 to /ui/login?next= (200 with --ui-open)
    3 sign-in (SOFT)  /ui/login: 302 to the authorize address with S256 and a stackshot_ui_flow cookie (302 to / with --ui-open)
    4 script (SOFT)   /ui/login asked as a script (Sec-Fetch-Mode: cors): 401 (302 to / with --ui-open)
    5 static (SOFT)   the icons, manifest, font and robots.txt: 200, not empty, right content type
    6 boards (SOFT)   /boards asked as a script shows nothing: 401, 404 or 302 to / (what web/routes/my_boards.py answers; with --ui-open anything but 401 and a 5xx)
    7 no 5xx (HARD)   no answer of the attempt was a 5xx
Exit 0: PASS. Exit 1: HARD, a HARD check failed (the site is down, sick or not the release). Exit 2: SOFT, the site is up and no HARD check failed, but a SOFT one did.
A usage error exits 64. Standard library only.
"""
from __future__ import annotations

import argparse
import http.client
import json
import re
import sys
import time
import os
import urllib.parse
from pathlib import Path

BUDGET_S = 28.0           # one attempt, under the 30 s the caller allows
HARD_CHECKS = (1, 7)      # the site down or sick (health, a 5xx); the others are SOFT: the site is up and one of its answers is not as expected
RETRY_EVERY_S = 5.0
STATIC = (                # path, accepted content types (the part before ;)
    ("/favicon.svg", ("image/svg+xml",)),
    ("/manifest.webmanifest", ("application/manifest+json", "application/json")),
    ("/icon-192.png", ("image/png",)),
    ("/icon-512.png", ("image/png",)),
    ("/icon-maskable-512.png", ("image/png",)),
    ("/apple-touch-icon.png", ("image/png",)),
    ("/fonts/StackshotMono-latin.woff2", ("font/woff2", "application/font-woff2")),
    ("/robots.txt", ("text/plain",)),
)
NAV = {"Sec-Fetch-Mode": "navigate", "Accept": "text/html"}
CORS = {"Sec-Fetch-Mode": "cors", "Accept": "application/json"}


class Resp:
    def __init__(self, status: int, headers, body: bytes):
        self.status, self.headers, self.body = status, headers, body

    @property
    def location(self) -> str:
        return self.headers.get("Location") or ""

    @property
    def ctype(self) -> str:
        return (self.headers.get("Content-Type") or "").split(";")[0].strip().lower()


class Site:
    """One connection per request, no cookie jar, no redirect followed; every status seen is kept for check 7."""

    def __init__(self, base: str):
        u = urllib.parse.urlsplit(base)
        if u.scheme not in ("http", "https") or not u.hostname:
            raise ValueError(f"not an http(s) address: {base}")
        self.scheme, self.host, self.port, self.prefix = u.scheme, u.hostname, u.port, u.path.rstrip("/")
        self.t0 = time.monotonic()
        self.statuses: list[tuple[str, int]] = []

    def get(self, path: str, headers: dict | None = None) -> Resp:
        left = BUDGET_S - (time.monotonic() - self.t0)
        if left <= 0:
            raise TimeoutError("the budget of one attempt is used up")
        cls = http.client.HTTPSConnection if self.scheme == "https" else http.client.HTTPConnection
        conn = cls(self.host, self.port, timeout=min(8.0, left))
        try:
            conn.request("GET", self.prefix + path, headers={"User-Agent": "stackshot-live-check", "Accept-Encoding": "identity", **(headers or {})})
            r = conn.getresponse()
            body = r.read(1 << 20)
            self.statuses.append((path, r.status))
            return Resp(r.status, r.msg, body)
        finally:
            conn.close()


def fail_text(e: BaseException) -> str:
    return f"no answer: {type(e).__name__}: {str(e)[:120]}"


COMMIT_RE = re.compile(r"[0-9a-fA-F]{4,64}")


def judge_commit(repo: str, running: str, expect: str) -> tuple[bool, str]:
    """A running_commit that is not the expected one, judged by stackshot/tools/unit_freshness.py (the same git and deploy.sh answers its timer uses). -> (ok, what to say)."""
    r12, e12 = running[:12], expect[:12]      # the line is cut short in a log line: the reason must come early
    for what, value in (("running_commit", running), ("the expected value", expect)):
        if not COMMIT_RE.fullmatch(value):      # running_commit comes from the site: hex or it never reaches git (a leading "-" would be an option)
            return False, f"running_commit {r12}, expected {e12} ({what} is not a commit)"
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    if root not in sys.path:
        sys.path.insert(0, root)      # python3 -I puts nothing of the script's folder on the path; a retry adds nothing twice
    try:
        from stackshot.tools import unit_freshness as uf
    except Exception as e:      # noqa: BLE001 — a checkout this tool cannot read the rule from: strict
        return False, f"running_commit {r12}, expected {e12} (the freshness rule could not be loaded: {type(e).__name__})"
    path = Path(repo)
    if uf.real_ancestor(path)(expect, running) is True:
        return True, f"running_commit {r12} is ahead of {e12} (a later release deployed past it)"
    behind = uf.real_ancestor(path)(running, expect)
    if behind is None:
        return False, f"running_commit {r12}, expected {e12} (git cannot say how they relate in {repo})"
    if behind is False:
        return False, f"running_commit {r12}, expected {e12} (not the same line of history)"
    restart = uf.real_restarts(path)(uf.MAIN_UNIT, running, expect)
    if restart is None:
        return False, f"running_commit {r12}, expected {e12} (git or deploy.sh --restarts-for cannot say whether the files between them restart stackshot.service)"
    if restart:
        return False, f"running_commit {r12}, expected {e12} (a file between them restarts stackshot.service, which was not restarted)"
    return True, f"running_commit {r12} is behind {e12}, but no file between them restarts stackshot.service (a release that restarts nothing)"


def check_health(site: Site, expect_sha: str, repo: str = "") -> tuple[bool, str]:
    r = site.get("/healthz")
    if r.status != 200 or r.body.decode("utf-8", "replace").split("\n", 1)[0].strip() != "ok":
        return False, f"/healthz: status {r.status}, body {r.body[:40]!r} (want 200 and ok)"
    r = site.get("/healthz?format=json")
    if r.status != 200:
        return False, f"/healthz?format=json: status {r.status}"
    try:
        doc = json.loads(r.body)
    except ValueError:
        return False, "/healthz?format=json: not JSON"
    running = doc.get("running_commit") if isinstance(doc, dict) else None
    if expect_sha and (not isinstance(running, str) or not running or not (running.startswith(expect_sha) or expect_sha.startswith(running))):
        if repo and isinstance(running, str) and running:
            return judge_commit(repo, running, expect_sha)
        return False, f"running_commit {running!r}, expected {expect_sha}"
    return True, f"/healthz ok, running_commit {running}"


def check_home(site: Site, ui_open: bool) -> tuple[bool, str]:
    r = site.get("/", NAV)
    if ui_open:
        return (r.status == 200, f"/ signed out: {r.status}" + ("" if r.status == 200 else " (want 200 with ui_open)"))
    if r.status == 302 and r.location.startswith("/ui/login?next="):
        return True, f"/ signed out: 302 to {r.location}"
    return False, f"/ signed out: status {r.status}, Location {r.location!r} (want 302 to /ui/login?next=)"


def check_login(site: Site, auth_base: str, ui_open: bool) -> tuple[bool, str]:
    r = site.get("/ui/login", NAV)
    if ui_open:       # the handler sends the browser home before it asks for anything (web/auth/signin.py ui_login)
        return (r.status == 302 and r.location == "/", f"/ui/login with ui_open: {r.status}, Location {r.location!r} (want 302 to /)")
    if r.status != 302:
        return False, f"/ui/login: status {r.status} (want 302)"
    u = urllib.parse.urlsplit(r.location)
    if auth_base:
        if not r.location.startswith(auth_base.rstrip("/") + "/authorize"):
            return False, f"/ui/login: Location {u.scheme}://{u.netloc}{u.path} does not start with {auth_base.rstrip('/')}/authorize"
    elif not u.path.endswith("/authorize"):
        return False, f"/ui/login: Location path {u.path!r} does not end in /authorize"
    if "code_challenge_method=S256" not in u.query.split("&"):
        return False, "/ui/login: Location has no code_challenge_method=S256"
    if not any(c.lstrip().startswith("stackshot_ui_flow=") for c in r.headers.get_all("Set-Cookie") or []):
        return False, "/ui/login: no Set-Cookie for stackshot_ui_flow"
    return True, f"/ui/login: 302 to {u.scheme}://{u.netloc}{u.path} with S256 and the flow cookie"


def check_script_login(site: Site, ui_open: bool) -> tuple[bool, str]:
    r = site.get("/ui/login", CORS)
    if ui_open:
        return (r.status == 302 and r.location == "/", f"/ui/login as a script with ui_open: {r.status}, Location {r.location!r} (want 302 to /)")
    return r.status == 401, f"/ui/login as a script: {r.status}" + ("" if r.status == 401 else " (want 401)")


def check_boards(site: Site, ui_open: bool) -> tuple[bool, str]:
    r = site.get("/boards", CORS)
    if ui_open:       # no wall of the board's own: only a 401 or a server error would be wrong
        ok = r.status != 401 and r.status < 500
        return ok, f"/boards as a script: {r.status}" + ("" if ok else " (ui_open: no sign-in to ask for)")
    # web/routes/my_boards.py: with a members file the alias answers 302 to / (which asks for the sign-in), with none 404; the app's own 401 for a script is on the guarded pages. All three show a signed-out script nothing.
    ok = r.status in (401, 404) or (r.status == 302 and r.location == "/")
    return ok, f"/boards as a script: {r.status}" + (f" to {r.location}" if r.status == 302 else "") + ("" if ok else " (want 401, 404 or 302 to /)")


def check_static(site: Site) -> tuple[bool, str]:
    bad = []
    for path, types in STATIC:
        try:
            r = site.get(path)
        except (OSError, http.client.HTTPException, TimeoutError) as e:
            bad.append(f"{path} {fail_text(e)}")
            continue
        if r.status != 200:
            bad.append(f"{path} status {r.status}")
        elif not r.body:
            bad.append(f"{path} empty")
        elif r.ctype not in types:
            bad.append(f"{path} content type {r.ctype!r}")
    return (not bad, "; ".join(bad) if bad else f"{len(STATIC)} files, 200, non-empty, right type")


def attempt(args) -> list[dict]:
    """One run of the seven checks."""
    site = Site(args.url)
    plan = (
        (1, "health", lambda: check_health(site, args.expect_sha or "", args.repo or "")),
        (2, "home signed out", lambda: check_home(site, args.ui_open)),
        (3, "sign-in start", lambda: check_login(site, args.auth_base or "", args.ui_open)),
        (4, "sign-in start as a script", lambda: check_script_login(site, args.ui_open)),
        (5, "static files", lambda: check_static(site)),
        (6, "boards as a script", lambda: check_boards(site, args.ui_open)),
    )
    out = []
    for n, name, fn in plan:
        try:
            ok, detail = fn()
        except (OSError, http.client.HTTPException, TimeoutError) as e:
            ok, detail = False, fail_text(e)
        out.append({"n": n, "name": name, "hard": n in HARD_CHECKS, "ok": bool(ok), "detail": detail})
    fives = [f"{p} {s}" for p, s in site.statuses if s >= 500]
    out.append({"n": 7, "name": "no 5xx", "hard": True, "ok": not fives, "detail": "; ".join(fives) if fives else f"{len(site.statuses)} answers, none a 5xx"})
    return out


def verdict(results: list[dict]) -> str:
    if any(r["hard"] and not r["ok"] for r in results):
        return "HARD"
    return "SOFT" if any(not r["ok"] for r in results) else "PASS"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="No-sign-in check of the public site (see the file's docstring).")
    ap.add_argument("--url", required=True, help="the public base address")
    ap.add_argument("--expect-sha", help="the commit /healthz?format=json must report as running_commit")
    ap.add_argument("--repo", help="a checkout of the project: judge a running_commit that is not --expect-sha by what deploy.sh restarts (see the file's docstring)")
    ap.add_argument("--auth-base", help="the sign-in's base address ([auth] base_url)")
    ap.add_argument("--ui-open", action="store_true", help="the site's config has [auth] ui_open on")
    ap.add_argument("--retry-seconds", type=float, default=90.0, help="repeat the run every 5 s until it passes or this long has passed (0: one attempt)")
    ap.add_argument("--json", action="store_true", help="print one JSON object")
    ap.error = lambda msg: (print(f"live_check: {msg}", file=sys.stderr), sys.exit(64))      # argparse's own exit 2 would read as SOFT
    args = ap.parse_args(argv)
    note = "note: --repo is ignored without --expect-sha (the running_commit is not compared with anything)" if args.repo and not args.expect_sha else ""
    try:
        Site(args.url)
    except ValueError as e:
        print(f"live_check: {e}", file=sys.stderr)
        return 64
    t0 = time.monotonic()
    while True:
        results = attempt(args)
        v = verdict(results)
        if v == "PASS" or args.retry_seconds - (time.monotonic() - t0) < RETRY_EVERY_S:
            break
        time.sleep(RETRY_EVERY_S)
    if args.json:
        if note:
            print(note, file=sys.stderr)
        print(json.dumps({"result": v, "url": args.url, "checks": results}))
    else:
        if note:
            print(note)
        for r in results:
            print(f"{'ok  ' if r['ok'] else 'FAIL'} {'HARD' if r['hard'] else 'SOFT'} {r['n']} {r['name']}: {r['detail']}")
        print(f"live_check: {v}")
    return {"PASS": 0, "HARD": 1, "SOFT": 2}[v]


if __name__ == "__main__":
    sys.exit(main())
