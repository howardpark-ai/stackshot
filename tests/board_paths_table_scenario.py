"""Guard test: docs/board-paths.md is the one table of the code paths that run for every board and the paths that are the main board's only, and the code keeps to it.

A path that reads the main board only skips a board made later, and nothing says so. The table (docs/board-paths.md) gives each path a scope, `per-board` or `main-only`, and a reason. This test reads that table and checks:
  * every `per-board` row has a probe here, and the probe, run over a temporary config with the main board, `beta`, `gamma` and a board added last (`fresh`), names every board; run again with the board list cut to the main
    board (the broken variant: a path that enumerates the main board only), the probe must NOT name the fresh board, so a probe that cannot fail is caught;
  * every `main-only` row has a reason of more than a few words;
  * every code file that reads the board list (it imports core/boards.py) or renders per-board units (install.sh), and every file of units/, is named by some row, and every file a row names exists: a new path cannot go in
    without choosing its scope;
  * the files a probe cannot call cheaply (a function that does much more than list the boards) still call the board list: the call is looked for in the file's text.
The fixture is a scratch folder (config, home, stores, states and boards folder); no real home, token or board is read, and it is removed when the run ends.

    tests/run-suite board_paths_table   -> exit 0 / 1"""
import argparse, importlib.util, json, os, pathlib, re, sys, time

SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
sys.path.insert(0, SCR); sys.path.insert(0, STACK)
import _scratch
T = pathlib.Path(_scratch.mkdtemp(prefix="boardpaths-"))      # locked while it runs, removed when the run ends (pass or fail)
fails = []; ran = []


def check(name, cond, got=None):
    ran.append(name)
    if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:700]}" if got is not None else ""))


# ---------------------------------------------------------------- the fixture: a main board and three more, the last one added after the others
BD = T / "boards"
(T / "home").mkdir()
os.environ.update(HOME=str(T / "home"), XDG_CONFIG_HOME=str(T / "home/.config"), STACKSHOT_CONFIG=str(T / "main/stackshot.toml"))
for k in ("STACKSHOT_READ_ONLY", "STACKSHOT_AUDIT_REGISTRY", "STACKSHOT_RESUME_BOARD"): os.environ.pop(k, None)


def make_board(root, extra="", puller=False):
    (root / "store").mkdir(parents=True); (root / "state").mkdir()
    (root / "stackshot.toml").write_text(f'[paths]\nstore = "{root}/store"\nstate = "{root}/state"\n{extra}')
    if puller:
        (root / "puller").mkdir(); (root / "puller/stackshot.toml").write_text('[client]\nurl = "http://127.0.0.1:1/mcp"\n')
    now = time.time()
    (root / "state/roles-own.json").write_text(json.dumps({"sessions": {f"agent-{root.name}": {"role": "worker"}}}))
    (root / "state/projects-own.json").write_text(json.dumps({"projects": {f"p-{root.name}": {"id": f"id-{root.name}", "key": f"k-{root.name}"}}}))
    os.utime(root / "state/roles-own.json", (now, now)); os.utime(root / "state/projects-own.json", (now, now))


make_board(T / "main", f'secrets = "{T}/secrets"\nrepo = "{T}/repo"\nbrain = "{T}/brain"\nproject_touch = "{T}/touch"\n\n[board_create]\nboards_dir = "{BD}"\n')
for n in ("beta", "gamma"): make_board(BD / n, puller=True)
make_board(BD / "fresh", puller=True)          # the board made after the others: no path may need a change of code to cover it
OTHERS = {"beta", "gamma", "fresh"}

from stackshot.core import boards as _boards, personal_boards
from stackshot.audit import all_boards, brain_marks, red_minutes
from stackshot.health import all_boards as health_boards
from stackshot.audit import stale_waits_boards as stale_boards
from stackshot.tools import unit_freshness, memo_files_clean
from stackshot.fleet import client
from stackshot.projects import projects as _projects


def _load_reboot():
    spec = importlib.util.spec_from_file_location("reboot_queue", os.path.join(STACK, "reboot-hooks/reboot-queue.py"))
    m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m); return m


def _hub_core():
    from stackshot.anchors.anchorhub import core
    return core


def _leftover():
    from stackshot.tools import board_leftover_report
    return board_leftover_report


def p_listing(): return {b.name for b in _boards.listing()[0] if not b.main}


