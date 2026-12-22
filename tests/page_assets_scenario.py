"""Scenario test for the pages' scripts and styles as cacheable files (web/page_assets.py) — fixture data, no live store, no network.

Covers, on the real app with Google sign-in on, a path prefix and the `/` shell:
  * a signed-in page stays `no-store`, holds no `<script>` or `<style>` block of 2000 characters or more, and links `/static/<hash>.js|css` (under the board's name, under its name);
  * each file is `private, max-age=31536000, immutable`, has its kind's content type and is named by the hash of its bytes;
  * with the files put back where the links stand, the page is the page as it was drawn: nothing lost, nothing moved;
  * no file holds anything of the fixture's members, items or agents, and no request adds a file;
  * signed out, with a forged cookie, or signed in with an address on no board: 401 `no-store`; a person of another board reads them (the `/` shell is drawn for them);
  * a Korean page's table of words is a file too; a page with its own content policy and a fragment for a shell are left as they are; a render cookie reads the files, and the release's live guard (tools/live_guard.py) finds the copy table and the theme through them.

    tests/run-suite page_assets      -> exit 0 / 1"""
import hashlib, json, logging, os, pathlib, re, subprocess, sys, time
SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
sys.path.insert(0, STACK); sys.path.insert(0, SCR); sys.path.insert(0, os.path.join(STACK, "tools"))
import _scratch, _instance, live_guard  # noqa: E402

tmp = _scratch.mkdtemp(prefix="page-assets-"); T = pathlib.Path(tmp)
BOARD = "https://board.example.invalid"
ADA, CEM, DOT = "ada@example.invalid", "cem@example.invalid", "dot@example.invalid"
MEMBERS = T / "members.json"
MEMBERS.write_text(json.dumps({"ada": {"boards": ["bd", "barn"], "emails": [ADA]}, "cem": {"boards": ["barn"], "emails": [CEM]}}))
toml = _instance.apply(_instance.base_toml())
toml = toml.replace('session_links = "~/.local/state/salamander/fleet"', 'session_links = ""', 1)
for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"),
                 ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"), ("project_touch", f"{tmp}/touch"), ("rules", f"{tmp}/RULES.md"), ("timezone", "Asia/Dubai")):
    toml = re.sub(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml)
toml = _instance.set_person(toml, "ada")
for pat, rep in ((r'(?m)^prefixes = .*$', 'prefixes = ["[work] "]'), (r'(?m)^board_url = "[^"]*"', f'board_url = "{BOARD}/bd"'), (r'(?m)^base_url = "[^"]*"', f'base_url = "{BOARD}"'),
                 (r'(?m)^emails = \[[^\]]*\]', f'emails = ["{ADA}"]'), (r'(?m)^ui_open = true', 'ui_open = false')):
    toml = re.sub(pat, rep, toml)
(T / "locales").mkdir(); (T / "locales/ko.json").write_text(json.dumps({"js.runners.no_answer": "no-answer-ko"}))      # a second language: one word of its own is enough for its table
toml, n = re.subn(r'(?m)^# locale_dir = "[^"]*"', f'locale_dir = "{tmp}/locales"', toml, count=1); assert n == 1, "locale_dir"
toml += f'''
[web]
path_prefix = "bd"

[behind_frontdoor]
members_file = "{MEMBERS}"
board_name = "bd"

[frontdoor]
identity_header = "x-forwarded-user"
members_file = "{MEMBERS}"

[[frontdoor.backends]]
name = "bd"
url = "http://127.0.0.1:1/mcp"
token_file = "{tmp}/secrets/t"

[[frontdoor.backends]]
name = "barn"
url = "http://127.0.0.1:1/mcp"
token_file = "{tmp}/secrets/t"
'''
(T / "stackshot.toml").write_text(toml)
(T / "RULES.md").write_text("# rules\n\n" + "- a rule the connector serves, long enough to count as a rulebook.\n" * 20)
(T / "home").mkdir()
os.environ["HOME"] = f"{tmp}/home"      # the render cookie is written under HOME
os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off", STACKSHOT_FLEET_DIR=f"{tmp}/fleet"); os.environ.pop("STACKSHOT_URL", None)
for d in ("store/a", "fleet/a", "state/anchors", "brain/projects", "secrets", "touch"):
    (T / d).mkdir(parents=True)
now = time.time()
(T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "box-a", "claude": "1.0.0"}))
(T / "store/projects.json").write_text(json.dumps({"pages": {"projects/alpha": {"title": "Alpha", "name": "Alpha", "org": "work", "tags": [], "type": "project", "status": "active",
    "agents": {"quokka-build": "builds it"}, "back_agents": {"quokka-build": "builds it"}, "board": [], "board_open": 0}}}))
