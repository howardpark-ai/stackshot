"""anchor_signins_scenario: anchor reads are scoped to the board's own sign-ins. The anchors service signs in as the instance's first member, so it reads for the instance's own board and for a
board that lists that person among its members, and for no other: such a board's anchors are refused when added and dropped, with a log line, when read.

Offline and hermetic: real files in a scratch folder, made-up people and addresses, an isolated HOME. Every board but the last two reads its members from one front door members file.
"""
import json, logging, os, pathlib, re, subprocess, sys

SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _scratch, _instance, _stored_roles

OPERATOR, OTHER, APART = "olive@example.org", "pat@example.org", "sam@example.net"
PROJECT = "projects/alpha"
# every kind the anchors service reads: a mailbox named, no mailbox named, a thread, a file, a channel, a direct message, a page, a pull request, releases, notifications
EVERY = [f"gmail:q@{OPERATOR}:invoice", "gmail:q:invoice", "gmail:18c2f0a9b1d4e7f3", "drive:1AbCdEfGhIjKlMn", "slack:C0123ABCD", "slack:D0123ABCD",
         "notion:0123456789abcdef0123456789abcdef", "github:acme/widgets#7", "github:acme/widgets@releases", "github:acme/widgets@notifications"]
SHARED_OK = ["slack:C0123ABCD", "notion:0123456789abcdef0123456789abcdef", "github:acme/widgets#7", "github:acme/widgets@releases"]      # what a shared board may hold (before [consent] slack_channels_from)
PR = "https://github.com/acme/widgets/pull/12"


def server_side(who: str) -> None:
    """Run as one board's server (STACKSHOT_CONFIG): every way an anchor is added, then what was stored, as one JSON line."""
    sys.path.insert(0, STACK); logging.disable(logging.CRITICAL)
    from stackshot.web import server  # noqa: F401
    from stackshot.web import publish as _web_publish
    from stackshot.web.routes import client_api
    from stackshot.web.tools import anchors as tool, route as route_tool
    from stackshot.anchors import anchors as anc
    from stackshot.service import pr_link, wait_gates
    _web_publish._publish = tool._publish = route_tool._publish = lambda: None
    stored = lambda: [e["url"] for e in anc.load().get(PROJECT, [])]
    out: dict = {}

    def said(fn) -> str:
        try:
            return f"OK {fn()}"
        except Exception as e:  # noqa: BLE001
            return f"REFUSED {e}"

    anc.save({})
    out["tool"] = {u: said(lambda: tool._anchors(PROJECT, add=[u], who=who)) for u in EVERY}
    out["after_tool"] = stored()
    anc.save({})
    status, body = client_api._client_anchor_add("box-a", {"project": PROJECT, "add": [PR], "sender": "home-beta-main"})
    out["client"] = [status, body]
    out["after_client"] = stored()
    anc.save({})
    store = anc.load()
    anc.add(store, PROJECT, EVERY, None, by="t", account_ok=True)      # the server's own passes store through this one function
    out["direct"] = [e["url"] for e in store.get(PROJECT, [])]
    out["pr_link"] = bool(pr_link._link({"repo": "acme/widgets", "n": 12}, {"gid": "a1", "metadata": {"project": PROJECT}}, 1.0))
    out["after_pr_link"] = stored()
    anc.save({})
    out["wait"] = said(lambda: wait_gates._anchor_wait_gate({}, {"wait_kind": "anchor", "wait_anchor": "https://github.com/acme/widgets/pull/99", "project": PROJECT}, creating=True))
    anc.save({PROJECT: [{"url": u, "items": None, "added": 1, "by": "t"} for u in ("gmail:q:invoice", "github:acme/widgets#7")]})
    said(lambda: tool._anchors(PROJECT, remove=["gmail:q:invoice"], who=who))
    out["after_remove"] = stored()
    anc.save({})
    item = pathlib.Path(anc.STORE) / "a" / "1.json"
    item.write_text(json.dumps({"id": 1, "status": "open", "subject": "s", "metadata": {"project": PROJECT, "anchors": [PR]}}))
    anc.migrate()
    kept = json.loads(item.read_text())["metadata"].get("anchors", [])
    out["migrate"] = {"item": kept, "list": stored()}
    item.unlink()
    print("RESULT " + json.dumps(out))


