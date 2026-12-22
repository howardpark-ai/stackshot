"""Who may ask for a member's personal source, the record of the consent and the consent step.

Each part below was a suite of its own; tests/_parts.py runs each in a child process of its own (a fresh interpreter, scratch folder and config), so no part sees another's state.

    tests/run-suite consent_asks  -> exit 0 / 1"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _parts


def part_consent_create():
    """Scenario test for who may give a shared item a wait on a member's own account (stage 2 of the personal-source consent build: service/consent_ask.py `refusal`, called by the create and update
writes in service/create.py and service/update.py, and `[[members]] personal_board` in core/members.py) — made-up data, a temp folder, the create and update tools called as a session calls them,
no live store, no network. Two members; with `[consent] enforce_from` set, an item that would wait on a member's mail thread:

  * is filed by an agent listed in that member's `agents`: stored, and the consent step asks the member as before;
  * is refused to a colleague (a session that is nobody's agent, or another member's agent) with one line that says to ask the member through the shared board, and nothing is written;
  * is refused when a colleague's update gives an item that does not wait on the thread such a wait (the stored item is as it was), and an update that leaves an item's wait alone is not refused;
  * is the member's own when the sender is the member (the function; no session sends as a member);
  * changes nothing on a board of one member, with `enforce_from` unset, or for a source no member owns (a GitHub anchor);
  * the member's record keeps `personal_board`, empty by default.

    tests/run-suite consent_asks  → exit 0 / 1"""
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


def part_consent_record():
    """Scenario test for the consent record of a shared item that waits on a member's personal source (model/consent.py, service/consent_ask.py) — fixture data, no network, no server socket.

A shared board never reads a person's own account, so an item on it that waits on one is told by the member's own personal board. `metadata.consent` is where the item says what the member agreed to:
{source, condition, item, member, state, may_cross}. This suite covers the honest-display half (the step that asks and the answer to it come later):

  * the record: a whole one passes; an unknown state, a missing or extra field, a multi-line or long text and a summary before the member's B are refused; check_fields (model/model.py) says the same;
  * `get`: an anchor the shared board does not read says so, and with no consent that a member's personal board would have to tell the item; with a consent it says where it stands, and a `consent:` line
    names the source, the condition, the item and what may cross, with no content;
  * the item page: the same, as a Notices-seen row and a Consent row;
  * the catalog keys and the text of `get` agree;
  * `[consent] enforce_from`: `would_ask` lists none while unset or not a date; with it, the open items of a shared board made on or after that day that wait on a personal-source anchor with no consent,
    and not a closed item, an older one, one with a consent, one on a GitHub anchor, or any item of a personal board; a new item carries its `created` stamp; the config notes say a bad value;
  * the reference of an open question (model/ask_ref.py): an item with no consent keeps the exact reference it had; one with a consent has another, and a changed state changes it again.

    tests/run-suite consent_asks        -> exit 0 / 1"""
    import html, json, os, re, sys, pathlib, time, logging, datetime as dt
    SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
    import _scratch, _instance
    tmp = _scratch.mkdtemp(prefix="consent-record-"); T = pathlib.Path(tmp)
    toml = _instance.apply(_instance.base_toml())
    toml = toml.replace('session_links = "~/.local/state/salamander/fleet"', 'session_links = ""', 1); assert 'session_links = ""' in toml
    for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"),
                     ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"), ("project_touch", f"{tmp}/touch"), ("rules", f"{tmp}/RULES.md")):
        toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
    toml, n = re.subn(r'(?m)^prefixes = .*$', 'prefixes = ["[work] ", "[home] "]', toml); assert n == 1
    toml = _instance.set_person(toml)
    (T / "stackshot.toml").write_text(toml, encoding="utf-8")
    os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off", STACKSHOT_FLEET_DIR=f"{tmp}/fleet"); os.environ.pop("STACKSHOT_URL", None)
    for d in ("store/a", "fleet/a", "state/anchor-hub", "brain/projects"): (T / d).mkdir(parents=True)
    now = time.time(); DAY = 86400.0
    (T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "testbox", "claude": "1.0.0"}))
    (T / "fleet/a/sessions.json").write_text(json.dumps({}))
    (T / "store/projects.json").write_text(json.dumps({"pages": {"projects/alpha": {"title": "Alpha", "name": "Alpha", "org": "home", "tags": [], "type": "project", "session": "home-here", "status": "active", "board": [], "board_open": 0}}}))
    (T / "brain/projects/alpha.md").write_text("---\ntitle: Alpha\n---\n\n# Alpha\n")
    (T / "store/next-id").write_text("90"); (T / "store/anchors.json").write_text("{}")
    day = lambda n: (dt.date.today() + dt.timedelta(days=n)).isoformat()
    GM, GH = "gmail:0123456789abcdef", "github:acme/widgets#7"
    C = {"source": "the mail thread with a supplier", "condition": "a reply", "item": "a12", "member": "member-a", "state": "B", "may_cross": "none"}
    def item(i, anchor=GM, status="open", created=None, **meta):
        su = now - 3 * DAY
        d = {"id": str(i), "subject": f"[home] item {i}", "description": "A thing. It lives here.", "status": status, "updated": su, "state_updated": su, "confirmed": su,
             "metadata": {"owner": "home-here", "project": "projects/alpha", "next": "home-other: wait", "wait_kind": "anchor", "wait_anchor": anchor, "wait_event": "a reply", "ask_by": day(5),
                          "mover": "home-other", "needs": [], "watch": {"set_at": now - 2 * DAY}, **meta}}
        if created is not None: d["created"] = created
        (T / f"store/a/{i}.json").write_text(json.dumps(d))
    item(1); item(2, consent=C); item(3, consent={**C, "state": "declined"}); item(4, consent={**C, "state": "asked"}); item(5, consent={**C, "state": "stopped"}); item(6, anchor=GH)

    sys.path.insert(0, STACK); logging.disable(logging.INFO)
    fails = []; ran = []
    def check(name, cond, got=None):
        if callable(cond):
            try: cond = cond()
            except Exception as e: cond, got = False, f"{e.__class__.__name__}: {e}"
        ran.append(name)
        if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:900]}" if got is not None else ""))

    try:
        from stackshot.model import consent as K
    except ImportError as e:
        K = None; check("the consent module exists (stackshot/model/consent.py)", False, e)
    from stackshot.model import model as _mdl, ask_ref
    from stackshot.web.ui import render as ui_render
    from stackshot.web import server      # installs the item readers hooks (web/wiring.py)
    from stackshot.web.tools import get as _wt_get
    from stackshot.core import config_notes

    # ---- 1. the record
    check("a whole record passes, and every state of the list", lambda: not K.faults(C) and all(not K.faults({**C, "state": s}) for s in K.STATES) and K.STATES == ("none", "asked", "A", "B", "declined", "stopped"))
    check("an unknown state is refused, the word named", lambda: any("state" in w and "'Z'" in w for w in K.faults({**C, "state": "Z"})), None)
    check("an unknown may_cross is refused", lambda: bool(K.faults({**C, "may_cross": "all"})))
    check("a missing field and an extra key are refused (a key outside the six could hold the text)", lambda: bool(K.faults({k: v for k, v in C.items() if k != "member"})) and bool(K.faults({**C, "body": "the mail text"})))
    check("a text over one line or over the length is refused: the record never holds content", lambda: bool(K.faults({**C, "source": "a\nb"})) and bool(K.faults({**C, "source": "x" * 201})) and not K.faults({**C, "source": "x" * 200}))
    check("a summary is refused until the member's B", lambda: bool(K.faults({**C, "state": "asked", "may_cross": "summary"})) and not K.faults({**C, "may_cross": "summary"}))
    check("a value that is no object is refused; none passed is no record", lambda: bool(K.faults("B")) and K.parse(None) == (None, []) and K.of({}) is None and K.of({"consent": {"state": "A"}}) is None)
    check("check_fields accepts a whole consent and refuses an unknown state", lambda: _mdl.check_fields({"consent": C}) == [] and any("state" in w for w in _mdl.check_fields({"consent": {**C, "state": "Z"}})) and _mdl.check_fields({"goal": "x"}) == [])

    # ---- 2. get
    def lines(g, prefix): return [l for l in _wt_get.stackshot_get(g).splitlines() if l.startswith(prefix)]
    mline = lambda g: next(iter(lines(g, "matches:")), "")
    BASE = "matches: not watched: this board is shared and does not read a person's own account"
    check("get: a personal-source anchor with no consent says the shared board does not read it and a member's personal board would have to tell the item",
          lambda: mline("a1") == BASE + "; a member's personal board would have to tell the item" and not lines("a1", "consent:"), mline("a1"))
    check("get: with consent B the matches line and the consent line say the member checks by hand and what may cross",
          lambda: mline("a2") == BASE + "; consent: member-a checks the mail thread with a supplier and tells the item by hand"
          and lines("a2", "consent:") == ["consent: member-a checks the mail thread with a supplier and tells the item by hand; for the mail thread with a supplier (a reply) on a12; may cross: a verdict only, no text and no summary crosses"],
          (mline("a2"), lines("a2", "consent:")))
    check("get: declined, asked and stopped each say so", lambda: all(s in mline(g) for g, s in (("a3", "member-a declined"), ("a4", "asked of member-a, no answer yet"), ("a5", "stopped by member-a"))))
    check("get: a GitHub anchor keeps the watcher line and has no consent line", lambda: mline("a6").startswith("matches: 0 since ") and not lines("a6", "consent:"), mline("a6"))
    check("get: the text of get names the consent line and the new matches words", lambda: all(w in (pathlib.Path(STACK) / "stackshot/web/tools/text/get.md").read_text(encoding="utf-8") for w in ("consent: <state>", "does not read a person's own account")))

    # ---- 3. the item page
    bd = ui_render.Board(f"{tmp}/store")
    wt = lambda g: html.unescape(re.sub(r"<[^>]+>", " ", (re.search(r'<section class="iwait">.*?</section>', bd.item_html(g), re.S) or [""])[0]))
    squash = lambda s: " ".join(s.split())
    check("page: no consent says the shared board does not read the account and a member's personal board would have to tell the item, and no count",
          lambda: "Notices seen not watched: this board is shared and does not read a person's own account; a member's personal board would have to tell the item" in squash(wt("a1")) and "none since" not in wt("a1") and "Consent" not in wt("a1"), squash(wt("a1")))
    check("page: a consent shows its state, source, condition and what may cross, with no content", lambda: all(s in squash(wt("a2")) for s in ("Consent member-a checks the mail thread with a supplier and tells the item by hand", "(the mail thread with a supplier: a reply; a verdict only, no text and no summary crosses)", "not watched: this board is shared and does not read a person's own account")), squash(wt("a2")))
    check("page: declined, asked and stopped", lambda: all(s in squash(wt(g)) for g, s in (("a3", "member-a declined"), ("a4", "asked of member-a, no answer yet"), ("a5", "stopped by member-a"))))
    check("page: a GitHub anchor shows a count and no consent row", lambda: "Notices seen" in wt("a6") and "Consent" not in wt("a6") and "not watched" not in wt("a6"), squash(wt("a6")))

    # ---- 4. the catalog and get say the same
    from stackshot.web import i18n
    check("the catalog holds each consent text, the same as get says it", lambda: i18n.EN["wait.not_watched"] == K.NOT_WATCHED_NONE and i18n.EN["wait.not_watched_consent"] == K.NOT_WATCHED and i18n.EN["consent.label"] == "Consent"
          and all(i18n.EN[f"consent.state.{k.lower()}"] == v for k, v in K.STATE_TEXT.items()) and all(i18n.EN[f"consent.scope.{k}"] == v for k, v in K.SCOPE_TEXT.items()))

    # ---- 5. [consent] enforce_from, would_ask
    try:
        from stackshot.service import consent_ask as CA
    except ImportError as e:
        CA = None; check("the would_ask module exists (stackshot/service/consent_ask.py)", False, e)
    at = lambda y, m, d, h=12: dt.datetime(y, m, d, h, tzinfo=dt.timezone.utc).timestamp()
    def cfgx(since=None, kind="shared"): return {"board": {"kind": kind}, "consent": {"enforce_from": since} if since else {}}
    def work(i, created, anchor=GM, **kw):
        item(i, anchor=anchor, created=created, **kw)
        return json.loads((T / f"store/a/{i}.json").read_text()) | {"gid": f"a{i}"}
    new, old = at(2026, 12, 20), at(2026, 12, 1)
    its = [work(11, new), work(12, old), work(13, new, consent=C), work(14, new, anchor=GH), work(15, new, status="completed"), work(16, None), work(17, at(2026, 12, 10, 0))]
    ids = lambda c: [x["gid"] for x in CA.would_ask(its, c)]
    check("would_ask: unset lists none", lambda: ids(cfgx()) == [])
    check("would_ask: a value that is no date lists none", lambda: ids(cfgx("soon")) == [] and ids(cfgx("2026-13-40")) == [])
    check("would_ask: from a day it lists the open, shared, newer items that wait on a personal source with no consent, in order", lambda: ids(cfgx("2026-12-10")) == ["a11", "a17"])
    check("would_ask: the day itself counts, a later day drops the earlier item", lambda: ids(cfgx("2026-12-20")) == ["a11"] and ids(cfgx("2026-12-21")) == [])
    check("would_ask: a personal board lists none", lambda: ids(cfgx("2026-12-10", "personal")) == [])
    check("would_ask: an existing item with no created stamp is never listed, however old the date", lambda: "created" not in its[5] and "a16" not in ids(cfgx("2000-01-01")) and ids(cfgx("2000-01-01")) == ["a11", "a12", "a17"])
    item(18, created=new); item(19, anchor=GH, created=new)
    check("an item that carries a created stamp reads on get and on the page as one without", lambda: _wt_get.stackshot_get("a18").splitlines()[0].startswith("a18") and "Notices seen" in html.unescape(re.sub(r"<[^>]+>", " ", ui_render.Board(f"{tmp}/store").item_html("a19"))) and mline("a18") == BASE + "; a member's personal board would have to tell the item", mline("a18"))
    check("config notes: a bad enforce_from is said, a good one and none are not", lambda: any("enforce_from" in w and "YYYY-MM-DD" in w for w in config_notes._consent_notes({"consent": {"enforce_from": "soon"}})) and not config_notes._consent_notes({"consent": {"enforce_from": "2026-12-20"}}) and not config_notes._consent_notes({}))
    check("a created item carries its created stamp (service/create.py)", lambda: 'item["created"] = item["updated"]' in (pathlib.Path(STACK) / "stackshot/service/create.py").read_text(encoding="utf-8"))

    # ---- 6. the reference of an open question
    META = {"needs": ["decision"], "ask": "Decide: whether to ship", "options": [{"label": "Ship", "line": "Ship it now", "recommended": True}, {"label": "Wait", "line": "Wait a week", "recommended": False}], "draft": "hello\n"}
    OLD = "03919825523043f8922c7a32600dce5d"      # what main gave this question before the field existed
    check("ref_of: an item with no consent keeps its exact old reference", lambda: ask_ref.ref_of(META, "") == OLD)
    check("ref_of: an item with a consent has the fixed reference of that consent", lambda: ask_ref.ref_of({**META, "consent": C}, "") == "df1765eecd4916f86adf0ae00bc99d41")
    check("ref_of: a changed consent state changes it again, and a damaged consent counts as none", lambda: ask_ref.ref_of({**META, "consent": {**C, "state": "asked"}}, "") == "4027a1316741c8992c2b2788d69b5b28" and ask_ref.ref_of({**META, "consent": {"state": "A"}}, "") == OLD)

    print(f"\n{len(ran) - len(fails)}/{len(ran)} checks passed")
    sys.exit(1 if fails else 0)


def part_consent_step():
    """Scenario test for the consent decision step of a shared item that waits on a member's personal source (model/consent_step.py, service/consent_ask.py settle, web/home.py list_of, ui/render_state.py,
