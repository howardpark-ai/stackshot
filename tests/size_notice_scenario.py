"""Scenario test for the size notice of one item (stackshot/service/size_notice.py; the line the replies of create and update carry) — fixture data, no live store, no network.

One item is one outcome: at most 5 open steps of the mover's own and at most 2 pull-request anchors. Covers: a create and an update that leave an open item with 6 open mover steps carry
the one `(note: …)` line (the counts, the limit, how to split), none at 5; the same for 3 PR anchors against 2 (an anchor that is no pull request does not count); a step the owner holds
and a done or dropped step are not counted; a closed item gets none; `get` never carries the line; the call still succeeds (the item is stored as sent); a board of one member and a board
of two behave the same (the scenario runs itself once for each, as a child with its own config).

    tests/run-suite size_notice        → exit 0 / 1"""
import json, os, pathlib, re, subprocess, sys, time, logging

SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
BOARD_KIND = os.environ.get("SIZE_NOTICE_BOARD", "")
if not BOARD_KIND:      # the parent: one child per board, each with its own config (the members are read once, at import)
    code = 0
    for kind in ("one", "two"):
        print(f"--- a board of {kind} member{'s' if kind == 'two' else ''}", flush=True)
        r = subprocess.run([sys.executable, os.path.abspath(__file__)], env={**os.environ, "SIZE_NOTICE_BOARD": kind})
        code = code or r.returncode
    sys.exit(code)

import _scratch, _instance, _stored_roles
import _stored_roles
tmp = _scratch.mkdtemp(prefix="sizenote-"); T = pathlib.Path(tmp)
toml = _instance.apply(_instance.base_toml())
toml = toml.replace('session_links = "~/.local/state/salamander/fleet"', 'session_links = ""', 1); assert 'session_links = ""' in toml
for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"),
                 ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"), ("project_touch", f"{tmp}/touch"), ("rules", f"{tmp}/RULES.md"), ("timezone", "Asia/Dubai")):
    toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
toml, n = re.subn(r'(?m)^transcripts = .*$', f'transcripts = ["{tmp}/transcripts"]', toml); assert n == 1
toml = _instance.set_person(toml, "Oliver")
if BOARD_KIND == "two":
    toml += '\n[[members]]\nname = "Pat"\nemails = ["pat@example.com"]\n'
(T / "stackshot.toml").write_text(toml, encoding="utf-8")
(T / "RULES.md").write_text("# rules\n\n" + "- a rule the connector serves, long enough to count as a rulebook.\n" * 20, encoding="utf-8")
os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off", STACKSHOT_FLEET_DIR=f"{tmp}/fleet"); os.environ.pop("STACKSHOT_URL", None)
for d in ("store/a", "store/s", "fleet/a", "state/anchor-hub", "brain/projects"): (T / d).mkdir(parents=True)
MAIN, BUILD = "sparrow-main", "sparrow-builder"
U = {n: f"00000000-0000-4000-8000-00000000000{i}" for i, n in enumerate((MAIN, BUILD), 1)}
(T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "testbox", "claude": "1.0.0"}))
(T / "fleet/a/sessions.json").write_text(json.dumps({u: {"name": n, "machine": "a", "url": "", "seen": "x"} for n, u in U.items()}))
page = lambda **kw: {"title": "T", "name": "T", "org": "home", "tags": [], "type": "project", "session": "", "status": "active", "board": [], "board_open": 0, **kw}
(T / "store/projects.json").write_text(json.dumps({"pages": {"projects/alpha": page(title="Alpha", name="Alpha", agents={MAIN: "front", BUILD: "builds it"}, back_agents={BUILD: "builds it"})}}))
_stored_roles.backfill(T / "store")
(T / "store/next-id").write_text("20"); (T / "store/anchors.json").write_text("{}")
sys.path.insert(0, STACK); logging.disable(logging.INFO)
fails = []; ran = []
def check(name, cond, got=None):
    ran.append(name)
    if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:700]}" if got is not None else ""))

from stackshot.web import server  # noqa: F401
from stackshot.web import publish as _web_publish
from stackshot.web import page_debts as _web_page_debts
from stackshot.web.tools import anchors as _wt_anchors, route as _wt_route, create as _wt_create, get as _wt_get, update as _wt_update
_web_publish._publish = _wt_anchors._publish = _wt_route._publish = lambda: None
_web_page_debts._owing_note = lambda debtor: ""

DESC = "- Goal: A thing\n- It lives here\n- Done when done"
NOTE = "(note: this item has "
PRS = [f"https://github.com/example-org/example-repo/pull/{n}" for n in (101, 102, 103)]
def lines(n, who=BUILD, tag="step"): return "\n".join(f"- {who}: {tag} {i}" for i in range(1, n + 1))
def note_of(reply):
    return next((ln for ln in reply.splitlines() if ln.startswith(NOTE)), "")
def gid_of(reply):
    m = re.search(r"created (\S+) ", reply); assert m, reply
    return m.group(1)
def anchors_set(gid, urls, extra=()):
    (T / "store/anchors.json").write_text(json.dumps({"projects/alpha": [{"url": u, "items": [gid], "added": time.time(), "by": MAIN} for u in [*urls, *extra]]}))
