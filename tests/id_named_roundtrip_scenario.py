"""Scenario test: every reader of an item id finds the same item on a board with a name and on one without. The board writes an id with its own name
(shown() → zebra#7 on a board named zebra), and a session, a link or an older record still writes the board word + #7, a bare #7 or /items/7: each reader below
takes each form it reads to the one item g7, and an index keyed by the id as shown answers every form (ghsync.id_forms / index_by_forms / forms_rx / as_shown).
The walk runs for the board with no name and for each name of NAMES, names the grammar of core/board_names.py allows with a digit segment, a digit after one
letter, a trailing hyphen and the shape of a store id among them: a reader with a name pattern of its own that is narrower than the grammar fails here.

  1  the router: a notice's item refs (loose and plain) and items_named, through the tick's own Context index, for the board word, the own name, #7 and /items/7
  2  the audit: the overview's item page of a findings-log id, the filing pass's wait-end finding (found, and its evidence written with the id as the board shows it), the walk's
     links, the send stamps and verdicts of a record written before the board had its name (finding_key, carried)
  3  the readers of an id typed in: call_log kind_of, rebullet_descriptions --only, refusal_report's item key, cap_words --b-item, model/ids _norm_id
  4  the readers of a server text: stale_notice (the items a queued notice names), subagent_tie (a subagent's description), telling's mention matcher
  5  the registry: a call that writes an id as shown (shown(), a wrapper of it, or an f-string of id_prefix()) whose result is a dict key, a set member, a subscript, compared, looked up or escaped into a
     regex fails here unless it goes through id_forms / forms_rx / index_by_forms / as_shown or is listed in ALLOWED with the reason it holds
  6  more readers of a text that names an item: the router's audit batch lines, the merge-queue release rule, the FYI-note reader, the rebullet id check, the English-line
     word count, the wait-end rule's pull-request reader, and the search index (every form finds the item, also after the board gets its name with no edit to the item)
  7  a rename (zebra, then yak): an audit record stored under zebra#7 reads on under yak#7 (as_shown), and the search index answers yak#7 for an item not edited since
  8  the census: every string literal of stackshot/ that holds a hand-written id pattern (a `#` then a digit class, a name class right before a `#`, or a board# builder)
     is listed in CENSUS with the reason it reads every name the grammar allows; a new one fails here until it is built on board_names.NAME / id_word or listed
  9  the differential: every module-level regex of stackshot/ that holds a # reads <name>#7 in sixteen contexts as it reads the board word's #7, for every name of NAMES;
     one that reads the two differently fails here unless it is listed in DIFFERS with why that is no misreading

Made-up board names, no network, no live store; the store is a scratch folder.

    tests/run-suite id_named_roundtrip        → exit 0 / 1"""
import ast, contextlib, io, json, os, pathlib, re, sys, time, types
SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _scratch, _instance
BW = "bo" + "ard"  # the id word, built so no source line holds the literal id shape
TMP_ID = "-".join((BW, "tmp", "box1")) + "#3"  # a temporary id, built from parts for the same reason
tmp = _scratch.mkdtemp(prefix="idroundtrip-"); T = pathlib.Path(tmp)
sys.path.insert(0, STACK); sys.path.insert(0, os.path.join(STACK, "tools"))
toml = pathlib.Path(STACK, "stackshot.example.toml").read_text(encoding="utf-8")
toml = toml.replace('session_links = "~/.local/state/salamander/fleet"', 'session_links = ""', 1); assert 'session_links = ""' in toml   # never the host's sala store
for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"), ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"),
                 ("project_touch", f"{tmp}/touch"), ("rules", f"{tmp}/RULES.md")):
    toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
toml = _instance.set_person(toml)
toml, n = re.subn(r'(?m)^(\[audit\][^\n]*\n)enabled = false', r'\g<1>enabled = true', toml); assert n == 1
(T / "stackshot.toml").write_text(toml, encoding="utf-8")
(T / "home/.claude/sessions").mkdir(parents=True)                                              # an isolated HOME: the pane registry is a folder of ours
os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off", HOME=str(T / "home"), STACKSHOT_FLEET_DIR=f"{tmp}/fleet"); os.environ.pop("STACKSHOT_URL", None)
for d in ("store/g", "brain/projects", "fleet/a", "state", "touch", "secrets"): (T / d).mkdir(parents=True)
(T / "store/anchors.json").write_text("{}"); (T / "store/projects.json").write_text(json.dumps({"pages": {}})); (T / "store/next-id").write_text("1")
(T / "fleet/a/sessions.json").write_text("{}"); (T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "testbox", "claude": "1.0.0"}))
H = 3600; now = time.time(); OWNER = "00000000-0000-4000-8000-000000000001"
def stored(n, nxt, **meta):
    d = {"id": str(n), "subject": f"[alpha] item {n}", "description": "- A thing, finished when it works", "status": "open", "updated": now - 3 * H, "state_updated": now - 3 * H, "confirmed": now - 3 * H,
         "written_at": now - 3 * H, "written_by": "home-agent", "metadata": {"owner": OWNER, "project": "projects/alpha", "state": "doing", "needs": ["home-agent"], "next": nxt, **meta}}
    (T / f"store/g/{n}.json").write_text(json.dumps(d), encoding="utf-8")
    return d
stored(7, "home-agent: build the parser")

fails = []; ran = []
def check(name, cond, got=None):
    ran.append(name)
    if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:600]}" if got is not None else ""))
