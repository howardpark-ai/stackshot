"""tools/live_guard.py: after a release of a fast-lane change, the live page is read for the changed copy or color, and a revert
pull request is opened when it does not show. Nothing here reaches a real site or GitHub: the live page is a local HTTP server,
GitHub is a bare repository plus a stand-in `gh`.

Covers: a change that shows opens nothing; a missing color and a missing text each open exactly one revert PR (its branch undoes the
merge, its body ends `Release: auto`, main is not moved); a color that is no color counts as missing; text a person wrote on the board
never opens one, and copy outside the page's keyed table is logged as not checked; a page without the theme proves nothing about a
color; the pages are read from the site root, also on the real app with a board name in board_url; a page with nothing to judge is
"could not check", never a pass; an unreachable page, a refused sign-in and a server that does not run the merge yet open nothing and say so;a second run opens
nothing new; the revert is built on main even when another fetch runs meanwhile; a revert that fails the check opens no revert of
itself; a change that is not fast-lane, docs only, or changed again since is left alone; a dry run writes nothing; the cookie is sent
and never printed; release.sh calls the guard after each live check and reports every result that needs a person.

    tests/run-suite release_liveguard        -> exit 0 / 1"""
import html, http.server, json, os, pathlib, re, shutil, socket, subprocess, sys, threading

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
             "count.open": "There are {n} open things to look at", "js.saved": "Your change is saved on this board",
             "js.left": "There are {n} open </things> to look at"}


