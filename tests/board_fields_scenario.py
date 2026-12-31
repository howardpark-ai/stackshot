"""Scenario test for the board's own agents (S3 of the board-roster migration): its front, audit agent and builder stored in the project record, published in the roster as `fields`, and read by the settings' readers when the settings name none. Fixture data, no live store, no network.

Covers: core/board_fields (parse, the tolerant file read, the cached read); the verb `board-set` (set, clear, the same value again, a dry run, the refusals, the record's other sections kept, the roster file following); the roster's `fields`
(build_roster, to_json); config_audit's audit_agent, audit_builder and audit_main (a setting still wins, a missing one asks the record, none gives the default); anchors.sole_front through the stored front; a general_<scope> page key
serving the router's lead step; board_check not calling an empty setting a gap when the record stores it; the session id kept beside front and back.

    tests/run-suite board_fields        → exit 0 / 1"""
import json, logging, os, pathlib, re, subprocess, sys
SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _scratch, _instance, _stored_roles, _env
import _stored_roles
tmp = _scratch.mkdtemp(prefix="boardfields-"); T = pathlib.Path(tmp)
toml = _instance.apply(_instance.base_toml())
# never the host's fleet store
# never the host's transcripts
_env.write(tmp, toml, prefixes=True, transcripts=("transcripts",))
os.environ.pop("CLAUDE_CODE_SESSION_ID", None)
for d in ("store/a", "fleet/a", "state/cache", "brain/projects", "secrets"): (T / d).mkdir(parents=True)
FM, FB = "home-fore-main", "home-fore-builder"          # fore: a front agent and a builder
SB, SX = "home-solo-builder", "home-solo-extra"          # solo: two background agents, no front (the builder's mandate says build)
AUD, BLD, FRT = "home-board-audit", "home-board-builder", "home-board-front"      # agents the board's record will name; no page lists them
(T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "testbox", "claude": "1.0.0"}))
NAMES = (FM, FB, SB, SX, AUD, BLD, FRT)
(T / "fleet/a/sessions.json").write_text(json.dumps({f"00000000-0000-4000-8000-0000000000{i:02d}": {"name": n, "machine": "a", "url": "", "seen": "x"} for i, n in enumerate(NAMES, 1)}))
(T / "store/next-id").write_text("40"); (T / "store/anchors.json").write_text("{}")
def page(key, agents=""):
    (T / f"brain/{key}.md").parent.mkdir(parents=True, exist_ok=True)
    (T / f"brain/{key}.md").write_text(f"---\ntype: project\ntitle: {key[9:].title()}\n" + (f"agents:\n{agents}\n" if agents else "") + "status: active\n---\n\n# x\n", encoding="utf-8")
page("projects/fore", f"  {FM}: talks to the owner about fore\n  background:\n    {FB}: builds fore")
page("projects/solo", f"  background:\n    {SB}: builds the solo parts\n    {SX}: answers questions")
sys.path.insert(0, STACK); logging.disable(logging.INFO)
fails = []; ran = []
def check(name, cond, got=None):
    ran.append(name)
    if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:900]}" if got is not None else ""))

from stackshot.web import server, wiring  # noqa: F401  (installs the hooks)
from stackshot.projects import pages, projects as prj, project_registry as pr, project_verbs as pv
from stackshot.anchors import anchors
from stackshot.core import board_fields as BF, config as C, config_audit as CA, roster as R
from stackshot.tools import board_check as chk
_stored_roles.follow(pages, T / "store", T / "brain")
pages.cmd_registry(quiet=True)
REC = T / "store/project-record.json"
ROSTER = T / "state/roster.json"
def refused(fn):
    try:
        fn(); return None
    except pv.VerbError as e:
        return e
def record(): return json.loads(REC.read_text(encoding="utf-8"))
def with_settings(values, fn):
    """fn() with the settings' (section, key) values replaced by `values` ({} leaves them as the instance has them)."""
    real = C.get
    def get(*keys, **kw):
        return values[keys] if keys in values else real(*keys, **kw)
    C.get = get
    try:
        return fn()
    finally:
        C.get = real
CLEAR = {("audit", "agent"): "", ("audit", "builder"): "", ("audit", "main"): "", ("front", "agent"): ""}

# ---- 1. board_fields: parse and the tolerant read
check("1: parse takes no section as no fields", BF.parse(None) == {})
check("1: parse keeps the three fields", BF.parse({"front": FRT, "audit_agent": AUD, "builder": BLD}) == {"front": FRT, "audit_agent": AUD, "builder": BLD})
for what, sec in (("a section that is no object", ["x"]), ("a field the board does not have", {"boss": FRT}), ("a value that is no text", {"front": 3}), ("an empty name", {"front": ""}), ("a name with spaces round it", {"front": " a "})):
    try:
        BF.parse(sec); ok = False
    except ValueError:
        ok = True
    check(f"1: parse refuses {what}", ok)
check("1: no record file reads as no fields", BF.read_file(T / "store/none.json") == {} and BF.fields() == {} and BF.get(BF.FRONT) == "")
(T / "bad.json").write_text("{not json"); (T / "dmg.json").write_text(json.dumps({"board": {"boss": "x"}})); (T / "arr.json").write_text("[]")
check("1: a record that does not parse, holds a damaged section or is no object reads as no fields, never an error", all(BF.read_file(T / n) == {} for n in ("bad.json", "dmg.json", "arr.json")))

