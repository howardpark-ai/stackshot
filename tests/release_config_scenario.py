"""Scenario test for release.toml, tools/release_config.py and release.sh's RELEASE_TRACE (stage 1 of the shared release engine: nothing reads the file for a decision yet).

The loader (`python3 -I tools/release_config.py [DIR]`) prints `section.key=value` lines; the shell never parses TOML. What this suite holds:
  - release.toml's values are what stackshot does today: the defaults release.sh gives its own settings (WAIT_CHECKS, QUEUE_WAIT, TESTS_CHECK ... and the RELEASE_* / DEPLOY_LOCK_WAIT variables that
    override them, found in release.sh's text, so a renamed variable or a changed default fails here), and what core/config.py returns for a host file that holds stackshot's live [release] and [fleet] values;
  - the loader's own rules: defaults filled in from [repo] name, a list printed as words, a key outside the schema, a wrong type, a missing file and a bad mode refused with exit 2 and nothing on stdout;
  - RELEASE_TRACE: the same scenario twice gives the same trace, a line names each outside call the stand-ins saw (the merge-queue enqueue, the deploy, the report), and with the variable unset no file is written.

    tests/run-suite release_config        → exit 0 / 1"""
import json, os, pathlib, re, shlex, subprocess, sys, tempfile
import _scratch
from _release_harness import STACK, check, enqueues, finish, scenario

LOADER = os.path.join(STACK, "tools", "release_config.py")
RELEASE_SH = pathlib.Path(STACK, "release.sh").read_text()
TMP = pathlib.Path(_scratch.mkdtemp(prefix="releasetest-config-"))


def load(directory, *, home=None):
    """(exit status, stdout, stderr) of the loader as the engine starts it: python3 -I, a folder that holds release.toml."""
    r = subprocess.run([sys.executable, "-I", LOADER, str(directory)], capture_output=True, text=True, env={"PATH": os.environ.get("PATH", ""), "HOME": str(home or TMP)})
    return r.returncode, r.stdout, r.stderr


def parse(text): return dict(l.split("=", 1) for l in text.splitlines())


def folder(name, toml):
    d = TMP / name; d.mkdir(); (d / "release.toml").write_text(toml); return d


rc, out, err = load(STACK, home=TMP / "home")
live = parse(out)
check("loader: this checkout's release.toml loads (exit 0, no stderr), every key of the schema once", rc == 0 and err == "" and len(live) == len(out.splitlines()) == 27, (rc, err, out[:300]))

# --- what release.sh does today: each assignment of a setting, its variable and its default, read from release.sh's own text, run by bash with and without the variable
SETTINGS = {   # loader key -> (release.sh variable, the variables that override it); poll_s is one number in the toml and three settings in release.sh
    "wait.checks_s": [("WAIT_CHECKS", "RELEASE_WAIT_CHECKS")], "wait.queue_s": [("QUEUE_WAIT", "RELEASE_QUEUE_WAIT")], "wait.orphan_queued_s": [("ORPHAN_QUEUED", "RELEASE_ORPHAN_QUEUED")],
    "wait.lock_s": [("LOCK_WAIT", "DEPLOY_LOCK_WAIT")], "repo.tests_check": [("TESTS_CHECK", "RELEASE_TESTS_CHECK")],
    "wait.poll_s": [("POLL_PR", "RELEASE_POLL_PR"), ("POLL_MAIN", "RELEASE_POLL_MAIN"), ("POLL_QUEUE", "RELEASE_POLL_QUEUE")],
}


def assignment(var, env_name):
    m = re.search(rf'^{var}="\$\{{{env_name}:-([^}}]*)\}}"', RELEASE_SH, re.M)
    return m.group(0) if m else None


def shell_value(line, var, env):
    return subprocess.run(["bash", "-c", f'{line}; printf %s "${var}"'], capture_output=True, text=True, env={"PATH": os.environ.get("PATH", ""), **env}).stdout


for key, pairs in SETTINGS.items():
    for var, env_name in pairs:
        line = assignment(var, env_name)
        check(f"release.sh: {var} is set from {env_name} with a default ({key})", line is not None, f"no line {var}=\"${{{env_name}:-...}}\" in release.sh")
        if line is None: continue
        check(f"loader {key} = release.sh's default of {var}", shell_value(line, var, {}) == live[key], (shell_value(line, var, {}), live[key]))
        check(f"release.sh: {env_name} still overrides {var}", shell_value(line, var, {env_name: "sentinel"}) == "sentinel")
