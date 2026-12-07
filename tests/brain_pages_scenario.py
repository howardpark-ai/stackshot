"""Scenario test for the brain's page path as far as the board can prove it without gbrain: a stand-in brain (a dict, standing for the database) takes a write
from a named person, the write is a file under pages/ of the store clone, and publish_pages() commits it. Fixture data only: a bare repository as the mirror, a
clone as the store, scratch folders from tests/_scratch.py; no network, nothing of the host's touched.

Covers: a stand-in write committed as one commit naming the file, the person as git author, the board's bot as committer, and pushed to the mirror; a second
person's write to another page and an edit of the first under their own names; [publish] pages off (the example config's default) commits and pushes nothing and
leaves the file as written; a lost "database" (the dict emptied, the store clone deleted) rebuilt from a fresh clone of the mirror: every page's text equal to
what was written, and git history still naming who wrote each version. What it does not cover: gbrain's own import of those files, and gbrain's page versions,
link graph and facts kept only in its database (part 6 of the home brain design says they are lost in a rebuild).

The board's route for a brain write (web/page_notes.py `note_page_write`, and `POST /frontdoor/page-written` behind the front door's signed identity): a put, an edit, a delete and a two-path rename are one
commit each with the signed-in person as author; pages off writes nothing and no note; a failed commit (a locked index) is an error that leaves a note, which `retry()` commits as the same person; a page with
no file yet is read with get_page; a slug that climbs out of pages/ is refused.

`stackshot page-commit` (web/page_commit.py), the same commit asked for on the board's host for a page a script wrote straight into the brain's tree: a put, an edit of two pages, a delete, a rename,
already committed (exit 0), pages off (exit 0), an unknown author or a bad slug (exit 2), a failed commit (exit 1, retry note kept), only the named files staged.

    tests/run-suite brain_pages        -> exit 0 / 1"""
import contextlib, json, os, pathlib, re, subprocess, sys, logging
SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _scratch, _instance
tmp = _scratch.mkdtemp(prefix="brainpages-"); T = pathlib.Path(tmp)
toml = _instance.set_emails(_instance.set_person(_instance.apply(_instance.base_toml()), "Ada Example"), ["ada@example.org"])
toml = toml.replace('session_links = "~/.local/state/salamander/fleet"', 'session_links = ""', 1)
for key, val in (("repo", f"{tmp}/store"), ("store", f"{tmp}/store/board-data"), ("markdown", f"{tmp}/store/board.md"), ("brain", f"{tmp}/store/pages"), ("fleet_names", f"{tmp}/names.tsv"),
                 ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"), ("project_touch", f"{tmp}/touch"), ("rules", f"{tmp}/RULES.md"), ("timezone", "Asia/Dubai")):
    toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
SECRET = "fixture-identity-secret-" + "x" * 16; (T / "idsecret").write_text(SECRET + "\n", encoding="utf-8"); os.chmod(T / "idsecret", 0o600)
toml += f'\n[behind_frontdoor]\nidentity_secret_file = "{tmp}/idsecret"\n'
(T / "stackshot.toml").write_text(toml, encoding="utf-8")
os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off")
for k in ("STACKSHOT_FLEET_DIR", "STACKSHOT_URL", "BOARD_MCP_AUTH"): os.environ.pop(k, None)
for d in ("state", "secrets"): (T / d).mkdir(parents=True)
(T / "gitconfig").write_text("[user]\n\tuseConfigOnly = true\n", encoding="utf-8")
for k in [k for k in os.environ if k.startswith(("GIT_AUTHOR_", "GIT_COMMITTER_"))]: os.environ.pop(k)
os.environ.update(GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=str(T / "gitconfig"), GIT_COMMITTER_NAME="Board Bot", GIT_COMMITTER_EMAIL="bot@example.org")
sys.path.insert(0, STACK); logging.disable(logging.WARNING)
fails = []; ran = []
def check(name, cond, got=None):
    ran.append(name)
    if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:600]}" if got is not None else ""))

