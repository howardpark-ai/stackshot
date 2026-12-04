"""Scenario test for the timeline line of the person's answer (service/answer_timeline.py): fixture data, a fake page store, no live store, no brain, no network.

The server writes ONE timeline line on the item's project page for a decision answered on the board: with the id and the board's name on a page of the default brain, in plain words (no id, no link) on a page of a second
brain, never on a page of a brain marked shared unless `[answer_timeline] second_brain` is on, and then only through the one named exception (BrainIO.add_answer_line).

  1  off by default: an answer writes no line and queues nothing
  2  on: a decision on a test item gives exactly one line on a fake page of the default brain, with the board id and the subject; the same answer again (a re-read, a double click, a restart) adds none
  3  a page of a second brain gets plain words: no item id, no stackshot link, the source `<owner>'s assistant`
  4  a failing write leaves the answer stored; the retry writes the line once, and a later pass writes no second
  5  a write that no retry could land for a day moves to `failed` and the keeper is told once
  6  what does not count: a comment, a question, a bare Done on a step, a mail tick, a note on a step; a test item with no store handed in writes nothing
  7  a shared brain: nothing without `second_brain`; with it, only the plain line, and every other write to a shared brain is still refused

    tests/run-suite answer_timeline  -> exit 0 / 1"""
import json, logging, os, pathlib, re, subprocess, sys, time

SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _scratch, _instance
sys.path.insert(0, STACK)
tmp = _scratch.mkdtemp(prefix="answertl-"); T = pathlib.Path(tmp)


def write_toml():
    toml = _instance.apply(_instance.base_toml())
    toml = toml.replace('session_links = "~/.local/state/salamander/fleet"', 'session_links = ""', 1); assert 'session_links = ""' in toml
    for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"),
                     ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"), ("project_touch", f"{tmp}/touch"), ("rules", f"{tmp}/RULES.md"), ("timezone", "Asia/Seoul")):
        toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
    toml = _instance.set_person(toml)
    toml, n = re.subn(r'(?m)^prefixes = .*$', 'prefixes = ["[work] ", "[home] "]', toml); assert n == 1
    toml += (f'\n[[brains]]\nname = "other"\npath = "{tmp}/brain2"\nhome = "{tmp}/home2"\nslugs = ["projects/beta"]\n'
             f'\n[[brains]]\nname = "sh"\npath = "{tmp}/brain3"\nhome = "{tmp}/home3"\nslugs = ["projects/gamma"]\nshared = true\n')
    (T / "stackshot.toml").write_text(toml, encoding="utf-8")


write_toml()
(T / "RULES.md").write_text("# rules\n\n" + "- a rule the connector serves, long enough to count as a rulebook.\n" * 20, encoding="utf-8")
os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off", STACKSHOT_FLEET_DIR=f"{tmp}/fleet"); os.environ.pop("STACKSHOT_URL", None)
for d in ("store/a", "fleet/a", "state/anchors", "brain/projects", "secrets"): (T / d).mkdir(parents=True)
OWNER_S = "00000000-0000-4000-8000-000000000001"; AGENT = "00000000-0000-4000-8000-000000000002"
now = time.time()
(T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "testbox", "claude": "1.0.0"}))
(T / "fleet/a/sessions.json").write_text(json.dumps({OWNER_S: {"name": "home-here", "machine": "a", "seen": now}, AGENT: {"name": "home-agent", "machine": "a", "seen": now}}))
PAGE = lambda t: {"title": t, "name": t, "org": "home", "tags": [], "type": "project", "session": "home-agent", "agents": {"home-here": "builds it"}, "back_agents": {"home-here": "builds it"}, "status": "active", "board": [], "board_open": 0}
(T / "store/projects.json").write_text(json.dumps({"pages": {f"projects/{n}": PAGE(n) for n in ("alpha", "beta", "gamma")}}))
DESC = "A thing. It lives here. Finished when it works."
ASK = "Decide: whether to ship · Recommend: yes · Stakes: none either way · By: no date"
OPTS = [{"label": "Wait", "line": "Wait for the next release", "recommended": False}, {"label": "Ship", "line": "Ship it now as it is", "recommended": True}]
STEP = "run the one line to reauth the box"


def item(i, project="projects/alpha", status="open", **meta):
    (T / f"store/a/{i}.json").write_text(json.dumps({"id": str(i), "subject": f"[home] item a{i}", "description": DESC, "status": status,
                                                     "updated": now - 3600, "state_updated": now - 3600, "confirmed": now - 3600,
                                                     "metadata": {"owner": OWNER_S, "project": project, "next": "the next step", **meta}}))


