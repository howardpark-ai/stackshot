"""The members of a board: the one reader of the members config, the pass that writes the first person's name on the store, and the model's reading of a board of several members.

Each part below was a suite of its own; tests/_parts.py runs each in a child process of its own (a fresh interpreter, scratch folder and config), so no part sees another's state.

    tests/run-suite members_rules  -> exit 0 / 1"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _parts


def part_members_config():
    """Scenario test for the one reader of the members (stackshot/core/members.py) — made-up config files, a fresh process for each read, no store, no network.

Covers, for each way a config can name its members:
  * `[[members]]` set: the list is the members (name, aliases, several sign-in addresses for one person); the old keys beside it are not read for a person, and the start says so;
  * only the old keys (`[instance] owner`, `owner_aliases`, `[auth] allowed_emails`): one person, the aliases cleaned (no empty one, no repeat, never the name or `you`), every address that person's;
  * neither: one person called "the owner" with no alias and no address, a line of next opened by the word `the owner:` is no opener, `you:` is, and the start warns;
  * the answers: `person_of` (a name or an alias, any case, white space collapsed), `person_of_email` (the address as written: a different case is another address), `opener_person`,
    `names`, `names_cf`, `emails`, and the thin wrappers config.owner(), first_aliases(), owner_names(), opener_rx() that answer through it;
  * an alias written as a mover is the person: the same answer as the name (members.is_member);
  * a list that is refused (at the start, by a reload that keeps the running config, and by `doctor`): a duplicate name or alias without regard to case, a duplicate address, an entry with no name,
    a value that is no list of tables, and the table's first name `[[people]]` (no longer read);
  * the review lows: a name or alias with doubled or tab spaces matches the same person; a value that is no text (a number as a name, alias or address, an aliases or emails that is no list) is refused with its own
    line and never crashes the read; an address written twice in one entry says so (and is not read as a clash between members); the old key written as an empty list (`people = []`) is refused like the old
    table, at the start, by a reload and by doctor; doctor shows config.py's refusal lines whole only when each line opens as one (not a line that merely mentions [[members]]);
  * the members are as restart-only as the keys they replace: a reload that changes the list keeps the running one.

    tests/run-suite members_rules      -> exit 0 / 1"""
    import json, os, pathlib, re, socket, subprocess, sys

    SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
    import _scratch, _instance
    tmp = _scratch.mkdtemp(prefix="members-"); T = pathlib.Path(tmp)
    fails = []; ran = []
    def check(name, cond, got=None):
        ran.append(name)
        if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:700]}" if got is not None else ""))

    BASE = _instance.base_toml()
    for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"), ("fleet_names", f"{tmp}/names.tsv"), ("state", f"{tmp}/state"),
                     ("secrets", f"{tmp}/secrets"), ("session_links", f"{tmp}/sala"), ("project_touch", f"{tmp}/touch")):
        BASE, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', BASE); assert n == 1, key
    BASE, n = re.subn(r'(?m)^base_url = "[^"]*"', 'base_url = "http://127.0.0.1:9"', BASE); assert n == 1       # doctor's reachability checks go nowhere
    with socket.socket() as _s:
        _s.bind(("127.0.0.1", 0)); FREE_PORT = _s.getsockname()[1]
    BASE, n = re.subn(r"(?m)^port = 8020", f"port = {FREE_PORT}", BASE); assert n == 1
    (T / "secrets").mkdir(); (T / "secrets/oauth.env").write_text("", encoding="utf-8")        # a server box to doctor: it has an oauth.env (empty)


    def toml_list(xs) -> str:
        return json.dumps(list(xs), ensure_ascii=False)


    def config(label, owner=None, aliases=None, emails=None, members=()):
        """A config file under the run's folder: the example config with its person in the old keys, set as given (None: as the example has them), then one [[members]] table per dict of `members`."""
        text = _instance.as_old_keys(BASE)                                             # the example's person moved into the three old keys, its [[members]] table gone
        for key, val in (("owner", owner), ("owner_aliases", aliases), ("allowed_emails", emails)):
            if val is None:
                continue
            rendered = json.dumps(val, ensure_ascii=False) if isinstance(val, str) else toml_list(val)
            text, n = re.subn(rf"(?m)^{key} = .*$", lambda m: f"{key} = {rendered}", text, count=1); assert n == 1, key
        for p in members:
            text += "\n[[members]]\n" + "".join(f"{k} = {json.dumps(v, ensure_ascii=False)}\n" for k, v in p.items())
        path = T / f"{label}.toml"
        path.write_text(text, encoding="utf-8")
        return path


    def env_for(path):
        env = {k: v for k, v in os.environ.items() if not k.startswith("STACKSHOT_") and k not in ("BOARD_MCP_CONFIG", "BOARD_MCP_AUTH")}
        env.update(STACKSHOT_CONFIG=str(path), HOME=str(T / "home"), PYTHONDONTWRITEBYTECODE="1", STACKSHOT_PROC_NET=str(T / "procnet-none"))
        return env


    def run(path, code, *args):
        return subprocess.run([sys.executable, "-c", code, *args], capture_output=True, text=True, env=env_for(path), cwd=STACK, timeout=120)


    REPORT = r"""
import json, sys
from stackshot.core import config, members
from stackshot.model import model
probes = json.loads(sys.argv[1]); mails = json.loads(sys.argv[2]); lines = json.loads(sys.argv[3])
def name(p): return p.name if p else None
print(json.dumps({
    "members": [[p.name, list(p.aliases), list(p.emails), p.declared] for p in members.members()],
    "owner": config.owner(), "aliases": config.first_aliases(), "names": members.names(), "owner_names": config.owner_names(), "cf": sorted(members.names_cf()),
    "emails": members.emails(), "openers": config.owner_openers(),
    "of": {t: name(members.person_of(t)) for t in probes}, "is_member": {t: members.is_member(t) for t in probes},
    "mail": {m: name(members.person_of_email(m)) for m in mails},
    "line": {l: [name(members.opener_person(l)), bool(members.opener_rx().match(l)), bool(members.opener_rx(False).match(l))] for l in lines},
    "notes": config.notes(), "first": members.first().name,
}))
"""


    def report(path, probes=(), mails=(), lines=()):
        r = run(path, REPORT, json.dumps(list(probes)), json.dumps(list(mails)), json.dumps(list(lines)))
        if r.returncode != 0:
            return None, r
        return json.loads(r.stdout.strip().splitlines()[-1]), r


    PROBES = ["Pat", "pat", "  PAT ", "PJ", "pj", "パット", "Alex", "AE", "you", "You", "the owner", "Lee", "", "Pat Lee"]
    MAILS = ["pat@example.com", "pat2@example.com", "PAT@example.com", "Pat@Example.com", "a@example.com", "you@example.com", ""]
    LINES = ["Pat: take it", "pj: lowercase alias", "PJ: take it", "パット: 別の行", "Pat to review it", "PJ to review it", "you: take it", "You: take it", "YOU: shouted", "the owner: x",
             "the owner's step", "Alex: take it", "AE: take it", "Lee: take it", "ACME-1: x", "Pat approved it"]
    PAT = {"name": "Pat", "aliases": ["PJ", "パット", "pat", "you", " ", "Pat"], "emails": ["pat@example.com", "pat2@example.com"]}

    # ---- 1. [[members]] set: the list is the members
    d, r = report(config("list", emails=[], members=[PAT]), PROBES, MAILS, LINES)
    check("a [[members]] list of one loads", d is not None, r.stderr[-600:])
    if d:
        check("the person is the entry: name, the aliases cleaned (no empty, no repeat, never the name as written or `you`; a name in another case stays, as it always did), both addresses, declared",
              d["members"] == [["Pat", ["PJ", "パット", "pat"], ["pat@example.com", "pat2@example.com"], True]], d["members"])
        check("config.owner() is the first person's name, first_aliases() its aliases, owner_names() the name then the aliases", d["owner"] == "Pat" and d["aliases"] == ["PJ", "パット", "pat"] and d["owner_names"] == ["Pat", "PJ", "パット", "pat"] and d["first"] == "Pat", d)
        check("person_of: the name and an alias in any case and with white space around, nothing else (no `you`, no other name, no empty text, no longer name)",
              d["of"] == {"Pat": "Pat", "pat": "Pat", "  PAT ": "Pat", "PJ": "Pat", "pj": "Pat", "パット": "Pat", "Alex": None, "AE": None, "you": None, "You": None, "the owner": None, "Lee": None, "": None, "Pat Lee": None}, d["of"])
        check("an alias written as a mover is the person, as the name is (members.is_member)", d["is_member"] == {t: (v is not None) for t, v in d["of"].items()}, d["is_member"])
        check("person_of_email: either address of the person, as written (another case is another address), none for a stranger or empty",
              d["mail"] == {"pat@example.com": "Pat", "pat2@example.com": "Pat", "PAT@example.com": None, "Pat@Example.com": None, "a@example.com": None, "you@example.com": None, "": None}, d["mail"])
        check("emails() lists the addresses in the order written", d["emails"] == ["pat@example.com", "pat2@example.com"], d["emails"])
        check("names_cf() holds the casefolded names", d["cf"] == sorted(["pat", "pj", "パット"]), d["cf"])
        check("owner_openers() is the aliases with `you` after the first", d["openers"] == ["PJ", "you", "パット", "pat"], d["openers"])
        L = d["line"]
        check("opener_person: `<name>:`, `<alias>:` (as written) and `<name> to` are the person's; `you:` and `You:` too, and the person is the first", all(L[l][0] == "Pat" for l in ("Pat: take it", "PJ: take it", "パット: 別の行", "Pat to review it", "PJ to review it", "you: take it", "You: take it")), L)
        check("…and no other line is: a lowercase alias, `YOU:`, `the owner:`, the owner's, another name, a ticket, a sentence", all(L[l][0] is None for l in ("pj: lowercase alias", "YOU: shouted", "the owner: x", "the owner's step", "Alex: take it", "AE: take it", "Lee: take it", "ACME-1: x", "Pat approved it")), L)
        check("the opener regex agrees with opener_person (with `to`), and without `to` a `<name> to …` line is not an opener", all(v[1] == (v[0] is not None) for v in L.values()) and L["Pat to review it"][2] is False and L["Pat: take it"][2] is True, L)
        check("with only [[members]] set (the example's placeholder owner and no old address beside it), notes() has no no-owner line and no both-set line", not [n for n in d["notes"] if "[[members]]" in n or "has no owner" in n], d["notes"])

    # ---- 1b. white space inside a configured name or alias is collapsed like the text asked about
    d, r = report(config("inner-space", members=[{"name": "Pat  Lee", "aliases": ["P\tJ", "Q  R"]}]), ["Pat Lee", "pat   lee", "Pat\tLee", "  PAT LEE ", "P J", "p\t\tj", "q r", "PJ", "Pat", "Pat Lee Jr"])
    check("an inner-space config loads", d is not None, r.stderr[-600:])
    if d:
        check("person_of: a name or an alias written with doubled or tab spaces matches the same person as the text with single spaces (any case), and no other text",
              d["of"] == {"Pat Lee": "Pat Lee", "pat   lee": "Pat Lee", "Pat\tLee": "Pat Lee", "  PAT LEE ": "Pat Lee", "P J": "Pat Lee", "p\t\tj": "Pat Lee", "q r": "Pat Lee", "PJ": None, "Pat": None, "Pat Lee Jr": None}, d["of"])

    # ---- 2. only the old keys: a list of one
    d, r = report(config("old", owner="Alex", aliases=["AE", " ", "Alex", "You", "AE", "オリバー"], emails=["a@example.com", "b@example.com"]), PROBES, MAILS, LINES)
    check("the old keys load", d is not None, r.stderr[-600:])
    if d:
        check("one person from owner, owner_aliases (cleaned) and allowed_emails (all the addresses are that person's)",
              d["members"] == [["Alex", ["AE", "オリバー"], ["a@example.com", "b@example.com"], True]], d["members"])
        check("the answers are the old keys' answers: owner(), first_aliases(), the mover, the openers, the sign-in address",
              d["owner"] == "Alex" and d["aliases"] == ["AE", "オリバー"] and d["of"]["Alex"] == "Alex" and d["of"]["AE"] == "Alex" and d["of"]["Pat"] is None and d["mail"]["a@example.com"] == "Alex"
              and d["line"]["Alex: take it"][0] == "Alex" and d["line"]["AE: take it"][0] == "Alex" and d["line"]["you: take it"][0] == "Alex" and d["line"]["Pat: take it"][0] is None, d)
        old = [n for n in d["notes"] if n.startswith("[instance] owner, owner_aliases and [auth] allowed_emails are old keys")]
        check("with the old keys only, notes() says once that they are old keys and names [[members]] (name, aliases, emails); no other member note", len(old) == 1 and "[[members]]" in old[0]
              and "name, aliases and emails" in old[0] and not [n for n in d["notes"] if ("[[members]]" in n and n not in old) or "has no owner" in n], d["notes"])

    # ---- 3. both set: the list wins, the old keys are not read for a person, and the start says so
    d, r = report(config("both", owner="Alex", aliases=["AE"], emails=["a@example.com"], members=[PAT]), PROBES, MAILS, LINES)
    check("a config with both loads", d is not None, r.stderr[-600:])
    if d:
        check("the list is the members: the old owner, alias and address are nobody's", d["owner"] == "Pat" and d["of"]["Alex"] is None and d["of"]["AE"] is None and d["mail"]["a@example.com"] is None and d["mail"]["pat@example.com"] == "Pat", d)
        check("notes() says the old keys are not read for a person", any(n.startswith("[[members]] is set, so [instance] owner") for n in d["notes"]), d["notes"])
        check("…and does not also tell it to write [[members]]", not [n for n in d["notes"] if "are old keys" in n], d["notes"])

    # ---- 4. neither: the placeholder
    d, r = report(config("none", owner="", aliases=[], emails=[]), PROBES + ["The Owner"], MAILS, LINES)
    check("a config that names nobody loads", d is not None, r.stderr[-600:])
    if d:
        check("one placeholder person: the name `the owner`, no alias, no address, not declared", d["members"] == [["the owner", [], [], False]], d["members"])
        check("owner() says `the owner`; names() (the free-text matchers) has no name, names_cf() (the stored mover) has it", d["owner"] == "the owner" and d["names"] == [] and d["owner_names"] == [] and d["cf"] == ["the owner"], d)
        check("a mover `the owner` (any case) is the person, as before; nothing else is", d["of"]["the owner"] == "the owner" and d["of"]["Pat"] is None and d["is_member"]["the owner"] is True and d["is_member"]["Alex"] is False, d["of"])
        check("`the owner:` and `the owner's` are no opener, `you:` is (the placeholder is the person), and no address signs in", d["line"]["the owner: x"][0] is None and d["line"]["the owner's step"][0] is None and d["line"]["you: take it"][0] == "the owner" and not any(d["mail"].values()), d["line"])
        check("notes() warns that the board names its person by a placeholder", any("has no owner" in n for n in d["notes"]), d["notes"])
    d, r = report(config("placeholder-word", aliases=[]), ["the owner", "Pat"], ["you@example.com"], ["the owner: x", "you: x"])
    check("the example's own `owner = \"the owner\"` is the placeholder too, and its address signs in", d is not None and d["owner"] == "the owner" and d["of"]["the owner"] == "the owner" and d["line"]["the owner: x"][0] is None
          and d["mail"]["you@example.com"] == "the owner", (d, r.stderr[-400:]))

    # ---- 5. several addresses and one person across both shapes
    d, _ = report(config("many-mail", members=[{"name": "Pat", "emails": [f"p{i}@example.com" for i in range(5)]}]), [], [f"p{i}@example.com" for i in range(5)] + ["p5@example.com"])
    check("five addresses are one person's; a sixth is nobody's", d is not None and all(d["mail"][f"p{i}@example.com"] == "Pat" for i in range(5)) and d["mail"]["p5@example.com"] is None and len(d["emails"]) == 5, d and d["mail"])
    d, _ = report(config("no-mail", members=[{"name": "Pat"}]))
    check("a person with no alias and no address is valid: nobody signs in as them", d is not None and d["members"] == [["Pat", [], [], True]] and d["emails"] == [], d and d["members"])

    # ---- 6. what is refused, at the start
    def refused(label, members, expect, **old):
        path = config(label, members=members, **old)
        r = run(path, "import stackshot.core.config")
        last = r.stderr.strip().splitlines()[-1] if r.stderr.strip() else ""
        check(f"start refuses {label}: it ends, and says why", r.returncode != 0 and all(e in r.stderr for e in expect), (r.returncode, r.stderr[-600:]))
        return path, r, last

    two = [PAT, {"name": "Lee", "aliases": ["LL"], "emails": ["lee@example.com"]}]
    p_more = config("more-than-one", members=two)       # stage 5: a list of more than one member starts (the one-member refusal of stage 2 is gone)
    r = run(p_more, "import stackshot.core.config")
    check("start serves a list of two members: it does not end, and says nothing of 'more than one'", r.returncode == 0 and "more than one member" not in r.stderr, (r.returncode, r.stderr[-400:]))
    refused("dup-name", [{"name": "Pat"}, {"name": "pat"}], ['"pat" is already the name or an alias of entry 1'])
    refused("dup-alias", [{"name": "Pat", "aliases": ["PJ"]}, {"name": "Lee", "aliases": ["pj"]}], ['entry 2: "pj" is already the name or an alias of entry 1'])
    refused("alias-is-name", [{"name": "Pat", "aliases": ["LEE"]}, {"name": "Lee"}], ['entry 2: "Lee" is already the name or an alias of entry 1'])
    refused("dup-address", [{"name": "Pat", "emails": ["x@example.com"]}, {"name": "Lee", "emails": ["x@example.com"]}], ['entry 2: the address "x@example.com" is already entry 1\'s'])
    refused("no-name", [{"aliases": ["PJ"]}], ["[[members]] entry 1 has no name"])
    refused("blank-name", [{"name": "  "}], ["[[members]] entry 1 has no name"])
    path = T / "not-tables.toml"; path.write_text('members = ["Pat"]\n' + _instance.as_old_keys(BASE), encoding="utf-8")
    r = run(path, "import stackshot.core.config")
    check("start refuses a `members` that is no list of tables", r.returncode != 0 and "[[members]] is not a list of tables" in r.stderr, r.stderr[-400:])
    # the table's first name is no longer read: a config that still has it is refused, and the line says what to do
    path = T / "old-table.toml"; path.write_text('[[people]]\nname = "Pat"\n' + _instance.as_old_keys(BASE), encoding="utf-8")
    r = run(path, "import stackshot.core.config")
    check("start refuses a config that still has [[people]], and says it is now [[members]]", r.returncode != 0 and "[[people]] is now [[members]]" in r.stderr, r.stderr[-400:])
    # the old key written as an empty list is the old table all the same
    path = T / "old-key-empty.toml"; path.write_text('people = []\n' + _instance.as_old_keys(BASE), encoding="utf-8")
    r = run(path, "import stackshot.core.config")
    check("start refuses `people = []` (the old key as an empty list) like the old table, with the same line", r.returncode != 0 and "[[people]] is now [[members]]" in r.stderr and "Traceback" not in r.stderr, r.stderr[-400:])
    # a value that is no text: told with its own line, never coerced, dropped or a crash
    NOT_TEXT = [
        ("name-number", [{"name": 5}], ["[[members]] entry 1: name is not text (a number)"]),
        ("name-list", [{"name": ["Pat"]}], ["[[members]] entry 1: name is not text (a list)"]),
        ("alias-number", [{"name": "Pat", "aliases": ["PJ", 7]}], ["[[members]] entry 1: aliases item 2 is not text (a number)"]),
        ("alias-not-list", [{"name": "Pat", "aliases": "PJ"}], ["[[members]] entry 1: aliases is not a list (text)"]),
        ("email-bool", [{"name": "Pat", "emails": ["pat@example.com", True]}], ["[[members]] entry 1: emails item 2 is not text (true or false)"]),
        ("email-not-list", [{"name": "Pat", "emails": "pat@example.com"}], ["[[members]] entry 1: emails is not a list (text)"]),
    ]
    for label, members, expect in NOT_TEXT:
        refused(f"not-text-{label}", members, expect)
    refused("not-text-two-faults", [{"name": 5, "aliases": [1], "emails": [2]}], ["entry 1: name is not text (a number)", "entry 1: aliases item 1 is not text (a number)", "entry 1: emails item 1 is not text (a number)"])
    refused("dup-github", [{"name": "Pat", "github": "Pat-GH"}, {"name": "Lee", "github": "pat-gh"}], ['the GitHub login "pat-gh" is already entry 1\'s'])
    refused("github-number", [{"name": "Pat", "github": 5}], ["entry 1: github is not text (a number)"])
    PROBE_PROBLEMS = r"""
import json, sys
from stackshot.core import members
cases = json.loads(sys.argv[1]); out = {}
for k, listed in cases.items():
    cfg = {"members": listed}
    out[k] = {"problems": members.problems(cfg), "built": [[p.name, list(p.aliases), list(p.emails)] for p in members.build(cfg)]}
print(json.dumps(out))
"""
    r = run(config("probe-ok", members=[PAT]), PROBE_PROBLEMS, json.dumps({label: members for label, members, _ in NOT_TEXT}))
    try:
        probed = json.loads(r.stdout.strip().splitlines()[-1])
    except Exception:
        probed = None
    check("members.problems and members.build answer for every value that is no text without raising: one line per fault, and the list still builds", probed is not None and all(probed[l]["problems"] and probed[l]["built"] for l, _, _ in NOT_TEXT), (probed, r.stderr[-400:]))
    check("a value that is no text has its own line and is not reported as a duplicate or a missing name", probed is not None and all(len(probed[l]["problems"]) == 1 and "is not" in probed[l]["problems"][0] for l, _, _ in NOT_TEXT), probed)
    # an address written twice inside one entry
    _, r, last = refused("dup-address-one-entry", [{"name": "Pat", "emails": ["x@example.com", "y@example.com", "x@example.com"]}], ['entry 1: the address "x@example.com" is written twice in its emails (keep it once)'])
    check("…and the line is its own: it does not read as a clash between two members", "is already entry" not in r.stderr and "lists more than one member" not in r.stderr, r.stderr[-400:])
    d, r = report(config("empty-list", owner="Alex", emails=["a@example.com"]))
    check("no [[members]] table at all is the old keys, not a refusal", d is not None and d["owner"] == "Alex", r.stderr[-300:])

    # ---- 7. a reload keeps the running config on a refusal, and the list is restart-only
    RELOAD = r"""
import json, pathlib, sys
from stackshot.core import config, members
path = pathlib.Path(sys.argv[1]); good = path.read_text(encoding="utf-8"); out = {}
out["before"] = members.first().name
path.write_text(sys.argv[2] and pathlib.Path(sys.argv[2]).read_text(encoding="utf-8"), encoding="utf-8")
out["refused"] = config.reload(); out["after_refused"] = [p.name for p in members.members()]
path.write_text(pathlib.Path(sys.argv[3]).read_text(encoding="utf-8"), encoding="utf-8")
out["changed"] = config.reload(); out["after_changed"] = [p.name for p in members.members()]; out["pending"] = list(config.PENDING)
print(json.dumps(out))
"""
    good = config("reload-good", members=[PAT]); other = config("reload-other", members=[{"name": "Sam", "emails": ["sam@example.com"]}])
    r = run(good, RELOAD, str(good), str(p_more), str(other))
    try:
        out = json.loads(r.stdout.strip().splitlines()[-1])
    except Exception:
        out = None
    check("a reload to a list of two is no refusal (stage 5) and the running members stay until a restart", out is not None and out["before"] == "Pat" and out["refused"] == [] and out["after_refused"] == ["Pat"], (out, r.stderr[-500:]))
    check("a reload to another single person is no live change: the running person stays and the change waits for a restart", out is not None and out["after_changed"] == ["Pat"] and "members" in out["pending"], out)

    # the old table and the old key as an empty list are refused by a reload too, and the running members stay
    old_table = T / "reload-old-table.toml"; old_table.write_text(_instance.as_old_keys(BASE) + '\n[[people]]\nname = "Pat"\n', encoding="utf-8")
    old_key = T / "reload-old-key.toml"; old_key.write_text('people = []\n' + _instance.as_old_keys(BASE), encoding="utf-8")
    for n, (label, bad) in enumerate((("[[people]]", old_table), ("`people = []`", old_key))):
        fresh = config(f"reload-good-{n}", members=[PAT])          # the script above rewrote `good` (it ends on the other person's file): each run starts from its own copy
        r = run(fresh, RELOAD, str(fresh), str(bad), str(other))
        try:
            out = json.loads(r.stdout.strip().splitlines()[-1])
        except Exception:
            out = None
        check(f"a reload to a config with {label} is refused (None), says it is now [[members]], and the running members stay", out is not None and out["refused"] is None and out["after_refused"] == ["Pat"] and "[[people]] is now [[members]]" in r.stderr + r.stdout, (out, r.stderr[-500:]))

    # ---- 8. doctor says the same, and counts the addresses of a list
    HOME = T / "home"; HOME.mkdir(exist_ok=True)
    r = subprocess.run([os.path.join(STACK, "bin", "stackshot"), "doctor", "--no-systemd"], capture_output=True, text=True, env=env_for(p_more), cwd=STACK, stdin=subprocess.DEVNULL, timeout=300)
    check("doctor on a list of two: the config line is no fault and counts the addresses of both", re.search(r"missing\s+config .*loads through config\.py", r.stdout) is None and "more than one member" not in r.stdout and re.search(r"ok\s+members' sign-in addresses: 3 address\(es\)", r.stdout) is not None, r.stdout[-700:] + r.stderr[-300:])
    r = subprocess.run([os.path.join(STACK, "bin", "stackshot"), "doctor", "--no-systemd"], capture_output=True, text=True, env=env_for(config("doctor-ok", members=[PAT])), cwd=STACK, stdin=subprocess.DEVNULL, timeout=300)
    check("doctor counts the sign-in addresses of a [[members]] list (two)", re.search(r"ok\s+members' sign-in addresses: 2 address\(es\)", r.stdout) is not None, r.stdout[-900:] + r.stderr[-300:])
    r = subprocess.run([os.path.join(STACK, "bin", "stackshot"), "doctor", "--no-systemd"], capture_output=True, text=True, env=env_for(config("doctor-old", owner="Alex", emails=["a@example.com"])), cwd=STACK, stdin=subprocess.DEVNULL, timeout=300)
    check("…and of the old key (one)", re.search(r"ok\s+members' sign-in addresses: 1 address\(es\)", r.stdout) is not None, r.stdout[-900:] + r.stderr[-300:])

    for label, bad in (("[[people]]", old_table), ("`people = []`", old_key)):
        r = subprocess.run([os.path.join(STACK, "bin", "stackshot"), "doctor", "--no-systemd"], capture_output=True, text=True, env=env_for(bad), cwd=STACK, stdin=subprocess.DEVNULL, timeout=300)
        check(f"doctor on a config with {label}: exit 1, the config line is missing and says it is now [[members]]", r.returncode == 1 and re.search(r"missing\s+config .*loads through config\.py", r.stdout) is not None and "[[people]] is now [[members]]" in r.stdout, r.stdout[-700:] + r.stderr[-300:])
    # doctor shows config.py's refusal lines whole only when every line opens as one of them
    REFUSALS = r"""
import json, sys
from stackshot import cli
print(json.dumps([cli.config_refusals_only(e) for e in json.loads(sys.argv[1])]))
"""
    cases = [["[[members]] entry 1 has no name"], ["[[members]] is not a list of tables: write one"], ["[[people]] is now [[members]]: rename the table"],
             ["[[members]] entry 2: the address \"a\" is already entry 1's", "[[members]] lists more than one member: keep one"],
             ["a note that mentions [[members]] in passing"], ["Traceback (most recent call last):", 'KeyError: "[[members]]"'], ["see [[members]] and [[people]] is now [[members]]"],
             ["[[members]] entry 1 has no name", "something else went wrong"], ["[[people]] is the old name"], []]
    r = run(good, REFUSALS, json.dumps(cases))
    try:
        shown = json.loads(r.stdout.strip().splitlines()[-1])
    except Exception:
        shown = None
    check("doctor's match: a refusal line opens `[[members]]` or `[[people]] is now [[members]]`; a line that only mentions the table, a traceback, a mixed set and no line are not shown whole",
          shown == [True, True, True, True, False, False, False, False, False, False], (shown, r.stderr[-400:]))

    # ---- 9. no other module reads the three keys for a person
    leaks = []
    for p in sorted(pathlib.Path(STACK, "stackshot").rglob("*.py")):
        rel = p.relative_to(STACK).as_posix()
        if rel in ("stackshot/core/members.py", "stackshot/core/config.py", "stackshot/cli.py"):         # the reader, the config's own key tables and notes, and the setup command that writes the keys
            continue
        for i, line in enumerate(p.read_text(encoding="utf-8").splitlines(), 1):
            if re.search(r"""\(\s*["']instance["']\s*,\s*["']owner(_aliases)?["']|\(\s*["']auth["']\s*,\s*["']allowed_emails["']|\[["']allowed_emails["']\]|\[["']owner_aliases["']\]""", line):
                leaks.append(f"{rel}:{i}")
    check("no module but members.py (and config.py's own tables, cli.py's setup) reads [instance] owner, owner_aliases or [auth] allowed_emails", not leaks, leaks)

    print(f"{len(ran) - len(fails)} of {len(ran)} checks passed")
    sys.exit(1 if fails else 0)



