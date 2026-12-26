"""Scenario tests for the decision gates on a create or an update (stackshot/model/decision_gates.py, `_gate_*`, with the option-label check of stackshot/model/option_labels.py), in six parts that each run in a process of their own (formerly the suites lettered_alternatives, option_label_letter, decision_stance, open_question_ask, own_step_decision and decision_mockup). Fixture data in a temporary store, no live store, no network, no server process (the server module is imported and called in-process, on a temporary config). The parts set up their own instances and change module state of the code under test, so each runs in a process of its own; the file runs them one after the other, adds their check counts and exits 1 when a part fails. The set-up lines the parts share (the config, the fixture store, the check helpers) are written once below.

Part `lettered_alternatives` - Scenario test for the gate that refuses a needs=decision item whose ask names alternatives while it lists no options (decision_gates._gate_alternatives,
decision_gates._lettered_alternatives) — fixture data, no live store, no network, no server process (the server module is imported and called in-process, on a temporary config).

Without options the item page draws a bare Yes / No for the ask, which is wrong for a pick between alternatives. The gate already read keywords ("which of the two", "pick one",
"Option A") and a list ("x, y or z", "x vs y"); it missed labeled choices in the Decide part: "A or B", "A (full height, as now) or B (starts below the cards)", "A: … or B: …". This covers, on create and on update:

  - refused, nothing written: the exact shape "Decide: which way the side panel's left line runs, A (full height, as now) or B (starts below the cards) · Recommend: A · Stakes: … · By: …",
    "vendor A or B", "A or B for the build", "B or C", "A / B", "A vs B", the colon form, a pair inside a chain ("D or A or B", "C or B or D"); the refusal says to put each alternative in as one option and gives the option form;
  - accepted: the same asks with options listed; a plain yes/no ("Decide: ship it? · Recommend: yes …", "whether to take vendor A"), one letter alone ("plan A"), lowercase "a or b" and the
    article ("a new column or the old one"), "merge now or later" (an "or" between unlabeled words), quoted words ("accept "yes" or "no" in the form field?"), letters out of order ("B or A"), a letter inside a word or a code ("A/B test", "Q3 or B2"),
    an item that needs no decision with the same words;
  - an update that writes such an ask without options is refused and leaves the ask unchanged; with options in the same call it is accepted; clearing the options under such an ask is refused.

Part `option_label_letter` - Scenario test for the write gate that refuses an option label opening with a lone letter — fixture data, no live store, no network, no server process (the gate is
called in-process, on a temporary config).

The board letters a decision's options itself (A, B, C by place in the list), so a label that opens with a letter of its own can cross the board's: the card
lettered A would read "B full panel". The gate (wait_gates._gate_options, over option_labels.lone_letter_lead) refuses such a label on a new write and says why.

Covers, one group each: a letter followed by a separator (`A: x`, `A) x`, `A. x`, `A - x`, an em dash, the board's own middle dot with the articles A and I too), a letter in parentheses, a bare letter, a
lone Hangul syllable then `)`, `.` or `:`, the prefixes Option / Choice / Design / Mockup / Variant / Alt / Alternative / Version / Layout / Style (and Plan with a separator) with any white space after them,
and the labels that must pass (a letter then a plain word, as in "A one-line strip", "I think so", "B full panel", "X Corp", a letter then a Hangul word spaced or not, a lower-case article after a prefix,
hyphenated and dotted words such as X-ray and U.S. plan, a letter in parentheses with no space after it, an ordinary label); the refusal text carrying its reason, its example and the order the letters
follow; a list of three with a label shaped like the board's own lettering; the create tool refusing the same label with the same text; an accepted label still matching the ask's Recommend part
(no note), a stored option read back unchanged; the cold call's rubric telling its model a label carries no letter.

Part `decision_stance` - Scenario test for the gate that keeps the item page's Yes / No fallback from being drawn under a question it cannot answer when the question is not phrased with an English question word
(decision_gates._gate_recommend_stance, ask_read.recommend_stance) — fixture data, no live store, no network, no server socket.

A needs=decision item with no options gets a bare Yes / No on the item page. The open-question gate reads the Decide part for an English question word, so a noun phrase or a question in another language
passed it and the page drew Yes / No under "who joins and which topic". The write check reads the Recommend part instead: with no options it must be a yes or a no, in any language (the English words ship;
other languages' words come from [keywords.ask_options] yes_no_words, here Greek stand-ins and the invented "vey").

  1  a create with no options is refused when the Recommend names a person, a topic or a date (a noun-phrase Decide, a Greek Decide, a yes/no Decide), or only starts with the letters of a yes/no word
     (Yesterday, Nothing, Go with Elena); the refusal quotes the Recommend, says the page would draw Yes / No, gives the options form and the yes/no way out; an English question word keeps its own refusal first
  2  accepted: a Recommend that opens with yes, no, approve, decline, go ahead, hold, okay, behind a quote or mark; with options listed (the Recommend naming a label); an item that is no decision
  3  the words come from configuration: a configured Greek yes passes only while it is configured (a live reload), a `particles` suffix may follow one, the English words keep working
  4  an update: a changed ask, options cleared, or a move to needs=decision with such a Recommend is refused; an item already stored this way is not refused for an unrelated write or a close
  5  the asks the server writes itself (the watchers' questions, the post-wake question) and the question route are not read
  6  the reading functions; 7 the tool text says it

Part `open_question_ask` - Scenario test for the gate that keeps the item page's Yes / No fallback from being asked an open question (decision_gates._gate_open_question) and the Recommend note beside it — fixture
data, no live store, no network, no server socket.

  1  the open-question gate on a create: a needs=decision item with no options is refused when the Decide part of its ask opens with what, which, how, who, whom, whose, when, where or why (each of the nine),
     also behind a quote or bracket, in capitals and as "What's"; the refusal names the Decide wording, says the page would show Yes / No, gives the options form and the yes/no rewording, keeps the relaunch
     hint, and nothing is written. Passes: whether / should / is / do / can / if frames, a Decide part that holds "what" later, "whoever", the same open question with options, an item that is no
     decision; "ship X now or hold" names no interrogative and passes; a list of alternatives is the alternatives gate's
  2  the same on an update: a changed ask, an options=none or clear_options that leaves an open ask without options, a move to needs=decision with an open ask already stored; an update that
     writes none of ask, options or needs (a priority, a description, a next, the same needs re-sent) is not refused for a stored open-ended ask
  3  the Recommend part: an ask whose Recommend part does not name the recommended option's label is accepted with the reply note (case-insensitive substring), never refused: scripts file asks of
     their own wording; naming the label ends the note
  4  the asks the server writes itself pass: the watcher questions (relay, drop) and the post-wake question, built with their options; a cold call's ask_owner answer is written through the update
  4  also: the question route (the script marker) skips the gate
  5  the tool text: create and update say an open question lists options or is a yes/no, no longer say an open question gets Yes and No beside a box, and say the Recommend names the label

Part `own_step_decision` - Scenario test for the gate that keeps the owner's own action out of needs=decision (decision_gates._gate_own_action) — fixture data, no live
store, no network, no server process (the server module is imported and called in-process, on a temporary config).

A decision is a choice the owner makes; a step is something he does (step=<his action>, which stores the your-step state and which the board ticks when
he says it is done). An ask that only confirms his own action reads his Yes as consent, not as the step done, so it is refused.

Covers: on create and on update, a needs=decision ask that only confirms his own action is refused with the message that names
step="<his action>" and says a real choice stays a decision: "have you done …", "did you run …", "has <owner> set …",
"is it done", "are they done", Yes/No (or Done/Not yet) options over a single `<owner>:` line of next, and a Decide part that names his own
action ("Decide: install the apps and delete the test repo?") with Yes/No over one or more of his next lines that are that action; nothing is written. Real
decisions are accepted: Approve/Decline over a go-ahead, options that name alternatives (even with a "have you …" ask), an open question
("which …", "should we …"), Yes/No options with no own line in next. A your-step with step=<his action> is accepted, and so is an update
that turns a refused shape into one. The rule is to refuse only when the ask's question is his own action, read from his own next lines:
Yes/No over one own line that the ask does not name ("whether to merge the patch" over "<owner>: review the patch") is a decision, and so is a
judgement or an alternative ("have you decided …", "have you changed your mind …", "is it complete enough to send", "has he run into the bug himself", "… and does it work for you", "… or may I pick …", "is the plan complete enough …"); Approve/Decline or no options
over his own line that the Decide part names ("Decide: delete the test repo?") is refused; a write that only changes next refuses an
unchanged ask only when a new line of his is the action the ask confirms.

Part `decision_mockup` - Scenario test for a design decision's mockup link (decision_gates._gate_mockup and ui/render.mockup_url) — fixture data, no live
store, no network, no server socket.

  1  the write gate: create and update refuse a needs=decision write whose description or next links a claude.ai artifact page while the
     ask does not, and an option (label or line) that holds a markdown link or a bare http(s) URL, saying the link goes in the ask; the refusal names the link and says to put [mockup](url) in the ask's Decide part, and nothing is written; a decision whose ask
     carries the link is accepted, and so is a decision with no artifact link anywhere; an item that is no decision is never judged
  2  the pages (ui/render_home.py, ui/render_item.py): the home row (Your move) and the item page's Ask block draw
     "Mockup ↗" beside the question, opening the first link (the ask's, then the options', then the description's) in a new tab; an item with no
     artifact link draws none, and neither does a closed item
  3  the tool text: create and update say it in one line
  4  a mockup page of the fleet tool's web UI (https://<host>/mockup/<n>, the host from [client] mockup_hosts, the instance config only) counts like a claude.ai artifact page: the write
     gate, the first-link rule, the home row's and the item page's "Mockup ↗" (a plain link, never an iframe) and the bare link's label; a lookalike host, http://, a host with a port or
     userinfo, a non-numeric id and a link only quoted inside another address are no mockup; a missing, misshaped or empty key means no host and never crashes


    tests/run-suite decision_gates        -> exit 0 / 1"""
import json, logging, os, pathlib, re, subprocess, sys, time, datetime as dt
SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)


# ================================================================ the set-up the parts share
def _boot(prefix, dirs, tweak=None):
    """A temporary config and store folder: the base config pointed into a scratch folder (`tweak(toml, tmp)` may change it before it is written), the environment the code under test reads, the folders in `dirs`.
    Returns (tmp, T)."""
    import _scratch, _instance, _stored_roles
    tmp = _scratch.mkdtemp(prefix=prefix); T = pathlib.Path(tmp)
    toml = _instance.apply(_instance.base_toml())
    toml = toml.replace('session_links = "~/.local/state/salamander/fleet"', 'session_links = ""', 1); assert 'session_links = ""' in toml   # never the host's sala store (session links off)
    for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"),
                     ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"), ("project_touch", f"{tmp}/touch"), ("rules", f"{tmp}/RULES.md"), ("timezone", "Asia/Dubai")):
        toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
    toml, n = re.subn(r'(?m)^prefixes = .*$', 'prefixes = ["[work] ", "[home] "]', toml); assert n == 1
    if tweak: toml = tweak(toml, tmp)
    (T / "stackshot.toml").write_text(toml, encoding="utf-8")
    (T / "RULES.md").write_text("# rules\n\n" + "- a rule the connector serves, long enough to count as a rulebook.\n" * 20, encoding="utf-8")
    os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off", STACKSHOT_FLEET_DIR=f"{tmp}/fleet"); os.environ.pop("STACKSHOT_URL", None)
    os.environ.pop("CLAUDE_CODE_SESSION_ID", None)
    for d in dirs: (T / d).mkdir(parents=True)
    sys.path.insert(0, STACK); logging.disable(logging.INFO)
    return tmp, T


def _checker(limit):
    """The check recorder of a part: (ran, fails, check), a failure printed with up to `limit` characters of what was got."""
    ran = []; fails = []
    def check(name, cond, got=None):
        ran.append(name)
        if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:limit]}" if got is not None else ""))
    return ran, fails, check


def _kiwi(prefix):
    """The instance of the parts that create through the tools: the project kiwi with a front agent and a builder. Returns (tmp, T, NAMES, U)."""
    tmp, T = _boot(prefix, ("store/a", "fleet/a", "state/anchor-hub", "brain/projects", "brain/infra", "secrets"))
    NAMES = ("home-kiwi", "home-kiwi-main", "home-kiwi-engineer")
    U = {n: f"00000000-0000-4000-8000-00000000000{i}" for i, n in enumerate(NAMES, 1)}
    (T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "testbox", "claude": "1.0.0"}))
    (T / "fleet/a/sessions.json").write_text(json.dumps({u: {"name": n, "machine": "a", "url": "", "seen": "x"} for n, u in U.items()}))
    (T / "store/next-id").write_text("10"); (T / "store/anchors.json").write_text("{}")
    (T / "brain/projects/kiwi.md").write_text("---\ntype: project\ntitle: Kiwi\ndisplay-name: home-kiwi\nagents:\n  home-kiwi-main: talks to the owner\n"
                                               "  background:\n    home-kiwi-engineer: builds and merges\nstatus: active\n---\n\n# x\n", encoding="utf-8")
    import _stored_roles
    _stored_roles.write(T / "store", {"projects/kiwi": {"home-kiwi-engineer": "builder"}},
                        rows={"projects/kiwi": {"agents": {"home-kiwi-main": "talks to the owner", "home-kiwi-engineer": "builds and merges"}, "back_agents": {"home-kiwi-engineer": "builds and merges"}}})
    return tmp, T, NAMES, U


def _alpha(prefix, hub=False):
    """The instance of the parts that read the ask of a decision: the project alpha with a front agent, a builder and a stew, a person set, no transcripts of the host. Returns (tmp, T, U, now0, H)."""
    import _instance
    def tweak(toml, tmp):
        toml = _instance.set_person(toml)
        toml, n = re.subn(r'(?m)^transcripts = .*$', f'transcripts = ["{tmp}/no-such-root", "{tmp}/transcripts"]', toml); assert n == 1
        toml, n = re.subn(r"(?m)^require_marks = true", "require_marks = false", toml); assert n == 1   # these suites' writes replace next wholesale; the checklist has its own suite
        return toml
    tmp, T = _boot(prefix, ("store/a", "fleet/a", *(("state/anchor-hub",) if hub else ()), "state/site", "brain/projects", "transcripts/-home-x"), tweak)
    NAMES = ("home-front", "team-back", "home-stew")
    U = {n: f"00000000-0000-4000-8000-00000000000{i}" for i, n in enumerate(NAMES, 1)}
    now0 = time.time(); H = 3600.0
    (T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "testbox", "claude": "1.0.0"}))
    (T / "fleet/a/sessions.json").write_text(json.dumps({u: {"name": n, "machine": "a", "seen": now0} for n, u in U.items()}))
    (T / "store/projects.json").write_text(json.dumps({"pages": {"projects/alpha": {"title": "Alpha", "name": "Alpha", "org": "home", "tags": [], "type": "project", "session": "home-stew", "status": "active",
                                                                                    "board": [], "board_open": 0, "agents": {"home-front": "the front", "team-back": "the back"}, "back_agents": {"team-back": "the back"}}}}))
    import _stored_roles
    _stored_roles.backfill(T / "store")
    (T / "brain/projects/alpha.md").write_text("---\ntitle: Alpha\ndisplay-name: home-stew\nagents:\n  home-front: the front\n  background:\n    team-back: the back\n---\n\n# Alpha\n")
    (T / "store/next-id").write_text("900"); (T / "store/anchors.json").write_text("{}")
    (T / "state/waiting.json").write_text(json.dumps({"baseline": now0 - 100 * 86400, "seen": {}, "reported": []}))
    return tmp, T, U, now0, H