class World:
    """One release checkout, its bare "GitHub" remote, and what the fake gh holds."""
    n = 0

    def __init__(self, theme=None, copy=None):
        World.n += 1
        self.root = tmp / f"w{World.n}"; self.root.mkdir()
        self.bare = self.root / "remote.git"; self.repo = self.root / "checkout"
        subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(self.bare)], check=True, env=ENV)
        subprocess.run(["git", "init", "-q", "-b", "main", str(self.repo)], check=True, env=ENV)
        git(self.repo, "remote", "add", "origin", str(self.bare))
        self.write({THEME: theme or BASE_THEME, CATALOG: copy or json.dumps(BASE_COPY, indent=1) + "\n", "docs/a.md": "# a\n", "app.py": "x = 1\n"})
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
        self.lang, self.items, self.bare, self.away = "en", [], set(), {}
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
                if self.path in site.away:
                    return self.send(site.away[self.path], "", extra=[("Location", "/")])
                if self.path in site.bare:
                    return self.send(200, "<!doctype html><html><body>Back in a moment</body></html>")
                # the keyed table the page scripts read (only the server writes it), text the server draws, and text people wrote
                table = json.dumps({k: v for k, v in site.copy.items() if k.startswith("js.")}).replace("</", "<\\/")
                drawn = "".join(f"<p>{html.escape(v.replace('{n}', '3'))}</p>" for k, v in site.copy.items() if not k.startswith(("rare.", "js.")))
                items = "".join(f"<li title='{html.escape(t)}'>{html.escape(t)}</li>" for t in site.items)
                self.send(200, f'<!doctype html><html lang="{site.lang}"><head><script>window.SSD={table};window.SSI=window.SSI||{{}};</script>'
                               f"<style>\n{site.theme}\nbody{{margin:0}}</style></head><body>{drawn}<ul>{items}</ul></body></html>")

        self.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}"

    def serves(self, world, rev, running=None):
        """the server restarted at `running` (default: rev) and shows rev's theme and copy"""
        self.mode, self.theme, self.copy, self.running = "ok", world.at(rev, THEME), json.loads(world.at(rev, CATALOG)), running or rev
        self.lang, self.items, self.bare, self.away = "en", [], set(), {}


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
    m = w.merge(copy_with(js_saved="Saved & kept </here>"), 8)
    site.serves(w, m)
    rc, out = guard(w, m, 8, site.url)
    check("text in the page's table: passed, no pull request", rc == 0 and "passed" in out and "js.saved" in out and w.prs() == [], (rc, out))

    w = World()
    m = w.merge(copy_with(js_left="You have {n} things still open"), 9)
    site.serves(w, m); site.items = [f"Please reword: {BASE_COPY['js.left']}"]; site.lang = "ko"
    rc, out = guard(w, m, 9, site.url)
    check("the table has the new text while an item quotes the old: passed, no pull request", rc == 0 and "passed" in out and w.prs() == [], (rc, out))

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
    m = w.merge(copy_with(js_saved="All caught up for now"), 13)
    site.serves(w, base, running=m)
    rc, out = guard(w, m, 13, site.url)
    check("text missing (the page's table still has the old one): exactly one pull request that names the key",
          rc == 10 and len(w.prs()) == 1 and "js.saved" in w.prs()[0]["body"], (rc, out, w.prs()))

    # ---- text a person wrote on the board never causes a revert
    def quoted(pr, change, key, lang="en", stale=False):
        w = World()
        base = git(w.repo, "rev-parse", "HEAD")
        m = w.merge(copy_with(**change), pr)
        site.serves(w, base if stale else m, running=m)
        old = BASE_COPY[key]
        site.lang, site.items = lang, [f"Reword this: {old}", old, f'<script>window.SSD={json.dumps({key: old})};</script>']
        rc, out = guard(w, m, pr, site.url)
        return rc, out, w.prs()

    rc, out, prs = quoted(31, {"rare_note": "Another text for that corner"}, "rare.note")
    check("the changed key is on no page and an item quotes its old words: not checked, no pull request",
          rc == 0 and prs == [] and "not checked" in out and "rare.note" in out, (rc, out, prs))
    rc, out, prs = quoted(32, {"home_empty": "All caught up for now"}, "home.empty", lang="ko")
    check("a page in another language and an item quoting the old English: not checked, no pull request",
          rc == 0 and prs == [] and "not checked" in out and "home.empty" in out, (rc, out, prs))
    rc, out, prs = quoted(33, {"js_saved": "All caught up for now"}, "js.saved")
    check("items quoting the old words, even as a copy table, do not outvote the page's own table", rc == 0 and prs == [] and "passed" in out, (rc, out, prs))
    rc, out, prs = quoted(34, {"home_empty": "All caught up for now"}, "home.empty", stale=True)
    check("text outside the table cannot be told from a person's: not checked even when the old words show",
          rc == 0 and prs == [] and "not checked" in out, (rc, out, prs))

    # ---- a page that does not carry the theme proves nothing about a color
    w = World()
    m = w.merge(theme_with("--acc:#ad4608", "--acc:#1155cc"), 35)
    site.serves(w, m); site.theme = ":root{--spinner:#000}"
    rc, out = guard(w, m, 35, site.url)
    check("a page with other custom properties and no theme: could not check, no pull request",
          rc == 12 and w.prs() == [] and "could not check" in out and "theme" in out, (rc, out, w.prs()))

    # ---- another fetch in the checkout while the revert is built
    w = World()
    base = git(w.repo, "rev-parse", "HEAD")
    m = w.merge(theme_with("--acc:#ad4608", "--acc:#1155cc"), 36)
    git(w.repo, "checkout", "-q", "-b", "other")
    w.write({"other.txt": "someone else's work\n"}); git(w.repo, "add", "-A"); git(w.repo, "commit", "-qm", "other")
    decoy = git(w.repo, "rev-parse", "HEAD"); git(w.repo, "checkout", "-q", "main")
    shim = w.root / "shim"; shim.mkdir()
    # after any fetch, FETCH_HEAD names another commit, as when a second fetch ran in between
    (shim / "git").write_text("#!/bin/sh\n"
                              f'"{shutil.which("git")}" "$@"; rc=$?\n'
                              f'case " $* " in *" fetch "*) echo {decoy} > "{w.repo}/.git/FETCH_HEAD" ;; esac\n'
                              "exit $rc\n")
    (shim / "git").chmod(0o755)
    site.serves(w, base, running=m)
    plain = ENV["PATH"]; ENV["PATH"] = f"{shim}:{plain}"
    try:
        rc, out = guard(w, m, 36, site.url)
    finally:
        ENV["PATH"] = plain
    parent = git(w.bare, "rev-parse", "fix/revert-pr-36^") if "fix/revert-pr-36" in w.branches() else ""
    check("the revert is built on main, whatever another fetch left in FETCH_HEAD", rc == 10 and parent == m, (rc, out, parent, m, decoy))
    check("no ref of its own is left behind", git(w.repo, "for-each-ref", "refs/live-guard") == "", git(w.repo, "for-each-ref"))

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
    m = w.merge(theme_with("--acc:#ad4608", "--acc:#1155cc"), 19)
    later = w.merge({THEME: w.at(m, THEME).replace("--acc:#1155cc", "--acc:#228833")}, 20)
    site.serves(w, later)
    rc, out = guard(w, m, 19, site.url)
    check("changed again by a later release: that merge is not reverted", rc == 0 and w.prs() == [] and "changed again" in out, (rc, out))

    # ---- which pages are read: from the site root, whatever path board_url ends in
    w = World()
    m = w.merge(copy_with(js_saved="Saved for good"), 40)
    site.serves(w, m); site.paths.clear()
    rc, out = guard(w, m, 40, site.url + "/main")
    read = [p for p in site.paths if not p.startswith("/healthz")]
    check("board_url ends in the board's name: the pages are read from the site root", rc == 0 and "passed" in out and read == ["/", "/closed"], (rc, out, read))

    site.serves(w, m); site.away = {"/closed": 302}
    rc, out = guard(w, m, 40, site.url)
    check("a listed page that does not answer 200 is named in the log, and the other is judged", rc == 0 and "passed" in out and "/closed answered 302" in out, (rc, out))

    # ---- a page that answers 200 with nothing to judge
    site.serves(w, m); site.bare = {"/", "/closed"}
    rc, out = guard(w, m, 40, site.url)
    check("pages with no copy table: could not check (exit 12) with the reason, never a silent pass",
          rc == 12 and "copy table" in out and "passed" not in out and w.prs() == [], (rc, out))
    site.serves(w, m); site.bare = {"/closed"}
    rc, out = guard(w, m, 40, site.url)
    check("one page with no copy table beside one that has it: judged, and the bare one is named", rc == 0 and "passed" in out and "/closed carries no copy table" in out, (rc, out))

    w = World()
    m = w.merge(theme_with("--acc:#ad4608", "--acc:#1155cc"), 41)
    site.serves(w, m); site.bare = {"/", "/closed"}
    rc, out = guard(w, m, 41, site.url)
    check("pages with no theme styles: could not check (exit 12) with the reason", rc == 12 and "stylesheet" in out and w.prs() == [], (rc, out))
    site.serves(w, m); site.bare = {"/closed"}
    rc, out = guard(w, m, 41, site.url)
    check("one page with no theme styles beside one that has them: judged, and the bare one is named", rc == 0 and "passed" in out and "/closed carries no theme styles" in out, (rc, out))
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
from stackshot.web import i18n
english = json.loads(pathlib.Path(STACK, CATALOG).read_text(encoding="utf-8"))
keyed = {k: v for k, v in english.items() if k.startswith(i18n.JS_PREFIXES)}
table = getattr(live_guard, "copy_table", lambda p: {})(render._SST_HEAD)
differ = [k for k, v in keyed.items() if table.get(k) != v]
check("every catalog key of the page scripts is read back from the page head the renderer writes", len(keyed) > 20 and differ == [], (len(keyed), len(table), differ[:5]))