for i, kw in ((1, {"test": True}), (2, {}), (3, {"test": True}), (4, {"test": True}), (5, {"test": True}), (6, {"test": True}), (9, {"test": True})):
    item(i, **kw, needs=["decision"], ask=ASK, options=OPTS)
item(3, project="projects/beta", test=True, needs=["decision"], ask=ASK, options=OPTS)
item(14, project="projects/beta", test=True, needs=["decision"], ask=ASK, options=OPTS)
item(4, project="projects/gamma", test=True, needs=["decision"], ask=ASK, options=OPTS)
item(7, test=True, state="your-step", step=STEP, needs=["home-agent"])
item(8, test=True, needs=["home-agent"])
item(10, test=True, needs=["decision"], ask=ASK, options=OPTS)
item(11, test=True, project="projects/gamma", needs=["decision"], ask=ASK, options=OPTS)
(T / "store/next-id").write_text("30"); (T / "store/anchors.json").write_text("{}")
(T / "brain/projects/alpha.md").write_text("---\ntitle: alpha\n---\n\n# alpha\n")
git = lambda *a: subprocess.run(["git", "-C", f"{tmp}/store", "-c", "user.name=t", "-c", "user.email=t@example.invalid", *a], check=True, capture_output=True)
git("init", "-q"); git("add", "-A"); git("commit", "-q", "-m", "fixture")
logging.disable(logging.INFO)
fails = []; ran = []
def check(name, cond, got=None):
    ran.append(name)
    if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:900]}" if got is not None else ""))
def rd(i): return json.loads((T / f"store/a/{i}.json").read_text())

from stackshot.web import server
from stackshot.core import config as _cfg
from stackshot.service import answer as answer_svc
from stackshot.service import answer_timeline as TL
from stackshot.service import telling
from stackshot.github import ghsync as _gh
from stackshot.router import page_debt as pd
from stackshot.web import publish as _web_publish
from stackshot.web.tools import anchors as _wt_anchors, route as _wt_route
_web_publish._publish = _wt_anchors._publish = _wt_route._publish = lambda: None
told = []
telling.tell_woken = lambda gid, owner, note, tag="wake", **kw: told.append((gid, owner, note, tag))
telling.page_keeper = lambda project: "keeper-session"
OWN = _cfg.owner()
TL.SPAWN[0] = lambda fn: fn()          # the first write runs at once, in this thread


class Fake:
    """A page store that records the lines; `fail` makes every write answer with a reason."""
    def __init__(self): self.lines = []; self.fail = ""; self.other = []
    def add_timeline(self, slug, date, summary, detail, source, request_id=""):
        if self.fail: return self.fail
        self.lines.append((slug, date, summary, detail, source, request_id)); return ""
    def put(self, slug, content, rev): self.other.append(("put", slug)); return "ok", ""
    def create(self, slug, content): self.other.append(("create", slug)); return "ok", ""


def state(): return json.loads(TL.state_path().read_text()) if TL.state_path().exists() else {}


fake = Fake()
real_enabled = TL.enabled
# ---- 1. off by default
check("1 the setting is off in the example config and in the code", real_enabled() is False and TL.second_brain() is False and _cfg.get("answer_timeline", "enabled") is False)
TL.IO[0] = fake
check("1 off: a decision answer is recorded and writes no line, queues nothing", answer_svc._answer("a1", "Ship", "go", "answer") == "decision" and fake.lines == [] and not TL.state_path().exists())
# switch it on for the rest (the setting is read at each use; the suite sets what the toml would)
_cfg_get = _cfg.get
def cfg_get(*a, **k):
    if a[:1] == ("answer_timeline",): return {"enabled": ON[0], "second_brain": SECOND[0]}.get(a[1], k.get("default"))
    return _cfg_get(*a, **k)
ON, SECOND = [True], [False]
_cfg.get = cfg_get
check("1 on: the setting reads true", TL.enabled() is True)

# ---- 2. the default brain's style, once only
item(1, test=True, needs=["decision"], ask=ASK, options=OPTS)
check("2 a decision pick with his words on a test item: answered", answer_svc._answer("a1", "Ship", "go ahead, with the long words" + " x" * 200, "answer") == "decision")
rec1 = rd(1)["metadata"]["answers"][-1]
L = fake.lines
check("2 exactly one line, on the item's page", len(L) == 1 and L[0][0] == "projects/alpha", L)
check("2 …with the date (Seoul), the board id, the subject, the option and his words cut at 300", L and re.fullmatch(r"\d{4}-\d\d-\d\d", L[0][1]) and _gh.shown("a1") in L[0][2] and "item a1" in L[0][2] and "Ship — go ahead" in L[0][2]
      and L[0][2].endswith("…") and L[0][4] == "stackshot" and L[0][3] == "", L)
