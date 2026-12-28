"""Scenario test for the package layout (stackshot/<area>/<module>.py) and for the root of the checkout, which holds no forwarder — no server, no network.

The code lives in the `stackshot` package. No module has a file at the checkout's root: the last four root forwarders (pages.py, push.py, config.py, connectors.py) are gone. Covers:
  * no file outside the package and the tests holds a `_TARGET = "stackshot...."` line, no `.py` file sits at the checkout's root, and the four old names are absent from it
  * no script at the root or in tools/ carries inline metadata or a lock of its own; the moved copies carry none
  * the package's puller reads its own VERSION line on disk and runs from the checkout; client, puller, config and push import only the standard library
  * the publisher, the page renderer, the member rules and the tools around them import with the standard library alone, and `publish.py brief` runs that way
  * no module of the package imports a flat name or edits sys.path
  * the command line: `python3 -m stackshot`, bin/stackshot, and a program run as `stackshot <program>`
  * pyproject.toml, the entry point and uv.lock; no lock of a suite
  * no unit, script, hook or workflow of the checkout runs a root script or imports a root module by its old name (no exemption: every name of a moved module is searched for)

    tests/run-suite package_layout        → exit 0 / 1"""
import ast, importlib, os, pathlib, re, subprocess, sys
SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
sys.path.insert(0, STACK); sys.path.insert(0, SCR)
import _scratch, _instance
tmp = _scratch.mkdtemp(prefix="pkglayout-"); T = pathlib.Path(tmp)
fails = []; ran = []
def check(name, ok, detail=""):
    ran.append(name)
    if not ok: fails.append(name); print(f"FAIL {name}\n     {str(detail)[:700]}")

ROOT = pathlib.Path(STACK)
ENV = {k: v for k, v in os.environ.items() if not k.startswith("COVERAGE_")}
ENV.update(HOME=str(T), XDG_CONFIG_HOME=str(T / "cfg"), XDG_STATE_HOME=str(T / "state"), XDG_DATA_HOME=str(T / "data"), PYTHONDONTWRITEBYTECODE="1")
ENV.pop("STACKSHOT_CONFIG", None)
def run(args, cwd=None, **kw):
    p = subprocess.run(args, capture_output=True, text=True, timeout=120, env=ENV, cwd=cwd or str(T), **kw)
    return p.returncode, p.stdout, p.stderr

# ---- no forwarder at the root: the four that stayed for installed copies of the stackshot plugin older than 0.1.7 (pages.py, push.py, config.py, connectors.py) are gone
# A forwarder is a file with a `_TARGET = "stackshot...."` line, anywhere in the checkout but the package and the tests; a root script is a program that belongs in the package.
GONE_FROM_ROOT = ("pages.py", "push.py", "config.py", "connectors.py")
# the `_TARGET` line of a forwarder: either quote, spaces around the `=`, and a trailing comment all still make a forwarder
TARGET_RX = re.compile(r"""^_TARGET\s*=\s*(?P<q>["'])(?P<t>stackshot[\w.]*)(?P=q)\s*(?:#.*)?$""", re.M)
FWD = {}      # old path (relative) -> target module
_SKIP_DIRS = {".git", ".venv", "__pycache__", "node_modules", "stackshot", "tests"}
for f in sorted(ROOT.rglob("*.py")):
    rel = f.relative_to(ROOT)
    if _SKIP_DIRS & set(rel.parts[:-1]): continue
    m = TARGET_RX.search(f.read_text(encoding="utf-8"))
    if m:
        FWD[rel.as_posix()] = m.group("t")
check("no forwarder is left: no file outside the package and the tests holds a `_TARGET = \"stackshot....\"` line", not FWD, sorted(FWD))
rootpy = sorted(f.name for f in ROOT.glob("*.py"))
check("... and no .py file sits at the root (a root script is a forwarder or a program that belongs in the package)", not rootpy, rootpy)
check("pages.py, push.py, config.py and connectors.py are each absent from the root", not [n for n in GONE_FROM_ROOT if os.path.lexists(ROOT / n)], [n for n in GONE_FROM_ROOT if os.path.lexists(ROOT / n)])

