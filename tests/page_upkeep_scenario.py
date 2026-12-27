"""A project's pages kept in a repository: the option-mismatch notice of a page write, the pages mirror and the page edits a checkout has not pulled yet.

Each part below was a suite of its own; tests/_parts.py runs each in a child process of its own (a fresh interpreter, scratch folder and config), so no part sees another's state.

    tests/run-suite page_upkeep  -> exit 0 / 1"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _parts


def part_page_marks_note():
    """Scenario test for the option-mismatch notice (stackshot/service/page_marks_note.py; the line canvas writes and item writes carry) — fixture data, no live store, no network.

Covers: a canvas marks an option with `data-option="<letter>"` (a shared canvas wraps an item's block in `data-for="<item number>"`); the item's options are lettered A, B, C by place. A `notice:` line
(never a refusal, nothing changed) when the letters, their order or their count differ: on a canvas add and update (for each decision item the page links, against its own block), on an item
create and update (against the canvas that shows the item). None when the letters and order agree, when the canvas marks no options, when the item has no options, when a shared canvas has no block
for the item, or when the page cannot be read.

    tests/run-suite page_upkeep        -> exit 0 / 1"""
    import json, os, pathlib, re, sys, time

    SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
    import _scratch, _instance
    sys.path.insert(0, STACK)
    tmp = _scratch.mkdtemp(prefix="canvasoptions-"); T = pathlib.Path(tmp)
    BOARD = "https://board.example.org"

    toml = _instance.apply(_instance.base_toml())
    toml = toml.replace('session_links = "~/.local/state/salamander/fleet"', 'session_links = ""', 1); assert 'session_links = ""' in toml
    for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"),
                     ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"), ("project_touch", f"{tmp}/touch"), ("rules", f"{tmp}/RULES.md"), ("timezone", "Asia/Dubai")):
        toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
    toml = _instance.set_person(toml)
    for pat, rep in ((r'(?m)^board_url = "[^"]*"', f'board_url = "{BOARD}"'), (r'(?m)^base_url = "[^"]*"', f'base_url = "{BOARD}"')):
        toml, n = re.subn(pat, rep, toml); assert n == 1, pat
    (T / "stackshot.toml").write_text(toml, encoding="utf-8")
    os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off", STACKSHOT_FLEET_DIR=f"{tmp}/fleet"); os.environ.pop("STACKSHOT_URL", None)
    for d in ("store/g", "fleet/a", "state", "brain/projects", "secrets"): (T / d).mkdir(parents=True)
    OWNER = "00000000-0000-4000-8000-000000000001"
    now = time.time()
    (T / "store/projects.json").write_text(json.dumps({"pages": {"projects/alpha": {"title": "Alpha", "name": "Alpha", "org": "home", "tags": [], "type": "project", "session": "home-other",
                                                                                    "agents": {"home-agent": "builds it"}, "back_agents": {"home-agent": "builds it"}, "status": "active", "board": [], "board_open": 0}}}))
    (T / "brain/projects/alpha.md").write_text("---\ntitle: Alpha\n---\n\n# Alpha\n")
    ASK = "Decide: whether to approve the schema · Recommend: Plan red · Stakes: a week · By: no date"


    def opts(n):
        return [{"label": f"Plan {w}", "line": "x", **({"recommended": True} if i == 0 else {})} for i, w in enumerate(["red", "green", "blue", "gold"][:n])]


    def mk(n, count=3, ask=ASK):
        (T / f"store/g/{n}.json").write_text(json.dumps({"id": str(n), "subject": f"[home] item {n}", "description": "A thing. It lives here.", "status": "open", "updated": now, "state_updated": now,
                                                        "metadata": {"owner": OWNER, "project": "projects/alpha", "needs": ["decision"], **({"ask": ask} if ask else {}), **({"options": opts(count)} if count else {})}}))


    from stackshot.core import config as _cfg
    from stackshot.service import canvas as _canvas, page_marks_note as _on
    from stackshot.web.tools import canvas as TOOL

    FAILS = []


    def check(name, ok, detail=""):
        print(("ok    " if ok else "FAIL  ") + name + ("" if ok else f"  :: {str(detail)[:600]}"), flush=True)
        if not ok:
            FAILS.append(name)


    _cfg.CFG.setdefault("canvas", {})["write"] = True
    (T / "state/canvas").mkdir(parents=True)


    def marks(*letters):
        return "".join(f'<p data-option="{x}">Option {x}</p>' for x in letters)


    def head(*nums):
        return "".join(f'<a href="{BOARD}/items/{n}">item {n}</a> ' for n in nums)


    def add(body, *nums):
        return TOOL.stackshot_canvas(action="add", page=f"<html><body>{head(*nums)}<p>Which plan? I recommend red.</p>{body}</body></html>", sender="my-x")


    def notes(reply):
        return [x for x in reply.splitlines() if x.startswith("notice:") and "options are" in x]


    mk(7, 3)
    # canvas add: the page against the item's options
    check("same letters, same order: no notice", notes(add(marks("A", "B", "C"), 7)) == [])
    check("a decision block's labels are not letters: no notice", notes(add('<div data-decision="7"><p data-option="Ship now">x</p><p data-option="Wait">y</p></div>', 7)) == [])
    out = notes(add(marks("C", "A", "B"), 7))
    check("a different order: a notice naming both orders", len(out) == 1 and "A, B, C" in out[0] and "C, A, B" in out[0] and "this canvas" in out[0], out)
    out = notes(add(marks("A", "B"), 7))
    check("fewer letters: a notice", len(out) == 1 and "A, B, C" in out[0] and "shows A, B:" in out[0], out)
    out = notes(add(marks("A", "B", "C", "D"), 7))
    check("more letters: a notice", len(out) == 1 and "shows A, B, C, D" in out[0], out)
    check("lowercase letters read as capitals: no notice", notes(add(marks("a", "b", "c"), 7)) == [])
    reply = add(marks("C", "A", "B"), 7)
    check("the page is saved all the same (result: added)", reply.splitlines()[1] == "result: added", reply)
    check("no marked block: no notice", notes(add("<ul><li>A</li><li>B</li></ul><p>Option A, Option B</p>", 7)) == [])
    mk(8, 0)
    check("an item with no options: no notice", notes(add(marks("B", "A"), 8)) == [])

    # update: the number is named
    n7 = int(add(marks("A", "B", "C"), 7).splitlines()[0].rsplit("/", 1)[1])
    r = TOOL.stackshot_canvas(action="update", number=n7, page=f"<html><body>{head(7)}<p>Which plan? I recommend red.</p>{marks('B', 'A', 'C')}</body></html>", sender="my-x")
    check("update: a notice naming the canvas number", any(f"canvas {n7} shows B, A, C" in x for x in notes(r)), r)
    r = TOOL.stackshot_canvas(action="update", number=n7, page=f"<html><body>{head(7)}<p>Which plan? I recommend red.</p>{marks('A', 'B', 'C')}</body></html>", sender="my-x")
    check("update to the item's letters: none, and the canvas is saved", notes(r) == [] and "result: replaced" in r, r)

    # a shared canvas: each item against its own block
    mk(10, 2); mk(11, 3)
    shared = f'<div data-for="10">{marks("A", "B")}</div><div data-for="11">{marks("B", "A", "C")}</div>'
    out = notes(add(shared, 10, 11))
    check("shared canvas: only the item whose block differs gets a notice", len(out) == 1 and "#11" in out[0] and "B, A, C" in out[0] and "#10" not in out[0], out)
    out = notes(add(f'<div data-for="10">{marks("A", "B")}</div>', 10, 11))
    check("shared canvas, no block for item 11: silent for it", out == [], out)
    out = notes(add(marks("A", "B"), 10, 11))
    check("shared canvas, marks that name no item: not taken for either", out == [], out)
    out = notes(add(f'<section data-for="item#10">{marks("B", "A")}</section>', 10, 11))
    check("data-for written as an item id", len(out) == 1 and "#10" in out[0], out)

    # a board whose item ids carry a letter (s48): the link and the `data-for` of a block name the item by the same key, so the block is found for it (the letter in either case, the board name before it allowed)
    (T / "store/s").mkdir(exist_ok=True)
    s48 = json.loads((T / "store/g/10.json").read_text()); s48["id"] = "s48"; s48["subject"] = "[home] letter item"      # two options, A and B
    (T / "store/s/48.json").write_text(json.dumps(s48))

    def add_s(body, *links):
        page = "".join(f'<a href="{BOARD}/items/{n}">item {n}</a> ' for n in links)
        return notes(TOOL.stackshot_canvas(action="add", page=f"<html><body>{page}<p>Which plan? I recommend red.</p>{body}</body></html>", sender="my-x"))
    for what, f_ in (("s48", "s48"), ("upper case S48", "S48"), ("the board name before it", "north#s48")):
        out = add_s(f'<div data-for="{f_}">{marks("B", "A")}</div><div data-for="11">{marks("A", "B", "C")}</div>', "s48", 11)
        check(f"letter id: a block with data-for {what} is the block of item s48 (its B, A against the item's A, B)", len(out) == 1 and "s48" in out[0] and "B, A" in out[0] and "#11" not in out[0], out)
    out = add_s(f'<div data-for="s48">{marks("A", "B")}</div><div data-for="11">{marks("B", "A", "C")}</div>', "s48", 11)
    check("letter id: the block of s48 that agrees is silent, and item 11's block is still its own", len(out) == 1 and "#11" in out[0] and "s48" not in out[0], out)
    out = add_s(f'<div data-for="48">{marks("B", "A")}</div><div data-for="11">{marks("A", "B", "C")}</div>', "s48", 11)
    check("letter id: data-for=\"48\" (no letter) is another item than s48 on this board, so s48 has no block and is silent", out == [], out)
    from stackshot.service import canvas_page as _cp
    keys = set(_cp.option_marks('<div data-for="S48"><p data-option="A">x</p></div><div data-for="7"><p data-option="B">y</p></div>'))
    check("letter id: option_marks keys a block by the key item_links gives its link (s48 lower case, 7 a number)", keys == {"s48", 7} and _cp.item_links(f'<a href="{BOARD}/items/S48">x</a>', BOARD) == ["s48"], keys)

    # item side
    mk(20, 3); add(marks("C", "A", "B"), 20)
    line = _on.for_item("g20")
    check("item write: a notice line (leading line break) naming the canvas", line.startswith("\nnotice: ") and "C, A, B" in line and re.search(r"canvas \d+ shows", line), line)
    it = json.loads((T / "store/g/20.json").read_text())
    it["metadata"]["options"] = opts(2)
    check("a passed item is read, not the stored one: count differs", "A, B but canvas" in _on.for_item("g20", it), _on.for_item("g20", it))
    check("an item with no canvas: silent", _on.for_item("g8") == "")
    mk(21, 3); add(marks("A", "B", "C"), 21)
    check("item and canvas agree: silent", _on.for_item("g21") == "")
    mk(22, 3); add("<p>no marks</p>", 22)
    check("canvas with no marked options: silent", _on.for_item("g22") == "")
    check("nothing changed in the item", json.loads((T / "store/g/20.json").read_text())["metadata"]["options"] == opts(3))

    # the item writes carry the line
    from stackshot.web import server
    from stackshot.web.tools import update as _wt_update
    from stackshot.service import create as _create
    mk(23, 0, ask=""); add(marks("B", "A"), 23)
    r = _wt_update.stackshot_update("g23", sender="home-agent", ask=ASK, options=opts(2))
    check("update with options: the reply carries the notice", "options are A, B but canvas" in r and "shows B, A" in r, r[-400:])
    r = _wt_update.stackshot_update("g23", sender="home-agent", description="- Goal: A thing\n- It lives here\n- Finished when it works")
    check("update without options: no notice", "options are" not in r, r)
    real_note = _create._page_marks_note.for_item
    _create._page_marks_note.for_item = lambda gid, item: "\n(marks notice stand-in)"
    try:
        _gid, r = _create.create_item(subject="[home] add a thing", description="- Goal: A thing\n- It lives here\n- Finished when it works", project="projects/alpha", owner=OWNER, needs="decision", ask=ASK, options=opts(2))
    finally:
        _create._page_marks_note.for_item = real_note
    check("create's reply carries the notice", bool(_gid) and "(marks notice stand-in)" in r, r[-500:])

    # trouble gives no line
    rec = _canvas.for_item("g20")[0]
    (T / "state/canvas" / str(rec["number"]) / f"{rec['current']['sha256']}.html").unlink()
    check("page file gone: silent, no failure", _on.for_item("g20") == "")
    (T / "state/canvas" / str(rec["number"]) / "canvas.json").write_text("{damaged")
    try:
        check("a damaged record: silent, no failure", _on.for_item("g20") == "")
    except Exception as e:      # noqa: BLE001
        check("a damaged record: silent, no failure", False, repr(e))
    print(f"\n{len(FAILS)} failed")
    sys.exit(1 if FAILS else 0)


def part_pages_mirror():
    """Scenario test for `stackshot pages-mirror` (stackshot/projects/pages_mirror.py, docs/pages-mirror.md): real git, a local bare repository as the remote, real OS processes, no network.

  1  off            both keys empty, or either one empty: "pages mirror: off", exit 0
  2  first run      the source is copied into the checkout, committed and pushed: the remote has the files and the line says "pushed <sha>, N files changed"
  3  no change      a second run: "pages mirror: no change", exit 0, no new commit
  4  one edit       one edited file: exactly one new commit with one changed file, the remote has it
  5  removal        a source file removed: removed from the checkout and the remote
  6  skipped        a `.git` folder and `.gbrain-managed` files in the source are not copied
  6b owner file   `.gbrain-owner.json` in the source is never copied, and a tracked copy in the checkout is removed
  7  refusals       the source missing or empty, or the checkout not a git repository: exit 1, one line, the checkout untouched
  8  delete limit   more than max(20, 10%) removals: exit 1 with the count, nothing changed; --allow-delete lets it through
  9  not fast       a remote that moved ahead: exit 1 with git's text, no force, the local commit kept, the remote's own commit still its head
  10 lock held      another run holds the lock: exit 0, nothing said, nothing changed
  11 credentials    a URL with user:pass@ is never printed (the command's lines, and its own cleaning function)
  12 the unit       the service and timer templates, the command listed by `stackshot`

    tests/run-suite page_upkeep        -> exit 0 / 1"""
    import fcntl, http.server, os, pathlib, shutil, subprocess, sys, threading

    SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
    sys.path.insert(0, SCR); sys.path.insert(0, STACK)
    import _scratch

    T = pathlib.Path(_scratch.mkdtemp(prefix="pagesmirrortest-"))      # removed, and locked while this runs, by _scratch
    HOME = T / "home"; HOME.mkdir()
    fails = []


    def check(name, cond, got=None):
        if not cond:
            fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:600]}" if got is not None else ""))


    GENV = {"PATH": os.environ.get("PATH", ""), "HOME": str(HOME), "GIT_CONFIG_GLOBAL": "/dev/null", "GIT_CONFIG_SYSTEM": "/dev/null", "GIT_TERMINAL_PROMPT": "0",
            "PYTHONDONTWRITEBYTECODE": "1"}


    def git(cwd, *args, ok=True):
        r = subprocess.run(["git", "-C", str(cwd), *args], capture_output=True, text=True, env=GENV, timeout=60)
        if ok and r.returncode != 0:
            raise RuntimeError(f"git {args}: {r.stderr}")
        return r.stdout.strip()


    def new_checkout(name, remote):
        c = T / name
        c.mkdir()
        git(c, "init", "-q", "-b", "main")
        git(c, "config", "user.name", "Mirror Test"); git(c, "config", "user.email", "mirror@example.invalid")
        git(c, "remote", "add", "origin", str(remote))
        return c


    def config(name, source, checkout, branch=None):
        lines = [f'[paths]\nstate = "{T / "state"}"\n\n[pages]']
        if source is not None: lines.append(f'mirror_source = "{source}"')
        if checkout is not None: lines.append(f'mirror_checkout = "{checkout}"')
        if branch: lines.append(f'mirror_branch = "{branch}"')
        p = T / name
        p.write_text("\n".join(lines) + "\n")
        return str(p)


    def run(cfg, *args):
        r = subprocess.run([sys.executable, "-m", "stackshot", "pages-mirror", *args], capture_output=True, text=True, cwd=STACK, timeout=120,
                           env={**GENV, "STACKSHOT_CONFIG": cfg}, stdin=subprocess.DEVNULL)
        return r.returncode, r.stdout.strip(), r.stderr.strip()


    def commits(c):
        return int(git(c, "rev-list", "--count", "HEAD"))


    def remote_files(bare):
        return set(git(bare, "ls-tree", "-r", "--name-only", "main", ok=False).split())


    # the setup: a source folder of pages, a bare remote, a checkout with it as origin
    SRC = T / "source"; (SRC / "projects").mkdir(parents=True)
    for n in ("alpha", "beta", "gamma"):
        (SRC / "projects" / f"{n}.md").write_text(f"# {n}\n")
    (SRC / "index.md").write_text("index\n")
    (SRC / ".gbrain-managed").write_text("x\n"); (SRC / "projects" / ".gbrain-managed").write_text("x\n")
    (SRC / ".git").mkdir(); (SRC / ".git" / "config").write_text("not a repo\n")
    BARE = T / "remote.git"; subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(BARE)], check=True, env=GENV)
    CK = new_checkout("mirror", BARE)
    CFG = config("on.toml", SRC, CK)
    WANT = {"index.md", "projects/alpha.md", "projects/beta.md", "projects/gamma.md"}

    # 1 off
    for name, s, c in (("both", "", ""), ("none", None, None), ("no-checkout", SRC, ""), ("no-source", "", CK)):
        rc, out, err = run(config(f"off-{name}.toml", s, c))
        check(f"off: {name}", rc == 0 and out == "pages mirror: off" and not err, (rc, out, err))

    # 2 first run
    rc, out, err = run(CFG)
    check("first run: exit 0, the pushed line", rc == 0 and out.startswith("pages mirror: pushed ") and out.endswith(", 4 files changed") and not err, (rc, out, err))
    check("first run: the remote has the files", remote_files(BARE) == WANT, remote_files(BARE))
    check("first run: one commit, its message", commits(CK) == 1 and git(CK, "log", "-1", "--format=%s") == "pages mirror: 4 files changed", git(CK, "log", "--format=%s"))
    check("first run: the sha printed is the head", out.split("pushed ")[1].split(",")[0] == git(CK, "rev-parse", "--short", "HEAD"), out)
    # 6 skipped
    check("skipped: no .git of the source, no .gbrain-managed", not (CK / ".gbrain-managed").exists() and not (CK / "projects" / ".gbrain-managed").exists()
          and not (CK / ".git" / "config").read_text().startswith("not a repo"), None)

    # 3 no change
    rc, out, err = run(CFG)
    check("no change: the line, exit 0", rc == 0 and out == "pages mirror: no change" and not err, (rc, out, err))
    check("no change: no commit", commits(CK) == 1)

    # 4 one edit
    (SRC / "projects" / "beta.md").write_text("# beta, edited\n")
    rc, out, err = run(CFG)
    check("one edit: pushed, 1 file", rc == 0 and out.endswith(", 1 files changed"), (rc, out, err))
    check("one edit: exactly one commit with one file", commits(CK) == 2 and git(CK, "show", "--name-only", "--format=", "HEAD") == "projects/beta.md", git(CK, "show", "--name-only", "--format=", "HEAD"))
    check("one edit: the remote has it", git(BARE, "show", "main:projects/beta.md") == "# beta, edited", None)

    # 5 removal
    (SRC / "projects" / "gamma.md").unlink()
    rc, out, err = run(CFG)
    check("removal: pushed", rc == 0 and out.startswith("pages mirror: pushed "), (rc, out, err))
    check("removal: gone from the checkout and the remote", not (CK / "projects" / "gamma.md").exists() and remote_files(BARE) == WANT - {"projects/gamma.md"}, remote_files(BARE))

    # 6b owner file: gbrain's `.gbrain-owner.json` (a token and local paths) is never copied, and one already tracked in the checkout is removed
    OWN_JSON = '{"token": "not-a-real-token", "root": "/not/a/real/root", "device": "not-a-real-device"}\n'
    OSRC = T / "owner-source"; (OSRC / "projects").mkdir(parents=True)
    (OSRC / "index.md").write_text("index\n"); (OSRC / "projects" / "alpha.md").write_text("# alpha\n")
    (OSRC / ".gbrain-managed").write_text("x\n")
    (OSRC / ".gbrain-owner.json").write_text(OWN_JSON); (OSRC / "projects" / ".gbrain-owner.json").write_text(OWN_JSON)
    OBARE = T / "owner-remote.git"; subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(OBARE)], check=True, env=GENV)
    OCK = new_checkout("owner-mirror", OBARE)
    (OCK / "old.md").write_text("old\n"); (OCK / ".gbrain-owner.json").write_text(OWN_JSON)      # an earlier copy, already tracked and pushed
    git(OCK, "add", "-A"); git(OCK, "commit", "-q", "-m", "earlier"); git(OCK, "push", "-q", "origin", "main")
    rc, out, err = run(config("owner.toml", OSRC, OCK))
    OWANT = {"index.md", "projects/alpha.md"}
    check("owner file: pushed", rc == 0 and out.startswith("pages mirror: pushed ") and not err, (rc, out, err))
    check("owner file: not in the checkout at any depth", not (OCK / ".gbrain-owner.json").exists() and not (OCK / "projects" / ".gbrain-owner.json").exists())
    check("owner file: no longer tracked, not in the remote", not [f for f in git(OCK, "ls-files").split() if f.endswith(".gbrain-owner.json")]
          and remote_files(OBARE) == OWANT, (git(OCK, "ls-files"), remote_files(OBARE)))
    check("owner file: no token in any pushed file", "not-a-real-token" not in git(OBARE, "show", "main:index.md") + git(OBARE, "show", "main:projects/alpha.md"))

    # 7 refusals
    before =git(CK, "status", "--porcelain=v2", "--branch")
    rc, out, err = run(config("nosrc.toml", T / "nowhere", CK))
    check("source missing: exit 1, one line", rc == 1 and not out and err.startswith("pages mirror: refused") and "\n" not in err, (rc, out, err))
    empty = T / "empty"; empty.mkdir()
    (empty / ".gbrain-managed").write_text("x\n")
    rc, out, err = run(config("empty.toml", empty, CK))
    check("source with no file: exit 1", rc == 1 and err.startswith("pages mirror: refused"), (rc, out, err))
    check("refusals: the checkout untouched", (CK / "index.md").exists() and (CK / "projects" / "alpha.md").exists() and git(CK, "status", "--porcelain=v2", "--branch") == before and commits(CK) == 3)
    plain = T / "plain"; plain.mkdir()
    rc, out, err = run(config("plain.toml", SRC, plain))
    check("not a git checkout: exit 1, folder untouched", rc == 1 and "not a git checkout" in err and not any(plain.iterdir()), (rc, out, err))
    rc, out, err = run(config("branch.toml", SRC, CK, "other"))
    check("a branch the checkout is not on: exit 1", rc == 1 and "not other" in err, (rc, out, err))

    # 8 delete limit: 30 files, then a source that keeps 4 of them
    for i in range(30):
        (SRC / "projects" / f"p{i:02}.md").write_text(f"page {i}\n")
    rc, out, err = run(CFG)
    check("delete limit: 30 new files pushed", rc == 0 and out.endswith(", 30 files changed"), (rc, out, err))
    n_before = commits(CK); head = git(CK, "rev-parse", "HEAD")
    for i in range(4, 30):
        (SRC / "projects" / f"p{i:02}.md").unlink()
    rc, out, err = run(CFG)
    check("delete limit: 26 removals refused, exit 1, the count said", rc == 1 and "would delete 26 of" in err and "--allow-delete" in err, (rc, out, err))
    check("delete limit: nothing changed", commits(CK) == n_before and git(CK, "rev-parse", "HEAD") == head and (CK / "projects" / "p29.md").exists()
          and git(CK, "status", "--porcelain") == "", git(CK, "status", "--porcelain"))
    rc, out, err = run(CFG, "--allow-delete")
    check("delete limit: --allow-delete lets it through", rc == 0 and out.endswith(", 26 files changed") and not (CK / "projects" / "p29.md").exists(), (rc, out, err))
    check("delete limit: the remote has the 4 left", {f for f in remote_files(BARE) if "/p" in f} == {f"projects/p0{i}.md" for i in range(4)}, remote_files(BARE))

    # 9 the remote moved ahead
    other = T / "other"; subprocess.run(["git", "clone", "-q", str(BARE), str(other)], check=True, env=GENV)
    git(other, "config", "user.name", "Other"); git(other, "config", "user.email", "other@example.invalid")
    (other / "theirs.md").write_text("their page\n"); git(other, "add", "-A"); git(other, "commit", "-q", "-m", "their commit"); git(other, "push", "-q", "origin", "main")
    theirs = git(BARE, "rev-parse", "main")
    (SRC / "index.md").write_text("index, edited\n")
    n_before = commits(CK)
    rc, out, err = run(CFG)
    check("not fast-forward: exit 1 with git's text", rc == 1 and not out and "git push failed" in err and ("rejected" in err or "non-fast-forward" in err), (rc, out, err))
    check("not fast-forward: no force, the remote's head is theirs", git(BARE, "rev-parse", "main") == theirs)
    check("not fast-forward: the local commit is kept", commits(CK) == n_before + 1 and git(CK, "log", "-1", "--format=%s") == "pages mirror: 1 files changed")
    rc, out, err = run(CFG)
    check("not fast-forward: the next run tries the push again, still no force", rc == 1 and "git push failed" in err and git(BARE, "rev-parse", "main") == theirs and commits(CK) == n_before + 1, (rc, out, err))

    # 10 lock held
    (SRC / "index.md").write_text("index, edited again\n")
    n_before = commits(CK); status = git(CK, "status", "--porcelain")
    lockfile = pathlib.Path(git(CK, "rev-parse", "--absolute-git-dir")) / "pages-mirror.lock"
    fd = os.open(lockfile, os.O_RDWR | os.O_CREAT, 0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        rc, out, err = run(CFG)
    finally:
        os.close(fd)
    check("lock held: exit 0, nothing said, nothing changed", rc == 0 and not out and not err and commits(CK) == n_before and git(CK, "status", "--porcelain") == status and (CK / "index.md").read_text() == "index, edited\n", (rc, out, err))

    # 11 credentials: a remote with user:pass@ that has no repository, a change to push
    class NoRepository(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_error(404)

        def log_message(self, *args):
            pass


    BARE2 = T / "remote2.git"; subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(BARE2)], check=True, env=GENV)
    CK2 = new_checkout("mirror2", BARE2)
    # the test's own server, so the push is answered at once: a port nobody listens on is not refused on every machine, and git then waits longer than run() does
    with http.server.ThreadingHTTPServer(("127.0.0.1", 0), NoRepository) as server:
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            git(CK2, "remote", "set-url", "origin", f"http://mirroruser:s3cretpass@127.0.0.1:{server.server_port}/pages.git")
            rc, out, err = run(config("cred.toml", SRC, CK2))
        finally:
            server.shutdown()
    check("credentials: the push fails, exit 1", rc == 1 and err.startswith("pages mirror: git push failed"), (rc, out, err))
    check("credentials: neither the password nor the user is printed", "s3cretpass" not in out + err and "mirroruser" not in out + err, (out, err))
    from stackshot.projects import pages_mirror as pm
    check("credentials: clean() takes userinfo out of every URL", pm.clean("fatal: https://u:p@host/x.git and ssh://git:tok@h:22/r") == "fatal: https://host/x.git and ssh://h:22/r", pm.clean("https://u:p@host/x"))

    # 12 the unit and the command
    svc = (pathlib.Path(STACK) / "units/stackshot-pages-mirror.service.in").read_text(); tm = (pathlib.Path(STACK) / "units/stackshot-pages-mirror.timer.in").read_text()
    check("the service: a oneshot running the command", "\nType=oneshot\n" in svc and "stackshot pages-mirror\n" in svc and "Environment=STACKSHOT_CONFIG=@CONFIG@" in svc, svc)
    check("the timer: 2 min after boot, every 5 min", all(f"\n{l}\n" in tm for l in ("OnBootSec=2min", "OnUnitActiveSec=5min", "Unit=stackshot-pages-mirror.service")), tm)
    r = subprocess.run([sys.executable, "-m", "stackshot", "pages-mirror", "--help"], capture_output=True, text=True, cwd=STACK, env={**GENV, "STACKSHOT_CONFIG": CFG}, timeout=60)
    check("--help names the flag and the doc", r.returncode == 0 and "--allow-delete" in r.stdout and "docs/pages-mirror.md" in r.stdout, r.stdout + r.stderr)

    print(f"pages_mirror: {'FAIL ' + str(len(fails)) if fails else 'ok'}")
    sys.exit(1 if fails else 0)


def part_page_upstream():
    """Scenario test for the page edits a pages checkout has not pulled yet (page_upstream.py): a bare repository stands in for the pages' remote, a writer's clone edits
and pushes, and the server's checkout is a second clone that nothing here pulls. Fixture data only: no live store, no network, only local repositories.

Covers: a client box's reminder is dropped at the first prompt after a pushed edit; the client API's page-ts answers with the fetched edit when the caller says since
when it needs one, off the event loop, and fetches nothing without that or when the copy already satisfies it; the server's own debt settles on a fetched edit
without a board write ever waiting, a strict one only on a Current-state edit; the checkout's working tree, branch, remote-tracking ref and FETCH_HEAD stay as they
were; the fetch brings no tags, starts no housekeeping and asks for no password; one fetch at a time (calls at once included), throttled; a remote that hangs costs a
caller at most the wait and is ended at the limit; a failed fetch, a copy with no upstream and a read-only standby answer as the copy does; fetches that fail come
further apart, and a lock file left on the ref is removed once it is old; a page new, removed or put back on the remote under a strict debt; a read that fails
settles nothing; the fetched edit is read once a page, however many owe it.

    tests/run-suite page_upkeep        -> exit 0 / 1"""
    import contextlib, io, json, os, re, subprocess, sys, threading, time, pathlib, logging
    SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
    import _scratch, _instance
    tmp = _scratch.mkdtemp(prefix="pageupstreamtest-"); T = pathlib.Path(tmp)
    toml = _instance.apply(_instance.base_toml())
    toml = toml.replace('session_links = "~/.local/state/salamander/fleet"', 'session_links = ""', 1); assert 'session_links = ""' in toml
    for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"),
                     ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"), ("project_touch", f"{tmp}/touch"),
                     ("timezone", "Asia/Dubai")):
        toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
    (T / "stackshot.toml").write_text(toml, encoding="utf-8")
    os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off", STACKSHOT_FLEET_DIR=f"{tmp}/fleet",
                      GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1")       # the fixtures' git reads no config of the machine's
    for d in ("store/a", "fleet/a", "state/site", "secrets", "touch", "writer/projects"): (T / d).mkdir(parents=True)
    (T / "state/site/favicon.svg").write_text('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64"/>')
    (T / "store/projects.json").write_text(json.dumps({"pages": {}})); (T / "store/next-id").write_text("10"); (T / "store/anchors.json").write_text("{}")
    fails = []; ran = []
    def check(name, cond, got=None):
        ran.append(name)
        if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:600]}" if got is not None else ""))

    def page(state="- the call is open.", timeline=""):
        return f"---\ntitle: Alpha\ntype: project\n---\n# Alpha\n\n## Current state\n\n{state}\n\n## Timeline\n\n- **2026-10-01** | ops - opened\n{timeline}"
    def git(where, *a, at=None):
        env = dict(os.environ, **({"GIT_AUTHOR_DATE": f"{at} +0000", "GIT_COMMITTER_DATE": f"{at} +0000"} if at else {}))
        r = subprocess.run(["git", "-C", str(where), "-c", "user.name=t", "-c", "user.email=t@t.invalid", *a], capture_output=True, text=True, env=env, timeout=60)
        assert r.returncode == 0, (a, r.stderr)
        return r.stdout.strip()

    KEY, A = "projects/alpha", "11111111-1111-4111-8111-111111111111"
    REMOTE, WRITER, BRAIN = T / "remote.git", T / "writer", T / "brain"
    t0 = int(time.time())
    git(T, "init", "-q", "--bare", "-b", "main", str(REMOTE))
    git(WRITER, "init", "-q", "-b", "main"); (WRITER / "projects/alpha.md").write_text(page()); (WRITER / "projects/beta.md").write_text(page())
    git(WRITER, "add", "-A"); git(WRITER, "commit", "-qm", "first", at=t0 - 3000)
    git(WRITER, "remote", "add", "origin", str(REMOTE)); git(WRITER, "push", "-q", "origin", "main")
    git(T, "clone", "-q", str(REMOTE), str(BRAIN))
    for f in BRAIN.glob("projects/*.md"): os.utime(f, (t0 - 3000, t0 - 3000))        # pulled long ago: the file's write time says nothing newer than its commit

    def push(text, at, name="alpha"):
        (WRITER / f"projects/{name}.md").write_text(text); git(WRITER, "commit", "-qam", "edit", at=at); git(WRITER, "push", "-q", "origin", "main")

    def untouched():
        """What of the server's checkout a pull or a writer there would care about."""
        return (git(BRAIN, "rev-parse", "HEAD"), git(BRAIN, "rev-parse", "refs/remotes/origin/main"), git(BRAIN, "status", "--porcelain"),
                (BRAIN / "projects/alpha.md").read_text(), (BRAIN / "projects/alpha.md").stat().st_mtime, (BRAIN / ".git/FETCH_HEAD").exists())

    sys.path.insert(0, STACK); logging.disable(logging.INFO)
    from stackshot.core import readonly as _ro
    from stackshot.projects import pages as pg, page_upstream as up
    from stackshot.web import server
    from stackshot.web import page_debts as pdebts
    from stackshot.web.routes import client_api as routes
    from stackshot.service import client_reads as reads
    from stackshot.fleet import client

    def done():
        """Wait for the fetch under way, if any."""
        run = up._RUNS.get(pg.BRAIN)
        if run: assert run[1].wait(30), "a fetch never ended"
    def fresh(): done(); up._RUNS.clear()
    def page_ts(since=None, key=KEY):
        st, _, body = reads._client_get("page-ts", {"key": key, **({"since": str(since)} if since is not None else {})})
        assert st == 200, (st, body)
        return json.loads(body)["ts"]
    def took(fn):
        a = time.monotonic(); r = fn(); return r, time.monotonic() - a
    def owe(settle="ct", ts=None): pdebts._owed_save({KEY: {A: {"ts": ts or t0, "item": "a1", "settle": settle}}})
    def owed(): return KEY in pdebts._owed_load()

    SINCE = t0 - 300        # a board write at t0, less the page rule's slack
    before = untouched()
    check("fixture: the copy's page is older than the board write", pg.page_ts(KEY) == t0 - 3000, pg.page_ts(KEY))

    # ---- 1. no edit anywhere: the answers are the copy's, the debt stays
    owe(); pdebts._owed_settle(); done()
    check("no edit on the remote: the debt stays after the fetch", owed() and KEY in pdebts._owed_settle())
    fresh(); check("no edit on the remote: page-ts answers the copy's time", page_ts(SINCE) == t0 - 3000, page_ts(SINCE))

    # ---- 2. an edit pushed, the copy not pulled
    edited = page(state="- the vendor is chosen.")
    push(edited, at=t0 + 5)
    fresh(); check("page-ts with no since answers the copy's time and begins no fetch", page_ts() == t0 - 3000 and not up._RUNS, up._RUNS)
    check("page-ts whose since the copy already satisfies begins no fetch", page_ts(t0 - 4000) == t0 - 3000 and not up._RUNS, up._RUNS)
    for bad in ("", "abc", "-5", "1.5", "nan", "9" * 40, "²"):
        st, _, body = reads._client_get("page-ts", {"key": KEY, "since": bad})
        check(f"a since of {bad[:8]!r} is not read: the copy's time, no fetch", st == 200 and json.loads(body)["ts"] == t0 - 3000 and not up._RUNS, (st, body))
    got, secs = took(lambda: page_ts(SINCE))
    check("page-ts with since answers the fetched edit's time at the first read", got == t0 + 5, (got, secs))
    check("…well inside the client's 6 s", secs < up.WAIT + 1, secs); print(f"page-ts, a fetch from a local remote: {secs:.2f} s")
    check("the fetch moved one ref of its own and nothing else of the checkout", untouched() == before and git(BRAIN, "rev-parse", up.REF) == git(WRITER, "rev-parse", "HEAD"), (before, untouched()))
    check("…so the copy's own page still reads as before", pg.page_ts(KEY) == t0 - 3000)

    # ---- 3. the client box's reminder
    (T / "touch" / f"{A}.json").write_text(json.dumps({"touches": {KEY: {"ts": t0, "task": "a1", "settle": "ct"}}}))
    real_reads_local, real_api = pg.reads_local, pg._api
    SENT = []
    def over_api(what, key="", timeout=6.0, **extra):
        SENT.append((what, key, extra)); pg.reads_local = real_reads_local          # the server's half reads its own copy
        try: st, _, body = reads._client_get(what, {"key": key, **extra})
        finally: pg.reads_local = away
        return body if st == 200 else None
    away = lambda base=None: False
    fresh(); pg.reads_local, pg._api = away, over_api
    try: stale, secs = took(lambda: pg.stale_touches(A))
    finally: pg.reads_local, pg._api = real_reads_local, real_api
    check("client box: the first prompt after the pushed edit drops the reminder", stale == [] and KEY not in pg.load_state(A).get("touches", {}), (stale, SENT))
    check("…and it said since when it needs the edit", SENT and all(w == "page-ts" and k == KEY and e == {"since": str(SINCE)} for w, k, e in SENT), SENT)

    # ---- 4. the server's own debt (a board write's reply, the nag, the move to the keeper)
    delayed, runs = T / "delayed-upload-pack", T / "delayed.log"        # the remote's end of a fetch: notes the run and what it was told about prompts, then answers after 2 s
    delayed.write_text(f'#!/bin/sh\necho "prompt=$GIT_TERMINAL_PROMPT" >> {runs}\nsleep 2\nexec git upload-pack "$@"\n'); delayed.chmod(0o755)
    def delayed_runs(): return runs.read_text().split() if runs.exists() else []
    git(WRITER, "tag", "fixture-tag"); git(WRITER, "push", "-q", "origin", "fixture-tag")
    git(BRAIN, "config", "remote.origin.uploadpack", str(delayed))
    words = []; _Popen = subprocess.Popen
    class Spy(_Popen):
        def __init__(self, args, *a, **k):
            if "fetch" in args: words.append(list(args))
            super().__init__(args, *a, **k)
    kept_prompt = os.environ.get("GIT_TERMINAL_PROMPT"); os.environ["GIT_TERMINAL_PROMPT"] = "1"
    fresh(); git(BRAIN, "update-ref", "-d", up.REF); owe(); subprocess.Popen = Spy
    try:
        d, secs = took(pdebts._owed_settle)
        check("server: with nothing fetched yet the call does not wait for the fetch it begins", up._RUNS and not up._RUNS[pg.BRAIN][1].is_set() and secs < 1.0 and owed(), secs)
        done()
    finally:
        subprocess.Popen = _Popen
        if kept_prompt is None: os.environ.pop("GIT_TERMINAL_PROMPT")
        else: os.environ["GIT_TERMINAL_PROMPT"] = kept_prompt
    check("the fetch is told never to ask for a password, whatever the server's own environment says", delayed_runs() == ["prompt=0"], delayed_runs())
    check("…brings no tag with it", git(BRAIN, "tag", "-l") == "", git(BRAIN, "tag", "-l"))
    check("…and starts no housekeeping of the repository, fetches no submodule and writes no FETCH_HEAD", len(words) == 1 and "gc.auto=0" in words[0] and "maintenance.auto=false" in words[0]
          and all(words[0][words[0].index(v) - 1] == "-c" for v in ("gc.auto=0", "maintenance.auto=false")) and words[0].index("maintenance.auto=false") < words[0].index("fetch")
          and {"--no-tags", "--no-recurse-submodules", "--no-write-fetch-head", "--refmap="} <= set(words[0]), words)
    git(BRAIN, "config", "--unset", "remote.origin.uploadpack")
    check("server: once fetched, the Current-state edit settles the strict debt", KEY not in pdebts._owed_settle() and not owed(), pdebts._owed_load())
    check("…the checkout is still as it was", untouched() == before)
    owe(ts=t0 + 3600); fresh(); pdebts._owed_settle(); done()
    check("server: a fetched edit older than a later board write settles nothing", KEY in pdebts._owed_settle())

    push(edited + "- **2026-10-22** | ops - a timeline line\n", at=t0 + 7200)
    owe(ts=t0 + 7000); fresh(); pdebts._owed_settle(); done()
    check("server: a fetched timeline line alone leaves a strict debt", KEY in pdebts._owed_settle(), pdebts._owed_load())
    owe("any", ts=t0 + 7000)
    check("server: …and settles a debt that any page write settles", KEY not in pdebts._owed_settle(), pdebts._owed_load())
    push(page(state="- beta moved."), at=t0 + 7300, name="beta"); owe("any", ts=t0 + 7600); fresh(); pdebts._owed_settle(); done()      # since = t0 + 7300: the other page's edit is that late, this page's last one is not
    check("server: an edit of another page settles nothing", KEY in pdebts._owed_settle(), pdebts._owed_load())

    # ---- 5. one fetch at a time, throttled
    fresh(); up.refresh(pg.BRAIN, 10); first = up._RUNS[pg.BRAIN]
    push(page(state="- signed."), at=t0 + 9000)
    up.refresh(pg.BRAIN, 10)
    check("a second call within EVERY seconds begins no fetch", up._RUNS[pg.BRAIN] is first and up.edit_ts(KEY, t0 + 8000) == 0, up._RUNS)
    every, up.EVERY = up.EVERY, 0.0
    got = up.edit_ts(KEY, t0 + 8000, wait=10)
    check("…and after it the next call fetches again", up._RUNS[pg.BRAIN] is not first and got == t0 + 9000, got)
    up.EVERY = every
    git(BRAIN, "config", "remote.origin.uploadpack", str(delayed)); runs.unlink()
    fresh(); every, up.EVERY = up.EVERY, 0.0          # no pause between fetches: only the one under way holds the others back
    gate = threading.Barrier(12)
    def at_once(): gate.wait(10); up.refresh(pg.BRAIN)
    many = [threading.Thread(target=at_once) for _ in range(12)]
    for x in many: x.start()
    for x in many: x.join(20)
    done(); up.EVERY = every
    check("twelve calls at once begin one fetch", len(delayed_runs()) == 1, delayed_runs())
    git(BRAIN, "config", "--unset", "remote.origin.uploadpack")
    git(BRAIN, "pull", "-q", "--ff-only")
    check("once the copy has pulled, nothing is left that only the fetched ref holds", up.edit_ts(KEY, 0) == 0 and pg.page_ts(KEY) >= t0 + 9000)
    for f in BRAIN.glob("projects/*.md"): os.utime(f, (t0 - 3000, t0 - 3000))

    # ---- 6. a remote that hangs
    slow, slowlog = T / "slow-upload-pack", T / "slow.pids"
    slow.write_text(f"#!/bin/sh\necho $$ >> {slowlog}\nexec sleep 20\n"); slow.chmod(0o755)
    git(BRAIN, "config", "remote.origin.uploadpack", str(slow))
    push(page(state="- signed and filed."), at=t0 + 9500)
    wait, limit, grace = up.WAIT, up.LIMIT, up.END_GRACE
    up.LIMIT, up.END_GRACE = 6.0, 1.0
    late = t0 + 9400
    fresh(); err = io.StringIO()
    with contextlib.redirect_stderr(err):
        owe("any", ts=late + 300); _, write = took(pdebts._owed_settle)          # the call that begins the fetch: the whole wait is still ahead
        under_way = not up._RUNS[pg.BRAIN][1].is_set()
        got, one = took(lambda: page_ts(late))
        got2, two = took(lambda: page_ts(late))
        check("hanging remote: a board write's settle begins the fetch and never waits for it", under_way and write < 1.0 and owed(), (write, under_way))
        check("hanging remote: the first read waits the bounded time and answers the copy's time", got < late and wait - write - 0.3 <= one < wait + 1.5, (got, one, write))
        check("…a read after the wait has passed answers at once", got2 == got and two < 1.0, two)
        done()
    print(f"hanging remote: first page-ts {one:.2f} s, the next {two:.2f} s, the server's settle {write:.2f} s")
    pids = slowlog.read_text().split()
    check("one fetch only was begun while it hung", len(pids) == 1, pids)
    def running(pid):
        try: return pathlib.Path(f"/proc/{pid}/stat").read_text().rsplit(") ", 1)[1][0] != "Z"
        except OSError: return False
    end = time.monotonic() + 5
    while time.monotonic() < end and running(pids[0]): time.sleep(0.05)
    check("…ended at the limit with what it had started", not running(pids[0]), pids)
    check("…and said once on stderr, naming the copy", err.getvalue().count("page upstream:") == 1 and pg.BRAIN in err.getvalue() and "still running after 6 s" in err.getvalue(), err.getvalue())
    check("…leaving no lock on the ref", not list((BRAIN / ".git").rglob("*.lock")), list((BRAIN / ".git").rglob("*.lock")))
    up.LIMIT, up.END_GRACE = limit, grace
    git(BRAIN, "config", "--unset", "remote.origin.uploadpack")

    # ---- 7. what cannot be fetched answers as the copy does
    url = git(BRAIN, "config", "remote.origin.url")
    up._FAILS.clear(); git(BRAIN, "config", "remote.origin.url", str(T / "gone.git"))
    err = io.StringIO(); every, up.EVERY = up.EVERY, 0.0
    with contextlib.redirect_stderr(err):
        fresh(); a_ = page_ts(late); done(); b_ = page_ts(late); done()
    check("a remote that is not there: the copy's time, each time", a_ == b_ and a_ < late, (a_, b_))
    check("…said once while it lasts", err.getvalue().count("page upstream:") == 1 and "git fetch ended with status" in err.getvalue(), err.getvalue())
    git(BRAIN, "config", "remote.origin.url", url)
    fresh(); check("…and read again once the remote is back", page_ts(late) == t0 + 9500)
    done(); check("a fetch that works clears the count of failed ones", pg.BRAIN not in up._FAILS, up._FAILS)
    git(BRAIN, "config", "remote.origin.url", str(T / "gone.git")); err = io.StringIO()
    with contextlib.redirect_stderr(err): fresh(); up.refresh(pg.BRAIN, 10); done()
    check("…so the next failure is said again", err.getvalue().count("page upstream:") == 1, err.getvalue())

    # fetches that fail come further apart: EVERY, then double with each failure in a row, up to BACKOFF
    def aged(seconds):
        done(); up._RUNS[pg.BRAIN] = (time.monotonic() - seconds, up._RUNS[pg.BRAIN][1])
    def begins():
        was = up._RUNS[pg.BRAIN]; up.refresh(pg.BRAIN, 10); done(); return up._RUNS[pg.BRAIN] is not was
    up.EVERY = 100.0
    with contextlib.redirect_stderr(io.StringIO()):
        up._FAILS.clear(); fresh(); up.refresh(pg.BRAIN, 10)          # one failure
        aged(150); a_ = begins(); aged(201); b_ = begins()             # the next after 200
        aged(250); c_ = begins(); aged(301); d_ = begins()             # then 300, the most
        for _ in range(4): aged(301); begins()
        aged(301); e_ = begins()
    check("after one failed fetch the next comes after twice the pause, not before", (a_, b_) == (False, True), (a_, b_))
    check("…and the pause grows no further than BACKOFF, however many have failed", (c_, d_, e_) == (False, True, True), (c_, d_, e_))
    git(BRAIN, "config", "remote.origin.url", url)
    aged(301); a_ = begins(); aged(101); b_ = begins()
    check("…and a fetch that works puts the pause back", (a_, b_) == (True, True), (a_, b_))
    up.EVERY = every

    # a lock file a fetch ended outright left on the ref
    lock = pathlib.Path(git(BRAIN, "rev-parse", "--path-format=absolute", "--git-path", f"{up.REF}.lock")); lock.parent.mkdir(parents=True, exist_ok=True)
    push(page(state="- one more thing."), at=t0 + 9600)
    lock.write_text(""); err = io.StringIO(); up._FAILS.clear()
    with contextlib.redirect_stderr(err): fresh(); got = page_ts(t0 + 9550); done()
    check("a lock file on the ref that could still be a fetch's is left alone: the fetch fails, the copy answers", got < t0 + 9550 and lock.exists() and up._FAILS.get(pg.BRAIN) == 1, (got, err.getvalue()))
    os.utime(lock, (time.time() - up.STALE - 60,) * 2); err = io.StringIO()
    with contextlib.redirect_stderr(err): fresh(); got = page_ts(t0 + 9550); done()
    check("one left behind longer than STALE is removed, said, and the fetch works again", got == t0 + 9600 and not lock.exists() and pg.BRAIN not in up._FAILS
          and "removed a lock file left behind" in err.getvalue(), (got, lock.exists(), err.getvalue()))

    git(BRAIN, "update-ref", "-d", up.REF); git(BRAIN, "branch", "--unset-upstream")
    err = io.StringIO()
    with contextlib.redirect_stderr(err): fresh(); got = page_ts(late); done()
    check("a branch with no upstream: nothing is fetched, nothing is said", got < late and err.getvalue() == "" and not (BRAIN / ".git" / up.REF).exists(), (got, err.getvalue()))
    git(BRAIN, "branch", "--set-upstream-to=origin/main")

    fresh(); _ro._reload_for_test(True)
    try: got = page_ts(late); owe("any", ts=late + 300); pdebts._upstream_settles(KEY, A, pdebts._owed_load()[KEY][A], pdebts._upstream_ts(KEY))
    finally: _ro._reload_for_test(False)
    check("a read-only standby begins no fetch", got < late and not up._RUNS, (got, up._RUNS))
    check("a copy that is not there begins no fetch", up.refresh(str(T / "no-such-copy"), 1) is None and not up._RUNS)

    # ---- 8. the route: off the event loop
    from starlette.testclient import TestClient
    H = {"Authorization": "Bearer " + open(client.mint("box-far")).read().strip()}
    threads = []; _real = routes._client_get
    def spy(what, params):
        threads.append(threading.current_thread()); return _real(what, params)
    routes._client_get = spy
    try:
        with TestClient(server.mcp.http_app()) as c:
            fresh()
            r = c.get("/client/page-ts", params={"key": KEY, "since": str(late)}, headers=H)
            no = c.get("/client/page-ts", params={"key": KEY, "since": str(late)})
            c.portal.call(lambda: threads.append(threading.current_thread()))        # the event loop's own thread
    finally: routes._client_get = _real
    check("http: the machine's token gets the fetched edit's time", r.status_code == 200 and r.json() == {"key": KEY, "ts": t0 + 9600}, (r.status_code, r.text))
    check("http: no token is refused as before", no.status_code == 401, no.status_code)
    check("http: the read runs off the event loop", len(threads) == 2 and threads[0] is not threads[1], threads)
    done()

    # ---- 9. a strict debt on a page that is new, removed or put back on the remote
    def remote_commit(at, what):
        git(WRITER, "add", "-A"); git(WRITER, "commit", "-qm", what, at=at); git(WRITER, "push", "-q", "origin", "main")
    def owe_on(key, ts, settle="ct"): pdebts._owed_save({key: {A: {"ts": ts, "item": "a1", "settle": settle}}})
    def settled(key):
        """A settle with the remote's state fetched."""
        fresh(); up.refresh(pg.BRAIN, 10); done(); return key not in pdebts._owed_settle()
    BETA, NEW = "projects/beta", "projects/gamma"
    (WRITER / "projects/beta.md").unlink(); remote_commit(t0 + 10000, "remove beta")
    (WRITER / "projects/beta.md").write_text(page(state="- beta is back.")); (WRITER / "projects/gamma.md").write_text(page(state="- gamma starts.")); remote_commit(t0 + 11000, "beta back, gamma new")
    owe_on(NEW, t0 + 11000); check("strict: a page that is new on the remote settles the debt", settled(NEW), pdebts._owed_load())
    owe_on(BETA, t0 + 11000); check("strict: a page removed before the board write and put back after it settles the debt", settled(BETA), pdebts._owed_load())
    (WRITER / "projects/beta.md").write_text(page(state="- beta changed again.")); remote_commit(t0 + 12000, "beta changes")
    (WRITER / "projects/beta.md").unlink(); remote_commit(t0 + 12010, "beta removed")
    owe_on(BETA, t0 + 12000); check("strict: a page the remote no longer holds settles nothing", not settled(BETA), pdebts._owed_load())

    # ---- 10. a read that fails or is slow cannot tell, and the debt stays
    push(page(state="- the order went out."), at=t0 + 13000)
    fresh(); up.refresh(pg.BRAIN, 10); done()
    _run = subprocess.run
    READS = (("the look for the version at the board write", lambda a: any(str(x).startswith("--before=") for x in a)),
             ("the look for the page in that version", lambda a: "ls-tree" in a),
             ("the read of that version", lambda a: "show" in a and not str(a[-1]).startswith(up.REF)),
             ("the read of the fetched version", lambda a: "show" in a and str(a[-1]).startswith(up.REF)))
    for what, hit in READS:
        for how in ("is slow", "fails"):
            met = []
            def broken(args, *a, **k):
                if isinstance(args, list) and hit(args):
                    met.append(args)
                    if how == "is slow": raise subprocess.TimeoutExpired(args, up.READ_LIMIT)
                    return subprocess.CompletedProcess(args, 128, "", "fatal: no")
                return _run(args, *a, **k)
            owe(ts=t0 + 13000); subprocess.run = broken; up._READ_FAILED.clear()      # a failed read is not repeated for the back-off: each case starts without one
            try: left = pdebts._owed_settle()
            finally: subprocess.run = _run
            check(f"strict: when {what} {how}, the debt stays", KEY in left and owed() and met, (met, left))
    owe(ts=t0 + 13000); up._READ_FAILED.clear(); check("strict: …and with every read answered the same edit settles it", KEY not in pdebts._owed_settle())

    # ---- 11. the fetched edit is read once a page, whoever owes it, and each debt judged by its own time
    B, C = "22222222-2222-4222-8222-222222222222", "33333333-3333-4333-8333-333333333333"
    E = lambda ts, settle="any": {"ts": ts, "item": "a1", "settle": settle}
    pdebts._owed_save({KEY: {A: E(t0 + 13000, "ct"), B: E(t0 + 13100), C: E(t0 + 13600)}, BETA: {A: E(t0 + 20000), B: E(t0 + 20000)}})
    asked = []; _edit_ts = up.edit_ts
    up.edit_ts = lambda key, *a, **k: (asked.append(key), _edit_ts(key, *a, **k))[1]
    try: left = pdebts._owed_settle()
    finally: up.edit_ts = _edit_ts
    check("one read of the fetched edit a page in a settle, with several writers owing it", sorted(asked) == [KEY, BETA], asked)
    check("…and each debt judged by its own time", list(left.get(KEY, {})) == [C] and sorted(left.get(BETA, {})) == [A, B], left)
    done()

    # ---- 12. a fetch thread that cannot be started leaves nothing registered, so a later call fetches
    fresh(); up._FAILS.clear(); _start = threading.Thread.start; refused = []
    def no_thread(self):
        if self.name == "page-upstream": raise RuntimeError("can't start new thread")
        return _start(self)
    threading.Thread.start = no_thread
    try:
        with contextlib.redirect_stderr(io.StringIO()) as said:
            try: up.refresh(pg.BRAIN, 1)
            except Exception as e: refused.append(e)
    finally: threading.Thread.start = _start
    check("a thread that cannot be started: the call answers as the copy does (no error) and registers no run", not refused and pg.BRAIN not in up._RUNS, (refused, up._RUNS))
    up.refresh(pg.BRAIN, 10)
    check("…and the next call begins a fetch that ends (no run waits forever for an event nothing sets)", pg.BRAIN in up._RUNS and up._RUNS[pg.BRAIN][1].wait(30), up._RUNS)
    up._FAILS.clear(); done()

    # ---- 13. a fetched read that keeps failing is tried once, not once a debtor at every settle, and the debts stay
    fresh(); up.refresh(pg.BRAIN, 10); done()
    pdebts._owed_save({KEY: {A: E(t0 + 13000, "ct"), B: E(t0 + 13001, "ct"), C: E(t0 + 13002, "ct")}})
    reads_of_copy = []; _read0 = up._read
    def counting(base, *args):
        if not any(str(x).startswith("HEAD..") for x in args): reads_of_copy.append(args)      # the look for the edit's time is a read of its own, once a page
        return None if "show" in args and str(args[-1]).startswith(up.REF) else _read0(base, *args)
    up._read = counting; up._READ_FAILED.clear()
    try:
        first = pdebts._owed_settle(); n_first = len(reads_of_copy); reads_of_copy.clear()
        second = pdebts._owed_settle(); n_second = len(reads_of_copy)
    finally: up._read = _read0
    check("a fetched read that fails is tried once for three debtors of one page", n_first == 1, reads_of_copy or n_first)
    check("…and not again at the next settle within the back-off", n_second == 0, n_second)
    check("…and every debt stays owed", sorted(first.get(KEY, {})) == sorted([A, B, C]) and sorted(second.get(KEY, {})) == sorted([A, B, C]), (first, second))
    backoff, up.READ_BACKOFF = up.READ_BACKOFF, 0.0
    try: after = pdebts._owed_settle()
    finally: up.READ_BACKOFF = backoff
    check("…and once the back-off is over the reads are tried again and settle them", KEY not in after, after)
    up._READ_FAILED.clear(); done()

    print(f"{len(ran) - len(fails)}/{len(ran)} checks passed")
    sys.exit(1 if fails else 0)


_parts.main(__file__, "page_upkeep", [("page_marks_note", part_page_marks_note, []), ("pages_mirror", part_pages_mirror, []), ("page_upstream", part_page_upstream, [])])
