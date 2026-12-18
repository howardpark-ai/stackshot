"""Scenario test for tools/translate_retranslate_plain.py, the tool that drops the cached Korean strings in the plain register so that the translator makes them again: fixture caches in a temporary state folder, no live board, no model, no network.

Covers: a dry run (the default) lists the plain strings and writes nothing (the files' bytes are the same); --apply drops only those strings and their tries and parked marks, keeps every polite string, noun fragment and
other item's cache as it was, leaves a canvas cache alone, and reads back; a second apply is a no-op that says so; a cache with nothing plain is not rewritten; a file that cannot be written exits 1. The Korean is written as escapes.

    tests/run-suite translate_retranslate_plain        -> exit 0 / 1"""
import contextlib, io, json, os, pathlib, re, sys
SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _scratch, _instance
tmp = _scratch.mkdtemp(prefix="retranslate-plain-"); T = pathlib.Path(tmp)
toml = _instance.apply(_instance.base_toml())
for key, val in (("store", f"{tmp}/store"), ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets")):
    toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
(T / "stackshot.toml").write_text(toml, encoding="utf-8")
os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_FLEET_DIR=f"{tmp}/fleet")
for d in ("store", "state", "secrets"): (T / d).mkdir(parents=True)
sys.path.insert(0, STACK)
fails = []; ran = []
def check(name, cond, got=None):
    ran.append(name)
    if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:900]}" if got is not None else ""))

from stackshot.service import translate as tr
from stackshot.tools import translate_retranslate_plain as R

DIR = T / "state/translations/ko"; DIR.mkdir(parents=True)
HEAD = "\uB450 Google Cloud \uC5F0\uB77D\uCC98\uC5D0\uC11C test-email \uD655\uC778\uC744 \uD558\uACE0"
PLAIN = [HEAD + " \uBCF8 \uB0B4\uC6A9\uC744 \uC801\uC5B4 \uC918", HEAD + " \uC54C\uB824 \uC918", "\uD45C\uC2DC\uB418\uC9C0 \uC54A\uB3C4\uB85D \uD55C\uB2E4", "\uC0DD\uAC01\uC774 \uB4E0\uB2E4"]
POLITE = [HEAD + " \uBCF8 \uB0B4\uC6A9\uC744 \uC801\uC5B4 \uC8FC\uC138\uC694", "\uB2E4\uC74C \uB2E8\uACC4\uB85C \uC774\uB3D9\uD569\uB2C8\uB2E4", "Gmail \uB85C\uADF8\uC778 \uD398\uC774\uC9C0", "\uACB0\uACFC:"]
def k(s): return tr.key(s)
def write(gid, strings, tries=None, parked=None):
    d = {"strings": strings, "tries": tries or {}}
    if parked: d["parked"] = parked
    (DIR / f"{gid}.json").write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")
def load(gid): return json.loads((DIR / f"{gid}.json").read_text(encoding="utf-8"))
def run(*argv):
    out = io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
        try: rc = R.main(list(argv))
        except SystemExit as e: rc = e.code if isinstance(e.code, int) else 1
    return rc, out.getvalue()

mixed = {k(f"p{i}"): s for i, s in enumerate(PLAIN)} | {k(f"q{i}"): s for i, s in enumerate(POLITE)}
write("a1", mixed, tries={k("p0"): 2, k("q0"): 1}, parked={k("p1"): {"rounds": 1, "retry_at": 1.0}})
write("a2", {k("r0"): POLITE[0]})
write("canvas-3", {k("c0"): PLAIN[0]})
(DIR / "changed").touch(); (DIR / "cache.lock").touch()
snap = {p.name: p.read_bytes() for p in DIR.iterdir()}

# ---- 1. a dry run writes nothing and lists the plain strings
rc, out = run()
check("1: dry run exits 0", rc == 0, (rc, out))
check("1: dry run leaves every file's bytes as they were", {p.name: p.read_bytes() for p in DIR.iterdir()} == snap)
check("1: dry run lists each plain string once and the totals", out.count("a1  ") == 4 and "plain strings: 4   dropped: 0" in out and "dry run" in out and "--apply" in out, out)
check("1: it lists no polite string, no other item and no canvas", not re.search(r"(?m)^(a2|canvas-3)  ", out), out)

