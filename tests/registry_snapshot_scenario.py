"""tests/registry_snapshot_scenario.py: the last-good copy of the registry files (`stackshot/core/registry_snapshot.py`) and what stands on it.

Hermetic: one scratch folder (tests/_scratch.py) holds the config (its `paths.state` is a folder of the scratch), the members file, the board-addresses file and the verify secret;
a stand-in board on a loopback port answers `GET /frontdoor/verify` as a board does for a bearer token; the sign-in service is an ASGI app called in this process. Nothing of this
machine's own state folder is read or written.

Covers:
  * a good read of the members file, and of the addresses file, is kept as a snapshot: mode 0600, in a private folder under the state directory, with an age stamp, one file per
    registry file; the same content is not rewritten at each read;
  * the end: with the registry files removed (and with the members file made unreadable JSON) a known member's token still signs in and an unknown address is refused (never admitted
    as a member, never given a member's identity), a member the file had removed before is still gone, and the board's own address for a board is still the stored one;
  * `/healthz` is 200 "last-good, age Ns" on the fallback and 503 when the snapshot is missing, older than `[registry_snapshot] max_age_seconds`, unreadable, or the setting is 0 (snapshots off);
  * the file comes back: the sign-in reads it again (a change applies at once, a removed member is refused at once) and `/healthz` says "ok";
  * `read_strict`, the writers' reader, never falls back: a missing addresses file is {} and an unreadable one is an AddressError, whatever the snapshot holds.

    tests/run-suite registry_snapshot       -> exit 0 / 1"""
import asyncio, json, os, pathlib, stat, sys, threading, traceback
from dataclasses import replace
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
sys.path.insert(0, SCR); sys.path.insert(0, STACK)
import _scratch

T = pathlib.Path(_scratch.mkdtemp(prefix="regsnap-"))
STATE, MEMBERS, ADDRESSES, SECRET_FILE = T / "state", T / "reg" / "members.json", T / "reg" / "board-addresses.json", T / "verify.key"
MEMBERS.parent.mkdir()
CONFIG = T / "stackshot.toml"
CONFIG.write_text(f'[paths]\nstate = "{STATE}"\n', encoding="utf-8")
os.environ["STACKSHOT_CONFIG"] = str(CONFIG)
SECRET_FILE.write_text("verify-secret-0123456789abcdef\n"); os.chmod(SECRET_FILE, 0o600)

import httpx
from stackshot.core import board_addresses as ba, config as cfgmod, frontdoor_files as ffiles, frontdoor_signin_config as sc, registry_snapshot as snap
from stackshot.frontdoor import signin

fails, ran = [], []
snap.serving()      # this suite is the serving process


def check(name, cond, got=None):
    ran.append(name)
    if not cond:
        fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:500]}" if got is not None else ""), flush=True)


KNOWN, GONE, STRANGER = "pat@example.invalid", "gone@example.invalid", "stranger@example.invalid"
TOKENS = {"tok-known": KNOWN, "tok-gone": GONE, "tok-stranger": STRANGER}


class Board:
    """A board's GET /frontdoor/verify: the bearer's address, for a token in the table, else 401."""
    def __init__(self):
        class H(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, *a): pass

            def do_GET(self):
                auth = self.headers.get("Authorization") or ""
                email = TOKENS.get(auth.split(" ", 1)[1]) if auth.lower().startswith("bearer ") else None
                body = json.dumps({"email": email, "via": "google"} if email else {"error": "invalid_token"}).encode()
                self.send_response(200 if email else 401); self.send_header("Content-Length", str(len(body))); self.end_headers(); self.wfile.write(body)

        self.srv = ThreadingHTTPServer(("127.0.0.1", 0), H); self.srv.daemon_threads = True
        self.url = f"http://127.0.0.1:{self.srv.server_address[1]}/frontdoor/verify"
        self.th = threading.Thread(target=self.srv.serve_forever, daemon=True); self.th.start()

    def stop(self):
        self.srv.shutdown(); self.srv.server_close(); self.th.join(10)


def write_members(d):
    MEMBERS.write_text(json.dumps(d))


def write_addresses(d):
    ADDRESSES.write_text(json.dumps(d))