check("2 …and the answer stays stored, the line is in the state's done", rec1["choice"] == "Ship" and len(state()["done"]) == 1 and not state()["queue"], state())
item_now = rd(1); item_now["gid"] = "a1"
TL.note("a1", item_now, rec1, "Ship"); TL.run_due(time.time() + 99999)
check("2 the same answer again (a retry, a re-read, a double click) adds no line", len(fake.lines) == 1, fake.lines)
st0 = json.dumps(state()); TL.run_due(time.time() + 99999)
check("2 a restart (state read afresh) and a pass later write nothing", len(fake.lines) == 1 and json.dumps(state()) == st0)

# ---- 3. a second brain: plain words
check("3 a non-default brain's page gets no line while the second_brain switch is off", answer_svc._answer("a14", "Ship", "x", "answer") == "decision" and not any(x[0] == "projects/beta" for x in fake.lines))
SECOND[0] = True
check("3 a decision on a page of a second brain: answered", answer_svc._answer("a3", "Ship", "yes", "answer") == "decision")
P = [x for x in fake.lines if x[0] == "projects/beta"]
check("3 one line, plain: no id, no link, no board name, the owner's assistant as source", len(P) == 1 and P[0][2] == OWN + " decided: item a3: Ship — yes." and P[0][4] == OWN + "'s assistant"
      and "#" not in P[0][2] and "a3" not in P[0][2].replace("item a3", "") and "http" not in P[0][2] and P[0][3] == "", P)

# ---- 4. a failing write
fake.fail = "the brain is down"
n0 = len(fake.lines)
check("4 a failing write: the answer is stored and returned", answer_svc._answer("a5", "Wait", "", "answer") == "decision" and rd(5)["metadata"]["answers"][-1]["choice"] == "Wait")
q = state()["queue"]
check("4 the line waits in the queue, tried once, no line written", len(q) == 1 and list(q.values())[0]["tries"] == 1 and len(fake.lines) == n0, state())
TL.run_due(time.time() + 10)
check("4 not tried again before the retry time", list(state()["queue"].values())[0]["tries"] == 1)
fake.fail = ""
TL.run_due(time.time() + TL.RETRY_S + 60)
check("4 the retry writes the line once", len(fake.lines) == n0 + 1 and fake.lines[-1][0] == "projects/alpha" and not state()["queue"], fake.lines)
TL.run_due(time.time() + 99999)
check("4 …and no pass after it writes it again", len(fake.lines) == n0 + 1)
check("4 the minute pass is the retry's clock: the answers' tick runs it", answer_svc._answer_tick(time.time()) is not None)

# ---- 5. a day without a write
fake.fail = "still down"
check("5 another failing answer", answer_svc._answer("a6", "Ship", "", "answer") == "decision" and len(state()["queue"]) == 1)
told.clear()
TL.run_due(time.time() + TL.GIVE_UP_S + 1000)
check("5 after a day the keeper is told once, the entry is kept as failed, nothing is dropped silently",
      len(told) == 1 and "could not be written" in told[0][2] and len(state()["failed"]) == 1 and not state()["queue"], (told, state()))
TL.run_due(time.time() + TL.GIVE_UP_S * 3)
check("5 …and not told again", len(told) == 1)
fake.fail = ""

# ---- 6. what does not count
n1 = len(fake.lines)
answer_svc._answer("a7", "", "", "done")                                                       # a bare Done on a step
answer_svc._answer("a8", "", "just a comment", "comment")                                      # a comment
answer_svc._answer("a9", "", "what is the cost?", "answer")                                    # words that are only a question
answer_svc._answer("a10", "", "", "done", via="mail", mail={"step": STEP, "since": 0, "note": "n"})   # a mail tick (dropped)
check("6 a Done, a comment, a question and a mail tick write no line", len(fake.lines) == n1, fake.lines[n1:])
item(15, test=True, state="your-step", step=STEP, needs=["home-agent"])      # a Done with words
item(16, test=True, needs=["home-agent"])                                      # a stale tab's pick: no decision stands
answer_svc._answer("a15", "", "ran it, all done", "done")                      # a Done pressed with words: a note on the step
answer_svc._answer("a16", "Ship", "late pick", "answer")                       # a stale tab's pick: stored as a comment
check("6 a Done with words and a stale tab's pick (stored as a comment) write no line", len(fake.lines) == n1 and not any(k.startswith(("a15:", "a16:")) for k in {**state()["queue"], **state()["done"]}), (fake.lines[n1:], state()))
mem = {"ts": time.time(), "kind": "decision", "choice": "Ship", "via": "board", "by": "Pat"}
check("6 an answer another member gave (its record carries `by`) is not counted, the owner's own is", TL.counts(mem) is False and TL.counts({k: v for k, v in mem.items() if k != "by"}) is True)
item_m = rd(1); item_m["gid"] = "a1"
check("6 …and queues nothing", TL.note("a1", item_m, mem, "Ship") is False and len(fake.lines) == n1)
IO_was = TL.IO[0]; TL.IO[0] = None
item(12, test=True, needs=["decision"], ask=ASK, options=OPTS)
answer_svc._answer("a12", "Ship", "go", "answer")
check("6 a test item with no store handed in queues nothing", not any("a12" in k for k in state().get("queue", {}) | state().get("done", {})), state())
TL.IO[0] = IO_was

