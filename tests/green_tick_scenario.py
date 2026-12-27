"""Scenario test for the green pull request pass (service/green_tick.py): a pull request that is green and mergeable, tied to a live item, and neither queued nor waiting is told to the item's mover after
`[green_pr] minutes`, once an hour, and goes up the one ladder when it still sits there; a pull request that is queued (a marker, auto-merge), waited on (a stored wait on the item), a draft, not green for long
enough, merged meanwhile or given a new head restarts or drops its clock; and an item whose `next` line says it waits for a pull request while no wait is stored is flagged once. GitHub is a fake client
(`checks_svc.check_gh` replaced), the mover's pane a fake push script, the time a fake clock passed to every pass; the scratch folder is the suite's own (tests/_scratch.py: removed and locked while it runs).

  1  the pull request pass: the alarm, the hourly repeat, the clocks, the quiet cases, the ladder
  2  the next-line check
  11 the release feeder's waiting list: what it will queue by itself is quiet, a stale record, another head and a hold are not; one waiting in the release box's queue is quiet
  7  a pull request held on purpose (`Release: hold (<tag>: <why>)`): its own alarm, a wake tag, an unheld one as before, an unverified hold quiet for the first 30 minutes

    tests/run-suite green_tick       -> exit 0 / 1"""
import datetime, json, os, re, sys, pathlib, time, logging
SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _scratch, _instance, _env
tmp = _scratch.mkdtemp(prefix="greentick-"); T = pathlib.Path(tmp)
toml = _instance.apply(pathlib.Path(STACK, "stackshot.example.toml").read_text(encoding="utf-8"))
_env.write(tmp, toml, prefixes=True, transcripts=("no-such-root", "transcripts"), person=True, require_marks=False)
for d in ("store/a", "fleet/a", "state", "brain/projects", "transcripts/-home-x", "cli"): (T / d).mkdir(parents=True)
NAMES = ("home-front", "team-back", "home-docs", "home-peer", "home-stew", "home-fleet")
U = {n: f"00000000-0000-4000-8000-0000000000{i:02d}" for i, n in enumerate(NAMES, 1)}
now0 = time.time()
(T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "testbox", "claude": "1.0.0", "online": {"ok": True, "since": "2026-01-01T00:00:00Z"}}))
(T / "fleet/a/sessions.json").write_text(json.dumps({u: {"name": n, "machine": "a"} for n, u in U.items()}))
ALPHA = {"home-front": "the front", "home-docs": "keeps the pages", "team-back": "builds, merges and releases the code"}
(T / "store/projects.json").write_text(json.dumps({"pages": {"projects/alpha": {"title": "x", "name": "x", "org": "home", "tags": [], "type": "project", "session": "home-stew", "status": "active", "board": [], "board_open": 0,
                                                                              "agents": ALPHA, "back_agents": {k: ALPHA[k] for k in ("home-docs", "team-back")}}}}))
(T / "brain/projects/alpha.md").write_text("---\ntitle: alpha\ndisplay-name: home-stew\nagents:\n  home-front: the front\n  background:\n    home-docs: keeps the pages\n    team-back: builds, merges and releases the code\n---\n\n# alpha\n\n## Current state\n\nSTATE-OF-ALPHA: the sample task is in progress.\n\n<!-- timeline -->\n\n## Timeline\n", encoding="utf-8")
(T / "store/next-id").write_text("1"); (T / "store/anchors.json").write_text("{}")
MIN = 60.0; H = 3600.0
fails = []; ran = []
def check(name, cond, got=None):
    ran.append(name)
    if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:300]}" if got is not None else ""))
sys.path.insert(0, STACK); sys.path.insert(0, os.path.join(STACK, "tools")); logging.disable(logging.INFO)
from stackshot.web import server, wiring; from stackshot.web.tools import anchors as _wt_anchors; from stackshot.web.tools import route as _wt_route; from stackshot.service import writes
from stackshot.service import checks as checks_svc, green_tick as gt, stall as stall_svc, telling
from stackshot.service import store as _service_store
from stackshot.core import config as _cfg
from stackshot.web import publish as _web_publish
_env.no_publish()
PUSHLOG = T / "push.log"
(T / "fakepush.py").write_text(f"import sys, json\na = sys.argv[1:]\nif a[:1] == ['--from']: a = a[2:]\nopen({str(PUSHLOG)!r}, 'a').write(json.dumps(a) + '\\n')\nprint('delivered → ' + a[0])\n")
telling.PUSH = [sys.executable, str(T / "fakepush.py")]
THREADS = []
_real_tell = telling.tell_woken
TAGS = {}      # the tag each notice went out under, by its text
def _tell(gid, owner, note, tag="wake", **kw):
    TAGS[note] = tag
    th = _real_tell(gid, owner, note, tag, **kw)
    if th: THREADS.append(th)
    return th
telling.tell_woken = _tell
def drain():
    while THREADS: THREADS.pop(0).join(30)
def pushes(): return [json.loads(l) for l in PUSHLOG.read_text().splitlines()] if PUSHLOG.exists() else []
def green_msgs(who="home-peer", needle="has been green and mergeable"): return [p for p in pushes() if p[0] == U[who] and needle in p[1]]
_cfg.CFG["model"] = {}; _cfg.CFG["stall"] = {}; _cfg.CFG["check"] = {"github_minutes": 0}; _cfg.CFG["green_pr"] = {"repos": ["acme/widgets"], "minutes": 30}
_cfg.CFG.setdefault("fleet", {})["operator_session"] = "home-fleet"
_cfg.CFG.setdefault("github", {})["issues_letter"] = "a"

class _Clock:
    t = None
    def __getattr__(self, n): return getattr(time, n)
    def time(self): return time.time() if self.t is None else self.t
CLK = _Clock(); gt.time = writes.time = stall_svc.time = CLK

def put(i, mover="home-peer", **meta):
    base = {"owner": U["home-front"], "project": "projects/alpha", "next": f"{mover}: do the thing", "state": "doing", "needs": [mover], "mover": mover}
    base.update(meta)
    at = now0 - 60 * MIN
    (T / f"store/a/{i}.json").write_text(json.dumps({"id": str(i), "subject": f"[home] item {i}", "description": "- A thing\n- It lives here\n- Done when done", "status": "open", "updated": at, "state_updated": at,
                                                       "confirmed": at, "activity": at, "written_at": at, "written_by": "home-front", "metadata": base}))
def rd(i): return json.loads((T / f"store/a/{i}.json").read_text())
def mt(i): return rd(i)["metadata"]
def history(i): return [e["text"] for e in (mt(i).get("stall") or {}).get("log", [])]
def waits_after(i, dep):
    d_ = rd(i); d_["metadata"].pop("state", None); d_["metadata"].pop("needs", None); d_["metadata"]["after"] = [dep]; (T / f"store/a/{i}.json").write_text(json.dumps(d_))

