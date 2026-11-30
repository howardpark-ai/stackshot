"""Scenario test for an item on the owner's move that stays there under a question that changed (service/asks.py `_ask_moved`, `_ask_after_write`; model/ask_leaves.py `fields_changed`, `stamp`,
`stale_fields`; audit/audit_checks.py `check_ask_edited`). Fixture data, direct calls to the update tool, no live store, no network, no model call.

An item standing on his move (needs decision, an ask written) comes off it in the same call that changes its draft, options or ask, or that a session the item names takes over and marks in progress,
unless the same call writes a fresh ask. The take-down is the author's-word path (`_ask_leave`): the ask and options go, decision leaves needs, the item goes back to the writer with its name in needs.

  1  a draft change takes it down (with the line that says what and why); an options change; an ask change that arrives without the ask parameter (the first line of next, for a client with no ask parameter)
  2  a fresh ask in the same call keeps it, beside a changed draft and beside changed options, and the reply says so in one line; an ask passed with the same text is no fresh ask
  3  a change of description, next or a work status that is not in progress keeps it; a session that the item does not name changes nothing on it by taking part; an item that is not on his move is not touched
  4  a take-over: the named session marks its step in progress → down; an unrelated session's note → stays; a fresh ask in the same call → stays; another work state → stays
  5  the stamp: a save that changes the draft or options under the same ask keeps `fields_at` after the ask's `at`; a new ask makes a new record without it
  6  the audit: a stored item on his move with `fields_at` after `at` is found (category ask-edited, to the mover's route); a fresh one, one with no record, a watcher's ask, an item off his move are not

    tests/run-suite ask_stale_fields        → exit 0 / 1"""
import json, logging, os, pathlib, re, sys, time

SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _scratch, _instance
sys.path.insert(0, STACK)
tmp = _scratch.mkdtemp(prefix="askstale-"); T = pathlib.Path(tmp)
BOARD = "https://board.example.org"

toml = _instance.apply(pathlib.Path(STACK, "stackshot.example.toml").read_text(encoding="utf-8"))
toml = toml.replace('session_links = "~/.local/state/salamander/fleet"', 'session_links = ""', 1); assert 'session_links = ""' in toml
for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"),
                 ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"), ("project_touch", f"{tmp}/touch"), ("rules", f"{tmp}/RULES.md"), ("timezone", "Asia/Dubai")):
    toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
toml = _instance.set_person(toml)
for pat, rep in ((r'(?m)^prefixes = .*$', 'prefixes = ["[work] ", "[home] "]'), (r'(?m)^board_url = "[^"]*"', f'board_url = "{BOARD}"'), (r'(?m)^base_url = "[^"]*"', f'base_url = "{BOARD}"')):
    toml, n = re.subn(pat, rep, toml); assert n == 1, pat
(T / "stackshot.toml").write_text(toml, encoding="utf-8")
(T / "RULES.md").write_text("# rules\n\n" + "- a rule the connector serves, long enough to count as a rulebook.\n" * 20, encoding="utf-8")
(T / "home/.claude/sessions").mkdir(parents=True)
os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off", HOME=str(T / "home"), STACKSHOT_FLEET_DIR=f"{tmp}/fleet"); os.environ.pop("STACKSHOT_URL", None)
for d in ("store/a", "store/g", "fleet/a", "state", "brain/projects", "secrets"): (T / d).mkdir(parents=True)
OWNER_S = "00000000-0000-4000-8000-000000000001"
AGENT = "00000000-0000-4000-8000-000000000002"
OTHER = "00000000-0000-4000-8000-000000000003"
now = time.time()
(T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "testbox", "claude": "1.0.0"}))
(T / "fleet/a/sessions.json").write_text(json.dumps({OWNER_S: {"name": "home-here", "machine": "a", "seen": now}, AGENT: {"name": "home-agent", "machine": "a", "seen": now},
                                                     OTHER: {"name": "home-other", "machine": "a", "seen": now}}))
(T / "store/projects.json").write_text(json.dumps({"pages": {"projects/alpha": {"title": "Alpha", "name": "Alpha", "org": "home", "tags": [], "type": "project",
                                                                                "session": "home-other", "agents": {"home-here": "builds it", "home-agent": "builds it too"},
                                                                                "back_agents": {"home-here": "builds it", "home-agent": "builds it too"}, "status": "active", "board": [], "board_open": 0}}}))