# ---- the real app: a board_url with the board's name in its path, the several-boards home on, signed in by a render cookie.
# A process of its own, because the board's path is read when the server is imported.
SERVE = r'''
import contextlib, io, json, logging, os, pathlib, re, socket, sys, threading, time
STACK, T, RUNNING = sys.argv[1], pathlib.Path(sys.argv[2]), sys.argv[3]
sys.path[:0] = [os.path.join(STACK, "tests"), STACK]
import _instance
EMAIL = "you@example.com"
toml = _instance.apply(_instance.base_toml())
for key, val in (("repo", T), ("store", T / "store"), ("markdown", T / "board.md"), ("brain", T / "brain"), ("fleet_names", T / "names.tsv"),
                 ("state", T / "state"), ("secrets", T / "secrets"), ("session_links", T / "sala"), ("project_touch", T / "touch"), ("base_url", "https://stackshot.test")):
    toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
for pat, rep in ((r"(?m)^prefixes = .*$", 'prefixes = ["[work] ", "[home] "]'), (r"(?m)^ui_open = (true|false)", "ui_open = false"), (r"(?m)^emails = .*$", f'emails = ["{EMAIL}"]')):
    toml, n = re.subn(pat, rep, toml); assert n == 1, pat
for d in ("store/a", "state/site", "secrets", "home"): (T / d).mkdir(parents=True)
(T / "secrets/identity").write_text("s" * 40); (T / "secrets/identity").chmod(0o600)
(T / "members.json").write_text(json.dumps({"you": {"boards": ["main"], "emails": [EMAIL]}}))
toml = toml.replace("[web]\n", '[web]\npath_prefix = "main"\n', 1) if "\n[web]\n" in toml else toml + '\n[web]\npath_prefix = "main"\n'
toml += f'\n[behind_frontdoor]\nmembers_file = "{T}/members.json"\nboard_name = "main"\nidentity_secret_file = "{T}/secrets/identity"\n'
(T / "stackshot.toml").write_text(toml, encoding="utf-8")
(T / "names.tsv").write_text("# hostname\tfleet\tletter\n")
(T / "store/projects.json").write_text(json.dumps({"pages": {}}))
(T / "store/next-id").write_text("10"); (T / "store/anchors.json").write_text("{}")
os.environ.update(STACKSHOT_CONFIG=str(T / "stackshot.toml"), HOME=str(T / "home"), STACKSHOT_GOOGLE_CLIENT_ID="test-client-id.apps.googleusercontent.com", STACKSHOT_GOOGLE_CLIENT_SECRET="test-secret")
logging.disable(logging.WARNING)
from stackshot.web import server
from stackshot.web.auth import render_cookie
from stackshot.web.routes import board_pages, my_boards
with contextlib.redirect_stdout(io.StringIO()):
    render_cookie.main(["issue"])
# the board's name picks the cookie file: the right cookie is only in render-cookie.main
issued = T / "home/.config/stackshot/render-cookie"
issued.rename(issued.with_name("render-cookie.main"))
issued.write_text("stackshot_ui=wrong\n")
board_pages._RUNNING_COMMIT = RUNNING
import uvicorn
sock = socket.socket(); sock.bind(("127.0.0.1", 0))
srv = uvicorn.Server(uvicorn.Config(server.mcp.http_app(), log_level="critical", lifespan="on", timeout_graceful_shutdown=3))
th = threading.Thread(target=lambda: srv.run(sockets=[sock]), daemon=True); th.start()
for _ in range(600):
    if srv.started: break
    time.sleep(0.05)
print(json.dumps({"port": sock.getsockname()[1], "started": srv.started, "shell": my_boards.enabled()}), flush=True)
sys.stdin.read()          # until the suite closes the pipe
srv.should_exit = True; th.join(10)
'''

