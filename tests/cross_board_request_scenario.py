"""Scenario test for a request from one board's agent to another's (service/request_item.py, service/messaging.py `_cross_board`) — two fixture boards, no live store, no network, no server.

A hand-off from another board's agent goes through this board's front desk (the front's back session where the board has one): sent to it, or to the front behind it, it files one item that records the asker and the asker's board; sent to any other agent or page of this board it is
refused from `request_item.REFUSED_FROM` on and the refusal names the desk; before it the message goes with a warning. Covers:

  1  front with a back   one item, moved by the back session, sent to the back or to the front (moved, never refused), `metadata.request` naming the asker and the asker's board; the back session gets the message and the item id; the same request again files nothing new
  2  front, no back      the item is moved by the front agent and the message starts its turn
  3  skipping the front  to another agent, or a project page: refused, the refusal names the desk, nothing is sent or filed
  4  passes              a note (fyi), a question, a reply, a report and a no-action note reach the agent they name; nothing is filed
  5  same board          a hand-off between this board's agents is sent and files nothing
  6  no front agent      the keeper of the configured stand-in page takes the request, another agent refuses it
  7  nobody              no front agent and no keeper: the request passes
  8  the item            no ask of the person: left out of the request list, and a done close is no `delivered` wait
  9  before the date     skipping the front is delivered and files nothing; the reply warns with the date and the front; the log line is `observed`
  10 refused and repeat  a send refused for any other reason files nothing; a repeat starts no turn; a repeat and a failed filing each leave a log line
  11 moved away        a name whose pane here is long gone but which is an agent of another board: the hand-off and the send say which board, never that its pane is gone; a caller held to this board is told no board name

    tests/run-suite cross_board_request   -> exit 0 / 1"""
import datetime, json, logging, os, pathlib, re, sys, threading, time

SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
sys.path.insert(0, SCR); sys.path.insert(0, STACK)
import _scratch, _instance, _stored_roles, _env

tmp = _scratch.mkdtemp(prefix="crossboardrequest-"); T = pathlib.Path(tmp)      # locked while the run lasts, removed when it ends, pass or fail
for k in ("STACKSHOT_URL", "BOARD_MCP_AUTH"): os.environ.pop(k, None)
toml = _instance.apply(_instance.base_toml())
_env.write(tmp, toml, transcripts=("transcripts",), person=True, require_marks=False, timezone="UTC")
for d in ("store/a", "fleet/a", "state/site", "secrets", "touch", "repo", "brain/projects", "transcripts/-x", "boards/side-board/store", "boards/side-board/state"): (T / d).mkdir(parents=True)

# this board: a front agent, its back session, another agent, and the keeper of the stand-in page. The other board: one agent.
NAMES = ("desk-front", "desk-back", "builder", "page-keeper", "side-asker")
ID = {name: f"{d}" * 8 + f"-{d * 4}-4{d * 3}-8{d * 3}-" + d * 12 for name, d in zip(NAMES, "12345")}
(T / "state/site/favicon.svg").write_text('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64"/>')
(T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "testbox", "claude": "1.0.0"}))
(T / "fleet/a/sessions.json").write_text(json.dumps({u: {"name": n, "machine": "a", "url": "", "seen": "x"} for n, u in ID.items()}))


STAND_IN = "projects/example"


def page(title, agents, back, **kw):
    return {"title": title, "name": title, "org": "home", "tags": [], "type": "project", "status": "active", "board": [], "board_row": False, "updated": 1,
            "mirror": f"https://example.invalid/{title.lower()}", "agents": agents, "back_agents": {k: agents[k] for k in back}, **kw}


def pages(front):
    """This board's pages, with the front agent `desk-front` on them or without one."""
    desk = {"desk-front": "the point of contact"} if front else {}
    (T / "store/project-record.json").unlink(missing_ok=True)
    (T / "store/projects.json").write_text(json.dumps({"pages": {
        "projects/alpha": page("Alpha", {**desk, "desk-back": "does the desk's work", "builder": "builds the code"}, ("desk-back", "builder"), session="alpha"),
        STAND_IN: page("Example", {"page-keeper": "keeps the page"}, ("page-keeper",), session="page-keeper", role="mark")}}), encoding="utf-8")
    _stored_roles.backfill(T / "store")


