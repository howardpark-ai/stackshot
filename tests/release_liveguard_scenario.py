"""tools/live_guard.py: after a release of a fast-lane change, the live page is read for the changed copy or color, and a revert
pull request is opened when it does not show. Nothing here reaches a real site or GitHub: the live page is a local HTTP server,
GitHub is a bare repository plus a stand-in `gh`.

Covers: a change that shows opens nothing; a missing color and a missing text each open exactly one revert PR (its branch undoes the
merge, its body ends `Release: auto`, main is not moved); a color that is no color counts as missing; an unreachable page, a refused
sign-in and a server that does not run the merge yet open nothing and say so; a second run opens nothing new; a revert that fails the
check opens no revert of itself; a change that is not fast-lane, docs only, not on the pages read, or changed again since is left
alone; a dry run writes nothing; the cookie is sent and never printed; release.sh calls the guard after each live check.

    tests/run-suite release_liveguard        -> exit 0 / 1"""
import http.server, json, os, pathlib, re, shutil, socket, subprocess, sys, threading

SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
sys.path.insert(0, SCR)
import _scratch

GUARD = os.path.join(STACK, "tools", "live_guard.py")
THEME = "stackshot/core/theme.css"
CATALOG = "stackshot/web/i18n_catalog.json"
SECRET = "stackshot_ui=not-a-real-value-0123"

ran, fails = [], []


def check(name, cond, got=""):
    ran.append(name)
    if not cond:
        fails.append(name)
        print(f"FAIL {name}: {str(got)[:1500]}")


tmp = pathlib.Path(_scratch.mkdtemp(prefix="liveguard-"))
HOME = tmp / "home"; HOME.mkdir()
BIN = tmp / "bin"; BIN.mkdir()
GH_STATE = tmp / "gh.json"

(BIN / "gh").write_text('''#!/usr/bin/env python3
import json, os, sys
p = os.environ["FAKE_GH_STATE"]
s = json.load(open(p))
a = sys.argv[1:]
def opt(n): return a[a.index(n) + 1]
if s.get("down"):
    sys.exit("gh: cannot reach the host")
if a[:2] == ["pr", "list"]:
    print(json.dumps([{"number": x["number"], "url": x["url"]} for x in s["prs"] if x["head"] == opt("--head")]))
elif a[:2] == ["pr", "create"]:
    n = 100 + len(s["prs"])
    s["prs"].append({"number": n, "url": f"https://github.test/demo/app/pull/{n}", "head": opt("--head"), "base": opt("--base"),
                     "title": opt("--title"), "body": open(opt("--body-file")).read(), "repo": opt("--repo")})
    json.dump(s, open(p, "w"))
    print(f"https://github.test/demo/app/pull/{n}")
else:
    sys.exit("fake gh: unexpected call: " + " ".join(a))
''')
(BIN / "gh").chmod(0o755)

ENV = {k: v for k, v in os.environ.items() if not k.startswith(("COVERAGE_", "RELEASE_", "STACKSHOT_", "GIT_"))}
ENV.update(HOME=str(HOME), PATH=f"{BIN}:{os.environ['PATH']}", FAKE_GH_STATE=str(GH_STATE), GIT_CONFIG_GLOBAL="/dev/null", GIT_CONFIG_NOSYSTEM="1",
           GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@example.com", GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@example.com")


def git(repo, *args):
    r = subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, env=ENV)
    if r.returncode != 0:
        raise RuntimeError(f"git {' '.join(args)}: {r.stderr}")
    return r.stdout.strip()


BASE_THEME = "/* colors */\n:root{--bg:#fafaf8;--acc:#ad4608}\n:root[data-theme=dark]{--bg:#161617;--acc:#f0a06a}\n"
BASE_COPY = {"home.title": "Everything waiting on you today", "home.empty": "Nothing is waiting here yet", "rare.note": "Shown only in a corner nobody opens",
             "count.open": "There are {n} open things to look at"}


