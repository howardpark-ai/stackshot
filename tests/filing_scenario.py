"""Scenario test for the ten-minute filing pass (audit_checks.filing_findings, audit_run.filing_pass, service/audit_ticks._filing_tick): is each open item filed in the right state? Fixture items, messages replaced by
recorders, no live store, no network, no model call.

  1  one item per filing rule: stuck-elsewhere (the first open step is someone else's), arbitrary-hold (a hold nothing explains), mislabeled-state (a stored state its fields contradict), reads-as-wait (an alive
     item whose next says it waits) are each a finding of the category and the evidence the daily run gave before the pass took them (field_findings(ten_minute=True)), which the daily run no longer makes; the broad words (when, once, after, until) are a flag and no finding; and none of these is raised
     for a clean item, a closed one, an item that already waits (its next is the record of the wait), an item idle for hours (an hourly audit line's rule) or one stale by its dates (stale is, too)
  1d mover-no-session (audit_checks.check_mover_no_session): an open item whose mover is a name no session of the registry (a name, an alias, a retired row) or of the fleet's session files carries is a finding naming the mover and the
     item's last write, whose fix sets the mover to the project's front agent (else asks for a live session); none for a live session, an alias of one, a person, no mover, a closed item, a cloud session or an outside party; a registry
     that cannot be read finds nothing
  1e title-cut (audit_checks.check_title_cut): an open item whose stored subject ends in "..." or an ellipsis (an older server stored a long one cut) is a finding that quotes the stored title and the whole one its own words
     give back, whose fix asks the mover to reword it whole and short; none for a whole title, dots inside a title, a closed item; the pass sends it once, to the mover
  2  the words of an alive item's next are read from next itself (audit_checks.wait_words): a precise line, the broad words only when no line reads as a wait, a negation, a waiting item, a closed one;
     the note that get carries comes from the same words (nothing is stored), and a flag stored by an older write is ignored
  3  the pass: findings go to their movers, one message per recipient, headed as a filing check; a second pass sends nothing (the same finding is not sent again while its item is unwritten) and keeps the stamps;
     a write to the item sends it again; a finding that ended and came back is sent afresh; a front agent's and an unknown mover's findings go where the daily run sends them; the record is
     <state>/audit/filing.json and is no run record (audit.runs and status do not see it); a dry run sends and writes nothing; a pass skips while a daily run is in progress
  4  the server's tick: it stands still when the audit is off or in agent mode, sends through the server's own message function as the audit's sender, and a refusal is a failed delivery

    tests/run-suite filing        → exit 0 / 1"""
import datetime as dt, json, os, pathlib, re, sys, time

SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _scratch, _env
tmp = _scratch.mkdtemp(prefix="filing-"); T = pathlib.Path(tmp)
sys.path.insert(0, STACK); sys.path.insert(0, os.path.join(STACK, "tools"))

toml = pathlib.Path(STACK, "stackshot.example.toml").read_text(encoding="utf-8")
for key, val in (("agent", "falcon-audit"), ("builder", "falcon-engineer"), ("main", "falcon-main")):
    toml, n = re.subn(rf"(?m)^{key} = \"my-[a-z]+\"", f"{key} = \"{val}\"", toml); assert n == 1, key
toml, n = re.subn(r'(?m)^(\[audit\][^\n]*\n)enabled = false', r'\g<1>enabled = true', toml); assert n == 1
_env.write(tmp, toml, person=True, rulebook=False, home=True)   # never the host's sala store
(T / "home/.claude/sessions").mkdir(parents=True)                                              # an isolated HOME: the pane registry is a folder of ours
for d in ("store/a", "brain/projects", "fleet/a", "state"): (T / d).mkdir(parents=True)
(T / "store/anchors.json").write_text("{}"); (T / "store/projects.json").write_text(json.dumps({"pages": {}})); (T / "store/next-id").write_text("1")
(T / "fleet/a/sessions.json").write_text("{}"); (T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "testbox", "claude": "1.0.0"}))

from stackshot.core import config as _cfg; from stackshot.audit import audit; from stackshot.audit import audit_checks as AC; from stackshot.audit import audit_run as AR
H = 3600; now = time.time()
ZONE_HOURS = 4                                                                              # the instance timezone pinned above (Asia/Dubai, UTC+4, no DST)
if min((now + ZONE_HOURS * 3600) % 86400, 86400 - (now + ZONE_HOURS * 3600) % 86400) < 600: now -= 900     # not within ten minutes of a local midnight
ZONE = dt.timezone(dt.timedelta(hours=ZONE_HOURS)); OWNER = "00000000-0000-4000-8000-000000000001"
local = lambda ts: dt.datetime.fromtimestamp(ts, ZONE).strftime("%Y-%m-%d %H:%M")
fails = []; ran = []
def check(name, cond, got=None):
    ran.append(name)
    if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:700]}" if got is not None else ""))

def item(i, status="open", wrote=None, **meta):
    d = {"id": str(i), "subject": f"[home] item a{i}", "description": "- A thing, finished when it works", "status": status, "updated": now - H if wrote is None else wrote,
         "state_updated": now - H, "confirmed": now - H, "metadata": {"owner": OWNER, "project": "projects/alpha", **meta}}
    if wrote is not None: d["written_at"] = wrote; d["written_by"] = "home-agent"
    return f"a{i}", d
def doing(i, ago, nxt="home-agent: build it", **kw): return item(i, wrote=now - ago * H, state="doing", needs=["home-agent"], next=nxt, **kw)
def clean(i, **kw): return doing(i, 1, **kw)
def build(*pairs): return dict(pairs)
ROLES = {"home-agent": {"role": "background"}, "ops-other": {"role": "background"}, "alpha-main": {"role": "front"}, "alpha-builder": {"role": "background"}}
sent = []
def deliver(to, text, fyi=False): sent.append((to, text, fyi)); return True, "[200] ok"
def env(**kw):
    kw.setdefault("pages", lambda run, deadline: {"enabled": False, "mode": "", "counts": {}})      # the server is never asked here
    return AR.Env(roles=ROLES, fallback=lambda p: "alpha-main", builder=lambda p: "alpha-builder", page_of=lambda p: ("", None),
                  deliver=kw.pop("deliver", deliver), sessions=lambda: None, **kw)
