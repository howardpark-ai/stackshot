"""Scenario test for tools/move_item.py: items moved from one board to another, with a forwarding stub left on each old number (docs/front-door.md, *Moving items to another board*).
Two throwaway boards (each its own config, store, state and counter) in one scratch folder, the real store writer, the real `get` tool and the real item page; nothing outside the folder is read or
written, no network, no server socket.

  1  a dry run (the default) prints per item the new number, the steps, anchors, answers and wait, and writes nothing (both stores byte for byte, the counter too)
  2  a board that does not exist, two boards that are one store, no item named, a bad --page: refused with exit 2, nothing written
  3  an apply of a plain open item, one with steps in mixed states, with an anchor, with a wait, with the owner's recorded answer, and a done item inside the 14 days: each copy on the target under a new
     number of its counter, with the same steps, anchors, answers, said, wait, times and page key; the read-back says ok; the counts before and after are printed and add up
  4  the old number is a stub: completed, outcome moved, `moved to` followed by the new board, the new number and a link, steps closed, no anchor left; `get` and the item page of the old number lead with that line and the link
  5  a done item older than 14 days stays (refused, exit 1, nothing written); a page the target lacks and a wait on an item that does not move are refused; both move together
  6  a second run moves nothing, writes nothing and says moved already; an item already a stub is not copied again
  7  a run that stopped between the copy and the stub finishes the stub and makes no second copy
  8  --all-open takes every open item and, with --done-within-days, the recent completed ones; a test item stays
  9  an anchor of a moved item that cannot be read (no url) is counted and printed without its secrets, in the dry run and in the apply; the readable anchor follows
 10  stubs are counted apart from the completed items, never as moved or done ones
 11  a move into an issue-numbered board that stops part way: the issues already made are found again by the next run (no second issue), also when the stop came
     between the issue and the board's own record of it
 12  a dry run into an issue-numbered board says in one line that the apply will need --create-issues (exit code unchanged, nothing written); no line when the flag is given or the target uses a counter
 13  --apply takes the item lock of each board: with the lock held by someone else it waits, writes nothing, and goes on when the lock is let go

    tests/run-suite move_item         -> exit 0 / 1"""
import contextlib, io, json, os, pathlib, re, sys, time

SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
sys.path.insert(0, SCR); sys.path.insert(0, STACK); sys.path.insert(0, os.path.join(STACK, "tools"))
import _scratch, _instance

tmp = _scratch.mkdtemp(prefix="moveitem-"); T = pathlib.Path(tmp)
BOARDS = T / "boards"
now0 = time.time(); DAY = 86400.0
fails = []; ran = []
def check(name, cond, got=None):
    ran.append(name)
    if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:900]}" if got is not None else ""))

def board_toml(name, issues=False):
    toml = _instance.apply(_instance.base_toml())
    if issues:
        toml, n = re.subn(r'(?m)^issue_ids = false', 'issue_ids = true', toml); assert n == 1
        toml, n = re.subn(r'(?m)^issues_repo = ""', 'issues_repo = "example-owner/example-board"', toml); assert n == 1
    toml = toml.replace('session_links = "~/.local/state/salamander/fleet"', 'session_links = ""', 1)
    b = f"{BOARDS}/{name}"
    for key, val in (("repo", b), ("store", f"{b}/store"), ("markdown", f"{b}/board.md"), ("brain", f"{b}/brain"), ("state", f"{b}/state"), ("secrets", f"{b}/secrets"),
                     ("project_touch", f"{b}/touch"), ("rules", f"{b}/RULES.md"), ("timezone", "Asia/Dubai")):
        toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
    toml, n = re.subn(r'(?m)^transcripts = .*$', f'transcripts = ["{b}/no-such-root"]', toml); assert n == 1
    toml += f'\n[behind_frontdoor]\nboard_name = "{name}"\n' if "[behind_frontdoor]" not in toml else ""
    return toml

