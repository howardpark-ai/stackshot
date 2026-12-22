"""Scenario test for the stale-waits check (stackshot/audit/stale_waits.py, stackshot/audit/stale_waits_boards.py, stackshot/service/stale_wait_close.py).

The check finds WAITING or PARKED items whose wait no longer stands. The judge (a model call) is a fake here; the store, the cache, the log, the orders, the digest and the server's close are the real ones.
The records are copies of real shapes with generic names: a calendar wait to delete a snapshot whose other steps are all done, and a wait that cites an item that was closed.

  1  reword          a calendar wait whose steps are all done but one date-bound delete: REWORD with a quote from the evidence is listed in one digest and the item stays open
  2  bad quote       the same item, the judge's quote is not in the evidence: downgraded to UNCLEAR
  3  order and close a wait that cites a closed item is judged first (stage 1); DEFUNCT twice 12 hours apart in close mode closes it once, with the reason; one DEFUNCT closes nothing
  4  cache           a second run on unchanged evidence makes no model call; changed evidence does; a board with no waiting item makes none
  5  keeper board    a board whose record one session keeps: DEFUNCT is messaged, never closed, and the server refuses a close there
  6  judge failure   an error, a timeout and junk are logged, the run finishes the other items and the command exits 0
  7  boards          the all-boards runner runs each board once, skips one with no store, and one board's failure does not stop the next

    tests/run-suite stale_waits          → exit 0 / 1"""
import json, logging, os, pathlib, re, subprocess, sys, time

SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _scratch, _instance
tmp = _scratch.mkdtemp(prefix="stalewaits-"); T = pathlib.Path(tmp)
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
NAMES = ("home-owner", "home-front", "team-back")
U = {n: f"00000000-0000-4000-8000-00000000000{i}" for i, n in enumerate(NAMES, 1)}
now0 = time.time(); DAY = 86400.0; HOUR = 3600.0
(T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "testbox", "claude": "1.0.0"}))
(T / "fleet/a/sessions.json").write_text(json.dumps({u: {"name": n, "machine": "a"} for n, u in U.items()}))
def proj(session, agents, back):
    return {"title": "x", "name": "x", "org": "home", "tags": [], "type": "project", "session": session, **({"role": "mark"} if session else {}), "status": "active", "board": [], "board_open": 0, "agents": agents, "background": back}
(T / "store/projects.json").write_text(json.dumps({"pages": {"projects/alpha": proj("home-front", {"home-front": "the front", "team-back": "the back"}, {"team-back": "the back"})}}))
(T / "brain/projects/alpha.md").write_text("---\ntitle: Alpha\ndisplay-name: home-owner\nkeeper: home-front\nagents:\n  home-front: the front\n  background:\n    team-back: the back\n---\n\n## Current state\n\n- Alpha runs.\n")
(T / "store/next-id").write_text("900"); (T / "store/anchors.json").write_text("{}")
sys.path.insert(0, STACK); logging.disable(logging.INFO)
from stackshot.web import server
from stackshot.web.tools import anchors as _wt_anchors; from stackshot.web.tools import route as _wt_route
from stackshot.web import publish as _web_publish
from stackshot.web import page_debts as _web_page_debts
from stackshot.service import telling
from stackshot.github import ghsync as _gh
from stackshot.core import config as _cfg
from stackshot.audit import stale_waits as sw
from stackshot.audit import stale_waits_boards as swb
from stackshot.service import stale_wait_close as swc
_web_publish._publish = _wt_anchors._publish = _wt_route._publish = lambda: None
_web_page_debts._owing_note = lambda debtor: ""
telling.tell_woken = lambda gid, owner, note, tag="wake", result=None: None

fails = []; ran = []
def check(name, cond, got=None):
    ran.append(name)
    if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:1200]}" if got is not None else ""))
def SH(n): return _gh.shown(f"g{n}")
def rd(i): return json.loads((T / f"store/g/{i}.json").read_text())
def day(offset): return time.strftime("%Y-%m-%d", time.gmtime(now0 + offset * DAY))
OWNER, FRONT = U["home-owner"], U["home-front"]