def clear_state():
    for p in (T / "state/audit").glob("*.json"): p.unlink()
    sent.clear()
cats = lambda fs: sorted((f["id"], f["category"]) for f in fs)

# ---- 1. one item per filing rule
FUT = local(now + 30 * H)
rules = build(
    doing(1, 1, nxt="ops-other: do the first part\nhome-agent: then the second"),                              # stuck-elsewhere
    item(2, wrote=now - H, state="parked", needs=["home-agent"], hold=True, next="home-agent: later"),                                                           # arbitrary-hold
    item(3, wrote=now - H, state="blocked", needs=["home-agent"], next="home-agent: build it"),                                                                  # mislabeled-state (blocked, nothing it waits after); nothing wakes it either: wait-end
    doing(4, 1, nxt="home-agent: waiting for the build"),                                                          # reads-as-wait
    doing(5, 1, nxt="home-agent: ship it when the build is green"),                                                # the broad words: a flag
    clean(6),                                                                                                                                                    # clean
    item(7, status="completed", wrote=now - 40 * H, state="doing", needs=["home-agent"], next="home-agent: waiting for the build", outcome="done"),            # closed
    item(8, wrote=now - H, state="blocked", needs=["home-agent"], after=["a6"], next="home-agent: waiting for the build"),                                      # already waits: its next is the record of the wait
    doing(9, 8),                                                                                    # idle for 8 hours: an hourly-line matter, not a filing rule
    doing(9041, 5, wake=local(now - 2 * H)),                                                                                     # past its wake with no write since: stale is the dates pass's rule
)
fs, flags = AC.filing_findings(rules, {}, now, env())
got = cats(fs)
check("1 stuck-elsewhere: the first open step is someone else's, said as the daily run says it, to the session whose step it is",
      ("board#1", "stuck-elsewhere") in got and next(f for f in fs if f["category"] == "stuck-elsewhere")["to"] == "ops-other"
      and "the first open step is ops-other's, the item's mover is home-agent" in next(f["detail"] for f in fs if f["category"] == "stuck-elsewhere"), fs)
check("1 arbitrary-hold: a hold nothing explains is a board checks finding of that kind", any(f["id"] == "board#2" and f["category"] == "board checks" and f["detail"].startswith("arbitrary-hold: ") for f in fs), fs)
check("1 mislabeled-state: a stored state its fields contradict is a board checks finding of that kind",
      any(f["id"] == "board#3" and f["category"] == "board checks" and f["detail"].startswith("mislabeled-state: ") for f in fs), fs)
check("1 reads-as-wait: an alive item whose next says it waits, naming the line and the pattern", any(f["id"] == "board#4" and f["category"] == "reads-as-wait" and "waiting for the build" in f["detail"] for f in fs), fs)
check("1 reads-as-wait: its fix line says to set the wait itself, a park with its reason, an after item or an event wait", any(f["id"] == "board#4" and f["category"] == "reads-as-wait" and f["fix"] == "set the wait itself (a park with its reason, an after item, an event wait), or write next as the action to take now" for f in fs), [f.get("fix") for f in fs])
check("1 the broad words are a flag (id, mover, the words) and no finding", flags == [{"id": "board#5", "project": "projects/alpha", "mover": "home-agent", "words": ["when"]}] and not any(f["id"] == "board#5" for f in fs), (flags, fs))
check("1 none is raised for a clean item, a closed one, one that already waits, one idle for hours or one stale by its dates",
      not any(f["id"] in ("board#6", "board#7", "board#8", "board#9", "board#9041") for f in fs), [f for f in fs if f["id"] in ("board#6", "board#7", "board#8", "board#9", "board#9041")])
check("1 every finding has the daily run's shape: id, project, owner, mover, category, detail, fix, source code", all(set(f) >= {"id", "project", "owner", "mover", "category", "detail", "fix", "source"} and f["source"] == "code" and f["fix"] for f in fs), fs)
check("1 the pass raises exactly these and no other", set(got) == {("board#1", "stuck-elsewhere"), ("board#2", "board checks"), ("board#3", "board checks"), ("board#3", "wait-end"), ("board#4", "reads-as-wait")}, got)
# ---- 1w. a stored step status line that says the item waits is flagged, as a next line is, and nothing is rewritten
from stackshot.model import steps as _steps
def with_work(i, text, state="in progress", step_state="open", **kw):
    n, d = doing(i, 1, nxt="home-agent: build it", **kw)
    d["metadata"]["steps"] = [{"text": "home-agent: build it", "status": step_state, "by": "home-agent", "at": now - 2 * H, _steps.TAG: {"text": text, "state": state, "ts": now - 2 * H}}]
    return n, d
WSTORED = "23:58 after-count waits for Tue records"
wrules = build(with_work(9201, WSTORED), with_work(9202, "PR open, scan running"), with_work(9203, "builder writing the test"), with_work(9204, "waiting on own CI"),
               with_work(9205, WSTORED, state="done"), with_work(9206, WSTORED, wait_kind="relay", wait_event="Robin", ask_by=FUT),
               item(9207, status="completed", wrote=now - 40 * H, state="doing", needs=["home-agent"], next="home-agent: build it", outcome="done"))
was_json = json.dumps(wrules, sort_keys=True, default=str)
wfs, _wflags = AC.filing_findings(wrules, {}, now, env())
check("1w reads-as-wait: a stored status line that says the item waits is a finding, naming the line and the pattern, with the same fix line",
      any(f["id"].endswith("9201") and f["category"] == "reads-as-wait" and f["detail"].startswith("work line '23:58 after-count waits for Tue records' reads as a wait (") and f["fix"].startswith("set the wait itself") for f in wfs), wfs)
check("1w reads-as-wait: ordinary status lines, a line marked done, an item that waits and a closed item raise none", [f["id"][-4:] for f in wfs if f["category"] == "reads-as-wait"] == ["9201"], wfs)
check("1w reads-as-wait: the audit only reads, no stored item is changed", json.dumps(wrules, sort_keys=True, default=str) == was_json, None)

