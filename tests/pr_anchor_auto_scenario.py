"""Scenario test for the automatic anchor of a pull URL (service/pr_anchor_auto.py) — fixture data, no live store, no network, no server socket.

A create or an update that leaves a full GitHub pull URL in an open step or in its work line, with no anchor listed for it, adds one scoped to the item on its project page and says so in the reply. Covered:

  * a URL in an update's next text is registered once, scoped to the item, with the reply line `anchor added: <url> (scope: this item)`; the same update again adds nothing (idempotent).
  * a URL in the work line of an open step is registered too; a create registers one as well.
  * a URL already listed (scoped to the item, or project-wide on its project page, in another spelling) adds nothing and says nothing.
  * an issue URL and a non-GitHub URL add nothing.
  * the shorthand `PR 4242` with no URL adds nothing and prints one hint line; a URL for the same number silences it; the hint is said once per number.
  * a closed item registers nothing; a URL in a done step registers nothing.
  * an add that fails does not refuse the write: the reply says `no anchor added for <url>: <reason>`; an item with no project page the same.
  * a step with no URL leaves the reply and the anchors untouched.

    tests/run-suite pr_anchor_auto        → exit 0 / 1"""
import contextlib, io, json, logging, os, pathlib, re, sys, time
SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _scratch, _instance
tmp = _scratch.mkdtemp(prefix="pranchor-"); T = pathlib.Path(tmp)
toml = _instance.apply(_instance.base_toml(), keywords=True)
toml = toml.replace('session_links = "~/.local/state/salamander/fleet"', 'session_links = ""', 1); assert 'session_links = ""' in toml
for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"),
                 ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"), ("project_touch", f"{tmp}/touch"), ("rules", f"{tmp}/RULES.md"), ("timezone", "Asia/Dubai")):
    toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
toml, n = re.subn(r'(?m)^prefixes = .*$', 'prefixes = ["[work] ", "[home] "]', toml); assert n == 1
toml, n = re.subn(r'(?m)^transcripts = .*$', f'transcripts = ["{tmp}/no-such-root", "{tmp}/transcripts"]', toml); assert n == 1   # never the host's transcripts
toml, n = re.subn(r"(?m)^require_marks = true", "require_marks = false", toml); assert n == 1
(T / "stackshot.toml").write_text(toml, encoding="utf-8")
(T / "RULES.md").write_text("# rules\n\n" + "- a rule the connector serves, long enough to count as a rulebook.\n" * 20, encoding="utf-8")
os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off", STACKSHOT_FLEET_DIR=f"{tmp}/fleet"); os.environ.pop("STACKSHOT_URL", None)
for d in ("store/a", "store/g", "fleet/a", "brain/projects", "transcripts/-scratch-t"): (T / d).mkdir(parents=True)
NAMES = ("home-owner", "home-stew", "team-back", "home-front", "home-other", "home-gone")
U = {n: f"00000000-0000-4000-8000-00000000000{i}" for i, n in enumerate(NAMES, 1)}
now0 = time.time()
DAY = 86400.0
ZONE_HOURS = 4      # the instance timezone pinned above (Asia/Dubai, UTC+4, no DST)
(T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "testbox", "claude": "1.0.0"}))
(T / "fleet/a/sessions.json").write_text(json.dumps({u: {"name": n, "machine": "a"} for n, u in U.items()}))
(T / "store/projects.json").write_text(json.dumps({"pages": {"projects/alpha": {"title": "Alpha", "name": "Alpha", "org": "home", "tags": [], "type": "project",
                                                                                "session": "home-stew", "status": "active", "board": [], "board_open": 0,
                                                                                "agents": {"home-front": "the front", "team-back": "the back", "home-other": "the other", "home-gone": "the third"},
                                                                                "back_agents": {"team-back": "the back", "home-other": "the other", "home-gone": "the third"}},
                                                          "projects/beta": {"title": "Beta", "name": "Beta", "org": "home", "tags": [], "type": "project",
                                                                            "session": "", "status": "active", "board": [], "board_open": 0}}}))