n_made = [0]
def new(next_text, **kw):
    n_made[0] += 1
    r = _wt_create.stackshot_create(subject=f"[home] item number {n_made[0]}", description=DESC, project="projects/alpha", sender=BUILD, next=next_text, **kw)
    return r, gid_of(r)
def upd(gid, **kw):
    return _wt_update.stackshot_update(item_id=gid, sender=BUILD, **kw)

# --- create
r5, g5 = new(lines(5)); check("create: 5 open mover steps carry no line", note_of(r5) == "" and "created " in r5, r5)
r6, g6 = new(lines(6)); ln = note_of(r6)
check("create: 6 open mover steps carry the line, the call succeeds", bool(ln) and "created " in r6, r6)
check("the line says the counts, the limit and how to split", "6 open steps and 0 PR anchors" in ln and "limit is 5 open steps and 2 PR anchors" in ln and "new item" in ln and "`Plan` heading" in ln and "board#N" in ln and "current stage" in ln, ln)
check("the line is English only", all(ord(c) < 128 for c in ln), ln)
check("create: the item is stored with all 6 steps (no refusal)", (T / f"store/{g6[0]}/{g6[1:]}.json").exists() and all(f"step {i}" in json.dumps(json.loads((T / f"store/{g6[0]}/{g6[1:]}.json").read_text())["metadata"]) for i in range(1, 7)))
r_his, g_his = new(lines(5) + "\n" + lines(3, who="Oliver", tag="his"))
check("create: the owner's steps are not counted (5 mover steps + 3 of the owner)", note_of(r_his) == "" , r_his)
# --- update
r = upd(g5, next=lines(6)); check("update: a 6th open mover step adds the line", bool(note_of(r)) and "updated " in r and "6 open steps" in note_of(r), r)
r = upd(g5, dropped=[6]); check("update: the 6th step dropped, back to 5 open steps, no line", note_of(r) == "", r)
r = upd(g6, next=lines(6)); check("update: an item left at 6 steps carries the line again", bool(note_of(r)), r)
r = upd(g6, dropped=[1]); check("update: a dropped step is not counted (6 open, one dropped = 5)", note_of(r) == "", r)
r = upd(g6, next=lines(6) + "\n" + lines(1, tag="new")); check("update: a step added back goes over again", bool(note_of(r)), r)
r = upd(g5, next=lines(5) + "\n" + lines(4, who="Oliver", tag="his")); check("update: the owner's steps are not counted", note_of(r) == "", r)
# --- anchors
r2, g2 = new(lines(1)); anchors_set(g2, PRS[:2]); r = upd(g2, priority="p1")
check("update: 2 PR anchors carry no line", note_of(r) == "" and "updated " in r, r)
anchors_set(g2, PRS); r = upd(g2, priority="p2"); ln = note_of(r)
check("update: 3 PR anchors carry the line", "1 open steps and 3 PR anchors" in ln, r)
anchors_set(g2, PRS[:2], extra=("https://example.org/not-a-pull-request", "https://github.com/example-org/example-repo/issues/7")); r = upd(g2, priority="p1")
check("update: an anchor that is no pull request is not counted", note_of(r) == "", r)
anchors_set(g2, PRS); r = upd(g6, priority="p1")
check("update: anchors scoped to another item do not count", "3 PR anchors" not in note_of(r), r)
anchors_set(g2, PRS[:2]); r = upd(g2, next=lines(6, tag="many"))
check("update: steps and anchors counted together", "7 open steps and 2 PR anchors" in note_of(r), r)
# --- reads and closed items
anchors_set(g6, PRS)
got = _wt_get.stackshot_get(g6)
check("get: never carries the line (an item over both limits)", NOTE not in got and "limit is 5 open steps" not in got, got)
r = upd(g6, status="closed", outcome="dropped", reason="not needed", outcome_text="- not needed", dropped=list(range(2, 9)))
check("update: a closed item carries no line", note_of(r) == "", r)
# --- the call log: a call whose answer carried the line is tagged `note: ["size"]` (no text), one that did not carries no tag
from stackshot.core import call_log as _calls
def logged(call):
    tok = _calls.begin()
    try: call()
    finally: fixes, _ = _calls.end_detail(tok)
    _calls.record("update", True, item="an-item", sender=BUILD, fixes=fixes, req=1, now=1_800_000_000)
    return [json.loads(ln) for ln in next((T / "state/calls").glob("*.jsonl")).read_text().splitlines()][-1]
row = logged(lambda: upd(g_his, next=lines(6, tag='again')))
check("call log: an update whose answer carried the line is tagged note=size, with no answer text", row.get("note") == ["size"] and NOTE not in json.dumps(row), row)
row = logged(lambda: upd(new(lines(2))[1], priority='p3'))
check("call log: an update whose answer carried no line has no note tag", "note" not in row, row)
row = logged(lambda: new(lines(6)))
check("call log: a create whose answer carried the line is tagged note=size", row.get("note") == ["size"], row)
row = logged(lambda: new(lines(2)))
check("call log: a create whose answer carried no line has no note tag", "note" not in row, row)
print(f"{len(ran) - len(fails)}/{len(ran)} checks passed")
sys.exit(1 if fails else 0)