daily, _p, _n = AC.field_findings(rules, {}, now, env(), ten_minute=True)
check("1 the daily run made the filing kinds the same way before the pass took them over (ten_minute=True: same category, same evidence, same recipient field)",
      all(any((d["id"], d["category"], d["detail"], d.get("to", "")) == (f["id"], f["category"], f["detail"], f.get("to", "")) for d in daily) for f in fs if f["category"] not in ("reads-as-wait", "wait-end")), [(f["id"], f["detail"]) for f in fs])
now_daily, _p, _n = AC.field_findings(rules, {}, now, env())
check("1 …and the daily run itself no longer makes them: no stuck-elsewhere, no arbitrary-hold, no mislabeled-state",
      not [d for d in now_daily if d["category"] == "stuck-elsewhere" or (d["category"] == "board checks" and d["detail"].startswith(("arbitrary-hold", "mislabeled-state")))]
      and [d for d in daily if d["category"] == "stuck-elsewhere"], now_daily)

# ---- 1b. stuck-elsewhere on an item the owner moves: the filing pass reads `then` as the daily run does
def owner_item(i, nxt, **kw): return item(i, wrote=now - H, state="your-call", needs=["decision"], mover="Oliver", ask="which one?", next=nxt, **kw)
owned = build(owner_item(30, "alpha-main: apply Oliver's pick, then close", then="alpha-main"),     # then named, the opener is that session
              owner_item(31, "ops-other: apply Oliver's pick, then close"),                          # no then named
              owner_item(9042, "ops-other: apply Oliver's pick, then close", then="alpha-main"))       # then named as another session
fs, _fl = AC.filing_findings(owned, {}, now, env())
check("1b an item the owner moves: the opener that is `then` (or no `then` named) is no finding, another session beside a named `then` is",
      [f["id"] for f in fs if f["category"] == "stuck-elsewhere"] == ["board#9042"], fs)
daily, _p, _n = AC.field_findings(owned, {}, now, env(), ten_minute=True)
check("1b the daily run agreed with the filing pass (ten_minute=True)", [f["id"] for f in daily if f["category"] == "stuck-elsewhere"] == ["board#9042"], daily)

# ---- 1c. his step the server made from an ask is no wait: an ask ending "until Dec 6th" makes the line `Oliver: … until Dec 6th`
OWN_LINE = "Oliver: which address the form gives as current while the family stays put until Dec 6th"
ASK_U = "Decide: which address the form gives as current while the family stays put until Dec 6th · Recommend: the old one · Stakes: a form · By: no date"
BID = lambda n: "board" + chr(35) + str(n)      # the id a finding shows
own_n = f"alpha-main: apply Oliver's pick, then close\n{OWN_LINE}"
steps_ = build(item(34, wrote=now - H, state="your-call", needs=["decision"], mover="Oliver", ask=ASK_U, next=own_n, owner_step=OWN_LINE, then="alpha-main"),      # the server's line, recorded
               item(35, wrote=now - H, state="your-call", needs=["decision"], mover="Oliver", ask=ASK_U, next=own_n, then="alpha-main"),                          # the same words, no record: a line a session wrote
               doing(36, 1, nxt="home-agent: waiting until 09:00 on the box"),                                                                                 # a mover's own wait line
               item(37, wrote=now - H, state="your-call", needs=["decision"], mover="Oliver", ask=ASK_U, owner_step=OWN_LINE, then="alpha-main",
                    next=f"{OWN_LINE}\nalpha-main: waiting until 09:00 on the box"))                                                                      # a mover's wait line after the server's (his line is the first hit without the fix)
fs, fl = AC.filing_findings(steps_, {}, now, env())
check("1c an ask ending 'until Dec 6th' makes his step, and the server-made line is no reads-as-wait finding", not any(f["id"] == BID(34) and f["category"] in ("reads-as-wait", "wait-end", "event-missing") for f in fs) and not any(f["id"] == BID(34) for f in fl), [f for f in fs if f["id"] == BID(34)])
check("1c …the same words with no record (a line a session wrote) are read as any line is", any(f["id"] == BID(35) and f["category"] == "reads-as-wait" for f in fs), fs)
check("1c …a mover's own 'waiting until 09:00' still reads as a wait", any(f["id"] == BID(36) and f["category"] == "reads-as-wait" and "waiting until 09:00" in f["detail"] for f in fs), fs)
check("1c …beside the server's line a mover's wait line is the finding, and the finding names that line only",
      [f["detail"] for f in fs if f["id"] == BID(37) and f["category"] == "reads-as-wait"] and "waiting until 09:00" in [f["detail"] for f in fs if f["id"] == BID(37) and f["category"] == "reads-as-wait"][0]
      and "address" not in [f["detail"] for f in fs if f["id"] == BID(37) and f["category"] == "reads-as-wait"][0], [f for f in fs if f["id"] == BID(37)])
check("1c wait_words: the recorded line is skipped, its words add no broad flag", AC.wait_words(steps_["a34"], None, now) == ([], []) and AC.wait_words(steps_["a35"], None, now)[0], (AC.wait_words(steps_["a34"], None, now), AC.wait_words(steps_["a35"], None, now)))

# ---- 1d. mover-no-session: an open item whose mover is a name no live or known session carries
from stackshot.fleet import sessions_registry as SR
PID_LIVE, PID_GONE = "00000000-0000-4000-8000-0000000000b1", "00000000-0000-4000-8000-0000000000b2"
reg_dir = T / "sessions-links"; (reg_dir / "a").mkdir(parents=True)
def reg_row(pid, name, state, aliases=()):
    return {"id": pid, "name": name, "aliases": list(aliases), "project": None, "project_key": None, "role": None, "lane": "max", "model": "opus", "effort": "medium", "pane": name, "cwd": "/srv/work",
            "state": state, "created": "2026-10-21T21:00:00Z", "retired_at": None if state == "live" else "2026-10-22T07:00:00Z", "transcripts": []}
