"""tests/_rest_names.py: what the two last-sentences naming suites share (rest_names_one_member_scenario, rest_names_members_scenario).

`collect(T, who)` runs the sentences about one item that named the first member for another member's item before this change: the ask taken off a move (service/asks.py), the one-mover
clash (agent_names.py), the hand-off notice, the relay wait in the model line, the home words and the brief, the item-sync answer, the migration's History words, the wake park refusal, and the
router's mark; each on an item whose member is `who`, and returns {case: text}. `collect_neutral(T)` runs the sentences that are about no one member (a relay an agent picks up, the notices
to an agent, a wake park of an item nobody's mover is named for) and returns {case: text}. Each case calls a function the module has always had, so the one-member suite pins what the unchanged
code wrote and the several-member suite reads the same sentences. The four notice sentences of service/audit_notice.py are collected only where that module exists (main has them inline)."""
import inspect, json, os, re, sys, time

SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
sys.path.insert(0, SCR)
import _messaging_names as N

DAY = 86400.0
B = "board" + "#"      # an item id is built at run time: no literal id in this file


def setup(several: bool, prefix: str):
    return N.setup(several, prefix)


def _put(T, gid: str, status: str = "open", **meta) -> dict:
    """An item in the store as the real code reads it (store/a/<n>.json for the id a<n>)."""
    now = time.time()
    it = {"id": gid[1:], "subject": f"[home] item {gid}", "description": "- A\n- B\n- C", "status": status, "updated": now, "state_updated": now, "confirmed": now,
          "metadata": {"owner": "Oliver", "project": "projects/alpha", **meta}}
    (T / f"store/a/{gid[1:]}.json").write_text(json.dumps(it))
    return it


def _ask_of(w: str) -> str:
    return f"Decide: {w}: ship it? · Recommend: yes · Stakes: none · By: no date"


def _clean(v: str) -> str:
    return re.sub(r"\b\d\d:\d\d\b", "<hh:mm>", v)


class _Patches:
    def __init__(self): self.saved: list = []
    def set(self, obj, name, value): self.saved.append((obj, name, getattr(obj, name))); setattr(obj, name, value)
    def undo(self):
        for obj, name, value in reversed(self.saved): setattr(obj, name, value)


