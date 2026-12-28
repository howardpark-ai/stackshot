"""No job of a VM builder's pull request (head branch under vm/), nor of a merge-queue entry that holds one, runs on a self-hosted runner (docs/ci.md, "VM builders' branches").

Every job of every workflow is read, so a job added later without the guard fails here. For each event the decision script of .github/workflows/route.yml is run as written, against a
stand-in `gh`, and each job's `runs-on` is evaluated with its answer and with every repository variable naming a self-hosted runner."""
import fcntl, json, os, pathlib, re, subprocess, sys, tempfile

import yaml

ROOT = pathlib.Path(__file__).resolve().parent.parent
WORKFLOWS = ROOT / ".github" / "workflows"
ROUTE = "./.github/workflows/route.yml"
HOSTED = {"ubuntu-latest", "windows-latest"}
SELF = '["self-hosted","pool"]'
failed = []


def check(label, ok, detail=""):
    print(("ok   " if ok else "FAIL ") + label + ("" if ok or detail == "" else f"  [{detail}]"))
    if not ok:
        failed.append(label)


flows = {p.name: yaml.safe_load(p.read_text(encoding="utf-8")) for p in sorted([*WORKFLOWS.glob("*.yml"), *WORKFLOWS.glob("*.yaml")])}
decide = next(s for s in flows["route.yml"]["jobs"]["decide"]["steps"] if s.get("id") == "decide")


def git_sha(n):
    return f"{n:040x}"


MAIN = git_sha(1)


def entry(*branches):
    """the commits ahead of main of a merge-queue entry of these pull requests, and the pull requests behind each head: (head sha, replies by path)"""
    head, commits, replies = MAIN, [], {}
    for i, branch in enumerate(branches):
        member, merge = git_sha(100 + i), git_sha(200 + i)
        commits += [{"sha": member, "parents": [{"sha": MAIN}]}, {"sha": merge, "parents": [{"sha": head}, {"sha": member}]}]
        replies[f"commits/{member}/pulls?per_page=100"] = [{"head": {"sha": member, "ref": branch}}]
        head = merge
    replies[f"compare/main...{head}?per_page=250"] = {"total_commits": len(commits), "commits": commits}
    return head, replies


def route(event, ref="refs/pull/7/merge", head_ref="", group=None):
    """what route.yml's step writes for this event; `group` is (head sha, replies), a path with no reply is a failed lookup"""
    sha, replies = group or ("", {})
    with tempfile.TemporaryDirectory() as d:
        d = pathlib.Path(d)
        lock = os.open(d, os.O_RDONLY)
        fcntl.flock(lock, fcntl.LOCK_EX)   # systemd-tmpfiles' ageing skips a folder held with flock
        (d / "replies.json").write_text(json.dumps({f"repos/o/r/{k}": v for k, v in replies.items()}))
        (d / "gh").write_text(f"#!{sys.executable}\nimport json, sys\nr = json.load(open({str(d / 'replies.json')!r}))\nif sys.argv[2] not in r: sys.exit('gh: HTTP 403')\nprint(json.dumps(r[sys.argv[2]]))\n")
        (d / "gh").chmod(0o755)
        env = {"PATH": f"{d}{os.pathsep}{os.environ['PATH']}", "REPO": "o/r", "BASE": "main", "EVENT": event, "REF": ref, "HEAD_REF": head_ref, "GROUP_SHA": sha, "GITHUB_OUTPUT": str(d / "out")}
        subprocess.run([sys.executable, "-c", decide["run"]], env=env, check=True, capture_output=True, text=True, timeout=60)
        answer = (d / "out").read_text().strip().removeprefix("self_hosted=")
        os.close(lock)
        return answer


