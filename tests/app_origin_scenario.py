"""Scenario test for the app's page address (`[sala_app] origins`, web/app_origin.py `from_own_page`) through the real routes, with a two-host fixture: every request is addressed to the
board's own host (the Host header of the board) while its Origin or Referer names a different, listed host (the address the Android app shows the same pages from). Only sala's verify call is
faked (what sala says of an app cookie); the cookie values are made-up words, the members and addresses are made up, no network.

Covers, for each route the shared check guards (answers: POST /items/<n>/answer; memo_files: POST /items/<n>/files-up/<token>; ui_api: POST /prefs/lang and POST /landed/clear;
send_log: POST /items/<n>/send-report):
  * the board's own Origin passes as before (no app cookie needed);
  * a listed other-host Origin with an app cookie that sala vouches for, of an admin, passes (a listed Referer with no Origin counts the same);
  * a listed Origin with no cookie, or with a cookie sala refuses, is a 403 and nothing is written;
  * a listed Origin with a valid cookie of a member who is not an admin is a 403;
  * an Origin that is not listed (another site, a subdomain, the board's own Host named as an Origin) is a 403;
  * an http:// Origin is a 403 even when its https twin is listed (and an http:// entry in the list is not read);
  * `null`, or neither Origin nor Referer, is a 403;
  * the Host header is never read: whatever Host a request carries (the app's own, another, an unlisted origin's own), a listed Origin with an admin's app cookie passes, a listed Origin with no
    cookie is a 403, and an unlisted Origin is a 403 even when the Host is that Origin's host or the board's;
  * the default config (no `origins` key, or no `[sala_app]` table, or `[sala_app]` with no relay address) behaves as before the table: the app's Origin is a 403 even with a valid cookie, the board's own passes.

    tests/run-suite app_origin     -> exit 0 / 1"""
import json, logging, os, pathlib, re, subprocess, sys, time

SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _scratch, _instance
sys.path.insert(0, STACK)
tmp = _scratch.mkdtemp(prefix="app-origin-"); T = pathlib.Path(tmp)
BOARD = "https://board.example.org"            # the board's own address ([auth] base_url): the Host every request below carries
APP_ORIGIN = "https://app.example.test"        # the other host: where the app shows the board's pages from
ADMIN, MEMBER = "oliver@example.org", "dana@example.org"
GOOD_ADMIN, GOOD_MEMBER, BAD = "app-cookie-admin", "app-cookie-member", "app-cookie-refused"
fails, ran = [], []


def check(name, cond, got=None):
    ran.append(name); print(("ok   " if cond else "FAIL ") + name + ("" if cond or got is None else f": {str(got)[:500]}"), flush=True)
    if not cond: fails.append(name)


toml = _instance.apply(_instance.base_toml())
toml = toml.replace('session_links = "~/.local/state/salamander/fleet"', 'session_links = ""', 1); assert 'session_links = ""' in toml
for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"),
                 ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"), ("project_touch", f"{tmp}/touch"), ("rules", f"{tmp}/RULES.md"), ("timezone", "Asia/Dubai")):
    toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
toml = _instance.set_person(toml)
for pat, rep in ((r'(?m)^prefixes = .*$', 'prefixes = ["[home] "]'), (r'(?m)^board_url = "[^"]*"', f'board_url = "{BOARD}"'),
                 (r'(?m)^base_url = "[^"]*"', f'base_url = "{BOARD}"'),
                 (r'(?m)^emails = \[[^\]]*\]', f'emails = ["{ADMIN}"]'), (r'(?m)^ui_open = true', 'ui_open = false')):
    toml, n = re.subn(pat, rep, toml); assert n == 1, pat
