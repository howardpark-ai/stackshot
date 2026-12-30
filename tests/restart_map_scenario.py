"""Scenario test for units/restart-map.toml, the one list of which changed file restarts which unit: deploy.sh reads it (`--restarts-for`), and release.sh's
follow_local (the release box's own checkout, after a deploy on another box) asks deploy.sh. Both real scripts run; git and systemctl are stubs, nothing is
restarted.

  1  no drift   for every file of this tree, follow_local restarts the puller exactly when deploy.sh restarts it
  2  one list   a rule added to the map alone reaches both
  3  shape      the map names only units deploy.sh knows
  4  --repo     in another repository's release nothing of this map applies and its deploy.sh is not run
  5  boards     follow_local restarts the per-board puller units deploy.sh restarts after the main one; a failed one is a warning

    tests/run-suite restart_map        -> exit 0 / 1"""
import concurrent.futures, os, pathlib, shutil, subprocess, sys, tomllib

SCR = os.path.dirname(os.path.abspath(__file__)); STACK = pathlib.Path(SCR).parent
import _scratch

T = pathlib.Path(_scratch.mkdtemp(prefix="restartmaptest-"))
MAP = STACK / "units/restart-map.toml"
ran, fails = [], []


def check(name, cond, got=None):
    ran.append(name)
    if not cond:
        fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:900]}" if got is not None else ""), flush=True)