def git(cwd, *a) -> str:
    r = subprocess.run(["git", "-C", str(cwd), *a], capture_output=True, text=True)
    assert r.returncode == 0, (a, r.stderr)
    return r.stdout.strip()

from stackshot.web import publish as P
P._SERVING = True

origin = T / "origin.git"; git(T, "init", "-q", "--bare", "-b", "main", str(origin))
store = T / "store"; git(T, "clone", "-q", str(origin), str(store))
(store / "board.md").write_text("board\n"); git(store, "add", "-A")
git(store, "-c", "user.name=Seed", "-c", "user.email=seed@example.org", "commit", "-q", "-m", "first"); git(store, "branch", "-M", "main"); git(store, "push", "-q", "-u", "origin", "main")
assert P.REPO == store, (P.REPO, store)

@contextlib.contextmanager
def pages(on):
    real = P._pages_on; P._pages_on = lambda: on
    try: yield
    finally: P._pages_on = real

DATABASE: dict[str, str] = {}      # the stand-in brain: slug -> text, what gbrain's database holds
def brain_put(slug, text, person, mail):
    """What a brain write does on the board's side: the page file is written under pages/, the stand-in database takes it, then the publisher is asked for exactly that file."""
    with P.pages_lock():
        f = store / "pages" / f"{slug}.md"; f.parent.mkdir(parents=True, exist_ok=True); f.write_text(text, encoding="utf-8")
        DATABASE[slug] = text
        try: return P.publish_pages([f"{slug}.md"], person, mail)
        except P.CommitFailed as e: return str(e)

def last(repo, rev="HEAD"): return git(repo, "log", "-1", "--format=%an <%ae>|%cn <%ce>|%s", rev).split("|", 2)
def count(repo): return int(git(repo, "rev-list", "--count", "HEAD"))

# pages off, the default: nothing committed, nothing pushed, the file as written
base = git(store, "rev-parse", "HEAD")
with pages(False): got = brain_put("off-page", "# written while off\n", "Ada Example", "ada@example.org")
check("off: publish_pages() raises and says the switch is off", isinstance(got, str) and "off" in got, got)
check("off: no commit, nothing pushed, the file left as written, nothing staged",
      git(store, "rev-parse", "HEAD") == base and git(origin, "rev-parse", "main") == base and (store / "pages/off-page.md").read_text() == "# written while off\n"
      and git(store, "diff", "--cached", "--name-only") == "", (git(store, "status", "--porcelain")))
(store / "pages/off-page.md").unlink()
DATABASE.clear()

# pages on: one commit per write, the person as author, the bot as committer, the named file only, pushed
with pages(True):
    a1 = brain_put("projects/alpha", "# Alpha\nfirst\n", "Ada Example", "ada@example.org")
    b1 = brain_put("people/bo", "# Bo\n", "Bo Sample", "bo@example.org")
    a2 = brain_put("projects/alpha", "# Alpha\nfirst\nsecond\n", "Bo Sample", "bo@example.org")
    same = brain_put("projects/alpha", "# Alpha\nfirst\nsecond\n", "Bo Sample", "bo@example.org")
check("on: three writes each return True, a repeat of the same text returns False", (a1, b1, a2, same) == (True, True, True, False), (a1, b1, a2, same))
check("on: 3 commits on top of the first, and the mirror has them", count(store) == 4 and git(origin, "rev-parse", "main") == git(store, "rev-parse", "HEAD"), count(store))
check("on: the first write is one commit naming pages/projects/alpha.md only, author the person, committer the bot",
      git(store, "show", "--name-only", "--format=", "HEAD~2").splitlines() == ["pages/projects/alpha.md"]
      and last(store, "HEAD~2")[:2] == ["Ada Example <ada@example.org>", "Board Bot <bot@example.org>"], last(store, "HEAD~2"))
