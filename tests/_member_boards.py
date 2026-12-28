"""A server at `/` and two more boards behind the one address, with made-up members, for the tests that walk the pages as one of them (member_walk_scenario.py, member_pages_check.py). Not a suite.

The server at `/` is the importing process (board `main`); the boards the walkers are on (`shop`, `barn`) are child processes of this file, each a real server with its own store, served at `/<name>/` as the
proxy in front serves them: a request for `/shop` or `/shop/...` goes to that child, every other one to this process. Made-up boards and people, temp folders, nothing but the loopback. The walkers `zed` and `pia`
are not members of `main`, whose store holds words, a project and counts that no page of theirs may hold.

Use: `with Boards("prefix-") as b:`, then `b.send(method, address, who)` and `b.get(address, who)`. With `instance=True` the two children are boards of `main`'s instance, as on a real install: `main`'s
config is the instance config, so its admin, not a board's only member, is the admin there."""
import json, logging, os, pathlib, re, socket, subprocess, sys, threading, time
from urllib.parse import urljoin, urlsplit

SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
sys.path.insert(0, SCR); sys.path.insert(0, STACK)
import _scratch, _instance, _stored_roles, _env

BOARD = "https://board.example.invalid"
ADA, ZED, PIA = "ada@example.invalid", "zed@example.invalid", "pia@example.invalid"
ON = {"ada": ["main", "shop", "barn"], "zed": ["shop"], "pia": ["shop", "barn"]}
EMAIL = {"ada": ADA, "zed": ZED, "pia": PIA}
CHILDREN = ("shop", "barn")
SECRET = "identity-secret-" + "s" * 32
BUILD_S = "00000000-0000-4000-8000-000000000001"
H, D = 3600, 86400
# The words only `main`, the board no walker is on, holds.
HIDDEN = ("MAINSECRET", "mainsecret", "Mainsecret")
# A made-up second language, loaded as ko.json: the board's default once it is there (i18n.board_default), so a page drawn for a signed-in person who never picked reads it.
LOCALE = {"state.you": "\uac00\uac00", "state.agent": "\ub098\ub098", "state.release": "\ub2e4\ub2e4", "state.closed": "\ub77c\ub77c"}


PAGE = {"accept": "text/html,application/xhtml+xml", "sec-fetch-mode": "navigate", "sec-fetch-dest": "document"}


