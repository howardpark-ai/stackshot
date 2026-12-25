"""Scenario test: drawing a page or board.md never touches sys.stdout, which every thread of the server shares.

The home page and the publisher draw in different threads under different locks. A draw that swaps sys.stdout (contextlib.redirect_stdout) can restore out of order against another, and a page or board.md then comes out
empty, cut short or holding the other's text; a plain print() of any other thread lands in the page. Covered: each drawing function (the home page, both board.md writers) and the return of a line to its sender
(retired_recipient) while another thread prints inside it; two draws overlapping in the order that broke them (forced with events, no sleeps); and a check that no module under stackshot/ swaps sys.stdout.
Fixture data in a temporary directory: no live store, no network, no server.

    tests/run-suite draw_stdout        → exit 0 / 1"""
import ast, contextlib, datetime, io, json, logging, os, pathlib, re, sys, threading

SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _scratch, _instance
sys.path.insert(0, STACK)
tmp = _scratch.mkdtemp(prefix="drawstdout-"); T = pathlib.Path(tmp)
toml = _instance.apply(_instance.base_toml())
toml = toml.replace('session_links = "~/.local/state/salamander/fleet"', 'session_links = ""', 1); assert 'session_links = ""' in toml
for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"),
                 ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"), ("project_touch", f"{tmp}/touch"), ("rules", f"{tmp}/RULES.md"), ("timezone", "Asia/Seoul")):
    toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
toml = _instance.set_person(toml)
(T / "stackshot.toml").write_text(toml, encoding="utf-8")
os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off", STACKSHOT_FLEET_DIR=f"{tmp}/fleet", ANCHOR_PUSH_SOURCE="msg"); os.environ.pop("STACKSHOT_URL", None)
for d in ("store/a", "fleet/a", "state/site", "brain/projects", "secrets", "touch"): (T / d).mkdir(parents=True)
NOW = datetime.datetime(2026, 12, 30, 10, 0, tzinfo=datetime.timezone(datetime.timedelta(hours=9)))
S1 = "00000000-0000-4000-8000-000000000001"
(T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "testbox", "claude": "1.0.0"}))
(T / "fleet/a/sessions.json").write_text(json.dumps({S1: {"name": "team-back", "machine": "a", "seen": NOW.timestamp(), "url": ""}}))
(T / "store/projects.json").write_text(json.dumps({"pages": {"projects/hmp": {"title": "Hmp", "name": "Hmp", "org": "home", "tags": [], "type": "project", "session": "team-back", "status": "active",
    "board": [], "board_open": 0, "agents": {"team-back": "builds"}}}}))
(T / "brain/projects/hmp.md").write_text("---\ntitle: Hmp\n---\n\n# Hmp\n")
(T / "store/next-id").write_text("900")
for i, status in ((1, "open"), (2, "open"), (3, "completed")):
    at = NOW.timestamp() - 86400
    (T / f"store/a/{i}.json").write_text(json.dumps({"id": str(i), "subject": f"Fixture item {i}", "description": "A fixture item.", "status": status, "updated": at, "state_updated": at, "confirmed": at,
                                                    "metadata": {"owner": S1, "next": "team-back: do the thing", "project": "projects/hmp", **({"outcome": "done", "reason": "finished"} if status == "completed" else {})}}))

logging.disable(logging.INFO)
from stackshot.fleet import front_door, push
from stackshot.fleet import retired_recipient as rr
from stackshot.web import render as text
from stackshot.web.ui import render as pages

fails, ran = [], []


def check(name, cond, got=None):
    ran.append(name)
    if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:600]}" if got is not None else ""))


def hooked(obj, attr, inside):
    """`obj.attr` runs `inside()` once, then answers as before: the way into the middle of a draw. Returns the undo."""
    real, done = getattr(obj, attr), []
    def fn(*a, **k):
        if not done:
            done.append(1); inside()
        return real(*a, **k)
    setattr(obj, attr, fn)
    return lambda: setattr(obj, attr, real)