def attempt(fn, *a, **k):
    """fn(*a, **k), or the exception's name: a reader that raises on a form fails its check instead of stopping the run."""
    try:
        return fn(*a, **k)
    except BaseException as e:  # noqa: BLE001  (argparse's error is a SystemExit)
        return f"<{e.__class__.__name__}: {e}>"

from stackshot.core import config as _cfg
from stackshot.github import ghsync as G
REAL = _cfg.CFG
@contextlib.contextmanager
def named(name):
    """This board named `name` ("" = no name), the way the server reads it ([web] path_prefix)."""
    _cfg.CFG = {**REAL, "web": {**REAL.get("web", {}), "path_prefix": name}}
    try:
        yield
    finally:
        _cfg.CFG = REAL

from stackshot.router import router as RT, router_live as RL
from stackshot.anchors import anchors as _anc
from stackshot.audit import audit_overview as AO, audit_checks as AC, audit_run as AR, wait_loops as WL, subagent_tie as STIE
from stackshot.waits import wait_loop as WLP, wait_end as WE
from stackshot.tools import next_report as NR, rebullet_descriptions as RB, refusal_report as RR, cap_words as CW
from stackshot.core import call_log as CL, board_names as BN
from stackshot.model import ids as IDS, rebullet as REB, field_gates as FG
from stackshot.fleet import stale_notice as SN
from stackshot.service import telling as TELL, messaging as MSG
from stackshot.web import search as SRCH

def audit_index(items):
    """The index the audit passes build of their items ({id as shown: store id}): ghsync.index_by_forms where it is (the registry below holds the passes to it), else the one-form map the passes built before."""
    f = getattr(G, "index_by_forms", None)
    return f(items, NR.shown) if f else {NR.shown(g): g for g in items}

# names a board may have (core/board_names.py: 2 to 32 lower-case letters, digits and hyphens, starting with a letter): a plain word, a digit segment, a digit
# after one letter, a hyphen-joined name ending in a digit, a trailing hyphen, the shape of a store id (g9: its id g9#7 must not read as item g9), the longest
NAMES = ("zebra", "team-2", "a1", "my-board-2", "x-y-9", "ab-", "g9", "q" + "7" * 31)
check("0 every name of the walk is a name the grammar allows", all(BN.valid(n) is None for n in NAMES), {n: BN.valid(n) for n in NAMES if BN.valid(n)})
stored(9, "home-agent: an item whose store id is a board name's shape")        # g9 exists: a reader that reads g9#7 as g9 finds the wrong item

SRCH.reset()
SEARCH_BOARD = types.SimpleNamespace(rows=[], fleet={}, sess={}, proj={}, item_events=lambda r: ([(now, "created", "made")],))
def search_finds(q):
    """The store ids of the items the board's search answers `q` with, after a sync of the item files as they are (no edit between two calls: an item is indexed again only when its file moves)."""
    SEARCH_BOARD.rows = [{**json.loads((T / f"store/g/{n}.json").read_text()), "gid": f"g{n}", "_path": str(T / f"store/g/{n}.json")} for n in (7, 9)]
    with contextlib.redirect_stderr(io.StringIO()):
        SRCH.sync(SEARCH_BOARD)
    return sorted(h["key"] for h in SRCH.find(SRCH.words(q)) if h["kind"] == "item")