service/answer.py) — made-up data, a temp folder, the routes through Starlette's test client, no live store, no network.

A shared board of two members. An item that waits on a Gmail thread (a partner's reply that carries a signed document) cannot hold an open decision (the wait wins), so the question for the member is the
consent record (state asked) and a `<member>:` line on the checklist, drawn in the member's own Your move while the wait stays. Option B only: the member checks the mail by hand and tells the item.

  * `[consent] enforce_from` unset: a new item that waits on the thread asks nobody, and its page and Home are as they were;
  * set: the member is asked once, on the first save (the consent record, the step line, the log line); another save asks nothing more; an item made before the day, one on a GitHub anchor and one of a
    personal board ask nobody; the wait is still there (model.derive) and the item is in the asked member's Your move and in the other member's Waiting;
  * the member's answer B writes state B, may_cross none, the source, the condition, the item and the member; the step is ticked with the answer; the item keeps waiting; the other member's answer writes nothing;
    declined writes declined; `get` and the item page show the consent;
  * the item closes: the consent ends (stopped) and an open step goes; a second item asks again.

    tests/run-suite consent_asks  → exit 0 / 1"""
    import json, logging, os, pathlib, re, subprocess, sys, time

    SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
    import _scratch, _instance
    sys.path.insert(0, STACK)
    tmp = _scratch.mkdtemp(prefix="consent-step-"); T = pathlib.Path(tmp)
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
    OWNER_S = "00000000-0000-4000-8000-000000000001"
    AGENT = "00000000-0000-4000-8000-000000000002"
    now = time.time()
    (T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "box-a", "claude": "1.0.0"}))
    (T / "fleet/a/sessions.json").write_text(json.dumps({OWNER_S: {"name": "alpha-build", "machine": "a", "seen": now}, AGENT: {"name": "alpha-main", "machine": "a", "seen": now}}))
    (T / "store/projects.json").write_text(json.dumps({"pages": {"projects/alpha": {"title": "Alpha", "name": "Alpha", "org": "work", "tags": [], "type": "project", "session": "alpha-main",
        "agents": {"alpha-build": "builds it"}, "back_agents": {"alpha-build": "builds it"}, "status": "active", "board": [], "board_open": 0}}}))
    (T / "brain/projects/alpha.md").write_text("---\ntitle: Alpha\n---\n\n# Alpha\n")
    OPTS = [{"label": "Ship it", "line": "Ship on Friday.", "recommended": True}, {"label": "Hold it", "line": "Wait a week.", "recommended": False}]
    ASK = "Decide: ship on Friday · Recommend: yes · Stakes: low · By: Fri"
    A_STEP = "sign the ALPHASEVEN form"
    B_LINE = "member-b: countersign BRAVOSEVEN with `fleet countersign box-a --now`"
    NEXT = f"member-a: {A_STEP}\n{B_LINE}\n  - take the SUBSEVEN card"


    def item(i, subject="", status="open", **meta):
        (T / f"store/a/{i}.json").write_text(json.dumps({"id": str(i), "subject": f"[work] {subject or f'item a{i}'}", "description": "- A fixture item.", "status": status,
                                                         "updated": now - 3600, "state_updated": now - 3600, "confirmed": now - 3600,
                                                         "metadata": {"owner": OWNER_S, "project": "projects/alpha", **meta}}))


    def pair(i, **meta):
        """A your-step asked of member-a with an open step of each member on the checklist; the server's own line is member-a's."""
        item(i, **{"state": "your-step", "step": A_STEP, "mover": "member-a", "then": "alpha-build", "owner_step": f"member-a: {A_STEP}", "next": NEXT, "draft": "ALPHADRAFT to paste.", **meta})


    pair(1)                                                                              # drawn per member
    pair(2, watch_reason="an old watch")                                                 # Done by member-a, then by member-b
    pair(3)                                                                              # Done by member-b first
    pair(4)                                                                              # a note of member-a's that does not say done
    pair(5)                                                                              # a note of member-a's that says done
    pair(6)                                                                              # a note of member-b's that does not say done
    pair(7)                                                                              # a note of member-b's that says done
    item(8, state="your-step", step=A_STEP, mover="member-a", then="alpha-build", next=f"member-a: {A_STEP}")      # member-b has no part
    pair(9, needs=["decision"], ask=ASK, options=OPTS, draft="ALPHADRAFT to paste.")       # a question of member-a's stands beside the step
    item(10, state="your-step", step="send the BRAVOTEN mail", mover="member-b", then="alpha-build", next=f"member-b: send the BRAVOTEN mail\nmember-a: file ELEVENA")      # a mail tick on a step asked of member-b
    pair(11)                                                                             # a mail tick on member-a's step
    item(12, state="your-step", step="sign the form on paper", mover="member-a", then="alpha-build", next="member-b: countersign BRAVOSEVEN")      # member-a has no line of their own
    pair(13, project="projects/ghost", then="", needs=[])                                # no session stands to take it, and member-b's step is still open
    item(15, state="your-step", step="sign the TWIN form", mover="member-a", then="alpha-build", owner_step="member-a: sign the TWIN form",
         next="member-a: sign the TWIN form\nmember-b: sign the TWIN form")              # both members' lines say the same words
    item(16, state="your-step", step="Run `fleet sign ALPHACMD --now` and say done", mover="member-a", then="alpha-build",
         next="member-a: sign the form\nmember-b: countersign BRAVOSIXTEEN")               # the step field's command is member-a's
    item(17, state="your-step", step="member-a: sign SEVENTEEN", mover="member-b", then="alpha-build", next="alpha-build: prepare the papers")      # member-b moves it, the step names member-a
    item(18, state="your-step", step="sign EIGHTEEN", mover="member-a", then="alpha-build", next="alpha-build: prepare FIRSTAGENT\nmember-a: sign EIGHTEEN")
    item(19, state="your-step", step="read the page", mover="member-a", then="alpha-build", next="alpha-build: prepare AGENTNINETEEN\ncheck PLAINNINETEEN")      # no line names a member
    item(20, state="your-step", step="sign TWENTYFIELD", mover="member-a", then="alpha-build", next="alpha-build: prepare AGENTTWENTY")      # only the step field says what member-a does
    item(23, state="your-step", step="sign the form on paper", mover="member-a", then="alpha-build", next="member-b: countersign BRAVOSEVEN")      # member-a's part is the step field alone
    item(24, state="your-step", step="sign the form on paper", mover="member-a", then="alpha-build", steps=[{"text": "member-b: countersign BRAVOSEVEN", "status": "done", "by": "member-b", "at": now - 60}])      # a ticked line of member-b's, and no line of member-a's
    pair(21, next=f"{NEXT}\ncheck SHAREDLINE")                                            # a line that names no one stands beside both members' lines
    pair(22, next=f"{NEXT}\n- file the BAREBRAVO slip")                                # a bullet that names no one, under member-b's line, is member-b's

    def stored(*lines): return [{"text": t, "status": "open", "by": "", "at": 0} for t in lines]


    # a later write added the bare sub-line: the checklist holds it last, next holds it under member-a's line
    item(30, state="your-step", step="sign THIRTYA", mover="member-a", then="alpha-build", steps=stored("member-a: sign THIRTYA", "member-b: countersign THIRTYB"),
         next="member-a: sign THIRTYA\n- file SUBTHIRTY\nmember-b: countersign THIRTYB")
    item(31, state="your-step", step="sign THIRTYONEA", mover="member-a", then="alpha-build", steps=stored("member-a: sign THIRTYONEA", "member-b: countersign THIRTYONEB", "alpha-build: write AGENTLAST"),
         next="member-a: sign THIRTYONEA\n- file SUBTHIRTYONE\nmember-b: countersign THIRTYONEB\nalpha-build: write AGENTLAST")
    item(32, state="your-step", step=A_STEP, mover="member-a", then="alpha-build", next=f"member-a: {A_STEP}", needs=["decision"], ask=ASK, options=OPTS)      # a question beside a step one member alone has had
    pair(33, needs=["decision"], ask=ASK, options=OPTS)                                   # a question added to a two-member step after its page was drawn
    (T / "store/next-id").write_text("40"); (T / "store/anchors.json").write_text("{}")
    git = lambda *a: subprocess.run(["git", "-C", f"{tmp}/store", "-c", "user.name=t", "-c", "user.email=t@example.invalid", *a], check=True, capture_output=True)
    git("init", "-q"); git("add", "-A"); git("commit", "-q", "-m", "fixture")
    logging.disable(logging.INFO)
    fails, ran = [], []


    def check(name, cond, got=None):
        ran.append(name)
        if not cond:
            fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:900]}" if got is not None else ""), flush=True)


    def rd(i): return json.loads((T / f"store/a/{i}.json").read_text(encoding="utf-8"))


    from stackshot.web import server
    from stackshot.core import config as _cfg
    from stackshot.model import states as _states
    from stackshot.model import steps as _steps
    from stackshot.service import answer as answer_svc
    from stackshot.service import answer_handover
    from stackshot.service import telling
    from stackshot.web import answers as _web_answers
    from stackshot.web import board_home
    from stackshot.web import publish as _web_publish
    from stackshot.web.ui import render as ui_render
    from stackshot.web import page_debts as _web_page_debts
    from stackshot.web.tools import anchors as _wt_anchors, route as _wt_route, update as _wt_update
    from stackshot.web.auth import signin as _signin

    _web_publish._publish = _wt_anchors._publish = _wt_route._publish = lambda: None
    _web_page_debts._owing_note = lambda debtor: ""
    told = []      # (item, the line, how it was sent)
    telling.tell_woken = lambda gid, owner, note, tag="wake": told.append((gid, note, "woken"))
    telling.tell_kind = lambda kind, gid, owner, note, tag="wake": told.append((gid, note, "turn"))
    telling.tell_own_move = lambda gid, owner, note, **k: told.append((gid, note, "own-move"))
    telling.gate_result = lambda: ("", "")
    telling.tell_comment = lambda *a, **k: []
    TWO = [{"name": "member-a", "emails": [ADA]}, {"name": "member-b", "aliases": ["MB"], "emails": [BEA]}]
    _cfg.CFG["members"] = TWO

    from starlette.testclient import TestClient

    COOKIE = {e: _signin._ui_sign(json.dumps({"email": e, "exp": time.time() + 3600})) for e in (ADA, BEA)}


    def section(page, sid):
        i = page.index(f'<section id="{sid}">')
        j = page.find('<section id="', i + 10)
        return page[i:j if j > 0 else page.index("</main>")]


    def ids(page, sid):
        return [int(x) for x in re.findall(r'<li[^>]*\bid="task-a-(\d+)"', section(page, sid))]


    def row(page, i):
        m = re.search(rf'<li[^>]*\bid="task-a-{i}"', page)
        if not m:
            return ""
        rest = page[m.end():]
        ends = [x for x in (rest.find('<li class="irow'), rest.find('<section id="'), rest.find("</main>")) if x >= 0]
        return m.group(0) + rest[:min(ends)]


    def block(page):
        """The Your step block of an item page: from its box to the form under it; "" when the page draws none."""
        i = page.find('<div class="iask istep">')
        if i < 0:
            return ""
        j = page.find("<form", i)
        return page[i:j if j > 0 else i + 3000]


    def meta(i): return rd(i)["metadata"]
    def answer_line(i): return answer_handover._answer_line(rd(i)).split("\t")
    def lines(i, status): return [_steps.first_line(x["text"]) for x in _steps.view(meta(i)) if x["status"] == status]
    def done(i): return [(_steps.first_line(x["text"]), x["by"]) for x in _steps.view(meta(i)) if x["status"] == _steps.DONE]
    def said(i): return [(text, how) for gid, text, how in told if gid == f"a{i}"]
    def pending(i): return f"a{i}" in _web_answers._answers_load()
    def code(r): return re.search(r"[?&]sent=([a-z]+)", r.headers.get("location", "")).group(1) if "sent=" in r.headers.get("location", "") else f"{r.status_code} {r.text[:200]}"


    def mail(i):
        it = rd(i)
        out = answer_svc._answer(f"a{i}", "", "", "done", via="mail", mail={"step": _states.clean(it["metadata"].get("step")), "since": it["state_updated"], "note": "a mail went out"})
        board_home._board_home_drop()
        return out


    GM, GH = "gmail:0123456789abcdef", "github:acme/widgets#7"
    DAY = 86400.0
    def waits(i, anchor=GM, created=None, **meta):
        base = dict(wait_kind="anchor", wait_anchor=anchor, wait_event="a reply with the signed document", ask_by="2099-01-01", mover="alpha-main", needs=[], next="alpha-main: wait for the partner's reply")
        base.update(meta)
        item(i, **base)
        d = rd(i); d["created"] = now if created is None else created
        if created == 0: del d["created"]
        (T / f"store/a/{i}.json").write_text(json.dumps(d))
    waits(1); waits(2); waits(3); waits(4, anchor=GH); waits(5, created=now - 30 * DAY); waits(6); waits(7)
    from stackshot.model import model as M
    from stackshot.model import consent as K
    from stackshot.model import consent_step as CS
    from stackshot.web.tools import get as _wt_get
    def upd(i, sender="alpha-build", **kw):
        out = _wt_update.stackshot_update(f"a{i}", sender=sender, **kw)
        board_home._board_home_drop()
        return out
    def consent(i): return K.of(meta(i))
    def step_lines(i): return [(_steps.first_line(x["text"]), x["status"]) for x in _steps.view(meta(i)) if x["text"].startswith("member-a:")]
    def waiting(i): return M.derive({**rd(i), "gid": f"a{i}"}).state == M.WAITING

    import io, contextlib
    log = io.StringIO()
    def logged(f, *a, **k):
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            out = f(*a, **k)
        log.write(err.getvalue()); return out, [l for l in err.getvalue().splitlines() if l.startswith("consent:")]

    # ---- 1. enforce_from unset: nothing is asked
    _, said_ = logged(upd, 1, description="- Goal: a note")
    check("unset: a save of a waiting item on a Gmail thread asks nobody (no consent record, no member line, no log line)", consent(1) is None and not step_lines(1) and "consent_step" not in meta(1) and said_ == [], (meta(1), said_))
    _cfg.CFG["consent"] = {"enforce_from": "2026-12-10"}
    _cfg.CFG["board"] = {**(_cfg.CFG.get("board") or {}), "kind": "shared"}

    # ---- 2. set: asked once
    _, said_ = logged(upd, 2, description="- Goal: a note")
    c2 = consent(2)
    check("set: the first save asks the member, once: the record says asked, for the thread and the reply, the item and the member, nothing may cross",
          c2 is not None and c2["state"] == "asked" and c2["may_cross"] == "none" and c2["source"] == "the mail thread" and c2["condition"] == "a reply with the signed document" and c2["item"] == "2" and c2["member"] == "member-a", c2)
    check("…the member's own line stands on the item's checklist and in next, open", step_lines(2) == [("member-a: tell the item whether you check the mail thread by hand (a reply with the signed document)", "open")] and "member-a: tell the item" in meta(2)["next"], (step_lines(2), meta(2).get("next")))
    check("…the ask is logged once", len(said_) == 1 and "2" in said_[0] and "asked member-a" in said_[0], said_)
    check("…the wait stays: the item still waits on the thread, with no decision stored", waiting(2) and meta(2)["wait_kind"] == "anchor" and "decision" not in (meta(2).get("needs") or []) and "ask" not in meta(2), meta(2))
    _, said_ = logged(upd, 2, description="- Goal: another note")
    check("a later save asks nothing more: one record, one open line, no log line", said_ == [] and len([1 for l, st in step_lines(2) if st == "open"]) == 1 and consent(2)["state"] == "asked", (step_lines(2), said_))
    logged(upd, 4, description="- Goal: a note"); logged(upd, 5, description="- Goal: a note")
    check("a GitHub anchor and an item made before the day are asked about nothing", consent(4) is None and consent(5) is None and not step_lines(4) and not step_lines(5), (meta(4), meta(5)))

    with TestClient(server.mcp.http_app(), base_url=BOARD, raise_server_exceptions=False) as c:
        def get(path, person):
            c.cookies.clear(); c.cookies.set(_signin._UI_COOKIE, COOKIE[person])
            return c.get(path, follow_redirects=False).text
        def post(i, person, **data):
            c.cookies.clear(); c.cookies.set(_signin._UI_COOKIE, COOKIE[person])
            return c.post(f"/items/a{i}/answer", data={"token": _web_answers._answer_token(person, f"a{i}"), **data}, headers={"Origin": BOARD}, follow_redirects=False)
        home = lambda p: get("/", p)
        page = lambda i, p: get(f"/items/a{i}", p)
        A, B = home(ADA), home(BEA)
        check("Home: the asked member has the item in Your move, the other member in Waiting", 2 in ids(A, "your-move") and 2 not in ids(A, "waiting-list") and 2 in ids(B, "waiting-list") and 2 not in ids(B, "your-move"), (ids(A, "your-move"), ids(B, "waiting-list")))
        check("Home: an item with no ask stays in Waiting for both", 1 in ids(A, "waiting-list") and 1 in ids(B, "waiting-list") and 1 not in ids(A, "your-move"), ids(A, "waiting-list"))
        ra = row(A, 2)
        check("Home: the member's row draws the question and the two answers with a form", "check the mail thread yourself" in ra and "I check by hand" in ra and "Decline" in ra and "<form" in ra, ra[:1500])
        pa_, pb_ = page(2, ADA), page(2, BEA)
        check("page: the member's item page draws the question and both answers in a form", "check the mail thread yourself" in pa_ and "I check by hand" in pa_ and "Decline" in pa_ and re.search(r'<form[^>]*data-cards', pa_) is not None, pa_[:300])
        check("page: the other member has no answer form for it", re.search(r'<form[^>]*data-cards', pb_) is None and "I check by hand" not in pb_, "")

        # ---- 3. the answer
        was = rd(2)["state_updated"] if "state_updated" in rd(2) else None
        r = post(2, BEA, choice="I check by hand")
        check("another member's pick writes nothing", code(r) == "notyours" and consent(2)["state"] == "asked", (code(r), consent(2)))
        told.clear()
        r, said_ = logged(post, 2, ADA, choice="I check by hand")
        c2 = consent(2)
        check("B: the answer is recorded, nothing else changes: state B, may_cross none, the source, the condition, the item and the member",
              code(r) == "decision" and c2 == {"source": "the mail thread", "condition": "a reply with the signed document", "item": "2", "member": "member-a", "state": "B", "may_cross": "none"}, (code(r), c2))
        check("B: the step is ticked with the answer and the item keeps waiting on the thread", step_lines(2) and all(st == "done" for _l, st in step_lines(2)) and "→ I check by hand" in step_lines(2)[0][0] and waiting(2) and meta(2)["wait_kind"] == "anchor" and "consent_step" not in meta(2), (step_lines(2), meta(2)))
        check("B: the answer is logged and kept as the member's answer", len(said_) == 1 and "member-a answered I check by hand (B)" in said_[0] and meta(2)["answers"][-1]["choice"] == "I check by hand", (said_, meta(2).get("answers")))
        check("B: Home no longer asks, and the item is in Waiting again", 2 not in ids(home(ADA), "your-move") and 2 in ids(home(ADA), "waiting-list"), ids(home(ADA), "your-move"))
        g = _wt_get.stackshot_get("a2")
        check("get and the item page show the consent", "consent: member-a checks the mail thread and tells the item by hand" in g and "member-a checks the mail thread and tells the item by hand" in re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", page(2, ADA))), g)
        r = post(2, ADA, choice="Decline")
        check("a second answer to a settled step writes nothing (the item no longer asks)", consent(2)["state"] == "B", consent(2))

        # ---- 4. declined
        logged(upd, 3, description="- Goal: a note")
        r, said_ = logged(post, 3, ADA, choice="Decline")
        check("declined: the state is declined, the step is ticked, the item still waits", code(r) == "decision" and consent(3)["state"] == "declined" and consent(3)["may_cross"] == "none" and waiting(3) and step_lines(3) and all(st == "done" for _l, st in step_lines(3)), (code(r), consent(3), step_lines(3)))

        # ---- 5. a second item asks again; the close ends the consent
        logged(upd, 6, description="- Goal: a note"); _, said7 = logged(upd, 7, description="- Goal: a note")
        check("a second item asks again, for itself", consent(6)["state"] == "asked" and consent(6)["item"] == "6" and consent(7)["item"] == "7" and len(said7) == 1, (consent(6), consent(7)))
        out, said_ = logged(upd, 2, status="completed", outcome="done", reason="the document came", outcome_text="- the signed document came", dropped=[1])
        check("the item closes: the given consent ends (stopped) and is logged", consent(2)["state"] == "stopped" and any("consent: 2:" in l and "ended" in l for l in said_), (consent(2), said_, out))
        out, said_ = logged(upd, 6, status="completed", outcome="done", reason="no longer needed", outcome_text="- not needed", dropped=[1])
        check("a close with the question open: the consent stops and the open step goes", consent(6)["state"] == "stopped" and not [1 for _l, st in step_lines(6) if st == "open"] and "consent_step" not in meta(6), (consent(6), step_lines(6)))
        check("a declined consent is left as it was by the close", (logged(upd, 3, status="completed", outcome="done", reason="x", outcome_text="- not needed", dropped=[1]), consent(3)["state"])[1] == "declined", consent(3))

    print(f"\n{len(ran) - len(fails)}/{len(ran)} checks passed")
    sys.exit(1 if fails else 0)


def part_consent_fix():
    """Scenario test for the four gaps the consent step's first verifier named (stage 1c; model/consent_step.py, web/consent_words.py, ui/render_state.py open_ask and open_options, ui/answer_frame.py,
service/answer.py `_consent_answer`) — made-up data, a temp folder, the routes through Starlette's test client, no live store, no network. The board is built as tests/consent_asks_scenario.py builds it.

  * the consent question is the asked member's own: `get`, the client payload, a signed-out page and the other member's page and Home do not carry it as an open decision (`ask:`, `options:`, `ask` in the
    payload); the asked member's own item page, Home row and answer frame draw it;
  * the answer frame reads a consent-asked item for the member it asks (open) and not for another member (closed), and shows the recorded answer (answered) after the pick;
  * a consent record that names another item (copied or moved here) is not answered (`stale`) and writes nothing;
  * the answer record carries the question it answered (`ask`), as every decision record does, so the frame's reader shows it;
  * the question and the two answers are in the string table: in a second language (an ASCII test locale) a page draws that language, and the form still posts the English label; in English the page
    reads as the record's own wording.

    tests/run-suite consent_asks  → exit 0 / 1"""
    import json, logging, os, pathlib, re, subprocess, sys, time

    SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
    import _scratch, _instance
    sys.path.insert(0, STACK)
    tmp = _scratch.mkdtemp(prefix="consent-fix-"); T = pathlib.Path(tmp)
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
    for d in ("store/a", "fleet/a", "state/anchors", "brain/projects", "secrets", "touch", "locale"): (T / d).mkdir(parents=True)
    OWNER_S = "00000000-0000-4000-8000-000000000001"
    AGENT = "00000000-0000-4000-8000-000000000002"
    now = time.time()
    (T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "box-a", "claude": "1.0.0"}))
    (T / "fleet/a/sessions.json").write_text(json.dumps({OWNER_S: {"name": "alpha-build", "machine": "a", "seen": now}, AGENT: {"name": "alpha-main", "machine": "a", "seen": now}}))
    (T / "store/projects.json").write_text(json.dumps({"pages": {"projects/alpha": {"title": "Alpha", "name": "Alpha", "org": "work", "tags": [], "type": "project", "session": "alpha-main",
        "agents": {"alpha-build": "builds it"}, "back_agents": {"alpha-build": "builds it"}, "status": "active", "board": [], "board_open": 0}}}))
    (T / "brain/projects/alpha.md").write_text("---\ntitle: Alpha\n---\n\n# Alpha\n")
    # the test locale: ASCII only, every consent text wrapped as [x:...] so a page in it cannot be mistaken for English
    EN_CATALOG = json.loads((pathlib.Path(STACK) / "stackshot/web/i18n_catalog.json").read_text(encoding="utf-8"))
    (T / "locale/ko.json").write_text(json.dumps({k: "[x:" + v + "]" for k, v in EN_CATALOG.items() if k.startswith("consent.")}), encoding="utf-8")


    def item(i, subject="", status="open", **meta):
        (T / f"store/a/{i}.json").write_text(json.dumps({"id": str(i), "subject": f"[work] {subject or f'item a{i}'}", "description": "- A fixture item.", "status": status,
                                                         "updated": now - 3600, "state_updated": now - 3600, "confirmed": now - 3600,
                                                         "metadata": {"owner": OWNER_S, "project": "projects/alpha", **meta}}))


    GM = "gmail:0123456789abcdef"
    def waits(i, anchor=GM, **meta):
        base = dict(wait_kind="anchor", wait_anchor=anchor, wait_event="a reply with the signed document", ask_by="2099-01-01", mover="alpha-main", needs=[], next="alpha-main: wait for the partner's reply")
        base.update(meta)
        item(i, **base)
        d = json.loads((T / f"store/a/{i}.json").read_text()); d["created"] = now
        (T / f"store/a/{i}.json").write_text(json.dumps(d))
    waits(1); waits(2); waits(3)
    (T / "store/next-id").write_text("40"); (T / "store/anchors.json").write_text("{}")
    git = lambda *a: subprocess.run(["git", "-C", f"{tmp}/store", "-c", "user.name=t", "-c", "user.email=t@example.invalid", *a], check=True, capture_output=True)
    git("init", "-q"); git("add", "-A"); git("commit", "-q", "-m", "fixture")
    logging.disable(logging.INFO)
    fails, ran = [], []


    def check(name, cond, got=None):
        ran.append(name)
        if not cond:
            fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:900]}" if got is not None else ""), flush=True)


    def rd(i): return json.loads((T / f"store/a/{i}.json").read_text(encoding="utf-8"))
    def wr(i, d): (T / f"store/a/{i}.json").write_text(json.dumps(d))


    from stackshot.web import server
    from stackshot.core import config as _cfg
    from stackshot.service import telling
    from stackshot.web import answers as _web_answers
    from stackshot.web import board_home
    from stackshot.web import publish as _web_publish
    from stackshot.web import i18n as _i18n
    from stackshot.web import client_item as _client_item
    from stackshot.web import page_debts as _web_page_debts
    from stackshot.web.ui import render as ui_render
    from stackshot.web.ui import answer_frame as frame
    from stackshot.web.tools import anchors as _wt_anchors, route as _wt_route, update as _wt_update, get as _wt_get
    from stackshot.web.auth import signin as _signin
    from stackshot.model import consent as K
    from stackshot.model import consent_step as CS

    _web_publish._publish = _wt_anchors._publish = _wt_route._publish = lambda: None
    _web_page_debts._owing_note = lambda debtor: ""
    telling.tell_woken = lambda gid, owner, note, tag="wake": None
    telling.tell_kind = lambda kind, gid, owner, note, tag="wake": None
    telling.tell_own_move = lambda gid, owner, note, **k: None
    telling.gate_result = lambda: ("", "")
    telling.tell_comment = lambda *a, **k: []
    _cfg.CFG["members"] = [{"name": "member-a", "emails": [ADA]}, {"name": "member-b", "aliases": ["MB"], "emails": [BEA]}]
    _cfg.CFG["consent"] = {"enforce_from": "2026-12-10"}
    _cfg.CFG["board"] = {**(_cfg.CFG.get("board") or {}), "kind": "shared"}

    from starlette.testclient import TestClient

    COOKIE = {e: _signin._ui_sign(json.dumps({"email": e, "exp": time.time() + 3600})) for e in (ADA, BEA)}
    def meta(i): return rd(i)["metadata"]
    def consent(i): return K.of(meta(i))
    def code(r): return re.search(r"[?&]sent=([a-z]+)", r.headers.get("location", "")).group(1) if "sent=" in r.headers.get("location", "") else f"{r.status_code} {r.text[:200]}"
    def text_of(page): return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", page))
    def upd(i, **kw):
        out = _wt_update.stackshot_update(f"a{i}", sender="alpha-build", **kw)
        board_home._board_home_drop()
        return out
    def board(): return ui_render.Board(str(T / "store"))
    QUESTION, OPT_B, OPT_NO = "check the mail thread yourself", "I check by hand", "Decline"

    for i in (1, 2, 3):
        upd(i, description="- Goal: a note")
    check("fixture: the three items ask member-a", all(consent(i) is not None and consent(i)["state"] == "asked" for i in (1, 2, 3)), [consent(i) for i in (1, 2, 3)])

    with TestClient(server.mcp.http_app(), base_url=BOARD, raise_server_exceptions=False) as c:
        def get(path, person):
            c.cookies.clear(); c.cookies.set(_signin._UI_COOKIE, COOKIE[person])
            return c.get(path, follow_redirects=False).text
        def post(i, person, **data):
            c.cookies.clear(); c.cookies.set(_signin._UI_COOKIE, COOKIE[person])
            return c.post(f"/items/a{i}/answer", data={"token": _web_answers._answer_token(person, f"a{i}"), **data}, headers={"Origin": BOARD}, follow_redirects=False)

        # ---- 1. the question is the asked member's own
        g = _wt_get.stackshot_get("a1")
        check("get: a consent-asked waiting item shows no ask and no options (no open decision) to a session", "ask:" not in g and "options:" not in g and QUESTION not in g and OPT_B not in g, g)
        check("get: the consent line itself is still there", "consent:" in g, g)
        status, payload = _client_item.payload("a1")
        check("client payload: ask is empty for a consent-asked item", status == 200 and payload["ask"] == "", payload)
        row = board().item("a1")
        def readers():
            return (ui_render.open_ask(row) == "" and ui_render.open_options(row) == [] and ui_render.open_ask(row, "member-b") == "" and ui_render.open_options(row, "member-b") == []
                    and QUESTION in ui_render.open_ask(row, "member-a") and [o["label"] for o in ui_render.open_options(row, "member-a")] == [OPT_B, OPT_NO])
        try: ok_ = readers()
        except Exception as e: ok_ = repr(e)      # a reader that takes no viewer cannot tell the members apart
        check("open_ask and open_options: nothing for no viewer, nothing for the other member, the question for the asked member", ok_ is True, ok_)
        signed_out = board().item_html("a1", answer=None)
        check("a signed-out item page draws no consent question and no answers", QUESTION not in text_of(signed_out) and OPT_B not in signed_out, text_of(signed_out)[:600])
        pa_, pb_ = get("/items/a1", ADA), get("/items/a1", BEA)
        check("the asked member's page draws the question and the two answers; the other member's page draws neither",
              QUESTION in text_of(pa_) and OPT_B in pa_ and OPT_NO in pa_ and QUESTION not in text_of(pb_) and OPT_B not in pb_, text_of(pb_)[:600])
        A, B = get("/", ADA), get("/", BEA)
        check("Home: the asked member's row draws the question and the form; the other member's Home holds neither", QUESTION in text_of(A) and OPT_B in A and QUESTION not in text_of(B) and OPT_B not in B, text_of(B)[:600])

        # ---- 2. the answer frame
        r1 = board().item("a1")
        st_a, what_a = frame.state_of(board(), r1, "tok", "", None, member="member-a")
        st_b, what_b = frame.state_of(board(), r1, "tok", "", None, member="member-b")
        check("frame: the asked member's frame is open with the question and the answers", st_a == "open" and QUESTION in text_of(what_a[0]) and OPT_B in what_a[1], (st_a, st_b))
        check("frame: the other member's frame is closed, with nothing of the question", st_b == "closed" and what_b is None, (st_b, what_b))
        ref = ui_render.question_ref(r1)
        for who_, st_ in (("member-b", "closed"),):
            st2, _ = frame.state_of(board(), r1, "tok", ref, 0.0, member=who_)
            check("frame: a refresh of the other member's frame stays closed (never reads the question as open)", st2 == st_, st2)
        st_r, _ = frame.state_of(board(), r1, "tok", ref, 0.0, member="member-a")
        check("frame: a refresh of the asked member's frame reads the same question as open", st_r == "open", st_r)

        # ---- 3. a record that names another item is not answered
        d = rd(2); d["metadata"]["consent"] = {**d["metadata"]["consent"], "item": "99"}; wr(2, d); board_home._board_home_drop()
        was = json.dumps(rd(2), sort_keys=True)
        r = post(2, ADA, choice=OPT_B)
        check("a consent record naming another item is not answered: stale, nothing written", code(r) == "stale" and json.dumps(rd(2), sort_keys=True) == was and consent(2)["state"] == "asked", (code(r), consent(2)))

        # ---- 4. the answer record carries the question; the frame and the History read it
        r = post(1, ADA, choice=OPT_B)
        rec = meta(1).get("answers", [{}])[-1]
        check("B: the answer is recorded with the question it answered", code(r) == "decision" and rec.get("kind") == "decision" and QUESTION in str(rec.get("ask") or "") and rec.get("choice") == OPT_B and consent(1)["state"] == "B", (code(r), rec))
        r1b = board().item("a1")
        st_ans, what_ans = frame.state_of(board(), r1b, "tok", ref, 0.0, member="member-a")
        body = frame.item_body(board(), r1b, st_ans, what_ans) if st_ans == "answered" else ""
        check("frame: after the pick the member's frame reads answered, and draws the question and the pick", st_ans == "answered" and QUESTION in text_of(body) and OPT_B in text_of(body), (st_ans, body[:400]))
        check("frame: last_answer is the consent answer, with its question", (frame.last_answer(r1b) or {}).get("ask", "") != "", frame.last_answer(r1b))

        # ---- 5. the string table
        try:
            from stackshot.web import consent_words as CW
        except ImportError as e:
            CW = None; check("the string table holds the consent question (web/consent_words.py)", False, repr(e))
        if CW is not None:
            for anchor, src in ((GM, "the mail thread"), ("drive:abcdef", "the Drive file"), ("github:acme/widgets#7", "the repo notifications"), ("slack:C1", "the Slack direct message")):
                rec_ = CS.new_record("a9", "member-a", anchor, "a reply with the signed document")
                with _i18n.use("en"):
                    check(f"English: the string table says what the record keeps ({src})", rec_["source"] == src and CW.ask_line(rec_) == CS.ask_line(rec_), (CW.ask_line(rec_), CS.ask_line(rec_)))
            with _i18n.use("en"):
                opts = CW.options()
                check("English: the two answers' labels are the identity a form posts and their drawn text", [(o["label"], o["shown"]) for o in opts] == [(CS.LABEL_B, CS.LABEL_B), (CS.LABEL_NO, CS.LABEL_NO)] and all(o["line"] == o["shown_line"] for o in opts), opts)
            _cfg.CFG["ui"] = {**(_cfg.CFG.get("ui") or {}), "locale_dir": str(T / "locale")}
            with _i18n.use("ko"):
                ko = board().home_ask(board().item("a3"), "tok", "member-a")
                q_ko, form_ko = ko
                check("second language: the question draws in it (the source, the recommendation and the stakes)", "[x:" in q_ko and "[x:the mail thread]" in q_ko and QUESTION not in q_ko, q_ko)
                check("second language: the cards draw their text in it and still post the English label", "[x:I check by hand]" in form_ko and "[x:Decline]" in form_ko and f'value="{OPT_B}"' in form_ko and f'value="{OPT_NO}"' in form_ko, form_ko[:1500])
                page_ko = board().item_html("a3", answer={"action": "/items/a3/answer", "token": "tok", "member": "member-a"})
                check("second language: the item page draws the question and the answers in it", "[x:" in page_ko and OPT_B + "<" not in page_ko.replace("[x:" + OPT_B + "]", ""), text_of(page_ko)[:900])
            r = post(3, ADA, choice=OPT_NO)
            check("an answer posted from a page in the second language is the English label and is taken", code(r) == "decision" and consent(3)["state"] == "declined", (code(r), consent(3)))

    print(f"\n{len(ran) - len(fails)}/{len(ran)} checks passed")
    sys.exit(1 if fails else 0)


def part_consent_state_a():
    """Scenario test for consent state A (stage 4a: model/consent.py `offer`, model/consent_step.py LABEL_A, service/consent_ask.py settle, service/consent_cross.py ACTIVE, service/consent_list.py,
`GET /client/consents`, client.py `get consents`) — made-up data, a temp folder, the routes through Starlette's test client and the client script in process, no live store, no network.

