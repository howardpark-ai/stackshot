"""Scenario test for the readers of the store (the test-item fence): stackshot/ read with the ast module, nothing imported, no server, no network.

A test item (create's test=true, model/test_item.py) is on no list, count, sheet, brief or search a person or a session's brief shows. That holds because
those readers read the store through ONE accessor that leaves test items out: core/store.py `items()` (and service/store.py `_items()`, the same with each item
read through as `_load` reads it), and the board's `rows` (web/render.py, web/ui/render.py `Board.__init__`), which hold no test item. A read by id
(`_load`, `item()`, `all_rows`) still finds one.

This suite finds every other way to read many items at once and fails on one that ALLOWED does not name, so a new list or count cannot read the store raw
by mistake. What it counts as a raw read, by the call's name as written (an attribute or a bare name, the import alias resolved for the anchors registry):
  * `_item_files()`, `load_all()`, `load_dir()`, `items_read()`: the store's file lists and the loaders that read every file;
  * `anchors.items()` (stackshot.anchors.anchors, no argument): the registry's own read of every item;
  * `items(..., include_test=...)` or `_items(..., include_test=...)`: the accessor with the fence opened;
  * `glob`, `iglob`, `listdir`, `iterdir`, `scandir`, `rglob`, `walk` whose call text names the store (STORE, store, _store(), data_dir, sd);
  * a read of `.all_rows` (the board's rows with the test items, for reads by id).
ALLOWED maps "module:function" (a method as Class.method, a nested function as outer.inner) or a whole module or package ("stackshot.tools") to the reason the
read may see test items. An entry that names no raw read any more fails too, so the list only shrinks.

    tests/run-suite test_item_readers        → exit 0 / 1"""
import ast, os, pathlib, re, sys
SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
fails = []; ran = []
def check(name, ok, detail=""):
    ran.append(name)
    if not ok: fails.append(name); print(f"FAIL {name}\n     {str(detail)[:1500]}")

RAW_FUNCS = {"_item_files", "load_all", "load_dir", "items_read"}
ANCHORS = "stackshot.anchors.anchors"
LISTERS = {"glob", "iglob", "listdir", "iterdir", "scandir", "rglob", "walk"}
STOREISH = re.compile(r"\bSTORE\b|\bstore\b|_store\(\)|data_dir|\bsd\b")

BY_ID = "a read by id or by a key the caller names (an item it was given, a marker it filed), not a list: a test item stays readable by id"
AGENT = ("an agent-side pass: it turns items and tells their sessions, and puts nothing on a person's list; a test item asks nothing of a person "
         "(model/test_item.asks_a_person, refused at create and update), so what the pass sends about one goes to a session")