check("release.sh: START_MAX is the number the toml says (a number, not a setting)", re.search(r"^START_MAX=(\d+)", RELEASE_SH, re.M).group(1) == live["merge.start_max"])
check("release.sh: the unit of a release is stackshot-release-<pr> (unit_prefix)", f'--unit "{live["repo.unit_prefix"]}$pr"' in RELEASE_SH and f'"{live["repo.unit_prefix"]}$1.service"' in RELEASE_SH)
check("release.sh: the deploy command is ./deploy.sh and it has no pre-merge check (deploy.cmd, deploy.check_cmd)", "./deploy.sh" in RELEASE_SH and live["deploy.cmd"] == "./deploy.sh" and live["deploy.check_cmd"] == "" and "deploy.sh --check" not in RELEASE_SH)
check("release.sh: the snapshot mend is tests/tool_text.snapshot.json alone (snapshot_mend.path)", live["snapshot_mend.path"] in RELEASE_SH and live["snapshot_mend.path"] in pathlib.Path(STACK, "tools/snapshot_regen.py").read_text())

# --- what core/config.py returns now: a host file with stackshot's live values of [release] and [fleet], the example file's default for the state folder
HOST = """[release]
report_to = "projects/example"
deploy_ssh = "host:stackshot-host"
codex_review = false
suitemap_warm_cmd = "dio-run --git history --timeout 900 -- python3 tests/suitemap.py warm"
[fleet]
recycle_when_idle = "sala recycle --when-idle --from release"
notice_cmd = "sala notice add --from release"
"""
home = TMP / "home"; home.mkdir(exist_ok=True)
(TMP / "host.toml").write_text(HOST)
PROBE = ("import json, sys; sys.path.insert(0, sys.argv[1]); from stackshot.core import config as c; "
         "print(json.dumps({'report_to': c.release_report_to(), 'deploy_ssh': c.release_deploy_ssh(), 'codex': c.release_codex_review(), 'warm': c.release_suitemap_warm(), "
         "'recycle': c.recycle_when_idle(), 'notice': c.notice_cmd()}))")
env_cfg = {"PATH": os.environ.get("PATH", ""), "HOME": str(home), "STACKSHOT_CONFIG": str(TMP / "host.toml")}
r = subprocess.run([sys.executable, "-c", PROBE, STACK], capture_output=True, text=True, env=env_cfg)
cfg = json.loads(r.stdout) if r.returncode == 0 and r.stdout.strip() else {}
check("config.py reads the host file of the test (the probe runs)", bool(cfg), r.stderr[-400:])
check("loader report.to = config.release_report_to()", cfg.get("report_to") == live["report.to"], (cfg.get("report_to"), live["report.to"]))
check("loader deploy.ssh = config.release_deploy_ssh()", cfg.get("deploy_ssh") == live["deploy.ssh"], (cfg.get("deploy_ssh"), live["deploy.ssh"]))
check("loader review.codex = config.release_codex_review()", cfg.get("codex") is (live["review.codex"] == "true"), (cfg.get("codex"), live["review.codex"]))
check("loader warm.cmd = config.release_suitemap_warm(), as words", cfg.get("warm") == shlex.split(live["warm.cmd"]), (cfg.get("warm"), live["warm.cmd"]))
check("loader session.recycle_cmd = config.recycle_when_idle(), as words", cfg.get("recycle") == shlex.split(live["session.recycle_cmd"]), (cfg.get("recycle"), live["session.recycle_cmd"]))
check("loader session.notice_cmd = config.notice_cmd(), as words", cfg.get("notice") == shlex.split(live["session.notice_cmd"]), (cfg.get("notice"), live["session.notice_cmd"]))
# the state folder: with no host file, config.py gives the example file's [paths] state, and the releases live under it
r = subprocess.run([sys.executable, os.path.join(STACK, "stackshot/core/config.py"), "state", "releases"], capture_output=True, text=True,
                   env={"PATH": os.environ.get("PATH", ""), "HOME": str(home), "STACKSHOT_CONFIG": os.path.join(STACK, "stackshot.example.toml")})
check("loader repo.state_dir = config.py state releases (the example file's state folder, ~ expanded)", r.stdout.strip() == live["repo.state_dir"], (r.stdout.strip(), live["repo.state_dir"], r.stderr[-300:]))
check("loader: a session is picked for stackshot (session.enabled, snapshot_mend.enabled, host_mq, last_good_copy, running_notice) as release.sh does today",
      all(live[k] == "true" for k in ("session.enabled", "snapshot_mend.enabled", "merge.host_mq", "deploy.last_good_copy", "deploy.running_notice", "deploy.per_batch")) and live["review.codex"] == "false")

# --- the loader's rules
rc, out, err = load(folder("small", '[repo]\nname = "other"\n'))
small = parse(out)
check("loader: defaults come from [repo] name (unit_prefix, state_dir), the rest from the schema", rc == 0 and small["repo.unit_prefix"] == "other-release-" and small["repo.state_dir"] == str(TMP / ".local/state/other/releases")
      and small["wait.checks_s"] == "3000" and small["repo.tests_check"] == "suites" and small["session.enabled"] == "false" and small["review.codex"] == "true", (rc, err, out[:400]))
