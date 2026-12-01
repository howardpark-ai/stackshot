"""Scenario test for the option-mismatch notice (stackshot/service/page_marks_note.py; the line canvas writes and item writes carry) — fixture data, no live store, no network.

Covers: a canvas marks an option with `data-option="<letter>"` (a shared canvas wraps an item's block in `data-for="<item number>"`); the item's options are lettered A, B, C by place. A `notice:` line
(never a refusal, nothing changed) when the letters, their order or their count differ: on a canvas add and update (for each decision item the page links, against its own block), on an item
create and update (against the canvas that shows the item). None when the letters and order agree, when the canvas marks no options, when the item has no options, when a shared canvas has no block
for the item, or when the page cannot be read.

    tests/run-suite page_marks_note        -> exit 0 / 1"""
import inspect, json, os, pathlib, re, sys, time

SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _scratch, _instance
sys.path.insert(0, STACK)
tmp = _scratch.mkdtemp(prefix="canvasoptions-"); T = pathlib.Path(tmp)
BOARD = "https://board.example.org"

toml = _instance.apply(_instance.base_toml())
toml = toml.replace('session_links = "~/.local/state/salamander/fleet"', 'session_links = ""', 1); assert 'session_links = ""' in toml
for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"),
                 ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"), ("project_touch", f"{tmp}/touch"), ("rules", f"{tmp}/RULES.md"), ("timezone", "Asia/Dubai")):
    toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
toml = _instance.set_person(toml)
for pat, rep in ((r'(?m)^board_url = "[^"]*"', f'board_url = "{BOARD}"'), (r'(?m)^base_url = "[^"]*"', f'base_url = "{BOARD}"')):
    toml, n = re.subn(pat, rep, toml); assert n == 1, pat
(T / "stackshot.toml").write_text(toml, encoding="utf-8")
os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off", STACKSHOT_FLEET_DIR=f"{tmp}/fleet"); os.environ.pop("STACKSHOT_URL", None)
for d in ("store/g", "fleet/a", "state", "brain/projects", "secrets"): (T / d).mkdir(parents=True)
OWNER = "00000000-0000-4000-8000-000000000001"
now = time.time()
(T / "store/projects.json").write_text(json.dumps({"pages": {"projects/alpha": {"title": "Alpha", "name": "Alpha", "org": "home", "tags": [], "type": "project", "session": "home-other",
                                                                                "agents": {"home-agent": "builds it"}, "back_agents": {"home-agent": "builds it"}, "status": "active", "board": [], "board_open": 0}}}))
(T / "brain/projects/alpha.md").write_text("---\ntitle: Alpha\n---\n\n# Alpha\n")
ASK = "Decide: whether to approve the schema · Recommend: Plan red · Stakes: a week · By: no date"


def opts(n):
    return [{"label": f"Plan {w}", "line": "x", **({"recommended": True} if i == 0 else {})} for i, w in enumerate(["red", "green", "blue", "gold"][:n])]


def mk(n, count=3, ask=ASK):
    (T / f"store/g/{n}.json").write_text(json.dumps({"id": str(n), "subject": f"[home] item {n}", "description": "A thing. It lives here.", "status": "open", "updated": now, "state_updated": now,
                                                    "metadata": {"owner": OWNER, "project": "projects/alpha", "needs": ["decision"], **({"ask": ask} if ask else {}), **({"options": opts(count)} if count else {})}}))


from stackshot.core import config as _cfg
from stackshot.service import canvas as _canvas, page_marks_note as _on
from stackshot.web.tools import canvas as TOOL

FAILS = []


def check(name, ok, detail=""):
    print(("ok    " if ok else "FAIL  ") + name + ("" if ok else f"  :: {str(detail)[:600]}"), flush=True)
    if not ok:
        FAILS.append(name)


_cfg.CFG.setdefault("canvas", {})["write"] = True
(T / "state/canvas").mkdir(parents=True)


def marks(*letters):
    return "".join(f'<p data-option="{x}">Option {x}</p>' for x in letters)


def head(*nums):
    return "".join(f'<a href="{BOARD}/items/{n}">item {n}</a> ' for n in nums)


def add(body, *nums):
    return TOOL.stackshot_canvas(action="add", page=f"<html><body>{head(*nums)}<p>Which plan? I recommend red.</p>{body}</body></html>", sender="my-x")


def notes(reply):
    return [x for x in reply.splitlines() if x.startswith("notice:") and "options are" in x]


