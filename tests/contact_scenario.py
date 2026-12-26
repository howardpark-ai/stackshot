"""Scenario test for: an item's contact, the front agent the person the board is for talks to about it — fixture data, no live store, no network.

Covers: create and update store `metadata.contact`; a front agent that creates an item is its contact; a background agent names one of the project's front agents or the contact is the
project's -main agent; any other name is refused with the project's front agents and their mandates (nothing is written); an update changes it with the same check; filing the item under
another project makes that project's -main agent the contact (unless the contact is a front agent there too, or contact is passed); a retired contact falls to the project's -main agent
and a renamed one is followed; get shows `contact:` (not the brief); the client JSON rows carry it; the backfill (dry run first, counts by rule, second run changes nothing);
the same through the retire and rename endpoints; a front agent of another project that created the item stays its contact; the item page through the routes; no notice is sent; the item page's side column: the Owner row right after Mover, the hover text as a title, the value linked to the fleet tool's view, no explanatory line, no row without a contact.

    tests/run-suite contact        → exit 0 / 1"""
import json, os, re, subprocess, sys, pathlib, time, logging
SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _scratch, _instance, _stored_roles, _form_pass
import _stored_roles
tmp = _scratch.mkdtemp(prefix="contact-"); T = pathlib.Path(tmp)
toml = _instance.apply(_instance.base_toml())
toml = toml.replace('session_links = "~/.local/state/salamander/fleet"', 'session_links = ""', 1); assert 'session_links = ""' in toml   # never the host's fleet store
for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"),
                 ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"), ("project_touch", f"{tmp}/touch"), ("rules", f"{tmp}/RULES.md"), ("timezone", "Asia/Dubai")):
    toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
toml, n = re.subn(r'(?m)^prefixes = .*$', 'prefixes = ["[work] ", "[home] "]', toml); assert n == 1
toml, n = re.subn(r'(?m)^transcripts = .*$', f'transcripts = ["{tmp}/transcripts"]', toml); assert n == 1   # never the host's transcripts
(T / "stackshot.toml").write_text(toml, encoding="utf-8")
(T / "RULES.md").write_text("# rules\n\n" + "- a rule the connector serves, long enough to count as a rulebook.\n" * 20, encoding="utf-8")
os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off", STACKSHOT_FLEET_DIR=f"{tmp}/fleet"); os.environ.pop("STACKSHOT_URL", None)
for d in ("store/a", "fleet/a", "state/anchor-hub", "brain/projects"): (T / d).mkdir(parents=True)
MAIN, SIDE, BUILD, REVIEW, ECHO, LONE = "home-delta-main", "home-delta-desk", "home-delta-builder", "home-delta-review", "home-echo-main", "home-golf-builder"
U = {n: f"00000000-0000-4000-8000-00000000000{i}" for i, n in enumerate((MAIN, SIDE, BUILD, REVIEW, ECHO, LONE), 1)}
(T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "testbox", "claude": "1.0.0"}))
(T / "fleet/a/sessions.json").write_text(json.dumps({u: {"name": n, "machine": "a", "url": "", "seen": "x"} for n, u in U.items()}))
page = lambda **kw: {"title": "T", "name": "T", "org": "home", "tags": [], "type": "project", "session": "", "status": "active", "board": [], "board_open": 0, **kw}
REG = {"pages": {
    "projects/delta": page(title="Delta", name="Delta", agents={MAIN: "talks to the owner about the delta project", SIDE: "answers questions at the side desk", BUILD: "builds it", REVIEW: "reviews it"},
                           back_agents={BUILD: "builds it", REVIEW: "reviews it"}),
    "projects/delta/sub": page(title="Delta sub", name="Delta sub", hub="projects/delta"),
    "projects/echo": page(title="Echo", name="Echo", agents={ECHO: "the echo front"}),
    "projects/golf": page(title="Golf", name="Golf", agents={LONE: "builds golf"}, back_agents={LONE: "builds golf"}),
    "projects/nobody": page(title="Nobody", name="Nobody")}}      # no agent at all: no front agent and no lead
(T / "store/projects.json").write_text(json.dumps(REG))
_stored_roles.backfill(T / "store")
(T / "store/next-id").write_text("40"); (T / "store/anchors.json").write_text("{}")
sys.path.insert(0, STACK); logging.disable(logging.INFO)
fails = []; ran = []
def check(name, cond, got=None):
    ran.append(name)
    if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:700]}" if got is not None else ""))
def rd(g):
    g = str(g); g = g if not g[:1].isdigit() else "a" + g
    return json.loads((T / f"store/{g[0]}/{g[1:]}.json").read_text())
def ct(g):
    c = rd(g)["metadata"].get("contact")
    return _fleet_sessions_registry._session_label(c) if c else ""
def bytes_of(g): return (T / f"store/a/{str(g)[1:]}.json").read_bytes()
now0 = time.time()
def put(i, status="open", **meta):
    (T / f"store/a/{i}.json").write_text(json.dumps({"id": str(i), "subject": f"[home] item {i}", "description": "- A thing\n- It lives here\n- Done when done", "status": status,
        "updated": now0 - 60, "state_updated": now0 - 60, "confirmed": now0 - 60, "metadata": {"owner": BUILD, "project": "projects/delta", **meta}}))

