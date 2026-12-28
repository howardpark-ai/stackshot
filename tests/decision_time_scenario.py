"""tests/decision_time_scenario.py - the decision-to-live report (tools/decision_time_report.py over stackshot/service/decision_time.py), on a fixture store with a git History.

  1 an item not on a member's move at creation counts from its creation; with no pull request it ends at its completion
  2 an item created waiting on the member counts from the moment it left that move
  3 a later stretch on the member's move is subtracted; there is no restart
  4 with several pull requests the last live line counts, and only a line the server wrote
  5 an item with a pull request and no live line ends at its completion and is flagged
  6 parked (as the board draws it: on hold, or a wait on a date alone) and outside stretches stay in the figure and are given apart, no minute in both
  7 dropped, superseded, moved and older items are left out, by completion time and not by last write; an unreadable History is named
  8 the medians, the p90s and the text and --json output; the store is left as it was
  9 an open consent question waits on the member
  10 each repository of an item ends at its own last live line, the member's later time taken out up to there; a repository with merges and no live line is named, not figured
  11 --all-boards reads every board of the boards folder once, figures each repository over them all, with the median day's merges of its live checkout and each board's open items

    tests/run-suite decision_time      -> exit 0 / 1"""
import json, os, pathlib, subprocess, sys, time

SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _scratch, _instance
import re

tmp = _scratch.mkdtemp(prefix="dectime-"); T = pathlib.Path(tmp)
toml = _instance.apply(_instance.base_toml(), owner=True)
for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets")):
    toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
CONFIG = T / "stackshot.toml"; CONFIG.write_text(toml, encoding="utf-8")
STORE = T / "store"; (STORE / "a").mkdir(parents=True); (T / "home").mkdir()
TOOL = os.path.join(STACK, "tools", "decision_time_report.py")
fails = []; ran = []


def check(name, cond, got=None):
    ran.append(name)
    if not cond:
        fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:900]}" if got is not None else ""))


def git(*a):
    return subprocess.run(["git", "-C", str(STORE), "-c", "user.name=t", "-c", "user.email=t@example.invalid", *a], check=True, capture_output=True, text=True).stdout


T0 = time.time() - 3 * 86400


def at(minute):
    return T0 + minute * 60


HIS = {"mover": "Oliver", "needs": ["decision"]}
AGENT = {"mover": "team-back", "needs": ["team-back"]}


def live(n, minute, by="stackshot"):
    return {"at": at(minute), "by": by, "text": f"PR #{n} live 10:00 (live check passed at abc1234)"}


def ver(i, minute, who=AGENT, status="open", commit=True, **meta):
    item = {"id": str(i), "subject": f"fixture item {i}", "status": status, "updated": at(minute), "confirmed": at(minute), "activity": at(minute),
            "metadata": {**who, "project": "projects/alpha", **meta}}
    (STORE / f"a/{i}.json").write_text(json.dumps(item))
    if commit:
        git("add", "-A"); git("commit", "-q", "--allow-empty", "-m", f"v {i} {minute}")


def done(i, minute, outcome="done", **meta):
    ver(i, minute, status="completed", outcome=outcome, **meta)


git("init", "-q")
git("config", "maintenance.auto", "false")      # a commit otherwise starts maintenance that outlives it and writes in .git (maintenance.lock, packs) between the two snapshots of check 8
ver(1, 0); done(1, 100)
ver(2, 0, HIS); ver(2, 30); ver(2, 90, status="completed", commit=False, outcome="done")      # the newest version not committed yet
ver(3, 0); ver(3, 10, HIS); ver(3, 40); done(3, 100)
_lines = [live(4, 50), live(5, 80), live(9, 110, by="team-back")]
ver(4, 0); ver(4, 50, timeline=_lines[:1], live_seen=["o/r#4"]); ver(4, 80, timeline=_lines, live_seen=["o/r#4", "o/r#5"]); done(4, 120, timeline=_lines, live_seen=["o/r#4", "o/r#5"])
ver(5, 0); done(5, 40, merged_seen=["o/r#6"])
ver(6, 0); ver(6, 10, state="parked", hold=True); ver(6, 30, state="outside"); ver(6, 50); done(6, 60)
ver(7, 0); done(7, 20, outcome="dropped")
ver(8, 0); done(8, 20, outcome="superseded", superseded_by="a1")
ver(9, 0); done(9, 20, moved_to={"board": "b"})
ver(10, -40 * 1440); done(10, -30 * 1440)
ver(11, 0); (STORE / "a/11.json").write_text("{not json"); git("add", "-A"); git("commit", "-q", "-m", "torn"); done(11, 20)
ver(12, -30 * 1440); done(12, -30 * 1440 + 20); done(12, 5)      # completed before the window, written again inside it
ASKED = {"source": "the mail thread", "condition": "a reply", "item": "a13", "member": "Oliver", "state": "asked", "may_cross": "none"}
ver(13, 0, wait_kind="relay", consent=ASKED); ver(13, 100, consent={**ASKED, "state": "B"}); done(13, 110)
ver(14, 0); ver(14, 10, {"mover": "team-back", "needs": ["external"]}, until="2099-01-01"); ver(14, 40); done(14, 50)


