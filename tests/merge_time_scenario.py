"""Scenario test for the time a release notice gives a merge — fixture data, a real scratch git repository, a stand-in GitHub client, no network.

Covers: the time in "merged at <sha> on <time>" is the pull request's merge time on GitHub (its mergedAt), not the time of the merge commit on main. The merge queue makes that commit when it
starts building a group, up to an hour before the pull request merges, so the commit's time is wrong. Every reader that prints the time gives GitHub's: the release call (client.py released, an
own and another repository's pull request), the sweep of releases (sweep-released), the step proof of a release step, of a merge step and of a release step of another repository, and the event wait
on a release (this repository's and another's). The time is read once for each pull request (kept: a merge never moves), through the one reader of a pull request's state (pr_state.merged). GitHub
that does not answer, or an answer with no time, never fails the notice: it gives the merge commit's time as before, and says so in one log line.

    tests/run-suite merge_time      → exit 0 / 1"""
import contextlib, io, json, os, re, sys, pathlib, subprocess, time, logging
SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _scratch, _instance
tmp = _scratch.mkdtemp(prefix="mergetimetest-"); T = pathlib.Path(tmp)
toml = _instance.apply(_instance.base_toml())
toml = toml.replace('session_links = "~/.local/state/salamander/fleet"', 'session_links = ""', 1); assert 'session_links = ""' in toml   # never the host's sala store
for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"),
                 ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"), ("project_touch", f"{tmp}/touch"), ("rules", f"{tmp}/RULES.md"), ("timezone", "Asia/Dubai")):
    toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
toml, n = re.subn(r'(?m)^prefixes = .*$', 'prefixes = ["[work] ", "[home] "]', toml); assert n == 1
(T / "stackshot.toml").write_text(toml, encoding="utf-8")
(T / "RULES.md").write_text("# rules\n\n" + "- a rule the connector serves, long enough to count as a rulebook.\n" * 20, encoding="utf-8")
os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off", STACKSHOT_FLEET_DIR=f"{tmp}/fleet"); os.environ.pop("STACKSHOT_URL", None)
for d in ("store/a", "fleet/a", "state/anchor-hub", "state/releases", "brain/projects"): (T / d).mkdir(parents=True)
U = {n: f"00000000-0000-4000-8000-00000000000{i}" for i, n in enumerate(("home-builder", "home-back"), 1)}
now = time.time()
(T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "testbox", "claude": "1.0.0"}))
(T / "fleet/a/sessions.json").write_text(json.dumps({U[n]: {"name": n, "machine": "a", "seen": now} for n in U}))
(T / "store/projects.json").write_text(json.dumps({"pages": {"projects/alpha": {"title": "Alpha", "name": "Alpha", "org": "home", "tags": [], "type": "project", "session": "home-builder",
                                                                                 "status": "active", "board": [], "board_open": 0,
                                                                                 "agents": {"home-builder": "the front", "home-back": "the back"}, "back_agents": {"home-back": "the back"}}}}))
(T / "brain/projects/alpha.md").write_text("---\ntitle: Alpha\nagents:\n  home-builder: the front\n  background:\n    home-back: the back\n---\n\n# Alpha\n")
REPO = "example-owner/stackshot"; SIB = "example-owner/sibling"
def url(n, repo=REPO): return f"https://github.com/{repo}/pull/{n}"
def key(n, repo=REPO): return f"{repo}#{n}"

# ---- the checkouts: merge commits made at COMMIT, the time of the queue's group; GitHub's merge time of each pull request is later (REAL)
COMMIT = 1_796_000_000
def real(n): return COMMIT + 2580 + 60 * n      # 43 minutes and more after the commit: the minute differs in the notice
def iso(ts): return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(ts))
genv = {**os.environ, "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1", "HOME": tmp, "GIT_COMMITTER_DATE": f"{COMMIT} +0000", "GIT_AUTHOR_DATE": f"{COMMIT} +0000"}
def mk(cwd):
    def g(*a): return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.com", *a], cwd=cwd, env=genv, capture_output=True, text=True, check=True).stdout.strip()
    return g
def merges(path, nums):
    path.mkdir(); g = mk(path); g("init", "-q", "-b", "main"); (path / "f").write_text("0"); g("add", "f"); g("commit", "-qm", "base")
    out = {}
    for n in nums:
        g("checkout", "-qb", f"topic{n}"); (path / "f").write_text(str(n)); g("commit", "-qam", f"change {n}")
        g("checkout", "-q", "main"); g("merge", "-q", "--no-ff", "-m", f"Merge pull request #{n} from example-owner/topic{n}", f"topic{n}"); out[n] = g("rev-parse", "HEAD")
    return out
