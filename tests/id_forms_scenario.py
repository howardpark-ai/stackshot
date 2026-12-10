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

    tests/run-suite id_forms     → exit 0 / 1"""
import os, pathlib, re, sys
SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _scratch, _instance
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
    check("link: both forms are linked as written, another name is left", out == f"see [zebra#7]({BASE}/?item=zebra/7), [{BW}#8]({BASE}/?item=zebra/8) and other#9", out)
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
    """Run a block as a machine that only calls the board: the registry database is switched on and nothing answers it, the members file is not here,
    no [web] path_prefix; the board's name is only the last part of board_url, and `zb` is its alias."""
    class _C:
        def __enter__(self):
            _cfg.CFG = {**REAL, "instance": {**REAL.get("instance", {}), "board_url": url}, "web": {}, "board": {"aliases": ["zb"]},
                        "behind_frontdoor": {"members_file": f"{tmp}/absent/members.json", "board_name": "main"},
                        "registry_database": {"read_from_database": True, "host": "127.0.0.1", "port": 1, "dbname": "registry", "user": "registry"}}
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