def p_listing_client(): return {b.name for b in _boards.listing(client_only=True)[0] if not b.main}


def p_readable_in():
    found, _ = _boards.readable_in(_boards.boards_dir_of({"board_create": {"boards_dir": str(BD)}}))
    return {b.name for b in found}


def p_hub():
    core = _hub_core()
    try: core.load_board_routes()
    except Exception as e: print(f"  (hub: {e.__class__.__name__}: {str(e)[:200]})")
    return set(core._BOARDS) - {"main"}


def p_projects():
    got = {e["id"][3:] for e in _boards.other_projects()}
    held = {n for n in OTHERS if _boards.live_holder([f"k-{n}"])}
    return got & held


def p_page_clear():
    """The owed lists a clear rewrites, each named by the board folder it sits in."""
    from stackshot.projects import pages
    return {pathlib.Path(owed).parent.parent.name for owed, _lock in pages._owed_lists()[0]} & OTHERS


def p_decision():
    """The count over every board, each board's own run stood in for."""
    spec = importlib.util.spec_from_file_location("decision_time_report", os.path.join(STACK, "tools/decision_time_report.py"))
    m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
    m.board_run = lambda args, config, own: {"items": [], "open": [], "left_out": [], "unreadable_open": [], "board": pathlib.Path(config).parent.name if config else ""}
    return {b["board"] for b in m.all_boards(argparse.Namespace(days=14), "", time.time())["boards"]} & (OTHERS | {"main"})


def p_green_anchors():
    """Each board anchors a pull request of its own; the pass's read must hold every one."""
    from stackshot.anchors import anchors as _anc
    urls = {n: f"https://github.com/acme/widget/pull/{i}" for i, n in enumerate(sorted(OTHERS), 1)}
    files = [BD / n / "store/anchors.json" for n in urls]
    try:
        for f, url in zip(files, urls.values()):
            f.write_text(json.dumps({"s1": [{"url": url}]}))
        got = _anc.other_boards_anchors()
        return {n for n, url in urls.items() if _anc.anchor_id(url) in got}
    finally:
        for f in files: f.unlink(missing_ok=True)


def p_agent_names():
    """Each board in turn holds a name a new board `probe` would take; the refusal names that board."""
    from stackshot.core import board_create
    got = set()
    for n in OTHERS:
        record = BD / n / "store/project-record.json"
        record.write_text(json.dumps({"schema": 1, "board": {"front": "probe-cos"}}))
        try:
            board_create._check_agent_names("probe", T / "none")
        except board_create.CreateError as e:
            if repr(n) in str(e): got.add(n)
        finally:
            record.unlink()
    return got


def p_sender_proof():
    """Each board in turn declares itself personal; the check of a message must see it."""
    from stackshot.service import sender_proof
    got = set()
    for n in OTHERS:
        conf = BD / n / "stackshot.toml"
        was = conf.read_text()
        conf.write_text(was + '[board]\nkind = "personal"\n')
        try:
            if sender_proof._a_board_may_be_personal(): got.add(n)
        finally:
            conf.write_text(was)
    return got


