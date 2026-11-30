"""Scenario test for "an item's stored title is never cut" — the pure rules (model/title_short.py), the repair of titles an older server stored cut (service/migrations._cut_title_repair and
tools/restore_cut_titles.py), and the write gate's text. Fixture data, the tools called in-process, no live store, no network.

  1  the rules: what a cut looks like (`...` or the ellipsis character at the end, a closing quote or bracket after it allowed; dots inside a title are none); the same text without its cut and its dangling
     tail; a long text said short in whole clauses (a sentence end first, a question's mark kept) with no cut mark, within the limit; the title an item's own words give back (the description's first line when
     it opens with the very words the cut title kept, a leading tag kept, else the cut title as far as it was written; "" when only a tag is left)
  2  the write gate: a subject over the limit, or one ending cut, is refused with the ask to reword it short; the stored text sent back is not refused; a whole title is stored byte for byte
  3  the repair: a dry run lists each item stored cut (open and closed) with the title it would give and writes nothing; the apply writes the new titles and nothing else of the item; an item whose words give
     no title is left and counted; a second run finds none; an item whose subject changed since the scan is left (moved)
  4  the tool: neither or both of --store and --live is exit 1; --live --apply is refused while the service may be running (a fake systemctl), and writes nothing

    tests/run-suite title_short        -> exit 0 / 1"""
import json, logging, os, pathlib, re, stat, subprocess, sys, time
SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _scratch, _instance
tmp = _scratch.mkdtemp(prefix="titleshorttest-"); T = pathlib.Path(tmp)
toml = _instance.apply(_instance.base_toml())
toml = toml.replace('session_links = "~/.local/state/salamander/fleet"', 'session_links = ""', 1); assert 'session_links = ""' in toml   # never the host's sala store (session links off)
for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"),
                 ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"), ("project_touch", f"{tmp}/touch"), ("rules", f"{tmp}/RULES.md"), ("timezone", "Asia/Dubai")):
    toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
toml, n = re.subn(r'(?m)^prefixes = .*$', 'prefixes = ["[work] ", "[home] "]', toml); assert n == 1
(T / "stackshot.toml").write_text(toml, encoding="utf-8")
(T / "RULES.md").write_text("# rules\n\n" + "- a rule the connector serves, long enough to count as a rulebook.\n" * 20, encoding="utf-8")
os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off", STACKSHOT_FLEET_DIR=f"{tmp}/fleet"); os.environ.pop("STACKSHOT_URL", None)
for d in ("store/a", "fleet/a", "state/s1", "brain/projects", "brain/infra"): (T / d).mkdir(parents=True)
NAMES = ("falcon-main", "home-other")
U = {n: f"00000000-0000-4000-8000-00000000000{i}" for i, n in enumerate(NAMES, 1)}
(T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "testbox", "claude": "1.0.0"}))
(T / "fleet/a/sessions.json").write_text(json.dumps({u: {"name": n, "machine": "a"} for n, u in U.items()}))
(T / "store/next-id").write_text("100"); (T / "store/anchors.json").write_text("{}")
q = T / "brain/projects/example.md"
q.write_text("---\ntype: project\ntitle: Stackshot\ndisplay-name: falcon\nagents:\n  falcon-main: builds it\nstatus: active\n---\n\n# x\n", encoding="utf-8")
sys.path.insert(0, STACK); logging.disable(logging.INFO)
fails = []; ran = []
def check(name, cond, got=None):
    ran.append(name)
    if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:900]}" if got is not None else ""))

from stackshot.projects import pages as p
p.cmd_registry(quiet=True)
from stackshot.web import server  # noqa: F401
from stackshot.web import publish as _web_publish, page_debts as _web_page_debts
from stackshot.web.tools import anchors as _wt_anchors, route as _wt_route, create as _wt_create, update as _wt_update
from stackshot.service import migrations as MG, store as _service_store
from stackshot.core import config as _cfg, call_log as CL
from stackshot.model import title_short as TS
from stackshot.tools import refusal_report as RR
from fastmcp.exceptions import ToolError
_cfg.CFG.setdefault("model", {})["guards"] = False      # fixture owners the fleet does not know; the write guards have their own suite
_web_publish._publish = _wt_anchors._publish = _wt_route._publish = lambda: None
_web_page_debts._owing_note = lambda debtor: ""
MAIN = "falcon-main"; STK = "projects/example"; NOW = time.time()
LIM = int(_cfg.CFG["subject"]["max_length"]); assert LIM == 80, LIM
ELL = chr(0x2026)
DESC = "- Goal: A thing\n- It lives here\n- Done when done"

