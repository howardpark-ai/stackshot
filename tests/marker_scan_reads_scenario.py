#!/usr/bin/env python3
"""The scans that look for a marked item and the passes that walk the open items take their items from the cached reader of the board (service/items.py), with the results the file by file walk gave.

Fixture board in a scratch folder; no live store, no network, no server socket.

  1  each scan and each pass gives what the walk it replaced gave, on a board with closed, held, test, old-form and unreadable items and items that only name a mark in their text
  2  a change after the first read is seen: a write in place that keeps the size and the modification time, and a replacement made by another process
  3  the checks of 2 can fail: with the reader's `stat` held at what it was before the write (a cache serving stale data), every scan and pass answers as before the write
  4  the consent end does not take an anchor off over an item file it cannot read
"""
import json
import logging
import os
import pathlib
import re
import subprocess
import sys
import time
import types

import _instance
import _scratch

STACK = str(pathlib.Path(__file__).resolve().parent.parent)
tmp = _scratch.mkdtemp(prefix="markreads-")
T = pathlib.Path(tmp)
toml = _instance.apply(_instance.base_toml())
toml, n = re.subn(r'(?m)^session_links = "[^"]*"', 'session_links = ""', toml)
assert n == 1
for key, val in (("repo", f"{tmp}/store"), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/store/board.md"), ("brain", f"{tmp}/brain"),
                 ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"), ("project_touch", f"{tmp}/touch"), ("rules", f"{tmp}/RULES.md")):
    toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml)
    assert n == 1, key
(T / "stackshot.toml").write_text(toml, encoding="utf-8")
os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off", STACKSHOT_FLEET_DIR=f"{tmp}/fleet")
os.environ.pop("STACKSHOT_URL", None)
for d in ("store/a", "fleet", "state", "brain/projects"):
    (T / d).mkdir(parents=True)
(T / "store/projects.json").write_text(json.dumps({"pages": {}}))
(T / "store/anchors.json").write_text("{}")
sys.path.insert(0, STACK)
logging.disable(logging.INFO)

from stackshot.web import server as _server  # noqa: F401  (the server's import installs the services' hooks)
from stackshot.core import filecache as FC
from stackshot.core import store as CS
from stackshot.service import autospawn as AS
from stackshot.service import caller_pass as CP
from stackshot.service import consent_end as CE
from stackshot.service import consent_twin as CT
from stackshot.service import contacts as CO
from stackshot.service import create as CR
from stackshot.service import green_tick as GT
from stackshot.service import handoff as HO
from stackshot.service import item_open as IO
from stackshot.service import item_sync as IS
from stackshot.service import job_gap as JG
from stackshot.service import member_scope as MS
from stackshot.service import request_item as RI
from stackshot.service import sent_match as SM
from stackshot.service import stall_alarm as SA
from stackshot.service import stall_tick as ST
from stackshot.service import stamp as SP
from stackshot.service import store as SS
from stackshot.service import telling as TE
from stackshot.service import terminal_prompt as TP
from stackshot.service import wakes as WK
from stackshot.service.items import open_items
from stackshot.service.store import _legacy_needs, _load
from stackshot.model.item import is_open, meta_of

ran, fails = [], []


def check(name, cond, got=None):
    ran.append(name)
    if not cond:
        fails.append(name)
        print(f"FAIL {name}" + (f": {str(got)[:400]}" if got is not None else ""))


# ---------------------------------------------------------------- the board: the same files and sizes in both versions, other contents
PROJECT = "projects/alpha"
ANCHOR = "https://example.com/doc{}"


