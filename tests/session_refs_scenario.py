"""Scenario test for: the open items follow a renamed session (service/session_refs.py) — fixture data, no live store, no network.

Covers: the dry run writes nothing and counts; the apply moves exactly the live references (mover, then, needs, the next lines and steps the old name wrote with their number, text and done state, the open
steps' `by`, the open hand-off's from and to, an option line and the brief where the old name stands as a whole word); a longer name that starts with the old one, a closed item, the timeline, the
hand-off history and the description stay; a second run changes nothing; a name no open item holds is a no-op; the project's agent rename through the endpoint moves the record AND the items, nobody is told.

    tests/run-suite session_refs        → exit 0 / 1"""
import json, os, re, sys, pathlib, time, logging
SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _scratch, _instance, _form_pass
tmp = _scratch.mkdtemp(prefix="session-refs-"); T = pathlib.Path(tmp)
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

OLD, NEW, OTHER, LONGER, MAIN = "home-alpha-ir", "home-alpha-founder", "home-alpha-ops", "home-alpha-ir-2", "home-alpha-main"
(T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "testbox", "claude": "1.0.0"}))
(T / "fleet/a/sessions.json").write_text("{}")
page = lambda **kw: {"title": "T", "name": "T", "org": "home", "tags": [], "type": "project", "session": "", "status": "active", "board": [], "board_open": 0, **kw}
REG = {"pages": {"projects/alpha": page(title="Alpha", name="Alpha", agents={MAIN: "talks to the owner", OLD: "does the ir work", OTHER: "ops"}, back_agents={OLD: "does the ir work", OTHER: "ops"})}}
(T / "store/projects.json").write_text(json.dumps(REG))
(T / "store/next-id").write_text("40"); (T / "store/anchors.json").write_text("{}")
sys.path.insert(0, STACK); logging.disable(logging.INFO)
fails = []; ran = []
def check(name, cond, got=None):
    ran.append(name)
    if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:700]}" if got is not None else ""))
def rd(g): return json.loads((T / f"store/a/{g}.json").read_text())
def raw(g): return (T / f"store/a/{g}.json").read_bytes()
now0 = time.time()
def put(i, status="open", **meta):
    (T / f"store/a/{i}.json").write_text(json.dumps({"id": str(i), "subject": f"[home] item {i}", "description": f"- A thing for {OLD}\n- It lives here\n- Done when done", "status": status,
        "updated": now0 - 60, "state_updated": now0 - 60, "confirmed": now0 - 60, "metadata": {"owner": OTHER, "project": "projects/alpha", **meta}}))

from stackshot.web import server; from stackshot.service import projects as _psvc
from stackshot.web.routes import client_api as _rt_client
from stackshot.service import session_refs as _sr
from stackshot.model import nextlines as _nl
from stackshot.github import ghsync as _gh
from stackshot.web import publish as _web_publish
from stackshot.service import telling
sh = _gh.shown
_web_publish._publish = lambda: None
told = []
telling.tell_woken = lambda *a, **k: told.append((a, k))

LINES = f"{OLD}: [x] 1. draft it\n{OTHER}: 2. review it\n{OLD}: 3. send it"
put(1, mover=OLD, then=OLD)
put(2, mover=OTHER, needs=["decision", OLD, OTHER])
put(3, mover=OTHER, next=LINES, next_by=[[OLD, _nl.key_of(f"{OLD}: [x] 1. draft it")], [OTHER, _nl.key_of(f"{OTHER}: 2. review it")], [OLD, _nl.key_of(f"{OLD}: 3. send it")]],
    steps=[{"text": f"{OLD}: draft it", "status": "done", "by": OLD}, {"text": f"{OLD}: send it", "status": "open", "by": OLD}, {"text": f"{OTHER}: review it", "status": "open", "by": OTHER}])
put(4, mover=LONGER, then=LONGER, needs=[LONGER], options=[{"line": f"ask {LONGER} about it"}], brief=f"{LONGER} has it")
put(5, status="completed", mover=OLD, then=OLD, next=f"{OLD}: 1. done thing", outcome="done", reason="done", timeline="2025-01-01 " + OLD + " did it")
put(6, mover=OLD, handoff={"to": OLD, "from": OTHER, "to_id": "x", "at": 1}, handoff_history=[{"to": OLD, "from": OTHER}], options=[{"line": f"let {OLD} decide (or {LONGER})"}, {"line": "nothing"}], brief=f"{OLD}, then {OTHER}")
put(7, mover=OTHER, handoff={"to": OTHER, "from": OLD})

before = {i: raw(i) for i in range(1, 8)}
res = _sr.rewrite_session_refs("main", OLD, NEW, apply=False)
check("dry run: writes nothing", all(raw(i) == before[i] for i in before) and res["dry_run"] and res["written"] == 0, res)
check("dry run: names the items that would change, with counts, and no text", [r["item"] for r in res["items"]] == [sh(f"a{i}") for i in (1, 2, 3, 6, 7)] and res["counts"].get("mover") == 2 and res["counts"].get("then") == 1 and res["counts"].get("needs") == 1
      and res["counts"].get("next") == 2 and res["counts"].get("next_by") == 2 and res["counts"].get("steps") == 2 and res["counts"].get("steps_by") == 1 and res["counts"].get("handoff_to") == 1
      and res["counts"].get("handoff_from") == 1 and res["counts"].get("options") == 1 and res["counts"].get("brief") == 1 and "draft" not in json.dumps(res), res)