# ================================================================ 1. the rules
cuts = (f"a long title {ELL}", "a long title...", "a long title ...", f"a long title{ELL}", 'a long title ..."', f"a long title {ELL})", "a long title…  ")
check("1 ends_cut: three dots or the ellipsis at the end (a closing quote or bracket after it, spaces after it) is a cut", all(TS.ends_cut(t) for t in cuts), [t for t in cuts if not TS.ends_cut(t)])
whole = ("a whole title", "Fix the x... then the y", f"the {ELL} in the middle of it", "", None, "a title. Then more")
check("1 ends_cut: a whole title, dots inside one, an empty text are no cut", not any(TS.ends_cut(t) for t in whole), [t for t in whole if TS.ends_cut(t)])
check("1 strip_cut: the cut mark and what it leaves dangling (a connecting word, a separator) are taken off; a whole title stays", TS.strip_cut(f"Make the export run before the {ELL}") == "Make the export run before"
      and TS.strip_cut("Make the export run, and ...") == "Make the export run" and TS.strip_cut("Make  the   export") == "Make the export" and TS.strip_cut(f"{ELL}") == "", [TS.strip_cut(f"Make the export run before the {ELL}"), TS.strip_cut("Make the export run, and ...")])
TEXT = "Measure the export run before and after the queue change lands on every box. Then close the item once the numbers are in"
s80 = TS.short(TEXT, 80)
check("1 short: a text that fits is kept; a longer one is said by its first clause that fits, whole, with no cut mark", TS.short("Fix it", 80) == "Fix it" and s80 == "Measure the export run before and after the queue change lands on every box"
      and len(s80) <= 80 and not TS.ends_cut(s80), s80)
q3 = TS.short(" ".join(f"Cut the retry of step {i}?" for i in range(1, 8)), 80)
check("1 short: a question's own mark stays on the clause", q3.endswith("?") and len(q3) <= 80 and not TS.ends_cut(q3), q3)
words = TS.short("alpha beta gamma delta epsilon zeta eta theta iota kappa lambda mu nu xi omicron pi rho sigma tau", 40)
check("1 short: no clause break falls back to the words that fit (never a word cut in two), no dangling tail, no mark", len(words) <= 40 and words.split()[-1] in ("alpha beta gamma delta epsilon zeta eta theta iota kappa lambda".split()) and not TS.ends_cut(words), words)
dangling = TS.short("Make the export finish before the queue change lands on every", 60)
check("1 short: a connecting word that cannot end a title is taken off the tail", not dangling.endswith(("every", "on", "the")), dangling)
one = TS.short("very-long-unit-name-" * 6, 50)
check("1 short: one unbroken word over the limit is cut in two (a unit name), with no cut mark", len(one) <= 50 and one.startswith("very-long-unit-name-") and not TS.ends_cut(one), one)
check("1 short: 0 means no limit, and a text with only its cut gives back its words", TS.short("word " * 50, 0) == ("word " * 50).strip() and TS.short(f"Make it work {ELL}", 80) == "Make it work", None)
back = TS.restore(f"[home] Make the export finish before the queue change lands on every {ELL}", "- Goal: Make the export finish before the queue change lands on every box, today\n- Lives in the unit", None, 80)
check("1 restore: the description's first line when it opens with the very words the cut title kept (the Goal label off, the tag kept), within the limit", back == "[home] Make the export finish before the queue change lands on every box, today" and len(back) <= 80, back)
back = TS.restore(f"[home] Make the export finish before the queue change lands on every {ELL}", "- Goal: Something else entirely", None, 80)
check("1 restore: a description that does not open with the kept words is no source: the cut title as far as it was written, whole", back == "[home] Make the export finish before the queue change lands", back)
check("1 restore: a long form kept for the item (a text with no cut) is said short; one that is itself cut is no source", TS.restore(f"[home] a {ELL}", "", "Reopen the export window for the night run and check it", 80) == "Reopen the export window for the night run and check it"
      and TS.restore(f"[home] Reopen the export window {ELL}", "", f"Reopen the export window for the night {ELL}", 80) == "[home] Reopen the export window", None)
check("1 restore: only a tag left is no title", TS.restore(f"[home] {ELL}", "", None, 80) == "" and TS.restore("", "", None, 80) == "", None)

