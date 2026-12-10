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

    tests/run-suite pages_mirror        -> exit 0 / 1"""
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
