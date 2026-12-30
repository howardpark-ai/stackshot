"""The CI runner VMs (tools/ci_vm): configs, slot decisions, room, the file texts, the job hook and the guest's job script, the spool,
the controller and minting. No VM, libvirt, network or root: what would reach one is replaced."""
import base64, contextlib, io, ipaddress, json, os, shlex, shutil, stat, subprocess, sys, time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import _scratch

ROOT = Path(__file__).resolve().parents[1]
TOOL = ROOT / "tools" / "ci_vm"
sys.path.insert(0, str(TOOL))
sys.path.insert(1, str(TOOL / "guest"))
import ci_vm, logic, mint, probe          # noqa: E402

checks, failures = [], []


def check(name, ok, detail=""):
    checks.append(name)
    if not ok:
        failures.append(name)
        print(f"FAIL {name} {detail}")


def refused(call, *args):
    try:
        call(*args)
    except logic.Refused:
        return True
    return False


tmp = Path(_scratch.mkdtemp(prefix="civm-"))
example = (TOOL / "config.example.toml").read_text()
mint_example = (TOOL / "mint.example.toml").read_text()

# ---- the configs
cfg = logic.parse_config(example)
check("example config", (cfg.slots, cfg.size.cpus, cfg.lease, list(cfg.indexes)) == (2, 4, False, [2, 3]), cfg)
org, group, age, hosts = logic.parse_mint_config(mint_example)
check("example mint config", (org, group, age, hosts[0].name) == ("example-organization", 2, 30 * 3600, "first"))
for name, old, new in (
        ("unknown key", "slots = 2", "slots = 2\nsluts = 2"),
        ("token file", "[host]", 'token_file = "/etc/token"\n[host]'),
        ("missing memory reserve", "reserve_memory_mib = 8192", ""),
        ("no slot", "slots = 2", "slots = 0"),
        ("too many slots", "slots = 2", f"slots = {logic.MAX_SLOTS + 1}"),
        ("true is no number", "slots = 2", "slots = true"),
        ("public subnet", "[image]", '[network]\nsubnet = "8.8.0.0/16"\n[image]'),
        ("private resolver", "[image]", '[network]\ndns = ["192.0.2.53"]\n[image]'),
        ("http image", 'url = "https://cloud-images', 'url = "http://cloud-images'),
        ("bad TOML", "[host]", "[host")):
    check(f"config refuses: {name}", old in example and refused(logic.parse_config, example.replace(old, new, 1)))
check("mint config needs a group", refused(logic.parse_mint_config, mint_example.replace("runner_group_id = 2", "")))
check("mint config refuses a pair- label", refused(logic.parse_mint_config, mint_example.replace('"heavy"', '"pair-000000000000"')))

# ---- a slot's life
now = 1_000_000.0
boot = logic.record(now, "r", "base")
idle = logic.advance(boot, logic.RUNNER_UP, now + 10)
busy = logic.advance(idle, logic.JOB_STARTED, now + 20)
check("phases", (boot["phase"], idle["phase"], busy["phase"], busy["busy_at"]) == ("boot", "idle", "busy", now + 20))
check("busy stays as first seen", logic.advance(busy, logic.JOB_STARTED, now + 99) == busy)


def decided(record, up=True, at=now + 30, **how):
    return logic.decide(cfg, record, up, at, **how)


check("empty slot starts", decided(None, False)[0] == "start")
check("gone guest is cleaned", decided(busy, False)[0] == "clean")
for how in ({"rules": False}, {"proven": False}, {"paused_for": 0}):
    check(f"no start with {how}", decided(None, False, **how)[0] == "wait")
check("no rules destroys a busy guest", decided(busy, rules=False)[0] == "destroy")
check("unrecorded guest is destroyed", decided(None)[0] == "destroy")
check("no proof spares a busy job", decided(busy, proven=False)[0] == "wait" and decided(idle, proven=False)[0] == "destroy")
check("pause gives way", decided(idle, paused_for=0) == ("destroy", "giving way") and decided(busy, paused_for=0) == ("destroy", "giving way"))
check("boot limit", decided(boot, at=now + cfg.boot_minutes * 60 + 1)[0] == "destroy" and decided(boot)[0] == "wait")
check("idle limit", decided(idle, at=now + cfg.idle_minutes * 60 + 1)[0] == "destroy")
check("wall limit", decided(busy, at=now + 20 + cfg.size.wall_minutes * 60 + 1)[0] == "destroy")
check("failed", logic.failed(boot, now + 999) and logic.failed(idle, now + 10) and not logic.failed(idle, now + 301) and not logic.failed(busy, now)
      and not logic.failed(None, now))
