"""Scenario test for `stackshot board check` (stackshot/tools/board_check.py, cli.py cmd_board_check; docs/front-door.md, *Checking a board*). Offline and hermetic: a board config
built from the shipped template in a scratch folder, unit files in a scratch folder, a stub HTTP server on loopback for the route probe.

Covers:
  * a board that is still the template's (what `board-create` writes): the check fails with one line for each missing piece, each naming its config key or unit and a fix, the four
    live probes are printed `SKIP (needs a live board)`, and the exit status is 1;
  * the same board hand-completed: every piece set, files and units made: no FAIL line, the SKIP lines stay ("N probe(s) not run", never "complete"), exit 0;
  * an empty template key, the audit's missing timer, a drop-in that clears ExecStart=, a bad TOML, an unreadable folder or token file and a template that is missing: a line each, no traceback;
  * under --live: the main instance's [[brains]] read from its own config (not registered: FAIL brain <name>), `systemctl --user is-enabled` of the minute unit and the audit timer, the board's name;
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
    for name, exe in (("stackshot-board-demo-board-minute.service", "--extra server stackshot minute"), ("stackshot-board-demo-board-audit.service", "stackshot audit cue scheduled"),
                      ("stackshot-board-demo-board-hub.service", "--extra anchor-hub stackshot anchor-hub")):
        (UNITS / name).write_text(f"[Service]\nEnvironment=STACKSHOT_CONFIG={config}\nExecStart=/usr/bin/uv run --project /x --locked {exe}\n"
                                  + ("ExecStartPost=-/usr/bin/uv run stackshot audit refusals\n" if "audit" in name else ""))
    (UNITS / "stackshot-board-demo-board-audit.timer").write_text("[Timer]\nOnCalendar=*-*-* 03:00:00\nUnit=stackshot-board-demo-board-audit.service\n")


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
check("the five live probes are skipped by name", len(skips) == 5 and all(s.startswith("SKIP (needs a live board): ") for s in skips), skips)
rc, out = run_cli("demo-board")
check("template board exits 1 by name", rc == 1 and "16 piece(s) missing" in out, out[-300:])
check("the plain output never holds a token", "tok-demo" not in out)

# ---- 2. hand-completed
make_files(); write_units()
CONFIG.write_text(complete(template_board()), encoding="utf-8")
bad, skips = run_check()
check("a hand-completed board has no FAIL line", bad == [], bad)
rc, out = run_cli(str(CONFIG))
check("a hand-completed board exits 0 by path and says what it did not run, never `complete`", rc == 0 and "complete" not in out and "5 probe(s) not run" in out and "run with --live" in out, out[-300:])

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
(UNITS / "stackshot-board-demo-board-minute.service").write_text("[Service]\nExecStart=/usr/bin/uv run --extra server stackshot minute\n")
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
for bad_sessions in ([1, 2], "x", 7, {"u1": 5}):
    (STATE / "clients" / "state.json").write_text(json.dumps({"sessions": bad_sessions}))
    try: n = chk.heartbeat_sessions(cfg)
    except Exception as e: n = repr(e)
    check(f"heartbeat: a malformed sessions value ({bad_sessions!r}) counts 0 and never raises", n == 0, n)
(STATE / "clients" / "state.json").write_text(json.dumps({"sessions": {"u1": {"machine": "a"}, "u2": {"machine": "a", "gone": True}}}))
MAIN = T / "main.toml"; PAGES = DATA / "pages"
MAIN.write_text(f'[[brains]]\nname = "demo-board"\npath = {cli.toml_str(str(PAGES))}\n')
seen = []
chk.probe_all_boards = lambda name, main: (seen.append(name), ("error", ""))[1]
URL = cfg | {"client": {"url": "http://127.0.0.1:1"}}
live, live_skips = chk.live_problems(URL, "demo-board", main_config=MAIN)
check("live: a route that does not reach and an all-boards error are each a line, a registered usable brain none",
      [w for w, _, _ in live] == ["route /client/*", "all-boards view"], live)
check("live: nothing is skipped when the probes ran", live_skips == [], live_skips)
nourl, _ = chk.live_problems(cfg | {"client": {"url": ""}}, "demo-board", main_config=MAIN)
check("live: an empty [client] url is a FAIL route line with a fix, not a skip",
      any(w == "route /client/*" and "[client] url is empty" in what and fix for w, what, fix in nourl), nourl)
shutil.rmtree(SECRETS / "client-tokens")
notok, _ = chk.live_problems(URL, "demo-board", main_config=MAIN)
check("live: no client-tokens/*.token file is a FAIL route line with a fix, not a skip",
      any(w == "route /client/*" and "no client-tokens" in what and "mint" in fix for w, what, fix in notok), notok)
make_files()
chk.probe_all_boards = lambda name, main: ("skip", "the server extra is not installed here")
_, sk = chk.live_problems(URL, "demo-board", main_config=MAIN)
check("live: a missing server extra prints a SKIP line for the all-boards read", len(sk) == 1 and sk[0].startswith("SKIP") and "all-boards" in sk[0], sk)
CONFIG.write_text(cli.patch(CONFIG.read_text(), "client", "url", cli.toml_str("http://127.0.0.1:1")))     # no test below may reach for the template's address

# ---- 4b. the main instance's brain read
chk.probe_all_boards = lambda name, main: ("ok", "")
MAIN.write_text('[[brains]]\nname = "other"\npath = "/nowhere/else"\n')
got, _ = chk.live_problems(URL, "demo-board", main_config=MAIN)
check("brain: pages not registered in the main instance's [[brains]] is FAIL brain <name> with a fix",
      any(w == "brain demo-board" and what == "not registered in the main instance" and "[[brains]]" in fix for w, what, fix in got), got)
MAIN.write_text(f'[[brains]]\nname = "demo-board"\npath = {cli.toml_str(str(PAGES))}\n')
os.environ["STACKSHOT_CONFIG"] = str(CONFIG)         # a process holding another config: the main config is read from its own path
got, _ = chk.live_problems(URL, "demo-board", main_config=MAIN)
check("brain: registered in the main config read explicitly: no brain line", not any(w.startswith("brain") for w, _, _ in got), got)
MAIN.write_text('[[brains]]\nname = "other"\npath = "/nowhere/else"\n')
(T / "registers-it.toml").write_text(f'[[brains]]\nname = "demo-board"\npath = {cli.toml_str(str(PAGES))}\n')
os.environ["STACKSHOT_CONFIG"] = str(T / "registers-it.toml")
got, _ = chk.live_problems(URL, "demo-board", main_config=MAIN)
check("brain: the process's STACKSHOT_CONFIG is never the main config", any(w == "brain demo-board" for w, _, _ in got), got)
del os.environ["STACKSHOT_CONFIG"]
got, sk = chk.live_problems(URL, "demo-board", main_config=T / "no-main.toml")
check("brain: a main config that cannot be read is SKIP lines for the all-boards and the brain read, not a FAIL",
      not any(w.startswith("brain") for w, _, _ in got) and len(sk) == 2 and all(x.startswith("SKIP") and "no-main.toml" in x for x in sk), (got, sk))
(T / "bad-main.toml").write_text("[[brains\n")
_, sk = chk.live_problems(URL, "demo-board", main_config=T / "bad-main.toml")
check("brain: a main config that is not TOML is SKIP lines", len(sk) == 2, sk)
MAIN.write_text(f'[[brains]]\nname = "demo-board"\npath = {cli.toml_str(str(PAGES))}\n')
real_brains = sys.modules.get("stackshot.projects.brains")
sys.modules["stackshot.projects.brains"] = None      # an ImportError on import
try:
    got, sk = chk.live_problems(URL, "demo-board", main_config=MAIN)
finally:
    if real_brains is not None: sys.modules["stackshot.projects.brains"] = real_brains
    else: del sys.modules["stackshot.projects.brains"]
check("brain: an ImportError is a SKIP line for the brain read", any("main instance's brain read" in x and x.startswith("SKIP") for x in sk) and not any(w.startswith("brain") for w, _, _ in got), (got, sk))
shutil.rmtree(PAGES / ".git")
got, _ = chk.live_problems(URL, "demo-board", main_config=MAIN)
check("brain: registered but not a git copy is FAIL brain <name> with the reader's reason", any(w == "brain demo-board" and "not a git copy" in what for w, what, _ in got), got)
make_files()

# ---- 4c. the name: the same one reaches check and the probes; from a path it is [behind_frontdoor] board_name; unknown: SKIP lines
seen.clear()
chk.probe_all_boards = lambda name, main: (seen.append(name), ("ok", ""))[1]
CONFIG.write_text(CONFIG.read_text() + '\n[behind_frontdoor]\nboard_name = "backend-demo"\n')
chk.check(CONFIG, True, UNITS, main_config=MAIN, enabled=lambda u: "")
chk.check(CONFIG, True, UNITS, name="given-name", main_config=MAIN, enabled=lambda u: "")
check("name: a config path gives the front door backend name, a given name wins, both reach the probe", seen == ["backend-demo", "given-name"], seen)
CONFIG.write_text(CONFIG.read_text().replace('board_name = "backend-demo"', 'board_name = ""'))
seen.clear()
_, sk = chk.check(CONFIG, True, UNITS, main_config=MAIN, enabled=lambda u: "")
check("name: not known is SKIP lines for the two probes that need it, and no probe ran", seen == [] and sum("name is not known" in x for x in sk) == 2, (seen, sk))

# ---- 4d. units enabled, under --live
asked = []
chk.check(CONFIG, True, UNITS, name="demo-board", main_config=MAIN, enabled=lambda u: (asked.append(u), "")[1])
check("enabled: asks for the minute unit and the audit timer, no others", sorted(asked) == ["stackshot-board-demo-board-audit.timer", "stackshot-board-demo-board-minute.service"], asked)
got, _ = chk.check(CONFIG, True, UNITS, name="demo-board", main_config=MAIN, enabled=lambda u: "disabled" if u.endswith(".timer") else "")
check("enabled: a timer that is not enabled is a FAIL unit line with the enable command", [l for l in got if "unit: " in l and "timer:" in l and "enable" in l] != [], got)
_, sk = chk.check(CONFIG, True, UNITS, name="demo-board", main_config=MAIN, enabled=lambda u: None)
check("enabled: no systemctl (or no user bus) is one SKIP line", sum("is-enabled" in x and x.startswith("SKIP") for x in sk) == 1, sk)

# the summary line after --live: says which probe skipped, no hint, no `complete`
rc, out = run_cli("demo-board", "--live", "--main-config", str(T / "no-main.toml"))
last = out.strip().splitlines()[-1]
check("summary after --live names the probes not run and gives no --live hint, never says complete",
      "probe(s) not run (" in last and "all-boards view read" in last and "run with --live" not in last and "complete" not in last, last)

# ---- 4e. an empty value is as unset as the template's value
for label, sec, key, val in (("empty [audit] agent", "audit", "agent", '""'), ("empty [audit] builder", "audit", "builder", '""'), ("empty [audit] project", "audit", "project", '""'),
                             ("empty [anchor_hub] hook_url", "anchor_hub", "hook_url", '""'), ("empty [router] command", "router", "command", "[]")):
    only(label, lambda: CONFIG.write_text(cli.patch(CONFIG.read_text(), sec, key, val)), f"[{sec}] {key}")

# ---- 4f. units: the audit's timer, and a drop-in that clears ExecStart=
(UNITS / "stackshot-board-demo-board-audit.timer").unlink()
got, _ = run_check()
check("a missing timer is FAIL unit: audit timer, names the timer template and says the check is of the files",
      len(got) == 1 and got[0].startswith("FAIL unit: audit timer:") and "units/stackshot-audit.timer.in" in got[0] and "installed and pointing at this config" in got[0], got)
write_units()
d = UNITS / "stackshot-board-demo-board-minute.service.d"; d.mkdir(); (d / "z.conf").write_text("[Service]\nExecStart=\n")
got, _ = run_check()
check("a drop-in that clears ExecStart= leaves the minute unit not counted", len(got) == 1 and got[0].startswith("FAIL unit: minute:") and "installed and pointing at this config" in got[0], got)
(d / "z.conf").write_text("[Service]\nExecStart=\nExecStart=/usr/bin/uv run --extra server stackshot minute\n")
check("a drop-in that clears and sets ExecStart= counts the new one", run_check()[0] == [], run_check()[0])
write_units()

# ---- 4g. no traceback
base_text = CONFIG.read_text()
CONFIG.write_text("[ui\nbroken")
bad_toml, _ = run_check()
check("bad TOML is one FAIL config line, no raise", len(bad_toml) == 1 and bad_toml[0].startswith(f"FAIL config {CONFIG}:") and ". Fix: " in bad_toml[0], bad_toml)
rc, out = run_cli(str(CONFIG))
check("bad TOML exits 1 by the CLI", rc == 1 and "Traceback" not in out and "FAIL config" in out, out)
CONFIG.write_text(base_text)
real_example = chk.EXAMPLE
chk.EXAMPLE = T / "no-template.toml"
got, sk = run_check()
check("a missing template skips the comparison with a line, the rest still runs", got == [] and any("template" in x and x.startswith("SKIP") for x in sk), (got, sk))
chk.EXAMPLE = real_example
if os.geteuid() != 0:
    canvas, tokfile = STATE / "canvas", SECRETS / "client-tokens" / "host-a.token"
    try:
        canvas.chmod(0)
        got, _ = run_check()
        check("an unreadable canvas folder is a FAIL line, no raise", any(l.startswith("FAIL [canvas] write:") and "cannot be read" in l for l in got), got)
        canvas.chmod(0o755)
        tokfile.chmod(0)
        got, _ = chk.live_problems(URL, "demo-board", main_config=MAIN)
        check("an unreadable token file is a FAIL route line that never shows the token", any(w == "route /client/*" and "cannot be read" in what for w, what, _ in got) and "tok-demo" not in str(got), got)
        tokfile.chmod(0o644)
        PAGES.chmod(0)
        got, _ = run_check()
        check("an unreadable pages folder is a FAIL line, no raise", any(l.startswith("FAIL [paths] brain:") for l in got), got)
    finally:
        for p, m in ((canvas, 0o755), (tokfile, 0o644), (PAGES, 0o755)):
            with contextlib.suppress(OSError): p.chmod(m)
# a reply that is not HTTP at all (http.client's own error, not an OSError)
import socket
raw = socket.socket(); raw.bind(("127.0.0.1", 0)); raw.listen(1)
def _garbage():
    c, _ = raw.accept(); c.recv(4096); c.sendall(b"not http at all\r\n\r\n"); c.close()
threading.Thread(target=_garbage, daemon=True).start()
why = chk.probe_route(f"http://127.0.0.1:{raw.getsockname()[1]}", "tok-demo", timeout=3)
raw.close()
check("route: a reply that is not HTTP fails with a reason, no raise", why.startswith("not reachable"), why)

# ---- 4h. a board the main instance's anchor-hub serves needs no hub of its own
import tomllib as _toml
tpl_hook = _toml.loads(chk.EXAMPLE.read_text())["anchor_hub"]["hook_url"]
no_hub = cli.patch(cli.patch(base_text, "anchor_hub", "hook_url", cli.toml_str(tpl_hook)), "anchor_hub", "enabled", "false")
CONFIG.write_text(no_hub); make_files(); write_units()
SERVING = T / "main-serving.toml"
SERVING.write_text(f'[anchor_hub]\nenabled = true\n[board_create]\nboards_dir = {cli.toml_str(str(BOARD.parent))}\n')
(DATA / "board-data").mkdir(parents=True, exist_ok=True)
hub_lines = lambda got: [l for l in got if l.startswith("FAIL [anchor_hub]")]
got, _ = chk.check(CONFIG, False, UNITS, main_config=SERVING)
check("a board in the main hub's boards_dir passes both [anchor_hub] pieces", got == [], got)
rc, out = run_cli("demo-board", "--main-config", str(SERVING))
check("the CLI passes it too (exit 0)", rc == 0 and "[anchor_hub]" not in out, out)
got, _ = chk.check(CONFIG, False, UNITS, main_config=T / "no-main.toml")
check("main config unreadable: both pieces still fail, each Fix names both options",
      len(hub_lines(got)) == 2 and all("own anchor-hub" in l and "the main instance's" in l for l in hub_lines(got)), got)
for label, text in (("main hub off", f'[anchor_hub]\nenabled = false\n[board_create]\nboards_dir = {cli.toml_str(str(BOARD.parent))}\n'),
                    ("board not in main's boards_dir", f'[anchor_hub]\nenabled = true\n[board_create]\nboards_dir = {cli.toml_str(str(T / "elsewhere"))}\n')):
    SERVING.write_text(text)
    got, _ = chk.check(CONFIG, False, UNITS, main_config=SERVING)
    check(f"{label}: both pieces fail with a Fix naming both options", len(got) == 2 and len(hub_lines(got)) == 2
          and all("set this board's own hook_url" in l or "set enabled = true" in l for l in hub_lines(got))
          and all("own anchor-hub" in l and "the main instance's" in l and "[board_create] boards_dir" in l for l in hub_lines(got)), got)
SERVING.write_text(f'[anchor_hub]\nenabled = true\n[board_create]\nboards_dir = {cli.toml_str(str(BOARD.parent))}\n')
store = DATA / "board-data"; store.rename(DATA / "gone")
got, _ = chk.check(CONFIG, False, UNITS, main_config=SERVING)
check("a board the hub cannot read (its store is gone) is not served: both pieces fail", len(hub_lines(got)) == 2, got)
(DATA / "gone").rename(store)
CONFIG.write_text(base_text)

# ---- 4i. an agent belongs to exactly one board
CONFIG.write_text(base_text); make_files(); write_units()
MAIN_STORE = T / "main-store"; MAIN_STORE.mkdir()
OTHER = BOARD.parent / "dev-board"; OTHER_STORE = OTHER / "data" / "store"; OTHER_STORE.mkdir(parents=True)
(OTHER / "stackshot.toml").write_text(f'[paths]\nstore = {cli.toml_str(str(OTHER_STORE))}\nstate = {cli.toml_str(str(OTHER / "state"))}\n')
AGENT_MAIN = T / "main-agents.toml"
AGENT_MAIN.write_text(f'[paths]\nstore = {cli.toml_str(str(MAIN_STORE))}\n[board_create]\nboards_dir = {cli.toml_str(str(BOARD.parent))}\n')
OWN_STORE = DATA / "board-data"


def record(store, **projects):
    (store / "project-record.json").write_text(json.dumps({"projects_schema": 1, "projects": {k: {"name": k, "agents": {a: {"front": True} for a in v}} for k, v in projects.items()}}))


def agent_lines():
    got, sk = chk.check(CONFIG, False, UNITS, main_config=AGENT_MAIN)
    return [l for l in got if l.startswith("FAIL agent ")], got, sk


record(MAIN_STORE, proj_1=["ops-main", "ops-build"]); record(OWN_STORE, proj_2=["demo-main"]); record(OTHER_STORE, proj_3=["dev-main"])
lines, got, sk = agent_lines()
check("agents on disjoint boards pass", got == [] and not any("agents on one board" in x for x in sk), (got, sk))
record(OTHER_STORE, proj_3=["dev-main", "ops-build"])
lines, got, sk = agent_lines()
check("one agent on two boards is one FAIL line naming the agent, both boards and both project keys",
      len(lines) == 1 and got == lines and all(x in lines[0] for x in ("agent ops-build", "board main, project proj_1", "board dev-board, project proj_3")), got)
check("its Fix names both ways out and the runbook rule", "remove it from the other with the project agent verbs" in lines[0] and "its own session" in lines[0] and "an agent belongs to exactly one board" in lines[0], lines)
rc, out = run_cli("demo-board", "--main-config", str(AGENT_MAIN))
check("the CLI exits 1 for it", rc == 1 and "FAIL agent ops-build:" in out, out)
record(OTHER_STORE, proj_3=["dev-main"], proj_4=["dev-main"])
lines, got, sk = agent_lines()
check("the same agent twice inside one board is not reported", got == [], got)
record(OWN_STORE, proj_2=["demo-main"], proj_5=["dev-main"])
lines, got, sk = agent_lines()
check("the checked board's own record counts against the folder's", len(lines) == 1 and "agent dev-main" in lines[0] and "board demo-board" in lines[0], got)
def raw(store, **projects):
    (store / "project-record.json").write_text(json.dumps({"projects_schema": 1, "projects": projects}))


ag = lambda *n: {a: {"front": True} for a in n}
raw(MAIN_STORE, proj_a={"name": "Alpha", "page": "projects/alpha.md", "status": "active", "agents": ag("ops-build")})
raw(OTHER_STORE, proj_b={"name": "Beta", "page": "projects/beta", "agents": ag("ops-build")})
lines, got, sk = agent_lines()
check("the line names each project's page (a trailing .md stripped), never the section key",
      len(lines) == 1 and "board main, project projects/alpha;" in lines[0] and "board dev-board, project projects/beta)" in lines[0] and "proj_a" not in lines[0] and "proj_b" not in lines[0], got)
raw(MAIN_STORE, proj_a={"name": "Alpha", "page": "https://example.com/a b", "agents": ag("ops-build")})
raw(OTHER_STORE, proj_b={"page": "two words", "agents": ag("ops-build")})
lines, got, sk = agent_lines()
check("a link-shaped page falls back to the name; with no name either, to the id",
      len(lines) == 1 and "board main, project Alpha;" in lines[0] and "board dev-board, project proj_b)" in lines[0], got)
raw(MAIN_STORE, proj_a={"name": "Alpha", "page": "projects/alpha", "status": "Archived", "agents": ag("ops-build")})
lines, got, sk = agent_lines()
check("an archived project (any case) holds no agents", got == [], got)

record(OWN_STORE, proj_2=["demo-main"])
(OTHER_STORE / "project-record.json").write_text("{not json")
lines, got, sk = agent_lines()
check("a board whose record cannot be read is skipped with a note, never a FAIL", got == [] and any(x.startswith("SKIP") and "dev-board" in x for x in sk), (got, sk))
(OTHER_STORE / "project-record.json").write_text(json.dumps({"projects_schema": 1, "projects": {"proj_3": {"name": "x"}}}))
lines, got, sk = agent_lines()
check("a project with no agents key is fine", got == [] and not any("agents on one board" in x for x in sk), (got, sk))
shutil.rmtree(OTHER); (OWN_STORE / "project-record.json").unlink()
lines, got, sk = agent_lines()
check("the main board's record alone passes", got == [] and not any("agents on one board" in x for x in sk), (got, sk))
got, sk = chk.check(CONFIG, False, UNITS, main_config=T / "no-main.toml")
check("no main config and no other board: passes", got == [], got)
shutil.rmtree(MAIN_STORE)
CONFIG.write_text(base_text)

# ---- 5. a board that is not there
rc, out = run_cli("no-such-board")
check("a board that is not there exits 2", rc == 2 and "no config at" in out, out)

# a board by name with a main config that cannot be parsed: one line and exit 2, no traceback
BADMAIN = T / "bad-main-by-name.toml"; BADMAIN.write_text("[board_create\nboards_dir = ")
os.environ["STACKSHOT_CONFIG"] = str(BADMAIN)
try:
    rc, out = run_cli("demo-board")
except Exception as e:
    rc, out = None, repr(e)
finally:
    del os.environ["STACKSHOT_CONFIG"]
check("a board by name with a main config that cannot be read exits 2 with one line naming that config", rc == 2 and out.count("\n") == 1 and str(BADMAIN) in out, (rc, out))

print(f"{len(ran)} checks, {len(fails)} failed")
sys.exit(1 if fails else 0)