def snapshot():
    return {str(p.relative_to(STORE)): (p.stat().st_mtime_ns, p.read_bytes()) for p in STORE.rglob("*") if p.is_file()}


def run(*a):
    env = {**os.environ, "HOME": str(T / "home")}
    env.pop("STACKSHOT_CONFIG", None)
    return subprocess.run([sys.executable, TOOL, "--config", str(CONFIG), *a], capture_output=True, text=True, env=env, timeout=120)


before = snapshot()
r = run("--json")
check("the --json run exits 0", r.returncode == 0, r.stderr)
rec = json.loads(r.stdout)
rows = {x["item"].rpartition("#")[2].lstrip("a"): x for x in rec["items"]}
m = {k: round(v["minutes"], 3) for k, v in rows.items()}
check("7 only the items done in the window are listed", sorted(rows, key=int) == ["1", "2", "3", "4", "5", "6", "13", "14"], sorted(rows))
check("1 from creation to completion with no pull request", m.get("1") == 100 and rows["1"]["end_source"] == "completion" and not rows["1"]["has_pr"] and rows["1"]["flags"] == [], rows.get("1"))
check("2 from the moment it left the member's move", m.get("2") == 60 and rows["2"]["on_member_minutes"] == 0, rows.get("2"))
check("3 a later stretch on the member's move is subtracted", m.get("3") == 70 and round(rows["3"]["on_member_minutes"]) == 30, rows.get("3"))
check("4 the last live line the server wrote ends it", m.get("4") == 80 and rows["4"]["end_source"] == "live" and rows["4"]["flags"] == [], rows.get("4"))
check("5 a pull request with no live line ends at completion and is flagged", m.get("5") == 40 and rows["5"]["has_pr"] and rows["5"]["flags"] == ["pr_without_live_line"], rows.get("5"))
check("6 parked and outside stay in the figure and are given apart", m.get("6") == 60 and round(rows["6"]["parked_minutes"]) == 20 and round(rows["6"]["outside_minutes"]) == 20, rows.get("6"))
check("6 a date-only wait is parked, as the board draws it, and not outside too", m.get("14") == 50 and round(rows["14"]["parked_minutes"]) == 30 and rows["14"]["outside_minutes"] == 0, rows.get("14"))
check("9 the time on an open consent question is the member's", m.get("13") == 10, rows.get("13"))
check("7 an unreadable History is named, not figured", len(rec["left_out"]) == 1 and rec["left_out"][0]["item"].endswith("11"), rec["left_out"])
s = rec["summary"]
check("8 median and p90 overall: 10 40 50 60 60 70 80 100", s["all"]["n"] == 8 and round(s["all"]["median"], 3) == 60 and round(s["all"]["p90"], 3) == 86, s["all"])
check("8 median and p90 for items with a pull request: 40 80", s["with_pr"]["n"] == 2 and round(s["with_pr"]["median"], 3) == 60 and round(s["with_pr"]["p90"], 3) == 76, s["with_pr"])
check("8 flagged items are counted", s["flagged"] == 1 and s["flags"] == {"pr_without_live_line": 1}, s)
r = run()
check("8 the text report has the rows and both summaries", r.returncode == 0 and "all items: n 8, median 60, p90 86" in r.stdout and "items with a PR: n 2, median 60, p90 76" in r.stdout
      and "pr_without_live_line" in r.stdout, (r.returncode, r.stdout, r.stderr))
