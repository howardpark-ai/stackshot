#!/usr/bin/env python3
"""tools/live_guard.py: after the release of a fast-lane change, read the live board for the changed copy or color; when it does not
show, open a pull request that reverts the merge. It never merges. (CONTRIBUTING.md, "The fast lane".)

    live_guard.py --pr N --merge SHA --repo OWNER/NAME --url BOARD_URL [--repo-dir DIR] [--cookie FILE] [--remote origin]
                  [--retry-seconds 30] [--dry-run]

WHICH MERGES: the ones whose own diff (first parent to merge) passes the fast lane's rules (tools/fastlane.py). Any other merge is left alone.

WHAT IS LOOKED FOR, from that diff:
  color  each custom property of stackshot/core/theme.css whose values the merge changed: every value the running commit gives it must be
         declared in a <style> of the pages read, and a value that starts with `#` must be a hex color (a browser drops one that is not).
         Only a page that declares more than half of the theme's properties counts: without such a page the check could not run.
  copy   each key of stackshot/web/i18n_catalog.json whose text the merge changed, looked up BY KEY in the English table the server writes
         into every page head for the page scripts (window.SSD; i18n.JS_PREFIXES says which keys are in it). The new text there is a pass,
         the old one a failure. Every other key is logged as not checked: its words in the rest of a page cannot be told from words a
         person wrote on the board (an item that asks for a rewording quotes the old text), and those never cause a revert.
  A docs page is not on the board: nothing to check. A key or color that a later merge changed again is left alone.

THE LIVE BOARD: everything is read at the site root of BOARD_URL; a path after the host (a board's name) is not part of the address.
/healthz?format=json must name a running commit that holds the merge (both files are read when the server starts), then the pages `/` and
`/closed` (PAGES) are read with the render cookie (docs/render-cookie.md): ~/.config/stackshot/render-cookie, or render-cookie.<name> when
BOARD_URL's first path segment names such a file. The value is sent and never printed. No redirect is followed. A page that does not
answer 200, or answers without the copy table or the theme, is named in the log.

A check that cannot run (no answer, a sign-in redirect, a refused cookie, another status, no page that carries the copy table or the theme,
an older commit running) is not a failed change: nothing is opened and the log says why.

THE REVERT: branch fix/revert-pr-N, `git revert` of the merge commit, title `revert: PR #N failed the live check`, a body ending
`Release: auto`. One per merge: a pull request from that branch in any state, or the branch itself on the remote, means no second one. A merge
that is itself such a revert is never reverted.

Every line printed starts `live guard:`. Exit: 0 passed, not checked (the line names what), left alone, a revert exists already, or
--dry-run; 10 a revert pull request was opened; 11 the change failed and no revert was opened (the line says why); 12 the check could not
run; 64 wrong usage."""
import argparse, contextlib, fcntl, json, os, re, shutil, signal, subprocess, sys, tempfile, time
import urllib.error, urllib.parse, urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import fastlane

PASSED, OPENED, NOT_REVERTED, UNCHECKED = 0, 10, 11, 12
PAGES = ("/", "/closed")        # at the site root; the pages of the web app that draw themselves there instead of redirecting
REVERT_SUBJECT = re.compile(r"revert: PR #\d+ failed the live check")
HEX = re.compile(r"#(?:[0-9a-fA-F]{8}|[0-9a-fA-F]{6}|[0-9a-fA-F]{4}|[0-9a-fA-F]{3})(?![0-9A-Za-z_-])")
COPY_TABLE = "<script>window.SSD="     # web/ui/render_js.py _SST_HEAD; a person's text is escaped, so it cannot write this tag
LINKED = re.compile(r'<script(?: id="ssi")? src="((?:/[a-z0-9-]+)?/static/[0-9a-f]{12}\.js)"></script>|<link rel="stylesheet" href="((?:/[a-z0-9-]+)?/static/[0-9a-f]{12}\.css)">')
HTTP_TIMEOUT, GIT_TIMEOUT, PAUSE = 15, 120, 3
IDENT = ["-c", "user.name=stackshot release", "-c", "user.email=release@stackshot.invalid"]   # used only when the repo has no identity of its own
PLACEHOLDER_HOSTS = ("example.com", "example.org", "example.net")


