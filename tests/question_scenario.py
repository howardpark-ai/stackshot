"""Scenario test for the client verbs a script files a question with and reads its answer by (`client.py post question`,
`client.py get answer <id>`, POST /client/question and GET /client/answer) — fixture data, no live store, no network, no
server process (the server module is imported and called in-process, on a temporary config).

Covers: a question filed over the client API and through client.py (the item id printed alone on stdout, exit 0; the item open,
needs = decision, with its ask and options, owned by the project's -main agent, filed under the project's page, the text as its
description cut to the line limit, the given subject (required, no default prefix), the sender recorded as the creator); the project taken by
id, key and bare slug, and a sub-page through its hub; a project whose page lists no front agent refused (and one with a front
agent that is not -main owned by it); the create tool's own checks applying to a script (a bad ask, bad options, a subject with
no prefix or none, an ask of several decisions, an unknown or ambiguous project, a sender naming Oliver), refused with the tool's own text and
no item filed; the owner's own page debt leaving a script's filing as it is; client.py's misuse (usage, exit 1, nothing filed) and its
failures (no token, a server that does not answer: stderr, exit 1); a request id making a repeat safe (the same id and sender twice: one item, the same id printed; another sender or id: another item); no default subject prefix; and `get answer`: empty before he answers, his latest answer
after (the chosen option's label and text in one stable line, a comment counting), an unknown item exit 1.

    tests/run-suite question        → exit 0 / 1"""
import contextlib, io, json, os, re, socket, sys, pathlib, tempfile, logging, time
BID_A = 9171
BID_B = 9172
SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _scratch, _instance, _stored_roles
import _stored_roles
tmp = _scratch.mkdtemp(prefix="questiontest-"); T = pathlib.Path(tmp)
toml = _instance.apply(_instance.base_toml())
toml = toml.replace('session_links = "~/.local/state/salamander/fleet"', 'session_links = ""', 1); assert 'session_links = ""' in toml   # never the host's sala store (session links off)
for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"),
                 ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"), ("project_touch", f"{tmp}/touch"), ("rules", f"{tmp}/RULES.md"), ("timezone", "Asia/Dubai")):
    toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
toml, n = re.subn(r'(?m)^prefixes = .*$', 'prefixes = ["[work] ", "[home] "]', toml); assert n == 1
(T / "stackshot.toml").write_text(toml, encoding="utf-8")
(T / "RULES.md").write_text("# rules\n\n" + "- a rule the connector serves, long enough to count as a rulebook.\n" * 20, encoding="utf-8")
os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off", STACKSHOT_FLEET_DIR=f"{tmp}/fleet"); os.environ.pop("STACKSHOT_URL", None)
os.environ.pop("CLAUDE_CODE_SESSION_ID", None)
for d in ("store/a", "fleet/a", "state/anchor-hub", "brain/projects", "brain/infra", "secrets"): (T / d).mkdir(parents=True)
NAMES = ("home-sparrow", "home-sparrow-main", "home-sparrow-docs", "home-sparrow-engineer", "home-delta", "home-delta-docs", "home-beta", "home-solo-builder")
U = {n: f"00000000-0000-4000-8000-00000000000{i}" for i, n in enumerate(NAMES, 1)}
(T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "testbox", "claude": "1.0.0"}))
(T / "fleet/a/sessions.json").write_text(json.dumps({u: {"name": n, "machine": "a", "url": "", "seen": "x"} for n, u in U.items()}))
(T / "store/next-id").write_text("10"); (T / "store/anchors.json").write_text("{}")
def page(rel, front):
    q = T / "brain" / rel; q.parent.mkdir(parents=True, exist_ok=True); q.write_text("---\n" + front + "\n---\n\n# x\n", encoding="utf-8")
page("projects/alpha.md", "type: project\ntitle: Alpha\ndisplay-name: home-sparrow\nkeeper: home-sparrow-docs\nagents:\n  home-sparrow-docs: keeps the docs\n  home-sparrow-main: talks to Oliver\n"
                          "  background:\n    home-sparrow-engineer: builds and merges\nstatus: active")
page("projects/alpha/sub.md", "type: project\ntitle: Sub")
page("projects/beta.md", "type: project\ntitle: Beta\ndisplay-name: home-beta\nstatus: active")
page("ops/beta.md", "type: note\ntitle: Beta ops\ndisplay-name: home-beta\nstatus: active")
page("projects/delta.md", "type: project\ntitle: Delta\ndisplay-name: home-delta\nagents:\n  home-delta-docs: keeps the docs\nstatus: active")
page("projects/gamma.md", "type: project\ntitle: Gamma\ndisplay-name: home-gamma\nstatus: active")
page("projects/solo.md", "type: project\ntitle: Solo\ndisplay-name: home-solo\nagents:\n  background:\n    home-solo-builder: builds\nstatus: active")     # no front agent, one lead
for pg_ in ("projects/solo.md",): os.utime(T / "brain" / pg_, (time.time() - 8 * 3600, time.time() - 8 * 3600))
sys.path.insert(0, STACK); logging.disable(logging.INFO)
fails = []; ran = []
def check(name, cond, got=None):
    ran.append(name)
    if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:500]}" if got is not None else ""))

from stackshot.projects import pages as p
_stored_roles.follow(p, T / "store", T / "brain")
p.cmd_registry(quiet=True)
from stackshot.web import server; from stackshot.service import mover_steps as _mover_steps; from stackshot.web.tools import anchors as _wt_anchors; from stackshot.web.tools import route as _wt_route; from stackshot.service import writes; from stackshot.fleet import client; from stackshot.model import ids as _model_ids; from stackshot.service import create as create_svc
from stackshot.web.routes import client_api as _rt_client
from stackshot.service import client_reads as client_reads_svc
from stackshot.github import ghsync as G
from stackshot.web import page_debts as _pdebts
from stackshot.service import store as _service_store
from stackshot.core import config as _cfg
import _door
from stackshot.fleet import sessions_registry as _fleet_sessions_registry
from fastmcp.exceptions import ToolError
from stackshot.web import publish as _web_publish
from stackshot.web.tools import create as _wt_create
from stackshot.web.tools import get as _wt_get
from stackshot.web.tools import text as _wt_text
from stackshot.service import telling
from stackshot.service import writes
_web_publish._publish = _wt_anchors._publish = _wt_route._publish = lambda: None
from starlette.testclient import TestClient
me = socket.gethostname(); tok = open(client.mint(me)).read().strip(); H = {"Authorization": "Bearer " + tok}
ASK = "Decide: whether to cut the retry to three · Recommend: yes · Stakes: the run waits an hour either way · By: Fri Mar 13th"
OPTS = [{"label": "Cut", "line": "Cut the retry to three and go on.", "recommended": True}, {"label": "Keep", "line": "Keep five retries and wait.", "recommended": False}]
SUBJ = "[home] Cut the nightly retry?"
BODY = "The nightly run failed twice on the same step.\nCut the retry to three, or keep five and wait?"
import itertools, threading
RIDS = itertools.count(1)
def desc(sender="q-script", machine=me, text=BODY): return "\n".join("- " + l.strip() for l in text.strip().splitlines() if l.strip()) + f"\n- Filed by {sender} (a script on {machine})"   # one bullet per line
def q(machine=None, **kw):
    """The client API's write, in-process; every call a new request id unless it passes one (None leaves it out)."""
    b = {"project": "alpha", "ask": ASK, "text": BODY, "sender": "q-script", "options": OPTS, "subject": SUBJ, "request_id": f"t-{next(RIDS)}"}; b.update(kw)
    return _rt_client._client_post(machine or me, "question", {k: v for k, v in b.items() if v is not None})
def items():
    return sorted(p_.stem for d in (T / "store").iterdir() if d.is_dir() for p_ in d.glob("*.json") if p_.stem.isdigit() and p_.stem != "1")
def item(shown): return _service_store._load(_model_ids._norm_id(shown))
n0 = len(items())

# ---- 1. a question filed over the client API
st, out = q()
check("filed: 200 with the item's id as shown, the project's key and its -main agent", st == 200 and out["project"] == "projects/alpha" and out["owner"] == "home-sparrow-main" and out["repeat"] is False
      and out["item"] == G.shown(_model_ids._norm_id(out["item"])), (st, out))
it = item(out["item"]); m = it["metadata"]
check("the item is open, needs = decision, with the ask and the two options (one recommended)", it["status"] == "open" and m["needs"] == ["decision"] and m["ask"] == ASK
      and m["options"] == OPTS, (it["status"], m))