# ---- 2. board-set
before = record() if REC.exists() else {}
r = pv.board_set("audit_agent", AUD, by="cli", dry=True)
check("2: a dry run says the change and writes nothing", r["changed"] and r["previous"] == "" and BF.get("audit_agent") == "" and "board" not in (record() if REC.exists() else {}), r)
r = pv.board_set("audit_agent", AUD, by="cli")
check("2: board-set stores the audit agent in the record's `board` section", r["changed"] and record()["board"] == {"audit_agent": AUD} and BF.get("audit_agent") == AUD, r)
was = REC.read_bytes(); r = pv.board_set("audit_agent", AUD, by="cli")
check("2: the same name again changes nothing and writes nothing", not r["changed"] and REC.read_bytes() == was, r)
pv.board_set("builder", BLD, by="cli"); pv.board_set("front", FRT, by="cli")
check("2: the three fields sit together", record()["board"] == {"audit_agent": AUD, "builder": BLD, "front": FRT} and BF.fields() == {"audit_agent": AUD, "builder": BLD, "front": FRT}, record().get("board"))
check("2: the record's other sections are kept", all(k in record() for k in before if k != "board"), sorted(record()))
r = pv.board_set("builder", "home-board-builder-2", by="cli")
check("2: a new name replaces the old and says what it was", r["changed"] and r["previous"] == BLD and BF.get("builder") == "home-board-builder-2", r)
pv.board_set("builder", BLD, by="cli")
for what, fn in (("a field the board does not have", lambda: pv.board_set("boss", FRT)), ("a name with a space", lambda: pv.board_set("front", "two words")),
                 ("a name with a slash", lambda: pv.board_set("front", "projects/fore")), ("a name of 65 characters", lambda: pv.board_set("front", "a" * 65))):
    e = refused(fn)
    check(f"2: board-set refuses {what} (400)", e is not None and e.status == 400, e)
check("2: a refusal changed nothing", BF.fields() == {"audit_agent": AUD, "builder": BLD, "front": FRT})
bad = record(); bad["board"] = {"boss": "x"}; REC.write_text(json.dumps(bad), encoding="utf-8")
e = refused(lambda: pv.board_set("front", FRT))
check("2: a damaged section is a 409 that says fix it by hand, and is not overwritten", e is not None and e.status == 409 and record()["board"] == {"boss": "x"}, e)
good = record(); good["board"] = {"audit_agent": AUD, "builder": BLD, "front": FRT}; REC.write_text(json.dumps(good), encoding="utf-8")
check("2: the cached read follows the file", BF.fields() == {"audit_agent": AUD, "builder": BLD, "front": FRT})

# ---- 3. the roster publishes the fields
pr._roster_sync_safe()
pub = json.loads(ROSTER.read_text(encoding="utf-8")) if ROSTER.exists() else {}
check("3: roster.json carries `fields`, sorted", pub.get("fields") == {"audit_agent": AUD, "builder": BLD, "front": FRT}, pub.get("fields"))
check("3: the audit agent and the builder the fields name are no entry; the board's front is one (front, a user agent, on no project)", AUD not in pub.get("agents", {}) and BLD not in pub.get("agents", {}) and pub.get("agents", {}).get(FRT, {}).get("front") is True and pub["agents"][FRT]["kind"] == "user" and pub["agents"][FRT]["projects"] == [], list(pub.get("agents", {})))
ros = R.build_roster("home", pr.entries(), prj.registry_raw(), fields={"front": FRT})
check("3: build_roster keeps the fields it is given; to_json writes them", ros.fields == {"front": FRT} and ros.to_json()["fields"] == {"front": FRT})
check("3: with none given the roster's fields are empty", R.build_roster("home", pr.entries(), prj.registry_raw(), fields={}).to_json()["fields"] == {})
# the board-membership rule: the record's front is a member of the board whichever list names it
PG = {"projects/hub": {"agents": {FM: {}, "home-hub-front": {}}, "back_agents": {}}}
REC1 = {"hubrec": {"page": "projects/hub", "status": "active", "agents": {"home-hub-back": {"front": False, "role": "builder"}}}}
REC0 = {"hubrec": {"page": "projects/hub", "status": "active", "agents": {"home-hub-front": {"front": True, "role": "front"}, "home-hub-back": {"front": False, "role": "builder"}}}}
named = R.build_roster("home", REC1, PG, fields={"front": "home-hub-front"})
plain = R.build_roster("home", REC1, PG, fields={})
check("3: the page line of the board's front gives it no project where the record's list omits it: it is a member of the board all the same, on no project", named.entries["home-hub-front"].front and named.entries["home-hub-front"].projects == () and named.front_of_project("projects/hub") == (), (named.entries["home-hub-front"], named.front_of_project("projects/hub")))
check("3: a front the record's list omits and the board does not name is no member (the membership rule stands)", "home-hub-front" not in plain.entries and plain.front_of_project("projects/hub") == ())
check("3: another page agent the list omits is still no member", FM not in named.entries)
alone = R.build_roster("home", {}, {}, fields={"front": "home-lone-front"}).entries.get("home-lone-front")
check("3: a front no list names gets its own entry: front, user, this board, no project", alone is not None and alone.front and alone.kind == "user" and alone.board == "home" and alone.projects == (), alone)
check("3: that entry lists no project and the roster has no front for any", R.build_roster("home", {}, {}, fields={"front": "home-lone-front"}).front_of("home") == ("home-lone-front",))
other = R.build_roster("home", {}, {}, {"away": {"home-lone-front": {"role": "front", "project": "x/y"}}}, fields={"front": "home-lone-front"})
check("3: a front also on another board's roles is this board's entry, with the conflict reported", other.entries["home-lone-front"].board == "home" and any(d.kind == R.BOARD_CONFLICT for d in other.drift))
pv.board_set("front", "")
check("3: an empty name takes the field off the record and the published file", "front" not in record()["board"] and "front" not in json.loads(ROSTER.read_text(encoding="utf-8"))["fields"], record().get("board"))
pv.board_set("front", FRT)

# ---- 4. config_audit: the setting wins, the record answers a missing one, the default is last
check("4: a setting still wins over the record", with_settings({("audit", "agent"): "set-audit", ("audit", "builder"): "set-builder", ("audit", "main"): "set-main"}, lambda: (CA.audit_agent(), CA.audit_builder(), CA.audit_main())) == ("set-audit", "set-builder", "set-main"))
check("4: a missing setting asks the record: audit agent, builder, and main falls to the builder", with_settings(CLEAR, lambda: (CA.audit_agent(), CA.audit_builder(), CA.audit_main())) == (AUD, BLD, BLD))
check("4: a main set by the settings is kept beside a stored builder", with_settings({**CLEAR, ("audit", "main"): "set-main"}, lambda: (CA.audit_main(), CA.audit_builder())) == ("set-main", BLD))
for f in ("audit_agent", "builder"): pv.board_set(f, "")
check("4: with neither, the defaults answer", with_settings(CLEAR, lambda: (CA.audit_agent(), CA.audit_main())) == (CA.AUDIT_AGENT, CA.AUDIT_MAIN) and with_settings(CLEAR, CA.audit_builder) == C.AUDIT_BUILDER)
pv.board_set("audit_agent", AUD); pv.board_set("builder", BLD)
check("4: is_audit_sender knows the stored audit agent", with_settings(CLEAR, lambda: CA.is_audit_sender(AUD)))

