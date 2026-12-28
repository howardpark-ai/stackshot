"""Snapshot of who an update tells after it has saved, in what order and with what (stackshot/service/update_tell.py) — made-up items in a scratch store, the real update tool's write, no live store, no network, no server socket.

Every notice, page debt and publish is replaced by a stand-in that records its call and answers a marker, so each case keeps the calls in their order with their arguments, and the lines of the reply that carry a marker.
A changed call or line fails. After a change that is meant, record again and read the diff:  tests/run-suite update_tell --write

    tests/run-suite update_tell        → exit 0 / 1"""
import contextlib, datetime, io, json, logging, os, pathlib, re, sys, time

SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _scratch, _instance, _env

tmp = _scratch.mkdtemp(prefix="updatetell-"); T = pathlib.Path(tmp)
toml = _instance.apply(_instance.base_toml(), owner=True)
toml = toml.replace('session_links = "~/.local/state/salamander/fleet"', 'session_links = ""', 1); assert 'session_links = ""' in toml
for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"),
                 ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"), ("project_touch", f"{tmp}/touch"), ("rules", f"{tmp}/RULES.md"), ("timezone", "Asia/Dubai")):
    toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
toml, n = re.subn(r'(?m)^transcripts = .*$', f'transcripts = ["{tmp}/transcripts"]', toml); assert n == 1   # never the host's transcripts
(T / "stackshot.toml").write_text(toml, encoding="utf-8")
(T / "RULES.md").write_text("# rules\n\n" + "- a rule the connector serves, long enough to count as a rulebook.\n" * 20, encoding="utf-8")
os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off", STACKSHOT_FLEET_DIR=f"{tmp}/fleet"); os.environ.pop("STACKSHOT_URL", None)
for d in ("store/a", "store/g", "fleet/a", "state/anchor-hub", "brain/projects", "transcripts/-srv-demo"): (T / d).mkdir(parents=True)

NAMES = ("home-front", "team-back", "team-other")
U = {n: f"00000000-0000-4000-8000-00000000000{i}" for i, n in enumerate(NAMES, 1)}
(T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "testbox", "claude": "1.0.0"}))
(T / "fleet/a/sessions.json").write_text(json.dumps({u: {"name": n, "machine": "a"} for n, u in U.items()}))
(T / "store/projects.json").write_text(json.dumps({"pages": {"projects/alpha": {"title": "x", "name": "x", "org": "home", "tags": [], "type": "project", "session": "home-front", "status": "active",
                                                            "board": [], "board_open": 0, "agents": {"home-front": "the front", "team-back": "the back", "team-other": "another"}, "back_agents": {"team-back": "the back", "team-other": "another"}}}}))
(T / "brain/projects/alpha.md").write_text("---\ntitle: Alpha\ndisplay-name: home-front\nagents:\n  home-front: the front\n  background:\n    team-back: the back\n    team-other: another\n---\n\n# Alpha\n")
(T / "store/next-id").write_text("900"); (T / "store/anchors.json").write_text("{}")

sys.path.insert(0, STACK); logging.disable(logging.INFO)
from stackshot.web import server  # noqa: E402,F401  — fills every hook table, as the running server does
from stackshot.web import page_debts as _web_page_debts, publish as _web_publish  # noqa: E402
from stackshot.anchors import anchor_sweep  # noqa: E402
from stackshot.service import item_read, telling, update, wakes  # noqa: E402
import _refusal_record  # noqa: E402
_env.no_publish()

CALLS: list = []
SAY: dict = {}      # per case: what a stand-in answers, or the error it raises


def plain(v):
    if isinstance(v, dict):
        return "<item>" if "metadata" in v else {k: plain(x) for k, x in v.items()}
    if isinstance(v, (list, tuple)):
        return [plain(x) for x in v]
    if callable(v):
        return "<call>"
    if isinstance(v, str):
        for n, u in U.items():
            v = v.replace(u, f"<{n}>")
    return v