check("…owned by the project's -main agent (not the first front agent by name), filed under the page's key", _fleet_sessions_registry._session_label(m["owner"]) == "home-sparrow-main" and m["project"] == "projects/alpha", m)
check("…the text is the description, ending with the line that says who filed it; the subject is the one given", it["description"] == desc() and it["subject"] == SUBJ, (it["description"], it["subject"]))
check("…the sender is recorded as the creator, a script on this machine", it["filed_by"] == f"q-script (a script on {me})", it.get("filed_by"))
check("…the item is in the board's brief as waiting on the owner's decision", out["item"] in _wt_get.stackshot_get(out["item"]) and "needs: decision" in _wt_get.stackshot_get(out["item"]), _wt_get.stackshot_get(out["item"])[:300])
st, out2 = q(project="projects/alpha", subject="[work] Decide the nightly retry", options=None, ask="Decide: whether to cut the retry to three · Recommend: yes · Stakes: an hour either way · By: no date")
check("a given subject is the subject; no options is fine for a yes/no ask; the project by key", st == 200 and item(out2["item"])["subject"] == "[work] Decide the nightly retry" and "options" not in item(out2["item"])["metadata"], (st, out2))
A_ID = _mover_steps.project_ref("alpha")["id"]
st, out3 = q(project=A_ID); check("the project by its id", st == 200 and out3["project"] == "projects/alpha", (st, out3))
st, out4 = q(project="projects/alpha/sub"); check("a sub-page is filed under itself and owned by its hub's -main agent", st == 200 and out4["project"] == "projects/alpha/sub" and out4["owner"] == "home-sparrow-main", (st, out4))
st, out5 = q(project="delta"); check("a project whose front agent is not -main: that agent owns it", st == 200 and out5["owner"] == "home-delta-docs", (st, out5))
long = "\n".join(f"line {i}: {'word ' * 30}" for i in range(1, 10)) + "\n"
five = "\n".join(f"line {i}" for i in range(1, 8))
st, out6 = q(text="\n\n  " + five + "\n")
check("the longest text that fits (max_lines less the provenance line) is kept whole, leading blank lines trimmed", st == 200 and item(out6["item"])["description"] == desc(text=five) and len([l for l in item(out6["item"])["description"].splitlines() if l.strip()]) == 8, out6)
st, out7 = q(sender=None); check("no sender: the script is called client.py", st == 200 and item(out7["item"])["filed_by"] == f"client.py (a script on {me})", out7)
filed = len(items()) - n0
check("every successful filing wrote one item", filed == 7, filed)

# ---- 1b. the door: with the board's `back` field set the front agent takes no item, so the back session is the item's then
_front_was = dict(_cfg.CFG.get("front") or {})
_door.front({**_front_was, "agent": "home-sparrow-main", "back": "home-sparrow-engineer"})
try:
    st, outd = q(project="alpha")
    md = item(outd["item"])["metadata"] if st == 200 else {}
    check("a door board: the question is filed (not refused), its then is the back session", st == 200 and _fleet_sessions_registry._session_label(md.get("then") or "") == "home-sparrow-engineer", (st, outd, md.get("then")))
finally:
    _door.front(_front_was)
st, outn = q(project="alpha")
check("no door set: the then is still the project's front agent", st == 200 and _fleet_sessions_registry._session_label(item(outn["item"])["metadata"].get("then") or "") == "home-sparrow-main", (st, outn))
n0 += 2


# ---- 2. refused: nothing filed, the tool's own text
def refused(name, status, needle, **kw):
    before = len(items()); st, out = q(**kw)
    check(name, st == status and needle in out.get("error", "") and len(items()) == before, (st, out))
    return out.get("error", "")
def tool_says(**kw):
    a = dict(subject="[home] a thing", description="- Goal: A thing\n- It lives here\n- Done when done", project="projects/alpha", owner="home-sparrow-main", needs=["decision"], ask=ASK); a.update(kw)
    try: _wt_create.stackshot_create(**a); return ""
    except ToolError as e: return str(e)
e = refused("a bad ask is refused with the tool's own text", 400, "Refused: ask must read", ask="please decide")
ALARM_ASK = "Decide: whether to kill the stuck run and rotate the credentials · Recommend: yes · Stakes: the quota is nearly spent · By: Fri Mar 13th"
st, out = q(subject="[home] Kill the run? The credentials leaked", ask=ALARM_ASK)
check("a script's question with alarming words (kill, credentials, quota, leaked) is filed: guard 11 does not judge that route", st == 200 and item(out["item"])["metadata"]["ask"] == ALARM_ASK, (st, out))
check("…while the create tool refuses the same words (the exemption is that route's only)", "uses \"" in tool_says(subject="[home] Kill the run?", ask=ALARM_ASK) and not getattr(writes.QUESTION, "on", False), tool_says(subject="[home] Kill the run?", ask=ALARM_ASK))
check("…word for word what the create tool says", e == tool_says(ask="please decide"), (e, tool_says(ask="please decide")))
e = refused("options with no recommended one: refused", 400, "exactly one option is recommended", options=[{"label": "Plan", "line": "do a", "recommended": False}, {"label": "Fix", "line": "do b", "recommended": False}])
check("…as the tool says", e == tool_says(options=[{"label": "Plan", "line": "do a", "recommended": False}, {"label": "Fix", "line": "do b", "recommended": False}]), e)
LONE = [{"label": "B: full panel", "line": "Draw a panel.", "recommended": True}, {"label": "A one-line strip", "line": "Draw a line.", "recommended": False}]
e = refused("an option label that opens with a lone letter: refused, the board letters the options itself", 400, "opens with a lone letter", options=LONE)
check("…as the tool says, with the reason and the fix", e == tool_says(options=LONE) and "The board letters the options itself" in e and "same words in the mockup and in the options" in e, e)
st, out = q(options=[{**LONE[0], "label": "Full panel"}, LONE[1]], ask="Decide: whether to cut the retry to three · Recommend: Full panel · Stakes: the run waits an hour either way · By: Fri Mar 13th")
check("…while the article \"A one-line strip\" is an ordinary label and is filed", st == 200 and item(out["item"])["metadata"]["options"][1]["label"] == "A one-line strip", (st, out))
e = refused("one option only: refused", 400, "options takes", options=[OPTS[0]])
check("…as the tool says", e == tool_says(options=[OPTS[0]]), e)
refused("two recommended: refused", 400, "exactly one option is recommended", options=[{**OPTS[0]}, {**OPTS[1], "recommended": True}])
refused("two options with one label: refused", 400, "two options are labelled", options=[OPTS[0], {**OPTS[1], "label": "cut", "recommended": False}])
st, out = q(subject="Cut the retry?", request_id="no-tag-1")
check("a subject with no tag is filed as given: the project gives the group, no tag is asked for or added", st == 200 and item(out["item"])["subject"] == "Cut the retry?", (st, out))
e = refused("no subject: refused", 400, "subject is required", subject="")
check("…the message asks for no tag", "prefix" not in e, e)
refused("a request id with a line break: refused", 400, "request_id", request_id="a\nb")
refused("a request id of more than 120 characters: refused", 400, "request_id", request_id="r" * 121)
refused("no request id: refused (the call must be safe to repeat)", 400, "request_id is required", request_id=None)
e = refused("an ask of several decisions: refused by the one-decision gate", 400, "One decision per item", ask="Decide: whether to cut the retry; whether to move the run to night · Recommend: both · Stakes: time · By: no date")
check("…as the tool says", e == tool_says(ask="Decide: whether to cut the retry; whether to move the run to night · Recommend: both · Stakes: time · By: no date"), e)
OPEN_ASK = "Decide: what to do about the retry · Recommend: none, your call · Stakes: the run waits an hour either way · By: no date"
st, out = q(ask=OPEN_ASK, options=None)
check("an open question with no options still files an item: the open-question gate is the tools', a script's item is never lost", st == 200 and item(out["item"])["metadata"]["ask"] == OPEN_ASK and "options" not in item(out["item"])["metadata"], (st, out))
check("…while the create tool refuses the same ask", "open question" in tool_says(ask=OPEN_ASK) and "lists no options" in tool_says(ask=OPEN_ASK), tool_says(ask=OPEN_ASK))
st, out = q(ask=OPEN_ASK)
check("…and filed with its options it is stored as given", st == 200 and item(out["item"])["metadata"]["options"] == OPTS, (st, out))
refused("a description with a forbidden token: refused", 400, "contains", text="resolved: the retry")
refused("an unknown project: 404", 404, "no project", project="projects/nowhere")
refused("an ambiguous bare slug: 400, naming both pages", 400, "ambiguous", project="beta")
e = refused("a project with no front agent listed and no lead: refused, naming where it looked, and saying a lead also serves", 409, "no front agent is listed and no lead is known for projects/gamma", project="gamma")
check("...the text says that a lead also serves", "lead" in e, e)
check("...and names the fix that exists, post project-agent --front", "client.py post project-agent <project> <name> --role <role> --front" in str(e) and "under `agents:`" not in str(e), e)
LEAD = "home-solo-builder"
LEAD_LINE = f"- projects/solo lists no front agent, so this is kept by {LEAD}, its lead"
n_solo = len(items()); st, so = q(project="solo", request_id="solo-1"); sit = item(so["item"]) if st == 200 else {"metadata": {}, "description": "", "status": ""}; sm = sit["metadata"]
check("a project with a lead and no front agent: filed under the lead, who is the owner and the next mover", st == 200 and so["owner"] == LEAD and so["project"] == "projects/solo" and len(items()) == n_solo + 1
      and sit["status"] == "open" and sm["needs"] == ["decision"] and _fleet_sessions_registry._session_label(sm["owner"]) == LEAD and _fleet_sessions_registry._session_label(sm["then"]) == LEAD, (st, so, sm))