OWN = merges(T / "repo", (41, 43, 45, 49, 51))       # in last-good, then #47: merged after it (main's run still going)
G = mk(T / "repo"); G("checkout", "-qb", "topic47"); (T / "repo/f").write_text("47"); G("commit", "-qam", "change 47"); G("checkout", "-q", "main")
G("merge", "-q", "--no-ff", "-m", "Merge pull request #47 from example-owner/topic47", "topic47"); OWN[47] = G("rev-parse", "HEAD")
SC = T / "sib"; SIBM = merges(SC, (7,))
(T / "state/releases/last-good").write_text(OWN[51] + "\n")

# ---- a stand-in for GitHub's pull request read: what pr_state.merged asks the client for; a pull request in DOWN does not answer, one in NOTIME answers with no merge time
DOWN, NOTIME, ASKED = set(), set(), []
class FakeGH:
    repo_id = 0
    def request(self, method, path, **kw):
        m = re.fullmatch(r"/repos/(.+)/pulls/(\d+)", path); assert method == "GET" and m, (method, path)
        k = key(int(m.group(2)), m.group(1)); ASKED.append(k)
        if k in DOWN: raise _gh.GitHubDown(503, "stand-in outage")
        return {"number": int(m.group(2)), "state": "closed", "merged": True, "merged_at": None if k in NOTIME else iso(real(int(m.group(2))))}

sys.path.insert(0, STACK); logging.disable(logging.INFO)
fails = []; ran = []
def check(name, cond, got=None):
    ran.append(name)
    if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:700]}" if got is not None else ""))
def rd(i): return json.loads((T / f"store/a/{i}.json").read_text())
from stackshot.web import server
from stackshot.core import config as _cfg
from stackshot.github import ghsync as _gh
from stackshot.github import pr_state as _prs
from stackshot.service import checks as checks_svc, proofs as proofs_svc, released as released_svc, released_live as rlive_svc, event_waits as evwaits_svc, stall as stall_svc, telling
from stackshot.web import publish as _web_publish
from stackshot.web.tools import anchors as _wt_anchors, route as _wt_route
_web_publish._publish = _wt_anchors._publish = _wt_route._publish = lambda: None
released_svc._OWN_REPO[:] = [REPO]
rlive_svc.HERE = T / "repo"
telling.tell_woken = lambda *a, **k: None
FAKE = FakeGH()
checks_svc.check_gh = lambda repo: FAKE      # the one place a pull request is read: never the network

def item(i, nxt, **meta):
    (T / f"store/a/{i}.json").write_text(json.dumps({"id": str(i), "subject": f"[home] item {i}", "description": "- A thing. It lives here. Done when done.", "status": "open",
                                                       "updated": now - 3600, "state_updated": now - 3600, "confirmed": now - 3600,
                                                       "metadata": {"owner": U["home-builder"], "mover": U["home-builder"], "project": "projects/alpha", "next": nxt, **meta}}))
def phase(*items, anchors=()):
    for f in (T / "store/a").glob("*.json"): f.unlink()
    for i, nxt, meta in items: item(i, nxt, **meta)
    (T / "store/next-id").write_text("90")
    (T / "store/anchors.json").write_text(json.dumps({"projects/alpha": [{"url": u, "items": [f"a{i}" for i in ids], "added": 1, "by": "t"} for u, ids in anchors]}))
    _prs.reset(); [getattr(rlive_svc, nm, {}).clear() for nm in ("MERGED_AT", "MERGED_AT_SAID")]; rlive_svc.PROOF_GIT.clear(); evwaits_svc.EVW_SEEN[0] = None; ASKED.clear(); DOWN.clear(); NOTIME.clear()
when = stall_svc.stall_when
check("the stand-in's two times differ in the notice's words", when(real(41)) != when(COMMIT) and all(when(real(n)) != when(COMMIT) for n in (7, 43, 45, 47, 49, 51)), (when(real(41)), when(COMMIT)))
def shows(name, text, n):
    check(f"{name}: the notice gives GitHub's merge time, not the merge commit's", when(real(n)) in text and when(COMMIT) not in text, text)
merged_time = getattr(rlive_svc, "merged_time", lambda *a, **k: None)      # absent before the fix: the checks below fail, they do not stop the run
def eventwait(i, event, **meta): return (i, "home-back: wait", {"wait_kind": "event", "wait_event": event, "ask_by": "2099-01-02", "mover": U["home-back"], "needs": [], **meta})