# ---- 2. apply drops only the plain strings
rc, out = run("--apply")
a1 = load("a1")
check("2: apply exits 0 and reads back", rc == 0 and "dropped: 4" in out and "read-back: no plain string is cached" in out, (rc, out))
check("2: the polite strings and noun fragments stay", a1["strings"] == {k(f"q{i}"): s for i, s in enumerate(POLITE)}, a1)
check("2: a dropped string's tries and parked mark go with it, another string's tries stay", a1["tries"] == {k("q0"): 1} and "parked" not in a1, a1)
check("2: another item's cache is as it was", (DIR / "a2.json").read_bytes() == snap["a2.json"])
check("2: a canvas's cache is as it was", (DIR / "canvas-3.json").read_bytes() == snap["canvas-3.json"])
check("2: the translator now sees the dropped strings as missing", all(k(f"p{i}") not in tr.cached("a1") for i in range(4)) and k("q0") in tr.cached("a1"))

# ---- 3. a second run changes nothing
after = {p.name: p.read_bytes() for p in DIR.iterdir() if p.name != "changed"}
for argv in ((), ("--apply",)):
    rc, out = run(*argv)
    check(f"3: run {argv or 'dry'} again: exit 0, nothing to do", rc == 0 and "nothing to do" in out, (rc, out))
check("3: ... and no file changed", {p.name: p.read_bytes() for p in DIR.iterdir() if p.name != "changed"} == after)

# ---- 4. an empty or missing cache folder is nothing to do; a file that cannot be written exits 1
write("a5", {k("p0"): PLAIN[0]})
os.chmod(DIR / "a5.json", 0o444); os.chmod(DIR, 0o555)
try:
    rc, out = run("--apply")
finally:
    os.chmod(DIR, 0o755); os.chmod(DIR / "a5.json", 0o644)
check("4: a cache that cannot be written exits 1 and says which", rc == 1 and "a5" in out and "cannot be written" in out or os.geteuid() == 0, (rc, out))
check("4: ... and the string is still there", k("p0") in load("a5")["strings"])

# ---- 5. a missing cache folder and a missing config are said plainly, with a nonzero exit and no traceback
away = DIR.with_name("ko-away"); DIR.rename(away)
try:
    rc, out = run()
finally:
    away.rename(DIR)
check("5: a missing cache folder says so and exits 1", rc == 1 and "cache folder was not found" in out and "Traceback" not in out, (rc, out))
import subprocess
env = dict(os.environ, STACKSHOT_CONFIG=f"{tmp}/no-such-config.toml")
r = subprocess.run([sys.executable, os.path.join(STACK, "stackshot/tools/translate_retranslate_plain.py")], env=env, capture_output=True, text=True, timeout=120)
check("5: a missing config file says so and exits nonzero, with no traceback", r.returncode == 1 and "config cannot be read" in r.stdout and "no-such-config" in r.stdout and "Traceback" not in r.stdout + r.stderr, (r.returncode, r.stdout, r.stderr))

# ---- 6. the tool and the translator agree: what the tool drops is what restore rejects, and what the tool keeps restore takes (this goes red when restore stops calling the check)
SRC = "Do the test-email check on your two Google Cloud contacts and write back what you see"
def verdict(ko):
    try:
        tr.prepare(SRC).restore("1| " + ko)
    except tr.Rejected as e:
        return str(e)
    return ""
check("6: every string the tool drops is rejected by restore as plain register", all(verdict(x) == "plain register" for x in PLAIN), [verdict(x) for x in PLAIN])
check("6: every string the tool keeps is taken by restore", all(verdict(x) == "" for x in POLITE), [verdict(x) for x in POLITE])

if fails:
    print(f"\n{len(fails)} of {len(ran)} failed"); sys.exit(1)
print(f"all passed ({len(ran)})")
