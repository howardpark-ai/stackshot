"""tests/_link_chips.py: the real board on a loopback port, with two open decisions, for the link-chips check (tests/link_chips_check.py).

Nothing here is a stub of a page. The server is the real app (`stackshot.web.server`) started from a temporary config and store, with one person (`PERSON`) the board signs in by its own cookie.
Two decisions wait for that person: `a1` carries reference links (`LINKS`, one with a long label) and `a2` is an old card, written before the field existed, with none.

    env = start(); env.base, env.cookie(), env.stop()
"""
import json, logging, os, pathlib, re, socket, subprocess, sys, threading, time

SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _scratch, _instance, _env

PERSON = "ada@example.invalid"
WITH, WITHOUT = "a1", "a2"          # the item with links, the old card without
ASK = "Decide: whether to ship the {what} · Recommend: ship · Stakes: none either way · By: no date"
OPTS = [{"label": "Wait", "line": "Wait for the next release", "recommended": False}, {"label": "Ship", "line": "Ship it now", "recommended": True}]
LINKS = [{"label": "Gmail draft", "url": "https://mail.example.org/mail/u/0/#drafts/abc"},
         {"label": "Canvas of the long strip design, v2 ok", "url": "https://canvas.example.org/c/abc"},      # 38 characters: the longest label a phone has to wrap (the field takes 40)
         {"label": "Page", "url": "https://pages.example.org/p/abc"},
         {"label": "Mockup of the second home screen", "url": "https://mock.example.org/m/abc"},
         {"label": "Notes", "url": "https://notes.example.org/n/abc"}]      # five: the most the field takes


class Env:
    base = ""
    _stops: list

    def cookie(self) -> dict:
        from stackshot.web.auth import signin as _signin
        return {"name": _signin._UI_COOKIE, "value": _signin._ui_sign(json.dumps({"email": PERSON, "exp": time.time() + 3600})), "url": self.base}

    def stop(self) -> None:
        for s in self._stops:
            try: s()
            except Exception: pass


def start() -> Env:
    env = Env(); env._stops = []
    tmp = _scratch.mkdtemp(prefix="linkchips-"); T = pathlib.Path(tmp)
    sock = socket.socket(); sock.bind(("127.0.0.1", 0)); port = sock.getsockname()[1]      # held and handed to the server: no other server can take the port
    env.base = f"http://127.0.0.1:{port}"
    toml = _instance.apply(pathlib.Path(STACK, "stackshot.example.toml").read_text(encoding="utf-8"))
    toml = toml.replace('session_links = "~/.local/state/salamander/fleet"', 'session_links = ""', 1); assert 'session_links = ""' in toml
    for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"),
                     ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"), ("project_touch", f"{tmp}/touch"), ("rules", f"{tmp}/RULES.md"), ("timezone", "Asia/Dubai")):
        toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
    toml = _instance.set_person(toml)
    for pat, rep in ((r'(?m)^prefixes = .*$', 'prefixes = ["[home] "]'), (r'(?m)^board_url = "[^"]*"', f'board_url = "{env.base}"'),
                     (r'(?m)^base_url = "[^"]*"', f'base_url = "{env.base}"'), (r'(?m)^emails = \[[^\]]*\]', f'emails = ["{PERSON}"]'),
                     (r'(?m)^ui_open = true', 'ui_open = false')):
        toml, n = re.subn(pat, rep, toml); assert n == 1, pat
    (T / "stackshot.toml").write_text(toml, encoding="utf-8")
    (T / "RULES.md").write_text("# rules\n", encoding="utf-8")
    os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off", STACKSHOT_FLEET_DIR=f"{tmp}/fleet"); os.environ.pop("STACKSHOT_URL", None)
    for d in ("store/a", "fleet/a", "state/site", "brain/projects", "secrets", "touch"): (T / d).mkdir(parents=True, exist_ok=True)
    OWNER = "00000000-0000-4000-8000-000000000001"
    now = time.time()
    (T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "testbox", "claude": "1.0.0"}))
    (T / "fleet/a/sessions.json").write_text(json.dumps({OWNER: {"name": "home-here", "machine": "a", "seen": now}}))
    (T / "store/projects.json").write_text(json.dumps({"pages": {"projects/alpha": {"title": "Alpha", "name": "Alpha", "org": "home", "tags": [], "type": "project",
                                                                                    "session": "home-here", "status": "active", "board": [], "board_open": 0}}}))

    def item(i, what, **meta):
        m = {"owner": OWNER, "project": "projects/alpha", "next": "the next step", "needs": ["decision"], "ask": ASK.format(what=what), "options": OPTS, **meta}
        (T / f"store/a/{i}.json").write_text(json.dumps({"id": str(i), "subject": f"[home] decision about the {what}", "description": "- A fixture item.", "status": "open",
                                                         "updated": now - 3600 * i, "state_updated": now - 3600 * i, "confirmed": now - 3600 * i, "metadata": m}))
    item(1, "launch", links=LINKS)
    item(2, "copy")                       # an old card: no `links` key at all
    (T / "store/next-id").write_text("30"); (T / "store/anchors.json").write_text("{}")
    (T / "brain/projects/alpha.md").write_text("---\ntitle: Alpha\n---\n\n# Alpha\n")
    git = lambda *a: subprocess.run(["git", "-C", f"{tmp}/store", "-c", "user.name=t", "-c", "user.email=t@example.invalid", *a], check=True, capture_output=True)
    git("init", "-q"); git("add", "-A"); git("commit", "-q", "-m", "fixture")
    logging.disable(logging.INFO)
    sys.path.insert(0, STACK)

    import uvicorn
    from stackshot.web import server, publish as _web_publish
    from stackshot.web.tools import anchors as _wt_anchors, route as _wt_route
    _env.no_publish()
    srv = uvicorn.Server(uvicorn.Config(server.mcp.http_app(), log_level="critical", lifespan="on"))
    th = threading.Thread(target=srv.run, kwargs={"sockets": [sock]}, daemon=True); th.start()
    for _ in range(200):
        if srv.started: break
        time.sleep(0.05)
    if not srv.started: raise SystemExit("the test server did not start")
    env._stops.append(lambda: (setattr(srv, "should_exit", True), setattr(srv, "force_exit", True), th.join(5)))
    return env