def board(v):
    """{number: item}. `v` is 1 or 2: each scan answers differently for the two."""
    one, other = ("a", "b") if v == 1 else ("b", "a")

    def item(n, status="open", **meta):
        return {"id": str(n), "subject": f"item {n} v{v}", "status": status, "updated": 100 + v, "state_updated": 100 + v, "metadata": {"project": PROJECT, **meta}}

    out = {
        1: item(1, caller_key=f"key{v}"),
        2: item(2, item_open=f"marker{v}", contact="cse_e3" if one == "a" else "cse_e4"),
        3: item(3, request={"digest": f"digest{v}"}, contact="cse_e4" if one == "a" else "cse_e3"),
        4: item(4, "completed", request={"digest": f"closed{v}"}, contact="cse_e3", caller_key=f"gone{v}", item_open=f"gone{v}", terminal_prompt="cse_e1", consent_twin="shared#4", state="your-step"),
        5: item(5, terminal_prompt="cse_e1" if one == "a" else "cse_e2"),
        6: item(6, terminal_prompt="cse_e1" if other == "a" else "cse_e2"),
        7: item(7, consent_twin="shared#1" if one == "a" else "others#9", consent_twin_anchor="added", wait_anchor=ANCHOR.format(v)),
        8: item(8, consent_twin="shared#1" if other == "a" else "shared#9"),
        9: item(9, state="your-step", step=f"Send the email to person{v}@example.com", contact="old-name" if v == 1 else "new-name"),
        10: item(10, wait_kind="anchor", wait_anchor=ANCHOR.format(v), phase="waiting", waits_on="anchor"),
        11: item(11, test=True, caller_key=f"test{v}", item_open=f"test{v}", request={"digest": "test"}),
        12: item(12, needs="decision", agent="alpha-main", hold=True, next=f"alpha-main: waits for PR 1{v}"),
        14: item(14, note=f'names "caller_key" "item_open" "request" "terminal_prompt" "consent_twin" "your-step" v{v}'),
    }
    out[14]["metadata"]["note"] += f' "job_gap" "item_sync" v{v}'
    out[14]["description"] = out[14]["metadata"]["note"]
    for n, meta in {2: {"item_sync": f"sync{v}"}, 4: {"item_sync": f"gone{v}", "job_gap": "timer: code"},
                    5: {"job_gap": "timer: code" if one == "a" else "timer: none"}, 6: {"job_gap": "timer: code" if other == "a" else "timer: none"}}.items():
        out[n]["metadata"].update(meta)
    for n in (4, 5 if one == "a" else 6):       # a closed item and one open item that names it
        out[n]["description"] = f"after {CE._gh.shown('a4')} v{v}"
    for n in (1, 4):      # a wake on an open item and on a closed one
        out[n]["metadata"]["wake"] = f"2030-01-0{v}"
    for n in (2, 4):      # a mover that has done a step of an open item and of a closed one
        out[n]["metadata"].update(mover=f"mover-{one}", steps=[{"text": f"mover-{one}: did it", "status": "done"}])
    return out


def path(n):
    return T / "store/a" / f"{n}.json"


def texts(v):
    """Each file of the board as text, both versions padded to one length."""
    pair = [{n: json.dumps(it) for n, it in board(x).items()} for x in (1, 2)]
    return {n: s + " " * (max(len(pair[0][n]), len(pair[1][n])) - len(s)) for n, s in pair[v - 1].items()}


def write_in_place(v):
    """The same inode, size and modification time: only the change time tells the write."""
    for n, s in texts(v).items():
        st = os.stat(path(n)) if path(n).exists() else None
        path(n).write_text(s, encoding="utf-8")
        if st is not None:
            assert os.stat(path(n)).st_size == st.st_size, n
            os.utime(path(n), ns=(st.st_atime_ns, st.st_mtime_ns))


def replace_by_another_process(v):
    code = "import json,os,sys\nfor p,s in json.load(sys.stdin):\n    open(p+'.new','w',encoding='utf-8').write(s); os.replace(p+'.new',p)\n"
    subprocess.run([sys.executable, "-c", code], input=json.dumps([[str(path(n)), s] for n, s in texts(v).items()]), text=True, check=True)


# ---------------------------------------------------------------- the walks as they were
def walk(load=_load):
    for gid, p in CS._item_files():
        try:
            yield gid, p, load(gid)
        except Exception:
            continue


def old_open():
    return [(g, p, it) for g, p, it in walk() if is_open(it)]