check("backoff", [logic.backoff(n) for n in (0, 1, 2, 50)] == [0, 15, 30, 900])
leased = logic.parse_config(example.replace("reserve_cpus = 2", "reserve_cpus = 2\nlease = true"))
check("lease", not logic.paused(cfg, now, None, False) and logic.paused(cfg, now, None, True) and logic.paused(leased, now, None, False)
      and logic.paused(leased, now, "", False) and logic.paused(leased, now, str(int(now)), False) and not logic.paused(leased, now, str(int(now) + 60), False))

# ---- room
check("memory", logic.memory_of("MemTotal: 2048 kB\nMemFree: 1 kB\nMemAvailable: 1024 kB\n") == (2, 1) and refused(logic.memory_of, "MemTotal: 1 kB"))
check("free slots", logic.free_slots(cfg, 0, 0, [], 28, 62000, 60000) == 2)
check("free slots with one up", logic.free_slots(cfg, 1, 0, [cfg.size], 28, 62000, 60000) == 1)
check("free slots with one pending too", logic.free_slots(cfg, 1, 1, [cfg.size], 28, 62000, 60000) == 0)
check("free slots on a small host", logic.free_slots(cfg, 0, 0, [], 10, 24000, 24000) == 1)
check("room for both proof guests is kept", logic.free_slots(cfg, 0, 0, [], 8, 62000, 60000) == 0 and logic.free_slots(cfg, 0, 0, [], 9, 62000, 60000) == 1)

# ---- file texts
rules = logic.firewall(cfg, [ipaddress.ip_network("203.0.113.0/24")])
for piece in ('iifname "civm*" drop', 'oifname "civm*" drop', "ip daddr @blocked4 drop", "meta nfproto != ipv4 drop", "100.64.0.0/10", "169.254.0.0/16",
              "203.0.113.0/24", *(f'iifname "civm{n}" ip saddr != 10.232.{n}.2 drop' for n in range(4))):
    check(f"firewall holds {piece}", piece in rules)
xml = logic.domain_xml(2, cfg.size, Path("/x"))
check("domain shares nothing with the host", not any(w in xml for w in ("<filesystem", "<hostdev", "<graphics")))
data = json.loads(logic.job_user_data(cfg, "abc").split("\n", 1)[1])
check("job user data", data["write_files"] == [{"path": "/run/ci-vm-job/jitconfig", "content": "abc", "permissions": "0600"}]
      and data["runcmd"] == [["bash", "/opt/ci-vm/run_one_job.sh", str((360 + 200) * 60)]] and data["users"] == [])

# ---- readers
digest = logic.pair_digest(*((TOOL / "guest" / n).read_bytes() for n in logic.PAIR))
check("digest", len(digest) == 12 and digest == ci_vm.repo_digest())
check("labels", logic.runner_labels(["a"], digest, 0) == ["a", f"pair-{digest}", "checked-19700101T0000"])
good = {"free": 1, "digest": digest, "proof_at": now}
check("may mint", logic.may_mint(good, digest, now, 60) is None)
for bad in (None, {**good, "free": True}, {**good, "free": -1}, {**good, "digest": None}, {**good, "proof_at": None}, {**good, "proof_at": float("nan")},
            {**good, "digest": "0" * 12}, {**good, "proof_at": now - 61}, {**good, "proof_at": now + 301}):
    check(f"may not mint {bad}", logic.may_mint(bad, digest, now, 60))