# a forwarder is a forwarder however its line is written (single quotes, a trailing comment, no spaces): each of these files would be one
fifth = {"a.py": '_TARGET = "stackshot.core.x"\n', "b.py": "_TARGET = 'stackshot.core.x'\n", "c.py": '_TARGET = "stackshot.core.x"  # moved\n', "d.py": "_TARGET='stackshot.core.x' # moved\n", "e.py": 'import sys\n_TARGET = "stackshot.core.x"\nsys.exit(0)\n'}
seen = {k: bool(TARGET_RX.search(v)) for k, v in fifth.items()}
check("a forwarder whose _TARGET line has single quotes, a trailing comment or no spaces is still seen, and a line that names no package module is not", all(seen.values()) and not TARGET_RX.search('_TARGET = "elsewhere.x"\n') and not TARGET_RX.search('# _TARGET = "stackshot.core.x"\n'), seen)

hdr = [p.relative_to(ROOT).as_posix() for p in list(ROOT.glob("*.py")) + list((ROOT / "tools").glob("*.py")) if "# /// script" in p.read_text(encoding="utf-8")]
locks = [p.relative_to(ROOT).as_posix() for p in list(ROOT.glob("*.lock")) + list((ROOT / "tools").glob("*.lock")) if p.name != "uv.lock"]
check("no script at the root or in tools/ carries inline metadata or a lock of its own: one dependency list, pyproject.toml and uv.lock", not hdr and not locks, (hdr, locks))
moved_hdr = [str(p.relative_to(ROOT)) for p in (ROOT / "stackshot").rglob("*.py") if "# /// script" in p.read_text(encoding="utf-8")]
check("... and the moved copies carry none (one dependency list: pyproject.toml)", not moved_hdr, moved_hdr)

# ---- the real files run as scripts (python3 stackshot/<area>/<name>.py)
rc, out, err = run([sys.executable, str(ROOT / "stackshot/fleet/client.py"), "--help"], cwd="/")
check("python3 stackshot/fleet/client.py runs as a script (the package finds the checkout itself)", rc == 0 or "usage" in (out + err).lower(), (rc, out[-200:], err[-300:]))

# ---- the puller
real = (ROOT / "stackshot/fleet/puller.py").read_text(encoding="utf-8")
vb = re.search(r'^VERSION\s*=\s*"([^"]+)"', real, re.M)
dv = subprocess.run([sys.executable, "-c", f"import sys; sys.path.insert(0, {STACK!r}); from stackshot.fleet import puller; print(puller.disk_version(), puller.VERSION, puller.HERE == {STACK!r}); print(sorted(puller._RELOAD_FILES))"], capture_output=True, text=True, env=ENV, cwd="/")
check("the package's puller reads its own VERSION on disk and runs from the checkout", dv.returncode == 0 and dv.stdout.split("\n")[0].split() == [vb.group(1), vb.group(1), "True"], (dv.stdout, dv.stderr[-400:]))

# ---- the modules of the package: no flat imports, no sys.path edits (except the script bootstrap)
# the old flat names: every module of the package (a module that moved took its stem from the root), less the standard library's own; and the two packages that moved whole
_stems = {p.stem for p in (ROOT / "stackshot").rglob("*.py") if p.name != "__init__.py" and "__pycache__" not in p.parts}
flat = (_stems - set(sys.stdlib_module_names)) | {"ui", "anchorhub"}
tools_flat = set()
bad_imports, bad_path, nopkg = [], [], []
for p in sorted((ROOT / "stackshot").rglob("*.py")):
    rel = str(p.relative_to(ROOT))
    tree = ast.parse(p.read_text(encoding="utf-8"), rel)
    for n in ast.walk(tree):
        if isinstance(n, ast.Import):
            for a in n.names:
                if a.name.split(".")[0] in flat | tools_flat: bad_imports.append((rel, n.lineno, a.name))
        elif isinstance(n, ast.ImportFrom) and n.level == 0 and n.module and n.module.split(".")[0] in flat | tools_flat:
            bad_imports.append((rel, n.lineno, n.module))
        elif isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr in ("insert", "append") and isinstance(n.func.value, ast.Attribute) and n.func.value.attr == "path" and getattr(n.func.value.value, "id", "") == "sys":
            bad_path.append((rel, n.lineno))
    if p.parent.name != "__pycache__" and not (p.parent / "__init__.py").is_file(): nopkg.append(rel)
