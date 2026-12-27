"""Scenario test for `POST /client/may-sign-in` (service/sign_in_check.py; docs/client-contract.md, *May this address sign in?*) - made-up data, a temp folder, the route through Starlette's test
client, no live store, no network.

Covers: a yes for the member marked admin and for no other; an unknown address; an unmarked list; records that cannot be read (503) and the last good copy; the machine token, a session's `sala` key and a sender the key is not;
that the sign-in key's pass opens that question and nothing else (one refusal for each thing another key's pass opens); bad bodies; the mark in `[[members]]`; the log line of every question; no line anywhere holding an address.

    tests/run-suite sign_in  -> exit 0 / 1"""
import contextlib, hashlib, io, json, logging, os, pathlib, re, secrets, sys, time, types

SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _scratch, _instance, _form_pass
sys.path.insert(0, STACK)
tmp = _scratch.mkdtemp(prefix="signin-"); T = pathlib.Path(tmp)
toml = _instance.apply(_instance.base_toml())
toml = toml.replace('session_links = "~/.local/state/salamander/fleet"', 'session_links = ""', 1); assert 'session_links = ""' in toml
for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"),
                 ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"), ("project_touch", f"{tmp}/touch"), ("rules", f"{tmp}/RULES.md")):
    toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
(T / "stackshot.toml").write_text(toml, encoding="utf-8")
(T / "RULES.md").write_text("# rules\n", encoding="utf-8")
os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off", STACKSHOT_FLEET_DIR=f"{tmp}/fleet"); os.environ.pop("STACKSHOT_URL", None)
for d in ("store/a", "fleet", "state/anchors", "brain/projects", "secrets", "touch"):
    (T / d).mkdir(parents=True)

from starlette.testclient import TestClient
from stackshot.core import config as cfg, frontdoor_files as files, members, registry_snapshot as snapshot
from stackshot.registry import reader
from stackshot.service import caller_pass, said_vouch
from stackshot.fleet import caller_keys
from stackshot.web import server, wiring  # noqa: F401  (installs the hooks)

fails, ran = [], []


def check(name, cond, got=None):
    ran.append(name)
    if not cond:
        fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:700]}" if got is not None else ""), flush=True)


ADA, BEA, CY = "member-a@example.org", "member-b@example.org", "stranger@example.org"
LIST = T / "members.json"


def listed(*marked, raw=None):
    """The front door's list: member-a first, member-b second, and a member of another board who is marked admin there."""
    members = {"member-a": {"boards": ["alpha"], "emails": [ADA]}, "member-b": {"boards": ["alpha"], "emails": [BEA]},
               "member-c": {"boards": ["beta"], "emails": ["member-c@example.org"], "admin": True}}
    for name in marked:
        members[name]["admin"] = True
    LIST.write_text(raw if raw is not None else json.dumps(members), encoding="utf-8")


cfg.CFG["behind_frontdoor"] = {"members_file": str(LIST), "board_name": "alpha"}
listed("member-b")
machine_token = secrets.token_urlsafe(32)
(T / "secrets/clients.json").write_text(json.dumps({"test-box": {"sha256": hashlib.sha256(machine_token.encode()).hexdigest(), "created": "2026-01-01T00:00:00+00:00"}}))
web, web_key = _form_pass.issue("sala-web")
session, session_key = _form_pass.issue("sala")
client = TestClient(server.mcp.http_app(), base_url="http://127.0.0.1")
seen = io.StringIO()      # everything written to stderr and stdout while questions are asked: the journal


class _Keep(logging.Handler):
    def emit(self, record):
        seen.write(self.format(record) + "\n")


logging.getLogger().addHandler(_Keep()); logging.getLogger().setLevel(logging.DEBUG)


def ask(address, token=web, sender="sala-web", door="app", raw=None):
    with contextlib.redirect_stderr(seen), contextlib.redirect_stdout(seen):
        r = client.post("/client/may-sign-in", headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
                        content=raw if raw is not None else json.dumps({"sender": sender, "address": address, "door": door}))
    return r.status_code, r.json()


def lines():
    out = []
    for f in sorted((T / "state/access").glob("*.jsonl")):
        out += [r for r in map(json.loads, f.read_text(encoding="utf-8").splitlines()) if r["event"] == "may_sign_in"]
    return out


def answered(label, got, allowed, reason, member):
    status, d = got
    check(label, status == 200 and (d.get("allowed"), d.get("reason"), d.get("member")) == (allowed, reason, member), got)