from stackshot.web import server; from stackshot.service import projects as _psvc
from stackshot.web.routes import client_api as _rt_client
from stackshot.web.tools import get as _get_tool
from stackshot.service import client_reads as client_reads_svc
from stackshot.service import contacts as _contacts
from stackshot.core import instance as _core_instance
from stackshot.core import members as _own_members
from stackshot.github import ghsync as _gh
from stackshot.core import config as _cfg
from stackshot.fleet import sessions_registry as _fleet_sessions_registry
from stackshot.service import store as _service_store
from stackshot.web import publish as _web_publish
from stackshot.web import page_debts as _web_page_debts
from stackshot.web.tools import anchors as _wt_anchors
from stackshot.web.tools import route as _wt_route
from stackshot.web.tools import create as _wt_create
from stackshot.web.tools import get as _wt_get
from stackshot.web.tools import update as _wt_update
from stackshot.service import telling
sh = _gh.shown
_web_publish._publish = _wt_anchors._publish = _wt_route._publish = lambda: None
_web_page_debts._owing_note = lambda debtor: ""
told = []                                              # every notice the server would send: recorded, never sent
telling.tell_woken = lambda *a, **k: told.append((a, k))
DESC = "- Goal: A thing\n- It lives here\n- Done when done"
OWNER = _own_members.first_name()

def refusal(fn):
    try:
        return fn() and ""
    except Exception as e:  # noqa: BLE001
        return str(e)
def made(r): return r.split()[1] if r.startswith("created") else ""
def mk(**kw):
    base = dict(subject="[home] a contact test", description=DESC, project="projects/delta", sender=BUILD, mover=BUILD, next=f"{BUILD}: build it")
    base.update(kw)
    return _wt_create.stackshot_create(**base)

# ---- create: who is the contact
r = mk(sender=MAIN, mover=MAIN, next=f"{MAIN}: carry on")
check("create by a front agent: the creator is the contact", ct(made(r)) == MAIN, r)
r = mk(sender=SIDE, mover=SIDE, next=f"{SIDE}: carry on")
check("create by another front agent (not -main): that agent is the contact", ct(made(r)) == SIDE, r)
r = mk()
check("create by a background agent naming nobody: the project's -main agent", ct(made(r)) == MAIN, r)
r = mk(contact=SIDE)
check("create by a background agent naming a front agent of the project: that agent", ct(made(r)) == SIDE, r)
r = mk(contact=SIDE.upper())
check("create: the name is matched case-folded", ct(made(r)) == SIDE, r)
r = mk(sender=MAIN, mover=MAIN, next=f"{MAIN}: carry on", contact=SIDE)
check("create by a front agent that names another front agent of the project: the named one", ct(made(r)) == SIDE, r)
cid = made(mk(contact=SIDE))
check("create: the reply carries a contact line", f"contact: {SIDE}" in _wt_get.stackshot_get(item_id=cid), _wt_get.stackshot_get(item_id=cid)[:600])

# ---- create: refusals list the project's front agents with their mandates, and write nothing
nxt = int((T / "store/next-id").read_text())
for what, name in (("a background agent of the project", REVIEW), ("the creator itself, a background agent", BUILD), ("a front agent of another project", ECHO),
                   ("a name no page lists", "home-delta-nobody"), ("the owner himself", OWNER), ("none", "none")):
    msg = refusal(lambda: mk(contact=name))
    check(f"create: contact={what} is refused and lists the front agents with their mandates",
          msg.startswith("Refused:") and "projects/delta" in msg and f"{MAIN} (talks to the owner about the delta project)" in msg and f"{SIDE} (answers questions at the side desk)" in msg
          and "(builds it)" not in msg and "(reviews it)" not in msg, msg)
check("create: a refused create writes no item and takes no id", int((T / "store/next-id").read_text()) == nxt and not (T / f"store/a/{nxt}.json").exists(), sorted(os.listdir(T / "store/a"))[-3:])
msg = refusal(lambda: mk(project="projects/golf", sender=LONE, mover=LONE, next=f"{LONE}: build it", contact="home-golf-other"))
check("create: a project that lists no front agent says so, and who the contact is with contact left out",
      msg.startswith("Refused:") and "lists none of its own" in msg and f"(leave contact out and the contact is {LONE})" in msg and "its front agent is" not in msg, msg)
msg = refusal(lambda: mk(project="projects/golf", sender=LONE, mover=LONE, next=f"{LONE}: build it", contact=LONE))
check("create: the lead is no name to pass, contact= takes a front agent", msg.startswith("Refused:") and "is not a front agent" in msg, msg)
r = mk(project="projects/golf", sender=LONE, mover=LONE, next=f"{LONE}: build it")
check("create: a project with no front agent: its lead is the contact, and nothing is stored", r.startswith("created") and "contact" not in rd(made(r))["metadata"]
      and f"contact: {LONE}" in _wt_get.stackshot_get(item_id=made(r)), r)
