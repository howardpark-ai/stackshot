"""Scenario test: the projects.json the fleet reads lists the projects of every board kept on the machine, so a project (and its agents) that sits only on another board is in the published file.

Same two real boards as roles_all_boards (this board and a second one in its boards_dir); the second board's server is stood in for by the `<state>/projects-own.json` it would write. No sala, no network.

  1  alone      with no other board the published file is this board's own body, and `projects-own.json` is written beside it with the same projects and by_key
  2  merged     a project only the second board holds is added with the id and the fields that board wrote, and by_key names it; this board's entries are as they were; the own file
                never holds the other board's entries; the file is rewritten when the second board's file changed, and not when nothing changed
  3  key clash  a page key both boards hold keeps this board's entry and id: the other board's id is not in the file at all
  4  id clash   an id two different pages hold keeps both (the second under `<id>@<key>`, its `id` field untouched, by_key pointing at the slot) and a line to stderr names it
  5  skipped    a missing file, one that is not JSON, one with no `projects` or one that is not an object, an entry with no string id or key, a file over an hour old, and a board whose
                folder is broken add nothing and raise nothing (the malformed ones log a line)
  6  three      a third board's projects are merged beside the second's; where both hold a key the board listed first wins
  7  retired    where the entry held so far for a key is retired and a later board's is live, the live one replaces it (own or another board's, one entry per key, no dangling slot, a
                `<id>@<key>` slot when its id is held); live against live and retired against anything else keep the first
  8  files      the same through real pages and files, the own file written again when it is missing while projects.json is unchanged, and the `[board_create] main_state` board

    tests/run-suite projects_all_boards       → exit 0 / 1"""
import contextlib, io, json, os, re, sys, pathlib, logging, time
SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _scratch, _instance
tmp = _scratch.mkdtemp(prefix="prjboards-"); T = pathlib.Path(tmp)       # removed, and locked while this runs, by _scratch (on a pass, a failing check or an exception)
os.environ["HOME"] = str(T / "home"); (T / "home").mkdir()                  # nothing of the host's boards folder
base = _instance.apply(_instance.base_toml(), owner=True)
base = base.replace('session_links = "~/.local/state/salamander/fleet"', 'session_links = ""', 1); assert 'session_links = ""' in base


def toml_of(root, extra=""):
    t = base
    for key, val in (("repo", root), ("store", f"{root}/store"), ("markdown", f"{root}/board.md"), ("brain", f"{root}/brain"),
                     ("state", f"{root}/state"), ("secrets", f"{root}/secrets"), ("project_touch", f"{root}/touch"), ("rules", f"{root}/RULES.md"), ("timezone", "Asia/Dubai")):
        t, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', t); assert n == 1, key
    t, n = re.subn(r'(?m)^prefixes = .*$', 'prefixes = ["[work] ", "[home] "]', t); assert n == 1
    return t + extra


main = T / "main"; dev = T / "boards/dev"; dev2 = T / "boards/dev2"
for root in (main, dev, dev2):
    for d in ("store/a", "state", "brain/projects", "secrets", "touch"): (root / d).mkdir(parents=True)
    (root / "store/next-id").write_text("10"); (root / "store/anchors.json").write_text("{}")
(main / "stackshot.toml").write_text(toml_of(main, f'\n[board_create]\nboards_dir = "{T / "boards"}"\n'), encoding="utf-8")
for root in (dev, dev2): (root / "stackshot.toml").write_text(toml_of(root), encoding="utf-8")
(main / "RULES.md").write_text("# rules\n\n" + "- a rule the connector serves, long enough to count as a rulebook.\n" * 20, encoding="utf-8")
(T / "fleet/a").mkdir(parents=True); (T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "testbox", "claude": "1.0.0"})); (T / "fleet/a/sessions.json").write_text("{}")
os.environ.update(STACKSHOT_CONFIG=str(main / "stackshot.toml"), STACKSHOT_AUTH="off", STACKSHOT_FLEET_DIR=str(T / "fleet"), STACKSHOT_SALA=str(T / "no-such-sala")); os.environ.pop("STACKSHOT_URL", None)
(main / "brain/projects/mine.md").write_text("---\ntype: project\ntitle: Mine\ndisplay-name: home-mine\nagents:\n  home-mine: talks\nstatus: active\n---\n\n# x\n", encoding="utf-8")
(main / "brain/projects/other.md").write_text("---\ntype: project\ntitle: Other\ndisplay-name: home-other\nagents:\n  home-other: talks\nstatus: active\n---\n\n# x\n", encoding="utf-8")

