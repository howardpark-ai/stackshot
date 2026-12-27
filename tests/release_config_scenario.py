"""Scenario test for release.toml, tools/release_config.py and release.sh's RELEASE_TRACE (stages 1 to 5 of the release switch plan; the decisions release.toml makes: [session] enabled, [snapshot_mend] enabled, whether [warm] cmd is empty and the server box switches of [deploy]).

The loader (`python3 -I tools/release_config.py [DIR]`) prints `section.key=value` lines; the shell never parses TOML. What this suite holds:
  - release.toml's values are what stackshot does today: the defaults release.sh gives its own settings (WAIT_CHECKS, QUEUE_WAIT, TESTS_CHECK ... and the RELEASE_* / DEPLOY_LOCK_WAIT variables that
    override them, found in release.sh's text, so a renamed variable or a changed default fails here), and what core/config.py returns for a host file that holds stackshot's live [release] and [fleet] values;
  - how many queued releases run at once, and their unit names, on a whole `release.sh queue` run against the systemd-run stand-in;
  - the loader's own rules: defaults filled in from [repo] name, a list printed as words, a key outside the schema, a wrong type, a missing file and a bad mode refused with exit 2 and nothing on stdout;
  - RELEASE_TRACE: the same scenario twice gives the same trace, a line names each outside call the stand-ins saw (the merge-queue enqueue, the deploy, the report), and with the variable unset no file is written;
  - [session] enabled: with it true (stackshot's file) the release picks, tells and recycles as before; with it false the same release makes no pick, sends no notice, flags no recycle, and every other line of its trace is the one the enabled run has;
  - [snapshot_mend] enabled: release.sh's own reading of it (its function, run in bash) equals the loader's value for stackshot's file, false, a missing key (true) and a file the loader refuses (the mend stays on). The conflict scenarios are in release_scenario.py;
  - [warm] cmd: release.sh's own reading of it, held to the loader's value the same way: on for stackshot's file, a missing key and a file the loader refuses, off for "". The release scenarios are in release_scenario.py;
  - [deploy] ssh, last_good_copy and running_notice: release.sh's own reading of them, held to the loader's values: all on for stackshot's file, missing keys and a file the loader refuses, each off only when the file says so.

    tests/run-suite release_config        → exit 0 / 1"""
import difflib, json, os, pathlib, re, shlex, shutil, subprocess, sys, tempfile
import _scratch
from _release_harness import GREEN_ARGS, STACK, check, enqueues, finish, scenario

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
check("loader: this checkout's release.toml loads (exit 0, no stderr), every key of the schema once", rc == 0 and err == "" and len(live) == len(out.splitlines()) == 37, (rc, err, out[:300]))