def bystander():
    t = threading.Thread(target=lambda: print("BYSTANDER")); t.start(); t.join()


@contextlib.contextmanager
def watched_stdout():
    """sys.stdout is a buffer of the test's own for a block; whatever the code under test did to it, it is put back."""
    saved, out = sys.stdout, io.StringIO()
    sys.stdout = out
    try:
        yield out
    finally:
        sys.stdout = saved


ui_board = pages.Board(str(T / "store"), now=NOW)
text_board = text.Board(str(T / "store"), now=NOW)
# (name, board, draw, the method called in the middle of the draw)
DRAWS = [("the home page", ui_board, ui_board.html, "page_header"),
         ("board.md (web/render.py)", text_board, text_board.markdown, "phase_counts"),
         ("board.md (ui/render_brief.py)", ui_board, ui_board.markdown, "phase_counts")]
BASE = {name: draw() for name, _b, draw, _h in DRAWS}
check("setup: each draw gives a whole page", BASE["the home page"].endswith("</body></html>\n") and all(BASE[n].startswith("# ") and "## Completed" in BASE[n] for n in BASE if n != "the home page"), {n: len(v) for n, v in BASE.items()})

# ---- 1. another thread prints while a draw is under way: its line goes to standard output, not into the page
for name, board, draw, hook in DRAWS:
    undo = hooked(board, hook, bystander)
    with watched_stdout() as out:
        got = draw()
    undo()
    check(f"{name}: another thread's print() stays out of the page", got == BASE[name], re.findall(r".*BYSTANDER.*", got))
    check(f"{name}: …and reaches standard output", out.getvalue() == "BYSTANDER\n", out.getvalue())

# ---- 2. two draws overlap: the first is inside, the second enters, the first finishes, then the second
def overlap(a, b):
    in_a, in_b, go_a, go_b, got = threading.Event(), threading.Event(), threading.Event(), threading.Event(), {}
    def pause(entered, go):
        def inside():
            entered.set(); go.wait(60)
        return inside
    undo = [hooked(a[1], a[3], pause(in_a, go_a)), hooked(b[1], b[3], pause(in_b, go_b))]
    ta = threading.Thread(target=lambda: got.__setitem__("a", a[2]())); tb = threading.Thread(target=lambda: got.__setitem__("b", b[2]()))
    with watched_stdout() as out:
        ta.start(); entered = in_a.wait(60)
        tb.start(); entered = in_b.wait(60) and entered
        go_a.set(); ta.join(60)
        go_b.set(); tb.join(60)
        left = sys.stdout
    for u in undo: u()
    return entered, got.get("a"), got.get("b"), left is out, out.getvalue()


for a, b in ((DRAWS[0], DRAWS[1]), (DRAWS[1], DRAWS[0]), (DRAWS[0], DRAWS[2])):
    entered, got_a, got_b, restored, stray = overlap(a, b)
    what = f"{a[0]} overlapped by {b[0]}"
    check(f"{what}: both draws were under way at once", entered)
    check(f"{what}: the first is whole", got_a == BASE[a[0]], (len(got_a or ""), len(BASE[a[0]])))
    check(f"{what}: the second is whole", got_b == BASE[b[0]], (len(got_b or ""), len(BASE[b[0]])))
    check(f"{what}: standard output is what it was, with nothing on it", restored and stray == "", (restored, stray[:200]))

# ---- 3. a line returned to its sender (retired_recipient): no swap either, and only the delivery's outcome line is left unsaid
real = rr.gone_why, rr.project_of_name, rr._sender_session, front_door.is_door_back, push.resolve, push.send, push.inbox_serves
push.SRC, push.Q = "msg", str(T / "queue")
rr.gone_why = lambda *a, **k: "retired in the test"
rr.project_of_name = lambda *a, **k: ""
rr._sender_session = lambda *a, **k: "home-beta"
front_door.is_door_back = lambda name: False
sent = []
push.resolve = lambda name: "/sock/" + name
push.send = lambda sock, line: (bystander(), sent.append(sock), True)[-1]
push.inbox_serves = lambda name: False
try:
    with watched_stdout() as out:
        res = rr.handle("zz-gone", "hello", "home-beta", deliver=getattr(push, "deliver_quietly", push.deliver), view=(None, {}), log_to=T / "returned.jsonl")
