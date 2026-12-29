"""Scenario test: the left menu of a member who has no sala account, and the not-set-up page of sala's screens. The servers are tests/_member_boards.py: the one at `/` (board `main`, run by ada, who
has sala) and the boards `shop` and `barn` behind the same address; zed is on `shop`, pia on both, neither on `main`.

  - the menu's rows are the pinned record of sala's menu (shared/sala-menu.json), written by tools/sync_sala_menu.py and named in the catalog as sala names them (less sala's "(in preparation)" on a row stackshot has a page for);
  - the frame is the owner's: the fold button, the icon and the account name at the menu's head, no `stackshot: <name>` title, and at its foot the account row with the sign-in address, theme, language and sign out;
  - every row and popup entry of the record that is not the admins' is drawn for a member, and no admin one;
  - a member without sala has the menu on every page they open, each row goes to a page that answers, and each sala screen's row opens a two-line page;
  - the owner, a frame's load, a fragment, a refusal and a signed-out browser get no menu;
  - sala's screens and the shell still refuse that member, and no request of theirs reaches the sessions manager;
  - Machines and Usage are the admins': no row, no not-set-up page, and each refusal is logged; a board's own admin who does not run the instance gets no Runners and no Machines data either;
  - `/chat` of a member without sala is the not-set-up chat page itself (the menu's Chat row opens it, their own board's `/<board>/chat` sends them there); on a shared board it is refused as before.

    tests/run-suite member_menu        -> exit 0 / 1"""
import contextlib, html, json, os, pathlib, re, socket, subprocess, sys, threading, time
from urllib.parse import urlsplit

SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
sys.path.insert(0, SCR); sys.path.insert(0, STACK)
import _member_boards, _scratch
from _member_boards import BOARD, HIDDEN, PAGE

fails = []
VIEWS = {"search", "open", "done", "projects", "canvas"}
SCREENS = {"chat", "overview", "jobs", "shell"}
GREYED = set()


def check(name, cond, got=None):
    print(("ok    " if cond else "FAIL  ") + name + ("" if cond or got is None else f"  :: {str(got)[:900]}"), flush=True)
    if not cond:
        fails.append(name)


def screen_row(rid, href):
    """Whether a sala screen's row goes where it should: Chat to `/chat`, every other to its not-set-up page."""
    path = urlsplit(href).path
    return path == "/chat" if rid == "chat" else path.endswith(f"/not-set-up/{rid}")


def menu_of(text):
    """({row id: its address, "" for a greyed one}, the id marked as the current page), None for a page with no menu."""
    m = re.search(r'<nav id="mm" popover[^>]*>(.*?)</nav>', text, re.S)
    if not m:
        return None
    links = re.findall(r'<a class="mm-r" id="mm-(\w+)" href="([^"]*)"( aria-current="page")?>', m.group(1))
    rows = {rid: html.unescape(href) for rid, href, _cur in links}
    rows.update({rid: "" for rid in re.findall(r'<span class="mm-r mm-off" id="mm-(\w+)" role="link" aria-disabled="true">', m.group(1))})
    return rows, "".join(rid for rid, _href, cur in links if cur)


# ---------------------------------------------------------------- the record and the tool that writes it
RAIL = """
  const IC = {
    search: '<circle cx="11" cy="11" r="7"/>',
    chat: '<path d="M4 4h16v12H4z"/>',
    overview: '<rect x="4" y="4" width="6" height="6"/>',
    open: '<path d="M4 6h16"/>',
    machines: '<path d="M4 4h16v6H4z"/>',
    usage: '<path d="M4 20h16"/>',
    shell: '<path d="M4 6l4 4-4 4"/>',
    audits: '<path d="M4 8h16"/>',
  };
  const runnersRow = rowOf("runners", "v3.menu.runners", "./");
  const auditsRow = boardRow("audits", "app.tab.audits", "./");
  const screens = groupNav("v3-screens", "v3.menu.sessions");
  const SCREENS = [["chat", "ui.hdr.chat", ""], ["overview", "common.overview", "#overview"], ["machines", "common.machines", "#machines"], ["usage", "common.usage", "#usage"]];
  top.append(L.chat);
  const shellRow = el("button", { type: "button", id: "v3-go-shell", class: "v3-nav", label: "common.shell" }, icon(IC.shell));
  const BOARD = [["open", "v3.board.open", ADDR.open, true]];
  const boardNav = groupNav("v3-board-group", "v3.menu.board");
  const searchIc = el("button", { type: "button", id: "v3-nav-search", class: "v3-nav", label: "common.search" }, icon(IC.search));
"""
WORDS = {"common.search": "Search", "ui.hdr.chat": "Chat", "common.overview": "Overview", "common.shell": "Shell", "v3.board.open": "Open items", "v3.menu.board": "Board", "v3.menu.sessions": "Sessions", "common.machines": "Machines", "common.usage": "Usage", "app.tab.audits": "Audits",
         "v3.menu.color": "Theme", "side.lang": "Language", "v3.menu.advanced": "Advanced", "v3.menu.signOut": "Sign out"}