def labels(job, event, ref, answer, matrix):
    """the labels a job's `runs-on` gives (GitHub's && and || return an operand, as Python's and/or do). Anything this does not read raises, so a new shape fails the check"""
    runs_on = job.get("runs-on")
    if isinstance(runs_on, str) and runs_on in HOSTED:
        return [runs_on]
    m = re.fullmatch(r"\$\{\{ fromJSON\((.*)\) \}\}", str(runs_on))
    if not m:
        return [f"unread: {runs_on}"]
    needs = job.get("needs") or []
    values = {"needs.route.outputs.self_hosted": answer if "route" in ([needs] if isinstance(needs, str) else needs) else "",
              "github.event_name": event, "github.ref": ref, "github.event.pull_request.head.repo.fork": False, **{f"matrix.{k}": v for k, v in matrix.items()}}
    lits, names = [], {}

    def keep(value):
        lits.append(value)
        return f"V{len(lits) - 1}"

    e = re.sub(r"'[^']*'", lambda s: keep(s.group(0)[1:-1]), m.group(1))
    e = re.sub(r"\bvars\.\w+", lambda _: keep(SELF), e)
    for name, value in sorted(values.items(), key=lambda kv: -len(kv[0])):
        e = re.sub(re.escape(name) + r"(?![\w.])", lambda _, v=value: keep(v), e)
    e = e.replace("&&", " and ").replace("||", " or ")
    if not re.fullmatch(r"(V\d+|and|or|==|!=|\(|\)|\s)+", e):
        return [f"unread: {runs_on}"]
    names = {f"V{i}": v for i, v in enumerate(lits)}
    return json.loads(eval(e, {"__builtins__": {}}, names))


def legs(job):
    matrix = (job.get("strategy") or {}).get("matrix")
    if not isinstance(matrix, dict) or "include" in matrix:
        return [{}]   # a matrix made at run time: a runs-on that reads it is unread, which fails
    out = [{}]
    for key, values in matrix.items():
        out = [{**leg, key: v} for leg in out for v in values]
    return out


def self_hosted(workflows, event, ref, answer):
    """the jobs that could land on a self-hosted runner, as (file, job, labels)"""
    bad = []
    for name, flow in workflows.items():
        for jid, job in flow["jobs"].items():
            if "uses" in job:
                if job["uses"] != ROUTE:   # a called workflow this check does not read
                    bad.append((name, jid, job["uses"]))
                continue
            for leg in legs(job):
                got = labels(job, event, ref, answer, leg)
                if not set(got) <= HOSTED:
                    bad.append((name, jid, got))
    return bad


GROUP_REF = f"refs/heads/gh-readonly-queue/main/pr-7-{MAIN}"
mg_vm_first, mg_vm_last, mg_clean = entry("vm/box/fix", "feat/a"), entry("feat/a", "vm/box/fix"), entry("feat/a", "feat/b")
unfound = (mg_clean[0], {k: v for k, v in mg_clean[1].items() if not k.startswith("commits/")})
no_pull = (mg_clean[0], {k: ([] if k.startswith("commits/") else v) for k, v in mg_clean[1].items()})
(clean_path, clean_cmp), = [(k, v) for k, v in mg_clean[1].items() if k.startswith("compare/")]
cut = (mg_clean[0], {**mg_clean[1], clean_path: {**clean_cmp, "total_commits": 900}})
squashed = (git_sha(5), {f"compare/main...{git_sha(5)}?per_page=250": {"total_commits": 1, "commits": [{"sha": git_sha(5), "parents": [{"sha": MAIN}]}]}})

