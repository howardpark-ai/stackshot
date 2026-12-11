"""A board of several members: the tool and rules text, whose word a recorded answer is, and the gate texts that name the first member.

Each part below was a suite of its own; tests/_parts.py runs each in a child process of its own (a fresh interpreter, scratch folder and config), so no part sees another's state.

    tests/run-suite member_reads  -> exit 0 / 1"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _parts


def part_member_text():
    """Scenario test for the tool text and the rules text of a board of several members (web/tools/text.py, update.py, rules.py and the text/*.md files they fill) — made-up data, a temp folder, no live store, no network.

A board of two members (Alder the first, Birch the second). The static text an agent reads says "the item's member" where it means the member an item is for, and names the first member nowhere else
than in the list of members and the list of marks:

  * every tool's description and parameter texts, the connector's instructions, and the rules text (the Cowork view);
  * "the item's member" and its one-line definition (three cases, no fallback to the first member) are there; the mark example reads `[for <member>]`; "where this text says" is not;
  * a next line "starts with a member's name and a colon" (never "starts `<first member>:`"), and a next that opens with "a member's name: or you:";
  * the rulebook and the sessions are the board's, not the first member's.

A board of one member reads as before: tools/tool_text.py check (the snapshot is rendered from the one-member example) and tests/two_members_model_scenario.py cover it.

    tests/run-suite member_reads  → exit 0 / 1"""
    import asyncio, logging, os, pathlib, re, sys

    SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
    import _scratch, _instance
    sys.path.insert(0, STACK)
    tmp = _scratch.mkdtemp(prefix="member-text-"); T = pathlib.Path(tmp)
    toml = _instance.set_person(_instance.base_toml(), "Alder")
    toml = toml.replace('session_links = "~/.local/state/salamander/fleet"', 'session_links = ""', 1); assert 'session_links = ""' in toml
    for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"),
                     ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"), ("project_touch", f"{tmp}/touch"), ("rules", f"{tmp}/RULES.md"), ("timezone", "UTC")):
        toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
    toml += '\n[[members]]\nname = "Birch"\nemails = ["birch@example.org"]\n'
    (T / "stackshot.toml").write_text(toml, encoding="utf-8")
    (T / "RULES.md").write_text("# rules\n\n" + "- a rule the connector serves, long enough to count as a rulebook.\n" * 20, encoding="utf-8")
    os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off"); os.environ.pop("STACKSHOT_URL", None)
    for d in ("store/a", "fleet/a", "state/anchor-hub", "brain/projects", "secrets", "touch"): (T / d).mkdir(parents=True)
    (T / "store/projects.json").write_text('{"pages": {}}'); (T / "store/next-id").write_text("10"); (T / "store/anchors.json").write_text("{}")
    logging.disable(logging.WARNING)
    _STANDING = "standing"
    _BOARDS = "the board's"
    fails, ran = [], []


    def check(name, cond, got=None):
        ran.append(name)
        if not cond:
            fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:900]}" if got is not None else ""), flush=True)


    from stackshot.core import members as _members
    from stackshot.web import server
    from stackshot.web.tools import rules as _rules, text as _text, update as _update

    check("the fixture is a board of two members", [p.name for p in _members.members()] == ["Alder", "Birch"], [p.name for p in _members.members()])

    # every string a client reads: descriptions, parameter texts, instructions, the rules text
    parts = {"instructions": str(server.mcp.instructions or "")}
    for t in asyncio.run(server.mcp.list_tools()):
        parts[f"{t.name} description"] = t.description or ""
        for pname, ps in ((t.parameters or {}).get("properties") or {}).items():
            parts[f"{t.name}.{pname}"] = str(ps.get("description") or "")
    parts["rules"] = _rules._rules_text("cowork")
    for r in asyncio.run(server.mcp.list_resources()):
        parts[f"resource {r.uri}"] = r.description or ""
    whole = "\n".join(parts.values())
    check("the tool and rules text was read", len(parts) > 40 and len(whole) > 50_000, (len(parts), len(whole)))

    # the two lists that name members: the member list and the mark list; blank them, then the first member's name is nowhere
    lists = re.compile(r"several members \(Alder, Birch\)|\(\[for Alder\], \[for Birch\]\)|\[for Alder\], \[for Birch\]")
    rest = lists.sub("", whole)
    where = [k for k, v in parts.items() if lists.sub("", v).find("Alder") >= 0]
    check("(a) the first member's name appears only in the member list and the mark list", "Alder" not in rest and "alder" not in rest.lower(), (where, [m.start() for m in re.finditer("Alder", rest)][:3], rest[max(0, rest.find("Alder") - 80):rest.find("Alder") + 80]))
    check("(a) the second member's name appears only there too", "Birch" not in rest, rest[max(0, rest.find("Birch") - 80):rest.find("Birch") + 80])
    check("(a) the lists are in the text", "several members (Alder, Birch)" in whole and "[for Alder]" in whole and "[for Birch]" in whole)

    # (b) the item's member, its definition, the mark example
    check("(b) the text says the item's member and its possessive", "the item's member" in whole and "the item's member's" in whole)
    d = re.search(r"The item's member is ([^.]*)\.", whole)
    check("(b) the definition is one line of three cases", bool(d) and "mover" in d.group(1) and "next" in d.group(1) and "ask" in d.group(1) and "first member" not in d.group(1), d and d.group(1))
    check("(b) the example mark reads [for <member>]", "[for <member>]" in whole and "[for <member>]" in parts["message description"], parts["message description"][:400])
    check("(b) a next line starts with a member's name and a colon", "starts with a member's name and a colon" in whole and "starts `Alder:`" not in whole)
    check("(b) a next that opens with a member's name or you", "a member's name: or you:" in whole and _update._OPEN_LIST == "a member's name: or you:", _update._OPEN_LIST)

    # (c) the gloss that made the first member's name stand for the member is gone
    check("(c) 'where this text says' is absent", "where this text says" not in whole and "it means the member the item is for" not in whole)
    check("(c) no placeholder is left", "{{" not in whole)
    check("the rulebook and the sessions are the board's", f"{_BOARDS} {_STANDING} rules" in parts["rules description"] and "the board's Claude sessions" in parts["sessions description"], (parts["rules description"][:80], parts["sessions description"][:80]))
    check("the Cowork header names the board, not a member", "Cowork profile of the board's standing rulebook" in parts["rules"] and "a decision the item's member must make" in parts["rules"], parts["rules"][:900])
    check("the lead says the rulebook is the board's", "did not load the board's standing rulebook" in whole)
    check("the text module's values say the same", _text.VALUES["OWNER"] == "the item's member" and _text.VALUES["FOR_OWNER"] == "[for <member>]" and _text.VALUES["BOARD_WORD"] == "the board", (_text.VALUES["OWNER"], _text.VALUES["FOR_OWNER"]))

    print(("ok" if not fails else "FAILED") + f": member text scenario, {len(ran)} checks" + (f", {len(fails)} failed" if fails else "")); sys.stdout.flush(); os._exit(1 if fails else 0)


def part_member_words():
    """Scenario test for whose word an entry of metadata.answers is on a board of several members (model/member_gates.py `said_by` and `owners`, and every reader of the record) — made-up data, a temp folder,
no live store, no network.

A board of two members (member-a the first, whose records carry no `by`; member-b with the alias MB). Covers, for each reader: another member's record is not taken as the person's answer, approval or note,
the person's own is, and where another member's record is shown it carries their name:

  * `get` (the answers and the words behind a wake) and the item page's heading over those words;
  * the start repair (a hand-off's end, the way back from a stored member mover) and the reason a hand-off record is ended with;
  * the note an update's reply carries, the ask's reminder and ask-time check, the owner's words behind a wake, the approval of a pause and of a platform key, one ask per decision, the For you list,
    the back-fill call, the migration's park quote and outcome words, tools/cap_words.py, the N4 check, the fill-in of past decisions;
  * the answer line a script reads, a second member's same note, the source of the words behind a park, the escalation of an answer nobody acted on;
  * one member: every record counts and every text reads as it did.

    tests/run-suite member_reads  → exit 0 / 1"""
    import datetime as dt, html, json, logging, os, pathlib, re, subprocess, sys, time

    SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
    import _scratch, _instance
    sys.path.insert(0, STACK)
    tmp = _scratch.mkdtemp(prefix="member-words-"); T = pathlib.Path(tmp)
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
    BUILD_S = "00000000-0000-4000-8000-000000000001"
    FRONT_S = "00000000-0000-4000-8000-000000000002"
    now = time.time()
    (T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "box-a", "claude": "1.0.0"}))
    (T / "fleet/a/sessions.json").write_text(json.dumps({BUILD_S: {"name": "alpha-build", "machine": "a", "seen": now}, FRONT_S: {"name": "alpha-main", "machine": "a", "seen": now}}))
    (T / "store/projects.json").write_text(json.dumps({"pages": {"projects/alpha": {"title": "Alpha", "name": "Alpha", "org": "work", "tags": [], "type": "project", "session": "alpha-main",
        "agents": {"alpha-build": "builds it"}, "back_agents": {"alpha-build": "builds it"}, "status": "active", "board": [], "board_open": 0}}}))
    (T / "brain/projects/alpha.md").write_text("---\ntitle: Alpha\n---\n\n# Alpha\n")
    (T / "store/next-id").write_text("90"); (T / "store/anchors.json").write_text("{}")
    ASK = "Decide: ship ZEBRAWORD on Friday · Recommend: yes · Stakes: low · By: Fri"
    ASK_B = "Decide: member-b: pick GIRAFFEWORD · Recommend: yes · Stakes: low · By: Fri"
    OPTS = [{"label": "Ship it", "line": "Ship on Friday.", "recommended": True}, {"label": "Park it", "line": "Look again later.", "recommended": False, "wake": "2099-01-01"}]
    LATER = (dt.date.today() + dt.timedelta(days=30)).isoformat()


    def item(i, status="open", updated=3600, **meta):
        """Write one item as the store holds it (no save of the server's: what a repair or a reader finds)."""
        (T / f"store/a/{i}.json").write_text(json.dumps({"id": str(i), "subject": f"[work] item a{i}", "description": "- A fixture item.", "status": status,
                                                         "updated": now - updated, "state_updated": now - 3600, "confirmed": now - 3600,
                                                         "metadata": {"owner": BUILD_S, "project": "projects/alpha", **meta}}))


    def a(ago, text="", kind="comment", by="", via="board", **more):
        """An entry of metadata.answers made `ago` seconds ago; the first member's carries no `by`."""
        return {"ts": now - ago, "kind": kind, "via": via, **({"text": text} if text else {}), **({"by": by} if by else {}), **more}


    def b(ago, text="", kind="comment", **more):
        return a(ago, text, kind, by="member-b", **more)


    def handed(to, ago=1800):
        return {"to": to, "from": "alpha-main", "at": now - ago, "delivered_at": now - ago + 100, "taken_at": None, "events": []}


    git = lambda *x: subprocess.run(["git", "-C", f"{tmp}/store", "-c", "user.name=t", "-c", "user.email=t@example.invalid", *x], check=True, capture_output=True)
    git("init", "-q"); git("add", "-A"); git("commit", "-q", "-m", "fixture")
    logging.disable(logging.INFO)
    fails, ran = [], []


    def check(name, cond, got=None):
        ran.append(name)
        if not cond:
            fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:900]}" if got is not None else ""), flush=True)


    def rd(i): return json.loads((T / f"store/a/{i}.json").read_text(encoding="utf-8"))
    def meta(i): return rd(i)["metadata"]


    def refusal(fn):
        try:
            fn()
        except Exception as e:  # noqa: BLE001
            return str(e)
        return ""


    from stackshot.web import server
    from stackshot.core import config as _cfg
    from stackshot.model import ask_leaves as _askl
    from stackshot.model import cold_call as _cold
    from stackshot.model import member_gates as _mgates
    from stackshot.model import migration as _mig
    from stackshot.model import next_backfill as _nbf
    from stackshot.model import steps as _steps
    from stackshot.notify import foryou_rows as _fy
    from stackshot.service import answer as answer_svc
    from stackshot.service import answer_handover as handover_svc
    from stackshot.service import asks as asks_svc
    from stackshot.service import caller_pass as caller_svc
    from stackshot.service import gates as gates_svc
    from stackshot.service import handoff as handoff_svc
    from stackshot.service import migrations as mig_svc
    from stackshot.service import owner_words as words_svc
    from stackshot.service import store as _svcstore
    from stackshot.service import telling
    from stackshot.service import update as update_svc
    from stackshot.tools import cap_words as _capw
    from stackshot.tools import next_report as _nrep
    from stackshot.waits import handoff as _ho
    from stackshot.waits import stall as _stall
    from stackshot.web import board_home
    from stackshot.web import publish as _web_publish
    from stackshot.web import page_debts as _web_page_debts
    from stackshot.web.tools import anchors as _wt_anchors, get as _wt_get, route as _wt_route
    from stackshot.web.auth import signin as _signin

    _web_publish._publish = _wt_anchors._publish = _wt_route._publish = lambda: None
    _web_page_debts._owing_note = lambda debtor: ""
    told = []      # (item, the line)
    telling.tell_woken = lambda gid, owner, note, tag="wake": told.append((gid, note))
    telling.tell_kind = lambda kind, gid, owner, note, tag="wake": told.append((gid, note))
    telling.tell_own_move = lambda gid, owner, note, **k: told.append((gid, note))
    telling.gate_result = lambda: ("", "")
    telling.tell_comment = lambda *x, **k: []
    ONE = [{"name": "member-a", "emails": [ADA]}]
    TWO = [*ONE, {"name": "member-b", "aliases": ["MB"], "emails": [BEA]}]
    _cfg.CFG["members"] = TWO

    from starlette.testclient import TestClient

    COOKIE = _signin._ui_sign(json.dumps({"email": ADA, "exp": time.time() + 3600}))


    def run(c, shared):
        """Every reader once; `shared`: the board has two members, so only the person's own record counts. With one member every record counts, one stamped with a name that is no member's too."""
        n = "two" if shared else "one member"

        def two(name, cond_shared, cond_one, got=None):
            check(f"{n}: {name}", cond_shared if shared else cond_one, got)

        # ---- the rule itself
        theirs, mine = b(10, "x"), a(10, "x")
        two("a record is the word of who made it", _mgates.said_by(theirs, "member-b") and not _mgates.said_by(theirs, "member-a") and _mgates.owners(mine) and not _mgates.owners(theirs) and _mgates.said_by(a(1, by="MB"), "member-b"),
            _mgates.said_by(theirs, "member-a") and _mgates.owners(theirs))

        # ---- get and the item page
        item(1, mover="member-a", needs=["alpha-build"], answers=[a(300, "ADAWORD"), b(200, "BEASTEP", "step-reply"), b(100, "BEAPICK", "decision")])
        item(2, until=LATER, needs=[], mover="alpha-build", cap_ok={"wake": LATER, "by": "a board note", "quote": "TRIPWORD", "source": "member-b's note on their step"})
        got = _wt_get.stackshot_get("a1")
        lines = re.findall(r"(?m)^- .*(?:ADAWORD|BEASTEP|BEAPICK).*$", got)
        two("get heads the answers with nobody's name", "\nanswers on the board:\n" in got and "member-a's answers on the board" not in got, "member-a's answers on the board:\n" in got, got)
        two("get names who recorded each line", len(lines) == 3 and "member-a, comment: ADAWORD" in lines[0] and "member-b, note on their step: BEASTEP" in lines[1] and "member-b, answer: BEAPICK" in lines[2],
            len(lines) == 3 and not any("member-b, " in x or "member-a, " in x for x in lines) and "note on his step: BEASTEP" in lines[1], lines)
        got = _wt_get.stackshot_get("a2")
        two("get claims the words behind a wake for nobody", f"\nwords behind the wake {LATER}" in got and "member-a's words behind" not in got, f"member-a's words behind the wake {LATER}" in got, got)
        c.cookies.set(_signin._UI_COOKIE, COOKIE)
        item(3, state="parked", until=LATER, mover="alpha-build", wait_basis=f"the trip ends {LATER}", cap_ok={"wake": LATER, "by": "a board note", "quote": "TRIPWORD", "source": "member-b's note on their step"})
        board_home._board_home_drop()
        for i in (2, 3):
            page = html.unescape(c.get(f"/items/a{i}").text)
            two(f"item a{i}'s page heads those words for nobody", "<dt>Words behind the date</dt>" in page and "<dt>His words</dt>" not in page, "<dt>His words</dt>" in page and "Words behind the date" not in page, re.findall(r"<dt>[^<]*</dt><dd>TRIPWORD", page))

        # ---- the start repair: a hand-off's end and the way back from a member stored as mover
        x = "member-b" if shared else "member-a"      # the member the items are with: with one member that is the owner, and a record stamped member-b is a name that is no member's
        ask_x = ASK_B if shared else ASK
        to_b = dict(needs=["decision"], ask=ask_x, options=OPTS, mover=x, then="alpha-build", handoff=handed(x))
        item(10, **to_b, answers=[a(900, "from the first member"), a(800, "from github", via="github", comment_id=1, url="https://example.test/1")])
        item(11, **to_b, answers=[a(900, "from the first member"), b(700, "from the member handed to"), a(600, "again")])
        item(12, needs=["alpha-build"], mover="alpha-build", handoff=handed(x), answers=[a(900, "from the first member")])
        back = dict(needs=["alpha-build"], mover=x, then="alpha-build", next="alpha-build: build it")
        item(13, **back, handoff=handed(x), answers=[a(900, "the first member's")])
        item(14, **back, handoff=handed(x), answers=[b(900, "their own")])
        item(15, updated=600, **back, handoff=handed("member-a"), answers=[b(1200, "before the item was last written")])
        item(16, updated=600, **back, handoff=handed("member-a"), answers=[b(300, "after it")])
        item(17, updated=600, **back, answers=[a(300, "the first member's")])
        item(18, updated=600, **back, answers=[b(300, "their own")])
        mig_svc.migrate_owner_mover()
        h = lambda i: meta(i).get("handoff") or {}
        ended = lambda i: bool(h(i).get("taken_at"))
        why = lambda i: json.dumps(h(i), ensure_ascii=False)
        two("repair: another member's comment, on the board or GitHub, ends no hand-off", not ended(10), ended(10) and "member-a's answer was already on the item" in why(10), h(10))
        two("repair: the answer of the member handed to ends it, at its own time, under their name", ended(11) and abs(h(11)["taken_at"] - (now - 700)) < 1 and "member-b's answer was already on the item" in why(11),
            ended(11) and abs(h(11)["taken_at"] - (now - 900)) < 1 and "member-a's answer was already on the item" in why(11), h(11))
        two("repair: a hand-off the item left names the member it went to", "it is no longer member-b's to move" in why(12), "member-a's answer was already on the item" in why(12), h(12))
        back_ = lambda i: meta(i).get("mover") == "alpha-build"
        two("repair: another member's answer is no proof the member stored as mover let the item go", not back_(13) and not back_(17), back_(13) and back_(17), (meta(13), meta(17)))
        check(f"{n}: repair: that member's own answer is", back_(14) and back_(18), (meta(14), meta(18)))
        two("repair: a hand-off to someone else does not date the way back", not back_(15), back_(15), meta(15))
        check(f"{n}: repair: an answer after the item's last write does", back_(16), meta(16))

        # ---- the reason a save ends a hand-off record with
        item(20, **to_b)
        it = rd(20)
        done = handoff_svc.handoff_his_over("a20", it, ("member-b", "board"))
        two("a board answer of the member handed to is recorded under their name", done and "member-b answered on the board" in json.dumps(it["metadata"]["handoff"]), done and "member-a answered on the board" in json.dumps(it["metadata"]["handoff"]), it["metadata"].get("handoff"))
        item(21, needs=["alpha-build"], mover="alpha-build", handoff=handed(x))
        it = rd(21)
        done = handoff_svc.handoff_his_over("a21", it, None)
        two("…and an item that left them is no longer theirs to move", done and "it is no longer member-b's to move" in json.dumps(it["metadata"]["handoff"], ensure_ascii=False),
            done and "it is no longer member-a's to move" in json.dumps(it["metadata"]["handoff"], ensure_ascii=False), it["metadata"].get("handoff"))

        # ---- the note an update's reply carries
        item(25, needs=["alpha-build"], mover="member-a", answers=[a(500, "earlier", "decision"), b(60, "LATEWORD")])
        note = update_svc._answered_since_note("a25", rd(25), "alpha-build")
        two("the reply note names who recorded the latest answer", "(note: member-b commented on" in note and "since that," in note and "his answer" not in note, "(note: member-a commented on" in note and "since his answer," in note, note)

        # ---- the ask's reminder and its check: the asked member's notes
        item(30, needs=["decision"], ask=ASK, options=OPTS, mover="member-b", answers=[a(100, "ADANOTE"), b(90, "BEANOTE")])
        pre = gates_svc.ask_pre("a30")
        remind = asks_svc._ask_after_write(pre, "alpha-build", "", False, [])
        two("the reminder quotes the asked member's notes and names them", "for member-b;" in remind and "member-b's notes since the ask: " in remind and "BEANOTE" in remind and "ADANOTE" not in remind,
            "for member-a;" in remind and "His notes since the ask: " in remind and "BEANOTE" in remind and "ADANOTE" in remind, remind)
        asked = asks_svc._ask_after_write(pre, "alpha-build", ASK, False, [])
        two("the ask-time check does too", "(check: member-b has written" in asked and "BEANOTE" in asked and "ADANOTE" not in asked, "(check: member-a has written" in asked and "ADANOTE" in asked, asked)
        item(31, needs=["decision"], ask=ASK, options=OPTS, mover="member-b", answers=[a(100, "ADANOTE")])
        asked = asks_svc._ask_after_write(gates_svc.ask_pre("a31"), "alpha-build", ASK, False, [])
        two("…and says nothing when only another member wrote", asked == "", "ADANOTE" in asked, asked)
        two("notes_since reads one member's", [x["text"] for x in _askl.notes_since(meta(30), 0, "member-a")] == ["ADANOTE"], len(_askl.notes_since(meta(30), 0, "member-a")) == 2)

        # ---- the owner's words
        item(35, until=LATER, mover="alpha-build", answers=[b(200, f"park this until {LATER}")])
        got = words_svc._owner_quote_on(rd(35), [], 14)
        two("another member's words are not the owner's behind a wake", got == ("", "", ""), got[0] == "a board answer", got)
        item(36, until=LATER, mover="alpha-build", answers=[a(300, f"park it until {LATER}"), b(200, f"park this until {LATER}")])
        got = words_svc._owner_quote_on(rd(36), [], 14)
        two("the owner's are", got[1].startswith("park it until") and got[2].startswith("member-a's comment"), got[1].startswith("park this until"), got)
        bad = refusal(lambda: words_svc._cap_words_entry("a35", {"ts": meta(35)["answers"][0]["ts"]}, rd(35)))
        two("the words job refuses another member's entry", "that entry is member-b's, not member-a's own words" in bad, bad == "", bad)
        check(f"{n}: …and takes the owner's", words_svc._cap_words_entry("a36", {"ts": meta(36)["answers"][0]["ts"]}, rd(36))[1]["text"].startswith("park it"))

        # ---- a pause, a platform key
        pause = lambda rec: _stall.authorize("a1", [rec], now)
        two("another member approves no pause", "carries no answer of member-a's" in pause(b(60, "pause it")), pause(b(60, "pause it")) == "", pause(b(60, "pause it")))
        check(f"{n}: the owner does", pause(a(60, "pause it")) == "", pause(a(60, "pause it")))
        key = {"metadata": {"answers": [a(300, kind="decision", choice="Reject"), b(100, kind="decision", choice="Approve")]}}
        got = caller_svc._decision_of(key)
        two("another member's decision approves no key", got and got[0] == "reject", got and got[0] == "approve", got)
        two("…and decides nothing alone", caller_svc._decision_of({"metadata": {"answers": [b(100, kind="decision", choice="Approve")]}}) is None, caller_svc._decision_of({"metadata": {"answers": [b(100, kind="decision", choice="Approve")]}}) is not None)

        # ---- one ask per decision
        def again(i, mover, rec):
            item(i, needs=["alpha-build"], mover="alpha-build", answers=[rec])
            m = {**meta(i), "needs": ["decision"], "ask": ASK, "mover": mover}
            return refusal(lambda: gates_svc.gate_decision_again(rd(i), m, ["alpha-build"], ASK, f"a{i}"))
        got = again(40, "member-a", b(300, "a side word"))
        two("another member's comment keeps no ask from being put", got == "", "member-a answered" in got, got)
        check(f"{n}: the asked member's answer does", "Refused: member-a answered" in again(41, "member-a", a(300, "yes")), again(41, "member-a", a(300, "yes")))
        got = again(42, "member-b", b(300, "yes"))
        two("…under the name of the member asked", "Refused: member-b answered" in got, "Refused: member-a answered" in got, got)
        two("…and says their beside that name", "back on their call" in got and "they are not asked again" in got and "Act on their answer" in got and " his " not in got,
            "back on his call" in got and "he is not asked again" in got and "Act on his answer" in got, got)

        # ---- For you, the back-fill call, the migration, the tools
        closed = lambda rec: {"status": "completed", "metadata": {"answers": [rec]}}
        two("For you is the owner's list", _fy.watched(closed(b(60, "x")))[0] is False, _fy.watched(closed(b(60, "x"))) == (True, "he answered on it"), _fy.watched(closed(b(60, "x"))))
        check(f"{n}: …where their answer counts", _fy.watched(closed(a(60, "x"))) == (True, "he answered on it"))
        both = {"status": "completed", "subject": "s", "metadata": {"answers": [a(300, "ADADONE"), b(200, "BEADONE shipped")]}}
        sent = json.loads(re.search(r"<item>\n(.*)\n</item>", _cold.build_backfill_message("a1", both, {}, []), re.S).group(1))["owner_answers"]
        two("the back-fill call gets the owner's answers", sent == ["ADADONE"], sent == ["ADADONE", "BEADONE shipped"], sent)
        two("…and so does the record's outcome text", "ADADONE" in _mig.record_text(both) and _mig.outcome_words(both) == [], "shipped" in _mig.outcome_words(both), _mig.record_text(both))
        item(45, until=LATER, mover="alpha-build", answers=[a(3000, f"park it until {LATER}"), b(2000, f"park this until {LATER}")], hold_set={"at": now - 3600, "by": "alpha-build"})
        got = _mig.park_quote(rd(45), now)
        two("the migration's park quote is the owner's", got and got["text"].startswith("park it"), got and got["text"].startswith("park this"), got)
        two("cap_words marks only the owner's entry as his", _capw.attributed(a(60, "park it")) and not _capw.attributed(b(60, "park it")), _capw.attributed(b(60, "park it")))
        load = _capw.load
        _capw.load = lambda number: {"status": "completed", "subject": "s", "metadata": {"answers": [b(60, "park it")]}}
        try:
            shown = "\n".join(_capw.plan_a(1, "", now)["lines"])
        finally:
            _capw.load = load
        two("…and names whose another is", "member-b's, not his" in shown, "member-b's" not in shown and "HIS" in shown, shown)
        ticked = {"status": "open", "metadata": {"owner": BUILD_S, "steps": _steps.stored([{"text": "member-b: sign QUILL", "status": _steps.DONE, "by": "alpha-build", "at": now - 10}])}}
        n4 = lambda rec: [r for r in _nrep.check_item({**ticked, "metadata": {**ticked["metadata"], "answers": [rec]}}) if r[0] == "N4"]
        two("N4: another member's words show no tick of this member's step", len(n4(a(60, "ok"))) == 1, n4(a(60, "ok")) == [], n4(a(60, "ok")))
        check(f"{n}: N4: the step's member's own do", n4(b(60, "ok")) == [], n4(b(60, "ok")))
        past = {"owner": BUILD_S, "mover": "member-a", "answers": [b(300, kind="decision", choice="Ship it", ask=ASK)]}
        _nbf.apply(past, _nbf.plan(past))
        ticks = [(t["by"], t["text"]) for t in _steps.view(past) if t["status"] == _steps.DONE]
        two("a past decision filled in is marked done by who decided, under their name", len(ticks) == 1 and ticks[0][0] == "member-b" and ticks[0][1].startswith("member-b: "),
            len(ticks) == 1 and ticks[0][0] == "member-a" and ticks[0][1].startswith("member-a: "), ticks)
        done_a = _steps.stored([{"text": "member-a: ship ZEBRAWORD on Friday → Ship it", "status": _steps.DONE, "by": "member-a", "at": now - 300}])
        past = {"owner": BUILD_S, "mover": "member-a", "steps": done_a, "answers": [b(300, kind="decision", choice="Ship it", ask=ASK)]}
        add, have = _nbf.audit(past)
        two("…and another member's done step is no record of this decision", len(add) == 1 and have == [], add == [] and len(have) == 1, (add, have))

        # ---- the answer line, a second member's same note
        line = lambda rec: handover_svc._answer_line({"metadata": {"answers": [rec]}}).split("\t")
        two("the answer line names who answered, after the words of a decision", line(b(60, "ok", "decision", choice="Ship it"))[:3] == ["decision", "Ship it", "ok"] and line(b(60, "ok", "decision", choice="Ship it"))[4:] == ["member-b"] and line(a(60, kind="decision", choice="Ship it"))[4:] == ["member-a"],
            line(b(60, "ok", "decision", choice="Ship it"))[2] == "ok" and line(a(60, kind="decision", choice="Ship it"))[2] == "", line(b(60, "ok", "decision", choice="Ship it")))
        item(50, status="completed")
        codes = [answer_svc._answer("a50", "", "SAMEWORDS", "comment", by=who) for who in ("member-a", "member-b", "member-b")]
        got = [(x.get("by", "member-a"), x["text"]) for x in meta(50).get("answers", [])]
        two("the same note from two members is kept twice, a repeat of one once", codes == ["closednote"] * 3 and got == [("member-a", "SAMEWORDS"), ("member-b", "SAMEWORDS")], codes == ["closednote"] * 3 and len(got) == 1, (codes, got))

        # ---- the words behind a park and the escalation name who answered
        item(55, state="your-step", step=f"{x}: sign HERON", mover=x, then="alpha-build", next="alpha-build: carry on")      # once the note is in, the item names no member: its person is then the first
        code = answer_svc._answer("a55", "", "I will do it next week", "note", by="member-b")
        src = str((meta(55).get("cap_ok") or {}).get("source"))
        two("a park from a step note names whose note", src.startswith("member-b's note on their step, "), src.startswith("member-a's note on his step, "), (code, src, meta(55)))
        item(56, needs=["decision"], ask=ask_x, options=OPTS, mover="member-a", then="alpha-build")      # the member asked is not the stored mover
        code = answer_svc._answer("a56", "Park it", "", "answer", by="member-b")
        src = str((meta(56).get("cap_ok") or {}).get("source"))
        two("a park from a pick names who picked", src.startswith("member-b's answer on the board, "), src.startswith("member-a's answer on the board, "), (code, src))
        item(57, needs=["decision"], ask=ask_x, options=OPTS, mover=x, then="alpha-build")
        answer_svc._answer("a57", "Ship it", "", "answer", by="member-b")
        told.clear()
        answer_svc._answer_tick(time.time() + 86400)
        got = " ".join(t for g, t in told if g == "a57")
        two("the escalation names who answered", "member-b answered" in got and "see that the answer is acted on" in got, "member-a answered" in got and "see that his answer is acted on" in got, got)

        # ---- the four name matchers read every member (a second member's name is not a session, a no-action note, a wait or a dated note's name)
        from stackshot.service import messaging as _msg
        from stackshot.web.tools import notes as _wt_notes, rules as _wt_rules
        for who in ("member-a", "Member-A board"):
            check(f"{n}: the first member is not a session ({who})", not telling._owner_is_session(who))
        check(f"{n}: a session name is a session", telling._owner_is_session("alpha-build"))
        _real_names = telling._anc.names
        telling._anc.names = lambda: {"u1": "member-a", "u2": "member-b", "u3": "MB board"}      # a registry that holds panes named like the members: only a board of one member lets the second name read as a session
        try:
            check(f"{n}: the first member is not a session even where a pane has its name", not telling._owner_is_session("member-a"))
            check(f"{n}: the second member's name is a session only on a board of one", telling._owner_is_session("member-b") is (not shared))
            check(f"{n}: the second member's alias with ' board' is a session only on a board of one", telling._owner_is_session("MB board") is (not shared))
        finally:
            telling._anc.names = _real_names
        check(f"{n}: nothing needed from the second member is a no-action note only where it is a member", bool(_msg._own_no_actions("nothing needed from member-b")) is shared)
        check(f"{n}: nothing for the second member's alias is a no-action note only where it is a member", bool(_msg._own_no_actions("nothing for MB")) is shared)
        check(f"{n}: the first member's no-action phrase reads as before", bool(_msg._own_no_actions("nothing needed from member-a")) and bool(_msg._own_no_actions("no action needed from you")))
        check(f"{n}: the first member's wait reads as before", _wt_notes._waits_on_owner("blocked on member-a's decision") and _wt_notes._waits_on_owner("waits until member-a decides"))
        check(f"{n}: the second member's wait draws the note only where it is a member", _wt_notes._waits_on_owner("blocked on member-b's decision") is shared and _wt_notes._waits_on_owner("waits until MB decides") is shared)
        both = "- keep it (member-a, 2026-11-30)\n- and this (member-b, 2026-11-30)\n- and (MB 2026-11-30)\n- and (Adapted 2026-11-30)"
        got = _wt_rules._cowork_filter(both)
        check(f"{n}: the dated note of the first member is stripped", "member-a, 2026" not in got and "keep it" in got, got)
        check(f"{n}: the dated note of the second member is stripped only where it is a member", ("member-b, 2026" in got) is (not shared) and ("MB 2026" in got) is (not shared), got)
        check(f"{n}: a note dated with no name is stripped", "Adapted 2026" not in got, got)


    with TestClient(server.mcp.http_app(), base_url=BOARD, raise_server_exceptions=False) as c:
        run(c, True)
        _cfg.CFG["members"] = ONE
        board_home._board_home_drop()
        check("a board of one member is not one of several", not _mgates.many())
        run(c, False)

    print(("ok" if not fails else "FAILED") + f": member words scenario, {len(ran)} checks" + (f", {len(fails)} failed" if fails else "")); sys.stdout.flush(); os._exit(1 if fails else 0)


def part_first_member_gates():
    """Scenario test for the model's gate texts and quote check that name the board's first member (no OWNER constant): made-up data, a temp folder, no live store, no network.

A probe process loads a one-member config and, for a list of members, puts that list where `members.members()` reads it (the cache a changed config rebuilds); the model code then
names the first member of the list at the time of the call.

Covers:
  * one member (Pat): the long-link refusal, the actor note, the command-line check and the quote check give exactly the text and answers they gave when the name was a constant;
  * two members (Pat, Sam): the same, Pat is named and Sam never is;
  * the list put the other way round (Sam, Pat) after the first call: Sam is named, and the quote check follows (a name read once at import would not).

    tests/run-suite member_reads       -> exit 0 / 1"""
    import json, os, pathlib, re, subprocess, sys

    SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
    import _scratch, _instance
    tmp = _scratch.mkdtemp(prefix="first-member-gates-"); T = pathlib.Path(tmp)
    fails = []; ran = []


    def check(name, cond, got=None):
        ran.append(name)
        if not cond:
            fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:700]}" if got is not None else ""))


    BASE = _instance.base_toml()
    for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"), ("fleet_names", f"{tmp}/names.tsv"), ("state", f"{tmp}/state"),
                     ("secrets", f"{tmp}/secrets"), ("session_links", f"{tmp}/sala"), ("project_touch", f"{tmp}/touch")):
        BASE, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', BASE); assert n == 1, key
    CONFIG = T / "stackshot.toml"
    CONFIG.write_text(_instance.set_person(BASE, "Pat"), encoding="utf-8")


    def run(code, *args):
        env = {k: v for k, v in os.environ.items() if not k.startswith("STACKSHOT_") and k not in ("BOARD_MCP_CONFIG", "BOARD_MCP_AUTH")}
        env.update(STACKSHOT_CONFIG=str(CONFIG), HOME=str(T / "home"), PYTHONDONTWRITEBYTECODE="1", STACKSHOT_PROC_NET=str(T / "procnet-none"))
        r = subprocess.run([sys.executable, "-c", code, *args], capture_output=True, text=True, env=env, cwd=STACK, timeout=120)
        try:
            return json.loads(r.stdout.strip().splitlines()[-1]), r
        except Exception:
            return None, r


    PROBE = r"""
import json, sys
from stackshot.core import members
from stackshot.model import decision_gates as dg, field_gates as fg, said

def put(*names):
    members._seen = (members._inputs(None), [members.Person(n, (), (n.lower() + "@example.com",)) for n in names])

def snap():
    return {
        "first": members.first().name,
        "long_link": dg.long_link_refusal("https://example.com/x"),
        "command": [fg._owner_command("Pat: `ls`"), fg._owner_command("Sam: `ls`")],
        "words": [said._owner_words({"description": "Pat: \"ship it\""}), said._owner_words({"description": "Sam: \"ship it\""}), said._owner_words({"description": "Pat, Mon"})],
        "actor": dg._actor_note({"ask": "Decide: do you want it?", "options": []}),
    }

names = sys.argv[1:]
put("Pat")
first_call = snap()
if names != ["Pat"]:
    put(*names)
print(json.dumps({"start": first_call, "now": snap()}))
"""
    one, r = run(PROBE, "Pat"); check("the probe runs on one member", one is not None, r.stderr[-600:])
    two, r = run(PROBE, "Pat", "Sam"); check("the probe runs on two members", two is not None, r.stderr[-600:])
    rev, r = run(PROBE, "Sam", "Pat"); check("the probe runs on the list put the other way round", rev is not None, r.stderr[-600:])
    if one and two and rev:
        o = one["now"]
        check("one member: the long-link refusal names the member", o["long_link"].startswith("Refused: the ask links a long page (https://example.com/x), not a decision page. Pat decides from the page the ask links, so "), o["long_link"])
        check("one member: the command line and the quote check answer for the member",
              o["command"] == [True, False] and o["words"] == ["quoted in the text", "", "quoted in the text"], o)
        check("one member: the actor note's example names the member", "Pat" in o["actor"], o["actor"])
        check("two members: the actor note names the first member (an item with no member of its own), the second never", two["now"]["actor"] == one["now"]["actor"] and "Sam" not in two["now"]["actor"], two["now"])
        check("two members: the long-link refusal of no item says the item's member", "the item's member decides from the page the ask links" in two["now"]["long_link"] and "Pat" not in two["now"]["long_link"] and "Sam" not in two["now"]["long_link"], two["now"]["long_link"])
        r2 = rev["now"]
        check("the list put the other way round: the first member of it is named, in the texts, the command line and the quote check",
              r2["first"] == "Sam" and r2["long_link"] == two["now"]["long_link"] and r2["actor"].replace("Sam", "Pat") == o["actor"]
              and r2["command"] == [False, True] and r2["words"] == ["", "quoted in the text", ""], r2)
        check("the first call and the call after the list changed agree for one member", one["start"] == one["now"])

    print(f"{len(ran) - len(fails)}/{len(ran)} checks passed")
    sys.exit(1 if fails else 0)


_parts.main(__file__, "member_reads", [("member_text", part_member_text, []), ("member_words", part_member_words, []), ("first_member_gates", part_first_member_gates, [])])