(T / "brain/projects/alpha.md").write_text("---\ntitle: Alpha\ndisplay-name: home-stew\nagents:\n  home-front: the front\n  background:\n    team-back: the back\n    home-other: the other\n    home-gone: the third\n---\n\n# Alpha\n")
(T / "brain/projects/beta.md").write_text("---\ntitle: Beta\n---\n\n# Beta\n")
(T / "store/next-id").write_text("900"); (T / "store/anchors.json").write_text("{}")
DESC = "- A thing\n- It lives here\n- Done when done"
def item(i, owner=None, status="open", su=None, letter="a", subject=None, project="projects/alpha", **meta):
    su = now0 - 10 * DAY if su is None else su
    (T / f"store/{letter}/{i}.json").write_text(json.dumps({"id": str(i), "subject": subject or f"[home] item {i}", "description": DESC, "status": status,
                                                              "updated": su, "state_updated": su, "confirmed": su,
                                                              "metadata": {"owner": owner or U["home-front"], "project": project, "next": "team-back: do the thing", **meta}}))
def rd(i, letter="a"): return json.loads((T / f"store/{letter}/{i}.json").read_text())
def mt(i, letter="a"): return rd(i, letter)["metadata"]
def raw(i, letter="a"): return (T / f"store/{letter}/{i}.json").read_text()
fails = []; ran = []
def check(name, cond, got=None):
    ran.append(name)
    if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:900]}" if got is not None else ""))
def refused(name, f, *want):
    try:
        out = f(); check(name, False, out)
    except Exception as e:
        check(name, all(w in str(e) for w in want), str(e))
def accepted(name, f):
    try:
        f(); check(name, True)
    except Exception as e:
        check(name, False, str(e))
sys.path.insert(0, STACK); logging.disable(logging.INFO)
from stackshot.web import server
from stackshot.service import wait_gates as wait_gates_svc
from stackshot.service import update as _update_svc
from stackshot.core import config as _cfg
from stackshot.anchors import anchors as _anc
from stackshot.github import ghsync as _gh
from stackshot.web import publish as _web_publish
from stackshot.web import page_debts as _web_page_debts
from stackshot.web.tools import route as _wt_route
from stackshot.web.tools import anchors as _wt_anchors
from stackshot.web.tools import create as _wt_create
from stackshot.service import telling
_web_publish._publish = _wt_anchors._publish = _wt_route._publish = lambda: None
_web_page_debts._owing_note = lambda debtor: ""
telling.tell_woken = lambda gid, owner, note, tag="wake": None
CFG = _cfg.CFG.setdefault("model", {})
CFG.update(guards=False, watchers=True, pause=False)       # the write guards have their own suite
day = lambda n: time.strftime("%Y-%m-%d", time.gmtime(now0 + n * DAY + ZONE_HOURS * 3600))
BACK, FRONT = "team-back", "home-front"
A1, A2, A3, A4, A5 = (f"https://github.com/o/r/pull/{n}" for n in (101, 102, 103, 104, 105))
def anchors(**pages): _anc.save({k.replace("_", "/", 1): v for k, v in pages.items()})
def entry(url, items=None): return {"url": url, "items": items, "added": now0, "by": "x"}
def wait(gid, url, **kw):
    return _update_svc._update(gid, sender=FRONT, wait_kind="anchor", wait_anchor=url, wait_event="PR merged", ask_by=day(6), mover=BACK, **kw)


P = lambda n, repo="example/repo": f"https://github.com/{repo}/pull/{n}"
def store(): return _anc.load()
def listed(page="projects/alpha"): return [(e["url"], e.get("items")) for e in store().get(page, [])]
def nxt(gid, text, **kw): return _update_svc._update(gid, sender=FRONT, next=text, **kw)
def create(next_text, project="projects/alpha"):
    return _wt_create._create(subject="[home] new item with a pull URL", description=DESC, project=project, owner=FRONT, next=next_text, needs=[BACK], mover=BACK)

# ================================================================ a URL in the next text
anchors(projects_alpha=[])
item(40, subject="[home] reads a release log", needs=[BACK])
r = nxt("a40", f"team-back: read the release log of {P(4242)}")
check("next: the reply says the anchor was added scoped to this item", f"anchor added: {P(4242)} (scope: this item)" in r, r)
check("next: …it is listed once, scoped to the item, on the project page", listed() == [(P(4242), ["a40"])], listed())
r = nxt("a40", f"team-back: read the release log of {P(4242)}, then reply")
check("next: the same URL again adds nothing and says nothing", "anchor added" not in r and "no anchor" not in r and listed() == [(P(4242), ["a40"])], (r, listed()))
r = nxt("a40", f"team-back: read {P(4242)} and {P(4243)}/files?x=1#c, then reply")
check("next: a second URL (a path and fragment after the number cut off) is added, the first is not", f"anchor added: {P(4243)} (scope: this item)" in r and f"anchor added: {P(4242)}" not in r
      and listed() == [(P(4242), ["a40"]), (P(4243), ["a40"])], (r, listed()))
