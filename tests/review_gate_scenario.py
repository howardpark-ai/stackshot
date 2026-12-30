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
       "GIT_AUTHOR_EMAIL": "t@example.com", "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.com", "PATH": f"{T}/bin{os.pathsep}{os.environ.get('PATH', '')}", "RG_DIR": str(T)}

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


def gate(number, head, comments=(), author=BOT, broken=False):
    """(exit code, what it said) of the gate for the PR, with `comments` = ((author, body), ...) oldest first."""
    node = lambda a: {"__typename": a[0], "databaseId": a[1]}
    nodes = [{"databaseId": i, "createdAt": f"2030-01-01T00:00:{i:02d}Z", "body": body, "author": node(a)} for i, (a, body) in enumerate(comments)]
    (T / "answer.json").write_text(json.dumps({"data": {"repository": {"pullRequest": {"author": node(author), "comments": {"nodes": nodes}}}}}))
    (T / "gh-fails").unlink(missing_ok=True)
    if broken:
        (T / "gh-fails").write_text("")
    r = subprocess.run([sys.executable, GATE, str(number), head, "example-owner/app"], cwd=co, env=ENV, capture_output=True, text=True, timeout=120)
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