check("8 the store is left as it was", snapshot() == before and not (T / "state").exists(), sorted(set(snapshot()) ^ set(before)))
r = run("--store", str(T / "home"))
check("a store that is not a git repository: exit 2, one line", r.returncode == 2 and r.stderr.startswith("decision_time_report: cannot read ") and not r.stdout, (r.returncode, r.stderr))

# ---------------------------------------------------------------- 10, 11: per repository, over two boards
import datetime as dt
from zoneinfo import ZoneInfo
B2 = T / "boards" / "second"; S2 = B2 / "store"; (S2 / "a").mkdir(parents=True); (B2 / "state").mkdir()
CO = T / "other-checkout"; CO.mkdir()
ONE = T / "one"; (ONE / "a").mkdir(parents=True)


def cgit(*a, when=None):
    env = dict(os.environ, **({"GIT_COMMITTER_DATE": f"{int(when)} +0000", "GIT_AUTHOR_DATE": f"{int(when)} +0000"} if when else {}))
    subprocess.run(["git", "-C", str(CO), "-c", "user.name=t", "-c", "user.email=t@example.invalid", *a], check=True, capture_output=True, env=env)


cgit("init", "-q", "-b", "main"); cgit("commit", "-q", "--allow-empty", "-m", "base", when=time.time() - 30 * 86400)
n = 0
tz = ZoneInfo(re.search(r'(?m)^timezone = "([^"]+)"', toml).group(1)) if re.search(r'(?m)^timezone = "', toml) else dt.timezone.utc
today = dt.datetime.now(tz).replace(hour=12, minute=0, second=0, microsecond=0)
for back in range(14, 0, -1):
    for _ in range(2):
        n += 1; when = (today - dt.timedelta(days=back)).timestamp()
        cgit("checkout", "-q", "-b", f"p{n}"); cgit("commit", "-q", "--allow-empty", "-m", f"work {n}", when=when)
        cgit("checkout", "-q", "main"); cgit("merge", "-q", "--no-ff", f"p{n}", "-m", f"Merge pull request #{n} from x/p{n}", when=when)


def line(ref, minute):
    return {"at": at(minute), "by": "stackshot", "text": f"{ref} live 10:00 (deployed at abc1234)"}


def use(store):
    global STORE
    STORE = store
    if not (store / ".git").exists():
        git("init", "-q")


use(ONE)
both = [line("PR #7", 50), line("PR acme/other#8", 80)]
ver(15, 0); ver(15, 50, timeline=both[:1]); ver(15, 60, HIS, timeline=both[:1]); ver(15, 70, timeline=both[:1]); ver(15, 80, timeline=both)
done(15, 100, timeline=both, merged_seen=["acme/own#7", "acme/other#8"])
ver(16, 0); done(16, 40, merged_seen=["acme/dark#3"])
r = subprocess.run([sys.executable, TOOL, "--config", str(CONFIG), "--store", str(ONE), "--repo", "Acme/Own", "--json"], capture_output=True, text=True,
                   env={**os.environ, "HOME": str(T / "home")}, timeout=120)
check("10 the run with two repositories exits 0", r.returncode == 0, r.stderr)
rec = json.loads(r.stdout or "{}")
row = {x["item"].rpartition("#")[2].lstrip("a"): x for x in rec.get("items", [])}
got = {k: round(v, 3) for k, v in row.get("15", {}).get("repos", {}).items()}
check("10 each repository ends at its own last live line, the member's time taken out up to there", got == {"acme/own": 50, "acme/other": 70}, row.get("15"))
check("10 an item with no live line counts in no repository", row.get("16", {}).get("repos") == {}, row.get("16"))
rs = {k: (v["n"], round(v["median"], 3)) for k, v in rec.get("by_repo", {}).items()}
check("10 the figures per repository", rs == {"acme/own": (1, 50), "acme/other": (1, 70)}, rec.get("by_repo"))

