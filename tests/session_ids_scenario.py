"""Scenario test for sala's permanent session id, step B of the permanent-id work (the design doc) — fixture data, no live store, no network, no server process (the server module is imported and called in-process,
on a temporary config; the sala registry is a fixture file in a temporary directory, never the host's).

Covers: the resolver (a sala id, a name, an alias or a transcript id → one sala id; a name two live sessions carry, two retired sessions carry,
or no one carries → None; a name a live and a retired session carry → the live one; a registry that is missing, garbled or of another schema → every
lookup None; a file changed on disk read again; display name, delivery address, same, expand); the owner an item stores (the sala id when the
registry resolves the name, the old stored value when it does not or when it is ambiguous); a renamed session (the owner stored as its id shows its
new name in get and on the web pages, the needs gate still matches by the old name and by the id, a write by the id passes); a transcript id left
behind by a fresh start (resolves through the registry's transcripts, and the client API's owner lookup finds the item by the new transcript id);
no registry at all (every value stored and shown as before); delivery (a message to a sala id goes to the session's name, the inbox keys a line by
the name, a hold listing the id holds it); roles.json (the extra `ids` map, `sessions` unchanged); the GitHub mirror's words; and the migration
(dry run changes nothing, apply rewrites open items only, a closed item is untouched, ambiguous and cloud values are kept with the reason, a second
run changes nothing, holds and roles.json follow).

    tests/run-suite session_ids        → exit 0 / 1"""
import hashlib, json, os, re, shlex, sys, pathlib, tempfile, logging, subprocess, time
SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _scratch, _instance, _stored_roles
import _stored_roles
tmp = _scratch.mkdtemp(prefix="sidtest-"); T = pathlib.Path(tmp)
toml = _instance.apply(_instance.base_toml())
toml = toml.replace('session_links = ""', f'session_links = "{tmp}/sala"', 1); assert f'session_links = "{tmp}/sala"' in toml   # the fixture registry, never the host's sala store
for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"),
                 ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"), ("project_touch", f"{tmp}/touch"), ("rules", f"{tmp}/RULES.md"), ("timezone", "Asia/Dubai")):
    toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
toml, n = re.subn(r'(?m)^prefixes = .*$', 'prefixes = ["[work] ", "[home] "]', toml); assert n == 1
toml, n = re.subn(r"(?m)^require_marks = true", "require_marks = false", toml); assert n == 1   # this suite is about session ids, its writes replace next wholesale; the checklist has its own suite: checklist
(T / "stackshot.toml").write_text(toml, encoding="utf-8")
(T / "RULES.md").write_text("# rules\n\n" + "- a rule the connector serves, long enough to count as a rulebook.\n" * 20, encoding="utf-8")
os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off", STACKSHOT_FLEET_DIR=f"{tmp}/fleet", PUSH_INBOX_WAIT="0.05"); os.environ.pop("STACKSHOT_URL", None)
os.environ.pop("CLAUDE_CODE_SESSION_ID", None)
for d in ("store/a", "fleet/a", "state/anchor-hub", "brain/projects", "brain/infra", "sala/a"): (T / d).mkdir(parents=True)
SALA = T / "sala/a/session-registry.json"

def uid(n): return f"00000000-0000-4000-8000-{n:012d}"
# sala ids (S), claude transcript ids (T). home-sparrow-main: renamed later, restarted once (T1a then T1b); site-builder: renamed to site-build.
S = {"main": uid(101), "eng": uid(102), "dup_old": uid(103), "dup_new": uid(104), "twin1": uid(105), "twin2": uid(106), "gone1": uid(107), "gone2": uid(108), "docs": uid(109)}
Tr = {"main_a": uid(201), "main_b": uid(202), "eng": uid(203), "dup_old": uid(204), "dup_new": uid(205), "twin1": uid(206), "twin2": uid(207), "gone1": uid(208), "gone2": uid(209),
      "docs": uid(210), "fresh": uid(211)}
def row(key, name, state="live", aliases=(), transcripts=(), **kw):
    return {"id": S[key], "name": name, "aliases": list(aliases), "project": None, "project_key": None, "role": None, "lane": "max", "model": "opus", "effort": "medium", "pane": name,
            "cwd": "/home/user", "state": state, "created": "2026-10-21T21:00:00Z", "retired_at": None if state == "live" else "2026-10-22T01:00:00Z",
            "transcripts": [{"id": Tr[t], "machine": "a", "at": f"2026-10-21T2{i}:00:00Z", "why": "import" if i == 1 else "fresh"} for i, t in enumerate(transcripts, 1)], **kw}
def registry(rows, schema=1):
    return {"schema": schema, "machine": "a", "written": "2026-10-22T07:00:00Z", "sessions": {r["id"]: r for r in rows}}
ROWS = [row("main", "home-sparrow-main", aliases=["home-sparrow"], transcripts=["main_a", "main_b"]),
        row("eng", "site-builder", transcripts=["eng"]),
        row("dup_old", "home-reused", state="retired", transcripts=["dup_old"]), row("dup_new", "home-reused", transcripts=["dup_new"]),
        row("twin1", "home-twin", transcripts=["twin1"]), row("twin2", "home-twin", transcripts=["twin2"]),
        row("gone1", "home-gone", state="retired", transcripts=["gone1"]), row("gone2", "home-gone", state="retired", transcripts=["gone2"]),
        row("docs", "home-sparrow-docs", transcripts=["docs"])]
def put_registry(rows=ROWS, schema=1):
    tmp_ = SALA.with_name(".r.tmp"); tmp_.write_text(json.dumps(registry(rows, schema)), encoding="utf-8"); os.replace(tmp_, SALA)
    st = os.stat(SALA); os.utime(SALA, ns=(st.st_atime_ns, st.st_mtime_ns + 1_000_000_000 * put_registry.n)); put_registry.n += 1   # a distinct mtime for each write
put_registry.n = 1

# the heartbeat the server holds: the pane of each session under its current transcript (T1b, not T1a); the fresh start sala has not recorded yet
FLEET = {Tr["main_b"]: "home-sparrow-main", Tr["eng"]: "site-builder", Tr["dup_new"]: "home-reused", Tr["twin1"]: "home-twin", Tr["twin2"]: "home-twin", Tr["docs"]: "home-sparrow-docs"}
(T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "testbox", "claude": "1.0.0", "online": {"ok": True}}))
def put_fleet(m): (T / "fleet/a/sessions.json").write_text(json.dumps({u: {"name": n, "machine": "a", "url": "", "seen": "2026-10-22T07:00:00Z"} for u, n in m.items()}))
put_fleet(FLEET)
(T / "store/next-id").write_text("10"); (T / "store/anchors.json").write_text("{}")
def page(rel, front):
    q = T / "brain" / rel; q.parent.mkdir(parents=True, exist_ok=True); q.write_text("---\n" + front + "\n---\n\n# x\n", encoding="utf-8")
# the page lists the engineer under its OLD name: the rename has not reached the page
page("projects/alpha.md", "type: project\ntitle: Alpha\ndisplay-name: home-sparrow\nagents:\n  home-sparrow-main: talks to Oliver\n  home-sparrow-docs: keeps the docs\n  background:\n    site-builder: builds\nstatus: active")
sys.path.insert(0, STACK); logging.disable(logging.INFO)
fails = []; ran = []
def check(name, cond, got=None):
    ran.append(name)
    if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:600]}" if got is not None else ""))

from stackshot.projects import pages as p
_stored_roles.follow(p, T / "store", T / "brain")
p.cmd_registry(quiet=True)
from stackshot.fleet import sessions_registry as sr; from stackshot.anchors import anchors as A; from stackshot.fleet import inbox; from stackshot.fleet import push
sr.TTL = 0          # the directory is looked at on every call here: the test rewrites the registry at once (production trusts a look for a second)
from stackshot.service import gates
from stackshot.web import server
from stackshot.service import client_reads as client_reads_svc
from stackshot.service import migrations as migsvc
from stackshot.service import messaging as _messaging
from stackshot.service import update as _update_svc
from stackshot.web import page_debts as _pdebts
from stackshot.service import store as _service_store
from stackshot.web import render as _rmod
from stackshot.web import publish as _web_publish
from stackshot.web.tools import anchors as _wt_anchors
from stackshot.web.tools import route as _wt_route
from stackshot.web.tools import create as _wt_create
from stackshot.web.tools import get as _wt_get
from stackshot.web.tools import text as _wt_text
from stackshot.service import writes
from stackshot.projects import project_registry as _projects_registry
from stackshot.core import store as _core_store
from stackshot.web.ui import render as ui_render
_web_publish._publish = _wt_anchors._publish = _wt_route._publish = lambda: None
def create(owner, **kw): return _wt_create.stackshot_create(subject="[home] a thing", description="- Goal: A thing\n- It lives here\n- Done when done", project="projects/alpha", owner=owner, **{"mover": owner, "next": f"{owner}: carry on", **kw})
def item(gid): return json.loads(_service_store._path(gid).read_text(encoding="utf-8"))
def meta(gid): return item(gid)["metadata"]

# ---- 1. no registry yet: everything behaves as before
check("no registry file: every lookup is None", sr.resolve("home-sparrow-main") is None and sr.resolve(Tr["main_b"]) is None and sr.display_name("home-sparrow-main") is None
      and not sr.available() and sr.delivery(S["main"]) == S["main"] and sr.same("a", "b") is None)
check("no registry: canonical is the old rule (a live pane's name → its transcript uuid)", A.canonical("home-sparrow-main") == Tr["main_b"], A.canonical("home-sparrow-main"))
r = create("home-sparrow-main"); g0 = r.split()[1]
check("no registry: the owner is stored as the transcript uuid, as before", meta(g0)["owner"] == Tr["main_b"], meta(g0))
check("no registry: get shows the owner as it always did (the stored id's name is not looked up)", "mover: home-sparrow-main" in _wt_get.stackshot_get(g0), _wt_get.stackshot_get(g0))
rr = create("home-sparrow-docs", needs=["site-builder"]); g_docs0 = rr.split()[1]
check("no registry: a needs entry is stored as its name, as before", meta(g_docs0)["needs"] == ["site-builder"], meta(g_docs0))