REPAIR = "a repair or migration of stored files: it must reach every item, a test item too, and shows nothing"
ALLOWED = {
    # the accessor and the store's own file list
    "stackshot.core.store:_item_files": "the store's file list itself, which `items()` reads",
    "stackshot.core.store:items": "the accessor: it leaves a test item out unless include_test=True",
    "stackshot.core.store:_next_id": "the next free id: a test item's id is taken too",
    "stackshot.service.store:_items": "the service accessor: passes include_test through to core `items()`",
    # the board: rows (lists, counts, notices) and all_rows (reads by id)
    "stackshot.web.render:Board.__init__": "the text board's loader: it splits the store into rows (no test item) and all_rows",
    "stackshot.web.render:Board._mention_rx": "the item-id link map: an id written in a line links whatever item it names (a read by id)",
    "stackshot.web.ui.render:Board.__init__": "the board's loader: it splits the store into rows (no test item: every list, count, search and notice) and all_rows",
    "stackshot.web.ui.render:Board.item": "the item page: a read by id",
    "stackshot.web.ui.render:Board.item_open": "is this id open (an after link, a release): a read by id",
    "stackshot.web.ui.render:Board._mention_rx": "the item-id link map: an id written in a line links whatever item it names (a read by id)",
    # the audit: its board read drops test items itself
    "stackshot.audit.audit_run:_run": "reads load_all through _without_test: a test item is audited for nothing and counted in no total",
    "stackshot.audit.audit_run:filing_pass": "reads load_all through _without_test",
    "stackshot.audit.audit_run:dates_pass": "reads load_all through _without_test",
    "stackshot.audit.wait_loops:loop_pass": "the ring walk of after links: it tells the ring's movers (sessions for a test item) and must see every link of the ring",
    # the anchors registry and the router
    "stackshot.anchors.anchors:items": "the anchors registry's read of the items scoped to an anchor (routing, not a list)",
    "stackshot.anchors.anchors:items_read": "the anchors registry's file read under anchors.items",
    "stackshot.anchors.anchors:migrate": REPAIR,
    "stackshot.anchors.anchor_sweep:_store_has_items": "is the store empty at all (a guard against sweeping a store that is not there): a count of files, shown nowhere",
    "stackshot.anchors.anchor_sweep:_waiters.read": "the sweep's read of the items waiting on an anchor, to keep the anchors they need: shows nothing",
    "stackshot.router.router:Context.__init__": "the router's map of items by anchor: it routes a notice to the item's session",
    "stackshot.projects.rename_page:main": "a page rename moves every item filed under it, a test item too: " + REPAIR,
    "stackshot.web.tools.anchors:_anchors": "scoping an anchor to the items the call names: a read by id (it checks they exist and are open)",
    # fleet and GitHub
    "stackshot.fleet.session_ids:_items": "the session-id repair: " + REPAIR,
    "stackshot.github.ghsync:_move.listing": "the move of the store onto GitHub ids: every file must move",
    "stackshot.github.ghsync:open_items": "the mirror's open items: it leaves a test item out itself (a test item has no issue)",
    # service passes
    "stackshot.service.caller_pass:_marked_items": BY_ID,
    "stackshot.service.checks:check_tick": "the done-check pass: a test item's check closes it like any other (a session's item)",
    "stackshot.service.contacts:_contact_fall": REPAIR,
    "stackshot.service.contacts:_contact_follow_rename": REPAIR,
    "stackshot.service.contacts:_contact_backfill": REPAIR,
    "stackshot.service.cue_note:note": "the reply line of a write that lifted a relay or cue wait: it names the mover's other items to the writing session",
    "stackshot.service.event_waits:evwait_report": AGENT,
    "stackshot.service.event_waits:evwait_box_poll": AGENT,
    "stackshot.service.event_waits:_evwait_poll_prs": AGENT,
    "stackshot.service.event_waits:machine_anchor_poll": AGENT,
    "stackshot.service.handoff:handoff_repair": REPAIR,
    "stackshot.service.handoff:handoff_tick": "the hand-off pass: a test item's session is a session like any other (its brief line is read through `items()`)",
    "stackshot.service.item_open:_itemopen_open_items": BY_ID,
    "stackshot.service.item_sync:_itemsync_open_items": BY_ID,
    "stackshot.service.job_alert:_jobalert_items": BY_ID,
    "stackshot.service.job_gap:_jobgap_open_items": BY_ID,
    "stackshot.service.merge_progress:_merge_tied": "the items a merge line is tied to, for the stall ladder of their sessions: " + AGENT,
    "stackshot.service.migrations": REPAIR,
    "stackshot.service.proofs:sweep_proofs": "the step-proof pass: it settles a step whose event happened and tells the mover (a session for a test item)",
    "stackshot.service.recycle:_recycle_wanted_rows": "what a recycle of a machine would serve: the sessions' items that wait for one (a test item's session waits too)",
    "stackshot.service.recycle:_recycled": AGENT,
    "stackshot.service.released:released": "a release settles every open item built for the pull request, a test item too: " + AGENT,
    "stackshot.service.released:sweep_released": "a release settles every open item built for the pull request, a test item too: " + AGENT,
    "stackshot.service.repoint:repoint": "moving a retired session's items to another session: every item must move",
    "stackshot.service.sent_match:_views": "the open send steps the sent-mail match reads, to tick the step a session made: " + AGENT,
    "stackshot.service.stall_tick:_stall_pass": "the stall pass nudges the item's mover, a session for a test item: " + AGENT,
    "stackshot.service.stamp:_phase_sweep": "keeps the stored phase true on every item: a filing save, nothing told",
    "stackshot.service.telling:tell_close_mentions": "a close tells the movers of the items that name it (sessions for a test item): " + AGENT,
    "stackshot.service.terminal_prompt:_terminal_open_items": BY_ID,
    "stackshot.service.wakes:wake_rows": "the wake pass: a wake releases the item to its mover, a session for a test item: " + AGENT,
    "stackshot.service.wakes:release_after": "a close wakes the items that wait after it (sessions for a test item): " + AGENT,
    "stackshot.service.wakes:anchor_pass": AGENT,
    "stackshot.service.watching:watch_pass": "the watchers: a test item has no relay wait and no person to come back to (refused at create and update): " + AGENT,
    "stackshot.service.watching:watch_anchor_notice": AGENT,
    "stackshot.service.watching:watch_refresh_asks": "rewords an open relay question: a test item has none",
    "stackshot.web.wiring:_busy_live": "the busy-hold refusal for one item the call names: " + BY_ID,
    "stackshot.web.wiring:install_late": "the audit ticks' item reads, agent-side: they tell or hand items to sessions",
    # operator scripts, run by hand
    "stackshot.tools": "the operator scripts (tools/), run by hand: reports and repairs over the whole store, no list a person's board shows",
}


