"""Scenario test for the release version (stackshot/version.py and what shows it): throwaway git repositories, a temp config, the routes through Starlette's test client and
an MCP initialize through fastmcp's in-memory client; no live store, no network.

Covers: the describe line and what is shown for it (on the tag, ahead of it, no tag, a tag with a pre-release part, junk); a clone that lacks a tag until `fetch --tags`; the file
missing, unreadable or stale against HEAD (a rollback to a commit with no version step); a failed write leaving the old file; `python3 -m stackshot.version --write` (the entry
deploy.sh runs) in a repository of its own; `stackshot --version`; /healthz?format=json carrying `version` beside `commit`; FastMCP(version=...) filling serverInfo.version, and the
server's own serverInfo; deploy.sh fetching with --tags and writing the file after the checkout moves.

    tests/run-suite version        → exit 0 / 1"""
import asyncio, contextlib, io, json, logging, os, pathlib, re, shutil, subprocess, sys, time
from unittest import mock

SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _scratch, _instance, _env
sys.path.insert(0, STACK)
tmp = _scratch.mkdtemp(prefix="versiontest-"); T = pathlib.Path(tmp)
BOARD = "https://board.example.org"
fails = []; ran = []
def check(name, cond, got=None):
    ran.append(name)
    if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:400]}" if got is not None else ""))

GITENV = {**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.org", "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.org",
          "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_SYSTEM": os.devnull}
def git(cwd, *a, ok=True) -> str:
    r = subprocess.run(["git", "-C", str(cwd), *a], capture_output=True, text=True, env=GITENV)
    assert r.returncode == 0 or not ok, (a, r.stderr)
    return r.stdout.strip()
def repo(name) -> pathlib.Path:
    d = T / name; d.mkdir(); git(T, "init", "-q", "-b", "main", str(d)); (d / "stackshot").mkdir(); return d
n_ = [0]
def commit(d) -> str:
    n_[0] += 1; (d / "f.txt").write_text(f"{n_[0]}\n"); git(d, "add", "f.txt"); git(d, "commit", "-q", "-m", f"c{n_[0]}"); return git(d, "rev-parse", "HEAD")

from stackshot import version as V

# ---- 1. what is shown for a describe line
S = V.shown
check("a tag with no commits after it shows the tag", S("v0.1.0-0-gabcdef12\n") == ("v0.1.0", "abcdef12"), S("v0.1.0-0-gabcdef12"))
check("a checkout ahead of the tag shows the describe form", S("v0.1.0-3-gabcdef12") == ("v0.1.0-3-gabcdef12", "abcdef12"))
check("no tag at all (describe --always prints the bare sha) shows untagged-<sha>, never an invented number", S("abcdef12") == ("untagged-abcdef12", "abcdef12"))
check("a tag with a pre-release part keeps it", S("v1.0.0-rc.1-2-g0123abc") == ("v1.0.0-rc.1-2-g0123abc", "0123abc"), S("v1.0.0-rc.1-2-g0123abc"))
check("junk and an empty line show nothing", S("") is None and S("fatal: not a git repository") is None and S("v1") is None)

