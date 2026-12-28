"""tests/_twoboards.py: two boards on two stores for the scenarios of the personal-source consent (tests/consent_crossing_scenario.py) — made-up data, temp folders.

The SHARED board runs as a child process of the scenario (this file run as `_twoboards.py --shared <dir> <port> <token file> [<items>]`: a real uvicorn server on a local port, a real store whose items are
in consent state A for member-a, a machine token for the fleet name box-a, where member-a's sessions run, and one for box-far, where none does). The PERSONAL board is the scenario's own process: `build("personal", ...)`
makes its folders and config, `wire("personal")` its people and kind, and its routes are served through Starlette's test client.

    import _twoboards as TB
    with TB.Shared(tmp, items=3) as sh:            # starts the child, waits for it to serve, ends it by its own pid on the way out
        sh.rows()                                  # the shared board's `GET /client/consents?member=member-a`, over HTTP
        sh.post("consent-verdict", {...})          # a write to it, over HTTP, with the box-a token (or token="far")
        TB.tree(sh.dir / "store")                  # a hash of a folder: what a refusal must not change

A scenario that imports this module builds the personal board (`TB.build("personal", tmp, port)`) before it imports any stackshot module; the child does the same for the shared one."""
import hashlib, json, os, pathlib, re, socket, subprocess, sys, time

SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
sys.path.insert(0, SCR); sys.path.insert(0, STACK)
import _instance, _env
ADA = "member-a@example.org"
GM = "gmail:0123456789abcdef"
OWNER_S = "00000000-0000-4000-8000-000000000001"
AGENT = "00000000-0000-4000-8000-000000000002"
SHARED_SUBJECT = "SHAREDSUBJECTWORDS"


def build(role, tmp, port, items=2):
    """The folders, the config and the fixture items of one board (role shared | personal); sets the environment the code reads before it is imported."""
    T = pathlib.Path(tmp)
    url = f"http://127.0.0.1:{port}"
    toml = _instance.apply(_instance.base_toml())
    toml = toml.replace('session_links = "~/.local/state/salamander/fleet"', 'session_links = ""', 1)
    for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"), ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"),
                     ("project_touch", f"{tmp}/touch"), ("rules", f"{tmp}/RULES.md"), ("timezone", "Asia/Dubai")):
        toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
    toml = _instance.set_person(toml, "member-a")
    for pat, rep in ((r'(?m)^prefixes = .*$', 'prefixes = ["[work] "]'), (r'(?m)^board_url = "[^"]*"', f'board_url = "{url}"'), (r'(?m)^base_url = "[^"]*"', f'base_url = "{url}"'),
                     (r'(?m)^emails = \[[^\]]*\]', f'emails = ["{ADA}"]'), (r'(?m)^ui_open = true', 'ui_open = false'), (r'(?m)^panel = true', 'panel = false'), (r'(?m)^port = \d+', f'port = {port}')):
        toml = re.sub(pat, rep, toml)
    (T / "stackshot.toml").write_text(toml, encoding="utf-8")
    (T / "RULES.md").write_text("# rules\n\n" + "- a rule the connector serves, long enough to count as a rulebook.\n" * 20, encoding="utf-8")
    os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off", STACKSHOT_FLEET_DIR=f"{tmp}/fleet"); os.environ.pop("STACKSHOT_URL", None)
    for d in ("store/a", "fleet/a", "state/anchors", "brain/projects", "secrets", "touch"): (T / d).mkdir(parents=True, exist_ok=True)
    now = time.time()
    (T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "box-a", "claude": "1.0.0"}))
    (T / "fleet/a/sessions.json").write_text(json.dumps({OWNER_S: {"name": "alpha-build", "machine": "a", "seen": now}, AGENT: {"name": "alpha-main", "machine": "a", "seen": now},
        "00000000-0000-4000-8000-0000000000a1": {"name": "member-a", "machine": "a", "seen": now}, "00000000-0000-4000-8000-0000000000a2": {"name": "agent-a", "machine": "a", "seen": now}}))
    (T / "store/projects.json").write_text(json.dumps({"pages": {"projects/alpha": {"title": "Alpha", "name": "Alpha", "org": "work", "tags": [], "type": "project", "session": "alpha-main",
        "agents": {"alpha-main": "the front", "alpha-build": "builds it"}, "back_agents": {"alpha-build": "builds it"}, "status": "active", "board": [], "board_open": 0}}}))
    (T / "brain/projects/alpha.md").write_text("---\ntitle: Alpha\n---\n\n# Alpha\n")
    if role == "shared":      # items that wait on the member's mail thread, consent state A for member-a (item 3: state B, the member ticked a summary)
        for i in range(1, items + 1):
            meta = dict(owner=OWNER_S, project="projects/alpha", wait_kind="anchor", wait_anchor=GM, wait_event="a reply with the signed document", ask_by="2099-01-01", mover="alpha-main", needs=[],
                        next="alpha-main: wait for the partner's reply",
                        consent={"source": "the mail thread", "condition": "a reply", "item": f"a{i}", "member": "member-a", "state": "B" if i == 3 else "A", "may_cross": "summary" if i == 3 else "none", **({} if i == 3 else {"offer": "A"})})
            (T / f"store/a/{i}.json").write_text(json.dumps({"id": str(i), "subject": f"[work] {SHARED_SUBJECT}", "description": "- A fixture item.", "status": "open", "updated": now - 3600,
                                                              "state_updated": now - 3600, "confirmed": now - 3600, "created": now, "metadata": meta}))
    (T / "store/next-id").write_text("40"); (T / "store/anchors.json").write_text("{}")
    git = lambda *a: subprocess.run(["git", "-C", f"{tmp}/store", "-c", "user.name=t", "-c", "user.email=t@example.invalid", *a], check=True, capture_output=True)
    git("init", "-q"); git("add", "-A"); git("commit", "-q", "-m", "fixture")


