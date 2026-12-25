"""`stackshot sample-board`: the item, brief and list pages of an invented board on loopback, for a render check.

Run as the command line runs it, with HOME set to an empty folder and an audit hook in the child that logs every connection, name look-up, subprocess and file opened:
  * one JSON line names the address and the pages, and every page draws with its content (decision with options, open and done steps, a long title, a waiting and a completed item, a brief, Korean text);
  * the route list a shell reads is served, every page answers `X-Sala-Shell: 1` with its fragment, and /answer-tokens gives the answer boxes of the home and project pages a made-up token (no sign-in key is made or read);
  * every address the pages name on this server is served (fonts, icons, script and style files), and none of another host is loaded;
  * writes are refused, and the server listens on 127.0.0.1 only;
  * no connection, no subprocess and no file of this box outside the checkout and Python is touched; SIGTERM ends it with 0 and leaves the empty HOME and TMPDIR empty.

    tests/run-suite sample_board        -> exit 0 / 1"""
import html
import json
import os
import re
import signal
import socket
import subprocess
import sys
import urllib.error
import urllib.request
from pathlib import Path

import _scratch

ROOT = Path(__file__).resolve().parent.parent
T = Path(_scratch.mkdtemp(prefix="sample-board-"))
for d in ("home", "tmp", "hook"):
    (T / d).mkdir()
(T / "hook/sitecustomize.py").write_text(
    "import os, sys\n"
    "out = open(os.environ['AUDIT_LOG'], 'a', buffering=1)\n"
    "def hook(event, args):\n"
    "    if event in ('socket.connect', 'socket.getaddrinfo', 'socket.bind', 'subprocess.Popen', 'os.system', 'open'):\n"
    "        if event == 'socket.bind':\n"
    "            args = args[1:]\n"
    "        if event == 'open' and not isinstance(args[0], str):\n"
    "            return\n"
    "        out.write(repr((event, args[0] if args else None)) + '\\n')\n"
    "sys.addaudithook(hook)\n", encoding="utf-8")

fails = 0


def check(name: str, ok: object, detail: object = "") -> None:
    global fails
    if ok:
        print(f"ok   {name}")
    else:
        fails += 1
        print(f"FAIL {name} {str(detail)[:600]}")


env = {"HOME": str(T / "home"), "TMPDIR": str(T / "tmp"), "PATH": os.environ["PATH"], "PYTHONPATH": str(T / "hook"), "AUDIT_LOG": str(T / "audit.log"),
       "PYTHONDONTWRITEBYTECODE": "1", "STACKSHOT_CONFIG": str(T / "no-such-config.toml"), "STACKSHOT_URL": "https://board.invalid"}      # both are replaced by the command
