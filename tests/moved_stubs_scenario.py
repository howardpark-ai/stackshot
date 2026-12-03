"""Scenario test for what a move to another board does to the closed counts (stackshot/web/ui/render.py Board.__init__'s `done`, web/render.py's twin, web/home_rows.py, web/all_boards.py totals,
model/model.py is_moved_stub, which both read) — two made-up stores in a temp folder, no network, no live store.

A move leaves a stub on the old board (completed, outcome `moved`, `metadata.moved_to`) and makes a new item on the new board (`metadata.moved_from`). The work is one piece of work, so it counts once, on the board that owns it now.

Covers:
  * the old board's Closed count and its Last 14 days list leave the stubs out (a stub whose copy is completed, one whose copy is open, one older than 14 days, one that carries only the outcome `moved`), and keep the ordinary closes;
  * the new board counts a completed copy once, as itself, and an open copy as open; an item that was never moved counts as before;
  * the all-boards totals (all_boards.totals over the two boards' own counts) are the sum of those, so a moved item is in them once;
  * the count, the Last 14 days list, the Closed page's section, the brief's `N completed in 14d` and board.md's Completed section all say the same number;
  * the "N new" of the Closed card does not move with a move (a move writes no landed record, and the outcome `moved` never lands);
  * the open lists are what they were: a stub is closed, so it is on none of them;
  * a stub stays readable: its item page answers and links to the copy.

    tests/run-suite moved_stubs        → exit 0 / 1"""
import json, logging, os, pathlib, re, sys, time

SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _scratch, _instance
tmp = _scratch.mkdtemp(prefix="moved-stubs-"); T = pathlib.Path(tmp)
toml = _instance.apply(_instance.base_toml())
toml = toml.replace('session_links = "~/.local/state/salamander/fleet"', 'session_links = ""', 1); assert 'session_links = ""' in toml
for key, val in (("repo", tmp), ("store", f"{tmp}/old"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"),
                 ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"), ("project_touch", f"{tmp}/touch"), ("rules", f"{tmp}/RULES.md"), ("timezone", "Asia/Dubai")):
    toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
toml = _instance.set_person(toml)
for pat, rep in ((r'(?m)^board_url = "[^"]*"', 'board_url = "https://board.example.org"'), (r'(?m)^base_url = "[^"]*"', 'base_url = "https://board.example.org"'),
                 (r'(?m)^ui_open = true', 'ui_open = false')):
    toml, n = re.subn(pat, rep, toml); assert n == 1, pat
(T / "stackshot.toml").write_text(toml, encoding="utf-8")
(T / "RULES.md").write_text("# rules\n\n" + "- a rule the connector serves, long enough to count as a rulebook.\n" * 20, encoding="utf-8")
os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off", STACKSHOT_FLEET_DIR=f"{tmp}/fleet"); os.environ.pop("STACKSHOT_URL", None)
for d in ("old/a", "dev/a", "fleet/a", "state/anchor-hub", "secrets", "touch", "brain/projects"): (T / d).mkdir(parents=True)
for b in ("old", "dev"): (T / b / "projects.json").write_text('{"pages": {}}')
sys.path.insert(0, STACK); logging.disable(logging.INFO)
fails = []; ran = []
def check(name, cond, got=None):
    ran.append(name)
    if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:700]}" if got is not None else ""))

now0 = time.time(); DAY = 86400.0
DESC = "- Goal: A thing\n- It lives here\n- Finished when it works"
def item(board, i, status="completed", age_days=1.0, **meta):
    su = now0 - age_days * DAY
    (T / board / "a" / f"{i}.json").write_text(json.dumps({"id": str(i), "subject": f"item {i}", "description": DESC, "status": status, "updated": su, "state_updated": su, "confirmed": su,
                                                          "metadata": {"owner": "work-osprey-main", "next": "the next step", **meta}}))
def stub(to_id, outcome="moved"):
    return dict(outcome=outcome, reason=f"moved to dev#{to_id} https://dev.example.org/items/a{to_id}", moved_to={"board": "dev", "gid": f"a{to_id}", "id": str(to_id), "url": f"https://dev.example.org/items/a{to_id}", "moved": now0 - DAY})
def copy(from_id): return dict(moved_from={"board": "old", "gid": f"a{from_id}", "id": str(from_id), "url": f"https://board.example.org/items/a{from_id}", "created": now0 - 30 * DAY, "moved": now0 - DAY})

# old: 1 stub whose copy is completed · 2 stub whose copy is open · 3 ordinary completed · 4 stub older than 14 days · 5 completed with only the outcome `moved` · 6 open item
item("old", 1, **stub(11)); item("old", 2, **stub(12)); item("old", 3, outcome="done", reason="shipped")
item("old", 4, age_days=20, **stub(14)); item("old", 5, outcome="moved", reason="moved away"); item("old", 6, status="open")
# dev: 11 the completed copy of 1 · 12 the open copy of 2 · 13 completed, never moved · 14 the copy of 4, completed long ago (out of the window) · 15 open, never moved
item("dev", 11, outcome="done", reason="shipped", **copy(1)); item("dev", 12, status="open", **copy(2)); item("dev", 13, outcome="done", reason="shipped")
item("dev", 14, age_days=20, outcome="done", reason="shipped", **copy(4)); item("dev", 15, status="open")

