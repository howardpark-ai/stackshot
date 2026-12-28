"""Snapshot of how an update stores the wait it leaves, after every gate (stackshot/service/update_wait_store.py) — made-up items in a scratch store, the real update tool's write, no live store, no network, no server socket.

Each case makes one update and keeps the refusal or the reply's notes, and the wait fields the item holds after it. A changed answer fails. After a change that is meant, record again and read the diff:
tests/run-suite update_wait_store --write

    tests/run-suite update_wait_store        → exit 0 / 1"""
import contextlib, io, json, logging, os, pathlib, re, sys, time

SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _scratch, _instance, _env

tmp = _scratch.mkdtemp(prefix="waitstore-"); T = pathlib.Path(tmp)
toml = _instance.apply(_instance.base_toml(), owner=True)
_env.write(tmp, toml, transcripts=("transcripts",))
for d in ("store/a", "store/g", "fleet/a", "state/anchor-hub", "brain/projects", "transcripts/-srv-demo"): (T / d).mkdir(parents=True)

NAMES = ("home-front", "team-back", "team-other")
U = {n: f"00000000-0000-4000-8000-00000000000{i}" for i, n in enumerate(NAMES, 1)}
(T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "testbox", "claude": "1.0.0"}))
(T / "fleet/a/sessions.json").write_text(json.dumps({u: {"name": n, "machine": "a"} for n, u in U.items()}))
(T / "store/projects.json").write_text(json.dumps({"pages": {"projects/alpha": {"title": "x", "name": "x", "org": "home", "tags": [], "type": "project", "session": "home-front", "status": "active",
                                                            "board": [], "board_open": 0, "agents": {"home-front": "the front", "team-back": "the back", "team-other": "another"}, "back_agents": {"team-back": "the back", "team-other": "another"}}}}))
(T / "brain/projects/alpha.md").write_text("---\ntitle: Alpha\ndisplay-name: home-front\nagents:\n  home-front: the front\n  background:\n    team-back: the back\n    team-other: another\n---\n\n# Alpha\n")
(T / "store/next-id").write_text("900"); (T / "store/anchors.json").write_text("{}")
(T / "store/a/901.json").write_text(json.dumps({"id": "901", "subject": "the item waited for", "description": "- Goal: done first", "status": "open", "updated": time.time(), "metadata": {"owner": U["team-back"], "project": "projects/alpha", "next": "team-back: finish"}}))

sys.path.insert(0, STACK); logging.disable(logging.INFO)
from stackshot.web import server  # noqa: E402,F401  — fills every hook table, as the running server does
from stackshot.web import page_debts as _web_page_debts  # noqa: E402
from stackshot.service import update  # noqa: E402
from stackshot.waits import handoff as _ho  # noqa: E402
import _refusal_record  # noqa: E402
_env.no_publish()
_web_page_debts._owing_note = lambda debtor: ""

DESC = "- Goal: a thing that works\n- It lives here\n- Done when done"
ASK = "Decide: ship the export now · Recommend: yes · Stakes: a week of delay · By: no date"
FRONT, BACK, OTHER = "home-front", "team-back", "team-other"
KEPT = ("until", "wake", "ask_by", "wait_kind", "wait_anchor", "wait_event", "wait_mode", "waits", "after", "hold", "wait_basis", "until_server", "needs", "mover", "check")
rec = _refusal_record.Recorder(tmp, 4 * 3600.0)
NEAR, FAR, LATER = rec.day(2), rec.day(4), rec.day(6)


def stored(i):
    meta = json.loads((T / f"store/a/{i}.json").read_text())["metadata"]
    kept = {k: meta[k] for k in KEPT if k in meta}
    if "wait_basis" in kept:
        kept["wait_basis"] = {k: v for k, v in kept["wait_basis"].items() if k != "at"}      # the moment it was written
    if "hold_set" in meta:
        kept["hold_set"] = "set"
    return "stored: " + json.dumps(kept, sort_keys=True, ensure_ascii=False).replace(U[FRONT], "<front>").replace(U[BACK], "<back>")


def case(name, kwargs, sender=FRONT, fails=False, **meta):
    """One made-up item, one update of it: the refusal or the reply's notes, and the wait the item holds after. `fails`: the reading of the hand-off raises."""
    i = rec.new_id()
    base = {"owner": U[FRONT], "project": "projects/alpha", "next": f"{FRONT}: do the thing"}
    base.update(meta)
    past = time.time() - 10 * 86400
    (T / f"store/a/{i}.json").write_text(json.dumps({"id": str(i), "subject": f"item {i}", "description": DESC, "status": "open",
                                                     "updated": past, "state_updated": past, "confirmed": past, "metadata": base}))
    before, real = len(rec.failed), _ho.detect
    if "until" in kwargs:      # as the update tool passes its `until` on: the field the wait's kind reads, marked as given by that name
        kwargs = dict(kwargs)
        slot = "ask_by" if (kwargs.get("wait_kind") or meta.get("wait_kind")) in ("relay", "event") else "wake"
        kwargs[slot], kwargs["until_wait"] = kwargs.pop("until"), True

    def boom(*a, **k):
        if sys._getframe(1).f_code.co_name == "_hands_on":
            raise RuntimeError("the reading failed")
        return real(*a, **k)

    if fails:
        _ho.detect = boom
    try:
        with contextlib.redirect_stderr(io.StringIO()):
            out = rec._run(name, lambda: update.update_item(f"a{i}", sender=sender, **kwargs))
    finally:
        _ho.detect = real
    if out is not _refusal_record.BROKEN and len(rec.failed) == before:
        lines = str(out).split("\n")
        if lines[0].startswith("updated "):      # a write that went through: the server's notes alone, not the item as drawn after it
            lines = [lines[0], *(ln for ln in lines if ln.startswith("("))]
        # which product a refusal names as the other way in is not the wait's behaviour: recorded as "the portal"
        rec.cases[name] = [re.sub(r"else the [^'()]+'s Code Mode", "else the portal's Code Mode", ln) for ln in rec._lines("\n".join([*lines, stored(i)]), True)]