def part_members_migrate():
    """Scenario test for the members pass: the first person's name written on what the store holds without one (stackshot/waits/members_pass.py, the ops members and unmembers of the migration route in the server,
tools/members_migrate.py) — fixture data, no live store written, no network, no server socket.

A board that serves one person stores no name on his answers: a record with no `by` reads as the first person (`members.recorded_by`), and a decision that names nobody is his by default. The pass writes that
reading down, open and closed items alike: `by` on every stored answer that has none; on an open item, a decision with no stored mover gets the first person stored as its mover, and a `you:` line of `next`
gets the name where reading it makes no difference. One History line per changed item; no clock moves, nobody is told. The server refuses an item that would read differently, and an item whose `you:` line
would read differently with the name in its place keeps the line and is listed.

  1  plan_pure        members_pass.plan_for and its parts for each stored form: answers, a decision's mover, a `you:` line (with its writer pair and stored step), the placeholder first person
  2  dry_run          the route's dry run writes no file and answers the keys before and after, the form and the History line
  3  write            only answers, mover, next and its pairs, steps and the stall log move; clocks, writer, status, needs, project and the files' times stay; one History line each; nobody is told
  4  idempotent       a second pass answers `same` (or `kept`) and rewrites no file; the series-end check reads "items the pass would write: 0"
  5  one_person       the readings of an item (the pass's own reading, the model) are the same before and after on a board of one person; the one change is the stored mover's `mover_explicit`
  6  authorship       an unapplied or half-applied store reads each answer as the same person as an applied one, with one person and with two
  7  refusal          an item whose reading would change, or whose answer would read as another person's, is refused and left byte for byte
  8  script           tools/members_migrate.py: --apply asks for the plan first, backs up every touched file byte for byte and writes the undo file before the first write; --plan and a re-plan refuse when the store
                      moved; --undo puts the keys back and keeps what a later save changed; twice is a no-op; the dry run over a copy writes nothing live
  9  gate             refused while [model] migration is off, for a sender or machine outside the lists, for a body naming another key, for an undo entry naming a key the pass does not write
  10 review lows      a closed item that holds a decision is stamped on its answers alone (its mover, stored or not, stays); a plan file edited after the dry run is refused on --apply with nothing written;
                      the unfinished pass of the earlier run folder (`people-run`) is named when the run folder is the default one, and not otherwise
  11 run folder       stackshot/tools/pass_runs.py: dates for a person, the run folder's lock, which old pass folders are pruned, which undo files are refused or still unfinished

    tests/run-suite members_rules        -> exit 0 / 1"""
    import argparse, contextlib, copy, dataclasses, io, json, logging, os, pathlib, re, subprocess, sys, time
    SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
    import _scratch, _instance, _midnight
    tmp = _scratch.mkdtemp(prefix="membersmig-"); T = pathlib.Path(tmp)


    def mk_toml(root):
        """A config whose every path is inside `root`, with no GitHub mirror and no commit."""
        t = _instance.apply(_instance.base_toml(), owner=True)
        t = t.replace('session_links = "~/.local/state/salamander/fleet"', 'session_links = ""', 1); assert 'session_links = ""' in t
        for key, val in (("repo", root), ("store", f"{root}/store"), ("markdown", f"{root}/board.md"), ("brain", f"{root}/brain"),
                         ("state", f"{root}/state"), ("secrets", f"{root}/secrets"), ("project_touch", f"{root}/touch"), ("rules", f"{root}/RULES.md"), ("timezone", "Asia/Dubai")):
            t, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', t); assert n == 1, key
        t, n = re.subn(r'(?m)^prefixes = .*$', 'prefixes = ["[work] ", "[home] "]', t); assert n == 1
        t, n = re.subn(r'(?m)^git = true', 'git = false', t, count=1); assert n == 1
        t, n = re.subn(r'(?m)^transcripts = .*$', f'transcripts = ["{root}/no-such-root", "{root}/transcripts"]', t); assert n == 1
        t, n = re.subn(r"(?m)^require_marks = true", "require_marks = false", t); assert n == 1
        return t


    (T / "stackshot.toml").write_text(mk_toml(tmp), encoding="utf-8")
    (T / "RULES.md").write_text("# rules\n\n" + "- a rule the connector serves, long enough to count as a rulebook.\n" * 20, encoding="utf-8")
    os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off", STACKSHOT_FLEET_DIR=f"{tmp}/fleet"); os.environ.pop("STACKSHOT_URL", None)
    for d in ("store/a", "store/g", "fleet/a", "state/anchors", "brain/projects", "transcripts/-home-x"): (T / d).mkdir(parents=True)
    NAMES = ("home-owner", "home-stew", "team-back", "home-front", "home-other")
    U = {n: f"00000000-0000-4000-8000-00000000000{i}" for i, n in enumerate(NAMES, 1)}
    _midnight.wait_out("Asia/Dubai")      # a local midnight inside the run would move the "today" the checks read: start on the far side of one that is close
    now0 = time.time()
    DAY = 86400.0
    (T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "testbox", "claude": "1.0.0"}))
    (T / "fleet/a/sessions.json").write_text(json.dumps({u: {"name": n, "machine": "a"} for n, u in U.items()}))
    (T / "store/projects.json").write_text(json.dumps({"pages": {"projects/alpha": {"title": "Alpha", "name": "Alpha", "org": "home", "tags": [], "type": "project",
                                                                                    "session": "home-stew", "status": "active", "board": [], "board_open": 0,
                                                                                    "agents": {"home-front": "the front", "team-back": "the back", "home-other": "the other"},
                                                                                    "back_agents": {"team-back": "the back", "home-other": "the other"}}}}))
    (T / "brain/projects/alpha.md").write_text("---\ntitle: Alpha\ndisplay-name: home-stew\nagents:\n  home-front: the front\n  background:\n    team-back: the back\n    home-other: the other\n---\n\n# Alpha\n")
    (T / "store/next-id").write_text("900"); (T / "store/anchors.json").write_text("{}")
    DESC = "- A thing\n- It lives here\n- Done when done"
    ASK = "Decide: whether to ship · Recommend: yes · Stakes: none either way · By: no date"
    OPTS = [{"label": "Wait", "line": "Wait for the next release", "recommended": False}, {"label": "Ship", "line": "Ship it now as it is", "recommended": True},
            {"label": "Drop", "line": "Drop the feature", "recommended": False}]
    BACK = "team-back"
    OWN = "Oliver"
    SENDER = "falcon-engineer"
    fails = []; ran = []
    def check(name, cond, got=None):
        ran.append(name)
        if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:900]}" if got is not None else ""))

    sys.path.insert(0, STACK); sys.path.insert(0, os.path.join(STACK, "tools")); logging.disable(logging.INFO)
    from stackshot.web import server, wiring; from stackshot.web.tools import anchors as _wt_anchors; from stackshot.web.tools import route as _wt_route
    from stackshot.waits import watchers as WK_, stall as STALL, members_pass as PP; from stackshot.model import model as _model, nextlines as _nl, steps as _steps
    from stackshot.core import members as _members
    from stackshot.tools import members_migrate as PM; from stackshot.tools import stamp_phase as SP
    from stackshot.service import stamp as stamp_svc
    from stackshot.service import retire_passes as retire_svc
    HOST = stamp_svc.PassHost(server, stamp_svc, retire_svc, wiring.PASS_NAMES)   # the `S` of the pass: the server module, then the stamp and retire modules that own the names it reads
    from stackshot.web.routes import client_api as _rt_client
    import stackshot.core.config as _cfg_
    from stackshot.web import publish as _web_publish
    from stackshot.web import page_debts as _web_page_debts
    from stackshot.service import telling
    _web_publish._publish = _wt_anchors._publish = _wt_route._publish = lambda: None
    _web_page_debts._owing_note = lambda debtor: ""
    sent = []
    telling.tell_woken = lambda gid, owner, note, tag="wake": sent.append((gid, owner, note))
    telling.front_sender = lambda who: False
    (T / "state/waiting.json").write_text(json.dumps({"baseline": now0 - 100 * DAY, "seen": {}, "reported": []}))
    CFGM = _cfg_.CFG.setdefault("model", {})
    CFGM.update(guards=True, watchers=True, pause=False, one_mover=True, handoff=True, switchover=False, migration=False)
    ZONE_OFFSET = 4 * 3600      # the instance zone is Asia/Dubai: UTC+4, no daylight saving
    day = lambda n: time.strftime("%Y-%m-%d", time.gmtime(now0 + n * DAY + ZONE_OFFSET))
    OLIVER = _members.first(); PAT = _members.Person("Pat", (), ("pat@example.org",))
    check("0 the fixture: one person, Oliver", [p.name for p in _members.members()] == ["Oliver"] and OLIVER.name == "Oliver" and not OLIVER.placeholder, _members.members())

    OLD = now0 - 10 * DAY
    def put(i, status="open", letter="g", description=DESC, **meta):
        """An item file as a board of one person stores it: no `by` on an answer, no stored mover on a decision."""
        base = {"owner": U["home-front"], "project": "projects/alpha", "next": "team-back: do the thing"}
        base.update(meta)
        p = T / f"store/{letter}/{i}.json"
        with open(p, "w", encoding="utf-8") as f:
            json.dump({"id": str(i), "subject": f"[home] item {i}", "description": description, "status": status, "updated": OLD, "state_updated": OLD, "confirmed": OLD, "metadata": base}, f, ensure_ascii=False, indent=1)
        os.utime(p, (OLD, OLD))
    def raw(i, letter="g"): return json.loads((T / f"store/{letter}/{i}.json").read_text())
    def mt(i, letter="g"): return raw(i, letter)["metadata"]
    def bytes_of(i, letter="g"): return (T / f"store/{letter}/{i}.json").read_bytes()
    def snapshot(): return {p.name: p.read_bytes() for p in sorted((T / "store/g").glob("*.json"))}
    def times(): return {p.name: p.stat().st_mtime_ns for p in sorted((T / "store/g").glob("*.json"))}
    BOARD = "board" + "#"      # a board id is built at run time, never written as a literal
    ANS = lambda n, **kw: {"ts": now0 - n * 3600, "kind": "pick", "choice": "Wait", "text": "", "via": "web", **kw}
    DECIDE = dict(needs=["decision"], ask=ASK, options=OPTS, next="Oliver: decide")
    YOU = "you: send the form"
    CASES = {
        1:  ("a decision, no mover, answers with no `by`, a `by` and a blank one",  dict(DECIDE, answers=[ANS(1), ANS(2, by="Pat"), ANS(3, by="  ")])),
        2:  ("a decision whose mover is stored as the first person",                dict(DECIDE, mover=OWN, answers=[ANS(1)])),
        3:  ("a decision whose mover is stored as an agent",                        dict(DECIDE, mover=BACK, answers=[ANS(1)])),
        4:  ("an item waiting on an agent for a date",                              dict(needs=[BACK], wait_kind="time", until=day(3), answers=[ANS(1)])),
        5:  ("a decision answered once",                                  dict(DECIDE, answers=[ANS(1)])),
        6:  ("a next that opens with `you:`",                                       dict(next=YOU)),
        7:  ("a next that opens with the first person's name, an answer with `by`", dict(next="Oliver: review it", answers=[ANS(1, by="Oliver")])),
        8:  ("answers that all carry a `by`",                                       dict(answers=[ANS(1, by="Pat")])),
        9:  ("an empty list of answers",                                            dict(answers=[])),
        10: ("a decision with no answers",                                          dict(DECIDE)),
        11: ("a mail tick with no `by`",                                            dict(needs=[BACK], answers=[ANS(1, kind="tick", via="mail")])),
        13: ("a closed item with no answers",                                       None),
        15: ("`you:` on two lines of a longer next",                                dict(next="you: first\nteam-back: second\nyou: third")),
    }
    CLOSED = {12: dict(outcome="done", reason="it worked", answers=[ANS(1), ANS(2, kind="note", text="a word")]),
              13: dict(outcome="done", reason="it worked"),
              14: dict(outcome="done", reason="it worked", answers=[ANS(1, by="Pat")])}
    def fixtures():
        for p in (T / "store/g").glob("*.json"): p.unlink()
        for i, (_w, m) in CASES.items():
            if m is not None: put(i, **m)
        for i, m in CLOSED.items(): put(i, status="completed", **m)
    fixtures()
    OPEN = [i for i, (_w, m) in CASES.items() if m is not None]
    ALL = sorted(OPEN + list(CLOSED))
    WRITES = (1, 2, 3, 4, 5, 10, 11, 12)        # answers with no `by`, or a decision with no stored mover: the pass writes these
    SAMES = (7, 8, 9, 13, 14)                   # nothing stored without a name
    YOUS = (6, 15)                              # the `you:` items: rewritten or kept and listed
    KEYS = PP.KEYS
    mod_of = lambda i: PP._prepared(HOST, f"g{i}", raw(i))[1]
    def strip(o):
        """A dataclass as a dict, without the flag that says a mover is stored (the one thing a stored mover changes about the model's reading)."""
        if isinstance(o, dict): return {k: strip(v) for k, v in o.items() if k != "mover_explicit"}
        if isinstance(o, (list, tuple)): return [strip(v) for v in o]
        return o
    model_of = lambda i: strip(dataclasses.asdict(mod_of(i)))
    recs = lambda: {i: PP.recorded(mt(i)) for i in ALL}

    # ---- 1. the plan, pure
    snap_pre = snapshot()
    P = {i: PP.plan_for(mt(i), mod_of(i) if i in OPEN else None, i in OPEN) for i in ALL}
    check("1 answers with no `by` (absent or blank) get the first person; one with a `by` keeps it", P[1]["answers"] == 2 and P[1]["edits"]["answers"] == [{**ANS(1), "by": "Oliver"}, ANS(2, by="Pat"), {**ANS(3, by="  "), "by": "Oliver"}], P[1])
    check("1 …the form says what it writes", P[1]["form"].startswith("by = Oliver on 2 answers") and "decision's mover stored as Oliver" in P[1]["form"], P[1]["form"])
    check("1 a decision that stores no mover and reads the first person by default gets him stored as its mover", P[1]["edits"].get("mover") == "Oliver" and P[10]["edits"] == {"mover": "Oliver"}, (P[1]["edits"].get("mover"), P[10]["edits"]))
    check("1 …a stored mover (the first person or an agent) is left as it is", "mover" not in P[2]["edits"] and "mover" not in P[3]["edits"], (P[2], P[3]))
    check("1 …an item that waits, a closed item store no mover", "mover" not in P[4]["edits"] and "mover" not in P[12]["edits"], (P[4], P[12]))
    check("1 a closed item gets its answers named and nothing else", set(P[12]["edits"]) == {"answers"} and P[12]["answers"] == 2 and P[13]["edits"] == {} and P[14]["edits"] == {}, (P[12], P[13], P[14]))
    check("1 a mail tick is an answer like the others", P[11]["answers"] == 1 and P[11]["edits"]["answers"][0]["by"] == "Oliver", P[11])
    check("1 nothing stored without a name: no edits, no list, no form", all(P[i]["edits"] == {} and not P[i]["listed"] and not P[i]["form"] for i in (7, 8, 9, 13, 14)), {i: P[i] for i in (7, 8, 9, 13, 14)})
    check("1 the plan is pure: planning every item changes no file", snapshot() == snap_pre, None)
    check("1 answers_plan: an entry that is no object, answers that are no list and no answers at all are left alone", PP.answers_plan({"answers": ["junk", {"a": 1}, {"a": 2, "by": "Pat"}]}, "Oliver") == (["junk", {"a": 1, "by": "Oliver"}, {"a": 2, "by": "Pat"}], 1)
          and PP.answers_plan({"answers": "x"}, "Oliver") == (None, 0) and PP.answers_plan({}, "Oliver") == (None, 0) and PP.answers_plan({"answers": [{"by": "Pat"}]}, "Oliver") == (None, 0), None)
    # a `you:` line, its writer pair and the stored step that matches it, pure
    h = _nl.key_of("you: a")
    meta_you = {"next": "you: a\nteam-back: b", "next_by": [["falcon", h], ["falcon", _nl.key_of("team-back: b")]], "steps": [{"text": "you: a", "status": "open", "writer": "falcon", "at": 1.0}, {"text": "team-back: b", "status": "open", "writer": "falcon", "at": 1.0}]}
    ed, why = PP.you_edits(meta_you, "Oliver")
    check("1 you_edits puts the name where the line opened with `you:`, in the text, in the line's writer pair (by the hash of the line) and in the stored open step", not why and ed["next"] == "Oliver: a\nteam-back: b"
          and ed["next_by"] == [["falcon", _nl.key_of("Oliver: a")], ["falcon", _nl.key_of("team-back: b")]] and [s["text"] for s in ed["steps"]] == ["Oliver: a", "team-back: b"], (ed, why))
    check("1 …a next with no `you:` line has no edits, and neither has an empty one", PP.you_edits({"next": "team-back: b"}, "Oliver") == ({}, []) and PP.you_edits({}, "Oliver") == ({}, []) and PP.you_edits({"next": "  "}, "Oliver") == ({}, []), None)
    ed2, why2 = PP.you_edits({"next": "you: do\n```\nyou: in a fence\n```"}, "Oliver")
    check("1 …a `you:` that is not the start of a line of its own (inside a fence) leaves the item as it is and says so", ed2 == {} and why2 and "not a line of its own" in why2[0], (ed2, why2))
    ed3, why3 = PP.you_edits({"next": "you: a", "steps": [{"text": "you: a", "status": "open"}, {"text": "you:a", "status": "done"}]}, "Oliver")
    check("1 …a step that is done keeps its text (only an open step that matches the line is rewritten)", [s["text"] for s in ed3.get("steps", [])] in (["Oliver: a", "you:a"], []), (ed3, why3))
    pr = lambda meta: PP.line_probe(meta, "Oliver")
    check("1 line_probe and probe_diff: equal for the same lines, and say what differs", PP.probe_diff(pr({"next": "team-back: b"}), pr({"next": "team-back: b"})) == "" and PP.probe_diff(pr({"next": "team-back: b"}), pr({"next": "Oliver: b"})) != "", None)
    for i in YOUS:
        notes = P[i]["notes"]
        rewritten = "next" in P[i]["edits"]
        check(f"1 item {i}: a `you:` line is rewritten with the lines reading the same, or kept and listed with what would differ (never both, never silently)",
              (rewritten and not notes and PP.probe_diff(pr(mt(i)), pr({**mt(i), **P[i]["edits"]})) == "") or (not rewritten and P[i]["listed"] and "a `you:` line is kept" in notes[0]), P[i])
        print(f"note: item {i} `you:` plan -> {'rewritten' if rewritten else 'kept and listed'}: {P[i]['notes'] or P[i]['edits'].get('next')!r}")
    YOU_REWRITTEN = {i: "next" in P[i]["edits"] for i in YOUS}
    real_first = _members.first; real_people = _members.members
    _members.first = lambda: _members.Person("the owner", (), (), False)
    try:
        Pph = {i: PP.plan_for(mt(i), mod_of(i) if i in OPEN else None, i in OPEN) for i in (1, 12, 6)}
    finally:
        _members.first = real_first
    check("1 the placeholder first person (the board names nobody) writes nothing and says why", all(Pph[i]["edits"] == {} and not Pph[i]["form"] and not Pph[i]["listed"] and "names no person" in Pph[i]["why"] for i in Pph), Pph)

    # ---- 2. the dry run
    CFGM["migration"] = True
    call = lambda machine="box-a", **body: _rt_client._client_post(machine, "migrate", {"sender": SENDER, **body})
    snap0 = snapshot(); t0 = times()
    orig = {i: raw(i) for i in ALL}
    st_, d_ = call(op="members", items=[f"g{i}" for i in ALL], dry=True)
    dry = {int(r["item"].split("#")[1]): r for r in d_["results"]} if st_ == 200 else {}
    check("2 a dry run writes no file and answers would_set for the items to stamp and same for the rest (a `you:` item: would_set, or kept when only the line is listed)", st_ == 200 and snapshot() == snap0 and times() == t0
          and [dry[i]["action"] for i in WRITES] == ["would_set"] * len(WRITES) and [dry[i]["action"] for i in SAMES] == ["same"] * len(SAMES)
          and all(dry[i]["action"] == ("would_set" if YOU_REWRITTEN[i] else "kept") for i in YOUS), (st_, {i: dry[i]["action"] for i in dry}))
    check("2 …its before and after name the keys it changes, the form and the History line", dry[1]["before"]["answers"] == orig[1]["metadata"]["answers"] and dry[1]["after"]["answers"][0]["by"] == "Oliver" and dry[1]["before"].get("mover") is None and dry[1]["after"]["mover"] == "Oliver"
          and "the first person was stamped" in dry[1]["history"] and dry[1]["form"].startswith("by = Oliver on 2 answers") and dry[1]["answers"] == 2 and dry[1]["sha256_before"], dry[1])
    check("2 …a closed item says its answers get a name, and its before and after hold the answers alone", dry[12]["status"] == "completed" and set(dry[12]["after"]) == {"answers"} and dry[12]["answers"] == 2, dry[12])
    check("2 …an item left as it is says so", dry[13]["why"] == "nothing stored without a name" and dry[13]["before"] == {} and dry[13]["after"] == {}, dry[13])
    check("2 …the item with a stored mover and the one that waits are told apart: no mover in what they would get", "mover" not in dry[2]["after"] and "mover" not in dry[3]["after"] and "mover" not in dry[4]["after"], (dry[2]["after"].keys(), dry[4]["after"].keys()))
    EXPECT_WRITE = [i for i in ALL if dry[i]["action"] == "would_set"]
    EXPECT_LEFT = sorted(BOARD + str(i) for i in ALL if dry[i].get("notes"))

    # ---- 3. the write
    reading = lambda i: PP._reading(HOST, f"g{i}", raw(i))
    before_r = {i: reading(i) for i in OPEN}; before_m = {i: model_of(i) for i in OPEN}; before_recs = recs(); t1 = times()
    st_, d_ = call(op="members", items=[f"g{i}" for i in ALL], pass_id="20260101-000000-abcdef")
    res = {int(r["item"].split("#")[1]): r for r in d_["results"]} if st_ == 200 else {}
    check("3 the pass stamps the items it planned and answers same for the rest", st_ == 200 and [i for i in ALL if res[i]["action"] == "set"] == EXPECT_WRITE and all(res[i]["action"] in ("same", "kept") for i in ALL if i not in EXPECT_WRITE), {i: res[i]["action"] for i in res})
    check("3 …every item with an answer without a `by` is among them", set(WRITES) <= set(EXPECT_WRITE), EXPECT_WRITE)
    CHANGED = EXPECT_WRITE
    WRITTEN_KEYS = (*KEYS, "stall")
    check("3 only answers, mover, next and its pairs, steps and the stall log changed in each written file (clocks, writer, status, subject, description, needs, ask, options, project stay)",
          all({k: v for k, v in raw(i).items() if k != "metadata"} == {k: v for k, v in orig[i].items() if k != "metadata"}
              and {k: v for k, v in mt(i).items() if k not in WRITTEN_KEYS} == {k: v for k, v in orig[i]["metadata"].items() if k not in WRITTEN_KEYS} for i in CHANGED), None)
    check("3 the files of the items left as they are are byte for byte the same", all(bytes_of(i) == json.dumps(orig[i], ensure_ascii=False, indent=1).encode() for i in ALL if i not in CHANGED), None)
    check("3 every file keeps its modification time (a closed item is dated by its file)", times() == t1 and times() == t0, {k: (t0[k], times()[k]) for k in t0 if t0[k] != times()[k]})
    check("3 every answer of an open or closed item that had no `by` now carries the first person's name, one with a `by` keeps it", all(a.get("by") for i in ALL for a in (mt(i).get("answers") or [])) and [a["by"] for a in mt(1)["answers"]] == ["Oliver", "Pat", "Oliver"]
          and [a["by"] for a in mt(12)["answers"]] == ["Oliver", "Oliver"] and [a["by"] for a in mt(14)["answers"]] == ["Pat"], [mt(1)["answers"], mt(12)["answers"]])
    check("3 …nothing else of an answer changed: the same entries with `by` added", all([{k: v for k, v in a.items() if k != "by"} for a in mt(i).get("answers", [])] == [{k: v for k, v in a.items() if k != "by"} for a in orig[i]["metadata"].get("answers", [])] for i in WRITES), None)
    check("3 the decision with no mover has the first person stored, the others keep the mover they had or none", mt(1)["mover"] == "Oliver" and mt(10)["mover"] == "Oliver" and mt(2)["mover"] == "Oliver" and mt(3)["mover"] == BACK and "mover" not in mt(4) and mt(5)["mover"] == "Oliver" and "mover" not in mt(12), {i: mt(i).get("mover") for i in ALL})
    check("3 nobody's authorship changed: every answer reads as the person it read as before", recs() == before_recs, (before_recs, recs()))
    check("3 the reading of every written open item is the same before and after (phase, kind of wait, mover, watched, held, picker, then, needs, end date)", all(PP._same(before_r[i], reading(i)) == "" for i in OPEN), {i: PP._same(before_r[i], reading(i)) for i in OPEN if PP._same(before_r[i], reading(i))})
    logs = {i: [x["text"] for x in STALL.new_entries(orig[i]["metadata"], mt(i))] for i in CHANGED}
    check("3 each written item gets exactly one History line, which says the first person was stamped and that nothing else changed", all(len(v) == 1 and "the first person was stamped" in v[0] and "nothing else on the item changed" in v[0] for v in logs.values()), logs)
    check("3 …a closed item records it too (it does not show it)", len(STALL.log_of(mt(12))) == 1 and raw(12)["status"] == "completed", mt(12).get("stall"))
    check("3 …an item left as it is gets none", all(not STALL.log_of(mt(i)) for i in ALL if i not in CHANGED), None)
    check("3 nothing was closed, woken or told, and nothing was held", all(raw(i)["status"] == "open" for i in OPEN) and all(raw(i)["status"] == "completed" for i in CLOSED) and sent == [] and not WK_.holding(), sent)
    for i in YOUS:
        if YOU_REWRITTEN[i]:
            check(f"3 item {i}: a `you:` line planned as a rewrite is written with the name and the lines read the same", "you:" not in mt(i)["next"].lower() or mt(i)["next"].lower().count("you:") == 0, mt(i)["next"])
        else:
            check(f"3 item {i}: a `you:` line the pass keeps stays exactly as it was, and the item is listed", mt(i)["next"] == orig[i]["metadata"]["next"] and res[i]["action"] == "kept" and res[i]["notes"], res[i])

    # ---- 4. idempotent, and the series-end check
    snap1 = snapshot()
    st_, d_ = call(op="members", items=[f"g{i}" for i in ALL])
    check("4 a second pass rewrites nothing: same for the items stamped, kept for the ones listed, no file changes", st_ == 200 and snapshot() == snap1 and times() == t0 and {r["action"] for r in d_["results"]} <= {"same", "kept"}, (st_, [r["action"] for r in d_["results"]]))
    st_, d_ = call(op="members", items=[f"g{i}" for i in ALL], dry=True)
    check("4 a dry run on the applied store would write nothing", st_ == 200 and [r["action"] for r in d_["results"] if r["action"] not in ("same", "kept")] == [], [r["action"] for r in d_["results"]])

    # ---- 5. a board of one person reads as before
    check("5 the model's reading of every open item is the same before and after, apart from the flag that says a mover is stored", all(model_of(i) == before_m[i] for i in OPEN), {i: (before_m[i], model_of(i)) for i in OPEN if model_of(i) != before_m[i]})
    check("5 …the flag is the one thing that moved, and only on the decision whose mover the pass stored", mod_of(1).mover_explicit and mod_of(10).mover_explicit and not mod_of(2).__class__ is None and not mod_of(6).mover_explicit and not mod_of(7).mover_explicit, (mod_of(1).mover_explicit, mod_of(6).mover_explicit))
    check("5 …each decision still has the first person as its mover and its ask, options and needs as they were", all(mod_of(i).mover == "Oliver" and mt(i)["ask"] == ASK and mt(i)["options"] == OPTS and mt(i)["needs"] == ["decision"] for i in (1, 2, 10)), None)
    check("5 …an answer with no `by` and one stamped with the first person read as the same person, and `stamp` writes none (the writers store nothing for him)", _members.recorded_by(ANS(1)) == "Oliver" and _members.recorded_by(ANS(1, by="Oliver")) == "Oliver" and _members.stamp({}, "Oliver") == {}, None)

    # ---- 6. an unapplied or half-applied store reads the same as an applied one
    fixtures()
    unapplied = recs()
    check("6 an unapplied store (no `by`) reads each answer as the first person", unapplied[1] == ["Oliver", "Pat", "Oliver"] and unapplied[12] == ["Oliver", "Oliver"] and unapplied[14] == ["Pat"] and unapplied[9] == [], unapplied)
    half = [f"g{i}" for i in (1, 12, 4)]
    st_, d_ = call(op="members", items=half)
    check("6 a store half applied (three of its items) reads every answer as the same person as the unapplied one", st_ == 200 and [r["action"] for r in d_["results"]] == ["set"] * 3 and recs() == unapplied and all(a.get("by") for a in mt(1)["answers"]) and not any(a.get("by") for a in mt(11)["answers"]), (st_, recs()))
    _members.members = lambda: [OLIVER, PAT]
    try:
        check("6 …with a second person on the board too: the first person is still who a record without a name reads as, the one stamped and the one not", recs() == unapplied and _members.recorded_by({}) == "Oliver", recs())
        st_, d_ = call(op="members", items=[f"g{i}" for i in ALL])
        check("6 …and after the rest is applied under two members, nobody's authorship moved", st_ == 200 and recs() == unapplied and all(a.get("by") for i in ALL for a in (mt(i).get("answers") or [])), (st_, recs()))
    finally:
        _members.members = real_people
    check("6 the one reader is back (the list is the config's one person)", [p.name for p in _members.members()] == ["Oliver"], _members.members())
    fixtures()

    # ---- 7. the checks refuse
    real_plan = PP.plan_for
    b1, b12 = bytes_of(1), bytes_of(12)
    PP.plan_for = lambda meta, mod, is_open: {**real_plan(meta, mod, is_open), "edits": {"mover": BACK}, "form": "a wrong plan"}      # a plan that changes who moves the decision
    try:
        r1 = call(op="members", items=["g1"])[1]["results"][0]
    finally:
        PP.plan_for = real_plan
    check("7 an item whose reading would change is refused and left byte for byte", r1["action"] == "refused" and "would read differently" in r1["why"] and "mover" in r1["why"] and bytes_of(1) == b1, r1)
    PP.plan_for = lambda meta, mod, is_open: {**real_plan(meta, mod, is_open), "edits": {"answers": [{**a, "by": "Pat"} for a in meta["answers"]]}, "form": "a wrong plan"}      # a plan that names the second person
    try:
        r12 = call(op="members", items=["g12"])[1]["results"][0]
    finally:
        PP.plan_for = real_plan
    check("7 …a plan that would make an answer read as another person's is refused for a closed item too, byte for byte", r12["action"] == "refused" and "another person's" in r12["why"] and bytes_of(12) == b12, r12)
    r_ok = call(op="members", items=["g1", "g12"])[1]["results"]
    check("7 …and the real plan for the same two items is not refused", [r["action"] for r in r_ok] == ["set", "set"], r_ok)
    fixtures()
    _members.first = lambda: _members.Person("the owner", (), (), False)
    try:
        snapPH = snapshot()
        st_, d_ = call(op="members", items=[f"g{i}" for i in ALL])
    finally:
        _members.first = real_first
    check("7 a board that names no person writes nothing: every item answers same and no file changes", st_ == 200 and snapshot() == snapPH and {r["action"] for r in d_["results"]} == {"same"} and all("names no person" in r["why"] for r in d_["results"]), (st_, [r["why"] for r in d_["results"]][:2]))

    # ---- 8. the script
    class DirectApp:
        """The live server's route, called in this process (what LiveApplier does over HTTP)."""
        def __init__(self): self.log = []
        def call(self, body):
            self.log.append(body["op"] + ("-dry" if body.get("dry") else ""))
            return _rt_client._client_post("box-a", "migrate", {**body, "sender": SENDER})
    class MovingApp(DirectApp):
        """A route whose store moves between the plan and the re-plan before the write: an item is saved by someone else."""
        def call(self, body):
            if body.get("dry") and self.log.count("members-dry") == 1:
                d = raw(1); d["metadata"]["note_to_self"] = "saved meanwhile"; (T / "store/g/1.json").write_text(json.dumps(d, ensure_ascii=False, indent=1))
            return super().call(body)
    fixtures()
    snapS0 = snapshot(); orig_s = {i: raw(i) for i in ALL}
    RUN = pathlib.Path(_scratch.mkdtemp(prefix="membersmig-run-"))
    args = argparse.Namespace(sender=SENDER, run_dir=str(RUN), undo="", plan="", allow_changed_plan=False)
    def cli(fn, app=None, **kw):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            rc = fn(argparse.Namespace(**{**vars(args), **kw}), app or DirectApp())
        try: return rc, json.loads(out.getvalue())
        except ValueError: return rc, out.getvalue()
    st_, d_ = call(op="members", items=[f"g{i}" for i in ALL], dry=True)
    plan_rows = d_["results"]
    PLAN = RUN / "plan.json"; PLAN.write_text(json.dumps(plan_rows))
    WILL = sorted(int(r["item"].split("#")[1]) for r in plan_rows if r["action"] == "would_set")
    LEFT = sorted(r["item"] for r in plan_rows if r.get("notes") or r["action"] == "refused")
    rc0, out0 = cli(PM.apply, app=MovingApp())
    check("8 a re-plan right before the write that differs from the plan refuses: nothing else is written, no undo file, exit 1", rc0 == 1 and {k: v for k, v in snapshot().items() if k != "1.json"} == {k: v for k, v in snapS0.items() if k != "1.json"} and not list(RUN.rglob("undo.json")), (rc0, out0, [k for k in snapS0 if snapshot()[k] != snapS0[k]], list(RUN.rglob("undo.json"))))
    fixtures()
    d1 = raw(1); d1["metadata"]["note_to_self"] = "saved after the dry run"; (T / "store/g/1.json").write_text(json.dumps(d1, ensure_ascii=False, indent=1))
    snapMoved = snapshot()
    rc0b, out0b = cli(PM.apply, plan=str(PLAN))
    check("8 --plan: the store moved since the dry run (a file it would change differs from the one it read): nothing is written, exit 1", rc0b == 1 and snapshot() == snapMoved and not list(RUN.glob("2*/undo.json")), (rc0b, out0b))
    fixtures(); snapS0 = snapshot()
    app = DirectApp()
    orig_write = SP.write_atomic
    seen_undo = []
    def spy(path, obj):
        if str(path).endswith("undo.json") and not seen_undo and not any(r.get("result") for r in obj["items"]):
            seen_undo.append((len([f for f in snapshot() if snapshot()[f] != snapS0[f]]), len(obj["items"])))      # files already written when the undo file first lands
        return orig_write(path, obj)
    SP.write_atomic = spy
    rc1, out1 = cli(PM.apply, app=app, plan=str(PLAN))
    SP.write_atomic = orig_write
    undo_file = pathlib.Path(out1["undo"]) if isinstance(out1, dict) else pathlib.Path("/nonexistent")
    check("8 apply asks for the plan first (a dry call), then writes: the exit code is 3 (not a failure) when items are listed, 0 when none is", rc1 == (3 if LEFT else 0) and app.log[0] == "members-dry" and "members" in app.log and undo_file.is_file()
          and isinstance(out1, dict) and out1["results"].get("set") == len(WILL) and sorted(out1["listed_in_the_plan"]) == sorted(r["item"] for r in plan_rows if r.get("notes")), (rc1, out1, app.log))
    check("8 …the undo file is written whole before the first file changes", seen_undo and seen_undo[0][0] == 0 and seen_undo[0][1] == len(WILL), seen_undo)
    bk = pathlib.Path(out1["backup"]) if isinstance(out1, dict) else pathlib.Path("/nonexistent")
    check("8 …the backup holds every touched file byte for byte as it was, and only those (open and closed)", sorted(p.name for p in bk.glob("*.json")) == sorted(f"g{i}.json" for i in WILL) and all((bk / f"g{i}.json").read_bytes() == snapS0[f"{i}.json"] for i in WILL) and 12 in WILL, sorted(p.name for p in bk.glob("*")))
    uj = json.loads(undo_file.read_text()) if undo_file.is_file() else {"items": []}
    check("8 …the undo file names each item with its keys before and after and the real result", {"pass_id", "by", "when", "store", "backup", "items"} <= set(uj) and len(uj["items"]) == len(WILL) and all({"item", "before", "after", "history", "dropped", "sha256_before", "result"} <= set(e) and e["result"] == "set" for e in uj["items"]), uj["items"][:1])
    check("8 …the pass left each touched file as the route wrote it: every answer named, one History line", all(all(a.get("by") for a in (mt(i).get("answers") or [])) and len(STALL.log_of(mt(i))) == 1 for i in WILL), None)
    pass_rec = T / "state/migration" / f"{uj.get('pass_id')}.json"
    check("8 …the pass kept its results on the server (<state>/migration/<pass id>.json, under `items`: the same count as the undo file)", pass_rec.is_file() and len(json.loads(pass_rec.read_text())["items"]) == len(WILL), uj.get("pass_id"))
    rc2, out2 = cli(PM.apply)
    check("8 a second apply moves nothing", rc2 == (3 if LEFT else 0) and out2["changed"] == 0 and sorted(out2["left_over"]) == LEFT, (rc2, out2))
    d4 = raw(4); d4["metadata"]["answers"].append(ANS(9)); (T / "store/g/4.json").write_text(json.dumps(d4, ensure_ascii=False, indent=1))      # a session saves an answer, on one item the pass wrote
    rc3, out3 = cli(PM.undo, undo=str(undo_file))
    back = lambda i: {k: v for k, v in mt(i).items() if k != "stall"} == {k: v for k, v in orig_s[i]["metadata"].items() if k != "stall"}
    check("8 --undo puts the keys back value for value on the items still as the pass left them, and keeps the one a later save changed", rc3 == 0 and all(back(i) for i in WILL if i != 4) and out3["results"] == {"set": len(WILL) - 1, "kept": 1} and out3["kept_because_a_later_save_changed_them"] == [BOARD + "4"]
          and [a.get("by") for a in mt(4)["answers"]] == ["Oliver", None], (rc3, out3, mt(4).get("answers")))
    check("8 …the History line goes with the undo (the stall log is back to what it was), a closed item's answers are unnamed again", all("stall" not in mt(i) for i in WILL if i != 4) and not any(a.get("by") for a in mt(12)["answers"]), None)
    rc4, out4 = cli(PM.undo, undo=str(undo_file))
    check("8 …undo twice is a no-op", rc4 == 0 and set(out4["results"]) <= {"same", "kept"} and "set" not in out4["results"], (rc4, out4))
    script = os.path.join(STACK, "stackshot/tools/members_migrate.py")
    check("8 --apply and --undo need --sender", subprocess.run([sys.executable, script, "--apply"], capture_output=True, text=True).returncode != 0 and subprocess.run([sys.executable, script, "--undo", "x.json"], capture_output=True, text=True).returncode != 0, None)
    check("8 --store cannot be combined with --apply", subprocess.run([sys.executable, script, "--apply", "--sender", SENDER, "--store", str(T / "store")], capture_output=True, text=True).returncode != 0, None)
    fixtures(); CFGM["migration"] = False
    snapD = snapshot(); tD = times()
    JSON = RUN / "rows.json"
    env = {**os.environ, "STACKSHOT_CONFIG": f"{tmp}/stackshot.toml"}
    p = subprocess.run([sys.executable, script, "--store", str(T / "store"), "--json", str(JSON)], capture_output=True, text=True, env=env)
    m = re.search(r"items the pass would write: (\d+) of (\d+)", p.stdout)
    check("8 the dry run over a copy writes nothing live, prints a block per item and the totals, and exits 0", p.returncode == 0 and snapshot() == snapD and times() == tD and "History line: stackshot:" in p.stdout and "answers: 2 with no `by`" in p.stdout
          and "items the pass would write:" in p.stdout and "a second pass: " in p.stdout and "answers that get a name:" in p.stdout, (p.returncode, p.stdout[-1200:], p.stderr[-600:]))
    check("8 …the totals count the items it would write, of all of them", m and int(m.group(1)) == len(WILL) and int(m.group(2)) == len(ALL), (m and m.groups(), len(WILL), len(ALL)))
    check("8 …its --json holds a row per item, and the second pass on the copy writes nothing", JSON.is_file() and len(json.loads(JSON.read_text())) == len(ALL) and all(r["again"] != "set" for r in json.loads(JSON.read_text())) and "a second pass: " in p.stdout and "set" not in p.stdout.split("a second pass: ")[1].split("\n")[0], p.stdout[-400:])
    rcA, outA = cli(PM.apply) if False else (None, None)
    CFGM["migration"] = True
    rcA, outA = cli(PM.apply)
    CFGM["migration"] = False
    p2 = subprocess.run([sys.executable, script, "--store", str(T / "store")], capture_output=True, text=True, env=env)
    check("8 the series-end check: on the applied store the dry run reads \"items the pass would write: 0\" and exits 0", rcA in (0, 3) and p2.returncode == 0 and re.search(r"items the pass would write: 0 of %d" % len(ALL), p2.stdout), (rcA, p2.returncode, p2.stdout[-500:], p2.stderr[-400:]))

    # ---- 9. the gate
    fixtures()
    b1 = bytes_of(1)
    CFGM["migration"] = False
    st_, d_ = call(op="members", items=["g1"])
    check("9 the route is refused while [model] migration is off", st_ == 403 and bytes_of(1) == b1, (st_, d_))
    CFGM["migration"] = True
    st_, d_ = call(op="members", items=["g1"], sender="somebody-else")
    check("9 …and for a sender outside [model] migration_senders", st_ == 403 and bytes_of(1) == b1, (st_, d_))
    st_, d_ = call(machine="home-evil", op="members", items=["g1"])
    check("9 …and for a token from a machine outside migration_machines", st_ == 403 and bytes_of(1) == b1, (st_, d_))
    st_, d_ = call(op="members", items=["g1"], writes=[{"item": "g1", "set": {"mover": BACK}}])
    check("9 …a body naming a key of its own is refused whole", st_ == 400 and "takes op, sender, items" in d_["error"] and bytes_of(1) == b1, (st_, d_))
    st_, d_ = call(op="unmembers", items=[{"item": "g1", "before": {"subject": None}, "after": {"subject": "x"}}])
    check("9 …an undo entry naming a key the pass does not write is refused", d_["results"][0]["action"] == "refused" and "not a key" in d_["results"][0]["why"], d_)
    st_, d_ = call(op="unmembers", items=["g1"], dry=True)
    check("9 …dry goes with members only; an empty list is refused", st_ == 400 and call(op="members", items=[])[0] == 400, (st_, d_))
    st_, d_ = call(op="members", items=["g9999", "nonsense"])
    check("9 …an unknown item and a malformed id are refused one by one", st_ == 200 and [r["action"] for r in d_["results"]] == ["refused", "refused"], (st_, d_))
    st_, d_ = call(op="members", items=["g1"])
    check("9 …a stamp needs no begin and holds nothing", st_ == 200 and d_["results"][0]["action"] == "set" and not WK_.holding(), (st_, d_))
    entry1 = {k: d_["results"][0][k] for k in ("item", "before", "after", "history", "dropped")}
    e_bad = {**entry1, "after": {**entry1["after"], "subject": "x"}}
    st_, d_ = call(op="unmembers", items=[e_bad])
    check("9 …an undo entry whose before and after name different keys is refused", d_["results"][0]["action"] == "refused", d_)
    d1 = raw(1); d1["metadata"]["answers"].append(ANS(9)); (T / "store/g/1.json").write_text(json.dumps(d1, ensure_ascii=False, indent=1)); b1c = bytes_of(1)      # a later save adds an answer
    st_, d_ = call(op="unmembers", items=[entry1])
    check("9 …an undo of an item saved since the pass is `kept` and leaves the file byte for byte", st_ == 200 and d_["results"][0]["action"] == "kept" and bytes_of(1) == b1c, (st_, d_))
    # the ops' first names are read as the new ones for one release: a pass the earlier script began stays reversible
    st_n, d_n = call(op="members", items=["g1"], dry=True)
    st_o, d_o = call(op="people", items=["g1"], dry=True)
    check("9 …the first name of the stamp op (`people`) is read as `members`", st_o == 200 and st_n == 200 and d_o == d_n, (st_o, d_o, st_n, d_n))
    st_, d_ = call(op="unpeople", items=[entry1])
    check("9 …and the first name of the undo op (`unpeople`) is read as `unmembers`: the same answer", st_ == 200 and d_["results"][0]["action"] == "kept" and bytes_of(1) == b1c, (st_, d_))
    CFGM["migration"] = False

    # ---- 10. the review lows: a closed decision, a plan edited after the dry run, the earlier run folder
    CFGM["migration"] = True
    def cli2(fn, app=None, **kw):
        """cli, with the script's own lines (stderr) as well: → exit code, stdout, stderr."""
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            rc = fn(argparse.Namespace(**{**vars(args), **kw}), app or DirectApp())
        return rc, out.getvalue(), err.getvalue()
    fixtures()
    CLOSED_DECISIONS = {20: dict(DECIDE, outcome="done", reason="it worked", answers=[ANS(1), ANS(2, by="Pat")]),
                        21: dict(DECIDE, mover=OWN, outcome="done", reason="it worked", answers=[ANS(1, by="Oliver")]),
                        22: dict(DECIDE, mover=BACK, outcome="done", reason="it worked", answers=[ANS(1)])}
    for i, m in CLOSED_DECISIONS.items(): put(i, status="completed", **m)
    o10 = {i: raw(i) for i in CLOSED_DECISIONS}
    P10 = {i: PP.plan_for(mt(i), None, False) for i in CLOSED_DECISIONS}
    check("10 a closed item that holds a decision with no stored mover gets its answers named and no mover (the pass reads a closed item for its answers alone); the same decision open gets the mover too",
          set(P10[20]["edits"]) == {"answers"} and "mover" not in P10[20]["edits"] and PP.plan_for(mt(20), mod_of(1), True)["edits"].get("mover") == "Oliver", (P10[20], PP.plan_for(mt(20), mod_of(1), True)["edits"].keys()))
    check("10 …a closed decision whose mover is stored (the first person, or an agent) keeps it, and one whose answers all carry a `by` has nothing to write", set(P10[22]["edits"]) == {"answers"} and P10[21]["edits"] == {} and not P10[21]["form"], (P10[22], P10[21]))
    st_, d_ = call(op="members", items=[f"g{i}" for i in CLOSED_DECISIONS])
    r10 = {int(r["item"].split("#")[1]): r for r in d_["results"]} if st_ == 200 else {}
    check("10 …the route writes the closed decisions that have an unnamed answer and leaves the other as it is", st_ == 200 and [r10[i]["action"] for i in (20, 21, 22)] == ["set", "same", "set"], (st_, {i: r10[i]["action"] for i in r10}))
    check("10 …in the written files only the answers changed: the mover is as it was (none, the first person's, the agent's), and status, needs, ask, options, outcome and next stay",
          all({k: v for k, v in mt(i).items() if k not in ("answers", "stall")} == {k: v for k, v in o10[i]["metadata"].items() if k not in ("answers", "stall")} and {k: v for k, v in raw(i).items() if k != "metadata"} == {k: v for k, v in o10[i].items() if k != "metadata"}
              for i in CLOSED_DECISIONS) and "mover" not in mt(20) and mt(21)["mover"] == OWN and mt(22)["mover"] == BACK, {i: mt(i).get("mover") for i in CLOSED_DECISIONS})
    check("10 …every answer of them is named: the unnamed ones the first person, a `by` as it was; a closed item does not show the History line but records it", [a["by"] for a in mt(20)["answers"]] == ["Oliver", "Pat"] and [a["by"] for a in mt(22)["answers"]] == ["Oliver"]
          and len(STALL.log_of(mt(20))) == 1 and len(STALL.log_of(mt(22))) == 1 and not STALL.log_of(mt(21)) and bytes_of(21) == json.dumps(o10[21], ensure_ascii=False, indent=1).encode(), None)

    # a plan file edited after the dry run is refused on --apply, nothing written
    fixtures()
    st_, d_ = call(op="members", items=[f"g{i}" for i in ALL], dry=True)
    rows10 = d_["results"] if st_ == 200 else []
    def edited(label, fn):
        rs = copy.deepcopy(rows10); fn(rs); f = RUN / f"edited-{label}.json"; f.write_text(json.dumps(rs)); return f
    def first_of(action): return next(r for r in rows10 if r["action"] == action)["item"]
    def mark(rs, item, **kw):
        for r in rs:
            if r["item"] == item: r.update(kw)
    snapE = snapshot(); undosE = sorted(RUN.rglob("undo.json"))
    EDITS = {"a row marked refused": (edited("refused", lambda rs: mark(rs, first_of("same"), action="refused")), "differ from the dry run"),
             "a note added to a row": (edited("note", lambda rs: mark(rs, first_of("would_set"), notes=["a note the plan never had"])), "differ from the dry run"),
             "a note taken off a listed row": (edited("unlisted", lambda rs: [r.pop("notes", None) for r in rs if r.get("notes")] and None), "differ from the dry run"),
             "the file's hash of an item changed": (edited("hash", lambda rs: mark(rs, first_of("would_set"), sha256_before="0" * 64)), "the store moved since the dry run")}
    if not any(r.get("notes") for r in rows10): EDITS.pop("a note taken off a listed row")        # no row is listed in this fixture: nothing to take off
    check("10 the dry run gives rows to edit", st_ == 200 and len(rows10) == len(ALL) and any(r["action"] == "would_set" for r in rows10) and any(r["action"] == "same" for r in rows10), (st_, [r["action"] for r in rows10]))
    for label, (f, said) in EDITS.items():
        rcE, outE, errE = cli2(PM.apply, plan=str(f))
        check(f"10 --plan edited after the dry run ({label}): refused with exit 1, saying so, and nothing is written, no undo file", rcE == 1 and said in errE and snapshot() == snapE and sorted(RUN.rglob("undo.json")) == undosE and outE == "", (rcE, errE[-300:], outE[-200:]))
    fE = edited("same", lambda rs: None)
    rcE, outE, errE = cli2(PM.apply, plan=str(fE))
    check("10 …the same file left as the dry run wrote it is applied (the refusals above are the edits, not the file)", rcE in (0, 3) and snapshot() != snapE and "differ from the dry run" not in errE and "moved since" not in errE, (rcE, errE[-300:]))

    # the earlier run folder: named only when the run folder is the default one, and only read
    NEW = pathlib.Path(_scratch.mkdtemp(prefix="membersmig-dflt-"))
    real_default, real_earlier = PM.DEFAULT_RUN, PM.EARLIER_RUN
    PM.DEFAULT_RUN, PM.EARLIER_RUN = NEW / "members-run", NEW / "people-run"
    def unfinished_undo(folder, pass_id, result=None):
        f = folder / pass_id / "undo.json"; f.parent.mkdir(parents=True)
        f.write_text(json.dumps({"pass_id": pass_id, "by": SENDER, "when": "x", "store": str(T / "store"), "backup": str(f.parent / "items"),
                                 "items": [{"item": "g9999", "shown": BOARD + "9999", "before": {"mover": None}, "after": {"mover": "Oliver"}, "history": "", "dropped": [], "sha256_before": "0" * 64, "result": result}]}))
        return f
    try:
        earlier = unfinished_undo(PM.EARLIER_RUN, "20250101-000000-abcdef"); kept = earlier.read_bytes()
        named = lambda err, f: "an earlier pass did not finish recording its results" in err and f"--undo {f}" in err
        rcN, outN, errN = cli2(PM.apply, run_dir=str(PM.DEFAULT_RUN))
        check("10 an unfinished pass left in the earlier run folder (people-run) is named by an --apply on the default run folder, with the --undo line", named(errN, earlier) and rcN in (0, 3), (rcN, errN[-500:]))
        check("10 …the earlier folder is only read: nothing is added to it (no lock file, no pass folder) and its undo file is the same bytes", sorted(p.name for p in PM.EARLIER_RUN.iterdir()) == ["20250101-000000-abcdef"] and earlier.read_bytes() == kept and sorted(p.name for p in earlier.parent.iterdir()) == ["undo.json"], sorted(p.name for p in PM.EARLIER_RUN.rglob("*")))
        rcN, outN, errN = cli2(PM.apply, run_dir=str(NEW / "own-run"))
        check("10 …a run folder of one's own never looks there: the same --apply names nothing", "an earlier pass did not finish" not in errN and rcN in (0, 3), (rcN, errN[-500:]))
        newer = unfinished_undo(PM.DEFAULT_RUN, "20250102-000000-abcdef")
        rcN, outN, errN = cli2(PM.apply, run_dir=str(PM.DEFAULT_RUN))
        check("10 …an unfinished pass in the default folder is named as well, and both are told apart by their paths", named(errN, newer) and named(errN, earlier) and errN.count("an earlier pass did not finish") == 2, errN[-700:])
        earlier.write_text(json.dumps({**json.loads(kept), "items": [{**e, "result": "set"} for e in json.loads(kept)["items"]]}))
        newer.write_text(json.dumps({**json.loads(newer.read_text()), "items": [{**e, "result": "set"} for e in json.loads(newer.read_text())["items"]]}))
        rcN, outN, errN = cli2(PM.apply, run_dir=str(PM.DEFAULT_RUN))
        check("10 …a pass whose entries all have their result is not named", "an earlier pass did not finish" not in errN and rcN in (0, 3), errN[-500:])
    finally:
        PM.DEFAULT_RUN, PM.EARLIER_RUN = real_default, real_earlier
    CFGM["migration"] = False

    # ---- 11. the run folder helpers (stackshot/tools/pass_runs.py)
    from stackshot.tools import pass_runs as PR
    check("11 human_date: weekday, three-letter month, ordinal day with the teens, the time of day when the date has one", [PR.human_date(x) for x in ("2026-11-24", "2026-11-01", "2026-11-12", "2026-11-23", "2026-11-13", "2026-11-11", "2026-11-24T14:30")]
          == ["Tue Nov 24th", "Sun Nov 1st", "Thu Nov 12th", "Mon Nov 23rd", "Fri Nov 13th", "Wed Nov 11th", "Tue Nov 24th 14:30"] and PR.human_date("not a date") == "not a date", None)
    check("11 the stamps of a run are Seoul time with the zone named", re.fullmatch(r"[A-Z][a-z]{2} [A-Z][a-z]{2} \d{1,2}(st|nd|rd|th) \d\d:\d\d KST", PR.kst_stamp()) is not None, PR.kst_stamp())
    run_l = T / "run-lock"
    with PR.run_lock(run_l):
        try:
            with PR.run_lock(run_l): second = "taken"
        except PR.RunLocked:
            second = "locked"
    with PR.run_lock(run_l): third = "taken"
    check("11 a second run on a locked run folder is refused, and the lock is let go at the end", (second, third) == ("locked", "taken"), (second, third))
    run_p = T / "run-prune"; elsewhere = T / "elsewhere"; elsewhere.mkdir()
    old_names = [f"2020010{n}-000000-aaaaa{n}" for n in range(1, 9)]
    for n in old_names: (run_p / n / "items").mkdir(parents=True)
    (run_p / "notes").mkdir(); (run_p / "20200101-000000-zzzzzz").mkdir(); os.symlink(str(elsewhere), str(run_p / "20190101-000000-bbbbbb"))
    (run_p / SP.new_pass_id()).mkdir()
    gone = PR.prune_runs(run_p, T / "store")
    check("11 the prune removes the pass folders older than 60 days beyond the newest five, and only those", gone == old_names[:4] and (run_p / "notes").is_dir() and (run_p / "20200101-000000-zzzzzz").is_dir()
          and (run_p / "20190101-000000-bbbbbb").is_symlink() and elsewhere.is_dir(), gone)
    inside = T / "run-inside"; (inside / "20200101-000000-cccccc").mkdir(parents=True)
    check("11 a folder that is, holds or lies inside the live store is never removed", PR.prune_runs(inside, inside / "20200101-000000-cccccc", keep=0) == [] and PR.prune_runs(inside, inside, keep=0) == [] and (inside / "20200101-000000-cccccc").is_dir(), None)
    shape_ok = []
    for n, body in enumerate(('{"items": [{}]}', '{"items": [1]}', '{"items": [{"item": "g1"}]}', '{"items": [{"item": 5, "before": {}, "after": {}}]}', "[1]", "not json", "[" * 100000)):
        f = T / f"bad-undo-{n}.json"; f.write_text(body)
        try:
            PR.read_undo(f); shape_ok.append(False)
        except (OSError, ValueError, RecursionError):
            shape_ok.append(True)
    check("11 an undo file of the wrong shape, or nested too deep to parse, is refused", shape_ok == [True] * 7, shape_ok)
    for i in (241, 242, 243): put(i, needs=[BACK], wait_kind="time", until=day(3))
    put(244, status="completed", needs=[BACK], wait_kind="time", until=day(3))
    held = {"until": day(3)}; other = {"until": day(9)}
    def unrecorded(tag, *items):
        """An undo file left by a run that died, in a run folder of its own; no entry has a result."""
        f = T / tag / "20200301-000000-dddddd" / "undo.json"; f.parent.mkdir(parents=True)
        f.write_text(json.dumps({"pass_id": f.parent.name, "store": str(T / "store"), "items": [{"item": g, "shown": BOARD + g[1:], "before": b, "after": a, "result": None} for g, b, a in items]}))
        return f
    f1 = unrecorded("run-held", ("g241", held, other))
    check("11 an entry whose open item still holds the planned before is written as `same`, and the file is finished", PR.unfinished(f1.parent.parent) == [] and [e["result"] for e in json.loads(f1.read_text())["items"]] == ["same"], f1.read_text())
    f2 = unrecorded("run-others", ("g242", other, held), ("g243", other, {"until": day(7)}), ("g244", held, other), ("g242", held, held), ("g249", held, other), ("../x", held, other))
    check("11 an item that holds after or anything else, a closed one, one whose after equals its before, one with no file and an id that is no file id stay unresolved",
          PR.unfinished(f2.parent.parent) == [f2] and [e["result"] for e in json.loads(f2.read_text())["items"]] == [None] * 6, f2.read_text())
    check("11 an old pass folder with an unfinished undo file is kept by the prune", PR.prune_runs(f2.parent.parent, T / "store", keep=0) == [] and f2.is_file(), None)

    print(f"members_migrate: {len(ran) - len(fails)} of {len(ran)} checks passed")
    if fails:
        print("FAILED:", *fails, sep="\n  ")
        sys.exit(1)