finally:
    rr.gone_why, rr.project_of_name, rr._sender_session, front_door.is_door_back, push.resolve, push.send, push.inbox_serves = real
check("a returned line is delivered to its sender", res is not None and res.action == "returned" and sent == ["/sock/home-beta"], (res, sent))
check("…another thread's print during the delivery reaches standard output, and the delivery adds no line of its own", out.getvalue() == "BYSTANDER\n", out.getvalue())

# ---- 4. no module under stackshot/ swaps sys.stdout
RUNS_ALONE = {
    "stackshot/tools/standby_copy.py": "a one-shot command line tool that writes a tar stream on standard output, so it sends stray prints to stderr; no server imports its main()",
    "stackshot/core/personal_job.py": "no_addresses() takes addresses out of all that the one-shot `stackshot personal-boards` command writes to its journal; only cli.py imports the module, and no server calls it",
}


def swaps(source):
    """The lines of `source` that swap the process's standard output: redirect_stdout, or an assignment to sys.stdout / sys.__stdout__ (setattr included)."""
    tree = ast.parse(source)
    sysnames = {a.asname or a.name for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names if a.name == "sys"}
    def is_stdout(t):
        return isinstance(t, ast.Attribute) and t.attr in ("stdout", "__stdout__") and isinstance(t.value, ast.Name) and t.value.id in sysnames
    out = set()
    for n in ast.walk(tree):
        if (isinstance(n, ast.alias) and n.name == "redirect_stdout") or (isinstance(n, ast.Attribute) and n.attr == "redirect_stdout") or (isinstance(n, ast.Name) and n.id == "redirect_stdout"):
            out.add(n.lineno)
        elif isinstance(n, (ast.Attribute, ast.Name)) and isinstance(n.ctx, ast.Store) and is_stdout(n):
            out.add(n.lineno)
        elif isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id == "setattr" and len(n.args) > 1 and isinstance(n.args[0], ast.Name) and n.args[0].id in sysnames \
                and isinstance(n.args[1], ast.Constant) and n.args[1].value in ("stdout", "__stdout__"):
            out.add(n.lineno)
    return sorted(out)


for sample in ("from contextlib import redirect_stdout", "import contextlib\nwith contextlib.redirect_stdout(b): pass", "import sys\nsys.stdout = b",
               "import sys as _s\nold, _s.stdout = _s.stdout, b", "import sys\nsetattr(sys, 'stdout', b)"):
    check(f"the check refuses {sample!r}", swaps(sample) != [])
check("…and passes writing to it", swaps("import sys\nsys.stdout.write('x')\nprint('y', file=sys.stdout)\nb = sys.stdout") == [])
found = {p.relative_to(STACK).as_posix(): lines for p in sorted(pathlib.Path(STACK, "stackshot").rglob("*.py")) if (lines := swaps(p.read_text(encoding="utf-8")))}
check("no server module swaps sys.stdout (every thread shares it: write to a buffer with print(…, file=buf); a tool that runs alone is listed in RUNS_ALONE with its reason)",
      not {f: l for f, l in found.items() if f not in RUNS_ALONE}, {f: l for f, l in found.items() if f not in RUNS_ALONE})
check("every file listed in RUNS_ALONE still needs its line", set(RUNS_ALONE) <= set(found), sorted(set(RUNS_ALONE) - set(found)))

print(f"draw_stdout: {len(ran) - len(fails)}/{len(ran)} checks passed")
sys.exit(1 if fails else 0)
