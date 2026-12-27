"""Scenario test for the old single-board id form (the word for the board, a hash and a number, no board name before the hash) — fixture data, no live store, no network.

Covers: the reading (`found` leaves code spans, fences and words that end in the old word; `fix` takes a link's board, else the item's own, and leaves an id nothing names); a session's create and update that
write the form are refused with the form to write and the shown id of the item, a named id and a script's write are not; an update that leaves a field alone is not refused for an id that field holds;
a canvas add and update refuse the form, and a revision that leaves an id the page held is saved; the sweep's server write (/client/bare-board-id) corrects an open item and a canvas, leaves a closed
item, refuses a machine not in [model] rebullet_machines; the report's dry run counts and writes nothing, its --apply posts one write per item and canvas.

    tests/run-suite bare_board_id        -> exit 0 / 1"""
from _create_env import *
from fastmcp.exceptions import ToolError
from stackshot.core import board_names as _bn, config as _cfg
from stackshot.model import bare_board_id as bbi
from stackshot.service import writes as _writes, canvas_write as cw, bare_id_write as biw

OWN, OTHER = "alpha-dev", "beta-dev"
OLD = lambda n: "board" + "#" + str(n)          # the old form, built so this file never spells it
_bn._own_name = lambda: OWN
_cfg.CFG.setdefault("canvas", {})["write"] = True
_cfg.CFG.setdefault("model", {})["rebullet_machines"] = ["testbox"]
FAULT = "the old single-board id form"

# 1. the reading
check("found: the form is found, once each", bbi.found(f"see {OLD(5)} and {OLD(5)} and {OLD(7)}") == [OLD(5), OLD(7)])
check("found: a code span, a fence and a longer word are left", bbi.found(f"`{OLD(5)}` and\n```\n{OLD(6)}\n```\n {"dash" + OLD(5)} {OWN}#5 x{OLD(9)}") == [])
t, a, b = bbi.fix(f"[{OLD(12)}]({BOARD}/?item={OTHER}/12) and {OLD(3)}", OWN)
check("fix: a link names the board; the rest takes the own name", t == f"[{OTHER}#12]({BOARD}/?item={OTHER}/12) and {OWN}#3" and (a, b) == (1, 1), t)
t, a, b = bbi.fix(f'<a href="{BOARD}/?item={OTHER}/12">{OLD(12)}</a> {OLD(4)}', "")
check("fix: an anchor's words too; no own name leaves the plain id", t == f'<a href="{BOARD}/?item={OTHER}/12">{OTHER}#12</a> {OLD(4)}' and (a, b) == (1, 0), t)
t, a, b = bbi.fix(f"[{OLD(12)}]({BOARD}/{OTHER}/items/12) and {OLD(3)}", OWN)
check("fix: an item's own address names the board too", t == f"[{OTHER}#12]({BOARD}/{OTHER}/items/12) and {OWN}#3" and (a, b) == (1, 1), t)
t, a, b = bbi.fix(f"[{OLD(12)}]({BOARD}/?item={OTHER}/13)", OWN)
check("fix: a link to another number names nothing, the own name stands", t.startswith(f"[{OWN}#12]") and (a, b) == (0, 1), t)

# 2. create and update, a session's write
with _writes.session_write():
    out, e = attempt(lambda: mk(subject=f"[home] decide {OLD(5)} first", description="- Goal: the work is decided\n- Done when decided"))
    check("create: a session's subject with the form is refused, naming the right form", not created(out) and FAULT in e and f"{OWN}#5" in e, e)
    out, e = attempt(lambda: mk(description=f"- Goal: follows {OLD(5)}\n- Done when decided"))
    check("create: a description with the form is refused", not created(out) and FAULT in e, e)
    out, e = attempt(lambda: mk(description="- Goal: the work is decided\n- Done when decided", wait_reason=f"waiting on the outcome of {OLD(5)}"))
    check("create: a wait_reason with the form is refused", not created(out) and FAULT in e, e or out)
    out, e = attempt(lambda: mk(description=f"- Goal: follows {OWN}#5\n- Done when decided"))
    check("create: the named id is created", created(out), e or out)
    out, e = attempt(lambda: mk(description=f"- Goal: follows `{OLD(5)}`\n- Done when decided"))
    check("create: the form in a code span is created", created(out), e or out)
