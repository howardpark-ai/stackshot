"""Scenario test for tests/_registry_stub.py, the uncached replacement for `anchors.registry`, and its hook (tests/_registry_stub_hook/sitecustomize.py) -- fixture data, no live store, no network.

Covers: on a bare fixture (no other board) the stub gives the same pages as the real `registry()`, as a LiveRegistry, with and without a project record; a missing file gives {}; `uninstall()` puts the real function
back and both calls are safe twice; an `install()` made before stackshot is imported waits for the import; the hook installs it in a
process that has STACKSHOT_REGISTRY_STUB=1 and not otherwise, runs the sitecustomize it shadows, and leaves coverage's own start (COVERAGE_PROCESS_START, a .pth file) working.
The run-suite wiring: a suite runs on the stub unless tests/registry_stub_optout.txt lists it, it is a *_check or STACKSHOT_REGISTRY_STUB=0 is set, and run-suite says which on stderr (a fake `uv` shows the
environment it hands the suite). Every opt-out name is a suite; a suite that is not opted out never names the registry chain's own functions (it would run them on the stub and learn nothing).

    tests/run-suite registry_stub        → exit 0 / 1"""
import json, logging, os, pathlib, re, subprocess, sys
SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _scratch, _instance, _stored_roles
tmp = _scratch.mkdtemp(prefix="regstub-"); T = pathlib.Path(tmp)
toml = _instance.apply(_instance.base_toml())
toml = toml.replace('session_links = "~/.local/state/salamander/fleet"', 'session_links = ""', 1); assert 'session_links = ""' in toml   # never the host's fleet store
for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"),
                 ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"), ("project_touch", f"{tmp}/touch"), ("timezone", "Asia/Dubai")):
    toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
(T / "stackshot.toml").write_text(toml, encoding="utf-8")
os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off", STACKSHOT_FLEET_DIR=f"{tmp}/fleet"); os.environ.pop("STACKSHOT_URL", None)
for d in ("store/a", "fleet/a", "state", "brain/projects", "secrets"): (T / d).mkdir(parents=True)
PAGES = {"projects/alpha": {"title": "Alpha", "name": "Alpha", "org": "home", "tags": [], "type": "project", "session": "home-stew", "status": "active", "board": [], "board_open": 0,
                            "agents": {"home-front": "the front", "team-back": "the back"}, "back_agents": {"team-back": "the back"}},
         "projects/beta": {"title": "Beta", "name": "Beta", "org": "home", "tags": [], "type": "project", "session": "home-beta", "status": "active", "board": [], "board_open": 0}}
(T / "store/projects.json").write_text(json.dumps({"pages": PAGES}))
fails = []; ran = []
def check(name, cond, got=None):
    ran.append(name)
    if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:1200]}" if got is not None else ""))
sys.path.insert(0, STACK); logging.disable(logging.INFO)
import _registry_stub as RS
from stackshot.anchors import anchors as A

real = A.registry
want = real()
check("the real registry holds the fixture's pages", dict(want) == PAGES, want)
check("nothing is installed to begin with", not RS.installed() and A.registry is real)
RS.install()
got = A.registry()
check("installed: anchors.registry is the stub", RS.installed() and A.registry is not real)
check("on a bare fixture the stub gives the pages the real registry gives", dict(got) == dict(want), got)
check("the type stays LiveRegistry", type(got) is A.LiveRegistry and type(want) is A.LiveRegistry, type(got))
check("a call is not logged without STACKSHOT_REGISTRY_STUB_LOG", "STACKSHOT_REGISTRY_STUB_LOG" not in os.environ)
os.environ["STACKSHOT_REGISTRY_STUB_LOG"] = str(T / "calls"); A.registry(); A.registry()
os.environ.pop("STACKSHOT_REGISTRY_STUB_LOG")
check("with it, each call adds one byte to the file", (T / "calls").read_bytes() == b"..", (T / "calls").read_bytes() if (T / "calls").exists() else None)
got["projects/gamma"] = {}
check("each call is its own dict", "projects/gamma" not in A.registry())
RS.uninstall()
_stored_roles.write(T / "store", {"projects/beta": {}}, rows={"projects/beta": {"status": "active", "agents": {"beta-front": "the front"}}})
want_rec = real()
RS.install()
check("with a project record the stub lays its agents on the page, as the real registry does",
      (want_rec["projects/beta"].get("agents") == {"beta-front": "the front"}) and dict(A.registry()) == dict(want_rec), (A.registry(), want_rec))
(T / "store/project-record.json").unlink()
RS.uninstall()
RS.install()
check("a second install changes nothing", RS.installed() and A.registry() == want)
RS.uninstall()
check("uninstall puts the real function back", A.registry is real and not RS.installed())
RS.uninstall()
check("a second uninstall changes nothing", A.registry is real)
# a file that cannot be read
(T / "store/projects.json").write_text("{not json")
RS.install()
check("an unreadable file gives {}", A.registry() == {} and RS.installed())
RS.uninstall()
(T / "store/projects.json").write_text(json.dumps({"pages": PAGES}))