class Unchecked(Exception):
    """The check could not run."""


def say(text):
    print(f"live guard: {text}", flush=True)


def run(cmd, cwd):
    try:
        return subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, timeout=GIT_TIMEOUT)
    except (OSError, subprocess.TimeoutExpired) as e:
        return subprocess.CompletedProcess(cmd, 127, "", f"{type(e).__name__}: {e}")


def last_line(r):
    lines = (r.stderr or r.stdout or "").strip().split("\n")
    return lines[-1][:200] or f"exit {r.returncode}"


class Repo:
    def __init__(self, path):
        self.path = path

    def git(self, *args):
        return run(["git", "-C", self.path, *args], self.path)

    def out(self, *args):
        r = self.git(*args)
        if r.returncode != 0:
            raise Unchecked(f"git {args[0]} failed: {last_line(r)}")
        return r.stdout

    def commit(self, rev):
        r = self.git("rev-parse", "--verify", "--quiet", f"{rev}^{{commit}}")
        return r.stdout.strip() if r.returncode == 0 else ""

    def file(self, rev, path):
        r = self.git("show", f"{rev}:{path}")
        return r.stdout if r.returncode == 0 else ""

    def diff_bytes(self, *args):
        r = subprocess.run(["git", "-C", self.path, "diff", *args], capture_output=True, timeout=GIT_TIMEOUT)
        if r.returncode != 0:
            raise Unchecked("git diff failed")
        return r.stdout


# ---- what the merge changed

def lane(repo, base, merge):
    """(fast?, reason, the changed paths) by the rules CI uses. The suites that read a docs page matter to CI only."""
    raw = repo.diff_bytes("--raw", "--no-abbrev", "-M", "-C", "--no-ext-diff", "--no-textconv", "-z", base, merge)
    numstat = repo.diff_bytes("--numstat", "--no-renames", "--no-ext-diff", "--no-textconv", "-z", base, merge)
    fast, reason, _ = fastlane.judge_diff(raw, numstat, lambda docs: ([], ""))
    return fast, reason, list(fastlane.parse_raw(raw)) if fast else []


def declarations(css):
    """{custom property: its values in the order written}, comments aside."""
    found = {}
    for name, value in re.findall(r"(?<![\w-])(--[A-Za-z0-9_-]+)\s*:\s*([^;{}]*)", re.sub(r"/\*.*?\*/", " ", css, flags=re.S)):
        found.setdefault(name, []).append(" ".join(value.split()))
    return found


def catalog(text):
    try:
        d = json.loads(text or "{}")
    except ValueError:
        raise Unchecked("the copy catalog does not parse")
    return {k: v for k, v in d.items() if isinstance(v, str)} if isinstance(d, dict) else {}


def changes(repo, base, merge, running, paths):
    """([(color name, values wanted)], [(key, new text, old text or None)], [names changed again since])."""
    colors, copy, since = [], [], []
    if fastlane.THEME in paths:
        before, after, now = (declarations(repo.file(r, fastlane.THEME)) for r in (base, merge, running))
        for name in sorted(after):
            if sorted(after[name]) == sorted(before.get(name, [])):
                continue
            if sorted(now.get(name, [])) != sorted(after[name]):
                since.append(name)
            else:
                colors.append((name, sorted(set(after[name]))))
    if fastlane.CATALOG in paths:
        before, after, now = (catalog(repo.file(r, fastlane.CATALOG)) for r in (base, merge, running))
        for key in sorted(after):
            if after[key] == before.get(key):
                continue
            if now.get(key) != after[key]:
                since.append(key)
                continue
            copy.append((key, after[key], before.get(key)))
    return colors, copy, since


# ---- the live board

class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **kw):
        return None