def _alpha_kit(T, U, now0, H, DESC):
    """The helpers of the alpha parts over their store: item (an open item of the front agent), rd, raw, count, the check recorder, and refused / refused_nw / refused_nc / passes
    (a call that must be refused with the words given, with nothing written or created, or must pass)."""
    def item(i, status="open", desc=None, **meta):
        (T / f"store/a/{i}.json").write_text(json.dumps({"id": str(i), "subject": f"[home] settings layout {i}", "description": desc or DESC, "status": status, "updated": now0 - 3 * H,
                                                          "state_updated": now0 - 3 * H, "confirmed": now0 - 3 * H,
                                                          "metadata": {"owner": U["home-front"], "project": "projects/alpha", "next": "Oliver: answer the ask", **meta}}))
    def rd(i): return json.loads((T / f"store/a/{i}.json").read_text())
    raw = lambda i: (T / f"store/a/{i}.json").read_text()
    def count(): return len(list((T / "store/a").glob("*.json")))
    ran, fails, check = _checker(900)
    def err(f):
        try: return "", f()
        except Exception as e: return str(e), None
    def refused(name, f, *want):
        e, out = err(f); check(name, bool(e) and all(w in e for w in want), e or out)
        return e
    def refused_nw(name, i, f, *want):
        was = raw(i); e = refused(name, f, *want); check(name + " (nothing written)", raw(i) == was, None); return e
    def refused_nc(name, f, *want):
        n = count(); e = refused(name, f, *want); check(name + " (nothing created)", count() == n, None); return e
    def passes(name, f):
        e, out = err(f); check(name, not e, e); return out
    return item, rd, raw, count, ran, fails, check, err, refused, refused_nw, refused_nc, passes


# ================================================================ part lettered_alternatives
def part_lettered_alternatives():
    import os, re, sys, pathlib, logging, json
    tmp, T, NAMES, U = _kiwi("letteredalt-")
    ran, fails, check = _checker(600)

    from stackshot.projects import pages as p
    p.cmd_registry(quiet=True)
    from stackshot.web import server
    from fastmcp.exceptions import ToolError
    from stackshot.web import publish as _web_publish
    from stackshot.web.tools import anchors as _wt_anchors
    from stackshot.web.tools import route as _wt_route
    from stackshot.web.tools import create as _wt_create
    from stackshot.web.tools import text as _wt_text
    from stackshot.web.tools import update as _wt_update
    _web_publish._publish = _wt_anchors._publish = _wt_route._publish = lambda: None
    DESC = "- Goal: The side panel's left line\n- It lives in the board's stylesheet\n- Done when the line is picked"
    ASKB = lambda decide, rec="yes": f"Decide: {decide} · Recommend: {rec} · Stakes: the panel looks different · By: no date"
    LABELS = [{"label": "Full height", "line": "Full height, as now.", "recommended": True}, {"label": "Below cards", "line": "Starts below the cards.", "recommended": False}]
    def items():
        return sorted(p_.stem for d in (T / "store").iterdir() if d.is_dir() for p_ in d.glob("*.json") if p_.stem.isdigit() and p_.stem != "1")
    def create(**kw):
        a = dict(subject="[home] Pick the side panel line", description=DESC, project="projects/kiwi", sender="home-kiwi-engineer", then="home-kiwi-engineer", needs=["decision"], ask=ASKB("whether to ship"))
        a.update(kw)
        try: return _wt_create.stackshot_create(**a), ""
        except ToolError as e: return "", str(e)
    def gid_of(out):
        m = re.search(r"\b[a-z]\d+\b", out); assert m, out
        return m.group(0)
    def stored(gid): return json.loads((T / "store" / gid[0] / f"{gid[1:]}.json").read_text())
    def update(gid, **kw):
        try: return _wt_update.stackshot_update(item_id=gid, sender="home-kiwi-engineer", **kw), ""
        except ToolError as e: return "", str(e)
    def says_options(e): return e.startswith("Refused: this needs=decision item names alternatives (") and "lists no options" in e and "Put each alternative in as one option" in e and '"recommended": true' in e and "Yes / No" in e

    EXACT = "which way the side panel's left line runs, A (full height, as now) or B (starts below the cards)"
    REFUSED = {"the exact shape (A (…) or B (…) after a which-way question)": ASKB(EXACT), "vendor A or B": ASKB("vendor A or B"), "A or B for the build": ASKB("A or B for the build"),
               "B or C": ASKB("pick B or C", "B"), "A / B": ASKB("A / B for the header"), "A vs B": ASKB("A vs B for the header"), "the colon form": ASKB("A: a wider column, or B: a narrower one"),
               "a pair in the middle of a chain (D or A or B)": ASKB("D or A or B for the header"), "a pair at the end of a chain (C or B or D)": ASKB("C or B or D for the header", "B"),
               "a nested parenthesis": ASKB("which way: A (full height (as now)) or B (below the cards)")}
    ACCEPTED = {"a plain yes/no question": "Decide: ship it? · Recommend: yes · Stakes: a day · By: no date", "whether to": ASKB("whether to take vendor A"), "one letter alone": ASKB("whether plan A goes ahead"),
                "lowercase a or b": ASKB("a or b"), "the article": ASKB("a new column or the old one"), "an or between unlabeled words": ASKB("merge now or later"),
                "letters out of order": ASKB("B or A"), "A/B test": ASKB("ship the A/B test", "yes"), "a code, not a pair": ASKB("Q3 or B2 as the target date"), "a pair of words": ASKB("keep Alpha or Beta"),
                "quoted words (TODO or FIXME)": ASKB('treat "TODO" or "FIXME" comments as failures?', "yes"), "quoted words (yes or no)": ASKB('accept "yes" or "no" in the form field?', "yes"),
                "curly-quoted words": ASKB("keep “Alpha” or “Beta” as the name"), "a chain with no pair in order (D or C or B)": ASKB("D or C or B")}

    # ---- 1. create: refused without options, nothing written
    for name, a_ in REFUSED.items():
        before = items(); out, e = create(ask=a_)
        check(f"create refused: {name}", says_options(e) and items() == before, e or out)
    out, e = create(ask=ASKB(EXACT))
    check("…the exact shape's refusal quotes the pair it found and gives the option form", "“A (full height, as now) or B”" in e and "options=[" in e and "exactly one recommended" in e, e)
    # ---- 2. create: accepted with options, and the plain asks without
    for name, a_ in REFUSED.items():
        out, e = create(ask=a_, options=LABELS)
        check(f"create accepted with options: {name}", "created" in out and not e, e or out)
    for name, a_ in ACCEPTED.items():
        out, e = create(ask=a_)
        check(f"create accepted without options: {name}", "created" in out and not e, e or out)
    out, e = create(needs=[], ask=None, next="home-kiwi-engineer: carry on", description="- Goal: A or B\n- It lives here\n- Done when picked")
    check("create accepted: an item that needs no decision with A or B in its text", "created" in out and not e, e or out)
    # ---- 3. update
    g = gid_of(create(ask=ASKB("whether to ship"))[0]); ask0 = stored(g)["metadata"]["ask"]
    out, e = update(g, ask=ASKB(EXACT))
    check("update refused: the exact shape, no options; the ask is unchanged", says_options(e) and stored(g)["metadata"]["ask"] == ask0, e or out)
    out, e = update(g, ask=ASKB(EXACT), options=LABELS)
    check("update accepted: the same ask with options in the same call", not e and stored(g)["metadata"]["ask"] == ASKB(EXACT) and len(stored(g)["metadata"]["options"]) == 2, e or out)
    out, e = update(g, options="none")
    check("update refused: clearing the options while the ask names the pair", says_options(e) and len(stored(g)["metadata"]["options"]) == 2, e or out)
    out, e = update(g, ask=ASKB("whether to ship it"), options="none")
    check("update accepted: a yes/no ask with the options cleared", not e and "options" not in stored(g)["metadata"], e or out)
    # ---- 4. the text the tools teach names the new shape
    check("the text of options in the ask names labeled choices", "labeled choices in the Decide part" in _wt_text._ITEM_FORM, _wt_text._ITEM_FORM[-300:])
    return ran, fails



