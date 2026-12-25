"""sample_board.py — `stackshot sample-board`: the item, brief and list pages of an invented board, served on loopback, so a render check can draw them.

The pages are the board's own renderers (ui/render.py, ui/brief.py) over a store written here into a temporary folder: a change to a page shows here with no edit of this file.
The process's environment is replaced before any module that reads settings is imported, so no config, store, secret or brain of the box is read; every request but GET and HEAD is refused.
A shell (an app that draws board pages inside its own frame) gets what a board gives it: the route list at /fragment-routes.json and, for a request with `X-Sala-Shell: 1`, the page's fragment (ui/fragment.py).
/answer-tokens answers a fixed made-up token for each invented item, so an inline answer box draws as usable; sending it is refused like any other write.

    uv run --extra server stackshot sample-board [--port N]

prints one JSON line, {"url": "http://127.0.0.1:<port>", "pages": {name: path}}, and serves until SIGTERM or Ctrl-C; the folder is removed on the way out.
The pages' own words are English (the repository holds no other catalog); some of the invented items are written in Korean. Standard library only at import time (the renderers need the server extra).
"""
from __future__ import annotations

import argparse
import fcntl
import json
import os
import signal
import sys
import tempfile
import threading
import time
import traceback
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

HOST = "127.0.0.1"                 # no option binds anything else
MEMBER, BUILDER, PROJECT = "Sam", "example-builder", "projects/sample-app"
SESSION = "00000000-0000-4000-8000-000000000001"
TOKEN = "sample"      # what an answer box carries: no sign-in key makes it and nothing accepts it


def _prepare(root: Path) -> None:
    """The environment replaced and the sample's config written under `root`. Must run before stackshot.core.config is imported."""
    for d in ("home", "data/store/s", "data/brain/projects", "state", "secrets", "fleet/a"):
        (root / d).mkdir(parents=True)
    os.environ.clear()
    os.environ.update(HOME=str(root / "home"), PATH=os.defpath, STACKSHOT_CONFIG=str(root / "stackshot.toml"), STACKSHOT_FLEET_DIR=str(root / "fleet"),
                      GIT_CEILING_DIRECTORIES=str(root))
    from stackshot.cli import EXAMPLE, patch, toml_str, write_members
    text = write_members(EXAMPLE.read_text(encoding="utf-8"), MEMBER, ["sam@example.com"])
    for section, key, value in (("paths", "repo", root / "data"), ("paths", "store", root / "data/store"), ("paths", "markdown", root / "data/board.md"),
                                ("paths", "brain", root / "data/brain"), ("paths", "state", root / "state"), ("paths", "secrets", root / "secrets"),
                                ("instance", "title", "Sample board"), ("instance", "font_css", "")):      # font_css: the pages ask nothing of another host
        text = patch(text, section, key, toml_str(str(value)))
    text = patch(text, "fleet", "operator_label", toml_str("fleet operator"))
    text = text.replace("\n[fleet]", '\n[fleet]\npublisher_letter = "a"', 1)      # the box's own name is never looked up
    (root / "stackshot.toml").write_text(text, encoding="utf-8")


