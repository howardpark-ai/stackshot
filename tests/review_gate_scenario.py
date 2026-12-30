"""Scenario test for tools/review_gate.py, the second review release.sh asks for before it merges a change to code that decides who reads a member's data (CONTRIBUTING.md,
*A second review for code that reads members' data*). Offline and hermetic: a real git origin and checkout in a scratch folder, and a stand-in `gh` that answers with a fixture.

    tests/run-suite review_gate         -> exit 0 / 1"""
import json, os, pathlib, re, subprocess, sys

SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
sys.path.insert(0, SCR)
import _scratch

T = pathlib.Path(_scratch.mkdtemp(prefix="reviewgate-"))
GATE = os.path.join(STACK, "tools", "review_gate.py")
BOT, OWNER, STRANGER = ("Bot", 352082364), ("User", 73726398), ("User", 5)
ENV = {**{k: v for k, v in os.environ.items() if not k.startswith("GIT_")}, "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1", "GIT_AUTHOR_NAME": "t",
       "GIT_AUTHOR_EMAIL": "t@example.com", "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.com", "PATH": f"{T}/bin{os.pathsep}{os.environ.get('PATH', '')}", "RG_DIR": str(T), "STACKSHOT_CONFIG": str(T / "stackshot.toml")}
REPO = "example-owner/app"


def config(repos=(), extra=""):
    (T / "stackshot.toml").write_text(f'[paths]\nstate = "{T}/state"\nstore = "{T}/store"\nsecrets = "{T}/secrets"\nbrain = "{T}/brain"\n{extra}[review_verdicts]\nrepos = {json.dumps(list(repos))}\n')


config()

# A stand-in engine for the server's side: the gate, a config and a verdict record that answers by the contract of POST /client/review-verdicts. A repository with the switch on is judged through it.
STAND_IN_CONFIG = '''import os, tomllib

def _read():
    with open(os.environ["STACKSHOT_CONFIG"], "rb") as f:
        return tomllib.load(f)

def get(*keys, default=None):
    d = _read()
    for k in keys:
        if not isinstance(d, dict) or k not in d:
            return default
        d = d[k]
    return d

def release_deploy_ssh():
    return get("release", "deploy_ssh", default="")
'''
STAND_IN_RECORD = '''import json, os
from stackshot.core import config

def lookup(repo, *, pr=None, head="", patch_id="", required=False):
    with open(os.path.join(os.environ["RG_DIR"], "rows.json")) as f:
        rows = [r for r in json.load(f) if r["repo"] == repo.lower()]
    ids = {patch_id} if patch_id else {r["patch_id"] for r in rows if r["head"] == head and r["pr"] == pr}
    found = [r for r in rows if r["patch_id"] in ids]
    per = [{r["result"] for r in found if r["patch_id"] == i} for i in ids]
    word = next((w for w in ("FAIL", "UNCLEAR") if any(w in p for p in per)), "PASS" if per and all(p == {"PASS"} for p in per) else "")
    return {"on": repo.lower() in config.get("review_verdicts", "repos", default=[]), "verdict": word, "verdicts": [{k: r[k] for k in ("pr", "head", "base", "result", "run", "at") if k in r} for r in found]}
'''
for rel, text in (("stackshot/__init__.py", ""), ("stackshot/core/__init__.py", ""), ("stackshot/core/config.py", STAND_IN_CONFIG), ("stackshot/core/review_verdicts.py", STAND_IN_RECORD), ("tools/review_gate.py", pathlib.Path(GATE).read_text())):
    f = T / "engine" / rel; f.parent.mkdir(parents=True, exist_ok=True); f.write_text(text)
STAND_IN = str(T / "engine/tools/review_gate.py")
rows = []


def store():
    (T / "rows.json").write_text(json.dumps(rows))


store()

fails, ran = [], []


def check(name, cond, got=None):
    ran.append(name)
    if not cond:
        fails.append(name); print(f"FAIL {name}: {str(got)[:600]}")