# --- what release.sh does today: each assignment of a setting, its variable and its default, read from release.sh's own text, run by bash with and without the variable
SETTINGS = {   # loader key -> (release.sh variable, the variables that override it); poll_s is one number in the toml and three settings in release.sh
    "wait.checks_s": [("WAIT_CHECKS", "RELEASE_WAIT_CHECKS")], "wait.queue_s": [("QUEUE_WAIT", "RELEASE_QUEUE_WAIT")], "wait.orphan_queued_s": [("ORPHAN_QUEUED", "RELEASE_ORPHAN_QUEUED")], "wait.runner_wait_s": [("RUNNER_WAIT", "RELEASE_RUNNER_WAIT")],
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
# the queue: how many releases run at once and what their units are called, seen on the systemd-run stand-in (two more PRs than the toml's number)
most = int(live["merge.start_max"])
prs = [str(41 + i) for i in range(most + 2)]
q = scenario("cfg-queue", args=tuple(prs), front=True, pr="queue", units="")
asked = (q["dir"] / "started-args").read_text().splitlines() if (q["dir"] / "started-args").exists() else []
check("release.sh queue starts merge.start_max releases at once, the others wait (release.sh's own number, not a setting)", q["rc"] == 0 and q["started"] == prs[:most] and q["queue"] == prs, (q["rc"], q["started"], q["queue"], q["out"][-300:]))
check("release.sh: the unit of a release is <repo.unit_prefix><pr>", len(asked) == most and all(f"--unit {live['repo.unit_prefix']}{n} " in line for n, line in zip(prs[:most], asked, strict=False)), asked[:2])
check("loader: stackshot's deploy command is ./deploy.sh and it has no pre-merge check (deploy.cmd, deploy.check_cmd)", live["deploy.cmd"] == "./deploy.sh" and live["deploy.check_cmd"] == "", (live["deploy.cmd"], live["deploy.check_cmd"]))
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
check("loader: rollback_cmd and env default to empty, main_step to the step release.sh reads for itself",
      small.get("deploy.rollback_cmd") == "" and small.get("deploy.env") == "" and small.get("repo.main_step") == "run every suite, measured" == live.get("repo.main_step") and f'MAIN_STEP="{live.get("repo.main_step")}"' in RELEASE_SH, (small, live.get("repo.main_step")))
check("loader: hold_until_resume is false by default and in this checkout's release.toml", small.get("deploy.hold_until_resume") == "false" == live.get("deploy.hold_until_resume"), (small.get("deploy.hold_until_resume"), live.get("deploy.hold_until_resume")))
rc, out, err = load(folder("newkeys", '[repo]\nmain_step = ""\n[deploy]\nrollback_cmd = "./deploy.sh --rollback"\nenv = ["A=1", "B_2=x=y"]\n'))
check('loader: main_step may be empty, env prints as words, an empty env list is allowed', rc == 0 and parse(out).get("repo.main_step") == "" and parse(out).get("deploy.env") == "A=1 B_2=x=y" and parse(out).get("deploy.rollback_cmd") == "./deploy.sh --rollback"
      and load(folder("noenv", '[deploy]\nenv = []\n'))[0] == 0, (rc, err, out[:400]))
rc, out, err = load(folder("nokey", '[repo]\nname = "other"\n[snapshot_mend]\npath = "tests/tool_text.snapshot.json"\n'))
check("loader: a file without [snapshot_mend] enabled keeps the mend on (true: today's behavior), and off when the file says false", rc == 0 and small["snapshot_mend.enabled"] == parse(out)["snapshot_mend.enabled"] == "true"
      and parse(load(folder("mend-off", '[snapshot_mend]\nenabled = false\n'))[1])["snapshot_mend.enabled"] == "false", (rc, err, out[:400]))
rc, out, err = load(folder("salamander",'[repo]\nname = "salamander"\ntests_check = ["changes", "suites", "web"]\n[wait]\nchecks_s = 2700\n[merge]\nmode = "direct"\n'))
check("loader: a list prints as words, a number as digits, a mode as it is", rc == 0 and parse(out)["repo.tests_check"] == "changes suites web" and parse(out)["wait.checks_s"] == "2700" and parse(out)["merge.mode"] == "direct" and parse(out)["wait.poll_s"] == "60", (rc, err, out[:300]))
for what, toml in (("a key outside the schema", '[repo]\nname = "x"\nnope = 1\n'), ("a section outside the schema", '[nope]\na = 1\n'), ("a number as a string", '[wait]\nchecks_s = "3000"\n'),
                   ("a negative number", '[wait]\nchecks_s = -1\n'), ("a boolean as a string", '[review]\ncodex = "false"\n'), ("an empty list", '[repo]\ntests_check = []\n'),
                   ("a word with a space in a list", '[repo]\ntests_check = ["a b"]\n'), ("a mode that does not exist", '[merge]\nmode = "sometimes"\n'), ("a string with a newline", '[warm]\ncmd = "a\\nb"\n'),
                   ("an env entry with no =", '[deploy]\nenv = ["A"]\n'), ("an env name a shell cannot set", '[deploy]\nenv = ["1A=x"]\n'), ("an env value with a space", '[deploy]\nenv = ["A=b c"]\n'),
                   ("an env name the engine sets itself", '[deploy]\nenv = ["DEPLOY_TO=abc"]\n'), ("env as a string", '[deploy]\nenv = "A=1"\n'),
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
check("trace: every function entered is a line `fn <name>`", "fn run" in t and "fn wait_merged" in t and "fn main_green" in t, t[:5])
c = scenario("trace-off", merge="ok", gq="queued,queued,merged", extra={"RELEASE_TRACE": ""})
check("trace: with RELEASE_TRACE empty nothing is written and the release does the same", c["trace"] == [] and c["rc"] == a["rc"] and [l.split()[0] for l in c["gh"].splitlines()] == [l.split()[0] for l in a["gh"].splitlines()] and c["deployed"] == a["deployed"] and len(c["msgs"]) == len(a["msgs"]), (c["trace"][:3], c["rc"], len(c["gh"]), len(a["gh"]), len(c["msgs"]), len(a["msgs"])))

# --- [session] enabled: release.sh reads it through the loader. On: the session pick, the notice and the recycle. Off: none of the three, and nothing else changes.
# Two pairs of runs, each on and off: a PR whose files need a notice (the pick reads them), and a forced --recycle (no file is read).
SESSION_LINES = ("fn pr_files", "fn pick_session", "fn session_need", "fn pick_label", "say session pick", "fn notice_send", "call notice", "say notice", "client recycle-due", "say recycle", "fn idle_recycle", "call recycle", "fn list_files")
PICK_READ = "gh api repos/example-owner/stackshot/pulls"   # the pick reads the PR's files from the pulls endpoint
def recycled(s): return "recycle-due | --pr" in s["msg"]
BASE_KW = dict(merge="ok", gq="queued,queued,merged")
for label, kw, proves in (("notice", dict(pickfiles="stackshot/model/next_rules.py", notice="notify"), ("fn pick_session", "call notice", "say session pick")),
                          ("forced recycle", dict(args=("--recycle",)), ("client recycle-due", "say recycle"))):
    tag = "pair" + str(len(label))   # a folder name that holds none of the words the checks look for in the log path
    on = scenario(f"session-on-{tag}", **BASE_KW, **kw)
    off = scenario(f"session-off-{tag}", session_off=True, **BASE_KW, **kw)
    check(f"session on ({label}): the step happens (the scenario has something to prove)", on["rc"] == 0 and on["deployed"] and (len(on["notice"]) == 1 if label == "notice" else recycled(on))
          and all(any(l.startswith(w) for l in on["trace"]) for w in proves), (on["rc"], on["notice"], on["log"][-400:], on["trace"][-30:]))
    check(f"session off ({label}): it releases the same way (exit status, deploy, enqueue, one report) and the log and the report do not mention the pick", off["rc"] == on["rc"] == 0 and off["deployed"] and len(enqueues(off)) == 1 and len(off["msgs"]) == len(on["msgs"]) == 1
          and "session pick" not in off["log"] and "sessions:" not in off["msg"] and "notice" not in off["msg"] and "recycle" not in off["msg"], (off["rc"], off["log"][-400:], off["msg"]))
    check(f"session off ({label}): no notice is sent, no recycle is flagged or asked for, and the report goes out green", off["notice"] == [] and not recycled(off) and off["sala"] == "" and off["msgs"][0].endswith(GREEN_ARGS), (off["notice"], off["sala"], off["msgs"]))
    check(f"session off ({label}): the trace has no line of the pick, the notice or the recycle", not [l for l in off["trace"] if l.startswith(SESSION_LINES)], [l for l in off["trace"] if l.startswith(SESSION_LINES)])
    ops = difflib.SequenceMatcher(None, on["trace"], off["trace"], autojunk=False).get_opcodes()
    gone = [l for t_, i1, i2, j1, j2 in ops if t_ != "equal" for l in on["trace"][i1:i2]]
    check(f"session off ({label}): every other line of the trace is the enabled run's (the only differences are lines removed, and each is a pick, notice or recycle line)",
          all(t_ in ("equal", "delete") for t_, *_ in ops) and gone and all(l.startswith((*SESSION_LINES, PICK_READ)) for l in gone), [(t_, on["trace"][i1:i2], off["trace"][j1:j2]) for t_, i1, i2, j1, j2 in ops if t_ != "equal"][:5])

# --- [snapshot_mend] enabled: what release.sh reads is what the loader prints. release.sh's own snapshot_mend_enabled() (its text, cut out of the file) runs in bash against a folder that holds the real
# loader and a release.toml; its answer is held to the loader's value for the same folder: stackshot's file, false, a missing key, and the files the loader refuses (the mend stays on, the log says why).
FN = re.search(r"^snapshot_mend_enabled\(\) \{.*?^\}$", RELEASE_SH, re.M | re.S)
check("release.sh: snapshot_mend_enabled() exists and reads the key `snapshot_mend.enabled` of the loader's output", FN is not None and "s/^snapshot_mend\\.enabled=//p" in FN.group(0), None if FN is None else FN.group(0)[:300])
def mend_reads(name, toml):
    d = folder(name, toml); (d / "tools").mkdir(); shutil.copy(LOADER, d / "tools" / "release_config.py")
    script = 'say() { echo "say: $*"; }\nENGINE="$1"\n' + FN.group(0) + '\nif snapshot_mend_enabled; then echo on; else echo off; fi\n'
    r = subprocess.run(["bash", "-c", script, "bash", str(d)], capture_output=True, text=True, env={"PATH": os.environ.get("PATH", ""), "HOME": str(TMP)})
    return r.stdout.splitlines(), parse(load(d)[1]).get("snapshot_mend.enabled"), r.stderr
STACK_TOML = pathlib.Path(STACK, "release.toml").read_text()
for name, toml, want in (("stackshot's release.toml", STACK_TOML, "true"), ("enabled = false", STACK_TOML.replace("[snapshot_mend]\nenabled = true", "[snapshot_mend]\nenabled = false"), "false"),
                         ("the key missing", STACK_TOML.replace("[snapshot_mend]\nenabled = true", "[snapshot_mend]"), "true")):
    got, loaded, err = mend_reads("mend-" + re.sub(r"\W+", "-", name), toml)
    check(f"release.sh reads what the loader prints for [snapshot_mend] enabled ({name}): {want}", loaded == want and got == [("on" if want == "true" else "off")] and err == "", (got, loaded, err))
for what, toml in (("a file the loader refuses", '[repo\n'), ("a value of the wrong type", '[snapshot_mend]\nenabled = "no"\n')):
    got, loaded, err = mend_reads("mend-bad-" + re.sub(r"\W+", "-", what), toml)
    check(f"release.sh with {what}: the mend stays on and the log says the file could not be read", loaded is None and len(got) == 2 and got[0].startswith("say: release.toml could not be read") and got[1] == "on", (got, loaded, err))

# --- [warm] cmd: release.sh's own warm_enabled(), run the same way: off only when the loader prints an empty command
FN = re.search(r"^warm_enabled\(\) \{.*?^\}$", RELEASE_SH, re.M | re.S)
check("release.sh: warm_enabled() exists and reads the key `warm.cmd` of the loader's output", FN is not None and "^warm\\.cmd=" in FN.group(0), None if FN is None else FN.group(0)[:300])
def warm_reads(name, toml):
    d = folder(name, toml); (d / "tools").mkdir(); shutil.copy(LOADER, d / "tools" / "release_config.py")
    script = 'set -uo pipefail\nsay() { echo "say: $*"; }\nENGINE="$1"\n' + (FN.group(0) if FN else "") + '\nif warm_enabled; then echo on; else echo off; fi\n'
    r = subprocess.run(["bash", "-c", script, "bash", str(d)], capture_output=True, text=True, env={"PATH": os.environ.get("PATH", ""), "HOME": str(TMP)})
    return r.stdout.splitlines(), parse(load(d)[1]).get("warm.cmd"), r.stderr
WARM_LINE = re.search(r"(?m)^\[warm\]\ncmd = .*$", STACK_TOML).group(0)
for name, toml, want in (("stackshot's release.toml", STACK_TOML, "on"), ('cmd = ""', STACK_TOML.replace(WARM_LINE, '[warm]\ncmd = ""'), "off"), ("a blank cmd", STACK_TOML.replace(WARM_LINE, '[warm]\ncmd = "  "'), "off"),
                         ("the key missing", STACK_TOML.replace(WARM_LINE, "[warm]"), "on"), ("no [warm] table", STACK_TOML.replace(WARM_LINE, ""), "on")):
    got, loaded, err = warm_reads("warm-" + re.sub(r"\W+", "-", name) + str(len(name)), toml)
    check(f"release.sh reads what the loader prints for [warm] cmd ({name}): {want}", loaded is not None and bool(loaded.strip()) == (want == "on") and got == [want] and err == "", (got, loaded, err))
for what, toml in (("a file the loader refuses", '[repo\n'), ("a value of the wrong type", '[warm]\ncmd = false\n')):
    got, loaded, err = warm_reads("warm-bad-" + re.sub(r"\W+", "-", what), toml)
    check(f"release.sh with {what}: the warm run stays on and the log says the file could not be read", loaded is None and len(got) == 2 and got[0].startswith("say: release.toml could not be read") and got[1] == "on", (got, loaded, err))

# --- [deploy] ssh, last_good_copy, running_notice: release.sh's own deploy_switches(), run the same way
FN = re.search(r"^deploy_switches\(\) \{.*?^\}$", RELEASE_SH, re.M | re.S)
check("release.sh: deploy_switches() exists", FN is not None)
def box_reads(name, toml):
    d = folder(name, toml); (d / "tools").mkdir(); shutil.copy(LOADER, d / "tools" / "release_config.py")
    script = 'set -uo pipefail\nENGINE="$1"\n' + (FN.group(0) if FN else "") + '\ndeploy_switches; echo "$SSH_ON $RECORD_ON $RUNNING_ON"\n'
    r = subprocess.run(["bash", "-c", script, "bash", str(d)], capture_output=True, text=True, env={"PATH": os.environ.get("PATH", ""), "HOME": str(TMP)})
    return r.stdout.strip(), parse(load(d)[1]), r.stderr
def with_line(key, line): return re.sub(rf"(?m)^(?:{key}) = .*\n", line, STACK_TOML)
BOX = (("stackshot's release.toml", STACK_TOML, "true true true"), ('ssh = ""', with_line("ssh", 'ssh = ""\n'), "false true true"), ("a blank ssh", with_line("ssh", 'ssh = "  "\n'), "false true true"),
       ("last_good_copy = false", with_line("last_good_copy", "last_good_copy = false\n"), "true false true"), ("running_notice = false", with_line("running_notice", "running_notice = false\n"), "true true false"),
       ("the three keys missing", with_line("ssh|last_good_copy|running_notice", ""), "true true true"), ("no [deploy] table", '[repo]\nname = "other"\n', "true true true"))
for i, (name, toml, want) in enumerate(BOX):
    got, loaded, err = box_reads(f"box-{i}", toml)
    said = " ".join(("true" if loaded.get("deploy.ssh", "").strip() else "false", loaded.get("deploy.last_good_copy", ""), loaded.get("deploy.running_notice", "")))
    check(f"release.sh reads what the loader prints for the server box switches ({name}): {want}", got == want == said and err == "", (got, said, err))
for i, toml in enumerate(('[repo\n', '[deploy]\nssh = false\n', '[deploy]\nlast_good_copy = "false"\n')):
    got, loaded, err = box_reads(f"box-bad-{i}", toml)
    check(f"release.sh with a file the loader refuses ({toml.strip()!r}): every server box step stays on and it says the file could not be read", loaded == {} and got == "true true true" and err.startswith("release.toml could not be read"), (got, loaded, err))

finish()
