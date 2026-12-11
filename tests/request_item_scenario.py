"""Scenario test for the item a handoff message files by itself - fixture data, no live store, no network, no server.

`[front] request_item_senders` (empty by default) lists agents whose handoff to another agent files one item: the first line is the title, the recipient moves it, its project is the one the board roster gives the recipient.

Covers:
  0. The key: nobody by default, a value of the wrong kind lists nobody and `config.notes` names it.
  1. The key empty: nothing is filed, and the envelope and the reply are as they were.
  2. A listed sender's handoff (sent to the agent, or passed on to it from its front agent): one item, its id in the sender's reply and in the envelope, one push in all, the record it keeps, the time the person last typed to the sender.
  3. The same handoff again: no second item, while it is open and for a day after it closed.
  4. No item for an fyi, a question, an answer, a report, a no-action note, a message naming an open item, an unlisted sender, a front recipient, a recipient of another board, a project address.
  5. A creation that fails: the message is delivered all the same, with a log line.
  6. A first line too long for a title is cut at a word.
  7. `GET /client/requests`: exactly the fields, open and done, progress, done_hours.

    tests/run-suite request_item   -> exit 0 / 1"""
import contextlib, dataclasses, io, json, logging, os, pathlib, re, sys, threading, time

SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _scratch, _instance
tmp = _scratch.mkdtemp(prefix="requestitem-"); T = pathlib.Path(tmp)
BOARD = "https://board.example.org"
toml = _instance.apply(_instance.base_toml())
toml = toml.replace('session_links = "~/.local/state/salamander/fleet"', 'session_links = ""', 1); assert 'session_links = ""' in toml   # never the host's own session store
for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"),
                 ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"), ("project_touch", f"{tmp}/touch"), ("rules", f"{tmp}/RULES.md"), ("timezone", "UTC")):
    toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
toml = _instance.set_person(toml)
for pat, rep in ((r'(?m)^prefixes = .*$', 'prefixes = ["[work] ", "[home] "]'), (r'(?m)^board_url = "[^"]*"', f'board_url = "{BOARD}"'),
                 (r'(?m)^base_url = "[^"]*"', f'base_url = "{BOARD}"'),
                 (r'(?m)^emails = \[[^\]]*\]', 'emails = ["oliver@example.org"]'), (r'(?m)^ui_open = true', 'ui_open = false')):
    toml, n = re.subn(pat, rep, toml); assert n == 1, pat
toml, n = re.subn(r"(?m)^require_marks = true", "require_marks = false", toml); assert n == 1
toml, n = re.subn(r'(?m)^transcripts = .*$', f'transcripts = ["{tmp}/transcripts"]', toml); assert n == 1   # never the host's transcripts
(T / "stackshot.toml").write_text(toml, encoding="utf-8")
(T / "RULES.md").write_text("# rules\n\n" + "- a rule the connector serves, long enough to count as a rulebook.\n" * 20, encoding="utf-8")
os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off", STACKSHOT_FLEET_DIR=f"{tmp}/fleet"); os.environ.pop("STACKSHOT_URL", None)
for d in ("store/a", "fleet/a", "state/site", "secrets", "touch", "repo", "brain/projects", "transcripts/-x"): (T / d).mkdir(parents=True)

NAMES = ("my-front", "my-builder", "other-front", "other-builder", "plain-session")
ID = {name: f"{d}" * 8 + f"-{d * 4}-4{d * 3}-8{d * 3}-" + d * 12 for name, d in zip(NAMES, "12345")}
(T / "state/site/favicon.svg").write_text('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64"/>')
(T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "testbox", "claude": "1.0.0"}))
(T / "fleet/a/sessions.json").write_text(json.dumps({u: {"name": n, "machine": "a", "url": "", "seen": "x"} for n, u in ID.items()}))
def page(title, agents, back):
    return {"title": title, "name": title, "org": "home", "tags": [], "type": "project", "session": title.lower(), "status": "active", "board": [], "board_row": False,
            "updated": 1, "mirror": f"https://example.invalid/{title.lower()}", "agents": agents, "back_agents": {k: agents[k] for k in back}}