def git(*a, cwd):
    return subprocess.run(["git", *a], cwd=cwd, env=ENV, capture_output=True, text=True, check=True).stdout.strip()


def commit(cwd, path, text, message):
    f = cwd / path; f.parent.mkdir(parents=True, exist_ok=True); f.write_text(text)
    git("add", "--", path, cwd=cwd); git("commit", "-q", "-m", message, cwd=cwd)
    return git("rev-parse", "HEAD", cwd=cwd)


(T / "bin").mkdir()
(T / "bin/gh").write_text('#!/bin/sh\n[ ! -f "$RG_DIR/gh-fails" ] || { echo "HTTP 502" >&2; exit 1; }\ncat "$RG_DIR/answer.json"\n'); (T / "bin/gh").chmod(0o755)
origin, work, co = T / "origin.git", T / "work", T / "checkout"
subprocess.run(["git", "init", "-q", "--bare", "--initial-branch=main", str(origin)], env=ENV, check=True)
subprocess.run(["git", "clone", "-q", str(origin), str(work)], env=ENV, check=True, capture_output=True)
git("checkout", "-q", "-B", "main", cwd=work)
commit(work, ".github/second-review-paths", "# the list\nstackshot/registry/\nstackshot/core/frontdoor_*.py\nrelease.sh   # the release\n.github/second-review-paths\n", "list")
commit(work, "stackshot/registry/store.py", "a = 1\nb = 2\nc = 3\n", "base")
commit(work, "docs/page.md", "words\n", "docs")
git("push", "-q", "origin", "main", cwd=work)
subprocess.run(["git", "clone", "-q", str(origin), str(co)], env=ENV, check=True, capture_output=True)


def branch(name, number, path, text):
    git("checkout", "-q", "-B", name, "main", cwd=work)
    head = commit(work, path, text, name)
    push(number, head)
    return head


def push(number, head):
    git("push", "-q", "-f", "origin", f"{head}:refs/pull/{number}/head", cwd=work)


def patch_id(head):
    d = subprocess.run(["git", "diff", "--full-index", f"main...{head}"], cwd=work, env=ENV, capture_output=True, check=True).stdout
    return subprocess.run(["git", "patch-id", "--verbatim"], input=d, env=ENV, capture_output=True, check=True).stdout.split()[0].decode()


def passing(head, word="PASS", pid=None):
    return f"verify: {word} patch-id={pid or patch_id(head)} head={head}\nnotes"


def gate(number, head, comments=(), author=BOT, broken=False, more=(), script=GATE):
    """(exit code, what it said) of the gate for the PR, with `comments` = ((author, body), ...) oldest first."""
    node = lambda a: {"__typename": a[0], "databaseId": a[1]}
    nodes = [{"databaseId": i, "createdAt": f"2030-01-01T00:00:{i:02d}Z", "body": body, "author": node(a)} for i, (a, body) in enumerate(comments)]
    (T / "answer.json").write_text(json.dumps({"data": {"repository": {"pullRequest": {"author": node(author), "comments": {"nodes": nodes}}}}}))
    (T / "gh-fails").unlink(missing_ok=True)
    if broken:
        (T / "gh-fails").write_text("")
    r = subprocess.run([sys.executable, script, str(number), head, "example-owner/app", *more], cwd=co, env=ENV, capture_output=True, text=True, timeout=120)
    return r.returncode, (r.stdout + r.stderr).strip()


plain = branch("plain", 1, "docs/page.md", "other words\n")
rc, said = gate(1, plain, broken=True)
check("a diff with no listed path passes, and no comment is read", rc == 0 and "no sensitive path" in said, (rc, said))