if len(sys.argv) > 2 and sys.argv[1] == "--server":
    server_side(sys.argv[2])
    sys.exit(0)

T = pathlib.Path(_scratch.mkdtemp(prefix="anchor-signins-"))
os.environ["HOME"] = str(T / "home")
MAIN = T / "home/.config/stackshot"      # the instance config's own folder (config.INSTANCE_CONFIG)
MAIN.mkdir(parents=True)
MEMBERS = T / "members.json"
MEMBERS.write_text(json.dumps({"Olive": {"boards": ["olive-hub", "olive-own", "olive-team"], "emails": [OPERATOR]},
                               "Pat": {"boards": ["pat-own", "olive-team"], "emails": [OTHER]}}))
BASE = _instance.apply(_instance.base_toml())
BASE = BASE.replace('session_links = "~/.local/state/salamander/fleet"', 'session_links = ""', 1); assert 'session_links = ""' in BASE


def make_board(root: pathlib.Path, kind: str, urls: list, door: str = "", emails: "list | None" = None, extra: str = "") -> pathlib.Path:
    for d in ("store/a", "state/anchor-hub", "secrets", "touch", "repo", "brain/projects"):
        (root / d).mkdir(parents=True, exist_ok=True)
    t = BASE if emails is None else _instance.set_emails(BASE, emails)
    for key, val in (("repo", root), ("store", root / "store"), ("markdown", root / "board.md"), ("brain", root / "brain"), ("state", root / "state"), ("secrets", root / "secrets"), ("project_touch", root / "touch")):
        t, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', t); assert n == 1, key
    t, n = re.subn(r'(?m)^prefixes = .*$', 'prefixes = ["[work] ", "[home] "]', t); assert n == 1
    t, n = re.subn(r'(?m)^kind = "shared"[^\n]*\n', f'kind = "{kind}"\n', t, count=1); assert n == 1
    if door:
        t += f'\n[behind_frontdoor]\nmembers_file = "{MEMBERS}"\nboard_name = "{door}"\n'
    (root / "stackshot.toml").write_text(t + extra, encoding="utf-8")
    page = {"title": "Alpha", "name": "Alpha", "org": "home", "tags": [], "type": "project", "name_line": "home-beta", "agents": {"home-beta-main": "talks"}, "status": "active",
            "board": [], "board_row": False, "updated": 1, "mirror": "https://example.invalid/alpha"}
    (root / "store/projects.json").write_text(json.dumps({"pages": {PROJECT: page}}))
    _stored_roles.backfill(root / "store")
    (root / "brain/projects/alpha.md").write_text("---\ntitle: Alpha\n---\n\n# Alpha\n")
    (root / "store/next-id").write_text("10")
    (root / "store/anchors.json").write_text(json.dumps({PROJECT: [{"url": u, "items": None, "added": 1, "by": "t"} for u in urls]}))
    return root


BOARDS = T / "boards"
make_board(MAIN, "personal", [], door="olive-hub", extra=f'\n[board_create]\nboards_dir = "{BOARDS}"\n')
make_board(BOARDS / "olive-own", "personal", EVERY, door="olive-own")
make_board(BOARDS / "olive-team", "shared", EVERY, door="olive-team")
make_board(BOARDS / "pat-own", "personal", EVERY, door="pat-own")            # another person's board behind the same front door
make_board(BOARDS / "sam-own", "personal", EVERY, emails=[APART])            # a board of its own config, with its own person
make_board(BOARDS / "no-address", "personal", EVERY, emails=[])              # nobody to compare: refused, not guessed
(T / "fleet/a").mkdir(parents=True)
(T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "testbox", "claude": "1.0.0"}))
(T / "fleet/a/sessions.json").write_text(json.dumps({}))
os.environ.update(STACKSHOT_CONFIG=str(MAIN / "stackshot.toml"), STACKSHOT_AUTH="off", STACKSHOT_FLEET_DIR=str(T / "fleet"))
os.environ.pop("STACKSHOT_URL", None)
os.environ.pop("ANCHOR_HUB_ALLOW_SELF", None)
sys.path.insert(0, STACK)

fails, ran = [], []


def check(name, cond, got=None):
    ran.append(name)
    if not cond:
        fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:900]}" if got is not None else ""))