check("on: the second person's pages carry their own name", last(store, "HEAD~1")[0] == "Bo Sample <bo@example.org>" and last(store)[0] == "Bo Sample <bo@example.org>", (last(store, "HEAD~1"), last(store)))
check("on: nothing is left staged or modified", git(store, "status", "--porcelain") == "", git(store, "status", "--porcelain"))

# a lost database and a lost clone: rebuilt from a fresh clone of the mirror
want = dict(DATABASE); DATABASE.clear()
lost = T / "store-lost"; store.rename(lost)
fresh = T / "fresh"; git(T, "clone", "-q", str(origin), str(fresh))
rebuilt = {str(p.relative_to(fresh / "pages"))[:-3]: p.read_text(encoding="utf-8") for p in sorted((fresh / "pages").rglob("*.md"))}
check("rebuild: the pages of a fresh clone are the stand-in database's rows, text for text", rebuilt == want and len(want) == 2, (sorted(rebuilt), sorted(want)))
hist = git(fresh, "log", "--format=%an|%s", "--", "pages/projects/alpha.md").splitlines()
check("rebuild: git history still names who wrote each version of a page", hist == ["Bo Sample|board: page projects/alpha.md", "Ada Example|board: page projects/alpha.md"], hist)

# the board's route for a brain write made through the front door (web/page_notes.py): gbrain's write-through is stood in for by writing the file under pages/ of the store clone
# ([paths] brain is that folder here), then the door's call `note_page_write` names the page and the person; one call, one commit
lost.rename(store)         # the first clone is the board's store again (the rebuilt one was only read)
from stackshot.web import page_notes as N
def wt(slug, text=None):
    f = store / "pages" / f"{slug}.md"
    if text is None: f.unlink()
    else: f.parent.mkdir(parents=True, exist_ok=True); f.write_text(text, encoding="utf-8")