# ---- 2. the resolver
put_registry()
check("the registry is read from the directory [client] session_links names", sr.available() and len(sr.load().rows) == len(ROWS))
check("resolve: a sala id", sr.resolve(S["main"]) == S["main"])
check("resolve: a name, an alias", sr.resolve("home-sparrow-main") == S["main"] and sr.resolve("home-sparrow") == S["main"])
check("resolve: a transcript id, an old one and the current one", sr.resolve(Tr["main_a"]) == S["main"] and sr.resolve(Tr["main_b"]) == S["main"])
check("resolve: a name a live and a retired session carry → the live one", sr.resolve("home-reused") == S["dup_new"])
check("resolve: a name two live sessions carry → None (never a pick)", sr.resolve("home-twin") is None)
check("resolve: a name two retired sessions carry → None", sr.resolve("home-gone") is None)
check("resolve: nothing, an empty string, a cloud id, an unknown uuid → None", all(sr.resolve(x) is None for x in ("nobody", "", "  ", "cse_0123456789abcdefghijklmn", uid(999))))
check("resolve: case of an id does not matter; padding does not", sr.resolve(S["main"].upper()) == S["main"] and sr.resolve("  home-sparrow-main ") == S["main"])
check("explain: the reason it cannot tell", sr.explain("home-twin")[1].startswith("ambiguous: 2 sessions") and "no registry session" in sr.explain("nobody")[1], (sr.explain("home-twin"), sr.explain("nobody")))
check("display_name: the current name, for an id, an alias, an old transcript", {sr.display_name(x) for x in (S["main"], "home-sparrow", Tr["main_a"])} == {"home-sparrow-main"} and sr.display_name("nobody") is None)
SHID = "9f3e8f21-0000-4000-8000-000000000999"; SH = SHID.replace("-", "")[:8]      # a session whose id starts like the one `sala sessions` lists (the start of the permanent id, no dashes)
put_registry([*ROWS, {**row("docs", "home-shorty"), "id": SHID, "transcripts": []}, {**row("docs", "home-shorty-two"), "id": "9f3e8f22-0000-4000-8000-000000000998", "transcripts": []}])
check("resolve: the short id `sala sessions` lists (6 or more hex characters of the id, no dashes) → the session; one that fits two rows, or none, → None",
      sr.resolve(SH) == SHID and sr.resolve(SH.upper()) == SHID and sr.resolve(SH[:7]) is None and sr.display_name("9f3e8f21") == "home-shorty" and sr.same("9f3e8f21", "home-shorty") is True
      and sr.resolve("9f3e8") is None and sr.resolve("9f3e8f") is None and sr.resolve("0" * 8) is None and sr.resolve("9f3e8f2z") is None, (sr.resolve("9f3e8f21"), sr.resolve("9f3e8f")))
_g = gates.gate_model_args({"mover": "9f3e8f21", "then": "9F3E8F21", "goal": "G"}, {})[0]
check("a write that names the mover by its short id stores the session's permanent id (mover, then)", _g.get("mover") == SHID and _g.get("then") == SHID and _g.get("goal") == "G", _g)
put_registry()
check("delivery: a sala id → the name now; anything else as it came", sr.delivery(S["main"]) == "home-sparrow-main" and sr.delivery("home-sparrow") == "home-sparrow" and sr.delivery(Tr["main_b"]) == Tr["main_b"])
check("same: True/False when both resolve, None when either cannot be told", sr.same(Tr["main_a"], "home-sparrow") is True and sr.same("home-sparrow-docs", "home-sparrow-main") is False and sr.same("home-twin", "home-sparrow-main") is None)
check("expand: a hold list in either form", sr.expand(["home-sparrow-main", "x"]) == {"home-sparrow-main", "x", S["main"]})
# a changed file is read again; a garbled one says nothing; another schema says nothing
put_registry([r_ if r_["id"] != S["main"] else {**r_, "name": "home-sparrow-lead", "aliases": ["home-sparrow", "home-sparrow-main"]} for r_ in ROWS])
check("a file changed on disk is read again (a rename: the new name resolves, the old one is an alias)", sr.display_name(S["main"]) == "home-sparrow-lead" and sr.resolve("home-sparrow-main") == S["main"])
sr.STALE = 0          # (the stale-on-error window has its own checks below)
SALA.write_text("{not json", encoding="utf-8"); os.utime(SALA, ns=(1, 1))
check("a garbled file (no grace): every lookup is None and nothing raises", sr.resolve(S["main"]) is None and sr.display_name("home-sparrow-main") is None and sr.names_of("x") == [] and sr.all_names() == {})
put_registry(schema=2)
check("a registry of another schema is not read", sr.resolve(S["main"]) is None)
SALA.unlink()
check("a removed file: none", sr.resolve(S["main"]) is None and not sr.available())
sr.STALE = 1800.0
put_registry()

# ---- 2b. a read that fails after a good one (M2), the real TTL path, rows of the wrong shape, a resolver that never raises
put_registry(); sr.resolve(S["main"])
SALA.write_text("{torn", encoding="utf-8"); os.utime(SALA, ns=(2, 2))
check("stale on error: a torn file is served from the last good read", sr.resolve(S["main"]) == S["main"] and sr.display_name(S["main"]) == "home-sparrow-main", sr.display_name(S["main"]))
sr.STALE = 0.3; sr.reset(); time.sleep(0.4); sr.reset()
check("stale on error: …and dropped once the window is over", sr.resolve(S["main"]) is None and not sr.available())
sr.STALE = 1800.0
put_registry(); sr.resolve(S["main"])
put_registry(schema=2)
check("a file that reads but is another schema is not stood in for by the last good read", sr.resolve(S["main"]) is None)
put_registry(); sr.resolve(S["main"])
SALA.write_text("{torn", encoding="utf-8"); os.utime(SALA, ns=(3, 3))
sr.STALE = 0.3; sr.reset(); time.sleep(0.15)
check("stale on error: still served inside the window (TTL 0 path)", sr.resolve(S["main"]) == S["main"])
time.sleep(0.3)
check("stale on error: the window ends by itself, with no new write of the file (a cached read does not outlive it)", sr.resolve(S["main"]) is None)
sr.TTL = 1.0; sr.STALE = 0.3; put_registry(); sr.reset(); sr.resolve(S["main"])
SALA.write_text("{torn", encoding="utf-8"); os.utime(SALA, ns=(4, 4)); sr.reset()
check("stale on error: with the real TTL a torn file stands in at first", sr.resolve(S["main"]) == S["main"])
time.sleep(0.4)
check("stale on error: …and the window ends inside the TTL, by the grace running out", sr.resolve(S["main"]) is None)
sr.TTL = 0; sr.STALE = 1800.0; put_registry()
# the stale window counts from the FIRST failed read, not from the last good one (a registry unchanged for hours, then torn)
import types
clock = [1000.0]; real_time = sr.time; sr.time = types.SimpleNamespace(monotonic=lambda: clock[0])
sr.reset(); put_registry(); sr.resolve(S["main"])
clock[0] += sr.STALE + 100                                   # unchanged for longer than the window
SALA.write_text("{torn", encoding="utf-8"); os.utime(SALA, ns=(6, 6)); sr.reset()
check("stale window: a registry good for hours then torn still serves its good rows", sr.resolve(S["main"]) == S["main"])
clock[0] += sr.STALE - 5; sr.reset()
check("stale window: …until the window since the FIRST failed read is nearly over", sr.resolve(S["main"]) == S["main"])
clock[0] += 10; sr.reset()
check("stale window: …and dropped once it is over", sr.resolve(S["main"]) is None)
put_registry(); sr.reset(); sr.resolve(S["main"]); SALA.write_text("{torn", encoding="utf-8"); os.utime(SALA, ns=(7, 7)); sr.reset(); sr.resolve(S["main"])
clock[0] += sr.STALE - 5; put_registry(); sr.reset(); sr.resolve(S["main"]); SALA.write_text("{torn", encoding="utf-8"); os.utime(SALA, ns=(8, 8)); clock[0] += 10; sr.reset()
check("stale window: a good read in between starts a new window", sr.resolve(S["main"]) == S["main"])
sr.time = real_time; sr.reset(); put_registry()
# a permanent id keeps the name it last had: a read that fails, or an empty registry, never leaves the bare id as a label or a mark's writer
sr.STALE = 0; sr.reset(); put_registry(); sr.resolve(S["main"])      # one good read, and no grace for the next failed one
SALA.write_text("{torn", encoding="utf-8"); os.utime(SALA, ns=(9, 9)); sr.reset()
check("last name: a failed read after a good one still names the id (display_name and the label)", sr.resolve(S["main"]) is None and sr.display_name(S["main"]) == "home-sparrow-main"
      and sr._session_label(S["main"]) == "home-sparrow-main" and sr._session_label(S["main"].upper()) == "home-sparrow-main", (sr.display_name(S["main"]), sr._session_label(S["main"])))
SALA.unlink(); sr.reset()
check("last name: …and an empty listing (the registry gone)", not sr.available() and sr.display_name(S["main"]) == "home-sparrow-main" and sr._session_label(S["main"]) == "home-sparrow-main", sr._session_label(S["main"]))
check("last name: …but no name is made up for an id, a name or a transcript no read held", sr.display_name(uid(999)) is None and sr.display_name("nobody") is None
      and sr.display_name("home-sparrow-main") is None and sr._session_label(uid(999)) == uid(999))
put_registry([r_ if r_["id"] != S["main"] else {**r_, "name": "home-sparrow-renamed"} for r_ in ROWS]); sr.reset(); sr.resolve(S["main"]); SALA.unlink(); sr.reset()
check("last name: a rename read before the failure is the name kept", sr.display_name(S["main"]) == "home-sparrow-renamed", sr.display_name(S["main"]))
sr.STALE = 1800.0; put_registry(); sr.reset()
bad = [row("main", "home-sparrow-main", transcripts=["main_a"]), {**row("eng", "site-builder"), "transcripts": "abc", "aliases": "xyz"}, {**row("docs", "home-sparrow-docs"), "transcripts": [7, None, {"id": 5}, "x"]}, "junk", 5]
SALA.write_text(json.dumps({"schema": 1, "machine": "a", "sessions": {**{r_["id"]: r_ for r_ in bad if isinstance(r_, dict)}, "junk": "junk", "5": 5}}), encoding="utf-8"); os.utime(SALA, ns=(5, 5))
check("rows of the wrong shape (transcripts or aliases not a list, junk rows) are tolerated", sr.resolve("site-builder") == S["eng"] and sr.transcripts(S["eng"]) == [] and sr.resolve("xyz") is None
      and sr.resolve("home-sparrow-docs") == S["docs"] and sr.resolve(Tr["main_a"]) == S["main"])