r = mk(project="projects/nobody", sender=LONE, mover=LONE, next=f"{LONE}: build it")
check("create: a project with no front agent and no lead leaves the item without a contact", r.startswith("created") and "contact" not in rd(made(r))["metadata"], r)

# ---- update
put(1, contact=MAIN)
mv0 = rd(1)["metadata"].get("mover"); told.clear()
r = _wt_update.stackshot_update(item_id="a1", sender=BUILD, contact=SIDE)
m1 = rd(1)["metadata"]
check("update: contact changes the contact", "Refused" not in r and m1.get("contact") == SIDE and f"contact: {SIDE}" in r, r)
check("update: contact is a filing field (no state clock moved, no session named in needs, no mover change)", rd(1)["state_updated"] == now0 - 60 and not m1.get("needs") and m1.get("mover") == mv0, m1)
check("update: setting the contact sends no notice", told == [], told)
check("update: …and it is the one field that moved `updated`, as any update does", rd(1)["updated"] > now0 - 60, rd(1)["updated"])
before = bytes_of("a1")
msg = refusal(lambda: _wt_update.stackshot_update(item_id="a1", sender=BUILD, contact=REVIEW))
check("update: a background agent as contact is refused with the list, and the item is untouched", msg.startswith("Refused:") and MAIN in msg and SIDE in msg and bytes_of("a1") == before, msg)
msg = refusal(lambda: _wt_update.stackshot_update(item_id="a1", sender=BUILD, priority="p1", contact=REVIEW))
check("update: a bad contact beside another field (priority) refuses the whole write: nothing is written", msg.startswith("Refused:") and bytes_of("a1") == before and rd(1)["metadata"].get("priority") != "p1", msg)
msg = refusal(lambda: _wt_update.stackshot_update(item_id="a1", sender=BUILD, contact=ECHO))
check("update: a front agent of another project is refused", msg.startswith("Refused:") and "projects/delta" in msg and "configured" not in msg, msg)
_cfg.CFG.setdefault("front", {})["agent"] = ECHO                                      # the configured one front: accepted as the contact in any project
r = _wt_update.stackshot_update(item_id="a1", sender=BUILD, contact=ECHO)
check("update: the configured front is accepted in a project that lists its own front agents", "Refused" not in r and ct(1) == ECHO, r)
r = _wt_update.stackshot_update(item_id="a1", sender=BUILD, contact=SIDE)
check("update: …and the project's own front agent is still accepted, the contact set back", "Refused" not in r and ct(1) == SIDE, r)
for what, who_ in (("a background agent", REVIEW), ("a session no page lists", "home-nobody-here"), ("the person himself", OWNER)):
    msg = refusal(lambda: _wt_update.stackshot_update(item_id="a1", sender=BUILD, contact=who_))
    check(f"update: with a front configured, {what} is still refused as the contact, the refusal naming the configured front", msg.startswith("Refused:") and ECHO in msg and ct(1) == SIDE, msg)
_cfg.CFG["front"]["agent"] = ""
put(2, status="completed", contact=SIDE, outcome="done", reason="done")
before = bytes_of("a2")
msg = refusal(lambda: _wt_update.stackshot_update(item_id="a2", sender=BUILD, contact=MAIN))
check("update: a completed item keeps its contact as its record", msg.startswith("Refused:") and "reopen" in msg and bytes_of("a2") == before, msg)