def part_two_members_model():
    """Scenario test for the model's reading of a board with more than one member (stage 5, the read side): made-up data, a temp folder, no live store, no network.

A probe process loads a one-member config and then puts a list of two members where `members.members()` reads it
(the cache a changed config rebuilds); everything below it is the code a two-member board runs.

Covers, for two members (Pat with the alias PJ, Sam with the alias SM):
  * the item's member (model.item_person): the member its stored mover names, else the one a line of its next opens with, else the first member; item_person and norm_who give that member's own name
    (an alias becomes its member's name, never the first member's);
  * the default mover of a decision, a your-call or a your-step is the item's member (model._defaults, waiting.mover_of), and the mover kind stays the generic word;
  * the step the server makes is the item's member's (owner_steps.line_of): a text that opens with a member keeps that member, any other text gets the item's member; two lines are one step only for one member
    (steps.owner_key, owner_steps.same_line), and a line stored with a member's name twice reads it once (steps.collapse_owner);
  * states.next_names_owner names the member a line opens with;
  * with ONE member every one of those answers is what it was: the first member's name.
Also the review lows of the members table: a name's doubled spaces are collapsed once (person_of, opener_person, names and the uniqueness check agree), a value that is no text is told in words (text, number,
table, list), an address written more than twice in one entry is told once, and doctor shows every removed-value line of config.py.

    tests/run-suite members_rules        -> exit 0 / 1"""
    import json, os, pathlib, re, subprocess, sys

    SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
    import _scratch, _instance
    tmp = _scratch.mkdtemp(prefix="s5-two-members-"); T = pathlib.Path(tmp)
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
    CONFIG.write_text(_instance.set_person(BASE, "Pat"), encoding="utf-8")        # one member: Pat; the probe adds the second where the list is read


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
from stackshot.model import model, owner_steps, states, steps
from stackshot.waits import waiting
from stackshot.web import home
two = sys.argv[1] == "two"
if two:
    members._seen = (members._inputs(None), [members.Person("Pat", ("PJ",), ("pat@example.com",)), members.Person("Sam", ("SM",), ("sam@example.com",))])