# ---- 5. the front
check("5: front_value answers the setting first, then the record", with_settings({("front", "agent"): FM}, anchors.front_value) == FM and with_settings(CLEAR, anchors.front_value) == FRT)
pv.board_set("front", FM)
check("5: sole_front names the stored front once a page lists it as a front agent", with_settings(CLEAR, anchors.sole_front) == FM, with_settings(CLEAR, anchors.sole_front))
pv.board_set("front", FRT)
check("5: a stored front no page lists is a member of the board all the same: the roster has its entry and sole_front names it", with_settings(CLEAR, anchors.sole_front) == FRT, with_settings(CLEAR, anchors.sole_front))
# the roster knows an agent no page row lists: the live registry asks it (the roster is built by hand and put in place of the board's own), a copy of the registry keeps its pages' answer
def roster_of(**agents):
    rec = {"recd-record": {"name": "recd", "agents": {n: {"front": f, "role": "front" if f else "builder", **({"surface": "slack"} if sf else {})} for n, (f, sf) in agents.items()}}}
    return R.build_roster("home", rec, {}, others={"away": {AWAY: {"role": "front", "project": "projects/away"}}})
AWAY, SURF, GHOST, BACK = "away-front-main", "home-recd-slack", "home-recd-ghost", "home-recd-builder"
real_roster = anchors._roster
anchors._roster = lambda: roster_of(**{FRT: (True, False), SURF: (True, True), BACK: (False, False)})
try:
    GEN = {("router", f"general_{sc}"): FRT for sc in dict.fromkeys([prj.derive_scope("projects/solo", anchors.registry().get("projects/solo") or {}, anchors.registry()), prj.default_scope()])}
    def asked(reg=None):
        live = anchors.registry() if reg is None else reg
        return (anchors.sole_front(live), anchors.general_main("projects/solo", live)[0], anchors.fallback_main("projects/solo", live), anchors.contact_main("projects/solo", live))
    live_ask = with_settings({**CLEAR, **GEN}, asked); copy_ask = with_settings({**CLEAR, **GEN}, lambda: asked(dict(anchors.registry())))
    check("5: the board's front the roster lists and no page does answers from sole_front, general_main, fallback_main and contact_main on the live registry", live_ask == (FRT,) * 4, live_ask)
    check("5: a plain copy of the registry keeps its pages' answer: nobody", copy_ask == ("",) * 4, copy_ask)
    check("5: the page it names is the project the roster lists it on", anchors._general_resolve(FRT, anchors.registry()) == (FRT, "recd-record"), anchors._general_resolve(FRT, anchors.registry()))
    for what, name in (("a surface (Slack) agent", SURF), ("an agent of another board", AWAY), ("a name the roster has no entry for", GHOST)):
        check(f"5: {what} named as the front does not resolve on the live registry, front or back", anchors._general_resolve(name, anchors.registry()) == ("", "") and anchors._general_resolve(name, anchors.registry(), back=True) == ("", ""), (name, anchors._general_resolve(name, anchors.registry(), back=True)))
        want = AWAY if name == AWAY else ""      # the one `[front] agent` is the operator's word that it is this board's front, so an entry of another board resolves; a surface agent and an unknown name still do not
        check(f"5: …as the one `[front] agent`: {what}", with_settings({**CLEAR, ("front", "agent"): name}, anchors.sole_front) == want)
    check("5: a background session of this board resolves for the lead step only", anchors._general_resolve(BACK, anchors.registry()) == ("", "") and anchors._general_resolve(BACK, anchors.registry(), back=True)[0] == BACK)
    check("5: a plain dict registry keeps the page answer for every one of them", all(anchors._general_resolve(n, dict(anchors.registry()), back=b) == ("", "") for n in (FRT, SURF, AWAY, GHOST, BACK) for b in (False, True)))
finally:
    anchors._roster = real_roster
pv.board_set("front", "")
check("5: no front stored and none set: nothing changes", with_settings(CLEAR, anchors.sole_front) == "")

# ---- 6. a general_<scope> page key serves the lead step
reg = anchors.registry()
check("6: a page key whose page lists a front agent gives it, with or without `back`", anchors._general_resolve("projects/fore", reg)[0] == FM and anchors._general_resolve("projects/fore", reg, back=True)[0] == FM)
check("6: a page key whose page lists no front agent gives nothing to the front step", anchors._general_resolve("projects/solo", reg) == ("", ""))
lead = anchors._general_resolve("projects/solo", reg, back=True)
check("6: the lead step gives that page's lead (the builder by its mandate), and names the page", lead == (SB, "projects/solo"), lead)
check("6: a page key that is no page names no one", anchors._general_resolve("projects/nowhere", reg, back=True) == ("", ""))

# ---- 7. board check
def gaps(cfg):
    return {w for w, _, _ in chk.static_problems(cfg, T / "stackshot.toml", None, T / "units")}
store = {"paths": {"store": str(T / "store")}}
empty = {**store, "audit": {"agent": "", "builder": "", "project": ""}}
g = gaps(empty)
check("7: an empty [audit] agent and builder are no gap while the record stores them", "[audit] agent" not in g and "[audit] builder" not in g and "[audit] project" in g, g)
pv.board_set("audit_agent", "")
g = gaps(empty)
check("7: with the audit agent off the record that one is a gap again, the builder still is not", "[audit] agent" in g and "[audit] builder" not in g, g)
pv.board_set("audit_agent", AUD)
check("7: a board whose store holds no record still gets the gap", {"[audit] agent", "[audit] builder"} <= gaps({"paths": {"store": str(T / "nowhere")}, "audit": {"agent": "", "builder": ""}}))