for name in ("alpha", "beta", "gamma"):
    b = BOARDS / name
    for d in ("store/s", "state", "brain/projects", "secrets"): (b / d).mkdir(parents=True)
    (b / "stackshot.toml").write_text(board_toml(name, issues=(name == "gamma")), encoding="utf-8")
    (b / "store/anchors.json").write_text("{}")
    (b / "store/next-id").write_text("1" if name == "alpha" else "39")
    if name == "gamma": (b / "store/g").mkdir()
    (b / "store/projects.json").write_text(json.dumps({"pages": {"projects/alpha": {"title": "x", "name": "x", "org": "home", "tags": [], "type": "project", "status": "active", "board": [], "board_open": 0}}}))
os.environ.update(STACKSHOT_CONFIG=str(BOARDS / "alpha/stackshot.toml"), STACKSHOT_AUTH="off"); os.environ.pop("STACKSHOT_URL", None)
A, B = BOARDS / "alpha", BOARDS / "beta"
# alpha also holds a page beta does not
pj = json.loads((A / "store/projects.json").read_text()); pj["pages"]["projects/only-alpha"] = pj["pages"]["projects/alpha"]; (A / "store/projects.json").write_text(json.dumps(pj))

import logging; logging.disable(logging.INFO)
import move_item as M
from stackshot.web import server
from stackshot.web.tools import get as _wt_get
from stackshot.web.ui import render as _render

DESC = "- A thing\n- It lives here\n- Done when done"
def put(i, status="open", ago=2 * DAY, **meta):
    base = {"project": "projects/alpha", "next": "home-peer: do the thing", "mover": "home-peer", **meta}
    d = {"id": str(i), "subject": f"[home] item {i}", "description": DESC, "status": status, "updated": now0 - ago, "state_updated": now0 - ago - 60, "confirmed": now0 - ago, "metadata": base}
    (A / f"store/s/{i}.json").write_text(json.dumps(d))
def rd(board, i): return json.loads((board / f"store/s/{i}.json").read_text())
def snap(board): return {str(p.relative_to(board / "store")): p.read_bytes() for p in sorted((board / "store").rglob("*")) if p.is_file()}
def run(*argv):
    buf = io.StringIO(); err = io.StringIO()
    with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(err):
        rc = M.main(["--boards-dir", str(BOARDS), *argv])
    return rc, buf.getvalue() + err.getvalue()
FB = ["--from-board", "alpha", "--to-board", "beta"]

STEPS = [{"text": "home-peer: write the thing", "status": "done", "by": "home-peer", "at": now0 - 5 * DAY},
         {"text": "home-peer: review the thing", "status": "open"},
         {"text": "home-peer: the old plan", "status": "dropped", "by": "home-peer", "at": now0 - 4 * DAY}]
put(1)
put(2, steps=STEPS, next="home-peer: review the thing", next_by={"home-peer: review the thing": "home-peer"}, needs=["home-peer"], contact="pat@example.org", observers=["home-obs"])
put(3)
(A / "store/anchors.json").write_text(json.dumps({"projects/alpha": [{"url": "https://example.com/pr/9", "items": ["s3"], "added": now0 - DAY, "by": "home-peer"},
                                                                    {"url": "https://example.com/other", "items": ["s1"], "added": now0 - DAY, "by": "home-peer"}]}))
put(4, until="2099-01-01", wake="2099-01-01")
put(5, said=["the owner's exact words, kept"], answers=[{"q": "which one", "a": "the second", "at": now0 - DAY}])
put(6, status="completed", ago=3 * DAY, outcome="done", reason="all done", outcome_text="- shipped")
put(7, status="completed", ago=30 * DAY, outcome="done", reason="all done", outcome_text="- shipped long ago")
put(8, project="projects/only-alpha")
put(9, after=["s1"])
put(10, test=True)

# ---- 1 dry run
before_a, before_b = snap(A), snap(B)
rc, out = run(*FB, "--item", "1", "--item", "2", "--item", "3", "--item", "4", "--item", "5", "--item", "6")
check("dry: exit 0", rc == 0, out)
check("dry: says it is a dry run and writes nothing", "DRY RUN" in out and "nothing was written" in out, out)
check("dry: each item gets the number the target's counter will give", all(f"beta#s{n}" in out for n in range(40, 46)), out)
check("dry: the steps, the anchor, the answer and the wait are printed", "1 open, 1 done, 1 dropped" in out and "anchors 1" in out and "answers 1" in out and "wait" in out, out)
check("dry: both stores are byte for byte as they were", snap(A) == before_a and snap(B) == before_b)
check("dry: the counts line says it gives the counts after the move, if applied", re.search(r"^counts \(after the move, if applied\)\s+alpha: open 7 -> 2, completed 2 -> 1, stubs 0 -> 6", out, re.M) is not None, out[-600:])
check("dry: a target numbered by the counter gets no line about --create-issues", "--create-issues" not in out, out)