DESC = "- Goal: A thing\n- It lives here\n- Finished when it works"
ASK = "Decide: whether to ship the export · Recommend: Ship · Stakes: none either way · By: no date"
ASK2 = "Decide: whether to ship the report · Recommend: Ship · Stakes: none either way · By: no date"
OPTS = [{"label": "Ship", "line": "Ship it now as it is", "recommended": True}, {"label": "Wait", "line": "Wait for the next release", "recommended": False}]
OPTS2 = [{"label": "Ship", "line": "Ship it now with the change", "recommended": True}, {"label": "Wait", "line": "Wait for the next release", "recommended": False}]
DRAFT = "Hello, here is the text to send."
DRAFT2 = "Hello again, here is the changed text to send."
IDS = list(range(1, 40))
for i in IDS:
    (T / f"store/a/{i}.json").write_text(json.dumps({"id": str(i), "subject": f"[home] item a{i}", "description": DESC, "status": "open", "updated": now - 3600, "state_updated": now - 3600, "confirmed": now - 3600,
                                                    "metadata": {"project": "projects/alpha", "next": "home-agent: the next step", "mover": "home-agent"}}))
(T / "store/next-id").write_text("90"); (T / "store/anchors.json").write_text("{}")
(T / "brain/projects/alpha.md").write_text("---\ntitle: Alpha\n---\n\n# Alpha\n")
import subprocess
git = lambda *a: subprocess.run(["git", "-C", f"{tmp}/store", "-c", "user.name=t", "-c", "user.email=t@example.invalid", *a], check=True, capture_output=True)
git("init", "-q"); git("add", "-A"); git("commit", "-q", "-m", "fixture")
logging.disable(logging.INFO)
fails = []; ran = []
def check(name, cond, got=None):
    ran.append(name)
    if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:900]}" if got is not None else ""))
def rd(i, L="a"): return json.loads((T / f"store/{L}/{i}.json").read_text())

from stackshot.service import gates; from stackshot.web import server; from stackshot.web.tools import anchors as _wt_anchors; from stackshot.web.tools import route as _wt_route; from stackshot.web.tools import update as _wt_update
from stackshot.model import ask_leaves as AL; from stackshot.model import needs as _model_needs
from stackshot.service import telling
from stackshot.web import publish as _web_publish
from stackshot.web import page_debts as _web_page_debts
from stackshot.audit import audit_checks as AC; from stackshot.audit import audit_run as AR
_web_publish._publish = _wt_anchors._publish = _wt_route._publish = lambda: None
_web_page_debts._owing_note = lambda debtor: ""
told = []
telling.tell_woken = lambda gid, owner, note, tag="wake": told.append((gid, owner, note, tag))
upd = lambda i, sender="home-agent", **kw: _wt_update.stackshot_update(i, **{"sender": sender, **kw})
meta = lambda i: rd(i)["metadata"]
stood = lambda i: bool(meta(i).get("ask")) and "decision" in _model_needs._needs_kinds(meta(i))
history = lambda i: [str(x.get("text") if isinstance(x, dict) else x) for x in (meta(i).get("stall") or {}).get("log", [])]


def ask_item(i, draft=True, then="home-agent"):
    """Item a{i} on his move: its ask, options and (when `draft`) its draft written by home-agent."""
    r = upd(f"a{i}", ask=ASK, needs=["decision"], options=OPTS, **({"draft": DRAFT} if draft else {}))
    assert stood(i), (i, r)
    return r


# ---- 1. a change of the draft, the options or the ask (with no ask parameter) takes it down in the same call
ask_item(1)
r = upd("a1", draft=DRAFT2)
check("1 a draft change takes the item off his move in the same call", not stood(1) and "decision" not in _model_needs._needs_kinds(meta(1)), (r, meta(1)))
check("1 …the reply says in one line what came down and why", "took the ask off" in r and "changed its draft" in r and r.count("took the ask off") == 1, r)
check("1 …the item is back with the writer by name (needs and mover), the ask and options are gone, kept in ask_left for a late answer",
      ("home-agent" in [str(x) for x in _model_needs._needs_of(meta(1))] or meta(1).get("mover") == "home-agent")
      and not meta(1).get("ask") and not meta(1).get("options") and isinstance(meta(1).get("ask_left"), dict) and meta(1)["ask_left"].get("how") == "moved", meta(1))
check("1 …History says what came down", any("taken off" in h and "changed its draft" in h for h in history(1)), history(1))
check("1 …and the writer was not told twice (the writer is the sender)", not [t for t in told if t[0] == "a1"], told)

ask_item(2)
r = upd("a2", options=OPTS2)
check("1 an options change takes it down, naming the options", not stood(2) and "changed its options" in r, (r, meta(2)))

ask_item(3, draft=False)
r = upd("a3", clear_next=True, next=ASK2)     # a client with no ask parameter writes the ask as the first line of next: the ask changes with no ask parameter
check("1 an ask that changes without the ask parameter (the first line of next) takes it down", not stood(3) and "changed its ask" in r, (r, meta(3)))