def stand_in(owner, name, answer):
    def f(*a, **k):
        CALLS.append(f"{name} " + json.dumps([plain(list(a)), plain(k)], sort_keys=True, ensure_ascii=False))
        got = SAY.get(name, answer)
        if isinstance(got, Exception):
            raise got
        if name == "tell_owner" and SAY.get("heard"):
            k["heard"].append(SAY["heard"])
        return got
    setattr(owner, name, f)


for name in ("tell_owner", "tell_observers", "mentions_reply", "tell_handback", "tell_needed", "tell_decided", "tell_owner_change", "handoff_notify", "pilot_relay", "writer_charge", "quiet_line"):
    stand_in(telling, name, f"\n<{name}>")
stand_in(telling, "tell_owner_close", "")
stand_in(telling, "pilot_charge", ("", ""))
stand_in(wakes, "release_after", [])
stand_in(anchor_sweep, "on_close", "\n<on_close>")
stand_in(anchor_sweep, "reopen_note", "\n<reopen_note>")
stand_in(item_read, "_scoped_anchors", [])
stand_in(_web_page_debts, "_owed_mark", None)
stand_in(_web_page_debts, "_writer_owes", False)
stand_in(_web_publish, "_publish", None)
_web_page_debts._owing_note = lambda debtor: ""

DESC = "- Goal: a thing that works\n- It lives here\n- Done when done"
ASK = "Decide: ship the export now · Recommend: yes · Stakes: a week of delay · By: no date"
CLOSE = {"status": "completed", "outcome": "done", "reason": "it shipped", "outcome_text": "- It shipped"}
rec = _refusal_record.Recorder(tmp, 4 * 3600.0)


def case(name, kwargs, say=None, sender="home-front", status="open", owner="home-front", **meta):
    """One made-up item, one update of it: the calls made after the save, in order, and the marked lines of the reply."""
    i = rec.new_id()
    base = {"owner": U[owner], "project": "projects/alpha", "next": f"{owner}: do the thing"}
    base.update(meta)
    past = time.time() - 10 * 86400
    (T / f"store/a/{i}.json").write_text(json.dumps({"id": str(i), "subject": f"item {i}", "description": DESC, "status": status,
                                                     "updated": past, "state_updated": past, "confirmed": past, "metadata": base}))
    CALLS.clear(); SAY.clear(); SAY.update(say or {})
    before, err = len(rec.failed), io.StringIO()
    with contextlib.redirect_stderr(err):
        out = rec._run(name, lambda: update.update_item(f"a{i}", sender=sender, **kwargs))
    if out is not _refusal_record.BROKEN and len(rec.failed) == before:
        lines = str(out).split("\n")
        if not lines[0].startswith("updated "):
            rec.failed.append(name); print(f"BROKEN {name}: the write did not go through: {out}")
            return
        kept = [ln for ln in lines if ln.startswith("<") or ln.startswith("(a") and "released" in ln]
        said = [ln for ln in err.getvalue().split("\n") if ln.startswith("owner: ")]
        rec.cases[name] = rec._lines("\n".join([*CALLS, "reply:", *kept, *said]), True)