theme_now = pathlib.Path(STACK, THEME).read_text(encoding="utf-8")
color = re.search(r"(--[a-z-]+):\s*(#[0-9a-fA-F]{6})\b", theme_now)
first, second = sorted(k for k, v in keyed.items() if k.startswith("js.") and "{" not in v)[:2]


def real_catalog(**changed):
    return json.dumps({**english, **changed}, ensure_ascii=False, indent=1) + "\n"


# main before: one text and one color older than what the server runs; merge 50 brings both; merge 51 words a text the server does not have
w = World(theme=theme_now.replace(color.group(0), f"{color.group(1)}:#010203", 1), copy=real_catalog(**{first: "an older wording"}))
shows = w.merge({THEME: theme_now, CATALOG: real_catalog()}, 50)
not_there = w.merge({CATALOG: real_catalog(**{second: "a wording no page has"})}, 51)
(tmp / "serve.py").write_text(SERVE, encoding="utf-8")
served = tmp / "real"; served.mkdir()
proc = subprocess.Popen([sys.executable, str(tmp / "serve.py"), STACK, str(served), not_there[:7]], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, env=ENV)
try:
    hello = proc.stdout.readline()
    up = json.loads(hello) if hello.startswith("{") else {}
    check("the real app started with the several-boards home on", up.get("started") and up.get("shell"), hello)
    if up.get("started"):
        def real_guard(merge, pr, *extra):
            r = subprocess.run([sys.executable, "-I", GUARD, "--pr", str(pr), "--merge", merge, "--repo-dir", str(w.repo), "--repo", "demo/app",
                                "--url", f"http://127.0.0.1:{up['port']}/main", "--retry-seconds", "0", *extra],
                               capture_output=True, text=True, env={**ENV, "HOME": str(served / "home")}, timeout=120)
            return r.returncode, r.stdout + r.stderr

        rc, out = real_guard(shows, 50)
        check("real app: the text and the color it serves pass", rc == 0 and "passed" in out and first in out and color.group(1) in out, (rc, out))
        check("real app: every page of the list answered with everything to judge", "answered" not in out and "carries no" not in out, out)
        rc, out = real_guard(not_there, 51, "--dry-run")
        check("real app: a text it does not serve is found missing", rc == 0 and f"missing: {second}" in out and "would open a revert" in out, (rc, out))
