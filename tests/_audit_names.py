"""tests/_audit_names.py: what the two audit-wording naming suites share (audit_names_one_member_scenario, audit_names_members_scenario).

`collect(who)` runs the audit and watch sentences that name the member an item is for (service/watching.py watch_label, wait_gates.py _watch_answer, checks.py, wait_fixes.py,
released_live.py, waits/handoff.py), on an item whose member is `who`, and returns {case: text}. Each case calls a function the module has always had with the item as data, so the
one-member suite pins what the unchanged code wrote and the several-member suite reads the same sentences."""
import json, os, re, sys, time

SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
sys.path.insert(0, SCR)
import _messaging_names as N

CHECK = "the file exists"
DAY = 86400.0


def setup(several: bool, prefix: str):
    return N.setup(several, prefix)


def _put(T, gid: str, status: str = "open", **meta) -> dict:
    """An item in the store as the real code reads it (store/a/<n>.json for the id a<n>)."""
    now = time.time()
    it = {"id": gid[1:], "subject": f"[home] item {gid}", "description": "- A\n- B\n- C", "status": status, "updated": now, "state_updated": now, "confirmed": now,
          "metadata": {"owner": "Oliver", **meta}}
    (T / f"store/a/{gid[1:]}.json").write_text(json.dumps(it))
    return it


def collect(T, who: str) -> dict[str, str]:
    from stackshot.web import server    # noqa: F401  (installs the hooks)
    from stackshot.service import checks, released_live, wait_fixes, wait_gates, watching, writes
    from stackshot.waits import handoff as ho
    now = time.time()
    out: dict[str, str] = {}
    saved: list = []

    def patch(obj, name, value):
        saved.append((obj, name, getattr(obj, name))); setattr(obj, name, value)

    def ask_of(w: str) -> str:
        return f"Decide: {w}: ship it? · Recommend: yes · Stakes: none · By: no date"
    try:
        # watching.watch_label: the label of a post-wake mover that is a member
        out["watch label of a member"] = watching.watch_label(who)

        # wait_gates._watch_answer: the owner's pick on a watcher ask, written on the item
        base = {"mover": who, "then": "alpha-back", "watch": {"asked": "relay", "was": {"mover": "alpha-back"}}}
        for do, extra in (("arrived", {}), ("words", {"text": "not yet, ask later"})):
            meta = json.loads(json.dumps(base))
            item = {"status": "open", "metadata": meta}
            wait_gates._watch_answer(item, meta, {"do": do, **extra}, now)
            out[f"watch answer: {do}"] = str((meta.get("woke") or {}).get("what"))
        closed: list[str] = []
        patch(wait_gates, "_watch_close", lambda item, reason, now: closed.append(reason))
        meta = json.loads(json.dumps(base)); wait_gates._watch_answer({"status": "open", "metadata": meta}, meta, {"do": "drop"}, now)
        out["watch answer: drop"] = closed[0]

        # checks.check_words / check_wait: a done check met while the item waits on a decision
        gid = "a11"
        it = _put(T, gid, mover=who, needs=["decision"], ask=ask_of(who), check=CHECK)
        patch(checks, "checks_load", lambda: {"items": {gid: {"met": CHECK}}})
        out["check words: met, waits for the decision"] = checks.check_words(gid, it)
        notes: list[str] = []
        patch(writes, "save", lambda g, i, note="", **k: notes.append(note))
        checks.check_wait(gid, it, CHECK)
        out["check wait: met, waits for the decision"] = notes[0]

        # released_live.released_skip: an item that names a release, left alone while it waits on a decision
        it = _put(T, "a12", mover=who, needs=["decision"], ask=ask_of(who))
        out["released skip: waits on a decision"] = released_live.released_skip(it, it["metadata"], who)

        # wait_fixes: the filing pass's park and wait-end fix leave an item a member moves
        _put(T, "a13", mover=who, wake="2099-01-01", next=f"{who}: look at it")
        out["wake park: a member moves it"] = str(wait_fixes._wake_park("a13", now).get("why"))
        out["wait end fix: a member moves it"] = str(wait_fixes._wait_end_fix("a13", {"token": "t", "op": "after"}, now).get("why"))

        # waits/handoff: the hand-off line of get, to a member
        import datetime as dt
        hnow = dt.datetime.combine(dt.date.today(), dt.time(12)).timestamp()  # local noon: now-120 and now-60 stay on today's date at any clock time
        rec = {"to": who, "from": "alpha-back", "at": hnow - 120}
        out["handoff line, open"] = " | ".join(ho.words({"status": "open", "metadata": {"handoff": rec}}, hnow))
        out["handoff line, closed"] = " | ".join(ho.closed_words({"status": "completed", "metadata": {"handoff": {**rec, "closed_at": hnow - 60}}}, hnow))
    finally:
        for obj, name, value in reversed(saved):
            setattr(obj, name, value)
    return {k: re.sub(r"\b\d\d:\d\d\b", "<hh:mm>", v) for k, v in out.items()}