check("...the description says in one more line before the attribution that the lead keeps it", sit["description"].splitlines()[-3:] == ["- " + BODY.splitlines()[-1], LEAD_LINE, f"- Filed by q-script (a script on {me})"], sit["description"])
st, so2 = q(project="solo", request_id="solo-1")
check("...a repeat answers the same item and files nothing", st == 200 and so2["item"] == so["item"] and so2["repeat"] is True and len(items()) == n_solo + 1, (st, so2))
st, front_out = q(project="alpha", request_id="solo-2")
check("a project with a front agent is as before: its -main agent, and no line about a lead", st == 200 and front_out["owner"] == "home-sparrow-main" and all("its lead" not in l for l in item(front_out["item"])["description"].splitlines()), (st, front_out))
st, tso = q(project="solo", request_id="solo-3", test=True)
check("--test with a lead: filed as a test item under the lead, nothing else changes", st == 200 and tso["owner"] == LEAD and item(tso["item"])["metadata"].get("test") is True and item(so["item"])["metadata"].get("test") is not True, (st, tso))
e = refused("a text of seven lines: the lead's line takes one more, so it is refused, never cut", 400, "lines", project="solo", text="\n".join(f"line {i}" for i in range(1, 8)))
refused("a sender that names the owner (the instance owner): refused", 400, "Only the board writes as", sender="the owner")
refused("a sender with a line break: refused", 400, "one line", sender="a\nb")
refused("a text over the line limit is refused, never cut", 400, "8 lines and an item's description takes at most 7", text=five + "\nline 8")
e = refused("a text over the character cap is refused, never cut", 400, "at most 8000", text="x" * 8001)
st, okcap = q(text="y" * 8000); check("…8000 characters exactly is taken", st == 200 and item(okcap["item"])["description"].startswith("- " + "y" * 50), (st, okcap))
# the text goes through the create gate as bullets, each line clipped to [description] line_max
dl = item(okcap["item"])["description"].splitlines()
check("…as one bullet clipped to the line limit with an ellipsis, then the Filed by bullet", len(dl) == 2 and len(dl[0]) <= 120 and dl[0].endswith(" …") and dl[1].startswith("- Filed by"), dl)
st, mk = q(text="- Already a bullet\n* A star bullet\nPlain prose line.")
check("a marker the text already carries is not doubled; prose becomes a bullet", st == 200 and item(mk["item"])["description"].splitlines()[:3] == ["- Already a bullet", "- A star bullet", "- Plain prose line."], (st, mk))
check("the route's items pass the create gate in full: every line is a bullet within the limit", all(l.startswith("- ") and len(l) <= 120 for l in item(mk["item"])["description"].splitlines()))
refused("a forbidden token in the text is still refused through the create gate (400)", 400, "contains 'resolved:'", text="resolved: the retry")
refused("missing text: 400", 400, "required", text="  \n ")
refused("missing ask: 400", 400, "required", ask="")
st, out = _rt_client._client_post(me, "question", {"project": "alpha", "ask": ASK, "text": BODY, "options": "nope"}); check("options that are not a list: 400", st == 400 and "options" in out["error"], (st, out))
st, out = _rt_client._client_post(me, "question", {"project": "alpha", "ask": ASK, "text": 5}); check("text that is not a string: 400", st == 400, (st, out))

# ---- 3. the page-debt rules: a script owes no page, the owner is charged none, and its own debt is not the script's to be told of
old = time.time() - 8 * 3600; os.utime(T / "brain/projects/alpha.md", (old, old))     # the page is older than the debt, so nothing settles it
d = _pdebts._owed_load(); d.setdefault("projects/alpha", {})[_pdebts._session_id("home-sparrow-main")] = {"ts": time.time() - 4 * 3600, "item": "s5"}; _pdebts._owed_save(d)
debt = _pdebts._owing_note("home-sparrow-main")
check("fixture: the -main agent owes a page past the grace, so a write of its own would carry the line that the page is still owed", "Still owed by you: projects/alpha" in debt, debt)
n_before = len(items())
try: said = _wt_create.stackshot_create(subject="[home] a thing by the session while owing", description="- Goal: A thing\n- It lives here\n- Done when done", project="projects/alpha", owner="home-sparrow-main", next="home-sparrow-engineer: carry on")
except Exception as e: said = "RAISED " + repr(e)
check("…and the session's own create is never refused or held for it: the item is filed and the reply says, in one line, that the write went through and which page is still owed",
      len(items()) == n_before + 1 and said.startswith("created ") and "\nThis write went through. Still owed by you: projects/alpha (since s5, 4 h ago); it stays owed until the page's Current state is edited" in said, said[-300:])
d = _pdebts._owed_load(); d.setdefault("projects/alpha", {})[_pdebts._session_id("home-sparrow-main")] = {"ts": time.time() - 4 * 3600, "item": "s5"}; _pdebts._owed_save(d)      # (that create may have charged or settled: the fixture's debt again)
st, out = q()
check("…and the script's filing for it still goes through", st == 200, (st, out))
_pdebts._owed_save({})                                                           # (the page stays older than any new debt, so a reply's settling pass drops none)
OWNER_ID = _pdebts._session_id("home-sparrow-main")
def owes(who): return {k: e for k, os_ in _pdebts._owed_load().items() for o, e in os_.items() if o == who}
for _ in range(3): q()
check("a burst of script filings leaves the owner owing nothing (so its own board writes carry no line about it); the page's keeper carries them", owes(OWNER_ID) == {} and set(_pdebts._owed_load()) <= {"projects/alpha"}, _pdebts._owed_load())
check("…and the tool's own create by that session, whose keeper is the page's own agent, charges nobody (a project page's keeper is never charged for its own filing; every project is the router's)", (_wt_create.stackshot_create(subject="[home] a thing by the session", description="- Goal: A thing\n- It lives here\n- Done when done", project="projects/alpha", owner="home-sparrow-main", next="home-sparrow-engineer: carry on"), owes(OWNER_ID))[1] == {}, owes(OWNER_ID))
_pdebts._owed_save({})
# a pilot project: the page's keeper is charged and told, the owner still is not
pushlog = T / "push.log"
(T / "fakepush.py").write_text("import sys, json\na = sys.argv[1:]\nif a[:1] == ['--from']: a = a[2:]\n"
                               f"open({str(pushlog)!r}, 'a').write(json.dumps(a) + '\\n')\nprint('delivered')\n")
telling.PUSH = [sys.executable, str(T / "fakepush.py")]
def pilot_toml(roots):
    pass            # every project page is the router's since there is no [pilot] projects list to set
pilot_toml(["projects/alpha"])
try:
    st, out = q()
    pend = _pdebts._owed_load()
    STEW = _pdebts._session_id("home-sparrow-docs")
    check("in a pilot project the script's filing is charged to the page's keeper, not to the owner", st == 200 and owes(OWNER_ID) == {} and "projects/alpha" in pend and STEW in pend["projects/alpha"] and OWNER_ID not in pend["projects/alpha"], (st, pend))
finally:
    pilot_toml([]); _pdebts._owed_save({})
os.utime(T / "brain/projects/alpha.md", None)

