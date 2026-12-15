"""Scenario test for who may give a shared item a wait on a member's own account (stage 2 of the personal-source consent build: service/consent_ask.py `refusal`, called by the create and update
writes in service/create.py and service/update.py, and `[[members]] personal_board` in core/members.py) — made-up data, a temp folder, the create and update tools called as a session calls them,
no live store, no network. Two members; with `[consent] enforce_from` set, an item that would wait on a member's mail thread:

  * is filed by an agent listed in that member's `agents`: stored, and the consent step asks the member as before;
  * is refused to a colleague (a session that is nobody's agent, or another member's agent) with one line that says to ask the member through the shared board, and nothing is written;
  * is refused when a colleague's update gives an item that does not wait on the thread such a wait (the stored item is as it was), and an update that leaves an item's wait alone is not refused;
  * is the member's own when the sender is the member (the function; no session sends as a member);
  * changes nothing on a board of one member, with `enforce_from` unset, or for a source no member owns (a GitHub anchor);
  * the member's record keeps `personal_board`, empty by default.

    tests/run-suite consent_create  → exit 0 / 1"""
import datetime as dt, json, logging, os, pathlib, re, subprocess, sys, time

SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _scratch, _instance
sys.path.insert(0, STACK)
tmp = _scratch.mkdtemp(prefix="consent-create-"); T = pathlib.Path(tmp)
BOARD = "https://board.example.org"
ADA, BEA = "member-a@example.org", "member-b@example.org"
toml = _instance.apply(_instance.base_toml())
toml = toml.replace('session_links = "~/.local/state/salamander/fleet"', 'session_links = ""', 1); assert 'session_links = ""' in toml
for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"),
                 ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"), ("project_touch", f"{tmp}/touch"), ("rules", f"{tmp}/RULES.md"), ("timezone", "Asia/Dubai")):
    toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
toml = _instance.set_person(toml, "member-a")
for pat, rep in ((r'(?m)^prefixes = .*$', 'prefixes = ["[work] "]'), (r'(?m)^board_url = "[^"]*"', f'board_url = "{BOARD}"'), (r'(?m)^base_url = "[^"]*"', f'base_url = "{BOARD}"'),
                 (r'(?m)^emails = \[[^\]]*\]', f'emails = ["{ADA}"]'), (r'(?m)^ui_open = true', 'ui_open = false'), (r'(?m)^panel = true', 'panel = false')):
    toml, n = re.subn(pat, rep, toml); assert n == 1, pat
(T / "stackshot.toml").write_text(toml, encoding="utf-8")
(T / "RULES.md").write_text("# rules\n\n" + "- a rule the connector serves, long enough to count as a rulebook.\n" * 20, encoding="utf-8")
os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off", STACKSHOT_FLEET_DIR=f"{tmp}/fleet"); os.environ.pop("STACKSHOT_URL", None)
for d in ("store/a", "fleet/a", "state/anchors", "brain/projects", "secrets", "touch"): (T / d).mkdir(parents=True)
# sessions: a-agent acts for member-a, b-agent for member-b, alpha-build is the project's builder (nobody's agent), alpha-main the project's session
SESS = {"00000000-0000-4000-8000-00000000000%d" % i: n for i, n in enumerate(("member-a-agent", "member-b-agent", "alpha-build", "alpha-main"), 1)}
now = time.time()
(T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "box-a", "claude": "1.0.0"}))
(T / "fleet/a/sessions.json").write_text(json.dumps({k: {"name": n, "machine": "a", "seen": now} for k, n in SESS.items()}))
GM, GH = "gmail:0123456789abcdef", "github:acme/widgets#7"
GM2, DR, SD = "gmail:fedcba9876543210", "drive:abcdef", "slack:D0123ABC"
(T / "store/projects.json").write_text(json.dumps({"pages": {"projects/alpha": {"title": "Alpha", "name": "Alpha", "org": "work", "tags": [], "type": "project", "session": "alpha-main",
    "agents": {"alpha-build": "builds it", "member-a-agent": "files for member-a", "member-b-agent": "files for member-b"},
    "back_agents": {"alpha-build": "builds it"}, "status": "active", "board": [], "board_open": 0}}}))
