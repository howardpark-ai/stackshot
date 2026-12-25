"""Scenario test: the server draws / and /open once by itself when it starts answering, so the first reader does not pay for a new process. Fixture data in a temporary directory, no server, no network.

    tests/run-suite first_draw        → exit 0 / 1"""
import contextlib, io, inspect, json, os, re, sys, pathlib, logging, time
SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _scratch, _instance
tmp = _scratch.mkdtemp(prefix="firstdraw-"); T = pathlib.Path(tmp)
toml = _instance.apply(_instance.base_toml())
toml = toml.replace('session_links = "~/.local/state/salamander/fleet"', 'session_links = ""', 1)
for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"),
                 ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"), ("project_touch", f"{tmp}/touch"), ("rules", f"{tmp}/RULES.md")):
    toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
(T / "stackshot.toml").write_text(toml, encoding="utf-8")
os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off", STACKSHOT_FLEET_DIR=f"{tmp}/fleet"); os.environ.pop("STACKSHOT_URL", None)
for d in ("store/a", "fleet/a", "state", "brain/projects"): (T / d).mkdir(parents=True)
(T / "store/projects.json").write_text(json.dumps({"pages": {}})); (T / "store/anchors.json").write_text("{}")
now = time.time()
(T / "store/a/1.json").write_text(json.dumps({"id": "1", "subject": "goal number 1", "description": "- a fact", "status": "open", "updated": now, "created": now,
                                              "metadata": {"project": "projects/alpha"}}))

sys.path.insert(0, STACK); logging.disable(logging.INFO)
from stackshot.web import server
from stackshot.web.board_home import _board_home_slot
from stackshot.web.routes import board_pages
from stackshot.web.ui import render as ui_render

fails = []; ran = []


def check(name, cond, got=None):
    ran.append(name)
    if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:700]}" if got is not None else ""))


def said(fn):
    """What `fn` wrote to standard error."""
    with contextlib.redirect_stderr(io.StringIO()) as err:
        fn()
    return err.getvalue()


check("the server's start runs the first draw once it answers, not before", "AFTER_START.append(_board_pages.first_draw)" in inspect.getsource(server._start_background))

slot = _board_home_slot()
real_html, real_open = ui_render.Board.html, ui_render.Board.open_html
drew = []
ui_render.Board.html = lambda self, *a, **k: (drew.append("/"), real_html(self, *a, **k))[1]
ui_render.Board.open_html = lambda self, *a, **k: (drew.append("/open"), real_open(self, *a, **k))[1]
line = said(board_pages._first_draw)
check("it draws / and /open", drew == ["/", "/open"], drew)
check("it says so in one line", line.count("\n") == 1 and line.startswith("first draw: home and /open drawn"), line)
page = board_pages._board_home()
check("a / asked next takes the copy it drew", "goal number 1" in (page or "") and drew == ["/", "/open"], drew)


def broken(self, *a, **k):
    raise OSError("made-up fault")


slot.update(html=None, at=0.0, failed=0.0)
ui_render.Board.html = broken
line = said(board_pages._first_draw)
check("a home that cannot be drawn is logged and raises nothing", "made-up fault" in line and "first draw: home not drawn" in line, line)
ui_render.Board.html = real_html
check("and starts no back-off: the next / draws", "goal number 1" in (board_pages._board_home() or ""), slot["failed"])

ui_render.Board.open_html = broken
line = said(board_pages._first_draw)
check("an /open that cannot be drawn is one line and raises nothing", line == "first draw: failed: OSError: made-up fault\n", line)

print(f"{len(ran) - len(fails)}/{len(ran)} checks passed")
sys.exit(1 if fails else 0)