DESK, BUILDS = "Oliver's point of contact", "builds, merges and releases the code"
(T / "store/projects.json").write_text(json.dumps({"pages": {
    "projects/alpha": page("Alpha", {"my-front": DESK, "my-builder": BUILDS}, ("my-builder",)),
    "projects/beta": page("Beta", {"other-front": DESK, "other-builder": BUILDS}, ("other-builder",))}}))
now0 = time.time()
(T / "store/a/1.json").write_text(json.dumps({"id": "1", "subject": "item one", "description": "- A thing\n- It lives here\n- Finished when it works", "status": "open",
                                              "updated": now0 - 3600, "state_updated": now0 - 3600, "confirmed": now0 - 3600,
                                              "metadata": {"owner": ID["other-builder"], "project": "projects/beta", "next": "other-builder: the next step", "mover": "other-builder"}}))
(T / "store/next-id").write_text("100")
push_log = T / "push.log"
(T / "fakepush.py").write_text("import sys, json\na = sys.argv[1:]\nif a[:1] == ['--from']: a = a[2:]\n"
                               f"open({str(push_log)!r}, 'a').write(json.dumps(a) + '\\n')\nprint('delivered → ' + a[0])\n")
def pushes(): return [json.loads(l) for l in push_log.read_text().splitlines()] if push_log.exists() else []
def settle(until=30):
    end = time.time() + until
    while time.time() < end and any(t is not threading.main_thread() and t.is_alive() and not t.daemon for t in threading.enumerate()):
        time.sleep(0.02)
sys.path.insert(0, STACK); logging.disable(logging.INFO)
fails = []; ran = []
def check(name, cond, got=None):
    ran.append(name)
    if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:900]}" if got is not None else ""))

from stackshot.core import config as _cfg
from stackshot.web import server  # noqa: F401  — wires the hooks the services call
from stackshot.service import messaging as _messaging
from stackshot.service import front_turn as _front_turn
from stackshot.service import client_reads as _client_reads
from stackshot.service import handoff as handoff_svc
from stackshot.service import telling
from stackshot.fleet import clients as _clients
from stackshot.projects import roster_read as _roster_read
from stackshot.waits import held
from stackshot.web import publish as _web_publish
from stackshot.web import page_debts as _web_page_debts
from fastmcp.exceptions import ToolError

handoff_svc.CLI_SESSIONS = T / "cli"; (T / "cli").mkdir()
for who in NAMES:
    _clients.register("home-test", {"uuid": ID[who], "name": who})
    (T / f"cli/{os.getpid()}-{who}.json").write_text(json.dumps({"pid": os.getpid(), "kind": "interactive", "sessionId": ID[who], "name": who, "status": "idle",
                                                                  "startedAt": int((time.time() - 7200) * 1000), "statusUpdatedAt": int(time.time() * 1000), "updatedAt": int(time.time() * 1000)}))
    held.mark_client(ID[who], who)
_web_publish._publish = lambda: None; telling.PUSH = [sys.executable, str(T / "fakepush.py")]
_web_page_debts._owing_note = lambda debtor: ""
_cfg.CFG["router"] = {"command": [sys.executable, "-c", "pass"], "timeout_seconds": 20, "live": True}

TYPED = int(time.time()) - 90          # when the person last typed to my-front
(T / "state/prompts").mkdir(parents=True, exist_ok=True); (T / "state/prompts" / ID["my-front"]).write_text(f"{TYPED}\n")

def listed(*names): _cfg.CFG["front"] = {"request_item_senders": list(names)} if names else {}
def items():
    """The items filed since the start, by number."""
    return {int(p.stem): json.loads(p.read_text()) for p in (T / "store").glob("?/*.json") if p.stem.isdigit() and p.stem != "1"}