sys.path.insert(0, STACK); logging.disable(logging.INFO)
fails = []; ran = []
def check(name, cond, got=None):
    ran.append(name)
    if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:700]}" if got is not None else ""))

from stackshot.projects import pages as p
from stackshot.projects import projects as P
from stackshot.projects import project_registry as PR
p.cmd_registry(quiet=True)
PJ = main / "state/projects.json"; OWN = main / "state/projects-own.json"
DJ = dev / "state/projects-own.json"; D2 = dev2 / "state/projects-own.json"
def pub(): return json.loads(PJ.read_text())
def own_file(): return json.loads(OWN.read_text())
def ent(i, key, **kw): return {"id": i, "key": key, "keeper": "", "agents": {f"{i}-agent": {"front": True, "role": "talks", "mandate_line": ""}}, **kw}
def theirs(path, entries, age=0.0):
    path.write_text(json.dumps({"schema": 1, "generated": "2026-12-03T00:00:00Z", "projects": {e["id"]: e for e in entries}, "by_key": {e["key"]: e["id"] for e in entries}}))
    os.utime(path, (time.time() - age,) * 2)
def sync(dt, force=False):
    err = io.StringIO()
    with contextlib.redirect_stderr(err): r = P.sync(now=t + dt, force=force, path=PR.PROJECTS)
    return r, err.getvalue()
t = time.time()

# ---- 1. alone
OWNB = P.build_own()
M = OWNB["by_key"]["projects/mine"]; O = OWNB["by_key"]["projects/other"]
check("1: (setup) this board's own body holds its two pages", {"projects/mine", "projects/other"} <= set(OWNB["by_key"]), OWNB["by_key"])
r, _ = sync(0)
check("1: no other board's file → written, projects and by_key are this board's own body", r is True and pub()["projects"] == OWNB["projects"] and pub()["by_key"] == OWNB["by_key"], pub()["by_key"])
check("1: projects-own.json is written beside it with the same projects and by_key", own_file()["projects"] == OWNB["projects"] and own_file()["by_key"] == OWNB["by_key"], own_file()["by_key"])
check("1: …unchanged → not rewritten", sync(60)[0] is False)

# ---- 2. merged
theirs(DJ, [ent("prj_dev00001", "projects/sala"), ent("prj_dev00002", "projects/beta", keeper="beta-front")])
r, _ = sync(120)
P1 = pub()
check("2: the second board's file changes the published file → rewritten", r is True)
check("2: a project only the second board holds is added with its own id and fields", P1["projects"].get("prj_dev00001") == ent("prj_dev00001", "projects/sala") and P1["projects"].get("prj_dev00002", {}).get("keeper") == "beta-front", list(P1["projects"]))
check("2: by_key names the added projects", P1["by_key"].get("projects/sala") == "prj_dev00001" and P1["by_key"].get("projects/beta") == "prj_dev00002", P1["by_key"])
check("2: this board's entries are as they were", all(P1["projects"][i] == OWNB["projects"][i] and P1["by_key"][k] == i for k, i in OWNB["by_key"].items()), list(P1["projects"]))
check("2: the own file never holds the other board's entries", own_file()["by_key"] == OWNB["by_key"] and not {"prj_dev00001", "prj_dev00002"} & set(own_file()["projects"]), own_file()["by_key"])
check("2: …unchanged → not rewritten", sync(180)[0] is False)
theirs(DJ, [ent("prj_dev00001", "projects/sala", keeper="sala-front"), ent("prj_dev00002", "projects/beta")])
r, _ = sync(240)
check("2: the second board's entry changes → rewritten with the new one", r is True and pub()["projects"]["prj_dev00001"]["keeper"] == "sala-front")

# ---- 3. key clash: this board wins
theirs(DJ, [ent("prj_dev00009", "projects/mine", keeper="intruder"), ent("prj_dev00001", "projects/sala")])
r, _ = sync(300)
P3 = pub()
check("3: a page key both boards hold keeps this board's entry and id", P3["by_key"]["projects/mine"] == M and P3["projects"][M] == OWNB["projects"][M], P3["by_key"].get("projects/mine"))
check("3: …and the other board's id for it is not in the file", "prj_dev00009" not in P3["projects"] and "prj_dev00009" not in P3["by_key"].values(), list(P3["projects"]))
check("3: …while its other project is still added", P3["by_key"].get("projects/sala") == "prj_dev00001")

