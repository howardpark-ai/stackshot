"""Scenario test for `stackshot board check` (stackshot/tools/board_check.py, cli.py cmd_board_check; docs/front-door.md, *Checking a board*). Offline and hermetic: a board config
built from the shipped template in a scratch folder, unit files in a scratch folder, a stub HTTP server on loopback for the route probe.

Covers:
  * a board that is still the template's (what `board-create` writes): the check fails with one line for each missing piece, each naming its config key or unit and a fix, the four
    live probes are printed `SKIP (needs a live board)`, and the exit status is 1;
  * the same board hand-completed: every piece set, files and units made: no FAIL line, the SKIP lines stay, exit 0;
  * a piece undone at a time from the complete board (a locale folder that is missing, an unwritable canvas, a unit of another config, no token, no .git in the pages) fails with that piece alone;
  * the route probe against a stub: a 200 with a machine passes; a 302, a 404, a 401 and a closed port each fail with their reason;
  * the heartbeat count (sessions that are not gone) and the CLI's exit codes (board by name, by path, and a board that is not there: 2).

    tests/run-suite board_wiring        -> exit 0 / 1"""
import contextlib, http.server, io, json, os, pathlib, re, shutil, sys, threading

SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
sys.path.insert(0, SCR); sys.path.insert(0, STACK)
import _scratch, _instance

tmp = _scratch.mkdtemp(prefix="boardcheck-"); T = pathlib.Path(tmp)
HOME = T / "home"; HOME.mkdir()
os.environ["HOME"] = str(HOME)
for k in ("STACKSHOT_CONFIG", "BOARD_MCP_CONFIG"): os.environ.pop(k, None)

from stackshot import cli
from stackshot.tools import board_check as chk

fails, ran = [], []


def check(name, cond, got=None):
    ran.append(name)
    if not cond:
        fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:600]}" if got is not None else ""), flush=True)


BOARD = HOME / ".config" / "stackshot" / "boards" / "demo-board"
DATA, STATE, SECRETS = BOARD / "data", BOARD / "state", BOARD / "secrets"
UNITS = T / "units"; UNITS.mkdir()
CONFIG = BOARD / "stackshot.toml"


def template_board() -> str:
    """What board-create writes: the template with this board's paths and nothing else changed."""
    t = _instance.base_toml()
    for key, val in (("repo", DATA), ("store", DATA / "board-data"), ("markdown", DATA / "board.md"), ("brain", DATA / "pages"), ("fleet_names", DATA / "session-names.tsv"),
                     ("state", STATE), ("secrets", SECRETS)):
        t = cli.patch(t, "paths", key, cli.toml_str(str(val)))
    return t


def add_after_header(text: str, section: str, line: str) -> str:
    out, n = re.subn(rf"(?m)^(\[{re.escape(section)}\][^\n]*)$", lambda m: m.group(1) + "\n" + line, text, count=1)
    assert n == 1, section
    return out


def complete(t: str) -> str:
    t = add_after_header(t, "ui", f'locale_dir = {cli.toml_str(str(BOARD / "locales"))}')
    t = add_after_header(t, "agents_box", 'ssh = "host-a"')
    for sec, key, val in (("audit", "enabled", "true"), ("audit", "agent", '"demo-audit"'), ("audit", "builder", '"demo-builder"'), ("audit", "project", '"ops/demo-board"'),
                          ("anchor_hub", "enabled", "true"), ("anchor_hub", "hook_url", '"https://hooks.demo-board.example"'),
                          ("router", "command", '["salamander", "lane", "exec", "demo-lane", "--", "claude"]'), ("canvas", "write", "true")):
        t = cli.patch(t, sec, key, val)
    return t


def make_files():
    (BOARD / "locales").mkdir(parents=True, exist_ok=True); (BOARD / "locales" / "ko.json").write_text("{}")
    DATA.mkdir(parents=True, exist_ok=True); (DATA / "session-names.tsv").write_text("host-a\tdemo\ta\n")
    (DATA / "pages" / ".git").mkdir(parents=True, exist_ok=True); (DATA / "pages" / "projects").mkdir(exist_ok=True); (DATA / "pages" / "projects" / "x.md").write_text("# x\n")
    (STATE / "inbox").mkdir(parents=True, exist_ok=True); (STATE / "canvas").mkdir(exist_ok=True); (STATE / "canvas" / "1").write_text("c")
    SECRETS.mkdir(parents=True, exist_ok=True); (SECRETS / "clients.json").write_text(json.dumps({"host-a": {"sha256": "x"}}))
    (SECRETS / "client-tokens").mkdir(exist_ok=True); (SECRETS / "client-tokens" / "host-a.token").write_text("tok-demo\n")


