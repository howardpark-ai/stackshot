"""The write-check sentences that name the member an item is for, on a board of several members and on a board of one.

Each part below was a suite of its own; tests/_parts.py runs each in a child process of its own (a fresh interpreter, scratch folder and config), so no part sees another's state.

    tests/run-suite write_check_names  -> exit 0 / 1"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _parts


def part_members():
    # was tests/write_check_names_members_scenario.py
    """Scenario test for the refusals and notes of the write checks (service/gates.py, owner_words.py, update.py, model/decision_gates.py, draft.py, step_commands.py, model_guards.py,
member_gates.py, field_gates.py, wait_fixes.py) on a board of SEVERAL members (Oliver; Dana, whose front agent is `dana-main`; Eli).

Covers: on an item whose member is Dana, each sentence that names the member an item is for names Dana and no other member (Oliver, the first member, is the one it used to name); a sentence with no item in
hand (tell_him, draft, the box refusal, the sibling pointer of a create) says "the item's member"; the same sentences on an item of Eli name Eli.
tests/write_check_names_scenario.py pins the same sentences on a board of one.

    tests/run-suite write_check_names  → exit 0 / 1"""
    import os, sys
    SCR = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, SCR)
    import _write_check_names as W
    T = W.setup(True, "wcmembers-")
    from stackshot.core import members as M
    fails = []; n_checks = [0]
    def check(name, cond, got=None):
        n_checks[0] += 1
        if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:900]}" if got is not None else ""))

    check("three members", [p.name for p in M.members()] == ["Oliver", "Dana", "Eli"])
    dana, eli = W.collect("Dana"), W.collect("Eli")
    if "--dump" in sys.argv:
        for k, v in dana.items(): print(f"    {k!r}: {v!r},")
        sys.exit(0)
    NO_ITEM = ("sibling pointer, create", "tell_him without his words", "draft is not a string", "box refusal", "long link, no item")      # no item in hand: "the item's member"
    OWNER_RULE = ("long wait without his words", "retired state route", "cap words: another member's entry", "cap words: an entry that parks nothing", "cap words: not his kind of entry",
                  "cap words: a GitHub entry without its id", "cap words: a button that parks nothing", "quote source, board answer")      # a rule only the first member's words satisfy (member_gates.owners): the sentence names the first member, on every item
    NAMES_NONE = ("a member's step names none",)      # the item has no member yet: the refusal lists the members and gives `<member>: …` as the form
    LISTS = ("(Oliver, Dana, Eli)", "<one of Oliver, Dana, Eli>")      # the one place a refusal lists every member
    for k, v in dana.items():
        check(f"{k}: ran and said something", not v.startswith(("ERROR", "NOT REFUSED")), v)
        for lst in LISTS: v = v.replace(lst, "<members>")
        if k in OWNER_RULE:
            check(f"{k}: the owner rule names the first member, not the item's", "Oliver" in v and "Dana" not in v.replace("Eli's, not", "") and "Dana's" not in v, v)
        elif k in NAMES_NONE:
            check(f"{k}: names no member but the list, gives <member>: as the form", "<member>: …" in v and not any(n in v for n in ("Oliver", "Dana", "Eli")), v)
        elif k in NO_ITEM:
            check(f"{k}: says the item's member, names no member", "the item's member" in v and not any(n in v for n in ("Oliver", "Dana", "Eli")), v)
        else:
            check(f"{k}: names Dana, the item's member, and no other", "Dana" in v and "Oliver" not in v and "Eli" not in v, v)
    for k, v in eli.items():
        for lst in LISTS: v = v.replace(lst, "<members>")
        if k not in NO_ITEM and k not in OWNER_RULE and k not in NAMES_NONE:
            check(f"{k}: on an item of Eli's, names Eli", "Eli" in v and "Oliver" not in v and "Dana" not in v, v)
    # an option says what happens: the member asked reads the card, so their name as its subject reads as some third person, and no person's name means an account
    from stackshot.model import decision_gates as DG
    def hits(label, line, ask=""):
        return DG._actor_note({"ask": ask, "options": [{"label": label, "line": line, "recommended": True}, {"label": "Wait", "line": "Hold a week.", "recommended": False}]}, ask=False)
    ME = "Oliver"      # nobody is named in the Decide part, so the first member is asked
    for line in [f"{ME} connects on the Acme workspace", f"Connect, then {ME} approves it", f"Wait until {ME} answers", f"{ME}: connect it", f"Ship it; {ME.lower()} checks it", f"{ME}\uc774 \uc5f0\uacb0", f"{ME} \ub2d8\uc774 \uc5f0\uacb0", f"{ME}\ub294 \ud655\uc778"]:
        lab, lab2 = hits("Connect it", line), hits(line, "Pat acts")
        check(f"actor: \"{line}\" names the member asked as the one who acts", f"names {ME} as the one who acts" in lab and f"names {ME} as the one who acts" in lab2 and lab.count("(note:") == 1, (lab, lab2))
    for line in ["Pat connects the Acme workspace", f"Pat asks {ME} first", f"Send {ME} the link", f"{ME}'s calendar stays as it is", f"{ME} and Pat stay listed", f"The {ME}son account stays", f"Reply \"{ME} agrees\" to Pat", f"Pat\uc774 {ME}\uc5d0\uac8c \ubcf4\ub0c4", "Dana connects it"]:
        check(f"actor: \"{line}\" is no hit for the member asked", hits("Pat ships", line) == "", hits("Pat ships", line))
    of_dana = "Decide: Dana: which \u00b7 Recommend: Connect"
    check("actor: the member asked is the one the Decide part names, so another member's name is theirs to use",
          "names Dana as the one who acts" in hits("Connect", "Dana connects it", of_dana) and hits("Connect", f"{ME} connects it", of_dana) == "", (hits("Connect", "Dana connects it", of_dana), hits("Connect", f"{ME} connects it", of_dana)))
    for line in [f"Sign in with {ME}'s account", "Use Dana\u2019s ChatGPT account", f"Use the {ME} account", f"{ME} \uacc4\uc815 \uc0ac\uc6a9", f"{ME}\uc758 \uacc4\uc815 \uc0ac\uc6a9"]:
        res = hits("Connect it", line)
        check(f"actor: \"{line}\" names an account by a person's name", "name the service and the sign-in" in res and res.count("(note:") == 1, res)
    for line in ["Sign in to the ChatGPT account dana@example.com", f"Use {ME}'s account dana@example.com on ChatGPT", f"Read {ME}'s reply about the account"]:
        check(f"actor: \"{line}\" is no hit for an account", "name the service and the sign-in" not in hits("Connect it", line), hits("Connect it", line))
    # three phrasings the option translation gets wrong in Korean, whoever the subject is: the note names a wording it gets right
    for line, want in [("web-builder holds Notion", "leaves Notion alone"), ("Dana holds Slack for now.", "leaves Slack alone"), ("Pat holds the Acme workspace until Friday.", "leaves the Acme workspace alone"),
                       ("Pat and Dana hold Google Drive", "leaves Google Drive alone"), ("Holds Notion", "leaves Notion alone"),
                       ("web-builder connects on Notion", "does the connecting in Notion"), ("Dana connects on the Acme workspace.", "does the connecting in the Acme workspace"), ("Pat and Dana connect on Slack", "does the connecting in Slack"),
                       ("web-builder makes the connector and adds it in Claude.", "adds the key to Claude"), ("Add it into the Acme workspace", "adds the key to the Acme workspace")]:
        as_line, as_label = hits("Connect it", line), hits(line, "Pat acts")
        check(f"actor: \"{line}\" names the wording that translates right", want in as_line and want in as_label and as_line.count("(note:") == 1, (as_line, as_label))
    for line in ["Dana holds the signing keys", "Dana holds Google keys", "web-builder holds the release until the check passes", "Pat holds Friday for the review", "Pat holds Monday's slot", "Dana holds the Acme admin role",
                 "web-builder holds the Notion token", "Pat holds the Slack licence", "The page holds the full list", "web-builder holds off until Friday", "Dana holds a lock on the file", "web-builder holds PR 12",
                 "Pat holds Alex's seat", "Hold Slack", "Hold the release", "Connect on the workspace", "Dana connects on Monday", "Dana connects on the first run", "web-builder connects the two boards",
                 "web-builder adds the key to Notion", "Pat adds it in March", "Reply \"we hold Notion\" to Pat", "Run `holds Notion`"]:
        check(f"actor: \"{line}\" is no hit for a phrasing", hits("Pat ships", line) == "", hits("Pat ships", line))
    print(("FAIL " + ", ".join(fails)) if fails else f"ok write_check_names_members ({n_checks[0]} checks)"); sys.exit(1 if fails else 0)


def part_one_member():
    # was tests/write_check_names_one_member_scenario.py
    """Scenario test for the refusals and notes of the write checks (service/gates.py, owner_words.py, update.py, model/decision_gates.py, draft.py, step_commands.py, model_guards.py,
member_gates.py, field_gates.py, wait_fixes.py) on a board of ONE member: every sentence that named the first member for an item reads exactly as it did before it named the item's member.
The old strings are pinned in tests/write_check_pins.py (written from the code of the commit before the change); tests/write_check_names_scenario.py covers a board of several.

    tests/run-suite write_check_names  → exit 0 / 1       (`tests/run-suite write_check_names --dump` prints what the code writes now, as the table of the pins)"""
    import os, sys
    SCR = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, SCR)
    import _write_check_names as W
    T = W.setup(False, "wcone-")
    from stackshot.core import members as M
    fails = []
    def check(name, cond, got=None):
        if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:900]}" if got is not None else ""))

    check("one member", [p.name for p in M.members()] == ["Oliver"])
    got = W.collect("Oliver")
    if "--dump" in sys.argv:
        for k, v in got.items(): print(f"    {k!r}: {v!r},")
        sys.exit(0)
    from write_check_pins import PINS
    check("every sentence is pinned", set(got) == set(PINS), sorted(set(got) ^ set(PINS)))
    for k, v in PINS.items(): check(f"{k}: reads as it always did", got.get(k) == v.replace("@B@", W.B), got.get(k))
    print(("FAIL " + ", ".join(fails)) if fails else f"ok write_check_names_one_member ({len(PINS)} pins)"); sys.exit(1 if fails else 0)


_parts.main(__file__, "write_check_names", [("members", part_members, []), ("one_member", part_one_member, [])])