r = nxt("a40", f"team-back: compare {P(4244)} with {P(4244)}")
check("next: a URL written twice is one line", r.count(f"anchor added: {P(4244)}") == 1, r)
check("next: the write itself went through", P(4244) in mt(40)["next"], mt(40))

# ================================================================ already listed
item(41, subject="[home] listed item-scoped", needs=[BACK]); item(42, subject="[home] listed project-wide", needs=[BACK])
anchors(projects_alpha=[entry(P(4250), ["a41"]), entry(P(4251))])
r = nxt("a41", f"team-back: read {P(4250)}#issuecomment-9")
check("listed: an item-scoped anchor (another spelling, with a fragment) adds nothing", "anchor" not in r.replace("anchors", "") and listed() == [(P(4250), ["a41"]), (P(4251), None)], (r, listed()))
r = nxt("a42", f"team-back: read {P(4251)}")
check("listed: a project-wide anchor of the item's page adds nothing", "anchor added" not in r and listed() == [(P(4250), ["a41"]), (P(4251), None)], (r, listed()))
anchors(projects_beta=[entry(P(4252), ["a42"])])
r = nxt("a42", f"team-back: read {P(4252)}")
check("listed: an anchor scoped to the item on another page adds nothing", "anchor added" not in r and listed("projects/beta") == [(P(4252), ["a42"])] and not listed(), (r, store()))
anchors(projects_beta=[entry(P(4253))])
r = nxt("a42", f"team-back: read {P(4253)}")
check("listed: a project-wide anchor of another project's page does not count", f"anchor added: {P(4253)}" in r and listed() == [(P(4253), ["a42"])], (r, store()))

# ================================================================ not a pull URL
anchors(projects_alpha=[])
item(43, subject="[home] issue and other links", needs=[BACK])
r = nxt("a43", "team-back: read https://github.com/example/repo/issues/4242 and https://example.com/example/repo/pull/4242 and https://gitlab.com/o/r/pull/4242")
check("other links: an issue URL and non-GitHub links add nothing, say nothing", "anchor added" not in r and "no anchor" not in r and listed() == [], (r, listed()))

# ================================================================ the shorthand
item(44, subject="[home] shorthand", needs=[BACK])
r = nxt("a44", "team-back: read PR 4242's release log and PR #4243, PR 4242 again")
check("shorthand: nothing is added", listed() == [], listed())
check("shorthand: one hint line per number", r.count('no anchor for "PR 4242": write its full pull URL in the step to get one') == 1 and r.count('no anchor for "PR 4243": write its full pull URL in the step to get one') == 1, r)
r = nxt("a44", f"team-back: read PR 4242 ({P(4242)})")
check("shorthand: a URL for the same number takes the hint away and is added", 'no anchor for "PR 4242"' not in r and f"anchor added: {P(4242)}" in r, r)
r = nxt("a44", "team-back: read the notes")
check("shorthand: no PR words, no hint", "no anchor" not in r, r)

# ================================================================ the work line (a work line holds at most 40 characters, so only a short repository path fits a full URL)
anchors(projects_alpha=[])
item(45, subject="[home] work line", needs=[BACK])
r = nxt("a45", "team-back: go through the review")
r = _update_svc._update("a45", sender=BACK, work={"text": f"see {P(4260, 'o/r')}", "state": "in progress"})
check("work: a URL in the work line is added scoped to the item", f"anchor added: {P(4260, 'o/r')} (scope: this item)" in r and listed() == [(P(4260, "o/r"), ["a45"])], (r, listed()))

# ================================================================ closed items, done steps
item(46, subject="[home] done step", needs=[BACK], next=f"team-back: read {P(4270)}\nteam-back: second line")
r = _update_svc._update("a46", sender=BACK, done=[1])
check("done: a step ticked done in this write registers nothing", "anchor added" not in r and all(u != P(4270) for u, _ in listed()), (r, listed()))
item(47, subject="[home] closed", status="completed", needs=[], next=f"team-back: read {P(4271)}")
from stackshot.service import pr_anchor_auto as _pr
check("closed: an item that is completed registers nothing and says nothing", _pr.note("a47", rd(47), lambda *a: 1 / 0) == "", rd(47))