class Hub:
    """GitHub as the pass sees it: the open list, the detail of each pull request, a down switch."""
    def __init__(self): self.prs = {}; self.down = False; self.reads = []; self.queue = []; self.queue_by = {}; self.queue_mode = "ok"; self.gql = []; self.runs = {}; self.wf = {}; self.wf_mode = "ok"; self.comments = {}; self.comments_down = False; self.tl = []; self.tl_mode = "ok"; self.events = {}; self.state = {}
    def pr(self, n, ref, sha="s1", state="clean", draft=False, auto=None, merged=False, tail="", mergeable=None, base="main"):
        self.prs[n] = {"number": n, "body": f"Why\n\nSee board#{ref}.{tail}", "head": {"sha": sha}, "draft": draft, "state": "closed" if merged else "open", "merged": merged, "mergeable_state": state, "auto_merge": auto, "mergeable": mergeable, "base": {"ref": base}}
    repo_id = 0
    def repo_path(self, rest=""): return f"/repos/acme/widgets{rest}"
    def request(self, method, path, body=None, params=None, etag=False, **k):
        self.reads.append(path)
        if self.down:
            from stackshot.github import ghsync as G
            raise G.GitHubDown(503, "down")
        if path.endswith("/graphql"):
            from stackshot.github import ghsync as G
            if "timelineItems" in body["query"]:      # the queue events of the tied pull requests: recorded apart from the queue reads
                self.tl.append(body)
                if self.tl_mode == "down": raise G.GitHubDown(503, "down")
                if self.tl_mode == "errors": return {"errors": [{"message": "rate limited"}], "data": None}
                asked_ = [int(x) for x in re.findall(r"pullRequest\(number: (\d+)\)", body["query"])]
                return {"data": {"repository": {f"p{n}": {"state": self.state.get(n, "OPEN"), "timelineItems": {"nodes": self.events.get(n, [])[-1:]}} for n in asked_}}}
            self.gql.append(body)
            if self.queue_mode == "down": raise G.GitHubDown(503, "down")
            if self.queue_mode == "error": raise G.GitHubError(502, "bad gateway")
            if self.queue_mode == "errors": return {"errors": [{"message": "rate limited"}], "data": None}
            if self.queue_mode == "none": return {"data": {"repository": {"mergeQueue": None}}}
            if self.queue_mode == "garbage": return {"data": "x"}
            v_ = body["variables"]; q_ = self.queue_by.get(v_["branch"], self.queue if v_["branch"] == "main" else []); off_ = int(v_.get("after") or 0)      # the queue of the asked branch, 100 entries a page, the cursor is the offset
            return {"data": {"repository": {"mergeQueue": {"entries": {"pageInfo": {"hasNextPage": off_ + 100 < len(q_), "endCursor": str(off_ + 100)}, "nodes": [{"pullRequest": {"number": n}} for n in q_[off_:off_ + 100]]}}}}}
        if path.endswith("/check-runs"): return {"check_runs": [c if isinstance(c, dict) else {"name": "suite", "conclusion": c} for c in self.runs.get(path.split("/")[-2], [])]}
        if path.endswith("/actions/runs"):
            from stackshot.github import ghsync as G
            if self.wf_mode == "down": raise G.GitHubDown(503, "down")
            if self.wf_mode == "refused": raise G.GitHubError(403, "Resource not accessible by integration")
            return {"workflow_runs": self.wf.get(params["head_sha"], [])}
        if path.endswith("/comments"):
            if self.comments_down:
                from stackshot.github import ghsync as G
                raise G.GitHubError(502, "bad gateway")
            at_ = (int(params.get("page", 1)) - 1) * int(params["per_page"])
            return self.comments.get(int(path.split("/")[-2]), [])[at_:at_ + int(params["per_page"])]
        if path.endswith("/pulls"): return [p for p in self.prs.values() if p["state"] == "open"]
        return self.prs[int(path.rsplit("/", 1)[1])]
HUB = Hub()
_orig_gh = checks_svc.check_gh; checks_svc.check_gh = lambda repo: HUB
def tick(now):
    CLK.t = now; gt.LAST[0] = 0.0
    try:
        got = gt.green_tick(now)
    finally:
        CLK.t = None
    drain()
    return got
