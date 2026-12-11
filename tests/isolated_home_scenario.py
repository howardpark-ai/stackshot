"""Scenario test for the suites' isolated home — no server, no network.

Every suite imports tests/_scratch.py before the code under test. That import points HOME, XDG_CONFIG_HOME, XDG_STATE_HOME, XDG_DATA_HOME and
STACKSHOT_CONFIG at a folder of the suite's own scratch, so a suite never reads the machine's real config, tokens, boards or state (a machine with a
live install failed suites that pass in CI). Covers, asserting the variables rather than the symptoms (so it fails on a machine with a clean home too):
  * after `import _scratch`, in this process: HOME, the XDG config, state and data folders and STACKSHOT_CONFIG are under the scratch folder, none is
    the real home, the config file is a copy of stackshot.example.toml, and the stackshot config module reads no file from the real home
  * XDG_CACHE_HOME stays where it was (the uv environment is reused)
  * a child process sees the same values, and a child that imports _scratch again keeps the folder it was given (makes no second one)
  * the folder is removed when the process ends, and a suite that sets its own HOME afterwards keeps it

    tests/run-suite isolated_home   → exit 0 / 1"""
import os, pathlib, subprocess, sys
SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
sys.path.insert(0, STACK); sys.path.insert(0, SCR)
REAL_HOME = os.path.realpath(os.path.expanduser("~"))        # read before _scratch changes it
VARS = ("HOME", "XDG_CONFIG_HOME", "XDG_STATE_HOME", "XDG_DATA_HOME", "STACKSHOT_CONFIG")
os.environ["XDG_CACHE_HOME"] = "/nonexistent/cache-home"
for k in ("STACKSHOT_TEST_HOME",):
    os.environ.pop(k, None)                                  # a run inside another suite's isolation starts clean here
import _scratch
fails = []; ran = []
def check(name, ok, detail=""):
    ran.append(name)
    if not ok: fails.append(name); print(f"FAIL {name}\n     {str(detail)[:600]}")

import tempfile
tmpdir = os.path.realpath(tempfile.gettempdir())            # run-suite's TMPDIR, the scratch folder's parent
def under(path, root):
    path, root = os.path.realpath(path), os.path.realpath(root)
    return path == root or path.startswith(root + os.sep)

home = os.environ.get("HOME", "")
check("HOME is a folder under the scratch TMPDIR, not the real home", under(home, tmpdir) and os.path.realpath(home) != REAL_HOME and os.path.isdir(home), (home, tmpdir))
for var in ("XDG_CONFIG_HOME", "XDG_STATE_HOME", "XDG_DATA_HOME"):
    v = os.environ.get(var, "")
    check(f"{var} is a folder under the isolated HOME", bool(v) and under(v, home) and os.path.isdir(v), (var, v, home))
cfg = os.environ.get("STACKSHOT_CONFIG", "")
check("STACKSHOT_CONFIG is set to a file under the isolated HOME", bool(cfg) and under(cfg, home), cfg)
check("…and that file is a copy of stackshot.example.toml (what a checkout with no config of its own, and CI, reads)", bool(cfg) and os.path.isfile(cfg) and open(cfg, "rb").read() == open(os.path.join(STACK, "stackshot.example.toml"), "rb").read(), cfg)
check("the cache stays where it was (the uv environment is reused)", os.environ.get("XDG_CACHE_HOME") == "/nonexistent/cache-home", os.environ.get("XDG_CACHE_HOME"))
check("~ expands to the isolated HOME", os.path.expanduser("~") == home, os.path.expanduser("~"))

# the code under test reads nothing of the real home
try:
    from stackshot.core import config
    check("the config module reads the isolated STACKSHOT_CONFIG, not a file of the real home", str(config.PATH) == cfg and under(config.PATH, home), config.PATH)
except Exception as e:                                       # on a tree with no isolation the file named may be missing
    check("the config module reads the isolated STACKSHOT_CONFIG, not a file of the real home", False, repr(e))

# a child process sees the same
probe = "import os; print(*(os.environ.get(v, '') for v in %r), sep='\\n')" % (VARS,)
p = subprocess.run([sys.executable, "-c", probe], capture_output=True, text=True, timeout=60)
check("a child process sees the same HOME, XDG folders and STACKSHOT_CONFIG", under(home, tmpdir) and p.stdout.split("\n")[:len(VARS)] == [os.environ.get(v, "") for v in VARS], (p.stdout, p.stderr[-200:]))

# a child that imports _scratch again keeps the folder it was given
before = sorted(os.listdir(tmpdir))
child = f"import os, sys; sys.path.insert(0, {SCR!r}); import _scratch; print(os.environ['HOME'])"
p = subprocess.run([sys.executable, "-c", child], capture_output=True, text=True, timeout=60)
check("a child that imports _scratch again keeps the folder it was given", p.stdout.strip() == home and sorted(os.listdir(tmpdir)) == before, (p.stdout, p.stderr[-200:], before))

# a fresh process with no isolation inherited makes a folder, and removes it when it ends
sub = _scratch.mkdtemp(prefix="isohome-")
env = {k: v for k, v in os.environ.items() if k not in ("STACKSHOT_TEST_HOME", "KEEP_SCRATCH")}
env.update(HOME=REAL_HOME, TMPDIR=sub)
fresh = f"import os, sys; sys.path.insert(0, {SCR!r}); import _scratch; print(os.environ['HOME']); print(os.environ['STACKSHOT_CONFIG'])"
p = subprocess.run([sys.executable, "-c", fresh], capture_output=True, text=True, timeout=60, env=env)
out = p.stdout.split("\n")
check("a process that starts on the real home gets a folder of its own under its TMPDIR", len(out) >= 2 and under(out[0], sub) and under(out[1], out[0]) and out[0] != REAL_HOME, (p.stdout, p.stderr[-200:]))
check("…and removes it when it ends", os.listdir(sub) == [], os.listdir(sub))

# a suite that sets its own HOME afterwards keeps it
own = f"import os, sys; sys.path.insert(0, {SCR!r}); import _scratch; os.environ['HOME'] = '/own/home'; os.environ['STACKSHOT_CONFIG'] = '/own/c.toml'; print(os.path.expanduser('~'), os.environ['STACKSHOT_CONFIG'])"
p = subprocess.run([sys.executable, "-c", own], capture_output=True, text=True, timeout=60, env=env)
check("a suite that sets its own HOME and config afterwards keeps them", p.stdout.strip() == "/own/home /own/c.toml", (p.stdout, p.stderr[-200:]))

if fails:
    print(f"\n{len(fails)} of {len(ran)} checks FAILED", flush=True); os._exit(1)
print(f"ok: {len(ran)} checks", flush=True); os._exit(0)