# ================================================================ a failing add, no project page
anchors(projects_alpha=[])
item(48, subject="[home] add fails", needs=[BACK])
real_add = _wt_anchors._anchors
def boom(*a, **k): raise _wt_anchors.ToolError("Refused: the store is shut")
_wt_anchors._anchors = boom
try:
    r = nxt("a48", f"team-back: read {P(4280)}")
finally:
    _wt_anchors._anchors = real_add
check("failure: the write went through", P(4280) in mt(48)["next"], mt(48))
check("failure: the reply says why no anchor was added", f"no anchor added for {P(4280)}: the store is shut" in r and listed() == [], (r, listed()))
# a write to an item whose project has no page is refused by the project gate before this runs, so the two branches are read through note() on the stored item
item(49, subject="[home] no project page", project="projects/nowhere", needs=[BACK], next=f"team-back: read {P(4281)}")
r = _pr.note("a49", rd(49), lambda p, u, i: _wt_anchors._anchors(p, u, i, None, "x"))
check("no page: the reply says no anchor was added and why", f"no anchor added for {P(4281)}: " in r and "names no page" in r and not listed(), (r, listed()))
item(50, subject="[home] no project", project="", needs=[BACK], next=f"team-back: read {P(4282)}")
r = _pr.note("a50", rd(50), lambda p, u, i: _wt_anchors._anchors(p, u, i, None, "x"))
check("no project: the reply says the item has no project page", f"no anchor added for {P(4282)}: the item has no project page" in r, r)

# ================================================================ a create
anchors(projects_alpha=[])
out = create(f"team-back: read {P(4290)}")
out = out[1] if isinstance(out, tuple) else out
check("create: the reply says the anchor was added scoped to the item", f"anchor added: {P(4290)} (scope: this item)" in out, out)
check("create: …and it is stored, scoped to the created item", len(listed()) == 1 and listed()[0][0] == P(4290) and len(listed()[0][1]) == 1, listed())

# ================================================================ no URL: the reply is as before
anchors(projects_alpha=[])
item(51, subject="[home] plain", needs=[BACK])
r = nxt("a51", "team-back: do the thing")
check("plain: a step with no URL adds nothing and says nothing", "anchor added" not in r and "no anchor" not in r and listed() == [], (r, listed()))

# ================================================================ a work line cut mid-URL
from stackshot.model import steps as _st, work as _wk
def _reg(step_text, spec=None):
    st = _wk.apply(_st._step(step_text), spec or {})
    return _st.tag_of(st)["text"], _pr.pull_urls(_pr.open_texts({"owner": U["home-front"], "next": step_text, "steps": [st]}))
_W = "https://github.com/ab/stack/pull/1051"
for _name, _t in (("plain", f"team-back: check {_W} log"), ("bold", f"team-back: check **{_W}** log"), ("double space", f"team-back:  check  {_W} log"),
                  ("tab", f"team-back: check\t{_W} log"), ("cut at 40 inside the number", f"team-back: see {_W} log")):
    _line, _got = _reg(_t)
    check(f"cut line ({_name}): only pull/1051 registers, never the number the cut leaves", len(_line) == 40 and _got == [_W], (_line, _got))
_short = "team-back: check the release log"
_given = _wk.apply(_st._step(_short), {"text": "https://github.com/a/b/pull/7", "state": "in progress"})
_m = {"owner": U["home-front"], "next": _short, "steps": [_given]}
check("given line: a writer-supplied short line naming a short full URL still registers", _pr.pull_urls(_pr.open_texts(_m)) == ["https://github.com/a/b/pull/7"], _pr.open_texts(_m))
_t = "team-back: check the long release review notes PR 1051 log"
_line, _ = _reg(_t)
_p = [(_t, False), (_line, True)]
check("shorthand: PR 1051 cut to PR 1 in a derived line gives no hint for 1, the step's own PR 1051 is read", _line.endswith("PR 1") and len(_line) == 40 and _pr.shorthands(_p, []) == ["1051"], (_line, _pr.shorthands(_p, [])))
_line = "x" * 20 + " " + _W + " and more"
check("followed: a full-length line whose URL is followed by text is still read", len(_line) >= 40 and _pr.pull_urls([(_line, True)]) == [_W], _line)

print(f"\n{len(ran) - len(fails)}/{len(ran)} checks passed")
sys.exit(1 if fails else 0)