def old_all():
    return list(walk())


def old_stored():
    """Each open item with the old forms read but not the project read through, as the hand-over audit read it."""
    out = []
    for gid, p in CS._item_files():
        try:
            it = json.loads(p.read_text(encoding="utf-8"))
        except Exception:
            continue
        if isinstance(it, dict) and is_open(it):
            _legacy_needs(it)
            out.append((gid, p, it))
    return out


def old_marked(mark):
    for gid, p in CS._item_files():
        try:
            if f'"{mark}"' not in p.read_text(encoding="utf-8"):
                continue
            it = _load(gid)
        except Exception:
            continue
        yield gid, it


def old_caller():
    out = {}
    for gid, it in old_marked("caller_key"):
        fp = str(meta_of(it).get("caller_key") or "")
        if is_open(it) and fp:
            out.setdefault(fp, []).append((gid, it))
    return out


def old_item_open():
    return [(g, str(meta_of(it)["item_open"])) for g, it in old_marked("item_open") if is_open(it) and str(meta_of(it).get("item_open") or "") and str(meta_of(it).get("project") or "") == PROJECT]


def old_filed():
    return [(g, it) for g, it in old_marked("request") if isinstance(meta_of(it).get("request"), dict)]


def old_terminal():
    return [g for g, it in old_marked("terminal_prompt") if is_open(it) and str(meta_of(it).get("terminal_prompt") or "") and TP._terminal_same(str(meta_of(it)["terminal_prompt"]), "cse_e1")]


def old_send_steps():
    return [g for g, it in old_marked("your-step") if is_open(it) and SM.is_send_step(it)]


def old_twins():
    out = []
    for gid, it in old_marked(CT.MARK):
        head, _, tail = str(meta_of(it).get(CT.MARK) or "").partition("#")
        if is_open(it) and head == "shared" and tail:
            out.append(CE._gh.shown(gid))
    return out


def old_job_gap():
    return [g for g, it in old_marked("job_gap") if is_open(it) and str(meta_of(it).get("job_gap") or "") == "timer: code"]


def old_item_sync():
    return [(g, str(meta_of(it)["item_sync"]), str(meta_of(it).get("project") or "")) for g, it in old_marked("item_sync") if is_open(it) and str(meta_of(it).get("item_sync") or "")]


def old_load_open():
    return [[g, it if is_open(it) else None] for g, _p, it in old_all()]


def similar_stored():
    """The items the create reply's similar-items note is made from."""
    seen = []
    during([(CR._sim, "_similar_note", lambda gid, subject, project, stored, *a, **k: seen.extend(stored) or "")], lambda: CR.similar_note("a99", "wire the reader cache", PROJECT))
    return plain(seen)


def old_similar():
    out = []
    for g, p in CS._item_files():
        try:
            out.append([g, json.loads(p.read_text(encoding="utf-8"))])
        except Exception:
            continue
    return out


def mentions_seen():
    """The open items a close of a4 finds naming it."""
    seen = []
    during([(TE._item_read, "_model_of", lambda it: seen.append(it["gid"]) or types.SimpleNamespace(mover="")), (TE, "notice_to", lambda m: [])],
           lambda: TE.tell_close_mentions("a4", "done", "why", ""))
    return seen


def old_mentions():
    return [g for g, _p, it in old_open() if g != "a4" and CE._gh.shown("a4") in str(it.get("description") or "")]


def old_open_twin():
    for gid, p in CS._item_files():
        text = p.read_text(encoding="utf-8")
        if CT.MARK in text:
            it = json.loads(text)
            if is_open(it) and str(meta_of(it).get(CT.MARK) or "") == "shared#1":
                return gid
    return ""


def old_added_by_a_twin(v=1):
    want = CT._watching.anchor_key(ANCHOR.format(v))
    for _gid, p in CS._item_files():
        text = p.read_text(encoding="utf-8")
        if CT.ANCHOR_MARK not in text:
            continue
        it = json.loads(text)
        m = meta_of(it)
        if is_open(it) and m.get(CT.ANCHOR_MARK) == "added" and str(m.get("project") or "") == PROJECT and CT._watching.anchor_key(str(m.get("wait_anchor") or "")) == want:
            return True
    return False