# ---- 8. the board's front is a member of the board with no list at all, but its project comes from the record alone: emptying the record's agents map of its project leaves it on no project
(T / "brain/projects/hubp.md").write_text("---\ntype: project\ntitle: Hubp\nkeeper: home-hubp-front\nagents:\n  home-hubp-front: talks to the owner\n  background:\n    home-hubp-back: builds\nstatus: active\n---\n\n# x\n", encoding="utf-8")
pages.cmd_registry(quiet=True)
pages.cmd_registry(quiet=True)          # again, now that the record lists the page's agents: the keeper mark is read against them
pv.agent_role("projects/hubp", "home-hubp-back", "builder")
pv.board_set("front", "home-hubp-front")
def reads():
    ros = pr.roster_build(others={}); reg = anchors.registry()
    roles = anchors.file_roles(reg, None, {}, ros)
    pr._roster_sync_safe()
    pub = json.loads(ROSTER.read_text(encoding="utf-8"))
    return {"roles": roles.get("home-hubp-front"), "entry": ros.entries.get("home-hubp-front"), "fronts": ros.front_of_project("projects/hubp"), "fields": dict(ros.fields), "projects": sorted(k for k in ros.projects if k.startswith("projects/hubp")),
            "published": pub["agents"].get("home-hubp-front"), "main": (anchors.fallback_main("projects/hubp"), anchors.has_front("projects/hubp"), anchors.contact_main("projects/hubp"))}
listed_reads = reads()
check("8: with the list, the front is front on its project, keeper, and the board's front is the one named", listed_reads["roles"] == {"role": "front", "project": "projects/hubp", "keeper": True} and listed_reads["fronts"] == ("home-hubp-front",) and listed_reads["main"] == ("home-hubp-front", True, "home-hubp-front"), listed_reads)
d = record()
for v in d["projects"].values():
    if v.get("page") == "projects/hubp": v["agents"] = {}
REC.write_text(json.dumps(d))
empty_reads = reads()
check("8: with the record's list empty the page's list gives the front no project: it stays a member of the board, a front on no project", empty_reads["fronts"] == () and empty_reads["entry"] is not None and empty_reads["entry"].front and empty_reads["entry"].projects == (), empty_reads)

# ---- 9. the front's own entry lives on the board record (front_agent): removing the front's line from its project's entry changes no answer
FRC, BCK, MAN = "home-cosp-front", "home-cosp-back", "talks to the owner about cosp"
(T / "brain/projects/cosp.md").write_text("---\ntype: project\ntitle: Cosp\nstatus: active\n---\n\n# x\n", encoding="utf-8")      # no `agents:` and no `keeper:` line: the record is the only place the front is listed
pages.cmd_registry(quiet=True)
pv.adopt("projects/cosp", name="home-cosp", by="cli")
COSID = pr.by_page().get("projects/cosp")
FROW = {"front": True, "role": "front", "mandate_line": MAN, "keeper": True}
BROW = {"front": False, "role": "builder", "mandate_line": "builds cosp"}
def set_record(agents, board):
    d = record()
    d["projects"][COSID]["agents"] = agents; d["projects"][COSID]["agent_prefix"] = "home-cosp"
    d["board"] = board
    REC.write_text(json.dumps(d), encoding="utf-8")
FA = {"name": FRC, "mandate_line": MAN, "keeper": True}
def reads9():
    from stackshot.router import router as RT
    from stackshot.audit import page_agents as PAR; from stackshot.tools import registry_report as rreport
    ros = pr.roster_build(others={}); reg = anchors.registry(); roles = anchors.file_roles(reg, None, {}, ros)
    pr._roster_sync_safe(); pub = json.loads(ROSTER.read_text(encoding="utf-8"))
    row = reg["projects/cosp"]; cx = RT.Context()
    return {"has_front": anchors.has_front("projects/cosp"), "fronts": ros.front_of_project("projects/cosp"), "entry": ros.entries.get(FRC), "roles": roles.get(FRC), "published": pub["agents"].get(FRC),
            "mark": {k: row.get(k) for k in ("session", "role", "keeper_agent", "keeper_source")}, "mandates": dict(row.get("agents") or {}),
            "projects": sorted(k for k in ros.projects if k.startswith("projects/cosp")), "front_field": ros.fields.get("front"),
            "router": (cx.agents("projects/cosp"), cx.agents("projects/fore"), cx._mandate(FRC, False)),
            "recipients": (rreport.recipient({"project": COSID, "page": "projects/cosp"}, pr.entries(), reg, {FRC}), PAR.recipient("projects/cosp", reg, {FRC})),
            "listed": pages.agent_listed(FRC)}
set_record({FRC: FROW, BCK: BROW}, {"front": FRC})
with_line = reads9()
check("9: with the line on the entry the front is front and keeper of its project", with_line["has_front"] and with_line["fronts"] == (FRC,) and (with_line["roles"] or {}).get("keeper") is True and with_line["mandates"].get(FRC) == MAN, with_line)
set_record({BCK: BROW}, {"front": FRC, "front_agent": FA})
no_line = reads9()
for k in with_line:
    check(f"9: with the front's line removed and front_agent stored, `{k}` is as with the line", no_line[k] == with_line[k], (k, no_line[k], with_line[k]))