class World:
    """One release checkout, its bare "GitHub" remote, and what the fake gh holds."""
    n = 0

    def __init__(self):
        World.n += 1
        self.root = tmp / f"w{World.n}"; self.root.mkdir()
        self.bare = self.root / "remote.git"; self.repo = self.root / "checkout"
        subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(self.bare)], check=True, env=ENV)
        subprocess.run(["git", "init", "-q", "-b", "main", str(self.repo)], check=True, env=ENV)
        git(self.repo, "remote", "add", "origin", str(self.bare))
        self.write({THEME: BASE_THEME, CATALOG: json.dumps(BASE_COPY, indent=1) + "\n", "docs/a.md": "# a\n", "app.py": "x = 1\n"})
        git(self.repo, "add", "-A"); git(self.repo, "commit", "-qm", "base"); git(self.repo, "push", "-q", "origin", "main")
        GH_STATE.write_text(json.dumps({"prs": []}))

    def write(self, files):
        for path, text in files.items():
            f = self.repo / path; f.parent.mkdir(parents=True, exist_ok=True); f.write_text(text, encoding="utf-8")

    def merge(self, files, pr, branch=None, subject="feat: a small change"):
        """a pull request merged the way the merge queue does it: a merge commit on main"""
        branch = branch or f"feat/change-{pr}"
        git(self.repo, "checkout", "-q", "-b", branch)
        self.write(files)
        git(self.repo, "add", "-A"); git(self.repo, "commit", "-qm", subject)
        git(self.repo, "checkout", "-q", "main")
        git(self.repo, "merge", "-q", "--no-ff", "-m", f"Merge pull request #{pr} from demo/{branch}", branch)
        git(self.repo, "push", "-q", "origin", "main")
        return git(self.repo, "rev-parse", "HEAD")

    def at(self, rev, path):
        return git(self.repo, "show", f"{rev}:{path}") + "\n"

    def prs(self):
        return json.loads(GH_STATE.read_text())["prs"]

    def branches(self):
        return sorted(git(self.bare, "for-each-ref", "--format=%(refname:short)", "refs/heads").split())


class Site:
    """The live board: /healthz?format=json at the root, signed-in pages that inline the theme and show some of the copy."""

    def __init__(self):
        self.mode, self.theme, self.copy, self.running, self.cookies, self.paths = "ok", BASE_THEME, dict(BASE_COPY), "", [], []
        site = self

        class H(http.server.BaseHTTPRequestHandler):
            def log_message(self, *a): pass

            def send(self, status, body, ctype="text/html; charset=utf-8", extra=()):
                data = body.encode()
                self.send_response(status); self.send_header("Content-Type", ctype); self.send_header("Content-Length", str(len(data)))
                for k, v in extra: self.send_header(k, v)
                self.end_headers(); self.wfile.write(data)

            def do_GET(self):
                site.paths.append(self.path)
                if self.path.startswith("/healthz"):
                    return self.send(200, json.dumps({"ok": True, "running_commit": site.running[:7]}), "application/json")
                site.cookies.append(self.headers.get("Cookie"))
                if site.mode == "login":
                    return self.send(302, "", extra=[("Location", "/ui/login")])
                if site.mode == "forbidden":
                    return self.send(403, "this render cookie has expired")
                if site.mode == "broken":
                    return self.send(502, "bad gateway")
                shown = "".join(f"<p>{site.copy[k].replace('{n}', '3').replace('&', '&amp;').replace(chr(39), '&#x27;')}</p>"
                                for k in site.copy if not k.startswith("rare."))
                self.send(200, f"<!doctype html><html lang=en><head><style>\n{site.theme}\nbody{{margin:0}}</style></head><body>{shown}</body></html>")

        self.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}"

    def serves(self, world, rev, running=None):
        """the server restarted at `running` (default: rev) and shows rev's theme and copy"""
        self.mode, self.theme, self.copy, self.running = "ok", world.at(rev, THEME), json.loads(world.at(rev, CATALOG)), running or rev


cookie_file = tmp / "render-cookie"; cookie_file.write_text(SECRET + "\n")


def guard(world, merge, pr, url, *extra):
    r = subprocess.run([sys.executable, "-I", GUARD, "--pr", str(pr), "--merge", merge, "--repo-dir", str(world.repo), "--repo", "demo/app", "--url", url,
                        "--cookie", str(cookie_file), "--retry-seconds", "0", *extra], capture_output=True, text=True, env=ENV, timeout=120)
    return r.returncode, r.stdout + r.stderr


def theme_with(old, new):
    return {THEME: BASE_THEME.replace(old, new)}