def old_waits_on(v=1):
    want = CE._watching.anchor_key(ANCHOR.format(v))
    for gid, _p, it in old_open():
        if gid != "a7" and want in {CE._watching.anchor_key(a) for a in CE._watching.watched_anchors(dict(it, gid=gid))}:
            return True
    return False


# ---------------------------------------------------------------- what each pass does with the items, seen at the first thing it hands each one to
_SWAPPED = []


def swap(mod, name, value):
    _SWAPPED.append((mod, name, getattr(mod, name)))
    setattr(mod, name, value)


def unswap(upto=0):
    while len(_SWAPPED) > upto:
        mod, name, value = _SWAPPED.pop()
        setattr(mod, name, value)


def during(swaps, fn):
    mark = len(_SWAPPED)
    try:
        for mod, name, value in swaps:
            swap(mod, name, value)
        return fn()
    finally:
        unswap(mark)


def plain(x):
    return json.loads(json.dumps(x, default=str))


def wake_rows():
    return plain([[g, it, at] for g, _p, it, at in WK.wake_rows()])


def read_file(p):
    return json.loads(pathlib.Path(p).read_text(encoding="utf-8"))


def tick_stall():
    seen = []
    during([(ST._stallsvc, "stall_on", lambda now=None: True), (ST._handoff, "handoff_paused", lambda: False), (ST._stallsvc, "STALL_LAST", [0.0]), (ST._queued, "enabled", lambda: False),
            (ST._stallsvc, "stall_save", lambda *a, **k: None), (ST._stall, "not_due", lambda it, *a: seen.append(it) or True)], lambda: ST._stall_pass(time.time()))
    return plain(seen)


def tick_alarm():
    seen = []
    during([(SA._watch, "holding", lambda: False), (SA._ro, "is_read_only", lambda: False), (SA, "alarm_on", lambda: True), (SA._stallsvc, "stall_on", lambda now=None: True),
            (SA, "alarm_save", lambda d: None), (SA, "meta_of", lambda it: seen.append(it) or {})], lambda: SA._alarm_pass(time.time()))
    return plain(seen)


def tick_next_flags():
    seen = []
    during([(GT._stall, "not_due", lambda it, *a: seen.append(it) or True)], lambda: GT._next_flags(time.time(), {"flags": {}}))
    return plain(seen)


def tick_phase():
    seen = []
    during([(SP._ro, "is_read_only", lambda: False), (SP, "_stamp_values", lambda gid, it: seen.append([gid, it]) or ("", "")), (SP, "_stamp_pair", lambda meta: {"phase": None, "waits_on": None})], SP._phase_sweep)
    return plain(seen)


def tick_handoff():
    seen = []
    during([(HO, "handoff_on", lambda: True), (HO, "handoff_paused", lambda: False), (HO, "handoff_env", lambda now: types.SimpleNamespace()), (HO._ho, "plan", lambda items, env: seen.append(items) or []),
            (HO, "handoff_exec", lambda *a, **k: [])], lambda: HO.handoff_tick(time.time()))
    return plain(seen)


def tick_orphan():
    seen = []
    during([(HO._cfg, "audit_orphan_handover", lambda: "report"), (HO, "_sessions_index", lambda: {"x": {}}), (HO._succ, "plan", lambda items, *a, **k: seen.append(items) or [])],
           lambda: HO.orphan_handover())
    return plain(seen)


def contact_pass(fn, *a):
    def run():
        seen = []
        during([(CO, "_contact_set", lambda gid, new, was, why: seen.append([gid, new, was, why]) or True), (CO, "_main_agent_without", lambda project, name: "")], lambda: fn(*a))
        return seen
    return run