HAND = {"next": f"{OTHER}: take it from here"}
MOVER = {"owner": U[BACK], "next": f"{BACK}: do the thing"}


def hand(name, kwargs, fails=False, **meta):
    """The back agent that moves the item hands it to another one."""
    case(name, {**HAND, **kwargs, "done": [1]}, sender=BACK, fails=fails, **{**MOVER, **meta})


# ---- the one date a wait is stored as
case("fold/a date alone", {"until": NEAR})
case("fold/the older wake", {"wake": NEAR})
case("fold/a date for a relay", {"until": NEAR, "wait_kind": "relay", "wait_event": "the reply of the bank"})
case("fold/the older ask_by for a relay", {"ask_by": NEAR, "wait_kind": "relay", "wait_event": "the reply of the bank"})
case("fold/a date for a time wait", {"until": NEAR, "wait_kind": "time", "wait_basis": f"the export window ends {NEAR}"})
case("fold/a write of no wait leaves a stored date", {"subject": "another subject"}, until=NEAR)
case("fold/a new date replaces the stored one", {"until": FAR}, until=NEAR)
# ---- a date beside an after link, and a hold that keeps its flag
case("item/a date beside a new after link", {"after": ["a901"], "until": NEAR})
case("hold/a hold that waits on a recycle keeps its flag beside its date", {"hold": True, "until": NEAR, "recycle": True, "wait_basis": f"the export window ends {NEAR}"})
case("hold/a stored hold on a recycle keeps who set it", {"until": FAR, "wait_basis": f"the export window ends {FAR}"}, hold=True, wake=NEAR, recycle=True, recycle_at=1.0, hold_set={"by": FRONT, "at": 1.0})
# ---- a hand-off keeps the date as its backstop
hand("handoff/a date beside a hand-off", {"until": NEAR})
hand("handoff/the older ask_by beside a hand-off", {"ask_by": NEAR})
hand("handoff/it ends the wait a bare date stood for", {"until": FAR}, until=NEAR)
hand("handoff/a failed reading on a bare until keeps the wait, the same date", {"until": NEAR}, fails=True, until=NEAR)
hand("handoff/a failed reading on a bare until keeps the wait, a new date", {"until": FAR}, fails=True, until=NEAR)
hand("handoff/a failed reading with no stored date keeps a backstop", {"until": NEAR}, fails=True)
case("handoff/a failed reading on a write that hands nothing on says nothing", {"subject": "another subject"}, fails=True, until=NEAR)
# ---- a wait on a list
LIST = [{"kind": "time", "until": NEAR}, {"kind": "event", "event": "recycle"}]
case("list/a list with its backstop day", {"waits": LIST, "wait_mode": "any", "until": FAR, "wait_kind": ""})
case("list/a time line past the backstop", {"until": NEAR}, wait_kind="list", wait_mode="any", until=LATER,
     waits=[{"kind": "time", "until": FAR}, {"kind": "event", "event": "recycle"}])
# ---- the day the server stored as an end
case("end/a park with its basis and no date", {"hold": True, "wait_basis": f"the export window ends {NEAR}"})
case("end/a park with its basis and no date, waiting on the member", {"hold": True, "wait_basis": f"the export window ends {NEAR}", "needs": "decision", "ask": ASK})
case("end/a kind with no date takes the server's day", {"wait_kind": "relay", "wait_event": "the reply of the bank"})
case("end/an earlier mark stays while the day does", {"subject": "another subject"}, until=NEAR, until_server=NEAR, wait_kind="relay", wait_event="the reply of the bank", needs=["external"])
case("end/an earlier mark goes with another day", {"until": FAR}, until=NEAR, until_server=NEAR, wait_kind="relay", wait_event="the reply of the bank", needs=["external"])
case("end/a mark goes when the wait is cleared", {"clear_wait": True}, until=NEAR, until_server=NEAR, wait_kind="relay", wait_event="the reply of the bank", needs=["external"])
case("end/a bare hold on a member's move", {"hold": True, "needs": "decision", "ask": ASK})

GOLDEN = pathlib.Path(SCR) / "update_wait_store.snapshot.json"
if rec.failed:
    print(f"update_wait_store: {len(rec.failed)} broken cases"); sys.exit(1)
if "--write" in sys.argv[1:]:
    GOLDEN.write_text(json.dumps(rec.cases, indent=1, sort_keys=True, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"update_wait_store: written — {len(rec.cases)} answers"); sys.exit(0)
gold = json.loads(GOLDEN.read_text(encoding="utf-8"))
fails = [f"a golden answer with no case: {n}" for n in sorted(gold.keys() - rec.cases.keys())] + [f"a case with no golden answer: {n}" for n in sorted(rec.cases.keys() - gold.keys())]
for n in sorted(rec.cases.keys() & gold.keys()):
    if gold[n] != rec.cases[n]:
        fails.append(f"the answer changed, case {n}\n    golden: {gold[n]}\n    now:    {rec.cases[n]}")
for f in fails:
    print(f"FAIL {f}")
if fails:
    sys.exit(1)
print(f"update_wait_store: ok — {len(rec.cases)} answers")
