"""Scenario test for stage 2 of the premise-change check (stackshot/service/premise_check.py): LOG ONLY. A close may change the premise of an open step of the owner's without naming it; the check
finds such pairs with a capped model call (here a fake) and records its answer, and sends nothing.

The records below are COPIES OF REAL RECORD SHAPES (subject, description bullets, step text, ask, outcome text of items of a live board) with neutral wording: the shapes and the identifiers they share
are the real ones, the content is not.

  1  one candidate     an open step of the owner's that shares an identifier with the closed item: one call, one log line (ids, shared words, verdict, model), nothing sent, no item changed
  2  named             a closed item that names the candidate (stage 1's case): no call; a pointer-only mention counts as named
  3  at most 3         five candidates: three calls, the three that share most
  4  none shared       a candidate that shares nothing: no call. Items not on the owner's move, a completed item and the closed item itself are no candidates
  5  cap               the 31st call in an hour is `capped`, once per closure; a new hour starts again; the counter file is replaced whole
  6  mode              `off` makes no call and writes nothing; no word but `off` and `log` sends anything; the default is `log`
  7  bad answers       a fake that raises, times out, answers junk or fails: one line each (error, timeout, badjson), never a raise into the close
  8  not waited        the closing write returns while the model call is still blocked; the line comes after
  9  report            tools: premise_check_report counts a fixture log (by day, calls by hour, the `yes` pairs with their reasons), --help works

    tests/run-suite premise_log          → exit 0 / 1"""
import json, logging, os, pathlib, re, subprocess, sys, time

SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _scratch, _instance
tmp = _scratch.mkdtemp(prefix="itemwaits-"); T = pathlib.Path(tmp)
toml = _instance.apply(_instance.base_toml(), keywords=True)
toml = toml.replace('session_links = "~/.local/state/salamander/fleet"', 'session_links = ""', 1); assert 'session_links = ""' in toml
for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"),
                 ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"), ("project_touch", f"{tmp}/touch"), ("rules", f"{tmp}/RULES.md"), ("timezone", "Asia/Dubai")):
    toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
toml, n = re.subn(r'(?m)^prefixes = .*$', 'prefixes = ["[work] ", "[home] "]', toml); assert n == 1
toml, n = re.subn(r'(?m)^transcripts = .*$', f'transcripts = ["{tmp}/no-such-root", "{tmp}/transcripts"]', toml); assert n == 1
toml, n = re.subn(r"(?m)^require_marks = true", "require_marks = false", toml); assert n == 1
(T / "stackshot.toml").write_text(toml, encoding="utf-8")
(T / "RULES.md").write_text("# rules\n\n" + "- a rule the connector serves, long enough to count as a rulebook.\n" * 20, encoding="utf-8")
os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off", STACKSHOT_FLEET_DIR=f"{tmp}/fleet"); os.environ.pop("STACKSHOT_URL", None)
for d in ("store/a", "store/g", "fleet/a", "state/anchor-hub", "brain/projects", "transcripts/-home-x"): (T / d).mkdir(parents=True)
NAMES = ("home-owner", "home-stew", "team-back", "home-front", "home-other", "home-peer", "home-lost", "home-beta-front")
U = {n: f"00000000-0000-4000-8000-00000000000{i}" for i, n in enumerate(NAMES, 1)}
now0 = time.time(); DAY = 86400.0
(T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "testbox", "claude": "1.0.0"}))
(T / "fleet/a/sessions.json").write_text(json.dumps({u: {"name": n, "machine": "a", **({"gone": "2026-01-01T00:00:00Z"} if n == "home-lost" else {})} for n, u in U.items()}))
def proj(session, agents, back):
    return {"title": "x", "name": "x", "org": "home", "tags": [], "type": "project", "session": session, **({"role": "mark"} if session else {}), "status": "active", "board": [], "board_open": 0, "agents": agents, "back_agents": back}