(T / "brain/projects/alpha.md").write_text("---\ntitle: Alpha\n---\n\n# Alpha\n")
(T / "store/anchors.json").write_text(json.dumps({"projects/alpha": [{"url": u, "items": None, "added": 5, "by": "t"} for u in (GM, GH, GM2, DR, SD)]}))


def item(i, **meta):
    (T / f"store/a/{i}.json").write_text(json.dumps({"id": str(i), "subject": f"[work] item a{i}", "description": "- Goal: a fixture item.", "status": "open", "created": now,
                                                     "updated": now - 3600, "state_updated": now - 3600, "confirmed": now - 3600,
                                                     "metadata": {"owner": "alpha-main", "project": "projects/alpha", "mover": "alpha-build", "next": "alpha-build: work", **meta}}))


item(1); item(2); item(3)
(T / "store/next-id").write_text("40")
git = lambda *a: subprocess.run(["git", "-C", f"{tmp}/store", "-c", "user.name=t", "-c", "user.email=t@example.invalid", *a], check=True, capture_output=True)
git("init", "-q"); git("add", "-A"); git("commit", "-q", "-m", "fixture")
logging.disable(logging.INFO)
fails, ran = [], []


def check(name, cond, got=None):
    ran.append(name)
    if not cond:
        fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:900]}" if got is not None else ""), flush=True)


def gid(i): return f"a{i}" if isinstance(i, int) else i
def rd(i): return json.loads((T / f"store/{gid(i)[0]}/{gid(i)[1:]}.json").read_text(encoding="utf-8"))
def meta(i): return rd(i)["metadata"]
def files(): return sorted(f"{p.parent.name}{p.stem}" for p in (T / "store").glob("[as]/*.json"))      # the fixtures' a<N> and the items the create tool files (s<N>)


from fastmcp.exceptions import ToolError
from stackshot.web import server
from stackshot.core import config as _cfg, members as _members
from stackshot.service import telling, consent_ask as CA
from stackshot.web import board_home
from stackshot.web import publish as _web_publish
from stackshot.web import page_debts as _web_page_debts
from stackshot.web.tools import anchors as _wt_anchors, route as _wt_route, update as _wt_update, create as _wt_create
from stackshot.model import consent as K

_web_publish._publish = _wt_anchors._publish = _wt_route._publish = lambda: None
_web_page_debts._owing_note = lambda debtor: ""
telling.tell_woken = lambda gid, owner, note, tag="wake": None
telling.tell_kind = lambda kind, gid, owner, note, tag="wake": None
telling.tell_own_move = lambda gid, owner, note, **k: None
telling.gate_result = lambda: ("", "")
telling.tell_comment = lambda *a, **k: []
TWO = [{"name": "member-a", "emails": [ADA], "agents": ["member-a-agent"], "personal_board": "member-a-home"},
       {"name": "member-b", "aliases": ["MB"], "emails": [BEA], "agents": ["member-b-agent"]}]
ONE = [{"name": "member-a", "emails": [ADA], "agents": ["member-a-agent"]}]
_cfg.CFG["members"] = TWO
_cfg.CFG["board"] = {**(_cfg.CFG.get("board") or {}), "kind": "shared"}
SET = {"enforce_from": "2026-12-10"}
_cfg.CFG["consent"] = SET
DAY = lambda n: (dt.datetime.now(dt.timezone(dt.timedelta(hours=4))) + dt.timedelta(days=n)).strftime("%Y-%m-%d")      # Asia/Dubai, the board's zone here


def refused(f, *a, **k):
    """(the refusal's text or "", the call's reply)"""
    try:
        out = f(*a, **k)
    except ToolError as e:
        return str(e), ""
    return "", str(out)


def make(sender, anchor=GM, mover="alpha-build"):
    out = refused(_wt_create.stackshot_create, subject="Get the supplier contract signed", description="- Goal: the signed contract\n- Problem: it waits on the supplier's reply",
                  project="projects/alpha", sender=sender, mover=mover, next=f"{mover}: wait for the supplier's reply", wait_kind="anchor", wait_anchor=anchor,
                  wait_event="a reply with the signed document", until=DAY(5))
    board_home._board_home_drop()
    return out