set_record({FRC: FROW, BCK: BROW}, {"front": FRC, "front_agent": FA})
check("9: front_agent stored beside the line changes no answer", reads9() == with_line)
set_record({BCK: BROW}, {"front": FRC})
bare = reads9()
check("9: without front_agent the removed line still removes the front's keeper mark and its mandate (the behavior before)", (bare["roles"] or {}).get("keeper") is not True and FRC not in bare["mandates"], bare["roles"])
check("9: lay_front_agent with no front_agent hands the entries back as they are", BF.lay_front_agent(pr.entries(), {"front": FRC}) is pr.entries())
# the project it serves: the longest prefix wins, the same every time, nothing when none matches
E9 = {"b1": {"page": "x/one", "agent_prefix": "ab", "agents": {}}, "b2": {"page": "x/two", "name": "ab-cd", "agents": {}}, "b3": {"page": "x/three", "agent_prefix": "ab", "status": "archived", "agents": {}}, "b4": {"page": "x/four", "agent_prefix": "ab-cd"}}
laid = BF.lay_front_agent(E9, {"front_agent": {"name": "ab-cd-ef", "mandate_line": "m", "keeper": False}})
check("9: the project served is the one with the longest matching prefix that has an agents map and is not archived", list(laid["b2"]["agents"]) == ["ab-cd-ef"] and laid["b1"] == E9["b1"] and laid["b3"] == E9["b3"] and laid["b4"] == E9["b4"], laid)
check("9: a name no prefix matches lays nothing", BF.lay_front_agent(E9, {"front_agent": {"name": "zz-front", "mandate_line": "m", "keeper": False}}) is E9)
check("9: a front already listed on any entry lays nothing", BF.lay_front_agent({**E9, "b4": {"page": "x/four", "agents": {"AB-cd-ef": {}}}}, {"front_agent": {"name": "ab-cd-ef", "mandate_line": "m", "keeper": False}})["b2"] == E9["b2"])
two = BF.lay_front_agent({"b1": {"page": "x/one", "agent_prefix": "ab", "agents": {"ab-k": {"keeper": True}}}}, {"front_agent": {"name": "ab-f", "mandate_line": "m", "keeper": True}})
check("9: the keeper flag is not laid where another agent of the map holds it", "keeper" not in two["b1"]["agents"]["ab-f"] and two["b1"]["agents"]["ab-f"]["role"] == "front" and "front" not in two["b1"]["agents"]["ab-f"], two)
# board-set: the object, its refusals
set_record({BCK: BROW}, {})
pv.board_set("front", FRC)
r = pv.board_set("front_agent", FRC, mandate_line=MAN, keeper=True)
check("9: board-set front_agent stores the object beside front", r["changed"] and record()["board"] == {"front": FRC, "front_agent": FA} and BF.fields() == {"front": FRC, "front_agent": FA}, record().get("board"))
was = REC.read_bytes(); r = pv.board_set("front_agent", FRC, mandate_line=MAN, keeper=True)
check("9: the same object again changes nothing", not r["changed"] and REC.read_bytes() == was, r)
for what, fn, code in (("no mandate line", lambda: pv.board_set("front_agent", FRC), 400), ("a name that is not the front", lambda: pv.board_set("front_agent", FM, mandate_line=MAN), 409),
                       ("taking the front off while front_agent is stored", lambda: pv.board_set("front", ""), 409), ("a mandate line on another field", lambda: pv.board_set("builder", BLD, mandate_line=MAN), 400)):
    e = refused(fn)
    check(f"9: board-set refuses {what} ({code})", e is not None and e.status == code and REC.read_bytes() == was, e)
for what, fa in (("an unknown key", {**FA, "role": "x"}), ("a name that differs from front", {**FA, "name": FM}), ("a keeper that is no boolean", {**FA, "keeper": "yes"}), ("an empty mandate line", {**FA, "mandate_line": " "}), ("no object", FRC)):
    try:
        BF.parse({"front": FRC, "front_agent": fa}); ok = False
    except ValueError:
        ok = True
    check(f"9: parse refuses front_agent with {what}", ok)
try:
    BF.parse({"front_agent": FA}); ok = False
except ValueError:
    ok = True
check("9: parse refuses front_agent with no front", ok)
r = pv.board_set("front_agent", "")
check("9: an empty name takes front_agent off and keeps front", r["changed"] and record()["board"] == {"front": FRC}, record().get("board"))

# ---- 10. agent_retire of the board's front agent: it stays on the roster through front_agent, so the keeper mark is not moved
MAIN = "home-cosp-main"
MROW = {"front": False, "role": "lead", "mandate_line": "keeps cosp going"}
def flagged():
    return sorted(n for n, a in record()["projects"][COSID]["agents"].items() if a.get("keeper"))
set_record({FRC: FROW, BCK: BROW}, {"front": FRC, "front_agent": FA})
before10 = reads9()
r = pv.agent_retire("projects/cosp", FRC, by="cli")
after10 = reads9()
check("10: retire of the front agent that holds the mark: the line is off the map and former_agents notes it", r["result"] == "line removed" and FRC not in record()["projects"][COSID]["agents"] and FRC in r["entry"].get("former_agents", []), (r["result"], list(record()["projects"][COSID]["agents"]), r["entry"].get("former_agents")))
check("10: ... the mark is not moved or cleared, and the answer says so in one line", "keeper" not in r and r.get("lines") == [f"keeper of {COSID}: left on {FRC} (the board's front agent)"], r)
check("10: ... the laid row, roles entry and keeper of the project are the same before and after", after10 == before10 and after10["mark"]["keeper_agent"] == FRC and (after10["roles"] or {}).get("keeper") is True, (before10, after10))
set_record({FRC: FROW, BCK: {**BROW, "keeper": True}, MAIN: MROW}, {"front": FRC, "front_agent": {**FA, "keeper": False}})
r = pv.agent_retire("projects/cosp", FRC, by="cli")
check("10: front_agent.keeper false: the retire moves the mark as for any agent", r.get("keeper") == {"from": FRC, "to": BCK} and flagged() == [BCK], (r, flagged()))
set_record({FRC: {**FROW, "keeper": False}, BCK: {**BROW, "keeper": True}, MAIN: MROW}, {"front": FRC, "front_agent": FA})
r = pv.agent_retire("projects/cosp", BCK, by="cli")
check("10: a marked agent that is not the board's front: the mark moves as before", r.get("keeper") == {"from": BCK, "to": FRC} and flagged() == [FRC] and not any("front agent" in l for l in r.get("lines", [])), (r.get("keeper"), r.get("lines"), flagged()))
set_record({FRC: FROW, BCK: BROW}, {"front": FRC})
r = pv.agent_retire("projects/cosp", FRC, by="cli")
check("10: no front_agent stored: the retire of the marked front moves the mark as before", r.get("keeper") == {"from": FRC, "to": BCK} and flagged() == [BCK], (r, flagged()))

# ---- 11. tools/project.py agent-retire: the archive rule is said aloud, and it never empties the board's front agent's roster row
import contextlib, io
from stackshot.tools import project as PCLI
BC2 = "home-cosp-back2"
def cli(*argv):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        rc = PCLI.main(list(argv))
    return rc, out.getvalue(), err.getvalue()
def front_row():
    ros = pr.roster_build(others={})
    return ros.front_of_project("projects/cosp"), [m.project for m in ros.entries[FRC].projects] if FRC in ros.entries else None