reg_file = reg_dir / "a/session-registry.json"
def write_registry(*rows): reg_file.write_text(json.dumps({"schema": 1, "machine": "a", "written": "2026-10-22T07:00:00Z", "sessions": {r["id"]: r for r in rows}})); SR.reset()
LIVE_ROW, GONE_ROW = reg_row(PID_LIVE, "alpha-main", "live", ["alpha-main-old"]), reg_row(PID_GONE, "alpha-gone", "retired")
client_cfg = _cfg.CFG.setdefault("client", {}); had_links = client_cfg.get("session_links")
def moved_by(i, who, **kw): return item(i, wrote=now - H, state="doing", needs=[who] if who else [], mover=who, next=f"{who}: build it" if who else "", **kw)
def no_session(items_, env_=None): return [f for f in AC.filing_findings(items_, {}, now, env_ or env())[0] if f["category"] == "mover-no-session"]
ghosts = build(moved_by(40, "alpha-general"),                         # a name no session carries
               moved_by(41, "alpha-main"),                            # the live session
               moved_by(42, "alpha-main-old"),                        # an old name of the live session (its alias)
               moved_by(43, "Alpha-Main"),                            # the live session in another letter case
               moved_by(44, "Oliver"),                                # the person
               moved_by(45, ""),                                      # nobody
               item(46, status="completed", wrote=now - 40 * H, state="doing", needs=["alpha-general"], mover="alpha-general", next="alpha-general: build it", outcome="done"),   # closed
               moved_by(47, "alpha-gone"),                            # a retired row still names its session: known
               moved_by(48, "cse" + "_" + "0123456789abcdef"),        # a cloud session (built in parts: the literal has the shape of a real id)
               moved_by(49, "an outside vendor"))                     # an outside party
client_cfg["session_links"] = str(reg_dir)
try:
    write_registry(LIVE_ROW, GONE_ROW)
    got_ns = [f["id"] for f in no_session(ghosts)]
    check("1d a mover no session carries is a mover-no-session finding, and only that one: not a live session, its alias, the same name in another case, the person, no mover, a closed item, a retired row's name, a cloud session or an outside party",
          got_ns == [BID(40)], got_ns)
    f40 = no_session(ghosts)[0]
    check("1d the evidence names the mover and the item's last write", "alpha-general" in f40["detail"] and f"item last written {AC._stamp(now - H)}" in f40["detail"] and "no live or known session" in f40["detail"], f40)
    check("1d the fix names the project's front agent from its page, and the finding goes to that agent (through the page key, unmarked)",
          f40["fix"] == "set the mover to alpha-main, the project's front agent" and f40["to"] == "alpha-main" and AR.recipient(f40["to"], f40["project"], env(), f40["mover"]) == ("projects/alpha", False), (f40, AR.recipient(f40["to"], f40["project"], env(), f40["mover"])))
    check("1d it is a plain filing finding: the daily run's shape, source code, a fix line, no need of the person", f40["source"] == "code" and f40["owner"] == "alpha-general" and f40["mover"] == "alpha-general"
          and not AC.needs_person("mover-no-session") and AC.FIX["mover-no-session"] and "mover-no-session" in AC.CHECKS_FILING, f40)
    nomain = AR.Env(roles=ROLES, fallback=lambda p: "", builder=lambda p: "alpha-builder", page_of=lambda p: ("", None), deliver=deliver, sessions=lambda: None)
    f40b = no_session(ghosts, nomain)[0]
    check("1d with no front agent to name, the fix asks for a live session and the finding goes to the audit's main agent", f40b["fix"].startswith("name a live session as the mover") and f40b["to"] == _cfg.audit_main(), f40b)
    same_main = AR.Env(roles=ROLES, fallback=lambda p: "alpha-general", builder=lambda p: "alpha-builder", page_of=lambda p: ("", None), deliver=deliver, sessions=lambda: None)
    check("1d a front agent that is the mover itself is no one to set it to", no_session(ghosts, same_main)[0]["fix"].startswith("name a live session"))
    daily_ns, _p, _n = AC.field_findings(ghosts, {}, now, env(), ten_minute=True)
    check("1d the daily run makes none (it is the filing pass's check)", not [d for d in daily_ns if d["category"] == "mover-no-session"], daily_ns)
    clear_state(); r_ns = AR.filing_pass(now=now, items=ghosts, anchors={}, env=env())
    check("1d the pass sends it once, to the front agent's page key, as '<id> · mover-no-session · <evidence> · <fix>'",
          [(to, l.split(" · ")[1]) for to, t, _f in sent for l in t.splitlines() if l.startswith("board#")] == [("projects/alpha", "mover-no-session")] and r_ns["findings"] == 1, (sent, r_ns))
    clear_state()
    real_view = AC._fleet.view
    AC._fleet.view = lambda: type("V", (), {"by_name": staticmethod(lambda present_only=False: {"alpha-general": "00000000-0000-4000-8000-0000000000c1"})})()
    try: known_by_fleet = no_session(ghosts) == []
    finally: AC._fleet.view = real_view
    check("1d a name the fleet's own session files list, that the registry does not hold yet, is known", known_by_fleet)
    # fail open: a registry that does not read (a file torn from the start: a file that read before stands in for up to 30 minutes), no registry file, a lookup that raises
    torn_dir = T / "sessions-links-torn"; (torn_dir / "a").mkdir(parents=True); (torn_dir / "a/session-registry.json").write_text("{ torn")
    client_cfg["session_links"] = str(torn_dir); SR.reset()
    check("1d fail open: a registry file that does not read finds nothing", AC.session_names() is None and no_session(ghosts) == [], AC.session_names())
    empty_dir = T / "sessions-links-none"; empty_dir.mkdir()
    client_cfg["session_links"] = str(empty_dir); SR.reset()
    check("1d fail open: no registry file finds nothing", AC.session_names() is None and no_session(ghosts) == [])
    client_cfg["session_links"] = str(reg_dir); write_registry(LIVE_ROW)
    real_load = AC._sr.load
    AC._sr.load = lambda: (_ for _ in ()).throw(RuntimeError("unreadable"))
    try: raised_none = AC.session_names() is None
    finally: AC._sr.load = real_load
    check("1d fail open: a registry lookup that raises gives no names, so finds nothing", raised_none and AC.check_mover_no_session("alpha-general", None) is False)
    check("1d …and with the registry back it is found again (a retired row's name is then unknown, a live one's still known)", [f["id"] for f in no_session(ghosts)] == [BID(40), BID(47)], [f["id"] for f in no_session(ghosts)])
