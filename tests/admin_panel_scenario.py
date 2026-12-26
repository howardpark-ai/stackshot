"""Scenario test for the admin of a board: who sees the side panel's Machines, Runners, Anchor hub and Audit sections, and who may read or start what feeds them (core/members.py `admins`,
web/auth/admin.py, web/ui/render_panel.py panel_blocks) — made-up members, a temp folder, the routes through Starlette's test client, no network.

Covers:
  * who the admin is: the first member when no member is written `admin = true`, else the members written so (several allowed), by address and by the viewer name a page is drawn for; a one-member board's
    page (viewer "") is the admin's, a board of several drawn for nobody is not; `admin` that is not true or false is a fault of the config (problems());
  * the page: the admin's side panel holds Machines, Runners, Anchor hub, Audit and Projects; any other member's holds Projects only (and the language and color settings), the four sections empty and
    no text of them (no machine name, no Audit now button, no receiver card), on the home and on an item page; the page script asks no receivers.json for anyone but the admin;
  * the routes: /runners, /runners.json, /runners/switch, /audits, /audit/status, /audit/now, /receivers.json and /versions.json answer a member who is no admin 403 with the one sentence, no-store, and
    do not run what they feed (no audit cued); board.md is whole for the admin and, for anyone else, has no Machines section, no Anchor hub section and no machines part in its head line (the file and a
    standby's in-memory render alike); the admin is let in; signed out is the sign-in as before; the MCP `brief` tool
    gives each caller the head the web gives (a member by address, an agent key as the member it is listed under, an agent no member lists whole, a board with auth off as nobody signed in on the web); with the sign-in left to the edge, nobody signed in is the admin of a one-member board and refused on a board of several; someone signed in who is no member is never the admin, while a signed-in sole member is.

    tests/run-suite admin_panel        → exit 0 / 1"""
import asyncio, json, logging, os, pathlib, re, sys, time

SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _scratch, _instance
sys.path.insert(0, STACK)
tmp = _scratch.mkdtemp(prefix="admin-panel-"); T = pathlib.Path(tmp)
BOARD = "https://board.example.invalid"
ADA, BEA = "ada@example.invalid", "bea@example.invalid"
toml = _instance.apply(_instance.base_toml())
toml = toml.replace('session_links = "~/.local/state/salamander/fleet"', 'session_links = ""', 1); assert 'session_links = ""' in toml
for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"),
                 ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"), ("project_touch", f"{tmp}/touch"), ("rules", f"{tmp}/RULES.md"), ("timezone", "Asia/Dubai")):
    toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
toml = _instance.set_emails(_instance.set_person(toml, "ada"), [ADA])
for pat, rep in ((r'(?m)^board_url = "[^"]*"', f'board_url = "{BOARD}"'), (r'(?m)^base_url = "[^"]*"', f'base_url = "{BOARD}"'), (r'(?m)^ui_open = true', 'ui_open = false')):
    toml, n = re.subn(pat, rep, toml); assert n == 1, pat
toml, n = re.subn(r'(?m)^(\[audit\][^\n]*\n)enabled = false', r'\g<1>enabled = true', toml); assert n == 1
toml += f'\n[[members]]\nname = "bea"\nemails = ["{BEA}"]\n'
(T / "stackshot.toml").write_text(toml, encoding="utf-8")
(T / "RULES.md").write_text("# rules\n\n" + "- a rule the connector serves, long enough to count as a rulebook.\n" * 20, encoding="utf-8")
os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off", STACKSHOT_FLEET_DIR=f"{tmp}/fleet"); os.environ.pop("STACKSHOT_URL", None)
for d in ("store/a", "fleet/a", "state/anchors", "state/audit", "state/site", "brain/projects", "secrets", "touch"): (T / d).mkdir(parents=True)
now = time.time()
(T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "boxmark-a", "claude": "1.0.0"})); (T / "fleet/a/sessions.json").write_text("{}")
(T / "store/projects.json").write_text(json.dumps({"pages": {}})); (T / "store/anchors.json").write_text("{}"); (T / "store/next-id").write_text("40")
(T / "store/a/1.json").write_text(json.dumps({"id": "1", "subject": "item one", "description": "- A fixture item.", "status": "open", "updated": now - 3600, "state_updated": now - 3600,
                                              "confirmed": now - 3600, "metadata": {"mover": "ada", "next": "ada: look at it"}}))
