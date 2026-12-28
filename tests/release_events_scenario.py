"""release_events_scenario.py: release.sh writes a line of <state>/releases/pr-<n>.events.jsonl at each step (stage_event), and an event that cannot be written changes nothing of the release.
release.sh is run by the release suites' harness beside its stubs: no network, no systemd call, no GitHub.

  1  a lone release: the lines are JSON of five keys and give the same stages, in the same order, as the log's words; a failed release says so and leaves no stage
  2  a write that cannot happen (a folder stands where the file goes): the same exit status, deploy, messages and decision trace, and nothing printed about it
  3  a group release: each PR has its own events, up to deployed
  4  stage_event itself: quotes, backslashes, control characters and a long detail still make one JSON line; no stage is null; a FIFO at the path or a write that stalls holds nothing
  5  the import direction: web/ui/releasing.py reads release.sh's files through core/release_stage.py, never through audit/

    tests/run-suite release_events        -> exit 0 / 1"""
from _release_harness import BASE, GOOD, STACK, _norm, check, fast, finish, json, os, pathlib, re, red, shutil, subprocess, sys, tempfile, time
import ast

sys.path.insert(0, STACK)
from stackshot.core import release_stage as rs

KEYS = ["ts", "stage", "event", "sha", "detail"]


def said(s, pr="23"):
    p = s["dir"] / f"releases/pr-{pr}.events.jsonl"
    return p.read_text() if p.is_file() else ""


def stages(entries):
    out = []
    for i in range(1, len(entries) + 1):
        got = rs._fold(entries[:i], time.time())
        key = got.key if got else ""
        if not out or out[-1] != key:
            out.append(key)
    return [k for k in out if k]


def decided(s): return (s["rc"], s["deployed"], len(s["msgs"]), len(red(s)), [_norm(l, s["dir"]) for l in s["trace"]])


BLOCK = {"releases/pr-23.events.jsonl/x": ""}

