"""Scenario test for the text of a refused time park: a time wait of cap_days or less that carries no words of his is refused, and the refusal (and the update tool's text) must
name every form that works, on one line: a bare until with wait_reason (no wait_kind, no wait_basis), a plain-text said (his sentence verbatim, found in the sender's own transcript),
his answer on the item, and said with the uuid of his typed message. Each form is run against the server here: accepted or refused. Fixture data, no live store, no network.

    tests/run-suite park_recipe        → exit 0 / 1"""

import asyncio, json, os, re, sys, pathlib, tempfile, time, logging
SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _scratch, _instance, _midnight
sys.path.insert(0, STACK)
tmp = _scratch.mkdtemp(prefix="waitingtest-"); T = pathlib.Path(tmp)
toml = _instance.apply(_instance.base_toml())
toml = toml.replace('session_links = "~/.local/state/salamander/fleet"', 'session_links = ""', 1); assert 'session_links = ""' in toml
for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"),
                 ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"), ("project_touch", f"{tmp}/touch"), ("rules", f"{tmp}/RULES.md"), ("timezone", "Asia/Dubai")):
    toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
toml, n = re.subn(r'(?m)^prefixes = .*$', 'prefixes = ["[work] ", "[home] "]', toml); assert n == 1
toml, n = re.subn(r'(?m)^transcripts = .*$', f'transcripts = ["{tmp}/no-such-root", "{tmp}/transcripts"]', toml); assert n == 1   # never the host's transcripts
toml, n = re.subn(r"(?m)^require_marks = true", "require_marks = false", toml); assert n == 1   # this suite is about the wake and the waiting rule, its writes replace next wholesale; the checklist has its own suite: checklist
(T / "stackshot.toml").write_text(toml, encoding="utf-8")
(T / "RULES.md").write_text("# rules\n\n" + "- a rule the connector serves, long enough to count as a rulebook.\n" * 20, encoding="utf-8")
os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off", STACKSHOT_FLEET_DIR=f"{tmp}/fleet"); os.environ.pop("STACKSHOT_URL", None)
for d in ("store/a", "fleet/a", "state/anchor-hub", "brain/projects", "transcripts/-home-x"): (T / d).mkdir(parents=True)
U = {n: f"00000000-0000-4000-8000-00000000000{i}" for i, n in enumerate(("home-owner", "home-stew", "team-back", "home-front", "home-other", "home-gone"), 1)}
_midnight.wait_out("Asia/Dubai")      # a local midnight inside the run would move the "today" and "tomorrow" the checks read: start on the far side of one that is close
now0 = time.time()
DAY = 86400.0
ZONE_OFFSET = 4 * 3600.0                             # the instance timezone (the config's `timezone` above): UTC+4, no DST
(T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "testbox", "claude": "1.0.0"}))
(T / "fleet/a/sessions.json").write_text(json.dumps({u: {"name": n, "machine": "a", **({"gone": "2026-01-01T00:00:00Z"} if n == "home-gone" else {})} for n, u in U.items()}))
(T / "store/projects.json").write_text(json.dumps({"pages": {"projects/alpha": {"title": "Alpha", "name": "Alpha", "org": "home", "tags": [], "type": "project",
                                                                                "session": "home-sparrow", "status": "active", "board": [], "board_open": 0,
                                                                                "agents": {"home-front": "the front", "team-back": "the back", "home-stew": "builds it"}, "back_agents": {"team-back": "the back", "home-stew": "builds it"}}}}))   # the keeper is the page's builder home-stew; the page's name line (home-sparrow) is no session to tell: the router rules what is addressed to it
(T / "brain/projects/alpha.md").write_text("---\ntitle: Alpha\ndisplay-name: home-sparrow\nagents:\n  home-front: the front\n  background:\n    team-back: the back\n    home-stew: builds it\n---\n\n# Alpha\n")
(T / "store/next-id").write_text("500"); (T / "store/anchors.json").write_text("{}")
DESC = "- A thing\n- It lives here\n- Done when done"
def item(i, owner=None, status="open", su=None, **meta):
    su = now0 - 10 * DAY if su is None else su
    # the creator is no one's mover. An item the scenario means to be moved by its first session (what the creator used to be) stores that mover, as the server's start pass does for a live item with none.
    if status == "open" and not any(meta.get(k) for k in ("needs", "state", "wait_kind")):
        meta = {"mover": owner or U["home-owner"], **meta}
    (T / f"store/a/{i}.json").write_text(json.dumps({"id": str(i), "subject": f"[home] item {i}", "description": DESC, "status": status,
                                                       "updated": su, "state_updated": su, "confirmed": su,
                                                       "metadata": {"owner": owner or U["home-owner"], "project": "projects/alpha", "next": "do the thing", **meta}}))