for nm in ("", *NAMES):
    with named(nm):
        pre = nm or BW
        tag = f"name={nm!r}"
        WORD, OWN, BARE, LINK = f"{BW}#7", f"{pre}#7", "#7", "/items/7"
        check(f"0 {tag}: the board writes g7 as {pre}#7", G.shown("g7") == OWN, G.shown("g7"))
        # ---- 1. the router
        cx = RT.Context()
        it7 = cx.index.get("g7")
        check(f"1 {tag}: the tick's Context reads the store's g7", it7 is not None and it7.get("gid") == "g7", sorted(cx.index)[:8])
        root = cx.root(_anc.project_of(it7)) if it7 else ""
        for form in (WORD, OWN, BARE, LINK):
            got = attempt(RL._named_items, {}, {}, f"a notice that names {form} to land", cx)
            check(f"1 {tag}: a notice naming {form} is about g7 (_named_items, loose)", isinstance(got, list) and [t.get("gid") for t in got] == ["g7"], got if not isinstance(got, list) else [t.get("gid") for t in got])
        for form in (WORD, OWN, LINK):
            got = attempt(RL._named_items, {}, {}, f"a message that names {form} to land", cx, True)
            check(f"1 {tag}: a session's message naming {form} is about g7 (_named_items, plain)", isinstance(got, list) and [t.get("gid") for t in got] == ["g7"], got if not isinstance(got, list) else [t.get("gid") for t in got])
        for form in (WORD, OWN):
            got = attempt(cx.items_named, f"the ruling names {form}", root)
            check(f"1 {tag}: items_named reads {form}", isinstance(got, list) and [t.get("gid") for t in got] == ["g7"], got)

        # ---- 2. the audit
        for form in (WORD, OWN, NR.shown("g7")):
            check(f"2 {tag}: the overview links a findings-log id {form} to the item page", AO.item_path(form) == "7", AO.item_path(form))
        check(f"2 {tag}: a bare #5 is no findings-log id (no item page, as before the board had names)", AO.item_path("#5") is None, AO.item_path("#5"))
        items = {"g6": {"id": "6", "status": "open"}, "g7": {"id": "7", "status": "open"}}
        bs = WL.by_shown_of({g: it["status"] for g, it in items.items()})
        for form in (WORD, OWN):
            step = f"home-agent: wait for {form} to land"
            refs = WLP.waits_on(step)
            raw = {"g6": ("open", (), tuple(refs)), "g7": ("open", (), ())}
            check(f"2 {tag}: the wait-loop walk links a step waiting on {form} to g7", WLP.links(raw, bs) == {("g6", "g7"): WLP.WORDS}, (refs, WLP.links(raw, bs)))
            idx = audit_index(items)
            ctx = WE.Ctx("g6", WE.Facts(), lambda r: idx.get(r, "") if (items.get(idx.get(r, "")) or {}).get("status") == "open" else "", frozenset(), {}, lambda: frozenset(), lambda _p: False)
            gap = attempt(WE.line_gaps, 1, step, True, ctx)
            ok = hasattr(gap, "evidence")
            check(f"2 {tag}: the wait-end rule reads a wait on {form} as a wait on the open g7", ok and gap.plan.get("ids") == ["g7"], gap)
            check(f"2 {tag}: …and its evidence names the item as the board shows it ({pre}#7)", ok and f"waits for {pre}#7 and" in gap.evidence and f"when {pre}#7 closes" in gap.evidence, getattr(gap, "evidence", gap))
        roles = {"home-agent": {"role": "background"}, "alpha-main": {"role": "front"}, "alpha-builder": {"role": "background"}}
        env = AR.Env(roles=roles, fallback=lambda p: "alpha-main", builder=lambda p: "alpha-builder", page_of=lambda p: ("", None), deliver=lambda *a, **k: (True, "[200] ok"), sessions=lambda: None,
                     pages=lambda run, deadline: {"enabled": False, "mode": "", "counts": {}})
        for form in (WORD, OWN):
            six = stored(6, f"home-agent: wait for {form} to land")
            full = {"g6": dict(six), "g7": json.loads((T / "store/g/7.json").read_text())}
            fs = attempt(AC.filing_findings, full, {}, now, env)
            fs = fs[0] if isinstance(fs, tuple) else fs
            we = [f for f in fs if isinstance(f, dict) and f.get("category") == "wait-end"] if isinstance(fs, list) else fs
            check(f"2 {tag}: the filing pass finds the wait on {form} (a wait-end finding on {pre}#6 that names {pre}#7)", isinstance(we, list) and len(we) == 1 and we[0]["id"] == f"{pre}#6" and f"{pre}#7" in we[0]["detail"], we)
        (T / "store/g/6.json").unlink()
        old = {"id": f"{BW}#7", "category": "board checks", "detail": "arbitrary-hold: x"}
        check(f"2 {tag}: a finding stored before the board had its name is the same finding (finding_key)", AR.finding_key(old) == AR.finding_key({**old, "id": NR.shown("g7")}), (AR.finding_key(old), AR.finding_key({**old, "id": NR.shown("g7")})))
        rec = {"findings": [{**old, "sent": now - H, "sending_from": now - H, "run_started": now - H}]}
        check(f"2 {tag}: …so its send stamp holds (merged_sent)", AR.finding_key({**old, "id": NR.shown("g7")}) in AR.merged_sent(rec), list(AR.merged_sent(rec)))
        entry = {"verdict": "no", "check": "x", "write": now}
        keep, _again = AR.carried({f"{BW}#7": entry}, {"g7": {"status": "open", "metadata": {}}}, set(), audit_index({"g7": 1}))
        check(f"2 {tag}: a verdict stored as {BW}#7 before the name holds, under {pre}#7 (carried)", keep == {f"{pre}#7": entry}, keep)
        keep, _again = AR.carried({f"{BW}#7": entry}, {"g7": {"status": "open", "metadata": {}}}, {NR.shown("g7")}, audit_index({"g7": 1}))
        check(f"2 {tag}: …and is not carried past a new verdict on {pre}#7 (carried)", keep == {}, keep)

        # ---- 3. the readers of an id typed in
        kinds = {f: CL.kind_of(f"Refused: {f} is closed, reopen it before you write 12 lines") for f in (WORD, OWN)}
        check(f"3 {tag}: call_log counts a refusal naming either form under one kind", len(set(kinds.values())) == 1 and "ID" in next(iter(kinds.values())), kinds)
        for form in (WORD, OWN, BARE, "7", "g7"):
            check(f"3 {tag}: rebullet_descriptions --only reads {form}", attempt(RB.parse_ids, form) == ["g7"], attempt(RB.parse_ids, form))
        for form in (WORD, OWN, BARE, "7", "g7"):
            check(f"3 {tag}: refusal_report keys {form} as the item", RR._item_key(form) == "g7", RR._item_key(form))
        for form in (WORD, OWN, BARE, "7"):
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(io.StringIO()):
                rc = attempt(CW.main, ["--b-item", form, "--item", form])
            check(f"3 {tag}: cap_words --b-item {form} reads the item and names it {pre}#7", buf.getvalue().startswith(f"{pre}#7 · "), (rc, buf.getvalue()[:200]))
        for form in (WORD, OWN, BARE, "7"):
            check(f"3 {tag}: _norm_id reads {form}", attempt(IDS._norm_id, form, True) == "g7", attempt(IDS._norm_id, form, True))

        # ---- 4. the readers of a server text
        for form in (WORD, OWN):
            kind, its = SN.classify(f"[stackshot] {form} is yours now: its wait ended")
            check(f"4 {tag}: stale_notice reads the item a queued notice names as {form}", kind == "wake" and len(its) == 1 and (SN._item(its[0]) or {}).get("id") == "7", (kind, its))
            check(f"4 {tag}: subagent_tie ties a subagent whose description names {form}", STIE.tied_to({"description": f"fix the parser for {form}"}, {"g7": (NR.shown("g7"), ())}) == {"g7"})
            check(f"4 {tag}: telling's mention matcher reads {form}", bool(TELL._mentions_ref("g7").search(f"closed, see {form} for the rest")))
            check(f"4 {tag}: …and not a longer number", not TELL._mentions_ref("g7").search(f"see {form}0"))
        check(f"4 {tag}: another board's name is no mention of the item", not TELL._mentions_ref("g7").search("see other#7"))
        if not nm:
            check("4 no name: zebra#7 is no item of a board with no name", G.norm("zebra#7") == "" and AO.item_path("zebra#7") is None and attempt(RB.parse_ids, "zebra#7") != ["g7"] and RR._item_key("zebra#7") != "g7")

        # ---- 6. more readers of a text that names an item
        batch = (f"[stackshot message] the audit\nThe run of today.\n{OWN} · board checks · the next line is stale · write the next step\n  and the rest of it\n"
                 f"- {pre}#9 · board checks · no mover · name one\n— Relayed by the server")
        p = attempt(RT.audit_parse, batch)
        toks = [t for t, _ls in p["findings"]] if isinstance(p, dict) else p
        check(f"6 {tag}: the router reads the audit batch lines opening with {OWN} and - {pre}#9 as findings of those items", toks == [OWN, f"{pre}#9"], toks)
        cut = attempt(RT.audit_text, batch, [OWN], False)
        check(f"6 {tag}: …and the cut for {OWN} keeps its own lines and not the other item's", isinstance(cut, str) and "the next line is stale" in cut and "the rest of it" in cut and "no mover" not in cut, cut)
        rel = lambda title: {"id": "n1", "kind": "message", "who": "release (a script on box1)", "ts": now,
                             "text": f"[release] PR #12 merged and deployed through GitHub's merge queue — {title} — main at abcdef1; changed: nothing · log /logs/release.log"}
        check(f"6 {tag}: the merge-queue release rule takes a green release line", attempt(RT.mq_release, rel("fix the parser"), cx, root) is True, attempt(RT.mq_release, rel("fix the parser"), cx, root))
        check(f"6 {tag}: …and not one whose title names the item as {pre} 7", attempt(RT.mq_release, rel(f"fix the parser for {pre} 7"), cx, root) is False)
        for text in (f"{OWN} FYI the build is live", f"Done. {OWN} FYI the build is live"):
            notes = attempt(MSG._own_no_actions, text)
            check(f"6 {tag}: an FYI after the lead id {OWN} is the sender's own note ({text!r})", isinstance(notes, list) and len(notes) == 1, notes)
        gone = attempt(REB.lost, f"- Fix the parser, as {OWN} asks", "- Fix the parser")
        check(f"6 {tag}: the rebullet check names {OWN} as an id the rewrite lost", isinstance(gone, list) and f"id {OWN} as written" in gone, gone)
        why = attempt(REB.shape, "- Fix the parser", f"- Fix the parser, as {OWN} asks")
        check(f"6 {tag}: …and refuses a rewrite that adds {OWN}", isinstance(why, str) and why.startswith(f"an id was added or its form changed ({OWN})"), why)
        check(f"6 {tag}: two English words and {OWN} are no English line (the id is no word)", FG.english_line(f"see {OWN} now") is False)
        check(f"6 {tag}: the wait-end rule reads no pull request in a wait on {OWN}", attempt(WE.pr_refs, f"wait for {OWN} to land") == [], attempt(WE.pr_refs, f"wait for {OWN} to land"))
        for q in (WORD, OWN, "g7"):
            check(f"6 {tag}: the search finds g7 by {q} (no edit to the item since the board got this name)", search_finds(q) == ["g7"], search_finds(q))
        if not nm:
            row = SRCH._con().execute("select title from doc where kind='item' and key='g7'").fetchone()
            check("6 no name: the search indexes g7's id as before the board had names, the numbered form then g7", row == (f"[alpha] item 7 {BW}#7 g7",), row)