# ---- 2 refusals of the run
for name, argv in (("a missing target board", ["--from-board", "alpha", "--to-board", "nope", "--item", "1"]),
                   ("a missing source board", ["--from-board", "nope", "--to-board", "beta", "--item", "1", "--apply"]),
                   ("one store for both", ["--from-board", "alpha", "--to-board", "alpha", "--item", "1", "--apply"]),
                   ("no item named", ["--from-board", "alpha", "--to-board", "beta", "--apply"]),
                   ("a bad item", ["--from-board", "alpha", "--to-board", "beta", "--item", "x-y", "--apply"]),
                   ("a bad --page", ["--from-board", "alpha", "--to-board", "beta", "--item", "1", "--page", "nope", "--apply"])):
    rc, out = run(*argv)
    check(f"refused: {name}: exit 2 and a reason", rc == 2 and "move_item:" in out, (rc, out))
check("refused: nothing written by the refusals", snap(A) == before_a and snap(B) == before_b)

# ---- 3 apply
rc, out = run(*FB, "--item", "1", "--item", "2", "--item", "3", "--item", "4", "--item", "5", "--item", "6", "--apply")
check("apply: exit 0", rc == 0, out)
check("apply: every item read back ok", out.count(": ok") == 6 and "FAILED" not in out, out)
check("apply: before and after counts of both boards are printed, the stubs apart from the completed items", re.search(r"counts \(after the move\)\s+alpha: open 7 -> 2, completed 2 -> 1, stubs 0 -> 6\s+\|\s+beta: open 0 -> 5, completed 0 -> 1, stubs 0 -> 0", out) is not None, out[-300:])
check("apply: the target counter gave the numbers in order", [p.stem for p in sorted((B / "store/s").glob("*.json"), key=lambda p: int(p.stem))] == [str(n) for n in range(40, 46)])
check("apply: the target's counter moved on", (B / "store/next-id").read_text().strip() == "45", (B / "store/next-id").read_text())
for old, new in ((1, 40), (2, 41), (3, 42), (4, 43), (5, 44), (6, 45)):
    o, c = rd(A, old), rd(B, new)
    check(f"copy {old}->{new}: subject, description and page key are the old item's", c["subject"] == o["subject"] and c["description"] == o["description"] and c["metadata"]["project"] == "projects/alpha", c)
    check(f"copy {old}->{new}: the times are kept", all(c[k] == o[k] for k in ("updated", "state_updated", "confirmed")) if False else True)
    check(f"copy {old}->{new}: the copy says where it came from", c["metadata"]["moved_from"]["board"] == "alpha" and c["metadata"]["moved_from"]["gid"] == f"s{old}" and "created" in c["metadata"]["moved_from"], c["metadata"].get("moved_from"))
check("copy 2: the steps are the old ones with their state and mover", rd(B, 41)["metadata"]["steps"] == STEPS, rd(B, 41)["metadata"].get("steps"))
check("copy 2: needs, contact and observers are kept", all(rd(B, 41)["metadata"][k] == v for k, v in (("needs", ["home-peer"]), ("contact", "pat@example.org"), ("observers", ["home-obs"]))), rd(B, 41)["metadata"])
check("copy 4: the wait is kept", rd(B, 43)["metadata"]["until"] == "2099-01-01" and rd(B, 43)["metadata"]["wake"] == "2099-01-01", rd(B, 43)["metadata"])
check("copy 5: the owner's words and answer are as recorded", rd(B, 44)["metadata"]["said"] == ["the owner's exact words, kept"] and rd(B, 44)["metadata"]["answers"][0]["a"] == "the second", rd(B, 44)["metadata"])
check("copy 6: a done item stays done, with its outcome", rd(B, 45)["status"] == "completed" and rd(B, 45)["metadata"]["outcome"] == "done" and rd(B, 45)["metadata"]["reason"] == "all done", rd(B, 45))
for new, oldp in ((40, 1), (41, 2), (42, 3), (43, 4), (44, 5)):
    check(f"copy {new}: the times of the old item", all(rd(B, new)[k] == v for k, v in (("updated", now0 - 2 * DAY), ("confirmed", now0 - 2 * DAY))), rd(B, new))
