"""tests/_home_look.py: the real board home on a loopback port, for the look check (tests/home_look_check.py) and the scenario that proves its rules (tests/home_look_rules_scenario.py).

Nothing here is a stub of the page. The server is the real app (`stackshot.web.server`, wrapped by the board's own address check, `BoardAddress`), started from a temporary config and store, with the front door's members
file behind it: two boards, `alpha` (this server's own, served at /harbor/ and shown as `harbor`) and `beta` (another server's: the stand-in below answers its home-rows read, the page draws its section from that). Two people:
`ada` is on both boards, `dee` on `alpha` alone. Korean is on for both, from a small locale folder of this file's own (ko.json with a few values: Korean strings live outside this repository). The browser is signed in
with the board's own cookie. Only the other board's pages and its answer-tokens route (an edge route, not this server's) are left to the caller to stand in.

    env = start(); env.base, env.cookie(who), env.kor (the Korean values), env.stop(); `english()` is the set of English texts the Korean values replace
"""
import json, logging, os, pathlib, re, socket, subprocess, sys, threading, time

SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _scratch, _instance

ADA, DEE = "ada@example.invalid", "dee@example.invalid"
ADA_NAME = "Ada L"        # her members-file display_name: the title shows it, never her address; dee has none and is shown by her key, `dee`
OWN, OTHER = "alpha", "beta"            # board ids (the members file's)
OWN_NAME, OTHER_NAME = "harbor", "sidekick"      # the one name of each (board-addresses.json): the address, the label, the id of every row
# Korean for the keys the home uses. Written as escapes so this file holds no Hangul (the repository's own text is English); `chr`-free, plain \u escapes of a string literal.
KOR = {
    "boards.signout": "\ub85c\uadf8\uc544\uc6c3",                 # Sign out
    "boards.account": "\uacc4\uc815",                              # Account
    "boards.logout.ask": "\ub85c\uadf8\uc544\uc6c3\ud560\uae4c\uc694?",    # Log out?
    "boards.logout.cancel": "\ucde8\uc18c",                        # Cancel
    "boards.title": "\ub0b4 \ubcf4\ub4dc",                         # My boards
    "boards.all": "\uc804\uccb4",                                  # all
    "home.step_done": "\uc644\ub8cc",                              # Done
    "home.confirm": "\ud655\uc778",                              # Confirm (a decision card's button)
    "home.send": "\ubcf4\ub0b4\uae30",                            # Send (the arrow's label for a screen reader)
    "home.recommended": "\ucd94\ucc9c",                          # recommended (the badge)
    "age.label.mine": "\ub0b4 \ucc28\ub840 {age}\uc9f8",             # your move for {age}
    "age.dur_min": "{n}\ubd84",                                   # {n}m
    "age.dur_hour": "{n}\uc2dc\uac04",                            # {n}h
    "age.dur_day": "{n}\uc77c",                                   # {n}d
    "home.confirmed": "\ud655\uc778 {time}",                       # Confirmed {time} (the Last activity row, when a confirm is newer than the last progress)
}


# The renderings the look check opens and the scenario fetches: (scope name, person, address, whether the page's title names the chips' selection: a person on several boards).
# `/?board=harbor` is one name in `?board=`, the board's place in the one home; `/harbor/` and the bare `/harbor` redirect to it (they must answer, not "not found"); the solo person is on one board.
SCOPES = (
    ("all", ADA, "/", True),
    ("one", ADA, "/?board=harbor", True),
    ("two", ADA, "/?board=harbor,sidekick", True),
    ("board", ADA, "/harbor/", True),
    ("bare", ADA, "/harbor", True),
    ("solo-all", DEE, "/", False),
    ("solo-board", DEE, "/harbor/", False),
)
NAV = {"accept": "text/html", "sec-fetch-mode": "navigate", "sec-fetch-dest": "document", "sec-fetch-site": "none"}      # what a browser sends to open a page