# ---- 2. write and read in a throwaway repository
R = repo("r"); c1 = commit(R); git(R, "tag", "v0.1.0")
check("no version file yet: None (not an empty or invented string)", V.read(R) is None)
check("head_short reads the commit without a process", V.head_short(R) == c1[:12], V.head_short(R))
got = V.write(R)
check("on the tag: write says v0.1.0 and the file holds the long describe line", got == "v0.1.0" and (R / "stackshot" / "_version.txt").read_text() == f"v0.1.0-0-g{git(R, 'rev-parse', '--short', 'HEAD')}\n", (got, (R / 'stackshot/_version.txt').read_text()))
check("…and read says the same", V.read(R) == "v0.1.0")
check("a string path works as well as a Path (the puller's CHECKOUT is a string)", V.read(str(R)) == "v0.1.0" and V.head_short(str(R)) == c1[:12])
c2 = commit(R); c3 = commit(R)
check("the file names the old commit: stale against HEAD, shown as nothing (a rollback to a commit with no version step leaves such a file)", V.read(R) is None)
got = V.write(R); sh = git(R, "rev-parse", "--short", "HEAD")
check("two commits after the tag: v0.1.0-2-g<sha>", got == f"v0.1.0-2-g{sh}" and V.read(R) == got, (got, V.read(R)))
(R / "stackshot" / "_version.txt").write_text("not a version\n")
check("a file that is not a describe line reads as None", V.read(R) is None)
(R / "stackshot" / "_version.txt").write_bytes(b"\xff\xfe\x00")
check("an unreadable file reads as None", V.read(R) is None)
NG = T / "notrepo"; (NG / "stackshot").mkdir(parents=True); (NG / "stackshot" / "_version.txt").write_text("keep\n")
check("a write where git cannot say returns None and leaves the file as it was", V.write(NG) is None and (NG / "stackshot" / "_version.txt").read_text() == "keep\n")
check("no temp file is left beside the version file by a failed write", sorted(p.name for p in (NG / "stackshot").iterdir()) == ["_version.txt"])
check("no temp file is left beside it by a good one", V.write(R) is not None and sorted(p.name for p in (R / "stackshot").iterdir()) == ["_version.txt"])

N = repo("untagged"); commit(N); got = V.write(N); sh = git(N, "rev-parse", "--short", "HEAD")
check("a repository with no tag at all: untagged-<sha>", got == f"untagged-{sh}" and V.read(N) == got, got)
check("a tag that is not a version (no v<digit>) is not used", (git(N, "tag", "release-1") or True) and V.write(N) == f"untagged-{sh}")

# ---- 3. a clone without the tag: what `fetch` brings, what `fetch --tags` brings
O = repo("origin"); o1 = commit(O)
Cl = T / "clone"; git(T, "clone", "-q", "--no-tags", str(O), str(Cl)); (Cl / "stackshot").mkdir(exist_ok=True)
git(O, "tag", "v0.1.0", o1)                                               # a tag on a commit the clone already has
git(Cl, "fetch", "--quiet", "origin", "main")
plain = git(Cl, "tag", "--list", "v0.1.0")
git(Cl, "fetch", "--quiet", "--tags", "origin", "main")
tagged = git(Cl, "tag", "--list", "v0.1.0")
print(f"info: after a plain `fetch origin main` the clone has the tag: {bool(plain)}")
check("`fetch --tags origin main` brings a tag that sits on a commit the clone already has", tagged == "v0.1.0", (plain, tagged))
check("…and the describe of the clone is then the tag", V.write(Cl) == "v0.1.0", V.write(Cl))
Cl2 = T / "clone2"; git(T, "clone", "-q", "--no-tags", str(O), str(Cl2)); (Cl2 / "stackshot").mkdir(exist_ok=True)
check("a clone that never had the tag shows untagged-<sha>, not an empty answer", (V.write(Cl2) or "").startswith("untagged-"), V.write(Cl2))

# ---- 4. the deploy entry: `python3 -m stackshot.version --write` in a checkout of its own
D = repo("deploy")
(D / "stackshot" / "core").mkdir(exist_ok=True)
for f in ("__init__.py", "paths.py", "core/__init__.py", "core/nowindow.py", "version.py"):
    shutil.copy(pathlib.Path(STACK, "stackshot", f), D / "stackshot" / f)