FOOT = """
  const ROW_ICON = {
    theme: '<path d="M4 4h4"/>',
    language: '<path d="M4 8h4"/>',
    advanced: '<path d="M4 12h4"/>',
    signOut: '<path d="M4 16h4"/>',
    notifications: '<path d="M4 20h4"/>',
  };
"""


def the_record():
    from tools import sync_sala_menu as sync
    from stackshot.web import i18n
    from stackshot.web.ui import member_menu
    check("the record agrees with its own sha256", sync.verify(pathlib.Path(STACK)) == [], sync.verify(pathlib.Path(STACK)))
    ids = [r["id"] for r in member_menu.rows()]
    check("the record holds the rows of sala's menu in its order, without the admin-only ones",
          ids == ["search", "chat", "open", "done", "projects", "canvas", "overview", "jobs", "shell"], ids)
    check("a row is stackshot's own page or one of sala's screens", {r["id"] for r in member_menu.rows() if r["kind"] == "screen"} == SCREENS, member_menu.rows())
    # sala's "(in preparation)" marks a row greyed there; a row stackshot has its own page for is a working link here, so its name drops the marker. Every other row is named as the record names it.
    said = {f"menu.{r['id']}": r["label"].removesuffix(" (in preparation)") if r["id"] in VIEWS else r["label"] for r in member_menu.rows()}
    said.update({f"menu.group.{g['id']}": g["heading"] for g in member_menu.GROUPS if g["heading"]})
    differ = {k: (i18n.EN.get(k), v) for k, v in said.items() if i18n.EN.get(k) != v}
    check("the catalog names every row and heading as the record does", not differ, differ)

    tmp = pathlib.Path(_scratch.mkdtemp(prefix="member-menu-sync-"))
    sala, root = tmp / "sala", tmp / "root"
    (root / "shared").mkdir(parents=True)
    static = sala / "web/src/sala_web/static"; static.mkdir(parents=True)

    def write(rail, foot=FOOT):
        (sala / sync.RAIL).write_text(rail, encoding="utf-8")
        (sala / sync.FOOT).write_text(foot, encoding="utf-8")
        (sala / sync.LABELS).write_text("window.EN = {\n" + "".join(f"  {json.dumps(k)}: {json.dumps(v)},\n" for k, v in WORDS.items()) + "};\n", encoding="utf-8")

    def commit():
        git = lambda *a: subprocess.run(["git", "-C", str(sala), "-c", "user.name=t", "-c", "user.email=t@example.invalid", *a], check=True, capture_output=True)
        git("add", "-A"); git("commit", "-q", "-m", "sala")

    subprocess.run(["git", "init", "-q", "-b", "main", str(sala)], check=True, capture_output=True)
    write(RAIL); commit()
    run = lambda *more: sync.main(["--sala", str(sala), "--root", str(root), *more])
    check("the tool: a record that is not there differs from sala", run() == 1)
    check("the tool: --apply writes it", run("--apply") == 0 and sync.verify(root) == [], sync.verify(root))
    got = {g["id"]: [(r["id"], r["kind"], r.get("admin", False)) for r in g["rows"]] for g in sync.load(root)["groups"]}
    check("the tool: the groups and rows are the rail's and the account popup's, the admins' marked", got == {
        "top": [("search", "view", False), ("chat", "screen", False)], "board": [("open", "view", False), ("audits", "view", True)],
        "sessions": [("overview", "screen", False), ("machines", "screen", True), ("usage", "screen", True), ("shell", "screen", False)],
        "foot": [("theme", "foot", False), ("language", "foot", False), ("advanced", "foot", True), ("signOut", "foot", False)]}, got)
    check("the tool: the written record matches sala", run() == 0)
    rec = root / sync.RECORD
    rec.write_text(rec.read_text(encoding="utf-8").replace('"Chat"', '"Talk"'), encoding="utf-8")
    check("a record edited by hand is found", bool(sync.verify(root)) and run() == 1, sync.verify(root))
    for what, rail, foot in (("a rail row", RAIL + '  const x = rowOf("fresh", "common.shell");\n', FOOT), ("an account popup entry", RAIL, FOOT.replace("notifications:", "fresh:"))):
        write(rail, foot)
        check(f"the tool: {what} it does not know is an error", run("--apply", "--allow-dirty") == 2)
    write(RAIL.replace("top.append(L.chat);", ""))
    check("the tool: a changed sala tree is not applied", run("--apply") == 2)
    check("the tool: a menu it cannot read is an error, never a shorter menu", run("--apply", "--allow-dirty") == 2)