# ================================================================ part option_label_letter
def part_option_label_letter():
    import json, os, re, sys, pathlib, logging
    tmp, T = _boot("optletter-", ("store/a", "fleet/a", "state/s1", "brain/projects", "brain/infra", "secrets"))
    (T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "testbox", "claude": "1.0.0"}))
    (T / "fleet/a/sessions.json").write_text("{}")
    (T / "store/next-id").write_text("10"); (T / "store/anchors.json").write_text("{}")
    ran, fails, check = _checker(500)

    from stackshot.projects import pages as p
    p.cmd_registry(quiet=True)
    from stackshot.web import server  # noqa: F401  (wires the write hooks the gate reads)
    from stackshot.service import wait_gates as _wg
    from stackshot.model import option_labels as _ol
    from stackshot.model import decision_gates as _dg
    from fastmcp.exceptions import ToolError


    def opts(label, rec_label="Keep"):
        """Two options, the first with the label under test (recommended), the second an ordinary one."""
        return [{"label": label, "line": "Take the first way and go on.", "recommended": True}, {"label": rec_label, "line": "Take the second way and wait.", "recommended": False}]


    def gate(label):
        """"" when the label passes the options gate, else the refusal text."""
        try:
            _wg._gate_options(opts(label)); return ""
        except ToolError as e:
            return str(e)


    REFUSED = {
        "separator": ["A: one-line strip", "B: full panel", "c: x", "A) strip", "B) full panel", "A. strip", "B. Full panel", "A - strip", "B - full panel", "A — strip", "B—full panel", "A - ", "C: ", "A : strip", "A – strip", "I: ship", "A- strip", "A.", "Design B.", "Version A.", "b."],
        "the board's own middle dot, articles included": ["A · Beta", "B · Full panel", "I · x", "a · x", "b·x", "A ·", "A· x"],
        "parentheses": ["(A) strip", "(b) full panel", "(C)"],
        "bare letter": ["A", "B", "I", "a", "z"],
        "a Hangul list syllable then ) . or :": ["\uac00) x", "\ub098. x", "\ub2e4: x", "\uac00 ) x", "(\uac00) x", "(\ub098)", "\ub2e4 - x", "\ub2e4 \u00b7 x"],
        "prefix": ["Option A", "Option C: strip", "option b", "Option B full panel", "Choice B", "choice c: x", "Choice A strip", "Design A", "Design B full panel", "Mockup C", "Mockup b: x", "Mockup B - full", "Option (A)", "Design I think", "Option A) x"],
        "the other designating words": ["Variant B", "Variant B: full panel", "variant c", "Alt B", "Alt C full", "Alternative B", "Version B", "Layout C", "Style B", "Style b: x", "Plan B: x", "Plan B) x", "plan c - x", "Plan A. x", "Plan A · x"],
        "a prefix, then any white space": ["Option B\tfull", "Option B\u00a0full", "Option B\u3000full", "Option\tC", "Option\u00a0C", "Design\u00a0A strip", "Mockup\u3000B", "Variant\tB", "Option  B full"],
    }
    ACCEPTED = {
        "the articles A and I with a word": ["A one-line strip", "A full panel", "I think so", "I will wait", "A new way"],
        "a letter then a plain word, no separator (an article, an initial, a name)": ["a strip", "b full panel", "c level", "B full panel", "C level", "X marks the spot", "D plan", "X Corp", "K Pop", "E Ink", "V plan", "B Smith"],
        "a letter then a Hangul word, spaced or not, judged alike": ["C\ubc29\uc2dd", "C \ubc29\uc2dd", "X \ud50c\ub79c", "A \ubc29\uc2dd", "A\uc0ac", "B\uc548"],
        "a single Hangul syllable alone, or before a word": ["\uac00", "\ub098 \uc548", "\ub2e4\uc74c"],
        "a Hangul word of one syllable that is no list syllable (yes, no), then a separator": ["\uc608: \uc9c4\ud589", "\uc608 - \uc9c4\ud589", "\ub124. \uc88b\uc544\uc694", "\uc608) \uc9c4\ud589", "(\uc608) \uc9c4\ud589", "\uc608", "\uc548: \ub300\uae30"],
        "a letter in parentheses with no space after it": ["(a)x", "(S)ave", "(B)eta", "Option (A)x", "Design (b)y", "(\uac00)x"],
        "lower-case article after a prefix": ["Design a strip", "Mockup a one-line strip", "Option a la carte", "Choice a or b"],
        "the designating words used as words, and a plan named by letter": ["Plan B", "Plan B full panel", "plan a la carte", "Alt Rock", "Style Guide", "Layout Tool", "Version 2", "Alternative energy", "Variant"],
        "a hyphen or dot that is part of a word": ["X-ray", "A-frame", "B-tree plan", "T-shirt", "K-12", "U.S. plan", "A.I. tools", "E-mail", "B2B", "A–Z index", "A -x"],
        "an ordinary label": ["Approve", "Decline", "Cut", "One-line strip", "Full panel", "Option", "Optional B", "Optionally C d", "Design", "Choice: A", "Option: C", "Park until Monday", "Bigger panel", "Alpha"],
    }

    # ---- 1. refused, per rule
    for rule, labels in REFUSED.items():
        for lab in labels:
            e = gate(lab)
            check(f"refused ({rule}): {lab!r}", e.startswith("Refused: option 1 ") and "opens with a lone letter" in e, e)

    # the fourteen syllables Korean lists run in, each as a marker with each of the endings
    LIST_SYLLABLES = "\uac00\ub098\ub2e4\ub77c\ub9c8\ubc14\uc0ac\uc544\uc790\ucc28\uce74\ud0c0\ud30c\ud558"
    check("the Hangul list syllables are the fourteen of the consonant order", len(LIST_SYLLABLES) == 14 and len(set(LIST_SYLLABLES)) == 14, LIST_SYLLABLES)
    for ch in LIST_SYLLABLES:
        for form in ("{c})", "{c}. x", "{c}: x", "({c}) x", "{c} - x"):
            lab = form.format(c=ch); e = gate(lab)
            check(f"refused (a Hangul list syllable, {lab!r})", e.startswith("Refused: option 1 ") and "opens with a lone letter" in e, e)
    # any other syllable (yes, no, and others across the block) is a word, whatever follows it
    for ch in "\uc608\ub124\uc751\uc548\ub0b4\ub2f5\ud574\uac01\ud7a3\ub2eb":
        check(f"accepted (a Hangul syllable that is no list syllable, {ch!r}: and ) and . then a word)", all(gate(f"{ch}{s} x") == "" for s in (":", ")", ".")), [gate(f"{ch}{s} x") for s in (":", ")", ".")])

    # ---- 2. accepted, per rule
    for rule, labels in ACCEPTED.items():
        for lab in labels:
            e = gate(lab)
            check(f"accepted ({rule}): {lab!r}", e == "", e)
            check(f"accepted ({rule}): {lab!r} is stored as given", _wg._gate_options(opts(lab)) == [{"label": lab, "line": "Take the first way and go on.", "recommended": True}, {"label": "Keep", "line": "Take the second way and wait.", "recommended": False}], lab)

    # ---- 3. the refusal says why, in plain words, and what to do instead
    e = gate("B: full panel")
    check("the refusal names the option, its label and the opening it objected to", "option 1 (B: full panel)" in e and "(B:)" in e, e)
    check("…says the board letters the options itself", "The board letters the options itself" in e, e)
    check("…says to name a mockup's designs by name and use the same words in the mockup and the options", "Name each design of a mockup by name" in e and "same words in the mockup and in the options" in e, e)
    check("…carries an example of the fix", 'label="One-line strip"' in e, e)
    check("…says the letters follow the order of the list the session gives, and never tells it to put the recommended option first",
          "(A, B, C by place in the list you give)" in e and "recommended one first" not in e and "reorder" not in e, e)
    e2 = None
    try:
        _wg._gate_options([{"label": "Keep", "line": "x", "recommended": True}, {"label": "Option C", "line": "y", "recommended": False}])
    except ToolError as ex:
        e2 = str(ex)
    check("…and names the place of a later option (option 2)", e2 is not None and e2.startswith("Refused: option 2 (Option C)"), e2)
    check("a refused label is refused whatever the case or the surrounding spaces", gate("  b: x  ") != "" and gate("OPTION B") != "" and gate("\tB: full") != "")

    # ---- 4. the other label checks keep their order and text
    check("a label with a link is still refused by the link check", "carries a link" in gate("Keep [x](http://a.b)"), gate("Keep [x](http://a.b)"))
    check("a too-long ordinary label is still refused by the length check", "is longer than" in gate("Keep " + "x" * 60), gate("Keep " + "x" * 60))
    try:
        _wg._gate_options([{"label": "Keep", "line": "x", "recommended": True}, {"label": "keep", "line": "y", "recommended": False}]); dup = ""
    except ToolError as ex:
        dup = str(ex)
    check("…the same label twice: the same-label refusal", "two options are labelled" in dup, dup)

    # ---- 5. an accepted label still matches the ask's Recommend part
    ASK = "Decide: which strip to build · Recommend: A one-line strip · Stakes: the page layout waits either way · By: no date"
    stored = _wg._gate_options([{"label": "A one-line strip", "line": "Draw a single line above the cards.", "recommended": True}, {"label": "Full panel", "line": "Draw a panel under the title.", "recommended": False}])
    meta = {"ask": ASK, "options": stored}
    check("Recommend names the recommended label exactly: no note from the write path", _dg._options_note(meta) == "", _dg._options_note(meta))
    check("…and a Recommend that names the other option speaks (the match is live, not skipped)", _dg._options_note({"ask": ASK.replace("Recommend: A one-line strip", "Recommend: Full panel"), "options": stored}) != "", _dg._options_note({"ask": ASK.replace("Recommend: A one-line strip", "Recommend: Full panel"), "options": stored}))

    # ---- 6. the tool text teaches the rule
    from stackshot.web.tools import text as _wt_text
    OPT_TEXT = _wt_text._T.param("OPTIONS")
    check("the option parameter's text says a label never opens with a lone letter, that the board letters the options, and, with a mockup linked, that options are drawn by name in the order given",
          "never opens with a lone letter" in OPT_TEXT and "the board letters options itself" in OPT_TEXT and "with a mockup linked" in OPT_TEXT and "in the order given" in OPT_TEXT and "name them as the mockup does" in OPT_TEXT, OPT_TEXT[-260:])

    # ---- 7. the helper itself
    check("lone_letter_lead returns the opening it found, stripped", _ol.lone_letter_lead("B: full panel") == "B:" and _ol.lone_letter_lead("Option C") == "Option C" and _ol.lone_letter_lead("Approve") == "", (_ol.lone_letter_lead("B: full panel"), _ol.lone_letter_lead("Option C")))
    check("…and an empty or missing label has none", _ol.lone_letter_lead("") == "" and _ol.lone_letter_lead(None) == "")

    # ---- 8. a label shaped like the board's own lettering on a list of three: the card for "A · Beta" would be read as place A, whose label is Beta
    def gate_list(*labels):
        """"" when a list of these labels (the first recommended) passes the options gate, else the refusal text."""
        try:
            _wg._gate_options([{"label": lab, "line": f"Take way {i}.", "recommended": i == 0} for i, lab in enumerate(labels)]); return ""
        except ToolError as e:
            return str(e)


    for lab in ("A · Beta", "I · Beta", "a · Beta", "B · Beta"):
        e = gate_list("Beta", lab, "Gamma")
        check(f"three options Beta, {lab!r}, Gamma: the second is refused, naming its place", e.startswith(f"Refused: option 2 ({lab}) opens with a lone letter"), e)
    check("…the same three options without the lettered shape pass", gate_list("Beta", "Alpha", "Gamma") == "", gate_list("Beta", "Alpha", "Gamma"))

    # ---- 9. the cold call's rubric tells the model its labels carry no letter, since its options go through the same gate
    from stackshot.model import cold_call as _cc
    check("the cold call's rubric says a label is a name with no letter in front", "A label is a name with no letter in front" in _cc.RUBRIC, _cc.RUBRIC[-300:])
    check("the cold call's rubric teaches the same By as the create tool: a real date from outside, never a buffer, else `By: no date`", "never a buffer you made up; with none, write" in _cc.RUBRIC and "By: no date" in _cc.RUBRIC and "<a date or" not in _cc.RUBRIC, _cc.RUBRIC[-900:])
    check("the cold call's rubric says an option says what happens, leaves the owner unnamed as its subject and names an account by its service and sign-in", "An option says what happens" in _cc.RUBRIC and "service and sign-in" in _cc.RUBRIC, _cc.RUBRIC[-900:])
    check("…and the stall call, which never asks, is unchanged","A label is a name" not in _cc.STALL_RUBRIC)
    return ran, fails



# ================================================================ part decision_stance
def part_decision_stance():
    import json, os, re, sys, pathlib, time, logging, datetime as dt
    tmp, T, U, now0, H = _alpha(prefix="stance-")
    DESC = "- Which layout the settings page gets\n- Done when the layout is picked"
    tail = " · Stakes: low · By: Fri"
    YN = "Decide: whether to ship the new layout · Recommend: yes" + tail            # a yes/no frame
    OPEN = lambda decide, rec="Alpha": f"Decide: {decide} · Recommend: {rec}{tail}"
    A = {"label": "Alpha", "line": "The wide layout.", "recommended": True}; B = {"label": "Beta", "line": "The narrow layout.", "recommended": False}
    OPTS = [A, B]
    WORDS = ("what", "which", "how", "who", "whom", "whose", "when", "where", "why")
    PHRASES = {"what": "what to ship", "which": "which layout to ship", "how": "how the layout is shipped", "who": "who ships the layout", "whom": "whom to ask about the layout",
               "whose": "whose layout ships", "when": "when to ship the layout", "where": "where the layout ships", "why": "why the layout ships"}
    assert set(PHRASES) == set(WORDS)


    item, rd, raw, count, ran, fails, check, err, refused, refused_nw, refused_nc, passes = _alpha_kit(T, U, now0, H, DESC)
    from stackshot.web import server; from stackshot.web.tools import anchors as _wt_anchors; from stackshot.web.tools import route as _wt_route; from stackshot.waits import watchers as wk
    from stackshot.service import update as _update_svc
    from stackshot.web import publish as _web_publish
    from stackshot.web import page_debts as _web_page_debts
    from stackshot.model import decision_gates as _dg
    from stackshot.service import watching as watching_svc
    from stackshot.web.tools import create as _wt_create
    from stackshot.service import telling
    from stackshot.service import writes
    _web_publish._publish = _wt_anchors._publish = _wt_route._publish = lambda: None
    _web_page_debts._owing_note = lambda debtor: ""
    telling.tell_woken = lambda *a, **k: None
    upd = lambda i, sender="home-front", **kw: _update_svc._update(f"a{i}", sender=sender, **kw)
    mk = lambda **kw: _wt_create._create(**{"subject": "[home] pick the settings layout", "description": DESC, "project": "projects/alpha", "owner": "home-front",
                                        "next": "Oliver: answer the ask", "needs": ["decision"], "ask": YN, **kw})

    tail = " · Stakes: low · By: Fri"
    ASK = lambda decide, rec: f"Decide: {decide} · Recommend: {rec}{tail}"
    GUEST = "the guest and the topic for Friday"                       # a noun phrase: no English question word, so the open-question gate does not read it
    GREEK_Q = "ποιος θα συμμετάσχει και ποιο θέμα"                      # "who joins and which topic", in a language the English question words do not cover
    GREEK_YES, GREEK_NO = "ναι", "όχι"                                  # stand-in yes and no words of another language
    E = {"label": "Elena on pricing", "line": "Elena joins and speaks on pricing.", "recommended": True}; N = {"label": "Nikos on safety", "line": "Nikos joins and speaks on safety.", "recommended": False}
    OPTS = [E, N]
    STANCE = ("Refused", "lists no options", "Recommend part", "is not a yes or a no", "Yes / No", "options=[", "exactly one recommended", "Decide: whether to", "Recommend part of yes or no", "cached tool list", "call mcp__stackshot__update if you have it")
    from stackshot.core import config as _cfg
    def kw_set(words=(), particles=()):
        sec = _cfg.CFG.setdefault("keywords", {}).setdefault("ask_options", {}); sec["yes_no_words"] = list(words); sec["particles"] = list(particles)
    def kw_off(): _cfg.CFG.get("keywords", {}).pop("ask_options", None)
    kw_off()
    stored = lambda out: bool(re.match(r"created \w\d+", out or ""))

    try:
        # ================================================================ 1. a create: no options and a Recommend that is no yes or no is refused
        e = refused_nc("1 create: a noun-phrase Decide with a Recommend naming a person and a topic and no options is refused", lambda: mk(ask=ASK(GUEST, "Elena, on pricing")), *STANCE, "Elena, on pricing")
        check("1 create: the refusal quotes the Recommend part, says the page would draw only Yes / No, then gives the options form, then the yes/no way out",
              e.startswith("Refused: this ask lists no options and its Recommend part (“Elena, on pricing”) is not a yes or a no.") and e.index("Yes / No") < e.index("options=[") < e.index("Decide: whether to"), e)
        check("1 create: …and tells the agent to name the recommended option's label in the Recommend part", "name the recommended option's label in the ask's Recommend part" in e, e)
        refused_nc("1 create: a Decide in another language (Greek) with a Recommend naming a person and a topic is refused", lambda: mk(ask=ASK(GREEK_Q, "η Ελένη και το θέμα των τιμών")), *STANCE)
        refused_nc("1 create: a yes/no Decide with a Recommend that is a date is refused", lambda: mk(ask=ASK("whether the guest joins", "Friday at ten")), *STANCE)
        refused_nc("1 create: a Recommend that names a topic only is refused", lambda: mk(ask=ASK(GUEST, "pricing")), *STANCE)
        for rec in ("Yesterday", "Nothing yet", "Notion", "Go with Elena", "Hold the 12th", "Go to Berlin", "Ship it", "none, your call"):
            refused_nc(f"1 create: a Recommend of “{rec}” is no yes or no", lambda rec=rec: mk(ask=ASK("whether to ship the new layout", rec)), *STANCE[:4])
        e = refused_nc("1 create: options=\"none\" and an empty list are none", lambda: mk(ask=ASK(GUEST, "Elena"), options="none"), *STANCE[:4])
        refused_nc("1 create: …an empty options list too", lambda: mk(ask=ASK(GUEST, "Elena"), options=[]), *STANCE[:4])
        e = refused_nc("1 create: an English question word keeps its own refusal, which comes first", lambda: mk(ask=ASK("which guest joins on Friday", "Elena")), "Refused", "its Decide part is an open question")
        check("1 create: …and that refusal is not the Recommend one", "is not a yes or a no" not in e, e)

        # ================================================================ 2. a create: what is accepted
        for rec in ("yes", "No", "Yes, ship it", "NO - not this week", "Yes.", "Approve", "approved, go", "Decline", "Go ahead", "go ahead and ship", "Go.", "Hold - wait a week", "Hold", "Yep", "okay", "No-go",
                    '"yes"', "“No”, not now", "(yes)", "**Yes**", "Reject it"):
            out = passes(f"2 create: a Recommend of “{rec}” is a yes or a no and passes with no options", lambda rec=rec: mk(ask=ASK(GUEST, rec)))
            check(f"2 create: …“{rec}” is stored", stored(out), out)
        out = passes("2 create: a yes/no Decide in Greek with a Recommend of yes passes", lambda: mk(ask=ASK(GREEK_Q, "yes")))
        check("2 create: …it is stored", stored(out), out)
        out = passes("2 create: options listed: the Recommend names a person and a topic, and it passes (it names the recommended label)", lambda: mk(ask=ASK(GUEST, "Elena on pricing"), options=OPTS))
        check("2 create: …stored, and no note (the label is named)", stored(out) and "(note:" not in (out or ""), out)
        out = passes("2 create: options listed with a Recommend that is no stance and names no label is the note's business (never a refusal here)", lambda: mk(ask=ASK(GUEST, "Elena"), options=OPTS))
        check("2 create: …stored with the note", stored(out) and "(note: the ask's Recommend part does not name the recommended option" in (out or ""), out)
        passes("2 create: an item that is no decision is not read", lambda: _wt_create._create(subject="[home] build the guest list", description=DESC, project="projects/alpha", owner="home-front",
                                                                                              next="team-back: build it", needs=["team-back"], ask=ASK(GUEST, "Elena")))

        # ================================================================ 3. the words come from configuration
        refused_nc("3 config: with nothing configured a Greek yes is no yes or no (only the English words ship)", lambda: mk(ask=ASK(GUEST, GREEK_YES + ", προχωράμε")), *STANCE[:4])
        kw_set(words=[GREEK_YES, GREEK_NO])
        out = passes("3 config: the configured Greek yes passes", lambda: mk(ask=ASK(GUEST, GREEK_YES + ", προχωράμε")))
        check("3 config: …stored", stored(out), out)
        passes("3 config: …the configured Greek no, in capitals with a mark, passes", lambda: mk(ask=ASK(GUEST, GREEK_NO.upper() + "! όχι τώρα")))
        passes("3 config: …the English words still pass beside them", lambda: mk(ask=ASK(GUEST, "Yes")))
        refused_nc("3 config: …a Greek name is still refused", lambda: mk(ask=ASK(GREEK_Q, "η Ελένη")), *STANCE[:4])
        refused_nc("3 config: …and a word that only starts with a configured one is refused", lambda: mk(ask=ASK(GUEST, GREEK_YES + "φ")), *STANCE[:4])
        kw_set(words=["vey"], particles=["zz"])
        passes("3 config: a `particles` suffix may follow a configured word", lambda: mk(ask=ASK(GUEST, "veyzz, do it")))
        refused_nc("3 config: …a suffix that is not one is no yes", lambda: mk(ask=ASK(GUEST, "veyq")), *STANCE[:4])
        kw_off()
        refused_nc("3 config: with the words removed again (a live reload) the same Recommend is refused", lambda: mk(ask=ASK(GUEST, "vey")), *STANCE[:4])

        # ================================================================ 4. an update
        item(1, needs=["decision"], ask=ASK("whether the guest joins", "yes"), mover="Oliver", then="team-back")
        refused_nw("4 update: a changed ask whose Recommend names a person, with no options listed, is refused", 1, lambda: upd(1, ask=ASK(GUEST, "Elena, on pricing")), *STANCE)
        refused_nw("4 update: …in Greek too", 1, lambda: upd(1, ask=ASK(GREEK_Q, "η Ελένη και το θέμα των τιμών")), *STANCE[:4])
        upd(1, ask=ASK(GUEST, "Elena on pricing"), options=OPTS)
        check("4 update: the same ask with its options in the same call is accepted", rd(1)["metadata"]["options"] == OPTS and rd(1)["metadata"]["ask"] == ASK(GUEST, "Elena on pricing"), rd(1)["metadata"])
        refused_nw("4 update: options=\"none\" under that ask is refused (the Recommend would be left to a Yes / No)", 1, lambda: upd(1, options="none"), *STANCE[:4])
        refused_nw("4 update: …so is clear_options=true", 1, lambda: upd(1, clear_options=True), *STANCE[:4])
        upd(1, ask=ASK("whether the guest joins", "no"), options="none")
        check("4 update: options=\"none\" with a yes/no ask in the same call is accepted", "options" not in rd(1)["metadata"] and rd(1)["metadata"]["ask"] == ASK("whether the guest joins", "no"), rd(1)["metadata"])
        item(3, needs=["team-back"], ask=ASK(GUEST, "Elena, on pricing"), next="team-back: build it", mover="team-back")
        refused_nw("4 update: a move to needs=decision with a Recommend that is no yes or no and no options is refused", 3, lambda: upd(3, needs=["decision"], mover="Oliver", then="team-back"), *STANCE[:4])
        upd(3, needs=["decision"], options=OPTS, mover="Oliver", then="team-back")
        check("4 update: …accepted with the options in the same call", rd(3)["metadata"]["needs"] == ["decision"] and rd(3)["metadata"]["options"] == OPTS, rd(3)["metadata"])
        # an item already stored this way is not refused for an unrelated write, nor is its close
        item(5, needs=["decision"], ask=ASK(GUEST, "Elena, on pricing"), mover="Oliver", then="team-back", state="your-call")
        was = rd(5)["metadata"]["ask"]
        upd(5, priority="p3")
        check("4 update: a priority on an item stored with such an ask is not refused", rd(5)["metadata"]["priority"] == "p3" and rd(5)["metadata"]["ask"] == was, rd(5)["metadata"])
        upd(5, description="- Who joins on Friday and on what topic, said again\n- Done when it is picked")
        check("4 update: …nor a description", "said again" in rd(5)["description"], rd(5)["description"])
        upd(5, next="Oliver: answer the ask on the item")
        check("4 update: …nor a next", rd(5)["metadata"]["next"].startswith("Oliver: answer"), rd(5)["metadata"].get("next"))
        upd(5, needs=["decision"])
        check("4 update: …nor the same needs sent again", rd(5)["metadata"]["needs"] == ["decision"], rd(5)["metadata"])
        passes("4 update: …nor a close", lambda: upd(5, status="completed", outcome="done", reason="Elena joins on pricing, said in a call", outcome_text="- Elena joins on pricing"))
        item(6, needs=["team-back"], ask=ASK(GUEST, "Elena"), next="team-back: build it", mover="team-back")
        passes("4 update: an item that is no decision may carry such an ask", lambda: upd(6, priority="p2"))

        # ================================================================ 5. the asks the server writes itself and the question route
        ev = {"wait_event": "countersigned NDA"}
        for what, ask, opts in (("the relay question", wk.relay_ask(ev), wk.options()), ("the drop question", wk.drop_ask(ev), wk.options())):
            m = {"needs": ["decision"], "ask": ask, "options": opts, "watch": {"asked": "relay" if "relay" in what else "dropit"}}
            passes(f"5 watcher: {what} passes the Recommend gate", lambda m=m: _dg._gate_recommend_stance(m))
            m2 = {**m, "options": None}
            passes(f"5 watcher: {what} without its options is still the watcher's own and passes", lambda m2=m2: _dg._gate_recommend_stance(m2))
        ask, opts = watching_svc.watch_ask("a1", {}, "its wait ended")
        passes("5 post-wake: the question the server builds (two options) passes", lambda: _dg._gate_recommend_stance({"needs": ["decision"], "ask": ask, "options": opts}))
        writes.QUESTION.on = True
        try:
            out = passes("5 question route: a script's question with a Recommend that is no yes or no still files an item", lambda: mk(ask=ASK(GUEST, "none, your call")))
        finally:
            writes.QUESTION.on = False
        check("5 question route: …it is stored", stored(out), out)
        refused_nc("5 question route: …while the same ask through the create tool is refused", lambda: mk(ask=ASK(GUEST, "none, your call")), *STANCE[:4])

        # ================================================================ 6. the reading functions
        from stackshot.model import ask_read as ar
        check("6 recommend_stance: English words open it; a word that only starts with one does not",
              all(ar.recommend_stance(x) for x in ("yes", "No.", "Approve it", "go ahead")) and not any(ar.recommend_stance(x) for x in ("Yesterday", "Nothing", "Go with Elena", "Elena", "")), "")
        check("6 recommend_not_stance: the Recommend text when there are no options and it is no stance; \"\" with options, with a stance, with no ask in form",
              ar.recommend_not_stance({"ask": ASK(GUEST, "Elena")}) == "Elena" and ar.recommend_not_stance({"ask": ASK(GUEST, "Elena"), "options": OPTS}) == ""
              and ar.recommend_not_stance({"ask": ASK(GUEST, "yes")}) == "" and ar.recommend_not_stance({"ask": "which guest? Elena"}) == "" and ar.recommend_not_stance({}) == "", "")

        # ================================================================ 7. the tool text
        snap = json.loads(pathlib.Path(STACK, "tests/tool_text.snapshot.json").read_text(encoding="utf-8"))["tools"]
        for tool in ("create", "update"):
            d = snap[tool]["description"]
            check(f"7 text: {tool} says a decision with no options whose Recommend is no yes or no is refused, and the two ways out",
                  "whose Recommend part is not a yes or a no" in d and "put the choices as options, or make it a yes/no question with a Recommend of yes or no" in d, d[:200])
    finally:
        kw_off()
    return ran, fails