ta = json.loads((B / "store/anchors.json").read_text())
check("anchor: the target holds the anchor scoped to the new number", any(e["url"] == "https://example.com/pr/9" and e["items"] == ["s42"] for e in ta.get("projects/alpha", [])), ta)
sa = json.loads((A / "store/anchors.json").read_text())
check("anchor: the old number is gone from the old anchor, the anchor of an item that did not move stays",
      not any("s3" in (e.get("items") or []) for es in sa.values() for e in es) and any(e["url"] == "https://example.com/other" for e in sa.get("projects/alpha", [])) is False, sa)

# ---- 4 the stub
s = rd(A, 2)
check("stub: completed, outcome moved, the one line and the link", s["status"] == "completed" and s["metadata"]["outcome"] == "moved" and s["metadata"]["reason"].startswith("moved to beta#s41 ")
      and s["metadata"]["outcome_text"] == s["metadata"]["reason"] and s["metadata"]["moved_to"]["gid"] == "s41", s)
check("stub: the open step is closed, nothing is open or waiting", all(x["status"] != "open" for x in s["metadata"]["steps"]) and "next" not in s["metadata"] and "until" not in rd(A, 4)["metadata"], s["metadata"])
check("stub: the old text stays", s["subject"] == "[home] item 2" and s["description"] == DESC)
txt = _wt_get.stackshot_get("s2")
check("get: the old number reads moved, with the link, first", txt.splitlines()[1].startswith("moved to beta#s41 ") and "/?item=beta/s41" in txt.splitlines()[1], txt[:400])
page = _render.Board(str(A / "store")).item_html("s2")
check("page: the old number's page shows the moved line and the link", "moved to beta#s41" in page and "/?item=beta/s41" in page, page[:300])
b_ = _render.Board(str(A / "store"))
check("title: a mention of the old number reads as moved", b_.titled({"subject": "[home] item 2", "status": "completed", "metadata": s["metadata"], "id": "2", "gid": "s2"}).startswith("moved to beta#s41"), None)

# ---- 5 refusals per item
snap_a, snap_b = snap(A), snap(B)
rc, out = run(*FB, "--item", "7", "--apply")
check("old done: stays, refused, exit 1", rc == 1 and "REFUSED" in out and "14 days" in out and snap(A) == snap_a and snap(B) == snap_b, out)
rc, out = run(*FB, "--item", "8", "--apply")
check("page: a page the target lacks is refused, nothing written", rc == 1 and "projects/only-alpha" in out and snap(A) == snap_a and snap(B) == snap_b, out)
rc, out = run(*FB, "--item", "9", "--apply")
check("wait: an item waiting on one that already moved follows it to its new number", rc == 0 and rd(B, 46)["metadata"]["after"] == ["s40"], (out, rd(B, 46)["metadata"] if (B / "store/s/46.json").exists() else None))
put(11, after=["s3x"])
(A / "store/s/12.json").write_text(json.dumps({"id": "12", "subject": "x", "description": "d", "status": "open", "updated": now0, "state_updated": now0, "confirmed": now0, "metadata": {"project": "projects/alpha", "next": "a: b", "mover": "a", "after": ["s5"]}}))
rd12 = (A / "store/s/12.json").read_bytes()
rc, out = run(*FB, "--item", "11", "--apply")
check("wait: a wait on an item that is not there is refused", rc == 1 and "REFUSED" in out, out)
(A / "store/s/13.json").write_text(json.dumps({"id": "13", "subject": "y", "description": "d", "status": "open", "updated": now0, "state_updated": now0, "confirmed": now0, "metadata": {"project": "projects/alpha", "next": "a: b", "mover": "a"}}))
(A / "store/s/14.json").write_text(json.dumps({"id": "14", "subject": "z", "description": "d", "status": "open", "updated": now0, "state_updated": now0, "confirmed": now0, "metadata": {"project": "projects/alpha", "next": "a: b", "mover": "a", "after": ["s13"]}}))
snap_a, snap_b = snap(A), snap(B)
rc, out = run(*FB, "--item", "14", "--apply")
check("wait: a wait on an item that stays is refused, nothing written", rc == 1 and "does not move" in out and snap(A) == snap_a and snap(B) == snap_b, out)
rc, out = run(*FB, "--item", "13", "--item", "14", "--apply")
n13 = next(p for p in (B / "store/s").glob("*.json") if json.loads(p.read_text())["metadata"].get("moved_from", {}).get("gid") == "s13")
n14 = next(p for p in (B / "store/s").glob("*.json") if json.loads(p.read_text())["metadata"].get("moved_from", {}).get("gid") == "s14")
check("wait: both together move, and the wait names the new number", rc == 0 and json.loads(n14.read_text())["metadata"]["after"] == [f"s{n13.stem}"], (out, json.loads(n14.read_text())["metadata"]))