# ---------------------------------------------------------------- the pages
class Manager:
    """A listener where the sessions manager would be: it counts the connections made to it and closes each."""

    def __enter__(self):
        self.calls = 0
        self._stop = threading.Event()
        self._sock = socket.socket()
        self._sock.bind(("127.0.0.1", 0)); self._sock.listen(); self._sock.settimeout(0.1)
        self.port = self._sock.getsockname()[1]
        self._thread = threading.Thread(target=self._serve, daemon=True); self._thread.start()
        return self

    def _serve(self):
        while not self._stop.is_set():
            try:
                c, _addr = self._sock.accept()
            except OSError:
                continue
            self.calls += 1
            c.close()

    def __exit__(self, *exc):
        self._stop.set(); self._thread.join(timeout=5); self._sock.close()


@contextlib.contextmanager
def logged():
    """The (account, page) of each admin-page refusal the server at `/` writes to the access log meanwhile."""
    from stackshot.core import access_log
    real, lines = access_log.event, []

    def keep(name, outcome="ok", **kw):
        if name == "admin_page_refused":
            lines.append((kw.get("account"), kw.get("tool")))
        real(name, outcome, **kw)

    access_log.event = keep
    try:
        yield lines
    finally:
        access_log.event = real


def folds(text):
    """The ids of a page's foldable sections."""
    return set(re.findall(r'data-fold="([\w-]+)"', text))


def board_admin_only(boards):
    """pia alone on barn: barn's own admin, not an admin of the instance."""
    print("--- an admin of one board who does not run the instance", flush=True)
    from stackshot.web.auth import admin as _admin
    md = "# b · machines: box-a 1.0 · rendered by stackshot\n\n## Machines\nbox\n\n## Anchor hub\nhub\n"
    got = _admin.board_md_for(md, True, False)
    check("board.md for that admin: the Anchor hub, not Machines", "## Anchor hub" in got and "Machines" not in got and "machines:" not in got, got)
    r = boards.send("GET", "/barn/runners.json", "ada", {"accept": "application/json"})
    check("ada, who runs the instance, reads barn's Runners data", r.status_code == 200, (r.status_code, r.text[:200]))
    got = folds(boards.get("/barn/items/a2", "ada")[0].text)
    check("ada's panel on barn has Machines and Runners (so the check below is not vacuous)", {"machines", "runners", "audit-panel"} <= got, sorted(got))
    was = boards.members.read_text(encoding="utf-8")
    try:
        listed = json.loads(was)
        for key, rec in listed.items():
            if key != "pia":
                rec["boards"] = [b for b in rec["boards"] if b != "barn"]
        boards.members.write_text(json.dumps(listed), encoding="utf-8")
        r = boards.send("GET", "/barn/receivers.json", "pia", {"accept": "application/json"})
        check("pia is barn's admin: the Anchor hub's data, which only the side panel shows, is the instance admin's", r.status_code == 403, r.status_code)
        for name in ("runners.json", "versions.json", "versions.ssh.json"):
            r = boards.send("GET", f"/barn/{name}", "pia", {"accept": "application/json"})
            check(f"pia /barn/{name}: 403", r.status_code == 403, (r.status_code, r.text[:200]))
        r = boards.send("GET", "/barn/runners", "pia", PAGE)
        check("pia /barn/runners: 403, not sent on to /runners", r.status_code == 403, (r.status_code, r.headers.get("location")))
        r = boards.send("POST", "/barn/runners/switch", "pia", {"origin": BOARD, "content-type": "application/x-www-form-urlencoded"}, content=b"box=box-a&act=off")
        check("pia POST /barn/runners/switch: 403", r.status_code == 403, (r.status_code, r.text[:200]))
        r, final, _hops = boards.get("/barn/items/a2", "pia")
        got = folds(r.text)
        check("pia /barn/items/a2: no side panel, which is the instance admin's", r.status_code == 200 and 'id="panel"' not in r.text and not got & {"machines", "runners", "audit-panel"}, (r.status_code, final, sorted(got)))
    finally:
        boards.members.write_text(was, encoding="utf-8")


