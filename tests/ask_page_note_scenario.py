"""Scenario test for the ask-page-note notice (stackshot/service/ask_page_note.py; the line create and update replies end with) — fixture data, no live store, no network.

Covers: one `notice:` line (the ask rests on nothing to open, and what to link; never a refusal) when an open needs=decision item holds an ask with no link and no canvas names it; none when a canvas names the item, when the ask holds a link (a
document, an artifact), when the item needs no decision, holds no ask or is closed; none when the canvas store has no folder; a damaged record never fails the call.

    tests/run-suite ask_page_note        -> exit 0 / 1"""
import json, os, pathlib, re, sys, time

SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _scratch, _instance
sys.path.insert(0, STACK)
tmp = _scratch.mkdtemp(prefix="deccanvas-"); T = pathlib.Path(tmp)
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
(T / "store/projects.json").write_text(json.dumps({"pages": {}}))
ASK = "Decide: whether to approve the schema · Recommend: Approve · Stakes: a week · By: no date"
ITEMS = {7: (["decision"], ASK, "open"), 8: (["decision"], ASK + " [doc](https://docs.example.org/d/1)", "open"), 9: ([], "", "open"),
         10: (["decision"], ASK, "closed"), 11: (["decision"], "", "open")}
for n, (needs, ask, status) in ITEMS.items():
    (T / f"store/g/{n}.json").write_text(json.dumps({"id": str(n), "subject": f"[home] item {n}", "description": "A thing. It lives here.", "status": status, "updated": now, "state_updated": now,
                                                    "metadata": {"owner": OWNER, "project": "projects/alpha", "needs": needs, **({"ask": ask} if ask else {})}}))

from stackshot.core import config as _cfg
from stackshot.service import canvas as _canvas, ask_page_note as _dc
from stackshot.web.tools import canvas as TOOL

FAILS = []


def check(name, ok, detail=""):
    print(("ok    " if ok else "FAIL  ") + name + ("" if ok else f"  :: {str(detail)[:500]}"), flush=True)
    if not ok:
        FAILS.append(name)


def has(out):
    return out.startswith("\nnotice: ") and "rests on nothing to open" in out and "links this item in its opening part" in out and out.count("\n") == 1


_cfg.CFG.setdefault("canvas", {})["write"] = True
STORE = T / "state/canvas"
check("no store folder: no canvas can name it, so the notice, and no failure", has(_dc.note("g7")), _dc.note("g7"))
STORE.mkdir(parents=True)
check("decision, ask without a link, no canvas: the notice", has(_dc.note("g7")), _dc.note("g7"))
check("the notice reads from a passed item too", has(_dc.note("g7", json.loads((T / "store/g/7.json").read_text()))))
check("ask holds a link: none", _dc.note("g8") == "")
check("not a decision: none", _dc.note("g9") == "")
check("closed: none", _dc.note("g10") == "")
check("decision with no ask: none", _dc.note("g11") == "")
for n, extra in ((12, {"draft": "The text to paste."}), (13, {"links": [{"label": "notes", "url": "https://docs.example.org/n"}]})):
    (T / f"store/g/{n}.json").write_text(json.dumps({"id": str(n), "subject": f"[home] item {n}", "description": "A thing.", "status": "open", "updated": now, "state_updated": now,
                                                    "metadata": {"owner": OWNER, "project": "projects/alpha", "needs": ["decision"], "ask": ASK, **extra}}))
check("a draft on the item: none", _dc.note("g12") == "", _dc.note("g12"))
check("reference links on the item: none", _dc.note("g13") == "", _dc.note("g13"))
TOOL.stackshot_canvas(action="add", page=f'<html><body><a href="{BOARD}/items/7">item 7</a><p>page</p></body></html>', sender="my-x")
check("a canvas names the item: none", _dc.note("g7") == "" and _canvas.for_item("g7") != [], _dc.note("g7"))
(STORE / "1" / "canvas.json").write_text("{damaged")
try:
    _dc.note("g7"); check("a damaged record never fails the call", True)
except Exception as e:      # noqa: BLE001
    check("a damaged record never fails the call", False, repr(e))
print(f"\n{len(FAILS)} failed")
sys.exit(1 if FAILS else 0)