pages(front=True)
(T / "brain/projects/alpha.md").write_text("---\ntitle: Alpha\n---\n# Alpha\n\n## Current state\n\nALPHA.\n")
SIDE = T / "boards/side-board"
(SIDE / "stackshot.toml").write_text(f'[paths]\nstore = "{SIDE}/store"\nstate = "{SIDE}/state"\n\n[behind_frontdoor]\nboard_name = "side-board"\n', encoding="utf-8")
(SIDE / "store/project-record.json").write_text(json.dumps({"projects": {"side-page": {"page": "projects/side", "status": "active", "agents": {"side-asker": {"role": "builder", "mandate_line": "asks"}}}}}), encoding="utf-8")
(SIDE / "state/roles-own.json").write_text(json.dumps({"sessions": {"side-asker": {"role": "builder"}}}), encoding="utf-8")
(T / "store/next-id").write_text("100")

push_log = T / "push.log"
(T / "fakepush.py").write_text("import os, sys, json\na = sys.argv[1:]\nif a[:1] == ['--from']: a = a[2:]\n"
                               f"open({str(push_log)!r}, 'a').write(json.dumps(a + [os.environ.get('ANCHOR_PUSH_KIND', '')]) + '\\n')\nprint('delivered → ' + a[0])\n")

logging.disable(logging.INFO)
fails, ran = [], []


def check(name, cond, got=None):
    ran.append(name)
    if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:900]}" if got is not None else ""))


import _door      # after STACKSHOT_CONFIG: it imports the config
from stackshot.core import config as _cfg, filecache as _fc
from stackshot.fleet import clients as _clients
from stackshot.waits import held
from stackshot.projects import project_registry as _registry
from stackshot.service import agent_keys as _agent_keys, messaging as _messaging, telling
from stackshot.web import server  # noqa: F401  — installs the save hooks a send and a filing need
from stackshot.web.tools import update as _wt_update
from stackshot.service import checks as _checks, member_scope as _scope, request_item as _request_item, other_board as _other_board
from fastmcp.exceptions import ToolError

_env.no_publish()
_env.no_owing_note()
telling.PUSH = [sys.executable, str(T / "fakepush.py")]
_cfg.CFG.setdefault("board_create", {})["boards_dir"] = str(T / "boards")
_cfg.CFG["router"] = {"command": [sys.executable, "-c", "pass"], "timeout_seconds": 20, "live": True}
for name in NAMES:
    _clients.register("home-test", {"uuid": ID[name], "name": name})
    held.mark_client(ID[name], name)


def forget():
    _agent_keys._cache = None
    _registry._CACHE["sig"] = None
    _fc.forget()


def board(front=True, back="", keeper=True):
    pages(front)
    if not keeper:
        p = T / "store/projects.json"; d = json.loads(p.read_text()); del d["pages"][STAND_IN]; p.write_text(json.dumps(d))
    _door.front({"request_stand_in_page": STAND_IN, **({"back": back, "agent": "desk-front"} if back else {})})
    forget()


def fresh():
    end = time.time() + 30
    while time.time() < end and any(t is not threading.main_thread() and t.is_alive() for t in threading.enumerate()): time.sleep(0.02)
    for p in held.dir_().glob("*.jsonl"): p.unlink()
    push_log.unlink(missing_ok=True); _messaging.MSG_LOG.unlink(missing_ok=True)
    for f in (T / "store").rglob("*.json"):
        if "subject" in f.read_text(): f.unlink()


def msg(to, text, sender="side-asker", **kw):
    try: return _messaging._message(to, text, sender, **kw)
    except ToolError as e: return str(e)


def pushes(): return [json.loads(l) for l in push_log.read_text().splitlines()] if push_log.exists() else []
def got(who): return [x for x in pushes() if x[0] in (who, ID[who])]
def reached(who): return len(got(who)) + held.count(ID[who])
def nobody(): return all(reached(n) == 0 for n in NAMES)
def items(): return [d for f in sorted((T / "store").rglob("*.json")) if isinstance(d := json.loads(f.read_text()), dict) and "subject" in d and "metadata" in d]
def requests(): return [i for i in items() if isinstance(i["metadata"].get("request"), dict)]