toml += f'\n[[members]]\nname = "Dana"\nemails = ["{MEMBER}"]\n'      # a second member, not an admin (the first member runs the board)
(T / "stackshot.toml").write_text(toml, encoding="utf-8")
(T / "RULES.md").write_text("# rules\n\n" + "- a rule the connector serves, long enough to count as a rulebook.\n" * 20, encoding="utf-8")
os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off", STACKSHOT_FLEET_DIR=f"{tmp}/fleet"); os.environ.pop("STACKSHOT_URL", None)
for d in ("store/a", "fleet/a", "state/site", "state/anchor-hub", "brain/projects", "secrets"): (T / d).mkdir(parents=True)
OWNER = "00000000-0000-4000-8000-000000000001"
now = time.time()
(T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "testbox", "claude": "1.0.0"}))
(T / "fleet/a/sessions.json").write_text(json.dumps({OWNER: {"name": "home-here", "machine": "a", "seen": now}}))
(T / "store/projects.json").write_text(json.dumps({"pages": {"projects/alpha": {"title": "Alpha", "name": "Alpha", "org": "home", "tags": [], "type": "project",
                                                                                "session": "home-here", "status": "active", "board": [], "board_open": 0}}}))
ASK = "Decide: whether to ship · Recommend: ship · Stakes: none either way · By: no date"
OPTS = [{"label": "Ship", "line": "Ship it now", "recommended": True}, {"label": "Wait", "line": "Wait a week", "recommended": False}]
NITEMS = 150


def item(i, **meta):
    (T / f"store/a/{i}.json").write_text(json.dumps({"id": str(i), "subject": f"[home] item a{i}", "description": "A thing. It lives here. Done when it works.",
                                                     "status": "open", "updated": now - 3600, "state_updated": now - 3600, "confirmed": now - 3600,
                                                     "metadata": {"owner": OWNER, "project": "projects/alpha", "next": "the next step", **meta}}))


for i in range(1, NITEMS + 1): item(i, needs=["decision"], ask=ASK, options=OPTS)
(T / "store/next-id").write_text("200"); (T / "store/anchors.json").write_text("{}")
(T / "brain/projects/alpha.md").write_text("---\ntitle: Alpha\n---\n\n# Alpha\n")
def git(*a): subprocess.run(["git", "-C", str(T / "store"), *a], check=True, capture_output=True)
git("init", "-q"); git("config", "user.email", "t@example.org"); git("config", "user.name", "t"); git("add", "-A"); git("commit", "-q", "-m", "fixture")

logging.disable(logging.INFO)
from starlette.testclient import TestClient
from stackshot.core import config as _cfg
from stackshot.core import sala_app_config as _sac
from stackshot.web import server, sala_owner as _sala, answers as _web_answers
from stackshot.web import publish as _web_publish, page_debts as _web_page_debts
from stackshot.web.tools import anchors as _wt_anchors, route as _wt_route
from stackshot.web.auth import signin as _signin
from stackshot.service import telling
_web_publish._publish = _wt_anchors._publish = _wt_route._publish = lambda: None
_web_page_debts._owing_note = lambda debtor: ""
telling.tell_woken = lambda *a, **k: None

UI = {e: f"{_signin._UI_COOKIE}={_signin._ui_sign(json.dumps({'email': e, 'exp': time.time() + 3600}))}" for e in (ADMIN, MEMBER)}
VERDICT = {GOOD_ADMIN: ADMIN, GOOD_MEMBER: MEMBER}


async def _fake_verify(value, settings=None):      # the one fake: what sala says of an app cookie
    return _sala.Verdict("ok", VERDICT[value], 4102444800) if value in VERDICT else _sala.NO
_was_verify = _sala.verify; _sala.verify = _fake_verify
_was_cfg = {k: _cfg.CFG.get(k) for k in ("sessions_proxy", "sala_app")}
PROXY = {"url": "https://127.0.0.1:9", "host": "sessions.example.test", "key_file": f"{tmp}/none.key"}
_cfg.CFG["sessions_proxy"] = PROXY
LISTED = {"origins": [APP_ORIGIN, "http://plain.example.test"]}
_cfg.CFG["sala_app"] = LISTED

next_item = iter(range(1, NITEMS + 1))
def key(): return f"a{next(next_item)}"
def tok(k, who=ADMIN): return _web_answers._answer_token(who, k)
def recorded(k): return "answers" in json.loads((T / f"store/a/{k[1:]}.json").read_text())["metadata"]