# ================================================================ part open_question_ask
def part_open_question_ask():
    import json, os, re, sys, pathlib, time, logging, datetime as dt
    tmp, T, U, now0, H = _alpha(hub=True, prefix="openq-")
    DESC = "- Which layout the settings page gets\n- Done when the layout is picked"
    tail = " · Stakes: low · By: Fri"
    YN = "Decide: whether to ship the new layout · Recommend: yes" + tail            # a yes/no frame
    OPEN = lambda decide, rec="Alpha": f"Decide: {decide} · Recommend: {rec}{tail}"
    A = {"label": "Alpha", "line": "The wide layout.", "recommended": True}; B = {"label": "Beta", "line": "The narrow layout.", "recommended": False}
    OPTS = [A, B]
    WORDS = ("what", "which", "how", "who", "whom", "whose", "when", "where", "why")
    PHRASES = {"what": "what to ship", "which": "which layout to ship", "how": "how the layout is shipped", "who": "who ships the layout", "whom": "whom to ask about the layout",
               "whose": "whose layout ships", "when": "when to ship the layout", "where": "where the layout ships", "why": "why the layout ships"}
    assert set(PHRASES) == set(WORDS)


    item, rd, raw, count, ran, fails, check, err, refused, refused_nw, refused_nc, passes = _alpha_kit(T, U, now0, H, DESC)
    from stackshot.web import server; from stackshot.web.tools import anchors as _wt_anchors; from stackshot.web.tools import route as _wt_route; from stackshot.web import home; from stackshot.waits import watchers as wk
    from stackshot.service import update as _update_svc
    from stackshot.waits import handoff as _ho
    from stackshot.web import publish as _web_publish
    from stackshot.web import page_debts as _web_page_debts
    from stackshot.model import decision_gates as _dg
    from stackshot.service import watching as watching_svc
    from stackshot.web.tools import create as _wt_create
    from stackshot.service import telling
    from stackshot.service import writes
    from stackshot.web.ui import render as r2
    _web_publish._publish = _wt_anchors._publish = _wt_route._publish = lambda: None
    _web_page_debts._owing_note = lambda debtor: ""
    telling.tell_woken = lambda *a, **k: None
    upd = lambda i, sender="home-front", **kw: _update_svc._update(f"a{i}", sender=sender, **kw)
    mk = lambda **kw: _wt_create._create(**{"subject": "[home] pick the settings layout", "description": DESC, "project": "projects/alpha", "owner": "home-front",
                                        "next": "Oliver: answer the ask", "needs": ["decision"], "ask": YN, **kw})
    OQ = ("Refused", "lists no options", "open question", "Yes / No", "Decide: whether to", "options=[", "exactly one recommended", "cached tool list", "call mcp__stackshot__update if you have it")

    # ================================================================ 1. the open-question gate on a create
    for w in WORDS:
        e = refused_nc(f"1 create: a Decide part opening with “{w}” and no options is refused", lambda w=w: mk(ask=OPEN(PHRASES[w])), *OQ, PHRASES[w])
    check("1 create: the refusal names the Decide wording that triggered it, then the page's Yes / No, then the way out", e.startswith("Refused: this ask lists no options and its Decide part is an open question (“why the layout ships”)")
          and e.index("Yes / No") < e.index("options=[") < e.index("Decide: whether to"), e)
    check("1 create: …and the Recommend part names the label of the option", "name the recommended option's label in the ask's Recommend part" in e, e)
    for name, lead in (("a double quote", '"which layout to ship"'), ("curly quotes", "“which layout to ship”"), ("a bracket", "[which layout to ship]"), ("a parenthesis", "(which layout to ship)"),
                       ("a backtick", "`which layout to ship`"), ("a single quote", "'which layout to ship'"), ("capitals", "WHICH layout to ship"), ("a contraction", "What's the layout to ship"),
                       ("a lowercase head", "which layout to ship")):
        refused_nc(f"1 create: {name} before the interrogative is still an open question", lambda lead=lead: mk(ask=f"Decide: {lead} · Recommend: Alpha{tail}"), *OQ)
    e = refused_nc("1 create: options=\"none\" on an open question is the same as none", lambda: mk(ask=OPEN("which layout to ship"), options="none"), *OQ)
    e = refused_nc("1 create: an empty options list is none too", lambda: mk(ask=OPEN("which layout to ship"), options=[]), *OQ)
    for name, decide in (("whether", "whether to ship the new layout"), ("should", "should we ship the new layout"), ("is", "is the new layout ready to ship"), ("do", "do we ship the new layout"),
                         ("can", "can we ship the new layout"), ("if", "if the new layout ships now"), ("a verb", "ship the new layout"),
                         ("whether, with what later", "whether what we shipped is enough"), ("should, with which later", "should we ship the layout which Alpha drew"),
                         ("what later in the sentence", "ship what we built"), ("whoever is a different word", "whoever answers first ships the layout"), ("however", "however the layout ships, ship it"),
                         ("whatever", "whatever layout is ready ships now"), ("a quoted whether", '"whether to ship the layout"')):
        out = passes(f"1 create: a yes/no or other frame passes with no options: {name}", lambda decide=decide: mk(ask=OPEN(decide, "yes")))
        check(f"1 create: …{name} is stored", bool(re.match(r"created \w\d+", out or "")), out)
    for w in WORDS:
        out = passes(f"1 create: “{w}” with its options listed passes", lambda w=w: mk(ask=OPEN(PHRASES[w]), options=OPTS))
        check(f"1 create: …“{w}” with options is stored", bool(re.match(r"created \w\d+", out or "")), out)
    e = refused_nc("1 create: a list of alternatives is the alternatives gate's, not this one's", lambda: mk(ask=OPEN("ship the wide, narrow or tall layout", "wide")), "names alternatives")
    check("1 create: …and the alternatives refusal no longer says an open question gets Yes / No and a box", "box to write in" not in e and "open question" in e, e)
    passes("1 create: an item that is no decision is not judged (the ask is read only on a decision)", lambda: _wt_create._create(subject="[home] build the layout", description=DESC, project="projects/alpha", owner="home-front",
                                                                                                                          next="team-back: build it", needs=["team-back"], ask=OPEN("which layout to ship")))

    out = passes("1 create: “ship X now or hold” names no interrogative and no list: this gate leaves it alone", lambda: mk(ask=OPEN("ship the layout now or hold", "yes")))
    check("1 create: …it is stored", bool(re.match(r"created \w\d+", out or "")), out)

    # ================================================================ 2. the open-question gate on an update
    item(1, needs=["decision"], ask=YN, mover="Oliver", then="team-back")
    for w in WORDS:
        refused_nw(f"2 update: a changed ask opening with “{w}”, no options listed, is refused", 1, lambda w=w: upd(1, ask=OPEN(PHRASES[w])), *OQ, PHRASES[w])
    refused_nw("2 update: …behind a quote", 1, lambda: upd(1, ask=OPEN('"which layout to ship"')), *OQ)
    refused_nw("2 update: …behind a bracket", 1, lambda: upd(1, ask=OPEN("[how to ship the layout]")), *OQ)
    upd(1, ask=OPEN("which layout to ship"), options=OPTS)
    check("2 update: the same ask with its options in the same call is accepted", rd(1)["metadata"]["ask"] == OPEN("which layout to ship") and rd(1)["metadata"]["options"] == OPTS, rd(1)["metadata"])
    refused_nw("2 update: options=\"none\" under an open ask is refused (the options would leave an open question to Yes / No)", 1, lambda: upd(1, options="none"), *OQ)
    refused_nw("2 update: …so is options=[]", 1, lambda: upd(1, options=[]), *OQ)
    refused_nw("2 update: …and clear_options=true", 1, lambda: upd(1, clear_options=True), *OQ)
    upd(1, ask=YN, options="none")
    check("2 update: options=\"none\" with a yes/no ask in the same call is accepted", "options" not in rd(1)["metadata"] and rd(1)["metadata"]["ask"] == YN, rd(1)["metadata"])
    item(2, needs=["decision"], ask=YN, options=OPTS, mover="Oliver", then="team-back")
    refused_nw("2 update: a new open ask over listed options that the call clears is refused", 2, lambda: upd(2, ask=OPEN("what to ship"), options="none"), *OQ)
    upd(2, ask=OPEN("what to ship"))
    check("2 update: a new open ask over the options already listed is accepted", rd(2)["metadata"]["ask"] == OPEN("what to ship") and rd(2)["metadata"]["options"] == OPTS, rd(2)["metadata"])
    # a move to his call with an open ask already stored
    item(3, needs=["team-back"], ask=OPEN("which layout to ship"), next="team-back: build it", mover="team-back")
    refused_nw("2 update: a move to needs=decision with an open ask stored and no options is refused", 3, lambda: upd(3, needs=["decision"], mover="Oliver", then="team-back"), *OQ)
    upd(3, needs=["decision"], options=OPTS, mover="Oliver", then="team-back")
    check("2 update: …accepted with the options in the same call", rd(3)["metadata"]["needs"] == ["decision"] and rd(3)["metadata"]["options"] == OPTS, rd(3)["metadata"])
    # an unrelated write on an item stored with an open ask and no options is not held
    item(5, needs=["decision"], ask=OPEN("which layout to ship"), mover="Oliver", then="team-back", state="your-call")
    was = rd(5)["metadata"]["ask"]
    upd(5, priority="p3")
    check("2 update: a priority on an item stored with an open ask is not refused", rd(5)["metadata"]["priority"] == "p3" and rd(5)["metadata"]["ask"] == was, rd(5)["metadata"])
    upd(5, description="- Which layout the settings page gets, said again\n- Done when the layout is picked")
    check("2 update: …nor a description", "said again" in rd(5)["description"], rd(5)["description"])
    upd(5, next="Oliver: answer the ask on the item")
    check("2 update: …nor a next", rd(5)["metadata"]["next"].startswith("Oliver: answer"), rd(5)["metadata"].get("next"))
    upd(5, needs=["decision"])
    check("2 update: …nor the same needs sent again", rd(5)["metadata"]["needs"] == ["decision"], rd(5)["metadata"])
    upd(5, needs=["decision", "team-back"])
    check("2 update: …nor a session added beside the decision", "team-back" in rd(5)["metadata"]["needs"] and rd(5)["metadata"]["needs"][0] == "decision", rd(5)["metadata"])
    upd(5, subject="[home] settings layout five, renamed")
    check("2 update: …nor a rename", rd(5)["subject"].endswith("renamed"), rd(5)["subject"])
    check("2 update: …and the stored ask is as it was", rd(5)["metadata"]["ask"] == was and "options" not in rd(5)["metadata"], rd(5)["metadata"])
    # an item that closes, or is no decision, is not judged
    item(6, needs=["team-back"], ask=OPEN("which layout to ship"), next="team-back: build it", mover="team-back")
    passes("2 update: an item that is no decision may carry an open ask", lambda: upd(6, priority="p2"))
    item(7, needs=["decision"], ask=OPEN("which layout to ship"), mover="Oliver", then="team-back")
    passes("2 update: a close of an item with an open ask and no options is not judged", lambda: upd(7, status="completed", outcome="done", reason="the layout was picked in a call", outcome_text="- The layout was picked in a call"))

    # ================================================================ 3. the Recommend part is a note, never a refusal
    NOTE = "(note: the ask's Recommend part does not name the recommended option, "
    out = passes("3 create: a Recommend part that does not name the recommended label is accepted, with a note naming the label", lambda: mk(ask=OPEN("whether to ship the wide layout", "none, your call"), options=OPTS))
    check("3 create: …the note names “Alpha”", NOTE + "\u201cAlpha\u201d" in (out or ""), out)
    out = passes("3 create: naming the label (any case) ends the note", lambda: mk(ask=OPEN("whether to ship the wide layout", "ALPHA"), options=OPTS))
    check("3 create: …no note", "(note: the ask's Recommend" not in (out or ""), out)
    yn = [{"label": "Approve", "line": "Ship it.", "recommended": True}, {"label": "Decline", "line": "Hold it.", "recommended": False}]
    out = passes("3 create: Approve / Decline with a Recommend of “yes” is accepted (a script's wording), with the note", lambda: mk(ask=YN, options=yn))
    check("3 create: …the note names “Approve”", NOTE + "\u201cApprove\u201d" in (out or ""), out)
    item(10, needs=["decision"], ask=OPEN("whether to ship the wide layout", "ship it"), mover="Oliver", then="team-back")
    out = passes("3 update: options set under a Recommend that skips the label are accepted, with the note", lambda: upd(10, options=OPTS))
    check("3 update: …stored, and the note is in the reply", rd(10)["metadata"]["options"] == OPTS and NOTE in (out or ""), out)
    out = passes("3 update: a priority on the same item carries no note", lambda: upd(10, priority="p3"))
    check("3 update: …no note", "(note: the ask's Recommend" not in (out or ""), out)

    # ================================================================ 4. the asks the server writes itself
    ev = {"wait_event": "countersigned NDA"}
    for what, ask, opts in (("the relay question", wk.relay_ask(ev), wk.options()), ("the drop question", wk.drop_ask(ev), wk.options())):
        m = {"needs": ["decision"], "ask": ask, "options": opts, "watch": {"asked": "relay" if "relay" in what else "dropit"}}
        check(f"4 watcher: {what} is no open question and its Recommend part is not judged", _dg._open_question(m) == "" and _dg._recommend_missing(m) == "", (ask, _dg._open_question(m)))
        passes(f"4 watcher: {what} passes the open-question gate and names its recommended label", lambda m=m: (_dg._gate_open_question(m), _dg._recommend_missing(m)))
        m2 = {**m, "options": None}
        passes(f"4 watcher: {what} without its options is still the watcher's own and passes the open-question gate", lambda m2=m2: _dg._gate_open_question(m2))
    wm = {"needs": ["decision"], "ask": "Decide: what has arrived? · Options: arrived / ask again in a week, two weeks or a month / not yet, ask again on <date> / drop", "watch": {"asked": "relay"}}
    check("4 watcher: a watcher's own ask that happens to open with an interrogative word is read as the watcher's and not refused", _dg._open_question(wm) != "" and wk.asked_of(wm) == "relay", wm)
    passes("4 watcher: …the open-question gate lets it stand with no options", lambda: _dg._gate_open_question(wm))
    refused("4 watcher: …while the same words with no watcher mark on the item are refused", lambda: _dg._gate_open_question({k: v for k, v in wm.items() if k != "watch"}), *OQ[:3])
    ask, opts = watching_svc.watch_ask("a1", {}, "its wait ended")
    m = {"needs": ["decision"], "ask": ask, "options": opts}
    check("4 post-wake: the question the server builds opens with “what” and lists two options, which name the recommended label", _dg._open_question(m) != "" and len(opts) == 2, (ask, opts))
    passes("4 post-wake: …and passes the open-question gate and names its recommended label", lambda: (_dg._gate_open_question(m), _dg._recommend_missing(m)))
    # a cold call's ask_owner answer is written through the update, so the gates read it
    item(20, needs=["team-back"], mover="team-back", next="team-back: look at it")
    cold = _ho.COLD
    refused_nw("4 cold call: an ask_owner whose question is open and whose options are missing is refused", 20,
               lambda: _update_svc._update("a20", needs=["decision"], ask=OPEN("which layout to ship"), next="Oliver: answer the ask on the item", clear_next=True, sender=cold, clear_mover=True), *OQ)
    passes("4 cold call: …with two to four options naming the recommended label it is written", lambda: _update_svc._update("a20", needs=["decision"], ask=OPEN("which layout to ship"), options=OPTS,
                                                                                                                  next="Oliver: answer the ask on the item", clear_next=True, sender=cold, clear_mover=True))
    check("4 cold call: …and stored", rd(20)["metadata"]["ask"] == OPEN("which layout to ship") and rd(20)["metadata"]["options"] == OPTS, rd(20)["metadata"])
    from stackshot.model import cold_call as cc
    ok, why = cc.validate({"action": "ask_owner", "ask": OPEN("which layout to ship"), "options": OPTS}, set())
    check("4 cold call: the answer's own validation is unchanged: an ask and two to six options", ok is not None and not why, (ok, why))

    # a script's question (client.py post question) is never lost on its wording: the marker the question route sets skips the open-question gate
    writes.QUESTION.on = True
    try:
        out = passes("4 question route: an open question with no options still files an item", lambda: mk(ask=OPEN("which layout to ship", "none, your call")))
    finally:
        writes.QUESTION.on = False
    check("4 question route: …it is stored", bool(re.match(r"created \w\d+", out or "")), out)
    refused_nc("4 question route: …while the same ask through the create tool is refused", lambda: mk(ask=OPEN("which layout to ship", "none, your call")), *OQ)

    # ================================================================ 5. the tool text
    snap = json.loads(pathlib.Path(STACK, "tests/tool_text.snapshot.json").read_text(encoding="utf-8"))["tools"]
    for tool in ("create", "update"):
        d = snap[tool]["description"]
        check(f"5 text: {tool} says a Decide part opening with what, which, how, who, when, where or why is refused with no options, and what to do", "whose Decide part opens with what, which, how, who, when, where or why is refused" in d
              and "since Yes / No cannot answer it" in d and "list its answers as options or reword it as a yes/no" in d, d[:200])
        check(f"5 text: {tool} no longer says an open question gets Yes and No beside a box to write in", "box to write in" not in d and "lists none and gets" not in d and "Yes (recommended)" not in d, d[:200])
        check(f"5 text: {tool} says the Recommend names the recommended option's label, and promises no refusal for it", "the ask's Recommend names the recommended one's label." in d and "Recommend part does not name" not in d, d[:200])
    return ran, fails