# ---- 3a. the page-debt ledger under concurrent writers
errs = []
def mark(i):
    try: _pdebts._owed_mark("projects/alpha", f"lock-test-{i}", f"s{i}")
    except Exception as e: errs.append(e)
os.utime(T / "brain/projects/alpha.md", (old, old))
ths = [threading.Thread(target=mark, args=(i,)) for i in range(40)]
[t.start() for t in ths]; [t.join() for t in ths]
led = _pdebts._owed_load().get("projects/alpha", {})
check("forty threads charging debts at once lose none and fail none", not errs and all(f"lock-test-{i}" in led for i in range(40)), (errs[:2], len(led)))
check("…and leave no temporary file beside the ledger", not [f for f in os.listdir(_pdebts._owed_path().parent) if f.startswith(".ledger.json.")], os.listdir(_pdebts._owed_path().parent))
_pdebts._owed_save({}); os.utime(T / "brain/projects/alpha.md", None)

# ---- 3b. a request id makes a repeat safe
n1 = len(items())
st, r1 = q(request_id="park-17"); st2, r2 = q(request_id="park-17")
check("two posts with the same request id and sender give one item: the same id twice, the second marked a repeat", st == st2 == 200 and r1["item"] == r2["item"] and r1["repeat"] is False and r2["repeat"] is True and len(items()) == n1 + 1, (r1, r2))
st, r3 = q(request_id="park-17", text="another text altogether, a retry that came back different")
check("…whatever the retry carries: the first item stands, untouched", r3["item"] == r1["item"] and item(r1["item"])["description"] == desc() and len(items()) == n1 + 1, r3)
st, r4 = q(request_id="park-17", sender="other-script")
check("the same request id from another sender is another question", r4["item"] != r1["item"] and r4["repeat"] is False and len(items()) == n1 + 2, (r1, r4))
st, r4b = q(machine="home-other", request_id="park-17")
check("the same request id and sender from another machine is another question (two items)", r4b["item"] not in (r1["item"], r4["item"]) and r4b["repeat"] is False and len(items()) == n1 + 3
      and item(r4b["item"])["filed_by"] == "q-script (a script on home-other)" and item(r4b["item"])["description"] == desc(machine="home-other"), (r4b, len(items()) - n1))
st, r4c = q(machine="home-other", request_id="park-17")
check("…and each machine's repeat is its own item again", r4c["item"] == r4b["item"] and r4c["repeat"] is True and len(items()) == n1 + 3, r4c)
st, r5 = q(request_id="park-18"); st, r6 = q()
check("another request id files a new item each time", len({r1["item"], r5["item"], r6["item"]}) == 3 and len(items()) == n1 + 5 and r6["repeat"] is False, (r5, r6))
check("the triple is kept in the server's request map", G.resolve(create_svc._requests()[f"question\x1f{me}\x1fq-script\x1fpark-17"]) == _model_ids._norm_id(r1["item"]), list(create_svc._requests())[-3:])
st, rg = q(project="gamma", request_id="park-19")
check("a refused call remembers nothing: after the project is fixed the same id files", st == 409 and "park-19" not in " ".join(create_svc._requests()) and q(request_id="park-19")[0] == 200)
# a stale entry: the mapped item is gone -> filed anew, the map follows
gone = _service_store._path(_model_ids._norm_id(r5["item"])); gone.unlink()
n2 = len(items()); st, r7 = q(request_id="park-18")
check("a request id whose item no longer exists files anew (no previous entry), and the map now names the new item", st == 200 and r7["repeat"] is False and r7["item"] != r5["item"] and len(items()) == n2 + 1
      and G.resolve(create_svc._requests()[f"question\x1f{me}\x1fq-script\x1fpark-18"]) == _model_ids._norm_id(r7["item"]), (st, r7))
check("…and the same id again is a repeat of that new item", q(request_id="park-18")[1]["item"] == r7["item"])
# the tool's own request_id, same fix
tk = dict(subject="[home] a tool thing", description="- Goal: A thing\n- It lives here\n- Done when done", project="projects/alpha", owner="home-sparrow-main", request_id="tool-req-1", next="home-sparrow-engineer: carry on")
t1 = _wt_create.stackshot_create(**tk); tg = _model_ids._norm_id(t1.split()[1]); _service_store._path(tg).unlink()
t2 = _wt_create.stackshot_create(**tk)
check("the create tool: a request id whose item is gone creates anew instead of failing", t2.startswith("created ") and _model_ids._norm_id(t2.split()[1]) != tg, t2[:120])
# a tool create's request_id is plain text, so it never matches the key a question is remembered by
def tool_create(rid):
    try: return _wt_create.stackshot_create(**{**tk, "request_id": rid})
    except ToolError as e: return str(e)
n_rid = len(items()); got = tool_create(f"question\x1f{me}\x1fq-script\x1fpark-17")
check("the create tool refuses a request id with a control character", got.startswith("request_id = ") and len(items()) == n_rid, got[:160])
got = tool_create(f"question\x1f{me}\x1fq-script\x1fpark-20"); st, r8 = q(request_id="park-20")
check("…so a question filed after it is its own new item", st == 200 and r8["repeat"] is False and len(items()) == n_rid + 1, (got[:160], r8))
check("…and tab, newline and DEL are refused too", all(tool_create(f"a{c}b").startswith("request_id = ") for c in "\t\n\x7f") and len(items()) == n_rid + 1)
# concurrency: one triple from many threads is one item; different ids from many threads all land in the map
import threading
n3 = len(items()); res = []
ths = [threading.Thread(target=lambda: res.append(q(request_id="race-1"))) for _ in range(8)]
[t.start() for t in ths]; [t.join() for t in ths]
check("eight threads posting one triple at once file one item and all get its id", len(items()) == n3 + 1 and len({r[1]["item"] for r in res}) == 1 and all(r[0] == 200 for r in res) and sum(1 for r in res if not r[1]["repeat"]) == 1, [r for r in res][:3])
errs = []
def remember(i):
    try: create_svc._remember_request(f"map-race-{i}", f"s{9000 + i}")
    except Exception as e: errs.append(e)
ths = [threading.Thread(target=remember, args=(i,)) for i in range(40)]
[t.start() for t in ths]; [t.join() for t in ths]
mp = create_svc._requests()
check("forty threads writing the request map at once lose no entry and fail none", not errs and all(mp.get(f"map-race-{i}") == f"s{9000 + i}" for i in range(40)), (errs[:2], sum(1 for i in range(40) if f"map-race-{i}" in mp)))
check("…and leave no temporary file beside it", not [f for f in os.listdir(create_svc.REQUESTS.parent) if f.startswith(".requests.json.")], os.listdir(create_svc.REQUESTS.parent))

# ---- 4. get answer
import datetime as _dt
def W(ts): return _dt.datetime.fromtimestamp(ts, _wt_text.ZONE).isoformat(timespec="seconds")      # the line's fourth field
def TS(i): return 1_800_000_000 + 100 * i
def put_answers(shown, *answers):
    gid = _model_ids._norm_id(shown); it = _service_store._load(gid)
    it["metadata"]["answers"] = [{"ts": TS(i), "via": "board", **a} for i, a in enumerate(answers)]; writes.save(gid, it)
