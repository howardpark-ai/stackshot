"""Scenario test for the live line: a pull request tied to an item goes live, and the item shows it with no builder turn — fixture data, no live store, no network.

Covers: release.sh's call after its live check passed (`client.py released --pr <url> --sha <merge> --checked <commit the check passed at>`, service/released.py's `released(..., checked=)`).
The server reads the proof itself, from the checkout: the merge must be in last-good and in HEAD (as for any release) and in the checked commit. Then every open item the pull request is tied to
(merge_tie: an anchor, the item's own words; a waiting, held or owner's-lane item by an anchor only) gets ONE timeline line `PR <n> live <HH:MM> (live check passed at <commit>)` and a History
line, whether it is waiting or not, written by the server under the item lock. The key is stored on the item (`live_seen`), so a repeated call, a double poll and a restart write nothing more.
An item the pull request is not tied to, a closed item and a call with no `checked` write nothing; a release that is not live, a checked commit that does not hold the merge or is no commit, and a pull
request of another repository are refused with nothing written. Nothing is completed, ticked or told: the settle path of `released` is not run. The client verb, its usage, the route, and release.sh's
call after a live check that passed.

    tests/run-suite live_line        → exit 0 / 1"""
import json, os, re, sys, pathlib, subprocess, time, logging, io, contextlib
SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _scratch, _instance
tmp = _scratch.mkdtemp(prefix="livelinetest-"); T = pathlib.Path(tmp)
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
U = {n: f"00000000-0000-4000-8000-00000000000{i}" for i, n in enumerate(("home-builder", "home-other"), 1)}
now = time.time()
(T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "testbox", "claude": "1.0.0"}))
(T / "fleet/a/sessions.json").write_text(json.dumps({U[n]: {"name": n, "machine": "a", "seen": now} for n in U}))
AGENTS = {"projects/alpha": {"home-builder": "the front"}, "projects/beta": {}}
(T / "store/projects.json").write_text(json.dumps({"pages": {p: {"title": p[9:].title(), "name": p[9:].title(), "org": "home", "tags": [], "type": "project",
                                                                 "session": "home-builder", "status": "active", "board": [], "board_open": 0,
                                                                 "agents": AGENTS[p], "back_agents": {}}
                                                             for p in AGENTS}}))
for p in AGENTS:
    k = p[9:]
    (T / f"brain/projects/{k}.md").write_text(f"---\ntitle: {k.title()}\n" + ("agents:\n" + "".join(f"  {a}: {r}\n" for a, r in AGENTS[p].items()) if AGENTS[p] else "")
                                               + f"---\n\n# {k.title()}\n")
REPO = "example-owner/stackshot"
def url(n): return f"https://github.com/{REPO}/pull/{n}"
PR = url(41)


def item(i, nxt, project="projects/alpha", status="open", **meta):
    (T / f"store/a/{i}.json").write_text(json.dumps({"id": str(i), "subject": f"[home] item {i}", "description": "- A thing. It lives here. Done when done.",
                                                       "status": status, "updated": now - 3600, "state_updated": now - 3600, "confirmed": now - 3600,
                                                       "metadata": {"owner": U["home-builder"], "mover": U["home-builder"], "project": project, "next": nxt, **meta}}))


ALL = range(1, 14)
TIED = (1, 2, 3, 4, 6)       # the items PR #41 is tied to and that are open