(T / "brain/projects/alpha.md").write_text("---\ntitle: Alpha\n---\n\n# Alpha\n")
PRIVATE = ("zebrasubject", "zebradescription", "zebraquestion", "quokka-build", ADA, CEM)      # what only the fixture holds: none of it may be in a file the browser keeps


def item(n, **kw):
    meta = {"project": "projects/alpha", "mover": "quokka-build", "next": "quokka-build: build it"}
    meta.update(kw.pop("meta", {}))
    d = {"id": str(n), "subject": f"[work] zebrasubject {n}", "description": "- zebradescription.", "status": "open", "updated": now - 3600, "state_updated": now - 3600, "confirmed": now - 3600, "metadata": meta}
    d.update(kw)
    (T / f"store/a/{n}.json").write_text(json.dumps(d))


item(1)
item(2, meta={"mover": "ada", "needs": ["decision"], "next": "ada: answer",
              "ask": "Decide: whether to approve the zebraquestion · Recommend: Approve · Stakes: waiting a week delays the demo · By: no date",
              "options": [{"label": "Approve", "line": "Approve it", "recommended": True}, {"label": "Decline", "line": "Wait a week", "recommended": False}]})
item(3, status="completed", meta={"outcome": "done"})
(T / "store/next-id").write_text("40"); (T / "store/anchors.json").write_text("{}")
git = lambda *a: subprocess.run(["git", "-C", f"{tmp}/store", "-c", "user.name=t", "-c", "user.email=t@example.invalid", *a], check=True, capture_output=True)
git("init", "-q"); git("add", "-A"); git("commit", "-q", "-m", "fixture")
logging.disable(logging.INFO)

from starlette.testclient import TestClient  # noqa: E402
from stackshot.web import server, publish as _web_publish, uiprefs as _uiprefs  # noqa: E402
from stackshot.web.auth import render_cookie as _render_cookie, signin as _signin  # noqa: E402
from stackshot.service import store as _svcstore, writes as _writes  # noqa: E402

_web_publish._publish = lambda: None
_signin._ui_client_id = lambda: "test-client"
_signin._auth_mode = lambda: "google"
with _writes.ITEM_LOCK:
    for n in (1, 2, 3):
        _writes.save(f"a{n}", _svcstore._load(f"a{n}"))
app = server.mcp.http_app()

FAIL = []


def check(ok, what):
    print(("ok    " if ok else "FAIL  ") + what)
    if not ok:
        FAIL.append(what)


BLOCK = re.compile(r"<(script|style)\b[^>]*>(.*?)</\1>", re.S)
LINK = re.compile(r'<script(?: id="ssi")? src="((?:/bd)?/static/[^"]+)"></script>|<link rel="stylesheet" href="((?:/bd)?/static/[^"]+)">')
PAGES = ("/", "/?board=bd", "/bd/", "/bd/projects", "/bd/projects/alpha", "/bd/closed", "/bd/open", "/bd/audits", "/bd/runners", "/bd/search?q=zebra")


def person(c, email):
    c.cookies.clear()
    if email:
        c.cookies.set(_signin._UI_COOKIE, _signin._ui_sign(json.dumps({"email": email, "exp": time.time() + 3600})))


def page(c, path, **headers):
    return c.get(path, headers={"Accept": "text/html", **headers})


def links(body):
    return [a or b for a, b in LINK.findall(body)]