def fetch(url, cookie=""):
    """(status, body). Raises Unchecked when nothing answers."""
    headers = {"User-Agent": "stackshot-live-guard", "Sec-Fetch-Mode": "navigate", "Accept": "text/html,application/json"}
    if cookie:
        headers["Cookie"] = cookie
    try:
        with urllib.request.build_opener(NoRedirect).open(urllib.request.Request(url, headers=headers), timeout=HTTP_TIMEOUT) as r:
            return r.status, r.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        return e.code, ""
    except Exception as e:      # refused, reset, timed out, a bad certificate, a malformed answer
        raise Unchecked(f"{url} did not answer ({type(e).__name__})")


def read_cookie(path, board_url):
    if not path:
        folder = os.path.expanduser("~/.config/stackshot")
        segment = urllib.parse.urlsplit(board_url).path.strip("/").split("/")[0]
        named = os.path.join(folder, f"render-cookie.{segment}")
        path = named if re.fullmatch(r"[a-z][a-z0-9-]{1,31}", segment) and os.path.isfile(named) else os.path.join(folder, "render-cookie")
    try:
        with open(path, encoding="utf-8") as f:
            line = f.readline().strip()
    except (OSError, UnicodeDecodeError):
        return ""               # an open board needs none; any other one refuses, and the log says so
    return line if re.fullmatch(r"[A-Za-z0-9_]+=[\x21-\x7e]+", line) else ""


def running_commit(repo, board_url, merge, remote):
    u = urllib.parse.urlsplit(board_url)
    host = (u.hostname or "").lower()
    if u.scheme not in ("http", "https") or not host or any(host == h or host.endswith("." + h) for h in PLACEHOLDER_HOSTS):
        raise Unchecked("[instance] board_url holds no public address")
    status, body = fetch(site_root(board_url) + "/healthz?format=json")
    try:
        short = json.loads(body).get("running_commit") if status == 200 else None
    except (ValueError, AttributeError):
        short = None
    if not isinstance(short, str) or not re.fullmatch(r"[0-9a-f]{7,40}", short):
        raise Unchecked(f"/healthz names no running commit (status {status})")
    full = repo.commit(short)
    if not full:
        repo.git("fetch", "--quiet", "--no-write-fetch-head", remote, "main")
        full = repo.commit(short)
    if not full or repo.git("merge-base", "--is-ancestor", merge, full).returncode != 0:
        raise Unchecked(f"the server runs {short}, which does not hold the merge {merge[:7]}")
    return full


def site_root(board_url):
    """scheme://host[:port]: a path in board_url (a board's name) is no part of the address of /healthz or of PAGES."""
    u = urllib.parse.urlsplit(board_url)
    return f"{u.scheme}://{u.netloc}"


def with_files(board_url, cookie, page, notes):
    """`page` with each script and stylesheet it links under /static/ put back between tags (web/page_assets.py serves the pages' own that way): the copy table and the theme are read from the page's text.
    A file that does not answer 200 is named in `notes` and its link stays."""
    def put(m):
        path = m.group(1) or m.group(2)
        status, body = fetch(site_root(board_url) + path, cookie)
        if status != 200:
            notes[path] = status
            return m.group(0)
        return f"<script>{body}</script>" if m.group(1) else f"<style>{body}</style>"
    return LINKED.sub(put, page)


def read_pages(board_url, cookie):
    """({page: HTML} of every page that answered 200, a note for each that did not)."""
    got, refused = {}, {}
    for path in PAGES:
        status, body = fetch(site_root(board_url) + path, cookie)
        if status == 200:
            got[path] = with_files(board_url, cookie, body, refused)
        else:
            refused[path] = status
    if not got:
        why = "sign-in refused" if set(refused.values()) & {301, 302, 303, 307, 401, 403} else "no page answered"
        listed = ", ".join(f"{path} {status}" for path, status in refused.items())
        raise Unchecked(f"{why} ({listed}); " + ("the render cookie was sent" if cookie else "there is no render cookie file"))
    return got, [f"{path} answered {status}, not read" for path, status in refused.items()]


