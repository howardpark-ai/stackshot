"""Scenario test that pins what an update replies and stores, by how its arguments are written — a scratch store, the real server and tool, no port, no network.

Each case is one update call on a fresh item: the words that clear a field, the flags that do not go with a new value, a refused ask or options, ids written short, and the
fields that ride beside the item (brief, draft, draft_head, links, canvas, happened). tests/update_input.snapshot.json holds the
reply or refusal and the stored item of each. The snapshot was written with --write from the code before the argument reading became a stage of its own (service/update_input.py), and the
cases of the attached fields from the code before they moved (service/update_attached.py).

    tests/run-suite update_input            -> exit 0 / 1
    tests/run-suite update_input --write    -> write the snapshot again (after a deliberate change of a reply or of what is stored)"""
import json, logging, os, pathlib, re, sys
SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _scratch, _instance, _stored_roles, _env
tmp = _scratch.mkdtemp(prefix="updinput-"); T = pathlib.Path(tmp)
_env.write(tmp, _instance.set_person(_instance.apply(_instance.base_toml())), prefixes=True, home=True)
SNAPSHOT = pathlib.Path(SCR, "update_input.snapshot.json")
WRITE = "--write" in sys.argv[1:]
for d in ("home", "store/a", "fleet/a", "state/anchor-hub", "brain/projects", "brain/infra"): (T / d).mkdir(parents=True)
MAIN = "falcon-main"
UUID = "00000000-0000-4000-8000-000000000001"
(T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "testbox", "claude": "1.0.0"}))
(T / "fleet/a/sessions.json").write_text(json.dumps({UUID: {"name": MAIN, "machine": "a"}}))
(T / "store/next-id").write_text("100"); (T / "store/anchors.json").write_text("{}")
(T / "brain/projects/example.md").write_text("---\ntype: project\ntitle: Stackshot\ndisplay-name: falcon\nagents:\n  falcon-main: builds it\nstatus: active\n---\n\n# x\n", encoding="utf-8")
sys.path.insert(0, STACK); logging.disable(logging.INFO)
fails = []; ran = []
def check(name, cond, got=None):
    ran.append(name)
    if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:900]}" if got is not None else ""))

from stackshot.projects import pages as p
_stored_roles.follow(p, T / "store", T / "brain")
p.cmd_registry(quiet=True)
from fastmcp.exceptions import ToolError
from stackshot.web import server  # noqa: F401  (its import fills the update's hooks)
from stackshot.web.tools import update as _wt_update
from stackshot.core import config as _cfg
_cfg.CFG.setdefault("model", {})["guards"] = False      # fixture owners the fleet does not know; the write guards have their own suite
_env.no_publish()

STORED = {"needs": ["decision"], "ask": "Which one should ship?", "options": ["First", "Second"], "wake": "2099-03-02", "due": "2099-04-01", "next": f"{MAIN}: begin"}
NEW_ASK = "Decide: which color the button is · Recommend: Red · Stakes: the page ships late · By: 2099-05-01"
NEW_OPTIONS = [{"label": "Red", "line": "The button is red.", "recommended": True}, {"label": "Blue", "line": "The button is blue."}]
CASES: dict[str, dict] = {
    **{f"{field} {word!r}": {field: word} for field in ("next", "due", "wake", "needs", "ask") for word in ("none", "clear", "-", " NONE ")},
    "next empty": {"next": "", "subject": "[home] a new title"},
    "next with clear_next": {"clear_next": True},
    "next a new line by name": {"next": f"{MAIN}: finish item g7"},
    "needs empty list": {"needs": []},
    "needs a list": {"needs": ["external"]},
    "ask_by none": {"ask_by": "none", "priority": "p2"},
    "clear_ask": {"clear_ask": True},
    "clear_ask with a new ask": {"clear_ask": True, "ask": NEW_ASK},
    "clear_ask with ask none": {"clear_ask": True, "ask": "none"},
    "a new ask": {"ask": NEW_ASK, "options": NEW_OPTIONS},
    "an ask out of form": {"ask": "no question here\nsecond line\nthird line"},
    "options none": {"options": "none"},
    "options empty list": {"options": []},
    "new options": {"options": NEW_OPTIONS},
    "options out of form": {"options": ["only one"]},
    "clear_options": {"clear_options": True},
    "clear_options with a new list": {"clear_options": True, "options": NEW_OPTIONS},
    "two flag refusals at once": {"clear_ask": True, "ask": NEW_ASK, "clear_options": True, "options": NEW_OPTIONS},
    "reword empty": {"reword": "{}", "priority": "p2"},
    "short ids in the text": {"subject": "[home] after g7", "description": "- Goal: Done when g7 is done\n- Follows g7", "happened": "Read g7."},
    "a close with an outcome text": {"status": "completed", "outcome_text": "Shipped with g7.", "reason": "g7 is done"},
    "filing only": {"priority": "p3"},
}