use(S2)
two = [line("PR acme/other#9", 30)]
ver(17, 0); ver(17, 30, timeline=two); done(17, 40, timeline=two, merged_seen=["acme/other#9"])
ver(18, -2 * 1440)
boards_toml = toml + f'\n[board_create]\nboards_dir = "{T / "boards"}"\n[released.repos]\n"acme/other" = {{ checkout = "{CO}" }}\n'
boards_toml, found = re.subn(r'(?m)^repos = \[\]', 'repos = ["other", "nowhere"]', boards_toml); assert found == 1
MAINCONF = T / "all.toml"; MAINCONF.write_text(boards_toml.replace(f'store = "{tmp}/store"', f'store = "{ONE}"'), encoding="utf-8")
second = toml.replace(f'store = "{tmp}/store"', f'store = "{S2}"').replace(f'state = "{tmp}/state"', f'state = "{B2 / "state"}"')
(B2 / "stackshot.toml").write_text(second + '\n[behind_frontdoor]\nboard_name = "second-board"\n', encoding="utf-8")
r = subprocess.run([sys.executable, TOOL, "--config", str(MAINCONF), "--all-boards", "--repo", "acme/own", "--json"], capture_output=True, text=True,
                   env={**os.environ, "HOME": str(T / "home")}, timeout=300)
check("11 --all-boards exits 0", r.returncode == 0, r.stderr)
rec = json.loads(r.stdout or "{}")
repos = {x["repo"]: x for x in rec.get("repos", [])}
check("11 one row per repository over both boards", {k: v["n"] for k, v in repos.items()} == {"acme/own": 1, "acme/other": 2} and round(repos["acme/other"]["median"], 3) == 50, rec)
check("11 the durations are written out", repos.get("acme/own", {}).get("median_text") == "50m" and repos["acme/own"]["p90_text"] == "50m", repos)
check("11 the median day's merges of the live checkout", repos.get("acme/other", {}).get("per_day") == 2, repos)
check("11 a repository with merges and no live time is named", rec.get("unrecorded") == ["dark"] and repos.get("acme/own", {}).get("name") == "own", rec.get("unrecorded"))
opened = {x["board"]: x for x in rec.get("open", [])}
check("11 the merges of the last 24 hours, and each item's completion for the page's window", rec.get("merged", {}).get("acme/other") == sum(time.time() - 86400 <= (today - dt.timedelta(days=1)).timestamp() for _ in range(2))
      and all("completed" in x and b["recent_left_out"] == 0 for b in rec.get("boards", []) for x in b["items"]), (rec.get("merged"), rec.get("boards")))
check("11 each board's open items and their age", opened.get("second-board", {}).get("n") == 1 and opened["second-board"]["oldest_text"] == "5d" and rec.get("unread") == [], rec.get("open"))
check("11 the merges per day of the pages' repositories, today last and not yet merged in; one with no checkout is not counted as zero", rec.get("daily_merged") == {"other": [2] * 13 + [0], "nowhere": None}, rec.get("daily_merged"))
r = subprocess.run([sys.executable, "-c", "import sys; sys.path.insert(0, sys.argv[1]); from stackshot.service.decision_time import duration; print([duration(x) for x in (0, 59.4, 143, 886, 2879, 2880, 31680)])",
                    STACK], capture_output=True, text=True, env={**os.environ, "STACKSHOT_CONFIG": str(CONFIG), "HOME": str(T / "home")})
check("11 how a duration reads", r.stdout.strip() == "['0m', '59m', '2h 23m', '14h 46m', '47h 59m', '2d', '22d']", r.stdout + r.stderr)

# the graph's daily medians: days of the board's zone (New York here, not the Korea the test machine may be in) by completion time, today last; a day with no item has no median; the week is pooled over its items
now = dt.datetime(2026, 12, 20, 18, 0, tzinfo=ZoneInfo("America/New_York")).timestamp()
zoned, found = re.subn(r'(?m)^timezone = "[^"]*"', 'timezone = "America/New_York"', toml); assert found == 1
ZONED = T / "zoned.toml"; ZONED.write_text(zoned, encoding="utf-8")
items = [{"repos": {"o/a": m}, "completed": now - back} for m, back in ((100, 17 * 3600), (300, 18 * 3600 - 60), (50, 18 * 3600 + 60), (900, 8 * 86400))]      # 17 h ago is today 01:00, 18 h and a minute ago yesterday 23:59
r = subprocess.run([sys.executable, "-c", "import json, sys; sys.path.insert(0, sys.argv[1]); from stackshot.service.decision_time import daily; print(json.dumps(daily([{'items': json.loads(sys.argv[2])}], float(sys.argv[3]))))",
                    STACK, json.dumps(items), str(now)], capture_output=True, text=True, env={**os.environ, "STACKSHOT_CONFIG": str(ZONED), "HOME": str(T / "home")})