real_build = sr._build
sr._build = lambda files: (_ for _ in ()).throw(RuntimeError("boom"))
put_registry(); sr.reset()
try: v = sr.resolve(S["main"]); sr.display_name("x"); sr.delivery(S["main"]); raised = False
except Exception: raised = True
check("load never raises, whatever the build does", not raised)
sr._build = real_build; sr.reset()
# the real TTL: a look at the directory is trusted for TTL seconds; the same read is shared; a changed file shows after it
sr.TTL = 1.0; put_registry(); sr.reset(); r1 = sr.load()
put_registry([r_ if r_["id"] != S["main"] else {**r_, "name": "home-sparrow-ttl"} for r_ in ROWS])
check("TTL: within the window the last look stands", sr.load() is r1 and sr.display_name(S["main"]) == "home-sparrow-main", sr.display_name(S["main"]))
time.sleep(1.1)
check("TTL: after it the changed file is read", sr.display_name(S["main"]) == "home-sparrow-ttl", sr.display_name(S["main"]))
r2 = sr.load(); time.sleep(1.1)
check("TTL: an unchanged file is not rebuilt", sr.load() is r2)
sr.TTL = 0; put_registry()

# ---- 2c. a name that is one live row's current name beats another live row's alias (M4); delivery of twins and retired rows (M1)
put_registry([*ROWS, row("gone1", "home-pick", aliases=[]) | {"id": uid(150)}, row("gone2", "home-other", aliases=["home-pick"]) | {"id": uid(151)},
              row("gone1", "home-old", state="retired", aliases=["home-sparrow"], transcripts=["gone1"]) | {"id": uid(152)},
              row("docs", "", transcripts=["fresh"]) | {"id": uid(153), "name": ""}])
check("resolve: a live row's current name beats another live row's alias", sr.resolve("home-pick") == uid(150) and sr.resolve("home-other") == uid(151))
check("resolve: two live rows that both carry it only as an alias is still None", sr.resolve("home-twin") is None)
check("delivery: a live unique name is the address", sr.delivery(S["main"]) == "home-sparrow-main")
check("delivery: a twin name is NOT an address (it could land on the other twin): the latest transcript instead", sr.delivery(S["twin1"]) == Tr["twin1"] and sr.delivery(S["twin2"]) == Tr["twin2"], sr.delivery(S["twin1"]))
check("delivery: a retired row's name is not an address either: its latest transcript", sr.delivery(S["dup_old"]) == Tr["dup_old"] and sr.delivery(uid(152)) == Tr["gone1"], (sr.delivery(S["dup_old"]), sr.delivery(uid(152))))
check("delivery: a live row that is not the one its name resolves to goes by transcript too", sr.delivery(uid(151)) == "home-other")
check("delivery: a row with no name goes to its latest transcript, never a bare sala id", sr.delivery(uid(153)) == Tr["fresh"], sr.delivery(uid(153)))
iid = inbox.put(uid(153), "to a nameless row", "msg", sender="tester"); got = [i for i in inbox._items("msg") if i["id"] == iid][0]
check("inbox.put to a nameless sala id: `to` is its latest transcript, not the id", got["to"] == Tr["fresh"], got)
roles_t = {"home-sparrow": {"role": "x"}, "home-other": {"role": "y"}}
check("_role_name: a retired row never takes a live row's roles entry by alias", sr._role_name(roles_t, uid(152)) == "" and sr._role_name(roles_t, S["main"]) == "home-sparrow"
      and sr._role_name(roles_t, uid(151)) == "home-other", (sr._role_name(roles_t, uid(152)), sr._role_name(roles_t, S["main"])))
put_registry()

# ---- 3. what an item stores, and what people read
check("canonical: a name → the sala id; an old transcript → the sala id; the id stays; a cse_ id passes", A.canonical("home-sparrow-main") == S["main"] and A.canonical(Tr["main_a"]) == S["main"]
      and A.canonical(S["main"]) == S["main"] and A.canonical("cse_0123456789abcdefghijklmn") == "cse_0123456789abcdefghijklmn")
check("canonical: a name two live sessions carry falls to the old rule (the fleet names two panes: nobody)", A.canonical("home-twin") == "home-twin", A.canonical("home-twin"))
check("canonical: a fresh start the registry does not list yet, which the heartbeat knows under a name the registry resolves, is that session",
      (put_fleet({**FLEET, Tr["fresh"]: "home-sparrow-docs", Tr["docs"]: "home-sparrow-docs-old"}), A.canonical(Tr["fresh"]))[1] == S["docs"], A.canonical(Tr["fresh"]))
put_fleet(FLEET)
r = create("home-sparrow-main"); g1 = r.split()[1]
check("create: the owner is stored as the sala id", meta(g1)["owner"] == S["main"], meta(g1))
check("get shows the owner by name", "mover: home-sparrow-main\n" in _wt_get.stackshot_get(g1) + "\n" and S["main"] not in _wt_get.stackshot_get(g1), _wt_get.stackshot_get(g1))
rr = create("home-sparrow-docs", needs=["site-builder"]); g2 = rr.split()[1]
check("create: a needs entry (the engineer by the name the page lists) is stored as the sala id", meta(g2)["needs"] == [S["eng"]], meta(g2))
check("get shows needs by name", "needs: site-builder" in _wt_get.stackshot_get(g2) and S["eng"] not in _wt_get.stackshot_get(g2), _wt_get.stackshot_get(g2))
rr = create("home-sparrow-docs", needs=[S["eng"]]); g2b = rr.split()[1]
check("create: needs by the sala id passes the gate even though the page lists the old name", meta(g2b)["needs"] == [S["eng"]], (rr, meta(g2b)))
try: create("home-sparrow-docs", needs=["home-twin"]); r = ""
except Exception as e: r = str(e)
check("a name two live sessions carry is not resolved: the gate refuses it as it refused an unknown name", "not a background agent" in r or "Refused" in r, r)
# an owner the registry cannot tell: written straight (as an old item) and read back
gk = create("home-sparrow-docs").split()[1]; it = item(gk); it["metadata"]["owner"] = it["metadata"]["mover"] = "home-twin"; writes.save(gk, it)
check("an owner the registry cannot tell is shown as stored", "mover: home-twin" in _wt_get.stackshot_get(gk), _wt_get.stackshot_get(gk))
check("update by the owner as the sala id (the session writes under its permanent id) passes", "Refused" not in _update_svc._update(g1, next="home-sparrow: the next step", sender=S["main"]))
check("update by the old name passes too", "Refused" not in _update_svc._update(g1, next="home-sparrow: the next step again", sender="home-sparrow"))
check("a work line by the engineer named in needs: by the sala id and by the old name", "Refused" not in _update_svc._update(g2, work={"text": "building", "state": "in progress"}, sender=S["eng"])
      and "Refused" not in _update_svc._update(g2, work={"text": "tests", "state": "in progress"}, sender="site-builder"))

# ---- 4. a rename: the item is untouched, the readings follow
before = hashlib.sha256(_service_store._path(g1).read_bytes()).hexdigest()
put_registry([r_ if r_["id"] != S["main"] else {**r_, "name": "home-sparrow-lead", "aliases": ["home-sparrow", "home-sparrow-main"]} for r_ in ROWS] )
put_fleet({**FLEET, Tr["main_b"]: "home-sparrow-lead"})
check("rename: the stored item did not change", hashlib.sha256(_service_store._path(g1).read_bytes()).hexdigest() == before)
check("rename: get shows the new name", "mover: home-sparrow-lead" in _wt_get.stackshot_get(g1), _wt_get.stackshot_get(g1))
check("rename: the web page names no session (neither the old name nor the new), the board.md the new name", "home-sparrow-lead" not in ui_render.Board(str(_core_store.STORE)).item_html(g1) and "home-sparrow" not in re.sub(r"<(script|style).*?</\1>", "", ui_render.Board(str(_core_store.STORE)).item_html(g1), flags=re.S) and "home-sparrow-lead" in _rmod.render(str(_core_store.STORE), "full"))
check("rename: the item page never shows the bare id", S["main"] not in ui_render.Board(str(_core_store.STORE)).item_html(g1))
gm = create("home-sparrow-docs").split()[1]; it = item(gm)      # marks stored with a permanent id (a write made during a bad registry read), shown as the session's name
it["metadata"]["next"] = "home-sparrow-docs: still to do"
it["metadata"]["steps"] = [{"text": "home-sparrow-docs: checked step", "status": "done", "by": S["eng"], "at": 1000.0}, {"text": "home-sparrow-docs: dropped step", "status": "dropped", "by": S["main"], "at": 1001.0},
                           {"text": "home-sparrow-docs: ghost step", "status": "done", "by": "ghost-session", "at": 1002.0}, {"text": "home-sparrow-docs: still to do", "status": "open"}]
writes.save(gm, it)
gm_get = _wt_get.stackshot_get(gm)
check("a mark stored with an id: get shows the session's name, never the id", "[done · site-builder ·" in gm_get and "[dropped · home-sparrow-lead ·" in gm_get and S["eng"] not in gm_get and S["main"] not in gm_get, gm_get)
check("a mark by a name no session carries is shown as stored", "[done · ghost-session ·" in gm_get, gm_get)
gm_page = ui_render.Board(str(_core_store.STORE)).item_html(gm)
check("a mark stored with an id: the item page names no session (get does), and a name no session carries is shown as stored", "site-builder" not in gm_page and "home-sparrow-lead" not in gm_page and S["eng"] not in gm_page and S["main"] not in gm_page and "ghost-session" in gm_page)
check("rename: the owner is still the same session by its old name and by its id (comparisons by sala id)", sr._same_sess("home-sparrow-main", meta(g1)["owner"]) and sr._same_sess("home-sparrow-lead", meta(g1)["owner"]) and sr._session_label(meta(g1)["owner"]) == "home-sparrow-lead")
check("rename: the client API lists the item for the session by its new name, its old name, its id and its first transcript", all(
      g1 in {i["gid"] for i in json.loads(client_reads_svc._client_items(k)[2])["items"]} for k in ("home-sparrow-lead", "home-sparrow-main", S["main"], Tr["main_a"], Tr["main_b"])))
check("rename: the client API names the needs by name", [i for i in json.loads(client_reads_svc._client_items("home-sparrow-docs")[2])["items"] if i["gid"] == g2][0]["needs"] == ["site-builder"])
check("rename: an update with the old name as owner= keeps the stored id, no change of owner", (_update_svc._update(g1, owner="home-sparrow-main"), meta(g1)["owner"])[1] == S["main"])
put_registry(); put_fleet(FLEET)

# ---- 4b. new writes store the permanent id, so a rename leaves the stored record as it is
from stackshot.model import nextlines as _nl
from stackshot.core import members as _members
gw = create("home-sparrow-docs", next="home-sparrow-docs: first step\nhome-sparrow-docs: second step\nthe owner: a person's step\ndecision: pick one\nhome-twin: an ambiguous opener").split()[1]
mw = meta(gw)
check("write: mover given by name is stored as the id", mw["mover"] == S["docs"], mw.get("mover"))
check("write: the name that opens a line of next is stored as the id; a phrase, a kind and an ambiguous name stay as written",
      mw["next"].split("\n")[:2] == [f"{S['docs']}: first step", f"{S['docs']}: second step"] and "the owner: a person's step" in mw["next"] and "decision: pick one" in mw["next"] and "home-twin: an ambiguous opener" in mw["next"], mw["next"])