async def go(board):
    settings = replace(sc.parse({})[0], present=True, port=1, board_verify_url=board.url, verify_secret_file=str(SECRET_FILE), members_file=str(MEMBERS), timeout_seconds=2.0, cache_seconds=0.0)
    app, svc = signin.build(settings)
    http = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://signin.invalid")

    async def sign_in(token):
        r = await http.get("/verify", headers={"Authorization": f"Bearer {token}"})
        return r.status_code, r.headers.get("x-verified-user")

    async def health():
        r = await http.get("/healthz")
        return r.status_code, r.json()["status"]

    clock = [1_000_000.0]
    snap._now = lambda: clock[0]
    try:
        write_members({KNOWN: {"boards": ["main"], "emails": [KNOWN]}, GONE: ["main"]})
        write_addresses({"main": "pat-board"})
        check("with the files in place a known member signs in", await sign_in("tok-known") == (200, KNOWN))
        check("with the files in place /healthz says ok", await health() == (200, "ok"))
        check("the addresses file is read and kept", ba.stored(str(MEMBERS)) == {"main": "pat-board"})

        files = sorted(p.name for p in (STATE / "registry-last-good").iterdir())
        check("one snapshot per registry file, none left half-written", len(files) == 2 and files[0].startswith("addresses-") and files[1].startswith("members-"), files)
        d = STATE / "registry-last-good"
        modes = {p.name: stat.S_IMODE(p.stat().st_mode) for p in d.iterdir()}
        check("each snapshot is mode 0600 and its folder is private", set(modes.values()) == {0o600} and stat.S_IMODE(d.stat().st_mode) & 0o077 == 0, (modes, oct(d.stat().st_mode)))
        m_snap = next(p for p in d.iterdir() if p.name.startswith("members-"))
        doc = json.loads(m_snap.read_text())
        check("a snapshot carries the content and an age stamp", doc["saved_at"] == clock[0] and json.loads(doc["text"]) == json.loads(MEMBERS.read_text()), doc.keys())
        ino = m_snap.stat().st_ino
        await sign_in("tok-known"); await sign_in("tok-known")
        check("the same content is not rewritten at each read", m_snap.stat().st_ino == ino)
        clock[0] += 120
        await sign_in("tok-known")
        check("an unchanged file re-stamps the snapshot after a minute", json.loads(m_snap.read_text())["saved_at"] == clock[0])

        # a member removed from the file is gone at the next read, and the snapshot is the file without her
        write_members({KNOWN: {"boards": ["main"], "emails": [KNOWN]}})
        check("a member removed from the file is no member at once", signin_held(svc, GONE) == (GONE, False) and (await sign_in("tok-known")) == (200, KNOWN))
        check("the snapshot follows the file: the removed member is not in it", GONE not in json.loads(json.loads(m_snap.read_text())["text"]))

        # the end: the registry files are removed
        clock[0] += 3600
        MEMBERS.unlink(); ADDRESSES.unlink()
        check("files removed: a known member still signs in as herself", await sign_in("tok-known") == (200, KNOWN))
        got = await sign_in("tok-stranger")
        check("files removed: an unknown address goes on as its own address, never as a member's key", got == (200, STRANGER), got)
        check("files removed: a member the file had dropped before is still no member", signin_held(svc, GONE) == (GONE, False) and GONE not in ffiles.read_member_records(str(MEMBERS)))
        check("files removed: the stranger is a member of no board (the front door's and the board's reader)", STRANGER not in ffiles.read_members(str(MEMBERS)) and STRANGER not in ffiles.read_member_records(str(MEMBERS)))
        check("files removed: the sign-in's own member lookup says known and unknown", signin_held(svc, KNOWN) == (KNOWN, True) and signin_held(svc, STRANGER) == (STRANGER, False))
        check("files removed: /healthz is 200 and says last-good with the age", await health() == (200, "last-good, age 3600s"), await health())
        check("files removed: the stored board address is still the one the file had", ba.stored(str(MEMBERS)) == {"main": "pat-board"})
        check("read_strict never falls back: no file is {}", ba.read_strict(str(MEMBERS)) == {})

        # an unreadable members file (not JSON) stands in the same way; the strict reader refuses a bad addresses file
        MEMBERS.write_text("{broken"); ADDRESSES.write_text("{broken")
        check("a members file that is not JSON: the snapshot stands in", await sign_in("tok-known") == (200, KNOWN) and await health() == (200, "last-good, age 3600s"))
        check("an addresses file that is not JSON: stored gives the snapshot", ba.stored(str(MEMBERS)) == {"main": "pat-board"})
        try:
            ba.read_strict(str(MEMBERS)); strict = False
        except ba.AddressError:
            strict = True
        check("read_strict stays strict on a file it cannot read", strict)

        # too old, or no snapshot, or snapshots off: closed
        check("the maximum age is three days unless the config says otherwise", snap.max_age() == snap.DEFAULT_MAX_AGE == 3 * 86400, snap.max_age())
        clock[0] += 3 * 86400 - 3600
        check("a snapshot as old as the maximum age is still used", (await health())[0] == 200, await health())
        clock[0] += 1
        h = await health()
        check("a snapshot older than the maximum age: /healthz is 503 degraded and sign-in is an outage", h == (503, "degraded") and (await sign_in("tok-known"))[0] == 503, h)
        check("a snapshot older than the maximum age: the addresses are not used", ba.stored(str(MEMBERS)) == {})
        clock[0] -= 3 * 86400 + 1 - 3600
        check("the time back inside the age: used again", (await health())[0] == 200)
        for p in d.iterdir():
            p.unlink()
        check("no snapshot: /healthz is 503 and sign-in is an outage, never an admission", await health() == (503, "degraded") and (await sign_in("tok-known"))[0] == 503 and (await sign_in("tok-stranger"))[0] == 503)
        MEMBERS.unlink(); ADDRESSES.unlink()

        # the file comes back
        write_members({KNOWN: {"boards": ["main"], "emails": [KNOWN]}}); write_addresses({"main": "pat-two"})
        check("the file back: /healthz is ok and the file's content applies", await health() == (200, "ok") and ba.stored(str(MEMBERS)) == {"main": "pat-two"} and await sign_in("tok-known") == (200, KNOWN))
        write_members({"someone@example.invalid": ["main"]})
        check("the file back, KNOWN removed from it: refused as a member at once", signin_held(svc, KNOWN) == (KNOWN, False))

        # a process that does not serve writes nothing; the doctor's reading names the file as unusable even when the copy stands in
        write_members({KNOWN: {"boards": ["main"], "emails": [KNOWN]}}); await health()
        before = {p.name: p.read_text() for p in d.iterdir()}
        snap._SERVING = False
        write_members({KNOWN: {"boards": ["main"], "emails": [KNOWN]}, "newer@example.invalid": ["main"]})
        ffiles.read_members(str(MEMBERS)); clock[0] += 500; ffiles.read_members(str(MEMBERS))
        check("a process that does not serve writes no snapshot (a doctor or a dry run)", {p.name: p.read_text() for p in d.iterdir()} == before)
        snap.serving()
        MEMBERS.unlink()
        why = ffiles.members_file_fault(str(MEMBERS))
        check("the doctor's reading: the file is named unusable and the copy said to stand in", "cannot be read" in why and "last-good copy stands in" in why, why)
        write_members({KNOWN: ["main"]})
        check("the doctor's reading: a good file is no fault", ffiles.members_file_fault(str(MEMBERS)) == "")

        # the max age setting: 0 turns the snapshots off; a larger one keeps an older one
        write_members({KNOWN: {"boards": ["main"], "emails": [KNOWN]}}); await health(); MEMBERS.unlink()
        check("the last-good copy of the last read stands in again", (await health())[0] == 200)
        cfgmod.CFG["registry_snapshot"] = {"max_age_seconds": 0}
        check("max_age_seconds = 0: no fallback, /healthz 503", snap.max_age() == 0 and await health() == (503, "degraded"))
        cfgmod.CFG["registry_snapshot"] = {"max_age_seconds": 400000}
        clock[0] += 300000
        check("max_age_seconds = 400000: a snapshot 300000 s old is used", snap.max_age() == 400000 and (await health())[0] == 200)
        cfgmod.CFG["registry_snapshot"] = {"max_age_seconds": "soon"}
        check("a setting that is no number reads as the default", snap.max_age() == snap.DEFAULT_MAX_AGE)
    finally:
        await http.aclose(); await svc.aclose()


def signin_held(svc, email):
    return svc.identity_of(email)


def main():
    board = Board()
    try:
        asyncio.run(go(board))
    finally:
        board.stop()


if __name__ == "__main__":
    try:
        main()
    except BaseException as e:      # noqa: BLE001
        traceback.print_exc(); fails.append(f"crash: the run: {type(e).__name__}")
    print(("ok" if not fails else "FAILED") + f": registry snapshot scenario, {len(ran)} checks" + (f", {len(fails)} failed" if fails else ""), flush=True)
    sys.exit(1 if fails else 0)
