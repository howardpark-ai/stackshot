"""The rows under a decision's question (model/ask_rows.py, metadata.ask_rows): limits, create and update, cleared with the question, drawn escaped on every surface. Fixture data, no live store, no network.

    tests/run-suite ask_rows  -> exit 0 / 1"""
import json, logging, os, pathlib, re, sys, time
SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
sys.path.insert(0, SCR)
import _env, _instance, _scratch
tmp = _scratch.mkdtemp(prefix="ask-rows-"); T = pathlib.Path(tmp)
toml = _instance.apply(_instance.base_toml(), keywords=True)
toml = re.sub(r'(?m)^transcripts = .*$', f'transcripts = ["{tmp}/transcripts"]', toml)
_env.write(tmp, toml, prefixes=True, person=True, require_marks=False)
for d in ("store/a", "fleet/a", "state/anchor-hub", "brain/projects", "transcripts/-home-x"): (T / d).mkdir(parents=True)
NAMES = ("home-front", "team-back")
U = {n: f"00000000-0000-4000-8000-00000000000{i}" for i, n in enumerate(NAMES, 1)}
now0 = time.time()
(T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "testbox", "claude": "1.0.0"}))
(T / "fleet/a/sessions.json").write_text(json.dumps({u: {"name": n, "machine": "a", "seen": now0} for n, u in U.items()}))
(T / "store/projects.json").write_text(json.dumps({"pages": {"projects/alpha": {"title": "Alpha", "name": "Alpha", "org": "home", "tags": [], "type": "project", "session": "home-front", "status": "active",
                                                                            "board": [], "board_open": 0, "agents": {"home-front": "the front", "team-back": "the back"}, "back_agents": {"team-back": "the back"}}}}))
(T / "brain/projects/alpha.md").write_text("---\ntitle: Alpha\ndisplay-name: home-front\n---\n\n# Alpha\n")
(T / "store/next-id").write_text("900"); (T / "store/anchors.json").write_text("{}")
DESC = "- A thing\n- It lives here\n- Done when done"
ASK = "Decide: which new senders go to the newsletter label · Recommend: the first · Stakes: mail is missed either way · By: no date"
OPTS = [{"label": "First", "line": "Only the event mail moves.", "recommended": True}, {"label": "Both", "line": "The event mail and the fund mail move.", "recommended": False}]
ROWS = [{"name": "Event <list>", "value": "news.and.a.very.long.local.part@events.example.com", "note": "1 mail & counting"}, {"name": "Fund", "value": "jo@fund.example.org"}]
def item(i, **meta):
    (T / f"store/a/{i}.json").write_text(json.dumps({"id": str(i), "subject": f"[home] item {i}", "description": DESC, "status": "open", "updated": now0 - 9000, "state_updated": now0 - 9000,
                                                      "confirmed": now0 - 9000, "metadata": {"owner": U["home-front"], "project": "projects/alpha", "next": "team-back: do the thing", **meta}}))
mt = lambda i: json.loads((T / f"store/a/{i}.json").read_text())["metadata"]
fails = []; ran = []
def check(name, cond, got=None):
    ran.append(name)
    if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:700]}" if got is not None else ""))
def refused(name, f, *want):
    try:
        out = f(); check(name, False, out)
    except Exception as e:
        check(name, all(w in str(e) for w in want), str(e))
sys.path.insert(0, STACK); logging.disable(logging.INFO)
from stackshot.web import server      # noqa: F401  — registers the tools
from stackshot.web import home
from stackshot.web.tools import create as _create, get as _get
from stackshot.web.ui import answer_frame as AF, brief as ui_brief, render as ui_render
from stackshot.service import update as _update
from stackshot.model import ask_rows as AR, ask_ref, ask_leaves
_env.no_publish(); _env.no_owing_note(); _env.notices()
upd = lambda i, **kw: _update._update(f"a{i}", sender="home-front", **kw)

# ---- limits
check("parse: good rows pass, trimmed, an empty note left out", AR.parse([{"name": " a ", "value": "b", "note": ""}, {"name": "c", "value": "d"}]) == ([{"name": "a", "value": "b"}, {"name": "c", "value": "d"}], []))
check("parse: clear and not passed", all(AR.parse(x) == ([], []) for x in ([], "none", "")) and AR.parse(None) == (None, []))
check("parse: a JSON string is read", AR.parse(json.dumps(ROWS))[0] == ROWS)
row = {"name": "n", "value": "v"}
for what, bad in {"one row": [row], "nine rows": [row] * 9, "a long name": [row, {"name": "x" * 81, "value": "v"}], "a long value": [row, {"name": "n", "value": "x" * 121}],
                  "a long note": [row, {**row, "note": "x" * 161}], "no value": [row, {"name": "n"}], "a line break": [row, {"name": "a\nb", "value": "v"}], "an unknown key": [row, {**row, "url": "u"}], "no list": {"name": "n"}}.items():
    got, faults = AR.parse(bad)
    check(f"parse: {what} is refused, naming ask_rows", got is None and faults and all("ask_rows" in f for f in faults), faults)