def whole_menu(text):
    """Which of the record's rows and popup entries a page draws, and whether that is exactly the ones that are not the admins'. Read from the record itself, so a group the renderer drops is found."""
    groups = json.loads((pathlib.Path(STACK) / "shared/sala-menu.json").read_text(encoding="utf-8"))["groups"]
    missing = [r["id"] for g in groups for r in g["rows"] if not r.get("admin") and f'id="mm-{r["id"]}"' not in text]
    shown = [r["id"] for g in groups for r in g["rows"] if r.get("admin") and f'id="mm-{r["id"]}"' in text]
    return missing, shown


def frame(boards, who, address):
    """The owner's frame on a member's page: the menu's head, no title in the header, and the account row with its popup."""
    r = boards.get(address, who)[0]
    text = r.text
    missing, shown = whole_menu(text)
    check(f"{who} {address}: every row and account entry that is not the admins' is drawn, and no admin one", not missing and not shown, (missing, shown))
    nav = text.split('<nav id="mm"', 1)[-1].split("</nav>", 1)[0]
    check(f"{who} {address}: the fold button, the icon and the account name head the menu", all(w in nav for w in ('id="mm-fold"', 'class="mm-mark" href="/"', f'<span class="mm-l">{who}</span>')), nav[:600])
    check(f"{who} {address}: no `stackshot: <name>` title on the page", 'class="site acct-n"' not in text)
    check(f"{who} {address}: sign out is the popup's alone, no second link on the page", text.count('href="/ui/logout"') == 1, text.count('href="/ui/logout"'))
    said = re.findall(r'id="mm-email">([^<]*)<', nav)
    check(f"{who} {address}: the account row opens a popup with their own sign-in address", 'popovertarget="mm-pop"' in nav and said == [f"{who}@example.invalid"], said)
    check(f"{who} {address}: nobody else's address", set(re.findall(r"[\w.]+@example\.invalid", nav)) == {f"{who}@example.invalid"}, nav[-900:])
    check(f"{who} {address}: theme, language and sign out", all(w in nav for w in ('id="mm-theme"', 'data-lang="en"', 'data-lang="ko"')) and re.search(r'<a [^>]*id="mm-signOut" href="/ui/logout"', nav), nav[-900:])
    saves = html.unescape((re.findall(r'data-save="([^"]*)"', nav) or [""])[0]).split()
    mine = {"/prefs/lang", *(f"/{b}/prefs/lang" for b in _member_boards.ON[who] if b != BOARD_AT_ROOT)}
    check(f"{who} {address}: the language is saved on the root and each of their boards, no other", set(saves) == mine, saves)
    for to in saves:
        a = boards.send("POST", to, who, {"origin": BOARD, "content-type": "application/json"}, content=json.dumps({"lang": "en"}).encode())
        check(f"{who} POST {to}: saved", a.status_code == 200, (a.status_code, a.text[:200]))


BOARD_AT_ROOT = "main"