(T / "store/projects.json").write_text(json.dumps({"pages": {
    "projects/alpha": proj("home-front", {"home-front": "the front", "team-back": "the back", "home-other": "the other"}, {"team-back": "the back", "home-other": "the other"})}}))
(T / "brain/projects/alpha.md").write_text("---\ntitle: Alpha\ndisplay-name: home-stew\nkeeper: home-front\nagents:\n  home-front: the front\n  background:\n    team-back: the back\n    home-other: the other\n---\n\n# Alpha\n")
(T / "store/next-id").write_text("900"); (T / "store/anchors.json").write_text("{}")
DESC = "- A thing\n- It lives here\n- Done when done"
NEW = "- The thing works now\n- It lives here\n- Finished when it ships"
def item(i, owner=None, status="open", letter="g", subject=None, desc=None, **meta):
    base = {"owner": owner or U["home-front"], "project": "projects/alpha", "next": "home-front: do the thing"}
    base.update(meta)
    su = now0 - 10 * DAY
    (T / f"store/{letter}/{i}.json").write_text(json.dumps({"id": str(i), "subject": subject or f"[home] item {i}", "description": desc or DESC, "status": status,
                                                              "updated": su, "state_updated": su, "confirmed": su, "metadata": base}))
def rd(i, letter="g"): return json.loads((T / f"store/{letter}/{i}.json").read_text())
def raw(i, letter="g"): return (T / f"store/{letter}/{i}.json").read_text()
fails = []; ran = []
def check(name, cond, got=None):
    ran.append(name)
    if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:1200]}" if got is not None else ""))
sys.path.insert(0, STACK); logging.disable(logging.INFO)
from stackshot.web import server; from stackshot.web.tools import anchors as _wt_anchors; from stackshot.web.tools import route as _wt_route; from stackshot.model import model_guards as mg
from stackshot.web.tools import get as _get_tool
from stackshot.service import update as _update_svc
from stackshot.router import router_live as _router_live
from stackshot.router import routing as _routing
from stackshot.model import model as _model
from stackshot.web import publish as _web_publish
from stackshot.web import page_debts as _web_page_debts
from stackshot.web.tools import complete as _wt_complete
from stackshot.web.tools import create as _wt_create
from stackshot.web.tools import get as _wt_get
from stackshot.web.tools import text as _wt_text
from stackshot.service import telling
_web_publish._publish = _wt_anchors._publish = _wt_route._publish = lambda: None
_web_page_debts._owing_note = lambda debtor: ""
told: list[tuple[str, str, str, str]] = []           # every notice the server sends: (gid(s), recipient, note, tag)
telling.tell_woken = lambda gid, owner, note, tag="wake", result=None: told.append((gid, owner, note, tag))
def close_told(since=0): return [t for t in told[since:] if t[3] == "close"]
OWN = _model.item_person().name
ZONE_HOURS = 4                                  # the instance timezone pinned above (Asia/Dubai, UTC+4, no DST)
FUT = time.strftime("%Y-%m-%d", time.gmtime(now0 + 5 * DAY + ZONE_HOURS * 3600))
FRONT, PEER, OTHER, BACK = U["home-front"], U["home-peer"], U["home-other"], U["team-back"]


from stackshot.github import ghsync as _gh
import contextlib, io
def SH(n): return _gh.shown(f"g{n}")            # an item id as a note shows it, from the item's number
TEXT = "- The thing works now\n- Finished when it ships"
def closes(i, by="home-front", **kw):
    return _wt_complete.stackshot_complete(SH(i), outcome="done", reason=kw.pop("reason", "all shipped"), outcome_text=kw.pop("outcome_text", TEXT), sender=by)
import contextlib, io, datetime as dt, threading
from stackshot.service import premise_check as pc
from stackshot.core import config as _cfg
from stackshot.tools import premise_check_report as pr