def _fixture(root: Path) -> None:
    """The invented board: one project, one session and the items the pages break on."""
    now = time.time()
    hour, day = 3600.0, 86400.0
    (root / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "example-box"}), encoding="utf-8")
    (root / "fleet/a/sessions.json").write_text(json.dumps({SESSION: {"name": BUILDER, "machine": "a", "seen": now}}), encoding="utf-8")
    store = root / "data/store"
    (store / "projects.json").write_text(json.dumps({"pages": {PROJECT: {"title": "Sample app", "name": "Sample app", "org": "home", "tags": [], "type": "project",
                                                                         "session": BUILDER, "status": "active"}}}), encoding="utf-8")
    (root / "data/brain/projects/sample-app.md").write_text("---\ntitle: Sample app\n---\n\n# Sample app\n\nAn invented project for the sample board.\n", encoding="utf-8")

    def item(n: int, subject: str, description: str, status: str = "open", age: float = 3 * hour, **meta) -> None:
        at = now - age
        d = {"id": str(n), "subject": subject, "description": description, "status": status, "updated": at, "state_updated": at, "confirmed": at,
             "metadata": {"owner": SESSION, "project": PROJECT, **meta}}
        (store / f"s/{n}.json").write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")

    item(1, "Choose how the sample app stores uploads",
         "- The sample app keeps uploads on local disk today\n- Done means one place is chosen and written down\n- \uc5c5\ub85c\ub4dc \uc800\uc7a5 \uc704\uce58\ub97c \ud558\ub098\ub85c \uc815\ud569\ub2c8\ub2e4",
         needs=["decision"], mover=MEMBER, then=BUILDER, priority="p1", next=f"{MEMBER}: choose where uploads are kept",
         ask="Decide: where uploads are kept · Recommend: object storage · Stakes: moving them later takes a day · By: no date",
         options=[{"label": "Object storage", "line": "Keep uploads in object storage and link to them from the app.", "recommended": True},
                  {"label": "Local disk", "line": "\uc9c0\uae08\ucc98\ub7fc \ub85c\uceec \ub514\uc2a4\ud06c\uc5d0 \ub450\uace0 \ub9e4\uc77c \ubc24 \ubc31\uc5c5\ud569\ub2c8\ub2e4.", "recommended": False},
                  {"label": "Database", "line": "Keep them in the database beside their records.", "recommended": False}])
    steps = [{"text": f"{BUILDER}: measure the slowest screens on a phone, starting from a-very-long-unbroken-identifier-that-has-to-wrap-on-a-narrow-screen", "status": "done", "by": BUILDER, "at": now - 2 * day},
             {"text": f"{BUILDER}: cut the first screen's scripts, see https://example.com/notes/first-screen-loading", "status": "done", "by": BUILDER, "at": now - day},
             {"text": f"{BUILDER}: \uac80\uc0c9 \ud654\uba74\uc758 \ubaa9\ub85d\uc744 \ub098\ub204\uc5b4 \ubd88\ub7ec\uc624\uae30", "status": "open"},
             {"text": f"{BUILDER}: run `make check` on the slowest phone and write down the numbers before and after", "status": "open"}]
    item(2, "Make every screen of the sample app open in under one second on an older phone, offline included",
         "- Screens take three seconds on an older phone\n- Done means each opens in under one second\n- Numbers go on the project page",
         mover=BUILDER, steps=steps, next="\n".join(s["text"] for s in steps if s["status"] == "open"))
    item(3, "\uc0d8\ud50c \uc571 \uacb0\uc81c \ud654\uba74 \uac80\ud1a0 \uacb0\uacfc \ubc18\uc601", "- \uacb0\uc81c \ud654\uba74 \uac80\ud1a0\ub97c \uc678\ubd80\uc5d0 \ub9e1\uacbc\uc2b5\ub2c8\ub2e4\n- Waiting for the reviewer's notes",
         mover=BUILDER, wait_kind="time", wake="2099-01-01", wait_basis={"text": "the reviewer answers after the holiday", "wake": "2099-01-01"},
         next=f"{BUILDER}: read the reviewer's notes")
    item(4, "Add a dark theme to the sample app", "- Both themes follow the system setting\n- \uc5b4\ub450\uc6b4 \ud14c\ub9c8\ub97c \ucd94\uac00\ud588\uc2b5\ub2c8\ub2e4",
         status="completed", age=day, outcome="done", reason="shipped with the system setting as the default")


def _paths() -> dict[str, str]:
    from stackshot.github import ghsync
    from stackshot.web.ui import under
    out = {"home": under("/"), "closed": under("/closed"), "projects": under("/projects"), "project": under("/" + PROJECT)}
    for name, gid in (("decision", "s1"), ("steps", "s2"), ("waiting", "s3"), ("completed", "s4")):
        out[f"item_{name}"] = under(ghsync.item_page(ghsync.href_id(gid)))
    for name, gid in (("decision", "s1"), ("steps", "s2")):
        out[f"brief_{name}"] = under(ghsync.item_page(ghsync.href_id(gid), "/brief"))
    return out


def _pages(store: Path, paths: dict[str, str]) -> dict:
    """{path: a call that draws the page}, each through the call the board's own route makes."""
    from stackshot.fleet import clients
    from stackshot.github import ghsync
    from stackshot.service import landed
    from stackshot.web.ui import brief, releasing, render, under
    releasing._run = lambda argv: ""      # which releases run on this box is the box's own state
    clients.checkout_commit = lambda: ""      # so is the commit its checkout is at: off main it would warn and draw another one
    releasing._OWN[:] = ["example-owner/sample-app"]
    landed.record("s4", time.time() - 86400.0, "done", by=BUILDER, project=PROJECT)      # the Closed page's New section

    def board():
        return render.Board(str(store))

    def answer(gid: str) -> dict:      # the box a signed-in member gets; its form posts here and is refused
        return {"action": under(ghsync.item_path(gid, "/answer")), "token": TOKEN, "sent": "", "member": MEMBER}

    draw = {"home": lambda: board().html(), "closed": lambda: board().landed_html(), "projects": lambda: board().projects_html(),
            "project": lambda: board().routing_html(PROJECT)}
    for name, gid in (("decision", "s1"), ("steps", "s2"), ("waiting", "s3"), ("completed", "s4")):
        draw[f"item_{name}"] = lambda gid=gid: board().item_html(gid, answer=answer(gid))
    for name, gid in (("decision", "s1"), ("steps", "s2")):
        draw[f"brief_{name}"] = lambda gid=gid: brief.page(board(), gid, answer(gid))
    return {paths[name]: call for name, call in draw.items()}


