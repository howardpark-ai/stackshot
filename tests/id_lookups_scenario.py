"""Item ids: the forms they are read in, the code that writes one for a person and a board whose items have no GitHub issue.

Each part below was a suite of its own; tests/_parts.py runs each in a child process of its own (a fresh interpreter, scratch folder and config), so no part sees another's state.

    tests/run-suite id_lookups  -> exit 0 / 1"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _parts


def part_id_forms():
    """Scenario test for the forms an item id is READ in: the board word + #N always, and <this board's own name>#N once the board has a name
(ghsync.id_names / id_word / NamedRx). shown() writes the board's own name (zebra#N), the board word while the board has no name.

Made-up board name `zebra`, no network, no live store. The board's name is set the way the server reads it (core/config.py path_prefix,
the [web] path_prefix key), by replacing the loaded config, and set back after each block. For each reader: both forms read; the
other board's name (`other#7`) is no id of this board; a board with no name keeps the board word + #N only; a board named `pr` does not turn
`owner/repo#7` or a bare `pr#12` of a GitHub body into more than its own word-edge rules allow.

Covers: ghsync.norm; model/ids.py (_ITEM_REF, _norm_id, _item_gid); model/ask_leaves.py depends_on; model/model_guards.py deferral_refs;
web/tools/get.py next names; web/middleware.py _link_ids, _unlink_ids, _ID_LIKE; projects/pages.py reply ids, item_key, item_aliases, Board
line tokens; anchors/merge_log.py refs (stored in the board-word form); audit/audit_run.py, waits/reports.py, tools/board_report.py matchers; the
mention matcher of both render copies.

    tests/run-suite id_lookups     → exit 0 / 1"""
    import os, pathlib, re, sys
    SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
    import _scratch, _instance, _stored_roles
    URL9 = "ht" + "tps://" + "x.example" + "/it" + "ems/9"  # a link to an item, built so no source line holds a literal items URL
    BW = "bo" + "ard"; BWC = BW.capitalize(); BWU = BW.upper()  # the id word, built so no source line holds the literal id shape
    tmp = _scratch.mkdtemp(prefix="idforms-"); T = pathlib.Path(tmp)
    toml = _instance.apply(_instance.base_toml())
    for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"),
                     ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"), ("project_touch", f"{tmp}/touch")):
        toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
    toml, n = re.subn(r'(?m)^board_url = "[^"]*"', 'board_url = "https://board.example.org/"', toml); assert n == 1
    (T / "stackshot.toml").write_text(toml, encoding="utf-8")
    for d in ("store", "state", "secrets", "touch", "brain/projects"): (T / d).mkdir(parents=True)
    os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off", STACKSHOT_FLEET_DIR=f"{tmp}/fleet"); os.environ.pop("STACKSHOT_URL", None)
    sys.path.insert(0, STACK)
    fails = []; ran = []
    def check(name, cond, got=None):
        ran.append(name)
        if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:600]}" if got is not None else ""))

    from stackshot.core import config as _cfg
    from stackshot.github import ghsync as G
    from stackshot.model import ids as IDS, ask_leaves as AL, model_guards as MG
    from stackshot.web import middleware as MW, render as R1
    from stackshot.web.ui import render as R2
    from stackshot.web.tools import get as WG
    from stackshot.projects import pages as PG
    _stored_roles.follow(PG, T / "store", T / "brain")
    from stackshot.anchors import merge_log as ML
    from stackshot.audit import audit_run as AR
    from stackshot.waits import reports as WR
    from stackshot.tools import board_report as BR
    from stackshot.core import instance as _inst

    REAL = _cfg.CFG
    def named(name):
        """Run a block with this board named `name` ("" = no name): a context manager."""
        class _C:
            def __enter__(self):
                _cfg.CFG = {**REAL, "web": {**REAL.get("web", {}), "path_prefix": name}}
            def __exit__(self, *a):
                _cfg.CFG = REAL
        return _C()

    # ---------------------------------------------------------------- ghsync.norm and the names
    with named("zebra"):
        check("names: board and the own name", G.id_names() == ("board", "zebra"), G.id_names())
        check(f"norm: {BW}#7 reads", G.norm(f"{BW}#7") == "g7", G.norm(f"{BW}#7"))
        check("norm: zebra#7 reads, in any case and with spaces", G.norm("zebra#7") == "g7" and G.norm("  ZEBRA#7 ") == "g7")
        check("norm: #7 reads", G.norm("#7") == "g7")
        check("norm: another board's name is no id of this board", G.norm("other#7") == "" and G.norm("quokka#7") == "")
        check("norm: zero, a leading zero and no digits are no id", G.norm("zebra#0") == "" and G.norm("zebra#07") == "" and G.norm("zebra#") == "")
        check("norm: a name inside a longer word is no id", G.norm("azebra#7") == "" and G.norm("zebra-x#7") == "")
        check("norm: the temporary form is untouched", G.norm(f"{G.local_prefix()}#3") == "l3" and G.norm(f"{G.local_prefix()}-3") == "l3")
        check("shown() writes the board's name: zebra#7", G.shown("g7") == "zebra#7" and G.id_prefix() == "zebra", G.shown("g7"))
        check("shown(): the temporary form and a letter id keep their shape", G.shown("l3") == f"{G.local_prefix()}#3" and G.shown("s5") == "s5", (G.shown("l3"), G.shown("s5")))
        check("writers: the report helpers write the name too", __import__("stackshot.tools.next_report", fromlist=["x"]).shown("g7") == "zebra#7")
        check("web: the card keeps the name, the nameless short form is cut only for the board word", R1.shown("g7") == "zebra#7" and R2.shown("g7") == "zebra#7" and R2.rid_full({"gid": "g7"}) == "zebra#7")
    with named(""):
        check(f"no name: shown() keeps writing {BW}#N and the card keeps its short #N", G.shown("g7") == f"{BW}#7" and R2.shown("g7") == "#7", (G.shown("g7"), R2.shown("g7")))
        check("no name: only board", G.id_names() == ("board",), G.id_names())
        check(f"no name: {BW}#7 reads, zebra#7 does not", G.norm(f"{BW}#7") == "g7" and G.norm("zebra#7") == "")
    with named("board"):
        check("a board named board: one word", G.id_names() == ("board",), G.id_names())
    with named("Bad Name!"):
        check("a refused name is no name", G.id_names() == ("board",), G.id_names())
    with named("/zebra/"):
        check("slashes around the name are dropped", G.id_names() == ("board", "zebra"), G.id_names())

    # ---------------------------------------------------------------- model/ids.py
    def refs(text):
        return [(m.group(1) or m.group(2) or "").lower() for m in IDS._ITEM_REF.finditer(IDS._plain_text(text))]
    with named("zebra"):
        check("ids: both forms found in text", refs(f"see {BW}#3 and zebra#4 now") == [f"{BW}#3", "zebra#4"], refs(f"see {BW}#3 and zebra#4 now"))
        check("ids: another name, owner/repo#N and a glued word are not found", refs("see other#5, octo/zebra#6, xzebra#7, `zebra#8`") == [], refs("see other#5, octo/zebra#6, xzebra#7, `zebra#8`"))
        check("ids: a markdown link text (and its /items/N path) and a sentence end read", refs("[zebra#9](" + URL9 + "). Also zebra#10.") == ["zebra#9", "9", "zebra#10"], refs("[zebra#9](" + URL9 + "). Also zebra#10."))
        check("ids: _norm_id reads both and refuses another name", IDS._norm_id("zebra#12") == IDS._norm_id(f"{BW}#12") and IDS._norm_id("12", bare=True) == IDS._norm_id(f"{BW}#12"))
        try: IDS._norm_id("other#12"); refused = False
        except Exception: refused = True
        check("ids: _norm_id refuses another board's name", refused)
    with named(""):
        check(f"ids no name: zebra#4 is not found, {BW}#3 is", refs(f"see {BW}#3 and zebra#4") == [f"{BW}#3"], refs(f"see {BW}#3 and zebra#4"))
    with named("pr"):
        check("ids named pr: owner/repo#7 and a glued PR are no id, a plain pr#12 is this board's", refs("fixes octo/repo#7, GH-pr#8 and pr#12") == ["pr#12"], refs("fixes octo/repo#7, GH-pr#8 and pr#12"))

    # ---------------------------------------------------------------- ask_leaves, model_guards, get
    with named("zebra"):
        check("ask_leaves: a gate names both forms", AL.depends_on(f"Go after zebra#5 lands, and once {BW}#6 is merged, and when other#7 lands.") == ["5", "6"], AL.depends_on(f"Go after zebra#5 lands, and once {BW}#6 is merged, and when other#7 lands."))
        check("ask_leaves: a list of both forms", AL.depends_on(f"waiting on zebra#5 and {BW}#6 to land") == ["5", "6"], AL.depends_on(f"waiting on zebra#5 and {BW}#6 to land"))
        d = MG.deferral_refs(f"once zebra#5 lands, then more\nafter {BW}#6 ships")
        check(f"model_guards: deferral names both forms as {BW}#N", [r for _l, rs in d for r in rs] == [f"{BW}#5", f"{BW}#6"], d)
        check("model_guards: another name is no deferral", MG.deferral_refs("once other#5 lands") == [], MG.deferral_refs("once other#5 lands"))
        check("model_guards: 'until zebra#5' is a precise wait", any(lbl == "until a date or item" and rx.search("wait until zebra#5") for lbl, rx in MG._PRECISE))
        check("get: next names both forms", WG._BOARD_REF_RX.findall(f"then zebra#5 and {BW}#6, not other#7") == ["5", "6"], WG._BOARD_REF_RX.findall(f"then zebra#5 and {BW}#6, not other#7"))
    with named(""):
        check("ask_leaves no name: zebra#5 is no gate", AL.depends_on("after zebra#5 lands") == [] and AL.depends_on(f"after {BW}#5 lands") == ["5"])
        check("get no name: zebra#5 is not read", WG._BOARD_REF_RX.findall(f"zebra#5 {BW}#6") == ["6"])

    # ---------------------------------------------------------------- middleware: link, unlink, id-like
    class _Exists:
        def exists(self): return True
    _inst.BOARD_URL = "https://board.example.org"
    MW._path = lambda gid: _Exists()
    BASE = "https://board.example.org"
    with named("zebra"):
        out = MW._link_ids(f"see zebra#7, {BW}#8 and other#9")
        check("link: both forms are linked as written, another name is left", out == f"see [zebra#7]({BASE}/zebra/items/7), [{BW}#8]({BASE}/zebra/items/8) and other#9", out)
        check("unlink: a pasted [zebra#N] link unlinks to plain", MW._unlink_ids(f"a [zebra#7]({BASE}/items/7) b") == "a zebra#7 b", MW._unlink_ids(f"a [zebra#7]({BASE}/items/7) b"))
        check(f"unlink: a pasted [{BW}#N] link unlinks to plain", MW._unlink_ids(f"a [{BW}#7]({BASE}/items/7) b [{BW}#8]({BASE}/items/g8)") == f"a {BW}#7 b {BW}#8")
        check("unlink: another name's link and a number that differs stay", MW._unlink_ids(f"[other#7]({BASE}/items/7) [zebra#7]({BASE}/items/8)") == f"[other#7]({BASE}/items/7) [zebra#7]({BASE}/items/8)")
        check("id-like: item_id values of both forms", all(MW._ID_LIKE.fullmatch(x) for x in ("zebra#7", f"{BW}#7", "7", "#7", "g7")) and not MW._ID_LIKE.fullmatch("other#7"))
    with named(""):
        check(f"link no name: zebra#7 is left, {BW}#8 linked", MW._link_ids(f"zebra#7 {BW}#8") == f"zebra#7 [{BW}#8]({BASE}/items/8)", MW._link_ids(f"zebra#7 {BW}#8"))
        check("unlink no name: a [zebra#N] link stays", MW._unlink_ids(f"[zebra#7]({BASE}/items/7)") == f"[zebra#7]({BASE}/items/7)")

    # ---------------------------------------------------------------- pages.py (the hook side)
    with named("zebra"):
        check("pages: tid_of reads both forms and a bare number", PG.tid_of("zebra#7") == "g7" and PG.tid_of(f"{BW}#7") == "g7" and PG.tid_of("7") == "g7", (PG.tid_of("zebra#7"), PG.tid_of(f"{BW}#7"), PG.tid_of("7")))
        check("pages: another name is no key", PG.tid_of("other#7") == "", PG.tid_of("other#7"))
        check("pages: item_key reads #7 and zebra#7", PG.item_key("#7") == "g7" and PG.item_key("zebra#7") == "g7")
        rid = re.compile("(" + PG._reply_id() + ")")
        check("pages: the reply id matches both forms and a letter id", [rid.search(t).group(1) for t in ("zebra#7", f"{BW}#7", "s5")] == ["zebra#7", f"{BW}#7", "s5"])
        check("pages: the reply id does not match another name", rid.search("other#7") is None)
        check("pages: a Board line token reads both forms", all(re.fullmatch(PG._item_token(), t) for t in ("zebra#7", f"{BW}#7", "#7")) and not re.fullmatch(PG._item_token(), "other#7"))
        check("pages: the handover pre-check sees both forms", bool(PG._item_ref().search("see zebra#7")) and bool(PG._item_ref().search(f"see {BW}#7")) and not PG._item_ref().search("see other#7"))
        al = PG.item_aliases([{"gid": "g7", "shown": "zebra#7"}, {"gid": "g8", "shown": f"{BW}#8"}])
        check("pages: aliases give #N for the own name and for board", al.get("#7") == "g7" and al.get("#8") == "g8", al)
    with named(""):
        check(f"pages no name: zebra#7 is no key, {BW}#7 is", PG.tid_of("zebra#7") == "" and PG.tid_of(f"{BW}#7") == "g7")
        check("pages no name: the reply id is board only", PG._id_names() == ("board",))

    # ---------------------------------------------------------------- merge log (stored in the board-word form), audit, reports, board report
    with named("zebra"):
        got = ML.refs(f"Closes zebra#7 and {BW}#8, not other#9 or octo/repo#10")
        check(f"merge_log: both forms, stored as {BW}#N, another name left", got == [f"{BW}#7", f"{BW}#8"], got)
        check("audit_run: both forms in a step line", AR._BOARD_RX.findall(f"after zebra#7 and {BW}#8, not other#9") == ["7", "8"])
        check("reports: both forms are cut as ids", not re.search(r"[#\d]", WR._IDS.sub(" ", f"waits on zebra#7 and {BW}#8")), WR._IDS.sub(" ", f"waits on zebra#7 and {BW}#8"))
        check("board_report: both forms are item refs", bool(BR._REF_RX.search("zebra#7")) and bool(BR._REF_RX.search(f"{BW}#7")))
    with named(""):
        check("merge_log no name: zebra#7 is no ref", ML.refs(f"Closes zebra#7 and {BW}#8") == [f"{BW}#8"], ML.refs(f"Closes zebra#7 and {BW}#8"))

    # ---------------------------------------------------------------- the mention matcher of both render copies
    for label, R in (("web/render.py", R1), ("web/ui/render.py", R2)):
        with named("zebra"):
            rx = re.compile(R._BOARD_MENTION.replace("<B>", G.id_word()))
            check(f"{label}: the mention matcher takes both forms", rx.fullmatch("zebra#7") and rx.fullmatch(f"{BW}#7") and not rx.fullmatch("other#7"))
        with named(""):
            rx = re.compile(R._BOARD_MENTION.replace("<B>", G.id_word()))
            check(f"{label} no name: only {BW}#N", rx.fullmatch(f"{BW}#7") and not rx.fullmatch("zebra#7"))

    # ---------------------------------------------------------------- the word board in any case, with no name or a name set
    for nm in ("", "zebra"):
        with named(nm):
            tk = PG._item_token()
            check(f"pages name={nm!r}: a Board line token reads {BWC}#7, {BWU}#7 and {BW}#7", all(re.fullmatch(tk, t) for t in (f"{BWC}#7", f"{BWU}#7", f"{BW}#7", "#7")), tk)
            rej = []
            got = PG.board_verdicts(f"Board {BWC}#7: no change, nothing moved since the last look at it", ["g7"], rejects=rej)
            check(f"pages name={nm!r}: 'Board {BWC}#7: no change' is accepted", not rej and "g7" in got[0], (rej, got))
            rej = []
            got = PG.board_verdicts(f"Board {BWU}#7, {BW}#8: no change, nothing moved since the last look at it", ["g7", "g8"], rejects=rej)
            check(f"pages name={nm!r}: 'Board {BWU}#7, {BW}#8: no change' is accepted", not rej and "g7" in got[0] and "g8" in got[0], (rej, got))
            check(f"pages name={nm!r}: item_key reads {BWC}#7 and {BWU}#7", PG.item_key(f"{BWC}#7") == "g7" and PG.item_key(f"{BWU}#7") == "g7")
            check(f"norm name={nm!r}: {BWC}#7 and {BWU}#7 read", G.norm(f"{BWC}#7") == "g7" and G.norm(f"{BWU}#7") == "g7")
            check(f"link name={nm!r}: a {BWC}#7 is not linked by the lower-case matcher, as before", MW._link_ids(f"see {BWC}#7") == f"see {BWC}#7", MW._link_ids(f"see {BWC}#7"))
    with named("zebra"):
        check("pages: ZEBRA#7 reads as the own name in a Board line token", bool(re.fullmatch(PG._item_token(), "ZEBRA#7")))

    # ---------------------------------------------------------------- owner/repo#N stays alone, for names that a repository may share
    for nm in ("zebra", "my-board", "ab", "pr", "board2"):
        with named(nm):
            ok = f"after {nm}#6 lands"
            for bad in (f"octo/{nm}#6", f"https://github.com/o/{nm}#9", f"x-{nm}#6", f"a{nm}#6"):
                check(f"audit_run name={nm}: {bad} is no item", AR._BOARD_RX.findall(bad) == [], AR._BOARD_RX.findall(bad))
                check(f"model_guards name={nm}: {bad} is no item", [m.group(1) for m in MG._BOARD_REF_RX.finditer(bad)] == [], bad)
                check(f"board_report name={nm}: {bad} is no item ref", (nm == "pr" or not [m for m in BR._REF_RX.finditer(bad) if m.group(0).lower().startswith(nm)]), bad)
            check(f"audit_run name={nm}: a bare {nm}#6 is an item", AR._BOARD_RX.findall(f"see {nm}#6, and ({BW}#7)") == ["6", "7"], AR._BOARD_RX.findall(f"see {nm}#6, and ({BW}#7)"))
            check(f"model_guards name={nm}: a bare {nm}#6 is an item", [m.group(1) for m in MG._BOARD_REF_RX.finditer(f"see {nm}#6 and {BW}#7")] == ["6", "7"])
            check(f"board_report name={nm}: a bare {nm}#6 is an item ref", bool(BR._REF_RX.search(f"see {nm}#6")))
            check(f"reports name={nm}: octo/{nm}#6 keeps its word", WR._IDS.sub(" ", f"octo/{nm}#6") == f"octo/{nm} ", WR._IDS.sub(" ", f"octo/{nm}#6"))

    # ---------------------------------------------------------------- the wait-loop walk and the wait-end audit find an item by the id as the board shows it
    from stackshot.audit import wait_loops as WL
    from stackshot.waits import wait_loop as WLP
    from stackshot.tools import next_report as NR
    for nm in ("", "zebra"):
        with named(nm):
            pre = nm or BW
            items = {"a1": {"status": "open"}, "a2": {"status": "open"}}
            bs = WL.by_shown_of({g: it["status"] for g, it in items.items()})
            raw = {"a1": ("open", (), (f"{BW}#2",)), "a2": ("open", (), ())}
            check(f"wait_loop name={nm!r}: a words link to {BW}#2 finds the item", WLP.links(raw, bs) == {("a1", "a2"): WLP.WORDS}, (bs, WLP.links(raw, bs)))
            step = "wait for " + f"{pre}#2" + " to land"
            check(f"wait_loop name={nm!r}: reads of a step that waits on {pre}#2 gives {BW}#2", WLP.waits_on(step) == [f"{BW}#2"], WLP.waits_on(step))
            idx = G.index_by_forms(items, NR.shown)      # the audit passes' index (audit_checks.filing_findings, audit_run)
            check(f"wait_end name={nm!r}: the audit's index finds {BW}#2 and {pre}#2", idx.get(f"{BW}#2") == "a2" and idx.get(f"{pre}#2") == "a2", idx)
            check(f"wait_end name={nm!r}: …and no other board's name, no unknown number", idx.get("other#2") is None and idx.get(f"{BW}#9") is None, idx)

    # ---------------------------------------------------------------- a machine that does not host the board: no registry database, no members file, only [instance] board_url
    from stackshot.registry import reader as RD
    def client_box(url):
        """Run a block as a machine that only calls the board: the config names a registry database and nothing answers it, the members file is not here,
    no [web] path_prefix; the board's name is only the last part of board_url, and `zb` is its alias."""
        class _C:
            def __enter__(self):
                _cfg.CFG = {**REAL, "instance": {**REAL.get("instance", {}), "board_url": url}, "web": {}, "board": {"aliases": ["zb"]},
                            "behind_frontdoor": {"members_file": f"{tmp}/absent/members.json", "board_name": "main"},
                            "registry_database": {"host": "127.0.0.1", "port": 1, "dbname": "registry", "user": "registry"}}
                RD.reset()
            def __exit__(self, *a):
                _cfg.CFG = REAL; RD.reset()
        return _C()
    def verdict(ids, gids=("g7", "g8", "g9")):
        rej = []; got, _ = PG.board_verdicts(f"Board:\n- {ids}: no change, nothing moved since the last look", list(gids), rej)
        return sorted(got), [why for _, why in rej]
    NOT_IDS = "the part before the colon is not a list of item ids"
    with client_box("https://board.example.org/zebra"):
        check("client: the database gives no name here", _cfg.path_prefix() == "", _cfg.path_prefix())
        for form in ("zebra#7", "zb#7", f"{BW}#7", "ZEBRA#7"):
            check(f"client: a Board line naming {form} is accepted", verdict(form) == (["g7"], []), verdict(form))
        check("client: several ids in one line", verdict(f"zebra#7, zb#8 and {BW}#9") == (["g7", "g8", "g9"], []), verdict(f"zebra#7, zb#8 and {BW}#9"))
        check("client: a made-up prefix is refused", verdict("quokka#7") == ([], [NOT_IDS]), verdict("quokka#7"))
        check("client: a made-up prefix refuses the whole line", verdict("zebra#7, quokka#8") == ([], [NOT_IDS]), verdict("zebra#7, quokka#8"))
        al = PG.item_aliases([{"gid": "g7", "shown": "zebra#7"}])
        check("client: the name the server shows also gives #N", al.get("#7") == "g7", al)
        check("client: ids are still written as before", G.id_prefix() == BW, G.id_prefix())
    for url in ("https://board.example.org/", "https://board.example.org", "https://board.example.org/items", ""):
        with client_box(url):
            check(f"client: board_url {url!r} names no board", G.id_names() == (BW,) and verdict("zebra#7") == ([], [NOT_IDS]), (G.id_names(), verdict("zebra#7")))
    with named("zebra"):
        _cfg.CFG = {**_cfg.CFG, "instance": {**REAL.get("instance", {}), "board_url": "https://board.example.org/quokka"}}
        check("a board that knows its own name does not also take the one in board_url", G.id_names() == (BW, "zebra"), G.id_names())

    if fails: print(f"{len(fails)} of {len(ran)} checks failed"); sys.exit(1)
    print(f"ok: id_forms, {len(ran)} checks"); sys.exit(0)