check("write: next_by names the writer by id and keys each line as it is stored", all(k == _nl.key_of(e) for (_w, k), e in zip(mw["next_by"], _nl.split(mw["next"]))) and mw["next_by"][0][0] == S["docs"], mw.get("next_by"))
_update_svc._update(gw, mover="site-builder", sender="home-sparrow-docs")
mh = meta(gw)
check("write: a mover set by update is stored as the id", mh.get("mover") == S["eng"], mh.get("mover"))
_g = gates.gate_model_args({"mover": "home-sparrow-docs", "then": "site-builder", "goal": "G"}, {})[0]
check("write: mover and then, given by name, are stored as ids", _g.get("mover") == S["docs"] and _g.get("then") == S["eng"], _g)
check("write: the hand-off record names its sender and receiver by id", (mh.get("handoff") or {}).get("to") == S["eng"] and (mh.get("handoff") or {}).get("from") == S["docs"], mh.get("handoff"))
_update_svc._update(gw, mover="home-sparrow-docs", sender="site-builder")
_update_svc._update(gw, done=[1], sender="home-sparrow-docs")
check("write: the session that marks a step is stored as the id", [x.get("by") for x in meta(gw).get("steps", []) if x.get("status") == "done"] == [S["docs"]], meta(gw).get("steps"))
check("write: get shows names only", S["docs"] not in _wt_get.stackshot_get(gw) and "home-sparrow-docs" in _wt_get.stackshot_get(gw), _wt_get.stackshot_get(gw))
before_w = hashlib.sha256(_service_store._path(gw).read_bytes()).hexdigest()
put_registry([r_ if r_["id"] != S["docs"] else {**r_, "name": "home-sparrow-notes", "aliases": ["home-sparrow-docs"]} for r_ in ROWS])
put_fleet({**FLEET, Tr["docs"]: "home-sparrow-notes"})
check("write: a rename of the session leaves the stored item as it is", hashlib.sha256(_service_store._path(gw).read_bytes()).hexdigest() == before_w)
check("write: after the rename every screen shows the new name", "home-sparrow-notes" in _wt_get.stackshot_get(gw) and "home-sparrow-docs" not in _wt_get.stackshot_get(gw), _wt_get.stackshot_get(gw))
put_registry(); put_fleet(FLEET)

# ---- 4c. a refusal on done, dropped or reword names a session by its name, never by the stored permanent id
from stackshot.web.tools import update as _wt_update
gq = create("home-sparrow-docs", next="home-sparrow-docs: keep the list\nsite-builder: build it").split()[1]
def refusal(**kw):
    try:
        return "" + _wt_update.stackshot_update(gq, **kw)
    except Exception as e:  # noqa: BLE001
        return str(e)
NAMED = [("no such step", {"done": [9]}), ("no such text", {"dropped": ["nothing reads so"]}), ("done and dropped at once", {"done": [1], "dropped": [1]}),
         ("done and reworded at once", {"done": [1], "reword": {1: "home-sparrow-docs: keep the whole list"}}), ("a reword onto another step", {"reword": {1: f"{S['eng']}: build it"}}),
         ("a close over another session's step", {"status": "completed", "outcome": "done", "reason": "r", "outcome_text": "- done", "done": [2]})]
for what, kw in NAMED:
    r = refusal(sender="site-builder" if "status" in kw else "home-sparrow-docs", **kw)
    check(f"refusal, {what}: it names the sessions, not their ids", "Refused" in r and not any(x in r for x in S.values()) and ("site-builder" in r or "home-sparrow-docs" in r), r)
check("…and nothing was written", [x["status"] for x in meta(gq).get("steps", [])] in ([], ["open", "open"]) and item(gq)["status"] == "open", meta(gq))
r = refusal(sender="home-sparrow-docs", done=[1])
check("the reply that says which step was marked names the session too", "step 1 done: home-sparrow-docs: keep the list" in r and not any(x in r for x in S.values()), r)

# ---- 5. a fresh start left the owner pointing at a finished transcript
gt = create("home-sparrow-docs").split()[1]; it = item(gt); it["metadata"]["owner"] = it["metadata"]["mover"] = Tr["main_a"]; writes.save(gt, it)       # an old item: owner stored as the first transcript of home-sparrow-main
check("old transcript owner: shown as the session's name", "mover: home-sparrow-main" in _wt_get.stackshot_get(gt), _wt_get.stackshot_get(gt))
check("old transcript owner: found by the session's current transcript, which is another one", gt in {i["gid"] for i in json.loads(client_reads_svc._client_items(Tr["main_b"])[2])["items"]})
check("old transcript owner: compared by sala id (the update by the session's id is its owner's)", "Refused" not in _update_svc._update(gt, next="home-sparrow: mine", sender=S["main"]))
fa = json.loads(client_reads_svc._client_item_facts(Tr["main_b"], gt)[2])["items"][gt]
check("old transcript owner: item-facts says it is mine and gives the name", fa["mover_me"] is True and fa["mover"] == "home-sparrow-main", fa)

# ---- 6. delivery
# a message marked for him starts a front agent's turn only while he is talking with it (service/front_turn.py): stage that, the CLI's registry row of the pane and the stamp of his last prompt
from stackshot.service import handoff as _handoff
(T / "cli").mkdir(exist_ok=True); _handoff.CLI_SESSIONS = T / "cli"
(T / f"cli/{os.getpid()}-home-sparrow-main.json").write_text(json.dumps({"pid": os.getpid(), "kind": "interactive", "sessionId": S["main"], "name": "home-sparrow-main", "status": "idle", "startedAt": int((time.time() - 7200) * 1000)}))
(T / f"cli/{os.getpid()}-home-sparrow-docs.json").write_text(json.dumps({"pid": os.getpid(), "kind": "interactive", "sessionId": S["docs"], "name": "home-sparrow-docs", "status": "idle", "startedAt": int((time.time() - 7200) * 1000)}))
(T / "state/prompts").mkdir(parents=True, exist_ok=True)
for _k in ("main", "docs"): (T / "state/prompts" / S[_k]).write_text(f"{time.time() - 60:.0f}\n")
sent = []
real_run = subprocess.run
def fake_run(argv, *a, **k):
    if isinstance(argv, list) and argv and str(argv[-1]).startswith("[stackshot message]") or (isinstance(argv, list) and "--from" in argv):
        sent.append(argv); return subprocess.CompletedProcess(argv, 0, stdout="delivered → x\n", stderr="")
    return real_run(argv, *a, **k)
subprocess.run = fake_run
try:
    (T / "store/a/500.json").write_text(json.dumps({"id": "500", "subject": "[home] hello", "description": "A thing. It lives here. Done when done.", "status": "open", "metadata": {"owner": "home-sparrow-docs", "then": "home-sparrow-docs", "needs": "decision", "project": "projects/sparrow"}, "updated": 1.0}))      # a marked message must name an open item of his
    out = _messaging._message(S["main"], _wt_text._FOR_OWNER + " a500 hello", "home-sparrow-docs")
    to_arg = sent[-1][sent[-1].index("--from") + 2]
    check("message to a sala id: push.py is handed the sala id as written (the inbox stores the permanent id; push.py turns it into the session's name as the address)", to_arg == S["main"] and out.startswith("delivered"), (sent[-1][:5], out))
    sent.clear()
    out = _messaging._message("home-sparrow-docs", _wt_text._FOR_OWNER + " a500 hello back", S["main"])
    check("message from a sala id: accepted as the sender, labelled by name", out.startswith("delivered") and "home-sparrow-main" in sent[-1][sent[-1].index("--from") + 1], (sent, out))
finally:
    subprocess.run = real_run
os.environ["ANCHOR_PUSH_SOURCE"] = "msg"
import importlib; importlib.reload(push)
import contextlib, io
with contextlib.redirect_stdout(io.StringIO()): rc = push.deliver(S["main"], "a line", "tester")
lines = [i for i in inbox._items("msg") if i["text"] == "a line"]
check("a notice the server sent to a needs entry stored as a sala id reached the inbox under the engineer's name", any(i["to"] == "site-builder" and i["uuid"] == Tr["eng"] for i in inbox._items("msg") if "now needs you" in i["text"]), [i["to"] for i in inbox._items("msg")])
check("push to a sala id: the line waits in the inbox under the session's name, the transcript id found", rc in (0, 1) and lines and lines[-1]["to"] == "home-sparrow-main" and lines[-1]["uuid"] == Tr["main_b"] and lines[-1]["pid"] == S["main"], lines[-1:] )
iid = inbox.put(S["main"], "second", "msg", sender="tester"); got = [i for i in inbox._items("msg") if i["id"] == iid][0]
check("inbox.put: the key is the name, never the sala id (the line keeps the permanent id in `pid`)", got["to"] == "home-sparrow-main" and got["pid"] == S["main"], got)
(T / "state/anchor-hub/held-msg.txt").write_text(S["main"] + "\n", encoding="utf-8")
live = {Tr["main_b"]: "home-sparrow-main"}
check("inbox.take: a hold that lists the session by its sala id holds its lines", inbox.take(live, only_src="msg") == [], inbox.take(live, only_src="msg"))
(T / "state/anchor-hub/held-msg.txt").write_text("home-sparrow-main\n", encoding="utf-8")
check("inbox.take: a hold by name holds them too", inbox.take(live, only_src="msg") == [])
# a hold on an old name of the session (an alias: home-sparrow was home-sparrow-main's name, and no other session has taken it) holds the session that carries the id now
class _Cap(logging.Handler):
    def __init__(self): super().__init__(); self.msgs = []
    def emit(self, r): self.msgs.append(r.getMessage())
cap = _Cap(); logging.getLogger("stackshot.inbox").addHandler(cap)
def unlease(res): inbox.ack([], failed=[i for r_ in res for i in r_["ids"]], now=0)       # the lines are offered again at once
(T / "state/anchor-hub/held-msg.txt").write_text("home-sparrow\nsomebody-else\n", encoding="utf-8")
check("expand_flag: an old name only this session carried adds its permanent id, as the current name, the id and a transcript id do", S["main"] in sr.expand_flag(["home-sparrow"]) and "home-sparrow" in sr.expand_flag(["home-sparrow"])
      and S["main"] in sr.expand_flag(["home-sparrow-main"]) and S["main"] in sr.expand_flag([S["main"]]) and S["main"] in sr.expand_flag([Tr["main_a"]]), (sr.expand_flag(["home-sparrow"]), sr.expand_flag(["home-sparrow-main"])))