check("no module of the package imports a module by its old flat name", not bad_imports, bad_imports[:10])
check("no module of the package edits sys.path (a script's bootstrap assigns it once)", not bad_path, bad_path[:10])
check("every folder of the package has an __init__.py", not nopkg, nopkg)

# ---- client, puller, config and push import only the standard library (-S: no site-packages at all)
probe4 = ("import sys\nsys.path.insert(0, %r)\nfrom stackshot.fleet import client, puller, push\nfrom stackshot.core import config\n"
          "out = sorted({m.split('.')[0] for m in sys.modules} - set(sys.stdlib_module_names) - {'stackshot', '__main__'} - set(sys.builtin_module_names))\nprint(out)\n") % STACK
(T / "probe4.py").write_text(probe4)
rc, out, err = run([sys.executable, "-I", "-S", str(T / "probe4.py")])
check("client, puller, push and config import with nothing but the standard library (python3 -I -S)", rc == 0 and out.strip() == "[]", (rc, out, err[-500:]))

# ---- what the hooks, the reboot hook and the tools run under the system's Python: the publisher, the page renderer, the member rules both read, and the modules around them. None may load a package
# at import: the session hook hides the error, so its brief would be silently empty
STDLIB_ONLY = ("web.publish", "web.render", "waits.stall", "waits.ladder", "waits.server_fixes", "waits.wait_end", "model.member_gates", "model.ask_leaves", "model.ask_read", "model.cold_call",
               "model.migration", "model.next_backfill", "notify.foryou_rows", "tools.board_report", "tools.cap_words", "tools.goal_pass", "tools.next_report", "tools.open_item_text",
               "audit.audit_checks", "audit.audit_run", "audit.busy_hold", "audit.busy_tell", "audit.front_handon", "audit.front_pickup", "audit.front_step", "audit.hand_idle", "audit.hourly", "audit.outside_park",
               "audit.page_agents", "audit.send_recheck", "audit.silence", "audit.wait_loops")
for key, val in (("repo", str(T / "board")), ("store", str(T / "board/store")), ("markdown", str(T / "board/board.md")), ("state", str(T / "boardstate"))):
    if key == "repo": toml = _instance.apply(_instance.base_toml())
    toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
(T / "stdlib.toml").write_text(toml, encoding="utf-8"); (T / "board/store").mkdir(parents=True)
failed = []
for mod in STDLIB_ONLY:
    p = subprocess.run([sys.executable, "-I", "-S", "-c", f"import sys; sys.path.insert(0, {STACK!r}); import stackshot.{mod}"], capture_output=True, text=True, timeout=120, env={**ENV, "STACKSHOT_CONFIG": str(T / "stdlib.toml")}, cwd=str(T))
    if p.returncode != 0: failed.append((mod, (p.stderr.strip().splitlines() or ["?"])[-1]))
check("the publisher, the page renderer, the member rules and the tools around them import with nothing but the standard library (python3 -I -S)", not failed, failed[:6])
p = subprocess.run([sys.executable, "-I", "-S", str(ROOT / "stackshot/web/publish.py"), "brief"], capture_output=True, text=True, timeout=120, env={**ENV, "STACKSHOT_CONFIG": str(T / "stdlib.toml")}, cwd=str(T))
check("publish.py brief, which the session hook runs, prints the brief with nothing but the standard library", p.returncode == 0 and p.stdout.startswith("Board:"), (p.returncode, p.stdout[-200:], p.stderr[-500:]))