finally:
    proc.stdin.close()
    try:
        proc.wait(30)
    except subprocess.TimeoutExpired:
        proc.kill(); proc.wait()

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
    told = {}
    for code, what in (("10", "a revert was opened"), ("11", "a failure with no revert"), ("12", "a check that could not run"), ("124", "a timeout"), ("1", "a crash")):
        out = sh(STUB_RC=code)
        lines = [ln for ln in out.split("\n") if ln.startswith("TELL ")]
        told[code] = lines[0] if len(lines) == 1 else ""
        check(f"{what}: one message of one line, the release does not fail", len(lines) == 1 and "PR #7" in lines[0] and "log /srv/demo/pr-7.log" in lines[0] and "RC 0" in out, out)
    check("an opened revert: the message names the PR it reverts and says it still needs a review", "revert of PR #7" in told["10"] and "needs a review before it can release" in told["10"], told["10"])
    check("could not check: the message carries the reason and says what to do", "last line" in told["12"] and "render cookie" in told["12"] and "by hand" in told["12"], told["12"])
    for code in ("124", "1"):
        check(f"exit {code}: the message says a branch may be left without a pull request, and what to do",
              "fix/revert-pr-7" in told[code] and "without a pull request" in told[code] and "by hand" in told[code], told[code])
    for off in ({"RELEASE_LIVE_GUARD": "off"}, {"RELEASE_LIVE_CHECK": "off"}, {"OTHER": "/srv/demo/other"}):
        out = sh(**off)
        check(f"not run with {off}", out.strip() == "RC 0", out)

print(f"release_liveguard: {len(ran) - len(fails)}/{len(ran)} passed")
sys.exit(1 if fails else 0)