git(D, "add", "-A"); git(D, "commit", "-q", "-m", "the package"); git(D, "tag", "v1.2.3")
r = subprocess.run([sys.executable, "-m", "stackshot.version", "--write"], cwd=D, capture_output=True, text=True, env=GITENV, timeout=60)
check("the deploy entry writes the file of the checkout it runs in and prints the version", r.returncode == 0 and r.stdout.strip() == "v1.2.3" and (D / "stackshot/_version.txt").is_file(), (r.returncode, r.stdout, r.stderr))
r = subprocess.run([sys.executable, "-m", "stackshot.version"], cwd=D, capture_output=True, text=True, env=GITENV, timeout=60)
check("with no argument it prints what read() says", r.stdout.strip() == "v1.2.3", r.stdout)
shutil.rmtree(D / ".git")
r = subprocess.run([sys.executable, "-m", "stackshot.version", "--write"], cwd=D, capture_output=True, text=True, env=GITENV, timeout=60)
check("with git unable to say it exits 1 (deploy.sh turns that into a WARNING line)", r.returncode == 1 and r.stdout == "", (r.returncode, r.stdout, r.stderr))

# ---- 5. stackshot --version
code = ("import sys; from stackshot import paths; from pathlib import Path; paths.ROOT = Path(sys.argv[1]); "
        "from stackshot import cli; sys.exit(cli.main(['--version']))")
H = repo("cli"); h1 = commit(H); git(H, "tag", "v2.0.0"); V.write(H)
r = subprocess.run([sys.executable, "-c", code, str(H)], cwd=STACK, capture_output=True, text=True, env={**GITENV, "PYTHONPATH": STACK}, timeout=120)
check("--version prints `stackshot <version> (commit <12 hex>)`", r.returncode == 0 and r.stdout.strip() == f"stackshot v2.0.0 (commit {h1[:12]})", (r.returncode, r.stdout, r.stderr[-300:]))
(H / "stackshot" / "_version.txt").unlink()
r = subprocess.run([sys.executable, "-c", code, str(H)], cwd=STACK, capture_output=True, text=True, env={**GITENV, "PYTHONPATH": STACK}, timeout=120)
check("…with no version file it prints the commit alone", r.returncode == 0 and r.stdout.strip() == f"stackshot (commit {h1[:12]})", (r.returncode, r.stdout))
r = subprocess.run([sys.executable, os.path.join(STACK, "bin", "stackshot"), "--version"], cwd=STACK, capture_output=True, text=True, env=GITENV, timeout=120)
check("bin/stackshot --version of this checkout answers on one line, exit 0", r.returncode == 0 and re.fullmatch(r"stackshot( \S+)?( \(commit [0-9a-f]{12}\))?\n", r.stdout) is not None, (r.returncode, r.stdout, r.stderr[-300:]))
r = subprocess.run([sys.executable, os.path.join(STACK, "bin", "stackshot"), "--help"], cwd=STACK, capture_output=True, text=True, env=GITENV, timeout=120)
check("--help lists --version", r.returncode == 0 and "--version" in r.stdout, r.stdout[:300])

# ---- 6. the server: /healthz?format=json and serverInfo
toml = _instance.apply(_instance.base_toml())
toml = _instance.set_person(toml, "member-a")
for pat, rep in ((r'(?m)^board_url = "[^"]*"', f'board_url = "{BOARD}"'), (r'(?m)^base_url = "[^"]*"', f'base_url = "{BOARD}"')):
    toml, n = re.subn(pat, rep, toml); assert n == 1, pat
_env.write(tmp, toml)
for d in ("store/a", "fleet/a", "state/anchors", "brain/projects", "secrets", "touch"): (T / d).mkdir(parents=True)
logging.disable(logging.CRITICAL)
from stackshot.web import server
from stackshot.web.routes import board_pages as _bp
from starlette.testclient import TestClient
from fastmcp import Client, FastMCP