# ---- 6b. a corrupt state file is kept aside, never overwritten
item(17, test=True, needs=["decision"], ask=ASK, options=OPTS)
TL.state_path().write_text("{ not json", encoding="utf-8")
check("6 a corrupt state file: a new answer is still written once", answer_svc._answer("a17", "Ship", "ok", "answer") == "decision" and sum(1 for x in fake.lines if "item a17" in x[2]) == 1)
aside = list(TL.state_path().parent.glob("answer_timeline.json.corrupt-*"))
check("6 …the corrupt file is kept aside, and the new state is valid", len(aside) == 1 and aside[0].read_text() == "{ not json" and any(k.startswith("a17:") for k in state()["done"]), (aside, state()))
real_read = pathlib.Path.read_text
def deny(self, *a, **k):
    if self.name == "answer_timeline.json": raise PermissionError("denied")
    return real_read(self, *a, **k)
before = TL.state_path().read_bytes()
item(18, test=True, needs=["decision"], ask=ASK, options=OPTS)
pathlib.Path.read_text = deny
try:
    answer_svc._answer("a18", "Ship", "x", "answer"); TL.run_due(time.time() + 99999)
finally:
    pathlib.Path.read_text = real_read
check("6 a state file that cannot be read is never written over", TL.state_path().read_bytes() == before)

# ---- 7. a shared brain
shared_io = pd.BrainIO(Fake())
shared_io.gb = Fake()
n2 = len(fake.lines)
TL.IO[0] = shared_io
SECOND[0] = False
answer_svc._answer("a4", "Ship", "ok", "answer")
check("7 a shared brain's page, `second_brain` off: nothing is queued or written", shared_io.gb.lines == [] and not any(k.startswith("a4:") for k in {**state()["queue"], **state()["done"]}), state())
SECOND[0] = True
answer_svc._answer("a11", "Ship", "ok then", "answer")
G = shared_io.gb.lines
check("7 `second_brain` on: the plain line is written on the shared page through the exception, and nothing else is", len(G) == 1 and G[0][0] == "projects/gamma" and G[0][2] == OWN + " decided: item a11: Ship — ok then."
      and G[0][4] == OWN + "'s assistant" and "#" not in G[0][2] and G[0][3] == "" and shared_io.gb.other == [], G)
r_tl = shared_io.add_timeline("projects/gamma", "2026-01-01", "x", "", "stackshot", "r1")
r_put = shared_io.put("projects/gamma", "x", "rev"); r_cr = shared_io.create("projects/gamma", "x")
check("7 every other write to the shared brain is still refused: a normal timeline line, a put, a create", "shared" in r_tl and r_put[0] == "refused" and r_cr[0] == "refused" and len(shared_io.gb.lines) == 1 and shared_io.gb.other == [], (r_tl, r_put, r_cr))
shared_io.base = Fake()
check("7 the exception names no default-brain page: it answers by the page's own rule", shared_io.add_answer_line("projects/alpha", "2026-01-01", "x", "s", "r") != "" and shared_io.base.lines == [])
SECOND[0] = False
item(13, project="projects/gamma", test=True, needs=["decision"], ask=ASK, options=OPTS)
check("7 `second_brain` back off: the setting is the only gate (no line on a shared page)", answer_svc._answer("a13", "Ship", "again", "answer") == "decision" and len(shared_io.gb.lines) == 1)

print(("ok" if not fails else "FAILED") + f": answer timeline scenario, {len(ran)} checks" + (f", {len(fails)} failed" if fails else "")); sys.stdout.flush(); os._exit(1 if fails else 0)
