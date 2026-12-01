"""Scenario test for the canvas-words notice (stackshot/service/canvas_words_note.py; the line create and update replies end with) — fixture data, no live store, no network.

Covers: a `notice:` line (never a refusal) when the ask's Decide clause or an option label is not in the linked canvas's page text; none when the words match (tags, entities, curly
quotes and spacing aside), when no canvas is linked, when the page cannot be read, or when the item holds no ask. `line` is not compared.

    tests/run-suite canvas_words_note        -> exit 0 / 1"""
import json, os, pathlib, re, sys, time

SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _scratch, _instance
sys.path.insert(0, STACK)
tmp = _scratch.mkdtemp(prefix="canvaswords-"); T = pathlib.Path(tmp)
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
OPTS = [{"label": "Approve", "line": "ship it"}, {"label": "Hold off", "line": "wait"}]
for n, ask in {7: ASK, 8: ASK.replace("approve", "reject"), 9: ""}.items():
    (T / f"store/g/{n}.json").write_text(json.dumps({"id": str(n), "subject": f"[home] item {n}", "description": "A thing. It lives here.", "status": "open", "updated": now, "state_updated": now,
                                                    "metadata": {"owner": OWNER, "project": "projects/alpha", "needs": ["decision"], "options": OPTS, **({"ask": ask} if ask else {})}}))

from stackshot.core import config as _cfg
from stackshot.service import canvas as _canvas, canvas_words_note as _cw
from stackshot.web.tools import canvas as TOOL

FAILS = []


def check(name, ok, detail=""):
    print(("ok    " if ok else "FAIL  ") + name + ("" if ok else f"  :: {str(detail)[:500]}"), flush=True)
    if not ok:
        FAILS.append(name)


_cfg.CFG.setdefault("canvas", {})["write"] = True
STORE = T / "state/canvas"; STORE.mkdir(parents=True)
check("no canvas linked: silent", _cw.note("g7") == "", _cw.note("g7"))
PAGE = (f'<html><body><a href="{BOARD}/items/7">item 7</a><h1>Whether to  <b>approve</b> the schema</h1>'
        '<p>Choose <i>Approve</i> or &ldquo;Hold off&rdquo; (or don\u2019t).</p><script>var x = "Reject";</script></body></html>')
TOOL.stackshot_canvas(action="add", page=PAGE, sender="my-x")
check("words match (tags, spacing, entities aside): silent", _cw.note("g7") == "", _cw.note("g7"))
it = json.loads((T / "store/g/7.json").read_text())
check("a passed item is read too", _cw.note("g7", it) == "")
it["metadata"]["options"] = [{"label": "Approve", "line": "text not in the page"}, {"label": "Hold   off", "line": ""}, {"label": "Reject", "line": ""}]
out = _cw.note("g7", it)
check("a changed label: a note naming it, not the matching ones", out.startswith("\nnotice: ") and 'option label "Reject"' in out and "Hold" not in out and "Approve" not in out, out)
it["metadata"]["options"] = OPTS
it["metadata"]["ask"] = ASK.replace("approve", "decline")
out = _cw.note("g7", it)
check("a changed ask: a note naming the Decide clause", out.startswith("\nnotice: ") and "Decide clause" in out and "option label" not in out, out)
changed = json.loads(json.dumps(it))
it["metadata"]["ask"] = ""
check("no ask: silent", _cw.note("g7", it) == "")
check("a canvas for another item: silent for this one", _cw.note("g8") == "", _cw.note("g8"))
rec = _canvas.for_item("g7")[0]
(STORE / str(rec["number"]) / f"{rec['current']['sha256']}.html").unlink()
check("page file gone: silent, no failure", _cw.note("g7", changed) == "")
(STORE / str(rec["number"]) / "canvas.json").write_text("{damaged")
try:
    check("a damaged record: silent, no failure", _cw.note("g7", changed) == "")
except Exception as e:      # noqa: BLE001
    check("a damaged record: silent, no failure", False, repr(e))
print(f"\n{len(FAILS)} failed")
sys.exit(1 if FAILS else 0)