def write_units(config=CONFIG):
    shutil.rmtree(UNITS); UNITS.mkdir()
    for name, exe in (("stackshot-board-demo-board-minute.service", "stackshot minute"), ("stackshot-board-demo-board-audit.service", "stackshot audit cue scheduled"),
                      ("stackshot-board-demo-board-hub.service", "stackshot anchor-hub")):
        (UNITS / name).write_text(f"[Service]\nEnvironment=STACKSHOT_CONFIG={config}\nExecStart=/usr/bin/uv run --project /x --locked {exe}\n")


def run_check(live=False):
    return chk.check(CONFIG, live, UNITS)


def run_cli(*args):
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        rc = cli.main(["board", "check", *args, "--unit-dir", str(UNITS)])
    return rc, buf.getvalue()


# ---- 1. the template's board
BOARD.mkdir(parents=True); CONFIG.write_text(template_board(), encoding="utf-8")
DATA.mkdir(parents=True)
bad, skips = run_check()
text = "\n".join(bad)
for piece in ("[ui] locale_dir", "[paths] fleet_names", "[audit] agent", "[audit] builder", "[audit] project", "[audit] enabled", "[router] command", "[agents_box] ssh", "[anchor_hub] enabled",
              "[anchor_hub] hook_url", "unit: minute", "unit: audit", "unit: anchor-hub", "token", "inbox", "[paths] brain"):
    check(f"template board names {piece}", any(l.startswith(f"FAIL {piece}:") and ". Fix: " in l for l in bad), text)
check("no canvas line while there are no canvases", not any("[canvas]" in l for l in bad), text)
check("one line per piece, none doubled", len(bad) == len(set(bad)) and len(bad) == 16, len(bad))
check("four live probes are skipped by name", len(skips) == 4 and all(s.startswith("SKIP (needs a live board): ") for s in skips), skips)
rc, out = run_cli("demo-board")
check("template board exits 1 by name", rc == 1 and "16 piece(s) missing" in out, out[-300:])
check("the plain output never holds a token", "tok-demo" not in out)

# ---- 2. hand-completed
make_files(); write_units()
CONFIG.write_text(complete(template_board()), encoding="utf-8")
bad, skips = run_check()
check("a hand-completed board has no FAIL line", bad == [], bad)
rc, out = run_cli(str(CONFIG))
check("a hand-completed board exits 0 by path and says what it skipped", rc == 0 and "complete" in out and "4 probe(s) skipped" in out, out[-300:])

# ---- 3. one piece undone at a time
def only(label, undo, want):
    base = CONFIG.read_text()
    undo()
    got, _ = run_check()
    check(f"undone: {label} fails with that piece alone", len(got) == 1 and got[0].startswith(f"FAIL {want}:"), got)
    CONFIG.write_text(base); make_files(); write_units()

only("locale folder missing", lambda: shutil.rmtree(BOARD / "locales"), "[ui] locale_dir")
only("canvas write off with canvases", lambda: CONFIG.write_text(cli.patch(CONFIG.read_text(), "canvas", "write", "false")), "[canvas] write")
only("no token", lambda: (SECRETS / "clients.json").write_text("{}"), "token")
only("no .git in the pages", lambda: shutil.rmtree(DATA / "pages" / ".git"), "[paths] brain")
only("fleet names missing", lambda: (DATA / "session-names.tsv").unlink(), "[paths] fleet_names")
write_units(BOARD / "other.toml")
got, _ = run_check()
check("units of another config count for none of the three", sorted(l.split(":")[1].strip() for l in got) == ["anchor-hub", "audit", "minute"], got)
write_units()
(UNITS / "stackshot-board-demo-board-minute.service").unlink()
(UNITS / "stackshot-board-demo-board-minute.service.d").mkdir()
(UNITS / "stackshot-board-demo-board-minute.service").write_text("[Service]\nExecStart=/usr/bin/uv run stackshot minute\n")
(UNITS / "stackshot-board-demo-board-minute.service.d" / "c.conf").write_text(f"[Service]\nEnvironment=STACKSHOT_CONFIG={CONFIG}\n")
check("a drop-in's STACKSHOT_CONFIG counts", run_check()[0] == [], run_check()[0])
write_units()