def copy_table(page):
    """{key: English text} as the server wrote it into the page head; empty when the page has none."""
    at = page.find(COPY_TABLE)
    if at < 0:
        return {}
    try:
        table, _ = json.JSONDecoder().raw_decode(page, at + len(COPY_TABLE))
    except ValueError:
        return {}
    return table if isinstance(table, dict) else {}


def theme_styles(pages, theme):
    """The declarations of the pages that carry the theme: more than half of its properties in their <style> blocks."""
    css = []
    for page in pages:
        styles = "\n".join(re.findall(r"<style[^>]*>(.*?)</style>", re.sub(r"<script\b.*?</script>", " ", page, flags=re.S), re.S))
        if len(theme & declarations(styles).keys()) * 2 > len(theme):
            css.append(styles)
    return declarations("\n".join(css))


def judge_pages(pages, colors, copy, theme=()):
    """(what shows, what is missing, what could not be told). `theme` names every property of the theme (default: those in `colors`).
    Raises Unchecked when nothing is missing but no page carries what a change is judged by: the copy table, or the theme."""
    shown, missing, untold, blind = [], [], [], []
    tables = [t for t in map(copy_table, pages) if t]
    if copy and not tables:
        blind.append("the page's copy table")
    for key, new, old in copy:
        found = [t[key] for t in tables if key in t]
        if new in found:
            shown.append(key)
        elif old is not None and old in found:
            missing.append((key, "the page still has the old text"))
        else:
            untold.append(key)
    served = theme_styles(pages, set(theme) or {name for name, _ in colors}) if colors else {}
    if colors and not served:
        blind.append("the theme's stylesheet")
        untold += [name for name, _ in colors]
        colors = []
    for name, wanted in colors:
        bad = [v for v in wanted if v.startswith("#") and not HEX.match(v)]
        absent = [v for v in wanted if v not in served.get(name, [])]
        if bad:
            missing.append((name, f"{bad[0]} is not a color, so a browser drops it"))
        elif absent:
            missing.append((name, f"the page does not declare {absent[0]}"))
        else:
            shown.append(name)
    if blind and not missing:
        raise Unchecked(f"none of the pages read carries {' or '.join(blind)}")
    return shown, missing, untold


def look(repo, a, base, merge, paths):
    """One reading of the live board: (shown, missing, untold, changed again since, notes on pages that gave nothing)."""
    running = running_commit(repo, a.url, merge, a.remote)
    colors, copy, since = changes(repo, base, merge, running, paths)
    if not colors and not copy:
        return [], [], [], since, []
    theme = declarations(repo.file(running, fastlane.THEME))
    pages, notes = read_pages(a.url, read_cookie(a.cookie, a.url))
    for path, page in pages.items():
        if copy and not copy_table(page):
            notes.append(f"{path} carries no copy table")
        if colors and not theme_styles([page], set(theme)):
            notes.append(f"{path} carries no theme styles")
    try:
        judged = judge_pages(list(pages.values()), colors, copy, theme)
    except Unchecked as e:
        raise Unchecked(f"{e} ({'; '.join(notes)})")
    return (*judged, since, notes)


# ---- the revert

@contextlib.contextmanager
def worktree(repo, rev):
    """A detached worktree of rev in a locked temporary folder, removed on every way out."""
    tmp = tempfile.mkdtemp(prefix="stackshot-revert-")
    fd, wt = -1, os.path.join(tmp, "wt")
    try:
        fd = os.open(tmp, os.O_RDONLY | os.O_DIRECTORY | os.O_CLOEXEC)   # systemd-tmpfiles ageing skips a folder that holds a flock
        fcntl.flock(fd, fcntl.LOCK_EX)
        r = repo.git("worktree", "add", "--quiet", "--detach", wt, rev)
        if r.returncode != 0:
            raise Unchecked(f"cannot make a temporary worktree: {last_line(r)}")
        yield Repo(wt)
    finally:
        if os.path.exists(wt):
            repo.git("worktree", "remove", "--force", wt)
        shutil.rmtree(tmp, ignore_errors=True)
        if fd >= 0:
            os.close(fd)


