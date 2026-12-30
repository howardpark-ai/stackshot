"""Scenario test for tests/suitemap.py, the suite selection of CI (Tue Oct 27th 2026) — a throwaway git repo
with four tiny suites, no live store, no network.

The repo is measured for real (coverage, and strace when it is on the box and this process is not already traced: a
process has one tracer, so on main, where this suite itself runs under strace, the file half is checked on a written log
instead). Then each rule is checked against a commit made for it: a function body reaches the suites that ran it, the
module level every suite that ran the file, a comment only the suites that read the file as text, a data file the suites
that opened it, the harness all; and the audit reports a suite the earlier map skipped.

    tests/run-suite suitemap        → exit 0 / 1"""
import importlib.util, json, os, pathlib, re, shutil, signal, subprocess, sys, tempfile, textwrap, time
SCR = os.path.dirname(os.path.abspath(__file__))
import _scratch
tmp = _scratch.mkdtemp(prefix="suitemaptest-"); T = pathlib.Path(tmp)
R = T / "repo"
fails = []; ran = []
_memo = {}   # what one check's own expression asked twice (its condition and its `got` text both ask), so the second ask is not another process; check() empties it
def check(name, cond, got=None):
    ran.append(name); _memo.clear()
    if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:500]}" if got is not None else ""))

def git(*a): return subprocess.run(["git", "-C", str(R), "-c", "user.name=t", "-c", "user.email=t@t", *a], check=True, capture_output=True, text=True).stdout
def write(rel, text): p = R / rel; p.parent.mkdir(parents=True, exist_ok=True); p.write_text(textwrap.dedent(text).lstrip("\n"), encoding="utf-8")
def commit(msg): git("add", "-A"); git("commit", "-qm", msg); return git("rev-parse", "HEAD").strip()

def harness_stub(repo):
    """the harness file of a throwaway repo: a few lines, not the 160 KB real one. The tool under test is always run from this checkout (tool() below), and what a throwaway
    repo's own tests/suitemap.py must be is a file the selection counts as the harness (a change to it reaches all) that holds the line the one case below edits. The real file's
    size was most of what each select cost, because the selection parses every .py of both trees."""
    (repo / "tests" / "suitemap.py").write_text('"""stand-in for the harness file of the throwaway repo"""\nFORMAT = 1\n', encoding="utf-8")

R.mkdir()
git("init", "-q", "-b", "main")
(R / "tests").mkdir(); harness_stub(R)
# the suites run with this interpreter, which has coverage: the stand-in for tests/run-suite's shared environment
write("tests/run-suite", f"""
    #!/bin/sh
    here=$(cd "$(dirname "$0")" && pwd)
    case $1 in *_check) script=$1.py ;; *) script=${{1}}_scenario.py ;; esac
    exec {sys.executable} "$here/$script"
""")
os.chmod(R / "tests/run-suite", 0o755)
write("mod.py", '''
    """a module"""
    import functools
    import cfgmod as _c
    from typing import Annotated
    from typing import Iterable
    from pydantic import Field
    LIMIT = 3
    ANN = str
    _P = Annotated[str, Field(min_length=1)]
    _DEF = "a"
    REG = []

    def deco(fn):
        @functools.wraps(fn)
        def w(*a): return fn(*a)
        return w

    def f():
        return LIMIT + 1

    def g():
        deep()
        return "g"

    def deep():
        """the helper's docstring"""
        return 1

    def documented():
        """the text a suite reads"""
        return 0

    def register_plain(srv, fn):
        return srv.tool(name="x")(fn)

    def register_given(srv, fn):
        return srv.tool(name="x", description="given here")(fn)

    def inline():"""an inline docstring"""; return 2

    def typed(x: ANN) -> ANN:
        return x

    def typed2(x: Iterable[int]) -> int:
        return 0

    def h():
        return "h"

    @deco
    def tool():
        """the tool's description, read at import by deco"""
        return 1

    class K:
        size = 2
        def m(self, x: _P = _DEF):
            return self.size
        @staticmethod
        def s():
            """a static method's docstring"""
            return 7

    class Registry:
        def __init__(self):
            self.entries = {}
        def tool(self, desc):
            def add(fn):
                self.entries[fn.__name__] = desc
                return fn
            return add
        def list_tools(self):
            return sorted(self.entries.items())

    reg = Registry()

    @reg.tool(desc="hands back five")
    def handler():
        return 5
''')
write("cfgmod.py", 'NAME = "x"\n\ndef configure(v):\n    return v\n')
# a module with postponed annotations (Imports and annotations, Thu Nov 12th 2026). Each typing name is annotation-only in one place, so an edit of the import line
# tells which kind of annotation counts: Iterable (a parameter), Sequence (a return), Mapping (a local variable), Collection (a method's parameter), Iterator
# (a parameter of pg, which z hands to typing.get_type_hints: the def's name is used as a value), Optional (a class-level field, which stays a read). Counter is
# only re-exported (z reads pmod.Counter), deque and OrderedDict are read in code (pq run by b, pa run by a), json in pj (z); `chain` is read by pu in code
# that tolerates its absence (a suite runs it), so adding the name to an import line must reach that suite; CAP is a default, SIZE a decorator argument,
# ANN2 an annotation-only constant.
write("pmod.py", '''
    """a module with postponed annotations"""
    from __future__ import annotations
    import json
    from collections import Counter, OrderedDict, deque
    from functools import lru_cache
    from typing import Collection
    from typing import Container
    from typing import Deque
    from typing import Hashable
    from typing import Iterable
    from typing import Iterator
    from typing import Mapping
    from typing import Optional
    from typing import Reversible
    from typing import Sequence

    CAP = 5
    SIZE = 8
    ANN2 = str

    def pa(items: Iterable[int], opt: Optional[str] = None) -> int:
        return len(OrderedDict(enumerate(items)))

    def pr(x: int) -> Sequence[int]:
        return [x]

    def pl(x: int):
        seen: Mapping[str, int] = {}
        return seen

    def pd(n: int = CAP, kind: ANN2 = "k"):
        return n

    @lru_cache(maxsize=SIZE)
    def pc(x: int) -> int:
        return x

    def pq():
        return deque([1])

    def pj():
        return json.dumps({})

    def pg(x: Iterator[int]) -> int:
        return 1

    def pu():
        try:
            return list(chain([1], [2]))
        except NameError:
            return []

    class PK:
        note: Optional[int] = None
        def pm(self, x: Collection[str]) -> int:
            return 1

    def pk():
        class Inner:
            f: Hashable = None
        return Inner

    REG = []

    def register(fn):
        REG.append(fn)
        return fn

    @register
    def pt(x: Deque[int]) -> int:
        return 1

    class PI:
        def __init__(self, x: Reversible):
            self.x = x

    class PN:
        def __init__(self, x: Container):
            self.x = x
''')
write("tmod.py", "Tag = int\n")
write("imod.py", '''
    from __future__ import annotations
    from tmod import Tag

    def ia(x: Tag) -> int:
        return 1
''')
write("qmod.py", '''
    from os.path import join
    from posixpath import join
    import os; QX = 1

    def qj():
        return join("a", "b")

    def qx():
        return QX
''')
# a manual check (no suite runs it): its import-time call into cfgmod reads mod.LIMIT, which must not take cfgmod.py whole
write("tests/w_check.py", '''
    import os, sys
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    import cfgmod, mod
    cfgmod.configure(mod.LIMIT)
''')
write("data.txt", "one\n")
write("helper.sh", "#!/bin/sh\necho helped\n")
write("README.md", "docs\n")
write("docs/guide.md", "a guide\n")
write("x.py.lock", "lock\n")
write(".gitignore", "__pycache__/\n")   # as the checkout's: the bytecode measure compiles is never committed
# a: runs f and K.m, reads data.txt; b: runs g in-process and h in a subprocess, runs helper.sh; c: reads mod.py as text and
# lists docs/ (a, b and z list the checkout and tests/ too: the import machinery lists every sys.path directory it searches)
write("tests/a_scenario.py", '''
    import os, sys
    ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__))); sys.path.insert(0, ROOT)
    import mod, pmod
    assert mod.f() == 4 and mod.K().m() == 2 and mod.K.s() == 7 and mod.handler() == 5 and mod.typed('t') == 't' and mod.inline() == 2 and mod.typed2([1]) == 0
    assert pmod.pa([1]) == 1 and pmod.pr(1) == [1] and pmod.pl(1) == {} and pmod.pd() == 5 and pmod.pc(2) == 2 and pmod.pu() == [] and pmod.PK().pm([]) == 1
    import qmod
    assert pmod.pk().f is None and pmod.pt(1) == 1 and pmod.PN(1).x == 1 and qmod.qj() == 'a/b' and qmod.qx() == 1
    assert open(os.path.join(ROOT, "data.txt")).read()
''')
write("tests/b_scenario.py", '''
    import os, subprocess, sys
    ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__))); sys.path.insert(0, ROOT)
    import mod, pmod
    assert mod.g() == "g" and mod._c.NAME == "x" and mod.reg.list_tools() and list(pmod.pq()) == [1]
    import imod
    assert imod.ia(None) == 1
    assert subprocess.run([sys.executable, "-c", "import mod; assert mod.h() == 'h'"], cwd=ROOT).returncode == 0
    assert subprocess.run(["sh", os.path.join(ROOT, "helper.sh")], capture_output=True).returncode == 0
    os._exit(0)
''')
# z only imports mod and reads one docstring: it is reached by a change with effects at import, by nothing else (and by an edit of that docstring)
write("tests/z_scenario.py", '''
    import os, sys
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    import inspect, mod, pmod, typing
    assert mod.documented.__doc__
    assert pmod.pj() == "{}" and pmod.Counter and pmod.pg(iter([])) == 1 and typing.get_type_hints(pmod.pg)["return"] is int
    assert list(inspect.signature(pmod.PI).parameters) == ["x"]
''')
write("tests/c_scenario.py", '''
    import os
    ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    assert "def f" in open(os.path.join(ROOT, "mod.py")).read() and os.listdir(os.path.join(ROOT, "docs"))
''')
base = commit("base")

def traced():
    try: return int(next(l for l in open("/proc/self/status") if l.startswith("TracerPid:")).split()[1]) != 0
    except Exception: return True
use_strace = shutil.which("strace") is not None and not traced()
os.environ["STACKSHOT_TEST_LAUNCHER"] = ""   # suitemap.py runs below stay here, whatever test launcher the machine has configured
ENV = {k: v for k, v in os.environ.items() if not k.startswith(("COVERAGE_", "SUITEMAP_", "GITHUB_"))}
ENV.update(SCENARIO_TESTS=SCR, SUITEMAP_ROOT=str(R), SUITEMAP_STRACE="1" if use_strace else "0", SUITEMAP_CACHE_DIR=str(T / "cache"))   # the index cache of these runs is in the scratch folder, never the user's
def memoized(kind, key, make, *, env, rev):
    """make() once per check for a question that has the same answer every time it is asked while nothing changes: the same commits (full ids, which name a content), the same map
    file (its bytes), the same environment and checkout. A question about anything else (a branch name, no map) is asked again each time."""
    if not all(re.fullmatch(r"[0-9a-f]{40}", x or "") for x in rev): return make()
    k = (kind, key, str(R), tuple(sorted({**ENV, **(env or {})}.items())))
    if k not in _memo: _memo[k] = make()
    return _memo[k]
def map_bytes(path):
    try: return pathlib.Path(path).read_bytes()
    except OSError: return None
def tool(*a, env=None):
    def run(): return subprocess.run([sys.executable, os.path.join(SCR, "suitemap.py"), *a], capture_output=True, text=True, env={**ENV, **(env or {})}, cwd=str(R))
    if a and a[0] == "select" and "--to" in a and "--map" in a and map_bytes(a[a.index("--map") + 1]) is not None:
        return memoized("select", (a, map_bytes(a[a.index("--map") + 1])), run, env=env, rev=(a[a.index("--to") + 1],))
    return run()

r = tool("list")
check("list: the four suites, sorted", r.stdout.split() == ["a", "b", "c", "z"], (r.stdout, r.stderr))
# `run` with no suite named loops over nothing: it must not read as a green run (a launch error, a variable that expanded to nothing, an empty selection nobody guarded)
r = tool("run", "-T", "900")
check("run: no suite named exits 2 with one line on stderr naming the cause (no suites named; pass names or use select), runs nothing and prints nothing on stdout",
      r.returncode == 2 and r.stdout == "" and r.stderr.count("\n") == 1 and "no suites were named" in r.stderr and "use `select`" in r.stderr, (r.returncode, r.stdout, r.stderr))
r = tool("run", "-T", "120", "z")
check("run: a named suite still runs and passes (exit 0, its header on stdout, no complaint on stderr)", r.returncode == 0 and "== z" in r.stdout and "no suites" not in r.stderr, (r.returncode, r.stdout[-300:], r.stderr[-300:]))
r = tool("run", "--help")
check("run --help says that no suite named is an error", r.returncode == 0 and "no suite named" in " ".join(r.stdout.split()) and "exits 2" in " ".join(r.stdout.split()), r.stdout)
# SUITE_REQUIRE_TOOLS=1 (CI): a suite that leaves checks out and exits 0 fails, unless the line is one of SKIPS_ALLOWED
write("tests/y_scenario.py", "print('skipped: the y checks (no frobnicator on PATH)')")
write("tests/x_scenario.py", "print('skipped: the real Caddy check (no caddy on PATH)')")
r, q, x = tool("run", "-T", "120", "y", env={"SUITE_REQUIRE_TOOLS": "1"}), tool("run", "-T", "120", "y", env={"SUITE_REQUIRE_TOOLS": ""}), tool("run", "-T", "120", "x", env={"SUITE_REQUIRE_TOOLS": "1"})
check("run: with SUITE_REQUIRE_TOOLS=1 a suite that exits 0 after a skip line fails and is named with the line; without it, and for an allowed skip, it passes",
      r.returncode == 1 and "::error::y skipped checks" in r.stdout and "no frobnicator" in r.stdout and q.returncode == 0 and x.returncode == 0, (r.returncode, q.returncode, x.returncode, r.stderr[-600:]))
# every form a suite has said "left out" in fails; a check's result line and a log line of the code under test that hold the word do not
def skip_run(line):
    write("tests/y_scenario.py", f"print({line!r})")
    return tool("run", "-T", "120", "y", env={"SUITE_REQUIRE_TOOLS": "1"}).returncode
left_out = ["note: node is not installed; the script's checks were skipped", "note: node is not installed; the script was not run",
            "note: this server has no frobnicator; the extension skip is pinned by the text only", "no frob on PATH: the frob run is skipped",
            "replay: skipped (FROB_STORE names no store here)", "SKIPPED: the frob checks", "Skipped: the frob checks"]
said = ["ok   a binary that prints no version is skipped", "board nostore skipped: its store is no readable folder", "watch: a92 skipped this pass: RuntimeError: disk",
        "                                SKIPPED from the environment, so the hook line needs none", "ok: frob scenario, 3 checks, 1 part skipped"]
got = {l: skip_run(l) for l in left_out + said}
check("run: with SUITE_REQUIRE_TOOLS=1 every way a suite says it left a check out fails it, and a result or log line holding the word does not",
      got == {**{l: 1 for l in left_out}, **{l: 0 for l in said}}, got)
allowed = ["no caddy on PATH: the Caddy run is skipped", "replay: skipped (PHASE_REPLAY_STORE names no store here)",
           "skipped: the pgvector prepare check (this server has no pgvector)", "skipped: the measured run's cancel check (strace is missing, or this run is already traced)"]
got = {l: skip_run(l) for l in allowed}
check("run: an expected skip on SKIPS_ALLOWED passes", got == {l: 0 for l in allowed}, got)
for n in "xy": (R / "tests" / f"{n}_scenario.py").unlink()
# `run -j`: p and q each wait for the other's mark, so they pass only when they run at once; w fails; s_check runs alone, after the others have ended
PAIR = """
    import os, pathlib, time
    d = pathlib.Path(os.environ["J_MARKS"]); (d / "{me}").touch()
    end = time.monotonic() + 60
    while not (d / "{other}").exists():
        assert time.monotonic() < end, "{other} never started"
        time.sleep(0.05)
    print("{me} saw {other}"); (d / "{me}.done").touch()
"""
write("tests/p_scenario.py", PAIR.format(me="p", other="q")); write("tests/q_scenario.py", PAIR.format(me="q", other="p"))
write("tests/w_scenario.py", "print('FAIL w: a check'); raise SystemExit(1)")
write("tests/s_check.py", "import os, pathlib; d = pathlib.Path(os.environ['J_MARKS']); assert (d / 'p.done').exists() and (d / 'q.done').exists()")
marks = T / "j-marks"; marks.mkdir()
jr = T / "j-report.json"
r = tool("run", "-T", "120", "-j", "3", "--report", str(jr), "s_check", "p", "w", "q", env={"J_MARKS": str(marks)})
jrep = json.loads(jr.read_text())["suites"] if jr.exists() else {}
if (os.cpu_count() or 1) > 1:
    check("run -j: suites run at once, a check after them; one failing suite gives exit 1 and is named; each has its result and time line; the report says each",
          r.returncode == 1 and all(re.search(rf"== {n}: {said} in [0-9.]+s\n", r.stdout) for n, said in (("p", "passed"), ("q", "passed"), ("s_check", "passed"), ("w", "FAILED")))
          and "1 FAILED: w\n" in r.stdout and {n: e["ok"] for n, e in jrep.items()} == {"p": True, "q": True, "s_check": True, "w": False}, (r.returncode, r.stdout[-2000:], r.stderr[-600:]))
    whole = r.stdout.split("== p\n", 1)[-1].split("== p: passed", 1)[0]
    check("run -j: a suite's output is printed whole, no other suite's lines inside it", "p saw q" in whole and "q saw p" not in whole and "FAIL w" not in whole, whole)
else:
    print("skipped: the run -j checks (one CPU: the suites run one at a time)")
# `run` with no -j runs suites at once on a GitHub-hosted runner only
HOSTED = {"GITHUB_ACTIONS": "true", "RUNNER_ENVIRONMENT": "github-hosted"}
if (os.cpu_count() or 1) > 1:
    for n in "pq": (marks / n).unlink(missing_ok=True)
    r = tool("run", "-T", "120", "p", "q", env={"J_MARKS": str(marks), **HOSTED})
    check("run: with no -j on a GitHub-hosted runner the suites run at once", r.returncode == 0 and re.search(r"== 2 suite\(s\), [2-4] at a time", r.stdout), (r.returncode, r.stdout[-1500:], r.stderr[-600:]))
for n in "uv": write(f"tests/{n}_scenario.py", "print('ok')")
for words, jflag, env in (("on a self-hosted runner", (), {**HOSTED, "RUNNER_ENVIRONMENT": "self-hosted"}), ("outside GitHub Actions", (), {"RUNNER_ENVIRONMENT": "github-hosted"}),
                          ("with -j 1 on a hosted runner", ("-j", "1"), HOSTED)):
    r = tool("run", "-T", "120", *jflag, "u", "v", env=env)
    check(f"run: {words} the suites run one at a time", r.returncode == 0 and " at a time" not in r.stdout, (r.returncode, r.stdout[-1500:], r.stderr[-600:]))
for n in ("p_scenario", "q_scenario", "w_scenario", "s_check", "u_scenario", "v_scenario"): (R / "tests" / f"{n}.py").unlink()
# a signal to `run -j` reaches every running suite and no further one starts
for n in "pqs": write(f"tests/{n}_scenario.py", f"import os, pathlib, time; pathlib.Path(os.environ['J_MARKS'], '{n}.pid').write_text(str(os.getpid())); time.sleep(60)")
if (os.cpu_count() or 1) > 1:
    marks = T / "j-marks-cancel"; marks.mkdir()
    p = subprocess.Popen([sys.executable, os.path.join(SCR, "suitemap.py"), "run", "-T", "120", "-j", "2", "p", "q", "s"], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, env={**ENV, "J_MARKS": str(marks)}, cwd=str(R))
    end = time.monotonic() + 60
    while time.monotonic() < end and not all((marks / f"{n}.pid").is_file() and (marks / f"{n}.pid").read_text() for n in "pq"):
        time.sleep(0.05)
    p.send_signal(signal.SIGTERM)
    out = p.communicate(timeout=60)[0]
    left = [n for n in "pq" if pathlib.Path("/proc", (marks / f"{n}.pid").read_text()).exists()]
    check("run -j: a TERM stops the running suites, starts no further one and exits 143", p.returncode == 143 and not left and not (marks / "s.pid").exists(), (p.returncode, left, out[-1500:]))
for n in "pqs": (R / "tests" / f"{n}_scenario.py").unlink()
# `run -j` that dies itself (its stdout closed under it) leaves no suite running: p ends after the pipe is closed, q is still asleep
write("tests/p_scenario.py", "import os, pathlib, time; d = pathlib.Path(os.environ['J_MARKS'])\nwhile not (d / 'go').exists(): time.sleep(0.05)")
write("tests/q_scenario.py", "import os, pathlib, time; pathlib.Path(os.environ['J_MARKS'], 'q.pid').write_text(str(os.getpid())); time.sleep(60)")
if (os.cpu_count() or 1) > 1:
    marks = T / "j-marks-broken"; marks.mkdir()
    p = subprocess.Popen([sys.executable, os.path.join(SCR, "suitemap.py"), "run", "-T", "120", "-j", "2", "p", "q"], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, env={**ENV, "J_MARKS": str(marks)}, cwd=str(R))
    pid, left = "", False
    try:
        end = time.monotonic() + 60
        while time.monotonic() < end and not pid:
            time.sleep(0.05)
            pid = (marks / "q.pid").read_text() if (marks / "q.pid").is_file() else ""
        p.stdout.close()
        (marks / "go").touch()
        p.wait(timeout=90)
        left = bool(pid) and pathlib.Path("/proc", pid).exists()
        check("run -j: when the run itself fails (stdout closed), the running suites are stopped before it exits", bool(pid) and p.returncode != 0 and not left, (pid, p.returncode, left))
    finally:
        (marks / "go").touch()
        if p.poll() is None:
            p.terminate(); p.wait()
        if left:
            os.kill(int(pid), signal.SIGKILL)
for n in "pq": (R / "tests" / f"{n}_scenario.py").unlink()
MAP = T / "map.json"
r = tool("measure", "--map", str(MAP), "-T", "120")
check("measure: every suite passes measured and the map is written", r.returncode == 0 and MAP.exists(), (r.stdout, r.stderr[-1500:]))
m = json.loads(MAP.read_text()) if MAP.exists() else {"suites": {}, "commit": ""}
S = m["suites"]
check("map: of the measured commit, all three suites clean", m["commit"] == base and all(S.get(s, {}).get("ok") for s in "abcz"), m.get("commit"))
check("map: a ran f and K.m and the module level, not g or h", {"", "f", "K.m"} <= set(S.get("a", {}).get("py", {}).get("mod.py", [])) and not {"g", "h"} & set(S.get("a", {}).get("py", {}).get("mod.py", [])), S.get("a"))
check("map: b ran g, and h in its subprocess (coverage follows the child)", {"g", "h"} <= set(S.get("b", {}).get("py", {}).get("mod.py", [])), S.get("b"))
check("map: c never imported mod.py", "mod.py" not in S.get("c", {}).get("py", {}), S.get("c"))
if use_strace:
    check("map (strace): a opened data.txt, b ran helper.sh, c read mod.py whole",
          "data.txt" in S["a"].get("files", []) and "helper.sh" in S["b"].get("files", []) and "mod.py" in S["c"].get("whole", []), (S["a"], S["b"], S["c"]))
    check("map (strace): c listed docs/; a, b and z the checkout (the import machinery searching sys.path)",
          "docs" in S["c"].get("dirs", []) and all("" in S[x].get("dirs", []) for x in "abz"), {x: S[x].get("dirs") for x in "abcz"})
    check("map (strace): a and b import mod.py, which is not a text read for them", "mod.py" not in S["a"].get("whole", []) + S["b"].get("whole", []), (S["a"].get("whole"), S["b"].get("whole")))
else:
    print("skipped: the strace checks of the map (strace is missing, or this run is already traced); the file half is checked on a written log below")
    # the file half of the map as strace would give it, so the selection rules below still have it
    S["a"].update(files=["data.txt"], whole=[], dirs=["", "tests"]); S["b"].update(files=["helper.sh"], whole=[], dirs=["", "tests"])
    S["c"].update(files=[], whole=["mod.py"], dirs=["docs"]); S["z"].update(files=[], whole=[], dirs=["", "tests"])
    m["strace"] = True; MAP.write_text(json.dumps(m))

def sel_after(edit, msg, *, to_base=True, env=None):
    """apply an edit on a branch from base, commit it, return what select prints and its reasons"""
    git("checkout", "-q", "-B", f"t{len(ran)}", base)
    edit()
    head = commit(msg)
    r = tool("select", "--map", str(MAP), "--to", head, env=env)
    return r.stdout.strip(), r.stderr, head

def sub(rel, a, b):
    p = R / rel; t = p.read_text(encoding="utf-8"); assert a in t, (rel, a); p.write_text(t.replace(a, b, 1), encoding="utf-8")

# What the parts below share with each other, defined here so that a part that runs in another process finds it.
def rm(n): return lambda: sub("pmod.py", f"from typing import {n}\n", "")   # an edit that removes the one-name import line of n
I1, N1 = {"SUITEMAP_IMPORT_RULE": "I1"}, {"SUITEMAP_ANNOTATION_RULE": "N1"}
def old_rule(head, env): return tool("select", "--map", str(MAP), "--to", head, env=env).stdout.split()
sm = importlib.util.spec_from_file_location("suitemap_real", os.path.join(SCR, "suitemap.py")); smod = importlib.util.module_from_spec(sm); sm.loader.exec_module(smod)

# ---- run ahead (Fri Nov 13th 2026). This script runs itself in parts, in order, in this one module: the lines below, from each `# [...]` marker line to the next, are a part.
# A part marked `# [ahead NAME CHILD]` builds nothing that a part of the parent or of another child reads, and reads nothing but what stands above `# [fork]` (the harness above,
# the checkout's files read only, the throwaway repo, of which a child has a copy) and what an earlier part of the same CHILD built: the parts of one child run in order, in one module. At the `# [fork]` line this process forks one child for each CHILD named; a child has a folder, a copy of the
# repo and of its map of its own, a lower priority (the timing checks of the parts that stay here are not slowed), and runs its parts in order while this process runs the others.
# Where an ahead part stands, this process notes the place; at `# [final]` it takes what each child recorded (its check names, the FAIL lines it printed, its output, an exception it raised)
# and puts the names and the failures into `ran` and `fails` at those places, so the checks, their count, their order and their failures are those of a run in one process. A child's
# printed lines (the FAIL lines among them) are written out at `# [final]`, not where the part stands; the verdict line at the end counts them all.
# SUITEMAP_SCENARIO_SERIAL=1, or a box with fewer than four CPUs, runs every part here, in order, as a script without this would.
import ctypes as _ct, io as _io, signal as _sg, time as _tm, traceback as _tb
def _ahead_put(box, name, obj):
    with open(os.path.join(box, name + ".tmp"), "w", encoding="utf-8") as f: json.dump(obj, f)
    os.replace(os.path.join(box, name + ".tmp"), os.path.join(box, name + ".json"))
def _ahead_child(parts, box, parent):
    try:
        os.nice(10)
        try: _ct.CDLL(None).prctl(1, _sg.SIGKILL, 0, 0, 0)   # PR_SET_PDEATHSIG: the child ends with this process, whatever ends it
        except Exception: pass
        if os.getppid() != parent: os._exit(1)
        g = globals()
        g["T"] = pathlib.Path(box) / "t"; g["R"] = g["T"] / "repo"; g["ENV"]["SUITEMAP_ROOT"] = str(g["R"]); g["MAP"] = g["T"] / "map.json"   # the copies were made before the fork
        for name, code in parts:
            n_ran, n_fails = len(g["ran"]), len(g["fails"])
            keep, sys.stdout, err = sys.stdout, _io.StringIO(), None
            try: exec(code, g)
            except BaseException: err = _tb.format_exc()
            out, sys.stdout = sys.stdout.getvalue(), keep
            _ahead_put(box, name, {"ran": g["ran"][n_ran:], "fails": g["fails"][n_fails:], "out": out, "err": err})
            if err: break
    except BaseException: _tb.print_exc()   # a failure before the first part: the parent then reports that the process ended early, and this is why
    finally:
        os._exit(0)
def _ahead_fork(parts):
    import _scratch
    box = _scratch.mkdtemp(prefix="suitemaptest-ahead-")
    os.mkdir(os.path.join(box, "t")); shutil.copytree(R, os.path.join(box, "t", "repo"), symlinks=True); shutil.copy(MAP, os.path.join(box, "t", "map.json"))   # made here, while nothing else changes the repo: a copy taken in the child could catch it half changed
    sys.stdout.flush(); sys.stderr.flush()
    parent = os.getpid(); pid = os.fork()
    if pid == 0: _ahead_child(parts, box, parent)
    return {"pid": pid, "box": box, "gone": False}
def _ahead_take(child, name):
    path = os.path.join(child["box"], name + ".json")
    while not os.path.exists(path):
        if child["gone"] or (w := os.waitpid(child["pid"], os.WNOHANG))[0]:
            if not child["gone"]: child["gone"], child["status"] = True, w[1]
            if not os.path.exists(path): raise RuntimeError(f"the run-ahead process ended before it finished the part {name} (wait status {child['status']})")
            break
        _tm.sleep(0.2)
    with open(path, encoding="utf-8") as f: return json.load(f)
def _ahead_collect(slots):
    g = globals(); add_ran = add_fails = 0; errs = []
    for name, child, at_ran, at_fails in slots:
        try: res = _ahead_take(child, name)
        except RuntimeError as e: errs.append(str(e)); continue   # the child's own traceback is already in errs: it ended after the part that raised
        g["ran"][at_ran + add_ran:at_ran + add_ran] = res["ran"]; add_ran += len(res["ran"])
        g["fails"][at_fails + add_fails:at_fails + add_fails] = res["fails"]; add_fails += len(res["fails"])
        sys.stdout.write(res["out"])
        if res["err"]: errs.append(f"the part {name} raised in the run-ahead process:\n{res['err']}")
    sys.stdout.flush()
    if errs: raise RuntimeError("\n".join(errs))   # every traceback the children recorded, then the parts that never finished
def _run_parts():
    lines = pathlib.Path(__file__).read_text(encoding="utf-8").split("\n")
    marks = [(i, m.group(1)) for i, l in enumerate(lines) if (m := re.fullmatch(r"# \[(main|fork|final|ahead \w+ \w+)\]", l))]
    parts = []
    for k, (i, tag) in enumerate(marks):
        end = marks[k + 1][0] if k + 1 < len(marks) else len(lines)
        parts.append((tag, compile("\n" * i + "\n".join(lines[i:end]) + "\n", __file__, "exec")))   # the padding keeps a traceback's line numbers the file's
    by_child = {}
    for tag, code in parts:
        if tag.startswith("ahead"): by_child.setdefault(tag.split()[2], []).append((tag.split()[1], code))
    cpus = len(os.sched_getaffinity(0)) if hasattr(os, "sched_getaffinity") else (os.cpu_count() or 1)
    ahead_on = bool(by_child) and cpus >= 4 and not os.environ.get("SUITEMAP_SCENARIO_SERIAL")
    children, slots = {}, []
    for tag, code in parts:
        if tag == "fork" and ahead_on: children = {label: _ahead_fork(plist) for label, plist in by_child.items()}
        if tag == "final" and slots: _ahead_collect(slots)
        if tag.startswith("ahead") and ahead_on: slots.append((tag.split()[1], children[tag.split()[2]], len(ran), len(fails)))
        else: exec(code, globals())
_run_parts()
os._exit(1)   # the last part ends the script with its own os._exit: a run that gets here ended without it
# [fork]
# [ahead sel c]
out, err, _ = sel_after(lambda: sub("mod.py", "return LIMIT + 1", "return LIMIT + 2"), "f body")
check("a function body reaches the suites that ran it (and the text reader)", out.split() == ["a", "c"], (out, err))
out, err, _ = sel_after(lambda: sub("mod.py", 'return "h"', 'return "h" '), "h body")
check("a function run only in a subprocess still reaches its suite", out.split() == ["b", "c"], (out, err))
out, err, _ = sel_after(lambda: sub("mod.py", "LIMIT = 3", "LIMIT = 4"), "constant")
check("a constant reaches the suites that ran a function reading it (f: a), not every importer, nor through a manual "
      "check's import-time call (tests/w_check.py: no suite runs it)", out.split() == ["a", "c"], (out, err))
out, err, _ = sel_after(lambda: sub("mod.py", "ANN = str", "ANN = int"), "annotation constant")
check("a constant a function header annotates with reaches the suites that call that function (a), not every importer", out.split() == ["a", "c"], (out, err))
out, err, _ = sel_after(lambda: sub("mod.py", "REG = []", "REG = []\nREG.append(1)"), "import-time call")
check("a module-level statement with effects (a call) reaches every suite that ran the file", out == "all", (out, err))
out, err, _ = sel_after(lambda: sub("mod.py", "def h():", "def fresh():\n    return 0\n\n\ndef h():"), "new function")
check("a new function nothing reads reaches no suite by code (only the text reader)", out.split() == ["c"], (out, err))
out, err, _ = sel_after(lambda: sub("mod.py", "def g():", "def g(x=None):"), "signature")
check("a signature change reaches the suites that read the function (b calls mod.g)", out.split() == ["b", "c"], (out, err))
out, err, _ = sel_after(lambda: sub("mod.py", "@deco\ndef tool():", "@deco\ndef tool(x=1):"), "decorated header")
check("a decorated function's header is module level with effects: every suite that ran the file", out == "all", (out, err))
out, err, _ = sel_after(lambda: sub("mod.py", 'desc="hands back five"', 'desc="hands back 5"'), "registered description")
check("a registered function's description (@reg.tool on the module's own object) reaches its caller and what lists the registry",
      out.split() == ["a", "b", "c"], (out, err))
out, err, _ = sel_after(lambda: sub("cfgmod.py", '"x"', '"y"'), "chained constant")
check("a name read through another module's import (mod._c.NAME) reaches the suite that reads it so", out.split() == ["b"], (out, err))
out, err, _ = sel_after(lambda: sub("mod.py", "import cfgmod as _c", "import cfgmod as _c\nimport cfgmod as _c2"), "quiet import")
check("an import of one of ours that only binds names is a binding, not an effect", out.split() == ["c"], (out, err))
HDR = "import cfgmod as _c"
out, err, _ = sel_after(lambda: sub("mod.py", HDR, HDR + "\n_PARAM = Annotated[str, Field(description='a parameter')]"), "field constant")
check("a tool-parameter constant (Annotated[..., Field(...)]) only binds a name: it reaches its readers, not every importer", out.split() == ["c"], (out, err))
out, err, _ = sel_after(lambda: sub("mod.py", HDR, HDR + "\nfrom pathlib import Path\nHERE = Path(__file__).resolve().parent"), "path chain")
check("Path(__file__).resolve().parent only binds a name (the path of the file itself)", out.split() == ["c"], (out, err))
out, err, _ = sel_after(lambda: sub("mod.py", "Field(min_length=1)", "Field(min_length=9)"), "method annotation constant")
check("a constant a method's header annotates with reaches the suites that ran the method (a), not only the text reader", out.split() == ["a", "c"], (out, err))
out, err, _ = sel_after(lambda: sub("mod.py", '_DEF = "a"', '_DEF = "b"'), "method default")
check("a constant a method's default reads is read when the class body runs: the suites that ran the class (a)", out.split() == ["a", "c"], (out, err))
out, err, _ = sel_after(lambda: sub("mod.py", HDR, HDR + "\nfrom pathlib import Path\nTHERE = Path(__file__).parent.joinpath('x').with_suffix('.y').resolve().as_posix()"), "path chain methods")
check("a chain of path methods from Path(__file__) only binds a name", out.split() == ["c"], (out, err))
out, err, _ = sel_after(lambda: sub("mod.py", HDR, HDR + "\nfrom pathlib import Path\nUP = Path(__file__).parent.resolve().parents[0].absolute()"), "path subscript")
check("a path chain through an attribute and a subscript only binds a name", out.split() == ["c"], (out, err))
out, err, _ = sel_after(lambda: sub("mod.py", HDR, HDR + "\nclass _R:\n    def resolve(self):\n        print('side effect')\n_r = _R()\nV = _r.resolve()"), "resolve on our own object")
check("resolve() on a receiver that is not a path (an instance of our own class) is an effect: every suite that ran the file", out == "all", (out, err))
out, err, _ = sel_after(lambda: sub("mod.py", HDR, HDR + "\nV = _c.configure(1).joinpath('x')"), "joinpath on a call result")
check("joinpath on the result of a call that is not Path(...) is an effect: every suite that ran the file", out == "all", (out, err))
out, err, _ = sel_after(lambda: sub("mod.py", HDR, HDR + "\nfrom pathlib import Path\nOUT = Path(__file__).resolve().write_text('x')"), "path write")
check("a Path chain that writes (write_text) is an effect: every suite that ran the file", out == "all", (out, err))
out, err, _ = sel_after(lambda: sub("mod.py", HDR, HDR + "\nfrom mcp.server.fastmcp import FastMCP\nmcp = FastMCP('x')"), "server object")
check("a FastMCP(...) server object registers the server at import: every suite that ran the file", out == "all", (out, err))
out, err, _ = sel_after(lambda: sub("mod.py", HDR, HDR + "\nUNKNOWN = frobnicate(1)"), "unknown call")
check("an unknown call in an assignment stays an effect: every suite that ran the file", out == "all", (out, err))
out, err, _ = sel_after(lambda: sub("mod.py", HDR, HDR + "\nfrom pydantic import Field\n_BAD = Field(default=open('x'))"), "field with call")
check("a Field(...) whose arguments hold an impure call stays an effect", out == "all", (out, err))
def new_module():
    write("newmod.py", "def _on():\n    return 1\n\n\nFLAG = _on()\n")
    sub("mod.py", "import cfgmod as _c", "import cfgmod as _c\nimport newmod as _n")
out, err, _ = sel_after(new_module, "new module import")
check("an import of a new module of ours (no suite ran it) reaches every suite that ran the importing file, even if the module "
      "only binds names (its module-level call now runs there)", out == "all" and "mod.py: whole" in err, (out, err))
out, err, _ = sel_after(lambda: sub("mod.py", "def g():", "# g says g\ndef g():"), "comment")
check("a comment-only change reaches only the suite that reads the file as text", out.split() == ["c"], (out, err))
out, err, _ = sel_after(lambda: sub("mod.py", "the tool's description", "the tool's new description"), "decorated docstring")
check("a decorated function's docstring is module level (a decorator reads it at import)", out == "all", (out, err))
out, err, _ = sel_after(lambda: sub("mod.py", "a static method's docstring", "a static method's new docstring"), "static docstring")
check("a docstring under a decorator that only wraps (@staticmethod) is the function's own body", out.split() == ["a", "c"], (out, err))
# a def the change ADDS, called by a module-level assignment of the same change (`SIGV = sigfn()`): the map was measured before the def existed, so nothing says what
# the call runs at import; every suite that ran the file's module level (a, b, z; c reads it as text) is chosen, which is every suite. A new def that only another
# function's body calls, or that no statement calls, is read by its readers alone, as any name is: the text reader (c) here, as the map has no suite that ran its caller
def new_def_at_import():
    sub("mod.py", "def h():", "def sigfn():\n    return 'sig'\n\n\nSIGV = sigfn()\n\n\ndef h():")
out, err, _ = sel_after(new_def_at_import, "a new def called at import")
check("NEWDEF1 a def added together with a module-level assignment that calls it reaches every suite that ran the file's module level (the callee has no measurement)", out == "all", (out, err))
def new_class_at_import():
    sub("mod.py", "def h():", "class Fresh:\n    pass\n\n\nFRESH = Fresh()\n\n\ndef h():")
out, err, _ = sel_after(new_class_at_import, "a new class made at import")
check("NEWDEF2 a class added together with a module-level assignment that makes an instance of it is the same", out == "all", (out, err))
def new_def_in_body():
    sub("mod.py", "def h():", "def sigfn():\n    return 'sig'\n\n\ndef uses_sigfn():\n    return sigfn()\n\n\ndef h():")
out, err, _ = sel_after(new_def_in_body, "a new def called only inside another new function")
check("NEWDEF3 a def added and called only from a function body does not widen: the text reader alone (no suite ran the new caller)", out.split() == ["c"], (out, err))
def old_def_at_import():
    sub("mod.py", "def h():", "OLDV = f()\n\n\ndef h():")
out, err, _ = sel_after(old_def_at_import, "a module-level call of a def the map knew")
check("NEWDEF4 a module-level call of a def that existed at the map's commit is still measured (pure): the suites that read the new name, the text reader alone", out.split() == ["c"], (out, err))
def new_def_unread():
    sub("mod.py", "def h():", "def sigfn():\n    return 'sig'\n\n\nLATER = 5\n\n\ndef h():")
out, err, _ = sel_after(new_def_unread, "a new def no module-level statement reads")
check("NEWDEF5 a def added next to a module-level constant that does not read it does not widen: the text reader alone", out.split() == ["c"], (out, err))
# [ahead docstrings c]
# ---- Docstrings (Wed Nov 11th 2026): the docstring of an undecorated module-level function is not code; deep() is run by b (through g), named by nobody;
# documented() is never run, and z reads its __doc__; the K.s case above and the decorated one are the rule's other side
out, err, _ = sel_after(lambda: sub("mod.py", "the helper's docstring", "the helper's new docstring"), "undecorated docstring")
check("DOC1 a docstring-only change of an undecorated function reaches the text reader alone, not the suite that ran it (b, through g)", out.split() == ["c"] and "1 docstring(s) alone" in err, (out, err))
out, err, _ = sel_after(lambda: sub("mod.py", "the helper's docstring", "the helper's new\n    docstring over\n    two lines"), "undecorated multi-line docstring")
check("DOC2 a docstring that grows to several lines is the same: the text reader alone", out.split() == ["c"], (out, err))
out, err, _ = sel_after(lambda: sub("mod.py", "the helper's docstring", "the helper's new docstring"), "undecorated docstring, old rule")
out_d1 = tool("select", "--map", str(MAP), "--to", git("rev-parse", "HEAD").strip(), env={"SUITEMAP_DOCSTRING_RULE": "D1"}).stdout.split()
check("DOC3 SUITEMAP_DOCSTRING_RULE=D1 gives the old answer for the same change (b ran deep)", out_d1 == ["b", "c"], out_d1)
out, err, _ = sel_after(lambda: sub("mod.py", "the text a suite reads", "the text a suite reads, changed"), "docstring read by a suite")
check("DOC4 a docstring a suite reads (z: mod.documented.__doc__) reaches that suite by the name, though no suite ran the body", out.split() == ["c", "z"], (out, err))
out_d1 = tool("select", "--map", str(MAP), "--to", git("rev-parse", "HEAD").strip(), env={"SUITEMAP_DOCSTRING_RULE": "D1"}).stdout.split()
check("DOC5 ...which the old rule missed (it chose the text reader alone: nothing ran documented())", out_d1 == ["c"], out_d1)
def doc_and_code():
    sub("mod.py", "the helper's docstring", "the helper's new docstring"); sub("mod.py", "    return 1\n\ndef documented", "    return 11\n\ndef documented")
out, err, _ = sel_after(doc_and_code, "docstring and code")
check("DOC6 a docstring and a line of the function's code in one change select as before: the suites that ran it (b)", out.split() == ["b", "c"], (out, err))
def doc_and_sig():
    sub("mod.py", "the helper's docstring", "the helper's new docstring"); sub("mod.py", "def deep():", "def deep(x=0):")
out, err, _ = sel_after(doc_and_sig, "docstring and signature")
check("DOC7 a docstring and the def line together select as before (b ran it)", out.split() == ["b", "c"], (out, err))
out, err, _ = sel_after(lambda: sub("mod.py", "an inline docstring", "a new inline docstring"), "inline docstring")
check("DOC8 a docstring that shares its line with the def and with a statement is body, not docstring: selected as before (the def line is a line of the body's, so every suite that imported the module ran it)",
      out == "all" and "docstring(s) alone" not in err, (out, err))
out, err, _ = sel_after(lambda: sub("mod.py", "a static method's docstring", "a static method's other docstring"), "method docstring, again")
check("DOC9 a method's docstring is selected as before (a method has no name a suite reads by): a", out.split() == ["a", "c"], (out, err))
out, err, _ = sel_after(lambda: sub("mod.py", "the tool's description", "the tool's other description"), "decorated docstring, again")
check("DOC10 a decorated function's docstring is still the decorator's read: every suite that ran the file", out == "all", (out, err))
# the readers no suite shows by name: a synthetic map where a ran a function that reads __doc__ (or registers a function), as if the base had it
def doc_reader(code):
    def edit():
        sub("mod.py", "the helper's docstring", "the helper's new docstring"); sub("mod.py", "def documented():", code + "\n\ndef documented():")
    return edit
def with_ran(scope):
    mm = json.loads(MAP.read_text()); mm["suites"]["a"]["py"]["mod.py"] = sorted({*mm["suites"]["a"]["py"]["mod.py"], scope}); P = T / f"map-{scope}.json"; P.write_text(json.dumps(mm)); return P
for what, code, scope in (("an attribute __doc__", "def describe(fn):\n    return fn.__doc__", "describe"),
                          ("inspect.getdoc", "def describe(fn):\n    import inspect\n    return inspect.getdoc(fn)", "describe"),
                          ("getattr(fn, '__doc__')", "def describe(fn):\n    return getattr(fn, '__doc__')", "describe"),
                          ("an alias of getdoc", "from inspect import getdoc as gd\n\n\ndef describe(fn):\n    return gd(fn)", "describe"),
                          ("a registry's add_tool", "def register(srv, fn):\n    srv.add_tool(fn)", "register"),
                          ("mcp.tool()(fn) as a call", "def register(srv, fn):\n    return srv.tool()(fn)", "register")):
    git("checkout", "-q", "-B", f"t{len(ran)}", base); doc_reader(code)(); head = commit("docstring and a doc reader")
    r = tool("select", "--map", str(with_ran(scope)), "--to", head); r0 = tool("select", "--map", str(MAP), "--to", head)
    check(f"DOC11 a docstring-only change reaches the suite that ran code reading a docstring ({what}); with no suite running it, the text reader alone",
          r.stdout.split() == ["a", "c"] and r0.stdout.split() == ["c"], (r.stdout, r.stderr[-300:], r0.stdout))
# the registrations are in the base mod.py (register_plain, register_given): the change is a docstring alone, and a ran the registering function
for fn, want in (("register_plain", ["a", "c"]), ("register_given", ["c"])):
    out, err, head = sel_after(lambda: sub("mod.py", "the helper's docstring", "the helper's new docstring"), "docstring only")
    r = tool("select", "--map", str(with_ran(fn)), "--to", head)
    check(f"DOC11b mcp.tool(...)(fn) called as a function, {fn}: " + ("a suite that ran it is chosen for a docstring-only change" if fn == "register_plain" else
          "the text is passed in the call (description=...), no docstring is read: only the text reader is chosen"), r.stdout.split() == want, (r.stdout, r.stderr[-300:]))
# a suite that reads names wide (getattr(mod, <variable>)) is not a reader of one docstring by that: w1 and w2 (which reads a docstring) are not chosen, w3 names deep()
git("checkout", "-q", "-B", f"t{len(ran)}", base)
for nm, extra in (("w1", ""), ("w2", "\nprint(mod.f.__doc__)"), ("w3", "\nmod.deep()")):
    write(f"tests/{nm}_scenario.py", "import sys\nimport mod\ngetattr(mod, sys.argv[0])" + extra + "\n")
wide_head = commit("wide readers")
r = subprocess.run([sys.executable, "-c", "import sys, os; sys.path.insert(0, os.environ['SCENARIO_TESTS']); import suitemap as s; N = (s.Names(sys.argv[1]),); "
                    "print(' '.join(sorted(s.doc_readers(N, {('mod', 'deep')}))))", wide_head], capture_output=True, text=True, env=ENV, cwd=str(R))
check("DOC13 a suite that reads names wide is not chosen for a docstring by that (w1, w2), a suite that names the function is (w3)",
      r.stdout.split() == ["w3"], (r.stdout, r.stderr[-600:]))
r = tool("list", env={"SUITEMAP_DOCSTRING_RULE": "x"})
check("DOC12 a value that is not a rule is an error at once", r.returncode != 0 and "SUITEMAP_DOCSTRING_RULE" in (r.stderr + r.stdout), (r.returncode, r.stderr[-200:]))
# [main]
# ---- Imports and annotations (Thu Nov 12th 2026): see the base pmod.py above for what each name is. I1 and N1 are the old rules: each case that narrows says what
# the old rule chose, so it fails if the rule is reverted; the cases after them are the ones that must NOT narrow.
CO = "from collections import Counter, OrderedDict, deque"
def narrows(tag, what, edit, old_env, old_out, msg):
    out, err, head = sel_after(edit, msg)
    check(f"{tag} {what}: nothing is selected", out == "", (out, err))
    check(f"{tag} ...and the old rule (reverting it) chose {old_out}", old_rule(head, old_env) == old_out, old_rule(head, old_env))
def same_as_old(tag, what, edit, msg):
    out, err, head = sel_after(edit, msg)
    old = old_rule(head, I1)
    check(f"{tag} {what}: it chooses what the old rule chose, and not nothing", out.split() == old and old != [], (out, old, err))
narrows("IMP1", "a name added to an import line that no code reads leaves the names already on the line alone", lambda: sub("pmod.py", CO, CO + ", defaultdict"), I1, ["a", "b", "z"], "imp add")
narrows("IMP2", "a line rewritten with the same names (parenthesised, one a line) changes no binding", lambda: sub("pmod.py", CO, "from collections import (\n    Counter,\n    OrderedDict,\n    deque,\n)"), I1, ["a", "b", "z"], "imp reformat")
narrows("IMP3", "a name moved to a line of its own is the same binding", lambda: sub("pmod.py", CO, "from collections import Counter, OrderedDict\nfrom collections import deque"), I1, ["a", "b", "z"], "imp split")
same_as_old("IMP4", "a name removed from an import line (read in code by pq: b) keeps every name on the line bound, so the readers of the others too (OrderedDict: a, Counter: z)", lambda: sub("pmod.py", CO, "from collections import Counter, OrderedDict"), "imp remove, read in code")
same_as_old("IMP5", "a name removed and only re-exported (z reads pmod.Counter)", lambda: sub("pmod.py", CO, "from collections import OrderedDict, deque"), "imp remove, re-exported")
out, err, head = sel_after(lambda: sub("pmod.py", CO, "from collections import OrderedDict, deque"), "imp remove, re-exported")
check("IMP5b ...which is a, b and z: the suites that import the file all fail with a name missing", out.split() == ["a", "b", "z"], (out, err))
same_as_old("IMP6", "a name renamed (json → js) is a name removed and one added", lambda: sub("pmod.py", "import json\n", "import json as js\n"), "imp rename")
out, err, _ = sel_after(lambda: sub("pmod.py", "import json\n", "import json\nfrom itertools import chain, islice\n"), "imp add, read in code")
check("IMP7 a name added to an import line and read in code (pu: a suite runs it, tolerating the missing name) reaches that suite, and only it", out.split() == ["a"], (out, err))
same_as_old("IMP9", "a name kept on the line but imported from another module (deque) is a changed binding", lambda: sub("pmod.py", CO, "from collections import Counter, OrderedDict\nfrom queue import deque"), "imp resourced")
same_as_old("D1", "the server.py shape: a name removed from an import line of a file with import-time readers (mod.py registers tools at import)", lambda: sub("mod.py", "from typing import Annotated\n", ""), "imp remove annotated")
# D3: an import edit that is not a pure addition of a name keeps the old selection: two imports of one name swapped, an import moved below other code
same_as_old("D3a", "two imports of the same name swapped (the last one wins)", lambda: sub("qmod.py", "from os.path import join\nfrom posixpath import join\n", "from posixpath import join\nfrom os.path import join\n"), "swap imports")
same_as_old("D3b", "an import moved below module-level code", lambda: sub("qmod.py", "from os.path import join\nfrom posixpath import join\n", "from posixpath import join\nVAL = 1\nfrom os.path import join\n"), "move import")
same_as_old("D3c", "a name imported twice from the same module", lambda: sub("pmod.py", CO, CO + "\nfrom collections import deque"), "imp twice")
# D2: a name taken from another of our modules and used only in an annotation of a postponed file is still needed by the import statement
out, err, _ = sel_after(lambda: sub("tmod.py", "Tag = int", "Tag2 = int"), "annotation-only import renamed in its source")
check("D2 renaming Tag in tmod.py, which imod.py imports and uses only in an annotation (postponed), reaches the suite that imports imod (b): the import fails", out.split() == ["b"], (out, err))
narrows("ANN1", "a name used only in a parameter annotation of a plain def in a postponed file is no read", rm("Iterable"), N1, ["a"], "ann param")
narrows("ANN2", "...a return annotation", rm("Sequence"), N1, ["a"], "ann return")
narrows("ANN3", "...the annotation of a local variable", rm("Mapping"), N1, ["a"], "ann local")
narrows("ANN4", "...a method's parameter annotation", rm("Collection"), N1, ["a"], "ann method")
narrows("ANN5", "an annotation-only constant (ANN2 = str → int)", lambda: sub("pmod.py", "ANN2 = str", "ANN2 = int"), N1, ["a"], "ann constant")
out, err, _ = sel_after(rm("Iterator"), "ann escaped")
check("ANN6 a def whose name is used as a value (z: typing.get_type_hints(pmod.pg)) keeps its annotation names as reads: the suite that does so (z), not a", out.split() == ["z"], (out, err))
out, err, _ = sel_after(rm("Optional"), "ann field")
check("ANN7 a name in a class-level annotation (a field a dataclass or a model reads) stays a read: the suite that uses the class (a)", out.split() == ["a"], (out, err))
out, err, _ = sel_after(lambda: sub("mod.py", "from typing import Iterable\n", ""), "ann runtime")
check("ANN8 a name used in an annotation of a file WITHOUT postponed annotations is a read (the def evaluates it): the suite that calls the def (a) and the text reader", out.split() == ["a", "c"], (out, err))
out, err, _ = sel_after(lambda: sub("pmod.py", "CAP = 5", "CAP = 6"), "ann default")
check("ANN9 a constant a default value reads is a read", out.split() == ["a"], (out, err))
out, err, _ = sel_after(lambda: sub("pmod.py", "SIZE = 8", "SIZE = 9"), "ann decorator")
check("ANN10 a constant a decorator reads is a read", out.split() == ["a"], (out, err))
out, err, _ = sel_after(lambda: sub("pmod.py", "from functools import lru_cache\n", ""), "ann decorator import")
check("ANN11 the import of a name a decorator reads is a read", out.split() == ["a"], (out, err))
out, err, _ = sel_after(lambda: sub("pmod.py", "def pr(x: int) -> Sequence[int]:", "def pr(x: int) -> Sequence[str]:"), "ann signature")
check("ANN12 a change to the def line (an annotation edited) still reaches the suites that call the def", out.split() == ["a"], (out, err))
out, err, _ = sel_after(lambda: sub("pmod.py", "from __future__ import annotations\n", ""), "future import removed")
check("ANN13 postponed annotations turned off takes the file whole (every annotation of it changes meaning)", out.split() == ["a", "b", "z"] and "pmod.py: whole (pmod.py)" in err, (out, err))
out, err, _ = sel_after(lambda: sub("mod.py", "def f", "from __future__ import annotations\ndef f"), "future import added")
check("ANN14 postponed annotations turned ON takes the file whole as well (mod.py: every suite that ran it, so all four)", out == "all" and "mod.py: whole (mod.py)" in err, (out, err))
out, err, _ = sel_after(rm("Hashable"), "annotation of a field of a class inside a function")
check("ANN15 a name in the field annotation of a class defined inside a function is a read (a dataclass there reads it): the suite that calls the function (a)", out.split() == ["a"], (out, err))
out, err, _ = sel_after(rm("Deque"), "registry decorator")
check("ANN16 a def with a decorator that is not a plain wrapper (a registry in the file) keeps its annotation names as reads: every suite that imports the file", out.split() == ["a", "b", "z"], (out, err))
out, err, _ = sel_after(rm("Reversible"), "class used as a value")
check("ANN17 the __init__ annotations of a class used as a value (z: inspect.signature(pmod.PI)) are reads, through the class's name: z", out.split() == ["z"], (out, err))
narrows("ANN18", "a name used only in the __init__ annotations of a class that is only ever called (PN) is no read", rm("Container"), N1, ["a"], "class only called")
git("checkout", "-q", "-B", f"t{len(ran)}", base)
write("docs/broken", "#!/usr/bin/env python3\nthis is ( not python\n")
rm("Iterable")()
head_b = commit("ann param, a script that does not parse")
r = subprocess.run([sys.executable, "-c", "import sys, os; sys.path.insert(0, os.environ['SCENARIO_TESTS']); import suitemap as s; N = s.Names(sys.argv[1]); print(N.blind)", head_b], capture_output=True, text=True, env=ENV, cwd=str(R))
out_b = tool("select", "--map", str(MAP), "--to", head_b).stdout.split()
check("BLIND a script that does not parse makes every def count as reached by it (blind): the removal of Iterable (ANN1) selects a again (c is the new file in the directory it lists)", r.stdout.strip() == "True" and out_b == ["a", "c"], (r.stdout, r.stderr[-400:], out_b))
for v in ("I", "N"):
    r = tool("list", env={f"SUITEMAP_{'IMPORT' if v == 'I' else 'ANNOTATION'}_RULE": "x"})
    check(f"IMP8 a value that is not a rule is an error at once ({v})", r.returncode != 0 and "_RULE" in (r.stderr + r.stdout), (r.returncode, r.stderr[-200:]))
# the escapes the names rule sees: a def used as a value anywhere (an alias, a decorator, an attribute not called, a string, a script with a python shebang) keeps its annotations
git("checkout", "-q", "-B", f"t{len(ran)}", base)
write("tests/w1_scenario.py", "from pmod import pa as alias\nuse = [alias]\n")
write("tests/w2_scenario.py", "import pmod\nreg = {}\nreg['k'] = pmod.pr\n")
write("tests/w3_scenario.py", "names = ['pl']\n")
write("tests/w4_scenario.py", "import pmod\n@pmod.pd\ndef x(): pass\n")
write("bin/runner", "#!/usr/bin/env python3\nimport pmod\nf = pmod.pc\n")
esc_head = commit("escapes")
r = subprocess.run([sys.executable, "-c", "import sys, os; sys.path.insert(0, os.environ['SCENARIO_TESTS']); import suitemap as s; N = s.Names(sys.argv[1]); print(' '.join(sorted(N.escaped & set(sys.argv[2:]))), '|', N.blind)",
                    esc_head, "pa", "pr", "pl", "pd", "pc", "pg", "pq", "pj", "pu", "pm", "pdd"], capture_output=True, text=True, env=ENV, cwd=str(R))
check("ESC1 a def used as a value (alias, attribute, string, decorator, a script's shebang, get_type_hints argument) escapes; one only called does not",
      r.stdout.split("|")[0].split() == ["pa", "pc", "pd", "pg", "pl", "pr"] and r.stdout.split("|")[1].strip() == "False", (r.stdout, r.stderr[-600:]))
git("checkout", "-q", "-B", f"t{len(ran)}", base)
write("tests/w1_scenario.py", "from pmod import pa as alias\nuse = [alias]\n"); rm("Iterable")(); head2 = commit("ann param, escaped by an alias")
out3 = tool("select", "--map", str(MAP), "--to", head2).stdout.split()
check("ESC2 the same removal of Iterable that selected nothing (ANN1) selects a once pa is used as a value (w1: an alias of it; w1 has no measurement and runs anyway)",
      out3 == ["a", "w1"], out3)
# [ahead review a]
# ---- the review of the import and annotation rules (Thu Nov 12th 2026). OLD: both old rules (what the PR before the rules chose).
OLD = {**I1, **N1}
# an import the file gains that does not resolve fails every importer at import; no annotation-only name shows it. imod.py imports Tag from tmod.py and uses it only in an annotation (b runs it).
def tmod_bind(): sub("tmod.py", "Tag = int", "Tag = int\nTagg = int")
out, err, head = sel_after(lambda: sub("imod.py", "from tmod import Tag\n", "from tmod import Tag, Tagg\n"), "name added, missing in its module")
check("IMP10 a name ADDED to an import from one of our modules that does not bind it takes the importing file whole: the suite that imports it (b), as the old rule had it",
      out.split() == ["b"] and "imod.py: whole (imod.py)" in err and old_rule(head, OLD) == ["b"], (out, err, old_rule(head, OLD)))
def add_and_define(): sub("imod.py", "from tmod import Tag\n", "from tmod import Tag, Tagg\n"); tmod_bind()
out, err, head = sel_after(add_and_define, "name added, and bound in its module")
check("IMP11 ...but one the module binds (here in the same change) is a pure addition: nothing is selected (the old rule chose b through Tag)", out == "" and old_rule(head, OLD) == ["b"], (out, err, old_rule(head, OLD)))
out, err, head = sel_after(lambda: sub("imod.py", "from tmod import Tag\n", "from tmod import Tagg\n"), "name renamed to a missing one")
check("IMP12 a name renamed to one the module does not bind (not a pure addition) takes the file whole too: b", out.split() == ["b"] and "imod.py: whole (imod.py)" in err and old_rule(head, OLD) == ["b"], (out, err, old_rule(head, OLD)))
out, err, head = sel_after(lambda: sub("qmod.py", "from os.path import join\n", "from os.path import join, split\n"), "name added from the stdlib")
check("IMP13 a name added from the stdlib or an installed package cannot be looked up: it keeps the narrowing (a pure addition, nothing selected; the old rule chose a through join)", out == "" and old_rule(head, I1) == ["a"], (out, err, old_rule(head, I1)))
# the cases that cannot be a suite's measured file here (a package, a star import, import a.b): py_change on two commits, with the new files marked as run by b
def whole_of(a, b, path, ran=(), env=None):
    code = ("import sys, os, json; sys.path.insert(0, os.environ['SCENARIO_TESTS']); import suitemap as s; a, b, p, mp = sys.argv[1:5]; S = json.load(open(mp))['suites']\n"
            "for r in sys.argv[5:]: S['b']['py'][r] = ['']\n"
            "print(json.dumps(sorted(s.py_change((s.Names(a), s.Names(b)), S, a, b, p, p)[3])))")
    def run():
        r = subprocess.run([sys.executable, "-c", code, a, b, path, str(MAP), *ran], capture_output=True, text=True, env={**ENV, **(env or {})}, cwd=str(R))
        return json.loads(r.stdout) if r.returncode == 0 and r.stdout.strip() else (r.stdout, r.stderr[-600:])
    return memoized(code, (a, b, path, tuple(ran), map_bytes(MAP)), run, env=env, rev=(a, b))
git("checkout", "-q", "-B", f"t{len(ran)}", base)
write("rp/__init__.py", ""); write("rp/b.py", "T = int\nimport collections\n")
write("rp/a.py", "from __future__ import annotations\nfrom .b import T\n\ndef g(x: T):\n    return x\n")
pkg_base = commit("a package with a relative import")
RAN = ("rp/a.py", "rp/b.py", "rp/__init__.py")
def rp(old, new, extra=None):
    git("checkout", "-q", "-B", f"t{len(ran)}", pkg_base); sub("rp/a.py", old, new)
    if extra: extra()
    return whole_of(pkg_base, commit("relative import edit"), "rp/a.py", RAN)
check("IMP14 a relative import added for a name the module binds (T2 here) narrows; one for a name it does not bind takes the file whole",
      rp("from .b import T\n", "from .b import T, T2\n", lambda: sub("rp/b.py", "T = int\n", "T = int\nT2 = int\n")) == [] and rp("from .b import T\n", "from .b import T, U\n") == ["rp/a.py"],
      (rp("from .b import T\n", "from .b import T, T2\n", lambda: sub("rp/b.py", "T = int\n", "T = int\nT2 = int\n")), rp("from .b import T\n", "from .b import T, U\n")))
check("IMP15 a name that is a module below the package (from . import b), or one the module itself imports (collections in rp/b.py), is bound; a module that is not there is not",
      rp("from .b import T\n", "from .b import T\nfrom . import b\n") == [] and rp("from .b import T\n", "from .b import T, collections\n") == []
      and rp("from .b import T\n", "from .b import T\nfrom . import nothing\n") == ["rp/a.py"] and rp("from .b import T\n", "from .nothing import T\n") == ["rp/a.py"])
check("IMP16 a star import added is unchecked (the names it brings are not on the line): the file whole, from a module of ours or from a library",
      rp("from .b import T\n", "from .b import T\nfrom .b import *\n") == ["rp/a.py"] and rp("from .b import T\n", "from .b import T\nfrom os.path import *\n") == ["rp/a.py"])
check("IMP17 `import a.b` added: a missing module of ours takes the file whole; a module of ours that is there and a stdlib module keep the narrowing (a package that is neither the stdlib's nor installed: IMP22)",
      rp("from .b import T\n", "from .b import T\nimport rp.nothing\n") == ["rp/a.py"] and rp("from .b import T\n", "from .b import T\nimport rp.b\n") == []
      and rp("from .b import T\n", "from .b import T\nimport os.path\n") == [] and rp("from .b import T\n", "from .b import T\nimport xml.etree.ElementTree\n") == [])
check("IMP18 a module whose names are not all known (a star import in it) does not vouch for a name: the file whole",
      rp("from .b import T\n", "from .b import T, V\n", lambda: sub("rp/b.py", "import collections\n", "from os.path import *\n")) == ["rp/a.py"])
rp("from .b import T\n", "from .b import T, U\n")
check("IMP19 under the old import rule (I1) that unresolved addition is no whole-file case: the rule is the new one, switching it off brings the old selection back",
      whole_of(pkg_base, git("rev-parse", "HEAD").strip(), "rp/a.py", RAN, I1) == [])
# the third round: an added library name that cannot resolve is invisible to a suite that reads nothing of it (a postponed file, an annotation-only name), and the PR goes green with every
# importer broken. A stdlib module must have the name (an attribute or a submodule); a top-level package that is neither the stdlib's nor installed, and a stdlib module that does something at import, are unchecked.
def rl(new, env=None):
    git("checkout", "-q", "-B", f"t{len(ran)}", pkg_base); sub("rp/a.py", "from .b import T\n", "from .b import T\n" + new)
    return whole_of(pkg_base, commit("library import edit"), "rp/a.py", RAN, env)
W = ["rp/a.py"]
check("IMP22 an added name the stdlib module does not have (`from typing import Annoted`, `from os import path, nonexistent`) takes the file whole; one it has (Any, path, a submodule such as ElementTree) keeps the narrowing",
      rl("from typing import Annoted\n") == W and rl("from os import path, nonexistent\n") == W and rl("from typing import Any\n") == [] and rl("from os import path\n") == []
      and rl("from xml.etree import ElementTree\n") == [] and rl("from collections.abc import Iterable, Nonesuch\n") == W,
      [rl("from typing import Annoted\n"), rl("from os import path, nonexistent\n"), rl("from xml.etree import ElementTree\n")])
check("IMP23 a top-level package that is neither the stdlib's nor installed (`from nopkg import x`, `import nopkg`, `import nopkg.sub`, `from nopkg.sub import x`) takes the file whole, and so does a submodule of the stdlib that is not there (`import os.nothing`)",
      rl("from nopkg import x\n") == W and rl("import nopkg.sub\n") == W and rl("import nopkg\n") == W and rl("from nopkg.sub import x\n") == W and rl("import os.nothing\n") == W)
check("IMP24 a stdlib module that does something at import (antigravity opens a browser, tkinter loads a toolkit) is never imported: the file whole; and under the old import rule (I1) none of these is whole",
      rl("from antigravity import geohash\n") == W and rl("from tkinter import Tk\n") == W
      and rl("from typing import Annoted\n", I1) == [] and rl("import nopkg\n", I1) == [])
# the fourth round: a bare `import X` of a stdlib module that is not on this platform (msvcrt on Linux) fails at import like the `from` form, and a __main__ below a package
# runs a program when imported. The fixtures are on PYTHONPATH, ahead of the stdlib, in the suite's own scratch folder: fx_exit/colorsys.py exits at import, fx_main/colorsys/__main__.py leaves a marker
FX_EXIT, FX_MAIN, MARK_MAIN = T / "fx_exit", T / "fx_main", T / "main_ran"
FX_EXIT.mkdir(); (FX_EXIT / "colorsys.py").write_text("raise SystemExit(3)\n")
(FX_MAIN / "colorsys").mkdir(parents=True); (FX_MAIN / "colorsys" / "__init__.py").write_text("")
(FX_MAIN / "colorsys" / "__main__.py").write_text(f"import pathlib\npathlib.Path({str(MARK_MAIN)!r}).write_text('ran')\n")
check("IMP25 a bare `import msvcrt`, `import winreg` (stdlib modules the CI platform does not have) take the file whole, like `from msvcrt import getch`; `import os`, `import json` and `import collections.abc` keep the narrowing",
      rl("import msvcrt\n") == W and rl("import winreg\n") == W and rl("from msvcrt import getch\n") == W
      and rl("import os\n") == [] and rl("import json\n") == [] and rl("import collections.abc\n") == [],
      [rl("import msvcrt\n"), rl("import winreg\n"), rl("import os\n"), rl("import json\n")])
check("IMP26 ...a bare import of a stdlib module that does something at import (tkinter, antigravity) is unchecked too, and under the old import rule (I1) none of these is whole",
      rl("import tkinter\n") == W and rl("import antigravity\n") == W and rl("import msvcrt\n", I1) == [] and rl("import tkinter\n", I1) == [])
fx = {"PYTHONPATH": str(FX_EXIT)}
check("IMP27 a probe that exits at import (SystemExit, not an Exception) is no crash of the selector and no proof that the name is there: the file whole; a bare import only looks the module up and keeps the narrowing",
      rl("from colorsys import rgb_to_hls\n", fx) == W and rl("import colorsys.nothing\n", fx) == W and rl("import colorsys\n", fx) == [],
      [rl("from colorsys import rgb_to_hls\n", fx), rl("import colorsys.nothing\n", fx), rl("import colorsys\n", fx)])
fx = {"PYTHONPATH": str(FX_MAIN)}
check("IMP28 a __main__ below a stdlib package (`import unittest.__main__` would run unittest, `import venv.__main__` would make a directory) is never imported: the file whole, and the program does not run",
      rl("import colorsys.__main__\n", fx) == W and rl("from colorsys.__main__ import x\n", fx) == W and rl("from colorsys import __main__\n", fx) == W
      and rl("import unittest.__main__\n") == W and rl("import venv.__main__\n") == W and not MARK_MAIN.exists() and not (R / "venv.__main__").exists(),
      [rl("import colorsys.__main__\n", fx), MARK_MAIN.exists(), (R / "venv.__main__").exists()])
# the second round of the review: names that fail at runtime are no binding, two `as` imports of one local, a plain statement beside an import
def pc_of(a, b, path, ran=(), env=None):
    """the whole py_change result for one file, as sorted strings: (fns, bound, own, whole)"""
    code = ("import sys, os, json; sys.path.insert(0, os.environ['SCENARIO_TESTS']); import suitemap as s; a, b, p, mp = sys.argv[1:5]; S = json.load(open(mp))['suites']\n"
            "for r in sys.argv[5:]: S['b']['py'][r] = ['']\n"
            "print(json.dumps([sorted(map(str, x)) for x in s.py_change((s.Names(a), s.Names(b)), S, a, b, p, p)[:4]]))")
    def run():
        r = subprocess.run([sys.executable, "-c", code, a, b, path, str(MAP), *ran], capture_output=True, text=True, env={**ENV, **(env or {})}, cwd=str(R))
        return json.loads(r.stdout) if r.returncode == 0 and r.stdout.strip() else (r.stdout, r.stderr[-600:])
    return memoized(code, (a, b, path, tuple(ran), map_bytes(MAP)), run, env=env, rev=(a, b))
RQ = ("rq/__init__.py", "rq/src.py", "rq/imp.py", "rq/c.py", "rq/d.py")
git("checkout", "-q", "-B", f"t{len(ran)}", base)
write("rq/__init__.py", ""); write("rq/src.py", "Tag = int\n")
write("rq/imp.py", "from __future__ import annotations\nfrom .src import Tag\n\ndef g(x: Tag):\n    return x\n")
write("rq/c.py", "import os; os = 1\n"); write("rq/d.py", "from .src import Tag; Tag = Tag + 1\n")
rq_base = commit("a package for the second review round")
def rq(src_text, old="from .src import Tag\n", new="from .src import Tag, Tagg\n", env=None):
    git("checkout", "-q", "-B", f"t{len(ran)}", rq_base); write("rq/src.py", src_text); sub("rq/imp.py", old, new)
    return pc_of(rq_base, commit("import edit"), "rq/imp.py", RQ, env)
chk = lambda r: r[3] if isinstance(r, list) else r
narrowed = lambda r: isinstance(r, list) and r[3] == [] and r[1] == ["('rq.imp', 'Tagg')"]   # only the added name is bound, the file is not whole
check("IMP20 a name the source module only declares fails at import and is no binding: a bare annotation, a name under `if TYPE_CHECKING:` and a deleted name all take the file whole; a real one narrows (binds only the added name)",
      chk(rq("Tag = int\nTagg: int\n")) == ["rq/imp.py"] and chk(rq("from typing import TYPE_CHECKING\nTag = int\nif TYPE_CHECKING:\n    Tagg = int\n")) == ["rq/imp.py"]
      and chk(rq("Tag = int\nTagg = 1\ndel Tagg\n")) == ["rq/imp.py"] and narrowed(rq("Tag = int\nTagg = int\n")),
      [rq("Tag = int\nTagg: int\n"), rq("Tag = int\nTagg = 1\ndel Tagg\n"), rq("Tag = int\nTagg = int\n")])
check("IMP21 ...and a name bound in the else branch of `if TYPE_CHECKING:`, or by a bare annotation that also has a value, is bound (narrows); under the old import rule (I1) none of them is whole",
      narrowed(rq("import typing\nTag = int\nif typing.TYPE_CHECKING:\n    pass\nelse:\n    Tagg = int\n")) and narrowed(rq("Tag = int\nTagg: int = 1\n"))
      and chk(rq("Tag = int\nTagg: int\n", env=I1)) == [] and chk(rq("Tag = int\nTagg = 1\ndel Tagg\n", env=I1)) == [])
# a plain statement on the same line as an import that rebinds an imported name is changed on its own
def line_edit(path, old, new, env=None):
    git("checkout", "-q", "-B", f"t{len(ran)}", rq_base); sub(path, old, new)
    return pc_of(rq_base, commit("line edit"), path, RQ, env)
r_new, r_old = line_edit("rq/c.py", "os = 1", "os = 2"), line_edit("rq/c.py", "os = 1", "os = 2", I1)
check("MS3 `import os; os = 1` to `os = 2` binds os (the plain statement is no import: it is not narrowed to the names the import added); same as the old rule",
      r_new[1] != [] and r_new == r_old, (r_new, r_old))
r_new, r_old = line_edit("rq/d.py", "Tag + 1", "Tag + 2"), line_edit("rq/d.py", "Tag + 1", "Tag + 2", I1)
check("MS4 `from .src import Tag; Tag = Tag + 1` to `Tag + 2` binds Tag (and reads src, which is not a change of its own); same as the old rule",
      r_new[1] != [] and r_new == r_old, (r_new, r_old))
# several statements on one line (import os; QX = 1, qmod.py): the second is a changed statement too, and the unchanged import binds nothing
out, err, head = sel_after(lambda: sub("qmod.py", "import os; QX = 1", "import os; QX = 2"), "two statements on one line")
check("MS1 the value changed on a line that also holds an import (`import os; QX = 1`) reaches the code that reads it: a (qx)", out.split() == ["a"], (out, err))
out, err, head = sel_after(lambda: sub("qmod.py", "import os; QX = 1", "import os, re; QX = 1"), "two statements on one line, an import added")
check("MS2 ...and an import edited on that line takes the other statement with it (the line changed): a, as the old rule had it, never nothing", out.split() == ["a"] and old_rule(head, I1) == ["a"], (out, err, old_rule(head, I1)))
# a .py file that does not parse: reach() reads the imports of every file
out, err, _ = sel_after(lambda: (write("cfgmod.py", "def configure(v:\n"), sub("mod.py", "LIMIT = 3", "LIMIT = 4")), "a file that does not parse, and a constant")
r = tool("select", "--map", str(MAP), "--to", git("rev-parse", "HEAD").strip())
check("UNP1 a .py file that does not parse (cfgmod.py, which suite b ran) does not stop the selection with an error, and is taken whole (every suite here: b ran it, a and c read mod.py)",
      r.returncode == 0 and "Traceback" not in r.stderr and r.stdout.split() in (["a", "b", "c"], ["all"]), (r.returncode, r.stdout, r.stderr[-500:]))
# a name escapes through a rename chain across files, and a uv shebang is a script too
git("checkout", "-q", "-B", f"t{len(ran)}", base)
write("tests/w1_scenario.py", "from pmod import pr as h\n")
write("tests/w2_scenario.py", "import typing\nfrom w1_scenario import h\ntyping.get_type_hints(h)\n")
chain_head = commit("rename chain")
def escaped(rev, names, shebang=None):
    r = subprocess.run([sys.executable, "-c", "import sys, os; sys.path.insert(0, os.environ['SCENARIO_TESTS']); import suitemap as s; N = s.Names(sys.argv[1]); print(' '.join(sorted(N.escaped & set(sys.argv[2:]))), '|', N.blind)",
                        rev, *names], capture_output=True, text=True, env=ENV, cwd=str(R))
    return r.stdout.split("|")[0].split(), r.stdout.split("|")[-1].strip(), r.stderr[-400:]
check("ESC3 a def re-exported under another name (w1: `from pmod import pr as h`) and used as a value in another file (w2: get_type_hints(h)) escapes with it: h and pr",
      escaped(chain_head, ["h", "pr", "pl"])[:2] == (["h", "pr"], "False"), escaped(chain_head, ["h", "pr", "pl"]))
git("checkout", "-q", "-B", f"t{len(ran)}", base)
write("tests/w1_scenario.py", "from pmod import pr as h\n")
write("tests/w2_scenario.py", "import typing\nfrom w1_scenario import h\ntyping.get_type_hints(h)\n"); rm("Sequence")()
out3 = tool("select", "--map", str(MAP), "--to", commit("return annotation of pr, escaped through a rename chain")).stdout.split()
check("ESC4 so removing Sequence (the return annotation of pr, ANN2: nothing) now selects a, the suite that calls pr (w1 and w2 have no measurement and run anyway)", out3 == ["a", "w1", "w2"], out3)
git("checkout", "-q", "-B", f"t{len(ran)}", base)
write("bin/uvrunner", "#!/usr/bin/env -S uv run --script\nimport pmod\nf = pmod.pq\n")
uv_head = commit("a uv script")
check("UV1 a script with a `uv run` shebang counts as a use of a def as a value: pq escapes, and the scripts were listed (not blind)", escaped(uv_head, ["pq", "pj"])[:2] == (["pq"], "False"), escaped(uv_head, ["pq", "pj"]))
write("bin/uvbroken", "#!/usr/bin/env -S uv run --script\nthis is ( not python\n")
uvb_head = commit("a uv script that does not parse")
check("UV2 ...and one that does not parse stays blind (any def may be reached)", escaped(uvb_head, ["pq"])[1] == "True", escaped(uvb_head, ["pq"]))
# two `as` imports of one local name: every source name escapes with it
git("checkout", "-q", "-B", f"t{len(ran)}", base)
write("tests/w1_scenario.py", "try:\n    from pmod import pr as h\nexcept ImportError:\n    from pmod import pl as h\n")
write("tests/w2_scenario.py", "import typing\nfrom w1_scenario import h\ntyping.get_type_hints(h)\n")
tr_head = commit("a try/except fallback import of one local")
check("ESC5 two `from … import x as h` for one local (a try/except ImportError fallback) both escape when h is used as a value: pr and pl, not only the last", escaped(tr_head, ["h", "pr", "pl"])[:2] == (["h", "pl", "pr"], "False"), escaped(tr_head, ["h", "pr", "pl"]))
write("tests/w1_scenario.py", "from pmod import pr as h\nfrom pmod import pl as h\n")
tl_head = commit("two lines import one local")
check("ESC6 ...and so do two plain lines of one file", escaped(tl_head, ["h", "pr", "pl"])[:2] == (["h", "pl", "pr"], "False"), escaped(tl_head, ["h", "pr", "pl"]))
# the __init__, __call__ and __new__ annotations wait under the CLASS's name; the method itself reaches typing.get_type_hints too: a method name used as a value
# anywhere (an attribute read that is not called) escapes every class-keyed name. cp/m.py: `T = int`, C.__init__(self, x: T), in a postponed file.
def class_read(script, env=None, extra=None):
    """True when the name T of cp/m.py is a read of the module (not a dropped annotation) once `script` (the text of tests/w5_scenario.py, or None) is in the checkout"""
    git("checkout", "-q", "-B", f"t{len(ran)}", base)
    write("cp/__init__.py", ""); write("cp/m.py", "from __future__ import annotations\nT = int\n\n\nclass C:\n    def __init__(self, x: T):\n        self.x = x\n\n    def __call__(self, y: T):\n        return y\n")
    if script is not None: write("tests/w5_scenario.py", script)
    rev = commit("class-keyed escape")
    r = subprocess.run([sys.executable, "-c", "import sys, os; sys.path.insert(0, os.environ['SCENARIO_TESTS']); import suitemap as s; N = s.Names(sys.argv[1]); m = N.files['cp/m.py']; print(any(('cp.m', 'T') in ks for ks in m.refs.values()))", rev],
                       capture_output=True, text=True, env={**ENV, **(env or {})}, cwd=str(R))
    return r.stdout.strip() == "True" if r.returncode == 0 else (r.stdout, r.stderr[-400:])
HINTS = "import typing\nimport cp.m\n"
check("ESC7 a class's __init__ annotations are no read while the class is only called (C(1)): T is dropped; get_type_hints(C(1).__init__), get_type_hints(OBJ.__call__), a class decorator doing get_type_hints(cls.__init__) and an __init_subclass__ doing it make the class-keyed names escape: T is a read",
      class_read(HINTS + "c = cp.m.C(1)\n") is False
      and class_read(HINTS + "typing.get_type_hints(cp.m.C(1).__init__)\n") is True
      and class_read(HINTS + "OBJ = cp.m.C(1)\ntyping.get_type_hints(OBJ.__call__)\n") is True
      and class_read(HINTS + "def deco(cls):\n    typing.get_type_hints(cls.__init__)\n    return cls\n") is True
      and class_read(HINTS + "class Base:\n    def __init_subclass__(cls, **kw):\n        typing.get_type_hints(cls.__init__)\n"
                     "class Sub(Base):\n    pass\n") is True,
      [class_read(HINTS + "c = cp.m.C(1)\n"), class_read(HINTS + "typing.get_type_hints(cp.m.C(1).__init__)\n"), class_read(HINTS + "OBJ = cp.m.C(1)\ntyping.get_type_hints(OBJ.__call__)\n"),
       class_read(HINTS + "def deco(cls):\n    typing.get_type_hints(cls.__init__)\n    return cls\n")])
check("ESC9 a method name that getattr (or inspect.getattr_static) is asked for with a string makes the class-keyed names escape (getattr(C(1), '__init__')); any other name asked for does not",
      class_read(HINTS + "typing.get_type_hints(getattr(cp.m.C(1), '__init__'))\n") is True
      and class_read("import inspect\n" + HINTS + "inspect.getattr_static(cp.m.C(1), '__call__')\n") is True
      and class_read(HINTS + "getattr(cp.m.C(1), 'x')\n") is False)
check("ESC10 a super().__init__(...) call is a call of the method, not a read of it: a class of its own calling it makes nothing escape (T is dropped)",
      class_read(HINTS + "class K:\n    def __init__(self, a):\n        super().__init__()\n\nk = K(1)\nc = cp.m.C(1)\n") is False)
check("ESC8 ...and under the old annotation rule (N1) the name is a read whatever the script does", class_read(HINTS + "c = cp.m.C(1)\n", N1) is True)
out, err, _ = sel_after(lambda: sub("mod.py", "return self.size", "return self.size * 1"), "method body")
check("a method body reaches the suites that ran the method", out.split() == ["a", "c"], (out, err))
out, err, _ = sel_after(lambda: sub("mod.py", "    size = 2", "    size = 3"), "class body")
check("a class body change reaches what uses the class (a) and what its methods run (K.m reads .size)", out.split() == ["a", "c"], (out, err))
out, err, _ = sel_after(lambda: sub("mod.py", "    size = 2", "    size = 2\n    other = 3"), "class body, a new attribute", env={"SUITEMAP_CLASS_RULE": "C1"})
check("a class body change under the old class rule (C1) reaches what uses the class (a) whatever the attribute", out.split() == ["a", "c"], (out, err))
out, err, _ = sel_after(lambda: sub("mod.py", "    size = 2", "    size = 2\n    other = 3"), "class body, a new attribute")
check("a new literal attribute that nothing reads (class rule C2) reaches no suite by code: a ran K.m, which does not read .other (only the text reader)", out.split() == ["c"], (out, err))
out, err, _ = sel_after(lambda: sub("data.txt", "one", "two"), "data")
check("a data file reaches the suites that opened it", out.split() == ["a"], (out, err))
# a suite that runs other suites as its checks (INNER: scratch runs rename, server_wraps, lead, migration) is selected with them
git("checkout", "-q", "-B", f"t{len(ran)}", base); sub("data.txt", "one", "two"); inner_head = commit("data for inner")
r = subprocess.run([sys.executable, "-c", "import sys, os; sys.path.insert(0, os.environ['SCENARIO_TESTS']); import suitemap as s; s.INNER = {'z': ('a',)}; "
                    "m = s.load_map(sys.argv[1]); sel, why = s.selection(m, m['commit'], sys.argv[2]); print(' '.join(sorted(sel)))", str(MAP), inner_head],
                   capture_output=True, text=True, env=ENV, cwd=str(R))
check("a suite that runs another suite (INNER) is chosen when its inner suite is: z runs a, a opened the data file", r.stdout.split() == ["a", "z"], (r.stdout, r.stderr[-600:]))
real = (pathlib.Path(SCR) / "scratch_scenario.py").read_text(encoding="utf-8")
named = set(re.findall(r'for name in \(([^)]*)\)', real)[0].replace('"', '').replace(" ", "").split(",")) | {"migration"}
check("INNER's scratch lists exactly the suites scratch_scenario.py runs (its real-suite loop and the migration suite)", set(smod.INNER.get("scratch", ())) == named,
      (smod.INNER, named))
out, err, _ = sel_after(lambda: sub("helper.sh", "helped", "helped!"), "script")
check("a shell script reaches the suites that ran it", out.split() == ["b"], (out, err))
out, err, _ = sel_after(lambda: sub("README.md", "docs", "more docs"), "docs")
check("a doc no suite touches reaches no suite (an empty line)", out == "" and "no suite touches it" in err, (out, err))
out, err, _ = sel_after(lambda: write("docs/new.md", "new\n"), "new doc")
check("a new file in a directory a suite lists reaches that suite (c lists docs/)", out.split() == ["c"], (out, err))
out, err, _ = sel_after(lambda: write("notes/x.md", "x\n"), "new dir")
check("a new file in a directory no measured suite lists: every suite (it may be looked up by a name nobody tried)",
      out == "all" and "no measured suite lists (notes/)" in err, (out, err))
out, err, _ = sel_after(lambda: git("mv", "data.txt", "data2.txt"), "renamed data")
check("a renamed data file: the suites that touched the old path (a) and those that listed either directory (a, b, z)", out.split() == ["a", "b", "z"], (out, err))
out, err, _ = sel_after(lambda: git("rm", "-q", "cfgmod.py"), "deleted module")
check("a deleted module reaches every suite that ran it", out.split() == ["a", "b", "z"], (out, err))
out, err, _ = sel_after(lambda: git("mv", "cfgmod.py", "cfgmod2.py"), "renamed module")
check("a renamed module reaches every suite that ran it under its old name", out.split() == ["a", "b", "z"], (out, err))
out, err, _ = sel_after(lambda: sub("x.py.lock", "lock", "lock2"), "lock")
check("a script's lock reaches no suite (the lock step checks it)", out == "", (out, err))
out, err, _ = sel_after(lambda: sub("tests/b_scenario.py", 'mod.g() == "g"', 'mod.g() == "g" and True'), "suite")
check("a suite's own file runs that suite", out.split() == ["b"], (out, err))
out, err, _ = sel_after(lambda: write("tests/d_scenario.py", "print('d')\n"), "new suite")
check("a new suite runs (it has no measurement yet)", out.split() == ["d"], (out, err))
out, err, _ = sel_after(lambda: write("newmod.py", "def x(): return 1\n"), "new module")
check("a new module no suite imports reaches no suite by itself", out == "", (out, err))
# a suite that globs a directory (reads every .py file of it as text) reads a file added to it, which no earlier measurement could name
_root_py = [p for p in git("ls-tree", "--name-only", base).split() if p.endswith(".py")]
def glob_map(name, whole):
    g = json.loads(MAP.read_text()); g["suites"]["z"]["whole"] = whole; (T / name).write_text(json.dumps(g)); return T / name
def sel_with(mp, edit, msg, frm=base):
    git("checkout", "-q", "-B", f"t{len(ran)}", frm); edit(); head = commit(msg)
    r = tool("select", "--map", str(mp), "--to", head); return r.stdout.strip(), r.stderr
def ls_py(*args): return [p for p in git("ls-tree", "--name-only", *args).split() if p.endswith(".py")]
_tests_py, _all_py = ls_py(base, "tests/"), ls_py("-r", base)   # the .py files of the nested directory tests/, and of the whole checkout
out, err = sel_with(glob_map("glob_all.json", _root_py), lambda: write("newmod.py", "def x(): return 1\n"), "new module, a globbing reader")
check("a new .py file reaches the suite that read every .py file of its directory as text (z globs the checkout)", out == "z" and "→ 1 suite(s)" in err, (out, err))
out, err = sel_with(glob_map("glob_most.json", _root_py[1:]), lambda: write("newmod.py", "def x(): return 1\n"), "new module, a partial reader")
check("...but not a suite that read all but one of them (it names its files, it does not glob)", out == "", (out, err))
out, err = sel_with(glob_map("glob_all2.json", _root_py), lambda: write("docs/extra.md", "x\n"), "new doc, a globbing reader")
check("...nor for a file that is not Python: the listers of the directory are the rule there (c lists docs/)", out == "c", (out, err))
# a nested directory (the listing of `tests/`, not of the top), which is the case the rule is for (service/)
out, err = sel_with(glob_map("glob_tests.json", _tests_py), lambda: write("tests/extra_mod.py", "def x(): return 1\n"), "new module in a nested directory")
check("a new .py file in a nested directory reaches the suite that read every .py file of that directory (z globs tests/)", out == "z" and "→ 1 suite(s)" in err, (out, err))
out, err = sel_with(glob_map("glob_tests_most.json", _tests_py[1:]), lambda: write("tests/extra_mod.py", "def x(): return 1\n"), "new module in a nested directory, a partial reader")
check("...but not a suite that read all but one .py file of it", out == "", (out, err))
out, err = sel_with(glob_map("glob_root_only.json", _root_py), lambda: write("tests/extra_mod.py", "def x(): return 1\n"), "new module in a nested directory, a reader of the top only")
check("...nor one that read the .py files of the top only (not those of tests/)", out == "", (out, err))
# a suite's own file, or a *_check.py, is read by the suites that scan tests/ too (z reads them whole), not by its own suite alone
for what, edit, want in (("an edited suite", lambda: sub("tests/b_scenario.py", 'mod.g() == "g"', 'mod.g() == "g" and True'), ["b", "z"]),
                         ("an added suite", lambda: write("tests/d_scenario.py", "print('d')\n"), ["d", "z"]),
                         ("an added manual check", lambda: write("tests/e_check.py", "print('e')\n"), ["z"])):
    out, err = sel_with(glob_map("glob_suites.json", _tests_py), edit, f"{what}, a globbing reader")
    check(f"{what} under tests/ runs the suite that read every .py file of tests/ (z)", out.split() == want, (out, err))
# a suite that globs *_scenario.py alone reads no other file of tests/, and still has to read an added suite file
_suite_files = [p for p in _tests_py if p.endswith("_scenario.py")]
for what, whole, want in (("read every suite file", _suite_files, ["d", "z"]), ("named one suite file", _suite_files[:1], ["d"])):
    out, err = sel_with(glob_map("glob_suite_files.json", whole), lambda: write("tests/d_scenario.py", "print('d')\n"), f"an added suite, z {what}")
    check(f"an added suite, where z {what}: {want}", out.split() == want, (out, err))
out, err = sel_with(glob_map("glob_tests_rename.json", _tests_py), lambda: git("mv", "tmod.py", "tests/tmod_moved.py"), "module moved to a nested directory")
check("a rename's new path in a nested directory is chosen like an added one (z globs tests/; tmod.py was no file of it)", "z" in out.split(), (out, err))
out, err = sel_with(glob_map("glob_modify.json", [p for p in _root_py if p != "tmod.py"]), lambda: sub("tmod.py", "Tag = int", "Tag = int  # a note"), "edit of a module")
check("a modified .py file is not chosen by the siblings that were read (z read every .py file of the top but this one)", "z" not in out.split(), (out, err))
# a directory that held no .py file (docs/, a folder of notes): the suites that read every .py file of the checkout, and the suites that listed it (c lists docs/)
out, err = sel_with(glob_map("glob_checkout.json", _all_py), lambda: write("docs/extra.py", "def x(): return 1\n"), "new module in a folder of docs")
check("a new .py file in a directory that held none reaches the suite that read every .py file of the checkout (z) and the suite that listed it (c)", out.split() == ["c", "z"], (out, err))
out, err = sel_with(glob_map("glob_checkout_most.json", _all_py[1:]), lambda: write("docs/extra.py", "def x(): return 1\n"), "new module in a folder of docs, a partial reader")
check("...but not a suite that read all but one of them (only its lister, c)", out.split() == ["c"], (out, err))
out, err = sel_with(glob_map("glob_root_only2.json", _root_py), lambda: write("docs/extra.py", "def x(): return 1\n"), "new module in a folder of docs, a reader of the top only")
check("...nor one that read the .py files of the top only (the whole checkout is the set, not its top)", out.split() == ["c"], (out, err))
# a checkout with folders that hold no .py (client/hooks/, stackshot/web/tools/text/) and one folder that holds a subfolder with a .py file (pkg/)
git("checkout", "-q", "-B", "fx", base)
write("client/hooks/README.md", "hooks\n"); write("stackshot/web/tools/text/update.md", "text\n"); write("pkg/a.py", "A = 1\n"); write("pkg/sub/b.py", "B = 1\n")
_fx = commit("folders with no .py file, and a folder with a subfolder")
def fx_map(name, whole, dirs):
    g = json.loads(MAP.read_text()); g["commit"] = _fx; z = g["suites"]["z"]; z["whole"] = whole; z["dirs"] = sorted(set(z.get("dirs", [])) | set(dirs)); (T / name).write_text(json.dumps(g)); return T / name
for _d, _n in (("client/hooks", "newhook"), ("stackshot/web/tools/text", "newmod")):
    out, err = sel_with(fx_map(f"fx_{_n}.json", _root_py, [_d]), lambda: write(f"{_d}/{_n}.py", "MSG = 1\n"), f"new module in {_d}", frm=_fx)
    check(f"a new .py file in {_d}/ (no .py there) reaches the suite that listed it and reads the .py files of only a part of the checkout (z)", out.split() == ["z"], (out, err))
out, err = sel_with(fx_map("fx_pkg.json", ["pkg/a.py"], ["pkg"]), lambda: write("pkg/new.py", "N = 1\n"), "new module in a folder with a subfolder", frm=_fx)
check("a new .py file in a nested folder reaches the suite that read every .py file of that folder, not those of its subfolders (z reads pkg/a.py, not pkg/sub/b.py)", out.split() == ["z"], (out, err))
# the top of a checkout that holds no .py file (the map's commit is one without them): every suite, a new root .py is rare and any glob of the root may read it
git("checkout", "-q", "-B", "nopy", base); git("rm", "-q", *_root_py); _nopy = commit("a checkout with no .py file at the top")
_g = json.loads(MAP.read_text()); _g["commit"] = _nopy; _g["suites"]["z"]["whole"] = ls_py("-r", _nopy); (T / "glob_nopy.json").write_text(json.dumps(_g))
out, err = sel_with(T / "glob_nopy.json", lambda: write("newroot.py", "def x(): return 1\n"), "new module at the top of a checkout with none", frm=_nopy)
check("a new .py file at a top that held none reaches every suite", out == "all" and "every glob of the root" in err, (out, err))
# `globs`: the folders a suite read in full, as judged when its reads were traced. Reads that `measure --prev` kept lack a file added since by a change that reached no reader
# (a new suite, a new *_check.py), so they no longer cover the folder as the map's commit holds it: the suite is chosen by what it read in full when it was traced
def kept(name, whole, globs):
    g = json.loads(MAP.read_text()); z = g["suites"]["z"]; z["whole"] = whole; z["globs"] = globs; (T / name).write_text(json.dumps(g)); return T / name
_helper = lambda: write("tests/extra_mod.py", "def x(): return 1\n")
out, err = sel_with(kept("kept_tests.json", _tests_py[1:], ["tests"]), _helper, "new module, a reader whose kept reads lack a file")
check("a new .py file reaches the suite whose `globs` name its folder, though its kept reads lack a file the folder holds now (z)", out == "z" and "→ 1 suite(s)" in err, (out, err))
out, err = sel_with(kept("kept_other.json", _tests_py[1:], [""]), _helper, "new module, a reader that globbed another folder")
check("...not one whose `globs` name another folder only", out == "", (out, err))
out, err = sel_with(kept("kept_top.json", _root_py[1:], [""]), lambda: write("newmod.py", "def x(): return 1\n"), "new module at the top, a reader whose kept reads lack a file")
check("...and the top is \"\" in `globs` (z)", out == "z", (out, err))
out, err = sel_with(kept("kept_modify.json", [], ["", "tests", "*"]), lambda: sub("tmod.py", "Tag = int", "Tag = int  # a note"), "edit of a module, a globbing reader")
check("`globs` choose nothing for a modified file: only a new one", "z" not in out.split(), (out, err))
_doc = lambda: write("docs/extra.py", "def x(): return 1\n")
out, err = sel_with(kept("kept_checkout.json", _all_py[1:], ["", "tests", "*"]), _doc, "new module in a folder of docs, a reader of the checkout whose kept reads lack a file")
check("a new .py file in a directory that held none reaches the suite whose `globs` say it read every .py file of the checkout, \"*\" (z), beside the lister (c)", out.split() == ["c", "z"], (out, err))
out, err = sel_with(kept("kept_no_star.json", _all_py[1:], ["", "tests"]), _doc, "new module in a folder of docs, a reader without the star")
check("...not one without \"*\" (only the lister)", out.split() == ["c"], (out, err))
out, err, _ = sel_after(lambda: write("json.py", "x = 1\n"), "shadowing module")
check("a new module named like one the suites import (json) runs all", out == "all" and "'json'" in err, (out, err))
out, err, _ = sel_after(lambda: sub("tests/run-suite", "exec", "exec "), "harness")
check("the harness reaches all", out == "all", (out, err))
out, err, _ = sel_after(lambda: write(".github/workflows/tests.yml", "name: tests\n"), "workflow")
check("the workflow reaches all", out == "all", (out, err))
for rel, edit in (("pyproject.toml", lambda: write("pyproject.toml", "[project]\nname = 't'\n")),
                  ("uv.lock", lambda: write("uv.lock", "version = 1\n")),
                  ("tests/suitemap.py", lambda: sub("tests/suitemap.py", "FORMAT = 1", "FORMAT = 1  # a comment"))):
    out, err, _ = sel_after(edit, rel)
    check(f"the harness's {rel} reaches all, even a comment", out == "all" and "the harness" in err, (out, err))

# [ahead repo23 b]
# ---- the example config (Tue Nov 10th 2026): a synthetic map, nothing measured. direct opens stackshot.example.toml itself, fx1 and fx2 read
# it through the link tests/example_base.toml (the fixture suites), other opens data.txt
R_MAIN = R; R = T / "repo2"; R.mkdir()
git("init", "-q", "-b", "main")
EX = '''
    # the example config
    [model]
    guards = true            # a comment
    digest = 5

    # Nothing special here, just prose.
    [runners]
    boxes = ["box-a", "box-b"]

    [runners.ids]

    [router]
    digest_hour = 6

    [pages]
    # every 5 minutes, see [model]
    rules = "~/a/RULES.md"

    [audit]
    enabled = false

    [flags]
    flags = [1]
'''
write("stackshot.example.toml", EX); write("data.txt", "one\n")
for s in ("direct", "fx1", "fx2", "other"): write(f"tests/{s}_scenario.py", "print('x')\n")
os.symlink("../stackshot.example.toml", R / "tests/example_base.toml"); harness_stub(R)
shutil.copy(os.path.join(SCR, "_instance.py"), R / "tests" / "_instance.py")   # the names the selection reads (what apply() sets or appends) are this checkout's own
base2 = commit("base of the example config cases")
def fmap(fixture_path):
    ent = lambda files: {"ok": True, "failed": False, "files": files, "dirs": ["", "tests"], "whole": [], "py": {}, "seconds": 1}
    return {"format": 1, "commit": base2, "strace": True, "suites": {
        "direct": ent(["stackshot.example.toml"]), "fx1": ent([fixture_path]), "fx2": ent([fixture_path, "data.txt"]), "other": ent(["data.txt"])}}
MAP2 = T / "map2.json"; MAP2.write_text(json.dumps(fmap("tests/example_base.toml")))
OLDMAP = T / "oldmap.json"; OLDMAP.write_text(json.dumps(fmap("stackshot.example.toml")))
def ex_sel(edit, msg, *, map_=MAP2, env=None):
    git("checkout", "-q", "-B", f"x{len(ran)}", base2)
    edit()
    head = commit(msg)
    r = tool("select", "--map", str(map_), "--to", head, env={"SUITEMAP_ROOT": str(R), **(env or {})})
    return r.stdout.strip(), r.stderr
def ex_sub(a, b): sub("stackshot.example.toml", a, b)
FIX = ["direct", "fx1", "fx2"]
# The comment, blank-line and reorder cases below pin that a change to the file's text but not to its data is NOT over-selected: they pass with DATA
# emptied (a plain file rule picks only the real-path readers here, the same as the "same data" answer) and fail when a textual change is read as a change.
# The old-map and no-strace cases pin behaviour the rule must leave alone (a map from before the link; a map with no file measurement).
PLAIN = "# Some plain prose about nothing in particular."
def ex_end(extra): write("stackshot.example.toml", textwrap.dedent(EX).lstrip("\n") + extra)
out, err = ex_sel(lambda: ex_sub("[runners]\n", PLAIN + "\n[runners]\n"), "plain comment line")
check("example config: a whole plain-prose comment line added selects the direct readers only (the link readers stay out)", out.split() == ["direct"] and "plain comments" in err, (out, err))
out, err = ex_sel(lambda: ex_sub("[runners]\n", "\n\n[runners]\n"), "blank lines")
check("example config: blank lines only: the direct readers", out.split() == ["direct"], (out, err))
out, err = ex_sel(lambda: ex_sub("# Nothing special here, just prose.\n", ""), "plain comment removed")
check("example config: a plain whole-line comment removed: the direct readers", out.split() == ["direct"], (out, err))
out, err = ex_sel(lambda: ex_sub("# Nothing special here, just prose.\n", PLAIN + " More of it.\n"), "plain comment replaced")
check("example config: a plain whole-line comment replaced by another: the direct readers", out.split() == ["direct"], (out, err))
out, err = ex_sel(lambda: write("stackshot.example.toml", PLAIN + "\n" + textwrap.dedent(EX).lstrip("\n")), "comment above line 1")
check("example config: a plain comment inserted above the first line is a change (cli.py anchors on that line)", out.split() == FIX, (out, err))
out, err = ex_sel(lambda: ex_sub("# the example config\n", PLAIN + "\n"), "first line replaced")
check("example config: a change to the first line is a change, even to plain prose", out.split() == FIX, (out, err))
out, err = ex_sel(lambda: ex_sub("# the example config\n", ""), "first line removed")
check("example config: the first line removed is a change", out.split() == FIX, (out, err))
out, err = ex_sel(lambda: ex_sub("# the example config\n", "# the example config\n\n"), "blank line after the first line")
check("example config: a blank line right after the first line is a change (the hunk starts at old line 1)", out.split() == FIX, (out, err))
for what, line in (("a word of a key (digest)", "# the digest count"), ("a table name (runners)", "# about the runners"), ("a name inside a longer word (digests)", "# the digests count"),
                   ("a `=` (a commented-out sample)", "# digest = 7"), ("a quote", "# the \"digest\" count"), ("a digit", "# every 5 minutes"), ("an underscore", "# a plain_word"),
                   ("a bracket", "# see [model] above")):
    out, err = ex_sel(lambda: ex_sub("[runners]\n", line + "\n[runners]\n"), f"comment: {what}")
    check(f"example config: a comment with {what} is not plain: the fixture readers too", out.split() == FIX, (out, err))
out, err = ex_sel(lambda: ex_sub("# Nothing special here, just prose.\n", "# Nothing special here, just prose.  \n"), "blanks after a plain comment")
check("example config: blanks added at the end of a plain comment line: the direct readers", out.split() == ["direct"], (out, err))
out, err = ex_sel(lambda: ex_sub("# every 5 minutes, see [model]\n", "# every 5 minutes, see [model] \t\n"), "blanks after a comment that is not plain")
check("example config: blanks added at the end of a comment line that is not plain (digit, bracket) are no change of it: the direct readers", out.split() == ["direct"], (out, err))
out, err = ex_sel(lambda: ex_sub("[runners]\n", "   \n[runners]\n"), "blank line of blanks")
check("example config: a blank line made of blanks: the direct readers", out.split() == ["direct"], (out, err))
out, err = ex_sel(lambda: ex_sub("# every 5 minutes, see [model]\n", "# every 6 minutes, see [model]\n"), "comment that is not plain edited")
check("example config: a comment that is not plain, edited in its words, selects the fixture readers", out.split() == FIX, (out, err))
out, err = ex_sel(lambda: ex_sub("digest = 5\n", "digest = 5 \n"), "blank after a code line")
check("example config: a blank at the end of a code line selects the fixture readers (a suite's pattern may end on the line)", out.split() == FIX, (out, err))
out, err = ex_sel(lambda: ex_sub("[runners]\n", "[runners] \n"), "blank after a header")
check("example config: a blank at the end of a table header selects the fixture readers", out.split() == FIX, (out, err))
out, err = ex_sel(lambda: ex_sub("guards = true            # a comment", "guards = true            # another comment"), "trailing comment edited")
check("example config: a trailing comment edited on a code line selects the fixture readers (a suite's regex takes the whole line)", out.split() == FIX, (out, err))
out, err = ex_sel(lambda: ex_sub("digest = 5", "digest = 5  # x"), "trailing comment added")
check("example config: a trailing comment added to a code line selects the fixture readers", out.split() == FIX, (out, err))
out, err = ex_sel(lambda: ex_sub("guards = true            # a comment", "guards = true\t# a comment"), "tab before comment")
check("example config: spaces turned into a tab before a trailing comment select the fixture readers", out.split() == FIX, (out, err))
out, err = ex_sel(lambda: write("stackshot.example.toml", EX.replace("guards = true            # a comment\n    digest = 5\n", "digest = 5\n    guards = true            # a comment\n")), "reordered")
check("example config: two lines of a table in another order select the fixture readers", out.split() == FIX, (out, err))
out, err = ex_sel(lambda: ex_sub("digest = 5", "digest = 5\nnew_key = 1"), "key added")
check("example config: a key added, whatever its name, selects the fixture readers (where it lands and what a suite patches are not predictable)", out.split() == FIX and "changed" in err, (out, err))
out, err = ex_sel(lambda: ex_sub("digest = 5", "digest = 5\nbrand_new_key = 1"), "unrelated key")
check("example config: an unrelated key with a name of its own: the fixture readers too", out.split() == FIX, (out, err))
out, err = ex_sel(lambda: ex_end('\n[a_new_feature]\nswitch = 1\n'), "unrelated table")
check("example config: an unrelated table added: the fixture readers too", out.split() == FIX, (out, err))
out, err = ex_sel(lambda: ex_end("\nzz_end = 1\n"), "key at the end")
check("example config: a key at the end of the file (it lands in the last table) selects the fixture readers", out.split() == FIX, (out, err))
out, err = ex_sel(lambda: ex_sub("digest = 5", "digest = 5\ndirect = {}"), "inline table")
check("example config: an inline table added (a name a suite patches, and a value the old name check skipped) selects the fixture readers", out.split() == FIX, (out, err))
out, err = ex_sel(lambda: ex_end('\n[units]\nscope = "user"\n'), "units table")
check("example config: a [units] table added (set by hand in suites, in no constant) selects the fixture readers", out.split() == FIX, (out, err))
out, err = ex_sel(lambda: ex_end("\n[units]\n"), "empty units table")
check("example config: an empty [units] table selects the fixture readers", out.split() == FIX, (out, err))
out, err = ex_sel(lambda: ex_sub("# the example config\n", "# the example config\nlive = true\n"), "uncommented sample")
check("example config: an uncommented sample line (a key added) selects the fixture readers", out.split() == FIX, (out, err))
out, err = ex_sel(lambda: ex_sub("guards = true", "guards = false"), "flipped")
check("example config: an existing setting changed selects the direct readers and the fixture readers (fx1, fx2), not the others", out.split() == FIX and "changed" in err, (out, err))
out, err = ex_sel(lambda: ex_sub("digest_hour = 6", "digest_hour = 7"), "digest hour")
check("example config: another existing setting changed: the same", out.split() == FIX, (out, err))
out, err = ex_sel(lambda: ex_sub('boxes = ["box-a", "box-b"]', 'boxes = ["box-a", "box-b", "box-c"]'), "list grown")
check("example config: a list that grew selects the fixture readers", out.split() == FIX, (out, err))
out, err = ex_sel(lambda: ex_sub("digest = 5\n", ""), "key removed")
check("example config: a key removed selects the fixture readers", out.split() == FIX, (out, err))
out, err = ex_sel(lambda: ex_sub("[runners.ids]\n", ""), "empty table removed")
check("example config: an empty table removed selects the fixture readers", out.split() == FIX, (out, err))
out, err = ex_sel(lambda: ex_sub("digest = 5", "digest = 5\nrules = \"~/x/RULES.md\""), "rules added under [model]")
check("example config: a key named like one the example holds elsewhere selects the fixture readers", out.split() == FIX, (out, err))
out, err = ex_sel(lambda: ex_end('\n[job_gap.repos]\n"example-owner/ops-hub" = "ops/general"\n'), "job_gap.repos added")
check("example config: a table apply() appends ([job_gap.repos]; declared twice it is a parse error) selects the fixture readers", out.split() == FIX, (out, err))
out, err = ex_sel(lambda: ex_end('\n[[router.watch]]\npage = "p"\n'), "router.watch added")
check("example config: an array of tables apply() appends ([[router.watch]]) selects the fixture readers", out.split() == FIX, (out, err))
out, err = ex_sel(lambda: ex_end('\n[project_scopes.by_tag]\nops = "ops"\n'), "by_tag added")
check("example config: a table apply() appends, under a parent the example does not hold, selects the fixture readers", out.split() == FIX, (out, err))
out, err = ex_sel(lambda: ex_sub("[pages]\n", "[pages]\ndirs = [\"x\"]\n"), "pages.dirs added")
check("example config: a key apply() sets (pages.dirs) selects the fixture readers", out.split() == FIX, (out, err))
out, err = ex_sel(lambda: ex_sub("[audit]\n", "[audit]\nretries = 3\n"), "key under a pinned table")
check("example config: a key right under a table a suite's pattern anchors on ([audit]) selects the fixture readers", out.split() == FIX, (out, err))
out, err = ex_sel(lambda: ex_sub("[audit]\n", "[audit]\n" + PLAIN + "\n"), "plain comment under a pinned header")
check("example config: a plain comment right under a pinned header ([audit]) is a change (a pattern takes the header line and the next as one text)", out.split() == FIX, (out, err))
out, err = ex_sel(lambda: ex_sub("[audit]\n", "[audit]\n\n"), "blank line under a pinned header")
check("example config: a blank line right under a pinned header is a change", out.split() == FIX, (out, err))
out, err = ex_sel(lambda: ex_sub("[audit]\nenabled = false", "[audit]\nenabled = false\n" + PLAIN), "plain comment after the first key of a pinned table")
check("example config: a plain comment after the first key of a pinned table stays at the direct readers", out.split() == ["direct"], (out, err))
out, err = ex_sel(lambda: ex_sub("digest = 5", "digest = 5\nbroken = ["), "unparseable new")
check("example config: a text that does not parse (new) selects every suite", out == "all" and "does not parse" in err, (out, err))
git("checkout", "-q", "-B", "broken", base2); ex_sub("digest = 5", "digest = 5\nbroken = ["); broken = commit("broken base")
fixed_map = T / "broken.json"; fixed_map.write_text(json.dumps({**json.loads(MAP2.read_text()), "commit": broken}))
git("checkout", "-q", "-B", "fixed", broken); ex_sub("broken = [\n", ""); fixed = commit("fixed")
r = tool("select", "--map", str(fixed_map), "--to", fixed, env={"SUITEMAP_ROOT": str(R)})
check("example config: a text that does not parse (old) selects every suite", r.stdout.strip() == "all" and "does not parse" in r.stderr, (r.stdout, r.stderr))
def link_edit():
    os.remove(R / "tests/example_base.toml"); os.symlink("../data.txt", R / "tests/example_base.toml")
out, err = ex_sel(link_edit, "link moved")
check("example config: a change to the link tests/example_base.toml selects every suite", out == "all" and "link" in err, (out, err))
out, err = ex_sel(lambda: (ex_sub("[runners]\n", PLAIN + "\n[runners]\n"), sub("data.txt", "one", "two")), "comment and data")
check("example config: a plain comment beside another file's change selects the direct readers and the other file's (fx2, other open data.txt)",
      out.split() == ["direct", "fx2", "other"], (out, err))
out, err = ex_sel(lambda: ex_sub("digest = 5", "digest = 5.0"), "int to float")
check("example config: 5 to 5.0 selects the fixture readers", out.split() == FIX, (out, err))
out, err = ex_sel(lambda: ex_sub("guards = true", "guards = 1"), "bool to int")
check("example config: true to 1 selects the fixture readers", out.split() == FIX, (out, err))
A1 = {"SUITEMAP_EXAMPLE_RULE": "A1"}
r = tool("list", env={"SUITEMAP_EXAMPLE_RULE": "A-1"})
check("example config: a bad SUITEMAP_EXAMPLE_RULE is refused at the start of any command, `list` included (the check in main(), not only where a rule reads it)",
      r.returncode != 0 and "A1" in r.stderr and "A2" in r.stderr and r.stdout.strip() == "", (r.returncode, r.stdout, r.stderr[-300:]))
for bad in ("A-1", "a4", "off"):
    r = tool("select", "--map", str(MAP2), "--to", "HEAD", env={"SUITEMAP_ROOT": str(R), "SUITEMAP_EXAMPLE_RULE": bad})
    check(f"example config: SUITEMAP_EXAMPLE_RULE={bad} is an error that names A1, A2 and A3, not a silent default", r.returncode != 0 and "A1" in r.stderr and "A2" in r.stderr and "A3" in r.stderr and r.stdout.strip() == "", (r.returncode, r.stdout, r.stderr[-300:]))
r = tool("select", "--map", str(MAP2), "--to", "HEAD", env={"SUITEMAP_ROOT": str(R), "SUITEMAP_EXAMPLE_RULE": " a1 "})
check("example config: the switch is read without case or spaces (a1)", r.returncode == 0, (r.returncode, r.stderr[-300:]))
out, err = ex_sel(lambda: ex_sub("[runners]\n", PLAIN + "\n[runners]\n"), "plain comment, A1", env=A1)
check("example config (switch A1): even a plain comment selects the fixture readers (no cheap case)", out.split() == FIX and "rule A1" in err, (out, err))
out, err = ex_sel(lambda: ex_sub("guards = true", "guards = false"), "flipped, A1", env=A1)
check("example config (switch A1): a changed setting selects the same as under A2", out.split() == FIX, (out, err))
out, err = ex_sel(lambda: ex_sub("[runners]\n", PLAIN + "\n[runners]\n"), "plain comment, old map", map_=OLDMAP)
# pins the change-over: on a map made before the link (every suite opens the real path) nothing is lost while the rule waits for main's next measurement
check("example config: on a map from before the link (every suite opens the real path) a comment still selects all of them, as before", out.split() == ["direct", "fx1", "fx2"], (out, err))
out, err = ex_sel(lambda: ex_sub("[runners]\n", PLAIN + "\n[runners]\n"), "plain comment, no strace", map_={**json.loads(MAP2.read_text()), "strace": False})
check("example config: a map without the file measurement selects every suite, as for any data file", out == "all", (out, err))

# the example config written in fragments (stackshot.example.toml.d/): the fragments' change is judged by the file's own change in the same diff, and adds the suites that opened a fragment
FRAG = "stackshot.example.toml.d/010-model.toml"
git("checkout", "-q", "-B", "frag-base", base2)
write("tests/parts_scenario.py", "print('x')\n"); write(FRAG, "[model]\nguards = true\n"); write("stackshot.example.toml.d/000-header.toml", "# the example config\n\n")
base2f = commit("the example config in fragments")
def fmap2(fixture_path):
    m = fmap(fixture_path); m["commit"] = base2f
    m["suites"]["parts"] = {"ok": True, "failed": False, "files": ["stackshot.example.toml", FRAG], "dirs": ["", "tests", "stackshot.example.toml.d"], "whole": [], "py": {}, "seconds": 1}
    return m
MAPF = T / "mapf.json"; MAPF.write_text(json.dumps(fmap2("tests/example_base.toml")))
def fr_sel(edit, msg, *, map_=MAPF):
    git("checkout", "-q", "-B", f"f{len(ran)}", base2f)
    edit()
    head = commit(msg)
    r = tool("select", "--map", str(map_), "--to", head, env={"SUITEMAP_ROOT": str(R)})
    return r.stdout.strip(), r.stderr
def frag_edit(a, b): sub(FRAG, a, b)
out, err = fr_sel(lambda: (ex_sub("[runners]\n", PLAIN + "\n[runners]\n"), frag_edit("[model]\n", "# " + PLAIN[2:] + "\n[model]\n")), "fragment and file: a plain comment")
alone, _ = ex_sel(lambda: ex_sub("[runners]\n", PLAIN + "\n[runners]\n"), "the file alone: a plain comment")
check("example fragments: a fragment and the file changed by a plain comment pick what the file's change alone picks (the direct readers) and the suite that opened the fragment",
      alone.split() == ["direct"] and out.split() == ["direct", "parts"] and "fragment of the example config" in err, (out, alone, err))
out, err = fr_sel(lambda: (ex_sub("guards = true", "guards = false"), frag_edit("guards = true", "guards = false")), "fragment and file: a setting flipped")
alone, _ = ex_sel(lambda: ex_sub("guards = true", "guards = false"), "the file alone: a setting flipped")
check("example fragments: a fragment and the file changed by a flipped setting pick what the file's change alone picks (the fixture readers too) and the fragment's reader",
      alone.split() == FIX and out.split() == FIX + ["parts"], (out, alone, err))
out, err = fr_sel(lambda: (ex_end("[extra]\nk = 1\n"), write("stackshot.example.toml.d/020-extra.toml", "[extra]\nk = 1\n")), "fragment and file: a table added")
alone, _ = ex_sel(lambda: ex_end("[extra]\nk = 1\n"), "the file alone: a table added")
check("example fragments: a new fragment and the file changed by a table added pick what the file's change alone picks, and the suite that lists the folder",
      alone.split() == FIX and out.split() == FIX + ["parts"], (out, alone, err))
out, err = fr_sel(lambda: frag_edit("guards = true", "guards = false"), "a fragment alone")
check("example fragments: a fragment changed and the file not: the file's readers, the fixture readers and the fragment's reader (nothing to read the change by)",
      out.split() == FIX + ["parts"] and "file not changed with it" in err, (out, err))
out, err = fr_sel(lambda: write("stackshot.example.toml.d/020-extra.toml", "[extra]\nk = 1\n"), "a new fragment alone")
check("example fragments: a new fragment and the file not changed: the same, and no fail-open for the folder", out.split() == FIX + ["parts"], (out, err))
out, err = fr_sel(lambda: frag_edit("guards = true", "guards = false"), "a fragment alone, no strace", map_={**json.loads(MAPF.read_text()), "strace": False})
check("example fragments: a map without the file measurement selects every suite", out == "all", (out, err))

# ---- the edits of the delta review, on the real example config and the real tests/_instance.py: each of E1-E4 and E6-E9 breaks the fixture suites
# (run by hand on a scratch copy: audits_page, install, server_fixes, ui_guards, wait_end ... fail on E1/E7; stall on E2; 141 of 148 on E3;
# all of them on E8/E9/E6), so each must select the fixture readers; E5 and E10 break nothing and stay at the direct readers
R = T / "repo3"; R.mkdir()
git("init", "-q", "-b", "main")
REAL_EX = (pathlib.Path(SCR).parent / "stackshot.example.toml").read_text(encoding="utf-8")
write_raw = lambda rel, text: (R / rel).parent.mkdir(parents=True, exist_ok=True) or (R / rel).write_text(text, encoding="utf-8")
write_raw("stackshot.example.toml", REAL_EX); write_raw("data.txt", "one\n")
for s in ("direct", "fx1", "fx2", "other"): write(f"tests/{s}_scenario.py", "print('x')\n")
os.symlink("../stackshot.example.toml", R / "tests/example_base.toml")
harness_stub(R); shutil.copy(os.path.join(SCR, "_instance.py"), R / "tests" / "_instance.py")
base3 = commit("real example config")
m3 = json.loads(MAP2.read_text()); m3["commit"] = base3; MAP4 = T / "map4.json"; MAP4.write_text(json.dumps(m3))
def cur(): return (R / "stackshot.example.toml").read_text(encoding="utf-8")
def put(text): write_raw("stackshot.example.toml", text)
def real_sel(edit, msg, env=None):
    git("checkout", "-q", "-B", f"r{len(ran)}", base3)
    edit()
    head = commit(msg)
    r = tool("select", "--map", str(MAP4), "--to", head, env={"SUITEMAP_ROOT": str(R), **(env or {})})
    return r.stdout.strip(), r.stderr
def after_line(prefix, new_lines):
    ls = cur().split("\n"); i = next(k for k, l in enumerate(ls) if l.startswith(prefix))
    put("\n".join(ls[:i + 1] + new_lines + ls[i + 1:]))
def swap(a, b):
    assert cur().count(a) == 1, a; put(cur().replace(a, b, 1))
def e7():
    ls = cur().split("\n"); a_i = next(k for k, l in enumerate(ls) if l.startswith("[audit]")); en = ls[a_i + 1]
    mode_i = next(k for k in range(a_i, len(ls)) if ls[k].startswith("mode = "))
    assert en.startswith("enabled = false"); put("\n".join(ls[:a_i + 1] + ls[a_i + 2:mode_i + 1] + [en] + ls[mode_i + 1:]))
def e8():
    ls = cur().split("\n"); i = ls.index("[registries.projects]")
    ls[i:i + 3] = ["[registries]", "projects.key = " + ls[i + 1].split("=", 1)[1].split("#")[0].strip(), "projects.match = " + ls[i + 2].split("=", 1)[1].strip()]
    put("\n".join(ls))
REAL_PLAIN = "# Some plain prose about nothing in particular."
first = REAL_EX.split("\n", 1)[0]
out, err = real_sel(lambda: swap("[router]  ", "# This is for one thing to be in the way of the rest.\n[router]  "), "real: comment with function words of names")
check("real example: a plain comment holding only English function words of compound names (for, one, to, be, in, the) selects the direct readers only", out.split() == ["direct"], (out, err))
check("name_words: the function words of a compound name are no name, its content words are", smod.name_words({"zone.no_such_file", "zone.ssh_for_one"}, set()) == {"zone", "such", "file", "ssh"})
check("name_words: a function word that is a whole key or table name stays a name (at of [audit]), one only inside a compound does not", smod.name_words({"audit.at", "zone.ssh_for_one"}, set()) == {"audit", "at", "zone", "ssh"})
check("name_words: any function word that is a whole segment of a path stays a name", smod.name_words({"zone.up", "in.zone"}, set()) == {"zone", "up", "in"})
out, err = real_sel(lambda: swap("[router]  ", "# at\n[router]  "), "real: comment at")
check("real example: a plain comment 'at' (the key of [audit]) selects the fixture readers", out.split() == FIX, (out, err))
out, err = real_sel(lambda: swap("[router]  ", "# one up\n[router]  "), "real: comment one up")
check("real example: a plain comment 'one up' holds no whole key name (one is only inside one_mover), so it stays at the direct readers", out.split() == ["direct"], (out, err))
out, err = real_sel(lambda: swap("[router]  ", "# look at it\n[router]  "), "real: comment look at it")
check("real example: a plain comment 'look at it' keeps the wide set, because at is a key of [audit]", out.split() == FIX, (out, err))
out, err = real_sel(lambda: put(first + "  \n" + REAL_EX.split("\n", 1)[1]), "real: blank at the end of line 1")
check("real example: a blank at the end of the first line selects the fixture readers (cli.py anchors on it)", out.split() == FIX, (out, err))
out, err = real_sel(lambda: swap("[router]  ", REAL_PLAIN + "  \n[router]  "), "real: comment with trailing blank")
check("real example: a plain comment line with a blank at its end stays at the direct readers", out.split() == ["direct"], (out, err))
for word in ("git", "ssh", "cap"):
    out, err = real_sel(lambda: swap("[router]  ", f"# the {word} thing\n[router]  "), f"real: comment with {word}")
    check(f"real example: a plain comment holding the short key word {word!r} selects the fixture readers (whole-word test, not only the 4-letter substring)", out.split() == FIX, (out, err))
out, err = real_sel(lambda: put(REAL_PLAIN + "\n" + cur()), "real: comment above line 1")
check("real example: a plain comment inserted above the first line selects the fixture readers (cli.py anchors on it)", out.split() == FIX, (out, err))
out, err = real_sel(lambda: put(REAL_EX.replace(first, REAL_PLAIN, 1)), "real: line 1 changed")
check("real example: a change to the first line selects the fixture readers", out.split() == FIX, (out, err))
out, err = real_sel(lambda: swap("[router]  ", REAL_PLAIN + "\n[router]  "), "real: comment")
check("real example: a plain comment line away from a pinned header stays at the direct readers", out.split() == ["direct"], (out, err))
out, err = real_sel(lambda: put(cur().rstrip("\n") + "\n\n" + REAL_PLAIN + "\n"), "real: comment and blank lines at the end")
check("real example: a plain comment and blank lines at the end of the file stay at the direct readers", out.split() == ["direct"], (out, err))
out, err = real_sel(lambda: after_line("[model] ", [REAL_PLAIN]), "real: comment under [model]")
check("real example: a plain comment right under a header that no suite anchors on stays at the direct readers", out.split() == ["direct"], (out, err))
out, err = real_sel(lambda: swap("[router]  ", REAL_PLAIN + "\n[router]  "), "real: comment, A1", env={"SUITEMAP_EXAMPLE_RULE": "A1"})
check("real example (switch A1): the same plain comment selects the fixture readers", out.split() == FIX, (out, err))
def trailing_tab(prefix):
    ls = cur().split("\n"); i = next(k for k, l in enumerate(ls) if l.startswith(prefix)); code, _, cm = ls[i].partition("#")
    ls[i] = code.rstrip() + "\t#" + cm; put("\n".join(ls))
def uncomment(sample):
    swap("# " + sample, sample)
for name, edit in (("E1 a plain comment line right under [audit]", lambda: after_line("[audit]", [REAL_PLAIN])),
                   ("E1 a blank line right under [audit]", lambda: after_line("[audit]", [""])),
                   ("E1 a plain comment line right under [anchor_hub]", lambda: after_line("[anchor_hub]", [REAL_PLAIN])),
                   ("E2 an extra space before = in [stall]", lambda: swap("max_pause_hours = 4", "max_pause_hours  = 4")),
                   ("E3 an extra space before = in [paths] repo", lambda: swap('repo = "~/stackshot-data"', 'repo  = "~/stackshot-data"')),
                   ("E4 a new [[foo.bar]] row with a repo key", lambda: put(cur().rstrip("\n") + '\n\n[[foo.bar]]\nrepo = "x"\n')),
                   ("E5 an unrelated key in an unrelated table", lambda: put(cur().rstrip("\n") + "\n\n[a_new_feature]\nswitch = 1\n")),
                   ("E6 a new multi-line value in [instance]", lambda: after_line("[instance]", ["zzz = [", "[1],", "]"])),
                   ("E7 enabled moved below mode in [audit]", e7),
                   ("E8 [registries.projects] rewritten as dotted keys", e8),
                   ("E9 [ runners.ssh_hosts ] with spaces in the brackets", lambda: swap("[runners.ssh_hosts] ", "[ runners.ssh_hosts ] ")),
                   ("E10 a key added after emails", lambda: after_line("emails = ", ["unrelated_after_emails = 1"])),
                   ("E10 a key added after rules", lambda: after_line("rules = ", ["unrelated_after_rules = 1"])),
                   ("F1 a trailing comment on port = 8020", lambda: swap("\nport = 8020\n", "\nport = 8020  # x\n")),
                   ("F1 a trailing comment on hook_port = 8010", lambda: swap("\nhook_port = 8010\n", "\nhook_port = 8010 # x\n")),
                   ("F1 a tab before the comment on cap_needs_owner", lambda: trailing_tab("cap_needs_owner = true")),
                   ("F2 a first line # session_view = \"\"", lambda: put('# session_view = ""\n' + cur())),
                   ("F3 direct = {} added in [model]", lambda: after_line("[model] ", ["direct = {}"])),
                   ("F3 a [units] table added", lambda: put(cur().rstrip("\n") + "\n\n[units]\n")),
                   ("F3 a [units] table with scope = user added", lambda: put(cur().rstrip("\n") + '\n\n[units]\nscope = "user"\n')),
                   ("F4 zz_end = 1 at the end of the file", lambda: put(cur().rstrip("\n") + "\nzz_end = 1\n")),
                   ("F4 zz_gate = 1 under [page_gate]", lambda: after_line("[page_gate]", ["zz_gate = 1"])),
                   ("F4 the sample # paused_until uncommented", lambda: uncomment("paused_until = ")),
                   ("F4 the sample # pause_item uncommented", lambda: uncomment("pause_item = ")),
                   ("F4 the sample # live = true uncommented", lambda: uncomment("live = true"))):
    out, err = real_sel(edit, name)
    check(f"real example: {name} selects the fixture readers", out.split() == FIX, (out, err))
# ---- rule A3: a key ADDED to a table no fixture suite patches selects the direct readers alone (a synthetic repo: the names it reads are made up)
R = T / "repo3b"; R.mkdir()
git("init", "-q", "-b", "main")
EX3 = '''
    # the example config
    [model]
    guards = true
    digest = 5

    [tide]
    level = 3
    span = 9            # a comment

    # Plain words between two tables.
    [wharf]
    berth = 1

    [wharf.deck]
    plank = 2

    [crew]
    "ann" = 1

    [auth]
    dom = 1

    [page_gate]
    keeper_currency = "keepers"

    [spread]
    sp_one = 1

    [bound]
    bd_one = 1

    [dumped]
    dp_one = 1

    [looped]
    lp_one = 1

    [viewed]
    vw_one = 1

    [strays]
    st_one = 1

    [equal]
    eq_one = 1

    [narrow]
    nr_one = 1
    nr_two = 2
    nr_three = 3
    nr_four = 4

    [flags]
    flags = [1]
'''
write("stackshot.example.toml", EX3)
write("stackshot/tide.py", "level = 1\nspan = 2\nflags = 3\nberth = 4\nplank = 5\ndom = 6\n")
# readers of a table AS A WHOLE (what a key added to it reaches without any suite naming the key), and of keys one by one (what A3 may still narrow)
write("stackshot/reader.py", '''
    import json
    def client(cfg, _cfg):        # the whole [page_gate] goes to the client (stackshot/web/routes/client_api.py)
        return {"page_gate": {str(k): v for k, v in (_cfg.get("page_gate") or {}).items()}, "k": "keeper_currency"}
    def spread(cfg): return {"x": 1, **cfg["spread"], "k": "sp_one"}
    def bound(cfg):
        t = cfg["bound"]
        return [k for k in t], "bd_one"
    def dumped(cfg): return json.dumps(cfg["dumped"]), "dp_one"
    def looped(cfg):
        for k in cfg["looped"]: print(k)
        return "lp_one"
    def viewed(cfg): return list(cfg["viewed"].values()), "vw_one"
    STRAY = ("strays", ("st_one",))
    def narrow(cfg, _cfg):
        return cfg["narrow"]["nr_one"], cfg.get("narrow", {}).get("nr_two"), "nr_three" in cfg["narrow"], _cfg.get("narrow", "nr_four")
''')
write("tests/other_scenario.py", '''
    def check(cfg, CFG):
        assert cfg["equal"] == {"eq_one": 1}      # a test that compares a table as a whole
        CFG["narrow"] = {"nr_one": 5}             # a test that REPLACES a table reads nothing of the example
        CFG.pop("narrow")
''')
write("docs/words.md", "a docs line that says lighthouse\n")
for s in ("direct", "fx1", "fx2"): write(f"tests/{s}_scenario.py", "print('x')\n")
write("tests/fx1_scenario.py", "import re\ntoml = re.sub(r'(?m)^(\\[wharf\\]\\n)berth = 1', r'\\g<1>berth = 2', toml)\n")
os.symlink("../stackshot.example.toml", R / "tests/example_base.toml"); harness_stub(R)
shutil.copy(os.path.join(SCR, "_instance.py"), R / "tests" / "_instance.py")
base3b = commit("base of the A3 cases")
m3b = fmap("tests/example_base.toml"); m3b["commit"] = base3b
MAP3B = T / "map3b.json"; MAP3B.write_text(json.dumps(m3b))
def ak_sel(edit, msg, env=None):
    git("checkout", "-q", "-B", f"k{len(ran)}", base3b)
    edit()
    head = commit(msg)
    r = tool("select", "--map", str(MAP3B), "--to", head, env={"SUITEMAP_ROOT": str(R), **(env or {})})
    return r.stdout.strip(), r.stderr
def ak_sub(a, b): sub("stackshot.example.toml", a, b)
def ak_end(extra): write("stackshot.example.toml", textwrap.dedent(EX3).lstrip("\n") + extra)
D = ["direct"]
out, err = ak_sel(lambda: ak_sub("span = 9            # a comment\n", "span = 9            # a comment\nfresh_key = 1\n"), "key at the end of a table")
check("A3: a new key at the end of an unpatched table selects the direct readers alone", out.split() == D and "key" in err, (out, err))
out, err = ak_sel(lambda: ak_sub("level = 3\n", "level = 3\nfresh_key = 1  # a trailing note with 2 digits and 'quotes'\n"), "key in the middle, with a trailing comment")
check("A3: a new key between two keys, with a trailing comment: the direct readers alone", out.split() == D, (out, err))
out, err = ak_sel(lambda: ak_sub("span = 9            # a comment\n", "span = 9            # a comment\nfresh_key = [\"a\", \"b\"]\nfresh_two = \"x\"\n"), "two keys, a list")
check("A3: two new keys (one a list) in one table: the direct readers alone", out.split() == D, (out, err))
out, err = ak_sel(lambda: ak_sub("span = 9            # a comment\n", "span = 9            # a comment\nfresh_key = 1\n# The note of the key fresh_key,\n# in two lines with a 7 and a don't.\n"), "key with its own comment")
check("A3: a new key with comment lines of its own (digits, quotes, its own name; no =, [, ] or name of a patched setting): the direct readers alone", out.split() == D, (out, err))
out, err = ak_sel(lambda: ak_sub("span = 9            # a comment\n", "span = 9            # a comment\nfresh_key = 1\n\n# Another plain line.\n"), "key, blank and plain comment")
check("A3: a new key together with a blank line and a plain comment: the direct readers alone", out.split() == D, (out, err))
out, err = ak_sel(lambda: ak_end("fresh_key = 2\n"), "key at the end of the file")
check("A3: a new key at the end of the file lands in the last table ([flags], no patch): the direct readers alone", out.split() == D, (out, err))
out, err = ak_sel(lambda: ak_sub("level = 3\n", "level = 3\nfresh_key = 1\n") or ak_sub("berth = 1\n", "berth = 1\n# Plain words.\n"), "key and a comment elsewhere")
check("A3: a new key and a plain comment in another place: the direct readers alone", out.split() == D, (out, err))
out, err = ak_sel(lambda: ak_sub("span = 9            # a comment\n", "span = 9            # a comment\nfresh_key = 1\n"), "key, A2", env={"SUITEMAP_EXAMPLE_RULE": "A2"})
check("A3 (switch A2): the same key selects the fixture readers (the rule before A3)", out.split() == FIX, (out, err))
out, err = ak_sel(lambda: ak_sub("span = 9            # a comment\n", "span = 9            # a comment\nfresh_key = 1\n"), "key, A1", env={"SUITEMAP_EXAMPLE_RULE": "A1"})
check("A3 (switch A1): the same key selects the fixture readers", out.split() == FIX, (out, err))
out, err = ak_sel(lambda: ak_sub("span = 9            # a comment\n", "span = 9            # a comment\nfresh_key = 1\n"), "key, a3", env={"SUITEMAP_EXAMPLE_RULE": " a3 "})
check("A3: the switch value A3 (any case, blanks around) is the default", out.split() == D, (out, err))
# what stays wide
out, err = ak_sel(lambda: ak_sub("level = 3\n", "level = 4\n"), "value edit, unpatched table")
check("A3: a value edited in an unpatched table selects the fixture readers (behaviour of a suite that reads the base config, not its text, is not provable)", out.split() == FIX, (out, err))
out, err = ak_sel(lambda: ak_sub("digest = 5", "digest = 6"), "value edit, patched table")
check("A3: a value edited in a patched table ([model]) selects the fixture readers", out.split() == FIX, (out, err))
out, err = ak_sel(lambda: ak_sub("digest = 5\n", "digest = 5\nfresh_key = 1\n"), "key in a patched table")
check("A3: a new key in a table the constants of tests/_instance.py patch ([model]) selects the fixture readers", out.split() == FIX, (out, err))
out, err = ak_sel(lambda: ak_sub("berth = 1\n", "berth = 1\nfresh_key = 1\n"), "key in a table a suite's pattern names")
check("A3: a new key in a table a suite's own pattern names ([wharf], tests/fx1_scenario.py) selects the fixture readers", out.split() == FIX, (out, err))
out, err = ak_sel(lambda: ak_sub("plank = 2\n", "plank = 2\nfresh_key = 1\n"), "key under a child of a patched table")
check("A3: a new key in the child table of one a suite's pattern names ([wharf.deck]) selects the fixture readers", out.split() == FIX, (out, err))
out, err = ak_sel(lambda: ak_sub("[tide]\n", "[tide]\nfresh_key = 1\n"), "key under the header")
check("A3: a new key right under a header selects the fixture readers (a pattern may take the header and the next line)", out.split() == FIX, (out, err))
out, err = ak_sel(lambda: ak_sub("span = 9            # a comment\n", "span = 9            # a comment\n\n[fresh_table]\nfresh_key = 1\n"), "new table")
check("A3: a new table selects the fixture readers", out.split() == FIX, (out, err))
out, err = ak_sel(lambda: ak_sub("span = 9            # a comment\n", ""), "key deleted")
check("A3: a deleted key selects the fixture readers", out.split() == FIX, (out, err))
out, err = ak_sel(lambda: ak_sub("span = 9            # a comment\n", "reach = 9\n"), "key renamed")
check("A3: a renamed key selects the fixture readers", out.split() == FIX, (out, err))
out, err = ak_sel(lambda: ak_sub("span = 9            # a comment\n", "span = 9            # a comment\nberth = 1\n"), "key named like one elsewhere")
check("A3: a new key named like one the example holds elsewhere selects the fixture readers", out.split() == FIX, (out, err))
out, err = ak_sel(lambda: ak_sub("span = 9            # a comment\n", "span = 9            # a comment\nlighthouse = 1\n"), "key named like a word of the tree")
check("A3: a new key whose name is a word the tree already holds (docs/words.md) selects the fixture readers", out.split() == FIX, (out, err))
out, err = ak_sel(lambda: ak_sub('"ann" = 1\n', '"ann" = 1\nfresh_key = 1\n'), "key in a table of data")
check("A3: a new key in a table whose keys no code of the tree names (a table of data, [crew]) selects the fixture readers", out.split() == FIX, (out, err))
out, err = ak_sel(lambda: ak_sub("dom = 1\n", "dom = 1\nfresh_key = 1\n"), "key in a table as_old_keys() patches")
check("A3: a new key in a table that as_old_keys() of tests/_instance.py writes to ([auth]; old_keys of FLAG_SETTINGS) selects the fixture readers", out.split() == FIX, (out, err))
out, err = ak_sel(lambda: ak_sub("span = 9            # a comment\n", "span = 9            # a comment\nfresh_key = [\n    1,\n]\n"), "multi-line value")
check("A3: a new key with a multi-line value selects the fixture readers", out.split() == FIX, (out, err))
out, err = ak_sel(lambda: ak_sub("span = 9            # a comment\n", "span = 9            # a comment\nfresh_key = {a = 1}\n"), "inline table")
check("A3: a new key whose value is an inline table selects the fixture readers", out.split() == FIX, (out, err))
out, err = ak_sel(lambda: ak_sub("span = 9            # a comment\n", "span = 9            # a comment\nfresh.key = 1\n"), "dotted key")
check("A3: a new dotted key selects the fixture readers", out.split() == FIX, (out, err))
out, err = ak_sel(lambda: ak_sub("span = 9            # a comment\n", "span = 9            # a comment\nfresh_key = 1 # a note with = in it\n"), "= in a trailing comment")
check("A3: a new key whose trailing comment holds an = selects the fixture readers", out.split() == FIX, (out, err))
out, err = ak_sel(lambda: ak_sub("span = 9            # a comment\n", 'span = 9            # a comment\nfresh_key = 1\n# fresh_two = ""\n'), "commented-out sample")
check("A3: a commented-out sample next to the new key selects the fixture readers", out.split() == FIX, (out, err))
out, err = ak_sel(lambda: ak_sub("span = 9            # a comment\n", "span = 9            # a comment\nfresh_key = 1\n# see [tide] and [model]\n"), "bracket in a comment")
check("A3: a comment with a bracketed name next to the new key selects the fixture readers", out.split() == FIX, (out, err))
out, err = ak_sel(lambda: ak_sub("span = 9            # a comment\n", "span = 9            # a comment\nfresh_key = 1\n# the aliases of it\n"), "patched name in a comment")
check("A3: a comment next to the new key that holds a name the constants patch (aliases) selects the fixture readers", out.split() == FIX, (out, err))
out, err = ak_sel(lambda: ak_sub("span = 9            # a comment\n", "span = 9            # a comment\nfresh_key = 1\n") or ak_sub('"ann" = 1\n', '"ann" = 1\nfresh_other = 1\n'), "one fine key and one in a table of data")
check("A3: one fine key and one in a table of data: the fixture readers", out.split() == FIX, (out, err))
# a table the code or a test reads AS A WHOLE: a key added to it reaches a fixture suite though no suite names the key (stackshot/web/routes/client_api.py returns the whole [page_gate]
# in the client config, and tests/client_scenario.py compares it to a dict: with a key added at its end the `client` suite failed while A3 picked the direct readers alone)
for tbl, last, how in (("page_gate", 'keeper_currency = "keepers"\n', "the whole table in an answer: (cfg.get(t) or {}).items()"), ("spread", "sp_one = 1\n", "**cfg[t]"),
                       ("bound", "bd_one = 1\n", "t = cfg[t], then for k in t"), ("dumped", "dp_one = 1\n", "json.dumps(cfg[t])"), ("looped", "lp_one = 1\n", "for k in cfg[t]"),
                       ("viewed", "vw_one = 1\n", "cfg[t].values()"), ("strays", "st_one = 1\n", "the name as a constant that is no key access (a tuple of names)"),
                       ("equal", "eq_one = 1\n", "a test that compares cfg[t] to a dict")):
    out, err = ak_sel(lambda: ak_sub(last, last + "fresh_key = 1\n"), f"key in a whole-read table {tbl}")
    check(f"A3: a new key in [{tbl}], which the tree reads as a whole ({how}), selects the fixture readers", out.split() == FIX, (out, err))
out, err = ak_sel(lambda: ak_sub("st_one = 1\n", "st_one = 1\nfresh_key = 1\n") or ak_sub("lp_one = 1\n", "lp_one = 1\n\n# Plain words.\n"), "key in a whole-read table and a plain comment")
check("A3: a whole-read table and a plain comment elsewhere: the fixture readers", out.split() == FIX, (out, err))
out, err = ak_sel(lambda: ak_sub("nr_four = 4\n", "nr_four = 4\nfresh_key = 1\n"), "key in a table read key by key")
check("A3: a new key in a table the tree reads only key by key (cfg[t][k], cfg.get(t, {}).get(k), k in cfg[t], get(t, k)) and a test only replaces or drops (CFG[t] = {...}, CFG.pop(t)): the direct readers alone", out.split() == D, (out, err))
out, err = ak_sel(lambda: ak_sub("level = 3\n", "level = 4\nfresh_key = 1\n"), "key and a value edit")
check("A3: a new key together with a value edit selects the fixture readers", out.split() == FIX, (out, err))
out, err = ak_sel(lambda: ak_sub("# the example config\n", "# the example config\nfresh_key = 1\n"), "key above every table")
check("A3: a key at the top of the file (no table) selects the fixture readers", out.split() == FIX, (out, err))
out, err = ak_sel(lambda: ak_sub("span = 9            # a comment\n", "span = 9            # a comment\nfresh_key = 1\n") or ak_sub("# the example config\n", "# the example config  \n"), "key and a blank on the first line")
check("A3: a new key together with a change of the first line selects the fixture readers", out.split() == FIX, (out, err))
R = R_MAIN
# [main]
# what apply() touches, run for real: every setting it sets and every table it appends is a name the selection knows (the names come from the constants
# of tests/_instance.py, so a new line in apply() that changes something the constants do not list fails here)
sys.path.insert(0, SCR)
import _instance
MLS = 'a = """\nx\n\ny\n"""\nb = 1\n'
check("layout_only: a blank line inside a multi-line string is content, not layout", not smod.layout_only(MLS, MLS.replace("x\n\ny", "x\n\n\ny"), set(), set()))
check("layout_only: a '#' line inside a multi-line string is content, not a comment", not smod.layout_only(MLS, MLS.replace("x\n", "x\n# plain\n"), set(), set()))
check("layout_only: a blank line outside the string is layout", smod.layout_only(MLS, MLS + "\n\n", set(), set()))
names = smod.names_from_source((pathlib.Path(SCR) / "_instance.py").read_text(encoding="utf-8"))
check("apply(): the selection reads the names from tests/_instance.py", names is not None and len(names[0]) > 20 and names[1] == set(_instance.PINNED_TABLES), names and len(names[0]))
if names:
    before = smod.toml_items(_instance.base_toml())
    # the example text itself, as apply() would find it without the table it appends: apply(x) minus TABLES is what it patched
    after = smod.toml_items(_instance.apply(_instance.base_toml(), gbrain=True, owner=True, login=True, keywords=True))
    touched = sorted(p for p, v in after - before if v != "{}")
    uncovered = [p for p in touched if not any(p == t or p.startswith(t + ".") for t in names[0] if t)]
    check("apply(): every setting it changes and every table it appends is covered by a name the selection knows", touched and not uncovered, uncovered)
    check("apply(): the tables it appends are all in the names (job_gap.repos, router.watch, project_scopes.by_prefix)",
          {"job_gap.repos", "router.watch", "router.quiet", "project_scopes.by_prefix", "project_scopes.by_tag"} <= names[0], names[0])
src = (pathlib.Path(SCR) / "_instance.py").read_text(encoding="utf-8")
bad_pinned = re.sub(r"(?m)^PINNED_TABLES = .*$", 'PINNED_TABLES = "audit"', src)
check("apply(): PINNED_TABLES as a bare string is refused, not read as a set of letters", bad_pinned != src and smod.names_from_source(bad_pinned) is None, bad_pinned != src)
check("apply(): PINNED_TABLES as a list of strings is read", smod.names_from_source(re.sub(r"(?m)^PINNED_TABLES = .*$", 'PINNED_TABLES = ["audit"]', src)) is not None)
# a suite's pattern that anchors on a table's header line names that table in PINNED_TABLES
anchored = set()
for f in sorted(pathlib.Path(SCR).glob("*_scenario.py")):
    anchored |= set(re.findall(r"\(\?m\)\^\(\\\[(\w+)\\\]", f.read_text(encoding="utf-8")))
check("apply(): every table a suite's pattern anchors on the header of is in PINNED_TABLES", anchored and anchored <= set(_instance.PINNED_TABLES), (anchored, _instance.PINNED_TABLES))

# no map, a broken map, an unknown commit: all
_, _, head = sel_after(lambda: sub("data.txt", "one", "three"), "data again")
r = tool("select", "--map", str(T / "none.json"), "--to", head)
check("no map: all", r.stdout.strip() == "all", r.stdout)
(T / "bad.json").write_text("{not json")
r = tool("select", "--map", str(T / "bad.json"), "--to", head)
check("an unreadable map: all", r.stdout.strip() == "all", r.stdout)
m2 = dict(m, commit="0" * 40); (T / "gone.json").write_text(json.dumps(m2))
r = tool("select", "--map", str(T / "gone.json"), "--to", head)
check("a map of a commit that does not resolve: all", r.stdout.strip() == "all", (r.stdout, r.stderr))
m3 = json.loads(MAP.read_text()); m3["suites"]["b"]["ok"] = False; (T / "dirty.json").write_text(json.dumps(m3))
r = tool("select", "--map", str(T / "dirty.json"), "--to", head)
check("a suite without a clean measurement always runs", r.stdout.split() == ["a", "b"], (r.stdout, r.stderr))
summ = T / "summary.md"
r = tool("select", "--map", str(MAP), "--to", head, env={"GITHUB_STEP_SUMMARY": str(summ)})
check("select writes its choice and the reasons to the job summary", summ.exists() and "Suites: 1 of 4" in summ.read_text() and "`data.txt`" in summ.read_text(), summ.read_text() if summ.exists() else None)

# audit: an earlier map that knew nothing of b running g skips b for a change to g; the new map reaches it: a miss
m4 = json.loads(MAP.read_text()); m4["suites"]["b"]["py"]["mod.py"] = [""]; (T / "old.json").write_text(json.dumps(m4))
_, _, head = sel_after(lambda: sub("mod.py", 'return "g"', 'return "g" '), "g body")
r = tool("audit", "--old", str(T / "old.json"), "--new", str(MAP), "--to", head, env={"GITHUB_STEP_SUMMARY": str(summ)})
check("audit: a suite the earlier map skipped and the new one reaches is a miss (exit 1, named)", r.returncode == 1 and "selection miss" in r.stdout and "b" in r.stdout.split("reaches ")[1].split(" by")[0], (r.returncode, r.stdout, r.stderr))
m5 = json.loads(MAP.read_text()); m5["suites"]["z"]["failed"] = True; (T / "broke.json").write_text(json.dumps(m5))
r = tool("audit", "--old", str(MAP), "--new", str(T / "broke.json"), "--to", head)
check("audit: a suite that failed on main and that the choice skipped is a miss by name", r.returncode == 1 and "z failed on main" in r.stdout, (r.returncode, r.stdout, r.stderr))
r = tool("audit", "--old", str(MAP), "--new", str(MAP), "--to", head)
check("audit: the same map, no miss (exit 0)", r.returncode == 0 and "no miss" in r.stderr, (r.returncode, r.stdout, r.stderr))
# a suite that failed only when measured has `ok: false` in the new map: the selection runs it always, which is not a reach of the change
m6 = json.loads(MAP.read_text()); m6["suites"]["z"]["ok"] = False; (T / "unclean.json").write_text(json.dumps(m6))
r = tool("audit", "--old", str(MAP), "--new", str(T / "unclean.json"), "--to", head)
check("audit: a suite with no clean measurement in the new map is no miss (exit 0)", r.returncode == 0 and "no miss" in r.stderr, (r.returncode, r.stdout, r.stderr))
r = tool("audit", "--old", str(T / "old.json"), "--new", str(T / "unclean.json"), "--to", head)
check("audit: …and a real miss beside it is still named, without the unclean suite",
      r.returncode == 1 and r.stdout.split("reaches ")[1].split(" by")[0].split(", ") == ["b"], (r.returncode, r.stdout, r.stderr))
r = tool("audit", "--old", str(T / "none.json"), "--new", str(MAP), "--to", head)
check("audit: no earlier map (the first main run), skipped", r.returncode == 0 and "skipped" in r.stderr, (r.returncode, r.stderr))
# the range is the old map's commit..the push on both sides: a change before the push's `before` (a queued main run replaced
# by a newer one leaves no map of its own) is checked too. Here g changes (the old map skips b for it), then data.txt.
git("checkout", "-q", "-B", "two-pushes", base); sub("mod.py", 'return "g"', 'return "g"  '); commit("g, in a run replaced while queued")
sub("data.txt", "one", "five"); head2 = commit("data, the push that ran")
r = tool("audit", "--old", str(T / "old.json"), "--new", str(MAP), "--to", head2)
check("audit: a change since the old map's commit, before the push's own `before`, is checked (b, for g)",
      r.returncode == 1 and "selection miss" in r.stdout and "b" in r.stdout.split("reaches ")[1].split(" by")[0], (r.returncode, r.stdout, r.stderr))
m7 = json.loads(MAP.read_text()); m7["commit"] = "0" * 40; (T / "nowhere.json").write_text(json.dumps(m7))
r = tool("audit", "--old", str(T / "nowhere.json"), "--new", str(MAP), "--to", head2)
check("audit: an old map whose commit does not resolve fails it (nothing was checked), never 'ran every suite'",
      r.returncode == 1 and "could not check" in r.stdout and "ran every suite" not in r.stderr, (r.returncode, r.stdout, r.stderr))
git("checkout", "-q", "main")

# a later main run with the earlier map: only the suites the change reaches are traced again, the rest keep their files
if use_strace:
    git("checkout", "-q", "-B", "remeasure", base); sub("data.txt", "one", "four"); head = commit("data for a remeasure")
    MAP2 = T / "map2.json"
    r = tool("measure", "--prev", str(MAP), "--map", str(MAP2), "-T", "120")
    m6 = json.loads(MAP2.read_text()) if MAP2.exists() else {"suites": {}}
    check("measure --prev: traces only the suite the change reaches (a), the others keep their file half",
          r.returncode == 0 and "tracing 1 of 4" in r.stderr and m6["suites"].get("b", {}).get("files") == S["b"]["files"]
          and m6["suites"]["b"].get("traced") == S["b"].get("traced") and m6["suites"]["a"].get("traced") != S["a"].get("traced"),
          (r.returncode, r.stderr[-800:], m6["suites"].get("b")))
    git("checkout", "-q", "main")

    # a suite that fails only when measured (the release suite, which timed out at the measuring limit while it passes plainly) is `ok: false`: it keeps its last clean measurement beside the
    # new one as `carry`, with the commit that measurement was made at, and a second such run keeps the same carry (the retest skip that read it is gone; the selection above still runs the suite)
    git("checkout", "-q", "-B", "carry", base)
    write("tests/m_scenario.py", '''
        import os, time
        if "COVERAGE_PROCESS_START" in os.environ:   # passes plainly, fails (late: a measured run is slow) under the measurement
            time.sleep(2); raise SystemExit(1)
    ''')
    commit("a suite that fails only when measured")
    prevm = json.loads(MAP.read_text()); prevm["suites"]["m"] = dict(prevm["suites"]["a"]); PREVM = T / "prev-m.json"; PREVM.write_text(json.dumps(prevm))
    MAP3, MAP4 = T / "map3.json", T / "map4.json"
    r = tool("measure", "--prev", str(PREVM), "--map", str(MAP3), "-T", "120", "m")
    m3 = json.loads(MAP3.read_text()) if MAP3.exists() else {"suites": {}}
    e3 = m3["suites"].get("m", {})
    check("measure: a suite that fails only when measured is not ok, passes the plain rerun (exit 0) and carries its earlier clean measurement and the commit it was made at",
          r.returncode == 0 and e3.get("ok") is False and not e3.get("failed") and e3.get("carry", {}).get("at") == base
          and e3["carry"].get("files") == prevm["suites"]["m"]["files"] and e3["carry"].get("py") == prevm["suites"]["m"]["py"] and e3["carry"].get("traced") == prevm["suites"]["m"]["traced"]
          and e3.get("measured_seconds", 0) >= 2 and e3.get("seconds", 9) < e3["measured_seconds"],
          (r.returncode, r.stdout[-600:], r.stderr[-600:], e3))
    check("measure: every suite that passes plainly records its plain time (`plain_seconds`), one that passed measured too (a), and for m it is the rerun's `seconds`",
          e3.get("plain_seconds") == e3.get("seconds") and json.loads(MAP.read_text())["suites"]["a"].get("plain_seconds", -1) >= 0, (e3, json.loads(MAP.read_text())["suites"]["a"]))
    r = tool("measure", "--prev", str(MAP3), "--map", str(MAP4), "-T", "120", "m")
    e4 = json.loads(MAP4.read_text())["suites"].get("m", {}) if MAP4.exists() else {}
    check("measure: failing measured again keeps the same carry (the commit of the clean measurement, not of the unclean map)", e4.get("ok") is False and e4.get("carry") == e3.get("carry"), (r.stderr[-400:], e4))
    git("checkout", "-q", "main")

    # a suite that reads every .py file of tests/ is reached by a new suite file or *_check.py, so `measure --prev` traces it again, and the next new .py file of
    # tests/ still picks it by the new map
    git("checkout", "-q", "-B", "globs", base)
    write("tests/g_scenario.py", '''
        import glob, os
        for p in glob.glob(os.path.join(os.path.dirname(os.path.abspath(__file__)), "*.py")):
            open(p).read()
    ''')
    gbase = commit("a suite that reads every .py file of tests/")
    def suites_of(path): return json.loads(path.read_text())["suites"] if path.exists() else {}
    G0 = T / "g0.json"
    r = tool("measure", "--map", str(G0), "-T", "120", "g", "z")
    g0, z0 = suites_of(G0).get("g", {}), suites_of(G0).get("z", {})
    check("measure: the map says which folders a suite read in full (`globs`): tests/ for g, which reads every .py file of it, not for z",
          r.returncode == 0 and "tests" in g0.get("globs", []) and "globs" in z0 and "tests" not in z0["globs"], (r.returncode, r.stderr[-800:], g0.get("globs"), z0.get("globs")))
    for kind, added in (("suite", "tests/n_scenario.py"), ("check", "tests/n_check.py")):
        git("checkout", "-q", "-B", f"globs-{kind}", gbase); write(added, "print('n')\n"); h1 = commit(f"a new {kind} file")
        G1 = T / f"g1-{kind}.json"
        r = tool("measure", "--prev", str(G0), "--map", str(G1), "-T", "120", "g", "z")
        g1 = suites_of(G1).get("g", {})
        check(f"measure --prev: a change that adds a {kind} file reaches g, which is traced again: its reads hold that file",
              r.returncode == 0 and added in g1.get("whole", []) and "tests" in g1.get("globs", []),
              (r.returncode, r.stderr[-800:], g1))
        write("tests/n_helper.py", "N = 1\n"); h2 = commit(f"a helper after the new {kind} file")
        r = tool("select", "--map", str(G1), "--to", h2)
        check(f"...and the next new .py file of tests/ still picks g (not z), by the map that came past the new {kind} file",
              "g" in r.stdout.split() and "z" not in r.stdout.split(), (r.stdout, r.stderr[-800:]))
    git("checkout", "-q", "main")

# strace's log, read: threads belong to their process, a Python that left no coverage data is read whole, a split clone
sys.path.insert(0, SCR); os.environ["SUITEMAP_ROOT"] = str(R)
import importlib; sm = importlib.import_module("suitemap")
cl = {"ok": True, "py": {"x.py": [""]}, "files": ["f"], "whole": [], "dirs": [""], "traced": "2026-11-02T07:00:00+00:00"}
pv = {"commit": "c" * 40, "suites": {"clean": cl, "bad": {**cl, "ok": False, "carry": {**cl, "at": "d" * 40}}, "bad0": {**cl, "ok": False}, "gone": {**cl, "failed": True},
                                     "nofiles": {k: v for k, v in cl.items() if k != "files"}}}
pm = {"suites": {"x": {"seconds": 280, "measured_seconds": 2400}, "y": {"seconds": 1000}, "z": {"seconds": 1000}}}
check("shard plan: a suite that timed out measured is planned by its measured time, not the plain one it was rerun in (it fills a shard alone)",
      sorted(map(sorted, sm.shard_plan(["x", "y", "z"], 2, pm))) == [["x"], ["y", "z"]], sm.shard_plan(["x", "y", "z"], 2, pm))
# The gate's shards run plain, so their plan balances by `plain_seconds` (a traced run takes two to four times as long, by suite): `install` traced 830 s, plain 140 s.
tr = {"install": 830, "client_items": 269, "item_open": 188, "frontdoor_units": 157, "b1": 120, "b2": 110, "b3": 100, "b4": 90}
pl_s = {"install": 140, "client_items": 51, "item_open": 35, "frontdoor_units": 41, "b1": 60, "b2": 55, "b3": 50, "b4": 45}
old_map = {"suites": {k: {"seconds": v} for k, v in tr.items()}}
new_map = {"suites": {k: {"seconds": v, "plain_seconds": pl_s[k]} for k, v in tr.items()}}
def shard_load(pl, t): return max(sum(t[k] for k in p) for p in pl)
p_new, p_old, p_traced = sm.shard_plan(list(tr), 3, new_map, plain=True), sm.shard_plan(list(tr), 3, old_map, plain=True), sm.shard_plan(list(tr), 3, new_map)
check("shard plan: a map with plain times plans by them: it differs from the plan by the traced times, and its slowest shard is shorter in plain seconds",
      p_new != p_traced and shard_load(p_new, pl_s) < shard_load(p_traced, pl_s), (p_new, p_traced, shard_load(p_new, pl_s), shard_load(p_traced, pl_s)))
check("shard plan: an old map (no plain_seconds) plans as before, plain or not: by its seconds",
      p_old == sm.shard_plan(list(tr), 3, old_map) and p_traced == sm.shard_plan(list(tr), 3, {"suites": {k: {"seconds": v} for k, v in tr.items()}}), (p_old, p_traced))
mixed = {"suites": {**new_map["suites"], "b4": {"seconds": 90}}}
check("shard plan: a suite with no plain time (and one the map lacks) is still planned beside the others that have one",
      sorted(x for p in sm.shard_plan([*tr, "fresh"], 3, mixed, plain=True) for x in p) == sorted([*tr, "fresh"]), sm.shard_plan([*tr, "fresh"], 3, mixed, plain=True))
check("shard plan: every suite is in exactly one shard, by plain times, by traced times and with no map",
      all(sorted(x for p in pl for x in p) == sorted(tr) for pl in (p_new, p_old, p_traced, sm.shard_plan(list(tr), 3, None, plain=True))), (p_new, p_old))
# The plan balances by what the merge queue's own runs measured: the median of the newest runs' per-suite times, not the map's (measured on another runner, and with no time for a new suite).
# A fixture: the map overstates the five big suites (200 s, really 120 s) and lacks one that is the heaviest of all (400 s, new since the map). Planned by the map alone, the heavy new suite counts as a median one and
# lands on a shard that already holds a big suite; planned by the recent runs it fills a shard alone.
RB = {f"big{i}": 120 for i in range(5)}; RS = {f"small{i:02d}": 10 for i in range(30)}
REAL_T = {**RB, **RS, "heavy_new": 400}
RUNS = [{"kind": sm.RUN_REPORT, "commit": "a" * 40, "suites": {k: {"ok": True, "seconds": v + d} for k, v in REAL_T.items()}} for d in (-4, 0, 3, 90)]   # one run is slow (a busy runner): the median shrugs it off
MAP_F = {"suites": {**{k: {"seconds": 200} for k in RB}, **{k: {"seconds": 10} for k in RS}}}
def holds(f):
    try: return bool(f())
    except Exception: return False
def attempt(f):
    try: return f()
    except Exception as e: return f"{type(e).__name__}: {e}"
ideal = sum(REAL_T.values()) / 3
def real_max(pl): return max(sum(REAL_T[k] for k in p) for p in pl)
p_map = sm.shard_plan(list(REAL_T), 3, MAP_F)
p_rec = attempt(lambda: sm.shard_plan(list(REAL_T), 3, MAP_F, recent=sm.recent_medians(RUNS)))
check("shard plan: by the map alone, a heavy suite the map lacks lands beside a big one: the slowest real shard is over 10% above the ideal (the case this fixes)",
      real_max(p_map) > 1.10 * ideal, (real_max(p_map), ideal))
check("shard plan: by the median of the recent runs, the slowest real shard is within 10% of the ideal, and every suite is in exactly one shard",
      isinstance(p_rec, list) and real_max(p_rec) <= 1.10 * ideal and sorted(x for p in p_rec for x in p) == sorted(REAL_T), (p_rec, ideal))
check("recent_medians: the median of each suite's times over the runs (a slow run does not move it); a failed entry and a bad time count for nothing",
      holds(lambda: sm.recent_medians(RUNS)["big0"] == 121.5
            and sm.recent_medians([{"suites": {"a": {"ok": False, "seconds": 9}, "b": {"ok": True, "seconds": -1}, "c": {"ok": True, "seconds": "x"}, "d": {"ok": True, "seconds": 7}}}]) == {"d": 7.0}),
      attempt(lambda: sm.recent_medians(RUNS)))
check("shard plan: a suite that no recent run timed is planned by the map's time scaled to the runs' (never 0), and one neither knows by the median of the known",
      attempt(lambda: sm.shard_plan(["a", "b", "c", "n"], 2, {"suites": {"a": {"seconds": 100}, "b": {"seconds": 50}, "c": {"seconds": 10}}}, recent={"a": 50.0, "b": 25.0})) == [["a", "c"], ["b", "n"]],
      attempt(lambda: sm.shard_plan(["a", "b", "c", "n"], 2, {"suites": {"a": {"seconds": 100}, "b": {"seconds": 50}, "c": {"seconds": 10}}}, recent={"a": 50.0, "b": 25.0})))
check("shard plan: with the same inputs the plan is the same (deterministic), recent times or not",
      attempt(lambda: sm.shard_plan(list(REAL_T), 3, MAP_F, recent=sm.recent_medians(RUNS))) == p_rec and sm.shard_plan(list(REAL_T), 3, MAP_F) == p_map, None)
check("carried: a clean entry is kept with the commit of its map; an unclean one gives up the carry it has; none for one that failed plainly, lacks a file half, has no carry or is unknown",
      sm.carried(pv, "clean") == {**{k: cl[k] for k in sm.CARRY_KEYS}, "at": "c" * 40} and sm.carried(pv, "bad") == {**cl, "at": "d" * 40}
      and all(sm.carried(pv, n) is None for n in ("bad0", "gone", "nofiles", "nosuch")) and sm.carried(None, "clean") is None, [sm.carried(pv, n) for n in pv["suites"]])
_tracked = ["a.py", "t/x.py", "t/y.py", "p/q.py", "p/sub/r.py", "d/n.md"]
_globs = [sm.globbed(r, _tracked) for r in (["a.py", "t/x.py", "p/q.py", "d/n.md"], _tracked, ["p/sub/r.py", "t/y.py"], [])] + [sm.globbed(["d/n.md"], ["d/n.md"])]
check("globbed: the folders whose every .py file was read, \"\" the top and a subfolder one of its own, \"*\" when that is each folder that holds one; nothing for none read, or none held",
      _globs == [["", "p"], ["", "p", "p/sub", "t", "*"], ["p/sub"], [], []], _globs)
log = T / "strace.log"
log.write_text(textwrap.dedent(f"""\
    100 execve("{sys.executable}", ["python", "x"], 0x0 /* 1 vars */) = 0
    100 clone3({{flags=CLONE_VM|CLONE_THREAD|CLONE_SIGHAND, exit_signal=0}} <unfinished ...>
    100 <... clone3 resumed> => {{parent_tid=[101]}}, 88) = 101
    101 openat(AT_FDCWD<{R}>, "mod.py", O_RDONLY|O_CLOEXEC) = 3<{R}/mod.py>
    100 clone(child_stack=NULL, flags=CLONE_CHILD_CLEARTID|SIGCHLD, child_tidptr=0x0) = 200
    200 execve("/usr/bin/python3", ["python3", "-c", "import mod"], 0x0 /* 1 vars */) = 0
    200 newfstatat(AT_FDCWD<{R}>, "{R}/newmod.py", {{st_mode=S_IFREG|0664, st_size=1, ...}}, 0) = 0
    100 newfstatat(AT_FDCWD<{R}>, "data.txt", 0x7ffd, 0) = -1 ENOENT (No such file or directory)
    100 openat(AT_FDCWD<{R}>, "{R}/docs", O_RDONLY|O_NONBLOCK|O_CLOEXEC|O_DIRECTORY) = 4<{R}/docs>
    100 openat(AT_FDCWD<{R}>, "/etc/passwd", O_RDONLY) = 3</etc/passwd>
"""))
files, whole, dirs, unm = sm.read_strace(str(log), {"mod.py", "newmod.py", "data.txt", "docs/new.md"}, {"", "docs"}, {"100"})
check("strace log: a thread's text read counts for its measured process", "mod.py" in whole, whole)
check("strace log: a Python that left no coverage data (system python3) has its files whole", "newmod.py" in whole and unm == ["200"], (whole, unm))
check("strace log: a failed lookup of a tracked file is a touch, a listed directory is kept, paths outside are not",
      files == {"data.txt"} and dirs == {"docs"}, (files, dirs))
check("scopes: nested functions and methods are named; a def line is its parent's (a method's: the class body, module level)", (lambda b: (b[0][7], b[0][8]))(sm.scopes("def a():\n    x = 1\n    def b():\n        return 2\n    return b\nclass C:\n    def m(self):\n        return 3\n")) == ("", "C.m")
      and sm.scopes("def a():\n    x = 1\n    def b():\n        return 2\n")[0][3] == "a" and sm.scopes("def a():\n    x = 1\n    def b():\n        return 2\n")[0][4] == "a.<locals>.b", None)

# ---- a CI cancel, as the runner does it: SIGINT to the step's top process alone, SIGTERM 7.5 s later, a kill 2.5 s after that
# (actions/runner ProcessInvoker.cs), never to its process group. A checkout of its own with the real tests/run-suite, pyproject and
# lock, so the chain is CI's: exec uv run → suitemap.py → timeout (→ strace) → run-suite → uv → the suite.
import re, signal, time
STEP = "exec uv run --locked --only-group tests python tests/suitemap.py"
wf = open(os.path.join(SCR, "..", ".github", "workflows", "tests.yml"), encoding="utf-8").read().split("\n")
at = [i for i, l in enumerate(wf) if re.search(r"\bsuitemap\.py (run|measure) ", l)]
last = [next((len(l) - len(l.lstrip()) < len(wf[i]) - len(wf[i].lstrip()) for l in wf[i + 1:] if l.strip()), True) for i in at]
# four steps run a suite: a small PR's selection (run), a manual run of named suites (run), a shard's list (run --report, in the measure job: every event that shards runs plainly) and the fast lane's few (run, in fast-check); the map's own measuring is suitemap-refresh.yml's
check("tests.yml: every suite step ends with `exec uv run … suitemap.py run|measure`: without exec, a cancel's signal stops at the step's shell",
      len(at) == 5 and all(re.match(r"\s*(run:\s*)?" + re.escape(STEP) + r" (run|measure) ", wf[i]) for i in at) and all(last), [wf[i] for i in at])

# ---- main's measured run in shards (Mon Nov 2nd 2026): every suite of this checkout in exactly one shard, with and without a map; the workflow's matrix agrees
import yaml
REAL_ENV = {k: v for k, v in ENV.items() if k != "SUITEMAP_ROOT"}   # the real checkout: the suites CI shards
def real(*a): return subprocess.run([sys.executable, os.path.join(SCR, "suitemap.py"), *a], capture_output=True, text=True, env=REAL_ENV)
every = real("list").stdout.split()
def plan_of(*extra): return [real("shard", "--of", str(sm.SHARDS), "--index", str(i), *extra).stdout.split() for i in range(sm.SHARDS)]
def once(plan): return sorted(x for p in plan for x in p) == sorted(every) and len(every) > sm.SHARDS
nomap = plan_of()
check(f"shards: with no map, every suite of this checkout is in exactly one of the {sm.SHARDS} shards, and none is empty", once(nomap) and all(nomap), [len(p) for p in nomap])
check("shards: with no map the plan is a stable hash of the name (the same twice)", plan_of() == nomap)
TIMES = T / "times.json"   # measured times for all but the first suite (a new one: counted as the median)
TIMES.write_text(json.dumps({"format": sm.FORMAT, "commit": "f" * 40, "suites": {n: {"seconds": 5 + (i * 37) % 300} for i, n in enumerate(every) if i}}))
timed = plan_of("--map", str(TIMES))
# The CLI: `plan --runs-dir D` reads the reports of the runs in D (a folder a run); too few runs, or an unreadable folder, plans by the newest map and says so on stderr, exit 0.
RD = T / "recent-runs"
for i in range(3):
    (RD / f"run{i}").mkdir(parents=True)
    (RD / f"run{i}" / "run-0.json").write_text(json.dumps({"kind": sm.RUN_REPORT, "commit": "a" * 40, "suites": {n: {"ok": True, "seconds": 500.0 if j == 3 else 1.0} for j, n in enumerate(every)}}))
r_on = real("plan", "--of", str(sm.SHARDS), "--map", str(TIMES), "--runs-dir", str(RD))
heavy = every[3]
check("plan --runs-dir: a suite the recent runs time at 500 s is alone in its shard, and stderr says the plan is by the recent runs",
      r_on.returncode == 0 and any(l.split("=", 1)[1].split() == [heavy] for l in r_on.stdout.splitlines() if l.startswith("shard")) and "median of the last 3 runs" in r_on.stderr, (r_on.returncode, r_on.stdout[:300], r_on.stderr[-400:]))
base_out = real("plan", "--of", str(sm.SHARDS), "--map", str(TIMES)).stdout
for label, d in (("too few runs", T / "recent-one"), ("a folder that does not exist", T / "recent-none")):
    if d.name == "recent-one": (d / "run0").mkdir(parents=True); (d / "run0" / "run-0.json").write_text((RD / "run0" / "run-0.json").read_text())
    r_off = real("plan", "--of", str(sm.SHARDS), "--map", str(TIMES), "--runs-dir", str(d))
    check(f"plan --runs-dir: {label}: the plan is the newest map's, exit 0, and stderr says the recent times were not used",
          r_off.returncode == 0 and r_off.stdout == base_out and "not used" in r_off.stderr, (r_off.returncode, r_off.stderr[-400:]))
secs = {n: 5 + (i * 37) % 300 for i, n in enumerate(every) if i}; med = sorted(secs.values())[len(secs) // 2]
loads = [sum(secs.get(n, med) for n in p) for p in timed]
check("shards: with a map, every suite is in exactly one shard, and the shards' measured times differ by no more than the longest suite",
      once(timed) and max(loads) - min(loads) <= max(secs.values()), loads)
check("shards: an index outside 0..N-1 is refused", real("shard", "--of", "6", "--index", "6").returncode == 2)
# The plan against the shape of main's real measured times (the 20 longest suites of the map saved by the run of Thu Nov 12th 2026, in seconds, and 193 short ones of 3.5 s each).
# Then `release` (872) and `release_queue` (700) were measured with coverage in every Python start of release.sh's stubs and took three times their plain time: each sat alone in a shard
# and set main's wall time, the other four shards finishing at 417. The plan is a longest-first fill, so a suite longer than a sixth of the total cannot be balanced by any plan: the
# fix is in the suite's own time (tests/_release_harness.py ENV0), and this check keeps the plan honest for the shape after it: no shard planned over BALANCE times the median shard.
BALANCE = 1.15
REC = dict(release=872, release_queue=700, suitemap=144, pilot=132, locale=96, clean_text=93, page_currency=87, install=62, mq_replay_run=59, runners=47, audit_run=45, page_debt=33,
           puller_reload=33, ask_leaves=32, handoff=27, router_live=25, update=23, project_verbs=21, mq_replay=20, tool_text=20, **{f"short{i}": 3.5 for i in range(193)})
def planned(table, extra=()):
    """(the lists, each shard's planned seconds) for a map of `table`, planning also the names in `extra` that the map does not know (new suites)"""
    pl = sm.shard_plan([*table, *extra], sm.SHARDS, {"suites": {n: {"seconds": v} for n, v in table.items()}})
    return pl, [sum(table.get(n, 0) for n in p) for p in pl]
def median(xs): return sorted(xs)[len(xs) // 2]
for label, table in (("as recorded, release and release_queue measured at three times their plain time", REC),
                     ("with release and release_queue at their plain time (about 300 s and 260 s)", {**REC, "release": 300, "release_queue": 260})):
    pl, ld = planned(table, extra=("new_a", "new_b"))
    check(f"shard balance ({label}): every suite, and the two the map does not know, is in exactly one shard",
          sorted(x for p in pl for x in p) == sorted([*table, "new_a", "new_b"]) and all(pl), [len(p) for p in pl])
    if table is REC:
        check("shard balance (as recorded): the plan cannot go below the longest suite when it is over a sixth of the total: release alone fills a shard at 872 s, over twice the median shard (why the suite's own time was cut)",
              max(ld) == 872 and max(ld) > 2 * median(ld) and sum(1 for p in pl if "release" in p) == 1 and ["release"] in pl, ld)
    else:
        check(f"shard balance ({label}): no shard is planned over {BALANCE} times the median shard", max(ld) <= BALANCE * median(ld), ld)
y = yaml.safe_load(open(os.path.join(SCR, "..", ".github", "workflows", "tests.yml"), encoding="utf-8"))
SUITES_NAME = "${{ github.event.pull_request.draft == true && 'draft check (suites not run)' || 'suites' }}"
pj, mj, uj = y["jobs"]["shards"], y["jobs"]["measure"], y["jobs"]["suites"]
plan_step = next(st for st in pj["steps"] if st.get("id") == "plan")
measure_step = next(st for st in mj["steps"] if st.get("name") == "run this shard's suites")
suites_steps = [st.get("name") for st in uj["steps"]]
prj = y["jobs"]["proof"]
check(f"tests.yml: the shards need the proof job and the measure job the proof and the plan, as a matrix the plan hands on (0..{sm.SHARDS - 1} for a whole run) with fail-fast off; both carry `!cancelled()` (the proof job is skipped on every event but main's push, and a skipped need skips what needs it)",
      pj["needs"] == ["route", "proof", "changes"] and mj["needs"] == ["route", "proof", "shards"] and "!cancelled()" in pj["if"] and "!cancelled()" in mj["if"] and "needs.shards.result == 'success'" in mj["if"]
      and mj["strategy"]["matrix"] == "${{ fromJSON(needs.shards.outputs.matrix) }}" and json.loads(next(l for l in real("plan", "--of", str(sm.SHARDS)).stdout.splitlines() if l.startswith("matrix=")).split("=", 1)[1]) == {"shard": list(range(sm.SHARDS))} and mj["strategy"]["fail-fast"] is False, (mj.get("strategy"), mj.get("needs"), pj.get("needs")))
# one plan: made once, in the shards job, from the map, handed on as six outputs; every shard of the matrix runs the list it is given and plans nothing
check(f"tests.yml: the plan is made once, by the shards job: `suitemap.py plan --of {sm.SHARDS}` with the cached map, and its {sm.SHARDS} lists are the job's outputs",
      f"suitemap.py plan --of {sm.SHARDS} " in plan_step["run"] and "--map .suitemap/map.json" in plan_step["run"] and "GITHUB_OUTPUT" in plan_step["run"]
      and {k: v for k, v in pj["outputs"].items() if k.startswith("shard")} == {f"shard{i}": "${{ steps.plan.outputs.shard%d }}" % i for i in range(sm.SHARDS)}, (plan_step["run"], pj.get("outputs")))
# a pull request's selection (a large one runs in these same shards): made once, in the shards job, and handed on as two more outputs; the shards' lists are of that selection alone
select_step = next(st for st in pj["steps"] if st.get("id") == "select")
check("tests.yml: the shards job makes a pull request's selection once (the `select` step, for a pull request only, `suitemap.py select --map .suitemap/map.json --to HEAD --base HEAD^1`, a failure of it is every suite) and hands it on as `selected`, with `large` from the plan",
      [k for k in pj["outputs"] if not k.startswith("shard")] == ["matrix", "large", "selected"] and "steps.plan.outputs.large" in pj["outputs"]["large"] and "steps.select.outputs.selected" in pj["outputs"]["selected"]
      and select_step["if"].strip() == "github.event_name == 'pull_request' || github.event_name == 'merge_group'" and "suitemap.py select --map .suitemap/map.json --to HEAD --base \"$base\" $slice)" in select_step["run"] and "base=HEAD^1" in select_step["run"] and "sel=all" in select_step["run"]
      and plan_step["env"]["SELECTED"] == "${{ steps.select.outputs.selected }}" and "--only $SELECTED" in plan_step["run"] and "pull_request" in plan_step["run"], (select_step, plan_step))
check("tests.yml: every shard runs the list the plan job gave it (its own output, by the matrix index) and plans nothing, PLAINLY on every event: `suitemap.py run -T \"$SUITE_T\" --report .suitemap/run-<shard>.json`: no measure, no --prev, no strace, no map or cache read in the shard",
      measure_step["env"]["SELECTED"] == "${{ needs.shards.outputs[format('shard{0}', matrix.shard)] }}" and "if" not in measure_step and "$SELECTED" in measure_step["run"]
      and re.search(r"exec uv run --locked --only-group tests python tests/suitemap\.py run -T \"\$SUITE_T\" --report \"\.suitemap/run-\$SHARD\.json\" \$SELECTED", measure_step["run"])
      and "measure" not in measure_step["run"] and mj["env"]["SUITE_T"] == 900 and "MEASURE_T" not in mj["env"]
      and not any(re.search(r"suitemap\.py (shard|plan|measure)\b|--prev|strace|actions/cache", st.get("run", "") + " " + st.get("uses", "")) or st.get("name") == "the suite map" for st in mj["steps"])
      and not any(re.search(r"suitemap\.py (shard|plan)\b", st.get("run", "")) for st in uj["steps"]), (measure_step, [st.get("name") for st in mj["steps"]]))
report_step = next(st for st in mj["steps"] if st.get("name") == "hand the shard's report on")
check("tests.yml: a shard hands its report on as the artifact suiterun-shard-<n> (hidden folder, kept a day, replaced on a re-run), whatever the suites did, on every event but a pull request (whose judge reads job results alone)",
      report_step["uses"].startswith("actions/upload-artifact@") and report_step["with"]["name"] == "suiterun-shard-${{ matrix.shard }}" and report_step["with"]["path"] == ".suitemap/run-${{ matrix.shard }}.json"
      and report_step["with"]["include-hidden-files"] is True and report_step["with"]["overwrite"] is True and report_step["with"]["retention-days"] == 2
      and report_step["if"].startswith("always()") and "github.event_name != 'pull_request'" in report_step["if"], report_step)
check("tests.yml: the suites job waits for the proof, the plan and the shards and keeps the step release.sh reads, after the shards' reports and the check that every suite ran; it is never skipped (`!cancelled()`), and is named `suites` except on a draft",
      sorted(uj["needs"]) == ["changes", "client-probe", "fast-check", "measure", "proof", "route", "shards", "start-set"] and uj["if"].replace("${{", "").replace("}}", "").strip() == "!cancelled()" and uj["name"] == SUITES_NAME
      and suites_steps.index("the shards' reports") < suites_steps.index("check that every suite ran") < suites_steps.index("run every suite, measured"), (uj.get("needs"), suites_steps))
reports_step = next(st for st in uj["steps"] if st.get("name") == "the shards' reports")
check_step = next(st for st in uj["steps"] if st.get("name") == "check that every suite ran")
check("tests.yml: the shards' reports are downloaded (every artifact suiterun-shard-*, merged into one folder) and checked by `suitemap.py complete` over every file in it; a missing folder or no report fails the check, which the verdict step reads (continue-on-error, so the verdict names what is wrong)",
      reports_step["uses"].startswith("actions/download-artifact@") and reports_step["with"]["pattern"] == "suiterun-shard-*" and reports_step["with"]["merge-multiple"] is True and reports_step["with"]["path"] == ".suitemap/ran"
      and check_step["id"] == "check" and check_step["continue-on-error"] is True and check_step["if"] == reports_step["if"]
      and "suitemap.py complete ${ONLY:+--only \"$ONLY\"} \"$@\"" in check_step["run"] and ".suitemap/ran/run-*.json" in check_step["run"] and "no shard handed on a report" in check_step["run"], (reports_step, check_step))
verdict = next(st for st in uj["steps"] if st.get("name") == "run every suite, measured")
check("tests.yml: the verdict step reads the proof, the plan, the shards and the check that every suite ran, and nothing else",
      all(verdict["env"].get(v, "") == "${{ " + k + " }}" for k, v in (("needs.proof.outputs.proven", "PROVEN"), ("needs.proof.outputs.run_id", "RUN_ID"),
                                                                    ("needs.shards.result", "PLAN"), ("needs.measure.result", "SHARDS"), ("steps.check.outcome", "CHECKED"), ("needs.changes.outputs.fast", "FAST"))) and len(verdict["env"]) == 6, verdict.get("env"))
# The verdict step is what keeps a skipped or failed shard from passing the required check: a skipped job counts as passing, so the step's shell is run here with each
# combination of what it reads. Proven: passes at once, saying which run proved it. Otherwise: the plan, every shard and the check must each be `success`, and an all-skipped run (what an event that skipped its jobs would show) fails.
def verdict_rc(**env):
    e = {"PATH": os.environ["PATH"], "PROVEN": "", "RUN_ID": "", "PLAN": "skipped", "SHARDS": "skipped", "CHECKED": "skipped", **env}
    r = subprocess.run(["bash", "-e", "-c", verdict["run"]], capture_output=True, text=True, env=e)
    return r.returncode, r.stdout + r.stderr
ok3 = dict(PLAN="success", SHARDS="success", CHECKED="success")
vr = {"proven": verdict_rc(PROVEN="true", RUN_ID="9"), "unproven, all passed": verdict_rc(PROVEN="false", **ok3), "no proof job (an entry), all passed": verdict_rc(PROVEN="", **ok3), "all skipped": verdict_rc(),
      **{f"{k} {v}": verdict_rc(**{**ok3, k: v}) for k in ("PLAN", "SHARDS", "CHECKED") for v in ("failure", "skipped", "cancelled")}}
check("verdict step: a proven commit passes at once, says which merge-queue run proved it and that nothing was run here",
      vr["proven"][0] == 0 and "merge-queue run 9" in vr["proven"][1] and "nothing was run here" in vr["proven"][1], vr["proven"])
check("verdict step: without a proof, the plan, the shards and the check that every suite ran must each be `success`; any one failed, skipped or canceled fails it, and so does an all-skipped run (a skipped job counts as passing, this step does not)",
      vr["unproven, all passed"][0] == 0 and vr["no proof job (an entry), all passed"][0] == 0 and vr["all skipped"][0] == 1
      and all(v[0] == 1 for k, v in vr.items() if k.split()[0] in ("PLAN", "SHARDS", "CHECKED")), {k: v[0] for k, v in vr.items()})
# release.sh can use either of two merge queues: GitHub's (the default; its entries are the `merge_group` event) or salamander's own (`salamander mq`, used when the host file says mode on; its entry branches are queue/**). Neither is retired, and both get the same run.
# The salamander queue's branches (Mon Nov 2nd 2026, changed Tue Nov 3rd 2026): a push to queue/** gets a pull request's run (the selection, no shards), as .github/mergequeue.toml's `suites = "select"` says;
# main's push keeps the full run (plain, as the queue's). The workflow's `if:` expressions are evaluated for each kind of event, so a workflow and a rules file that disagree fail here.
import tomllib
push_on = y[True]["push"]["branches"]   # YAML 1.1 reads the key `on` as True
mq = tomllib.load(open(os.path.join(SCR, "..", ".github", "mergequeue.toml"), "rb"))
def holds(expr, event, ref, proven=False, large=False, shards_ok=True, ready=False, draft=False):
    """the value of an `if:` expression of tests.yml for an event, a ref and the proof job's verdict: the subset of the expression language the file uses (== and != on github.event_name and github.ref, startsWith(github.ref, …), &&, ||, parentheses, always(), !cancelled(), `hashFiles(…) != ''`, taken as true: the map exists, `needs.proof.outputs.proven == 'true'` read as `proven`, `needs.shards.result == 'success'` as `shards_ok`, `needs.changes.result == 'success'` as true, `needs.shards.outputs.large (==|!=) 'true'` as `large` (the plan job's verdict on a pull request's selection), `runner.environment == 'github-hosted'` as true, and a step's outcome or output named in a comparison taken as the success path)"""
    e = " ".join(str(expr).split("#")[0].replace("${{", " ").replace("}}", " ").split())
    e = e.replace("!cancelled()", "True").replace("always()", "True")
    e = re.sub(r"hashFiles\([^)]*\) != ''", "True", e)
    e = re.sub(r"startsWith\(github\.ref, '([^']*)'\)", lambda m: repr(ref.startswith(m.group(1))), e)
    e = re.sub(r"github\.event\.pull_request\.draft == false && github\.event\.action != 'synchronize'", repr(bool(ready)), e)   # the one full run of a ready pull request (not a draft, and not a push to it): `ready`
    e = e.replace("github.event.pull_request.draft != true", repr(not draft))
    if "pull_request.draft" in e: raise ValueError(f"a draft test outside the full-run form: {expr!r}")
    e = re.sub(r"github\.event_name (==|!=) '([^']*)'", lambda m: repr((event == m.group(2)) == (m.group(1) == "==")), e)
    e = re.sub(r"github\.ref (==|!=) '([^']*)'", lambda m: repr((ref == m.group(2)) == (m.group(1) == "==")), e)
    e = re.sub(r"needs\.proof\.outputs\.proven (==|!=) 'true'", lambda m: repr(bool(proven) == (m.group(1) == "==")), e)
    e = re.sub(r"needs\.changes\.outputs\.fast (==|!=) 'true'", lambda m: repr(m.group(1) == "!="), e)   # every event below is judged as the full path: `fast` is not true (the fast lane has its own suite, tests/fast_lane_scenario.py)
    e = re.sub(r"needs\.shards\.result == 'success'", repr(bool(shards_ok)), e)
    e = re.sub(r"needs\.changes\.result == 'success'", "True", e)
    e = re.sub(r"needs\.shards\.outputs\.large (==|!=) 'true'", lambda m: repr(bool(large) == (m.group(1) == "==")), e)
    e = re.sub(r"runner\.environment (==|!=) 'github-hosted'", lambda m: repr(m.group(1) == "=="), e)   # the runner the file's jobs are judged on is a hosted one
    e = re.sub(r"steps\.\w+\.outcome == 'success'", "True", e)
    e = re.sub(r"steps\.\w+\.outputs\.\w+ != ''", "True", e)
    e = e.replace("&&", " and ").replace("||", " or ")
    if re.sub(r"True|False|and|or|\(|\)|\s", "", e):
        raise ValueError(f"an `if:` outside the subset this test reads: {expr!r} -> {e!r}")
    return eval(e, {"__builtins__": {}})
EVENTS = {"a pull request": ("pull_request", "refs/pull/7/merge", False), "a large pull request": ("pull_request", "refs/pull/7/merge", False, True),
          "a ready pull request": ("pull_request", "refs/pull/7/merge", False, False, True, True),   # not a draft, opened, reopened or marked ready: its first run selects as a draft's and a push's do (a small selection here; a large one is checked below)   # a pull request whose selection is small, and one whose selection the plan job calls large (SHARD_MIN suites or more)
          "a push to main": ("push", "refs/heads/main", False),   # main's push the merge queue did not prove: the proof job said `proven` is not true
          "a proven push to main": ("push", "refs/heads/main", True),   # main's push whose commit the merge queue proved (the proof job's output `proven` is true)
          "a push to a queue branch": ("push", "refs/heads/queue/main/g1", False), "a manual run": ("workflow_dispatch", "refs/heads/some-branch", False),   # a push to a queue branch: the salamander merge queue's entry branch
          "a manual run on a queue branch": ("workflow_dispatch", "refs/heads/queue/main/g1", False),
          "a merge-queue entry": ("merge_group", "refs/heads/gh-readonly-queue/main/pr-7-0123456789abcdef0123456789abcdef01234567", False)}   # GitHub's merge queue (the default one release.sh uses): its own branch, not a push
MEASURED_ONLY = ["the shards' reports", "check that every suite ran", "run every suite, measured"]   # the steps of the full run's verdict (the name "run every suite, measured" is kept for release.sh; nothing is measured in tests.yml)
SHARDS_REPORTS = ["the shards' reports", "check that every suite ran"]   # a proven push to main has no shards, so no reports to download and check
SELECTION, MANUAL = "run the suites the change reaches", "run the suites named, or every suite"
SHARDED = "run the selection, sharded"   # a large pull request selection's verdict, in the suites job
def what_runs(event, ref, proven=False, large=False, shards_ok=True, ready=False, draft=False):
    step = {st.get("name"): holds(st.get("if", "True"), event, ref, proven, large, ready=ready, draft=draft) for st in uj["steps"]}
    return {"proof": holds(prj.get("if", "True"), event, ref, proven, large, ready=ready, draft=draft), "shards": holds(pj.get("if", "True"), event, ref, proven, large, ready=ready, draft=draft), "measure": holds(mj.get("if", "True"), event, ref, proven, large, ready=ready, draft=draft),
            "suites job": holds(uj["if"], event, ref, proven, large, ready=ready, draft=draft), "measured steps": [n for n in MEASURED_ONLY if step[n]], "selection": step[SELECTION], "manual": step[MANUAL], "sharded": step[SHARDED]}
def expected(kind, queue_suites):
    return {**expected_before(kind, queue_suites), "sharded": kind == "a large pull request"}
def expected_before(kind, queue_suites):
    """what each kind of event must run: a merge-queue entry the full plain run with its check that every suite ran, main's push the full run too unless the queue proved the commit (then the proof job and the verdict step alone: no shards),
    a pull request and a manual run as ever; a queue branch by the rules file's `suites`"""
    full = {"shards": True, "measure": True, "suites job": True, "selection": False, "manual": False}
    if kind == "a push to a queue branch" and queue_suites == "all":   # main's run whole
        return {"proof": False, **full, "measured steps": list(MEASURED_ONLY)}
    if kind == "a push to main":   # not proven: the proof job runs and finds no green merge-queue run of the commit, and the whole run follows
        return {"proof": True, **full, "measured steps": list(MEASURED_ONLY)}
    if kind == "a proven push to main":   # the proof job, then the suites job alone: it runs no suite and says which merge-queue run proved the commit
        return {"proof": True, "shards": False, "measure": False, "suites job": True, "selection": False, "manual": False, "measured steps": [n for n in MEASURED_ONLY if n not in SHARDS_REPORTS]}
    if kind == "a merge-queue entry":   # the gate: every suite, plainly, in shards, and the check that every suite ran once and none failed
        return {"proof": False, **full, "measured steps": list(MEASURED_ONLY)}
    if kind in ("a pull request", "a ready pull request"):   # a small selection (a ready pull request's first run too: only the merge queue's run is every suite): the plan job makes it and the suites job runs it, no shard
        return {"proof": False, "shards": True, "measure": False, "suites job": True, "measured steps": [], "selection": True, "manual": False}
    if kind == "a large pull request":   # a large selection: the plan job, the six shards (plain), and the suites job only judging them
        return {"proof": False, "shards": True, "measure": True, "suites job": True, "measured steps": [], "selection": False, "manual": False}
    manual = kind.startswith("a manual run")   # on any ref, a queue branch's included: the manual step alone, never the selection too
    return {"proof": False, "shards": False, "measure": False, "suites job": True, "measured steps": [], "selection": not manual, "manual": manual}
check("mergequeue.toml and tests.yml agree on the queue: `suites` is all or select, queue_prefix starts with the `queue/` the push trigger lists and ends with /, and the check mq reads (`required`) is the job named `suites`",
      mq.get("suites") in ("all", "select") and push_on == ["main", "queue/**"] and mq["queue_prefix"].startswith("queue/") and mq["queue_prefix"].endswith("/")
      and "suites" in mq["required"] and "suites" in y["jobs"] and uj["name"] == SUITES_NAME, (mq.get("suites"), push_on, mq.get("queue_prefix"), mq.get("required")))
# the salamander queue runs as a chain (each PR an entry stacked on the one ahead, all tested at once): the rules file pins it, and carries none of the retired group keys (group_max, bisect), which salamander only warns about
check("mergequeue.toml: the queue runs as a chain, its entries keep the queue/ prefix, and the check mq reads is still `suites`",
      mq.get("queue_mode") == "chain" and mq["queue_prefix"].startswith("queue/") and mq["queue_prefix"].endswith("/") and "suites" in mq["required"] and mq.get("base") == "main", mq)
check("mergequeue.toml: no retired group keys (group_max, bisect), and inflight_max, when set, is mq's 1 to 16",
      "group_max" not in mq and "bisect" not in mq and (("inflight_max" not in mq) or (isinstance(mq["inflight_max"], int) and not isinstance(mq["inflight_max"], bool) and 1 <= mq["inflight_max"] <= 16)), mq)
check("mergequeue.toml: the snapshot-only conflict hook is still there for the chain's build and merge steps (on_conflict, with conflict_paths naming only the generated snapshot)",
      isinstance(mq.get("on_conflict"), str) and "tool_text.py update" in mq["on_conflict"] and all(p.startswith("tests/tool_text.snapshot/") for p in mq.get("conflict_paths") or [""]), mq)
got = {k: what_runs(*ev) for k, ev in EVENTS.items()}
drafted = what_runs("pull_request", "refs/pull/7/merge", shards_ok=False, draft=True)
check("tests.yml runs for a draft pull request no shard plan, no shard, no selection and no start set: the suites job alone, for its lint-class steps",
      drafted == {"proof": False, "shards": False, "measure": False, "suites job": True, "measured steps": [], "selection": False, "manual": False, "sharded": False}
      and all("github.event.pull_request.draft != true" in y["jobs"][j]["if"] for j in ("changes", "shards", "start-set", "client-probe")), drafted)
for kind in EVENTS:
    want = expected(kind, mq["suites"] if kind == "a push to a queue branch" else None)
    check(f"tests.yml runs for {kind} what mergequeue.toml (suites = {mq['suites']!r}) says: proof job {'yes' if want['proof'] else 'no'}, shard plan and shards {'yes' if want['shards'] else 'no'}, selection step {'yes' if want['selection'] else 'no'}, steps of the full run's verdict {len(want['measured steps'])} of {len(MEASURED_ONLY)}",
          got[kind] == want, (got[kind], want))
check("…the two settings of `suites` expect different runs for a queue branch (so the check above fails when the file and the workflow disagree), and a queue branch with select runs no shard and no step of the full run's verdict, only the selection in the `suites` job",
      expected("a push to a queue branch", "select") != expected("a push to a queue branch", "all")
      and (mq["suites"] != "select" or (not got["a push to a queue branch"]["shards"] and got["a push to a queue branch"]["measured steps"] == [] and got["a push to a queue branch"]["selection"])), got["a push to a queue branch"])
def pool(expr, event, ref, hosted_var, hosted_input, heavy_var=None, light_var=None, fork=False, queue_var=None):
    """the labels a `runs-on:` expression gives: GitHub's && and || return an operand like Python's and/or, so the file's `A && 'x' || B && C && 'y' || 'z'` shape is evaluated as it stands, then fromJSON"""
    e = " ".join(str(expr).replace("${{", " ").replace("}}", " ").split())
    e = e.replace("needs.route.outputs.self_hosted != 'true'", "False")   # a run that is not a VM builder's (tests/vm_runner_scenario.py judges the ones that are)
    e = re.sub(r"vars\.CI_HOSTED == 'true'", repr(hosted_var), e)
    e = re.sub(r"vars\.HEAVY_RUNNER", repr(heavy_var), e)   # the repository variable: None (unset) or its JSON text
    e = re.sub(r"vars\.LIGHT_RUNNER", repr(light_var), e)   # likewise
    e = re.sub(r"vars\.QUEUE_RUNNER", repr(queue_var), e)   # likewise (a merge-queue entry's runner)
    e = re.sub(r"github\.event\.pull_request\.head\.repo\.fork", repr(fork), e)   # a pull request from a fork (false on any other event)
    e = re.sub(r"github\.event_name == '([^']*)'", lambda m: repr(event == m.group(1)), e)
    e = re.sub(r"github\.ref == '([^']*)'", lambda m: repr(ref == m.group(1)), e)
    e = e.replace("inputs.hosted", repr(hosted_input))
    lits = re.findall(r"'[^']*'", e)
    for i, l in enumerate(lits): e = e.replace(l, f"L{i}", 1)
    if e.strip() == "ubuntu-latest": return UBU
    m = re.fullmatch(r"fromJSON\((.*)\)", e)
    if not m: raise ValueError(f"a `runs-on:` outside the shape this test reads: {expr!r}")
    inner = m.group(1).replace("&&", " and ").replace("||", " or ")
    if re.sub(r"True|False|None|and|or|\(|\)|\s|L\d+", "", inner): raise ValueError(f"a `runs-on:` outside the subset this test reads: {expr!r} -> {inner!r}")
    return json.loads(eval(inner, {"__builtins__": {}}, {f"L{i}": l[1:-1] for i, l in enumerate(lits)}))
UBU, LIGHT, HEAVY = "ubuntu-latest", ["self-hosted", "pool", "light"], ["self-hosted", "pool", "heavy"]
HEAVY_SELF = ["self-hosted", "heavy"]
bad = []
# the gate jobs: a merge-queue entry and a push to main follow QUEUE_RUNNER (hosted while unset or empty), every other event is hosted whatever the variables say (a fork's pull request, and a manual run on main, among them)
for kind, (ev, ref, *_) in {**EVENTS, "a manual run on main": ("workflow_dispatch", "refs/heads/main")}.items():
    queued = ev == "merge_group" or (ev, ref) == ("push", "refs/heads/main")
    for jname in ("changes", "fast-check", "proof", "suites"):
        for qv, q_want in ((None, [UBU]), ("", [UBU]), ('["self-hosted","queue"]', ["self-hosted", "queue"]), ('["ubuntu-latest"]', [UBU])):
            for fork in ((False, True) if ev == "pull_request" else (False,)):
                want = q_want if queued else [UBU]
                have_pool = pool(y["jobs"][jname]["runs-on"], ev, ref, False, False, heavy_var='["self-hosted","heavy"]', light_var='["self-hosted","light"]', fork=fork, queue_var=qv)
                have_pool = [UBU] if have_pool == UBU else have_pool   # a plain `runs-on: ubuntu-latest` is the hosted runner too
                if have_pool != want: bad.append((jname, kind, qv, fork, have_pool, want))
for kind, (ev, ref, *_) in EVENTS.items():
    for hv, hi in ((False, False), (True, False), (False, True)):
        if hi and ev != "workflow_dispatch": continue   # the manual input exists on a manual run only
        # the shards (`measure`) follow the repository variable HEAVY_RUNNER: hosted while it is unset or empty, the labels it holds otherwise, for every kind of event
        # ...except a merge-queue entry (merge_group): it follows QUEUE_RUNNER instead (checked below), whatever HEAVY_RUNNER and LIGHT_RUNNER say
        for var, want in ((None, [UBU]), ("", [UBU]), ('["self-hosted","heavy"]', [UBU] if ev == "merge_group" else HEAVY_SELF), ('["ubuntu-latest"]', [UBU])):
            have_pool = pool(mj["runs-on"], ev, ref, hv, hi, var)
            if have_pool != want: bad.append(("measure", kind, var, have_pool, want))
            # the light jobs (the shard plan here, tool-text and single-writer in the other check) follow LIGHT_RUNNER the same way
            have_pool = pool(pj["runs-on"], ev, ref, hv, hi, light_var=var)
            if have_pool != want: bad.append(("shards", kind, var, have_pool, want))
            # a merge-queue entry: the labels QUEUE_RUNNER holds, hosted while it is unset or empty, whatever the other two variables hold
            if ev == "merge_group":
                for qv, qwant in ((None, [UBU]), ("", [UBU]), ('["self-hosted","queue"]', ["self-hosted", "queue"]), ('["ubuntu-latest"]', [UBU])):
                    for jn, jj, kw in (("measure", mj, {"heavy_var": var}), ("shards", pj, {"light_var": var})):
                        qp = pool(jj["runs-on"], ev, ref, hv, hi, queue_var=qv, **kw)
                        if qp != qwant: bad.append((jn + " (queue)", kind, qv, var, qp, qwant))
            # a fork's pull request is hosted whatever the variables say: its code never reaches a self-hosted runner
            if ev == "pull_request":
                for jn, jj, kw in (("measure", mj, {"heavy_var": var}), ("shards", pj, {"light_var": var})):
                    fp = pool(jj["runs-on"], ev, ref, hv, hi, fork=True, queue_var='["self-hosted","queue"]', **kw)
                    if fp != [UBU]: bad.append((jn + " (fork)", kind, var, fp, [UBU]))
check("tests.yml: `changes`, `fast-check`, `proof` and `suites` follow QUEUE_RUNNER for a merge-queue entry and a push to main (ubuntu-latest while unset or empty) and run on ubuntu-latest for every other event; the shards (`measure`) follow HEAVY_RUNNER and the shard plan LIGHT_RUNNER (ubuntu-latest while unset or empty, the runner named otherwise, and ubuntu-latest for a fork's pull request whatever it says), and a merge-queue entry follows QUEUE_RUNNER in both (the whole `runs-on` expression evaluated)",
      not bad and len(EVENTS) == 9, bad[:3])
# GitHub's native merge queue (merge_group): THE GATE. Its run is the full run, PLAIN, in shards, and its `suites` job (the check main requires) is never skipped; no map is made, saved or published in it
MG, MAINPUSH, PROVEN = "a merge-queue entry", "a push to main", "a proven push to main"
mg_on = y[True].get("merge_group")
check("merge_group: tests.yml triggers on it with types checks_requested, and the entry's branch (gh-readonly-queue/…) is not in the push list (a push trigger too would run every entry twice)",
      isinstance(mg_on, dict) and mg_on.get("types") == ["checks_requested"] and not any("gh-readonly-queue" in b for b in push_on) and push_on == ["main", "queue/**"], (mg_on, push_on))
check("merge_group: it runs every suite PLAINLY (the plan, the six shards, the shards' reports, the check that every suite ran, the verdict step) and no selection, no proof job, and none of the map's work (no keep, save, publish or audit: they are suitemap-refresh.yml's)",
      got[MG] == {"proof": False, "shards": True, "measure": True, "suites job": True,
                  "measured steps": ["the shards' reports", "check that every suite ran", "run every suite, measured"], "selection": False, "manual": False, "sharded": False}, got[MG])
check("merge_group: the `suites` job (the check main requires) runs for it and keeps its name, whatever the jobs before it did: its `if` is `!cancelled()`, a skipped job would count as passing",
      got[MG]["suites job"] and uj["if"].replace("${{", "").replace("}}", "").strip() == "!cancelled()" and "name" not in uj, (uj.get("if"), uj.get("name")))
check("merge_group: the shards do not run when the plan failed (`needs.shards.result`), and run when it passed; the suites job runs either way and its verdict step fails the failed plan",
      all(holds(mj["if"], *EVENTS[k][:2], EVENTS[k][2], shards_ok=False) is False for k in (MG, MAINPUSH)) and all(holds(mj["if"], *EVENTS[k][:2], EVENTS[k][2], shards_ok=True) is True for k in (MG, MAINPUSH))
      and all(holds(uj["if"], *EVENTS[k][:2], EVENTS[k][2], shards_ok=False) is True for k in (MG, MAINPUSH)), mj["if"])
cache_step = next(st for st in uj["steps"] if st.get("name") == "the suite map")
check("the map's cache is read the same way everywhere: key suitemap-newest (never saved, so a miss) and restore-keys suitemap- (the refresh saves suitemap-<commit>-<run id>, and the newest of them is restored; a cache saved on main is readable from a pull request and a queue ref)",
      cache_step["with"]["key"] == "suitemap-newest" and cache_step["with"]["restore-keys"].strip() == "suitemap-" and cache_step["uses"].startswith("actions/cache/restore@"), cache_step)
plan_cache = next(st for st in pj["steps"] if st.get("name") == "the suite map")
check("the shard plan reads the map exactly as the suites job does (the same key and fallback), so the plan and a pull request's own selection come from one map; the shards read none (they run the plan's lists)",
      plan_cache["with"] == cache_step["with"] and plan_cache["uses"] == cache_step["uses"] and not any(st.get("name") == "the suite map" for st in mj["steps"]), [plan_cache["with"], cache_step["with"]])
# The plan job's map: the cache restore misses on a self-hosted runner whose host has no zstd (actions/cache packs gzip there, a cache version the refresh's zstd entries never match), so a second step reads main's newest
# published artifact. What the plan then does is checked through the real CLI: balanced by the measured seconds with a map, the hash plan (same count, every suite once, exit 0) with none.
fb_step = next((st for st in pj["steps"] if st.get("name") == "the suite map, from main's newest refresh"), {})
pj_names = [st.get("name") for st in pj["steps"]]
check("the plan job reads the map's artifact when the cache gave none: a step after the cache step and before the selection and the plan, only while .suitemap/map.json is absent, never failing the job, with `actions: read` for the job",
      bool(fb_step) and pj_names.index("the suite map") < pj_names.index(fb_step["name"]) < pj_names.index("the suites the change reaches")
      and "hashFiles('.suitemap/map.json') == ''" in fb_step["if"] and fb_step["continue-on-error"] is True and pj["permissions"].get("actions") == "read"
      and "name=suitemap" in fb_step["run"] and 'head_branch == "main"' in fb_step["run"] and "expired == false" in fb_step["run"] and "-n suitemap" in fb_step["run"] and ".suitemap/map.json" in fb_step["run"], (fb_step, pj.get("permissions")))
def plan_lists(*extra):
    r = real("plan", "--of", str(sm.SHARDS), *extra)
    got = {l.split("=", 1)[0]: l.split("=", 1)[1] for l in r.stdout.splitlines() if "=" in l}
    return r.returncode, [got.get(f"shard{i}", "").split() for i in range(sm.SHARDS)], got.get("matrix")
rc_t, with_map, mx_t = plan_lists("--map", str(TIMES))
secs_t = {n: 5 + (i * 37) % 300 for i, n in enumerate(every) if i}; med_t = sorted(secs_t.values())[len(secs_t) // 2]
ld_t = [sum(secs_t.get(n, med_t) for n in p) for p in with_map]
ld_hash = [sum(secs_t.get(n, med_t) for n in p) for p in nomap]
check("plan job: with a map, the plan CLI exits 0, holds every suite once in all six lists, and the lists' measured seconds differ by no more than the longest suite",
      rc_t == 0 and once(with_map) and all(with_map) and max(ld_t) - min(ld_t) <= max(secs_t.values()) and json.loads(mx_t) == {"shard": list(range(sm.SHARDS))}, (rc_t, ld_t))
check("plan job: the measured plan's longest list is shorter than the hash plan's (the hash plan is what a missed restore gave)", max(ld_t) < max(ld_hash), (max(ld_t), ld_hash))
junk = T / "junk-map.json"; junk.write_text("{not json", encoding="utf-8")
blank = T / "blank-map.json"; blank.write_text("", encoding="utf-8")
for label, extra in (("missing", ("--map", str(T / "no-such-map.json"))), ("not JSON", ("--map", str(junk))), ("empty", ("--map", str(blank))), ("not given", ())):
    rc_f, lists_f, mx_f = plan_lists(*extra)
    check(f"plan job: with the map {label}, the plan CLI exits 0 and falls back to the hash plan: the same six lists as with no map, every suite once, the shard count unchanged",
          rc_f == 0 and lists_f == nomap and once(lists_f) and json.loads(mx_f) == {"shard": list(range(sm.SHARDS))}, (rc_f, [len(p) for p in lists_f]))
conc = y["concurrency"]
check("merge_group: the concurrency group holds the ref (each entry has its own branch, so entries never share a group) and cancel-in-progress is true for a pull_request only: an entry's run is never cancelled by another",
      "github.ref" in conc["group"] and "github.workflow" in conc["group"]
      and all(holds(conc["cancel-in-progress"], *EVENTS[k]) is True for k in ("a pull request", "a large pull request", "a ready pull request")) and all(holds(conc["cancel-in-progress"], *EVENTS[k]) is False for k in EVENTS if not k.endswith("pull request")), conc)
pr_jobs = [n for n in y["jobs"] if n not in ("proof", "shards", "measure", "suites", "changes", "fast-check", "start-set", "client-probe", "route")]   # the jobs that read the pull request (today tool-text); `changes` and `fast-check` are the fast lane's, judged in tests/fast_lane_scenario.py; `route` picks the runner for every event, judged in tests/vm_runner_scenario.py
check("merge_group: every job that reads the pull request is skipped for a merge-queue entry (its `if:` evaluated for the event: skipped counts as passing), as for a queue/** push",
      pr_jobs and all(holds(y["jobs"][n].get("if", "True"), *EVENTS[MG]) is False for n in pr_jobs), {n: y["jobs"][n].get("if") for n in pr_jobs})
# the whole of the run, not only the steps named above: every step of `suites` (by position and name: the unnamed ones too) and every other job, evaluated for the event
def whole_run(event, ref, proven=False):
    steps = {f"{i}: {st.get('name') or st.get('uses') or st.get('run', '')[:30]}": holds(st.get("if", "True"), event, ref, proven) for i, st in enumerate(uj["steps"])}
    jobs = {n: holds(j.get("if", "True"), event, ref, proven) for n, j in y["jobs"].items()}
    return jobs, steps
def differ(a, b):
    """the jobs and steps (by name) that run in one run and not in the other"""
    return sorted({k for k in a[0] if a[0][k] != b[0][k]} | {k.split(": ", 1)[1] for k in a[1] if a[1][k] != b[1][k]})
wr_mg, wr_main, wr_proven, wr_q = whole_run(*EVENTS[MG]), whole_run(*EVENTS[MAINPUSH]), whole_run(*EVENTS[PROVEN]), whole_run(*EVENTS["a push to a queue branch"])
check("merge_group: every job and every step of the `suites` job (the `if:` of each evaluated, the whole set: the lock check, the map restore, the checkout …) runs for a merge-queue entry exactly as for a push to main the queue did not prove, "
      "but for the proof job (main's alone: nothing precedes an entry), and the start set and the client probe with their verdict step, which pull requests and entries have and a push to main does not",
      len(wr_mg[1]) >= 12 and any(k.endswith("the suite map") for k in wr_mg[1]) and any("lock is present" in k for k in wr_mg[1]) and differ(wr_mg, wr_main) == ["client-probe", "proof", "start-set", "the start set and the client probe passed"], differ(wr_mg, wr_main))
check("a proven push to main differs from an unproven one in exactly this: no shards and no measure jobs, and no shards' reports to download and check (the proof job read the queue's run instead)",
      differ(wr_proven, wr_main) == sorted(["shards", "measure", *SHARDS_REPORTS]), differ(wr_proven, wr_main))
check("a queue/** push runs nothing of the gate: no proof, no shards, no step of the full run's verdict (the selection only), though a merge-queue entry runs all of it",
      differ(wr_q, wr_mg) and not wr_q[0]["proof"] and not wr_q[0]["shards"] and not wr_q[0]["measure"] and not any(v for k, v in wr_q[1].items() if k.split(": ", 1)[1] in MEASURED_ONLY), differ(wr_q, wr_mg))
named_events = set(re.findall(r"github\.event_name\s*(?:==|!=)\s*'([^']*)'", open(os.path.join(SCR, "..", ".github", "workflows", "tests.yml"), encoding="utf-8").read()))
check("merge_group: every event name the file's expressions test for is one it triggers on, and merge_group is among them (a queue run is told apart from main's in the file, not left to fall through)",
      named_events <= {"push", "pull_request", "merge_group", "workflow_dispatch"} and "merge_group" in named_events, named_events)
WF_ALL = open(os.path.join(SCR, "..", ".github", "workflows", "tests.yml"), encoding="utf-8").read()
WF_CODE = re.sub(r"(?m)^\s*#.*$", "", WF_ALL)
check("tests.yml makes no map: no cache save, no artifact of the map, no keep, publish or audit step, no measuring, no strace (the gate is plain; the measuring is suitemap-refresh.yml's)",
      "actions/cache/save" not in WF_CODE and "name: suitemap\n" not in WF_CODE and not any(n in suites_steps for n in ("keep the map", "save the map", "publish the map", "audit the selection", "merge the shards' maps"))
      and not re.search(r"suitemap\.py (measure|merge|audit|stamp)\b", WF_CODE) and "strace" not in WF_CODE, None)
# the plan command: its lines are the lists `shard --index` gives (one plan, however it is asked), with a map, without one, and with a map that is not there (the cache missed)
def plan_lines(*extra):
    r = real("plan", "--of", str(sm.SHARDS), *extra)
    return r.returncode, {l.split("=", 1)[0]: l.split("=", 1)[1].split() for l in r.stdout.splitlines()}
rc0, pl_nomap = plan_lines(); rc1, pl_timed = plan_lines("--map", str(TIMES)); rc2, pl_miss = plan_lines("--map", str(T / "no-such-map.json"))
check(f"plan: {sm.SHARDS} lines shard0..shard{sm.SHARDS - 1}=names, the same lists as `shard --index` gives, with a map and without one",
      rc0 == rc1 == 0 and sorted(pl_nomap) == sorted(pl_timed) == sorted([f"shard{i}" for i in range(sm.SHARDS)] + ["matrix"])
      and [pl_nomap[f"shard{i}"] for i in range(sm.SHARDS)] == nomap and [pl_timed[f"shard{i}"] for i in range(sm.SHARDS)] == timed, (pl_nomap, nomap))
check("plan: a map that is not there (a cache miss) gives the hash plan, for all six lists alike, every suite in exactly one", rc2 == 0 and pl_miss == pl_nomap and once([v for k, v in pl_miss.items() if k != "matrix"]), pl_miss)
(T / "garbage.json").write_text("not json")
check("plan: an unreadable map gives the hash plan too", plan_lines("--map", str(T / "garbage.json"))[1] == pl_nomap)
# ---- a pull request's selection in the shards: the plan command with --only, the workflow's steps run for real (uv stubbed: the suitemap commands run, a `run` only says what it would run), and the structure with a mutation
LARGE_N = sm.SHARD_MIN
def plan_only(names, *extra):
    r = real("plan", "--of", str(sm.SHARDS), *extra, "--only", *names)
    return r.returncode, {l.split("=", 1)[0]: l.split("=", 1)[1].split() for l in r.stdout.splitlines()}, r.stderr
rc_s, po_small, _ = plan_only(every[:LARGE_N - 1]); rc_l, po_large, _ = plan_only(every[:LARGE_N]); rc_a, po_all, _ = plan_only(every, "--map", str(TIMES)); rc_e, po_empty, _ = plan_only([])
rc_u, _, err_u = plan_only(["no_such_suite", every[0]])
lists = lambda po: [po[f"shard{i}"] for i in range(sm.SHARDS)]
def exactly(po, names): return sorted(x for p in lists(po) for x in p) == sorted(names)
check("suitemap.py: SHARD_MIN is an integer between SHARDS and the number of suites, so a small selection is not sharded and a whole run always is", isinstance(sm.SHARD_MIN, int) and sm.SHARDS < sm.SHARD_MIN < len(every), (sm.SHARD_MIN, len(every)))
check(f"plan --only: the lines are shard0..shard{sm.SHARDS - 1} and `large`, which is true for SHARD_MIN ({LARGE_N}) suites and false for one fewer; the lists hold the named suites alone, each in one shard",
      rc_s == rc_l == rc_a == 0 and sorted(po_small) == sorted(po_large) == sorted(po_all) == sorted([f"shard{i}" for i in range(sm.SHARDS)] + ["large", "matrix"])
      and po_small["large"] == ["false"] and po_large["large"] == ["true"] and po_all["large"] == ["true"]
      and exactly(po_small, every[:LARGE_N - 1]) and exactly(po_large, every[:LARGE_N]) and exactly(po_all, every), (po_small.get("large"), po_large.get("large"), rc_s, rc_l))
check("plan --only with a map is balanced by it like the whole plan (here the whole set: the same lists), and with no name plans nothing: six empty lists, `large` false, no error (a change that reaches no suite)",
      lists(po_all) == timed and rc_e == 0 and all(po_empty[f"shard{i}"] == [] for i in range(sm.SHARDS)) and po_empty["large"] == ["false"], (po_empty, lists(po_all) == timed))
check("plan --only: a name that is not a suite of this checkout is refused (exit 2, the name said), as `run` refuses it, so a stale selection cannot pass by running nothing",
      rc_u == 2 and "no_such_suite" in err_u, (rc_u, err_u))
check("plan with no --only (main's and the entry's plan) prints no `large` line: the output of those events is what it was", "large" not in pl_nomap and "large" not in pl_timed)
# ---- fewer shards for a smaller selection (s464): a pull request whose selection is just over SHARD_MIN does not take six runners. The GitHub Free plan runs 20 jobs at a time, so every runner a queued PR asks for
# can make another PR wait; the tests of an entry take 10 to 14 minutes, the waits for a runner 50 to 90. The count is ceil(selected / SHARD_BUDGET), at most SHARDS, and the `matrix` line of `plan` lists those shards alone.
sc = getattr(sm, "shard_count", None)
SB = getattr(sm, "SHARD_BUDGET", None)
check("suitemap.py: shard_count(n) is ceil(n / SHARD_BUDGET) between 1 and SHARDS: one for nothing, SHARDS for a whole run",
      callable(sc) and isinstance(SB, int) and SB > 0 and all(sc(n) == min(sm.SHARDS, max(1, -(-n // SB))) for n in (0, 1, SB, SB + 1, sm.SHARD_MIN, 3 * SB, 99 * SB)) and sc(0) == 1 and sc(len(every)) == sm.SHARDS and sc(sm.SHARD_MIN) < sm.SHARDS,
      (sc and [sc(n) for n in (0, 1, sm.SHARD_MIN, len(every))], SB))
def matrix_of(po): return json.loads(" ".join(po["matrix"])) if "matrix" in po else None
def used(po): return [i for i in range(sm.SHARDS) if po[f"shard{i}"]]
if callable(sc):
    SIZES = [(sm.SHARD_MIN, sc(sm.SHARD_MIN)), (sm.SHARD_MIN + SB, sc(sm.SHARD_MIN + SB)), (len(every), sm.SHARDS)]
else:
    SIZES = [(sm.SHARD_MIN, 2), (sm.SHARD_MIN + 20, 3), (len(every), sm.SHARDS)]
for n, k in SIZES:
    rc_n, po_n, _ = plan_only(every[:n])
    check(f"plan --only: a selection of {n} suites is planned into {k} shards, `matrix` lists shard 0..{k - 1} alone, and the other lists are empty ({sm.SHARDS} shard lines stay: the job's outputs do not change)",
          rc_n == 0 and matrix_of(po_n) == {"shard": list(range(k))} and used(po_n) == list(range(k)) and exactly(po_n, every[:n]) and sorted(po_n) == sorted([f"shard{i}" for i in range(sm.SHARDS)] + ["large", "matrix"]),
          (rc_n, po_n.get("matrix"), used(po_n)))
full_lines = {l.split("=", 1)[0]: l.split("=", 1)[1].split() for l in real("plan", "--of", str(sm.SHARDS)).stdout.splitlines()}
check("plan: a selection of one suite, or none at all, has a matrix of shard 0 (the measure job does not run for it), and a plan with no --only (an entry's and main's) lists every shard",
      matrix_of(plan_only(every[:1])[1]) == {"shard": [0]} and matrix_of(po_empty) == {"shard": [0]} and matrix_of(full_lines) == {"shard": list(range(sm.SHARDS))},
      (po_small.get("matrix"), po_empty.get("matrix"), full_lines.get("matrix")))
check("tests.yml: the measure matrix is the plan's `matrix` output (fromJSON), so a leg that is not planned is never started and holds no runner; the shards job hands the output on",
      mj["strategy"]["matrix"] == "${{ fromJSON(needs.shards.outputs.matrix) }}" and pj["outputs"].get("matrix") == "${{ steps.plan.outputs.matrix }}" and mj["strategy"]["fail-fast"] is False, (mj.get("strategy"), pj.get("outputs")))
# the steps' shell, with uv stubbed. GitHub's default shell is `bash -e`.
STUB = T / "stubbin"; STUB.mkdir()
(STUB / "uv").write_text(f"""#!/bin/sh
# stands for `uv run --locked --only-group tests python tests/suitemap.py ...`: the suitemap commands run for real; a `run` only says what it would run
shift 4; shift
script=$1; shift
case "$script" in /*) ;; *) script="$STUB_ROOT/$script";; esac
if [ "$1" = run ]; then echo "WOULD $*"; exit 0; fi
exec {sys.executable} "$script" "$@"
""")
os.chmod(STUB / "uv", 0o755)
CHECKOUT = os.path.realpath(os.path.join(SCR, ".."))
# The steps run in a throwaway folder with no `.suitemap`, never in the checkout: `.suitemap/` is gitignored, and CI restores the cache's map into
# <checkout>/.suitemap/map.json, so a step that looks for `.suitemap/map.json` in the checkout would select a subset there and these checks would fail on an
# ordinary pull request. The stub runs tests/suitemap.py of `root` (the checkout, or a copy of it) by its own path, so the folder the step starts in holds only what the check puts there.
NOMAP_DIR = T / "cwd-nomap"; NOMAP_DIR.mkdir()
def step_sh(step, root=CHECKOUT, cwd=None, **env):
    """(exit code, stdout+stderr, the lines the step wrote to $GITHUB_OUTPUT) of a workflow step's `run`, `bash -e` as GitHub runs it, started in `cwd` (default: a folder with no map)"""
    out = T / "gh_output"; out.write_text("")
    e = {"PATH": f"{STUB}:{os.environ['PATH']}", "HOME": str(T), "GITHUB_OUTPUT": str(out), "SUITEMAP_STRACE": "0", "STUB_ROOT": str(root), **env}
    r = subprocess.run(["bash", "-e", "-c", step["run"]], capture_output=True, text=True, env=e, cwd=str(cwd or NOMAP_DIR))
    return r.returncode, r.stdout + r.stderr, out.read_text().splitlines()
sel_rc, sel_out, sel_lines = step_sh(select_step)
sel_names = (sel_lines[0].split("=", 1)[1].split() if len(sel_lines) == 1 and sel_lines[0].startswith("selected=") else None)
check("select step (shards job, a pull request, no map): a map that is missing is every suite, as one `selected=` line of names", sel_rc == 0 and sel_names is not None and sorted(sel_names) == sorted(every), (sel_rc, sel_out[-300:], sel_lines[:1]))
def plan_sh(selected, event="pull_request"):
    rc, out, lines = step_sh(plan_step, EVENT=event, SELECTED=selected)
    return rc, {l.split("=", 1)[0]: l.split("=", 1)[1].split() for l in lines}, out
rc1, pa, _ = plan_sh(" ".join(sel_names or []))
rc2, pb, _ = plan_sh(" ".join(every[:3]))
rc3, pc, _ = plan_sh("")
rc4, pd, out4 = plan_sh("aa;bb")
rc5, pe, _ = plan_sh("", event="merge_group")
rc6, pf, _ = plan_sh("", event="push")
check("plan step: a pull request's whole selection is planned in the six lists and is large; three suites are planned and are not; an empty selection plans nothing, is not large and does not fail",
      rc1 == 0 and exactly(pa, every) and pa["large"] == ["true"] and rc2 == 0 and exactly(pb, every[:3]) and pb["large"] == ["false"] and rc3 == 0 and exactly(pc, []) and pc["large"] == ["false"], (rc1, rc2, rc3, pb.get("large")))
check("plan step: a selection with anything but names and spaces fails the step before anything is planned or written; main's push and an entry plan every suite whatever SELECTED holds and write no `large`",
      rc4 == 2 and pd == {} and rc5 == rc6 == 0 and exactly(pe, every) and exactly(pf, every) and "large" not in pe and "large" not in pf, (rc4, pd, out4[-200:], rc5, rc6))
# A ready pull request's first run (opened, reopened, marked ready) selects its suites as a draft's and a push's do, through `suitemap.py select ... --base HEAD^1`; a failed selection is every suite; only the merge queue's run is every suite by design.
# The select step's shell is run for real, with a stub that logs which suitemap commands it was asked for. READY is the env the step used to read to run every suite on a ready pull request: it is still given as `true` below, and the step must not look at it.
LOGBIN = T / "logbin"; LOGBIN.mkdir()
LOGF = T / "uv.log"
(LOGBIN / "uv").write_text(f"""#!/bin/sh
echo "$@" >> "{LOGF}"
exec {STUB}/uv "$@"
""")
os.chmod(LOGBIN / "uv", 0o755)
FAILBIN = T / "failbin"; FAILBIN.mkdir()   # a `uv` whose `suitemap.py select` fails, as a broken map or a broken diff would
(FAILBIN / "uv").write_text(f"""#!/bin/sh
echo "$@" >> "{LOGF}"
case "$*" in *suitemap.py*select*) echo "select: broken" >&2; exit 1;; esac
exec {STUB}/uv "$@"
""")
os.chmod(FAILBIN / "uv", 0o755)
def select_logged2(ready, bindir=LOGBIN):   # READY was the step's own env in the workflow; here it is given by hand, and the step must ignore it
    LOGF.write_text("")
    out = T / "gh_output"; out.write_text("")
    e = {"PATH": f"{bindir}:{os.environ['PATH']}", "HOME": str(T), "GITHUB_OUTPUT": str(out), "SUITEMAP_STRACE": "0", "STUB_ROOT": str(CHECKOUT), "READY": ready}
    r = subprocess.run(["bash", "-e", "-c", select_step["run"]], capture_output=True, text=True, env=e, cwd=str(NOMAP_DIR))
    return r.returncode, out.read_text().splitlines(), LOGF.read_text().splitlines(), r.stdout + r.stderr
rd_rc, rd_lines, rd_log, rd_out = select_logged2("true")
dr_rc, dr_lines, dr_log, dr_out = select_logged2("false")
fl_rc, fl_lines, fl_log, fl_out = select_logged2("true", FAILBIN)
asked_select = lambda log: any(" select " in " " + l + " " and "--base HEAD^1" in l for l in log)
check("select step, a ready pull request's first run: the selection is made by `suitemap.py select ... --base HEAD^1`, exactly as a draft's and a push's are (the old READY=true shortcut to every suite is gone)",
      rd_rc == 0 and dr_rc == 0 and asked_select(rd_log) and asked_select(dr_log) and len(rd_lines) == 1, (rd_rc, rd_log, rd_lines[:1]))
check("select step: a ready pull request and a draft get the same line, whatever READY holds",
      rd_lines == dr_lines, (rd_lines[:1], dr_lines[:1]))
check("select step, a ready pull request whose selection fails: every suite runs (one `selected=` line holding every suite) and the failure is said as a warning",
      fl_rc == 0 and asked_select(fl_log) and len(fl_lines) == 1 and sorted(fl_lines[0].split("=", 1)[1].split()) == sorted(every) and "::warning::the suite selection failed: running every suite" in fl_out, (fl_rc, fl_log, fl_out[-300:], fl_lines[:1]))
check("tests.yml: the select step reads no READY (a ready pull request's first run has no shortcut to every suite), and the pull_request trigger is unchanged: opened, synchronize, reopened and ready_for_review",
      "READY" not in (select_step.get("env") or {}) and "READY" not in select_step["run"] and y[True]["pull_request"]["types"] == ["opened", "synchronize", "reopened", "ready_for_review"], (select_step.get("env"), y[True]["pull_request"]))
# A merge-queue entry's select step: the same step, run for the event merge_group. The base is the queue's base (github.event.merge_group.base_sha), `--slice` carries the day number, and anything wrong is every suite.
QBASE = "0123456789abcdef0123456789abcdef01234567"
def select_mg(bindir=LOGBIN, **env):
    LOGF.write_text("")
    out = T / "gh_output"; out.write_text("")
    e = {"PATH": f"{bindir}:{os.environ['PATH']}", "HOME": str(T), "GITHUB_OUTPUT": str(out), "SUITEMAP_STRACE": "0", "STUB_ROOT": str(CHECKOUT), "EVENT": "merge_group", **env}
    r = subprocess.run(["bash", "-e", "-c", select_step["run"]], capture_output=True, text=True, env=e, cwd=str(NOMAP_DIR))
    return r.returncode, out.read_text().splitlines(), LOGF.read_text().splitlines(), r.stdout + r.stderr
mg_rc, mg_lines, mg_log, mg_out = select_mg(QUEUE_BASE=QBASE)
mg_sel = [l for l in mg_log if " select " in " " + l + " "]
today_n = int(time.time() // 86400)
mg_day = re.search(r"--slice (\d+)", mg_sel[0]) if mg_sel else None
check("select step, a merge-queue entry: the selection is made by `suitemap.py select ... --to HEAD --base <the queue's base> --slice <the day number, UTC>`, not against HEAD^1",
      mg_rc == 0 and len(mg_sel) == 1 and f"--base {QBASE}" in mg_sel[0] and "HEAD^1" not in mg_sel[0] and mg_day and today_n - 1 <= int(mg_day.group(1)) <= today_n + 1 and len(mg_lines) == 1, (mg_rc, mg_log, mg_lines[:1]))
check("select step, a merge-queue entry with no map (the stub's select finds none): every suite, as one `selected=` line", sorted(mg_lines[0].split("=", 1)[1].split()) == sorted(every), mg_lines[:1])
fm = select_mg(FAILBIN, QUEUE_BASE=QBASE)
nb = [select_mg(QUEUE_BASE=b) for b in ("", "main", "abc;rm")]
check("select step, a merge-queue entry whose selection fails, or whose base is no commit id (empty, a name, shell text): every suite, one line, warned, and no selection is asked for when the base is not an id",
      fm[0] == 0 and sorted(fm[1][0].split("=", 1)[1].split()) == sorted(every) and "::warning::the suite selection failed" in fm[3]
      and all(rc == 0 and len(ls) == 1 and sorted(ls[0].split("=", 1)[1].split()) == sorted(every) and not [l for l in lg if " select " in " " + l + " "] and "::warning::the queue's base is not a commit id" in o for rc, ls, lg, o in nb), (fm[:2], nb))
(T / "pickbin").mkdir(exist_ok=True)
(T / "pickbin" / "uv").write_text(f"""#!/bin/sh
echo "$@" >> "{LOGF}"
case "$*" in *suitemap.py*select*) echo "" ; exit 0;; esac
exec {STUB}/uv "$@"
""")
os.chmod(T / "pickbin" / "uv", 0o755)
em = select_mg(T / "pickbin", QUEUE_BASE=QBASE)
(T / "pickbin2").mkdir(exist_ok=True)
(T / "pickbin2" / "uv").write_text(f"""#!/bin/sh
echo "$@" >> "{LOGF}"
case "$*" in *suitemap.py*select*) echo "aa bb"; exit 0;; esac
exec {STUB}/uv "$@"
""")
os.chmod(T / "pickbin2" / "uv", 0o755)
pk = select_mg(T / "pickbin2", QUEUE_BASE=QBASE)
pr_empty = select_mg(T / "pickbin", EVENT="pull_request")
check("select step: an entry whose selection comes out empty runs every suite (fail closed), one that names suites hands on exactly those, and a pull request with an empty selection still hands on none",
      em[0] == 0 and sorted(em[1][0].split("=", 1)[1].split()) == sorted(every) and pk[0] == 0 and pk[1] == ["selected=aa bb"] and pr_empty[0] == 0 and pr_empty[1] == ["selected="], (em[1][:1], pk[1], pr_empty[1]))
rc7, pg, _ = plan_sh(" ".join(every[:3]), event="merge_group")
rc8, ph, _ = plan_sh(" ".join(every[:3]), event="push")
check("plan step: a merge-queue entry plans its picks and slice alone (three suites here, none large), main's push plans every suite whatever SELECTED holds, and an entry with no selection plans every suite",
      rc7 == 0 and exactly(pg, every[:3]) and pg["large"] == ["false"] and rc8 == 0 and exactly(ph, every) and "large" not in ph and exactly(pe, every), (rc7, rc8, pg.get("large")))
ONLY_BAD = step_sh(check_step, ONLY="aa;bb")
check("check step: the planned suites go to `complete --only` for an entry (the `selected` output, only on merge_group) and to nothing for main's push, and shell text in them fails the step before anything runs",
      "needs.shards.outputs.selected" in check_step["env"]["ONLY"] and "github.event_name == 'merge_group'" in check_step["env"]["ONLY"] and ONLY_BAD[0] == 2 and "WOULD" not in ONLY_BAD[1], (check_step["env"], ONLY_BAD[:2]))
# the plan of an entry is balanced on the picked set: a few picks plus the slice fill the shards the set needs (ceil(n / SHARD_BUDGET), at most six), and the lists differ by no more than the longest suite
mg_set = sorted(set(every[:15]) | set(sm.slice_names(every, 3)))
rc9, pm, _ = plan_only(mg_set, "--map", str(TIMES))
loads = [sum(secs_t.get(n, med_t) for n in pm[f"shard{i}"]) for i in used(pm)]
check("plan --only on an entry's picked set plus the slice: every name in exactly one list, the shards the set needs (ceil(n / SHARD_BUDGET)) run, and the lists' seconds differ by no more than the longest suite (balanced on the set, not on every suite)",
      rc9 == 0 and exactly(pm, mg_set) and len(used(pm)) == sc(len(mg_set)) and max(loads) - min(loads) <= max(secs_t.get(n, med_t) for n in mg_set), (rc9, used(pm), loads))
check("slice rule: a suite is in the slice one day of every four, the same names for the same day, about a quarter of the suites a day, and every real suite is in some slice within four days",
      all(sorted(n for d in range(d0, d0 + 4) for n in sm.slice_names(every, d)) == sorted(every) for d0 in (0, 1, 19700, 20438, 20442))
      and sm.slice_names(every, 20438) == sm.slice_names(list(reversed(every)), 20438) and sm.SLICE_EVERY == 4
      and all(len(every) * 0.1 <= len(sm.slice_names(every, d)) <= len(every) * 0.4 for d in range(20430, 20450)), [len(sm.slice_names(every, d)) for d in range(20430, 20450)])
# the draft/action condition decides nothing about which suites run any more: the only `if:` that still reads it is the notice of the tip of main (a notice, never a gate)
FULL_EXPR = "github.event.pull_request.draft == false && github.event.action != 'synchronize'"
check("tests.yml: no step or job `if:` that decides which suites run or what is judged reads the draft flag or the event's action: only the step that looks at main's tip does, in the one form",
      json.dumps(y).count("github.event.pull_request.draft") == json.dumps(y).count(FULL_EXPR) == 1 and "github.event.pull_request.draft" in json.dumps(next(st for st in pj["steps"] if st.get("name") == "the merge is on the tip of main")), json.dumps(y).count("github.event.pull_request.draft"))
sync_run = what_runs(*EVENTS["a pull request"][:3], ready=False)
check("a push to a ready pull request runs what a draft's push runs (the selection, no verdict step, no reports), and its `suites` job still runs, as the required check", sync_run == got["a pull request"] and sync_run["suites job"] is True and sync_run["measured steps"] == [], sync_run)
# a selection of every suite (a failed selection, a harness change) is planned as an entry's run is: the same six lists of the same suites, balanced by the same map
rd_plan = plan_only(every, "--map", str(TIMES))[1]
check("plan --only <every suite> (a selection that is every suite) gives the same shard lists and matrix as the plan of an entry (no --only), and says large=true so the shards run",
      all(rd_plan[f"shard{i}"] == sorted(real("plan", "--of", str(sm.SHARDS), "--map", str(TIMES)).stdout.split(f"shard{i}=")[1].split("\n")[0].split()) for i in range(sm.SHARDS)) and rd_plan["matrix"] == plan_lines("--map", str(TIMES))[1]["matrix"] and rd_plan["large"] == ["true"], rd_plan.get("large"))
tip_step = next(st for st in pj["steps"] if st.get("name") == "the merge is on the tip of main")
check("tests.yml: the step that looks at main's tip runs for a ready pull request's first run only, and never fails the run (continue-on-error)",
      tip_step.get("continue-on-error") is True and holds(tip_step["if"], "pull_request", "refs/pull/7/merge", ready=True) is True and holds(tip_step["if"], "pull_request", "refs/pull/7/merge", ready=False) is False and holds(tip_step["if"], "merge_group", EVENTS[MG][1], ready=True) is False, tip_step)
def tip_run(main_moved):
    """a repo with an origin whose main is a commit, HEAD a merge of a branch onto it (parent 1 = main's tip); optionally main moves after the merge"""
    d = T / ("tip-moved" if main_moved else "tip-same"); o = d / "origin"; w = d / "work"; o.mkdir(parents=True); w.mkdir()
    g = lambda cwd, *a: subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", "-c", "init.defaultBranch=main", *a], cwd=str(cwd), check=True, capture_output=True, text=True).stdout.strip()
    g(o, "init", "-q"); (o / "f").write_text("1"); g(o, "add", "f"); g(o, "commit", "-qm", "one")
    g(w, "clone", "-q", str(o), "."); g(w, "checkout", "-qb", "pr"); (w / "g").write_text("2"); g(w, "add", "g"); g(w, "commit", "-qm", "pr")
    g(w, "checkout", "-q", "main"); g(w, "merge", "-q", "--no-ff", "-m", "merge", "pr"); g(w, "checkout", "-q", "--detach", "HEAD")
    if main_moved: (o / "h").write_text("3"); g(o, "add", "h"); g(o, "commit", "-qm", "main moved")
    r = subprocess.run(["bash", "-e", "-c", tip_step["run"]], capture_output=True, text=True, cwd=str(w), env={"PATH": os.environ["PATH"], "HOME": str(T), "GIT_CONFIG_GLOBAL": "/dev/null", "GIT_CONFIG_SYSTEM": "/dev/null"})
    return r.returncode, r.stdout + r.stderr
tip_ok, tip_mv = tip_run(False), tip_run(True)
check("the tip-of-main step: says so when the merge is on main's tip, and warns (does not fail) when main has moved since",
      tip_ok[0] == 0 and "on the tip of main" in tip_ok[1] and "::warning::" not in tip_ok[1] and tip_mv[0] == 0 and "::warning::main has moved" in tip_mv[1], (tip_ok, tip_mv))
ready_run = what_runs(*EVENTS["a ready pull request"][:4], ready=True)
ready_large = what_runs("pull_request", "refs/pull/7/merge", False, True, True, ready=True)
every_job_ok = all(holds(uj["if"], *EVENTS[k][:5], ready=r) is True for k in EVENTS for r in (False, True))
check("a ready pull request's first run runs what a draft's and a push's do, a small selection in the `suites` job or a large one in the shards, with no reports, no check that every suite ran and no verdict step (only the merge queue's run has them); its `suites` job, the required check, is never skipped, for any event",
      ready_run == got["a pull request"] and ready_large == got["a large pull request"] and ready_run["measured steps"] == [] and ready_large["measured steps"] == [] and ready_run["measure"] is False and ready_large["measure"] is True and every_job_ok, (ready_run, ready_large, got["a pull request"]))
check("a merge-queue entry is untouched by that: it still runs every suite (the plan, the six shards, the reports, the check that every suite ran, the verdict step), whatever the draft flag says",
      what_runs(*EVENTS[MG][:4], ready=True) == got[MG] == what_runs(*EVENTS[MG][:4], ready=False) and got[MG]["measured steps"] == MEASURED_ONLY and got[MG]["measure"] is True and got[MG]["selection"] is False, got[MG])
sel_step = next(st for st in uj["steps"] if st.get("name") == SELECTION)
def selection_sh(**env): return step_sh(sel_step, SUITE_T="900", **env)
def would(out): return sorted(next((l for l in out.splitlines() if l.startswith("WOULD run -T 900 ")), "").split("WOULD run -T 900 ")[-1].split())
a1 = selection_sh(EVENT="pull_request", PLAN="success", HANDED="aa bb")
a2 = selection_sh(EVENT="pull_request", PLAN="failure", HANDED="aa bb")
a3 = selection_sh(EVENT="pull_request", PLAN="success", HANDED="")
a4 = selection_sh(EVENT="pull_request", PLAN="success", HANDED="aa;bb")
a5 = selection_sh(EVENT="push", PLAN="skipped", HANDED="")
check("suites job, a small pull request: it runs exactly the selection the plan job handed on (`run -T 900 aa bb`), selecting nothing itself",
      a1[0] == 0 and a1[1].strip() == "WOULD run -T 900 aa bb", a1[:2])
check("suites job, a pull request whose plan job failed: it selects for itself (no map: every suite) and runs them serially, as before the shards, and ignores what was handed on",
      a2[0] == 0 and would(a2[1]) == sorted(every), a2[1][-200:])
check("suites job: a handed-on selection of no suite runs nothing and passes; one with anything but names and spaces fails the step",
      a3[0] == 0 and "no suite is reached" in a3[1] and "WOULD" not in a3[1] and a4[0] == 2 and "WOULD" not in a4[1], (a3[:2], a4[:2]))
check("suites job, a queue branch's push (no plan job): it selects for itself, as ever", a5[0] == 0 and would(a5[1]) == sorted(every), a5[1][-200:])
# a copy of the checkout whose gitignored `.suitemap/map.json` holds a real-looking map of its own commit, as CI's cache restore leaves it: no change to select, so a step that read it would select nothing
COPY = T / "checkout-copy"
subprocess.run(["git", "clone", "-q", "--no-checkout", "--shared", CHECKOUT, str(COPY)], check=True, capture_output=True)
subprocess.run(["git", "-C", str(COPY), "read-tree", "HEAD"], check=True, capture_output=True)
def copy_git(*a): return subprocess.run(["git", "-C", str(COPY), "-c", "user.name=t", "-c", "user.email=t@t", *a], check=True, capture_output=True, text=True).stdout.strip()
# an empty change on top, so that the step's `--base HEAD^1` counts no file whatever the checkout's own last commit changed
copy_git("update-ref", "--no-deref", "HEAD", copy_git("commit-tree", "HEAD^{tree}", "-p", "HEAD", "-m", "an empty change"))
COPY_HEAD = copy_git("rev-parse", "HEAD")
(COPY / "tests").mkdir(); shutil.copy(os.path.join(SCR, "suitemap.py"), COPY / "tests" / "suitemap.py"); shutil.copy(os.path.join(SCR, "_launcher.py"), COPY / "tests" / "_launcher.py")   # the index has the tracked files; the one script the steps run is put in place
(COPY / ".suitemap").mkdir()
(COPY / ".suitemap" / "map.json").write_text(json.dumps({"format": sm.FORMAT, "commit": COPY_HEAD, "strace": True,
    "suites": {n: {"ok": True, "seconds": 16, "py": {}} for n in every}}))
ctl = step_sh(select_step, root=COPY, cwd=COPY)
iso = [step_sh(select_step, root=COPY), selection_sh(EVENT="pull_request", PLAN="failure", HANDED="aa bb", root=COPY), selection_sh(EVENT="push", PLAN="skipped", HANDED="", root=COPY)]
check("isolation: the same steps started where a restored `.suitemap/map.json` sits select a subset (here none: the map is of this very commit), so that is what the checks above would have met on an ordinary pull request",
      ctl[0] == 0 and ctl[2] == ["selected="], (ctl[0], ctl[2], ctl[1][-200:]))
check("isolation: with such a map in the checkout (a copy of it), the select step, the suites job's own selection after a failed plan job and a queue push still give every suite, because the steps start in a folder with no `.suitemap`",
      iso[0][0] == 0 and sorted(iso[0][2][0].split("=", 1)[1].split()) == sorted(every) and iso[1][0] == 0 and would(iso[1][1]) == sorted(every) and iso[2][0] == 0 and would(iso[2][1]) == sorted(every),
      ([x[0] for x in iso], iso[0][2][:1], iso[1][1][-150:], iso[2][1][-150:]))
b1 = step_sh(measure_step, SUITE_T="900", SHARD="2", SELECTED="aa bb")
b2 = step_sh(measure_step, SUITE_T="900", SHARD="2", SELECTED="")
b3 = step_sh(measure_step, SUITE_T="900", SHARD="2", SELECTED="aa;bb")
check("a shard runs its list plainly with the suite limit and its report (`run -T 900 --report .suitemap/run-2.json aa bb`); an empty list passes without running; a list with anything but names and spaces fails",
      b1[0] == 0 and b1[1].strip().endswith("WOULD run -T 900 --report .suitemap/run-2.json aa bb") and b2[0] == 0 and "WOULD" not in b2[1] and b3[0] == 2 and "WOULD" not in b3[1], (b1[:2], b2[:2], b3[:2]))
sharded = next(st for st in uj["steps"] if st.get("name") == SHARDED)
sv = {(p, s): step_sh(sharded, PLAN=p, SHARDS=s)[0] for p in ("success", "failure", "skipped", "cancelled") for s in ("success", "failure", "skipped", "cancelled")}
check("suites job, a large selection's verdict step: it passes only when the plan and every shard are `success`; a failed, skipped or canceled plan or shard fails it (a skipped job counts as passing for GitHub, not for this step)",
      sv[("success", "success")] == 0 and all(v == 1 for k, v in sv.items() if k != ("success", "success")), sv)
# the structure, evaluated for a small and a large selection, then again on the workflow with each part of the large branch taken out: each must fail
def pr_run(yy, large):
    """(plan job, shard jobs, the suites job's own selection step, its verdict step of a sharded run) for a pull request, from a parsed workflow"""
    job = lambda n: holds(yy["jobs"][n].get("if", "True"), "pull_request", "refs/pull/7/merge", False, large)
    st = {s.get("name"): holds(s.get("if", "True"), "pull_request", "refs/pull/7/merge", False, large) for s in yy["jobs"]["suites"]["steps"]}
    return job("shards"), job("measure"), st.get(SELECTION, False), st.get(SHARDED, False)
def pr_ok(yy): return pr_run(yy, False) == (True, False, True, False) and pr_run(yy, True) == (True, True, False, True)
WF_TEXT = open(os.path.join(SCR, "..", ".github", "workflows", "tests.yml"), encoding="utf-8").read()
check("tests.yml for a pull request: a small selection runs the plan job and the suites job's own selection, no shard; a large one runs the plan job and the six shards, the suites job's own selection is skipped and its verdict step runs",
      pr_ok(y), (pr_run(y, False), pr_run(y, True)))
MUTATIONS = {
    "the large branch of the shards' `if` (a large pull request would run no shard)": (" || (github.event_name == 'pull_request' && needs.shards.outputs.large == 'true')", ""),
    "the pull request from the plan job's `if` (no plan, no selection, nothing sharded)": (" || github.event_name == 'pull_request') }}   # an entry, a push to main the queue did not prove, or a pull request", ") }}   # an entry, a push to main the queue did not prove"),
    "the large test of the suites job's own selection (a large selection would run twice, once serially)": ("(github.event_name == 'pull_request' && needs.shards.outputs.large != 'true')", "github.event_name == 'pull_request'"),
    "the verdict step of a sharded run (a failed shard would pass)": ("name: run the selection, sharded", "name: renamed away"),
}
for what, (old, new) in MUTATIONS.items():
    mutated = WF_TEXT.replace(old, new)
    check(f"mutation: with {what} taken out of tests.yml, the pull request structure check fails (and the text did contain it)", old in WF_TEXT and mutated != WF_TEXT and not pr_ok(yaml.safe_load(mutated)), what)
# the verdict step's wiring: its shell judges $PLAN (the plan job) and $SHARDS (the shard jobs), so its env must hand it exactly those results; swapped, a failed shard would be read as the plan's result and the other way round
def wired(yy):
    step = next((s for s in yy["jobs"]["suites"]["steps"] if s.get("name") == SHARDED), {})
    return step.get("env", {}).get("PLAN") == "${{ needs.shards.result }}" and step.get("env", {}).get("SHARDS") == "${{ needs.measure.result }}"
check("tests.yml: the step 'run the selection, sharded' reads PLAN from `needs.shards.result` (the plan job) and SHARDS from `needs.measure.result` (the shard jobs)", wired(y))
WIRE_OLD = "          PLAN: ${{ needs.shards.result }}\n          SHARDS: ${{ needs.measure.result }}\n        run: |\n          [ \"$PLAN\" = success ] || { echo \"::error::the plan of the selection was"
WIRE_MUT = {
    "the two results swapped (PLAN from the shard jobs, SHARDS from the plan job)": WIRE_OLD.replace("PLAN: ${{ needs.shards.result }}", "PLAN: ${{ needs.measure.result }}", 1).replace("SHARDS: ${{ needs.measure.result }}", "SHARDS: ${{ needs.shards.result }}", 1),
    "SHARDS read from the plan job as well (a failed shard would pass)": WIRE_OLD.replace("SHARDS: ${{ needs.measure.result }}", "SHARDS: ${{ needs.shards.result }}", 1),
    "PLAN read from the shard jobs as well (a failed plan would pass)": WIRE_OLD.replace("PLAN: ${{ needs.shards.result }}", "PLAN: ${{ needs.measure.result }}", 1),
}
for what, new in WIRE_MUT.items():
    mutated = WF_TEXT.replace(WIRE_OLD, new, 1)
    check(f"mutation: with {what} in tests.yml, the wiring check fails (and the text did contain the step's env)", WF_TEXT.count(WIRE_OLD) == 1 and mutated != WF_TEXT and not wired(yaml.safe_load(mutated)), what)
# merge, in the throwaway repo: its suites split over two shard maps
here = tool("list").stdout.split(); whole = json.loads(MAP.read_text())
def part(names, commit=None, p=None):
    p = T / f"part-{len(list(T.glob('part-*')))}.json"
    p.write_text(json.dumps({**whole, "commit": commit or whole["commit"], "suites": {n: whole["suites"].get(n, {"ok": True, "seconds": 1, "py": {}}) for n in names}})); return str(p)
A, B = part(here[:2]), part(here[2:])
MERGED = T / "merged.json"
r = tool("merge", "--map", str(MERGED), A, B)
check("merge: two shard maps of one commit make one map with every suite", r.returncode == 0 and sorted(json.loads(MERGED.read_text())["suites"]) == sorted(here), (r.stdout, r.stderr))
r = tool("merge", "--map", str(MERGED), A, A, B)
check("merge: a suite in two shards fails it, by name", r.returncode == 1 and "in more than one shard: " + ", ".join(here[:2]) in r.stdout, r.stdout)
r = tool("merge", "--map", str(MERGED), A)
check("merge: a suite in no shard fails it, by name, and the map is still written without it", r.returncode == 1 and "in no shard's map (not measured): " + ", ".join(here[2:]) in r.stdout
      and sorted(json.loads(MERGED.read_text())["suites"]) == sorted(here[:2]), r.stdout)
r = tool("merge", "--map", str(T / "never.json"), A, part(here[2:], commit="0" * 40))
check("merge: maps of two commits are refused and nothing is written", r.returncode == 2 and "not of one commit" in r.stdout and not (T / "never.json").exists(), r.stdout)
# run --report and complete: the check that stands in for the measured map in the merge queue's and main's plain run ("every suite ran once and none failed"). `run --report` writes one report a shard;
# `complete` reads them all and fails on a suite in no report (a shard skipped or cut short), in two reports (overlapping lists), unknown, failed, or a report of another commit or of no plain run.
RHEAD = subprocess.run(["git", "-C", str(R), "rev-parse", "HEAD"], check=True, capture_output=True, text=True).stdout.strip()
REPS = T / "reports"; REPS.mkdir()
def report(names, commit=None, failed=(), kind=sm.RUN_REPORT, raw=None):
    p = REPS / f"run-{len(list(REPS.glob('run-*.json')))}.json"
    p.write_text(raw if raw is not None else json.dumps({"kind": kind, "commit": commit or RHEAD, "suites": {n: {"ok": n not in failed, "seconds": 1.5} for n in names}}))
    return str(p)
rr = REPS / "deeper" / "made-by-run.json"
r = tool("run", "-T", "120", "--report", str(rr), "a", "z")
rep_made = json.loads(rr.read_text()) if rr.exists() else None
check("run --report: the suites ran as ever, and the report holds the head commit, the kind `run-report` (not a map: no `format`), and for each suite that ran whether it passed and how long it took; the folder is made",
      r.returncode == 0 and rep_made and rep_made["kind"] == sm.RUN_REPORT and rep_made["commit"] == RHEAD and "format" not in rep_made and sorted(rep_made["suites"]) == ["a", "z"]
      and all(e["ok"] is True and isinstance(e["seconds"], (int, float)) for e in rep_made["suites"].values()), (r.returncode, r.stderr[-300:], rep_made))
rn = REPS / "never.json"
r = tool("run", "-T", "120", "--report", str(rn))
check("run --report: no suite named is still exit 2 and writes no report (an empty list is never a green run, and never a report that `complete` could count)", r.returncode == 2 and not rn.exists(), (r.returncode, r.stderr))
check("run --help says what --report writes", "--report" in tool("run", "--help").stdout)
here = tool("list").stdout.split()
def complete_of(*paths):
    r = tool("complete", *paths)
    return r.returncode, r.stdout + r.stderr
ca = complete_of(report(here[:2]), report(here[2:]))
cb = complete_of(report(here))
check("complete: the reports of every shard together hold every suite of the checkout once, none failed, all of the head commit: exit 0, the count said (one report or many)",
      ca[0] == 0 and cb[0] == 0 and f"all {len(here)} suites" in ca[1] and "in 2 report(s)" in ca[1] and "in 1 report(s)" in cb[1], (ca, cb))
cm = complete_of(report(here[:3]))
check("complete: a suite in no report (a shard that was skipped, cut short or ran nothing) fails it and is named", cm[0] == 1 and f"in no report (not run): {here[3]}" in cm[1], cm)
cm2 = complete_of(report(here[:1]), report(here[1:2]))
check("complete: two shards' reports with the rest of the suites missing name every one of them", cm2[0] == 1 and f"in no report (not run): {', '.join(here[2:])}" in cm2[1], cm2)
cf = complete_of(report(here[:2]), report(here[2:], failed=(here[2],)))
check("complete: a suite that failed fails it and is named, though every suite is in a report", cf[0] == 1 and f"failed: {here[2]}" in cf[1] and "in no report" not in cf[1], cf)
cd = complete_of(report(here[:2]), report(here[1:]))
check("complete: a suite in two reports (overlapping lists) fails it and is named", cd[0] == 1 and f"in more than one report: {here[1]}" in cd[1], cd)
cu = complete_of(report([*here, "ghost"]))
check("complete: a suite that is not one of this checkout's fails it and is named (a stale list)", cu[0] == 1 and "not a suite of this checkout: ghost" in cu[1], cu)
cc = complete_of(report(here[:2]), report(here[2:], commit="0" * 40))
check("complete: a report of another commit than the checkout's fails it", cc[0] == 1 and "of another commit than this checkout's" in cc[1], cc)
cn = complete_of()
check("complete: no report at all fails it, saying so and that no suite ran", cn[0] == 1 and "no report was handed on" in cn[1] and "in no report (not run)" in cn[1], cn)
cg = complete_of(report(here, raw="not json"))
check("complete: a file that is not JSON fails it (named), not a crash", cg[0] == 1 and "cannot be read as a report" in cg[1] and "Traceback" not in cg[1], cg)
cl = complete_of(report(here, raw="[1, 2]"))
check("complete: a file that is JSON but not a report fails it", cl[0] == 1 and "is not a report of a plain run" in cl[1] and "Traceback" not in cl[1], cl)
cmp_ = complete_of(MAP)
check("complete: a measured map handed in place of a report is refused (a map has no kind `run-report`)", cmp_[0] == 1 and "is not a report of a plain run" in cmp_[1], cmp_)
cx = complete_of(str(REPS / "no-such-report.json"))
check("complete: a report that is not there fails it", cx[0] == 1 and "cannot be read as a report" in cx[1], cx)
ck = complete_of(report(here, kind="map"))
check("complete: a file of another kind fails it", ck[0] == 1 and "is not a report of a plain run" in ck[1], ck)
check("complete: a good report beside a bad one still fails (one unreadable file never makes the rest pass)", complete_of(report(here), report(here, raw="not json"))[0] == 1)
# a merge-queue entry runs its picks and the day's slice (`select --slice`): `complete --only <them>` wants exactly those suites, once each, none failed
plan3 = " ".join(here[:3])
def complete_only(planned, *paths):
    r = tool("complete", "--only", planned, *paths)
    return r.returncode, r.stdout + r.stderr
co_ok = complete_only(plan3, report(here[:2]), report(here[2:3]))
co_miss = complete_only(plan3, report(here[:2]))
co_extra = complete_only(plan3, report(here[:4]))
co_fail = complete_only(plan3, report(here[:3], failed=(here[1],)))
co_dup = complete_only(plan3, report(here[:2]), report(here[1:3]))
co_ghost = complete_only(plan3 + " ghost", report(here[:3]))
co_none = complete_only("", report(here[:3]))
check("complete --only: the reports hold exactly the planned suites, once each, none failed: exit 0, and the count is the plan's, not the checkout's",
      co_ok[0] == 0 and f"all {len(here[:3])} suites" in co_ok[1] and f"all {len(here)} suites" not in co_ok[1], co_ok)
check("complete --only: a planned suite in no report fails it and is named; a suite that ran but was not planned fails it; a planned suite that failed or ran twice fails it",
      co_miss[0] == 1 and f"in no report (not run): {here[2]}" in co_miss[1] and co_extra[0] == 1 and f"not a planned suite of this checkout: {here[3]}" in co_extra[1]
      and co_fail[0] == 1 and f"failed: {here[1]}" in co_fail[1] and co_dup[0] == 1 and f"in more than one report: {here[1]}" in co_dup[1], (co_miss, co_extra, co_fail, co_dup))
check("complete --only: a plan with a name that is no suite of this checkout, or with no name, fails it (a stale or empty plan never passes by wanting less), and with no --only every suite is wanted as before",
      co_ghost[0] == 1 and "ghost" in co_ghost[1] and co_none[0] == 1 and complete_of(report(here[:3]))[0] == 1, (co_ghost, co_none))

check("suitemap.py has no `stamp` command any more (the proof of a commit is the queue run's own check, read by the proof job), and `complete` is listed in the usage",
      tool("stamp", "--sha", "x").returncode == 2 and "complete" in tool("--help").stdout, tool("stamp").stderr[-200:])

# the proof job of tests.yml (main's push): it reads the merge-queue run of the commit and accepts it only when that run was green and its `suites` job has exactly one green step "run every suite, measured"
(STUB / "gh").write_text("""#!/bin/sh
# stands for `gh`: logs the call, answers `api .../jobs` with $STUB_GH_JOBS, any other `api` call with $STUB_GH_RUNS, `issue list` with $STUB_GH_ISSUE
echo "gh $*" >> "$STUB_GH_LOG"
case "$1" in
  api) case "$2" in */jobs*) printf '%s\\n' "$STUB_GH_JOBS" ;; *) printf '%s\\n' "$STUB_GH_RUNS" ;; esac ;;
  issue) [ "$2" != list ] || printf '%s\\n' "$STUB_GH_ISSUE" ;;
esac
exit 0
""")
os.chmod(STUB / "gh", 0o755)
GHLOG = T / "gh.log"
SHA40 = "ab" * 20
def gh_sh(step, calls=False, cwd=None, **env):
    GHLOG.write_text("")
    out = step_sh(step, cwd=cwd, REPO="o/r", GITHUB_SHA=SHA40, GITHUB_STEP_SUMMARY=str(T / "summary.md"), STUB_GH_LOG=str(GHLOG), **env)
    return (*out, GHLOG.read_text()) if calls else out
find_st = next(st for st in prj["steps"] if st.get("id") == "find")
ran_st = next(st for st in prj["steps"] if st.get("id") == "ran")
final_st = next(st for st in prj["steps"] if st.get("id") == "final")
f1 = gh_sh(find_st, calls=True, STUB_GH_RUNS="123456")
f2 = gh_sh(find_st, STUB_GH_RUNS="")
f3 = gh_sh(find_st, STUB_GH_RUNS="12;rm")
check("proof job, finding the queue's run: it asks for the merge_group runs of this very commit (head_sha) and takes the id that comes back; none, or anything but digits, is no run (and not a failed step)",
      f1[0] == 0 and f1[2] == ["run_id=123456"] and "event=merge_group" in f1[3] and f"head_sha={SHA40}" in f1[3] and f2[0] == 0 and f2[2] == ["run_id="] and f3[0] == 0 and f3[2] == ["run_id="], (f1, f2[:3], f3[:3]))
jq = find_st["run"]
check("proof job, finding the queue's run: only a completed, successful run of tests.yml itself counts, the newest of them (another workflow's merge-group run never proves a commit)",
      all(s in jq for s in ('startswith(".github/workflows/tests.yml")', '.status == "completed"', '.conclusion == "success"', "sort_by(.created_at) | last")), jq[-400:])
g1, g0, g2, ge = (gh_sh(ran_st, calls=True, RUN_ID="55", STUB_GH_JOBS=n) for n in ("1", "0", "2", ""))
check("proof job, reading the queue run's jobs: exactly one green step `run every suite, measured` in the job `suites` proves it (and says which run); none, two or an unreadable answer does not",
      g1[0] == 0 and "run 55" in g1[1] and "actions/runs/55/jobs" in g1[3] and g0[0] == 1 and g2[0] == 1 and ge[0] == 1, (g1[:2], g0[:2], g2[:2], ge[:2]))
check("proof job, reading the queue run's jobs: the job is the one named `suites` and the step the one release.sh reads, concluded success (a skipped step has another conclusion)",
      'select(.name == "suites")' in ran_st["run"] and 'select(.name == "run every suite, measured" and .conclusion == "success")' in ran_st["run"], ran_st["run"][-400:])
fa = gh_sh(final_st, RAN="success", FOUND="9")
fb = [gh_sh(final_st, RAN=x, FOUND="9") for x in ("failure", "skipped", "cancelled")]
check("proof job, the verdict: `proven=true` and the run id only when the check of the queue's run succeeded; a failed, skipped or canceled check is `proven=false` and the whole run follows",
      fa[2] == ["proven=true", "run_id=9"] and all(x[0] == 0 and x[2] == ["proven=false"] for x in fb), (fa[2], [x[2] for x in fb]))
check("tests.yml: the proof job can never fail the run (continue-on-error on the job and on the steps that can fail), asks for no more than reading runs (`actions: read`), has no checkout, and hands on `proven` and `run_id`",
      prj.get("continue-on-error") is True and all(st.get("continue-on-error") is True for st in prj["steps"] if st.get("id") in ("find", "ran"))
      and prj["permissions"] == {"actions": "read"} and prj["outputs"] == {"proven": "${{ steps.final.outputs.proven }}", "run_id": "${{ steps.final.outputs.run_id }}"}
      and not any("checkout" in st.get("uses", "") for st in prj["steps"]), (prj.get("permissions"), prj.get("outputs")))
check("tests.yml: the proof job reads the queue's run of the pushed commit only: its `if` is main's push, and its ran-step waits for a found run",
      holds(prj["if"], "push", "refs/heads/main") is True and all(holds(prj["if"], *EVENTS[k][:2]) is False for k in EVENTS if k not in ("a push to main", "a proven push to main")) and ran_st["if"] == "steps.find.outputs.run_id != ''", prj["if"])

# the verdict step's wiring: it must read the check of the reports as `steps.check.outcome`; swapped or dropped, a short run would pass
VERD_OLD = "          CHECKED: ${{ steps.check.outcome }}\n"
def verdict_wired(yy):
    st = next((s for s in yy["jobs"]["suites"]["steps"] if s.get("name") == "run every suite, measured"), {})
    return st.get("env", {}).get("CHECKED") == "${{ steps.check.outcome }}" and st.get("env", {}).get("PLAN") == "${{ needs.shards.result }}" and st.get("env", {}).get("SHARDS") == "${{ needs.measure.result }}"
check("tests.yml: the verdict step reads CHECKED from the check of the reports, PLAN from the plan job and SHARDS from the shard jobs", verdict_wired(y))
VERD_MUT = {
    "CHECKED read from the plan job (a short run would pass)": VERD_OLD.replace("steps.check.outcome", "needs.shards.result"),
    "CHECKED read from the reports' download (a short run would pass)": VERD_OLD.replace("steps.check.outcome", "steps.reports.outcome"),
    "CHECKED taken out": "",
}
for what, new in VERD_MUT.items():
    mutated = WF_TEXT.replace(VERD_OLD, new, 1)
    check(f"mutation: with {what} in tests.yml, the verdict wiring check fails (and the text did contain it)", WF_TEXT.count(VERD_OLD) == 1 and mutated != WF_TEXT and not verdict_wired(yaml.safe_load(mutated)), what)
MUT_STRUCT = {
    "the check step's `complete` call": (WF_TEXT.replace("suitemap.py complete ${ONLY:+--only \"$ONLY\"} \"$@\"", "suitemap.py list"), "check step"),
    "the check step's own condition": (WF_TEXT.replace("        id: check\n        if: needs.changes.outputs.fast != 'true' && ((github.event_name == 'push' && github.ref == 'refs/heads/main' && needs.proof.outputs.proven != 'true') || github.event_name == 'merge_group')\n", "        id: check\n        if: github.event_name == 'pull_request'\n"), "check step"),
}
for what, (mutated, _) in MUT_STRUCT.items():
    yy = yaml.safe_load(mutated)
    cs = next(s for s in yy["jobs"]["suites"]["steps"] if s.get("name") == "check that every suite ran")
    check(f"mutation: with {what} spoiled in tests.yml, a queue entry would no longer run the check (the structure check sees it)",
          mutated != WF_TEXT and not ("suitemap.py complete ${ONLY:+--only \"$ONLY\"} \"$@\"" in cs["run"] and holds(cs["if"], *EVENTS[MG][:2]) is True), what)

# ---- the scheduled refresh (suitemap-refresh.yml): the map is made here, no longer by the gate
RF_PATH = os.path.join(SCR, "..", ".github", "workflows", "suitemap-refresh.yml")
rf = yaml.safe_load(open(RF_PATH, encoding="utf-8")); rf_on = rf[True]
rj = rf["jobs"]
check("suitemap-refresh.yml: it exists and suitemap.py's CI_WORKFLOW names it (fetch and the test-trim report read the map from its runs)",
      os.path.isfile(RF_PATH) and sm.CI_WORKFLOW == ".github/workflows/suitemap-refresh.yml" and rf["name"] == "suitemap-refresh", sm.CI_WORKFLOW)
check("suitemap-refresh.yml: it runs on a schedule twice a day and by hand, on no other event (never on a pull request, a push or the queue), and TRACE_MAX_AGE (hours) is longer than the schedule's interval so a run re-traces only the suites that are old",
      sorted(rf_on) == ["schedule", "workflow_dispatch"] and len(rf_on["schedule"]) == 1 and re.fullmatch(r"\d+ 3,15 \* \* \*", rf_on["schedule"][0]["cron"]) and isinstance(sm.TRACE_MAX_AGE, int) and sm.TRACE_MAX_AGE > 12, (rf_on, sm.TRACE_MAX_AGE))
check("suitemap-refresh.yml: its own concurrency group (not tests.yml's, so it never queues a gate run and a gate run never cancels it), and a run in progress is never cancelled by the next (the map is saved by the one that finishes)",
      rf["concurrency"] == {"group": "suitemap-refresh", "cancel-in-progress": False} and "suitemap-refresh" not in y["concurrency"]["group"], rf.get("concurrency"))
check("suitemap-refresh.yml: the jobs are the plan, the shards, the merge and the report; the token reads the checkout alone, and only the report job may write (issues), and it reads the checkout too, nothing else does",
      sorted(rj) == ["measure", "refresh", "report", "shards"] and rf["permissions"] == {"contents": "read"} and rj["report"]["permissions"] == {"contents": "read", "issues": "write"}
      and not any("permissions" in rj[n] for n in ("shards", "measure", "refresh")), (rf.get("permissions"), sorted(rj)))
check(f"suitemap-refresh.yml: the plan makes {sm.SHARDS} lists from the newest map and the shards are a matrix of 0..{sm.SHARDS - 1} (fail-fast off) that run their own list MEASURED, with the earlier map as --prev, and write a map of their own",
      f"suitemap.py plan --of {sm.SHARDS} --traced --map .suitemap/map.json" in next(st for st in rj["shards"]["steps"] if st.get("id") == "plan")["run"]
      and [k for k in rj["shards"]["outputs"] if k != "fresh"] == [f"shard{i}" for i in range(sm.SHARDS)]
      and rj["measure"]["strategy"]["matrix"]["shard"] == list(range(sm.SHARDS)) and rj["measure"]["strategy"]["fail-fast"] is False and rj["measure"]["needs"] == "shards"
      and re.search(r"exec uv run --locked --only-group tests python tests/suitemap\.py measure -T \"\$MEASURE_T\" --prev \.suitemap/map\.json --map \"\.suitemap/shard-\$SHARD\.json\" \$SELECTED",
                    next(st for st in rj["measure"]["steps"] if st.get("name") == "run this shard's suites, measured")["run"]), rj["measure"].get("strategy"))
check("suitemap-refresh.yml: a shard hands its map on as the artifact suitemap-shard-<n> (hidden folder, kept a day, replaced on a re-run), whatever the suites did",
      (lambda s: s["uses"].startswith("actions/upload-artifact@") and s["with"]["name"] == "suitemap-shard-${{ matrix.shard }}" and s["with"]["include-hidden-files"] is True and s["with"]["overwrite"] is True
       and s["with"]["retention-days"] == 1 and s["if"].startswith("always()"))(next(st for st in rj["measure"]["steps"] if st.get("name") == "hand the shard's map on")), None)
rsteps = [st.get("name") or st.get("uses") for st in rj["refresh"]["steps"]]
check("suitemap-refresh.yml: the merge job runs whatever the shards did (`!cancelled()`), and its steps go: the shards' maps, the merge, the check that the map is whole, keep, save, publish, audit",
      rj["refresh"]["if"].replace("${{", "").replace("}}", "").strip() == "!cancelled() && needs.shards.outputs.fresh != 'true'" and sorted(rj["refresh"]["needs"]) == ["measure", "shards"]
      and [rsteps.index(n) for n in ("the shards' maps", "merge the shards' maps", "the map is whole", "keep the map", "save the map", "publish the map", "audit the selection")] == sorted(rsteps.index(n) for n in ("the shards' maps", "merge the shards' maps", "the map is whole", "keep the map", "save the map", "publish the map", "audit the selection")), rsteps)
save_rf = next(st for st in rj["refresh"]["steps"] if st.get("name") == "save the map")
pub_rf = next(st for st in rj["refresh"]["steps"] if st.get("name") == "publish the map")
aud_rf = next(st for st in rj["refresh"]["steps"] if st.get("name") == "audit the selection")
check("suitemap-refresh.yml: the map is saved to the cache under its own key per run (suitemap-<commit>-<run id>: a cache entry cannot be overwritten, and the newest `suitemap-` entry is the one every reader restores)",
      save_rf["uses"].startswith("actions/cache/save@") and save_rf["with"]["key"] == "suitemap-${{ github.sha }}-${{ github.run_id }}" and save_rf["with"]["path"] == ".suitemap/map.json" and "if" not in save_rf, save_rf)
check("suitemap-refresh.yml: the map is published as the artifact `suitemap` (never turns the run red, replaces the earlier, hidden folder, kept 14 days: longer than a few failed 12-hour runs), the file `suitemap.py fetch` and the test-trim report take",
      pub_rf["continue-on-error"] is True and pub_rf["with"]["name"] == "suitemap" and pub_rf["with"]["overwrite"] is True and pub_rf["with"]["include-hidden-files"] is True and pub_rf["with"]["path"] == ".suitemap/map.json"
      and pub_rf["with"]["retention-days"] >= 7 and "if" not in pub_rf, pub_rf)
check("suitemap-refresh.yml: the audit of the selection compares the earlier map with the new one at this commit (`audit --old … --new … --to ${{ github.sha }}`), and only when both exist",
      "suitemap.py audit --old .suitemap/old.json --new .suitemap/new.json --to ${{ github.sha }}" in aud_rf["run"] and "new.json" in aud_rf["if"] and "old.json" in aud_rf["if"], aud_rf)
whole_rf = next(st for st in rj["refresh"]["steps"] if st.get("name") == "the map is whole")
wv = {(p, s, m): step_sh(whole_rf, PLAN=p, SHARDS=s, MERGED=m)[0] for p in ("success", "failure", "skipped") for s in ("success", "failure", "skipped", "cancelled") for m in ("success", "failure", "skipped")}
check("suitemap-refresh.yml: the map is kept and saved only when the plan, every shard and the merge each succeeded (the step after the merge fails on any other result, a skipped one included)",
      wv[("success", "success", "success")] == 0 and all(v == 1 for k, v in wv.items() if k != ("success", "success", "success")) and whole_rf["env"] == {"PLAN": "${{ needs.shards.result }}", "SHARDS": "${{ needs.measure.result }}", "MERGED": "${{ steps.merge.outcome }}"}, {k: v for k, v in wv.items() if v == 0})
merge_rf = next(st for st in rj["refresh"]["steps"] if st.get("id") == "merge")
check("suitemap-refresh.yml: the merge step is continue-on-error (its verdict is read by the step after it) and merges every shard's map the artifacts brought", merge_rf["continue-on-error"] is True and "suitemap.py merge --map .suitemap/new.json" in merge_rf["run"] and ".suitemap/shards/shard-*.json" in merge_rf["run"], merge_rf["run"])
# the alert: an open issue titled "the suite map refresh failed" is made or commented on when the run did not finish green, and closed by the next green run
rep_job = rj["report"]; rep_st = next(st for st in rep_job["steps"] if st.get("name") == "open, update or close the issue")
check("suitemap-refresh.yml: the report job waits for the plan, the shards and the merge, runs whatever they did, and reads their three results",
      sorted(rep_job["needs"]) == ["measure", "refresh", "shards"] and rep_job["if"] == "${{ !cancelled() && needs.shards.outputs.fresh != 'true' }}"
      and rep_job["env"]["RESULTS"] == "${{ needs.shards.result }} ${{ needs.measure.result }} ${{ needs.refresh.result }}" and rep_job["env"]["TITLE"] == "the suite map refresh failed", rep_job.get("env"))
def alert(results, issue=""):
    rc, out, _, log = gh_sh(rep_st, calls=True, cwd=CHECKOUT, RESULTS=results, TITLE=rep_job["env"]["TITLE"], RUN_ID="12345", STUB_GH_ISSUE=issue)
    return rc, [l for l in log.splitlines() if l.startswith("gh issue") and l.split()[2] != "list"]
al = {"green, no issue": alert("success success success"), "green, issue open": alert("success success success", "7"),
      "failed, no issue": alert("success failure skipped"), "failed, issue open": alert("success failure skipped", "7"), "a shard cancelled": alert("success cancelled success"), "merge skipped": alert("success success skipped")}
check("suitemap-refresh.yml, the alert: a green run with no issue does nothing, and closes the one that is open; a run that failed, was cancelled or skipped its merge opens an issue (or comments on the open one) and fails the job, so the run is red in the Actions list",
      al["green, no issue"] == (0, []) and al["green, issue open"][0] == 0 and [l.split()[2] for l in al["green, issue open"][1]] == ["close"]
      and al["failed, no issue"][0] == 1 and [l.split()[2] for l in al["failed, no issue"][1]] == ["create"]
      and al["failed, issue open"][0] == 1 and [l.split()[2] for l in al["failed, issue open"][1]] == ["comment"]
      and al["a shard cancelled"][0] == 1 and al["merge skipped"][0] == 1, al)
check("suitemap-refresh.yml, the alert: the issue it opens says the earlier map stays in use (what a person needs to know, in plain words) and names the run by id, never a link", "The last good map stays in use" in rep_st["run"] and "$RUN_ID" in rep_st["run"] and "RUN_URL" not in rep_st["run"])
# ---- a scheduled run whose commit already has the newest saved map ends after the plan job
fresh_st = next(st for st in rj["shards"]["steps"] if st.get("id") == "fresh")
map_st = next(st for st in rj["shards"]["steps"] if st.get("name") == "the suite map")
plan_rf = next(st for st in rj["shards"]["steps"] if st.get("id") == "plan")
check("suitemap-refresh.yml, fresh: the shards job exposes `fresh`, from the step `fresh`, which reads the key the map step matched; the plan runs only when not fresh, and the map step comes before both",
      rj["shards"]["outputs"].get("fresh") == "${{ steps.fresh.outputs.fresh }}" and map_st.get("id") == "map" and plan_rf["if"] == "steps.fresh.outputs.fresh != 'true'"
      and [st.get("id") for st in rj["shards"]["steps"] if st.get("id") in ("map", "fresh", "plan")] == ["map", "fresh", "plan"], rj["shards"]["outputs"])
check("suitemap-refresh.yml, fresh: measure, refresh and report are each gated on `fresh`, so a fresh run raises or closes nothing",
      rj["measure"]["if"] == "needs.shards.outputs.fresh != 'true'" and all("needs.shards.outputs.fresh != 'true'" in rj[n]["if"] for n in ("refresh", "report")), [rj[n]["if"] for n in ("measure", "refresh", "report")])
check("suitemap-refresh.yml, fresh: the step reads the event, the matched key and the commit through env (nothing interpolated into the script), and compares the whole commit",
      fresh_st["env"] == {"EVENT": "${{ github.event_name }}", "MATCHED": "${{ steps.map.outputs.cache-matched-key }}", "SHA": "${{ github.sha }}"} and "${{" not in fresh_st["run"]
      and '"$EVENT" != schedule' in fresh_st["run"] and '"$mapsha" != "$SHA"' in fresh_st["run"], fresh_st)
GOOD = "a" * 40
def fresh_of(event, key, sha=GOOD):
    rc, out, lines = step_sh(fresh_st, EVENT=event, MATCHED=key, SHA=sha)
    return rc, lines
fcases = {"same commit, schedule": (fresh_of("schedule", f"suitemap-{GOOD}-123456"), "fresh=true"),
          "other commit, schedule": (fresh_of("schedule", "suitemap-" + "b" * 40 + "-123456"), "fresh=false"),
          "prefix of the commit, schedule": (fresh_of("schedule", f"suitemap-{GOOD[:39]}-123456"), "fresh=false"),
          "longer than the commit, schedule": (fresh_of("schedule", f"suitemap-{GOOD}0-123456"), "fresh=false"),
          "no key (a miss), schedule": (fresh_of("schedule", ""), "fresh=false"),
          "same commit, manual run": (fresh_of("workflow_dispatch", f"suitemap-{GOOD}-123456"), "fresh=false"),
          "garbage key, schedule": (fresh_of("schedule", "whatever"), "fresh=false"),
          "no commit in the key, schedule": (fresh_of("schedule", "suitemap-"), "fresh=false"),
          "empty commit and empty key part, schedule": (fresh_of("schedule", "suitemap--1", ""), "fresh=false")}
check("suitemap-refresh.yml, fresh: true only for a scheduled run whose matched key holds exactly this commit; a manual run, another commit, a partial commit, no key or an unreadable key measure",
      all(r == (0, [want]) for r, want in fcases.values()), {k: v[0] for k, v in fcases.items()})
check("fetch reads the refresh workflow's runs: the file `suitemap.py fetch` names is the file that exists and the name test-trim's report passes to gh is its basename",
      os.path.basename(sm.CI_WORKFLOW) == "suitemap-refresh.yml" and "suitemap-refresh.yml" in open(os.path.join(SCR, "..", "tools", "test_trim_report.py"), encoding="utf-8").read(), None)
# every cache restore of the suite map (an actions/cache/restore step, and an actions/cache step, which restores too) reads the newest entry: key suitemap-newest, restore-keys suitemap-. The skip logic reads the commit off the matched key (suitemap-<commit>-<run id>),
# so the prefix is pinned here; a restore with another key or prefix would read an unrelated entry and be taken for this commit's map.
def map_restores(wf):
    jobs = yaml.safe_load(open(os.path.join(SCR, "..", ".github", "workflows", wf), encoding="utf-8"))["jobs"].values()
    return [s.get("with", {}) for j in jobs for s in j.get("steps", []) if re.match(r"actions/cache(/restore)?@", str(s.get("uses", ""))) and "suitemap" in str(s.get("with", {}).get("path", ""))]
MAP_RESTORES = {wf: map_restores(wf) for wf in ("suitemap-refresh.yml", "tests.yml")}
check("the suite map's cache restores in suitemap-refresh.yml and tests.yml: each file has one, and every one is key suitemap-newest with restore-keys suitemap-",
      all(ws and all(w.get("key") == "suitemap-newest" and w.get("restore-keys") == "suitemap-" for w in ws) for ws in MAP_RESTORES.values()),
      {wf: [(w.get("key"), w.get("restore-keys")) for w in ws] for wf, ws in MAP_RESTORES.items()})
K = T / "cancel"; (K / "tests").mkdir(parents=True); MARK = T / "marks"; MARK.mkdir()
for f in ("run-suite", "suitemap.py", "_pytest_suites.py", "_launcher.py"): shutil.copy(os.path.join(SCR, f), K / "tests" / f)
for f in ("pyproject.toml", "uv.lock"): shutil.copy(os.path.join(SCR, "..", f), K / f)
os.chmod(K / "tests/run-suite", 0o755)
SAYS = f"import os, pathlib\npathlib.Path({str(MARK)!r}, '{{0}}').write_text(f\"{{{{os.getpid()}}}} {{{{os.environ['TMPDIR']}}}}\")\n"
(K / "tests/slow_scenario.py").write_text(SAYS.format("slow") + "import time\ntime.sleep(120)\n")
(K / "tests/stubborn_scenario.py").write_text("import signal\nsignal.signal(signal.SIGINT, signal.SIG_IGN)\n" + SAYS.format("stubborn") + "import time\ntime.sleep(120)\n")
(K / "tests/after_scenario.py").write_text(SAYS.format("after"))
subprocess.run(["git", "-C", str(K), "init", "-q"], check=True); subprocess.run(["git", "-C", str(K), "add", "-A"], check=True)
subprocess.run(["git", "-C", str(K), "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "k"], check=True)
KENV = {k: v for k, v in os.environ.items() if not k.startswith(("COVERAGE_", "SUITEMAP_", "GITHUB_", "VIRTUAL_ENV"))}   # UV_PROJECT_ENVIRONMENT stays: the shared one

def cancel(suite, first, then=None, cmd="run -T 600", env=None):
    """start CI's step for `suite` then `after`, signal its top process as the runner does once the suite runs; what was left"""
    for m in MARK.iterdir(): m.unlink()
    p = subprocess.Popen(["bash", "-c", f"{STEP} {cmd} {suite} after"], cwd=K, env={**KENV, **(env or {})},
                         stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    end = time.time() + 120
    while not (MARK / suite).exists() and time.time() < end and p.poll() is None: time.sleep(0.1)
    time.sleep(0.3)
    pid, scratch = (MARK / suite).read_text().split() if (MARK / suite).exists() else ("0", "")
    os.kill(p.pid, first); t0 = time.time(); still = None
    if then:
        time.sleep(2); still = p.poll() is None and os.path.exists(f"/proc/{pid}"); os.kill(p.pid, then); t0 = time.time()
    try: rc = p.wait(timeout=20)
    except subprocess.TimeoutExpired: rc = None
    secs = time.time() - t0
    gone = pid != "0" and not os.path.exists(f"/proc/{pid}")
    if not gone and pid != "0": os.kill(int(pid), signal.SIGKILL)       # a failed check leaves nothing running
    if rc is None: p.kill(); p.wait()
    return {"pid": pid, "rc": rc, "secs": round(secs, 2), "gone": gone, "left": bool(scratch) and os.path.exists(scratch),
            "after": (MARK / "after").exists(), "still": still, "out": (p.stdout.read() or "")[-600:]}

c = cancel("slow", signal.SIGINT)
check("a CI cancel (SIGINT to the step's uv alone): the suite and run-suite end within the runner's 7.5 s, run-suite's folder is gone, no further suite runs",
      c["pid"] != "0" and c["rc"] == 130 and c["secs"] < 7.5 and c["gone"] and not c["left"] and not c["after"] and "stopped by SIGINT" in c["out"], c)
c = cancel("stubborn", signal.SIGINT, signal.SIGTERM)
check("a suite that ignores SIGINT: the runner's SIGTERM ends it, cleanup included (5 s, twice the runner's 2.5, for a busy box), and no further suite runs",
      c["pid"] != "0" and c["still"] is True and c["rc"] is not None and c["secs"] < 5 and c["gone"] and not c["left"] and not c["after"], c)
FAKE = T / "faketimeout"; FAKE.mkdir()   # a timeout that dies on a signal and passes nothing on: its suite runs in the background
(FAKE / "timeout").write_text('#!/bin/sh\nshift 3\n"$@" &\nwait\n'); os.chmod(FAKE / "timeout", 0o755)
c = cancel("slow", signal.SIGINT, env={"PATH": f"{FAKE}:{KENV['PATH']}"})
check("a timeout that dies on the cancel's SIGINT without passing it on: the last TERM to the suite's group still ends it, cleanup included",
      c["pid"] != "0" and c["rc"] == 130 and c["secs"] < 7.5 and c["gone"] and not c["left"] and not c["after"], c)
if use_strace:
    c = cancel("slow", signal.SIGINT, cmd="measure -T 600 --map m.json")
    check("a cancel of the measured run (strace inside timeout, which blocks fatal signals): the traced suite still ends at once and cleans up",
          c["pid"] != "0" and c["rc"] == 130 and c["secs"] < 7.5 and c["gone"] and not c["left"] and not c["after"] and not (K / "m.json").exists(), c)
else:
    print("skipped: the measured run's cancel check (strace is missing, or this run is already traced)")

# [ahead tail b]
# ---- the docstring tripwire (Wed Nov 11th 2026). A docstring-only change of an undecorated function selects by name (tests/suitemap.py, *Docstrings*): that
# is sound while nothing reaches a function by a variable name and reads its docstring, or registers it somewhere that builds a description from it. The
# checkout's Python (every .py file and every script with a python shebang, under the root) is scanned for the common forms that do either; the number of
# uses of each form in each file is pinned below, so a new use, in a file that already has one or not, fails this scenario until its author has looked at
# whether the selection still reaches it and then pins it with the reason. The tripwire selects nothing: it only makes a new use fail here.
# Not covered, and said so in tests/suitemap.py: vars(fn)["__doc__"], operator.attrgetter("__doc__"), an eval or exec string, and a registry applied by
# another call shape (typer or click `command()(f)` applied through a variable, a framework we do not use today).
import ast, collections
DOC_REG = {"add_tool", "command", "add_api_route", "tool", "resource", "prompt", "from_function", "add_resource", "add_prompt"}
DOC_NAMES = ("getdoc", "getmembers", "get_docstring", "render_doc")
def doc_forms(src):
    """the docstring-reading and docstring-registering forms a Python source uses, each with the number of its uses"""
    out = collections.Counter()
    for n in ast.walk(ast.parse(src)):
        if isinstance(n, ast.Attribute) and n.attr in ("__doc__",) + DOC_NAMES:
            out[n.attr] += 1
        elif isinstance(n, ast.Name) and n.id in DOC_NAMES + ("pydoc", "doctest"):
            out[n.id] += 1
        elif isinstance(n, ast.Import):
            for a in n.names:
                if a.name.split(".")[0] in ("pydoc", "doctest"):
                    out[a.name.split(".")[0]] += 1
        elif isinstance(n, ast.ImportFrom):
            if (n.module or "").split(".")[0] in ("pydoc", "doctest"):
                out[n.module.split(".")[0]] += 1
            for a in n.names:
                if a.name in DOC_NAMES:
                    out[a.name] += 1
                if a.name == "*":
                    out["import *"] += 1
                if a.name in DOC_REG:
                    out[f"import {a.name}"] += 1
        elif isinstance(n, ast.Call):
            f = n.func
            if isinstance(f, ast.Name) and f.id == "getattr" and any(isinstance(a, ast.Constant) and a.value == "__doc__" for a in n.args):
                out["getattr __doc__"] += 1
            if isinstance(f, ast.Name) and f.id == "help":
                out["help("] += 1
            if isinstance(f, ast.Attribute) and f.attr in DOC_REG:
                out[f".{f.attr}("] += 1
            if isinstance(f, ast.Name) and f.id in DOC_REG - {"tool", "command", "resource", "prompt"}:
                out[f"{f.id}("] += 1
            if isinstance(f, ast.Call) and isinstance(f.func, ast.Name) and f.func.id in DOC_REG:
                out[f"{f.func.id}()("] += 1
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            for d in n.decorator_list:
                if isinstance(d, ast.Attribute) and d.attr in DOC_REG:
                    out[f"@.{d.attr}"] += 1
                elif isinstance(d, ast.Name) and d.id in DOC_REG - {"command", "resource", "prompt"}:
                    out[f"@{d.id}"] += 1
    return out
# (file, form): (number of uses, why the rule covers them). A module's own docstring (`client.__doc__`, `prj.__doc__`) is read by name and is not part of the rule.
DOCUSE_ALLOW = {
    ("tests/member_reach_scenario.py", "@.tool"): (1, "the suite registers a made-up tool of its own to check that an unlisted tool is refused; it reads no product docstring"),
    ("stackshot/web/tools/slack_post.py", ".tool("): (1, "the mcp.tool(...)(function) registration in this tool's register: the function is called by name, and the description is given in the call, so its docstring is not a registry's read"),
    ("stackshot/web/tools/brief.py", ".tool("): (1, "the mcp.tool(...)(function) registration in this tool's register: the function is called by name, and the description is given in the call, so its docstring is not a registry's read"),
    ("stackshot/web/tools/get.py", ".tool("): (1, "the mcp.tool(...)(function) registration in this tool's register: the function is called by name, and the description is given in the call, so its docstring is not a registry's read"),
    ("stackshot/web/tools/files.py", ".tool("): (1, "the mcp.tool(...)(function) registration in this tool's register: the function is called by name, and the description is given in the call, so its docstring is not a registry's read"),
    ("stackshot/web/tools/create.py", ".tool("): (1, "the mcp.tool(...)(function) registration in this tool's register: the function is called by name, and the description is given in the call, so its docstring is not a registry's read"),
    ("stackshot/web/tools/update.py", ".tool("): (1, "the mcp.tool(...)(function) registration in this tool's register: the function is called by name, and the description is given in the call, so its docstring is not a registry's read"),
    ("stackshot/web/tools/complete.py", ".tool("): (2, "the mcp.tool(...)(function) registrations in this tool's register: the function is called by name, and the description is given in the call, so its docstring is not a registry's read"),
    ("stackshot/web/tools/sessions.py", ".tool("): (1, "the mcp.tool(...)(function) registration in this tool's register: the function is called by name, and the description is given in the call, so its docstring is not a registry's read"),
    ("stackshot/web/tools/message.py", ".tool("): (1, "the mcp.tool(...)(function) registration in this tool's register: the function is called by name, and the description is given in the call, so its docstring is not a registry's read"),
    ("stackshot/web/tools/canvas.py", ".tool("): (1, "the mcp.tool(...)(function) registration in this tool's register: the function is called by name, and the description is given in the call, so its docstring is not a registry's read"),
    ("stackshot/web/tools/route.py", ".tool("): (1, "the mcp.tool(...)(function) registration in this tool's register: the function is called by name, and the description is given in the call, so its docstring is not a registry's read"),
    ("stackshot/web/tools/anchors.py", ".tool("): (1, "the mcp.tool(...)(function) registration in this tool's register: the function is called by name, and the description is given in the call, so its docstring is not a registry's read"),
    ("stackshot/web/tools/invite.py", ".tool("): (1, "the mcp.tool(...)(function) registration in this tool's register, made on a board that can invite: the function is called by name, and the description is given in the call, so its docstring is not a registry's read"),
    ("stackshot/web/tools/autonomy.py", ".tool("): (1, "the mcp.tool(...)(function) registration in this tool's register: the function is called by name, and the description is given in the call, so its docstring is not a registry's read"),
    ("stackshot/web/tools/start.py", ".tool("): (1, "the mcp.tool(...)(function) registration in this tool's register: the function is called by name, and the description is given in the call, so its docstring is not a registry's read"),
    ("stackshot/web/tools/rules.py", ".tool("): (2, "the mcp.tool(...)(function) registrations in this tool's register: the function is called by name, and the description is given in the call, so its docstring is not a registry's read"),
    ("stackshot/web/tools/rules.py", ".resource("): (1, "the mcp.resource(...)(function) registration of the rules resource: given its description in the call"),
    ("tests/requestlog_scenario.py", "@.tool"): (2, "the two tools of a throwaway FastMCP instance, registered to see how a call is named in the request log; no docstring is read"),
    ("tests/board_no_agent_scenario.py", "@.tool"): (2, "the two tools of the suite's throwaway FastMCP stand-in brain (put_page and get_page); no docstring is read, a client lists their descriptions from the stand-in"),
    ("tests/_frontdoor_brains.py", "@.tool"): (5, "the four tools of the throwaway FastMCP stand-in brain the several-brains front door scenario and probe run against (one has an argument named board) and the one tool of the stand-in board; no docstring is read, a client lists their descriptions from the stand-in"),
    ("tests/agent_key_signin_scenario.py", ".add_tool("): (1, "the registration of the generated stand-in tools, beyond reading and editing pages, on one throwaway FastMCP stand-in brain of the agent-key sign-in scenario; no docstring is read, a client lists the tools from the stand-in"),
    ("tests/frontdoor_caller_only_scenario.py", ".add_tool("): (1, "the registration of one generated stand-in tool for each name of the classified catalog in the throwaway FastMCP stand-in brain the caller-only front door scenario runs against; no docstring is read, the description is given in the call"),
    ("tests/frontdoor_caller_only_scenario.py", ".from_function("): (1, "the same registration: the stand-in tool made from a function by name, with its description given in the call"),
    ("tests/frontdoor_pages_scenario.py", "@.tool"): (7, "the seven tools of the throwaway FastMCP stand-in brain the page-written front door scenario runs against; no docstring is read, a client lists their descriptions from the stand-in"),
    ("tests/frontdoor_board_scenario.py", "@.tool"): (1, "a probe tool added to the real board for two checks and removed after them, which answers who the call is for and whether it is held; no docstring is read"),
    ("tests/frontdoor_member_rules_scenario.py", ".tool("): (1, "the registration of the stand-in tools of the throwaway FastMCP boards and brains the member rules scenario runs against; no docstring is read, the tools have none"),
    ("tests/frontdoor_scenario.py", "@.tool"): (15, "the fifteen tools of the throwaway FastMCP stand-ins (five of a board, five of a brain, two of a board with a clashing argument name, three of two boards with uneven tool sets) the front door is tested against; no docstring is read, a client lists their descriptions from the stand-in"),
    ("tests/frontdoor_skills_scenario.py", "@.tool"): (8, "the eight tools of the throwaway FastMCP stand-in brain the shared skills front door scenario runs against (one is deliberately in no classification table); no docstring is read, a client lists their descriptions from the stand-in"),
    ("tests/create_mockup_number_scenario.py", "import *"): (1, "the create-check scenarios' own fixture (tests/_create_env.py); no function of the checkout is read through it by a docstring"),
    ("tests/elsewhere_address_note_scenario.py", "import *"): (1, "the create-check scenarios' own fixture (tests/_create_env.py); no function of the checkout is read through it by a docstring"),
    ("tests/create_by_no_date_scenario.py", "import *"): (1, "the create-check scenarios' own fixture (tests/_create_env.py); no function of the checkout is read through it by a docstring"),
    ("tests/create_one_pass_scenario.py", "import *"): (1, "the create-check scenarios' own fixture (tests/_create_env.py); no function of the checkout is read through it by a docstring"),
    ("tests/create_other_board_scenario.py", "import *"): (1, "the create-check scenarios' own fixture (tests/_create_env.py); no function of the checkout is read through it by a docstring"),
    ("tests/bare_board_id_scenario.py", "import *"): (1, "the create-check scenarios' own fixture (tests/_create_env.py); no function of the checkout is read through it by a docstring"),
    ("tests/create_page_notice_scenario.py", "import *"): (1, "the create-check scenarios' own fixture (tests/_create_env.py); no function of the checkout is read through it by a docstring"),
    ("tests/release_queue_scenario.py", "import *"): (1, "the release harness's own helpers; no function of the checkout is read through them by a docstring"),
    ("tests/release_scenario.py", "import *"): (1, "the release harness's own helpers; no function of the checkout is read through them by a docstring"),
    ("tests/release_running_scenario.py", "import *"): (1, "the release harness's own helpers; no function of the checkout is read through them by a docstring"),
    ("tests/release_running_scenario.py", ".command("): (5, "release_running.command(n, limit) is the module's own function that builds the ssh command, not a registry"),
    ("tests/event_wait_scenario.py", "__doc__"): (2, "client.__doc__ twice, a module docstring: read by name, unchanged rule"),
    ("tests/locale_pages_scenario.py", "__doc__"): (1, "i18n.__doc__, a module docstring: read by name, unchanged rule"),
    ("tests/model_scenario.py", "__doc__"): (1, "_wt_get.stackshot_get.__doc__, a decorated tool: unchanged rule"),
    ("tests/project_record_scenario.py", "__doc__"): (1, "prj.__doc__, a module docstring: read by name, unchanged rule"),
    ("tests/question_scenario.py", "__doc__"): (2, "client.__doc__ (module, by name) and telling.pilot_charge.__doc__ (a function it names: the name rule selects the suite)"),
    ("tests/rebullet_scenario.py", "__doc__"): (1, "rd_tool.__doc__, a module docstring: read by name, unchanged rule"),
    ("tests/released_scenario.py", "__doc__"): (6, "client.__doc__ six times, a module docstring: read by name, unchanged rule"),
    ("tests/retired_inputs_scenario.py", "__doc__"): (1, "_client.__doc__, a module docstring: read by name, unchanged rule"),
    ("tests/script_post_kinds_scenario.py", "__doc__"): (2, "client.__doc__ (module, by name) and terminal_prompt_svc._terminal_prompt.__doc__ (a function it names: the name rule selects the suite)"),
    ("tests/step_proof_scenario.py", "__doc__"): (2, "client.__doc__ twice, a module docstring: read by name, unchanged rule"),
    ("tests/standby_copy_scenario.py", "getmembers"): (1, "TarFile.getmembers on the stream under test, a tar archive's member list: no function's docstring is read"),
    ("tools/frontdoor_cutover.py", ".command("): (7, "frontdoor_switch.command(script, *args) builds the shell line a person pastes to run the undo script, not a registry"),
    ("tools/frontdoor_snapshot.py", ".command("): (1, "frontdoor_switch.command(script, *args) builds a shell line a person pastes, not a registry"),
    ("tools/frontdoor_undo.py", ".command("): (9, "frontdoor_switch.command(script, *args) builds the shell line a person pastes to run the undo script again, not a registry"),
}
def doc_uses(files):
    """(file, form, uses found, uses pinned) for every form of {path: source} whose number of uses is not the number the allow list pins"""
    out = []
    for f, src in sorted(files.items()):
        found = doc_forms(src)
        for x in sorted(set(found) | {x for (g, x) in DOCUSE_ALLOW if g == f}):
            pinned = DOCUSE_ALLOW.get((f, x), (0, ""))[0]
            if found.get(x, 0) != pinned:
                out.append((f, x, found.get(x, 0), pinned))
    return out
CK = os.path.dirname(SCR)
scan, scan_bad = {}, []
for dp_, dirs_, names_ in os.walk(CK):
    dirs_[:] = sorted(d_ for d_ in dirs_ if not d_.startswith(".") and d_ not in ("__pycache__", "node_modules"))
    for nm_ in sorted(names_):
        fp_ = os.path.join(dp_, nm_)
        try:
            with open(fp_, "rb") as fh_:
                head_ = fh_.read(200)
            if nm_.endswith(".py") or (head_.startswith(b"#!") and b"python" in head_.split(b"\n")[0]):
                scan[os.path.relpath(fp_, CK)] = open(fp_, encoding="utf-8").read()
                doc_forms(scan[os.path.relpath(fp_, CK)])
        except (OSError, UnicodeDecodeError, SyntaxError, ValueError):
            scan_bad.append(os.path.relpath(fp_, CK))
drift = doc_uses(scan)
check("TRIPWIRE every Python file of the checkout can be read and parsed (an unreadable one is a use nobody looked at)", not scan_bad, scan_bad)
check("TRIPWIRE the use of every form that reads or registers a docstring is the pinned number on the allow list (DOCUSE_ALLOW): a changed count "
      "(" + "; ".join(f"{f}: {x} used {n}x, pinned {k}" for f, x, n, k in drift) + ") is a new or a removed use: look at the new use, does suite selection "
      "(tests/suitemap.py, *Docstrings*) still reach a suite that reads that function's docstring after a docstring-only change? Then pin the new count with a one-line reason",
      not drift, drift)
check("TRIPWIRE every allow list entry names a file the scan reads", all(f in scan for f, _ in DOCUSE_ALLOW), [f for f, _ in DOCUSE_ALLOW if f not in scan])
for what, code, form in (("getattr(x, '__doc__')", "d = getattr(m.f, '__doc__')", "getattr __doc__"), ("x.__doc__", "d = fns[name].__doc__", "__doc__"),
                         ("inspect.getdoc", "import inspect\nd = inspect.getdoc(f)", "getdoc"), ("an alias of getdoc", "from inspect import getdoc as gd\nd = gd(f)", "getdoc"),
                         ("inspect.getmembers", "import inspect\nm = inspect.getmembers(mod)", "getmembers"),
                         ("help(getattr(m, n))", "help(getattr(m, n))", "help("), ("ast.get_docstring", "import ast\nd = ast.get_docstring(node)", "get_docstring"),
                         ("from ast import get_docstring", "from ast import get_docstring\nd = get_docstring(node)", "get_docstring"),
                         ("pydoc.render_doc", "import pydoc\nt = pydoc.render_doc(f)", "render_doc"), ("import pydoc", "import pydoc\nt = pydoc.render_doc(f)", "pydoc"),
                         ("doctest", "import doctest\ndoctest.testmod(mod)", "doctest"), ("from X import *", "from mod import *", "import *"),
                         ("add_tool", "srv.add_tool(f)", ".add_tool("), ("a bare add_tool", "from srv import add_tool\nadd_tool(f)", "add_tool("),
                         (".command(", "app.command()(f)", ".command("), ("add_api_route", "app.add_api_route('/x', f)", ".add_api_route("),
                         (".tool(", "mcp.tool()(f)", ".tool("), ("a bare tool()(f)", "from reg import tool\ntool()(f)", "tool()("),
                         ("from reg import tool", "from reg import tool\ntool(f)", "import tool"), ("@mcp.tool without parentheses", "@mcp.tool\ndef f(x):\n    return 1", "@.tool"),
                         ("@tool without parentheses", "@tool\ndef f(x):\n    return 1", "@tool")):
    flagged = [x for _f, x, _n, _k in doc_uses({"tests/new_scenario.py": code})]
    check(f"TRIPWIRE fires on a new use: {what} in a new suite", form in flagged, flagged)
real_q = "tests/question_scenario.py"
check("TRIPWIRE a new use in a file that already has an entry for that form fails (getattr(m, n).__doc__ appended to question_scenario.py)",
      doc_uses({real_q: scan[real_q]}) == [] and doc_uses({real_q: scan[real_q] + "\ndef zz(m, n): return getattr(m, n).__doc__\n"}) == [(real_q, "__doc__", 3, 2)],
      doc_uses({real_q: scan[real_q] + "\ndef zz(m, n): return getattr(m, n).__doc__\n"}))
check("TRIPWIRE a removed use fails too, so the pinned count is never stale (one client.__doc__ taken out of question_scenario.py)",
      doc_uses({real_q: scan[real_q].replace("help_text = client.__doc__", "help_text = ''", 1)}) == [(real_q, "__doc__", 1, 2)],
      doc_uses({real_q: scan[real_q].replace("help_text = client.__doc__", "help_text = ''", 1)}))
check("TRIPWIRE stays quiet on the listed uses and on a bare module __doc__ (print(__doc__))",
      doc_uses({f: scan[f] for f, _ in DOCUSE_ALLOW}) == [] and doc_uses({"tests/new_scenario.py": "print(__doc__)"}) == [])

# ---- the annotation tripwire (Thu Nov 12th 2026). The names of a plain def's annotations are no read in a file with postponed annotations while that def's name is
# only ever called (tests/suitemap.py, *Imports and annotations*): nothing then evaluates them. That holds while nothing fetches a function by a variable name and hands
# it to a reader of annotations. The scan above lists the Python of the checkout; the forms that evaluate or carry annotations are pinned per file below, so a new use
# fails this scenario until its author has looked at whether the def it reaches keeps its annotations as reads. The tripwire selects nothing.
# Not covered: an eval or exec string, an annotations subscript by a computed key, a framework that evaluates annotations of a plain function it finds by a variable name.
ANN_NAMES = ("get_type_hints", "get_annotations", "__annotations__", "annotationlib", "TypeAdapter", "create_model", "validate_call", "update_wrapper", "__wrapped__", "wraps", "__annotate__")
def ann_forms(src):
    """the forms that evaluate, copy or inspect annotations a Python source uses, each with the number of its uses"""
    out = collections.Counter()
    for n in ast.walk(ast.parse(src)):
        if isinstance(n, ast.Attribute) and n.attr in ANN_NAMES:
            out[n.attr] += 1
        elif isinstance(n, ast.Name) and n.id in ANN_NAMES:
            out[n.id] += 1
        elif isinstance(n, ast.Import):
            out["annotationlib"] += sum(a.name.split(".")[0] == "annotationlib" for a in n.names)
        elif isinstance(n, ast.ImportFrom):
            out["annotationlib"] += (n.module or "").split(".")[0] == "annotationlib"
            for a in n.names:
                if a.name in ANN_NAMES:
                    out[a.name] += 1
        elif isinstance(n, ast.keyword) and n.arg == "eval_str":
            out["eval_str"] += 1
        elif isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id in ("getattr", "hasattr", "setattr") \
                and any(isinstance(a, ast.Constant) and a.value in ("__annotations__", "__annotate__", "__wrapped__") for a in n.args):
            out["getattr of __annotations__ or __wrapped__"] += 1
        elif isinstance(n, ast.Subscript) and isinstance(n.slice, ast.Constant) and n.slice.value in ("__annotations__", "__annotate__"):
            out["subscript of __annotations__"] += 1   # f.__dict__["__annotations__"], vars(f)["__annotations__"]
    return +out
ANNUSE_ALLOW = {
    ("stackshot/model/schema.py", "get_type_hints"): (2, "fields() reads the field declarations of the two TypedDicts, Item and Metadata: no function is reached by it"),
    ("stackshot/web/app.py", "wraps"): (1, "functools.wraps once: the standby wrapper of custom_route, a decorator's wrapper"),
    ("stackshot/model/faults.py", "wraps"): (1, "functools.wraps once: `collected`, the decorator of update_unlocked and create_item, keeps the signature of the write it wraps visible; nothing evaluates an annotation, and the writes are called by name, never reached through a variable"),
    ("stackshot/service/shell_links.py", "wraps"): (1, "functools.wraps once: `on_write`, the wrapper of update_unlocked and the create write that rewrites their text arguments; nothing evaluates an annotation, and the writes are called by name"),
    ("stackshot/service/call_args.py", "wraps"): (1, "functools.wraps once: `CallArgs.flat`, which lets create_item and complete_item be called by their object or flat and keeps their signature visible; nothing evaluates an annotation, and the writes are called by name"),
    ("stackshot/core/timing.py", "wraps"): (2, "functools.wraps twice: the two wrappers of `timed` (plain and async); nothing evaluates an annotation, and a timed function passed as a value is already a read of its names"),
    ("tests/read_only_scenario.py", "getattr of __annotations__ or __wrapped__"): (3, "hasattr(endpoint, '__wrapped__') twice and getattr of it once: whether a route is wrapped, and by which wrapper call, nothing is evaluated"),
}
def ann_uses(files):
    """(file, form, uses found, uses pinned) for every form of {path: source} whose number of uses is not the number the allow list pins"""
    out = []
    for f, src in sorted(files.items()):
        found = ann_forms(src)
        for x in sorted(set(found) | {x for (g, x) in ANNUSE_ALLOW if g == f}):
            pinned = ANNUSE_ALLOW.get((f, x), (0, ""))[0]
            if found.get(x, 0) != pinned:
                out.append((f, x, found.get(x, 0), pinned))
    return out
drift = ann_uses(scan)
check("TRIPWIRE the use of every form that evaluates, copies or inspects annotations is the pinned number on the allow list (ANNUSE_ALLOW): a changed count "
      "(" + "; ".join(f"{f}: {x} used {n}x, pinned {k}" for f, x, n, k in drift) + ") is a new or a removed use: look at it, can it reach a plain function by a variable name that "
      "the names rule (tests/suitemap.py, *Imports and annotations*) took to be only called? Then pin the new count with a one-line reason", not drift, drift)
check("TRIPWIRE every annotation allow list entry names a file the scan reads", all(f in scan for f, _ in ANNUSE_ALLOW), [f for f, _ in ANNUSE_ALLOW if f not in scan])
for what, code, form in (("typing.get_type_hints", "import typing\nh = typing.get_type_hints(f)", "get_type_hints"), ("from typing import get_type_hints", "from typing import get_type_hints\nh = get_type_hints(f)", "get_type_hints"),
                         ("inspect.get_annotations", "import inspect\nh = inspect.get_annotations(f)", "get_annotations"), ("fn.__annotations__", "a = fns[name].__annotations__", "__annotations__"),
                         ("inspect.signature(eval_str=True)", "import inspect\ns = inspect.signature(f, eval_str=True)", "eval_str"), ("annotationlib", "import annotationlib\nannotationlib.get_annotations(f)", "annotationlib"),
                         ("from annotationlib import X", "from annotationlib import get_annotations\nget_annotations(f)", "annotationlib"), ("a pydantic TypeAdapter", "from pydantic import TypeAdapter\nTypeAdapter(f)", "TypeAdapter"),
                         ("create_model", "from pydantic import create_model\ncreate_model('M')", "create_model"), ("validate_call", "from pydantic import validate_call\nvalidate_call(f)", "validate_call"),
                         ("functools.update_wrapper", "import functools\nfunctools.update_wrapper(g, f)", "update_wrapper"), ("functools.wraps", "import functools\nh = functools.wraps(f)(g)", "wraps"),
                         ("g.__wrapped__", "x = g.__wrapped__", "__wrapped__"), ("getattr(f, '__annotations__')", "a = getattr(f, '__annotations__')", "getattr of __annotations__ or __wrapped__"),
                         ("f.__annotate__", "a = f.__annotate__", "__annotate__"), ("f.__dict__['__annotations__']", "a = f.__dict__['__annotations__']", "subscript of __annotations__"),
                         ("vars(f)['__annotations__']", "a = vars(f)['__annotations__']", "subscript of __annotations__")):
    flagged = [x for _f, x, _n, _k in ann_uses({"tests/new_scenario.py": code})]
    check(f"TRIPWIRE fires on a new use of an annotation reader: {what} in a new suite", form in flagged, flagged)
real_s = "stackshot/model/faults.py"
check("TRIPWIRE a new use in a file that already has an entry for that form fails (one more functools.wraps appended to model/faults.py)",
      ann_uses({real_s: scan[real_s]}) == [] and ann_uses({real_s: scan[real_s] + "\nimport functools\nz = functools.wraps(len)\n"}) == [(real_s, "wraps", 2, 1)],
      ann_uses({real_s: scan[real_s] + "\nimport functools\nz = functools.wraps(len)\n"}))
check("TRIPWIRE stays quiet on the listed uses and on a bare function def (def f(x: int) -> int)",
      ann_uses({f: scan[f] for f, _ in ANNUSE_ALLOW}) == [] and ann_uses({"tests/new_scenario.py": "def f(x: int) -> int:\n    return x"}) == [])

# ---- route registrations (Thu Nov 12th 2026): a function decorated @reg.custom_route binds its own key, <enumerate-routes>, and only a reader of the routes (http_app,
# routes, run_async, ...) matches it; @reg.tool keeps <enumerate>, which every listing attribute reads. A synthetic map, nothing measured: the suites are named for what
# they read. ha: http_app; ro: routes; li: the listing attributes of tools, resources and prompts, never http_app or routes; dy, dv, dd: every name of the module
# (getattr with a name that is not a literal, vars, dir); nm: the route's own name; ur: a tool's name; rs, hb, lb: no word of the registry in their
# own file, they run `serve` (reads run_async), `builder` (reads http_app) and `lister` (reads list_tools) in a subprocess, as the map says; dg: getattr(reg, <variable>)
# on an object that is not a module (no key under either rule: kept as it was).
R = T / "repo4"; R.mkdir()
git("init", "-q", "-b", "main")
write("rmod.py", '''
    """a module with a registry of tools and routes"""
    class Reg:
        def __init__(self):
            self.t, self.r = {}, []
        def tool(self, desc):
            def add(fn):
                self.t[fn.__name__] = desc
                return fn
            return add
        def custom_route(self, path):
            def add(fn):
                self.r.append((path, fn))
                return fn
            return add
        def list_tools(self):
            return sorted(self.t)
        def http_app(self):
            return list(self.r)
        @property
        def routes(self):
            return list(self.r)
        async def run_async(self):
            return self.http_app()

    reg = Reg()

    @reg.custom_route("/ping")
    def ping():
        return "pong"

    @reg.tool(desc="says hi")
    def hello():
        return "hi"

    @reg.custom_route("/both")
    @reg.tool(desc="a route first, then a tool")
    def both():
        return 1

    @reg.tool(desc="a tool first, then a route")
    @reg.custom_route("/both2")
    def both2():
        return 2

    def lister():
        return reg.list_tools()

    def builder():
        return reg.http_app()

    def serve():
        return reg.run_async()
''')
RSUITES = {
    "ha": "import rmod\napp = rmod.reg.http_app()\n",
    "ro": "import rmod\nassert rmod.reg.routes\n",
    "li": "import rmod\nrmod.reg.list_tools(); rmod.reg.get_tools(); rmod.reg.list_resources(); rmod.reg.list_prompts(); rmod.reg._tool_manager\n",
    "dy": "import rmod\nname = input()\ngetattr(rmod, name)\n",
    "dv": "import rmod\nvars(rmod)\n",
    "dd": "import rmod\ndir(rmod)\n",
    "nm": "import rmod\nrmod.ping()\n",
    "ur": "import rmod\nrmod.hello()\n",
    "rs": "import subprocess, sys\nsubprocess.run([sys.executable, '-c', 'import rmod; rmod.serve()'])\n",
    "hb": "import subprocess, sys\nsubprocess.run([sys.executable, '-c', 'import rmod; rmod.builder()'])\n",
    "lb": "import subprocess, sys\nsubprocess.run([sys.executable, '-c', 'import rmod; rmod.lister()'])\n",
    "dg": "import rmod\nname = input()\ngetattr(rmod.reg, name)\n",
}
for s, body in RSUITES.items(): write(f"tests/{s}_scenario.py", body)
harness_stub(R)
base4 = commit("base of the route cases")
RRAN = {"ur": ["", "hello"], "nm": ["", "ping"], "rs": ["", "serve"], "hb": ["", "builder"], "lb": ["", "lister"]}
RM = T / "map4.json"
RM.write_text(json.dumps({"format": 1, "commit": base4, "strace": True, "suites": {
    s: {"ok": True, "failed": False, "files": [], "dirs": ["", "tests"], "whole": [], "py": {"rmod.py": RRAN.get(s, [""])}, "seconds": 1} for s in RSUITES}}))
def route_sel(edit, msg, env=None):
    git("checkout", "-q", "-B", f"r{len(ran)}", base4)
    edit()
    head = commit(msg)
    r = tool("select", "--map", str(RM), "--to", head, env={"SUITEMAP_ROOT": str(R), **(env or {})})
    return sorted(r.stdout.split()), r.stderr
OLD_R = {"SUITEMAP_ROUTE_RULE": "R1"}
ROUTE_READERS = {"ha", "ro", "rs", "hb"}          # read the routes: http_app, routes, run_async (serve), http_app (builder)
EVERY_NAME = {"dy", "dv", "dd"}              # every name of the module
LISTERS = {"li", "lb"}                             # list the tools and nothing else
route_edit = lambda: sub("rmod.py", "def ping():", "def ping(x=None):")
tool_edit = lambda: sub("rmod.py", 'desc="says hi"', 'desc="says hello"')
out, err = route_sel(route_edit, "route header")
check("ROUTE 1 a route's header selects the readers of the routes (http_app, routes, a run of run_async or http_app by the map), the readers of its name and of every name of the module",
      set(out) == ROUTE_READERS | EVERY_NAME | {"nm"}, (out, err))
check("ROUTE 2 a route's header does not select the suites that only list the tools (list_tools and the other listing attributes, direct or run by the map), nor a reader of another name",
      not (set(out) & (LISTERS | {"ur", "dg"})), (out, err))
out_old, err_old = route_sel(route_edit, "route header, old rule", OLD_R)
check("ROUTE 3 under SUITEMAP_ROUTE_RULE=R1 the same edit selects the listers too, and not the suite that serves the app by run_async (rs): the old answer; the narrowing and rs are the rule's",
      set(out_old) == (ROUTE_READERS - {"rs"}) | EVERY_NAME | LISTERS | {"nm"} and set(out) == (set(out_old) - LISTERS) | {"rs"}, (out_old, err_old))
out, err = route_sel(tool_edit, "tool header")
check("ROUTE 4 a tool's header (@reg.tool) still selects every lister, every reader of the routes and every reader of every name, and the reader of its name (no regression)",
      set(out) == LISTERS | ROUTE_READERS | EVERY_NAME | {"ur"}, (out, err))
out_old, err_old = route_sel(tool_edit, "tool header, old rule", OLD_R)
check("ROUTE 4b a tool edit selects everything the old rule did, and the suite that serves the app (rs), which serves the tools too", set(out_old) | {"rs"} == set(out) and "rs" not in out_old, (out, out_old))
out, err = route_sel(lambda: (route_edit(), tool_edit()), "a route and a tool in one change")
check("ROUTE 5 a route and a tool changed together select what the tool does and what names the route", set(out) == LISTERS | ROUTE_READERS | EVERY_NAME | {"ur", "nm"}, (out, err))
for nm_, fn_ in (("both", "def both():"), ("both2", "def both2():")):
    out, err = route_sel(lambda: sub("rmod.py", fn_, fn_.replace("():", "(x=None):")), f"{nm_}: a route and a tool decorating one function")
    check(f"ROUTE 5b {nm_}: a function decorated with a route and a tool, in either order, binds both keys and selects the listers too", set(out) == LISTERS | ROUTE_READERS | EVERY_NAME, (out, err))
out, err = route_sel(lambda: sub("rmod.py", 'return "pong"', 'return "pong!"'), "route body")
check("ROUTE 6 a route's body alone reaches the suites that ran it by the map (nm), not the readers of the registry", set(out) == {"nm"}, (out, err))
out, err = route_sel(lambda: sub("rmod.py", 'self.r.append((path, fn))', 'self.r.insert(0, (path, fn))'), "the registry's own code")
out_old, err_old = route_sel(lambda: sub("rmod.py", 'self.r.append((path, fn))', 'self.r.insert(0, (path, fn))'), "the registry's own code, old rule", OLD_R)
check("ROUTE 7 an edit of the registry's own code is not narrowed by the rule: the same answer as the old rule", out == out_old, (out, out_old))
out, err = route_sel(lambda: sub("rmod.py", "def serve():\n    return reg.run_async()", "def serve():\n    return reg.run_async() or 1"), "serve body")
check("ROUTE 8 an edit of the body of a function that serves the app (run_async) selects the suites that ran it by the map (rs), as for any function", out == ["rs"], (out, err))
out, err = route_sel(lambda: sub("rmod.py", 'def lister():\n    return reg.list_tools()', 'def lister():\n    return reg.list_tools() or []'), "lister body")
check("ROUTE 8b ... and a function that lists the tools only reaches its own runners (lb)", out == ["lb"], (out, err))
out_a, _ = route_sel(route_edit, "dg new")
out_b, _ = route_sel(route_edit, "dg old", OLD_R)
check("ROUTE 9 getattr(reg, <variable>) on an object that is not a module gives no key under either rule: the suite is selected by neither a route nor a tool edit "
      "(a gap as it was, named in tests/suitemap.py, *Route registrations*)", "dg" not in out_a and "dg" not in out_b, (out_a, out_b))
bad = tool("list", env={"SUITEMAP_ROOT": str(R), "SUITEMAP_ROUTE_RULE": "r3"})
check("ROUTE 10 a route rule that is not R1 or R2 is an error", bad.returncode != 0 and "SUITEMAP_ROUTE_RULE" in bad.stderr, (bad.returncode, bad.stderr[-300:]))
okr = tool("list", env={"SUITEMAP_ROOT": str(R), "SUITEMAP_ROUTE_RULE": " r1 "})
check("ROUTE 10b ... and r1 in lower case with spaces is R1", okr.returncode == 0, (okr.returncode, okr.stderr[-300:]))
# [ahead class c]
# ---- class attributes (Thu Nov 12th 2026): an edit of a literal assignment in the body of a plain class binds the attribute (cmod, ".K"), not the class, and is read by
# `.K`, by a string that names it, by a format token, and by every dynamic access. A synthetic map, nothing measured: the suites are named for what they read, and each
# one's scopes are what the map says it ran. Cfg is the plain class. ra, rst: `Cfg.K` read and stored in the suite's own file; rs: getattr(c, "K"); rf: "{c.K}";
# rm: runs Cfg.read_k (reads self.K); rd: getattr(c, <variable>); rv, ri, rj, rdump: vars(Cfg), dir(c), Cfg.__dict__, a method reading other.__dict__ (dynamic); rmx: vars() of a name
# that was a module once and is not now (dynamic). No `K`: ro runs Cfg.other, rsnap runs Cfg.snap (self.__dict__: an instance dict), rn reads .LIMIT only, rmj and rmi
# vars() / getattr() a module (an import and importlib.import_module), which is no read of a class attribute.
# Each guard of attr_setup / narrowable / attr_keys has a suite or a class that fails when the guard is removed (found by mutating a scratch copy of suitemap.py): the WHOLE
# table below is one class per reason an edit must bind the class (a decorator, a base, __slots__, __getattr__ and the other ATTR_NEVER dunders, a default or annotation that
# reads the class, a keyword, a metaclass, a method header calling locals / vars / dir / eval / exec); rlong, rlongn: a script over 160 characters that does or does not read
# Cfg.K; rpm, rpmk: mock.patch.multiple(Cfg, K=...) and **kw; rgms, rh<name>: inspect.getmembers_static and setattr / hasattr / delattr / vars / dir handed a class instance.
# globals() in a class body needs no class of its own: py_change already takes the whole file for a globals() call before it asks whether a class narrows.
R = T / "repo5"; R.mkdir()
git("init", "-q", "-b", "main")
write("cmod.py", '''
    """a module of classes whose attributes are edited"""
    import builtins
    import functools
    from builtins import vars as bvars
    from dataclasses import dataclass

    class Cfg:
        K = {"a": 1}
        LIMIT = 5
        def __init__(self):
            self.items = {}
        def read_k(self):
            return self.K
        def other(self):
            return 1
        def snap(self):
            return dict(self.__dict__)
        def dump(self, other):
            return other.__dict__
        def rebind(self, other):
            self = other
            return vars(self), self.__dict__

    class Pv:
        __P = 1
        def get(self):
            return self.__P
        def other(self):
            return 1

    @dataclass
    class Dec:
        DK = 1
        def other(self):
            return 1

    class Base:
        pass

    class Bas(Base):
        BK = 1
        def other(self):
            return 1

    class Slt:
        __slots__ = ("a",)
        SK = 1
        def other(self):
            return 1

    class Gat:
        GK = 1
        def __getattr__(self, name):
            return name
        def other(self):
            return 1

    class Der:
        A = 1
        B = A + 1
        def other(self):
            return 1

    class Dfl:
        DF = 1
        def other(self, x=DF):
            return x

    class Nlt:
        NK = len("ab")
        def other(self):
            return 1

    class Ann:
        AK: int = 1
        def other(self):
            return 1

    class Loc:
        LK = 1
        SNAP = dict(vars())
        def other(self):
            return 1

    class Meta(type):
        pass

    class Kw(metaclass=Meta):
        KK = 1
        def other(self):
            return 1

    class Mt:
        __match_args__ = ("x", "y")
        def swap(self):
            match self:
                case Mt(p, q):
                    return q, p

    class Eff:
        EK = 1
        open(__file__)
        def other(self):
            return 1

    class Sl:
        SL = 1; SQ = len("ab")
        def other(self):
            return 1

    class Hdr:
        HK = 1
        def other(self, ns=vars()):
            return 1

    class HdrL:
        X_HL = 1
        def other(self, ns=locals()):
            return 1

    class HdrD:
        X_HD = 1
        def other(self, ns=dir()):
            return 1

    class HdrE:
        X_HE = 1
        def other(self, ns=eval('1')):
            return 1

    class HdrX:
        X_HX = 1
        def other(self, ns=exec('')):
            return 1

    class Gta:
        X_GA = 1
        def __getattribute__(self, name):
            return object.__getattribute__(self, name)
        def other(self):
            return 1

    class Isc:
        X_IS = 1
        def __init_subclass__(cls, **kw):
            return None
        def other(self):
            return 1

    class Snm:
        X_SN = 1
        def __set_name__(self, owner, name):
            return None
        def other(self):
            return 1

    class Cgi:
        X_CG = 1
        def __class_getitem__(cls, item):
            return cls
        def other(self):
            return 1

    class HdrA:
        X_HA = 1
        def other(self, ns=bvars()):
            return 1

    class HdrB:
        X_HB = 1
        def other(self, ns=builtins.vars()):
            return 1

    class Lc:
        LK = 2
        @functools.lru_cache(maxsize=LK)
        def cached(self):
            return 1
        def other(self):
            return 1

    class OneL: K1 = 1

    class Cm:
        CK = 1
        @classmethod
        def reg(self):
            return self.__dict__
        @staticmethod
        def sreg(self):
            return self.__dict__
        def other(self):
            return 1

    class Sh:
        vars = len
        def m(self, objs):
            return list(map(vars, objs))

    class Fs:
        FK = 1
        def reg(this):
            return self.__dict__
        def other(this):
            return 1
    self = Fs

    class Uni:
        \u00f1ame = 1
        def other(self):
            return 1

    LIM2 = Cfg.LIMIT * 2
    def use_lim2():
        return LIM2
    def dflt(x=Cfg.LIMIT):
        return x
''')
INIT = ["", "Cfg.__init__"]
OTHER = ["", "Cfg.other"]
# a script a suite hands to a subprocess: over 160 characters, so over the old cap on a string that is scanned for the names it holds
LONG_SCRIPT = "import json, sys\nsys.path.insert(0, '.')\n" + "# padding padding\n" * 12 + "import cmod\nprint(json.dumps(cmod.Cfg.{name}))\n"
assert len(LONG_SCRIPT.format(name="K")) > 200
CSUITES = {
    "ra": ("import cmod\nprint(cmod.Cfg.K)\n", [""]),
    "rst": ("import cmod\ncmod.Cfg.K = {}\n", [""]),
    "rs": ("import cmod\nc = cmod.Cfg()\ngetattr(c, 'K')\n", INIT),
    "rf": ("import cmod\nc = cmod.Cfg()\nprint('{c.K}'.format(c=c))\n", INIT),
    "rd": ("import cmod\nc = cmod.Cfg()\nname = input()\ngetattr(c, name)\n", INIT),
    "rv": ("import cmod\nvars(cmod.Cfg)\n", INIT),
    "ri": ("import cmod\ndir(cmod.Cfg())\n", INIT),
    "rj": ("import cmod\ncmod.Cfg.__dict__\n", INIT),
    "rm": ("import cmod\ncmod.Cfg().read_k()\n", ["", "Cfg.read_k"]),
    "rdump": ("import cmod\n", ["", "Cfg.dump"]),
    "rmx": ("import cmod, importlib\nm = importlib.import_module('json')\nm = cmod.Cfg()\nvars(m)\n", OTHER),
    "ro": ("import cmod\n", OTHER),
    "rsnap": ("import cmod\n", ["", "Cfg.snap"]),
    "rn": ("import cmod\nc = cmod.Cfg()\nc.LIMIT\n", INIT),
    "rmj": ("import cmod, json\nvars(json)\ngetattr(json, input())\n", OTHER),
    "rmi": ("import cmod, importlib\nm = importlib.import_module('json')\nvars(m)\ngetattr(m, input())\n", OTHER),
    # more dynamic readers of an attribute by a name that is a value: setattr, hasattr, delattr, inspect.getattr_static, inspect.getmembers, operator.attrgetter,
    # operator.methodcaller, obj.__getattribute__(name), getattr(obj, "__dict__"), eval(name), getattr handed over as a value (map(getattr, objs, names)), and rrb: a method
    # that rebinds `self` and then reads self.__dict__ and vars(self) (the parameter is no longer the instance the method was called on)
    "rsa": ("import cmod\nc = cmod.Cfg()\nsetattr(c, input(), 1)\n", INIT),
    "rha": ("import cmod\nc = cmod.Cfg()\nhasattr(c, input())\n", INIT),
    "rda": ("import cmod\nc = cmod.Cfg()\ndelattr(c, input())\n", INIT),
    "rgs": ("import cmod, inspect\ninspect.getattr_static(cmod.Cfg, input())\n", INIT),
    "rgm": ("import cmod, inspect\ninspect.getmembers(cmod.Cfg)\n", INIT),
    "rag": ("import cmod, operator\noperator.attrgetter(input())(cmod.Cfg())\n", INIT),
    "rmcl": ("import cmod, operator\noperator.methodcaller(input())(cmod.Cfg())\n", INIT),
    "rga": ("import cmod\ncmod.Cfg().__getattribute__(input())\n", INIT),
    "rsd": ("import cmod\ngetattr(cmod.Cfg, '__dict__')\n", INIT),
    "rev": ("import cmod\neval(input())\n", INIT),
    "rgv": ("import cmod\nc = cmod.Cfg()\nlist(map(getattr, [c], [input()]))\n", INIT),
    "rrb": ("import cmod\n", ["", "Cfg.rebind"]),
    "rgms": ("import cmod, inspect\ninspect.getmembers_static(cmod.Cfg)\n", INIT),
    # the callee under another name: an import alias of getattr (rali_ga), operator.attrgetter (rali_ag), inspect.getmembers (rali_gm), eval (rali_ev); getattr as a value
    # under an alias (rali_gv); patch.multiple held in a variable (rali_pm). A builtin handed over where a function around it has a parameter of that name (rshn) is no builtin;
    # the same name in a function that binds nothing is (rshd)
    "rali_ga": ("import cmod\nfrom builtins import getattr as ga\nga(cmod.Cfg(), input())\n", INIT),
    "rali_ag": ("import cmod\nfrom operator import attrgetter as ag\nag(input())(cmod.Cfg())\n", INIT),
    "rali_gm": ("import cmod\nfrom inspect import getmembers as gm\ngm(cmod.Cfg)\n", INIT),
    "rali_ev": ("import cmod\nfrom builtins import eval as ev\nev(input())\n", INIT),
    "rali_gv": ("import cmod\nfrom builtins import getattr as ga\nlist(map(ga, [cmod.Cfg()], [input()]))\n", INIT),
    "rali_pm": ("import cmod\nfrom unittest import mock\npm = mock.patch.multiple\nkw = {}\nwith pm(cmod.Cfg, **kw):\n    pass\n", INIT),
    # a chain of three links through an import alias, written so that one pass over the edges does not close it (the deepest edge is met last): h -> g -> ag -> attrgetter
    "rali_ch": ("import cmod\ndef run():\n    h = g\n    h(input())(cmod.Cfg())\nif True:\n    if True:\n        from operator import attrgetter as ag\n    g = ag\nrun()\n", INIT),
    "rshd": ("import cmod\ndef a(vars):\n    return vars\ndef b(objs):\n    return list(map(vars, objs))\nb([cmod.Cfg()])\n", INIT),
    "rshn": ("import cmod\ndef a(vars, objs):\n    return list(map(vars, objs))\na(len, [cmod.Cfg()])\n", INIT),
    # a format token with a letter outside ASCII: '{c.\u00f1ame}'
    "ruf": ("import cmod\nc = cmod.Uni()\nprint('{c.\\u00f1ame}'.format(c=c))\n", ["", "Uni.other"]),
    "ruo": ("import cmod\nc = cmod.Uni()\n", ["", "Uni.other"]),
    # Cm: a classmethod gets the class as its first parameter, whatever it is called, so its self.__dict__ is the class's (rcm); Fs: a method whose first parameter is not
    # self reads the module-level name self, which here is the class (rfs). Both are selected by an edit of the class's attribute; the suite that ran another method is not
    "rcm": ("import cmod\n", ["", "Cm.reg"]),
    "rsm": ("import cmod\n", ["", "Cm.sreg"]),
    "rco": ("import cmod\n", ["", "Cm.other"]),
    # Sh: a name bound in a class body is not visible in its methods, so the vars a method hands to map is the builtin
    "rshc": ("import cmod\n", ["", "Sh.m"]),
    "rfs": ("import cmod\n", ["", "Fs.reg"]),
    "rfo": ("import cmod\n", ["", "Fs.other"]),
    # a module object is no class: vars() and getattr() of a module made by __import__, sys.modules[...], or either written in place are no read of a class attribute
    "rmn": ("import cmod\nm = __import__('json')\nvars(m)\ngetattr(m, input())\n", OTHER),
    "rms": ("import cmod, sys\nm = sys.modules['json']\nvars(m)\ngetattr(m, input())\n", OTHER),
    "rmp": ("import cmod\nvars(__import__('json'))\ngetattr(__import__('json'), input())\n", OTHER),
    # a keyword of a class pattern reads that attribute of the matched object (case Cfg(LIMIT=5)); a module-level statement and a def header of cmod itself read it at import
    "rmc": ("import cmod\nmatch cmod.Cfg():\n    case cmod.Cfg(LIMIT=5):\n        pass\n", INIT),
    "rml": ("import cmod\ncmod.use_lim2()\n", ["", "use_lim2"]),
    "rdf": ("import cmod\ncmod.dflt()\n", ["", "dflt"]),
    # a script longer than the string cap that a suite hands to a subprocess: rlong reads Cfg.K in it, rlongn reads another attribute (Cfg.other) of the same length
    "rlong": ("import subprocess, sys\nsubprocess.run([sys.executable, '-c', " + repr(LONG_SCRIPT.format(name="K")) + "])\n", INIT),
    "rlongn": ("import subprocess, sys\nsubprocess.run([sys.executable, '-c', " + repr(LONG_SCRIPT.format(name="other")) + "])\n", INIT),
    # mock.patch.multiple(Cfg, K=1) replaces K (rpm); with **kw it replaces names we cannot see (rpmk)
    "rpm": ("import cmod\nfrom unittest import mock\nwith mock.patch.multiple(cmod.Cfg, K=1):\n    pass\n", INIT),
    "rpmk": ("import cmod\nfrom unittest import mock\nkw = {}\nwith mock.patch.multiple(cmod.Cfg, **kw):\n    pass\n", INIT),
    # Pv: rpv reads the mangled name from outside, rpg runs the method that reads self.__P, rpo runs the method that does not
    "rpv": ("import cmod\nprint(cmod.Pv._Pv__P)\n", [""]),
    "rpg": ("import cmod\n", ["", "Pv.get"]),
    "rpo": ("import cmod\n", ["", "Pv.other"]),
}
# the classes whose literal edit stays whole-class: class -> (the line, its edit, the method a suite ran, why it is not narrowed)
def bump(l): return l.replace("1", "2").replace('"ab"', '"abc"')
WHOLE = {cls_: (line_, bump(line_), "other", why_) for cls_, line_, why_ in [
    ("Dec", "DK = 1", "decorated"), ("Bas", "BK = 1", "based"), ("Slt", "SK = 1", "defined with __slots__"), ("Gat", "GK = 1", "defined with __getattr__"),
    ("Der", "A = 1", "read bare in its own body (B = A + 1)"), ("Dfl", "DF = 1", "read bare in a method's default (def other(self, x=DF))"),
    ("Nlt", 'NK = len("ab")', "given a value that is not a literal (len('ab'))"), ("Ann", "AK: int = 1", "an annotated assignment (AK: int = 1)"),
    ("Loc", "LK = 1", "reading its own namespace in the body (vars(): a call that is no pure one, so the class is an effect and the file goes whole)"),
    ("Kw", "KK = 1", "given a keyword (class Kw(metaclass=Meta): the metaclass may read the attributes of the class)"),
    ("Eff", "EK = 1", "running a call in its body (open(__file__): the class statement is an effect, whatever its literal lines hold, so the file goes whole)"),
    ("Sl", 'SL = 1; SQ = len("ab")', "holding a literal and a call on one line (SL = 1; SQ = len('ab'): the line edit may be the call's)"),
    ("Hdr", "HK = 1", "reading its namespace in a method's default (def other(self, ns=vars()): the default runs in the class body)"),
    ("HdrL", "X_HL = 1", "reading its namespace in a method's default (ns=locals())"), ("HdrD", "X_HD = 1", "reading its namespace in a method's default (ns=dir())"),
    ("HdrE", "X_HE = 1", "evaluating code in a method's default (ns=eval('1'))"),
    ("HdrX", "X_HX = 1", "executing code in a method's default (ns=exec(''))"),
    ("Gta", "X_GA = 1", "defined with __getattribute__"), ("Isc", "X_IS = 1", "defined with __init_subclass__"),
    ("Snm", "X_SN = 1", "defined with __set_name__"), ("Cgi", "X_CG = 1", "defined with __class_getitem__"),
    ("HdrA", "X_HA = 1", "reading its namespace through an import alias in a method's default (from builtins import vars as bvars; ns=bvars())"),
    ("HdrB", "X_HB = 1", "reading its namespace through the builtins module in a method's default (ns=builtins.vars())")]}
WHOLE["Lc"] = ("LK = 2", "LK = 3", "other", "read bare by a method's decorator (@functools.lru_cache(maxsize=LK): the decorator runs in the class body)")
WHOLE["Mt"] = ('__match_args__ = ("x", "y")', '__match_args__ = ("y", "x")', "swap",
               "naming its positional pattern attributes in __match_args__ (a dunder: case Mt(p, q) reads x and y without naming them)")
# each builtin of the handed-over list, as a value: map(setattr, ...), map(hasattr, ...), map(delattr, ...), map(vars, ...), map(dir, ...)
# OneL is a class on one line (class OneL: K1 = 1): the line is the class's own, so it is never the attribute's; wonel reads the class by its name
WHOLE["OneL"] = ("class OneL: K1 = 1", "class OneL2: K1 = 1", None, "written on one line with its only attribute (class OneL: K1 = 1: the edit is the class line's own)")
for nm_ in ("setattr", "hasattr", "delattr", "vars", "dir"):
    CSUITES[f"rh{nm_}"] = (f"import cmod\nlist(map({nm_}, [cmod.Cfg()]))\n", INIT)
for cls_, (_l, _n, meth_, _w) in WHOLE.items():
    CSUITES[f"w{cls_.lower()}"] = ("import cmod\n", ["", f"{cls_}.{meth_}"]) if meth_ else (f"import cmod\ncmod.{cls_}()\n", [""])
for s, (body, _ran) in CSUITES.items(): write(f"tests/{s}_scenario.py", body)
harness_stub(R)
base5 = commit("base of the class cases")
CM = T / "map5.json"
CM.write_text(json.dumps({"format": 1, "commit": base5, "strace": True, "suites": {
    s: {"ok": True, "failed": False, "files": [], "dirs": ["", "tests"], "whole": [], "py": {"cmod.py": ran}, "seconds": 1} for s, (_b, ran) in CSUITES.items()}}))
def class_sel(edit, msg, env=None):
    git("checkout", "-q", "-B", f"k{len(ran)}", base5)
    edit()
    head = commit(msg)
    r = tool("select", "--map", str(CM), "--to", head, env={"SUITEMAP_ROOT": str(R), **(env or {})})
    return sorted(r.stdout.split()), r.stderr
OLD_C = {"SUITEMAP_CLASS_RULE": "C1"}
# the suites that read an attribute by a name they compute: every attribute edit of the module reaches them
DYN = {"rd", "rv", "ri", "rj", "rdump", "rmx", "rrb", "rsa", "rha", "rda", "rgs", "rgm", "rag", "rmcl", "rga", "rsd", "rev", "rgv", "rpmk", "rgms", "rhsetattr", "rhhasattr", "rhdelattr", "rhvars", "rhdir",
       "rali_ga", "rali_ag", "rali_gm", "rali_ev", "rali_gv", "rali_pm", "rali_ch", "rshd"}
XDYN = {"rcm", "rsm", "rfs", "rshc"}   # methods of other classes that read self.__dict__ where self may be a class: they read any attribute, so any attribute edit of the module reaches them (C1 does not: they ran no scope of the edited class)
MODS = {"rmj", "rmi", "rmn", "rms", "rmp"}   # suites that vars() / getattr() a module object
CFG_ALL = {"ra", "rst", "rs", "rf", "rm", "ro", "rsnap", "rn", "rmc", "rml", "rdf", "rlong", "rlongn", "rpm", "rshn"} | DYN | MODS
K_READERS = {"ra", "rst", "rs", "rf", "rm", "rlong", "rpm"} | DYN
k_edit = lambda: sub("cmod.py", 'K = {"a": 1}', 'K = {"a": 2}')
out, err = class_sel(k_edit, "Cfg.K")
check("CLASS 1 an edit of a literal class attribute selects the suites that read it: by attribute (ra, rst: a load and a store; rm: a method that reads self.K), by a string (rs), "
      "by a format token (rf), by a token in a script string that is longer than 160 characters (rlong) and by every dynamic access (rd getattr with a variable, rv vars, ri dir, rj .__dict__, "
      "rdump other.__dict__ in a method, rmx vars() of a name that is no module, rsa setattr, rha hasattr, rda delattr, rgs inspect.getattr_static, rgm inspect.getmembers, rag operator.attrgetter, "
      "rpm mock.patch.multiple(Cfg, K=1), rpmk patch.multiple(Cfg, **kw), rmcl operator.methodcaller, rga .__getattribute__(name), rsd getattr(obj, '__dict__'), rev eval(name), rgv getattr handed over as a value, rrb vars(self) / self.__dict__ in a method that rebinds self), "
      "and the same readers under another name: rali_ga (from builtins import getattr as ga), rali_ag (operator.attrgetter as ag), rali_gm (inspect.getmembers as gm), rali_ev (eval as ev), "
      "rali_gv (the aliased getattr handed over as a value), rali_pm (pm = mock.patch.multiple), rali_ch (h = g, g = ag, ag = attrgetter, met deepest-last: the alias closure takes more than one pass), rshd (list(map(vars, objs)) in a function that binds no vars, next to another that has a parameter vars), rshc (the same in a method of a class that binds vars in its body: the class scope is not the method's)",
      set(out) == K_READERS | XDYN, (out, err))
check("CLASS 2 ... and not the suites that ran another method of the class (ro, rsnap: self.__dict__ is an instance's), nor one that reads only another attribute (rn: .LIMIT), "
      "nor one that vars() / getattr()s a module (rmj: an import, rmi: importlib.import_module, rmn: __import__, rms: sys.modules[...], rmp: either written in place), "
      "nor a long script that reads another attribute (rlongn), nor a function that is handed its own vars (rshn: a parameter, no builtin), nor a suite of another class",
      not (set(out) & ({"ro", "rsnap", "rn", "rlongn", "rshn"} | MODS)) and not any(s.startswith("w") for s in out), (out, err))
out_old, err_old = class_sel(k_edit, "Cfg.K, old rule", OLD_C)
check("CLASS 3 under SUITEMAP_CLASS_RULE=C1 the same edit binds the class: every suite that ran any scope of it (and the readers of the class), the old answer, a superset of the new one",
      set(out_old) == CFG_ALL and set(out) - XDYN <= set(out_old), (out_old, err_old))
out, err = class_sel(lambda: sub("cmod.py", "LIMIT = 5", "LIMIT = 6"), "Cfg.LIMIT")
check("CLASS 4 another attribute of the class selects its own readers: rn (.LIMIT), rmc (case Cfg(LIMIT=5): a keyword of a class pattern reads the attribute), rml (a function that reads a "
      "module-level LIM2 = Cfg.LIMIT * 2), rdf (a function whose default is Cfg.LIMIT) and the dynamic readers, not the readers of K (ra, rs, rf, rm, rlong)",
      set(out) == {"rn", "rmc", "rml", "rdf"} | DYN | XDYN, (out, err))
out, err = class_sel(lambda: sub("cmod.py", "    LIMIT = 5\n", ""), "Cfg.LIMIT removed")
check("CLASS 5 a removed attribute binds its old name too (the old tree is read): rn is selected", "rn" in out and not (set(out) & {"ro", "rsnap", "ra", "rs"}), (out, err))
out, err = class_sel(lambda: sub("cmod.py", "__P = 1", "__P = 2"), "Pv.__P")
check("CLASS 6 a private attribute (__P) is read inside the class as __P and outside as _Pv__P: the suite that reads the mangled name (rpv) and the one that runs the reader (rpg) are selected, "
      "the one that ran another method (rpo) is not", set(out) == {"rpv", "rpg"} | DYN | XDYN and "rpo" not in out, (out, err))
for cls_, (line_, new_, meth_, why_) in WHOLE.items():
    ed = lambda l=line_, n=new_: sub("cmod.py", l, n)
    out, err = class_sel(ed, f"{cls_}")
    out_old, err_old = class_sel(ed, f"{cls_}, old rule", OLD_C)
    check(f"CLASS 7 {cls_}: an edit of a literal in a class that is {why_} stays whole-class: the suite that ran another method of the class is selected "
          "(Loc, Eff: every suite, the file is whole), the same answer as C1",
          (f"w{cls_.lower()}" in out or (cls_ in ("Loc", "Eff") and out == ["all"])) and out == out_old, (out, out_old, err))
out, err = class_sel(lambda: sub("cmod.py", "CK = 1", "CK = 2"), "Cm.CK")
check("CLASS 9 a classmethod's first parameter is the class, whatever it is called, and a staticmethod's is whatever the caller passes: self.__dict__ in either reads a class's attributes, so the suites that ran them (rcm, rsm) are selected "
      "and the one that ran another method (rco) is not", {"rcm", "rsm"} <= set(out) and "rco" not in out, (out, err))
out, err = class_sel(lambda: sub("cmod.py", "FK = 1", "FK = 2"), "Fs.FK")
check("CLASS 10 a method whose first parameter is not self reads a free name self, which may be the class: self.__dict__ in it is no instance's namespace, so the suite that ran it (rfs) is selected "
      "and the one that ran another method (rfo) is not", "rfs" in out and "rfo" not in out, (out, err))
out, err = class_sel(lambda: sub("cmod.py", "\u00f1ame = 1", "\u00f1ame = 2"), "Uni.name")
check("CLASS 11 an attribute whose name has a letter outside ASCII is read by a format token ({c.\\u00f1ame}): the suite that reads it (ruf) is selected, the one that ran the same method and does not (ruo) is not",
      "ruf" in out and "ruo" not in out, (out, err))
bad = tool("list", env={"SUITEMAP_ROOT": str(R), "SUITEMAP_CLASS_RULE": "c3"})
check("CLASS 8 a class rule that is not C1 or C2 is an error", bad.returncode != 0 and "SUITEMAP_CLASS_RULE" in bad.stderr, (bad.returncode, bad.stderr[-300:]))
okc = tool("list", env={"SUITEMAP_ROOT": str(R), "SUITEMAP_CLASS_RULE": " c1 "})
check("CLASS 8b ... and c1 in lower case with spaces is C1", okc.returncode == 0, (okc.returncode, okc.stderr[-300:]))

# [ahead rmimp c]
# ---- a removed import of one of ours (Tue Nov 17th 2026): a synthetic map, nothing measured. The map of a commit is measured WITH its imports, so for a line on the old side of a
# diff "every suite that ran the importer ran the imported module" is true of any module, whatever it does at import (the module was run through that very import). A removed
# import (the file no longer imports the module at module level: a line rewritten that still does, a name added, parenthesised, split, reordered, is no removal) is quiet only for a module that only binds names. eff.py has an effect at import (a call), bindm.py only binds a name. imp.py imports both and is run by s1 and s2, which
# ran eff.py through it; imp2.py imports bindm.py only (s1, s2 ran it), imp3.py too (s3 ran it, and no suite ran eff.py but s1 and s2).
R = T / "repoimp"; R.mkdir()
git("init", "-q", "-b", "main")
write("eff.py", "REG = []\nREG.append(1)\nA = 1\nB = 2\n")
write("bindm.py", "X = 1\n")
write("imp.py", "import eff\nimport bindm\n\n\ndef use():\n    return 1\n")
write("imp2.py", "import bindm\n\n\ndef use2():\n    return 2\n")
write("imp3.py", "import bindm\n\n\ndef use3():\n    return 3\n")
write("imp4.py", "from eff import A, B\nimport bindm\n\n\ndef use4():\n    return 4\n")
write("imp5.py", "import eff\nimport bindm\n\n\ndef use5():\n    return 5\n")
write("imp6.py", "from eff import A\n\n\ndef use6():\n    return A\n")
for s_ in ("s1", "s2", "s3"): write(f"tests/{s_}_scenario.py", "print('x')\n")
harness_stub(R)
baseimp = commit("base of the removed import cases")
IM = T / "mapimp.json"
_ent = lambda py: {"ok": True, "failed": False, "files": [], "dirs": ["", "tests"], "whole": [], "py": py, "seconds": 1}
_both = {"imp.py": ["", "use"], "imp2.py": ["", "use2"], "imp4.py": ["", "use4"], "imp5.py": ["", "use5"], "imp6.py": ["", "use6"], "eff.py": [""], "bindm.py": [""]}
IM.write_text(json.dumps({"format": 1, "commit": baseimp, "strace": True, "suites": {"s1": _ent(_both), "s2": _ent(_both), "s3": _ent({"imp3.py": ["", "use3"], "bindm.py": [""]})}}))
def imp_sel(edit, msg):
    git("checkout", "-q", "-B", f"i{len(ran)}", baseimp)
    edit()
    head = commit(msg)
    r = tool("select", "--map", str(IM), "--to", head, env={"SUITEMAP_ROOT": str(R)})
    return r.stdout.split(), r.stderr
out, err = imp_sel(lambda: sub("imp.py", "import eff\n", ""), "remove effectful import")
check("IMPORT-OUT 1 a removed import of a module with effects at import selects the importer's suites (s1, s2): the map was measured with the import, so \"every suite that ran "
      "imp.py ran eff.py\" is true of any module and says nothing", out == ["s1", "s2"], (out, err))
out, err = imp_sel(lambda: sub("imp.py", "import bindm\n", ""), "remove binding import")
check("IMPORT-OUT 2 a removed import of a module that only binds names stays quiet: no suite", out == [], (out, err))
out, err = imp_sel(lambda: sub("imp3.py", "import bindm\n", "import bindm\nimport eff\n"), "add effectful import, not run by s3")
check("IMPORT-OUT 3 an added import of a module with effects that a suite running the importer did not run (s3 ran imp3.py, not eff.py) selects that suite", out == ["s3"], (out, err))
out, err = imp_sel(lambda: sub("imp2.py", "import bindm\n", "import bindm\nimport eff\n"), "add effectful import, run by all")
check("IMPORT-OUT 4 an added import of a module with effects that every suite running the importer ran already is quiet as before: no suite", out == [], (out, err))
out, err = imp_sel(lambda: sub("imp2.py", "import bindm\n", "import bindm\nimport bindm as _b\n"), "add binding import")
check("IMPORT-OUT 5 an added import of a module that only binds names, run by a suite, is quiet as before: no suite", out == [], (out, err))
out, err = imp_sel(lambda: sub("imp.py", "import eff\n", "import eff as _e\n"), "alias effectful import")
check("IMPORT-OUT 6 an import of a module with effects rewritten with an alias (the module is still imported, nothing is taken out) is quiet as before: no suite", out == [], (out, err))
out, err = imp_sel(lambda: sub("imp6.py", "from eff import A\n", "from eff import A, B\n"), "add a name to an effectful import")
check("IMPORT-OUT 7 a name added to an import from a module with effects (I2: a pure add) is quiet as before: no suite", out == [], (out, err))
out, err = imp_sel(lambda: sub("imp6.py", "from eff import A\n", "from eff import (\n    A,\n)\n"), "parenthesise an effectful import")
check("IMPORT-OUT 8 an import from a module with effects parenthesised (the same names) is quiet as before: no suite", out == [], (out, err))
out, err = imp_sel(lambda: sub("imp5.py", "import eff\nimport bindm\n", "import bindm\nimport eff\n"), "reorder imports")
check("IMPORT-OUT 9 imports reordered, one of them from a module with effects, are quiet as before: no suite", out == [], (out, err))
out, err = imp_sel(lambda: sub("imp4.py", "from eff import A, B\n", "from eff import A\n"), "drop a name of an effectful import")
check("IMPORT-OUT 10 a name taken out of an import from a module with effects that is still imported is no removal of the import: quiet as before, no suite", out == [], (out, err))
out, err = imp_sel(lambda: sub("imp6.py", "from eff import A\n", "A = 1\n"), "remove the only import of an effectful module")
check("IMPORT-OUT 11 the only import of a module with effects replaced by a plain binding is a removal: the importer's suites (s1, s2)", out == ["s1", "s2"], (out, err))

# [ahead base c]
# ---- a pick counts what the change itself changes (Sat Nov 28th 2026): a synthetic map of commit A, nothing measured. Main then goes on to M (edits of its own, a file it adds, one it renames, a harness file, a new suite,
# which has no measurement and so always runs), and each change branches from M. Counted from the map's commit alone, every one of them would carry all of that.
R = T / "repobase"; R.mkdir()
git("init", "-q", "-b", "main")
write("pkg/lib.py", "def fa():\n    return 1\n\n\ndef fb():\n    return 2\n")
write("pkg/other.py", "def o():\n    return 3\n")
write("pkg/ren.py", "def rx():\n    return 4\n\n\ndef ry():\n    return 5\n\n\ndef rz():\n    return 6\n")
write("data.txt", "d\n"); write("d*.txt", "a name git would read as a pattern\n")
write(".github/workflows/ci.yml", "on: push\n")
for s_ in ("s1", "s2", "s3", "s4", "s5", "s6"): write(f"tests/{s_}_scenario.py", "print('x')\n")
write("pkg/kmod.py", "LIMIT = 2\n\n\ndef fk():\n    return LIMIT\n\n\ndef fm():\n    return 1\n")
harness_stub(R)
at_map = commit("the commit the map is of")
BM = T / "mapbase.json"
def bent(py=None, files=(), dirs=("tests",)): return {"ok": True, "failed": False, "files": list(files), "dirs": list(dirs), "whole": [], "py": py or {}, "seconds": 1}
BM.write_text(json.dumps({"format": 1, "commit": at_map, "strace": True, "suites": {
    "s1": bent({"pkg/lib.py": ["", "fa"]}), "s2": bent({"pkg/lib.py": ["", "fb"]}), "s3": bent({"pkg/other.py": ["", "o"]}, files=["data.txt"]),
    "s4": bent({"pkg/ren.py": ["", "rx"]}), "s5": bent(files=["d*.txt"], dirs=["tests", "pkg"]), "s6": bent({"pkg/kmod.py": ["", "fk"]})}}))
sub("pkg/other.py", "return 3", "return 30"); sub("pkg/lib.py", "return 2", "return 20"); sub("data.txt", "d\n", "d2\n"); sub(".github/workflows/ci.yml", "push", "pull_request")
write("pkg/added.txt", "main added this\n"); write("tests/new_scenario.py", "print('x')\n"); git("mv", "pkg/ren.py", "pkg/moved.py")
main_now = commit("main since the map")
M12 = main_now[:12]
def brun(*a, root=None, **env):
    return subprocess.run([sys.executable, os.path.join(SCR, "suitemap.py"), *a], capture_output=True, text=True, env={**ENV, "SUITEMAP_ROOT": str(root or R), **env}, cwd=str(root or R), timeout=120)
def change(*edits):
    git("checkout", "-q", "-B", f"b{len(ran)}", main_now)
    for e in edits: e()
    git("add", "-A"); git("commit", "-q", "--allow-empty", "-m", "a change"); return git("rev-parse", "HEAD").strip()
def bsel(head, base=main_now, root=None, **env):
    r = brun("select", "--map", str(BM), "--to", head, *([] if base is None else ["--base", base]), root=root, **env)
    return r.returncode, r.stdout.split(), r.stderr
fa = lambda: sub("pkg/lib.py", "return 1", "return 10")
undo_o = lambda: sub("pkg/other.py", "return 30", "return 3")
summ = T / "basesummary.md"
fa_head = change(fa)
rc, out, err = bsel(fa_head, GITHUB_STEP_SUMMARY=str(summ))
check("BASE 1 what main changed since the map and the change did not (another module, a data file, a rename, a harness file) is not picked, and a harness file changed on main alone does not make it `all`",
      rc == 0 and out != ["all"] and "s1" in out and not {"s3", "s4", "s5"} & set(out), (rc, out, err))
check("BASE 2 a file of the change that main also changed since the map is counted from the map's commit: the suite that ran the function MAIN edited in it is picked with the one that ran the change's own, and the suite the map lacks always runs",
      out == ["new", "s1", "s2"], (rc, out, err))
check("BASE 3 stderr and the job summary say how many files changed since the base",
      f"1 file(s) changed since {M12}" in err and "everything since the map" not in err and f"1 file(s) changed since {M12}" in (summ.read_text() if summ.exists() else "")
      and "**Suites: 3 of 7**" in summ.read_text(),(err, summ.read_text() if summ.exists() else None))
rc, out, err = bsel(change(lambda: sub("d*.txt", "pattern", "glob")))
check("BASE 4 a path is taken as it is spelled, never as a pattern: a change to `d*.txt` does not count main's change to data.txt", rc == 0 and out == ["new", "s5"], (rc, out, err))
rc, out, err = bsel(change(undo_o))
check("BASE 5 a change that puts back what main did since the map, in a file the change does not otherwise touch (the file differs from the map only by main's edit), is counted from the base: the suite that ran it is picked",rc == 0 and out == ["new", "s3"], (rc, out, err))
rc, out, err = bsel(change(undo_o, fa))
check("BASE 6 ... and with another file besides, the pick is the union of the two", rc == 0 and out == ["new", "s1", "s2", "s3"], (rc, out, err))
def on(base, *edits, name):
    git("checkout", "-q", "-B", name, base)
    for e in edits: e()
    git("add", "-A"); git("commit", "-q", "--allow-empty", "-m", name); return git("rev-parse", "HEAD").strip()
mb_fa = on(main_now, fa, name="partial_main_fa")
hd_fb = on(mb_fa, lambda: sub("pkg/lib.py", "return 20", "return 2"), name="partial_revert_fb")
rc, out, err = bsel(hd_fb, base=mb_fa)
check("BASE 16 a change that puts back one function main edited (fb, to the map's content) in a file that still differs from the map (main edited fa) is counted from the base: the suite that ran fb is picked with the one that ran fa",
      rc == 0 and out == ["new", "s1", "s2"], (rc, out, err))
mb_k = on(main_now, lambda: sub("pkg/kmod.py", "LIMIT = 2", "LIMIT = 20"), lambda: sub("pkg/kmod.py", "return 1", "return 5"), name="partial_main_limit")
hd_k = on(mb_k, lambda: sub("pkg/kmod.py", "LIMIT = 20", "LIMIT = 2"), name="partial_revert_limit")
rc, out, err = bsel(hd_k, base=mb_k)
check("BASE 17 ... and a module constant main edited (LIMIT, read by fk) put back to the map's value, in a file that still differs from the map (main edited fm): the suite that ran fk is picked",
      rc == 0 and out == ["new", "s6"], (rc, out, err))
rc, out, err = bsel(change(lambda: sub("pkg/added.txt", "this", "that")))
check("BASE 7 a file main added after the map and the change edits is counted from the map's commit, as a new file: the suite that lists its folder is picked", rc == 0 and out == ["new", "s5"], (rc, out, err))
rc, out, err = bsel(change(lambda: (R / "pkg/added.txt").unlink()))
check("BASE 8 a file main added after the map and the change deletes (absent at both ends of the diff from the map) is counted from the base", rc == 0 and out == ["new", "s5"], (rc, out, err))
rc, out, err = bsel(change(lambda: (R / "data.txt").unlink()))
check("BASE 9 a file the change deletes picks the suite that read it", rc == 0 and out == ["new", "s3"], (rc, out, err))
rc, out, err = bsel(change(lambda: git("mv", "pkg/lib.py", "pkg/lib2.py")))
check("BASE 10 a rename by the change counts both names: the suites that ran the old one are picked, and nothing of main's", rc == 0 and {"s1", "s2"} <= set(out) and not {"s3", "s4"} & set(out) and out != ["all"], (rc, out, err))
rc, out, err = bsel(change(lambda: sub("pkg/moved.py", "return 4", "return 40")))
check("BASE 11 a module main renamed after the map and the change edits is diffed with its old name too: the suite that ran the function under the old name is picked", rc == 0 and "s4" in out and "s3" not in out and out != ["all"], (rc, out, err))
rc, out, err = bsel(change(lambda: (R / "pkg/moved.py").unlink()))
check("BASE 12 ... and when the change deletes it", rc == 0 and "s4" in out and "s3" not in out and out != ["all"], (rc, out, err))
rc, out, err = bsel(change(lambda: sub(".github/workflows/ci.yml", "pull_request", "merge_group")))
check("BASE 13 a harness file the change itself changes is still every suite", rc == 0 and out == ["all"] and ".github/workflows/ci.yml: the harness" in err, (rc, out, err))
rc, out, err = bsel(change(lambda: sub(".github/workflows/ci.yml", "pull_request", "push")))
check("BASE 14 ... also when it puts the harness file back as the map's commit had it", rc == 0 and out == ["all"] and ".github/workflows/ci.yml: the harness" in err, (rc, out, err))
rc, out, err = bsel(change())
check("BASE 15 a change with no file picks only the suites that always run (an empty list of pathspecs is not everything)", rc == 0 and out == ["new"] and f"0 file(s) changed since {M12}" in err, (rc, out, err))
fa_head = change(fa)
git("checkout", "-q", "main"); sub("pkg/other.py", "return 30", "return 31"); later = commit("main goes on after the change branched")
git("update-ref", "refs/remotes/origin/main", later)
rc, out, err = bsel(fa_head, base=None)
check("BASE 16 with no --base the change starts at the merge base of origin/main and --to", rc == 0 and out == ["new", "s1", "s2"] and f"1 file(s) changed since {M12}" in err, (rc, out, err))
rc, out, err = bsel(main_now, base=None)
check("BASE 17 a --to that is the merge base itself (a commit of main) takes no base: everything since the map counts, as before, and the line says so and names --base",
      rc == 0 and out == ["all"] and "counts everything since the map" in err and "`--base <sha>` narrows it" in err and "changed since" not in err, (rc, out, err))
git("update-ref", "-d", "refs/remotes/origin/main")
rc, out, err = bsel(fa_head, base=None)
check("BASE 18 with no origin/main and no --base the pick is the old one (main's harness change since the map makes it `all`), and the line says so and names --base",
      rc == 0 and out == ["all"] and ".github/workflows/ci.yml: the harness" in err and "counts everything since the map" in err and "`--base <sha>` narrows it" in err, (rc, out, err))
rc, out, err = bsel(fa_head, base="0" * 40)
check("BASE 19 a --base that is no commit here and cannot be fetched is said, and the pick is the old one", rc == 0 and out == ["all"] and "is no commit of this checkout" in err and "counts everything since the map" in err, (rc, out, err))
# a merge-queue entry's pick: `select --slice DAY` adds the day's rolling slice to what the diff reaches; `all` stays `all`
def ssel(head, day, base=main_now):
    r = brun("select", "--map", str(BM), "--to", head, "--base", base, "--slice", str(day))
    return r.returncode, r.stdout.split(), r.stderr
UNIVERSE = ["new", "s1", "s2", "s3", "s4", "s5", "s6"]
fa_head = change(fa)
picked = ["new", "s1", "s2"]
per_day = {d: ssel(fa_head, d) for d in range(8)}
check("SLICE 1 select --slice: the day's output is the picked suites plus the day's slice of the rest (never fewer than picked, each suite once, sorted), and says how many it added",
      all(rc == 0 and out == sorted(set(picked) | set(smod.slice_names(UNIVERSE, d))) and set(picked) <= set(out) and f"slice of day {d}:" in err for d, (rc, out, err) in per_day.items()), per_day)
check("SLICE 2 select --slice: over four consecutive days every suite of the map is run at least once though the change reaches three of them (a suite no diff reaches still runs), and the slice alone leaves some suite out on a day (it is a slice)",
      all(set().union(*(set(per_day[d + i][1]) for i in range(4))) == set(UNIVERSE) for d in range(4)) and any(set(per_day[d][1]) != set(UNIVERSE) for d in range(8)), {d: per_day[d][1] for d in range(4)})
rc, out, err = bsel(fa_head)
check("SLICE 3 select without --slice is what it was (the pull request's pick): the picked suites alone", rc == 0 and out == picked, (rc, out, err))
harness_head = change(lambda: sub(".github/workflows/ci.yml", "pull_request", "merge_group"))
hs = [ssel(harness_head, d) for d in range(4)]
check("SLICE 4 a harness file in the diff is every suite whatever the day (`all`, not a list), as without --slice", all(rc == 0 and out == ["all"] for rc, out, _ in hs), hs)
rc, out, err = ssel(change(), 0)
check("SLICE 5 a diff that reaches nothing but the suite that always runs still gets the day's slice", rc == 0 and out == sorted({"new"} | set(smod.slice_names(UNIVERSE, 0))), (rc, out, err))
# a pull request's run on CI: HEAD is the merge of the change into the base tip, the checkout is two commits deep, and the map's commit is fetched
git("checkout", "-q", "-B", "prmerge", main_now); git("merge", "-q", "--no-ff", "-m", "refs/pull/1/merge", fa_head)
for depth, base_arg, how in ((2, "HEAD^1", "two commits deep, --base HEAD^1"), (1, main_now, "one commit deep, a --base it lacks is fetched like the map's commit")):
    ci = T / f"ci{depth}"
    subprocess.run(["git", "clone", "-q", f"--depth={depth}", "--branch", "prmerge", f"file://{R}", str(ci)], check=True, capture_output=True)
    rc, out, err = bsel("HEAD", base=base_arg, root=ci)
    check(f"BASE 20.{depth} a shallow checkout of a pull request's merge ref ({how}) picks by the change alone", rc == 0 and out == ["new", "s1", "s2"] and f"1 file(s) changed since {M12}" in err, (rc, out, err))

# the workflow: both selections of a pull request pass --base HEAD^1 from a checkout two commits deep; a queue branch's passes none. The steps' own scripts are run, with a `uv` that only notes its words
import yaml
wf = yaml.safe_load(open(os.path.join(SCR, "..", ".github", "workflows", "tests.yml"), encoding="utf-8"))
for job in ("shards", "suites"):
    co = [st for st in wf["jobs"][job]["steps"] if str(st.get("uses", "")).startswith("actions/checkout@")]
    check(f"tests.yml: the {job} job checks out two commits deep, so that HEAD^1 is there", len(co) == 1 and co[0].get("with", {}).get("fetch-depth") == 2, co)
ub = T / "uvbin"; ub.mkdir(); (ub / "uv").write_text('#!/bin/sh\necho "$*" >> "$UV_LOG"\n'); (ub / "uv").chmod(0o755)
def step_selects(job, pick, **env):
    script = next(st for st in wf["jobs"][job]["steps"] if pick(st))["run"]
    log = T / "uv.log"; log.unlink(missing_ok=True)
    r = subprocess.run(["bash", "-e", "-c", script], capture_output=True, text=True, cwd=str(T), timeout=60, env={**ENV, "PATH": f"{ub}:{os.environ['PATH']}", "UV_LOG": str(log), "GITHUB_OUTPUT": str(T / "uv.out"), "SUITE_T": "900", **env})
    return r.returncode, [l.split("tests/suitemap.py ", 1)[1] for l in (log.read_text().splitlines() if log.exists() else []) if "suitemap.py select" in l], r.stderr
SEL = "select --map .suitemap/map.json --to HEAD"
got = step_selects("shards", lambda st: st.get("id") == "select")
check("tests.yml: the shards job's selection of a pull request is `select ... --to HEAD --base HEAD^1`", got[:2] == (0, [SEL + " --base HEAD^1"]), got)
small = lambda st: st.get("name") == "run the suites the change reaches"
got = step_selects("suites", small, EVENT="pull_request", PLAN="failure", HANDED="")
check("tests.yml: the suites job's own selection of a pull request (the plan job failed) passes --base HEAD^1 too", got[:2] == (0, [SEL + " --base HEAD^1"]), got)
got = step_selects("suites", small, EVENT="push", PLAN="skipped", HANDED="")
check("tests.yml: a push to a queue branch selects with no --base, as before", got[:2] == (0, [SEL]), got)

# the machine that sends its runs away: a `select` with no map in the tree fetches it before the launcher is started (a fake gh and a fake launcher: no network)
git("remote", "add", "origin", "git@github.com:owner/name.git")   # never fetched: the ssh command below is false
lb = T / "lbin"; lb.mkdir()
(lb / "gh").write_text("""#!/bin/sh
echo "$*" >> "$FAKE_GH_LOG"
case "$FAKE_GH_MODE" in
    denied) printf 'HTTP 401: Bad credentials\\nsecond line\\n' >&2; exit 1 ;;
    odd) echo '[]'; exit 0 ;;
esac
if [ "$1" = api ]; then cat "$FAKE_GH_RUNS"; exit 0; fi
while [ "$1" != -D ]; do shift; done
cp "$FAKE_GH_MAP" "$2/map.json"
""")
(lb / "far").write_text('#!/bin/sh\nif [ -f "$FAR_MAP" ]; then echo map; else echo none; fi >> "$FAR_LOG"\necho far\n')
for f_ in ("gh", "far"): (lb / f_).chmod(0o755)
runs_file = T / "runs.json"; runs_file.write_text(json.dumps({"workflow_runs": [{"id": 7, "head_sha": at_map, "path": ".github/workflows/suitemap-refresh.yml", "created_at": "2026-11-28T00:00:00Z"}]}))
fetched = R / ".suitemap-ci" / "map.json"; ghlog, farlog = T / "gh.log", T / "far.log"
def lrun(*a, **env):
    ghlog.unlink(missing_ok=True); farlog.unlink(missing_ok=True)
    r = brun(*a, **{"PATH": f"{lb}:{os.environ['PATH']}", "STACKSHOT_TEST_LAUNCHER": str(lb / "far"), "STACKSHOT_TEST_LAUNCHED": "", "STACKSHOT_TEST_LAUNCHER_QUIET": "", "GIT_SSH_COMMAND": "false", "GIT_TERMINAL_PROMPT": "0",
                    "FAKE_GH_LOG": str(ghlog), "FAKE_GH_RUNS": str(runs_file), "FAKE_GH_MAP": str(BM), "FAKE_GH_MODE": "", "FAR_MAP": str(fetched), "FAR_LOG": str(farlog), **env})
    read = lambda p: p.read_text().splitlines() if p.exists() else []
    return r.returncode, r.stdout, r.stderr, read(ghlog), read(farlog)
rc, out, err, gh, far = lrun("select")
check("LAUNCH 1 a select with no map, where a launcher is configured, fetches the map before the launcher starts; the fetch says nothing on stdout",
      rc == 0 and out == "far\n" and far == ["map"] and fetched.exists() and fetched.read_bytes() == BM.read_bytes() and "fetched the CI map" in err and len(gh) == 2, (rc, out, err, gh, far))
rc, out, err, gh, far = lrun("select")
check("LAUNCH 2 a map that is there already is not fetched again", rc == 0 and out == "far\n" and far == ["map"] and gh == [], (rc, out, err, gh, far))
shutil.rmtree(R / ".suitemap-ci", ignore_errors=True)
rc, out, err, gh, far = lrun("select", "--map", str(BM))
check("LAUNCH 3 a select given --map fetches nothing", rc == 0 and out == "far\n" and gh == [] and not fetched.exists(), (rc, out, err, gh, far))
for mode, word in (("denied", "401"), ("odd", "AttributeError")):
    rc, out, err, gh, far = lrun("select", FAKE_GH_MODE=mode)
    said = [l for l in err.splitlines() if "running through the test launcher" not in l]
    check(f"LAUNCH 4 ({mode}) a fetch that fails is one line on stderr, and the run goes on to the launcher",
          rc == 0 and out == "far\n" and far == ["none"] and len(gh) == 1 and len(said) == 1 and "no CI map fetched" in said[0] and word in said[0] and not fetched.exists(), (rc, out, err, gh, far))
rc, out, err, gh, far = lrun("select", STACKSHOT_TEST_LAUNCHED="1")
check("LAUNCH 5 a run the launcher started fetches nothing (the far side has no token to need)", rc == 0 and out == "all\n" and gh == [] and far == [], (rc, out, err, gh, far))
rc, out, err, gh, far = lrun("select", STACKSHOT_TEST_LAUNCHER="")
check("LAUNCH 6 with no launcher configured nothing is fetched", rc == 0 and out == "all\n" and gh == [] and far == [], (rc, out, err, gh, far))
rc, out, err, gh, far = lrun("list")
check("LAUNCH 7 no other subcommand fetches", rc == 0 and out == "far\n" and gh == [], (rc, out, err, gh, far))

# ---- the ceiling lock (`lock`): a file's fan-out, by the map alone, against the number in tests/suitemap_ceilings.json
LK = T / "lockroot"; (LK / "pkg").mkdir(parents=True)
for rel in ("pkg/hot.py", "pkg/cold.py", "ex.toml", "base.toml"): (LK / rel).write_text("x = 1\n", encoding="utf-8")
def lk_entry(py=None, files=(), whole=()): return {"ok": True, "seconds": 1.0, "py": py or {}, "files": list(files), "whole": list(whole), "dirs": [], "globs": [], "unmeasured": 0, "traced": "x"}
LKMAP = T / "lockmap.json"
LKMAP.write_text(json.dumps({"format": 1, "commit": "a" * 40, "strace": True, "measured": "x", "suites": {
    "s1": lk_entry({"pkg/hot.py": ["", "f", "g"], "pkg/cold.py": [""]}, ["ex.toml"]),
    "s2": lk_entry({"pkg/hot.py": ["", "f"], "pkg/cold.py": [""]}, ["base.toml"]),
    "s3": lk_entry({"pkg/hot.py": ["", "f"]}, ["base.toml"], whole=["pkg/cold.py"]),
    "s4": lk_entry({"pkg/hot.py": ["h"]})}}), encoding="utf-8")
def lk(table, *extra):
    (LK / "tests").mkdir(exist_ok=True)
    (LK / "tests" / "suitemap_ceilings.json").write_text(table if isinstance(table, str) else json.dumps(table), encoding="utf-8")
    return tool("lock", "--map", str(LKMAP), *extra, env={"SUITEMAP_ROOT": str(LK)})
r = lk({"pkg/hot.py": 3, "pkg/cold.py": 1})
check("lock: a file at its ceiling passes (the most suites that ran one function, the module level not counted: f ran in three; cold: the module level of two suites is no function, the one that read it whole counts), and says what it measured",
      r.returncode == 0 and "pkg/hot.py: 3 (ceiling 3)" in r.stdout and "pkg/cold.py: 1 (ceiling 1)" in r.stdout, (r.returncode, r.stdout, r.stderr))
r = lk({"pkg/hot.py": 2})
check("lock: a file above its ceiling fails, naming the file, both numbers and that a raise says why",
      r.returncode == 1 and "::error::pkg/hot.py picks 3 suite(s)" in r.stdout and "ceiling 2" in r.stdout and "says why" in r.stdout, (r.returncode, r.stdout, r.stderr))
r = lk({"pkg/hot.py": 4, "pkg/cold.py": 1})
check("lock: a ceiling above the fan-out passes and says to lower it", r.returncode == 0 and "pkg/hot.py: 3 (ceiling 4, lower it)" in r.stdout, (r.returncode, r.stdout))
r = lk({"ex.toml": 1, "base.toml": 2})
check("lock: a data file counts the suites that opened it; with a fixture link (DATA) the link's readers too", r.returncode == 0 and "ex.toml: 1 (ceiling 1)" in r.stdout and "base.toml: 2 (ceiling 2)" in r.stdout, (r.returncode, r.stdout))
r = lk({"pkg/gone.py": 5})
check("lock: a ceiling for a file the checkout lacks fails (a rename leaves no stale line)", r.returncode == 1 and "pkg/gone.py is no file of this checkout" in r.stdout, (r.returncode, r.stdout))
for what, table in (("zero", {"pkg/hot.py": 0}), ("a string", {"pkg/hot.py": "3"}), ("a bool", {"pkg/hot.py": True}), ("an empty table", {}), ("a list", ["pkg/hot.py"]), ("not JSON", "{")):
    r = lk(table)
    check(f"lock: a ceiling file with {what} fails", r.returncode == 1 and "::error::" in r.stdout, (r.returncode, r.stdout, r.stderr))
# the ceilings grow with the suite count: each is the table's number plus the map's suites beyond the "suites" baseline the table was set at (less when the map has fewer, never below 1); no baseline key is no scaling
r = lk({"suites": 2, "pkg/hot.py": 2})
check("lock: a map of 2 suites more than the baseline's lets a file's pick grow by 2 (ceiling 2 at 2 suites is 4 at 4: the pick of 3 passes), and says the ceiling it measured against",
      r.returncode == 0 and "pkg/hot.py: 3 (ceiling 4 = 2 at 2 suites, lower it)" in r.stdout, (r.returncode, r.stdout, r.stderr))
r = lk({"suites": 3, "pkg/hot.py": 1})
check("lock: a pick above the grown ceiling fails, naming the file and both numbers (1 at 3 suites is 2 at 4: a pick of 3 is more than the one added suite explains)",
      r.returncode == 1 and "::error::pkg/hot.py picks 3 suite(s)" in r.stdout and "ceiling 2" in r.stdout, (r.returncode, r.stdout, r.stderr))
r = lk({"suites": 6, "pkg/hot.py": 5})
check("lock: a map of fewer suites than the baseline lowers the ceiling by the difference (5 at 6 suites is 3 at 4), and a pick at it passes", r.returncode == 0 and "pkg/hot.py: 3 (ceiling 3 = 5 at 6 suites)" in r.stdout, (r.returncode, r.stdout, r.stderr))
r = lk({"suites": 6, "pkg/hot.py": 4})
check("lock: and a pick above that lowered ceiling fails (4 at 6 suites is 2 at 4)", r.returncode == 1 and "::error::pkg/hot.py picks 3 suite(s)" in r.stdout and "ceiling 2" in r.stdout, (r.returncode, r.stdout, r.stderr))
r = lk({"suites": 40, "pkg/hot.py": 5})
check("lock: a ceiling never scales below 1 (5 at 40 suites on a map of 4: pick 3 fails against 1, not against 0 or less)", r.returncode == 1 and "ceiling 1 " in r.stdout, (r.returncode, r.stdout, r.stderr))
r = lk({"suites": 4, "pkg/hot.py": 3, "pkg/cold.py": 1})
check("lock: at the baseline's own suite count the table's numbers hold as they are, and the baseline key is no file of the table", r.returncode == 0 and "pkg/hot.py: 3 (ceiling 3)" in r.stdout and "no file of this checkout" not in r.stdout, (r.returncode, r.stdout, r.stderr))
r = lk({"pkg/hot.py": 3})
check("lock: a table with no baseline key is not scaled (the ceilings are the numbers as written)", r.returncode == 0 and "pkg/hot.py: 3 (ceiling 3)" in r.stdout, (r.returncode, r.stdout, r.stderr))
for what, v in (("zero", 0), ("a string", "432"), ("a bool", True)):
    r = lk({"suites": v, "pkg/hot.py": 3})
    check(f"lock: a baseline of {what} fails", r.returncode == 1 and "::error::" in r.stdout and "baseline" in r.stdout, (r.returncode, r.stdout, r.stderr))
r = tool("lock", "--map", str(T / "nomap.json"), env={"SUITEMAP_ROOT": str(LK)})
check("lock: no map is a failure naming it, never a pass", r.returncode == 1 and "no map to measure" in r.stderr, (r.returncode, r.stdout, r.stderr))
REAL_CEIL = json.loads((pathlib.Path(SCR) / "suitemap_ceilings.json").read_text(encoding="utf-8"))
REAL_FILES = {k: v for k, v in REAL_CEIL.items() if k != "suites"}
check("lock: the repo's own table holds the 15 hottest files with whole-number ceilings, each a file of the checkout, and the suite count they were set at",
      len(REAL_FILES) == 15 and all(type(v) is int and v > 0 for v in REAL_CEIL.values()) and all((pathlib.Path(SCR).parent / k).exists() for k in REAL_FILES), REAL_CEIL)
REAL_MAP = pathlib.Path(SCR).parent / ".suitemap-ci" / "map.json"   # a copy of the tree that fetched CI's map checks the real table against it; CI's refresh does it on every new map
if REAL_MAP.exists():
    r = tool("lock", "--map", str(REAL_MAP), env={"SUITEMAP_ROOT": str(pathlib.Path(SCR).parent)})
    check("lock: the repo's own ceilings hold against the fetched CI map", r.returncode == 0, (r.returncode, r.stdout[-800:], r.stderr))

# [main]
# ---- rule B2: a data file of DATA_READERS (the theme sheet, the icons, keys added to the English catalog) picks the suites that open it AND say its words, not every suite that merely loads it
# (a synthetic repo: `loader` opens every data file, as any suite that starts the server does, and says nothing about them)
R = T / "repodr"; R.mkdir()
git("init", "-q", "-b", "main")
DR = {"theme": "stackshot/core/theme.css", "icon": "icons/icon-192.png", "cat": "stackshot/web/i18n_catalog.json", "tool": "stackshot/web/tools/text/shared.md", "other": "stackshot/web/extra.json"}
write(DR["theme"], ":root { --orange: #ad4608; }\n"); write(DR["icon"], "png one\n"); write("icons/icon-512.png", "png two\n")
write(DR["cat"], '{\n  "a.one": "One",\n  "a.two": "Two {x}"\n}\n'); write(DR["tool"], "## text A\nwords\n"); write(DR["other"], '{"k": 1}\n')
write("docs/words.md", "a docs line that says lighthouse and a.one\n")
write("tests/_helper.py", "# a helper the suite `helped` runs: it checks the theme\n")
for s_, body in (("loader", "print('x')"), ("css_says", "x = '<style'"), ("sheet_says", "x = 'core/theme.css'"), ("icon_says", "x = 'favicon.svg'"), ("version_says", "x = '?v='"),
                 ("cat_says", "x = 'i18n_catalog'"), ("locale_says", "x = 'locale'"), ("helped", "print('x')"), ("bystander", "print('x')")):
    write(f"tests/{s_}_scenario.py", body + "\n")
harness_stub(R)
base_dr = commit("base of the B2 cases")
ALL = sorted(["loader", "css_says", "sheet_says", "icon_says", "version_says", "cat_says", "locale_says", "helped"])
def dent(py=None, files=(), dirs=("", "tests")): return {"ok": True, "failed": False, "files": list(files), "dirs": list(dirs), "whole": [], "py": py or {}, "seconds": 1}
MAPDR = T / "mapdr.json"
OPEN = [DR["theme"], DR["icon"], "icons/icon-512.png", DR["cat"], DR["tool"], DR["other"]]
MAPDR.write_text(json.dumps({"format": 1, "commit": base_dr, "strace": True, "suites": {s: dent(files=OPEN, dirs=("", "tests", "icons", "stackshot/web")) for s in ALL if s != "helped"}
                             | {"helped": dent({"tests/_helper.py": [""]}, files=OPEN, dirs=("", "tests", "icons")), "bystander": dent()}}))
def dr_sel(edit, msg, env=None):
    git("checkout", "-q", "-B", f"d{len(ran)}", base_dr)
    edit()
    head = commit(msg)
    r = tool("select", "--map", str(MAPDR), "--to", head, env={"SUITEMAP_ROOT": str(R), **(env or {})})
    return r.stdout.split(), r.stderr
THEME = ["css_says", "helped", "sheet_says"]
out, err = dr_sel(lambda: sub(DR["theme"], "#ad4608", "#bb5500"), "a color of the sheet")
check("B2: a color edited in the theme sheet picks the suites that open it and say its words (a pattern word in their file, or in a tests/ file they ran), not `loader`", out == THEME and "rule B2" in err, (out, err))
out, err = dr_sel(lambda: sub(DR["theme"], "#ad4608", "#bb5500"), "a color of the sheet", env={"SUITEMAP_DATA_RULE": "B1"})
check("B2 (switch B1): the same edit picks every suite that opened the sheet (the rule before)", out == ALL, (out, err))
out, err = dr_sel(lambda: sub(DR["theme"], "#ad4608", "#bb5500"), "a color of the sheet", env={"SUITEMAP_DATA_RULE": " b2 "})
check("B2: the switch value b2 (any case, blanks around) is the default", out == THEME, (out, err))
for bad in ("B3", "A2", ""):
    r = tool("select", "--map", str(MAPDR), "--to", "HEAD", env={"SUITEMAP_ROOT": str(R), "SUITEMAP_DATA_RULE": bad})
    check(f"B2: SUITEMAP_DATA_RULE={bad!r} is an error that names B1 and B2, not a silent default", r.returncode != 0 and "B1" in r.stderr and "B2" in r.stderr and r.stdout.strip() == "", (r.returncode, r.stdout, r.stderr[-300:]))
ICON = ["icon_says", "version_says"]
out, err = dr_sel(lambda: write(DR["icon"], "png one, changed\n"), "an icon's bytes")
check("B2: an icon changed in place picks the suites that say the icon's names or the `?v=` of its URL, not `loader`", out == ICON, (out, err))
out, err = dr_sel(lambda: write("icons/icon-512.png", "png two, changed\n"), "another icon")
check("B2: the folder entry covers every file of icons/", out == ICON, (out, err))
out, err = dr_sel(lambda: write("icons/icon-new.png", "png three\n"), "an icon added")
check("B2: an icon ADDED is read the old way: the suites that list the folder (loader included)", "loader" in out and "helped" in out and "icon_says" in out, (out, err))
out, err = dr_sel(lambda: git("rm", "-q", DR["icon"]), "an icon deleted")
check("B2: an icon DELETED is read the old way: every suite that opened it", out == ALL, (out, err))
out, err = dr_sel(lambda: git("mv", DR["icon"], "icons/icon-moved.png"), "an icon renamed")
check("B2: an icon RENAMED is read the old way: every suite that opened it, `loader` included", "loader" in out, (out, err))
CAT = ["cat_says", "locale_says"]
out, err = dr_sel(lambda: write(DR["cat"], '{\n  "a.one": "One",\n  "a.two": "Two {x}",\n  "b.fresh": "Fresh"\n}\n'), "a key added")
check("B2: a key ADDED to the catalog (its name used nowhere in the tree) picks the suites that say i18n, catalog or locale, not `loader`", out == CAT, (out, err))
out, err = dr_sel(lambda: write(DR["cat"], '{\n  "a.one": "One",\n  "a.two": "Two {x}",\n  "b.fresh": "Fresh",\n  "b.more": "More"\n}\n'), "two keys added")
check("B2: two keys added: the same readers", out == CAT, (out, err))
out, err = dr_sel(lambda: write(DR["cat"], '{\n  "a.one": "One!",\n  "a.two": "Two {x}"\n}\n'), "a text edited")
check("B2: a catalog text EDITED is read the old way (about 70 suites assert on copy without naming the catalog): every suite that opened it", out == ALL, (out, err))
out, err = dr_sel(lambda: write(DR["cat"], '{\n  "a.one": "One!",\n  "a.two": "Two {x}",\n  "b.fresh": "Fresh"\n}\n'), "a key added and a text edited at once")
check("B2: a key added together with a text edited is read the old way", out == ALL, (out, err))
out, err = dr_sel(lambda: write(DR["cat"], '{\n  "a.one": "One",\n  "b.fresh": "Fresh"\n}\n'), "a key replaced")
check("B2: a key removed (and another added): the old way", out == ALL, (out, err))
out, err = dr_sel(lambda: write(DR["cat"], '{\n  "a.one": "One",\n  "a.two": "Two {x}",\n  "lighthouse": "Fresh"\n}\n'), "a key named in the tree")
check("B2: a key added whose name is a word of a file of the tree (docs/words.md) is read the old way: someone may name it already", out == ALL, (out, err))
out, err = dr_sel(lambda: write(DR["cat"], '{\n  "a.one": "One",\n  "a.two": "Two {x}",\n  "b.fresh": 5\n}\n'), "a key with a number")
check("B2: a key whose text is no string is read the old way", out == ALL, (out, err))
out, err = dr_sel(lambda: write(DR["cat"], '{\n  "a.one": "One",\n  "a.two": "Two {x}",\n  "b.fresh": "Fresh"\n'), "broken JSON")
check("B2: a catalog that does not parse as JSON is read the old way", out == ALL, (out, err))
out, err = dr_sel(lambda: write(DR["tool"], "## text A\nwords, changed\n"), "a tool text")
check("B2: a data file the table does not list (the tool texts) picks every suite that opened it, `loader` included (tool text is output the suites assert on without naming it)", out == ALL, (out, err))
out, err = dr_sel(lambda: write(DR["other"], '{"k": 2}\n'), "an unlisted file")
check("B2: an unlisted data file is read the old way", out == ALL, (out, err))
out, err = dr_sel(lambda: write("stackshot/core/other.css", "x\n"), "a new sheet")
check("B2: a new file next to a listed one is no entry of the table: the old way (no suite lists its folder: every suite)", out == ["all"] or out == ALL, (out, err))
out, err = dr_sel(lambda: git("rm", "-q", DR["theme"]), "the sheet deleted")
check("B2: the theme sheet DELETED is read the old way: every suite that opened it", out == ALL, (out, err))

# [final]
shutil.rmtree(tmp, ignore_errors=True)
print(("ok" if not fails else "FAILED") + f": suitemap scenario, {len(ran)} checks" + (f", {len(fails)} failed" if fails else "")); sys.stdout.flush(); os._exit(1 if fails else 0)