def pages(boards):
    send, get = boards.send, boards.get
    rows_wanted = VIEWS | SCREENS | GREYED

    def shows_menu(address, who="zed", here=""):
        r, final, _hops = get(address, who)
        got = menu_of(r.text)
        check(f"{who} {address}: the page has the menu, every row in it", r.status_code == 200 and got is not None and set(got[0]) == rows_wanted and r.text.count('id="mm"') == 1,
              (r.status_code, final, got and sorted(got[0])))
        if got is None:
            return {}, r
        rows, current = got
        check(f"{who} {address}: the button that opens it is in the page's header, once", r.text.count('<header class="top"><button type="button" class="b ico" id="mm-show" popovertarget="mm"') == 1 and r.text.count('id="mm-show"') == 1)
        check(f"{who} {address}: a sala screen's row goes to its not-set-up page, no row is greyed",
              all(screen_row(i, rows.get(i, "")) for i in SCREENS) and all(rows.get(i) == "" for i in GREYED), rows)
        check(f"{who} {address}: the current row is {here or 'none'}", current == here, current)
        return rows, r

    def follows(rows, on, who="zed"):
        for rid, href in rows.items():
            if not href:
                continue
            r, final, _hops = get(href, who)
            got = menu_of(r.text)
            check(f"{who} {on}: the {rid} row ({href}) opens a page with the menu", r.status_code == 200 and got is not None and '<header class="top' in r.text, (r.status_code, final, r.text[:200]))

    at = {"/": "", "/shop/": "", "/open?board=shop": "open", "/closed": "done", "/closed?board=shop": "done", "/projects?board=shop": "projects", "/canvas?board=shop": "canvas", "/shop/search?q=SHOPWORD": "search",
          "/shop/items/a2": "", "/shop/items/a2/brief": "", "/shop/projects/shopproj": ""}
    for address, here in at.items():
        rows, r = shows_menu(address, here=here)
        follows(rows, address)
        check(f"zed {address}: nothing of the board they are not on", not any(w in r.text for w in HIDDEN), [w for w in HIDDEN if w in r.text])
    rows, _r = shows_menu("/")
    check("zed, on one board: the board's rows name it", all(rows.get(i, "").endswith("?board=shop") for i in VIEWS), rows)
    two, _r = shows_menu("/", who="pia")
    check("pia, on two boards with none named: Search, Open items, Projects and Canvas go to `/`, Closed to every board's", [two.get(i) for i in ("search", "open", "projects", "canvas", "done")] == ["/", "/", "/", "/", "/closed"], two)
    follows(two, "/", who="pia")
    for who, address in (("zed", "/"), ("zed", "/shop/items/a2"), ("pia", "/"), ("pia", "/projects?board=barn")):
        frame(boards, who, address)
    named, _r = shows_menu("/projects?board=barn", who="pia", here="projects")
    check("pia, on a board's page: the rows name that board", all(named.get(i, "").endswith("?board=barn") for i in VIEWS), named)

    print("--- the not-set-up pages", flush=True)
    from stackshot.web.ui import member_menu
    labels = {r["id"]: r["label"] for r in member_menu.rows()}
    for rid in sorted(SCREENS):
        for address in (f"/not-set-up/{rid}", f"/shop/not-set-up/{rid}"):
            rows, r = shows_menu(address, here=rid)
            main = r.text.split("<main", 1)[-1].split("</main>", 1)[0]
            words = " ".join(re.sub(r"<[^>]+>", " ", main.split("</header>", 1)[-1]).split())
            want = f"{labels[rid]} {labels[rid]} is not set up yet. It comes with your own machine."
            check(f"zed {address}: the row's name and the one sentence, nothing else", html.unescape(words) == want, words)
            drawn = [html.unescape(a) for a in re.findall(r'(?:href|src|action)="([^"]*)"', r.text)]
            through = [a for a in drawn if a != "/chat" and "/not-set-up/" not in a and re.match(r"(?:/[\w-]+)?/(?:sessions|chat|overview|machines|usage|jobs|board|s|lane|new|side|find|harness)(?:[/?#]|$)", urlsplit(a).path or "")]
            check(f"zed {address}: no link to a sala screen, no frame", not through and "<iframe" not in r.text, through)
            check(f"zed {address}: not kept by the browser", "no-store" in r.headers.get("cache-control", ""), r.headers.get("cache-control"))
    for address, who in (("/not-set-up/chat", "ada"), ("/shop/not-set-up/shell", "ada"), ("/not-set-up/runners", "zed"), ("/not-set-up/audits", "zed"), ("/not-set-up/open", "zed"),
                         ("/not-set-up/canvas", "zed"), ("/not-set-up/nothing", "zed"), ("/barn/not-set-up/chat", "zed")):
        r = send("GET", address, who, PAGE)
        check(f"{who} {address}: refused, with no menu", r.status_code in (403, 404) and menu_of(r.text) is None and "is not set up" not in r.text, (r.status_code, r.text[:200]))
    with logged() as lines:
        for who in ("zed", "pia"):
            for rid in ("machines", "usage"):
                r = send("GET", f"/not-set-up/{rid}", who, PAGE)
                check(f"{who} /not-set-up/{rid}: refused, with no menu", r.status_code == 404 and menu_of(r.text) is None and "is not set up" not in r.text, (r.status_code, r.text[:200]))
    check("each of those refusals is one access-log line", lines == [(w + "@example.invalid", p) for w in ("zed", "pia") for p in ("machines", "usage")], lines)
    for rid in ("machines", "usage"):
        r = send("GET", f"/shop/not-set-up/{rid}", "zed", PAGE)
        check(f"zed /shop/not-set-up/{rid}: refused", r.status_code == 404 and "is not set up" not in r.text, r.status_code)
    out = send("GET", "/not-set-up/chat", None, PAGE)
    check("signed out: the sign-in, not the page", out.status_code == 302 and out.headers.get("location", "").startswith("/ui/login"), (out.status_code, out.headers.get("location")))

    print("--- who and what gets no menu", flush=True)
    for address in ("/", "/closed", "/open?board=main", "/projects?board=main", "/shop/items/a2"):
        r = get(address, "ada")[0]
        check(f"ada {address}: the owner's page has no menu of ours", r.status_code == 200 and 'id="mm' not in r.text and "#mm{" not in r.text, (r.status_code, r.text[:200]))
    r = send("GET", "/closed", "zed", {"accept": "text/html", "sec-fetch-dest": "iframe", "sec-fetch-mode": "navigate"})
    check("a frame's load: no menu", r.status_code == 200 and menu_of(r.text) is None, r.status_code)
    r = send("GET", "/closed", "zed", {"accept": "*/*", "sec-fetch-dest": "empty", "sec-fetch-mode": "cors", "x-sala-shell": "1"})
    check("a fragment: no menu", r.status_code == 200 and menu_of(r.text) is None, r.status_code)
    r = send("GET", "/closed?board=main", "zed", PAGE)
    check("a refused page: no menu", r.status_code == 404 and menu_of(r.text) is None, r.status_code)
    on_no_board(boards)