# ---- the records: COPIES OF REAL RECORD SHAPES, neutral wording
CLOSED_SUBJECT = "[home] Publish the sync helper as an installable app"
CLOSED_DESC = "- The helper is a script today\n- It needs an installer and a name\n- Done when one command installs it"
CLOSED_OUT = "- The `sync-helper` app now exists and installs with one command\n- Shipped in PR 5120 (tools/sync_helper.py)\n- Finished when it ships"
STEP_A = "Install the `sync-helper` app on the laptop"
DESC_A = "- The app is not built yet\n- Needs the installer first\n- Done when installed"
ASK_B = "Decide: copy the files by hand each week, or wait for `sync-helper` and let it run?"
DESC_B = "- The weekly copy takes 20 minutes\n- A helper may replace it\n- Done when the choice is made"
STEP_C = "Renew the registration of `example-host.com` before the end of the month"

def owner_step(i, step, subject=None, desc=None, **kw):
    item(i, subject=subject or f"[home] Owner step {i}", desc=desc or DESC_A, state="your-step", step=step, next=f"{OWN}: {step}", **kw)
def closed_item(i, **kw): item(i, subject=CLOSED_SUBJECT, desc=CLOSED_DESC, **kw)
def close_it(i, text=CLOSED_OUT, **kw): return closes(i, outcome_text=text, **kw)

calls: list[str] = []
def answer(text, **extra):
    def run(message):
        calls.append(message); return {"status": "ok", "text": text, "cost_usd": 0.002, "duration_s": 0.4, "usage": {}, **extra}
    return run
YES = '{"changes": true, "reason": "The app now exists, so the install step is moot."}'
NO = '{"changes": false, "reason": "Unrelated."}'
def rows(): 
    try: return [json.loads(x) for x in pc.log_path().read_text().splitlines() if x.strip()]
    except OSError: return []
def settle():
    for t in list(pc.THREADS): t.join(20)
def reset(run=None):
    for p in (pc.log_path(), pc.counter_path()):
        try: p.unlink()
        except OSError: pass
    for p in (T / "store/g").glob("*.json"): p.unlink()
    calls.clear(); settle(); pc._run = run or answer(YES); _cfg.CFG.pop("premise_check", None)