# ================================================================ 2. the write gate
def item(i, subject="[home] a thing", desc=DESC, status="open", **meta):
    d = {"id": str(i), "subject": subject, "description": desc, "status": status, "updated": NOW - 3600, "state_updated": NOW - 3600, "confirmed": NOW - 3600,
         "metadata": {"owner": U[MAIN], "project": STK, "needs": [MAIN], "next": "falcon-main: build it", **meta}}
    (T / f"store/a/{i}.json").write_text(json.dumps(d))
def rd(i): return json.loads((T / f"store/a/{i}.json").read_text())
def fx(fn):
    try: return fn()
    except ToolError as e: return e
def upd(i, **kw): return fx(lambda: _wt_update.stackshot_update(f"a{i}", sender=MAIN, **kw))
def create(subject, **kw): return fx(lambda: _wt_create.stackshot_create(subject=subject, description=DESC, project=STK, owner=MAIN, next=f"{MAIN}: carry on", **kw))
LONG = "[home] " + " ".join(["measure", "the", "export", "run", "before", "and", "after", "the", "queue", "change", "lands"] * 2)
item(1)
r = upd(1, subject=LONG)
check("2 update: a subject over the limit is refused with its length, the limit and the ask to reword it short; the stored one stays", isinstance(r, ToolError) and f"{len(LONG)} characters" in str(r) and f"limit is {LIM}" in str(r)
      and "Reword it short" in str(r) and rd(1)["subject"] == "[home] a thing", (r, rd(1)["subject"]))
r = upd(1, subject=f"[home] Measure the export run {ELL}")
check("2 update: a subject that ends cut is refused (the ask names the mark and a whole short title), and not stored", isinstance(r, ToolError) and "ellipsis" in str(r) and "whole short title" in str(r) and f"{LIM} characters" in str(r) and rd(1)["subject"] == "[home] a thing", (r, rd(1)["subject"]))
rcut = r = create(f"[home] Measure the export run {ELL}")
check("2 create: the same refusal; no item is filed with a clipped title", isinstance(r, ToolError) and "ellipsis" in str(r), r)
r = create(LONG)
check("2 create: a long subject is refused, never cut", isinstance(r, ToolError) and "Reword it short" in str(r), r)
WHOLE = "[home] Measure the export run before and after the queue change"
r = upd(1, subject=WHOLE)
check("2 update: a whole short title is stored byte for byte", not isinstance(r, ToolError) and rd(1)["subject"] == WHOLE, (r, rd(1)["subject"]))
CUT_STORED = f"[home] Measure the export run before and after the queue change lands on {ELL}"
item(2, subject=CUT_STORED)
r1 = upd(2, subject=CUT_STORED); r2 = upd(2, description=DESC + "\n- one more fact")
check("2 an item stored cut: an update that sends the stored subject back, or leaves subject out, is not refused (the repair and the title audit put it right)", not isinstance(r1, ToolError) and not isinstance(r2, ToolError) and rd(2)["subject"] == CUT_STORED, (r1, r2))
check("2 the refusal report names a cut subject apart from a long one, and has a hint for each", CL.kind_of(str(rcut)) == "a subject that ends cut" and CL.kind_of(f"Refused: the subject is {len(LONG)} characters and the limit is 80. Reword it") == "a subject over its limit"
      and "a subject that ends cut" in RR.HINTS, (CL.kind_of(str(rcut)), None))

# ================================================================ 3. the repair
GOAL_DESC = "- Goal: Make the export finish before the queue change lands on every box, today\n- Lives in the export unit"
item(10, subject=f"[home] Make the export finish before the queue change lands on every {ELL}", desc=GOAL_DESC)
item(11, subject=f"[home] Move the nightly backup to the second disk and then check that the restore {ELL}", desc="- Goal: Backups survive a disk loss\n- Lives in the backup unit")
item(12, subject=f"[home] Closed item whose title was cut by the older server long before it was {ELL}", desc="- Goal: nothing to do with it", status="completed")
item(13, subject=f"[home] {ELL}", desc="- Goal: a thing")
item(14, subject="[home] a whole title")
item(15, subject="[home] dots... inside a title")
before = {i: (T / f"store/a/{i}.json").read_text() for i in (10, 11, 12, 13, 14, 15)}
rows, skipped = MG._cut_title_repair(apply=False)
got = {r["gid"]: r for r in rows}
check("3 dry run: it lists the items stored cut, open and closed, with the title each would get", sorted(got) == ["a10", "a11", "a12", "a2"] and got["a10"]["after"] == "[home] Make the export finish before the queue change lands on every box, today"
      and all(not TS.ends_cut(r["after"]) and len(r["after"]) <= LIM and r["after"].startswith("[home] ") for r in rows) and got["a10"]["shown"].endswith("10"), rows)