MUST_BE_HOSTED = {
    "a pull request from a vm/ branch": ("pull_request", "refs/pull/7/merge", {"head_ref": "vm/box/fix"}),
    "a merge-queue entry whose first pull request is a vm/ one": ("merge_group", GROUP_REF, {"group": mg_vm_first}),
    "a merge-queue entry whose last pull request is a vm/ one": ("merge_group", GROUP_REF, {"group": mg_vm_last}),
    "a merge-queue entry, the comparison failing": ("merge_group", GROUP_REF, {"group": (mg_clean[0], {})}),
    "a merge-queue entry, a pull request lookup failing": ("merge_group", GROUP_REF, {"group": unfound}),
    "a merge-queue entry, a commit with no pull request": ("merge_group", GROUP_REF, {"group": no_pull}),
    "a merge-queue entry, more commits than the reply holds": ("merge_group", GROUP_REF, {"group": cut}),
    "a merge-queue entry that is not made of merge commits": ("merge_group", GROUP_REF, {"group": squashed}),
    "a push to a vm/ branch": ("push", "refs/heads/vm/box/fix", {}),
    "a pull request from a VM/ branch, in capitals": ("pull_request", "refs/pull/7/merge", {"head_ref": "VM/box/fix"}),
    "a merge-queue entry with a Vm/ pull request": ("merge_group", GROUP_REF, {"group": entry("feat/a", "Vm/box/fix")}),
    "a push to a Vm/ branch": ("push", "refs/heads/Vm/box/fix", {}),
    "a push to a queue branch": ("push", "refs/heads/queue/main/g1", {}),
    "a manual run on a vm/ branch": ("workflow_dispatch", "refs/heads/vm/box/fix", {}),
    "an event the decision does not know": ("pull_request_target", "refs/heads/main", {}),
}
for label, (event, ref, kw) in MUST_BE_HOSTED.items():
    answer = route(event, ref, **kw)
    bad = self_hosted(flows, event, ref, answer)
    check(f"{label}: every job of every workflow is GitHub-hosted", answer == "false" and not bad, (answer, bad[:3]))
    check(f"{label}: still hosted when the route job gives no answer", not self_hosted(flows, event, ref, ""), self_hosted(flows, event, ref, "")[:3])

# the checks above are not vacuous: other work still reaches the self-hosted runners
for label, event, ref, kw in (("a pull request from another branch", "pull_request", "refs/pull/7/merge", {"head_ref": "feat/a"}),
                              ("a merge-queue entry with no vm/ pull request", "merge_group", GROUP_REF, {"group": mg_clean}),
                              ("a push to main", "push", "refs/heads/main", {})):
    answer = route(event, ref, **kw)
    check(f"{label}: may use a self-hosted runner", answer == "true" and self_hosted(flows, event, ref, answer), answer)

# a job added later without the guard is found, whatever way it names the runner
for how, job in (("a repository variable", {"runs-on": "${{ fromJSON(vars.LIGHT_RUNNER || '[\"ubuntu-latest\"]') }}"}),
                 ("labels", {"runs-on": ["self-hosted", "pool"]}),
                 ("a bare label", {"runs-on": "self-hosted"}),
                 ("the guard without `needs: route`, read as no answer", {"runs-on": "${{ fromJSON(needs.route.outputs.self_hosted == '' && '[\"self-hosted\"]' || '[\"ubuntu-latest\"]') }}"}),
                 ("another called workflow", {"uses": "./.github/workflows/other.yml"})):
    added = {**flows, "tests.yml": {**flows["tests.yml"], "jobs": {**flows["tests.yml"]["jobs"], "new": job}}}
    for event, ref in (("pull_request", "refs/pull/7/merge"), ("merge_group", GROUP_REF), ("push", "refs/heads/vm/box/fix")):
        check(f"an added job naming its runner by {how} fails the check on {event}", [b[1] for b in self_hosted(added, event, ref, "false")] == ["new"])

# A `route` job that fails or times out must not SKIP what waits for it: GitHub counts a skipped required job as passed. So every job below `route`, directly or through
# another job, has a status function in its `if:`; its `runs-on:` then reads an empty answer, which is hosted (checked above).
def skipped_without_route(workflows):
    bad = []
    for name, flow in workflows.items():
        jobs = flow["jobs"]

        def below(jid, jobs=jobs):
            need = jobs[jid].get("needs") or []
            return any(n == "route" or below(n) for n in ([need] if isinstance(need, str) else need))

        bad += [(name, jid) for jid, job in jobs.items() if below(jid) and not any(f in str(job.get("if", "")) for f in ("!cancelled()", "always()"))]
    return bad


check("a failed route job skips no job: every job below it has a status function in its `if:`", not skipped_without_route(flows), skipped_without_route(flows))
plain = {"a.yml": {"jobs": {"route": {}, "one": {"needs": "route", "if": "${{ !cancelled() }}"}, "two": {"needs": ["one"]}, "three": {"needs": "route", "if": "github.event_name == 'push'"}}}}
check("that check finds a job without one, also behind another job", skipped_without_route(plain) == [("a.yml", "two"), ("a.yml", "three")])

sys.exit(1 if failed else 0)
