"""Scenario test: a board that does not answer after a release fails it and rolls it back (THE BOARD CHECK in release.sh's header), and tools/board_health.py, which asks the boards.

The release.sh half uses the release suites' harness (stubs, no network, no real gh, git or deploy) with a stub tools/board_health.py. The tool's half runs the real tool beside a stub systemctl,
a stub config.py and a local HTTP server.

    tests/run-suite release_boards        -> exit 0 / 1"""
import http.server, json, os, pathlib, socket, subprocess, sys, threading
import _scratch
from _release_harness import ENV0, GOOD, GOOD_RUN, HIST, MERGE, STACK, check, dirs, fast, finish, red, ssh_all

UNIT = "stackshot-board-two.service"
STUB = '''import os, sys
d = os.environ["RT_DIR"]
open(d + "/boards.log", "a").write(" ".join(sys.argv[1:]) + "\\n")
if os.environ.get("RT_BOARDS_BROKEN"): print("board_health: the boards could not be listed"); sys.exit(2)
deps = open(d + "/deploys").read().splitlines() if os.path.exists(d + "/deploys") else []
after = os.environ.get("RT_DOWN_AFTER") and deps and not deps[-1].startswith("rollback ")
if after: open(d + "/moved", "w").close()   # the deploy moved the checkout (the harness's deploy stub does not)
down = os.environ.get("RT_DOWN_BEFORE") or after
print("FAIL stackshot-board-two.service: /healthz on port 2 did not answer" if down else "ok stackshot-board-two.service")
sys.exit(1 if down else 0)
'''
FILES = {"box/tools/board_health.py": STUB}
AFTER = {"RT_DOWN_AFTER": "1", "RT_MOVED_HEAD": MERGE}
paused = lambda s, f="queue.paused": (s["dir"] / "releases" / f).read_text() if (s["dir"] / "releases" / f).exists() else ""
boards_log = lambda s: (s["dir"] / "boards.log").read_text().splitlines() if (s["dir"] / "boards.log").exists() else []

s = fast("boards-down", merge="ok", files=FILES, extra=AFTER)
check("a board that stops answering with the deploy: the release fails and rolls back to the last good commit, which stays the record",
      s["rc"] == 1 and s["deploys"] == [MERGE, f"rollback {GOOD}"] and s["lastgood"] == GOOD, (s["rc"], s["deploys"], s["lastgood"], s["log"][-1500:]))
check("...the report names the board and the rollback, and deploys are paused", any(UNIT in m and f"rolled back to {GOOD[:7]}" in m for m in red(s)) and paused(s, "deploy.paused"), (s["msgs"], s["log"][-800:]))

s = fast("boards-down-ssh", merge="ok", files=FILES, deploy_ssh="deploy-host", extra=AFTER)
check("...the same with [release] deploy_ssh: the boards are asked on the server box, the rollback runs there",
      s["rc"] == 1 and s["deploys"] == [MERGE, f"rollback {GOOD}"] and any("python3 -I -" in l for l in ssh_all(s)), (s["rc"], s["deploys"], ssh_all(s), s["log"][-800:]))

s = fast("boards-down-before", merge="ok", files=FILES, extra={"RT_DOWN_BEFORE": "1"})
check("a board that did not answer before the deploy either: no rollback", s["deploys"] == [MERGE], (s["deploys"], s["log"][-1500:]))
check("...but it is loud: the queue is paused and the report names the board", UNIT in paused(s) and any(UNIT in m and "before the deploy" in m for m in s["msgs"]), (paused(s), s["msgs"]))

s = fast("boards-unlisted", merge="ok", files=FILES, extra={"RT_BOARDS_BROKEN": "1"})
check("boards that cannot be listed are never a silent pass: no rollback, the report says the boards were not checked", s["deploys"] == [MERGE] and any("boards were not checked" in m for m in s["msgs"]), (s["deploys"], s["msgs"], s["log"][-800:]))

s = fast("boards-ok", merge="ok", files=FILES)
check("every board answers: one deploy, exit 0, asked before and after, the unit seen before is asked for again", s["rc"] == 0 and s["deploys"] == [MERGE] and len(boards_log(s)) == 2 and UNIT in boards_log(s)[1], (s["rc"], s["deploys"], boards_log(s)))