out, e = attempt(lambda: mk(description=f"- Goal: follows {OLD(5)}\n- Done when decided"))
check("create: a write that is no session's own call is not judged", created(out), e or out)

item(1, next=f"Oliver: read {OLD(5)}", ask=f"Decide: {OLD(2)} · Recommend: yes · Stakes: none · By: no date")
with _writes.session_write():
    out, e = attempt(lambda: upd(1, description=f"- Goal: follows {OLD(8)}\n- Done when decided"))
    check("update: a description with the form is refused, naming the item's shown id", FAULT in e and f"{OWN}#8" in e and "problems" not in out, e or out)
    check("update: nothing was written", rd(1)["description"] == DESC, rd(1)["description"])
    out, e = attempt(lambda: upd(1, description="- A decision on the home-brain work\n- Done when decided, and then reported"))
    check("update: a field the call leaves alone is not judged (an old id in next stays)", FAULT not in e and OLD(5) in rd(1)["metadata"]["next"], e or out)
    out, e = attempt(lambda: upd(1, next=f"Oliver: read {OLD(5)} and answer"))
    check("update: an id the stored field already holds does not refuse the call", FAULT not in e, e)
    out, e = attempt(lambda: upd(1, next=f"Oliver: read {OLD(6)}"))
    check("update: a new one in next is refused", FAULT in e, e or out)

# 3. canvas
def page(n, body=""):
    return f'<!doctype html><html><head><meta charset=utf-8><title>t</title></head><body><a href="{BOARD}/items/a{n}">{OWN}#{n}</a>{body}</body></html>'
def canv(f, *a):
    try: return f(*a), ""
    except ToolError as e: return None, str(e)
r, e = canv(cw.add, page(1, f"<p>{OLD(5)}</p>"))
check("canvas add: a page with the form is refused, naming the right form", r is None and FAULT in e and f"{OWN}#5" in e, e)
r, e = canv(cw.add, page(1, f'<p><a href="{BOARD}/?item={OTHER}/5">{OLD(5)}</a></p>'))
check("canvas add: the link's words are refused too", r is None and FAULT in e, e)
r, e = canv(cw.add, page(1, f"<p>{OWN}#5</p>"))
check("canvas add: a named id passes", r is not None, e)
n = r[0]
r, e = canv(cw.update, n, page(1, f"<p>{OLD(6)}</p>"))
check("canvas update: a new one is refused", r is None and FAULT in e, e)

# 3b. an old page with no item link in its first part: the sweep revises it, a session's add and update still refuse it
def nolink(body): return f"<!doctype html><html><head><meta charset=utf-8><title>t</title></head><body><p>no link here</p>{body}</body></html>"
r, e = canv(cw.add, nolink(f"<p>{OWN}#5</p>"))
check("canvas add: a page with no item link is still refused", r is None and "no item link in its first part" in e, e)
m = canv(cw.add, page(3, f"<p>{OWN}#5</p>"))[0][0]
old_text = nolink(f"<p>{OLD(5)} and {OLD(9)}</p>")
data = old_text.encode()
rec1 = cw._c.read(m)
item_was = rec1["item"]
when, vid = cw._now(rec1)
rec1["versions"] = [*rec1["versions"], {"id": vid, **rec1["current"], "title": rec1["title"], "item": rec1["item"]}]
rec1["current"] = cw._entry(data, when, "old")
cw._save(rec1, data)           # an old page, saved before the rule: no item link, the old form
r, e = canv(cw.update, m, old_text)
check("canvas update: a page with no item link is refused for a session", r is None and "no item link in its first part" in e, e)
out, e = attempt(lambda: biw.write({"canvas": m, "sender": "sweeper"}, "testbox"))
check("write: a canvas with no item link has its old ids written", isinstance(out, dict) and out.get("action") == "set" and not e, (out, e))
now_text = cw.read_page(m)
check("write: the ids carry the board name and the record keeps its item", OLD(5) not in now_text and f"{OWN}#5" in now_text and f"{OWN}#9" in now_text and cw._c.read(m)["item"] == item_was, now_text)
r, e = canv(lambda: cw.update(m, nolink(f"<p>{OLD(7)}</p>"), "", "sweeper", keep_item=True))
check("the flag skips only the link check: a new old-form id is still refused", r is None and FAULT in e, e)
r, e = canv(lambda: cw.update(m, nolink("<p>x</p>" * 1_000_000), "", "sweeper", keep_item=True))
check("the flag skips only the link check: the size limit holds", r is None and "limit" in e, e)