# ---- 4. id clash: both kept, logged
theirs(DJ, [ent(M, "projects/elsewhere", keeper="the-other-one"), ent("prj_dev00001", "projects/sala")])
r, err = sync(360)
P4 = pub(); slot = P4["by_key"].get("projects/elsewhere")
check("4: an id held by two pages keeps this board's entry under it", P4["projects"][M] == OWNB["projects"][M] and P4["by_key"]["projects/mine"] == M, P4["by_key"])
check("4: …and the other page is kept too, under its own slot, with its own id field", slot and slot != M and P4["projects"][slot]["key"] == "projects/elsewhere" and P4["projects"][slot]["id"] == M and P4["projects"][slot]["keeper"] == "the-other-one", (slot, list(P4["projects"])))
check("4: …and the clash is named in the log", M in err and "projects/elsewhere" in err, err)

# ---- 5. skipped
good = ent("prj_dev00001", "projects/sala")
def only_own(name):
    check(f"5: {name}: adds nothing", pub()["by_key"] == OWNB["by_key"] and pub()["projects"] == OWNB["projects"], list(pub()["by_key"]))
n = 400
DJ.unlink(); r, err = sync(n); only_own("no file"); check("5: no file → no log line", err == "", err); n += 10
DJ.write_text("{ not json"); r, err = sync(n); only_own("a file that is not JSON"); check("5: …and a line is logged", "projects-own.json" in err, err); n += 10
for bad in ('{"generated": "x"}', '{"projects": []}', '{"projects": null}', "[]", ""):
    DJ.write_text(bad); r, err = sync(n); only_own(f"a file {bad[:30]!r}"); n += 10
DJ.write_text(json.dumps({"projects": {"a": 1, "b": {"id": "x"}, "c": {"key": "projects/c"}, "d": None, "e": {"id": 3, "key": "projects/e"}, "f": {"id": "prj_f", "key": 4}}}))
r, err = sync(n); only_own("entries that are no object or lack a string id and key"); n += 10
theirs(DJ, [good], age=2 * 3600); r, err = sync(n); only_own("a file over an hour old"); n += 10
(T / "boards/broken").mkdir(); (T / "boards/broken/stackshot.toml").write_text("[paths\nstore = ")
(T / "boards/nostore").mkdir(); (T / "boards/nostore/stackshot.toml").write_text(toml_of(T / "boards/nostore").replace(f"{T}/boards/nostore/store", f"{T}/boards/nostore/missing"))
theirs(DJ, [good]); r, err = sync(n)
check("5: a broken board and a board with no store beside it stop nothing: the readable one is still merged", pub()["by_key"].get("projects/sala") == "prj_dev00001" and len(pub()["by_key"]) == len(OWNB["by_key"]) + 1, list(pub()["by_key"])); n += 10

# ---- 6. three boards
theirs(D2, [ent("prj_two00001", "projects/third"), ent("prj_two00002", "projects/sala", keeper="second-board-sala")])
r, _ = sync(n)
P6 = pub()
check("6: a third board's project is merged beside the second's", P6["by_key"].get("projects/third") == "prj_two00001" and P6["by_key"].get("projects/sala") in ("prj_dev00001", "prj_two00002"), P6["by_key"])
first = [b.name for b in __import__("stackshot.core.boards", fromlist=["x"]).listing()[0] if not b.main and b.name in ("dev", "dev2")][0]
check("6: where two boards hold a key the one listed first wins", P6["by_key"]["projects/sala"] == ("prj_dev00001" if first == "dev" else "prj_two00002"), (first, P6["by_key"]["projects/sala"]))
check("6: the published file holds no entry twice for one key", sorted(r["key"] for r in P6["projects"].values()) == sorted(P6["by_key"]), P6["by_key"])
check("6: the own file still holds this board's entries only", own_file()["by_key"] == OWNB["by_key"], own_file()["by_key"])

# ---- 7. retired against live (merge_others on its own: the rule, by entries)
def own_of(*entries):
    ps = {e["id"]: e for e in entries}
    return {"projects": ps, "by_key": {e["key"]: e["id"] for e in entries}}
def ret(e): return {**e, "retired": True}
def merged(own, *others):
    with contextlib.redirect_stderr(io.StringIO()): return P.merge_others(own, list(others))