def fixtures():
    for f in (T / "store/a").glob("*.json"): f.unlink()
    item(1, "home-builder: verify the pages")                                                     # anchored, not waiting
    item(2, "home-builder: verify the pages", hold=True, wake="2099-01-02")                     # anchored, on hold
    item(3, "home-builder: verify the pages", needs=["decision"], ask="Ship it?")                # anchored, waits on the owner's decision
    item(4, "home-builder: release PR #41\nhome-builder: then verify the pages")                # anchored, with its release step
    item(5, "home-builder: verify the pages")                                                     # not anchored, never names PR #41: untied
    item(6, "home-builder: release PR #41")                                                       # not anchored, its own words name the PR in a project that anchors the repository
    item(7, "home-builder: verify the pages", status="completed", outcome="done", reason="earlier")      # anchored, closed
    item(8, "home-builder: verify the pages", project="projects/beta")                           # another project, never names PR #41
    item(9, "home-builder: release PR #41", hold=True, wake="2099-01-02")                       # on hold, only its words name the PR: a stray mention
    item(10, "home-builder: verify the pages")                                                    # anchored to PR #43 only
    item(11, "home-builder: verify the pages")                                                    # anchored to PR #45 only (merged after last-good)
    item(12, "home-builder: verify the pages")                                                    # anchored to PR #41, named by the merge log's body
    item(13, "home-builder: verify the pages")                                                    # a second project's anchor of PR #41
    (T / "store/next-id").write_text("40")
    (T / "store/anchors.json").write_text(json.dumps({"projects/alpha": [
        {"url": PR, "items": ["a1", "a2", "a3", "a4", "a7"], "added": 1, "by": "t"},
        {"url": url(43), "items": ["a10"], "added": 1, "by": "t"}, {"url": url(45), "items": ["a11"], "added": 1, "by": "t"}]}))


# ---- the checkout: merges #41 and #43 are in last-good; #45 is merged after it (main's full run on it still going)
genv = {**os.environ, "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1", "HOME": tmp}
def g(*a): return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.com", *a], cwd=T / "repo", env=genv, capture_output=True, text=True, check=True).stdout.strip()
(T / "repo").mkdir(); g("init", "-q", "-b", "main"); (T / "repo/f").write_text("0"); g("add", "f"); g("commit", "-qm", "base"); BASE = g("rev-parse", "HEAD")
M = {}
for n in (41, 43, 45):
    g("checkout", "-qb", f"topic{n}"); (T / "repo/f").write_text(str(n)); g("commit", "-qam", f"change {n}")
    g("checkout", "-q", "main"); g("merge", "-q", "--no-ff", "-m", f"Merge pull request #{n} from example-owner/topic{n}", f"topic{n}"); M[n] = g("rev-parse", "HEAD")
g("checkout", "-qb", "topic44", BASE); (T / "repo/f").write_text("44"); g("commit", "-qam", "change 44"); OFF_MAIN = g("rev-parse", "HEAD"); g("checkout", "-q", "main")
LAST_GOOD = T / "state/releases/last-good"
LAST_GOOD.write_text(M[43] + "\n")

fixtures()
sys.path.insert(0, STACK); logging.disable(logging.INFO)
fails = []; ran = []
def check(name, cond, got=None):
    ran.append(name)
    if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:600]}" if got is not None else ""))
def rd(i): return json.loads((T / f"store/a/{i}.json").read_text())
def raw(i): return (T / f"store/a/{i}.json").read_text()
def snap(): return {i: raw(i) for i in ALL}
def same(s): return [i for i in s if raw(i) != s[i]]
def lines(i): return [e["text"] for e in rd(i)["metadata"].get("timeline", [])]

from stackshot.web import server
from stackshot.web import publish as _web_publish
from stackshot.core import config as _cfg
from stackshot.core.instance import NAME
from stackshot.service import released as released_svc, released_live as rlive_svc, merge_progress as mprog, telling
from stackshot.anchors import merge_log as _mlog
from stackshot.web.tools import anchors as _wt_anchors
from stackshot.web.tools import route as _wt_route
from fastmcp.exceptions import ToolError
_web_publish._publish = _wt_anchors._publish = _wt_route._publish = lambda: None
released_svc._OWN_REPO[:] = [REPO]
rlive_svc.HERE = T / "repo"
PUSHLOG = T / "push.log"
(T / "fakepush.py").write_text(f"import sys, json\na = sys.argv[1:]\nif a[:1] == ['--from']: a = a[2:]\nopen({str(PUSHLOG)!r}, 'a').write(json.dumps(a) + '\\n')\nprint('delivered → ' + a[0])\n")
telling.PUSH = [sys.executable, str(T / "fakepush.py")]
THREADS = []; _real_tell = telling.tell_woken
def _tell(gid, owner, note, tag="wake", result=None):
    th = _real_tell(gid, owner, note, tag, result)
    if th: THREADS.append(th)
    return th