# ---- the command line
rc, out, err = run([sys.executable, "-m", "stackshot", "--help"], cwd=STACK)
check("python3 -m stackshot --help lists the programs", rc == 0 and "pages" in out and "programs:" in out, (rc, out[-300:], err[-300:]))
rc, out, err = run([str(ROOT / "bin/stackshot"), "config", "path"], cwd="/")
rc2, out2, err2 = run([sys.executable, str(ROOT / "stackshot/core/config.py"), "path"], cwd="/")
check("bin/stackshot config path runs the config program (same answer as the module)", (rc, out, err) == (rc2, out2, err2), ((rc, out, err), (rc2, out2, err2)))
rc, out, err = run([str(ROOT / "bin/stackshot"), "pages", "--help"], cwd="/")
rc2, out2, err2 = run([sys.executable, str(ROOT / "stackshot/projects/pages.py"), "--help"], cwd="/")
check("stackshot pages --help prints what stackshot/projects/pages.py prints", rc == rc2 and out == out2 and out.strip(), ((rc, out[:100], err[:200]), (rc2, out2[:100])))
rc, out, err = run([str(ROOT / "bin/stackshot"), "client", "mint", "--help"], cwd="/")
check("stackshot client mint is the setup command, not the client program", "mint" in (out + err).lower() and "usage: stackshot" in (out + err), (rc, out[-300:], err[-300:]))
sys.path.insert(0, STACK)
from stackshot import cli
progs = [n for n, (m, _) in cli.PROGRAMS.items() if not (ROOT / m.replace(".", "/")).with_suffix(".py").is_file()]
check("every program of the command line names a module that exists", not progs, progs)
direct = [f"{u.name}: {l}" for u in sorted((ROOT / "units").glob("*.service.in")) for l in u.read_text().splitlines() if re.match(r"Exec(Start|StartPost|Reload)=.*\s-m\s+stackshot\.", l)]
check("no unit starts or reloads a module with `-m`: each runs `stackshot <program>`", not direct, direct)
for prog in ("frontdoor", "signin", "stale-waits", "unit-freshness"):      # an argument none of them takes: the usage line and exit 2, with nothing served, checked or written
    a = run([str(ROOT / "bin/stackshot"), prog, "no-such-argument"], cwd="/")
    b = run([sys.executable, "-m", cli.PROGRAMS[prog][0], "no-such-argument"], cwd=str(ROOT))
    check(f"stackshot {prog} answers a wrong argument as its module does, with exit 2", a == b and a[0] == 2 and "usage:" in a[2], (a, b))

rc, out, err = run([str(ROOT / "bin/stackshot"), "ghmigrate", "-h"], cwd="/")
check("stackshot <program> -h prints the usage line under the name typed (`stackshot ghmigrate`), not `python3 -m <module>`", rc == 0 and out.startswith("usage: stackshot ghmigrate "), (rc, out[:200], err[-200:]))
check("... and the parser class is the stock one again once the program has run", "stackshot" not in __import__("argparse").ArgumentParser.__init__.__code__.co_names)