def hour(): return int(time.time() // 3600)

try:
    # ---- 1. one candidate, one call, one line
    reset(); closed_item(7001); owner_step(7002, STEP_A); item(7004, needs=[PEER], mover="home-peer", next="home-peer: do it", subject="[home] peer item", desc=DESC_A, state="your-step", step=STEP_A)
    check("0 fixture: an owner step is on the owner's move", telling._hooks().model_of({**rd(7002), "gid": "g7002"}).owner_moves)
    check("0 fixture: a peer's item is not", not telling._hooks().model_of({**rd(7004), "gid": "g7004"}).owner_moves)
    item(7003, subject="[home] Weekly copy", desc=DESC_B, needs=["decision"], ask=ASK_B, next=f"{OWN}: decide")
    check("0 fixture: a decision asked of the owner is on his move", telling._hooks().model_of({**rd(7003), "gid": "g7003"}).owner_moves)
    owner_step(7006, STEP_C, subject="[home] Domain renewal", desc="- The domain lapses soon\n- Renewal is manual\n- Done when renewed")
    item(7005, status="completed", outcome="done", reason="x", subject="[home] a completed one", desc=DESC_B, state="your-step", step=STEP_A)
    before = {i: raw(i) for i in (7002, 7003, 7004, 7005, 7006)}; n0 = len(told)
    close_it(7001); settle()
    got = rows()
    check("1 two candidates share an identifier: two calls, two lines", len(calls) == 2 and len(got) == 2 and {r["candidate"] for r in got} == {"g7002", "g7003"}, (len(calls), got))
    check("1 the closed item, the verdict, the shared words, the model and the cost are logged", all(r["closed"] == "g7001" and r["verdict"] == "yes" and "sync-helper" in r["shared"] and r["model"] == "haiku"
          and r["cost_usd"] == 0.002 and r["reason"] and isinstance(r["ts"], float) and "duration_s" in r for r in got), got)
    check("1 the log holds ids and words, no item text", not any(w in (pc.log_path().read_text() if pc.log_path().exists() else "") for w in ("Install the", "weekly copy", "Done when", "installs with one command")), pc.log_path().read_text())
    check("1 the call is given the closed outcome and the candidate's step and ask", any("installs with one command" in m and STEP_A in m for m in calls) and any(ASK_B[:30] in m for m in calls), calls[:1])
    check("1 nothing is told about the candidates and no item is changed", all(raw(i) == w for i, w in before.items()) and not [t for t in told[n0:] if t[0] in ("g7002", "g7003")], told[n0:])
    check("1 an item not on the owner's move, a completed one and an unshared one get no call", not any(c in ("g7004", "g7005", "g7006") for c in (r["candidate"] for r in got)))

    # ---- 2. the closed item names the candidate: stage 1 tells it, stage 2 stays out
    for k, line in enumerate(("{} now installs differently", "Duplicate of {}"), 1):
        reset(); i = 7100 + 10 * k
        closed_item(i); owner_step(i + 1, STEP_A)
        close_it(i, f"- The `sync-helper` app now exists\n- " + line.format(SH(i + 1)) + "\n- Finished when it ships"); settle()
        check(f"2 a candidate the closed text names ({line}) gets no call", calls == [] and rows() == [], (calls, rows()))
    reset(); closed_item(7130); owner_step(7131, STEP_A); close_it(7130); settle()
    check("2 the same candidate, not named, gets its call", len(calls) == 1 and [r["candidate"] for r in rows()] == ["g7131"], rows())

    # ---- 3. at most 3, the ones that share most
    reset(); closed_item(7200); names = ["alpha-tool", "beta-tool", "gamma-tool", "delta-tool", "epsilon-tool"]
    for j in range(5): owner_step(7201 + j, "Check " + ", ".join(f"`{n}`" for n in names[:j + 1]), subject=f"[home] Tool step {j}")
    close_it(7200, "- " + ", ".join(f"`{n}`" for n in names) + " are all replaced\n- Finished when it ships"); settle()
    check("3 five candidates: three calls, the three that share most", len(calls) == 3 and {r["candidate"] for r in rows()} == {"g7203", "g7204", "g7205"}, rows())

    # ---- 4. none shared
    reset(); closed_item(7300); owner_step(7301, STEP_C); close_it(7300, "- Shipped\n- Finished when it ships"); settle()
    check("4 nothing shared: no call, no line", calls == [] and rows() == [], (calls, rows()))
    reset(); closed_item(7310); owner_step(7311, STEP_C); close_it(7310, "- The `sync-helper` app exists\n- Finished when it ships"); settle()
    check("4 an owner step that shares nothing gets no call", calls == [] and rows() == [], (calls, rows()))

    # ---- 5. the hourly cap
    reset()
    ok = [pc.allow_call() for _ in range(31)]
    check("5 30 calls an hour are allowed, the 31st is not", ok == [True] * 30 + [False], ok)
    check("5 the counter is one file, replaced whole (no temp file left)", json.loads(pc.counter_path().read_text()) == {"window": hour(), "n": 30} and not list(pc.counter_path().parent.glob("*.tmp")), pc.counter_path().read_text())
    reset(); pc.counter_path().parent.mkdir(parents=True, exist_ok=True); pc.counter_path().write_text(json.dumps({"window": hour(), "n": 30}))
    for j in range(3): owner_step(7401 + j, "Check " + ", ".join(f"`{n}`" for n in names[:j + 1]))
    closed_item(7400); close_it(7400, "- " + ", ".join(f"`{n}`" for n in names) + " are all replaced\n- Finished when it ships"); settle()
    check("5 the 31st call: no call, one `capped` line for the closure (not one per candidate)", calls == [] and [r["verdict"] for r in rows()] == ["capped"], rows())
    reset(); pc.counter_path().parent.mkdir(parents=True, exist_ok=True); pc.counter_path().write_text(json.dumps({"window": hour(), "n": 29}))
    for j in range(3): owner_step(7411 + j, "Check " + ", ".join(f"`{n}`" for n in names[:j + 1]))
    closed_item(7410); close_it(7410, "- " + ", ".join(f"`{n}`" for n in names) + " are all replaced\n- Finished when it ships"); settle()
    check("5 the 30th call is made, the next candidate of the closure is capped once", len(calls) == 1 and [r["verdict"] for r in rows()] == ["yes", "capped"], rows())
    reset(); pc.counter_path().parent.mkdir(parents=True, exist_ok=True); pc.counter_path().write_text(json.dumps({"window": hour() - 1, "n": 30}))
    for j in range(3): owner_step(7421 + j, "Check " + ", ".join(f"`{n}`" for n in names[:j + 1]))
    closed_item(7420); close_it(7420, "- " + ", ".join(f"`{n}`" for n in names) + " are all replaced\n- Finished when it ships"); settle()
    check("5 a new hour starts the count again", len(calls) == 3 and json.loads(pc.counter_path().read_text()) == {"window": hour(), "n": 3}, (len(calls), pc.counter_path().read_text()))

    # ---- 6. the setting
    check("6 the default is log", pc.mode() == "log")
    for v, want in (("off", "off"), ("log", "log"), (" LOG ", "log"), ("send", "off"), ("on", "off"), (True, "off")):
        _cfg.CFG["premise_check"] = {"mode": v}; check(f"6 mode {v!r} reads as {want}", pc.mode() == want, pc.mode())
    reset(); _cfg.CFG["premise_check"] = {"mode": "off"}; closed_item(7500); close_it(7500, CLOSED_OUT); settle()
    check("6 mode off: no call, no line, no thread", calls == [] and rows() == [] and not [t for t in pc.THREADS if t.is_alive()] and not pc.counter_path().exists(), (calls, rows()))
    reset(); _cfg.CFG["premise_check"] = {"mode": "send"}; closed_item(7510); close_it(7510, CLOSED_OUT); settle()
    check("6 there is no sending mode: a word that is not log reads as off", calls == [], calls)

    # ---- 7. bad answers never reach the closing write
    def raiser(message): calls.append(message); raise RuntimeError("boom")
    cases = [("a fake that raises", raiser, "error"), ("a timeout", lambda m: {"status": "timeout", "text": "", "cost_usd": None}, "timeout"), ("a failed call", lambda m: {"status": "exit", "text": "", "note": "x"}, "error"),
             ("junk", answer("I think so, probably."), "badjson"), ("json without a boolean", answer('{"changes": "maybe", "reason": "x"}'), "badjson"), ("empty", answer(""), "badjson"),
             ("an answer in a code fence", answer("```json\n" + YES + "\n```"), "yes"), ("prose around the object", answer("Sure. " + NO + " Done."), "no")]
    for k, (name, run, want) in enumerate(cases):
        reset(run); i = 7600 + 10 * k; closed_item(i); owner_step(i + 1, STEP_A)
        try:
            close_it(i); closed_ok = rd(i)["status"] == "completed"
        except Exception as e:
            closed_ok = False; print("close raised", e)
        settle()
        check(f"7 {name}: the close succeeds and one `{want}` line is logged", closed_ok and [r["verdict"] for r in rows()] == [want], (closed_ok, rows()))
    buf = io.StringIO(); real_check = pc.check
    def broken(*a, **k): raise ValueError("broken store")
    pc.check = broken
    try:
        with contextlib.redirect_stderr(buf): pc._work("g1", "done", "", set())
    finally:
        pc.check = real_check
    check("7 a failure of the whole check is one stderr line, not a raise", "premise check failed: ValueError" in buf.getvalue() and buf.getvalue().count("\n") == 1, buf.getvalue())

    # ---- 8. the closing write does not wait for the model
    gate = threading.Event()
    def blocked(message):
        calls.append(message); gate.wait(30); return {"status": "ok", "text": YES, "cost_usd": None}
    reset(blocked); closed_item(7800); owner_step(7801, STEP_A)
    t0 = time.monotonic(); close_it(7800); took = time.monotonic() - t0
    check("8 the close returned while the model call was still blocked", not gate.is_set() and took < 15 and rd(7800)["status"] == "completed" and any(t.is_alive() for t in pc.THREADS), took)
    check("8 nothing is logged until the call answers", rows() == [], rows())
    gate.set(); settle()
    check("8 the line comes after", [r["verdict"] for r in rows()] == ["yes"], rows())

    # ---- 9. the report
    reset(); day = dt.datetime(2026, 12, 1, 12, 0, tzinfo=dt.timezone.utc).timestamp()
    fx = [{"ts": day, "closed": "g1", "candidate": "g2", "shared": ["sync-helper"], "verdict": "yes", "reason": "The app exists, the step is moot."},
          {"ts": day + 60, "closed": "g1", "candidate": "g3", "shared": ["x-y"], "verdict": "no", "reason": "No."},
          {"ts": day + 120, "closed": "g4", "candidate": "g5", "shared": ["a-b"], "verdict": "no", "reason": "No."},
          {"ts": day + 3700, "closed": "g6", "candidate": "g7", "shared": ["c-d"], "verdict": "badjson", "reason": ""},
          {"ts": day + 3800, "closed": "g6", "candidate": "g8", "shared": ["c-d"], "verdict": "capped", "reason": ""},
          {"ts": day + 86400, "closed": "g9", "candidate": "g10", "shared": ["e-f"], "verdict": "timeout", "reason": ""}]
    fp = T / "fixture.jsonl"; fp.write_text("\n".join(json.dumps(x) for x in fx) + "\nnot json\n")
    text = pr.report(pr.read(fp), dt.timezone.utc)
    check("9 the report counts the verdicts by day", "2026-12-01" in text and re.search(r"2026-12-01\s+1\s+2\s+1\s+1\s+0\s+0", text) and re.search(r"2026-12-02\s+0\s+0\s+0\s+0\s+0\s+1", text), text)
    check("9 the report counts calls by hour (a capped line is no call)", re.search(r"2026-12-01 12:00\s+3\b", text) and re.search(r"2026-12-01 13:00\s+1\b", text) and "most in one hour: 3" in text, text)
    check("9 the report lists the yes pairs with their reasons", "closed g1 -> open g2" in text and "The app exists, the step is moot." in text and "closed g1 -> open g3" not in text and "`yes` pairs (1)" in text, text)
    r = subprocess.run([sys.executable, f"{STACK}/stackshot/tools/premise_check_report.py", "--log", str(fp)], capture_output=True, text=True, cwd=str(T), env=os.environ)
    check("9 the command runs on a log file", r.returncode == 0 and "judged 3, yes 1" in r.stdout, (r.returncode, r.stdout[-300:], r.stderr[-300:]))
    r = subprocess.run([sys.executable, f"{STACK}/stackshot/tools/premise_check_report.py", "--help"], capture_output=True, text=True, cwd=str(T), env=os.environ)
    check("9 --help works", r.returncode == 0 and "--log" in r.stdout and "--days" in r.stdout, r.stdout[-200:])
    r = subprocess.run([sys.executable, f"{STACK}/stackshot/tools/premise_check_report.py", "--log", str(T / "no-such.jsonl")], capture_output=True, text=True, cwd=str(T), env=os.environ)
    check("9 a missing log is exit 1, nothing written", r.returncode == 1 and not (T / "no-such.jsonl").exists(), r.returncode)
finally:
    try: settle()
    finally:
        import _scratch as _s; _s.cleanup()

print(("ok" if not fails else "FAILED") + f": premise check scenario, {len(ran)} checks" + (f", {len(fails)} failed" if fails else "")); sys.stdout.flush(); os._exit(1 if fails else 0)