# ================================================================ part own_step_decision
def part_own_step_decision():
    import os, re, sys, pathlib, logging
    tmp, T, NAMES, U = _kiwi("ownsteptest-")
    ran, fails, check = _checker(600)

    from stackshot.projects import pages as p
    p.cmd_registry(quiet=True)
    from stackshot.web import server; from stackshot.web.tools import anchors as _wt_anchors; from stackshot.web.tools import route as _wt_route; from stackshot.model import ids as _model_ids
    from stackshot.core import instance as _core_instance
    from stackshot.core import members as _own_members
    from stackshot.service import store as _service_store
    from fastmcp.exceptions import ToolError
    from stackshot.web import publish as _web_publish
    from stackshot.model import decision_gates as _dg
    from stackshot.web.tools import create as _wt_create
    from stackshot.web.tools import text as _wt_text
    from stackshot.web.tools import update as _wt_update
    _web_publish._publish = _wt_anchors._publish = _wt_route._publish = lambda: None
    O = _own_members.first_name()
    DESC = "- Goal: The release of the fruit sorter\n- It lives in the sorter repo\n- Done when the release is out"
    YESNO = [{"label": "Yes", "line": "The step is done.", "recommended": True}, {"label": "No", "line": "The step is not done yet.", "recommended": False}]
    DONE_NOT = [{"label": "Done", "line": "The step is done.", "recommended": True}, {"label": "Not yet", "line": "Still to do.", "recommended": False}]
    GO = [{"label": "Approve", "line": "Ship the sorter release tonight.", "recommended": True}, {"label": "Decline", "line": "Hold the release a week.", "recommended": False}]
    ALTS = [{"label": "Nightly", "line": "Run the sorter's sync every night.", "recommended": True}, {"label": "Hourly", "line": "Run the sorter's sync every hour.", "recommended": False}]
    def ask(decide): return f"Decide: {decide} · Recommend: yes · Stakes: the release waits · By: no date"
    def items():
        return sorted(p_.stem for d in (T / "store").iterdir() if d.is_dir() for p_ in d.glob("*.json") if p_.stem.isdigit() and p_.stem != "1")
    def create(**kw):
        a = dict(subject="[home] Ship the sorter release", description=DESC, project="projects/kiwi", sender="home-kiwi-engineer", then="home-kiwi-engineer",
                 needs=["decision"], ask=ask("whether to ship the sorter release tonight"), options=GO)
        a.update(kw)
        try: return _wt_create.stackshot_create(**a), ""
        except ToolError as e: return "", str(e)
    def gid_of(out):
        m = re.search(r"\bboard#\d+|\b[a-z]\d+\b", out); assert m, out
        return m.group(0)
    def update(gid, **kw):
        try: return _wt_update.stackshot_update(item_id=gid, sender="home-kiwi-engineer", **kw), ""
        except ToolError as e: return "", str(e)
    def says_step(e): return 'step="<his action>"' in e and 'state=' not in e and "real choice" in e and "two items" in e

    # ---- 1. create: his own action asked as a decision is refused, nothing written
    for name, kw in (("have you done …", dict(ask=ask("have you done the two repo settings steps"), options=YESNO)),
                     ("did you run …", dict(ask=ask("did you run the release script on the sorter box"), options=None)),
                     (f"has {O} set …", dict(ask=ask(f"has {O} set the sorter's secret yet"), options=None)),
                     ("is it done", dict(ask=ask("is it done?"), options=YESNO)),
                     ("did you set a date for the demo", dict(ask=ask("did you set a date for the demo"), options=YESNO)),
                     ("have you done the two GitHub steps", dict(ask=ask("have you done the two GitHub steps"), options=YESNO)),
                     ("are they done", dict(ask=ask("are they all done"), options=DONE_NOT))):
        before = items(); out, e = create(**kw)
        check(f"create refused: {name}", e.startswith("Refused: this needs=decision item") and says_step(e) and items() == before, e or out)
    before = items()
    out, e = create(ask=ask("whether to turn on the two repo settings for the sorter"), options=YESNO, next=f"{O}: turn on the two repo settings for the sorter\nhome-kiwi-engineer: tag the release")
    check("create refused: Yes/No options over a single owner line of next that the Decide part names", "Yes/No over" in e and says_step(e) and items() == before, e or out)
    check("…the create refusal says a create has no step (set it by update)", "(a create has no step)" in e, e)
    check("…the refusal reads as one sentence (item whose options are …)", e.startswith("Refused: this needs=decision item whose options are Yes/No over"), e)
    out, e = create(ask=ask("have you done the two repo settings steps"), options=YESNO)
    check("…and the ask variant reads the same way (item whose ask only asks …)", e.startswith("Refused: this needs=decision item whose ask only asks whether"), e)

    # ---- 1a. Yes/No over a single owner line with no tie between the ask and that line is a decision
    for name, decide, line in (("merge the patch over his review of the patch", "whether to merge the patch", f"{O}: review the patch"),
                               ("send the email over his read of the draft", "Send the email to the vendor now?", f"{O}: read the vendor draft email"),
                               ("ship tonight over his review of the notes", "ship the release tonight?", f"{O}: review the release notes"),
                               ("a release over an unrelated line of his", "whether the sorter release goes out", f"{O}: turn on the two repo settings for the sorter")):
        out, e = create(ask=ask(decide), options=YESNO, next=f"{line}\nhome-kiwi-engineer: tag the release")
        check(f"create accepted: Yes/No, {name}", out and not e, e)

    # ---- 1c. a judgement or an alternative is not his own step
    for decide in ("Have you decided between A and B?", "Have you decided whether to ship?", "Have you got a view on pricing, flat or tiered?",
                   "Have you done the migration yourself or should the builder run it?", "Have you set the date, or may I pick next Monday?",
                   "Have you reviewed the draft and is it fine to send?", "Is the plan complete enough to start?", "Is the soak done, so we can merge?",
                   "Is the soak finished or extend?",
                   "have you changed your mind about the pricing", "have you moved on from the old plan",
                   "have you tested the new login flow and does it work for you", "is this done to your liking",
                   "is it complete enough to send", "is this finished enough to ship to the vendor", "has he run into the bug himself",
                   "have you come up with a name", "is it done and is it fine to send", "is it done, so we can send it?"):
        out, e = create(ask=ask(decide), options=YESNO)
        check(f"create accepted: {decide!r} (Yes/No)", out and not e, e)
        why = _dg._own_action_ask({"needs": ["decision"], "ask": ask(decide)})   # no options: another gate asks for them when alternatives are named
        check(f"the gate accepts {decide!r} with no options", not why, why)

    why = _dg._own_action_ask({"needs": ["decision"], "ask": ask("have you moved on from option A"), "options": YESNO})   # create has its own gate on a bare option code
    check("the gate accepts 'have you moved on from option A' with Yes/No", not why, why)

    # ---- 1c2. rule 1 is skipped when the options are Approve/Decline (a go-ahead is a decision)
    out, e = create(ask=ask("have you done the two GitHub steps"), options=GO)
    check("create accepted: a have-you ask with Approve/Decline options", out and not e, e)
    why = _dg._own_action_ask({"needs": ["decision"], "ask": ask("have you done the two GitHub steps"), "options": GO})
    check("the gate skips rule 1 for Approve/Decline", not why, why)
    for decide in ("have you done the two GitHub steps", "did you set a date for the demo", "is it done?", "are they done"):
        why = _dg._own_action_ask({"needs": ["decision"], "ask": ask(decide), "options": YESNO})
        check(f"the gate still refuses {decide!r} with Yes/No", "only asks whether" in why, why)

    # ---- 1d. Approve/Decline, or no options, over his own next line that the Decide part names
    for name, kw in (("Approve/Decline over his own next line", dict(options=GO)), ("no options over his own next line", dict(options=None))):
        before = items(); out, e = create(ask=ask("delete the test repo?"), next=f"{O}: delete the test repo\nhome-kiwi-engineer: tag the release", **kw)
        check(f"create refused: {name}", e.startswith("Refused: this needs=decision item whose Decide part only names") and says_step(e) and items() == before, e or out)
    why = _dg._own_action_ask({"needs": ["decision"], "ask": "Decide: delete the test repo?", "next": f"{O}: delete the test repo"})
    check("the gate refuses a bare Decide: ask with no options over his own next line", "only names" in why, why)
    why = _dg._own_action_ask({"needs": ["decision"], "ask": "Decide: send the email to the vendor now?", "options": GO, "next": f"{O}: read the vendor draft email"})
    check("…but not Approve/Decline whose Decide part is not his next line's action", not why, why)

    # ---- 1b. create: a Decide part that names his own action, Yes/No over one or more of his next lines that are that action
    TWO_OWN = f"{O}: install the two sorter apps from the store\n{O}: delete the test repo\nhome-kiwi-engineer: tag the release"
    for name, kw in (("Decide: <his two actions>? over his two next lines", dict(ask=ask("install the apps and delete the test repo?"), options=YESNO, next=TWO_OWN)),
                     ("…with Done/Not yet", dict(ask=ask("install the apps and delete the test repo?"), options=DONE_NOT, next=TWO_OWN)),
                     ("…over one of his next lines among others", dict(ask=ask("delete the test repo?"), options=YESNO,
                                                                         next=f"{O}: delete the test repo\n{O}: water the plants\nhome-kiwi-engineer: tag the release"))):
        before = items(); out, e = create(**kw)
        check(f"create refused: {name}", e.startswith("Refused: this needs=decision item") and says_step(e) and items() == before, e or out)
    why = _dg._own_action_ask({"needs": ["decision"], "ask": "Decide: install the apps and delete the test repo?", "options": YESNO, "next": TWO_OWN})
    check("the gate reads a bare Decide: ask (no Recommend, Stakes, By) the same way", "only names" in why, why)
    for name, kw in (("a choice between alternatives over his own lines", dict(ask=ask("install the new apps or keep the old ones"), next=TWO_OWN,
                                                                                 options=[{"label": "New apps", "line": "Install the two new sorter apps.", "recommended": True},
                                                                                          {"label": "Old apps", "line": "Keep the old sorter apps.", "recommended": False}])),
                     ("Yes/No on a release beside his own lines", dict(ask=ask("whether the sorter release goes out tonight"), options=YESNO, next=TWO_OWN)),
                     ("Approve/Decline go-ahead beside his own lines", dict(ask=ask("whether to ship the sorter release tonight"), options=GO, next=TWO_OWN))):
        out, e = create(**kw)
        check(f"create accepted: {name}", out and not e, e)

    # ---- 2. create: real decisions are accepted
    for name, kw in (("Approve/Decline over a go-ahead", {}),
                     ("options that name alternatives, even after a have-you ask", dict(ask=ask("have you a preference: run the sync nightly or hourly"), options=ALTS)),
                     ("an open question (which …)", dict(ask=ask("which sync schedule the sorter takes"), options=ALTS)),
                     ("an open question (should we …)", dict(ask=ask("should we ship the sorter release tonight"), options=None)),
                     ("Yes/No with no own line in next", dict(ask=ask("whether the sorter release goes out tonight"), options=YESNO)),
                     ("Yes/No with two own lines in next (not a single step)", dict(ask=ask("whether the sorter release goes out tonight"), options=YESNO,
                                                                                    next=f"{O}: turn on the repo setting\n{O}: add the deploy key"))):
        out, e = create(**kw)
        check(f"create accepted: {name}", out and not e, e)

    # ---- 3. update: the same gate; your-step is the way
    out, e = create(needs="", ask="", options=None, then="", mover="home-kiwi-engineer", next="home-kiwi-engineer: prepare the sorter release")
    check("a plain item for the updates", out and not e, e); g = gid_of(out)
    out, e = update(g, needs=["decision"], ask=ask("have you done the two repo settings steps"), options=YESNO)
    check("update refused: have you done …", says_step(e) and "take decision out of needs" in e, e or out)
    check("…nothing written: the item has no decision", "decision" not in (_service_store._load(_model_ids._norm_id(g))["metadata"].get("needs") or []), _service_store._load(_model_ids._norm_id(g))["metadata"])
    out, e = update(g, needs=["decision"], ask=ask("whether to turn on the two repo settings for the sorter"), options=YESNO, next=f"home-kiwi-engineer: prepare the sorter release\n{O}: turn on the two repo settings for the sorter")
    check("update refused: Yes/No options over his single next line that the Decide part names", "Yes/No over" in e and says_step(e), e or out)
    out, e = update(g, needs=["decision"], ask=ask("install the apps and delete the test repo?"), options=YESNO, next=f"home-kiwi-engineer: prepare the sorter release\n{TWO_OWN}")
    check("update refused: Decide: <his actions>? with Yes/No over his next lines", says_step(e) and "take decision out of needs" in e, e or out)
    out, e = update(g, step="Turn on the two repo settings for the sorter", next=f"home-kiwi-engineer: prepare the sorter release\n{O}: turn on the two repo settings for the sorter")
    meta = _service_store._load(_model_ids._norm_id(g))["metadata"]
    check("update accepted: step=<his action> (stores your-step)", out and not e and meta.get("state") == "your-step", e or meta)
    out2, e2 = create(needs="", ask="", options=None, then="", mover="home-kiwi-engineer", next="home-kiwi-engineer: prepare the sync")
    g2 = gid_of(out2)
    out, e = update(g2, needs=["decision"], ask=ask("which sync schedule the sorter takes"), options=ALTS)
    check("update accepted: a real choice with options that name alternatives", out and not e, e)
    out, e = update(g2, ask=ask("did you run the sync by hand"), options=ALTS)
    check("…a have-you ask beside options that name alternatives stays a decision", out and not e, e)
    out, e = update(g2, options=YESNO, ask=ask("did you run the sync by hand"))
    check("…the same ask with Yes/No options is refused", says_step(e), e or out)

    out3, e3 = create(needs="", ask="", options=None, then="", mover="home-kiwi-engineer", next="home-kiwi-engineer: prepare the release")
    g3 = gid_of(out3)
    out, e = update(g3, needs=["decision"], ask=ask("ship the release tonight?"), options=YESNO)
    check("update accepted: a Yes/No decision", out and not e, e)
    nx = _service_store._load(_model_ids._norm_id(g3))["metadata"].get("next") or ""
    out, e = update(g3, next=f"{nx}\n{O}: review the release notes")
    check("…a write that only adds his own unrelated next line leaves the decision standing", out and not e, e)
    nx = _service_store._load(_model_ids._norm_id(g3))["metadata"].get("next") or ""
    out, e = update(g3, next=f"{nx}\n{O}: ship the release tonight")
    check("…a write that adds the very action the ask confirms is refused", says_step(e), e or out)

    # ---- 4. the tool text says the difference
    check("the needs text says decision vs your-step", "decision vs your-step" in _wt_text._NEEDS_FORM and "the board ticks it when he says it is done" in _wt_text._NEEDS_FORM, _wt_text._NEEDS_FORM[:200])
    check("the wait text says his call is needs=decision with an ask and his own step is step=", 'needs=[\"decision\"] with an ask; his own step is step=<one line' in _wt_update._WAIT_FORM, "")
    check("the ask text says such an ask is refused and names your-step", 'Decide: install the apps and delete the test repo?' in _wt_text._ITEM_FORM and 'use step=\\"<his action>\\" instead' in _wt_text._ITEM_FORM.replace('"', '\\"'), "")
    check("the needs text no longer counts doing it himself as a decision", "or do it himself" not in _wt_text._NEEDS_FORM, "")
    return ran, fails