ASK = "Please add an export button to the weekly page"
NOW = datetime.datetime.now(datetime.timezone.utc)
DATE = _request_item.REFUSED_FROM
check("the refusal starts Wed Dec 30th 2026 00:00 KST", DATE.isoformat() == "2026-12-30T00:00:00+09:00", DATE)
_request_item.REFUSED_FROM = NOW - datetime.timedelta(days=1)      # sections 1 to 8 run after the date, whenever the suite runs

# ---- 1. to the front, which has a back session
board(back="desk-back"); fresh(); out = msg("desk-front", ASK)
rows = requests()
check("1 one item is filed", len(rows) == 1, (out, items()))
rec = rows[0]["metadata"]["request"] if rows else {}
check("1 it records the asker and the asker's board", (rec.get("by"), rec.get("board"), rec.get("to")) == ("side-asker", "side-board", "desk-back"), rec)
check("1 the back session moves it", bool(rows) and rows[0]["metadata"].get("mover") == "desk-back", rows and rows[0]["metadata"])
check("1 it is titled by the request's first line, on the board's project", bool(rows) and ASK in rows[0]["subject"] and rows[0]["metadata"].get("project") == "projects/alpha", rows and (rows[0]["subject"], rows[0]["metadata"].get("project")))
check("1 the back session gets the message with the item id, the front agent nothing", len(got("desk-back")) == 1 and reached("desk-front") == 0 and "request item " in got("desk-back")[0][1], (out, pushes()))
check("1 the reply names the item", "\nrequest item " in out, out)
def logged(): return [json.loads(l) for p in (T / "state/access").glob("*.jsonl") for l in p.read_text().splitlines() if '"cross_board_request"' in l]


log = logged()
check("1 the access log has the filing, with no message text", any(r.get("outcome") == "ok" and r.get("actor") == "side-asker" for r in log) and ASK not in json.dumps(log), log)
filed = re.search(r"request item (\S+) filed", out)
try: said = str(_wt_update.stackshot_update(item_id=filed.group(1) if filed else "none", sender="desk-back", subject="Add the weekly export button", reword={"1": "desk-back: add the export button"}))
except ToolError as e: said = str(e)
rows = requests()
check("1 the mover rewrites the title and the filed line on its first write", bool(rows) and rows[0]["subject"] == "Add the weekly export button" and rows[0]["metadata"].get("next") == "desk-back: add the export button", (said, rows and rows[0]["metadata"].get("next")))
again = msg("desk-front", ASK)
check("1 the same request again files nothing new", len(requests()) == 1 and "already records this request" in again, again)
again = msg("desk-back", ASK)
check("1 the same request straight to the back files nothing new", len(requests()) == 1 and "already records this request" in again, again)
board(back="desk-back"); fresh(); out = msg("desk-back", ASK)
rows = requests()
check("1 a request straight to the back is accepted: one item it moves, no warning", len(rows) == 1 and rows[0]["metadata"].get("mover") == "desk-back" and rows[0]["metadata"]["request"].get("to") == "desk-back" and not out.startswith("Refused") and "this is refused" not in out, (out, items()))
check("1 ... it reaches the back session, the front agent nothing", len(got("desk-back")) == 1 and reached("desk-front") == 0, (out, pushes()))
board(back="desk-back"); fresh(); out = msg("desk-front", ASK)
check("1 a request to the front is moved, not refused, and the reply says where it went", not out.startswith("Refused") and "Sent to desk-back" in out and "moved by desk-back" in out and reached("desk-front") == 0, (out, pushes()))

# ---- 2. a front agent with no back session
board(); fresh(); out = msg("desk-front", ASK)
rows = requests()
check("2 the item is moved by the front agent", len(rows) == 1 and rows[0]["metadata"].get("mover") == "desk-front" and rows[0]["metadata"]["request"].get("board") == "side-board", (out, items()))
check("2 the message starts the front agent's turn", len(got("desk-front")) == 1 and "request item " in got("desk-front")[0][1], (out, pushes()))

# ---- 3. skipping the front
for back in ("desk-back", ""):
    board(back=back)
    desk = back or "desk-front"
    for to in ("builder", "page-keeper", "projects/alpha"):
        fresh(); out = msg(to, ASK)
        check(f"3 (back={back or 'none'}) a hand-off to {to} is refused and names the desk", out.startswith("Refused:") and f"message(to='{desk}'" in out, out)
        check(f"3 (back={back or 'none'}) nothing sent or filed for {to}", nobody() and not items(), (pushes(), items()))