def files(rev): return git(store, "show", "--name-status", "--format=", rev).splitlines()
def notes(): return sorted(N._dir().glob("*.json")) if N._dir().is_dir() else []
n0 = count(store)
with pages(False): off = N.note_page_write("notes/off", "Ada Example")
check("note: pages off commits nothing and leaves no note", off.get("committed") is False and count(store) == n0 and not notes(), off)
with pages(True):
    wt("notes/one", "# One\n"); r_put = N.note_page_write("notes/one", "Ada Example")
    check("note put: one commit adding the file, the person as author (the member's address), the bot as committer, no note left",
          r_put == {"committed": True} and count(store) == n0 + 1 and files("HEAD") == ["A\tpages/notes/one.md"]
          and last(store)[:2] == ["Ada Example <ada@example.org>", "Board Bot <bot@example.org>"] and not notes(), (r_put, last(store), files("HEAD")))
    wt("notes/one", "# One\nedited\n"); r_edit = N.note_page_write("notes/one", "Bo Sample")
    check("note edit: one commit modifying the file, authored by a name no member has",
          r_edit == {"committed": True} and count(store) == n0 + 2 and files("HEAD") == ["M\tpages/notes/one.md"] and last(store)[0].startswith("Bo Sample <"), (r_edit, last(store)))
    wt("notes/one", None); r_del = N.note_page_write("notes/one", "Ada Example", deleted=True)
    check("note delete: one commit removing the file", r_del == {"committed": True} and count(store) == n0 + 3 and files("HEAD") == ["D\tpages/notes/one.md"] and last(store)[0].startswith("Ada Example"), (r_del, files("HEAD")))
    wt("notes/old", "# Old\n"); N.note_page_write("notes/old", "Ada Example"); n1 = count(store)
    wt("notes/old", None); wt("notes/new", "# Old\n"); r_mv = N.note_page_write("notes/new", "Bo Sample", rename_from="notes/old")
    check("note rename: both paths in one commit, the old file gone and the new one there", r_mv == {"committed": True} and count(store) == n1 + 1
          and git(store, "show", "--no-renames", "--name-only", "--format=", "HEAD").splitlines() == ["pages/notes/new.md", "pages/notes/old.md"] and not notes(), (r_mv, files("HEAD")))
    check("note: a write already committed returns False", N.note_page_write("notes/new", "Bo Sample") == {"committed": False})

    # a failed commit (the clone's index is locked) comes back as an error and leaves its note; the publisher's next pass commits it once the lock is gone
    n2 = count(store); wt("notes/late", "# Late\n"); lock = store / ".git" / "index.lock"; lock.write_text("")
    r_bad = N.note_page_write("notes/late", "Ada Example")
    kept = [json.loads(p.read_text()) for p in notes()]
    check("note failure: an error is returned, nothing committed, one note names the page, the person and why",
          "error" in r_bad and count(store) == n2 and len(kept) == 1 and kept[0]["slug"] == "notes/late" and kept[0]["person"] == "Ada Example" and kept[0]["error"], (r_bad, kept))
    check("note failure: a retry while the lock is still there commits nothing and keeps the note", N.retry() == 0 and len(notes()) == 1 and count(store) == n2)
    lock.unlink(); got = N.retry()
    check("note failure: the next pass commits the page as the same person and removes the note",
          got == 1 and count(store) == n2 + 1 and files("HEAD") == ["A\tpages/notes/late.md"] and last(store)[0].startswith("Ada Example") and not notes(), (got, last(store)))

    # the file is not in the tree yet: get_page's text is written and committed; with no page either the note waits
    from stackshot.projects import rename_page as RP
    real_get = RP.get
    try:
        RP.get = lambda slug: ("# Fetched\n", "r1"); r_get = N.note_page_write("notes/fetched", "Ada Example")
        check("note fallback: a page with no file yet is read with get_page and committed", r_get == {"committed": True} and (store / "pages/notes/fetched.md").read_text() == "# Fetched\n", r_get)
        RP.get = lambda slug: (None, None); r_none = N.note_page_write("notes/ghost", "Ada Example")
        check("note fallback: no file and no page is an error with a note left", "error" in r_none and len(notes()) == 1, (r_none, notes()))
        for p in notes(): p.unlink()
    finally: RP.get = real_get
    r_bad_slug = N.note_page_write("../escape", "Ada Example")
    check("note: a slug that climbs out of pages/ is refused, no note", "error" in r_bad_slug and not notes(), r_bad_slug)

# the host command `stackshot page-commit` (web/page_commit.py): the same commit for a page a script wrote straight into the brain's tree, no front door call
import io
from stackshot.web import page_commit as C
from stackshot import cli as _cli
def cmd(*argv):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        try: code = C.main(list(argv))
        except SystemExit as e: code = e.code
    return code, out.getvalue(), err.getvalue()