# ---- 5. the registry: no new key built from the id as shown
PRODUCERS = {"shown", "shown_of", "shown_full", "rid", "rid_full", "_bid", "shown_id", "item_shown"}
WRAPS = {"id_forms", "forms_rx", "index_by_forms", "as_shown"}        # a producer's result inside one of these is every form, or the form of now
KEY_CALLS = {"get", "setdefault", "pop", "add", "discard", "remove", "index", "count", "startswith", "endswith", "escape", "compile", "search", "match", "fullmatch", "findall", "finditer"}
SKIP_FILES = {"stackshot/version.py"}                                  # its shown() is the version's text, no item id
ALLOWED = {
    ("stackshot/model/model_guards.py", "add"): "the ref is written with id_prefix(), the word every lookup's keys carry (id_forms of shown); only repeats are compared",
    ("stackshot/waits/wait_end.py", "_item_refs"): "the refs are written with id_prefix() and looked up in an index keyed by every form (index_by_forms / by_shown_of)",
    ("stackshot/waits/wait_loop.py", "waits_on"): "the refs are written with id_prefix() and looked up in an index keyed by every form (by_shown_of)",
    ("stackshot/tools/migrate_model.py", "main"): "one run's own maps: every key and every lookup is made by the same shown() in the same run",
    ("stackshot/tools/migrate_model.py", "<lambda>"): "the same run's sets, as main",
    ("stackshot/web/render.py", "shown"): "the board's display cut of the board word (#7): text, no lookup",
    ("stackshot/web/ui/render_state.py", "shown"): "the board's display cut of the board word (#7): text, no lookup",
    ("stackshot/projects/pages.py", "_debt_item"): "the reminder's text: the board word is swapped for the board's own name where this machine knows it only from its address, no lookup",
    ("stackshot/web/plan_steps.py", "refs"): "the ids a step line names, written as shown() writes them and handed to ghsync.norm (render.plan_state), which reads either word",
    ("stackshot/audit/audit_run.py", "suspects"): "goal_seen and page_seen are re-keyed to the id as shown now when they are read (_run, ghsync.as_shown)",
}