# 4. the sweep's write
item(2, desc=f"- Follows {OLD(5)}\n- See [{OLD(9)}]({BOARD}/?item={OTHER}/9)", next=f"Oliver: read {OLD(5)}", steps=[{"text": f"read {OLD(5)}", "status": "open", "by": "home-front", "at": now0}])
item(3, status="completed", desc=f"- Follows {OLD(5)}\n- Done")
before3 = raw(3)
out, e = attempt(lambda: biw.write({"item": "a2", "sender": "sweeper"}, "testbox"))
r = rd(2)
check("write: an open item's texts are corrected (the link's board, else the own name)", f"{OTHER}#9" in r["description"] and f"{OWN}#5" in r["description"] and OLD(5) not in r["metadata"]["next"]
      and OLD(5) not in r["metadata"]["steps"][0]["text"] and OLD(9) not in r["description"], (e, r))
check("write: the reply counts them", isinstance(out, dict) and out.get("action") == "set" and out.get("via_link") == 1 and out.get("via_own", 0) >= 3, out)
out, e = attempt(lambda: biw.write({"item": "a2", "sender": "sweeper"}, "testbox"))
check("write: a second run finds nothing to correct", isinstance(out, dict) and out.get("action") == "already", (out, e))
out, e = attempt(lambda: biw.write({"item": "a3", "sender": "sweeper"}, "testbox"))
check("write: a closed item is left alone", "not open" in e and raw(3) == before3, e)
out, e = attempt(lambda: biw.write({"item": "a2", "sender": "sweeper"}, "elsewhere"))
check("write: a machine outside [model] rebullet_machines is refused", "rebullet_machines" in e, e)
out, e = attempt(lambda: biw.write({"canvas": n, "sender": "sweeper"}, "testbox"))
check("write: a canvas with nothing to correct is already", isinstance(out, dict) and out.get("action") == "already", (out, e))

# 5. the report
from stackshot.tools import bare_board_id_report as rep
item(4, desc=f"- Follows {OLD(5)}\n- Done when decided", next="Oliver: read it")
class _B:
    store = T / "store"; state = T / "state"; name = OWN; main = True; config = ""
rep._boards.listing = lambda: ([_B()], []); rep._boards.board_name_of = lambda b: OWN
snap = raw(4)
res = rep.read()
row = res["boards"][0]
check("report: an open item with the form is listed, a closed one is not", "a4" in [i["id"] for i in row["items"]] and "a3" not in [i["id"] for i in row["items"]] and row["fixable"] == row["ids"], row)
check("report: the lines show ids and counts, never the text", OLD(5) not in "\n".join(rep.lines(res)))
import io, contextlib
buf = io.StringIO()
with contextlib.redirect_stdout(buf): code = rep.main([])
check("report: the dry run exits 0 and writes nothing", code == 0 and raw(4) == snap and "DRY RUN" in buf.getvalue(), buf.getvalue())
posts = []
def post(what, body, timeout=0):
    posts.append((what, body)); return 200, {"action": "set", "via_link": 0, "via_own": 1}