try:
    # ---- 1. release.sh's call (released.py), for this repository's pull request and another repository's
    phase((1, "home-builder: release PR #41", {}), anchors=[(url(41), [1])])
    released_svc.released(url(41), sha=OWN[41])
    shows("released (this repository)", rd(1)["metadata"].get("reason", ""), 41)
    check("…read once from GitHub, through the one reader (the shared record carries the time)", ASKED == [key(41)] and _prs._SHARED[key(41)].get("merged_at") == real(41), (ASKED, _prs._SHARED.get(key(41))))
    _cfg.CFG["released"] = {"repos": {SIB: {"checkout": str(SC)}}}
    phase((2, f"home-builder: release PR {url(7, SIB)}", {}))
    released_svc.released(url(7, SIB), sha=SIBM[7])
    shows("released (another repository's pull request)", rd(2)["metadata"].get("reason", ""), 7)
    _cfg.CFG.pop("released", None)

    # ---- 2. the sweep of releases (released.py sweep_released)
    phase((3, "home-builder: release PR #43", {}), anchors=[(url(43), [3])])
    released_svc.sweep_released()
    shows("sweep-released", rd(3)["metadata"].get("reason", ""), 43)

    # ---- 3. the step proofs (proofs.py): a release step, a merge step (merged in HEAD, not yet in last-good), a release step of another repository
    _cfg.CFG["released"] = {"repos": {SIB: {"checkout": str(SC)}}}
    phase((4, "home-builder: release PR #45", {}), (5, "home-builder: merge PR #47", {}), (6, f"home-builder: release PR {url(7, SIB)}", {}), anchors=[(url(45), [4]), (url(47), [5])])
    proofs_svc.sweep_proofs()
    shows("step proof of a release step", rd(4)["metadata"].get("reason", ""), 45)
    shows("step proof of a merge step", rd(5)["metadata"].get("reason", ""), 47)
    shows("step proof of another repository's release step", rd(6)["metadata"].get("reason", ""), 7)
    check("…each pull request read once", sorted(ASKED) == sorted([key(45), key(47), key(7, SIB)]), ASKED)

    # ---- 4. the event waits (event_waits.py): the catch-up for a release of this repository and of another
    phase(eventwait(7, f"pr_released {key(49)}"), eventwait(8, f"pr_released {key(7, SIB)}"))
    fired = evwaits_svc.evwait_poll(now=now)
    check("the event waits on a release fire", set(fired) == {"a7", "a8"}, fired)
    shows("event wait on a release (this repository)", ((rd(7)["metadata"].get("woke") or {}).get("what", "")), 49)
    shows("event wait on a release (another repository)", ((rd(8)["metadata"].get("woke") or {}).get("what", "")), 7)
    _cfg.CFG.pop("released", None)

    # ---- 5. the time is kept: a pull request read once is not read again, and GitHub going down later changes nothing
    phase((9, "home-builder: release PR #49", {}), anchors=[(url(49), [9])])
    t1 = merged_time(REPO, 49, COMMIT)
    DOWN.add(key(49)); asked = len(ASKED)
    check("a kept merge time is given again with no read, whether or not GitHub answers", t1 == real(49) and merged_time(REPO, 49, COMMIT) == real(49) and len(ASKED) == asked, (t1, ASKED))

    # ---- 6. the fallback: GitHub down, or an answer with no merge time: the merge commit's time, one log line, the notice still goes
    for what, bad in (("GitHub does not answer", DOWN), ("GitHub's answer has no merge time", NOTIME)):
        phase((10, "home-builder: release PR #51", {}), anchors=[(url(51), [10])])
        bad.add(key(51))
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            released_svc.released(url(51), sha=OWN[51])
        reason = rd(10)["metadata"].get("reason", "")
        check(f"fallback ({what}): the release still settles the item, with the merge commit's time", rd(10)["status"] == "completed" and when(COMMIT) in reason and when(real(51)) not in reason, (rd(10)["status"], reason))
        lines = [l for l in err.getvalue().splitlines() if "merge time" in l]
        check(f"fallback ({what}): one log line says the commit's time is shown, and names the pull request", len(lines) == 1 and key(51) in lines[0] and "merge commit" in lines[0], err.getvalue())
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            merged_time(REPO, 51, COMMIT)
        check(f"fallback ({what}): asked again, it does not repeat the log line", "merge time" not in err.getvalue(), err.getvalue())
finally:
    _cfg.CFG.pop("released", None)

print(f"{len(ran) - len(fails)}/{len(ran)} passed" + (f" — FAILED: {', '.join(fails)}" if fails else ""))
sys.exit(1 if fails else 0)