NO_BOARD = ("/", "/closed", "/not-set-up/chat", "/not-set-up/shell")      # pages of the root that name no board
ONE_BOARD = ("search", "open", "projects", "canvas")


def words_of(text):
    """What a not-set-up page says under its header."""
    main = text.split("<main", 1)[-1].split("</main>", 1)[0]
    return html.unescape(" ".join(re.sub(r"<[^>]+>", " ", main.split("</header>", 1)[-1]).split()))


def own_chat(boards, menu):
    """Called while barn is pia's own personal board and shop is shared: `/chat`, with the sessions manager configured, `chat_at_root` on and off."""
    from stackshot.core import config as _cfg
    keyf = boards.root / "main/secrets/proxy.key"
    keyf.write_text("k" * 40, encoding="utf-8"); keyf.chmod(0o600)
    had = _cfg.CFG.get("sessions_proxy")
    # barn in the default boards folder, as on a real install, so shop's own server knows whose board it is
    assert os.environ["HOME"] == os.environ["STACKSHOT_TEST_HOME"], "only ever written under the suite's own HOME"
    link = pathlib.Path(os.path.expanduser("~/.config/stackshot/boards/barn"))
    link.parent.mkdir(parents=True, exist_ok=True); link.symlink_to(boards.root / "barn")
    with Manager() as manager:
        try:
            for at_root in (True, False):
                _cfg.CFG["sessions_proxy"] = {"url": f"https://127.0.0.1:{manager.port}", "host": "manager.example.invalid", "key_file": str(keyf), "chat_at_root": at_root, "timeout_seconds": 5}
                on = f"chat_at_root {at_root}"
                before = manager.calls
                for method in ("GET", "HEAD"):
                    for who in ("pia", "zed"):
                        r = boards.send(method, "/chat", who, PAGE)
                        check(f"{who} {method} /chat, {on}: answered there, not kept", r.status_code == 200 and "no-store" in r.headers.get("cache-control", ""), (r.status_code, r.headers.get("location")))
                    r = boards.send(method, "/barn/chat", "pia", PAGE)
                    check(f"pia {method} /barn/chat, {on}: 302 to /chat, not kept", (r.status_code, r.headers.get("location"), r.headers.get("cache-control")) == (302, "/chat", "no-store"),
                          (r.status_code, r.headers.get("location")))
                for who in ("pia", "zed"):
                    page = boards.send("GET", "/chat", who, PAGE).text
                    check(f"{who} /chat, {on}: chat is not set up yet, under the menu with Chat current",
                          words_of(page) == "Chat Chat is not set up yet. It comes with your own machine." and (menu_of(page) or ({}, ""))[1] == "chat", (words_of(page), menu_of(page)))
                for address in (*NO_BOARD, "/chat", "/projects?board=shop"):
                    check(f"pia {address}, {on}: the Chat row opens /chat", menu(address).get("chat") == "/chat", menu(address))
                for who, address in (("pia", "/shop/chat"), ("zed", "/shop/chat"), ("zed", "/barn/chat"), ("pia", "/sessions/chat")):
                    r, final, _hops = boards.get(address, who)
                    check(f"{who} {address}, {on}: refused", r.status_code in (403, 404) and "is not set up" not in r.text, (r.status_code, final, r.text[:120]))
                check(f"no member request reached the sessions manager, {on}", manager.calls == before, manager.calls - before)
                r = boards.send("GET", "/chat", "ada", PAGE)
                if at_root:
                    check(f"ada /chat, {on}: still passed to the sessions manager", manager.calls == before + 1, (r.status_code, manager.calls - before))
                else:
                    check(f"ada /chat, {on}: still a 302 to /sessions/chat", (r.status_code, r.headers.get("location")) == (302, "/sessions/chat"), (r.status_code, r.headers.get("location")))
        finally:
            link.unlink()
            if had is None:
                _cfg.CFG.pop("sessions_proxy", None)
            else:
                _cfg.CFG["sessions_proxy"] = had