A shared board of two members; member-a has a personal board, member-b has none.

  * the record: an optional `offer` marker (A only); a record without it is read and hashed as it always was, one with it hashes differently; A can be answered only where the record offers it;
  * the ask: an item that waits on a mail thread asks member-a to pick A, B or Decline, and member-b to pick B or Decline with the ask saying it is the only way; the answer A writes state A, ticks the
    step and leaves the wait; A is refused where the record does not offer it; a close ends A as it ends B;
  * a verdict crosses in state A as it does in B;
  * `GET /client/consents?member=` lists only the open state-A items of that member (item, anchor, condition, member, source: no text), `[]` while `[consent] enforce_from` is unset and for a member
    with no personal board, 400 with no member, 401 with no token; `client.py get consents <member>` prints it;
  * with `[consent] enforce_from` unset nothing is asked and nothing is offered.

    tests/run-suite consent_asks  → exit 0 / 1"""
    import json, logging, os, pathlib, re, subprocess, sys, time

    SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
    import _scratch, _instance
    sys.path.insert(0, STACK)
    tmp = _scratch.mkdtemp(prefix="consent-a-"); T = pathlib.Path(tmp)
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
    OWNER_S = "00000000-0000-4000-8000-000000000001"
    AGENT = "00000000-0000-4000-8000-000000000002"
    now = time.time()
    (T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "box-a", "claude": "1.0.0"}))
    (T / "fleet/a/sessions.json").write_text(json.dumps({OWNER_S: {"name": "alpha-build", "machine": "a", "seen": now}, AGENT: {"name": "alpha-main", "machine": "a", "seen": now},
        "00000000-0000-4000-8000-0000000000a1": {"name": "member-a", "machine": "a", "seen": now}, "00000000-0000-4000-8000-0000000000a2": {"name": "agent-a", "machine": "a", "seen": now}}))      # the member and their agent run on box-a: a verdict is taken only from a session on the machine of the token
    (T / "store/projects.json").write_text(json.dumps({"pages": {"projects/alpha": {"title": "Alpha", "name": "Alpha", "org": "work", "tags": [], "type": "project", "session": "alpha-main",
        "agents": {"alpha-build": "builds it"}, "back_agents": {"alpha-build": "builds it"}, "status": "active", "board": [], "board_open": 0}}}))
    (T / "brain/projects/alpha.md").write_text("---\ntitle: Alpha\n---\n\n# Alpha\n")
    OPTS = [{"label": "Ship it", "line": "Ship on Friday.", "recommended": True}, {"label": "Hold it", "line": "Wait a week.", "recommended": False}]
    ASK = "Decide: ship on Friday · Recommend: yes · Stakes: low · By: Fri"
    A_STEP = "sign the ALPHASEVEN form"
    B_LINE = "member-b: countersign BRAVOSEVEN with `fleet countersign box-a --now`"
    NEXT = f"member-a: {A_STEP}\n{B_LINE}\n  - take the SUBSEVEN card"


    def item(i, subject="", status="open", **meta):
        (T / f"store/a/{i}.json").write_text(json.dumps({"id": str(i), "subject": f"[work] {subject or f'item a{i}'}", "description": "- A fixture item.", "status": status,
                                                         "updated": now - 3600, "state_updated": now - 3600, "confirmed": now - 3600,
                                                         "metadata": {"owner": OWNER_S, "project": "projects/alpha", **meta}}))



    GM = "gmail:0123456789abcdef"
    def waits(i, anchor=GM, **meta):
        base = dict(wait_kind="anchor", wait_anchor=anchor, wait_event="a reply with the signed document", ask_by="2099-01-01", mover="alpha-main", needs=[], next="alpha-main: wait for the partner's reply")
        base.update(meta)
        item(i, **base)
        d = json.loads((T / f"store/a/{i}.json").read_text()); d["created"] = now
        (T / f"store/a/{i}.json").write_text(json.dumps(d))


    def with_consent(i, c, status="open"):
        d = json.loads((T / f"store/a/{i}.json").read_text()); d["metadata"]["consent"] = c; d["status"] = status
        (T / f"store/a/{i}.json").write_text(json.dumps(d))


    def rec(i, state="A", member="member-a", item_=None, **more):
        return {"source": "the mail thread", "condition": "a reply", "item": item_ or f"a{i}", "member": member, "state": state, "may_cross": "none", **more}


    for i in (1, 2, 3, 5, 6): waits(i)                               # 1: asked while unset; 2, 3: member-a, asked; 5: member-a, B; 6: member-a, closed with A
    waits(4, mover="member-b")                                       # member-b has no personal board
    waits(7)                                                         # a record that does not offer A
    for i in (8, 9, 10, 11, 12, 13, 14): waits(i)
    with_consent(7, rec(7, "asked"))                                 # asked, no offer
    with_consent(8, rec(8, "A", offer="A"))                          # listed
    with_consent(9, rec(9, "A", offer="A"), status="completed")      # closed
    with_consent(10, rec(10, "A", item_="a8", offer="A"))            # names another item
    with_consent(11, rec(11, "A", member="member-b", offer="A"))     # member-b: no personal board
    with_consent(12, rec(12, "B"))                                   # B
    with_consent(13, rec(13, "A", offer="A"))                        # listed, a second one
    with_consent(14, rec(14, "A", offer="A"))                        # listed until a verdict marks its wait arrived
    (T / "store/next-id").write_text("40"); (T / "store/anchors.json").write_text("{}")
    git = lambda *a: subprocess.run(["git", "-C", f"{tmp}/store", "-c", "user.name=t", "-c", "user.email=t@example.invalid", *a], check=True, capture_output=True)
    git("init", "-q"); git("add", "-A"); git("commit", "-q", "-m", "fixture")
    logging.disable(logging.INFO)
    fails, ran = [], []


    def check(name, cond, got=None):
        ran.append(name)
        if not cond:
            fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:900]}" if got is not None else ""), flush=True)


    def rd(i): return json.loads((T / f"store/a/{i}.json").read_text(encoding="utf-8"))


    from stackshot.web import server
    from stackshot.core import config as _cfg
    from stackshot.model import steps as _steps
    from stackshot.model import model as M
    from stackshot.model import consent as K
    from stackshot.model import consent_step as CS
    from stackshot.model import ask_ref
    from stackshot.service import answer_handover
    from stackshot.service import consent_cross
    from stackshot.service import telling
    from stackshot.web import answers as _web_answers
    from stackshot.web import board_home
    from stackshot.web import publish as _web_publish
    from stackshot.web import page_debts as _web_page_debts
    from stackshot.web.tools import anchors as _wt_anchors, route as _wt_route, update as _wt_update
    from stackshot.web.auth import signin as _signin
    from stackshot.fleet import client

    _web_publish._publish = _wt_anchors._publish = _wt_route._publish = lambda: None
    _web_page_debts._owing_note = lambda debtor: ""
    told = []
    telling.tell_woken = lambda gid, owner, note, tag="wake": told.append(gid)
    telling.tell_kind = lambda kind, gid, owner, note, tag="wake": None
    telling.tell_own_move = lambda gid, owner, note, **k: told.append(gid)
    telling.gate_result = lambda: ("", "")
    telling.tell_comment = lambda *a, **k: []
    _cfg.CFG["members"] = [{"name": "member-a", "emails": [ADA], "agents": ["agent-a"], "personal_board": "personal-a"}, {"name": "member-b", "aliases": ["MB"], "emails": [BEA]}]

    from starlette.testclient import TestClient

    COOKIE = {e: _signin._ui_sign(json.dumps({"email": e, "exp": time.time() + 3600})) for e in (ADA, BEA)}
    TOK = open(client.mint("box-a")).read().strip()
    H = {"Authorization": "Bearer " + TOK}


    def meta(i): return rd(i)["metadata"]
    def consent(i): return K.of(meta(i))
    def steps_of(i, who): return [(_steps.first_line(x["text"]), x["status"]) for x in _steps.view(meta(i)) if x["text"].startswith(who + ":")]
    def waiting(i): return M.derive({**rd(i), "gid": f"a{i}"}).state == M.WAITING
    def code(r): return re.search(r"[?&]sent=([a-z]+)", r.headers.get("location", "")).group(1) if "sent=" in r.headers.get("location", "") else f"{r.status_code} {r.text[:200]}"
    def upd(i, sender="alpha-build", **kw):
        out = _wt_update.stackshot_update(f"a{i}", sender=sender, **kw)
        board_home._board_home_drop()
        return out
    def text_of(page): return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", page))


    # ---- 1. the record: the offer marker
    C0 = rec(1, "asked")
    META0 = {"needs": ["decision"], "ask": "Decide: x", "options": []}
    check("record: an offer of A is a whole record and keeps the marker; the state A is a state", K.parse({**C0, "offer": "A"})[0] == {**C0, "offer": "A"} and "A" in K.STATES and not K.faults({**rec(1, "A"), "offer": "A"}))
    check("record: an offer that is not A is refused, and a record without one has none", K.faults({**C0, "offer": "B"}) and "offer" not in K.parse(C0)[0], K.faults({**C0, "offer": "B"}))
    check("record: another extra field is still refused", K.faults({**C0, "text": "x"}) != [], "")
    check("reference: a record without the offer keeps the reference it had, one with it has another", ask_ref.ref_of({**META0, "consent": C0}, "") == ask_ref.ref_of({**META0, "consent": dict(C0)}, "") != ask_ref.ref_of({**META0, "consent": {**C0, "offer": "A"}}, ""))
    check("reference: the part has no marker without an offer and the marker last with one", K.ref_part({"consent": C0}) == [C0[k] for k in K.FIELDS] and K.ref_part({"consent": {**C0, "offer": "A"}})[-1] == "A", K.ref_part({"consent": C0}))
    check("step: A is an answer only where the record offers it", CS.answer({"consent": dict(C0)}, CS.LABEL_A, "member-a", 1.0) == "" and CS.answer({"consent": {**C0, "offer": "A"}}, CS.LABEL_A, "member-a", 1.0) == "A")
    check("step: the words of A", K.state_words(rec(1, "A")) == "member-a's personal board watches the mail thread", K.state_words(rec(1, "A")))

    # ---- 2. enforce_from unset: nothing is asked, nothing is offered, nothing is listed
    upd(1, description="- Goal: a note")
    check("unset: a save asks nobody and offers nothing", consent(1) is None, meta(1))
    _cfg.CFG["consent"] = {"enforce_from": "2026-12-10"}
    _cfg.CFG["board"] = {**(_cfg.CFG.get("board") or {}), "kind": "shared"}

    # ---- 3. the ask: A offered to a member with a personal board, B only to one without
    upd(2, description="- Goal: a note"); upd(3, description="- Goal: a note"); upd(4, description="- Goal: a note")
    check("ask: member-a (a personal board) is asked with the offer of A", consent(2)["state"] == "asked" and consent(2).get("offer") == "A" and consent(2)["member"] == "member-a", consent(2))
    check("ask: member-b (none) is asked with no offer", consent(4)["state"] == "asked" and "offer" not in consent(4) and consent(4)["member"] == "member-b", consent(4))
    check("ask: the wait stays on both", waiting(2) and waiting(4))
    check("ask: the English ask names the personal board when offered and says B is the only way when not", "your personal board watches" in CS.ask_line(consent(2)) and "only way" in CS.ask_line(consent(4)) and "personal board" not in CS.ask_line(consent(4)).replace("you have no personal board", ""), (CS.ask_line(consent(2)), CS.ask_line(consent(4))))
    check("ask: a closed set of two or three answers", [o for o in CS.LABELS] == [CS.LABEL_A, CS.LABEL_B, CS.LABEL_NO] and CS.LABELS[CS.LABEL_A] == "A")

    with TestClient(server.mcp.http_app(), base_url=BOARD, raise_server_exceptions=False) as c:
        def get(path, person):
            c.cookies.clear(); c.cookies.set(_signin._UI_COOKIE, COOKIE[person])
            return c.get(path, follow_redirects=False).text
        def post(i, person, **data):
            c.cookies.clear(); c.cookies.set(_signin._UI_COOKIE, COOKIE[person])
            return c.post(f"/items/a{i}/answer", data={"token": _web_answers._answer_token(person, f"a{i}"), **data}, headers={"Origin": BOARD}, follow_redirects=False)
        pa, pb = text_of(get("/items/a2", ADA)), text_of(get("/items/a4", BEA))
        check("page: member-a's question offers A, B and Decline", "My personal board watches" in pa and "I check by hand" in pa and "Decline" in pa, pa[:600])
        check("page: member-b's question offers B and Decline, says it is the only way, and has no A", "My personal board watches" not in pb and "I check by hand" in pb and "Decline" in pb and "it is the only way" in pb, pb[:600])

        # ---- 4. the answer
        ans4, file4 = meta(4).get("answers"), rd(4)
        r = post(4, BEA, choice="My personal board watches")
        check("answer A where it is not offered is refused as stale: no answer record, no write, the state stays asked", code(r) == "stale" and meta(4).get("answers") == ans4 and rd(4) == file4 and consent(4)["state"] == "asked", (code(r), consent(4), meta(4).get("answers")))
        r = post(2, BEA, choice="My personal board watches")
        check("another member's A writes nothing", consent(2)["state"] == "asked", (code(r), consent(2)))
        r = post(2, ADA, choice="My personal board watches")
        c2 = consent(2)
        check("A: state A, nothing may cross but the verdict, the offer stays on the record", code(r) == "decision" and c2["state"] == "A" and c2["may_cross"] == "none" and c2.get("offer") == "A", (code(r), c2))
        check("A: the step is ticked and the item keeps waiting", steps_of(2, "member-a") and all(st == "done" for _l, st in steps_of(2, "member-a")) and waiting(2) and "consent_step" not in meta(2), (steps_of(2, "member-a"), meta(2)))
        check("A: the answer is kept as the member's own", meta(2)["answers"][-1]["choice"] == "My personal board watches", meta(2).get("answers"))
        check("A: the item page says it", "member-a's personal board watches the mail thread" in text_of(get("/items/a2", ADA)))
        r = post(2, ADA, choice="Decline")
        check("a second answer to a settled step writes nothing", consent(2)["state"] == "A", consent(2))
        upd(5, description="- Goal: a note"); r = post(5, ADA, choice="I check by hand")
        check("B still works where A is offered", code(r) == "decision" and consent(5)["state"] == "B" and consent(5).get("offer") == "A", (code(r), consent(5)))

        # ---- 5. a verdict crosses in state A
        def send(b, hdr=H):
            r = c.post("/client/consent-verdict", json=b, headers=hdr)
            board_home._board_home_drop()
            return r.status_code, r.json()
        keep14 = consent(14)
        st, d = send({"item": "a14", "consent": "a14", "verdict": "flag", "sender": "member-a"})
        check("verdict: a flag crosses in state A and the wait has arrived", st == 200 and meta(14).get("wait_kind") != "anchor", (st, d, meta(14)))
        check("verdict: the consent record is as it was", consent(14) == keep14, consent(14))
        st, d = send({"item": "a7", "consent": "a7", "verdict": "flag", "sender": "member-a"})
        check("verdict: an asked consent still refuses", st == 400 and "not given" in str(d), (st, d))

        # ---- 6. the close ends A
        upd(6, description="- Goal: a note"); post(6, ADA, choice="My personal board watches")
        check("close: setup, 6 is in state A", consent(6)["state"] == "A", consent(6))
        upd(6, status="completed", outcome="done", reason="the reply came", outcome_text="- the reply came", dropped=[1])
        check("close: the state A ends as stopped", consent(6)["state"] == "stopped" and consent(6).get("offer") == "A", consent(6))

        # ---- 7. GET /client/consents
        def read(member=None, hdr=H, **q):
            p = {**({"member": member} if member is not None else {}), **q}
            r = c.get("/client/consents", params=p, headers=hdr)
            return r.status_code, (r.json() if r.headers.get("content-type", "").startswith("application/json") else r.text)
        st, d = read("member-a")
        got = sorted((r["item"], r["anchor"]) for r in d["consents"]) if st == 200 else d
        check("consents: member-a's open state-A items: the ones whose record names its own item, each with its anchor", st == 200 and got == [("a13", "gmail:0123456789abcdef"), ("a8", "gmail:0123456789abcdef")], (st, d))
        check("consents: a row is exactly item, anchor, condition, member, source and no text of the source", all(sorted(r) == ["anchor", "condition", "item", "member", "source"] and r["member"] == "member-a" and r["source"] == "the mail thread" and r["condition"] == "a reply" for r in d["consents"]) if st == 200 else False, d)
        check("consents: not the closed, B, asked, stopped, another-item, other-member ones, nor one whose wait has arrived", all(x not in {g[0] for g in got} for x in ("a9", "a10", "a11", "a12", "a7", "a2", "a5", "a6", "a14")) if st == 200 else False, got)
        check("consents: member-b has no personal board: []", read("member-b") == (200, {"consents": []}), read("member-b"))
        check("consents: an alias is read as the member", read("MB") == (200, {"consents": []}) and read("member-a")[1] == d, "")
        check("consents: a name that is no member: []", read("nobody") == (200, {"consents": []}))
        st2, d2 = read(); check("consents: no member: 400", st2 == 400, (st2, d2))
        st3, _ = read("member-a", hdr={}); check("consents: no token: 401", st3 == 401, st3)
        r4 = c.get("/client/consents", params={"key": "member-a"}, headers=H)
        check("consents: key= is read as the member (what the client script sends)", r4.status_code == 200 and r4.json() == d, r4.text[:200])
        before = {i: rd(i) for i in (8, 13)}
        read("member-a"); check("consents: a read changes nothing", all(rd(i) == before[i] for i in before))
        _cfg.CFG["consent"] = {}
        check("consents: enforce_from unset: []", read("member-a") == (200, {"consents": []}), read("member-a"))
        _cfg.CFG["consent"] = {"enforce_from": "2026-12-10"}
        _cfg.CFG["board"] = {**_cfg.CFG["board"], "kind": "personal"}
        both = _cfg.CFG["members"]; _cfg.CFG["members"] = both[:1]      # a personal board is one person's: with two members it reads as shared
        check("consents: a personal board: []", read("member-a") == (200, {"consents": []}), read("member-a"))
        _cfg.CFG["members"] = both
        _cfg.CFG["board"] = {**_cfg.CFG["board"], "kind": "shared"}
        _cfg.CFG["members"][0] = {**_cfg.CFG["members"][0], "personal_board": ""}
        check("consents: a member with no personal board: []", read("member-a") == (200, {"consents": []}), read("member-a"))
        _cfg.CFG["members"][0] = {**_cfg.CFG["members"][0], "personal_board": "personal-a"}

        # ---- 8. the client script
        import contextlib, io
        def cli(*a):
            def fake_get(what, key="", timeout=10.0, **extra):
                r = c.get("/client/" + what, params={**({"key": key} if key else {}), **{k: v for k, v in extra.items() if v}}, headers=H)
                return r.status_code, r.text
            client.get = fake_get
            out, err = io.StringIO(), io.StringIO()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err): rc = client.main(["client.py", *a])
            return rc, out.getvalue(), err.getvalue()
        rc, out, err = cli("get", "consents", "member-a")
        check("client: get consents <member> prints the rows, exit 0", rc == 0 and json.loads(out) == d, (rc, out, err))
        rc, out, err = cli("get", "consents")
        check("client: get consents with no member prints the refusal, exit 1", rc == 1 and "[400]" in out, (rc, out, err))
        check("client: consents is a read, and the usage names it", "consents" in client.READS and "get consents <member>" in client._usage(), "")

    print(f"\n{len(ran) - len(fails)}/{len(ran)} checks passed")
    sys.exit(1 if fails else 0)


def part_consent_slack_channel():
    """Scenario test for the shared-board rule on a Slack channel (stage 6 of the personal-source consent plan): no direct Slack channel link on a shared board. Fixture data in a temp