before = time.time()
got = ask(BEA)
answered("the member marked admin is a yes, though listed second", got, True, "admin", "member-b")
check("the answer holds for 10 minutes", before + 599 <= got[1].get("expires_at", 0) <= time.time() + 600, got)
answered("an address compares ignoring case", ask(BEA.upper(), door="tailnet"), True, "admin", "member-b")
answered("the first member, unmarked, is a no", ask(ADA, door="relay"), False, "not_admin", "member-a")
answered("an unknown address is a no", ask(CY), False, "unknown_address", None)
answered("another board's admin is nobody here", ask("member-c@example.org"), False, "unknown_address", None)
last = lines()[-1]
check("a question writes one line", len(lines()) == 5, lines())
line = lines()[0]
check("the line says who, the answer, the reason, the door and the time in KST",
      (line["actor"], line["reason"], line["outcome"], line["detail"]["answer"], line["detail"]["door"]) == ("member-b", "admin", "ok", "yes", "app") and line["detail"]["at"].endswith(" KST"), line)
check("an unknown address is logged as unknown", last["actor"] == "unknown" and last["detail"]["answer"] == "no", last)


def refused(label, got, status, code):
    n = len(lines())
    check(label, got[0] == status and got[1].get("code") == code and "allowed" not in got[1], got)
    line = lines()[-1]
    check(f"{label}: logged", (line["reason"], line["outcome"], line["actor"], line["detail"]["answer"]) == (code, "refused", "unknown", "none"), line)


refused("the machine token is refused", ask(BEA, token=machine_token), 403, "key")
refused("a session's sala key is refused", ask(BEA, token=session), 403, "key")
refused("another sender is refused", ask(BEA, sender="sala-web-2"), 403, "sender")
refused("no address", ask(""), 400, "address")
refused("an unknown door", ask(BEA, door=BEA), 400, "door")
n = len(lines())
status, d = ask(BEA, raw=json.dumps([BEA]))
check("a body that is no object is 400 and logged", status == 400 and len(lines()) == n + 1 and lines()[-1]["reason"] == "body", (status, d))

listed()
answered("an unmarked list answers no to its first member", ask(ADA), False, "no_owner_list", "member-a")
answered("an unmarked list answers no to an unknown address", ask(CY), False, "no_owner_list", None)
LIST.write_text("{}", encoding="utf-8")
answered("an empty list that reads marks nobody", ask(BEA), False, "no_owner_list", None)


def unavailable(label):
    n = len(lines())
    got = ask(BEA)
    check(label, got[0] == 503 and got[1].get("code") == "unavailable" and "allowed" not in got[1], got)
    line = lines()[-1]
    check(f"{label}: logged", len(lines()) == n + 1 and (line["reason"], line["outcome"], line["detail"]["answer"]) == ("unavailable", "error", "none"), line)


LIST.unlink(); unavailable("a missing list is no answer")
listed(raw="{not json"); unavailable("a list that is not JSON is no answer")
listed(raw='{"member-b": {"boards": ["alp'); unavailable("a half-written list is no answer")
LIST.write_bytes(b'{"member-b": {"display_name": "\xed\x95'); unavailable("a list cut inside a character is no answer")
listed("member-b")
cfg.CFG["behind_frontdoor"]["board_name"] = ""
unavailable("a board with no name reads no list, so there is no answer")
cfg.CFG["behind_frontdoor"]["board_name"] = "alpha"
real = members.sign_in_list
members.sign_in_list = lambda: (_ for _ in ()).throw(RuntimeError(BEA))
unavailable("any error while reading is no answer")
members.sign_in_list = real

real_read = reader.read
reader.read = lambda: types.SimpleNamespace(state="down", quiet=False)
unavailable("a registry database that is down with no copy is no answer")
reader.read = lambda: types.SimpleNamespace(state="database", extras=None, members=[("member-b", ["alpha"])])
unavailable("a database that holds no entry fields is no answer")
reader.read = real_read

snapshot.serving()
answered("a good read, kept as the last good copy", ask(BEA), True, "admin", "member-b")
listed(raw="{not json")
answered("the last good copy answers while the source is down", ask(BEA), True, "admin", "member-b")
real_now = snapshot._now
snapshot._now = lambda: real_now() + snapshot.DEFAULT_MAX_AGE + 60
unavailable("a copy past its age is no answer")
snapshot._now = real_now
cfg.CFG["registry_snapshot"] = {"max_age_seconds": 0}
unavailable("copies turned off: no answer")
del cfg.CFG["registry_snapshot"]

notes = []
files.member_records([(ADA, {"boards": ["alpha"], "emails": [BEA, "x", ""], "aliases": [""], "display_name": CY}), (ADA.upper(), []),
                      (CY, {"boards": ["alpha"], "emails": [BEA]}), ("m\u00e9@example.org", [])], notes)
check("warnings about a list keyed by addresses print none", len(notes) >= 6 and not any("@example" in n.lower() for n in notes), notes)