def copy_with(**changes):
    return {CATALOG: json.dumps({**BASE_COPY, **{k.replace("_", ".", 1): v for k, v in changes.items()}}, indent=1) + "\n"}


site = Site()
try:
    # ---- a change that shows: no revert
    w = World()
    m = w.merge(theme_with("--acc:#ad4608", "--acc:#1155cc"), 7)
    site.serves(w, m); site.cookies.clear()
    rc, out = guard(w, m, 7, site.url)
    check("color on the page: exit 0, passed, no pull request, no new branch", rc == 0 and "passed" in out and w.prs() == [] and w.branches() == ["main"], (rc, out, w.prs(), w.branches()))
    check("the pages are read with the cookie from the file", SECRET in site.cookies, site.cookies)
    check("the cookie's value is never printed", "not-a-real-value" not in out, out)

    w = World()
    m = w.merge(copy_with(home_title="Today's list & what needs you"), 8)
    site.serves(w, m)
    rc, out = guard(w, m, 8, site.url)
    check("text on the page (escaped in the HTML): passed, no pull request", rc == 0 and "passed" in out and w.prs() == [], (rc, out))

    w = World()
    m = w.merge(copy_with(count_open="You have {n} things still open"), 9)
    site.serves(w, m)
    rc, out = guard(w, m, 9, site.url)
    check("text with a placeholder: its fixed words are found, passed", rc == 0 and "passed" in out and w.prs() == [], (rc, out))

    # ---- a color that does not show: exactly one revert pull request
    w = World()
    base = git(w.repo, "rev-parse", "HEAD")
    m = w.merge(theme_with("--acc:#ad4608", "--acc:#1155cc"), 11)
    site.serves(w, base, running=m)          # the server restarted, and the page still has the old color
    rc, out = guard(w, m, 11, site.url)
    prs = w.prs()
    check("color missing: exit 10 and exactly one pull request", rc == 10 and len(prs) == 1, (rc, out, prs))
    if prs:
        p = prs[0]
        check("the pull request goes from fix/revert-pr-11 into main of this repository", (p["head"], p["base"], p["repo"]) == ("fix/revert-pr-11", "main", "demo/app"), p)
        check("its title names the pull request it undoes", p["title"] == "revert: PR #11 failed the live check", p["title"])
        check("its body ends with the line Release: auto, and has no other Release: line",
              p["body"].rstrip().split("\n")[-1] == "Release: auto" and len(re.findall(r"(?m)^Release:", p["body"])) == 1, p["body"])
        check("its body names what did not show", "--acc" in p["body"], p["body"])
        check("the branch is on the remote and undoes the merge exactly",
              "fix/revert-pr-11" in w.branches() and git(w.bare, "diff", base, "fix/revert-pr-11") == "", w.branches())
        check("main is not moved: nothing is merged", git(w.bare, "rev-parse", "main") == m, git(w.bare, "log", "--oneline", "main"))
        msg = git(w.bare, "log", "-1", "--format=%B", "fix/revert-pr-11")
        check("the revert commit's message does not repeat the old branch name or owner", msg.startswith("revert: PR #11 failed the live check") and "demo/" not in msg, msg)
        check("the temporary worktree is gone", len(git(w.repo, "worktree", "list").split("\n")) == 1, git(w.repo, "worktree", "list"))
    check("the failure is logged with what was missing", "FAILED" in out and "--acc" in out, out)

    # ---- a second run opens nothing new
    rc, out = guard(w, m, 11, site.url)
    check("repeat run: still one pull request, and it says so", rc == 0 and len(w.prs()) == 1 and "already" in out, (rc, out, w.prs()))

    # ---- the revert itself fails the check: no revert of the revert
    git(w.repo, "fetch", "-q", "origin")
    git(w.repo, "merge", "-q", "--no-ff", "-m", "Merge pull request #12 from demo/fix/revert-pr-11", "origin/fix/revert-pr-11")
    git(w.repo, "push", "-q", "origin", "main")
    rm = git(w.repo, "rev-parse", "HEAD")
    site.serves(w, m, running=rm)            # the revert is deployed, and the page still has the color it took back
    rc, out = guard(w, rm, 12, site.url)
    check("a revert that fails the check: exit 11, no second pull request", rc == 11 and len(w.prs()) == 1 and "no revert of a revert" in out, (rc, out, w.prs()))
    check("no revert-of-the-revert branch either", "fix/revert-pr-12" not in w.branches(), w.branches())

    # ---- a text that does not show
    w = World()
    base = git(w.repo, "rev-parse", "HEAD")
    m = w.merge(copy_with(home_empty="All caught up for now"), 13)
    site.serves(w, base, running=m)
    rc, out = guard(w, m, 13, site.url)
    check("text missing (the old text is still shown): exactly one pull request that names the key", rc == 10 and len(w.prs()) == 1 and "home.empty" in w.prs()[0]["body"], (rc, out, w.prs()))

    # ---- a color value that no browser reads
    w = World()
    m = w.merge(theme_with("--acc:#f0a06a}", "--acc:#f0a06a;--probe:#12345}"), 14)
    site.serves(w, m)
    rc, out = guard(w, m, 14, site.url)
    check("a color that is not a color: counted as missing, one pull request", rc == 10 and len(w.prs()) == 1 and "--probe" in out, (rc, out, w.prs()))

    # ---- the check cannot run: no revert, and the log says so
    w = World()
    base = git(w.repo, "rev-parse", "HEAD")
    m = w.merge(theme_with("--acc:#ad4608", "--acc:#1155cc"), 15)
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0)); dead = f"http://127.0.0.1:{s.getsockname()[1]}"
    rc, out = guard(w, m, 15, dead)
    check("unreachable page: exit 12, no pull request, says it could not check", rc == 12 and w.prs() == [] and "could not check" in out, (rc, out))
    for mode, label in (("login", "sent to the sign-in page"), ("forbidden", "cookie refused"), ("broken", "a 502")):
        site.serves(w, base, running=m); site.mode = mode
        rc, out = guard(w, m, 15, site.url)
        check(f"{label}: exit 12, no pull request, says it could not check", rc == 12 and w.prs() == [] and "could not check" in out, (rc, out))
    site.serves(w, base)                     # the server still runs the commit before the merge
    rc, out = guard(w, m, 15, site.url)
    check("the server does not run the merge yet: exit 12, no pull request", rc == 12 and w.prs() == [] and "could not check" in out, (rc, out))
    rc, out = guard(w, m, 15, "https://example.com/board")
    check("a placeholder address: nothing is fetched, no pull request", rc == 12 and w.prs() == [] and "could not check" in out, (rc, out))

    # ---- GitHub does not answer: no pull request, and it says the revert is still owed
    site.serves(w, base, running=m)
    GH_STATE.write_text(json.dumps({"prs": [], "down": True}))
    rc, out = guard(w, m, 15, site.url)
    check("gh unreachable: exit 11, says no revert was opened, pushes nothing", rc == 11 and "no revert" in out and "fix/revert-pr-15" not in w.branches(), (rc, out, w.branches()))

    # ---- a dry run
    GH_STATE.write_text(json.dumps({"prs": []}))
    rc, out = guard(w, m, 15, site.url, "--dry-run")
    check("dry run: says what it would open, writes nothing", rc == 0 and "would open" in out and w.prs() == [] and "fix/revert-pr-15" not in w.branches(), (rc, out))

    # ---- left alone
    w = World()
    m = w.merge({"app.py": "x = 2\n", THEME: BASE_THEME.replace("--acc:#ad4608", "--acc:#1155cc")}, 16)
    site.serves(w, m); site.paths.clear()
    rc, out = guard(w, m, 16, site.url)
    check("not a fast-lane change: nothing is fetched, no pull request", rc == 0 and "not a fast-lane change" in out and site.paths == [] and w.prs() == [], (rc, out, site.paths))

    w = World()
    m = w.merge({"docs/a.md": "# a\n\nmore\n"}, 17)
    site.serves(w, m); site.paths.clear()
    rc, out = guard(w, m, 17, site.url)
    check("docs only: nothing on the page to check", rc == 0 and "nothing" in out and site.paths == [] and w.prs() == [], (rc, out))

    w = World()
    base = git(w.repo, "rev-parse", "HEAD")
    m = w.merge(copy_with(rare_note="Another text for that corner"), 18)
    site.serves(w, base, running=m)
    rc, out = guard(w, m, 18, site.url)
    check("a text on none of the pages read: not checked, said so, no pull request", rc == 12 and "rare.note" in out and w.prs() == [], (rc, out))

    w = World()
    m = w.merge(theme_with("--acc:#ad4608", "--acc:#1155cc"), 19)
    later = w.merge({THEME: w.at(m, THEME).replace("--acc:#1155cc", "--acc:#228833")}, 20)
    site.serves(w, later)
    rc, out = guard(w, m, 19, site.url)
    check("changed again by a later release: that merge is not reverted", rc == 0 and w.prs() == [] and "changed again" in out, (rc, out))