with TestClient(app, base_url=BOARD, raise_server_exceptions=False, follow_redirects=True) as c:
    person(c, ADA)
    seen = {}      # a file's address -> its bytes
    for path in PAGES:
        r = page(c, path)
        big = [len(text) for _, text in BLOCK.findall(r.text) if len(text) >= 2000]
        check(r.status_code == 200 and r.headers.get("cache-control") == "no-store", f"{path}: the signed-in page is served and stays no-store")
        check(not big, f"{path}: no script or style block of 2000 characters or more is sent in the page ({big})")
        here = links(r.text)
        check(bool(here) and any(u.endswith(".css") for u in here) and any(u.endswith(".js") for u in here), f"{path}: the page links its styles and scripts as files")
        for url in here:
            if url not in seen:
                a = c.get(url)
                kind = "text/css" if url.endswith(".css") else "text/javascript"
                seen[url] = a.content
                check(a.status_code == 200 and a.headers.get("cache-control") == "private, max-age=31536000, immutable" and a.headers.get("content-type", "").startswith(kind)
                      and url.rsplit("/", 1)[1].split(".")[0] == hashlib.sha256(a.content).hexdigest()[:12], f"{url}: kept for a year by this browser alone, named by its bytes")
    check(any(u.startswith("/bd/static/") for u in seen) and any(u.startswith("/static/") for u in seen), "the board's own pages ask under its name, the `/` shell asks at the root")
    held = [(url, word) for url, data in seen.items() for word in PRIVATE if word.encode() in data]
    check(bool(seen) and not held, f"no file holds anything of the fixture's members, items or agents ({held})")
    check("zebrasubject" in page(c, "/bd/").text, "the items stay in the page")

    first = next(iter(seen), "/static/000000000000.js")
    for who, label in (("", "signed out"), ("forged", "a forged cookie"), (DOT, "an address on no board")):
        person(c, "" if who == "forged" else who)
        if who == "forged":
            c.cookies.set(_signin._UI_COOKIE, "not.signed")
        r = c.get(first)
        check(r.status_code == 401 and r.headers.get("cache-control") == "no-store", f"{label}: the file is refused, and the refusal is not kept")
    person(c, CEM)
    r = page(c, "/")
    check(bool(links(r.text)) and all(c.get(u).status_code == 200 for u in links(r.text)), "a person of another board reads the files the `/` shell links")
    person(c, ADA)
    r = c.get("/static/000000000000.js")
    check(r.status_code == 404 and r.headers.get("cache-control") == "no-store", "a name no file has is a 404 that is not kept")
    name, _, value = _render_cookie.issue()[2].read_text().strip().partition("=")
    c.cookies.clear(); c.cookies.set(name, value)
    r = page(c, "/bd/")
    check(bool(links(r.text)) and all(c.get(u).status_code == 200 for u in links(r.text)), "a render cookie reads the files of the page it reads")

    def fetch(url, cookie=""):
        got = c.get(url, headers={"Accept": "text/html"}, follow_redirects=False)
        return got.status_code, got.text

    live_guard.fetch = fetch
    pages, notes = live_guard.read_pages(f"{BOARD}/bd", f"{name}={value}")
    theme = set(live_guard.declarations(pathlib.Path(STACK, "stackshot/core/theme.css").read_text()))
    check(sorted(pages) == ["/", "/closed"] and not notes and all(live_guard.copy_table(p) and live_guard.theme_styles([p], theme) for p in pages.values()),
          f"the live guard reads the copy table and the theme through the linked files ({notes})")
    person(c, ADA)

    try:
        from stackshot.web import page_assets
    except ImportError:
        check(False, "web/page_assets.py is there")
    else:
        files = set(page_assets._files)
        turned, real = [], page_assets.externalize

        def watched(request, resp):
            before = bytes(getattr(resp, "body", b""))
            out = real(request, resp)
            turned.append((before, bytes(getattr(out, "body", b""))))
            return out

        page_assets.externalize = watched
        try:
            for path in PAGES:
                turned.clear()
                page(c, path)
                before, after = (b.decode() for b in turned[-1])

                def inlined(m):
                    url = m.group(1) or m.group(2)
                    text = seen[url].decode()
                    return ('<script id="ssi">' if 'id="ssi"' in m.group(0) else "<script>") + text + "</script>" if m.group(1) else f"<style>{text}</style>"

                back = LINK.sub(inlined, after)
                # a style block split in two (the site's sheet, then the page's own rules) reads as one sheet, then the other: the same cascade
                norm = lambda s: s.replace("</style><style>", "")
                check(before != after and norm(back) == norm(before), f"{path}: with the files put back, the page is the page as drawn")
            check(set(page_assets._files) == files, "no request adds a file")
        finally:
            page_assets.externalize = real

        class Own:
            status_code, body = 200, b"<style>" + max(page_assets._sheets, key=len).encode() + b"</style>"
            headers = {"content-type": "text/html; charset=utf-8", "content-security-policy": "default-src 'none'"}

        class Ask:
            headers, scope = {}, {}
            url = type("U", (), {"path": "/"})
            cookies = {_signin._UI_COOKIE: _signin._ui_sign(json.dumps({"email": ADA, "exp": time.time() + 3600}))}

        kept = Own.body
        check(page_assets.externalize(Ask(), Own()).body == kept, "a page with its own content policy is left as it is")

    r = page(c, "/bd/", **{"x-sala-shell": "1"})
    check(not links(r.text), "a fragment for a shell keeps its blocks in it")

    _uiprefs.set_lang(ADA, "ko")
    for path in ("/", "/bd/", "/bd/projects", "/bd/search?q=zebra"):
        r = page(c, path)
        words = re.search(r'<script id="ssi" src="([^"]+)"></script>', r.text)
        big = [len(text) for _, text in BLOCK.findall(r.text) if len(text) >= 2000]
        check(bool(words) and c.get(words.group(1)).text.startswith("window.SSI=") and not big, f"{path}: a Korean page's table of words is a file too, and no large block stays in the page ({big})")

print("\n%d failed" % len(FAIL))
sys.exit(1 if FAIL else 0)