# ---- the read side: what the anchors service would watch and deliver for each board
from stackshot.anchors.anchorhub import core

warned: list = []


class Keep(logging.Handler):
    def emit(self, record):
        warned.append(record.getMessage())


core.log.addHandler(Keep(level=logging.WARNING))
core.load_bindings()
got = {name: sorted(bb) for name, bb in core._BOARD_BINDINGS.items()}
check("read: every board is listed", set(got) == {"olive-own", "olive-team", "pat-own", "sam-own", "no-address"}, got)
check("read: the operator's own personal board keeps every kind", got.get("olive-own") == sorted(EVERY), got.get("olive-own"))
check("read: a shared board the operator is on keeps what it held, and no person's own account", got.get("olive-team") == sorted(SHARED_OK), got.get("olive-team"))
for name in ("pat-own", "sam-own", "no-address"):
    check(f"read: {name} gets nothing, of any kind", got.get(name) == [], got.get(name))
    check(f"read: {name} has no route to deliver through", not any(r.get("board") == name for rs in core._ROUTES.values() for r in rs))
    check(f"read: the skip of {name} is logged", any(name in m for m in warned), warned)
n = len(warned)
core.load_bindings()
check("read: an unchanged skip is not logged again", len(warned) == n, warned[n:])


# ---- the add side: each board's own server
def server(conf: pathlib.Path, who: str):
    r = subprocess.run([sys.executable, os.path.abspath(__file__), "--server", who], env={**os.environ, "STACKSHOT_CONFIG": str(conf)}, capture_output=True, text=True, timeout=300)
    line = next((x for x in r.stdout.splitlines() if x.startswith("RESULT ")), None)
    if r.returncode or line is None:
        check(f"server side of {conf.parent.name} ran", False, (r.stderr or r.stdout)[-2000:])
        return None, r.stderr
    return json.loads(line[len("RESULT "):]), r.stderr


for name, who in (("pat-own", OTHER), ("sam-own", APART), ("no-address", "you@example.com")):
    out, err = server(BOARDS / name / "stackshot.toml", who)
    if out is None:
        continue
    check(f"add: {name}: the anchors tool refuses every kind", all(v.startswith("REFUSED") for v in out["tool"].values()), out["tool"])
    check(f"add: {name}: and stores nothing", out["after_tool"] == [], out["after_tool"])
    check(f"add: {name}: the refusal is logged", "anchors: add refused" in err, err[-600:])
    check(f"add: {name}: the client route refuses too", out["client"][0] == 400 and out["after_client"] == [], out["client"])
    check(f"add: {name}: the one function that stores an anchor stores none", out["direct"] == [], out["direct"])
    check(f"add: {name}: the pull request link pass adds nothing", out["pr_link"] is False and out["after_pr_link"] == [], out)
    check(f"add: {name}: an anchor wait is refused without telling to add the anchor", out["wait"].startswith("REFUSED") and "Add the anchor first" not in out["wait"] and "Do not anchor here" in out["wait"], out["wait"])
    check(f"add: {name}: a removal still works", out["after_remove"] == ["github:acme/widgets#7"], out["after_remove"])
    check(f"add: {name}: the old-field move keeps the link on its item", out["migrate"] == {"item": [PR], "list": []}, out["migrate"])

for name, conf in (("olive-hub", MAIN), ("olive-own", BOARDS / "olive-own")):
    out, _ = server(conf / "stackshot.toml", OPERATOR)
    if out is None:
        continue
    check(f"add: {name}: the operator still adds every kind", all(v.startswith("OK") for v in out["tool"].values()) and len(out["after_tool"]) == len(EVERY), out["tool"])
    check(f"add: {name}: the client route and the direct store still work", out["client"][0] == 200 and out["after_client"] == [PR] and len(out["direct"]) == len(EVERY), out["client"])

out, _ = server(BOARDS / "olive-team" / "stackshot.toml", OTHER)
if out is not None:
    check("add: a shared board the operator is on keeps its rules for another member", all(v.startswith("OK" if u in SHARED_OK else "REFUSED") for u, v in out["tool"].items()), out["tool"])

print(f"{len(ran) - len(fails)}/{len(ran)} checks passed")
sys.exit(1 if fails else 0)