def consent_end_call():
    status, body = during([(CE._ask, "enforce_from", lambda: 1), (CE._cfg, "board_kind", lambda: "personal"), (CE._members, "first", lambda: types.SimpleNamespace(name="m")),
                           (CE._cross, "_is_member", lambda *a: True), (CE._recycle, "registered_on", lambda *a: True), (CE, "_live", lambda: False)],
                          lambda: CE.end_twins("box", {"board": "shared", "sender": "m", "active": []}, None, None))
    return body.get("would_end") if status == 200 else (status, body)


def marker_scans():
    """{name: (the scan now, the scan as it was)}"""
    return {
        "caller_pass._marked_items": (lambda: plain(CP._marked_items()), lambda: plain(old_caller())),
        "item_open._itemopen_open_items": (lambda: IO._itemopen_open_items(PROJECT), old_item_open),
        "request_item._filed": (lambda: plain(RI._filed()), lambda: plain(old_filed())),
        "terminal_prompt._terminal_open_items": (lambda: TP._terminal_open_items("cse_e1"), old_terminal),
        "sent_match._views": (lambda: [[v["gid"], v["step"], v["since"]] for v in SM._views()], lambda: [[g, meta_of(_load(g))["step"], float(_load(g)["state_updated"])] for g in old_send_steps()]),
        "consent_end.end_twins": (consent_end_call, old_twins),
        "consent_twin._open_twin": (lambda: CT._open_twin("shared#1"), old_open_twin),
        "consent_twin._added_by_a_twin": (lambda: [CT._added_by_a_twin(ANCHOR.format(v), PROJECT) for v in (1, 2)], lambda: [old_added_by_a_twin(v) for v in (1, 2)]),
        "job_gap._jobgap_open_items": (lambda: JG._jobgap_open_items("timer: code"), old_job_gap),
        "item_sync._itemsync_open_items": (IS._itemsync_open_items, old_item_sync),
        "store._load_open": (lambda: plain([[g, SS._load_open(g)] for g, _p in CS._item_files()]), lambda: plain(old_load_open())),
        "create.similar_note": (similar_stored, old_similar),
        "telling.tell_close_mentions": (mentions_seen, old_mentions),
        "consent_end._waits_on": (lambda: [CE._waits_on(ANCHOR.format(v), "a7") for v in (1, 2)], lambda: [old_waits_on(v) for v in (1, 2)]),
    }


def passes():
    """{name: (the pass now, the pass with its reader put back to the walk it replaced)}"""
    def before(mod, fn, **readers):
        return lambda: during([(mod, name, value) for name, value in readers.items()], fn)

    op = lambda open_only=False: old_open() if open_only else old_all()
    out = {}
    for name, mod, fn, readers in (
            ("stall_tick._stall_pass", ST, tick_stall, {"_open_items": old_open}),
            ("stall_alarm._alarm_pass", SA, tick_alarm, {"_open_items": old_open}),
            ("green_tick._next_flags", GT, tick_next_flags, {"_open_items": old_open}),
            ("stamp._phase_sweep", SP, tick_phase, {"_open_items": old_open}),
            ("handoff.handoff_tick", HO, tick_handoff, {"_open_items": old_open}),
            ("handoff.orphan_handover", HO, tick_orphan, {"_readable_rows": lambda open_only=False: old_stored()}),
            ("contacts._contact_fall", CO, contact_pass(CO._contact_fall, "cse_e3", "retired"), {"_loaded_rows": op}),
            ("contacts._contact_follow_rename", CO, contact_pass(CO._contact_follow_rename, "old-name", "other-name"), {"_loaded_rows": op}),
            ("contacts._contact_backfill", CO, lambda: plain(CO._contact_backfill(dry=True)), {"_loaded_rows": op})):
        out[name] = (fn, before(mod, fn, **readers))
    for name, fn in (("wakes.wake_rows", wake_rows),
                     ("member_scope.held_names", lambda: [sorted(x) for x in MS.held_names(strict=True)]),
                     ("autospawn.started_counts", AS.started_counts)):
        out[name] = (fn, before(FC, fn, read_json_copy=read_file))
    return out


READERS = {**marker_scans(), **passes()}