head = branch("registry", 2, "stackshot/registry/store.py", "a = 9\nb = 2\nc = 3\n")
rc, said = gate(2, head)
check("a listed folder with no verdict is refused, naming the path and what is wanted", rc == 1 and "stackshot/registry/store.py" in said and "no verify comment" in said and "verify: PASS patch-id=" in said, (rc, said))
for label, path, number in (("a glob", "stackshot/core/frontdoor_x.py", 3), ("a file", "release.sh", 4), ("the list itself", ".github/second-review-paths", 5)):
    h = branch(f"b{number}", number, path, "# changed\n")
    rc, said = gate(number, h)
    check(f"{label} on main's list is sensitive", rc == 1 and path in said, (rc, said))
git("checkout", "-q", "-B", "move", "main", cwd=work); git("mv", "stackshot/registry/store.py", "stackshot/moved.py", cwd=work); git("commit", "-q", "-m", "move", cwd=work)
moved = git("rev-parse", "HEAD", cwd=work); push(6, moved)
rc, said = gate(6, moved)
check("a file moved off the list is still seen", rc == 1 and "stackshot/registry/store.py" in said, (rc, said))

for word in ("PASS", "PASS+NOTES"):
    rc, said = gate(2, head, [(BOT, passing(head, word))])
    check(f"{word} for this diff releases it", rc == 0 and "stands" in said, (rc, said))
rc, said = gate(2, head, [(OWNER, passing(head))])
check("the owner's verdict on the bot's PR counts", rc == 0, (rc, said))
rc, said = gate(2, head, [(STRANGER, passing(head))])
check("a stranger's PASS does not count", rc == 1 and "no verify comment" in said, (rc, said))
rc, said = gate(2, head, [(OWNER, passing(head))], author=OWNER)
check("the author's own PASS does not count", rc == 1 and "no verify comment" in said, (rc, said))
rc, said = gate(2, head, [(BOT, passing(head)), (BOT, f"verify: FAIL patch-id={patch_id(head)} head={head}")])
check("a later FAIL wins over an earlier PASS", rc == 1 and "FAIL" in said, (rc, said))
rc, said = gate(2, head, [(BOT, "verify: PASS looks fine")])
check("a PASS with no patch id is not a verdict", rc == 1 and "exact PASS form" in said, (rc, said))
rc, said = gate(2, head, [(BOT, passing(head, pid="0" * 40))])
check("a PASS for another diff is refused", rc == 1 and "another diff" in said, (rc, said))
rc, said = gate(2, head, broken=True)
check("comments that cannot be read refuse", rc == 1 and "502" in said, (rc, said))

# a clean merge of main keeps the verdict; a new commit does not
git("checkout", "-q", "main", cwd=work); commit(work, "stackshot/registry/store.py", "a = 1\nb = 2\nc = 30\nd = 4\n", "main moves"); git("push", "-q", "origin", "main", cwd=work)
git("checkout", "-q", "-B", "clean", head, cwd=work)
verdict_before = passing(head)
git("merge", "-q", "--no-edit", "main", cwd=work)
merged = git("rev-parse", "HEAD", cwd=work); push(2, merged)
rc, said = gate(2, merged, [(BOT, verdict_before)])
check("a head that only merged main in cleanly keeps the verdict", rc == 0, (rc, said))
extra = commit(work, "stackshot/registry/store.py", (work / "stackshot/registry/store.py").read_text() + "e = 5\n", "one more"); push(2, extra)
rc, said = gate(2, extra, [(BOT, verdict_before)])
check("a commit of its own after the verdict needs a new one", rc == 1 and "another diff" in said, (rc, said))
rc, said = gate(2, extra, [(BOT, passing(head, pid="0" * 40).replace(head, "1" * 40))])
check("a verdict whose head is not in the checkout reads as another diff", rc == 1 and "another diff" in said, (rc, said))

# several gates at once after main advanced: their fetches race on the remote-tracking ref
refused = []
for n in range(6):
    git("checkout", "-q", "main", cwd=work); commit(work, "docs/page.md", f"round {n}\n", f"round {n}"); git("push", "-q", "origin", "main", cwd=work)
    runs = [subprocess.Popen([sys.executable, GATE, "1", plain, "example-owner/app"], cwd=co, env=ENV, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True) for _ in range(4)]
    for p in runs:
        out = p.communicate(timeout=120)[0]
        if p.returncode != 0:
            refused.append(out.strip())
