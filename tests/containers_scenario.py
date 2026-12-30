#!/usr/bin/env python3
"""Scenario test for containers/ (docs/containers.md): stdlib and pyyaml, a fake `docker` on PATH, no daemon and no network.

Covers: each container runs the command its unit template runs; a unit template the drop-ins do not know is named in the doc's
"stays on the host" list; `dropins.py write` covers the installed units (a second board's included), and `remove` leaves the unit
folder as it was; run.sh refuses a daemon that is not rootless, builds the image only when it is missing and runs the named service.

    tests/run-suite containers   -> exit 0 / 1"""
import glob, os, re, subprocess, sys

import yaml

import _scratch

SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
sys.path.insert(0, os.path.join(STACK, "containers"))
import dropins  # noqa: E402

fails = []; ran = []
def check(name, cond, got=None):
    ran.append(name)
    if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:700]}" if got is not None else ""))

def read(*parts):
    with open(os.path.join(STACK, *parts), encoding="utf-8") as f: return f.read()

def unit_commands(unit, key):
    """The stackshot commands of a unit template's `key=` lines, as the container spells them."""
    out = []
    for line in re.findall(rf"(?m)^{key}=(.+)$", read("units", unit + ".in")):
        m = re.search(r"--locked(?: --extra \S+)? (stackshot|python -m) (.+)$", line)
        if m: out.append((["python", "-m", "stackshot.cli"] if m[1] == "stackshot" else ["python", "-m"]) + m[2].split())
    return out

compose = yaml.safe_load(read("containers", "compose.yaml"))["services"]
for unit, (service, reload) in dropins.SERVICES.items():
    if service == "splitter": continue
    check(f"{unit}: the container runs the unit's command", [compose[service]["command"]] == unit_commands(unit, "ExecStart"), (compose[service]["command"], unit_commands(unit, "ExecStart")))
    check(f"{unit}: reload as the unit does", reload == ("ExecReload=" in read("units", unit + ".in")))
for unit, command in dropins.JOBS.items():
    check(f"{unit}: the job runs the unit's command", unit_commands(unit, "ExecStart") == [command], (command, unit_commands(unit, "ExecStart")))
    after = [dropins.AFTER[unit]] if unit in dropins.AFTER else []
    check(f"{unit}: and its second command", unit_commands(unit, "ExecStartPost") == after, (after, unit_commands(unit, "ExecStartPost")))

app = compose["server"]
check("compose: the home folder and the checkout come from the unit that runs it, never from the file",
      app["volumes"][:2] == ["${HOME}:${HOME}", "${STACKSHOT_CHECKOUT}:${STACKSHOT_CHECKOUT}:ro"]
      and app["environment"]["HOME"] == "${HOME}" and app["environment"]["PYTHONPATH"] == "${STACKSHOT_CHECKOUT}", (app["volumes"], app["environment"]))
check("compose: a container asks the account's own user manager which units run",
      "${XDG_RUNTIME_DIR}/systemd:${XDG_RUNTIME_DIR}/systemd" in app["volumes"] and app["environment"]["XDG_RUNTIME_DIR"].startswith("${XDG_RUNTIME_DIR:?")
      and app.get("pid") == "host" and re.search(r"apt-get install [^&]*\bsystemd\b", read("containers", "Containerfile")), (app.get("pid"), app["volumes"], app["environment"]))

on_host = read("docs", "containers.md").split("## Stays on the host")[1].split("##")[0]
for path in sorted(glob.glob(os.path.join(STACK, "units", "*.service.in"))):
    unit = os.path.basename(path)[:-3]
    if unit not in dropins.SERVICES and unit not in dropins.JOBS:
        word = unit.removeprefix("stackshot-").removesuffix(".service")
        check(f"{unit}: moved, or the doc says it stays on the host", re.search(rf"\b{word}\b", on_host), word)

tmp = _scratch.mkdtemp("containers-")
units = os.path.join(tmp, "units"); os.makedirs(os.path.join(units, "stackshot.service.d"))
for name in ("stackshot.service", "stackshot-splitter.service", "stackshot-audit.service", "stackshot-board-demo.service", "stackshot-health.service"):
    open(os.path.join(units, name), "w").close()
open(os.path.join(units, "stackshot.service.d", "own.conf"), "w").close()

def tree(): return sorted(os.path.relpath(os.path.join(d, n), units) for d, ds, fs in os.walk(units) for n in ds + fs)
def cli(verb): return subprocess.run([sys.executable, os.path.join(STACK, "containers", "dropins.py"), verb, "--units", units], capture_output=True, text=True)