def read_all(label):
    """Every reader's answer, each checked against the old walk's."""
    got = {}
    for name, (now, was) in READERS.items():
        new, old = now(), was()
        check(f"{label}: {name} gives what the walk it replaced gave", new == old, (new, old))
        got[name] = new
    return got


write_in_place(1)
(T / "store/a/13.json").write_text("{")
os.utime(T / "store/a/13.json")
time.sleep(0.3)      # a file written less than 200 ms ago is not kept

# ---------------------------------------------------------------- 4: a file that cannot be read
try:
    CE._waits_on(ANCHOR.format(2), "a7")
    raised = False
except ValueError:
    raised = True
check("the consent end's look for another waiter fails over a file it cannot read, as the walk did: no anchor is taken off on part of the board", raised)
(T / "store/a/13.json").unlink()

# ---------------------------------------------------------------- 1, 2 and 3
v1 = read_all("a first read")
check("…from kept files: the next read opens none", [g for g, _p, _i in open_items()] == ["a1", "a2", "a3", "a5", "a6", "a7", "a8", "a9", "a10", "a12", "a14"] and len(FC._DIRS[os.path.join(str(CS.STORE), "a")]) == 13,
      ([g for g, _p, _i in open_items()], {k: len(x) for k, x in FC._DIRS.items()}))
opened = []
for _ in range(2):
    SS._CLOSED.clear()
    during([(FC.json, "load", lambda f, _load_json=json.load: opened.append(f.name) or _load_json(f))], lambda: [SS._load_open(g) for g, _p in CS._item_files()])
check("_load_open of a kept file opens it no more", not opened, opened[:3])
one, two = SS._load_open("a1"), SS._load_open("a1")
one["metadata"]["caller_key"] = "changed by the caller"
check("_load_open gives each caller its own copy", one is not two and two["metadata"]["caller_key"] != one["metadata"]["caller_key"])
opened = []
during([(FC.json, "load", lambda f, _load_json=json.load: opened.append(f.name) or _load_json(f))], lambda: [READERS[n][0]() for n in ("wakes.wake_rows", "member_scope.held_names", "autospawn.started_counts")])
kept = [p for p in opened if p.startswith(str(CS.STORE / "a") + os.sep)]
check("the wake scan, the held names and the started counts open no kept item file", not kept, kept[:3])
opened = []
during([(WK.json, "load", lambda f, _load_json=json.load: opened.append(f.name) or _load_json(f))], lambda: WK.wake_row("a1", path(1)))
check("the wake pass's read under the item lock reads the file", str(path(1)) in opened, opened)
empty = [name for name, got in v1.items() if not got]
check("every reader has something to answer on this board", not empty, empty)

held = {str(path(n)): os.stat(path(n)) for n in board(1)}      # what a cache that missed the write would go by
write_in_place(2)
check("the write in place kept each file's inode, size and modification time", all((s.st_ino, s.st_size, s.st_mtime_ns) == (os.stat(p).st_ino, os.stat(p).st_size, os.stat(p).st_mtime_ns) for p, s in held.items()))
stale_os = types.SimpleNamespace(stat=lambda p, *a, **k: held.get(os.fspath(p)) or os.stat(p, *a, **k), path=os.path, fspath=os.fspath)
for name, (now, _was) in READERS.items():
    got = during([(FC, "os", stale_os)], now)
    check(f"with the write not seen, {name} answers as before it: the next check can fail", got == v1[name], (got, v1[name]))
v2 = read_all("after a write in place")
for name in READERS:
    check(f"after a write in place, {name} answers from the new files", v2[name] != v1[name], v2[name])

time.sleep(0.3)
read_all("kept again")
replace_by_another_process(1)
v3 = read_all("after another process replaced the files")
for name in READERS:
    check(f"after another process replaced the files, {name} answers from them", v3[name] != v2[name], v3[name])

if fails:
    print(f"\n{len(fails)} failures in {len(ran)} checks")
    sys.exit(1)
print(f"ok: marker_scan_reads scenario, {len(ran)} checks")