# the sign-in key opens its one question and nothing else: every other thing a pass of another key opens is 403, by the key's own sender and not the call's
def call(token, method, path, **body):
    with contextlib.redirect_stderr(seen), contextlib.redirect_stdout(seen):
        r = client.request(method, path, headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"}, content=json.dumps(body) if body else None)
    return r.status_code, r.text


colors = {k: "#112233" for k in ("bg", "card", "fg", "mut", "line", "ibd", "link", "solid", "onsolid", "labbg", "labfg", "labbd", "disbg", "disfg")}
for label, method, path, body in (
        ("answering an item", "POST", "/client/answer", {"key": "1", "choice": "approve", "ref": "x"}),
        ("adding a note to an item", "POST", "/client/answer", {"key": "1", "note": "a note"}),
        ("vouching for typed words", "POST", "/client/said-vouch", {"agent": "alpha-main", "text": "go ahead"}),
        ("reading an item", "GET", "/client/items/1", {}),
        ("reading a canvas page", "GET", "/client/canvases/1", {}),
        ("listing the saved colors", "GET", "/client/colors/combos", {}),
        ("saving colors", "POST", "/client/colors/combos", {"name": "Dusk", "values": colors}),
        ("deleting saved colors", "POST", "/client/colors/combos/delete", {"id": "00000000"}),
        ("adding an agent", "POST", "/client/project-agent", {"project": "projects/alpha", "name": "alpha-extra"}),
        ("renaming an agent", "POST", "/client/project-agent-rename", {"project": "projects/alpha", "old": "alpha-main", "new": "alpha-lead"}),
        ("moving an agent", "POST", "/client/project-agent-move", {"project": "projects/alpha", "name": "alpha-main", "to_project": "projects/beta"}),
        ("removing an agent", "POST", "/client/project-agent-retire", {"project": "projects/alpha", "name": "alpha-main"}),
        ("marking the For you list seen", "POST", "/client/for-you/seen", {"id": "all"})):
    status, text = call(web, method, path, **({"sender": "sala-web", **body} if method == "POST" else {}))
    check(f"the sign-in key: {label} is refused", status == 403 and caller_pass.SIGN_IN_ONLY in text, (status, text[:300]))
check("... and no color was saved", not (T / "state/color-combos.json").exists())
check("... and neither check a service makes takes it for the form's key or sala's", not caller_pass.form_pass_ok(web_key, "sala-web") and not said_vouch.sala_key(web_key)
      and caller_pass.form_pass_ok(session_key, "sala-web") and said_vouch.sala_key(session_key))
for label, token, method, path, body in (("the sala key", session, "GET", "/client/items/1", {}), ("the sala key", session, "GET", "/client/canvases/1", {}),
                                         ("the sala key", session, "POST", "/client/colors/combos", {"sender": "sala-web", "name": "Dusk", "values": colors}),
                                         ("the machine token", machine_token, "GET", "/client/items/1", {}), ("the machine token", machine_token, "GET", "/client/canvases/1", {})):
    status, text = call(token, method, path, **body)
    check(f"{label} is not narrowed: {method} {path}", status in (200, 404), (status, text[:300]))
grants = caller_keys.grants("sala-web")
check("the approver is told the sign-in key asks that and nothing else", len(grants) == 1 and "may sign in" in grants[0] and "nothing else" in grants[0], grants)

ask_line = caller_pass._ask_line("0123456789abcdef", "sala-web")
check("the approval question says what the web server's key may ask", "can only ask whether an address may sign in" in ask_line and len(ask_line) <= caller_pass.ASK_MAX, ask_line)
check("another key's question does not", "may sign in" not in caller_pass._ask_line("0123456789abcdef", "sala"))

LIST.write_text(json.dumps({BEA: {"boards": ["alpha"], "emails": [BEA], "admin": True}}), encoding="utf-8")
answered("a member known only by an address is not named", ask(BEA), True, "admin", None)

del cfg.CFG["behind_frontdoor"]
cfg.CFG["members"] = [{"name": "member-a", "emails": [ADA]}, {"name": "member-b", "emails": [BEA]}]
answered("[[members]] with no mark: the first member is a no", ask(ADA), False, "no_owner_list", "member-a")
cfg.CFG["members"][1]["admin"] = True
answered("[[members]] with the mark", ask(BEA), True, "admin", "member-b")

everything = seen.getvalue() + "".join(p.read_text(encoding="utf-8", errors="replace") for p in (T / "state").rglob("*")
                                   if p.is_file() and "registry-last-good" not in p.parts)      # the kept member list holds the addresses; it is not a log
check("the request log and the access log were read", "may_sign_in" in everything and "/client/may-sign-in" in everything)
check("no log line holds an email address", not any(a in everything.lower() for a in (ADA, BEA, CY, "member-c@example.org")),
      [x for x in everything.splitlines() if "@example.org" in x.lower()][:3])

print(f"{len(ran) - len(fails)}/{len(ran)} passed")
sys.exit(1 if fails else 0)