check("gates run at the same time after main moved all pass", not refused, refused)

rc, said = gate(99, head)
check("a PR whose head cannot be fetched is refused", rc == 1, (rc, said))

# ---- [review_verdicts] repos names the repository: the server's PASS is needed too, bound to the PR, the head, its patch id and an unmoved base
git("checkout", "-q", "main", cwd=work)


def gate_on(number, head, *a, more=(), **kw):
    return gate(number, head, *a, script=STAND_IN, more=["--server", *more], **kw)


def tip():
    return git("rev-parse", "main", cwd=work)


def fresh(name, number, path, text):
    return branch(name, number, path, text)


def pid_of(at, base="main"):
    d = subprocess.run(["git", "diff", "--full-index", f"{base}...{at}"], cwd=work, env=ENV, capture_output=True, check=True).stdout
    return subprocess.run(["git", "patch-id", "--verbatim"], input=d, env=ENV, capture_output=True, check=True).stdout.split()[0].decode()


def record(number, at, result="PASS", run=1, base=None, pid=None):
    rows.append({"repo": REPO, "pr": number, "head": at, "base": base or tip(), "patch_id": pid or pid_of(at), "result": result, "run": run, "at": len(rows)})
    store()


def merge_main(name, number):
    git("checkout", "-q", name, cwd=work); git("merge", "-q", "--no-edit", "main", cwd=work)
    at = git("rev-parse", "HEAD", cwd=work); push(number, at)
    return at


def advance(path, text):
    git("checkout", "-q", "main", cwd=work); commit(work, path, text, "main moves"); git("push", "-q", "origin", "main", cwd=work)


h = fresh("v20", 20, "docs/v20.md", "v20\n")
config([])
rc, said = gate_on(20, h)
check("off: a repository that is not listed is judged as before, with no verdict on the server", rc == 0 and said.endswith("no sensitive path is changed"), (rc, said))
config([REPO])
rc, said = gate_on(20, h, [(BOT, passing(h))])
check("on: no verdict refuses and alarms (exit 3), whatever the comments say", rc == 3 and "holds no PASS" in said, (rc, said))
record(20, h)
rc, said = gate_on(20, h)
check("on: a PASS for this PR, head and diff releases it", rc == 0 and "server's PASS stands" in said, (rc, said))
rc, said = gate_on(21, h)
check("on: the same PASS does not release another PR number", rc != 0, (rc, said))
push(21, h)
rc, said = gate_on(21, h)
check("on: nor the same head pushed as another PR", rc == 3 and "holds no PASS" in said, (rc, said))
for word in ("FAIL", "UNCLEAR"):
    n = 22 if word == "FAIL" else 23
    x = fresh(f"v{n}", n, f"docs/v{n}.md", word + "\n")
    record(n, x); record(n, x, word, run=2)
    rc, said = gate_on(n, x)
    check(f"on: a {word} beats a PASS and refuses", rc == 1 and word in said, (rc, said))
x = fresh("v24", 24, "docs/v24.md", "w\n")
record(24, x, pid="1" * 40)
rc, said = gate_on(24, x)
check("on: a PASS whose patch id is not the diff's refuses", rc == 3, (rc, said))
record(99, x)      # another PR's PASS for the same diff does not lend its binding
rc, said = gate_on(24, x)
check("on: a patch id passed for another PR does not bind this head", rc == 3, (rc, said))

h = fresh("v25", 25, "stackshot/registry/v25.py", "a\n")
record(25, h)
rc, said = gate_on(25, h, [(BOT, passing(h))])
check("on: a sensitive path with run 1 alone is refused", rc == 3 and "runs 1 and 2" in said, (rc, said))
record(25, h, run=2)
rc, said = gate_on(25, h)
check("on: with both runs the comment's PASS is still wanted, as before", rc == 1 and "no verify comment" in said, (rc, said))
rc, said = gate_on(25, h, [(BOT, passing(h))])
check("on: runs 1 and 2 and the comment release a sensitive path", rc == 0, (rc, said))