def _files() -> dict:
    """{path: (bytes, media type)} of the fonts, icons and manifest the pages link."""
    from stackshot.web.auth.signin import _APP_ICON_DIR, _APP_ICONS
    from stackshot.web.render import FONT_DIR, FONT_SLICES
    from stackshot.web.routes.board_pages import _MANIFEST
    from stackshot.web.ui import under
    out = {under(f"/fonts/{n}"): ((FONT_DIR / n).read_bytes(), "font/woff2") for n in FONT_SLICES}
    out.update({under(f"/{n}"): ((_APP_ICON_DIR / n).read_bytes(), "image/png") for n in _APP_ICONS})
    out[under("/favicon.svg")] = ((_APP_ICON_DIR / "favicon.svg").read_bytes(), "image/svg+xml")
    out[under("/manifest.webmanifest")] = (json.dumps(_MANIFEST).encode("utf-8"), "application/manifest+json")
    return out


def _server(port: int, pages: dict, files: dict, items: set[str]) -> ThreadingHTTPServer:
    from stackshot.web.ui import fragment, under
    stamp, routes, tokens = under("/render-stamp"), under(fragment.ROUTES_PATH), under("/answer-tokens")
    one_at_a_time = threading.Lock()

    class Handler(BaseHTTPRequestHandler):
        timeout = 30

        def log_message(self, *args) -> None:
            pass

        def _send(self, code: int, media: str, body: bytes, vary: str = "") -> None:
            self.send_response(code)
            if vary:
                self.send_header("Vary", vary)
            self.send_header("Content-Type", media)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(body)

        def _json(self, value: object, vary: str = "") -> None:
            self._send(200, "application/json", json.dumps(value).encode("utf-8"), vary)

        def _live(self) -> None:
            """The pages' live stream, held open and silent: nothing here ever changes, and a refused or closed stream would draw the "connection lost" banner."""
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            if self.command == "HEAD":
                return
            event = b"data: {}\n\n"
            try:
                while True:
                    self.wfile.write(event)
                    time.sleep(15)
                    event = b"event: ping\ndata: {}\n\n"
            except OSError:      # the page went away
                pass

        def do_GET(self) -> None:
            u = urlsplit(self.path)
            if u.path in pages:
                try:
                    with one_at_a_time:
                        page = pages[u.path]()
                        if fragment.wanted(self.headers):
                            page = fragment.to_fragment(page, url=self.path) or page
                        body = page.encode("utf-8")
                except Exception:  # noqa: BLE001 — a renderer that raises is what a check has to see
                    traceback.print_exc()
                    return self._send(500, "text/plain; charset=utf-8", b"the page did not draw\n")
                return self._send(200, "text/html; charset=utf-8", body, fragment.VARY)
            if u.path == routes:
                return self._json({"pages": fragment.listing(), "boxes": fragment.box_listing()}, fragment.VARY)
            if u.path == tokens:
                asked = parse_qs(u.query).get("ids", [""])[0].split(",")
                return self._json({gid: TOKEN for gid in asked if gid in items})
            if u.path in files:
                body, media = files[u.path]
                return self._send(200, media, body)
            if u.path == stamp and "live=1" in u.query:
                return self._live()
            self._send(404, "text/plain; charset=utf-8", b"not found\n")

        do_HEAD = do_GET

        def send_error(self, code, message=None, explain=None) -> None:      # any method with no do_* above (POST, PUT, DELETE, ...) lands here as 501
            if code == 501:
                code = 405
            self._send(code, "text/plain; charset=utf-8", b"read-only\n" if code == 405 else b"refused\n")

    return ThreadingHTTPServer((HOST, port), Handler)


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Serve the item, brief and list pages of an invented board on 127.0.0.1, read-only and with no sign-in, for a render check. "
                                            "Also serves the fragments and route list a shell reads, and made-up answer tokens (a sent answer is refused). "
                                            "Reads no board, config or secret of this box. Needs the server extra: uv run --extra server stackshot sample-board",
                                epilog="Prints one JSON line, {\"url\": ..., \"pages\": {name: path}}, then serves until SIGTERM.")
    p.add_argument("--port", type=int, default=0, help="port on 127.0.0.1 (default: a free one)")
    args = p.parse_args(argv)

    def stop(*_) -> None:
        raise SystemExit(0)

    for sig in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP):
        signal.signal(sig, stop)
    with tempfile.TemporaryDirectory(prefix="stackshot-sample-") as tmp:
        held = os.open(tmp, os.O_RDONLY | os.O_DIRECTORY)
        try:
            fcntl.flock(held, fcntl.LOCK_SH)      # an ageing clean-up of /tmp skips a locked folder
            root = Path(tmp)
            _prepare(root)
            _fixture(root)
            paths = _paths()
            items = {f"s{p.stem}" for p in (root / "data/store/s").glob("*.json")}
            with _server(args.port, _pages(root / "data/store", paths), _files(), items) as server:
                print(json.dumps({"url": f"http://{HOST}:{server.server_address[1]}", "pages": paths}), flush=True)
                server.serve_forever()
        finally:
            os.close(held)
    return 0


if __name__ == "__main__":
    sys.exit(main())