url = "https://github.com/actions/runner/releases/download/v1.2.3/actions-runner-linux-x64-1.2.3.tar.gz"
release = {"tag_name": "v1.2.3", "assets": [{"name": "actions-runner-linux-x64-1.2.3.tar.gz", "digest": "sha256:" + "a" * 64, "browser_download_url": url}]}
check("pick runner", logic.pick_runner(release) == (url, "a" * 64))
check("pick runner refuses another address", refused(logic.pick_runner, json.loads(json.dumps(release).replace("github.com/actions", "example.com/actions"))))
check("sum of", logic.sum_of(f"{'b' * 64} *x.img\n", "x.img") == "b" * 64 and refused(logic.sum_of, f"{'b' * 64} *x.img\n", "y.img"))
check("waiting", logic.waiting([{"total_count": 1}, {"total_count": 2}]) == 3 and logic.waiting([{"total_count": 1}, {}]) is None)
said = "noise\r\nCI_VM_PROBE n1 seen 0\r\nCI_VM_PROBE other seen 5\r\nCI_VM_PROBE n1 end ok\r\n"
results, ended = logic.probe_results(said, "n1")
check("probe results", ended and logic.verdict(results, ended, {"seen": "0"}) == [])
check("verdict fails", logic.verdict(results, False, {"seen": "0"}) and logic.verdict(results, True, {"gone": "0"}) and logic.verdict({"seen": ["0", "0"]}, True, {"seen": "0"}))

# ---- the reviewed pair and the proof targets
image_files = {k: [base64.b64encode(v).decode()] for k, v in (("hook", (TOOL / "guest" / "job_started.sh").read_bytes()),
               ("shell", (TOOL / "guest" / "run_one_job.sh").read_bytes()), ("repositories", logic.repositories_file(cfg).encode()))}
listed = logic.repositories_file(cfg).encode()
check("pair passes", logic.pair_failures(image_files, digest, listed) == [])
check("pair: missing file", len(logic.pair_failures({**image_files, "hook": [""]}, digest, listed)) == 1)
check("pair: other scripts and other list", len(logic.pair_failures(image_files, "0" * 12, b"other/repo\n")) == 2)
check("proof targets pass", logic.proof_targets(cfg, ["192.0.2.2"]) == [])
check("proof target is the host", logic.proof_targets(cfg, ["192.168.1.10"]))
for name, old, new in (("public lan", "192.168.1.10", "8.8.8.8"), ("tailnet out of range", "100.64.0.10", "192.0.2.11"), ("guest lan", "192.168.1.10", "10.232.0.2")):
    check(f"proof targets refuse: {name}", logic.proof_targets(logic.parse_config(example.replace(old, new)), []))

# ---- the rules really loaded
real_ask = ci_vm.create.ask
try:
    for name, live, want, expected in (("equal", "a\nb\n", "a\nb\n", True), ("a lost rule", "a\n", "a\nb\n", False), ("empty", "", "", False)):
        ci_vm.create.ask = lambda argv, live=live, want=want: want if argv[0] == "unshare" else live
        check(f"rules loaded: {name}", ci_vm.rules_loaded(cfg) is expected)
finally:
    ci_vm.create.ask = real_ask

# ---- the job hook, as the runner starts it
hook = TOOL / "guest" / "job_started.sh"
repository_list = tmp / "repositories"
repository_list.write_text("Example-Account/Example\n")
own, fork = {"head": {"repo": {"full_name": "example-account/EXAMPLE"}}}, {"head": {"repo": {"full_name": "someone/example"}}}


def hooked(case, event, payload, repository="example-account/example", limit=("-k", "0.5", "4"), broken=False):
    folder = tmp / "hook" / case
    marks = folder / "marks"
    marks.mkdir(parents=True)
    if broken:
        (marks / "started").mkdir()
    (folder / "event.json").write_text(payload if isinstance(payload, str) else json.dumps(payload))
    env = {"PATH": os.environ["PATH"], "GITHUB_REPOSITORY": repository, "GITHUB_EVENT_NAME": event, "GITHUB_EVENT_PATH": str(folder / "event.json")}
    r = subprocess.run(["timeout", *limit, "bash", "-e", str(hook), str(repository_list), str(marks)], env=env, capture_output=True, timeout=90)
    return r.returncode, sorted(p.name for p in marks.iterdir())


with_jq = os.path.exists("/usr/bin/jq")
allowed = {"push": ("push", {}), "own pull request": ("pull_request", {"pull_request": own}),
           "issue comment": ("issue_comment", {"issue": {}})} if with_jq else {}