P = {"mover": "Sam"}
def on_lists(extra, ask="Decide: Sam: which day"):      # a stored question: whose it is, then the list it is on for each member
    m = {"needs": ["decision"], "ask": ask + " · Recommend: Monday · Stakes: a day · By: today", **extra}
    mod = model.derive({"id": "1", "subject": "[x] y", "status": "open", "metadata": m})
    return [model.item_person(m).name, mod.mover] + [home.list_of(mod, v, m) == home.YOUR_MOVE for v in ("Pat", "Sam")]
out = {
    "asked": {"colon": on_lists({}), "alias_to": on_lists({}, "Decide: SM to pick a day"), "unnamed": on_lists({}, "Decide: which day"),
              "stored_mover": on_lists({"mover": "Pat"}), "next_line": on_lists({"next": "Pat: look"}), "no_question": on_lists({"needs": []})[0]},
    "persons": [p.name for p in members.members()],
    "item_person": {
        "none": model.item_person(None).name,
        "mover_alias": model.item_person({"mover": "sm"}).name,
        "mover_session_next_sam": model.item_person({"mover": "home-agent", "next": "home-agent: go\nSM: decide"}).name,
        "next_only": model.item_person({"next": "- Sam: pick one"}).name,
        "next_you": model.item_person({"next": "you: pick one"}).name,
        "nothing": model.item_person({"next": "home-agent: build"}).name,
    },
    "display": [model.item_person().name, model.item_person(P).name, model.item_person({"next": "SM: x"}).name],
    "norm": [model.norm_who("sm"), model.norm_who("PJ"), model.norm_who("  pat "), model.norm_who("home-agent"), model.norm_who("Sam")],
    "defaults": [[model._default_mover({"needs": ["decision"], "next": "Sam: pick"}, "doing"), model._default_then({"needs": ["decision"], "next": "Sam: pick"})], [model._default_mover({"needs": ["decision"], "mover": "Sam"}, "doing"), model._default_then({"needs": ["decision"], "mover": "Sam"})],
                 [model._default_mover({}, "your-step"), model._default_then({})], [model._default_mover({"needs": ["home-agent"], "next": "SM: pick"}, "doing"), model._default_then({"needs": ["home-agent"], "next": "SM: pick"})]],
    "mover_of": [waiting.mover_of({"needs": ["decision"], "mover": "SM"}), waiting.mover_of({"needs": ["decision"], "next": "Sam: pick"}), waiting.mover_of({"needs": ["decision"]})],
    "line_of": [owner_steps.line_of("check it"), owner_steps.line_of("check it", P), owner_steps.line_of("PJ: check it", P), owner_steps.line_of("sm: check it"),
                owner_steps.line_of("you: check it", P)],
    "same": [owner_steps.same_line("Sam: x", "SM: x"), owner_steps.same_line("Pat: x", "Sam: x"), owner_steps.same_line("Pat: x", "PJ: x"), owner_steps.same_line("Sam: Sam: x", "SM: x")],
    "key": [steps.owner_key("SM: do it"), steps.owner_key("Pat: do it"), steps.owner_key("home-agent: do it")],
    "collapse": [steps.collapse_owner("Sam: sm: x"), steps.collapse_owner("Pat: x"), steps.collapse_owner("SM: Sam: x")],
    "names_owner": [states.next_names_owner("SM: go"), states.next_names_owner("PJ: go"), states.next_names_owner("home-agent: go"), states.next_names_owner("Sam to review it")],
}
print(json.dumps(out))
"""
    one, r = run(PROBE, "one")
    check("the probe runs on a one-member config", one is not None, r.stderr[-600:])
    two, r = run(PROBE, "two")
    check("the probe runs on a list of two", two is not None, r.stderr[-600:])
    if one and two:
        check("the two lists are Pat; Pat and Sam", one["persons"] == ["Pat"] and two["persons"] == ["Pat", "Sam"], (one["persons"], two["persons"]))
        ip = two["item_person"]
        check("item_person: the stored mover's member, an alias too", ip["mover_alias"] == "Sam", ip)
        check("…else the member a line of next opens with, past a session's line and a session mover", ip["mover_session_next_sam"] == "Sam" and ip["next_only"] == "Sam", ip)
        check("…else the first member (no item, `you:`, no member named)", ip["none"] == "Pat" and ip["next_you"] == "Pat" and ip["nothing"] == "Pat", ip)
        check("item_person is the item's member; with no item the first", two["display"] == ["Pat", "Sam", "Sam"], two["display"])
        check("norm_who: an alias is its own member's name, a session stays as written", two["norm"] == ["Sam", "Pat", "Pat", "home-agent", "Sam"], two["norm"])
        check("the default mover of a decision, a your-step and a decision named by its next is the item's member",
              two["defaults"] == [["Sam", ""], ["Sam", ""], ["Pat", ""], ["home-agent", "home-agent"]], two["defaults"])
        check("mover_of: a decision's mover is the item's member and its kind the generic word",
              two["mover_of"] == [{"kind": "owner", "who": "Sam"}, {"kind": "owner", "who": "Sam"}, {"kind": "owner", "who": "Pat"}], two["mover_of"])
        check("the server's step is the item's member's; a text that opens with a member keeps that member",
              two["line_of"] == ["Pat: check it", "Sam: check it", "Pat: check it", "Sam: check it", "Sam: you: check it"], two["line_of"])
        check("two lines are one step only for one member", two["same"] == [True, False, True, True], two["same"])
        check("owner_key writes the opener as its member's name", two["key"] == ["Sam: do it", "Pat: do it", "home-agent: do it"], two["key"])
        check("collapse_owner keeps the member the line opens with", two["collapse"] == ["Sam: x", "Pat: x", "Sam: x"], two["collapse"])
        check("next_names_owner names the member the line opens with", two["names_owner"] == ["Sam", "Pat", "", "Sam"], two["names_owner"])
        asked = two["asked"]
        check("a question with no stored mover and no next line naming a member is on the asked member's Your move only", asked["colon"] == ["Sam", "Sam", False, True] and asked["alias_to"] == ["Sam", "Sam", False, True], asked)
        check("…one that names nobody stays the first member's, and with no decision need the ask is not read", asked["unnamed"] == ["Pat", "Pat", True, False] and asked["no_question"] == "Pat", asked)
        check("…a stored mover of one member with an ask for another shows under both, and a next line still names the item's member", asked["stored_mover"] == ["Pat", "Pat", True, True] and asked["next_line"] == ["Pat", "Pat", True, True], asked)
        check("one member: a question is on their Your move, as it was", one["asked"]["unnamed"] == ["Pat", "Pat", True, False] and one["asked"]["colon"] == ["Pat", "Pat", True, False], one["asked"])
        # one member: everything is the first member's, as it was
        check("one member: every answer is the member's name", one["display"] == ["Pat"] * 3 and one["norm"] == ["sm", "PJ", "Pat", "home-agent", "Sam"], (one["display"], one["norm"]))
        check("one member: defaults, mover_of, the server's step and the keys read as before",
              one["defaults"][0] == ["Pat", ""] and one["defaults"][2] == ["Pat", ""] and one["mover_of"][0] == {"kind": "owner", "who": "Pat"}
              and one["line_of"][:2] == ["Pat: check it", "Pat: check it"] and one["key"] == ["SM: do it", "Pat: do it", "home-agent: do it"], one)
        check("one member: an unknown name is no member (`SM:` is a session's name here)", one["names_owner"][:2] == ["", ""], one["names_owner"])

    # ---- the review lows of the members table
    LOWS = r"""