def _fname(call):
    f = call.func
    return f.attr if isinstance(f, ast.Attribute) else f.id if isinstance(f, ast.Name) else ""

def _key_pos(node):
    """Where a value lands, if that is a key position: the position's name, else ''."""
    p = getattr(node, "_p", None)
    if isinstance(p, (ast.IfExp, ast.BoolOp, ast.Starred, ast.List, ast.Tuple)):
        return _key_pos(p)
    if isinstance(p, ast.Dict) and node in p.keys: return "dict key"
    if isinstance(p, ast.DictComp) and node is p.key: return "dict-comprehension key"
    if isinstance(p, (ast.Set, ast.SetComp)): return "set member"
    if isinstance(p, ast.Subscript) and node is p.slice: return "subscript"
    if isinstance(p, ast.Compare): return "compared"
    if isinstance(p, ast.Call) and node is not p.func and _fname(p) in KEY_CALLS: return f"{_fname(p)}() argument"
    if isinstance(p, ast.Attribute) and isinstance(getattr(p, "_p", None), ast.Call) and p._p.func is p and p.attr in KEY_CALLS: return f".{p.attr}() on it"
    return ""

def _fn_of(node):
    p = getattr(node, "_p", None)
    while p is not None and not isinstance(p, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)):
        p = getattr(p, "_p", None)
    return p

def _prefix_fstring(node):
    """An f-string that writes id_prefix() before a #: an id as shown, built by hand."""
    if not isinstance(node, ast.JoinedStr): return False
    vs = node.values
    return any(isinstance(v, ast.FormattedValue) and isinstance(v.value, ast.Call) and _fname(v.value) == "id_prefix" and i + 1 < len(vs) and isinstance(vs[i + 1], ast.Constant) and str(vs[i + 1].value).startswith("#")
               for i, v in enumerate(vs))

def key_uses(root):
    out = []
    for path in sorted(pathlib.Path(root, "stackshot").rglob("*.py")):
        rel = str(path.relative_to(root))
        if rel in SKIP_FILES: continue
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            for ch in ast.iter_child_nodes(node): ch._p = node
        made = {fn.name for fn in ast.walk(tree) if isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)) and any(isinstance(r, ast.Return) and _prefix_fstring(r.value) for r in ast.walk(fn))}
        prods = PRODUCERS | made
        sites = [n for n in ast.walk(tree) if (isinstance(n, ast.Call) and _fname(n) in prods and len(n.args) <= 1 and not (isinstance(n.func, ast.Attribute) and _fname(n) == "shown" and isinstance(n.func.value, ast.Name) and n.func.value.id == "_ml"))
                 or _prefix_fstring(n)]
        for n in sites:
            fn = _fn_of(n)
            where = getattr(fn, "name", "<lambda>" if isinstance(fn, ast.Lambda) else "<module>")
            pos = _key_pos(n)
            p = getattr(n, "_p", None)
            if not pos and isinstance(p, (ast.Assign, ast.AnnAssign, ast.NamedExpr)) and fn is not None:
                tgt = p.targets[0] if isinstance(p, ast.Assign) else p.target
                if isinstance(tgt, ast.Name):
                    for u in ast.walk(fn):
                        if isinstance(u, ast.Name) and u.id == tgt.id and isinstance(u.ctx, ast.Load) and _key_pos(u):
                            pos = f"through {tgt.id}: {_key_pos(u)}"; break
            if pos and (rel, where) in ALLOWED:
                ALLOWED_HIT.add((rel, where))
            elif pos:
                out.append(f"{rel}:{n.lineno} in {where}: {_fname(n) if isinstance(n, ast.Call) else 'f-string of id_prefix()'} → {pos}")
    return out

ALLOWED_HIT = set()
found = key_uses(STACK)
check("5 every ALLOWED entry is still a key use (a stale entry is taken out)", ALLOWED_HIT == set(ALLOWED), sorted(set(ALLOWED) - ALLOWED_HIT))
check("5 no key, lookup or matcher is built from the id as shown alone (wrap it in ghsync.id_forms / forms_rx / index_by_forms / as_shown, or list it in ALLOWED with why it holds)", not found, len(found))
for f in found: print(f"  {f}")
check("5 ALLOWED says why for every entry", all(len(why) > 20 for why in ALLOWED.values()))

# ---- 7. a rename: the board named zebra, then yak
with named("zebra"):
    zkey = NR.shown("g7")                                                     # zebra#7: how an audit record of that time keys the item
    search_finds(zkey)                                                        # the index as the board left it under zebra