try:
    with TestClient(server.mcp.http_app(), base_url=BOARD) as c:
        def post(path, origin, who=ADMIN, app=None, referer=None, data=None, js=None, raw=None, host="board.example.org"):
            h = {"Host": host, "Cookie": UI[who] + (f"; __Host-sala_app={app}" if app is not None else "")}
            if origin is not None: h["Origin"] = origin
            if referer is not None: h["Referer"] = referer
            if js is not None: return c.post(path, json=js, headers=h, follow_redirects=False)
            if raw is not None: return c.post(path, content=raw, headers=h, follow_redirects=False)
            return c.post(path, data=data, headers=h, follow_redirects=False)

        # one entry per swapped caller: (name, a request builder that takes the origin arguments, the status of a pass, the proof it did what it does)
        def answers_call(**kw):
            k = key(); r = post(f"/items/{k}/answer", data={"token": tok(k, kw.get("who", ADMIN)), "choice": "Ship"}, **kw); return r, recorded(k)
        def memo_call(**kw):
            k = key(); r = post(f"/items/{k}/files-up/{tok(k, kw.get('who', ADMIN))}?name=n.txt", raw=b"hello", **kw); return r, r.status_code == 201
        def ui_call(**kw):
            r = post("/prefs/lang", js={"lang": "en"}, **kw); return r, r.status_code == 200
        def landed_call(**kw):
            r = post("/landed/clear", data={"keys": "x"}, **kw); return r, r.status_code != 403
        def send_log_call(**kw):
            k = key(); r = post(f"/items/{k}/send-report", data={"surface": "home-card", "reason": "network"}, **kw); return r, r.status_code == 204
        CALLERS = {"answers": (answers_call, 303), "memo_files": (memo_call, 201), "ui_api prefs": (ui_call, 200), "ui_api landed": (landed_call, None), "send_log": (send_log_call, 204)}

        for name, (call, ok) in CALLERS.items():
            def passes(gate_only=False, **kw):      # gate_only: the origin check let it through (not a 403); what the route then does for this member is its own business
                r, did = call(**kw)
                if gate_only: return r.status_code != 403, r.status_code
                return (r.status_code == ok if ok else r.status_code != 403) and did, r.status_code
            def refused(**kw):
                r, did = call(**kw); return r.status_code == 403 and not did, r.status_code
            # (1) the board's own address, as before the table
            r1 = passes(origin=BOARD)
            check(f"{name}: (1) the board's own Origin passes with no app cookie", r1[0], r1[1])
            # (2) a listed other host + valid app cookie of an admin
            r2 = passes(origin=APP_ORIGIN, app=GOOD_ADMIN)
            check(f"{name}: (2) a listed other-host Origin with a valid admin app cookie passes", r2[0], r2[1])
            r2b = passes(origin=None, referer=APP_ORIGIN + "/items/a1", app=GOOD_ADMIN)
            check(f"{name}: (2) with no Origin, a listed Referer counts like the Origin", r2b[0], r2b[1])
            # (3) listed origin, no cookie / a cookie sala refuses
            r3 = refused(origin=APP_ORIGIN); r3b = refused(origin=APP_ORIGIN, app=BAD)
            check(f"{name}: (3) a listed Origin with no app cookie, or one sala refuses, is a 403", r3[0] and r3b[0], (r3[1], r3b[1]))
            # (4) listed origin + valid cookie, but a member who is not an admin
            r4 = refused(origin=APP_ORIGIN, who=MEMBER, app=GOOD_MEMBER)
            check(f"{name}: (4) a listed Origin with a valid cookie of a non-admin member is a 403", r4[0], r4[1])
            r4b = passes(gate_only=True, origin=BOARD, who=MEMBER)
            check(f"{name}: (4) the same member from the board's own address still passes", r4b[0], r4b[1])
            # (5) not listed
            r5 = [refused(origin=o, app=GOOD_ADMIN) for o in ("https://evil.example.net", "https://sub.app.example.test", "https://app.example.test:8443", "https://board.example.org.evil.example.net")]
            check(f"{name}: (5) an Origin that is not listed (another site, a subdomain, another port, a lookalike) is a 403 with a valid cookie", all(x[0] for x in r5), [x[1] for x in r5])
            # (6) http even if listed
            r6 = refused(origin="http://app.example.test", app=GOOD_ADMIN); r6b = refused(origin="http://plain.example.test", app=GOOD_ADMIN)
            r6c = refused(origin=None, referer="http://app.example.test/items/a1", app=GOOD_ADMIN)
            check(f"{name}: (6) an http:// Origin or Referer is a 403 even when its https twin is listed, or the http:// address itself is listed", r6[0] and r6b[0] and r6c[0], (r6[1], r6b[1], r6c[1]))
            # (7) null or nothing
            r7 = refused(origin="null", app=GOOD_ADMIN); r7b = refused(origin=None, app=GOOD_ADMIN)
            check(f"{name}: (7) Origin null, or neither Origin nor Referer, is a 403 even with a valid cookie", r7[0] and r7b[0], (r7[1], r7b[1]))
            # (7b) the Host header is never read: only the Origin (or Referer) is judged
            for hostname in ("app.example.test", "other.example.net", "board.example.org"):
                rh = passes(origin=APP_ORIGIN, app=GOOD_ADMIN, host=hostname)
                check(f"{name}: (7b) a listed Origin with a valid admin cookie passes under Host {hostname}", rh[0], rh[1])
                rh2 = refused(origin=APP_ORIGIN, host=hostname)
                check(f"{name}: (7b) a listed Origin with no cookie is a 403 under Host {hostname}", rh2[0], rh2[1])
            rh3 = [refused(origin="https://evil.example.net", app=GOOD_ADMIN, host=hostname) for hostname in ("evil.example.net", "board.example.org", "app.example.test")]
            check(f"{name}: (7b) an unlisted Origin is a 403 with a valid admin cookie, whether the Host is its own host, the board's or the app's", all(x[0] for x in rh3), [x[1] for x in rh3])


        # (8) the default config
        check("(8) the config's origins are only the full https ones", _sac.settings().origins == (APP_ORIGIN,), _sac.settings().origins)
        for label, table in (("no `origins` key", {}), ("no [sala_app] table", None)):
            if table is None: _cfg.CFG.pop("sala_app", None)
            else: _cfg.CFG["sala_app"] = table
            for name, (call, ok) in CALLERS.items():
                r, did = call(origin=APP_ORIGIN, app=GOOD_ADMIN)
                r0, did0 = call(origin=BOARD)
                check(f"{name}: (8) with {label}, the app's Origin is a 403 even with a valid admin cookie, and the board's own Origin passes",
                      r.status_code == 403 and not did and r0.status_code != 403 and did0, (r.status_code, r0.status_code))
        _cfg.CFG["sala_app"] = LISTED; _cfg.CFG.pop("sessions_proxy", None)
        r, did = answers_call(origin=APP_ORIGIN, app=GOOD_ADMIN)
        check("(8) origins listed but the relay has no address ([sessions_proxy] unset): the app's Origin is a 403", r.status_code == 403 and not did, r.status_code)
        _cfg.CFG.pop("sala_app", None)
        r, did = answers_call(origin=APP_ORIGIN, app=GOOD_ADMIN)
        check("(8) neither [sessions_proxy] nor [sala_app]: the app's Origin is a 403", r.status_code == 403 and not did, r.status_code)
finally:
    _sala.verify = _was_verify
    for k, v in _was_cfg.items():
        if v is None: _cfg.CFG.pop(k, None)
        else: _cfg.CFG[k] = v

print(("ok" if not fails else "FAILED") + f": app origin scenario, {len(ran)} checks" + (f", {len(fails)} failed" if fails else "")); sys.stdout.flush(); os._exit(1 if fails else 0)