finally:
    if had_links is None: client_cfg.pop("session_links", None)
    else: client_cfg["session_links"] = had_links
    SR.reset(); clear_state()
check("1d with no registry at all (no store configured) nothing is found for an unknown mover", no_session(ghosts) == [])

# ---- 1e. title-cut: a stored subject that ends cut is a finding that asks the mover for the whole short title
def titled(i, subject, desc="- Goal: Make the export finish before the queue change lands on every box\n- It lives in the export unit", status="open"):
    k, d = clean(i) if status == "open" else item(i, status=status)
    d["subject"] = subject; d["description"] = desc
    return k, d
tc_items = build(titled(70, "[home] Make the export finish before the queue change lands on every …"),
                 titled(71, "Make the export finish before the queue change..."),
                 titled(72, "[home] Make the export finish before the queue change lands"),
                 titled(73, "[home] Make the export finish... then check it"),
                 titled(74, "[home] Make the export finish before the queue change lands on every …", status="completed"))
fs, _fl = AC.filing_findings(tc_items, {}, now, env())
tc = [f for f in fs if f["category"] == "title-cut"]
check("1e a stored subject that ends in an ellipsis or in dots is a title-cut finding; a whole title, dots inside one and a closed item are none", sorted(f["id"] for f in tc) == [BID(70), BID(71)], cats(fs))
f70 = next(f for f in tc if f["id"].endswith("70"))
check("1e the evidence quotes the stored title and the whole title the item's own words give, and the fix asks for the whole short title", "ends cut" in f70["detail"] and "Make the export finish before the queue change lands on every …" in f70["detail"]
      and "every box" in f70["detail"] and "whole short title" in f70["fix"] and f70["mover"] == f70["owner"] and f70["source"] == "code", f70)
check("1e title-cut is a filing category with a fix and needs no decision of the person", "title-cut" in AC.CHECKS_FILING and AC.FIX["title-cut"] and not AC.needs_person("title-cut"), None)
clear_state(); r_tc = AR.filing_pass(now=now, items=tc_items, anchors={}, env=env())
lines_tc = [l for _to, t, _f in sent for l in t.splitlines() if l.startswith("board")]
check("1e the pass sends the finding to the mover as '<id> · title-cut · <evidence> · <fix>', one line per item", sorted(l.split(" · ")[1] for l in lines_tc if l.split(" · ")[0] in (BID(70), BID(71))) == ["title-cut", "title-cut"] and r_tc["findings"] >= 2, (sent, r_tc))

# ---- 1e2. owner-english: an open decision on his move that still has strings with no Korean some minutes after its last write is told
from stackshot.service import translate as _tr
def decision(i, ago_s=H, **kw):
    kw.setdefault("needs", ["decision"])
    return item(i, wrote=now - ago_s, state="your-call", mover="Oliver", ask="Decide: whether to ship the sample schema today · Recommend: Approve · Stakes: the demo waits · By: no date",
                options=[{"label": "Approve", "line": "Ship the sample schema now", "recommended": True}, {"label": "Decline", "line": "Wait another week for it", "recommended": False}], **kw)
oe_items = build(decision(80), decision(81, ago_s=60), decision(82), doing(83, 1))
def told(): return sorted(f["id"] for f in AC.filing_findings(oe_items, {}, now, env())[0] if f["category"] == "owner-english")
had_cfg = _cfg.CFG
try:
    check("1e2 with translation off nothing is told", told() == [], told())
    _cfg.CFG = {**had_cfg, "translate": {"enabled": True, "daily_cap_usd": 1}}
    check("1e2 a decision on his move with no Korean is told; one written a minute ago and an item not on his move are not", told() == [BID(80), BID(82)], told())
    with _tr._cache("a82") as c:
        for source in _tr.missing_shown("a82", oe_items["a82"]):
            c["strings"][_tr.key(source)] = "stored"
    check("1e2 a decision whose strings are all stored is not told", told() == [BID(80)], told())
    check("1e2 owner-english is a filing category with a fix and needs no decision of the person", "owner-english" in AC.CHECKS_FILING and AC.FIX["owner-english"] and not AC.needs_person("owner-english"), None)
finally:
    _cfg.CFG = had_cfg
    clear_state()

# ---- 1f. pr-ended: an open item whose named pull request merged or closed ten or more minutes ago is a finding
from stackshot.anchors import merge_log as _mlog; from stackshot.github import pr_state as _prstate
def pr_url(n): return f"https://github.com/acme/widgets/pull/{n}"
def merged_min_ago(n, mins): _mlog.append({"ts": now - mins * 60, "repo": "acme/widgets", "n": n, "refs": []})
merged_min_ago(801, 11); merged_min_ago(802, 9); merged_min_ago(803, 11); merged_min_ago(806, 8 * 24 * 60)
_prstate.reset(); _prstate._store("acme/widgets#804", {"next": now + 600, "back": 0.0, "err": "", "merged": False, "dead": "its pull request was closed without being merged", "closed_at": now - 12 * 60})
_prstate._store("acme/widgets#805", {"next": now + 600, "back": 0.0, "err": "", "merged": False, "seen": now})      # still open: no end
pe_items = build(clean(80), clean(81), clean(82), item(83, status="completed", wrote=now - 40 * H, state="doing", needs=["home-agent"], next="home-agent: build it", outcome="done"), clean(84), clean(85), clean(86), clean(87))
pe_anchors = {"projects/alpha": [{"url": pr_url(801), "items": ["a80"]}, {"url": pr_url(802), "items": ["a81"]}, {"url": pr_url(803), "items": ["a83"]}, {"url": pr_url(804), "items": ["a84"]},
                                 {"url": pr_url(805), "items": ["a85"]}, {"url": pr_url(806), "items": ["a86"]}, {"url": "https://github.com/acme/widgets/issues/801", "items": ["a87"]}]}