with named("yak"):
    old = {"id": zkey, "category": "board checks", "detail": "arbitrary-hold: x"}
    now_f = {**old, "id": NR.shown("g7")}
    check("7 rename: the board writes g7 as yak#7", now_f["id"] == "yak#7", now_f["id"])
    check("7 rename: a finding stored as zebra#7 is the same finding as on yak#7 (finding_key)", AR.finding_key(old) == AR.finding_key(now_f), (AR.finding_key(old), AR.finding_key(now_f)))
    rec = {"findings": [{**old, "sent": now - H, "sending_from": now - H, "run_started": now - H}]}
    check("7 rename: …so its send stamp holds (merged_sent)", AR.finding_key(now_f) in AR.merged_sent(rec), list(AR.merged_sent(rec)))
    entry = {"verdict": "no", "check": "x", "write": now}
    keep, _again = AR.carried({zkey: entry}, {"g7": {"status": "open", "metadata": {}}}, set(), audit_index({"g7": 1}))
    check("7 rename: a verdict stored as zebra#7 holds under yak#7 (carried)", keep == {"yak#7": entry}, keep)
    check("7 rename: a temporary id and a pull request's key stay as written (as_shown)", G.as_shown(TMP_ID) == TMP_ID and G.as_shown("owner/repo#12") == "owner/repo#12",
          (G.as_shown(TMP_ID), G.as_shown("owner/repo#12")))
    check("7 rename: the search finds g7 by yak#7 with no edit to the item since the rename", search_finds("yak#7") == ["g7"], search_finds("yak#7"))
SRCH.reset()

# ---- 8. the census: every hand-written id pattern of stackshot/ is listed with the reason it reads every name the grammar allows
ID_SHAPE = re.compile(r"(?:#|\[#-\])\??(?:\\s\*)?\(?(?:\?:)?(?:\\d|\[0-9\]|\[1-9\])"      # a # (or [#-]) before a digit class: #\d, #(\d, #?\d, #[1-9], #\s*\d …
                      r"|#\(\[a-z\]\?\)\(\[1-9\]"                                                                      # a store letter before the digits: #([a-z]?)([1-9]\d*)
                      r"|(?:\]|\\w)(?:[*+]|\{\d*,?\d*\})(?:\)[*+?]?)*#")                     # a repeated class or \w right before a #: the name part of an id written by hand (a lookbehind's [\w#-] is none)