def own_board(boards):
    """pia is on shop and barn. barn is their own personal board once its config says `personal` and the members file lists only pia on it: a page that names no board then opens barn's Search, Open items and
    Projects. Closed stays every board's."""
    from stackshot.core import config as _cfg
    members, tomls = boards.members, {n: boards.root / n / "stackshot.toml" for n in ("shop", "barn")}
    was_members, was = members.read_text(encoding="utf-8"), {n: f.read_text(encoding="utf-8") for n, f in tomls.items()}
    had = _cfg.CFG.get("board_create")

    def setup(personal, alone):
        """The boards of `personal` say so in their config; pia is the only member of those of `alone`."""
        for n, f in tomls.items():
            text, hits = re.subn(r'(?m)^kind = "(?:shared|personal)"', f'kind = "{"personal" if n in personal else "shared"}"', was[n])
            assert hits == 1, n
            f.write_text(text, encoding="utf-8")
        listed = json.loads(was_members)
        for key, rec in listed.items():
            if key != "pia":
                rec["boards"] = [b for b in rec["boards"] if b not in alone]
        members.write_text(json.dumps(listed), encoding="utf-8")

    def menu(address):
        got = menu_of(boards.get(address, "pia")[0].text)
        return got[0] if got else {}

    def none_picked(why):
        for address in NO_BOARD:
            rows = menu(address)
            check(f"pia {address}, {why}: no board is picked", [rows.get(i) for i in (*ONE_BOARD, "done")] == [*("/" for _ in ONE_BOARD), "/closed"], rows)

    try:
        _cfg.CFG["board_create"] = {"boards_dir": str(boards.root)}
        setup(personal=(), alone=("barn",))
        none_picked("alone on a shared board")
        setup(personal=("barn",), alone=())
        none_picked("on a personal board that has another member")
        setup(personal=("shop", "barn"), alone=("shop", "barn"))
        none_picked("with two personal boards of their own")

        print("--- a member with a personal board of their own", flush=True)
        setup(personal=("barn",), alone=("barn",))
        for address in NO_BOARD:
            rows = menu(address)
            want = {i: f"/{i}?board=barn" for i in ONE_BOARD} | {"done": "/closed"}
            check(f"pia {address}: Search, Open items, Projects and Canvas name their own board, Closed every board's", {i: rows.get(i) for i in want} == want, rows)
            for rid in ONE_BOARD:
                r, final, _hops = boards.get(rows.get(rid) or "/", "pia")
                got = menu_of(r.text)
                check(f"pia {address}: the {rid} row opens that page of their own board",
                      r.status_code == 200 and urlsplit(final).path == f"/barn/{rid}" and got is not None and got[1] == rid, (r.status_code, final, got and got[1]))
        rows = menu("/projects?board=shop")
        check("pia, on another board's page: the rows name that board, not their own", all(rows.get(i, "").endswith("?board=shop") for i in VIEWS), rows)
        own_chat(boards, menu)
    finally:
        members.write_text(was_members, encoding="utf-8")
        for n, f in tomls.items():
            f.write_text(was[n], encoding="utf-8")
        if had is None:
            _cfg.CFG.pop("board_create", None)
        else:
            _cfg.CFG["board_create"] = had