# ---- no caller outside the package names a root script (no exemption: every module name of the package is searched for)
# The scan covers every tracked file but the package, the docs (a prose mention is reported by hand, not failed) and this suite's own fixtures: the units, scripts, hooks and workflow, and the suites themselves.
# A caller is (a) a path that ends in `<module>.py` and does not run inside the package (`$REPO/client.py`, `~/stackshot/config.py`, `$(dirname "$0")/../server.py`, `<checkout>/anchor-hub.py`), or a
# bare `<module>.py` that follows a run word (`python3 server.py`, `exec server.py`, `--script server.py`); (b) an import statement of a root module, at the start of a line or after `;` or a quote
# (`python3 -c "import config"`, a heredoc's `import config`, `from render import x`), or a real import in a .py file. A comment line names things and runs nothing.
PKG = ROOT / "stackshot"
PKG_DIRS = {d.name for d in PKG.rglob("*") if d.is_dir() and d.name != "__pycache__"}
# the module names that had a file at the root or in tools/ (the 143 forwarders of the move; frozen, so a later module of the package that happens to share a common word, `app`, is no caller)
FORMER = """
    activity anchor-hub anchor-hub-google-auth anchor_scope anchorhub anchors archive_empty_projects ask_leaves ask_read audit audit_checks audit_overview audit_run
    backfill_contact backfill_step_proof board_report brains bullet_text call_log cap_words cimd client clients close_marks_backfill close_repair cloud cold_call
    colorcombos compare_pair_reads config connectors contact dated_wait draft drop_renamed_pending event_waits fleet foryou front_step ghbudget ghmigrate ghsync goal_pass
    handoff handoff_repair handover held home inbox interp item_project item_project_pass itempage ladder landed lanes legacy_owner liveness make_icons migrate_model
    migrate_project_record migration model model_guard_report model_guards mover_state next_backfill next_report next_rules nextlines note_read open_item_text
    option_labels owner_steps page_agent_report page_debt page_keeper pages pr_state project project_archive project_id_report project_registry project_verbs projects
    publish puller push quiet readonly rebullet rebullet_descriptions refusal_report registry_report rename_page renamed_agents render reports restore_close_descriptions
    retire_fields retire_fields_report retired_inputs router router_live routing rulebook_scan runner runners said search self_wait server server_fixes session_ids
    sessions_registry silence stall stamp_phase states step_commands step_proof steps successor ui uiprefs versions wait_end waiting watchers whatschanged work
""".split()
assert len(FORMER) == len(set(FORMER)) >= 130
NAMES = sorted(set(FORMER) | {n.replace("_", "-") for n in FORMER if "_" in n}, key=len, reverse=True)
FORMER_SET = set(FORMER)
_N = "|".join(re.escape(n) for n in NAMES)
PATH_RX = re.compile(r"(?P<dir>(?:[^\s\"'`=(){}|;,<>]*/)+)(?P<mod>" + _N + r")\.py\b(?!\.lock)")
_OPT = r"(?:-[XW]\s+\S+\s+|--(?:project|directory|python|with|extra|group)\s+\S+\s+|--?[\w-]+(?:=\S+)?\s+)*"      # `-X utf8`, `--locked`, `--project "$HERE"`, `-u` in front of the script
RUN_RX = re.compile(r"(?:\bpython3?(?:\.\d+)?|--script|\bexec|\$PY|\buv run)\s+" + _OPT + r"[\"']?(?:\./)?(?P<mod>" + _N + r")\.py\b(?!\.lock)")
IMP_RX = re.compile(r"(?:^|[;'\"`(]|\s;)\s*(?:import\s+(?P<imp>[\w.]+(?:\s+as\s+\w+)?(?:\s*,\s*[\w.]+(?:\s+as\s+\w+)?)*)|from\s+(?P<frm>[\w.]+)\s+import\b)")
CTX_RX = re.compile(r"sys\.executable|subprocess|Popen|check_output|runpy|spec_from_file_location|\bpython3?\b|os\.path\.join|Path\(|\b(?:STACK|ROOT|SCR|HERE)\b\s*[/,]|\bexec\b")
def _in_package(d: str) -> bool:
    """is `d` (the folders in front of a module file, `.../stackshot/core/`) a folder of the package?"""
    segs = [x for x in d.split("/") if x]
    if "stackshot" not in segs: return False
    rest = segs[len(segs) - segs[::-1].index("stackshot"):]
    return bool(rest) and all(x in PKG_DIRS for x in rest)
def scan_text(name: str, text: str) -> list:
    """the lines of `text` (a file called `name`) that run or import a root script of a deleted forwarder: [(line number, text)]"""
    out = []
    for i, l in enumerate(text.splitlines(), 1):
        if l.lstrip().startswith("#"): continue
        # in a .py file a path in a label, a docstring or a message is prose; it is a caller where the line builds or runs a path
        paths = not name.endswith(".py") or CTX_RX.search(l)
        hit = bool(RUN_RX.search(l)) or bool(paths and any(not _in_package(m.group("dir")) for m in PATH_RX.finditer(l)))
        if not hit:
            for m in IMP_RX.finditer(l):
                mods = [x.strip().split()[0].split(".")[0] for x in m.group("imp").split(",")] if m.group("imp") else [m.group("frm").split(".")[0]]
                if any(x in FORMER_SET for x in mods) and not re.search(r"\bfrom\s+\w+\.py\b", l): hit = True
        if hit: out.append((i, l.strip()[:110]))
    if name.endswith(".py"):
        try: tree = ast.parse(text)
        except SyntaxError: tree = None
        for n in ast.walk(tree) if tree else ():
            mods = [a.name.split(".")[0] for a in n.names] if isinstance(n, ast.Import) else [n.module.split(".")[0]] if isinstance(n, ast.ImportFrom) and n.level == 0 and n.module else []
            if any(x in FORMER_SET for x in mods): out.append((n.lineno, "import " + ",".join(mods)))
    return out
