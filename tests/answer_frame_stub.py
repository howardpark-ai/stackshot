"""A throwaway server for the answer frame, for a test only: the board's own server in this process over plain http, a temporary config, sample items and one made-up person,
for a phone web view or an emulator to load. It is no part of the server: nothing under stackshot/ imports it and no setting reaches it, so a live server cannot be switched into it.

    uv run --locked --project . --only-group tests python tests/answer_frame_stub.py [--port 8765] [--host 127.0.0.1]

It listens on 127.0.0.1:<port>. `--host` is the name or address the client reaches it by (an emulator has its own address for its host: pass that one): the board's address is http://<host>:<port>, so the
cookie is not Secure and an answer posted from a page at that address is accepted. It prints `ready <address of the first item's frame>` once it serves, and runs until it is stopped.

    GET /items/1/answer-frame?lang=en   one press answers: Wait, Ship or Drop
    GET /items/2/answer-frame?lang=en   the answer sends a draft: a pick, then Confirm
    a frame asked with no sign-in       302 to /stub/sign-in, which signs in the made-up person and comes back
    GET /stub/record/<n>                {"item": <n>, "person": {"id", "email"}, "answers": [{"choice", "by", "via", "ts"}]}: `by` is the id of who answered

Everything it wrote is removed when it stops (SIGTERM or Ctrl-C)."""
import argparse, json, logging, os, pathlib, re, subprocess, sys, threading, time
SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
sys.path[:0] = [SCR, STACK]
import _scratch, _instance, _env

ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
ap.add_argument("--port", type=int, default=8765)
ap.add_argument("--host", default="127.0.0.1")
args = ap.parse_args()
if not re.fullmatch(r"[A-Za-z0-9.-]+", args.host): ap.error("--host is a name or an address, with no scheme or port")

BOARD = f"http://{args.host}:{args.port}"
OTHER, PERSON, NAME = "oliver@example.org", "pat@example.org", "Pat"
tmp = _scratch.mkdtemp(prefix="framestub-"); T = pathlib.Path(tmp)
toml = _instance.apply(pathlib.Path(STACK, "stackshot.example.toml").read_text(encoding="utf-8"))
toml = toml.replace('session_links = "~/.local/state/salamander/fleet"', 'session_links = ""', 1); assert 'session_links = ""' in toml
for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"),
                 ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"), ("project_touch", f"{tmp}/touch"), ("rules", f"{tmp}/RULES.md"), ("timezone", "Asia/Dubai")):
    toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
for pat, rep in ((r'(?m)^prefixes = .*$', 'prefixes = ["[home] "]'), (r'(?m)^board_url = "[^"]*"', f'board_url = "{BOARD}"'),
                 (r'(?m)^base_url = "[^"]*"', f'base_url = "{BOARD}"'), (r'(?m)^ui_open = true', 'ui_open = false')):
    toml, n = re.subn(pat, rep, toml); assert n == 1, pat
toml = _instance.drop_members(toml) + f'\n[[members]]\nname = "Oliver"\nemails = ["{OTHER}"]\n\n[[members]]\nname = "{NAME}"\nemails = ["{PERSON}"]\n'
(T / "stackshot.toml").write_text(toml, encoding="utf-8")
(T / "RULES.md").write_text("# rules\n\n" + "- a rule the connector serves, long enough to count as a rulebook.\n" * 20, encoding="utf-8")
# set before the server is imported: whatever the caller's environment names, this process reads only its own temporary board
os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off", STACKSHOT_FLEET_DIR=f"{tmp}/fleet"); os.environ.pop("STACKSHOT_URL", None)
for d in ("store/g", "fleet/a", "state/site", "brain/projects", "secrets"): (T / d).mkdir(parents=True)
OWNER = "00000000-0000-4000-8000-000000000001"
now = time.time()
(T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "testbox", "claude": "1.0.0"}))
(T / "fleet/a/sessions.json").write_text(json.dumps({OWNER: {"name": "home-here", "machine": "a", "seen": now}}))
(T / "store/projects.json").write_text(json.dumps({"pages": {"projects/alpha": {"title": "Alpha", "name": "Alpha", "org": "home", "tags": [], "type": "project",
                                                                                "session": "home-here", "status": "active", "board": [], "board_open": 0}}}))