set_record({BCK: BROW, BC2: BROW}, {"front": FRC, "front_agent": FA})
row0 = front_row()
check("11: before: the front agent's roster row names its project", row0[0] == (FRC,) and row0[1] == ["projects/cosp"], row0)
rc, out, err = cli("agent-retire", "projects/cosp", BC2)
check("11: retiring a non-last agent: no archive, no archive line, the record stays active and the roster row is as it was", rc == 0 and "archived" not in out and record()["projects"][COSID].get("status", "active") == "active" and front_row() == row0, (rc, out, err, front_row()))
rc, out, err = cli("agent-retire", "projects/cosp", BCK)
check("11: retiring the last agent of the project the board's front agent is laid on: not archived (it stays staffed by the front)", rc == 0 and "archived (its last agent retired)" not in out and record()["projects"][COSID].get("status", "active") == "active", (rc, out, err, record()["projects"][COSID].get("status")))
check("11: …and the front agent's roster row still names the project, front true", front_row() == row0 and pr.roster_build(others={}).entries[FRC].front, front_row())
SOLO = pr.by_page()["projects/solo"]          # the record already holds the project, listing the two back agents
check("11: a project with two back agents and no front agent laid on it: the retire of the first does not archive it", cli("agent-retire", "projects/solo", SB)[1].find("archived") < 0 and record()["projects"][SOLO].get("status", "active") == "active", record()["projects"][SOLO])
rc, out, err = cli("agent-retire", "projects/solo", SX)
rec_solo = record()["projects"][SOLO]
check("11: the last agent of a project with no front laid on it: archived, said on its own line, the reason kept on the record", rc == 0 and "project projects/solo archived (its last agent retired)" in out.splitlines()[-1] + "\n".join(out.splitlines()) and rec_solo.get("status") == "archived" and rec_solo.get("retired", {}).get("why"), (rc, out, err, rec_solo))
# the explicit archive of the project the front agent is laid on says what it does to the roster row
set_record({BCK: BROW}, {"front": FRC, "front_agent": FA})
r = pv.archive("projects/cosp", by="cli")
check("11: archiving by hand the project the front agent is laid on warns that its roster row names no project", "front agent" in r.get("warning", "") and FRC in r.get("warning", "") and front_row()[1] == [], (r.get("warning"), front_row()))

# 12. one front on a personal board: the verbs refuse a second one, and `back` never names a front
ONE = "home-cosp-front-two"
set_record({FRC: FROW, BCK: BROW}, {"front": FRC})
d12 = record(); d12["projects"][COSID]["status"] = "active"; d12["projects"][COSID].pop("retired", None); REC.write_text(json.dumps(d12), encoding="utf-8")      # section 11 ended with it archived
def personal(fn): return with_settings({("board", "kind"): "personal"}, fn)
was = REC.read_bytes()
e = personal(lambda: refused(lambda: pv.agent_add("projects/fore", ONE, True, MAN, by="cli")))
check("12: personal: a second front beside the board's front is refused (409), nothing written", e is not None and e.status == 409 and "one front agent" in e.message and REC.read_bytes() == was, e and e.message)
e = personal(lambda: refused(lambda: pv.board_set("front", "home-cosp-other", by="cli")))
check("12: personal: board-set front naming another than the listed front agent is refused (409)", e is not None and e.status == 409 and FRC in e.message and REC.read_bytes() == was, e and e.message)
e = personal(lambda: refused(lambda: pv.board_set("back", FRC.upper(), by="cli")))
check("12: board-set back naming a listed front agent, in another case, is refused (400)", e is not None and e.status == 400 and REC.read_bytes() == was, e and e.message)
r = personal(lambda: pv.board_set("back", BCK, by="cli"))
check("12: board-set back stores a back agent's name", r["changed"] and record()["board"] == {"front": FRC, "back": BCK}, record()["board"])
e = with_settings({("board", "kind"): "shared"}, lambda: refused(lambda: pv.board_set("front", BCK, by="cli")))
check("12: board-set front naming the board's back is refused (400)", e is not None and e.status == 400, e and e.message)
r = with_settings({("board", "kind"): "shared"}, lambda: pv.agent_add("projects/fore", ONE, True, MAN, by="cli"))
check("12: a shared board may list a second front", pr.agent_is_front(record()["projects"][r["project"]]["agents"][ONE]) if r.get("project") in record()["projects"] else ONE in REC.read_text(), r)

# 13. front and back keep the session's permanent id: a rename with no alias is followed by every reader, a name another session takes over is not
from stackshot.fleet import front_door as FD, sessions_registry as SR
reg_dir = T / "links"; (reg_dir / "a").mkdir(parents=True)
PF, PB, PO = (f"5e550000-0000-4000-8000-0000000000{i:02d}" for i in (1, 2, 3))
def registry(rows):
    (reg_dir / "a/session-registry.json").write_text(json.dumps({"schema": 1, "sessions": {i: {"id": i, "name": n, "state": "live", "aliases": [], "transcripts": []} for i, n in rows.items()}}))
    SR.reset()
CF, CB = "home-cos", "home-cos-back"
C.CFG.setdefault("client", {})["session_links"] = str(reg_dir); registry({PF: CF, PB: CB})
set_record({}, {"front": CF, "back": CB, "front_agent": {"name": CF, "mandate_line": MAN, "keeper": False}})
def kept(k):
    return (record().get("board_ids") or {}).get(k)


def old_parse(section):      # the field check of a server from before board_ids: any key it does not know makes the whole section read as damaged
    bad = set(section) - {"front", "back", "audit_agent", "builder", "front_agent"}
    if bad:
        raise ValueError(f"board field {sorted(bad)[0]!r}")
    return section


def old_rename(field, new):      # what such a server writes on a rename: the name in `board`, every other top-level key carried through its own read and write
    with pv.prj.locked():
        d = pv.prj._read(); d["extra"]["board"][field] = new; pv.prj._write(d)