def wire(role):
    """The modules, with the board's people and kind; the notifications that would leave the process are stubbed."""
    from stackshot.core import config as _cfg
    from stackshot.service import telling
    from stackshot.web import publish as _web_publish, page_debts as _web_page_debts
    from stackshot.web.tools import anchors as _wt_anchors, route as _wt_route
    _env.no_publish()
    _web_page_debts._owing_note = lambda debtor: ""
    _env.notices()
    telling.tell_kind = lambda kind, gid, owner, note, tag="wake": None
    telling.tell_own_move = lambda gid, owner, note, **k: None
    telling.gate_result = lambda: ("", "")
    telling.tell_comment = lambda *a, **k: []
    _cfg.CFG["consent"] = {"enforce_from": "2026-12-10"}
    if role == "shared":
        _cfg.CFG["members"] = [{"name": "member-a", "emails": [ADA], "agents": ["agent-a"], "personal_board": "personal-a"}, {"name": "member-b", "emails": ["member-b@example.org"]}]
        _cfg.CFG["board"] = {**(_cfg.CFG.get("board") or {}), "kind": "shared"}
    else:
        _cfg.CFG["members"] = [{"name": "member-a", "emails": [ADA], "agents": ["agent-a"]}]
        _cfg.CFG["board"] = {**(_cfg.CFG.get("board") or {}), "kind": "personal"}
    return _cfg


def tree(root):
    """A hash of every file under `root` (a store's .git left out): what a refusal must not change."""
    h = hashlib.sha256()
    for p in sorted(pathlib.Path(root).rglob("*")):
        if p.is_file() and ".git" not in p.parts:
            h.update(str(p.relative_to(root)).encode()); h.update(p.read_bytes())
    return h.hexdigest()


def free_port():
    import socket
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0)); return s.getsockname()[1]


class Shared:
    """The shared board as a child process. `with Shared(tmp, items=2) as sh`: serves on sh.port, its folders under sh.dir, its tokens in sh.token / sh.token_far (the fleet names box-a and box-far)."""

    def __init__(self, tmp, items=2):
        self.dir = pathlib.Path(tmp) / "shared"; self.dir.mkdir(parents=True, exist_ok=True)
        self.sock = socket.socket(); self.sock.bind(("127.0.0.1", 0))      # bound, not listening: handed to the child, so no other server can take the port
        self.port, self.items, self.proc = self.sock.getsockname()[1], items, None
        self.tokfile = self.dir / "token.path"

    def __enter__(self):
        self.proc = subprocess.Popen([sys.executable, os.path.abspath(__file__), "--shared", str(self.dir), str(self.port), str(self.tokfile), str(self.items), str(self.sock.fileno())],
                                     stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, pass_fds=[self.sock.fileno()])
        import httpx
        for _ in range(150):
            if self.proc.poll() is not None: break
            if self.tokfile.exists() and self.tokfile.read_text().strip():
                self.token, self.token_far = self.tokfile.read_text().split()[:2]
                try:
                    if httpx.get(self.url + "/client/consents", params={"member": "member-a"}, headers=self.h(), timeout=3).status_code == 200:
                        self.sock.close()      # the child has its own handle and listens on it
                        return self
                except Exception: pass
            time.sleep(0.2)
        if self.proc.poll() is None: self.proc.kill()      # hung: stopped before its error output is read
        err = self.proc.stderr.read()[-2000:].decode(errors="replace")
        self.__exit__()
        raise RuntimeError("the shared board did not start: " + err)

    def __exit__(self, *exc):
        self.sock.close()
        if self.proc is not None and self.proc.poll() is None:      # this child only: its own pid, never a name
            self.proc.terminate()
            try: self.proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                self.proc.kill(); self.proc.wait(timeout=10)
        if self.proc is not None and self.proc.stderr is not None: self.proc.stderr.close()
        return False

    @property
    def url(self): return f"http://127.0.0.1:{self.port}"

    def h(self, far=False): return {"Authorization": "Bearer " + (self.token_far if far else self.token)}

    def rows(self):
        import httpx
        return httpx.get(self.url + "/client/consents", params={"member": "member-a"}, headers=self.h(), timeout=5).json()["consents"]

    def get(self, path, far=False):
        import httpx
        return httpx.get(self.url + path, headers=self.h(far), timeout=10)

    def post(self, what, body, far=False, headers=None):
        import httpx
        r = httpx.post(self.url + "/client/" + what, json=body, headers=self.h(far) if headers is None else headers, timeout=20)
        try: return r.status_code, r.json()
        except Exception: return r.status_code, r.text


if __name__ == "__main__" and len(sys.argv) > 1 and sys.argv[1] == "--shared":      # the shared board's process
    _tmp, _port, _tokfile = sys.argv[2], int(sys.argv[3]), sys.argv[4]
    build("shared", _tmp, _port, int(sys.argv[5]) if len(sys.argv) > 5 else 2)
    from stackshot.web import server
    from stackshot.fleet import client as _client
    wire("shared")
    pathlib.Path(_tokfile).write_text(open(_client.mint("box-a")).read().strip() + " " + open(_client.mint("box-far")).read().strip() + "\n")
    import uvicorn
    uvicorn.Server(uvicorn.Config(server.mcp.http_app(), log_level="warning", lifespan="on")).run(sockets=[socket.socket(fileno=int(sys.argv[6]))])