PROBES = {      # row id -> function returning the names of the other boards the path covers
    "client-boards-read": p_listing,
    "audit-tick": lambda: {n for n, _c, _t in all_boards.run(dry=True)} - {"main"},
    "health-tick": lambda: {n for n, _c, _t in health_boards.run(dry=True)} - {"main"},
    "stale-waits-tick": lambda: {n for n, _c, _t in stale_boards.run(dry=True)} - {"main"},
    "audit-scans": lambda: {n for n, _s, _c, _t in all_boards.after_scans(dry=True)} - {"main"},
    "minute-runner": lambda: {b for b, k, _u, _c in _boards.board_units()[0] if k == "minute"},
    "puller-unit": lambda: {b for b, k, _u, _c in _boards.board_units()[0] if k == "puller"},
    "unit-freshness": lambda: {b for b, k, _u in unit_freshness.real_expected("unit", False) if k == "minute"},
    "reboot-release": lambda: {b.name for b in _load_reboot().other_boards()[0]},
    "client-inbox": lambda: {n for n, _b in client._every_board()} - {client._boards()[0]},
    "client-released": p_listing_client,
    "crossing-report": p_listing,
    "sender-proof": p_sender_proof,
    "anchors-hub": p_hub,
    "green-tick-anchors": p_green_anchors,
    "roles-roster": lambda: set(_boards.other_roles_by_board()) - {"main"},
    "projects-other": p_projects,
    "autospawn-load": p_listing,
    "job-alert": p_listing,
    "board-check": p_readable_in,
    "board-agent-names": p_agent_names,
    "bare-board-id-report": p_listing,
    "registry-agents-backfill": p_listing,
    "board-leftover-report": lambda: {r["board"] for r in _leftover().read()["stage1"]["boards"]} - {"main"},
    "memo-files-clean": lambda: {n for n, _c, _t in memo_files_clean.run(False, plan=True)} - {"main"},
    "strip-page-agents": p_listing,
    "project-verbs": p_listing,
    "slack-channel-dryrun": p_listing,
    "translation-names-report": p_listing,
    "board-personal": lambda: {n for n, _k in personal_boards.kinds_in(str(BD))},
    "decision-time": p_decision,
    "page-debt-clear": p_page_clear,
    "brain-mark": lambda: set(brain_marks._kinds()[0]) - {_boards.MAIN},
    "audit-red-minutes": lambda: set(red_minutes.view(0.0)["boards"]) - {_boards.main_name() or _boards.MAIN},
}
STATIC = {      # row id -> [(file, text it must hold)]: the call the probe stands for in a function that does much more than list the boards
    "decision-time": [("tools/decision_time_report.py", "boards.listing()")],
    "crossing-report": [("stackshot/tools/crossing_report.py", "_boards.listing()")],
    "client-boards-read": [("stackshot/service/outside_reads.py", "_boards.listing()")],
    "minute-runner": [("install.sh", "boards.board_units()")],
    "client-released": [("stackshot/fleet/client.py", "listing(client_only=True)")],
    "green-tick-anchors": [("stackshot/anchors/anchors.py", "_boards.listing()")],
    "autospawn-load": [("stackshot/service/autospawn.py", "_boards.listing()")],
    "job-alert": [("stackshot/service/job_alert.py", "_boards.listing()")],
    "board-check": [("stackshot/tools/board_check.py", "_boards.readable_in(")],
    "board-agent-names": [("stackshot/core/board_create.py", "boards.listing()")],
    "bare-board-id-report": [("stackshot/tools/bare_board_id_report.py", "_boards.listing()")],
    "registry-agents-backfill": [("stackshot/tools/registry_agents_backfill.py", "_boards.listing()"), ("stackshot/registry/agents.py", "_boards.listing()")],
    "board-leftover-report": [("stackshot/tools/board_leftover_report.py", "_boards.listing()")],
    "unit-freshness": [("stackshot/tools/unit_freshness.py", "_boards.board_units()")],
    "strip-page-agents": [("stackshot/tools/strip_page_agents.py", "_boards.listing()"), ("stackshot/tools/strip_page_agents.py", "_boards.other_roles(")],
    "slack-channel-dryrun": [("stackshot/tools/slack_channel_dryrun.py", "_boards.listing()")],
    "translation-names-report": [("stackshot/tools/translation_names_report.py", "_boards.listing()")],
    "board-personal": [("stackshot/core/personal_boards.py", "_boards.readable_in("), ("stackshot/registry/store.py", "_pb.kinds_in("), ("stackshot/registry/reader.py", "_pb.kinds_in("),
                       ("stackshot/web/routes/member_menu.py", "_personal.kinds_in("), ("stackshot/tools/registry_boards_backfill.py", "config_kinds(")],
}


def probe(rid):
    try: return PROBES[rid]()
    except Exception as e: return f"{e.__class__.__name__}: {str(e)[:200]}"


# ---------------------------------------------------------------- the table
doc = (pathlib.Path(STACK) / "docs/board-paths.md").read_text(encoding="utf-8")
rows = []
for ln in doc.splitlines():
    if ln.startswith("| `"):
        cells = [c.strip() for c in ln.strip().strip("|").split(" | ")]
        if len(cells) == 5: rows.append({"id": cells[0].strip("`"), "path": cells[1], "scope": cells[2], "code": re.findall(r"`([^`]+)`", cells[3]), "why": cells[4]})