before = tree()
r = cli("write")
wrote = sorted(os.path.basename(os.path.dirname(p)) for p in glob.glob(os.path.join(units, "*.d", dropins.FILE)))
check("write: the installed units that move, a second board's included, and no host job", r.returncode == 0 and wrote == sorted(
    f"{n}.d" for n in ("stackshot.service", "stackshot-splitter.service", "stackshot-audit.service", "stackshot-board-demo.service")), (r.returncode, r.stderr, wrote))
def text(unit):
    with open(os.path.join(units, unit + ".d", dropins.FILE), encoding="utf-8") as f: return f.read()
board = text("stackshot-board-demo.service")
check("a second board's unit runs the server under its own container name", "run.sh stackshot-board-demo server\n" in board and "kill --signal HUP stackshot-board-demo" in board, board)
check("a stopped service is not a failed unit", "\nSuccessExitStatus=130 143\n" in board, board)
check("a daemon restart does not leave a service stopped, and a boot waits for the daemon",
      all("\nRestart=always\n" in text(u) for u in ("stackshot.service", "stackshot-board-demo.service", "stackshot-splitter.service"))
      and "Restart=" not in text("stackshot-audit.service")
      and all("\n[Unit]\nAfter=docker.service\nWants=docker.service\n[Service]\n" in text(u) for u in ("stackshot.service", "stackshot-audit.service")), board)
check("the splitter waits for no ready notice", "\nType=exec\n" in text("stackshot-splitter.service"))
check("a job keeps its second command", "ExecStartPost=-/usr/bin/timeout 1800 /bin/sh " in text("stackshot-audit.service"))
r = cli("remove")
check("remove: the unit folder is as before", r.returncode == 0 and tree() == before, (r.stderr, tree()))

bin_ = os.path.join(tmp, "bin"); os.makedirs(bin_); log = os.path.join(tmp, "docker.log")
with open(os.path.join(bin_, "docker"), "w") as f:
    f.write('#!/bin/sh\necho "$*" >> "$FAKE_LOG"\ncase "$1 $2" in\n  "info --format") echo "$FAKE_VERSION [$FAKE_SECURITY]" ;;\n  "image inspect") [ -f "$FAKE_LOG.built" ] ;;\n  build\\ *) : > "$FAKE_LOG.built" ;;\nesac\n')
os.chmod(os.path.join(bin_, "docker"), 0o755)

def run(security, *args, version="29.10.2"):
    env = {"PATH": bin_ + os.pathsep + os.environ["PATH"], "HOME": tmp, "XDG_RUNTIME_DIR": tmp, "FAKE_LOG": log, "FAKE_SECURITY": security, "FAKE_VERSION": version}
    if os.path.exists(log): os.remove(log)
    r = subprocess.run(["sh", os.path.join(STACK, "containers", "run.sh"), *args], env=env, capture_output=True, text=True)
    with open(log) as f: return r, f.read().splitlines()

r, calls = run("name=seccomp", "stackshot", "server")
check("run.sh: a daemon that is not rootless is refused", r.returncode == 2 and "rootless" in r.stderr and len(calls) == 1, (r.returncode, calls))
r, calls = run("name=rootless", "stackshot", "server", version="29.1.3")
check("run.sh: a rootless daemon older than 29.5 is refused", r.returncode == 2 and "29.5" in r.stderr and len(calls) == 1, (r.returncode, r.stderr, calls))
r, calls = run("name=rootless", "stackshot", "server", version="29.5.0")
check("run.sh: 29.5 itself starts", r.returncode == 0 and calls[-1].endswith("--name stackshot server"), (r.stderr, calls))
os.remove(log + ".built")
r, calls = run("name=rootless", "stackshot", "server")
check("run.sh: a missing image is built, then the service runs", r.returncode == 0 and [c for c in calls if c.startswith("build ")] and calls[-1].endswith("run --rm --no-deps -T --name stackshot server"), (r.stderr, calls))
r, calls = run("name=rootless", "stackshot-audit", "job", "python", "-m", "stackshot.cli", "audit")
check("run.sh: a built image is not built again; a job's command is passed on", not [c for c in calls if c.startswith("build ")] and calls[-1].endswith("--name stackshot-audit job python -m stackshot.cli audit"), calls)

print(f"containers: {len(ran) - len(fails)}/{len(ran)} checks passed")
sys.exit(1 if fails else 0)