def part_id_writers():
    """Scenario test: no code writes an item id for a person in the old fixed form. An id a person or a session reads is written by ghsync.shown() (or
ghsync.id_prefix()), so it carries the board's name once the board has one. A literal id-word + "#{" in an f-string of stackshot/ is a writer that
would keep printing the old form, so this fails on every one outside the KEY list below: the places that build the form only to hand it to
ghsync.norm / _norm_id (which read it under either word), or that store it as a key (a stored key keeps one canonical form, whatever the board's name).

A new match is either a writer (route it through shown) or a key (add its file and count to KEY, with the reason).

    tests/run-suite id_lookups     -> exit 0 / 1"""
    import os, pathlib, re, sys
    SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
    WORD = "bo" + "ard"   # built so this file holds no literal of the shape it looks for
    NEEDLE = re.compile(re.escape(WORD) + r"#(?:\{|%d)")      # an f-string hole or a %d format
    KEY = {   # file (relative to stackshot/) -> how many such lines it may hold; each builds the key form to be read by norm, or stores it
        "model/ids.py": 1,                    # _norm_id of a bare number
        "model/model_guards.py": 1,           # a ref handed to norm
        "anchors/merge_log.py": 3,            # refs are stored in the one canonical form: a later rename must not strand them
        "service/asks.py": 1, "service/update_waits.py": 1, "web/tools/get.py": 1,
        "fleet/client.py": 2,                 # a bare number handed to the board as the form every board reads (its norm)
        "service/agent_names.py": 1, "router/router_live.py": 3, "waits/wait_end.py": 1, "waits/wait_loop.py": 1,
    }
    found = {}
    for p in sorted(pathlib.Path(STACK, "stackshot").rglob("*.py")):
        n = sum(1 for ln in p.read_text(encoding="utf-8").splitlines() if NEEDLE.search(ln))
        if n: found[str(p.relative_to(pathlib.Path(STACK, "stackshot")))] = n
    fails = []
    for f, n in found.items():
        if n > KEY.get(f, 0):
            fails.append(f"{f}: {n} line(s) write the old id form, {KEY.get(f, 0)} allowed: use ghsync.shown(gid) or ghsync.id_prefix()")
    for f, n in KEY.items():
        if found.get(f, 0) < n:
            fails.append(f"{f}: the KEY list allows {n}, {found.get(f, 0)} found: lower the count")
    for m in fails: print("FAIL " + m)
    if fails: sys.exit(1)
    print(f"ok: id_writers, {sum(found.values())} key lines in {len(found)} files, no other writer"); sys.exit(0)