def send(to, text, sender="my-front", **kw):
    """One send -> (the reply, the pushes it made, what it logged to stderr)."""
    settle(); push_log.unlink(missing_ok=True)
    err = io.StringIO()
    with contextlib.redirect_stderr(err):
        try: out = _messaging._message(to, text, sender, **kw)
        except ToolError as e: out = str(e)
        settle()
    return out, pushes(), err.getvalue()
def same_reply(a, b): return re.sub(r"m-[0-9a-f]{8}", "M", a) == re.sub(r"m-[0-9a-f]{8}", "M", b)
def body(pushed): return re.sub(r"m-[0-9a-f]{8}|\d{4}-\d\d-\d\d \d\d:\d\d \w+", "M", pushed[0][1]) if pushed else ""

ASK = "Build the weekly export page\nIt needs the totals per team, as a table."

# ---- 0. the key
_cfg.CFG.pop("front", None)
check("0 with no [front] table nobody is listed", _front_turn.request_item_senders() == [])
_cfg.CFG["front"] = {"request_item_senders": "my-front"}
check("0 a string is no list: nobody is listed and the config notes name it", _front_turn.request_item_senders() == [] and any("request_item_senders" in x for x in _cfg.notes()), _cfg.notes())
listed("My-Front")
check("0 names are read case-folded and a good list leaves no note", _front_turn.request_item_senders() == ["my-front"] and not any("request_item_senders" in x for x in _cfg.notes()), _cfg.notes())

# ---- 0b. the empty key is one plain config note (a note, never a failure)
NOFILE = "no hand-off request items are filed on this board"
_cfg.CFG.pop("front", None)
check("0b no line: one note says no hand-off items are filed", sum(NOFILE in x for x in _cfg.notes()) == 1, _cfg.notes())
_cfg.CFG["front"] = {"request_item_senders": []}
check("0b an empty list: the same one note", sum(NOFILE in x for x in _cfg.notes()) == 1, _cfg.notes())
_cfg.CFG["front"] = {"request_item_senders": "my-front"}
check("0b a string gets its own note and not this one", not any(NOFILE in x for x in _cfg.notes()), _cfg.notes())
listed("my-front")
check("0b a non-empty list: no such note", not any(NOFILE in x for x in _cfg.notes()), _cfg.notes())

# ---- 1. the key empty
listed()
off_out, off_push, off_err = send("my-builder", ASK)
check("1 nothing is filed", items() == {}, items())
check("1 the reply and the envelope say nothing of an item", "request item" not in off_out + body(off_push) and len(off_push) == 1 and "request item" not in off_err, (off_out, off_push, off_err))

# ---- 2. a listed sender's handoff
listed("my-front")
out, push, err = send("my-builder", ASK)
new = items()
check("2 exactly one item is filed", len(new) == 1, (out, err, list(new)))
if len(new) != 1:
    print(f"{len(fails)} of {len(ran)} checks failed"); sys.exit(1)
(num, item), = new.items()
meta = item["metadata"]; rec = meta.get("request") or {}
shown = re.search(r"request item (\S*\d+) filed for this request, moved by my-builder", out)
check("2 the reply gives the item's id", bool(shown) and shown.group(1).endswith(str(num)), out)
SHOWN = shown.group(1) if shown else f"s{num}"
check("2 the envelope gives the same id", len(push) == 1 and f"[request item {SHOWN}]" in push[0][1] and ASK in push[0][1], push)
check("2 one push in all: no notice besides the message", len(push) == 1, push)
check("2 the title is the first line", item["subject"] == "Build the weekly export page", item["subject"])
check("2 the recipient moves it, in the project the roster gives it", meta.get("mover") in ("my-builder", ID["my-builder"]) and meta.get("project") == "projects/alpha", meta)
mid = re.search(r"message id (m-[0-9a-f]{8})", out).group(1)
check("2 the record: who asked, when, which message, to whom", rec.get("by") == "my-front" and rec.get("message") == mid and rec.get("to") == "my-builder" and rec.get("hash") and set(rec) == {"by", "asked_at", "message", "to", "hash"}, rec)
check("2 asked_at is when the person last typed to the sender", rec.get("asked_at") == TYPED, (rec.get("asked_at"), TYPED))
check("2 a log line says it was filed", f"request item: {SHOWN} filed from message {mid}" in err, err)