t_alias = inbox.take(live, only_src="msg", now=time.time())
check("inbox.take: a hold on an old name (an alias) of the live session holds its lines", t_alias == [], t_alias)
check("inbox.take: …and the server says the entry is an old name", len(cap.msgs) == 1 and "an old name of home-sparrow-main" in cap.msgs[0], cap.msgs)
cap.msgs.clear(); inbox._stale_logged.clear()
(T / "state/anchor-hub/held-msg.txt").write_text("home-sparrow\nhome-sparrow-main\n", encoding="utf-8")
check("inbox.take: the old name AND the live name held → the live name still holds", inbox.take(live, only_src="msg", now=time.time()) == [])
cap.msgs.clear(); inbox._stale_logged.clear()
(T / "state/anchor-hub/held-msg.txt").write_text(Tr["main_a"] + "\n", encoding="utf-8")
check("inbox.take: a hold on one of its transcript ids still holds it", inbox.take(live, only_src="msg", now=time.time()) == [])
(T / "state/anchor-hub/held-msg.txt").write_text("home-gone\n", encoding="utf-8")
t_other = inbox.take(live, only_src="msg", now=time.time())
check("inbox.take: a hold on a retired session's name holds none of the live session's lines", t_other and t_other[0]["session"] == Tr["main_b"], t_other)
unlease(t_other)
# a line put for the old name, held by that same name, is held (the hold names it); the server says why once an hour
iid_old = inbox.put("home-sparrow", "to the old name", "msg", sender="tester"); old_it = [i for i in inbox._items("msg") if i["id"] == iid_old][0]
(T / "state/anchor-hub/held-msg.txt").write_text("home-sparrow\n", encoding="utf-8")
t0 = time.time(); inbox.take({}, only_src="msg", now=t0)
check("inbox.take: a line addressed to the old name is held by a hold on that name, and the server logs why (an old name of the live session)", len(cap.msgs) == 1 and "home-sparrow" in cap.msgs[0] and "an old name of home-sparrow-main" in cap.msgs[0], cap.msgs)
inbox.take({}, only_src="msg", now=t0 + 60)
check("inbox.take: the same stale entry logs once per hour, again after it", len(cap.msgs) == 1 and (inbox.take({}, only_src="msg", now=t0 + 3700) or True) and len(cap.msgs) == 2, cap.msgs)
inbox.ack([iid_old]); logging.getLogger("stackshot.inbox").removeHandler(cap)
# the release list of a paused source reads the same way: an old name releases the live session that alone carried it
(T / "state/anchor-hub/held-msg.txt").write_text("", encoding="utf-8")
(T / "state/anchor-hub/paused-msg.json").write_text("{}", encoding="utf-8")
(T / "state/anchor-hub/release-msg.txt").write_text("home-sparrow\n", encoding="utf-8")
t_rel0 = inbox.take(live, only_src="msg", now=time.time())
check("inbox.take: a paused source: a release of an old name releases the live session's lines", t_rel0 and t_rel0[0]["session"] == Tr["main_b"], t_rel0)
unlease(t_rel0)
(T / "state/anchor-hub/release-msg.txt").write_text("home-sparrow-main\n", encoding="utf-8")
t_rel = inbox.take(live, only_src="msg", now=time.time())
check("inbox.take: …a release of its current name does", t_rel and t_rel[0]["session"] == Tr["main_b"], t_rel)
unlease(t_rel)
(T / "state/anchor-hub/paused-msg.json").unlink(); (T / "state/anchor-hub/release-msg.txt").unlink()
(T / "state/anchor-hub/held-msg.txt").write_text("home-sparrow\n", encoding="utf-8")
check("push: a hold on an old name pauses the session that carries the id now, as the hold on the live name does",
      push.paused("home-sparrow-main") and not push.paused("home-sparrow-docs") and (T / "state/anchor-hub/held-msg.txt").write_text("home-sparrow-main\n") and push.paused("home-sparrow-main"))
(T / "state/anchor-hub/held-msg.txt").write_text("", encoding="utf-8")
taken = inbox.take(live, only_src="msg")
check("inbox.take: with nothing held the lines go to the pane", taken and taken[0]["session"] == Tr["main_b"], taken)
check("push: a hold file that lists the sala id holds the name", (T / "state/anchor-hub/held-msg.txt").write_text(S["main"] + "\n") and push.paused("home-sparrow-main") and not push.paused("home-sparrow-docs"))
(T / "state/anchor-hub/held-msg.txt").write_text("")
# a reboot's resume keeps its holds in its own file (held-resume-msg.txt); a key in either file holds, read as one list
_hm, _hr = inbox.FLAGS / "held-msg.txt", inbox.FLAGS / "held-resume-msg.txt"
_hm.write_text("", encoding="utf-8"); _hr.unlink(missing_ok=True)
check("push: no resume file and an empty hold file hold nothing", not push.paused("home-sparrow-main"))
_hr.write_text("home-sparrow-main\n", encoding="utf-8")
check("push: a key only in the resume's file holds the name, and another session's queue is not held", push.paused("home-sparrow-main") and not push.paused("home-sparrow-docs"))
_hr.write_text(S["main"] + "\n", encoding="utf-8")
check("push: …the permanent id in the resume's file holds the name", push.paused("home-sparrow-main") and not push.paused("home-sparrow-docs"))
_hr.write_text("somebody-else\n", encoding="utf-8"); _hm.write_text("home-sparrow-main\n", encoding="utf-8")
check("push: the union: a key in the other tool's file holds while the resume's file lists others", push.paused("home-sparrow-main") and not push.paused("home-sparrow-docs"))
_hr.write_text("home-sparrow-docs\n", encoding="utf-8")
check("push: …and both files together hold both names", push.paused("home-sparrow-main") and push.paused("home-sparrow-docs"))
_hm.write_text("", encoding="utf-8"); _hr.write_text("", encoding="utf-8")
check("push: both files empty hold nothing", not push.paused("home-sparrow-main") and not push.paused("home-sparrow-docs"))
_hr.write_text("home-sparrow\n", encoding="utf-8")
check("push: an old name in the resume's file holds the session that carries the id now", push.paused("home-sparrow-main") and not push.paused("home-sparrow-docs"))
_hr.write_text("home-sparrow-main\n", encoding="utf-8")
check("push: ANCHOR_PUSH_FORCE overrides a hold in the resume's file too", push.paused("home-sparrow-main") and not (os.environ.update(ANCHOR_PUSH_FORCE="1") or push.paused("home-sparrow-main")))
os.environ.pop("ANCHOR_PUSH_FORCE", None)
_hm.write_text("", encoding="utf-8"); _hr.unlink(missing_ok=True)
# a hold or release made under a name the session has since dropped: home-sparrow-main was renamed home-sparrow-lead
from stackshot.fleet import inbox_holds as ih
_hap = inbox.FLAGS / "held-api-msg.txt"
def _renamed(main_name="home-sparrow-lead", main_aliases=("home-sparrow", "home-sparrow-main"), docs_name="home-sparrow-docs", docs_aliases=()):
    put_registry([{**r_, "name": main_name, "aliases": list(main_aliases)} if r_["id"] == S["main"] else {**r_, "name": docs_name, "aliases": list(docs_aliases)} if r_["id"] == S["docs"] else r_ for r_ in ROWS]); sr.reset()
_renamed(); _hm.write_text("home-sparrow-main\n", encoding="utf-8")
check("old name: a hold by the old name still holds the renamed session", push.paused("home-sparrow-lead") and not push.paused("home-sparrow-docs"), sr.expand_flag(["home-sparrow-main"]))
_hm.write_text("", encoding="utf-8")
ih.hold(["home-sparrow-main"], ["msg"])
check("old name: a hold made through the API under the old name holds the renamed session", push.paused("home-sparrow-lead"))
rel = ih.release(["home-sparrow-lead"], ["msg"])
check("old name: a release by the new name removes the line that lists only the old name", rel["released"]["msg"] == ["home-sparrow-main"] and "home-sparrow-main" not in _hap.read_text() and not push.paused("home-sparrow-lead") and "held_elsewhere" not in rel, (rel, _hap.read_text()))
ih.hold(["home-sparrow-main"], ["msg"]); rel = ih.release([S["main"]], ["msg"])
check("old name: a release by the id removes it too", rel["released"]["msg"] == ["home-sparrow-main"] and not push.paused("home-sparrow-lead"), rel)
_hm.write_text("home-sparrow-main\n", encoding="utf-8")
check("old name: the other tool's file is never written by a release, and is named held_elsewhere", ih.release(["home-sparrow-lead"], ["msg"]).get("held_elsewhere") == ["home-sparrow-lead"] and _hm.read_text() == "home-sparrow-main\n")
_hm.write_text("", encoding="utf-8")
# the old name another live session now carries as its current name: docs took home-sparrow-main
_renamed(docs_name="home-sparrow-main", docs_aliases=("home-sparrow-docs",)); _hm.write_text("home-sparrow-main\n", encoding="utf-8")
check("old name taken by another live session: the hold does not hold the renamed session, and holds the taker", not push.paused("home-sparrow-lead") and S["main"] not in sr.expand_flag(["home-sparrow-main"]) and S["docs"] in sr.expand_flag(["home-sparrow-main"]), sr.expand_flag(["home-sparrow-main"]))
_hm.write_text("", encoding="utf-8"); ih.hold(["home-sparrow-main"], ["msg"]); rel = ih.release(["home-sparrow-lead"], ["msg"])
check("old name taken by another live session: a release by the renamed session's name removes nothing of the taker's hold", rel["released"]["msg"] == [] and "home-sparrow-main" in _hap.read_text(), (rel, _hap.read_text()))
ih.release(["home-sparrow-main"], ["msg"])
# an old name two sessions carried, neither now: it names no one
_renamed(main_aliases=("home-sparrow", "home-shared"), docs_aliases=("home-shared",)); _hm.write_text("home-shared\n", encoding="utf-8")
check("ambiguous old name: holds neither session", not push.paused("home-sparrow-lead") and not push.paused("home-sparrow-docs") and not ({S["main"], S["docs"]} & sr.expand_flag(["home-shared"])), sr.expand_flag(["home-shared"]))
_hm.write_text("", encoding="utf-8"); ih.hold(["home-shared"], ["msg"]); rel = ih.release(["home-sparrow-lead"], ["msg"])
check("ambiguous old name: a release by either session's name removes nothing", rel["released"]["msg"] == [] and "home-shared" in _hap.read_text(), (rel, _hap.read_text()))
ih.release(["home-shared"], ["msg"]); put_registry(ROWS); sr.reset()
check("sessions index: a lookup by sala id finds the pane's row with the registry's name; iteration lists each session once", sr._sessions_index().get(S["main"], {}).get("name") == "home-sparrow-main"
      and S["main"] not in list(sr._sessions_index()) and len(list(sr._sessions_index())) == len(FLEET) and S["main"] in sr._sessions_index())