def make_board(name, d, port_of, main_members, ko_dir, kind="shared"):
    """The folders, the config and the fixture items of the board `name` under `d`; sets the environment the code reads before it is imported."""
    T = pathlib.Path(d); now = time.time()
    toml = _instance.apply(_instance.base_toml())
    toml = toml.replace('session_links = "~/.local/state/salamander/fleet"', 'session_links = ""', 1); assert 'session_links = ""' in toml
    for key, val in (("repo", d), ("store", f"{d}/store"), ("markdown", f"{d}/board.md"), ("brain", f"{d}/brain"), ("state", f"{d}/state"), ("secrets", f"{d}/secrets"),
                     ("project_touch", f"{d}/touch"), ("rules", f"{d}/RULES.md"), ("timezone", "Asia/Dubai")):
        toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
    toml = _instance.set_person(toml, "ada")
    for pat, rep in ((r'(?m)^prefixes = .*$', 'prefixes = ["[work] "]'), (r'(?m)^board_url = "[^"]*"', f'board_url = "{BOARD}"'), (r'(?m)^base_url = "[^"]*"', f'base_url = "{BOARD}"'),
                     (r'(?m)^emails = \[[^\]]*\]', f'emails = ["{ADA}"]'), (r'(?m)^ui_open = true', 'ui_open = false'), (r'(?m)^panel = true', 'panel = false')):
        toml, n = re.subn(pat, rep, toml); assert n == 1, pat
    toml, n = re.subn(r'(?m)^write = false ', 'write = true ', toml); assert n == 1, "[canvas] write"
    toml, n = re.subn(r'(?m)^\[ui\][^\n]*$', lambda m: f'[ui]\nlocale_dir = "{ko_dir}"', toml); assert n == 1, "[ui]"
    toml, n = re.subn(r'(?m)^kind = "shared"', f'kind = "{kind}"', toml); assert n == 1, "[board] kind"
    for section in ("web", "behind_frontdoor", "frontdoor"):
        assert f"\n[{section}]" not in toml, section
    toml += f'''
[web]
path_prefix = "{name}"

[behind_frontdoor]
members_file = "{main_members}"
board_name = "{name}"
identity_secret_file = "{d}/secrets/identity"

[frontdoor]
identity_header = "x-forwarded-user"
identity_secret_file = "{d}/secrets/identity"
members_file = "{main_members}"
'''
    for n in ("main", *CHILDREN):
        toml += f'\n[[frontdoor.backends]]\nname = "{n}"\nurl = "http://127.0.0.1:{port_of.get(n, 9)}/mcp"\ntoken_file = "{d}/secrets/token"\n'
    (T / "secrets").mkdir(parents=True, exist_ok=True)
    for f, v in (("identity", SECRET), ("token", "token-" + "t" * 40)):
        (T / "secrets" / f).write_text(v); (T / "secrets" / f).chmod(0o600)
    if mode := os.environ.get("STACKSHOT_TEST_BOARD_AGENT_KEYS"):
        toml, n = re.subn(r"(?m)^\[agent_keys\][^\n]*$", lambda m: f'[agent_keys]\nmode = "{mode}"', toml); assert n == 1, "[agent_keys]"
        toml = toml.replace("[behind_frontdoor]\n", f'[behind_frontdoor]\nverify_secret_file = "{d}/secrets/verify"\n', 1)      # the door's check of a key
        (T / "secrets/verify").write_text("v" * 40); (T / "secrets/verify").chmod(0o600)
    (T / "stackshot.toml").write_text(toml, encoding="utf-8")
    (T / "RULES.md").write_text("# rules\n\n" + "- a rule the connector serves, long enough to count as a rulebook.\n" * 20, encoding="utf-8")
    os.environ.update(STACKSHOT_CONFIG=f"{d}/stackshot.toml", STACKSHOT_AUTH=os.environ.get("STACKSHOT_TEST_BOARD_AUTH", "off"), STACKSHOT_FLEET_DIR=f"{d}/fleet"); os.environ.pop("STACKSHOT_URL", None)
    for sub in ("store/a", "fleet/a", "state/anchors", "brain/projects", "touch"): (T / sub).mkdir(parents=True, exist_ok=True)
    (T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "box-a", "claude": "1.0.0"}))
    (T / "fleet/a/sessions.json").write_text(json.dumps({BUILD_S: {"name": f"{name}-build", "machine": "a", "seen": now}}))
    word = {"main": "MAINSECRET", "shop": "SHOPWORD", "barn": "BARNWORD"}[name]
    slug = {"main": "mainsecret", "shop": "shopproj", "barn": "barnproj"}[name]
    title = {"main": "Mainsecretproj", "shop": "Shopproj", "barn": "Barnproj"}[name]
    (T / "store/projects.json").write_text(json.dumps({"pages": {f"projects/{slug}": {"title": title, "name": title, "org": "work", "tags": [], "type": "project", "session": f"{name}-build",
        "agents": {f"{name}-build": "builds it"}, "back_agents": {f"{name}-build": "builds it"}, "status": "active", "board": [], "board_open": 0}}}))
    _stored_roles.backfill(T / "store")
    (T / f"brain/projects/{slug}.md").write_text(f"---\ntitle: {title}\n---\n\n# {title}\n")
    base = {"owner": BUILD_S, "project": f"projects/{slug}"}
    who = "zed" if name == "shop" else "pia" if name == "barn" else "ada"

    def item(i, subject, age, status="open", **meta):
        (T / f"store/a/{i}.json").write_text(json.dumps({"id": str(i), "subject": f"[work] {subject}", "description": "- A fixture item.", "status": status, "updated": now - age, "state_updated": now - age,
                                                         "confirmed": now - age, "created": now - age, "metadata": {**base, **meta}}))
    item(1, f"{word} agent job", 3 * H, mover=f"{name}-build", next=f"{name}-build: build it")
    item(2, f"{word} decision", 5 * H, needs=["decision"], ask=f"Decide: {word} go ahead? \u00b7 Recommend: yes \u00b7 Stakes: low \u00b7 By: Mon", next=f"{who}: decide it")
    item(3, f"{word} shipped", 2 * D, status="completed", outcome="done", reason=f"{word} shipped it", needs=[])
    item(4, f"{word} blocked", 2 * D, after=["a1"], next=f"{name}-build: continue once a1 is done")
    for i in range(5, {"main": 18, "shop": 5, "barn": 6}[name]):      # `main` holds far more agent items than the walkers' boards: a count that took it in would show
        item(i, f"{word} extra {i}", i * H, mover=f"{name}-build", next=f"{name}-build: build it")
    (T / "store/next-id").write_text("40"); (T / "store/anchors.json").write_text("{}")
    git = lambda *a: subprocess.run(["git", "-C", f"{d}/store", "-c", "user.name=t", "-c", "user.email=t@example.invalid", *a], check=True, capture_output=True)
    git("init", "-q"); git("add", "-A"); git("commit", "-q", "-m", "fixture")