E = repo("served"); e1 = commit(E); git(E, "tag", "v3.1.4"); V.write(E)
_here = _bp._HERE
_bp._HERE = E
try:
    with TestClient(server.mcp.http_app(), base_url=BOARD) as c:
        hj = c.get("/healthz?format=json").json(); hj2 = c.get("/healthz.json").json(); plain = c.get("/healthz")
        check("/healthz?format=json carries version and commit", hj.get("version") == "v3.1.4" and hj.get("commit") == e1[:12], hj)
        check("/healthz.json says the same", hj2.get("version") == "v3.1.4" and hj2.get("commit") == e1[:12], hj2)
        check("the plain /healthz stays `ok` (units and deploy.sh read its first line)", plain.status_code == 200 and plain.text.splitlines()[0] == "ok" and "v3.1.4" not in plain.text, plain.text)
        e2 = commit(E)
        st = c.get("/healthz?format=json").json()
        check("a commit later the file is stale: version null, commit the new one (never a version of another commit)", st["version"] is None and st["commit"] == e2[:12], st)
        (E / "stackshot" / "_version.txt").unlink()
        check("no file: version null, the other fields unchanged", c.get("/healthz?format=json").json()["version"] is None and c.get("/healthz?format=json").json()["ok"] is True)
finally:
    _bp._HERE = _here

async def info(mcp):
    async with Client(mcp, mode="legacy") as cl:      # the initialize handshake, which the connectors use
        return cl.initialize_result.server_info
probe = asyncio.run(info(FastMCP("probe", version="v9.9.9-test")))
check("FastMCP(version=...) fills serverInfo.version (proved on the locked fastmcp, not assumed)", probe.name == "probe" and probe.version == "v9.9.9-test", probe)
real = asyncio.run(info(server.mcp))
check("the server's own initialize answer carries serverInfo.version: this checkout's version, or `unknown` when it has none", real.name == "stackshot" and real.version == (V.read() or "unknown"), real)
check("…and it is never fastmcp's own library version (the default when none is given)", real.version != __import__("fastmcp").__version__, real.version)

# ---- 7. deploy.sh and the puller read the same file
# the real deploy.sh in a throwaway checkout of its own origin, with stand-ins for systemd, curl, uv, install.sh and the config; they write what they are asked to one log
def put(root, rel, text):
    p = root / rel; p.parent.mkdir(parents=True, exist_ok=True); p.write_text(text); return p
LOG = T / "deploy.log"
W = repo("work")
for rel in ("deploy.sh", "units/scope.sh", "units/restart-map.toml", ".gitignore", *("stackshot/" + f for f in ("__init__.py", "paths.py", "core/__init__.py", "core/nowindow.py", "version.py"))):
    put(W, rel, pathlib.Path(STACK, rel).read_text(encoding="utf-8"))
put(W, "stackshot/core/config.py", 'import sys\ndef runner_process(): return "inline"\nif __name__ == "__main__" and sys.argv[1:] == ["get", "server.port"]: print(1)\n')
put(W, "install.sh", '#!/bin/sh\nprintf "install %s version=%s\\n" "$1" "$(cat stackshot/_version.txt 2>/dev/null)" >> "$DEPLOY_LOG"\n')
for f in ("deploy.sh", "install.sh"):
    (W / f).chmod(0o755)
bin_ = T / "stubs"
for name, body in (("systemctl", 'echo "systemctl $*" >> "$DEPLOY_LOG"\n'), ("curl", ""), ("uv", "")):
    put(bin_, name, "#!/bin/sh\n" + body + "exit 0\n").chmod(0o755)
git(W, "add", "-A"); git(W, "commit", "-q", "-m", "base")
Box = T / "box"; git(T, "clone", "-q", "--no-tags", str(W), str(Box)); git(Box, "config", "remote.origin.tagOpt", "--no-tags")      # only a fetch that asks for tags brings one
(T / "deployhome").mkdir()
DENV = {**{k: v for k, v in GITENV.items() if not k.startswith(("STACKSHOT_", "DEPLOY_"))}, "HOME": str(T / "deployhome"), "DEPLOY_LOG": str(LOG),
        "PATH": os.pathsep.join([str(bin_), os.path.dirname(sys.executable), os.environ["PATH"]])}