held = {"unlisted repository": dict(event="push", payload={}, repository="someone/else"),
        "failing own command": dict(event="push", payload={}, broken=True),
        "cancel by INT": dict(event="push", payload={}, repository="someone/else", limit=("-s", "INT", "-k", "0.5", "4")),
        "cancel by TERM": dict(event="push", payload={}, repository="someone/else", limit=("-s", "TERM", "-k", "0.5", "4"))}
if with_jq:
    held.update({"fork pull request": dict(event="pull_request", payload={"pull_request": fork}),
                 "fork pull_request_target": dict(event="pull_request_target", payload={"pull_request": fork}),
                 "pull request without a head": dict(event="pull_request", payload={}),
                 "fork payload under another event": dict(event="push", payload={"pull_request": fork}),
                 "fork workflow_run": dict(event="workflow_run", payload={"workflow_run": {"head_repository": {"full_name": "someone/example"}}}),
                 "comment on a pull request": dict(event="issue_comment", payload={"issue": {"pull_request": {}}}),
                 "event not an object": dict(event="push", payload=[]),
                 "event not JSON": dict(event="push", payload="{"),
                 "event empty": dict(event="push", payload=""),
                 "no event name": dict(event="", payload={})})
else:
    print("skipped: the cases that need /usr/bin/jq")
with ThreadPoolExecutor(8) as pool:
    passes = {case: pool.submit(hooked, case, *what, limit=("60",)) for case, what in allowed.items()}
    holds = {case: pool.submit(hooked, case, **what) for case, what in held.items()}
    for case, future in passes.items():
        check(f"hook lets through: {case}", future.result() == (0, ["started"]), future.result())
    for case, future in holds.items():
        code, marks = future.result()
        check(f"hook holds: {case}", code in (124, 137, -9) and "refused" in marks, (code, marks))

# ---- the guest's job script, whole, with stand-ins for what would change a machine
stubs, job, marks, log, serial = tmp / "stubs", tmp / "job", tmp / "marks", tmp / "log", tmp / "serial"
stubs.mkdir()
job.mkdir()
(job / "jitconfig").write_text("abc")
for name, body in (("install", 'mkdir -p "${@: -1}"'), ("poweroff", f"echo poweroff >> '{log}'"), ("systemctl", f"echo \"systemctl $*\" >> '{log}'"),
                   ("runuser", f"echo '2026-01-01 00:00:00Z: Listening for Jobs'\ntimeout -k 0.5 6 bash -e '{hook}' '{repository_list}' '{marks}'\necho released >> '{log}'")):
    (stubs / name).write_text(f"#!/usr/bin/bash\n{body}\n")
    (stubs / name).chmod(0o755)
try:
    subprocess.run(["bash", str(TOOL / "guest" / "run_one_job.sh"), "60", str(marks), str(job), str(serial)], env={"PATH": f"{stubs}:{os.environ['PATH']}"},
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=60)
    order = log.read_text().splitlines()
    for _ in range(100):          # the script does not wait for the reader of the runner's words
        if "CI_VM_LISTENING" in serial.read_text():
            break
        time.sleep(0.1)
    check("the runner listening is marked", "CI_VM_LISTENING" in serial.read_text())
    check("refused job is powered off while held", order[:3] == ["systemctl poweroff --force --force", "released", "poweroff"], order)
    check("job script marks", {"CI_VM_RUNNER_UP", "CI_VM_JOB_STARTED"} <= set(serial.read_text().split()) and not (job / "jitconfig").exists())
finally:
    if marks.is_dir() and "systemctl" not in (log.read_text() if log.exists() else ""):
        (marks / "refused").touch()          # let a watcher that is still waiting end by itself
        (marks / "started").touch()
        time.sleep(3)

# ---- the spool and the controller
state = tmp / "state"
text = example.replace('# state_dir = "/var/lib/ci-vm"', f'state_dir = "{state}"') + "\n[size.heavy]\ndisk_gib = 1\n"
cfg = logic.parse_config(text)
up, booted = set(), []


def fake_overlay(cfg, n, base):
    return ci_vm.make_slot_folder(cfg, n)


