"""board_health.py: does every extra board this box serves answer its /healthz? release.sh asks before and after each deploy (THE BOARD CHECK in its header).

It runs on the box that serves the boards, from that box's checkout (release.sh feeds it to `python3 -I -` over ssh when [release] deploy_ssh is set), so it is standard library only.

Which boards: every `stackshot-board-*.service` systemd lists as running, starting, failed or restarting (a unit that is inactive was stopped on purpose), and every unit named as an
argument, however it is listed now, so a board seen before a deploy cannot drop out of the check after it. The port is the one of the unit's own config, read as deploy.sh reads it.

Exit 0: every board answers (or there is no board unit). 1: a `FAIL <unit>: <why>` line per board that does not. 2: the boards could not be listed, so nothing is known."""
import argparse
import http.client
import os
import re
import socket
import subprocess
import sys
import time
import urllib.request

UNIT = re.compile(r"stackshot-board-[A-Za-z0-9_.@-]+\.service")
UP = ("active", "activating", "reloading", "deactivating", "failed")


def systemctl(*args):
    r = subprocess.run(["systemctl", "--user", *args], capture_output=True, text=True, timeout=30)
    if r.returncode != 0:
        raise OSError((r.stderr.strip().splitlines() or [f"systemctl exit {r.returncode}"])[-1])
    return r.stdout


def port_of(unit):
    """(the port of the unit's own config, its [server] socket or "", "") or ("", "", why there is none)."""
    env = systemctl("show", "-p", "Environment", "--value", unit).split()
    name = unit[len("stackshot-board-"):-len(".service")]
    config = next((e.split("=", 1)[1] for e in env if e.startswith("STACKSHOT_CONFIG=")), "") or os.path.expanduser(f"~/.config/stackshot/boards/{name}/stackshot.toml")
    got = []
    for key in ("server.port", "server.socket"):
        r = subprocess.run([sys.executable, "stackshot/core/config.py", "get", key], capture_output=True, text=True, timeout=30, env={**os.environ, "STACKSHOT_CONFIG": config})
        if r.returncode != 0:
            return "", "", (r.stderr.strip().splitlines() or [f"config.py exit {r.returncode}"])[-1][:200]
        got.append(r.stdout.strip())
    port, sock = got
    return (port, os.path.expanduser(sock), "") if port.isdigit() else ("", "", "its config names no [server] port")


class SocketConnection(http.client.HTTPConnection):
    """stackshot/core/local_socket.py's connection, again here: this file is fed to python on its own."""

    def __init__(self, path):
        super().__init__("127.0.0.1", timeout=3)
        self.path = path

    def connect(self):
        self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.sock.settimeout(self.timeout)
        self.sock.connect(self.path)


def socket_answers(path):
    c = SocketConnection(path)
    try:
        c.request("GET", "/healthz")
        return 200 <= c.getresponse().status < 300
    finally:
        c.close()


def answers(port, deadline, sock=""):
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))   # this box itself: never through a proxy
    while True:
        try:
            if sock:
                if socket_answers(sock):
                    return True
            else:
                with opener.open(f"http://127.0.0.1:{port}/healthz", timeout=3):   # the status, as deploy.sh reads it (`curl -sf`): the body carries extra lines on some boards
                    return True
        except (OSError, ValueError, http.client.HTTPException):
            pass
        if time.monotonic() >= deadline:
            return False
        time.sleep(1)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--retry-seconds", type=int, default=90, help="how long a board that is still starting is waited for, all boards together")
    ap.add_argument("units", nargs="*")
    args = ap.parse_args()
    try:
        listed = systemctl("list-units", "--type=service", "--all", "--plain", "--no-legend", "stackshot-board-*.service")
        units = {w[0] for w in (line.split() for line in listed.splitlines()) if len(w) > 2 and w[1] != "not-found" and w[2] in UP}
        units = sorted(u for u in units | set(args.units) if UNIT.fullmatch(u))
        ports = [(u, *port_of(u)) for u in units]
    except (OSError, subprocess.TimeoutExpired) as e:
        print(f"board_health: the boards could not be listed: {e}")
        return 2
    deadline, bad = time.monotonic() + args.retry_seconds, 0
    for unit, port, sock, why in ports:
        if not why and not answers(port, deadline, sock):
            why = f"/healthz on {f'socket {sock}' if sock else f'port {port}'} did not answer"
        print(f"FAIL {unit}: {why}" if why else f"ok {unit}")
        bad += bool(why)
    print(f"board_health: {len(units) - bad} of {len(units)} boards answer" if units else "board_health: no board unit on this box")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
