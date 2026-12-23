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

print(f"{len(ran) - len(fails)}/{len(ran)} passed")
sys.exit(1 if fails else 0)