# ---- the project changes
put(3, contact=SIDE)
r = _wt_update.stackshot_update(item_id="a3", sender=BUILD, project="projects/echo")
check("project move: the contact falls to the new project's -main agent", "Refused" not in r and ct(3) == ECHO and rd(3)["metadata"]["project"] == "projects/echo", r)
r = _wt_update.stackshot_update(item_id="a3", sender=BUILD, project="projects/delta", contact=SIDE)
check("project move with contact passed: the contact is checked against the new project and kept", "Refused" not in r and ct(3) == SIDE, r)
msg = refusal(lambda: _wt_update.stackshot_update(item_id="a3", sender=BUILD, project="projects/echo", contact=REVIEW))
check("project move with a contact that is no front agent anywhere: refused, item untouched", msg.startswith("Refused:") and rd(3)["metadata"]["project"] == "projects/delta", msg)
msg = refusal(lambda: _wt_update.stackshot_update(item_id="a3", sender=BUILD, project="projects/echo", contact=ECHO.upper()))
check("project move naming the new project's front agent: accepted", msg == "" and ct(3) == ECHO and rd(3)["metadata"]["project"] == "projects/echo", msg)
msg = refusal(lambda: _wt_update.stackshot_update(item_id="a3", sender=BUILD, project="projects/delta", contact=SIDE))
check("…and back to the first project with its front agent again", msg == "" and ct(3) == SIDE, msg)
r = _wt_update.stackshot_update(item_id="a3", sender=BUILD, project="projects/delta/sub")
check("project move to a page of the same project (a sub-page): a contact that is a front agent there stays", "Refused" not in r and ct(3) == SIDE, r)
# a front agent of another project made the item: it stays the contact wherever the item is filed, and can be set back to
r = mk(sender=ECHO, mover=ECHO, next=f"{ECHO}: carry on")
check("cross-project: a front agent of another project that creates an item is its contact", ct(made(r)) == ECHO, r)
xid = made(r)
r = _wt_update.stackshot_update(item_id=xid, sender=BUILD, contact=SIDE)
check("cross-project: the contact can be changed to a front agent of the item's project", "Refused" not in r and ct(xid) == SIDE, r)
msg = refusal(lambda: _wt_update.stackshot_update(item_id=xid, sender=BUILD, contact=ECHO))
check("cross-project: …and set back to the creator, a front agent of another project", msg == "" and ct(xid) == ECHO, msg)
msg = refusal(lambda: _wt_update.stackshot_update(item_id=xid, sender=BUILD, contact="home-golf-builder"))
check("cross-project: …but a background agent of another project is still refused", msg.startswith("Refused:"), msg)
r = _wt_update.stackshot_update(item_id=xid, sender=BUILD, project="projects/delta/sub")
check("cross-project: the item re-filed under another project keeps its creator as the contact", "Refused" not in r and ct(xid) == ECHO, r)
r = mk(sender=ECHO, mover=ECHO, next=f"{ECHO}: carry on", contact=ECHO)
check("cross-project: a creator naming itself in contact= is accepted", ct(made(r)) == ECHO, r)
put(4)                                                  # an item made before the field: no contact at all
r = _wt_update.stackshot_update(item_id="a4", sender=BUILD, project="projects/echo")
check("project move of an item with no contact: it gets the new project's -main agent", ct(4) == ECHO, r)
put(5, contact=SIDE)
r = _wt_update.stackshot_update(item_id="a5", sender=BUILD, project="projects/golf")
check("project move to a project with no front agent: nothing is stored, the contact reads as its lead", "Refused" not in r and "contact" not in rd(5)["metadata"] and f"contact: {LONE}" in _wt_get.stackshot_get(item_id="a5"), (r, rd(5)["metadata"]))
put(6, contact=SIDE)
r = _wt_update.stackshot_update(item_id="a6", sender=BUILD, priority="p2")
check("an update that does not re-file the item leaves the contact", ct(6) == SIDE, r)

# ---- the contact retires, or is renamed
for p_ in (T / "store").glob("?/*.json"): p_.unlink()
put(7, contact=SIDE); put(8, contact=SIDE, project="projects/delta/sub"); put(9, status="completed", contact=SIDE, outcome="done", reason="done"); put(10, contact=MAIN)
moved = _contacts._contact_fall_retired(SIDE)
check("retire: an open item whose contact retired falls to its project's -main agent", ct(7) == MAIN and ct(8) == MAIN, (rd(7)["metadata"], rd(8)["metadata"]))
check("retire: the answer names the items changed; a closed item and another contact are left", sorted(moved) == [sh("a7"), sh("a8")] and ct(9) == SIDE and ct(10) == MAIN, moved)
check("retire: it is a filing write (no clock moved)", rd(7)["state_updated"] == now0 - 60 and rd(7)["updated"] == now0 - 60, rd(7))
put(11, contact=MAIN)
moved = _contacts._contact_fall_retired(MAIN)
check("retire of the -main agent itself: the next front agent of the page (the page is read without it)", ct(11) == SIDE, rd(11)["metadata"])
check("retire: the endpoint's answer gains contact_moved only when items moved", _contacts._contact_after_agent((200, {"result": "line removed"}), "retire", "nobody-here") == (200, {"result": "line removed"})
      and _contacts._contact_after_agent((409, {"error": "x"}), "retire", SIDE) == (409, {"error": "x"}))
put(12, contact=SIDE)
st, body = _contacts._contact_after_agent((200, {"result": "line removed"}), "retire", SIDE)
check("retire: contact_moved lists the items", st == 200 and sh("a12") in body.get("contact_moved", []) and ct(12) == MAIN, (st, body))
put(13, contact="home-delta-oldname")
moved = _contacts._contact_follow_rename("home-delta-oldname", SIDE)
check("rename: a contact stored as the old plain name is followed to the new name", moved == [sh("a13")] and ct(13) == SIDE, (moved, rd(13)["metadata"]))
put(14, status="completed", contact="home-delta-oldname", outcome="done", reason="done")
check("rename: a closed item is left", _contacts._contact_follow_rename("home-delta-oldname", SIDE) == [] and rd(14)["metadata"].get("contact") == "home-delta-oldname")