def rd(i): return json.loads((T / f"store/a/{i}.json").read_text())
fails = []; ran = []
def check(name, cond, got=None):
    ran.append(name)
    if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:700]}" if got is not None else ""))
def refused(name, f, *want):
    try:
        out = f(); check(name, False, out)
    except Exception as e:
        check(name, all(w in str(e) for w in want), str(e))
sys.path.insert(0, STACK); logging.disable(logging.INFO)
from stackshot.web import server; from stackshot.web.tools import anchors as _wt_anchors; from stackshot.web.tools import route as _wt_route; from stackshot.service import writes; from stackshot.waits import waiting as W
from stackshot.service import client_reads as client_reads_svc
from stackshot.service import agents as _agents
from stackshot.service import item_read as _item_read
from stackshot.service import pane_recovery as _pane_recovery
from stackshot.service import update as _update_svc
from stackshot.fleet import sessions_registry as _fleet_sessions_registry
from stackshot.core import instance as _core_instance
from stackshot.core import members as _own_members
from stackshot.core import config as _cfg
from stackshot.anchors import anchors as _anc
from stackshot.web import publish as _web_publish
from stackshot.web import page_debts as _web_page_debts
from stackshot.service import runner as runner_svc
from stackshot.web.tools import brief as _wt_brief
from stackshot.web.tools import complete as _wt_complete
from stackshot.web.tools import create as _wt_create
from stackshot.web.tools import get as _wt_get
from stackshot.web.tools import update as _wt_update
from stackshot.audit import audit as _audit_mod
from stackshot.service import telling
from stackshot.waits import waiting as _WT  # the wait is stored as one date, until: these read it as the old fields were read
hd_ = lambda m: bool(m.get("hold") or _WT.stored_until(m))
wk_ = lambda m: _WT.wake_value(m)
ab_ = lambda m: _WT.stored_until(m) or m.get("ask_by")
from stackshot.web.ui import render as ui_render
_web_publish._publish = _wt_anchors._publish = _wt_route._publish = lambda: None
_web_page_debts._owing_note = lambda debtor: ""
told = []
real_tell = telling.tell_woken
telling.tell_woken = lambda gid, owner, note, tag="wake": told.append((tag, gid, owner, note))
def wk(offset):                                     # a wake as a session writes it, minute resolution, in the instance timezone
    return time.strftime("%Y-%m-%dT%H:%M", time.gmtime(now0 + offset + ZONE_OFFSET))

from stackshot.core import config as _cfg
from stackshot.web.tools import update as _wt_update
STEP = "call the clinic after 08:00 Thu"       # his sentence, as a step of his and as his typed words
UUID = "11111111-1111-4111-8111-000000000001"
TR = T / "transcripts" / "-home-x"
day = lambda n: time.strftime("%Y-%m-%d", time.gmtime(now0 + n * DAY + ZONE_OFFSET))
def entry(uuid, text, kind="human"):
    return json.dumps({"type": "user", "uuid": uuid, "timestamp": time.strftime("%Y-%m-%dT%H:%M:%S.000Z", time.gmtime(now0 - 3600)), "origin": {"kind": kind}, "promptSource": "typed", "message": {"role": "user", "content": text}})
(TR / f"{U['home-owner']}.jsonl").write_text(entry(UUID, STEP) + "\n" + entry("11111111-1111-4111-8111-000000000002", "relayed " + STEP, kind="peer") + "\n")
UNTIL = day(2) + "T07:50"                      # the day he named, ahead of the step's 08:00, inside the cap
assert _cfg.CFG["waiting"]["cap_days"] == 7
n = [100]
def fresh(**meta):
    n[0] += 1; item(n[0], su=now0 - DAY, **meta); return f"a{n[0]}"
def upd(gid, **kw): return _wt_update.stackshot_update(gid, sender="home-owner", **kw)