from stackshot.core import store as _store
from stackshot.service import landed as ld
from stackshot.web import home_rows, all_boards
from stackshot.web.ui import render
from stackshot.web import render as render_text

def board(name, mod=render): return mod.Board(str(T / name))
def drawn(name):
    """The rows the board gives the all-boards view: home_rows' own draw, with the store set to this board's folder."""
    keep = _store.STORE
    try:
        _store.STORE = T / name; home_rows.clear(); return home_rows._draw("")
    finally:
        _store.STORE = keep; home_rows.clear()
def ids(rows): return sorted(r["gid"] for r in rows)
def opens(d): return sum(d["counts"][k] for k in home_rows.LISTS)

# the landed record of an agent's close of the ordinary item; the move wrote none, and the outcome `moved` never lands
check("the outcome `moved` is not one that lands", ld.record("a1", int(now0) - 100, "moved") is False and ld.records() == [], ld.records())
ld.record("a3", int(now0) - 100, "done")

H, D = drawn("old"), drawn("dev")
bh, bd = board("old"), board("dev")
check("old: the stubs are not in the closed count (3 is the one ordinary close)", H["counts"]["closed"] == 1 and ids(bh.done) == ["a3"], (H["counts"], ids(bh.done)))
check("dev: the completed copy and the never-moved close count, the old copy is out of the window, the open ones are open", D["counts"]["closed"] == 2 and ids(bd.done) == ["a11", "a13"], (D["counts"], ids(bd.done)))
check("the all-boards totals count the moved item once: 1 + 2", all_boards.totals([all_boards.Read("h", "old", all_boards.OK, H), all_boards.Read("d", "dev", all_boards.OK, D)])["closed"] == 3)
check("the closed count is the length of the Last 14 days list the board draws", len(H["lists"]["closed"]) == H["counts"]["closed"] and len(D["lists"]["closed"]) == D["counts"]["closed"], (len(H["lists"]["closed"]), len(D["lists"]["closed"])))
check("the Closed page's Last 14 days section shows the same rows and number",
      re.search(r'<span class="count">1</span>', bh.completed_html()) is not None and bh.completed_html().count('class="ir-link"') == 1 and "/items/a1\"" not in bh.completed_html()
      and re.search(r'<span class="count">2</span>', bd.completed_html()) is not None and bd.completed_html().count('class="ir-link"') == 2, bh.completed_html()[:600])
check("the brief line says the same count", bh.brief().splitlines()[0].count(" 1 completed in 14d") == 1 and bd.brief().splitlines()[0].count(" 2 completed in 14d") == 1, (bh.brief().splitlines()[0], bd.brief().splitlines()[0]))
tb, td = board("old", render_text), board("dev", render_text)
check("the text renderer in web/render.py agrees: same done list and same line", ids(tb.done) == ["a3"] and ids(td.done) == ["a11", "a13"] and tb.brief().splitlines()[0].count(" 1 completed in 14d") == 1, (ids(tb.done), tb.brief().splitlines()[0]))
full = render.Board(str(T / "old")).render({"full"})["full"]; completed = full[full.find("## Completed (last 14 days)"):]
check("board.md's Completed section lists the ordinary close only", completed.count("- <a id=") == 1 and "item 3" in completed and "item 1" not in completed.replace("item 11", ""), completed[:500])
check("the 'N new' of the Closed card is the one agent close on both boards and a move changes nothing", H["new"] == 1 and D["new"] == 0 and bh.landed_count() == 1 and bd.landed_count() == 0, (H["new"], D["new"]))
check("the open lists hold the open items only: old 1, dev 2 (the open copy counts once, on dev)", opens(H) == 1 and opens(D) == 2, (H["counts"], D["counts"]))
check("a stub is on no open list and its copy's open item is not on old", all(f'/items/a{n}"' not in row for k in home_rows.LISTS for row in H["lists"][k] for n in (1, 2, 4, 5)), None)
from stackshot.web import server  # installs the item readers' hooks (web/wiring.py), as the running server does
from stackshot.web.tools import get as _get
page = bh.item_html("a1")
check("a stub stays readable: its item page answers and the get tool's text leads with the link to the copy", "item 1" in page and "https://dev.example.org/items/a11" in _get._fmt(next(r for r in bh.rows if r["gid"] == "a1")), _get._fmt(next(r for r in bh.rows if r["gid"] == "a1"))[:300])

print(f"{len(ran) - len(fails)}/{len(ran)} checks passed" + ("" if not fails else f"; FAILED: {len(fails)}"))
sys.exit(1 if fails else 0)