st, ct, body = client_reads_svc._client_get("answer", {"key": out["item"]})
check("get answer: an empty body before he answers", st == 200 and body == "", (st, body))
put_answers(out["item"], {"kind": "decision", "choice": "Cut", "text": "Yes, cut it.\nTell Pat."})
st, ct, body = client_reads_svc._client_get("answer", {"key": out["item"]})
check("get answer: the kind (decision), the option's label, his text and when, tab-separated on one line", st == 200 and body == f"decision\tCut\tYes, cut it. / Tell Pat.\t{W(TS(0))}\n", (st, body))
put_answers(out["item"], {"kind": "decision", "choice": "Keep", "text": ""}, {"kind": "comment", "text": "wait, make that\ttwo."})
st, ct, body = client_reads_svc._client_get("answer", {"key": out["item"]})
check("get answer: a decision followed by a later comment returns the decision (the comment does not hide it)", body == f"decision\tKeep\t\t{W(TS(0))}\n", repr(body))
put_answers(out["item"], {"kind": "comment", "text": "first thought\tone"}, {"kind": "comment", "text": "wait, make that\ttwo."})
check("get answer: comments alone return the newest comment (kind comment, no label, a tab in the text a space)", client_reads_svc._client_get("answer", {"key": out["item"]})[2] == f"comment\t\twait, make that two.\t{W(TS(1))}\n", client_reads_svc._client_get("answer", {"key": out["item"]})[2])
put_answers(out["item"], {"kind": "decision", "choice": "Cut", "text": "early"}, {"kind": "comment", "text": "hm"}, {"kind": "decision", "choice": "Keep", "text": ""}, {"kind": "comment", "text": "and another"})
check("get answer: the newest of several decisions wins over comments before and after it; a choice with no text", client_reads_svc._client_get("answer", {"key": out["item"]})[2] == f"decision\tKeep\t\t{W(TS(2))}\n", client_reads_svc._client_get("answer", {"key": out["item"]})[2])
put_answers(out["item"], {"kind": "comment", "text": "c"}, {"kind": "decision", "text": "Neither: do the smaller fix."})
check("get answer: a decision in words (no option) after a comment", client_reads_svc._client_get("answer", {"key": out["item"]})[2] == f"decision\t\tNeither: do the smaller fix.\t{W(TS(1))}\n")
put_answers(out["item"], {"kind": "decision", "choice": "Keep", "text": ""})
(T / "store/a/64.json").write_text(json.dumps({"id": "64", "subject": "[home] an old item", "description": "Old. Here. Done.", "status": "open", "metadata": {"owner": "home-sparrow-main", "project": "projects/alpha",
      "answers": [{"ts": 1.0, "kind": "decision", "choice": "Go", "text": "ok", "via": "board"}]}}))
for form in ("a64", "A64"):
    check(f"get answer: an older item's id ({form}) is read as the tools read it", client_reads_svc._client_get("answer", {"key": form}) == (200, "text/plain; charset=utf-8", f"decision\tGo\tok\t{W(1.0)}\n"), client_reads_svc._client_get("answer", {"key": form}))
sid_new = _model_ids._norm_id(out["item"])
check("get answer: the store form of a new item's id (s<n>) works as well as the form shown", client_reads_svc._client_get("answer", {"key": sid_new})[2] == client_reads_svc._client_get("answer", {"key": out["item"]})[2], sid_new)
st, ct, body = client_reads_svc._client_get("answer", {"key": f"board#{BID_A}"}); check("get answer: an item that does not exist is 404", st == 404, (st, body))
st, ct, body = client_reads_svc._client_get("answer", {"key": "nonsense"}); check("get answer: a malformed id is 404", st == 404, (st, body))
st, ct, body = client_reads_svc._client_get("answer", {}); check("get answer: no key is 400", st == 400, (st, body))