def part_dev_ids():
    """Scenario test for a board whose items are stored under the [ids] letter and have no GitHub issue: with `[github] issues_letter` set to that letter the board writes them as
<board name>#<n> and links /items/<n>, and every older form still names the same item. Fixture data, no live store, no network, no server process (the modules are
called in-process, the pages through a TestClient, on a temporary config).

Covers: the id as shown and its page address; every way a session writes the item (<n>, #<n>, <board name>#<n>, board#<n>, <board name>#<letter><n>, #<letter><n>, <letter><n>) reads as the one
stored id through the tool's own id reader (`_norm_id`); a letter that is not the board's or another board's name is no id of this board; a write's bare <letter><n> is rewritten as shown, a
qualified one is left to be read; the new page serves and the old /items/<letter><n> is a 301 to it; a board that keeps the default issues letter g is as it was.

    tests/run-suite id_lookups        → exit 0 / 1"""
    import json, os, re, sys, pathlib, logging
    SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
    import _scratch, _instance, _stored_roles
    tmp = _scratch.mkdtemp(prefix="devids-"); T = pathlib.Path(tmp)
    toml = _instance.apply(_instance.base_toml())
    for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"),
                     ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"), ("project_touch", f"{tmp}/touch"), ("rules", f"{tmp}/RULES.md"), ("timezone", "Asia/Dubai")):
        toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
    toml, n = re.subn(r'(?m)^prefixes = .*$', 'prefixes = ["[work] ", "[home] "]', toml); assert n == 1
    toml, n = re.subn(r"(?m)^require_marks = true", "require_marks = false", toml); assert n == 1
    (T / "stackshot.toml").write_text(toml, encoding="utf-8")
    (T / "RULES.md").write_text("# rules\n\n" + "- a rule the connector serves, long enough to count as a rulebook.\n" * 20, encoding="utf-8")
    os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off", STACKSHOT_FLEET_DIR=f"{tmp}/fleet"); os.environ.pop("STACKSHOT_URL", None)
    os.environ.pop("CLAUDE_CODE_SESSION_ID", None)
    for d in ("store/s", "store/g", "fleet/a", "state/anchor-hub", "brain/projects", "brain/infra"): (T / d).mkdir(parents=True)
    N = 41; (T / "store/next-id").write_text(str(N - 1)); (T / "store/anchors.json").write_text("{}")
    sys.path.insert(0, STACK); logging.disable(logging.INFO)
    fails = []; ran = []
    def check(name, cond, got=None):
        ran.append(name)
        if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:700]}" if got is not None else ""))

    from fastmcp.exceptions import ToolError
    from starlette.testclient import TestClient
    from stackshot.core import config as _cfg
    from stackshot.github import ghsync as G
    from stackshot.model import ids as _ids
    from stackshot.service import store as _store
    from stackshot.web import server
    from stackshot.web.tools import create as _wt_create
    from stackshot.projects import pages as _pages
    _stored_roles.follow(_pages, T / "store", T / "brain")
    from stackshot.web import publish as _web_publish
    from stackshot.web.tools import anchors as _wt_anchors
    _web_publish._publish = _wt_anchors._publish = lambda: None
    _pages.cmd_registry(quiet=True)
    def made(subject):
        return re.search(r"created (\S+)", _wt_create._create(subject=subject, description="- A thing\n- It lives here\n- Finished when it works", project="projects/alpha", owner="home-here", next="home-here: do the thing")).group(1)

    (T / "brain/projects/alpha.md").write_text("---\ntype: project\ntitle: Alpha\ndisplay-name: home\nagents:\n  home-here: talks to Oliver\nstatus: active\n---\n\n# x\n", encoding="utf-8")

    _cfg.CFG.setdefault("web", {}); _cfg.CFG.setdefault("github", {})
    def board(name, letter):
        _cfg.CFG["web"]["path_prefix"] = name; _cfg.CFG["github"]["issues_letter"] = letter
    def reads(text, bare=True):
        try: return _ids._norm_id(text, bare=bare)
        except ToolError as e: return f"refused: {str(e)[:60]}"

    D, S, H = "pier-dev", "s", "#"          # the board's name, its [ids] letter, the hash of a qualified id
    def q(name, n, letter=""): return f"{name}{H}{letter}{n}"
    sid = f"{S}{N}"; sid2 = f"{S}{N + 1}"
    page_new, page_old = f"/items/{N}", f"/items/{sid}"
    # the items are made as the board makes them: [ids] letter s, no GitHub issue
    board(D, S)
    first, second = made("[home] first item"), made("[home] second item")
    check("the fixture items are stored as s<n> at s/<n>.json", first in (sid, q(D, N)) and second in (sid2, q(D, N + 1)) and (T / f"store/{S}/{N}.json").exists(), (first, second))
    (T / "store/g/7.json").write_text(json.dumps({"id": "g7"}))

    # ---- 1. the board: its s<n> items are <board name>#<n>
    check("shown: the item is <board name>#<n>, its page /items/<n>, an item of another letter is as stored", G.shown(sid) == q(D, N) and G.href_id(sid) == str(N) and G.item_path(sid) == page_new
          and G.shown("a12") == "a12" and G.shown("l3").endswith(H + "3") and G.shown("g7") == "g7", (G.shown(sid), G.href_id(sid), G.shown("a12")))
    forms = [sid, sid.upper(), str(N), H + str(N), q(D, N), q(D.title(), N), q("board", N), q(D, N, S), H + S + str(N), q(D, N, S.upper())]
    got = {f: reads(f) for f in forms}
    check("every form of the item reads as the one stored id", all(v == sid for v in got.values()), got)
    odd = (q(D, N, "x"), q("other", N), q(D, "0" + str(N)))
    check("a letter that is not the board's, a name that is not the board's and a padded number read as no id here", all(reads(f) != sid for f in odd), {f: reads(f) for f in odd})
    check("a store read through each form is the same item", {_store._load(reads(f))["subject"] for f in forms} == {"[home] first item"}, {f: _store._load(reads(f)).get("subject") for f in forms})
    check("without bare=True a bare number is no id (a pass reading stored data), the qualified forms still are", str(reads(str(N), bare=False)).startswith("refused") and reads(q(D, N), bare=False) == sid and reads(q(D, N, S), bare=False) == sid)
    link = f"[{sid}](https://x.example/items/{sid})"
    check("a write's bare s<n> shows as <board name>#<n>; a qualified id, a link and code are left alone",
          _store._shown_ids(f"take {sid} now") == f"take {q(D, N)} now" and _store._shown_ids(f"take {q(D, N, S)} now") == f"take {q(D, N, S)} now"
          and _store._shown_ids(f"`{sid}`") == f"`{sid}`" and _store._shown_ids(link) == link and _store._shown_ids(f"{S}999 is none") == f"{S}999 is none",
          (_store._shown_ids(f"take {sid} now"), _store._shown_ids(f"take {q(D, N, S)} now")))
    from stackshot.service import agent_names as _agent_names
    refs = _agent_names._item_refs(f"see {q(D, N, S)} and {sid2}, then {page_old} and {page_new} and {q(D, N)}")
    check("a text that names the item in any form names it, each once (the receiver's reader)", refs == [sid, sid2], refs)

    with TestClient(server.mcp.http_app()) as c:
        same = lambda r: re.sub(r'data-ts="\d+"', "", r.text)      # the page's "rendered <time>" stamp is the second it was drawn: two draws of one page differ in it by design
        new = c.get(page_new, follow_redirects=False); old = c.get(page_old, follow_redirects=False); old_follow = c.get(page_old); none = c.get("/items/999", follow_redirects=False)
        check("the page is /items/<n>; the old /items/<letter><n> is a 301 to it and opens the same page; an unknown number is 404",
              new.status_code == 200 and old.status_code == 301 and old.headers["location"] == page_new and old_follow.status_code == 200 and same(old_follow) == same(new) and none.status_code == 404,
              (new.status_code, new.text[:200], old.status_code, old.headers.get("location"), old_follow.status_code, none.status_code))
        check("the page writes the item as <board name>#<n> and no <letter><n> label", q(D, N) in new.text and not re.search(f">{sid}<", new.text), re.findall(f"[^>]{{0,30}}{sid}[^<]{{0,30}}", new.text)[:3])

    # ---- 2. a board that keeps the default issues letter: nothing changes
    A = "acme"
    board(A, "g")
    check("issues letter g: g7 is <name>#7 at /items/7, s7 stays s7, an older letter is as stored", G.shown("g7") == q(A, 7) and G.href_id("g7") == "7" and G.shown("s7") == "s7" and G.href_id("s7") == "s7", (G.shown("g7"), G.shown("s7")))
    fs = ("7", H + "7", q(A, 7), q("board", 7), "g7", q(A, 7, "g"), "s7")
    got = {f: reads(f) for f in fs}
    check("issues letter g: 7, #7, <name>#7, the board word and g7 read as g7 as before; s7 is s7; <name>#g7 reads as g7 too", got == dict(zip(fs, ("g7",) * 6 + ("s7",))), got)
    check("issues letter g: <name>#s7 is no item of this board (s is not its issues letter)", reads(q(A, 7, "s")) != "s7", reads(q(A, 7, "s")))

    print(f"{len(ran) - len(fails)}/{len(ran)} checks passed")
    sys.exit(1 if fails else 0)