telling.tell_woken = _tell
def pushes():
    while THREADS: THREADS.pop(0).join(30)
    return [json.loads(l) for l in PUSHLOG.read_text().splitlines()] if PUSHLOG.exists() else []
# the hub's merge log: PR #41's body names item 12 (a tie no anchor makes)
_mlog.path = lambda: T / "state/anchor-hub/merges.jsonl"
(T / "state/anchor-hub/merges.jsonl").write_text(json.dumps({"ts": now - 600, "repo": REPO, "n": 41, "refs": ["a12"]}) + "\n")
def put_anchor13():
    a = json.loads((T / "store/anchors.json").read_text()); a.setdefault("projects/beta", []).append({"url": PR, "items": ["a13"], "added": 1, "by": "t"})
    (T / "store/anchors.json").write_text(json.dumps(a))
put_anchor13()
LIVE_RE = re.compile(rf"^PR #41 live \d\d:\d\d \(live check passed at {M[43][:7]}\)$")

# ---- 1. a release with no live check behind it writes no live line
s0 = snap()
released_svc.released(PR, sha=M[41])
check("released with no `checked` (the settle pass alone) writes no live line on any item", all(not any(" live " in t for t in lines(i)) for i in ALL) and not any("live_seen" in rd(i)["metadata"] for i in ALL))
def quiet():      # a notice of the settle pass above is delivered by a thread of the front gate: wait until the log stops growing
    end = time.time() + 20
    while not pushes() and time.time() < end: time.sleep(0.2)      # the settle pass above tells item 4's mover
    n = -1
    while n != len(pushes()): n = len(pushes()); time.sleep(1.0)
quiet(); fixtures(); put_anchor13()
s0 = snap(); p0 = len(pushes())

# ---- 2. refusals write nothing
for why, call in (("a checked commit that does not hold the merge", lambda: released_svc.released(PR, sha=M[41], checked=BASE)),
                  ("a checked commit that is no commit", lambda: released_svc.released(PR, sha=M[41], checked="deadbeef")),
                  ("a checked commit on a branch main does not hold", lambda: released_svc.released(PR, sha=M[41], checked=OFF_MAIN)),
                  ("a pull request merged after last-good (main's run still going)", lambda: released_svc.released(url(45), sha=M[45], checked=M[45])),
                  ("a pull request of another repository", lambda: released_svc.released("https://github.com/other-owner/other/pull/9", sha=M[41], checked=M[43]))):
    try: call(); check(f"refused: {why}", False)
    except ToolError as e: check(f"refused with nothing written: {why}", str(e).startswith("Refused:") and not same(s0), str(e))

# ---- 3. a dry run says what it would write and writes nothing
r = released_svc.released(PR, sha=M[41], checked=M[43], dry=True)
check("a dry run lists the items it would write a line on and writes nothing", sorted(x["item"] for x in r["live"]) == sorted(f"a{i}" for i in (1, 2, 3, 4, 6, 12, 13)) and all(x["action"] == "would write" for x in r["live"]) and not same(s0), r)

# ---- 4. the live check passed at the merged commit: one line on every tied open item, waiting or not
r = released_svc.released(PR, sha=M[41], checked=M[43])
wrote = sorted(x["item"] for x in r["live"] if x["action"] == "written")
check("every open item PR #41 is tied to is written, and no other", wrote == sorted(f"a{i}" for i in (1, 2, 3, 4, 6, 12, 13)), r)
for i in (1, 2, 3, 4, 6, 12, 13):
    ls = [t for t in lines(i) if " live " in t]
    check(f"item {i}: ONE live line `PR #41 live HH:MM (live check passed at <commit>)`, and the key is stored on the item",
          len(ls) == 1 and LIVE_RE.match(ls[0]) and rd(i)["metadata"].get("live_seen") == [f"{REPO}#41"], (lines(i), rd(i)["metadata"].get("live_seen")))