proc = subprocess.Popen([sys.executable, str(ROOT / "bin/stackshot"), "sample-board"], env=env, cwd=T / "home", stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
try:
    line = proc.stdout.readline()
    if not line:
        proc.wait(timeout=30)
        raise SystemExit(f"FAIL the command printed nothing: {proc.stderr.read()[-3000:]}")
    said = json.loads(line)
    base, pages = said["url"], said["pages"]
    check("the address is loopback", re.fullmatch(r"http://127\.0\.0\.1:\d+", base), base)
    check("the pages named", set(pages) == {"home", "closed", "projects", "project", "item_decision", "item_steps", "item_waiting", "item_completed", "brief_decision", "brief_steps"}, pages)

    def ask(path: str, method: str = "GET"):
        try:
            with urllib.request.urlopen(urllib.request.Request(base + path, method=method, data=b"x" if method in ("POST", "PUT", "PATCH") else None), timeout=60) as r:
                return r.status, r.read()
        except urllib.error.HTTPError as e:
            return e.code, e.read()

    got = {}
    for name, path in pages.items():
        status, body = ask(path)
        got[name] = html.unescape(body.decode("utf-8"))
        check(f"{name} draws", status == 200 and got[name].startswith("<!doctype html>"), (status, got[name][:200]))

    def has(name: str, *words: str) -> None:
        missing = [w for w in words if w not in got[name]]
        check(f"{name} holds {words[0]!r}", not missing, missing)

    for name in ("item_decision", "brief_decision"):
        has(name, "where uploads are kept", "Object storage", "Local disk", "Database", "/items/s1/answer")
    for name in ("item_steps", "brief_steps"):
        has(name, "offline included", "measure the slowest screens", "a-very-long-unbroken-identifier")
    has("item_waiting", "2099", "reviewer")
    has("item_completed", "shipped with the system setting")
    has("home", "Choose how the sample app stores uploads", "Make every screen")
    has("closed", "Add a dark theme")
    has("projects", "Sample app")
    has("project", "Sample app")
    check("Korean text on the home", re.search("[" + chr(0xAC00) + "-" + chr(0xD7A3) + "]", got["home"]))

    named = sorted({u.split("?")[0].split("#")[0] for text in got.values() for u in re.findall(r"""(?:<link[^>]*?href=|<script[^>]*?src=|url\()["']?(/[^"')>\s]*)""", text)})
    bad = [(u, ask(u)[0]) for u in named if ask(u)[0] != 200]
    check("every file the pages name is served", named and not bad, bad or named)
    away = [u for text in got.values() for u in re.findall(r"""(?:<link[^>]*?href=|<script[^>]*?src=|<img[^>]*?src=|url\()["']?((?:https?:)?//[^"')>\s]+)""", text)]
    check("no page loads anything of another host", not away, away)
    check("no page names this box", not [n for n, text in got.items() if socket.gethostname() in text or str(Path.home()) in text])

    for method in ("POST", "PUT", "PATCH", "DELETE", "OPTIONS"):
        check(f"{method} is refused", ask("/items/s1/answer", method)[0] == 405 and ask("/", method)[0] == 405)
    check("an unknown path is not found", ask("/board.md")[0] == 404 and ask("/items/s9")[0] == 404)
    check("HEAD answers", ask("/", "HEAD") == (200, b""))

    def shell(path: str, method: str = "GET"):
        headers = {"X-Sala-Shell": "1"}
        try:
            with urllib.request.urlopen(urllib.request.Request(base + path, method=method, headers=headers), timeout=60) as r:
                return r.status, r.headers, r.read().decode("utf-8")
        except urllib.error.HTTPError as e:
            return e.code, e.headers, e.read().decode("utf-8")

    def data(path: str):
        status, body = ask(path)
        return status, json.loads(body) if status == 200 else body

    status, listed = data("/fragment-routes.json")
    check("the route list a shell reads", status == 200 and {"/", "/items/{id}", "/items/{id}/brief", "/projects/{page}", "/closed", "/projects"} <= {p["route"] for p in listed["pages"]}
          and [b["route"] for b in listed["boxes"]] == ["/canvas/{n}"], (status, listed))

    for name, path in pages.items():
        status, headers, body = shell(path)
        check(f"{name} draws as a fragment", status == 200 and body.startswith('<div data-ss-fragment="1"') and f'data-url="{path}"' in body and "<main" in body
              and headers["Vary"] == "X-Sala-Shell", (status, headers["Vary"], body[:200]))
    with urllib.request.urlopen(base + pages["home"], timeout=60) as r:
        check("a whole page says it varies on the shell's header", r.headers["Vary"] == "X-Sala-Shell" and r.read().startswith(b"<!doctype html>"))
    check("the query stays in the fragment's address", 'data-url="/?sent=done"' in shell("/?sent=done")[2])

    for name in ("home", "project"):
        asked = sorted(set(re.findall(r'<form class="hanswer[^>]*?data-gid="([^"]+)"', got[name])))
        status, tokens = data("/answer-tokens?ids=" + ",".join(asked + ["s9", "../x"]))
        check(f"every answer box of {name} gets a token, an unknown id none", asked and status == 200 and tokens == {g: "sample" for g in asked}, (asked, status, tokens))
    check("no ids, no tokens", data("/answer-tokens") == (200, {}))
    before = shell(pages["item_decision"])[2]
    req = urllib.request.Request(base + "/items/s1/answer", data=b"token=sample&act=answer&text=yes", method="POST")
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            sent = r.status
    except urllib.error.HTTPError as e:
        sent = e.code
    check("a sent answer is refused and the item still asks", sent == 405 and "where uploads are kept" in before and "where uploads are kept" in shell(pages["item_decision"])[2], sent)

    port = int(base.rsplit(":", 1)[1])
    with urllib.request.urlopen(base + "/render-stamp?live=1", timeout=30) as r:
        check("the live stream opens and says nothing changed", r.headers["Content-Type"] == "text/event-stream" and r.readline() == b"data: {}\n")
    with open("/proc/net/tcp", encoding="ascii") as f:
        listening = [row.split()[1] for row in f.readlines()[1:] if row.split()[3] == "0A" and int(row.split()[1].rsplit(":", 1)[1], 16) == port]
    check("listens on 127.0.0.1 alone", listening == ["0100007F:%04X" % port], listening)

    proc.send_signal(signal.SIGTERM)
    check("SIGTERM ends it with 0", proc.wait(timeout=30) == 0, proc.returncode)
    err = proc.stderr.read()
    check("nothing on stderr", not err.strip(), err[-2000:])
    check("nothing more on stdout", proc.stdout.read() == "")
    check("HOME is still empty", not list((T / "home").iterdir()), list((T / "home").iterdir()))
    check("TMPDIR holds nothing", not list((T / "tmp").iterdir()), list((T / "tmp").iterdir()))

    events = [eval(x) for x in (T / "audit.log").read_text().splitlines()]
    check("no connection and no name look-up", not [e for e in events if e[0] in ("socket.connect", "socket.getaddrinfo")], [e for e in events if e[0].startswith("socket.")][:5])
    check("binds 127.0.0.1", [e[1] for e in events if e[0] == "socket.bind"] == [("127.0.0.1", 0)], [e for e in events if e[0] == "socket.bind"])
    ran = [e for e in events if e[0] in ("subprocess.Popen", "os.system")]
    check("starts no program but git on its own store", all(Path(str(e[1])).name == "git" for e in ran), ran[:5])
    allowed = [str(ROOT), sys.prefix, sys.base_prefix, str(T / "tmp"), str(T / "hook"), str(T / "audit.log"), "/usr/lib", "/usr/share/zoneinfo", "/usr/local/lib", "/proc/", "/dev/", "/etc/mime.types", "/etc/localtime"]
    outside = sorted({e[1] for e in events if e[0] == "open" and os.path.isabs(e[1]) and not any(e[1].startswith(a) for a in allowed)})
    check("opens no file of this box", not outside, outside)
    keyed = [e[1] for e in events if e[0] == "open" and e[1].endswith("/ui-session.key")]
    check("makes and reads no sign-in key", not keyed, keyed)
finally:
    if proc.poll() is None:
        proc.kill()
        proc.wait()

sys.exit(1 if fails else 0)