PR = "a pull request's or an issue's number (PR #12, owner/repo#12, the #12 of a merge line), no item id"
WORDS = "built on ghsync.NamedRx <B> or id_word(): the board word and this board's own name, escaped, so every name the grammar allows"
NORM = f"writes {BW}#N for ghsync.norm / model.ids._norm_id, which read {BW}#N on every board, or for an index keyed by every id_forms form"
TMP = "a temporary id, board-tmp-<machine>#N: the machine name's grammar (ghsync._MACHINE_RX), no board name"
GRAMMAR = "its name part is core/board_names.NAME, the grammar every board name passes"
CENSUS = {
    **{("stackshot/" + f, o): PR for f, o in (
        ("anchors/merge_log.py", "_ANCHOR"), ("audit/audit_checks.py", "_PR_REF_RX"), ("audit/busy_hold.py", "_OTHER_PR"), ("audit/busy_hold.py", "_PR_NUM"), ("core/release_stage.py", "_LINES"),
        ("model/last_activity.py", "_PR_NUMBER"), ("model/merge_tie.py", "BARE"), ("model/model_guards.py", "_PRECISE"), ("model/next_rules.py", "RX_PAST"), ("model/recheck_lines.py", "names_pr"), ("model/next_rules.py", "RX_STATUS"),
        ("model/step_proof.py", "_REF"), ("router/router.py", "_MQ_LINE"), ("service/green_tick.py", "WAITS_FOR_PR"), ("service/pr_anchor_auto.py", "_SHORT"), ("service/proofs.py", "proof_ref"), ("service/released.py", "sweep_released"),
        ("service/released_live.py", "RELEASED_MERGE"), ("waits/event_waits.py", "_PR"), ("waits/wait_end.py", "_BARE_PR"), ("waits/wait_end.py", "_DELIVERY_WHOLE"), ("waits/wait_end.py", "_PURE_WAIT"),
        ("waits/wait_end.py", "_REPO_REF"), ("waits/wait_end.py", "_delivery_gap"), ("web/ui/releasing.py", "_OTHER_PR"), ("web/ui/releasing.py", "_PR_NUM"))},
    **{("stackshot/" + f, o): WORDS for f, o in (
        ("audit/send_recheck.py", "_BOARD_RX"), ("audit/folded_open.py", "_REF"), ("core/call_log.py", "kind_of"), ("fleet/client.py", "_ITEM_FORM"), ("fleet/stale_notice.py", "_ITEM"), ("github/ghsync.py", "_BOARD_ID"),
        ("audit/stale_waits.py", "_BOARD_RX"), ("model/ask_leaves.py", "_CITE_RX"), ("model/ask_leaves.py", "_REF"), ("model/brief_text.py", "_ID"), ("model/ids.py", "_ID_FORM"), ("model/model_guards.py", "_BOARD_REF_RX"),
        ("model/model_guards.py", "_DATE"), ("projects/pages.py", "_item_ref"), ("projects/pages.py", "_reply_id"), ("router/router.py", "_MQ_BOARD"),
        ("tools/board_report.py", "_REF_RX"), ("tools/cap_words.py", "main"), ("tools/cap_words.py", "pairs"), ("tools/rebullet_descriptions.py", "parse_ids"),
        ("tools/refusal_report.py", "_item_key"), ("waits/reports.py", "_IDS"), ("waits/wait_end.py", "_ITEM_WORD"), ("web/plan_steps.py", "_REF"), ("web/middleware.py", "_ID_LIKE"), ("web/middleware.py", "_LINK_RX"),
        ("web/middleware.py", "_unlink_ids"), ("web/render.py", "_BOARD_MENTION"), ("web/tools/get.py", "_BOARD_REF_RX"), ("web/ui/render_parts.py", "_BOARD_MENTION"))},
    **{("stackshot/" + f, o): NORM for f, o in (
        ("fleet/client.py", "_select_board"), ("model/ids.py", "_item_gid"), ("model/ids.py", "_norm_id"), ("projects/pages.py", "_other_item_facts"), ("projects/pages.py", "tid_of"),
        ("service/agent_names.py", "_item_refs"), ("service/asks.py", "_ask_lookup"),
        ("health/parked.py", "_TOKEN"), ("service/update_waits.py", "_wait_refs"),
        ("web/client_answer.py", "_answered"), ("web/client_item.py", "payload"), ("web/tools/get.py", "_next_names_lines"))},
    **{("stackshot/" + f, o): GRAMMAR for f, o in (
        ("model/field_gates.py", "_NOT_WORDS"), ("model/migration.py", "resolve"), ("model/rebullet.py", "_ID_RX"), ("router/router.py", "_FINDING"), ("router/router.py", "_TOKEN"), ("service/request_item.py", "_LEAD_ID"))},
    ("stackshot/projects/pages.py", "_ITEM_TOKEN_TMP"): TMP,
    ("stackshot/service/telling.py", "_NAMED_ID"): "takes a <word>#N token out of a line to see whether anything but a pointer is left (_pointer_line); a name with a dot or a slash is cut short, a word of it stays and the line tells, the safe side",
    ("stackshot/service/translate.py", "_PROTECT"): "keeps <anything>#N untranslated: its name part (letters, digits, _ . -, or owner/repo, or none) takes every name board_names.NAME allows, other boards' and repositories' too",
    ("stackshot/service/translate.py", "_THING_ID"): "matched whole against a marked token, to tell the model it is a thing: its name part (letters, digits, _ . -, or owner/repo, or none) takes every name board_names.NAME allows, a temporary id's, other boards' and repositories' too",
    ("stackshot/anchors/merge_log.py", "BOARD_REF"): "the fallback when model/ids.py cannot be imported (refs): the board word alone, the form refs stores every id in",
    ("stackshot/anchors/merge_log.py", "refs"): f"stores <this board's name>#N as {BW}#N, so a later rename does not strand the ref; read back through ghsync.norm",
    ("stackshot/audit/audit_overview.py", "SHOWN"): "matched whole; item_path compares the word before the # with id_names() and the temporary prefix",
    ("stackshot/model/ids.py", "_GID"): "a store id (g7, g#7): one letter, no board name",
    ("stackshot/web/ui/fragment.py", "_BY_HASH"): "the # of a CSS id selector in a page script's text (document.querySelector('#rn-body')), no item id",
    ("stackshot/model/decision_gates.py", "_MANY_DECISIONS_RX"): "a numbered choice (choice #2), no item id",
    ("stackshot/model/decision_gates.py", "_MOCKUP_WORD_RX"): "a design named by its number (canvas 296, mockup #12), no item id",
    ("stackshot/projects/pages.py", "item_key"): "[a-z]#?\\d+ is a store id (s#5); the rest is built on id_word()",
    ("stackshot/projects/pages.py", "_item_token"): "[A-Za-z]#?\\d+ is a store id; the rest is built on id_word(), and verdict_targets matches a token whole, so <name>#N is never cut at a store id",
    ("stackshot/router/router_live.py", "_ITEM_BARE"): f"a bare #N read as {BW}#N for the index (every id_forms form); its lookbehind holds \\w and -, so <name>#N is never read as #N",
}

def _owner(node):
    p = getattr(node, "_p", None)
    while p is not None:
        if isinstance(p, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)): return p.name
        if isinstance(p, (ast.Assign, ast.AnnAssign)) and isinstance(getattr(p, "_p", None), ast.Module):
            t = p.targets[0] if isinstance(p, ast.Assign) else p.target
            return t.id if isinstance(t, ast.Name) else "<module>"
        p = getattr(p, "_p", None)
    return "<module>"

def _board_builder(node):
    """f"board#{n}" or "board#" + n: an id written with the board word by hand."""
    if isinstance(node, ast.JoinedStr):
        vs = node.values
        return any(isinstance(v, ast.Constant) and str(v.value).endswith(BW + "#") and i + 1 < len(vs) and isinstance(vs[i + 1], ast.FormattedValue) for i, v in enumerate(vs))
    return isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add) and isinstance(node.left, ast.Constant) and str(node.left.value).endswith(BW + "#")

def census(root):
    """{(file, owner): [line, …]} of every string literal of stackshot/ (no docstring) that holds an id pattern written by hand, and every board# builder."""
    out = {}
    for path in sorted(pathlib.Path(root, "stackshot").rglob("*.py")):
        rel = str(path.relative_to(root)); tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            for ch in ast.iter_child_nodes(node): ch._p = node
        for n in ast.walk(tree):
            p = getattr(n, "_p", None)
            doc = isinstance(p, ast.Expr) or (isinstance(p, ast.JoinedStr) and isinstance(getattr(p, "_p", None), ast.Expr))
            if (isinstance(n, ast.Constant) and isinstance(n.value, str) and not doc and ID_SHAPE.search(n.value)) or _board_builder(n):
                out.setdefault((rel, _owner(n)), []).append(n.lineno)
    return out

