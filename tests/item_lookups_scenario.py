"""Scenario tests for the lookups that find an item by the mark in its metadata (a job's failed run, a job gap, a terminal prompt, a consent check's twin and its anchor) and the two scans that only read
(the cue line of an update, the twins of one report). They read the board through the store's cached reader (service/items, core/store.read_items): made-up data in a temp store, no live store, no network,
no server socket.

  1  each lookup finds the items as they are stored: a held item is open, a closed one is found only where closed ones are asked for, a test item and a file that cannot be read are left out
  2  a second lookup with no write between opens no item file but the one that cannot be read
  3  a close is seen by the next lookup

    tests/run-suite item_lookups        -> exit 0 / 1"""
import json, logging, os, pathlib, re, sys, time
import _scratch, _instance

SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
tmp = _scratch.mkdtemp(prefix="itemlookups-"); T = pathlib.Path(tmp)
toml = _instance.apply(_instance.base_toml())
toml, n = re.subn(r'(?m)^session_links = "[^"]*"', 'session_links = ""', toml); assert n == 1
for key, val in (("repo", f"{tmp}/store"), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/store/board.md"), ("brain", f"{tmp}/brain"),
                 ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"), ("project_touch", f"{tmp}/touch"), ("rules", f"{tmp}/RULES.md")):
    toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
(T / "stackshot.toml").write_text(toml, encoding="utf-8")
os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off", STACKSHOT_FLEET_DIR=f"{tmp}/fleet"); os.environ.pop("STACKSHOT_URL", None)
for d in ("store/a", "store/b", "fleet", "state", "brain/projects"): (T / d).mkdir(parents=True)
(T / "store/projects.json").write_text(json.dumps({"pages": {}})); (T / "store/anchors.json").write_text("{}")
sys.path.insert(0, STACK); logging.disable(logging.INFO)

from stackshot.web import server      # noqa: E402,F401  installs the item readers' hooks
from stackshot.core import store as CS      # noqa: E402
from stackshot.service import consent_twin as CT, cue_note as CN, job_alert as JA, job_gap as JG, terminal_prompt as TP, twin_pass as TW      # noqa: E402

fails = []; ran = []
def check(name, cond, got=None):
    ran.append(name)
    if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:300]}" if got is not None else ""))

def put(ref, status="open", **meta):
    p = T / "store" / ref[0] / f"{ref[1:]}.json"
    part = p.with_name(f".{p.name}.new")
    part.write_text(json.dumps({"id": ref[1:], "subject": f"item {ref}", "status": status, "metadata": {"project": "projects/alpha", **meta}}), encoding="utf-8")
    os.replace(part, p)

def stored():      # every file that reads, numeric order, as stored
    out = []
    for gid, p in CS._item_files():
        try: it = json.loads(p.read_text(encoding="utf-8"))
        except (OSError, ValueError): continue
        if isinstance(it, dict) and not CS.is_test(it): out.append((gid, it))
    return out

opened = []; counting = [False]
def _hook(ev, args):
    if counting[0] and ev == "open" and isinstance(args[0], (str, bytes)):
        m = re.search(r"/store/([a-z])/(\d+)\.json$", os.fsdecode(args[0]))
        if m: opened.append(m.group(1) + m.group(2))
sys.addaudithook(_hook)
def opens(fn):
    opened.clear(); counting[0] = True
    try: fn()
    finally: counting[0] = False
    return sorted(opened)

PR = "https://github.com/o/r/pull/1"
marks = {"job_alert": "u@h", "job_gap": "t:c", "terminal_prompt": "alpha-main", CT.MARK: "other#1", CT.ANCHOR_MARK: "added", "wait_anchor": PR}
put("a1", **marks); put("a2", "completed", **marks); put("a3", hold=True, **marks); put("a10", test=True, **marks); put("b7", **marks)
(T / "store/a/13.json").write_text("{")
time.sleep(0.3)      # the cached reader keeps no file written less than 200 ms ago

lookups = {
    "the open failed-run items": (lambda: JA._jobalert_items("u@h", True), ["a1", "a3", "b7"]),
    "the closed failed-run items": (lambda: JA._jobalert_items("u@h", False), ["a2"]),
    "the open job-gap items": (lambda: JG._jobgap_open_items("t:c"), ["a1", "a3", "b7"]),
    "the open terminal-prompt items": (lambda: TP._terminal_open_items("alpha-main"), ["a1", "a3", "b7"]),
    "the open twin": (lambda: CT._open_twin("other#1"), "a1"),
    "the twin's anchor": (lambda: CT._added_by_a_twin(PR, "projects/alpha"), True),
}
for name, (fn, want) in lookups.items():
    check(f"{name}: found as stored", fn() == want, fn())
none = (JG._jobgap_open_items("no:mark"), CT._open_twin("no#1"), CT._added_by_a_twin(PR[:-1] + "2", "projects/alpha"))
check("a mark no open item carries finds none", none == ([], "", False), none)
check("the twin report pass reads every item as stored, closed ones included, in the store's order", TW._stored() == stored(), [g for g, _i in TW._stored()])

relay = {"mover": "alpha-main", "wait_kind": "relay"}
put("a1", wait_event="other news", **relay); put("b7", wait_event="more news", **relay)
time.sleep(0.3)
was = {"status": "open", "metadata": {**relay, "wait_event": "news"}}
def cue():
    return CN.note("a1", was, {"status": "open", "metadata": {"mover": "alpha-main"}})
check("the cue line names the mover's other open item on a relay wait, not the item itself", f"{CN._gh.shown('b7')} (relay" in cue() and f"{CN._gh.shown('a1')} (" not in cue(), cue())

for name, fn in (*((n, f) for n, (f, _w) in lookups.items()), ("the twin report pass", TW._stored), ("the cue line", cue)):
    fn()
    check(f"{name}: a second read opens no item file but the one that cannot be read", opens(fn) in ([], ["a13"]), opens(fn))

put("a3", "completed", **marks)
after = (JG._jobgap_open_items("t:c"), TP._terminal_open_items("alpha-main"), JA._jobalert_items("u@h", False), CT._open_twin("other#1"))
check("a close is seen by the next lookup", after == ([], [], ["a2", "a3"], ""), after)

if fails:
    print(f"\n{len(fails)} failures in {len(ran)} checks"); sys.exit(1)
print(f"ok: item_lookups scenario, {len(ran)} checks")