fs, _fl = AC.filing_findings(pe_items, pe_anchors, now, env())
pe = [f for f in fs if f["category"] == "pr-ended"]
check("1f an open item whose pull request merged 11 minutes ago, or closed unmerged 12 minutes ago, is a pr-ended finding; 9 minutes ago, a closed item, a pull request still open, one ended over a week ago and an issue are none",
      sorted(f["id"] for f in pe) == [BID(80), BID(84)], cats(fs))
f80 = next(f for f in pe if f["id"] == BID(80))
check("1f the evidence names the pull request and how long ago it ended, to the item's mover", "acme/widgets#801" in f80["detail"] and "11 min ago" in f80["detail"] and f80["mover"] == f80["owner"] and f80["source"] == "code", f80)
check("1f pr-ended is a filing category with a fix and needs no decision of the person", "pr-ended" in AC.CHECKS_FILING and AC.FIX["pr-ended"] and not AC.needs_person("pr-ended"), None)
fs9, _fl = AC.filing_findings(pe_items, pe_anchors, now - 120, env())
check("1f two minutes earlier the 11-minute merge is 9 minutes old and no finding", BID(80) not in [f["id"] for f in fs9 if f["category"] == "pr-ended"], cats(fs9))
# the mover's (or a member's) write after the end, the stamp writes.record_mover_write keeps, answers the finding; who last wrote the item does not, and a later end flags again (who is stamped: recycle_scenario 5)
def ended_ids(its, anch): return [f for f in AC.filing_findings(its, anch, now, env())[0] if f["category"] == "pr-ended"]
merged_min_ago(807, 30); merged_min_ago(808, 11)
one = {"projects/alpha": [{"url": pr_url(807), "items": ["a88"]}]}
two = {"projects/alpha": [{"url": pr_url(807), "items": ["a88"]}, {"url": pr_url(808), "items": ["a88"]}]}
answered = build(item(88, wrote=now - 5 * 60, state="doing", needs=["home-agent"], next="home-agent: release it"))
check("1f an item someone wrote after its pull request ended, with no stamp of its mover, stays a finding", len(ended_ids(answered, one)) == 1, ended_ids(answered, one))
answered["a88"]["mover_wrote_at"] = now - 20 * 60
check("1f an item its mover wrote after its pull request ended has answered, whoever wrote it last", not ended_ids(answered, one), ended_ids(answered, one))
later = ended_ids(answered, two)
check("1f another named pull request that ends after that write is a finding again, and names only it", len(later) == 1 and "acme/widgets#808" in later[0]["detail"] and "#807" not in later[0]["detail"], later)
_prstate.reset()

# ---- 1f. check-unread: a done check the server could not read for a stretch (the record the minute pass keeps in <state>/checks.json) is a finding to the mover, once per stretch
CK = "delivered home-front m-00000050"
def unread_rec(since, n=30, check=CK, why="sala cannot find the message in the sender's transcript, so the reply can never read as drawn"):
    return {"err": "", "at": now, "check": check, "unread": why, "since": since, "n": n}
def write_checks(**recs): (T / "state/checks.json").write_text(json.dumps({"items": recs, "github": {}}))
u_items = build(clean(80, check=CK), clean(81, check=CK), clean(82, check="unit_active x.service"), clean(83, check=CK), clean(84, check=CK), clean(85, check=CK, ), item(86, status="completed", wrote=now - H, outcome="done", check=CK))
write_checks(a80=unread_rec(now - 1800), a81={"err": "", "at": now}, a82=unread_rec(now - 1800, check=CK), a83=unread_rec(now - 120, n=2), a84=unread_rec(now - 1800, n=1), a86=unread_rec(now - 1800))
fs, _fl = AC.filing_findings(u_items, {}, now, env())
ur = [f for f in fs if f["category"] == "check-unread"]
check("1f a check that has been unreadable for a stretch is one finding; a readable one, a record of another check, a stretch of minutes, one pass and a closed item are none", sorted(f["id"] for f in ur) == [BID(80)], cats(fs))
check("1f it names the check, how long and why in plain words, and goes to the item's mover", ur and ur[0]["mover"] == "home-agent" and CK in ur[0]["detail"] and "30 minutes" in ur[0]["detail"] and "transcript" in ur[0]["detail"] and ur[0]["fix"] and ur[0]["source"] == "code", ur)
check("1f check-unread is a filing category with a fix, needs no decision of the person and is sent once", "check-unread" in AC.CHECKS_FILING and AC.FIX["check-unread"] and not AC.needs_person("check-unread") and "check-unread" in AR.ONCE, None)
def unread_lines(): return [l for _to, t, _f in sent for l in t.splitlines() if "check-unread" in l]
clear_state(); write_checks(a80=unread_rec(now - 1800))
AR.filing_pass(now=now, items=u_items, anchors={}, env=env())
check("1f the pass sends it to the mover once", len(unread_lines()) == 1 and sent[0][0] == "home-agent", sent)
AR.filing_pass(now=now + 600, items=u_items, anchors={}, env=env()); AR.filing_pass(now=now + 14 * H, items=u_items, anchors={}, env=env())
check("1f a later pass, the same stretch hours on, sends nothing more (no reminder, no escalation)", len(unread_lines()) == 1, sent)
write_checks(a80={"err": "", "at": now + 700}); AR.filing_pass(now=now + 700, items=u_items, anchors={}, env=env())
write_checks(a80=unread_rec(now + 800)); AR.filing_pass(now=now + 800 + 900, items=u_items, anchors={}, env=env())
check("1f once the check reads again and then stops reading, the new stretch is sent afresh", len(unread_lines()) == 2, sent)