check("the line's sender is the server's own name, never a session", [e["by"] for e in rd(1)["metadata"]["timeline"] if " live " in e["text"]] == [NAME], rd(1)["metadata"]["timeline"])
check("the proof is on the item as well: a History line names the pull request, the live check and the checked commit",
      any("PR #41 is live (live check passed at " + M[43][:7] + ")" in x["text"] for x in rd(1)["metadata"].get("stall", {}).get("log", [])), rd(1)["metadata"].get("stall"))
for i in (5, 7, 8, 9, 10, 11):
    check(f"item {i} (not tied, closed, a stray mention of a waiting item, or another pull request): untouched byte for byte", raw(i) == s0[i], lines(i))
check("a held item is written by an anchor and a stray mention of its words is not (item 2 yes, item 9 no)", lines(2) and "live_seen" in rd(2)["metadata"] and "live_seen" not in rd(9)["metadata"])
check("nothing is completed, ticked or told: every item keeps its status, no step is marked, nobody got a notice",
      all(rd(i)["status"] == json.loads(s0[i])["status"] and not [x for x in rd(i)["metadata"].get("steps", []) if x.get("status") != "open"] for i in ALL) and len(pushes()) == p0,
      [(i, rd(i)["status"], rd(i)["metadata"].get("steps")) for i in ALL])
s1 = snap()

# ---- 5. a repeat, a double poll and a restart write nothing more
for k in range(2): released_svc.released(PR, sha=M[41], checked=M[43])
r = released_svc.released(PR, sha=M[41], checked=M[43])
check("called again (and again): no item changes, and the answer says each was written already", not same(s1) and not any(x["action"] == "written" for x in r["live"]) and r["live"], r)
live_at = {i: rd(i)["metadata"].get("live_at") for i in (1, 2, 3, 4, 6, 12, 13)}
check("live_at keeps, per pull request, when its live line was written, on every tied item", all(list(v or {}) == [f"{REPO}#41"] and now - 60 < v[f"{REPO}#41"] <= time.time() for v in live_at.values()), live_at)
for i in (1, 3):      # the marker lost (past the kept keys, a hand edit): the line is written again, the first time stands
    d_ = rd(i); d_["metadata"].pop("live_seen", None); (T / f"store/a/{i}.json").write_text(json.dumps(d_))
time.sleep(0.02); released_svc.released(PR, sha=M[41], checked=M[43])
check("a re-run of the live pass moves no stamp already there", all(rd(i)["metadata"].get("live_at") == live_at[i] for i in (1, 2, 3, 4, 6, 12, 13)), {i: rd(i)["metadata"].get("live_at") for i in live_at})
check("the marker is stored on the item: a restart keeps it", all(rd(i)["metadata"].get("live_seen") == [f"{REPO}#41"] for i in (1, 2, 3, 4, 6, 12, 13)))

# ---- 6. a later live check of ANOTHER pull request on the same item adds its own line, once
a = json.loads((T / "store/anchors.json").read_text()); a["projects/alpha"][1]["items"].append("a1"); (T / "store/anchors.json").write_text(json.dumps(a))
released_svc.released(url(43), sha=M[43], checked=M[43]); released_svc.released(url(43), sha=M[43], checked=M[43])
check("another pull request tied to the item: its own live line, once; the first one stays", [t for t in lines(1) if " live " in t].__len__() == 2 and rd(1)["metadata"]["live_seen"] == [f"{REPO}#41", f"{REPO}#43"], (lines(1), rd(1)["metadata"].get("live_seen")))