finally:
    site.server.shutdown(); site.server.server_close()

# ---- the real renderer: every color of the real theme.css is found on the page it draws, so a good release is never called missing
sys.path.insert(0, STACK); sys.path.insert(0, os.path.join(STACK, "tools"))
import logging
logging.disable(logging.INFO)
import live_guard
from stackshot.web.ui import render
store = tmp / "store"; store.mkdir()
page = f"<style>{render.Board(str(store))._css()}</style>"
real = live_guard.declarations(pathlib.Path(STACK, THEME).read_text(encoding="utf-8"))
wanted = [(name, sorted(set(values))) for name, values in sorted(real.items())]
shown, missing, untold = live_guard.judge_pages([page], wanted, [])
check("the page the renderer draws shows every color of theme.css", len(shown) == len(wanted) > 20 and missing == [] and untold == [], (missing, untold))

# ---- release.sh: the block that calls the tool
SH = pathlib.Path(STACK, "release.sh").read_text(encoding="utf-8")
found = re.search(r"(?m)^# --- the live guard of a fast-lane release \(begin.*?^# --- the live guard of a fast-lane release \(end\) ---$", SH, re.S)
check("release.sh has the live guard block", found is not None)
check("release.sh runs the guard after each of its four live checks",
      len([ln for ln in SH.split("\n") if re.search(r"live_check_after \"", ln) and "live_guard" in ln]) == 4,
      [ln.strip()[:160] for ln in SH.split("\n") if "live_check_after \"" in ln])