# ---- 3. the same handoff again
out, push, err = send("my-builder", ASK)
check("3 no second item", len(items()) == 1, list(items()))
check("3 the reply and the envelope name the first", f"request item {SHOWN} already records this request" in out and len(push) == 1 and f"[request item {SHOWN}]" in push[0][1], (out, push))
out, push, err = send("my-builder", "  Build the weekly   export page\n\nIt needs the totals per team, as a table.  ")
check("3 other spacing is the same request", len(items()) == 1, list(items()))
barrier, threads = threading.Barrier(4), []
def race():
    barrier.wait(); _messaging._message("my-builder", "Add a dark theme to the page", "my-front")
with contextlib.redirect_stderr(io.StringIO()):
    threads = [threading.Thread(target=race) for _ in range(4)]
    for t in threads: t.start()
    for t in threads: t.join()
    settle()
check("3 four sends at once file one item", len(items()) == 2, [i["subject"] for i in items().values()])

# ---- 4. messages that are no request
before = len(items())
def none_for(name, to, text, sender="my-front", **kw):
    out, push, err = send(to, text, sender, **kw)
    check(f"4 no item: {name}", len(items()) == before and "request item " not in out and all("[request item" not in p[1] for p in push), (out, push, err, len(items())))
none_for("an fyi", "my-builder", "Rework the footer", fyi=True)
none_for("a question", "my-builder", "Which colour should the header be?", question=True)
none_for("an answer to a message", "my-builder", "Use the blue one", reply_to="m-0123abcd")
none_for("a report", "my-builder", "Done: the export page is merged and live.")
none_for("a no-action note", "my-builder", "FYI the build is green, no action needed")
none_for("a message that names an open item", "other-builder", "Take over a1 and finish it")
none_for("an unlisted sender", "my-builder", "Rework the header", sender="other-front")
none_for("a front recipient", "other-front", "Rework the sidebar")
none_for("a recipient the roster does not list", "plain-session", "Rework the menu")
none_for("a project address", "projects/beta", "Rework the search box")
_cfg.CFG["front"]["to_background_senders"] = ["my-front"]          # a message of the sender's to a front agent is passed to that project's background agent
none_for("an answer passed on to a background agent", "other-front", "Use the green one", reply_to="m-0123abcd")
none_for("a question passed on to a background agent", "other-front", "Which font should the page use?", question=True)
out, push, err = send("other-front", "Rework the signup page")
check("2 a handoff passed on to a background agent is filed for that agent, in one push", len(items()) == before + 1 and items()[max(items())]["metadata"]["request"]["to"] == "other-builder" and len(push) == 1
      and "request item " in out and _messaging._NO_ITEM_LINE not in out, (out, push, err))
listed("my-front"); before = len(items())
real_load = _roster_read.load_roster
def elsewhere():
    ros = real_load()
    return dataclasses.replace(ros, entries={n: dataclasses.replace(e, board="elsewhere") if n == "other-builder" else e for n, e in ros.entries.items()})
_roster_read.load_roster = elsewhere
out, push, err = send("other-builder", "Rework the login page")
_roster_read.load_roster = real_load
check("4 no item: a recipient of another board, and the message goes, with a log line", len(items()) == before and len(push) == 1 and "of the elsewhere board" in err, (out, push, err))

# ---- 5. a creation that fails
from stackshot.service import create as _create_svc
real_create = _create_svc.create_item
def broken(**kw): raise RuntimeError("the disk is full")
_create_svc.create_item = broken
out, push, err = send("my-builder", "Rework the settings page")
_create_svc.create_item = real_create
check("5 the message is delivered all the same", out.startswith("delivered") and len(push) == 1 and "Rework the settings page" in push[0][1], (out, push))
check("5 no item, no id, and a log line says why", len(items()) == before and "request item " not in out and "request item: FAILED" in err and "the disk is full" in err, (out, err))