# the scan must see what it is for: each of these is a caller, each of the last four is not (a bug in a pattern fails here, not in a review)
MUST = [("u.sh", 'exec python3 "$(dirname "$0")/../server.py"'), ("u.sh", "python3 $REPO/client.py get brief"), ("u.sh", "~/stackshot/config.py get a.b"), ("u.sh", "ExecStart=/usr/bin/python3 @CHECKOUT@/puller.py"),
        ("u.sh", "python3 - <<'E'\nimport config\nE"), ("u.sh", "python3 -c \"import json; from render import x\""), ("t.py", 'subprocess.run([sys.executable, "-c", "import config"])'),
        ("t.py", 'r = run("from stackshot.core import x; import ghsync as G; G.f()")'), ("t.py", "import server\n"), ("u.sh", "uv run --script anchor-hub.py status"), ("u.sh", "ssh h '<checkout>/anchor-hub-google-auth.py x'"),
        ("u.sh", "python3 tools/cap_words.py --help"), ("t.py", 'p = ["python3", "x/ui/render.py"]'), ("t.py", "import ui.render"),
        ("u.sh", "uv run --locked server.py"), ("u.sh", "python3 -X utf8 server.py"), ("u.sh", 'uv run --project "$HERE" --locked client.py get x'), ("u.sh", "python3 -u -X utf8 -W error ./publish.py bump")]
MUSTNOT = [("u.sh", 'python3 "$HERE/stackshot/core/config.py" get a'), ("u.sh", "# python3 server.py"), ("t.py", "from stackshot.web import server\nimport json"), ("u.sh", "python3 -m stackshot.tools.cap_words --help"),
           ("t.py", 'cmd = "from stackshot.core import config; print(config.CFG)"'), ("u.sh", "python3 ~/stackshot/stackshot/fleet/client.py get x"), ("t.py", "from fastmcp.server.auth import cimd"), ("u.sh", "`pages.py` reads the page"),
           ("u.sh", "uv run --locked stackshot publish publish"), ("u.sh", "python3 -X utf8 stackshot/web/server.py"), ("u.sh", "uv run --project \"$HERE\" --locked python tests/x_scenario.py")]
missed = [t for n, t in MUST if not scan_text(n, t)]; wrong = [t for n, t in MUSTNOT if scan_text(n, t)]
check("the scan for callers of a root script catches each shape it is for (a path outside the package, a bare name after a run word, a -c import, a heredoc import, an import in a suite)", not missed, missed)
check("... and leaves the package's own paths, a comment, a module of the package and prose alone", not wrong, wrong)
SCAN_SKIP = {"tests/package_layout_scenario.py", "uv.lock"}
SCAN_DIRS = {"stackshot", "docs", "fonts", "icons", "shared", ".git", ".venv", "__pycache__", "node_modules", ".suitemap"}
callers, scanned = [], 0
for p in sorted(ROOT.rglob("*")):
    rel = p.relative_to(ROOT).as_posix()
    if SCAN_DIRS & set(p.relative_to(ROOT).parts) or rel in SCAN_SKIP or not p.is_file() or p.suffix in (".png", ".svg", ".woff2", ".js", ".json", ".md", ".txt", ".lock", ".pyc"): continue
    try: text = p.read_text(encoding="utf-8")
    except (UnicodeDecodeError, OSError): continue
    scanned += 1
    callers += [f"{rel}:{n}: {t}" for n, t in scan_text(rel, text)]
check("the scan reads the checkout's scripts, units, hooks, workflow and suites (not an empty set)", scanned > 150, scanned)
check("no unit, script, hook, workflow or suite of the checkout runs a root script or imports a root module by its old name", not callers, callers[:12])