# ---- 5. over HTTP and through client.py
app = server.mcp.http_app()
with TestClient(app) as c:
    r = c.post("/client/question", json={"project": "alpha", "ask": ASK, "text": BODY}); check("http: question without a token -> 401", r.status_code == 401, r.status_code)
    r = c.get("/client/answer", params={"key": out["item"]}); check("http: answer without a token -> 401", r.status_code == 401, r.status_code)
    r = c.post("/client/question", json={"project": "alpha", "ask": ASK, "text": BODY, "sender": "http-script", "options": OPTS, "subject": SUBJ, "request_id": "http-1"}, headers=H)
    check("http: question with a machine token -> 200 and the item", r.status_code == 200 and r.json()["owner"] == "home-sparrow-main" and r.headers["cache-control"] == "no-store", r.text)
    r = c.post("/client/question", json={"project": "alpha", "ask": "no", "text": BODY, "subject": SUBJ, "request_id": "http-2"}, headers=H); check("http: a refusal is 400 with the tool's text", r.status_code == 400 and r.json()["error"].startswith("Refused: ask must read"), r.text)
    r = c.post("/client/question", json={"project": "gamma", "ask": ASK, "text": BODY, "subject": SUBJ, "request_id": "http-2"}, headers=H); check("http: no front agent is 409", r.status_code == 409, r.text)
    r = c.get("/client/answer", params={"key": out["item"]}, headers=H); check("http: answer -> 200 and the line", r.status_code == 200 and r.text == f"decision\tKeep\t\t{W(TS(0))}\n" and r.headers["cache-control"] == "no-store", (r.status_code, r.text))
    import urllib.request, urllib.error
    class _Resp:
        def __init__(s, r): s.status = r.status_code; s._b = r.content
        def read(s): return s._b
        def __enter__(s): return s
        def __exit__(s, *a): return False
    down = {"on": False}
    def fake_urlopen(req, timeout=0):
        if down["on"]: raise urllib.error.URLError("connection refused")
        path = req.full_url.replace(client.server_url(), "")
        r = c.post(path, content=req.data, headers=dict(req.header_items())) if req.get_method() == "POST" else c.get(path, headers=dict(req.header_items()))
        if r.status_code >= 400: raise urllib.error.HTTPError(req.full_url, r.status_code, "x", {}, io.BytesIO(r.content))
        return _Resp(r)
    client.urllib.request.urlopen = fake_urlopen
    def run(*argv, stdin="", norid=False):
        if argv[:2] == ("post", "question") and not norid and "--request-id" not in argv: argv = (*argv, "--request-id", f"cli-{next(RIDS)}")
        so, se = io.StringIO(), io.StringIO(); old = sys.stdin; sys.stdin = io.StringIO(stdin)
        try:
            with contextlib.redirect_stdout(so), contextlib.redirect_stderr(se): rc = client.main(["client.py", *argv])
        finally: sys.stdin = old
        return rc, so.getvalue(), se.getvalue()
    # an earlier scenario's one-shot push threads (a hand-off's push result) may still be finishing: they print to the process's stderr, which run() swaps for its own,
    # so one that lands inside the call below is counted as the call's stderr (main's measured run 9000021: "handoff: the item push result not recorded"). Let them end first.
    for _t in threading.enumerate():
        if _t is not threading.current_thread() and _t.daemon: _t.join(timeout=3)
    before = len(items())
    rc, o, e = run("post", "question", "--project", "alpha", "--ask", ASK, "--option", "Cut=Cut the retry to three and go on.", "--option", "Keep=Keep five retries and wait.",
                   "--recommended", "cut", "--sender", "cli-script", "--subject", "[home] Cut the nightly retry?", stdin=BODY)
    gid_cli = o.strip()
    check("client.py post question: exactly the item id on stdout, nothing on stderr, exit 0", rc == 0 and re.fullmatch(r"\S+", o.rstrip("\n")) and o.endswith("\n") and o.count("\n") == 1 and e == "" and len(items()) == before + 1, (rc, o, e))
    it = item(gid_cli); m = it["metadata"]
    check("…the item has the options (the recommended one by label, any case), the ask, the owner, the subject, the description, the creator", it["status"] == "open" and m["needs"] == ["decision"] and m["options"] == OPTS and m["ask"] == ASK
          and _fleet_sessions_registry._session_label(m["owner"]) == "home-sparrow-main" and it["subject"] == "[home] Cut the nightly retry?" and it["description"] == desc("cli-script") and it["filed_by"] == f"cli-script (a script on {me})", (it, m))
    rc, o, e = run("get", "answer", gid_cli); check("client.py get answer: nothing printed before he answers, exit 0", rc == 0 and o == "" and e == "", (rc, o, e))
    put_answers(gid_cli, {"kind": "decision", "choice": "Cut", "text": "Do it."})
    rc, o, e = run("get", "answer", gid_cli); check("client.py get answer: the line after he answers, exit 0", rc == 0 and o == f"decision\tCut\tDo it.\t{W(TS(0))}\n" and e == "", (rc, o, e))
    put_answers(gid_cli, {"kind": "decision", "choice": "Cut", "text": "Do it."}, {"kind": "comment", "text": "Actually, wait."})
    rc, o, e = run("get", "answer", gid_cli); check("client.py get answer: a decision then a later comment prints the decision", rc == 0 and o == f"decision\tCut\tDo it.\t{W(TS(0))}\n", (rc, o, e))
    put_answers(gid_cli, {"kind": "comment", "text": "Actually, wait."})
    rc, o, e = run("get", "answer", gid_cli); check("client.py get answer: comments alone, the newest comment", rc == 0 and o == f"comment\t\tActually, wait.\t{W(TS(0))}\n", (rc, o, e))
    rc, o, e = run("get", "answer", f"board#{BID_A}"); check("client.py get answer: an unknown item is exit 1, the reason on stderr, nothing on stdout", rc == 1 and o == "" and "[404]" in e, (rc, o, e))
    rc, o, e = run("get", "answer"); check("client.py get answer with no id: usage, exit 1", rc == 1 and o == "" and "usage: client.py get answer" in e, (rc, o, e))
    before = len(items())
    rc, o, e = run("post", "question", "--project", "alpha", "--ask", "please decide", "--subject", SUBJ, stdin=BODY)
    check("client.py post question, a bad ask: the tool's text on stderr, nothing on stdout, exit 1, nothing filed", rc == 1 and o == "" and "[400]" in e and "Refused: ask must read" in e and len(items()) == before, (rc, o, e))
    rc, o, e = run("post", "question", "--project", "alpha", "--ask", ASK, "--option", "Cut=go", "--option", "Keep=stay", "--subject", SUBJ, stdin=BODY)
    check("client.py post question, options and no --recommended: the tool's refusal, exit 1", rc == 1 and o == "" and "exactly one option is recommended" in e and len(items()) == before, (rc, o, e))
    rc, o, e = run("post", "question", "--project", "gamma", "--ask", ASK, "--subject", SUBJ, stdin=BODY)
    check("client.py post question, a project with no front agent: exit 1 and the reason on stderr", rc == 1 and o == "" and "[409]" in e and "no front agent is listed and no lead is known" in e, (rc, o, e))
    before = len(items())
    rc, o, e = run("post", "question", "--project", "alpha", "--ask", ASK, "--subject", SUBJ, stdin=long)
    check("client.py post question, a text over the line limit: refused (exit 1), the reason on stderr, nothing on stdout, nothing filed, never cut", rc == 1 and o == "" and "[400]" in e and "at most 7" in e and len(items()) == before, (rc, o, e))
    rc, o, e = run("post", "question", "--project", "alpha", "--ask", ASK, "--subject", SUBJ, stdin="x" * 8001)
    check("client.py post question, a text over 8000 characters: refused the same way", rc == 1 and o == "" and "at most 8000" in e and len(items()) == before, (rc, o, e))
    rc, o, e = run("post", "question", "--project", "alpha", "--ask", ASK, "--subject", SUBJ, stdin=BODY, norid=True)
    check("client.py post question with no --request-id: usage, exit 1, nothing on stdout, nothing filed", rc == 1 and o == "" and "usage: client.py post question" in e and "--request-id" in e and len(items()) == before, (rc, o, e))
    before = len(items())
    rc, o, e = run("post", "question", "--project", "alpha", "--ask", ASK, stdin=BODY)
    check("client.py post question with no --subject: exit 1, the reason says so, nothing on stdout, nothing filed", rc == 1 and o == "" and "[400]" in e and "subject is required" in e and "prefix" not in e and len(items()) == before, (rc, o, e))
    rc, o, e = run("post", "question", "--project", "alpha", "--ask", ASK, "--subject", "no prefix here", "--request-id", "cli-notag", stdin=BODY)
    check("client.py post question with a subject with no tag: filed, exit 0", rc == 0 and len(items()) == before + 1, (rc, o, e, len(items()), before))
    before = len(items())
    rc, o, e = run("post", "question", "--project", "alpha", "--ask", ASK, "--subject", SUBJ, "--request-id", "cli-1", "--sender", "cli-script", stdin=BODY)
    rc2, o2, e2 = run("post", "question", "--project", "alpha", "--ask", ASK, "--subject", SUBJ, "--request-id", "cli-1", "--sender", "cli-script", stdin=BODY)
    check("client.py post question --request-id: the same call twice prints the same id twice, exit 0, one item filed", rc == rc2 == 0 and o == o2 and re.fullmatch(r"\S+\n", o) and e == e2 == "" and len(items()) == before + 1, (rc, o, e, rc2, o2, e2))
    before = n_before = len(items())
    for name, argv, text in (("no --project", ["--ask", ASK], BODY), ("no --ask", ["--project", "alpha"], BODY), ("an empty text", ["--project", "alpha", "--ask", ASK, "--subject", SUBJ], "  \n"),
                             ("an --option with no =", ["--project", "alpha", "--ask", ASK, "--option", "Cut"], BODY), ("an --option with an empty line", ["--project", "alpha", "--ask", ASK, "--option", "Cut="], BODY),
                             ("--recommended naming no option", ["--project", "alpha", "--ask", ASK, "--option", "Cut=go", "--option", "Keep=stay", "--recommended", "Zip"], BODY),
                             ("--recommended with no options", ["--project", "alpha", "--ask", ASK, "--recommended", "Cut"], BODY),
                             ("a flag with no value", ["--project", "alpha", "--ask"], BODY), ("a stray word", ["--project", "alpha", "--ask", ASK, "stray"], BODY), ("--request-id with no value", ["--project", "alpha", "--ask", ASK, "--request-id"], BODY)):
        rc, o, e = run("post", "question", *argv, stdin=text, norid=argv[-1] in ("--ask", "--request-id"))
        check(f"client.py post question misuse, {name}: usage on stderr, nothing on stdout, exit 1", rc == 1 and o == "" and any(w in e for w in ("usage: client.py post question", "needs a value", "text is empty")), (rc, o, e))
    check("…and none of them filed an item", len(items()) == n_before, (len(items()), n_before))
    # no token, and a server that does not answer
    tokfile = pathlib.Path(client.TOKEN); hold = tokfile.with_suffix(".held"); tokfile.rename(hold)
    try:
        rc, o, e = run("post", "question", "--project", "alpha", "--ask", ASK, "--subject", SUBJ, stdin=BODY)
        check("client.py post question with no token on the machine: exit 1, the reason on stderr, nothing on stdout, nothing filed", rc == 1 and o == "" and "no token on this machine" in e and len(items()) == n_before, (rc, o, e))
        rc, o, e = run("get", "answer", gid_cli)
        check("client.py get answer with no token: exit 1, the reason on stderr", rc == 1 and o == "" and "no token on this machine" in e, (rc, o, e))
    finally: hold.rename(tokfile)
    down["on"] = True
    rc, o, e = run("post", "question", "--project", "alpha", "--ask", ASK, "--subject", SUBJ, stdin=BODY)
    check("client.py post question with the server not reached: exit 1, [0] and the reason on stderr, nothing on stdout", rc == 1 and o == "" and "[0]" in e and "URLError" in e, (rc, o, e))
    rc, o, e = run("get", "answer", gid_cli)
    check("client.py get answer with the server not reached: exit 1", rc == 1 and o == "" and "[0]" in e, (rc, o, e))
    down["on"] = False
    rc, o, e = run("get", "answer", gid_cli); check("…and the same call works again when the server does", rc == 0 and o == f"comment\t\tActually, wait.\t{W(TS(0))}\n", (rc, o, e))

    # ---- 5a. post question-close: the script retires the question it filed, found by (machine, sender, request id)
    from stackshot.service import answer as _answer_svc
    from stackshot.service import update as _update_svc
    def file_q(sender, rid, **kw):
        rc, o, e = run("post", "question", "--project", "alpha", "--ask", ASK, "--option", "Cut=Cut the retry to three and go on.", "--option", "Keep=Keep five retries and wait.",
                       "--recommended", "cut", "--sender", sender, "--request-id", rid, "--subject", SUBJ, stdin=BODY)
        assert rc == 0, (rc, o, e); return o.strip()
    def qclose(*argv): return run("post", "question-close", *argv)
    def snap(shown): it_ = item(shown); return (it_["status"], it_["metadata"].get("outcome"), it_["metadata"].get("reason"), it_["metadata"].get("needs"), it_["metadata"].get("ask"), it_["updated"])
    gq = file_q("qc-script", "qc-answered")
    check("question-close: a fresh question is open with its decision need and ask", item(gq)["status"] == "open" and item(gq)["metadata"]["needs"] == ["decision"] and item(gq)["metadata"]["ask"] == ASK, snap(gq))
    check("question-close: he answers it (the answer lands on the item)", _answer_svc._answer(_model_ids._norm_id(gq), "Cut", "Yes, cut it.", "answer") in ("decision", "done"), snap(gq))
    rc, o, e = qclose("--request-id", "qc-answered", "--sender", "qc-script", "--reason", "answered and applied")
    done = item(gq)
    check("question-close after the answer: prints \"<item> closed\", exit 0, nothing on stderr", rc == 0 and o == f"{gq} closed\n" and e == "", (rc, o, e))
    check("…the item is completed as done with the reason recorded, and its ask and decision need are gone", done["status"] == "completed" and done["metadata"].get("outcome") == "done" and done["metadata"].get("reason") == "answered and applied"
          and "decision" not in (done["metadata"].get("needs") or []) and not done["metadata"].get("ask") and not done["metadata"].get("options"), snap(gq))
    check("…the close says who closed it (sender and machine)", "qc-script" in done.get("outcome_text", "") + done.get("description", "") and me in done.get("outcome_text", "") + done.get("description", ""), (done.get("outcome_text"), done.get("description")))
    before_repeat = snap(gq)
    rc, o, e = qclose("--request-id", "qc-answered", "--sender", "qc-script", "--reason", "a second reason")
    check("question-close repeated: \"<item> already closed\", exit 0, the item untouched", rc == 0 and o == f"{gq} already closed\n" and e == "" and snap(gq) == before_repeat, (rc, o, e, snap(gq), before_repeat))

    gm = file_q("qc-script", "qc-moot")
    rc, o, e = qclose("--request-id", "qc-moot", "--sender", "qc-script", "--reason", "moot: the run was cancelled")
    mt_ = item(gm)
    check("question-close with a reason that starts with moot: closed as dropped, the reason recorded", rc == 0 and o == f"{gm} closed\n" and mt_["status"] == "completed" and mt_["metadata"].get("outcome") == "dropped" and mt_["metadata"].get("reason") == "moot: the run was cancelled"
          and not mt_["metadata"].get("ask") and "decision" not in (mt_["metadata"].get("needs") or []), (rc, o, e, snap(gm)))
    gn = file_q("qc-script", "qc-noreason")
    rc, o, e = qclose("--request-id", "qc-noreason", "--sender", "qc-script")
    check("question-close with no reason: closed as done with a default reason", rc == 0 and o == f"{gn} closed\n" and item(gn)["metadata"].get("outcome") == "done" and item(gn)["metadata"].get("reason"), (rc, o, e, snap(gn)))
    gc = file_q("client.py", "qc-default-sender")
    rc, o, e = qclose("--request-id", "qc-default-sender")
    check("question-close with no --sender: the filing's default sender (client.py) is the key", rc == 0 and o == f"{gc} closed\n" and item(gc)["status"] == "completed", (rc, o, e))

    rc, o, e = qclose("--request-id", "qc-never-filed", "--sender", "qc-script")
    check("question-close with a triple that filed nothing: \"no question for that token; nothing closed\", exit 0, no item changed", rc == 0 and o == "no question for that token; nothing closed\n" and e == "", (rc, o, e))

    go = file_q("qc-owner-a", "qc-shared-token"); gp = file_q("qc-owner-b", "qc-shared-token")
    rc, o, e = qclose("--request-id", "qc-shared-token", "--sender", "qc-intruder", "--reason", "mine now")
    check("question-close by a different sender: nothing closed, said as for an unknown token", rc == 0 and o == "no question for that token; nothing closed\n" and snap(go)[0] == "open" and snap(gp)[0] == "open", (rc, o, e, snap(go), snap(gp)))
    rc, o, e = qclose("--request-id", "qc-shared-token", "--reason", "no sender at all")
    check("…a close with no sender cannot take a sender's question either", o == "no question for that token; nothing closed\n" and snap(go)[0] == "open" and snap(gp)[0] == "open", (rc, o, e))
    st_, out_ = _rt_client._client_post("some-other-machine", "question-close", {"request_id": "qc-shared-token", "sender": "qc-owner-a"})
    check("…nor can another machine with the same sender and token", st_ == 200 and out_["closed"] is False and out_["item"] == "" and snap(go)[0] == "open", (st_, out_))
    rc, o, e = qclose("--request-id", "qc-shared-token", "--sender", "qc-owner-b", "--reason", "b is done")
    check("…and each sender closes its own question and only that one", o == f"{gp} closed\n" and snap(gp)[0] == "completed" and snap(go)[0] == "open", (rc, o, snap(go), snap(gp)))
    st_, out_ = _rt_client._client_post(me, "question-close", {"request_id": "qc-shared-token", "sender": "qc-owner-a", "reason": "a is done"})
    check("…the first sender's question closes on its own call", st_ == 200 and out_["closed"] is True and snap(go)[0] == "completed" and item(go)["metadata"].get("reason") == "a is done", (st_, out_, snap(go)))

    gd = file_q("qc-script", "qc-by-someone")
    _update_svc.complete_item(gd, outcome="done", reason="settled in the thread", outcome_text="- settled in the thread", sender="home-sparrow-main")
    settled = snap(gd)
    rc, o, e = qclose("--request-id", "qc-by-someone", "--sender", "qc-script", "--reason", "moot: too late")
    check("question-close on an item someone else completed: \"<item> already closed\", exit 0, their outcome and reason are kept", rc == 0 and o == f"{gd} already closed\n" and settled[0] == "completed" and snap(gd) == settled and settled[1] == "done" and settled[2] == "settled in the thread", (rc, o, e, settled, snap(gd)))
    gr = file_q("qc-script", "qc-removed")
    _service_store._path(_model_ids._norm_id(gr)).unlink()
    rc, o, e = qclose("--request-id", "qc-removed", "--sender", "qc-script")
    check("question-close on an item that was removed: \"<item> already closed\", exit 0", rc == 0 and o == f"{gr} already closed\n" and e == "", (rc, o, e))

    gl = file_q("qc-script", "qc-long")
    rc, o, e = qclose("--request-id", "qc-long", "--sender", "qc-script", "--reason", "r" * 5000)
    check("question-close with a reason over the close reason cap: exit 1, the cap on stderr, nothing on stdout, the item still open", rc == 1 and o == "" and "reason_max" in e and snap(gl)[0] == "open", (rc, o, e))
    rc, o, e = qclose("--sender", "qc-script", "--reason", "x")
    check("question-close with no --request-id: usage on stderr, exit 1", rc == 1 and o == "" and "usage: client.py post question-close" in e, (rc, o, e))
    rc, o, e = qclose("--request-id")
    check("question-close with a flag and no value: exit 1", rc == 1 and o == "" and "needs a value" in e, (rc, o, e))
    st_, out_ = _rt_client._client_post(me, "question-close", {"sender": "qc-script"})
    check("question-close: the route refuses a missing request_id with a 400", st_ == 400 and "request_id is required" in out_["error"], (st_, out_))
    down["on"] = True
    rc, o, e = qclose("--request-id", "qc-long", "--sender", "qc-script")
    down["on"] = False
    check("question-close with the server not reached: exit 1, [0] on stderr, nothing on stdout", rc == 1 and o == "" and "[0]" in e and snap(gl)[0] == "open", (rc, o, e))
    rc, o, e = qclose("--request-id", "qc-long", "--sender", "qc-script", "--reason", "finished")
    check("…and the same call closes it when the server answers", rc == 0 and o == f"{gl} closed\n" and snap(gl)[0] == "completed", (rc, o, e))

    # a question handed to a session that has its own open step: the close is refused while that step is open, and goes through once it is done
    gs = file_q("qc-script", "qc-owed-step")
    check("question-close, a handed-over question: he answers it first", _answer_svc._answer(_model_ids._norm_id(gs), "Cut", "Yes, cut it.", "answer") in ("decision", "done"), snap(gs))
    def set_step(shown, status):      # the step is a line of the item's next written by the other session (open), or that line ticked (done)
        from stackshot.model import nextlines as _nl
        from stackshot.core import store as _cs
        # the answer's push thread reads this item when it records its result: write as the server does (the item lock, then the file replaced whole), so it never reads a half-written file
        with writes.ITEM_LOCK:
            p_ = _service_store._path(_model_ids._norm_id(shown)); it_ = json.loads(p_.read_text(encoding="utf-8")); meta_ = it_["metadata"]; line_ = "home-sparrow-engineer: apply the cut"
            if status == "open": _nl.set_rows(meta_, [(line_, "home-sparrow-engineer")]); meta_["steps"] = [{"text": line_, "status": "open", "by": "", "at": 0}]
            else: _nl.set_rows(meta_, []); meta_["steps"] = [{"text": line_, "status": "done", "by": "home-sparrow-engineer", "at": 1}]
            _cs._write_item(p_, it_)
    set_step(gs, "open")
    before_refused = snap(gs)
    rc, o, e = qclose("--request-id", "qc-owed-step", "--sender", "qc-script", "--reason", "answered and applied")
    check("question-close while another session owes a step: exit 1, nothing on stdout, the refusal on stderr names that step and its session", rc == 1 and o == "" and "[400]" in e and "Refused" in e
          and "apply the cut" in e and "owed by home-sparrow-engineer" in e and "already closed" not in e, (rc, o, e))
    check("…and the item is still open, untouched", snap(gs) == before_refused and snap(gs)[0] == "open", (snap(gs), before_refused))
    set_step(gs, "done")
    rc, o, e = qclose("--request-id", "qc-owed-step", "--sender", "qc-script", "--reason", "answered and applied")
    check("…and once that step is done, the same call closes it: \"<item> closed\", exit 0", rc == 0 and o == f"{gs} closed\n" and e == "" and snap(gs)[0] == "completed", (rc, o, e, snap(gs)))

