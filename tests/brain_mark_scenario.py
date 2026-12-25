"""Scenario test for the brain-mark finding (audit/brain_marks.py, audit_checks.brain_mark_findings): a personal board's brain that the front door would not hold to its one member.
Fixture boards, front door settings and members file; no network.

  1  what is flagged: no `personal = true`, two members or none, a personal home board, a personal board that lists a second member in its own config; what is not: a marked brain of one member,
     a shared board's brain, a personal board with no brain, an instance with no front door
  2  a source that cannot be read is said, never passed: a board's config, the members file, the backends, a board of the front door with no config here
  3  no finding holds a member or an address
  4  the dates pass: one finding for each board, to the builder, once; nothing is written to the config or the members file

    tests/run-suite brain_mark         -> exit 0 / 1"""
import json, os, pathlib, re, sys, time

SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _scratch, _instance
tmp = _scratch.mkdtemp(prefix="brainmark-"); T = pathlib.Path(tmp)
sys.path.insert(0, STACK)

toml = pathlib.Path(STACK, "stackshot.example.toml").read_text(encoding="utf-8")
for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"), ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"),
                 ("project_touch", f"{tmp}/touch"), ("rules", f"{tmp}/RULES.md"), ("timezone", "Asia/Dubai")):
    toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
toml = _instance.set_person(toml)
(T / "stackshot.toml").write_text(toml, encoding="utf-8")
(T / "home").mkdir()
os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off", HOME=str(T / "home"), STACKSHOT_FLEET_DIR=f"{tmp}/fleet"); os.environ.pop("STACKSHOT_URL", None)
for d in ("store/a", "brain/projects", "fleet", "state", "boards"): (T / d).mkdir(parents=True)
(T / "store/anchors.json").write_text("{}"); (T / "store/projects.json").write_text(json.dumps({"pages": {}})); (T / "store/next-id").write_text("1")

from stackshot.core import config as _cfg
from stackshot.audit import audit_checks as AC
from stackshot.audit import audit_run as AR
from stackshot.audit import brain_marks as BM
fails = []; ran = []
def check(name, cond, got=None):
    ran.append(name)
    if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:700]}" if got is not None else ""))

MEMBERS = T / "members.json"
def board(name, kind, extra=""):
    (T / "boards" / name).mkdir(exist_ok=True)
    (T / "boards" / name / "stackshot.toml").write_text(f'[board]\nkind = "{kind}"\n{extra}', encoding="utf-8")
def entry(name, kind, **more):
    return {"name": name, "kind": kind, "url": "http://127.0.0.1:9000/mcp", "token_file": f"{tmp}/token", **more}
def door(*brains, boards=("ada", "team")):
    _cfg.CFG["frontdoor"] = {"identity_header": "X-User", "members_file": str(MEMBERS), "backends": [entry(b, "board") for b in boards] + list(brains)}
def brain(of, **more):
    return entry(f"{of}-brain", "brain", board=of, **more)
def members(rows):
    MEMBERS.write_text(json.dumps(rows), encoding="utf-8")

_cfg.CFG["board_create"] = {"boards_dir": f"{tmp}/boards"}
_cfg.CFG["board"] = {"kind": "shared"}
board("ada", "personal"); board("team", "shared")
ONE = {"ada@example.com": ["ada", "ada-brain"], "bo@example.com": ["team", "team-brain"], "cy@example.com": ["team", "team-brain"]}
members(ONE)