# ---- an argument that is not a command never starts the hub (anchor-hub -h used to start one)
rc, out, err = run([str(ROOT / "bin/stackshot"), "anchor-hub", "-h"], cwd="/")
check("stackshot anchor-hub -h prints its usage and exits 0 (it does not start a hub)", rc == 0 and "stackshot anchor-hub status" in out, (rc, out[:200], err[-300:]))
rc, out, err = run([str(ROOT / "bin/stackshot"), "anchor-hub", "frobnicate"], cwd="/")
check("... and a word that is no command is refused with exit 2", rc == 2 and "unknown command" in err, (rc, out[:200], err[-300:]))

# ---- the project
import tomllib
pp = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
check("pyproject.toml: the entry point stackshot is stackshot.cli:main, and the base install has no dependencies", pp["project"]["scripts"]["stackshot"] == "stackshot.cli:main" and pp["project"]["dependencies"] == [], pp["project"])
check("... the suites' dependencies are the `tests` group, the rest are extras", "tests" in pp["dependency-groups"] and {"server", "anchor-hub", "icons"} <= set(pp["project"]["optional-dependencies"]), pp.get("dependency-groups"))
check("uv.lock is at the root and there is no lock under tests/", (ROOT / "uv.lock").is_file() and not list((ROOT / "tests").glob("*.lock")) and not (ROOT / "tests/uv.lock").exists() and not (ROOT / "tests/pyproject.toml").exists())

# ---- web/server.py is the entry only
def _server_names(tree):
    """The names a module binds to stackshot.web.server (`from stackshot.web import server [as x]`, `x = server`)."""
    al = set()
    for n in ast.walk(tree):
        if isinstance(n, ast.ImportFrom) and n.module == "stackshot.web":
            al |= {a.asname or a.name for a in n.names if a.name == "server"}
    for n in ast.walk(tree):
        if isinstance(n, ast.Assign) and isinstance(n.value, ast.Name) and n.value.id in al:
            al |= {t.id for t in n.targets if isinstance(t, ast.Name)}
    return al
def _server_writes(path):
    """Every form that sets, deletes or patches a name on the server module: `server.x = ...`, `setattr(server, ...)`, `patch.object(server, ...)`, `monkeypatch.setattr(server, ...)`, a `(server, "name", value)` row of a patch list, `owners.get(name, server)` as the owner a patch falls back to."""
    tree = ast.parse(path.read_text(encoding="utf-8")); al = _server_names(tree); hits = []
    if not al:
        return hits
    isal = lambda e: isinstance(e, ast.Name) and e.id in al
    for n in ast.walk(tree):
        if isinstance(n, (ast.Assign, ast.AugAssign, ast.AnnAssign, ast.Delete)):
            for t in (n.targets if isinstance(n, (ast.Assign, ast.Delete)) else [n.target]):
                for u in ast.walk(t):
                    if isinstance(u, ast.Attribute) and isal(u.value) and isinstance(u.ctx, (ast.Store, ast.Del)):
                        hits.append(n.lineno)
        elif isinstance(n, ast.Call) and n.args and isal(n.args[0]) and (getattr(n.func, "attr", getattr(n.func, "id", "")) in ("setattr", "delattr", "object", "setitem")):
            hits.append(n.lineno)
        elif isinstance(n, ast.Call) and getattr(n.func, "attr", "") == "get" and any(isal(x) for x in n.args[1:]):
            hits.append(n.lineno)       # `owners.get(name, server)`: the server module as the owner a patch falls back to
        elif isinstance(n, ast.Tuple) and len(n.elts) >= 3 and isal(n.elts[0]) and isinstance(n.elts[1], ast.Constant) and isinstance(n.elts[1].value, str):
            hits.append(n.lineno)
    return hits
_srv = ROOT / "stackshot/web/server.py"
_srv_lines = len(_srv.read_text(encoding="utf-8").splitlines())
_srv_f401 = [i for i, l in enumerate(_srv.read_text(encoding="utf-8").splitlines(), 1) if "noqa: F401" in l]
_srv_writers = {str(f.relative_to(ROOT)): h for d in ("tests", "tools", "stackshot") for f in sorted((ROOT / d).rglob("*.py")) for h in [_server_writes(f)] if h}
check("web/server.py is the entry only: under 400 lines, no `noqa: F401` re-export in it, and no test, tool or script sets, deletes or patches a name on the server module (the clock chains set `wiring.time`)",
      _srv_lines < 400 and not _srv_f401 and not _srv_writers, (_srv_lines, _srv_f401, _srv_writers))