got = json.loads(r.stdout or "{}").get("o/a", {"days": [], "week": None}); days = {d["date"]: (d["n"], d["median"]) for d in got["days"]}
check("12 the daily medians are of 14 days in the board's zone, today last", len(days) == 14 and list(days)[-1] == "2026-12-20" and list(days)[0] == "2026-12-07", (r.stderr, list(days)))
check("12 an item counts on the board's day it was completed; a day with none is a gap, not zero", (days.get("2026-12-20"), days.get("2026-12-19"), days.get("2026-12-18"), days.get("2026-12-12")) == ((2, 200), (1, 50), (0, None), (1, 900)), days)
check("12 the 7-day median is over the items of the last 7 days together", got["week"] == 100, got["week"])

# which files the figures and the open ages read, and that a long-running reader opens an unchanged one once
PIN = T / "pin"; (PIN / "a").mkdir(parents=True)
def put(n, **kw):
    (PIN / f"a/{n}.json").write_text(json.dumps({"id": str(n), "status": "open", "updated": time.time() - 100, "metadata": {**AGENT, "project": "projects/alpha"}, **kw}))
put(1); put(1, status="completed", metadata={**AGENT, "outcome": "done"}); put(2)
put(3, status="completed", metadata={**AGENT, "outcome": "done", "test": True}); put(6, metadata={**AGENT, "test": True})
(PIN / "a/4.json").write_text("{not json"); (PIN / "a/10.json").write_text("[]")
for a in (["init", "-q"], ["add", "-A"], ["commit", "-q", "-m", "pin"]):
    subprocess.run(["git", "-C", str(PIN), "-c", "user.name=t", "-c", "user.email=t@example.invalid", *a], check=True)
PROBE = """
import json, sys, time
sys.path.insert(0, sys.argv[1])
from pathlib import Path
from stackshot.core import filecache
from stackshot.service import decision_time as d
filecache.FRESH_NS = 0
store = Path(sys.argv[2])
def answer():
    rows, unread = d.collect(store, time.time(), 14)
    ages, bad = d.open_ages(store, time.time())
    return {"rows": [r["item"] for r in rows], "unread": [[u["item"], u["why"].split(":")[0]] for u in unread], "open": len(ages), "bad": bad}
first = answer()
opened, loads, load = [], json.loads, json.load
def seen(f, *a, **k):
    opened.append(Path(f.name).name)
    return load(f, *a, **k)
json.load = seen
text = Path.read_text
def read(self, *a, **k):
    if self.parent == store / "a": opened.append(self.name)
    return text(self, *a, **k)
Path.read_text = read
again = answer()
(store / "a/2.json").write_text(json.dumps({"id": "2", "status": "completed", "metadata": {}}))
print(json.dumps({"first": first, "again": again, "opened": sorted(set(opened)), "after": answer()["open"]}))
"""
r = subprocess.run([sys.executable, "-c", PROBE, STACK, str(PIN)], capture_output=True, text=True, env={**os.environ, "STACKSHOT_CONFIG": str(CONFIG), "HOME": str(T / "home")})
got = json.loads(r.stdout or "{}"); first = got.get("first", {})
short = lambda ids: [x.rpartition("#")[2].lstrip("a") for x in ids]
check("13 the done item is listed, a test item never; a torn file and one that holds no item are named in the order of their paths", short(first.get("rows", [])) == ["1"]
      and short(u[0] for u in first.get("unread", [])) == ["10", "4"] and first.get("open") == 1 and short(first.get("bad", [])) == ["10", "4"], (r.stderr, first))
check("13 a second read answers the same and opens no unchanged done or test item (the open one for its created time, and those that do not parse)", got.get("again") == first and set(got.get("opened", ["1.json"])) <= {"2.json", "4.json", "10.json"}, got)
check("13 a write is seen by the next read", got.get("after") == 0, got)

print(f"{len(ran) - len(fails)}/{len(ran)} passed")
sys.exit(1 if fails else 0)