def edge(path: str) -> bool:
    """Whether `path` is the other board's address: the edge (a proxy in front of the servers) routes it to that board's server, so this one does not answer it; a check stands in for it."""
    return re.match(rf"^/{OTHER_NAME}(/|$|\?)", path) is not None


def _free_port() -> int:
    s = socket.socket(); s.bind(("127.0.0.1", 0)); p = s.getsockname()[1]; s.close(); return p


class Env:
    def __init__(self):
        self.kor = dict(KOR)
        self.base = ""
        self.tmp = ""
        self.opens = []         # (what, ...) of the stand-in's own requests, for the caller

    def cookie(self, who: str = ADA) -> dict:
        from stackshot.web.auth import signin as _signin
        return {"name": _signin._UI_COOKIE, "value": _signin._ui_sign(json.dumps({"email": who, "exp": time.time() + 3600})), "url": self.base}

    def stop(self) -> None:
        for s in self._stops:
            try: s()
            except Exception: pass


def start() -> Env:
    env = Env(); env._stops = []
    tmp = _scratch.mkdtemp(prefix="homelook-"); T = pathlib.Path(tmp); env.tmp = tmp
    server_port, stand_port = _free_port(), _free_port()
    env.base = f"http://127.0.0.1:{server_port}"
    SECRET = "[masked secret]" + "s" * 32
    (T / "members.json").write_text(json.dumps({"ada": {"boards": [OWN, OTHER], "emails": [ADA], "display_name": ADA_NAME}, "dee": {"boards": [OWN], "emails": [DEE]}}), encoding="utf-8")
    (T / "board-addresses.json").write_text(json.dumps({OWN: OWN_NAME, OTHER: OTHER_NAME}), encoding="utf-8")
    (T / "locales").mkdir()
    (T / "locales/ko.json").write_text(json.dumps(KOR, ensure_ascii=True), encoding="utf-8")
    for d in ("secrets", "store/a", "fleet/a", "state", "brain/projects", "touch"): (T / d).mkdir(parents=True, exist_ok=True)
    (T / "secrets/identity").write_text(SECRET)
    (T / f"secrets/{OTHER}-token").write_text("token-beta-" + "t" * 40)
    (T / f"secrets/{OWN}-token").write_text("token-alpha-" + "t" * 40)
    for f in (T / "secrets").iterdir(): f.chmod(0o600)
    # each person reads the pages in Korean
    (T / "state/ui-prefs.json").write_text(json.dumps({"users": {ADA: {"lang": "ko"}, DEE: {"lang": "ko"}}}), encoding="utf-8")

    toml = _instance.apply(_instance.base_toml())
    toml = toml.replace('session_links = "~/.local/state/salamander/fleet"', 'session_links = ""', 1); assert 'session_links = ""' in toml
    for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"),
                     ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"), ("project_touch", f"{tmp}/touch"), ("rules", f"{tmp}/RULES.md"), ("timezone", "Asia/Dubai")):
        toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
    toml = _instance.set_person(toml, "ada")
    board = f"http://127.0.0.1:{server_port}"
    for pat, rep in ((r'(?m)^prefixes = .*$', 'prefixes = ["[work] "]'), (r'(?m)^board_url = "[^"]*"', f'board_url = "{board}"'), (r'(?m)^base_url = "[^"]*"', f'base_url = "{board}"'),
                     (r'(?m)^emails = \[[^\]]*\]', f'emails = ["{ADA}"]'), (r'(?m)^ui_open = true', 'ui_open = false'), (r'(?m)^panel = true', 'panel = false')):
        toml, n = re.subn(pat, rep, toml); assert n == 1, pat
    assert re.search(r"(?m)^# locale_dir = ", toml), "the example config has no locale_dir line to turn on"
    toml = re.sub(r'(?m)^# locale_dir = "[^"]*"', f'locale_dir = "{tmp}/locales"', toml, count=1)
    toml += f'''
[behind_frontdoor]
members_file = "{tmp}/members.json"
board_name = "{OWN}"
identity_secret_file = "{tmp}/secrets/identity"

[frontdoor]
identity_header = "x-forwarded-user"
identity_secret_file = "{tmp}/secrets/identity"
members_file = "{tmp}/members.json"

[[frontdoor.backends]]
name = "{OWN}"
url = "http://127.0.0.1:{server_port}/mcp"
token_file = "{tmp}/secrets/{OWN}-token"

[[frontdoor.backends]]
name = "{OTHER}"
url = "http://127.0.0.1:{stand_port}/mcp"
token_file = "{tmp}/secrets/{OTHER}-token"
'''
    (T / "stackshot.toml").write_text(toml, encoding="utf-8")
    (T / "RULES.md").write_text("# rules\n", encoding="utf-8")
    os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off", STACKSHOT_FLEET_DIR=f"{tmp}/fleet"); os.environ.pop("STACKSHOT_URL", None)

    BUILD = "00000000-0000-4000-8000-000000000001"
    now = time.time(); H = 3600; D = 86400
    (T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "box-a", "claude": "1.0.0"}))
    (T / "fleet/a/sessions.json").write_text(json.dumps({BUILD: {"name": "alpha-build", "machine": "a", "seen": now}}))
    (T / "store/projects.json").write_text(json.dumps({"pages": {"projects/alpha": {"title": "Alpha", "name": "Alpha", "org": "work", "tags": [], "type": "project", "session": "alpha-build",
        "agents": {"alpha-build": "builds it"}, "back_agents": {"alpha-build": "builds it"}, "status": "active", "board": [], "board_open": 0}}}))
    (T / "brain/projects/alpha.md").write_text("---\ntitle: Alpha\n---\n\n# Alpha\n")

    def item(i, subject, age, confirmed_ago=None, **meta):
        meta = {"owner": BUILD, "project": "projects/alpha", **meta}
        (T / f"store/a/{i}.json").write_text(json.dumps({"id": str(i), "subject": subject, "description": "- A fixture item.", "status": "open", "updated": now - age, "state_updated": now - age,
                                                        "confirmed": now - (age if confirmed_ago is None else confirmed_ago), "metadata": meta}))
    ASK = "Decide: {q}? · Recommend: yes · Stakes: low · By: Mon"
    item(1, "[work] harbor agent job one", 3 * H, mover="alpha-build", next="alpha-build: build it")
    item(2, "[work] harbor decision about the launch", 6 * D, needs=["decision"], ask=ASK.format(q="ship the launch"), next="ada: decide the launch")
    item(3, "[work] harbor decision about the copy", 1 * H, needs=["decision"], ask=ASK.format(q="ship the copy"), next="ada: decide the copy")
    item(4, "[work] harbor blocked item", 2 * D, after=["a1"], next="alpha-build: continue once a1 is done")
    item(5, "[work] harbor agent job two", 7 * H, mover="alpha-build", next="alpha-build: write it")
    item(6, "[work] harbor step to run", 5 * H, state="your-step", step="ada: run the deploy command", owner_step="ada: run the deploy command", next="ada: run the deploy command")
    # an agent item whose confirm (20 minutes ago) is newer than its last progress (two hours ago): its Last activity row says `Confirmed <time>` after the row's own words (the other items' confirm is as old as their update)
    item(8, "[work] harbor agent job confirmed after its last progress", 3 * H, confirmed_ago=20 * 60, mover="alpha-build", next="alpha-build: keep going", last_activity={"at": now - 2 * H, "kind": "update", "what": "the build is half done"})
    (T / "store/a/7.json").write_text(json.dumps({"id": "7", "subject": "[work] harbor shipped item", "description": "- A fixture item.", "status": "completed", "updated": now - 2 * D, "state_updated": now - 2 * D,
                                                  "confirmed": now - 2 * D, "metadata": {"owner": BUILD, "project": "projects/alpha", "outcome": "done", "reason": "the thing shipped", "needs": []}}))
    (T / "store/next-id").write_text("40"); (T / "store/anchors.json").write_text("{}")
    git = lambda *a: subprocess.run(["git", "-C", f"{tmp}/store", "-c", "user.name=t", "-c", "user.email=t@example.invalid", *a], check=True, capture_output=True)
    git("init", "-q"); git("add", "-A"); git("commit", "-q", "-m", "fixture")
    logging.disable(logging.INFO)
    sys.path.insert(0, STACK)

    import uvicorn
    from starlette.applications import Starlette
    from starlette.responses import JSONResponse, PlainTextResponse
    from starlette.routing import Route
    from stackshot.web import server, all_boards as _ab, home_rows as _rows, publish as _web_publish
    from stackshot.core import frontdoor_identity as _ident
    from stackshot.service import store as _svcstore, writes as _writes
    from stackshot.web.auth import signin as _signin
    from stackshot.web.tools import anchors as _wt_anchors, route as _wt_route
    _web_publish._publish = _wt_anchors._publish = _wt_route._publish = lambda: None
    _signin._ui_client_id = lambda: "test-client"
    _signin._auth_mode = lambda: "google"
    with _writes.ITEM_LOCK:
        for k in ("1", "2", "3", "4", "5", "6", "7", "8"):
            _writes.save(f"a{k}", _svcstore._load(f"a{k}"))

    def other_board_rows() -> dict:
        """The rows as the other board's own server draws them: the same renderer's rows, its own words in them."""
        d = json.loads(json.dumps(_rows.read(_rows.viewer_of(ADA))).replace("harbor ", OTHER_NAME + " "))
        return d

    async def lists(request):
        who = _ident.verify(SECRET.encode(), request.headers.get(_ident.HEADER))
        if not who or request.headers.get("authorization") != "Bearer token-beta-" + "t" * 40:
            return PlainTextResponse("refused", status_code=403)
        env.opens.append(("home-rows", who))
        return JSONResponse(other_board_rows())

    def serve(app, port):
        srv = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="critical", lifespan="auto"))
        th = threading.Thread(target=srv.run, daemon=True); th.start()
        for _ in range(200):
            if srv.started: break
            time.sleep(0.05)
        if not srv.started: raise SystemExit("a test server did not start")
        env._stops.append(lambda: (setattr(srv, "should_exit", True), setattr(srv, "force_exit", True), th.join(5)))

    serve(Starlette(routes=[Route("/frontdoor/home-rows", lists)]), stand_port)
    _ab.TIMEOUT_SECONDS = 60.0      # the checks on this board are about what the page draws: a slow machine must not turn a board's rows into "slow" (tests/all_boards_scenario.py covers that)
    serve(server.mcp.http_app(), server_port)
    from stackshot.web import ui as _ui
    assert _ui.PREFIX == "/" + OWN_NAME, f"the board's own address is not the prefix: {_ui.PREFIX!r}"
    return env


def english() -> set[str]:
    """The English text of each key the Korean values replace (the words that must not be left on a Korean page)."""
    from stackshot.web import i18n
    return {i18n.EN[k] for k, v in KOR.items() if i18n.EN.get(k) != v}


def other_board_section(n) -> bool:
    """A section the other board's server drew (the rows of `sidekick`): its words are that server's, not this page's language."""
    if n.tag == "details":      # a state section's sub-section for a board (`home.<state>.<board>`)
        fold = n.attrs.get("data-fold", "")
        parts = fold.split(".")
        return len(parts) == 3 and parts[0] == "home" and parts[2] not in ("", OWN_NAME)
    return n.tag == "section" and n.attrs.get("id", "").startswith("board-") and n.attrs.get("id") != "board-" + OWN_NAME
