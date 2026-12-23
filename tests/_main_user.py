"""tests/_main_user.py: the board's main user on a seeded two-board Korean board, for the main-user check (tests/main_user_check.py) and the scenario that proves its steps without a browser (tests/main_user_scenario.py).

The base is tests/_home_look.py (the real server, two boards `harbor` and `sidekick`, `ada` on both and Korean on, `ada` the signed-in owner), unchanged. This file adds what a home with only that base lacks, put in the store once the server
is up (the page reads the store on each request): a decision with three stored options, and a step with a command in a Copy box, next to the base's two decisions and its one step. Every item of the owner's move is in `ACTIONS`,
one row per button a person presses on the home, with what pressing it must leave in the store (`changed`: the item's record is different after the press; the base's items and these are all "open" before it).

    env = start()      # env.base, env.cookie(who), env.stop(), env.tmp, as _home_look.start(); the extra items are in the store
    ACTIONS            # the table below
    stored(gid)        # the item's record now, for a before/after comparison
    answers(gid)       # the item's stored answer records (each with `choice` and `text`)
"""
import json, os, sys, time

SCR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, SCR)
import _home_look as HL

CLOSED_KO = chr(0xC644) + chr(0xB8CC)      # the Closed count card's word in Korean (the base's locale folder lacks it); written with chr(), so this file holds no Hangul
HL.KOR["state.closed"] = CLOSED_KO      # overrides the shared table's word for the key, so the Closed card says the word this check looks for; before start(): the base writes its locale folder from this table

DECISION, STEP = "decision", "step"
# gid: the item's store id on the board's own list; kind; what is pressed, in order: ("pick", n) a decision card by its place, ("type", text) the note box, ("send", value) the composer's arrow (answer, note) or the step's Done chip (done) by its `value`,
# ("lead",) the decision's Send button at the left of the composer (posts act=answer), ("copy",) the Copy box.
ACTIONS = (
    {"gid": "a2", "kind": DECISION, "press": (("pick", 0), ("send", "answer"))},        # the base's decision, no stored options: Yes and No
    {"gid": "a3", "kind": DECISION, "press": (("type", "A note for the decision."), ("send", "answer"))},      # a note alone answers
    {"gid": "a8", "kind": DECISION, "press": (("pick", 1), ("send", "answer"))},        # three stored options
    {"gid": "a6", "kind": STEP, "press": (("send", "done"),)},                           # the base's step: Done with the box empty
    {"gid": "a11", "kind": DECISION, "press": (("pick", 1), ("type", "A note with the pick."), ("lead",))},      # two stored options: pick one, add a note, press the Send button at the left of the composer (not the arrow)
    {"gid": "a9", "kind": STEP, "press": (("copy",), ("type", "A note for the step."), ("send", "note"))},      # a step with a command in a Copy box, then a note
)

OLD_LINK = {"gid": "a10", "board": "harbor"}      # the decision the old-link step opens at `/<board>/items/<id>` (the address a Slack message, a brain page or a bookmark holds); not in ACTIONS: it is answered from its full view, not from the home's row

CANVAS = {"number": 7, "board": "harbor", "item": "a1", "title": "Harbor plan", "word": "canvasframeword"}      # the canvas the old-canvas-link step opens at `/<board>/canvas/<n>`; its page holds `word`, which the step reads inside the frame


def _canvas() -> None:
    """Put one canvas in the board's canvas store through the service's own import (the server of this process reads the same store)."""
    import base64, hashlib
    from stackshot.core import config as _cfg
    from stackshot.service import canvas as _cv
    _cfg.CFG.setdefault("canvas", {})["import"] = True
    page = f'<!doctype html><meta name="viewport" content="width=device-width"><title>Plan</title><body><p>{CANVAS["word"]}</p></body>'.encode()
    status, out = _cv.post("testbox", {"number": CANVAS["number"], "version": None, "content": base64.b64encode(page).decode(), "bytes": len(page), "sha256": hashlib.sha256(page).hexdigest(),
                                       "modified": time.time(), "title": CANVAS["title"], "item": CANVAS["item"]})
    assert status == 200, (status, out)


def _item(tmp, i, subject, **meta):
    now = time.time()
    path = os.path.join(tmp, "store", "a", f"{i}.json")
    with open(path, "w", encoding="utf-8") as f:
        json.dump({"id": str(i), "subject": subject, "description": "- A fixture item.", "status": "open", "updated": now - 3600, "state_updated": now - 3600, "confirmed": now - 3600,
                 "metadata": {"owner": "00000000-0000-4000-8000-000000000001", "project": "projects/alpha", **meta}}, f)


def start() -> "HL.Env":
    env = HL.start()
    _item(env.tmp, 8, "[work] harbor decision with options", needs=["decision"], next="ada: choose the plan",
          ask="Decide: which plan? · Recommend: B · Stakes: low · By: Mon",
          options=[{"label": "A · Wait", "line": "Hold the plan.", "recommended": False}, {"label": "B · Go", "line": "Run the plan now.", "recommended": True},
                   {"label": "C · Drop", "line": "Drop the plan.", "recommended": False}])
    _item(env.tmp, 9, "[work] harbor step with a command", state="your-step", step="ada: run `make deploy` on the box", owner_step="ada: run `make deploy` on the box", next="ada: run `make deploy` on the box")
    _item(env.tmp, 11, "[work] harbor decision sent with the left button", needs=["decision"], next="ada: choose the route",
          ask="Decide: which route? · Recommend: B · Stakes: low · By: Mon",
          options=[{"label": "A · Short", "line": "Take the short route.", "recommended": False}, {"label": "B · Long", "line": "Take the long route.", "recommended": True}])
    _item(env.tmp, 10, "[work] harbor decision opened from an old link", needs=["decision"], next="ada: decide the old-link thing",
          ask="Decide: take the old link? · Recommend: yes · Stakes: low · By: Mon")
    from stackshot.service import store as _svcstore, writes as _writes
    with _writes.ITEM_LOCK:
        for k in ("8", "9", "10", "11"):
            _writes.save(f"a{k}", _svcstore._load(f"a{k}"))
    _canvas()
    warm(env)
    return env


def warm(env) -> None:
    """One read of the home before anyone looks: the first read of a cold server can pass the other board's answer time (the page then draws that board as slow), and a check must not meet that."""
    import urllib.request
    c = env.cookie(HL.ADA)
    for _ in range(3):
        try:
            urllib.request.urlopen(urllib.request.Request(env.base + "/", headers={"Cookie": f"{c['name']}={c['value']}", **HL.NAV}), timeout=20).read()
        except Exception: pass


def stored(gid: str) -> str:
    """The item's record as the store holds it now (a string: two are equal when nothing was written to the item)."""
    from stackshot.service import store as _svcstore
    return json.dumps(_svcstore._load(gid), sort_keys=True, default=str)


def answers(gid: str) -> list:
    """The owner's answers on the item as the store holds them now (metadata.answers: one record per answer, with `choice` and `text` as sent)."""
    from stackshot.service import store as _svcstore
    return [a for a in ((_svcstore._load(gid).get("metadata") or {}).get("answers") or []) if isinstance(a, dict)]