def start_board(name):
    """The server modules, with the fixture's items saved as the server saves them and a canvas on item a1; the sign-in is the board's own."""
    from stackshot.web import server, publish as _web_publish
    from stackshot.web.tools import anchors as _wt_anchors, route as _wt_route
    from stackshot.web.auth import signin as _signin
    from stackshot.service import store as _svcstore, writes as _writes, telling, landed, canvas_write
    _env.no_publish()
    _env.notices()
    telling.tell_kind = lambda kind, gid, owner, note, tag="wake": None
    telling.tell_own_move = lambda gid, owner, note, **k: None
    telling.gate_result = lambda: ("", "")
    telling.tell_comment = lambda *a, **k: []
    _signin._ui_client_id = lambda: "test-client"
    _env.sign_in("google")
    with _writes.ITEM_LOCK:
        for p in sorted(pathlib.Path(os.environ["STACKSHOT_CONFIG"]).parent.glob("store/a/*.json")):
            _writes.save(f"a{p.stem}", _svcstore._load(f"a{p.stem}"))
    landed.record("a3", time.time() - 2 * D, "done", by=f"{name}-build", project=f"projects/{'mainsecret' if name == 'main' else name + 'proj'}")
    canvas_write.add(f'<!doctype html><html><head><title>c</title></head><body><a href="{BOARD}/{name}/items/a1">{name}#1</a><p>{name} canvas page</p></body></html>', title=f"{name} canvas", session=f"{name}-build")
    return server.mcp.http_app()


def held_port():
    """A socket bound to a port of its own and not yet listening: the port stays this one's until the server given the socket listens on it."""
    s = socket.socket(); s.bind(("127.0.0.1", 0)); return s