def fake_boot(cfg, n, size, user_data):
    booted.append((n, json.loads(user_data.split("\n", 1)[1])["write_files"][0]["content"]))
    up.add(logic.name(n))


def put(runner, made_for=digest):
    return ci_vm.spool_put(cfg, json.dumps({"runner_name": runner, "jitconfig": f"c{runner}", "digest": made_for}))


real = ci_vm.running, ci_vm.overlay, ci_vm.boot, ci_vm.host_room
old_umask = os.umask(0o077)
try:
    ci_vm.running, ci_vm.overlay, ci_vm.boot, ci_vm.host_room = lambda: set(up), fake_overlay, fake_boot, lambda *a: None
    images = ci_vm.state_folder(cfg, "images")
    base = images / "base-20000101T000000Z.qcow2"
    base.write_bytes(b"image")
    (images / "current").write_text(base.name)
    check("no config without a proof", refused(put, "early"))
    ci_vm.write_proof(cfg, base)
    check("proof is recorded", ci_vm.proven(cfg)["digest"] == digest)
    check("another pair is refused", refused(put, "x", "0" * 12))
    check("junk is refused", refused(ci_vm.spool_put, cfg, "{}") and refused(ci_vm.spool_put, cfg, "[" * 100_001))
    put("first")
    waiting = ci_vm.spooled(cfg, time.time())
    check("spool modes", stat.S_IMODE((state / "spool").stat().st_mode) == 0o700 and stat.S_IMODE(waiting[0].stat().st_mode) == 0o600
          and stat.S_IMODE(state.stat().st_mode) == 0o711)
    check("consumed once", ci_vm.take_spooled(cfg, time.time(), digest) == ("first", "cfirst") and ci_vm.take_spooled(cfg, time.time(), digest) is None)
    put("stale")
    check("a config of another image is dropped", ci_vm.take_spooled(cfg, time.time(), "0" * 12) is None and not ci_vm.spooled(cfg, time.time()))
    put("old")
    os.utime(ci_vm.spooled(cfg, time.time())[0], (time.time() - 3700,) * 2)
    check("an old config is deleted", ci_vm.spooled(cfg, time.time()) == [] and not list((state / "spool").iterdir()))
    put("one")
    put("two")
    check("one config a slot", refused(put, "three"))
    controller = ci_vm.Controller(cfg)
    proof = ci_vm.proven(cfg)
    with contextlib.redirect_stderr(io.StringIO()):
        for n in cfg.indexes:
            controller.step(n, set(up), True, proof, time.time())
        check("oldest config first", booted == [(2, "cone"), (3, "ctwo")], booted)
        check("records", [ci_vm.read_record(cfg, n)["runner"] for n in cfg.indexes] == ["one", "two"])
        up.clear()
        for n in cfg.indexes:
            controller.step(n, set(), True, proof, time.time())          # the guests are gone
            controller.retry_at.clear()
            controller.failures.clear()
            controller.step(n, set(), True, proof, time.time())          # nothing waiting
    check("an empty spool is no failure", not controller.failures and len(booted) == 2 and not ci_vm.slot_folder(cfg, 2).exists())

    # without the rules the build and proof guests go too, from the controller and from the command that waits for them
    real_rest = ci_vm.rules_loaded, ci_vm.destroy
    gone = []
    try:
        ci_vm.rules_loaded = lambda cfg: False
        ci_vm.destroy = lambda n: (gone.append(n), up.discard(logic.name(n)))
        up.update({logic.name(logic.BUILD), logic.name(logic.PROOF)})
        with contextlib.redirect_stderr(io.StringIO()):
            ci_vm.Controller(cfg).tick(time.time())
        check("no rules: controller destroys build and proof guests", gone[:2] == [logic.BUILD, logic.PROOF] and not up, gone)
        gone.clear()
        up.add(logic.name(logic.PROOF))
        check("no rules: the waiting command destroys its guest", refused(ci_vm.wait_off, cfg, logic.PROOF, 60) and gone == [logic.PROOF])
    finally:
        ci_vm.rules_loaded, ci_vm.destroy = real_rest

    os.utime(base, ns=(1, 1))
    check("a changed image voids the proof", ci_vm.proven(cfg) is None)
