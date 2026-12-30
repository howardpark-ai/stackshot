"""The write checks of Next: the rules a line of next is refused by and the writer every line of next remembers.

Each part below was a suite of its own; tests/_parts.py runs each in a child process of its own (a fresh interpreter, scratch folder and config), so no part sees another's state.

    tests/run-suite next_writes  -> exit 0 / 1"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _parts, _env


def part_next_rules():
    """Scenario test for the write checks of Next (rules N1, N3, N6 and N7 of that design) — fixture data, the tools called in-process, no live store, no network.

Covers, through stackshot_create and stackshot_update (a session's write):
  N1  a line of next that names no one is refused, naming the line and the fix; a line opening `<session>:`, `Oliver:` or an outside party's name passes; a sub-line (`- `) under a step passes, one with
      no step above it is refused; a line stored before the rule that names no one is still read (his), and a session's valid write beside it goes through
  N3  the old open step plus added words (a tail, a parenthetical) is refused and nothing is written; marking the step done and writing the next as a new step passes; a genuine rewording passes
  N6  a create with no open step is refused, one that asks Oliver (his server-made step) passes; a write that takes the last open step off an item that stays open is refused (done on it, `next=none`,
      clear_next); a close is exempt; an item that had no open step before is not refused for an unrelated write
  N7  a commit id, a test count, a past-tense status, a since-time stamp, "at work since" and a mid-line status word are noted in the reply and the write goes through; "release PR #16", "merge PR #12
      after green CI", a condition and a `Oliver:` line are quiet
Internal writers (_update in service/update.py, _wt_create._create, create_item, the answer, the hold and the wake pass) are not judged: only the two tools mark a session's write.

    tests/run-suite next_writes        → exit 0 / 1"""
    import json, logging, os, pathlib, re, subprocess, sys, time

    SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
    import _scratch, _instance, _stored_roles
    tmp = _scratch.mkdtemp(prefix="nextrulestest-"); T = pathlib.Path(tmp)
    BOARD = "https://board.example.org"


    def write_toml():
        toml = _instance.apply(_instance.base_toml())
        toml = _instance.set_person(toml)
        for pat, rep in ((r'(?m)^prefixes = .*$', 'prefixes = ["[work] ", "[home] "]'), (r'(?m)^board_url = "[^"]*"', f'board_url = "{BOARD}"'),
                         (r'(?m)^base_url = "[^"]*"', f'base_url = "{BOARD}"'),
                         (r'(?m)^ui_open = true', 'ui_open = false'), (r'(?m)^sync = false', 'sync = true'), (r'(?m)^issues_repo = ""', 'issues_repo = "o/r"'),
                         (r'(?m)^api_url = "[^"]*"', 'api_url = "http://127.0.0.1:9"'), (r'(?m)^token_file = ""', f'token_file = "{tmp}/github.token"')):
            toml, n = re.subn(pat, rep, toml); assert n == 1, pat
        _env.write(tmp, toml)


    write_toml()
    (T / "github.token").write_text("test-token\n")
    for d in ("store/a", "fleet/a", "state/anchor-hub", "brain/projects", "secrets"): (T / d).mkdir(parents=True)
    OWNER = "00000000-0000-4000-8000-000000000001"
    AGENT = "00000000-0000-4000-8000-000000000002"
    now = time.time()
    (T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "testbox", "claude": "1.0.0"}))
    (T / "fleet/a/sessions.json").write_text(json.dumps({OWNER: {"name": "home-here", "machine": "a", "seen": now}, AGENT: {"name": "home-agent", "machine": "a", "seen": now}}))
    (T / "store/projects.json").write_text(json.dumps({"pages": {"projects/alpha": {"title": "Alpha", "name": "Alpha", "org": "home", "tags": [], "type": "project",
                                                                                    "session": "home-agent", "status": "active", "board": [], "board_open": 0}}}))
    _stored_roles.backfill(T / "store")
    DESC = "- Goal: A thing, finished when it works"
    ASK = "Decide: whether to ship it now · Recommend: ship · Stakes: a day either way · By: no date"
    OPTS = [{"label": "Wait", "line": "Wait for the next release", "recommended": False}, {"label": "Ship", "line": "Ship it now as it is", "recommended": True}]
    def item(i, status="open", **meta):
        base = {"owner": OWNER, "project": "projects/alpha", "needs": ["home-agent"], "next": "home-agent: build it"}
        base.update(meta)
        for k in [k for k, v in base.items() if v is None]: base.pop(k)
        (T / f"store/a/{i}.json").write_text(json.dumps({"id": str(i), "subject": f"[home] item a{i}", "description": DESC, "status": status,
                                                         "updated": now - 3600, "state_updated": now - 3600, "confirmed": now - 3600, "metadata": base}))
    for i in range(1, 60):
        item(i)                                                       # items in the agent's hands, one open step each
    for i in (6, 7, 8, 55, 56, 57): item(i, next="home-agent: write the docs")        # the step the N3 checks work on
    item(40, next="build the old thing")                              # stored before N1: a line that names no one
    item(41, next=None, needs=[])                                     # an item that stored no open step at all
    (T / "store/next-id").write_text("60"); (T / "store/anchors.json").write_text("{}")
    (T / "brain/projects/alpha.md").write_text("---\ntitle: Alpha\n---\n\n# Alpha\n")
    git = lambda *a: subprocess.run(["git", "-C", f"{tmp}/store", "-c", "user.name=t", "-c", "user.email=t@example.invalid", *a], check=True, capture_output=True)
    git("init", "-q"); git("add", "-A"); git("commit", "-q", "-m", "fixture")
    sys.path.insert(0, STACK); logging.disable(logging.INFO)
    fails = []; ran = []
    def check(name, cond, got=None):
        ran.append(name)
        if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:900]}" if got is not None else ""))
    def rd(i): return json.loads((T / f"store/a/{i}.json").read_text())
    def mt(i): return rd(i)["metadata"]

    from stackshot.web import server; from stackshot.web.tools import anchors as _wt_anchors; from stackshot.web.tools import route as _wt_route; from stackshot.model import steps as S; from stackshot.model import nextlines as NL; from stackshot.model import next_rules as NR
    from stackshot.service import answer as answer_svc
    from stackshot.web.tools import notes as _notes_tool
    from stackshot.service import item_read as _item_read
    from stackshot.service import update as _update_svc
    from stackshot.fleet import sessions_registry as _fleet_sessions_registry
    from stackshot.github import ghsync as _gh
    from stackshot.core import config as _cfg
    from stackshot.web import render as _rmod
    from fastmcp.exceptions import ToolError
    from stackshot.web import publish as _web_publish
    from stackshot.service import wakes as wakes_svc
    from stackshot.web.tools import complete as _wt_complete
    from stackshot.web.tools import create as _wt_create
    from stackshot.web.tools import update as _wt_update
    from stackshot.service import writes
    from stackshot.waits import waiting as _WT  # the wait is stored as one date, until: these read it as the old fields were read
    hd_ = lambda m: bool(m.get("hold") or _WT.stored_until(m))
    wk_ = lambda m: _WT.wake_value(m)
    ab_ = lambda m: _WT.stored_until(m) or m.get("ask_by")
    for p_ in (T / "store/a").glob("*.json"):       # as a session's write leaves them: each line remembers who wrote it (next_by), so a session's next replaces its own lines
        j_ = json.loads(p_.read_text()); m_ = j_["metadata"]
        if m_.get("next", "").startswith("home-agent:"):
            m_["next_by"] = [[AGENT, NL.key_of(m_["next"])]]; p_.write_text(json.dumps(j_))
    _env.no_publish()
    _env.no_owing_note()        # the page rule is not under test here
    told = []
    _env.notices(lambda gid, owner, note, tag="wake": told.append((gid, owner, note, tag)))
    def refused(name, f, *want, i=None):
        was = rd(i) if i is not None else None
        try:
            out = f(); check(name, False, out)
        except ToolError as e:
            check(name, all(w in str(e) for w in want) and (was is None or rd(i) == was), str(e))
    def upd(i, **kw): return _wt_update.stackshot_update(f"a{i}", sender="home-agent", **kw)
    def mk(**kw):
        kw = {"subject": "[home] a new thing", "description": DESC, "project": "projects/alpha", "next": "home-agent: build it", "sender": "home-agent", "mover": "home-agent", **kw}
        return _wt_create.stackshot_create(**kw)
    def files(): return sorted(p.name for p in (T / "store/a").glob("*.json"))
    def st(i): return [(x["status"], x["text"]) for x in S.view(mt(i), keeper=OWNER)]
    OPEN = lambda t: ("open", t)

    # ---- N1: a line that names no one
    # N1 is the one rule on who may be named: the model guard `next_unnamed` (model_guards.py) lets any `<name>:` through, and a session's unnamed line is refused by N1 before the guard sees it (checked further down with guards ON).
    # The checks in this block run with the guards off so that they stay about N1 alone, and the internal-writer checks do too (the guard still judges a script's unnamed line).
    import contextlib
    @contextlib.contextmanager
    def noguards():
        g = _cfg.CFG.setdefault("model", {}); was = g.get("guards", True); g["guards"] = False
        try: yield
        finally: g["guards"] = was
    with noguards():
        before = files()
        refused("create: an unnamed next line is refused, naming the line and the fix", lambda: mk(next="build it"), "names no one", '"build it"', "open the line with who takes it: `<session>:`, `Oliver:` or the outside party's name")
        check("…and nothing is created", files() == before, files())
        refused("create: the second line unnamed is refused too (one step, one action, one named actor)", lambda: mk(next="home-agent: build it\ntest it"), "names no one", '"test it"')
        refused("create: with three unnamed lines the others are counted", lambda: mk(next="build it\ntest it\nship it"), "names no one", "and 2 more")
        for who in ("home-agent", "Oliver", "Kim", "Anthropic support"):
            try:
                r = mk(next=f"home-agent: build it\n{who}: do the next thing" if who != "home-agent" else "home-agent: do the next thing"); ok = r.startswith("created")
            except ToolError as e:
                ok, r = False, str(e)
            check(f"create: a line opening `{who}:` passes", ok, r)
        r = mk(next="home-agent: build it\n- check the log\n- then say so")
        check("create: a sub-line (`- `) under a named step belongs to it and passes", r.startswith("created"), r)
        refused("create: a `- ` line with no step above it is refused", lambda: mk(next="- check the log"), "names no one", "check the log")
        refused("create: a numbered line with no step above it is refused", lambda: mk(next="1. check the log\nhome-agent: build it"), "names no one", "check the log")

        refused("update: an unnamed next line is refused and the item is unchanged", lambda: upd(1, next="wait for the build"), "names no one", '"wait for the build"', "open the line with who takes it", i=1)
        refused("update: the same through an unnamed line after a named one", lambda: upd(1, next="home-agent: build it\nwait for the build"), "names no one", i=1)
        r = upd(2, next="home-agent: build it\n- check the log")
        check("update: a named step with a sub-line passes and the item holds both lines", "home-agent: build it" in mt(2)["next"] and "- check the log" in mt(2)["next"], (r, mt(2)))
        r = upd(3, next="home-agent: build it\nOliver: pick the path")
        check("update: `Oliver:` passes (his line is named)", "Oliver: pick the path" in mt(3)["next"], (r, mt(3)))
        r = upd(4, next="Kim: send the contract\nhome-agent: build it")
        check("update: an outside party's name opens a step", "Kim: send the contract" in mt(4)["next"], (r, mt(4)))

    # N1 is the one rule while [model] guards is ON (the production default): the model guard next_unnamed lets any `<name>:` through, an outside party's among them, and an unnamed line is refused once, by N1
    check("guards are on for these checks (the production default)", _item_read._model_guards_on(), None)
    r = mk(next="home-agent: build it\nKim: send the contract")
    check("guards ON, create: an outside party's name opens a step and the item is created", r.startswith("created"), r)
    r = mk(next="Anthropic support: answer the ticket\nhome-agent: build it")
    check("guards ON, create: a name of two words passes too", r.startswith("created"), r)
    r = upd(49, next="home-agent: build it\nKim: send the contract")
    check("guards ON, update: an outside party's name passes", "Kim: send the contract" in mt(49)["next"], (r, mt(49)))
    r = mk(next="home-agent: build it\n- check the log\n- then say so")
    check("guards ON, create: a `- ` sub-line at column 0 under a named step passes (the guard no longer refuses it)", r.startswith("created"), r)
    for nm, f in (("create", lambda: mk(next="build it")), ("update", lambda: upd(50, next="build it"))):
        try:
            f(); check(f"guards ON, {nm}: an unnamed line is refused", False, "not refused")
        except ToolError as e:
            m = str(e)
            check(f"guards ON, {nm}: an unnamed line is refused once, by N1's message, with no second refusal from the model guard", m.startswith("Refused: a line of next names no one") and m.count("Refused") == 1 and "does not say who takes it" not in m and "open the line with who takes it" in m, m)
    refused("guards ON, update: a stray `- ` line with no step above it is refused by N1", lambda: upd(50, next="- check the log"), "names no one", i=50)
    # the board item part 3 (the part 2 reviewer's notes b and c): a label is no actor; a role in parentheses after the name is fine; a missing space after the colon is refused with its own hint
    refused("N1 (b): a `Status:` line is refused, and the refusal says a label is no actor", lambda: upd(51, next="home-agent: build it\nStatus: the build is green"), "names no one", "`Status:` is a label", "name the actor first", i=51)
    refused("N1 (b): `Note:`, `Result:` and `Done:` are labels too", lambda: upd(51, next="Note: read the log"), "`Note:` is a label", i=51)
    refused("N1 (b): `Status:` with no space after it gets the label hint", lambda: upd(51, next="Status:green"), "`Status:` is a label", i=51)
    check("N1 (b): unnamed() lists a label line and does not take it for a step that a bullet may belong to", NR.unnamed("Status: ok\n- sub") == ["Status: ok", "- sub"] and NR.unnamed("home-agent: a\nStatus: ok") == ["Status: ok"], NR.unnamed("Status: ok\n- sub"))
    check("N1 (b): a real name that only starts like a label passes (`Updates team`, `Done by`)", NR.unnamed("Updates team: send it\nNotes bot: file it") == [], NR.unnamed("Updates team: send it"))
    r = upd(52, next="home-agent (builder): build the docs", dropped=[1])
    check("N1 (c): a role in parentheses after the name is the name's, and the line is stored as written", st(52)[-1] == OPEN("home-agent (builder): build the docs") and S.opener("home-agent (builder): build the docs") == "home-agent", (r, st(52)))
    r = upd(53, next="home-agent: build it\nKim (the vendor): send the contract")
    check("N1 (c): an outside party with a role passes", "Kim (the vendor): send the contract" in mt(53)["next"], (r, mt(53)))
    refused("N1 (c): no space after the colon (`home-agent:do`) is refused with the fix named", lambda: upd(54, next="home-agent:do the build"), "names no one", "put a space after the colon", "`home-agent: do", i=54)
    check("N1 (c): a link is no opener and gets no spacing hint, a sentence with a colon neither", NR.hint("see https://example.org/x") == "" and NR.hint("build it") == "", NR.hint("see https://example.org/x"))
    check("N1 (c): hint() of a plain line without a name is empty and of a label names it", NR.hint("Status: ok").startswith("`Status:` is a label") and NR.hint("home-agent:do it").startswith("put a space"), NR.hint("home-agent:do it"))
    # the guard itself, for the writes N1 does not judge (a script's, the server's own): any name passes, an unnamed line is refused
    from stackshot.model import model_guards as _MG
    _it = lambda nx: {"id": "a1", "status": "open", "subject": "[home] x", "description": "- x", "metadata": {"project": "projects/alpha", "next": nx, "mover": "home-agent", "needs": ["home-agent"]}}
    _ctx = _MG.Ctx(label=_fleet_sessions_registry._session_label, shown=_gh.shown)
    _keys = lambda nx: [p.key for p in _MG.check(_it(nx), _ctx, touched={"next"})[0]]
    check("model guard next_unnamed: an outside name, a two-word name and a sub-line under a named step pass", "next_unnamed" not in _keys("Kim: send it\nhome-agent: do it\n- sub") and "next_unnamed" not in _keys("Anthropic support: answer it"), _keys("Kim: send it"))
    check("model guard next_unnamed (part 3): a `Status:` label is no name for it either, and its message carries the hint",
          "next_unnamed" in _keys("Status: the build is green") and "is a label" in " ".join(p.text for p in _MG.check(_it("Status: green"), _ctx, touched={"next"})[0] if p.key == "next_unnamed"), _keys("Status: green"))
    check("model guard next_unnamed: a line with no name is still refused (a script's write is no N1 write)", "next_unnamed" in _keys("send it") and "next_unnamed" in _keys("- check the log"), _keys("send it"))

    # the pure matcher, the words that take lines off, and the ask line a client writes first
    check("unnamed: the words none and clear and an empty text are no line", NR.unnamed("none") == [] and NR.unnamed("clear") == [] and NR.unnamed("-") == [] and NR.unnamed("") == [], NR.unnamed("none"))
    check("unnamed: named lines and their sub-lines are quiet; an unnamed line and a stray bullet are listed",
          NR.unnamed("home-agent: a\n- sub\nOliver: b\nKim: c") == [] and NR.unnamed("a thing\n- sub") == ["a thing", "- sub"] and NR.unnamed("home-agent: a\nand then b") == ["and then b"], NR.unnamed("a thing\n- sub"))
    check("unnamed: the ask line a client without the ask parameter writes first is no unnamed line", NR.unnamed(f"{ASK}\nhome-agent: build it", skip_first=lambda ln: _rmod.parse_ask(ln) is not None) == [], NR.unnamed(f"{ASK}\nhome-agent: build it"))
    with noguards():
        r = upd(5, next=f"{ASK}\nhome-agent: build it")
    check("update: an ask written as the first next line by a client without the ask parameter is not refused as unnamed", "home-agent: build it" in mt(5)["next"], (r, mt(5)))

    # a line stored before the rule is read as it was: his; a session's valid write beside it goes through
    check("legacy: a stored line that names no one is still read, as an open step", st(40) == [OPEN("build the old thing")], st(40))
    r = upd(40, next="home-agent: look at the old thing")
    check("legacy: a session's valid write beside the stored unnamed line goes through; the old line stays on the list, untouched",
          OPEN("build the old thing") in st(40) and OPEN("home-agent: look at the old thing") in st(40), (r, st(40)))
    refused("legacy: a session cannot write the unnamed line itself (it is refused as a new line)", lambda: upd(40, next="home-agent: look at the old thing\nbuild the old thing again"), "names no one", i=40)

    # ---- N3: nothing leaves the list
    refused("N3: the old step plus a progress clause is refused, nothing written", lambda: upd(6, next="home-agent: write the docs, builder at work since 23:28"), "with words added", "never rewritten to add progress", "done=[1]", i=6)
    refused("N3: the old step plus a parenthetical is refused", lambda: upd(6, next="home-agent: write the docs (green on 3 of 4 jobs)"), "with words added", "dropped=[1]", "project page", i=6)
    refused("N3: the old step plus a tail of words is refused", lambda: upd(6, next="home-agent: write the docs and then merge it"), "with words added", i=6)
    refused("N3: a closing full stop on the old text is no escape", lambda: upd(6, next="home-agent: write the docs. Then it is done"), "with words added", i=6)
    r = upd(6, next="home-agent: tell Oliver it is done", done=[1])
    check("N3: marking the step done and writing the next as a new step passes: the old stays on the list as done, the new is open", st(6) == [("done", "home-agent: write the docs"), OPEN("home-agent: tell Oliver it is done")], (r, st(6)))
    r = upd(7, next="home-agent: run the migration by hand", dropped=[1])
    check("N3: a genuine rewording that is not the old text plus words passes (the old drops, the new is added)", [s for s, _ in st(7)][-2:] == ["dropped", "open"] and OPEN("home-agent: run the migration by hand") in st(7), (r, st(7)))
    # the board item part 3 (reviewer note d): the step marked dropped stays on the list, so the extended line that replaces it loses nothing
    r = upd(55, next="home-agent: write the docs, then the examples", dropped=[1])
    check("N3 (d): the old step marked dropped and the extended line written passes: the old stays as dropped, the extended one is open", st(55) == [("dropped", "home-agent: write the docs"), OPEN("home-agent: write the docs, then the examples")], (r, st(55)))
    r = upd(56, next="home-agent: write the docs and then merge it", done=[1])
    check("N3 (d): the old step marked done and the extended line written passes", st(56) == [("done", "home-agent: write the docs"), OPEN("home-agent: write the docs and then merge it")], (r, st(56)))
    refused("N3 (d): the extended line with the old step left unmarked is still refused, and the refusal says the old step carries no mark", lambda: upd(57, next="home-agent: write the docs (green on 3 of 4 jobs)"), "with words added", "left without a mark", "dropped=[1]", i=57)
    r = upd(8, next="home-agent: write the docs")
    check("N3: sending the same open step again changes nothing", st(8) == [OPEN("home-agent: write the docs")], st(8))
    check("grows(): old plus words at a boundary, or old plus a parenthetical", NR.grows("home-a: write the docs", "home-a: write the docs (green)") and NR.grows("home-a: write the docs", "home-a: write the docs, now at work since 23:28")
          and NR.grows("home-a: write the docs.", "home-a: write the docs and merge") and NR.grows("home-a: wait (1 job)", "home-a: wait (2 jobs)"), None)
    check("grows(): a different action, the same text, a word merely continued and a shorter text are no growth",
          not NR.grows("home-a: write the docs", "home-a: run the migration") and not NR.grows("home-a: write the docs", "home-a: write the docs") and not NR.grows("home-a: write the docs", "home-a: write the docss")
          and not NR.grows("home-a: write the docs and merge", "home-a: write the docs") and not NR.grows("", "x"), None)

    # ---- N6: an open item has an open step
    refused("N6 create: a session's create with no next at all is refused", lambda: mk(next=""), "has no open step in next", "who takes it")
    with noguards():
        refused("N6 create: the word none is no step either", lambda: mk(next="none"), "has no open step in next")
    r = mk(next="", needs="decision", ask=ASK, options=OPTS, mover="Oliver")
    check("N6 create: an item that asks Oliver (his server-made step) is not refused for a missing next", r.startswith("created"), r)
    refused("N6 update: done on the last open step of an item that stays open is refused, nothing written", lambda: upd(10, done=[1]), "no open step in next", "complete", i=10)
    refused("N6 update: `next=none` that takes the last open step off (marked dropped) is refused", lambda: upd(11, next="none", dropped=[1]), "no open step in next", i=11)
    refused("N6 update: clear_next that leaves no open step is refused", lambda: upd(12, clear_next=True), "no open step in next", i=12)
    r = upd(13, next="home-agent: build it\nhome-agent: second step")
    r = upd(13, done=[1])
    check("N6 update: done on one of two open steps passes (one stays open)", st(13) == [("done", "home-agent: build it"), OPEN("home-agent: second step")], (r, st(13)))
    r = upd(14, done=[1], next="home-agent: the step after")
    check("N6 update: done on the last step with a new step in the same write passes", st(14) == [("done", "home-agent: build it"), OPEN("home-agent: the step after")], (r, st(14)))
    r = _wt_complete.stackshot_complete("a15", outcome="done", reason="finished", description="- Goal: A thing, finished", sender="home-agent")
    check("N6: closing the item (complete) is exempt: the last open step goes with it", rd(15)["status"] == "completed", (r, rd(15)["status"]))
    # the board item part 3 (reviewer note a): a parked item needs the step its wake leads to
    import datetime as _dt3
    _w3 = (_dt3.date.today() + _dt3.timedelta(days=3)).isoformat()
    refused("N6 hold (a): a hold that drops the last step is refused with the parked-item text: a parked item needs a step, the one its wake leads to", lambda: upd(58, hold=True, wake=_w3, wait_basis=f"the vendor ships the part {_w3}", dropped=[1]),
            "no open step in next", "a parked item needs a step too", "the one its wake leads to", "look again", "the park keeps the item out of sight", i=58)
    r = upd(58, hold=True, wake=_w3, wait_basis=f"the vendor ships the part {_w3}", next=f"home-agent: look again at the vendor part on {_w3}", dropped=[1])
    check("N6 hold (a): a hold that carries a wake step in the same call passes: the old step is dropped, the wake step is open, the item is held", hd_(mt(58)) and st(58) == [("dropped", "home-agent: build it"), OPEN(f"home-agent: look again at the vendor part on {_w3}")], (r, st(58)))
    refused("N6 (a): an item that is not held gets the ordinary text, with no mention of parking", lambda: upd(59, next="none", dropped=[1]), "no open step in next", "an open item always has an open step", i=59)
    r = upd(41, priority="p2")
    check("N6: an item that had no open step before is not refused for an unrelated write (the hold restriction: only a write that takes the last open step off is refused)", mt(41).get("priority") == "p2", (r, mt(41)))
    r = upd(41, next="home-agent: take it up")
    check("…and a write that gives it a step passes", st(41) == [OPEN("home-agent: take it up")], (r, st(41)))
    r = upd(17, needs="decision", ask=ASK, options=OPTS)

    r = upd(17, done=[1])
    check("N6: his server-made open step counts: marking the session's last own step done on an item that asks him passes", ("done", "home-agent: build it") in st(17) and any(s == "open" and t.startswith("Oliver:") for s, t in st(17)), (r, st(17)))

    # ---- N7: a step is an action, never a status (a commit hash in a new line is refused; the rest are notes)
    ids = iter(range(18, 39))
    def n7(name, text, quiet=False, *want):
        i = next(ids)
        try:
            r = upd(i, next=f"home-agent: {text}", dropped=[1])
        except ToolError as e:
            check(name, False, str(e)); return
        note = "next reads like a report" in r
        ok = (not note) if quiet else (note and all(w in r for w in want))
        check(name, ok and f"home-agent: {text}" in mt(i)["next"], r)
    hj = next(ids)
    refused("N7: a commit id in a new line is refused, naming the hash, the line and the fix", lambda: upd(hj, next="home-agent: merge 015cc0de01 after the checks", dropped=[1]),
            "the commit hash 015cc0de01", '"home-agent: merge 015cc0de01 after the checks"', "project page", "a link", i=hj)
    for text, kind in (("rerun the suite, 12 tests passed so far", "a test count"), ("merged to main", "a past-tense report"), ("PR #12 merged, release it", "a past-tense report"),
                       ("the export is merged and live; tell the reviewer", "a past-tense report")):
        refused(f"N7: a new line that reads as a report is refused: {text!r}", lambda t=text: upd(hj, next=f"home-agent: {t}", dropped=[1]), "reads like a report", kind, "project page", i=hj)
    wk = next(ids)
    for text in ("watch the deploy, at work since 23:28", "builder at work since the PR went up"):
        refused(f"N7: an `at work since` stamp is refused: {text!r}", lambda t=text: upd(wk, next=f"home-agent: {t}", dropped=[1]), "reads like a report", "a since-time stamp", i=wk)
    wm = next(ids)
    _update_svc._update(f"a{wm}", next="ops-check: watch it", dropped=[1], sender="ops-check")      # the sender of the next call has no open step, so its work status makes one
    refused("N7: a step made from a work status is held to the same rule", lambda: upd(wm, work="12 tests passed"), "reads like a report", "a test count", i=wm)
    n7("N7: `since 23:28` alone is noted, not refused (it scopes the action)", "review the run since 23:28", False, "a since-time stamp")
    n7("N7: a bare `PR #12 live` is noted, not refused", "tell Oliver PR #12 live", False, "a past-tense report")
    n7("N7: `release PR #16` is an action and stays quiet (the PR number false positive)", "release PR #16", True)
    n7("N7: `merge PR #12 after green CI` is an action and stays quiet", "merge PR #12 after green CI", True)
    n7("N7: a condition before a status word is quiet (`once PR #12 is live`)", "tell Oliver once PR #12 is live", True)
    n7("N7: `check that it is deployed` is quiet", "check that it is deployed", True)
    n7("N7: a plain action line is quiet", "write the release notes", True)
    n7("N7: a PR link alone is quiet", "review [PR 16](https://github.com/o/r/pull/16)", True)
    n7("N7: a commit id in a link target is quiet", "read [the diff](https://github.com/o/r/commit/015cc0de015c)", True)
    n7("N7: a hash that is the object of a wait is quiet (`when GitHub removes commit <hash>`)",
       "when GitHub removes commit 0201c0d (or support replies), trim the comment and close", True)
    n7("N7: a hash after `once` is quiet", "once 0202c0d reaches main, tag the release", True)
    refused("N7: a hash that reports a merge is refused (`merge at <hash>`), a later `after` in another clause changes nothing",
            lambda: upd(hj, next="home-agent: PR #7 re-checked, merge at 0202c0d; release after #5", dropped=[1]), "0202c0d", i=hj)
    refused("N7: a status sub-line with a hash is refused", lambda: upd(hj, next="home-agent: cover the gaps\n- at b900d16: 4 covered in code, 2 not", dropped=[1]), "b900d16", "at b900d16: 4 covered", i=hj)
    refused("N7: two lines with a hash are one refusal that counts the second", lambda: upd(hj, next="home-agent: fix the faults (head dc35e3b)\n- based on head d041fc0cc; lines are still long", dropped=[1]), "dc35e3b", "(and 1 more)", i=hj)
    refused("N7: a reword that adds a hash is refused", lambda: upd(hj, reword={1: "home-agent: fix the faults (head dc35e3b)"}), "dc35e3b", i=hj)
    _update_svc._update(f"a{hj}", next="home-agent: review head dc35e3b", dropped=[1], sender="home-agent")      # a line stored before the check (a server's write is not judged)
    r = upd(hj, next="home-agent: review head dc35e3b\nhome-agent: tell the reviewer")
    check("N7: a stored line with a hash sent back unchanged is not refused", ("open", "home-agent: review head dc35e3b") in st(hj) and ("open", "home-agent: tell the reviewer") in st(hj), (r, st(hj)))
    r = upd(hj, reword={2: "home-agent: review the fix"})
    check("N7: a reword that takes the hash out passes", ("open", "home-agent: review the fix") in st(hj), (r, st(hj)))
    def passes(name, f, has):
        try:
            r = f(); check(name, has(), r)
        except ToolError as e:
            check(name, False, str(e))
    kj, old = next(ids), "home-agent: review head dc35e3b"
    _update_svc._update(f"a{kj}", next=f"{old}\n  (waiting on CI)\nhome-agent: tell the reviewer", dropped=[1], sender="home-agent")      # stored before the check
    noted = f"{old}\n  (CI is back)"
    passes("N7: a stored step with a hash reworded with a changed note passes", lambda: upd(kj, reword={2: noted}), lambda: ("open", noted) in st(kj))
    passes("N7: a stored step with a hash reworded to the same first line passes", lambda: upd(kj, reword={2: old}), lambda: ("open", old) in st(kj))
    upd(kj, done=[2])
    passes("N7: a done step with a hash sent again in a later next passes", lambda: upd(kj, next=f"{old}\nhome-agent: tell the reviewer"), lambda: ("open", old) in st(kj))
    from stackshot.model import field_gates as _fg7
    for text in ("cancel order 3f2a9c1e", "resume session 3f2a9c1e", "install the build released 20261228a", "run `git show 015cc0de01` on the server",
                 "read [015cc0de01](https://github.com/o/r/commit/015cc0de01)", "once 0202c0d reaches main, tag the release"):
        got = _fg7.next_hash_faults(f"home-agent: {text}", set())
        check(f"N7: a hex string that is no quoted result is not refused: {text!r}", not got, got)
    for text in ("review head `dc35e3b`", "pushed dc35e3b, wait for CI", "merged to main, 015cc0de01"):
        check(f"N7: a commit id quoted as a result is refused: {text!r}", _fg7.next_hash_faults(f"home-agent: {text}", set()), text)
    from stackshot.model import next_rules as _nr7
    for ln, quiet in (("lane-example: when GitHub removes commit 0201c0d (or support replies), trim the comment and close", True),
                      ("lane-example: wait until 0203c0d is gone from the fork, then close", True),
                      ("lane-example: after 0204c0d is deployed, close", True),
                      ("lane-example: merged at 0202c0d, close the item", False),
                      ("lane-example: the fix landed in 0204c0d, tell the reviewer", False),
                      ("lane-example: pushed 0205c0d, wait for CI", False),
                      ("lane-example: wait for the fix in 0204c0d to deploy", False),
                      ("lane-example: head 0205c0d, review it", False),
                      ("lane-example: reviewed (merge, head 0205c0d), release it", False),
                      ("lane-example: after the rebase the fix is 0202c0d", False),
                      ("lane-example: once CI is green the fix is 0202c0d", False),
                      ("lane-example: tests pass after 0202c0d", False),
                      ("lane-example: this PR reverts 0204c0d", False),
                      ("lane-example: once 0204c0d reaches main, tag the release", True),
                      ("lane-example: until the 0204c0d is gone, hold", True)):
        hit = "a commit hash" in _nr7.report_signals(ln)
        check(f"N7: {'a hash that is waited on is quiet' if quiet else 'a hash that reports finished work is noted'}: {ln!r}", hit != quiet, _nr7.report_signals(ln))
    for text in ("turn the export on as soon as PR #12 is live", "tell the reviewer once the export is live", "fix the PR 12 test", "rerun PR #12 checks",
                 "review [the fix](https://github.com/o/r/commit/015cc0de01)", "merge [the branch with 12 tests](https://github.com/o/r/pull/12)", "run `grep -c '12 tests' run.log` on the server",
                 "fix 3 tests", "re-check the 12 tests", "after PR 12 deployed, check it", "make sure it is live", "check whether PR 12 deployed", "confirm it is merged", "merge once all checks are green"):
        got = _fg7.next_report_faults(f"home-agent: {text}", set(), "a create")
        check(f"N7: an action is not refused as a report: {text!r}", not got, got)
    for line in ("home-agent: 3 tests failed, look", "home-agent: all tests green", "home-agent: 12/12 tests, ship it", "ops-check: PR 12 deployed"):
        got = _fg7.next_report_faults(line, set(), "a create")
        check(f"N7: a report is refused: {line!r}", bool(got), got)
    rj, past = next(ids), "home-agent: the export is merged"
    _update_svc._update(f"a{rj}", next=past, dropped=[1], sender="home-agent")      # stored before the check
    passes("N7: a stored report line sent back unchanged is not refused", lambda: upd(rj, next=f"{past}\nhome-agent: tell the reviewer"), lambda: ("open", past) in st(rj))
    refused("N7: a reword into a report is refused", lambda: upd(rj, reword={2: "home-agent: 12 tests passed"}), "a test count", i=rj)
    i = next(ids)
    r = upd(i, next="home-agent: build it\nOliver: merged 015cc0de01 to main, run `uptime` to confirm")
    check("N7: a `Oliver:` line is exempt from the signals", "next reads like a report" not in r and "Oliver: merged" in mt(i)["next"], r)
    before = files()
    refused("N7: a create with a commit hash is refused", lambda: mk(next="home-agent: merged to main, 015cc0de01"), "015cc0de01")
    check("…and nothing is created", files() == before, files())
    refused("N7: a create with a past-tense report is refused", lambda: mk(next="home-agent: merged to main"), "reads like a report")
    r = mk(next="home-agent: PR #12 live, release it")
    check("N7: a create notes it too and still creates", r.startswith("created") and "next reads like a report" in r, r)
    check("N7: the note says a step is an action and sends results to the project page", "project page" in _notes_tool._report_note("home-agent: merged to main") and "never a status" in _notes_tool._report_note("home-agent: merged to main"), None)

    # ---- internal writers are not judged: only the two tools mark a session's write
    check("the flag is off outside the tools", not writes.session_next(), None)
    # the older model guard (next_unnamed) judges every write while [model] guards is on, the server's own among them: these checks run with it off so that the rule under test is N1/N3/N6
    _ng = noguards(); _ng.__enter__()
    try:
        r = _update_svc._update("a44", next="build it, no name on the line", sender="home-agent", dropped=[1])
        check("internal: _update with an unnamed line is not refused (a script's, the router's and the server's own writes read the line as they always did)", "build it, no name" in mt(44)["next"], (r, mt(44)))
    except ToolError as e:
        check("internal: _update with an unnamed line is not refused", False, str(e))
    try:
        _update_svc._update("a45", next="home-agent: write the docs", sender="home-agent", dropped=[1])
        r = _update_svc._update("a45", next="home-agent: write the docs, now at work since 23:28", sender="home-agent", dropped=[2])
        check("internal: _update is not held to N3 (an old step plus words is accepted as before)", "at work since 23:28" in mt(45)["next"], (r, mt(45)))
    except ToolError as e:
        check("internal: _update is not held to N3", False, str(e))
    try:
        r = _update_svc._update("a46", next="none", sender="home-agent", dropped=[1])
        check("internal: _update that leaves no open step is not refused (N6 is a session's write only)", rd(46)["status"] == "open", (r, mt(46)))
    except ToolError as e:
        check("internal: _update that leaves no open step is not refused", False, str(e))
    try:
        r = _wt_create._create(subject="[home] made by the server", description=DESC, project="projects/alpha", owner="home-agent", next="")
        check("internal: _wt_create._create with no next is not refused (the router, the cold call and the recycle write create items this way)", str(r).startswith("created"), r)
    except ToolError as e:
        check("internal: _wt_create._create with no next is not refused", False, str(e))
    try:
        r = _wt_create._create(subject="[home] made by the server again", description=DESC, project="projects/alpha", owner="home-agent", next="an unnamed line")
        check("internal: _wt_create._create with an unnamed line is not refused", str(r).startswith("created"), r)
    except ToolError as e:
        check("internal: _wt_create._create with an unnamed line is not refused", False, str(e))
    refused("a refused tool call leaves the flag off again", lambda: mk(next="build it"), "names no one")
    check("…the flag is off after a tool call, refused or not", not writes.session_next(), None)
    _ng.__exit__(None, None, None)
    upd(47, needs="decision", ask=ASK, options=OPTS)
    r = answer_svc._answer("a47", "Ship", "", "")
    check("internal: his answer ticks his step without a refusal, with the session's own step still open", r == "decision" and ("done", "Oliver: whether to ship it now → Ship") in st(47) and OPEN("home-agent: build it") in st(47), (r, st(47)))
    import datetime as _dt
    _w = (_dt.date.today() + _dt.timedelta(days=3)).isoformat()
    r = upd(48, hold=True, wake=_w, wait_basis=f"the vendor ships the part {_w}")
    check("a hold through the tool keeps the step it had (an item on hold has the step its wake leads to)", hd_(mt(48)) and st(48) == [OPEN("home-agent: build it")], (r, st(48)))
    wakes_svc.wake_pass(_dt.datetime.now(_dt.timezone.utc) + _dt.timedelta(days=10))
    check("the wake pass over the held item raises no refusal and leaves its step", not hd_(mt(48)) and st(48) == [OPEN("home-agent: build it")], (mt(48), st(48)))

    print(("ok" if not fails else "FAILED") + f": next_rules scenario, {len(ran)} checks" + (f", {len(fails)} failed" if fails else "")); sys.stdout.flush(); os._exit(1 if fails else 0)


def part_next_writer():
    """Scenario test for next by writer (Tue Oct 27th 2026) — fixture data, no live store, no network, no server socket.

An item's `next` used to be one list that every update(next=...) replaced, so two sessions with lines on one item wiped each other's. Now every line
remembers its writer (the session whose update wrote it, kept in metadata.next_by beside the unchanged metadata.next text; nextlines.py):

  * update(next=…) replaces only the sender's own lines, in the place of the first of them (at the end when it had none); other writers' lines stay
  * next="none" removes only the sender's lines; an empty next is "not passed"; clear_next=true wipes every line, and with next given sets the sender's after
  * a line stored before this change has no writer and is the keeper of record's (resolved when read, written on the next save that touches next)
  * a line that names another session, written by me, is mine: the writer is the sender, not the name the line starts with
  * create's lines are the creator's (the keeper of record's); a close clears next and the writers; a reopen's next is the reopener's
  * get shows the lines exactly as before, no writer; a text with one writer is stored verbatim
  * the pieces of nextlines.py: split (a fenced block and indented lines stay with their line), carry (the migration's write), lift_first (the ask lifted out of next)

    tests/run-suite next_writes        → exit 0 / 1"""
    import json, os, re, sys, pathlib, logging, time
    SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
    import _scratch, _instance, _stored_roles
    tmp = _scratch.mkdtemp(prefix="nextwritertest-"); T = pathlib.Path(tmp)
    toml = _instance.apply(_instance.base_toml())
    # this suite is about whose lines are in next, its writes replace next wholesale; the checklist has its own suite: checklist
    _env.write(tmp, toml, prefixes=True, require_marks=False)
    for d in ("store/a", "store/g", "fleet/a", "state/anchor-hub", "brain/projects"): (T / d).mkdir(parents=True)
    MAIN, GEN, ENG = "falcon-main", "heron-engineer", "falcon-engineer"
    NAMES = (MAIN, GEN, ENG)
    U = {n: f"00000000-0000-4000-8000-00000000000{i}" for i, n in enumerate(NAMES, 1)}
    (T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "testbox", "claude": "1.0.0"}))
    (T / "fleet/a/sessions.json").write_text(json.dumps({u: {"name": n, "machine": "a"} for n, u in U.items()}))
    (T / "store/next-id").write_text("10"); (T / "store/anchors.json").write_text("{}")
    (T / "brain/projects/example.md").write_text("---\ntype: project\ntitle: Stackshot\ndisplay-name: falcon\nagents:\n  falcon-main: builds it\n---\n\n# x\n", encoding="utf-8"); import subprocess as _sp; [_sp.run(["git", "-C", f"{tmp}/brain", "-c", "user.name=t", "-c", "user.email=t@example.invalid", *a], check=True, capture_output=True) for a in (("init", "-q"), ("add", "-A"), ("commit", "-q", "-m", "pages"))]      # the pages are a git checkout, as an instance's are: a debt settles on a read of it that works
    sys.path.insert(0, STACK); logging.disable(logging.INFO)
    fails = []; ran = []
    def check(name, cond, got=None):
        ran.append(name)
        if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:700]}" if got is not None else ""))

    from stackshot.projects import pages as p
    _stored_roles.follow(p, T / "store", T / "brain")
    p.cmd_registry(quiet=True)
    from stackshot.web import server; from stackshot.web.tools import anchors as _wt_anchors; from stackshot.web.tools import route as _wt_route; from stackshot.model import nextlines as NL; from stackshot.model import ids as _model_ids
    from stackshot.service import asks as asks_svc
    from stackshot.service import update as _update_svc
    from stackshot.service import store as _service_store
    from stackshot.waits import handoff as _ho
    from stackshot.core import config as _cfg
    from stackshot.core import instance as _core_instance
    from stackshot.core import members as _own_members
    from fastmcp.exceptions import ToolError
    from stackshot.web import publish as _web_publish
    from stackshot.service import migrations as migsvc
    from stackshot.service import handoff as handoff_svc
    from stackshot.web.tools import complete as _wt_complete
    from stackshot.web.tools import create as _wt_create
    from stackshot.web.tools import get as _wt_get
    from stackshot.web.tools import update as _wt_update
    from stackshot.service import telling
    _cfg.CFG.setdefault("model", {})["guards"] = False      # fixture sessions the guards would judge; the write guards have their own suite
    _env.no_publish()
    _env.no_owing_note()
    STK = "projects/example"
    DESC = "- Goal: A thing\n- It lives here\n- Done when done"
    def create(next, sender=MAIN, **kw):
        r = _wt_create.stackshot_create(subject="[home] a thing", description=DESC, project=STK, sender=sender, next=next, **kw)
        return _model_ids._norm_id(r.split()[1])
    def upd(gid, sender, **kw): return _update_svc._update(gid, sender=sender, **kw)
    def rd(gid): return json.loads(_service_store._path(gid).read_text())
    def nx(gid): return rd(gid)["metadata"].get("next")
    def who(gid):
        m = rd(gid)["metadata"]
        names = {u: n for n, u in U.items()}
        return [names.get(w, w) for w in NL.writers_of(m, m.get("owner") or "")]
    def lines(gid): return (nx(gid) or "").splitlines()
    def refused(name, f, *want):
        try:
            out = f(); check(name, False, out)
        except ToolError as e:
            check(name, all(w in str(e) for w in want), str(e))

    # ================================================================ create: the lines are the creator's
    K1 = f"{MAIN}: decide the shape"
    g = create(K1)
    check("create: next is stored as given", nx(g) == K1, nx(g))
    check("create: the writer is the creator, the keeper of record", who(g) == [MAIN], who(g))
    check("create: the pair holds the canonical id, not the name", rd(g)["metadata"]["next_by"][0][0] == U[MAIN], rd(g)["metadata"].get("next_by"))
    refused("create with no next is refused for a session (N6)", lambda: create(""), "has no open step in next")
    g_none = _model_ids._norm_id(_wt_create._create(subject="[home] a thing", description=DESC, project=STK, owner=MAIN).split()[1])     # the server's own write is not judged
    check("create with no next stores neither next nor next_by", "next" not in rd(g_none)["metadata"] and "next_by" not in rd(g_none)["metadata"], rd(g_none)["metadata"])

    # ================================================================ two senders each keep their lines
    A1, B1 = f"{GEN}: build batch 2", f"{ENG}: release it"
    upd(g, GEN, next=A1)
    check("a second sender's next is added after the keeper's line, not instead of it", lines(g) == [K1, A1], nx(g))
    upd(g, ENG, next=B1)
    check("a third sender's line is added too: each keeps theirs", lines(g) == [K1, A1, B1], nx(g))
    check("…and the writers are the three senders", who(g) == [MAIN, GEN, ENG], who(g))

    # ================================================================ a sender replacing its own lines keeps order and position
    A1b, A1c = f"{GEN}: build batch 2, part a", f"{GEN}: build batch 2, part b"
    upd(g, GEN, next=f"{A1b}\n{A1c}")
    check("replacing my lines puts the new ones where mine stood, the others untouched", lines(g) == [K1, A1b, A1c, B1], nx(g))
    K1b = f"{MAIN}: decided"
    upd(g, MAIN, next=K1b)
    check("the keeper replacing its line keeps the first place", lines(g) == [K1b, A1b, A1c, B1], nx(g))
    upd(g, ENG, next=f"{ENG}: release it now")
    check("the last writer replacing its line keeps the last place", lines(g)[-1] == f"{ENG}: release it now" and len(lines(g)) == 4, nx(g))
    upd(g, GEN, next=f"{GEN}: one line")
    check("two of my lines replaced by one: it takes the place of the first", lines(g) == [K1b, f"{GEN}: one line", f"{ENG}: release it now"], nx(g))
    check("…and the writers follow the lines", who(g) == [MAIN, GEN, ENG], who(g))

    # ================================================================ an empty next removes nothing; "none" removes only the sender's lines
    before = nx(g)
    upd(g, GEN, description="- Goal: A thing\n- It lives here\n- Done when different")
    check("an empty next is next not passed: an update of the description leaves every line", nx(g) == before, nx(g))
    upd(g, GEN, next="none")
    check('next="none" removes only the sender\'s lines', lines(g) == [K1b, f"{ENG}: release it now"], nx(g))
    check("…and their writers", who(g) == [MAIN, ENG], who(g))
    upd(g, GEN, next="none")
    check('next="none" from a sender with no lines changes nothing', lines(g) == [K1b, f"{ENG}: release it now"], nx(g))
    upd(g, ENG, next="clear")
    check('next="clear" is the same as "none"', lines(g) == [K1b], nx(g))
    upd(g, MAIN, next="-")
    check('removing the last line leaves no next and no next_by', "next" not in rd(g)["metadata"] and "next_by" not in rd(g)["metadata"], rd(g)["metadata"])

    # ================================================================ clear_next wipes all
    g2 = create(K1)
    upd(g2, GEN, next=A1); upd(g2, ENG, next=B1)
    check("fixture: three writers", lines(g2) == [K1, A1, B1], nx(g2))
    upd(g2, ENG, clear_next=True)
    check("clear_next wipes every line, whoever wrote it", "next" not in rd(g2)["metadata"] and "next_by" not in rd(g2)["metadata"], rd(g2)["metadata"])

    # ================================================================ clear_next with next: clear first, then the sender's lines
    upd(g2, MAIN, next=K1)
    upd(g2, GEN, next=A1)
    upd(g2, ENG, clear_next=True, next=B1)
    check("clear_next with next: everything is wiped, then the sender's lines are set", lines(g2) == [B1], nx(g2))
    check("…and they are the sender's", who(g2) == [ENG], who(g2))
    upd(g2, GEN, next=A1)
    check("…and the next sender adds beside them", lines(g2) == [B1, A1], nx(g2))

    # ================================================================ legacy lines with no writer belong to the keeper
    LEG1, LEG2 = f"{MAIN}: old one", f"{GEN}: old two (the keeper wrote this line naming {GEN})"
    nowt = time.time() - 86400
    leg = {"id": "40", "subject": "[home] old", "description": DESC, "status": "open", "updated": nowt, "state_updated": nowt, "confirmed": nowt,
           "metadata": {"owner": U[MAIN], "project": STK, "next": f"{LEG1}\n{LEG2}"}}
    def legacy():
        (T / "store/a/40.json").write_text(json.dumps(leg))
    legacy()
    gl = "a40"
    check("legacy: lines with no pair read as the keeper's", who(gl) == [MAIN, MAIN], who(gl))
    upd(gl, GEN, next=A1)
    check("legacy: another session's next leaves the legacy lines alone", lines(gl) == [LEG1, LEG2, A1], nx(gl))
    check("legacy: …and the save writes the writer of every line (the keeper's, then the sender's)", who(gl) == [MAIN, MAIN, GEN] and len(rd(gl)["metadata"]["next_by"]) == 3, rd(gl)["metadata"].get("next_by"))
    upd(gl, GEN, next=f"{GEN}: again")
    check("legacy: a line that names me but was written by the keeper is not mine to replace", lines(gl) == [LEG1, LEG2, f"{GEN}: again"], nx(gl))
    upd(gl, MAIN, next=f"{MAIN}: new one")
    check("legacy: the keeper replaces its legacy lines (as one block) and the other sender's stay", lines(gl) == [f"{MAIN}: new one", f"{GEN}: again"], nx(gl))
    legacy()
    upd(gl, MAIN, next="none")
    check('legacy: the keeper\'s next="none" removes its legacy lines', "next" not in rd(gl)["metadata"], rd(gl)["metadata"])
    legacy()
    upd(gl, ENG, clear_next=True)
    check("legacy: clear_next from any sender wipes legacy lines too", "next" not in rd(gl)["metadata"], rd(gl)["metadata"])
    legacy()
    upd(gl, ENG, next=B1)
    upd(gl, ENG, next="none")
    check("legacy: a sender who only added a line and removes it leaves the legacy lines as they were", lines(gl) == [LEG1, LEG2], nx(gl))

    # ================================================================ a line naming another session, written by me, is mine
    g4 = create(K1)
    upd(g4, GEN, next=f"{MAIN}: please review (this line is the engineer's)")
    check("a line that names the keeper, written by the engineer, is the engineer's", who(g4) == [MAIN, GEN], who(g4))
    upd(g4, MAIN, next=f"{MAIN}: second line of mine")
    check("…so the keeper's replacement leaves it", lines(g4) == [f"{MAIN}: second line of mine", f"{MAIN}: please review (this line is the engineer's)"], nx(g4))
    upd(g4, GEN, next=f"{GEN}: done reviewing")
    check("…and the engineer's replacement takes it", lines(g4) == [f"{MAIN}: second line of mine", f"{GEN}: done reviewing"], nx(g4))
    upd(g4, U[GEN], next=f"{GEN}: by id")
    check("the sender by transcript id is the same writer as by name", lines(g4) == [f"{MAIN}: second line of mine", f"{GEN}: by id"], nx(g4))

    # ================================================================ a write with no sender is the keeper's
    g5 = create(K1)
    upd(g5, GEN, next=A1)
    _update_svc._update(g5, next=f"{MAIN}: server-side")
    check("a write that names no sender is the keeper of record's: it replaces the keeper's line", lines(g5) == [f"{MAIN}: server-side", A1], nx(g5))

    # ================================================================ close and reopen
    g6 = create(K1)
    upd(g6, GEN, next=A1)
    upd(g6, GEN, status="completed", outcome="done", reason="finished", description="- Goal: A thing\n- Done")
    m6 = rd(g6)["metadata"]
    check("a close (update) clears next and the writers", "next" not in m6 and "next_by" not in m6, m6)
    upd(g6, ENG, status="open", next=B1)
    check("reopen: the new next is the reopener's", lines(g6) == [B1] and who(g6) == [ENG], (nx(g6), who(g6)))
    _wt_complete.stackshot_complete(g6, outcome="done", reason="finished", description="- Goal: A thing\n- Done a second time", sender=ENG)
    check("the complete tool clears them too", "next_by" not in rd(g6)["metadata"] and "next" not in rd(g6)["metadata"], rd(g6)["metadata"])

    # ================================================================ get is unchanged
    g7 = create(K1)
    upd(g7, GEN, next=A1)
    got = _wt_get.stackshot_get(g7)
    check("get shows the lines as one list, as before", f"next:\n{K1}\n{A1}" in got, got[-400:])
    check("…with no writer shown: the `next:` block is the lines and nothing else", "next_by" not in got and got.split("next:\n", 1)[1].split("\nchecklist:")[0].strip() == f"{K1}\n{A1}" and U[GEN] not in got, got[-400:])
    g8 = create("  - home-x: indented bullet\n\n  - home-y: another\n")
    check("a text with one writer is stored exactly as written (blank lines, indents, trailing newline)", nx(g8) == "  - home-x: indented bullet\n\n  - home-y: another\n", repr(nx(g8)))
    upd(g8, MAIN, next="  - home-z: replaced\n")
    check("…and a replacement by that writer too", nx(g8) == "  - home-z: replaced\n", repr(nx(g8)))

    # the form gates still judge what is written
    refused("a next line over the limit is still refused", lambda: upd(g7, GEN, next=f"{GEN}: " + "word " * 80), "a line of next is")
    check("…and the refused write changed nothing", lines(g7) == [K1, A1], nx(g7))

    # ================================================================ the pieces of nextlines
    fence = f"{GEN}: run this\n```\nline one\n\nline two\n```\nnext line\n{ENG}: x\n  indented under x\n(a server note)"
    check("split: a fenced block (a blank line inside it too) stays with its line; a top-level line starts a new one; indented and note lines stay",
          NL.split(fence) == [f"{GEN}: run this\n```\nline one\n\nline two\n```", "next line", f"{ENG}: x\n  indented under x\n(a server note)"], NL.split(fence))
    check("split: empty and blank texts have no lines", NL.split("") == [] and NL.split(" \n\n") == [] and NL.split(None) == [])
    eq = lambda x, y: x == y
    m = {"owner": "K"}
    NL.write(m, "a: 1\nb: 2", "w1", "K", eq)
    NL.write(m, "c: 3", "w2", "K", eq)
    NL.write(m, "a: 1 edited", "w1", "K", eq)
    check("write: three writes, two writers: each writer's lines are replaced in their place", m["next"] == "a: 1 edited\nc: 3" and NL.writers_of(m, "K") == ["w1", "w2"], m)
    m = {"owner": "K"}
    NL.write(m, "same: line", "w1", "K", eq)
    merged = NL.write(m, "same: line", "w2", "K", eq)
    check("write: a line another writer's open line already reads is not added a second time: it stays the first writer's, and the write says so", NL.writers_of(m, "K") == ["w1"] and m["next"] == "same: line" and merged == [("same: line", "w1")], (m, merged))
    merged = NL.write(m, "- **same: line**\nw2: more", "w2", "K", eq)
    check("write: …a list marker, bold marks and spacing do not make another line; the sender's other lines are added", m["next"] == "same: line\nw2: more" and NL.writers_of(m, "K") == ["w1", "w2"] and len(merged) == 1, (m, merged))
    NL.write(m, "same: line\nsame: line", "w1", "K", eq)
    check("write: a writer's own copies of a line stay its own, as many as it writes (no collapse)", m["next"].count("same: line") == 2 and NL.writers_of(m, "K").count("w1") == 2, m)
    m2 = {"owner": "K", "next": "x: 1\ny: 2\nz: 3", "next_by": [["w1", NL.key_of("x: 1")], ["w2", NL.key_of("y: 2")], ["w3", NL.key_of("z: 3")]]}
    m2["next"] = "x: 1\nz: 3"          # a write that takes a line out without knowing writers (the ask lifted out of next)
    check("resolve: a line is found by its text, so taking one out leaves the others' writers right", NL.writers_of(m2, "K") == ["w1", "w3"], NL.writers_of(m2, "K"))
    old = {"owner": "K", "next": "x: 1\ny: 2", "next_by": [["w1", NL.key_of("x: 1")], ["w2", NL.key_of("y: 2")]]}
    new = {"owner": "K", "next": "w1: x: 1\nw2: y: 2", "next_by": old["next_by"]}      # the migration named the lines
    NL.carry(old, new, "K")
    check("carry: lines renamed by a write that knows no writers keep theirs by position", NL.writers_of(new, "K") == ["w1", "w2"] and new["next_by"][0][1] == NL.key_of("w1: x: 1"), new)
    new2 = {"owner": "K", "next": "only one"}
    NL.carry(old, new2, "K")
    check("carry: a different count falls back to the keeper", NL.writers_of(new2, "K") == ["K"], new2)

    ASK = "Decide: a thing · Recommend: yes · Stakes: none · By: no date"
    # the ask lifted out of next (a client with no ask parameter): only within the sender's own lines, with the lines under it, the others' writers right
    mk = {"owner": "K", "needs": ["decision"]}
    NL.write(mk, ASK, "w1", "K", eq)
    NL.write(mk, "w2: do it", "w2", "K", eq)
    asks_svc._lift_ask(mk, refresh=True)
    check("_lift_ask (no writer): the ask line leaves next, the line after it stays with its writer", mk.get("ask", "").startswith("Decide:") and mk["next"] == "w2: do it" and NL.writers_of(mk, "K") == ["w2"] and len(mk["next_by"]) == 1, mk)
    mk = {"owner": "K", "needs": ["decision"]}
    NL.write(mk, ASK, "K", "K", eq)
    NL.write(mk, "w2: do it", "w2", "K", eq)
    out = asks_svc._lift_ask(mk, refresh=True, writer="w2", keeper="K")
    check("_lift_ask: another writer's ask-shaped head is not the sender's line: nothing is lifted", out == "" and "ask" not in mk and mk["next"] == f"{ASK}\nw2: do it", (out, mk))
    mk = {"owner": "K", "needs": ["decision"]}
    NL.write(mk, "K: first", "K", "K", eq)
    NL.write(mk, f"{ASK}\n  and a detail under it\nw2: do it", "w2", "K", eq)
    NL.write(mk, "w3: last", "w3", "K", eq)
    out = asks_svc._lift_ask(mk, refresh=True, writer="w2", keeper="K")
    check("_lift_ask: the sender's own ask line is lifted from the middle of next, its indented line with it", mk.get("ask") == ASK and "and a detail" not in mk["next"], (out, mk))
    check("…the sender's next line stays, and the others' writers are right", mk["next"] == "K: first\nw2: do it\nw3: last" and NL.writers_of(mk, "K") == ["K", "w2", "w3"], mk)
    mk = {"owner": "K", "needs": ["decision"]}
    NL.write(mk, ASK, "w1", "K", eq)
    NL.write(mk, ASK, "w2", "K", eq)
    asks_svc._lift_ask(mk, refresh=True, writer="w2", keeper="K")
    check("_lift_ask: two identical lines of two writers: the pair of the line taken out goes, the other's stays", mk.get("next") == ASK and NL.writers_of(mk, "K") == ["w1"], mk)

    # a first line that would glue onto another writer's entry is refused, and nothing is stored
    GL = "  waiting until Friday for X"
    before = (nx(g4), rd(g4)["metadata"].get("next_by"))
    refused("glue: an indented first line after another session's line is refused", lambda: upd(g4, ENG, next=f"{GL}\n{ENG}: step"), "next must start with a line naming who takes the step")
    refused("glue: …so is a parenthesised one", lambda: upd(g4, ENG, next="(a note)\nx: y"), "next must start with a line naming")
    refused("glue: …and a fenced one", lambda: upd(g4, ENG, next="```\nrm -rf x\n```"), "next must start with a line naming")
    check("glue: …and nothing was stored", (nx(g4), rd(g4)["metadata"].get("next_by")) == before, (nx(g4), before))
    _cfg.CFG["model"]["guards"] = True
    refused("glue: with the guards on, the wait-word line cannot slip past them behind another writer's entry", lambda: upd(g4, ENG, next=f"{GL}\n{ENG}: step"), "next must start with a line naming")
    _cfg.CFG["model"]["guards"] = False
    upd(g_none, ENG, next=f"{GL}\n{ENG}: step")
    check("glue: the same text is fine when nothing stands above it (it is the first entry)", nx(g_none) == f"{GL}\n{ENG}: step", nx(g_none))
    mg = {"owner": "K"}
    NL.write(mg, "a: 1", "w1", "K", eq)
    try:
        NL.write(mg, "```\nfoo\n```", "w2", "K", eq); ok_ = False
    except NL.NextFormError:
        ok_ = True
    check("write: lines that would not read back as the same lines raise before anything is stored", ok_ and mg["next"] == "a: 1" and NL.writers_of(mg, "K") == ["w1"], mg)

    # server-written lines (the cold call, a script) are the keeper's, which a session can replace
    gc = create(K1)
    upd(gc, GEN, next=A1)
    upd(gc, _ho.COLD, next=f"{_own_members.first_name()}: answer the ask on the item", clear_next=True)
    check("cold call: its line is stored with the keeper as the writer, not 'cold-call'", who(gc) == [MAIN] and nx(gc) == f"{_own_members.first_name()}: answer the ask on the item", (nx(gc), who(gc), rd(gc)["metadata"].get("next_by")))
    upd(gc, MAIN, next=f"{MAIN}: his answer is in, carry on")
    check("cold call: …so the keeper's next replaces it and it does not outlive his answer", lines(gc) == [f"{MAIN}: his answer is in, carry on"], nx(gc))
    upd(gc, GEN, next=A1)
    upd(gc, "a script on testbox", next=f"{MAIN}: from a script")
    check("a script's line is the keeper's too", who(gc) == [MAIN, GEN] and lines(gc)[0] == f"{MAIN}: from a script", (nx(gc), who(gc)))

    # a line with no writer at write time: the keeper's when there is one, else any sender's to replace
    me = {"owner": "K", "next": "x: 1", "next_by": [["", NL.key_of("x: 1")]]}
    NL.write(me, "w1: mine", "w1", "K", eq)
    check("empty writer with a keeper: the line goes to the keeper, and another sender leaves it", NL.writers_of(me, "K") == ["K", "w1"] and me["next"] == "x: 1\nw1: mine", me)
    me = {"owner": "", "next": "x: 1"}
    NL.write(me, "w1: mine", "w1", "", eq)
    check("empty writer and no keeper: any sender's write replaces it", me["next"] == "w1: mine" and NL.writers_of(me, "") == ["w1"], me)

    # the owner-change notice: the line set, or that lines were removed, never someone else's head line
    told = []
    put_back = _env.notices(lambda gid, to, line, tag="wake": told.append((to, line)))
    gn = create(f"{ENG}: keeper line", sender=GEN)
    upd(gn, GEN, mover=ENG)      # the notice goes to the item's mover alone
    upd(gn, MAIN, next=f"{MAIN}: my line")
    check("notice: a session setting a line is reported with that line, not the head of the list", any(f"set next: {MAIN}: my line" in l for _, l in told), told)
    told.clear(); telling.OWNER_HEARD.clear()      # one notice per item per window
    upd(gn, MAIN, next="none")
    check("notice: removing its own lines says so and quotes no one's line", any("removed their next lines" in l for _, l in told) and not any("set next:" in l for _, l in told), told)
    told.clear(); telling.OWNER_HEARD.clear()      # one notice per item per window
    upd(gn, MAIN, next=f"{ENG}: keeper line")
    check("notice: setting a line identical to another session's says nothing about next", not any("set next:" in l for _, l in told), told)
    put_back()

    # the migration's own write: a nameless line given a name keeps its writer
    gm = _model_ids._norm_id(_wt_create._create(subject="[home] a thing", description=DESC, project=STK, owner=MAIN, next="nameless line").split()[1])     # a line stored before N1: only the server's own write can make one now
    upd(gm, GEN, next=f"{GEN}: second")
    it = _service_store._load(gm)
    res = migsvc.migrate_one({"item": gm, "set": {"next": f"{MAIN}: nameless line\n{GEN}: second"}, "drop": [], "expect": it["updated"], "expect_sig": migsvc.migrate_sig(gm, it), "kind": "named"})
    check("migration: the apply goes through", res.get("action") == "set", res)
    check("migration: the lines it named keep their writers", lines(gm) == [f"{MAIN}: nameless line", f"{GEN}: second"] and who(gm) == [MAIN, GEN], (nx(gm), who(gm)))

    # the write guards on next's text judge the lines the write set, not lines another session wrote
    _cfg.CFG["model"]["guards"] = True
    nowt = time.time() - 86400
    (T / "store/a/41.json").write_text(json.dumps({"id": "41", "subject": "[home] old", "description": DESC, "status": "open", "updated": nowt, "state_updated": nowt, "confirmed": nowt,
                                                  "metadata": {"owner": U[MAIN], "project": STK, "next": "do the thing (an unnamed line stored before the guard)"}}))
    upd("a41", GEN, next=f"{MAIN}: a named line by the engineer")
    check("guards: a session's valid line is not refused for the keeper's old nameless line beside it", lines("a41") == ["do the thing (an unnamed line stored before the guard)", f"{MAIN}: a named line by the engineer"], nx("a41"))
    refused("guards: …but a nameless line of the sender's own is still refused", lambda: _wt_update.stackshot_update("a41", sender=GEN, next="a nameless line of mine"), "names no one")
    check("…and the refused write changed nothing", len(lines("a41")) == 2 and who("a41") == [MAIN, GEN], (nx("a41"), who("a41")))
    _cfg.CFG["model"]["guards"] = False

    # a notice quotes the line the writer wrote, not the head of lines others wrote
    mn = {"owner": U[MAIN], "next": f"{MAIN}: head line"}
    NL.write(mn, f"{GEN}: the engineer's line", U[GEN], U[MAIN], handoff_svc.ho_same)
    check("next_head: the writer's own first line when it wrote one", telling.next_head(mn, GEN) == f"{GEN}: the engineer's line", telling.next_head(mn, GEN))
    check("next_head: the head of the list for a session with no line, or none named", telling.next_head(mn, ENG) == f"{MAIN}: head line" and telling.next_head(mn, "") == f"{MAIN}: head line")

    # ================================================================ the tool text says it
    tools = {t.name: t for t in __import__("asyncio").run(server.mcp.list_tools())}
    TOOLS = {n: t.description or "" for n, t in tools.items()}
    check("update: the description says next replaces only your own lines and clear_next wipes all", "next replaces only your own lines" in TOOLS["update"] and "clear_next=true wipes every line" in TOOLS["update"], TOOLS["update"][:200])
    check("update: clear_next is a parameter", "clear_next" in tools["update"].parameters["properties"], list(tools["update"].parameters["properties"])[-5:])
    check("create: the description says each line remembers its writer", "remembers the session whose write put it there" in TOOLS["create"])
    check("the connector's instructions say an update replaces only your own lines", "replaces only your own lines of next" in server.mcp.instructions)
    check("no tool text still says next replaces the list", not any(re.search(r"next[^.]{0,40}replaces the (whole )?list", t) for t in TOOLS.values()) and "next replaces the whole" not in server.mcp.instructions)

    print(("ok" if not fails else "FAILED") + f": next_writer scenario, {len(ran)} checks" + (f", {len(fails)} failed" if fails else "")); sys.stdout.flush(); os._exit(1 if fails else 0)


_parts.main(__file__, "next_writes", [("next_rules", part_next_rules, []), ("next_writer", part_next_writer, [])])