def prs_state(): return json.loads((T / "state/green-pr.json").read_text())["prs"] if (T / "state/green-pr.json").exists() else {}
KEY = "acme/widgets#"
try:
    # ================================================================ 1  the pull request pass
    put(1); HUB.pr(11, 1)
    tick(now0)
    check("a pull request first seen green starts its clock and tells no one", prs_state().get(KEY + "11", {}).get("since") == now0 and not green_msgs(), prs_state())
    tick(now0 + 20 * MIN)
    check("green for 20 minutes (under the 30): no notice", not green_msgs() and not history(1), (green_msgs(), history(1)))
    got = tick(now0 + 31 * MIN)
    msgs = green_msgs()
    check("green for 31 minutes, unqueued, no wait: the mover is told once, with the pull request, the minutes and what to do", len(msgs) == 1 and f"PR {KEY}11 has been green and mergeable for 31 min and is not queued or waiting" in msgs[0][1]
          and "pr_released" in msgs[0][1] and got == ["a1"], (msgs, got))
    check("…and the item carries a History line", any("PR acme/widgets#11 has been green and mergeable for 31 min" in h for h in history(1)), history(1))
    tick(now0 + 50 * MIN)
    check("the same pull request is not told again within the hour (ladder off: the hourly notice is all)", len(green_msgs()) == 1, green_msgs())
    tick(now0 + 31 * MIN + 61 * MIN)
    check("a second notice follows after the hour", len(green_msgs()) == 2, green_msgs())
    check("the ladder is off: no ladder entry is made", stall_svc.stall_load().get("a1") is None, stall_svc.stall_load())

    # queued: a marker, then auto-merge
    put(2); HUB.pr(12, 2)
    mk = gt.marker_path("acme/widgets", 12); mk.parent.mkdir(parents=True, exist_ok=True); mk.write_text("queued\n")
    tick(now0 + 200 * MIN); tick(now0 + 260 * MIN)
    check("a pull request with a queued marker file is never told, however long it is green", not green_msgs(needle=f"{KEY}12") and prs_state()[KEY + "12"].get("since") is None, (green_msgs(needle=f"{KEY}12"), prs_state().get(KEY + "12")))
    old = now0 - 20 * H; os.utime(mk, (old, old))
    tick(now0 + 270 * MIN); tick(now0 + 305 * MIN)
    check("…a marker nobody touched for six hours is not read: the clock starts and the notice comes", len(green_msgs(needle=f"{KEY}12")) == 1, green_msgs(needle=f"{KEY}12"))
    put(3); HUB.pr(13, 3, auto={"enabled_by": "bot"})
    tick(now0 + 300 * MIN); tick(now0 + 340 * MIN)
    check("a pull request GitHub shows auto-merge on is queued: no notice", not green_msgs(needle=f"{KEY}13"), green_msgs(needle=f"{KEY}13"))
    # release.sh's own queue: <state>/releases/queue, a PR number a line, for the repository release.sh serves (the origin of [paths] repo)
    import subprocess
    subprocess.run(["git", "init", "-q", tmp], check=True); subprocess.run(["git", "-C", tmp, "remote", "add", "origin", "https://github.com/acme/widgets.git"], check=True); gt._ORIGIN.clear()
    check("the repository release.sh serves is read off the origin of [paths] repo", gt._own_repo() == "acme/widgets", gt._own_repo())
    rq = T / "state/releases/queue"; rq.parent.mkdir(parents=True, exist_ok=True); rq.write_text("3\n21\nnot-a-number\n")
    put(70); HUB.pr(21, 70); put(71); HUB.pr(22, 71)
    tick(now0 + 350 * MIN); tick(now0 + 390 * MIN)
    check("a pull request in release.sh's queue file is queued: no notice and no clock; one not in it is told", not green_msgs(needle=f"{KEY}21") and prs_state()[KEY + "21"].get("since") is None and len(green_msgs(needle=f"{KEY}22")) == 1, (green_msgs(needle=f"{KEY}21"), green_msgs(needle=f"{KEY}22")))
    check("the queue file is read as numbers, one a line, and a missing file is no queue", gt.release_queue() == {3, 21} and (rq.unlink() or gt.release_queue() == set()), None)
    gt._ORIGIN[str(_cfg.path("paths", "repo"))] = "other/repo"; rq.write_text("22\n")
    check("…a number in the queue file is of release.sh's own repository only: another repository's pull request of that number is not queued", not gt.queued("acme/widgets", 22, None, now0) and gt.queued("other/repo", 22, None, now0), None)
    gt._ORIGIN.clear(); rq.unlink()
    check("auto-merge makes a pull request queued without a marker or a queue file", gt.queued("acme/widgets", 99, {"enabled_by": "bot"}, now0) and not gt.queued("acme/widgets", 99, None, now0), None)
    # a damaged state file: a record that is no object, or whose clock is no number
    sp = T / "state/green-pr.json"; kept_state = sp.read_text(); sp.write_text(json.dumps({"prs": {"a/b#1": "x", "a/b#2": {"sha": "s", "since": "soon", "alarm_at": 5}, "a/b#3": {"sha": "s", "since": 12.5}, "a/b#4": [1], "a/b#5": {"sha": "s"}}, "flags": {}}))
    st_ = gt._load_state()
    check("a state record that is no object is dropped and one whose clock is no number loses its clock (the others are kept), so one bad record stops no pass",
          set(st_["prs"]) == {"a/b#2", "a/b#3", "a/b#5"} and "since" not in st_["prs"]["a/b#2"] and "alarm_at" not in st_["prs"]["a/b#2"] and st_["prs"]["a/b#3"]["since"] == 12.5, st_)
    try: tick(now0 + 395 * MIN); ok_ = True
    except Exception as e_: ok_ = False; print(e_)
    check("…and a pass over such a file runs", ok_, None)
    kept_ = json.loads(kept_state); [kept_["prs"].pop(k_, None) for k_ in (KEY + "21", KEY + "22")]; sp.write_text(json.dumps(kept_))
    HUB.prs.pop(21); HUB.prs.pop(22); (T / "store/a/70.json").unlink(); (T / "store/a/71.json").unlink()      # the section's pull requests are gone before the ladder section

    # a wait stored on the item
    put(4); put(40); HUB.pr(14, 4); waits_after(4, "a40")
    tick(now0 + 400 * MIN); tick(now0 + 440 * MIN)
    check("a pull request whose item has a stored wait (after another open item) is never told, and keeps no clock", not green_msgs(needle=f"{KEY}14") and KEY + "14" not in prs_state(), (green_msgs(needle=f"{KEY}14"), prs_state()))

    # draft, not green, a new head
    put(5); HUB.pr(15, 5, draft=True); put(6); HUB.pr(16, 6, state="blocked")
    tick(now0 + 500 * MIN); tick(now0 + 560 * MIN)
    check("a draft pull request and one that is not clean (blocked) get no green notice (the draft is told by the feeder-skipped alarm, section 5)", not green_msgs(needle=f"PR {KEY}15 has been green") and not green_msgs(needle=f"PR {KEY}16 has been green"), green_msgs(needle=f"{KEY}1"))
    put(7); HUB.pr(17, 7, sha="aaa")
    tick(now0 + 600 * MIN); HUB.pr(17, 7, sha="bbb"); tick(now0 + 620 * MIN)
    check("a new head commit restarts the clock", prs_state()[KEY + "17"] == {"sha": "bbb", "since": now0 + 620 * MIN}, prs_state()[KEY + "17"])
    tick(now0 + 640 * MIN)
    check("…so 20 minutes after the new head there is still no notice, and 31 minutes after it there is one", not green_msgs(needle=f"{KEY}17"), green_msgs(needle=f"{KEY}17"))
    tick(now0 + 652 * MIN)
    check("…(31 minutes after the new head)", len(green_msgs(needle=f"{KEY}17")) == 1, green_msgs(needle=f"{KEY}17"))
    HUB.pr(17, 7, sha="bbb", state="blocked"); tick(now0 + 660 * MIN); HUB.pr(17, 7, sha="bbb"); tick(now0 + 670 * MIN)
    check("a pull request that stops being green loses its clock; green again it starts anew", prs_state()[KEY + "17"] == {"sha": "bbb", "since": now0 + 670 * MIN}, prs_state()[KEY + "17"])

    # merged meanwhile; GitHub down
    HUB.pr(11, 1, merged=True)
    tick(now0 + 700 * MIN)
    check("a pull request merged meanwhile (gone from the open list): its state is cleared", KEY + "11" not in prs_state(), prs_state())
    HUB.down = True; before = dict(prs_state()); tick(now0 + 710 * MIN); HUB.down = False
    check("GitHub down: the records are left as they were", prs_state() == before and len(before) > 0, (prs_state(), before))

    # the ladder
    _cfg.CFG["ladder"] = {"enabled": True}
    put(8); HUB.pr(18, 8)
    tick(now0 + 800 * MIN); tick(now0 + 832 * MIN)
    n1 = len(green_msgs(needle=f"{KEY}18"))
    check("ladder on: the first notice goes to the mover at 32 minutes, with no ladder entry yet", n1 == 1 and stall_svc.stall_load().get("a8") is None, (n1, stall_svc.stall_load()))
    tick(now0 + 850 * MIN)
    check("…it is not entered before another 30 minutes", stall_svc.stall_load().get("a8") is None, stall_svc.stall_load())
    tick(now0 + 863 * MIN)
    e = stall_svc.stall_load().get("a8")
    check("…and still green, unqueued and unwaited 31 minutes after the notice, the item enters the ladder (the existing quiet entry)", bool(e) and e.get("mover") and any("ladder goes on" in h for h in history(8)), (e, history(8)))
    ent = dict(e or {}); tick(now0 + 880 * MIN)
    check("…once: a later pass does not enter it again", stall_svc.stall_load().get("a8") == ent, (stall_svc.stall_load().get("a8"), ent))
    _cfg.CFG["ladder"] = {}

    # the repositories read: the configured ones and those of pull requests anchored to open items
    cfg_ = dict(_cfg.CFG["green_pr"]); _cfg.CFG["green_pr"] = {"repos": ["Acme/Widgets/"]}
    (T / "store/anchors.json").write_text(json.dumps({"projects/alpha": [{"url": "https://github.com/acme/gadgets/pull/5", "items": ["a1"]}, {"url": "https://github.com/acme/closed-one/pull/6", "items": ["a999"]}]}))
    try: repos_ = gt.green_repos()
    finally: _cfg.CFG["green_pr"] = cfg_; (T / "store/anchors.json").write_text("{}")
    check("the repositories read are the configured ones (canonical, deduplicated) and those of pull requests anchored to open items, not a closed or missing item's", sorted(repos_) == ["acme/gadgets", "acme/widgets"], repos_)

    # ================================================================ 2  the next-line check
    put(20, next="home-peer: waits for PR 482 to be released"); put(21, next="home-peer: waits for PR 482 to be released", after=["a40"]); put(22, next="home-peer: wire the thing")
    put(23, next="home-peer: Waits on salamander PR #77, then ship")
    d_ = rd(21); d_["metadata"].pop("state", None); d_["metadata"].pop("needs", None); (T / "store/a/21.json").write_text(json.dumps(d_))
    HUB.prs.clear()
    got = tick(now0 + 900 * MIN)
    f20 = green_msgs(needle="no wait is stored")
    check("a next line that says the step waits for a PR, with no wait on the item, flags the item once: a notice to its mover and a History line", "a20" in got and "a23" in got and len(f20) == 2 and any("waits for PR 482" in p[1] for p in f20)
          and any("waits for PR 482" in h and "event wait" in h for h in history(20)), (got, f20))
    check("…an item with a wait stored (after) is not flagged, nor one whose next line says no such thing", "a21" not in got and "a22" not in got and not history(21) and not history(22), (got, history(21), history(22)))
    tick(now0 + 960 * MIN)
    check("…and the same wording is not flagged twice", len(green_msgs(needle="no wait is stored")) == 2, green_msgs(needle="no wait is stored"))
    d_ = rd(20); d_["metadata"]["next"] = "home-peer: waits for PR 483"; (T / "store/a/20.json").write_text(json.dumps(d_))
    tick(now0 + 970 * MIN)
    check("…a new wording is flagged again", len(green_msgs(needle="no wait is stored")) == 3, green_msgs(needle="no wait is stored"))
    check("the pattern is conservative: only waits for/on [the] [repo] PR n", all(gt.WAITS_FOR_PR.search(s) for s in ("waits for PR 482", "wait on the stackshot PR #5", "Waits for salamander PR 9"))
          and not any(gt.WAITS_FOR_PR.search(s) for s in ("PR 482 is merged", "waits for review", "waits for the release of 5", "wait for PR")), None)
    check("the pattern reads a list of PRs and a repository word before PR: waits for PRs 12 and 13, waits for the widgets PR 3", all(gt.WAITS_FOR_PR.search(s) for s in ("waits for PRs 12 and 13", "home-peer: waits for widgets PR 3", "Waits on the widgets PR #4")), None)
    check("…and not a line where nobody waits, or one that says it no longer does (any more)", not any(gt.WAITS_FOR_PR.search(s) for s in ("nobody waits for PR 5 any more", "nobody waits for PR 5", "it waits for PR 5 any more", "no one else; nobody still waits on PR 6")), None)

    # ================================================================ 3  GitHub's merge queue
    T0 = now0 + 1000 * MIN
    put(80); HUB.pr(40, 80); HUB.queue = [40]
    tick(T0); g0_ = len(HUB.gql); tick(T0 + 31 * MIN); g1_ = len(HUB.gql) - g0_
    check("a green pull request that is an entry of its repository's merge queue is queued: no notice, no clock", not green_msgs(needle=f"{KEY}40") and not history(80) and prs_state()[KEY + "40"].get("since") is None, (green_msgs(needle=f"{KEY}40"), prs_state().get(KEY + "40")))
    check("…the queue was asked once a pass for the repository, with the repository's name and the main branch", g1_ == 1 and "mergeQueue" in HUB.gql[0]["query"] and HUB.gql[0]["variables"] == {"org": "acme", "repo": "widgets", "branch": "main"}, (g1_, HUB.gql[:1]))
    put(81); HUB.pr(41, 81); HUB.queue = [40, 99]
    tick(T0 + 40 * MIN); tick(T0 + 72 * MIN)
    check("a green pull request that is not in the merge queue is told as before", len(green_msgs(needle=f"{KEY}41")) == 1 and not green_msgs(needle=f"{KEY}40"), (green_msgs(needle=f"{KEY}41"), green_msgs(needle=f"{KEY}40")))
    check("…and the first notice's wording is unchanged", f"PR {KEY}41 has been green and mergeable for 32 min and is not queued or waiting" in green_msgs(needle=f"{KEY}41")[0][1], green_msgs(needle=f"{KEY}41"))
    for i_, mode_ in enumerate(("down", "error", "errors", "none", "garbage")):
        n_ = 50 + i_; put(100 + i_); HUB.pr(n_, 100 + i_); HUB.queue = [n_]; HUB.queue_mode = mode_
        tick(T0 + (100 + 100 * i_) * MIN); tick(T0 + (132 + 100 * i_) * MIN)
        check(f"the merge queue answer failing ({mode_}) is unknown, not queued: the notice still goes", len(green_msgs(needle=f"{KEY}{n_}")) == 1, (mode_, green_msgs(needle=f"{KEY}{n_}")))
    HUB.queue_mode = "ok"; HUB.queue = []
    check("queued() reads the entries it is given and nothing when they are unknown", gt.queued("acme/widgets", 7, None, now0, {7, 8}) and not gt.queued("acme/widgets", 7, None, now0, {8}) and not gt.queued("acme/widgets", 7, None, now0, None), None)
    HUB.queue = [3, 4]; HUB.queue_mode = "ok"; ok_ = gt._queue_entries("acme/widgets"); HUB.queue_mode = "down"; bad_ = gt._queue_entries("acme/widgets"); HUB.queue_mode = "ok"; HUB.queue = []
    check("the entries of a repository's queue are read as numbers, and an answer that fails is None (unknown), never raised", ok_ == {3, 4} and bad_ is None, (ok_, bad_))

    # a queue of more than 100 entries is read by its cursor: a pull request past position 100 is queued, not told
    T2 = T0 + 800 * MIN
    put(210); HUB.pr(60, 210); HUB.queue = list(range(1000, 1230)) + [60]; g0_ = len(HUB.gql)
    tick(T2); tick(T2 + 31 * MIN); g1_ = len(HUB.gql) - g0_
    check("a green pull request at position 231 of its merge queue is queued: no notice, no clock (the queue is read page by page)", not green_msgs(needle=f"{KEY}60") and not history(210) and prs_state()[KEY + "60"].get("since") is None, (green_msgs(needle=f"{KEY}60"), prs_state().get(KEY + "60")))
    check("…the queue of 231 is three pages of 100 a read (two reads in the two passes), the cursor of each page sent with the next", g1_ == 6 and [q_["variables"].get("after") for q_ in HUB.gql[g0_:g0_ + 3]] == [None, "100", "200"], (g1_, [q_["variables"] for q_ in HUB.gql[g0_:g0_ + 3]]))
    HUB.queue = [1, 2]; HUB.gql.clear(); short_ = gt._queue_entries("acme/widgets"); short_calls_ = len(HUB.gql)
    check("a queue of 100 or fewer is one page", short_ == {1, 2} and short_calls_ == 1, (short_, short_calls_))
    HUB.queue = list(range(1000, 1000 + 100 * gt.QUEUE_PAGES + 50)); HUB.gql.clear(); long_ = gt._queue_entries("acme/widgets")
    check("a queue longer than QUEUE_PAGES pages is read as far as the bound and the read stops there", long_ is not None and len(long_) == 100 * gt.QUEUE_PAGES and len(HUB.gql) == gt.QUEUE_PAGES, (len(long_ or ()), len(HUB.gql)))
    HUB.queue = []; HUB.gql.clear()
    # the queue read is of the branch the pull request merges into
    HUB.prs.clear(); put(211); HUB.pr(62, 211, base="release/1"); HUB.queue = []; HUB.queue_by = {"release/1": [62]}      # in the queue of release/1, not in main's
    tick(T2 + 100 * MIN); tick(T2 + 131 * MIN)
    check("a green pull request that merges into another branch is looked for in that branch's merge queue: queued there, no notice", not green_msgs(needle=f"{KEY}62") and not history(211) and any(q_["variables"]["branch"] == "release/1" for q_ in HUB.gql) and not any(q_["variables"]["branch"] == "main" for q_ in HUB.gql), (green_msgs(needle=f"{KEY}62"), [q_["variables"] for q_ in HUB.gql]))
    put(212); HUB.pr(63, 212, base="release/1"); HUB.queue = [63]; HUB.queue_by = {}      # main's queue holds it, its own branch's does not: told
    tick(T2 + 200 * MIN); tick(T2 + 232 * MIN)
    check("…and one that sits in main's queue but merges into release/1 is not queued", len(green_msgs(needle=f"{KEY}63")) == 1, green_msgs(needle=f"{KEY}63"))
    HUB.queue = []; HUB.queue_by = {}; HUB.gql.clear(); HUB.prs.clear()
    # which item is owned by an anchor
    K_ = KEY + "7"
    check("_tellable: an item that an anchor ties to the pull request owns it (not told: the items that only mention it); no owner by body or anchor: every tied item",
          gt._tellable({"refs": []}, K_, {"a210": "w", "a211": "w"}, {"a211": {K_}}) == ["a211"] and gt._tellable({"refs": []}, K_, {"a211": "w", "a210": "w"}, {"a211": {KEY + "8"}}) == ["a210", "a211"]
          and gt._tellable({"refs": []}, K_, {"a210": "w", "a211": "w"}, {"a999": {K_}}) == ["a210", "a211"], None)
    check("_tellable: the tied items come in numeric order of their ids, not the order of their characters (99 before 100)", gt._tellable({"refs": []}, K_, {"a100": "w", "a99": "w", "a7": "w", "a1000": "w"}, {}) == ["a7", "a99", "a100", "a1000"], None)
    (T / "store/anchors.json").write_text(json.dumps({"projects/alpha": [{"url": "https://github.com/acme/widgets/pull/64", "items": ["a213"]}]}))
    put(213); put(214); say_ = rd(214); say_["description"] = "- Mentions PR 64 in passing\n- Done when done"; (T / "store/a/214.json").write_text(json.dumps(say_)); HUB.pr(64, 9999)
    tick(T2 + 400 * MIN); tick(T2 + 431 * MIN)
    check("a pull request tied to an item by an anchor of that item is told to that item only, not to the other item whose words mention it", len(history(213)) == 1 and not history(214), (history(213), history(214)))
    (T / "store/anchors.json").write_text("{}"); HUB.prs.clear()

    # ================================================================ 4  which item is told
    (T / "store/anchors.json").write_text(json.dumps({"projects/alpha": [{"url": "https://github.com/acme/widgets/pull/5", "items": []}]}))      # a project-wide anchor: the project speaks of acme/widgets, so a bare number in an item's words names a pull request of it
    T1 = now0 + 2000 * MIN
    def say(i, text): d_ = rd(i); d_["description"] = text; (T / f"store/a/{i}.json").write_text(json.dumps(d_))
    put(190); say(190, "- Mentions PR 43 in passing\n- Done when done"); put(191); HUB.pr(43, 191)
    tick(T1); tick(T1 + 31 * MIN)
    check("a pull request whose body names an item is told to that item, not to another item whose words only mention its number (the lower id)", len(history(191)) == 1 and not history(190), (history(190), history(191)))
    put(192); waits_after(192, "a40"); put(193); say(193, "- Mentions PR 44 in passing\n- Done when done"); HUB.pr(44, 192)
    tick(T1 + 100 * MIN); tick(T1 + 131 * MIN)
    check("a pull request whose body names an item that waits is that item's stated wait: another item's words mentioning its number do not turn it into a notice", not history(192) and not history(193), (history(192), history(193)))
    put(194); say(194, "- Mentions PR 45 in passing\n- Done when done"); HUB.pr(45, 999)
    tick(T1 + 200 * MIN); tick(T1 + 231 * MIN)
    check("a pull request whose body names no item of the board is still tied by an item's words (as before)", len(history(194)) == 1, history(194))
    (T / "store/anchors.json").write_text("{}")

    # ================================================================ 5  a pull request the release feeder skips (conflict, failed check, draft)
    T2 = now0 + 3000 * MIN
    def skip_msgs(n, who="home-peer"): return green_msgs(who, needle=f"PR {KEY}{n} has been skipped by the release feeder")
    def skips(): return json.loads((T / "state/green-pr.json").read_text()).get("skipped", {})
    put(300); HUB.pr(60, 300, state="dirty", mergeable=False)
    tick(T2)
    check("a conflicting pull request an item names: first seen, the record has the first-seen time and the reason, no notice yet", skips().get(KEY + "60", {}).get("since") == T2 and skips()[KEY + "60"].get("reason") == "conflict" and not skip_msgs(60), skips())
    tick(T2 + 29 * MIN)
    check("…29 minutes on: still no notice", not skip_msgs(60) and not history(300), (skip_msgs(60), history(300)))
    got = tick(T2 + 31 * MIN)
    check("…31 minutes on: a conflict sends no session notice (the conflict wake owns it) and the item is still acted on", not skip_msgs(60) and got == ["a300"], (skip_msgs(60), got))
    check("…and the item carries a History line", any("skipped by the release feeder for 31 min: it conflicts with main" in h for h in history(300)), history(300))
    tick(T2 + 100 * MIN); tick(T2 + 300 * MIN)
    check("…the History line is written once only, however long it stays skipped, and still no notice", not skip_msgs(60) and len(history(300)) == 1, (skip_msgs(60), history(300)))
    check("a conflicting pull request is not a green one: no green notice", not green_msgs(needle=f"{KEY}60 has been green"), None)
    HUB.pr(60, 300, state="clean", mergeable=True)
    tick(T2 + 310 * MIN)
    check("the pull request turns clean: its record clears", KEY + "60" not in skips(), skips())
    HUB.pr(60, 300, state="dirty", mergeable=False)
    tick(T2 + 320 * MIN); tick(T2 + 340 * MIN)
    check("…and when it conflicts again the clock starts afresh (from first read as skipped again), no instant notice", skips()[KEY + "60"]["since"] == T2 + 320 * MIN and not skip_msgs(60) and len(history(300)) == 1, (skips(), skip_msgs(60), history(300)))
    tick(T2 + 351 * MIN)
    check("…and the History line is written again after its 30 minutes, still with no notice", not skip_msgs(60) and len(history(300)) == 2, (skip_msgs(60), history(300)))

    put(301); HUB.pr(61, 301, state="unstable")
    tick(T2 + 400 * MIN); tick(T2 + 420 * MIN); b4_ = len(skip_msgs(61)); tick(T2 + 431 * MIN)
    check("a pull request with a failed check (GitHub: unstable) is told after 30 minutes and not before, once", b4_ == 0 and len(skip_msgs(61)) == 1 and "a required check failed" in skip_msgs(61)[0][1], (b4_, skip_msgs(61)))
    put(302); HUB.pr(62, 302, state="blocked", sha="s62"); HUB.runs["s62"] = ["success", "failure"]
    tick(T2 + 500 * MIN); r0_ = len(HUB.reads); tick(T2 + 520 * MIN); b4_ = len(skip_msgs(62)); early_ = [r for r in HUB.reads[r0_:] if r.endswith("/check-runs")]; tick(T2 + 531 * MIN)
    check("a blocked pull request whose check run failed is told after 30 minutes, once; the check runs are read only when it is due", b4_ == 0 and len(skip_msgs(62)) == 1 and not early_ and any(r.endswith("/check-runs") for r in HUB.reads[r0_:]), (b4_, skip_msgs(62), early_))
    put(303); HUB.pr(63, 303, state="blocked", sha="s63"); HUB.runs["s63"] = ["success", None]
    tick(T2 + 600 * MIN); tick(T2 + 640 * MIN); tick(T2 + 700 * MIN)
    check("a blocked pull request with no failed check (pending, or waiting for a review) is not told: out of scope", not skip_msgs(63) and not history(303), (skip_msgs(63), history(303)))
    # a check run again in a new check suite (an edited PR body) leaves the old row listed: only the newest of each check decides
    def row(i, suite, conclusion, name="clean-text"):
        return {"id": i, "name": name, "conclusion": conclusion, "check_suite": {"id": suite}, "app": {"id": 15368, "slug": "github-actions"}}
    def flow(suite, workflow, event="pull_request"): return {"check_suite_id": suite, "workflow_id": workflow, "event": event}
    def blocked(item, n, at, rows, flows, mode="ok"):
        put(item); HUB.pr(n, item, state="blocked", sha=f"s{n}"); HUB.runs[f"s{n}"] = rows; HUB.wf[f"s{n}"] = flows; HUB.wf_mode = mode
        tick(T2 + at * MIN); tick(T2 + (at + 31) * MIN); HUB.wf_mode = "ok"
        return skip_msgs(n)
    got = blocked(311, 71, 710, [row(11, 1, "cancelled"), row(12, 2, "success")], [flow(1, 9), flow(2, 9)])
    check("superseded: a canceled run that a newer run of the same check replaced is no failed check", not got and not history(311), got)
    got = blocked(312, 72, 711, [row(11, 1, "success"), row(12, 2, "failure")], [flow(1, 9), flow(2, 9)])
    check("superseded: the newest run of a check failing is told", len(got) == 1, got)
    got = blocked(313, 73, 712, [row(11, 1, "failure"), row(12, 2, "success")], [flow(1, 9), flow(2, 10)])
    check("superseded: two workflows that share a job name are two checks", len(got) == 1, got)
    got = blocked(314, 74, 713, [row(11, 1, "failure"), row(12, 2, "success")], [flow(1, 9, "push"), flow(2, 9)])
    check("superseded: two events of one workflow are two checks", len(got) == 1, got)
    got = blocked(315, 75, 714, [row(11, 1, "failure"), row(12, 2, "success")], [flow(2, 9)])
    check("superseded: a run whose workflow is not listed is not replaced by a guess", len(got) == 1, got)
    got = blocked(316, 76, 715, [row(11, 1, "failure"), row(12, 2, "success")], [], mode="refused")
    check("superseded: workflow runs refused: the failed row still counts", len(got) == 1, got)
    got = blocked(317, 77, 716, [row(11, 1, "cancelled"), row(12, 2, "success")], [flow(1, 9), flow(2, 9)], mode="down")
    check("superseded: workflow runs unreadable for now: nothing is told yet", not got, got)
    got = blocked(318, 78, 717, [row(11, 1, "failure", "shard"), row(12, 1, "success", "shard")], [flow(1, 9)])
    check("superseded: two rows of one name in one check suite both count (a failed matrix job beside a passing one)", len(got) == 1, got)
    other = {"app": {"id": 7, "slug": "other-ci"}}
    got = blocked(319, 79, 718, [{**row(11, 1, "failure", "scan"), **other}, {**row(12, 1, "success", "scan"), **other}], [])
    check("superseded: …and so do another app's", len(got) == 1, got)
    put(304); HUB.pr(64, 304, draft=True, state="draft")
    tick(T2 + 800 * MIN); tick(T2 + 820 * MIN); b4_ = len(skip_msgs(64)); tick(T2 + 831 * MIN); tick(T2 + 900 * MIN)
    check("a draft pull request is told after 30 minutes and not before, once", b4_ == 0 and len(skip_msgs(64)) == 1 and "it is a draft" in skip_msgs(64)[0][1], (b4_, skip_msgs(64)))
    put(305); HUB.pr(65, 305, state="dirty", mergeable=False)
    tick(T2 + 1000 * MIN); HUB.pr(65, 305, state="unstable"); tick(T2 + 1010 * MIN)
    check("the reason changing (conflict, then a failed check) keeps the first-seen time and takes the new reason", skips()[KEY + "65"]["since"] == T2 + 1000 * MIN and skips()[KEY + "65"]["reason"] == "check", skips()[KEY + "65"])
    tick(T2 + 1031 * MIN)
    check("…and the notice names the reason it has then", len(skip_msgs(65)) == 1 and "a required check failed" in skip_msgs(65)[0][1], skip_msgs(65))
    put(306); HUB.pr(66, 306, state="dirty", mergeable=False, tail="\n\nRelease: hold (design: the owner has not chosen)")
    tick(T2 + 1100 * MIN); tick(T2 + 1140 * MIN); tick(T2 + 1200 * MIN)
    check("a pull request held with `Release: hold` never alarms, and keeps no record", not skip_msgs(66) and not history(306) and KEY + "66" not in skips(), (skip_msgs(66), skips()))
    HUB.pr(67, 999, state="dirty", mergeable=False)
    tick(T2 + 1300 * MIN); tick(T2 + 1340 * MIN); tick(T2 + 1400 * MIN)
    check("a skipped pull request no item names is never told, and keeps no record", not any("skipped by the release feeder" in p[1] for p in pushes() if f"{KEY}67" in p[1]) and KEY + "67" not in skips(), skips())
    put(307); HUB.pr(68, 307, state="dirty", mergeable=False)
    tick(T2 + 1500 * MIN); HUB.prs[68]["state"] = "closed"; tick(T2 + 1540 * MIN)
    check("a pull request that closed is dropped: no notice, no record", not skip_msgs(68) and KEY + "68" not in skips(), (skip_msgs(68), skips()))
    put(308); HUB.pr(69, 308, state="dirty", mergeable=False, sha="old"); tick(T2 + 1600 * MIN); HUB.pr(69, 308, state="dirty", mergeable=False, sha="new"); tick(T2 + 1625 * MIN); tick(T2 + 1640 * MIN)
    check("a new head commit restarts the clock", not skip_msgs(69) and skips()[KEY + "69"]["since"] == T2 + 1625 * MIN, (skip_msgs(69), skips()[KEY + "69"]))

    # ================================================================ 6  a green pull request whose verification verdict is FAIL
    T3 = now0 + 6000 * MIN
    HUB.prs.clear(); _cfg.CFG.setdefault("anchor_hub", {})["github_login"] = "app-bot[bot]"
    HEAD, OLD = "a" * 40, "b" * 40
    def said(outcome, head=HEAD, who="app-bot[bot]", assoc="CONTRIBUTOR"): return {"body": f"verify: {outcome} patch-id={'c' * 40} head={head}\n\nnotes", "user": {"login": who}, "author_association": assoc}
    def comment_reads(n): return [r for r in HUB.reads if r.endswith(f"/issues/{n}/comments")]
    def green_for_31(n, t, *comments):
        put(400 + n); HUB.pr(n, 400 + n, sha=HEAD); HUB.comments[n] = list(comments)
        tick(t); tick(t + 31 * MIN)
        got = (len(green_msgs(needle=f"PR {KEY}{n} has been green")), len(history(400 + n)))
        HUB.prs.pop(n)
        return got
    got_ = green_for_31(70, T3, said("FAIL"))
    check("a green, unqueued pull request whose verdict for its current head is FAIL is not told, and its item gets no History line", got_ == (0, 0), got_)
    for n_, outcome_ in ((71, "PASS"), (72, "PASS+NOTES")):
        got_ = green_for_31(n_, T3 + (n_ - 70) * 100 * MIN, said(outcome_))
        check(f"…one whose verdict is {outcome_} is told", got_ == (1, 1), got_)
    got_ = green_for_31(73, T3 + 300 * MIN, said("FAIL", head=OLD))
    check("a FAIL for an older head does not silence a newer head", got_ == (1, 1), got_)
    got_ = green_for_31(74, T3 + 400 * MIN, said("FAIL"), said("PASS"))
    check("a PASS newer than a FAIL on the same head is told", got_ == (1, 1), got_)
    got_ = green_for_31(75, T3 + 500 * MIN, said("PASS"), said("FAIL"))
    check("a FAIL newer than a PASS on the same head is not", got_ == (0, 0), got_)
    got_ = green_for_31(76, T3 + 600 * MIN, said("FAIL", who="stranger", assoc="NONE"))
    check("a stranger's FAIL line silences nothing", got_ == (1, 1), got_)
    got_ = green_for_31(77, T3 + 700 * MIN, said("FAIL", who="a-maintainer", assoc="MEMBER"))
    check("a FAIL by the repository's own side counts", got_ == (0, 0), got_)
    got_ = green_for_31(78, T3 + 800 * MIN, *([{"body": "talk", "user": {"login": "x"}}] * 100), said("FAIL"))
    check("a FAIL past the first page of comments is read", got_ == (0, 0), got_)
    HUB.comments_down = True
    got_ = green_for_31(79, T3 + 900 * MIN, said("FAIL"))
    HUB.comments_down = False
    check("a comment list that cannot be read changes nothing: the pull request is told", got_ == (1, 1), got_)
    put(480); HUB.pr(80, 480, sha=HEAD); HUB.comments[80] = [said("FAIL")]; t_ = T3 + 1000 * MIN
    tick(t_); tick(t_ + 20 * MIN); early_ = len(comment_reads(80))
    check("the comments are not read before a notice is due", early_ == 0, early_)
    tick(t_ + 31 * MIN); tick(t_ + 32 * MIN); tick(t_ + 39 * MIN)
    check("…and after a FAIL they are read at most every ten minutes", len(comment_reads(80)) == 1, comment_reads(80))
    HUB.comments[80].append(said("PASS")); tick(t_ + 42 * MIN)
    check("…so a later PASS on the same head is told", len(green_msgs(needle=f"PR {KEY}80 has been green")) == 1, green_msgs(needle=f"{KEY}80"))
    _cfg.CFG["ladder"] = {"enabled": True}
    HUB.comments[80].append(said("FAIL")); tick(t_ + 75 * MIN)
    check("a FAIL posted after the first notice keeps the item off the ladder", stall_svc.stall_load().get("a480") is None, stall_svc.stall_load().get("a480"))
    _cfg.CFG["ladder"] = {}; HUB.prs.pop(80)
    # ================================================================ 7  a pull request held on purpose
    from stackshot.service import wake_route as _wr
    T4 = now0 + 9000 * MIN
    HUB.prs.clear()
    def told(n, needle): return [p for p in pushes() if p[0] == U["home-peer"] and f"{KEY}{n} " in p[1] and needle in p[1]]
    def tag_of(n):
        got_ = [t for note, t in TAGS.items() if f"{KEY}{n} " in note]
        return got_[-1] if got_ else None
    put(490); HUB.pr(90, 490, tail="\n\nRelease: hold (design: the owner has not chosen the wording)")
    put(491); HUB.pr(91, 491)
    put(492); HUB.pr(92, 492, tail="\n\nRelease: hold (unverified: waits for the verifier)")
    tick(T4); tick(T4 + 29 * MIN)
    check("7 held and unheld pull requests alike: nothing is told before the 30 minutes (an unverified hold included)", not told(90, "") and not told(91, "") and not told(92, ""), pushes())
    tick(T4 + 31 * MIN)
    held_ = told(90, "held on purpose")
    check("7a a held green pull request: the alarm says it is held on purpose, names the tag and why, and the owner of the hold",
          len(held_) == 1 and "design" in held_[0][1] and "the owner has not chosen the wording" in held_[0][1] and "home-peer owns the hold" in held_[0][1] and "not queued or waiting" not in held_[0][1], told(90, ""))
    check("7a …the item's History says it too", any("held on purpose" in h and "design: the owner has not chosen the wording" in h for h in history(490)), history(490))
    check("7b the held alarm goes out under a tag that is a wake (wake_route.WAKE_TAGS), so a busy pane is routed, not handed input text", tag_of(90) in _wr.WAKE_TAGS, (tag_of(90), _wr.WAKE_TAGS))
    check("7b …and the green alarm's own tag is a wake too", tag_of(91) == "green_pr" and tag_of(91) in _wr.WAKE_TAGS, (tag_of(91), _wr.WAKE_TAGS))
    check("7c an unheld green unqueued pull request keeps today's alarm", len(told(91, "has been green and mergeable for 31 min and is not queued or waiting")) == 1 and not told(91, "held on purpose"), told(91, ""))
    check("7d an unverified hold is quiet before 30 minutes and then alarmed as a hold, with its tag and why", len(told(92, "held on purpose")) == 1 and "unverified" in told(92, "")[0][1] and "waits for the verifier" in told(92, "")[0][1], told(92, ""))
    tick(T4 + 60 * MIN)
    check("7 the hold notice is told once an hour, not every pass", len(told(90, "held on purpose")) == 1, told(90, ""))
    tick(T4 + 92 * MIN)
    check("7 …and again when the hour has passed", len(told(90, "held on purpose")) == 2, told(90, ""))
    _cfg.CFG["ladder"] = {"enabled": True}; tick(T4 + 130 * MIN); tick(T4 + 140 * MIN)
    check("7 a held pull request never goes up the ladder", stall_svc.stall_load().get("a490") is None, stall_svc.stall_load().get("a490"))
    _cfg.CFG["ladder"] = {}
    put(493); HUB.pr(93, 493); T5 = T4 + 500 * MIN
    tick(T5); tick(T5 + 40 * MIN); n_ = len(told(93, ""))
    HUB.pr(93, 493, tail="\n\nRelease: hold (cost: a new bill)"); tick(T5 + 45 * MIN); tick(T5 + 60 * MIN)
    check("7 a hold written after the pull request went green waits its own 30 minutes", len(told(93, "")) == n_ and not told(93, "held on purpose"), told(93, ""))
    tick(T5 + 80 * MIN)
    check("7 …and then is told as a hold", len(told(93, "held on purpose")) == 1, told(93, ""))
    HUB.prs.clear()

    # ================================================================ 8  an anchored pull request of a repository nothing here releases
    T6 = now0 + 12000 * MIN
    UP = "upstream/proj#"
    cfg_ = dict(_cfg.CFG["green_pr"]); _cfg.CFG["green_pr"] = {"repos": [], "minutes": 30}      # the anchors alone name the repository; acme/widgets is not listed
    (T / "store/anchors.json").write_text(json.dumps({"projects/alpha": [{"url": f"https://github.com/upstream/proj/pull/{n}", "items": [f"a{405 + n}"]} for n in range(95, 100)]}))
    for n_, kw_ in ((95, {"state": "unstable"}), (96, {"state": "draft", "draft": True}), (97, {"state": "dirty", "mergeable": False}), (98, {"state": "blocked", "sha": "s98"}), (99, {})):
        put(405 + n_); HUB.pr(n_, 405 + n_, **kw_)
    HUB.runs["s98"] = ["failure"]
    def skipped_told(n): return [p for p in pushes() if f"PR {UP}{n} has been skipped" in p[1]] + [h for h in history(405 + n) if "skipped by the release feeder" in h]
    r0_ = len(HUB.reads); tick(T6); tick(T6 + 31 * MIN)
    for n_, what_ in ((95, "a failed check"), (96, "a draft"), (97, "a conflict"), (98, "a blocked one with a failed check")):
        check(f"8 {what_} in a repository nothing here releases: no 'skipped by the release feeder' notice, History line or record", not skipped_told(n_) and f"{UP}{n_}" not in skips(), (skipped_told(n_), skips()))
    check("8 …and its check runs are not read", not any(r.endswith("/check-runs") for r in HUB.reads[r0_:]), HUB.reads[r0_:])
    check("8 …while its green pull request is still told (that notice does not speak of the feeder)", any(f"PR {UP}99 has been green and mergeable" in p[1] for p in pushes()), pushes()[-5:])
    _cfg.CFG["released"] = {"repos": {"upstream/proj": {"checkout": "/srv/proj"}}}
    tick(T6 + 40 * MIN); tick(T6 + 72 * MIN)
    check("8 a repository [released.repos] lists is one the feeder's notice is for: the failed check is told", len(skipped_told(95)) == 2, skipped_told(95))
    _cfg.CFG.pop("released"); _cfg.CFG["green_pr"] = cfg_; (T / "store/anchors.json").write_text("{}"); HUB.prs.clear()
    (T / "store/anchors.json").write_text("{}"); HUB.prs.clear()

    # ================================================================ 9  a pull request another board anchors: its bare ids are not read as this board's
    T7 = now0 + 14000 * MIN
    (T / "boards/dev/store").mkdir(parents=True)
    (T / "boards/dev/stackshot.toml").write_text(f'[paths]\nstore = "{T}/boards/dev/store"\nstate = "{T}/boards/dev/state"\n', encoding="utf-8")
    (T / "boards/dev/store/anchors.json").write_text(json.dumps({"projects/x": [{"url": "https://github.com/acme/widgets/pull/120"}]}))
    _cfg.CFG["board_create"] = {"boards_dir": str(T / "boards")}
    for n_ in (120, 121): put(400 + n_); HUB.pr(n_, 400 + n_)
    tick(T7); tick(T7 + 31 * MIN)
    def green_told(n): return [p for p in pushes() if f"PR acme/widgets#{n} has been green" in p[1]]
    check("9 a bare id in the body of a pull request another board anchors ties no item of this board; one nobody else anchors still does", not green_told(120) and len(green_told(121)) == 1, (green_told(120), green_told(121)))
    _cfg.CFG.pop("board_create"); HUB.prs.clear()

    # ================================================================ 10  a pull request that leaves the merge queue unmerged
    T8 = now0 + 16000 * MIN
    def iso(t): return datetime.datetime.fromtimestamp(int(t), datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    def hm(t): return datetime.datetime.fromtimestamp(int(t), _cfg.tz()).strftime("%H:%M")
    def added(t): return {"__typename": "AddedToMergeQueueEvent", "createdAt": iso(t)}
    def removed(t, reason="merge_conflict"): return {"__typename": "RemovedFromMergeQueueEvent", "createdAt": iso(t), "reason": reason}
    def qlines(i): return [e["text"] for e in mt(i).get("timeline", []) if "merge queue" in e["text"]]
    def qhist(i): return [h for h in history(i) if "merge queue" in h]
    put(600); HUB.pr(300, 600); HUB.events[300] = [added(T8 - 5 * MIN)]
    tick(T8)
    check("10 a pull request in the queue: no queue line", not qlines(600) and not qhist(600), (qlines(600), qhist(600)))
    HUB.events[300] += [removed(T8 + 1 * MIN)]
    tick(T8 + 5 * MIN)
    first_ = f"{gt._rlive.pr_shown(KEY + '300')} removed from the merge queue {hm(T8 + 1 * MIN)} (a merge conflict with main)"
    check("10 a removal is written on the tied item with GitHub's reason and the time of the removal: a timeline line and a History line", qlines(600) == [first_] and len(qhist(600)) == 1 and "left the merge queue unmerged" in qhist(600)[0], (qlines(600), qhist(600), first_))
    tick(T8 + 10 * MIN); (T / "state/green-pr.json").unlink(); tick(T8 + 15 * MIN)
    check("10 …once: later passes, and a pass with no state of its own left (a restart), write nothing more", qlines(600) == [first_] and len(qhist(600)) == 1, (qlines(600), qhist(600)))
    HUB.events[300] += [added(T8 + 16 * MIN)]
    tick(T8 + 20 * MIN); tick(T8 + 25 * MIN)
    check("10 queued again after the line: one line says it is back, so the item does not read as removed", len(qlines(600)) == 2 and qlines(600)[1].endswith(f"back in the merge queue {hm(T8 + 16 * MIN)}"), qlines(600))
    HUB.events[300] += [removed(T8 + 26 * MIN, "failed_checks")]
    tick(T8 + 30 * MIN); tick(T8 + 35 * MIN)
    check("10 …and a second removal is a second line", len(qlines(600)) == 3 and "(the merge group failed its required checks)" in qlines(600)[2], qlines(600))

    HUB.prs.clear()
    for n_ in (301, 302, 303, 304, 305, 306): put(300 + n_); HUB.pr(n_, 300 + n_)
    HUB.events.update({301: [removed(T8 + 39 * MIN, "merged")], 302: [removed(T8 + 39 * MIN, "manual")], 303: [removed(T8 + 39 * MIN, None)], 304: [removed(T8 + 39 * MIN, "Something_New (x)")],
                       305: [removed(T8 - 7 * H)], 306: [added(T8 + 39 * MIN)]})
    HUB.state[302] = "MERGED"
    tick(T8 + 40 * MIN)
    check("10 a removal because it merged is none, and neither is one of a pull request that has merged", not qlines(601) and not qhist(601) and not qlines(602), (qlines(601), qlines(602)))
    check("10 a reason GitHub does not give is said", len(qlines(603)) == 1 and qlines(603)[0].endswith("(GitHub gave no reason)"), qlines(603))
    check("10 a reason that is not known is quoted, in plain characters", len(qlines(604)) == 1 and qlines(604)[0].endswith('(GitHub gives the reason as "something_new x")'), qlines(604))
    check("10 a removal older than six hours is not written, and a re-queue with no removal line before it writes nothing", not qlines(605) and not qlines(606), (qlines(605), qlines(606)))

    HUB.prs.clear(); put(610); put(640); waits_after(610, "a640"); HUB.pr(310, 610); HUB.events[310] = [removed(T8 + 44 * MIN, "manual")]
    put(611, next="home-peer: land PR 311"); waits_after(611, "a640"); HUB.pr(311, 9999); HUB.events[311] = [removed(T8 + 44 * MIN)]
    put(612); HUB.pr(312, 612, draft=True); HUB.events[312] = [removed(T8 + 44 * MIN)]
    HUB.tl.clear(); tick(T8 + 45 * MIN)
    check("10 an item that waits gets the line when the pull request is firmly tied to it", len(qlines(610)) == 1 and "(removed from the queue by hand)" in qlines(610)[0], qlines(610))
    check("10 …not by a stray mention of its words; a draft gets none; and only the tied, open pull request is asked about", not qlines(611) and not qlines(612) and len(HUB.tl) == 1
          and re.findall(r"pullRequest\(number: (\d+)\)", HUB.tl[0]["query"]) == ["310"], (qlines(611), qlines(612), HUB.tl[:2]))
    HUB.prs.clear(); HUB.pr(313, 9999); HUB.tl.clear(); tick(T8 + 50 * MIN)
    check("10 with no pull request tied to an item, GitHub is not asked", not HUB.tl, HUB.tl)

    HUB.prs.clear(); put(620); HUB.pr(320, 620); HUB.events[320] = [removed(T8 + 54 * MIN)]
    for i_, mode_ in enumerate(("down", "errors")):
        HUB.tl_mode = mode_; tick(T8 + (55 + i_) * MIN)
        check(f"10 the query failing ({mode_}) writes nothing", not qlines(620), qlines(620))
    HUB.tl_mode = "ok"; tick(T8 + 60 * MIN)
    check("10 …and the next pass that reads it writes the line", len(qlines(620)) == 1, qlines(620))
    HUB.tl.clear(); HUB.events = {}; gt._queue_events("acme/widgets", list(range(1, 121)))
    check("10 the pull requests of a repository are asked about fifty a query", [len(re.findall(r"pullRequest\(number:", b["query"])) for b in HUB.tl] == [50, 50, 20], len(HUB.tl))
    HUB.prs.clear(); HUB.state.clear()

    # ================================================================ 11  the release feeder's waiting list
    T9 = now0 + 20000 * MIN
    import time as _real_time      # core/release_running.py keeps the real clock
    _cfg.CFG["ladder"] = {"enabled": True}
    HUB.prs.clear(); HUB.events = {}; put(700); HUB.pr(330, 700)
    fr = T / "state/releases/feeder/acme__widgets"; fr.parent.mkdir(parents=True, exist_ok=True)
    def fed(waiting, at):
        fr.write_text(json.dumps({"stamp": 1, "waiting": waiting})); os.utime(fr, (at, at))
    told = lambda: green_msgs(needle=f"{KEY}330 has been green")
    for m_ in (0, 40, 110, 180):
        fed({"330": "s1"}, T9 + m_ * MIN); tick(T9 + m_ * MIN)
    check("11 a pull request the release feeder says it will queue: no notice, no History line, no ladder, no clock", not told() and not history(700) and stall_svc.stall_load().get("a700") is None
          and prs_state()[KEY + "330"].get("since") is None, (told(), history(700), prs_state().get(KEY + "330")))
    tick(T9 + 240 * MIN); tick(T9 + 275 * MIN)
    check("11 a record the feeder stopped writing goes stale: the clock starts and the notice comes back", len(told()) == 1, told())
    fed({"330": "s1"}, T9 + 280 * MIN); HUB.pr(330, 700, sha="s2"); tick(T9 + 281 * MIN); fed({"330": "s1"}, T9 + 312 * MIN); tick(T9 + 312 * MIN)
    check("11 a record of another head silences nothing", len(told()) == 2, told())
    HUB.pr(330, 700, sha="s3", tail="\n\nRelease: hold (design: which way)\n"); fed({"330": "s3"}, T9 + 320 * MIN); tick(T9 + 320 * MIN); fed({"330": "s3"}, T9 + 352 * MIN); tick(T9 + 352 * MIN)
    check("11 a pull request whose body holds the release is told as held, whatever the record says", len(green_msgs(needle=f"{KEY}330 is held on purpose")) == 1, green_msgs(needle=f"{KEY}330"))
    HUB.pr(330, 700, sha="s4"); fed({}, T9 + 400 * MIN); tick(T9 + 400 * MIN); fed({}, T9 + 432 * MIN); tick(T9 + 432 * MIN)
    check("11 a pull request the feeder does not list (it holds it) is told as before", len(told()) == 3, told())
    # …and one that already stands in release.sh's queue on the release box (queued by hand, say, so the feeder holds it and does not list it), as the running release told this box
    gt._ORIGIN[str(_cfg.path("paths", "repo"))] = "acme/widgets"
    rr_ = T / "state/releases/running/pr-1"; rr_.parent.mkdir(parents=True, exist_ok=True)
    rr_.write_text(json.dumps({"stamp": 1, "ended": False, "age": None, "tail": "", "queued": [1, 330]}))
    HUB.pr(330, 700, sha="s5"); n_ = len(told()); tick(T9 + 500 * MIN); tick(T9 + 540 * MIN)
    check("11 a pull request waiting in the release queue of the release box: no notice and no clock", len(told()) == n_ and prs_state()[KEY + "330"].get("since") is None, (told()[n_:], prs_state().get(KEY + "330")))
    os.utime(rr_, (_real_time.time() - 400,) * 2); tick(T9 + 541 * MIN); tick(T9 + 575 * MIN)
    check("11 …and told again once no running release says so any more", len(told()) == n_ + 1, told()[n_:])
    rr_.unlink(); gt._ORIGIN.clear()
    _cfg.CFG["ladder"] = {}; HUB.prs.clear()
finally:
    checks_svc.check_gh = _orig_gh; gt.time = time

print(f"{len(ran) - len(fails)}/{len(ran)} checks passed")
sys.exit(1 if fails else 0)