check("3 dry run: a title its own words give nothing for is left and counted; a whole title and dots inside one are not candidates", skipped == {"no_title": 1} and "a13" not in got and "a14" not in got and "a15" not in got, (skipped, sorted(got)))
check("3 dry run: nothing was written", all((T / f"store/a/{i}.json").read_text() == before[i] for i in before), None)
rows2, skipped2 = MG._cut_title_repair(apply=True)
check("3 apply: the same rows are written", [r["gid"] for r in rows2] == [r["gid"] for r in rows] and skipped2 == skipped, (rows2, skipped2))
check("3 apply: the new titles are stored, whole and within the limit", rd(10)["subject"] == got["a10"]["after"] and rd(11)["subject"] == got["a11"]["after"] and rd(12)["subject"] == got["a12"]["after"]
      and all(not TS.ends_cut(rd(i)["subject"]) and len(rd(i)["subject"]) <= LIM for i in (10, 11, 12)), [rd(i)["subject"] for i in (10, 11, 12)])
def stripped(i): return {k: v for k, v in json.loads(before[i]).items() if k != "subject"}
KEEP = ("description", "status", "mover", "next", "outcome", "outcome_text", "project", "kind")
check("3 apply: the content of an item is unchanged (description, status, mover, next, outcome); a save's own clocks and stamps are the only additions",
      all({k: rd(i).get(k) for k in KEEP} == {k: stripped(i).get(k) for k in KEEP} for i in (10, 11, 12)), [rd(i) for i in (10, 12)])
check("3 apply: the items it left are exactly as they were (no words, a whole title, dots inside a title)", all((T / f"store/a/{i}.json").read_text() == before[i] for i in (13, 14, 15)), None)
rows3, skipped3 = MG._cut_title_repair(apply=True)
check("3 a second run finds nothing more to write (the item with no words is counted again)", rows3 == [] and skipped3 == {"no_title": 1}, (rows3, skipped3))

# ================================================================ 4. the tool
TOOL = str(pathlib.Path(STACK, "stackshot", "tools", "restore_cut_titles.py"))
def fake_systemctl(d, state):
    (T / d).mkdir(exist_ok=True); sp = T / d / "systemctl"
    sp.write_text('#!/bin/sh\n[ "$2" = show ] && [ "$3" = -p ] && [ "$4" = ActiveState ] && [ "$5" = --value ] && [ "$6" = stackshot.service ] || exit 9\n' f'echo "{state}"\n'); sp.chmod(sp.stat().st_mode | stat.S_IXUSR)
fake_systemctl("bin-active", "active")
def tool(*args):
    env = dict(os.environ, PATH=str(T / "bin-active") + os.pathsep + os.environ.get("PATH", ""), STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off", STACKSHOT_FLEET_DIR=f"{tmp}/fleet")
    return subprocess.run([sys.executable, TOOL, *args], capture_output=True, text=True, timeout=600, env=env)
item(20, subject=f"[home] Make the export finish before the queue change lands on every {ELL}", desc=GOAL_DESC)
b20 = (T / "store/a/20.json").read_text()
r = tool()
check("4 tool: neither --store nor --live is exit 1", r.returncode == 1 and "exactly one of" in r.stderr, (r.returncode, r.stderr[:200]))
r = tool("--live", "--apply")
check("4 tool: --live --apply while the service is active is refused (exit 1, says why) and writes nothing", r.returncode == 1 and "refused while the stackshot server may be running" in r.stderr and (T / "store/a/20.json").read_text() == b20, (r.returncode, r.stderr[:300]))
r = tool("--live")
check("4 tool: a dry run while the service is active is allowed: it lists the title it would give and writes nothing", r.returncode == 0 and "would reword the title" in r.stdout and "dry run: nothing was written" in r.stdout
      and "lands on every box, today" in r.stdout and (T / "store/a/20.json").read_text() == b20, (r.returncode, r.stdout[-400:], r.stderr[-300:]))

print(("ok" if not fails else "FAILED") + f": title short scenario, {len(ran)} checks" + (f", {len(fails)} failed" if fails else "")); sys.stdout.flush(); os._exit(1 if fails else 0)