check("parse: the caps themselves pass", AR.parse([{"name": "x" * 80, "value": "y" * 120, "note": "z" * 160}] * 8)[1] == [])

# ---- create and update
mk = lambda **kw: _create._create(subject="[home] pick the newsletter senders", description=DESC, project="projects/alpha", owner="home-front", **kw)
out = mk(needs=["decision"], ask=ASK, options=OPTS, ask_rows=ROWS)
gid = (re.match(r"created a(\d+)", out) or [0, ""])[1]
check("create: the rows are stored", bool(gid) and mt(gid).get("ask_rows") == ROWS, out)
refused("create: rows with no question are refused", lambda: mk(needs=["team-back"], next="team-back: build it", ask_rows=ROWS), "ask_rows")
item(1, needs=["decision"], ask=ASK, options=OPTS, mover="Oliver", then="team-back")
upd(1, ask_rows=ROWS)
check("update: sets the rows", mt(1).get("ask_rows") == ROWS, mt(1))
upd(1, next="team-back: another step")
check("update: a write that passes none keeps them", mt(1).get("ask_rows") == ROWS, mt(1))
upd(1, ask_rows=[])
check("update: [] clears", "ask_rows" not in mt(1), mt(1))
item(2, needs=["decision"], ask=ASK, options=OPTS, mover="Oliver", then="team-back", ask_rows=ROWS)
upd(2, ask=ASK.replace("go to", "move to"), options=OPTS)
check("update: a new question without rows drops them", "ask_rows" not in mt(2), mt(2))
item(3, needs=["decision"], ask=ASK, options=OPTS, mover="Oliver", then="team-back", ask_rows=ROWS)
upd(3, clear_ask=True)
check("update: the rows go with the question", "ask_rows" not in mt(3), mt(3))
item(4, needs=["team-back"], mover="team-back")
refused("update: rows on an item with no question are refused", lambda: upd(4, ask_rows=ROWS), "ask_rows")

# ---- the reference and the question's own fields
m = {"needs": ["decision"], "ask": ASK, "ask_rows": ROWS}
check("reference: the rows are part of it", len({ask_ref.ref_of(x, "") for x in (m, {**m, "ask_rows": ROWS[::-1]}, {k: v for k, v in m.items() if k != "ask_rows"})}) == 3)
check("fields: a change of rows is a change of the question", ask_leaves.fields_changed({"ask_rows": ROWS}, {}) == ["ask_rows"])

# ---- drawn, escaped, on every surface
item(10, needs=["decision"], ask=ASK, options=OPTS, mover="Oliver", then="team-back", ask_rows=ROWS)
b = ui_render.Board(f"{tmp}/store")
ym = {r["gid"]: (r, meta) for r, meta in b.home_pairs()[home.YOUR_MOVE]}
BOX = {"action": "/items/a10/answer", "token": "T", "sent": "", "member": "Oliver"}
rec = ym["a10"][0]
surfaces = {"home": b.home_row(*ym["a10"], home.YOUR_MOVE), "page": b.item_html("a10", answer=BOX), "brief": ui_brief.article(b, "a10", BOX)[0],
            "chat card": AF.item_body(b, rec, "open", b.home_ask(rec, "T", "", False)),
            "answered card": AF.item_body(b, rec, "answered", {"ts": now0, "ask": ASK, "ask_rows": ROWS, "text": "ok"})}
for where, htm in surfaces.items():
    check(f"{where}: one list, each row its name, value and note", htm.count('class="askrows"') == 1 and htm.count('class="askrow"') == 2, htm[:700])
    check(f"{where}: escaped and whole", "Event &lt;list&gt;" in htm and "<list>" not in htm and ROWS[0]["value"] in htm and "1 mail &amp; counting" in htm, htm[:700])
from stackshot.web import home_rows as _hr
check("home: the row passes the row check", _hr._row_ok(surfaces["home"]), surfaces["home"][:700])
g = _get.stackshot_get("a10")
check("get: lists the rows", "ask rows:\nEvent <list> | " + ROWS[0]["value"] + " | 1 mail & counting\nFund | jo@fund.example.org" in g, g)
css = b._css()
check("style: the rows wrap and are never cut", ".askrows{" in css and "overflow-wrap:anywhere" in css.split(".askrows{", 1)[1][:600])
print(("ok" if not fails else "FAILED") + f": ask rows scenario, {len(ran)} checks" + (f", {len(fails)} failed" if fails else "")); sys.stdout.flush()
import shutil; shutil.rmtree(tmp, ignore_errors=True)
os._exit(1 if fails else 0)