def on_no_board(boards):
    """gus is listed with a brain and no board: a signed-in person, but no member of a board."""
    from stackshot.web.auth import signin as _signin
    address, was = "gus@example.invalid", boards.members.read_text(encoding="utf-8")
    boards.cookie["gus"] = "stackshot_ui=" + _signin._ui_sign(json.dumps({"email": address, "exp": time.time() + 3600}))
    try:
        boards.members.write_text(json.dumps({**json.loads(was), "gus": {"boards": ["mind-brain"], "emails": [address]}}), encoding="utf-8")
        r = boards.get("/", "gus")[0]
        check("gus, on no board: the page is served, with no menu", r.status_code == 200 and 'id="mm' not in r.text, (r.status_code, r.text[:200]))
        check("gus, on no board: the page keeps its own sign-out link", r.text.count('href="/ui/logout"') == 1, r.text.count('href="/ui/logout"'))
        r = boards.send("GET", "/not-set-up/chat", "gus", PAGE)
        check("gus, on no board: the not-set-up page is refused", r.status_code in (403, 404) and "is not set up" not in r.text, (r.status_code, r.text[:200]))
    finally:
        boards.members.write_text(was, encoding="utf-8")


def sala_stays_the_owners(boards):
    from stackshot.core import config as _cfg
    from starlette.websockets import WebSocketDisconnect
    keyf = boards.root / "main/secrets/proxy.key"
    keyf.write_text("k" * 40, encoding="utf-8"); keyf.chmod(0o600)
    had = _cfg.CFG.get("sessions_proxy")
    with Manager() as manager:
        _cfg.CFG["sessions_proxy"] = {"url": f"https://127.0.0.1:{manager.port}", "host": "manager.example.invalid", "key_file": str(keyf), "chat_at_root": True, "timeout_seconds": 5}
        try:
            addresses = ("/s/x", "/overview", "/machines", "/usage", "/jobs", "/jobs/x", "/new", "/side", "/find", "/harness", "/board", "/lane/1", "/sessions", "/sessions/", "/sessions/chat",
                         "/sessions/terminal", "/sessions/tty/", "/sessions/api/list", "/runners", "/audits", "/shop/audits", "/shop/sessions/terminal", "/shop/chat")
            with logged() as lines:
                for address in ("/machines", "/usage", "/board"):
                    boards.send("GET", address, "zed", PAGE)
            check("zed /machines, /usage and /board: each refusal is logged", lines == [("zed@example.invalid", p) for p in ("machines", "usage", "board")], lines)
            for address in addresses:
                r, final, _hops = boards.get(address, "zed")
                check(f"zed {address}: still refused ({r.status_code} at {final})", r.status_code in (403, 404) or (r.status_code == 200 and urlsplit(final).path == "/"), (r.status_code, final, r.text[:120]))
            r = boards.get("/chat", "zed")[0]
            check("zed /chat: the not-set-up chat page, not the manager's", r.status_code == 200 and words_of(r.text) == "Chat Chat is not set up yet. It comes with your own machine.", (r.status_code, r.text[:200]))
            r = boards.send("POST", "/sessions/api/send", "zed", {"origin": BOARD, "sec-fetch-site": "same-origin", "content-type": "application/json"}, content=b"{}")
            check("zed, a write to the manager: refused", r.status_code in (403, 404), r.status_code)
            closed = None
            with logged() as lines:
                try:
                    with boards._root.websocket_connect("/sessions/tty/ws", headers={"cookie": boards.cookie["zed"], "origin": BOARD, "host": urlsplit(BOARD).netloc}, subprotocols=["tty"]) as ws:
                        ws.receive_text()
                except WebSocketDisconnect as e:
                    closed = e.code
            check("zed, the terminal's socket: refused", closed == 1008, closed)
            check("zed, the terminal's socket: the refusal is logged", lines == [("zed@example.invalid", "sessions")], lines)
            check("no request of zed's reached the sessions manager", manager.calls == 0, manager.calls)
            rows = menu_of(boards.get("/", "zed")[0].text)
            check("zed's menu is the same with the manager configured, and names no address of it",
                  rows is not None and all(screen_row(i, h) for i, h in rows[0].items() if i in SCREENS), rows)
            boards.send("GET", "/sessions/api/list", "ada", {"accept": "application/json", "sec-fetch-mode": "cors"})
            check("the owner's request does reach it (the count is a real one)", manager.calls >= 1, manager.calls)
        finally:
            if had is None:
                _cfg.CFG.pop("sessions_proxy", None)
            else:
                _cfg.CFG["sessions_proxy"] = had


def main():
    with _member_boards.Boards("member-menu-", instance=True, personal=("barn",)) as boards:
        the_record()
        pages(boards)
        own_board(boards)
        sala_stays_the_owners(boards)
        board_admin_only(boards)
    print(f"\n{len(fails)} failed", flush=True)
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