def step(text, status="done"): return {"text": text, "status": status, "by": "home-front", "at": now0 - 20 * DAY}
def waiting(i, subject, open_text, done=(), until=40, desc=None, extra=None, status="open"):
    steps = [step(t) for t in done] + [step(open_text, "open")]
    meta = {"owner": FRONT, "mover": "home-front", "project": "projects/alpha", "until": day(until), "wait_kind": "time", "steps": steps, "next": open_text,
            "wait_basis": {"text": "The snapshot is kept for the retention period", "wake": day(until), "by": "home-front", "at": now0 - 15 * DAY}}
    meta.update(extra or {})
    su = now0 - 15 * DAY
    (T / f"store/g/{i}.json").write_text(json.dumps({"id": str(i), "subject": subject, "description": desc or "- The old snapshot costs a little each month\n- Delete it once the retention period ends\n- Done when the snapshot is gone",
                                                       "status": status, "updated": su, "state_updated": su, "confirmed": su, "metadata": meta}))
def closed(i, reason="the migration was dropped", outcome="dropped"):
    (T / f"store/g/{i}.json").write_text(json.dumps({"id": str(i), "subject": "Migrate the storage", "description": "- one", "status": "completed", "updated": now0 - 5 * DAY, "state_updated": now0 - 5 * DAY,
                                                       "metadata": {"outcome": outcome, "reason": reason, "project": "projects/alpha"}}))
def clear():
    for p in (T / "store/g").glob("*.json"): p.unlink()
    for n in ("stale-waits.jsonl", "stale-waits-cache.json"):
        (T / "state" / n).unlink(missing_ok=True)
    _cfg.CFG.pop("stale_waits", None)
def conf(**kw): _cfg.CFG["stale_waits"] = dict(kw)
def log(): 
    p = T / "state/stale-waits.jsonl"
    return [json.loads(x) for x in p.read_text().splitlines()] if p.exists() else []

PAGE = ("- The snapshot work is finished except the delete", ["2026-12-01 snapshot copied and verified"], now0 - 2 * DAY)
class Judge:
    def __init__(self, answer): self.answer, self.packs = answer, []
    def __call__(self, message):
        self.packs.append(message)
        a = self.answer(message) if callable(self.answer) else self.answer
        if isinstance(a, Exception): raise a
        return a
def ok(verdict, quote="", reason="r"): return {"status": "ok", "text": json.dumps({"verdict": verdict, "quote": quote, "reason": reason})}
def env(call, sent=None, clock=None, close=None):
    s = sent if sent is not None else []
    return sw.Env(page_of=lambda p: PAGE, call=call, send=lambda to, text: (s.append((to, text)), (True, "ok"))[1], close=close or (lambda g, r: (False, "no close here")), allow=lambda: True, clock=clock or (lambda: now0))
def real_close(gid, row):
    st, d = swc.close_post("testbox", {"item": _gh.shown(gid), **row, "sender": "x"})
    return st == 200, str(d)
def item_in(message): return re.findall(r"ITEM (\S+):", message)