# ---- 7. over HTTP, and the client verb
fixtures(); put_anchor13(); s0 = snap()
from stackshot.fleet import client
tok = open(client.mint("testbox")).read().strip()
from starlette.testclient import TestClient
with TestClient(server.mcp.http_app()) as c:
    h = {"Authorization": "Bearer " + tok}
    res = c.post("/client/released", json={"pr": PR, "sha": M[41][:7], "checked": BASE}, headers=h)
    check("POST /client/released with a checked commit that does not hold the merge: a 400, nothing written", res.status_code == 400 and not same(s0), res.text)
    res = c.post("/client/released", json={"pr": PR, "sha": M[41], "checked": M[43]})
    check("no token, no write", res.status_code == 401 and not same(s0), res.text)
    res = c.post("/client/released", json={"pr": PR, "sha": M[41][:7], "checked": M[43][:7]}, headers=h)
    check("POST /client/released with the commit the live check passed at writes the live lines", res.status_code == 200 and len(res.json()["live"]) == 7 and all(" live " in "".join(lines(i)) for i in (1, 2, 3)), res.text)
sent = []
client.post = lambda what, body, timeout=30.0: (sent.append((what, body)), (200, {"pr": PR, "sha": M[41], "items": [], "live": [
    {"item": "a1", "shown": "a1", "action": "written", "subject": "[home] item 1"}, {"item": "a2", "shown": "a2", "action": "already", "subject": "[home] item 2"}]}))[1]
buf = io.StringIO()
with contextlib.redirect_stdout(buf): rc = client.main(["client.py", "released", "--pr", PR, "--sha", "0606060", "--checked", "abcdef1"])
check("client.py released --checked posts the commit to this board's server (no other board is configured here)", rc == 0 and sent == [("released", {"pr": PR, "sha": "0606060", "checked": "abcdef1", "dry_run": False})], sent)
check("…and prints one line per item: the live line written, or there already",
      buf.getvalue().splitlines() == ["stackshot: PR #41: live check passed at abcdef1: wrote the live line on a1 — [home] item 1", "stackshot: PR #41: a2 shows it live already — [home] item 2"], buf.getvalue())
# a second board: its server holds the item the pull request is tied to, and its live line is asked for with the same --checked
import types
from stackshot.core import boards as _bd
dev = types.SimpleNamespace(name="dev", main=False, client_config=f"{tmp}/dev.toml"); down = types.SimpleNamespace(name="down", main=False, client_config=f"{tmp}/down.toml")
asked = []
def fake_run(cmd, **kw):
    cfg = kw["env"]["STACKSHOT_CONFIG"]; asked.append((cmd[3:], cfg))
    if cfg.endswith("down.toml"): return subprocess.CompletedProcess(cmd, 0, json.dumps({"status": 502, "error": "no route"}), "")
    return subprocess.CompletedProcess(cmd, 0, json.dumps({"status": 200, "d": {"pr": PR, "live": [{"item": "d7", "action": "written", "subject": "[dev] item 7"}]}}), "")
real_run, real_listing, real_post = client.subprocess.run, _bd.listing, client.post
client.subprocess.run = fake_run; _bd.listing = lambda client_only=False: ([dev, down], [])
client.post = lambda what, body, timeout=30.0: (200, {"pr": PR, "sha": M[41], "live": []})
buf = io.StringIO()
try:
    with contextlib.redirect_stdout(buf): rc = client.main(["client.py", "released", "--pr", PR, "--sha", "0606060", "--checked", "abcdef1"])
finally: client.subprocess.run, _bd.listing, client.post = real_run, real_listing, real_post
check("released --checked asks every other board with --checked passed through", [a[0][a[0].index("--pr"):] for a in asked] == [["--pr", PR, "--sha", "0606060", "--checked", "abcdef1"]] * 2 and [a[1] for a in asked] == [f"{tmp}/dev.toml", f"{tmp}/down.toml"], asked)
check("…the live line of the item on the other board names the board, a board that cannot be asked is a skipped line, and the release does not fail",
      rc == 0 and buf.getvalue().splitlines() == ["stackshot: board down skipped: [502] no route", "stackshot: [dev] PR #41: live check passed at abcdef1: wrote the live line on d7 — [dev] item 7"], buf.getvalue())
posted = []
client.post = lambda what, body, timeout=30.0: (posted.append(body), (200, {"pr": PR, "live": []}))[1]
buf = io.StringIO()
try:
    with contextlib.redirect_stdout(buf): rc = client.main(["client.py", "released-one", "--pr", PR, "--sha", "0606060", "--checked", "abcdef1"])