# ---- 5b. provenance: Oliver sees who filed it, on the item page and in the issue body (the mirror on)
from stackshot.web.ui import render as ui_render
from stackshot.github import ghsync as G
st, pv = q(sender="nightly-job")
LINE = f"Filed by nightly-job (a script on {me})"
check("the item page shows the line that says who filed it", LINE in ui_render.Board(str(T / "store")).item_html(_model_ids._norm_id(pv["item"])), pv)
check("…and the description ends with it, as a bullet", item(pv["item"])["description"].splitlines()[-1] == "- " + LINE, item(pv["item"])["description"])
def write_toml(sync):
    t = (T / "stackshot.toml").read_text(encoding="utf-8"); t, n = re.subn(r'(?m)^sync = (true|false)', f'sync = {"true" if sync else "false"}', t); assert n == 1
    (T / "stackshot.toml").write_text(t, encoding="utf-8"); _cfg.reload()
write_toml(True)
try:
    check("fixture: the mirror is on", G.enabled())
    before_jobs = set(p_.name for p_ in G.pending())
    st, pm = q(sender="nightly-job")
    new_jobs = [p_ for p_ in G.pending() if p_.name not in before_jobs]
    gid_pm = _model_ids._norm_id(pm["item"])
    check("with the mirror on, filing a question queues one job for the new issue and it is the script's item", st == 200 and len(new_jobs) == 1 and json.loads(new_jobs[0].read_text(encoding="utf-8"))["gid"] == gid_pm, (st, [p_.name for p_ in new_jobs]))
    body_md = G.body_of(gid_pm, _service_store._load(gid_pm))
    check("…the GitHub issue body carries the same line (the description is in it) and no Ask or Options section", LINE in body_md and "### Ask" not in body_md and "### Options" not in body_md, body_md[:400])
    check("…the item records the script as its creator (filed_by), the issue comment is not claimed", item(pm["item"])["filed_by"] == f"nightly-job (a script on {me})")