# ---- the same through the two endpoints (sala's retire and rename of a session, which edit the project's page)
class PageIO:
    """A fake gbrain page store with revisions: get(slug) -> (text, "r<n>"), put(slug, text, rev) -> (state, note), add_timeline(...) -> "" when added."""
    def __init__(s, pages): s.pages = dict(pages); s.revs = {k: 1 for k in pages}; s.timeline = []
    def add_timeline(s, slug, date, summary, detail, source, request_id=""): s.timeline.append((slug, summary)); return ""
    def get(s, slug): return (s.pages[slug], f"r{s.revs[slug]}") if slug in s.pages else (None, None)
    def put(s, slug, text, rev):
        if rev != f"r{s.revs[slug]}": return "refused", "stale revision"
        s.pages[slug] = text; s.revs[slug] += 1; return "ok", "{}"
DELTA_PAGE = (f"---\ntype: project\ntitle: Delta\norg: home\ndisplay-name: home-delta\nagents:\n  {MAIN}: talks to the owner about the delta project\n  {SIDE}: answers questions at the side desk\n"
              f"  background:\n    {BUILD}: builds it\n    {REVIEW}: reviews it\nstatus: active\n---\n# Delta\n")
_psvc.PAGE_IO = PageIO({"projects/delta": DELTA_PAGE})
RETIRE_PASS, RENAME_PASS = _form_pass.issue("sala-retire")[1], _form_pass.issue("fleet-web")[1]      # the form routes want the pass of an approved key
for p_ in (T / "store").glob("?/*.json"): p_.unlink()
put(50, contact=SIDE); put(51, contact=SIDE, project="projects/delta/sub"); put(52, contact=MAIN); put(53, status="completed", contact=SIDE, outcome="done", reason="done")
told.clear()
st, out = _rt_client._client_post(RETIRE_PASS, "project-agent-retire", {"project": "projects/delta", "name": SIDE, "sender": "sala-retire"})
check("endpoint retire: the page's line is removed (200) and the answer lists the items whose contact fell", st == 200 and out.get("result") == "line removed" and sorted(out.get("contact_moved", [])) == [sh("a50"), sh("a51")], (st, out))
check("endpoint retire: …to the project's -main agent; another contact and a closed item stay", ct(50) == MAIN and ct(51) == MAIN and ct(52) == MAIN and ct(53) == SIDE and _psvc.PAGE_IO.pages["projects/delta"] == DELTA_PAGE
      and not any(SIDE in (e.get("agents") or {}) for e in json.loads((T / "store/project-record.json").read_text())["projects"].values() if e.get("page") == "projects/delta"), (rd(50)["metadata"], rd(53)["metadata"]))
check("endpoint retire: nobody is told, and the filing write keeps both clocks", told == [] and rd(50)["state_updated"] == now0 - 60 and rd(50)["updated"] == now0 - 60, (told, rd(50)))
put(54, contact=MAIN)
st, out = _rt_client._client_post(RENAME_PASS, "project-agent-rename", {"project": "projects/delta", "old": MAIN, "new": "home-delta-lead", "sender": "fleet-web"})
check("endpoint rename: the page's key is renamed (200) and the answer lists the items that followed", st == 200 and out.get("result") == "renamed" and sh("a54") in out.get("contact_moved", []), (st, out))
check("endpoint rename: the contact stored as the old plain name is the new name; nobody is told", rd(54)["metadata"]["contact"] == "home-delta-lead" and told == [], (rd(54)["metadata"], told))
st, out = _rt_client._client_post(RETIRE_PASS, "project-agent-retire", {"project": "projects/delta", "name": "home-delta-nobody", "sender": "sala-retire"})
check("endpoint retire: a name on no page → 200 'not listed', no contact_moved in the answer", st == 200 and out.get("result") == "not listed" and "contact_moved" not in out, (st, out))
_psvc.PAGE_IO = None
(T / "store" / "project-record.json").unlink(missing_ok=True)       # the endpoints above wrote the RECORD (an entry for projects/delta made from the page, then its renamed agents); the sections below read the REG fixture, so the record goes with the fake page
_stored_roles.backfill(T / "store")                                # and is made again from the fixture's rows

# ---- reading: a stored contact that is no front agent any more reads as the project's -main agent; get shows the line, the brief does not
put(15, contact="home-delta-gone")
g = _wt_get.stackshot_get(item_id="a15")
check("get: a stored contact that no page lists reads as the project's -main agent", f"contact: {MAIN}" in g and "home-delta-gone" not in g, g[:500])
put(16)
check("get: an item with no stored contact shows the project's -main agent", f"contact: {MAIN}" in _wt_get.stackshot_get(item_id="a16"))
put(17, status="completed", contact=SIDE, outcome="done", reason="done")
check("get: a closed item shows the contact it had", f"contact: {SIDE}" in _wt_get.stackshot_get(item_id="a17"))
check("brief: the line is left out (the brief loads into every session)", "contact:" not in _get_tool._fmt(_service_store._load("a15"), brief=True))
st, _t, body = client_reads_svc._client_item_facts("some-session", "a15,a17")
facts = json.loads(body)["items"]
check("client JSON: item-facts carries the contact", st == 200 and facts["a15"]["contact"] == MAIN and facts["a17"]["contact"] == SIDE, facts)
put(18, project="projects/golf", contact="home-elsewhere-front")      # a front agent on another board only: no page here lists it
g = _wt_get.stackshot_get(item_id="a18")
check("get: where the project has no front agent, a stored contact that is none here reads as the lead", f"contact: {LONE}" in g and "home-elsewhere-front" not in g, g[:500])
st, _t, body = client_reads_svc._client_involved(LONE)
rows = {x["shown"]: x["contact"] for x in json.loads(body)["items"]}
check("client JSON: the lead's `involved` read lists the item it is the contact of", st == 200 and rows.get(sh("a18")) == LONE, rows)