finally: client.post = real_post
check("released-one carries --checked to the server of its board", rc == 0 and posted == [{"pr": PR, "sha": "0606060", "checked": "abcdef1", "dry_run": False}], posted)
client.subprocess.run = fake_run; _bd.listing = lambda client_only=False: ([down], [("old", "no config")])
client.post = lambda what, body, timeout=30.0: (200, {"pr": PR, "live": []})
buf = io.StringIO()
try:
    with contextlib.redirect_stdout(buf): rc = client.main(["client.py", "released", "--pr", PR, "--sha", "0606060", "--checked", "abcdef1"])
finally: client.subprocess.run, _bd.listing, client.post = real_run, real_listing, real_post
check("no item is tied to it on any board: the line says which boards were looked on and which could not be asked",
      rc == 0 and buf.getvalue().splitlines()[-1] == "stackshot: PR #41: no open item is tied to it (looked on: main) (not asked: old, down)", buf.getvalue())
n_sent = len(sent)
with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()): rc = client.main(["client.py", "released", "--pr", PR, "--checked", "abc"])
check("--checked with no --sha: usage, exit 1, nothing sent", rc == 1 and len(sent) == n_sent)
check("client.py's help and usage name --checked", "--checked <commit>" in pathlib.Path(client.__file__).read_text() and "--checked" in client.RELEASED_USAGE)

# ---- 7b. a [released.repos] repository: its release deploys the merge to its own checkout, and that deploy is the proof (`released --checked <the checkout's HEAD>`): the live line says "deployed at"
SIB = "example-owner/sibling"; SC = T / "sib"
def surl(n): return f"https://github.com/{SIB}/pull/{n}"
def sg(*a): return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.com", *a], cwd=SC, env=genv, capture_output=True, text=True, check=True).stdout.strip()
SC.mkdir(); sg("init", "-q", "-b", "main"); (SC / "f").write_text("0"); sg("add", "f"); sg("commit", "-qm", "base"); SBASE = sg("rev-parse", "HEAD")
sg("checkout", "-qb", "topic7"); (SC / "f").write_text("7"); sg("commit", "-qam", "change 7"); sg("checkout", "-q", "main")
sg("merge", "-q", "--no-ff", "-m", "Merge pull request #7 from example-owner/topic7", "topic7"); SM7 = sg("rev-parse", "HEAD")
sg("commit", "-q", "--allow-empty", "-m", "a later commit"); SHEAD = sg("rev-parse", "HEAD")
fixtures()
item(14, "home-builder: verify the pages")                                                        # anchored to the sibling's PR 7
item(15, "home-builder: verify the pages")                                                        # anchored to this repository's PR #7 only: never the sibling's #7
a = json.loads((T / "store/anchors.json").read_text())
a["projects/alpha"] += [{"url": surl(7), "items": ["a14"], "added": 1, "by": "t"}, {"url": url(7), "items": ["a15"], "added": 1, "by": "t"}]
(T / "store/anchors.json").write_text(json.dumps(a))
SALL = (14, 15)
def ssnap(): return {i: raw(i) for i in SALL}
sline = lambda tip: re.compile(rf"^PR {re.escape(SIB)}#7 live \d\d:\d\d \(deployed at {tip[:7]}\)$")
_cfg.CFG["released"] = {"repos": {SIB: {"checkout": str(SC)}}}
try:
    s1 = ssnap(); p1 = len(pushes())
    for why, call in (("a checked commit that does not hold the merge", lambda: released_svc.released(surl(7), sha=SM7, checked=SBASE)),
                      ("a checked commit the checkout does not know", lambda: released_svc.released(surl(7), sha=SM7, checked="deadbeef00")),
                      ("a checked value that is no commit (a path)", lambda: released_svc.released(surl(7), sha=SM7, checked="../../etc/passwd"))):
        try: call(); check(f"foreign refused: {why}", False)
        except ToolError as e: check(f"foreign refused: {why}", str(e).startswith("Refused:") and "live check passed at a commit is of this repository's site" not in str(e), str(e))
    check("…nothing written and nobody told by the refusals", ssnap() == s1 and len(pushes()) == p1)
    r = released_svc.released(surl(7), sha=SM7, checked=SHEAD)
    check("a [released.repos] PR with --checked: the live line is written on the item anchored to it, nothing settled, nothing else touched",
          [x["item"] for x in r["live"]] == ["a14"] and r["items"] == [] and r["live"][0]["action"] == "written" and r["proof"] == f"deployed at {SHEAD[:7]}"
          and [i for i in SALL if raw(i) != s1[i]] == [14], r)
    check("…its timeline line says the PR of that repository is live, deployed at the checkout's commit", [t for t in lines(14) if " live " in t] and sline(SHEAD).match([t for t in lines(14) if " live " in t][0]), lines(14))
    check("…the item stays open, no step is ticked and no mover is told", rd(14)["status"] == "open" and rd(14)["metadata"].get("next") == "home-builder: verify the pages" and len(pushes()) == p1, (rd(14)["status"], pushes()[p1:]))
    check("…a live line is written once: a second call writes nothing", released_svc.released(surl(7), sha=SM7, checked=SHEAD)["live"][0]["action"] == "already" and sum(" live " in t for t in lines(14)) == 1)
    d = released_svc.released(surl(7), sha=SM7, checked=SHEAD, dry=True)
    check("…a dry call writes nothing", d["live"][0]["action"] == "already")