# ---- each recipe against the server
g = fresh(); upd(g, until=UNTIL, wait_reason="check back before the clinic opens")
check("recipe 1 (accepted): until + wait_reason, no wait_kind, no wait_basis", wk_(rd(int(g[1:]))["metadata"]) == UNTIL, rd(int(g[1:]))["metadata"])
g = fresh(); upd(g, until=UNTIL, wait_kind="time", said=STEP)
m = rd(int(g[1:]))["metadata"]
check("recipe 2 (accepted): wait_kind=time + until + said as plain text, found in the sender's own transcript", wk_(m) == UNTIL and m["said"][-1]["checked"] is True, m)
g = fresh(answers=[{"ts": now0 - 600, "kind": "comment", "text": STEP, "via": "board"}]); upd(g, until=UNTIL, wait_kind="time")
check("recipe 3 (accepted): wait_kind=time + until after his answer on the item, no said", wk_(rd(int(g[1:]))["metadata"]) == UNTIL, rd(int(g[1:]))["metadata"])
g = fresh(); upd(g, until=UNTIL, wait_kind="time", said=[{"tag": "Acked-by", "quote": STEP, "msg": UUID, "session": U["home-owner"]}])
check("recipe 4 (accepted): wait_kind=time + until + said with the uuid of his typed message", wk_(rd(int(g[1:]))["metadata"]) == UNTIL, rd(int(g[1:]))["metadata"])
g = fresh()
refused("refused: wait_kind=time + until alone", lambda: upd(g, until=UNTIL, wait_kind="time"), "Refused")
refused("refused: wait_basis with a date this near (dropped, so no reason)", lambda: upd(g, until=UNTIL, wait_kind="time", wait_basis=f"the clinic opens {day(2)}"), "Refused")
refused("refused: said with a description in msg, not the uuid", lambda: upd(g, until=UNTIL, wait_kind="time", said=[{"tag": "Acked-by", "quote": STEP, "msg": "his message about the clinic"}]), "Refused")
refused("refused: said naming a relayed message", lambda: upd(g, until=UNTIL, wait_kind="time", said=[{"tag": "Acked-by", "quote": "relayed " + STEP, "msg": "11111111-1111-4111-8111-000000000002"}]), "Refused")
check("…none of the refused calls stored a date", not wk_(rd(int(g[1:]))["metadata"]), rd(int(g[1:]))["metadata"])

# ---- the refusal of wait_kind=time + until alone names the whole recipe, on one uncut line
try:
    upd(g, until=UNTIL, wait_kind="time"); text = ""
except Exception as e:
    text = str(e)
mt = re.search(r"Four forms work, in this order: ([^\n]*?)\. (?=[A-Z]|$)", text)
line = mt.group(1) if mt else ""
want = ["bare until", "wait_reason", "plain text", "answer on the item", "uuid"]
check("the refusal has one sentence that lists the forms that work", bool(line), text[:900])
check("…that one line names all four forms, the bare until form first, then plain-text said, then a board answer, then said with the uuid",
      bool(line) and "\n" not in line and all(w in line for w in want) and [line.index(w) for w in want] == sorted(line.index(w) for w in want), line)
check("…the line is not cut (it ends with the said=[...] form's closing bracket and holds no ellipsis)", bool(line) and line.rstrip().endswith("}]") and "…" not in line, line[-120:])

# ---- the tool text says the same
UPD = (pathlib.Path(STACK) / "stackshot/web/tools/text/update.md").read_text(encoding="utf-8")
PARK = next((l for l in UPD.split("\n") if "Four forms work, in this order" in l), "")
want_md = ["bare until with wait_reason", "plain text said", "answer on the item", "uuid"]
check("update.md: one line names the four forms, bare until first, then plain-text said, then his answer on the item, then said with the uuid",
      bool(PARK) and all(w in PARK for w in want_md) and [PARK.index(w) for w in want_md] == sorted(PARK.index(w) for w in want_md), PARK[:400])
check("update.md: the plain-text said works from a front agent's own transcript", "a front agent's own transcript included" in PARK and "it works from a front agent's own transcript too" in UPD)
check("update.md: a step with a time ahead is parked with a bare until, no wait_kind, no wait_basis", "bare until within the {{CAP_DAYS}}-day cap, with no wait_kind and no wait_basis" in UPD)

import shutil; shutil.rmtree(tmp, ignore_errors=True)
print(("ok" if not fails else "FAILED") + f": park recipe scenario, {len(ran)} checks" + (f", {len(fails)} failed" if fails else "")); sys.stdout.flush(); os._exit(1 if fails else 0)