finally:
    ci_vm.running, ci_vm.overlay, ci_vm.boot, ci_vm.host_room = real
    os.umask(old_umask)

# ---- one slot, a full cycle
one = logic.parse_config(text.replace("slots = 2", "slots = 1").replace(str(state), str(tmp / "one")))
up.clear()
booted.clear()
names = ("running", "destroy", "overlay", "boot", "host_room", "host_has", "rules_loaded", "console", "held_memory")
real = {n: getattr(ci_vm, n) for n in names}
guest_said = [""]
try:
    for n, stand_in in zip(names, (lambda: set(up), lambda n: up.discard(logic.name(n)), fake_overlay, fake_boot, lambda *a: None,
                                   lambda: (12, 24000, 20000), lambda cfg: True, lambda cfg, n: guest_said[0], lambda n: "1500 MiB of host memory"), strict=True):
        setattr(ci_vm, n, stand_in)
    images = ci_vm.state_folder(one, "images")
    (images / base.name).write_bytes(b"image")
    (images / "current").write_text(base.name)
    ci_vm.write_proof(one, images / base.name)
    controller = ci_vm.Controller(one)
    with contextlib.redirect_stderr(io.StringIO()) as printed:
        for runner in ("a", "b"):
            ci_vm.spool_put(one, json.dumps({"runner_name": runner, "jitconfig": "c", "digest": digest}))
            start = time.time()
            controller.tick(start)
            guest_said[0] = f"{logic.RUNNER_UP} {logic.LISTENING}"
            controller.tick(start + 30)
            if runner == "a":
                guest_said[0] += f" {logic.JOB_STARTED}"
                controller.tick(start + 60)
                up.clear()                              # the job's guest powered off
                controller.tick(start + 90)
                guest_said[0] = ""
    said = printed.getvalue()
    check("one slot: ready, what is left, ready again", said.count("guest holds 1500 MiB") == 2 and "the next guest was ready" in said
          and "left after the job: no guest, no file of the slot" in said and len(booted) == 2, said)

    def no_room(cfg, base):
        raise ci_vm.NoRoom("full")

    real_probe = ci_vm.PROOFS["keys"]
    try:
        ci_vm.PROOFS["keys"] = no_room
        check("no room for a proof keeps the record", refused(ci_vm.prove, one, images / base.name, ["keys"]) and ci_vm.proven(one))
    finally:
        ci_vm.PROOFS["keys"] = real_probe
finally:
    for n, value in real.items():
        setattr(ci_vm, n, value)

# ---- the units: a stopped firewall takes the bridges down; an ended controller or build takes its guests with it
rendered = ci_vm.units(cfg, TOOL / "config.example.toml")
net, stubs_ip, ip_log = tmp / "net", tmp / "ip", tmp / "ip.log"
for name in ("civm0", "civm2", "eth0"):
    (net / name).mkdir(parents=True)
stubs_ip.write_text(f"#!/bin/sh\necho \"$*\" >> '{ip_log}'\n")
stubs_ip.chmod(0o755)


def bridges(verb):
    ip_log.write_text("")
    for line in rendered["ci-vm-firewall.service"].splitlines():
        if line.startswith(f"{verb}=/bin/sh -c "):
            script = shlex.split(line.split("=", 1)[1])[2].replace("$$", "$")
            subprocess.run(["/bin/sh", "-c", script.replace("/sys/class/net", str(net)).replace("/usr/sbin/ip", str(stubs_ip))], check=True, timeout=30)
    return sorted(ip_log.read_text().splitlines())


check("a stopped firewall takes every guest bridge down, and no other", bridges("ExecStop") == ["link set dev civm0 down", "link set dev civm2 down"])
check("a started one brings them up", bridges("ExecStart") == ["link set dev civm0 up", "link set dev civm2 up"])
check("stopping nftables stops the unit", "PartOf=nftables.service" in rendered["ci-vm-firewall.service"])
for unit, which in (("ci-vm.service", "jobs"), ("ci-vm-image.service", "build")):
    check(f"{unit} halts its guests when it ends", any(x.startswith("ExecStopPost=") and x.endswith(f" halt {which}") for x in rendered[unit].splitlines()))