# ---- 7. roles.json and the mirror
RJ = T / "state/roles.json"
_projects_registry._roles_sync(now=time.time())
j = json.loads(RJ.read_text())
check("roles.json: `sessions` is keyed by name as before; `ids` is the extra key with the sala id of each name the registry resolves",
      "home-sparrow-main" in j["sessions"] and j["ids"].get("home-sparrow-main") == S["main"] and j["ids"].get("site-builder") == S["eng"] and "home-sparrow" not in j["ids"] and set(j) == {"generated", "sessions", "ids"}, j)

# ---- 8. the migration: a read-only dry run on the command line; the apply and the rollback run inside the server, from a request file
import threading; from stackshot.fleet import session_ids as sid
# an open item that stores a transcript id, one a name, a closed item, an ambiguous name, a cloud id, a person
mig = {}
mig["tr"] = create("home-sparrow-docs").split()[1]; it = item(mig["tr"]); it["metadata"]["owner"] = it["metadata"]["mover"] = Tr["main_a"]; it["metadata"]["needs"] = ["decision", "site-builder", "home-twin", "cse_0123456789abcdefghijklmn", "some-outsider"]
it["metadata"]["observers"] = ["home-sparrow-docs", S["docs"]]; writes.save(mig["tr"], it)
mig["name"] = create("home-sparrow-docs").split()[1]; it = item(mig["name"]); it["metadata"]["owner"] = it["metadata"]["mover"] = "home-sparrow-main"; it["metadata"]["owner_name"] = "kept as it is"; writes.save(mig["name"], it)
mig["closed"] = create("home-sparrow-docs").split()[1]; _update_svc._update(mig["closed"], status="completed", sender="home-sparrow-docs", outcome="done", reason="the work landed", description="- Goal: The test item's work is in place")
it = item(mig["closed"]); it["metadata"]["owner"] = it["metadata"]["mover"] = "home-sparrow-main"; it["metadata"]["needs"] = ["site-builder"]; writes.save(mig["closed"], it)
mig["good"] = g1
files = {k: _service_store._path(g) for k, g in mig.items()}
digest = lambda: {k: hashlib.sha256(f.read_bytes()).hexdigest() for k, f in files.items()}
d0 = digest()
HELD = T / "state/anchor-hub/held-msg.txt"; HELD.write_text("home-sparrow-main\nsomebody-else\n", encoding="utf-8")
(T / "state/anchor-hub/release-msg.txt").write_text("home-sparrow-docs\n", encoding="utf-8")
rj0 = RJ.read_bytes(); RJ.write_text(json.dumps({"generated": j["generated"], "sessions": j["sessions"]}))
undo_files = lambda: sorted((T / "state").glob("session-ids-undo-*.json"))
rep = sid.scan()
check("dry run: nothing written", digest() == d0 and HELD.read_text() == "home-sparrow-main\nsomebody-else\n" and "ids" not in json.loads(RJ.read_text()) and rep["written"] == 0 and not undo_files() and not sid.request_path().exists())
ch = {(g, f): (o, n) for g, f, o, n in rep["changed"]}
check("dry run: the transcript owner, the old-name needs entry and the observer by name would change; the closed item is not looked at",
      ch.get((mig["tr"], "owner")) == (Tr["main_a"], S["main"]) and ch[(mig["tr"], "needs")][1] == ["decision", S["eng"], "home-twin", "cse_0123456789abcdefghijklmn", "some-outsider"]
      and ch.get((mig["tr"], "observers")) == (["home-sparrow-docs", S["docs"]], [S["docs"]]) and not any(g == mig["closed"] for g, *_ in rep["changed"]) and rep["closed"] >= 1, rep["changed"])
kept = {(g, f, v): why for g, f, v, why in rep["kept"]}
check("dry run: an ambiguous name, a cloud id and a person are kept, each with the reason", kept.get((mig["tr"], "needs", "home-twin"), "").startswith("ambiguous")
      and (mig["tr"], "needs", "cse_0123456789abcdefghijklmn") in kept and (mig["tr"], "needs", "some-outsider") in kept and "cloud" in kept[(mig["tr"], "needs", "cse_0123456789abcdefghijklmn")], rep["kept"])
check("dry run: the summary says what and how many", "would change: " in sid.summary(rep, False) and "kept: " in sid.summary(rep, False) and "dry run (nothing written)" in sid.summary(rep, False))
run_py = lambda *a, **k: subprocess.run([sys.executable, str(pathlib.Path(STACK, "stackshot/fleet/session_ids.py")), *a], capture_output=True, text=True, **k)
r = run_py("migrate", "--apply")
check("the command has no apply of its own: --apply is a usage error and writes nothing", r.returncode != 0 and "usage" in (r.stderr + r.stdout) and digest() == d0 and not sid.request_path().exists(), (r.returncode, r.stderr[-200:]))
r = run_py("migrate", "--dry-run", env={k: v for k, v in os.environ.items() if k != "STACKSHOT_CONFIG"} | {"HOME": str(T)})
check("the command refuses a run outside the production checkout without a config", r.returncode != 0 and "STACKSHOT_CONFIG is unset" in (r.stderr + r.stdout), r.stderr[-300:])
r = run_py("migrate", "--dry-run")
check("the command line: a dry run prints the summary and exits 0, changes nothing", r.returncode == 0 and "dry run (nothing written)" in r.stdout and digest() == d0, (r.returncode, r.stdout[-300:], r.stderr[-300:]))
# the request: the CLI writes only the request file
r = run_py("migrate", "--request")
check("migrate --request writes the request file and nothing else", r.returncode == 0 and sid.read_request() == ("apply", "") and digest() == d0 and not undo_files(), (r.stdout, r.stderr))
# the pass holds the item lock too: a thread holding it keeps the pass waiting (the pass is safe because it runs before any writer thread starts)
held = threading.Event(); free = threading.Event(); done = []
def holder():
    with writes.ITEM_LOCK: held.set(); free.wait(5)
th = threading.Thread(target=holder); th.start(); held.wait(2)
runner = threading.Thread(target=lambda: done.append(migsvc._session_ids_pass())); runner.start(); time.sleep(0.4)
check("the pass waits for a thread that holds the item lock", not done and digest() == d0)
free.set(); th.join(); runner.join(10)
line = done[0] if done else ""
check("the pass consumed the request and logged a one-line summary", not sid.request_path().exists() and line.startswith("session ids: apply done") and "\n" not in line, line)
check("apply: the open items are rewritten", item(mig["tr"])["metadata"]["owner"] == S["main"] and item(mig["tr"])["metadata"]["needs"] == ["decision", S["eng"], "home-twin", "cse_0123456789abcdefghijklmn", "some-outsider"]
      and item(mig["tr"])["metadata"]["observers"] == [S["docs"]] and item(mig["name"])["metadata"]["owner"] == S["main"], item(mig["tr"])["metadata"])
check("apply: owner_name and the clocks stay; the closed item is byte for byte as it was", item(mig["name"])["metadata"]["owner_name"] == "kept as it is" and digest()["closed"] == d0["closed"]
      and item(mig["closed"])["metadata"]["owner"] == "home-sparrow-main" and item(mig["closed"])["metadata"]["needs"] == ["site-builder"])
check("apply: roles.json and the hold lists are NOT touched (roles sync and sala own them)", RJ.read_text() == json.dumps({"generated": j["generated"], "sessions": j["sessions"]})
      and HELD.read_text() == "home-sparrow-main\nsomebody-else\n" and (T / "state/anchor-hub/release-msg.txt").read_text() == "home-sparrow-docs\n")
uf = undo_files()
ud = json.loads(uf[0].read_text()) if uf else {}
check("apply: one undo file, gid/field/old/new for each change", len(uf) == 1 and ud.get("schema") == 1 and {(c["gid"], c["field"]) for c in ud["changes"]} >= {(mig["tr"], "owner"), (mig["tr"], "needs"), (mig["tr"], "observers"), (mig["name"], "owner")}
      and all(set(c) == {"gid", "field", "old", "new"} for c in ud["changes"]) and not any(c["gid"] == mig["closed"] for c in ud["changes"]), ud)
check("apply: no temp file left in the store", not [x for x in (T / "store").rglob("*") if x.name.endswith(".tmp")])
check("apply: get reads the same names as before the migration", "then: home-sparrow-main" in _wt_get.stackshot_get(mig["tr"]) and "needs: decision, site-builder, home-twin" in _wt_get.stackshot_get(mig["tr"]), _wt_get.stackshot_get(mig["tr"]))
d1 = digest()
sid.main(["migrate", "--request"]); line2 = migsvc._session_ids_pass()
check("a second request changes nothing (idempotent) and writes no second undo file", digest() == d1 and "0 field(s)" in line2 and len(undo_files()) == 1, line2)
check("no request file: the pass does nothing and says nothing", migsvc._session_ids_pass() == "")
# rollback through the same door
sid.main(["rollback", str(uf[0])])
check("rollback: the request names the undo file", sid.read_request() == ("rollback", str(uf[0])))
it = item(mig["name"]); it["metadata"]["owner"] = S["docs"]; writes.save(mig["name"], it)         # changed since: must be left
line3 = migsvc._session_ids_pass()
back = {k: hashlib.sha256(f.read_bytes()).hexdigest() for k, f in files.items()}
check("rollback: the fields go back to what they were; a field changed since is left and said so", item(mig["tr"])["metadata"]["owner"] == Tr["main_a"] and item(mig["tr"])["metadata"]["needs"] == ["decision", "site-builder", "home-twin", "cse_0123456789abcdefghijklmn", "some-outsider"]
      and item(mig["tr"])["metadata"]["observers"] == ["home-sparrow-docs", S["docs"]] and item(mig["name"])["metadata"]["owner"] == S["docs"] and "1 skipped" in line3 and back["tr"] == d0["tr"] and back["closed"] == d0["closed"], (line3, item(mig["tr"])["metadata"]))
for bad_req in ("nonsense\n", "rollback /no/such/undo.json\n"):
    sid.request_path().write_text(bad_req, encoding="utf-8")
    try: ln = migsvc._session_ids_pass(); ok = True
    except BaseException: ln, ok = "", False
    check(f"a bad request ({bad_req.split()[0]}) is consumed, logged, and never fails the start", ok and not sid.request_path().exists() and ln.startswith("session ids:"), ln)