check("the table has rows", len(rows) >= 20, len(rows))
ids = [r["id"] for r in rows]
check("a row id is used once", len(ids) == len(set(ids)), [i for i in ids if ids.count(i) > 1])
check("every row has a known scope", all(r["scope"] in ("per-board", "main-only") for r in rows), [r["id"] for r in rows if r["scope"] not in ("per-board", "main-only")])
check("every row names code and gives a reason of more than a few words", all(r["code"] and len(r["why"].split()) >= 6 for r in rows), [r["id"] for r in rows if not r["code"] or len(r["why"].split()) < 6])
check("every file or folder a row names exists", all(os.path.exists(os.path.join(STACK, f)) for r in rows for f in r["code"]), [f for r in rows for f in r["code"] if not os.path.exists(os.path.join(STACK, f))])
per = [r["id"] for r in rows if r["scope"] == "per-board"]
check("every per-board row has a probe (add one, or mark the row main-only with its reason)", set(per) <= set(PROBES), sorted(set(per) - set(PROBES)))
check("every probe belongs to a per-board row", set(PROBES) <= set(per), sorted(set(PROBES) - set(per)))
check("the main-only rows are not probed", not [r["id"] for r in rows if r["scope"] == "main-only" and r["id"] in PROBES])

# ---------------------------------------------------------------- the code: a path with no row fails
named = {f for r in rows for f in r["code"]}


def covered(path):
    return any(path == n or (n.endswith("/") and path.startswith(n)) for n in named)


IMPORT = re.compile(r"(core import (?:[a-z_]+, )*boards\b|core\.boards\b|^\s*import boards\b)", re.M)
SKIP = {".git", "tests", ".claude", "node_modules", "__pycache__", ".venv", "docs"}
readers = []
for root in ("stackshot", "reboot-hooks", "client", "bin", "tools"):
    for dp, dns, fns in os.walk(os.path.join(STACK, root)):
        dns[:] = [d for d in dns if d not in SKIP]
        for fn in fns:
            p = os.path.join(dp, fn)
            rel = os.path.relpath(p, STACK)
            if rel == "stackshot/core/boards.py" or not (fn.endswith(".py") or "." not in fn): continue
            try: text = open(p, encoding="utf-8").read()
            except (OSError, UnicodeDecodeError): continue
            if IMPORT.search(text): readers.append(rel)
for sh in ("install.sh", "deploy.sh", "release.sh"):
    if re.search(r"boards\.(listing|board_units|readable_in)\(", open(os.path.join(STACK, sh), encoding="utf-8").read()): readers.append(sh)
check("the scan finds the known readers of the board list", {"stackshot/audit/all_boards.py", "reboot-hooks/reboot-queue.py", "install.sh"} <= set(readers), readers)
check("every file that reads the board list is named by a row (add the row, scoped, with its reason)", all(covered(f) for f in readers), [f for f in readers if not covered(f)])
units = sorted(f"units/{f}" for f in os.listdir(os.path.join(STACK, "units")) if f.endswith(".in"))
check("every file of units/ is named by a row", all(covered(f) for f in units), [f for f in units if not covered(f)])
check("the scan notices a new reader and a new unit", not covered("stackshot/new_path.py") and not covered("units/stackshot-new.service.in"))
for rid, pairs in STATIC.items():
    for f, tok in pairs:
        check(f"{rid}: {f} still calls the board list ({tok})", tok in open(os.path.join(STACK, f), encoding="utf-8").read())

# ---------------------------------------------------------------- the probes: the real paths over the fixture, then over the broken variant
for rid in per:
    if rid not in PROBES: continue
    got = probe(rid)
    check(f"{rid}: covers beta, gamma and the board added last", isinstance(got, set) and OTHERS <= got, got)

real_listing, real_readable = _boards.listing, _boards.readable_in
_boards.listing = lambda client_only=False: ([_boards.main_board()], [])       # the broken variant: a path that enumerates the main board only
_boards.readable_in = lambda folder, client_only=False: ([], [])
try:
    for rid in per:
        if rid not in PROBES: continue
        got = probe(rid)
        check(f"{rid}: a main-only enumeration is noticed (the fresh board is missing)", isinstance(got, set) and "fresh" not in got, got)
finally:
    _boards.listing, _boards.readable_in = real_listing, real_readable

print(f"{len(ran) - len(fails)}/{len(ran)} checks passed")
sys.exit(1 if fails else 0)