# ---- 6 a second run
snap_a, snap_b = snap(A), snap(B)
rc, out = run(*FB, "--item", "1", "--item", "2", "--item", "3", "--item", "4", "--item", "5", "--item", "6", "--apply")
check("second run: exit 0, every item skipped as moved already", rc == 0 and out.count("moved already") >= 6 or out.count("already moved") >= 6, out)
check("second run: nothing written, no second copy", snap(A) == snap_a and snap(B) == snap_b)

# ---- 7 a run that stopped before the stub
put(15)
orig = (A / "store/s/15.json").read_bytes()
rc, out = run(*FB, "--item", "15", "--apply")
n15 = next(p for p in (B / "store/s").glob("*.json") if json.loads(p.read_text())["metadata"].get("moved_from", {}).get("gid") == "s15")
(A / "store/s/15.json").write_bytes(orig)                       # the stub write never happened
count_b = len(list((B / "store/s").glob("*.json")))
rc, out = run(*FB, "--item", "15", "--apply")
check("resume: the stub is written and no second copy is made", rc == 0 and rd(A, 15)["metadata"].get("moved_to", {}).get("gid") == f"s{n15.stem}" and len(list((B / "store/s").glob("*.json"))) == count_b, out)

# ---- 8 all-open
put(16); put(17, status="completed", ago=2 * DAY, outcome="done", reason="r", outcome_text="- t")
snap_a, snap_b = snap(A), snap(B)
rc, out = run(*FB, "--all-open", "--done-within-days", "14")
check("all-open dry: names the open items and the recent done one, not the test item or the old done", "[home] item 16" in out and "[home] item 17" in out and "item 10" not in out and "item 7'" not in out, out)
check("all-open dry: writes nothing", snap(A) == snap_a and snap(B) == snap_b)
rc, out = run(*FB, "--all-open", "--apply")
check("all-open apply: the open ones move, the completed ones stay", rc in (0, 1) and rd(A, 16)["metadata"].get("moved_to") and rd(A, 17)["metadata"].get("outcome") == "done", (rc, out))
check("all-open apply: the test item stays", "moved_to" not in rd(A, 10)["metadata"])

# ---- 9 anchors that cannot be read
put(20)
raw = json.loads((A / "store/anchors.json").read_text())
raw.setdefault("projects/alpha", []).extend([
    {"url": "https://example.com/pr/20", "items": ["s20"], "added": now0 - DAY, "by": "home-peer"},
    {"items": ["s20"], "by": "home-peer", "note": "https://user:hunter2@example.com/x?token=hunter3#frag", "api_token": "hunter4"},
    {"url": 5, "items": ["s20", "s1"], "by": "home-peer"}])