# ---- one signature for a module's main: main(argv: list[str] | None = None, ...) -> int, started by main() with no argv of its own (None reads sys.argv)
NOT_YET = {"anchors/anchor_hub.py", "anchors/anchor_hub_google_auth.py", "audit/stale_waits.py", "fleet/client.py", "fleet/connectors.py", "fleet/puller.py", "fleet/push.py",
           "health/run.py", "projects/move_pages.py", "projects/pages.py", "projects/projects.py", "tools/board_report.py",
           "tools/drop_renamed_pending.py", "tools/font_slices.py", "tools/refusal_report.py", "tools/rulebook_scan.py", "tools/stamp_phase.py"}
def one_signature(src):
    """None when the module has no main() started under `__main__`, else whether it has the one signature and is started without an argv."""
    tree = ast.parse(src)
    guard = [n for n in tree.body if isinstance(n, ast.If) and "__main__" in ast.unparse(n.test)]
    fn = next((n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "main"), None)
    if not guard or fn is None: return None
    a = fn.args; pos = a.posonlyargs + a.args
    first = bool(pos) and pos[0].arg == "argv" and ast.unparse(pos[0].annotation or ast.Constant(None)).strip("'") == "list[str] | None"
    defaulted = bool(pos) and len(a.defaults) == len(pos) and ast.unparse(a.defaults[0]) == "None"
    bare = not [c for g in guard for c in ast.walk(g) if isinstance(c, ast.Call) and isinstance(c.func, ast.Name) and c.func.id == "main" and (c.args or c.keywords)]
    return first and defaulted and fn.returns is not None and ast.unparse(fn.returns) == "int" and bare

shapes = {p.relative_to(ROOT / "stackshot").as_posix(): one_signature(p.read_text(encoding="utf-8")) for p in (ROOT / "stackshot").rglob("*.py")}
other = sorted(k for k, v in shapes.items() if v is False and k not in NOT_YET)
check("a module's main is main(argv: list[str] | None = None, ...) -> int and __main__ calls it with no argv", not other, other)
stale = sorted(k for k in NOT_YET if shapes.get(k) is not False)
check("... and NOT_YET names only modules that still differ (take a converted or removed one off)", not stale, stale)

# ---- the top-level tools/ need only a checkout; a tool that imports the server or its passes needs an instance and belongs in the package
TOOLS_NOT_YET = {"decision_time_report.py", "freeze.py", "move_item.py"}       # operate a live instance: still to move into stackshot/tools
TOOLS_GATE = {"tool_text.py"}                                                  # a repo gate that loads the server from the checkout to read its tool texts
def instance_imports(src):
    names = []
    for n in ast.walk(ast.parse(src)):
        if isinstance(n, ast.Import): names += [a.name for a in n.names]
        elif isinstance(n, ast.ImportFrom) and n.level == 0 and n.module: names += [n.module] + [f"{n.module}.{a.name}" for a in n.names]
    return any(x.split(".")[:2] in (["stackshot", "service"], ["stackshot", "web"]) for x in names)

importing = {p.name for p in (ROOT / "tools").glob("*.py") if instance_imports(p.read_text(encoding="utf-8"))}
check("no top-level tool imports stackshot.service or stackshot.web, beyond the named ones", not importing - TOOLS_NOT_YET - TOOLS_GATE, sorted(importing - TOOLS_NOT_YET - TOOLS_GATE))
check("... and the named ones still do (take a moved one off)", not (TOOLS_NOT_YET | TOOLS_GATE) - importing, sorted((TOOLS_NOT_YET | TOOLS_GATE) - importing))

print(("ok" if not fails else "FAILED") + f": package layout scenario, {len(ran)} checks" + (f", {len(fails)} failed" if fails else "")); sys.stdout.flush()
sys.exit(1 if fails else 0)
