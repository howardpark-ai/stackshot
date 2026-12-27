"""The pin of what a scheduled workflow does with its failure issue: the `report` job of suitemap-refresh.yml and of real-registry.yml.

Each workflow's step "open, update or close the issue" is run as GitHub runs it (`bash -e`, from the checkout) with a stub `gh`, and held to the exact calls it makes, their arguments and the exit status.

    tests/run-suite run_issue      -> exit 0 / 1"""
import json, os, pathlib, subprocess
import yaml
import _scratch

ROOT = pathlib.Path(__file__).resolve().parent.parent
T = pathlib.Path(_scratch.mkdtemp(prefix="run-issue-"))
LOG = T / "gh.jsonl"
(T / "gh").write_text("""#!/usr/bin/env python3
import json, os, sys
with open(os.environ["STUB_GH_LOG"], "a") as f:
    f.write(json.dumps(sys.argv[1:]) + "\\n")
verb = sys.argv[2]
if verb == "list":
    print(os.environ.get("STUB_GH_ISSUE", ""))
sys.exit(int(os.environ.get("STUB_GH_RC_" + verb.upper(), "0")))
""")
os.chmod(T / "gh", 0o755)
passed = failed = 0

def check(name, ok, detail=""):
    global passed, failed
    passed, failed = passed + bool(ok), failed + (not ok)
    if not ok:
        print(f"FAIL {name}: {detail}")

# (workflow file, title, the body of a failure, the comment that closes)
WORKFLOWS = [
    ("suitemap-refresh.yml", "the suite map refresh failed",
     "The scheduled refresh of the suite map did not finish (shard plan, shards, merge: {results}). Run id: 12345. The last good map stays in use; pull requests pick by it, and pick more suites as it ages.",
     "A refresh finished green (run id 12345)."),
    ("real-registry.yml", "the nightly real-registry run failed",
     "The nightly run of every suite on the real registry did not finish green (shard plan, shards: {results}). Run id: 12345.",
     "A night finished green (run id 12345)."),
]

def pin(wf, title, body, green):
    job = yaml.safe_load((ROOT / ".github" / "workflows" / wf).read_text())["jobs"]["report"]
    step = next(s for s in job["steps"] if s.get("name") == "open, update or close the issue")

    def run(results, **stub):
        LOG.write_text("")
        env = {"PATH": f"{T}:{os.environ['PATH']}", "HOME": str(T), "STUB_GH_LOG": str(LOG), "REPO": "o/r",
               "RUN_ID": "12345", "TITLE": job["env"]["TITLE"], "RESULTS": results, **stub}
        r = subprocess.run(["bash", "-e", "-c", step["run"]], capture_output=True, text=True, env=env, cwd=ROOT)
        return r.returncode, [json.loads(line) for line in LOG.read_text().splitlines()]

    check(f"{wf}: the title", job["env"]["TITLE"] == title, job["env"]["TITLE"])
    find = ["issue", "list", "--repo", "o/r", "--state", "open", "--search", f'"{title}" in:title', "--json", "number,title",
            "--jq", f'[.[] | select(.title == "{title}")] | first | .number // empty']
    create = lambda res: ["issue", "create", "--repo", "o/r", "--title", title, "--body", body.format(results=res)]
    comment = lambda res: ["issue", "comment", "7", "--repo", "o/r", "--body", body.format(results=res)]
    close = ["issue", "close", "7", "--repo", "o/r", "--comment", green]
    ok = "success success"
    cases = [("green, no issue", ok, {}, 0, [find]),
             ("green, issue open", ok, {"STUB_GH_ISSUE": "7"}, 0, [find, close])]
    for word in ("failure", "cancelled", "skipped"):
        res = f"success {word}"
        cases += [(f"{word}, no issue", res, {}, 1, [find, create(res)]),
                  (f"{word}, issue open", res, {"STUB_GH_ISSUE": "7"}, 1, [find, comment(res)])]
    bad = "failure success"
    cases += [("the list fails: a new issue", bad, {"STUB_GH_RC_LIST": "4"}, 1, [find, create(bad)]),
              ("the list answers no number: a new issue", bad, {"STUB_GH_ISSUE": "7;x"}, 1, [find, create(bad)]),
              ("create fails: its status", bad, {"STUB_GH_RC_CREATE": "3"}, 3, [find, create(bad)]),
              ("comment fails: its status", bad, {"STUB_GH_ISSUE": "7", "STUB_GH_RC_COMMENT": "3"}, 3, [find, comment(bad)]),
              ("close fails: its status", ok, {"STUB_GH_ISSUE": "7", "STUB_GH_RC_CLOSE": "3"}, 3, [find, close])]
    for name, results, stub, rc, calls in cases:
        got = run(results, **stub)
        check(f"{wf}, {name}", got == (rc, calls), got)

for row in WORKFLOWS:
    pin(*row)

print(f"{passed}/{passed + failed} checks passed")
raise SystemExit(1 if failed else 0)