h = fresh("v26", 26, "docs/v26.md", "one\ntwo\nthree\nfour\nfive\nsix\nseven\neight\n")
record(26, h)
advance("docs/elsewhere.md", "x\n")
at = merge_main("v26", 26)
rc, said = gate_on(26, at)
check("on: the PASS carries over a clean merge of main that left the PR's files alone", rc == 0, (rc, said))
more = commit(work, "docs/v26b.md", "y\n", "one more"); push(26, more)
rc, said = gate_on(26, more)
check("on: a commit of its own after the PASS needs a new one", rc == 3 and "holds no PASS" in said, (rc, said))
advance("docs/f27.md", "1\n2\n3\n4\n5\n6\n7\n8\n9\n")
h = fresh("v27", 27, "docs/f27.md", "one\n2\n3\n4\n5\n6\n7\n8\n9\n")
record(27, h)
advance("docs/f27.md", "1\n2\n3\n4\n5\n6\n7\n8\nnine\n")
rc, said = gate_on(27, h)
check("on: main changed the PR's file since the base: a new verdict is needed", rc == 3 and "main has changed" in said, (rc, said))
rc, said = gate_on(27, merge_main("v27", 27))
check("on: merging that change in cleanly does not carry the PASS over", rc == 3, (rc, said))
h = fresh("v28", 28, "docs/v28.md", "z\n")
record(28, h, base=h)
rc, said = gate_on(28, h)
check("on: a base that is not on main refuses", rc == 3, (rc, said))

# merged already: judged on the merge commit against its first parent
h = fresh("v29", 29, "docs/v29.md", "m\n")
before = tip()
git("checkout", "-q", "main", cwd=work); git("merge", "-q", "--no-ff", "--no-edit", h, cwd=work); git("push", "-q", "origin", "main", cwd=work)
merged_at = tip()
rc, said = gate_on(29, h, more=["--merged", merged_at])
check("on: a merged PR with no verdict is refused before its deploy", rc == 3 and "holds no PASS" in said, (rc, said))
record(29, h, base=before, pid=pid_of(h, before))
rc, said = gate_on(29, h, more=["--merged", merged_at])
check("on: a merged PR with a PASS is released", rc == 0 and "merged change" in said, (rc, said))
rc, said = gate_on(29, h, more=["--merged", "head:" + h])
check("on: a merged PR with no known merge commit is refused", rc == 3, (rc, said))
config([])
rc, said = gate_on(29, h, more=["--merged", "head:" + h])
check("off: a merged PR is asked nothing", rc == 0 and said == "", (rc, said))
rc, said = gate_on(29, "", more=["--merged", merged_at])
check("off: nor is one whose head is not known", rc == 0 and said == "", (rc, said))
rc, said = gate_on(1, plain, more=["--other"])
check("off: another repository is asked nothing", rc == 0 and said == "", (rc, said))
config([REPO])
h = fresh("v30", 30, "docs/v30.md", "o\n")
rc, said = gate_on(30, h, more=["--other"])
check("on: another repository that is listed needs the server's PASS", rc == 3, (rc, said))
record(30, h)
rc, said = gate_on(30, h, more=["--other"])
check("on: and is released on it, no comment asked", rc == 0, (rc, said))

# without --server ([release] review_verdicts off) the server is never asked, listed or not
rc, said = gate(30, h, script=STAND_IN)
check("no --server: a listed repository is judged as before", rc == 0 and said.endswith("no sensitive path is changed"), (rc, said))