def one_per_key(m): return sorted(r["key"] for r in m["projects"].values()) == sorted(m["by_key"]) and all(m["projects"][i]["key"] == k for k, i in m["by_key"].items())
K = "projects/gamma"
B_live, B_ret = ent("prj_dev10002", K, keeper="new"), ret(ent("prj_dev10002", K))
o = own_of(ret(ent("prj_dev10001", K)), ent("prj_dev10003", "projects/x")); before = json.dumps(o, sort_keys=True)
m = merged(o, B_live)
check("7: own retired + other live → the other board's entry is published, with its own id", m["by_key"][K] == "prj_dev10002" and m["projects"]["prj_dev10002"] == B_live, m["by_key"])
check("7: …and the replaced entry's slot is gone: one entry for the key, no dangling slot", "prj_dev10001" not in m["projects"] and one_per_key(m) and len(m["projects"]) == 2, list(m["projects"]))
check("7: …and the other entries are as they were; `own` is not changed", m["projects"]["prj_dev10003"] == o["projects"]["prj_dev10003"] and json.dumps(o, sort_keys=True) == before, m["by_key"])
m = merged(own_of(ent("prj_dev10001", K)), B_ret)
check("7: own live + other retired → own wins", m["by_key"][K] == "prj_dev10001" and m["projects"]["prj_dev10001"] == ent("prj_dev10001", K) and len(m["projects"]) == 1, m["by_key"])
m = merged(own_of(ret(ent("prj_dev10001", K))), B_ret)
check("7: both retired → own wins", m["by_key"][K] == "prj_dev10001" and m["projects"]["prj_dev10001"].get("retired") is True and len(m["projects"]) == 1, m["by_key"])
m = merged(own_of(ent("prj_dev10001", K)), B_live)
check("7: both live → own wins (the rule did not change)", m["by_key"][K] == "prj_dev10001" and "prj_dev10002" not in m["projects"], m["by_key"])
m = merged(own_of(ent("prj_dev10003", "projects/x")), ret(ent("prj_dev10002", K)), ent("prj_dev10004", K, keeper="third"))
check("7: of two other boards, an earlier retired entry gives way to a later live one", m["by_key"][K] == "prj_dev10004" and "prj_dev10002" not in m["projects"] and one_per_key(m), m["by_key"])
m = merged(own_of(ent("prj_dev10003", "projects/x")), ent("prj_dev10002", K), ent("prj_dev10004", K))
check("7: …and an earlier live one still wins over a later live one", m["by_key"][K] == "prj_dev10002" and "prj_dev10004" not in m["projects"], m["by_key"])
m = merged(own_of(ret(ent("prj_dev10001", K))), ret(ent("prj_dev10002", K)), ent("prj_dev10004", K))
check("7: own retired, first other board retired, later one live → the live one is published alone", m["by_key"][K] == "prj_dev10004" and sorted(m["projects"]) == ["prj_dev10004"], m["by_key"])
m = merged(own_of(ret(ent("prj_dev10001", K))), ent("prj_dev10001", K, keeper="same-id"))
check("7: the replacing entry has the same id → it takes the slot, one entry", m["projects"] == {"prj_dev10001": ent("prj_dev10001", K, keeper="same-id")} and m["by_key"] == {K: "prj_dev10001"}, m)
# slot-name collision: the replacing entry's id is held by another page of this board → `<id>@<key>`, the retired slot is still removed
own = own_of(ret(ent("prj_dev10001", K)), ent("prj_dev10002", "projects/holder"))
err = io.StringIO()
with contextlib.redirect_stderr(err): m = P.merge_others(own, [ent("prj_dev10002", K, keeper="clash")])
slot = m["by_key"][K]
check("7: the replacing entry's id held by another page → kept under `<id>@<key>`, with its id field untouched", slot == f"prj_dev10002@{K}" and m["projects"][slot]["id"] == "prj_dev10002" and m["projects"][slot]["keeper"] == "clash", m["by_key"])
check("7: …the holder keeps its slot, the retired one is gone, a line names the clash", m["by_key"]["projects/holder"] == "prj_dev10002" and "prj_dev10001" not in m["projects"] and one_per_key(m) and "prj_dev10002" in err.getvalue() and K in err.getvalue(), (m["by_key"], err.getvalue()))
# the retired entry sat in an `<id>@<key>` slot itself (its id clashed with an earlier page): the slot goes with it
own = own_of(ent("prj_dev10001", "projects/first"))
own["projects"][f"prj_dev10001@{K}"] = ret(ent("prj_dev10001", K)); own["by_key"][K] = f"prj_dev10001@{K}"
m = merged(own, ent("prj_dev10002", K))
check("7: a retired entry kept under `<id>@<key>` is removed with its slot when replaced", m["by_key"][K] == "prj_dev10002" and f"prj_dev10001@{K}" not in m["projects"] and m["by_key"]["projects/first"] == "prj_dev10001" and one_per_key(m), m["by_key"])