res = _sr.rewrite_session_refs("main", OLD, NEW, apply=True)
check("apply: writes the five items", res["written"] == 5 and not res["dry_run"], res)
m = lambda i: rd(i)["metadata"]
check("apply: mover and then", m(1)["mover"] == NEW and m(1)["then"] == NEW, m(1))
check("apply: needs keep their order and the kind word", m(2)["needs"] == ["decision", NEW, OTHER], m(2))
check("apply: next lines keep number, text and done state; only the actor changes", m(3)["next"] == f"{NEW}: [x] 1. draft it\n{OTHER}: 2. review it\n{NEW}: 3. send it", m(3)["next"])
check("apply: the sender pairs follow", [p[0] for p in m(3)["next_by"]] == [NEW, OTHER, NEW] and _nl.key_of(f"{NEW}: 3. send it") == m(3)["next_by"][2][1], m(3)["next_by"])
check("apply: steps: text and open by follow, the done step keeps its by", [(s["text"], s["status"], s["by"]) for s in m(3)["steps"]] == [(f"{NEW}: draft it", "done", OLD), (f"{NEW}: send it", "open", NEW), (f"{OTHER}: review it", "open", OTHER)], m(3)["steps"])
check("apply: a longer name that starts with the old one is not changed", raw(4) == before[4], m(4))
check("apply: a closed item is not changed", raw(5) == before[5])
check("apply: handoff to/from, option line and brief by whole word; history and description stay", m(6)["handoff"]["to"] == NEW and m(6)["handoff_history"] == [{"to": OLD, "from": OTHER}] and m(6)["options"][0]["line"] == f"let {NEW} decide (or {LONGER})"
      and m(6)["brief"] == f"{NEW}, then {OTHER}" and OLD in rd(6)["description"] and m(7)["handoff"] == {"to": OTHER, "from": NEW}, m(6))
check("apply: a filing write: the clocks stay, nobody is told, the creator stays", rd(1)["updated"] == now0 - 60 and rd(1)["state_updated"] == now0 - 60 and told == [] and m(1)["owner"] == OTHER, (rd(1), told))
after = {i: raw(i) for i in range(1, 8)}
res = _sr.rewrite_session_refs("main", OLD, NEW, apply=True)
check("second apply: changes nothing", res["written"] == 0 and res["items"] == [] and all(raw(i) == after[i] for i in after), res)
res = _sr.rewrite_session_refs("main", "home-alpha-nobody", "home-alpha-else", apply=True)
check("a name no item holds: a no-op", res["written"] == 0 and res["items"] == [] and all(raw(i) == after[i] for i in after), res)
for bad in (("", NEW), (OLD, OLD), ("decision", NEW)):
    try: _sr.rewrite_session_refs("main", *bad, apply=True); got = ""
    except Exception as e: got = str(e)
    check(f"refused: {bad}", got != "", got)

# ---- the project's agent rename through the endpoint: the record AND the items
class PageIO:
    def __init__(s, pages): s.pages = dict(pages); s.revs = {k: 1 for k in pages}
    def add_timeline(s, slug, date, summary, detail, source, request_id=""): return ""
    def get(s, slug): return (s.pages[slug], f"r{s.revs[slug]}") if slug in s.pages else (None, None)
    def put(s, slug, text, rev):
        if rev != f"r{s.revs[slug]}": return "refused", "stale revision"
        s.pages[slug] = text; s.revs[slug] += 1; return "ok", "{}"
PAGE = f"---\ntype: project\ntitle: Alpha\norg: home\ndisplay-name: home-alpha\nagents:\n  {MAIN}: talks to the owner\n  background:\n    {NEW}: does the ir work\n    {OTHER}: ops\nstatus: active\n---\n# Alpha\n"
_psvc.PAGE_IO = PageIO({"projects/alpha": PAGE})
PASS = _form_pass.issue("fleet-web")[1]
for p_ in (T / "store").glob("?/*.json"): p_.unlink()
put(10, mover=NEW, then=NEW, next=f"{NEW}: 1. go"); put(11, status="completed", mover=NEW)
GONE, FRESH = NEW, "home-alpha-lead"
st, out = _rt_client._client_post(PASS, "project-agent-rename", {"project": "projects/alpha", "old": GONE, "new": FRESH, "sender": "fleet-web"})
check("endpoint rename: the page key is renamed and the answer lists the items that followed", st == 200 and out.get("result") == "renamed" and out.get("refs_moved") == [sh("a10")], (st, out))
check("endpoint rename: the open item names the new session, the closed one is left, nobody is told", m(10)["mover"] == FRESH and m(10)["then"] == FRESH and m(10)["next"] == f"{FRESH}: 1. go" and m(11)["mover"] == GONE and told == [], (m(10), m(11), told))
_psvc.PAGE_IO = None
print(f"{len(ran) - len(fails)}/{len(ran)} checks passed")
sys.stdout.flush()
os._exit(1 if fails else 0)