# ---- 1. what is flagged
door(brain("ada", personal=True), brain("team"))
check("1 a marked brain of one member and a shared board's brain: nothing", BM.problems() == [], BM.problems())
door(brain("ada"), brain("team"))
p = BM.problems()
check("1 a personal board's brain with no mark is named with its board", p == [("board ada", "brain ada-brain is not marked personal = true", BM.FIX_MARK)], p)
door(entry("ada-brain", "brain"), brain("team"))
p = BM.problems()
check("1 …and one whose entry names no board is found by its name", len(p) == 1 and p[0][0] == "board ada" and "not marked" in p[0][1], p)
door(brain("ada", personal=True), brain("team"))
members({**ONE, "bo@example.com": ["team", "team-brain", "ada-brain"]})
p = BM.problems()
check("1 a marked brain with two members", p == [("board ada", "brain ada-brain has 2 members in the members file, not exactly one", BM.FIX_MARK)], p)
members({**ONE, "ada@example.com": ["ada"]})
p = BM.problems()
check("1 a marked brain with no member", len(p) == 1 and "has 0 members" in p[0][1], p)
board("ada", "personal", '[[members]]\nname = "Ada"\n[[members]]\nname = "Bo"\n')
members(ONE); door(brain("ada"), brain("team"))
p = BM.problems()
check("1 a personal board that lists a second member in its own config is still checked", len(p) == 1 and p[0][0] == "board ada", p)
board("ada", "personal")
door(brain("team"))
check("1 a personal board with no brain: nothing", BM.problems() == [], BM.problems())
_cfg.CFG["board"] = {"kind": "personal"}; _cfg.CFG["behind_frontdoor"] = {"board_name": "home"}
door(brain("ada", personal=True), brain("home"), boards=("ada", "home"))
p = BM.problems()
check("1 the home board, when personal, is checked under the name the front door gives it", [x[0] for x in p] == ["board home"] and "not marked" in p[0][1], p)
_cfg.CFG["board"] = {"kind": "shared"}; del _cfg.CFG["behind_frontdoor"]
saved = _cfg.CFG.pop("frontdoor")
check("1 an instance with no front door has nothing to check", BM.problems() == [], BM.problems())

# ---- 2. a source that cannot be read
door(brain("ada", personal=True), brain("team", personal=True))
(T / "boards/team/stackshot.toml").write_text("[board\n", encoding="utf-8")
p = BM.problems()
check("2 a board's config that does not parse is said", p == [("board team", "its config cannot be read, so its brain is not checked", BM.FIX_UNREAD)], p)
board("team", "shared")
MEMBERS.write_text("{", encoding="utf-8")
p = BM.problems()
check("2 a members file that cannot be read is said", len(p) == 1 and p[0][0] == "the members file" and "cannot be read" in p[0][1], p)
door(brain("ada"), brain("team"))
p = BM.problems()
check("2 …and the missing mark is still found", [x[0] for x in p] == ["the members file", "board ada"], p)
members(ONE)
_cfg.CFG["frontdoor"]["backends"] = "none"
p = BM.problems()
check("2 backends that cannot be read are said", len(p) == 1 and p[0][0] == "the front door", p)
door(brain("ada", personal=True), brain("far"), boards=("ada", "far"))
p = BM.problems()
check("2 a board of the front door with no config here and an unmarked brain is said", len(p) == 1 and p[0][0] == "board far" and "cannot be read" in p[0][1], p)
check("2 …and its fix does not say to mark it personal outright", p[0][2] == BM.FIX_NO_CONFIG, p)

# the members file is bad and the front door's last good copy answers for it
from stackshot.core import registry_snapshot as SNAP
door(brain("ada", personal=True), brain("team"))
members(ONE)
SNAP.serving(); BM.problems()                      # a serving process keeps the copy
for label, spoil in (("corrupt", lambda: MEMBERS.write_text("{", encoding="utf-8")), ("missing", MEMBERS.unlink)):
    spoil()
    p = BM.problems()
    check(f"2 a {label} members file is said while the last good copy stands in", [x[0] for x in p] == ["the members file"] and "last good copy" in p[0][1] and p[0][2] == BM.FIX_UNREAD and tmp not in str(p), p)
SNAP._SERVING = False
import shutil; shutil.rmtree(T / "state/registry-last-good"); members(ONE)