# ---- 2. the words of next
alive =lambda nxt: item(20, wrote=now - H, state="doing", needs=["home-agent"], next=nxt)[1]
ww = lambda it: AC.wait_words(it, None, now)
check("2 a precise line is a hit, and the broad words are left out of the answer", ww(alive("home-agent: wait for the PR to merge, then ship it when green"))[0] and ww(alive("home-agent: wait for the PR to merge, then ship it when green"))[1] == [])
check("2 the broad words alone: when, once, after and until, each once, in the list's order", ww(alive("home-agent: ship it when green\nhome-agent: do it after the review, once built, until done"))[1] == ["when", "once", "after", "until"], ww(alive("home-agent: ship it when green\nhome-agent: do it after the review, once built, until done")))
check("2 a negation passes", ww(alive("home-agent: no waiting for a slot, run it now")) == ([], []), ww(alive("home-agent: no waiting for a slot, run it now")))
check("2 a waiting item has none (its next is the record of its wait)", ww(item(21, wrote=now - H, state="blocked", needs=["home-agent"], after=["a6"], next="home-agent: waiting for the build when it closes")[1]) == ([], []))
check("2 a closed item has none", ww(item(22, status="completed", wrote=now - H, state="doing", next="home-agent: wait for it", outcome="done")[1]) == ([], []))
from stackshot.web import server
from stackshot.service import audit_ticks as audit_ticks_svc
from stackshot.service import wait_fixes as _wait_fixes_svc
from stackshot.service import messaging as _messaging
from fastmcp.exceptions import ToolError
from stackshot.web.tools import get as _wt_get
_cfg.CFG["audit"]["mode"] = "script"
(T / "store/a/30.json").write_text(json.dumps(item(30, wrote=now - H, state="doing", needs=["home-agent"], next="home-agent: ship it when the build is green")[1]))
g = _wt_get.stackshot_get("a30")
check("2 get carries the note for the broad words, read from next (the flag is stored nowhere)", "flag: next uses when, words that can hide a wait" in g and "model_flags" not in json.loads((T / "store/a/30.json").read_text())["metadata"], g[-400:])
(T / "store/a/31.json").write_text(json.dumps(item(31, wrote=now - H, state="doing", needs=["home-agent"], next="home-agent: build it now", model_flags={"next_wait_words": ["when"]})[1]))
check("2 …a flag an older write stored is ignored: no words, no note", "flag: next uses" not in _wt_get.stackshot_get("a31"))
for p in (T / "store/a").glob("*.json"): p.unlink()

# ---- 3. the pass
clear_state()
pass_items = build(*[(k, v) for k, v in rules.items() if k in ("a1", "a2", "a3", "a4", "a5", "a6")])
r1 = AR.filing_pass(now=now, items=pass_items, anchors={}, env=env())
by_to = {to: text for to, text, fyi in sent}
check("3 findings go to their movers, one message per recipient; a stuck-elsewhere one to the session whose step it is", set(by_to) == {"home-agent", "ops-other"} and len(sent) == 2 and "board#1 · stuck-elsewhere" in by_to["ops-other"]
      and sum(1 for l in by_to["home-agent"].splitlines() if l.startswith("board#")) == 5, sent)
check("3 …headed as a filing check, lines as '<id> · <check> · <evidence> · <fix>'", all(re.match(r"\[stackshot\] Filing check \d{4}-\d{2}-\d{2} \d{2}:\d{2} \S+: \d+ item\(s\) for you", t) for t in by_to.values())
      and all(len(l.split(" · ")) == 4 for t in by_to.values() for l in t.splitlines() if l.startswith("board#")), by_to)
check("3 …no message for the flag, the clean item, and none to the project's summary", not any("board#5" in t or "board#6" in t for t in by_to.values()) and not any(to == "projects/example" for to, _t, _f in sent), sent)
check("3 the result counts them", r1["findings"] == 6 and r1["fresh"] == 6 and r1["repeats"] == 0 and r1["flags"] == 1 and r1["open"] == 6 and len(r1["sent"]) == 2, r1)
fp = T / "state/audit/filing.json"
frec = json.loads(fp.read_text())
check("3 the record is <state>/audit/filing.json: findings with their sent stamps, the flags, the messages, shaped like a run record's findings",
      fp.exists() and len(frec["findings"]) == 6 and all(f.get("sent") for f in frec["findings"]) and frec["flags"][0]["id"] == "board#5" and frec["items_read"] == 6 and frec["repeats"] == 0 and len(frec["messages"]) == 2, frec)
check("3 it is no run record: runs, last and status see none of it", audit.runs() == [] and audit.last() is None and audit.status()["last"] is None)
sent.clear()
r2 = AR.filing_pass(now=now + 600, items=pass_items, anchors={}, env=env())
check("3 a second pass ten minutes on sends nothing: the same findings are not sent again while their items are unwritten", sent == [] and r2["fresh"] == 0 and r2["repeats"] == 6, (sent, r2))
frec2 = json.loads(fp.read_text())
check("3 …and the record keeps the first send's stamps", {f["id"]: f["sent"] for f in frec2["findings"]} == {f["id"]: f["sent"] for f in frec["findings"]} and frec2["repeats"] == 6, frec2["findings"])
fresher = dict(pass_items); k, d = doing(4, 1, nxt="home-agent: waiting for the build, still"); d["written_at"] = time.time() + 60; fresher[k] = d
r3 = AR.filing_pass(now=now + 1200, items=fresher, anchors={}, env=env())
check("3 a write to the item sends its finding again, and only that one", r3["fresh"] == 1 and [to for to, _t, _f in sent] == ["home-agent"] and sent[0][1].count("board#") == 1 and "board#4 · reads-as-wait" in sent[0][1], (r3, sent))
sent.clear()
gone = {k: v for k, v in pass_items.items() if k != "a2"}
AR.filing_pass(now=now + 1800, items=gone, anchors={}, env=env())
check("3 a finding that ended is dropped from the record", "board#2" not in {f["id"] for f in json.loads(fp.read_text())["findings"]} and sent == [], json.loads(fp.read_text())["findings"])
AR.filing_pass(now=now + 2400, items=pass_items, anchors={}, env=env())
check("3 …and sent afresh when it comes back", len(sent) == 1 and sent[0][0] == "home-agent" and "board#2 · board checks" in sent[0][1], sent)