SALA.unlink()
d2 = digest(); sid.main(["migrate", "--request"]); ln = migsvc._session_ids_pass()
check("no registry: the request is consumed all the same (ask again once the registry reads)", not sid.request_path().exists())
rep3 = sid.scan()
check("no registry: the pass says so and touches nothing; the dry run says so", digest() == d2 and "no session registry" in ln and rep3["errors"] and "no session registry" in rep3["errors"][0][1], (ln, rep3["errors"]))
put_registry()

# ---- 8a. stage 2: the migration also moves mover, then, hand-off from/to, steps by and the next-line openers of OPEN items; closed items and everything unresolved stay
from stackshot.model import nextlines as _nl
def stage2_item(closed=False):
    g = create("home-sparrow-docs").split()[1]
    if closed:
        _update_svc._update(g, status="completed", sender="home-sparrow-docs", outcome="done", reason="the work landed", description="- Goal: The test item's work is in place")
    it = item(g); m = it["metadata"]
    l1, l2, l3 = "site-builder: build it\n  and test it", "home-twin: a name two sessions carry", "the owner: confirm"
    m.update(owner="home-sparrow-docs", mover="site-builder", next="\n".join((l1, l2, l3)), next_by=[[S["eng"], _nl.key_of(l1)], [S["docs"], _nl.key_of(l2)]],
             handoff={"to": "site-builder", "to_id": S["eng"], "from": "home-sparrow-docs", "at": 1000, "delivered_at": 1001},
             steps=[{"text": "one", "status": "done", "by": "home-sparrow-main", "at": 5}, {"text": "two", "status": "done", "by": "home-twin", "at": 6}, {"text": "three", "status": "open", "by": "", "at": 0}])
    _service_store._path(g).write_text(json.dumps(it), encoding="utf-8")      # as it stands on disk: writes.save would drop a `then` of an item whose owner is not its mover
    return g
s2 = {"open": stage2_item(), "closed": stage2_item(closed=True)}
from stackshot.core import members as _members
s2["then"] = create("home-sparrow-docs").split()[1]; it = item(s2["then"]); it["metadata"].update(owner=_members.names()[0], mover=_members.names()[0], then="home-sparrow-docs"); _service_store._path(s2["then"]).write_text(json.dumps(it), encoding="utf-8")   # `then` stands only while a person moves the item
s2["ids"] = create("home-sparrow-docs").split()[1]; it = item(s2["ids"]); it["metadata"].update(mover=S["docs"], next=f"{S['eng']}: go on", handoff={"to": S["eng"], "from": S["docs"], "at": 1}, steps=[{"text": "x", "status": "done", "by": S["main"], "at": 1}]); _service_store._path(s2["ids"]).write_text(json.dumps(it), encoding="utf-8")
pre = item(s2["open"])["metadata"]
check("stage 2 fixture: the open item holds names in every covered field", pre["mover"] == "site-builder" and pre["handoff"]["from"] == "home-sparrow-docs"
      and pre["steps"][0]["by"] == "home-sparrow-main" and pre["next"].startswith("site-builder: build it"), pre)
f2 = {k: _service_store._path(g) for k, g in s2.items()}
dig2 = lambda: {k: hashlib.sha256(f.read_bytes()).hexdigest() for k, f in f2.items()}
e0 = dig2(); o_before = item(s2["open"])
rep2 = sid.scan()
chg2 = {(g, f): (o, n) for g, f, o, n in rep2["changed"]}
txt2 = sid.summary(rep2, False)
check("stage 2 dry run: nothing written, the open item's fields would change, the closed item is not looked at", dig2() == e0 and not any(g == s2["closed"] for g, *_ in rep2["changed"])
      and chg2.get((s2["open"], "mover")) == ("site-builder", S["eng"]) and chg2.get((s2["then"], "then")) == ("home-sparrow-docs", S["docs"])
      and chg2[(s2["open"], "handoff")][1]["from"] == S["docs"] and chg2[(s2["open"], "handoff")][1]["to"] == S["eng"]
      and [x["by"] for x in chg2[(s2["open"], "steps")][1]] == [S["main"], "home-twin", ""]
      and chg2[(s2["open"], "next")][1].split("\n")[0] == f"{S['eng']}: build it" and (s2["ids"], "mover") not in chg2 and not any(g == s2["ids"] for g, *_ in rep2["changed"]), rep2["changed"])
check("stage 2 dry run: an ambiguous step actor and next opener stay as given and are listed with the reason", {(g, w, v) for g, w, v, _ in rep2["kept"]} >= {(s2["open"], "steps.by", "home-twin"), (s2["open"], "next", "home-twin")}
      and all(not w.startswith("steps") or why.startswith("ambiguous") for g, w, v, why in rep2["kept"] if g == s2["open"] and v == "home-twin"), rep2["kept"])
check("stage 2 dry run: the summary gives a count per field", "by field (values to move to an id, values kept): " in txt2 and all(re.search(rf"(?:: |; ){re.escape(w)} [1-9]\d*, \d+", txt2) for w in ("mover", "then", "handoff.from", "handoff.to", "steps.by", "next")) and re.search(r"steps.by \d+, [1-9]", txt2), txt2.splitlines()[-2])
nb = chg2[(s2["open"], "next_by")][1]
check("stage 2 dry run: the re-keyed line keeps its writer; a line that stays keeps its pair", nb[0] == [S["eng"], _nl.key_of(chg2[(s2["open"], "next")][1].split("\n")[0] + "\n  and test it")] and nb[1] == pre["next_by"][1], nb)
sid.main(["migrate", "--request"]); l_a = migsvc._session_ids_pass()
m2 = item(s2["open"])["metadata"]; uf2 = undo_files()[-1]
ud2 = json.loads(uf2.read_text())
check("stage 2 apply: resolved names are ids in every covered field, the unresolved stay, other keys of the records stay", m2["mover"] == S["eng"] and item(s2["then"])["metadata"]["then"] == S["docs"] and m2["handoff"] == {**pre["handoff"], "from": S["docs"], "to": S["eng"]}
      and [x["by"] for x in m2["steps"]] == [S["main"], "home-twin", ""] and m2["steps"][0]["text"] == "one" and m2["next"] == f"{S['eng']}: build it\n  and test it\nhome-twin: a name two sessions carry\nthe owner: confirm", (l_a, m2))
check("stage 2 apply: the writer of every next line is still found by its text", _nl.resolve(m2, S["docs"])[0] == (f"{S['eng']}: build it\n  and test it", S["eng"]) and _nl.resolve(m2, S["docs"])[1][1] == S["docs"], _nl.resolve(m2, S["docs"]))
check("stage 2 apply: a closed item and an item that holds ids are byte for byte as they were; the undo file names the new fields", dig2()["closed"] == e0["closed"] and dig2()["ids"] == e0["ids"]
      and {c["field"] for c in ud2["changes"] if c["gid"] == s2["open"]} >= {"mover", "handoff", "steps", "next", "next_by"} and any(c["field"] == "then" and c["gid"] == s2["then"] for c in ud2["changes"]) and not any(c["gid"] in (s2["closed"], s2["ids"]) for c in ud2["changes"]), ud2["changes"])
e1 = dig2(); n_undo = len(undo_files())
sid.main(["migrate", "--request"]); l_b = migsvc._session_ids_pass()
check("stage 2: a second run changes nothing and writes no undo file", dig2() == e1 and "0 field(s)" in l_b and len(undo_files()) == n_undo, l_b)
check("stage 2: a second dry run lists no change for these items", not [x for x in sid.scan()["changed"] if x[0] in s2.values()])
sid.main(["rollback", str(uf2)]); l_c = migsvc._session_ids_pass()
check("stage 2 rollback: every field of the open item is back as it was (the file is byte for byte the same where the clocks allow)", item(s2["open"])["metadata"] == o_before["metadata"] and dig2()["closed"] == e0["closed"], (l_c, item(s2["open"])["metadata"]))

# ---- 8b. a said entry is checked against a transcript, never the sala id (B1)
root = T / "transcripts" / "proj"; root.mkdir(parents=True)
MSG = "11111111-1111-4111-8111-111111111111"
(root / f"{Tr['main_b']}.jsonl").write_text(json.dumps({"type": "user", "uuid": MSG, "origin": {"kind": "human"}, "message": {"role": "user", "content": "yes please do the thing"}, "timestamp": "2026-10-22T07:00:00Z"}) + "\n", encoding="utf-8")
gates._said_roots = lambda: (str(T / "transcripts"),)
def said(quote, sess):
    try: return gates.gate_said([{"tag": "Acked-by", "quote": quote, "msg": MSG}], sess, "tester"), ""
    except Exception as e: return None, str(e)
for how, sess in (("the transcript id", Tr["main_b"]), ("the pane name", "home-sparrow-main"), ("the sala id", S["main"]), ("an old transcript id of the session", Tr["main_a"])):
    bad_, why = said("NOT IN THE MESSAGE", sess)
    check(f"said by {how}, registry present: a wrong quote is refused", bad_ is None and "Refused" in why, (bad_, why))
    ok_, why = said("do the thing", sess)
    check(f"said by {how}, registry present: a right quote is accepted, checked, and stored under the transcript, not the sala id", ok_ and ok_[0]["checked"] and ok_[0]["session"] == Tr["main_b"] and ok_[0]["session"] != S["main"], (ok_, why))
ok_, _ = said("do the thing", S["docs"])
check("said by a session whose transcript is not on this box: stored unchecked, under a transcript id (never the sala id)", ok_ and not ok_[0]["checked"] and ok_[0]["session"] == Tr["docs"], ok_)
SALA.unlink()
bad_, why = said("NOT IN THE MESSAGE", Tr["main_b"]); ok_, _ = said("do the thing", Tr["main_b"])
check("said, no registry: as before (a wrong quote refused, a right one accepted)", bad_ is None and ok_ and ok_[0]["checked"] and ok_[0]["session"] == Tr["main_b"])
put_registry()

# ---- 8c. `pages.py clear` finds the caller's own debt when the server keyed it by the sala id (B3)
LEDGER = _pdebts._owed_path(); E = lambda: {"ts": time.time(), "item": "s11"}
def clear(*args, sid_=Tr["main_b"], env_extra=None):
    env = {k: v for k, v in os.environ.items() if k != "CLAUDE_CODE_SESSION_ID"} | (env_extra or {})
    if sid_: env["CLAUDE_CODE_SESSION_ID"] = sid_
    r = subprocess.run([sys.executable, os.path.join(STACK, "stackshot/projects/pages.py"), "clear", *args], capture_output=True, text=True, env=env)
    return r.returncode, r.stdout