# ---- the backfill
for p in (T / "store").glob("?/*.json"): p.unlink()
put(20, owner=SIDE)                                     # created by a front agent, no contact
put(21, owner=BUILD)                                    # created by a background agent
put(22, owner=BUILD, contact=SIDE)                      # has a live contact
put(23, owner=BUILD, contact="home-delta-gone")         # its contact is no front agent any more
put(24, owner=SIDE, status="completed", outcome="done", reason="done")   # closed: a record
put(25, owner=BUILD, project="projects/golf")           # a project with no front agent: its lead
put(26, owner=ECHO, project="projects/delta")           # created by a front agent of another project
put(27, owner=BUILD, project="projects/nobody")         # a project with no front agent and no lead
put(28, owner=BUILD, project="projects/golf", contact="home-delta-gone")   # a dead contact where there is no front agent
snap = {i: bytes_of(f"a{i}") for i in range(20, 29)}
out = _contacts._contact_backfill(dry=True)
check("backfill dry run: counts by rule", out["counts"] == {"creator_front": 2, "main": 1, "retired_contact": 1, "has_contact": 1, "no_main": 3, "closed": 1} and out["dry_run"] is True and out["written"] == 0, out["counts"])
check("backfill dry run: writes nothing", all(bytes_of(f"a{i}") == snap[i] for i in range(20, 29)))
rows = {r["item"]: r for r in out["items"]}
check("backfill dry run: one row per item that would change, naming the rule and the contact",
      rows[sh("a20")]["rule"] == "creator_front" and rows[sh("a20")]["to"] == SIDE and rows[sh("a21")]["to"] == MAIN and rows[sh("a23")]["rule"] == "retired_contact" and rows[sh("a23")]["to"] == MAIN
      and rows[sh("a26")]["rule"] == "creator_front" and rows[sh("a26")]["to"] == ECHO and sh("a22") not in rows and sh("a24") not in rows, rows)
# the script: its own dry run on a copy of this store, in a process of its own
p = subprocess.run([sys.executable, os.path.join(STACK, "stackshot", "tools", "backfill_contact.py"), "--config", str(T / "stackshot.toml"), "--store", str(T / "store")],
                   capture_output=True, text=True, env={**{k: v for k, v in os.environ.items() if k not in ("STACKSHOT_CONFIG", "BOARD_MCP_CONFIG")}, "HOME": tmp, "TMPDIR": tmp})
check("backfill tool: the dry run exits 0, prints the counts and writes nothing", p.returncode == 0 and "dry run: nothing written, nobody told" in p.stdout and "counts by rule: " in p.stdout
      and all(bytes_of(f"a{i}") == snap[i] for i in range(20, 29)), (p.returncode, p.stdout[-600:], p.stderr[-600:]))
out = _contacts._contact_backfill(dry=False)
check("backfill: written", out["written"] == 4 and ct(20) == SIDE and ct(21) == MAIN and ct(22) == SIDE
      and ct(23) == MAIN and ct(26) == ECHO and "contact" not in rd(27)["metadata"] and "contact" not in rd(24)["metadata"], out)
check("backfill: where there is no front agent it writes nothing, no lead is stored", bytes_of("a25") == snap[25] and bytes_of("a28") == snap[28], (rd(25)["metadata"], rd(28)["metadata"]))
g25, g28 = _wt_get.stackshot_get(item_id="a25"), _wt_get.stackshot_get(item_id="a28")
check("a project with no front agent: get shows the lead, with nothing stored and with a stored name that is no front agent", f"contact: {LONE}" in g25 and f"contact: {LONE}" in g28, (g25[:300], g28[:300]))
check("backfill: a filing write (clocks, status and the rest stay)", rd(20)["state_updated"] == now0 - 60 and rd(20)["updated"] == now0 - 60 and rd(20)["status"] == "open")
snap2 = {i: bytes_of(f"a{i}") for i in range(20, 29)}
out = _contacts._contact_backfill(dry=False)
check("backfill: a second run writes nothing", out["written"] == 0 and all(bytes_of(f"a{i}") == snap2[i] for i in range(20, 29)) and out["counts"]["has_contact"] == 5, out["counts"])