import json
from stackshot.core import members
from stackshot import cli
def probe(listed):
    cfg = {"members": listed}
    return {"problems": members.problems(cfg), "built": [[p.name, list(p.aliases)] for p in members.build(cfg)]}
spaced = [{"name": "Pat   Lee", "aliases": ["P  J"]}]
members._seen = (members._inputs(None), members.build({"members": spaced}))
out = {
    "spaced": probe(spaced),
    "person_of": [members.person_of("Pat Lee").name if members.person_of("Pat Lee") else None, members.person_of("pat    lee").name if members.person_of("pat    lee") else None,
                  members.person_of("p j").name if members.person_of("p j") else None],
    "opener": [members.opener_person("Pat Lee: go").name if members.opener_person("Pat Lee: go") else None, members.opener_person("P J: go").name if members.opener_person("P J: go") else None],
    "names": members.names(), "cf": sorted(members.names_cf()),
    "clash": probe([{"name": "Pat  Lee"}, {"name": "pat lee"}])["problems"],
    "words": [probe([{"name": 5}])["problems"], probe([{"name": "Pat", "aliases": [{}]}])["problems"], probe([{"name": "Pat", "emails": "a@example.com"}])["problems"],
              probe([{"name": "Pat", "aliases": [1.5]}])["problems"], probe([{"name": "Pat", "emails": [True]}])["problems"]],
    "thrice": probe([{"name": "Pat", "emails": ["x@example.com", "x@example.com", "x@example.com", "y@example.com"]}])["problems"],
    "removed": [cli.config_refusals_only(e) for e in (
        ['[a] b = "x" in /f.toml: removed; "y" is the one value left (what) — set b = "y" or drop the line'],
        ['[a] b = "x" in /f.toml: removed; "y" is the one value left (what) — set b = "y" or drop the line', '[c] d = "x" in /f.toml: removed; "z" is the one value left (what) — set d = "z" or drop the line'],
        ['[a] b = "x" in /f.toml: removed; "y" is the one value left (what) — set b = "y" or drop the line', '[[members]] entry 1 has no name'],
        ['[a] b = "x" in /f.toml: removed; "y" is the one value left (what) — set b = "y" or drop the line', 'KeyError: "x"'], ["Traceback (most recent call last):"], [])],
}
print(json.dumps(out))
"""
    low, r = run(LOWS)
    check("the lows probe runs", low is not None, r.stderr[-600:])
    if low:
        check("a name and an alias with doubled spaces are collapsed once, in build", low["spaced"]["built"] == [["Pat Lee", ["P J"]]], low["spaced"])
        check("person_of, opener_person, names and names_cf agree on the collapsed words", low["person_of"] == ["Pat Lee"] * 2 + ["Pat Lee"] and low["opener"] == ["Pat Lee", "Pat Lee"]
              and low["names"] == ["Pat Lee", "P J"] and low["cf"] == ["p j", "pat lee"], low)
        check("two names that differ only in spacing or case clash", any("already the name or an alias of entry 1" in l and "pat lee" in l for l in low["clash"]), low["clash"])
        words = [w[0] for w in low["words"]]
        check("a value that is no text is told in words, not Python type names", all(not re.search(r"\((int|float|bool|dict|list|str)\)", w) for w in words) and "(a number)" in words[0] and "(a table)" in words[1]
              and "(a list)" not in words[1] and "(a list)" not in words[2] and "(a number)" in words[3] and "(true or false)" in words[4], words)
        check("…and an emails that is a string says it is no list and is text", "emails is not a list (text)" in words[2], words[2])
        check("an address written three times in one entry is told once, as `in its emails`", low["thrice"] == ['[[members]] entry 1: the address "x@example.com" is written twice in its emails (keep it once)'], low["thrice"])
        check("doctor shows every line when each is a removed-value line or a [[members]] one, and the last line otherwise",
              low["removed"] == [True, True, True, False, False, False], low["removed"])

    # ---- the write side: the tools in-process, on a real list of two members and on a list of one
    WRITE = r"""