folder, no network, no server socket. The rule is the one a Gmail, Drive or Slack direct-message anchor already follows (anchors.reads_own_account: the tool refuses the add, the store skips it,
the anchor hub drops the route, the wait is never watched), reached for `slack:C...` from the day `[consent] slack_channels_from = "YYYY-MM-DD"` (the board's zone); before that day, or with the key unset,
nothing is changed and the hub's log says what the day would drop.

Covered:
  * the reader: a channel id (`slack:C...`, any case) is a Slack channel, a direct message (`D`) and a group message (`G`) are not; the day key reads unset, a bad value, a day to come and today;
  * the rule through reads_own_account: a channel is no account read with the key unset or a day to come, and is one from today; a direct message always is; a GitHub issue and a Notion page never are;
  * the anchors tool (shared board): the add of a channel link is allowed before the day and refused from it (nothing stored), a direct message is refused always, a removal is never refused; a personal
    board's owner may add one on any day; the store's own add skips it on a shared board from the day;
  * the anchor hub (`_personal_only`): before the day a shared board keeps its channel routes and one log line says how many the day would drop (said once); from the day they are dropped and said once;
    a personal board keeps them either way;
  * the wait line: an item that waits on a channel anchor is `unwatched` only from the day, and says so naming a Slack channel (not a person's account), with and without a consent record; one that
    waits on a channel and a GitHub issue is not; the catalog holds each text the same as get says it;
  * the dry run (tools/slack_channel_dryrun.py): from made-up anchors (this board and, through the boards listing, others) it lists each channel anchor once per item (item, project, board, host only: no channel id, no message id, no text), project-wide
    ones as `project-wide`, none of another shape, nothing on a personal board, and writes nothing.

    tests/run-suite consent_asks  → exit 0 / 1"""
    import datetime as dt, hashlib, io, json, logging, os, pathlib, re, sys
    SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
    import _scratch, _instance
    tmp = _scratch.mkdtemp(prefix="consent-slack-channel-"); T = pathlib.Path(tmp)
    os.environ["HOME"] = str(T / "home"); (T / "home").mkdir()
    OWNER = "you@example.com"
    BASE = _instance.apply(_instance.base_toml())
    BASE = BASE.replace('session_links = "~/.local/state/salamander/fleet"', 'session_links = ""', 1)
    CH, CH2, DM, GH, NO = "slack:C0123ABCD", "slack:C0BBBB2222", "slack:D0123ABCD", "github:acme/widgets#7", "notion:" + "a" * 32
    URL_CH = "https://example-team.slack.com/archives/C0123ABCD/p1700000000000100"
    URL_CH2 = "https://example-team.slack.com/archives/C0BBBB2222"
    URL_DM = "https://example-team.slack.com/archives/D0123ABCD"
    fails, ran = [], []


    def check(name, cond, got=None):
        ran.append(name)
        if not cond:
            fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:900]}" if got is not None else ""), flush=True)


    root = T / "main"
    for d in ("store/a", "state/anchor-hub", "secrets", "touch", "repo", "brain/projects", "fleet/a"):
        (root / d).mkdir(parents=True, exist_ok=True)
    t = BASE
    for key, val in (("repo", root), ("store", root / "store"), ("markdown", root / "board.md"), ("brain", root / "brain"), ("state", root / "state"), ("secrets", root / "secrets"), ("project_touch", root / "touch"),
                     ("rules", root / "RULES.md"), ("timezone", "Asia/Dubai")):
        t, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', t); assert n == 1, key
    t, n = re.subn(r'(?m)^prefixes = .*$', 'prefixes = ["[work] ", "[home] "]', t); assert n == 1
    t, n = re.subn(r'(?m)^kind = "shared"[^\n]*\n', "", t, count=1); assert n == 1
    (root / "stackshot.toml").write_text(t, encoding="utf-8")
    page = {"title": "Alpha", "name": "Alpha", "org": "home", "tags": [], "type": "project", "name_line": "home-beta", "agents": {"home-beta-main": "talks"}, "status": "active", "board": [], "board_open": 0}
    (root / "store/projects.json").write_text(json.dumps({"pages": {"projects/alpha": page}}))
    (root / "brain/projects/alpha.md").write_text("---\ntitle: Alpha\n---\n\n# Alpha\n")
    (root / "store/next-id").write_text("10"); (root / "store/anchors.json").write_text("{}")
    (root / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "testbox", "claude": "1.0.0"})); (root / "fleet/a/sessions.json").write_text("{}")
    os.environ.update(STACKSHOT_CONFIG=str(root / "stackshot.toml"), STACKSHOT_AUTH="off", STACKSHOT_FLEET_DIR=str(root / "fleet")); os.environ.pop("STACKSHOT_URL", None)
    sys.path.insert(0, STACK); logging.disable(logging.CRITICAL)

    from stackshot.core import config as cfg
    from stackshot.anchors import anchors as anc
    from stackshot.model import consent as K
    from stackshot.service import watching
    from stackshot.waits import watchers
    from stackshot.web import i18n
    from stackshot.web import server  # noqa: F401  (registers the tools)
    from stackshot.web import publish as _web_publish
    from stackshot.web.tools import anchors as _wt_anchors, route as _wt_route
    _web_publish._publish = _wt_anchors._publish = _wt_route._publish = lambda: None
    from stackshot.anchors.anchorhub import core
    from stackshot.tools import slack_channel_dryrun as dry

    today = dt.datetime.now(cfg.tz()).date()
    FUTURE = (today + dt.timedelta(days=30)).isoformat()


    def setup(kind, day):
        b = cfg.CFG.setdefault("board", {})
        if kind is None: b.pop("kind", None)
        else: b["kind"] = kind
        c = cfg.CFG.setdefault("consent", {})
        c.pop("slack_channels_from", None)
        if day: c["slack_channels_from"] = day


    stored = lambda: [e["url"] for e in json.loads((root / "store/anchors.json").read_text()).get("projects/alpha", [])]


    def add(who, *urls):
        try: return "OK " + _wt_anchors._anchors("projects/alpha", add=list(urls), who=who)
        except Exception as e: return f"REFUSED {e}"      # noqa: BLE001


    try:
        # ---- the reader and the rule
        check("reader: a channel id is a Slack channel, any case", anc.is_slack_channel(CH) and anc.is_slack_channel("slack:c01") and anc.anchor_id(URL_CH) == CH)
        check("reader: a direct message, a group message, other shapes and an empty id are not", not any(anc.is_slack_channel(a) for a in (DM, "slack:G01", GH, NO, "")))
        for val, want in ((None, None), ("", None), ("soon", None), ("2026-13-45", None), (FUTURE, today + dt.timedelta(days=30)), (today.isoformat(), today)):
            setup("shared", val)
            check(f"reader: slack_channels_from {val!r} reads {want}", anc.slack_channels_from() == want, anc.slack_channels_from())
        setup("shared", None)
        check("rule: with the key unset a channel is no account read", not anc.reads_own_account(CH) and not anc.channel_rule_live())
        setup("shared", FUTURE)
        check("rule: with a day to come a channel is no account read", not anc.reads_own_account(CH) and not anc.channel_rule_live())
        setup("shared", today.isoformat())
        check("rule: from today a channel is one, a direct message always, a GitHub issue and Notion never",
              anc.reads_own_account(CH) and anc.reads_own_account("slack:c01") and anc.reads_own_account(DM) and not anc.reads_own_account(GH) and not anc.reads_own_account(NO) and anc.channel_rule_live())

        # ---- the anchors tool
        setup("shared", None)
        out = add(OWNER, URL_CH)
        check("tool: before the day a channel link is added on a shared board (log-only)", out.startswith("OK") and URL_CH in stored(), (out[:200], stored()))
        setup("shared", FUTURE)
        out = add(OWNER, URL_CH2)
        check("tool: with a day to come it is still added", out.startswith("OK") and URL_CH2 in stored(), (out[:200], stored()))
        setup("shared", today.isoformat())
        out = add(OWNER, "slack:C0CCCC3333")
        check("tool: from the day a channel link is refused on a shared board, naming the rule and the key", out.startswith("REFUSED") and "Slack channel" in out and "shared board: never" in out and 'kind = "personal"' in out, out)
        check("tool: …and stored nowhere", "slack:C0CCCC3333" not in stored(), stored())
        out = add(OWNER, URL_DM)
        check("tool: a direct message is refused as before", out.startswith("REFUSED") and URL_DM not in stored(), out)
        try: _wt_anchors._anchors("projects/alpha", remove=[URL_CH], who=OWNER); gone = URL_CH not in stored()
        except Exception as e: gone = False; print("remove:", e)      # noqa: BLE001
        check("tool: a removal of a channel link already held is never refused", gone, stored())
        out = add(OWNER, "https://github.com/acme/widgets/pull/12")
        check("tool: a GitHub pull request link is added as before", out.startswith("OK"), out[:200])
        st = {"projects/alpha": []}
        anc.add(st, "projects/alpha", [URL_CH], None, "t", account_ok=True)
        check("store: the store's own add skips a channel on a shared board from the day, even for an owner", st["projects/alpha"] == [], st)
        setup("personal", today.isoformat())
        out = add(OWNER, URL_CH)
        check("tool: a personal board's owner adds a channel link from the day too", out.startswith("OK") and URL_CH in stored(), (out[:200], stored()))
        anc.add(st, "projects/alpha", [URL_CH], None, "t", account_ok=True)
        check("store: …and the store keeps it", [e["url"] for e in st["projects/alpha"]] == [URL_CH], st)

        # ---- the anchor hub
        logs: list[str] = []
        class Grab(logging.Handler):
            def emit(self, r): logs.append(r.getMessage())
        core.log.addHandler(Grab()); core.log.setLevel(logging.INFO); logging.disable(logging.NOTSET)
        routes = {CH: [], CH2: [], DM: [], GH: []}
        for day, label in ((None, "unset"), (FUTURE, "a day to come")):
            setup("shared", day); core._KIND_SAID.clear(); logs.clear()
            got = core._personal_only("shar", "shared", dict(routes))
            check(f"hub: key {label}: a shared board keeps its channel routes and loses its direct message", CH in got and CH2 in got and DM not in got and GH in got, sorted(got))
            said = [m for m in logs if "Slack channel" in m]
            check(f"hub: key {label}: one line says 2 channel routes would be dropped from the key's day", len(said) == 1 and "2 Slack channel route(s) would be dropped" in said[0] and "board shar " in said[0], logs)
            core._personal_only("shar", "shared", dict(routes)); core._personal_only("shar", "shared", dict(routes))
            check(f"hub: key {label}: the line is said once, not at every pass", len([m for m in logs if "Slack channel" in m]) == 1, logs)
        setup("shared", today.isoformat()); core._KIND_SAID.clear(); logs.clear()
        got = core._personal_only("shar", "shared", dict(routes))
        check("hub: from the day a shared board loses its channel routes and its direct message, and keeps the GitHub one", sorted(got) == [GH], sorted(got))
        check("hub: …said once in the existing drop line, with no would-drop line", len([m for m in logs if "not personal" in m and CH in m]) == 1 and not any("would be dropped" in m for m in logs), logs)
        core._personal_only("shar", "shared", dict(routes))
        check("hub: …and not again at the next pass", len([m for m in logs if "not personal" in m]) == 1, logs)
        for day in (None, today.isoformat()):
            setup("shared", day); core._KIND_SAID.clear(); logs.clear()
            check(f"hub: a personal board keeps every route (key {day})", core._personal_only("pers", "personal", dict(routes)) == routes and not logs, logs)
        logging.disable(logging.CRITICAL)

        # ---- the wait line
        def item(*anchors):
            return {"id": "7", "gid": "a7", "status": "open", "metadata": {"wait_kind": "anchor", "wait_anchor": anchors[0], "project": "projects/alpha"}}
        consent = {"source": "the channel", "condition": "a reply", "item": "a7", "member": "member-a", "state": "A", "may_cross": "none"}
        it = item(CH)
        setup("shared", None)
        check("wait: with the key unset the wait on a channel is watched", not watching.anchors_unwatched(it, {}) and not watching.anchors_unwatched_channel(it, {}))
        setup("shared", today.isoformat())
        check("wait: from the day it is never watched, and the line names a Slack channel", watching.anchors_unwatched(it, {}) and watching.anchors_unwatched_channel(it, {}))
        check("wait: a wait on a direct message is unwatched but says nothing of a channel", watching.anchors_unwatched(item(DM), {}) and not watching.anchors_unwatched_channel(item(DM), {}))
        check("wait: a wait on a GitHub issue is still watched", not watching.anchors_unwatched(item(GH), {}) and not watching.anchors_unwatched_channel(item(GH), {}))
        setup("personal", today.isoformat())
        check("wait: a personal board watches it", not watching.anchors_unwatched(it, {}))
        line = watchers.matches_line(0, 0.0, 0.0, unwatched=True, channel=True)
        check("wait: get's line names a Slack channel and that a member's personal board would have to tell the item", line == "matches: " + K.NOT_WATCHED_CHANNEL_NONE and "Slack channel directly" in line and "personal board would have to tell" in line, line)
        line = watchers.matches_line(0, 0.0, 0.0, unwatched=True, channel=True, consent=consent)
        check("wait: with a consent record it adds where the consent stands", line.startswith("matches: " + K.NOT_WATCHED_CHANNEL + "; consent: "), line)
        check("wait: an account line is the one it was", watchers.matches_line(0, 0.0, 0.0, unwatched=True) == "matches: " + K.NOT_WATCHED_NONE and "person's own account" in K.NOT_WATCHED_NONE)
        check("wait: the catalog holds each text the same as get says it", i18n.EN["wait.not_watched_channel"] == K.NOT_WATCHED_CHANNEL_NONE and i18n.EN["wait.not_watched_channel_consent"] == K.NOT_WATCHED_CHANNEL
              and "person's own account" not in K.NOT_WATCHED_CHANNEL, (i18n.EN.get("wait.not_watched_channel"), i18n.EN.get("wait.not_watched_channel_consent")))

        # ---- the dry run
        A = {"projects/alpha": [{"url": URL_CH, "items": ["a1", "a2"], "added": 1, "by": "t", "text": "SECRETWORDS"}, {"url": URL_CH2, "items": None, "added": 2, "by": "t"},
                                {"url": URL_DM, "items": ["a3"], "added": 3}, {"url": "https://github.com/acme/widgets/pull/12", "items": ["a4"], "added": 4}, {"url": "slack:C0DDDD4444", "items": ["a1"], "added": 5}],
             "projects/beta": [{"url": URL_CH, "items": ["b1"], "added": 6}]}
        rows = dry.affected(A, "main", "shared")
        want = [("a1", "projects/alpha", "main", "example-team.slack.com"), ("a1", "projects/alpha", "main", "slack"), ("a2", "projects/alpha", "main", "example-team.slack.com"),
                ("b1", "projects/beta", "main", "example-team.slack.com"), ("project-wide", "projects/alpha", "main", "example-team.slack.com")]
        check("dry run: each channel anchor once per item, project-wide ones as such, no direct message and no GitHub link", rows == sorted(want), rows)
        text = "\n".join("\t".join(r) for r in rows)
        check("dry run: no channel id, message id or text in the list", not re.search(r"C0123ABCD|C0BBBB2222|C0DDDD4444|p1700000000000100|SECRETWORDS|archives", text), text)
        check("dry run: a personal board has none, a bad store has none", dry.affected(A, "main", "personal") == [] and dry.affected(None, "main", "shared") == [] and dry.affected({"p": "x"}, "main", "shared") == [])
        before = json.dumps(A, sort_keys=True)
        dry.affected(A, "main", "shared")
        check("dry run: the records are as they were", json.dumps(A, sort_keys=True) == before)
        copy = T / "anchors-copy.json"; copy.write_text(json.dumps(A))
        h0 = hashlib.sha256(copy.read_bytes()).hexdigest(); live0 = (root / "store/anchors.json").read_bytes()
        setup("shared", None)
        out, err = io.StringIO(), io.StringIO()
        import contextlib
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            rc = dry.main(["--anchors", str(copy)])
        check("dry run: the command lists the copy, says the rule is not live, and exits 0", rc == 0 and len(out.getvalue().splitlines()) == 5 and "not live" in err.getvalue() and "nothing written" in err.getvalue(), (rc, out.getvalue(), err.getvalue()))
        check("dry run: the copy and the board's own anchors file are untouched", hashlib.sha256(copy.read_bytes()).hexdigest() == h0 and (root / "store/anchors.json").read_bytes() == live0)
        from stackshot.core import boards as _boards
        for nm, kd in (("sh2", "shared"), ("pe2", "personal")):
            (T / nm / "store").mkdir(parents=True); (T / nm / "store/anchors.json").write_text(json.dumps({"projects/gamma": [{"url": URL_CH2, "items": ["c1"], "added": 1}]}))
        listing0 = _boards.listing
        _boards.listing = lambda: ([_boards.Board("sh2", "", T / "sh2" / "store", None, "", "shared"), _boards.Board("pe2", "", T / "pe2" / "store", None, "", "personal")], [])
        setup("shared", None)
        out = io.StringIO()
        try:
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
                rc = dry.main([])
        finally:
            _boards.listing = listing0
        check("dry run: with no file given it also reads the other boards by their own anchors file, and a personal one adds none", rc == 0 and "c1\tprojects/gamma\tsh2\texample-team.slack.com" in out.getvalue() and "pe2" not in out.getvalue(), out.getvalue())
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(err):
            rc = dry.main(["--anchors", str(T / "missing.json")])
        check("dry run: a file that does not read exits 1", rc == 1, rc)
    finally:
        pass

    print(f"{len(ran) - len(fails)}/{len(ran)} checks passed")
    sys.exit(1 if fails else 0)


_parts.main(__file__, "consent_asks", [("consent_create", part_consent_create, []), ("consent_record", part_consent_record, []), ("consent_step", part_consent_step, []), ("consent_fix", part_consent_fix, []), ("consent_state_a", part_consent_state_a, []), ("consent_slack_channel", part_consent_slack_channel, [])])