finally:
    _cfg.CFG.pop("released", None)
fixtures()

# ---- 8. release.sh: a live check that passed tells the server, once per released PR; one that did not tells nothing
rel = pathlib.Path(STACK, "release.sh").read_text(encoding="utf-8")
pass_lines = [l for l in rel.splitlines() if "lc_passed=1" in l or re.search(r'lc_sha="\$sha"', l)]
check("release.sh: lc_passed=1 and lc_sha are set once in the whole file, on the live_check: PASS case and nowhere else (not on a failed, soft, skipped or off outcome)",
      rel.count("lc_passed=1") == 1 and len(pass_lines) == 1 and '"0:live_check: PASS")' in pass_lines[0] and pass_lines[0].count("lc_sha=") == 1, pass_lines)
guard = [l for l in rel.splitlines() if l.startswith("live_line() {")]
body = rel[rel.index("live_line() {"):]
body = body[:body.index("\n}\n")].split("\n", 1)[1]
check("release.sh: live_line returns before the client call unless lc_passed is 1", len(guard) == 1 and 0 <= body.find('lc_passed:-0}" = 1') < body.find("client.py") and "|| return 0" in body.split("client.py")[0], body[:300])
check("release.sh calls `released --checked` for each released PR after its live check, in every path that releases", rel.count('live_line "') >= 4 and "--checked" in rel, rel.count('live_line "'))

# ---- the release's own order: it settles (closing an item whose only step was the release), then the live check, then the live line. The closed item gets its live_at all the same
item(30, f"home-builder: release PR #41")
a = json.loads((T / "store/anchors.json").read_text()); a["projects/alpha"][0]["items"].append("a30"); (T / "store/anchors.json").write_text(json.dumps(a))
released_svc.released(PR, sha=M[41])
check("the release closes the item before the live check", rd(30)["status"] == "completed" and "live_at" not in rd(30)["metadata"], rd(30))
t0 = time.time(); released_svc.released(PR, sha=M[41], checked=M[43])
at = (rd(30)["metadata"].get("live_at") or {}).get(f"{REPO}#41")
check("…and the live pass after it records when that item's pull request went live", at is not None and t0 <= at <= time.time(), rd(30)["metadata"])
time.sleep(0.02); released_svc.released(PR, sha=M[41], checked=M[43])
check("…once: a re-run moves nothing", (rd(30)["metadata"].get("live_at") or {}).get(f"{REPO}#41") == at, rd(30)["metadata"])

print(f"{len(ran) - len(fails)}/{len(ran)} passed" + (f" — FAILED: {', '.join(fails)}" if fails else ""))
sys.exit(1 if fails else 0)