import json, logging, os, pathlib, re, subprocess, sys, time
tmp, label = sys.argv[1], sys.argv[2]
T = pathlib.Path(tmp)
now = time.time()
for d in ("store/a", "fleet/a", "state", "brain/projects", "secrets"): (T / d).mkdir(parents=True, exist_ok=True)
(T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "testbox", "claude": "1.0.0"}))
(T / "fleet/a/sessions.json").write_text(json.dumps({"00000000-0000-4000-8000-000000000002": {"name": "home-agent", "machine": "a", "seen": now}}))
(T / "store/projects.json").write_text(json.dumps({"pages": {"projects/alpha": {"title": "Alpha", "name": "Alpha", "org": "home", "tags": [], "type": "project", "session": "home-agent", "status": "active", "board": [], "board_open": 0}}}))
for i in range(1, 12):
    (T / f"store/a/{i}.json").write_text(json.dumps({"id": str(i), "subject": f"[home] item a{i}", "description": "- Goal: A thing, finished when it works", "status": "open", "updated": now - 3600,
        "state_updated": now - 3600, "confirmed": now - 3600, "metadata": {"owner": "00000000-0000-4000-8000-000000000001", "project": "projects/alpha", "needs": ["home-agent"], "next": "home-agent: build it"}}))
(T / "store/next-id").write_text("40"); (T / "store/anchors.json").write_text("{}")
(T / "brain/projects/alpha.md").write_text("---\ntitle: Alpha\n---\n\n# Alpha\n")
sh = lambda *a: subprocess.run(["git", "-C", f"{tmp}/store", "-c", "user.name=t", "-c", "user.email=t@example.invalid", *a], check=True, capture_output=True)
sh("init", "-q"); sh("add", "-A"); sh("commit", "-q", "-m", "fixture")
sys.path.insert(0, os.getcwd()); logging.disable(logging.INFO)
from fastmcp.exceptions import ToolError
from stackshot.core import members
from stackshot.web import publish as _web_publish, page_debts as _web_page_debts, server
from stackshot.web.tools import anchors as _wa, route as _wr, update as _wu, create as _wc, text as _text
from stackshot.service import telling
_web_publish._publish = _wa._publish = _wr._publish = lambda: None
_web_page_debts._owing_note = lambda debtor: ""
telling.tell_woken = lambda *a, **k: None
ASK = "Decide: whether to ship it now · Recommend: ship · Stakes: a day either way · By: no date"
OPTS = [{"label": "Wait", "line": "Wait for the next release", "recommended": False}, {"label": "Ship", "line": "Ship it now as it is", "recommended": True}]
def rd(i): return json.loads((T / f"store/a/{i}.json").read_text())
def call(f, *a, **k):
    try:
        f(*a, **k); return "ok"
    except ToolError as e:
        return "refused: " + str(e)