buf = io.StringIO()
with contextlib.redirect_stdout(buf): code = rep.main(["--apply", "--board", OWN], post=post)
check("report: --apply posts one write per item", code == 0 and posts and all(w == "bare-board-id" for w, _ in posts) and any(b.get("item") == "a4" for _, b in posts), (posts, buf.getvalue()))
with contextlib.redirect_stderr(io.StringIO()): code = rep.main(["--apply"], post=post)
check("report: --apply without --board is refused", code == 1)
# 6. a stored old-form id on a board made with its own name, which never wrote the form: it names another board's item, so no matcher of stored text reads it
from stackshot.github import ghsync as _gh
from stackshot.model import ids as _ids, model_guards as _mg
from stackshot.router import router as _router, router_live as _live
_cfg.CFG.setdefault("github", {}).update({"issues_letter": "a", "issue_ids": False})
told = {}
telling._close_notices = lambda by_sid, *a, **k: told.update(by_sid) or []
item(5, status="completed")
item(6, next=f"Oliver: as picked at {OLD(5)}", desc=f"- Picked at {OLD(5)}\n- Done when decided")
item(7, desc=f"- Follows {OWN}#5\n- Done when decided")


def named_by_close():
    told.clear()
    telling.tell_close_mentions("a5", "done", "", "")
    return sorted({g for rows in told.values() for g, _i in rows} & {"a6", "a7"})


def rows():
    cx = _router.Context.__new__(_router.Context)
    cx.items = [{**rd(i), "gid": f"a{i}"} for i in (5, 6)]
    forms = {k: t for t in cx.items for k in (t["gid"], *_gh.id_forms(_gh.shown(t["gid"])))}
    return sorted(forms)


door = _cfg.CFG.setdefault("behind_frontdoor", {})
door["board_name"] = OWN
check("own-named board: a close is told to the item naming it by the board's name, not by the old form", named_by_close() == ["a7"], told)
check("own-named board: the index of items has no old-form spelling", OLD(5) not in rows() and f"{OWN}#5" in rows(), rows())
check("own-named board: a stored line deferring to the old form names no item", _mg.deferral_refs(f"after {OLD(5)} lands") == [] and _mg.deferral_refs(f"after {OWN}#5 lands"), _mg.deferral_refs(f"after {OLD(5)} lands"))
check("own-named board: a typed id and a message's id still read the old form", _ids._norm_id(OLD(5)) == "a5" and [m.group(0) for m in _ids._ITEM_REF.finditer(f"see {OLD(5)}")] == [OLD(5)])
check("own-named board: a notice's bare #N is spelled with the board's name", f"{OWN}#5" in _live._item_refs_loose("see #5"), _live._item_refs_loose("see #5"))
from stackshot.audit import wait_loops as _loops
from stackshot.waits import wait_end as _wend, wait_loop as _wloop
looked = _loops.by_shown_of({"a5": "open"})
for why, refs in (("a step's wait in words", _wloop.waits_on(f"wait for {OWN}#5 to land")), ("a deferral", [r for _l, rs in _mg.deferral_refs(f"after {OWN}#5 lands") for r in rs]),
                  ("a wait's end", [r for _l, rs in _wend._item_refs(f"waiting on {OWN}#5") for r in rs])):
    check(f"own-named board: {why} written with the board's name looks its item up", [looked.get(r) for r in refs] == ["a5"], (refs, looked))
glued = OLD(5) + chr(0x306F)      # a particle of a language that writes it against the word before
check("a new old-form id with a particle against it is found and corrected", bbi.found(glued) == [OLD(5)] and bbi.fix(glued, OWN)[0] == f"{OWN}#5" + chr(0x306F), (bbi.found(glued), bbi.fix(glued, OWN)))
check("an id with an ASCII letter against it is no id", bbi.found(OLD(5) + "x") == [])
sys.path.insert(0, os.path.join(STACK, "tools"))
import move_item as _move
check("a move rewrites a mention with a particle against it", [m.group(1) for m in _move.id_regex(("board",)).finditer(glued)] == ["5"] and not _move.id_regex(("board",)).search(OLD(5) + "x"))
for why, set_up in (("the first board", lambda: door.update(board_name="main")), ("a board with no name of its own", lambda: door.pop("board_name")),
                    ("a board numbered by its issues", lambda: (door.update(board_name=OWN), _cfg.CFG["github"].update(issue_ids=True)))):
    set_up()
    check(f"{why}: the old form is its own, and a close is told to both", named_by_close() == ["a6", "a7"] and OLD(5) in rows(), (told, rows()))
finish("the old single-board id form")