rc, out, err = load(folder("salamander", '[repo]\nname = "salamander"\ntests_check = ["changes", "suites", "web"]\n[wait]\nchecks_s = 2700\n[merge]\nmode = "direct"\n'))
check("loader: a list prints as words, a number as digits, a mode as it is", rc == 0 and parse(out)["repo.tests_check"] == "changes suites web" and parse(out)["wait.checks_s"] == "2700" and parse(out)["merge.mode"] == "direct" and parse(out)["wait.poll_s"] == "60", (rc, err, out[:300]))
for what, toml in (("a key outside the schema", '[repo]\nname = "x"\nnope = 1\n'), ("a section outside the schema", '[nope]\na = 1\n'), ("a number as a string", '[wait]\nchecks_s = "3000"\n'),
                   ("a negative number", '[wait]\nchecks_s = -1\n'), ("a boolean as a string", '[review]\ncodex = "false"\n'), ("an empty list", '[repo]\ntests_check = []\n'),
                   ("a word with a space in a list", '[repo]\ntests_check = ["a b"]\n'), ("a mode that does not exist", '[merge]\nmode = "sometimes"\n'), ("a string with a newline", '[warm]\ncmd = "a\\nb"\n'),
                   ("TOML that does not parse", '[repo\n')):
    rc, out, err = load(folder("bad-" + re.sub(r"\W+", "-", what), toml))
    check(f"loader: {what} is refused (exit 2, nothing on stdout, one line on stderr)", rc == 2 and out == "" and len(err.splitlines()) == 1 and err.startswith("release_config: "), (rc, out, err))
rc, out, err = load(TMP / "nowhere")
check("loader: a folder with no release.toml is refused", rc == 2 and out == "" and "cannot read" in err, (rc, out, err))
r = subprocess.run([sys.executable, "-I", LOADER, "a", "b"], capture_output=True, text=True)
check("loader: two folders are a usage error (exit 2)", r.returncode == 2 and r.stdout.startswith("tools/release_config.py"), (r.returncode, r.stdout[:80]))

# --- RELEASE_TRACE: one line a branch and an outside call; the same scenario gives the same lines; nothing is written without the variable
a = scenario("trace-a", merge="ok", gq="queued,queued,merged")
b = scenario("trace-b", merge="ok", gq="queued,queued,merged")
t = a["trace"]
check("trace: the scenario releases (the stand-ins saw the enqueue and the deploy)", a["rc"] == 0 and a["deployed"] and len(enqueues(a)) == 1, (a["rc"], a["out"][-300:]))
check("trace: the same scenario twice gives the same lines", t == b["trace"] and len(t) > 20, (len(t), len(b["trace"])))
check("trace: a line names the enqueue once, as the stand-in saw it", t.count("gh api graphql enqueuePullRequest") == len(enqueues(a)) == 1, t.count("gh api graphql enqueuePullRequest"))
check("trace: a line names the deploy once and the report as often as the stand-in sent it", t.count("call deploy local") == len(a["deploys"]) == 1 and t.count("client message") == len(a["msgs"]), (t.count("call deploy local"), len(a["deploys"]), t.count("client message"), len(a["msgs"])))
check("trace: git and gh calls are traced by their words (pr view, fetch), none holds a number or a commit id", all(re.fullmatch(r"(git|gh) [A-Za-z :/_.-]*", l) for l in t if l.startswith(("git ", "gh "))), [l for l in t if l.startswith(("git ", "gh ")) and not re.fullmatch(r"(git|gh) [A-Za-z :/_.-]*", l)][:5])
check("trace: a say line keeps its words with numbers, commit ids and paths made words", any(l.startswith("say enqueued: the merge queue accepted the head <sha>") for l in t) and not any(re.search(r"[0-9]", l) for l in t if l.startswith("say ") and "<sha>" not in l and "N" not in l), t[:8])
check("trace: every function entered is a line `fn <name>`", "fn run" in t and "fn wait_merged" in t and "fn deploy_gate" in t, t[:5])
c = scenario("trace-off", merge="ok", gq="queued,queued,merged", extra={"RELEASE_TRACE": ""})
check("trace: with RELEASE_TRACE empty nothing is written and the release does the same", c["trace"] == [] and c["rc"] == a["rc"] and [l.split()[0] for l in c["gh"].splitlines()] == [l.split()[0] for l in a["gh"].splitlines()] and c["deployed"] == a["deployed"] and len(c["msgs"]) == len(a["msgs"]), (c["trace"][:3], c["rc"], len(c["gh"]), len(a["gh"]), len(c["msgs"]), len(a["msgs"])))

finish()