# ================================================================ part decision_mockup
def part_decision_mockup():
    import json, os, re, sys, pathlib, time, logging
    tmp, T, U, now0, H = _alpha(hub=True, prefix="mockup-")
    ART = "https://claude.ai/artifact/00000000-0000-4000-8000-000000000053"         # a made-up artifact id
    ART2 = "https://claude.ai/code/artifact/00000000-0000-4000-8000-000000000054"
    DESC = "- A new layout for the settings page\n- Done when the layout is picked"
    DESC_ART = f"- A new layout for the settings page, drawn in [the mockup]({ART})\n- Done when the layout is picked"
    ASK = "Decide: ship the new settings layout? · Recommend: yes · Stakes: low · By: Fri"
    ASK_ART = f"Decide: ship the new settings layout [mockup]({ART})? · Recommend: yes · Stakes: low · By: Fri"
    ASK_REC = f"Decide: ship the new settings layout? · Recommend: yes, see [mockup]({ART}) · Stakes: low · By: Fri"       # the link in a part the home row does not show
    OPTS = [{"label": "Approve", "line": "Ship the new layout.", "recommended": True}, {"label": "Decline", "line": "Keep the old one.", "recommended": False}]
    OPTS_ART = [{"label": "Approve", "line": f"Ship the layout in {ART2}.", "recommended": True}, {"label": "Decline", "line": "Keep the old one.", "recommended": False}]


    item, rd, raw, count, ran, fails, check, err, refused, refused_nw, refused_nc, passes = _alpha_kit(T, U, now0, H, DESC)
    def rd(i): return json.loads((T / (f"store/{i[0]}/{i[1:]}.json" if isinstance(i, str) else f"store/a/{i}.json")).read_text())
    def refused(name, f, *want):
        try:
            out = f(); check(name, False, out)
        except Exception as e:
            check(name, all(w in str(e) for w in want), str(e))
    def refused_nw(name, i, f, *want):
        was = raw(i); refused(name, f, *want); check(name + " (nothing written)", raw(i) == was, None)
    from stackshot.web import server; from stackshot.web.tools import anchors as _wt_anchors; from stackshot.web.tools import route as _wt_route; from stackshot.web import home
    from stackshot.service import update as _update_svc
    from stackshot.core import config as _cfg
    from stackshot.web import publish as _web_publish
    from stackshot.web import page_debts as _web_page_debts
    from stackshot.web.tools import create as _wt_create
    from stackshot.service import telling
    from stackshot.web.ui import render as r2
    _web_publish._publish = _wt_anchors._publish = _wt_route._publish = lambda: None
    _web_page_debts._owing_note = lambda debtor: ""
    telling.tell_woken = lambda *a, **k: None
    upd = lambda i, sender="home-front", **kw: _update_svc._update(f"a{i}", sender=sender, **kw)
    mk = lambda **kw: _wt_create._create(**{"subject": "[home] pick the settings layout", "description": DESC, "project": "projects/alpha", "owner": "home-front",
                                        "next": "Oliver: answer the ask", "needs": ["decision"], "ask": ASK, **kw})
    WANT = ("Refused", "mockup", "[mockup](", "Decide part")

    # ================================================================ 1. the write gate
    refused("1 create: a decision whose description links a mockup and whose ask does not is refused", lambda: mk(description=DESC_ART), *WANT, ART, "description")
    refused("1 create: …and one whose next links it", lambda: mk(next=f"Oliver: answer the ask, see {ART}"), *WANT, "next")
    e = ""
    try: mk(description=DESC_ART)
    except Exception as ex: e = str(ex)
    check("1 create: the refusal reads like the others: one sentence of why, then the fix with the ask's form", e.startswith("Refused: this needs=decision item links a mockup") and "Decide: <what to decide> [mockup](<the mockup link>) · Recommend:" in e
          and "Oliver opens the design from the question he answers" in e, e)
    check("1 create: …and says the link's address counts toward the ask's character limit, the limit read from the code", "the link's address counts toward that limit" in e and f"\u2264 {__import__('stackshot.web.render', fromlist=['ASK_MAX']).ASK_MAX} chars" in e, e)
    out = mk(description=DESC_ART, ask=ASK_ART)
    gid = (re.match(r"created (\w\d+)", out) or [0, ""])[1]
    check("1 create: a decision whose ask carries the link is accepted", bool(gid) and ART in rd(gid)["metadata"].get("ask", ""), out[:300])
    out = mk(options=OPTS)
    gid2 = (re.match(r"created (\w\d+)", out) or [0, ""])[1]
    check("1 create: a decision with no artifact link anywhere is accepted", bool(gid2), out[:300])
    out = _wt_create._create(subject="[home] build the settings layout", description=DESC_ART, project="projects/alpha", owner="home-front", next="team-back: build it", needs=["team-back"])
    check("1 create: an item that is no decision may link a mockup anywhere", bool(re.match(r"created \w\d+", out)), out[:300])

    item(1, needs=["decision"], ask=ASK, mover="Oliver", then="team-back")
    refused_nw("1 update: a description that adds a mockup link to a decision with a bare ask is refused", 1, lambda: upd(1, description=DESC_ART), *WANT, ART)
    refused_nw("1 update: …a next that adds one", 1, lambda: upd(1, next=f"Oliver: answer the ask, see {ART}"), *WANT)
    item(2, needs=["team-back"], desc=DESC_ART, next="team-back: build it")
    refused_nw("1 update: …a move to needs=decision of an item whose description links one, with a bare ask", 2, lambda: upd(2, needs=["decision"], ask=ASK, mover="Oliver", then="team-back"), *WANT)
    upd(1, description=DESC_ART, ask=ASK_ART)
    check("1 update: the same description is accepted with the link in the ask", ART in rd(1)["description"] and rd(1)["metadata"]["ask"] == ASK_ART, rd(1)["metadata"])
    item(3, needs=["decision"], ask=ASK, mover="Oliver", then="team-back")
    upd(3, description="- A new layout for the settings page\n- Done when a layout is picked", options=OPTS)
    check("1 update: a decision with no artifact link anywhere is accepted", rd(3)["metadata"].get("options") == OPTS, rd(3)["metadata"])
    item(4, needs=["team-back"], next="team-back: build it")
    upd(4, description=DESC_ART)
    check("1 update: an item that is no decision may link one", ART in rd(4)["description"], rd(4))

    # ---- an option is a clickable card: no link in it, the mockup link goes in the ask
    def opts_with(label=None, line=None):
        return [{"label": label or "Approve", "line": line or "Ship the new layout.", "recommended": True}, {"label": "Decline", "line": "Keep the old one.", "recommended": False}]
    OPT_WANT = ("Refused", "option 1", "clickable card", "ask's Decide part", "[mockup](<the mockup link>)")
    refused("1 create: an option line with a markdown link is refused, naming the option and saying the link goes in the ask", lambda: mk(options=opts_with(line=f"Ship the layout drawn in [mockup]({ART2}).")), *OPT_WANT, "(Approve)", "[mockup](")
    refused("1 create: …a bare URL in the line", lambda: mk(options=opts_with(line=f"Ship the layout drawn at {ART2}")), *OPT_WANT, ART2)
    refused("1 create: …a bare http URL in the label", lambda: mk(options=opts_with(label="See http://example.test/x")), *OPT_WANT, "http://example.test/x")
    refused("1 create: …a link in the second option names that option", lambda: mk(options=[OPTS[0], {"label": "Decline", "line": "Keep it, see [old](https://example.test/old).", "recommended": False}]), "Refused", "option 2", "(Decline)")
    refused("1 create: …a link in an option is refused when the ask carries the mockup link too", lambda: mk(ask=ASK_ART, options=OPTS_ART), *OPT_WANT)
    out = mk(options=opts_with(line="Ship the new layout as drawn in the mockup of the ask."))
    check("1 create: a clean option is accepted", bool(re.match(r"created \w\d+", out)), out[:300])
    out = mk(ask=ASK_ART, options=OPTS)
    check("1 create: an ask with the mockup link and clean options is accepted", bool(re.match(r"created \w\d+", out)), out[:300])
    item(5, needs=["decision"], ask=ASK_ART, mover="Oliver", then="team-back")
    refused_nw("1 update: an option line with a markdown link is refused", 5, lambda: upd(5, options=opts_with(line=f"Ship it, see [mockup]({ART2}).")), *OPT_WANT)
    refused_nw("1 update: …a bare URL in an option", 5, lambda: upd(5, options=OPTS_ART), *OPT_WANT, ART2)
    upd(5, options=OPTS)
    check("1 update: clean options on an ask that carries the link are accepted", rd(5)["metadata"].get("options") == OPTS and ART in rd(5)["metadata"]["ask"], rd(5)["metadata"])

    # ================================================================ 2. the pages
    item(10, needs=["decision"], ask=ASK_ART, options=OPTS_ART, desc=DESC_ART, mover="Oliver", then="team-back")      # the ask's link wins, and it is drawn already: no chip beside it
    item(11, needs=["decision"], ask=ASK, options=OPTS_ART, desc=DESC_ART, mover="Oliver", then="team-back")          # stored before the gate: the options' link, then the description's
    item(12, needs=["decision"], ask=ASK, desc=DESC_ART, mover="Oliver", then="team-back")
    item(13, needs=["decision"], ask=ASK, options=OPTS, mover="Oliver", then="team-back")                             # no link anywhere
    item(15, needs=["decision"], ask=ASK_REC, desc=DESC_ART, mover="Oliver", then="team-back")                          # the ask's link sits in Recommend: the home row shows only Decide
    item(14, status="completed", needs=["decision"], ask=ASK_ART, desc=DESC_ART, outcome="done", reason="picked")
    LINK = lambda u: f'<a class="mockup" href="{u}" target="_blank" rel="noopener" title="open the mockup this decision is about">Mockup ↗</a>'
    check("2 pages: the first link is the ask's, then the options', then the description's", r2.mockup_url(rd(10) | {"gid": "a10"}) == ART and r2.mockup_url(rd(11) | {"gid": "a11"}) == ART2
          and r2.mockup_url(rd(12) | {"gid": "a12"}) == ART and r2.mockup_url(rd(15) | {"gid": "a15"}) == ART and r2.mockup_url(rd(13) | {"gid": "a13"}) == "" and r2.mockup_url(rd(14) | {"gid": "a14"}) == "", None)
    b = r2.Board(f"{tmp}/store")
    ym = {r["gid"]: (r, m) for r, m in b.home_pairs()[home.YOUR_MOVE]}
    for i, u in ((11, ART2), (12, ART), (15, ART)):
        row = b.home_row(*ym[f"a{i}"], home.YOUR_MOVE)
        q = re.search(r'<span class="hnext hq">(.*?)</span></div>', row, re.S)
        check(f"2 home: row a{i} shows Mockup ↗ beside the question, opening {u.rsplit('/', 2)[-2]} in a new tab", bool(q) and q.group(1).endswith(LINK(u)) and "ship the new settings layout" in q.group(1), row[:900])
    row = b.home_row(*ym["a10"], home.YOUR_MOVE)
    q = re.search(r'<span class="hnext hq">(.*?)</span></div>', row, re.S)
    check(f"2 home: a question that carries the link itself draws no second one beside it", bool(q) and 'class="mockup"' not in row and q.group(1).count(ART) == 1 and "ship the new settings layout" in q.group(1), row[:900])
    row = b.home_row(*ym["a13"], home.YOUR_MOVE)
    check(f"2 home: a decision with no artifact link shows none", "hnext hq" in row and 'class="mockup"' not in row and "Mockup" not in row, row[:600])
    for i, u in ((11, ART2), (12, ART), (15, None)):
        pg = b.item_html(f"a{i}")
        blk = re.search(r'<div class="iask"><b>Ask</b><dl>(.*?)</dl>', pg, re.S)
        if u is None:       # the item whose ask carries the link in its Recommend part, drawn once, and no chip
            check(f"2 page: a{i}'s Ask block carries the ask's own link once and no chip", bool(blk) and blk.group(1).count(ART) == 1 and 'class="mockup"' not in pg, blk.group(1)[:600] if blk else pg[:300])
            continue
        check(f"2 page: a{i}'s Ask block shows Mockup ↗ in its Decide part", bool(blk) and re.search(r"<dt>Decide</dt><dd>[^<]*.*?" + re.escape(LINK(u)) + "</dd><dt>Recommend</dt>", blk.group(1), re.S) is not None,
              blk.group(1)[:600] if blk else pg[:300])
        check(f"2 page: …once", pg.count('class="mockup"') == 1, pg.count('class="mockup"'))
    blk = re.search(r'<div class="iask"><b>Ask</b><dl>(.*?)</dl>', b.item_html("a10"), re.S)
    check(f"2 page: a question that carries the link itself draws no chip beside it", bool(blk) and 'class="mockup"' not in b.item_html("a10") and blk.group(1).count(ART) == 1, blk.group(1)[:600] if blk else None)
    pg = b.item_html("a13")
    check(f"2 page: a decision with no artifact link draws none", '<div class="iask"><b>Ask</b>' in pg and 'class="mockup"' not in pg, None)
    check(f"2 page: a closed item draws none", 'class="mockup"' not in b.item_html("a14"), None)
    css = b._css()
    check(f"2 style: the link keeps its two words together and the question still wraps (no overflow at a phone's width)", "a.mockup{white-space:nowrap" in css and ".hnext,.hwait{display:block;min-width:0;overflow-wrap:anywhere" in css, None)

    # ================================================================ 4. a fleet tool's /mockup/<n> page
    from stackshot.web import render as r1
    cfgc = _cfg.CFG.setdefault("client", {}); had_key = "mockup_hosts" in cfgc; was_key = cfgc.get("mockup_hosts")
    try:
        HOST = "mockup.example.invalid"
        cfgc.pop("mockup_hosts", None)
        check("4 default: with no key there is no host, and a mockup page is no mockup (the claude.ai form still is)", r1.mockup_hosts() == () and r1.mockup_hit(f"https://{HOST}/mockup/7") == "" and r1.mockup_hit(ART) == ART, r1.mockup_hosts())
        cfgc["mockup_hosts"] = [HOST]
        SALA = f"https://{HOST}/mockup/7"
        DESC_SALA = f"- A new layout for the settings page, drawn at {SALA}\n- Done when the layout is picked"
        ASK_SALA = f"Decide: ship the new settings layout [mockup]({SALA})? · Recommend: yes · Stakes: low · By: Fri"
        refused("4 create: a decision whose description links a /mockup/<n> page and whose ask does not is refused", lambda: mk(description=DESC_SALA), *WANT, SALA, "description")
        refused("4 create: …and one whose next links it", lambda: mk(next=f"Oliver: answer the ask, see {SALA}"), *WANT, "next")
        refused("4 create: …the link at the end of a sentence is named without its dot", lambda: mk(description=f"- A new layout, see {SALA}.\n- Done when picked"), *WANT, f"({SALA}) in its description")
        out = mk(description=DESC_SALA, ask=ASK_SALA)
        gid = (re.match(r"created (\w\d+)", out) or [0, ""])[1]
        check("4 create: a decision whose ask carries the link is accepted", bool(gid) and SALA in rd(gid)["metadata"].get("ask", ""), out[:300])
        out = mk(description=DESC_SALA, ask=f"Decide: ship the new settings layout, see {SALA}, ok? · Recommend: yes · Stakes: low · By: Fri")
        check("4 create: …a bare link in the ask, followed by a comma, is accepted", bool(re.match(r"created \w\d+", out)), out[:300])
        refused("4 create: …a host in upper case is the same host", lambda: mk(description=f"- A new layout, drawn at {SALA.replace(HOST, HOST.upper())}\n- Done"), *WANT, HOST.upper())
        # an id that is not a number, a lookalike host, http, another port, userinfo and a link quoted in another address are no mockup anywhere
        NOT = [f"https://{HOST}.evil.example/mockup/1", f"http://{HOST}/mockup/1", f"https://{HOST}/mockup/abc", f"https://{HOST}/mockup/12x", f"https://{HOST}/mockup/",
               f"https://{HOST}:8443/mockup/1", f"https://{HOST}@evil.example/mockup/1", f"https://evil{HOST}/mockup/1", f"https://{HOST}/mockups/1", f"https://{HOST}/other/mockup/1",
               f"https://evil.example/?u={SALA.replace('https://', 'https%3A//')}", f"https://{HOST}/mockup/1_x", f"https://{HOST}/mockup/1.png",
               f"https://evil.example/?u=https://{HOST}/mockup/1", f"xhttps://{HOST}/mockup/1", f"https://{HOST}/mockup/1/../../terminal", f"https://{HOST}/mockup/1/%2e%2e/terminal",
               f"https://{HOST}/mockup/1/..%2f..%2fterminal", f"https://{HOST}/mockup/1/./x", f"https://evil.example/a/https://{HOST}/mockup/1", f"https://evil.example/a-https://{HOST}/mockup/1",
               f"https://{HOST}/mockup/7/..\\..\\terminal", f"https://{HOST}/mockup/7/..\\x", f"https://{HOST}/mockup/7/\\..\\..\\terminal", f"https://{HOST}/mockup/7/%5c..%5cx",
               f"https://{HOST}/mockup/7\\..\\x", f"https://{HOST}/mockup/7\\.\\x"]
        for u in NOT:
            mk_ok = mk(description=f"- A new layout, drawn at {u}\n- Done when picked", ask=ASK)
            check(f"4 create: {u.replace(HOST, '<host>')} is no mockup (a bare ask is accepted)", bool(re.match(r"created \w\d+", mk_ok)) and r1.mockup_hit(u) == "", (mk_ok[:200], r1.mockup_hit(u)))
        check("4 helper: the first link wins, trailing punctuation goes, a path or query stays", r1.mockup_hit(f"a {SALA}?x=1#top. b {ART}") == SALA + "?x=1#top" and r1.mockup_hit(f"({SALA}) and {ART}") == SALA
              and r1.mockup_hit(f"x {ART}, then {SALA}") == ART and r1.mockup_hit(f"{SALA}/") == SALA and r1.mockup_hit(f"{SALA}/v2.") == SALA + "/v2" and r1.mockup_hit(f"see {SALA}!") == SALA and r1.mockup_hit(None) == "", None)
        check("4 helper: a dot segment in the path is no mockup, a dot in the query or fragment is, and a later real link still counts", r1.mockup_hit(f"{SALA}?x=../y") == SALA + "?x=../y" and r1.mockup_hit(f"{SALA}/v1.2/x#a..b") == SALA + "/v1.2/x#a..b"
              and r1.mockup_hit(f"{SALA}/../../terminal and then {SALA}") == SALA and r1.mockup_hit(f"https://evil.example/?u={SALA} but ({SALA})") == SALA
              and r1.mockup_hit(f"({SALA}) and xhttps://{HOST}/mockup/2") == SALA and r1.mockup_hit(f"ftp:{SALA}") == "", None)
        # the scheme starts the token: only white space, a bracket, a quote or markdown emphasis may precede it (a link after # @ : , = and so on is quoted inside something else)
        check("4 helper: a link after # @ : , ; = | is no mockup, one wrapped in markdown, brackets, quotes or after white space is", all(r1.mockup_hit(f"x{c}{SALA}") == "" for c in "#@:,;=|~!") and r1.mockup_hit(f"a,{SALA}") == "" and r1.mockup_hit(f"a #{SALA}") == ""
              and all(r1.mockup_hit(t) == SALA for t in (f"[mockup]({SALA})", f"<{SALA}>", f'"{SALA}"', f"'{SALA}'", f"`{SALA}`", f"**{SALA}**", f"x\n{SALA}", f"{SALA}.", f"{SALA}, ok", f"[{SALA}]", SALA)), None)
        check("4 helper: a trailing dot segment is refused even though sentence punctuation is dropped", all(r1.mockup_hit(f"{SALA}{t}") == "" for t in ("/..", "/../", "/.", "/../.", "/%2e%2e", "/..?x=1", "/..\\x", "\\..", "/\\..\\..\\terminal", "/%5c..%5cx", "/%5C..", "\\%2e%2e")) and r1.mockup_hit(f"{SALA}/v1.") == SALA + "/v1" and r1.mockup_hit(f"{SALA}\\v1") == SALA + "\\v1" and r1.mockup_hit(f"_{SALA}_") == "", None)
        check("4 helper: a host needs letters or digits in every label: . .. - -a a-. and an empty label are no host", all(not re.fullmatch(r1._HOST_RX, h) for h in (".", "..", "-", "a..b", "-a", "a-", ".a", "a.", "a b", "")) and all(re.fullmatch(r1._HOST_RX, h) for h in (HOST, "a", "a-b.c1", "x.y-z.example")), None)
        item(30, needs=["decision"], ask=ASK, mover="Oliver", then="team-back")
        refused_nw("4 update: a description that adds a /mockup/<n> link to a decision with a bare ask is refused", 30, lambda: upd(30, description=DESC_SALA), *WANT, SALA)
        upd(30, description=DESC_SALA, ask=ASK_SALA)
        check("4 update: the same description is accepted with the link in the ask", rd(30)["metadata"]["ask"] == ASK_SALA, rd(30)["metadata"])
        refused_nw("4 update: an option holding a /mockup/<n> link is refused like any link", 30, lambda: upd(30, options=[{"label": "Approve", "line": f"Ship it, see {SALA}", "recommended": True}, OPTS[1]]), *OPT_WANT)
        # the pages
        item(31, needs=["decision"], ask=ASK, desc=DESC_SALA, mover="Oliver", then="team-back")                       # stored before the gate: the description's link
        item(32, needs=["decision"], ask=ASK_SALA, mover="Oliver", then="team-back")                                    # the ask carries it: drawn once as a link, no chip
        item(33, needs=["decision"], ask=f"Decide: ship the layout at {SALA} ? · Recommend: yes · Stakes: low · By: Fri", mover="Oliver", then="team-back")   # a bare link in the ask: labeled
        item(34, needs=["decision"], ask=ASK, desc=f"- see https://{HOST}.evil.example/mockup/1 and http://{HOST}/mockup/1", mover="Oliver", then="team-back")
        item(35, status="completed", needs=["decision"], ask=ASK_SALA, desc=DESC_SALA, outcome="done", reason="picked")
        check("4 pages: mockup_url finds the /mockup/<n> link (ask first), none for lookalikes, none for a closed item", r2.mockup_url(rd(31) | {"gid": "a31"}) == SALA and r2.mockup_url(rd(32) | {"gid": "a32"}) == SALA
              and r2.mockup_url(rd(34) | {"gid": "a34"}) == "" and r2.mockup_url(rd(35) | {"gid": "a35"}) == "", None)
        b2 = r2.Board(f"{tmp}/store")
        ym2 = {r["gid"]: (r, m) for r, m in b2.home_pairs()[home.YOUR_MOVE]}
        row = b2.home_row(*ym2["a31"], home.YOUR_MOVE)
        q = re.search(r'<span class="hnext hq">(.*?)</span></div>', row, re.S)
        check("4 home: row a31 shows Mockup ↗ beside the question, a plain link to the page in a new tab", bool(q) and q.group(1).endswith(LINK(SALA)) and "<iframe" not in row, row[:900])
        row = b2.home_row(*ym2["a32"], home.YOUR_MOVE)
        check("4 home: a question that carries the link itself draws no second one", 'class="mockup"' not in row and row.count(SALA) == 1, row[:900])
        row = b2.home_row(*ym2["a34"], home.YOUR_MOVE)
        check("4 home: a decision linking only lookalikes shows no chip", 'class="mockup"' not in row and "Mockup" not in row, row[:600])
        pg = b2.item_html("a31")
        blk = re.search(r'<div class="iask"><b>Ask</b><dl>(.*?)</dl>', pg, re.S)
        check("4 page: a31's Ask block shows Mockup ↗ once, and the page embeds nothing", bool(blk) and LINK(SALA) in blk.group(1) and pg.count('class="mockup"') == 1 and "<iframe" not in pg, blk.group(1)[:600] if blk else pg[:300])
        pg = b2.item_html("a32")
        check("4 page: a32 draws its own link once, and no chip", pg.count(f'href="{SALA}"') == 1 and 'class="mockup"' not in pg and "<iframe" not in pg, None)
        pg = b2.item_html("a33")
        check("4 page: a bare link in the ask is labeled mockup, not the host", f'href="{SALA}"' in pg and f">{HOST}</a>" not in pg and ">mockup ↗</a>" in pg, re.findall(r"<a [^>]*mockup[^>]*>[^<]*</a>", pg))
        check("4 page: a closed item and a lookalike draw no chip", 'class="mockup"' not in b2.item_html("a35") and 'class="mockup"' not in b2.item_html("a34"), None)
        check("4 label: a lookalike host keeps its host as the label, a claude.ai artifact link its own", r2.link_label(NOT[0]) == f"{HOST}.evil.example" and r2.link_label(ART) == "claude.ai" and r2.link_label(SALA) == "mockup"
              and r1.link_label(SALA) == "mockup" and r1.link_label(NOT[10]) != "mockup", None)
        # the host is the instance's alone: a missing, empty or misshaped key means no host and never crashes
        OTHER = "https://other-a.example.invalid/mockup/9"
        cfgc["mockup_hosts"] = ["other-a.example.invalid", "Other-B.Example.Invalid", 5, "bad host/", ""]
        check("4 config: a listed host counts (any case, junk entries dropped) and a host not listed does not", r1.mockup_hosts() == ("other-a.example.invalid", "other-b.example.invalid") and r1.mockup_hit(f"x {OTHER}") == OTHER
              and r1.mockup_hit("https://OTHER-B.example.invalid/mockup/3") == "https://OTHER-B.example.invalid/mockup/3" and r1.mockup_hit(SALA) == "" and r1.mockup_hit(ART) == ART, r1.mockup_hosts())
        refused("4 config: the gate follows the configured host", lambda: mk(description=f"- drawn at {OTHER}\n- Done"), *WANT, OTHER)
        cfgc["mockup_hosts"] = "other-a.example.invalid"
        check("4 config: one name as a string is a list of one", r1.mockup_hosts() == ("other-a.example.invalid",) and r1.mockup_hit(OTHER) == OTHER, r1.mockup_hosts())
        cfgc["mockup_hosts"] = []
        check("4 config: an empty list means no host: the /mockup/<n> rule is off and the rest keeps the claude.ai one", r1.mockup_hit(SALA) == "" and r1.mockup_hit(ART) == ART, None)
        check("4 config: …and the lookbehind and dot-segment rules do not touch the claude.ai form", r1.mockup_hit(f"x https://evil.example/?u={ART}") == ART and r1.mockup_hit(f"{ART}/../x") == ART + "/../x", None)
        out = mk(description=DESC_SALA, ask=ASK)
        check("4 config: …so a bare ask beside a /mockup/<n> description is accepted", bool(re.match(r"created \w\d+", out)), out[:300])
        for bad in ([5], ["x.example:80"], ["."], [".."], ["-"], ["a..b"], [""], "", [None, "bad host/"], ("", ), "a b", 5, {"a": 1}, None, True):
            cfgc["mockup_hosts"] = bad
            check(f"4 config: a value with no usable host ({bad!r}) means no host and does not crash", r1.mockup_hosts() == () and r1.mockup_hit(SALA) == "" and r1.mockup_hit(ART) == ART, r1.mockup_hosts())
        _cfg.CFG.pop("client", None)
        check("4 config: no [client] section at all means no host", r1.mockup_hosts() == () and r1.mockup_hit(SALA) == "" and r1.mockup_hit(ART) == ART, r1.mockup_hosts())
        # the board's own /canvas/<n> page counts like a /mockup/<n> page of a configured host; the board host is [instance] board_url, a canvas page of another host is no mockup
        from stackshot.core import instance as _inst
        was_board = _inst.BOARD_URL
        try:
            BH = "board.example.invalid"; CV = f"https://{BH}/canvas/169"
            _cfg.CFG["client"] = cfgc; cfgc["mockup_hosts"] = [HOST]; _inst.BOARD_URL = f"https://{BH}/"
            check("4 canvas: the board's /canvas/<n> page counts, with its path, dot and case rules", r1.mockup_hit(f"see {CV}.") == CV and r1.mockup_hit(f"[m]({CV}?x=1)") == CV + "?x=1"
                  and r1.mockup_hit(CV.replace(BH, BH.upper())) != "" and r1.mockup_hit(f"{CV}/../x") == "" and r1.mockup_hit(f"x#{CV}") == "", None)
            check("4 canvas: another host, http, a lookalike host, a port, a bad id and another path are no mockup", all(r1.mockup_hit(u) == "" for u in (
                "https://other.example.invalid/canvas/169", f"http://{BH}/canvas/169", f"https://{BH}.evil.example/canvas/169", f"https://{BH}:8443/canvas/169", f"https://{BH}/canvas/abc",
                f"https://{BH}/canvas/", f"https://{BH}/canvases/1", f"https://{BH}/x/canvas/1", f"https://{BH}/canvas/12x")), None)
            check("4 canvas: the /mockup/<n> page of a configured host is as before", r1.mockup_hit(SALA) == SALA and r1.mockup_hit(f"https://{BH}/mockup/7") == "", None)
            refused("4 canvas create: a decision whose description links the board's canvas page and whose ask does not is refused", lambda: mk(description=f"- A new layout, drawn at {CV}\n- Done when picked"), "Refused", "canvas=169", "description")
            refused("4 canvas create: …and one whose ask carries the link is refused too, naming the canvas field (the link is no longer typed into the ask)", lambda: mk(description=f"- A new layout, drawn at {CV}\n- Done when picked", ask=f"Decide: ship the new layout [mockup]({CV})? · Recommend: yes · Stakes: low · By: Fri"), "Refused", "canvas=169")
            out = mk(description="- A new layout, drawn at https://other.example.invalid/canvas/169\n- Done when picked", ask=ASK)
            check("4 canvas create: a canvas link of another host needs no link in the ask", bool(re.match(r"created \w\d+", out)), out[:300])
            _inst.BOARD_URL = f"https://{BH}/work"
            check("4 canvas: a board url with a path prefix keeps the prefix", r1.mockup_hit(f"https://{BH}/work/canvas/3") == f"https://{BH}/work/canvas/3" and r1.mockup_hit(CV) == "", None)
            _inst.BOARD_URL = ""
            check("4 canvas: a board with no address has no canvas mockup", r1.mockup_hit(CV) == "" and r1.mockup_hit(SALA) == SALA, None)
        finally: _inst.BOARD_URL = was_board
    finally:
        _cfg.CFG["client"] = cfgc
        if had_key: cfgc["mockup_hosts"] = was_key
        else: cfgc.pop("mockup_hosts", None)

    # ================================================================ 3. the tool text
    snap = json.loads(pathlib.Path(STACK, "tests/tool_text.snapshot.json").read_text(encoding="utf-8"))["tools"]
    for tool in ("create", "update"):
        d = snap[tool]["description"]
        check(f"3 text: {tool} names the /mockup/<n> page beside the claude.ai artifact page", "claude.ai/artifact/… page or a /mockup/<n> page of the fleet tool's web UI, host set in the instance config) puts [mockup]" in d and "A canvas of the board itself is never a link in the ask, an option or a step" in d, d[:200])
        check(f"3 text: {tool} says a decision's mockup link goes in the ask's Decide part", "puts [mockup](<that link>) in the ask's Decide part too, or the write is refused" in d and "Mockup ↗ beside the question" in d, d[:200])
        check(f"3 text: {tool} says a mockup link goes in the ask only and an option holding a link is refused", "goes in the ask only" in d and "markdown link" in d and "http(s) URL" in d and "is refused" in d, d[:200])
        check(f"3 text: {tool} no longer lets the options carry the mockup link", "description, next or options link a mockup" not in d, d[:200])
    return ran, fails



