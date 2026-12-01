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
(T / "store/projects.json").write_text(json.dumps({"pages": {"projects/alpha": {"title": "Alpha", "name": "Alpha", "org": "home", "tags": [], "type": "project", "session": "home-other",
                                                                                "agents": {"home-agent": "builds it"}, "back_agents": {"home-agent": "builds it"}, "status": "active", "board": [], "board_open": 0}}}))
(T / "brain/projects/alpha.md").write_text("---\ntitle: Alpha\n---\n\n# Alpha\n")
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
from stackshot.core import canvas_words as _cwc


def mk(n, ask, opts=OPTS):
    (T / f"store/g/{n}.json").write_text(json.dumps({"id": str(n), "subject": f"[home] item {n}", "description": "A thing. It lives here.", "status": "open", "updated": now, "state_updated": now,
                                                    "metadata": {"owner": OWNER, "project": "projects/alpha", "needs": ["decision"], "options": opts, **({"ask": ask} if ask else {})}}))


def page(n, body):
    TOOL.stackshot_canvas(action="add", page=f'<html><body><a href="{BOARD}/items/{n}">item {n}</a>{body}</body></html>', sender="my-x")


def dec(text):
    return f"Decide: {text} · Recommend: Approve · Stakes: a week · By: no date"


# 1  an inline tag leaves no gap; a block tag does
mk(10, dec("approve the design."), [{"label": "Approve", "line": ""}])
page(10, "<p>Approve the <b>design</b>.</p>")
check("inline tag before a period: silent", _cw.note("g10") == "", _cw.note("g10"))
mk(11, dec("design, now"), [])
page(11, '<p>Ship the <a href="/x">design</a>, now</p>')
check("a link before a comma: silent", _cw.note("g11") == "", _cw.note("g11"))
check("an unknown tag is inline", _cwc.plain("<p>de<foo-x>sign</p>".replace("foo-x", "blink")) == "design")
check("a block tag keeps a gap", _cwc.plain("<p>one</p><p>two</p>") == "one two" and _cwc.plain("a<br>b<li>c") == "a b c")
check("a block tag still splits what must not join", _cwc.missing(_cwc.plain("<p>approve</p><p>design</p>"), "approvedesign", []) == ["ask"])
mk(12, dec("approve the design"), [])
page(12, "<p>Approve</p><p>the</p><p>design</p>")
check("block tags give spaces, words still match", _cw.note("g12") == "", _cw.note("g12"))
# 2  markdown in the clause or a label
mk(13, dec("approve the [design](https://example.org/x/y) **now** and `soon`"), [{"label": "- **Approve**", "line": ""}, {"label": "1. _Hold_ off", "line": ""}])
page(13, '<p>Approve the <a href="https://example.org/x/y">design</a> now and <code>soon</code>. <b>Approve</b> or <i>hold</i> off</p>')
check("markdown link, bold, code, list markers: silent", _cw.note("g13") == "", _cw.note("g13"))
mk(14, dec("approve the <https://example.org/a> design"), [])
page(14, "<p>approve the design</p>")
check("a bare autolink is dropped: silent", _cw.note("g14") == "", _cw.note("g14"))
mk(15, dec("approve the [schema](https://example.org/a) now"), [])
page(15, "<p>approve the design now</p>")
check("markdown reduced, words differ: a note", "Decide clause" in _cw.note("g15"), _cw.note("g15"))
check("snake_case keeps its underscore", _cwc.missing(_cwc.plain("<p>set my_var now</p>"), "set my_var now", []) == [] and _cwc.missing(_cwc.plain("<p>set myvar now</p>"), "set my_var now", []) == ["ask"])
# 3  unicode
NFD = __import__("unicodedata").normalize("NFD", "café schéma")
check("NFD page, NFC ask: silent", _cwc.missing(_cwc.plain(f"<p>{NFD}</p>"), "café schéma", []) == [] and NFD != "café schéma")
check("ellipsis, dashes, minus", _cwc.missing(_cwc.plain("<p>wait… a–b c—d e−f</p>"), "wait... a-b c-d e-f", []) == []
      and _cwc.missing(_cwc.plain("<p>wait... a-b</p>"), "wait… a—b", []) == [])
check("nbsp and zero-width", _cwc.missing(_cwc.plain("<p>a b c​d</p>"), "a b cd", []) == [])
# script / style
mk(16, dec("reject the design"), [])
page(16, '<script>var s = "reject the design";</script><style>.x{content:"reject the design"}</style><p>approve the design</p>')
check("script/style text is no match: a note", "Decide clause" in _cw.note("g16"), _cw.note("g16"))
mk(17, dec("approve the design"), [])
page(17, "<script>if (a < b) { x = '</p>'; }</script><p>approve the <style>.q{}</style>design</p>")
check("script/style dropped, the rest matches: silent", _cw.note("g17") == "", _cw.note("g17"))
# several canvases on one item: the newest is compared
mk(18, dec("approve the design"), [])
page(18, "<p>approve the design</p>")
page(18, "<p>reject the design</p>")
check("two canvases: the newest decides (differs: a note)", "canvas " + str(_canvas.for_item("g18")[0]["number"]) in _cw.note("g18"), _cw.note("g18"))
page(18, "<p>approve the design</p>")
check("a newer matching canvas: silent", _cw.note("g18") == "", _cw.note("g18"))
# update: the note only for a call that carries ask or options; ask="none" / clear
from stackshot.web import server; from stackshot.web.tools import update as _wt_update
CALLS = []
_real = _cw.note
_cw.note = lambda gid, item=None: (CALLS.append(gid), "")[1]
try:
    mk(19, ASK)
    upd = lambda **kw: _wt_update.stackshot_update("g19", sender="home-agent", **kw)
    upd(description="- Goal: A thing\n- It lives here\n- Finished when it works")
    check("update without ask or options: note not called", CALLS == [], CALLS)
    upd(ask=ASK.replace("a week", "two weeks"))
    check("update with ask: note called", CALLS == ["g19"], CALLS)
    upd(options=[{"label": "Approve", "line": "go", "recommended": True}, {"label": "Hold off", "line": "wait"}])
    check("update with options: note called", CALLS == ["g19", "g19"], CALLS)
    upd(ask="none")
    check("ask none: no ask left, and no failure", not json.loads((T / "store/g/19.json").read_text())["metadata"].get("ask"), json.loads((T / "store/g/19.json").read_text())["metadata"])
    upd(clear_ask=True)
finally:
    _cw.note = _real
mk(20, dec("approve the design"), [])
page(20, "<p>reject</p>")
it20 = json.loads((T / "store/g/20.json").read_text())
check("a note before the ask is cleared", "Decide clause" in _cw.note("g20", it20))
it20["metadata"]["ask"] = ""
check("ask cleared: silent", _cw.note("g20", it20) == "")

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