r = pv.board_set("front", CF, by="cli"); pv.board_set("back", CB, by="cli")
check("13: board-set of the stored name adds the id the record lacked", r["changed"] and kept("front") == {"id": PF, "name": CF} and kept("back") == {"id": PB, "name": CB}, record())
check("13: a server from before the ids reads the whole section", old_parse(record()["board"]) == {"front": CF, "back": CB, "front_agent": record()["board"]["front_agent"]}, record()["board"])
check("13: a reader is given names only", set(BF.fields()) == {"front", "back", "front_agent"}, BF.fields())
check("13: the same name again changes nothing", not pv.board_set("back", CB, by="cli")["changed"])
was = REC.read_bytes(); registry({PF: "desk-front", PB: "desk-back"})
check("13: after a rename with no alias and no write, front and back are the new names", (BF.get(BF.FRONT), FD.door_back(), anchors.front_value()) == ("desk-front", "desk-back", "desk-front") and BF.fields()["front_agent"]["name"] == "desk-front" and REC.read_bytes() == was, BF.fields())
check("13: the roster publishes the new names", pr._bf.read_file(REC) == BF.fields() and BF.read_file(REC)["back"] == "desk-back", BF.read_file(REC))
for mod in ("stackshot.projects.pages", "stackshot.projects.project_registry"):
    out = subprocess.run([sys.executable, "-c", f"import {mod}\nfrom stackshot.core import board_fields as b\nprint(b.NAME_OF is not None)"], capture_output=True, text=True, cwd=str(pathlib.Path(BF.__file__).parents[2]))
    check(f"13: importing {mod} alone lets the fields follow a rename", out.stdout.strip() == "True", out.stdout + out.stderr[-400:])
C.CFG["client"]["session_links"] = ""; SR.reset(); SR._NAMES.clear()
check("13: with no registry the stored names stand", (BF.get(BF.FRONT), BF.get(BF.BACK)) == (CF, CB), BF.fields())
C.CFG["client"]["session_links"] = str(reg_dir); registry({PF: "desk-front", PB: "desk-back", PO: CB})
check("13: a live session that holds the stored name has the field while it holds it", BF.get(BF.BACK) == CB, BF.fields())
registry({PF: "desk-front", PB: "desk-back", PO: "other-desk"})
check("13: a rename of the session that took the old name does not move the field", pv.board_agent_rename(CB, "other-desk", by="session-rename")["board"] == [] and record()["board"]["back"] == CB and BF.get(BF.BACK) == "desk-back", record()["board"])
registry({PF: "desk-front", PB: "desk-back", PO: CB})
r = pv.board_agent_rename(CB, "desk-back", by="session-rename")
check("13: the rename of the field's own session is stored with its id", r["board"] == ["back"] and record()["board"]["back"] == "desk-back" and kept("back") == {"id": PB, "name": "desk-back"}, (r, record()))
check("13: a repeat of it changes nothing", pv.board_agent_rename(CB, "desk-back", by="session-rename")["board"] == [])
old_rename("back", "older-desk")
check("13: after an older server's rename the new code reads that name, not the kept id's", BF.get(BF.BACK) == "older-desk" and kept("back") == {"id": PB, "name": "desk-back"}, (BF.fields(), record()))
r = pv.board_set("back", "older-desk", by="cli")
check("13: the next write drops the id that no longer belongs to the name", kept("back") is None and BF.get(BF.BACK) == "older-desk" and r["changed"], record())
e = refused(lambda: pv.board_set("back", PF, by="cli"))
check("13: board-set back naming the front by its id is refused (400)", e is not None and e.status == 400, e and e.message)
pv.board_set("front_agent", ""); pv.board_set("back", "")
check("13: taking a field off takes its id off", set(record()["board"]) == {"front"} and set(record()["board_ids"]) == {"front"}, record())
check("13: a damaged board_ids is ignored", BF.current({"front": CF}, "x") == {"front": CF} and BF.current({"front": CF}, {"front": {"name": CF, "id": 3}}) == {"front": CF})
C.CFG["client"]["session_links"] = ""; SR.reset()

# 14. a stored id is followed only where a rename would be, and a refused follow is logged once
C.CFG["client"]["session_links"] = str(reg_dir)
class Lines(logging.Handler):
    def __init__(self):
        super().__init__(); self.said = []
    def emit(self, rec):
        self.said.append(rec.getMessage())
def front_and_back(agents=None):
    registry({PF: CF, PB: CB}); set_record(agents or {}, {})
    pv.board_set("front", CF, by="cli"); pv.board_set("back", CB, by="cli")
def refusals_logged(fn):
    h = Lines(); logging.getLogger("stackshot.core.board_fields").addHandler(h); logging.disable(logging.NOTSET); BF._TOLD.clear()
    try:
        fn(); fn()
    finally:
        logging.disable(logging.INFO); logging.getLogger("stackshot.core.board_fields").removeHandler(h)
    return [x for x in h.said if "not followed" in x]
def door(): return (BF.get(BF.FRONT), BF.get(BF.BACK), FD.door_for(CF))

front_and_back(); registry({PF: CF, PB: CF})
said = refusals_logged(BF.fields)
check("14: a back renamed to the front's name is not followed: front and back stay two and the door stays on", door() == (CF, CB, CB), door())
check("14: …and the refusal is logged once", len(said) == 1, said)
e = refused(lambda: pv.board_agent_rename(CB, CF, by="session-rename"))
check("14: …and the server's rename of it is refused, nothing written", e is not None and record()["board"]["back"] == CB, (e, record()["board"]))
front_and_back(); registry({PB: CF})
check("14: a back renamed to the front's name is not followed where the registry holds no front session", BF.get(BF.BACK) == CB, BF.fields())
front_and_back(); registry({PF: CF, PB: "desk-other", PO: "desk-other"})
said = refusals_logged(BF.fields)
check("14: a back renamed to another live session's name is not followed: the front's lines stay off that name", door() == (CF, CB, CB), door())
check("14: …and the refusal is logged once", len(said) == 1, said)
front_and_back({"desk-listed": BROW}); registry({PF: CF, PB: "desk-listed"})
check("14: a back renamed to a name a project lists is not followed", BF.get(BF.BACK) == CB, BF.fields())
front_and_back(); old_rename("back", "older-desk"); old_rename("back", CB); registry({PF: CF, PB: "desk-back", PO: CB})
check("14: after an older server set another name and the first one again for a new session, the old id is not followed", door() == (CF, CB, CB), door())
registry({PF: CF, PB: "desk-back-2", PO: CB})
check("14: …and a later rename of the old session does not move the new one's field", pv.board_agent_rename("desk-back", "desk-back-2", by="session-rename")["board"] == [] and record()["board"]["back"] == CB, record()["board"])