ok = fast("ev-ok", merge="ok")
rows = [json.loads(l) for l in said(ok).splitlines()]
check("1 every line is one JSON object of ts, stage, event, sha, detail", rows and all(list(r) == KEYS and re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ", r["ts"]) for r in rows), said(ok))
by_events, by_log = stages(rs._event_entries(said(ok))), stages(rs._log_entries(ok["log"]))
check("1 the events give the stages the log's words give, in the same order", by_events == by_log and by_events[-1] in ("deployed", "live_check"), (by_events, by_log, said(ok), ok["log"][-900:]))
check("1 …the steps are named: the start (with the repository), the merge, done", rows[0]["event"] == "start" and rows[0]["detail"] and {"queue_merged", "done"} <= {r["event"] for r in rows}, [r["event"] for r in rows])

bad = fast("ev-fail", merge="ok", deploy_fail="1")
last = [json.loads(l) for l in said(bad).splitlines()]
check("1 a failed release: a failed event naming the step, and no stage stands", bad["rc"] == 1 and any(r["event"] == "failed" and r["detail"].startswith("deploy") for r in last) and rs.stage_of(said(bad), "", time.time()) is None, said(bad))

for name, kw, base in (("a release that goes through", {}, ok), ("a release whose deploy fails", {"deploy_fail": "1"}, bad)):
    s = fast("ev-block", merge="ok", files=BLOCK, **kw)
    check(f"2 the events cannot be written, {name}: the same outcome, messages and decisions, and nothing said of it",
          (s["dir"] / "releases/pr-23.events.jsonl").is_dir() and decided(s) == decided(base) and "events.jsonl" not in s["out"] + s["log"], (decided(s), decided(base), s["out"][-600:]))

M1 = "a1a1a1a" + "0" * 33; M2 = "b2b2b2b" + "0" * 33
ON = 'mode = "on"\ndeploy_lock = "@DIR@/releases/deploy.lock"\n'
GROUP = dict(merge="ok", raw=["--run-group", "23", "25"], mqhost=ON, mq="off", units="", history=",".join([GOOD, BASE, M1, M2]), live=BASE, live_after=M2, tip=M2, fullshas=f"{M1},{M2}",
             runs=json.dumps([{"databaseId": 7, "headSha": M2}]), mq_prs=f"23=merged@{M1[:7]},25=merged@{M2[:7]}")
queue = {"releases/queue": "23\n25\n", "releases/queue.started": "23\n"}
g = fast("ev-group", files=queue, **GROUP)
for n in ("23", "25"):
    got = rs.stage_of(said(g, n), "", time.time())
    check(f"3 a group release: PR #{n} has its own events, up to deployed", g["rc"] == 0 and got is not None and got.key in ("deployed", "live_check") and {"enqueued", "merged", "done"} <= {json.loads(l)["event"] for l in said(g, n).splitlines()}, (g["rc"], said(g, n)))
gb = fast("ev-group-block", files={**queue, "releases/pr-25.events.jsonl/x": ""}, **GROUP)
check("3 …one member's events cannot be written: the group goes as before", decided(gb) == decided(g) and said(gb) != "", (decided(gb), decided(g)))

# ---- 4. stage_event alone
FN = re.search(r"(?ms)^stage_event\(\) \{.*?^\}\n", pathlib.Path(STACK, "release.sh").read_text()).group(0)
with tempfile.TemporaryDirectory(prefix="relevents-") as d:
    detail = 'say "no"\\n\\ back\nnext\tend ' + "x" * 400
    r = subprocess.run(["bash", "-c", f'set -euo pipefail\nLOGDIR=$1\n{FN}pr=5\nstage_event main_note - abc "$2"\nEV_PRS="6 7" stage_event removed "" "" gone\nLOGDIR=$1/none stage_event done deployed\necho after', "bash", d, detail],
                       capture_output=True, text=True, timeout=30)
    lines = pathlib.Path(d, "pr-5.events.jsonl").read_text().splitlines()
    one = json.loads(lines[0])
    check("4 a detail of quotes, backslashes and control characters is one line that reads back, cut at 300 characters; no stage is null",
          len(lines) == 1 and one["stage"] is None and one["sha"] == "abc" and one["detail"] == re.sub(r"[\x00-\x1f]", " ", detail)[:300], (r.stderr, lines))
    check("4 EV_PRS names the PRs, \"\" is a cleared stage", all(json.loads(pathlib.Path(d, f"pr-{n}.events.jsonl").read_text())["stage"] == "" for n in (6, 7)), r.stderr)
    check("4 a write that fails returns 0 and prints nothing, under set -euo pipefail", r.returncode == 0 and r.stdout == "after\n" and r.stderr == "", (r.returncode, r.stdout, r.stderr))

    bash = shutil.which("bash")
    head = f'set -euo pipefail\nLOGDIR=$1\n{FN}pr=5\n'
    os.mkfifo(os.path.join(d, "pr-9.events.jsonl"))
    t0 = time.time()
    os.symlink("/dev/zero", os.path.join(d, "pr-10.events.jsonl")); os.symlink(os.path.join(d, "pr-11.events.jsonl"), os.path.join(d, "pr-11.events.jsonl"))
    r = subprocess.run([bash, "-c", head + 'EV_PRS="9 10 11 8" stage_event done deployed\necho "after ${EV_OFF:-on}"', "bash", d], capture_output=True, text=True, timeout=30)
    check("4 a FIFO, a device or a link to itself at the events path is not opened: no wait, and the next PR's file is written", r.returncode == 0 and r.stdout == "after on\n" and time.time() - t0 < 5 and pathlib.Path(d, "pr-8.events.jsonl").is_file(), (time.time() - t0, r.stdout, r.stderr))
    slow = pathlib.Path(d, "bin"); slow.mkdir()
    (slow / "bash").write_text("#!/bin/sh\nexec sleep 30\n"); (slow / "bash").chmod(0o755)       # the writing child, stalled
    t0 = time.time()
    r = subprocess.run([bash, "-c", head + 'for i in 1 2 3 4 5 6 7 8; do stage_event done deployed; done\necho "after $EV_OFF"', "bash", d], env={**os.environ, "PATH": f"{slow}:{os.environ['PATH']}"}, capture_output=True, text=True, timeout=60)
    check("4 a write that stalls is cut after its limit, once: the later events are not tried", r.returncode == 0 and r.stdout == "after 1\n" and 0.9 <= time.time() - t0 < 6, (time.time() - t0, r.stdout, r.stderr))

names = {f"{n.module}.{a.name}" for n in ast.walk(ast.parse(pathlib.Path(STACK, "stackshot/web/ui/releasing.py").read_text(encoding="utf-8"))) if isinstance(n, ast.ImportFrom) for a in n.names}
check("5 web/ui/releasing.py reads a release from core/ and imports nothing of audit/: the two stay out of one import cycle", "stackshot.core.release_stage" in names and not any(x.startswith("stackshot.audit") for x in names), sorted(names))

finish()