(T / "state/site/versions.json").write_text(json.dumps({"packages": []}))
logging.disable(logging.INFO)
fails, ran = [], []


def check(name, cond, got=None):
    ran.append(name)
    if not cond:
        fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:700]}" if got is not None else ""), flush=True)


from stackshot.core import config as _cfg, members as _members
from stackshot.audit import audit as _audit_mod
from stackshot.service import store as _svcstore, telling as _telling, writes as _writes
from stackshot.web import publish as _web_publish, server
from stackshot.web.board_home import _board_home_drop
from stackshot.web.auth import admin as _admin, oauth as _oauth, signin as _signin
from stackshot.web.tools import anchors as _wt_anchors, route as _wt_route

_web_publish._publish = _wt_anchors._publish = _wt_route._publish = lambda: None
_signin._ui_client_id = lambda: "test-client"
_signin._auth_mode = lambda: "google"      # the sign-in is asked for (the environment's "off" is for the server's own OAuth, which this suite never starts)
cued = []
_audit_mod.cue = lambda reason: (cued.append(reason), (202, "audit cued"))[1]
with _writes.ITEM_LOCK:
    _writes.save("a1", _svcstore._load("a1"))

from starlette.testclient import TestClient
from stackshot.web import render as _rmod
from stackshot.web.ui import render as _uirender

_rmod.provision_lag = _uirender.provision_lag = lambda now: [("lagbox-a", True)]      # one box behind: the board's text and the home page draw a provisioning line
LINE = "Provision needed for"

COOKIE = {e: _signin._ui_sign(json.dumps({"email": e, "exp": time.time() + 3600})) for e in (ADA, BEA)}
app = server.mcp.http_app()
ADMIN_GET = ("/runners", "/runners.json", "/audits", "/audit/status", "/receivers.json", "/versions.json")
SECTIONS = ("machines", "runners", "anchorhub", "audit-panel")
DRAWN = ("machines", "runners", "audit-panel")      # the sections this fixture draws for the admin (it has no receiver, so its Anchor hub section is empty for everyone)


def section(page, key):
    m = re.search(rf"<!--ps:{key}-->(.*?)<!--/ps:{key}-->", page, flags=re.S)
    return None if m is None else m.group(1)