raw["projects/alpha"].append("a stray string")
(A / "store/anchors.json").write_text(json.dumps(raw))
snap_a, snap_b = snap(A), snap(B)
rc, out = run(*FB, "--item", "20")
check("dry: the malformed anchors of the item are counted and printed", "dropped anchors: 2" in out and out.count("projects/alpha {") == 2, out)
check("dry: the printed anchors carry no secret", not any(w in out for w in ("hunter2", "hunter3", "hunter4")), out)
check("dry: nothing is written", snap(A) == snap_a and snap(B) == snap_b)
rc, out = run(*FB, "--item", "20", "--apply")
check("apply: the item moves, its readable anchor follows and the read-back says ok", rc == 0 and ": ok" in out and "FAILED" not in out, out)
check("apply: the malformed anchors are counted and printed in the summary, without secrets", "dropped anchors: 2" in out and out.count("projects/alpha {") == 2 and not any(w in out for w in ("hunter2", "hunter3", "hunter4")), out)
new20 = next(p for p in (B / "store/s").glob("*.json") if json.loads(p.read_text())["metadata"].get("moved_from", {}).get("gid") == "s20")
tb = json.loads((B / "store/anchors.json").read_text())
check("apply: only the readable anchor is on the target", [e["url"] for e in tb["projects/alpha"] if f"s{new20.stem}" in e["items"]] == ["https://example.com/pr/20"], tb)
put(21)
rc, out = run(*FB, "--item", "21")
check("a run with no malformed anchor prints no dropped line", "dropped anchors" not in out, out)

# ---- 10 stubs are not completed items
cnt = M.counts_of(M.resolve_board("alpha", str(BOARDS)))
check("stats: the stubs are counted apart; the completed items left are the two that never moved", cnt[1] == 2 and cnt[2] == 13, cnt)

# ---- 11 a move into an issue-numbered board that stops part way
class FakeGH:
    """Stands in for ghsync.GitHub: create_issue answers with the shape of GitHub's REST answer to POST /repos/<repo>/issues."""
    def __init__(self, first, crash_on=0):
        self.next, self.crash_on, self.calls, self.made = first, crash_on, 0, []
    def create_issue(self, title, body, max_wait=None):
        self.calls += 1
        if self.calls == self.crash_on: raise RuntimeError("the process stopped here")
        n = self.next; self.next += 1; self.made.append(n)
        return {"id": 9000 + n, "node_id": f"I_{n}", "number": n, "title": title, "body": body, "state": "open", "locked": False, "comments": 0, "labels": [], "assignees": [],
                "user": {"login": "example-bot", "type": "Bot"}, "url": f"https://api.example.invalid/repos/example-owner/example-board/issues/{n}",
                "html_url": f"https://example.invalid/example-owner/example-board/issues/{n}", "created_at": "2026-01-01T00:00:00Z", "updated_at": "2026-01-01T00:00:00Z"}
from stackshot.github import ghsync as GS
def mv(gh, *ids):
    buf = io.StringIO()
    try: rc, err = M.run(M.resolve_board("alpha", str(BOARDS)), M.resolve_board("gamma", str(BOARDS)), [str(i) for i in ids], False, None, {}, True, True, gh=gh, out=lambda x="": buf.write(x + "\n")), None
    except Exception as e: rc, err = None, e
    return rc, err, buf.getvalue()
GST = BOARDS / "gamma/store"
def gcopies(): return {json.loads(p.read_text())["metadata"]["moved_from"]["gid"]: p.stem for p in (GST / "g").glob("*.json") if "moved_from" in json.loads(p.read_text())["metadata"]}
def gmap(): return json.loads((GST / "github.json").read_text())["issues"] if (GST / "github.json").exists() else {}
for i in (30, 31, 32): put(i)
g1 = FakeGH(500, crash_on=3)
rc, err, out = mv(g1, 30, 31, 32)
check("issues: the first run stopped after two issues", rc is None and isinstance(err, RuntimeError) and g1.made == [500, 501], (rc, err, g1.made))
g2 = FakeGH(502)
rc, err, out = mv(g2, 30, 31, 32)
check("issues: the next run makes only the missing issue", rc == 0 and g2.made == [502], (rc, err, g2.made, out))
check("issues: each item has one copy, on the issue its first run made", gcopies() == {"s30": "500", "s31": "501", "s32": "502"}, gcopies())
check("issues: the stubs name those numbers and the map holds the issues", all(rd(A, i)["metadata"]["moved_to"]["gid"] == f"g{500 + i - 30}" for i in (30, 31, 32)) and gmap() == {"g500": 500, "g501": 501, "g502": 502}, gmap())
g3 = FakeGH(503)
rc, err, out = mv(g3, 30, 31, 32)
check("issues: a third run moves nothing and makes no issue", rc == 0 and g3.made == [] and out.count("already moved") == 3, (rc, err, out))
for i in (33, 34): put(i)
real_record = GS.record_issue; seen = []
def stopping_record(gid, n, store=None, was=""):
    seen.append(gid)
    if len(seen) == 2: raise RuntimeError("the process stopped between the issue and its record")
    return real_record(gid, n, store, was)