# ---- 6. a long first line
long = "Rebuild the quarterly summary so that every team sees its own totals " * 4
out, push, err = send("my-builder", long)
filed = items()[max(items())]
check("6 a long first line is cut at a word", len(items()) == before + 1 and long.startswith(filed["subject"] + " ") and len(filed["subject"]) <= 120, (filed["subject"], err))

# ---- 7. the list
FIELDS = ["board", "number", "shown", "url", "title", "requested_by", "asked_at", "mover", "state", "done_at", "outcome", "progress", "progress_at", "message_id", "from_request"]
def read(**params):
    status, _ctype, text = _client_reads._client_get("requests", params)
    return status, (json.loads(text) if status == 200 else text)
status, got = read()
check("7 the answer is items alone", status == 200 and list(got) == ["items"], (status, got))
rows = {r["number"]: r for r in got["items"]}
check("7 every item filed from a message, and no other", set(rows) == set(items()), (set(rows), set(items())))
row = rows[num]
check("7 exactly the fields", list(row) == FIELDS, list(row))
check("7 an open row", row["shown"] == SHOWN and row["title"] == "Build the weekly export page" and row["requested_by"] == "my-front" and row["asked_at"] == TYPED and row["mover"] == "my-builder"
      and row["state"] == "open" and row["done_at"] is None and row["outcome"] == "" and row["progress"] == "" and row["progress_at"] is None and row["message_id"] == mid and row["from_request"] is True
      and row["url"].startswith(BOARD) and row["board"], row)
path, = (T / "store").glob(f"?/{num}.json")
doc = json.loads(path.read_text())
doc["metadata"]["steps"] = [{"text": doc["metadata"]["next"], "status": "open", "by": "", "at": 0, "tag": {"text": "the table is drawn, totals next", "state": "in progress", "ts": TYPED + 30}}]
path.write_text(json.dumps(doc))
row = {r["number"]: r for r in read()[1]["items"]}[num]
check("7 the latest progress line and its time", row["progress"] == "the table is drawn, totals next" and row["progress_at"] == TYPED + 30, row)
def close(hours_ago):
    d = json.loads(path.read_text())
    d["status"] = "completed"; d["state_updated"] = d["updated"] = time.time() - hours_ago * 3600
    d["metadata"].update(outcome="done", reason="the page is live", outcome_text="The export page is live with totals per team")
    for k in ("next", "mover", "steps"): d["metadata"].pop(k, None)
    path.write_text(json.dumps(d))
close(1)
row = {r["number"]: r for r in read()[1]["items"]}[num]
check("7 a done row", row["state"] == "done" and abs(row["done_at"] - (time.time() - 3600)) < 60 and row["outcome"] == "The export page is live with totals per team" and row["mover"] == "my-builder", row)
n = len(items())
out, push, err = send("my-builder", ASK)
check("3 closed an hour ago: the repeat still names it", len(items()) == n and f"request item {SHOWN} already records" in out, out)
close(30)
check("7 closed 30 hours ago: not in the default day", num not in {r["number"] for r in read()[1]["items"]})
check("7 done_hours widens it", num in {r["number"] for r in read(done_hours="48")[1]["items"]})
close(200)
check("7 done_hours stops at 168", num not in {r["number"] for r in read(done_hours="999")[1]["items"]})
check("7 a done_hours that is no number is refused", read(done_hours="soon")[0] == 400)
out, push, err = send("my-builder", ASK)
check("3 closed over a day ago: a repeat files a new item", len(items()) == n + 1, (out, err))

if fails:
    print(f"{len(fails)} of {len(ran)} checks failed"); sys.exit(1)
print(f"all {len(ran)} checks passed")