# one board folder that cannot be looked into (not for root, which reads it anyway)
if os.geteuid():
    door(brain("ada", personal=True), brain("team"))
    members({**ONE, "bo@example.com": ["team", "team-brain", "ada-brain"]})
    (T / "boards/team").chmod(0)
    try:
        p = BM.problems()
    finally:
        (T / "boards/team").chmod(0o755)
    check("2 one unreadable board folder is named and hides no other", [(x[0], x[2]) for x in p] == [("board team", BM.FIX_UNREAD), ("board ada", BM.FIX_MARK)] and "2 members" in p[1][1] and tmp not in str(p), p)
    members(ONE)

# ---- 3. nothing of a member
board("zed", "personal")
door(brain("ada"), brain("zed"), boards=("ada", "zed", "team"))
members({"ada@example.com": ["ada-brain"], "bo@example.com": ["ada-brain"]})
p = BM.problems()
check("3 no member or address is in any problem", p and not any(x in str(p) for x in ("@", "example.com", "bo@", tmp)), p)

# ---- 4. the dates pass
members({"ada@example.com": ["ada-brain"], "zed@example.com": ["zed-brain"]})
now = time.time()
items = {"a1": {"id": "1", "subject": "[work] item a1", "description": "- A thing, finished when it works", "status": "open", "updated": now, "state_updated": now, "confirmed": now,
                "written_at": now, "written_by": "mover", "metadata": {"project": "projects/x", "state": "doing", "needs": ["mover"], "mover": "mover", "next": "mover: build it"}}}
sent = []
def env():
    return AR.Env(roles={"builder": {"role": "background"}, "mover": {"role": "background"}}, fallback=lambda p: "lead", builder=lambda p: "lead", page_of=lambda p: ("", None),
                  deliver=lambda to, text, fyi=False: (sent.append((to, text)) or (True, "[200] ok")), push=lambda to, text: (True, "ok"), sessions=lambda: None,
                  pages=lambda run, deadline: {"enabled": False, "mode": "", "counts": {}})
_cfg.CFG.setdefault("audit", {})["builder"] = "builder"
_cfg.CFG.setdefault("fleet", {})["operator_session"] = ""
AC.operator_problems = lambda: []
before = (MEMBERS.read_bytes(), (T / "stackshot.toml").read_bytes(), (T / "boards/ada/stackshot.toml").read_bytes())
f = AC.brain_mark_findings(items)
check("4 one finding for each board, naming it, for the builder", [(x["category"], x["to"], x["detail"].split(":")[0]) for x in f] == [("brain-mark", "builder", "board ada"), ("brain-mark", "builder", "board zed")], f)
check("4 each finding carries the fix of its kind", [x["fix"] for x in f] == [BM.FIX_MARK, BM.FIX_MARK], f)
MEMBERS.write_text("{", encoding="utf-8")
g = AC.brain_mark_findings(items)
check("4 an unreadable source's finding does not say to mark a brain personal", [(x["detail"].split(":")[0], x["fix"]) for x in g][0] == ("the members file", BM.FIX_UNREAD) and "personal = true" not in g[0]["fix"], g)
members({"ada@example.com": ["ada-brain"], "zed@example.com": ["zed-brain"]})
check("4 the finding asks nothing of the person", not AC.needs_person("brain-mark"))
r = AR.dates_pass(now=now, items=items, anchors={}, env=env(), board_checks=True)
check("4 the pass sends both to the builder, in one message", r["findings"] == 2 and len(sent) == 1 and sent[0][0] == "builder" and "board ada" in sent[0][1] and "board zed" in sent[0][1], (r, sent))
r = AR.dates_pass(now=now + 600, items=items, anchors={}, env=env(), board_checks=True)
check("4 …and once: the next pass sends nothing", len(sent) == 1 and r["fresh"] == 0, (r, sent))
check("4 a board with no open item a session moves files nothing", AC.brain_mark_findings({}) == [])
check("4 the members file and the configs are as they were", before == (MEMBERS.read_bytes(), (T / "stackshot.toml").read_bytes(), (T / "boards/ada/stackshot.toml").read_bytes()))

print(f"{len(ran) - len(fails)}/{len(ran)} checks passed"); sys.exit(1 if fails else 0)