def upd(i, **k): return call(_wu.stackshot_update, f"a{i}", sender="home-agent", **k)
DESC = "- Goal: A thing, finished when it works"
out = {"persons": [p.name for p in members.members()]}
out["decision_no_member"] = upd(1, needs="decision", ask=ASK, options=OPTS)
out["decision_member"] = upd(2, needs="decision", ask=ASK, options=OPTS, mover="SM")
out["steps_2"] = rd(2)["metadata"].get("next", "").splitlines()
out["mover_2"] = rd(2)["metadata"].get("mover")
out["you_line"] = upd(3, next="home-agent: build it\nyou: look at the result")
out["step_no_member"] = upd(4, step="check that the box answers and say so")
out["step_member"] = upd(5, step="Sam: check that the box answers and say so")
out["step_5_next"] = rd(5)["metadata"].get("next", "")
out["ask_beside_other_step"] = upd(6, step="Pat: check that the box answers and say so", needs="decision", ask=ASK, options=OPTS, mover="Sam")
out["ask_beside_same_step"] = upd(7, step="Sam: check that the box answers and say so", needs="decision", ask=ASK, options=OPTS, mover="Sam")
out["plain"] = upd(8, next="home-agent: build it, then test it")
out["create_no_member"] = call(_wc.stackshot_create, subject="[home] decide the thing", description=DESC, project="projects/alpha", needs="decision", ask=ASK, options=OPTS, next="home-agent: build it", sender="home-agent")
out["create_member"] = call(_wc.stackshot_create, subject="[home] decide the thing", description=DESC, project="projects/alpha", needs="decision", ask=ASK, options=OPTS, next="home-agent: build it", mover="Sam", sender="home-agent")
for k, who in (("sender_first", "Pat"), ("sender_second", "Sam"), ("sender_alias", "sm"), ("sender_session", "home-agent")):
    out[k] = call(_wu.stackshot_update, "a9", sender=who, next="home-agent: build it, again")