OPTS = [{"label": "Wait", "line": "Wait for the next release", "recommended": False}, {"label": "Ship", "line": "Ship it now", "recommended": True},
        {"label": "Drop", "line": "Drop the feature", "recommended": False}]


def item(i, **more):
    meta = {"owner": OWNER, "project": "projects/alpha", "next": "the next step", "needs": ["decision"], "options": OPTS,
            "ask": f"Decide: {NAME} to ship the sample feature or not · Recommend: ship · Stakes: none either way · By: no date", **more}
    (T / f"store/g/{i}.json").write_text(json.dumps({"id": str(i), "subject": f"[home] Sample item {i}", "description": "Sample data.", "status": "open",
                                                     "updated": now - 3600, "state_updated": now - 3600, "confirmed": now - 3600, "metadata": meta}))


item(1)
item(2, draft="Dear sample,\nthe text this answer sends.")
(T / "store/next-id").write_text("10"); (T / "store/anchors.json").write_text("{}")
(T / "brain/projects/alpha.md").write_text("---\ntitle: Alpha\n---\n\n# Alpha\n")
git = lambda *a: subprocess.run(["git", "-C", str(T / "store"), "-c", "user.name=t", "-c", "user.email=t@example.invalid", *a], check=True, capture_output=True)
git("init", "-q"); git("add", "-A"); git("commit", "-q", "-m", "fixture")

logging.disable(logging.INFO)
import uvicorn
from starlette.requests import Request
from starlette.responses import JSONResponse, PlainTextResponse, RedirectResponse
from stackshot.web import server, uiprefs
from stackshot.web import page_debts
from stackshot.web.auth import signin
from stackshot.service import answer as answer_svc

_env.no_publish()
page_debts._owing_note = lambda debtor: ""
_env.notices()
answer_svc._answer_deliver = lambda *a, **k: []      # nothing leaves this process
uiprefs.set_frame_origins(PERSON, ["https://parent.example.invalid"])      # a person with no origin of their own has no frame at all
board = server.mcp.http_app()


async def app(scope, receive, send):
    """The board's app, with the stub's two addresses and the way to the stub sign-in in front of it."""
    if scope["type"] != "http" or scope["method"] != "GET":
        return await board(scope, receive, send)
    request, path = Request(scope), scope["path"]
    if path == "/stub/sign-in":
        back = request.query_params.get("next") or ""
        if not re.fullmatch(r"/(?!/)[A-Za-z0-9_./?=&%-]*", back):
            return await PlainTextResponse("next = a path on this server", status_code=400)(scope, receive, send)
        answer = RedirectResponse(back, status_code=302, headers={"Cache-Control": "no-store"})
        signin._ui_set_session(answer, PERSON, request=request)
        return await answer(scope, receive, send)
    if found := re.fullmatch(r"/stub/record/([0-9]{1,6})", path):
        file = T / f"store/g/{found[1]}.json"
        if not file.exists():
            return await PlainTextResponse("no such item", status_code=404)(scope, receive, send)
        answers = json.loads(file.read_text(encoding="utf-8"))["metadata"].get("answers") or []
        said = [{k: a.get(k) for k in ("choice", "by", "via", "ts")} for a in answers if a.get("kind") == "decision"]
        return await JSONResponse({"item": int(found[1]), "person": {"id": NAME, "email": PERSON}, "answers": said}, headers={"Cache-Control": "no-store"})(scope, receive, send)
    if re.fullmatch(r"/items/[0-9]+/answer-frame", path) and not signin._ui_email(request):
        from urllib.parse import quote
        query = scope.get("query_string", b"").decode("latin-1")
        back = path + ("?" + query if query else "")
        return await RedirectResponse("/stub/sign-in?next=" + quote(back, safe="/"), status_code=302, headers={"Cache-Control": "no-store"})(scope, receive, send)
    await board(scope, receive, send)


srv = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=args.port, log_level="warning", lifespan="on"))
thread = threading.Thread(target=srv.run, daemon=True); thread.start()
while not srv.started and thread.is_alive(): time.sleep(0.05)
if not srv.started: sys.exit("the stub server did not start")
print(f"ready {BOARD}/items/1/answer-frame?lang=en", flush=True)
try:
    while thread.is_alive(): thread.join(0.5)
except KeyboardInterrupt:
    srv.should_exit = True; thread.join(10)