# rows are bound to their pull request and head
h = fresh("v31", 31, "docs/v31.md", "p\n")
record(31, h)
for key in ("pr", "head"):
    kept = rows[-1].pop(key); store()
    (T / "engine/stackshot/core/review_verdicts.py").write_text(STAND_IN_RECORD.replace('ids = {patch_id} if patch_id else {r["patch_id"] for r in rows if r["head"] == head and r["pr"] == pr}', 'ids = {patch_id} if patch_id else {rows[-1]["patch_id"]}'))
    rc, said = gate_on(31, h)
    check(f"on: a row with no {key} is refused", rc == 3 and "could not be read" in said, (rc, said))
    rows[-1][key] = kept; store()
for key, other in (("pr", 99), ("head", "1" * 40)):
    kept = rows[-1][key]; rows[-1][key] = other; store()
    rc, said = gate_on(31, h)
    check(f"on: a row that names another {key} does not count", rc == 3 and "holds no PASS" in said, (rc, said))
    rows[-1][key] = kept; store()
(T / "engine/stackshot/core/review_verdicts.py").write_text(STAND_IN_RECORD)
rc, said = gate_on(31, h)
check("on: the same row, whole, releases", rc == 0, (rc, said))

# merged already, the PASS carried over a clean merge of main
h = fresh("v32", 32, "docs/v32.md", "q\n")
record(32, h)
advance("docs/e32.md", "x\n")
at = merge_main("v32", 32)
before = tip()
git("checkout", "-q", "main", cwd=work); git("merge", "-q", "--no-ff", "--no-edit", at, cwd=work); git("push", "-q", "origin", "main", cwd=work)
rc, said = gate_on(32, at, more=["--merged", tip()])
check("on: a merged PR whose PASS was carried over a merge of main is still found", rc == 0 and "merged change" in said, (rc, said))
# ...but a side branch merged into the head is no merge of main, even though main holds it once the PR is merged
h = fresh("v33", 33, "docs/v33.md", "r\n")
record(33, h)
git("checkout", "-q", "-B", "side33", "main", cwd=work); side = commit(work, "docs/side33.md", "unreviewed\n", "side")
git("checkout", "-q", "v33", cwd=work); git("merge", "-q", "--no-edit", side, cwd=work)
at = git("rev-parse", "HEAD", cwd=work); push(33, at)
git("checkout", "-q", "main", cwd=work); git("merge", "-q", "--no-ff", "--no-edit", at, cwd=work); git("push", "-q", "origin", "main", cwd=work)
rc, said = gate_on(33, at, more=["--merged", tip()])
check("on: a merged PR that pulled in a side branch after its PASS is refused", rc == 3, (rc, said))

# outage, a malformed answer, a missing command: each refuses and alarms
config([REPO], extra='[release]\ndeploy_ssh = "server.invalid"\n')


def ssh(body):
    (T / "bin/ssh").write_text("#!/bin/sh\n" + body + "\n"); (T / "bin/ssh").chmod(0o755)


ssh('echo "$*" >> "$RG_DIR/ssh.log"; exit 255')
rc, said = gate_on(30, h)
check("an unreachable server refuses and alarms", rc == 3 and "could not be read" in said, (rc, said))
asked = (T / "ssh.log").read_text()
check("with deploy_ssh the server is asked, there, for its own answer", "server.invalid cd ~/stackshot && " in asked and "review_gate.py --answer --here on " + REPO in asked, asked)
for label, reply in (("a malformed answer", """case "$*" in *" on "*) echo '{"on": true}';; *) echo '{"on": true, "verdict": "PASS", "verdicts": "yes"}';; esac"""),
                     ("an answer that is not JSON", "echo nonsense"), ("an answer with no switch in it", "echo '{}'")):
    ssh(reply)
    rc, said = gate_on(30, h)
    check(f"{label} refuses and alarms", rc == 3, (rc, said))