if True:
    with TestClient(app, base_url=BOARD, raise_server_exceptions=False) as c:
        def req(method, path, who=None, **kw):
            c.cookies.clear()
            if who:
                c.cookies.set(_signin._UI_COOKIE, COOKIE[who])
            return c.request(method, path, follow_redirects=False, **kw)

        # ============================================================ who the admin is
        check("the first member is the admin when none is written admin", [p.name for p in _members.admins()] == ["ada"] and _members.is_admin_email(ADA) and not _members.is_admin_email(BEA))
        check("a viewer is the admin by name; nobody (the page every member shares) is not, on a board of several", _members.is_admin_viewer("ada") and not _members.is_admin_viewer("bea") and not _members.is_admin_viewer(""))
        check("an address no member has is no admin", not _members.is_admin_email("zed@example.invalid") and not _members.is_admin_email(""))
        listed = _cfg.CFG["members"]
        saved = [dict(t) for t in listed]
        listed[1]["admin"] = True
        check("a member written admin = true is the admin, and the first member then is not", [p.name for p in _members.admins()] == ["bea"] and _members.is_admin_email(BEA) and not _members.is_admin_email(ADA))
        listed[0]["admin"] = True
        check("several admins are allowed", [p.name for p in _members.admins()] == ["ada", "bea"])
        listed[0]["admin"] = "yes"
        check("an admin that is not true or false is a fault of the config", any("admin is not true or false" in x for x in _members.problems()), _members.problems())
        listed[:] = [dict(t) for t in saved]
        one = _cfg.CFG["members"]
        _cfg.CFG["members"] = one[:1]
        check("a one-member board: the page every member shares is the admin's", _members.is_admin_viewer("") and _members.is_admin_viewer("ada"))
        _cfg.CFG["members"] = one

        # ============================================================ the page
        for path, label in (("/", "the home"), ("/items/a1", "an item page")):
            adm, mem = req("GET", path, ADA), req("GET", path, BEA)
            check(f"{label}: the admin's page is 200 and its panel has its admin sections, each with its heading", adm.status_code == 200 and all(section(adm.text, k) and 'class="hdr"' in section(adm.text, k) for k in DRAWN), [(k, (section(adm.text, k) or "-")[:120]) for k in SECTIONS])
            check(f"{label}: a member who is no admin gets 200 and the four sections empty", mem.status_code == 200 and all(section(mem.text, k) == "" for k in SECTIONS), [(k, (section(mem.text, k) or "")[:80]) for k in SECTIONS])
            check(f"{label}: ... with Projects and the language and color settings still there", bool(section(mem.text, "projects-panel")) and 'id="panel-colors"' in mem.text, mem.status_code)
            bare = re.sub(r"(?is)<script.*?</script>", "", mem.text)
            check(f"{label}: ... and no text of the admin's sections: no machine name, no Audit card or button, no receiver card", "boxmark-a" not in bare and 'id="audit"' not in bare and "data-rcv" not in bare and "/audit/now" not in bare, [m for m in ("boxmark-a", "id=audit", "data-rcv", "/audit/now") if m in bare])
        adm_home, mem_home = req("GET", "/", ADA).text, req("GET", "/", BEA).text
        check("the admin's home draws the provisioning line", 'id="provision"' in adm_home and LINE in adm_home and "lagbox-a" in adm_home)
        check("the home of a member who is no admin has no provisioning line", 'id="provision"' not in mem_home and LINE not in mem_home and "lagbox-a" not in mem_home)
        check("the admin's home names the machine (so the check above is not vacuous)", "boxmark-a" in adm_home, None)
        check("the page script asks receivers.json for the admin only", "function rcv(){if(gone||true)return;" in mem_home and "function rcv(){if(gone)return;" in adm_home)

        # ============================================================ the routes
        for path in ADMIN_GET:
            r = req("GET", path, BEA)
            check(f"GET {path}: a member who is no admin is refused: 403, the one sentence, no-store", r.status_code == 403 and r.text == _admin.REFUSED and r.headers.get("cache-control") == "no-store", (r.status_code, r.text[:80]))
            r = req("GET", path, ADA)
            check(f"GET {path}: the admin is let in (it is not the refusal)", r.text != _admin.REFUSED and r.status_code != 403, (r.status_code, r.text[:80]))
            r = req("GET", path)
            check(f"GET {path}: signed out is the sign-in, as before (302 to it for a browser)", r.status_code == 302 and r.headers["location"].startswith("/ui/login"), (r.status_code, dict(r.headers)))
        r = req("POST", "/audit/now", BEA)
        check("POST /audit/now: a member who is no admin is refused and nothing is cued", r.status_code == 403 and r.text == _admin.REFUSED and cued == [], (r.status_code, cued))
        r = req("POST", "/audit/now", ADA)
        check("POST /audit/now: the admin starts the audit", r.status_code == 202 and cued == ["button"], (r.status_code, cued))
        r = req("POST", "/runners/switch", BEA, content=b"box=x&act=off&token=x")
        check("POST /runners/switch: a member who is no admin is refused with the one sentence", r.status_code == 403 and r.text == _admin.REFUSED, (r.status_code, r.text[:80]))
        r = req("POST", "/runners/switch", ADA, content=b"box=x&act=off&token=x")
        check("POST /runners/switch: the admin gets past the admin check (the form's own checks answer)", r.text != _admin.REFUSED, (r.status_code, r.text[:80]))

        # ============================================================ the refusal page is in the member's language
        saved_ui = dict(_cfg.CFG.get("ui") or {})
        (T / "locales").mkdir()
        (T / "locales/ko.json").write_text(json.dumps({"adminonly.title": "KO-ADMIN-TITLE", "adminonly.text": "KO-ADMIN-TEXT"}), encoding="utf-8")
        _cfg.CFG.setdefault("ui", {})["locale_dir"] = str(T / "locales")
        r = req("GET", "/audits", BEA, headers={"Accept": "text/html", "Sec-Fetch-Mode": "navigate", "Sec-Fetch-Dest": "document"})
        check("a member who opens an admin page reads the refusal page in the catalog's language", r.status_code == 403 and 'lang="ko"' in r.text and "KO-ADMIN-TITLE" in r.text and "KO-ADMIN-TEXT" in r.text, (r.status_code, r.text[:200]))
        _cfg.CFG["ui"] = saved_ui

        # ============================================================ board.md
        import stackshot.web.routes.board_pages as _bp
        full = _rmod.render_all(str(T / "store"))["full"]
        full = full.replace("## Task board", "## Anchor hub\n\n| receiver | state |\n|---|---|\n| r1 | DOWN: boom |\n\n## Task board", 1)
        (T / "board.md").write_text(full, encoding="utf-8")
        HEADPART = " · machines: "
        check("the fixture's board.md has the sections (so the checks below are not vacuous)", "## Machines" in full and "## Anchor hub" in full and HEADPART in full and "## Task board" in full and "## Your move\n\n" + LINE + " lagbox-a\n\n" in full, full[:400])
        r = req("GET", "/board.md", ADA)
        check("GET /board.md: the admin gets the file whole", r.status_code == 200 and r.text == full, r.status_code)
        r = req("GET", "/board.md", BEA)
        check("GET /board.md: a member who is no admin gets 200 with no Machines, no Anchor hub, no machines part, no machine name, no receiver error",
              r.status_code == 200 and "## Machines" not in r.text and "## Anchor hub" not in r.text and HEADPART not in r.text and "boxmark-a" not in r.text and "boom" not in r.text, r.text[:400])
        check("GET /board.md: ... and no provisioning line under Your move", LINE not in r.text and "lagbox-a" not in r.text and "## Your move\n\n" in r.text, r.text[-600:])
        check("... and the rest is there: the head line, the Task board", "rendered by stackshot" in r.text and "## Task board" in r.text and "item one" in r.text, r.text[:400])
        r = req("GET", "/board.md")
        check("GET /board.md: signed out is the sign-in, as before", r.status_code == 302 and r.headers["location"].startswith("/ui/login"), (r.status_code, dict(r.headers)))
        _bp._ro.is_read_only = lambda: True       # a standby serves the in-memory render: the same rule
        _bp._RO_BOARD["r"] = {"full": full}; _bp._RO_BOARD["at"] = time.time()
        r, rb = req("GET", "/board.md", ADA), req("GET", "/board.md", BEA)
        check("standby: the admin gets the render whole; a member who is no admin gets neither section nor the machines part",
              r.text == full and rb.status_code == 200 and "## Machines" not in rb.text and "## Anchor hub" not in rb.text and HEADPART not in rb.text and "## Task board" in rb.text and LINE not in rb.text, rb.text[:300])
        _bp._ro.is_read_only = lambda: False; _bp._RO_BOARD["r"] = None

        def web_head(who):
            text = req("GET", "/board.md", who).text
            head = text[:text.find("\n## Your move")].rstrip()
            return re.sub(r"\]\(#task-([a-z])-([1-9]\d*)\)", lambda m: f"]({_telling.notice_link(m.group(1) + m.group(2))})", head)

        WEB = {who: web_head(who) for who in (ADA, BEA)}

        # ============================================================ board_md_for: fences, the final newline, the head part
        bm = _admin.board_md_for
        fenced = "# t\n\n## Notes\n\n```\n## Machines\n```\n\nkept line\n\n## Machines\n\n```\n## Other\n```\nhidden line\n\n## Task board\n\nrest\n"
        got = bm(fenced, False)
        check("board_md_for: a fenced `## Machines` inside another section hides nothing; a fenced `## X` inside a hidden section does not end the hiding",
              "kept line" in got and "\n## Machines\n```" not in got.replace("```\n## Machines\n```", "") and "hidden line" not in got and "## Other" not in got and "rest" in got and got.count("## Machines") == 1, got)
        check("board_md_for: the admin gets the text whole", bm(fenced, True) == fenced)
        last = "# t\n\n## Task board\n\nrest\n\n## Anchor hub\n\n| a | b |\n"
        check("board_md_for: a hidden last section keeps the file's final newline", bm(last, False).endswith("rest\n") and "Anchor" not in bm(last, False), repr(bm(last, False)))
        check("board_md_for: the machines part goes with or without ' · rendered by ' after it",
              bm("_1 open · machines: a 1.0 · c · rendered by stackshot_\n", False) == "_1 open · rendered by stackshot_\n" and bm("_1 open · machines: a 1.0 · c_\n", False) == "_1 open_\n"
              and bm("_1 open · machines: a 1.0 · c\n", False) == "_1 open\n", (bm("_1 open · machines: a 1.0 · c_\n", False),))

        quoted = "## Your move\n\n- Provision needed for a line an item wrote\n\n## Waiting\n\nProvision needed for x\n"
        check("board_md_for: only the board's own line under Your move goes, not an item's words", bm(quoted, False) == quoted, bm(quoted, False))

        # ============================================================ the site dir: an allow-list
        for nm, body in (("versions.ssh.json", '{"hosts": {"boxmark-a": "1.0"}}'), ("versions.latest.json", '{"latest": {}}'), ("robots.txt", "User-agent: *"), ("leftover.json", "{}"), ("machines-x.json", "{}"), ("secret.txt", "x")):
            (T / "state/site" / nm).write_text(body)
        for nm in ("versions.ssh.json", "machines-x.json", "versions.json"):
            rm, ra, rs = req("GET", "/" + nm, BEA), req("GET", "/" + nm, ADA), req("GET", "/" + nm)
            check(f"GET /{nm}: a member who is no admin is refused (403, the one sentence), the admin is let in, signed out is the sign-in",
                  rm.status_code == 403 and rm.text == _admin.REFUSED and "boxmark-a" not in rm.text and ra.status_code == 200 and rs.status_code == 302, (rm.status_code, ra.status_code, rs.status_code))
        for nm in ("versions.latest.json", "robots.txt"):
            check(f"GET /{nm}: a member still gets the public file", req("GET", "/" + nm, BEA).status_code == 200, nm)
        for nm in ("leftover.json", "secret.txt"):
            check(f"GET /{nm}: a file off the list is 404 for the member and the admin alike", req("GET", "/" + nm, BEA).status_code == 404 and req("GET", "/" + nm, ADA).status_code == 404, nm)

        # ============================================================ the sign-in left to the edge
        _cfg.CFG["auth"]["ui_open"] = True
        r = req("GET", "/audit/status")
        check("the sign-in left to the edge, a board of several: nobody signed in is refused the admin's routes", r.status_code == 403 and r.text == _admin.REFUSED, (r.status_code, r.text[:80]))
        r = req("GET", "/")
        check("... and its page has the four sections empty", r.status_code == 200 and all(section(r.text, k) == "" for k in SECTIONS), r.status_code)
        r = req("GET", "/audit/status", ADA)
        check("... a signed-in admin is let in", r.status_code == 200, r.status_code)
        _cfg.CFG["members"] = one[:1]
        _board_home_drop()      # the kept home of the page every member shares was drawn for a board of several
        r = req("GET", "/audit/status")
        check("... on a one-member board nobody signed in is its admin: let in", r.status_code == 200, r.status_code)
        r = req("GET", "/")
        check("... and its page has the sections", r.status_code == 200 and all(section(r.text, k) for k in DRAWN), r.status_code)
        r = req("GET", "/board.md")
        check("... on a one-member board nobody signed in reads board.md whole", r.status_code == 200 and r.text == full, r.status_code)
        # signed in but no member of the board: not the unnamed viewer, so no admin even with one member
        zed = "zed@example.invalid"
        COOKIE[zed] = _signin._ui_sign(json.dumps({"email": zed, "exp": time.time() + 3600}))
        for how in ("left to the edge", "off"):
            _cfg.CFG["auth"]["ui_open"] = how != "off"
            _signin._auth_mode = lambda: "off" if how == "off" else "google"
            r = req("GET", "/audit/status", zed)
            check(f"sign-in {how}, one member: a signed-in non-member is refused the admin's routes", r.status_code == 403 and r.text == _admin.REFUSED, (r.status_code, r.text[:80]))
            before = list(cued)
            r = req("POST", "/audit/now", zed)
            check(f"sign-in {how}: ... and starts no audit", r.status_code == 403 and cued == before, (r.status_code, cued))
            r = req("GET", "/board.md", zed)
            check(f"sign-in {how}: ... and reads board.md without the admin's parts", r.status_code == 200 and "## Machines" not in r.text and HEADPART not in r.text, r.status_code)
            for who, label in ((None, "nobody signed in"), (ADA, "the signed-in sole member")):
                r = req("GET", "/audit/status", who)
                check(f"sign-in {how}, one member: {label} is let in", r.status_code == 200, r.status_code)
        _signin._auth_mode = lambda: "google"
        _cfg.CFG["auth"]["ui_open"] = False
        r = req("GET", "/audit/status", ADA)
        check("sign-in on, one member with no admin written: the member who signs in is let in", r.status_code == 200, r.status_code)
        _cfg.CFG["auth"]["ui_open"] = True
        _cfg.CFG["members"] = one
        r = req("GET", "/board.md")
        check("... on a board of several nobody signed in reads board.md without the admin's parts", r.status_code == 200 and "## Machines" not in r.text and HEADPART not in r.text, r.status_code)
        _cfg.CFG["auth"]["ui_open"] = False

