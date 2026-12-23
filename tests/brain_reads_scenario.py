"""The brain's pages and spend: the page path the board can prove, the per-board spend cap and the shared mark.

Each part below was a suite of its own; tests/_parts.py runs each in a child process of its own (a fresh interpreter, scratch folder and config), so no part sees another's state.

    tests/run-suite brain_reads  -> exit 0 / 1"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _parts


def part_brain_pages():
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

    tests/run-suite brain_reads        -> exit 0 / 1"""
    import contextlib, json, os, pathlib, re, subprocess, sys, logging
    SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
    import _scratch, _instance, _stored_roles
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


def part_brain_spend():
    """Scenario test for the per-board brain spend cap (stackshot/core/brain_spend.py; docs/configuration-integrations.md, *Brain spend cap*). Offline: a fake spend log in a scratch folder,
a clock passed in, a fake gbrain runner. Nothing real is spent or paused.

Covers: 9.99 total runs and 10.00 stops; the day rolls over at midnight KST (23:59:59 and 00:00:00) and resumes; Claude and Voyage are counted apart and added for the cap; a missing log
stops rather than runs (and an unreadable or half-written one); an unreadable cap value is off, and off refuses the model steps; the enforcer pauses once, resumes only its own pause,
and lifts nothing it did not set; `record` appends and the `status` command's exit code; the feeder (a run's cost lands once, a failed run records nothing, over the cap stops the autopilot, the next KST day starts at zero); the unit text board-create renders for the watcher.

    tests/run-suite brain_reads          -> exit 0 / 1"""
    import contextlib, datetime as dt, io, json, os, pathlib, sys, traceback

    SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
    sys.path.insert(0, SCR); sys.path.insert(0, STACK)
    import _scratch
    from decimal import Decimal as D
    from stackshot.core import brain_spend as bs, board_create as bc

    T = pathlib.Path(_scratch.mkdtemp(prefix="brainspend-"))
    fails, ran = [], []
    KST = dt.timezone(dt.timedelta(hours=9))


    def check(name, cond, got=None):
        ran.append(name)
        if not cond:
            fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:400]}" if got is not None else ""), flush=True)


    def at(y, mo, d, h=12, mi=0, s=0):
        return dt.datetime(y, mo, d, h, mi, s, tzinfo=KST).timestamp()


    NOON = at(2026, 11, 29)
    LOG = T / "brain-spend.log"


    def write(*events, raw=""):
        LOG.write_text("".join(json.dumps({"t": t, "kind": k, "usd": str(u)}) + "\n" for t, k, u in events) + raw, encoding="utf-8")


    def run_at(now, cap=D(10)):
        return bs.status(LOG, cap, now)


    def part_cap():
        write((NOON, "claude", "9.99"))
        s = run_at(NOON)
        check("9.99 runs", s.run and s.total == D("9.99"), s)
        write((NOON, "claude", "9.99"), (NOON, "voyage", "0.01"))
        s = run_at(NOON)
        check("10.00 stops, with the cap line", not s.run and "cap of $10.00" in s.why and "stopped" in s.line, s.line)
        write((NOON, "claude", "10.50"))
        check("over the cap stops", not run_at(NOON).run)
        write()
        s = run_at(NOON)
        check("an empty log runs at zero", s.run and s.total == 0 and s.line.startswith("claude $0.00, voyage $0.00 of $10.00 today"), s.line)


    def part_kinds():
        write((NOON, "claude", "6.10"), (NOON, "voyage", "3.90"))
        s = run_at(NOON)
        check("claude and voyage are counted apart", s.claude == D("6.10") and s.voyage == D("3.90"), s)
        check("and their sum is what reaches the cap: 6.10 + 3.90 = 10.00 stops", not s.run, s.line)
        write((NOON, "claude", "6.10"), (NOON, "voyage", "3.89"))
        check("6.10 + 3.89 runs", run_at(NOON).run)
        check("the line names both", "claude $6.10, voyage $3.89 of $10.00 today" in run_at(NOON).line, run_at(NOON).line)
        write((NOON, "claude", "0.1"), (NOON, "claude", "0.2"), (NOON, "voyage", "9.69"))
        check("decimals add exactly (0.1 + 0.2 + 9.69 < 10 is false: it is 9.99)", run_at(NOON).total == D("9.99") and run_at(NOON).run)


    def part_rollover():
        before, after = at(2026, 11, 29, 23, 59, 59), at(2026, 11, 30, 0, 0, 0)
        write((at(2026, 11, 29, 20), "claude", "10"))
        check("stopped at 23:59:59 KST", not run_at(before).run)
        s = run_at(after)
        check("resumed at 00:00:00 KST with zero spent", s.run and s.total == 0 and s.day == "2026-11-30", s.line)
        write((at(2026, 11, 29, 20), "claude", "10"), (at(2026, 11, 30, 0, 0, 1), "voyage", "4"))
        s = run_at(after + 5)
        check("the new day counts only its own events", s.total == D("4") and s.run, s.line)
        # 2026-11-29 15:00 UTC is 2026-11-30 00:00 KST: the day is KST, not UTC
        utc_edge = dt.datetime(2026, 11, 29, 15, 0, 0, tzinfo=dt.timezone.utc).timestamp()
        check("the day is a KST day, not a UTC one", bs.day_of(utc_edge) == "2026-11-30" and bs.day_of(utc_edge - 1) == "2026-11-29")


    def part_fail_closed():
        LOG.unlink(missing_ok=True)
        s = run_at(NOON)
        check("a missing log stops rather than runs", not s.run and "missing" in s.why, s.line)
        write((NOON, "claude", "1"), raw="not json\n")
        check("a line that cannot be read stops", not run_at(NOON).run)
        write(raw=json.dumps({"t": NOON, "kind": "gemini", "usd": "1"}) + "\n")
        check("an unknown kind stops", not run_at(NOON).run)
        write(raw=json.dumps({"t": NOON, "kind": "claude", "usd": "-1"}) + "\n")
        check("a negative amount stops", not run_at(NOON).run)
        write()
        for bad in (None, "10", True, False, 0, -5, float("nan"), float("inf"), [10], {"a": 1}):
            check(f"cap value {bad!r} reads as off", bs.cap_of(bad) is None)
        for good, want in ((10, D(10)), (0.05, D("0.05")), (12.5, D("12.5"))):
            check(f"cap value {good!r} is read", bs.cap_of(good) == want)
        s = run_at(NOON, None)
        check("off refuses the model steps even with nothing spent", not s.run and "off means refused" in s.why and "no cap" in s.line, s.line)
        cfg = T / "stackshot.toml"
        cfg.write_text("[brain_db]\nspend_cap_usd_per_day = 10\n"); check("config: 10 is the cap", bs.read_cap(cfg) == D(10))
        cfg.write_text('[brain_db]\nspend_cap_usd_per_day = "ten"\n'); check("config: a string is off", bs.read_cap(cfg) is None)
        cfg.write_text("[brain_db]\n# spend_cap_usd_per_day =\n"); check("config: an unset key is off", bs.read_cap(cfg) is None)
        cfg.write_text("[brain_db\n"); check("config: a file that does not parse is off", bs.read_cap(cfg) is None)
        check("config: a missing file is off", bs.read_cap(T / "none.toml") is None)


    def part_record_and_cli():
        LOG.unlink(missing_ok=True)
        bs.record(LOG, "claude", "0.25", now=NOON); bs.record(LOG, "voyage", 0.5, now=NOON)
        check("record appends one line per event", len(LOG.read_text().splitlines()) == 2 and oct(LOG.stat().st_mode & 0o777) == "0o600")
        check("record then status add up", run_at(NOON).total == D("0.75"), run_at(NOON).line)
        for args in (("gemini", "1"), ("claude", "-1"), ("claude", "nan")):
            try:
                bs.record(LOG, *args); ok = False
            except ValueError:
                ok = True
            check(f"record refuses {args}", ok)
        cfg = T / "c.toml"
        cfg.write_text("[brain_db]\nspend_cap_usd_per_day = 0.5\n")
        LOG.unlink()
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = bs.main(["status", "--log", str(LOG), "--config", str(cfg)])
        check("status exits 3 on a missing log", code == bs.STOP_EXIT, out.getvalue())
        with contextlib.redirect_stdout(out):
            check("the record command exits 0", bs.main(["record", "--log", str(LOG), "claude", "0.6"]) == 0)
            code = bs.main(["status", "--log", str(LOG), "--config", str(cfg)])
            gone = bs.main(["status", "--log", str(LOG), "--config", str(T / "none.toml")])
        check("status exits 3 at the cap, and 3 with a config that is not there", code == bs.STOP_EXIT and gone == bs.STOP_EXIT, out.getvalue())
        cfg.write_text("[brain_db]\nspend_cap_usd_per_day = 5\n")
        with contextlib.redirect_stdout(out):
            under = bs.main(["status", "--log", str(LOG), "--config", str(cfg)])
        check("status exits 0 under the cap", under == 0)


    def part_enforce():
        calls, said = [], []
        held = [False]      # whether the fake autopilot already holds a pause the cap did not set
        real = bs.enforce
        bs.enforce = lambda *a, **k: real(*a, probe=lambda g, e: held[0], **k)
        try:
            _enforce_checks(calls, said, held)
        finally:
            bs.enforce = real


    def _enforce_checks(calls, said, held):
        def runner(argv, env):
            calls.append((argv[1:], env.get("GBRAIN_HOME")))
            return 0
        cfg = T / "e.toml"; cfg.write_text("[brain_db]\nspend_cap_usd_per_day = 10\n")
        state = LOG.with_name(bs.STATE_NAME); state.unlink(missing_ok=True)
        write((NOON, "claude", "9.99"))
        bs.enforce(LOG, cfg, "gbrain", "/h/gb", NOON, runner, said.append)
        check("under the cap nothing is paused", calls == [] and not state.exists())
        write((NOON, "claude", "10"))
        bs.enforce(LOG, cfg, "gbrain", "/h/gb", NOON, runner, said.append)
        check("at the cap the autopilot is paused once, in the board's own GBRAIN_HOME",
              len(calls) == 1 and calls[0][0][:2] == ["autopilot", "pause"] and calls[0][1] == "/h/gb" and state.exists(), calls)
        check("and the log line says so", len(said) == 1 and "stopped" in said[0], said)
        bs.enforce(LOG, cfg, "gbrain", "/h/gb", NOON + 60, runner, said.append)
        check("a second pass at the cap does nothing more", len(calls) == 1, calls)
        bs.enforce(LOG, cfg, "gbrain", "/h/gb", at(2026, 11, 30, 0, 0, 1), runner, said.append)
        check("after midnight KST the autopilot is resumed and the mark removed", calls[-1][0] == ["autopilot", "resume"] and not state.exists() and said[-1].startswith("resumed"), (calls, said))
        n = len(calls)
        bs.enforce(LOG, cfg, "gbrain", "/h/gb", at(2026, 11, 30, 0, 5), runner, said.append)
        check("a pause the owner set (no mark of ours) is never lifted", len(calls) == n)
        cfg.write_text("[brain_db]\n")
        bs.enforce(LOG, cfg, "gbrain", "/h/gb", at(2026, 11, 30, 1), runner, said.append)
        check("a board with no cap value is paused", calls[-1][0][:2] == ["autopilot", "pause"] and state.exists(), calls)
        state.unlink(missing_ok=True)
        failed = []
        bs.enforce(LOG, cfg, "gbrain", "/h/gb", at(2026, 11, 30, 1), lambda a, e: 1, failed.append)
        check("a failed pause leaves no mark, so the next pass tries again", not state.exists() and failed and "could not pause" in failed[0], failed)
        # a pause the owner put on by hand before the cap trips is not taken over, so the day's rollover does not lift it
        state.unlink(missing_ok=True); calls.clear(); said.clear(); held[0] = True
        write((NOON, "claude", "10"))
        bs.enforce(LOG, cfg, "gbrain", "/h/gb", NOON, runner, said.append)
        check("a hand pause is not paused again or marked", calls == [] and not state.exists() and said and "already paused" in said[0], (calls, said))
        bs.enforce(LOG, cfg, "gbrain", "/h/gb", at(2026, 11, 30, 0, 1), runner, said.append)
        check("and the rollover leaves it paused", calls == [] and not state.exists(), calls)


    def part_feed():
        """The ledger of the brain's model calls feeds the Voyage meter: once, only what succeeded, over the cap it stops the autopilot, and the next KST day starts at zero."""
        led, off = T / bs.AI_CALLS_NAME, T / bs.OFFSET_NAME
        for f in (LOG, led, off):
            f.unlink(missing_ok=True)

        def call(t, tokens, outcome="ok", kind="embedding", model="voyage:voyage-4"):
            iso = dt.datetime.fromtimestamp(t, dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z")
            return json.dumps({"ts": iso, "kind": kind, "outcome": outcome, "model": model, "input_tokens": tokens, "output_tokens": 0}) + "\n"

        def add(*lines):
            with open(led, "a", encoding="utf-8") as f:
                f.write("".join(lines))

        add(call(NOON, 1_000_000), call(NOON + 1, 500_000))
        got = bs.feed(LOG, led)
        check("a run's cost lands in the log: 1.5M tokens of voyage-4 at 0.06 a million is 0.09", got == D("0.09") and run_at(NOON).voyage == D("0.09"), (got, LOG.read_text()))
        check("as one voyage event", len(LOG.read_text().splitlines()) == 1 and json.loads(LOG.read_text())["kind"] == "voyage")
        check("a second pass over the same ledger records nothing more", bs.feed(LOG, led) == 0 and run_at(NOON).voyage == D("0.09"))
        add(call(NOON + 2, 2_000_000, outcome="error"), call(NOON + 3, "unknown"), call(NOON + 4, 3_000_000, kind="chat", model="anthropic:claude"))
        check("a failed call, one with no token count and a chat call record nothing", bs.feed(LOG, led) == 0 and run_at(NOON).voyage == D("0.09"), LOG.read_text())
        whole = call(NOON + 5, 1_000_000)
        add(whole[:-30])
        check("a half-written last line waits", bs.feed(LOG, led) == 0 and run_at(NOON).voyage == D("0.09"))
        add(whole[-30:])
        check("and is counted once it is whole", bs.feed(LOG, led) == D("0.06") and run_at(NOON).voyage == D("0.15"), run_at(NOON).line)
        add(call(NOON + 6, 1_000_000, model="voyage:voyage-9"))
        check("a model the table lacks is charged at the dearest listed rate", bs.feed(LOG, led) == D("0.12"))
        # over the cap: the autopilot is stopped by enforce
        cfg = T / "feed.toml"; cfg.write_text("[brain_db]\nspend_cap_usd_per_day = 10\n")
        state = LOG.with_name(bs.STATE_NAME); state.unlink(missing_ok=True)
        calls = []
        runner = lambda argv, env: (calls.append(argv[1:3]), 0)[1]
        add(call(NOON + 7, 200_000_000))
        check("a 200M token run is 12 dollars", bs.feed(LOG, led) == D("12"))
        st = bs.enforce(LOG, cfg, "gbrain", "/h/gb", NOON + 10, runner, lambda m: None, lambda g, e: False)
        check("a cost over the cap makes enforce stop the autopilot", not st.run and calls == [["autopilot", "pause"]] and state.exists(), (st.line, calls))
        # the next KST day starts at zero and resumes
        day2 = at(2026, 11, 30, 0, 0, 1)
        st = bs.enforce(LOG, cfg, "gbrain", "/h/gb", day2, runner, lambda m: None, lambda g, e: False)
        check("the next KST day starts at zero and the autopilot resumes", st.run and st.total == 0 and calls[-1] == ["autopilot", "resume"], (st.line, calls))
        add(call(day2 + 5, 1_000_000))
        bs.feed(LOG, led)
        check("and that day counts only its own run", run_at(day2 + 10).voyage == D("0.06"), run_at(day2 + 10).line)
        # one pass over a ledger that spans midnight records each day on its own day
        for f in (LOG, led, off):
            f.unlink(missing_ok=True)
        add(call(at(2026, 11, 29, 23, 59, 58), 1_000_000), call(at(2026, 11, 30, 0, 0, 2), 2_000_000))
        bs.feed(LOG, led)
        check("a pass across midnight KST puts each day's cost on its own day", run_at(at(2026, 11, 29, 23, 59, 59)).voyage == D("0.06") and run_at(at(2026, 11, 30, 1)).voyage == D("0.12"))
        led.write_text(call(at(2026, 11, 30, 2), 1_000_000))
        check("a ledger that was cut short is read from its start", bs.feed(LOG, led) == D("0.06"))
        for f in (LOG, led, off):
            f.unlink(missing_ok=True)
        far = json.dumps({"ts": "9999-12-31T23:59:59Z", "kind": "embedding", "outcome": "ok", "model": "voyage:voyage-4", "input_tokens": 5_000_000}) + "\n"
        add(call(NOON, 1_000_000), far, call(NOON + 1, 1_000_000))
        check("a line with a ts out of the clock's range is skipped and the rest are counted", bs.feed(LOG, led) == D("0.12"), LOG.read_text())
        # the loop: a feed that raises still lets enforce run, and the autopilot is paused at the cap
        cfg2 = T / "loop.toml"; cfg2.write_text("[brain_db]\nspend_cap_usd_per_day = 0.05\n")
        st2 = LOG.with_name(bs.STATE_NAME); st2.unlink(missing_ok=True)
        seen = []
        real_feed, real_enf = bs.feed, bs.enforce
        bs.feed = lambda *a, **k: (_ for _ in ()).throw(RuntimeError("boom"))
        bs.enforce = lambda *a, **k: seen.append("enforce")
        err = io.StringIO()
        try:
            with contextlib.redirect_stderr(err):
                bs.watch_pass(LOG, None, cfg2, "gbrain", "/h/gb")
        finally:
            bs.feed, bs.enforce = real_feed, real_enf
        check("a feed that raises still lets enforce run in the loop", seen == ["enforce"] and "feed failed" in err.getvalue(), (seen, err.getvalue()))
        led.unlink()
        check("a missing ledger records nothing", bs.feed(LOG, led) == 0)


    def part_unit():
        text = bc.spend_unit_text("lab", "/opt/gb/gbrain", pathlib.Path("/b/lab/stackshot.toml"), pathlib.Path("/b/lab/brain-spend.log"), pathlib.Path("/b/lab/gbrain"), pathlib.Path("/opt/stackshot"))
        check("the unit text runs the watcher on the board's own log, config and gbrain home",
              "ExecStart=/usr/bin/python3 -m stackshot.core.brain_spend watch --log /b/lab/brain-spend.log --config /b/lab/stackshot.toml --gbrain /opt/gb/gbrain --gbrain-home /b/lab/gbrain" in text
              and "WorkingDirectory=/opt/stackshot" in text and "Restart=on-failure" in text, text)
        bu = bc.brain_unit_text("lab", "/opt/gb/gbrain", pathlib.Path("/b/lab/secrets/brain.env"), pathlib.Path("/b/lab/gbrain"), 8052, pathlib.Path("/b/lab/brain-ai-calls.jsonl"))
        check("the brain's unit points the call ledger at the file the watcher reads", "Environment=GBRAIN_AI_CALL_LOG=/b/lab/brain-ai-calls.jsonl\n" in bu, bu)
        check("the unit names its board", "stackshot-spend-lab.service" in text and "Description=gbrain spend cap for the stackshot board lab" in text)


    try:
        for part in (part_cap, part_kinds, part_rollover, part_fail_closed, part_record_and_cli, part_enforce, part_feed, part_unit):
            try:
                part()
            except Exception:      # noqa: BLE001
                check(f"{part.__name__} ran to its end", False, traceback.format_exc()[-1500:])
    finally:
        pass

    print(f"{len(ran) - len(fails)}/{len(ran)} checks passed")
    sys.exit(1 if fails else 0)


def part_shared_brain():
    """Scenario test for the shared mark on a brain, the retired copy of the record onto pages, and the read-through (brains.shared_refusal, page_debt.BrainIO,
project_verbs.mirror / copy_off, projects.fields, `projects fields`, server._owed_mark): fixture data in a scratch folder, no live store, no network, never the
real gbrain CLI (a fake one answers a read from the brain's copy and logs every call that is not a read: a write for a shared page never reaches it).

Covers: a `[[brains]]` entry marked `shared = true` (and `[gbrain] shared = true` for the default brain) makes every page-store write for its slugs (put, create, a timeline
line) refuse with a line that names the mark, leaves the page file as it was, and never calls the gbrain CLI; an unmarked brain writes as before; a project verb on a
shared page writes the record and answers mirror state "retired" with the reason, no page is made for `make_page`, and the same verb on a page of the unmarked brain still
writes the lines; `[pages] copy_project_lines = false` retires the copy on every brain with one switch (the record is right, the page is not touched; a new project's page is still made on an unshared brain with
none of the copied lines, and nothing is made on a shared brain) and turning it back on
writes the lines from the record; a page of a shared brain owes no page update (`_owed_mark` charges nothing, `_owed_settle` drops a debt charged before the mark);
config.notes names a `shared` or `copy_project_lines` that is not a boolean; `projects.fields` reads the record first and the page's lines for a project the record does
not cover (with the source of each field), keeps answering after the page's lines stop being written, resolves a sub-page to its owner and a project with no page, and the
CLI `projects fields` prints it (exit 0 found, 1 unknown).

    tests/run-suite brain_reads        -> exit 0 / 1"""
    import copy, shutil, json, logging, os, pathlib, re, subprocess, sys
    SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
    import _scratch, _instance, _stored_roles
    tmp = _scratch.mkdtemp(prefix="sharedbrain-"); T = pathlib.Path(tmp)
    toml = _instance.apply(_instance.base_toml())
    toml = toml.replace('session_links = "~/.local/state/salamander/fleet"', 'session_links = ""', 1); assert 'session_links = ""' in toml
    for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"),
                     ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"), ("project_touch", f"{tmp}/touch"), ("rules", f"{tmp}/RULES.md"), ("timezone", "Asia/Dubai")):
        toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
    toml, n = re.subn(r'(?m)^prefixes = .*$', 'prefixes = ["[work] ", "[home] "]', toml); assert n == 1
    toml, n = re.subn(r'(?m)^bin = "[^"]*"', f'bin = "{tmp}/fake-gbrain"', toml); assert n == 1
    toml += f'''
[[brains]]
name = "shared-notes"
path = "{tmp}/shared"
home = "{tmp}/home-shared"
prefixes = ["projects/shr-"]
shared = true

[[brains]]
name = "own-notes"
path = "{tmp}/own"
home = "{tmp}/home-own"
slugs = ["projects/own-one"]
'''
    (T / "stackshot.toml").write_text(toml, encoding="utf-8")
    (T / "RULES.md").write_text("# rules\n\n" + "- a rule the connector serves, long enough to count as a rulebook.\n" * 20, encoding="utf-8")
    CALLS = T / "gbrain-calls.jsonl"
    (T / "fake-gbrain").write_text(f'''#!{sys.executable}
import json, pathlib, sys
a = sys.argv[1:]
if a[:2] == ["call", "get_page"]:     # a read answers from the brain's copy; only the calls that are not reads are logged
    slug = json.loads(a[2])["slug"]
    for root in ("shared", "own"):
        f = pathlib.Path({tmp!r}, root, slug + ".md")
        if f.exists():
            print(json.dumps({{"content": f.read_text(), "revision": "r1"}})); sys.exit(0)
    print(json.dumps({{"code": "page_not_found"}})); sys.exit(0)
open({str(CALLS)!r}, "a").write(json.dumps(a) + "\\n")
sys.exit(2)
'''); os.chmod(T / "fake-gbrain", 0o755)
    os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off", STACKSHOT_FLEET_DIR=f"{tmp}/fleet"); os.environ.pop("STACKSHOT_URL", None)
    os.environ.pop("CLAUDE_CODE_SESSION_ID", None); os.environ.pop("GBRAIN_HOME", None)
    for d in ("store/a", "fleet/a", "state", "brain/projects", "shared/projects", "own/projects", "secrets", "touch", "home-shared", "home-own"): (T / d).mkdir(parents=True)
    (T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "testbox", "claude": "1.0.0"}))
    (T / "fleet/a/sessions.json").write_text("{}")
    (T / "store/next-id").write_text("10"); (T / "store/anchors.json").write_text("{}")
    def page(root, rel, front, body="# x\n"):
        q = T / root / rel; q.parent.mkdir(parents=True, exist_ok=True); q.write_text("---\n" + front + "\n---\n\n" + body, encoding="utf-8")
    def text(root, rel): return (T / root / (rel + ".md")).read_text(encoding="utf-8")
    page("brain", "projects/alpha.md", "type: project\ntitle: Alpha\ndisplay-name: home-sparrow\nagents:\n  home-sparrow-main: talks to Pat\nstatus: active")
    page("brain", "projects/alpha/sub.md", "type: project\ntitle: Sub")
    page("brain", "projects/gamma.md", "type: project\ntitle: Gamma\ndisplay-name: home-gamma\nagents:\n  home-gamma-main: does it\nstatus: active")
    page("brain", "projects/delta.md", "type: project\ntitle: Delta\ndisplay-name: home-delta\nstatus: active")
    page("brain", "projects/epsilon.md", "type: project\ntitle: Epsilon\ndisplay-name: home-eps\nagents:\n  home-eps-main: only on the page\nstatus: active")
    page("shared", "projects/shr-one.md", "type: project\ntitle: Shared one\ndisplay-name: home-shr\nagents:\n  home-shr-main: talks to Sam\nstatus: active")
    page("shared", "projects/shr-two.md", "type: project\ntitle: Shared two\ndisplay-name: home-shr2\nstatus: active")
    page("own", "projects/own-one.md", "type: project\ntitle: Own one\ndisplay-name: home-own\nagents:\n  home-own-main: mine\nstatus: active")
    git = lambda d, *a: subprocess.run(["git", "-C", str(d), "-c", "user.name=t", "-c", "user.email=t@example.com", *a], check=True, capture_output=True)
    for d in ("brain", "shared", "own"):
        git(T / d, "init", "-q"); git(T / d, "add", "-A"); git(T / d, "commit", "-qm", "pages")
    sys.path.insert(0, STACK); logging.disable(logging.INFO)
    fails = []; ran = []
    def check(name, cond, got=None):
        ran.append(name)
        if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:700]}" if got is not None else ""))
    def calls(): return CALLS.read_text().splitlines() if CALLS.exists() else []

    from stackshot.core import config as _cfg
    from stackshot.projects import brains, pages as p, projects as prj, project_registry as pr, project_verbs as pv
    _stored_roles.follow(p, T / "store", T / "brain")
    from stackshot.router import page_debt
    p.cmd_registry(quiet=True)
    _rows = json.loads((T / "store/projects.json").read_text())["pages"]      # follow() records the default brain's pages only: the shared page's agent is listed in the record here
    _stored_roles.write(T / "store", {"projects/shr-one": {}}, rows={**_rows, "projects/shr-one": {**_rows["projects/shr-one"], "agents": {"home-shr-main": "talks to Sam"}}})
    IO = page_debt.page_io()
    REC = T / "store/project-record.json"
    def ents(): return pr.entries()
    def agents(pid): return {n: (a.get("role") == "front", a["mandate_line"]) for n, a in (ents()[pid].get("agents") or {}).items()}
    def pid_of(key): return json.loads((T / "store/projects.json").read_text())["pages"][key]["id"]

    # ---- 1. the mark and its loader
    check("the mark: an entry with shared = true is shared; one without it is not; the default brain is not", brains.for_key("projects/shr-one").shared and not brains.for_key("projects/own-one").shared
          and not brains.for_key("projects/alpha").shared and not brains.default().shared, [(b.name, b.shared) for b in brains.all_brains()])
    why = brains.shared_refusal("projects/shr-one")
    check("the refusal names the brain and the mark, and a page of an unmarked brain has none", "shared-notes" in why and "shared = true" in why and brains.shared_refusal("projects/own-one") == "" and brains.shared_refusal("projects/alpha") == "", why)
    check("the mark: a sub-page of a shared slug is shared too", brains.shared_refusal("projects/shr-one/notes") != "")
    check("the page store is the brain-aware one", type(IO).__name__ == "BrainIO", type(IO).__name__)

    # ---- 2. every write for a shared page refuses, and the CLI is never called
    before = text("shared", "projects/shr-one")
    st, msg = IO.put("projects/shr-one", before + "\nBoard line.\n", "rev")
    check("put on a shared page: refused with the mark's line, the page as it was, no CLI call", st == "refused" and "shared = true" in msg and text("shared", "projects/shr-one") == before and calls() == [], (st, msg, calls()))
    st, msg = IO.create("projects/shr-two/new", "---\ntitle: x\n---\n")
    check("create under a shared page: refused, nothing made", st == "refused" and "shared = true" in msg and not (T / "shared/projects/shr-two/new.md").exists() and calls() == [], (st, msg, calls()))
    note = IO.add_timeline("projects/shr-one", "2026-11-08", "a board line", "detail", "stackshot", "rid-1")
    check("a timeline line on a shared page: refused with the mark's line, nothing written", "shared = true" in note and text("shared", "projects/shr-one") == before and calls() == [], (note, calls()))
    CALLS.write_text("")
    st, msg = IO.put("projects/gamma", text("brain", "projects/gamma") + "\n- a line\n", page_debt.PlainIO().get("projects/gamma")[1])
    check("put on a page of the default brain still writes", st == "ok" and "- a line" in text("brain", "projects/gamma"), (st, msg))
    st, msg = IO.put("projects/own-one", "x", "rev")
    check("put on a page of an unmarked second brain goes to its CLI as before (the fake CLI fails: that is the CLI's refusal, not the mark's)", "shared = true" not in msg and calls() != [], (st, msg, calls()))
    CALLS.write_text("")

    # ---- 3. a project verb on a shared page: the record is right, the page is not touched
    bytes_before = (T / "shared/projects/shr-one.md").read_bytes()
    res = pv.agent_add("projects/shr-one", "home-shr-docs", True, "keeps the docs", by="home-shr-main", io=IO)
    S1 = res["project"]
    check("agent_add on a shared page: the record holds the agent and the old ones, the mirror state is retired and its note names the mark",
          agents(S1).get("home-shr-docs") == (True, "keeps the docs") and "home-shr-main" in agents(S1) and res["mirror"]["state"] == "retired" and "shared = true" in res["mirror"]["note"], res)
    check("…the shared page is byte for byte as it was and the CLI was not called", (T / "shared/projects/shr-one.md").read_bytes() == bytes_before and calls() == [], calls())
    res = pv.rename("projects/shr-one", "home-shr-renamed", io=IO)
    check("rename on a shared page: the record has the new name, the page keeps its own line", ents()[S1]["name"] == "home-shr-renamed" and res["mirror"]["state"] == "retired" and "display-name: home-shr\n" in text("shared", "projects/shr-one"), res["mirror"])
    res = pv.create("home-shr-new", "home", page="projects/shr-fresh", make_page=True, io=IO)
    check("create with make_page for a page of a shared brain: the project is made, the page is not (retired)", res["mirror"]["state"] == "retired"
          and ents()[res["project"]]["page"] == "projects/shr-fresh" and not (T / "shared/projects/shr-fresh.md").exists() and calls() == [], (res["mirror"], calls()))
    m = pv.mirror(S1, IO)
    check("mirror() by hand says the same and writes nothing", m["state"] == "retired" and (T / "shared/projects/shr-one.md").read_bytes() == bytes_before, m)

    # ---- 4. the control: the same verb on an unmarked page writes the lines
    A = pid_of("projects/alpha")
    def stale(key):
        """The page's copied status left behind the record's, so the next mirror write has something to change."""
        f = T / f"brain/{key}.md"; f.write_text(re.sub(r"(?m)^status: .*$", "status: archived", f.read_text(encoding="utf-8"), count=1), encoding="utf-8")
    stale("projects/alpha")
    res = pv.agent_add("projects/alpha", "home-sparrow-docs", True, "keeps the docs", by="home-sparrow-main", io=IO)
    check("control: a verb on a page of the default brain writes the record's status onto it, and no agent", res["mirror"]["state"] == "written" and "status: active" in text("brain", "projects/alpha") and "home-sparrow-docs" not in text("brain", "projects/alpha"), res["mirror"])

    # ---- 5. one switch retires the copy on every brain
    G = pid_of("projects/gamma")
    _cfg.CFG.setdefault("pages", {})["copy_project_lines"] = False
    gamma_before = (T / "brain/projects/gamma.md").read_bytes()
    res = pv.agent_add("projects/gamma", "home-gamma-docs", True, "keeps the docs", by="home-gamma-main", io=IO)
    check("copy_project_lines = false: the record has the agent, the mirror state is retired with the switch named, the page is untouched",
          agents(G).get("home-gamma-docs") == (True, "keeps the docs") and res["mirror"]["state"] == "retired" and "copy_project_lines" in res["mirror"]["note"]
          and (T / "brain/projects/gamma.md").read_bytes() == gamma_before, (res["mirror"], text("brain", "projects/gamma")))
    res = pv.agent_add("projects/alpha", "home-sparrow-eng", False, "builds", by="home-sparrow-main", io=IO)
    check("…on the default brain's other page too (every brain)", res["mirror"]["state"] == "retired" and "home-sparrow-eng" not in text("brain", "projects/alpha"), res["mirror"])
    check("…and a dry-run mirror of a page does not report drift either (nothing to write)", pv.mirror(G, IO, dry=True)["state"] == "retired")
    # page creation does not depend on the switch: a new project's page is made on an unshared brain, with none of the copied lines written, and a shared brain gets nothing
    CALLS.write_text("")
    res = pv.create("home-offsw-name", "home", page="projects/offsw-one", make_page=True, io=IO)
    OF = res["project"]; ofpage = (T / "brain/projects/offsw-one.md")
    check("copy_project_lines = false: create with make_page makes the page on the default brain (state written, the note says the copy is retired)",
          res["mirror"]["state"] == "written" and "copy_project_lines" in res["mirror"]["note"] and ofpage.exists() and ents()[OF]["page"] == "projects/offsw-one", (res["mirror"], ofpage.exists()))
    body = ofpage.read_text(encoding="utf-8") if ofpage.exists() else ""
    check("…the page is the template's skeleton: its sections are there, no agents block, and the record's name is not copied onto it",
          all(h in body for h in ("## Goal", "## Current state", "## Decisions", "## Open questions", "## Open work", "## Where things are", "## Timeline")) and "agents:" not in body
          and "display-name: home-offsw-name" not in body and "status: active" in body, body[:600])
    check("…and the record holds the project's own name", ents()[OF]["name"] == "home-offsw-name")
    rev = ofpage.read_bytes()
    res = pv.agent_add("projects/offsw-one", "home-offsw-name-main", True, "talks", by="x", io=IO)
    check("…a later verb copies nothing onto it (retired), the record has the agent, the page is as it was", res["mirror"]["state"] == "retired" and "home-offsw-name-main" in agents(OF) and ofpage.read_bytes() == rev, res["mirror"])
    m = pv.mirror(OF, IO, make_page=True)
    check("…mirror with make_page on a page that is there changes nothing (retired)", m["state"] == "retired" and ofpage.read_bytes() == rev, m)
    res = pv.create("home-offsw-two", "home", by="x", io=IO)
    m = pv.mirror(res["project"], IO, make_page=True)
    check("…a project with no page has none made by mirror", m["state"] == "none" and not (T / "brain/projects/home-offsw-two.md").exists(), m)
    pid2 = pv.create("home-offsw-three", "home", page="projects/offsw-three", io=IO)["project"]
    m = pv.mirror(pid2, IO, make_page=True, dry=True)
    check("…mirror --make-page --dry-run for a pointed page that is not there says would-write and writes nothing", m["state"] == "would-write" and not (T / "brain/projects/offsw-three.md").exists(), m)
    m = pv.mirror(pid2, IO)
    check("…without make_page a page that is not there stays unmade (retired: the copy is off)", m["state"] == "retired" and not (T / "brain/projects/offsw-three.md").exists(), m)
    m = pv.mirror(pid2, IO, make_page=True)
    check("…mirror --make-page for a pointed page that is not there makes it", m["state"] == "written" and (T / "brain/projects/offsw-three.md").exists() and "agents:" not in text("brain", "projects/offsw-three"), m)
    shr_before = {f.name for f in (T / "shared/projects").iterdir()}
    res = pv.create("home-offsw-shr", "home", page="projects/shr-offsw", make_page=True, io=IO)
    check("…on a shared brain nothing is made with the switch off either: retired, no file, no CLI call",
          res["mirror"]["state"] == "retired" and "shared = true" in res["mirror"]["note"] and {f.name for f in (T / "shared/projects").iterdir()} == shr_before and calls() == [], (res["mirror"], calls()))
    _cfg.CFG.setdefault("gbrain", {})["shared"] = True
    res = pv.create("home-offsw-dflt", "home", page="projects/offsw-dflt", make_page=True, io=page_debt.page_io())
    _cfg.CFG["gbrain"].pop("shared")
    check("…nor on the default brain when it is marked shared", res["mirror"]["state"] == "retired" and "[gbrain] shared = true" in res["mirror"]["note"] and not (T / "brain/projects/offsw-dflt.md").exists(), res["mirror"])
    _cfg.CFG["pages"]["copy_project_lines"] = True
    res = pv.create("home-onsw-name", "home", page="projects/onsw-one", make_page=True, io=IO)
    check("control, switch on: create with make_page still makes the page and writes the record's name onto it",
          res["mirror"]["state"] == "written" and "display-name: home-onsw-name" in text("brain", "projects/onsw-one"), (res["mirror"], text("brain", "projects/onsw-one")))
    stale("projects/gamma")
    m = pv.mirror(G, IO)
    check("switch back on: the next mirror writes the page from the record, never an agent", m["state"] == "written" and "status: active" in text("brain", "projects/gamma") and "home-gamma-docs" not in text("brain", "projects/gamma"), (m, text("brain", "projects/gamma")))
    m = pv.mirror(S1, IO)
    check("…and a shared page stays retired whatever the switch says", m["state"] == "retired", m)

    # ---- 6. the default brain marked shared ([gbrain] shared = true)
    _cfg.CFG.setdefault("gbrain", {})["shared"] = True
    io2 = page_debt.page_io()
    dstate = io2.put("projects/delta", "x", "rev")
    check("[gbrain] shared = true: a write for a page of the default brain is refused with the mark named", dstate[0] == "refused" and "[gbrain] shared = true" in dstate[1], dstate)
    D = pid_of("projects/delta")
    res = pv.agent_add("projects/delta", "home-delta-main", True, "talks", by="x", io=io2)
    check("…and the verbs retire the copy there", res["mirror"]["state"] == "retired" and "agents:" not in text("brain", "projects/delta"), res["mirror"])
    _cfg.CFG["gbrain"].pop("shared")
    stale("projects/delta")
    check("…and unmarking it writes again", brains.shared_refusal("projects/delta") == "" and pv.mirror(D, page_debt.page_io())["state"] == "written")

    # ---- 7. a shared page owes no page update to a session
    from stackshot.web import server
    from stackshot.web import page_debts as _pdebts
    _pdebts._owed_mark("projects/shr-one", "agent-one", "board#N", settle="ct")
    _pdebts._owed_mark("projects/own-one", "agent-one", "board#N", settle="ct")
    owed = _pdebts._owed_load()
    check("pages owed: nothing is charged on a page of a shared brain, a page of an unmarked brain is charged as before", "projects/shr-one" not in owed and "projects/own-one" in owed, list(owed))
    owed["projects/shr-two"] = {"agent-two": {"ts": 1.0, "item": "board#N", "settle": "ct"}}; _pdebts._owed_save(owed)
    left = _pdebts._owed_settle()
    check("…a debt charged before the mark was set is dropped at the next settle", "projects/shr-two" not in left and "projects/shr-two" not in _pdebts._owed_load(), (list(left), list(_pdebts._owed_load())))

    # ---- 8. config.notes
    cfg = copy.deepcopy(_cfg.CFG)
    cfg["brains"][0]["shared"] = "yes"; cfg.setdefault("gbrain", {})["shared"] = "no"; cfg.setdefault("pages", {})["copy_project_lines"] = "off"
    nt = [n for n in _cfg.notes(cfg) if "shared" in n or "copy_project_lines" in n]
    check("config.notes names a shared that is not a boolean (entry and default brain) and a copy_project_lines that is not", sum("[[brains]] shared-notes shared" in n for n in nt) == 1 and sum("[gbrain] shared" in n for n in nt) == 1
          and sum("copy_project_lines" in n for n in nt) == 1, nt)
    check("…and a string is no mark: it is read as not shared", not brains._flag("yes") and brains._flag(True))
    check("…the real config has none of those notes", not [n for n in _cfg.notes() if "shared" in n or "copy_project_lines" in n], _cfg.notes())

    # ---- 9. the read-through
    p.cmd_registry(quiet=True)
    rf = T / "store/project-record.json"
    doc = json.loads(rf.read_text(encoding="utf-8")); doc["projects"] = {k: v for k, v in doc["projects"].items() if v.get("page") != "projects/epsilon"}; rf.write_text(json.dumps(doc), encoding="utf-8")
    f = prj.fields("projects/epsilon")
    check("fields: a project the record does not cover has its name and status from its page's lines, and no agent from the page", f and f["source"] == "page" and f["display_name"] == "home-eps" and f["status"] == "active"
          and f["agents"] == {} and not f["main"] and f["from"] == {"display_name": "page", "status": "page", "agents": ""}, f)
    fa = prj.fields("projects/alpha")
    check("fields: a project with an entry is read from the record (the agent added there, marked record)", fa["source"] == "record" and fa["from"]["agents"] == "record" and "home-sparrow-docs" in fa["agents"]
          and "home-sparrow-eng" in fa["agents"] and fa["agents"]["home-sparrow-eng"]["front"] is False and fa["display_name"] == "home-sparrow", fa)
    fs = prj.fields(S1)
    check("fields: the shared page's project answers from the record, its renamed name and new agent included, though its page lines say the old", fs["display_name"] == "home-shr-renamed" and "home-shr-docs" in fs["agents"]
          and fs["from"]["display_name"] == "record" and "home-shr-docs" not in text("shared", "projects/shr-one"), fs)
    check("fields: by id, by bare slug and by page key give one answer", prj.fields(A)["key"] == "projects/alpha" == prj.fields("alpha")["key"] == prj.fields("projects/alpha")["key"])
    _cfg.CFG["pages"]["copy_project_lines"] = False
    res = pv.agent_add("projects/epsilon", "home-eps-eng", False, "builds", by="home-eps-main", io=IO)
    f2 = prj.fields("projects/epsilon")
    check("fields: after the copy is retired a verb's change reaches the reader at once, and the page's line is still the old one", res["mirror"]["state"] == "retired" and "home-eps-eng" in f2["agents"]
          and f2["source"] == "record" and "home-eps-eng" not in text("brain", "projects/epsilon") and "home-eps-main" not in f2["agents"], (f2, text("brain", "projects/epsilon")))
    _cfg.CFG["pages"]["copy_project_lines"] = True
    fsub = prj.fields("projects/alpha/sub")
    check("fields: a sub-page names the page it belongs to as owner_key", fsub and fsub["sub_page"] is True and fsub["owner_key"] == "projects/alpha" and fa["owner_key"] == "projects/alpha", fsub)
    check("fields: a project nothing names is None", prj.fields("projects/no-such-page") is None and prj.fields(A[:-1] + ("0" if A[-1] != "0" else "1")) is None)
    res = pv.create("home-nopage", "home", by="x", io=IO)
    fn = prj.fields(res["project"])
    check("fields: a project with no page is read from the record alone", fn and fn["source"] == "record" and fn["key"] == "" and fn["display_name"] == "home-nopage" and fn["status"] == "active", fn)
    allf = prj.all_fields()
    keys = {r["key"] for r in allf}
    check("all_fields: every page that names a project or lists an agent, and the record's pageless project", {"projects/alpha", "projects/gamma", "projects/epsilon", "projects/shr-one"} <= keys and any(r["id"] == res["project"] for r in allf), sorted(keys))

    # ---- 10. the command line
    def cli(*a):
        r = subprocess.run([sys.executable, f"{STACK}/stackshot/projects/projects.py", *a], capture_output=True, text=True, env=os.environ, cwd=str(T)); return r.returncode, r.stdout, r.stderr
    rc, out, err = cli("fields", "projects/epsilon")
    j = json.loads(out) if rc == 0 else {}
    check("cli: `projects fields <key>` prints the JSON and exits 0", rc == 0 and j.get("display_name") == "home-eps" and "home-eps-eng" in j.get("agents", {}), (rc, out[:300], err[:300]))
    rc, out, err = cli("fields", "projects/no-such-page")
    check("cli: an unknown project exits 1 and says so on stderr, nothing on stdout", rc == 1 and out == "" and "no project" in err, (rc, out, err))
    rc, out, err = cli("fields", "--all")
    check("cli: --all prints a JSON list", rc == 0 and isinstance(json.loads(out), list) and len(json.loads(out)) >= 5, (rc, out[:200], err[:200]))
    rc, out, err = cli("fields")
    check("cli: no project is the usage, exit 1", rc == 1 and "projects fields" in err, (rc, err))

    def cli_with(store, *a):
        """The same command against another store: the config with its `store` line pointed elsewhere."""
        (T / "other.toml").write_text(re.sub(r'(?m)^store = "[^"]*"', f'store = "{store}"', (T / "stackshot.toml").read_text(encoding="utf-8"), count=1), encoding="utf-8")
        r = subprocess.run([sys.executable, f"{STACK}/stackshot/projects/projects.py", *a], capture_output=True, text=True, env={**os.environ, "STACKSHOT_CONFIG": str(T / "other.toml")}, cwd=str(T)); return r.returncode, r.stdout, r.stderr
    (T / "store-empty").mkdir()
    rc, out, err = cli_with(T / "store-empty", "fields", "projects/epsilon")
    check("cli: a registry that cannot be read here (no projects.json in the store) exits 2, nothing on stdout, and says where to run it", rc == 2 and out == "" and "no page registry" in err, (rc, out, err))
    shutil.copytree(T / "store", T / "store-bad")
    (T / "store-bad/project-record.json").write_text('{"projects": {"', encoding="utf-8")
    rc, out, err = cli_with(T / "store-bad", "fields", "projects/epsilon")
    check("cli: a corrupt project record exits 2 with the record named on stderr, nothing on stdout", rc == 2 and out == "" and "record" in err, (rc, out[:200], err[:300]))
    rc, out, err = cli_with(T / "store-bad", "fields", "--all")
    check("cli: --all on a corrupt record exits 2 as well", rc == 2 and out == "", (rc, out[:200], err[:300]))

    # ---- 10b. a box whose server is elsewhere: the command answers from the server, never from the copy of the store this box keeps
    import http.server, threading, urllib.parse
    from stackshot.service import client_reads as cr
    OLD = {"on": False}      # a server that does not have the read yet
    class Api(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            u = urllib.parse.urlsplit(self.path); what = u.path.removeprefix("/client/")
            if self.headers.get("Authorization") != "Bearer test-token":      # as the server: these reads open to the machine token alone
                st, ct, b = 401, "text/plain", "unauthorized: a machine token is required"
            else:
                st, ct, b = (404, "text/plain", cr.NO_SUCH_READ) if OLD["on"] else cr._client_get(what, dict(urllib.parse.parse_qsl(u.query)))
            self.send_response(st); self.send_header("Content-Type", ct); self.end_headers(); self.wfile.write(b.encode())
        def log_message(self, *a): pass
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Api)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    URL = f"http://127.0.0.1:{srv.server_address[1]}"
    (T / "client-secrets").mkdir()
    (T / "client-secrets/client.token").write_text("test-token\n", encoding="utf-8")

    def away(store, *a, url=URL):
        """The command on a box whose config names another server host, with its own copy of the store."""
        t = (T / "stackshot.toml").read_text(encoding="utf-8")
        for key, val in (("store", f"{store}"), ("secrets", f"{T}/client-secrets"), ("deploy_ssh", "elsewhere.invalid")):
            t, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', t, count=1); assert n == 1, key
        (T / "away.toml").write_text(t, encoding="utf-8")
        env = {**os.environ, "STACKSHOT_CONFIG": str(T / "away.toml"), "STACKSHOT_URL": url, "STACKSHOT_CLIENT_PASS": "a-pass"}     # a session that holds a pass too
        r = subprocess.run([sys.executable, f"{STACK}/stackshot/projects/projects.py", *a], capture_output=True, text=True, env=env, cwd=str(T)); return r.returncode, r.stdout, r.stderr

    try:
        here = {a: cli("fields", a) for a in ("--all", "projects/epsilon")}
        rc, out, err = away(T / "store-bad", "fields", "--all")
        check("away: --all answers the server's list though this box's copy of the record is one the check refuses", rc == 0 and json.loads(out) == json.loads(here["--all"][1]), (rc, out[:200], err[:300]))
        rc, out, err = away(T / "store-empty", "fields", "projects/epsilon")
        check("away: one project answers from the server with no store here", rc == 0 and json.loads(out) == json.loads(here["projects/epsilon"][1]), (rc, out[:200], err[:300]))
        rc, out, err = away(T / "store-bad", "fields", "projects/no-such-page")
        check("away: an unknown project exits 1, nothing on stdout", rc == 1 and out == "" and "no project" in err, (rc, out, err))
        OLD["on"] = True
        rc, out, err = away(T / "store", "fields", "--all")
        check("away: a server without the read exits 2 and this box's readable copy is not used", rc == 2 and out == "" and "server" in err, (rc, out[:200], err[:300]))
        OLD["on"] = False
        for name, url in (("unreachable", "http://127.0.0.1:1"), ("unnamed", "")):
            rc, out, err = away(T / "store", "fields", "projects/epsilon", url=url)
            check(f"away: a server that is {name} exits 2 and this box's readable copy is not used", rc == 2 and out == "" and "server" in err, (rc, out[:200], err[:300]))
    finally:
        srv.shutdown(); srv.server_close()

    # ---- 11. a page move and a router note on a shared page
    RAN = []
    def runner(args): RAN.append(args); return 0, "ok"
    shared_two = (T / "shared/projects/shr-two.md").read_bytes()
    try: pv.move_page("projects/shr-two", "projects/own-two", runner=runner, io=IO); got = None
    except pv.VerbError as e: got = e
    check("move_page of a page in a shared brain is refused (403) with the mark's line, no rename step runs, the page is as it was", got is not None and got.status == 403 and "shared = true" in got.message
          and RAN == [] and (T / "shared/projects/shr-two.md").read_bytes() == shared_two and calls() == [], (got and (got.status, got.message), RAN))
    try: pv.move_page("projects/shr-two", "projects/own-two", runner=runner, io=IO, dry=True); got = None
    except pv.VerbError as e: got = e
    check("…a dry run too", got is not None and got.status == 403 and RAN == [], (got and got.message, RAN))
    try: pv.move_page("projects/alpha", "projects/shr-moved", runner=runner, io=IO); got = None
    except pv.VerbError as e: got = e
    check("move_page onto a key of a shared brain is refused too, and the project's page pointer is unchanged", got is not None and got.status == 403 and RAN == [] and pr.page_key(ents()[A]) == "projects/alpha", (got and got.message, RAN))
    mv = pv.move_page("projects/gamma", "projects/gamma-moved", runner=runner, io=IO, dry=True)
    check("control: a page of the default brain still plans a move", mv["dry"] is True and RAN and RAN[0][0] == "plan", (mv, RAN))

    from stackshot.router import router_live
    base = {"ruling": "pass", "note": "the router learned something about the page"}
    router_live._note(base, "projects/shr-one", "n1")
    check("router note on a shared page: skipped quietly, no note_error, not marked noted, the ruling is as it was, nothing reached the CLI", "note_error" not in base and "noted" not in base
          and base["ruling"] == "pass" and base["note"] and calls() == [], (base, calls()))
    base = {"ruling": "pass", "note": "the router learned something about the page"}
    router_live._note(base, "projects/own-one", "n2")
    check("control: a note on a page of an unmarked brain is still tried (the fake CLI refuses it, so it is logged as note_error)", "note_error" in base and "shared = true" not in base["note_error"] and calls() != [], (base, calls()))

    print(f"{len(ran) - len(fails)}/{len(ran)} checks passed")
    sys.exit(1 if fails else 0)


_parts.main(__file__, "brain_reads", [("brain_pages", part_brain_pages, []), ("brain_spend", part_brain_spend, []), ("shared_brain", part_shared_brain, [])])