seen = census(STACK)
new = sorted(k for k in seen if k not in CENSUS)
check("8 every hand-written id pattern of stackshot/ is in CENSUS with its reason (build a new one on board_names.NAME or ghsync.id_word, or list it with why it reads every name)", not new,
      [f"{f}:{seen[(f, o)][0]} in {o}" for f, o in new])
check("8 every CENSUS entry is still in the tree (a stale entry is taken out)", not set(CENSUS) - set(seen), sorted(set(CENSUS) - set(seen)))
check("8 the census sees what it is for: a name class before a # and a #\\d in a literal, not the name grammar itself or a lookbehind's class",
      all(ID_SHAPE.search(x) for x in (r"[a-z][a-z-]*#", r"x#(\d+)", r"#([a-z]?)([1-9]\d*)", r"\w+#\d", r"[A-Za-z]\w*(?:-[A-Za-z]\w*)*#")) and not any(ID_SHAPE.search(x) for x in (BN.SLUG.pattern, r"(?<![\w#/-])", r"[\w#-]{2,80}")))

# ---- 9. every module-level regex of stackshot/ that holds a # reads <name>#7 as it reads the board word's #7, for every name of NAMES
import importlib, pkgutil, stackshot
DIFFERS = {   # a regex that reads the two differently, and why that is no misreading
    "stackshot.fleet.client._ITEM_FORM": "captures the word before the # as the board it names, and `board` or this board's name decide which board the call goes to: the groups differ, no id is misread",
    "stackshot.projects.pages._QUALIFIED": "captures the word before the # as the board it names, which debt_ref compares with this board's names: the groups differ, no id is misread",
    "stackshot.anchors.merge_log.BOARD_REF": "the fallback when model/ids.py cannot be imported (refs): the board word alone",
    "stackshot.audit.audit_overview.SHOWN": "its group is the word before the #, which item_path compares with id_names()",
    "stackshot.projects.projects._YAML_NOT_A_STRING": "a YAML scalar's shape: a digit of a name is a digit there, no id is read",
    "stackshot.service.canvas_page._COLOR_TOKEN": "a CSS colour or a word: a name is a word there, no id is read",
    "stackshot.model.step_commands._VALUE_LIKE_RX": "tells a token he is to paste (an id, a key) from a plain word: a # in it is a character of the token, no id or board word is read",
    "stackshot.model.bare_board_id.RX": "finds the old single-board form only (the word `board` before the #): a board name before the # is the form it asks for, so it is meant to match none",
    "stackshot.waits.event_waits._PR": "matched whole against a wait_event argument (owner/repo#n or #n), never searched in a text",
    "stackshot.service.agent_names._LINE_LEAD": "its # is a markdown heading mark; it is only matched whole against the text before an id and can match nothing, so a search counts positions, which follow the name's length: no id is read",
}
mods = []
for mi in pkgutil.walk_packages(stackshot.__path__, "stackshot."):
    if mi.name.endswith("__main__"): continue
    try: mods.append(importlib.import_module(mi.name))
    except ImportError: pass                                                  # a module whose optional dependency this environment lacks
rxs = [(f"{m.__name__}.{k}", v) for m in mods for k, v in list(vars(m).items())
       if isinstance(v, (re.Pattern, G.NamedRx)) and isinstance(getattr(v, "template", None) or v.pattern, str) and "#" in (v.template if isinstance(v, G.NamedRx) else v.pattern)]
check("9 the walk reads the package's regexes (at least the ones it is for)", len(rxs) > 40 and "stackshot.router.router._TOKEN" in dict(rxs), len(rxs))
TEXTS = ("{ID}", "see {ID} now", "{ID} · board checks · x · y", "- {ID} · c · e", "(waits for {ID})", "{ID}, {ID}.", "wait for {ID} to land", "[{ID}](/items/7)",
         "`{ID}`", "{ID}: done", "after {ID} closes", "Refused: {ID} is closed", "[stackshot] {ID} is yours now", "fix the parser for {ID}", "#7 and {ID}", "PR #12 then {ID}")
def _reads(rx, s):
    try: return [tuple(x or "" for x in (m.group(0), *m.groups())) for m in rx.finditer(s)]
    except Exception as e: return [("raised", e.__class__.__name__)]  # noqa: BLE001
differ = {}
for nm in NAMES:
    with named(nm):
        back = re.compile(rf"(?<![a-z0-9-]){re.escape(nm)}(?=#)")
        for key, rx in rxs:
            for t in TEXTS:
                a = _reads(rx, t.replace("{ID}", f"{BW}#7"))
                b = [tuple(back.sub(BW, x) for x in r) for r in _reads(rx, t.replace("{ID}", f"{nm}#7"))]
                if a != b:
                    differ.setdefault(key, f"{nm}: {t!r} reads {a[:2]} for the board word, {b[:2]} for the name")
check("9 every regex that holds a # reads <name>#7 as it reads the board word's #7 (build its name part on board_names.NAME or ghsync.id_word, or list it in DIFFERS with why)",
      not set(differ) - set(DIFFERS), {k: v for k, v in differ.items() if k not in DIFFERS})
check("9 every DIFFERS entry still reads the two differently (a stale entry is taken out)", not set(DIFFERS) - set(differ), sorted(set(DIFFERS) - set(differ)))

if fails: print(f"{len(fails)} of {len(ran)} checks failed"); sys.exit(1)
print(f"ok: id_named_roundtrip, {len(ran)} checks"); sys.exit(0)