# ---- a lead is never somebody's front agent: golf-like projects whose keeper mark names the front agent of another project
from stackshot.anchors import anchors as _anc
from stackshot.service import answer as _answer_svc, stall_alarm as _stall
HOTEL, INDIA = "home-hotel-builder", "home-india-builder"
for p in (T / "store").glob("?/*.json"): p.unlink()
REG["pages"]["projects/hotel"] = page(title="Hotel", name="Hotel", session=ECHO, role="mark", agents={HOTEL: "builds hotel"}, back_agents={HOTEL: "builds hotel"})
REG["pages"]["projects/india"] = page(title="India", name="India", session=ECHO, role="mark", agents={INDIA: "builds india", ECHO: "keeps india"},
                                      back_agents={INDIA: "builds india", ECHO: "keeps india"})      # the mark is on its own list too, as a background agent there
(T / "store/projects.json").write_text(json.dumps(REG))
_stored_roles.backfill(T / "store")
for what, proj, builder in (("not on the page's list", "projects/hotel", HOTEL), ("listed there as background", "projects/india", INDIA)):
    case = f"a keeper mark that is a front agent elsewhere ({what})"
    keeps = ECHO if proj == "projects/india" else builder      # a mark counts only for a name the project's record lists
    check(f"{case}: background_lead reads the mark only where the record lists the name", _anc.background_lead(proj) == keeps, _anc.background_lead(proj))
    i = made(mk(project=proj, sender=builder, mover=builder, next=f"{builder}: build it"))
    g = _wt_get.stackshot_get(item_id=i)
    check(f"{case}: it is not the contact, the next background agent is", f"contact: {builder}" in g, g[:500])
    meta = rd(i)["metadata"]
    check(f"{case}: it gets no copy of an answer", ECHO not in [n for n, is_contact in _answer_svc._also_reached(meta) if is_contact], _answer_svc._also_reached(meta))
    check(f"{case}: it gets no stall alarm", _stall.contact_of(meta) != ECHO, _stall.contact_of(meta))
    msg = refusal(lambda: _wt_update.stackshot_update(item_id=i, contact=ECHO, sender=builder))
    check(f"{case}: contact= still refuses it", msg.startswith("Refused:") and "is not a front agent" in msg, msg or rd(i)["metadata"])

# ---- the lead is worked out when the contact is read and is never stored, so listing it as a front agent elsewhere later changes nothing it is sent
from stackshot.service import repoint as _repoint
for p in (T / "store").glob("?/*.json"): p.unlink()
golf = made(mk(project="projects/golf", sender=BUILD, mover=LONE, next=f"{LONE}: build it"))      # not the lead's own item: the creator may be named once it is a front agent
put(60, contact=MAIN); _wt_update.stackshot_update(item_id="a60", sender=BUILD, project="projects/golf")
put(61, project="projects/golf", contact="home-golf-leaver"); _contacts._contact_fall_retired("home-golf-leaver")
put(62, project="projects/golf", contact="home-golf-turned"); _contacts._contact_fall_background("home-golf-turned")
put(63, project="projects/golf", contact=SIDE); _repoint.repoint(SIDE, BUILD, apply=True)
put(64, project="projects/golf"); _contacts._contact_backfill(dry=False)
paths = {"create": golf, "re-file": "a60", "retire": "a61", "turn background": "a62", "repoint": "a63", "backfill": "a64"}
for what, i in paths.items():
    check(f"never stored: {what} on a project with no front agent stores no contact", "contact" not in rd(i)["metadata"], rd(i)["metadata"])
    g = _wt_get.stackshot_get(item_id=i)
    check(f"never stored: …and after {what} get shows the lead", f"contact: {LONE}" in g, g[:500])
ids = ",".join(paths.values())
facts = json.loads(client_reads_svc._client_item_facts("some-session", ids)[2])["items"]
involved = {x["shown"] for x in json.loads(client_reads_svc._client_involved(LONE)[2])["items"]}
check("never stored: item-facts and the lead's `involved` read show it too", {f["contact"] for f in facts.values()} == {LONE} and {sh("a60"), sh("a61"), sh("a62"), sh("a63"), sh("a64")} <= involved, (facts, involved))
REG["pages"]["projects/echo"]["agents"][LONE] = "talks for echo as well"
(T / "store/projects.json").write_text(json.dumps(REG))
_stored_roles.backfill(T / "store")
check("lead listed as a front agent elsewhere: the fixture's premise, it is one now", telling.front_sender(LONE))
for what, i in paths.items():
    meta = rd(i)["metadata"]
    case = f"lead listed as a front agent elsewhere ({what})"
    reached = [n for n, is_contact in _answer_svc._also_reached(meta) if is_contact]
    check(f"{case}: the item sends it no copy of an answer", reached == [], reached)
    check(f"{case}: …and no stall alarm", _stall.contact_of(meta) == "", _stall.contact_of(meta))
    msg = refusal(lambda: _wt_update.stackshot_update(item_id=i, contact=LONE, sender=BUILD))
    check(f"{case}: …and contact= refuses it", msg.startswith("Refused:") and "is not a front agent" in msg, msg or rd(i)["metadata"])
del REG["pages"]["projects/echo"]["agents"][LONE]
(T / "store/projects.json").write_text(json.dumps(REG))
_stored_roles.backfill(T / "store")