# processes of their own
HOOK = os.path.join(SCR, "_registry_stub_hook")
other = T / "other"; other.mkdir()
(other / "sitecustomize.py").write_text("import os\nos.environ['SITECUSTOMIZE_RAN'] = 'yes'\n")
PROBE = ("import os, sys\n"
         "ran = os.environ.get('SITECUSTOMIZE_RAN')\n"
         "pre = 'stackshot.anchors.anchors' in sys.modules\n"
         "from stackshot.anchors import anchors as A\n"
         "import json\n"
         "print(json.dumps({'ran': ran, 'pre': pre, 'stub': A.registry.__name__, 'cov': 'coverage' in sys.modules, 'n': len(A.registry())}))\n")
def probe(hook, stub, cov=False):
    env = {**os.environ, "PYTHONPATH": os.pathsep.join(([HOOK] if hook else []) + [STACK, str(other)]), "PYTHONDONTWRITEBYTECODE": "1"}
    env.pop("COVERAGE_PROCESS_START", None); env.pop("STACKSHOT_REGISTRY_STUB", None)
    if stub: env["STACKSHOT_REGISTRY_STUB"] = "1"
    if cov:
        (T / "coveragerc").write_text("[run]\nparallel = true\n")
        env.update(COVERAGE_PROCESS_START=str(T / "coveragerc"), COVERAGE_FILE=str(T / ".coverage"))
    r = subprocess.run([sys.executable, "-c", PROBE], capture_output=True, text=True, timeout=120, cwd=str(T), env=env)
    try:
        return json.loads(r.stdout.strip().splitlines()[-1])
    except Exception:
        return {"error": r.stdout + r.stderr}
a = probe(True, True)
check("the hook installs the stub before stackshot is imported", a.get("stub") == "_stub_registry" and a.get("pre") is False and a.get("n") == 2, a)
check("the hook runs the sitecustomize it shadows", a.get("ran") == "yes", a)
b = probe(True, False)
check("the hook does nothing without STACKSHOT_REGISTRY_STUB", b.get("stub") == "registry" and b.get("ran") == "yes", b)
c = probe(False, True)
check("without the hook folder on the path nothing installs", c.get("stub") == "registry", c)
d = probe(True, True, cov=True)
check("coverage still starts beside the hook", d.get("cov") is True and d.get("stub") == "_stub_registry", d)


# the run-suite wiring
OPT = {}
for line in (pathlib.Path(SCR) / "registry_stub_optout.txt").read_text(encoding="utf-8").splitlines():
    if line.strip() and not line.startswith("#"):
        parts = line.split(None, 1); OPT[parts[0]] = parts[1] if len(parts) > 1 else ""
check("every opt-out line has a reason", all(OPT.values()), [k for k, v in OPT.items() if not v])
check("every opt-out name is a suite", all(os.path.isfile(os.path.join(SCR, n + "_scenario.py")) for n in OPT), [n for n in OPT if not os.path.isfile(os.path.join(SCR, n + "_scenario.py"))])
CHAIN = re.compile(r"project_registry\.apply|_lay_other_boards|_registry_built|_registry_token|\b_overlay\b")
named = sorted(f[:-12] for f in os.listdir(SCR) if f.endswith("_scenario.py") and f != "registry_stub_scenario.py" and f[:-12] not in OPT
               and CHAIN.search(open(os.path.join(SCR, f), encoding="utf-8").read()))
check("no stubbed suite names the registry chain's own functions", not named, named)
fake = T / "fakebin"; fake.mkdir()
(fake / "uv").write_text('#!/bin/sh\necho "ENV stub=${STACKSHOT_REGISTRY_STUB:-unset} path=${PYTHONPATH:-unset}"\n')
(fake / "uv").chmod(0o755)
def wire(name, **extra):
    env = {k: v for k, v in os.environ.items() if k not in ("STACKSHOT_REGISTRY_STUB", "PYTHONPATH", "STACKSHOT_TEST_LAUNCHER")}
    env.update(PATH=f"{fake}:{os.environ['PATH']}", STACKSHOT_TEST_LAUNCHER="", TMPDIR=str(T), PYTHONPATH="/keep", **extra)
    r = subprocess.run(["sh", os.path.join(SCR, "run-suite"), name], capture_output=True, text=True, timeout=120, env=env)
    return r.returncode, r.stdout, r.stderr
stubbed = next(n for n in sorted(f[:-12] for f in os.listdir(SCR) if f.endswith("_scenario.py")) if n not in OPT and n != "registry_stub")
rc, out, err = wire(stubbed)
check("a suite not opted out runs on the stub, and says so", rc == 0 and "stub=1" in out and HOOK + os.pathsep + "/keep" in out and f"run-suite: {stubbed}: registry stub" in err, (rc, out, err))
rc, out, err = wire("one_front")
check("an opt-out suite keeps the real registry, and says why", rc == 0 and "stub=0" in out and HOOK not in out and "registry real (opt-out: " in err and "path=/keep" in out, (rc, out, err))
rc, out, err = wire("agent_views")
check("agent_views keeps the real registry", "stub=0" in out and "registry real" in err, (rc, out, err))
rc, out, err = wire("all_boards_check")
check("a *_check suite keeps the real registry", "stub=0" in out and "registry real (a check" in err, (rc, out, err))
rc, out, err = wire(stubbed, STACKSHOT_REGISTRY_STUB="0")
check("STACKSHOT_REGISTRY_STUB=0 gives every suite the real registry", "stub=0" in out and HOOK not in out and "registry real (STACKSHOT_REGISTRY_STUB=0)" in err, (rc, out, err))

print(f"{len(ran) - len(fails)}/{len(ran)} checks passed")
sys.stdout.flush()
os._exit(1 if fails else 0)
