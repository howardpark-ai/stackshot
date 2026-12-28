"""Scenario test for tools/log_compact_report.py, the counted dry run of the router's log segments and compaction: a scratch state folder, the tool run as a command, no server.

Covers: each count on a routing log, live.jsonl and calls.jsonl written by hand in the current and the old forms; nothing under the state folder changes; a config and a state folder that are
not there; a log that cannot be read.

    tests/run-suite log_compact_report        -> exit 0 / 1"""
import json, os, pathlib, subprocess, sys, time

SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _scratch, _instance, _env
tmp = _scratch.mkdtemp(prefix="logcompacttest-"); T = pathlib.Path(tmp)
_env.write(tmp, _instance.apply(_instance.base_toml()))
TOOL = os.path.join(STACK, "stackshot/tools/log_compact_report.py"); CFG = f"{tmp}/stackshot.toml"

fails = []
def check(name, ok, got):
    print(("ok   " if ok else "FAIL ") + name)
    if not ok:
        fails.append(name); print("     ", got)

def run(*a): return subprocess.run([sys.executable, TOOL, *a], capture_output=True, text=True, env={**os.environ}, timeout=300)
def tree(): return {str(p.relative_to(T)): (p.stat().st_mtime_ns, p.read_bytes() if p.is_file() else b"") for p in (T / "state").rglob("*")}
def write(path, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join((r if isinstance(r, str) else json.dumps(r)) + "\n" for r in rows), encoding="utf-8")

(T / "state").mkdir(exist_ok=True)
empty = run("--config", CFG, "--json")
check("1 no log yet: exit 0, no row, a total of zeros", empty.returncode == 0 and json.loads(empty.stdout)["logs"] == [] and set(json.loads(empty.stdout)["total"].values()) == {0}, (empty.returncode, empty.stdout, empty.stderr[-400:]))

NOW = time.time(); OLD = NOW - 90 * 86400
write(T / "state/routing/projects__a.jsonl", [
    {"id": "aaaaaa", "ts": OLD, "kind": "anchor", "text": "a secret gist"},
    {"id": "aaaaaa", "ts": OLD, "ruling": "held", "reason": "kept from everyone"},
    {"id": "aaaaaa", "reminder": "agent", "ts": OLD},
    {"id": "bbbbbbbbbbbb", "ts": OLD, "kind": "board"},
    {"id": "bbbbbbbbbbbb", "ts": NOW, "ruling": "held", "next_turn": "person", "reason": "x"},
    {"id": "cccccccccccc", "ts": NOW, "kind": "message"},
    {"id": "cccccccccccc", "ts": NOW, "ruling": "passed", "reason": "x"},
    "not json",
    "[1]",
    {"id": "dddddddddddd", "kind": "anchor"},
])
write(T / "state/router/live.jsonl", [
    {"id": "aaaaaa", "ts": OLD, "status": "ruled", "ruling": "held"},
    {"id": "bbbbbbbbbbbb", "ts": NOW, "status": "ruled", "ruling": "held", "held_for": "x-builder"},
    {"ts": NOW, "status": "steward"},
])
write(T / "state/router/calls.jsonl", [{"ts": OLD, "status": "ok"}, {"ts": NOW, "status": "ok"}])

before = tree()
p = run("--config", CFG, "--json")
res = json.loads(p.stdout) if p.returncode == 0 else {"logs": [], "total": {}}
rows = {r["log"]: r for r in res["logs"]}
a = rows.get("routing/projects__a.jsonl", {}); lv = rows.get("router/live.jsonl", {}); c = rows.get("router/calls.jsonl", {})
pick = lambda r: [r.get(k) for k in ("lines", "older_than_keep", "earlier_months", "rewrite", "split_rulings", "unreadable", "no_time")]
check("2 routing log: lines, old lines, the two old forms, the one ruling in a later month, the unreadable and the untimed", pick(a) == [10, 4, 4, 2, 1, 2, 1]
      and a["forms"] == {"ruling reads as another word": 1, "reminder line": 1} and len(a["months"]) == 1, (p.returncode, a, p.stderr[-600:]))
check("2 live.jsonl: a held line with no held_for and a line of the earlier rollback are to be rewritten; a filed hold is not", pick(lv) == [3, 1, 1, 2, 0, 0, 0]
      and lv["forms"] == {"ruling reads as another word": 1, "status of the earlier rollback": 1}, lv)
check("2 calls.jsonl is counted and has no old form", pick(c) == [2, 1, 1, 0, 0, 0, 0], c)
size = sum(f.stat().st_size for f in (T / "state").rglob("*.jsonl"))
check("2 the total is the sum of the rows, bytes included", res["total"].get("lines") == 15 and res["total"].get("rewrite") == 4 and res["total"].get("bytes") == size, (res["total"], size))
t = run("--config", CFG)
check("3 the text form: one line per log and the total, no line's text", t.returncode == 0 and len(t.stdout.splitlines()) == 4 and t.stdout.splitlines()[-1].startswith("total: 15 lines")
      and "secret gist" not in t.stdout + p.stdout and "nothing written" in t.stderr, (t.stdout, t.stderr[-400:]))
check("3 nothing under the state folder is written, moved or added", tree() == before, sorted(set(tree()) ^ set(before)))

(T / "state/routing/projects__b.jsonl").mkdir()
u = run("--config", CFG)
check("4 a log that cannot be read is named, the rest is counted, exit 1", u.returncode == 1 and "routing/projects__b.jsonl: cannot be read" in u.stdout and "total: 15 lines" in u.stdout, (u.returncode, u.stdout, u.stderr[-400:]))
nc = run("--config", f"{tmp}/no-such.toml")
check("5 a config that is not there is an error", nc.returncode == 2 and "not a file" in nc.stderr, (nc.returncode, nc.stderr))
check("5 it has no --apply", run("--apply").returncode == 2, None)
(T / "state").rename(T / "state-away")
ns = run("--config", CFG)
check("5 a state folder that is not there is an error", ns.returncode == 2 and "not a folder" in ns.stderr, (ns.returncode, ns.stderr[-400:]))

print(f"{len(fails)} failed" if fails else "all passed")
sys.exit(1 if fails else 0)