KEEPER = (U["team-back"], "name")
# ---- the page debt
case("page/a filing write charges nothing", {"priority": "p1"})
case("page/no keeper, the debt is marked alone", {"description": DESC + "\n- More"})
case("page/keeper hears a text change", {"description": DESC + "\n- More"}, {"pilot_charge": KEEPER})
case("page/keeper who moves the item is not told of text alone", {"description": DESC + "\n- More"}, {"pilot_charge": (U["home-front"], "name")})
case("page/keeper who moves the item hears a status", {"status": "open"}, {"pilot_charge": (U["home-front"], "name")})
case("page/writer owes, only next changed", {"next": "home-front: do the next thing", "done": [1]}, {"pilot_charge": KEEPER, "_writer_owes": True})
case("page/writer owes, description changed", {"description": DESC + "\n- More"}, {"pilot_charge": KEEPER, "_writer_owes": True})
case("page/a keeper past the grace is not the writer's debt", {"description": DESC + "\n- More"}, {"pilot_charge": (U["team-back"], "grace"), "_writer_owes": True})
PARK = (datetime.date.today() + datetime.timedelta(days=30)).isoformat()
case("page/parked", {"hold": True, "wake": PARK, "wait_basis": f"the export window ends {PARK}"}, {"pilot_charge": KEEPER})
case("page/unparked", {"clear_hold": True}, {"pilot_charge": KEEPER}, hold=True, wake="2031-01-01")
case("page/completed", CLOSE, {"pilot_charge": KEEPER})
case("page/writer owes a close with anchors of its own", CLOSE, {"pilot_charge": KEEPER, "_writer_owes": True, "_scoped_anchors": ["x"], "pilot_relay": ""})
case("page/writer owes a close, the keeper takes the anchors notice", CLOSE, {"pilot_charge": KEEPER, "_writer_owes": True, "_scoped_anchors": ["x"]})
# ---- a close and a reopen
case("close/every teller", CLOSE, {"release_after": ["a901"]})
case("close/two released", CLOSE, {"release_after": ["a901", "a902"]})
case("reopen/every teller", {"status": "open", "next": "home-front: do it again"}, status="completed")
# ---- needs
case("needs/a decision is told to the mover", {"needs": "decision", "ask": ASK}, sender="team-back")
case("needs/a newly named session", {"needs": "team-other"})
case("needs/decided", {"needs": "team-other"}, needs=["decision", "team-back"], ask=ASK)
# ---- the mover's own lines
case("mover/heard by the decision notice", {"needs": "decision", "ask": ASK}, {"heard": U["home-front"]}, sender="team-back")
case("mover/the close line replaces the quiet one", CLOSE, {"tell_owner_close": "\n<tell_owner_close>", "tell_owner": "\n<quiet_line>"}, sender="team-back")
case("mover/a change that went to the page replaces the quiet one", CLOSE, {"tell_owner": "\n<quiet_line>", "tell_owner_change": "\n<the notice went to the page>"}, sender="team-back")
case("mover/the quiet line is said once", CLOSE, {"tell_owner": "\n<quiet_line>", "tell_owner_change": "\n<quiet_line>"}, sender="team-back")
case("mover/a quiet change on its own stays", {"next": "team-back: do the next thing"}, {"tell_owner_change": "\n<quiet_line>"}, sender="team-back")
# ---- a notice that fails never fails the write
case("fails/hand-back", {"next": "home-front: do the next thing", "done": [1]}, {"tell_handback": RuntimeError("boom")})
case("fails/close line", {"next": "home-front: do the next thing", "done": [1]}, {"tell_owner_close": RuntimeError("boom")})
case("fails/change line", {"next": "home-front: do the next thing", "done": [1]}, {"tell_owner_change": RuntimeError("boom")})

GOLDEN = pathlib.Path(SCR) / "update_tell.snapshot.json"
if rec.failed:
    print(f"update_tell: {len(rec.failed)} broken cases"); sys.exit(1)
if "--write" in sys.argv[1:]:
    GOLDEN.write_text(json.dumps(rec.cases, indent=1, sort_keys=True, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"update_tell: written — {len(rec.cases)} cases"); sys.exit(0)
gold = json.loads(GOLDEN.read_text(encoding="utf-8"))
fails = [f"a golden case that no longer runs: {n}" for n in sorted(gold.keys() - rec.cases.keys())] + [f"a case with no golden record: {n}" for n in sorted(rec.cases.keys() - gold.keys())]
for n in sorted(rec.cases.keys() & gold.keys()):
    if gold[n] != rec.cases[n]:
        fails.append(f"the calls changed, case {n}\n    golden: {gold[n]}\n    now:    {rec.cases[n]}")
for f in fails:
    print(f"FAIL {f}")
if fails:
    sys.exit(1)
print(f"update_tell: ok — {len(rec.cases)} cases")