log = logged()
check("3 the access log has the refusal, with no message text", any(r.get("outcome") == "refused" and r.get("reason") == "skipped-front" for r in log) and ASK not in json.dumps(log), log)

# ---- 4. what passes as before
board(back="desk-back")
for label, text, kw in (("a note", ASK, {"fyi": True}), ("a question", "Which export format does the page take?", {"question": True}), ("a report", "The export is merged.", {}),
                        ("a no-action note", "The export is on the page, no action needed.", {})):
    fresh(); out = msg("builder", text, **kw)
    check(f"4 {label} reaches the agent it names, nothing filed", not out.startswith("Refused") and reached("builder") == 1 and not requests(), (out, pushes()))
fresh(); asked = msg("side-asker", "Which export format do you use?", "builder", question=True)
mid = re.search(r"message id (m-[0-9a-f]{8})", asked)
out = msg("builder", "We use the comma form, please keep it", reply_to=mid.group(1) if mid else "m-missing")
check("4 a reply reaches the agent it answers, nothing filed", bool(mid) and not out.startswith("Refused") and reached("builder") == 1 and not requests(), (asked, out))

# ---- 5. within this board
fresh(); out = msg("builder", ASK, "desk-back")
check("5 a hand-off between this board's agents is sent and files nothing", not out.startswith("Refused") and reached("builder") == 1 and not requests(), (out, pushes()))

# ---- 6. no front agent: the keeper of the configured stand-in page
board(front=False); fresh(); out = msg("page-keeper", ASK)
rows = requests()
check("6 the keeper takes the request: one item it moves, naming the asker's board", len(rows) == 1 and rows[0]["metadata"].get("mover") == "page-keeper" and rows[0]["metadata"]["request"].get("board") == "side-board", (out, items()))
check("6 the keeper gets the message", reached("page-keeper") == 1, (out, pushes()))
fresh(); out = msg("builder", ASK)
check("6 another agent refuses it and names the keeper", out.startswith("Refused:") and "message(to='page-keeper'" in out and nobody() and not items(), out)

# the setting unset: no stand-in, so nothing is refused
board(front=False); _cfg.CFG["front"].pop("request_stand_in_page"); forget(); fresh(); out = msg("builder", ASK)
check("6 with no stand-in page set the request passes", not out.startswith("Refused") and reached("builder") == 1 and not requests(), out)

# ---- 7. no front agent and no keeper
board(front=False, keeper=False); fresh(); out = msg("builder", ASK)
check("7 the request passes", not out.startswith("Refused") and reached("builder") == 1 and not requests(), out)

# ---- 8. the item is no ask of the person
board(back="desk-back"); fresh(); msg("desk-front", ASK)
rows = requests()
check("8 the request list leaves it out", bool(rows) and _request_item.listing() == {"items": []}, _request_item.listing())
check("8 a done close is no delivered wait", bool(rows) and _checks.delivered_hold(rows[0], False, "", "done") == "", rows and _checks.delivered_hold(rows[0], False, "", "done"))

# ---- 9. before the date: delivered, warned, logged
_request_item.REFUSED_FROM = NOW + datetime.timedelta(days=1)
for p in (T / "state/access").glob("*.jsonl"): p.unlink()
board(back="desk-back"); fresh(); out = msg("builder", ASK)
check("9 the message reaches the agent it names, nothing filed", not out.startswith("Refused") and reached("builder") == 1 and not requests(), (out, pushes()))
check("9 the reply gives the date and how to send it", "From Wed Dec 30th 00:00 KST this is refused" in out and "message(to='desk-back'" in out, out)
log = logged()
check("9 the access log has it as observed, with the day and no message text",
      [(r.get("outcome"), r.get("reason"), (r.get("detail") or {}).get("refused_from")) for r in log] == [("observed", "skipped-front", (NOW + datetime.timedelta(days=1)).date().isoformat())] and ASK not in json.dumps(log), log)