ask_item(4)
r = upd("a4", clear_draft=True)
check("1 clearing the draft is a draft change too", not stood(4) and "changed its draft" in r, (r, meta(4)))

# ---- 2. a fresh ask in the same call keeps it
ask_item(5)
r = upd("a5", ask=ASK2, options=OPTS2, draft=DRAFT2)
check("2 a fresh ask beside a changed draft and options keeps it on his move", stood(5) and meta(5)["ask"] == ASK2 and meta(5)["draft"] == DRAFT2, (r, meta(5)))
check("2 …and the reply says in one line that it stayed", "stays on" in r and "fresh ask" in r and "took the ask off" not in r, r)
check("2 …the new ask has its own record, with no stale field time", meta(5)["ask_rec"]["text"] == ASK2 and "fields_at" not in meta(5)["ask_rec"], meta(5).get("ask_rec"))

ask_item(6)
r = upd("a6", ask=ASK, draft=DRAFT2)
check("2 the same ask text sent again is no fresh ask: the changed draft takes it down", not stood(6) and "changed its draft" in r, (r, meta(6)))

ask_item(7)
r = upd("a7", ask=ASK2)
check("2 a plain re-ask (new ask text, nothing else changed) stays and says nothing about it", stood(7) and meta(7)["ask"] == ASK2 and "stays on" not in r and "took the ask off" not in r, r)

# ---- 3. other fields keep it; a session that is not named; an item that is not on his move
ask_item(8)
r = upd("a8", description=DESC + "\n- one more fact")
check("3 a description change keeps it on his move", stood(8) and "took the ask off" not in r, (r, meta(8)))
r = upd("a8", next="home-agent: a new next line")
check("3 a change of next keeps it", stood(8) and "took the ask off" not in r, r)
r = upd("a8", work={"text": "writing the report", "state": "defined"})
check("3 a work status that is not in progress keeps it", stood(8) and "took the ask off" not in r, (r, meta(8)))
r = upd("a8", sender="home-other", description=DESC + "\n- one more fact\n- and another")
check("3 a session the item does not name, writing a note, leaves it", stood(8) and "took the ask off" not in r, (r, meta(8)))

upd("a9", next="home-agent: just a step")       # an item on no one's decision: the rule has nothing to take down
r = upd("a9", draft=DRAFT2)
check("3 an item that is not on his move is not touched", "took the ask off" not in r and not meta(9).get("ask_left"), (r, meta(9)))

# ---- 4. a take-over
ask_item(10)
r = upd("a10", work={"text": "building it", "state": "in progress"})
check("4 the session the item names marks its step in progress: it comes off his move in the same call", not stood(10) and "took the ask off" in r and "in progress" in r, (r, meta(10)))
check("4 …History says who took it over", any("taken off" in h and "in progress" in h for h in history(10)), history(10))

ask_item(11)
r = upd("a11", sender="home-other", next="home-other: a note about it")
check("4 an unrelated session's note leaves it on his move", stood(11) and "took the ask off" not in r, (r, meta(11)))
try:
    r = upd("a11", sender="home-other", work={"text": "poking at it", "state": "in progress"})
except Exception as e:      # noqa: BLE001  (the write may be refused for a session the item does not name; either way the ask stands)
    r = f"refused: {e}"
check("4 …nor does an unrelated session's in-progress mark", stood(11) and "took the ask off" not in r, (r, meta(11)))

ask_item(12)
r = upd("a12", work={"text": "building it", "state": "in progress"}, ask=ASK2, options=OPTS2)
check("4 a take-over with a fresh ask in the same call keeps it", stood(12) and meta(12)["ask"] == ASK2 and "took the ask off" not in r and "stays on" in r, (r, meta(12)))

ask_item(13)
r = upd("a13", work={"text": "building it", "state": "in progress"}, ask=ASK)
check("4 the same ask text with the take-over is no fresh ask: down", not stood(13) and "took the ask off" in r, (r, meta(13)))