def upd(i, sender, **kw):
    out = refused(_wt_update.stackshot_update, f"a{i}", sender=sender, **kw)
    board_home._board_home_drop()
    return out


RF = getattr(CA, "refusal", lambda *a, **k: "no refusal in service/consent_ask.py")      # a build without it fails the checks that read it, not the whole run
def asks(i): return K.of(meta(i))
ASK_LINE = lambda t: "ask member-a through the shared board" in t.replace("Ask", "ask").replace("\n", " ") and t.startswith("Refused:") and len(t.strip().splitlines()) == 1


# ---- 1. create
before = files()
t, r = make("member-a-agent")
new = [f for f in files() if f not in before]
check("create: the member's own agent files a wait on the member's mail thread: stored", not t and len(new) == 1 and meta(new[0])["wait_anchor"] == GM, (t, r[:300], new))
check("create: …and the consent step asks the member as before", len(new) == 1 and (asks(new[0]) or {}).get("state") == "asked" and asks(new[0])["member"] == "member-a", (new and meta(new[0])))

before = files()
t, r = make("alpha-build")
check("create: a colleague (the project's builder, nobody's agent) is refused with one plain line that says to ask the member through the shared board", ASK_LINE(t), t)
check("create: …and nothing is written", files() == before, files())
t, r = make("member-b-agent")
check("create: another member's agent is refused the same way", ASK_LINE(t) and files() == before, t)
before = files()
t, r = make("member-b-agent", mover="member-b-agent")
check("create: member-b's agent filing for member-b is allowed: the source is member-b's own", not t and len([f for f in files() if f not in before]) == 1, (t, r[:200]))
mine = [f for f in files() if f not in before][0]
check("create: …and the member the consent asks is member-b", (asks(mine) or {}).get("member") == "member-b", meta(mine))

before = files()
t, r = make("alpha-build", anchor=GH)
check("create: a colleague's wait on a GitHub anchor (no member's account) is not refused", not t and len([f for f in files() if f not in before]) == 1, (t, r[:200]))

# ---- 2. update
was = rd(1)
t, r = upd(1, "alpha-build", wait_kind="anchor", wait_anchor=GM, wait_event="a reply with the signed document", until=DAY(5))
check("update: a colleague giving an item a wait on the member's mail thread is refused with the line", ASK_LINE(t), t)
check("update: …and the stored item is as it was, with no consent record", rd(1) == was and asks(1) is None, meta(1))
t, r = upd(1, "member-b-agent", wait_kind="anchor", wait_anchor=GM, wait_event="a reply with the signed document", until=DAY(5))
check("update: another member's agent is refused too", ASK_LINE(t) and rd(1) == was, t)
t, r = upd(1, "member-a-agent", wait_kind="anchor", wait_anchor=GM, wait_event="a reply with the signed document", until=DAY(5))
check("update: the member's own agent gives it the wait: stored, and the consent step asks", not t and meta(1).get("wait_anchor") == GM and (asks(1) or {}).get("state") == "asked", (t, meta(1)))
t, r = upd(1, "alpha-build", description="- Goal: the signed contract\n- Problem: still waiting on the reply")
check("update: a colleague's other write to an item that already waits on the thread is not refused", not t and "still waiting" in rd(1)["description"], t)
t, r = upd(2, "alpha-build", description="- Goal: a changed goal")
check("update: a colleague's write to an item that waits on nothing is not refused", not t and "changed goal" in rd(2)["description"], t)

# ---- 2b. an item that already carries its consent record
cur = rd(1)
for other, what in ((GM2, "another mail thread"), (DR, "a Drive file"), (SD, "a Slack direct message")):
    t, r = upd(1, "alpha-build", wait_kind="anchor", wait_anchor=other, wait_event="a reply with the signed document", until=DAY(5))
    check(f"update: a colleague swaps the wait to {what} after the consent record exists: refused, nothing stored", ASK_LINE(t) and rd(1) == cur, (t, meta(1)))
    t, r = upd(1, "member-b-agent", wait_kind="anchor", wait_anchor=other, wait_event="a reply with the signed document", until=DAY(5))
    check(f"update: …another member's agent likewise ({what})", ASK_LINE(t) and rd(1) == cur, t)
