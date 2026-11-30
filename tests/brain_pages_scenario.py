"""Scenario test for the brain's page path as far as the board can prove it without gbrain: a stand-in brain (a dict, standing for the database) takes a write
from a named person, the write is a file under pages/ of the store clone, and publish_pages() commits it. Fixture data only: a bare repository as the mirror, a
clone as the store, scratch folders from tests/_scratch.py; no network, nothing of the host's touched.

Covers: a stand-in write committed as one commit naming the file, the person as git author, the board's bot as committer, and pushed to the mirror; a second
person's write to another page and an edit of the first under their own names; [publish] pages off (the example config's default) commits and pushes nothing and
leaves the file as written; a lost "database" (the dict emptied, the store clone deleted) rebuilt from a fresh clone of the mirror: every page's text equal to
what was written, and git history still naming who wrote each version. What it does not cover: gbrain's own import of those files, and gbrain's page versions,
link graph and facts kept only in its database (part 6 of the home brain design says they are lost in a rebuild).

    tests/run-suite brain_pages        -> exit 0 / 1"""
import contextlib, os, pathlib, re, subprocess, sys, logging
SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _scratch, _instance
tmp = _scratch.mkdtemp(prefix="brainpages-"); T = pathlib.Path(tmp)
toml = _instance.apply(_instance.base_toml())
toml = toml.replace('session_links = "~/.local/state/salamander/fleet"', 'session_links = ""', 1)
for key, val in (("repo", f"{tmp}/store"), ("store", f"{tmp}/store/board-data"), ("markdown", f"{tmp}/store/board.md"), ("brain", f"{tmp}/store/pages"), ("fleet_names", f"{tmp}/names.tsv"),
                 ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"), ("project_touch", f"{tmp}/touch"), ("rules", f"{tmp}/RULES.md"), ("timezone", "Asia/Dubai")):
    toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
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

print(("ok" if not fails else "FAILED") + f": brain_pages scenario, {len(ran)} checks" + (f", {len(fails)} failed" if fails else ""))
sys.exit(1 if fails else 0)