check("cmd: registered as the program `page-commit`", _cli.PROGRAMS.get("page-commit", ("",))[0] == "stackshot.web.page_commit")
with pages(True):
    c0 = count(store); wt("scripts/one", "# One\ntimeline\n")
    (store / ".gbrain-owner.json").write_text("{}", encoding="utf-8"); (store / "pages" / "stray.md").write_text("not asked for\n", encoding="utf-8")
    code, out, err = cmd("--author", "Ada Example", "scripts/one")
    check("cmd put: exit 0 says committed, one commit adding only the named file, the member as author, the stray files untouched",
          code == 0 and out == "scripts/one: committed\n" and count(store) == c0 + 1 and files("HEAD") == ["A\tpages/scripts/one.md"]
          and last(store)[:2] == ["Ada Example <ada@example.org>", "Board Bot <bot@example.org>"] and not notes()
          and git(store, "status", "--porcelain", "--", "pages/stray.md", ".gbrain-owner.json").count("??") == 2, (code, out, err, files("HEAD")))
    (store / ".gbrain-owner.json").unlink(); (store / "pages" / "stray.md").unlink()
    wt("scripts/one", "# One\ntimeline\nNext: more\n"); wt("scripts/two", "# Two\n")
    code, out, err = cmd("--author", "ada example", "scripts/one", "scripts/two")
    check("cmd edit: two slugs are one commit each and one line each, an other letter case names the member",
          code == 0 and out == "scripts/one: committed\nscripts/two: committed\n" and count(store) == c0 + 3 and files("HEAD~1") == ["M\tpages/scripts/one.md"] and files("HEAD") == ["A\tpages/scripts/two.md"]
          and last(store)[0] == "Ada Example <ada@example.org>" and last(store, "HEAD~1")[0] == "Ada Example <ada@example.org>", (code, out, err, files("HEAD")))
    code, out, err = cmd("--author", "Ada Example", "scripts/one", "scripts/two")
    check("cmd already committed: exit 0, a line `unchanged` per slug, no new commit", code == 0 and out == "scripts/one: unchanged\nscripts/two: unchanged\n" and count(store) == c0 + 3, (code, out, err))
    c0 += 1
    wt("scripts/two", None)
    code, out, err = cmd("--author", "Ada Example", "--deleted", "scripts/two")
    check("cmd delete: --deleted commits the removal of the file", code == 0 and out == "scripts/two: committed\n" and count(store) == c0 + 3 and files("HEAD") == ["D\tpages/scripts/two.md"], (code, out, err, files("HEAD")))
    wt("scripts/old", "# Old\n"); cmd("--author", "Ada Example", "scripts/old"); c1 = count(store)
    wt("scripts/old", None); wt("scripts/new", "# Old\n")
    code, out, err = cmd("--author", "Ada Example", "--rename-from", "scripts/old", "scripts/new")
    check("cmd rename: --rename-from removes the old file in the same commit", code == 0 and count(store) == c1 + 1
          and git(store, "show", "--no-renames", "--name-only", "--format=", "HEAD").splitlines() == ["pages/scripts/new.md", "pages/scripts/old.md"], (code, out, err))
    c2 = count(store); code, out, err = cmd("--author", "Ada Example", "--deleted", "scripts/one", "scripts/two")
    check("cmd --deleted with two slugs: exit 2, nothing committed", code == 2 and "one slug" in err and count(store) == c2, (code, out, err))
    code, out, err = cmd("--author", "Ada Example", "--rename-from", "scripts/old", "scripts/one", "scripts/two")
    check("cmd --rename-from with two slugs: exit 2, nothing committed", code == 2 and "one slug" in err and count(store) == c2, (code, out, err))
    code, out, err = cmd("--author", "Nobody Known", "scripts/one")
    check("cmd unknown author: exit 2, a message, nothing committed", code == 2 and "Nobody Known" in err and count(store) == c2 and not notes(), (code, out, err))
    code, _, err = cmd("--author", "Ada Example", "../escape")
    check("cmd bad slug: exit 2, nothing committed, no note", code == 2 and err and count(store) == c2 and not notes(), (code, err))
    code, _, err = cmd("--author", "Ada Example")
    check("cmd no slug: exit 2", code == 2, (code, err))
    wt("scripts/late", "# Late\n"); lock = store / ".git" / "index.lock"; lock.write_text("")
    code, out, err = cmd("--author", "Ada Example", "scripts/late"); kept = [json.loads(p.read_text()) for p in notes()]
    check("cmd failed commit: exit 1, a `failed` line with the error text, nothing committed, the retry note kept", code == 1 and out.startswith("scripts/late: failed: ") and len(out.splitlines()) == 1 and count(store) == c2
          and len(kept) == 1 and kept[0]["slug"] == "scripts/late" and kept[0]["person"] == "Ada Example" and kept[0]["error"], (code, out, err, kept))
    lock.unlink(); got = N.retry()
    check("cmd failed commit: the publisher's next pass commits it and removes the note", got == 1 and count(store) == c2 + 1 and last(store)[0].startswith("Ada Example") and not notes(), (got, last(store)))
    # two slugs, the second has no file and no page: the first is committed, the second fails with its own line and note, exit 1
    from stackshot.projects import rename_page as RP
    real_get = RP.get; RP.get = lambda slug: (None, None)
    try:
        wt("scripts/mixed", "# Mixed\n"); code, out, err = cmd("--author", "Ada Example", "scripts/mixed", "scripts/ghost")
    finally: RP.get = real_get
    check("cmd mixed: the good slug is committed, the other fails, one line each, exit 1, one note", code == 1 and out.splitlines()[0] == "scripts/mixed: committed" and out.splitlines()[1].startswith("scripts/ghost: failed: ")
          and count(store) == c2 + 2 and len(notes()) == 1, (code, out, err, notes()))
    for p in notes(): p.unlink()