real = ci_vm.running, ci_vm.destroy
try:
    up = {f"ci-vm-{n}" for n in (0, 1, 2, 5)} | {"another"}
    ci_vm.running, ci_vm.destroy = lambda: set(up), lambda n: up.discard(logic.name(n))
    ci_vm.halt(cfg, "jobs")
    check("halt jobs ends the job guests, an older slot count's too", up == {"ci-vm-0", "ci-vm-1", "another"}, up)
    ci_vm.halt(cfg, "build")
    check("halt build ends the build and proof guests", up == {"another"}, up)
finally:
    ci_vm.running, ci_vm.destroy = real

# ---- the list as it is now, and the measurements
base = ci_vm.current_base(cfg)
ci_vm.write_proof(cfg, base)
other = text.replace('["example-account/example"]', '["example-account/other"]')
check("a changed list voids the proof at once", ci_vm.proven(cfg) and ci_vm.proven(logic.parse_config(other)) is None)
config_file = tmp / "live.toml"
config_file.write_text(other)
controller = ci_vm.Controller(cfg)
check("the controller reads the list again", controller.reload(config_file) and ci_vm.proven(controller.cfg) is None)
with contextlib.redirect_stderr(io.StringIO()):
    config_file.write_text("[")
    check("a config it cannot read says so", controller.reload(config_file) is False)
real_digest = ci_vm.repo_digest
try:
    ci_vm.repo_digest = lambda: "0" * 12
    check("other job scripts in the checkout void the proof", ci_vm.proven(cfg) is None)
finally:
    ci_vm.repo_digest = real_digest
real_ask = ci_vm.create.ask
try:
    ci_vm.create.ask = lambda argv: "actual 8388608\nrss 2097152\n"
    controller.ended[2] = 80.0
    with contextlib.redirect_stderr(io.StringIO()) as printed:
        booting = logic.record(100.0, "r", "b")
        silent = controller.measure(2, booting, logic.RUNNER_UP, 130.0)
        ready = controller.measure(2, booting, logic.LISTENING, 140.0)
        controller.measure(2, ready, logic.LISTENING, 150.0)
    said = printed.getvalue()
    check("measured and printed once", silent == booting and said.count("measure:") == 2 and all(w in said for w in ("ready 40 s after the boot", "ready 60 s after the last", "2048 MiB")), said)
finally:
    ci_vm.create.ask = real_ask

# ---- the net proof's second guest
booted_probe, checks_up = {}, set()


def probe_boot(cfg, n, size, user_data):
    files = json.loads(user_data.split("\n", 1)[1])["write_files"]
    booted_probe[n] = json.loads(files[1]["content"])
    if n == logic.BUILD:
        checks_up.add(logic.name(n))


def probe_console(cfg, n, reaches=False):
    nonce = booted_probe[n]["nonce"]
    if n == logic.BUILD:
        return f"CI_VM_PROBE {nonce} listening yes\n"
    lines = [f"CI_VM_PROBE {nonce} {t[0]} {'open' if t[0] == 'internet' or reaches and t[0] == 'peer' else 'closed'}" for t in booted_probe[n]["connect"]]
    return "\n".join([*lines, f"CI_VM_PROBE {nonce} resolve open", f"CI_VM_PROBE {nonce} end ok"])


names = ("running", "destroy", "overlay", "boot", "host_room", "rules_loaded", "console", "own_addresses", "connects")
real = {n: getattr(ci_vm, n) for n in names}
try:
    for n, stand_in in zip(names, (lambda: set(checks_up), lambda n: checks_up.discard(logic.name(n)), fake_overlay, probe_boot, lambda *a: None,
                                   lambda cfg: True, probe_console, lambda: ["127.0.0.1", "192.0.2.2"], lambda *a: True), strict=True):
        setattr(ci_vm, n, stand_in)
    check("net proof passes when no guest reaches another", ci_vm.proof_net(cfg, base) == [])
    peer = next(t for t in booted_probe[logic.PROOF]["connect"] if t[0] == "peer")
    check("it tries the listening guest", peer[1:] == [logic.guest(cfg, logic.BUILD), ci_vm.PEER_PORT] and booted_probe[logic.BUILD]["mode"] == "listen")
    ci_vm.console = lambda cfg, n: probe_console(cfg, n, reaches=True)
    check("net proof fails when it does", any(f.startswith("peer:") for f in ci_vm.proof_net(cfg, base)))