def deploy(n, tag=None):
    put(W, "stackshot/web/m.py", f"{n}\n"); git(W, "add", "-A"); git(W, "commit", "-q", "-m", f"server change {n}")
    if tag: git(W, "tag", tag)
    LOG.write_text("")
    r = subprocess.run(["bash", str(Box / "deploy.sh")], capture_output=True, text=True, env=DENV, timeout=120)
    return r, LOG.read_text().splitlines()
def at(log, start):
    return next((i for i, ln in enumerate(log) if ln.startswith(start)), -1)

r, log = deploy(1, tag="v9.0.0")
check("deploy.sh fetches with --tags", r.returncode == 0 and git(Box, "tag", "--list", "v9.0.0") == "v9.0.0", (r.returncode, r.stdout, r.stderr[-600:]))
i_units, i_restart = at(log, "install units "), at(log, "systemctl --user restart stackshot.service")
check("deploy.sh writes the version file after the checkout moves and before the units and the restarts", 0 <= i_units < i_restart and "version=v9.0.0-0-g" in log[i_units], (log, r.stdout))
(Box / "stackshot" / "_version.txt").unlink(); (Box / "stackshot" / "_version.txt").mkdir()      # a write that cannot succeed
r, log = deploy(2)
check("…and a failed write is a WARNING, not an exit", r.returncode == 0 and "WARNING: the version file was not written" in r.stderr and 0 <= at(log, "install units ") < at(log, "systemctl --user restart stackshot.service"), (r.returncode, r.stdout, r.stderr[-600:], log))

from stackshot.fleet import clients, puller
check("the puller reloads from version.py too", "stackshot/version.py" in puller._RELOAD_FILES, puller._RELOAD_FILES)

# its two fetches of origin, with git stood in: every call but the ones named here succeeds
def fetches(fn, answers):
    asked = []
    def fake(args, *a, **k):
        asked.append(args)
        return (answers.get(args[0], 0), "", "stopped here")
    with mock.patch.object(puller, "_git", fake), mock.patch.object(puller, "head", lambda: "a" * 12), mock.patch.object(puller, "_clean", lambda: ""), mock.patch.object(puller, "_take_repo", lambda repo, to: (False, "")):
        fn()
    return [a for a in asked if a[0] == "fetch"]
got = [fetches(lambda: puller._stranded("b" * 40), {"merge-base": 1, "fetch": 1}), fetches(lambda: puller._update_checkout("b" * 40), {"cat-file": 1, "fetch": 1})]
check("the puller's two fetches of origin bring tags", all(f == [["fetch", "--quiet", "--tags", "origin"]] for f in got), got)

# what the puller posts, and what the server keeps of it
V.write(E)
posted = []
def post(what, body, timeout=0):
    posted.append(body); return 500, {}
with mock.patch.object(puller, "CHECKOUT", str(E)), mock.patch.object(puller, "sessions", lambda *a: []), mock.patch.object(puller, "gbrain_version", lambda: ""), mock.patch.object(puller, "cli_version", lambda recs: ""), mock.patch.object(puller._client, "post", post), contextlib.redirect_stderr(io.StringIO()):
    puller.once(str(T / "registry"), None, 0, dry=True)
reported = posted[0]["facts"].get("stackshot_version") if posted else None
check("the puller's report names stackshot_version", reported == V.read(E) and reported.startswith("v3.1.4"), posted)
kept = clients.checkin("testbox", [], {"stackshot_version": "v3.1.4"})
shown = [json.loads(p.read_text()).get("stackshot_version") for p in clients.VIEW.glob("*/machine.json")]
check("…and the server keeps it", kept.get("stackshot_version") == "v3.1.4" and shown == ["v3.1.4"], (kept, shown))
check(".gitignore holds the version file", V.write(R) is not None and put(R, ".gitignore", pathlib.Path(STACK, ".gitignore").read_text()) and "stackshot/_version.txt" in git(R, "ls-files", "--others", "--ignored", "--exclude-standard").split())

print(f"{len(ran) - len(fails)}/{len(ran)} checks passed")
sys.exit(1 if fails else 0)