def _aliases(tree):
    out = {}
    for n in ast.walk(tree):
        if isinstance(n, ast.Import):
            for a in n.names:
                out[a.asname or a.name.split(".")[0]] = a.name
        elif isinstance(n, ast.ImportFrom) and n.module:
            for a in n.names:
                out[a.asname or a.name] = f"{n.module}.{a.name}"
    return out


def raw_reads(src):
    """[(line, where, kind)] of every raw read in one module's source: where is the dotted function path ("<module>" at top level)."""
    tree = ast.parse(src); al = _aliases(tree); hits = []; stack = []
    class V(ast.NodeVisitor):
        def generic_visit(self, node):
            pushed = isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))
            if pushed: stack.append(node.name)
            where = ".".join(stack) or "<module>"
            if isinstance(node, ast.Call):
                fn = node.func
                nm = fn.attr if isinstance(fn, ast.Attribute) else fn.id if isinstance(fn, ast.Name) else None
                base = fn.value.id if isinstance(fn, ast.Attribute) and isinstance(fn.value, ast.Name) else None
                if nm in RAW_FUNCS:
                    hits.append((node.lineno, where, nm))
                elif nm == "items" and base and al.get(base) == ANCHORS and not node.args:
                    hits.append((node.lineno, where, "anchors.items"))
                elif nm in ("items", "_items") and any(k.arg == "include_test" for k in node.keywords):
                    hits.append((node.lineno, where, "include_test"))
                elif nm in LISTERS and STOREISH.search(ast.get_source_segment(src, node) or ""):
                    hits.append((node.lineno, where, "listing"))
            if isinstance(node, ast.Attribute) and node.attr == "all_rows" and isinstance(node.ctx, ast.Load):
                hits.append((node.lineno, where, "all_rows"))
            super().generic_visit(node)
            if pushed: stack.pop()
    V().visit(tree)
    return hits


def covered(mod, where, allowed):
    """The ALLOWED key that covers a read in `mod` at `where`, or None: the exact "module:function", the module, or a package above it."""
    key = f"{mod}:{where}"
    if key in allowed: return key
    parts = mod.split(".")
    for i in range(len(parts), 0, -1):
        if ".".join(parts[:i]) in allowed: return ".".join(parts[:i])
    return None


def sweep(sources, allowed):
    """sources: {module: source}. → (unlisted reads ["module:where kind @line"], the ALLOWED keys no read uses)"""
    unlisted, used = [], set()
    for mod, src in sorted(sources.items()):
        for ln, where, kind in raw_reads(src):
            k = covered(mod, where, allowed)
            if k is None: unlisted.append(f"{mod}:{where} {kind} @{ln}")
            else: used.add(k)
    return unlisted, sorted(set(allowed) - used)