# ---- 8. retired against live through the files (a real page of this board retired; the second board keeps it live), the own file, and the main_state board
page = main / "brain/projects/mine.md"; live_text = page.read_text(encoding="utf-8")
page.write_text(live_text.replace("status: active", "status: archived"), encoding="utf-8"); p.cmd_registry(quiet=True)
OWNR = P.build_own()
check("8: (setup) this board's page with `status: archived` is an entry with `retired` true", OWNR["projects"][M].get("retired") is True and OWNR["by_key"]["projects/mine"] == M, OWNR["projects"].get(M))
DJ.unlink(missing_ok=True); n += 10
r, _ = sync(n); P8 = pub()
check("8: no other board holds it → the retired entry is published as it is", P8["by_key"]["projects/mine"] == M and P8["projects"][M].get("retired") is True, P8["by_key"])
theirs(DJ, [ent("prj_dev00009", "projects/mine", keeper="live-on-dev")]); n += 10
r, _ = sync(n); P8 = pub()
check("8: the second board holds the page live → its entry (its id, its agents) is in the published file, this board's retired one is not", P8["by_key"]["projects/mine"] == "prj_dev00009" and P8["projects"]["prj_dev00009"]["keeper"] == "live-on-dev" and M not in P8["projects"], P8["by_key"])
check("8: …exactly one entry for the key, and the other pages are untouched", one_per_key(P8) and all(P8["projects"][i] == OWNR["projects"][i] for k, i in OWNR["by_key"].items() if k != "projects/mine"), list(P8["projects"]))
check("8: …while the own file still holds this board's retired entry and none of the other board's", own_file()["by_key"] == OWNR["by_key"] and own_file()["projects"][M].get("retired") is True and "prj_dev00009" not in own_file()["projects"], own_file()["by_key"])
theirs(DJ, [ret(ent("prj_dev00009", "projects/mine", keeper="retired-on-dev"))]); n += 10
r, _ = sync(n); P8 = pub()
check("8: the second board's entry is retired too → this board's wins", P8["by_key"]["projects/mine"] == M and "prj_dev00009" not in P8["projects"], P8["by_key"])
# the own file is gone while the merged file is unchanged: the next sync writes it again (sync's `own_path.exists()` term)
theirs(DJ, [ent("prj_dev00009", "projects/mine", keeper="live-on-dev")]); n += 10
sync(n); OWN.unlink(); n += 10
before_pub = PJ.read_text(); r, _ = sync(n)
check("8: the own file missing while projects.json is unchanged → the file is written again", r is True and OWN.exists() and own_file()["by_key"] == OWNR["by_key"], r)
check("8: …with the same projects and by_key in projects.json", pub()["projects"] == json.loads(before_pub)["projects"] and pub()["by_key"] == json.loads(before_pub)["by_key"], pub()["by_key"])
check("8: …and once both are there nothing is rewritten", sync(n + 10)[0] is False); n += 20
# the `[board_create] main_state` board (read last, by path) is merged by the same rule
MS = T / "mainstate/state"; MS.mkdir(parents=True)
bc = P._boards._cfg.CFG.setdefault("board_create", {}); was = bc.get("main_state"); bc["main_state"] = str(MS)
try:
    DJ.unlink(); theirs(MS / "projects-own.json", [ent("prj_ms000001", "projects/mine", keeper="live-on-main-state"), ent("prj_ms000002", "projects/only-ms")]); n += 10
    r, _ = sync(n); P8 = pub()
    check("8: main_state board: its live entry replaces this board's retired one, and its other pages are added", P8["by_key"]["projects/mine"] == "prj_ms000001" and M not in P8["projects"] and P8["by_key"].get("projects/only-ms") == "prj_ms000002" and one_per_key(P8), P8["by_key"])
    theirs(DJ, [ent("prj_dev00009", "projects/mine", keeper="live-on-dev")]); n += 10
    r, _ = sync(n); P8 = pub()
    check("8: …a listed board's live entry is ahead of it (the main_state board is read last)", P8["by_key"]["projects/mine"] == "prj_dev00009" and "prj_ms000001" not in P8["projects"] and one_per_key(P8), P8["by_key"])
finally:
    if was is None: bc.pop("main_state", None)
    else: bc["main_state"] = was
page.write_text(live_text, encoding="utf-8"); p.cmd_registry(quiet=True)

print(f"{len(ran) - len(fails)}/{len(ran)} checks passed")
sys.exit(1 if fails else 0)