# ============================================================ the brief tool: the same head as the web's board.md
import fastmcp.server.dependencies as _deps
from fastmcp import Client
from fastmcp.server.auth import AccessToken

async def call_brief():
    async with Client(server.mcp) as cl:
        return (await cl.call_tool("brief", {})).content[0].text

def brief(**claims):
    was = _deps.get_access_token
    _deps.get_access_token = lambda: AccessToken(token="t", client_id="c", scopes=[], claims=claims)      # oauth._who reads the signed-in claims from here
    try:
        return asyncio.run(call_brief())
    finally:
        _deps.get_access_token = was

MARKS = ("## Machines", "## Anchor hub", HEADPART, "boxmark-a", "boom")

def whole(text):
    return all(x in text for x in ("## Machines", "## Anchor hub", HEADPART, "boom"))

def filtered(text):
    return "## Task board" in text and not [x for x in MARKS if x in text]

got = brief(email=ADA)
check("brief: the admin gets the head the web gives, whole", whole(got) and WEB[ADA] in got, got[:600])
got = brief(email=BEA)
check("brief: a member who is no admin gets the head the web gives, without the admin's parts", filtered(got) and WEB[BEA] in got and "item one" in got, got[:600])
real_agent = _oauth._agent
try:
    for name, member, want, label in (("ada-bot", 0, whole, "an agent listed under the admin gets the head whole"),
                                      ("bea-bot", 1, filtered, "an agent listed under a member who is no admin gets it without the admin's parts"),
                                      ("loose-bot", None, whole, "an agent no member lists gets it whole, as before")):
        if member is not None:
            _cfg.CFG["members"][member]["agents"] = [name]
        _oauth._agent = lambda name=name: name      # the key store's own check of the key is agent_keys' suite
        got = brief(via=_oauth._ident.KEY_VIA, agent=name)
        check(f"brief: {label}", want(got), got[:600])
finally:
    _oauth._agent = real_agent
    for t in _cfg.CFG["members"]:
        t.pop("agents", None)
both = _cfg.CFG["members"]
try:
    _signin._auth_mode = lambda: "off"
    got = brief()
    check("brief: auth off on a board of several is nobody the board can name, as on the web", filtered(got), got[:600])
    _cfg.CFG["members"] = both[:1]
    got = brief()
    check("brief: auth off on a one-member board reads the head whole", whole(got), got[:600])
finally:
    _cfg.CFG["members"] = both
    _signin._auth_mode = lambda: "google"
addresses = [t["emails"] for t in both]
try:
    for t in both:
        t["emails"] = []
    check("a member the board knows by name only (a front door may give no address) is judged by that name",
          [_admin.is_admin_caller(n) for n in (both[0]["name"], both[1]["name"], "nobody")] == [True, False, False])
finally:
    for t, was in zip(both, addresses):
        t["emails"] = was

print(f"{len(ran) - len(fails)}/{len(ran)} checks passed", flush=True)
sys.exit(1 if fails else 0)