# ---- 1. the scanner sees each kind of raw read, and not the accessor (synthetic modules, in memory)
SYN = {
    "stackshot.web.fake_list": "from stackshot.core.store import _item_files\ndef lst():\n    return [g for g, p in _item_files()]\n",
    "stackshot.service.fake_count": "from stackshot.audit import audit as _a\nclass C:\n    def n(self):\n        return len(_a.load_all())\n",
    "stackshot.web.fake_glob": "from stackshot.core.store import STORE\ndef files():\n    return list(STORE.glob('*/*.json'))\n",
    "stackshot.web.fake_open": "from stackshot.core import store as _cs\ndef every():\n    return list(_cs.items(include_test=True))\n",
    "stackshot.web.fake_rows": "def show(b):\n    def inner():\n        return b.all_rows\n    return inner()\n",
    "stackshot.web.fake_anchor": "from stackshot.anchors import anchors as _anc\ndef scoped():\n    return _anc.items()\n",
    "stackshot.web.fake_ok": "from stackshot.core import store as _cs\nfrom stackshot.service.store import _items\ndef good(b):\n    return list(_cs.items()), list(_items()), b.rows, {}.items()\n",
}
got = {m: [(w, k) for _ln, w, k in raw_reads(s)] for m, s in SYN.items()}
check("1 the scanner flags `_item_files()`, `load_all()` in a method, a glob of STORE, `items(include_test=True)`, a nested read of `.all_rows` and `anchors.items()`",
      got == {"stackshot.web.fake_list": [("lst", "_item_files")], "stackshot.service.fake_count": [("C.n", "load_all")], "stackshot.web.fake_glob": [("files", "listing")],
              "stackshot.web.fake_open": [("every", "include_test")], "stackshot.web.fake_rows": [("show.inner", "all_rows")],
              "stackshot.web.fake_anchor": [("scoped", "anchors.items")], "stackshot.web.fake_ok": []}, got)
un, stale = sweep(SYN, {"stackshot.web.fake_rows:show.inner": "x", "stackshot.web.gone:f": "y", "stackshot.service": "z"})
check("1 …and the sweep fails a read ALLOWED does not name, passes one it names by function or by package, and reports an entry no read uses",
      sorted(u.split(" ")[0] for u in un) == ["stackshot.web.fake_anchor:scoped", "stackshot.web.fake_glob:files", "stackshot.web.fake_list:lst", "stackshot.web.fake_open:every"]
      and stale == ["stackshot.web.gone:f"], (un, stale))

# ---- 2. the package: every raw read is named in ALLOWED, and every entry still names one
pkg = pathlib.Path(STACK) / "stackshot"
sources = {".".join(p.relative_to(STACK).with_suffix("").parts): p.read_text(encoding="utf-8") for p in sorted(pkg.rglob("*.py"))}
check("2 the package was read", len(sources) > 100 and "stackshot.core.store" in sources, len(sources))
unlisted, stale = sweep(sources, ALLOWED)
check("2 every read of many items outside the accessor (core/store.py `items`, service/store.py `_items`, the board's rows) is named in ALLOWED with its reason: "
      "a list, count, sheet or brief line reads through the accessor so that a test item stays off it", not unlisted, "\n     ".join(unlisted))
check("2 every ALLOWED entry still names a raw read (delete the entry whose read is gone)", not stale, stale)
check("2 every ALLOWED entry gives a reason", all(isinstance(v, str) and len(v) > 20 for v in ALLOWED.values()), [k for k, v in ALLOWED.items() if not (isinstance(v, str) and len(v) > 20)])

# ---- 3. the person-facing readers read through the accessor (each is a migrated reader: a raw read here would put a test item on a person's screen)
FACING = {
    "stackshot.service.client_reads": "the client sheets and checks",
    "stackshot.service.handoff": "handoff_brief (the brief's hand-off lines and counts)",
    "stackshot.web.tools.brief": "the brief tool",
    "stackshot.web.tools.notes": "the guard report and the unexplained-holds report",
    "stackshot.web.tools.sessions": "the sessions tool",
    "stackshot.service.foryou_events": "the For you tick",
    "stackshot.service.project_activity": "the project activity's answer times",
    "stackshot.projects.projects": "recent items of a project page",
    "stackshot.projects.project_archive": "the open items of an archived project",
    "stackshot.projects.pages": "the keeper's pages",
    "stackshot.fleet.clients": "the client owners",
}
uses = {m: bool(re.search(r"\b_cstore\.items\(|\b_svc_items\(", sources.get(m, ""))) for m in FACING}
check("3 each migrated person-facing reader reads the store through the accessor", all(uses.values()), [m for m, ok in uses.items() if not ok])
facing_raw = [f"{m}:{w} {k}" for m in FACING for _ln, w, k in raw_reads(sources.get(m, "")) if not (m == "stackshot.service.handoff" and w in ("handoff_repair", "handoff_tick"))]
check("3 …and none of them reads the store raw elsewhere (the hand-off pass and its repair are agent-side)", not facing_raw, facing_raw)

print(("ok" if not fails else "FAILED") + f": test item readers scenario, {len(ran)} checks" + (f", {len(fails)} failed" if fails else "")); sys.stdout.flush()
sys.exit(1 if fails else 0)