def part_board_made():
    """Scenario test for a board made by `stackshot board-create` (behind the front door, no GitHub mirror, items stored s/<n>.json) that left `[github] issues_letter` at the example's g and [instance] board_url at a local address, with [auth] base_url public: the config as it is read (core/config.py board_defaults) gives it the [ids] letter as its issues letter and its public [auth] base_url as its board address, so an item
is written <board name>#N (never <board name>#sN) in every text, N / #N / <board name>#N / <board name>#sN / sN read as the one item, a link is the public address's, and a canvas link made
from it counts as the item's. A board with its own issues_letter, a GitHub mirror or g items is as it was.

    tests/run-suite id_lookups     -> exit 0 / 1"""
    import json, os, re, sys, pathlib, logging
    SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
    import _scratch, _instance, _stored_roles
    tmp = _scratch.mkdtemp(prefix="madeids-"); T = pathlib.Path(tmp)
    toml = _instance.apply(_instance.base_toml())
    for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"),
                     ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"), ("project_touch", f"{tmp}/touch"), ("rules", f"{tmp}/RULES.md"), ("timezone", "Asia/Dubai")):
        toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
    toml, n = re.subn(r'(?m)^prefixes = .*$', 'prefixes = ["[work] ", "[home] "]', toml); assert n == 1
    toml, n = re.subn(r"(?m)^require_marks = true", "require_marks = false", toml); assert n == 1
    PUB, LOCAL, NAME = "https://boards.example.org", "http://127.0.0.1:8060", "pier-two"
    def made_toml(gh=None, board_url=LOCAL, base=PUB, name=NAME, behind=True):
        """The board-create board's config as an older run left it: the example's [github] (issues_letter "g"), board_url the local address, the public base_url; `gh` changes [github] keys."""
        t, n = re.subn(r'(?m)^board_url = "[^"]*"', f'board_url = "{board_url}"', toml); assert n == 1
        t, n = re.subn(r'(?m)^base_url = "[^"]*"', f'base_url = "{base}"', t); assert n == 1
        for k, v in (gh or {}).items():
            t, n = re.subn(rf'(?m)^{k} = .*$', f'{k} = {v}', t); assert n == 1, k
        return t + (f'\n[behind_frontdoor]\nboard_name = "{name}"\nmembers_file = "{tmp}/members.json"\nverify_secret_file = "{tmp}/verify"\n' if behind else "")
    (T / "stackshot.toml").write_text(made_toml(), encoding="utf-8")
    (T / "RULES.md").write_text("# rules\n\n" + "- a rule the connector serves, long enough to count as a rulebook.\n" * 20, encoding="utf-8")
    os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off", STACKSHOT_FLEET_DIR=f"{tmp}/fleet"); os.environ.pop("STACKSHOT_URL", None)
    os.environ.pop("CLAUDE_CODE_SESSION_ID", None)
    for d in ("store/s", "fleet/a", "state/anchor-hub", "brain/projects", "brain/infra"): (T / d).mkdir(parents=True)
    N = 48; (T / "store/next-id").write_text(str(N - 1)); (T / "store/anchors.json").write_text("{}")
    sys.path.insert(0, STACK); logging.disable(logging.INFO)
    fails = []; ran = []
    def check(name, cond, got=None):
        ran.append(name)
        if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:700]}" if got is not None else ""))

    from fastmcp.exceptions import ToolError
    from stackshot.core import config as _cfg
    from stackshot.core import instance as _inst
    from stackshot.github import ghsync as G
    from stackshot.model import ids as _ids
    from stackshot.service import store as _store, canvas_page as _cp
    from stackshot.web import middleware as _mw
    from stackshot.web import publish as _web_publish
    from stackshot.web.tools import create as _wt_create, anchors as _wt_anchors
    from stackshot.projects import pages as _pages
    _stored_roles.follow(_pages, T / "store", T / "brain")
    _web_publish._publish = _wt_anchors._publish = lambda: None
    _pages.cmd_registry(quiet=True)
    (T / "brain/projects/alpha.md").write_text("---\ntype: project\ntitle: Alpha\ndisplay-name: home\nagents:\n  home-here: talks to Oliver\nstatus: active\n---\n\n# x\n", encoding="utf-8")

    def read(text):
        (T / "stackshot.toml").write_text(text, encoding="utf-8"); return _cfg.load(T / "stackshot.toml")
    def reads(text):
        try: return _ids._norm_id(text, bare=True)
        except ToolError as e: return f"refused: {str(e)[:60]}"

    # ---- 1. what the config says once read
    cfg = read(made_toml())
    check("a board-create board: the issues letter is the [ids] letter, the board address the public one", cfg["github"].get("issues_letter") == "s" and cfg["instance"]["board_url"] == PUB, (cfg.get("github"), cfg["instance"].get("board_url")))
    check("a board that set its own issues_letter (not the example's g) keeps it", read(made_toml({"issues_letter": '"a"'}))["github"]["issues_letter"] == "a")
    check("a board with a GitHub mirror (sync) or issue ids on is as written", all(read(made_toml({k: "true"}))["github"]["issues_letter"] == "g" for k in ("sync", "issue_ids")))
    (T / "store/g").mkdir(); (T / "store/g/7.json").write_text(json.dumps({"id": "g7"}))
    check("a board that holds g items keeps the letter g", read(made_toml())["github"]["issues_letter"] == "g")
    (T / "store/g/7.json").unlink(); (T / "store/g").rmdir()
    check("a board that is not behind the front door is as written", read(made_toml(behind=False))["github"]["issues_letter"] == "g")
    check("a local board address with a local base_url, and a public board address, are as written", read(made_toml(base=LOCAL))["instance"]["board_url"] == LOCAL and read(made_toml(board_url="https://other.example.net"))["instance"]["board_url"] == "https://other.example.net")

    # ---- 1b. what keeps a board on the letter g: the stored ids are g<n> (a bare N is g<n>), so the letter is not moved to the board's own
    def with_ids_letter(letter):
        t, n = re.subn(r'(?m)^letter = "[^"]*"', f'letter = "{letter}"', made_toml(), count=1); assert n == 1
        return t
    check("a board whose [ids] letter is g keeps the issues letter g (its items are g<n>, and a bare N is g<n>)", read(with_ids_letter("g"))["github"]["issues_letter"] == "g")
    no_letter = re.sub(r'(?m)^issues_letter = .*\n', "", with_ids_letter("g"))
    check("a board whose [ids] letter is g is left as written (no issues letter is put in its [github]); one whose letter is s gets it", "issues_letter" not in read(no_letter)["github"] and read(no_letter.replace('letter = "g"', 'letter = "s"', 1))["github"].get("issues_letter") == "s")
    check("a board whose [ids] letter is G (capital) keeps the issues letter g too", read(with_ids_letter("G"))["github"]["issues_letter"] == "g")
    check("an [ids] letter that is no one letter (two letters, a digit) leaves the issues letter g", all(read(with_ids_letter(x))["github"]["issues_letter"] == "g" for x in ("sx", "1")))
    check("an issues letter written as G (capital) is the letter g, as before: it moves to the [ids] letter", read(made_toml({"issues_letter": '"G"'}))["github"]["issues_letter"] == "s")
    check("a GitHub mirror written as 1 or yes (not only true) is as written", all(read(made_toml({k: v}))["github"]["issues_letter"] == "g" for k, v in (("sync", '"yes"'), ("issue_ids", "1"))))
    (T / "store/g").mkdir(); (T / "store/g/.lock.json").write_text("{}")
    check("a store folder g that holds only a hidden file does not hold g items: the board moves to its own letter", read(made_toml())["github"]["issues_letter"] == "s")
    (T / "store/g/.lock.json").unlink(); (T / "store/g").rmdir()

    # ---- 1c. the two places that read another board's config file themselves read it through the same defaults
    other = T / "other.toml"; other.write_text(made_toml(), encoding="utf-8")
    from types import SimpleNamespace
    from stackshot.service import job_alert as _ja
    check("job_alert: another board's item is named <board>#N by that board's config as read (its issues letter is s, not the example's g)",
          _ja._jobalert_shown_there(SimpleNamespace(config=other), NAME, "s48") == f"{NAME}#48", _ja._jobalert_shown_there(SimpleNamespace(config=other), NAME, "s48"))
    other.write_text(made_toml({"issues_letter": '"a"'}), encoding="utf-8")
    check("job_alert: a board with its own issues letter a names its a items <board>#N and its s items by their ids", _ja._jobalert_shown_there(SimpleNamespace(config=other), NAME, "a7") == f"{NAME}#7" and _ja._jobalert_shown_there(SimpleNamespace(config=other), NAME, "s48") == "s48")
    sys.path.insert(0, str(pathlib.Path(STACK, "tools")))
    import move_item as _mi
    (T / "store/g").mkdir(); (T / "store/g/7.json").write_text(json.dumps({"id": "g7"}))
    other.write_text(made_toml(), encoding="utf-8")
    held = _mi._board_from(NAME, other)
    check("move_item: a board that holds g items reads issue letter g", held.issue_letter == "g", held.issue_letter)
    (T / "store/g/7.json").unlink(); (T / "store/g").rmdir()
    made = _mi._board_from(NAME, other)
    check("move_item: a board-create board reads issue letter s (its items are <board>#N), its board address the public one", made.issue_letter == "s" and made.local_letter == "s" and made.board_url == PUB, (made.issue_letter, made.board_url))

    # ---- 2. the board running on it
    check("a base_url with no host does not replace a local board address", all(read(made_toml(base=b))["instance"]["board_url"] == LOCAL for b in ("https://", "http://", "https:///x")))
    check("a name that only starts with 127. is not a local address; 127.1 and the 127/8 block, localhost, ::1, 0.0.0.0 are",
          read(made_toml(board_url="http://127.0.0.1.example.org"))["instance"]["board_url"] == "http://127.0.0.1.example.org"
          and all(read(made_toml(board_url=u))["instance"]["board_url"] == PUB for u in ("http://127.1:8060", "http://127.9.9.9", "http://localhost:8060", "http://[::1]:8060", "http://0.0.0.0:8060")))
    cfg = read(made_toml()); _cfg.CFG.clear(); _cfg.CFG.update(cfg); _inst.BOARD_URL = cfg["instance"]["board_url"]
    _cfg.CFG.setdefault("web", {})["path_prefix"] = NAME
    sid = f"s{N}"
    (T / f"store/s/{N}.json").write_text(json.dumps({"id": sid, "subject": "[home] a", "status": "open", "metadata": {"project": "projects/alpha", "owner": "home-here"}}))
    check("shown: the item is <board name>#N, its page /items/N", G.shown(sid) == f"{NAME}#{N}" and G.href_id(sid) == str(N), (G.shown(sid), G.href_id(sid)))
    forms = [str(N), f"#{N}", f"{NAME}#{N}", f"{NAME}#{sid}", sid, f"#{sid}", f"board#{N}"]
    got = {f: reads(f) for f in forms}
    check("N, #N, <name>#N, the old <name>#sN, sN and #sN all read as the one stored id", all(v == sid for v in got.values()), got)
    link = G.item_link(_inst.BOARD_URL, sid)
    check("the item's link starts at the public address and names the item by its number", link == f"{PUB}/{NAME}/items/{N}", link)
    out = _mw._link_ids(f"done {sid} and {NAME}#{N}")
    check("a tool reply writes <name>#N, linked at the public address, and never #sN or a local address",
          f"[{NAME}#{N}]({PUB}/{NAME}/items/{N})" in out and f"#s{N}" not in out and "127.0.0.1" not in out, out)
    check("the same text with the old form stored is unlinked to the id", _mw._unlink_ids(out).replace(f"{NAME}#{N}", sid) == f"done {sid} and {sid}", _mw._unlink_ids(out))
    page = f'<a href="{link}">{NAME}#{N}</a> text'
    check("a canvas whose first part links the item as the board writes it counts as that item's link", _cp.item_links(page, G.board_base(_inst.BOARD_URL)) == [N], _cp.item_links(page, G.board_base(_inst.BOARD_URL)))

    print(f"{len(ran) - len(fails)}/{len(ran)} checks passed")
    sys.exit(1 if fails else 0)


_parts.main(__file__, "id_lookups", [("id_forms", part_id_forms, []), ("id_writers", part_id_writers, []), ("dev_ids", part_dev_ids, []), ("board_made", part_board_made, [])])