def body_for(pr, missing):
    found = "\n".join(f"- `{name}`: {why}" for name, why in missing)
    return (f"## Why\nThe live page does not show the change of #{pr} after its release.\n\n{found}\n\n"
            f"## Scope\nReverts the merge of #{pr} and nothing else. Opened by the release; it does not merge itself.\n\n"
            "## Verification\nThe release read the live page and did not find the change. The revert is `git revert` of the merge commit.\n\n"
            "Release: auto\n")


def open_revert(repo, a, merge, parents, missing):
    pr, branch = a.pr, f"fix/revert-pr-{a.pr}"

    def no(why):
        say(f"FAILED and no revert pull request was opened: {why}")
        return NOT_REVERTED

    listed = run(["gh", "pr", "list", "--repo", a.repo, "--state", "all", "--head", branch, "--json", "number,url"], a.repo_dir)
    try:
        existing = json.loads(listed.stdout) if listed.returncode == 0 else None
    except ValueError:
        existing = None
    if existing is None:
        return no(f"GitHub could not say whether one exists ({last_line(listed)}); no revert until it can")
    if existing:
        say(f"FAILED; a revert pull request exists already: {existing[0].get('url')}")
        return PASSED
    heads = repo.git("ls-remote", "--heads", a.remote, f"refs/heads/{branch}")
    if heads.returncode != 0:
        return no(f"the remote could not be read ({last_line(heads)})")
    if heads.stdout.strip():
        return no(f"the branch {branch} is on the remote already with no pull request: open it by hand")
    if a.dry_run:
        say(f"FAILED; dry run: would open a revert pull request from {branch}")
        return PASSED
    # main goes into a ref only this run writes: this is the live checkout, and a fetch beside this one rewrites FETCH_HEAD
    ref = f"refs/live-guard/pr-{pr}-{os.getpid()}"
    try:
        r = repo.git("fetch", "--quiet", "--no-write-fetch-head", a.remote, f"+refs/heads/main:{ref}")
        if r.returncode != 0:
            return no(f"main could not be fetched ({last_line(r)})")
        return push_revert(repo, a, merge, parents, missing, branch, ref, no)
    finally:
        repo.git("update-ref", "-d", ref)


def push_revert(repo, a, merge, parents, missing, branch, ref, no):
    """Revert the merge on top of `ref`, push it as `branch` and open the pull request."""
    pr = a.pr
    title = f"revert: PR #{pr} failed the live check"
    with worktree(repo, ref) as wt:
        r = wt.git("revert", "--no-commit", *(["-m", "1"] if len(parents) > 1 else []), merge)
        if r.returncode != 0:
            return no(f"git revert of {merge[:7]} does not apply to main ({last_line(r)}): revert it by hand")
        ident = [] if wt.git("config", "user.email").stdout.strip() else IDENT
        # a message of our own: git's default one repeats the merged branch's name, which the push check may refuse
        r = wt.git(*ident, "-c", "core.hooksPath=/dev/null", "commit", "--quiet", "--no-verify", "-m", title, "-m", f"Reverts the merge of PR #{pr}.")
        if r.returncode != 0:
            return no(f"the revert commit failed ({last_line(r)})")
        new = wt.out("rev-parse", "HEAD").strip()
        r = repo.git("push", "--quiet", a.remote, f"{new}:refs/heads/{branch}")
        if r.returncode != 0:
            return no(f"the push of {branch} was refused or failed ({last_line(r)})")
        body = os.path.join(os.path.dirname(wt.path), "body.md")
        with open(body, "w", encoding="utf-8") as f:
            f.write(body_for(pr, missing))
        r = run(["gh", "pr", "create", "--repo", a.repo, "--base", "main", "--head", branch, "--title", title, "--body-file", body], a.repo_dir)
        if r.returncode != 0:
            return no(f"the branch {branch} is pushed but gh pr create failed ({last_line(r)}): open it by hand")
    say(f"FAILED; opened a revert pull request, not merged: {r.stdout.strip().split(chr(10))[-1]}")
    return OPENED