led = lambda: json.loads(LEDGER.read_text(encoding="utf-8"))
LEDGER.write_text(json.dumps({"projects/alpha": {S["main"]: E()}}), encoding="utf-8")
rc, out = clear("alpha")
check("pages clear: a debt keyed by the caller's sala id is the caller's own (exit 0, entry gone)", rc == 0 and "projects/alpha" not in led() and "1 server owed entry" in out, (rc, out, led()))
LEDGER.write_text(json.dumps({"projects/alpha": {S["main"]: E(), S["docs"]: E()}}), encoding="utf-8")
rc, out = clear("alpha")
check("pages clear: another session's sala-id debt on the same page is named and kept (exit 3)", rc == 3 and list(led().get("projects/alpha", {})) == [S["docs"]] and "home-sparrow-docs" in out, (rc, out, led()))
LEDGER.write_text(json.dumps({"projects/alpha": {Tr["main_a"]: E()}}), encoding="utf-8")
rc, out = clear("alpha")
check("pages clear: a debt under an older transcript id of the same session is the caller's too", rc == 0 and "projects/alpha" not in led(), (rc, out, led()))
# …and from a sessions' box that is not the server host (tests/_twobox.py, a fake `ssh`): the server host has no session registry here, so what finds
# the entry keyed by the sala id is the id the calling box sends with the call
import _twobox
tb = _twobox.TwoBoxes(T, STACK, T / "stackshot.toml"); tb.client_config()
blind = tb.config("server-blind.toml", session_links="")
LEDGER.write_text(json.dumps({"projects/alpha": {S["main"]: E(), S["docs"]: E()}}), encoding="utf-8")
rc, out, calls = tb.clear("alpha", sid=Tr["main_b"], server=blind)
check("two boxes: the caller's permanent id goes with the call, and only the caller's entry goes (exit 3 for the other's)",
      rc == 3 and list(led().get("projects/alpha", {})) == [S["docs"]] and len(calls) == 1 and f"--id {S['main']}" in calls[0][-1] and f"--session {Tr['main_b']}" in calls[0][-1], (rc, out, led(), calls))
LEDGER.write_text(json.dumps({"projects/alpha": {S["main"]: E(), S["docs"]: E()}}), encoding="utf-8")
rc, out, _ = tb.clear("alpha", sid=Tr["main_b"], mode="down")
rc2, said_, _ = tb.run(shlex.split(_twobox.given_command(out)), server=blind)
check("two boxes: the printed command carries the permanent id: a server host with no registry clears the caller's entry by it",
      rc == 4 and rc2 == 3 and list(led().get("projects/alpha", {})) == [S["docs"]], (rc, rc2, out, said_, led()))
# the server files a debt under an id of its own, not the caller's conversation id: where only the server host has the registry, the session's name finds it
unaware = tb.client_config("client-unaware.toml", session_links="")      # a sessions' box with no registry: it sends no permanent id
named = T / "fleet-named"; (named / "a").mkdir(parents=True)                    # a fleet store that knows the fresh conversation by the session's name
(named / "a/sessions.json").write_text(json.dumps({Tr["fresh"]: {"name": "home-sparrow-main", "machine": "a"}}), encoding="utf-8")
for what, how, sent in (("the calling box names the session", {"fleet": named}, True), ("only the server host names the session", {"server_fleet": named}, False)):
    LEDGER.write_text(json.dumps({"projects/alpha": {S["main"]: E(), S["docs"]: E()}}), encoding="utf-8")
    rc, out, calls = tb.clear("alpha", sid=Tr["fresh"], config=unaware, **how)
    check(f"two boxes: {what} → the server host clears the entry it filed under the session's permanent id, by name",
          rc == 3 and list(led().get("projects/alpha", {})) == [S["docs"]] and len(calls) == 1 and "--id" not in calls[0][-1] and ("--name home-sparrow-main" in calls[0][-1]) == sent, (rc, out, led(), calls))
LEDGER.write_text(json.dumps({"projects/alpha": {S["main"]: E(), S["docs"]: E()}}), encoding="utf-8")
rc, out = clear("alpha", sid_=Tr["fresh"], env_extra={"STACKSHOT_FLEET_DIR": str(named)})
check("pages clear on the server host: a conversation the registry does not list is matched to its permanent-id debt by name",
      rc == 3 and list(led().get("projects/alpha", {})) == [S["docs"]], (rc, out, led()))
SALA.unlink(); RJ.write_text(json.dumps({"generated": j["generated"], "sessions": j["sessions"], "ids": {"home-sparrow-main": S["main"]}}))
LEDGER.write_text(json.dumps({"projects/alpha": {S["main"]: E()}}), encoding="utf-8")
rc, out = clear("alpha")
check("pages clear: with no registry here, roles.json's `ids` tells the caller's sala id", rc == 0 and "projects/alpha" not in led(), (rc, out, led()))
LEDGER.write_text(json.dumps({"projects/alpha": {S["docs"]: E()}}), encoding="utf-8")
rc, out = clear("alpha")
check("pages clear: …and does not clear another session's", rc == 3 and S["docs"] in led().get("projects/alpha", {}), (rc, out))
put_registry(); _projects_registry._roles_sync(now=time.time() + 10000)
LEDGER.write_text("{}", encoding="utf-8")
it = item(mig["name"]); it["metadata"]["owner"] = it["metadata"]["mover"] = S["main"]; writes.save(mig["name"], it)      # as the migration left it, for section 9

# ---- 8z. a step status shows the session's name where it is read, never the stored permanent id; what is stored and the comparison by session stay
from stackshot.model import work as _work
from stackshot.web.ui import render as _ui_render_ws
gs = create("home-sparrow-docs", next="home-sparrow-docs: build it").split()[1]
_update_svc._update(gs, work={"text": "building", "state": "in progress"}, sender=S["docs"])
ms = meta(gs); ln = _work.lines_of(ms)
check("step status: the opener is stored as the session's id, as stored", ln and ln[0]["agent"] == S["docs"], ln)
check("step status: words() gives the session's name, not its id", _work.words(ms) == "building \u2014 in progress (home-sparrow-docs)" and S["docs"] not in _work.words(ms), _work.words(ms))
check("step status: the board row gives the name", _work.row_words(ms) == "home-sparrow-docs: building" and S["docs"] not in _work.row_words(ms), _work.row_words(ms))
g_get = _wt_get.stackshot_get(gs)
check("step status: get gives the name and never the id", "\nstep status: building \u2014 in progress (home-sparrow-docs)\n" in g_get and S["docs"] not in "\n".join(l for l in g_get.splitlines() if l.startswith("step status")), g_get)
check("step status: the stored agent still matches its session by id and by name", sr.same(ln[0]["agent"], S["docs"]) and sr.same(ln[0]["agent"], "home-sparrow-docs") and A.same_session(ln[0]["agent"], "home-sparrow-docs"))
raw = json.dumps(item(gs))
it = json.loads(raw.replace(S["docs"], "home-sparrow-docs")); writes.save(gs, it)
check("step status: an old record that stores the name still shows the name", _work.words(meta(gs)) == "building \u2014 in progress (home-sparrow-docs)" and _work.row_words(meta(gs)) == "home-sparrow-docs: building", _work.words(meta(gs)))
ghost = uid(999)
it = json.loads(raw.replace(S["docs"], ghost)); writes.save(gs, it)
check("step status: an id the registry cannot place shows what is stored", _work.words(meta(gs)) == f"building \u2014 in progress ({ghost})" and _work.row_words(meta(gs)) == f"{ghost}: building", _work.words(meta(gs)))

# ---- 8y. every other place that prints a status line's agent shows the name too: the reply to an update, the row's tooltip, the item page
it = json.loads(raw); writes.save(gs, it)                                   # back to the stored id
rep = _update_svc._update(gs, work={"text": "building more", "state": "in progress"}, sender=S["docs"])
check("step status: the reply to an update names the session, not its id", "status: building more · in progress (home-sparrow-docs)" in rep and S["docs"] not in rep, rep)
check("step status: changes() names the session", _work.changes(None, meta(gs)) == ["status: building more · in progress (home-sparrow-docs)"], _work.changes(None, meta(gs)))
b_ws = _ui_render_ws.Board(str(_core_store.STORE))
tip = b_ws.work_row({"metadata": meta(gs), "gid": gs})
check("step status: the row's tooltip names the session", "(home-sparrow-docs)" in tip and S["docs"] not in tip, tip)
pg = b_ws.item_html(gs)
more = pg[pg.find('data-fold="item.more"'):]
check("step status: the item page's details name no session in an agent field", "home-sparrow-docs" not in more.split("</details>")[0] and "On agent" not in more.split("</details>")[0] and S["docs"] not in more.split("</details>")[0], more[:600])
lm = {"work": [{"id": "w1", "text": "migrating", "agent": S["docs"], "state": "in progress", "ts": 1.0}]}
lm2 = {"work": [{"id": "w1", "text": "migrating", "agent": S["main"], "state": "in progress", "ts": 1.0}]}
lg = [*_work.legacy_changes(None, lm), *_work.legacy_changes(lm, {"work": [{**lm["work"][0], "state": "done"}]}), *_work.legacy_changes(lm, lm2)]
check("old work list: the History lines name the session, and a changed id is still a change", lg == ["work: migrating · in progress (home-sparrow-docs)", "work: migrating → done (home-sparrow-docs)", "work: migrating → home-sparrow-main (in progress)"], lg)
check("old work list: the same id stored once as an id and once as the name is a change by the stored value", _work.legacy_changes(lm, {"work": [{**lm["work"][0], "agent": "home-sparrow-docs"}]}) == ["work: migrating → home-sparrow-docs (in progress)"])
lw = json.loads(raw); lw["metadata"]["work"] = lm["work"]; writes.save(gs, lw)
wh = b_ws.work_html({"metadata": meta(gs), "gid": gs})
check("old work list: the item page's work field names no session", 'class="wagent"' not in wh and "migrating" in wh and "home-sparrow-docs" not in wh and S["docs"] not in wh, wh)
writes.save(gs, json.loads(raw))

# ---- 9. a registry that disappears again: everything reads as stored, nothing raises
SALA.unlink()
check("registry gone: get shows the stored value or the name the id last had", "mover: " + S["main"] in _wt_get.stackshot_get(mig["name"]) or "mover: home-sparrow-main" in _wt_get.stackshot_get(mig["name"]), _wt_get.stackshot_get(mig["name"]))
check("registry gone: the client API still lists the item for the id (the stored form)", mig["name"] in {i["gid"] for i in json.loads(client_reads_svc._client_items(S["main"])[2])["items"]})
check("registry gone: the web page still renders", "<html" in ui_render.Board(str(_core_store.STORE)).item_html(mig["name"]).lower())

print(f"{len(ran) - len(fails)}/{len(ran)} checks passed")
sys.exit(1 if fails else 0)