# a member's rename that is not followed (member_scope.as_reported: unfollowed) lets go of the id too
from stackshot.fleet import clients as CL
T1 = "7a000000-0000-4000-8000-000000000001"
def member_registry(name):
    (reg_dir / "a/session-registry.json").write_text(json.dumps({"schema": 1, "sessions": {PB: {"id": PB, "name": name, "state": "live", "aliases": [], "transcripts": [{"id": T1}]}}})); SR.reset()
def report(name):
    CL.register("memberbox", {"uuid": T1, "name": name, "member": True, "unfollowed": True})
member_registry(CB); set_record({}, {}); pv.board_set("back", CB, by="cli"); report(CB)
member_registry("desk-theirs"); report("desk-theirs")
check("14: a member's unfollowed rename of the session a field keeps: the field reads the stored name", BF.get(BF.BACK) == CB and kept("back") == {"name": CB, "unfollowed": True} and record()["board"]["back"] == CB, (BF.fields(), record()))
# 15. a refused follow stays refused while the registry reads empty; agent-move asks the fields as every reader does
C.CFG["client"]["session_links"] = str(reg_dir)
front_and_back(); registry({PF: CF, PB: "desk-other", PO: "desk-other"})
before15 = BF.get(BF.BACK); registry({})
check("15: a follow refused from a registry that read is still refused while the registry reads empty", (before15, BF.get(BF.BACK)) == (CB, CB), BF.fields())
front_and_back({"desk-listed": {**BROW, "role": "lead"}}); registry({PF: "desk-listed", PB: CB})
def move(name):
    return refused(lambda: pv.agent_move("projects/cosp", name, "projects/hubp", by="cli", dry=True))
e = move("desk-listed")
check("15: the front renamed to a name a project lists is not followed, so that listed agent can be moved", BF.get(BF.FRONT) == CF and e is None, e and e.message)
front_and_back({CF: {**BROW, "role": "lead"}}); registry({PF: "desk-front", PB: CB})
e = move(CF)
check("15: the name the record writes for the front is not moved off the board while the front reads a followed name", BF.get(BF.FRONT) == "desk-front" and e is not None and e.status == 409 and "front" in e.message, e and e.message)
C.CFG["client"]["session_links"] = ""; SR.reset()

# 16. a name stored with no id (a record from before the ids, or set while the registry did not know the session) reads as the name that session has now
from stackshot.service import member_scope as MS
def renamed_with_alias(state="live"):
    (reg_dir / "a/session-registry.json").write_text(json.dumps({"schema": 1, "sessions": {
        PF: {"id": PF, "name": "desk-front", "state": state, "aliases": [CF], "transcripts": []},
        PB: {"id": PB, "name": "desk-back", "state": state, "aliases": [CB], "transcripts": [{"id": T1}]}}})); SR.reset()
def plain():      # the record with the two names and no `board_ids`
    set_record({}, {"front": CF, "back": CB, "front_agent": {"name": CF, "mandate_line": MAN, "keeper": False}})
    with pv.prj.locked():
        d = pv.prj._read(); d["extra"].pop("board_ids", None); pv.prj._write(d)
C.CFG["client"]["session_links"] = str(reg_dir); renamed_with_alias(); plain()
was = REC.read_bytes()
check("16: a stored old name reads as the current name, with no write", (BF.get(BF.FRONT), FD.door_back(), BF.fields()["front_agent"]["name"]) == ("desk-front", "desk-back", "desk-front") and REC.read_bytes() == was, BF.fields())
check("16: the door answers for the old and the new name of the front, with the current name of the back", (FD.door_for(CF), FD.door_for("desk-front"), FD.door_for(CB), FD.door_for("desk-back")) == ("desk-back", "desk-back", "", ""), (FD.door_for(CF), FD.door_for("desk-front")))
check("16: the old and the new name of the back are both the back at the door", FD.is_door_back(CB) and FD.is_door_back("desk-back"))
check("16: the old name of the back stays an agent's, not a member's to take", MS._anothers_agent(CB, None) and MS._anothers_agent("desk-back", None))
registry({PF: CF, PB: CB, PO: "other-desk"}); plain()
check("16: a current name stays as stored", (BF.get(BF.FRONT), BF.get(BF.BACK)) == (CF, CB), BF.fields())
registry({PO: "other-desk"}); plain()
check("16: a name that resolves to nothing stays as stored", (BF.get(BF.FRONT), BF.get(BF.BACK)) == (CF, CB), BF.fields())
renamed_with_alias("retired"); plain()
check("16: a retired session's old name stays as stored", (BF.get(BF.FRONT), BF.get(BF.BACK)) == (CF, CB), BF.fields())
renamed_with_alias(); plain()
pv.board_set("builder", "desk-builder", by="cli")
check("16: a write of another field keeps the followed names with their ids", kept("back") == {"id": PB, "name": "desk-back"} and kept("front") == {"id": PF, "name": "desk-front"}, record())
plain(); r = pv.board_set("back", CB, by="cli")
check("16: board-set back of the old name stores the current name and the id", r["name"] == "desk-back" and record()["board"]["back"] == "desk-back" and kept("back") == {"id": PB, "name": "desk-back"}, (r, record()))
plain(); report(CB); report("desk-back")
check("16: a member's unfollowed rename does not move a field stored by name", BF.get(BF.BACK) == CB and record()["board"]["back"] == CB, (BF.fields(), record()))
pv.board_set("builder", "", by="cli")
check("16: …nor after another write", BF.get(BF.BACK) == CB, (BF.fields(), record()))
pv.board_set("back", CB, by="cli")
check("16: …until the field is set again", BF.get(BF.BACK) == "desk-back" and kept("back") == {"id": PB, "name": "desk-back"}, (BF.fields(), record()))
C.CFG["client"]["session_links"] = ""; SR.reset()

print(f"board_fields: {len(ran) - len(fails)} of {len(ran)} checks passed")
sys.exit(1 if fails else 0)