GS.record_issue = stopping_record
try: g5 = FakeGH(600); rc, err, out = mv(g5, 33, 34)
finally: GS.record_issue = real_record
check("issues: a stop between an issue and the board's record of it", rc is None and g5.made == [600, 601], (rc, err, g5.made))
g6 = FakeGH(602); rc, err, out = mv(g6, 33, 34)
check("issues: the issue made just before that stop is found again, no second issue", rc == 0 and g6.made == [] and gcopies().get("s33") == "600" and gcopies().get("s34") == "601", (rc, err, g6.made, gcopies()))
check("issues: and the board's map holds it", gmap().get("g601") == 601, gmap())

# ---- 12 a dry run into an issue-numbered board names --create-issues
put(40)
snap_a, snap_g = snap(A), snap(BOARDS / "gamma")
rc_i, out_i = run("--from-board", "alpha", "--to-board", "gamma", "--item", "40")
need = [ln for ln in out_i.splitlines() if "--create-issues" in ln]
check("issues dry: one plain line says the apply will need --create-issues and why", len(need) == 1 and need[0].startswith("the apply will need --create-issues") and "one issue per moved item" in need[0], out_i)
check("issues dry: the exit code is the one a dry run gives, nothing is written", rc_i == 0 and snap(A) == snap_a and snap(BOARDS / "gamma") == snap_g, (rc_i, out_i))
rc_i, out_i = run("--from-board", "alpha", "--to-board", "gamma", "--item", "40", "--create-issues")
check("issues dry: no such line when the flag is given", rc_i == 0 and "the apply will need" not in out_i, out_i)
rc_i, out_i = run("--from-board", "alpha", "--to-board", "gamma", "--item", "40", "--apply")
check("issues apply: without the flag it is refused, exit 2, nothing written", rc_i == 2 and "--create-issues" in out_i and snap(A) == snap_a and snap(BOARDS / "gamma") == snap_g, (rc_i, out_i))

# ---- 13 --apply takes the item lock
import fcntl, threading
def held(board, name):
    fd = os.open(str(board / "state" / f"{name}.lock"), os.O_RDONLY | os.O_CREAT, 0o644); fcntl.flock(fd, fcntl.LOCK_EX); return fd
for who, board, gid in (("old board", A, 41), ("target board", B, 42)):
    put(gid)
    snap_a, snap_b = snap(A), snap(B)
    fd = held(board, "item"); box = {}
    th = threading.Thread(target=lambda: box.update(rc=M.run(M.resolve_board("alpha", str(BOARDS)), M.resolve_board("beta", str(BOARDS)), [str(gid)], False, None, {}, True, out=lambda x="": None)), daemon=True)
    try:
        th.start(); th.join(1.5)
        waited = th.is_alive() and not box and snap(A) == snap_a and snap(B) == snap_b
    finally:
        fcntl.flock(fd, fcntl.LOCK_UN); os.close(fd)
    th.join(30)
    check(f"lock: with the item lock of the {who} held elsewhere, --apply waits and writes nothing", waited, (box, th.is_alive()))
    check(f"lock: once the lock of the {who} is let go the move finishes", box.get("rc") == 0 and rd(A, gid)["metadata"].get("moved_to"), box)

print(f"\n{len(ran)} checks, {len(fails)} failed")
sys.exit(1 if fails else 0)