# the fields that ride beside the item: brief, draft, draft_head, links, canvas, and the write's timeline sentence
BRIEF = "Question: which color?\nNext: ship it"
LINK = [{"label": "The page", "url": "https://example.com/page"}]
HEAD = {"subject": "The colors"}
ATTACHED = {"brief": BRIEF, "draft": "Hello there.", "draft_head": HEAD, "links": LINK, "canvas": 3}
EVERY_FAULT = {"brief": "a brief", "clear_brief": True, "happened": "x" * 1000, "draft": "a text", "clear_draft": True, "draft_head": {"nope": 1}, "canvas": 9, "links": "not a list"}
CASES.update({
    "brief set": {"brief": BRIEF},
    "happened set": {"happened": "The colors arrived."},
    "draft set": {"draft": "\r\nHello there.\r\n"},
    "draft with a link line": {"draft": "Hello\nGmail draft: https://mail.google.com/x"},
    "draft_head with its draft": {"draft": "Hello there.", "draft_head": HEAD},
    "draft_head with no draft": {"draft_head": HEAD},
    "draft_head in gmail with no link": {"draft": "Hello", "draft_head": {"subject": "s", "in_gmail_draft": True}},
    "links set": {"links": LINK},
    "canvas the board has not": {"canvas": 9},
    **{f"{name} over stored fields": {**args, "_stored": ATTACHED} for name, args in {
        "brief none": {"brief": "none"}, "clear_brief": {"clear_brief": True}, "draft none": {"draft": "none"}, "clear_draft": {"clear_draft": True},
        "draft_head empty": {"draft_head": {}}, "links empty": {"links": []}, "clear_canvas": {"clear_canvas": True}, "a filing edit": {"priority": "p1"}, "clear_ask": {"clear_ask": True},
    }.items()},
    "every attached argument refused at once": EVERY_FAULT,
    "a close that writes attached fields": {"status": "completed", "outcome_text": "Shipped.", "draft": "a text\nGmail draft: https://mail.google.com/x", "draft_head": {"subject": "s", "in_gmail_draft": True}, "links": LINK},
})


def stored():
    it = json.loads((T / "store/a/1.json").read_text(encoding="utf-8"))
    return {k: it.get(k) for k in ("subject", "description", "status", "metadata")}


def steady(value):
    """The value with what the clock decides taken out: an epoch, a time of day, today's and tomorrow's dates."""
    if isinstance(value, dict):
        return {k: "<project id>" if k == "project_id" else steady(v) for k, v in value.items()}      # minted afresh each run
    if isinstance(value, list):
        return [steady(v) for v in value]
    if isinstance(value, float) and value > 1.5e9:
        return "<epoch>"
    if isinstance(value, str):
        value = value.replace(tmp, "<tmp>")
        value = re.sub(r"\(stale \d+ d\)", "(stale <n> d)", value)      # the age of the fixture's old confirm
        value = re.sub(r"\b(Mon|Tue|Wed|Thu|Fri|Sat|Sun) (Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec) \d{1,2}(st|nd|rd|th)?(?![\w])(?! 2099)", "<day>", value)
        value = re.sub(r"\b20[2-8]\d-\d\d-\d\d\b", "<date>", value)
        return re.sub(r"\b\d\d:\d\d(:\d\d)?\b", "<time>", value)
    return value


def run(args):
    args = dict(args)
    before = args.pop("_stored", {})
    it = {"id": "1", "subject": "[home] an item", "description": "- Goal: Done when it is done\n- A second bullet", "status": "open", "created": 1.0e9, "updated": 1.0e9, "state_updated": 1.0e9, "confirmed": 1.0e9,
          "metadata": {"owner": MAIN, "project": "projects/example", "mover": MAIN, "goal": "Done when it is done", **STORED, **before}, "history": []}
    (T / "store/a/1.json").write_text(json.dumps(it), encoding="utf-8")
    try:
        reply = _wt_update.stackshot_update(item_id="a1", sender=MAIN, **args)
    except ToolError as e:
        reply = str(e)
    return steady({"reply": reply, "item": stored()})


got = {name: run(args) for name, args in CASES.items()}
if WRITE:
    SNAPSHOT.write_text(json.dumps(got, indent=1, sort_keys=True) + "\n", encoding="utf-8")
want = json.loads(SNAPSHOT.read_text(encoding="utf-8"))
check("the snapshot holds the cases run, no more and no fewer", set(want) == set(got), sorted(set(want) ^ set(got)))
for name in CASES:
    now = json.loads(json.dumps(got[name], sort_keys=True))
    check(f"{name}: the reply and the stored item are the snapshot's", now == want.get(name), (now, want.get(name)))
print(f"update_input: {len(ran) - len(fails)}/{len(ran)} checks passed")
sys.exit(1 if fails else 0)