with pages(False):
    c3 = count(store); wt("scripts/off", "# Off\n"); code, out, err = cmd("--author", "Ada Example", "scripts/off")
    check("cmd pages off: exit 0 with a line saying so, nothing committed, no note", code == 0 and out.startswith("scripts/off: skipped") and "off" in out and count(store) == c3 and not notes(), (code, out, err))
wt("scripts/off", None)
r = subprocess.run([sys.executable, "-m", "stackshot.web.page_commit", "--author", "Nobody Known", "scripts/x"], cwd=STACK, capture_output=True, text=True)
check("cmd entry point: `python -m stackshot.web.page_commit` exits 2 for an unknown author", r.returncode == 2 and "Nobody Known" in r.stderr, (r.returncode, r.stderr[-300:]))
r = subprocess.run([sys.executable, "-m", "stackshot.web.page_commit", "--author", "Ada Example", "scripts/x"], cwd=STACK, capture_output=True, text=True)
check("cmd entry point: pages off in the example config, exit 0 with the line", r.returncode == 0 and r.stdout.startswith("scripts/x: skipped") and "off" in r.stdout, (r.returncode, r.stdout, r.stderr[-300:]))

# the HTTP route: only the front door's signed identity is let in; the identity is the author
from starlette.applications import Starlette
from starlette.routing import Route
from starlette.testclient import TestClient
from stackshot.core import frontdoor_identity as FI
with TestClient(Starlette(routes=[Route(N.PATH, N.make(), methods=["POST"])])) as c, pages(True):
    wt("notes/http", "# Http\n"); n3 = count(store)
    r0 = c.post(N.PATH, json={"slug": "notes/http"})
    r1 = c.post(N.PATH, json={"slug": "notes/http"}, headers={FI.HEADER: FI.sign(b"another secret entirely", "Ada Example")})
    check("route: a call with no identity, or one signed with another secret, is 403 and commits nothing", (r0.status_code, r1.status_code, count(store)) == (403, 403, n3), (r0.status_code, r1.status_code))
    hdr = {FI.HEADER: FI.sign(SECRET.encode(), "Ada Example")}
    check("route: a body that is not JSON of the shape is 400", c.post(N.PATH, content=b"nope", headers=hdr).status_code == 400 and c.post(N.PATH, json={"slug": 5}, headers=hdr).status_code == 400)
    r2 = c.post(N.PATH, json={"slug": "notes/http"}, headers=hdr)
    check("route: a signed call commits the page as the signed identity", r2.status_code == 200 and r2.json() == {"committed": True} and count(store) == n3 + 1 and last(store)[0] == "Ada Example <ada@example.org>", (r2.status_code, r2.text))
    lock = store / ".git" / "index.lock"; lock.write_text(""); wt("notes/http2", "# Two\n")
    r3 = c.post(N.PATH, json={"slug": "notes/http2"}, headers=hdr); lock.unlink()
    check("route: a failed commit is 503 with the error, and the note is left", r3.status_code == 503 and "error" in r3.json() and len(notes()) == 1, (r3.status_code, r3.text))
    for p in notes(): p.unlink()

print(("ok" if not fails else "FAILED") + f": brain_pages scenario, {len(ran)} checks" + (f", {len(fails)} failed" if fails else ""))
sys.exit(1 if fails else 0)