ssh("""echo '{"on": false}'""")
rc, said = gate_on(30, h, more=["--other"])
check("the switch is the server's: it says off, so nothing is asked though this box's file lists the repository", rc == 0 and said == "", (rc, said))
config([REPO])
(T / "engine/stackshot/core/review_verdicts.py").unlink()
rc, said = gate_on(30, h)
check("on: an engine with no verdict record to ask refuses and alarms", rc == 3, (rc, said))
config([])
rc, said = gate_on(1, plain)
check("off: an engine with no verdict record releases as before", rc == 0, (rc, said))
rc, said = gate(1, plain)
check("off: the checkout's own gate reads its own config and releases as before", rc == 0, (rc, said))
config([REPO])
rc, said = gate(1, plain, more=["--server"])
check("on: the checkout's own gate refuses a head with no verdict", rc == 3, (rc, said))
(T / "stackshot.toml").write_text('[review_verdicts]\nrepos = "everything"\n')
rc, said = gate_on(1, plain)
check("a repos setting that is no list refuses and alarms", rc == 3, (rc, said))
config([])

# the list in the repository: it names the gate's own files, and every entry names a tracked file
entries = [e for e in (ln.split("#", 1)[0].strip() for ln in pathlib.Path(STACK, ".github/second-review-paths").read_text().splitlines()) if e]
sys.path.insert(0, os.path.join(STACK, "tools"))
import review_gate
tracked = subprocess.run(["git", "ls-files", "-z"], cwd=STACK, capture_output=True, text=True).stdout.split("\0")
if len(tracked) > 1:
    stale = [e for e in entries if e != "stackshot/web/u[!i]*.py" and not any(review_gate.listed(f, [e]) for f in tracked)]      # that one waits for a file named u...: no web file is yet
    check("every entry of the list names a tracked file", not stale, stale)
for f in ("tools/review_gate.py", ".github/second-review-paths", "release.sh", "tools/deploy_timer.py", "tools/deploy_unit.py", "tools/live_check.py", "stackshot/core/board_create.py", "stackshot/registry/store.py", "stackshot/frontdoor/provider.py", ".github/workflows/tests.yml",
          "tests/review_gate_scenario.py", "tests/all_boards_scenario.py",
          "stackshot/web/auth/oauth.py", "stackshot/web/app.py", "stackshot/web/middleware.py", "stackshot/web/door_guard.py", "stackshot/web/all_boards.py", "stackshot/web/search_json.py", "stackshot/web/routes/door_home.py",
          "stackshot/web/tools/invite.py", "stackshot/web/routes/door_verify.py", "stackshot/web/routes/search_json.py", "stackshot/web/routes/my_boards.py", "stackshot/web/routes/door_owns.py",
          "stackshot/web/app_root_session.py", "stackshot/web/sala_owner.py", "stackshot/web/routes/sessions_proxy.py",
          "stackshot/web/ui/render_panel.py", "stackshot/web/ui/render_chrome.py",
          "vm/create.py", "vm/keys.py", "stackshot/service/vm_github.py", "stackshot/service/vm_held.py", "stackshot/service/vm_reads.py"):
    check(f"the list covers {f}", review_gate.listed(f, entries), entries)
# a web file that does not exist yet is listed too, whatever it is named and wherever it sits, so the next access check needs no edit of the list
for f in ("new.py", "upload.py", "ui_session.py", "auth/new.py", "routes/new.py", "tools/new.py", "newfolder/new.py"):
    check(f"the list covers a new stackshot/web/{f}", review_gate.listed("stackshot/web/" + f, entries), entries)
if len(tracked) > 1:
    out = [f for f in tracked if f.startswith("stackshot/web/") and f.endswith(".py") and not f.startswith("stackshot/web/ui/") and not review_gate.listed(f, entries)]
    check("every web .py file outside ui/ is listed", not out, out)
for f in ("stackshot/web/ui/render.py", "tests/all_boards_check.py"):
    check(f"the list leaves out {f}", not review_gate.listed(f, entries), entries)

print(f"{len(ran) - len(fails)}/{len(ran)} checks passed")
sys.exit(1 if fails else 0)