class Boards:
    """The three servers, up inside the `with`; the children are stopped by their own handles on the way out."""

    def __init__(self, prefix, instance=False, personal=()):
        self.personal = personal      # the children whose config says `[board] kind = "personal"`
        self.root = pathlib.Path(_scratch.mkdtemp(prefix=prefix))
        self.procs, self.link = [], None
        members = self.root / "members.json"
        members.write_text(json.dumps({k: {"boards": v, "emails": [EMAIL[k]]} for k, v in ON.items()}), encoding="utf-8")
        ko = self.root / "locales"; ko.mkdir()
        (ko / "ko.json").write_text(json.dumps(LOCALE), encoding="utf-8")
        self.socks = {n: held_port() for n in CHILDREN}      # each handed to its child, so no other server can take the port
        self.ports = {n: s.getsockname()[1] for n, s in self.socks.items()}
        key = os.urandom(32)
        for n in ("main", *CHILDREN):      # one sign-in key for the server at `/` and every board behind the one address, so one cookie is good at each
            (self.root / n / "secrets").mkdir(parents=True, exist_ok=True)
            (self.root / n / "secrets/ui-session.key").write_bytes(key); (self.root / n / "secrets/ui-session.key").chmod(0o600)
        self.members, self.ko = members, ko
        make_board("main", str(self.root / "main"), self.ports, str(members), str(ko))
        if instance:      # a link, so `main` itself reads its own file; the children read it at their start (config.INSTANCE_CONFIG, under the suite's own HOME)
            assert os.environ["HOME"] == os.environ["STACKSHOT_TEST_HOME"], "the instance config is only ever written under the suite's own HOME"
            link = pathlib.Path(os.path.expanduser("~/.config/stackshot/stackshot.toml"))
            link.parent.mkdir(parents=True, exist_ok=True); link.symlink_to(self.root / "main/stackshot.toml")
            self.link = link
        logging.disable(logging.INFO)

    def __enter__(self):
        import httpx
        from starlette.testclient import TestClient
        try:
            for n in CHILDREN:
                with open(self.root / f"{n}.err", "wb") as err:
                    self.procs.append(subprocess.Popen([sys.executable, os.path.abspath(__file__), "--board", n, str(self.root / n), str(self.ports[n]), json.dumps(self.ports), str(self.members), str(self.ko), "personal" if n in self.personal else "shared", str(self.socks[n].fileno())],
                                                       stdout=subprocess.DEVNULL, stderr=err, pass_fds=[self.socks[n].fileno()]))
            app = start_board("main")
            from stackshot.web.auth import signin as _signin
            for n, p in zip(CHILDREN, self.procs):
                for _ in range(300):
                    if p.poll() is not None:
                        raise SystemExit(f"board {n} did not start: " + (self.root / f"{n}.err").read_text(errors="replace")[-2000:])
                    try:
                        socket.create_connection(("127.0.0.1", self.ports[n]), timeout=1).close(); break
                    except OSError:
                        time.sleep(0.1)
                else:
                    raise SystemExit(f"board {n} is not listening: " + (self.root / f"{n}.err").read_text(errors="replace")[-2000:])
                self.socks[n].close()      # the child has its own handle and listens on it
            self.cookie = {k: "stackshot_ui=" + _signin._ui_sign(json.dumps({"email": e, "exp": time.time() + H})) for k, e in EMAIL.items()}
            self.seen = []      # (who, address, the body) of every request `get` made
            self._root = TestClient(app, base_url=BOARD, raise_server_exceptions=False).__enter__()
            self._out = httpx.Client(timeout=60)
        except BaseException:
            self._stop()
            raise
        return self

    def __exit__(self, *exc):
        try:
            self._out.close(); self._root.__exit__(*exc)
        finally:
            self._stop()

    def _stop(self):
        for s in self.socks.values():
            s.close()
        if self.link is not None:
            self.link.unlink(missing_ok=True)
        for p in self.procs:      # these children only, by their own handles
            if p.poll() is None:
                p.terminate()
                try: p.wait(timeout=10)
                except subprocess.TimeoutExpired: p.kill(); p.wait(timeout=10)

    def send(self, method, address, who, headers=None, data=None, content=None):
        """One request, to the server the proxy would give the address to."""
        u = urlsplit(address)
        path = u.path + ("?" + u.query if u.query else "")
        h = {**(headers or {}), "cookie": self.cookie[who]} if who else dict(headers or {})
        first = u.path.split("/")[1] if u.path.startswith("/") else ""
        body = {"data": data} if content is None else {"content": content}
        if first in CHILDREN:
            return self._out.request(method, f"http://127.0.0.1:{self.ports[first]}{path}", headers={**h, "host": "board.example.invalid"}, follow_redirects=False, **body)
        return self._root.request(method, path, headers=h, follow_redirects=False, **body)

    def get(self, address, who, headers=PAGE):
        """The answer of `address` with its redirects followed: (response, the address that answered, the redirects)."""
        hops = []
        for _ in range(8):
            r = self.send("GET", address, who, headers)
            self.seen.append((who, address, r.text))
            if r.status_code not in (301, 302, 303, 307, 308):
                return r, address, hops
            to = urljoin(BOARD + address, r.headers.get("location", ""))
            u = urlsplit(to)
            if f"{u.scheme}://{u.netloc}" != BOARD:
                return r, address, hops + [to]
            address = u.path + ("?" + u.query if u.query else "")
            hops.append(address)
        return r, address, hops


if __name__ == "__main__" and len(sys.argv) > 1 and sys.argv[1] == "--board":      # one child board's process
    logging.disable(logging.INFO)
    _name, _dir, _port, _ports, _members_file, _ko = sys.argv[2], sys.argv[3], int(sys.argv[4]), json.loads(sys.argv[5]), sys.argv[6], sys.argv[7]
    _parent = os.getppid()

    def _with_parent():
        """A test that was killed takes its boards with it."""
        while os.getppid() == _parent:
            time.sleep(1)
        os._exit(0)
    threading.Thread(target=_with_parent, daemon=True).start()
    make_board(_name, _dir, _ports, _members_file, _ko, sys.argv[8])
    _app = start_board(_name)
    import uvicorn
    uvicorn.Server(uvicorn.Config(_app, log_level="critical", lifespan="on")).run(sockets=[socket.socket(fileno=int(sys.argv[9]))])
    raise SystemExit(0)