mk(7, 3)
# canvas add: the page against the item's options
check("same letters, same order: no notice", notes(add(marks("A", "B", "C"), 7)) == [])
check("a decision block's labels are not letters: no notice", notes(add('<div data-decision="7"><p data-option="Ship now">x</p><p data-option="Wait">y</p></div>', 7)) == [])
out = notes(add(marks("C", "A", "B"), 7))
check("a different order: a notice naming both orders", len(out) == 1 and "A, B, C" in out[0] and "C, A, B" in out[0] and "this canvas" in out[0], out)
out = notes(add(marks("A", "B"), 7))
check("fewer letters: a notice", len(out) == 1 and "A, B, C" in out[0] and "shows A, B:" in out[0], out)
out = notes(add(marks("A", "B", "C", "D"), 7))
check("more letters: a notice", len(out) == 1 and "shows A, B, C, D" in out[0], out)
check("lowercase letters read as capitals: no notice", notes(add(marks("a", "b", "c"), 7)) == [])
reply = add(marks("C", "A", "B"), 7)
check("the page is saved all the same (result: added)", reply.splitlines()[1] == "result: added", reply)
check("no marked block: no notice", notes(add("<ul><li>A</li><li>B</li></ul><p>Option A, Option B</p>", 7)) == [])
mk(8, 0)
check("an item with no options: no notice", notes(add(marks("B", "A"), 8)) == [])

# update: the number is named
n7 = int(add(marks("A", "B", "C"), 7).splitlines()[0].rsplit("/", 1)[1])
r = TOOL.stackshot_canvas(action="update", number=n7, page=f"<html><body>{head(7)}<p>Which plan? I recommend red.</p>{marks('B', 'A', 'C')}</body></html>", sender="my-x")
check("update: a notice naming the canvas number", any(f"canvas {n7} shows B, A, C" in x for x in notes(r)), r)
r = TOOL.stackshot_canvas(action="update", number=n7, page=f"<html><body>{head(7)}<p>Which plan? I recommend red.</p>{marks('A', 'B', 'C')}</body></html>", sender="my-x")
check("update to the item's letters: none, and the canvas is saved", notes(r) == [] and "result: replaced" in r, r)

# a shared canvas: each item against its own block
mk(10, 2); mk(11, 3)
shared = f'<div data-for="10">{marks("A", "B")}</div><div data-for="11">{marks("B", "A", "C")}</div>'
out = notes(add(shared, 10, 11))
check("shared canvas: only the item whose block differs gets a notice", len(out) == 1 and "#11" in out[0] and "B, A, C" in out[0] and "#10" not in out[0], out)
out = notes(add(f'<div data-for="10">{marks("A", "B")}</div>', 10, 11))
check("shared canvas, no block for item 11: silent for it", out == [], out)
out = notes(add(marks("A", "B"), 10, 11))
check("shared canvas, marks that name no item: not taken for either", out == [], out)
out = notes(add(f'<section data-for="item#10">{marks("B", "A")}</section>', 10, 11))
check("data-for written as an item id", len(out) == 1 and "#10" in out[0], out)

# item side
mk(20, 3); add(marks("C", "A", "B"), 20)
line = _on.for_item("g20")
check("item write: a notice line (leading line break) naming the canvas", line.startswith("\nnotice: ") and "C, A, B" in line and re.search(r"canvas \d+ shows", line), line)
it = json.loads((T / "store/g/20.json").read_text())
it["metadata"]["options"] = opts(2)
check("a passed item is read, not the stored one: count differs", "A, B but canvas" in _on.for_item("g20", it), _on.for_item("g20", it))
check("an item with no canvas: silent", _on.for_item("g8") == "")
mk(21, 3); add(marks("A", "B", "C"), 21)
check("item and canvas agree: silent", _on.for_item("g21") == "")
mk(22, 3); add("<p>no marks</p>", 22)
check("canvas with no marked options: silent", _on.for_item("g22") == "")
check("nothing changed in the item", json.loads((T / "store/g/20.json").read_text())["metadata"]["options"] == opts(3))

# the item writes carry the line
from stackshot.web import server
from stackshot.web.tools import update as _wt_update
from stackshot.service import create as _create
mk(23, 0, ask=""); add(marks("B", "A"), 23)
r = _wt_update.stackshot_update("g23", sender="home-agent", ask=ASK, options=opts(2))
check("update with options: the reply carries the notice", "options are A, B but canvas" in r and "shows B, A" in r, r[-400:])
r = _wt_update.stackshot_update("g23", sender="home-agent", description="- Goal: A thing\n- It lives here\n- Finished when it works")
check("update without options: no notice", "options are" not in r, r)
check("create's reply is built with the notice", "_page_marks_note.for_item(gid, item)" in inspect.getsource(_create), "")

# trouble gives no line
rec = _canvas.for_item("g20")[0]
(T / "state/canvas" / str(rec["number"]) / f"{rec['current']['sha256']}.html").unlink()
check("page file gone: silent, no failure", _on.for_item("g20") == "")
(T / "state/canvas" / str(rec["number"]) / "canvas.json").write_text("{damaged")
try:
    check("a damaged record: silent, no failure", _on.for_item("g20") == "")
except Exception as e:      # noqa: BLE001
    check("a damaged record: silent, no failure", False, repr(e))
print(f"\n{len(FAILS)} failed")
sys.exit(1 if FAILS else 0)