if found:
    box = tmp / "sh"; (box / "tools").mkdir(parents=True); (box / "stackshot/core").mkdir(parents=True)
    (box / "stackshot/core/config.py").write_text("print('https://board.test/main')\n")
    (box / "tools/live_guard.py").write_text("import os, sys\nprint('live guard: ' + ' '.join(sys.argv[1:]))\nprint('live guard: last line')\nsys.exit(int(os.environ['STUB_RC']))\n")
    driver = ("set -uo pipefail\ntrace() { :; }\nsay() { echo \"SAY $*\"; }\ntell() { echo \"TELL $1\"; }\nOTHER=\"${OTHER:-}\"; REPO=demo/app\n"
              + found.group(0) + "\nlive_guard_after 7 abc1234 /srv/demo/pr-7.log\necho \"RC $?\"\n")

    def sh(**env):
        r = subprocess.run(["bash", "-c", driver], cwd=box, capture_output=True, text=True, env={**ENV, "STUB_RC": "0", **env}, timeout=60)
        return r.stdout + r.stderr

    out = sh()
    check("the tool gets the PR, its merge commit, the repository and the board's address",
          all(s in out for s in ("--pr 7", "--merge abc1234", "--repo demo/app", "--url https://board.test/main")), out)
    check("every line of the result is logged", "SAY live guard: last line" in out, out)
    check("a pass sends no message", "TELL" not in out and "RC 0" in out, out)
    out = sh(STUB_RC="12")
    check("a check that could not run: logged, no message, the release does not fail", "TELL" not in out and "RC 0" in out and "SAY live guard: last line" in out, out)
    for code, what in (("10", "a revert was opened"), ("11", "a failure with no revert")):
        out = sh(STUB_RC=code)
        check(f"{what}: one message, the release does not fail", out.count("TELL") == 1 and "PR #7" in out and "RC 0" in out, out)
    out = sh(STUB_RC="1")
    check("the tool crashing is a warning, not a failed release", "WARNING" in out and "RC 0" in out, out)
    for off in ({"RELEASE_LIVE_GUARD": "off"}, {"RELEASE_LIVE_CHECK": "off"}, {"OTHER": "/srv/demo/other"}):
        out = sh(**off)
        check(f"not run with {off}", out.strip() == "RC 0", out)

print(f"release_liveguard: {len(ran) - len(fails)}/{len(ran)} passed")
sys.exit(1 if fails else 0)