HANGS = "648e390298321c8edc2b5a1bf762be32ed80288c"
s = fast("boards-never", merge="ok", files=FILES, lastgood=HANGS, good=HANGS, history=HIST.replace(GOOD, HANGS), runs=json.dumps([{"databaseId": 7, "headSha": MERGE}, {**GOOD_RUN, "headSha": HANGS}]), noreach=True,
         extra=AFTER)
check("the commit known to hang a board is never a rollback target: no rollback runs, and the report says so",
      s["rc"] == 1 and s["deploys"] == [MERGE] and any("never a rollback target" in m for m in red(s)), (s["rc"], s["deploys"], s["msgs"], s["log"][-1500:]))

# ---------------------------------------------------------------- tools/board_health.py
TOOL = pathlib.Path(STACK) / "tools/board_health.py"
T = pathlib.Path(_scratch.mkdtemp(prefix="releasetest-boardhealth-")); dirs.append(T)


class Ok(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200); self.end_headers(); self.wfile.write(b"ok\nread-only: yes; data age: 5s\n")

    def log_message(self, *a):
        pass


srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Ok)
threading.Thread(target=srv.serve_forever, daemon=True).start()
sock = socket.socket(); sock.bind(("127.0.0.1", 0)); closed = sock.getsockname()[1]   # bound, never listening: connections are refused
(T / "bin").mkdir(); (T / "repo/stackshot/core").mkdir(parents=True)
(T / "bin/systemctl").write_text('#!/bin/sh\ncase "$*" in\n  *list-units*) [ -z "${SC_FAIL:-}" ] || exit 1; cat "$SC_UNITS" ;;\n  *show*) for a; do u=$a; done; echo "STACKSHOT_CONFIG=$SC_DIR/$u.toml" ;;\nesac\n')
(T / "bin/systemctl").chmod(0o755)
(T / "repo/stackshot/core/config.py").write_text('import os, sys\ntext = open(os.environ["STACKSHOT_CONFIG"]).read()\nif "broken" in text: raise NameError("the config module broke")\nprint(text.split("=")[1].strip() if "=" in text else "")\n')


def health(units, *args, fail=False):
    """units = {name: (ACTIVE state, config text)}"""
    listing = ""
    for n, (state, conf) in units.items():
        (T / f"stackshot-board-{n}.service.toml").write_text(conf)
        listing += f"stackshot-board-{n}.service loaded {state} running a board\n"
    (T / "units").write_text(listing)
    env = {**ENV0, "PATH": f"{T}/bin:{os.environ['PATH']}", "SC_UNITS": str(T / "units"), "SC_DIR": str(T), **({"SC_FAIL": "1"} if fail else {})}
    r = subprocess.run([sys.executable, "-I", "-", "--retry-seconds", "0", *args], input=TOOL.read_text() if TOOL.exists() else "raise SystemExit(99)", cwd=T / "repo", env=env, capture_output=True, text=True, timeout=60)
    return r.returncode, r.stdout + r.stderr


try:
    good, dead = f"port = {srv.server_port}", f"port = {closed}"
    rc, out = health({"a": ("active", good), "stopped": ("inactive", dead)})
    check("tool: a board that answers passes, a board stopped on purpose is not asked", rc == 0 and "ok stackshot-board-a.service" in out and "stopped" not in out, (rc, out))
    for state in ("active", "activating", "failed"):
        rc, out = health({"a": ("active", good), "b": (state, dead)})
        check(f"tool: a {state} board that does not answer fails, naming its unit", rc == 1 and "FAIL stackshot-board-b.service:" in out and "ok stackshot-board-a.service" in out, (rc, out))
    rc, out = health({"b": ("active", "broken")})
    check("tool: a port that cannot be read fails with the error's last line", rc == 1 and "NameError: the config module broke" in out, (rc, out))
    rc, out = health({"b": ("active", "[server]")})
    check("tool: a config with no port fails", rc == 1 and "names no [server] port" in out, (rc, out))
    rc, out = health({"b": ("inactive", dead)}, "stackshot-board-b.service")
    check("tool: a unit asked for by name is checked however systemd lists it now (the list cannot shrink to nothing)", rc == 1 and "FAIL stackshot-board-b.service:" in out, (rc, out))
    rc, out = health({}, fail=True)
    check("tool: systemctl that cannot list is exit 2, never an empty pass", rc == 2, (rc, out))
    rc, out = health({})
    check("tool: a box with no board unit passes and says so", rc == 0 and "no board unit" in out, (rc, out))
finally:
    srv.shutdown(); srv.server_close(); sock.close()

finish()