try:
    # ---- 1. REWORD with a quote from the evidence: listed once, nothing closed
    clear(); waiting(10, "[home] Delete the old cloud snapshot", "home-front: Delete the cloud snapshot after the retention date", done=("home-front: Copy the snapshot", "home-front: Verify the copy"))
    conf(keeper="keeper-session")
    sent = []; j = Judge(ok("REWORD", "Delete the cloud snapshot after the retention date", "only the dated delete is left"))
    r = sw.run(env(j, sent))
    check("1 one waiting item, one call", r["waiting"] == 1 and r["calls"] == 1 and len(j.packs) == 1, r)
    check("1 the evidence pack carries the steps, the wait and the page", all(w in j.packs[0] for w in ("step (done): home-front: Copy the snapshot", "wait: until " + day(40), "page current state:", "page timeline:")), j.packs[0][:600])
    check("1 REWORD is listed in one digest to the keeper, naming the item and the quote", len(sent) == 1 and sent[0][0] == "keeper-session" and SH(10) in sent[0][1] and "Delete the cloud snapshot after the retention date" in sent[0][1], sent)
    check("1 the item stays open", rd(10)["status"] == "open")
    check("1 the verdict is in the log with its quote", [x["verdict"] for x in log()] == ["REWORD", "digest-sent"] and log()[0]["quote"].startswith("Delete the cloud"), log())
    sent.clear(); r = sw.run(env(Judge(ok("REWORD", "Delete the cloud snapshot after the retention date")), sent, clock=lambda: now0 + 8 * DAY))
    check("1 asked again after the cache ran out with the same finding: nothing is sent (new findings only)", r["calls"] == 1 and not sent, (r, sent))

    # ---- 2. the quote is not in the evidence: downgraded
    clear(); waiting(10, "[home] Delete the old cloud snapshot", "home-front: Delete the cloud snapshot after the retention date", done=("home-front: Copy the snapshot",)); conf(keeper="keeper-session")
    sent = []; r = sw.run(env(Judge(ok("DEFUNCT", "The snapshot was deleted last week by hand", "done")), sent))
    row = log()[0]
    check("2 a DEFUNCT with a quote that is not in the evidence is UNCLEAR", row["verdict"] == "UNCLEAR" and "downgraded from DEFUNCT" in row["reason"] and r["verdicts"] == {"UNCLEAR": 1}, row)
    check("2 whitespace and case do not matter for the quote", sw.quote_in("DELETE the cloud  snapshot AFTER", "step (open): home-front: Delete the cloud snapshot after the retention date"))
    check("2 a short or empty quote never counts", not sw.quote_in("the", "the the the the") and not sw.quote_in("", "x"))

    # ---- 3. a wait citing a closed item is judged first; DEFUNCT twice, 12 hours apart, closes once
    clear(); closed(30)
    waiting(10, "[home] Delete the old cloud snapshot", "home-front: Delete the cloud snapshot after the retention date", done=("home-front: Copy the snapshot",), until=40)
    waiting(11, "[home] Cut over the storage", f"home-front: Wait for {SH(30)} to finish, then cut over", until=40)
    waiting(12, "[home] Rotate a key", "home-front: Rotate the key on the due date", done=("home-front: Make the new key",), until=40)
    conf(mode="close")
    def ans(m):
        if f"ITEM {SH(11)}" in m: return ok("DEFUNCT", f"{SH(30)} is closed as dropped", "the migration was dropped")
        return ok("LIVE", "Rotate the key on the due date" if f"ITEM {SH(12)}" in m else "Delete the cloud snapshot after the retention date")
    j = Judge(ans)
    sent = []; t1 = now0 - 13 * HOUR
    r1 = sw.run(env(j, sent, clock=lambda: t1, close=real_close))
    order = [item_in(p)[0] for p in j.packs]
    check("3 stage 1 puts the item that cites a closed item first; all three are judged", order[0] == SH(11) and sorted(order) == sorted(SH(n) for n in (10, 11, 12)), order)
    check("3 one DEFUNCT closes nothing and tells no one", rd(11)["status"] == "open" and r1["closed"] == [] and not sent, (rd(11)["status"], sent))
    j2 = Judge(lambda m: ok("DEFUNCT", f"{SH(30)} is closed as dropped", "the migration was dropped"))
    r2 = sw.run(env(j2, sent, clock=lambda: t1 + 1 * HOUR, close=real_close))
    check("3 an hour later nothing is asked again (the second look waits 12 hours)", r2["calls"] == 0 and rd(11)["status"] == "open", r2)
    r3 = sw.run(env(j2, sent, clock=lambda: now0, close=real_close))
    check("3 DEFUNCT twice, 13 hours apart, closes the item once; only that item is asked again", r3["closed"] == ["g11"] and r3["calls"] == 1 and item_in(j2.packs[0]) == [SH(11)], (r3, j2.packs and item_in(j2.packs[0]), log()[-3:]))
    it = rd(11); m = it["metadata"]
    check("3 the close is a close of the server: status, outcome, reason, outcome text, timeline", it["status"] == "completed" and m.get("outcome") == "dropped" and "already done" in str(m.get("reason")) and "is closed as dropped" in str(m.get("outcome_text") or it.get("outcome_text") or json.dumps(it)) and any("stale waits check" in str(e.get("text")) for e in (m.get("timeline") or [])), json.dumps(it)[:1500])
    check("3 the other items stay open", rd(10)["status"] == "open" and rd(12)["status"] == "open")
    r4 = sw.run(env(j2, sent, clock=lambda: now0 + 2 * HOUR, close=real_close))
    check("3 a closed item is not asked or closed again", r4["calls"] == 0 and r4["closed"] == [], r4)
    check("3 the log says closed once", [x["verdict"] for x in log()].count("closed") == 1, [x["verdict"] for x in log()])

    # ---- 3b. report mode (the default): a repeated DEFUNCT never closes
    clear(); closed(30); waiting(11, "[home] Cut over the storage", f"home-front: Wait for {SH(30)} to finish, then cut over")
    sent = []; jr = Judge(ok("DEFUNCT", f"{SH(30)} is closed as dropped"))
    sw.run(env(jr, sent, clock=lambda: now0 - 13 * HOUR, close=real_close)); (T / "state/stale-waits-cache.json").unlink(); sw.run(env(jr, sent, close=real_close))
    check("3b report mode (no setting) closes nothing, and tells the builder what looks done", rd(11)["status"] == "open" and any("looks done" in t for _to, t in sent), sent)
    st, d = swc.close_post("testbox", {"item": SH(11), "reason": "r", "quote": "q", "first_at": now0 - 13 * HOUR, "second_at": now0})
    check("3b the server refuses a close on a board whose mode is not close", st == 400 and "mode" in d["error"] and rd(11)["status"] == "open", (st, d))
    conf(mode="close"); st, d = swc.close_post("testbox", {"item": SH(11), "reason": "r", "quote": "q", "first_at": now0 - 1 * HOUR, "second_at": now0})
    check("3b the server refuses two verdicts less than 12 hours apart", st == 400 and "hours apart" in d["error"] and rd(11)["status"] == "open", (st, d))
    conf(mode="close", bogus=1); conf(mode="clos")
    check("3b a mistyped mode reads as report", sw.mode() == "report")

    # ---- 4. the cache
    clear(); waiting(10, "[home] Delete the old cloud snapshot", "home-front: Delete the cloud snapshot after the retention date", done=("home-front: Copy the snapshot",)); conf(keeper="keeper-session")
    sent = []; j = Judge(ok("LIVE", "Delete the cloud snapshot after the retention date"))
    sw.run(env(j, sent)); r = sw.run(env(j, sent, clock=lambda: now0 + 3 * DAY))
    check("4 unchanged evidence: no second call", len(j.packs) == 1 and r["calls"] == 0, (len(j.packs), r))
    r = sw.run(env(j, sent, clock=lambda: now0 + 8 * DAY))
    check("4 a verdict older than 7 days is asked again", len(j.packs) == 2 and r["calls"] == 1, len(j.packs))
    it = rd(10); it["description"] += "\n- The retention period was extended"; (T / "store/g/10.json").write_text(json.dumps(it))
    r = sw.run(env(j, sent, clock=lambda: now0 + 8 * DAY + 60))
    check("4 changed evidence is asked again", len(j.packs) == 3 and r["calls"] == 1, len(j.packs))
    clear(); (T / "store/g/20.json").write_text(json.dumps({"id": "20", "subject": "Plain work", "description": "- x", "status": "open", "updated": now0, "state_updated": now0, "metadata": {"owner": FRONT, "next": "home-front: do it", "project": "projects/alpha"}}))
    j = Judge(ok("LIVE", "x")); r = sw.run(env(j))
    check("4 a board with no waiting item makes no call", r["waiting"] == 0 and not j.packs, r)
    conf(mode="off"); waiting(10, "[home] a", "home-front: Delete the cloud snapshot after the date"); j = Judge(ok("LIVE", "x")); sw.run(env(j))
    check("4 mode off does nothing", not j.packs and not log())
    conf(max_calls=2); [waiting(40 + k, f"[home] wait {k}", f"home-front: Do the dated step {k} later") for k in range(5)]; j = Judge(ok("LIVE", "Do the dated step")); r = sw.run(env(j))
    check("4 a run makes at most max_calls calls, the rest wait", len(j.packs) == 2 and any(x["verdict"] == "capped" for x in log()), (len(j.packs), [x["verdict"] for x in log()]))
    clear(); waiting(10, "[home] a", "home-front: Delete the cloud snapshot after the retention date"); j = Judge(ok("LIVE", "Delete the cloud snapshot after the retention date"))
    r = sw.run(sw.Env(page_of=lambda p: PAGE, call=j, send=lambda *a: (True, ""), allow=lambda: False, clock=lambda: now0))
    check("4 the hourly cap of the model calls stops the run, logged", r["calls"] == 0 and not j.packs and log()[-1]["verdict"] == "capped", log())
    real_time, at = time.time, [now0]
    time.time = lambda: at[0]
    try:
        allow = sw.Env().allow
        got = [allow() for _ in range(31)]
        at[0] = now0 + HOUR; again = allow()
    finally: time.time = real_time
    check("4 the real cap: 30 calls an hour, the 31st refused, the next hour starts again", got == [True] * 30 + [False] and again, (got, again))
    for n in ("stale-waits.jsonl", "stale-waits-cache.json"): (T / "state" / n).unlink(missing_ok=True)
    r = sw.run(env(j), dry=True)
    check("4 a dry run counts the calls it would make and makes none", not j.packs and r["calls"] == 1 and not (T / "state/stale-waits.jsonl").exists(), r)

    # ---- 5. a board whose record one session keeps: DEFUNCT is messaged, never closed
    clear(); closed(30); waiting(11, "[home] Cut over the storage", f"home-front: Wait for {SH(30)} to finish, then cut over")
    conf(mode="close", keeper="record-keeper"); sent = []; j = Judge(ok("DEFUNCT", f"{SH(30)} is closed as dropped", "dropped"))
    sw.run(env(j, sent, clock=lambda: now0 - 13 * HOUR, close=real_close)); (T / "state/stale-waits-cache.json").unlink(); r = sw.run(env(j, sent, close=real_close))
    check("5 DEFUNCT on a keeper board is messaged to the keeper", sent and sent[0][0] == "record-keeper" and "looks done" in sent[0][1] and SH(11) in sent[0][1], sent)
    check("5 it is never closed", rd(11)["status"] == "open" and r["closed"] == [], r)
    st, d = swc.close_post("testbox", {"item": SH(11), "reason": "r", "quote": "q", "first_at": now0 - 13 * HOUR, "second_at": now0})
    check("5 the server refuses a close on a keeper board", st == 400 and "kept by one named session" in d["error"] and rd(11)["status"] == "open", (st, d))


    # ---- 5b. what the server's close refuses: nothing is written, the item stays open
    clear(); conf(mode="close")
    row = {"reason": "r", "quote": "q", "first_at": now0 - 13 * HOUR, "second_at": now0}
    def refused(label, i, text, **kw):
        st, d = swc.close_post("testbox", {"item": SH(i), **row})
        check(f"5b refused: {label}", st == 400 and text in d.get("error", "") and rd(i)["status"] == ("completed" if i == 55 else "open"), (st, d))
    waiting(50, "[home] Mine only", "home-front: Delete it after the date")
    st, d = swc.close_post("testbox", {"item": SH(50), **row})
    check("5b the mover's own open step is closed", st == 200 and rd(50)["status"] == "completed", (st, d))
    waiting(51, "[home] Another session owes a step", "team-back: Hand over the key")
    refused("an open step of another session", 51, "not the mover's")
    waiting(52, "[home] A person owes a step", f"you: Choose the date")
    refused("an open step of the owner", 52, "not the mover's")
    waiting(53, "[home] A decision", "home-front: Delete it after the date", extra={"needs": ["decision"], "ask": "Keep it?", "options": ["yes", "no"]})
    refused("a decision with an ask and options", 53, "decision or a need")
    waiting(54, "[home] A need", "home-front: Delete it after the date", extra={"needs": ["team-back"]})
    refused("a need", 54, "decision or a need")
    waiting(55, "[home] Done already", "home-front: Delete it after the date", status="completed")
    refused("an item that is not open", 55, "is not open")
    clear_wait = {"until": None, "wait_kind": None, "wait_basis": None}
    waiting(56, "[home] Not waiting", "home-front: Delete it after the date"); it = rd(56); [it["metadata"].pop(k) for k in ("until", "wait_kind", "wait_basis")]; (T / "store/g/56.json").write_text(json.dumps(it))
    refused("an item that no longer waits", 56, "no longer waits")
    waiting(57, "[home] Personal board", "home-front: Delete it after the date"); conf(mode="close"); _cfg.CFG.setdefault("board", {})["kind"] = "personal"
    try: refused("a board that is a person's own, whatever its mode", 57, "never closes")
    finally: _cfg.CFG["board"].pop("kind", None)
    waiting(58, "[home] Named board", "home-front: Delete it after the date"); _cfg.CFG.setdefault("behind_frontdoor", {})["board_name"] = "kept-board"; conf(mode="close", never_close=["Kept-Board"])
    try: refused("a board the setting names, whatever its mode", 58, "never closes")
    finally: _cfg.CFG["behind_frontdoor"].pop("board_name", None)

    # ---- 6. a failing judge: logged, the run goes on, exit 0
    clear(); conf(keeper="keeper-session")
    for k, t in enumerate(("Delete the cloud snapshot after the retention date", "Rotate the key on the due date", "Renew the certificate on the due date", "Archive the old logs on the due date")):
        waiting(10 + k, f"[home] wait {k}", f"home-front: {t}", until=40 + k)
    seq = iter([RuntimeError("boom"), {"status": "timeout"}, {"status": "ok", "text": "not json at all"}])
    def flaky(message):
        try: a = next(seq)
        except StopIteration: return ok("LIVE", "Archive the old logs on the due date")
        if isinstance(a, Exception): raise a
        return a
    sent = []; r = sw.run(env(flaky, sent))
    vs = [x["verdict"] for x in log()]
    check("6 an error, a timeout and junk are logged and the fourth item is still judged", r["failed"] == 3 and r["calls"] == 4 and vs == ["error", "timeout", "badjson", "LIVE"], (r, vs))
    check("6 nothing is told for a failed call", not sent, sent)
    p = subprocess.run([sys.executable, "-m", "stackshot.audit.stale_waits", "--dry-run"], capture_output=True, text=True, cwd=STACK, env=os.environ, timeout=120)
    check("6 the command exits 0 and says what it would do", p.returncode == 0 and "stale waits: mode report" in p.stdout, (p.returncode, p.stdout[-300:], p.stderr[-300:]))
    check("6 a wrong argument is exit 2", subprocess.run([sys.executable, "-m", "stackshot.audit.stale_waits", "--nope"], capture_output=True, text=True, cwd=STACK, env=os.environ, timeout=120).returncode == 2)

    # ---- 7. every board, once
    from stackshot.core.boards import Board
    bs = [Board("main", "", T / "store", T / "state", "", "shared"), Board("two", str(T / "two.toml"), T / "store", T / "state", "", "shared"), Board("client", "", None, None, "x"), Board("three", "c.toml", T / "store", T / "state", "", "shared")]
    seen = []
    def runner(b):
        seen.append(b.name)
        if b.name == "two": raise RuntimeError("one board fails")
        return 0, f"ran {b.name}"
    out = swb.run(runner=runner, boards=bs)
    check("7 each board with a store is run once, in order, and one failure stops no other", seen == ["main", "two", "three"] and [(n, c) for n, c, _t in out] == [("main", 0), ("two", None), ("client", 0), ("three", 0)], out)
    cmd, e = swb._child(bs[1], False)
    check("7 each board runs as a process of its own with its own config", cmd[-1] == "stackshot.audit.stale_waits" and e["STACKSHOT_CONFIG"] == str(T / "two.toml"), (cmd, e.get("STACKSHOT_CONFIG")))
    check("7 the main board keeps the environment's config", "STACKSHOT_CONFIG" in swb._child(bs[0], False)[1] and swb._child(bs[0], False)[1]["STACKSHOT_CONFIG"] == os.environ["STACKSHOT_CONFIG"])
finally:
    import _scratch as _s; _s.cleanup()

print(("ok" if not fails else "FAILED") + f": stale waits scenario, {len(ran)} checks" + (f", {len(fails)} failed" if fails else "")); sys.stdout.flush(); os._exit(1 if fails else 0)