# ---- the item page: the side column's second row, "Owner" (the Mover row is the first)
from stackshot.web.ui import render as r2
for p in (T / "store").glob("?/*.json"): p.unlink()
put(30, contact=SIDE); put(31); put(32, contact="home-delta-gone"); put(33, status="completed", contact=SIDE, outcome="done", reason="done"); put(34, project="projects/golf")
_cfg.CFG["client"]["session_view"] = "https://sala.example.org/#s={name}"; _cfg.CFG.setdefault("fleet", {})["tool_name"] = "sala"
def side_of(h): return h.split('<aside class="iside"', 1)[1].split("</aside>", 1)[0]
def board(): return r2.Board(str(T / "store"))
def dts_of(h): return [re.sub(r"<[^>]+>", "", d) for d in re.findall(r"<dt>(.*?)</dt>", side_of(h))]
TIP = "the agent to talk to about this item"
s30 = side_of(board().item_html("a30", answer=None))
dts = re.findall(r"<dt>(.*?)</dt>", s30)
check("item page: a session contact makes no Owner row (the side column opens with Project; no Mover row either)", "Owner" not in [re.sub(r"<[^>]+>", "", d) for d in dts] and "Mover" not in dts and [re.sub(r"<[^>]+>", "", d) for d in dts][:1] == ["Project"], dts)
check("item page: the label's hover text is not on the page", TIP not in s30, s30[:400])
check("item page: the contact's session name and its sala link are not on the page", SIDE not in s30 and f"sala.example.org/#s={SIDE}" not in s30, s30[:600])
check("item page: no explanatory line for a contact either (its hover text is not on the page)", s30.count(TIP) == 0 and "Owner" not in s30.split("<h3>More details</h3>")[0], s30[:400])
s31 = side_of(board().item_html("a31", answer=None))
check("item page: an item with no contact shows no Owner row, and no Mover or Creator row for a session either", "Owner" not in s31 and TIP not in s31 and [re.sub(r"<[^>]+>", "", x) for x in re.findall(r"<dt>(.*?)</dt>", s31)[:1]] == ["Project"], re.findall(r"<dt>(.*?)</dt>", s31)[:3])
s32 = side_of(board().item_html("a32", answer=None, contact=MAIN))
check("item page: the contact the server passes (the derived one) is not named on the page", f"#s={MAIN}" not in s32 and MAIN not in s32 and "home-delta-gone" not in s32, s32[:500])
check("item page: an empty contact from the server (nobody to name) draws no row", "Owner" not in side_of(board().item_html("a32", answer=None, contact="")))
check("item page: a closed item names the contact it had to no one", f"#s={SIDE}" not in side_of(board().item_html("a33", answer=None)) and SIDE not in side_of(board().item_html("a33", answer=None)))
_cfg.CFG["client"]["session_view"] = ""
check("item page: with no fleet tool set the name is not on the page either", SIDE not in side_of(board().item_html("a30", answer=None)) and "#s=" not in side_of(board().item_html("a30", answer=None)))
_cfg.CFG["client"]["session_view"] = "https://sala.example.org/#s={name}"
g_ = board().item_html("a30", answer=None, contact="home-delta-nopane")
check("item page: a contact whose session has no live pane is not named, linked or plain", "home-delta-nopane" not in side_of(g_) and "#s=home-delta-nopane" not in g_, side_of(g_)[:400])
# the routes: the item page through the server, whichever renderer draws it
from starlette.testclient import TestClient
with TestClient(server.mcp.http_app(), base_url="http://localhost") as c:
    ra32, ra31 = c.get("/items/a32"), c.get("/items/a31")
    check("route: /items/<n> answers 200 with no Owner row and no session (not the derived contact, not the stored one)",
          ra32.status_code == 200 and "Owner" not in dts_of(ra32.text) and MAIN not in side_of(ra32.text) and "home-delta-gone" not in side_of(ra32.text), (ra32.status_code, dts_of(ra32.text)[:3]))
    check("route: an item with no contact (a31 stores none; its project has a -main agent) does not show the -main agent", ra31.status_code == 200 and MAIN not in side_of(ra31.text), ra31.status_code)
    ra34 = c.get("/items/a34")
    check("route: an item of a project with no front agent does not show the lead", ra34.status_code == 200 and LONE not in side_of(ra34.text), (ra34.status_code, dts_of(ra34.text)[:3]))
_cfg.CFG["client"]["session_view"] = ""; _cfg.CFG["fleet"]["tool_name"] = ""

# ---- the tool text says it
snap_s = json.dumps(json.loads(pathlib.Path(SCR, "tool_text.snapshot.json").read_text(encoding="utf-8")))
check("tool text: create and update carry the contact parameter and its rule (snapshot)", snap_s.count('"contact": {') >= 2 and snap_s.count("any other name is refused, and the refusal lists the project's front agents with their mandates") >= 2, snap_s[:200])
check("tool text: get names the contact line", "`contact:`" in snap_s)

print(f"{len(ran) - len(fails)}/{len(ran)} checks passed")
sys.stdout.flush()
os._exit(1 if fails else 0)