# recipients: as the daily run sends them
clear_state()
front = build(item(9010, wrote=now - H, state="parked", needs=["alpha-main"], hold=True, mover="alpha-main", next="alpha-main: later"),
              item(9040, wrote=now - H, state="parked", needs=["home-nobody"], hold=True, mover="home-nobody", next="home-nobody: later"),
              item(9032, wrote=now - H, state="parked", needs=["decision"], hold=False, mover="Oliver", next="Oliver: pick"))
AR.filing_pass(now=now, items=front, anchors={}, env=env())
text_to = lambda to: "\n".join(t for t_, t, _f in sent if t_ == to)
check("3 a front agent's finding goes to the project's page key, unmarked, and not to the front agent", "board#9010" in text_to("projects/alpha") and "board#9010" not in text_to("alpha-main")
      and not text_to("projects/alpha").startswith("[for Oliver]"), sent)
check("3 …the owner's own item (a filing defect: it asks nothing of him) goes to the project's builder, unmarked, and to no -main agent; an unknown mover's finding goes to that name, as the daily run sends it",
      "board#9032" in text_to("alpha-builder") and not text_to("alpha-builder").startswith("[for Oliver]") and text_to("alpha-main") == "" and "board#9040" in text_to("home-nobody"), sent)

# a daily run in progress, a dry run
clear_state()
(T / "state/audit/run-2026-11-03-050000.json").write_text(json.dumps({"started": now - 60, "finished": None, "findings": []}))
rs = AR.filing_pass(now=now, items=pass_items, anchors={}, env=env())
check("3 a daily run in progress: the pass skips, sends nothing and writes nothing", rs == {"skipped": "a daily run is in progress"} and sent == [] and not fp.exists(), rs)
clear_state()
rd = AR.filing_pass(now=now, items=pass_items, anchors={}, env=env(), dry=True)
check("3 a dry run lists the findings and the flags and sends and writes nothing", rd["dry"] is True and len(rd["detail"]) == 6 and len(rd["flag_detail"]) == 1 and sent == [] and not fp.exists(), rd.keys())
(T / "state/audit/run-2026-11-03-050000.json").write_text(json.dumps({"started": now - 60, "finished": None, "findings": []}))
check("3 …and a dry run is never refused for a running one", AR.filing_pass(now=now, items=pass_items, anchors={}, env=env(), dry=True)["dry"] is True)
clear_state()

# a delivery that fails is not recorded as sent: the next pass sends it again
failing = lambda to, text, fyi=False: (False, "[500] down")
AR.filing_pass(now=now, items=pass_items, anchors={}, env=env(deliver=failing))
check("3 a message no one received leaves its findings without a send stamp, so the next pass tries again", not any(f.get("sent") for f in json.loads(fp.read_text())["findings"] if f["id"] in ("board#2", "board#3", "board#4")), json.loads(fp.read_text())["findings"][:2])
sent.clear()
AR.filing_pass(now=now + 600, items=pass_items, anchors={}, env=env())
check("3 …and it is sent then", len(sent) >= 1 and sum(t.count("board#") for _to, t, _f in sent) >= 4, sent)

# ---- 4. the server's tick
clear_state()
for k, v in pass_items.items(): (T / f"store/a/{k[1:]}.json").write_text(json.dumps(v))
msgs = []
real_msg = _messaging._message
_messaging._message = lambda to, text, sender, auth="", origin="", fyi=False: (msgs.append((to, text, sender, auth, origin, fyi)), "delivered to " + to)[1]
_cfg.CFG["audit"]["enabled"] = False
check("4 the tick stands still while the audit is off", audit_ticks_svc._filing_tick() is None and msgs == [])
_cfg.CFG["audit"]["enabled"] = True; _cfg.CFG["audit"]["mode"] = "agent"
check("4 …and in agent mode (the rollback)", audit_ticks_svc._filing_tick() is None and msgs == [])
_cfg.CFG["audit"]["mode"] = "script"
res = audit_ticks_svc._filing_tick()
check("4 with the audit on it runs the pass over the store and sends through the server's own message function, as the audit's sender, from a script (not as a session)",
      res is not None and res["findings"] >= 3 and msgs and all(m[2] == "stackshot audit" and m[3] == "server" and m[4] == os.uname().nodename and m[5] is False for m in msgs), (res, msgs[:1]))
check("4 …the findings it sent are on the record", fp.exists() and len(json.loads(fp.read_text())["findings"]) == res["findings"] and res["sent"], res)
msgs.clear()
audit_ticks_svc._filing_tick()
check("4 the next tick sends nothing new", msgs == [])
seen_env = []
from stackshot.audit import audit_run as _AR4
real_filing_pass = _AR4.filing_pass
_AR4.filing_pass = lambda **kw: (seen_env.append(kw.get("env")), {"findings": 0})[1]
try:
    audit_ticks_svc._filing_tick()
finally:
    _AR4.filing_pass = real_filing_pass
check("4 the tick hands the pass the server's wait-end fix and facts (wait_end.py), as it hands the front-step and park functions",
      len(seen_env) == 1 and seen_env[0].wait_end is _wait_fixes_svc._wait_end_fix and seen_env[0].wait_facts is _wait_fixes_svc._wait_end_facts and seen_env[0].wake_park is _wait_fixes_svc._wake_park)
check("4 …and the server's outside park (audit/outside_park.py), the same way", len(seen_env) == 1 and seen_env[0].outside_park is _wait_fixes_svc._outside_park)
def refuse(*a, **k): raise ToolError("Refused: nobody by that name")
_messaging._message = refuse
check("4 a refusal is a failed delivery (False and the refusal's words), as the message route's 400 is", _messaging._filing_deliver("x", "t") == (False, "Refused: nobody by that name"))
_messaging._message = real_msg

if fails:
    print(f"\n{len(fails)} of {len(ran)} checks failed"); sys.exit(1)
print(f"ok: filing scenario, {len(ran)} checks")