def flags(root, files):
    r = subprocess.run(["bash", str(root / "deploy.sh"), "--restarts-for"], input="".join(f + "\n" for f in files), capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, (files[:3], r.returncode, r.stderr)
    return r.stdout.split()


FOLLOW = subprocess.run(["sed", "-n", "/^follow_local() {/,/^}/p", str(STACK / "release.sh")], capture_output=True, text=True, check=True).stdout
assert FOLLOW.startswith("follow_local() {"), "release.sh has no follow_local"
STUBS = """set -u
trace() { :; }
git() { case "$1" in diff) cat "$T_LIST" ;; rev-parse) echo 0123456 ;; esac; }
systemctl() {
    case "$2" in
        list-units) case "${@: -1}" in 'stackshot-puller-*.service') for b in ${T_BOARDS:-}; do echo "stackshot-puller-$b.service loaded active running x"; done ;; esac ;;
        restart) echo "systemctl $*"; [ "$3" != "stackshot-puller-${T_FAIL:-}.service" ] ;;
    esac
}
FOLLOW_SKIPPED_RC=75; OTHER="${T_OTHER:-}"; HERE="$PWD"
"""


def follow(root, files, other="", boards="", fail=""):
    """what release.sh's follow_local prints when the move of the checkout changes `files`"""
    (T / "list").write_text("".join(f + "\n" for f in files))
    r = subprocess.run(["bash", "-c", STUBS + FOLLOW + "follow_local 0123456789abcdef\n"], cwd=root, env={**os.environ, "T_LIST": str(T / "list"), "T_OTHER": other, "T_BOARDS": boards, "T_FAIL": fail}, capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, (files[:3], r.returncode, r.stderr)
    return r.stdout


RESTARTED = "local: restarted stackshot-puller.service"
SKIP = {".git", ".claude", ".venv", "__pycache__", "node_modules", ".suitemap-ci", "tests", "docs"}
tree = sorted(os.path.relpath(os.path.join(dp, f), STACK) for dp, dns, fns in os.walk(STACK) for f in fns if not SKIP & set(pathlib.Path(os.path.relpath(dp, STACK)).parts))
with concurrent.futures.ThreadPoolExecutor(8) as pool:
    puller = [f for f, out in zip(tree, pool.map(lambda f: flags(STACK, [f]), tree), strict=True) if "puller" in out]
check("the walk finds the puller's files", {"stackshot/fleet/puller.py", "stackshot/core/config.py", "units/stackshot-puller.service.in"} <= set(puller), puller)
quiet = [f for f in puller if RESTARTED not in follow(STACK, [f])]
check("release.sh restarts the puller for every file deploy.sh restarts it for", not quiet, quiet)
others = [f for f in tree if f not in puller] + ["tests/x.py", "docs/a.md"]
out = follow(STACK, others)
check("release.sh restarts nothing for the files deploy.sh leaves the puller alone for", "systemctl" not in out, out)

got = flags(STACK, ["stackshot/core/proc.py"])
check("the shared child-process helper restarts every long-running unit that imports it", {"server", "minute", "hub", "puller"} <= set(got), got)

got = flags(STACK, ["stackshot/core/datewords.py"])
check("the date words restart every unit that imports them at start", {"server", "minute", "hub"} <= set(got), got)

boxed = [f for f in tree if f.startswith("containers/")]
got = flags(STACK, boxed)
check("a change under containers/ restarts nothing", "containers/dropins.py" in boxed and got == [], (boxed, got))

copy = T / "copy"; (copy / "units").mkdir(parents=True)
shutil.copy(STACK / "deploy.sh", copy / "deploy.sh")
NEW = "stackshot/fleet/a_new_puller_file.py"
(copy / "units/restart-map.toml").write_text(f'[[rule]]\nglobs = ["{NEW}"]\nunits = ["puller"]\n' + (MAP.read_text() if MAP.is_file() else ""))
check("a rule added to the map alone restarts the puller in a deploy", flags(copy, [NEW]) == ["puller"], flags(copy, [NEW]))
check("a rule added to the map alone restarts the puller in a release", RESTARTED in follow(copy, [NEW]), follow(copy, [NEW]))

rules = tomllib.loads(MAP.read_text())["rule"] if MAP.is_file() else []
KNOWN = {"server", "minute", "hub", "puller", "door", "signin", "splitter"}
bad = [r for r in rules if set(r) != {"globs", "units"} or not r["globs"] or not set(r["units"]) <= KNOWN]
check("every rule of the map has globs and names only units deploy.sh knows", bool(rules) and not bad, bad or "no map")

paged = flags(STACK, ["stackshot/web/ui/static/brief.js"])
check("a page's script or stylesheet restarts the units that read it at import", sorted(paged) == ["door", "minute", "server", "signin"], paged)

other = T / "other"; other.mkdir()
(other / "deploy.sh").write_text('#!/bin/sh\ntouch ran\n')
out = follow(other, ["stackshot/fleet/puller.py"], other="1")
check("another repository's release restarts nothing here and does not run its deploy.sh", "systemctl" not in out and not (other / "ran").exists(), out)

listed = subprocess.run(["sed", "-n", "/^board_puller_units() {/,/^}/p", str(STACK / "deploy.sh")], capture_output=True, text=True, check=True).stdout
units = subprocess.run(["bash", "-c", STUBS + listed + "board_puller_units\n"], env={**os.environ, "T_BOARDS": "a b"}, capture_output=True, text=True, timeout=60, check=True).stdout.split()
check("deploy.sh lists the board pullers the stub has", units == ["stackshot-puller-a.service", "stackshot-puller-b.service"], units)
out = follow(STACK, ["stackshot/fleet/puller.py"], boards="a b")
check("release.sh restarts every board puller deploy.sh restarts", all(f"local: restarted {u}" in out for u in units), out)
out = follow(STACK, ["stackshot/fleet/puller.py"], boards="a b", fail="a")
check("a board puller that cannot be restarted is a warning, and the next one is still restarted",
      "WARNING: stackshot-puller-a.service could not be restarted" in out and "local: restarted stackshot-puller-b.service" in out and "local: restarted stackshot-puller-a.service" not in out, out)
out = follow(STACK, ["docs/a.md"], boards="a b")
check("no board puller is restarted when the puller's files did not move", "stackshot-puller-" not in out, out)

print(f"{len(ran) - len(fails)}/{len(ran)} checks passed")
sys.exit(1 if fails else 0)
