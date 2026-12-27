"""Scenario test: a board that does not answer after a release fails it and rolls it back (THE BOARD CHECK in release.sh's header), and tools/board_health.py, which asks the boards.

The release.sh half uses the release suites' harness (stubs, no network, no real gh, git or deploy) with a stub tools/board_health.py. The tool's half runs the real tool beside a stub systemctl,
a stub config.py and a local HTTP server.

    tests/run-suite release_boards        -> exit 0 / 1"""
import http.server, json, os, pathlib, socket, subprocess, sys, threading
import _scratch
from _release_harness import BASE, ENV0, GOOD, GOOD_RUN, HIST, MERGE, STACK, check, dirs, fast, finish, red, ssh_all

UNIT = "stackshot-board-two.service"
STUB = '''import os, sys
d = os.environ["RT_DIR"]
open(d + "/boards.log", "a").write(" ".join(sys.argv[1:]) + "\\n")
if os.environ.get("RT_BOARDS_BROKEN"): print("board_health: the boards could not be listed"); sys.exit(2)
if os.environ.get("RT_UNREADABLE"): print("FAIL stackshot-board-two.service: NameError: the config module broke"); sys.exit(1)
n = len(open(d + "/boards.log").read().splitlines())   # 1 = the check before the deploy, 2 = the one after it
if os.environ.get("RT_CRASH") == str(n): print("Traceback (most recent call last):"); print("RuntimeError: the tool broke"); sys.exit(1)
if os.environ.get("RT_UNREACHABLE") == str(n): print("ssh: connect to host failed"); sys.exit(255)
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
green = lambda s: [m for m in s["msgs"] if "| --release | green |" in m]
WHY = "the config module broke"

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
check("...no report of it is green, and the commit is not recorded as last-good: a board still down may be down because of it", s["msgs"] and not green(s) and s["lastgood"] == GOOD, (s["lastgood"], s["msgs"]))

s = fast("boards-unreadable", merge="ok", files=FILES, extra={"RT_UNREADABLE": "1"})
check("a board whose config cannot be loaded, before and after: nothing is rolled back and no report is green", s["deploys"] == [MERGE] and s["msgs"] and not green(s), (s["deploys"], s["msgs"], s["log"][-1500:]))
check("...the queue is paused and the report says why the board could not be checked", WHY in paused(s) and any(WHY in m and UNIT in m for m in s["msgs"]), (paused(s), s["msgs"]))
check("...and the commit is not recorded as last-good", s["lastgood"] == GOOD, (s["lastgood"], s["log"][-1500:]))

# a release whose merge another release deployed already (the queue starts the next one at the merge, before the deploy): the live commit is asked for here too
s = fast("boards-live-unreadable", merge="ok", files=FILES, heads=MERGE, extra={"RT_UNREADABLE": "1"})
check("already live, a board cannot be checked: nothing deploys, no report is green, the queue is paused with the why",
      s["deploys"] == [] and "already live" in s["log"] and s["msgs"] and not green(s) and WHY in paused(s), (s["deploys"], paused(s), s["msgs"], s["log"][-1500:]))
check("...and the commit is not recorded as last-good", s["lastgood"] == GOOD, (s["lastgood"], s["log"][-1500:]))
s = fast("boards-live-ok", merge="ok", files=FILES, heads=MERGE)
check("already live, every board answers: green as before, the queue not paused, the commit recorded", s["deploys"] == [] and green(s) and not paused(s) and s["lastgood"] == MERGE, (paused(s), s["lastgood"], s["msgs"], s["log"][-1500:]))

s = fast("boards-unlisted", merge="ok", files=FILES, extra={"RT_BOARDS_BROKEN": "1"})
check("boards that cannot be listed are never a silent pass: no rollback, the report says the boards were not checked", s["deploys"] == [MERGE] and any("boards were not checked" in m for m in s["msgs"]), (s["deploys"], s["msgs"], s["log"][-800:]))

s = fast("boards-ok", merge="ok", files=FILES)
check("every board answers: one deploy, exit 0, asked before and after, the unit seen before is asked for again", s["rc"] == 0 and s["deploys"] == [MERGE] and len(boards_log(s)) == 2 and UNIT in boards_log(s)[1], (s["rc"], s["deploys"], boards_log(s)))
check("...the report is green, the queue not paused, the commit recorded", green(s) and not paused(s) and s["lastgood"] == MERGE, (paused(s), s["lastgood"], s["msgs"]))

for name, when, word, env in (("crash-after", "after", "boards were not checked after the deploy", {"RT_CRASH": "2"}),
                              ("crash-before", "before", "boards were not checked before the deploy", {"RT_CRASH": "1"}),
                              ("unreachable-before", "before", "boards were not checked before the deploy", {"RT_UNREACHABLE": "1"}),
                              ("unreachable-after", "after", "boards were not checked after the deploy", {"RT_UNREACHABLE": "2"})):
    s = fast(f"boards-{name}", merge="ok", files=FILES, extra=env)
    check(f"a check that did not run to its end {when} the deploy ({name}) is not a pass: no rollback, the queue paused, the report says so",
          s["deploys"] == [MERGE] and "boards" in paused(s) and any(word in m for m in s["msgs"]), (s["deploys"], s["msgs"], s["log"][-1500:]))
    check(f"...and the commit is not recorded as last-good ({name}), although main's run passes", s["lastgood"] == GOOD, (s["lastgood"], s["log"][-1500:]))
    check(f"...and no report of it is green ({name})", s["msgs"] and not green(s), s["msgs"])

s = fast("boards-unknown-down", merge="ok", files=FILES, extra={**AFTER, "RT_UNREACHABLE": "1"})
check("an unknown state before and a board down after: nothing is rolled back for it, deploy.sh is told to hold no board against the deploy, the report names the board",
      s["deploys"] == [MERGE] and s["lastgood"] == GOOD and any(UNIT in m and "not checked before" in m for m in s["msgs"]), (s["deploys"], s["lastgood"], s["msgs"], s["log"][-1500:]))
s = fast("boards-unknown-ssh", merge="ok", files=FILES, deploy_ssh="deploy-host", extra={"RT_UNREACHABLE": "1"})
check("...over ssh, deploy.sh gets DEPLOY_BOARDS_DOWN_BEFORE=unknown", any("DEPLOY_BOARDS_DOWN_BEFORE='unknown' ./deploy.sh" in l for l in ssh_all(s)), ssh_all(s))

HANGS = "648e390298321c8edc2b5a1bf762be32ed80288c"
s = fast("boards-never", merge="ok", files=FILES, lastgood=HANGS, good=HANGS, history=HIST.replace(GOOD, HANGS), runs=json.dumps([{"databaseId": 7, "headSha": MERGE}, {**GOOD_RUN, "headSha": HANGS}]), noreach=True,
         extra=AFTER)
check("the commit known to hang a board is never a rollback target: no rollback runs, and the report says so",
      s["rc"] == 1 and s["deploys"] == [MERGE] and any("never a rollback target" in m for m in red(s)), (s["rc"], s["deploys"], s["msgs"], s["log"][-1500:]))
check("...and no command that would roll back to it is printed", not any(f"DEPLOY_TO={HANGS}" in m for m in s["msgs"]) and any("no rollback command" in m for m in red(s)), s["msgs"])

# ---------------------------------------------------------------- DEPLOY_RESULT_FILE: what release.sh takes from deploy.sh's result file, and when it reads the output's text instead
RESULT = "restarted one.service\\nrestarted " + UNIT + "\\ncomplete\\n"
FROM_FILE, FROM_TEXT = f"restarted one.service {UNIT} ", "restarted stackshot.service "
asked = lambda s: (s["dir"] / "result_files").read_text().split() if (s["dir"] / "result_files").exists() else []
left = lambda s: sorted(str(p.relative_to(s["dir"])) for p in s["dir"].rglob("deploy-result*"))
for where, ssh in (("here", {}), ("over ssh", {"deploy_ssh": "deploy-host"})):
    tag = "ssh" if ssh else "local"
    s = fast(f"result-{tag}", merge="ok", files=FILES, extra={"RT_RESULT": RESULT}, **ssh)
    check(f"deploy {where}: the restarts come from the result file, not the text, in the report and in the board check's units",
          s["rc"] == 0 and FROM_FILE in s["log"] and FROM_FILE.replace("restarted ", "restarted: ") in s["msg"] and UNIT in boards_log(s)[-1], (s["rc"], s["msg"], boards_log(s), s["log"][-1500:]))
    check(f"deploy {where}: no result file is left behind", asked(s) != ["none"] and left(s) == [], (asked(s), left(s)))
    for name, content in (("half-written", "restarted one.service\\nrestar"), ("no last newline on the marker", "restarted one.service\\ncompl"), ("missing (an older deploy.sh)", "")):
        s = fast(f"result-{tag}-{name[:6]}", merge="ok", files=FILES, extra={"RT_RESULT": content}, **ssh)
        check(f"deploy {where}, result file {name}: the text is read as before", s["rc"] == 0 and FROM_TEXT in s["log"] and "one.service" not in s["msg"] and left(s) == [], (s["rc"], s["msg"], left(s), s["log"][-800:]))
    s = fast(f"result-{tag}-fails", merge="ok", files=FILES, deploy_fail="1", move_on_fail="1", moved_head=MERGE, extra={"RT_RESULT": "restarted one.service\\nfailed board_health\\ncomplete\\n"}, **ssh)
    check(f"a failed deploy {where}: red, rolled back, the rollback is asked for no result file, none is left",
          s["rc"] == 1 and s["deploys"] == [MERGE, f"rollback {GOOD}"] and len(asked(s)) == 2 and asked(s)[0] != "none" and asked(s)[1] == "none" and left(s) == [], (s["rc"], s["deploys"], asked(s), left(s), s["log"][-1500:]))

# a group release rolls a failed deploy back only when a board's health check failed: the fact, from the file or from the text
M1, M2, M3 = "a1a1a1a" + "0" * 33, "b2b2b2b" + "0" * 33, "c3c3c3c" + "0" * 33   # M3: where the failed deploy left the checkout
GROUP = dict(merge="ok", raw=["--run-group", "23", "25"], pr="23", mqhost='mode = "on"\ndeploy_lock = "@DIR@/releases/deploy.lock"\n', mq="off", units="", history=",".join([GOOD, BASE, M1, M2]), live=M2,
             live_after=M2, tip=M2, fullshas=f"{M1},{M2}", files={"releases/queue": "23\n25\n", "releases/queue.started": "23\n"}, runs=json.dumps([{"databaseId": 7, "headSha": M2}]),
             mq_prs=f"23=merged@{M1[:7]},25=merged@{M2[:7]}", heads=f"{BASE},{M2}", deploy_fail="1", move_on_fail="1", moved_head=M3)
HEALTH = "a board's health check failed after the deploy (the lines above say which board)"
for name, kw, rolled in (("file", {"extra": {"RT_RESULT": "failed board_health\\ncomplete\\n"}}, True),
                         ("text", {"deploy_fail_text": HEALTH}, True),
                         ("half-written file, text", {"deploy_fail_text": HEALTH, "extra": {"RT_RESULT": "restarted one.ser"}}, True),
                         ("another failure", {}, False)):
    s = fast(f"result-group-{name[:5]}", **{**GROUP, **kw})
    check(f"a group release, a failed deploy ({name}): {'rolled back' if rolled else 'no rollback here'}",
          s["rc"] == 1 and (s["deploys"] == [M2, f"rollback {GOOD}"]) == rolled and s["deploys"][:1] == [M2], (s["rc"], s["deploys"], s["log"][-1500:]))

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
(T / "repo/stackshot/core/config.py").write_text('import os, sys\ntext = open(os.environ["STACKSHOT_CONFIG"]).read()\nif "broken" in text: raise NameError("the config module broke")\nkey = sys.argv[2].split(".")[1]\nprint(next((l.split("=")[1].strip() for l in text.splitlines() if l.startswith(key)), ""))\n')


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
    junk = socket.socket(); junk.bind(("127.0.0.1", 0)); junk.listen()

    def not_http():
        while True:
            try:
                c, _ = junk.accept()
            except OSError:
                return
            with c:
                c.recv(1024); c.sendall(b"not http\r\n\r\n")

    threading.Thread(target=not_http, daemon=True).start()
    try:
        rc, out = health({"b": ("active", f"port = {junk.getsockname()[1]}")})
        check("tool: an answer that is not HTTP is a board that does not answer, never a crash", rc == 1 and "FAIL stackshot-board-b.service:" in out and "Traceback" not in out, (rc, out))
    finally:
        junk.shutdown(socket.SHUT_RDWR); junk.close()
    rc, out = health({}, fail=True)
    check("tool: systemctl that cannot list is exit 2, never an empty pass", rc == 2, (rc, out))
    rc, out = health({})
    check("tool: a box with no board unit passes and says so", rc == 0 and "no board unit" in out, (rc, out))
finally:
    srv.shutdown(); srv.server_close(); sock.close()

finish()