t, r = upd(1, "member-a-agent", wait_kind="anchor", wait_anchor=GM2, wait_event="a reply with the signed document", until=DAY(5))
check("update: the member's own agent swaps the wait to another thread: stored", not t and meta(1).get("wait_anchor") == GM2, (t, meta(1)))
had = {**rd(1), "metadata": {**meta(1), "mover": "alpha-build", "next": "member-a: check the thread by hand"}}      # the consent step's own line names the member
moved = {**had, "metadata": {**had["metadata"], "mover": "member-b-agent", "next": "member-b: check the thread by hand"}}
check("the wait stays, its member changes: refused for a colleague and for the old member's agent", all(RF(moved, had, s).startswith("Refused:") and "ask member-b through the shared board" in RF(moved, had, s).replace("Ask", "ask") for s in ("alpha-build", "member-a-agent")), [RF(moved, had, s) for s in ("alpha-build", "member-a-agent")])
check("…allowed for the new member's agent", RF(moved, had, "member-b-agent") == "")
check("a colleague clearing the wait is allowed", RF({**had, "metadata": {k: v for k, v in had["metadata"].items() if not k.startswith("wait_")}}, had, "alpha-build") == "")
check("a colleague's write that leaves the wait and its member as they were is allowed", RF({**had, "description": "x"}, had, "alpha-build") == "")

# ---- 3. the member, by the function (no session sends as a member: the tools refuse that sender)
probe = {"status": "open", "created": now, "metadata": {"mover": "alpha-build", "wait_kind": "anchor", "wait_anchor": GM, "wait_event": "a reply", "until": DAY(5)}}
check("the member's own name is let through by the function", RF(probe, None, "member-a") == "" and RF(probe, None, "member-a-agent") == "", RF(probe, None, "member-a"))
check("…and a colleague, another member by name and an empty sender are not", all(ASK_LINE(RF(probe, None, s)) for s in ("alpha-build", "member-b", "MB", "")), [RF(probe, None, s) for s in ("alpha-build", "member-b", "")])

# ---- 4. nothing changes
_cfg.CFG["consent"] = {}
before = files()
t, r = make("alpha-build")
check("enforce_from unset: a colleague's wait on the thread is filed, asks nobody and nothing is refused", not t and len([f for f in files() if f not in before]) == 1, (t, r[:200]))
n_ = [f for f in files() if f not in before][0]
check("…no consent record", asks(n_) is None, meta(n_))
check("…the function says nothing", RF(probe, None, "alpha-build") == "")
_cfg.CFG["consent"] = SET
_cfg.CFG["members"] = ONE
before = files()
t, r = make("alpha-build")
check("a board of one member: a colleague's wait on the thread is filed as before", not t and len([f for f in files() if f not in before]) == 1, (t, r[:200]))
t, r = upd(3, "alpha-build", wait_kind="anchor", wait_anchor=GM, wait_event="a reply with the signed document", until=DAY(5))
check("…and so is an update's", not t and meta(3).get("wait_anchor") == GM, (t, meta(3)))
_cfg.CFG["members"] = TWO
_cfg.CFG["board"] = {**_cfg.CFG["board"], "kind": "personal"}
check("a personal board with more than one member counts as shared (the refusal stands)", ASK_LINE(RF(probe, None, "alpha-build")))

# ---- 5. the member record
ms = {p.name: p for p in _members.build({"members": TWO})}
check("the member record keeps personal_board, empty when the config writes none", getattr(ms["member-a"], "personal_board", None) == "member-a-home" and getattr(ms["member-b"], "personal_board", None) == "" and getattr(_members.Person("x"), "personal_board", None) == "")
check("the tool text (the members note, said only with several members) says who files such a wait", "only by that member or an agent in their" in (pathlib.Path(STACK) / "stackshot/web/tools/text.py").read_text(encoding="utf-8"))

print(f"\n{len(ran) - len(fails)}/{len(ran)} checks passed")
sys.exit(1 if fails else 0)