def guard(a):
    repo = Repo(a.repo_dir)
    merge = repo.commit(a.merge)
    if not merge:
        repo.git("fetch", "--quiet", "--no-write-fetch-head", a.remote, "main")
        merge = repo.commit(a.merge)
    if not merge:
        raise Unchecked(f"the merge commit {a.merge[:12]} is not in this checkout")
    parents = repo.out("rev-list", "--parents", "-n", "1", merge).split()[1:]
    if not parents:
        raise Unchecked("the merge commit has no parent")
    base = parents[0]
    fast, reason, paths = lane(repo, base, merge)
    if not fast:
        say(f"PR #{a.pr} is not a fast-lane change ({reason}): nothing to check")
        return PASSED
    if fastlane.THEME not in paths and fastlane.CATALOG not in paths:
        say(f"PR #{a.pr} changes docs only: nothing on the live page to check")
        return PASSED
    deadline = time.monotonic() + a.retry_seconds
    while True:                      # a server that is still starting, or a page drawn before the restart, gets another look
        try:
            result, why = look(repo, a, base, merge, paths), None
        except Unchecked as e:
            result, why = None, e
        if time.monotonic() >= deadline or (result and not result[1]):
            break
        time.sleep(PAUSE)
    if result is None:
        raise why
    shown, missing, untold, since, notes = result
    for note in notes:
        say(note)
    if since:
        say(f"changed again by a later merge, left alone: {', '.join(since)}")
    if untold:
        say(f"not checked (not in the page's copy table, so a page cannot say whose words it shows): {', '.join(untold)}")
    for name, what in missing:
        say(f"missing: {name}: {what}")
    if not missing:
        if shown:
            say(f"PR #{a.pr} passed: on the live page: {', '.join(shown)}")
            return PASSED
        say(f"PR #{a.pr}: {'not checked, none of its changes can be told from the pages' if untold else 'nothing left to check'}")
        return PASSED
    say(f"PR #{a.pr} FAILED the live check")
    if any(REVERT_SUBJECT.fullmatch(s) for s in repo.out("log", "--format=%s", f"{base}..{merge}").split("\n")):
        say("FAILED, and this merge is itself a revert from this check: no revert of a revert, look at the page by hand")
        return NOT_REVERTED
    try:
        return open_revert(repo, a, merge, parents, missing)
    except Unchecked as e:
        say(f"FAILED and no revert pull request was opened: {e}")
        return NOT_REVERTED


def main(argv=None):
    p = argparse.ArgumentParser(prog="live_guard.py", description="Check the live page after a fast-lane release; open a revert PR when the change is not there.")
    p.add_argument("--pr", type=int, required=True)
    p.add_argument("--merge", required=True, help="the merge commit of the pull request")
    p.add_argument("--repo", required=True, help="OWNER/NAME on GitHub")
    p.add_argument("--url", required=True, help="the board's address ([instance] board_url)")
    p.add_argument("--repo-dir", default=".")
    p.add_argument("--cookie", default=os.environ.get("RELEASE_LIVE_GUARD_COOKIE", ""), help="the render cookie file")
    p.add_argument("--remote", default="origin")
    p.add_argument("--retry-seconds", type=float, default=30)
    p.add_argument("--dry-run", action="store_true", help="check, and say what would be opened; write nothing")
    try:
        a = p.parse_args(argv)
    except SystemExit as e:
        return 0 if e.code == 0 else 64
    a.repo_dir = os.path.abspath(a.repo_dir)
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(NOT_REVERTED))   # a timeout still removes the temporary worktree
    try:
        return guard(a)
    except Unchecked as e:
        say(f"could not check PR #{a.pr}: {e}. No revert is opened for a check that did not run")
        return UNCHECKED


if __name__ == "__main__":
    sys.exit(main())