def collect(T, who: str) -> dict[str, str]:
    from stackshot.web import server    # noqa: F401  (installs the hooks)
    from stackshot.core import members as M
    from stackshot.model import migration as mig, model, model_guards as mg
    from stackshot.router import router_live as live
    from stackshot.service import agent_names, asks, item_sync, wait_fixes
    from stackshot.web import home
    now = time.time()
    out: dict[str, str] = {}
    P = _Patches()
    try:
        # asks._ask_leave: the ask taken off the move of the member it is asked of (the stall note, the notice to the mover, the two replies)
        sent: list[str] = []; notes: list[str] = []
        P.set(asks._telling, "tell_woken", lambda gid, sid, line, **k: sent.append(line))
        P.set(asks._stall, "note", lambda meta, at, text, *a, **k: notes.append(text))
        P.set(asks._writes, "save", lambda *a, **k: None)
        P.set(asks._telling, "holder", lambda item, was=None: "alpha-back")      # the session the item is back with
        for tag, moved, why in (("moved", "the item changed hands", ""), ("word", "", "I asked the wrong thing")):
            _put(T, "a21", mover="alpha-back", needs=["decision"], ask=_ask_of(who), next=f"{who}: decide")
            sent.clear(); notes.clear()
            reply = asks._ask_leave("a21", why, sender="plain-two", moved=moved)
            out[f"ask taken off the move: reply ({tag})"] = reply
            out[f"ask taken off the move: stall note ({tag})"] = notes[0] if notes else "NO NOTE"
            out[f"ask taken off the move: notice to the mover ({tag})"] = _clean(re.sub(r"https?://\S+", "<url>", sent[0])) if sent else "NO NOTICE"

        # agent_names._one_mover_clash: naming an agent where the item already waits on a decision
        it = _put(T, "a22", needs=["decision"], mover=who, ask=_ask_of(who))
        out["one-mover clash: waits on a decision"] = agent_names._one_mover_clash(it, "plain-one")

        # model.words / home.wait_words: a relay wait the member picks up
        relay = model.Model(model.WAITING, wait=model.Wait("relay", True, mover=who, mover_explicit=True))
        out["model line: a relay wait"] = model.words(relay)
        out["home words: a relay wait"] = home.wait_words(relay)

        # item_sync._itemsync_answer: the answer a script gets, for an item its member moves
        _put(T, "a24", mover=who, next=f"{who}: look")
        out["item-sync answer: mover"] = str(item_sync._itemsync_answer("a24", "marker", "closed", False)["mover"])

        # wait_fixes._wake_park: the refusal for an item an agent moves while a decision is asked of the member
        _put(T, "a25", mover="alpha-back", needs=["decision"], ask=_ask_of(who), wake="2099-01-01")
        out["wake park: an agent moves it, a decision is asked of a member"] = str(wait_fixes._wake_park("a25", now).get("why"))

        # migration: the History words of a member's move and the label of a member's name
        today = __import__("datetime").date.today()
        env = mig.Env({}, mg.Ctx(shown=mig.shown), {}, today)
        out["migration label of a member"] = env.label(who)
        items = {"a26": _put(T, "a26", mover=who, needs=["decision"], ask=_ask_of(who), next=f"{who}: decide"),
                 "a27": _put(T, "a27", needs=["external"], party="Bob", mover=who, next=f"{who}: ask Bob", wait_kind="relay", ask_by=time.strftime("%Y-%m-%d", time.gmtime(now + 5 * DAY)))}
        env = mig.Env(items, mg.Ctx(shown=mig.shown), {}, today)
        plan = mig.plan_items(items, env)
        out["migration: an item a member moves"] = str(plan.kinds.get("a26"))
        out["migration: a relay wait of a member"] = str(plan.kinds.get("a27"))

        # router_live: the mark of a notice to a front agent is the mark of the member that agent acts as
        front = next((a for a, p in M.agent_names() if p.name == who), "")
        if front or len(M.members()) == 1:
            n = {"id": "n1", "handback": True, "label": "x", "who": "y", "text": "an item is handed back"}
            out["router mark of a pass"] = live.compose(n, "projects/alpha", front or "alpha-front", "", True)
            out["router mark of a digest"] = live.digest_text("projects/alpha", [], "quiet", True, **({"target": front or "alpha-front"} if "target" in inspect.signature(live.digest_text).parameters else {}))
    finally:
        P.undo()
    return out


def collect_neutral(T) -> dict[str, str]:
    """The sentences that name no member on a board of several: a relay an agent picks up, the brief line, the wake park of an item with no mover, the notices to an agent."""
    from stackshot.web import server    # noqa: F401
    from stackshot.model import model
    from stackshot.service import handoff, wait_fixes
    from stackshot.web import home
    from stackshot.web.tools import brief
    now = time.time()
    out: dict[str, str] = {}
    relay = model.Model(model.WAITING, wait=model.Wait("relay", True, mover="alpha-back", mover_explicit=True))
    out["model line: a relay an agent picks up"] = model.words(relay)
    out["home words: a relay an agent picks up"] = home.wait_words(relay)
    _put(T, "a31", needs=["external"], wait_kind="relay", party="Bob", ask_by=time.strftime("%Y-%m-%d", time.gmtime(now + 5 * DAY)), next="alpha-back: ask Bob")
    out["brief: waiting on the world"] = re.sub(r"\(\d+;", "(N;", brief._world_waits_text().split("\n", 1)[0])      # the count of relay rows depends on the cases before
    it = _put(T, "a23", mover="alpha-back", next="alpha-back: take it")      # a front agent's hand-off to a sibling that carries a member's words
    rec = {"to": "alpha-back", "from": "dana-main", "at": now - 120, "words": "send it to the builder"}
    out["handoff notice with words"] = _clean(re.sub(r"https?://\S+", "<url>", handoff.handoff_text("a23", it, rec)))
    _put(T, "a32", wake="2099-01-01")
    out["wake park: nothing names a mover"] = str(wait_fixes._wake_park("a32", now).get("why"))
    try:
        from stackshot.service import audit_notice as an
        out["notice: no reply is owed"] = an.no_reply_owed()
        out["notice: nothing is asked"] = an.nothing_asked()
        out["notice: the item stays"] = an.stays_with("alpha-back")
        out["notice: sent once"] = an.sent_once()
    except ImportError:      # main has the four sentences inline
        pass
    return out