# ---- 4. the route probe against a stub
class H(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def do_GET(self):
        mode = self.path.split("/")[1]
        if mode == "board" and self.headers.get("Authorization") == "Bearer tok-demo":
            body = b'{"machine": "host-a"}'; self.send_response(200); self.send_header("Content-Type", "application/json"); self.send_header("Content-Length", str(len(body))); self.end_headers(); self.wfile.write(body)
        elif mode == "redirect":
            self.send_response(302); self.send_header("Location", "/ui/login"); self.send_header("Content-Length", "0"); self.end_headers()
        elif mode == "first":
            self.send_response(401); self.send_header("Content-Length", "0"); self.end_headers()
        else:
            self.send_response(404); self.send_header("Content-Length", "0"); self.end_headers()


srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
threading.Thread(target=srv.serve_forever, daemon=True).start()
try:
    base = f"http://127.0.0.1:{srv.server_address[1]}"
    check("route: the board answers its own token", chk.probe_route(base + "/board", "tok-demo") == "", chk.probe_route(base + "/board", "tok-demo"))
    for mode, word in (("redirect", "302"), ("first", "401"), ("nowhere", "404")):
        why = chk.probe_route(f"{base}/{mode}", "tok-demo")
        check(f"route: {mode} fails and says {word}", word in why, why)
    check("route: a wrong token is refused", "401" in chk.probe_route(base + "/board", "other") or "404" in chk.probe_route(base + "/board", "other"))
finally:
    srv.shutdown(); srv.server_close()
check("route: a closed port fails, no raise", "not reachable" in chk.probe_route(base, "tok-demo", timeout=1))

# the live part's own lines: the route, then the heartbeat, with the other two probes stood in
cfg_text = CONFIG.read_text()
import tomllib
cfg = tomllib.loads(cfg_text)
check("heartbeat is 0 with no state file", chk.heartbeat_sessions(cfg) == 0)
(STATE / "clients").mkdir(exist_ok=True)
(STATE / "clients" / "state.json").write_text(json.dumps({"sessions": {"u1": {"machine": "a"}, "u2": {"machine": "a", "gone": True}}}))
check("heartbeat counts the sessions that are not gone", chk.heartbeat_sessions(cfg) == 1)
chk.probe_all_boards = lambda name: ("error", "")
chk.probe_main_brain = lambda pages: "its local copy is not a git copy"
live, live_skips = chk.live_problems(cfg | {"client": {"url": "http://127.0.0.1:1"}}, "demo-board")
check("live: a route that does not reach, an all-boards error and a brain read are each a line",
      [w for w, _, _ in live] == ["route /client/*", "all-boards view", "main brain read"], live)
check("live: nothing is skipped when the all-boards probe ran", live_skips == [], live_skips)
nourl, _ = chk.live_problems(cfg | {"client": {"url": ""}}, "demo-board")
check("live: an empty [client] url is a FAIL route line with a fix, not a skip",
      any(w == "route /client/*" and "[client] url is empty" in what and fix for w, what, fix in nourl), nourl)
shutil.rmtree(SECRETS / "client-tokens")
notok, _ = chk.live_problems(cfg | {"client": {"url": "http://127.0.0.1:1"}}, "demo-board")
check("live: no client-tokens/*.token file is a FAIL route line with a fix, not a skip",
      any(w == "route /client/*" and "no client-tokens" in what and "mint" in fix for w, what, fix in notok), notok)
chk.probe_all_boards = lambda name: ("skip", "the server extra is not installed here")
_, sk = chk.live_problems(cfg | {"client": {"url": "http://127.0.0.1:1"}}, "demo-board")
check("live: a missing server extra prints a SKIP line for the all-boards read", len(sk) == 1 and sk[0].startswith("SKIP") and "all-boards" in sk[0], sk)

# ---- 5. a board that is not there
rc, out = run_cli("no-such-board")
check("a board that is not there exits 2", rc == 2 and "no config at" in out, out)

print(f"{len(ran)} checks, {len(fails)} failed")
sys.exit(1 if fails else 0)