finally: write_toml(False)

# ---- 6. the docs
help_text = client.__doc__
check("the client help and the contract document post question-close", "client.py post question-close --request-id <token>" in help_text and "nothing closed" in help_text
      and "post question-close" in (pathlib.Path(STACK) / "docs" / "client-contract.md").read_text(encoding="utf-8") and "question-close" in _rt_client._client_post(me, "nope", {})[1]["error"])
check("the client help documents both verbs, the stable answer line and the fresh-item-per-question rule", "client.py post question" in help_text and "client.py get answer" in help_text
      and "TAB" in help_text and "a fresh item for each question" in help_text and "answer <<board name>#N>" in help_text
      and "A caller resumes only on a line\n                                whose kind is decision" in help_text and "his newest decision on the item" in help_text and "<when>" in help_text and "503" in help_text and "--request-id is required" in help_text and "Filed by <label>" in help_text and "clipped as it reads" in help_text)
import _docs
readme = _docs.page("client-contract")
check("the docs' client contract documents POST /client/question and GET /client/answer", "POST /client/question" in readme and "GET /client/answer" in readme and "fresh item per question" in readme
      and "A caller resumes only on `decision`" in readme and "**the fleet tool passes one per parked question**" in readme and "Filed by <sender> (a script on" in readme and "GitHub issue comment" not in readme and "the keeper is the owner itself" in readme and "never reads the project record" in readme and "newest `decision`" in readme)
check("the pilot_charge docstring says a script's filing is never charged to the owner, the keeper being the owner included", "the owner itself" in telling.pilot_charge.__doc__)
check("the 404 lists of the client API name the new entries", "question" in _rt_client._client_post(me, "nope", {})[1]["error"] and "answer?key=" in client_reads_svc._client_get("nope", {})[2])

# ---- a script's subject is said short within the subject limit (whole clauses, no cut mark), never refused (a script's item must not be lost on a 400)
LONG_SUBJ = "[home] " + " ".join(f"Cut the retry of step {i}?" for i in range(1, 8))       # about 170 characters
check("fixture: the long subject is over 150 characters", len(LONG_SUBJ) > 150, len(LONG_SUBJ))
st, outc = q(subject=LONG_SUBJ[:150])
cut = item(outc["item"])["subject"] if st == 200 else ""
check("post question with a 150-character subject files the item, its subject at most 80 characters, its tag and the first whole clauses kept, with no cut mark",
      st == 200 and len(cut) <= 80 and cut.startswith("[home] Cut the retry of step 1?") and cut.endswith("?") and "…" not in cut and "..." not in cut and len(cut) > 40, (st, outc, cut))
st, outd = q(subject="[home] " + "s" * 73)
check("…a subject of exactly 80 characters is kept as it is", st == 200 and item(outd["item"])["subject"] == "[home] " + "s" * 73, (st, outd))
(T / "store/g").mkdir(exist_ok=True)
(T / "store/g/9172.json").write_text(json.dumps({"id": "9172", "subject": "[home] a target", "description": "- x", "status": "open", "updated": time.time(), "state_updated": time.time(), "confirmed": time.time(), "metadata": {"owner": "home-sparrow-main", "project": "projects/alpha"}}))
GSUBJ = "[home] " + " ".join(["Decide g9172"] * 14)           # 7 + 14 * 12 + 13 = 188 characters; expanded (g9172 to) longer still
st, oute = q(subject=GSUBJ)
cut_g = item(oute["item"])["subject"] if st == 200 else ""
check("…ids are expanded before the cut: the subject is at most 80 characters and carries board#<a>, never a bare g9172", st == 200 and len(cut_g) <= 80 and f"board#{BID_B}" in cut_g and "g9172" not in cut_g.replace(f"board#{BID_B}", ""), (st, oute, cut_g))
(T / "store/g/9172.json").unlink()
(T / "store/g").rmdir()

# ---- 9. a board of several members: the decision is a member's, so the filing names one (the first, or the one the ask's Decide part names)
from stackshot.core import members as _members, config as _config
import _door
_cfg_one = _config.CFG["members"]      # members are restart-only, so the running config is patched, not the file
try:
    _config.CFG["members"] = [*_cfg_one, {"name": "Pat", "emails": ["pat@example.com"]}]
    _first = _members.first().name
    check("the board now has several members", len(_members.members()) > 1, [m.name for m in _members.members()])
    st, mo = q(request_id="many-front"); mm = item(mo["item"])["metadata"] if st == 200 else {}
    check("several members, a front agent: the question files (200), the decision is the first member's, and it goes on to the front agent", st == 200 and mm.get("mover") == _first and mm.get("then") == "home-sparrow-main" and "decision" in (mm.get("needs") or []), (st, mo, mm))
    st, mo = q(request_id="many-dry", test=True)
    check("several members, a dry run (test=True): files nothing real but is not refused for naming no member", st == 200, (st, mo))
    st, mo = q(project="solo", request_id="many-lead"); mm = item(mo["item"])["metadata"] if st == 200 else {}
    check("several members, a lead only: files (200), mover is the first member, then the lead", st == 200 and mm.get("mover") == _first and mm.get("then") == LEAD, (st, mo, mm))
    st, mo = q(request_id="many-named", ask=ASK.replace("Decide: ", "Decide: Pat to pick whether to ", 1).replace("whether to cut", "cut")); mm = item(mo["item"])["metadata"] if st == 200 else {}
    check("several members, the ask's Decide part names Pat: the decision is Pat's", st == 200 and mm.get("mover") == "Pat", (st, mo, mm))
finally:
    _config.CFG["members"] = _cfg_one
check("back on one member", len(_members.members()) == 1, [m.name for m in _members.members()])
st, mo = q(request_id="one-front"); mm = item(mo["item"])["metadata"] if st == 200 else {}
check("one member: the question files as it did, the mover is not set by the filing", st == 200 and not mm.get("mover") and mm.get("then") == "home-sparrow-main", (st, mo, mm))

if fails:
    print(f"\n{len(fails)} of {len(ran)} checks FAILED"); sys.exit(1)
print(f"ok: {len(ran)} checks"); sys.exit(0)