fresh(); out = msg("desk-front", ASK)
check("9 to the front it files the item, with no warning", len(requests()) == 1 and "this is refused" not in out, out)
_request_item.REFUSED_FROM = NOW - datetime.timedelta(days=1)
for to in ("desk-back", "desk-front"):
    board(back="desk-back"); fresh(); out = msg(to, ASK)
    check(f"9 past the date a request to {to} is not refused", not out.startswith("Refused") and len(requests()) == 1 and reached("desk-front") == 0, (out, pushes()))

fresh()
# 10  a send that is refused files nothing; a repeat starts no turn; what files no new item is logged
_request_item.REFUSED_FROM = NOW - datetime.timedelta(days=1)
fresh(); board(back="")
refused = msg("desk-front", ASK, auth="visitor@example.com")
check("10 a member's send is refused and nothing is filed", "a member's message reaches no session" in refused and not requests() and nobody(), refused)
fresh(); board(back="")
refused = msg("desk-front", ASK, sender="")
check("10 a send refused for its sender files nothing", "sender is required" in refused and not requests() and nobody(), refused)
fresh(); board(back="")
first = msg("desk-front", ASK)
again = msg("desk-front", ASK)
check("10 a repeat files nothing and starts no turn past the front gate", len(requests()) == 1 and "already records this request" in again and sum(x[-1] == "exempt" for x in got("desk-front")) == 1, (first, again, pushes()))
check("10 the access log has the repeat", any(r.get("reason") == "repeat" for r in logged()), logged())
fresh(); board(back="")
real = _request_item._project_of
_request_item._project_of = lambda *a, **k: ("", "no project")
_request_item.stand_in_page, page_was = (lambda: ""), _request_item.stand_in_page
try:
    none = msg("desk-front", ASK)
finally:
    _request_item._project_of, _request_item.stand_in_page = real, page_was
check("10 a request that cannot be filed is sent and logged", not requests() and any(r.get("reason") == "not-filed" and r.get("outcome") == "error" for r in logged()), (none, logged()))

# ---- 11. a session that moved to another board and left a gone record here
_request_item.REFUSED_FROM = NOW - datetime.timedelta(days=1)
board(back="desk-back"); fresh()
filed = re.search(r"request item (\S+) filed", msg("desk-front", ASK))
ITEM = filed.group(1) if filed else "none"
sessions_file = T / "fleet/a/sessions.json"
rows_ = json.loads(sessions_file.read_text())
rows_[ID["side-asker"]]["gone"] = (NOW - datetime.timedelta(hours=2)).isoformat(timespec="seconds").replace("+00:00", "Z")
sessions_file.write_text(json.dumps(rows_))
(T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "testbox", "claude": "1.0.0", "online": {"ok": True}}))
forget()
WORKS, THERE = "works on the side-board board", "message(to='side-asker', board='side-board'"


def hand():
    try: return str(_wt_update.stackshot_update(item_id=ITEM, sender="desk-back", mover="side-asker"))
    except ToolError as e: return str(e)


push_log.unlink(missing_ok=True)
sent = msg("side-asker", ASK, "builder"); handed = hand()
for label, out in (("a send", sent), ("a hand-off", handed)):
    check(f"11 {label} names the board the session works on", WORKS in out and THERE in out and "pane has been gone" not in out, out)
check("11 both keep the alternative on this board", "no project page" in sent and "background agent" in handed, (sent, handed))
check("11 the hand-off is still refused", handed.startswith("Refused") and requests()[0]["metadata"].get("mover") == "desk-back", (handed, requests()))
_cfg.CFG.setdefault("model", {})["handoff"] = False
guarded = hand()
del _cfg.CFG["model"]["handoff"]
check("11 the mover rule says it too", guarded.startswith("Refused") and "side-asker, works on the side-board board" in guarded and THERE in guarded, guarded)
check("11 nothing reaches the moved session", not got("side-asker"), pushes())
held_was, _scope.restricted = _scope.restricted, lambda who: True
try:
    hidden = _other_board.works_on("side-asker")
finally:
    _scope.restricted = held_was
check("11 a caller held to this board is told no board name", hidden == "" and _other_board.works_on("side-asker") == "side-board", hidden)
check("11 an agent of this board is on no other", _other_board.works_on("builder") == "", _other_board.works_on("builder"))

print(f"{len(ran) - len(fails)}/{len(ran)} checks passed")
sys.exit(1 if fails else 0)