out["note_text"] = _text._MEMBERS_NOTE
out["in_tool_text"] = "several members" in " ".join(str(getattr(t, "description", "")) for t in server.mcp._tool_manager._tools.values()) if hasattr(server.mcp, "_tool_manager") else None
print(json.dumps(out))
"""


    def write_side(label, members_toml):
        d = T / label; d.mkdir()
        toml = _instance.apply(_instance.base_toml())
        toml = toml.replace('session_links = "~/.local/state/salamander/fleet"', 'session_links = ""', 1)
        for key, val in (("repo", d), ("store", f"{d}/store"), ("markdown", f"{d}/board.md"), ("brain", f"{d}/brain"), ("state", f"{d}/state"), ("secrets", f"{d}/secrets"), ("project_touch", f"{d}/touch"),
                         ("rules", f"{d}/RULES.md")):
            toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
        toml = _instance.drop_members(toml)                      # the members are the table the case writes
        board = "https://board.example.org"
        for pat, rep in ((r'(?m)^prefixes = .*$', 'prefixes = ["[work] ", "[home] "]'), (r'(?m)^board_url = "[^"]*"', f'board_url = "{board}"'), (r'(?m)^base_url = "[^"]*"', f'base_url = "{board}"'),
                         (r'(?m)^ui_open = true', 'ui_open = false'), (r'(?m)^sync = false', 'sync = true'), (r'(?m)^issues_repo = ""', 'issues_repo = "o/r"'),
                         (r'(?m)^api_url = "[^"]*"', 'api_url = "http://127.0.0.1:9"'), (r'(?m)^token_file = ""', f'token_file = "{d}/github.token"')):
            toml, n = re.subn(pat, rep, toml); assert n == 1, pat
        (d / "github.token").write_text("test-token\n")
        (d / "RULES.md").write_text("# rules\n\n" + "- a rule the connector serves, long enough to count as a rulebook.\n" * 20, encoding="utf-8")
        (d / "stackshot.toml").write_text(toml.rstrip("\n") + "\n" + members_toml, encoding="utf-8")
        env = {k: v for k, v in os.environ.items() if not k.startswith("STACKSHOT_") and k not in ("BOARD_MCP_CONFIG", "BOARD_MCP_AUTH")}
        env.update(STACKSHOT_CONFIG=str(d / "stackshot.toml"), STACKSHOT_AUTH="off", STACKSHOT_FLEET_DIR=f"{d}/fleet", HOME=str(d / "home"), PYTHONDONTWRITEBYTECODE="1", STACKSHOT_PROC_NET=str(d / "procnet-none"))
        r = subprocess.run([sys.executable, "-c", WRITE, str(d), label], capture_output=True, text=True, env=env, cwd=STACK, timeout=600)
        try:
            return json.loads(r.stdout.strip().splitlines()[-1]), r
        except Exception:
            return None, r


    TWO = '\n[[members]]\nname = "Pat"\naliases = ["PJ"]\nemails = ["pat@example.com"]\n\n[[members]]\nname = "Sam"\naliases = ["SM"]\nemails = ["sam@example.com"]\n'
    ONE = '\n[[members]]\nname = "Pat"\naliases = ["PJ"]\nemails = ["pat@example.com"]\n'
    w2, r = write_side("two", TWO)
    check("a config of two members starts, and the tools run on it", w2 is not None and w2["persons"] == ["Pat", "Sam"], (r.stderr[-900:], r.stdout[-300:]))
    w1, r = write_side("one", ONE)
    check("a config of one member runs the same calls", w1 is not None and w1["persons"] == ["Pat"], (r.stderr[-900:], r.stdout[-300:]))
    if w2 and w1:
        R = lambda v: v.startswith("refused: ")
        check("two members: a decision that names no member is refused, naming the members", R(w2["decision_no_member"]) and "Pat, Sam" in w2["decision_no_member"] and "names none" in w2["decision_no_member"], w2["decision_no_member"])
        check("two members: a decision with `mover=` an alias goes through, stored as the member's name, with the member's own step",
              w2["decision_member"] == "ok" and w2["mover_2"] == "Sam" and any(l.startswith("Sam: ") for l in w2["steps_2"]) and not any(l.startswith("Pat: ") for l in w2["steps_2"]), w2)
        check("two members: a `you:` line is refused and says it names no member", R(w2["you_line"]) and "names no member" in w2["you_line"] and "Pat, Sam" in w2["you_line"], w2["you_line"])
        check("two members: a step that opens with no member is refused; one that opens with a member is taken and is that member's",
              R(w2["step_no_member"]) and w2["step_member"] == "ok" and "Sam: check that the box answers" in w2["step_5_next"], (w2["step_no_member"], w2["step_member"], w2["step_5_next"]))
        check("two members: an ask beside a step of another member is refused; beside a step of the same member it goes through",
              R(w2["ask_beside_other_step"]) and "different members" in w2["ask_beside_other_step"] and w2["ask_beside_same_step"] == "ok", (w2["ask_beside_other_step"], w2["ask_beside_same_step"]))
        check("two members: a create for a decision is held to the same: refused with no member, taken with one", R(w2["create_no_member"]) and w2["create_member"] == "ok", (w2["create_no_member"], w2["create_member"]))
        check("two members: a write that leaves nobody waiting is not held", w2["plain"] == "ok", w2["plain"])
        check("two members: no session may send as either member (an alias stays a free sender name, as it was); a session may", R(w2["sender_first"]) and R(w2["sender_second"]) and w2["sender_alias"] == "ok" and "Sam" in w2["sender_second"]
              and w2["sender_session"] == "ok", (w2["sender_first"], w2["sender_second"], w2["sender_alias"], w2["sender_session"]))
        check("two members: the tool text lists the members", "several members (Pat, Sam)" in w2["note_text"] and "mover=<member>" in w2["note_text"], w2["note_text"])
        check("one member: a decision, a step and a `you:` line need no name and are taken as ever",
              w1["decision_no_member"] == "ok" and w1["step_no_member"] == "ok" and w1["you_line"] == "ok" and w1["create_no_member"] == "ok", w1)
        check("one member: no session may send as the member, and the tool text says nothing of members", R(w1["sender_first"]) and w1["sender_session"] == "ok" and w1["note_text"] == "", (w1["sender_first"], w1["note_text"]))


    print(f"{len(ran) - len(fails)}/{len(ran)} checks passed")
    sys.exit(1 if fails else 0)


_parts.main(__file__, "members_rules", [("members_config", part_members_config, []), ("members_migrate", part_members_migrate, []), ("two_members_model", part_two_members_model, [])])