PARTS = {"lettered_alternatives": part_lettered_alternatives, "option_label_letter": part_option_label_letter, "decision_stance": part_decision_stance, "open_question_ask": part_open_question_ask, "own_step_decision": part_own_step_decision, "decision_mockup": part_decision_mockup}
MARK = "@@decision_gates part"
if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "--part":
        name = sys.argv[2]; assert name in PARTS, name
        ran, fails = PARTS[name]()
        print(f"{MARK} {name} {len(ran)} {len(fails)}"); sys.stdout.flush()
        os._exit(0)      # as the suites always ended: nothing a thread of the part left behind holds the process; _scratch removes the folders first
    total = bad = 0
    for name in PARTS:
        r = subprocess.run([sys.executable, os.path.abspath(__file__), "--part", name], stdout=subprocess.PIPE, text=True)
        seen = [l for l in r.stdout.splitlines() if l.startswith(MARK + " ")]
        print("\n".join(l for l in r.stdout.splitlines() if not l.startswith(MARK + " ")))
        if r.returncode != 0 or len(seen) != 1:
            print(f"FAIL part {name} did not end cleanly (exit {r.returncode})"); bad += 1; continue
        _, _, _, n, f = seen[0].split(); total += int(n); bad += int(f)
        print(f"part {name}: {int(n) - int(f)}/{n} checks passed")
    if bad:
        print(f"\n{bad} failures in {total} checks"); sys.exit(1)
    print(f"ok: decision gates scenario, {total} checks")