# ---- 5. the stamp
ask_item(14)
rec0 = dict(meta(14)["ask_rec"])
check("5 an ask written with its draft has a record with no field time", rec0.get("at") and "fields_at" not in rec0, rec0)
m0 = {"ask": ASK, "options": OPTS, "draft": DRAFT}; m1 = {"ask": ASK, "options": OPTS2, "draft": DRAFT}; m2 = {"ask": ASK, "options": OPTS, "draft": DRAFT + "  "}
check("5 fields_changed reads the draft (white space aside) and the options", AL.fields_changed(m1, m0) == ["options"] and AL.fields_changed(m2, m0) == [] and AL.fields_changed({**m0, "draft": "x"}, m0) == ["draft"], None)
mm = {"ask": ASK, "options": OPTS2, "draft": DRAFT, AL.REC: {"by": "home-agent", "at": 100.0, "text": ASK}}
AL.stamp(mm, m0, "home-agent", 250.0)
check("5 stamp keeps the later time beside the ask's own when only the fields changed", mm[AL.REC] == {"by": "home-agent", "at": 100.0, "text": ASK, "fields_at": 250.0} and AL.stale_fields(mm) == (100.0, 250.0), mm)
mn = {"ask": ASK2, "options": OPTS2, "draft": DRAFT, AL.REC: {"by": "home-agent", "at": 100.0, "text": ASK, "fields_at": 250.0}}
AL.stamp(mn, m0, "home-agent", 300.0)
check("5 a new ask is a new record: its own time, no field time", mn[AL.REC]["at"] == 300.0 and "fields_at" not in mn[AL.REC] and AL.stale_fields(mn) is None, mn)

# ---- 6. the audit
H = 3600
OWNER_N = "Oliver"
def stored(i, status="open", at=None, fields_at=None, rec=True, ask=ASK, needs=("decision",), **kw):
    at = now - 5 * H if at is None else at
    m = {"owner": OWNER_S, "project": "projects/alpha", "state": "your-call", "needs": list(needs), "mover": OWNER_N, "ask": ask, "options": OPTS, "next": "Oliver: decide", **kw}
    if rec:
        m[AL.REC] = {"by": "home-agent", "at": at, "text": ask, **({"fields_at": fields_at} if fields_at is not None else {})}
    d = {"id": str(i), "subject": f"[home] item a{i}", "description": DESC, "status": status, "updated": now - H, "state_updated": now - H, "confirmed": now - H,
         "written_at": now - H, "written_by": "home-agent", "metadata": m}
    return f"a{i}", d
ROLES = {"home-agent": {"role": "background"}, "alpha-main": {"role": "front"}, "alpha-builder": {"role": "background"}}
sent = []
def env():
    return AR.Env(roles=ROLES, fallback=lambda p: "alpha-main", builder=lambda p: "alpha-builder", page_of=lambda p: ("", None), deliver=lambda to, text, fyi=False: (sent.append((to, text, fyi)), (True, "[200] ok"))[1],
                  sessions=lambda: None, pages=lambda run, deadline: {"enabled": False, "mode": "", "counts": {}})
def found(*pairs):
    fs, _flags = AC.filing_findings(dict(pairs), {}, now, env())
    return {f["id"]: f for f in fs if f["category"] == "ask-edited"}

got = found(stored(1, fields_at=now - 2 * H))
f = got.get("board" + chr(35) + "1")
check("6 an item on his move whose draft or options changed after the ask is found", bool(f), got)
check("6 …it has the audit's shape: project, mover, source code, the category's fix, and no mark for him",
      bool(f) and f["project"] == "projects/alpha" and f["mover"] == OWNER_N and f["source"] == "code" and f["fix"] == AC.FIX["ask-edited"] and not AC.needs_person("ask-edited"), f)
check("6 …the detail names both times", bool(f) and "was written" in f["detail"] and "were changed" in f["detail"], f)
check("6 the category is one the filing pass raises, classed and listed", "ask-edited" in AC.CHECKS_FILING and "ask-edited" in AC.NO_PERSON_NEED
      and any(a[0] == "ask-edited" for g in __import__("stackshot.audit.audit_overview", fromlist=["x"]).GROUPS for a in g["audits"]), None)
check("6 a fresh one (no field time) is not found", not found(stored(2)), None)
check("6 …nor one whose field time is not after the ask's own", not found(stored(3, fields_at=now - 5 * H)) and not found(stored(4, fields_at=now - 6 * H)), None)
check("6 …nor one with no record (an ask stored before the record)", not found(stored(5, rec=False)), None)
check("6 …nor one off his move (no decision need)", not found(stored(6, fields_at=now - 2 * H, needs=())), None)
check("6 …nor a closed item", not found(stored(7, status="completed", fields_at=now - 2 * H)), None)
check("6 …nor a record that belongs to another ask text", not found(stored(8, rec=False, ask=ASK2, **{AL.REC: {"by": "home-agent", "at": now - 5 * H, "text": ASK, "fields_at": now - 2 * H}})), None)

import _docs
readme = _docs.page("asks-and-answers"); audit_doc = _docs.page("audit")
check("the docs carry the rule and the audit check", "A question that changed leaves his move in the same call" in readme and "`ask-edited`" in readme and "ask-edited check" in audit_doc, None)

print(f"{len(ran) - len(fails)}/{len(ran)} checks passed")
sys.exit(1 if fails else 0)