finally:
    for n, value in real.items():
        setattr(ci_vm, n, value)

# ---- what the probe leaves, looks for and runs
reported = []


def heard(name, value):
    reported.append((name, str(value)))


def report(mode, params):
    reported.clear()
    mode(params, heard)
    return dict(reported)


tool = tmp / "tool"
tool.write_bytes(b"a tool")
probe.MARKS, probe.TOOL, probe.PROCESS = (str(tmp / "left" / "mark"),), str(tool), f"ci-vm-test-{os.getpid()}"
try:
    first = report(probe.leave, {})
    check("the first guest leaves a file, a process and a changed tool", first == {"failed": "0", "process": "running", "tool": "changed"}, first)
finally:
    for child in probe.STARTED:          # this test's own child, by its handle
        child.kill()
        child.wait()
shutil.rmtree(tmp / "left")
tool.write_bytes(b"a tool")
later = report(probe.look, {})
check("a fresh guest sees none of them", later == {"seen": "0", "process": "none", "tool": "unchanged"}, later)
if with_jq:
    stub = tmp / "asrunner"
    stub.mkdir()
    (stub / "runuser").write_text('#!/bin/sh\nshift 3\nexec "$@"\n')
    (stub / "runuser").chmod(0o755)
    path = os.environ["PATH"]
    try:
        os.environ["PATH"] = f"{stub}:{path}"
        said = report(probe.hook, {"repository": "example-account/example", "hook": str(hook), "list": str(repository_list), "limit": 5})
    finally:
        os.environ["PATH"] = path
    check("the fork proof's three cases", said == {"own": "passed", "fork": "held", "unlisted": "held"}, said)

# ---- minting
host = logic.MintHost("first", ("ssh", "first-host"), ("self-hosted", "heavy"))
calls = []


def fake_run(free=2, made_for=digest, put_fails=False):
    def run(argv, wait, stdin=None):
        calls.append((argv, stdin))
        if argv[-1] == "spool-state":
            return json.dumps({"free": free, "digest": made_for, "proof_at": time.time()})
        if argv[-1] == "spool-put" and put_fails:
            raise logic.Refused("full")
        return json.dumps({"encoded_jit_config": "SECRETCONFIG", "runner": {"id": 7}}) if "POST" in argv else ""
    return run


real_run = mint.run
try:
    mint.run = fake_run()
    with contextlib.redirect_stdout(io.StringIO()) as out:
        mint.serve("example-organization", 2, 3600, host, digest)
    posts = [(a, json.loads(s)) for a, s in calls if "POST" in a]
    check("one runner a free slot", len(posts) == 2 and len(out.getvalue().splitlines()) == 2)
    check("organization and group", posts[0][0][4] == "orgs/example-organization/actions/runners/generate-jitconfig" and posts[0][1]["runner_group_id"] == 2)
    check("labels", posts[0][1]["labels"][:3] == ["self-hosted", "heavy", f"pair-{digest}"] and posts[0][1]["labels"][3].startswith("checked-"))
    check("config only on stdin", not any("SECRETCONFIG" in " ".join(a) for a, _ in calls) and "SECRETCONFIG" not in out.getvalue()
          and sum("SECRETCONFIG" in (s or "") for _, s in calls) == 2)
    calls.clear()
    mint.run = fake_run(free=1, put_fails=True)
    check("failed handover deletes the runner", refused(mint.serve, "o", 2, 3600, host, digest)
          and calls[-1][0] == ["gh", "api", "--method", "DELETE", "orgs/o/actions/runners/7"])
    calls.clear()
    mint.run = fake_run(made_for="0" * 12)
    check("nothing from GitHub for another pair", refused(mint.serve, "o", 2, 3600, host, digest) and [a for a, _ in calls] == [["ssh", "first-host", "spool-state"]])
finally:
    mint.run = real_run

print(f"{len(checks) - len(failures)}/{len(checks)} checks passed")
sys.exit(1 if failures else 0)
